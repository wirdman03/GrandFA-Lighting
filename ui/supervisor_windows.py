"""Private local Windows console. No remote address, service, TCP or command replay."""
from contextlib import contextmanager
import ctypes as C
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess
import threading
import time

_GUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_VOLUME = re.compile(re.escape("\\\\?\\Volume{") + f"({_GUID})" + re.escape("}\\"), re.ASCII | re.I)
_KEY = re.compile(_GUID + r"-[0-9a-f]{16}-[0-9a-f]{32}", re.ASCII)
_LOCK = ".lanterne-session.lock"
_DWORD, _BOOL, _HANDLE = C.c_uint32, C.c_int32, C.c_void_p
_INVALID = C.c_void_p(-1).value
_OVERLAPPED = 0x40000000
_OPEN_REPARSE_POINT = 0x00200000
_MAX_REPLY = 8 * 1024 * 1024
_START_TIMEOUT = 4.0


class _FileId(C.Structure):
    _fields_ = [("serial", C.c_uint64), ("identifier", C.c_ubyte * 16)]


class _Operation(C.Structure):
    _fields_ = [("internal", C.c_size_t), ("high", C.c_size_t),
                ("offset", _DWORD), ("offset_high", _DWORD), ("event", _HANDLE)]


def _show_key(final_path, serial, identifier):
    match = _VOLUME.match(final_path)
    if (not match or len(identifier) != 16 or not any(identifier)
            or not 0 <= serial < 1 << 64):
        raise OSError("Ce dossier ne possède pas d’identité locale sûre.")
    return f"{match[1].lower()}-{serial:016x}-{identifier.hex()}"


def _pipe_name(key):
    if not _KEY.fullmatch(key):
        raise ValueError("Adresse de session invalide.")
    return "\\\\.\\pipe\\Lanterne-v1-" + key


def _check(success):
    if not success:
        raise C.WinError(C.get_last_error())


