"""Lecture HTTP explicite et analyse OSCQuery, sans interface ni émission OSC."""
from dataclasses import dataclass, field
import http.client
import io
import ipaddress
import json
import math
import re
import socket
import struct
import time
from types import MappingProxyType
from typing import Mapping


LIMIT = 1024 * 1024
HOST_LIMIT = 64 * 1024
HEADER_LIMIT = 16 * 1024
MAX_NODES = 4096
MAX_DEPTH = 32
MAX_PATH = MAX_STRING = MAX_CHOICES = 1024
FLOAT_METHODS = frozenset(("ff", "fff", "ffff"))
KINDS = frozenset(("i", "f", "s", "T", "F", "I"))
INVALID_NAME = frozenset(" #*,?[]{}")
INT = re.compile(r"[+-]?[0-9]{1,10}")
FLOAT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True)
class Host:
    ip: str | None
    port: int | None
    name: str | None = None
    osc_ip: str | None = None
    osc_port: int | None = None
    transport: str | None = None
    verified: bool = False
    reason: str = "HOST_INFO absent. Identité non vérifiée."


@dataclass(frozen=True)
class Entry:
    path: str
    kind: str
    access: int
    minimum: int | float | None = None
    maximum: int | float | None = None
    values: tuple | None = None
    description: str = ""
    reason: str = ""
    unit: str | None = None
    extended_type: str | None = None
    critical: bool = False
    current: bool | int | float | str | tuple[float, ...] | None = field(default=None, compare=False, repr=False)
    arguments: tuple["Entry", ...] = ()
    clipmode: str | None = None

    @property
    def writable(self):
        if self.reason or not self.access & 2:
            return False
        if self.kind in FLOAT_METHODS:
            return (len(self.arguments) == len(self.kind)
                    and all(a.kind == "f" and a.path == self.path and a.access == self.access
                            and a.writable for a in self.arguments))
        return self.kind in KINDS and not self.arguments


@dataclass(frozen=True)
class Catalog:
    host: Host
    entries: Mapping[str, Entry]


@dataclass(frozen=True)
class Comparison:
    same_host: bool
    reason: str
    changes: Mapping[str, str]


def _ip(raw):
    if type(raw) is not str or not 1 <= len(raw) <= 45 or "%" in raw:
        raise ValueError("Adresse IP numérique attendue, sans nom, préfixe ni zone.")
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        raise ValueError("Adresse IPv4 ou IPv6 numérique attendue.") from None
    effective = getattr(addr, "ipv4_mapped", None) or addr
    if (effective.is_unspecified or effective.is_multicast
            or (effective.version == 4 and not 1 <= effective.packed[0] <= 223)):
        raise ValueError("Une adresse d’hôte unicast est requise.")
    return str(addr)


def _port(raw):
    if type(raw) is not int or not 1 <= raw <= 65535:
        raise ValueError("Port entier attendu entre 1 et 65 535.")
    return raw


def _pairs(items):
    data = dict(items)
    if len(data) != len(items):
        raise ValueError("Clé JSON répétée.")
    return data


def _constant(_):
    raise ValueError("Nombre JSON non fini.")


def _real(text):
    if len(text) > 96:
        raise ValueError("Nombre trop long.")
    value = float(text)
    if not math.isfinite(value) or (not value and re.search("[1-9]", text.lower().split("e")[0])):
        raise ValueError("Nombre non représentable.")
    return value


def _integer(text):
    if len(text) > 32:
        raise ValueError("Entier JSON trop long.")
    return int(text)


