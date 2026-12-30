"""An opt-in, point-to-point journal replica. No discovery, output devices or quorum.

The only subprocess used by Server is the local engine in --journal-node mode.
The offline certificate issuer is separate. No action is taken on import.
"""
from __future__ import annotations

import base64
from contextlib import ExitStack, suppress
from dataclasses import dataclass
import hashlib
import hmac
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import select
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
from typing import NamedTuple

PRIVATE = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
ROLES = ("noeud", "passerelle")
PROTOCOL = "lanterne-journal/1/"
MAX_HEADER = 4096
RATE_PAGE_MAX = 16
ORDER_PAGE_MAX = 8
AUTO_PAGE_MAX = 256
MAX_SNAPSHOT = 32 * 1024 * 1024
CHUNK = 64 * 1024
HANDSHAKE = 5.0
HANDOFF = .300  # Part of HANDSHAKE, never an extension of the output lease.
HEADER_TIME = 2.0
REQUEST_TIME = 2.0
TRANSFER_TIME = 12.0
IDLE = 300.0
SESSION_TIME = 12 * 3600
REQUEST_RATE = 4096
BYTE_RATE = 64 * 1024 * 1024
MAX_U64 = 2**64-1


def _numeric(host):
    if type(host) is not str:
        raise ValueError("Adresse IPv4 attendue.")
    ip = ipaddress.IPv4Address(host)
    if str(ip) != host or host != "127.0.0.1" and not any(
            ip in net and ip not in (net.network_address, net.broadcast_address) for net in PRIVATE):
        raise ValueError("IPv4 privée ou 127.0.0.1 attendue.")
    return ip


def _check(host, port, slot):
    _numeric(host)
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Port de 1 024 à 65 535 attendu.")
    if type(slot) is not int or slot not in (1, 2, 3):
        raise ValueError("Numéro de réplique de 1 à 3 attendu.")


def _name(role, slot):
    return f"{role}-{slot}.journal.lanterne.invalid"


def create(directory, host, port, slot, days=7):
    """Create two disjoint private bundles. Only this offline step needs OpenSSL CLI."""
    if __package__:
        from .team_certificates import HEADER, PROFILE
    else:
        from team_certificates import HEADER, PROFILE
    _check(host, port, slot)
    if type(days) is not int or not 1 <= days <= 30:
        raise ValueError("Durée de 1 à 30 jours attendue.")
    binary = shutil.which("openssl")
    if not binary:
        raise RuntimeError("OpenSSL est requis pour créer les certificats.")
    binary = os.path.abspath(binary)
    root = Path(directory).absolute()
    root.mkdir(mode=0o700, exist_ok=False)
    permission = {} if os.name == "nt" else {"umask": 0o077}
    with tempfile.TemporaryDirectory(dir=root, prefix=".autorite-") as work:
        tmp = Path(work)

        def run(*args):
            subprocess.run([binary, *args], cwd=tmp, check=True, timeout=20, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **permission)

        def key(filename):
            run("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", filename)

        (tmp/"request.cnf").write_text(HEADER, encoding="ascii")
        key("root.key")
        run("req", "-new", "-x509", "-config", "request.cnf", "-extensions", "root", "-sha256",
            "-key", "root.key", "-subj", f"/CN=Lanterne Journal {slot}", "-days", str(days), "-out", "ca.pem")
        for role in ROLES:
            folder = tmp/role
            folder.mkdir(mode=0o700)
            key(folder/"identite.key")
            name = _name(role, slot)
            server = role == "noeud"
            san = f"DNS:{name}" + (f",IP:{host}" if server else "")
            profile = PROFILE.format(purpose="serverAuth" if server else "clientAuth", san=san)
            (tmp/"profile.cnf").write_text(profile, encoding="ascii")
            run("req", "-new", "-sha256", "-config", "request.cnf", "-subj", "/CN="+name,
                "-key", folder/"identite.key", "-out", "request.pem")
            run("x509", "-req", "-in", "request.pem", "-CA", "ca.pem", "-CAkey", "root.key",
                "-CAcreateserial", "-days", str(days), "-sha256", "-extensions", "identity",
                "-extfile", "profile.cnf", "-out", folder/"identite.crt")
            run("verify", "-purpose", "sslserver" if server else "sslclient", "-CAfile", "ca.pem",
                folder/"identite.crt")
            meta = dict(version=1, role=role, slot=slot, host=host, port=port)
            (folder/"liaison.json").write_text(json.dumps(meta, sort_keys=True)+"\n", encoding="ascii")
        for role, peer in zip(ROLES, reversed(ROLES)):
            folder = tmp/role
            shutil.copyfile(tmp/"ca.pem", folder/"ca.pem")
            shutil.copyfile(tmp/peer/"identite.crt", folder/"pair.crt")
            if os.name != "nt":
                for file in folder.iterdir():
                    file.chmod(0o600)
            load(folder/"liaison.json", role, slot)
        for role in ROLES:
            (tmp/role).rename(root/role)
    return root


