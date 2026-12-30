"""Paint the insertion table, library browser, editable keypad and footprint preview."""
if __package__:
    from . import fixture_library as lib
    from .surface_paint import WHITE, YELLOW, CYAN, SOFT, RED, DIM, BLACK
else:
    import fixture_library as lib
    from surface_paint import WHITE, YELLOW, CYAN, SOFT, RED, DIM, BLACK

CAP, HEAD, FIELD, KEY, DOWN = "#9c9ca7", "#36363f", "#565663", "#27272e", "#565663"
EVEN, ODD, BLUE, GOLD = "#18181d", "#202026", "#11116d", "#f3cf49"
LABELS = {"name": "Name", "qty": "Quantity", "fid": "FID", "patch": "Patch 1"}


def header(p, box, title, info=""):
    x, y, r, b = box
    p.box(x, y, r, b, HEAD)
    p.box(x, y, x+3, b, YELLOW)
    mid = (b+y)/2
    right = r-10
    if info:
        p.txt(right, mid, info, YELLOW, 13, "e", True, width=(r-x)*.34)
        right -= min((r-x)*.34, p.face(13, True).measure(info)) + 15
    p.txt(x+10, mid, title, WHITE, 16, "w", True, width=right-x-12)


def key(p, box, name, title, on=False, *, size=14, fill=None, bold=False):
    x, y, r, b = box
    p.box(x+1, y+1, r-1, b-1, fill or (DOWN if on else KEY))
    if on:
        p.box(x+2, y+1, r-2, y+3, GOLD)
    p.txt((x+r)/2, (y+b)/2, title, YELLOW if on else WHITE if name else DIM, size,
          bold=on or bold, width=r-x-7)
    p.region(name, box, title)


def entry(v, x, y, r, b):
    v.entry.place(x=round(x), y=round(y), width=round(r-x), height=round(b-y))


def wrap(p, x, y, width, text, color=SOFT, size=13, limit=2):
    font = p.face(size)
    words = text.split()
    for line in range(limit):
        if not words:
            return
        n = 1
        if line == limit-1:
            n = len(words)
        else:
            while n < len(words) and font.measure(" ".join(words[:n+1])) <= width:
                n += 1
        p.txt(x, y + (size+4)*line, " ".join(words[:n]), color, size, "w", width=width)
        del words[:n]


def form(v, x, y, r, b, step):
    p = v.paint
    split = x + min(102, (r-x)*.36)
    small = r-x < 264
    p.box(x, y, r, b, "#080809")
    values = [("filter", "Fixture Type", v.mode.model if v.mode else "Select fixture type")]
    values.extend((k, label, v.vars[k].get()) for k, label in LABELS.items()
                  if k != "patch" or v.mode)
    for k, label, text in values:
        active = v.field == k
        p.box(x, y+1, split-1, y+step-1, "#3b3b43" if not active else "#696974")
        p.txt(x+6, y + step/2, label, WHITE, 12 if small else 14, "w", width=split-x-9)
        p.box(split+1, y+1, r-1, y+step-1, FIELD if active else KEY)
        if active:
            p.box(split+1, y+1, r-2, y+step-2, "", GOLD, 1)
        if k == "filter" and v.mode:
            for pos, t in ((.30, text), (.73, v.mode.mode)):
                p.txt(split + 6, y+step*pos, t, WHITE if pos < .5 else SOFT, 12, "w", width=r-split-10)
        else:
            p.txt(split+6, y + step/2, text or "–", WHITE, 12 if small else 14, "w",
                  bold=k == "fid", width=r-split-10)
        if k == "filter" or v.mode:
            p.region("field:"+k, (x, y, r, y+step))
        y += step
    if v.mode:
        enabled = v.field != "filter" and v.plan and v.job.valid()
        key(p, (x, y+3, r, y+4+step), "apply" if enabled else "", "Apply", bool(enabled), size=16)
        y += step+13
        if v.field != "filter" and v.error:
            wrap(p, x+6, y+8, r-x-12, v.error, RED if v.job.error or v.job.ready() else SOFT, 13, 4)
        elif v.field != "filter" and v.plan:
            last = v.plan.rows[-1]
            p.txt(x+5, y+10, f"FID   {v.plan.rows[0].ident} – {last.ident}", WHITE, 13, "w", True, width=r-x-9)
            p.txt(x+5, y+31, f"Fin DMX   {last.universe}.{last.end:03d}", SOFT, 13, "w", width=r-x-9)
    if not v.mode and b-y >= 114:
        p.txt(x+7, y+26, "DMX Mode", YELLOW, 14, "w", True)
        wrap(p, x+7, y+51, r-x-15, "Choisis le même mode et le même nombre de canaux que sur le projecteur.",
             SOFT, 13, 4)
    if b-y >= 49 and v.field != "filter" and v.mode:
        key(p, (x, b-38, r, b), "field:filter", "Change Fixture Type", size=13)


