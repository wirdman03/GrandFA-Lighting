"""Read-only per-bank levels for the current encoder assignment."""

from dataclasses import dataclass
from itertools import count
import re
import time

if __package__:
    from . import profiles
    from . import surface_speed as speed
    from . import surface_steps as steps
    from . import surface_panels as controls
else:
    import profiles
    import surface_speed as speed
    import surface_steps as steps
    import surface_panels as controls

_tags = count(1)
_LIMIT = 2**64 - 1
_PAIRS = (
    profiles.ADDITIVE,
    frozenset(("C", "M", "Y")),
    frozenset(("PAN", "TILT")),
    frozenset(("PANSPEED", "TILTSPEED")),
)


def next_tag():
    """Share the ENCVIEW ticket space across encoders and color pickers."""
    return next(_tags)


def family(attr):
    return next((g for g in _PAIRS if attr in g), frozenset((attr,)))


def _require(ok):
    if not ok:
        raise ValueError("Réponse des encodeurs invalide.")


def _number(word, low, high):
    _require(len(word) <= 20 and re.fullmatch(r"(?:0|-?[1-9][0-9]*)", word))
    n = int(word)
    _require(low <= n <= high)
    return n


def valid_query(query, accepted="ENCVIEW"):
    if type(query) is not str or len(query) > 128:
        return False
    try:
        verb, stamp, revision, first, total, *attrs = query.split(" ")
        _number(stamp, 1, _LIMIT)
        _number(revision, 0, _LIMIT - 1)
        _number(first, 1, 65535)
        _number(total, 1, 65535)
    except ValueError:
        return False
    if accepted == "PCSTEPVIEW":
        if len(attrs) < 3 or attrs.pop(0) not in ("ABS", "REL"):
            return False
        try:
            _number(attrs.pop(0), 1, 64)
        except ValueError:
            return False
    if accepted == "PSTEPVIEW" and (not attrs or attrs.pop(0) != "ABS"):
        return False
    if accepted in ("PPHASEVIEW", "PSPEEDVIEW", "PMEASUREVIEW") and (
        not attrs or attrs.pop(0) not in ("ABS", "REL")
    ):
        return False
    return (
        verb == accepted
        and accepted
        in ("ENCVIEW", "PTIMEVIEW", "PPHASEVIEW", "PSPEEDVIEW", "PMEASUREVIEW", "PSTEPVIEW", "PCSTEPVIEW")
        and 1 <= len(attrs) <= 5
        and len(attrs) == len(set(attrs))
        and all(a in profiles.ATTRIBUTES for a in attrs)
    )


@dataclass(frozen=True, slots=True)
class Levels:
    output: int
    absolute: int | None
    active: int
    relative: int | None
    adjusted: int

    def layer(self, relative, blind):
        if relative:
            return self.relative, self.adjusted, "Rel"
        if self.absolute is not None:
            return self.absolute, self.active, "Abs"
        return (None, 0, "Abs") if blind else (self.output, 0, "Out")


def parse(line, tag, revision, first, count, blind, attrs):
    _require(type(line) is str and len(line) <= 512)
    head = f"OK ENCVIEW #{tag} {revision} {first} {count} {int(blind)} "
    _require(line.startswith(head))
    rest = line[len(head) :].split(" ")
    _require(len(rest) == len(attrs))
    result = {}
    for attr, token in zip(attrs, rest, strict=True):
        if token == attr + "@-":
            result[attr] = None
            continue
        name, output, ab, ma, rel, mr = token.split("@")
        _require(name == attr)
        a, r = _number(ma, 0, 2), _number(mr, 0, 2)
        _require((ab == "-") == (a == 0) and (rel == "-") == (r == 0))
        result[attr] = Levels(
            _number(output, 0, 65535),
            _number(ab, 0, 65535) if a else None,
            a,
            _number(rel, -65535, 65535) if r else None,
            r,
        )
    return result


@dataclass(frozen=True, slots=True)
class Times:
    fade: int | None
    delay: int | None
    active: int

    def layer(self, name):
        if name not in ("FADE", "DELAY"):
            raise ValueError("Couche de temps invalide.")
        return self.fade if name == "FADE" else self.delay


def parse_times(line, tag, revision, first, count, blind, attrs):
    _require(type(line) is str and len(line) <= 512)
    head = f"OK PTIMEVIEW #{tag} {revision} {first} {count} {int(blind)} "
    _require(line.startswith(head))
    rest = line[len(head) :].split(" ")
    _require(len(rest) == len(attrs))
    result = {}
    for attr, token in zip(attrs, rest, strict=True):
        if token == attr + "@-":
            result[attr] = None
            continue
        name, fade, delay, marker = token.split("@")
        _require(name == attr)
        active = _number(marker, 0, 2)
        _require(active or fade == delay == "-")
        result[attr] = Times(
            None if fade == "-" else _number(fade, 0, 2**32 - 1),
            None if delay == "-" else _number(delay, 0, 2**32 - 1),
            active,
        )
    return result


