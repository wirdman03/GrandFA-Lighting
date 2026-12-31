"""Views and numbered banks on the programming surface."""

import math

if __package__:
    from . import brand, profiles
    from .surface_data import ATTRS, POOLS, sampled, visible_rgb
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
        BLUE,
        CYAN,
        ORANGE,
        PURPLE,
    )
else:
    import brand, profiles
    from surface_data import ATTRS, POOLS, sampled, visible_rgb
    from surface_paint import (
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
        BLUE,
        CYAN,
        ORANGE,
        PURPLE,
    )

FEATURES = (
    ("Dimmer", ("DIM",)),
    ("Position", ("PAN", "TILT", "PANSPEED", "TILTSPEED")),
    ("Gobo", ("GOBO", "GOBOROT", "GOBO2", "GOBOROT2", "ROTATE")),
    ("Color", ("R", "G", "B", "W", "CTO", "C", "M", "Y", "CTB", "COLOR", "A", "LIME", "UV", "CCT", "COLOR2")),
    ("Beam", ("STROBE", "SHUTTER", "PRISM", "PRISMROT", "FROST")),
    ("Focus", ("ZOOM", "FOCUS", "IRIS")),
    ("Control", ("CONTROL", "FAN", "SPEED", *(f"AUX{i}" for i in range(1, 17)))),
)
LABELS = dict(
    DIM="Dim",
    R="Red",
    G="Green",
    B="Blue",
    W="White",
    A="Amber",
    PAN="Pan",
    TILT="Tilt",
    GOBO="Gobo 1",
    GOBOROT="Gobo 1 Rot",
    GOBO2="Gobo 2",
    GOBOROT2="Gobo 2 Rot",
    ZOOM="Zoom",
    C="Cyan",
    M="Magenta",
    Y="Yellow",
    SHUTTER="Shutter",
    FOCUS="Focus",
    FROST="Frost",
)
RAIL = (
    ("power", "Power", "Fermer ou détacher le pupitre"),
    ("gear", "Menu", "Menu du pupitre · F2"),
    ("kbd", "Keys", "Command Section · F3"),
    ("sliders", "Mix", "Master Controls · F4   /   Custom Masters · F7"),
    ("wheel", "Encoders", "Afficher ou masquer les encodeurs · F8"),
    ("wing", "Playbacks", "Exécuteurs · F5"),
    ("grid", "Xkeys", "Touches Xkeys et macros"),
    ("display", "Displays", "Displays · Afficher ou masquer les écrans"),
    ("?", "Help", "Aide des vues et raccourcis"),
    ("tools", "Patch", "Plan de patch"),
    ("At", "At", "At · Appui long pour At Filter"),
    ("filter", "Filter", "At Filter · F1"),
)


def percent(value):
    if value is None:
        return "—"
    return f"{(100*value/65535):.1f}".removesuffix(".0")


