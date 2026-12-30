"""Local screen encoder. Only currently drawn cells can receive a cursor."""

from dataclasses import dataclass
import time

if __package__:
    from .surface_paint import WHITE, DIM, YELLOW, SOFT, SELECT, CYAN
    from .surface_cue_number import parse_wire
else:
    from surface_paint import WHITE, DIM, YELLOW, SOFT, SELECT, CYAN
    from surface_cue_number import parse_wire


@dataclass(frozen=True, slots=True)
class Cell:
    rect: tuple
    row: object
    field: str

    def center(self):
        a, b, c, d = self.rect
        return (a + c) / 2, (b + d) / 2


@dataclass(slots=True)
class Capture:
    key: str
    scope: tuple
    rect: tuple
    start: Cell
    x: int
    y: int
    shift: bool
    clock: float
    moved: bool = False
    select: bool = False
    valid: bool = True


def number_columns(paint):
    cells = []
    for rect, key, _ in paint.hot:
        if key.startswith("seqsheet:ren:id:"):
            field, cue = "number", key.rsplit(":", 1)[1]
        elif key.startswith("seqsheet:edit:"):
            field, _, cue = key[14:].partition(":")
            if field not in ("delay", "fade", "follow"):
                continue
        else:
            continue
        try:
            cells.append(Cell(rect, parse_wire(cue), field))
        except ValueError:
            continue
    return cells


def navigate(cells, current, axis, steps):
    """Keep the column if possible, otherwise take the nearest drawn cell."""
    if axis == "x":
        row = sorted((item for item in cells if item.row == current.row), key=lambda item: item.rect[0])
        return row[min(len(row) - 1, max(0, row.index(current) + steps))]
    rows = list(dict.fromkeys(item.row for item in cells))
    goal = rows[min(len(rows) - 1, max(0, rows.index(current.row) + steps))]
    return min(
        (item for item in cells if item.row == goal),
        key=lambda item: (item.field != current.field, abs(item.rect[0] - current.rect[0])),
    )


def span(cells, start, end):
    rows = list(dict.fromkeys(item.row for item in cells))
    a, b = rows.index(start.row), rows.index(end.row)
    step = 1 if a <= b else -1
    return tuple(rows[i] for i in range(a, b + step, step))