def grid(p, x, y, r, b, cols, rows, first, selected, *, library=False, folded=(), brands=(), counts=None):
    width = r-x
    compact = width < 666
    font = 12 if compact else 14
    bounds = [x]
    for _, weight in cols:
        bounds.append(bounds[-1] + weight * width / 100)
    for i, (name, _) in enumerate(cols):
        a, end = bounds[i:i+2]
        p.box(a, y, end-1, y+26, HEAD)
        p.txt(a+5, y+13, name, WHITE, font, "w", True, width=end-a-8)
    y += 27
    n = max(1, int((b-y)/(25 if compact else 29)))
    dy = (b-y)/n
    for pos, row in enumerate(rows[first:first+n], first):
        focus = selected == pos
        base = BLUE if focus else ODD if pos%2 else EVEN
        top = y+(pos-first)*dy
        mid = top+dy/2
        ink = WHITE if focus or not library or row.token else DIM
        if library:
            repeated = pos > first and rows[pos-1].key == row.key
            following = pos+1 < len(rows) and rows[pos+1].key == row.key
            make, model, mode = row.fields
            closed = make in brands
            group_count,mode_count=(counts or {}).get(make,(1,1))
            if pos > first and rows[pos-1].manufacturer == make:
                make = ""
            values = [make, "" if repeated else model, mode, row.span or "–"]
            if len(cols) > 4:
                values.append(row.source if row.token else "Indisponible")
            if closed:
                values = [make, f"{group_count} modèle" + ("s" if group_count>1 else ""),
                          f"{mode_count} mode" + ("s" if mode_count>1 else ""), "", ""]
                ink=WHITE
                p.region(f"manufacturer:{pos}", (x, top, r, top+dy))
            else:
                p.region(f"row:{pos}", (x, top, r, top+dy))
        else:
            values = (row.ident, row.name, f"{row.universe}.{row.start:03d}", f"{row.universe}.{row.end:03d}",
                      row.end-row.start+1)
        for i, value in enumerate(values[:len(cols)]):
            a, end = bounds[i:i+2]
            p.box(a, top, end-1, top+dy-1, base)
            left = a+6
            if library and i == 0:
                left += 17
                if make and (closed or mode_count>1):
                    p.txt(a+11, mid, "▸" if closed else "▾", GOLD if closed else SOFT, 15)
                    if not closed:
                        p.region(f"manufacturer:{pos}", (a, top, a+22, top+dy))
            if library and i == 1 and not closed:
                left += 17
                if not repeated and (following or row.key in folded):
                    p.txt(a+11, mid, "▸" if row.key in folded else "▾", SOFT, 15)
                    p.region(f"fold:{pos}", (a, top, a+22, top+dy))
            color = ink if library or i != 2 else CYAN
            p.txt(left, mid, value, color, font, "w", width=end-left-3)
        if focus:
            p.box(x+1, top, r-2, top+dy-1, "", GOLD, 1)
    return n


