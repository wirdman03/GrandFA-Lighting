"""Attribute groups, programmer marks and per-layer readout of the Fixture Sheet."""

from dataclasses import dataclass
import math

if __package__:
    from . import surface_panels as panels
    from .surface_layers import LIVE_LAYERS, PAGES, PROGRAM_TIMES
    from .surface_layer_view import LayerFeed
    from .surface_speed import READOUTS
    from .surface_data import ATTRS, FIXTURES, RGBW_ATTRS, EMITTER_ATTRS, level, sampled
    from .surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, RED, PURPLE, CYAN, KEY, SELECT, LINE
else:
    import surface_panels as panels
    from surface_layers import LIVE_LAYERS, PAGES, PROGRAM_TIMES
    from surface_layer_view import LayerFeed
    from surface_speed import READOUTS
    from surface_data import ATTRS, FIXTURES, RGBW_ATTRS, EMITTER_ATTRS, level, sampled
    from surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, RED, PURPLE, CYAN, KEY, SELECT, LINE

CAP = "#9999a4"
CHIP = "#696972"
RULER = "#1b1b1d"
VALUE = "#1f1f24"
SELECTED = "#2c2b33"
NOTE = "#b5b5bc"
GAP = "#070709"
GROUPS = {
    "DIM": "Dimmer",
    "PAN": "PanTilt",
    "TILT": "PanTilt",
    "R": "RGB",
    "G": "RGB",
    "B": "RGB",
    "W": "RGB",
    "A": "Color",
    "LIME": "Color",
    "UV": "Color",
    "ZOOM": "Focus",
    "FOCUS": "Focus",
    "C": "CMY",
    "M": "CMY",
    "Y": "CMY",
}
TITLES = {"PAN": "P", "TILT": "T", "DIM": "Dim", "ZOOM": "Zoom"}
LAYER_LABELS = (
    ("OUTPUT", "Output"),
    ("DMX", "DMX"),
    ("LIVEABS", "CueAbs"),
    ("LIVEREL", "CueRel"),
    ("ABSOLUTE", "Absolute"),
    ("RELATIVE", "Relative"),
    ("FADE", "Fade"),
    ("DELAY", "Delay"),
    ("PFADE", "P.Fade"),
    ("PDELAY", "P.Delay"),
    ("SPEED", "Speed"),
    ("MEASURE", "Measure"),
    ("PHASE", "Phase"),
    ("ACCEL", "Accel"),
    ("DECEL", "Decel"),
    ("TRANSITION", "Transition"),
    ("WIDTH", "Width"),
    ("GRIDPOS", "GridPos"),
    ("CUEABS", "StoredAbs"),
    ("CUEREL", "StoredRel"),
    ("SPEEDREL", "SpeedRel"),
    ("MEASUREREL", "MeasRel"),
    ("PHASEREL", "PhaseRel"),
    ("ACCELREL", "AccelRel"),
    ("DECELREL", "DecelRel"),
    ("TRANSITIONREL", "TransRel"),
    ("WIDTHREL", "WidthRel"),
)
LABELS = dict(LAYER_LABELS)
SHORT_LAYER = {"ABSOLUTE":"Abs", "RELATIVE":"Rel", "TRANSITION":"Trans", "TRANSITIONREL":"Tr.Rel",
               "MEASURE":"Meas", "MEASUREREL":"M.Rel", "WIDTHREL":"W.Rel", "SPEEDREL":"S.Rel",
               "PHASEREL":"Ph.Rel", "ACCELREL":"A.Rel", "DECELREL":"D.Rel", "GRIDPOS":"Grid", "CUEABS":"St.Abs", "CUEREL":"St.Rel",
               "LIVEABS":"C.Abs", "LIVEREL":"C.Rel", "PDELAY":"P.Dly", "PFADE":"P.Fd"}
CUE_MODES = {"CUEABS", "CUEREL", "FADE", "DELAY"}
HIGHLIGHTS = {"ABSOLUTE": RED, "RELATIVE": PURPLE, "FADE": "#44c15c", "DELAY": "#ed9048", "PHASE": "#a9d857"}
STEP_UNITS = ("Both", "Step 1", "Step 2", "Follow")
SHEET_UNITS = ("Auto", "Percent", "DMX", "16 Bit")
SLOPES = ("ACCEL", "DECEL", "ACCELREL", "DECELREL")
STEP_LAYERS = (*SLOPES, "WIDTH", "WIDTHREL", "TRANSITION")
HIGHLIGHTS.update(ACCEL="#97dc8b", DECEL="#ee9ead", ACCELREL="#97dc8b", DECELREL="#ee9ead")
HIGHLIGHTS.update(WIDTH="#77dfd3", WIDTHREL="#77dfd3", TRANSITION="#ffbb6f")
HIGHLIGHTS.update(PFADE=HIGHLIGHTS["FADE"], PDELAY=HIGHLIGHTS["DELAY"])
COLORS = {"R": "#ee9a9e", "G": "#9cd48a", "B": "#96b8e8"}