@dataclass(frozen=True, slots=True)
class Association:
    slot: int
    host: str
    port: int
    directory: Path
    role: str
    fingerprint: str
    authority: str
    identity: str
    filename: str

    @property
    def path(self):
        return self.directory/self.filename


def _private(path, directory=False):
    info = path.lstat()
    if (os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Le dossier et les fichiers de liaison doivent rester privés.")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Dossier local de liaison attendu.")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 1 <= info.st_size <= 65536:
        raise ValueError("Fichier de liaison absent ou non pris en charge.")
    return info


def _read(file, maximum):
    before = _private(file)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(file, flags), "rb") as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise ValueError("Fichier remplacé pendant sa lecture.")
        data = stream.read(maximum+1)
    if len(data) != before.st_size or len(data) > maximum:
        raise ValueError("Fichier de liaison trop long ou variable.")
    return data


def _certificate(path):
    lines = _read(path, 65536).strip().splitlines()
    if (len(lines) < 3 or lines[0] != b"-----BEGIN CERTIFICATE-----"
            or lines[-1] != b"-----END CERTIFICATE-----"):
        raise ValueError("Un unique certificat PEM est requis.")
    der = base64.b64decode(b"".join(lines[1:-1]), validate=True)
    if not der:
        raise ValueError("Certificat vide.")
    # Parse in a throwaway store. Peer and leaf certificates never become
    # trust anchors of the TLS contexts used for the journal itself.
    verifier = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    verifier.load_verify_locations(cadata=der)
    return der


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Champ de liaison dupliqué.")
    return obj