def arrows(p, x, y, r, b, total, first, n):
    if total <= n:
        return
    t = min(34, (b-y)*.23)
    key(p, (x, y, r, y+t), "prev" if first else "", "▴", size=17)
    key(p, (x, b-t, r, b), "next" if first+n < total else "", "▾", size=17)
    p.box(x+2, y+t, r-2, b-t, HEAD)
    track = b-y-2*t
    thumb = max(12, track*n/total)
    start = y+t + (track-thumb) * min(1, first/(total-n))
    p.box(x+2, start, r-2, start+thumb, CAP)


def tabs(v, box, items):
    x, y, r, b = box
    total = sum(i[3] for i in items)
    for name, label, on, width in items:
        end = x + (r-box[0])*width/total
        key(v.paint, (x, y, end, b), name, label, on, size=13 if end-x < 120 else 15)
        x = end


def chooser(v, x, y, r, b, step):
    p, w = v.paint, r-x
    header(p, (x, y, r, y+step-2), "Select DMX Mode to use", "Show" if v.current else "Library")
    y += step
    top = [("show", "In current show", v.current, 150), ("library", "Library", not v.current, 115)]
    if not v.picker:
        if not v.current and hasattr(v, "catalog"):
            top.append(("ofl", "OFL…" if not v.catalog.pending else "OFL ···", v.catalog.options.value.auto, 82))
        top += [("import", "Import GDTF…", False, 154)]
        if hasattr(v.desk, "open_rdm"):
            top.append(("rdm", "RDM", False, 90))
    tabs(v, (x, y, r, y+step), top)
    y += step
    tabs(v, (x, y, r, y+step-2), [*(("toggle:"+f, f, f in v.fields, 85) for f in lib.FILTERS),
                                   ("toggle:available", "Available", v.available, 108)])
    y += step
    p.box(x+1, y, x+65, y+step-2, HEAD)
    p.txt(x+32, y+step/2, "Filter", WHITE, 14, bold=True)
    entry(v, x+67, y, r-134, y+step-3)
    key(p, (r-133, y-1, r-79, y+step-1), "keyboard", "⌨", v.keyboard, size=19)
    key(p, (r-79, y-1, r, y+step-1), "type:Clear", "Clear", size=14)
    y += step+2
    floor = b-max(80, step*2.15)
    if v.keyboard:
        floor = min(floor, b-min((b-y)*.76, 214))
    cols = (("Manufacturer", 21), ("Name", 33), ("Mode", 23), ("DMX", 8), ("Source", 15)) if w > 720 else (
            ("Manuf.", 21), ("Name", 38), ("Mode", 29), ("DMX", 12))
    if v.visible:
        v.lines = max(1, int((floor-y-27)/(25 if w-27 < 666 else 29)))
        v.first = max(0, min(v.first, len(v.visible)-v.lines))
        v.lines = grid(p, x, y, r-27, floor, cols, v.visible, v.first, v.index, library=True,
                       folded=v.fold, brands=v.brands, counts=v.counts)
        arrows(p, r-27, y, r, floor, len(v.visible), v.first, v.lines)
    else:
        note = ("Aucun type dans ce spectacle. Ouvre Library." if v.current and not v.models
                else "Aucun résultat. Change le filtre ou importe un fichier GDTF.")
        p.txt((x+r)/2, (y+floor)/2, note, SOFT, 14, width=w-20)
    if v.keyboard:
        keyboard(v, x, floor, r, b)
        return
    m = v.chosen
    footer = b-step
    p.box(x, floor, r, footer, "#15151a")
    if m:
        text = f"{m.manufacturer}   /   {m.model}   /   {m.mode}   ·   {m.span} ch"
        p.txt(x+8, floor+12, text, WHITE if m.token else RED, 13, "w", True, width=w-16)
        detail = lib.warning() or m.note or "   ".join(f"{i} {name}" for i, name in enumerate(m.channels, 1))
        p.txt(x+8, floor+31, detail, SOFT if m.token else RED, 12, "w", width=w-16)
    elif v.visible and 0 <= v.index < len(v.visible):
        brand = v.visible[v.index].manufacturer
        p.txt(x+8, (floor+footer)/2, f"{brand}   ·   Touchez la ligne pour ouvrir les modèles.",
              SOFT, 14, "w", width=w-16)
    p.box(x, footer, r, b, HEAD)
    total = len({m.key for m in v.models if m.token})
    count = sum(bool(m.token) for m in v.models)
    modes = f"{count} mode{'s' if count>1 else ''}"
    if count < len(v.models):
        modes = f"{count}/{len(v.models)} modes"
    text = f"{modes}   /   {total} modèle{'s' if total>1 else ''}"
    enabled = bool(m and m.token)
    buttons = []
    if not v.current and hasattr(v.desk,"open_user_fixture"):
        buttons = [("user:new", "New…", True), ("user:copy", "Copy…", enabled and m.cells == 1),
                   ("user:edit", "Edit…", bool(enabled and m.source == "Utilisateur"))]
        if not v.picker:
            buttons.append(("user:files", "Fiches…", True))
    size = min(127, max(72, (w-180)/4))
    if len(buttons) == 4:
        size = min(127, (w-(110 if w < 720 else 222))/5.18)
    start = r-size*(len(buttons)+1.18)
    if w < 720:
        text = modes
    p.txt(x+9, (footer+b)/2, text, SOFT, 13, "w", width=start-x-18)
    for i,(action,label,ok) in enumerate(buttons):
        key(p, (start,footer,start+size,b), action if ok else "", label, size=14)
        start += size
    key(p, (start, footer, r, b), "select" if enabled else "", "Select", enabled, size=16)


