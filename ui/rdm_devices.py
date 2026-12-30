"""Inventaire USB RDM et proposition de patch locale. Aucune opération de transport."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import re

if __package__:
    from . import fixture_library as lib
else:
    import fixture_library as lib


MAX = (1 << 64) - 1
LIMIT = 128
# The largest record has a 12-digit UID, six integers, four 32-byte
# hex-encoded labels and ten delimiters. Allow for the four u64 headers.
MAX_LINE = 40960
UID = re.compile(r"[0-9A-F]{12}")
NUMBER = re.compile(r"0|[1-9][0-9]{0,4}")
TEXT = re.compile(r"(?:[0-9A-F]{2}){1,32}")
CHANNELS = re.compile(
    r"(?<![a-z0-9.])([0-9]+)[ -]*(?:ch(?:annels?)?|canal|canaux|slots?)\b"
    r"|\b(?:ch(?:annels?)?|canal|canaux|slots?)[ :-]*([0-9]+)(?![a-z0-9.])", re.I | re.ASCII,
)


@dataclass(frozen=True)
class Device:
    uid: str
    address: int
    footprint: int
    personality: int
    personalities: int
    model_id: int
    category: int
    manufacturer: str
    model: str
    label: str
    mode: str


@dataclass(frozen=True)
class Report:
    firmware: str
    incomplete: bool
    devices: tuple[Device, ...]


def _uint(value, limit, minimum=0):
    return type(value) is int and minimum <= value <= limit


def _decimal(text):
    if not NUMBER.fullmatch(text):
        raise ValueError("Nombre RDM invalide.")
    return int(text)


def _text(token):
    if token == "-":
        return ""
    if not TEXT.fullmatch(token):
        raise ValueError("Texte RDM mal encodé.")
    try:
        return bytes.fromhex(token).decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("Le texte RDM doit être en ASCII imprimable.") from None


def _valid(device):
    if (not isinstance(device, Device) or not isinstance(device.uid, str)
            or not UID.fullmatch(device.uid) or not 1 <= int(device.uid[:4], 16) <= 0x7FFF
            or device.uid[4:] == "FFFFFFFF"):
        raise ValueError("UID RDM individuel attendu.")
    for text in (device.manufacturer, device.model, device.label, device.mode):
        if (not isinstance(text, str) or len(text) > 32 or not text.isascii()
                or not text.isprintable() or text != text.strip()):
            raise ValueError("Libellé RDM illisible.")
    if (not _uint(device.model_id, 65535) or not _uint(device.category, 65535)
            or not _uint(device.personalities, 255)
            or not _uint(device.personality, device.personalities)
            or device.personality == 0 and (device.personalities or device.mode)):
        raise ValueError("Description ou personnalité RDM incohérente.")
    if not _uint(device.footprint, 512) or not _uint(device.address, 65535):
        raise ValueError("Adresse ou empreinte RDM invalide.")
    # Missing DEVICE_INFO is represented by all-zero numeric fields. With a
    # valid DEVICE_INFO, zero slots imply the distinct address sentinel 0xffff.
    if not device.footprint:
        if device.address == 0 and not (device.model_id or device.category or device.personalities):
            return
        if device.address != 65535:
            raise ValueError("Appareil RDM sans canaux incohérent.")
    elif device.address > 512:
        raise ValueError("Adresse RDM hors univers.")


def _device(word, partial):
    parts = word.split("@")
    if len(parts) != 11:
        raise ValueError("Fiche RDM incomplète.")
    device = Device(parts[0], *map(_decimal, parts[1:7]), *map(_text, parts[7:]))
    _valid(device)
    if not partial and ((device.address == 0 and device.footprint == 0)
                        or (device.footprint and device.address + device.footprint > 513)):
        raise ValueError("Relevé RDM partiel annoncé comme complet.")
    return device


def parse(message: str, tag: int, job: int, generation: int, revision: int) -> Report | None:
    """Accept only a response to this exact request, scan, connection and show."""
    if (not isinstance(message, str) or len(message) > MAX_LINE or not message.isascii()
            or not _uint(tag, MAX, 1) or not _uint(job, MAX, 1)
            or not _uint(generation, MAX) or not _uint(revision, MAX)):
        raise ValueError("Requête ou réponse RDM invalide.")
    start = f"OK USBRDM #{tag} "
    context = f"job={job} generation={generation} revision={revision}"
    if message == f"{start}RUNNING {context}":
        return None
    head = f"{start}DONE {context} fw=2."
    if not message.startswith(head):
        raise ValueError("Réponse RDM inattendue ou périmée.")
    # The literal separator rejects duplicate spaces, tabs and trailing spaces.
    values = message[len(head):].split(" ", LIMIT + 2)
    if not 2 <= len(values) <= LIMIT + 2 or values[1] not in ("partial=0", "partial=1"):
        raise ValueError("Inventaire RDM invalide.")
    minor = _decimal(values[0])
    if minor > 255:
        raise ValueError("Version du contrôleur RDM invalide.")
    partial = values[1] == "partial=1"
    devices = tuple(_device(word, partial) for word in values[2:])
    if any(a.uid >= b.uid for a, b in zip(devices, devices[1:])):
        raise ValueError("UID RDM répétés ou désordonnés.")
    return Report(f"2.{minor}", partial, devices)


@dataclass(frozen=True)
class Widget:
    major: int
    minor: int
    break_ticks: int
    mab_ticks: int
    rate: int

    @property
    def firmware(self):
        return f"{self.major}.{self.minor}"

    @property
    def capability(self):
        return {1: "DMX seul", 2: "DMX et RDM", 3: "Analyseur RDM"}.get(self.major, "À vérifier")


def widget(message: str, tag: int, job: int, generation: int, revision: int) -> Widget | None:
    """A label 3 response identifies the local widget, never a fixture on the line."""
    if (not isinstance(message, str) or len(message)>220 or not message.isascii()
            or not _uint(tag, MAX, 1) or not _uint(job, MAX, 1)
            or not _uint(generation, MAX) or not _uint(revision, MAX)):
        raise ValueError("Requête ou réponse USB invalide.")
    start = f"OK USBRDM #{tag} "
    context = f"job={job} generation={generation} revision={revision}"
    if message == f"{start}RUNNING {context}":
        return None
    head = f"{start}WIDGET {context} firmware="
    if not message.startswith(head):
        raise ValueError("Réponse du boîtier inattendue ou périmée.")
    fields = re.fullmatch(r"([0-9]+)\.([0-9]+) break=([0-9]+) mab=([0-9]+) rate=([0-9]+)",
                          message[len(head):])
    if not fields:
        raise ValueError("Paramètres du boîtier incomplets.")
    major, minor, brk, mab, rate = map(_decimal, fields.groups())
    if major > 255 or minor > 255 or not 9 <= brk <= 127 or not 1 <= mab <= 127 or rate > 40:
        raise ValueError("Paramètres du boîtier hors plage.")
    return Widget(major, minor, brk, mab, rate)


def _key(text):
    # Preserve punctuation and signs: 'R+G' / 'RG' and '1.2' / '12'
    # must not collapse to the same identity in automatic matching.
    return " ".join(text.casefold().split())


def _mode(text):
    name = _key(text)
    count = CHANNELS.fullmatch(name)
    if count:
        return f"{int(count[1] or count[2])}ch"
    return re.sub(r"(?<!\w)([0-9]+)[ -]*bits?\b", r"\1bit", name)


def _counts_agree(text, size):
    return all(int(m[1] or m[2]) == size for m in CHANNELS.finditer(text))


def _patchable(device):
    _valid(device)
    if not device.footprint or not 1 <= device.address <= 513 - device.footprint:
        raise ValueError("Départ DMX absent ou empreinte RDM hors univers.")
    if not _counts_agree(device.mode, device.footprint):
        raise ValueError("Le nombre de canaux annoncé par la personnalité RDM diffère de l’empreinte.")


@lru_cache(maxsize=4096)
def _size(model):
    return model.span


def _fits(device, model):
    return (isinstance(model, lib.Model) and bool(model.token) and not model.unavailable
            and _size(model) == device.footprint and _counts_agree(model.mode, device.footprint))


def _choice(device, model):
    _patchable(device)
    if not _fits(device, model):
        raise ValueError("Mode de bibliothèque incompatible avec l’empreinte RDM.")
    entry = lib.catalog_index().get((model.fields, model.token))
    if entry is None:
        raise ValueError("Choisis un mode de la bibliothèque actuelle.")
    return entry


def compatible(device: Device, model: lib.Model) -> bool:
    """Manual choice. Display names can differ, explicit channel counts cannot."""
    try:
        _choice(device, model)
        return True
    except (ValueError, TypeError):
        return False


@lib.cached_catalog
def _index():
    result = {}
    for model in lib.library():
        result.setdefault(tuple(map(_key, model.key)), []).append(model)
    return result


def match(device: Device, pool=None) -> lib.Model | None:
    """Propose a unique identity. Neither personality ordinal nor UID encodes a mode."""
    try:
        _patchable(device)
        key = _key(device.manufacturer), _key(device.model)
        if not all(any(c.isalnum() for c in field) for field in key):
            return None
        candidates = _index().get(key, ()) if pool is None else pool
        mode = _mode(device.mode)
        found = None
        for candidate in candidates:
            if (not isinstance(candidate, lib.Model) or tuple(map(_key, candidate.key)) != key
                    or _size(candidate) != device.footprint
                    or mode and _mode(candidate.mode) != mode):
                continue
            # Include unpatchable homonyms: filtering them first would create
            # a false unique match when the unit has not returned its mode name.
            if found is not None:
                return None
            found = candidate
        return found if _fits(device, found) else None
    except (TypeError, ValueError):
        return None


def prepare(scan, choices: list[tuple[Device, lib.Model]], universe: int) -> lib.Plan:
    """Build one revision-bound INSERT in selection order, never move a device."""
    if not _uint(universe, 32768, 1):
        raise ValueError("Univers DMX de 1 à 32768 attendu.")
    if not isinstance(choices, (list, tuple)) or not 1 <= len(choices) <= LIMIT:
        raise ValueError("Choisis de 1 à 128 appareils RDM.")
    if getattr(scan, "scene_done", None) is not True or not _uint(getattr(scan, "revision", None), MAX - 1):
        raise ValueError("Relis le patch avant d’ajouter les appareils RDM.")
    chosen = []
    seen = set()
    for pair in choices:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise ValueError("Appareil RDM et mode attendus.")
        device, model = pair
        entry = _choice(device, model)
        if device.uid in seen:
            raise ValueError("Le même UID RDM est sélectionné plusieurs fois.")
        seen.add(device.uid)
        chosen.append((device, entry))
    names = Counter(_key(d.label) for d, _ in chosen if d.label)
    used = {_key(f.name) for f in scan.fixtures.values() if f.name}
    entries = []
    fid = 1
    for device, model in chosen:
        while fid in scan.fixtures:
            fid += 1
        if fid > 65535:
            raise ValueError("Pas assez de FID disponibles.")
        label = device.label
        if not label or names[_key(label)] > 1 or _key(label) in used:
            label = f"{label or device.model or 'RDM'} [{device.uid}]"
        if _key(label) in used:
            raise ValueError("Libellé RDM déjà présent dans le patch.")
        used.add(_key(label))
        entries.append((model, label, fid, universe, device.address))
        fid += 1
    return lib.prepare(scan, entries)
