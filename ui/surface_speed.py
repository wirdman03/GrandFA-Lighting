"""Phaser Overall. Explicit beats override step count. Speeds are in hundredths of a BPM."""

from dataclasses import dataclass
from functools import lru_cache
import re


TOP = 6_000_000
SPEED = "SPEED"
MASTER = "SMASTER"
MEASURE = "MEASURE"
READOUTS = ("BPM", "Hz", "Seconds", "Master", "Cycle")
OVERALL = ("PHASE", SPEED, MASTER, MEASURE)
LAYERS = (SPEED, MASTER, MEASURE)
NAMES = {MEASURE: "Measure", SPEED: "Speed", MASTER: "Speed Master", "PHASE": "Phase"}
UNITS = {MEASURE: "Beats", SPEED: "BPM", MASTER: "Source", "PHASE": "°"}
BEATS = (("OFF", "Off"), ("STEPS", "Steps"), ("1", "1"), ("2", "2"), ("4", "4"), ("8", "8"))
MEASURE_ACTIONS = (
    ("off", "Off", False, "Suivre à nouveau le nombre de pas"),
    ("2beats", "2", False, "Deux battements par tour"),
    ("4beats", "4", False, "Quatre battements par tour"),
)


def parse_measure(text):
    if text == "Steps":
        return "STEPS"
    if not isinstance(text, str) or not re.fullmatch("[1-9][0-9]?", text) or int(text) > 64:
        raise ValueError("Measure · entier de 1 à 64, Steps ou Off")
    return int(text)


SHORTCUTS = (
    ("OFF", "Off"),
    ("30", "30"),
    ("60", "60"),
    ("90", "90"),
    ("120", "120"),
    ("180", "180"),
)
MASTERS = ("FREE", *("SYNC" + str(i) for i in range(1, 17)), "TC")
QUICK = (("FREE", "Free"), ("SYNC1", "1"), ("SYNC2", "2"), ("SYNC3", "3"), ("SYNC4", "4"), ("TC", "TC"))
ACTIONS = (
    ("off", "Off", False, "Retrouver la vitesse native du mouvement"),
    ("thru", "Thru", False, "Répartir des vitesses en pas par minute"),
    ("first", "BPM", False, "Revenir au premier champ"),
)


def bpm(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,5}(?:[.][0-9]{1,2})?", value):
        raise ValueError("BPM · deux décimales maximum")
    whole, _, fraction = value.partition(".")
    n = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if not 1 <= n <= TOP:
        raise ValueError("Speed · de 0.01 à 60 000 BPM")
    return n


ENCODER_UNITS = READOUTS[:3]
RATE_SUFFIX = {"BPM": "BPM", "Hz": "Hz", "Seconds": "s"}
RATE_HINT = {
    "BPM": "Battements par minute",
    "Hz": "Battements par seconde",
    "Seconds": "Secondes par battement",
}


