"""Selection Grid · consultation, marquage et transformations après aperçu."""

from bisect import bisect_left
from copy import copy
from dataclasses import dataclass, replace
import time

if __package__:
    from . import gridview
    from .selection_tools import TOOLS, PAGES, arrange
    from .surface_grid_setup import GridSetup, TIMEOUT
    from .surface_paint import BLACK, DARK, EMPTY, KEY, BAR, SELECT, WHITE, SOFT, DIM, YELLOW, CYAN
else:
    import gridview
    from selection_tools import TOOLS, PAGES, arrange
    from surface_grid_setup import GridSetup, TIMEOUT
    from surface_paint import BLACK, DARK, EMPTY, KEY, BAR, SELECT, WHITE, SOFT, DIM, YELLOW, CYAN


RULER = "#1b1b1d"
TTL = 1.55
MAX_LINE = 3_000_000  # 65 535 appareils et autant de groupes
RETRY = (0.3, 0.9)

@dataclass(frozen=True)
class Axis:
    first: int
    step: int
    count: int

    def index(self, value):
        return (value - self.first) // self.step

    def label(self, index):
        return self.first + index * self.step


def _axis(low, high, focus, room, limit, zoom):
    """Afficher des intervalles contigus, y compris les trous, ou cadrer le repère."""
    count = min(limit, max(3, int(room)))
    if zoom:
        return Axis(max(-65535 if low < 0 else 0, min(focus - count // 2, 65536 - count)), 1, count)
    extent = max(high - low + 1, count)
    step = (extent + limit - 1) // limit
    count = (extent + step - 1) // step
    return Axis(min(low, 65536 - extent), step, count)


class Grid:
    """Ordre de sélection du moteur, distinct des rangs de répartition."""

    def __init__(self, line, page):
        if (
            not line.startswith("OK ")
            or len(line) > MAX_LINE
            or not line.isascii()
            or not line.isprintable()
            or line.count(" ") > page.selected + 15
            or line.count(",") > 65534
            or line.count("@") != 4 * page.selected
        ):
            raise ValueError("Relevé incomplet")
        view = gridview.snapshot(line.split(" ")[3:], 0)
        self._populate(view.points)
        if (
            view.revision != page.revision
            or view.blind != page.blind
            or len(self.order) != page.selected
            or not self.order
            or self.order[0] != page.first
            or any(f.rank != self.rank.get(f.id, 0) for f in page.fixtures)
        ):
            raise ValueError("Sélection ou révision différente")
        self.spread = view.spread

    def _populate(self, points):
        self.points = points
        self.order = tuple(points)
        self.rank = {ident: i for i, ident in enumerate(self.order, 1)}
        self.planes = {}
        for ident, (_, _, z) in self.points.items():
            self.planes.setdefault(z, []).append(ident)
        self.levels = sorted(self.planes)
        self._index()

    def _index(self):
        self.at = {xyz: ident for ident, xyz in self.points.items()}
        self.minimum = tuple(min(p[a] for p in self.points.values()) for a in (0, 1))
        self.maximum = tuple(max(p[a] for p in self.points.values()) for a in (0, 1))
        self.cache = None

    def transformed(self, tool):
        points, spread = arrange(self, tool)
        result = copy(self)
        result._populate(points)
        result.spread = spread
        return result

    def layout(self, focus, width, height, zoom, *, compact=False):
        """Au plus 32 × 16 cases. Ne jamais allouer une matrice de 65 536²."""
        x, y, z = self.points[focus]
        cols = max(1, min(32, int(width / (40 if compact else 56))))
        rows = max(1, min(16, int(height / 21)))
        key = (z, cols, rows, int(width / 82), int(height / 55), focus if zoom else None)
        if self.cache and key == self.cache[0]:
            return self.cache[1]
        ids = self.planes[z]
        if zoom:
            ax = _axis(self.minimum[0], 0, x, width / 82, cols, True)
            ay = _axis(self.minimum[1], 0, y, height / 55, rows, True)
            cells = {}
            for j in range(ay.count):
                for i in range(ax.count):
                    ident = self.at.get((ax.label(i), ay.label(j), z))
                    if ident:
                        cells[i, j] = (ident, 1)
        else:
            xs = [self.points[i][0] for i in ids]
            ys = [self.points[i][1] for i in ids]
            ax = _axis(min(xs), max(xs), x, width / 82, cols, False)
            ay = _axis(min(ys), max(ys), y, height / 55, rows, False)
            cells = {}
            for ident, xx, yy in zip(ids, xs, ys):
                pos = ax.index(xx), ay.index(yy)
                first, n = cells.get(pos, (ident, 0))
                cells[pos] = first, n + 1
        result = ax, ay, cells
        self.cache = key, result
        return result


@dataclass(frozen=True)
class _Transform:
    anchor: int
    marked: frozenset
    command: str
    label: str
    grid: Grid

    @property
    def points(self):
        return self.grid.points


class _Setup(GridSetup):
    """Même ticket de geste, contrôle de révision et relecture que pour une translation."""

    def valid(self):
        return super().valid() and (
            not isinstance(self.move, _Transform) or getattr(self.v.screen, "preset_home", False)
        )

    def undo(self):
        if isinstance(self.move, _Transform):
            self.cancel()
        else:
            super().undo()

    def action(self, op):
        if isinstance(self.move, _Transform):
            if op in ("cancel", "setup") or op.startswith("apply:"):
                super().action(op)
            return True
        if not op.startswith("tool:"):
            return super().action(op)
        tool = op[5:]
        if self.active or tool not in TOOLS or not getattr(self.v.screen, "preset_home", False):
            return True
        self.begin()
        if not self.valid():
            return True
        label, command = TOOLS[tool]
        if command is None:
            return super().action(tool)
        try:
            preview = self.source.grid.transformed(tool)
        except ValueError as exc:
            self.cancel()
            self.notice, self.until = str(exc), time.monotonic() + TIMEOUT
            return True
        self.anchor = self.reader.focus
        self.marked = frozenset(self.source.order)
        self.move = _Transform(self.anchor, self.marked, command, label, preview)
        return True

    def _apply(self, key):
        move = self.move
        super()._apply(key)
        if isinstance(move, _Transform) and self.pending and self.pending.move is move:
            # Compare the re-read against the requested order as well as
            # positions. Linearize can change the first FID and every rank.
            self.pending.source = replace(self.pending.source, spread=move.grid.spread,
                                          order=move.grid.order)

def _glyph(p, tool, x, y, side, enabled):
    """Traits dans un carré de 24 unités, indépendants des polices installées."""
    u = side / 24
    ink, accent = (WHITE, YELLOW) if enabled else (DIM, DIM)
    pen = max(1, 1.6 * u)

    def path(*xy, color=ink):
        p.line(*(v * u + (x if i % 2 == 0 else y) for i, v in enumerate(xy)), color=color, w=pen)

    if tool in ("flipx", "flipy"):
        def trace(*xy, **options):
            if tool == "flipy":
                xy = tuple(xy[i ^ 1] for i in range(len(xy)))
            path(*xy, **options)
        trace(0, -10, 0, 10, color=accent)
        for d in (-1, 1):
            trace(3*d, -8, 10*d, 8, 3*d, 8, 3*d, -8)
    elif tool in ("cw", "ccw"):
        d = 1 if tool == "cw" else -1
        p.arc(x, y, 8*u, 0 if d == 1 else 180, 270*d, ink, pen)
        path(4*d, -4, 8*d, 0, 11*d, -5, color=accent)
    elif tool in ("number", "rows", "columns"):
        def arrow(d):
            if tool == "columns":
                path(d,-9,d,9)
                path(d-3,5,d,9,d+3,5,color=accent)
            else:
                path(-9,d,9,d)
                path(5,d-3,9,d,5,d+3,color=accent)
        for d in ((-5,) if tool == "number" else (-7,0,7)):
            arrow(d)
        if tool == "number":
            p.txt(x,y+6*u,"FID",ink,10,bold=True,width=side+7)
    elif tool in ("left","center","right"):
        for i, span in enumerate((20,12,16,10)):
            start = -10 if tool == "left" else 10-span if tool == "right" else -span/2
            path(start,i*5-8,start+span,i*5-8, color=accent if i==0 else ink)
    elif tool == "transpose":
        path(-8,-9,-8,8,8,8)
        path(-1,-6,6,1)
        path(6,-4,6,1,1,1,color=accent)
        path(0,-1,-2,-7,4,-7,color=accent)
    elif tool in ("twice", "half"):
        p.txt(x,y,"×2" if tool == "twice" else "÷2",ink,15,bold=True,width=side+6)
    elif tool == "gaps":
        for d in (-1,1):
            path(10*d,-10,3*d,-3,9*d,-3)
            path(3*d,-10,3*d,-3,color=accent)
            path(10*d,10,3*d,3,9*d,3)
            path(3*d,10,3*d,3,color=accent)
    elif tool == "offset":
        path(-9,8,-9,-9,8,-9,color=accent)
        path(8,8,-4,-4,3,-4)
        path(-4,-4,-4,3)
    elif tool in ("balance","commit"):
        if tool == "commit":
            path(-6,-10,-10,-10,-10,10,-6,10,color=accent)
            path(6,-10,10,-10,10,10,6,10,color=accent)
            for dy in (-6,0,6):
                for dx in (-5,0,5):
                    path(dx-1,dy,dx+1,dy)
        else:
            for j,n in enumerate((1,2,3)):
                for i in range(n):
                    dx,dy=8*i-4*(n-1),j*7-7
                    path(dx-2,dy-1,dx+2,dy-1,dx+2,dy+1,dx-2,dy+1,dx-2,dy-1,
                         color=accent if abs(dx)<1 else ink)
    elif tool == "lasso":
        path(-10, -2, -10, -8, -4, -8)
        path(3, -8, 9, -8, 9, -3)
        path(-10, 3, -10, 8, -4, 8)
        path(1, 0, 10, 3, 6, 5, 4, 10, 1, 0, color=accent)
    else:
        path(-10, -4, 0, -9, 10, -4, 0, 1, -10, -4, color=accent)
        for n in (1, 6):
            path(-10, n, 0, n+5, 10, n)


class SelectionGrid:
    def __init__(self, v):
        self.v = v
        self.numbers = self.zoom = False
        self.tool_page = 0
        self.setup = _Setup(self)
        self._pixels = self._layout = None
        self.reset()
        canvas = getattr(v, "canvas", None)
        if canvas is not None:
            # Two Configure events may be coalesced into a single idle redraw.
            canvas.bind("<Configure>", self._configure, add="+")

    def _configure(self, event):
        pixels = event.width, event.height
        if self._pixels != pixels:
            self._pixels = pixels
            self._interrupt()

    def _interrupt(self):
        held = getattr(self.v, "focused", None)
        if held and (held[0] or "").startswith("selection:"):
            self.v.focused = None
        self.setup.resize()

    def reset(self):
        self.setup.reset()
        self.pulse = 0
        self._reset_read()

    def _reset_read(self):
        self.key = self.pending = self.grid = self.focus = None
        self.after = self.failures = self.next_large = 0
        self.note = ""

    def _context(self):
        v = self.v
        if (
            not v.live
            or v.data is None
            or v.keys
            or not (v.screen.uses("selection") or v.screen.uses("spread"))
            or v.process is None
            or v.process is not v.desk.proc
            or v.process.poll() is not None
        ):
            return None
        d = v.data
        return (
            v.process,
            v.context(),
            d.revision,
            d.selected,
            d.first,
            d.blind,
            tuple((f.id, f.rank) for f in d.fixtures),
        )

    def _matches(self, key):
        return self.key == key and (key is None or self.key[0] is key[0])

    def _failed(self, now, note):
        self.pending = None
        self.note = note
        self.failures += 1
        if self.failures <= len(RETRY):
            self.after = now + RETRY[self.failures - 1]
        self.v.request()

    def tick(self, now):
        key = self._context()
        if not self._matches(key):
            same = key and self.key and key[0] is self.key[0]
            focus = self.focus if same and key[3:] == self.key[3:] else None
            next_large = self.next_large if same else 0
            self._reset_read()
            self.key, self.focus, self.next_large = key, focus, next_large
            self.v.request()
        self.setup.tick(now)
        if self.setup.active and getattr(self.v,"encoders",False):
            stage=int(now*7)%10
            if stage!=self.pulse:
                self.pulse=stage
                self.v.request()
        if not key or not self.v.data.selected or self.grid or self.failures > len(RETRY):
            return
        if self.pending:
            sent = self.pending[0]
            if not sent <= now < sent + TTL:
                self._failed(now, "Pas de réponse")
            return
        if now < self.after:
            return
        # Une grande sélection peut produire plusieurs Mio. Espacer les lectures
        # lors d’une rafale de révisions, même si plusieurs pages SURFACE arrivent.
        if self.v.data.selected > 8192:
            if now < self.next_large:
                return
            self.next_large = now + 1
        tag = (next(gridview.REQUESTS) - 1) % (2**31 - 1) + 1
        self.pending = now, tag
        if not self.v.desk.poll_display(f"GRIDVIEW 0 {tag}"):
            self._failed(now, "Lecture indisponible")

    def receive(self, line):
        """Ne consommer que le ticket courant. L’éditeur et les autres vues partagent ce flux."""
        self.setup.receive(line)
        if not self.pending or not isinstance(line, str):
            return False
        sent, tag = self.pending
        if line[:32].split(" ", 3)[:3] not in (["OK", "GRIDVIEW", f"#{tag}"], ["ERR", "GRIDVIEW", f"#{tag}"]):
            return False
        self.pending = None
        now = time.monotonic()
        if not self._matches(self._context()):
            self.reset()
            self.v.request()
        elif not sent <= now < sent + TTL:
            self._failed(now, "Réponse tardive")
        else:
            try:
                grid = Grid(line, self.v.data)
            except ValueError:
                self._failed(now, "Grille à relire")
            else:
                if not self._matches(self._context()):
                    self.reset()
                    self.v.request()
                    return True
                self.grid = grid
                if self.focus not in grid.points:
                    self.focus = grid.order[0]
                self.note = ""
                self.setup.tick(now)
                self.v.request()
        return True

    def action(self, key):
        if not key or not key.startswith("selection:"):
            return False
        op = key[10:]
        if self.setup.active and not self.setup.valid():
            self.setup.invalidate()
            return True
        if self.v.modal or not self.key or not self._matches(self._context()):
            return True
        g = self.grid
        if self.setup.action(op):
            self.v.request()
            return True
        if op == "edit":
            self.v.desk.open_gridview()
        elif op == "retry" and not g and not self.pending:
            self.after = self.failures = 0
            self.note = ""
        elif g:
            if op in ("prev", "next"):
                i = g.rank[self.focus] - 1
                self.focus = g.order[(i + (1 if op == "next" else -1)) % len(g.order)]
            elif op in ("z-", "z+") and len(g.levels) > 1:
                i = bisect_left(g.levels, g.points[self.focus][2])
                z = g.levels[(i + (1 if op == "z+" else -1)) % len(g.levels)]
                self.focus = g.planes[z][0]
            elif op == "toolpage":
                self.tool_page = (self.tool_page + 1) % len(PAGES)
            elif op == "zoom":
                self.zoom = not self.zoom
            elif op == "labels":
                self.numbers = not self.numbers
            elif op.startswith(("locate:", "detail:")):
                ident = op[7:]
                if 0 < len(ident) <= 5 and ident.isascii() and ident.isdecimal() and int(ident) in g.points:
                    self.focus = int(ident)
                    if op.startswith("detail:"):
                        self.zoom = True
        self.v.request()
        return True

    def draw(self, p, box):
        # Monitor the common viewport, not the successive rectangles of two
        # Selection Grids in the same view. Scaling can change without a resize.
        a, t, r, b = box
        width, height = r - a, b - t
        screen = self.v.screen
        viewport = box if getattr(screen, "quick", None) else getattr(screen, "box", None)
        layout = viewport or (width, height), p.scale
        if self._layout is not None and layout != self._layout:
            self._interrupt()
        self._layout = layout
        p.box(*box, EMPTY)
        if width < 36 or height < 20:
            return
        if width < 235 or height < 122:
            p.txt((a + r) / 2, (t + b) / 2, "Selection Grid", SOFT, 11, width=width - 6)
            return
        scale = p.scale
        # Réserver le rail et huit colonnes utiles au fort grossissement.
        toolbar = getattr(screen, "preset_home", False) and width >= 450
        p.scale = min(max(0.94, scale), width / (480 if toolbar else 280), height / 145)
        try:
            self._draw(p, box)
        finally:
            p.scale = scale

    def _draw(self, p, box):
        a, t, r, b = box
        s = p.scale
        w, h = (r - a) / s, (b - t) / s
        live = self.key and self._matches(self._context())
        g = self.grid if live else None
        if g and self.setup.valid():
            if isinstance(self.setup.move, _Transform):
                self._preview(p, box, self.setup.move)
            else:
                self.setup.draw(p, box)
            return
        head = t + (38 if h >= 198 else 28) * s
        p.box(a, t, r, head, BAR)
        right = r
        frames = getattr(self.v.screen, "frames", None)
        if frames and frames.current:
            right -= frames.title(p, (a, t, r, head))
        title_width = (right - a) / s
        tight = title_width < 280

        def button(op, label, width, tip, enabled=True, active=False):
            nonlocal right
            left = right - width * s
            p.button(
                (left, t, right, head),
                "selection:" + op if enabled else "",
                label,
                active,
                fg=None if enabled else DIM,
                size=12,
                tip=tip,
            )
            right = left

        button("setup", "Setup", 46 if tight else 51, "Marquer et déplacer des appareils · Aperçu avant validation",
               bool(g) and not self.setup.pending)
        button("edit", "Edit", 35 if tight else 39, "Ouvrir l’éditeur de grille et de groupes", live)
        if g:
            x, y, z = g.points[self.focus]
            levels = len(g.levels)
            button(
                "zoom",
                ("−" if self.zoom else "+") if tight else ("Fit" if self.zoom else "Zoom"),
                26 if tight else 43,
                "Afficher le plan entier" if self.zoom else "Agrandir autour du repère",
                active=self.zoom,
            )
            button("z+", "Z+", 27, "Plan occupé suivant", levels > 1)
            if title_width >= 403:
                label = f"Z {z}"
                span = max((38 if title_width < 520 else 61) * s, p.face(12, True).measure(label) + 5)
                right -= span
                p.txt(right + span / 2, (t + head) / 2, label, WHITE, 12, bold=True)
            button("z-", "Z−", 27, "Plan occupé précédent", levels > 1)
        foot = b - (36 if w < 470 else 31) * s
        toolbar = getattr(self.v.screen, "preset_home", False) and r-a >= 450
        wide = toolbar and foot-head >= 175 and w >= 563 and (foot-head)/s >= 166
        if toolbar and not wide and title_width >= 420:
            button("toolpage", f"{self.tool_page+1}/{len(PAGES)}", 38,
                   "Barre d’outils · Page suivante", bool(g) and not self.setup.pending,
                   self.tool_page > 0)
        left = a + 7 * s
        if right - left > 242 * s:
            p.icon("grid", left + 10 * s, (t + head) / 2, 20 * s, WHITE)
            left += 26 * s
        title = "Selection Grid"
        size = 14 if right-left > 122*s else 11
        # Wide system fonts can exceed the compact title area. Leave every
        # button in place, borrowing four pixels from the title margin.
        if size == 11 and p.face(size, True).measure(title) > right - left - 4 * s:
            left -= 4 * s
            size = 10
        p.txt(left, (t + head) / 2, title, WHITE, size, "w", True, width=right - left - 4 * s)
        if live:
            n = self.v.data.selected
            left += p.face(size, True).measure(title) + 12 * s
            plural = "s" if n > 1 else ""
            count = f"{n} fixture{plural}"
            for label in (count + " sélectionnée" + plural, count, str(n)):
                if p.face(12, True).measure(label) <= right - left - 6 * s:
                    p.txt(left, (t + head) / 2, label, YELLOW if n else SOFT, 12, "w", True)
                    break
        plane_left = a
        if toolbar:
            plane_left = self._tools(p, (a, head, r, foot), g, wide)
        if not g:
            a = plane_left
            message = "Attente du moteur"
            if live:
                message = (
                    (self.note or "Lecture de la grille…") if self.v.data.selected else "Aucune sélection"
                )
            if live and self.failures > len(RETRY):
                mid = (a + r) / 2
                p.button(
                    (mid - 92 * s, (head + b) / 2 - 16 * s, mid + 92 * s, (head + b) / 2 + 16 * s),
                    "selection:retry",
                    message + " · Relire",
                    fg=YELLOW,
                    size=12,
                )
            else:
                p.txt((a + r) / 2, (head + b) / 2, self.setup.notice or message, SOFT, 13, width=r - a - 8)
            return
        p.box(a, foot, r, b, KEY)
        pad = 32 * s
        footer = r - (getattr(frames,"handle_side",0) if frames and frames.current else 0)
        for side, op, arrow in ((a, "prev", "‹"), (footer - pad, "next", "›")):
            p.button(
                (side, foot, side + pad, b),
                "selection:" + op,
                arrow,
                size=19,
                bg=BAR,
                tip="Déplacer le repère dans l’ordre de sélection, sans modifier le programmeur",
            )
        room = footer-a-2*pad-4
        blind = "PREVIEW" if self.v.data.blind else "BLIND" if getattr(self.v.data, "muted", False) else ""
        rank = f"#{g.rank[self.focus]}/{len(g.order)}"
        shorter = f"{blind} ID {self.focus} {rank}".lstrip()
        pos_width = room if w < 470 else min(room*.67, max(209*s,p.face(12).measure(shorter)+3))
        pos = self.setup.notice or f"{blind}   ID {self.focus}   ·   {rank}".lstrip()
        if not self.setup.notice and p.face(12).measure(pos) > pos_width:
            pos = shorter
        location = f"X {x}   Y {y}   Z {z}"
        if w < 470:
            p.txt((a + footer) / 2, foot + 10 * s, pos, YELLOW, 12, width=pos_width)
            p.txt((a + footer) / 2, b - 9 * s, location, SOFT, 11, width=room)
        else:
            p.txt(a + pad + 8 * s, (b + foot) / 2, pos, YELLOW, 12, "w", width=pos_width)
            if w >= 740:
                location += f"    ·    Axe {g.spread.axis}    Bloc {g.spread.block}    Ailes {g.spread.wings}"
            p.txt(footer - pad - 8 * s, (b + foot) / 2, location, SOFT, 12, "e", width=room-pos_width-18*s)
        self._plane(p, (plane_left, head, r, foot), g)

    def _tools(self, p, box, g, wide):
        a, t, r, b = box
        s = p.scale
        items = tuple(TOOLS) if wide else PAGES[self.tool_page]
        cols = 4 if wide else 2
        height = (b-t)/(5 if wide else 3)
        width = min(height*1.05, 59*s, (r-a-389*s)/cols)
        p.box(a, t, a + cols*width + 2, b, BLACK)
        captions = height >= 49*s and width >= 50*s
        held = getattr(self.v, "focused", None)
        for i, tool in enumerate(items):
            label, cmd = TOOLS[tool]
            x, y = a + (i % cols)*width, t + (i // cols)*height
            enabled = bool(g and not self.setup.pending)
            if enabled and cmd:
                if tool in ("flipx","flipy"):
                    axis = int(tool == "flipy")
                    enabled = g.minimum[axis] != g.maximum[axis]
                elif tool in ("cw","ccw"):
                    enabled = g.minimum != g.maximum
                elif tool in ("twice", "half"):
                    enabled = g.minimum[0] != g.maximum[0]
            name = "selection:tool:" + tool
            active = enabled and held and held[0] == name
            p.bevel(x+1,y+1,x+width-1,y+height-1, SELECT if active else KEY if enabled else DARK, 3)
            size = min(width-6,height-6,27*s)
            show = captions and p.face(11).measure(label) <= width-4
            _glyph(p,tool,x+width/2,y+height/2-(8*s if show else 0),size,enabled)
            if show:
                p.txt(x+width/2,y+height-11*s,label,SOFT if enabled else DIM,11,width=width-4)
            if enabled:
                if cmd:
                    tip = label + " · Aperçu de toute la sélection, tous plans Z"
                elif tool == "lasso":
                    tip = "Lasso · Marquer un rectangle dans Setup"
                else:
                    tip = "Marquer tout le plan Z dans Setup"
                p.region(name,(x,y,x+width,y+height),tip)
        return a + cols*width + 2

    def _preview(self, p, box, move):
        a, t, r, b = box
        s = p.scale
        grid, setup = move.grid, self.setup
        top, foot = t + 30*s, b - 34*s
        x, y, z = grid.points[move.anchor]
        p.box(a, t, r, top, BAR)
        p.box(a, foot, r, b, DARK)
        label = ("Rotation " if move.command.startswith("GRID ROTATE") else "") + move.label
        title = f"Aperçu · {label}   ·   {len(grid.order)} ID, tous plans Z"
        if setup.source.blind:
            title = "PREVIEW · " + title
        elif getattr(self.v.data, "muted", False):
            title = "BLIND · " + title
        p.txt(a+7*s, (t+top)/2, title, YELLOW, 13, "w", True, width=r-a-14*s)
        self._plane(p, (a, top, r, foot), grid, preview=True)
        reset = grid.spread != setup.source.spread
        note = "Répartition → ORDER (défaut)" if reset else f"ID {move.anchor}    X {x}   Y {y}   Z {z}"
        # Une réduction ne doit pas cacher le changement de répartition
        # ni permettre de confirmer une ancienne géométrie.
        room = r-a-177*s
        show = p.face(12).measure(note) <= room and p.face(13, True).measure(title) <= r-a-14*s
        if show:
            p.button((r-86*s,foot,r,b), f"selection:apply:{setup.serial}", "Appliquer", fg=YELLOW,
                     tip="Transformer la grille de sélection · Une seule annulation", size=13)
            setup.presented = setup.serial
            r -= 86*s
        else:
            setup.presented = None
            note = "Agrandir pour appliquer"
        p.button((r-77*s,foot,r,b), "selection:cancel", "Annuler", size=13)
        p.txt(a+7*s, (foot+b)/2, note, YELLOW if reset else SOFT, 12, "w", width=r-a-90*s)

    def _plane(self, p, box, g, *, preview=False):
        a, t, r, b = box
        s = p.scale
        left = a + max(44 * s, p.face(11).measure("Y −65535") + 5)
        top = t + 20 * s
        # In Preset the grid shares the row with the colour picker. Keep eight
        # contiguous fixtures individually reachable on a compact laptop.
        compact = getattr(self.v.screen, "preset_home", False)
        ax, ay, cells = g.layout(self.focus, (r - left) / s, (b - top) / s, self.zoom and not preview,
                                 compact=compact)
        dx, dy = (r - left) / ax.count, (b - top) / ay.count
        compressed = ax.step > 1 or ay.step > 1
        p.box(a, t, r, top, RULER)
        p.box(a, top, left, b, RULER)
        p.button(
            (a, t, left, top),
            "" if preview else "selection:labels",
            "#" if self.numbers else "ID",
            active=self.numbers,
            size=11,
            tip="X en colonnes, Y en lignes • ID ou ordre de sélection",
        )
        xx, yy, _ = g.points[self.focus]
        cursor = ax.index(xx), ay.index(yy)
        for i in range(ax.count):
            x = left + i * dx
            p.line(x, top, x, b - 1, color=KEY)
            label = str(ax.label(i))
            if i == 0 and p.face(11).measure("X " + label) <= dx - 3:
                label = "X " + label
            p.txt(
                x + dx / 2,
                (t + top) / 2,
                label,
                CYAN if cursor[0] == i else SOFT,
                11,
                width=dx - 3,
            )
        for j in range(ay.count):
            y = top + j * dy
            p.line(left, y, r - 1, y, color=KEY)
            p.txt(
                (a + left) / 2,
                y + dy / 2,
                ("Y " if j == 0 else "") + str(ay.label(j)),
                CYAN if cursor[1] == j else SOFT,
                11,
                width=left - a - 3,
            )
        for (i, j), (first, count) in cells.items():
            current = cursor == (i, j)
            ident = self.focus if current else first
            rank = g.rank[ident]
            x, y = left + i * dx, top + j * dy
            if current:
                p.box(x+2, y+2, x+dx-2, y+dy-2, SELECT, YELLOW, 2)
            else:
                p.bevel(x+2, y+2, x+dx-2, y+dy-2, BAR if count == 1 else KEY, 3)
            label, extra = str(ident), f"#{rank}"
            if self.numbers:
                label, extra = extra, label
            if count > 1:
                label, extra = f"×{count}", f"ID {ident}"
            tall = dy >= 39 * s
            p.txt(
                x + dx / 2,
                y + dy * (0.36 if tall else 0.5),
                label,
                WHITE,
                12 if dx < 58 * s else 14,
                bold=True,
                width=dx - 6,
            )
            if tall:
                p.txt(x + dx / 2, y + dy * 0.72, extra, YELLOW if current else SOFT, 11, width=dx - 6)
            if preview:
                continue
            xx, yy, zz = g.points[ident]
            tip = f"ID {ident} · #{rank} · X {xx}  Y {yy}  Z {zz}"
            if compressed:
                tip = f"Zoom · {count} ID · zone de {ax.step} × {ay.step} cases · " + tip
            op = "detail" if compressed else "locate"
            p.region(f"selection:{op}:{ident}", (x, y, x + dx, y + dy), tip)
