"""Programmer step layers. Editing a step never selects a frozen preview."""

from dataclasses import dataclass
from fractions import Fraction
import re

if __package__:
    from . import surface_widths as local
else:
    import surface_widths as local

WIDTH = "WIDTH"
TRANSITION = "TRANSITION"
ACCEL = "ACCEL"
DECEL = "DECEL"
SLOPES = (ACCEL, DECEL)
CYCLE_LAYERS = (WIDTH, TRANSITION)
LAYERS = (*CYCLE_LAYERS, *SLOPES)
COLORS = {WIDTH: "#77dfd3", TRANSITION: "#ffbb6f", ACCEL: "#97dc8b", DECEL: "#ee9ead"}
HINTS = {
    WIDTH: "Largeur en % du battement",
    TRANSITION: "Transition en % du pas",
    ACCEL: "Accélération au départ du pas",
    DECEL: "Décélération à l’arrivée sur le pas",
}
TANGENTS = (("OFF", "Off"), ("-100", "−100"), ("-50", "−50"), ("0", "0"), ("100", "100"), ("200", "200"))
RATES = (("OFF", "Off"), ("0", "0"), ("25", "25"), ("50", "50"), ("75", "75"), ("100", "100"))
WIDTHS = (("OFF", "Off"), ("25", "25"), ("50", "50"), ("100", "100"), ("150", "150"), ("200", "200"))


def _check(ok):
    if not ok:
        raise ValueError("Lecture des pas incohérente")


def _integer(text, maximum, minimum=0):
    _check(re.fullmatch(r"0|[1-9][0-9]{0,4}", text))
    number = int(text)
    _check(minimum <= number <= maximum)
    return number


@dataclass(frozen=True, slots=True)
class Slope:
    """A native tangent and an explicit P0 must never collapse into one another."""

    mode: str = ""
    amount: int = 0

    def __post_init__(self):
        _check(type(self.amount) is int and -100 <= self.amount <= 200)
        _check(self.mode in ("P", "F") or (self.mode == "" and self.amount == 0))

    @classmethod
    def input(cls, mode, raw):
        if (
            mode not in ("P", "F")
            or not re.fullmatch(r"0|-?[1-9][0-9]{0,2}", raw)
            or not -100 <= int(raw) <= 200
        ):
            raise ValueError("Pente · entier de −100 à 200, ou Off")
        return cls(mode, int(raw))

    @classmethod
    def read(cls, raw):
        return cls() if raw == "-" else cls.input(raw[:1], raw[1:])

    def label(self):
        return f"{self.mode}{self.amount}" if self.mode else "Off"

    def drag(self, pixels, fine):
        delta = int(pixels / 5) if fine else pixels
        return Slope(self.mode or "P", max(-100, min(200, self.amount + delta))) if delta else self


NATIVE = (Slope(),) * 4


@dataclass(frozen=True, slots=True)
class Wave:
    kind: str
    active: int
    native: int | None = None
    curve: str | None = None
    measure: int | None = None
    split: tuple[int, int] | None = None
    ramps: tuple[int | None, int | None] = (None, None)
    slopes: tuple[Slope, Slope, Slope, Slope] = NATIVE

    def limit(self, layer):
        return self.measure * 100 if layer == WIDTH and self.measure else 100

    def layer(self, layer, step):
        _check(layer in LAYERS and 1 <= step <= 64)
        if step > 2:
            return None
        if self.kind != "H":
            return None
        if layer in SLOPES:
            return self.slopes[(2 if layer == DECEL else 0) + step - 1]
        if layer == WIDTH:
            raw, beats = self.split if self.split else (self.native, 1)
            width = Fraction(raw * self.measure, beats)
            return width if step == 1 else self.limit(WIDTH) - width
        value = self.ramps[step - 1]
        if value is None:
            return 100 if self.curve == "SMOOTH" else 0
        return value

    def native_mode(self, layer, step):
        if self.kind != "H" or not 1 <= step <= 2:
            return False
        if layer in SLOPES:
            return not self.layer(layer, step).mode
        return self.split is None if layer == WIDTH else self.ramps[step - 1] is None

    def detail(self, layer, step):
        if self.kind != "H":
            return "Cycle lié" if self.kind.startswith("C") else "Aucune onde"
        if step > 2:
            return "2 pas · pas absent"
        if layer in SLOPES:
            return ("Départ" if layer == ACCEL else "Arrivée") + " · " + self.curve.title()
        if layer == TRANSITION:
            if self.ramps == (None, None):
                return self.curve.title() + " · source"
            return "Entrée · auto" if self.native_mode(layer, step) else "Entrée"
        return f"{self.measure} beats · " + ("Auto" if self.split is None else "Width")


