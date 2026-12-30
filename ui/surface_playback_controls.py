"""Fifteen on-screen executor strips. Pure drawing, all transport gestures live in Playbacks."""

if __package__:
    from .surface_assign import LABELS
    from .surface_panels import percent
    from .surface_paint import BLACK, BAR, DARK, DIM, KEY, LINE, SOFT, WHITE, GREEN, ORANGE, YELLOW
else:
    from surface_assign import LABELS
    from surface_panels import percent
    from surface_paint import BLACK, BAR, DARK, DIM, KEY, LINE, SOFT, WHITE, GREEN, ORANGE, YELLOW

MODES = ("Text+Icon", "Text", "Icon")
RIBBONS = ("#eeb824", "#55bdc6", "#5cbd79", "#e6844b", "#bf76c4", "#699bea", "#e3728b", "#99bd59")
PLATE = "#1b1b20"
OFF = "#101014"
EDGE = "#343439"
QUIET = "#64646f"


def title(p, ctl, box):
    x, y, r, b = box
    w = r - x
    s = p.scale
    h = b - y
    p.box(x, y, r, b, BAR)
    p.box(x, y, x + 3 * s, b, GREEN if ctl.allowed() else ORANGE)
    p.icon("wing", x + 19 * s, y + h / 2, 21 * s, WHITE)
    if w > 395 * s:
        p.txt(x + 36 * s, y + h / 2, "Playbacks", WHITE, 16, "w", True, width=w * 0.25)
        if w > 760 * s:
            p.button(
                (x + 135 * s, y + 1, x + 223 * s, b - 1),
                "exec:arm:0",
                "Assign",
                ctl.editor.marking,
                size=14,
                bold=True,
            )
            if ctl.editor.error or ctl.editor.marking or ctl.temp_refused_until:
                text = "Touches à relire" if ctl.editor.error else "Choisir une touche"
                if ctl.temp_refused_until and not ctl.editor.marking:
                    text = "Temp refusé · Relire"
                p.txt(
                    x + 232 * s,
                    y + h / 2,
                    text,
                    ORANGE if ctl.editor.error or ctl.temp_refused_until else YELLOW,
                    13,
                    "w",
                    width=max(1, w * 0.53 - 245 * s),
                )
    step = min(h * 1.2, w * 0.078)
    for name, tip in (("screen:done", "Fermer · F5"), ("rail:Displays", "Displays")):
        a = r - step
        p.bevel(a + 1, y + 1, r - 1, b - 1, KEY, 3, LINE)
        if name == "screen:done":
            p.txt((a + r) / 2, y + h / 2, "×", WHITE, 26)
        else:
            p.icon("display", (a + r) / 2, y + h / 2, step * 0.58, WHITE)
        p.region(name, (a, y, r, b), tip)
        r = a
    page = ctl.bank.page if ctl.bank and ctl.bank.wing == ctl.wanted() else "—"
    for label, value, action, unit in (
        ("WingID", f"Wing {ctl.wing}", "wing", 120),
        ("Page", f"Page {page}", "page", 122),
        ("Display Mode", MODES[ctl.mode], "mode", 115),
    ):
        a = r - min(unit * s, w * 0.168)
        p.bevel(a + 1, y + 1, r - 1, b - 1, "#2e2e36", 2, LINE)
        lane = min(25 * s, (r - a) * 0.215) if action != "mode" else 0
        available = r - a - 2 * lane - 2
        shown = value if p.face(13, True).measure(value) <= available else value.split()[-1]
        if h < p.face(11).metrics("linespace") + p.face(13, True).metrics("linespace") + 3:
            short = {"wing": f"W{ctl.wing}", "page": f"P{page}"}.get(action, value)
            if p.face(12, True).measure(short) > available:
                short = value.split()[-1]
            p.txt((a + r) / 2, y + h / 2, short, WHITE, 12, bold=True, width=available)
        else:
            p.txt((a + r) / 2, y + h * 0.26, label + " ▾", SOFT, 11, width=r - a - 5)
            p.txt((a + r) / 2, y + h * 0.72, shown, WHITE, 13, bold=True, width=available)
        p.region("exec:" + action + ":0", (a + lane, y, r - lane, b), label + " · " + value)
        if lane:
            for first, delta, mark in ((a, -1, "‹"), (r - lane, 1, "›")):
                p.txt(first + lane / 2, y + h * 0.63, mark, WHITE, 21)
                p.region(f"exec:{action}:{delta}", (first, y, first + lane, b), label + " " + mark)
        r = a