def _document(raw, limit):
    if not isinstance(raw, (bytes, str)) or len(raw) > limit:
        raise ValueError(f"Document JSON attendu sur {limit} octets maximum.")
    try:
        if isinstance(raw, bytes):
            text = raw.decode("utf-8")
        else:
            if len(raw.encode("utf-8")) > limit:
                raise ValueError("Document UTF-8 trop volumineux.")
            text = raw
        obj = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant,
                         parse_float=_real, parse_int=_integer)
    except (json.JSONDecodeError, UnicodeError, RecursionError, OverflowError):
        raise ValueError("Document OSCQuery illisible ou trop profond.") from None
    if not isinstance(obj, dict):
        raise ValueError("Objet JSON attendu.")
    # Les extensions non interprétées restent elles aussi bornées.
    levels = [(obj, 0)]
    size = 0
    while levels:
        value, depth = levels.pop()
        if depth > 2 * MAX_DEPTH + 8:
            raise ValueError("Métadonnées JSON trop profondes.")
        if isinstance(value, (list, dict)):
            size += len(value)
            if size > 131072:
                raise ValueError("Trop d’éléments JSON.")
            values = value.values() if isinstance(value, dict) else value
            levels.extend((item, depth+1) for item in values if isinstance(item, (list, dict)))
    return obj


def _host(ip, port, raw):
    if raw is None:
        return Host(ip, port), False
    try:
        data = _document(raw, HOST_LIMIT)
        extensions = data.get("EXTENSIONS", {})
        if not isinstance(extensions, dict) or any(type(v) is not bool for v in extensions.values()):
            raise ValueError("Extensions incorrectes.")
        name = data.get("NAME")
        if name is not None and (not isinstance(name, str) or not name.isprintable()
                                 or not name.strip() or len(name) > 256):
            raise ValueError("Nom d’hôte illisible.")
        osc_ip = _ip(data["OSC_IP"]) if "OSC_IP" in data else ip
        osc_port = _port(data["OSC_PORT"]) if "OSC_PORT" in data else port
        transport = data.get("OSC_TRANSPORT", "UDP")
        if transport not in ("TCP", "UDP"):
            raise ValueError("Transport OSC inconnu.")
        reason = ""
        if not name:
            reason = "Nom du serveur absent. Identité non vérifiée."
        elif ip is None:
            reason = "Aucune adresse HTTP associée. Identité non vérifiée."
        elif ip != osc_ip:
            reason = "Adresse OSC différente de l’adresse interrogée. Identité non vérifiée."
        host = Host(ip, port, name, osc_ip, osc_port, transport, not reason, reason)
        return host, extensions.get("VALUE", False)
    except ValueError:
        return Host(ip, port, reason="HOST_INFO illisible. Identité non vérifiée."), False


def _path(path):
    if (not isinstance(path, str) or not path.startswith("/") or len(path) > MAX_PATH
            or not path.isascii() or not path.isprintable() or INVALID_NAME.intersection(path)
            or any(name in ("", ".", "..") for name in path.split("/")[1:])):
        raise ValueError("Chemin hors du profil OSC littéral ASCII.")
    return path


def _scalar(kind, value, *, metadata=False):
    if kind == "i":
        if metadata and type(value) is float and value.is_integer():
            value = int(value)
        if type(value) is not int or not -(2**31) <= value < 2**31:
            raise ValueError("Entier signé 32 bits attendu.")
    elif kind == "f":
        if type(value) not in (int, float):
            raise ValueError("Nombre réel attendu.")
        try:
            rounded, = struct.unpack(">f", struct.pack(">f", value))
        except (OverflowError, struct.error):
            raise ValueError("Flottant hors plage 32 bits.") from None
        if not math.isfinite(rounded) or (value and rounded == 0):
            raise ValueError("Flottant non représentable sur 32 bits.")
        value = float(value) if metadata else rounded
    elif kind in ("T", "F"):
        if type(value) is not bool:
            raise ValueError("Booléen attendu.")
    elif kind == "s":
        if (type(value) is not str or len(value) > MAX_STRING or not value.isascii()
                or not value.isprintable()):
            raise ValueError("Chaîne OSC ASCII imprimable de 0 à 1 024 caractères attendue.")
    elif kind == "I":
        if value is not None:
            raise ValueError("Le déclencheur I ne prend aucune valeur.")
    else:
        raise ValueError("Type hors du profil scalaire.")
    return value


def _one(value):
    if isinstance(value, list):
        if len(value) != 1:
            raise ValueError("Un seul élément de métadonnées attendu.")
        return value[0]
    return value