def _prepare(config, role, slot=None):
    pinned = config if isinstance(config, Association) else None
    path = pinned.path if pinned else Path(config).absolute()
    if role not in ROLES or slot is not None and (type(slot) is not int or slot not in (1, 2, 3)):
        raise ValueError("Rôle ou numéro de réplique inconnu.")
    folder = path.parent
    _private(folder, directory=True)
    try:
        meta = json.loads(_read(path, 2048).decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Fichier de liaison illisible.") from exc
    if (not isinstance(meta, dict) or set(meta) != {"version", "role", "slot", "host", "port"}
            or type(meta["version"]) is not int or meta["version"] != 1 or meta["role"] != role
            or slot is not None and meta["slot"] != slot):
        raise ValueError("Rôle, numéro ou format de liaison incompatible.")
    host, port, number = meta["host"], meta["port"], meta["slot"]
    _check(host, port, number)
    peer, ca, local = (_certificate(folder/name) for name in ("pair.crt", "ca.pem", "identite.crt"))
    if len({peer, ca, local}) != 3:
        raise ValueError("Certificats locaux et distants distincts requis.")
    fingerprints = (hashlib.sha256(value).hexdigest() for value in (peer, ca, local))
    current = Association(number, host, port, folder, role, *fingerprints, path.name)
    if pinned and pinned != current:
        raise ValueError("Association modifiée après validation.")
    server = role == "noeud"
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    ctx.options |= ssl.OP_NO_TICKET
    ctx.load_verify_locations(cadata=ca)
    if ctx.get_ca_certs(binary_form=True) != [ca]:
        raise ValueError("Autorité unique attendue.")
    key, cert = folder/"identite.key", folder/"identite.crt"
    before = _private(key)
    ctx.load_cert_chain(cert, key, password=lambda: b"")
    after = _private(key)
    if (not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns
            or before.st_size != after.st_size or _certificate(cert) != local):
        raise ValueError("Identité modifiée pendant le chargement.")
    ctx.set_alpn_protocols([PROTOCOL+str(number)])
    if server:
        ctx.num_tickets = 0
    else:
        ctx.check_hostname = True
        ctx.hostname_checks_common_name = False
    return current, ctx, peer


def load(path, role, slot=None):
    """Validate only this role's five files, never a sibling directory."""
    return _prepare(path, role, slot)[0]


def validate_set(paths):
    validated = []
    for path in paths:
        if len(validated) == 3:
            raise ValueError("Trois liaisons attendues.")
        validated.append(load(path, "passerelle"))
    if ({item.slot for item in validated} != {1, 2, 3}
            or len({(item.host, item.port) for item in validated}) != 3
            or len({fp for item in validated for fp in (item.fingerprint, item.identity, item.authority)}) != 9):
        raise ValueError("Trois destinations, autorités et paires d’identités distinctes requises.")
    return tuple(sorted(validated, key=lambda item: item.slot))


def _credential(wire, config, expected):
    """Check both the exact selected leaf and its association-specific identity."""
    role = "passerelle" if config.role == "noeud" else "noeud"
    names = [("DNS", _name(role, config.slot))]
    if role == "noeud":
        names.append(("IP Address", config.host))
    proof = wire.getpeercert()
    if (wire.version() != "TLSv1.3" or wire.session_reused
            or wire.selected_alpn_protocol() != PROTOCOL+str(config.slot)
            or not hmac.compare_digest(wire.getpeercert(binary_form=True), expected)
            or sorted(proof.get("subjectAltName", ())) != sorted(names)):
        raise ConnectionError("Identité ou association inattendue.")
    return ssl.cert_time_to_seconds(proof["notAfter"])


def _remaining(until):
    left = until-time.monotonic()
    if left <= 0:
        raise TimeoutError("Échéance de liaison dépassée.")
    return left


def _connect(config):
    config, ctx, peer = _prepare(config, "passerelle")
    end = time.monotonic()+HANDSHAKE
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(_remaining(end))
        sock.connect((config.host, config.port))
        sock.settimeout(_remaining(end))
        sock = ctx.wrap_socket(sock, server_hostname=config.host, suppress_ragged_eofs=False)
        return sock, _credential(sock, config, peer)
    except BaseException:
        sock.close()
        raise


class _Budget:
    """Two seconds of burst credit, including the expected snapshot echo."""
    def __init__(self):
        self.previous = time.monotonic()
        self.requests = 2*REQUEST_RATE
        self.bytes = 2*BYTE_RATE

    def take(self, size, exchanges=1, readback=0):
        now = time.monotonic()
        elapsed = now-self.previous
        self.previous = now
        self.requests = min(2*REQUEST_RATE, self.requests+elapsed*REQUEST_RATE)-exchanges
        self.bytes = min(2*BYTE_RATE, self.bytes+elapsed*BYTE_RATE)-2*(exchanges*MAX_HEADER+size)-readback
        if min(self.requests, self.bytes) < 0:
            raise ConnectionError("Débit maximal du journal dépassé.")


def _integer(word):
    significant = word.lstrip(b"0") or b"0"
    if not word.isdigit() or len(significant) > 20 or int(significant) > MAX_U64:
        raise ValueError("Entier hors limites.")
    return significant


# The standalone journal relay does not import Tk or the desktop package.
# The fractional cue spelling matches surface_cue_number.WIRE_FRACTION.
_FRACTION = re.compile(rb"(?:0|[1-9][0-9]{0,3})\.[0-9]{0,2}[1-9]")


def _u16(word, minimum=0):
    return len(word) <= 5 and minimum <= int(_integer(word)) <= 65535


def _playback(words):
    command = b" ".join(words)
    if len(command) > 400:
        return False
    if b"." in command:
        # A point can occur only in the cue operand. Check the complete new
        # forms here, preserving the legacy shape checks for integer commands.
        match words:
            case [b"GO", target]:
                return bool(_FRACTION.fullmatch(target)) or _target(target)
            case [b"EXEC", position, b"MOVE", value, target, expected, tag]:
                pair = position.split(b":")
                # The engine journals these integer fields verbatim, including
                # permitted padding. Only the sequence:cue address is canonical.
                return (len(pair) == 2 and all(_u16(n, 1) for n in pair)
                        and _u16(value) and _target(target) and _u16(expected)
                        and len(tag) <= 20 and int(_integer(tag)) > 0)
            case _:
                return False
    if any(not re.fullmatch(rb"[A-Z0-9:]+", word) for word in words):
        return False
    # Shape only, mirroring journal_node::volatile. The engine checks the values.
    match words:
        case [b"GO" | b"NEXT" | b"BACK", _] | [b"STOP" | b"RELEASE"] | [b"STOP" | b"RELEASE", _]:
            return True
        case [b"STOP", _, _] | [b"TC", b"PLAY" | b"PAUSE" | b"STOP"] | [b"TC", b"SEEK", _]:
            return True
        case [b"EXEC", _, b"GO" | b"STOP"] | [b"EXEC", _, b"STOP" | b"MOVE" | b"FLASH" | b"SOLO", _]:
            return True
        case [b"EXEC", _, b"MOVE", _, _, _, _]:
            return True
        case [b"HOLDSEQ", _, b"ON" | b"OFF"] | [b"HOLDSEQ", _, b"ON" | b"OFF", _] | [b"RATESEQ", _, _, _]:
            return True
    return False


def _clock(fields, *, canonical=False):
    if len(fields) != 8:
        return False
    fractional = _FRACTION.fullmatch(fields[0])
    numeric = fields[1:] if fractional else fields
    if canonical and any(v.startswith(b"0") and len(v) > 1 for v in numeric):
        return False
    order, generation, rate, elapsed, fraction, transition = (
        int(_integer(v)) for v in fields[1:7])
    follow = None if fields[7] == b"-" else int(_integer(fields[7]))
    if not fractional:
        cue = int(_integer(fields[0]))
        if cue == 0:
            return (order, generation, rate, elapsed, fraction, transition, follow) == (0, 0, 100, 0, 0, 0, None)
        if cue > 65535:
            return False
    return order > 0 and 1 <= rate <= 400 and fraction < 100


def _counter(word):
    if _integer(word) != word:
        raise ValueError("Compteur de reprise non canonique.")
    return int(word)


def _target(word):
    pair = word.split(b":")
    return (len(pair) == 2 and 1 <= _counter(pair[0]) <= 65535
            and (bool(_FRACTION.fullmatch(pair[1])) or 1 <= _counter(pair[1]) <= 65535))


def _outcome(words, effect):
    if not _playback(words):
        return False
    # The receipt concerns a *successful* command. Accept no arbitrary
    # identifiers, even if they would fit the request's upper-case alphabet.
    if any(not re.fullmatch(rb"[0-9]+(?::[0-9]+)?|ALL|PLAY|PAUSE|SEEK|STOP|ON|OFF|GO|MOVE|FLASH|SOLO", w)
           for w in words[1:] if b"." not in w):  # Fractional targets were checked in _playback.
        return False
    if words[0] == b"EXEC" and words[2] == b"MOVE":
        return effect in (b"C0", b"C1")
    can_start = words[0] in (b"GO", b"NEXT", b"BACK") or words[0] == b"EXEC" and words[2] == b"GO"
    return effect == b"-" or can_start and _target(effect)


def _order_reply(receipt, line):
    if len(line) > MAX_HEADER or not line.startswith(receipt+b" ") or not line.endswith(b"\n"):
        return False
    count, *rows = line[len(receipt)+1:-1].split(b" ")
    total = _counter(count)
    if receipt.startswith(b"OK AUTOPAGE "):
        if not total or not rows:
            return False
        start, size = int(receipt.split()[-1]), _counter(rows[0])
        return (start < size <= 65535 and len(rows)-1 == min(AUTO_PAGE_MAX, size-start)
                and all(_target(pair) for pair in rows[1:]))
    if len(rows) != (1 + (total-1) % ORDER_PAGE_MAX if total else 0):
        return False
    cursor = tuple(map(int, receipt.split()[-3:]))
    for row in reversed(rows):
        fields = row.split(b"@")
        if len(fields) < 5:
            return False
        verb, revision, attempt, stamp, *words, effect = fields
        position = tuple(map(_counter, (revision, attempt, stamp)))
        if any(left > right for left, right in zip(position, cursor)):
            return False
        cursor = position
        if verb == b"TICK":
            if words or _counter(effect) > 65535:
                return False
        elif verb != b"EXEC" or not _outcome(words, effect):
            return False
    return True


class _Command(NamedTuple):
    verb: bytes
    receipt: bytes
    size: int
    grouped: tuple[bytes, ...] = ()
    readback: int = 0

    def response(self, line):
        if line.startswith(b"ERR "):
            text = line[4:-1].decode("utf-8")
            if not text.strip() or not text.isprintable():
                raise ValueError("Erreur de journal non valide.")
            return 0
        if self.grouped:
            if len(line) <= MAX_HEADER and line.startswith(self.receipt+b" ") and line.endswith(b"\n"):
                rows = line[len(self.receipt)+1:-1].split(b" ")
                if len(rows) == len(self.grouped):
                    for row, expected in zip(rows, self.grouped):
                        record, _, result = row.rpartition(b"@")
                        if record != expected or not _outcome(record.split(b"@")[4:], result):
                            raise ValueError("Lecture groupée non conforme.")
                    return 0
        elif self.verb == b"STATUS":
            fields = re.fullmatch(rb"OK STATUS committed=([0-9]+:[0-9]+|-) pending=([0-9]+:[0-9]+|-) "
                                  rb"clock_ms=([0-9]+)\n", line)
            if fields:
                for part in fields.groups():
                    if part != b"-":
                        for number in part.split(b":"):
                            _integer(number)
                return 0
        elif self.verb in (b"ORDERPAGE", b"AUTOPAGE"):
            if _order_reply(self.receipt, line):
                return 0
        elif self.verb == b"PLAYMARK":
            if line.startswith(self.receipt+b" ") and line.endswith(b"\n"):
                fields = line[len(self.receipt)+1:-1].split(b" ")
                if len(fields) == 2 and all(_integer(v) == v for v in fields):
                    launches, playing = map(int, fields)
                    if playing <= min(65535, launches):
                        return 0
        elif self.verb == b"RATEVIEW":
            if line.startswith(self.receipt+b" ") and line.endswith(b"\n"):
                fields = line[len(self.receipt)+1:-1].split(b" ")
                if _clock(fields):
                    return 0
        elif self.verb == b"RATEPAGE":
            words = self.receipt.split(b" ")
            prefix = b" ".join(words[:6])+b" "
            ids = words[6:]
            if line.startswith(prefix) and line.endswith(b"\n"):
                rows = line[len(prefix):-1].split(b" ")
                if len(rows) == len(ids):
                    for sid, row in zip(ids, rows):
                        key, *fields = row.split(b"@")
                        if key != sid or not _clock(fields, canonical=True):
                            raise ValueError("Horloge de rattrapage divergente.")
                    return 0
        elif self.verb == b"FRAME":
            if line.startswith(self.receipt+b" ") and re.fullmatch(rb"[0-9A-F]{1024}\n", line[len(self.receipt)+1:]):
                return 0
        elif line == self.receipt+b"\n":
            return self.readback or self.size
        raise ValueError("Réponse incohérente avec la demande.")


def _exec_group(parts):
    if len(parts) != 5+ORDER_PAGE_MAX or parts[1] != b"1":
        raise ValueError("Version ou longueur du groupe non conforme.")
    verb, version, revision, attempt, count, *rows = parts
    _counter(revision)
    _counter(attempt)
    before = _counter(count)
    after = before + ORDER_PAGE_MAX
    if before % ORDER_PAGE_MAX or after > MAX_U64:
        raise ValueError("Rang de groupe incorrect.")
    grouped = []
    last = 0
    for row in rows:
        stamp, *words = row.split(b"@")
        now = _counter(stamp)
        if now < last or not _playback(words):
            raise ValueError("Ordre de rattrapage ou date invalide.")
        last = now
        grouped.append(b"@".join((b"EXEC", revision, attempt, row)))
    receipt = b" ".join((b"OK", verb, version, revision, attempt, count, str(after).encode("ascii")))
    return _Command(verb, receipt, 0, tuple(grouped))


def _command(line):
    if not re.fullmatch(rb"[ -~]+\n", line):
        raise ValueError("En-tête de journal non imprimable.")
    parts = line.split()
    if not parts:
        raise ValueError("En-tête vide.")
    verb, fields = parts[0], parts[1:]
    length = 0
    if verb == b"SHOWCHECK":
        if len(fields) != 6 or fields[0] != b"1" or line != b" ".join(parts)+b"\n":
            raise ValueError("Version ou champs SHOWCHECK incompatibles.")
        _, _, _, size, count = map(_counter, fields[1:])
        if not 17 <= size <= MAX_SNAPSHOT or count > 32768:
            raise ValueError("Taille de relecture hors limites.")
        # No request body. Only an exact positive receipt may introduce
        # the bounded journal and universe bytes in the other direction.
        return _Command(verb, b"OK "+line[:-1], 0, readback=size+count*514)
    if verb == b"EXECGROUP":
        if len(line) > MAX_HEADER or line != b" ".join(parts)+b"\n":
            raise ValueError("Groupe tronqué ou non canonique.")
        return _exec_group(parts)
    if verb in (b"PREPARE", b"SYNC") and len(fields) == 3:
        length = int(_integer(fields[2]))
        if length > MAX_SNAPSHOT:
            raise ValueError("Instantané supérieur à 32 Mio.")
    elif verb == b"EXEC" and len(fields) >= 4 and _playback(fields[3:]):
        fields = fields[:3]
    elif verb in (b"ORDERPAGE", b"AUTOPAGE"):
        auto = verb == b"AUTOPAGE"
        if (len(fields) != (5 if auto else 4) or fields[0] != b"1"
                or any(_integer(v) != v for v in fields[1:])):
            raise ValueError("Version ou champs de reprise incompatibles.")
        if auto and (int(fields[4]) >= 65535 or int(fields[4]) % AUTO_PAGE_MAX):
            raise ValueError("Début de page de départs hors limites.")
    elif verb == b"PLAYMARK":
        if len(fields) != 4 or fields[0] != b"1" or any(_integer(v) != v for v in fields[1:]):
            raise ValueError("Version ou champs PLAYMARK incompatibles.")
    elif verb == b"RATEPAGE":
        if (not 5 <= len(fields) <= 4+RATE_PAGE_MAX or fields[0] != b"1"
                or any(_integer(v) != v for v in fields[1:])):
            raise ValueError("Version ou champs RATEPAGE incompatibles.")
        last = 0
        for sid in fields[4:]:
            if not last < int(sid) <= 65535:
                raise ValueError("Séquences de rattrapage hors limites ou désordonnées.")
            last = int(sid)
    elif verb == b"RATEVIEW" and len(fields) == 4:
        if not 1 <= int(_integer(fields[3])) <= 65535:
            raise ValueError("Séquence hors limites.")
    elif not (verb in (b"QUIT", b"STATUS") and not fields
              or verb in (b"COMMIT", b"ABORT") and len(fields) == 2
              or verb == b"TICK" and len(fields) == 3
              or verb == b"FRAME" and len(fields) == 4):
        raise ValueError("Ordre de réplique non admis.")
    return _Command(verb, b" ".join((b"OK", verb, *map(_integer, fields))), length)


class _Wire:
    """Only the session thread enters OpenSSL. All deadlines are absolute."""
    def __init__(self, wire, expiry, child=None, stopped=None):
        self.sock = wire
        self.expiry = expiry
        self.until = time.monotonic()+min(SESSION_TIME, expiry-time.time())
        self.child = child
        self.stopped = stopped

    def left(self, end):
        if self.stopped is not None and self.stopped.is_set() or time.time() >= self.expiry:
            raise ConnectionError("Session révoquée ou expirée.")
        return _remaining(min(end, self.until))

    def read(self, amount, end, idle=False):
        if idle:
            # Also notice an idle child dying, without injecting a STATUS request.
            while not self.sock.pending():
                if self.child.poll() is not None:
                    raise ConnectionError("Réplique interrompue.")
                if select.select([self.sock], [], [], min(.2, self.left(end)))[0]:
                    break
            end = min(end, time.monotonic()+HEADER_TIME)
        self.sock.settimeout(self.left(end))
        return self.sock.recv(amount)

    def write(self, data, end):
        self.sock.settimeout(self.left(end))
        self.sock.sendall(data)


class _WinPipe:
    """A single byte-stream pipe owner, including CPython 3.11 on Windows."""
    def __init__(self, fd, writing, stack):
        import ctypes
        from ctypes import wintypes
        import msvcrt
        self.handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
        self.n = wintypes.DWORD()
        self.count = ctypes.byref(self.n)
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.error = ctypes.get_last_error
        if writing:
            # The gateway gives us fresh, synchronous, byte-mode pipes.
            mode = wintypes.DWORD(1)  # PIPE_NOWAIT
            if not self.api.SetNamedPipeHandleState(self.handle, ctypes.byref(mode), None, None):
                raise OSError("Écriture bornée indisponible.")
            stack.callback(self.api.SetNamedPipeHandleState, self.handle, ctypes.byref(wintypes.DWORD(0)), None, None)

    def available(self):
        if self.api.PeekNamedPipe(self.handle, None, 0, None, self.count, None):
            return self.n.value
        if self.error() in (109, 232, 233):  # broken pipe, no data, not connected
            return -1
        raise OSError("Lecture du canal interrompue.")

    def write(self, data):
        if not self.api.WriteFile(self.handle, bytes(data), len(data), self.count, None):
            raise OSError("Écriture du canal interrompue.")
        return self.n.value


class _Pipes:
    """No thread blocked in stdin at interpreter shutdown. Own both descriptors."""
    def __init__(self, incoming, outgoing, wire, stack):
        self.incoming, self.outgoing, self.wire = incoming, outgoing, wire
        self.reader = self.writer = None
        for stream, writing in ((incoming, False), (outgoing, True)):
            if isinstance(stream, io.BytesIO):
                continue
            fd = stream.fileno()
            mode = os.fstat(fd).st_mode
            if stat.S_ISREG(mode):
                continue
            if not stat.S_ISFIFO(mode):
                raise ValueError("Canal anonyme attendu.")
            if os.name == "nt":
                handle = _WinPipe(fd, writing, stack)
                if writing:
                    self.writer = handle
                else:
                    self.reader = handle
            else:
                stack.callback(os.set_blocking, fd, os.get_blocking(fd))
                os.set_blocking(fd, False)
                if writing:
                    self.writer = fd
                else:
                    self.reader = fd

    def _wait(self, end, reading):
        # Client: when waiting on stdin, readable TLS means EOF, an alert,
        # or unsolicited application data. None is a valid new request.
        watch = reading and self.wire.child is None
        peer = self.wire.sock
        if os.name == "nt":
            span = min(.002 if watch else .0005, self.wire.left(end))
            if watch:
                if peer.pending() or select.select([peer], [], [], span)[0]:
                    raise ConnectionError("Liaison de journal interrompue.")
            else:
                time.sleep(span)
            return
        readers = [self.reader] if reading else []
        if watch:
            readers.append(peer)
        ready, _, _ = select.select(readers, [] if reading else [self.writer], [], min(.2, self.wire.left(end)))
        if watch and (peer in ready or peer.pending()):
            raise ConnectionError("Liaison de journal interrompue.")

    def read(self, amount, end, idle=False):
        while True:
            self.wire.left(end)
            if self.reader is None:
                return self.incoming.read(amount)
            if os.name == "nt":
                count = self.reader.available()
                if count < 0:
                    return b""
                if count:
                    return os.read(self.incoming.fileno(), min(amount, count))
            else:
                try:
                    return os.read(self.reader, amount)
                except BlockingIOError:
                    pass
            self._wait(end, True)

    def write(self, data, end):
        view = memoryview(data)
        while view:
            self.wire.left(end)
            if self.writer is None:
                done = self.outgoing.write(view)
                self.outgoing.flush()
                if not done:
                    raise OSError("Écriture locale incomplète.")
            elif os.name == "nt":
                done = self.writer.write(view)
            else:
                try:
                    done = os.write(self.writer, view)
                except BlockingIOError:
                    done = 0
            if done:
                view = view[done:]
            else:
                self._wait(end, False)


class _Reader:
    """Framing only. Never retain a whole snapshot, assume segmentation, or decode its body."""
    def __init__(self, channel):
        self.channel = channel
        self.buffer = bytearray()

    def header(self, end, idle=False):
        if not self.buffer and idle:
            part = self.channel.read(MAX_HEADER, end, idle=True)
            if not part:
                return None
            self.buffer.extend(part)
        if idle:
            end = min(end, time.monotonic()+HEADER_TIME)
        while True:
            last = self.buffer.find(b"\n")
            if last >= 0:
                line = bytes(self.buffer[:last+1])
                del self.buffer[:last+1]
                return line
            if len(self.buffer) >= MAX_HEADER:
                raise ValueError("En-tête trop long.")
            part = self.channel.read(MAX_HEADER-len(self.buffer), end)
            if not part:
                raise ConnectionError("En-tête tronqué.")
            self.buffer.extend(part)

    def body(self, size, destination, end):
        if size and self.buffer:
            length = min(size, len(self.buffer))
            destination.write(self.buffer[:length], end)
            del self.buffer[:length]
            size -= length
        while size:
            data = self.channel.read(min(size, CHUNK), end)
            if not data:
                raise ConnectionError("Instantané tronqué.")
            destination.write(data, end)
            size -= len(data)


def _relay(wire, incoming, outgoing, counted=None):
    # Each direction has one owner. The gateway never receives an unsolicited
    # byte, a transport receipt, or a repeated request after a partial transfer.
    with ExitStack() as stack:
        pipes = _Pipes(incoming, outgoing, wire, stack)
        origin, replica = (pipes, wire) if wire.child is None else (wire, pipes)
        requests, responses = _Reader(origin), _Reader(replica)
        budget = _Budget()
        while True:
            line = requests.header(time.monotonic()+IDLE, idle=True)
            if line is None:
                return
            command = _command(line)
            # One group replaces the eight EXECs and their ORDERPAGE.
            # Debit the same logical traffic at both ends before forwarding.
            budget.take(command.size, 1+len(command.grouped), command.readback)
            end = time.monotonic()+(TRANSFER_TIME if command.verb in (b"PREPARE", b"SYNC") else REQUEST_TIME)
            replica.write(line, end)
            requests.body(command.size, replica, end)
            reply = responses.header(end)
            size = command.response(reply)
            if len(responses.buffer) > size:
                raise ValueError("Octets non sollicités après la réponse.")
            origin.write(reply, end)
            responses.body(size, origin, end)
            if counted:
                counted()
            if command.verb == b"QUIT":
                return


def client(config, stdin=None, stdout=None):
    """One process, one authenticated connection. No print, automatic retry or extra framing."""
    try:
        sock, expiry = _connect(config)
        with sock:
            link = _Wire(sock, expiry)
            _relay(link, sys.stdin.buffer if stdin is None else stdin,
                   sys.stdout.buffer if stdout is None else stdout)
        return 0
    except (OSError, ValueError, KeyError, OverflowError):
        return 1


class Stats(NamedTuple):
    active: bool
    started: int
    refused: int
    requests: int
    failed: int


def _shutdown(sock):
    if sock is not None:
        with suppress(OSError, ValueError):
            # Interrupt the descriptor, leaving all access to OpenSSL in its owner.
            socket.socket.shutdown(sock, socket.SHUT_RDWR)


def _reap(child):
    # Pass EOF, drain and reap only the local, passive child of this session.
    try:
        child.communicate(timeout=.25)
    except (subprocess.TimeoutExpired, OSError):
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=1)
    finally:
        child.stdin.close()
        child.stdout.close()


