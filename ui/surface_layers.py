"""Revision-bound fixture layers. No Tk, clocks, I/O or application state."""
from dataclasses import dataclass
import re

if __package__:
    from . import surface_cue_number as cue_ids
    from . import profiles, surface_speed as speed, surface_widths as local_width, surface_steps as steps
    from .surface_data import ATTRS, FIXTURES, MAX, Snapshot, sampled
else:
    import surface_cue_number as cue_ids
    import profiles
    import surface_speed as speed
    import surface_widths as local_width
    import surface_steps as steps
    from surface_data import ATTRS, FIXTURES, MAX, Snapshot, sampled

_ORDER = ATTRS + tuple(a for a in profiles.ATTRIBUTES if a not in ATTRS)
PAGES = tuple(_ORDER[i:i+len(ATTRS)] for i in range(0, len(_ORDER), len(ATTRS)))
CUE_LAYERS = ("CUEABS", "CUEREL", "FADE", "DELAY")
LIVE_LAYERS = ("LIVEABS", "LIVEREL")
PROGRAM_TIMES = ("PFADE", "PDELAY")
_SAMPLED = (*LIVE_LAYERS, "DMX")
LAYERS = ("ABSOLUTE", "RELATIVE", *PROGRAM_TIMES, *CUE_LAYERS, "GRIDPOS", "PHASE", "SPEED", "WIDTH", "WIDTHINFO","WIDTHINFOREL",
          "TRANSITION", *steps.SLOPES, "ACCELREL", "DECELREL", "PHASEREL", "SPEEDREL", "SPEEDINFO", "SPEEDINFOREL", "TRANSITIONREL", *_SAMPLED)


@dataclass(frozen=True)
class Cell:
    text: str
    value: int | float | str | None
    source: str
    active: bool | None = None
    origin: cue_ids.CueId | None = None
    part: int | None = None
    provenance: str | None = None
    offset: int | None = None
    period_ms: int | None = None
    clock: str | None = None
    rate: int | None = None
    sequence: int | None = None
    mode: str | None = None
    priority: int | None = None
    releasing: bool | None = None
    slots: tuple[int, ...] = ()
    octets: tuple[int, ...] = ()
    velocity: speed.Speed | None = None
    steps: tuple[str, str] | None = None
    widths: local_width.Widths | None = None
    slopes: "steps.SlopeLane | None" = None
    slope_count: int = 0


@dataclass(frozen=True)
class Row:
    id: int
    address: int
    grid: tuple[int, int, int] | None
    values: tuple[Cell | None, ...]


@dataclass(frozen=True)
class Sheet:
    tag: int
    revision: int
    universe: int
    start: int
    total: int
    sequence: int
    cue: cue_ids.CueId
    layer: str
    page: int
    blind: bool
    attrs: tuple[str, ...]
    rows: tuple[Row, ...]


def _require(condition):
    if not condition:
        raise ValueError("Couche de projecteurs incohérente ou périmée.")


def _validate(tag, snapshot, layer, cue, page):
    _require(isinstance(snapshot, Snapshot) and isinstance(layer, str) and layer.isascii())
    layer = layer.upper()
    _require(layer in LAYERS)
    for value, low, high in (
        (tag, 1, MAX), (snapshot.revision, 0, MAX), (snapshot.universe, 1, 32768),
        (snapshot.start, 0, 65535), (snapshot.total, 0, 512), (snapshot.sequence, 1, 65535),
        (page, 0, len(PAGES) - 1),
    ):
        _require(type(value) is int and low <= value <= high)
    _require(cue_ids.valid(cue, allow_zero=True))
    _require((cue != 0) == (layer in CUE_LAYERS))
    _require(len(snapshot.fixtures) == min(FIXTURES, max(0, snapshot.total - snapshot.start)))
    return layer


def request(tag, snapshot, layer, cue=0, page=0):
    """The caller owns the tag and must discard the page when SURFACE changes."""
    layer = _validate(tag, snapshot, layer, cue, page)
    # CUES3 suffix belongs after the page when the engine supports it.
    return (f"SURFLAYER {tag} {snapshot.revision} {snapshot.universe} {snapshot.start} "
            f"{snapshot.sequence} {cue} {layer} {page}")


def _uint(word, high=65535, low=0):
    _require(re.fullmatch(r"0|[1-9][0-9]{0,9}", word))
    value = int(word)
    _require(low <= value <= high)
    return value


