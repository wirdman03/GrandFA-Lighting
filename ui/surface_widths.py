"""Exact width ratios for linked steps in the programmer and the fixture sheet."""

from dataclasses import dataclass
from fractions import Fraction
import re


def check(valid):
    if not valid:
        raise ValueError("Largeur du cycle incohérente")


def number(raw, high, low=1):
    check(re.fullmatch(r"0|[1-9][0-9]{0,19}", raw))
    value = int(raw)
    check(low <= value <= high)
    return value


@dataclass(frozen=True, slots=True)
class Pin:
    step: int
    amount: int
    beats: int
    duration: int | None = None

    @property
    def share(self):
        return Fraction(self.amount, 100 * self.beats)


@dataclass(frozen=True, slots=True)
class Widths:
    pins: tuple[Pin, ...]
    count: int
    measure: int
    state: str

    def active(self):
        return tuple(p for p in self.pins if p.step <= self.count)

    def pinned(self, index):
        return next((p for p in self.pins if p.step == index), None)

    def fixed(self, index):
        return index <= self.count and self.state == "ON" and self.pinned(index) is not None

    def title(self):
        if self.state == "KEEP":
            return "En mémoire"
        if self.state == "HOLD":
            return "Suspendu"
        return "Width"

    def amount(self, pin):
        n = pin.share * 100 * self.measure
        return str(int(n)) if n.denominator == 1 else "≈" + f"{float(n):.2f}".rstrip("0").rstrip(".")

    def overview(self):
        text = []
        for pin in self.pins:
            value = self.amount(pin)
            text.append(f"{pin.step}{'*' if pin.step>self.count else ''} · {value} %")
        return self.title() + "   |   " + "   |   ".join(text)

    def cell(self):
        if self.state != "ON":
            return self.state.title()
        if len(self.pins) == 1:
            p = self.pins[0]
            return f"S{p.step} {self.amount(p)}%"
        return "/".join(f"S{p.step}{'*' if p.step>self.count else ''}" for p in self.pins)

    def share(self, index, span, period):
        """Verify that all stated source durations can occur in a single motif."""
        occupied = {pin.step: pin.duration for pin in self.active()}
        if index <= self.count:
            check(occupied.get(index, span) == span)
            occupied[index] = span
        free = self.count - len(occupied)
        remaining = period - sum(occupied.values())
        check(remaining >= free if free else remaining == 0)
        if index > self.count:
            return None
        if self.state != "ON":
            return Fraction(span, period)
        if pin := self.pinned(index):
            return pin.share
        room = 1 - sum(pin.share for pin in self.active())
        weight = period - sum(pin.duration for pin in self.active())
        return room * Fraction(span, weight)


def pins_from_wire(token, count, measure, state, *, durations):
    check(token.startswith("W"))
    slots = token[1:].split("," if durations else "+")
    check(1 <= len(slots) <= 2)
    pins = []
    for field in slots:
        if durations:
            s, pair, ms = field.split(":")
            n, m = pair.split("/")
        else:
            s, n, m = field.split("/")
        index = number(s, 64)
        check(not pins or pins[-1].step < index)
        beats = number(m, 64)
        duration = None
        if durations:
            if index > count:
                check(ms == "-")
            else:
                duration = number(ms, 2**32 - 1)
        pins.append(Pin(index, number(n, beats * 100, 0), beats, duration))
    total = sum(p.share for p in pins)
    check(total <= 1)
    present = sum(p.step <= count for p in pins)
    expected = "KEEP" if not present else "HOLD" if present == count and total < 1 else "ON"
    check(state == expected)
    return Widths(tuple(pins), count, measure, state)


def sheet(args):
    slots, count, beats, state = args.split(":")
    return pins_from_wire(slots, number(count, 64, 2), number(beats, 64), state, durations=False)


def view(fields, index, count, measure, period, span):
    slots, state, ratio = fields
    widths = pins_from_wire(slots, count, measure, state, durations=True)
    share = widths.share(index, span, period)
    expected = "-" if share is None else f"{share.numerator}/{share.denominator}"
    check(ratio == expected)
    return widths


def validate(widths, count, measure, index, value, both):
    if both:
        if value is not None:
            raise ValueError("All · choisir Off pour effacer les largeurs")
        return
    if index > count and not (value is None and widths and widths.pinned(index)):
        raise ValueError(f"Choisir un pas de 1 à {count}")
    if value is None:
        return
    if value > 100 * measure:
        raise ValueError(f"Mesure de {measure} · maximum {measure*100} %")
    others = [p for p in widths.pins if p.step != index] if widths else []
    if len(others) >= 2:
        raise ValueError("Deux largeurs fixées · libérer un pas avec Off")
    used = sum(p.share for p in others)
    added = Fraction(value, 100 * measure)
    if used + added > 1:
        raise ValueError("La somme des largeurs dépasserait la mesure")
    if count == 2 and others and others[0].step <= 2 and used + added < 1:
        raise ValueError("Les deux pas doivent couvrir toute la mesure")