@dataclass(frozen=True, slots=True)
class Phase:
    angle: int | None
    kind: str
    active: int

    def layer(self, name):
        _require(name == "PHASE")
        return self.angle


def parse_phase(line, tag, revision, first, count, blind, attrs, bank):
    """Only the requested bank of the first selected fixture is displayed."""
    _require(type(line) is str and len(line) <= 512 and bank in ("ABS", "REL"))
    head = f"OK PPHASEVIEW #{tag} {revision} {first} {count} {int(blind)} {bank} "
    _require(line.startswith(head))
    rest = line[len(head) :].split(" ")
    _require(len(rest) == len(attrs) and 1 <= len(attrs) <= 5)
    result = {}
    for attr, token in zip(attrs, rest, strict=True):
        _require(attr in profiles.ATTRIBUTES and attr not in result)
        if token == attr + "@-":
            result[attr] = None
            continue
        name, raw, kind, marker = token.split("@")
        _require(name == attr)
        active = _number(marker, 0, 2)
        _require((kind == "-") == (active == 0))
        if kind.startswith("C"):
            _number(kind[1:], 1, 65535)
        else:
            _require(kind in ("-", "S") or (kind == "H" and bank == "ABS"))
        _require((kind in ("-", "S")) == (raw == "-"))
        result[attr] = Phase(None if raw == "-" else _number(raw, 0, 359), kind, active)
    return result


def parse_speed(line, tag, revision, first, count, blind, attrs, bank, *, measure=False):
    _require(type(line) is str and len(line) <= 640 and bank in ("ABS", "REL"))
    verb = "PMEASUREVIEW" if measure else "PSPEEDVIEW"
    head = f"OK {verb} #{tag} {revision} {first} {count} {int(blind)} {bank} "
    _require(line.startswith(head))
    row = line[len(head) :].split(" ")
    _require(len(row) == len(attrs) and 1 <= len(attrs) <= 5)
    result = {}
    for attr, token in zip(attrs, row, strict=True):
        _require(attr in profiles.ATTRIBUTES and attr not in result)
        if token == attr + "@-":
            result[attr] = None
            continue
        fields = token.split("@")
        explicit = None
        if measure:
            _require(len(fields) == 9)
            value = fields.pop()
            explicit = None if value == "-" else _number(value, 1, 64)
        name, period, steps, amount, clock, rate, kind, mark = fields
        _require(name == attr)
        marker = _number(mark, 0, 2)
        if kind in ("-", "S"):
            _require(explicit is None)
            _require((kind == "-") == (marker == 0) and period == steps == amount == clock == rate == "-")
            result[attr] = speed.Speed(None, None, None, None, None, kind, marker)
            continue
        _require(marker and clock in speed.MASTERS)
        if kind == "H":
            _require(bank == "ABS" and clock == "FREE" and steps == "2")
        else:
            _require(kind.startswith("C"))
            _number(kind[1:], 1, 65535)
        ms = _number(period, 2 if kind == "H" else 1, 2**32 - 1)
        size = _number(steps, 2, 64)
        _require(not measure or ms >= size)
        local = None
        if amount != "-":
            local = speed.bpm(amount)
            _require(speed.decimal(local) == amount)
        _require((clock == "TC") == (rate == "-") and (clock != "FREE" or rate == "100"))
        scale = None if rate == "-" else _number(rate, 0, 1600)
        result[attr] = speed.Speed(ms, size, local, clock, scale, kind, marker, explicit)
    return result


