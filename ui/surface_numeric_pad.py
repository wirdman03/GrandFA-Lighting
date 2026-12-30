"""Small local keypad primitives shared by cue numbers and time fields."""

if __package__:
    from .surface_paint import BLACK, WHITE, SOFT, YELLOW, SELECT
else:
    from surface_paint import BLACK, WHITE, SOFT, YELLOW, SELECT

TITLE, HIGHLIGHT, DARK_KEY = "#9999ad", "#244f9c", "#27262c"
ACCEPT, ERASE = "#2c552d", "#602221"
PRESSED = {ACCEPT: "#387834", ERASE: "#b00010", TITLE: "#c3c3d4"}


def cursor_edit(text, pos, selected, key):
    """Return edited text and cursor. Each field validates its own alphabet and units."""
    if key in ("home", "end", "left", "right"):
        if key == "home" or key == "left" and selected:
            pos = 0
        elif key == "end" or key == "right" and selected:
            pos = len(text)
        else:
            pos = max(0, min(len(text), pos + (1 if key == "right" else -1)))
    elif key == "clear" or selected and key in ("back", "del"):
        text, pos = "", 0
    elif key in ("back", "erase"):
        if pos:
            text, pos = text[: pos - 1] + text[pos:], pos - 1
    elif key == "del":
        text = text[:pos] + text[pos + 1 :]
    else:
        if selected:
            text, pos = "", 0
        if not text and key == ".":
            key = "0."
        text, pos = text[:pos] + key + text[pos:], pos + len(key)
    return text, pos


def button(a, prefix, box, name, label, size, fill=DARK_KEY, ink=WHITE, tip=""):
    if not name and not label:
        return
    p = a.p
    x, y, r, b = box
    pressed = getattr(a.v, "focused", None)
    if name and pressed and pressed[0] == prefix + name and box in pressed:
        fill = PRESSED.get(fill, SELECT)
    if fill != TITLE:
        p.bevel(x, y, r - 1, b - 1, fill, 2)
    if label:
        size = max(10, round(min(size, (b - y) * 0.69)))
        while size > 10 and p.face(size / p.scale).measure(label) > r - x - 5:
            size -= 1
        p.txt((x + r) / 2, (y + b) / 2, label, ink, size / p.scale, width=r - x - 4)
    if name:
        p.region(prefix + name, box, tip or label)


def input_bar(p, box, value, cursor, selected, size, hint="", color=SOFT):
    x, y, r, b = box
    p.box(x + 3, y + 1, r - 3, b - 1, BLACK, "#d2d8df")
    start = x + 7
    while size > 10 and p.face(size / p.scale).measure(value) > r - x - 14:
        size -= 1
    face = p.face(size / p.scale)
    # Even invalid input must fit a very narrow panel at Tk's 10 px minimum.
    while value and face.measure(value) > r - x - 14:
        if cursor > len(value) // 2:
            value, cursor = value[1:], cursor - 1
        else:
            value = value[:-1]
    width = face.measure(value)
    if selected:
        p.box(start - 1, y + 2, start + width + 2, b - 2, HIGHLIGHT)
    else:
        at = start + face.measure(value[:cursor])
        p.line(at, y + 2, at, b - 2, color=YELLOW)
    p.txt(start, (y + b) / 2, value, WHITE, size / p.scale, "w")
    if hint:
        room = r - start - width - 15
        size = max(10, size - 2)
        while size > 10 and p.face(size / p.scale).measure(hint) > room:
            size -= 1
        if p.face(size / p.scale).measure(hint) <= room:
            p.txt(r - 8, (y + b) / 2, hint, color, size / p.scale, "e")


def digits(a, prefix, box, font, *, back="back", decimal="."):
    """First four rows, with three spare cells beside the decimal point."""
    x, y, r, b = box
    w, step = (r - x) / 5, (b - y) / 4
    grid = (
        ("7", "8", "9", back, "del"),
        ("4", "5", "6", "home", "end"),
        ("1", "2", "3", "left", "right"),
        ("0", decimal),
    )
    labels = {back: "Back", "del": "Del", "home": "Home", "end": "End", "left": "<", "right": ">"}
    for i, row in enumerate(grid):
        for j, key in enumerate(row):
            slot = x + j * w, y + i * step, x + (j + 1) * w, y + (i + 1) * step
            button(a, prefix, slot, key, labels.get(key, key), font)


def footer(a, prefix, box, font, action, tip, cancel=False, waiting=False):
    x, y, r, b = box
    left, right = x + (r - x) / 5, x + 3 * (r - x) / 5
    if cancel:
        button(a, prefix, (x, y, left, b), "close", "Annuler", font)
    button(
        a,
        prefix,
        (left, y, right, b),
        action,
        "…" if waiting else "Please",
        font,
        ACCEPT if action else DARK_KEY,
        WHITE if action else SOFT,
        tip,
    )
    button(a, prefix, (right, y, r, b), "clear", "Clear", font, ERASE, tip="Effacer le champ")