def keyboard(v, x, y, r, b):
    p = v.paint
    alpha = v.field in ("name", "filter")
    if alpha:
        rows = [list(line.upper() if v.shift else line) for line in
                ("1234567890", "azertyuiop", "qsdfghjklm", "wxcvbn-._+")]
        rows.append(["Shift", "Space", "Del", "Clear", "please"])
    else:
        rows = [["7","8","9","Del"], ["4","5","6","Clear"], ["1","2","3","0"],
                ["." if v.field == "patch" else "00", "please"]]
    dy = (b-y)/len(rows)
    for i, row in enumerate(rows):
        dx = (r-x)/len(row)
        for j, label in enumerate(row):
            box = (x+j*dx, y+i*dy, x+(j+1)*dx, y+(i+1)*dy)
            is_enter = label == "please"
            key(p, box, label if is_enter else "type:"+label, "Please" if is_enter else label,
                is_enter or (label == "Shift" and v.shift), size=14, fill=None if is_enter else HEAD)


def preview(v, x, y, r, b, step):
    p, mode, field = v.paint, v.mode, v.field
    width = r-x
    header(p, (x, y, r, y+step-2), f"{mode.manufacturer}   /   {mode.model}", f"{mode.mode}   ·   {mode.span} ch")
    y += step
    p.box(x, y, x+89, y+step, HEAD)
    p.txt(x+7, y+step/2, LABELS[field], WHITE, 14, "w", True)
    alpha = field == "name"
    aux = 60 if alpha else 115 if field == "patch" else 0
    entry(v, x+92, y, r-170-aux, y+step)
    if alpha:
        key(p, (r-169-aux, y, r-169, y+step), "keyboard", "⌨", v.keyboard, size=18)
    elif field == "patch":
        key(p, (r-169-aux, y, r-169, y+step), "free", "Next free", size=13)
    key(p, (r-169, y, r-95, y+step), "type:Clear", "Clear")
    key(p, (r-95, y, r, y+step), "please", "Please", True)
    y += step+4
    foot = b - (65 if width >= 650 else 73)
    base = foot
    end = r
    if v.keyboard:
        base = max(y+80, foot-min(224, (foot-y)*.64))
        keyboard(v, x, base+5, r, foot)
    elif not alpha:
        end = r - min(296, width*.41)
        keyboard(v, end+5, y, r, min(foot, y+236))
    cols = (("FID", 15), ("Name", 34), ("Patch", 21), ("End", 19), ("DMX", 11))
    if v.plan:
        v.lines = grid(p, x, y, end-26, base, cols, v.rows, v.page, None)
        arrows(p, end-26, y, end, base, len(v.rows), v.page, v.lines)
    else:
        p.box(x, y, end, base, EVEN)
        wrap(p, x+13, y+22, end-x-26, v.error or "Vérifie le patch.", SOFT if v.job.pending else RED, 14, 3)
    p.box(x, foot+4, r, b, "#18181e")
    if field == "patch":
        txt = "Saisis l’adresse du projecteur. Par exemple, A010 correspond au canal 10 de l’univers choisi."
    else:
        txt = mode.note or "Vérifie le mode et l’adresse du projecteur avant d’appliquer."
    wrap(p, x+8, foot+16, width-16, txt, SOFT, 13, 2)
    channels = "    ".join(f"{i} {name}" for i, name in enumerate(mode.channels, 1))
    p.txt(x+8, b-12, channels, CYAN, 12, "w", width=width-16)