@dataclass(frozen=True, slots=True)
class SlopeLane:
    """One direction, preserving explicit Off under a non-native common tangent."""

    common: Slope = Slope()
    pins: tuple[tuple[int, Slope], ...] = ()

    @classmethod
    def read(cls, common, pins, *, sheet=False):
        base = Slope.read(common)
        result = []
        if pins != "-":
            for part in pins.split("+" if sheet else ","):
                slot, raw = part.split("/" if sheet else ":")
                n = _integer(slot, 64, 1)
                value = Slope.read(raw)
                _check(value != base and len(result) < 2 and (not result or result[-1][0] < n))
                result.append((n, value))
        return cls(base, tuple(result))

    def at(self, index):
        return dict(self.pins).get(index, self.common)

    def summary(self, count):
        values = [f"Step {i}{'*' if i>count else ''} {s.label()}" for i, s in self.pins]
        return "   ·   ".join([f"All {self.common.label()}", *values])

    def compact(self, count):
        suffix = "*" if any(i > count for i, _ in self.pins) else ""
        return self.common.label() + (f" +{len(self.pins)}" if self.pins else "") + suffix


EMPTY_LANES = (SlopeLane(), SlopeLane())


@dataclass(frozen=True, slots=True)
class Cycle:
    """Single indexed row, including dormant exceptions outside the current pattern."""

    kind: str
    active: int
    index: int
    count: int
    measure: int
    period: int
    hold: int | None
    fade: int | None
    curve: str | None
    common: int | None
    changes: tuple[tuple[int, int | None], ...]
    incoming: bool
    widths: local.Widths | None = None
    slopes: tuple[SlopeLane, SlopeLane] = EMPTY_LANES

    def limit(self, layer):
        return 100 * self.measure if layer == WIDTH else 100

    def lane(self, layer):
        return self.slopes[SLOPES.index(layer)]

    def check_slope(self, layer, index, value, both):
        if both:
            return
        lane = self.lane(layer)
        pinned = index in dict(lane.pins)
        if index > self.count and not (pinned and value == lane.common):
            raise ValueError("Pas absent · reprendre la valeur All pour libérer sa pente")
        if value != lane.common and not pinned and sum(len(side.pins) for side in self.slopes) == 2:
            raise ValueError("Deux exceptions Accel / Decel · libérer un pas ou choisir All")

    def setting(self, step):
        return dict(self.changes).get(step, self.common)

    def native_mode(self, layer, step):
        if layer in SLOPES:
            return not self.lane(layer).at(step).mode
        if layer == WIDTH:
            return not self.widths or not self.widths.fixed(step)
        return self.setting(step) is None

    def layer(self, layer, step):
        if step != self.index:
            return None
        if layer in SLOPES:
            lane = self.lane(layer)
            return lane.at(step) if step <= self.count or step in dict(lane.pins) else None
        if layer not in CYCLE_LAYERS or step > self.count:
            return None
        span = self.hold + self.fade
        if layer == WIDTH:
            if self.widths:
                return self.widths.share(step, span, self.period) * self.limit(layer)
            return Fraction(span * self.limit(layer), self.period)
        amount = self.setting(step)
        return Fraction(self.fade * 100, span) if amount is None else amount

    def detail(self, layer, step):
        if layer in SLOPES:
            lane = self.lane(layer)
            mode = "Step" if step in dict(lane.pins) else "All"
            label = "pas absent" if step > self.count else self.curve
            return f"{self.kind} · {label} · {mode} {lane.at(step).label()}"
        if step > self.count:
            return f"{self.kind} · {self.count} pas · pas absent"
        if layer == WIDTH:
            if self.widths:
                mode = self.widths.title() if self.widths.fixed(step) or self.widths.state != "ON" else "Auto"
                return f"{self.kind} · {self.measure} beats · {mode}"
            return f"{self.kind} · {self.hold+self.fade} ms · source"
        source = (
            "Auto" if self.setting(step) is None else f"Step {step}" if step in dict(self.changes) else "All"
        )
        return f"{self.kind} · {self.curve} · {source}"

    def width_summary(self):
        if self.widths:
            return self.widths.overview()
        return f"{self.kind}   ·   {self.count} pas   ·   {self.measure} beats   ·   Source"

    def validate(self, step, value, both):
        if both:
            return
        if step > self.count:
            raise ValueError(f"{self.kind} · choisir un pas de 1 à {self.count}")
        if value != self.common and len(self.changes) == 4 and step not in dict(self.changes):
            raise ValueError("Quatre exceptions · rétablir un pas ou choisir All")

    def summary(self):
        common = "Off" if self.common is None else f"{self.common}%"
        status = "Entrée" if self.incoming else "Source"
        changes = "   ".join(
            f"{n}{'*' if n>self.count else ''} · " + ("Off" if val is None else f"{val}%")
            for n, val in self.changes
        )
        return f"{status}   |   All {common}" + ("   |   " + changes if changes else "")