class ScreenEncoder:
    def __init__(self, v):
        self.v = v
        self.scope = self.focus = self.drag = None
        self.prefer = None

    def cancel(self, clear=False):
        self.drag = None
        if clear:
            self.focus = self.scope = self.prefer = None

    def allowed(self):
        v = self.v
        return (
            v.encoders
            and v.display.state.screen_encoder
            and v.live
            and not v.modal
            and not v.keys
            and not v.guard.active
            and not v.screen.editing
            and not v.entry.get().strip()
            and not v.cues.form
            and not v.cues.renumber.entry
            and not v.cues.menu
            and not getattr(v.desk, "renumber_sync", False)
            and not v.desk.initial_sync
        )

    def track(self, key, x, y):
        if not self.allowed():
            return
        if key and key.startswith("fixture:"):
            for rect, ident, attr, _ in self.v.sheet.cells:
                l, t, r, b = rect
                if l <= x < r and t <= y < b:
                    self.prefer = ("fixture", ident, attr, rect)
                    break
        elif (key or "").startswith(("seqsheet:ren:id:", "seqsheet:edit:")):
            for cell in number_columns(self.v.paint):
                l, t, r, b = cell.rect
                if l <= x < r and t <= y < b:
                    self.prefer = ("sequence", cell.row, cell.field, cell.rect)
                    break
        else:
            return
        self.scope = self.focus = None

    def _read(self):
        if not self.allowed():
            return None
        v = self.v
        use_sequence = (self.prefer and self.prefer[0] == "sequence") or (
            self.focus and self.scope and self.scope[0] == "sequence"
        )
        for mode in ("sequence", "fixture") if use_sequence else ("fixture", "sequence"):
            if not v.screen.uses(mode):
                continue
            if mode == "fixture":
                source = (Cell(rect, ident, name) for rect, ident, name, _ in v.sheet.cells)
                preferred = v.data.first
            else:
                if v.cues.detail or not v.cues._ready():
                    continue
                source = number_columns(v.paint)
                preferred = v.cues.chosen
            available = []
            seen = set()
            for cell in source:
                # Repeated panes can show the same address several times.
                # Stay inside a single rendered group, including in split views.
                if (cell.row, cell.field) in seen:
                    break
                seen.add((cell.row, cell.field))
                available.append(cell)
            if not available:
                continue
            source = v.sheet.stamp() if mode == "fixture" else (v.cues.seq, v.cues.sheet)
            scope = (
                mode,
                v.process,
                v.number,
                v.context(),
                v.data.revision,
                v.screen.views.active,
                v.screen.views.panes,
                source,
                tuple(available),
                v.feature,
                v.bank,
                tuple((row.id, row.rank) for row in v.data.fixtures),
                v.data.selected,
            )
            if self.scope == scope and self.focus in available:
                active = self.focus
            else:
                active = next((c for c in available if self.prefer == (mode, c.row, c.field, c.rect)), None)
                if active is None:
                    active = next((c for c in available if c.row == preferred), available[0])
            return scope, tuple(available), active
        return None

    def _show(self, scope, target):
        self.scope = scope
        self.focus = target
        self.prefer = None
        self.v.request()

    def wheel(self, key, reverse):
        read = self._read()
        if not read or self.drag or key not in ("cursor:x", "cursor:y"):
            return
        scope, cells, active = read
        self._show(scope, navigate(cells, active, key[-1], -1 if reverse else 1))

    def press(self, key, rect, event):
        if key not in ("cursor:x", "cursor:y"):
            self.track(key, event.x, event.y)
            return False
        read = self._read()
        if read:
            scope, cells, active = read
            self.drag = Capture(
                key,
                scope,
                rect,
                active,
                event.x,
                event.y,
                bool(getattr(event, "state", 0) & 1),
                time.monotonic(),
            )
            self._show(scope, active)
        return True

    def motion(self, x, y):
        d = self.drag
        if not d:
            return False
        read = self._read()
        if not read or read[0] != d.scope or self.v.paint.names.get(d.key) != d.rect:
            d.valid = False
        if not d.valid:
            return True
        diff = d.y - y
        if d.key == "cursor:x" and abs(x - d.x) > abs(diff):
            diff = x - d.x
        if abs(diff) < 4 and not d.moved:
            return True
        if not d.moved:
            d.select = d.key == "cursor:y" and (d.shift or time.monotonic() - d.clock >= 0.36)
            d.moved = True
        ticks = round(diff / max(7, 13 * self.v.paint.scale))
        self._show(d.scope, navigate(read[1], d.start, d.key[-1], ticks))
        return True

    def release(self, x, y):
        if not self.drag:
            return False
        self.motion(x, y)
        d, self.drag = self.drag, None
        v = self.v
        read = self._read()
        v.request()
        if (
            not d.valid
            or not read
            or d.scope != read[0]
            or not 0 <= x < v.canvas.winfo_width()
            or not 0 <= y < v.canvas.winfo_height()
        ):
            self.cancel(clear=True)
            return True
        scope, cells, target = read
        if d.moved:
            if d.select and target.row != d.start.row:
                if scope[0] == "fixture":
                    rows = span(cells, d.start, target)
                    v.send("SELECT " + " ".join(map(str, rows)))
                else:
                    v.cues.renumber._select(d.start.row, target.row)
            return True
        if v.paint.hit(x, y)[::2] != (d.key, d.rect):
            return True
        if d.key == "cursor:x":
            self._show(scope, navigate(cells, target, "x", 1))
        elif scope[0] == "fixture":
            v.sheet.inspect(*target.center())
        elif target.field == "number":
            ren = v.cues.renumber
            if not (ren.valid() and ren.selection[0] <= target.row <= ren.selection[1]):
                ren.cancel()
                ren._select(target.row, target.row)
            if ren.valid():
                ren.open()
        else:
            v.cues.action(f"seqsheet:edit:{target.field}:{target.row}")
        return True

    def outline(self, p):
        if not self.focus:
            return
        read = self._read()
        if not read or read[0] != self.scope:
            self.cancel(clear=True)
            return
        scope, cells, target = read
        d = self.drag
        if d and d.valid and d.select:
            rows = span(cells, d.start, target)
            for c in cells:
                if c.row in rows and c.field == target.field:
                    a, b, r, t = c.rect
                    p.box(a + 1, b + 1, r - 1, t - 1, "", CYAN, max(1, p.scale))
        a, b, r, t = target.rect
        p.box(a + 1, b + 1, r - 1, t - 1, "", YELLOW, max(1.4, 2 * p.scale))

    def draw(self, p, box):
        a, t, r, b = box
        enabled = self.allowed() and bool(self.v.sheet.cells or "seqsheet:bounds" in p.names)
        for j, axis in enumerate(("Y", "X")):
            top = t + j * (b - t) / 2
            end = top + (b - t) / 2
            mid = (end + top) / 2
            rad = min((end - top) * 0.40, (r - a) * 0.09)
            key = "cursor:" + axis.lower()
            down = bool(self.drag and self.drag.valid and self.drag.key == key)
            p.bevel(a + 1, top + 1, r - 1, end - 1, SELECT if down else "#17171b", 3)
            p.box(a + 3, top + 2, r - 3, mid, "#222227")
            pos = a + rad * 1.43
            p.circle(pos, mid, rad, "#393940", "#3a3a40")
            p.circle(pos, mid, rad * 0.51, YELLOW if down else "#65656a", "#4f4f55")
            textpos = (pos + rad + r) / 2
            limit = r - pos - rad - 4
            p.txt(
                textpos,
                mid - (end - top) * 0.23,
                "Screen " + axis,
                WHITE if enabled else DIM,
                12,
                width=limit,
            )
            p.txt(
                textpos,
                mid + (end - top) * 0.23,
                "Display " + str(self.v.number),
                SOFT if enabled else DIM,
                12,
                width=limit,
            )
            if enabled:
                tip = (
                    "Vertical · tourner pour naviguer, appuyer pour éditer, tenir et glisser pour sélectionner"
                    if not j
                    else "Horizontal · tourner pour naviguer, toucher pour avancer"
                )
                p.region(key, (a, top, r, end), tip)
