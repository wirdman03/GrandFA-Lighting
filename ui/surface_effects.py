"""Bibliothèque d'effets du Phaser Editor. La navigation et le test restent locaux."""
from dataclasses import replace
from functools import lru_cache
from math import ceil
import time

if __package__:
    from . import effect_catalog as library, effect_motion, motion_points, pattern
    from .surface_paint import BAR, BLACK, CYAN, DARK, KEY, LINE, ORANGE, SOFT, WHITE, YELLOW
else:
    import effect_catalog as library
    import effect_motion
    import motion_points
    import pattern
    from surface_paint import BAR, BLACK, CYAN, DARK, KEY, LINE, ORANGE, SOFT, WHITE, YELLOW

BANKS = (("Presets", library.PRESETS), ("Formes", library.SHAPES),
         ("Recettes", library.RECIPES), ("XGroup", library.XGROUPS))
FAMILIES = {"dim": "Dimmer", "position": "Position", "color": "Color",
            "special": "Multi", "once": "Un tour", "alternate": "Aller-retour"}
MODES = {"loop": "Boucle", "once": "Un tour", "release": "Release", "alternate": "Aller-retour"}
SPEEDS = (25, 50, 75, 100, 125, 150, 200, 250, 300, 400)
START = "fx:"
XY = ("PAN", "TILT")


def into_draft(plan, books, *, around=False):
    """Convert a plan only when the editor can preserve all axes and all ranks."""
    if plan.mode != "loop":
        raise ValueError(MODES[plan.mode]+" · Durée spéciale")
    if not plan.linear:
        raise ValueError("Phases individuelles par rang")
    axes = effect_motion.centred_axes(plan) if around else plan.axes
    xy = tuple(a.attr for a in axes) == XY
    if len(axes) != 1 and not xy:
        raise ValueError("Effet combiné · "+" + ".join(a.attr for a in axes))
    first = axes[0]
    if xy:
        timing = lambda a: (a.phase, a.spread, a.relative, tuple(step[1:] for step in a.steps))
        if timing(first) != timing(axes[1]):
            raise ValueError("Mouvements indépendants")
    points = tuple(motion_points.Point(step.level, axes[1].steps[i].level if xy else 0,
                                       step.hold, step.fade, step.shape)
                   for i, step in enumerate(first.steps))
    book = books[int(xy)]
    return book, replace(book.draft, points=points, attr=first.attr, relative=first.relative,
                         phase=first.phase, spread=first.spread, clock="FREE")


def build_sample(plan, limit=16):
    """Bound work by the number of lamps visible in the preview."""
    return tuple(tuple((axis.attr, pattern.Cycle(axis.steps, axis.relative), axis.phase)
                       for axis in plan.for_rank(i)) for i in range(min(limit, plan.count)))


def levels(sample, ms):
    if ms is None:
        return ()
    return tuple({attr: cycle.sample(ms, phase) for attr, cycle, phase in axes} for axes in sample)


def preview_ids(data):
    if not data or not data.selected:
        return ()
    return tuple(sorted(((f.rank, f.id) for f in data.fixtures if f.rank)))