def _duration(text):
    _check(re.fullmatch(r"0|[1-9][0-9]{0,9}", text))
    value = int(text)
    _check(value <= 2**32 - 1)
    return value


def _setting(raw):
    return None if raw == "-" else _integer(raw, 100)


def _cycle(kind, active, index, raw):
    size, beats, ms, hold, fade, curve, base, changes, direction, *extra = raw
    n = _integer(size, 64, 2)
    measure = _integer(beats, 64, 1)
    period = _duration(ms)
    _check(n <= period)
    if index > n:
        _check((hold, fade, curve) == ("-", "-", "-"))
        hold = fade = curve = None
    else:
        hold, fade = _duration(hold), _duration(fade)
        _check(0 < hold + fade <= period - (n - 1))
        _check(curve in ("LIN", "IN", "OUT", "EASE", "SINE"))
    common = _setting(base)
    exceptions = []
    if changes != "-":
        for item in changes.split(","):
            k, value = item.split(":")
            slot = _integer(k, 64, 1)
            amount = _setting(value)
            _check(len(exceptions) < 4 and (not exceptions or exceptions[-1][0] < slot))
            _check(amount != common)
            exceptions.append((slot, amount))
    overrides = dict(exceptions)
    active_steps = any(overrides.get(k, common) is not None for k in range(1, n + 1))
    _check(direction == ("IN" if active_steps else "OUT"))
    slopes = EMPTY_LANES
    if len(extra) >= 5 and extra[-5] == "S":
        accel, apins, decel, dpins = extra[-4:]
        slopes = (SlopeLane.read(accel, apins), SlopeLane.read(decel, dpins))
        _check(slopes != EMPTY_LANES and sum(len(s.pins) for s in slopes) <= 2)
        extra = extra[:-5]
    widths = (
        local.view(extra, index, n, measure, period, hold + fade if hold is not None else None)
        if extra
        else None
    )
    return Cycle(
        kind,
        active,
        index,
        n,
        measure,
        period,
        hold,
        fade,
        curve,
        common,
        tuple(exceptions),
        active_steps,
        widths,
        slopes,
    )


