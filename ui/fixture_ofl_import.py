"""Données OFL issues de codeload. Aucun accès au disque, au réseau ou au pupitre."""

from dataclasses import dataclass
import hashlib
import json
import math
import re
import tarfile
import zlib

if __package__:
    from . import fixture_ofl_projection as projection
else:
    import fixture_ofl_projection as projection


MAX_ARCHIVE = 8 * 1024 * 1024
MAX_TAR = 32 * 1024 * 1024
MAX_DOCUMENT = 256 * 1024
MAX_MEMBERS, MAX_FIXTURES, MAX_MODES = 4096, 2048, 8192
MAX_WORK = 3_000_000
SOURCE = "https://github.com/OpenLightingProject/open-fixture-library/tree/"
# Exact MIT text in fixture_ofl.LICENSE, copyright 2017 Florian & Felix Edelmann.
# Do not import the generated data here. The builder can recreate it from scratch.
LICENSE_SHA256 = "79d4cf74be73f70a5e6469e0b612179d89328b0a7acad75bb8770e65432c85c5"
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_LEGACY = {"contest/irledflat-5x12SIXb", *(f"etc/fos4P{kind}{n}" for kind in "DL" for n in (8, 16, 24))}
_SCHEMA = "https://raw.githubusercontent.com/OpenLightingProject/open-fixture-library/master/schemas/"
_INVALID = "Données OFL invalides ou incompatibles."


@dataclass(frozen=True)
class Catalog:
    commit: str
    sha256: str
    source: str
    license: str
    modes: tuple
    unsupported: tuple
    credits: tuple


def _require(ok, message=_INVALID):
    if not ok:
        raise ValueError(message)


def _inflate(blob):
    _require(type(blob) is bytes and 0 < len(blob) <= MAX_ARCHIVE, "Taille de l’archive OFL hors limites.")
    stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        body = stream.decompress(blob, MAX_TAR + 1)
    except zlib.error:
        raise ValueError("Archive gzip OFL invalide.") from None
    _require(stream.eof and not stream.unused_data and not stream.unconsumed_tail
             and len(body) <= MAX_TAR and len(body) % 512 == 0,
             "Archive OFL tronquée, concaténée ou trop volumineuse.")
    return body


def _key(key):
    parts = key.split("/")
    return len(parts) == 2 and (key in _LEGACY or all(_SLUG.fullmatch(k) for k in parts))


def _members(blob, commit):
    """Read checksummed ustar headers, never resolve links or process tar extensions."""
    _require(type(commit) is str and re.fullmatch("[a-f0-9]{40}", commit), "Commit OFL complet attendu.")
    root = "open-fixture-library-" + commit
    body = _inflate(blob)
    pos = 0
    seen, files, folders, payload = set(), set(), set(), {}
    for index in range(MAX_MEMBERS + 1):
        header = body[pos:pos+512]
        if header == bytes(512):
            _require(len(body)-pos >= 1024 and not body[pos:].strip(b"\0"), "Fin de l’archive OFL invalide.")
            return payload
        _require(len(header) == 512 and header[257:265] == b"ustar\x0000"
                 and header[156:157] in (tarfile.REGTYPE, tarfile.DIRTYPE, tarfile.XGLTYPE)
                 and not header[157:257].strip(b"\0"), "Entrée tar OFL interdite.")
        try:
            entry = tarfile.TarInfo.frombuf(header, "ascii", "strict")
        except (tarfile.TarError, UnicodeError, ValueError, OverflowError):
            raise ValueError("En-tête tar OFL invalide.") from None
        start = pos + 512
        end = start + entry.size
        pos = (end + 511) // 512 * 512
        _require(0 <= entry.size <= 4*1024*1024 and pos <= len(body) and not body[end:pos].strip(b"\0")
                 and not entry.mode & 0o7000,
                 "Taille d’entrée OFL invalide.")
        # Git archive uses one global comment. No 'path', 'linkpath', 'size'
        # or per-file PAX records are interpreted, even for non-fixture data.
        if entry.type == tarfile.XGLTYPE:
            _require(not index and entry.name in ("pax_global_header", "././@PaxHeader")
                     and body[start:end] == f"52 comment={commit}\n".encode("ascii"),
                     "Provenance OFL incohérente.")
            continue
        parts = entry.name.split("/")
        path = entry.name.casefold()
        _require(parts[0] == root and len(parts) <= 24 and path not in seen
                 and all(s not in (".", "..") and re.fullmatch(r"[a-zA-Z0-9_.-]+", s) for s in parts)
                 and b"\0" not in header[:100].rstrip(b"\0") and b"\0" not in header[345:500].rstrip(b"\0"),
                 "Chemin OFL inattendu ou en double.")
        seen.add(path)
        for parent in range(1, len(parts)):
            folder = "/".join(parts[:parent]).casefold()
            _require(folder not in files, "Un fichier OFL masque un dossier.")
            folders.add(folder)
        name = "/".join(parts[1:])
        if entry.isdir():
            _require(not entry.size)
            continue
        _require(name and path not in folders, "Collision de chemins OFL.")
        files.add(path)
        if name == "LICENSE" or name == "fixtures/manufacturers.json":
            key = name
        elif parts[1].casefold() == "fixtures":
            _require(name.startswith("fixtures/") and name.endswith(".json") and _key(name[9:-5]),
                     "Identifiant de fiche OFL invalide.")
            key = name[9:-5]
        else:
            continue
        _require(0 < entry.size <= MAX_DOCUMENT, "Fiche OFL trop volumineuse ou vide.")
        payload[key] = body[start:end]
    raise ValueError("Trop d’entrées dans l’archive OFL.")