@lru_cache(maxsize=256)
def trace(key):
    """Normalized traces make the catalog scannable without running any clocks."""
    item = library.BY_KEY[key]
    plan = library.build(item, max(8, item.groups))
    sample = build_sample(plan, 1)
    return tuple(levels(sample, (i*plan.period_ms)//48)[0] for i in range(49))


def draw_motion(p, rect, positions, tint, mirror=False):
    x, y, r, b = rect
    # Catalogue movements never exceed 19 600 codes per side. The same
    # 1.5× crop is used here and for the moving marker.
    path = []
    for row in positions:
        pan = row.get("PAN", 32768)
        path.append(effect_motion.project(rect, 65535-pan if mirror else pan,
                                          row.get("TILT", 32768), 1.5))
    p.line(*(c for point in path for c in point), color=tint, w=2)
    chevron = effect_motion.arrow(path, min(7, (r-x)*.07, (b-y)*.07))
    if chevron:
        p.line(*chevron, color=YELLOW, w=2)


def thumbnail(p, item, x, y, r, b):
    positions = trace(item.key)
    w, h = r-x, b-y
    p.box(x, y, r, b, BLACK)
    if "R" in positions[0]:
        for i, values in enumerate(positions[:-1:2]):
            tint = "#"+"".join(f"{values[attr]//257:02x}" for attr in ("R","G","B"))
            p.box(x+i*w/24, y, x+(i+1)*w/24, b, tint)
        if "ZOOM" not in positions[0]:
            return
    if "PAN" in positions[0] and "TILT" in positions[0]:
        draw_motion(p, (x, y, r, b), positions, CYAN)
        return
    attr = "ZOOM" if "ZOOM" in positions[0] else item.attrs[0]
    zero = .5 if item.relative else 1
    path = [(x+w*i/48, y+h*(zero-v[attr]/65535)) for i,v in enumerate(positions)]
    tint = ORANGE if item.flash else YELLOW if attr == "DIM" else CYAN
    p.line(*(c for a,t in path for c in (max(x,min(r,a)),max(y,min(b,t)))),color=tint,w=2)


class Effects:
    def __init__(self, editor):
        self.e = editor
        self.bank = self.page = self.group = 0
        self.family = "dim"
        self.plan = self.playing = self.pool_slot = None
        self.sample = self.stamp = ()
        self.error = ""
        self.elapsed = self.last = 0
        self.speed = 100
        self.reverse = False

    def context(self):
        v = self.e.v
        data = v.data if v.live else None
        return (v.process, data.revision if data else None, data.selected if data else 0,
                preview_ids(data), v.screen.views.panes)

    def fresh(self):
        return self.stamp == self.context()

    def choose_for_slot(self, slot):
        """Open the local catalogue over the current layout without recalling anything."""
        e, v = self.e, self.e.v
        if (v.screen.quick or v.modal or e.pending or e.review or e.drag or e.preset.sent
                or not v.live or v.banks.busy() or v.data.blind):
            v.reject("Termine l’édition en cours et reviens en direct.")
            return
        v.blur()
        v.screen.quick = "phaser"
        self.open(slot)
        v.request()

    def dismiss(self):
        e = self.e
        e.menu = self.playing = None
        if self.pool_slot:
            self.pool_slot = None
            if e.v.screen.quick == "phaser":
                e.v.screen.quick = None
                e.v.request()

    def open(self, slot=None):
        self.pool_slot = slot
        self.stamp = self.context()
        self.e.playing = None
        self.e.menu = "effects"
        self.plan = self.playing = None
        self.sample = ()
        self.error = ""

    def tick(self, now):
        e = self.e
        if e.menu != "effects" or not e._visible():
            self.playing = None
            return
        if not self.fresh():
            self.open(self.pool_slot)
            self.error = "Sélection modifiée · Choisis de nouveau ton effet"
            e.v.request()
        if self.playing is not None and now-self.last >= .05:
            self.last = now
            self.elapsed = max(0, round((now-self.playing)*1000))
            if self.plan.position(self.elapsed) is None:
                self.playing = None
                self.elapsed = self.plan.period_ms
            e.v.request()

    def families(self):
        available = {item.family for item in BANKS[self.bank][1]}
        return tuple(name for name in FAMILIES if name in available)

    def items(self):
        return tuple(item for item in BANKS[self.bank][1] if item.family == self.family
                     and (self.bank != 3 or item.groups == self.group))

    def pick(self, item, speed=100, reverse=False, phase=0):
        count = self.stamp[2] or max(item.groups, 8)
        # For chases choose complete identical time slices, including
        # at 150 %. The UI always reports the actual millisecond period.
        period = (item.period_ms*100+speed//2)//speed
        if item.key in ("preset.chase_cut", "preset.chase_fade"):
            n = max(2, count)
            period = max(1, (period+n//2)//n)*n
        plan = library.build(item, count, period_ms=period, reverse=reverse, phase=phase)
        sample = build_sample(plan)
        self.plan, self.speed, self.reverse = plan, speed, reverse
        self.sample, self.playing, self.elapsed = sample, None, 0
        self.error = ""

    def transfer(self, store=False, *, around=False):
        e = self.e
        book, draft = into_draft(self.plan, e.books, around=around)
        if store and (draft.xy or draft.relative or draft.attr != "DIM"):
            raise ValueError("Choisis un effet Dimmer absolu.")
        if not self.fresh():
            raise ValueError("Sélection modifiée · Relire les appareils")
        e.menu = e.playing = e.reading = None
        e.book = book
        e.elapsed = 0
        e.sheet = e.transition = e.adding = book.multi = False
        note = "Autour de la position · REL" if around else "Brouillon local"
        e._set(draft, 0, self.plan.item.name+"   ·   "+note)
        e.last_effect = draft, self.plan.item.name
        self.playing = None
        if store:
            e.store_preset()

    def action(self, key):
        if not self.fresh():
            self.open(self.pool_slot)
            self.error = "Sélection modifiée · Choisis de nouveau ton effet"
            return
        plan = self.plan
        op = key.removeprefix(START)
        self.error = ""
        try:
            if op == "close":
                self.dismiss()
            elif op == "list":
                self.plan = self.playing = None
            elif not plan:
                if op in ("bank:"+str(i) for i in range(len(BANKS))):
                    self.bank, self.page = int(op[-1]), 0
                    if self.family not in self.families():
                        self.family = self.families()[0]
                elif op.startswith("family:") and op[7:] in self.families():
                    self.family, self.page = op[7:], 0
                elif op.startswith("group:") and op[6:] in tuple(map(str, library.GROUPS)) and self.bank == 3:
                    self.group, self.page = int(op[6:]), 0
                elif op in ("next", "prev"):
                    self.page = max(0, min(len(self.items())-1, self.page+(1 if op == "next" else -1)))
                elif op.startswith("pick:"):
                    item = library.BY_KEY.get(op[5:])
                    if item in self.items():
                        self.pick(item)
            elif op == "play":
                if self.playing is None:
                    if plan.position(self.elapsed) is None:
                        self.elapsed = 0
                    self.playing = time.monotonic()-self.elapsed/1000
                else:
                    self.playing = None
            elif op == "zero":
                self.playing, self.elapsed = None, 0
            elif op in ("slower", "faster", "reset", "reverse"):
                i = SPEEDS.index(self.speed)
                delta = int(op == "faster") - int(op == "slower")
                speed = 100 if op == "reset" else SPEEDS[min(len(SPEEDS)-1, max(0, i+delta))]
                self.pick(plan.item, speed, self.reverse != (op == "reverse"), plan.axes[0].phase)
            elif op == "path":
                other = effect_motion.counterpart(plan.item)
                if other:
                    self.pick(other, self.speed, self.reverse, plan.axes[0].phase)
            elif op == "offset" and set(plan.item.attrs).intersection(XY):
                self.pick(plan.item, self.speed, self.reverse, (plan.axes[0].phase+45) % 360)
            elif op == "around" and not self.pool_slot:
                self.transfer(around=True)
            elif op == "savefx":
                if self.e.preset.open(self.pool_slot, plan=plan):
                    self.dismiss()
            elif not self.pool_slot and op in ("edit", "store"):
                self.transfer(op == "store")
        except ValueError as exc:
            self.error = str(exc)

    def draw(self, panel):
        x, y, r, b = panel.x, panel.y, panel.r, panel.b
        if panel.w < 315 or panel.h < (184 if self.bank == 3 or self.plan else 152):
            panel.text((x, y, r, b-panel.row), "Effets · Agrandir cette fenêtre", ORANGE)
            panel.btn((x, b-panel.row, r, b), START+"close", "Retour")
            return
        if self.plan:
            self.detail(panel)
            return
        h = min(panel.row*1.2, panel.h/7)
        p = panel.p
        p.box(x, y, r, y+h, BAR)
        items = self.items()
        label = f"Store   /   Effet E.{self.pool_slot}" if self.pool_slot else "Phaser Editor    /    Effets"
        panel.text((x, y, r-125, y+h), label, WHITE, True, True)
        panel.btn((r-110, y, r, y+h), START+"close", "Fermer    ×")
        y += h
        panel.row_buttons((x, y, r, y+h), [(START+"bank:"+str(i), f"{name}   {len(bank)}", i == self.bank)
                                            for i, (name, bank) in enumerate(BANKS)])
        y += h
        panel.row_buttons((x, y, r, y+h), [(START+"family:"+family, FAMILIES[family], family == self.family)
                                            for family in self.families()])
        y += h
        if self.bank == 3:
            panel.row_buttons((x, y, r, y+h), [(START+"group:"+str(n), "X"+str(n) if n else "Auto", self.group == n)
                                                for n in library.GROUPS])
            y += h
        # Keep slot widths and page boundaries stable across the last page.
        compact = len(items) <= 16 and panel.wide and b-y-h >= 190
        cols = max(1, min(4 if compact else 6, int(panel.w//(252 if compact else 190))))
        rows = max(1, min(8, int((b-y-h)//(103 if compact else 60 if panel.wide else 41))))
        if compact and len(items) <= cols*2:
            cols = max(1, ceil(len(items)/2))
            rows = 2
        pages = ceil(len(items)/(cols*rows))
        self.page = min(self.page, max(0, pages-1))
        a = self.page*cols*rows
        width = panel.w/cols
        height = min((b-y-h)/rows, 167 if compact else 104 if panel.wide else 66)
        for i, item in enumerate(items[a:a+cols*rows]):
            left, top = x+(i%cols)*width, y+(i//cols)*height
            right, bottom = left+width, top+height
            title = item.name.rsplit(" · X", 1)[0] if self.bank == 3 else item.name
            area = left, top, right, bottom
            p.bevel(left+1, top+1, right-1, bottom-1, KEY, 4)
            accent = ORANGE if item.flash else CYAN if item.family == "color" else YELLOW
            p.box(left+4, top+1, right-4, top+3, accent)
            if height >= 82:
                panel.text((left+2, top+3, right-2, top+28), title, WHITE, True)
                thumbnail(p, item, left+14, top+30, right-14, bottom-26)
                desc = "Éclats" if item.flash else " · ".join(item.attrs)
                text = f"{a+i+1:02}    {desc}     {item.period_ms/1000:g} s"
                panel.text((left+2, bottom-24, right-2, bottom), text, accent if item.flash else SOFT, size=11)
            elif height >= 40:
                panel.text((left+2, top+3, right-2, top+height*.57), title, WHITE, True)
                panel.text((left+2, top+height*.5, right-2, bottom-1),
                           f'{a+i+1:02}    {"Éclats" if item.flash else " · ".join(item.attrs)}    {item.period_ms/1000:g} s',
                           accent if item.flash else SOFT, size=11)
            else:
                panel.text(area, title)
            p.region("phase:"+START+"pick:"+item.key, area, item.name+"   ·   Aperçu local")
        p.box(x, b-h, r, b, BAR)
        panel.btn((r-92, b-h, r-46, b), START+"prev", "‹")
        panel.btn((r-46, b-h, r, b), START+"next", "›")
        status = self.error or f"{self.stamp[2]} sélectionnés   ·   {len(items)} effets     {self.page+1}/{pages}"
        panel.text((x+3, b-h, r-95, b), status, ORANGE if self.error else SOFT, left=True)

    def detail(self, panel):
        plan, p = self.plan, panel.p
        x, y, r, b, w = panel.x, panel.y, panel.r, panel.b, panel.w
        movement = any(a.attr in XY for a in plan.axes)
        h = min(panel.row*1.25, panel.h/(8 if movement else 7))
        p.box(x, y, r, y+h, BAR)
        panel.btn((x, y, x+90, y+h), START+"list", "‹   Effets")
        panel.text((x+92, y, r-51, y+h), plan.item.name, YELLOW, True)
        panel.btn((r-50, y, r, y+h), START+"close", "×")
        y += h
        selection = self.stamp[2]
        label = f"{plan.count} appareils" if selection else f"Exemple   ·   {plan.count} appareils"
        panel.text((x, y, r, y+h), f"{label}    /    {MODES[plan.mode]}    /    {plan.period_ms} ms    /    "
                   +"   ".join(a.attr for a in plan.axes), WHITE, True)
        y += h
        panel.row_buttons((x, y, r, y+h), [
            (START+"play", "Pause" if self.playing is not None else "Test", self.playing is not None),
            (START+"zero", "0 ms"), (START+"slower", "−"),
            (START+"reset", f"{self.speed} %", False, "Vitesse · Rétablir 100 %"),
            (START+"faster", "+"), (START+"reverse", "Ordre ↔" if movement else "Inverse", self.reverse,
                                   "Inverser la propagation entre les appareils")])
        y += h
        if movement:
            settings = [(START+"offset", f"Phase {plan.axes[0].phase}°", plan.axes[0].phase != 0,
                         "Décaler le départ de 45° sur tous les rangs")]
            other = effect_motion.counterpart(plan.item)
            if other:
                settings.insert(0, (START+"path", "Sens du tracé", False, "Passer à "+other.name))
            panel.row_buttons((x, y, r, y+h), settings)
            y += h
        p.box(x, y, r, b-2*h, BLACK)
        ids = dict(self.stamp[3])
        now = plan.position(self.elapsed)
        frame = levels(self.sample, now)
        if frame:
            cols = min(len(frame), max(1, min(16, int(w//42))))
            rows = ceil(len(frame)/cols)
            cell_w, cell_h = w/cols, (b-2*h-y)/rows
            for i, values in enumerate(frame):
                left = x+(i%cols)*cell_w
                top = y+(i//cols)*cell_h
                rect = left+1, top+1, left+cell_w-1, top+cell_h-1
                self.lamp(panel, rect, values, ids.get(i+1), i+1)
        else:
            panel.text((x, y, r, b-2*h), "Fin   ·   Sources sous-jacentes", SOFT, True)
        p.box(x, b-2*h, r, b-h, BAR)
        title = "Éclats   ·   " if plan.item.flash else ""
        detail = f"{title}Test local   ·   {self.elapsed} ms   ·   {len(self.sample)}/{plan.count} rangs"
        panel.text((x, b-2*h, r, b-h), self.error or detail, ORANGE if self.error or title else SOFT)
        actions = []
        draft = None
        try:
            _, draft = into_draft(plan, self.e.books)
        except ValueError as exc:
            if plan.mode not in library.EFFECT_MODES:
                panel.text((x, b-h, r, b), str(exc)+"   ·   Aperçu local", CYAN, True)
                return
        if self.pool_slot:
            draft = None
        if draft:
            actions.append((START+"edit", "Éditer les pas", False, "Brouillon local, sans émission"))
            if plan.item.family == "position":
                actions.append((START+"around", "Relatif", False,
                                "Brouillon REL autour de la position de chaque appareil"))
            if draft.attr == "DIM" and not draft.xy and not draft.relative:
                actions.append((START+"store", "Store   ·   Dimmer", True, "Choisir une case et un nom"))
        if plan.mode in library.EFFECT_MODES:
            label = f"Store   ·   E.{self.pool_slot}" if self.pool_slot else "Store   ·   Effets"
            actions.append((START+"savefx", label, True,
                            "Enregistrer les axes, la vitesse et la répartition dans Preset → Effets"))
        panel.row_buttons((x, b-h, r, b), actions)

    def lamp(self, panel, rect, values, fid, rank):
        p = panel.p
        x, y, r, b = rect
        p.box(x, y, r, b, DARK)
        value = values.get("DIM", 65535)
        if self.plan.item.relative:
            value = max(0, min(65535, value+32768))
        rgb = tuple(values.get(attr, 65535)*value//65535 for attr in ("R", "G", "B"))
        fill = "#" + "".join(f"{component//257:02x}" for component in rgb)
        footer = min((b-y)*.33, panel.row)
        label = str(fid) if fid else f"#{rank}"
        if b-y >= 44 and r-x >= 38:
            panel.text((x, b-footer, r, b), label, WHITE, True)
            b -= footer
        moving = "PAN" in values or "TILT" in values
        if r-x >= 28 and b-y >= (8 if moving else 16):
            gap = min(8, (r-x)*.11, (b-y)*.1)
            p.box(x+gap, y+gap, r-gap, b-gap, BLACK, LINE)
            if moving:
                radius = max(1, min(r-x, b-y)*.05)
                inset = gap+radius
                bounds = x+inset, y+inset, r-inset, b-inset
                if min(r-x, b-y) >= 40:
                    draw_motion(p, bounds, trace(self.plan.item.key), LINE, self.plan.mirrored(rank-1))
                u, v = effect_motion.project(bounds, values.get("PAN", 32768),
                                               values.get("TILT", 32768), 1.5)
                p.circle(u, v, radius, fill, CYAN)
            elif "DIM" in values:
                top = b-gap-(b-y-2*gap)*value/65535
                p.box(x+gap, top, r-gap, b-gap, fill)
            else:
                k = .15+.85*values.get("ZOOM", 65535)/65535
                a, c = (r-x-2*gap)*(1-k)/2, (b-y-2*gap)*(1-k)/2
                p.box(x+gap+a, y+gap+c, r-gap-a, b-gap-c, fill)
        else:
            p.box(x, y, r, b, fill)