def parse_input(text, unit):
    if unit == "BPM":
        return bpm(text)
    if unit not in ("Hz", "Seconds"):
        raise ValueError("Unité de tempo inconnue")
    if not isinstance(text, str) or not re.fullmatch(
        r"(?:[0-9]{1,5}(?:[.][0-9]{1,10})?|[.][0-9]{1,10})", text
    ):
        raise ValueError(f"{RATE_SUFFIX[unit]} · nombre positif, dix décimales maximum")
    whole, _, tail = text.partition(".")
    n = int(whole + tail)
    scale = 10 ** len(tail)
    # Convert beats/second or seconds/beat to a rational count of hundredths
    # of a BPM. Check the exact limits before rounding once, half upwards.
    dividend, divisor = (6000 * n, scale) if unit == "Hz" else (6000 * scale, n)
    if divisor == 0 or not divisor <= dividend <= TOP * divisor:
        raise ValueError("Hors plage · 0.01 à 60 000 BPM")
    return (dividend + divisor // 2) // divisor


def entry_text(value, unit):
    if unit == "BPM":
        return number(value)
    if unit not in ("Hz", "Seconds") or type(value) is not int or not 1 <= value <= TOP:
        raise ValueError("Tempo hors limites")
    # Use the shortest rounded representation that reopens at the same BPM,
    # including the high end where a few picoseconds matter to the inverse.
    a, b = (value, 6000) if unit == "Hz" else (6000, value)
    for digits in range(11):
        scaled = (a * 10**digits + b // 2) // b
        if scaled * b != a * 10**digits and scaled < 1000 and digits < 10:
            continue
        raw = str(scaled).zfill(digits + 1)
        field = raw[:-digits] + "." + raw[-digits:] if digits else raw
        try:
            if parse_input(field, unit) == value:
                return field
        except ValueError:
            continue
    raise ValueError("Impossible de représenter ce tempo")


@lru_cache(maxsize=3)
def shortcuts(unit):
    if unit == "BPM":
        return SHORTCUTS
    return tuple((code, "Off" if code == "OFF" else entry_text(bpm(code), unit)) for code, label in SHORTCUTS)


def decimal(n):
    if type(n) is not int or n < 0:
        raise ValueError("Vitesse illisible")
    return f"{n//100}.{n%100:02}".rstrip("0").rstrip(".")


def number(n):
    if type(n) is not int or not 1 <= n <= TOP:
        raise ValueError("Vitesse hors limites")
    return decimal(n)


def clock_name(key):
    if key == "FREE":
        return "Free"
    if key == "TC":
        return "TC"
    if key in MASTERS:
        return "Speed " + key[4:]
    raise ValueError("Source de vitesse inconnue")


@dataclass(frozen=True, slots=True)
class Speed:
    period: int | None
    steps: int | None
    amount: int | None
    clock: str | None
    rate: int | None
    kind: str
    active: int
    measure: int | None = None

    @property
    def beats(self):
        return self.measure or self.steps

    @property
    def local(self):
        if not self.period or not self.steps:
            return None
        return (
            self.amount if self.amount is not None else (TOP * self.steps + self.period // 2) // self.period
        )

    def layer(self, layer):
        if layer == SPEED:
            return self.local
        if layer == MEASURE:
            return self.beats
        if layer == MASTER:
            return MASTERS.index(self.clock) if self.clock and self.kind.startswith("C") else None
        raise ValueError("Couche de vitesse absente")

    def readout(self, unit):
        if not self.period:
            return "—"
        # The phaser speed is a beat rate. A master scales playback, never
        # the editable value. Cycle time alone includes the master.
        hz = self.amount / 6000 if self.amount is not None else 1000 * self.steps / self.period
        if unit == "BPM":
            return decimal(self.local) if self.amount is not None or 0 < self.local <= TOP else f"{hz*60:.4g}"
        if unit == "Hz":
            return f"{hz:.4g}"
        if unit == "Seconds":
            return f"{1/hz:.4g}"
        if unit == "Measure":
            return str(self.measure) if self.measure else f"Auto {self.steps}"
        if unit == "Master":
            return clock_name(self.clock)
        if unit == "Cycle":
            if self.rate is None:
                return "TC"
            if not self.rate:
                return "Stop"
            return f"{100*self.beats/(hz*self.rate):.4g} s"
        raise ValueError("Lecture de vitesse inconnue")

    def detail(self):
        cycle = self.readout("Cycle")
        return (
            f'{self.readout("BPM")} BPM · {self.readout("Hz")} Hz · '
            f'{self.readout("Seconds")} s/temps · {self.description()} · Cycle {cycle}'
        )

    def description(self):
        if not self.period:
            return "Valeur fixe" if self.kind == "S" else "Aucune valeur"
        clock = clock_name(self.clock)
        if self.clock.startswith("SYNC"):
            clock += " × " + decimal(self.rate)
        measure = f"   ·   {self.measure} temps" if self.measure else ""
        return f"{self.steps} pas{measure}   ·   {clock}" + ("   ·   Natif" if self.amount is None else "")


def command(t, start, end=None):
    if t.phase_bank not in ("ABS", "REL"):
        raise ValueError("Sélectionner Absolute ou Relative")
    if t.origin is None and t.selected == 1 and not t.group and t.scope.mask is None:
        raise ValueError(
            "Choisir un cycle de plusieurs pas" if t.layer == MASTER else "Choisir un phaser ou un cycle"
        )
    if t.layer == MASTER:
        if type(start) is not int or not 0 <= start < len(MASTERS) or end is not None:
            raise ValueError("Choisir une source dans la liste")
        verb, value = "PSMASTER", MASTERS[start]
    elif t.layer == MEASURE:
        if end is not None or not (
            start is None or start == "STEPS" or type(start) is int and 1 <= start <= 64
        ):
            raise ValueError("Measure · entier de 1 à 64, Steps ou Off")
        verb, value = "PMEASURE", "OFF" if start is None else str(start)
    elif t.layer == SPEED:
        if end is not None and (t.selected < 2 or start is None):
            raise ValueError("Thru demande deux vitesses et plusieurs projecteurs")
        verb, value = "PSPEED", "OFF" if start is None else number(start)
        if end is not None:
            value += " THRU " + number(end)
    else:
        raise ValueError("Couche de vitesse invalide")
    return f"PROGEDIT {t.revision} {verb} {t.phase_bank} {t.attr} {value}" + t.scope.options(t.group)


def feedback(fields):
    if len(fields) < 5 or fields[0] != "OK" or fields[2] not in ("ABS", "REL"):
        return None
    master = fields[1] == "PSMASTER"
    try:
        tail = fields[5:]
        if master:
            value = clock_name(fields[4])
        elif fields[1] == "PMEASURE":
            if "THRU" in tail:
                return None
            if fields[4] in ("STEPS", "OFF"):
                value = fields[4].title()
            else:
                value = f"{parse_measure(fields[4])} temps"
        elif fields[1] == "PSPEED":
            value = "Off" if fields[4] == "OFF" else number(bpm(fields[4]))
            if tail[:1] == ["THRU"]:
                if fields[4] == "OFF":
                    return None
                value += " → " + number(bpm(tail[1]))
                tail = tail[2:]
            if value != "Off":
                value += " BPM"
        else:
            return None
        name = fields[3]
        if tail[:1] == ["FEATURE"]:
            name = "Feature"
        elif tail[:1] == ["FILTER"]:
            name = f"AtFilter × {len(tail[1].split(','))}"
    except (ValueError, IndexError):
        return None
    label = "Speed Master" if master else "Measure" if fields[1] == "PMEASURE" else "Speed"
    return f"{label} {fields[2].title()} · {name} · {value}"


class MasterMenu:
    """Keep the chosen source local until Please, including the shortcut keys."""

    def __init__(self):
        self.choice = None
        self.digits = ""

    def set(self, clock):
        if clock not in MASTERS:
            raise ValueError("Choisir Free, TC ou un master de 1 à 16")
        self.choice = clock
        self.digits = ""

    def action(self, owner, token):
        owner.error = ""
        try:
            if token == "apply":
                if self.choice not in MASTERS:
                    raise ValueError("Choisir une source")
                owner._send(owner.target, MASTERS.index(self.choice))
            elif token.startswith("clock:"):
                self.set(token[6:])
            elif token == "clear":
                self.choice = None
                self.digits = ""
            elif token in ("back", "del") or len(token) == 1 and token.isprintable():
                self.choice = None
                if token in ("back", "del"):
                    self.digits = self.digits[:-1]
                elif len(self.digits) < 3:
                    self.digits += token
                if self.digits:
                    key = "SYNC" + self.digits
                    if key not in MASTERS:
                        raise ValueError("Numéro de master de 1 à 16 · Clear pour effacer")
                    self.choice = key
        except ValueError as exc:
            owner.error = str(exc)
        owner.v.request()

    def draw(self, owner, box, target, blocked, waiting):
        if __package__:
            from .surface_paint import DIM, SOFT, WHITE
        else:
            from surface_paint import DIM, SOFT, WHITE
        p = owner.p
        x, y, r, b = box
        w, h = r - x, b - y
        current = MASTERS[target.origin] if target.origin is not None else None
        tip = "La vitesse commune du master reste inchangée."
        if self.choice:
            tip = "Affecter " + clock_name(self.choice) + "   ·   Please pour confirmer"
        elif self.digits:
            tip = "Saisie invalide · " + self.digits + " · Corriger ou choisir un master"
        elif target.kind == "H":
            tip = "Les masters pilotent les cycles. L’onde simple reste indépendante."
        p.txt((x + r) * 0.5, y + 0.048 * h, tip, SOFT, 13, width=w - 6)
        for i, key in enumerate(MASTERS[1:-1]):
            a = x + (i % 4) * w / 4
            t = y + (0.105 + i // 4 * 0.145) * h
            p.button(
                (a, t, a + w / 4, t + 0.145 * h),
                "time:clock:" + key,
                clock_name(key),
                self.choice == key,
                size=14,
                edge=owner.color if key == current else "",
                tip=f"Lier à Speed {i+1} sans modifier les autres mouvements",
            )
        for n, (key, desc) in enumerate((("FREE", "Free"), ("TC", "Timecode"))):
            p.button(
                (x + n * w / 2, y + 0.69 * h, x + (n + 1) * w / 2, y + 0.837 * h),
                "time:clock:" + key,
                desc,
                self.choice == key,
                size=15,
                edge=owner.color if key == current else "",
                tip="Horloge locale" if key == "FREE" else "Suivre le timecode",
            )
        for i, (token, label) in enumerate((("close", "Annuler"), ("clear", "Clear"), ("apply", "Please"))):
            enabled = token != "apply" or self.choice is not None and not blocked
            p.button(
                (x + i * w / 3, y + 0.85 * h, x + (i + 1) * w / 3, b),
                "time:" + token if enabled else "blank",
                ("Lecture…" if waiting and i == 2 else label),
                size=14,
                fg=WHITE if enabled else DIM,
                bg="#2c552d" if enabled and i == 2 else "#27272f",
            )
