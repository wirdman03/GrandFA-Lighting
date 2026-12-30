"""DMX Sheet. One read-only subscription shared by every visible pane."""

from contextlib import suppress
from time import monotonic

if __package__:
    from .appearance import text_on_swatch
    from .dmx_wall import TIMEOUT, _valid, percent
    from .surface_paint import BLACK, WHITE, SOFT, DIM, KEY, SELECT, YELLOW, GREEN, ORANGE, RED
    from .surface_sheet import CAP, CHIP, RULER, VALUE, SELECTED, NOTE, GAP
else:
    from appearance import text_on_swatch
    from dmx_wall import TIMEOUT, _valid, percent
    from surface_paint import BLACK, WHITE, SOFT, DIM, KEY, SELECT, YELLOW, GREEN, ORANGE, RED
    from surface_sheet import CAP, CHIP, RULER, VALUE, SELECTED, NOTE, GAP


MAX_UNIVERSE = 32768
RETRY = 1.0
UNITS = ("Decimal", "Percent", "Hex")
LEVELS = ("Bar", "Background", "Off")
DIGITS = tuple(map(str, range(256)))
PERCENT = tuple(f"{n*100/255:.1f}".removesuffix(".0") for n in range(256))
HEX = tuple(f"{n:02X}" for n in range(256))
READOUT = (DIGITS, PERCENT, HEX)
STATES = {
    "wait": ("Attente", "En attente du témoin", ORANGE),
    "live": ("Local", "Témoin local", GREEN),
    "absent": ("Absente", "Aucune trame", RED),
    "stale": ("Périmée", "Trame périmée", RED),
    "invalid": ("Invalide", "Trame invalide", RED),
    "old": ("Antérieure", "Trame antérieure", RED),
    "conflict": ("Conflit", "Trames contradictoires", RED),
    "repeat": ("Attente", "Nouvelle trame requise", ORANGE),
    "busy": ("Indisponible", "Suivi indisponible", ORANGE),
    "lost": ("Coupure", "Lecture interrompue", RED),
    "offline": ("Hors ligne", "Moteur hors ligne", RED),
}


def _shade(n):
    color = f"#{20+n//5:02x}{61+n*168//255:02x}{49+n*76//255:02x}"
    return color, text_on_swatch(color)


SHADES = tuple(_shade(n) for n in range(256))


def _address(universe, address, absolute):
    return str((universe - 1) * 512 + address) if absolute else f"{universe}.{address:03}"


def _fit(p, size, width, *texts, bold=False, mono=False):
    face = p.face(size, bold, mono)
    return next((t for t in texts if face.measure(t) <= width), "")