@dataclass
class Sweep:
    stamp: tuple
    start: int
    group: tuple
    ids: tuple = ()
    moved: bool = False


class FixtureSheet:
    def __init__(self, v, dimmer=False):
        self.v = v
        self.dimmer = dimmer
        self.prefix = "dimmer:" if dimmer else "sheet:"
        self.selection_only = self.active_only = self.by_feature = False
        self.layer = "ABSOLUTE" if dimmer else "OUTPUT"
        self.enriched = False
        self.show_layers = True
        self.readout = "Auto"
        self.columns_limit = 0
        self.detail = LayerFeed(self)
        self.speed_unit = READOUTS[0]
        self.step_readout = 0
        self.ranges = []
        self.cells = []
        self.tips = []
        self.drag = None
        self.toolbar = 0
        self.time_column = 0
        self.time_step = len(ATTRS)

    @property
    def mode(self):
        return ("Dimmer+" if self.enriched else "Channel") if self.v.cards else "Fixture"

    @property
    def unit(self):
        return self.v.unit if self.readout == "Auto" else self.readout

    def begin(self):
        self.time_step = len(ATTRS)
        self.ranges.clear()
        self.cells.clear()
        self.tips.clear()

    def cancel(self):
        self.drag = None

    def stamp(self):
        v = self.v
        return (
            v.process,
            v.context(),
            # Sweeps finish before the surface checks its single-tap signature.
            v.displays.line_revision if hasattr(v, "displays") else v.entry.get(),
            v.data.revision if v.live else None,
            self.layer,
            v.screen.views.panes,
            tuple(f.id for f in v.extension.fixtures()) if self.dimmer else (),
            v.cards,
            self.selection_only,
            self.active_only,
        )

    def press(self, key, x, y, state):
        if not key or not key.startswith("fixture:") or not self.v.live or self.v.entry.get().strip():
            return
        for group in self.ranges:
            for i, (ident, area) in enumerate(group):
                if key == "fixture:" + str(ident) and contains(area, x, y):
                    self.drag = Sweep(self.stamp(), i, group)
                    return

    def motion(self, x, y):
        if self.drag is None:
            return False
        d = self.drag
        i = next((i for i, (_, a) in enumerate(d.group) if contains(a, x, y)), None)
        if i != d.start:
            d.moved = True
        if d.moved:
            if i is None:
                d.ids = ()
            else:
                step = 1 if i >= d.start else -1
                d.ids = tuple(d.group[n][0] for n in range(d.start, i + step, step))
            self.v.request()
        return True

    def release(self, x, y):
        if self.drag is None:
            return False
        self.motion(x, y)
        d, self.drag = self.drag, None
        if not d.moved:
            return False
        v = self.v
        v.focused = None
        if d.ids and d.stamp == self.stamp() and d.group in self.ranges and v.live and not v.modal:
            v.send("SELECT " + " ".join(map(str, d.ids)))
        v.request()
        return True

    def inspect(self, x, y):
        v = self.v
        if not v.live or v.modal or v.keys or v.screen.editing or v.entry.get().strip():
            return
        for bounds, ident, attr, cell in self.cells:
            if contains(bounds, x, y):
                if self.layer in PROGRAM_TIMES:
                    v.reject("Lecture seule · régler le temps individuel avec les encodeurs du programmeur.")
                    return
                if cell and cell.sequence:
                    v.desk.open_tracking(cell.sequence, cell.origin)
                    return
                if cell and cell.source == "LIMIT":
                    v.reject("Limite de lecture. Réduire la charge ou consulter le suivi de la séquence.")
                    return
                fixtures = v.data.fixtures + (v.extension.fixtures() if self.dimmer else ())
                if not any(f.id == ident and f.rank for f in fixtures):
                    v.reject("Sélectionne le projecteur avant d’éditer ses valeurs.")
                elif self.layer in CUE_MODES:
                    v.desk.open_parts()
                elif self.layer in ("OUTPUT", "DMX", "ABSOLUTE", "RELATIVE"):
                    v.relative = self.layer == "RELATIVE"
                    v.input_code(attr)
                else:
                    v.desk.open_pattern()
                return

    def action(self, key):
        if not key.startswith(self.prefix):
            return False
        op = key[len(self.prefix) :]
        if op == "selection":
            self.selection_only = not self.selection_only
        elif op == "programmer":
            self.active_only = not self.active_only
        elif op == "feature":
            self.by_feature = not self.by_feature
            self.time_column = 0
        elif op == "page" and self.layer in PROGRAM_TIMES:
            # Read all seven columns of a page locally before requesting the next one.
            current = self.detail.current()
            if current and self.time_column + self.time_step < len(current.attrs):
                self.time_column += self.time_step
            else:
                self.time_column = 0
                self.detail.action(op)
        elif op == "step_readout" and self.layer in STEP_LAYERS:
            length = len(STEP_UNITS)
            if self.step_readout == 2 and self.editing_step() <= 2:
                length -= 1
            self.step_readout = (self.step_readout + 1) % length
        elif op == "readout" and self.readout != "Auto":
            self.readout = SHEET_UNITS[(SHEET_UNITS.index(self.readout) + 1) % len(SHEET_UNITS)]
        elif op == "rate_readout":
            self.speed_unit = READOUTS[(READOUTS.index(self.speed_unit) + 1) % len(READOUTS)]
        elif op == "scroll":
            self.toolbar += 1
        elif op in LABELS:
            self.time_column = 0
            self.layer = op
            self.detail.reset()
        else:
            self.detail.action(op)
        self.v.request()
        return True

    @staticmethod
    def _time_layout(w):
        # Keep enough width for an exact u32 duration with units.
        labels = [("FID", 56)]
        if w >= 390:
            labels.insert(0, ("Name", 103))
        if w >= 680:
            labels.append(("Patch", 76))
        space = w - 21 - sum(weight for _, weight in labels)
        return labels, max(1, int(space / 105))

    def editing_step(self):
        t = self.v.timing
        return t.step if t.is_step else 0

    def read_step(self):
        return self.editing_step() if self.step_readout == 3 else self.step_readout

    def step_label(self):
        if self.step_readout == 3 and self.editing_step():
            return f"→ Step {self.editing_step()}"
        return STEP_UNITS[self.step_readout]

    def step_caption(self, cell):
        index = self.read_step()
        if not index:
            return cell.text
        if cell.slopes:
            if index > cell.slope_count:
                pin = dict(cell.slopes.pins).get(index)
                return pin.label()+"*" if pin else "—"
            value = cell.slopes.at(index).label()
        elif cell.widths:
            widths = cell.widths
            pin = widths.pinned(index)
            if index > widths.count:
                return widths.amount(pin)+"%*" if pin else "—"
            if pin and widths.fixed(index):
                return widths.amount(pin)+"%"
            return widths.state.title() if widths.state != "ON" else "Auto"
        elif cell.steps:
            if index > len(cell.steps):
                return "—"
            value = cell.steps[index-1]
        else:
            return cell.text
        return value if value == "Off" else value+"%"

    def header(self, p, box, capacity):
        v = self.v
        a, y, r, b = box
        h = b - y
        s = p.scale
        w = (r - a) / s
        page = v.data
        p.box(a, y, r, b, CAP)
        cols = [("fixture:grid", "Sheet Mode", self.mode, 76, v.cards)]
        if w >= 570:
            cols.append(("sheet:feature", "Feature", "Sort", 68, self.by_feature))
        if w >= 495:
            cols.append(("sheet:selection", "Filter", "Selection", 75, self.selection_only))
        if w >= 430:
            cols.append(("sheet:programmer", "Prog", "Only", 56, self.active_only))
        if w >= 710:
            cols.append(("universe", "Universe", str(v.universe), 69, False))
        timed = self.layer in PROGRAM_TIMES and not v.cards
        if w >= 371 and not timed and (v.cards or self.layer not in ("MEASURE", "MEASUREREL")):
            if self.layer in ("SPEED", "SPEEDREL") and not v.cards:
                cols.append(("sheet:rate_readout", "Readout", self.speed_unit, 79, False))
            elif self.layer in STEP_LAYERS and not v.cards:
                cols.append(("sheet:step_readout", "Steps", self.step_label(), 79, False))
            else:
                unit_key = "fixture:unit" if self.readout == "Auto" else "sheet:readout"
                cols.append((unit_key, "Readout", self.unit, 79, False))
        if w < 330 or (timed and w < 372):
            cols = []
        if timed:
            _, n = self._time_layout(min(w, r - a))
            self.time_step = min(self.time_step, n)
            first = self.time_column + 1
            last = min(self.time_column + n, len(PAGES[self.detail.page]))
            label = f"Col {first}" if first == last else f"{first}–{last}"
            # Preserve the complete layer name and Blind state on narrow
            # displays, including fonts wider than those on a Mac.
            if w < 182:
                label = str(first) if first == last else f"{first}–{last}"
                width = 42
            else:
                width = 57
            cols.append(("sheet:page", label, self.detail.page_label(), width, False))
        elif not v.cards and self.layer not in ("OUTPUT", "GRIDPOS") and w >= 372:
            cols.append(("sheet:page", "Page", self.detail.page_label(), 57, False))
        while cols and sum(col[3] for col in cols) + 202 > w:
            remove = next(
                (i for i, c in enumerate(cols) if c[0] not in ("sheet:page", "fixture:grid") and not c[4]),
                None,
            )
            if remove is None:
                break
            del cols[remove]
        arrow = 24 if timed and w < 200 else 33
        cols.extend((("fixture:prev", "", "◀", arrow, False), ("fixture:next", "", "▶", arrow, False)))
        for key, label, value, width, active in reversed(cols):
            l = r - width * s
            p.box(l, y, r - 1, b, SELECT if active else CHIP)
            if label:
                if label=="Sheet Mode" and p.face(10).measure(label)>r-l-5:
                    label="Sheet"
                p.txt((l + r) / 2, y + h * 0.26, label, "#dedee5", 10, width=r - l - 5)
                p.box(r - 10 * s, y + 3, r - 4 * s, y + 7 * s, YELLOW if active else KEY)
            p.txt(
                (l + r) / 2,
                y + h * (0.69 if label else 0.5),
                value,
                YELLOW if active else WHITE,
                13,
                width=r - l - 4,
            )
            p.region(key, (l, y, r, b), label + " " + value)
            r = l
        if self.layer == "OUTPUT" and r - a >= 388*s:
            p.button((r-127*s, y+1, r-2, b-1), "fixture:add", "+ Fixture", False, WHITE,
                     "Insert New Fixtures", size=13, bg=CHIP, bold=True)
            r -= 129*s
        title = "Output" if v.cards else LABELS[self.layer]
        if v.cards and self.enriched:
            title += " · " + panels.FEATURES[v.feature][0]
        if not v.cards and self.layer in CUE_MODES and page:
            title += f"  {page.sequence}:" + str(page.active or "–")
        if timed and r - a < 145 * s:
            x = a + 4 * s
            if r - a >= 83 * s:
                p.icon("logo", a + 12 * s, y + h * 0.52, 16 * s, BLACK)
                x = a + 24 * s
        else:
            p.icon("logo", a + 15 * s, y + h * 0.52, 18 * s, BLACK)
            p.icon("lamp", a + 37 * s, y + h * 0.52, 18 * s, WHITE)
            x = a + 56 * s
        info = ""
        if page:
            extent = f"{v.start+1}–{min(v.start+capacity,page.total)}" if page.total else "0"
            info = (
                f"{page.selected} {'Fixture' if page.selected == 1 else 'Fixtures'} Selected   ·   " if page.selected else ""
            ) + f"U{v.universe}    {extent} / {page.total}"
        heading = title if timed and r - x < 125 * s else "Fixture: " + title
        size = 14
        if v.cards:
            if p.face(size, True).measure(heading) > r-x-5:
                heading = title
            while size > 10 and p.face(size, True).measure(heading) > r-x-5:
                size -= 1
            if self.enriched and p.face(size, True).measure(heading) > r-x-5:
                heading, info = "Output", panels.FEATURES[v.feature][0]
        if timed:
            if page and page.blind:
                info = "BLIND" if r - x < 170 * s else "BLIND · " + info
            while size > 9 and p.face(size, True).measure(heading) > r - x - 5:
                size -= 1
        p.txt(x, y + h * 0.315, heading, BLACK, size, "w", True, width=r - x - 5)
        if timed and page and page.blind and r - x < 90 * s:
            p.txt(x, y + h * 0.736, "BLIND", BLACK, 10, "w", True, width=r - x - 3)
        else:
            p.circle(x + 3 * s, y + h * 0.75, 3 * s, YELLOW if page and page.selected else CHIP, CHIP)
            p.txt(x + 11 * s, y + h * 0.736, info, BLACK, 11, "w", width=r - x - 16 * s)
        p.region("fixturecfg:open", (a, y, r, b), "Fixture Sheet Settings · présentation, filtres et couches")

    def layers(self, p, box):
        x, y, r, b = box
        w = (r - x) / p.scale
        items = LAYER_LABELS
        count = max(2, min(len(items), int(w / 58)))
        if count < len(items):
            count = max(2, int((w - 38) / 56))
            pages = math.ceil(len(items) / count)
            start = (self.toolbar % pages) * count
            p.button(
                (r - 38 * p.scale, y, r, b), self.prefix + "scroll", "›", size=17, tip="Couches suivantes"
            )
            r -= 38 * p.scale
            items = items[start : start + count]
        width = (r - x) / count
        for i, (layer, title) in enumerate(items):
            a = x + i * width
            hot = self.layer == layer
            p.bevel(a, y, a + width - 1, b, SELECT if hot else "#383840", 3)
            if layer in HIGHLIGHTS:
                p.box(a + 3, y, a + width - 4, y + 2, HIGHLIGHTS[layer])
            p.circle(a + width - 7, y + 4, 2, YELLOW if hot else KEY, LINE)
            label = title
            if layer in SHORT_LAYER and p.face(12).measure(title) > width-5:
                label = SHORT_LAYER[layer]
            size = 11 if p.face(12).measure(label)>width-5 else 12
            p.txt(a + width / 2, (y + b) / 2, label, YELLOW if hot else WHITE, size, width=width - 5)
            p.region(
                self.prefix + layer,
                (a, y, a + width, b),
                {
                    "LIVEABS": "Séquence gagnante · absolu",
                    "LIVEREL": "Séquence gagnante · relatif",
                    "DMX": "Octets DMX de sortie · grossier / fin",
                    "ACCEL": "Accélération en quittant chaque pas absolu",
                    "DECEL": "Décélération à l’arrivée sur chaque pas absolu",
                    "ACCELREL": "Accélération en quittant chaque pas relatif",
                    "DECELREL": "Décélération à l’arrivée sur chaque pas relatif",
                    "PFADE": "Programmeur · fondu individuel en ms",
                    "PDELAY": "Programmeur · délai individuel en ms",
                    "FADE": "Cue sélectionnée · fondu en ms",
                    "DELAY": "Cue sélectionnée · délai en ms",
                    "CUEABS": "Cue sélectionnée · absolu",
                    "CUEREL": "Cue sélectionnée · relatif",
                }.get(layer, title),
            )

    def draw(self, p, box):
        v = self.v
        x, y, r, b = box
        s, data = p.scale, v.data
        w = (r - x) / s
        h = (b - y) / s
        cap = min(38 * s, (b - y) * 0.25)
        strip = min(33 * s, (b - y) * 0.2) if self.show_layers and not v.cards and h >= 184 else 0
        lines = 34 if self.layer in LIVE_LAYERS else 24
        rows = max(1, int(((b - y - cap - strip) / s - 48) / lines))
        cols = max(1, min(8, int(w / 117)))
        if v.cards and self.enriched:
            cols = min(cols, v.sheet_settings.card_columns(p, r - x))
        if self.columns_limit:
            cols = min(cols, self.columns_limit)
        elif 4 < cols < 8 and h > 420:
            cols = 4
        card_rows = max(1, min(4, int((h - cap / s) / (109 if self.enriched else 76))))
        capacity = min(FIXTURES, cols * card_rows if v.cards else rows)
        v.visible = min(v.visible, capacity)
        self.header(p, (x, y, r, y + cap), capacity)
        y += cap
        p.box(x, y, r, b, BLACK)
        if strip:
            self.layers(p, (x, b - strip, r, b - 1))
            b -= strip
        fixtures = data.fixtures[:capacity] if data else ()
        if self.selection_only:
            fixtures = tuple(fx for fx in fixtures if fx.rank)
        if self.active_only:
            # SURFACE monitors the primary attributes and dedicated white. An
            # active time on an auxiliary page is also proof of an active value.
            extra = self.detail.current() if self.layer in PROGRAM_TIMES and not v.cards else None
            timed = {row.id for row in extra.rows if any(c and c.active for c in row.values)} if extra else set()
            fixtures = tuple(fx for fx in fixtures if fx.id in timed or any(z & 5 for z in fx.cells))
        if not fixtures:
            if data and data.fixtures:
                for op, label, on in (
                    ("selection", "Filter Selection", self.selection_only),
                    ("programmer", "Prog Only", self.active_only),
                ):
                    if on:
                        p.button(
                            (x + 4, y + 4, r - 4, min(b, y + 40 * s)), "sheet:" + op, "×   " + label, True
                        )
                        y += 41 * s
            else:
                message = v.warning or ("No fixtures in this universe" if data else "Waiting for engine")
                p.txt((x + r) / 2, y + (b - y) * 0.31, message, SOFT, 14, width=r - x - 12)
                if data:
                    if r-x >= 232*s:
                        length = min((r-x)/2 - 6, 164*s)
                        mid = (x+r)/2
                        top, bottom = (b+y)/2, min(b, (b+y)/2 + 39*s)
                        p.button((mid-length, top, mid-length*.29, bottom), "rail:Patch", "Patch…")
                        p.button((mid-length*.29, top, mid+length, bottom), "fixture:add",
                                 "Insert New Fixtures" if length >= 125*s else "+ Fixture", True, size=13)
                        return
                    length = min((r - x) / 2 - 6, 80 * s)
                    p.button(
                        (
                            (x + r) / 2 - length,
                            (b + y) / 2,
                            (x + r) / 2 + length,
                            min(b, (b + y) / 2 + 36 * s),
                        ),
                        "rail:Patch",
                        "Patch…",
                        True,
                    )
            return
        if v.cards:
            draw_cards = v.sheet_settings.cards if self.enriched else self.cards
            self.ranges.append(draw_cards(p, (x, y, r, b), fixtures, cols))
            return
        extra = None
        if self.layer != "OUTPUT":
            extra = self.detail.current()
            if not extra:
                text = self.detail.note
                p.txt((x + r) / 2, (y + b) / 2, text or "…", SOFT, 13, width=r - x - 12)
                return
        self.ranges.append(self.rows(p, (x, y, r, b), fixtures, extra))

    def cards(self, p, box, fixtures, columns):
        v = self.v
        x, y, r, b = box
        s = p.scale
        rows = max(1, math.ceil(len(fixtures) / columns))
        cw, ch = (r - x) / columns, min(201 * s, (b - y) / rows)
        group = []
        for i, fx in enumerate(fixtures):
            a, t = x + (i % columns) * cw, y + (i // columns) * ch
            selected = fx.rank > 0
            p.bevel(
                a + 2,
                t + 2,
                a + cw - 2,
                t + ch - 2,
                "#3e3e46" if selected else "#19191f",
                5,
                YELLOW if selected else "#24242a",
            )
            p.txt(a + 8 * s, t + 14 * s, fx.id, YELLOW if selected else WHITE, 14, "w", True, width=cw * 0.5)
            p.txt(
                a + cw - 8 * s, t + 14 * s, fx.name or fx.mode, SOFT, 12, "e", width=cw - (25 + 9 * len(str(fx.id))) * s
            )
            c = min(cw * 0.6, ch * 0.39)
            mx, my = a + cw / 2, t + ch * 0.485
            p.box(mx - c / 2, my - c * 0.39, mx + c / 2, my + c * 0.39, panels.colour(fx), LINE)
            level = fx.values[0]
            p.txt(
                mx,
                t + ch - 16 * s,
                panels.readout(level, self.unit),
                YELLOW if selected else WHITE,
                15,
                bold=selected,
            )
            self.region(p, fx, (a, t, a + cw, t + ch), group)
        return tuple(group)

    def tip(self, x, y, default):
        return next((tip for area, tip in self.tips if contains(area, x, y)), default)

    def region(self, p, fx, box, group):
        group.append((fx.id, box))
        if self.drag and fx.id in self.drag.ids:
            p.box(*box, "", YELLOW)
        p.region(
            "fixture:" + str(fx.id),
            box,
            f"Fixture {fx.id} · {fx.name or fx.mode} · DMX {self.v.universe}.{fx.address:03d}",
        )

    def output_attrs(self):
        data = self.v.data
        # Dimmer+ indexes both levels and markers using this *wire* order.
        # Never shift UV into an unused LIME or White position.
        if data and any(n is not None for f in data.fixtures for n in f.values[len(RGBW_ATTRS):]):
            return EMITTER_ATTRS
        if data and any(level(f.values, "W") is not None for f in data.fixtures):
            return RGBW_ATTRS
        return ATTRS

    def columns(self, w, extra):
        v = self.v
        width = 192 if self.layer == "GRIDPOS" else 60
        labels = [("Name", 108), ("FID", 56)]
        if w >= 570:
            labels.extend((("IDType", 80), ("Patch", 80)))
        elif w >= 392:
            labels.append(("Patch", 80))
        if self.layer == "GRIDPOS":
            if w < 335:
                labels = [("FID", 56)]
            return labels + [("XYZ", width)]
        available = list(extra.attrs if extra else self.output_attrs())
        colors = []
        if not extra and "UV" in available:
            colors = [name for name in ("R", "G", "B", "W", "A", "LIME", "UV")
                      if any(level(f.values, name) is not None for f in v.data.fixtures)]
            available = ["DIM", "PAN", "TILT", *colors, "ZOOM"]
        elif not extra and "W" in available:
            available.remove("W")
            available.insert(available.index("B")+1, "W")
        if self.by_feature or (w < 570 and self.layer not in PROGRAM_TIMES):
            order = panels.FEATURES[v.feature][1]
            available.sort(key=lambda a: a not in order)
        if self.layer in PROGRAM_TIMES:
            labels, n = self._time_layout(w)
            first = self.time_column if self.time_column < len(available) else 0
            return labels + [(a, 105) for a in available[first:first+n]]
        if w < 365:
            labels = [("FID", 52)]
        # With Color first, keep the dedicated emitters together, including
        # those at zero. Keep FID and patch when they fit.
        group = len(colors) if colors and available[0] in colors else 0
        if group or (not extra and available[:4] == ["R", "G", "B", "W"]):
            minimum = (group or 4) * (57 if w >= 700 else 52)
            for field in ("IDType", "Name", "Patch"):
                if w - sum(weight for _, weight in labels) >= minimum:
                    break
                labels = [col for col in labels if col[0] != field]
        space = w - sum(weight for _, weight in labels)
        if self.layer in SLOPES and not self.read_step():
            width = 97
        n = max(1, int(space / (width if width > 60 else 57 if w >= 700 else 52)))
        if group and n < group and space >= 31 * group:
            # Give the last channels (particularly UV) the swatch's space
            # before dropping a level. FID keeps a full numeric column too.
            return [("FID", width)] + [(a, width) for a in colors]
        for attr in available[:n]:
            pad = 23 if attr in ("R", "PAN") else 0
            labels.append((attr, width + pad))
        return labels

    def rows(self, p, box, fixtures, extra):
        v = self.v
        s = p.scale
        x, y, r, b = box
        w = (r - x) / s
        gutter = min(w / 14, 21) * s
        # Preserve the three signs at small scales where Tk clamps fonts to 10 px.
        physical = self.layer == "GRIDPOS" or self.layer in PROGRAM_TIMES
        columns = self.columns(min(w, r - x) if physical else w, extra)
        extended = not extra and any(k in ("A", "LIME", "UV") for k, _ in columns)
        if extended:
            gutter = min(gutter, (r-x)/20)
        origin = x + gutter
        stride = (r - origin) / sum(width for _, width in columns)
        edges = [origin]
        for name, width in columns:
            edges.append(edges[-1] + width * stride)
        hh = min(47 * s, (b - y) * 0.36)
        p.box(x, y, r, y + hh - 1, RULER)
        last_group = None
        for i, (name, _) in enumerate(columns):
            a, z = edges[i : i + 2]
            group = GROUPS.get(name, "")
            if group != last_group or not group:
                last = i + 1
                if group:
                    while last < len(columns) and GROUPS.get(columns[last][0]) == group:
                        last += 1
                p.line(a, y, a, y + hh, color=BLACK)
                p.txt(
                    (a + edges[last]) / 2,
                    y + hh * 0.26,
                    "RGBW" if group == "RGB" and any(key == "W" for key, _ in columns[i:last])
                    else group or ("GridPos" if name == "XYZ" else name),
                    YELLOW if group == "RGB" else WHITE,
                    12,
                    width=edges[last] - a - 4,
                )
            last_group = group
            if group or name == "XYZ" or name not in ("Name", "FID", "IDType", "Patch"):
                p.txt(
                    (a + z) / 2,
                    y + hh * 0.73,
                    "X / Y / Z" if name == "XYZ" else TITLES.get(name, name),
                    COLORS.get(name, SOFT),
                    10/s if extended and name == "LIME" and z-a < 34 else 12,
                    width=z - a - 2,
                )
            if name == "Patch":
                p.region("universe", (a, y, z, y + hh), "Choisir l’univers")
        y += hh
        step = min((35 if self.layer in LIVE_LAYERS else 25) * s, (b - y) / len(fixtures))
        p.box(x, y, x + gutter, b, "#151518")
        details = {row.id: row for row in extra.rows} if extra else {}
        group = []
        for i, fx in enumerate(fixtures):
            top = y + i * step
            end = top + step - 1
            mid = (top + end) / 2
            selected = bool(fx.rank)
            fill = SELECTED if selected else RULER
            p.box(x, top, x + gutter - 1, end, SELECT if selected else KEY)
            if selected:
                p.txt(x + gutter / 2, mid, fx.rank, YELLOW, 10, width=gutter - 2)
            if any(k & 5 for k in fx.cells):
                p.box(x + gutter - 2, top + 1, x + gutter, end, RED)
            for j, (name, _) in enumerate(columns):
                a, z = edges[j : j + 2]
                if name in ("Name", "FID", "IDType", "Patch"):
                    caption = {
                        "Name": fx.name or fx.mode + " " + str(fx.id),
                        "FID": fx.id,
                        "IDType": "Fixture",
                        "Patch": f"{v.universe}.{fx.address:03d}",
                    }[name]
                    p.box(a, top, z - 1, end, fill)
                    text = YELLOW if selected else WHITE if name in ("Name", "FID") else SOFT
                    if name == "Name" and any(k & 5 for k in fx.cells):
                        p.line(a + 1, top + 2, a + 16 * s, top + 2, color=RED, w=2)
                    if extended and name == "FID" and p.face(13).measure(str(caption)) > z-a-10:
                        p.txt((a+z)/2, mid, caption, text, 10/s, width=z-a-.5)
                        continue
                    p.txt(z - 5, mid, caption, text, 13, "e", width=z - a - 10)
                    continue
                if name == "XYZ":
                    grid = details[fx.id].grid
                    if grid is not None:
                        p.box(a, top, z - 1, end, VALUE)
                        room = z - a - 4
                        caption = "  /  ".join(map(str, grid))
                        size = 13
                        if p.face(size).measure(caption) > room:
                            caption = "/".join(map(str, grid))
                            while size > 8 and p.face(size).measure(caption) > room:
                                size -= 1
                        p.txt((a + z) / 2, mid, caption, WHITE, size, width=room)
                        tip = " · ".join(f"{axis} {n}" for axis, n in zip("XYZ", grid))
                        self.tips.append(((a, top, z, end), tip))
                    continue
                output = sampled(fx.values)
                attr = output.index(name) if name in output else None
                code = fx.values[attr] if attr is not None else None
                mark = fx.cells[attr] if attr is not None else 0
                ink = NOTE
                bg = VALUE
                cell = None
                if extra:
                    cell = details[fx.id].values[extra.attrs.index(name)]
                    if cell is None:
                        if self.layer in PROGRAM_TIMES and (attr is None or code is not None):
                            bounds = (a, top, z, end)
                            p.box(*bounds, VALUE)
                            p.txt((a + z) / 2, mid, "—", DIM, 12, width=z - a - 4)
                            self.tips.append((bounds, f"{name} · Aucun temps individuel lu"))
                        continue
                    if cell.velocity:
                        unit = "Measure" if self.layer in ("MEASURE","MEASUREREL") else self.speed_unit
                        caption = cell.velocity.readout(unit)
                    elif self.layer in STEP_LAYERS:
                        caption = self.step_caption(cell)
                    else:
                        caption = cell.text
                    if (
                        self.layer in ("ABSOLUTE", "RELATIVE", "CUEABS", "CUEREL", *LIVE_LAYERS)
                        and type(cell.value) is int
                    ):
                        caption = ("-" if cell.value < 0 else "") + panels.readout(abs(cell.value), self.unit)
                    if self.layer in PROGRAM_TIMES:
                        ink = HIGHLIGHTS[self.layer] if cell.active else "#c3d5f1"
                        if not cell.active:
                            bg = "#303647"
                        mark = 0
                    elif self.layer not in ("ABSOLUTE", "RELATIVE"):
                        ink = HIGHLIGHTS.get(self.layer, SOFT)
                        mark = 0
                    elif cell.active is not None:
                        mark = (1 if cell.active else 2) * (4 if "REL" in self.layer else 1)
                elif code is not None:
                    caption = panels.readout(code, self.unit)
                else:
                    continue
                if mark:
                    active = bool(mark & 5)
                    bg = ("#81161a" if mark & 1 else "#602762") if active else "#303647"
                    ink = WHITE if active else "#c3d5f1"
                p.box(a, top, z, end, bg)
                if mark & 5:
                    p.line(
                        a + 1,
                        top + 1,
                        min(z - 1, a + 14 * s),
                        top + 1,
                        color=RED if mark & 1 else PURPLE,
                        w=2,
                    )
                if mark & 12:
                    p.line(z - 3, top + 3, z - 3, end - 2, color=PURPLE, w=2)
                bounds = (a, top, z, end)
                self.cells.append((bounds, fx.id, name, cell))
                if cell:
                    if cell.source == "LIMIT":
                        ink = YELLOW
                        description = "Lecture partielle · plafond de calcul"
                    elif cell.sequence is not None:
                        source = f"{cell.sequence}:{cell.origin}"
                        ink = "#76f3ad" if cell.mode == "HTP" else CYAN
                        if cell.releasing:
                            ink = "#ffc888"
                        state = " · sortie en cours" if cell.releasing else ""
                        description = f"{source}   {cell.mode} P{cell.priority}{state} · {cell.value} · clic droit pour le suivi"
                        if step >= 27 * s:
                            p.txt((a + z) / 2, mid - 6 * s, source, ink, 10, width=z - a - 4)
                            mid_value = mid + 7 * s
                        else:
                            mid_value = mid
                        p.txt((a + z) / 2, mid_value, caption, WHITE, 12, width=z - a - 4)
                        self.tips.append((bounds, description))
                        continue
                    elif self.layer in PROGRAM_TIMES:
                        status = "actif" if cell.active else "inactif"
                        description = f"{name} · Programmeur · {LABELS[self.layer]} · {cell.text} · {status}"
                    elif cell.slopes:
                        description = (f"{name} · {LABELS[self.layer]} · {cell.source} · "
                                       f"{cell.slopes.summary(cell.slope_count)}")
                    elif cell.widths:
                        description=f"{name} · {cell.source} · {cell.widths.overview()}"
                    elif cell.steps and self.layer in SLOPES:
                        first, second = cell.steps
                        description = f"{name} · {LABELS[self.layer]} · Step 1 {first}   ·   Step 2 {second}   ·   P proportionnel / F libre"
                    elif cell.steps:
                        first, second = cell.steps
                        unit = "du battement" if self.layer == "WIDTH" else "du pas"
                        description = f"{name} · Step 1 {first} %   ·   Step 2 {second} % {unit}"
                    elif cell.velocity:
                        description = f"{name} · {cell.source} · {cell.velocity.detail()}"
                    elif cell.slots:
                        description = "DMX   " + "  ·  ".join(
                            f"{v.universe}.{slot:03d}  =  {byte}"
                            for slot, byte in zip(cell.slots, cell.octets)
                        )
                        ink = CYAN if len(cell.octets) == 2 else WHITE
                    elif cell.origin is not None:
                        description = f"{extra.sequence}:{cell.origin}   Part {cell.part}  ·  {cell.provenance or cell.source}"
                        if cell.origin != extra.cue:
                            ink = PURPLE
                    else:
                        description = f"{name} · {cell.source} · {cell.text}"
                    self.tips.append((bounds, description))
                if not extra and name == "DIM" and code is not None:
                    p.box(a, top, a + 4 * s, end, BLACK)
                    if code:
                        p.box(a + 1, end - (end - top) * code / 65535, a + 4 * s, end, SOFT)
                    a += 4 * s
                if not extra and name == "PAN" and code is not None and z - a > 62 * s:
                    q = min(21 * s, step - 1)
                    p.box(a, top, a + q, end, BLACK)
                    p.line(a + q / 2, top, a + q / 2, end, color="#715e23")
                    p.line(a, mid, a + q, mid, color="#715e23")
                    tilt = fx.values[2]
                    if tilt is not None:
                        p.circle(
                            a + 2 + (q - 4) * code / 65535,
                            top + 2 + (end - top - 4) * tilt / 65535,
                            1.5,
                            YELLOW,
                            YELLOW,
                        )
                    a += q
                if not extra and name == "R" and z - a > 60 * s:
                    q = min(21 * s, step - 1)
                    p.box(a, top, a + q - 1, end, panels.colour(fx))
                    a += q
                size = 12
                room = z - a - (.5 if extended else 4)
                if self.layer in PROGRAM_TIMES or (extended and room < 40 * max(1, s)):
                    while size > 9 and p.face(size).measure(caption) > room:
                        size -= 1
                p.txt((a + z) / 2, mid, caption, ink, size, width=room)
            self.region(p, fx, (x, top, r, end + 1), group)
        return tuple(group)


def contains(area, x, y):
    a, t, c, d = area
    return a <= x < c and t <= y < d