def _object(pairs):
    result = dict(pairs)
    _require(len(pairs) == len(result), "Champ JSON OFL en double.")
    return result


def _number(token):
    _require(len(token) <= 32, "Valeur numérique OFL excessive.")
    return int(token) if token.lstrip("-").isdecimal() else float(token)


def _nodes(value, depth=0, field=""):
    _require(depth <= 12, "Imbrication JSON OFL excessive.")
    if isinstance(value, dict):
        return 1 + sum(_nodes(k, depth+1) + _nodes(v, depth+1, k) for k, v in value.items())
    if isinstance(value, list):
        return 1 + sum(_nodes(item, depth+1) for item in value)
    if isinstance(value, str):
        text = value.replace("\n", " ").replace("\r", " ").replace("\t", " ") if field == "comment" else value
        _require(text.isprintable() and len(text.encode("utf-8")) <= 4096, "Texte OFL illisible ou trop long.")
    if type(value) in (float, int):
        _require(-10**12 <= value <= 10**12, "Valeur numérique OFL hors limites.")
    return 1


def _document(data):
    try:
        doc = json.loads(data.decode("utf-8"), object_pairs_hook=_object, parse_int=_number, parse_float=_number)
    except (UnicodeError, RecursionError, json.JSONDecodeError):
        raise ValueError("Document JSON OFL illisible.") from None
    _require(isinstance(doc, dict) and _nodes(doc) <= 32768, "Structure JSON OFL trop grande ou invalide.")
    return doc


def _text(value):
    _require(type(value) is str and value.strip() and value.isprintable()
             and len(value.encode("utf-8")) <= 192, "Libellé OFL invalide.")


def _identity(value):
    _text(value)
    _require(any(c.isalnum() for c in value), "Nom de fabricant, de modèle ou de mode OFL invalide.")


def _list(items, limit):
    _require(type(items) is list and 1 <= len(items) <= limit)
    return items


def _schema(doc, kind):
    if "$schema" in doc:
        _require(doc["$schema"] == _SCHEMA + kind + ".json", "Schéma OFL non reconnu.")


_CAPABILITIES = frozenset("""
    BeamAngle BeamPosition BladeInsertion BladeRotation BladeSystemRotation ColorIntensity ColorPreset
    ColorTemperature Effect EffectDuration EffectParameter EffectSpeed Focus Fog FogOutput FogType Frost
    FrostEffect Generic Intensity Iris IrisEffect Maintenance NoFunction Pan PanContinuous PanTiltSpeed
    Prism PrismRotation Rotation ShutterStrobe SoundSensitivity Speed StrobeDuration StrobeSpeed Tilt
    TiltContinuous Time WheelRotation WheelShake WheelSlot WheelSlotRotation Zoom
""".split())
_CHANNEL = {"capability", "capabilities", "defaultValue", "highlightValue", "name", "precedence",
            "fineChannelAliases", "dmxValueResolution", "constant"}
