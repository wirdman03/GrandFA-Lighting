"""One authenticated request per loopback connection. No Tk, file or LAN access.

The operator transfers Bridge.pairing to LANTERNE_MCP_PAIRING out of band.
HMAC authenticates both endpoints and the exact messages. It does not encrypt
the local traffic. The desk must authorize each operation independently.
"""
from collections import deque
import hmac
import json
import os
import secrets
import select
import socket
import threading
import time

if __package__:
    from . import mcp_server
else:
    import mcp_server


HOST = "127.0.0.1"
ENV = "LANTERNE_MCP_PAIRING"
TIMEOUT = 12.0
CLAIM = 2.0
HANDSHAKE = 2.0
WORKERS = 4
MAX_REQUEST = 4096
MAX_REPLY = 128 * 1024  # leave room for MCP's second copy inside a JSON string
_MAGIC = b"LANTERNE-MCP\x01"
_UNAVAILABLE = "Liaison MCP indisponible. Vérifier le jumelage et relire l’état avant de poursuivre."
_EXPIRED = "Le pupitre n’a pas pris la demande à temps. Aucun ordre transmis au moteur."
_PRIVATE = "Réponse du pupitre indisponible. Relire l’état avant de poursuivre."


def _pairing():
    value = os.environ.get(ENV, "")
    port, _, text = value.partition(".")
    if (not value.isascii() or not 1 <= len(port) <= 5 or not port.isdigit()
            or port.startswith("0") or not 1024 <= int(port) <= 65535
            or len(text) != 64 or any(c not in "0123456789abcdef" for c in text)):
        raise ValueError("Jumelage MCP absent ou invalide. Activer l’accès sur le pupitre local.")
    return int(port), bytes.fromhex(text)


def _remaining(deadline):
    delay = deadline - time.monotonic()
    if delay <= 0:
        raise TimeoutError
    return delay


def _read(wire, size, deadline):
    data = bytearray()
    while len(data) < size:
        wire.settimeout(_remaining(deadline))
        part = wire.recv(size - len(data))
        if not part:
            raise ConnectionError
        data.extend(part)
    return bytes(data)


def _write(wire, data, deadline):
    wire.settimeout(_remaining(deadline))
    wire.sendall(data)


def _mac(key, message):
    return hmac.digest(key, message, "sha256")


def _verify(key, message, tag):
    if not hmac.compare_digest(_mac(key, message), tag):
        raise ConnectionError


def _payload(key, obj, limit):
    data = mcp_server._encode(obj, limit)
    if key.hex().encode("ascii") in data.lower():
        raise ValueError
    return data


def _frame(key, context, data):
    body = len(data).to_bytes(4, "big") + data
    return body + _mac(key, context + body)


def _receive(wire, key, context, limit, deadline):
    header = _read(wire, 4, deadline)
    length = int.from_bytes(header, "big")
    if not 1 <= length <= limit:
        raise ValueError
    data = _read(wire, length, deadline)
    tag = _read(wire, 32, deadline)
    _verify(key, context + header + data, tag)
    # No parsing or tool selection before the complete record is authenticated.
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=mcp_server._pairs,
                     parse_int=mcp_server._integer, parse_float=mcp_server._real,
                     parse_constant=mcp_server._real)
    mcp_server._shape(obj)
    if type(obj) is not dict:
        raise ValueError
    return obj, tag


def _exchange(port, key, payload, started):
    deadline = started + TIMEOUT
    opening = min(started + HANDSHAKE, deadline)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as wire:
        wire.bind((HOST, 0))
        wire.settimeout(_remaining(opening))
        wire.connect((HOST, port))
        hello = _MAGIC + secrets.token_bytes(32)
        _write(wire, hello, opening)
        context = hello + _read(wire, 32, opening) + port.to_bytes(2, "big")
        _verify(key, context + b"server", _read(wire, 32, opening))
        request = _frame(key, context + b"request", payload)
        _write(wire, request, opening)
        answer, _ = _receive(wire, key, context + b"reply" + request[-32:], MAX_REPLY, deadline)
        wire.settimeout(_remaining(deadline))
        if wire.recv(1):  # exactly one response, followed by EOF
            raise ConnectionError
        _remaining(deadline)
        return answer


def call(name, arguments):
    """Called by the stdio process. Never retry a missing or invalid receipt."""
    started = time.monotonic()
    mcp_server.validate(name, arguments)
    port, key = _pairing()
    try:
        payload = _payload(key, {"name": name, "arguments": arguments}, MAX_REQUEST)
        result = _exchange(port, key, payload, started)
    except (OSError, ValueError, TypeError, OverflowError, RuntimeError):
        raise ValueError(_UNAVAILABLE) from None
    if result.keys() == {"ok"} and type(result["ok"]) is dict:
        return result["ok"]
    if result.keys() == {"error"} and _public(result["error"], key):
        raise ValueError(result["error"])
    raise ValueError(_UNAVAILABLE)


def _public(reason, key):
    return (type(reason) is str and 1 <= len(reason) <= 512 and reason.isprintable()
            and key.hex() not in reason.lower())


def _connected(wire):
    # No second request or client half-close is valid. Zero-time polling also
    # works on Windows. A Tk caller neither reads nor waits for a socket.
    try:
        read, _, error = select.select([wire], [], [wire], 0)
        return not read and not error
    except (OSError, ValueError):
        return False


