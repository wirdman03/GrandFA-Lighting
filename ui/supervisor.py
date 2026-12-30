"""Single local operator per show. No TCP, remote peer or service registration."""
import fcntl
import os
from pathlib import Path
import socket
import stat
import subprocess
import threading
import time


def endpoint(directory):
    # A filesystem socket on ExFAT is not supported. The show stays on its volume.
    info = directory.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(str(directory))
    runtime = Path("/tmp") / f"lanterne-{os.getuid()}"
    runtime.mkdir(mode=0o700, exist_ok=True)
    meta = runtime.lstat()
    if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.getuid()
            or stat.S_IMODE(meta.st_mode) != 0o700):
        raise PermissionError("Dossier temporaire Lanterne non privé.")
    return runtime / f"{info.st_dev:x}-{info.st_ino:x}.sock"


def launch(engine, directory, address, options=(), *, rehearsal=False):
    if rehearsal and options:
        raise ValueError("La répétition n’accepte aucune option de départ.")
    session = "--local-rehearsal" if rehearsal else "--local-session"
    # The native engine holds the lock until it exits, even without a desk.
    with address.with_suffix(".lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None
        if address.is_socket():
            address.unlink()
        child = subprocess.Popen(
            [str(engine), session, str(os.getuid()), *options],
            cwd=directory, start_new_session=True, pass_fds=(lock.fileno(),),
            stdin=subprocess.PIPE if rehearsal else subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        threading.Thread(target=child.wait, daemon=True).start()
        return child


class _Reader:
    """Single reader. Detaching never waits for a monitor blocked in readline."""

    def __init__(self, sock):
        self._sock = sock
        self._file = sock.makefile("r", encoding="utf-8", errors="replace")
        self._lock = threading.Lock()
        self._stop = threading.Event()

    @property
    def closed(self):
        return self._stop.is_set()

    def close(self):
        self._stop.set()
        # TextIOWrapper must never be closed concurrently with its own read.
        # If the reader still holds this lock, it finishes closing on return.
        if self._lock.acquire(blocking=False):
            try:
                self._file.close()
            finally:
                self._lock.release()

    def readline(self, limit=-1, *, deadline=None):
        try:
            with self._lock:
                if self.closed:
                    return ""
                try:
                    if deadline is None:
                        line = self._file.readline(limit)
                    else:
                        timeout = deadline - time.monotonic()
                        if timeout <= 0:
                            raise TimeoutError("Le moteur ne répond plus.")
                        previous = self._sock.gettimeout()
                        self._sock.settimeout(timeout)
                        try:
                            line = self._file.readline(limit)
                        finally:
                            self._sock.settimeout(previous)
                except OSError:
                    if not self.closed:
                        raise
                    return ""
                # A dropped client has no use for buffered replies. A partial
                # final line is never a receipt, even if it looks like one.
                if self.closed or not line.endswith("\n"):
                    return ""
                return line
        finally:
            if self.closed:
                self.close()

    def read(self):
        """Drain complete messages through EOF after a requested shutdown."""
        return "".join(self)

    def __iter__(self):
        return self

    def __next__(self):
        line = self.readline()
        if line:
            return line
        raise StopIteration

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


# Exact refusal sent by this engine while the old desk or its cleanup
# still owns the single editor slot. No unrecognized message is retried.
_BUSY = "Ce spectacle est déjà piloté ou en cours d’arrêt.\n"
_DRAIN_GRACE = .35


class Connection:
    """Minimal Popen-shaped transport for the existing Tk monitor."""

    def __init__(self, engine, directory, options=(), *, expected_pid=None, expected_key=None):
        if expected_pid is not None:
            if type(expected_pid) is not int or not 0 < expected_pid <= 0xffffffff:
                raise ValueError("PID de rattachement invalide.")
            if options:
                raise ValueError("Options de démarrage interdites lors du rattachement.")
        elif expected_key is not None:
            raise ValueError("Le rattachement exige le PID du moteur.")
        path = endpoint(directory)
        if expected_key is not None and expected_key != path:
            raise PermissionError("Le dossier du spectacle a changé.")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(4)
        deadline = time.monotonic() + 4
        attempted = False
        child = None
        busy_until = None
        try:
            while True:
                try:
                    self.sock.connect(str(path))
                except (FileNotFoundError, ConnectionRefusedError):
                    if expected_pid is not None:
                        raise FileNotFoundError("Le moteur attendu est absent.") from None
                    if not attempted:
                        child = launch(engine, directory, path, options) if options else launch(engine, directory, path)
                        attempted = True
                    if child is not None and child.poll() is not None:
                        raise OSError("Le moteur n’a pas pu démarrer.") from None
                    if time.monotonic() >= deadline:
                        raise OSError("Moteur verrouillé, liaison indisponible.") from None
                    time.sleep(.03)
                    continue
                self.stdout = _Reader(self.sock)
                greeting = self.stdout.readline(128, deadline=deadline)
                if greeting != _BUSY or expected_pid is None or expected_key is None:
                    break
                # Only the attach-only worker knows both original identifiers.
                # Dispose of every refused stream before waiting for the slot.
                self.stdout.close()
                self.sock.close()
                now = time.monotonic()
                if busy_until is None:
                    busy_until = min(deadline, now + _DRAIN_GRACE)
                if now >= busy_until:
                    raise BlockingIOError(_BUSY.strip())
                time.sleep(min(.03, busy_until - now))
                if endpoint(directory) != path:
                    raise PermissionError("Le dossier du spectacle a changé.")
                remaining = busy_until - time.monotonic()
                if remaining <= 0:
                    raise BlockingIOError(_BUSY.strip())
                self.sock = socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
                self.sock.settimeout(remaining)
                deadline = busy_until
            if not greeting.startswith("LANTERNE/1 "):
                raise OSError(greeting.strip() or "Perte de liaison au démarrage.")
            raw = greeting.removeprefix("LANTERNE/1 ").removesuffix("\n")
            if (not raw.isascii() or not raw.isdecimal() or raw.startswith("0")
                    or len(raw) > 10 or int(raw) > 0xffffffff or greeting != f"LANTERNE/1 {raw}\n"):
                raise OSError("Identifiant du moteur local incohérent.")
            self.pid = int(raw)
            # A reopened desk may have missed an asynchronous save receipt.
            self.resumed = getattr(child, "pid", None) != self.pid
            if expected_pid is not None:
                if self.pid != expected_pid:
                    raise PermissionError("Le PID du moteur ne correspond plus à la session.")
                if endpoint(directory) != path:
                    raise PermissionError("Le dossier du spectacle a changé.")
            self.key = path
            self.sock.settimeout(None)
            self.stdin = self.sock.makefile("w", encoding="utf-8", buffering=1)
        except Exception:
            if hasattr(self, "stdout"):
                self.stdout.close()
            self.sock.close()
            raise

    def poll(self):
        return 1 if self.stdout.closed else None

    def detach(self):
        # sock.close() alone retains the descriptor while either makefile
        # stream is open. Revoke the reader before waking it with shutdown.
        self.stdout.close()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
        try:
            self.stdin.close()
        except OSError:
            pass
