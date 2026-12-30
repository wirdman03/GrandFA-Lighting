"""Number pad and review inside the existing Sequence Sheet bounds."""

from math import floor

if __package__:
    from .surface_paint import BLACK, WHITE, SOFT, YELLOW, ORANGE, GREEN, KEY, DIM, SELECT
    from .surface_renumber import FIELDS, PREFIX
    from . import surface_numeric_pad as pad
    from .surface_sheet import RULER, VALUE
else:
    from surface_paint import BLACK, WHITE, SOFT, YELLOW, ORANGE, GREEN, KEY, DIM, SELECT
    from surface_renumber import FIELDS, PREFIX
    import surface_numeric_pad as pad
    from surface_sheet import RULER, VALUE

TITLE, ACCEPT = pad.TITLE, pad.ACCEPT


def _key(a, *args, **kwargs):
    pad.button(a, PREFIX, *args, **kwargs)


def draw(panel, first_pane):
    ren = panel.c.renumber
    if ren.plan and not ren.query:
        if ren.reviewing:
            _macros(panel, ren, first_pane)
        else:
            _review(panel, ren, first_pane)
    else:
        _pad(panel, ren)


def _pad(a, ren):
    p, e = a.p, ren.entry
    scale = min(max(1, p.scale), a.w / 480, a.h / 389)
    w, h = min(a.w, max(320, round(480 * scale))), min(a.h, round(389 * scale))
    x, y = a.x + (a.w - w) // 2, a.y + (a.h - h) // 2
    r, b = x + w, y + h
    head = max(14, round(48 * scale))
    value = max(14, round(31 * scale))
    tab = max(13, round(28 * scale)) if ren.expanded else 0
    font = max(10, round(18 * scale))
    p.box(x, y, r, b, BLACK)
    p.box(x, y, r, y + head, TITLE)
    side = max(25, head)
    _key(
        a,
        (x, y, x + side, y + head),
        "fields",
        "▴" if ren.expanded else "▾",
        font + 3,
        TITLE,
        BLACK,
        "De, À, Nouveau et Pas",
    )
    _key(a, (r - side, y, r, y + head), "close", "×", font + 6, TITLE, BLACK, "Annuler")
    title = "Edit Cue Number"
    if w >= 450:
        title += "   [0.001 … 9999.999 · entiers à 65535]"
    else:
        title += f"   S{ren.c.seq}"
    if ren.query:
        title = "Lecture des macros…" if ren.plan else "Lecture de l’aperçu…"
    elif e.error:
        title = e.error
        p.box(x + side, y, r - side, y + head, "#5d3018")
        p.region(PREFIX + "note", (x + side, y, r - side, y + head), e.error)
    a.txt((x + side, y, r - side, y + head), title, ORANGE if e.error else BLACK, size=font)
    y += head
    if tab:
        for i, name in enumerate(FIELDS):
            box = x + w * i / 4, y, x + w * (i + 1) / 4, y + tab
            selected = e.field == i
            caption = name if w < 432 else name + "  " + (e.values[i] or "—")
            _key(
                a,
                box,
                f"field:{i}",
                caption,
                font - 2,
                SELECT if selected else KEY,
                YELLOW if selected else WHITE,
                f"{name}   {e.values[i]}",
            )
        y += tab
    pad.input_bar(
        p, (x, y, r, y + value), e.text, e.cursor, e.fresh, font, FIELDS[e.field] if ren.expanded else ""
    )
    y += value
    last = y + 4 * (b - y) / 5
    pad.digits(a, PREFIX, (x, y, r, last), font)
    pad.footer(
        a,
        PREFIX,
        (x, last, r, b),
        font,
        "please" if not ren.query else "",
        "Afficher toutes les destinations sans renuméroter",
        waiting=bool(ren.query),
    )


