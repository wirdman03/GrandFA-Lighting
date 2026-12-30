"""Recall, draw and edit the screen grid independently of show and transport state."""

import math
from dataclasses import replace

if __package__:
    from .surface_views import COLS, ROWS, MAX_SLOTS, min_size, BANK_TYPES, FAMILIES, PRESET_HOME, PRESET_BANKS
    from .surface_multiview import DisplayViews
    from .surface_preset_layout import Editor as PresetEditor
    from .surface_frames import Frames
    from .surface_windows import POSITIONS
    from .surface_arrange import free, canonical, half, WHOLE_SIZE
    from .surface_dimmer import draw as dimmer_cards
    from .surface_paint import (
        BLACK,
        CYAN,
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
    )
    from . import surface_panels as panels
else:
    from surface_views import COLS, ROWS, MAX_SLOTS, min_size, BANK_TYPES, FAMILIES, PRESET_HOME, PRESET_BANKS
    from surface_multiview import DisplayViews
    from surface_preset_layout import Editor as PresetEditor
    from surface_frames import Frames
    from surface_windows import POSITIONS
    from surface_arrange import free, canonical, half, WHOLE_SIZE
    from surface_dimmer import draw as dimmer_cards
    from surface_paint import (
        BLACK,
        CYAN,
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
    )
    import surface_panels as panels

TITLES = {
    "fixture": "Fixture Sheet",
    "group": "Groups",
    "preset": "Presets",
    "seq": "Sequences",
    "sequence": "Sequence Sheet",
    "history": "Command Line History",
    "playbacks": "Playbacks",
    "stage": "3D",
    "phaser": "Phaser",
    "help": "Help",
    "macro": "Macros",
    "color": "Color Picker",
    "layout": "Layout Viewer",
    "spread": "Matrix Editor",
    "recipes": "Recipes",
    "timeline": "Timecode Viewer",
    "patch": "Patch",
    "mapper": "MadMapper",
    "swatches": "Color Presets",
    "banks": "Preset Pools",
    **{k: (f"{n} {FAMILIES[n]}" if 1 <= n <= 7 else FAMILIES[n]+" Pool") for k,n in BANK_TYPES.items() if 0 <= n < len(FAMILIES)},
    "bank_dynamic": "Dynamic",
    "bank_effects": "Effets",
    "content": "Content Sheet",
    "dmx": "DMX Sheet",
    "selection": "Selection Grid",
    "dimmer": "Fixture Dimmer",
    "quickeys": "Quickeys",
    "preset_keys": "Preset Keys",
    "xkeys": "Xkeys",
    "viewpool": "Views",
}
BANKS = {"group": 0, "preset": 1, "seq": 2}
ICONS = {"fixture": "lamp", "stage": "cube", "playbacks": "wing", "sequence": "grid", "history": "kbd"}
SHORTCUTS = ("fixture", "preset", "sequence", "phaser", "stage", "help", "wing", "fixture")


def _split(name, limit, face):
    if face.measure(name) <= limit:
        return (name,)
    words = name.split()
    if len(words) < 2:
        return (name,)
    cut = min(
        range(1, len(words)), key=lambda i: max(face.measure(" ".join(w)) for w in (words[:i], words[i:]))
    )
    return " ".join(words[:cut]), " ".join(words[cut:])