def parse(line, tag, revision, first, count, blind, attrs, bank, valid_attrs, *, index=None):
    _check(type(line) is str and len(line) <= 1280)
    if index is not None:
        _check(type(index) is int and 1 <= index <= 64 and bank in ("ABS", "REL"))
        head = f"OK PCSTEPVIEW #{tag} {revision} {first} {count} {int(blind)} {bank} {index} "
    else:
        _check(bank == "ABS" and len(line) <= 512)
        head = f"OK PSTEPVIEW #{tag} {revision} {first} {count} {int(blind)} ABS "
    _check(line.startswith(head))
    items = line[len(head) :].split(" ")
    _check(1 <= len(attrs) <= 5 and len(items) == len(attrs))
    result = {}
    for attr, item in zip(attrs, items, strict=True):
        _check(attr in valid_attrs and attr not in result)
        if item == attr + "@-":
            result[attr] = None
            continue
        name, kind, marker, *raw = item.split("@")
        active = _integer(marker, 2)
        _check(name == attr and (active == 0) == (kind == "-"))
        if kind != "H":
            if kind.startswith("C"):
                _integer(kind[1:], 65535, 1)
                if index is not None:
                    result[attr] = _cycle(kind, active, index, raw)
                    continue
            else:
                _check(kind in ("-", "S"))
            _check(not raw)
            result[attr] = Wave(kind, active)
            continue
        _check(bank == "ABS")
        native, curve, measure, width, beats, a, b, *tail = raw
        slopes = NATIVE
        if tail:
            _check(len(tail) == 4)
            slopes = tuple(Slope.read(text) for text in tail)
            _check(slopes != NATIVE)
        _check(curve in ("SMOOTH", "CHASE"))
        split = None
        if (width, beats) != ("-", "-"):
            base = _integer(beats, 64, 1)
            split = _integer(width, 100 * base), base
        transitions = tuple(None if v == "-" else _integer(v, 100) for v in (a, b))
        result[attr] = Wave(
            kind, active, _integer(native, 99, 1), curve, _integer(measure, 64, 1), split, transitions, slopes
        )
    return result


def display(value):
    if value is None:
        return "—"
    if int(value) == value:
        return str(int(value))
    return "≈" + f"{float(value):.2f}".rstrip("0").rstrip(".")


def entry(value):
    if isinstance(value, Slope):
        return str(value.amount) if value.mode else ""
    # A scaled width may be fractional. Never write a rounded value on Please.
    return str(int(value)) if value is not None and int(value) == value else ""


def percent(text, layer):
    high = 6400 if layer == WIDTH else 100
    if not re.fullmatch("[0-9]{1,4}", text) or int(text) > high:
        raise ValueError(f"{layer.title()} · entier de 0 à {high} % ou Off")
    return int(text)


def cycle_command(t, start, end, both):
    if t.phase_bank not in ("ABS", "REL") or type(t.step) is not int or not 1 <= t.step <= 64:
        raise ValueError("Choisir un pas du motif")
    if end is not None or t.layer not in LAYERS:
        raise ValueError("Une seule valeur par geste")
    if both and t.layer == WIDTH and start is not None:
        raise ValueError("All Width · choisir Off")
    if not isinstance(t.wave, Cycle) and t.selected == 1 and not t.group and t.scope.mask is None:
        raise ValueError("Choisir un cycle lié")
    if t.layer in SLOPES:
        if start is not None and (not isinstance(start, Slope) or not start.mode):
            raise ValueError("Choisir Proportional, Free ou Off")
    elif start is not None:
        if type(start) is not int:
            raise ValueError("Utiliser un pourcentage entier")
        percent(str(start), t.layer)
    if (
        isinstance(t.wave, Cycle)
        and t.scope.mask is None
        and (t.active == 1 or not (t.scope.active or t.scope.multi))
    ):
        if t.layer == WIDTH:
            local.validate(t.wave.widths, t.wave.count, t.wave.measure, t.step, start, both)
        elif t.layer in SLOPES:
            t.wave.check_slope(t.layer, t.step, start or Slope(), both)
        else:
            t.wave.validate(t.step, start, both)
    index = "ALL" if both else t.step
    raw = "OFF" if start is None else start.label() if isinstance(start, Slope) else str(start)
    return f"PROGEDIT {t.revision} PCSTEP {t.phase_bank} {t.attr} {index} {t.layer} {raw}" + t.scope.options(
        t.group
    )


