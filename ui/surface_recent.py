"""An operator action can be recalled. Engine diagnostics remain inert text."""

from itertools import count

if __package__:
    from .surface_paint import BAR, BLACK, DARK, KEY, WHITE, YELLOW, SOFT, RED
else:
    from surface_paint import BAR, BLACK, DARK, KEY, WHITE, YELLOW, SOFT, RED


class InputLine(str):
    ids = count(1)

    def __new__(cls, source):
        obj = super().__new__(cls, "> " + source)
        obj.tag = f"history:pick:{next(cls.ids)}"
        return obj

    @property
    def source(self):
        return self[2:]


class Recent:
    def __init__(self, v):
        self.v = v
        self.line = None
        self.origin = None
        self.complete = False

    def show(self, key):
        v = self.v
        if v.modal or v.guard.active or not v.active:
            return
        line = next((item for item in v.lines if isinstance(item, InputLine) and item.tag == key), None)
        if line is None:
            return
        v.blur()
        v.section.cancel(True)
        self.line = line
        self.origin = self.context()
        self.complete = False
        v.modal = "recent"
        v.canvas.focus_set()
        v.request()

    def context(self):
        v = self.v
        return (v.process, v.data.revision if v.live else None, v.sequence, bool(v.data and v.data.blind))

    def intent(self):
        return self.line.tag if self.line else None, self.origin, self.complete, self.v.displays.line_revision

    def available(self):
        return self.line is not None and any(line is self.line for line in self.v.lines)

    def allowed(self):
        return self.complete and self.v.live and self.origin == self.context() and self.available()

    def close(self):
        v = self.v
        self.line = self.origin = None
        self.complete = False
        if v.modal == "recent":
            v.modal = None
            v.focused = None
            v.focus_line()
            v.request()

    def action(self, key):
        v = self.v
        if v.modal != "recent" or not v.active or v.guard.active:
            return
        if key in ("recent:close", "cmd:history"):
            self.close()
            return
        if key not in ("recent:copy", "recent:run", "recent:use", "recent:append"):
            return
        if not self.available():
            self.close()
            v.reject("La commande a quitté l’historique.")
            return
        text = self.line.source
        if key == "recent:run" and not self.allowed():
            v.reject("Relire la commande et la cible avant de recommencer.")
            return
        self.close()
        if key == "recent:copy":
            v.root.clipboard_clear()
            v.root.clipboard_append(text)
        elif key == "recent:run":
            v.execute(repeat=text)
        else:
            entry = v.entry
            if key == "recent:use":
                entry.delete(0, "end")
            elif entry.get() and not entry.get()[-1].isspace() and not text[0].isspace():
                entry.insert("end", " ")
            entry.selection_clear()
            entry.insert("end", text)
            entry.icursor("end")
            entry.xview_moveto(1.0)
            v.pos = len(v.history)
            v.focus_line()
            v.request()

    def draw(self, p, box):
        if self.line is None:
            return
        v = self.v
        left, top, right, bottom = box
        s = p.scale
        w = min(640 * s, right - left - 12 * s)
        h = min(320 * s, bottom - top - 10 * s)
        if w < 1 or h < 1:
            self.complete = False
            return
        x = (right + left - w) / 2
        y = (bottom + top - h) / 2
        r, b = x + w, y + h
        p.region("recent:close", box, "Retour à l’historique")
        p.box(x - 4, y - 4, r + 4, b + 4, BLACK)
        p.box(x, y, r, b, DARK, BAR)
        p.region("blank", (x, y, r, b))
        head = h * 0.148
        p.box(x + 1, y + 1, r - 1, y + head, BAR)
        p.icon("kbd", x + head * 0.6, y + head / 2, head * 0.54, YELLOW)
        p.txt(x + head * 1.15, y + head / 2, "Command Line History", WHITE, 16, "w", True, w * 0.55)
        live = "Preview" if v.data and v.data.blind else "Blind" if getattr(v.data, "muted", False) else "Live"
        p.txt(
            r - head * 1.3, y + head / 2, f"{live}  ·  Sequence {v.sequence}", SOFT, 13, "e", width=w * 0.34
        )
        p.button((r - head, y, r, y + head), "recent:close", "×", size=18)
        x += 5 * s
        r -= 5 * s
        y += head + 3 * s
        band = h * 0.164
        p.box(x, y, r, y + band, BLACK)
        text = self.line.source
        size = 15
        self.complete = p.face(size, mono=True).measure(text) <= r - x - 28 * s
        p.txt(x + 10 * s, y + band / 2, text, YELLOW, size, "w", width=r - x - 22 * s, mono=True)
        y += band + 4 * s
        step = (b - y - 4 * s) / 4
        ready = self.allowed()
        for action, title in (
            ("copy", "Copy"),
            ("run", "Execute Again"),
            ("use", "Copy and Overwrite to Command Line"),
            ("append", "Add to Command Line"),
        ):
            enabled = self.available() and (action != "run" or ready)
            note = ""
            if not enabled:
                note = "  ·  " + ("Check Command Line" if not self.complete else "Check selection")
            key = "recent:" + action if enabled else "blank"
            pressed = v.focused and v.focused[0] == key and enabled
            bg = ("#704040" if action == "run" else KEY) if enabled else DARK
            p.button(
                (x, y, r, y + step), key, title + note, pressed, fg=WHITE if enabled else SOFT, bg=bg, size=15
            )
            y += step