_CAP_FIELDS = frozenset("""
    angle angleEnd angleStart blade brightness brightnessEnd brightnessStart color colorTemperature
    colorTemperatureEnd colorTemperatureStart colors colorsEnd colorsStart comment distance distanceEnd
    distanceStart dmxRange duration durationEnd durationStart effectName effectPreset fogOutput
    fogOutputEnd fogOutputStart fogType frostIntensity frostIntensityEnd frostIntensityStart helpWanted
    hold horizontalAngle horizontalAngleEnd horizontalAngleStart insertionEnd insertionStart isShaking
    menuClick openPercent openPercentEnd openPercentStart parameter parameterEnd parameterStart
    randomTiming shakeAngle shakeAngleEnd shakeAngleStart shakeSpeed shakeSpeedEnd shakeSpeedStart
    shutterEffect slotNumber slotNumberEnd slotNumberStart soundControlled soundSensitivity
    soundSensitivityEnd soundSensitivityStart speed speedEnd speedStart switchChannels time timeEnd
    timeStart type verticalAngle verticalAngleEnd verticalAngleStart wheel
""".split())
_FIXTURE = {"$schema", "name", "categories", "meta", "modes", "availableChannels", "templateChannels",
            "links", "physical", "shortName", "comment", "matrix", "wheels", "rdm", "helpWanted"}


def _channel(channel, switches):
    _require(type(channel) is dict and channel.keys() <= _CHANNEL
             and ("capability" in channel) != ("capabilities" in channel))
    aliases = channel.get("fineChannelAliases", [])
    _require(isinstance(aliases, list) and len(aliases) <= 3 and type(channel.get("constant", False)) is bool)
    for alias in aliases:
        _text(alias)
    native = 8*(len(aliases)+1)
    resolution = channel.get("dmxValueResolution", f"{native}bit")
    _require(resolution in {f"{n}bit" for n in range(8, native+1, 8)})
    levels = 1 << int(resolution[:-3])
    for key in ("defaultValue", "highlightValue"):
        value = channel.get(key, 0)
        _require((type(value) is int and 0 <= value < levels) or
                 (type(value) is str and re.fullmatch(r"(?:100|[0-9]{1,2}(?:\.[0-9]+)?)%", value)))
    caps = _list(projection.capabilities(channel), 512)
    next_level = 0
    for cap in caps:
        _require(isinstance(cap, dict) and cap.keys() <= _CAP_FIELDS and cap.get("type") in _CAPABILITIES)
        if cap["type"] == "ColorIntensity":
            _text(cap["color"])
        for key in ("comment", "helpWanted", "brightness", "brightnessStart", "brightnessEnd", "shutterEffect"):
            _require(key not in cap or type(cap[key]) is str)
        if "capabilities" in channel:
            span = cap.get("dmxRange")
            _require(type(span) is list and len(span) == 2 and all(type(n) is int for n in span)
                     and next_level == span[0] <= span[1] < levels, "Plages DMX OFL incohérentes.")
            next_level = span[1]+1
        else:
            _require("dmxRange" not in cap)
        choices = cap.get("switchChannels", {})
        _require(type(choices) is dict and len(choices) <= 32)
        for alias, name in choices.items():
            _text(alias)
            if name is not None:
                _text(name)
            switches.add(alias)
    _require(not next_level or next_level == levels, "Plages DMX OFL incomplètes.")
    return len(caps)


def _matrix(matrix):
    _require(type(matrix) is dict and matrix.keys() <= {"pixelGroups", "pixelKeys", "pixelCount"}
             and ("pixelCount" in matrix) != ("pixelKeys" in matrix))
    groups = matrix.get("pixelGroups", {})
    _require(type(groups) is dict and len(groups) <= 128)
    cost = 0
    for name, cells in groups.items():
        _text(name)
        if isinstance(cells, list):
            cost += len(cells)
            for cell in cells:
                _text(cell)
        else:
            _require(cells == "all" or type(cells) is dict)
    if "pixelCount" in matrix:
        axes = _list(matrix["pixelCount"], 3)
        _require(len(axes) == 3 and all(type(n) is int and n >= 1 for n in axes)
                 and math.prod(axes) <= 4096)
    else:
        for layer in _list(matrix["pixelKeys"], 512):
            for row in _list(layer, 512):
                for key in _list(row, 512):
                    cost += 1
                    if key is not None:
                        _text(key)
    return cost


def _mode(mode):
    _require(isinstance(mode, dict) and mode.keys() <= {"name", "shortName", "rdmPersonalityIndex",
                                                         "physical", "channels"})
    _identity(mode["name"])
    if "shortName" in mode:
        _text(mode["shortName"])
    for item in _list(mode["channels"], 512):
        if isinstance(item, dict):
            _require(item.keys() == {"insert", "channelOrder", "repeatFor", "templateChannels"})
            repeat = item["repeatFor"]
            if isinstance(repeat, list):
                for name in _list(repeat, 512):
                    _text(name)
            for name in _list(item["templateChannels"], 512):
                if name is not None:
                    _text(name)
        elif item is not None:
            _text(item)