class DmxSheet:
    """No Tk timers, engine commands, patch guesses or additional reader threads."""

    def __init__(self, v):
        self.v = v
        self.fixed = None
        self.address = 1
        self.unit = self.level = 0
        self.absolute = False
        self.tap = None
        self.reset()

    @property
    def universe(self):
        return self.v.universe if self.fixed is None else self.fixed

    def _close(self):
        tap, self.tap = self.tap, None
        if tap is not None:
            # A failed or already closed monitor must not block desk shutdown.
            with suppress(Exception):
                tap.close()

    def reset(self):
        self._close()
        self.process = self.monitor = self.following = None
        self.sample = self.last = None
        self.state = "wait"
        self.since = self.retry = self.deadline = 0.0
        self.edit = self.digits = ""

    def _visible(self):
        v = self.v
        return (
            v.active
            and not getattr(v, "keys", False)
            and not getattr(getattr(v, "guard", None), "active", False)
            and v.screen.uses("dmx")
        )

    def _online(self):
        v, desk = self.v, self.v.desk
        if (
            desk.closing
            or desk.lost
            or v.process is None
            or v.process is not desk.proc
            or desk.monitor is None
        ):
            return False
        try:
            return v.process.poll() is None
        except (OSError, RuntimeError, ValueError):
            return False

    def _same_source(self):
        return (
            self.process is self.v.process
            and self.monitor is self.v.desk.monitor
            and self.following == self.universe
        )

    def _publish(self, state, current=None):
        previous = self.sample
        change = self.state != state or (
            current is not None and (previous is None or current[2] != previous[2])
        )
        self.state, self.sample = state, current
        if change:
            self.v.request()

    def tick(self, now):
        if not self._visible():
            self.reset()
            return
        entered = monotonic()
        if not self._online():
            if self.state != "offline":
                self.reset()
                self._publish("offline")
            return
        if not self._same_source():
            self.reset()
            self.process = self.v.process
            self.monitor = self.v.desk.monitor
            self.following = self.universe
            self.v.request()
        if self.tap is None:
            if now < self.retry:
                return
            try:
                self.tap = self.monitor.follow((self.following,))
            except (OSError, RuntimeError, ValueError):
                self.retry = now + RETRY
                self._publish("busy")
                return
            self.since = now

        try:
            current = self.tap.read()
        except (OSError, RuntimeError, ValueError):
            self._close()
            self.retry = now + RETRY
            self._publish("lost")
            return
        # A reader may publish between entry to tick and acquisition of
        # the feed lock. Compare its arrival with the end of the read.
        clock = monotonic()
        now += max(0.0, clock - entered)
        if current is None:
            self._publish("absent" if self.last or now - self.since >= TIMEOUT else "wait")
            return
        if not _valid(current, 1, now):
            self._publish("invalid")
            return
        received, stamp, frames = current
        previous = self.last
        if previous is not None:
            if stamp < previous[1] or received < previous[0]:
                self._publish("old")
                return
            if stamp == previous[1]:
                if frames != previous[2]:
                    self._publish("conflict")
                    return
                # A second read of the same stamp cannot refresh a sample,
                # even when presented with a more recent arrival time.
                current = previous
        self.last = current
        remaining = TIMEOUT - (now - current[0])
        if remaining <= 0 or (current is previous and clock >= self.deadline):
            self._publish("stale")
            return
        if current is previous and self.sample is None:
            self._publish("repeat")
            return
        self.deadline = min(self.deadline, clock + remaining) if current is previous else clock + remaining
        self._publish("live", current)

    def _display(self):
        # A resize or pointer motion can redraw the surface between ticks.
        if not self._visible() or not self._online():
            return "offline", None
        if not self._same_source():
            return "wait", None
        if self.sample is None:
            return self.state, None
        if monotonic() >= self.deadline:
            return "stale", None
        return "live", self.sample[2][0]

    def _target(self, universe):
        # Close first so changing universe also works with all four taps in use.
        old = self.universe
        self.fixed = universe
        if self.universe != old:
            self.reset()

    def _limit(self):
        if self.edit == "universe":
            return MAX_UNIVERSE
        return MAX_UNIVERSE * 512 if self.absolute else 512

    def _keypad(self, op):
        if op == "cancel":
            self.edit = self.digits = ""
        elif op == "clear":
            self.digits = ""
        elif op == "back":
            self.digits = self.digits[:-1]
        elif op.startswith("digit:") and len(op) == 7 and op[6] in "0123456789":
            if len(self.digits) < len(str(self._limit())):
                self.digits += op[6]
        elif op == "follow" and self.edit == "universe":
            self._target(None)
            self.edit = self.digits = ""
        elif op == "first" and self.edit == "address":
            self.address = 1
            self.edit = self.digits = ""
        elif op == "ok" and self.digits and 1 <= int(self.digits) <= self._limit():
            number = int(self.digits)
            if self.edit == "universe":
                self._target(number)
            elif self.absolute:
                u, a = divmod(number - 1, 512)
                self._target(u + 1)
                self.address = a + 1
            else:
                self.address = number
            self.edit = self.digits = ""

    def action(self, key):
        if not isinstance(key, str) or not key.startswith("dmx:"):
            return False
        if not self._visible():
            return True
        op = key[4:]
        if self.edit:
            self._keypad(op)
        elif op in ("universe", "address"):
            self.edit = op
            self.digits = ""
        elif op in ("down", "up"):
            target = self.universe + (1 if op == "up" else -1)
            if 1 <= target <= MAX_UNIVERSE:
                self._target(target)
        elif op == "unit":
            self.unit = (self.unit + 1) % len(UNITS)
        elif op == "level":
            self.level = (self.level + 1) % len(LEVELS)
        elif op == "absolute":
            self.absolute = not self.absolute
        elif op.startswith(("cell:", "page:")):
            digits = op[5:]
            if 1 <= len(digits) <= 3 and digits.isascii() and digits.isdigit() and 1 <= int(digits) <= 512:
                self.address = int(digits)
        else:
            return True
        self.v.request()
        return True

    def _header(self, p, box, s, state, frame):
        x, y, r, b = box
        w, h = r - x, b - y
        wide = w >= 570 * s
        unit = self.unit
        u = self.universe
        auto = self.fixed is None
        status, detail, color = STATES[state]
        p.box(x, y, r, b, CAP)
        font = s / p.scale
        controls = (
            (
                "level",
                "Level Bar",
                LEVELS[self.level] if wide else ("Bar", "Fond", "Off")[self.level],
                102 if wide else 48,
                self.level != 2,
                "Niveaux en barre, en fond ou sans couleur",
            ),
            (
                "absolute",
                "Address",
                ("Absolute" if wide else "Abs") if self.absolute else "U.A",
                81 if wide else 46,
                self.absolute,
                "Adresses par univers ou en continu",
            ),
            (
                "unit",
                "Readout",
                UNITS[unit] if wide else ("Dec", "%", "Hex")[unit],
                76 if wide else 47,
                False,
                "Niveaux de 0 à 255, en pourcentage ou en hexadécimal",
            ),
            ("up" if u < MAX_UNIVERSE else "", "", "▶", 31, False, "Univers suivant"),
            (
                "universe",
                "Follow" if auto else "Universe",
                f"U{u}",
                80 if wide else 73,
                auto,
                "Viser un univers ou suivre celui du pupitre",
            ),
            ("down" if u > 1 else "", "", "◀", 31, False, "Univers précédent"),
        )
        for key, title, value, width, active, tip in controls:
            a = r - round(width * s)
            cx = (a + r) / 2
            p.box(a, y, r - 1, b, SELECT if active else CHIP if key else KEY)
            stacked = wide and title
            if stacked:
                p.txt(cx, y + h * 0.25, title, WHITE, 10 * font, width=r - a - 6)
            ink = YELLOW if active else WHITE if key else DIM
            p.txt(cx, y + h * (0.69 if stacked else 0.5), value, ink, 12 * font, bold=True, width=r - a - 5)
            if active:
                p.box(a + 3, b - 2, r - 4, b, YELLOW)
            if key:
                p.region("dmx:" + key, (a, y, r, b), tip)
            r = a
        left = x + 6 * s
        if r - left >= 145 * s:
            p.icon("grid", left + 11 * s, (y + b) / 2, 21 * s, BLACK)
            left += 27 * s
        if r - left >= 114 * s:
            p.txt(left, y + h * 0.3, "DMX Sheet", BLACK, 14 * font, "w", True, width=r - left - 4)
            p.circle(left + 3 * s, y + h * 0.75, 3 * s, color, KEY)
            info = f"{detail}   ·   {512-frame.count(0)} non nuls" if frame is not None else detail
            label = _fit(p, 11 * font, r - left - 15 * s, info, detail, status)
            p.txt(left + 11 * s, y + h * 0.75, label, BLACK, 11 * font, "w")
        elif r - left < max(40 * s, 12 * s + p.face(13 * font, True).measure("DMX")):
            p.icon("grid", (x + r) / 2, (y + b) / 2, min(15 * s, r - x - 4), BLACK)
        else:
            p.circle(left + 3 * s, y + h * 0.3, 3 * s, color, KEY)
            p.txt(left + 10 * s, y + h * 0.3, "DMX", BLACK, 13 * font, "w", True, width=r - left - 12 * s)
            p.txt((x + r) / 2, y + h * 0.75, "Local", BLACK, 11 * font, width=r - x - 4)

    def _grid(self, p, box, s, frame):
        x, y, r, b = box
        u, address = self.universe, self.address
        font = s / p.scale
        small, size = 11 * font, 13 * font
        cap = y + round(21 * s)
        wide = r - x >= 500 * s
        heading = p.face(small, True, True)
        digits = 8 if self.absolute else 9 if wide else 3
        left = x + heading.measure("8" * digits) + round(12 * s)
        face = p.face(size, True, True)
        # Unit changes must not move the selected channel under a finger.
        # Reserve four characters for percentages even in narrow cells.
        minimum = p.face(10 / p.scale, True, True).measure("88.8") + 5
        pitch = max(29 * s, face.measure("888") + 6, minimum)
        cols = max(n for n in (4, 6, 8, 10, 12, 16, 20, 24, 32) if n == 4 or n * pitch <= r - left)
        # Balance rows between pages instead of leaving a nearly empty
        # second page when the pane falls just short of 512 values.
        total = (511 + cols) // cols
        capacity = max(1, int((b - cap) / max(21 * s, face.metrics("linespace") + 7)))
        pages = (total + capacity - 1) // capacity
        rows = (total + pages - 1) // pages
        count = cols * rows
        first = ((address - 1) // count) * count + 1
        dx, dy = (r - left) / cols, (b - cap) / rows
        if self.unit == 1:
            for pixels in range(round(13 * s), 9, -1):
                size = pixels / p.scale
                if p.face(size, True, True).measure("88.8") + 5 <= dx:
                    break
        index = (
            dy >= face.metrics("linespace") + heading.metrics("linespace") + 7
            and dx >= heading.measure("8" * (8 if self.absolute else 3)) + 6
        )
        p.box(x, y, r, b, GAP)
        p.box(x, y, left - 1, cap - 1, SELECT)
        p.txt(
            (x + left) / 2,
            (y + cap) / 2,
            "Abs" if self.absolute else "DMX",
            SOFT,
            small,
            bold=True,
            width=left - x - 4,
            mono=True,
        )
        for col in range(cols):
            a, c = left + col * dx, left + (col + 1) * dx
            chosen = (address - first) % cols == col
            p.box(a, y, c - 1, cap - 1, SELECT if chosen else RULER)
            p.txt(
                (a + c) / 2,
                (y + cap) / 2,
                str(col + 1),
                YELLOW if chosen else NOTE,
                small,
                bold=True,
                mono=True,
            )
        selected = None
        for row in range(rows):
            start = first + row * cols
            if start > 512:
                break
            top, bottom = cap + row * dy, cap + (row + 1) * dy
            chosen = start <= address < start + cols
            p.box(x, top, left - 1, bottom - 1, SELECT if chosen else RULER)
            text = _address(u, start, self.absolute) if wide or self.absolute else f"{start:03}"
            p.txt(
                (x + left) / 2,
                (top + bottom) / 2,
                text,
                YELLOW if chosen else SOFT,
                small,
                bold=True,
                mono=True,
            )
            for col in range(min(cols, 513 - start)):
                n = start + col
                a, c = left + col * dx, left + (col + 1) * dx
                value = frame[n - 1] if frame is not None else None
                fill = VALUE if (col // 4 + row) % 2 == 0 else KEY
                ink = WHITE if value else NOTE if value == 0 else DIM
                if value and self.level == 1:
                    fill, ink = SHADES[value]
                p.box(a, top, c - 1, bottom - 1, fill)
                if index:
                    label = _address(u, n, True) if self.absolute else f"{n:03}"
                    p.txt(
                        (a + c) / 2,
                        top + dy * 0.235,
                        label,
                        ink if value and self.level == 1 else DIM,
                        small,
                        bold=True,
                        mono=True,
                    )
                text = READOUT[self.unit][value] if value is not None else "—"
                p.txt(
                    (a + c) / 2, top + dy * (0.65 if index else 0.48), text, ink, size, bold=True, mono=True
                )
                if self.level == 0:
                    end = a + 2 + (dx - 5) * (value or 0) / 255
                    p.box(a + 2, bottom - 4, end, bottom - 2, GREEN if value else fill)
                cell = (a, top, c, bottom)
                if n == address:
                    selected = cell
                tip = f"Témoin local {u}.{n:03} · adresse absolue {(u-1)*512+n}"
                p.region(f"dmx:cell:{n}", cell, tip)
        if selected:
            a, top, c, bottom = selected
            p.box(a + 1, top + 1, c - 2, bottom - 2, "", YELLOW)
        return first, count

    def _footer(self, p, box, s, state, frame, first, count):
        x, y, r, b = box
        font = s / p.scale
        p.box(x, y, r, b, RULER)
        pages = 511 // count + 1
        if pages > 1:
            arrow, marker = round(33 * s), round(55 * s)
            for delta, label, tip in ((1, "▶", "Page suivante"), (-1, "◀", "Page précédente")):
                target = first + delta * count
                if 1 <= target <= 512:
                    p.button((r - arrow, y, r, b), f"dmx:page:{target}", label, size=13 * font, tip=tip)
                else:
                    p.txt(r - arrow / 2, (y + b) / 2, label, DIM, 13 * font)
                r -= arrow
                if delta == 1:
                    page = (first - 1) // count + 1
                    p.txt(
                        r - marker / 2, (y + b) / 2, f"{page}/{pages}", SOFT, 11 * font, bold=True, mono=True
                    )
                    r -= marker
        u, n = self.universe, self.address
        address = _address(u, n, self.absolute)
        width = max(round(76 * s), p.face(12 * font, True, True).measure(address) + 16)
        p.box(x, y, x + width - 1, b, SELECT)
        p.txt(x + width / 2, (y + b) / 2, address, YELLOW, 12 * font, bold=True, mono=True)
        p.region("dmx:address", (x, y, x + width, b), "Aller directement à une adresse DMX")
        x += width + 7 * s
        status, detail, ink = STATES[state]
        size = 12 * font
        if frame is None:
            value = _fit(p, size, r - x - 4, detail, status, bold=True)
        else:
            level = frame[n - 1]
            pct = percent(level, 255)
            other = _address(u, n, not self.absolute)
            caption = ("U.A " if self.absolute else "Abs ") + other
            one = f"{level}   ·   {pct}   ·   {level:02X}h"
            value = _fit(
                p,
                size,
                r - x - 4,
                f"{one}      {caption}",
                one,
                f"{level} · {pct}",
                f"{level} · {level:02X}h",
                str(level),
                bold=True,
            )
            ink = WHITE
        p.txt(x, (y + b) / 2, value, ink, size, "w", True)

    def _pad(self, p, box, s):
        x, y, r, b = box
        p.box(x, y, r, b, BLACK)
        w, h = min(470 * s, r - x), min(350 * s, b - y)
        x, y = (x + r - w) / 2, (y + b - h) / 2
        dx, dy = w / 4, h / 5
        font = s / p.scale
        limit = self._limit()
        valid = bool(self.digits and 1 <= int(self.digits) <= limit)
        title = "Univers" if self.edit == "universe" else "Absolue" if self.absolute else "Adresse"
        p.box(x, y, x + w, y + dy, CAP)
        text = _fit(p, 13 * font, w * 0.52 - 5 * s, f"{title}  1–{limit}", title, bold=True)
        p.txt(x + 5 * s, y + dy / 2, text, BLACK, 13 * font, "w", True)
        p.box(x + w * 0.52, y + 2, x + w - dy - 3, y + dy - 2, VALUE)
        p.txt(
            x + w - dy - 9,
            y + dy / 2,
            self.digits or "—",
            YELLOW if valid else RED if self.digits else SOFT,
            15 * font,
            "e",
            True,
            mono=True,
        )
        p.button((x + w - dy, y, x + w, y + dy), "dmx:cancel", "×", tip="Annuler", size=18 * font)

        def key(col, row, op, label, tip, nx=1, ny=1, enabled=True):
            a, t = x + col * dx, y + row * dy
            area = a, t, a + dx * nx, t + dy * ny
            if enabled:
                p.button(
                    area,
                    "dmx:" + op,
                    label,
                    op == "ok",
                    size=(18 if len(label) == 1 else 13) * font,
                    bold=True,
                    tip=tip,
                )
            else:
                p.box(a + 1, t + 1, area[2] - 1, area[3] - 1, RULER)
                p.txt((a + area[2]) / 2, (t + area[3]) / 2, label, DIM, 13 * font)

        more = len(self.digits) < len(str(limit))
        for digit in range(1, 10):
            key(
                (digit - 1) % 3,
                3 - (digit - 1) // 3,
                "digit:" + str(digit),
                str(digit),
                str(digit),
                enabled=more,
            )
        key(0, 4, "digit:0", "0", "0", nx=2, enabled=more)
        key(2, 4, "clear", "C", "Effacer", enabled=bool(self.digits))
        key(3, 1, "back", "⌫", "Retirer un chiffre", enabled=bool(self.digits))
        if self.edit == "universe":
            key(3, 2, "follow", "Pupitre", "Suivre l’univers du pupitre")
        else:
            key(3, 2, "first", "001", "Première adresse de cet univers")
        key(3, 3, "ok", "OK", "Afficher", ny=2, enabled=valid)

    def draw(self, p, box):
        x, y, r, b = box
        if r - x < 248 or b - y < 116:
            p.box(x, y, r, b, RULER)
            if r - x > 32 and b - y > 18:
                p.txt((x + r) / 2, (y + b) / 2, "DMX", SOFT, 11 / p.scale, width=r - x - 4)
            return
        s = max(0.82, min(p.scale, (r - x) / 440, (b - y) / 245))
        if self.edit:
            self._pad(p, box, s)
            return
        state, frame = self._display()
        top, bottom = y + round(38 * s), b - round(32 * s)
        self._header(p, (x, y, r, top), s, state, frame)
        first, count = self._grid(p, (x, top, r, bottom), s, frame)
        self._footer(p, (x, bottom, r, b), s, state, frame, first, count)