def _range(kind, raw):
    bounds = _one(raw)
    if bounds is None:
        return None, None, None
    if not isinstance(bounds, dict) or bounds.keys() - {"MIN", "MAX", "VALS"}:
        raise ValueError("Plage illisible.")
    low = high = choices = None
    if "MIN" in bounds or "MAX" in bounds:
        if kind not in ("i", "f"):
            raise ValueError("Bornes réservées aux types numériques.")
        if "MIN" in bounds:
            low = _scalar(kind, bounds["MIN"], metadata=True)
        if "MAX" in bounds:
            high = _scalar(kind, bounds["MAX"], metadata=True)
        if low is not None and high is not None and low > high:
            raise ValueError("Bornes inversées.")
    if "VALS" in bounds:
        values = bounds["VALS"]
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_CHOICES:
            raise ValueError("Liste discrète illisible, vide ou supérieure à 1 024 valeurs.")
        choices = tuple(_scalar(kind, v, metadata=True) for v in values)
        if len({_scalar(kind, v) for v in choices}) != len(choices):
            raise ValueError("Valeurs discrètes identiques au format OSC.")
        if any((low is not None and v < low) or (high is not None and v > high) for v in choices):
            raise ValueError("Valeur discrète hors des bornes.")
    return low, high, choices


def _components(node, name, count):
    raw = node.get(name)
    if not isinstance(raw, list):
        # OSCQuery permits an identical value shared by all arguments.
        return (raw,) * count
    if len(raw) != count or any(isinstance(v, list) for v in raw):
        raise ValueError(f"{name} attend {count} éléments simples.")
    return raw


def _arguments(node, path, count, access):
    metadata = [_components(node, field, count)
                for field in ("RANGE", "UNIT", "EXTENDED_TYPE", "CLIPMODE")]
    for index, (bounds, unit, extra, clip) in enumerate(zip(*metadata, strict=True), 1):
        try:
            low, high, choices = _range("f", bounds)
            for value in (unit, extra):
                if value is not None and (not isinstance(value, str) or len(value) > 128 or not value.isprintable()):
                    raise ValueError("Unité ou type étendu illisible.")
            if clip not in (None, "none", "both", "high", "low"):
                raise ValueError("Mode de limitation inconnu.")
        except ValueError as exc:
            raise ValueError(f"Argument {index} · {exc}") from exc
        yield Entry(path, "f", access, low, high, choices, unit=unit, extended_type=extra, clipmode=clip)


def _floats(kind, node):
    return tuple(_scalar("f", item, metadata=True)
                 for item in _components(node, "VALUE", len(kind)))


def _entry(path, node, readable):
    kind = node.get("TYPE", "")
    if not isinstance(kind, str) or len(kind) > 64 or not kind.isprintable():
        raise ValueError("Champ TYPE invalide.")
    access = node.get("ACCESS", 3 if readable or "VALUE" in node else 2)
    text = node.get("DESCRIPTION", "")
    if not isinstance(text, str):
        raise ValueError("Description illisible.")
    text = " ".join(text[:1024].split())
    if not text.isprintable():
        raise ValueError("Description illisible.")
    critical = node.get("CRITICAL", False)
    if type(critical) is not bool:
        raise ValueError("Champ CRITICAL invalide.")
    low = high = choices = unit = extra = None
    reason = ""
    arguments = ()
    try:
        _path(path)
        if kind in FLOAT_METHODS:
            arguments = tuple(_arguments(node, path, len(kind), access))
        elif kind not in KINDS:
            raise ValueError("Type hors du profil scalaire." if kind else "Type absent.")
        else:
            low, high, choices = _range(kind, node.get("RANGE"))
            unit, extra = (_one(node.get(k)) for k in ("UNIT", "EXTENDED_TYPE"))
        for field in (unit, extra):
            if field is not None and (not isinstance(field, str) or len(field) > 128 or not field.isprintable()):
                unit = extra = None
                raise ValueError("Unité ou type étendu illisible.")
        if not access & 2:
            raise ValueError("Lecture seule." if access else "Écriture interdite.")
    except ValueError as exc:
        reason = str(exc)
    # Un instantané de lecture ne fait jamais partie du contrat d’écriture.
    current = None
    if access & 1 and "VALUE" in node:
        try:
            current = (_floats(kind, node) if kind in FLOAT_METHODS
                       else _scalar(kind, _one(node["VALUE"]), metadata=True))
        except ValueError:
            pass
    return Entry(path, kind, access, low, high, choices, text, reason, unit, extra, critical, current, arguments)


