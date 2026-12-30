"""Lecture stricte et indépendante de Tk de la feuille de conduite SURFACE."""
from dataclasses import dataclass
import re

if __package__:
    from . import surface_cue_number as cue_ids
    from . import profiles
else:
    import surface_cue_number as cue_ids
    import profiles

ATTRS = ("DIM", "PAN", "TILT", "R", "G", "B", "ZOOM")
RGBW_ATTRS = ATTRS + ("W",)
EMITTER_ATTRS = RGBW_ATTRS + ("A", "LIME", "UV")
_COLUMNS = {len(row): row for row in (ATTRS, RGBW_ATTRS, EMITTER_ATTRS)}
_POSITION = {name: i for i, name in enumerate(EMITTER_ATTRS)}
_DIGITS = {c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")}
_EMITTERS = re.compile(r"(?:---|[A-P][A-Za-z0-9_-]{2}){11}")
FIXTURES, POOLS, CUES = 16, 12, 8
WIDE_POOLS = 48
MAX = 2**64 - 1


@dataclass(frozen=True)
class Fixture:
    id: int
    address: int
    mode: str
    rank: int
    values: tuple[int | None, ...]
    virtual: bool = False
    cells: tuple[int, ...] = (0,) * len(ATTRS)
    name: str = ""


@dataclass(frozen=True)
class Pool:
    id: int
    group: int
    preset: str
    level: int | None
    count: int
    active: cue_ids.CueId


@dataclass(frozen=True)
class Cue:
    id: cue_ids.CueId
    name: str
    delay: int
    fade: int
    follow: int | None
    video: int | None


@dataclass(frozen=True)
class Snapshot:
    revision: int
    universe: int
    start: int
    total: int
    base: int
    sequence: int
    cue_start: int
    cue_total: int
    active: cue_ids.CueId
    mode: str
    priority: int
    fader: int
    master: int
    blind: bool
    selected: int
    first: int
    programmer: tuple[int | None, ...]
    fixtures: tuple[Fixture, ...]
    pools: tuple[Pool, ...]
    cues: tuple[Cue, ...]
    absolute: int = 0
    relative: int = 0
    inactive: int = 0
    clear: str = "EMPTY"
    muted: bool = False


def _require(ok):
    if not ok:
        raise ValueError("Réponse SURFACE incohérente")


def _number(text, high=65535, low=0):
    _require(1 <= len(text) <= 20 and text.isdecimal()
             and (text == "0" or not text.startswith("0")))
    n = int(text)
    _require(low <= n <= high)
    return n


def sampled(values):
    """SURFLAYER and older snapshots keep the original seven indices."""
    return _COLUMNS.get(len(values), ATTRS)


def level(values, attr):
    """Niveau exact de sortie ou du programmeur. None distingue l’absence du zéro."""
    index = _POSITION.get(attr)
    return values[index] if index is not None and index < len(values) else None


def visible_rgb(red=0, green=0, blue=0, white=0, amber=0, lime=0, uv=0):
    """Aperçu 16 bits avant DIM physique. Les UV ne reçoivent aucune teinte visible."""
    white, amber, lime = white or 0, amber or 0, lime or 0
    return (min(65535, (red or 0) + white + amber + lime // 2),
            min(65535, (green or 0) + white + amber // 2 + lime),
            min(65535, (blue or 0) + white))


def _levels(text, columns):
    if columns == EMITTER_ATTRS:
        # 16 bits in three digits (4 + 6 + 6). Only the entire --- is absent.
        _require(_EMITTERS.fullmatch(text))
        return tuple(None if text[i] == "-" else
                     (_DIGITS[text[i]] << 12) | (_DIGITS[text[i+1]] << 6) | _DIGITS[text[i+2]]
                     for i in range(0, len(text), 3))
    if columns == RGBW_ATTRS:
        _require(re.fullmatch(r"(?:[0-9A-F]{4}|----){8}", text))
        return tuple(None if text[i] == "-" else int(text[i:i+4], 16)
                     for i in range(0, 32, 4))
    parts = text.split(",")
    _require(len(parts) == len(ATTRS))
    return tuple(None if v == "-" else _number(v) for v in parts)


def _label(text):
    if text == "-":
        return ""
    _require(re.fullmatch(r"(?:[0-9A-F]{2}){1,80}", text))
    label = bytes.fromhex(text).decode("utf-8")
    _require(label == label.strip() and not re.search(
        r"[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]", label))
    return label


def _fixture(row, selected, layers, columns):
    kind, ident, address, mode, rank, values, *names = row.split("@")
    _require(len(names) <= 1 and names != ["-"])
    _require(kind == "F" and (mode in profiles.BUILTINS or mode == "CUSTOM"))
    item = Fixture(_number(ident, low=1), _number(address, 512, 1), mode,
                   _number(rank, selected), _levels(values, columns), layers[0] == "1",
                   tuple(int(code, 16) for code in layers[1:]), _label(names[0]) if names else "")
    _require(all(value is not None or status == 0 for value, status in zip(item.values, item.cells)))
    _require(not item.virtual or item.values[0] is not None)
    if any(v is not None and a in profiles.ADDITIVE for a, v in zip(columns, item.values)):
        _require(item.values[0] is not None)
    elif columns == EMITTER_ATTRS:
        _require(not item.virtual)
    if mode != "CUSTOM":
        names = set(profiles.parse(mode))
        _require(item.virtual == (bool(names & profiles.ADDITIVE) and 'DIM' not in names))
        if names & profiles.ADDITIVE:
            names.add("DIM")
        _require(all((value is not None) == (attr in names)
                     for attr, value in zip(columns, item.values)))
    return item


def _pool(row, expected):
    kind, ident, group, preset, level, count, active = row.split("@")
    _require(kind == "P" and ident == str(expected))
    if preset == "-":
        _require(level == "-")
        preset, value = "", None
    else:
        _require(preset.removeprefix("REL:") in profiles.ATTRIBUTES)
        if level.startswith("-"):
            _require(preset.startswith("REL:"))
            value = -_number(level[1:], low=1)
        else:
            value = _number(level)
    item = Pool(expected, _number(group), preset, value, _number(count),
                cue_ids.parse_wire(active, allow_zero=True))
    _require(item.count or not item.active)
    return item


def _cue(row):
    kind, ident, name, delay, fade, follow, video = row.split("@")
    _require(kind == "C")
    ms = 2**32 - 1
    return Cue(cue_ids.parse_wire(ident), _label(name), _number(delay, ms), _number(fade, ms),
               None if follow == "-" else _number(follow, ms),
               None if video == "-" else _number(video, 65536, 1))


_PAGE = "revision universe start total base sequence cue_start".split()
_STATE = "activity cells cue_total active mode priority fader master blind selected first programmer".split()


def parse(message, tag, universe, start, base, sequence, cue_start, pool_count=POOLS, *,
          rgbw=False, emitters=False):
    """Valider la réponse entière et sa destination avant de remplacer la vue."""
    _require(type(pool_count) is int and pool_count in (POOLS, WIDE_POOLS))
    _require(type(rgbw) is bool and type(emitters) is bool and not (rgbw and emitters))
    columns = EMITTER_ATTRS if emitters else RGBW_ATTRS if rgbw else ATTRS
    variant = "emitters" if emitters else "rgbw" if rgbw else None
    header = _PAGE + (["pools"] if pool_count == WIDE_POOLS else []) + ([variant] if variant else [])
    header += (["muted"] if emitters else []) + _STATE
    _require(isinstance(message, str) and 0 < len(message) < 8192 - 2
             and message.isascii() and message.isprintable())
    for value, low, high in ((tag, 1, MAX), (universe, 1, 32768), (start, 0, 65535),
                             (base, 1, 65535), (sequence, 1, 65535), (cue_start, 0, 65535)):
        _require(type(value) is int and low <= value <= high)
    words = message.split(" ")
    _require(words[:3] == ["OK", "SURFACE", f"#{tag}"] and len(words) >= 3 + len(header))
    data = {}
    for key, word in zip(header, words[3:]):
        name, sep, value = word.partition("=")
        _require(sep and name == key)
        data[key] = value
    for name, value in (("universe", universe), ("start", start), ("base", base),
                        ("sequence", sequence), ("cue_start", cue_start)):
        _require(data[name] == str(value))
    if pool_count == WIDE_POOLS:
        _require(data["pools"] == str(pool_count))
    if variant:
        _require(data[variant] == "1")
    muted = bool(_number(data.get("muted", "0"), 1))
    _require(not muted or data["blind"] == "0")
    total = _number(data["total"], 512)
    cue_total = _number(data["cue_total"])
    mode, active = data["mode"], cue_ids.parse_wire(data["active"], allow_zero=True)
    priority, fader = _number(data["priority"], 255), _number(data["fader"])
    _require(mode in ("-", "HTP", "LTP", "SWAP", "SUPER"))
    _require(mode != "-" or not (cue_total or priority or fader))
    _require(cue_total or not active)
    selected, first = _number(data["selected"]), _number(data["first"])
    programmer = _levels(data["programmer"], columns)
    _require(bool(selected) == bool(first))
    _require(first or all(value is None for value in programmer))

    rows = words[3 + len(header):]
    nf = min(FIXTURES, max(0, total - start))
    np = min(pool_count, 65536 - base)
    nc = min(CUES, max(0, cue_total - cue_start))
    _require(len(rows) == nf + np + nc)
    activity = data["activity"].split(",")
    _require(len(activity) == 4)
    absolute, relative, inactive = (_number(n, 2**32-1) for n in activity[:3])
    clear = activity[3]
    _require(clear in ("SELECTION", "ACTIVE", "ALL", "EMPTY"))
    _require(bool(selected) == (clear == "SELECTION"))
    if not selected:
        _require(bool(absolute or relative) == (clear == "ACTIVE"))
        _require(not inactive or clear != "EMPTY")
    encoded = data["cells"]
    stride = 1 + len(columns)
    _require(encoded == "-" if not nf else len(encoded) == stride*nf
             and re.fullmatch(rf"(?:[01][01245689A]{{{stride-1}}})+", encoded))
    fixtures = tuple(_fixture(row, selected, encoded[stride*i:stride*(i+1)], columns)
                     for i, row in enumerate(rows[:nf]))
    states = [cell for f in fixtures for cell in f.cells]
    _require(sum(bool(code & 1) for code in states) <= absolute)
    _require(sum(bool(code & 4) for code in states) <= relative)
    _require(sum(bool(code & 2) + bool(code & 8) for code in states) <= inactive)
    _require(len({f.id for f in fixtures}) == nf)
    ranks = [f.rank for f in fixtures if f.rank]
    _require(len(set(ranks)) == len(ranks))
    end = start
    for item in fixtures:
        _require(item.address > end and (item.id == first) == (item.rank == 1))
        end = item.address + (1 if item.mode == "CUSTOM" else profiles.span(item.mode)) - 1
        if item.id == first:
            _require(all(p is None or v is not None for p, v in zip(programmer, item.values)))
            _require(all((p is not None) == bool(cell & 3) for p, cell in zip(programmer, item.cells)))
    _require(not nf or end + total - start - nf <= 512)
    pools = tuple(_pool(row, base+i) for i, row in enumerate(rows[nf:nf+np]))
    if base <= sequence < base + np:
        pool = pools[sequence-base]
        _require((pool.count, pool.active) == (cue_total, active))
    cues = tuple(_cue(row) for row in rows[nf+np:])
    # cue_start counts rows. It is neither a cue number nor a lower bound
    # on their integer parts (the second row may already be Cue 0.002).
    if cues:
        _require(cue_ids.ordinal(cues[0].id) > cue_start)
        _require(all(a.id < b.id for a, b in zip(cues, cues[1:])))
        remaining = cue_total - cue_start - nc
        _require(cue_ids.ordinal(cues[-1].id) + remaining <= cue_ids.ordinal(65535))
    if active and cues and active not in {cue.id for cue in cues}:
        _require((active < cues[0].id and cue_start > 0)
                 or (active > cues[-1].id and cue_start + nc < cue_total))
    return Snapshot(_number(data["revision"], MAX), universe, start, total, base, sequence,
                    cue_start, cue_total, active, mode, priority, fader,
                    _number(data["master"]), bool(_number(data["blind"], 1)),
                    selected, first, programmer, fixtures, pools, cues, absolute, relative, inactive, clear, muted)