def tile(p, x, y, r, b, fill, edge=EDGE):
    p.bevel(x + 1, y + 1, r - 1, b - 1, fill, 3, edge)
    p.line(x + 3, y + 2, r - 3, y + 2, color=LINE if fill != OFF else "#29292f")


def executor_number(page, slot, row=100):
    """Above column 99 another row could have the same numeric label."""
    return slot + row if slot < 100 else f"{page}:{slot}"


def narrow_overview(p, ctl, slot, strip, hue, box, hint, marker):
    """Conserver la destination quand les quatre lignes de la voie sont trop courtes."""
    x, y, r, b = box
    center, width = (x + r) / 2, r - x - 5
    # Les numéros ont priorité sur les noms. Ne jamais ellipser une fraction.
    size = 11
    if p.face(size, True).measure("9999.999") > width:
        size = 10 / p.scale
    font = p.face(size, True)
    line = max(font.metrics("linespace"), p.face(size).metrics("linespace"))

    def number(value):
        label = str(value)
        return label if font.measure(label) <= width else label.replace(".", "\n.")

    tag = str(slot if slot >= 100 else slot + 100)
    hot = bool(strip and strip.active)
    target = number(strip.cue) if hot else ""
    if hot:
        target = ("Goto " if font.measure("Goto " + str(strip.cue)) <= width else "Goto\n") + target
        hint += f" · Précédente {strip.previous_cue or '—'} · Suivante {strip.next_cue or '—'}"
    temp = bool(strip and strip.pulse == "TEMP")
    if temp:
        hint += f" · Temp {strip.pulse_left} ms restantes au relevé"
    current = number(strip.active) if hot else "Off"
    separate = bool(marker and p.face(size).measure(tag) + font.measure(marker) > width)
    count = 1 + int(separate) + int(temp)
    foot = max(count * line + 2, (b - y) / 4)
    # Le centre de la carte doit rester Assign, jamais devenir un Goto.
    room = min((b - y) * 0.46, b - y - foot - (current.count("\n") + 1) * line)
    if hot and (target.count("\n") + 1) * line + 2 > room:
        target = number(strip.cue)
        if font.measure("›" + target.split("\n")[0]) <= width:
            target = "›" + target
    head = max((target.count("\n") + 1) * line + 2, (b - y) / 4) if hot else line + 5
    a, z = y + head, b - foot
    p.region(f"exec:assign:{slot}", box, hint)
    tile(p, x, y, r, a, PLATE if strip else OFF)
    tile(p, x, z, r, b, PLATE if strip else OFF)
    if hot:
        p.txt(center, (y + a) / 2, target, SOFT, size, bold=True)
        p.region(f"exec:start:{slot}", (x, y, r, a), "Goto · " + strip.target)
    else:
        p.txt(center, (y + a) / 2, slot if slot >= 100 else slot + 400, SOFT if strip else DIM, size)
    # L’en-tête donne déjà la page. Garder la case absolue à côté du verrou.
    tag_y = z + foot / (2 * count)
    p.txt(x + 2, tag_y, tag, SOFT if strip else DIM, size, "w")
    if marker:
        p.txt(r - 2, tag_y + (foot / count if separate else 0), marker,
              ORANGE if marker == "!" else YELLOW, size, "e", True)
    if not strip:
        return
    if temp:
        tenths = (strip.pulse_left + 99) // 100
        seconds = f"{tenths // 10}.{tenths % 10}s"
        full = "Temp " + seconds
        shown = full if p.face(size).measure(full) <= width else "T " + seconds
        p.txt(center, b - foot / (2 * count), shown, YELLOW, size)
    elif ctl.v.section.enabled and slot - ctl.bank.first_slot < 8 and not marker:
        fn = "F" + str(slot - ctl.bank.first_slot + 1)
        if p.face(size).measure(tag + " " + fn) <= width:
            p.txt(r - 2, tag_y, fn, "#c6aef4", size, "e")
    held = strip.state == "HELD"
    tile(p, x, a, r, z, "#18181c", hue if hot else EDGE)
    # Le courant, puis la prochaine destination, puis l’historique.
    shown = [(current, True)]
    room = z - a - 2 - (1 + current.count("\n")) * line
    for cue, after in ((strip.next_cue, True), (strip.previous_cue, False)):
        if cue:
            label = number(cue)
            needed = (label.count("\n") + 1) * line
            if needed <= room:
                room -= needed
                shown.insert(len(shown) if after else 0, (label, False))
    if room >= line + 2:
        p.box(x + 1, a + 1, r - 1, a + line + 2, hue)
        p.txt(center, a + 1 + line / 2, strip.name or "Sequence " + str(strip.sequence),
              BLACK, size, bold=True, width=width)
        a += line + 2
    step = (z - a) / sum(1 + label.count("\n") for label, _ in shown)
    for label, live in shown:
        edge = a + step * (1 + label.count("\n"))
        if live:
            p.box(x + 2, a + 1, r - 2, edge - 1, "#594422" if held else "#224c34" if hot else "#343439")
        p.txt(center, (a + edge) / 2, label, (YELLOW if held else WHITE) if live else SOFT, size, bold=live)
        a = edge
    if strip.total:
        p.box(x + 2, z - 2, x + 2 + (r - x - 4) * (1 - strip.left / strip.total), z, hue)