class _Native:
    """Explicit pointer sizes and Win32 calling conventions, loaded only on Windows."""

    def __init__(self):
        kernel = C.WinDLL("kernel32", use_last_error=True)
        security = C.WinDLL("advapi32", use_last_error=True)
        ptr, word, flag, text = _HANDLE, _DWORD, _BOOL, C.c_wchar_p
        for lib, signatures in (
            (kernel, (
                ("CreateFileW", ptr, text, word, word, ptr, word, word, ptr),
                ("CloseHandle", flag, ptr),
                ("GetFileInformationByHandleEx", flag, ptr, word, ptr, word),
                ("GetFinalPathNameByHandleW", word, ptr, ptr, word, word),
                ("GetDriveTypeW", word, text),
                ("GetNamedPipeServerProcessId", flag, ptr, ptr),
                ("OpenProcess", ptr, word, flag, word),
                ("GetCurrentProcess", ptr),
                ("QueryFullProcessImageNameW", flag, ptr, word, ptr, ptr),
                ("CreateEventW", ptr, ptr, flag, flag, text),
                ("ReadFile", flag, ptr, ptr, word, ptr, ptr),
                ("WriteFile", flag, ptr, ptr, word, ptr, ptr),
                ("GetOverlappedResult", flag, ptr, ptr, ptr, flag),
                ("WaitForSingleObject", word, ptr, word),
                ("CancelIoEx", flag, ptr, ptr),
            )),
            (security, (
                ("OpenProcessToken", flag, ptr, word, ptr),
                ("GetTokenInformation", flag, ptr, word, ptr, word, ptr),
                ("EqualSid", flag, ptr, ptr),
            )),
        ):
            for name, result, *arguments in signatures:
                function = getattr(lib, name)
                function.restype, function.argtypes = result, arguments
                setattr(self, name, function)

    @contextmanager
    def handle(self, value):
        _check(value and value != _INVALID)
        try:
            yield value
        finally:
            self.CloseHandle(value)

    def identify(self, directory):
        directory = directory.absolute()
        for resolve in (False, True):
            if resolve:
                directory = directory.resolve(strict=True)
            root = directory.anchor
            if not re.fullmatch(r"[A-Za-z]:\\", root) or self.GetDriveTypeW(root) not in (2, 3, 6):
                raise OSError("Choisir un dossier sur un volume Windows local.")
        if not directory.is_dir():
            raise NotADirectoryError(str(directory))
        # FILE_READ_ATTRIBUTES, sharing read/write/delete, OPEN_EXISTING, BACKUP_SEMANTICS.
        with self.handle(self.CreateFileW(str(directory), 0x80, 7, None, 3, 0x02000000, None)) as handle:
            info = _FileId()
            _check(self.GetFileInformationByHandleEx(handle, 18, C.byref(info), C.sizeof(info)))
            buf = C.create_unicode_buffer(32768)
            size = self.GetFinalPathNameByHandleW(handle, buf, len(buf), 1)  # VOLUME_NAME_GUID
            _check(size)
            if size >= len(buf):
                raise OSError("Nom de volume trop long.")
            return _show_key(buf.value, info.serial, bytes(info.identifier))

    def available(self, directory):
        # The engine acquires the authoritative exclusive lock. This read-only
        # preflight merely avoids spawning a candidate when a lock is already held.
        handle = self.CreateFileW(str(directory / _LOCK), 1, 7, None, 3, _OPEN_REPARSE_POINT, None)
        if handle == _INVALID:
            error = C.get_last_error()
            if error == 2:  # ERROR_FILE_NOT_FOUND
                return True
            if error == 32:  # ERROR_SHARING_VIOLATION
                return False
            raise C.WinError(error)
        self.CloseHandle(handle)
        return True

    def _user(self, process):
        token, size = _HANDLE(), _DWORD()
        _check(self.OpenProcessToken(process, 8, C.byref(token)))  # TOKEN_QUERY
        with self.handle(token.value) as handle:
            # Aligned TOKEN_USER, including the SID to which its first field points.
            info = (_HANDLE * 64)()
            _check(self.GetTokenInformation(handle, 1, info, C.sizeof(info), C.byref(size)))
            return info

    def _verify(self, pipe, engine):
        pid = _DWORD()
        _check(self.GetNamedPipeServerProcessId(pipe, C.byref(pid)))
        with self.handle(self.OpenProcess(0x1000, False, pid.value)) as server:
            path = C.create_unicode_buffer(32768)
            length = _DWORD(len(path))
            _check(self.QueryFullProcessImageNameW(server, 0, path, C.byref(length)))
            mine, peer = self._user(self.GetCurrentProcess()), self._user(server)
            if not self.EqualSid(mine[0], peer[0]) or not os.path.samefile(path.value, engine):
                raise PermissionError("Le canal local appartient à un autre compte ou exécutable.")
        return pid.value

    def connect(self, key, engine):
        # SQOS_PRESENT + SECURITY_ANONYMOUS prevents server impersonation.
        # Explicit FILE_READ_DATA/WRITE_DATA/READ_ATTRIBUTES/SYNCHRONIZE avoids
        # granting FILE_CREATE_PIPE_INSTANCE via GENERIC_WRITE.
        handle = self.CreateFileW(_pipe_name(key), 0x00100083, 0, None, 3,
                                  _OVERLAPPED | 0x00100000, None)
        if handle == _INVALID:
            error = C.get_last_error()
            if error == 2:  # Only a missing pipe may trigger launch().
                raise FileNotFoundError("Aucun moteur local pour ce spectacle.")
            if error == 231:  # ERROR_PIPE_BUSY
                raise BlockingIOError("Ce spectacle est déjà piloté ou en cours d’arrêt.")
            raise C.WinError(error)
        try:
            return _Channel(self, handle, self._verify(handle, engine))
        except BaseException as exc:
            self.CloseHandle(handle)
            # Never launch a replacement after a failed process identity check.
            if isinstance(exc, OSError):
                raise PermissionError(f"Identité du moteur invérifiable. {exc}") from exc
            raise