class EncoderFeed:
    def __init__(self, v):
        self.v = v
        self.reset()

    def reset(self):
        self.want = self.stamp = self.waiting = None
        self.expires = self.due = 0
        self.values = {}

    def _context(self):
        v = self.v
        if not v.live or not v.encoders or v.guard.active or not v.data.selected:
            return None
        d = v.data
        n = controls.encoder_capacity(v)
        group = controls.available_groups(d)[v.feature][1]
        attrs = group[n * v.bank : n * (v.bank + 1)]
        if not attrs:
            return None
        timing = getattr(getattr(v, "timing", None), "layer", None)
        phase = timing in speed.OVERALL or timing in steps.LAYERS
        bank = ("REL" if v.relative else "ABS") if phase else None
        if timing in steps.LAYERS:
            audition = v.audition.identity()
            if audition is None:
                return None
            bank = (bank, v.timing.step, audition)
        if (
            not timing
            and not v.relative
            and all(a in controls.ATTRS for a in attrs)
            and any(f.id == d.first for f in d.fixtures)
        ):
            return None
        return (
            v.process,
            d.revision,
            d.first,
            d.selected,
            d.blind,
            attrs,
            bank,
            (
                "PCSTEPVIEW"
                if timing in steps.LAYERS
                else (
                    "PMEASUREVIEW"
                    if timing in speed.LAYERS
                    else "PPHASEVIEW" if phase else "PTIMEVIEW" if timing else "ENCVIEW"
                )
            ),
        )

    def tick(self, now):
        stamp = self._context()
        if stamp is None:
            if self.want is not None:
                self.reset()
                self.v.request()
            return
        if stamp != self.want:
            self.reset()
            self.want = stamp
        if self.waiting:
            if self.waiting[1] <= now < self.waiting[1] + 1.3:
                return
            self.waiting = None
            self.values = {}
            self.v.request()
        if now < self.due:
            return
        tag = next_tag()
        _, rev, first, total, blind, attrs, bank, verb = stamp
        if verb == "PCSTEPVIEW":
            attrs = (bank[0], str(bank[1]), *attrs)
        elif bank:
            attrs = (bank, *attrs)
        self.waiting = (tag, now, stamp)
        if not self.v.desk.poll_display(f"{verb} {tag} {rev} {first} {total} " + " ".join(attrs)):
            self.waiting = None
            self.due = now + 0.45

    def receive(self, line):
        if not line.startswith(
            (
                "OK ENCVIEW ",
                "ERR ENCVIEW ",
                "OK PTIMEVIEW ",
                "ERR PTIMEVIEW ",
                "OK PPHASEVIEW ",
                "ERR PPHASEVIEW ",
                "OK PSPEEDVIEW ",
                "ERR PSPEEDVIEW ",
                "OK PCSTEPVIEW ",
                "ERR PCSTEPVIEW ",
                "OK PSTEPVIEW ",
                "ERR PSTEPVIEW ",
                "OK PMEASUREVIEW ",
                "ERR PMEASUREVIEW ",
            )
        ):
            return False
        if not self.waiting or line[:48].split(" ", 3)[1:3] != [self.waiting[2][-1], f"#{self.waiting[0]}"]:
            return True
        (tag, sent, stamp), self.waiting = self.waiting, None
        now = time.monotonic()
        try:
            _require(stamp == self._context() and 0 <= now - sent < 1.3)
            if stamp[-1] == "PCSTEPVIEW":
                bank, index, _ = stamp[-2]
                levels = steps.parse(line, tag, *stamp[1:-2], bank, profiles.ATTRIBUTES, index=index)
            elif stamp[-1] == "PSTEPVIEW":
                levels = steps.parse(line, tag, *stamp[1:-1], profiles.ATTRIBUTES)
            elif stamp[-1] == "PMEASUREVIEW":
                levels = parse_speed(line, tag, *stamp[1:-1], measure=True)
            elif stamp[-1] in ("PPHASEVIEW", "PSPEEDVIEW"):
                parser = parse_speed if stamp[-1] == "PSPEEDVIEW" else parse_phase
                levels = parser(line, tag, *stamp[1:-1])
            else:
                parser = parse_times if stamp[-1] == "PTIMEVIEW" else parse
                levels = parser(line, tag, *stamp[1:-2])
        except ValueError:
            self.values = {}
            self.stamp = None
            self.due = now + 0.25
        else:
            self.values = levels
            self.stamp = stamp
            self.expires = sent + 1.3
            self.due = now + 0.095
        self.v.request()
        return True

    def level(self, attr):
        item = self._item(attr)
        return item if isinstance(item, Levels) else None

    def timing_assigned(self, attr):
        stamp = self._context()
        return bool(
            stamp
            and stamp[-1]
            in ("PTIMEVIEW", "PPHASEVIEW", "PSPEEDVIEW", "PMEASUREVIEW", "PSTEPVIEW", "PCSTEPVIEW")
            and attr in stamp[-3]
        )

    def timing(self, attr):
        item = self._item(attr)
        return item if isinstance(item, (Times, Phase, speed.Speed, steps.Wave, steps.Cycle)) else None

    def _item(self, attr):
        if not self.values or self.stamp is None or time.monotonic() >= self.expires:
            return None
        if self.stamp != self._context():
            return None
        return self.values.get(attr)