def overview(p, ctl, slot, strip, hue, box, marker=""):
    x, y, r, b = box
    s = p.scale
    w = r - x
    h = (b - y) / 4
    hint = f"Executor {executor_number(ctl.bank.page, slot)} · Assign"
    if strip:
        hint += f" · {strip.name or 'Sequence '+str(strip.sequence)} · {strip.target} · {strip.mode} {strip.priority}"
    top = 3 + p.face(10).metrics("linespace")
    if marker:
        hint += " · " + ("Autre cible" if marker == "!" else "Verrouillé")
        top = max(top, 4 * s + p.face(11, True).metrics("linespace"))
    digits = p.face(10).measure(str(executor_number(ctl.bank.page, slot, 400)))
    shortcut = strip and strip.pulse != "TEMP" and ctl.v.section.enabled and slot - ctl.bank.first_slot < 8
    if (h * 0.62 < top + p.face(11).metrics("linespace") / 2
            or digits > w - (17 if marker else 8)
            or shortcut and digits + p.face(12).measure(" F8") + 9 * s > w
            or strip and strip.active and p.face(11).measure(f"Goto {strip.cue}") > w - 8
            or strip and strip.pulse == "TEMP" and p.face(11).measure("Temp 5.0s") > w - 6):
        narrow_overview(p, ctl, slot, strip, hue, box, hint, marker)
        return
    for i in range(4):
        top = y + i * h
        if strip and i in (1, 2):
            continue
        tile(p, x, top, r, top + h, PLATE if strip else OFF)
        p.txt(x + 4 * s, top + 3, executor_number(ctl.bank.page, slot, (4-i)*100), DIM if strip else QUIET, 10, "nw", width=w - 8)
    if marker:
        p.txt(r - 4 * s, y + 4 * s, marker, ORANGE if marker == "!" else YELLOW, 11, "ne", True)
    if strip:
        a = y + h
        z = b - h
        name = strip.name or "Sequence " + str(strip.sequence)
        live = strip.active
        held = live and strip.state == "HELD"
        band = h * 0.52
        tile(p, x, a, r, z, "#18181c", hue if live else EDGE)
        p.box(x + 2, a + 1, r - 2, a + band, hue)
        if w >= 78 * s and slot < 100:
            p.txt(x + 4 * s, a + band * 0.52, slot + 200, BLACK, 10, "w")
            p.txt(r - 4 * s, a + band * 0.52, name, BLACK, 11, "e", True, width=w - 31 * s)
        else:
            p.txt((x + r) / 2, a + band * 0.52, name, BLACK, 11, bold=True, width=w - 5)
        for row, (cue, label) in enumerate(
            ((strip.previous_cue, ""), (live, strip.active_name), (strip.next_cue, strip.next_name))
        ):
            rowh = (z - a - band - 3) / 3
            t = a + band + row * rowh
            if row == 1:
                p.box(x + 2, t, r - 2, t + rowh, "#594422" if held else "#224c34" if live else "#343439")
            if not cue and row != 1:
                continue
            color = (YELLOW if held else WHITE) if row == 1 else SOFT if row == 2 else DIM
            number = str(cue) if cue else "Off"
            p.txt(x + 5 * s, t + rowh / 2, number, color, 11, "w", row == 1, width=w - 9)
            if cue and label and len(number) <= 3:
                col = 10 * s + max(1, len(number)) * 7 * s
                p.txt(x + col, t + rowh / 2, label, color, 11, "w", row == 1, width=w - col - 4)
            elif held and row == 1:
                p.txt(r - 4 * s, t + rowh / 2, "Ⅱ", YELLOW, 11, "e")
        if strip.total:
            p.box(x + 2, z - 4, x + 2 + (w - 4) * (1 - strip.left / strip.total), z - 2, hue)
        if strip.pulse == "TEMP":
            # Arrondir au dixième supérieur pour ne jamais afficher zéro
            # pendant un maintien. Les millisecondes restent dans l’infobulle.
            tenths = (strip.pulse_left + 99) // 100
            remaining = f"Temp {tenths // 10}.{tenths % 10}s"
            hint += f" · Temp {strip.pulse_left} ms restantes au relevé"
            p.txt((x + r) / 2, b - h * 0.33, remaining, YELLOW, 11, width=w - 6)
        elif shortcut:
            p.txt(r - 5 * s, b - h * 0.55, "F" + str(slot - ctl.bank.first_slot + 1), "#c6aef4", 12, "e")
    p.region(f"exec:assign:{slot}", box, hint)
    if strip and strip.active:
        p.txt((x + r) / 2, y + h * 0.62, "Goto " + str(strip.cue), SOFT, 11, width=w - 7)
        p.region(f"exec:start:{slot}", (x, y, r, y + h), "Goto · " + strip.target)


