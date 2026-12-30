"""Touch keyboard for the live command line. Only Please submits a line."""

from __future__ import annotations

from bisect import bisect_left, bisect_right

if __package__:
    from .surface_paint import BAR, BLACK, DARK, KEY, LINE, RED, SELECT, SOFT, WHITE, YELLOW
else:
    from surface_paint import BAR, BLACK, DARK, KEY, LINE, RED, SELECT, SOFT, WHITE, YELLOW


LAYOUTS = {
    "Français": ("azertyuiop", "qsdfghjklm", "wxcvbn,.-_"),
    "English": ("qwertyuiop", "asdfghjkl;", "zxcvbnm,.-"),
}
SYMBOLS = ("@#%&*()[]=", "+-./:;,!?'", '"<>_{}|$^~')
LETTERS = ("éèêëàâäùûü", "îïôöçœæñßÿ", "áíóúàòè+-/")
PREFIX = "type:"


def boundaries(entry):
    """Map Python code points to Entry indices on both Tcl 8 and 9."""
    text = entry.get()
    length = entry.index("end")
    if length == len(text):
        return range(length + 1)
    result = [0]
    for char in text:
        result.append(result[-1] + (2 if ord(char) > 65535 else 1))
    return result


def selection(entry):
    if entry.selection_present():
        positions = boundaries(entry)
        a = positions[max(0, bisect_right(positions, entry.index("sel.first")) - 1)]
        b = positions[bisect_left(positions, entry.index("sel.last"))]
        return a, b
    return None


def identity(entry):
    return entry.get(), entry.index("insert"), selection(entry)


def show_insert(entry):
    """Keep the insertion point in view after on-screen edits."""
    i = entry.index("insert")
    if i <= entry.index("@0"):
        entry.xview(i)
        return
    width = entry.winfo_width()
    if width > 2:
        last = entry.index("@" + str(width - 2))
        if last <= i:
            distance = i - last + 1
            first = entry.index("@0") + distance
            points = boundaries(entry)
            first = points[bisect_left(points, min(points[-1], first))]
            entry.xview(first)


def replace_selection(entry, text):
    span = selection(entry)
    if span:
        start, end = span
        entry.delete(start, end)
    else:
        points = boundaries(entry)
        start = points[bisect_left(points, entry.index("insert"))]
    entry.selection_clear()
    before = entry.index("end")
    entry.insert(start, text)
    entry.icursor(start + entry.index("end") - before)
    show_insert(entry)


def edit(entry, key):
    points = boundaries(entry)
    i, n = entry.index("insert"), points[-1]
    span = selection(entry)
    prev = points[max(0, bisect_left(points, i) - 1)]
    following = points[min(len(points) - 1, bisect_right(points, i))]
    if key in ("left", "right", "home", "end"):
        entry.selection_clear()
        if key in ("home", "end"):
            target = 0 if key == "home" else n
        elif span:
            target = span[0 if key == "left" else 1]
        else:
            target = prev if key == "left" else following
        entry.icursor(target)
    elif key in ("del", "back"):
        if span:
            replace_selection(entry, "")
        elif key == "del" and i < n:
            entry.delete(points[bisect_right(points, i) - 1], following)
        elif key == "back" and i:
            entry.delete(prev, points[bisect_left(points, i)])
    elif key == "clear":
        entry.delete(0, "end")
    elif key == "all":
        entry.selection_range(0, "end")
        entry.icursor("end")
    elif key == "space":
        replace_selection(entry, " ")
    show_insert(entry)