def parse(tree, host_info=None, *, ip=None, port=None):
    """Analyse hors ligne. L’absence d’identité n’empêche pas la consultation."""
    if ip is not None or port is not None:
        ip, port = _ip(ip), _port(port)
    host, readable = _host(ip, port, host_info)
    return _catalog(_document(tree, LIMIT), host, readable)


def _catalog(root, host, readable):
    entries = {}
    pending = [("/", root, 0)]
    total = 1
    while pending:
        path, node, depth = pending.pop()
        if not isinstance(node, dict) or node.get("FULL_PATH") != path:
            raise ValueError("FULL_PATH absent ou incohérent avec la hiérarchie.")
        if "ACCESS" in node and (type(node["ACCESS"]) is not int or node["ACCESS"] not in range(4)):
            raise ValueError("Champ ACCESS invalide.")
        children = node.get("CONTENTS", {})
        if not isinstance(children, dict):
            raise ValueError("CONTENTS doit être un objet.")
        if children and depth >= MAX_DEPTH:
            raise ValueError("Plus de 32 niveaux de chemins.")
        total += len(children)
        if total > MAX_NODES:
            raise ValueError("Plus de 4 096 nœuds OSCQuery.")
        for name, child in children.items():
            if (not name or "/" in name or name in (".", "..") or not name.isprintable()
                    or len(name) > MAX_PATH):
                raise ValueError("Nom de nœud illisible ou ambigu.")
            full = path.rstrip("/") + "/" + name
            if len(full) > MAX_PATH:
                raise ValueError("Chemin supérieur à 1 024 caractères.")
            pending.append((full, child, depth+1))
        if "TYPE" in node or (path != "/" and "CONTENTS" not in node):
            entries[path] = _entry(path, node, readable)
    return Catalog(host, MappingProxyType(dict(sorted(entries.items()))))


def validate(entry, value):
    """Vérifie la valeur réellement exprimable par le type OSC, sans émission."""
    if not isinstance(entry, Entry) or not entry.writable:
        raise ValueError(entry.reason if isinstance(entry, Entry) and entry.reason else "Écriture indisponible.")
    _path(entry.path)
    if entry.kind in FLOAT_METHODS:
        if type(value) is not tuple or len(value) != len(entry.kind):
            raise ValueError(f"{len(entry.kind)} réels attendus.")
        values = []
        for index, (argument, number) in enumerate(zip(entry.arguments, value, strict=True), 1):
            try:
                values.append(validate(argument, number))
            except ValueError as exc:
                raise ValueError(f"Argument {index} · {exc}") from exc
        return tuple(values)
    result = _scalar(entry.kind, value)
    # Contrôler les bornes annoncées avant l’arrondi. La représentation
    # float32 exacte de la borne reste acceptable après un premier passage.
    if ((entry.minimum is not None and value < entry.minimum
         and value != _scalar(entry.kind, entry.minimum))
            or (entry.maximum is not None and value > entry.maximum
                and value != _scalar(entry.kind, entry.maximum))):
        raise ValueError("Valeur hors des bornes publiées.")
    if entry.values is not None and all(result != _scalar(entry.kind, v) for v in entry.values):
        raise ValueError("Choisir une valeur dans la liste publiée.")
    return result


def float_arguments(kind, text):
    if kind not in FLOAT_METHODS or not isinstance(text, str) or len(text) > 33*len(kind)-1:
        raise ValueError("Liste de réels incorrecte ou trop longue.")
    parts = text.split(",")
    if len(parts) != len(kind) or any(len(p) > 32 or not FLOAT.fullmatch(p) for p in parts):
        raise ValueError(f"{len(kind)} réels séparés par des virgules, sans espaces.")
    return tuple(_real(p) for p in parts)


