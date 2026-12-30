"""Fixture Sheet compacte. Une fiche ne lit que la couche affichée dans le titre."""

if __package__:
    from . import surface_panels as panels
    from .surface_data import ATTRS, FIXTURES
    from .surface_layer_view import wire_layer
    from .surface_sheet import LABELS, CUE_MODES, HIGHLIGHTS, PROGRAM_TIMES
    from .surface_paint import BLACK, LINE, SELECT, SOFT, WHITE, DIM, YELLOW, RED, PURPLE
else:
    import surface_panels as panels
    from surface_data import ATTRS, FIXTURES
    from surface_layer_view import wire_layer
    from surface_sheet import LABELS, CUE_MODES, HIGHLIGHTS, PROGRAM_TIMES
    from surface_paint import BLACK, LINE, SELECT, SOFT, WHITE, DIM, YELLOW, RED, PURPLE


CAP = "#39393b"
FACE = "#000000"
EDGE = "#272727"
ABS = ("OUTPUT", "ABSOLUTE", "LIVEABS", "CUEABS")
LEVELS = (*ABS, "RELATIVE", "LIVEREL", "CUEREL")


def _sheet(v):
    return getattr(v, "dimmer", v.sheet)


def _header(p, v, box, page, count):
    x, y, r, b = box
    sheet, s = _sheet(v), p.scale
    w, h = (r - x) / s, b - y
    wide = w >= 525
    compact = w < 390
    p.box(x, y, r, b, CAP)
    buttons = [
        (
            "sheet:selection",
            "Select" if compact else "Filter",
            "Only" if compact else "Selection",
            49 if compact else 81,
            sheet.selection_only,
            "Limiter la page à la sélection",
        ),
        (
            "sheet:programmer",
            "Prog",
            "Only",
            46 if compact else 64,
            sheet.active_only,
            "Projecteurs avec valeurs actives dans le programmeur",
        ),
    ]
    if w >= 795:
        buttons.append(("bar:timing", "Cue", "Parts", 68, False, "Ouvrir les parties de cue"))
    if w >= 645:
        buttons.append(("universe", "Universe", str(v.universe), 82, False, "Changer d’univers"))
    if w >= 475 and sheet.layer in LEVELS:
        buttons.append(("fixture:unit", "Readout", f"<{v.unit}>", 91, False, "Changer les unités"))
    if w >= 740:
        step = v.audition.state.step if v.audition.current() else None
        buttons.append(
            (
                "bar:steps",
                "Step",
                str(step or "Auto") if step is not None else "…",
                66,
                bool(step),
                "Ouvrir les pas du programmeur",
            )
        )
    for key, label, value, width, active, tip in reversed(buttons):
        a = r - width * s
        p.bevel(a + 1, y + 1, r - 1, b - 1, SELECT if active else "#29292b", 4)
        if key.startswith("sheet:"):
            p.box(r - 9 * s, y + 3 * s, r - 4 * s, y + 7 * s, YELLOW if active else BLACK)
        small = h < 36 * s
        p.txt((a + r) / 2, y + h * 0.27, label, SOFT, 10 if small else 12, width=r - a - 7 * s)
        p.txt(
            (a + r) / 2,
            y + h * 0.71,
            value,
            YELLOW if active else WHITE,
            11 if small else 14,
            width=r - a - 5 * s,
        )
        p.region(key.replace("sheet:", sheet.prefix), (a, y, r, b), tip)
        r = a

    mid = (y + b) / 2
    left = x + 7 * s
    if not compact:
        p.icon("logo", left + 13 * s, mid, 25 * s if wide else 20 * s, YELLOW)
        left += 33 * s
    if w >= 320:
        p.icon("lamp", left + 13 * s, mid, min(h * 0.76, 28 * s), WHITE)
        left += 33 * s
    title = "Fixture: " + LABELS[sheet.layer]
    if page and page.blind:
        title += "   BLIND"
    if sheet.layer in CUE_MODES and page:
        title += f"  {page.sequence}:" + str(page.active or "–")
    if page and w >= 890:
        info = f"{page.start+1}–{min(page.total,page.start+count)} / {page.total}" if page.total else "0"
        p.txt(r - 12 * s, mid, info, SOFT, 12, "e", width=110 * s)
        r -= 128 * s
    size = 20 if wide else 14
    while size > 11 and p.face(size, True).measure(title) > r - left - 5 * s:
        size -= 1
    p.txt(left, mid, title, WHITE, size, "w", True, width=r - left - 5 * s)
    p.region("rail:Patch", (x, y, r, b), "Patch · " + title)