def triangle(p, x, y, d, direction, ink):
    p._put(
        "polygon",
        (x - d * 0.7 * direction, y - d, x + d * direction, y, x - d * 0.7 * direction, y + d),
        outline="",
        fill=ink,
    )


def dial(p, ctl, slot, strip, box, value=None):
    x, y, r, b = box
    s = p.scale
    a = (x + r) / 2
    m = (y + b) / 2
    rad = min((b - y) * 0.455, (r - x) * 0.41)
    p.circle(a, m, rad, OFF, LINE if strip else EDGE, s)
    p.circle(a, m, rad * 0.82, KEY if strip else DARK, "#0b0b0e", s)
    if not strip:
        return
    if value is not None:
        p.arc(a, m, rad * 0.89, 225, -270, LINE, 2 * s)
        if value:
            p.arc(a, m, rad * 0.89, 225, -270 * value / 65535, "#ffc052", 2 * s)
        p.txt(a, m, percent(value) + "%", WHITE, 11, bold=True, width=r - x - 6)
        p.region("rotary:" + str(slot), box, "Master · Glisser verticalement pour un réglage fin")
        return
    d = (r - x) / 3
    suspended = strip.state == "HELD"
    for i, (name, label, on) in enumerate(
        (
            ("back", "Go−", strip.previous_cue),
            ("pause", "Resume" if suspended else "Pause", strip.active),
            ("go", "Go+", strip.next_cue),
        )
    ):
        center = x + (i + 0.5) * d
        ink = (YELLOW if suspended and i == 1 else WHITE) if on else EDGE
        if i != 1 or suspended:
            triangle(p, center, m, min(d * 0.23, rad * 0.31), -1 if i == 0 else 1, ink)
        else:
            for offset in (-1, 1):
                p.line(
                    center + offset * 2.5 * s,
                    m - rad * 0.22,
                    center + offset * 2.5 * s,
                    m + rad * 0.22,
                    color=ink,
                    w=2 * s,
                )
        if on:
            op = "advance" if i == 2 else name
            p.region(
                f"exec:{op}:{slot}",
                (x + i * d, y, x + (i + 1) * d, b),
                f"{label} · Sequence {strip.sequence}",
            )