def readout(code, unit):
    if code is None:
        return "—"
    if unit == "DMX":
        return str((code + 128) // 257)
    if unit == "16 Bit":
        return str(code)
    return percent(code)


def colour(row):
    dim, _, _, r, g, b, _, *emitters = row.values
    light = dim if dim is not None and not row.virtual else 65535
    if all(x is None for x in (r, g, b, *emitters)):
        if dim is None or row.virtual:
            # An older sample can omit every emitter of a custom fixture.
            return EMPTY
        r = g = b = 65535
    rgb = [x * light * 255 // (65535 * 65535) for x in visible_rgb(r, g, b, *emitters)]
    return "#%02x%02x%02x" % tuple(rgb)


def heading(p, box, title, key, controls, icon="logo", marker=YELLOW):
    x, y, r, b = box
    s = p.scale
    p.bevel(x, y, r, b - 1, BAR)
    p.box(x + 2, y + 4, x + 5, b - 5, marker)
    p.icon(icon, x + 19 * s, (y + b) / 2, 18 * s)
    for action, caption, width, active in reversed(controls):
        left = r - round(width * s)
        p.button((left, y, r, b), action, caption, active, size=13, bg=SELECT if active else "#303038")
        r = left
    p.txt(x + 35 * s, (y + b) / 2, title, WHITE, 14, "w", True, r - x - 41 * s)
    p.region(key, (x, y, r, b), title)


def navigation(p, view, width, height, left, right, above):
    s = p.scale
    if left:
        p.box(0, 0, left, height, EMPTY)
        step = min(left * 1.14, above / (len(RAIL) + 1.37))
        y = 0
        for i, (symbol, name, tip) in enumerate(RAIL):
            if i in (1, 2, 7, 9):
                y += min(step * 0.46, max(0, (above - len(RAIL) * step) / 4))
            p.box(0, y, left - 1, y + step - 1, KEY)
            active = name == "Encoders" and view.encoders or name == "Keys" and view.keys
            if name == "Mix":
                active = view.screen.quick in ("masters", "custom")
            if name == "Playbacks":
                active = view.screen.quick == "playbacks"
            if name == "Filter":
                active = bool(view.at_filter.armed or view.modal == "filter")
            p.icon(
                symbol,
                (left - 1) / 2,
                y + step / 2,
                min(left * 0.56, step * 0.55),
                YELLOW if active else SOFT,
            )
            p.region("rail:" + name, (0, y, left, y + step), tip)
            y += step
        if height > above:
            p.button(
                (0, above, left, height),
                "rail:Hide",
                "◀",
                size=13,
                fg=SOFT,
                bg=BAR,
                tip="Masquer la colonne de commandes",
            )


BANKS = (("group", "Groups", "#91c58b"), ("preset", "Presets", "#ce92e2"), ("seq", "Sequences", "#78a7e5"))


def pool(p, v, box, bank):
    x, y, r, b = box
    kind, title, highlight = BANKS[bank]
    s = p.scale
    limit = v.pool_count()
    columns = max(2, min(24 if limit > POOLS else 13, round((r - x) / (82 * s))))
    rows = max(1, min(7, round((b - y) / (75 * s))))
    # A full-width or tall pool may request 48 objects. Compact panels
    # retain their original footprint and share the same base.
    if columns * rows < 13:
        if (r - x) / math.ceil(13 / rows) >= 65 * s:
            columns = math.ceil(13 / rows)
        elif (b - y) / math.ceil(13 / columns) >= 50 * s:
            rows = math.ceil(13 / columns)
    if columns * rows > limit + 1:
        rows = max(1, math.ceil((limit + 1) / columns))
    full = columns * rows
    count = min(limit, full - 1)
    v.pool_visible = min(v.pool_visible, count)
    width, height = (r - x) / columns, min((b - y) / rows, 120 * s)
    p.box(x, y, r, b, BLACK)
    for i in range(full):
        l, t = x + (i % columns) * width, y + (i // columns) * height
        if i == 0:
            pool_header(p, v, (l, t, l + width, t + height), bank, count)
        elif i <= count:
            pool_cell(p, v, (l, t, l + width, t + height), bank, i - 1)
        else:
            p.bevel(l + 1, t + 1, l + width - 1, t + height - 1, EMPTY, 3, DARK)


def pool_header(p, v, box, bank, count):
    x, y, a, b = box
    s = p.scale
    kind, title, highlight = BANKS[bank]
    p.bevel(x + 1, y + 1, a - 1, b - 1, BAR, 4)
    p.box(x + 4, y + 1, a - 4, y + 3, highlight)
    # These three pools share one page. Keep its controls with the lists,
    # leaving the encoder arrows exclusively for the selected phaser step.
    split = b - min((b - y) * 0.43, max(24, 26 * s))
    w, h = a - x, split - y
    last = min(65535, v.base + count - 1)
    span = f"{v.base}–{last}" if last > v.base else str(v.base)
    short = ("Grp", "Pset", "Seq")[bank]
    caption = title if p.face(12).measure(title) <= w - 6 else short
    if h >= p.face(10).metrics("linespace") + p.face(12).metrics("linespace") + 4:
        face = p.face(10)
        if face.measure(span) <= w - 26 * s:
            p.icon("logo", x + 12 * s, y + h * 0.30, 13 * s, DIM)
        text = span if face.measure(span) <= w - 7 else str(v.base)
        p.txt(a - 4 * s, y + h * 0.30, text, SOFT, 10, "e", width=w - 7)
        center = y + h * 0.75
    else:
        center = y + h * 0.54
        for text in (f"{short} {span}", f"{short} {v.base}"):
            if p.face(12).measure(text) <= w - 5:
                caption = text
                break
    p.txt((x + a) / 2, center, caption, WHITE, 12, width=w - 5)
    p.region("editor:" + kind, (x, y, a, split), f"{title} {span} · ouvrir l’éditeur")
    middle = (x + a) / 2
    for left, right, key, icon, name in (
        (x, middle, "bar:prev", "◀", "précédente"),
        (middle, a, "bar:next", "▶", "suivante"),
    ):
        p.button((left, split, right, b), key, icon, size=11, fg=SOFT, bg=DARK,
                 tip=f"Groupes, presets et séquences · page {name}")


def pool_cell(p, v, box, bank, i):
    s = p.scale
    kind, title, highlight = BANKS[bank]
    l, y, r, b = box
    size = r - l
    cells = v.data.pools if v.data else ()
    if i < v.pool_count():
        n = v.base + i
        cell = cells[i] if i < len(cells) else None
        caption, note, swatch, current, used = "", "", "", False, False
        if cell:
            if kind == "group" and cell.group:
                caption, note, used = "Group " + str(n), str(cell.group) + " F", True
            elif kind == "preset" and cell.preset:
                caption = LABELS.get(cell.preset, cell.preset)
                note = percent(cell.level) + "%" if cell.level is not None else "Link"
                used = True
                channel = cell.preset
                if cell.level is not None and channel in ("R", "G", "B", "DIM", "W"):
                    level = min(255, max(0, round(cell.level / 257)))
                    swatch = "#%02x%02x%02x" % tuple(
                        level if channel in (ch, "DIM", "W") else 0 for ch in "RGB"
                    )
            elif kind == "seq" and cell.count:
                caption, note, used = (
                    "Seq " + str(n),
                    "Cue " + str(cell.active) if cell.active else str(cell.count) + " C",
                    True,
                )
                current = n == v.sequence
        active = bool(cell and kind == "seq" and cell.active)
        p.bevel(
            l + 1,
            y + 1,
            l + size - 1,
            b - 1,
            SELECT if current else "#323237" if used else EMPTY,
            3,
            YELLOW if current else "#3b3b41" if used else DARK,
        )
        if n > 65535:
            return
        p.txt(l + 6 * s, y + 11 * s, n, WHITE if used else "#797984", 11, "w", width=size - 16 * s)
        if active:
            p.circle(l + size - 10 * s, y + 10 * s, 3.7 * s, GREEN, GREEN)
        if swatch and (n < 100 or size > 80 * s):
            p.box(l + size - 26 * s, y + 6 * s, l + size - 6 * s, y + 15 * s, swatch, "#65656f")
        if caption:
            p.txt(l + size / 2, y + (b - y) * 0.52, caption, YELLOW if current else WHITE, 13, width=size - 7)
            if b - y > 49 * s:
                p.txt(l + size / 2, b - 11 * s, note, GREEN if active else SOFT, 11, width=size - 7)
        if cell:
            tip = (caption + " · " + note) if used else "Empty " + title + " " + str(n)
            p.region("bank:" + kind + ":" + str(n), (l, y, l + size, b), tip)


def history(p, v, box):
    x, y, r, b = box
    s = p.scale
    wide = (r - x) / s >= 730
    step = min(20 * s, max(13, (b - y) / 3))
    head = min((b - y) * 0.38, round((46 if wide else 35) * s))
    center = y + head / 2
    selecting=getattr(v,"modal",None)=="recent"
    p.box(*box, "#450706" if selecting else BLACK)
    p.box(x, y, r, y + head - 1, "#363639")
    p.region("history:focus", box, "Historique de la ligne de commande")
    end = r
    actions = [("bottom", "Jump to Bottom" if wide else "End", 146 if wide else 50)]
    if (r - x) / s > 362:
        actions += [("down", "▼", 38), ("up", "▲", 38)]
    if wide:
        actions.append(("clear", "Clear", 67))
    if v.screen.history:
        actions.insert(0,("close","×",38))
    for operation, caption, width in actions:
        left = end - min(width * s, (r - x) * 0.25)
        p.button(
            (left, y, end, y + head - 1),
            "history:" + operation,
            caption,
            operation == "bottom" and bool(v.screen.history_offset),
            bg=KEY,
            size=15 if wide else 12,
            tip={
                "up": "Lignes précédentes",
                "down": "Lignes suivantes",
                "clear": "Effacer les lignes visibles",
                "close": "Fermer l’historique",
                "bottom": "Suivre la dernière ligne",
            }[operation],
        )
        end = left
    p.icon("logo", x + 19 * s, center, 22 * s, YELLOW)
    if wide:
        p.icon("kbd", x + 49 * s, center, 23 * s, WHITE)
    start = x + (71 if wide else 36) * s
    p.txt(
        start,
        center,
        "Command Line History" if wide else "History",
        WHITE,
        18 if wide else 14,
        "w",
        True,
        width=end - start - 4 * s,
    )
    y += head
    cap = max(0, int((b - y - 2) / step))
    items = list(v.lines)
    offset = min(v.screen.history_offset, max(0, len(items) - cap))
    v.screen.history_size = cap
    lines = items[max(0, len(items) - cap - offset) : len(items) - offset]
    for i, line in enumerate(lines):
        shade = (
            RED
            if line.startswith("ERR")
            else "#45e141" if line.startswith("OK") else "#de71e9" if line.startswith(">") else WHITE
        )
        tag=getattr(line,"tag",None)
        shown = line
        if tag:
            shown = "Local[Fixture]> " + line.source
        elif line.startswith(">"):
            shown = "Engine> " + line[1:].lstrip()
            shade = SOFT
        if tag and (selecting and v.recent.line is line or v.focused and v.focused[0]==tag):
            p.box(x+1,y+step*i,r-10*s,y+step*(i+1),"#86312f")
        p.txt(
            x + 8 * s,
            y + step * (i + 0.57),
            shown,
            shade,
            14 if wide else 12,
            "w",
            width=r - x - 20 * s,
            mono=True,
        )
        tip = "Maintenir pour rappeler  ·  " + line[2:210] if tag else line[:240]
        p.region(tag or "history:line", (x, y + step * i, r - 10 * s, y + step * (i + 1)), tip)
    if len(items) > cap and cap:
        height = b - y
        span = max(8 * s, height * cap / len(items))
        bar = b - span - (height - span) * offset / (len(items) - cap)
        p.box(r - 10 * s, y, r, b, EMPTY)
        p.box(r - 9 * s, bar, r - 1, bar + span, SELECT)


def command_bar(p, v, x, y, r, b, usb_cut=None):
    s = p.scale
    h = b - y
    p.box(x, y, r, b, KEY)
    p.line(x, y, r, y, color="#5a5965")
    if not v.rail:
        p.button((x, y, x + h, b), "rail:Hide", "▶", bg=BAR, size=13, tip="Afficher la colonne de commandes")
        x += h
    # Le bloc de commandes garde ses dimensions quand un bouton de coupure
    # est présent. Le nom complet n'utilise que la largeur supplémentaire.
    if (not usb_cut and r-x >= 1230*s and not getattr(v.display.state, "title", False)
            and brand.draw(p, brand.WORD, x+1.5*h, (y+b)/2, 3*h-2, h-2)):
        p.region("cmd:history", (x, y, x + 3*h, b), "Command Line History · Afficher ou masquer l’historique")
        x += 2*h
    else:
        p.icon("logo", x + h * 0.5, (b + y) / 2, h * 0.90, YELLOW)
        p.region("cmd:history", (x, y, x + h, b), "Command Line History · Afficher ou masquer l’historique")
    p.icon("kbd", x + h * 1.45, (b + y) / 2, h * 0.57, YELLOW if v.modal=="typing" else SOFT)
    p.region("cmd:keyboard", (x + h, y, x + 2 * h, b), "Clavier de la ligne de commande")
    label = "Preview" if v.data and v.data.blind else "Blind" if getattr(v.data, "muted", False) else "Local"
    start = x + h * 2.08
    p.txt(start, (b + y) / 2, label + "[", RED if label != "Local" else WHITE, 14, "w")
    start += p.face(14).measure(label + "[")
    p.txt(start, (b + y) / 2, "Fixture", YELLOW, 14, "w")
    start += p.face(14).measure("Fixture")
    p.txt(start, (b + y) / 2, "]>", WHITE, 14, "w")
    start += p.face(14).measure("]> ") + 3
    showing = v.display.state.views or v.screen.editing
    p.button((r-h,y,r,b), "cmd:views", "▶" if showing else "◀", size=13,
             fg=SOFT, bg=BAR, tip="Masquer les vues" if showing else "Afficher les vues")
    r -= h
    p.box(r - 64 * s, y + 1, r, b, KEY, EMPTY)
    p.txt(
        r - 32 * s,
        (b + y) / 2,
        "ShCuts",
        (
            RED
            if v.section.enabled and (v.modal or v.screen.editing)
            else YELLOW if v.section.enabled else WHITE
        ),
        13,
    )
    p.region("cmd:shcuts", (r - 64 * s, y, r, b), "F10 · Raccourcis du pupitre")
    r -= 64 * s
    phase = getattr(v, "save_phase", "ready")
    save_key, save_tip, save_ink = {
        "writing": ("save_busy", "Écriture du spectacle en cours", CYAN),
        "pending": ("save_busy", "Vérification du reçu en cours", CYAN),
        "check": ("save_check", "Vérifier le dernier enregistrement sans réécrire", RED),
    }.get(phase, ("save", "Quick Save", YELLOW if v.dirty else SOFT))
    for k, name, tip, ink in (
        (save_key, "save", save_tip, save_ink),
        ("enter", "", "Please · Exécuter la commande", GREEN),
        ("ports", "network", "État de la liaison locale", GREEN if v.live else RED),
        ("undo", "↶", "Oops · Annuler", SOFT),
        ("redo", "↷", "Rétablir", SOFT),
    ):
        if k == "enter":
            button_width = 59*s
            p.button((r-button_width,y+1,r,b-1), "cmd:enter", "Please", fg=WHITE,
                     size=12, bold=True, bg="#305833", tip=tip)
            r -= button_width
            continue
        p.line(r - h, y + 3, r - h, b - 3, color=EMPTY)
        if k in ("save_check", "save_busy"):
            p.txt(r - h * 0.5, (b + y) / 2, "?" if k == "save_check" else "…", ink, 17, bold=True)
        else:
            p.icon(name, r - h * 0.5, (b + y) / 2, h * 0.55, ink)
        p.region("cmd:" + k, (r - h, y, r, b), tip)
        r -= h
    p.button(
        (r - 86 * s, y + 1, r, b - 1),
        "stop:all",
        "Stop All",
        fg=WHITE,
        bg="#723337",
        size=13,
        bold=True,
        tip="Arrêter toutes les séquences",
    )
    r -= 86 * s
    data = v.data
    clear = data.clear if data else "EMPTY"
    for name, label, hot in (
        ("clear", "Clear", clear != "EMPTY"),
        ("blind", "Preview" if data and data.blind else "Blind", bool(data and (data.blind or getattr(data, "muted", False)))),
    ):
        p.button(
            (r - 56 * s, y, r, b),
            "bar:" + name,
            label,
            hot,
            tip=("Clear · " + clear if name == "clear" else "Édition en aveugle"),
            size=12,
        )
        r -= 56 * s
    if usb_cut:
        # Place the cut to the left of the normal controls. Stop All, Clear,
        # Blind, Undo and the edit prompt keep their touch targets.
        span = max(119*s, min(193*s, (r-start)*.36))
        caption = usb_cut
        if p.face(12, True).measure(caption) > span-9:
            caption = caption.replace(" · ", "\n", 1)
        p.button((r-span,y,r,b), "stop:usb", caption, fg=WHITE, bg="#a33334",
                 size=12, bold=True, tip=usb_cut)
        r -= span
    width = max(0, min(308 * s, (r - start) * 0.435))
    p.txt(
        r - 9 * s,
        (b + y) / 2,
        v.warning or v.tip or v.feedback,
        RED if v.warning else SOFT if v.tip else v.shade,
        12,
        "e",
        width=width - 14,
    )
    return round(start), round(y + 5), max(16, round(r - start - width)), round(h - 10)


EDGES = ("#dd4f4f", "#54b4ef", "#b57ad6", "#3bc36b", "#ef7c43", "#59cdcf", "#cdca95")


def available_groups(page):
    """Keep every bank reachable when a selected fixture isn't fully described."""
    if page is None or not page.fixtures:
        return FEATURES
    rows = tuple(f for f in page.fixtures if f.rank) if page.selected else page.fixtures
    if len(rows) != (page.selected or page.total) or any(f.mode not in profiles.BUILTINS for f in rows):
        return FEATURES
    all_attrs = set()
    for fx in rows:
        all_attrs.update(profiles.parse(fx.mode))
        if fx.virtual:
            all_attrs.add("DIM")
    return tuple((label, tuple(a for a in attrs if a in all_attrs)) for label, attrs in FEATURES)


def normalize_bank(v):
    groups = available_groups(v.data)
    if not groups[v.feature][1]:
        v.feature = next((j for j, pair in enumerate(groups) if pair[1]), 0)
        v.bank = 0
    v.bank = min(max(0, (len(groups[v.feature][1]) - 1) // encoder_capacity(v)), v.bank)


def encoder_capacity(v):
    return 4 if v.display.state.screen_encoder else 5


def _half(p, box, key, label, value, hot=False, tip="", minor=False):
    a, y, r, b = box
    p.bevel(a + 1, y + 1, r - 1, b - 1, SELECT if hot else KEY, 3)
    width = r - a - 8
    p.txt(
        (r + a) / 2,
        y + (b - y) * 0.26,
        label,
        SOFT if minor else YELLOW if hot else WHITE,
        11 if minor else 12,
        width=width,
    )
    p.txt((r + a) / 2, y + (b - y) * 0.70, value, YELLOW if hot else WHITE, 13, width=width)
    p.region(key, box, tip or f"{label} {value}")


def _attribute(p, v, box, attr):
    a, y, r, b = box
    w, h = r - a, b - y
    row = v.data
    value = source = None
    layer = v.timing.layer
    levels = v.knobs.level(attr)
    marker = 0
    if layer:
        value, marker = v.timing.read(attr)
        source = "Master" if layer=="SMASTER" else "Trans." if layer=="TRANSITION" else layer.title()
    elif levels is not None:
        value, marker, source = levels.layer(v.relative, row.blind)
    elif row and attr in sampled(row.programmer) and not v.relative:
        i = sampled(row.programmer).index(attr)
        value = row.programmer[i]
        if value is None and not row.blind:
            fx = next((fx for fx in row.fixtures if fx.id == row.first), None)
            if fx:
                value = fx.values[i]
                source = "Out"
    if not layer:
        value = v.calc.preview(attr, value)
    active = value is not None and source != "Out" and marker != 2
    # One control per attribute. The unassigned positions have no hit boxes.
    p.bevel(a + 1, y + 1, r - 1, b - 1, "#141418", 4)
    p.box(a + 2, y + 1, r - 2, y + h * 0.5, "#292930")
    flag = min(0.21 * w, 46 * p.scale)
    p.box(a + 1, y + 2, a + flag, b - 2, "#24242c")
    if active:
        p.box(a + 2, y + 2, a + flag, y + 5, v.timing.color if layer else RED)
    radius = min(w * 0.105, h * 0.21)
    px, py = a + 0.29 * w, y + 0.5 * h
    v.wheels[attr] = (px, py, radius)
    p.circle(px, py, radius, "#bfc0c6", "#dadbe0", 1.1)
    p.circle(px, py, 0.61 * radius, "#eeeeef", "#3d3e45", 1.1)
    p.line(px - 0.45 * radius, py, px + 0.45 * radius, py, color="#848493", w=1)
    if value is not None:
        fraction = v.timing.fraction(value,attr) if layer else value / 65535
        p.arc(px, py, radius * 1.08, 225, -270 * fraction, v.timing.color if layer else CYAN, max(1, p.scale))
    limit = r - px - radius - 8
    center = (r + px + radius) / 2
    p.txt(center, y + h * 0.255, LABELS.get(attr, attr), WHITE, 14, width=limit)
    if layer:
        caption = v.timing.caption(value,attr)
    else:
        caption = ("-" + readout(-value, v.unit)) if value is not None and value < 0 else readout(value, v.unit)
    p.txt(
        center,
        y + h * 0.74,
        caption,
        (v.timing.color if layer else YELLOW) if active else SOFT if value is not None else DIM,
        15,
        width=limit,
        bold=active,
    )
    p.txt(
        a + flag / 2,
        y + h * 0.73,
        source if layer else "Rel" if v.relative else source or "Abs",
        SOFT if value is not None else DIM,
        11,
        width=flag - 2,
    )
    p.region(
        (v.timing.prefix if layer else "") + "edit:" + attr, box,
        LABELS.get(attr, attr) + (" · " + v.timing.input_hint if layer else "")
        + (" · Toucher pour choisir" if layer=="SMASTER" else " · Glisser ou toucher pour saisir, Maj pour affiner")
    )


def compact_encoders(p, v, x, y, r, b):
    s = p.scale
    h, w = b - y, r - x
    console = getattr(v, "preset_console", None)
    home = console and console.on_page()
    cie = home and console.active()
    if console:
        # Retain the full width for layers with many step/time controls.
        console.deck = bool(home and w >= 975 and h >= 128 and not v.timing.layer and not v.relative)
        if console.deck:
            deck = min(w*.455, w-643) if cie else min(w*.385, w-815)
            if deck >= 445:
                v.play.draw_preset(p, (x,y,x+deck,b))
                x += deck+2
                w = r-x
            else:
                console.deck = False
    short = min(w * 0.068 if home else w * 0.058, 71 * s)
    left = x + short
    end = r - short
    split = end - min(331 * s, (end - left) * (.47 if home else .32))
    first, second = y + h * 0.245, y + h * 0.50
    p.box(x, y, r, b, BLACK)
    audition = v.audition.state
    step = audition.step if audition else 0
    sync = audition.sync if audition else False
    p.button((x, y, left, first), "bar:sync", "Sync", sync, size=13, tip="Synchroniser les phasers")
    layer = v.timing.layer
    overall = v.timing.overall
    editing = v.timing.is_step
    _half(p, (x, first, left, second), "bar:single", "Single",
          "Step" + (f" {step}" if step and not editing else ""), bool(step),
          tip="Figer la lecture sur un pas ou la relâcher")
    if editing:
        frozen = (str(step) if step else "Off") if v.audition.current() else "?"
        _half(p, (x, second, left, second+h*0.25), "blank", "Held", frozen,
              hot=bool(step), minor=True, tip="Pas figé en lecture · indépendant du pas en édition")
        _half(p, (x, second+h*0.25, left,b), "blank", "Readout", "%", minor=True)
    elif overall:
        _half(p, (x, second, left, second+h*0.25), "blank", "Master" if layer=="SMASTER" else v.timing.name, v.timing.phase_bank.title(), hot=True, minor=True)
        _half(p, (x, second+h*0.25, left,b), "bar:phase_unit" if layer=="SPEED" else "blank", "Readout", v.timing.unit, minor=True)
    elif layer:
        _half(p, (x, second, left, second+h*0.25), "blank", "Time", layer.title(), hot=True, minor=True)
        _half(p, (x, second+h*0.25, left,b), "blank", "Readout", "Sec", minor=True)
    else:
        _half(p, (x, second, left, second+h*0.25), "bar:align", "Align",
              v.align.label if v.align.curve=="Linear" or left-x<58*s else v.align.label+" "+v.align.curve,
              bool(v.align.mode), tip=v.align.hint+" · Maintenir pour choisir la transition", minor=True)
        _half(p, (x, second+h*0.25, left,b), "bar:unit", "Readout", v.unit, minor=True)
    p.button((end, y, r, first), "edit:MASTER", "Grand\nMaster", size=12, tip="Saisir le Grand Master")
    master = v.calc.preview("MASTER", v.data.master if v.data else None)
    p.box(end + 1, first + 1, r - 1, b - 1, "#151519")
    if master is not None:
        level = b - (b - first) * master / 65535
        if level < b - 1:
            p.box(end + 2, level + 1, r - 2, b - 1, "#36363f")
        if master < 65535:
            p.box(end + 2, min(b - 3, level), r - 2, min(b, level + 2), YELLOW)
    p.txt(
        (end + r) / 2,
        first + h * 0.083,
        percent(master) + "%" if master is not None else "—",
        WHITE,
        12,
        width=short - 5,
    )
    p.region("edit:MASTER", (end, first, r, b), "Grand Master · Glisser pour régler ou toucher pour saisir")
    groups = available_groups(v.data)
    present = [i for i, pair in enumerate(groups) if pair[1]]
    for i, j in enumerate(present):
        a = left + (split - left) * i / len(present)
        z = left + (split - left) * (i + 1) / len(present)
        chosen = j == v.feature
        name = groups[j][0]
        width = z-a
        label = name
        if home and p.face(12).measure(name)>width-6:
            label = ("Dim","Pos","Gobo","Col","Beam","Foc","Ctrl","Other")[j]
        p.button((a, y, z, first), "feature:" + str(j), label, chosen, size=12 if home else 13,
                 edge=EDGES[j], tip=name)
        if home and width <= 68*s and first-y > 36:
            p.txt(a+4,y+2,j+1,YELLOW if chosen else DIM,10,"nw")
        if z - a > 68 * s:
            p.txt(a + 6 * s, y + (first - y) * 0.25, j + 1, YELLOW if chosen else DIM, 10, "w")
            p.circle(z - 7 * s, y + 6 * s, 1.8 * s, YELLOW if chosen else BAR, BLACK, 1)
    tools = (
        ("Selection", "selection", "selection"),
        ("Phaser", "phaser", "phaser"),
        ("Matrix", "grid", "spread"),
        ("Prog Time", "prog_time", None),
        ("Exec Time", "exec_time", None),
    )
    if home and console.context() and not cie:
        tools = (tools[0], ("CIE", "preset_cie", "color"), *tools[2:])
    elif not home and (v.feature == 3 or v.screen.uses("color")):
        tools = (tools[0], ("Color\nPicker", "picker", "color"), *tools[2:])
    for i, (title, key, kind) in enumerate(tools):
        l = split + (end - split) * i / 5
        u = split + (end - split) * (i + 1) / 5
        if key in ("prog_time","exec_time"):
            v.times.header(p,(l,y,u,first),"PROG" if key=="prog_time" else "EXEC")
            continue
        action = "prenc:context" if key=="preset_cie" else "bar:"+key
        p.button((l,y,u,first),action,title,bool(kind and v.screen.uses(kind) and key!="preset_cie"),
                 size=11 if home else 12)
        if key == "selection" and v.selection.setup.active:
            colors = ("#948439", "#ad9831", "#c5aa2a", "#dbbc25", "#f1cc1d", YELLOW)
            color = colors[min(v.selection.pulse, 10 - v.selection.pulse)]
            p.box(l + 2, first - 5 * s, u - 2, first - 1, color)
        for n in range(3):
            p.circle(u - (6 + 3.2 * n) * s, y + 5 * s, s * 0.85, SOFT, SOFT, 0)
    if cie:
        console.draw(p,left,first,end,second,b)
        return second
    feature, attrs = groups[v.feature]
    total = max(1, (len(attrs) + 3) // 4)
    layers = (
        ("bar:phase_abs", "Absolute" if w>1160*s else "Abs", not v.relative, RED, 0.91),
        ("bar:phase_rel", "Relative" if w>1160*s else "Rel", v.relative, PURPLE, 0.88),
        ("bar:phase_speed", "Speed", layer=="SPEED", "#99d6ff", 0.78),
        ("bar:phase_master", "Speed\nMaster", layer=="SMASTER", "#b9beff", 0.87),
        ("bar:phase_angle", "Phase", layer=="PHASE", PURPLE, 0.78),
        ("bar:phase_measure", "Measure", layer=="MEASURE", "#62d7c8", 0.86),
        ("bar:phase_editor", "Editor…", False, PURPLE, 0.78),
    ) if overall else (
        ("bar:step_abs","Abs",not v.relative,RED,0.65),
        ("bar:step_rel","Rel",v.relative,PURPLE,0.65),
        ("bar:step_accel", "Accel", layer=="ACCEL", "#97dc8b", 0.87),
        ("bar:step_decel", "Decel", layer=="DECEL", "#ee9ead", 0.87),
        ("bar:step_transition", "Transition", layer=="TRANSITION", "#ffbb6f", 1.18),
        ("bar:step_width", "Width", layer=="WIDTH", "#77dfd3", 0.89),
        ("bar:step_audition", "Hold\nStep…", bool(step), PURPLE, 0.87),
        ("bar:step_editor", "Editor…", False, PURPLE, 0.82),
        ("bar:step_prev", "◀", False, PURPLE, 0.58),
        ("bar:step_pick", v.timing.step_caption(), True, PURPLE, 1.35),
        ("bar:step_next", "▶", False, PURPLE, 0.58),
        ("bar:step_all", "All", v.timing.both and layer != "WIDTH", PURPLE, 0.77),
    ) if editing else (
        ("bar:absolute", "Absolute", not layer and not v.relative, RED, 0.93),
        ("bar:relative", "Relative", not layer and v.relative, PURPLE, 0.88),
        ("bar:fade", "Fade", layer == "FADE", "#24be50", 0.78),
        ("bar:delay", "Delay", layer == "DELAY", "#f09949", 0.78),
    )
    items = (
        ("bar:bank", feature, False, "", 0.89),
        ("bar:link", v.timing.links.title if layer else "Link Values", v.timing.links.snapshot().label != "Single" if layer else v.link_values, "", 1.33),
        ("bar:values", "Values and\nTimings", not overall and not editing, RED, 1.06),
        ("bar:motion", "Phaser\nOverall", overall, PURPLE, 0.99),
        ("bar:steps", "Phaser\nSteps", editing or v.modal == "clock" or bool(step), PURPLE, 1.04),
        *layers,
    )
    u = left
    norm = (end - left) / sum(row[-1] for row in items)
    for i, (key, label, active, edge, part) in enumerate(items):
        a, u = u, u + norm * part
        if i == 1:
            _half(
                p,
                (a, first, u, second),
                key,
                label,
                v.timing.links.snapshot().label if layer else ("Feature" if active else "Single"),
                active,
                minor=True,
                tip="Maintenir ou glisser pour toutes les options de liaison" if layer else "Régler une composante seule ou les valeurs liées de la même fonction",
            )
        elif key == "bar:step_all":
            v.timing.all_shown = target = v.timing.all_target()
            if target:
                scope = target.scope
                guide = "Filter" if scope.mask is not None else "Feature" if target.group else target.attr
                tip = f"Tous les pas · {v.timing.name} · {target.attr} · {scope.label} · saisie à confirmer"
                if p.face(11).measure(guide) <= u - a - 7:
                    label += "\n" + guide
                p.button((a, first, u, second), key, label, active, size=11, edge=edge, tip=tip)
            else:
                tip = ("Width se règle par pas. All Off reste dans le pavé des cycles."
                       if layer == "WIDTH" else "All · attendre un pas disponible dans cette banque")
                p.button((a, first, u, second), "blank", "All", fg=DIM, bg=EMPTY, size=12, tip=tip)
        else:
            tip = "Changer de banque d’attributs" if key == "bar:bank" else ""
            if key == "bar:motion":
                tip = "Ouvrir l’éditeur de mouvement" if overall else "Vitesse, source, phase et mesure des mouvements"
            elif key in ("bar:step_audition","bar:steps"):
                tip = ("Ouvrir la grille Single Step pour figer un pas de lecture"
                       if key == "bar:step_audition" or editing or step
                       else "Régler Accel, Decel, Transition et Width par pas")
            elif key == "bar:step_editor":
                tip = "Ouvrir l’éditeur de mouvement"
            elif key in ("bar:step_abs","bar:step_rel"):
                tip = "Pas absolus" if key=="bar:step_abs" else "Pas relatifs"
            elif key=="bar:step_pick":
                tip = "Saisir le numéro du pas sans figer la lecture"
            elif key in ("bar:step_accel", "bar:step_decel"):
                tip = "Onde à deux pas · " + ("pente au départ du pas" if key=="bar:step_accel" else "pente à l’arrivée sur le pas")
            elif key in ("bar:step_prev","bar:step_next"):
                tip = "Passer au pas voisin sans figer la lecture"
            elif key in ("bar:phase_angle", "bar:phase_speed","bar:phase_master","bar:phase_measure","bar:step_transition","bar:step_width"):
                tip = "Ouvrir le premier attribut programmé" if active else "Choisir la couche "+label.replace("\n"," ")
            if key == "bar:bank":
                tip = f"{feature} {v.bank+1}/{total} · {tip}"
                if p.face(12).measure(feature) > u-a-7:
                    label = ("Dim", "Pos", "Gobo", "Color", "Beam", "Focus", "Ctrl")[v.feature]
                if total > 1:
                    page = f"{v.bank+1} / {total}"
                    label = f"{label}\n{page}" if p.face(12).measure(label) <= u-a-7 else page
            if key == "bar:step_editor" and p.face(12).measure(label) > u-a-7:
                label = "Edit"
            if key == "bar:step_pick" and p.face(12).measure(label) > u-a-7:
                label = label.replace(" / ", "/")
                if p.face(12).measure(label) > u-a-7:
                    label = label.removeprefix("Step ")
            if key=="bar:step_transition" and p.face(12).measure(label)>u-a-7:
                label = "Trans."
            p.button((a, first, u, second), key, label, active, size=12, edge=edge, tip=tip)
    stride = (end - left) / 5
    for i, attr in enumerate(attrs[4 * v.bank : 4 * v.bank + 4]):
        _attribute(p, v, (left + i * stride, second, left + (i + 1) * stride, b), attr)
    if layer and attrs == ("DIM",):
        v.timing.shortcuts(p,(left+stride+8*s,second,left+3.25*stride,b))
    elif attrs == ("DIM",):
        # The direct level keys are deliberately separate from rotary targets.
        pad = min(stride * 0.36, 64 * s)
        top = b - min((b - second) * 0.41, 35 * s)
        for i, n in enumerate((0, 25, 50, 75, 100)):
            a = left + stride + 8 * s + i * pad
            title = "Full" if n == 100 else str(n) + "%"
            p.button(
                (a, top, a + pad, b),
                "at:" + str(n),
                title,
                size=11,
                bg="#18181d",
                fg=SOFT,
                tip="At " + title + " · Niveau de la sélection",
            )
    v.cursor.draw(p, (end - stride, second, end, b))
    return second


def encoders(p, v, x, y, r, b):
    if v.display.state.screen_encoder:
        return compact_encoders(p, v, x, y, r, b)
    h, s = b - y, p.scale
    data = v.data
    master = v.calc.preview("MASTER", data.master if data else None)
    pad = min((r - x) * 0.056, 78 * s)
    side = min((r - x) * 0.059, 75 * s)
    left, end = x + side, r - pad
    p.box(x, y, r, b, BLACK)
    p.button((end, y, r, y + 0.24 * h), "edit:MASTER", "Grand\nMaster", size=13)
    p.box(end + 2, y + 0.24 * h, r - 2, b - 1, DARK)
    low = y + 0.24 * h
    if master is not None:
        fill = b - (b - low) * master / 65535
        p.box(end + 3, fill, r - 3, b - 1, "#40404c")
        p.box(end + 3, fill, r - 3, fill + 3, YELLOW)
    p.txt(
        (end + r) / 2,
        low + 14 * s,
        percent(master) + "%" if data else "—",
        YELLOW if data else DIM,
        14,
        bold=True,
    )
    for i in range(1, 11):
        pos = low + (b - low) * i / 11
        p.line(end + 4, pos, end + 10, pos, color=DIM)
        p.line(r - 10, pos, r - 4, pos, color=DIM)
    p.region("edit:MASTER", (end, low, r, b), "Grand Master")
    audition = v.audition
    step = audition.state.step if audition.state else 0
    sync = audition.state.sync if audition.state else False
    for j, (key, label, highlight, tip) in enumerate(
        (
            ("sync", "Sync", sync, "Synchroniser les prochaines applications libres du programmeur"),
            (
                "single",
                "Single\nStep" + (f" {step}" if step else ""),
                bool(step),
                "Immobiliser les phasers du programmeur sur un pas ou les relâcher",
            ),
            ("align", "Align "+v.align.label, bool(v.align.mode), v.align.hint),
            ("unit", "Readout\n" + v.unit, False, "Changer les unités"),
        )
    ):
        p.button(
            (x, y + h * j / 4, left, y + h * (j + 1) / 4), "bar:" + key, label, highlight, size=13, tip=tip
        )
    split = end - min(425 * s, (end - left) * 0.37)
    edge = y + 0.24 * h
    groups = available_groups(data)
    present = [i for i, g in enumerate(groups) if g[1]]
    for i, j in enumerate(present):
        a = left + (split - left) * i / len(present)
        z = left + (split - left) * (i + 1) / len(present)
        p.button((a, y, z, edge), "feature:" + str(j), groups[j][0], j == v.feature, edge=EDGES[j], size=13)
    tools = (
        ("Selection", "selection"),
        ("Phaser", "phaser"),
        ("Grid", "grid"),
        ("Prog Time", "prog_time"),
        ("Exec Time", "exec_time"),
    )
    if v.feature == 3 or v.screen.uses("color"):
        tools = (tools[0], ("Color Picker", "picker"), *tools[2:])
    for i, (label, key) in enumerate(tools):
        l = split + (end - split) * i / len(tools)
        if key in ("prog_time","exec_time"):
            v.times.header(p,(l,y,l+(end-split)/len(tools),edge),"PROG" if key=="prog_time" else "EXEC")
            continue
        p.button(
            (l, y, l + (end - split) / len(tools), edge),
            "bar:" + key,
            label,
            key == "picker" and v.screen.uses("color"),
            size=12,
        )
    edge2 = y + 0.45 * h
    feature, attrs = groups[v.feature]
    total = max(1, (len(attrs) + 4) // 5)
    widths = (1.31, 1.33, 1.15, 1.09, 1.04, 0.94, 0.73, 0.71)
    options = (
        ("bar:bank", f"{feature} {v.bank+1}/{total}", False),
        ("bar:values", "Values and Timing", True),
        ("bar:motion", "Phaser Overall", False),
        ("bar:steps", "Phaser Steps", v.modal == "clock" or bool(step)),
        ("bar:absolute", "Absolute", not v.relative),
        ("bar:relative", "Relative", v.relative),
        ("bar:fade", "Fade", False),
        ("bar:delay", "Delay", False),
    )
    z = left
    for i, (key, text, active) in enumerate(options):
        a, z = z, z + widths[i] * (end - left) / sum(widths)
        p.button(
            (a, edge, z, edge2),
            key,
            text,
            active,
            size=12,
            edge=(RED if i == 1 else "#873fa0" if i in (2, 3) else ""),
        )
    stride = (end - left) / 5
    visible = attrs[v.bank * 5 : v.bank * 5 + 5]
    dimmer = attrs == ("DIM",)
    for j in range(5):
        a = left + j * stride
        z = a + stride
        shell = "#28282f"
        p.bevel(a + 1, edge2 + 1, z - 1, b - 1, shell, 4, "#141418")
        radius = min(stride * 0.20, (b - edge2) * 0.404)
        px = a + radius * 1.27
        py = (b + edge2) / 2
        seam = px + radius * 1.18
        p.line(seam, edge2 + 3, seam, b - 2, color="#16161c")
        # One ring per physical position. An unassigned ring never edits a hidden attribute.
        p.circle(px, py, radius * 1.12, "#0c0c0d", "#101014", 1)
        p.circle(px, py, radius, BLACK, "#171719")
        p.circle(px, py, radius * 0.81, "#81828b", "#92939b", max(1, 1.35 * s))
        p.circle(px, py, radius * 0.60, KEY, "#1e1e23", max(1, 1.1 * s))
        p.circle(px, py, radius * 0.54, "#83848d", "#8e8f98", max(1, 1.25 * s))
        if dimmer:
            level = (0, 25, 50, 75, 100)[j]
            title = "Full" if j == 4 else str(level) + "%"
            p.button(
                (seam + 2, b - min(25 * s, (b - edge2) * 0.26), z - 2, b - 2),
                "at:" + str(level),
                title,
                bg="#2f2f37",
                fg=SOFT,
                size=12,
                tip="At " + title + " · Niveau direct de la sélection",
            )
        if j >= len(visible):
            continue
        attr = visible[j]
        value = origin = None
        if data and attr in sampled(data.programmer):
            index = sampled(data.programmer).index(attr)
            if not v.relative:
                value = data.programmer[index]
                if value is None and not data.blind:
                    row = next((fx for fx in data.fixtures if fx.id == data.first), None)
                    if row is not None:
                        value = row.values[index]
                        origin = "Out"
        v.wheels[attr] = (px, py, radius)
        value = v.calc.preview(attr, value)
        label = "Rel" if v.relative else origin or ("Abs" if value is not None else "—")
        ring = CYAN if value is not None else "#787a82"
        p.circle(px, py, radius * 0.986, "", ring, max(1, 1.25 * s))
        if value:
            p.arc(px, py, radius * 1.036, 225, -270 * value / 65535, ring, max(1, 2.25 * s))
        p.circle(px, py, radius * 0.57, "", "#b5b6b9", max(1, s))
        p.line(px - radius * 0.48, py, px + radius * 0.48, py, color="#292931", w=max(1, s))
        p.line(
            px - radius * 0.23,
            py - radius * 0.235,
            px + radius * 0.23,
            py - radius * 0.235,
            color="#31313a",
            w=max(1, 1.3 * s),
        )
        if value is not None:
            p.txt(px, py + radius * 0.20, readout(value, v.unit), BLACK, 11, bold=True, width=radius * 0.84)
        mid = (seam + z) / 2
        low = b - min(25 * s, (b - edge2) * 0.26) if dimmer else b
        dh = low - edge2
        available = z - seam - 10
        p.txt(mid, edge2 + 0.22 * dh, LABELS.get(attr, attr), WHITE, 14, width=available)
        p.txt(
            mid,
            edge2 + 0.52 * dh,
            readout(value, v.unit),
            YELLOW if value is not None else DIM,
            16,
            bold=True,
            width=available,
        )
        p.txt(mid, edge2 + 0.80 * dh, label, SOFT, 11, width=available)
        p.region("edit:" + attr, (a, edge2, z, low), LABELS.get(attr, attr) + " · Saisir une valeur")
        if dimmer:
            p.region("edit:" + attr, (a, edge2, seam, b), LABELS.get(attr, attr) + " · Tourner la roue")
    return edge2