def _signed(word):
    return -_uint(word[1:], low=1) if word.startswith("-") else _uint(word)


def _parts(word, n, sep=":"):
    fields = word.split(sep)
    _require(len(fields) == n)
    return fields


def _source(word, relative):
    if word == "V":
        return "FIXED", None
    if word.startswith("P"):
        ident, offset = _parts(word[1:], 2, "/")
        return f"P{_uint(ident, low=1)}", _signed(offset)
    if word == "H" and not relative:
        return "PHASER", None
    _require(word.startswith("C"))
    return f"CYCLE{_uint(word[1:], low=1)}", None


def _level(layer, kind, raw, active=None, origin=None, part=None, provenance=None):
    relative = layer in ("RELATIVE", "CUEREL")
    source, offset = _source(kind, relative)
    if provenance and provenance != "MANUAL":
        _require(offset is not None)
    if origin and (kind == "H" or kind.startswith("C")):
        _require(raw == "-")
        return Cell("PHASER" if kind == "H" else kind, None, source, active, origin, part, provenance)
    value = _signed(raw) if relative else _uint(raw)
    return Cell(str(value), value, source, active, origin, part, provenance, offset)


def _movement(layer, active, kind, args):
    _require(kind == "H" or kind.startswith("C"))
    source, _ = _source(kind, layer.endswith("REL"))
    if layer.removesuffix("REL") in steps.SLOPES:
        if kind.startswith("C"):
            count, base, pins = _parts(args, 3)
            count = _uint(count, 64, 2)
            lane = steps.SlopeLane.read(base, pins, sheet=True)
            return Cell(lane.compact(count), args, source, active, slopes=lane, slope_count=count)
        _require(kind == "H" and not layer.endswith("REL"))
        pair = tuple(steps.Slope.read(raw).label() for raw in _parts(args, 2, "/"))
        return Cell("/".join(pair), args, source, active, steps=pair)
    if layer.startswith("SPEEDINFO"):
        fields = args.split(":")
        _require(len(fields) in (5, 6))
        explicit = None
        if len(fields) == 6:
            measure = fields.pop(2)
            _require(measure.startswith("M"))
            explicit = _uint(measure[1:], 64, 1)
        size, bpm, period, scale, clock = fields
        size = _uint(size, 64, 2)
        amount = _uint(bpm, speed.TOP) or None
        period = _uint(period, 2**32-1, 2 if kind == "H" else 1)
        _require(clock in speed.MASTERS and (kind != "H" or clock == "FREE" and size == 2))
        _require((clock == "TC") == (scale == "-") and (clock != "FREE" or scale == "100"))
        rate = None if scale == "-" else _uint(scale, 1600)
        _require(period >= size)
        value = speed.Speed(period, size, amount, clock, rate, kind, 1 if active else 2, explicit)
        return Cell(value.readout("BPM"), value.local, source, active, period_ms=period,
                    clock=clock, rate=rate, velocity=value)
    if layer.startswith("SPEED"):
        period, rate, clock = _parts(args, 3)
        # The historic readout now also covers a one-beat loop and long,
        # expanded native cycles. The base duration in SPEEDINFO is unchanged.
        _require(re.fullmatch(r"[1-9][0-9]{0,11}", period))
        period = int(period)
        _require(period <= (2**32-1)*32)
        if kind == "H":
            _require(clock == "FREE")
        if clock == "TC":
            _require(rate == "-")
            return Cell("TC", None, source, active, period_ms=period, clock=clock)
        if clock == "FREE":
            _require(rate == "100")
        else:
            _require(re.fullmatch(r"SYNC(?:[1-9]|1[0-6])", clock))
        rate = _uint(rate, 1600)
        hz = 10 * rate / period
        return Cell(f"{hz:.4g} Hz", hz, source, active, period_ms=period, clock=clock, rate=rate)
    if layer in ("WIDTHINFO","WIDTHINFOREL") and kind.startswith("C"):
        settings=local_width.sheet(args)
        return Cell(settings.cell(),None,source,active,widths=settings)
    if layer in ("WIDTH", "WIDTHINFO"):
        _require(kind == "H")
        if args.startswith("W"):
            match = re.fullmatch(r"W([0-9]+)/([0-9]+):([0-9]+)", args)
            _require(match)
            first, recorded, beats = match.groups()
            reference = _uint(recorded, 64, 1)
            measure = _uint(beats, 64, 1)
            numerator = _uint(first, 100 * reference) * measure
            value = numerator / reference
            rest = (100 * reference * measure - numerator) / reference
            pair = tuple(f"{v:.2f}".rstrip("0").rstrip(".") for v in (value, rest))
            return Cell("/".join(pair), value, source, active, steps=pair)
        _require(layer == "WIDTH")
        value = _uint(args, 99, 1)
        return Cell(f"{value}%", value, source, active)
    if layer.startswith("PHASE"):
        value = _uint(args, 359)
        return Cell(f"{value}°", value, source, active)
    if kind.startswith("C") and layer.startswith("TRANSITION"):
        if args in ("INMIX", "OUTKEEP"):
            return Cell("In Mix" if args == "INMIX" else "Keep", args, source, active)
        if args.startswith("IN") and args != "IN":
            percent = _uint(args[2:], 100)
            return Cell(f"{percent}%", args, source, active)
    if kind == "H" and args.startswith("IN"):
        values = args[2:].split("/")
        _require(len(values) == 2)
        a, b = (_uint(s, 100) for s in values)
        return Cell(f"{a}/{b}", args, source, active, steps=(str(a),str(b)))
    allowed = ("SMOOTH", "CHASE") if kind == "H" else ("CUT", "LIN", "IN", "OUT", "EASE", "SINE", "MIXED")
    _require(args in allowed)
    return Cell(args, args, source, active)