def lines_for(value, face, width):
    """Découper aussi un nom sans espaces. Ne jamais masquer la fin d'une note."""
    rest = " ".join(value.split())
    while rest:
        if face.measure(rest) <= width:
            yield rest
            return
        lo, hi = 1, len(rest)
        while lo + 1 < hi:
            mid = (lo + hi)//2
            if face.measure(rest[:mid]) <= width:
                lo = mid
            else:
                hi = mid
        stop = rest.rfind(" ", 0, lo+1)
        end = stop if stop > 0 else lo
        yield rest[:end]
        rest = rest[end:].lstrip()


def detail_rows(mode, face, width, columns):
    """Offsets relatifs au premier canal, sans association à un univers actif."""
    rows = []
    def paragraph(kind, value):
        rows.extend((kind, text) for text in lines_for(value, face, width))
    paragraph("name", f"{mode.manufacturer}   /   {mode.model}")
    paragraph("mode", mode.mode)
    if mode.common or mode.tail or mode.cells > 1:
        common = "Le premier FID regroupe les commandes communes. " if mode.common else ""
        tail = " Le dernier FID regroupe les commandes de fin." if mode.tail else ""
        pair = " Deux FID A et B par cellule." if mode.partner else ""
        paragraph("meta", f"{mode.ids_per_unit} FID consécutifs sur un seul univers. "
                  + common + f"{mode.cells} cellules dans l’ordre DMX." + pair + tail)
    if mode.note:
        paragraph("note" if mode.token else "error", mode.note)
    if mode.token:
        labels = mode.channels
        rows.append(("legend", "Ordre DMX    /    Numéros relatifs à la première adresse"))
        for n in range(0, len(labels), columns):
            rows.append(("channels", tuple(enumerate(labels[n:n+columns], n+1))))
    return tuple(rows)


