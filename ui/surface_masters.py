"""Quick panels for real Lanterne masters. No writes while a contact is down."""

from dataclasses import dataclass
from itertools import count
from math import ceil, cos, floor, isfinite, radians, sin
import time

if __package__:
    from . import calibration, mix, sequence_rate, surface_data
    from .surface_paint import (
        BLACK,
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
        CYAN,
        ORANGE,
        PURPLE,
    )
    from .surface_sheet import CAP, CHIP, RULER, VALUE
else:
    import calibration, mix, sequence_rate, surface_data
    from surface_paint import (
        BLACK,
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
        CYAN,
        ORANGE,
        PURPLE,
    )
    from surface_sheet import CAP, CHIP, RULER, VALUE


PREFIX = "masters:"
QUICK = ("masters", "custom")
TABS = ("Master Controls", "Playback Masters", "Group Masters", "Speed")
LEVEL = 65535
PERIOD = {"MIXVIEW": 0.7, "INSPECT": 1.2, "RATEVIEW": 0.25}
TAGS = count(1 << 30)
TTL = 2.0
RATES = (50, 75, 100, 125, 150, 200)
AQUA = "#68e9cb"


def tag():
    value = next(TAGS)
    if value >= 1 << 31:
        raise ValueError("Série de lectures épuisée")
    return value


def name(key, sequence):
    if key == "grand":
        return "Grand Master"
    if key == "seq":
        return f"S{sequence}"
    if key == "speed":
        return "Speed"
    return ("Playback " if key.startswith("p") else "Groupe ") + key[1:]


def display(key, raw):
    if raw is None:
        return "—"
    if key == "speed":
        return f"{raw}%"
    if raw in (0, LEVEL):
        return "100%" if raw else "0%"
    if raw < 33:
        return "<0.1%"
    if raw > LEVEL - 33:
        return ">99.9%"
    return f"{100*raw/LEVEL:.1f}%"


def fraction(key, value):
    if key == "speed":
        return 0.5 + (value - 100) / (198 if value < 100 else 600)
    return value / LEVEL


def convert(key, ratio):
    ratio = min(1.0, max(0.0, ratio))
    if key == "speed":
        return round(100 + (ratio - 0.5) * (198 if ratio < 0.5 else 600))
    return round(ratio * LEVEL)


def probe(page, chosen=None):
    """Only expose a group through a named FID from the actual SURFACE page."""
    choices = []
    for row in page.fixtures:
        attr = next((a for a, v in zip(surface_data.ATTRS, row.values) if v is not None), None)
        if attr:
            choices.append((row.id, attr))
    for prefer in (chosen, page.first):
        for pair in choices:
            if pair[0] == prefer:
                return pair, choices
    return (choices[0] if choices else None), choices


def inside(area, x, y):
    return area and isfinite(x) and isfinite(y) and area[0] <= x < area[2] and area[1] <= y < area[3]


@dataclass(frozen=True)
class Query:
    ticket: int
    sent: float
    stamp: tuple
    target: tuple


@dataclass(frozen=True)
class Target:
    base: tuple
    key: str
    raw: int
    clock: tuple | None


@dataclass(frozen=True)
class Proposal:
    target: Target
    value: int
    serial: int


@dataclass
class Contact:
    region: str
    area: tuple
    target: Target
    operation: str
    y: float
    value: int
    moved: bool = False


@dataclass
class Pending:
    target: Target
    value: int
    verb: str
    expected: str
    revision: int
    token: str | None
    sent: float
    ack: bool = False