def _scroll(p, box, page, count):
    x, y, r, b = box
    s = p.scale
    size = min(r - x, (b - y) / 4)
    top, end = y + size, b - size
    p.box(x, y, r, b, "#19191b")
    total = page.total if page else 0
    offset = page.start if page else 0
    previous = offset > 0
    following = offset + count < total
    shown = min(count, total - offset) if total else count
    span = min(end - top, max(16 * s, (end - top) * shown / max(1, total)))
    pos = top + (end - top - span) * min(1, offset / max(1, total - shown))
    p.rounded(x + 3, pos + 1, r - 3, pos + span - 1, "#747478" if previous or following else "#303033", 5)
    if previous and pos > top:
        p.region("fixture:prev", (x, top, r, pos), "Page précédente")
    if following and pos + span < end:
        p.region("fixture:next", (x, pos + span, r, end), "Page suivante")
    for yy, enabled, key, arrow, tip in (
        (y, previous, "fixture:prev", "▲", "Page précédente"),
        (end, following, "fixture:next", "▼", "Page suivante"),
    ):
        p.button(
            (x, yy, r, yy + size),
            key if enabled else "",
            arrow,
            fg=WHITE if enabled else DIM,
            tip=tip,
            size=11,
        )


def _layer(sheet, page):
    """LayerFeed.current() contrôle le processus et la durée. Vérifier aussi la page DIM."""
    data = sheet.detail.current()
    cue = page.active if sheet.layer in CUE_MODES else 0
    if (
        not data
        or data.layer != wire_layer(sheet.layer)
        or data.page != 0
        or data.attrs != ATTRS
        or data.revision != page.revision
        or data.universe != page.universe
        or data.start != page.start
        or data.total != page.total
        or data.blind != page.blind
        or data.sequence != page.sequence
        or data.cue != cue
        or len(data.rows) != len(page.fixtures)
        or any((fx.id, fx.address) != (row.id, row.address) for fx, row in zip(page.fixtures, data.rows))
    ):
        return None
    return {row.id: row for row in data.rows}