def validate_text(entry, text):
    if not isinstance(entry, Entry) or not isinstance(text, str):
        raise ValueError("Une entrée et une saisie textuelle sont nécessaires.")
    value = text
    if entry.kind in FLOAT_METHODS:
        value = float_arguments(entry.kind, text)
    elif entry.kind == "i":
        if not INT.fullmatch(text):
            raise ValueError("Entier décimal signé attendu.")
        value = int(text)
    elif entry.kind == "f":
        if len(text) > 96 or not FLOAT.fullmatch(text):
            raise ValueError("Réel décimal attendu, avec un point si nécessaire.")
        value = _real(text)
    elif entry.kind in ("T", "F"):
        token = text.lower()
        if token in ("1", "t", "true", "vrai", "oui"):
            value = True
        elif token in ("0", "f", "false", "faux", "non"):
            value = False
        else:
            raise ValueError("Saisir vrai ou faux.")
    elif entry.kind == "I" and text == "":
        value = None
    return validate(entry, value)


def _difference(before, after):
    if before.kind != after.kind and {before.kind, after.kind} != {"T", "F"}:
        return "Type modifié."
    if not after.writable:
        return after.reason
    if not before.writable:
        return "Chemin auparavant indisponible."
    if before.access != after.access:
        return "Droits modifiés."
    for index, (a, b) in enumerate(zip(before.arguments, after.arguments, strict=True), 1):
        if reason := _difference(a, b):
            return f"Argument {index} · {reason}"
    if before.clipmode != after.clipmode:
        return "Mode de limitation modifié."
    if (before.minimum, before.maximum) != (after.minimum, after.maximum):
        return "Bornes modifiées."
    if set(before.values or ()) != set(after.values or ()):
        return "Valeurs discrètes modifiées."
    if (before.unit, before.extended_type, before.critical) != (after.unit, after.extended_type, after.critical):
        return "Unité, type étendu ou exigence de livraison modifiés."
    return ""


def compare(old, new):
    """Un motif vide indique une identité et un contrat d’écriture conservés."""
    if not isinstance(old, Catalog) or not isinstance(new, Catalog):
        raise ValueError("Deux catalogues attendus.")
    if not old.host.verified or not new.host.verified:
        reason = "Identité non vérifiée."
    elif old.host != new.host:
        reason = "Identité ou destination du serveur modifiée."
    else:
        reason = ""
    changes = {}
    for path in sorted(old.entries.keys() | new.entries.keys()):
        if path not in new.entries:
            changes[path] = "Chemin absent."
        elif path not in old.entries:
            changes[path] = "Nouveau chemin."
        else:
            changes[path] = reason or _difference(old.entries[path], new.entries[path])
    return Comparison(not reason, reason, MappingProxyType(changes))


def _remaining(deadline):
    delay = deadline - time.monotonic()
    if delay <= 0:
        raise ValueError("Délai HTTP dépassé.")
    return delay


class _Stream(io.RawIOBase):
    """Budget commun aux lectures de http.client, en-tête et fragments compris."""

    def __init__(self, sock, deadline, limit):
        super().__init__()
        self.sock = sock
        self.deadline = deadline
        self.room = limit + HEADER_LIMIT + 65536
        self.header = bytearray()

    def makefile(self, mode):
        return io.BufferedReader(self)

    def readable(self):
        return True

    def readinto(self, buffer):
        self.sock.settimeout(_remaining(self.deadline))
        received = self.sock.recv_into(buffer, min(len(buffer), self.room + 1))
        self.room -= received
        if self.room < 0:
            raise ValueError("Réponse HTTP trop volumineuse.")
        if self.header is not None:
            self.header.extend(buffer[:received])
            end = self.header.find(b"\r\n\r\n")
            if (end < 0 and len(self.header) >= HEADER_LIMIT) or end + 4 > HEADER_LIMIT:
                raise ValueError("En-tête HTTP trop long.")
            if end >= 0:
                if not re.match(rb"HTTP/1\.[01] [2-5][0-9]{2}(?: |\r\n)", self.header):
                    raise ValueError("Réponse HTTP hors profil.")
                self.header = None
            elif not received:
                raise ValueError("En-tête HTTP incomplet.")
        return received


