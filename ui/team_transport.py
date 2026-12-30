"""Dedicated mutual TLS channel for the limited COLLAB PEER protocol.

Networking threads do not own a Tk widget, a journal or a command stream.
An authenticated connection can only submit a typed, bounded peer request.
"""
from __future__ import annotations

import ipaddress
import itertools
import os
from pathlib import Path
import queue
import socket
import ssl
import stat
import threading
import time
from typing import NamedTuple


PROTOCOL = "lanterne-edit/1"
MAX_COMMAND = 2200
MAX_REPLY = 32768
CLIENT_TIMEOUT = 7.0
REVIEW_TIMEOUT = 5.0
IDLE = 310.0
ALLOWED = frozenset("STATUS RENEW LEAVE LIST SHOW SHEET SUBMIT WITHDRAW".split())
RANGES = tuple(map(ipaddress.IPv4Network, ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]))
NEXT = itertools.count(time.monotonic_ns())


def numeric(host):
    addr = ipaddress.IPv4Address(host)
    if (str(addr) != host or host != "127.0.0.1" and not any(
            addr in subnet and addr not in (subnet.network_address, subnet.broadcast_address)
            for subnet in RANGES)):
        raise ValueError("Adresse locale IPv4 attendue.")
    return addr


def validate_endpoint(host, port):
    numeric(host)
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Port de 1 024 à 65 535 attendu.")
    return host, port


def _file(path):
    # Do not open a pipe, socket or device as a certificate.
    file = Path(path)
    meta = file.lstat()
    if not stat.S_ISREG(meta.st_mode) or not 1 <= meta.st_size <= 1024 * 1024:
        raise ValueError("Fichier PEM absent ou non pris en charge.")
    return os.fspath(file)


def _certificate(path):
    with open(_file(path), "r", encoding="ascii") as stream:
        text = stream.read(65537).strip()
    if (len(text) > 65536 or text.count("-----BEGIN ") != 1
            or not text.startswith("-----BEGIN CERTIFICATE-----")
            or not text.endswith("-----END CERTIFICATE-----")):
        raise ValueError("Un certificat public de poste est attendu.")
    return ssl.PEM_cert_to_DER_cert(text)


def _profile(server, ca, cert, key):
    # Only trust this operator-selected authority. No implicit system CA,
    # environment key logging or password prompt from a background thread.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    ctx.load_verify_locations(cafile=_file(ca))
    ctx.load_cert_chain(_file(cert), _file(key), password=lambda: b"")
    ctx.set_alpn_protocols([PROTOCOL])
    if server:
        ctx.num_tickets = 0
    else:
        ctx.check_hostname = True
        ctx.hostname_checks_common_name = False
    return ctx


def _remaining(deadline):
    span = deadline - time.monotonic()
    if span <= 0:
        raise TimeoutError("Délai de liaison dépassé.")
    return span


def _send(wire, data, deadline):
    wire.settimeout(_remaining(deadline))
    wire.sendall(len(data).to_bytes(4, "big") + data)


def _exact(wire, count, deadline):
    buf = bytearray()
    while len(buf) < count:
        wire.settimeout(_remaining(deadline))
        more = wire.recv(count-len(buf))
        if not more:
            raise ConnectionError("Liaison interrompue.")
        buf.extend(more)
    return bytes(buf)


def _recv(wire, limit, deadline):
    size = int.from_bytes(_exact(wire, 4, deadline), "big")
    if not 1 <= size <= limit:
        raise ConnectionError("Taille de message hors limites.")
    return _exact(wire, size, deadline)


def _operation(payload):
    if not 1 <= len(payload) <= MAX_COMMAND or not all(32 <= b <= 126 for b in payload):
        raise ValueError("Opération d’invité invalide.")
    text = payload.decode("ascii")
    if text != text.strip() or text.partition(" ")[0] not in ALLOWED:
        raise ValueError("Opération d’invité non admise.")
    return text


class Channel:
    """Exactly one owner. Never retry a request after a missing receipt."""
    def __init__(self, wire):
        self._wire = wire

    def close(self):
        self._wire.close()

    def request(self, command):
        payload = command.encode("ascii")
        _operation(payload)
        deadline = time.monotonic()+CLIENT_TIMEOUT
        try:
            _send(self._wire, payload, deadline)
            response = _recv(self._wire, MAX_REPLY, deadline).decode("utf-8")
            if not response.startswith(("OK COLLAB ", "ERR COLLAB PEER ")) or not response.isprintable():
                raise ConnectionError("Réponse de l’hôte invalide.")
            return response
        except (OSError, UnicodeError) as error:
            self.close()
            raise ConnectionError("Réponse absente. Consulter les reçus avant de reprendre.") from error