def _macros(a, ren, first_pane):
    """Only the explicit, ticket-bound review action can reveal Apply."""
    p, plan = a.p, ren.plan
    page, seq = plan.macros, plan.spec.sequence
    x, y, r, b, w, s = a.x, a.y, a.r, a.b, a.w, a.s
    cap = min(a.cap, max(19, a.h // 5))
    footer = min(a.bar + 8, max(21, a.h // 4))
    ruler = min(max(16, round(23 * s)), max(15, (a.h - cap - footer) // 2))
    top, end = y + cap + ruler, b - footer
    capacity = max(1, floor((end - top) / max(33, 40 * s)))
    ren.size = min(64 if first_pane else ren.size, capacity)
    first, total = ren.page, len(page.hits)
    stop = min(total, first + ren.size)
    height = min(50 * s, (end - top) / (stop - first))
    p.box(x, y, r, y + cap, ORANGE)
    right = r - min(46, cap + 5)
    _key(a, (right, y, r, y + cap), "close", "×", a.font + 6, ORANGE, BLACK, "Annuler")
    count = str(page.offset + total) + ("+" if page.following != "-" else "")
    title = f"Macros · S{seq} · {page.offset + first + 1}–{page.offset + stop}/{count}"
    a.txt((x, y, right, y + cap), title, BLACK, True)
    p.box(x, y + cap, r, top, RULER)
    note = "Les macros garderont ces adresses"
    if w > 480 * s:
        note += "   ·   Vérifier les cibles avant exécution"
    a.txt((x, y + cap, r, top), note, ORANGE, True)
    for i in range(first, stop):
        row = page.hits[i]
        t = top + (i - first) * height
        mid = t + height / 2
        address = f"{seq}:{row.cue}"
        op = row.verb + (" " + row.role if row.role else "")
        action = f"M{row.number} · étape {row.step} · {op} · {address}"
        minimum = p.face(10 / p.scale, True)
        if minimum.measure(action) > w - 12:
            short = (" de" if row.position == 1 else " vers") if row.role else ""
            action = f"M{row.number}·{row.step}  {row.verb}{short}  {address}"
        if minimum.measure(action) > w - 12:
            action = f"M{row.number}·{row.step}  {address}  {row.verb}"
        change = row.state + (f"   ·   Cue vers {row.moved_to}" if row.moved_to else "")
        identities = f"Identité {row.before or '—'} → {row.after or '—'}"
        hint = f"Macro {row.number}, étape {row.step}   ·   {op} {address}   ·   {change}   ·   {identities}"
        p.box(x, t, r, t + height - 1, VALUE if i % 2 else KEY)
        a.txt((x + 3, t, r - 3, mid), action, WHITE, True, True)
        if w >= 620 * s:
            change += "   ·   " + identities
        a.txt((x + 3, mid, r - 3, t + height), change, ORANGE, False, True)
        p.region(PREFIX + "row", (x, t, r, t + height), hint)
    side = min(54 * s, w * 0.14)
    pivot = x + w * 0.5
    for l, u, label, name, enabled in (
        (x, x + side, "‹", "prev", first > 0),
        (r - side, r, "›", "next", stop < total),
    ):
        _key(a, (l, end, u, b), name if enabled else "", label, a.font + 3, ink=WHITE if enabled else DIM)
    # Keep this button away from the position of Apply on the next screen.
    more = page.following != "-"
    _key(a, (x + side, end, pivot, b), plan.macro_key, "Suite" if more else "Voir cues", a.font,
         ORANGE, BLACK, "Poursuivre la revue sans modifier les scripts")
    _key(a, (pivot, end, r - side, b), "modify", "Modifier", a.font)


def _review(a, ren, first_pane):
    p, plan = a.p, ren.plan
    x, y, r, b = a.x, a.y, a.r, a.b
    w, s = a.w, a.s
    n = len(plan.pairs)
    cap = min(a.cap, max(19, a.h // 5))
    footer = min(a.bar + 8, max(21, a.h // 4))
    ruler = min(max(16, round(23 * s)), max(15, (a.h - cap - footer) // 2))
    top, end = y + cap + ruler, b - footer
    capacity = max(1, floor((end - top) / max(17, 25 * s)))
    ren.size = min(128 if first_pane else ren.size, capacity)
    first = ren.page
    stop = min(n, first + ren.size)
    step = min(max(20, 32 * s), (end - top) / (stop - first))
    p.box(x, y, r, y + cap, TITLE)
    right = r - min(46, cap + 5)
    _key(a, (right, y, r, y + cap), "close", "×", a.font + 6, TITLE, BLACK, "Annuler")
    displaced = "décalée" if plan.shifted == 1 else "décalées"
    caption = f"S{plan.spec.sequence}   {first+1}–{stop}/{n}   ·   {plan.shifted} {displaced}"
    hits = plan.macros.offset + len(plan.macros.hits) if plan.macros else 0
    if hits:
        caption = f"Macros · {hits} réf.   ·   " + caption
    elif w > 450 * s:
        caption = "Renumber   ·   " + caption
    a.txt((x, y, right, y + cap), caption, BLACK, True)
    widths = (0, 0.19, 0.38, 0.56, 0.74, 1) if w >= 530 * s else (0, 0.33, 0.66, 1)
    titles = ("Avant", "Après", "Zone", "Nom", "Identité")
    p.box(x, y + cap, r, top, RULER)
    for j, (left, edge) in enumerate(zip(widths, widths[1:])):
        a.txt((x + w * left, y + cap, x + w * edge, top), titles[j], SOFT, True)
    for row in range(first, stop):
        old, new = plan.pairs[row]
        displaced = row >= n - plan.shifted
        item = ren.sheet.row(old)
        source = "Décalée" if displaced else "Plage" if old != new else "Identique"
        labels = (str(old), str(new), source, item.name or "—", str(plan.identities[row]))
        t = top + (row - first) * step
        p.box(x, t, r, t + step - 1, VALUE if row % 2 else KEY)
        for j, (left, edge) in enumerate(zip(widths, widths[1:])):
            ink = ORANGE if displaced else GREEN if j == 1 and old != new else WHITE if j < 2 else SOFT
            a.txt((x + w * left, t, x + w * edge, t + step), labels[j], ink, j == 1)
        p.region(PREFIX + "row", (x, t, r, t + step), "   ·   ".join(labels))
    side = min(54 * s, w * 0.14)
    pivot = x + w * 0.5
    for l, u, label, name, enabled in (
        (x, x + side, "‹", "prev", first > 0),
        (r - side, r, "›", "next", stop < n),
    ):
        _key(a, (l, end, u, b), name if enabled else "", label, a.font + 3, ink=WHITE if enabled else DIM)
    _key(a, (x + side, end, pivot, b), "modify", "Modifier", a.font)
    _key(
        a,
        (pivot, end, r - side, b),
        f"apply:{plan.ticket}",
        "Appliquer",
        a.font,
        ACCEPT,
        tip="Renuméroter cette plage avec les décalages affichés · Contrôler les macros littérales",
    )