class Server:
    """One explicit IPv4 binding. Every authorized session gets a fresh empty replica."""
    def __init__(self, engine, config, *, test_port=False, keep=None, peer=None):
        self.engine = Path(engine).absolute()
        if (not self.engine.is_file() or not os.access(self.engine, os.X_OK)
                or os.name == "nt" and self.engine.suffix.lower() != ".exe"):
            raise ValueError("Exécutable Lanterne local attendu.")
        self.config = load(config, "noeud")
        self.copy = None
        if keep is not None or peer is not None:
            if keep is None or peer != self.config.fingerprint:
                raise ValueError("Dossier privé et empreinte exacte de la passerelle requis.")
            folder = Path(keep).absolute()
            _private(folder, directory=True)
            if folder.samefile(self.config.directory):
                raise ValueError("Dossier des copies distinct des identités requis.")
            self.copy = folder/f"noeud-{self.config.slot}-{peer}.journal"
        if test_port and self.config.host != "127.0.0.1":
            raise ValueError("Port d’essai réservé à la boucle locale.")
        self.address = (self.config.host, 0 if test_port else self.config.port)
        self.stopped = threading.Event()
        self.failed = threading.Event()
        self._lock = threading.Lock()
        self._idle = threading.Condition(self._lock)
        self._socket_ip = None
        self._listener = self._socket = self._worker = self._thread = None
        self._stats = Stats(False, 0, 0, 0, 0)

    def stats(self):
        with self._lock:
            return self._stats

    def _increment(self, counter):
        with self._lock:
            self._stats = self._stats._replace(**{counter: min(MAX_U64, getattr(self._stats, counter)+1)})

    def start(self):
        with self._lock:
            if self._listener is not None or self.stopped.is_set():
                raise RuntimeError("Cette écoute ne peut pas être réutilisée.")
            _, self._context, self._peer = _prepare(self.config, "noeud")
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                else:
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(self.address)
                listener.listen(1)
                listener.settimeout(.2)
                self.address = listener.getsockname()
                self._listener = listener
                self._thread = threading.Thread(target=self._serve, name="lanterne-noeud", daemon=True)
                self._thread.start()
            except BaseException:
                self.stopped.set()
                listener.close()
                raise
        return self

    def _stop(self):
        self.stopped.set()
        with self._lock:
            self._idle.notify_all()
            _shutdown(self._listener)
            if self._listener is not None:
                self._listener.close()
            _shutdown(self._socket)

    def close(self):
        self._stop()
        for thread in (self._thread, self._worker):
            if thread and thread.ident and thread is not threading.current_thread():
                thread.join(timeout=3)
                if thread.is_alive():
                    self.failed.set()

    def revoke(self):
        self.close()

    def __enter__(self):
        return self.start()

    def __exit__(self, *_):
        self.close()

    def _serve(self):
        credit = 10.0
        previous = time.monotonic()
        while not self.stopped.is_set():
            try:
                raw, (ip, _) = self._listener.accept()
            except TimeoutError:
                continue
            except OSError:
                if not self.stopped.is_set():
                    self.failed.set()
                    self._stop()
                return
            try:
                now = time.monotonic()
                credit = min(10.0, credit+(now-previous)*10)
                previous = now
                if credit < 1 or _numeric(ip).is_loopback != (self.address[0] == "127.0.0.1"):
                    raise ConnectionError("Accès refusé.")
                credit -= 1
                raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with self._idle:
                    # A returning link may deliver a new SYN ahead of the old
                    # connection's FIN. Never interrupt a live session. Only
                    # wait for its normal exit, including reaping the child.
                    if self._socket_ip == ip and self._stats.active:
                        self._idle.wait_for(lambda: self.stopped.is_set() or self._socket is None,
                                            timeout=max(0., now+HANDOFF-time.monotonic()))
                    if self.stopped.is_set() or self._socket is not None:
                        raise ConnectionError("Réplique déjà occupée.")
                    raw.settimeout(_remaining(now+HANDSHAKE))
                    raw = self._context.wrap_socket(raw, server_side=True, do_handshake_on_connect=False,
                                                    suppress_ragged_eofs=False)
                    self._socket = raw
                    self._socket_ip = ip
                    self._worker = threading.Thread(target=self._session, args=(raw,),
                                                    name="lanterne-journal", daemon=True)
                    try:
                        self._worker.start()
                    except RuntimeError:
                        self._socket = self._socket_ip = None
                        raise
            except (OSError, ValueError, RuntimeError):
                raw.close()
                self._increment("refused")

    def _session(self, sock):
        started = False
        try:
            sock.do_handshake()
            expiry = _credential(sock, self.config, self._peer)
            if self.stopped.is_set() or time.time() >= expiry:
                return
            with tempfile.TemporaryDirectory(prefix="lanterne-noeud-") as work:
                environment = {name: os.environ[name] for name in ("SystemRoot", "WINDIR") if name in os.environ}
                try:
                    command = [self.engine, "--journal-node"]
                    if self.copy is not None:
                        _private(self.copy.parent, directory=True)
                        command.extend(("--keep", self.copy))
                    child = subprocess.Popen(command, cwd=work, stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                                             close_fds=True, env=environment)
                except OSError:
                    self.failed.set()
                    self._stop()
                    return
                try:
                    started = True
                    with self._lock:
                        self._stats = self._stats._replace(active=True, started=min(MAX_U64, self._stats.started+1))
                    wire = _Wire(sock, expiry, child, self.stopped)
                    _relay(wire, child.stdout, child.stdin, lambda: self._increment("requests"))
                finally:
                    _shutdown(sock)
                    try:
                        _reap(child)
                    except (OSError, subprocess.TimeoutExpired):
                        self.failed.set()
                        self._stop()
        except (OSError, ValueError, KeyError, OverflowError):
            if not self.stopped.is_set():
                self._increment("failed" if started else "refused")
        finally:
            sock.close()
            with self._idle:
                self._socket = self._socket_ip = None
                self._stats = self._stats._replace(active=False)
                self._idle.notify_all()