class Screen:
    titles = TITLES

    def __init__(self, controller, path=None, views=None):
        self.v = controller
        self.views = views or DisplayViews(path)
        self.composer = PresetEditor(self)
        self.frames = Frames(self)
        self.editing = False
        self.kind = "fixture"
        self.selected = self.gesture = self.preview = self.box = self.empty_basis = self.empty_origin = None
        self.alert = ""
        self.history = False
        self._quick = None
        self._effects_screen = self._all_banks = self._first_row = None
        self.target = None
        self.history_offset = 0
        self.history_size = 1
        self.toolbox = 0
        self.keybank = {}
        try:
            if views is None:
                self.views.load()
        except (OSError, ValueError) as exc:
            self.alert = "Vues locales non chargées · " + str(exc)

    @property
    def quick(self):
        return self._quick

    @quick.setter
    def quick(self, kind):
        if self._quick in ("masters", "custom") and self._quick != kind:
            self.v.masters.reset()
        if self._quick != kind and "playbacks" in (self._quick, kind):
            self.v.play.editor.cancel()
            self.v.play.reset()
        if self._quick == "phaser" and kind != "phaser":
            phase = getattr(self.v, "phase", None)
            if phase and phase.effects.pool_slot:
                phase.effects.pool_slot = phase.effects.playing = phase.menu = None
        self._quick = kind
        if kind == "playbacks":
            self.v.play.editor.load()

    @property
    def editing_panes(self):
        return self.composer.panes if self.composer.active else self.views.panes

    @property
    def preset_home(self):
        m = self.views
        return (not self.editing and not self.history and not self.quick and m.workspace == "preset"
                and any(p.kind in ("bank_dynamic","color","selection") for p in m.panes))

    @property
    def preset_tabs(self):
        return self.preset_home and any(p.kind == "bank_dynamic" for p in self.views.panes)

    @property
    def all_banks(self):
        return self._all_banks is not None and self.views.screen == self._all_banks and self.preset_tabs

    @property
    def effects_tab(self):
        return self._effects_screen == self.views.screen and self.preset_tabs and not self.all_banks

    @property
    def content_panes(self):
        # Bank readbacks, hit targets and the displayed layout share this identity.
        # The real display board and saved slot remain untouched by this shortcut.
        if self.effects_tab:
            return tuple(replace(w, kind="bank_effects", pool=None) if w.kind == "bank_dynamic" else w
                         for w in self.views.panes)
        return PRESET_BANKS.panes if self.all_banks else self.views.panes

    def uses(self, kind):
        return (
            not self.editing
            and not self.history
            and (kind == self.quick if self.quick else any(p.kind == kind for p in self.content_panes))
        )

    def cancel(self):
        self.composer.cancel()
        self.frames.cancel()
        self.gesture = self.preview = self.empty_basis = self.empty_origin = None

    def finish(self, n):
        self.leave()
        v = self.v
        v.keys = False
        v.section.latched = False
        v.page = SHORTCUTS[n - 1] if n and n <= len(SHORTCUTS) else "custom"
        v.request()

    def leave(self):
        self.cancel()
        self.composer.reset()
        if hasattr(self.v, "preset_console"):
            self.v.preset_console.rotaries = True
            self.v.preset_console.cancel()
        self._effects_screen = self._all_banks = None
        self.target = self.selected = None
        self.editing = self.history = False
        self.quick = None
        self.v.request()

    def bar(self, p, x, y, r, b, across=False, lanes=1):
        s = p.scale
        p.box(x, y, r, b, EMPTY)
        p.region("blank", (x, y, r, b))
        # Keep occupied view targets in place when the last free button is stored.
        count = MAX_SLOTS
        if self.editing or not self.views.slots:
            cap = min(38 * s, (r - x if across else b - y) / 11)
            corner = (x, y, x + cap, b) if across else (x, y, r, y + cap)
            p.bevel(*corner, SELECT if self.editing else BAR)
            p.icon("eye", (x + corner[2]) / 2, (y + corner[3]) / 2, 22 * s, YELLOW if self.editing else WHITE)
            p.region("view:views", corner, "Edit View · Disposer les fenêtres")
            if across:
                x += cap
            else:
                y += cap
        size = math.ceil(count / lanes)
        cols, rows = (size, lanes) if across else (lanes, size)
        width, height = (r - x) / cols, (b - y) / rows
        for n in range(1, count + 1):
            i, j = divmod(n - 1, size)
            if across:
                i, j = j, i
            left, a = x + i * width, y + j * height
            right, bottom = left + width, a + height
            slot = self.views.slots.get(n)
            current = n == self.views.active and not self.history and not self.quick
            fg = YELLOW if current else WHITE
            p.bevel(left + 1, a + 1, right - 1, bottom - 1, SELECT if current else KEY if slot else DARK)
            if current:
                p.box(left + 1, a + 3, left + 4, bottom - 3, YELLOW)
            compact = height < 37 * s
            p.txt(
                left + 7 * s,
                a + min(10 * s, height * 0.44),
                n,
                YELLOW if current else SOFT if slot else DIM,
                11,
                "w",
            )
            if slot:
                if not compact:
                    assigned = self.views.targets(n)
                    if len(assigned) == 1:
                        p.icon("eye", right - 11 * s, a + 10 * s, 12 * s, YELLOW if current else DIM)
                    else:
                        for display, (di, dj) in POSITIONS.items():
                            l = right - (20 - di * 5) * s
                            t = a + (4 + dj * 5) * s
                            p.box(l, t, l + 4 * s, t + 4 * s, YELLOW if display in assigned else DIM)
                point = 13 if height > 48 * s else 12
                extra = 40 * s if compact else 9
                parts = _split(slot.name, width - extra, p.face(point)) if height > 51 * s else (slot.name,)
                while point>10 and any(p.face(point).measure(row)>width-extra for row in parts):
                    point-=1
                if slot.name=="Programmer" and p.face(point).measure(slot.name)>width-extra:
                    parts=("Prog.",)
                for k, row in enumerate(parts):
                    p.txt(
                        (left + right) / 2,
                        (a + bottom) / 2 + (0 if compact else 6 * s) + (k - (len(parts) - 1) / 2) * 14 * s,
                        row,
                        fg,
                        point,
                        width=width - extra,
                    )
            elif not self.composer.active and not self.all_banks:
                p.txt((left + right) / 2, (a + bottom) / 2, "+", CYAN, 19)
            tip = (slot.name if slot else "Store View · Enregistrer une disposition") + " · View " + str(n)
            if slot:
                tip += "   ·   Écrans " + ", ".join(map(str, self.views.targets(n)))
            p.region("slot:" + str(n), (left, a, right, bottom), tip)
            if slot and not self.editing:
                p.region(
                    "view:views",
                    (right - 23 * s, a, right, a + min(height * 0.42, 23 * s)),
                    "Disposer les fenêtres · Edit View",
                )

    def _preset_bar(self, p, box):
        x, y, r, b = box
        s = p.scale
        w = r - x
        bottom = y + min(max(29, round(35*s)), (b-y)*.21)
        p.box(x, y, r, bottom, BAR)
        p.region("blank", (x, y, r, bottom))
        full = self.all_banks
        last = min(w*.23, max(138, round(184*s)))
        width = min(w*.145, max(84, round(105*s)))
        start = r-last-3*width
        if not full:
            action = min(w*.24, max(100, round(142*s)))
            p.button((start-action,y,start,bottom),"screen:customize","Edit View",fg=CYAN, bold=True,
                     tip="Personnaliser les fenêtres et les raccourcis de la page Preset")
            label_end = start-action
        else:
            label_end = start
        if label_end-x >= 92*s:
            p.icon("grid", x+17*s, (y+bottom)/2, 21*s, WHITE)
            title = "Toutes les banques" if full else self.views.slots[self.views.active].name
            p.txt(x+35*s, (y+bottom)/2, title, WHITE, 15, "w", True, label_end-x-39*s)
        if not full:
            self.frames.tools(p,(x,y,label_end,bottom))
        tabs = (("dimmer", "Dimmer 1", 0), ("color", "Color 4", 3), ("effects", "Effets", None))
        current = None if self.effects_tab else self.v.feature
        for i, (name, label, feature) in enumerate(tabs):
            left = start+i*width
            p.button((left, y, left+width, bottom), "screen:preset:"+name, label,
                     not full and current == feature, size=14, bold=True,
                     tip="Afficher la banque " + label)
        name = self.views.slots[self.views.active].name
        p.button((r-last, y, r, bottom), "screen:preset:back" if full else "screen:preset:banks",
                 "‹  " + name if full else "Toutes les banques", size=14, bold=True,
                 tip="Retrouver Selection Grid et Special Dialog" if full else "Afficher les familles sans modifier la vue")
        return x, bottom, r, b

    def _preset_action(self, key):
        v = self.v
        if (not self.preset_tabs or not v.banks.visible() or v.banks.busy() or v.banks.menu is not None
                or v.process is not v.desk.proc):
            return
        if key == "banks" and not self.all_banks:
            full = True
        elif key == "back" and self.all_banks:
            full = False
        elif key == "effects":
            full = False
        elif key in ("dimmer", "color"):
            feature = 3 if key == "color" else 0
            # On a DIM-only selection the encoders cannot switch to Color.
            # Show its actual bank without changing the fixtures or the patch.
            full = not panels.available_groups(v.data)[feature][1]
            if not full:
                v.action("feature:" + str(feature))
        else:
            return
        v.blur()
        self._effects_screen = self.views.screen if key == "effects" else None
        self._all_banks = self.views.screen if full else None
        v.banks.prepare()
        if full and key in ("dimmer", "color"):
            v.banks.focus.top = feature + 1
        v.request()

    def draw(self, p, box):
        self._first_row = None
        if self.editing:
            self.editor(p, box)
            return
        if self.history:
            panels.history(p, self.v, box)
            return
        if self.quick:
            if self.quick in ("masters", "custom"):
                self.v.masters.draw(p, box, transient=True)
                return
            if self.quick == "playbacks":
                self.v.play.draw(p, self.v, box)
                return
            if self.quick == "phaser":
                self.v.phase.draw(p, box)
                return
            if self.quick in ("selection", "dmx", "spread"):
                getattr(self.v, self.quick).draw(p, box)
                return
            if self.quick == "color":
                self.v.color.draw(p, box, transient=True)
                return
            x, y, r, b = box
            height = 33 * p.scale
            panels.heading(
                p,
                (x, y, r, y + height),
                TITLES[self.quick],
                "blank",
                (("screen:done", "×", 43, False),),
                "grid",
            )
            self.v.macros.draw(p, (x, y + height, r, b))
            return
        v = self.v
        if self.preset_tabs:
            box = self._preset_bar(p, box)
        elif self.views.workspace:
            x,y,r,b = box
            bottom = y + min(max(29, round(35*p.scale)), (b-y)*.2)
            edge = max(x+(r-x)*.54, r-max(120,round(162*p.scale)))
            p.box(x,y,r,bottom,BAR)
            p.txt(x+14*p.scale,(y+bottom)/2,self.views.slots[self.views.active].name,WHITE,15,"w",True,edge-x-22*p.scale)
            p.button((edge,y,r,bottom),"screen:customize","Edit View",fg=CYAN,bold=True,
                     tip=f"Personnaliser les fenêtres et les raccourcis de la vue {self.views.active}")
            self.frames.tools(p,(x,y,edge,bottom))
            box = (x,bottom,r,b)
        self.box = box
        x, y, r, b = box
        p.box(x, y, r, b, v.display.background)
        banks = getattr(v, "banks", None)
        if banks and banks.prepare():
            visible = self.frames.panes[0]
            region = self.frames.begin(p,visible,box,TITLES["banks"])
            banks.draw(p,region,0)
            self.frames.finish(p,box,TITLES["banks"])
            self.frames.preview(p)
            banks.overlay(p, box)
            return
        if self.all_banks:
            banks.draw(p, box, 1)
            banks.overlay(p, box)
            return
        if self.preset_home and any(w.kind == "bank_dynamic" and w.y == 0 and w.h == 1 for w in self.views.panes):
            # Retain the single strip used by previously saved layouts.
            height = min(87, max(46, round(77*p.scale)), (r-x-34)/5, (b-y)*.32)
            self._first_row = y + round(height)
        # Gaps are real grid cells. Only an empty cell opens the window selector.
        if sum(w.w * w.h for w in self.views.panes) != COLS * ROWS:
            for i in range(COLS):
                for j in range(ROWS):
                    if free(self.views.panes,i,j,1,1):
                        cells = ((i,j,1),)
                    else:
                        cells = ((half(i*2+di),half(j*2+dj),.5)
                                 for di in (0,1) for dj in (0,1)
                                 if self.views.at(half(i*2+di),half(j*2+dj)) is None)
                    for col,row,step in cells:
                        a, t, c, d = self.rect(col,row,step,step)
                        p.circle(a + 4, t + 4, 1, DIM, DIM)
                        p.region(f"empty:{col}:{row}", (a, t, c, d), "Add Window")
        for w in self.views.panes:
            region = self.rect(w.x, w.y, w.w, w.h)
            p.region("blank", region, "")
            outside = region
            region = self.frames.begin(p,w,region,TITLES[w.kind])
            if w.kind in BANK_TYPES or w.kind == "banks":
                banks.draw(p, region, w.id)
            elif w.kind in BANKS:
                panels.pool(p, v, region, BANKS[w.kind])
            elif w.kind == "fixture":
                v.sheet.draw(p, region)
            elif w.kind == "sequence":
                v.cues.draw(p, region)
            elif w.kind == "color":
                v.color.draw(p, region, pane=w)
            elif w.kind == "dimmer":
                dimmer_cards(p, v, region)
            elif w.kind == "viewpool":
                self.pool(p, region, w.kind)
            elif w.kind == "preset_keys":
                v.quickeys.for_bank(w.key_bank).draw(p, region)
            elif w.kind == "quickeys":
                v.quickeys.draw(p, region)
            elif w.kind == "xkeys":
                self.pool(p, region, w.kind)
            elif w.kind in (
                "selection",
                "dmx",
                "content",
                "layout",
                "spread",
                "recipes",
                "timeline",
                "patch",
                "mapper",
                "swatches",
            ):
                getattr(v, w.kind).draw(p, region)
            elif w.kind == "history":
                panels.history(p, v, region)
            elif w.kind == "phaser":
                v.phase.draw(p, region)
            elif w.kind == "help":
                v.draw_help(p, region)
            elif w.kind == "macro":
                v.macros.draw(p, region)
            elif w.kind == "stage" and getattr(v, "stage", None) is not None:
                v.stage.draw(p, v, region)
            elif w.kind == "playbacks" and getattr(v, "play", None) is not None:
                v.play.draw(p, v, region)
            else:
                key = "rail:3D" if w.kind == "stage" else "rail:Playbacks"
                p.button(region, key, "Open " + TITLES[w.kind], True, size=18)

            if self.frames.finish(p,outside,TITLES[w.kind]):
                continue
            a, t, c, d = region
            # A small handle occupies only the bottom-right corner of a control.
            if c - a > 68 * p.scale and d - t > 40 * p.scale:
                for k in (5, 9, 13):
                    p.line(
                        c - k * p.scale,
                        d - 2 * p.scale,
                        c - 2 * p.scale,
                        d - k * p.scale,
                        color=DIM,
                        w=max(1, p.scale),
                    )
                p.region(
                    "resize:" + str(w.id),
                    (c - 14 * p.scale, d - 14 * p.scale, c, d),
                    "Glisser pour redimensionner",
                )
        if self.preview:
            kind, col, row, width, height, ok = self.preview
            if 0 <= col < COLS and 0 <= row < ROWS:
                rect = self.rect(col, row, min(width, COLS - col), min(height, ROWS - row))
                p.box(*rect, "", GREEN if ok else RED, 3)
        self.frames.preview(p)
        if self.views.screen in self.views.modified:
            a, t, c, d = box
            p.box(a, t, a + min(81 * p.scale, (c - a) * 0.23), t + 2, YELLOW)
        if banks:
            banks.overlay(p, box)

    def pool(self, p, box, kind):
        v = self.v
        x, y, r, b = box
        s = p.scale
        xkeys = kind == "xkeys"
        p.box(*box, BLACK)
        codes = (*range(291, 299), *range(191, 199)) if xkeys else tuple(range(1, MAX_SLOTS + 1))
        rows = max(1, min(5, int((b - y) / (53 * s))))
        columns = max(2, min(len(codes) + 1, int((r - x) / (72 * s))))
        width, height = (r - x) / columns, min(108 * s, (b - y) / rows)
        count = rows * columns - 1
        pages = math.ceil(len(codes) / count)
        page = self.keybank.get(kind, 0) % pages
        for i in range(count + 1):
            a = x + (i % columns) * width
            t = y + (i // columns) * height
            c, d = a + width, t + height
            if not i:
                p.bevel(a + 1, t + 1, c - 1, d - 1, BAR)
                p.box(a + 3, t + 1, c - 3, t + 3, YELLOW)
                p.txt((a + c) / 2, (t + d) / 2 - 6 * s, TITLES[kind], WHITE, 14, bold=True, width=width - 6)
                p.txt(
                    (a + c) / 2,
                    (t + d) / 2 + 10 * s,
                    f"{page+1} / {pages}" if pages > 1 else "Edit",
                    SOFT,
                    11,
                    width=width - 6,
                )
                key = "poolpage:" + kind if pages > 1 else ("xkey:editor" if xkeys else "view:views")
                p.region(key, (a, t, c, d), "Page suivante" if pages > 1 else "Éditer")
                continue
            index = page * count + i - 1
            if index >= len(codes):
                p.bevel(a + 1, t + 1, c - 1, d - 1, EMPTY)
                continue
            n = codes[index]
            if xkeys:
                obj = v.macros.shortcut(n)
                key, title, active, tip = obj.key, obj.caption, obj.enabled, obj.tip
            else:
                view = self.views.slots.get(n)
                key, title, active, tip = (
                    "slot:" + str(n),
                    view.name if view else "",
                    n == self.views.active,
                    f"View {n}",
                )
            p.bevel(
                a + 1,
                t + 1,
                c - 1,
                d - 1,
                SELECT if active else KEY if title else EMPTY,
                4,
                YELLOW if active else LINE,
            )
            p.txt(
                a + 7 * s,
                t + min(height * 0.25, 11 * s),
                n,
                YELLOW if active else SOFT,
                12,
                "w",
                width=width - 10,
            )
            p.txt((a + c) / 2, (t + d) / 2 + 6 * s, title, YELLOW if active else WHITE, 13, width=width - 8)
            p.region(key or "blank", (a, t, c, d), tip)

    def rect(self, x, y, w, h):
        a, t, c, d = self.box
        def edge(row):
            if self._first_row is None:
                return t + (d-t)*row/ROWS
            if row < 1:
                return t + (self._first_row-t)*row
            return self._first_row + (d-self._first_row)*(row-1)/(ROWS-1)
        return (
            round(a + (c - a) * x / COLS) + 1,
            round(edge(y)) + 1,
            round(a + (c - a) * (x + w) / COLS) - 1,
            round(edge(y+h)) - 1,
        )

    def position(self, x, y):
        a, t, c, d = self.box
        if self._first_row is None:
            row = ROWS * (y - t) / (d - t)
        elif y < self._first_row:
            row = (y - t) / (self._first_row - t)
        else:
            row = 1 + (ROWS - 1) * (y - self._first_row) / (d - self._first_row)
        return COLS * (x - a) / (c - a),row

    def cell(self,x,y):
        return tuple(map(math.floor,self.position(x,y)))

    def fine_cell(self,x,y,prefer=(0,0)):
        # Rounding a grid rectangle to physical pixels can make its centre
        # land a fraction of a pixel to either side of the half-cell seam.
        def axis(value,side):
            whole = math.floor(value)
            if abs(value-whole-.5) < .018:
                return whole + .5 if type(side) is float else whole
            return half(math.floor(value*2))
        return tuple(axis(n,p) for n,p in zip(self.position(x,y),prefer))

    def drawn(self,sx,sy,x,y):
        dx,dy = self.position(x,y)
        # At a cell centre the two endpoints take opposite halves, including
        # when only one of the axes is drawn backwards.
        if self.empty_origin is not None:
            ox,oy = self.position(*self.empty_origin)
            start = self.fine_cell(*self.empty_origin,(.5 if dx < ox else 0,.5 if dy < oy else 0))
            if self.views.at(*start) is None:
                sx,sy = start
        tx,ty = self.fine_cell(x,y,(0 if dx < sx else .5,0 if dy < sy else .5))
        return tuple(canonical(n) for n in
                     (min(sx,tx),min(sy,ty),abs(tx-sx)+.5,abs(ty-sy)+.5))

    def resized(self,pane,x,y):
        tx,ty = self.fine_cell(x,y,(.5,.5))
        w,h = tx-pane.x+.5,ty-pane.y+.5
        if pane.kind in WHOLE_SIZE:
            return math.ceil(w),math.ceil(h)
        return canonical(w),canonical(h)

    def editor(self, p, box):
        if self.composer.active:
            return self.composer.draw(p,box)
        x, y, r, b = box
        s = p.scale
        hh = round(39 * s)
        p.box(x, y, r, b, BLACK)
        title = f"Edit View   ·   Display {self.views.screen}"
        if self.views.active:
            title += "   " + str(self.views.active) + "   " + self.views.slots[self.views.active].name
        panels.heading(
            p,
            (x, y, r, y + hh),
            title,
            "blank",
            (
                ("screen:displays", "Displays", 82, False),
                ("screen:empty", "New", 65, False),
                ("screen:remove", "Delete", 76, False),
                ("screen:reset", "Defaults", 88, False),
                ("screen:store", "Store View", 115, True),
                ("screen:done", "Close", 72, False),
            ),
            "eye",
        )
        y += hh
        pane_width = min(122 * s, (r - x) * 0.17)
        p.button((x, y, x + pane_width, y + hh), "screen:more", "More  ›", True, size=14)
        p.button((r - pane_width, y, r, y + hh), "screen:reload", "Reload Views", size=13)
        items = list(TITLES.items())
        limit = max(1, int((r - x - 2 * pane_width) / (95 * s)))
        pages = math.ceil(len(items) / limit)
        begin = self.toolbox % pages * limit
        for j, (key, name) in enumerate(items[begin : begin + limit]):
            width = (r - x - 2 * pane_width) / limit
            a = x + pane_width + j * width
            caption = "History" if key == "history" else name
            p.button(
                (a, y, a + width, y + hh),
                "kind:" + key,
                caption,
                key == self.kind,
                edge=BLUE if key == self.kind else "",
                size=13,
            )
        y += hh
        self.box = (x, y, r, b - round(31 * s))
        p.region("screen:grid", self.box, "Glisser depuis une case vide pour créer une fenêtre")
        for i in range(COLS):
            for j in range(ROWS):
                a, t, c, d = self.rect(i, j, 1, 1)
                p.box(a, t, c, d, EMPTY if (i + j) % 2 else DARK)
                p.line(a + 2, t + 6, a + 2, t + 2, a + 6, t + 2, color=LINE)
        for w in self.views.panes:
            a, t, c, d = self.rect(w.x, w.y, w.w, w.h)
            color = YELLOW if self.selected == w.id else SOFT
            p.bevel(a, t, c, d, KEY, 4, color if self.selected == w.id else LINE)
            p.box(a + 2, t + 2, c - 2, t + min(25 * s, (d - t) * 0.41), BAR)
            p.icon(ICONS.get(w.kind, "grid"), a + 15 * s, t + 13 * s, 16 * s, color)
            p.txt(a + 29 * s, t + 13 * s, TITLES[w.kind], color, 13, "w", True, c - a - 37 * s)
            if d - t > 51 * s:
                p.txt((a + c) / 2, (t + d) / 2 + 11 * s, f"{w.w} × {w.h}", SOFT, 14)
            p.region("pane:" + str(w.id), (a, t, c, d), "Déplacer " + TITLES[w.kind])
            for k in (5, 10, 15):
                p.line(c - k * s, d - 4 * s, c - 4 * s, d - k * s, color=color, w=1.5 * s)
            p.region("resize:" + str(w.id), (c - 26 * s, d - 26 * s, c, d), "Redimensionner")
        message = (
            self.alert
            or "Glisse dans la grille pour ajouter une fenêtre. Déplace-la ou tire son angle inférieur droit."
        )
        if self.preview:
            kind, col, row, w, h, valid = self.preview
            color = GREEN if valid else RED
            low1, low2 = min_size(kind, w)
            message = f"{TITLES[kind]}   ·   {w} × {h}   ·   minimum {low1} × {low2}"
            if not valid:
                message += "   ·   Emplacement occupé ou taille incorrecte"
            if 0 <= col < COLS and 0 <= row < ROWS:
                a, t, c, d = self.rect(col, row, min(w, COLS - col), min(h, ROWS - row))
                p.box(a + 1, t + 1, c - 1, d - 1, "", color, 3)
        p.txt(x + 8, b - 15 * s, message, RED if self.alert else SOFT, 14, "w", width=r - x - 18)

    def press(self, key, x, y):
        if self.composer.active:
            return self.composer.press(key,x,y)
        if not key or not self.box or (self.quick or self.history):
            return False
        if not self.editing and self.frames.press(key,x,y):
            return True
        if not self.editing and key.startswith("empty:"):
            self.selected = None
            if self.frames.enabled:
                self.empty_basis = self.frames.stamp()
                if self.empty_basis is None:
                    return True
            origin = self.fine_cell(x,y)
            if self.views.at(*origin) is not None:
                # A rounded pixel near the seam may belong to the wrong half.
                name,_,area = self.v.paint.hit(x,y)
                if name!=key:
                    return True
                a,t,r,b = area
                origin = self.fine_cell((a+r)/2,(t+b)/2)
            self.empty_origin = x,y
            self.gesture = "empty", *origin, self.box
            self.alert = ""
            return True
        if not (
            key.startswith("resize:") or self.editing and (key == "screen:grid" or key.startswith("pane:"))
        ):
            return False
        kind, _, ident = key.partition(":")
        self.selected = int(ident) if ident else None
        self.gesture = kind, *self.cell(x, y), self.box
        self.alert = ""
        self.v.request()
        return True

    def motion(self, x, y):
        if self.composer.active:
            return self.composer.motion(x,y)
        if self.frames.motion(x,y):
            return True
        if not self.gesture:
            return False
        op, sx, sy, box = self.gesture
        if op=="empty" and self.empty_basis is not None and self.empty_basis != self.frames.stamp():
            self.cancel()
            self.v.request()
            return True
        tx, ty = self.cell(x, y)
        if box != self.box or not (0 <= tx < COLS and 0 <= ty < ROWS):
            self.preview = None
        else:
            if op == "empty":
                col,row,w,h = self.drawn(sx,sy,x,y)
                self.preview = ("empty", col, row, w, h, free(self.views.panes, col, row, w, h))
                self.v.request()
                return True
            if self.selected:
                pane = self.views.pane(self.selected)
                kind, col, row, w, h = pane.kind, pane.x, pane.y, pane.w, pane.h
                if op == "resize":
                    w,h = self.resized(pane,x,y) if pane.fine else (tx-col+1,ty-row+1)
                else:
                    col += tx - sx
                    row += ty - sy
            else:
                kind = self.kind
                col, row = min(sx, tx), min(sy, ty)
                w, h = abs(tx - sx) + 1, abs(ty - sy) + 1
                if sx == tx and sy == ty:
                    w, h = min_size(kind)
            valid = self.views.fits(kind, col, row, w, h, ignore=self.selected)
            self.preview = (kind, col, row, w, h, valid) if w > 0 and h > 0 else None
        self.v.request()
        return True

    def release(self, x, y):
        if self.composer.active:
            return self.composer.release(x,y)
        if self.frames.release(x,y):
            return True
        if not self.motion(x, y):
            return False
        preview = self.preview
        self.cancel()
        if preview:
            kind, col, row, w, h, valid = preview
            if kind == "empty":
                self.v.windows.add(col, row, *(() if max(w,h)<=1 else (w,h)))
                return True
            if not valid:
                self.alert = "Taille ou position impossible. Libère des cases ou déplace la fenêtre."
                if not self.editing:
                    self.v.reject(self.alert)
            elif self.selected:
                old = self.views.pane(self.selected)
                if (col, row, w, h) != (old.x, old.y, old.w, old.h):
                    self.views.edit(self.selected, x=col, y=row, w=w, h=h)
            else:
                self.selected = self.views.add(kind, col, row, w, h).id
        self.v.request()
        return True

    def plateau_loaded(self, original):
        """Only the explicit exercise may recall the local Preset view at startup."""
        v, m = self.v, self.views
        if (m.stamp is not original or m.modified or m.screen != 1 or m.targets(2) != (1,)
                or m.slots[2].name != PRESET_HOME.name or not m.slots[2].panes
                or v.modal or v.focused or v.keys or v.guard.active or v.displays.extra
                or self.quick or self.alert or self.editing or self.history or self.composer.active):
            return
        self.choose(2)

    def choose(self, n, touch=False):
        self.cancel()
        if touch:
            self.v.windows.button(n)
        elif n in self.views.slots:
            self.v.windows.recall(n)
        else:
            self.v.windows.store(n)

    def store(self, n):
        self.v.windows.store(n)

    def action(self, key):
        if key == "blank":
            return True
        try:
            if self.frames.action(key):
                return True
            if key == "screen:customize":
                self.composer.open()
            elif key.startswith("slot:"):
                self.choose(int(key[5:]), True)
            elif key.startswith("screen:preset:"):
                self._preset_action(key[14:])
            elif key in ("rail:Playbacks", "rail:Mix", "rail:Custom"):
                kind = {"rail:Playbacks": "playbacks", "rail:Mix": "masters", "rail:Custom": "custom"}[key]
                close = self.quick == kind
                self.leave()
                self.v.keys = False
                self.v.section.latched = False
                if not close:
                    self.quick = kind
            elif key in ("bar:picker", "bar:macros", "bar:selection", "bar:dmx", "bar:grid", "bar:phaser"):
                kind = {
                    "bar:picker": "color",
                    "bar:macros": "macro",
                    "bar:selection": "selection",
                    "bar:grid": "spread",
                    "bar:phaser": "phaser",
                    "bar:dmx": "dmx",
                }[key]
                close = kind == self.quick
                self.leave()
                self.v.keys = False
                self.v.section.latched = False
                if not close and not self.uses(kind):
                    self.quick = kind
            elif key == "view:views":
                self._all_banks = None
                self.quick = None
                self.history = False
                self.alert = ""
                self.v.keys = False
                if self.editing:
                    self.leave()
                else:
                    self.editing = True
            elif key.startswith("empty:"):
                _, col, row = key.split(":")
                self.v.windows.add(int(col), int(row))
            elif key == "screen:displays":
                self.v.windows.display()
            elif key == "screen:reload":
                self.views.reload_saved()
                self.alert = "Boutons relus. Les brouillons restent en place."
            elif key == "screen:more":
                self.toolbox += 1
                self.alert = (
                    "Choisis un type, puis dessine sa fenêtre. En dehors de l’éditeur, touche une zone vide."
                )
            elif key.startswith("poolpage:"):
                kind = key[9:]
                self.keybank[kind] = self.keybank.get(kind, 0) + 1
            elif key.startswith("kind:"):
                self.kind = key[5:]
                self.alert = ""
                self.selected = None
            elif key == "screen:done":
                self.leave()
            elif key == "screen:remove":
                if self.selected is not None:
                    self.views.remove(self.selected)
                    self.selected = None
                    self.alert = ""
                else:
                    self.alert = "Sélectionne la fenêtre à supprimer."
            elif key == "screen:empty":
                self.v.windows.empty()
            elif key == "screen:store":
                self.target = "store" if self.target != "store" else None
                self.alert = "Store View   ·   Choisis un bouton de vue à droite." if self.target else ""
            elif key == "screen:reset":
                self.v.windows.defaults()
            elif key == "cmd:history":
                self.quick = None
                self.v.keys = False
                self.history = not self.history
                self.editing = False
                self.target = None
            elif key.startswith("view:") and key[5:] in SHORTCUTS:
                self.choose(SHORTCUTS.index(key[5:]) + 1)
            else:
                return False
        except (ValueError, OSError) as exc:
            self.alert = str(exc)
            self.v.reject("Vues · " + self.alert)
        self.v.request()
        return True
