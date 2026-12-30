"""Selection Grid in Setup. Only an explicit confirmation can write a translation.

Repères gestuels et visuels du manuel MA 2.5
https://help.malighting.com/grandMA3/2.5/HTML/selection-grid-window-settings.html
https://help.malighting.com/grandMA3/2.5/HTML/operate_selection.html
"""

from dataclasses import dataclass
import time

if __package__:
    from . import gridview
    from .surface_paint import BLACK, WHITE, SOFT, YELLOW, CYAN, RED, DIM, BAR, KEY, EMPTY
else:
    import gridview
    from surface_paint import BLACK, WHITE, SOFT, YELLOW, CYAN, RED, DIM, BAR, KEY, EMPTY

PREFIX = "selection:"
CELLS = PREFIX + "cells:"
MAX = 65535
MAX_REVISION = (1 << 64) - 1
TIMEOUT = 4
CAP, RULE, LINE = "#9999ad", "#1d1d22", "#383841"
FRAME, MARK, CURSOR = "#b46a22", "#754323", "#2158ad"
SHADOW, OUTLINE, CROSS = "#17463f", "#3bac71", "#95414a"
# Extra passive readers not yet listed by the standalone Grid editor.
READS = frozenset(
    (
        "SURFACE",
        "SURFLAYER",
        "ASSIGNLIST",
        "PLAYBACKS",
        "ATVIEW",
        "PROGCLOCK",
        "ENCVIEW",
        "TIMEVIEW",
        "PTIMEVIEW",
        "PPHASEVIEW",
        "PSPEEDVIEW",
        "PMEASUREVIEW",
        "PSTEPVIEW",
        "PCSTEPVIEW",
        "GROUPPAGE",
        "PRESETPAGE",
        "PRESETPLAN",
        "COOKPROOF",
        "LIVESAVE",
        "LOCALID",
        "RENUMPLAN",
    )
)


@dataclass(frozen=True)
class Source:
    context: tuple
    revision: int
    blind: bool
    grid: object
    order: tuple
    points: dict
    spread: gridview.Spread

    def unchanged(self, grid):
        return (
            self.order == grid.order
            and self.points == grid.points
            and tuple(grid.points) == self.order
            and self.spread == grid.spread
        )


@dataclass(frozen=True)
class Move:
    anchor: int
    marked: frozenset
    delta: tuple
    points: dict
    command: str
    bounds: tuple


def preview(source, marked, anchor, target):
    """Check the final simultaneous placement and interpolation, never a sequence of moves."""
    if (
        type(anchor) is not int
        or not isinstance(marked, (frozenset, set))
        or not marked
        or anchor not in marked
        or any(type(i) is not int or i not in source.points for i in marked)
        or not isinstance(target, tuple)
        or len(target) != 3
        or any(type(v) is not int or not -MAX <= v <= MAX for v in target)
    ):
        raise ValueError("Cible hors grille")
    delta = tuple(end - begin for begin, end in zip(source.points[anchor], target))
    if not any(delta):
        raise ValueError("Positions inchangées")
    points = gridview.translate(source.points, marked, anchor, target)
    gridview.ranks(points, source.spread)
    command = gridview.translation_command(source.points, delta, marked)
    if len(marked) != len(points):
        command += " ONLY " + gridview.marked_ids(source.points, marked)
    if len(command) > 60000:
        raise ValueError("Bloc trop grand · Réduire les marques")
    return Move(anchor, frozenset(marked), delta, points, command, bounds(points, marked))


def bounds(points, ids):
    if not ids:
        return None
    lo_x = lo_y = MAX
    hi_x = hi_y = -MAX
    for ident in ids:
        x, y, _ = points[ident]
        lo_x, hi_x = min(lo_x, x), max(hi_x, x)
        lo_y, hi_y = min(lo_y, y), max(hi_y, y)
    return lo_x, lo_y, hi_x + 1, hi_y + 1


@dataclass
class Sent:
    source: Source
    move: Move
    sent: float
    accepted: bool = False
    refused: bool = False


