"""Prepare a cut on one executor without trusting the current or displayed wing."""

from dataclasses import dataclass
import re
import time

if __package__:
    from .surface_commands import _FAST
    from .surface_cue_number import parse_address, parse_wire, ordinal
    from .surface_paint import BAR, BLACK, DARK, KEY, WHITE, YELLOW, SOFT
    from .surface_recent import InputLine
else:
    from surface_commands import _FAST
    from surface_cue_number import parse_address, parse_wire, ordinal
    from surface_paint import BAR, BLACK, DARK, KEY, WHITE, YELLOW, SOFT
    from surface_recent import InputLine

LIMIT = (1 << 64) - 1
EXPIRES = 2.85


def check(ok):
    if not ok:
        raise ValueError("Cible de saut rapide incohérente.")


def number(word, maximum=65535, minimum=1):
    check(type(word) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}", word))
    result = int(word)
    check(minimum <= result <= maximum)
    return result


@dataclass(frozen=True)
class Request:
    op: str
    page: int | None
    slot: int

    def query(self, tag):
        number(str(tag), LIMIT)
        pos = str(self.slot) if self.page is None else f"{self.page}:{self.slot}"
        return f"FASTVIEW {tag} {self.op} {pos}"


def executor(text):
    """Display row numbers are a UI convention only. A colon uses absolute slot addressing."""
    fields = text.upper().split()
    if not fields or fields[0] not in _FAST or fields[1:2] != ["EXECUTOR"]:
        return None
    if (
        not text.isascii()
        or len(text) > 4096
        or len(fields) != 3
        or not re.fullmatch(r"[a-zA-Z0-9<>:. \t]+", text)
    ):
        raise ValueError("Saisir par exemple >>> Executor 103 ou <<< Executor 1:3.")
    raw = fields[2]
    if ":" in raw:
        page, _, slot = raw.partition(":")
        return Request(_FAST[fields[0]], number(page), number(slot))
    before, sep, after = raw.partition(".")
    page = number(before) if sep else None
    row = number(after if sep else before)
    # Each strip has four labelled rows for the same sequence. Require
    # the explicit page:slot spelling when a strip number can be ambiguous.
    if row >= 500 or row % 100 == 0:
        raise ValueError("Indiquer la page et la case absolue, par exemple Executor 1:103.")
    return Request(_FAST[fields[0]], page, row % 100)


@dataclass(frozen=True)
class Target:
    tag: int
    op: str
    page: int
    slot: int
    sid: int
    assigned: object
    current: object
    destination: object
    stamp: int
    revision: int
    ticket: int

    def order(self):
        return (
            f"FASTEXEC {self.tag} {self.op} {self.page}:{self.slot} {self.sid}:{self.assigned} "
            f"{self.current}:{self.destination} {self.stamp} {self.revision} {self.ticket}"
        )


def parse(line, tag, request, revision):
    check(type(line) is str and line.isascii() and len(line) <= 168)
    p = line.split(" ")
    check(len(p) == 10 and p[:4] == ["OK", "FASTVIEW", f"#{tag}", request.op])
    number(str(tag), LIMIT)
    page, sep, slot = p[4].partition(":")
    check(sep)
    page, slot = number(page), number(slot)
    check(request.page in (None, page) and request.slot == slot)
    sid, assigned = parse_address(p[5])
    current, sep, dest = p[6].partition(":")
    check(sep)
    current = parse_wire(current, allow_zero=True)
    dest = parse_wire(dest)
    if request.op == "BACK":
        check(current and ordinal(dest) < ordinal(current))
    elif request.op == "NEXT":
        check(ordinal(dest) > ordinal(current) if current else assigned == dest)
    elif request.op == "GO":
        check(dest == assigned)
    else:
        raise ValueError("Opération de saut inconnue.")
    values = []
    for left, word in zip(("stamp=", "revision=", "ticket="), p[7:]):
        check(word.startswith(left))
        values.append(number(word[len(left) :], LIMIT, int(left == "ticket=")))
    check(values[1] == revision)
    return Target(tag, request.op, page, slot, sid, assigned, current, dest, *values)


