"""Show Creator. Propositions de presets universels, sans restitution lumineuse.

Référence fonctionnelle
https://help.malighting.com/grandMA3/2.5/HTML/sc_create_presets.html
"""

import base64
from collections import deque
from itertools import count
import re
import struct
from time import monotonic
from typing import NamedTuple

if __package__:
    from .surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, ORANGE, CYAN, RED, KEY
else:
    from surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, ORANGE, CYAN, RED, KEY


PREFIX = "makepreset:"
TAGS = count(1 << 57)  # Shared by the RGB pool and the two creation modes, including writes.
PAGE, LAST, MAX = 720, 65535, 2**64 - 1
OTHER = "XXXX"
PERIOD, TIMEOUT, CONFIRM = 0.18, 2.0, 20.0
CAP, RULE, WORK = "#9999a4", "#202024", "#101014"
_READ = re.compile(r"PRESETPAGE ([1-9][0-9]{0,19}) (DIM|COLOR) ([1-9][0-9]{0,4})")
_PLAN = re.compile(
    r"PRESETPLAN ([1-9][0-9]{0,19}) (DIM|COLOR) ([1-9][0-9]{0,4}) "
    r"([1-9][0-9]?)(?: ([1-9][0-9]?) (HUE|SATURATION))?"
)
_REV = re.compile(r"revision=(0|[1-9][0-9]{0,19})")
_HEX = re.compile(r"[0-9A-F]{4}")
_RGB = re.compile(r"[A-Za-z0-9+/]{8}")


def valid_query(query):
    """Allow only canonical, bounded PRESETPAGE and PRESETPLAN reads."""
    if type(query) is not str or len(query) > 128:
        return False
    if m := _READ.fullmatch(query):
        return int(m[1]) <= MAX and int(m[3]) <= LAST
    if not (m := _PLAN.fullmatch(query)) or int(m[1]) > MAX:
        return False
    start, value = int(m[3]), int(m[4])
    if m[2] == "DIM":
        return m[5] is None and 5 <= value <= 50 and start + (100 + value - 1) // value <= LAST
    return (
        m[5] is not None
        and 3 <= value <= 36
        and 1 <= int(m[5]) <= 20
        and start + value * int(m[5]) - 1 <= LAST
    )


class Page(NamedTuple):
    family: str
    start: int
    values: tuple
    revision: int


def _require(ok):
    if not ok:
        raise ValueError("Réponse de presets incomplète ou incohérente.")


def _decode(family, data, n):
    width = 4 if family == "DIM" else 8
    _require(len(data) == n * width)
    values = []
    for i in range(0, len(data), width):
        word = data[i : i + width]
        if word == "-" * width:
            values.append(None)
        elif family == "DIM":
            _require(word == OTHER or _HEX.fullmatch(word))
            values.append(OTHER if word == OTHER else int(word, 16))
        else:
            _require(_RGB.fullmatch(word))
            values.append(struct.unpack(">HHH", base64.b64decode(word, validate=True)))
    return tuple(values)


def _fields(line, tag, family, start, n, plan=False):
    _require(type(line) is str and len(line) < 8192 and line.isascii() and line.isprintable())
    words = line.split(" ")
    _require(len(words) == (9 if plan else 8))
    _require(
        words[:6]
        == ["OK", "PRESETPLAN" if plan else "PRESETPAGE", f"#{tag}", family, str(start), f"count={n}"]
    )
    rev = _REV.fullmatch(words[-1])
    _require(rev and int(rev[1]) <= MAX and words[6].startswith("data="))
    result = Page(family, start, _decode(family, words[6][5:], n), int(rev[1]))
    return result, words[7]


def parse_page(line, tag, family, start):
    """None for a free slot, OTHER for occupied non-DIM, int or RGB16 tuple otherwise."""
    _require(
        type(tag) is int
        and type(start) is int
        and type(family) is str
        and 1 <= tag <= MAX
        and 1 <= start <= LAST
        and family in ("DIM", "COLOR")
    )
    page, _ = _fields(line, tag, family, start, min(PAGE, LAST - start + 1))
    return page