def _cell(token, layer, cue):
    if token == "-":
        return None
    if token == "?":
        _require(layer in CUE_LAYERS or layer in _SAMPLED)
        return Cell("?", None, "LIMIT")
    if layer in LIVE_LAYERS:
        sequence, origin, mode, priority, release, raw = _parts(token, 6)
        sequence = _uint(sequence, low=1)
        _require(mode in ("HTP", "LTP", "SWAP", "SUPER"))
        _require(mode != "HTP" or layer == "LIVEABS")
        value = _signed(raw) if layer == "LIVEREL" else _uint(raw)
        return Cell(str(value), value, f"SEQ{sequence}", sequence=sequence, origin=cue_ids.parse_wire(origin),
                    mode=mode, priority=_uint(priority, 255), releasing=bool(_uint(release, 1)))
    if layer == "DMX":
        parts = token.split(":")
        _require(len(parts) in (2, 4))
        slots = tuple(_uint(s, 512, 1) for s in parts[::2])
        octets = tuple(_uint(b, 255) for b in parts[1::2])
        return Cell("/".join(parts[1::2]), int.from_bytes(bytes(octets), "big"), "DMX",
                    slots=slots, octets=octets)
    if layer in ("FADE", "DELAY"):
        source, part, raw = _parts(token, 3)
        part = _uint(part, 32)
        _require(source == "KEY" or source == ("PART" if part else "CUE"))
        value = _uint(raw, 2**32-1)
        return Cell(f"{value} ms", value, source, origin=cue, part=part)
    if layer in ("CUEABS", "CUEREL"):
        origin, part, provenance, kind, raw = _parts(token, 5)
        if provenance.startswith("R"):
            row, group = _parts(provenance[1:], 2, "/")
            provenance = f"ROW{_uint(row, low=1)}/{_uint(group, low=1)}"
        else:
            _require(provenance in ("M", "K"))
            provenance = "MANUAL" if provenance == "M" else "COOKED"
        origin = cue_ids.parse_wire(origin)
        _require(origin <= cue)
        return _level(layer, kind, raw, origin=origin, part=_uint(part, 32),
                      provenance=provenance)
    parts = token.split(":", 2)
    _require(len(parts) == 3 and parts[0] in ("1", "2"))
    active = parts[0] == "1"
    if layer in PROGRAM_TIMES:
        _require(parts[1] == "T")
        value = _uint(parts[2], 2**32-1)
        return Cell(f"{value} ms", value, "Programmeur", active)
    if layer in ("ABSOLUTE", "RELATIVE"):
        return _level(layer, parts[1], parts[2], active)
    return _movement(layer, active, parts[1], parts[2])


def _check_grid(rows):
    points = [r.grid for r in rows if r.grid is not None]
    _require(len(points) == len(set(points)))
    for axis in zip(*points):
        _require(max(axis) - min(axis) <= 65535)