@dataclass(frozen=True)
class Plane:
    x: int
    y: int
    z: int
    nx: int
    ny: int

    def hit(self, box, x, y):
        a, t, r, b = box
        if a <= x < r and t <= y < b:
            i = min(self.nx - 1, int((x - a) * self.nx / (r - a)))
            j = min(self.ny - 1, int((y - t) * self.ny / (b - t)))
            return self.x + i, self.y + j, self.z
        return None

    def code(self, serial):
        return f"{CELLS}{serial}:{self.x}:{self.y}:{self.z}:{self.nx}:{self.ny}"


@dataclass
class Contact:
    name: str
    area: tuple
    plane: Plane
    start: tuple
    end: tuple
    anchor: int | None
    moving: frozenset
    lasso: bool

    def covers(self, xyz):
        return all(min(a, b) <= n <= max(a, b) for a, b, n in zip(self.start, self.end, xyz))


class GridSetup:
    def __init__(self, reader):
        self.reader, self.v = reader, reader.v
        self.serial = 0
        self.pending = None
        self.reset()

    def reset(self):
        self.notice = "Déplacement non confirmé · Relire" if self.pending else ""
        self.until = time.monotonic() + TIMEOUT
        self.pending = None
        self.confirmed = False
        self._clear()

    def _clear(self):
        self.serial += 1
        self.source = self.drag = self.move = self.presented = self.anchor = None
        self.marked = frozenset()
        self.lasso, self.zoom = False, False
        self.error = ""
        self.bounds = self.viewport = self.panning = self.checked = None
        self.manual = False
        self.cursor = self.origin = (0, 0, 0)

    @property
    def active(self):
        return self.source is not None

    def _context(self):
        v = self.v
        if (
            not getattr(v, "active", True)
            or v.keys
            or v.modal
            or not v.screen.uses("selection")
            or getattr(v.screen, "editing", False)
            or getattr(getattr(v, "guard", None), "active", False)
            or getattr(v.desk, "lost", False)
            or getattr(v.desk, "closing", False)
            or v.process is None
            or v.process is not v.desk.proc
            or v.process.poll() is not None
        ):
            return None
        views = getattr(v.screen, "views", None)
        return (
            v.process,
            v.context(),
            getattr(views, "screen", 1),
            getattr(views, "panes", ()),
            getattr(views, "active", None),
            getattr(v.screen, "quick", None),
        )

    def _current(self):
        reader = self.reader
        if reader.grid is None or not self._context() or not self.v.live or self.v.data is None:
            return None
        key = reader._context()
        if key and reader._matches(key):
            return reader.grid
        return None

    def _busy(self):
        editor = getattr(self.v.desk, "gridview", None)
        matrix = getattr(self.v, "spread", None)
        return bool(
            (editor and (getattr(editor, "dirty", False) or getattr(editor, "sending", None)))
            or (matrix and (getattr(matrix, "dirty", False) or getattr(matrix, "pending", None)))
        )

    def valid(self):
        s = self.source
        return (
            self.active
            and self.v.process is s.context[0]
            and self._context() == s.context
            and self._current() is s.grid
            and self.v.data.revision == s.revision
            and self.v.data.blind == s.blind
            and not self._busy()
        )

    def invalidate(self):
        self._clear()
        self.notice = "Autre édition de grille en cours" if self._busy() else "Cible modifiée · Setup annulé"
        self.until = time.monotonic() + TIMEOUT
        self.confirmed = False
        self.v.request()

    def _center(self, point):
        self.manual = False
        x, y, z = self.cursor = point
        low_x, low_y = self.source.grid.minimum
        self.origin = (max(-MAX if min(x, low_x) < 0 else 0, x - 1),
                       max(-MAX if min(y, low_y) < 0 else 0, y - 1), z)

    def begin(self):
        grid = self._current()
        if not grid or self.pending:
            return
        if self._busy():
            self.invalidate()
            return
        d = self.v.data
        if type(d.revision) is not int or not 0 <= d.revision < MAX_REVISION:
            self.notice = "Révision non modifiable"
            self.until = time.monotonic() + TIMEOUT
            return
        self._clear()
        self.source = Source(
            self._context(), d.revision, d.blind, grid, grid.order, grid.points.copy(), grid.spread
        )
        self.notice, self.confirmed = "", False
        if self.reader.focus not in grid.points:
            self.reader.focus = grid.order[0]
        self._center(grid.points[self.reader.focus])

    def cancel(self, full=True):
        if self.drag or self.panning:
            self.drag = self.panning = None
            self.v.request()
        if full and self.active:
            self._clear()
            self.v.request()

    def resize(self):
        if self.active:
            # Keep marks and the reviewed move. Only a newly drawn button
            # for the current geometry may confirm it.
            self.cancel(False)
            self.serial += 1
            self.presented = self.viewport = None

    def escape(self):
        if not self.active:
            return False
        if self.drag or self.panning or self.move or self.marked or self.lasso or self.error:
            self.undo()
        else:
            self.cancel()
        self.v.request()
        return True

    def undo(self):
        if self.drag or self.panning:
            self.cancel(False)
            return
        self.serial += 1
        if self.move:
            self.cursor = self.source.points[self.move.anchor]
        else:
            self.marked, self.anchor = frozenset(), None
        self.move = self.presented = self.drag = None
        self.lasso = False
        self.error = ""

    def receive(self, line):
        # GRIDEDIT has no private ticket. Never consume a shared receipt or
        # equate another editor's success with our own operation.
        if not isinstance(line, str) or not line.startswith(("OK ", "ERR ")):
            return
        pending = self.pending
        if not (pending or self.active):
            return
        parts = line[:256].split()
        changed = len(parts) > 1 and parts[1] not in READS and gridview.edited(parts)
        if pending:
            if not pending.accepted and line == "OK " + pending.move.command:
                pending.accepted = True
            elif line.startswith("ERR ") or changed:
                pending.refused = True
        elif changed or (line.startswith("ERR ") and "commande appliquée " in line[:128]):
            self.invalidate()
            self.reader._reset_read()

    def tick(self, now):
        if (
            self.notice
            and not self.pending
            and (now >= self.until or self.confirmed and self.checked != (self._context(), self._current()))
        ):
            self.confirmed = False
            self.checked = None
            self.notice = ""
            self.v.request()
        if self.active and not self.valid():
            self.invalidate()
        pending = self.pending
        if not pending:
            return
        old, move = pending.source, pending.move
        same = (
            pending.sent <= now < pending.sent + TIMEOUT
            and self.v.process is old.context[0]
            and self._context() == old.context
        )
        current = self._current()
        if same and (not current or current is old.grid):
            return
        self.pending = None
        self.confirmed = bool(
            same
            and current
            and not pending.refused
            and pending.accepted
            and self.v.data.revision == old.revision + 1
            and self.v.data.blind == old.blind
            and current.spread == old.spread
            and current.order == old.order
            and current.points == move.points
        )
        self.until = now + TIMEOUT
        if self.confirmed:
            self.checked = old.context, current
            self.reader.focus = move.anchor
            self.notice = "Déplacement relu · 1 Undo"
        else:
            self.notice = "Déplacement non confirmé · Relire"
        self.v.request()

    def _stage(self, target):
        if self.anchor not in self.marked or self.anchor not in self.source.points:
            self.invalidate()
            return
        self.serial += 1
        self.presented = self.move = None
        try:
            self.move = preview(self.source, self.marked, self.anchor, target)
        except ValueError as exc:
            self.cursor = self.source.points[self.anchor]
            self.error = str(exc)
            if self.error.startswith("Case occupée"):
                self.error = "Case occupée · Choisir une autre destination"
            return
        self.error = ""
        self.manual = False
        self.cursor = target

    def _apply(self, key):
        if not self.move or self.presented != self.serial or key != f"apply:{self.serial}":
            return
        old, move = self.source, self.move
        if not self.valid() or not old.unchanged(old.grid) or move.marked != self.marked:
            self.invalidate()
            return
        self.pending = Sent(old, move, time.monotonic())
        self._clear()
        self.notice, self.confirmed = "Déplacement · Relecture…", False
        try:
            if self.v.send(f"GRIDEDIT {old.revision} {move.command}") is False:
                raise OSError
        except (OSError, ValueError, RuntimeError):
            self.pending = None
            self.notice = "Envoi non confirmé · Relire"
            self.until = time.monotonic() + TIMEOUT
        finally:
            self.reader._reset_read()

    def action(self, op):
        if op == "setup":
            if self.active:
                self.cancel()
            else:
                self.begin()
            return True
        if not self.active:
            return False
        if not self.valid():
            self.invalidate()
            return True
        self.cancel(False)
        g = self.source.grid
        if op == "cancel":
            self.undo()
        elif op.startswith("apply:"):
            self._apply(op)
        elif op == "labels":
            self.reader.numbers = not self.reader.numbers
        elif op in ("up", "down") and self.marked:
            x, y, z = self.move.points[self.anchor] if self.move else self.source.points[self.anchor]
            self._stage((x, y, z + (1 if op == "up" else -1)))
        elif op in ("left", "right", "above", "below"):
            if self.viewport:
                self._pan(self.viewport, (op == "right") - (op == "left"), (op == "below") - (op == "above"))
        elif op == "center":
            self._center(self.cursor)
        elif op == "zoom":
            self.zoom = not self.zoom
            self._center(self.cursor)
        elif not self.move:
            if op == "edit":
                self.cancel()
                self.v.desk.open_gridview()
            elif op == "lasso":
                self.lasso = not self.lasso
            elif op == "plane":
                group = frozenset(g.planes[self.cursor[2]])
                if self.marked == group:
                    self.undo()
                else:
                    self.marked, self.anchor = group, self.reader.focus
            elif op in ("z-", "z+") and len(g.levels) > 1:
                index = g.levels.index(self.cursor[2])
                z = g.levels[(index + (1 if op == "z+" else -1)) % len(g.levels)]
                self.undo()
                self.reader.focus = g.planes[z][0]
                self._center(g.points[self.reader.focus])
        return True

    def _plane(self, area, scale):
        a, t, r, b = area
        cols = min(24, max(3, int((r - a) / scale / (85 if self.zoom else 56))))
        rows = min(14, max(2, int((b - t) / scale / (56 if self.zoom else 33))))
        x, y, _ = self.origin
        if self.move and not self.manual:
            # A resize must not leave the whole destination outside the preview.
            x1, y1, x2, y2 = self.move.bounds
            cx, cy, _ = self.cursor
            x = min(x1, max(x, x2 - cols)) if x2 - x1 <= cols else max(-MAX, cx - cols // 2)
            y = min(y1, max(y, y2 - rows)) if y2 - y1 <= rows else max(-MAX, cy - rows // 2)
        return Plane(min(x, MAX + 1 - cols), min(y, MAX + 1 - rows), self.cursor[2], cols, rows)

    def _pan(self, plane, dx, dy):
        self.manual = True
        self.presented = None
        self.origin = (
            min(MAX + 1 - plane.nx, max(-MAX, plane.x + dx)),
            min(MAX + 1 - plane.ny, max(-MAX, plane.y + dy)),
            plane.z,
        )

    def pan_start(self, event):
        # A secondary-button gesture pans the view, never a fixture.
        if self.drag or self.panning or getattr(self.v, "focused", None) or not self.active or self.move:
            return
        name, _, area = self.v.paint.hit(event.x, event.y)
        if self.press(name, area, event.x, event.y):
            self.panning, self.drag = self.drag, None

    def pan_motion(self, event):
        d = self.panning
        if not d:
            return
        if not self.valid():
            self.invalidate()
            return
        name, _, area = self.v.paint.hit(event.x, event.y)
        end = d.plane.hit(d.area, event.x, event.y)
        if not end or area != d.area or not (name or "").startswith(CELLS):
            self.cancel(False)
        elif end != d.end:
            d.end = end
            self._pan(d.plane, d.start[0] - end[0], d.start[1] - end[1])
            self.v.request()

    def pan_end(self, event):
        self.pan_motion(event)
        self.panning = None

    def press(self, name, area, x, y):
        if not (name or "").startswith(CELLS) or not self.active:
            return False
        if not self.valid():
            self.invalidate()
            return True
        if self.move or self.panning or not area or self.v.paint.hit(x, y)[::2] != (name, area):
            return True
        try:
            serial, ox, oy, z, nx, ny = map(int, name[len(CELLS) :].split(":"))
        except ValueError:
            return True
        plane = Plane(ox, oy, z, nx, ny)
        if not (
            serial == self.serial
            and plane.code(serial) == name
            and z == self.cursor[2]
            and 3 <= nx <= 24
            and 2 <= ny <= 14
            and -MAX <= ox <= MAX + 1 - nx
            and -MAX <= oy <= MAX + 1 - ny
        ):
            return True
        start = plane.hit(area, x, y)
        if start is None:
            return True
        ident = self.source.grid.at.get(start)
        moving = self.marked if ident in self.marked else frozenset((ident,)) if ident else frozenset()
        self.drag = Contact(name, area, plane, start, start, ident, moving, self.lasso or not ident)
        self.error = ""
        self.v.request()
        return True

    def motion(self, x, y):
        d = self.drag
        if not d:
            return False
        if not self.valid():
            self.invalidate()
        elif self.v.paint.hit(x, y)[::2] != (d.name, d.area):
            self.cancel(False)
        else:
            end = d.plane.hit(d.area, x, y)
            if not end:
                self.cancel(False)
            elif end != d.end:
                d.end = end
                self.v.request()
        return True

    def release(self, x, y):
        if not self.motion(x, y):
            return False
        d, self.drag = self.drag, None
        if not d:
            return True
        g = self.source.grid
        if d.end == d.start and d.anchor:
            self.marked = self.marked ^ {d.anchor}
            self.cursor, self.reader.focus = d.start, d.anchor
            self.anchor = (
                d.anchor if d.anchor in self.marked else min(self.marked, key=g.rank.get, default=None)
            )
        elif d.start == d.end:
            if self.marked and not self.lasso:
                self._stage(d.end)
            else:
                self.cursor = d.end
        elif d.lasso:
            # The rectangle is always contained in this one visible plane.
            added = {
                ident
                for i in range(d.plane.x, d.plane.x + d.plane.nx)
                for j in range(d.plane.y, d.plane.y + d.plane.ny)
                if d.covers((i, j, d.plane.z)) and (ident := g.at.get((i, j, d.plane.z)))
            }
            if added:
                self.marked |= added
                self.anchor = self.reader.focus = min(added, key=g.rank.get)
                self.cursor = g.points[self.anchor]
            self.lasso = False
        else:
            self.marked, self.anchor = d.moving, d.anchor
            self.reader.focus = d.anchor
            self._stage(d.end)
        self.v.request()
        return True

    def _geometry(self, z):
        if self.bounds is None or self.bounds[0] != z:
            g = self.source.grid
            ids = g.planes.get(z, ())
            self.bounds = z, bounds(g.points, ids)
        return self.bounds[1]

    def _ghost(self):
        if self.move:
            return self.move.marked, self.move.delta
        if self.drag and not self.drag.lasso and self.drag.start != self.drag.end:
            return self.drag.moving, tuple(b - a for a, b in zip(self.drag.start, self.drag.end))
        return (), (0, 0, 0)

    def _status(self, wide, short=False):
        if self.error:
            return self.error, RED
        if self.move:
            n = len(self.marked)
            x, y, z = self.move.delta
            if short:
                return f"Δ {x:+} {y:+} {z:+}", CYAN
            if wide:
                return f"Aperçu   ·   {n} ID     ΔX {x:+}     ΔY {y:+}     ΔZ {z:+}", CYAN
            return f"{n} ID   Δ {x:+} {y:+} {z:+}", CYAN
        x, y, z = self.drag.end if self.drag else self.cursor
        n = len(self.marked)
        if short:
            return (f"{n} ID" if n else f"X{x} Y{y}"), YELLOW
        if wide:
            if not n and not self.drag:
                return "Toucher les ID puis déplacer le bloc", YELLOW
            return f"{n} marqués     ·     X {x}     Y {y}     Z {z}", YELLOW
        return f"{n} ID   X{x}  Y{y}", YELLOW

    def draw(self, p, box):
        a, t, r, b = box
        s = p.scale
        w, h = (r - a) / s, (b - t) / s
        g = self.source.grid
        compact = h < 210 or w < 434
        top = t + (26 if compact else 36) * s
        bar = (23 if compact else 33) * s
        bottom = b - 2 * bar
        z = self.cursor[2]
        p.box(a, t, r, top, CAP)
        right = r

        def header(op, label, width, tip, enabled=True, active=False):
            nonlocal right
            left = right - width * s
            p.button(
                (left, t, right, top),
                PREFIX + op if enabled else "",
                label,
                active,
                edge=YELLOW if active else "",
                fg=None if enabled else DIM,
                size=12,
                tip=tip,
            )
            right = left

        header("edit", "Edit", 39, "Ouvrir la grille détaillée", not self.move)
        header("setup", "Setup", 53, "Quitter Setup et abandonner le déplacement", active=True)
        if w >= 354:
            header("zoom", "−" if self.zoom else "+", 30, "Changer la taille des cases", active=self.zoom)
        other = len(g.levels) > 1 and not self.move
        header("z+", "Z+", 27, "Plan occupé suivant", other)
        label = f"Z {z}"
        span = max(56 * s, p.face(11, True).measure(label) + 2)
        right -= span
        p.txt(right + span / 2, (t + top) / 2, label, BLACK, 11, bold=True)
        header("z-", "Z−", 27, "Plan occupé précédent", other)
        title = "Selection Grid" if w >= 364 else "Grid"
        if w >= 480:
            title += "   ·   XY"
        if self.source.blind:
            title = "BLIND   " + title if w >= 354 else "BLIND"
        inset = 6
        if w >= 410:
            p.icon("grid", a + 17 * s, (t + top) / 2, 19 * s, BLACK)
            inset += 26
        p.txt(a + inset * s, (t + top) / 2, title, BLACK, 13, "w", True, width=right - a - (inset + 3) * s)
        p.region(PREFIX + "center", (a, t, right, top), "Recentrer sur le repère ou la destination")
        controls = (
            ("plane", "Plan", 47, "Marquer ou démarquer tout le plan Z, y compris hors écran"),
            ("lasso", "Lasso", 50, "Tracer un rectangle à partir de toute case"),
            ("left", "←", 26, "Décaler la vue vers la gauche"),
            ("right", "→", 26, "Décaler la vue vers la droite"),
            ("above", "↑", 26, "Décaler la vue vers le haut"),
            ("below", "↓", 26, "Décaler la vue vers le bas"),
            ("down", "ΔZ−", 39, "Aperçu un plan plus bas"),
            ("up", "ΔZ+", 39, "Aperçu un plan plus haut"),
        )
        x = a
        for op, label, width, tip in controls:
            end = x + (r - a) * width / 279
            enabled = (
                bool(self.marked)
                if op in ("up", "down")
                else not self.move if op in ("plane", "lasso") else True
            )
            active = (
                op == "lasso"
                and self.lasso
                or op == "plane"
                and self.marked
                and not self.move
                and len(self.marked) == len(g.planes[z])
            )
            p.button(
                (x, bottom, end, bottom + bar),
                PREFIX + op if enabled else "",
                label,
                bool(active),
                fg=None if enabled else DIM,
                size=12,
                tip=tip,
            )
            x = end
        right = r - (134 if w < 445 else 181) * s
        y = bottom + bar
        p.box(a, y, right, b, KEY)
        visible = self._draw_plane(p, (a, top, r, bottom), compact)
        offscreen = self.move and not visible
        text, ink = self._status(w >= 520)
        tip = self._status(True)[0]
        if offscreen:
            tip = "Destination hors champ · Toucher le titre pour la retrouver"
            text, ink = "Hors champ" if compact else tip, YELLOW
        size, space = (11 if compact else 13), right - a - 9 * s
        if not offscreen and p.face(size).measure(text) > space:
            text, ink = self._status(False)
            if p.face(size).measure(text) > space:
                text, ink = self._status(False, short=True)
        p.txt(a + 6 * s, (y + b) / 2, text, ink, size, "w", width=space)
        p.region(PREFIX + "center" if offscreen else PREFIX + "hint", (a, y, right, b), tip)
        pivot = right + (r - right) * 0.46
        p.button(
            (right, y, pivot, b),
            PREFIX + "cancel",
            "Annuler",
            size=11,
            tip="Abandonner l’aperçu ou les marques",
        )
        action = ""
        if self.move and visible:
            self.presented = self.serial
            action = f"{PREFIX}apply:{self.serial}"
        p.button(
            (pivot, y, r, b),
            action,
            "Appliquer",
            bg="#2c552d" if action else BAR,
            fg=WHITE if action else DIM,
            size=11,
            tip="Une translation commune · Un seul pas d’annulation",
        )

    def _draw_plane(self, p, box, compact):
        a, t, r, b = box
        s = p.scale
        l = a + max(43 * s, p.face(10).measure("-65535") + 2)
        top = t + (17 if compact else 22) * s
        area = l, top, r, b
        plane = self._plane(area, s)
        self.viewport = plane
        z = plane.z
        dx, dy = (r - l) / plane.nx, (b - top) / plane.ny
        p.box(*box, RULE)
        p.box(*area, EMPTY)
        p.button(
            (a, t, l, top),
            PREFIX + "labels",
            "#" if self.reader.numbers else "ID",
            self.reader.numbers,
            size=10,
            tip="Afficher les ID ou l’ordre de sélection",
        )
        cursor = self.drag.end if self.drag else self.cursor
        for axis in range(2):
            n, start = (plane.nx, plane.x) if not axis else (plane.ny, plane.y)
            for i in range(n):
                if axis:
                    y = top + i * dy
                    p.line(l, y, r - 1, y, color=LINE)
                    p.txt(
                        (a + l) / 2,
                        y + dy / 2,
                        start + i,
                        CYAN if start + i == cursor[1] else SOFT,
                        10,
                        width=l - a - 2,
                    )
                else:
                    x = l + i * dx
                    p.line(x, top, x, b - 1, color=LINE)
                    p.txt(
                        x + dx / 2,
                        (t + top) / 2,
                        start + i,
                        CYAN if start + i == cursor[0] else SOFT,
                        10,
                        width=dx - 3,
                    )
        extent = self._geometry(z)
        if extent:
            x1, y1, x2, y2 = extent
            left, right = l + (x1 - plane.x) * dx, l + (x2 - plane.x) * dx
            high, low = top + (y1 - plane.y) * dy, top + (y2 - plane.y) * dy
            cx, cy = (left + right) / 2, (high + low) / 2
            if l <= cx < r:
                p.line(cx, top, cx, b - 1, color=CROSS)
            if top <= cy < b:
                p.line(l, cy, r - 1, cy, color=CROSS)
            for x in (left, right):
                if l <= x <= r and high < b and low > top:
                    p.line(min(r - 1, x), max(top, high), min(r - 1, x), min(b - 1, low), color=OUTLINE, w=2)
            for y in (high, low):
                if top <= y <= b and left < r and right > l:
                    p.line(max(l, left), min(b - 1, y), min(r - 1, right), min(b - 1, y), color=OUTLINE, w=2)
        g, drag = self.source.grid, self.drag
        moving, delta = self._ghost()
        visible = 0
        for j in range(plane.ny):
            for i in range(plane.nx):
                xx, yy = plane.x + i, plane.y + j
                point = xx, yy, z
                x, y = l + i * dx, top + j * dy
                ident = g.at.get(point)
                ghost = g.at.get((xx - delta[0], yy - delta[1], z - delta[2])) if moving else None
                if ghost not in moving:
                    ghost = None
                else:
                    visible += 1
                if point == (0, 0, 0):
                    p.box(x + 1, y + 1, x + dx - 2, y + dy - 2, "", WHITE)
                lit = point == cursor or drag and drag.lasso and drag.covers(point)
                if lit:
                    p.box(x + 2, y + 2, x + dx - 2, y + dy - 2, CURSOR)
                if not ident and not ghost:
                    continue
                conflict = ghost and ident and ident not in moving
                chosen = ident in self.marked
                fill = SHADOW if ghost else CURSOR if lit else MARK if chosen else KEY
                frame = RED if conflict else CYAN if ghost else YELLOW if chosen else FRAME
                p.bevel(x + 2, y + 2, x + dx - 2, y + dy - 2, frame, 3)
                p.bevel(x + 4, y + 4, x + dx - 4, y + dy - 4, fill, 2)
                num = ghost or ident
                text = f"#{g.rank[num]}" if self.reader.numbers else str(num)
                ink = CYAN if ghost else SOFT if ident in moving else YELLOW if chosen else WHITE
                p.txt(x + dx / 2, y + dy / 2, text, ink, 11 if compact else 13, bold=True, width=dx - 8)
        if not self.move:
            p.region(
                plane.code(self.serial),
                area,
                "Toucher et glisser les ID · Rectangle depuis une case vide · Clic droit pour défiler",
            )
        return visible