def connect(host, port, ca, cert, key):
    """The server certificate must include the exact IPv4 address in its SAN."""
    deadline = time.monotonic()+5.0
    addr = validate_endpoint(host, port)
    ctx = _profile(False, ca, cert, key)
    wire = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        wire.settimeout(_remaining(deadline))
        wire.connect(addr)
        wire.settimeout(_remaining(deadline))
        wire = ctx.wrap_socket(wire, server_hostname=host)
        if wire.selected_alpn_protocol() != PROTOCOL or _recv(wire, 16, deadline) != b"READY":
            raise ConnectionError("Accès non attribué ou version incompatible.")
        return Channel(wire)
    except BaseException:
        wire.close()
        raise


class Grant(NamedTuple):
    session: int
    station: int
    generation: int

    def check(self):
        for number, limit in zip(self, (2**64-1, 65535, 2**64-1)):
            if type(number) is not int or not 1 <= number <= limit:
                raise ValueError("Accès de poste incorrect.")


class Request:
    def __init__(self, grant, operation):
        self.tag = next(NEXT)
        self.grant = grant
        self.deadline = time.monotonic()+REVIEW_TIMEOUT
        self.operation = operation
        self.reply = queue.Queue(maxsize=1)

    def command(self):
        s,x,g = self.grant
        return f"COLLAB REQUEST {self.tag} {s} {x} {g} {self.operation}"

    def resolve(self, message):
        fields = message.split(" ", 4)
        if (len(fields) != 5 or fields[1:4] != ["COLLAB", "REQUEST", f"#{self.tag}"]
                or fields[0] not in ("OK", "ERR")):
            return False
        text = fields[4]
        if fields[0] == "OK":
            if not text.startswith("COLLAB "):
                return False
            response = "OK "+text
        else:
            response = "ERR COLLAB PEER "+text
        if not response.isprintable() or len(response.encode("utf-8")) > MAX_REPLY:
            return False
        try:
            self.reply.put_nowait(response)
        except queue.Full:
            return False
        return True