def _fixture(fixture):
    _schema(fixture, "fixture")
    _require(fixture.keys() <= _FIXTURE)
    for author in _list(fixture["meta"]["authors"], 32):
        _text(author)
    categories = _list(fixture["categories"], 32)
    _require(set(categories) <= projection.LIGHTS | {"Other", "Effect", "Laser", "Smoke", "Fan", "Hazer"})
    modes = _list(fixture["modes"], 256)
    cost = _matrix(fixture["matrix"]) if "matrix" in fixture else 0
    for mode in modes:
        _mode(mode)
    wheels = fixture.get("wheels", {})
    _require(type(wheels) is dict and len(wheels) <= 64)
    slots = 0
    for name, wheel in wheels.items():
        _text(name)
        for slot in _list(wheel["slots"], 256):
            _text(slot["type"])
            slots += 1
    simple, templates = fixture.get("availableChannels", {}), fixture.get("templateChannels", {})
    _require(isinstance(simple, dict) and isinstance(templates, dict) and 1 <= len(simple)+len(templates) <= 256)
    switches, count = set(), 0
    for block in simple, templates:
        for name, channel in block.items():
            _text(name)
            count += _channel(channel, switches)
    groups = len(fixture.get("matrix", {}).get("pixelGroups", {}))
    # One large mode list must not multiply a large switch or matrix into
    # an unbounded amount of work despite a small compressed archive.
    return len(modes) * (count*(len(switches)+1) + groups*len(templates) + cost
                         + (slots+1)*(len(simple)+len(templates)))


def _rows(payload, brands):
    redirects = {}
    work = modes = 0
    for key in sorted(payload):
        _require(key.split("/")[0] in brands, "Fabricant absent du registre OFL.")
        fixture = _document(payload[key])
        _identity(fixture["name"])
        if "redirectTo" in fixture:
            _schema(fixture, "fixture-redirect")
            _require(fixture.keys() <= {"$schema", "name", "reason", "redirectTo"} and
                     fixture.get("reason") in {"FixtureRenamed", "SameAsDifferentBrand"} and
                     type(fixture["redirectTo"]) is str and _key(fixture["redirectTo"]))
            redirects[key] = fixture["redirectTo"]
        else:
            work += _fixture(fixture)
            modes += len(fixture["modes"])
            _require(modes <= MAX_MODES and work <= MAX_WORK, "Catalogue OFL trop volumineux ou complexe.")
            for mode in fixture["modes"]:
                _require(1 <= projection.width(fixture, mode) <= 65535)
        yield key, fixture
    _require(all(target in payload and target not in redirects for target in redirects.values()),
             "Redirection de fiche OFL non résolue.")


def read_snapshot(blob, commit):
    """Internal input for the pinned builder. Consume the iterator completely before use."""
    payload = _members(blob, commit)
    license_data = payload.pop("LICENSE", b"")
    _require(hashlib.sha256(license_data).hexdigest() == LICENSE_SHA256, "Licence OFL absente ou modifiée.")
    _require("fixtures/manufacturers.json" in payload, "Registre des fabricants OFL manquant.")
    brands = _document(payload.pop("fixtures/manufacturers.json"))
    _schema(brands, "manufacturers")
    _require(0 < len(brands) <= 513 and 0 < len(payload) <= MAX_FIXTURES)
    for key, brand in brands.items():
        if key != "$schema":
            _require(_SLUG.fullmatch(key) and type(brand) is dict)
            _identity(brand["name"])
    return license_data.decode("utf-8"), brands, _rows(payload, brands)


def read_archive(blob: bytes, commit: str) -> Catalog:
    """Convert the whole snapshot, or raise ValueError without returning a partial result."""
    try:
        license_text, brands, rows = read_snapshot(blob, commit)
        modes, unsupported, credits = projection.project(brands, rows)
        _require(modes, "Aucun mode OFL utilisable.")
        _require(all(len(notes.encode("utf-8")) <= 1024 and notes.isprintable()
                     for *_, notes in modes), "Note de mode OFL trop longue.")
    except (KeyError, TypeError, IndexError, AttributeError, OverflowError, RecursionError, UnicodeError):
        raise ValueError(_INVALID) from None
    return Catalog(commit, hashlib.sha256(blob).hexdigest(), SOURCE + commit,
                   license_text, modes, unsupported, credits)