class CommandKeyboard:
    def __init__(self, v):
        self.v = v
        self.language = next(iter(LAYOUTS))
        self.page = "abc"
        self.shift = False

    def intent(self):
        return self.language, self.page, self.shift, self.v.displays.line_revision, identity(self.v.entry)

    def open(self):
        v = self.v
        if v.modal or v.guard.active or not v.active:
            return
        v.blur()
        v.section.cancel(True)
        self.page = "abc"
        self.shift = False
        v.modal = "typing"
        v.focused = None
        v.entry.focus_set()
        v.request()

    def close(self):
        if self.v.modal == "typing":
            self.v.modal = None
            self.v.focused = None
            self.v.focus_line()
            self.v.request()

    def submit(self):
        v = self.v
        if v.modal != "typing" or not v.entry.get().strip():
            return
        if not v.live:
            v.reject("Attendre la lecture actuelle avant de valider.")
            return
        self.close()
        v.execute()

    @property
    def rows(self):
        base = {"abc": LAYOUTS[self.language], "sym": SYMBOLS, "accents": LETTERS}[self.page]
        return ("1234567890", *base)

    def action(self, key):
        v = self.v
        if v.modal != "typing" or v.guard.active:
            return
        if key in ("cmd:keyboard", PREFIX + "close"):
            self.close()
            return
        if key in ("cmd:enter", PREFIX + "please"):
            self.submit()
            return
        if not key.startswith(PREFIX):
            return
        token = key[len(PREFIX) :]
        if token == "language":
            self.language = next(x for x in LAYOUTS if x != self.language)
            self.page = "abc"
            self.shift = False
        elif token in ("sym", "accents"):
            self.page = token if self.page != token else "abc"
            self.shift = False
        elif token == "shift":
            self.shift = not self.shift
        elif token in ("prev", "next"):
            v.recall(-1 if token == "prev" else 1)
        elif token.startswith("ch:"):
            ch = token[3:]
            if len(ch) != 1 or ch not in "".join(self.rows):
                return
            replace_selection(v.entry, ch.upper() if self.shift else ch)
            self.shift = False
        else:
            edit(v.entry, token)
        v.entry.focus_set()
        v.request()

    def down(self, event):
        v = self.v
        code = event.keysym.lower()
        if code in ("return", "kp_enter", "escape", "f3", "f12", "up", "down"):
            v.section.held[code] = "typing"
            if v.focused:
                if code == "escape":
                    self.close()
                return "break"
            if code in ("return", "kp_enter"):
                self.submit()
            elif code in ("up", "down"):
                self.action(PREFIX + ("prev" if code == "up" else "next"))
            else:
                self.close()
                if code == "f3":
                    v.keyboard()
                elif code == "f12":
                    v.section.framework(code, code)
            return "break"
        if event.widget is v.entry:
            # Native Entry bindings handle keyboard layouts, selections and IMEs.
            v.request()
            return None
        return "break"

    def draw(self, p, box):
        v = self.v
        left, top, right, bottom = box
        s = p.scale
        w = min(right - left - 10 * s, 1060 * s)
        h = min(bottom - top - 12 * s, 416 * s)
        if w <= 0 or h <= 0:
            return
        x = (right + left - w) / 2
        y = bottom - h - 6 * s
        r = x + w
        p.region(PREFIX + "close", box, "Réduire le clavier")
        p.box(x - 4, y - 4, r + 4, y + h + 4, BLACK)
        p.box(x, y, r, y + h, DARK, LINE)
        p.region("blank", (x, y, r, y + h))
        head = 0.105 * h
        p.box(x + 1, y + 1, r - 1, y + head, BAR)
        p.icon("kbd", x + head * 0.5, y + head * 0.5, head * 0.58, YELLOW)
        p.txt(x + head, y + head * 0.5, "Command Line", WHITE, 16, "w", True, w * 0.38)
        blind = v.data and (v.data.blind or getattr(v.data, "muted", False))
        label = ("Preview" if v.data and v.data.blind else "Blind" if blind else "Live") + f"   ·   Sequence {v.sequence}"
        p.txt(r - head * 1.35, y + head * 0.5, label, RED if blind else SOFT, 13, "e", width=w * 0.43)
        p.button(
            (r - head, y, r, y + head), PREFIX + "close", "×", size=19, tip="Réduire et conserver la saisie"
        )
        self.preview(p, (x + 5 * s, y + head + 3 * s, r - 5 * s, y + 0.238 * h - 3 * s))
        step = 0.75 * h / 5
        x += 4 * s
        r -= 4 * s
        y += 0.240 * h
        shifted = self.shift

        def key(token, label="", weight=1, active=False, color=None, hint=""):
            return (token, label or token, weight, active, color, hint)

        controls = (
            (key("back", "Back", 1.48), key("del", "Del", 1.02)),
            (
                key("prev", "▲", 1.25, hint="Saisie précédente"),
                key("next", "▼", 1.25, hint="Saisie suivante"),
            ),
            (
                key("all", "All", 1.25, hint="Tout sélectionner"),
                key("clear", "Clear", 1.25, color="#663336", hint="Effacer la saisie"),
            ),
            (
                key("shift", "Shift", 1.25, shifted),
                key("sym", "ABC" if self.page == "sym" else "#+=", 1.25, self.page == "sym"),
            ),
        )
        rows = []
        for i, chars in enumerate(self.rows):
            letters = [
                key("ch:" + c, c.upper() if shifted else c, color="#35353d" if i else KEY) for c in chars
            ]
            rows.append([*letters, *controls[i]])
        rows.append(
            [
                key("language", self.language, 1.7, hint="Changer de disposition"),
                key("accents", "ABC" if self.page == "accents" else "é ç", 1.1, self.page == "accents"),
                key("home", "Home", 1.1),
                key("left", "◀", 1),
                key("space", "Espace" if self.language == "Français" else "Space", 3),
                key("right", "▶", 1),
                key("end", "End", 1),
                key("please", "Please", 2.6, color="#2e5937", hint="Valider la ligne de commande"),
            ]
        )
        for i, row in enumerate(rows):
            a = x
            unit = (r - x) / sum(k[2] for k in row)
            for token, label, weight, active, fill, hint in row:
                b = a + weight * unit
                target = PREFIX + token
                if v.focused and v.focused[0] == target:
                    fill = SELECT
                size = min(18 if len(label) == 1 else 15, max(10, int(step * 0.49 / s)))
                while size > 10 and p.face(size).measure(label) > b - a - 9:
                    size -= 1
                p.button(
                    (a, y, b, y + step),
                    target,
                    label,
                    active,
                    tip=hint,
                    size=size,
                    bg=fill,
                    bold=token == "please",
                )
                a = b
            y += step

    def preview(self, p, box):
        x, y, r, b = box
        p.box(*box, BLACK, WHITE)
        s = p.scale
        mid = (y + b) * 0.5
        entry = self.v.entry
        text = entry.get()
        n = entry.index("insert")
        points = boundaries(entry)

        def to_chars(i):
            return bisect_left(points, i)

        idx = to_chars(n) if n else 0
        size = min(17, max(10, round((b - y) * 0.55 / s)))
        char = max(1, p.face(size, mono=True).measure("0"))
        data = self.v.data
        prompt = ("Preview" if data and data.blind else "Blind" if getattr(data, "muted", False) else "Local") + "[Fixture]> "
        start = x + 9 * s
        p.txt(start, mid, prompt, SOFT, size, "w", width=r - x - 20 * s, mono=True)
        start += p.face(size, mono=True).measure(prompt)
        count = max(1, int((r - start - 16 * s) / char))
        begin = max(0, idx - count + 1)
        if begin:
            p.txt(start, mid, "…", YELLOW, size, "w")
            start += char
        span = selection(entry)
        if span:
            lo, hi = [max(0, min(count, to_chars(i) - begin)) for i in span]
            if lo < hi:
                p.box(start + lo * char, y + 3, start + hi * char, b - 3, "#415571")
        p.txt(
            start,
            mid,
            text[begin : begin + count].replace("\n", " ").replace("\r", " "),
            WHITE,
            size,
            "w",
            width=r - start - 5 * s,
            mono=True,
        )
        caret = min(r - 3, start + (idx - begin) * char)
        p.line(caret, y + 6 * s, caret, b - 6 * s, color=YELLOW, w=2)