def pad(p, ctl, slot, strip, box, row, op, label):
    x, y, r, b = box
    a = (x + r) / 2
    s = p.scale
    valid = bool(
        strip
        and op
        and (op != "go" or strip.next_cue)
        and (op != "pause" or strip.active)
        and (op != "back" or strip.previous_cue)
    )
    if valid and op == "temp":
        temp = ctl.temp_key(strip, row)
        valid = bool(temp)
    if strip and op == "pause" and strip.state == "HELD":
        label = "Resume"
    lit = bool(
        strip
        and op
        and (op.upper() == strip.pulse or (ctl.contact and ctl.contact[1] == slot and ctl.contact[3] == op))
    )
    tile(p, x, y, r, b, YELLOW if lit else KEY if valid else OFF)
    text_room = p.face(12, True).metrics("linespace")
    top_room = p.face(10).metrics("linespace")
    numbered = b - y >= top_room + text_room + 6
    if numbered:
        number = executor_number(ctl.bank.page, slot, row)
        if p.face(10).measure(str(number)) > r - x - 4 * s - 4:
            number = slot
        p.txt(x + 4 * s, y + 3, number, DIM if valid and not lit else QUIET, 10, "nw", width=r - x - 4 * s - 4)
    if not op or not strip:
        return

    # La ligne du numéro et du décompte reste distincte du rôle. Centrer
    # l'ensemble en mesurant la police réelle, contour du pictogramme compris.
    top = round(y + 3) + top_room if numbered else round(y)
    m = (top + round(b)) / 2
    d = min((round(b) - top) / 4, (r - x) * 0.18)
    caption = a
    room = r - x - 5
    size = 12
    if ctl.mode != 2:
        width = p.face(size, True).measure(label)
        if width > room:
            size = 10 / s
            width = p.face(size, True).measure(label)
        if ctl.mode == 0:
            # Pause et Reprise ont un bord droit plein, sans épaisseur de trait.
            gap = max(4 if op == "pause" else 6, round(5 * s))
            d = min(d, text_room / 2, (room - width - gap) / 2)
            if d >= 3:
                caption += d + gap / 2
                a -= (width + gap) / 2
            else:
                d = 0  # Conserver le libellé plutôt que le tronquer pour l’icône.
    ink = BLACK if lit else SOFT if valid else QUIET
    if ctl.mode != 1 and d:
        if op in ("go", "start"):
            triangle(p, a, m, d, 1, ink)
            if op == "start":
                p.line(a - d, m - d, a - d, m + d, color=ink, w=2 * s)
        elif op == "back":
            triangle(p, a, m, d, -1, ink)
        elif op == "pause":
            if strip.state == "HELD":
                # Reprise de la cue suspendue, distincte du triangle Go+.
                edge = round(a + d)
                bar = max(1, round(d / 4))
                p._put("polygon", (a - d, m - d, edge - 4 * bar, m, a - d, m + d), outline="", fill=ink)
                for start in (edge - 3 * bar, edge - bar):
                    p.box(start, m - d, start + bar, m + d, ink)
            else:
                for n in (-0.43, 0.43):
                    p.box(a + d * (n - 0.22), m - d, a + d * (n + 0.22), m + d, ink)
        elif op == "off":
            p.box(a - 0.86 * d, m - 0.86 * d, a + 0.86 * d, m + 0.86 * d, ink)
        elif op == "temp":
            p.line(a - d, m - d, a + d, m - d, a - d, m + d, a + d, m + d,
                   a - d, m - d, color=ink, w=max(2, d * 0.24))
        elif op == "flash":
            p.line(
                a,
                m + d,
                a,
                m - d,
                a - d * 0.68,
                m - d * 0.25,
                a,
                m - d,
                a + d * 0.68,
                m - d * 0.25,
                color=ink,
                w=max(2, d * 0.48),
            )
        else:
            p.circle(a, m, d, stroke=ink, w=max(2, d * 0.4))
            p.circle(a, m, d * 0.28, ink, ink)
    if ctl.mode != 2:
        p.txt(caption, m, label, BLACK if lit else WHITE if valid else QUIET, size, bold=True, width=room)
    if (lit and numbered and op != "temp" and strip.pulse == op.upper() and strip.pulse_left
            and p.face(10).measure(str(number) + "  5.0") < r - x - 9 * s):
        p.txt(r - 4 * s, y + 3, f"{strip.pulse_left/1000:.1f}", BLACK, 10, "ne")
    if not valid:
        return
    if op == "temp":
        off = ctl.editor.read_profile(slot, strip).off_ms
        p.region(temp, box, f"Temp · {strip.target} · Maintien 5 s max. · Retrait {off} ms")
        return
    action = {"start": "padStart", "back": "padBack", "pause": "padPause"}.get(op, op)
    key = op if op in ("flash", "solo") else "exec:" + action
    tip = (
        label
        + " · "
        + str(executor_number(ctl.bank.page, slot, row))
        + " · "
        + (strip.target if op == "start" else "Sequence " + str(strip.sequence))
    )
    p.region(f"{key}:{slot}", box, tip)