def _row(token, fixture, layer, cue, page):
    letter, ident, address, point, body = _parts(token, 5, "@")
    _require((letter, ident, address) == ("F", str(fixture.id), str(fixture.address)))
    attrs = PAGES[page]
    if layer == "GRIDPOS":
        _require(body == "-" and (point != "-") == bool(fixture.rank))
        position = None if point == "-" else tuple(_signed(n) for n in _parts(point, 3))
        return Row(fixture.id, fixture.address, position, (None,) * len(attrs))
    _require(point == "-")
    values = tuple(_cell(v, layer, cue) for v in _parts(body, len(attrs), ","))
    columns = sampled(fixture.values)
    for attr, cell in zip(attrs, values):
        if attr in columns:
            index = columns.index(attr)
            bits = fixture.cells[index]
            _require(cell is None or fixture.values[index] is not None)
            if layer not in CUE_LAYERS and layer not in _SAMPLED:
                if layer in PROGRAM_TIMES:
                    # A time belongs to both values. Either active value wins.
                    marker = 1 if bits & 5 else 2 if bits & 10 else 0
                else:
                    marker = bits >> 2 if layer == "RELATIVE" or layer.endswith("REL") else bits & 3
                if layer in ("ABSOLUTE", "RELATIVE"):
                    _require(bool(marker) == (cell is not None))
                if cell is not None:
                    _require(marker == (1 if cell.active else 2))
    if page and fixture.mode != "CUSTOM":
        names = profiles.parse(fixture.mode)
        _require(all(v is None or attr in names for attr, v in zip(attrs, values)))
    return Row(fixture.id, fixture.address, None, values)


def _check_live(rows, attrs):
    owners = {}
    for row in rows:
        for attr, cell in zip(attrs, row.values):
            if cell is None or cell.source == "LIMIT":
                continue
            _require(attr == "DIM" or cell.mode in ("LTP", "SUPER"))
            identity = (cell.origin, cell.priority, cell.releasing)
            _require(owners.setdefault(cell.sequence, identity) == identity)


def _check_dmx(rows, fixtures, page):
    for i, (row, fixture) in enumerate(zip(rows, fixtures)):
        layout = None if fixture.mode == "CUSTOM" else profiles.parse(fixture.mode)
        end = rows[i+1].address if i+1 < len(rows) else 513
        used = set()
        columns = sampled(fixture.values)
        for attr, cell in zip(PAGES[page], row.values):
            if layout is not None:
                _require((cell is not None) == (attr in layout))
            elif attr in columns:
                physical = fixture.values[columns.index(attr)] is not None and not (attr == "DIM" and fixture.virtual)
                _require((cell is not None) == physical)
            if cell is None or cell.source == "LIMIT":
                continue
            if layout is not None:
                _require(cell.slots == tuple(row.address + n - 1 for n in layout[attr]))
            for slot in cell.slots:
                _require(row.address <= slot < end and slot not in used)
                used.add(slot)


def parse(message, tag, snapshot, layer, cue=0, page=0):
    """Accept one complete matching reply. A successful read never merges pages."""
    layer = _validate(tag, snapshot, layer, cue, page)
    _require(isinstance(message, str) and 0 < len(message) < 8192
             and message.isascii() and message.isprintable())
    header = (f"OK SURFLAYER #{tag} revision={snapshot.revision} universe={snapshot.universe} "
              f"start={snapshot.start} total={snapshot.total} sequence={snapshot.sequence} "
              f"cue={cue} layer={layer} page={page} blind={int(snapshot.blind)} attrs={','.join(PAGES[page])}")
    _require(message == header or message.startswith(header + " "))
    fields = [] if message == header else message[len(header)+1:].split(" ")
    _require(len(fields) == len(snapshot.fixtures))
    rows = tuple(_row(raw, fixture, layer, cue, page) for raw, fixture in zip(fields, snapshot.fixtures))
    if layer in LIVE_LAYERS:
        _check_live(rows, PAGES[page])
    elif layer == "DMX":
        _check_dmx(rows, snapshot.fixtures, page)
    if layer == "GRIDPOS":
        _check_grid(rows)
    return Sheet(tag, snapshot.revision, snapshot.universe, snapshot.start, snapshot.total,
                 snapshot.sequence, cue, layer, page, snapshot.blind, PAGES[page], rows)