@lru_cache(maxsize=1)
def _system():
    if os.name != "nt":
        raise OSError("Canal local disponible sous Windows uniquement.")
    return _Native()


class _Channel:
    """One reader and one writer. Defer CloseHandle until all I/O has completed."""

    def __init__(self, api, handle, pid):
        self.api, self.handle, self.pid = api, handle, pid
        self.lock = threading.Lock()
        self.closed = False
        self.active = 0

    def _io(self, method, buffer, size, timeout):
        api = self.api
        wait = 0xffffffff if timeout is None else max(1, int(1000 * timeout))
        with api.handle(api.CreateEventW(None, True, False, None)) as event:
            op, count = _Operation(event=event), _DWORD()
            ptr = C.byref(op)
            acquired = pending = False
            try:
                with self.lock:
                    if self.closed:
                        raise BrokenPipeError("Liaison fermée.")
                    self.active += 1
                    acquired = pending = True
                    immediate = method(self.handle, buffer, size, None, ptr)
                    if not immediate:
                        error = C.get_last_error()
                        if error != 997:  # ERROR_IO_PENDING
                            pending = False
                            raise C.WinError(error)
                if not immediate:
                    result = api.WaitForSingleObject(event, wait)
                    if result == 258:
                        raise TimeoutError("Le moteur ne répond plus.")
                    _check(result == 0)
                ok = api.GetOverlappedResult(self.handle, ptr, C.byref(count), True)
                pending = False
                _check(ok)
                return count.value
            finally:
                if pending:
                    # CancelIoEx only initiates cancellation. Win32 can still
                    # access buffer, event and OVERLAPPED until completion.
                    api.CancelIoEx(self.handle, ptr)
                    api.GetOverlappedResult(self.handle, ptr, C.byref(count), True)
                if acquired:
                    with self.lock:
                        self.active -= 1
                        if self.closed and not self.active:
                            api.CloseHandle(self.handle)

    def recv(self, timeout=None):
        buf = C.create_string_buffer(16384)
        size = self._io(self.api.ReadFile, buf, len(buf), timeout)
        return buf.raw[:size]

    def sendall(self, data):
        if not data:
            return
        try:
            buf = C.create_string_buffer(data, len(data))
            if self._io(self.api.WriteFile, buf, len(data), .75) != len(data):
                raise BrokenPipeError("Écriture interrompue.")
        except OSError:
            self.close()
            raise

    def close(self):
        with self.lock:
            if not self.closed:
                self.closed = True
                if self.active:
                    self.api.CancelIoEx(self.handle, None)
                else:
                    self.api.CloseHandle(self.handle)


class _Reader:
    def __init__(self, channel):
        self.channel = channel
        self.data = bytearray()

    @property
    def closed(self):
        return self.channel.closed

    def readline(self, limit=-1, *, deadline=None):
        maximum = _MAX_REPLY if limit < 0 else min(limit, _MAX_REPLY)
        try:
            while not self.closed:
                at = self.data.find(b"\n")
                if 0 <= at < maximum:
                    line = self.data[:at + 1].decode("utf-8")
                    del self.data[:at + 1]
                    return line
                if len(self.data) >= maximum:
                    raise OSError("Réponse trop longue du moteur.")
                timeout = None if deadline is None else deadline - time.monotonic()
                if timeout is not None and timeout <= 0:
                    raise TimeoutError("Le moteur ne répond plus.")
                part = self.channel.recv(timeout)
                if not part:
                    raise BrokenPipeError("Liaison interrompue.")
                self.data.extend(part)
        except (OSError, UnicodeError) as exc:
            self.close()
            if deadline is not None:
                raise OSError(f"Lecture du moteur impossible. {exc}") from exc
        return ""

    def __iter__(self):
        return self

    def __next__(self):
        line = self.readline()
        if line:
            return line
        raise StopIteration

    def close(self):
        self.channel.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class _Writer:
    def __init__(self, channel):
        self.channel = channel
        self.closed = False

    def write(self, text):
        if self.closed:
            raise ValueError("Entrée fermée.")
        self.channel.sendall(text.encode("utf-8"))
        return len(text)

    def flush(self):
        # WriteFile completed before write returned. FlushFileBuffers could
        # otherwise wait indefinitely for a stalled peer to consume the data.
        pass

    def close(self):
        # Keep the shared duplex handle alive for the monitor after QUIT.
        self.closed = True


