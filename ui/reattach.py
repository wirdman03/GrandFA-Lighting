"""Rattachement local volontaire. Aucun démarrage, aucun renvoi de commande."""
from dataclasses import dataclass
import re
import threading
import time


def identity(line, pid):
    """An observed process lifetime. No permission or show data are encoded."""
    match = re.fullmatch(r"OK LOCALID ([1-9][0-9]{0,9}) ([1-9][0-9]{0,38})", line)
    if match and int(match[1]) == pid and int(match[2]) < 2**128:
        return int(match[2])
    return None


@dataclass(frozen=True)
class Handoff:
    connection: object
    monitor: object
    birth: int


class Attempt:
    """A worker owns the new channel until the UI takes it or withdraws.

    Connection and greeting may block on a busy local pipe. Keep Tk objects
    out of the worker, including callbacks referencing the former desk.
    """

    def __init__(self, connect, engine, directory, previous, birth, monitor):
        if (type(birth) is not int or not 0 < birth < 2**128 or previous.key is None
                or type(previous.pid) is not int or not 0 < previous.pid <= 0xffffffff):
            raise ValueError("L’identité du moteur est indisponible.")
        self._lock = threading.Lock()
        self._result = self._pending = None
        self._closed = False
        threading.Thread(target=self._open, daemon=True, args=(
            connect, engine, directory, previous.pid, previous.key, birth, monitor)).start()

    def _open(self, connect, engine, directory, pid, key, birth, monitor):
        client = None
        try:
            client = connect(engine, directory, expected_pid=pid, expected_key=key)
            with self._lock:
                if self._closed:
                    return
                self._pending = client
            if client.pid != pid or client.key != key:
                raise OSError("La session locale a changé.")
            # FRAME is asynchronous, even before the first answer. Do not
            # publish those samples or any control until LOCALID agrees.
            until = time.monotonic() + 3
            client.stdin.write("LOCALID\n")
            client.stdin.flush()
            while True:
                if time.monotonic() >= until:
                    raise TimeoutError("Le moteur ne répond plus.")
                reply = client.stdout.readline(2048, deadline=until)
                if not reply.startswith("FRAME "):
                    break
            if not reply.endswith("\n") or identity(reply[:-1], pid) != birth:
                raise OSError("Impossible de reconnaître la session initiale.")
            with self._lock:
                if self._closed:
                    return
                self._result = Handoff(client, monitor, birth)
                pipe = client.stdout
                client = None  # transferred to take() or cancel()
        except (OSError, RuntimeError, ValueError) as exc:
            with self._lock:
                if not self._closed:
                    self._pending = None
                    self._result = str(exc) or "Connexion interrompue."
            return
        finally:
            if client is not None:
                client.detach()
        # Drain frames immediately, including while the new widgets are built.
        monitor.read(pipe)

    def take(self):
        """Return None while waiting, an error string or one owned handoff."""
        with self._lock:
            if self._closed or self._result is None:
                return None
            self._closed = True
            result, self._result = self._result, None
            self._pending = None
            return result

    def cancel(self):
        with self._lock:
            self._closed = True
            old, self._pending = self._pending, None
            self._result = None
        if old is not None:
            old.detach()