def _readout(v, fx, row):
    """Niveau, aperçu de couleur, détail. Une case absente est distincte d’un zéro."""
    layer = _sheet(v).layer
    cell = row.values[0] if row else None
    if layer == "OUTPUT":
        value = fx.values[0]
        color = panels.colour(fx) if value is not None else None
        detail = "DIM virtuel" if fx.virtual else "DIM"
    elif not cell:
        return "—", None, "Aucune valeur DIM sur cette couche"
    elif cell.source == "LIMIT":
        return "?", None, "Limite de calcul · consulter le suivi"
    else:
        value, color = cell.value, None
        detail = cell.source
        if cell.sequence is not None:
            detail = f"{cell.sequence}:{cell.origin} · {cell.mode} P{cell.priority}"
            if cell.releasing:
                detail += " · sortie en cours"
        elif cell.slots:
            detail = "DMX  " + "  ·  ".join(
                f"{v.universe}.{slot:03d} = {octet}" for slot, octet in zip(cell.slots, cell.octets)
            )
        elif cell.origin is not None:
            detail = f"{v.data.sequence}:{cell.origin} · Part {cell.part} · {cell.provenance or cell.source}"
        if cell.active is False:
            detail += " · désactivé"
        if cell.slopes:
            return cell.text, None, f"{detail} · {cell.slopes.summary(cell.slope_count)}"
        if cell.widths:
            return cell.text, None, f"{detail} · {cell.widths.overview()}"
        if cell.velocity:
            label = (cell.velocity.readout("Measure") if layer in ("MEASURE", "MEASUREREL")
                     else cell.velocity.readout("Hz") + " Hz")
            return label, None, f"{detail} · {cell.velocity.detail()}"
        if layer not in LEVELS or type(value) is not int:
            return cell.text, None, f"{detail} · {cell.text}"
        if layer in ABS:
            rgb = row.values[3:6]
            if all(c and type(c.value) is int for c in rgb):
                color = "#%02x%02x%02x" % tuple(c.value * value * 255 // (65535**2) for c in rgb)
            else:
                # Luminance du DIM seul. Ne jamais compléter le programmeur avec la sortie.
                color = "#" + f"{value*255//65535:02x}" * 3
    if value is None:
        return "—", None, "Sans dimmer"
    label = ("−" if value < 0 else "") + panels.readout(abs(value), v.unit)
    if layer in ABS and value == 0:
        label = "closed"
    return label, color, f"{detail} · {value}"


def _fit(p, text, size, width):
    while size > 10 and p.face(size).measure(text) > width:
        size -= 1
    return size


def _card(p, v, box, fx, row, group):
    sheet, s = _sheet(v), p.scale
    x, y, r, b = box
    center = (x + r) / 2
    h = (b - y) / s
    selected = bool(fx.rank)
    ink = YELLOW if selected else WHITE
    p.rounded(x, y, r, b, FACE, 6 * s, YELLOW if selected else EDGE, 2 if selected else 1)
    if any(mark & 5 for mark in fx.cells):
        p.line(
            x + 6 * s,
            y + 2 * s,
            x + 17 * s,
            y + 2 * s,
            color=RED if any(mark & 1 for mark in fx.cells) else PURPLE,
            w=2,
        )
    fid = str(fx.id)
    width = r - x - 8 * s
    small = h < 108
    size = _fit(p, fid, 14 if small else 17, width)
    p.txt(x + 4 * s, y + (11 if small else 15) * s, fid, ink, size, "w", width=width)
    compact_grid = sheet.layer == "GRIDPOS" and h < 93
    if not compact_grid:
        p.txt(center, y + (26 if small else 37) * s, "Fixture", WHITE, 10 if small else 12, width=width)
    top = y + (20 if compact_grid else 34 if small else 49) * s
    bounds = (x, top, r, b)
    if sheet.layer == "GRIDPOS":
        coords = row.grid
        if coords:
            for i, (axis, value) in enumerate(zip("XYZ", coords)):
                label = f"{axis} {value}"
                p.txt(
                    center,
                    top + (i + 0.5) * (b - top) / 3,
                    label,
                    ink,
                    _fit(p, label, 12, width),
                    width=width,
                )
            detail = "  ".join(f"{a} {n}" for a, n in zip("XYZ", coords))
        else:
            p.txt(center, (top + b) / 2, "—", DIM, 14, width=width)
            detail = "Hors sélection"
    else:
        cell = row.values[0] if row else None
        label, color, detail = _readout(v, fx, row)
        square = min(38 * s, r - x - 12 * s, (b - top) * 0.53)
        cy = top + (b - top) * 0.30
        p.box(
            center - square / 2,
            cy - square / 2,
            center + square / 2,
            cy + square / 2,
            color or "#141415",
            "#858589" if color else LINE,
        )
        if color is None:
            if cell is None or cell.source == "LIMIT":
                q = square / 2 - 3 * s
                p.line(center - q, cy + q, center + q, cy - q, color=LINE)
            else:
                symbol = {
                    "FADE": "ms",
                    "DELAY": "ms",
                    "PFADE": "ms",
                    "PDELAY": "ms",
                    "DMX": str(8 * len(cell.octets)),
                    "RELATIVE": "±",
                    "CUEREL": "±",
                    "LIVEREL": "±",
                }.get(sheet.layer, "∿")
                p.txt(center, cy, symbol, SOFT, 11, width=square - 2)
        if cell and sheet.layer in PROGRAM_TIMES:
            ink = HIGHLIGHTS[sheet.layer] if cell.active else "#c3d5f1"
        elif cell and cell.active is False and not selected:
            ink = "#afc4ec"
        size = _fit(p, label, 12 if small else 14, width)
        p.txt(center, top + (b - top) * 0.75, label, YELLOW if label == "?" else ink, size, width=width)
        if h >= 135 and cell and cell.sequence:
            p.txt(center, b - 10 * s, f"{cell.sequence}:{cell.origin}", SOFT, 10, width=width)
        if fx.values[0] is not None:
            sheet.cells.append((bounds, fx.id, "DIM", cell))
    sheet.tips.append((bounds, f"Fixture {fx.id} · {LABELS[sheet.layer]} · {detail}"))
    sheet.region(p, fx, box, group)


def draw(p, v, box):
    """Utilise l’état de FixtureSheet, sans changer sa couche ni envoyer de commande."""
    x, y, r, b = box
    w, h = r - x, b - y
    p.box(*box, FACE)
    if w < 225 or h < 125:
        if w >= 68 and h >= 28:
            p.txt((x + r) / 2, (y + b) / 2, "Fixture: " + LABELS[_sheet(v).layer], WHITE, 12, width=w - 6)
        return
    previous = p.scale
    p.scale = min(max(0.92, previous), w / 265, h / 140)
    try:
        _draw(p, v, box)
    finally:
        p.scale = previous


def _draw(p, v, box):
    x, y, r, b = box
    sheet, s = _sheet(v), p.scale
    height = (b - y) / s
    head = (50 if height >= 320 else 39 if height >= 200 else 29) * s
    strip = (34 if height >= 260 else 28 if height >= 180 else 23) * s
    right = r - 23 * s
    bottom, top = b - strip, y + head
    extension = getattr(v, "extension", None)
    # Reserve one full u32 duration. Stable width avoids changing the visible
    # fixtures or refetching pages as a programmed duration gains a digit.
    pitch, card = 66, 70 * s
    if sheet.layer in ("ACCEL","DECEL","ACCELREL","DECELREL"):
        card = max(p.face(10).measure(line) for line in ("P-100/P-100", "F-100/F-100", "Off/Off", "P-100 +2*")) + 12 * s
        pitch = card / s + 12
    if sheet.layer in PROGRAM_TIMES:
        card = p.face(10).measure("4294967295 ms") + 10 * s
        pitch = card / s + 12
    cols = max(1, min(32 if extension else FIXTURES, int(((right - x) / s - 8) / pitch)))
    space = (bottom - top) / s
    rows = min(4, int(space / 160)) if space >= 480 else 2 if space >= 204 else 1
    capacity = min(64 if extension else FIXTURES, cols * rows)
    if extension:
        v.extent = max(v.extent, capacity)
    page = v.data if v.live else None
    extra = extension.fixtures() if extension and capacity > FIXTURES else ()
    # While a new page is read, avoid skipping over any fixtures with the page arrows.
    actual = (
        min(capacity, FIXTURES + len(extra))
        if page and page.total - page.start > FIXTURES + len(extra)
        else capacity
    )
    v.visible = min(v.visible, actual)
    _header(p, v, (x, y, r, top), page, actual)
    sheet.layers(p, (x, bottom, r, b - 1))
    _scroll(p, (right, top, r, bottom), page, actual)
    message = ""
    details = {}
    fixtures = (page.fixtures + extra)[:capacity] if page else ()
    if not fixtures:
        message = "Aucun projecteur dans cet univers" if page else v.warning or "Attente du moteur"
    else:
        if sheet.selection_only:
            fixtures = tuple(f for f in fixtures if f.rank)
        if sheet.active_only:
            fixtures = tuple(f for f in fixtures if any(k & 5 for k in f.cells))
        if not fixtures:
            message = "Aucun projecteur sur cette page avec ces filtres"
        elif sheet.layer != "OUTPUT":
            details = _layer(sheet, page)
            if details is None:
                message = sheet.detail.note or "Lecture de la couche…"
            elif extra:
                more = extension.rows()
                if len(extra) == len(more):
                    details.update((row.id, row) for row in more)
                else:
                    fixtures = tuple(f for f in fixtures if f.id in details)
    if message:
        p.txt((x + right) / 2, (top + bottom) / 2, message, SOFT, 14, width=right - x - 12)
        return

    dx, dy = (right - x - 8 * s) / cols, (bottom - top - 8 * s) / rows
    width = min(card, dx - 12 * s)
    card_h = min(152 * s, dy - (12 if dy >= 125 * s else 6) * s)
    group = []
    for n, fx in enumerate(fixtures):
        cx = x + 4 * s + (n % cols + 0.5) * dx
        cy = top + 4 * s + (n // cols + 0.5) * dy
        area = (cx - width / 2, cy - card_h / 2, cx + width / 2, cy + card_h / 2)
        _card(p, v, area, fx, details.get(fx.id), group)
    sheet.ranges.append(tuple(group))
    if actual < capacity and extension and extension.note and len(group) <= cols * (rows - 1):
        p.txt((x + right) / 2, bottom - 17 * s, extension.note, SOFT, 13, width=right - x - 9 * s)
