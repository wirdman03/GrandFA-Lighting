"""Contrats de paramètres OSC d'une cue. Aucun écran, réseau, envoi ni état global actif."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import math
import re
import struct
import time
from types import MappingProxyType

if __package__:
    from . import surface_cue_number as cues3
    from . import query_catalog as catalog
else:
    import surface_cue_number as cues3
    import query_catalog as catalog


MAX64 = 2**64-1
LIMIT = 32
PAGE = 8
LIFETIME = 300
CONFIRMATION = 8
CUE = "/cues/selected/cues/start_by_number"
OPACITY = "/surfaces/selected/opacity"
SHORTCUTS = MappingProxyType({
    CUE: catalog.Entry(CUE, "i", 2, 1, 65536, description="Cue de la banque sélectionnée"),
    OPACITY: catalog.Entry(OPACITY, "f", 2, 0.0, 1.0, description="Opacité de la surface sélectionnée"),
})
VECTORS = {"F2": "ff", "F3": "fff", "F4": "ffff"}
KINDS = {**VECTORS, "I": "i", "F": "f", "T": "T", "B": "F", "S": "s", "IMP": "I"}


# Un message MIDI ou une page de paramètres d'une autre demande ne donne
# pas la révision courante. Seuls les avis globaux et ces accusés font foi.
COLD_LOAD = re.compile(r"OK (?:LOAD|RECOVER|RESUME|RESTORE|STANDBY)(?: |$)")


def notified_revision(msg):
    if msg.startswith("OK page="):
        match = re.search(r" revision=([0-9]{1,20})(?: |$)", msg)
    elif msg.startswith("ERR commande appliquée"):
        match = re.match(r"ERR commande appliquée revision=([0-9]{1,20})(?: |$)", msg)
    elif COLD_LOAD.match(msg) or msg.startswith(("OK MAPCHANGE ", "OK MAPSET ", "OK MAPDROP ", "OK MAPRENAME ")):
        match = re.search(r" revision=([0-9]{1,20})$", msg)
    else:
        return None
    if match and int(match[1]) <= MAX64 and str(int(match[1])) == match[1]:
        return int(match[1])
    return None


def _integer(value, title, low=0, high=MAX64):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{title} attendu entre {low} et {high}.")
    return value


def _decimal(text, title, low=0, high=MAX64):
    if (not isinstance(text, str) or not 1 <= len(text) <= len(str(high))
            or not text.isascii() or not text.isdecimal() or text != str(int(text))):
        raise ValueError(f"{title} non canonique.")
    return _integer(int(text), title, low, high)


def _address(cue):
    cues3.parse_address(cue)
    return cue


def _hex(text):
    return text.encode("ascii").hex().upper()


def _unhex(text, maximum):
    if (not isinstance(text, str) or not 2 <= len(text) <= 2 * maximum or len(text) % 2
            or not re.fullmatch("[0-9a-fA-F]+", text)):
        raise ValueError("Chaîne hexadécimale invalide.")
    try:
        return bytes.fromhex(text).decode("ascii")
    except UnicodeError:
        raise ValueError("Encodage ASCII attendu.") from None


def compatible(entry):
    if not isinstance(entry, catalog.Entry) or not entry.writable:
        reason = entry.reason if isinstance(entry, catalog.Entry) else ""
        raise ValueError(reason or "Méthode absente ou en lecture seule.")
    if entry.critical:
        raise ValueError("Livraison garantie demandée. Cette passerelle UDP ne peut pas l’assurer.")
    reference = SHORTCUTS.get(entry.path)
    if reference and (entry.kind != reference.kind or entry.values is not None
                      or entry.minimum is None or entry.maximum is None
                      or entry.minimum > reference.minimum or entry.maximum < reference.maximum):
        raise ValueError("Type ou plage incompatibles avec ce raccourci MadMapper.")
    return entry


def _encode(entry, text):
    """Représentation commune des commandes manuelles et des paramètres de cue."""
    value = catalog.validate_text(compatible(entry), text)
    if entry.path in SHORTCUTS:
        catalog.validate_text(SHORTCUTS[entry.path], text)
    if entry.kind in catalog.FLOAT_METHODS:
        return f"F{len(value)}", ",".join(format(n, ".9g") for n in value)
    if entry.kind == "i":
        return "I", str(value)
    if entry.kind == "f":
        return "F", format(value, ".9g")
    if entry.kind in ("T", "F"):
        return ("T" if value else "B"), "-"
    if entry.kind == "s":
        return "S", _hex(value) or "-"
    return "IMP", "-"


def command(generation, entry, text):
    """Construire un SEND à partir d’une saisie validée, sans l’exécuter."""
    _integer(generation, "Génération")
    kind, payload = _encode(entry, text)
    return f"BRIDGE SEND {generation} {_hex(entry.path)} {kind} {payload}"


def _decode(kind, payload):
    if not isinstance(kind, str) or kind not in KINDS or not isinstance(payload, str):
        raise ValueError("Type de paramètre inconnu.")
    if kind in VECTORS:
        return tuple(catalog._scalar("f", v) for v in catalog.float_arguments(VECTORS[kind], payload))
    if kind in ("T", "B", "IMP"):
        if payload != "-":
            raise ValueError("Balise sans argument attendue.")
        return None if kind == "IMP" else kind == "T"
    if kind == "S":
        payload = "" if payload == "-" else _unhex(payload, catalog.MAX_STRING)
    return catalog.validate_text(catalog.Entry("/osc", KINDS[kind], 2), payload)


def _endpoint(token):
    if not isinstance(token, str) or len(token) > 89 or token.count(":") != 3:
        raise ValueError("Identifiant de contrat incorrect.")
    version, ip, port, digest = token.split(":")
    if version != "Q1" or ip != catalog._ip(ip) or not re.fullmatch("[0-9A-F]{64}", digest):
        raise ValueError("Identifiant de contrat Q1 incorrect.")
    return ip, _decimal(port, "Port UDP", 1, 65535)


@dataclass(frozen=True)
class Binding:
    index: int
    path: str
    kind: str
    payload: str
    token: str = "-"

    def __post_init__(self):
        _integer(self.index, "Index", 1, LIMIT)
        catalog._path(self.path)
        value = self.value
        if self.kind in VECTORS:
            if self.path in SHORTCUTS:
                raise ValueError("Méthode réservée à un argument scalaire.")
            payload = ",".join(format(n, ".9g") for n in value)
        elif self.kind == "I":
            payload = str(value)
        elif self.kind == "F":
            payload = format(value, ".9g")
        elif self.kind == "S":
            payload = _hex(value) or "-"
        else:
            payload = "-"
        object.__setattr__(self, "payload", payload)
        if self.token != "-":
            _endpoint(self.token)

    @property
    def value(self):
        return _decode(self.kind, self.payload)

    @property
    def text(self):
        value = self.value
        if value is None:
            return ""
        if type(value) is bool:
            return "Vrai" if value else "Faux"
        if self.kind in VECTORS:
            return ",".join(str(n) for n in value)
        return str(value)


def _identity(source):
    if not isinstance(source, catalog.Catalog):
        raise ValueError("Un catalogue OSCQuery est nécessaire.")
    host = source.host
    if (not host.verified or not host.name or host.transport != "UDP" or host.ip != host.osc_ip
            or host.osc_ip != catalog._ip(host.osc_ip) or ":" in host.osc_ip):
        raise ValueError("Identité OSCQuery IPv4 UDP non vérifiée.")
    catalog._port(host.osc_port)
    catalog._port(host.port)
    return host


def _semantic(kind):
    return "T" if kind == "F" else kind


def _metadata(value):
    # Les bornes publiées ne sont pas arrondies à la précision du paquet.
    if type(value) is float:
        return (value or 0.0).hex()
    return value


def _argument(binding):
    if binding.kind in VECTORS:
        return struct.pack(">" + VECTORS[binding.kind], *binding.value).hex().upper()
    if binding.kind == "F":
        return struct.pack(">f", binding.value).hex().upper()
    if binding.kind == "I":
        return struct.pack(">i", binding.value).hex().upper()
    return binding.payload


def _token(host, entry, binding):
    choices = None if entry.values is None else [_metadata(v) for v in sorted(entry.values)]
    fields = [
        "Lanterne/Q1",
        [host.ip, host.port, host.name, host.osc_ip, host.osc_port, host.transport],
        [entry.path, _semantic(entry.kind), entry.access, _metadata(entry.minimum),
         _metadata(entry.maximum), choices, entry.unit, entry.extended_type, entry.critical],
        [binding.index, binding.kind, _argument(binding)],
    ]
    if entry.kind in catalog.FLOAT_METHODS:
        fields.append([[_metadata(a.minimum), _metadata(a.maximum),
                        None if a.values is None else [_metadata(v) for v in sorted(a.values)],
                        a.unit, a.extended_type, a.clipmode] for a in entry.arguments])
    encoded = json.dumps(fields, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    digest = sha256(encoded.encode("ascii")).hexdigest().upper()
    return f"Q1:{host.osc_ip}:{host.osc_port}:{digest}"


def prepare(source, index, path, text):
    """Conserver un paramètre vérifié dans le spectacle, sans droit de diffusion."""
    host = _identity(source)
    entry = compatible(source.entries.get(catalog._path(path)))
    binding = Binding(index, path, *_encode(entry, text))
    return replace(binding, token=_token(host, entry, binding))


@dataclass(frozen=True)
class Resolution:
    binding: Binding
    reason: str

    @property
    def compatible(self):
        return not self.reason


def resolve(binding, source):
    """Une compatibilité autorise seulement à préparer une demande de confirmation."""
    if not isinstance(binding, Binding):
        raise ValueError("Paramètre de cue illisible.")
    try:
        if binding.token == "-":
            raise ValueError("Aperçu seul. Recréer la ligne depuis un catalogue vérifié.")
        host = _identity(source)
        if _endpoint(binding.token) != (host.osc_ip, host.osc_port):
            raise ValueError("Destination UDP modifiée.")
        entry = compatible(source.entries.get(binding.path))
        if _semantic(entry.kind) != _semantic(KINDS[binding.kind]):
            raise ValueError("Type modifié.")
        value = binding.value
        catalog.validate(entry, value)
        if binding.path in SHORTCUTS:
            catalog.validate(SHORTCUTS[binding.path], value)
        if _token(host, entry, binding) != binding.token:
            raise ValueError("Identité, contrat ou paramètre modifié. Vérifier et recréer la ligne.")
    except ValueError as exc:
        return Resolution(binding, str(exc))
    return Resolution(binding, "")


def _check_rows(cue, identity, revision, rows, start, total):
    _address(cue)
    _integer(identity, "Identité de cue")
    _integer(revision, "Révision")
    _integer(total, "Effectif", 0, LIMIT)
    if not identity and total:
        raise ValueError("Paramètres associés à une cue absente.")
    if not isinstance(rows, tuple):
        raise ValueError("Lignes immuables attendues.")
    previous = 0
    for position, row in enumerate(rows, start):
        if (not isinstance(row, Binding) or row.index <= previous
                or not position < row.index <= LIMIT - total + position + 1):
            raise ValueError("Index de paramètres dupliqués, désordonnés ou incohérents.")
        previous = row.index


@dataclass(frozen=True)
class Page:
    cue: str
    identity: int
    revision: int
    start: int
    total: int
    rows: tuple[Binding, ...]

    def __post_init__(self):
        _integer(self.start, "Début", 0, LIMIT-1)
        _check_rows(self.cue, self.identity, self.revision, self.rows, self.start, self.total)
        if (self.start % PAGE or self.start and self.start >= self.total
                or len(self.rows) != min(PAGE, self.total-self.start)):
            raise ValueError("Position ou nombre de lignes incohérent.")


@dataclass(frozen=True)
class Snapshot:
    cue: str
    identity: int
    revision: int
    rows: tuple[Binding, ...]

    def __post_init__(self):
        if not isinstance(self.rows, tuple):
            raise ValueError("Lignes immuables attendues.")
        _check_rows(self.cue, self.identity, self.revision, self.rows, 0, len(self.rows))

    @property
    def exists(self):
        return self.identity != 0


def mapview(cue, start, tag):
    _integer(start, "Début", 0, LIMIT-1)
    if start % PAGE:
        raise ValueError("Début de page attendu.")
    return f"MAPVIEW {_address(cue)} {start} {_integer(tag, 'Requête')}"


def _field(item, name):
    key, sep, value = item.partition("=")
    if not sep or key != name:
        raise ValueError(f"Champ {name} absent.")
    return value


def _row(item):
    fields = item.split("@")
    if len(fields) != 5:
        raise ValueError("Ligne de paramètre incomplète.")
    index, path, kind, payload, token = fields
    return Binding(_decimal(index, "Index", 1, LIMIT), _unhex(path, catalog.MAX_PATH), kind, payload, token)


def read_page(msg, cue, start, tag):
    """Lecture d’une page identifiée, sans accepter les échos d’une ancienne requête."""
    mapview(cue, start, tag)
    if (not isinstance(msg, str) or len(msg) > 34000 or not msg.isascii()
            or not msg.isprintable() or "  " in msg):
        raise ValueError("Réponse MAPVIEW illisible ou trop longue.")
    fields = msg.split(" ")
    if not 9 <= len(fields) <= 9 + PAGE or fields[:3] != ["OK", "MAPVIEW", f"#{tag}"]:
        raise ValueError("Réponse MAPVIEW absente ou numéro de requête incorrect.")
    if _field(fields[3], "cue") != cue or _field(fields[6], "start") != str(start):
        raise ValueError("Adresse ou page différente de la demande.")
    exists = _decimal(_field(fields[4], "exists"), "Présence", 0, 1)
    identity = _decimal(_field(fields[5], "identity"), "Identité")
    total = _decimal(_field(fields[7], "total"), "Effectif", 0, LIMIT)
    revision = _decimal(_field(fields[-1], "revision"), "Révision")
    if bool(identity) != bool(exists):
        raise ValueError("Identité de cue incohérente.")
    return Page(cue, identity, revision, start, total, tuple(_row(item) for item in fields[8:-1]))


def assemble(pages):
    if (not isinstance(pages, (tuple, list)) or not 1 <= len(pages) <= LIMIT // PAGE
            or any(not isinstance(p, Page) for p in pages)):
        raise ValueError("Pages MAPVIEW absentes ou invalides.")
    first = pages[0]
    if len(pages) != max(1, (first.total + PAGE - 1) // PAGE):
        raise ValueError("Nombre de pages incorrect.")
    rows = []
    for part in pages:
        if (part.cue, part.identity, part.revision, part.total, part.start) != (
                first.cue, first.identity, first.revision, first.total, len(rows)):
            raise ValueError("Pages incomplètes ou spectacle modifié pendant la lecture.")
        rows.extend(part.rows)
    if len(rows) != first.total:
        raise ValueError("Lecture MAPVIEW incomplète.")
    return Snapshot(first.cue, first.identity, first.revision, tuple(rows))


def _rows(snapshot):
    if not isinstance(snapshot, Snapshot) or not snapshot.exists:
        raise ValueError("Choisir une cue existante.")
    return {row.index: row for row in snapshot.rows}


def mapset(snapshot, binding, *, overwrite=False):
    rows = _rows(snapshot)
    if not isinstance(binding, Binding):
        raise ValueError("Paramètre attendu.")
    if type(overwrite) is not bool or (binding.index in rows) != overwrite:
        raise ValueError("Vérifier l’index et confirmer tout remplacement.")
    return (f"MAPEDIT {snapshot.revision} MAPSET {snapshot.cue} {binding.index} "
            f"{_hex(binding.path)} {binding.kind} {binding.payload} {binding.token}")


def mapdrop(snapshot, index):
    if _integer(index, "Index", 1, LIMIT) not in _rows(snapshot):
        raise ValueError("Paramètre absent.")
    return f"MAPEDIT {snapshot.revision} MAPDROP {snapshot.cue} {index}"


def preview(snapshot, source):
    return tuple(resolve(row, source) for row in _rows(snapshot).values())


def _timestamp(value):
    if type(value) not in (float, int) or not 0 <= value <= MAX64 or not math.isfinite(value):
        raise ValueError("Horodatage monotone invalide.")
    return value


@dataclass(frozen=True)
class Context:
    """Accord local sur une passerelle armée depuis cette identité OSCQuery."""
    host: catalog.Host
    generation: int
    read_at: float

    def __post_init__(self):
        if not isinstance(self.host, catalog.Host):
            raise ValueError("Une identité OSCQuery est requise.")
        _integer(self.generation, "Génération", 1)
        _timestamp(self.read_at)


def context(status, bound, authorized_generation, read_at):
    """Convertir l’état du pupitre, sans accepter la saisie manuelle ni une autre génération."""
    if (getattr(status, "state", None) != "ARMED" or getattr(bound, "mode", None) != "OSCQuery"
            or not isinstance(getattr(bound, "host", None), catalog.Host)):
        raise ValueError("Passerelle OSCQuery armée et confirmée requise.")
    generation = _integer(authorized_generation, "Génération autorisée", 1)
    host = bound.host
    if (status.generation != generation or (status.ip, status.port) != (bound.ip, bound.port)
            or (bound.ip, bound.port) != (host.osc_ip, host.osc_port)):
        raise ValueError("La cible armée a changé.")
    return Context(host, generation, read_at)


@dataclass(frozen=True)
class Intent:
    snapshot: Snapshot
    context: Context
    indices: tuple[int, ...]
    created: float


def request(snapshot, source, target, indices, *, now=None):
    """Premier appui. Uniquement une intention, sans commande transmissible."""
    rows = _rows(snapshot)
    if not isinstance(target, Context) or _identity(source) != target.host:
        raise ValueError("L’identité lue diffère de la destination confirmée.")
    stamp = _timestamp(time.monotonic() if now is None else now)
    if not 0 <= stamp - target.read_at < LIFETIME:
        raise ValueError("Identité expirée. Relire le catalogue et vérifier la cible.")
    if not isinstance(indices, (list, tuple)) or not 1 <= len(indices) <= LIMIT:
        raise ValueError("Sélectionner explicitement les paramètres à activer.")
    selected = tuple(sorted(_integer(i, "Index", 1, LIMIT) for i in indices))
    if len(set(selected)) != len(selected):
        raise ValueError("Index indiqué plusieurs fois.")
    for i in selected:
        if i not in rows:
            raise ValueError(f"Paramètre {i} absent.")
        result = resolve(rows[i], source)
        if not result.compatible:
            raise ValueError(f"Paramètre {i} indisponible. {result.reason}")
    return Intent(snapshot, target, selected, stamp)


def confirm(intent, snapshot, source, target, indices, *, now=None):
    """Second appui explicite après relecture du contexte. La génération reste vérifiée par Rust."""
    if not isinstance(intent, Intent):
        raise ValueError("Confirmation sans demande préalable.")
    updated = request(snapshot, source, target, indices, now=now)
    if not 0 <= updated.created - _timestamp(intent.created) < CONFIRMATION:
        raise ValueError("Demande de confirmation expirée.")
    if updated != replace(intent, created=updated.created):
        raise ValueError("La cue, ses paramètres ou la cible ont changé. Reprendre la confirmation.")
    rows = _rows(snapshot)
    grants = " ".join(f"{i}@{rows[i].token}" for i in updated.indices)
    return f"BRIDGE MAP {target.generation} {snapshot.revision} {snapshot.cue} {snapshot.identity} {grants}"


def unmap(generation, cue=None):
    """Révocation utilisable même sans catalogue ni accord local."""
    prefix = f"BRIDGE UNMAP {_integer(generation, 'Génération')}"
    return prefix if cue is None else f"{prefix} {_address(cue)}"


def mapped(cue, tag):
    """Lire les indices admis pour une seule cue sans modifier l’autorisation."""
    return f"BRIDGE MAPPED {_integer(tag, 'Requête')} {_address(cue)}"


def admitted(msg, snapshot, generation, tag):
    rows = _rows(snapshot)
    mapped(snapshot.cue, tag)
    _integer(generation, "Génération")
    if not isinstance(msg, str) or len(msg) > 512 or not msg.isascii() or not msg.isprintable():
        raise ValueError("Lecture des admissions illisible.")
    parts = msg.split(" ")
    if (len(parts) != 8 or parts[:4] != ["OK", "BRIDGE", "MAPPED", f"#{tag}"]
            or parts[4] != f"generation={generation}" or parts[5] != f"cue={snapshot.cue}"):
        raise ValueError("État, cue ou requête différents. Actualiser la passerelle.")
    identity = _decimal(_field(parts[6], "identity"), "Identité")
    raw = _field(parts[7], "indices")
    if not identity and raw == "-":
        return frozenset()
    if identity != snapshot.identity:
        raise ValueError("Cue réaffectée. Actualiser les paramètres.")
    indices = [_decimal(i, "Index", 1, LIMIT) for i in raw.split(",")]
    if (indices != sorted(set(indices)) or any(i not in rows or rows[i].token == "-" for i in indices)):
        raise ValueError("Admissions différentes du contenu enregistré. Actualiser la cue.")
    return frozenset(indices)