def _body(reply, limit):
    reply.begin()
    if reply.status != 200:
        raise ValueError(f"Requête OSCQuery refusée (HTTP {reply.status}).")
    headers = reply.headers
    if headers.defects or len(headers.get_all("Content-Type", [])) != 1:
        raise ValueError("En-tête de réponse OSCQuery ambigu ou incomplet.")
    if headers.get_content_type() != "application/json":
        raise ValueError("Réponse JSON attendue.")
    if headers.get_content_charset("utf-8") not in ("utf-8", "utf8", "us-ascii"):
        raise ValueError("Encodage JSON incompatible.")
    enc = headers.get_all("Content-Encoding", [])
    if enc and (len(enc) != 1 or enc[0].lower() != "identity"):
        raise ValueError("Compression HTTP non prise en charge.")
    lengths = headers.get_all("Content-Length", [])
    transfers = headers.get_all("Transfer-Encoding", [])
    if transfers and (len(transfers) != 1 or transfers[0].lower() != "chunked" or lengths):
        raise ValueError("Encodage de transfert HTTP ambigu ou inconnu.")
    if lengths and (len(lengths) != 1 or not re.fullmatch("[0-9]{1,10}", lengths[0])
                    or int(lengths[0]) > limit):
        raise ValueError("Taille déclarée invalide ou excessive.")
    body = reply.read(limit + 1)
    if len(body) > limit or (lengths and len(body) != int(lengths[0])):
        raise ValueError("Réponse HTTP tronquée ou excessive.")
    return body


def _get(ip, port, path, deadline, limit):
    # Adresses déjà normalisées par ipaddress. Aucun résolveur, proxy,
    # service de découverte, renvoi HTTP ou URL fournie par la réponse.
    ipv6 = ":" in ip
    host = f"[{ip}]" if ipv6 else ip
    request = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nAccept: application/json\r\n"
               "Accept-Encoding: identity\r\nConnection: close\r\n\r\n").encode("ascii")
    try:
        with socket.socket(socket.AF_INET6 if ipv6 else socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(_remaining(deadline))
            sock.connect((ip, port))
            sock.settimeout(_remaining(deadline))
            sock.sendall(request)
            with http.client.HTTPResponse(_Stream(sock, deadline, limit)) as response:
                return _body(response, limit)
    except TimeoutError:
        raise ValueError("Délai HTTP dépassé.") from None
    except (OSError, http.client.HTTPException, OverflowError):
        raise ValueError("Réponse HTTP inaccessible ou invalide.") from None


def fetch(ip, port, *, timeout=2.0, cancelled=None):
    """Deux GET synchrones sur une seule adresse explicite, avec échéance commune."""
    ip, port = _ip(ip), _port(port)
    if type(timeout) not in (int, float) or not 0 < timeout <= 10:
        raise ValueError("Délai HTTP attendu entre 0 exclu et 10 secondes.")
    if cancelled is not None and not callable(cancelled):
        raise ValueError("Contrôle d’annulation incorrect.")
    deadline = time.monotonic() + timeout
    if cancelled is not None and cancelled():
        raise ValueError("Lecture HTTP annulée.")
    root = _document(_get(ip, port, "/", deadline, LIMIT), LIMIT)
    if cancelled is not None and cancelled():
        raise ValueError("Lecture HTTP annulée.")
    try:
        host, readable = _host(ip, port, _get(ip, port, "/?HOST_INFO", deadline, HOST_LIMIT))
    except ValueError:
        host, readable = Host(ip, port, reason="HOST_INFO indisponible. Identité non vérifiée."), False
    return _catalog(root, host, readable)