def fader(p, ctl, slot, strip, hue, box, value, moving):
    x, y, r, b = box
    w = r - x
    s = p.scale
    cap = min((b - y) * 0.39, 37 * s)
    m = (x + r) / 2
    tile(p, x, y, r, b, PLATE if strip else OFF)
    a = y + cap
    if strip:
        name = strip.name or "Sequence " + str(strip.sequence)
        p.box(x + 2, y + 1, r - 2, y + 3 * s, hue)
        if (cap >= 28 and cap * 0.42 >= p.face(11, True).metrics("linespace")
                and p.face(11).measure("[Master]") <= w - 6):
            p.txt(m, y + cap * 0.34, name, WHITE, 11, bold=True, width=w - 6)
            p.txt(m, y + cap * 0.76, "[Master]", SOFT, 11, width=w - 6)
        else:
            p.txt(m, y + cap * 0.55, name, WHITE, 11, bold=True, width=w - 6)
    p.bevel(x + 3, a, r - 3, b - 3, BLACK, 3, EDGE)
    half = min(9 * s, (b - a) * 0.18)
    top, base = a + half + 2, b - half - 5
    if base <= top + 3:
        return
    center = base - (base - top) * (value or 0) / 65535
    if strip:
        p.box(x + 5, center, r - 5, b - 4, "#3c3c46")
    for j in range(1, 10):
        yy = base - (base - top) * j / 10
        length = (7 if j == 5 else 4) * s
        for start, end in ((x + 5, x + 5 + length), (r - 5, r - 5 - length)):
            p.line(start, yy, end, yy, color=QUIET if strip else EDGE)
    if not strip:
        p.bevel(x + 5, center - half, r - 5, center + half, DARK, 2, EDGE)
        return
    p.bevel(
        x + 4,
        center - half,
        r - 4,
        center + half,
        "#595966" if not moving else BAR,
        3,
        YELLOW if moving else "#797987",
    )
    p.line(x + 7, center - half + 1, r - 7, center - half + 1, color="#a5a5b4")
    p.txt(m, center + 0.5, percent(value) + "%", YELLOW if moving else WHITE, 12, bold=True, width=w - 11)
    sample = moving.point if moving and moving.pending_pickup else strip.sample
    if sample is not None and sample != value:
        pos = base - sample * (base - top) / 65535
        p.line(x + 5, pos, x + 12 * s, pos, color=ORANGE, w=3 * s)
        p.line(r - 12 * s, pos, r - 5, pos, color=ORANGE, w=3 * s)
    p.region(
        f"fader:{slot}",
        (x + 3, top, r - 3, base),
        "Master · Sequence " + str(strip.sequence) + " · Rejoindre la valeur pour prendre la main",
    )