class Prompt:
    def __init__(self, v):
        self.v = v
        self.clear()

    def clear(self):
        self.read = None
        self.tag = None
        self.target = None
        self.text = ""
        self.repeat = False
        self.scope = None
        self.sent = 0.0

    def context(self):
        v = self.v
        return (
            v.process,
            v.displays.line_revision,
            v.context(),
            v.data.revision if v.data else None,
            bool(v.data and v.data.blind),
            v.keys,
        )

    def intent(self):
        return (self.tag, self.target, self.context())

    def begin(self, read, text, repeat, tag):
        v = self.v
        if v.modal or v.guard.active or not v.live:
            v.reject("Relire le pupitre avant de préparer un saut.")
            return
        v.blur()
        v.section.latched = False
        self.scope = self.context()
        self.read = read
        self.text = text
        self.repeat = repeat
        self.sent = time.monotonic()
        self.tag = tag
        self.target = None
        v.modal = "fast"
        v.canvas.focus_set()
        v.request()
        v.desk.dispatch(read.query(tag))

    def close(self):
        self.clear()
        v = self.v
        if v.modal == "fast":
            v.modal = None
            v.focused = None
            v.focus_line()
            v.request()

    def valid(self, now):
        v = self.v
        return (
            v.modal == "fast"
            and self.read is not None
            and v.active
            and not v.guard.active
            and v.process is v.desk.proc
            and not v.desk.closing
            and not v.desk.lost
            and self.context() == self.scope
            and 0 <= now - self.sent < EXPIRES
        )

    def tick(self, now):
        if self.v.modal == "fast" and not self.valid(now):
            self.close()
            self.v.reject("Confirmation de saut expirée ou cible modifiée.")

    def receive(self, line):
        if not line.startswith(("OK FASTVIEW ", "ERR FASTVIEW ")):
            return False
        v = self.v
        if self.tag is None or line.split(" ", 3)[2:3] != [f"#{self.tag}"]:
            return True
        if self.target is not None or not self.valid(time.monotonic()):
            self.close()
            v.reject("Confirmation de saut périmée ou réponse répétée.")
            return True
        if line.startswith("ERR "):
            self.close()
            v.reject("Executor · " + line.split(" ", 3)[-1][:150])
            return True
        try:
            self.target = parse(line, self.tag, self.read, v.data.revision)
        except ValueError:
            self.close()
            v.reject("Relire la destination du saut. Réponse incohérente.")
            return True
        v.focused = None
        v.request()
        return True

    def confirm(self):
        v = self.v
        if v.modal != "fast" or not self.target or v.focused:
            return
        if not self.valid(time.monotonic()) or not v.live:
            self.close()
            v.reject("Saut annulé. Relire la page et la cible.")
            return
        order = self.target.order()
        text, repeat = self.text, self.repeat
        self.close()
        if not repeat:
            v.entry.delete(0, "end")
        v.history.append(text)
        v.pos = len(v.history)
        v.displays.main.log(InputLine(text))
        v.send(order)

    def action(self, key):
        if key == "fast:close":
            self.close()
        elif key == "fast:confirm":
            self.confirm()

    def down(self, event):
        v = self.v
        name = event.keysym.lower()
        v.section.held[name] = "fast"
        if name == "escape":
            self.close()
        elif name in ("f12", *v.guard.KEYS):
            self.close()
            v.section.framework(name, name)
        elif name in ("return", "kp_enter"):
            self.confirm()
        return "break"

    def draw(self, p, area):
        l, t, r, b = area
        s = p.scale
        w = min(r - l - 12 * s, 678 * s)
        h = min(b - t - 12 * s, 245 * s)
        if w <= 0 or h <= 0:
            return
        x = (l + r - w) / 2
        y = (t + b - h) / 2
        right = x + w
        bottom = y + h
        head = h * 0.2
        p.region("fast:close", area, "Quitter sans saut")
        p.box(x - 4, y - 4, right + 4, bottom + 4, BLACK)
        p.box(x, y, right, bottom, DARK, BAR)
        p.region("blank", (x, y, right, bottom))
        p.box(x + 1, y + 1, right - 1, y + head, BAR)
        name = "GoFastForward" if self.read.op == "NEXT" else "GoFastBackward"
        p.txt(x + 14 * s, y + head * 0.5, name + "   ·   Executor", WHITE, 17, "w", True, w - head - 25 * s)
        p.button((right - head, y, right, y + head), "fast:close", "×", size=20)
        target = self.target
        if target:
            caption = f"Page {target.page}    ·    Case {target.slot}    ·    Sequence {target.sid}"
            route = f"Cue {target.current or 'Off'}   →   {target.destination}"
        else:
            caption = "Lecture de l’affectation…"
            route = "—"
        p.txt(x + w / 2, y + h * 0.31, caption, SOFT, 15, width=w - 16 * s)
        p.txt(x + w / 2, y + h * 0.50, route, YELLOW, 23, bold=True, width=w - 18 * s)
        p.txt(x + w / 2, y + h * 0.66, "Saut immédiat sans fondu ni délai", WHITE, 14, width=w - 18 * s)
        key = "fast:confirm" if target else "blank"
        focused = self.v.focused
        p.button((x + 4 * s, y + h * 0.765, x + w / 2, bottom - 4 * s), "fast:close", "Cancel", bg=KEY)
        p.button(
            (x + w / 2, y + h * 0.765, right - 4 * s, bottom - 4 * s),
            key,
            "Please" if target else "…",
            bool(focused and focused[0] == key),
            fg=WHITE,
            bg="#754237" if target else DARK,
            bold=True,
        )
