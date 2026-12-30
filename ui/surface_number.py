"""Local calculator and two concentric encoder targets. Apply one guarded edit per gesture."""

from dataclasses import dataclass
import re

if __package__:
    from . import surface_panels as panels
    from .surface_encoder_feed import family
    from .surface_paint import (
        BLACK,
        EMPTY,
        DARK,
        KEY,
        BAR,
        SELECT,
        LINE,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        GREEN,
        RED,
    )
else:
    import surface_panels as panels
    from surface_encoder_feed import family
    from surface_paint import BLACK, EMPTY, DARK, KEY, BAR, SELECT, LINE, WHITE, SOFT, DIM, YELLOW, GREEN, RED

UNITS = {"Percent": 100, "DMX": 255, "16 Bit": 65535}


def encode(text, unit, relative):
    # Fixed decimal arithmetic also preserves all integer 16 bit values.
    if not re.fullmatch(r"-?(?:[0-9]{1,5}(?:[.][0-9]{0,3})?|[.][0-9]{1,3})", text):
        raise ValueError("Un nombre et trois décimales au maximum.")
    decimal, _, fraction = text.removeprefix("-").partition(".")
    parsed = int(decimal or "0") * 1000 + int(fraction.ljust(3, "0"))
    high = 1000 * UNITS[unit]
    if parsed > high or (not relative and text.startswith("-")):
        raise ValueError(f"Valeur attendue de {-UNITS[unit] if relative else 0} à {UNITS[unit]}.")
    return (-1 if text.startswith("-") else 1) * ((parsed * 65535 + high // 2) // high)


@dataclass(frozen=True)
class Target:
    process: object
    revision: int
    first: int
    selected: int
    blind: bool
    attr: str
    relative: bool
    master: int | None
    linked: bool = False

    @classmethod
    def current(cls, v, attr):
        if not v.live or not v.data.selected and attr != "MASTER":
            return None
        page = v.data
        return cls(
            v.process,
            page.revision,
            page.first,
            page.selected,
            page.blind,
            attr,
            v.relative and attr != "MASTER",
            page.master if attr == "MASTER" else None,
            bool(
                getattr(v, "link_values", False)
                and v.encoders
                and v.display.state.screen_encoder
                and len(family(attr)) > 1
            ),
        )

    def origin(self, v):
        if self.master is not None:
            return self.master
        levels = v.knobs.level(self.attr) if hasattr(v, "knobs") else None
        if levels is not None:
            if self.relative:
                return levels.relative if levels.relative is not None else 0
            return levels.layer(False, self.blind)[0]
        if not self.relative and self.attr in panels.sampled(v.data.programmer):
            i = panels.sampled(v.data.programmer).index(self.attr)
            code = v.data.programmer[i]
            if code is None and not self.blind:
                row = next((r for r in v.data.fixtures if r.id == self.first), None)
                if row is not None:
                    code = row.values[i]
            return code
        return None

    def order(self, code, *, direct=False):
        if self.master is not None:
            return f"MIXEDIT {self.revision} MASTER {code}"
        prefix = "DIRECT " if direct and code is not None else ""
        if self.linked:
            layer = "REL" if self.relative else "ABS"
            text = "OFF" if code is None else str(code)
            return f"PROGEDIT {self.revision} {prefix}LINKVALUE {layer} {self.attr} {text}"
        command = ("ADJUST " if self.relative else "SET ") + self.attr
        if code is None:
            command = f"ADJUST {self.attr} OFF" if self.relative else f"RESET {self.attr}"
            return f"PROGEDIT {self.revision} {command}"
        return f"PROGEDIT {self.revision} {prefix}{command} {code}"


@dataclass
class Drag:
    target: Target
    x: int
    y: int
    fine: bool
    origin: int | None
    level: int | None = None


class Calculator:
    def __init__(self, v):
        self.v = v
        self.scope = self.drag = self.gesture = None
        self.text = self.error = ""
        self.replace = False
        self.unit = "Percent"

    def begin(self, attr):
        target = Target.current(self.v, attr)
        if not target:
            self.v.reject("Sélectionne des projecteurs et vérifie le retour du moteur.")
            return
        self.v.keys = False
        self.v.modal = "calc"
        self.scope = target
        self.gesture = self.v.align.capture(target, target.origin(self.v))
        self.unit = self.v.unit
        self.error = self.text = ""
        self.replace = True
        self.v.canvas.focus_set()
        self.v.request()

    def abandon(self):
        if self.drag is not None:
            self.drag = self.gesture = None
            self.v.align.cancel()
            self.v.tip = ""

    def cancel(self):
        self.v.align.cancel()
        self.scope = self.drag = self.gesture = None
        self.v.modal = None
        self.v.request()

    def commit(self, target, value, *, direct=False):
        if Target.current(self.v, target.attr) != target:
            self.v.reject("Le programmeur ou le moteur a changé. Saisie annulée.")
            self.cancel()
            return
        consumed = self.v.align.commit(self.gesture, target, value, direct=direct)
        self.cancel()
        if not consumed:
            self.v.send(target.order(value, direct=direct))

    def key(self, token):
        target = self.scope
        if not target or self.v.modal != "calc":
            return
        self.error = ""
        if token in ("Esc", "Cancel", "×"):
            self.cancel()
            return
        if token in UNITS:
            self.unit = token
            self.text = ""
        elif token == "Please":
            if not self.text:
                self.cancel()
                return
            try:
                code = encode(self.text, self.unit, target.relative)
            except ValueError as exc:
                self.error = str(exc)
            else:
                self.commit(target, code)
                return
        elif token == "Off":
            if target.master is None:
                self.commit(target, None)
                return
        elif token == "Clear":
            self.text = ""
        elif token == "⌫":
            self.text = self.text[:-1]
        elif token == "±":
            if target.relative:
                self.text = self.text[1:] if self.text.startswith("-") else "-" + self.text
        elif token in ("Min", "Max", "Half", "Zero"):
            value = UNITS[self.unit]
            self.text = {
                "Max": str(value),
                "Zero": "0",
                "Half": f"{value/2:g}",
                "Min": str(-value if target.relative else 0),
            }[token]
            self.replace = True
        elif token in "0123456789." and len(token) == 1:
            if self.replace:
                self.text = ""
            if len(self.text) < 10 and (token != "." or "." not in self.text):
                self.text += token
        if token not in ("Min", "Max", "Half", "Zero"):
            self.replace = False
        self.v.request()

    def type_key(self, event):
        token = {
            "Escape": "Esc",
            "Return": "Please",
            "KP_Enter": "Please",
            "BackSpace": "⌫",
            "Delete": "Clear",
            "minus": "±",
            "KP_Subtract": "±",
            "comma": ".",
            "KP_Decimal": ".",
        }.get(event.keysym, event.char)
        self.key(token)
        return "break"

    def press(self, name, event):
        if not name or not name.startswith("edit:"):
            return
        attr = name[5:]
        target = Target.current(self.v, attr)
        if not target:
            return
        x, y = event.x, event.y
        center = self.v.wheels.get(attr)
        fine = bool(event.state & 1) if hasattr(event, "state") else False
        if center:
            a, b, r = center
            distance = (x - a) ** 2 + (y - b) ** 2
            fine = fine or (0.73 * r) ** 2 <= distance <= (1.23 * r) ** 2
        self.drag = Drag(target, x, y, fine, target.origin(self.v))
        self.gesture = self.v.align.capture(target, self.drag.origin)

    def motion(self, x, y):
        drag = self.drag
        if not drag:
            return False
        diff = drag.y - y
        if abs(diff) < 4 and drag.level is None:
            return True
        if drag.origin is None:
            return True
        sensitivity = (1 if drag.fine else 65535 / 165) / self.v.paint.scale
        drag.level = max(
            -65535 if drag.target.relative else 0, min(65535, round(drag.origin + diff * sensitivity))
        )
        self.v.tip = self.v.align.describe(self.gesture, drag.level) or (
            f"{drag.target.attr}   ·   " + ("Fine  " if drag.fine else "") + str(drag.level) + " / 65535"
        )
        self.v.request()
        return True

    def release(self, x, y):
        if not self.drag:
            return False
        self.motion(x, y)
        drag, self.drag = self.drag, None
        if drag.level is None:
            self.gesture = None
            self.v.align.cancel()
            return False
        self.v.focused = None
        self.v.tip = ""
        if 0 <= x < self.v.canvas.winfo_width() and 0 <= y < self.v.canvas.winfo_height():
            self.commit(drag.target, drag.level, direct=True)
        else:
            self.gesture = None
            self.v.align.cancel()
            self.v.request()
        return True

    def preview(self, attr, actual):
        d = self.drag
        if (
            d
            and not self.v.align.mode
            and d.level is not None
            and (d.target.attr == attr or d.target.linked and attr in family(d.target.attr))
        ):
            return d.level
        return actual

    def draw(self, p, box):
        target = self.scope
        if target is None:
            self.cancel()
            return
        x0, y0, x1, y1 = box
        p.region("calc:Esc", box, "Fermer le calculateur")
        s = p.scale
        w = min((x1 - x0) - 20 * s, 600 * s)
        h = min((y1 - y0) - 12 * s, 462 * s)
        x, y = (x0 + x1 - w) / 2, (y0 + y1 - h) / 2
        r, b = x + w, y + h
        p.box(x - 5, y - 5, r + 5, b + 5, BLACK)
        p.box(x, y, r, b, DARK, LINE)
        p.region("blank", (x, y, r, b))
        title = "Grand Master" if target.master is not None else panels.LABELS.get(target.attr, target.attr)
        mode = "Relative" if target.relative else "Absolute"
        if target.linked:
            mode += "   ·   Link Values   Feature"
        elif self.v.align.mode and target.master is None:
            mode += f"   ·   Align   {self.v.align.label}"
        panels.heading(
            p,
            (x + 1, y + 1, r - 1, y + h * 0.091),
            title + "   ·   " + mode,
            "blank",
            (("calc:Esc", "×", 44, False),),
            "wheel",
        )
        x += 5 * s
        r -= 5 * s
        y += h * 0.1
        for j, key in enumerate(UNITS):
            step = (r - x) / 3
            p.button(
                (x + j * step, y, x + (j + 1) * step, y + 0.092 * h),
                "calc:" + key,
                key,
                active=key == self.unit,
            )
        y += h * 0.1
        end = y + h * 0.147
        p.box(x, y, r, end, BLACK, "#625e46")
        stale = Target.current(self.v, target.attr) != target
        info = "Sélection modifiée · Esc" if stale else self.error
        if not info:
            info = f"{-UNITS[self.unit] if target.relative else 0} … {UNITS[self.unit]}"
        p.txt(x + 12 * s, (y + end) / 2, info, RED if stale or self.error else SOFT, 13, "w", width=w * 0.52)
        number = self.text
        if not number and not stale:
            number = panels.readout(target.origin(self.v), self.unit)
        p.txt(r - 12 * s, (y + end) / 2, number, YELLOW if self.text else DIM, 26, "e", True, w * 0.40)
        y = end + 4 * s
        rows = (
            ("Max", "7", "8", "9", "⌫"),
            ("Half", "4", "5", "6", "Clear"),
            ("Zero", "1", "2", "3", "±"),
            ("Min", "0", ".", "Off", "Please"),
        )
        stride = (r - x) / 5
        height = (b - 5 * s - y) / len(rows)
        for i, row in enumerate(rows):
            for j, token in enumerate(row):
                left, top = x + j * stride, y + i * height
                on = (token != "Off" or target.master is None) and (token != "±" or target.relative)
                on = on and (not stale or token not in ("Please", "Off"))
                is_number = token.isdigit() or token == "."
                p.button(
                    (left, top, left + stride, top + height),
                    "calc:" + token if on else "blank",
                    token,
                    fg=DIM if not on else YELLOW if token == "Please" else WHITE,
                    bg=SELECT if token == "Please" and on else BAR if is_number else KEY,
                    size=19 if is_number else 15,
                    bold=is_number,
                )