def detail_page(v, w, h, step):
    p, mode = v.paint, v.details
    v.entry.place_forget()
    header(p, (1, 1, w-60, step+3), "Détails du mode", "Lecture seule")
    key(p, (w-59, 1, w-1, step+3), "cancel", "×", size=22)
    a, bottom, right = step+6, h-step-5, w-33
    span = f"{mode.span} ch" if mode.span else "—"
    label = "Disponible" if mode.token else "Indisponible"
    p.box(2, a, w-2, a+step, KEY)
    p.txt(13, a+step/2, label, YELLOW if mode.token else RED, 14, "w", True, 130)
    p.txt(155, a+step/2, mode.source, WHITE, 14, "w", True, width=w-341)
    p.txt(w-14, a+step/2, span, YELLOW, 16, "e", True, 164)
    top = a+step+3
    columns = max(1, min(6, int((right-2)/194)))
    face = p.face(14, True)
    rows = detail_rows(mode, face, right-29, columns)
    n = v.detail_lines = max(1, int((bottom-top)/30))
    v.detail_limit = max(0, len(rows)-n)
    first = v.detail_first = min(v.detail_limit, max(0, v.detail_first))
    dy = (bottom-top)/n
    dx = (right-2)/columns
    p.box(2, top, right, bottom, "#101013")
    for pos, (kind, value) in enumerate(rows[first:first+n], first):
        y = top+(pos-first)*dy
        mid = y+dy/2
        bg = HEAD if kind in ("name", "legend") else ODD if pos%2 else EVEN
        p.box(2, y, right, y+dy-1, bg)
        if kind == "channels":
            for index, (number, name) in enumerate(value):
                x = 2+index*dx
                p.box(x, y, x+46, y+dy-1, KEY)
                p.txt(x+38, mid, f"{number:03d}", YELLOW, 13, "e", True, 35)
                p.txt(x+56, mid, name, SOFT if name == "—" else WHITE, 14, "w",
                      width=dx-64)
            continue
        color = {"name": WHITE, "mode": YELLOW, "legend": WHITE,
                 "meta": CYAN, "error": RED}.get(kind, SOFT)
        p.txt(13, mid, value, color, 14, "w", kind in ("name", "mode", "legend"), right-24)
    arrows(p, right+2, top, w-2, bottom, len(rows), first, n)
    p.box(2, bottom+3, w-2, h-2, HEAD)
    count = f"{first+1} – {min(first+n,len(rows))}   /   {len(rows)}"
    p.txt(13, (bottom+h)/2, count, SOFT, 14, "w", width=150)
    p.txt(174, (bottom+h)/2, "Molette pour défiler    ·    Échap pour revenir", WHITE, 13,
          "w", width=w-382)
    key(p, (w-178, bottom+3, w-2, h-2), "detail:back", "Retour", True, size=15)


def draw(v, w, h):
    p = v.paint
    p.begin(w, h)
    p.scale = 1
    p.box(0, 0, w, h, BLACK)
    step = max(33, min(43, round(h/16.7)))
    if getattr(v, "details", None) is not None:
        detail_page(v, w, h, step)
        p.end()
        return
    if getattr(v, "catalog", None) and v.catalog.shown:
        v.catalog.draw(w, h, step)
        p.end()
        return
    left = max(231, min(317, int(w*.264))) if not v.picker else 0
    header(p, (1, 1, w-1, step+3), "Insert New Fixtures" if not v.picker else "Select Fixture Type")
    p.icon("lamp", w-83, step/2+2, 19, WHITE)
    model = v.chosen if v.field == "filter" else v.mode
    detail = "detail" if model and not v.job.plan else ""
    key(p, (w-235, 1, w-107, step+3), detail, "Détails   F1", size=14)
    key(p, (w-59, 1, w-1, step+3), "cancel", "×", size=22, fill=KEY)
    top, bottom = step+7, h-step-5
    if left:
        form(v, 3, top, left-2, bottom, step)
    if v.field == "filter":
        chooser(v, left+4, top, w-3, bottom, step)
    else:
        preview(v, left+4, top, w-3, bottom, step)
    p.box(2, bottom+3, w-2, h-2, HEAD)
    note = v.error or ("Vérifie les adresses, puis Apply." if v.plan and v.field != "filter" else
                       "Rechercher par fabricant, modèle ou mode DMX.")
    if not v.error and not v.job.valid():
        note = "Spectacle modifié ou pupitre verrouillé. Relis le patch."
    p.txt(10, (h+bottom)/2, f"U{v.universe}    |    {note}",
          RED if v.job.error or (v.error and not v.job.pending) else SOFT, 13, "w", width=w-245)
    key(p, (w-222, bottom+3, w-109, h-2), "" if v.job.plan else "read", "Relire   F5", size=13)
    key(p, (w-109, bottom+3, w-2, h-2), "cancel", "Close" if v.job.plan else "Cancel", size=13)
    p.end()