def overview_height(p, stride, h):
    """Keep the pads fixed while a hold, warning or fractional cue changes."""
    height = h * 0.336
    # At small scales a 10-pixel font may still require 13 pixels per line.
    # Two identifiers, the absolute slot plus its lock, and the Temp time
    # must all fit. Reserve their largest layout even on an idle strip.
    width = stride - 5
    size = 11 if p.face(11, True).measure("9999.999") <= width else 10 / p.scale
    regular, bold = p.face(size), p.face(size, True)
    line = max(regular.metrics("linespace"), bold.metrics("linespace"))
    if height >= 7 * line + 6:
        return height
    digits = "0123456789"
    row = max(bold.measure(d) for d in digits)
    fraction = int(7 * row + bold.measure(".") > width)
    marker = max(bold.measure("!"), bold.measure("L"))
    separate = int(5 * max(regular.measure(d) for d in digits) + marker > width)
    needed = (4 + 2 * fraction + separate) * line + 6
    return max(height, needed)


def draw_playbacks(p, ctl, box):
    x, y, r, b = box
    s = p.scale
    w = r - x
    header = min(41 * s, (b - y) * 0.19)
    title(p, ctl, (x, y, r, y + header))
    y += header
    h = b - y
    p.box(x, y, r, b, BLACK)
    bank = ctl.bank
    if not bank or bank.wing != ctl.wanted():
        p.txt((x + r) / 2, (y + b) / 2, "Reading playbacks…", DIM, 14, width=w - 8)
        return
    if h < 322 * s or w < 771 * s:
        # Keep assignments available. Never squeeze live pads together.
        for i, strip in enumerate(bank.strips):
            slot = bank.first_slot + i
            a = x + i % 5 * w / 5
            t = y + i // 5 * h / 3
            name = strip.name or strip.target if strip else "–"
            if strip and strip.pulse == "TEMP":
                name = f"Temp {strip.pulse_left} ms · {name}"
            number = executor_number(bank.page, slot)
            tip = f"Executor {number} · {strip.target} · {name}" if strip else str(number)
            profile = ctl.editor.read_profile(slot, strip)
            if profile and (profile.stale or profile.locked):
                number = str(number) + ("  !" if profile.stale else "  L")
                tip += " · " + ("Autre cible" if profile.stale else "Verrouillé")
            # Paint.button ne limite pas les légendes multilignes.
            text = p.fit(name, w / 5 - 10, p.face(12))
            p.button((a, t, a + w / 5, t + h / 3), f"exec:assign:{slot}",
                     f"{number}\n{text}", size=12, tip=tip)
        return
    gap = min(22 * s, w * 0.0165)
    stride = (w - 2 * gap) / 15
    shelf = overview_height(p, stride, h)
    board = h - shelf
    wheel = board * 0.148
    step = board * 0.104
    for group in range(3):
        start = x + group * (5 * stride + gap)
        end = start + 5 * stride
        p.bevel(start, y + shelf, end, b, "#141419", 4, "#252529")
    for i, strip in enumerate(bank.strips):
        slot = bank.first_slot + i
        a = x + i * stride + (i // 5) * gap
        z = a + stride
        hue = RIBBONS[(strip.sequence - 1) % len(RIBBONS)] if strip else DIM
        drag = ctl.drag if ctl.drag and ctl.drag.slot == slot else None
        value = (
            drag.point
            if drag and drag.point is not None and not drag.pending_pickup
            else strip.fader if strip else None
        )
        t = y + shelf
        profile = ctl.editor.read_profile(slot, strip)
        actions = profile.roles if profile else ("",) * 4
        marker = ("!" if profile.stale else "L" if profile.locked else "") if profile else ""
        overview(p, ctl, slot, strip, hue, (a, y, z, t), marker)
        dial(p, ctl, slot, strip, (a, t, z, t + wheel))
        t += wheel
        pad(p, ctl, slot, strip, (a, t, z, t + step), 400, actions[0], LABELS[actions[0]])
        t += step
        dial(p, ctl, slot, strip, (a, t, z, t + wheel), value)
        t += wheel
        pad(p, ctl, slot, strip, (a, t, z, t + step), 300, actions[1], LABELS[actions[1]])
        t += step
        fader(p, ctl, slot, strip, hue, (a, t, z, b - 2 * step), value, drag)
        pad(p, ctl, slot, strip, (a, b - 2 * step, z, b - step), 200, actions[2], LABELS[actions[2]])
        pad(p, ctl, slot, strip, (a, b - step, z, b), 100, actions[3], LABELS[actions[3]])
        if ctl.editor.marking:
            high = shelf / 4
            for j, row in enumerate((400, 300, 200, 100)):
                ext = executor_number(bank.page, slot, row)
                t0 = y + j * high
                t1 = (
                    y + shelf + j * (wheel + step)
                    if j < 2
                    else b - 2 * step - (board - 2 * wheel - 4 * step) if j == 2 else b - step
                )
                t2 = t1 + wheel + step if j < 2 else b - step if j == 2 else b
                tip = f"Assign · Executor {ext}"
                p.region(f"exec:choose{row}:{slot}", (a, t0, z, t0 + high), tip)
                p.region(f"exec:choose{row}:{slot}", (a, t1, z, t2), tip)
                p.line(a + 4, t2 - 2, z - 4, t2 - 2, color=YELLOW)


def preset_playbacks(p, ctl, box):
    """Two groups of five, using the same roles, tickets and contacts as the playback view."""
    x, y, r, b = box
    v = ctl.v
    ctl._pixels = v.canvas.winfo_width(), v.canvas.winfo_height()
    ctl._pending_draw = False
    if ctl.editor.book is None and not ctl.editor.error and not ctl.editor.reload_pending:
        ctl.editor.load()
    p.box(x,y,r,b,BLACK)
    bank = ctl.bank
    if not bank or not bank.wing or bank.wing != ctl.wanted():
        p.button(box,"rail:Playbacks","Playbacks  ·  …", fg=SOFT, bg=OFF)
        return
    gap = min(14*p.scale, (r-x)*.027)
    step = (b-y)/4
    menu = min(77*p.scale, (r-x)*.132)
    stride = (r-x-gap-menu)/10
    ready = ctl.allowed() and not ctl.editor.marking
    for i, strip in enumerate(bank.strips[:10]):
        slot = bank.first_slot+i
        a = x+i*stride + (gap if i >= 5 else 0)
        z = a+stride
        profile = ctl.editor.read_profile(slot, strip)
        actions = profile.roles if profile and not profile.stale and ready else ("",)*4
        for j, row in enumerate((400,300,200,100)):
            top = y+j*step
            rect = (a,top,z,top+step)
            op = actions[j]
            pad(p,ctl,slot,strip,rect,row,op,LABELS[op])
            if not op:
                if step < p.face(10).metrics("linespace")+p.face(12,True).metrics("linespace")+6:
                    p.txt(a+3,top+2,executor_number(bank.page,slot,row),QUIET,10,"nw",width=stride-6)
                if strip and j==2:
                    p.txt((a+z)*.5,top+step*.69,strip.name or strip.target,SOFT,10,width=stride-5)
                if ready:
                    p.region(f"exec:assign:{slot}",rect,"Assign  ·  "+str(executor_number(bank.page,slot,row)))
            elif j==2 and strip and step >= 34:
                ink = RIBBONS[(strip.sequence-1)%len(RIBBONS)]
                p.line(a+2,top+2,z-3,top+2,color=ink,w=2)
                if strip.fader:
                    p.line(a+2,top+step-3,a+2+(stride-5)*strip.fader/65535,top+step-3,
                           color=YELLOW if strip.active else ink,w=2)
    a = r-menu
    for j, (code,label,tip) in enumerate((
        ("exec:page:-1","◀","Page précédente"),
        ("rail:Playbacks",f"Page\n{bank.page}","Voir les quinze exécuteurs et les faders"),
        ("rail:Playbacks","Wing\n"+str(bank.wing),"Ouvrir Playbacks pour changer d’aile"),
        ("exec:page:1","▶","Page suivante"),
    )):
        p.button((a,y+j*step,r,y+(j+1)*step), code if ready or j in (1,2) else "blank",
                 label,size=11,bg=BAR,fg=YELLOW if j==1 else SOFT,tip=tip)