def slope_command(t, start, end, both):
    if t.phase_bank != "ABS" or type(t.step) is not int or t.step not in (1, 2) or end is not None:
        raise ValueError("Choisir le pas 1 ou 2 d’une onde absolue")
    if t.scope.multi:
        raise ValueError("Les pentes demandent de désactiver Multi")
    if t.origin is None and t.selected == 1 and not t.group and t.scope.mask is None:
        raise ValueError("Sélectionner une onde PHASER absolue à deux pas")
    if start is not None and (not isinstance(start, Slope) or not start.mode):
        raise ValueError("Choisir Proportional, Free ou Off")
    which = "ALL" if both else t.step
    raw = "OFF" if start is None else start.label()
    return f"PROGEDIT {t.revision} PSTEP ABS {t.attr} {which} {t.layer} {raw}" + t.scope.options(t.group)


def command(t, start, end=None, both=False):
    if t.phase_bank == "REL" or isinstance(t.wave, Cycle) or t.scope.multi:
        return cycle_command(t, start, end, both)
    if t.layer in SLOPES:
        return slope_command(t, start, end, both)
    if t.phase_bank != "ABS" or t.step not in (1, 2) or t.layer not in LAYERS or end is not None:
        raise ValueError("Choisir un pas absolu et un seul pourcentage")
    if both and t.layer != TRANSITION:
        raise ValueError("All est réservé à Transition")
    if t.origin is None and t.selected == 1 and not t.group and t.scope.mask is None:
        raise ValueError("Sélectionner une onde PHASER absolue à deux pas")
    if start is not None:
        if type(start) is not int:
            raise ValueError("Utiliser un pourcentage entier")
        percent(str(start), t.layer)
        if (
            t.wave
            and t.wave.kind == "H"
            and t.scope.mask is None
            and not t.scope.active
            and start > t.wave.limit(t.layer)
        ):
            raise ValueError(f"Mesure du premier appareil · maximum {t.wave.limit(t.layer)} %")
    which = "ALL" if both else t.step
    raw = "OFF" if start is None else str(start)
    return f"PROGEDIT {t.revision} PSTEP ABS {t.attr} {which} {t.layer} {raw}" + t.scope.options(t.group)


def feedback(fields):
    if len(fields) < 7 or fields[0] != "OK" or fields[1] not in ("PSTEP", "PCSTEP"):
        return None
    cycle = fields[1] == "PCSTEP"
    if fields[2] != "ABS" and not (cycle and fields[2] == "REL"):
        return None
    name, step, layer, raw, *tail = fields[3:]
    if layer not in LAYERS:
        return None
    try:
        if step != "ALL" or layer == WIDTH and not (cycle and raw == "OFF"):
            _integer(step, 64 if cycle else 2, 1)
        if raw == "OFF":
            value = "Off"
        elif layer in SLOPES:
            value = Slope.input(raw[:1], raw[1:]).label() + " %"
        else:
            value = f"{percent(raw,layer)} %"
        if tail[:1] == ["FEATURE"]:
            name = "Feature"
        elif tail[:1] == ["FILTER"]:
            name = f"AtFilter × {len(tail[1].split(','))}"
    except (ValueError, IndexError):
        return None
    bank = " " + fields[2].title() if cycle else ""
    return f"{layer.title()}{bank} · {name} · Step {step.title()} · {value}"