def endpoint(directory):
    return _system().identify(Path(directory))


def launch(engine, directory, address, options=(), *, rehearsal=False):
    if rehearsal and options:
        raise ValueError("La répétition n’accepte aucune option de départ.")
    session = "--local-rehearsal" if rehearsal else "--local-session"
    directory = Path(directory)
    if endpoint(directory) != address:
        raise OSError("Le dossier du spectacle a changé.")
    if not _system().available(directory):
        return None
    child = subprocess.Popen(
        [str(Path(engine).resolve(strict=True)), session, address, *options],
        cwd=directory, close_fds=True,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        stdin=subprocess.PIPE if rehearsal else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    threading.Thread(target=child.wait, daemon=True).start()
    return child


class Connection:
    """Popen-shaped transport for Desk. A new attachment starts with no queued writes."""

    def __init__(self, engine, directory, options=(), *, expected_pid=None, expected_key=None):
        # A known PID is an attach-only request. Never start a candidate, even
        # if the expected process vanishes right after a successful detach.
        if expected_pid is not None:
            if type(expected_pid) is not int or not 0 < expected_pid <= 0xffffffff:
                raise ValueError("PID de rattachement invalide.")
            if options:
                raise ValueError("Options de démarrage interdites lors du rattachement.")
        elif expected_key is not None:
            raise ValueError("Le rattachement exige le PID du moteur.")
        key = endpoint(directory)
        if expected_key is not None and expected_key != key:
            raise PermissionError("Le dossier du spectacle a changé.")
        deadline = time.monotonic() + _START_TIMEOUT
        attempted = False
        child = busy = None
        while True:
            try:
                self.sock = _system().connect(key, engine)
                break
            except BlockingIOError:
                # A recent detach may still be releasing pressed keys. Never
                # launch a competing engine when an existing pipe is busy.
                if busy is None:
                    busy = time.monotonic()
                if time.monotonic() - busy >= .35 or time.monotonic() >= deadline:
                    raise
            except FileNotFoundError:
                if expected_pid is not None:
                    raise FileNotFoundError("Le moteur attendu est absent.") from None
                if busy is not None:
                    raise OSError("Le moteur local s’est arrêté.") from None
                if not attempted:
                    child = launch(engine, directory, key, options) if options else launch(engine, directory, key)
                    attempted = True
                if time.monotonic() >= deadline:
                    if child is not None and child.poll() is not None:
                        raise OSError("Le moteur n’a pas pu démarrer.") from None
                    raise OSError("Moteur verrouillé, liaison indisponible.") from None
            time.sleep(.025)
        try:
            if expected_pid is not None and self.sock.pid != expected_pid:
                raise PermissionError("Le PID du moteur ne correspond plus à la session.")
            self.stdout = _Reader(self.sock)
            if self.stdout.readline(128, deadline=deadline) != f"LANTERNE/1 {self.sock.pid}\n":
                raise OSError("Identifiant du moteur local incohérent.")
            if expected_pid is not None and endpoint(directory) != key:
                raise PermissionError("Le dossier du spectacle a changé.")
            self.pid = self.sock.pid
            # A reopened desk may have missed an asynchronous save receipt.
            self.resumed = getattr(child, "pid", None) != self.pid
            self.key = key
            self.stdin = _Writer(self.sock)
        except BaseException:
            self.sock.close()
            raise

    def poll(self):
        return 1 if self.stdout.closed else None

    def detach(self):
        self.stdin.close()
        self.sock.close()