class Masters:
    def __init__(self, v):
        self.v = v
        self.slots = ["p1", "p2", "p3", "p4"]
        self.serial = 0
        self.pending = None
        self.reset()

    def reset(self):
        self.notice = "Dernier réglage à vérifier" if self.pending else ""
        self.ink = ORANGE
        self.tab = self.page = self.pick_page = self.area = 0
        self.pick = self.pinned = self.drag = self.review = self.pending = None
        self.queries, self.samples, self.until = {}, {}, {}
        self.ready_at = {}
        self.controls = {}
        self.base = self.process = self.anchor = None
        self.selection = None
        self.page_size = self.pick_size = 1

    def cancel(self, full=True):
        self.drag = None
        if full:
            self.review = self.pick = None
            self.controls.clear()

    def visible(self):
        v = self.v
        return (
            v.active
            and not v.keys
            and not v.modal
            and v.screen.quick in QUICK
            and v.screen.uses(v.screen.quick)
        )

    def stamp(self):
        v = self.v
        if (
            not self.visible()
            or not v.live
            or v.data is None
            or v.process is None
            or v.process is not v.desk.proc
            or v.process.poll() is not None
        ):
            return None
        d = v.data
        if d.sequence != v.sequence or (d.universe, d.start, d.base, d.sequence, d.cue_start) != v.context():
            return None
        return (
            id(v.process),
            v.context(),
            v.screen.quick,
            v.screen.views.panes,
            d.revision,
            d.active,
            d.master,
            d.mode,
            d.fader,
            d.priority,
            d.first,
            d.selected,
            d.blind,
            tuple((f.id, f.mode, f.address, f.rank) for f in d.fixtures),
            probe(d, self.pinned)[0],
        )

    def _ready(self):
        return self.base is not None and self.base == self.stamp()

    def _say(self, text, color=ORANGE):
        self.notice, self.ink = text, color
        self.v.request()

    def _clear_reads(self):
        self.queries.clear()
        self.samples.clear()
        self.until.clear()
        self.ready_at.clear()

    def _forget(self, kind):
        self.queries.pop(kind, None)
        self.samples.pop(kind, None)
        self.until.pop(kind, None)
        self.ready_at.pop(kind, None)

    def sample(self, kind, now=None):
        now = time.monotonic() if now is None else now
        return self.samples.get(kind) if now < self.until.get(kind, 0) else None

    def _ask(self, kind, target, now):
        if kind in self.queries or now < self.ready_at.get(kind, 0):
            return
        self.ready_at[kind] = now + PERIOD[kind]
        try:
            ticket = tag()
            self.queries[kind] = Query(ticket, now, self.base, target)
            line = " ".join(map(str, (kind, *target, ticket)))
            if not self.v.desk.poll_display(line):
                raise ValueError
        except (OSError, ValueError):
            self._unavailable(kind, now)

    def _unavailable(self, kind, now):
        self._forget(kind)
        self.ready_at[kind] = now + TTL
        self.drag = self.review = None
        self._say(
            {"MIXVIEW": "Mixage à relire", "INSPECT": "Groupes à relire", "RATEVIEW": "Horloge à relire"}[
                kind
            ]
        )

    def tick(self, now):
        v = self.v
        if not self.visible() or (self.process is not None and self.process is not v.desk.proc):
            if self.base or self.pending or self.queries or self.drag or self.review or self.pick is not None:
                self.reset()
            return
        if self.pending and not 0 <= now - self.pending.sent < TTL:
            self._fail("Résultat inconnu · Vérifier le réglage")
        stamp = self.stamp()
        if stamp is None:
            self.cancel()
            self._clear_reads()
            self.base = None
            return
        d = v.data
        selection = (v.context(), d.first, d.selected)
        if self.selection != selection:
            self.selection = selection
            self.pinned = None
            stamp = self.stamp()
        if stamp != self.base:
            self.process = v.process
            self.cancel()
            self._clear_reads()
            self.base = stamp
            self.anchor = None
            v.request()
        for kind, q in tuple(self.queries.items()):
            if not 0 <= now - q.sent < TTL:
                self._unavailable(kind, now)
        for kind in tuple(self.samples):
            if self.sample(kind, now) is None:
                self.samples.pop(kind, None)
                v.request()
        if self.review and self.target(self.review.target.key) != self.review.target:
            self.review = None
            self._say("Cible modifiée · Geste annulé")
        if self.pending and not self.pending.ack:
            return
        self._verify()
        if self.base is None:
            return
        self._ask("MIXVIEW", (0, "DIM", 0), now)
        if stamp[-1] is not None:
            self._ask("INSPECT", stamp[-1], now)
        if d.active:
            self._ask("RATEVIEW", (v.sequence,), now)

    def _parse(self, kind, line, q):
        d = self.v.data
        if kind == "RATEVIEW":
            value = sequence_rate.parse_rate_view(line)
            if (value.seq, value.cue) != (str(d.sequence), str(d.active)):
                raise ValueError
            value.check_after(self.anchor)
            self.anchor = value
            return value
        if not line.isascii() or not line.isprintable() or "  " in line:
            raise ValueError
        items = line.split(" ")[3:]
        if kind == "MIXVIEW":
            value = mix.parse_view(items, q.target)
            if list(value.rows) != sorted(value.rows):
                raise ValueError
            row = value.rows.get(d.sequence)
            if row:
                if (row.cue or 0, row.fader, row.mode, row.priority) != (
                    d.active,
                    d.fader,
                    d.mode,
                    d.priority,
                ):
                    raise ValueError
            elif d.mode != "-" and (value.total <= mix.PAGE or d.sequence <= max(value.rows)):
                raise ValueError
        else:
            value = calibration.parse_snapshot(items, q.target)
        if (value.revision, value.master) != (d.revision, d.master):
            raise ValueError
        return value

    def receive(self, line):
        """Only consume exact private tickets. An edit receipt belongs to every view."""
        if not line.startswith(("OK ", "ERR ")):
            return False
        head = line.split(" ", 3)
        kind = head[1]
        query = self.queries.get(kind)
        if query and head[2:3] == [f"#{query.ticket}"]:
            del self.queries[kind]
            now = time.monotonic()
            if query.stamp != self.stamp() or query.stamp != self.base:
                return True
            try:
                if not 0 <= now - query.sent < TTL or not line.startswith("OK ") or len(line) > 1_500_000:
                    raise ValueError
                self.samples[kind] = self._parse(kind, line, query)
                self.until[kind] = query.sent + TTL
            except (ValueError, OverflowError, KeyError):
                self._unavailable(kind, now)
            self._verify()
            self.v.request()
            return True

        pending = self.pending
        if pending and not pending.ack:
            if not self.visible() or self.process is not self.v.desk.proc:
                self.reset()
            elif line == pending.expected:
                now = time.monotonic()
                if not 0 <= now - pending.sent < TTL:
                    self._fail("Accusé tardif · Vérifier le réglage")
                else:
                    pending.ack, pending.sent = True, now
                    self._clear_reads()
                    self._say("Relecture du réglage…", CYAN)
            elif line.startswith("ERR commande appliquée"):
                self._fail("Application signalée · Vérifier la sauvegarde")
            elif line.startswith(f"ERR {pending.verb} "):
                self._fail("Commande refusée · Relire avant de reprendre")
        if kind in ("GO", "NEXT", "BACK", "HOLDSEQ", "RATESEQ", "STOP", "RELEASE"):
            self._forget("RATEVIEW")
            if self.drag and self.drag.target.clock:
                self.cancel(False)
            if self.visible():
                self.v.request()
        return False

    def _fail(self, reason):
        self.pending = self.review = self.drag = None
        self._clear_reads()
        self.base = None
        self._say(reason)

    def _verify(self):
        p = self.pending
        if not p or not p.ack or not self._ready():
            return
        d = self.v.data
        if d.revision < p.revision:
            return
        if (
            self.process is not self.v.desk.proc
            or self.base[:4] != p.target.base[:4]
            or d.revision != p.revision
        ):
            self._fail("Cible ou révision modifiée · Vérifier le réglage")
            return
        result = self.target(p.target.key)
        if not result:
            return
        if (
            result.raw != p.value
            or p.token
            and (not result.clock or result.clock[3] != p.token or result.clock[:2] != p.target.clock[:2])
        ):
            self._fail("Valeur ou départ différent · Vérifier la lecture")
            return
        self.pending = None
        self._say("Valeur relue", GREEN)

    def raw(self, key):
        d = self.v.data
        if key == "grand":
            return d.master
        if key == "seq":
            return d.fader if d.mode != "-" else None
        if key in ("speed", "hold"):
            clock = self.sample("RATEVIEW")
            if clock:
                return clock.rate if key == "speed" else int(clock.state == "HELD")
            return None
        source = self.sample("MIXVIEW" if key.startswith("p") else "INSPECT")
        if (
            source
            and key[:1] in ("p", "g")
            and 2 <= len(key) <= 6
            and key[1:].isascii()
            and key[1:].isdecimal()
            and key[1] != "0"
        ):
            return source.groups.get(int(key[1:]))
        return None

    def target(self, key):
        if not self._ready():
            return None
        raw = self.raw(key)
        if raw is None:
            return None
        clock = self.sample("RATEVIEW") if key in ("speed", "hold") else None
        if key in ("speed", "hold") and not clock:
            return None
        return Target(self.base, key, raw, clock.identity if clock else None)

    def _submit(self, target, value):
        if self.pending or self.target(target.key) != target:
            self._say("Cible modifiée · Geste annulé")
            return
        if value == target.raw:
            return
        key, d = target.key, self.v.data
        token = None
        revision = d.revision
        if target.clock:
            seq, cue, state, old, _ = target.clock
            order, generation = old.split(":")
            after = int(generation) + (1 if key == "hold" else 2)
            if after > sequence_rate.MAX:
                self._say("Compteur saturé · Attendre un nouveau départ")
                return
            token = f"{order}:{after}"
            if key == "hold":
                verb = "HOLDSEQ"
                state = "HELD" if value else "RUNNING"
                command = f"{verb} {seq} {'ON' if value else 'OFF'} {old}"
            else:
                verb = "RATESEQ"
                command = f"{verb} {seq} {value} {old}"
            expected = f"OK {verb} seq={seq} cue={cue} state={state} token={token}"
            if key == "speed":
                expected += f" rate={value}"
        else:
            if revision == mix.U64:
                self._say("Révision maximale atteinte")
                return
            verb = "MIXEDIT"
            if key == "grand":
                payload = f"MASTER {value}"
            elif key == "seq":
                payload = f"FADER {d.sequence} {value}"
            elif key.startswith("p"):
                payload = f"PLAYMASTER {key[1:]} {value}"
            else:
                verb = "CALIBEDIT"
                payload = f"INHIBIT {key[1:]} {value}"
            reference = f" IFLEVEL {target.raw}" if key == "seq" else ""
            command = f"{verb} {revision} {payload}{reference}"
            expected = "OK " + payload
            revision += 1
        self.pending = Pending(target, value, verb, expected, revision, token, time.monotonic())
        self._clear_reads()
        self.controls.clear()
        self._say("Réglage envoyé…", CYAN)
        try:
            self.v.send(command)
        except (OSError, ValueError):
            self._fail("Envoi interrompu · Vérifier le réglage")

    def _propose(self, target, value):
        if value == target.raw:
            return
        if not target.clock and value in (0, LEVEL):
            self.serial += 1
            self.controls.clear()
            self.review = Proposal(target, value, self.serial)
            self.v.request()
            return
        self._submit(target, value)

    def press(self, key, area, x, y):
        if key not in self.controls:
            return False
        self.cancel(False)
        box, target, op = self.controls[key]
        if area == box and inside(box, x, y) and not self.pending and self.target(target.key) == target:
            self.drag = Contact(key, box, target, op, y, target.raw)
            self.notice = ""
            self.v.request()
        return True

    def motion(self, x, y):
        d = self.drag
        if not d:
            return False
        if (
            not inside(d.area, x, y)
            or self.controls.get(d.region) != (d.area, d.target, d.operation)
            or self.v.paint.hit(x, y)[::2] != (d.region, d.area)
            or self.target(d.target.key) != d.target
        ):
            self.cancel(False)
            self._say("Geste annulé", SOFT)
            return True
        if d.operation in ("slide", "knob") and (d.moved or abs(d.y - y) >= 3):
            d.moved = True
            _, top, _, end = d.area
            if d.operation == "knob":
                ratio = fraction(d.target.key, d.target.raw) + (d.y - y) / (end - top)
            else:
                margin = min(13, (end - top) * 0.1)
                ratio = (end - margin - y) / (end - top - 2 * margin)
            d.value = convert(d.target.key, ratio)
            self.v.request()
        return True

    def release(self, x, y):
        if not self.motion(x, y):
            return False
        d, self.drag = self.drag, None
        self.v.focused = None
        if not d:
            return True
        old, op = d.target.raw, d.operation
        if op.startswith("confirm"):
            proposal, self.review = self.review, None
            if proposal and proposal.target == d.target and op == f"confirm{proposal.serial}":
                self._submit(d.target, proposal.value)
        elif op == "hold":
            self._submit(d.target, 1 - old)
        else:
            value = d.value
            if op in ("less", "more"):
                sign = 1 if op == "more" else -1
                value = (
                    max(1, min(400, old + sign))
                    if d.target.key == "speed"
                    else max(0, min(LEVEL, old + 655 * sign))
                )
            elif op == "half":
                value = max(1, round(old / 2))
            elif op == "twice":
                value = min(400, old * 2)
            elif op.startswith("rate"):
                value = int(op[4:])
            self._propose(d.target, value)
        self.v.request()
        return True

    def group_keys(self):
        view = self.sample("INSPECT") if self._ready() else None
        return [f"g{i}" for i in sorted(view.groups)] if view else []

    def action(self, key):
        if not key or not key.startswith(PREFIX) or not self.visible():
            return False
        op = key[len(PREFIX) :]
        # An action alone never changes a live value. Require the original down/up pair.
        if self.pending or key in self.controls or (self.review and op != "cancel"):
            return True
        self.cancel(False)
        self.controls.clear()
        if op == "cancel":
            self.cancel()
        elif op == "refresh":
            self._clear_reads()
            self.base = self.pick = None
            self.notice = ""
        elif op == "mix":
            self.v.desk.open_mix()
        elif op in ("prev", "next"):
            step = 1 if op == "next" else -1
            if self.pick is not None:
                size = self.pick_size
                total = 16 + len(self.group_keys())
                self.pick_page = min(max(0, (total - 1) // size), max(0, self.pick_page + step))
            else:
                total = 16 if self.tab == 1 else len(self.group_keys())
                self.page = min(max(0, (total - 1) // self.page_size), max(0, self.page + step))
        elif op in ("probe-", "probe+") and self._ready():
            pair, choices = probe(self.v.data, self.pinned)
            if pair and len(choices) > 1:
                offset = -1 if op == "probe-" else 1
                self.pinned = choices[(choices.index(pair) + offset) % len(choices)][0]
                self.page = 0
                self.pick = None
                self._forget("INSPECT")
                self.notice = ""
        elif self.v.screen.quick == "masters" and op in ("tab0", "tab1", "tab2", "tab3"):
            self.tab = int(op[-1])
            self.page = 0
            self.notice = ""
        elif self.v.screen.quick == "custom":
            if op in ("area0", "area1"):
                self.area = int(op[-1])
            elif op in ("bind0", "bind1", "bind2", "bind3"):
                self.pick = int(op[-1])
                self.pick_page = 0
            elif op.startswith("assign:") and self.pick is not None:
                item = op[7:]
                if (
                    item[:1] in ("g", "p")
                    and item != "grand"
                    and key in self.v.paint.names
                    and self.target(item)
                ):
                    if item in self.slots:
                        i = self.slots.index(item)
                        self.slots[i] = self.slots[self.pick]
                    self.slots[self.pick] = item
                    self.pick = None
                    self._say("Affectation locale · Sortie inchangée", GREEN)
            elif op == "defaults":
                self.pick = None
                self.slots = ["p1", "p2", "p3", "p4"]
                self._say("Affectations locales rétablies", GREEN)
        self.v.request()
        return True

    def draw(self, p, box, *rect, transient=True):
        if rect:
            if box is not self.v or len(rect) != 4:
                raise ValueError("Surface inconnue")
            x, y, w, h = rect
            box = x, y, x + w, y + h
        self.controls = {}
        _Panel(self, p, box, transient).draw()


class _Panel:
    def __init__(self, controller, paint, box, transient):
        self.c, self.p, self.v = controller, paint, controller.v
        self.transient = transient
        x, y, r, b = box
        self.x, self.y, self.r, self.b = ceil(x), ceil(y), floor(r), floor(b)
        self.w, self.h = self.r - self.x, self.b - self.y
        self.s = min(paint.scale, max(0.78, self.w / 820), max(0.78, self.h / 420))
        self.ready = controller._ready()
        self.data = self.v.data if self.ready else None
        self.clock = controller.sample("RATEVIEW") if self.ready else None
        self.mix = controller.sample("MIXVIEW") if self.ready else None
        self.inspection = controller.sample("INSPECT") if self.ready else None
        self.groups = controller.group_keys()
        self.custom = self.v.screen.quick == "custom"
        self.step = max(25, round(32 * self.s))
        self.gap = max(2, round(4 * self.s))
        self.small = self.w < 540 * self.s
        room = self.h - round(1.17 * self.step) - self.step - 2 * self.gap
        self.compact_custom = self.w < 675 * self.s or room < 286 * self.s
        self.top = self.y
        self.bottom = self.b

    def text(self, box, label, color=WHITE, size=14, bold=False, left=False):
        x, y, r, b = box
        if r - x < 10 or b - y < 10:
            return
        point = min(round(self.s * size), max(10, int((b - y) * 0.73)))
        while point > 10 and self.p.face(point / self.p.scale, bold).measure(label) > r - x - 7:
            point -= 1
        self.p.txt(
            x + 4 if left else (x + r) / 2,
            (y + b) / 2,
            label,
            color,
            max(10, point) / self.p.scale,
            "w" if left else "center",
            bold,
            r - x - 7,
        )

    def button(self, box, key, label, on=False, color=None, tip="", size=14):
        x, y, r, b = box
        self.p.bevel(x + 1, y + 1, r - 1, b - 1, SELECT if on else KEY, 3)
        if on:
            self.p.box(x + 3, y + 1, r - 3, y + 3, YELLOW)
        self.text(box, label, color or (YELLOW if on else WHITE), size, True)
        self.p.region(key, box, tip or label)

    def control(self, box, target, op, caption=None, *, tip="", on=False, color=None, size=14):
        enabled = target is not None and not self.c.pending
        if enabled:
            key = f"{PREFIX}{op}:{target.key}"
            self.c.controls[key] = box, target, op
        else:
            key = PREFIX + "wait"
        if caption:
            self.button(box, key, caption, on and enabled, color if enabled else DIM, tip, size)
        else:
            self.p.region(key, box, tip)

    def draw(self):
        p, c = self.p, self.c
        if self.w < 10 or self.h < 10:
            return
        p.box(self.x, self.y, self.r, self.b, BLACK)
        if self.w < 292 or self.h < 190:
            self.button((self.x, self.y, self.r, self.b), "screen:done", "Masters · Agrandir ou fermer")
            return
        self.header()
        self.footer()
        if c.review:
            self.confirm()
        elif c.pick is not None:
            self.assignment()
        elif self.custom:
            self.custom_area()
        else:
            self.tabs()
            if c.tab == 0:
                self.main()
            elif c.tab in (1, 2):
                self.bank()
            else:
                self.speed()

    def header(self):
        p, x, y, r = self.p, self.x, self.top, self.r
        end = y + round(1.17 * self.step)
        p.box(x, y, r, end, CAP)
        items = [("screen:done", "×", 42)] if self.transient else []
        items.append((PREFIX + "refresh", "↻", 44))
        if self.w > 395:
            items.append((PREFIX + "mix", "Mix", 63))
        if self.custom:
            items.append((PREFIX + "defaults", "Défaut", 75))
        for key, label, width in items:
            a = r - round(width * self.s)
            p.box(a, y, r - 1, end, CHIP)
            self.text((a, y, r, end), label, WHITE, 19 if len(label) == 1 else 14, True)
            p.region(
                key,
                (a, y, r, end),
                {
                    "↻": "Relire les masters",
                    "×": "Fermer",
                    "Mix": "Priorités et masters",
                    "Défaut": "Rétablir les quatre affectations locales",
                }[label],
            )
            r = a
        p.icon("sliders", x + 18 * self.s, (y + end) / 2, 21 * self.s, BLACK)
        title = "Custom Master Section" if self.custom else "Masters"
        if self.data and not self.small:
            title += f"   ·   S{self.data.sequence}"
            if self.data.active:
                title += f"   Cue {self.data.active}"
        self.text((x + 34 * self.s, y, r, end), title, BLACK, 17, True, True)
        self.top = end + self.gap

    def footer(self):
        c, d, r = self.c, self.data, self.r
        y = self.bottom - self.step
        self.p.box(self.x, y, r, self.bottom, RULER)
        text, ink = c.notice, c.ink
        drag = c.drag
        if drag and drag.moved:
            v = drag.value
            text = f"{name(drag.target.key, self.v.sequence)}   ·   {display(drag.target.key, v)}"
            if drag.target.key != "speed":
                text += f"   ·   {v} / 65535"
            ink = YELLOW
        elif not text:
            if not d:
                text, ink = "En attente du pupitre", SOFT
            elif c.pick is not None:
                text, ink = "Choisir un master · Un doublon échange les commandes", SOFT
            elif self.custom and (not c.area or not self.compact_custom):
                text, ink = "Toucher un titre pour affecter · Glisser pour régler", SOFT
            elif c.tab == 2:
                text, ink = "Une inhibition agit sur tout le groupe", ORANGE
            elif c.tab == 3:
                text, ink = "Vitesse de la lecture sélectionnée · 1 à 400 %", SOFT
            else:
                text, ink = "Glisser puis relâcher dans la piste · Sortir pour annuler", SOFT
        if d:
            status = "Blind · Direct" if d.blind else "Direct"
            a = r - round((113 if d.blind else 73) * self.s)
            self.text((a, y, r, self.bottom), status, ORANGE if d.blind else GREEN, 14, True)
            r = a
        self.text((self.x + 3, y, r, self.bottom), text, ink, 14, True, True)
        self.bottom = y - self.gap

    def tabs(self):
        d, c = self.data, self.c
        items = ("Masters", "Playback", "Groupes", "Speed") if self.w < 690 * self.s else TABS
        levels = [d.master] if d else []
        if d and d.mode != "-":
            levels.append(d.fader)
        counts = [
            levels,
            list(self.mix.groups.values()) if self.mix else [],
            list(self.inspection.groups.values()) if self.inspection else [],
            [self.clock.rate] if self.clock else [],
        ]
        end = self.top + (self.step if self.h < 320 else round(1.25 * self.step))
        w = self.w / 4
        for i, label in enumerate(items):
            a = self.x + i * w
            box = a, self.top, a + w - 1, end
            active = i == c.tab
            self.p.box(*box, SELECT if active else BAR)
            if active:
                self.p.box(a + 1, self.top, a + w - 2, self.top + 3, YELLOW)
            right = a + w - 2
            if counts[i] and w >= 120:
                n = sum(v != (100 if i == 3 else LEVEL) for v in counts[i])
                count = f"{n}/{len(counts[i])}"
                left = right - max(32, self.p.face(11).measure(count) + 8)
                self.text((left, self.top, right, end), count, GREEN, 12, True)
                right = left
            self.text((a, self.top, right, end), label, YELLOW if active else WHITE, 14, True)
            self.p.region(f"{PREFIX}tab{i}", box, TABS[i] + " · hors valeur par défaut / total")
        self.top = end + self.gap

    def band(self, box, title, ink=SOFT, pause=False):
        x, y, r, b = box
        self.p.box(*box, RULER)
        if pause:
            mid = r - min((r - x) * 0.38, 102 * self.s)
            self.pause((mid, y, r, b))
            r = mid
        self.text((x + 3, y, r, b), title, ink, 14, True, True)

    def pause(self, box):
        held = self.clock and self.clock.state == "HELD"
        self.control(
            box,
            self.c.target("hold"),
            "hold",
            "Resume" if held else "Pause",
            on=held,
            color=ORANGE if held else WHITE,
            tip="Pause ou reprise de cette lecture uniquement",
        )

    def selected(self):
        d = self.data
        if not d:
            return "Lecture…"
        parts = [f"S{d.sequence}", "Cue " + str(d.active) if d.active else "Arrêt"]
        if self.clock:
            parts.append("Pause" if self.clock.state == "HELD" else "Live")
        if d.mode != "-":
            parts.extend((d.mode, "P" + str(d.priority)))
        row = self.mix.rows.get(d.sequence) if self.mix else None
        if row:
            if row.group:
                parts.append(f"Playback {row.group}")
            if row.cue and not self.custom and self.w >= 680 * self.s:
                parts.append("Gain avant GM " + display("seq", row.level))
            if row.name and not self.custom:
                parts.append(row.name)
        return "   ·   ".join(parts)

    def fader(self, box, key, *, knob=False, bind=None):
        p, s, c = self.p, self.s, self.c
        x, y, r, b = box
        w, h = r - x, b - y
        if min(w, h) < 43:
            return
        p.box(*box, VALUE)
        target = c.target(key)
        raw = target.raw if target else None
        drag = c.drag if c.drag and c.drag.target.key == key else None
        if drag:
            raw = drag.value
        ink = (
            DIM
            if not target
            else (
                YELLOW
                if drag or key == "grand"
                else (
                    ORANGE
                    if key == "speed"
                    else PURPLE if key.startswith("g") else CYAN if key.startswith("p") else AQUA
                )
            )
        )
        title = name(key, self.v.sequence)
        if w < 115 * s:
            if key.startswith(("p", "g")) and key != "grand":
                title = key.upper()
            elif key == "grand":
                title = "Grand"
        cap = min(self.step, max(19, h * 0.2))
        p.box(x, y, r, y + cap, CHIP if bind is not None else BAR)
        if bind is not None:
            p.region(f"{PREFIX}bind{bind}", (x, y, r, y + cap), f"Affecter la commande {bind+1}")
            title += "  ▾"
        if target and target.raw != (100 if key == "speed" else LEVEL):
            p.box(r - 8, y + 2, r - 3, y + 6, GREEN)
        self.text((x, y, r, y + cap), title, WHITE if target else SOFT, 14, True)
        y += cap
        if h >= 123 * s and b - y >= 80:
            a, middle = b - self.step, (x + r) / 2
            self.control((x, a, middle, b), target, "less", "−", tip="Réduire d’un point", size=17)
            self.control((middle, a, r, b), target, "more", "+", tip="Augmenter d’un point", size=17)
            b = a
        meter = min(41 * s, max(18, (b - y) * 0.25))
        y1 = y + meter
        self.text((x, y, r, y1), display(key, raw), ink, 22, True)
        region = x + 1, y1, r - 1, b - 1
        ratio = fraction(key, raw) if raw is not None else None
        tip = name(key, self.v.sequence)
        if raw is not None and key != "speed":
            tip += f" · {raw} / 65535"
        if key == "grand":
            tip += " · Des appareils exemptés peuvent rester allumés"
        if key.startswith("g") and key != "grand":
            tip += " · Tout le groupe"
        if not target:
            tip += " · Relevé indisponible"
        if knob and b - y1 >= 40:
            self.dial(region, ratio, ink)
            self.control(region, target, "knob", tip=tip + " · Glissement vertical relatif")
        elif b - y1 >= 20:
            self.slider(region, ratio, ink, key == "speed")
            self.control(region, target, "slide", tip=tip + " · Glissement vertical")

    def slider(self, box, ratio, ink, speed):
        p = self.p
        x, y, r, b = box
        cx, s = (r + x) / 2, self.s
        half = min((r - x) * 0.22, 32 * s)
        pad = min(13, (b - y) * 0.1)
        top, end = y + pad, b - pad
        p.box(cx - 6 * s, y + 1, cx + 6 * s, b - 1, BLACK)
        steps = 10 if end - top > 130 else 4
        for i in range(steps + 1):
            pos = end - i * (end - top) / steps
            mark = i in (0, steps // 2, steps)
            reach = min((r - x) * 0.45, half * (1 if mark else 0.7))
            p.line(cx - reach, pos, cx - 7 * s, pos, color=SOFT if mark else LINE)
            p.line(cx + 7 * s, pos, cx + reach, pos, color=SOFT if mark else LINE)
            if mark and r - x > 118 * s and end - top >= 75:
                tick = convert("speed" if speed else "level", i / steps)
                txt = str(tick if speed else round(100 * tick / LEVEL))
                self.text((x, pos - 9, cx - half, pos + 9), txt, DIM, 11)
        if ratio is not None:
            pos = end - (end - top) * ratio
            p.box(cx - 3 * s, pos, cx + 3 * s, end, ink)
            a = min(10 * s, pad, (b - y) / 6)
            p.bevel(cx - half, pos - a, cx + half, pos + a, SELECT, min(3, a / 2), BLACK)
            p.box(cx - half + 2, pos - a + 1, cx + half - 2, pos - a + 2, SOFT)
            p.box(cx - half + 1, pos - 1, cx + half - 1, pos + 1, ink)

    def dial(self, box, ratio, ink):
        p = self.p
        x, y, r, b = box
        radius = min((r - x) * 0.38, (b - y) * 0.4, self.s * 95)
        cx, cy = (x + r) / 2, (y + b) / 2
        thick = max(2, round(radius * 0.11))
        p.arc(cx, cy, radius, 225, -270, LINE, thick)
        if ratio:
            p.arc(cx, cy, radius, 225, -270 * ratio, ink, thick)
        for i in range(11):
            a = radians(225 - 27 * i)
            p.circle(
                cx + 1.2 * radius * cos(a), cy - 1.2 * radius * sin(a), 1, SOFT if i % 5 == 0 else LINE, ""
            )
        p.circle(cx, cy, radius * 0.79, DARK, BLACK)
        p.circle(cx, cy, radius * 0.71, KEY, LINE)
        if ratio is not None:
            angle = radians(225 - 270 * ratio)
            dx, dy = radius * cos(angle), -radius * sin(angle)
            p.line(
                cx + dx * 0.37,
                cy + dy * 0.37,
                cx + dx * 0.72,
                cy + dy * 0.72,
                color=ink,
                w=max(2, thick * 0.65),
            )

    def faders(self, box, keys):
        x, y, r, b = box
        for i, key in enumerate(keys):
            a = x + (r - x) * i / len(keys)
            end = x + (r - x) * (i + 1) / len(keys)
            self.fader((a + self.gap / 2, y, end - self.gap / 2, b), key)

    def main(self):
        x, y, r, b, g = self.x, self.top, self.r, self.bottom, self.gap
        self.band((x, y, r, y + self.step), self.selected(), pause=True)
        y += self.step + g
        row = self.mix.rows.get(self.v.sequence) if self.mix else None
        chosen = f"p{row.group}" if row and row.group else None
        selected = ["seq", "speed"] + ([chosen] if chosen else [])
        if b - y < 295 * self.s or self.small:
            self.faders((x, y, r, b), [*selected, "grand"])
            return
        center = (y + b - self.step) / 2
        self.faders((x, y, r, center - g), selected)
        self.band((x, center, r, center + self.step), "Global   ·   Grand Master et masters de lecture")
        cols = max(3, min(7, int(self.w / (102 * self.s))))
        keys = ["grand"] + [f"p{i}" for i in range(1, 9) if f"p{i}" != chosen]
        self.faders((x, center + self.step + g, r, b), keys[:cols])

    def pager(self, title, total, capacity, assignment=False):
        c, y = self.c, self.top
        page = min(c.pick_page if assignment else c.page, max(0, (total - 1) // capacity))
        if assignment:
            c.pick_page, c.pick_size = page, capacity
        else:
            c.page, c.page_size = page, capacity
        x, r, z = self.x, self.r, y + self.step
        self.p.box(x, y, r, z, RULER)
        if total > capacity:
            extent = round(45 * self.s)
            self.button((r - extent, y, r, z), PREFIX + "next", "▶")
            self.button((r - 2 * extent, y, r - extent, z), PREFIX + "prev", "◀")
            r -= 2 * extent
            self.text((r - 63, y, r, z), f"{page+1}/{ceil(total/capacity)}", WHITE, 13)
            r -= 63
        if assignment:
            self.button((r - 67, y, r, z), PREFIX + "cancel", "Retour")
            r -= 67
        elif c.tab == 2 and self.ready and len(probe(self.data, c.pinned)[1]) > 1:
            for key, label in (("probe-", "‹"), ("probe+", "›")):
                width = min(46 * self.s, self.w * 0.105)
                self.button((x, y, x + width, z), PREFIX + key, label, size=20, tip="Changer de FID sonde")
                x += width
        self.text((x + 3, y, r, z), title, SOFT, 14, True, True)
        self.top = z + self.gap
        return page * capacity

    def bank(self):
        c = self.c
        if c.tab == 1:
            title = "Playback · Masters de lecture"
            keys = [f"p{i}" for i in range(1, 17)]
        else:
            pair = c.base[-1] if self.ready else None
            title = f"FID {pair[0]}" if pair else "Aucun FID visible"
            if self.inspection and not self.small:
                title += f"   ·   {len(self.groups)} groupes"
                if self.groups and self.w > 680 * self.s:
                    title += "   ·   Minimum " + display("g", min(self.inspection.groups.values()))
                if self.inspection.exempt:
                    title += "   ·   Exempté du grand master"
            keys = self.groups
        nx = max(2, min(8, int(self.w / (99 * self.s))))
        ny = 2 if self.bottom - self.top > 335 * self.s and len(keys) > nx else 1
        start = self.pager(title, len(keys), nx * ny)
        if not keys:
            label = "Aucun groupe pour ce FID" if self.inspection else "Aucun groupe confirmé"
            self.text((self.x, self.top, self.r, self.bottom), label, SOFT, 16)
            return
        height = (self.bottom - self.top) / ny
        for i in range(ny):
            a = start + i * nx
            box = self.x, self.top + i * height, self.r, self.top + (i + 1) * height - self.gap
            self.faders(box, keys[a : a + nx])

    def speed(self):
        x, y, r, b, s = self.x, self.top, self.r, self.bottom, self.s
        fader = min(200 * s, self.w * 0.27)
        self.fader((x, y, x + fader, b), "speed")
        x += fader + self.gap
        self.band((x, y, r, y + self.step), self.selected(), pause=True)
        y += self.step + self.gap
        target = self.c.target("speed")
        if b - y > 160 * s:
            row = min((b - y) * 0.30, 86 * s)
            self.p.box(x, y, r, y + row, RULER)
            clock = self.clock
            if clock:
                items = [
                    ("Écoulé", clock.elapsed),
                    ("Fin transition", clock.transition),
                    ("Avant Follow", clock.follow),
                ]
                w = (r - x) / len(items)
                for i, (title, ms) in enumerate(items):
                    start = x + i * w
                    self.text((start, y, start + w, y + row * 0.46), title, SOFT, 13)
                    self.text(
                        (start, y + row * 0.46, start + w, y + row),
                        sequence_rate.duration(ms),
                        CYAN,
                        16,
                        True,
                    )
            else:
                self.text((x, y, r, y + row), "Horloge de séquence indisponible", SOFT)
            y += row + self.gap
        step = (b - y) / 3
        for i, rate in enumerate(RATES):
            a, t = i % 3, i // 3
            w = (r - x) / 3
            box = x + a * w, y + t * step, x + (a + 1) * w, y + (t + 1) * step
            self.control(
                box, target, f"rate{rate}", f"{rate}%", on=bool(target and target.raw == rate), size=17
            )
        mid = (x + r) / 2
        self.control((x, y + step * 2, mid, b), target, "half", "÷ 2", size=18)
        self.control((mid, y + step * 2, r, b), target, "twice", "× 2", size=18)

    def custom_fid(self, x, y, r):
        """A local inspection target. Never dispatch a programmer selection."""
        if not self.ready:
            return r
        pair, choices = probe(self.data, self.c.pinned)
        if not pair:
            return r
        w = min(44 * self.s, (r - x) * 0.145) if len(choices) > 1 else 0
        a = r - min(96 * self.s, (r - x) * 0.29) - w * 2
        b = y + self.step
        self.p.box(a, y, r, b, RULER)
        if w:
            self.button((a, y, a + w, b), PREFIX + "probe-", "‹", tip="FID précédent", size=20)
            self.button((r - w, y, r, b), PREFIX + "probe+", "›", tip="FID suivant", size=20)
        self.text((a + w, y, r - w, b), f"FID {pair[0]}", SOFT, 14, True)
        return a

    def custom_area(self):
        c, g = self.c, self.gap
        x, y, r, b = self.x, self.top, self.r, self.bottom
        if self.compact_custom:
            stop = self.custom_fid(x, y, r)
            mid = (x + stop) / 2
            self.button((x, y, mid, y + self.step), PREFIX + "area0", "Custom", not c.area)
            self.button((mid, y, stop, y + self.step), PREFIX + "area1", "Masters", c.area == 1)
            y += self.step + g
            if c.area:
                self.band((x, y, r, y + self.step), self.selected(), pause=True)
                self.faders((x, y + self.step + g, r, b), ("seq", "speed", "grand"))
                return
            end = r
        else:
            end = x + self.w * 0.405
            side = x + self.w * 0.786
            stop = self.custom_fid(x, y, end - g)
            self.band(
                (x, y, stop, y + self.step),
                "Custom   ·   Affectation locale" if stop - x > 185 * self.s else "Custom",
            )
            self.band((end, y, side - g, y + self.step), self.selected(), pause=True)
            self.band((side, y, r, y + self.step), "Global")
            y += self.step + g
            self.faders((end - g / 2, y, side - g / 2, b), ("seq", "speed"))
            self.fader((side, y, r, b), "grand", knob=True)
        nx = 2 if b - y > 213 * self.s else 4
        dx, dy = (end - x) / nx, (b - y) / (4 // nx)
        for i, key in enumerate(c.slots):
            a, t = x + (i % nx) * dx, y + (i // nx) * dy
            self.fader((a, t, a + dx - g, t + dy - g), key, knob=True, bind=i)

    def assignment(self):
        c, x, y, r, b = self.c, self.x, self.top, self.r, self.bottom
        playbacks = [f"p{i}" for i in range(1, 17)]
        keys = playbacks + self.groups
        cols = max(2, min(6, int(self.w / (138 * self.s))))
        rows = max(1, min(5, int((b - y - self.step - self.gap) / (49 * self.s))))
        title = f"Commande {c.pick+1}"
        if self.inspection and not self.small:
            title += f"   ·   Playbacks et groupes du FID {self.inspection.fixture}"
        first = self.pager(title, len(keys), cols * rows, True)
        w, h = (r - x) / cols, (b - self.top) / rows
        for i, key in enumerate(keys[first : first + cols * rows]):
            a, t = x + i % cols * w, self.top + (i // cols) * h
            target = c.target(key)
            label = name(key, self.v.sequence)
            if key in c.slots:
                label += f"  ·  {c.slots.index(key)+1}"
            self.button(
                (a, t, a + w, t + h),
                PREFIX + "assign:" + key if target else PREFIX + "wait",
                label,
                key == c.slots[c.pick],
                None if target else DIM,
            )

    def confirm(self):
        c, proposal = self.c, self.c.review
        x, y, r, b = self.x, self.top, self.r, self.bottom
        target = proposal.target
        valid = target == c.target(target.key)
        self.p.box(x, y, r, b, RULER)
        mid = (x + r) / 2
        h = min(self.step * 1.6, (b - y) * 0.31)
        box = (b - y - h) / 3
        title = name(target.key, self.v.sequence)
        self.text((x, y, r, y + box), title, WHITE, 21, True)
        change = display(target.key, target.raw) + "  →  " + display(target.key, proposal.value)
        self.text((x, y + box, r, y + box * 2), change, YELLOW, 24, True)
        note = "Effet immédiat sur la sortie" if valid else "Cible modifiée · Annuler"
        if valid and target.key == "grand":
            note = "Les appareils exemptés ignorent le grand master"
        elif valid and target.key.startswith("g"):
            note = "Effet immédiat sur tout le groupe"
        self.text((x, y + box * 2, r, b - h), note, ORANGE, 15)
        self.button((x, b - h, mid, b), PREFIX + "cancel", "Annuler")
        self.control(
            (mid, b - h, r, b), target if valid else None, f"confirm{proposal.serial}", "Appliquer", on=True
        )