class Server:
    """One immutable admission list for this explicit opening of the station."""
    def __init__(self, host, port, ca, cert, key, members):
        self.address = validate_endpoint(host, port)
        self._profile = _profile(True, ca, cert, key)
        self._admitted = {}
        stations = set()
        session = None
        for grant, path in members:
            grant.check()
            session = session or grant.session
            public = _certificate(path)
            if (public in self._admitted or grant.station in stations
                    or session != grant.session or len(stations) == 16):
                raise ValueError("Choisir un certificat et un accès distincts par poste.")
            self._admitted[public] = grant
            stations.add(grant.station)
        if not stations:
            raise ValueError("Associer au moins un certificat d’invité.")
        self.session = session
        self.requests = queue.Queue(maxsize=16)
        self.stopped = threading.Event()
        self.failed = threading.Event()
        self._listener = None
        self._lock = threading.Lock()
        self._sockets = set()
        self._connected = {}
        self._refused = 0
        self._replies = 0
        self._active = set(self._admitted.values())

    def start(self):
        if self._listener is not None or self.stopped.is_set():
            raise RuntimeError("Cette écoute n’est plus disponible.")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(self.address)
            sock.listen(16)
            sock.settimeout(.25)
            self._listener = sock
            threading.Thread(target=self._serve, name="lanterne-invitations", daemon=True).start()
        except BaseException:
            sock.close()
            raise
        return self

    def stats(self):
        with self._lock:
            return (tuple(sorted(self._connected)), self._refused, self._replies)

    def accepts(self, grant):
        with self._lock:
            return grant in self._active and not self.stopped.is_set()

    def revoke(self, grant):
        with self._lock:
            self._active.discard(grant)
            wire = self._connected.pop(grant, None)
        if wire is not None:
            _shutdown(wire)

    def close(self):
        self.stopped.set()
        if self._listener is not None:
            # Wake accept() even on kernels that retain the open file
            # description until an in-flight poll has completed.
            _shutdown(self._listener)
            self._listener.close()
        with self._lock:
            sockets = tuple(self._sockets)
            self._active.clear()
            self._connected.clear()
        for wire in sockets:
            _shutdown(wire)

    def _serve(self):
        while not self.stopped.is_set():
            try:
                raw, (ip, _) = self._listener.accept()
            except TimeoutError:
                continue
            except OSError:
                if not self.stopped.is_set():
                    self.failed.set()
                    self.close()
                return
            try:
                if numeric(ip).is_loopback != (self.address[0] == "127.0.0.1"):
                    raise ValueError("Adresse hors périmètre.")
                raw.settimeout(3)
                wire = self._profile.wrap_socket(raw, server_side=True, do_handshake_on_connect=False)
            except (OSError, ValueError):
                raw.close()
                with self._lock:
                    self._refused += 1
                continue
            with self._lock:
                if self.stopped.is_set() or len(self._sockets) >= 20:
                    wire.close()
                    self._refused += 1
                    continue
                self._sockets.add(wire)
            try:
                threading.Thread(target=self._station, args=(wire,), daemon=True,
                                 name="lanterne-poste").start()
            except RuntimeError:
                wire.close()
                with self._lock:
                    self._sockets.discard(wire)
                    self._refused += 1

    def _station(self, wire):
        grant = None
        registered = False
        try:
            wire.do_handshake()
            if wire.selected_alpn_protocol() != PROTOCOL:
                return
            # The TLS provider checks the chain, dates and client purpose.
            # Only the exact selected leaf can assume this station number.
            grant = self._admitted.get(wire.getpeercert(binary_form=True))
            if grant is None:
                return
            until = ssl.cert_time_to_seconds(wire.getpeercert()["notAfter"])
            with self._lock:
                if self.stopped.is_set() or grant not in self._active or grant in self._connected:
                    return
                self._connected[grant] = wire
                registered = True
            _send(wire, b"READY", time.monotonic()+1)
            while self.accepts(grant):
                command = _operation(_recv(wire, MAX_COMMAND, time.monotonic()+IDLE))
                if not self.accepts(grant) or time.time() >= until:
                    return
                job = Request(grant, command)
                self.requests.put_nowait(job)
                while self.accepts(grant):
                    try:
                        reply = job.reply.get(timeout=min(.25, _remaining(job.deadline)))
                        break
                    except queue.Empty:
                        continue
                else:
                    return
                if not self.accepts(grant) or time.time() >= until:
                    return
                _send(wire, reply.encode("utf-8"), time.monotonic()+1)
                with self._lock:
                    self._replies += 1
                if command == "LEAVE":
                    with self._lock:
                        self._active.discard(grant)
                    return
        except (OSError, ValueError, KeyError, queue.Full):
            # Neither credentials, certificates nor command contents reach a log.
            pass
        finally:
            with self._lock:
                if not registered:
                    self._refused += 1
                if grant is not None and self._connected.get(grant) is wire:
                    del self._connected[grant]
                self._sockets.discard(wire)
            wire.close()


def _shutdown(wire):
    try:
        wire.shutdown(socket.SHUT_RDWR)
    except (OSError, ValueError):
        pass


class Router:
    """Run on the UI thread. Keep at most one guest request in the editor."""
    def __init__(self, server, dispatch):
        self.server = server
        self.dispatch = dispatch
        self.pending = None
        self.applied = self.failed = self.uncertain = 0
        self.changed = False

    def close(self):
        self.pending = None
        self.server.close()

    def step(self):
        if self.server.stopped.is_set():
            return
        now = time.monotonic()
        if self.pending:
            if now < self.pending.deadline:
                return
            # Once the editor might have received a request, no more work
            # may be dispatched on this server without an operator decision.
            self.uncertain += 1
            self.close()
            return
        for _ in range(16):
            try:
                job = self.server.requests.get_nowait()
            except queue.Empty:
                return
            if now >= job.deadline or not self.server.accepts(job.grant):
                continue
            self.pending = job
            try:
                self.dispatch(job.command())
            except (OSError, ValueError):
                self.uncertain += 1
                self.close()
            break

    def receive(self, message):
        if not message.startswith(("OK COLLAB REQUEST ", "ERR COLLAB REQUEST ")):
            return False
        job = self.pending
        if job and self.server.accepts(job.grant) and job.resolve(message):
            self.pending = None
            if message.startswith("ERR "):
                self.failed += 1
            else:
                self.applied += 1
                if job.operation.partition(" ")[0] in ("SUBMIT", "WITHDRAW", "LEAVE", "RENEW"):
                    self.changed = True
        elif job and not self.server.accepts(job.grant) and message.split()[3:4] == [f"#{job.tag}"]:
            self.pending = None
        return True