class Ticket:
    """Hand off a validated request once. Call alive() again before acting."""
    def __init__(self, owner, wire, name, arguments, deadline):
        self._owner = owner
        self._wire = wire
        self.name = name
        self.arguments = arguments
        self._deadline = deadline
        self._take_by = min(deadline, time.monotonic() + CLAIM)
        self._claimed = False
        self._ready = threading.Event()
        self._result = None

    def _live(self):
        # Caller holds the bridge lock. Never perform I/O, parsing or user
        # callbacks here. Only a zero-time socket readiness check is needed.
        if self._ready.is_set():
            return False
        if self._owner._key and _connected(self._wire):
            now = time.monotonic()
            if self._claimed:
                if now < self._deadline:
                    return True
            elif now < self._take_by:
                return True
            else:
                self._result = {"error": _EXPIRED}
        self._ready.set()
        return False

    def alive(self):
        with self._owner._lock:
            return self._live()

    def _resolve(self, result):
        with self._owner._lock:
            if not self._claimed or not self._live():
                return False
            self._result = result
            self._ready.set()
            return True

    def finish(self, data):
        """Transfer ownership of the result to the worker. True means accepted."""
        return self._resolve({"ok": data} if type(data) is dict else {"error": _PRIVATE})

    def reject(self, reason):
        return self._resolve({"error": reason})

    def _wait(self):
        while True:
            with self._owner._lock:
                if not self._live():
                    return self._result
                until = self._deadline if self._claimed else self._take_by
            self._ready.wait(min(.05, max(0, until - time.monotonic())))


def _shutdown(wire):
    try:
        wire.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class Bridge:
    """Explicitly enabled desk listener. Closing is final, including all tickets."""
    def __init__(self):
        self._lock = threading.Lock()
        self._key = secrets.token_bytes(32)
        self._waiting = deque(maxlen=WORKERS)
        self._seen = deque(maxlen=1024)
        self._active = {}
        self._threads = []
        listener = self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind((HOST, 0))
            self._port = listener.getsockname()[1]
            listener.listen(WORKERS)
            listener.settimeout(.15)
            for i in range(WORKERS):
                thread = threading.Thread(target=self._serve, daemon=True, name=f"lanterne-mcp-{i}")
                thread.start()
                self._threads.append(thread)
        except BaseException:
            self.close()
            raise

    @property
    def pairing(self):
        with self._lock:
            return f"{self._port}.{self._key.hex()}" if self._key else ""

    def take(self):
        if not self._lock.acquire(blocking=False):
            return None
        try:
            while self._waiting:
                ticket = self._waiting.popleft()
                if ticket._live():
                    ticket._claimed = True
                    return ticket
            return None
        finally:
            self._lock.release()

    def close(self):
        # Revoke first. On macOS closing a listening socket can leave the
        # idle accept poll asleep until its timeout. Never make Tk wait for
        # all four of those polls to return.
        deadline = time.monotonic() + .015
        with self._lock:
            if not self._key:
                return
            self._key = b""
            self._waiting.clear()
            self._seen.clear()
            active = tuple(self._active)
            for ticket in self._active.values():
                if ticket is not None:
                    ticket._ready.set()
        _shutdown(self._listener)
        self._listener.close()
        for wire in active:
            _shutdown(wire)
        if active:
            for thread in self._threads:
                if thread is not threading.current_thread():
                    thread.join(max(0, deadline - time.monotonic()))

    def _serve(self):
        while True:
            try:
                wire, (ip, _) = self._listener.accept()
            except (TimeoutError, BlockingIOError, ConnectionAbortedError, ConnectionResetError):
                continue
            except OSError:
                self.close()
                return
            with wire:
                if ip != HOST:
                    continue
                with self._lock:
                    key = self._key
                    if not key:
                        return
                    self._active[wire] = None
                try:
                    self._request(wire, key)
                except (OSError, ValueError, TypeError, OverflowError, RuntimeError):
                    pass  # Bad or interrupted exchange. No unsigned diagnostic.
                finally:
                    with self._lock:
                        ticket = self._active.pop(wire)
                        if ticket is not None:
                            ticket._ready.set()
                            if not ticket._claimed and ticket in self._waiting:
                                self._waiting.remove(ticket)

    def _request(self, wire, key):
        start = time.monotonic()
        deadline = start + TIMEOUT
        opening = min(deadline, start + HANDSHAKE)
        hello = _read(wire, len(_MAGIC) + 32, opening)
        if not hello.startswith(_MAGIC):
            return
        nonce = secrets.token_bytes(32)
        context = hello + nonce + self._port.to_bytes(2, "big")
        _write(wire, nonce + _mac(key, context + b"server"), opening)
        message, tag = _receive(wire, key, context + b"request", MAX_REQUEST, opening)
        if message.keys() != {"name", "arguments"}:
            return
        name, args = message["name"], message["arguments"]
        mcp_server.validate(name, args)
        with self._lock:
            if (not self._key or not _connected(wire) or time.monotonic() >= opening
                    or hello in self._seen or len(self._waiting) >= WORKERS):
                return
            # The fresh server nonce prevents wire replay even after the recent
            # client nonce has aged out. Do not reserve a nonce before validation.
            self._seen.append(hello)
            ticket = self._active[wire] = Ticket(self, wire, name, args, deadline)
            self._waiting.append(ticket)
        result = ticket._wait()
        if result is None:
            return
        if "error" in result and not _public(result["error"], key):
            result = {"error": _PRIVATE}
        try:
            data = _payload(key, result, MAX_REPLY)
        except (TypeError, ValueError, RuntimeError, OverflowError):
            data = _payload(key, {"error": _PRIVATE}, MAX_REPLY)
        with self._lock:
            if not self._key or not _connected(wire):
                return
        _write(wire, _frame(key, context + b"reply" + tag, data), deadline)