class Recipe(NamedTuple):
    family: str
    start: int
    step: int
    hues: int
    sats: int
    order: str

    @property
    def count(self):
        return (100 + self.step - 1) // self.step + 1 if self.family == "DIM" else self.hues * self.sats

    @property
    def end(self):
        return self.start + self.count - 1

    @property
    def spec(self):
        options = str(self.step) if self.family == "DIM" else f"{self.hues} {self.sats} {self.order}"
        return f"{self.family} {self.start} {options}"

    def samples(self):
        if self.family == "DIM":
            return tuple((min(100, i * self.step) * LAST + 50) // 100 for i in range(self.count))
        return tuple(_rgb(self, i) for i in range(self.count))


def _rgb(spec, index):
    """Integer HSV at full value. Start saturated and exclude duplicate whites."""
    h, s = spec.hues, spec.sats
    i, j = divmod(index, s) if spec.order == "HUE" else divmod(index, h)[::-1]
    sector, f = divmod(6 * i, h)
    triplet = ((h, f, 0), (h - f, h, 0), (0, h, f), (0, h - f, h), (f, 0, h), (h, 0, h - f))[sector]
    return tuple(((h * j + c * (s - j)) * LAST + h * s // 2) // (h * s) for c in triplet)


class Plan(NamedTuple):
    recipe: Recipe
    values: tuple
    busy: tuple
    revision: int


def _range(page, recipe):
    i = recipe.start - page.start
    _require(page.family == recipe.family and 0 <= i and i + recipe.count <= len(page.values))
    return page.values[i : i + recipe.count]


def parse_plan(line, tag, recipe, page):
    """Cross-check generated values *and* every conflict, including the next visible page."""
    _require(valid_query(f"PRESETPLAN {tag} {recipe.spec}"))
    result, field = _fields(line, tag, recipe.family, recipe.start, recipe.count, True)
    occupied = tuple(value is not None for value in _range(page, recipe))
    _require(result.revision == page.revision and result.values == recipe.samples())
    _require(field == "conflicts=" + "".join("1" if x else "0" for x in occupied))
    return Plan(recipe, result.values, occupied, result.revision)


class _Request(NamedTuple):
    verb: str
    tag: int
    sent: float
    key: tuple
    family: str
    start: int
    plan: Plan | None = None


_REPLY = re.compile(r"(?:OK|ERR) (PRESETPAGE|PRESETPLAN|PRESETEDIT|CREATEPRESETS) #([1-9][0-9]{0,19})(?= |$)")
_APPLIED = re.compile(
    r"ERR commande appliquée revision=(0|[1-9][0-9]{0,19}) mais AUTOSAVE suspendu : .+ #([1-9][0-9]{0,19})"
)
FIELDS = {
    "step": ("Dimmer Increment", 5, 50),
    "hues": ("Amount Hue", 3, 36),
    "sats": ("Amount Saturation", 1, 20),
    "start": ("First Preset", 1, LAST),
    "page": ("Page", 1, LAST),
}


class PresetCreator:
    """Pool selection, validated preview, explicit confirmation and correlated readback."""

    def __init__(self, v):
        self.v = v
        self.serial = 0
        self.tickets = deque(maxlen=64)
        self.hot = set()
        self.cols, self.capacity = 8, 40
        self.reset()

    def reset(self):
        self.process, self.context = self.v.process, None
        self.family, self.order = "DIM", "HUE"
        self.step, self.hues, self.sats = 10, 12, 4
        self.floor = self.after = 0
        self.cursor = 1
        self.write = self.verify = None
        self.note, self.warning = "", False
        self._drop()

    def blur(self):
        """Invalidate old gestures without losing a dispatched edit or its readback."""
        redraw = bool(self.hot or self.edit or self.review)
        self.hot.clear()
        self.serial += 1
        self.edit = self.digits = ""
        self.review = None
        if redraw:
            self.v.request()

    def _drop(self):
        self.serial += 1
        self.page = self.read = self.plan = self.build = self.review = None
        self.edit = self.digits = self.error = ""
        self.start = None
        self.hot.clear()

    def _change(self, note="", warning=False):
        self.serial += 1
        self.note, self.warning = note, warning
        self.hot.clear()
        self.v.request()

    def _visible(self):
        v = self.v
        return (
            v.active
            and v.modal == "createpresets"
            and not v.keys
            and not v.guard.active
            and not v.desk.lost
            and not v.desk.closing
            and v.process is not None
            and v.process is v.desk.proc
        )

    def _context(self):
        v = self.v
        if not self._visible() or not v.live or v.data is None or v.data.revision < self.floor:
            return None
        try:
            if v.process.poll() is not None:
                return None
        except (OSError, ValueError, RuntimeError):
            return None
        return id(v.process), v.data.revision

    def _sync(self):
        if self.process is not self.v.process:
            self.reset()
        key = self._context()
        if key != self.context:
            had_input = self.start is not None or self.edit
            self._drop()
            self.context = key
            if not (self.verify or self.write):
                self.note = "Données actualisées · choisir de nouveau le départ" if had_input else ""
                self.warning = bool(had_input)
            self.v.request()
        return key

    def _recipe(self):
        return Recipe(self.family, self.start or 1, self.step, self.hues, self.sats, self.order)

    def _block(self):
        return 1 + (self.cursor - 1) // PAGE * PAGE

    def _issue(self, now, family, start, build=None):
        verb = "PRESETPLAN" if build else "PRESETPAGE"
        tag = next(TAGS)
        query = f"{verb} {tag} " + (build.spec if build else f"{family} {start}")
        if not valid_query(query):
            self._fail()
            return
        self.read = _Request(verb, tag, now, self.context, family, start)
        self.tickets.append((verb, str(tag)))
        self.after = now + PERIOD
        try:
            if not self.v.desk.poll_display(query):
                self._fail()
        except (OSError, ValueError, RuntimeError):
            self._fail()

    def _fail(self, message="Lecture incomplète · relire le pool"):
        self._drop()
        self.error = message
        self._change(message, True)

    def tick(self, now):
        key = self._sync()
        if self.write:
            if not 0 <= now - self.write.sent < TIMEOUT:
                self.write = None
                self._fail("Création non confirmée · vérifier le pool avant tout autre essai")
            return
        if not key:
            return
        if self.review and not 0 <= now - self.review[1] < CONFIRM:
            self.review = None
            self._change("Confirmation expirée · vérifier l’aperçu", True)
        if self.read:
            if not 0 <= now - self.read.sent < TIMEOUT:
                self._fail()
            return
        if self.error or self.plan or self.edit or now < self.after:
            return
        if self.verify:
            spec = self.verify[0].recipe
            self._issue(now, spec.family, spec.start)
        elif self.build:
            spec = self.build
            if (
                self.page
                and self.page.start <= spec.start
                and spec.end < self.page.start + len(self.page.values)
            ):
                self._issue(now, spec.family, spec.start, spec)
            else:
                self._issue(now, spec.family, spec.start)
        elif not self.page:
            self._issue(now, self.family, self._block())

    def _page(self, page):
        if page.revision != self.context[1]:
            if page.revision > self.context[1]:
                self.floor = page.revision
                self._sync()
                return
            raise ValueError
        self.floor = page.revision
        if self.verify:
            plan, autosave = self.verify
            spec = plan.recipe
            self.verify = None
            self.cursor = spec.start
            self.page = page if self._block() == page.start else None
            if _range(page, spec) != plan.values:
                self._change("Création reçue mais contenu différent · vérifier le pool", True)
            elif autosave:
                self._change("Presets créés · sauvegarde automatique suspendue", True)
            else:
                self._change(f"{spec.count} presets créés et relus · {spec.start} à {spec.end}")
            return
        self.page = page
        if self.start and not self.build:
            _require(0 <= self.start - page.start < len(page.values))
        if self.start and not self.build and page.values[self.start - page.start] is not None:
            self.start = None
            self._change("Emplacement déjà occupé · choisir une case libre", True)
        else:
            self.v.request()

    def receive(self, line):
        if type(line) is not str:
            return False
        match = _REPLY.match(line)
        if not match or match[1] in ("CREATEPRESETS", "PRESETEDIT"):
            self._receipt(line, match)
            return False  # Journal and autosave updates must reach the rest of the desk.
        if match.groups() not in self.tickets:
            return False
        request = self.read
        if not request or match.groups() != (request.verb, str(request.tag)):
            return True
        self.read = None
        if self._sync() != request.key:
            return True
        try:
            _require(0 <= monotonic() - request.sent < TIMEOUT)
            if request.verb == "PRESETPAGE":
                self._page(parse_page(line, request.tag, request.family, request.start))
            else:
                _require(self.build and self.page and self._recipe() == self.build)
                self.plan = parse_plan(line, request.tag, self.build, self.page)
                self.cursor = self.build.start
                self.build = None
                self._change()
        except ValueError:
            self._fail()
        return True

    def _receipt(self, line, match):
        req = self.write
        if not req or self.process is not self.v.process or self.v.process is not self.v.desk.proc:
            return
        applied = _APPLIED.fullmatch(line) if len(line) < 8192 else None
        if not (match and match[2] == str(req.tag) or applied and applied[2] == str(req.tag)):
            return
        self.write = None
        plan = req.plan
        spec = plan.recipe
        revision = plan.revision + 1
        exact = (
            f"OK CREATEPRESETS #{req.tag} {spec.family} {spec.start} "
            f"count={spec.count} revision={revision}"
        )
        if line.startswith("ERR PRESETEDIT "):
            self._fail("Création refusée · relire les emplacements")
        elif not 0 <= monotonic() - req.sent < TIMEOUT or not (
            line == exact or applied and int(applied[1]) == revision
        ):
            self._fail("Réponse non confirmée · contrôler le pool")
        else:
            self._drop()
            self.floor = revision
            self.verify = (plan, bool(applied))
            self._change("Vérification du pool après création")

    def _span(self):
        low, high = (self.plan.recipe.start, self.plan.recipe.end) if self.plan else (1, LAST)
        page = (self.cursor - low) // self.capacity
        first = low + page * self.capacity
        return first, min(high, first + self.capacity - 1), page + 1, (high - low) // self.capacity + 1

    def _move(self, dest, choose=False):
        self.cursor = dest
        if self.plan:
            self._change()
            return
        if (self.page and self._block() != self.page.start) or (
            self.read and self._block() != self.read.start
        ):
            self.page = self.read = None
        self.start = None
        if choose:
            if self.page and self.page.values[dest - self.page.start] is not None:
                self._change("Emplacement déjà occupé · choisir une case libre", True)
                return
            self.start = dest
        self._change()

    def _can_preview(self):
        spec = self._recipe()
        return (
            self.start is not None
            and self.page is not None
            and self.context is not None
            and self.page.revision == self.context[1]
            and self.page.family == spec.family
            and 0 <= self.start - self.page.start < len(self.page.values)
            and self.page.values[self.start - self.page.start] is None
            and spec.end <= LAST
        )

    def _ready(self):
        if not (
            self.plan
            and self._can_preview()
            and self.plan.recipe == self._recipe()
            and self.plan.revision == self.page.revision < MAX
            and not any(self.plan.busy)
        ):
            return False
        try:
            return all(slot is None for slot in _range(self.page, self.plan.recipe))
        except ValueError:
            return False

    def _commit(self):
        now = monotonic()
        plan, armed = self.review
        self.review = None
        if (
            not 0 <= now - armed < CONFIRM
            or plan is not self.plan
            or not self._ready()
            or plan.values != plan.recipe.samples()
        ):
            self._fail("Confirmation expirée ou aperçu modifié · relire le pool")
            return
        spec = plan.recipe
        tag = next(TAGS)
        self.write = _Request("PRESETEDIT", tag, now, self.context, self.family, spec.start, plan)
        self._change("Création en attente du moteur")
        try:
            cmd = f"PRESETEDIT {plan.revision} {tag} CREATEPRESETS {spec.spec}"
            if self.v.desk.dispatch(cmd) is False:
                raise RuntimeError
        except (OSError, RuntimeError, ValueError):
            self.write = None
            self._fail("Envoi non confirmé · vérifier le pool")

    def _limits(self):
        name, low, high = FIELDS[self.edit]
        return name, low, self._span()[3] if self.edit == "page" else high

    def _number(self, value):
        field = self.edit
        _, low, high = self._limits()
        if not low <= value <= high:
            return
        self.edit = self.digits = ""
        if field == "start":
            self._move(value, True)
        elif field == "page":
            self._move((self.start if self.plan else 1) + (value - 1) * self.capacity)
        else:
            setattr(self, field, value)
            self._change()

    def _cancel(self):
        if self.edit:
            self.edit = self.digits = ""
        elif self.review:
            self.review = None
        elif self.plan or self.build:
            self.cursor = self.start
            self.plan = self.build = self.read = None
            if self.page and self.page.start != self._block():
                self.page = None
        else:
            return False
        self._change()
        return True

    def _act(self, op):
        if self.write:
            return
        if self.error:
            if op == "retry":
                self.error = ""
                self._change()
            return
        if self.verify:
            return
        if op == "cancel":
            self._cancel()
            return
        if self.review:
            if op == "confirm" and op in self.hot:
                self._commit()
            return
        if self.edit:
            if op == "accept":
                self._number(int(self.digits or 0))
                return
            if op == "erase":
                self.digits = self.digits[:-1]
            elif op == "clear":
                self.digits = ""
            elif len(op) == 1 and op in "0123456789" and len(self.digits) < len(str(self._limits()[2])):
                self.digits = (self.digits + op).lstrip("0")
            self._change()
            return
        if self.build:
            return
        first, last, _, _ = self._span()
        low, high = (self.start, self.plan.recipe.end) if self.plan else (1, LAST)
        delta = {"left": -1, "right": 1, "up": -self.cols, "down": self.cols}
        if op in delta:
            self._move(min(high, max(low, self.cursor + delta[op])))
        elif op in ("home", "prev", "next", "end"):
            dest = {"home": low, "prev": first - self.capacity, "next": last + 1, "end": high}[op]
            if low <= dest <= high:
                self._move(dest)
        elif op == "page":
            self.edit = "page"
            self._change()
        elif op.startswith("slot:"):
            self._move(int(op[5:]), True)
        elif self.plan:
            if op == "conflict" and any(self.plan.busy):
                self._move(self.start + self.plan.busy.index(True))
            elif op == "create" and self._ready():
                self.review = self.plan, monotonic()
                self._change()
        elif op in ("DIM", "COLOR") and op != self.family:
            self._drop()
            self.family, self.cursor = op, 1
            self._change()
        elif op == "preview" and self._can_preview():
            self.build = self._recipe()
            self._change()
        elif op == "order" and self.family == "COLOR":
            self.order = "SATURATION" if self.order == "HUE" else "HUE"
            self._change()
        elif op in FIELDS and (op == "start" or (op == "step") == (self.family == "DIM")):
            self.edit = op
            self._change()
        elif op.startswith(("inc:", "dec:")):
            field = op[4:]
            _, low, high = FIELDS[field]
            setattr(
                self, field, min(high, max(low, getattr(self, field) + (1 if op.startswith("inc") else -1)))
            )
            self._change()

    def action(self, key):
        if not isinstance(key, str) or not key.startswith(PREFIX):
            return False
        if self._sync():
            base = f"{PREFIX}{self.serial}:"
            if key.startswith(base) and key[len(base) :] in self.hot:
                self._act(key[len(base) :])
        return True

    def key(self, event):
        sym = event.keysym
        live = self._sync()
        if sym == "Escape":
            return "break" if live and not self.write and self._cancel() else None
        if not live:
            return "break"
        enter = sym in ("Return", "KP_Enter")
        state = getattr(event, "state", 0)
        if state & (8 | 64 | 128 | 0x20000):
            return "break"
        if state & 4:
            if enter and self.review and not state & 1:
                self._act("confirm")
            return "break"
        digit = sym.removeprefix("KP_")
        if len(digit) == 1 and digit in "0123456789":
            if not self.edit:
                self._act("page" if self.plan else "start")
            self._act(digit)
        elif self.edit:
            self._act("accept" if enter else {"BackSpace": "erase", "Delete": "clear"}.get(sym, ""))
        elif enter:
            if self.error:
                self._act("retry")
            elif self.plan:
                self._act("create")
            elif self.start:
                self._act("preview")
            elif self.page:
                self._act(f"slot:{self.cursor}")
        else:
            shortcuts = {
                "tab": "COLOR" if self.family == "DIM" else "DIM",
                "d": "DIM",
                "c": "COLOR",
                "i": "step",
                "h": "hues",
                "s": "sats",
                "o": "order",
                "f": "start",
                "p": "preview",
                "prior": "prev",
                "next": "next",
                "home": "home",
                "end": "end",
                "left": "left",
                "right": "right",
                "up": "up",
                "down": "down",
                "g": "page",
                "r": "retry",
            }
            self._act(shortcuts.get(sym.lower(), ""))
        return "break"

    def _bind(self, op, enabled=True):
        if not enabled:
            return ""
        self.hot.add(op)
        return f"{PREFIX}{self.serial}:{op}"

    def _button(self, p, box, op, label, tip, on=True, lit=False):
        p.button(
            box,
            self._bind(op, on),
            label,
            lit,
            fg=None if on or lit else DIM,
            tip=tip,
            size=self.unit,
            edge=YELLOW if lit else "",
            bold=lit,
        )

    def draw(self, p, box):
        live = self._sync()
        x, y, r, b = box
        w, h = r - x, b - y
        self.hot.clear()
        if not self._visible():
            return
        self.unit = u = max(11, min(17, w / 70, h / 32)) / p.scale
        p.box(*box, BLACK)
        if not live or w < 700 or h < 320:
            text = "Agrandir Show Creator" if live else "En attente du spectacle à jour"
            p.txt((x + r) / 2, (y + b) / 2, text, SOFT, u, width=w - 10)
            return
        if self.edit:
            self._pad(p, box)
            return
        if self.review:
            self._review(p, box)
            return
        self.cols, rows = (15, 8) if w >= 1550 and h >= 710 else (10, 6) if w >= 1030 and h >= 450 else (8, 5)
        self.capacity = self.cols * rows
        left = max(231, min(410, round(w * 0.305)))
        head = max(36, min(66, round(h * 0.108)))
        foot = min(80, round(h * 0.144))
        split = x + left
        ready = not (self.error or self.write or self.verify or self.build)
        for i, (op, title, letter) in enumerate((("DIM", "Dimmer", "D"), ("COLOR", "Color", "C"))):
            a = x + i * left / 2
            self._button(
                p,
                (a, y, a + left / 2, y + head),
                op,
                title,
                f"Presets universels · {letter}",
                ready and not self.plan,
                self.family == op,
            )
        self._settings(p, (x, y + head, split - 1, b - foot), ready and not self.plan)
        self._header(p, (split + 2, y, r, y + head), ready)
        self._pool(p, (split + 2, y + head + 1, r, b - foot), ready)
        self._footer(p, (x, b - foot + 1, r, b))

    def _settings(self, p, box, enabled):
        x, y, r, b = box
        u = self.unit
        w, h = r - x, b - y
        spec = self._recipe()
        p.box(*box, WORK)
        fields = ("start", "step") if self.family == "DIM" else ("start", "hues", "sats", "order")
        step = h / (len(fields) + 1.48)
        for i, field in enumerate(fields):
            t = y + i * step
            a, d = x + 2, r - 2
            value = getattr(self, field)
            if field == "order":
                name, text, tip = "Sort By", value.title(), "Changer l’ordre des couleurs · O"
            else:
                name, lo, hi = FIELDS[field]
                text = str(value or "—") + (" %" if field == "step" else "")
                letter = {"start": "F", "step": "I", "hues": "H", "sats": "S"}[field]
                tip = f"{name} · {lo} à {hi} · {letter}"
                if field != "start" and enabled:
                    margin = min(step, w * 0.175)
                    for op, sym, za, ok in (
                        ("dec:", "−", a, value > lo),
                        ("inc:", "+", d - margin, value < hi),
                    ):
                        self._button(p, (za, t + 1, za + margin, t + step - 1), op + field, sym, tip, ok)
                    a, d = a + margin, d - margin
            inner = (a, t + 1, d, t + step - 1)
            p.bevel(a + 1, t + 2, d - 1, t + step - 2, KEY if enabled else RULE)
            p.txt((a + d) / 2, t + 0.28 * step, name, SOFT, u * 0.94, width=d - a - 6)
            p.txt(
                (a + d) / 2,
                t + 0.7 * step,
                text,
                YELLOW if value else DIM,
                u * 1.2,
                bold=True,
                width=d - a - 6,
            )
            p.region(self._bind(field, enabled), inner, tip)
        t = y + len(fields) * step
        label = "Aperçu vérifié" if self.plan else "Simulation"
        p.txt(x + 10, t + step * 0.25, label, SOFT, u * 0.93, "w", width=w * 0.45)
        p.txt(r - 10, t + step * 0.25, f"{spec.count} presets", WHITE, u, "e", True, width=w * 0.46)
        values = self.plan.values if self.plan else spec.samples()
        n = min(len(values), int((w - 20) / 3))
        for i in range(n):
            col = self._ink(values[round(i * (len(values) - 1) / (n - 1))])
            a, d = x + 10 + i * (w - 20) / n, x + 10 + (i + 1) * (w - 20) / n
            p.box(a, t + step * 0.52, d - (1 if n < 30 else 0), t + step * 0.87, col)
        span = f"{spec.start}  –  {spec.end}" if self.start else "Départ à choisir"
        if self.plan and any(self.plan.busy):
            span = f"{sum(self.plan.busy)} occupé(s) sur {spec.count}"
        p.txt(
            (x + r) / 2,
            t + step * 1.17,
            span,
            (
                ORANGE
                if spec.end > LAST or self.plan and any(self.plan.busy)
                else YELLOW if self.start else SOFT
            ),
            u,
            bold=True,
            width=w - 10,
        )

    def _header(self, p, box, enabled):
        x, y, r, b = box
        u, h, w = self.unit, b - y, r - x
        p.box(*box, CAP)
        first, last, page, total = self._span()
        dx = min(h * 1.2, w * 0.093)
        field = min(w * 0.234, 150)
        pos = r - 4 * dx - field
        for op, sym, width, on, tip in (
            ("home", "|‹", dx, page > 1, "Début · Home"),
            ("prev", "‹", dx, page > 1, "Page précédente"),
            ("page", f"{page} / {total}", field, total > 1, "Saisir un numéro de page · G"),
            ("next", "›", dx, page < total, "Page suivante"),
            ("end", "›|", dx, page < total, "Fin · End"),
        ):
            self._button(p, (pos, y, pos + width, b), op, sym, tip, enabled and on)
            pos += width
        p.icon("grid", x + h * 0.47, (y + b) / 2, h * 0.50, BLACK)
        title = "Preview" if self.plan else "Presets"
        p.txt(
            x + h * 0.92,
            (y + b) / 2,
            f"{title}   {first} – {last}",
            BLACK,
            u,
            "w",
            True,
            width=w - 4 * dx - field - h,
        )

    @staticmethod
    def _ink(value):
        channels = (value,) * 3 if type(value) is int else value
        return "#" + "".join(f"{(c+128)//257:02x}" for c in channels)

    def _describe(self, value):
        if value is None:
            return "libre"
        if value == OTHER:
            return "autre attribut"
        if type(value) is int:
            return f"{100*value/LAST:.2f}".rstrip("0").rstrip(".") + " %"
        return self._ink(value).upper()

    def _pool(self, p, box, enabled):
        x, y, r, b = box
        u = self.unit
        if not self.page or self.build:
            text = (
                "Lecture indisponible"
                if self.error
                else (
                    "Contrôle de la proposition…"
                    if self.build
                    else "Vérification de la création…" if self.verify else "Lecture des presets…"
                )
            )
            p.txt((x + r) / 2, (y + b) / 2, text, SOFT, u)
            return
        first, last, _, _ = self._span()
        width, height = (r - x) / self.cols, (b - y) * self.cols / self.capacity
        spec = self._recipe()
        for ident in range(first, last + 1):
            row, col = divmod(ident - first, self.cols)
            a, t = x + col * width, y + row * height
            d, z = a + width, t + height
            value = self.page.values[ident - self.page.start]
            shown = self.plan.values[ident - self.start] if self.plan else value
            target = self.start and self.start <= ident <= spec.end
            clash = target and value is not None
            focus = ident == self.cursor
            edge = RED if clash else YELLOW if ident == self.start else CYAN if focus else ""
            base = "#493034" if clash else "#38404a" if target else KEY if shown is not None else RULE
            p.bevel(a + 1, t + 1, d - 1, z - 1, edge or base)
            if edge:
                p.bevel(a + 3, t + 3, d - 3, z - 3, base, 2)
            colour = WHITE if shown is not None else YELLOW if target else CYAN if focus else CAP
            p.txt(a + 6, t + height * 0.26, ident, colour, u * 0.94, "w", True, width=width - 12)
            if clash:
                p.box(d - 11, t + 5, d - 5, t + 11, RED)
            if shown not in (None, OTHER):
                p.box(a + 5, t + height * 0.47, d - 5, z - 5, self._ink(shown))
            if shown == OTHER or type(shown) is int:
                label = "Pris" if shown == OTHER else f"{round(100*shown/LAST)} %"
                fg = ORANGE if shown == OTHER else BLACK if shown > 31600 else WHITE
                p.txt((a + d) / 2, t + height * 0.69, label, fg, u * 0.90, bold=True, width=width - 12)
            tip = f"{ident} · {self._describe(shown)}"
            if shown not in (None, OTHER):
                precise = str(shown) if type(shown) is int else " / ".join(map(str, shown))
                tip += f" · 16 bits {precise}"
            if clash:
                tip += f" · déjà pris ({self._describe(value)})"
            p.region(self._bind(f"slot:{ident}", enabled), (a, t, d, z), tip)

    def _footer(self, p, box):
        x, y, r, b = box
        area = min((r - x) * 0.196, 248)
        u = self.unit
        spec = self._recipe()
        p.box(*box, WORK)
        tip = "Choisir une case libre ou saisir le premier numéro · F"
        msg, color = self.note, ORANGE if self.warning else SOFT
        actions = []
        if self.error:
            actions.append(("retry", "Refresh", "Relire le pool · R", True))
        elif self.write or self.verify:
            pass
        elif self.plan:
            actions.append(("cancel", "Back", "Revenir aux réglages · Échap", True))
            if any(self.plan.busy):
                actions.append(("conflict", "First Conflict", "Voir le premier emplacement occupé", True))
                msg, color = "Création bloquée · aucun remplacement", RED
            else:
                label = "Create Dimmer" if self.family == "DIM" else "Create Color"
                actions.append(
                    ("create", label, "Revoir les paramètres avant confirmation · Entrée", self._ready())
                )
                msg = msg or f"{spec.count} emplacements libres · révision {self.plan.revision}"
        elif self.build:
            actions.append(("cancel", "Cancel", "Annuler l’aperçu · Échap", True))
            msg = "Vérification des valeurs et des emplacements"
        else:
            actions.append(
                ("preview", "Preview", "Contrôler toute la plage sans créer · P", self._can_preview())
            )
            if self.start and spec.end > LAST:
                msg, color = f"Pas assez de place · départ maximal {LAST-spec.count+1}", ORANGE
            if not msg and self.start:
                msg = "Aperçu disponible sans écriture · P" if self.page else "Vérification du départ…"
        for op, title, hint, on in reversed(actions):
            self._button(p, (r - area, y, r, b), op, title, hint, on, op not in ("cancel", "conflict") and on)
            r -= area
        detail = "I  Incrément" if self.family == "DIM" else "H  Teintes     S  Saturations     O  Tri"
        if self.plan:
            value = self.plan.values[self.cursor - self.start]
            current = self.page.values[self.cursor - self.page.start]
            detail = f"{self.cursor}   {self._describe(value)}   ·   actuel {self._describe(current)}"
        else:
            detail += "     G  Page"
        p.txt(x + 11, y + (b - y) * 0.31, msg or tip, color, u, "w", True, width=r - x - 22)
        p.txt(x + 11, y + (b - y) * 0.73, detail, DIM, u * 0.92, "w", width=r - x - 22)

    def _dialog(self, p, box, title, width, height):
        x, y, r, b = box
        w, h = min(width, r - x - 14), min(height, b - y - 14)
        x, y = (x + r - w) / 2, (y + b - h) / 2
        r, b = x + w, y + h
        head = h * 0.14
        p.box(x, y, r, b, RULE)
        p.box(x, y, r, y + head, CAP)
        p.box(x + 2, y + 2, x + 6, y + head - 2, YELLOW)
        p.txt(x + 16, y + head / 2, title, BLACK, self.unit * 1.18, "w", True, width=w * 0.62)
        self._button(p, (r - w * 0.24, y, r, y + head), "cancel", "Cancel", "Annuler · Échap")
        return x, y + head, r, b

    def _pad(self, p, box):
        title, low, high = self._limits()
        x, y, r, b = self._dialog(p, box, title, 500, 455)
        u, w = self.unit, r - x
        h = (b - y) / 5
        ok = low <= int(self.digits or 0) <= high
        p.box(x + 3, y + 3, r - 3, y + h - 2, WORK)
        p.txt(x + 13, y + h / 2, f"{low} – {high}", SOFT, u * 1.15, "w")
        p.txt(r - 12, y + h / 2, self.digits or "—", YELLOW if ok else ORANGE, u * 1.5, "e", True)
        t = y + h
        for i, (op, text) in enumerate(
            (
                ("7", "7"),
                ("8", "8"),
                ("9", "9"),
                ("erase", "⌫"),
                ("4", "4"),
                ("5", "5"),
                ("6", "6"),
                ("clear", "Clear"),
                ("1", "1"),
                ("2", "2"),
                ("3", "3"),
                ("0", "0"),
            )
        ):
            row, col = divmod(i, 4)
            a = x + col * w / 4
            tip = {"erase": "Effacer le dernier chiffre", "clear": "Effacer la saisie"}.get(op, text)
            self._button(p, (a, t + row * h, a + w / 4, t + (row + 1) * h), op, text, tip)
        self._button(p, (x, b - h, r, b), "accept", "Enter", "Valider la valeur · Entrée", ok, ok)

    def _review(self, p, box):
        plan = self.plan
        spec = plan.recipe
        dim = spec.family == "DIM"
        title = "Create Dimmer" if dim else "Create Color"
        x, y, r, b = self._dialog(p, box, title, 620, 384)
        u, w, h = self.unit, r - x, b - y
        mid = (x + r) / 2
        data = (
            f"Dimmer Increment   {spec.step} %"
            if dim
            else f"Hue   {spec.hues}    ×    Saturation   {spec.sats}      ·      Sort By   {spec.order.title()}"
        )
        p.txt(
            mid,
            y + h * 0.12,
            f"{spec.count} presets   ·   {spec.start} – {spec.end}",
            YELLOW,
            u * 1.40,
            bold=True,
        )
        p.txt(mid, y + h * 0.27, data, WHITE, u * 1.05, width=w - 22)
        n = min(spec.count, int((w - 40) / 4))
        for i in range(n):
            col = self._ink(plan.values[round(i * (spec.count - 1) / (n - 1))])
            p.box(x + 20 + i * (w - 40) / n, y + h * 0.36, x + 20 + (i + 1) * (w - 40) / n, y + h * 0.52, col)
        p.txt(
            mid,
            y + h * 0.62,
            f"Révision {plan.revision}   ·   Toutes les cases sont libres",
            SOFT,
            u,
            width=w - 20,
        )
        p.txt(
            mid,
            y + h * 0.74,
            "Confirmer pour créer dans le spectacle · Ctrl + Entrée",
            WHITE,
            u,
            width=w - 20,
        )
        self._button(
            p,
            (x + w * 0.20, y + h * 0.81, r - w * 0.20, b - 4),
            "confirm",
            "Confirm",
            "Créer exactement les presets affichés",
            self._ready(),
            True,
        )
