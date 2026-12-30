"""Plan XY de la scène et sélection de la page SURFACE, sans lecture supplémentaire."""

import math
from typing import NamedTuple

if __package__:
    from . import profiles, surface_panels
    from .surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, CYAN, BAR, KEY, LINE, ORANGE
else:
    import profiles
    import surface_panels
    from surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, CYAN, BAR, KEY, LINE, ORANGE


ZOOM = (1, 1.5, 2, 3, 4, 6, 8)
LABELS = ("Dim %", "Patch", "FID")
GROUND, GRID, AXIS, CAP = "#101013", "#222227", "#41414a", "#9999a4"


class Plan(NamedTuple):
    points: dict
    neutral: frozenset
    reason: str = ""


def _plan(v):
    """Reuse Stage's page validation, never its illustrative default mounts."""
    stage = v.stage
    heads = stage._page(v) if stage else None
    if heads is None:
        return Plan({}, frozenset(), "Plan en attente")
    _, (_, patch, points, _, roles) = stage._last
    modes = {ident: token for ident, _, token in patch}
    neutral = set()
    for row, head in zip(v.data.fixtures, heads):
        if row.mode == "CUSTOM":
            attrs = profiles.parse(modes[row.id])
            if row.virtual != (bool(profiles.ADDITIVE.intersection(attrs)) and "DIM" not in attrs):
                return Plan({}, frozenset(), "Profil différent")
        if head.unseen_colour or (row.id in roles and roles[row.id].anchor == row.id):
            neutral.add(row.id)
    return Plan(points, frozenset(neutral))


def _ink(row, plan):
    # SURFACE already applies virtual dimmers. No second master or dimmer pass.
    # An unresolved CUSTOM dimmer could be feeding white/amber or a common head.
    if row.id in plan.neutral or row.values[0] is None or (row.mode == "CUSTOM" and plan.reason):
        return None
    return surface_panels.colour(row)


class Projection(NamedTuple):
    cx: float
    cy: float
    scale: float

    def xy(self, pos):
        return self.cx + pos[0] * self.scale, self.cy - pos[1] * self.scale


def _projection(box, points, focus, zoom):
    """Metres in both axes. Zoom around one fixed head, never around a moving level."""
    x, y, r, b = box
    xs, ys, *_ = zip(*points.values())
    scale = min((r - x) / max(1, max(xs) - min(xs)), (b - y) / max(1, max(ys) - min(ys)))
    mx, my = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    if zoom > 1:
        pos = points.get(focus)
        if pos is None:
            pos = min(points.values(), key=lambda pt: (pt[0] - mx) ** 2 + (pt[1] - my) ** 2)
        mx, my = pos[:2]
    return Projection((x + r) / 2 - mx * scale * zoom, (y + b) / 2 + my * scale * zoom, scale * zoom)


def _grid(p, box, view):
    """Uniform metric grid, including the origin when it is in view."""
    x, y, r, b = box
    minimum = min(20, (b - y) * 0.42)
    step = next(
        n for n in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100) if view.scale * n >= minimum
    )
    pitch = view.scale * step
    for i in range(math.ceil((x - view.cx) / pitch), math.floor((r - view.cx) / pitch) + 1):
        a = view.cx + i * pitch
        p.line(a, y, a, b, color=GRID if i else AXIS)
    for j in range(math.ceil((y - view.cy) / pitch), math.floor((b - view.cy) / pitch) + 1):
        t = view.cy + j * pitch
        p.line(x, t, r, t, color=GRID if j else AXIS)
    return f"{step:g} m"


def _inside(pt, box):
    return box[0] <= pt[0] <= box[2] and box[1] <= pt[1] <= box[3]


def _shape(count, w, h, ratio=1.7):
    """Most generous rectangular cells, preferring fewer empty ones."""

    def quality(cols):
        rows = math.ceil(count / cols)
        return (min(w / cols / ratio, h / rows), -rows * cols)

    cols = max(range(1, count + 1), key=quality)
    return cols, math.ceil(count / cols)


def _tags(box, anchors, w, h):
    """Keep the marker on the XY point. Move only its label into vacant space."""
    x, y, r, b = box
    used = []
    step_x, step_y = w + 3, h + 3
    nx, ny = int((r - x) // step_x), int((b - y) // step_y)
    origin_x, origin_y = (x + r - step_x * (nx - 1)) / 2, (y + b - step_y * (ny - 1)) / 2
    for a, t in anchors:
        dx, dy = w / 2 + 9, h / 2 + 9
        near = [(a, t + dy), (a, t - dy), (a + dx, t), (a - dx, t)]

        def free(pt):
            u, v = pt
            return (
                x + w / 2 <= u <= r - w / 2
                and y + h / 2 <= v <= b - h / 2
                and all(abs(u - i) >= step_x or abs(v - j) >= step_y for i, j in used)
                and all(abs(u - i) >= w / 2 + 5 or abs(v - j) >= h / 2 + 5 for i, j in anchors)
            )

        pos = next((pt for pt in near if free(pt)), None)
        if pos is None:
            # Only the neighbouring cells can satisfy the leader length bound.
            ix, iy = round((a - origin_x) / step_x), round((t - origin_y) / step_y)
            slots = (
                (origin_x + i * step_x, origin_y + j * step_y)
                for i in range(max(0, ix - 2), min(nx, ix + 3))
                for j in range(max(0, iy - 2), min(ny, iy + 3))
            )
            pos = min(
                (pt for pt in slots if free(pt)),
                key=lambda pt: (pt[0] - a) ** 2 + (pt[1] - t) ** 2,
                default=None,
            )
        if pos is None or abs(pos[0] - a) > 1.6 * w or abs(pos[1] - t) > 1.6 * h:
            return None
        used.append(pos)
    return [(u - w / 2, v - h / 2, u + w / 2, v + h / 2) for u, v in used]


def _targets(anchors, labels, background):
    """Join a marker to its adjacent tag only when the target stays unambiguous."""
    hits = list(labels)
    for i, ((x, y), (a, t, r, b)) in enumerate(zip(anchors, labels)):
        if max(a - x, x - r, t - y, y - b) > 10:
            continue
        left, top, right, bottom = min(a, x - 6), min(t, y - 6), max(r, x + 6), max(b, y + 6)
        if any(
            j != i and l < right and u < bottom and c > left and d > top
            for j, (l, u, c, d) in enumerate(hits)
        ):
            continue
        if any(
            j != i and _inside(pt, (left - 5, top - 5, right + 5, bottom + 5)) for j, pt in enumerate(anchors)
        ):
            continue
        if any(
            _inside(pt, (left - 2, top - 2, right + 2, bottom + 2)) and not _inside(pt, (a, t, r, b))
            for pt in background
        ):
            continue
        hits[i] = left, top, right, bottom
    return hits


def _label(row, mode):
    if mode == "Dim %":
        code = row.values[0]
        return "—" if code is None else f"{round(100*code/65535)}%"
    if mode == "Patch":
        return f"{row.address:03d}"
    return ""


def _chip(p, box, row, ink, mode):
    x, y, r, b = box
    w, h = r - x, b - y
    mark = YELLOW if row.rank else WHITE
    p.bevel(x, y, r, b, "#393520" if row.rank else "#29292f", 3, YELLOW if row.rank else LINE)
    value = _label(row, mode)
    ident = str(row.id)
    if h < 16:
        p.box(x + 1, y + 2, x + 3, b - 2, ink or GROUND)
        p.txt((x + r + 2) / 2, (y + b) / 2, ident, mark, 10 / p.scale, bold=True)
        return
    if h >= 56 and w >= 92:
        radius = min(23, h * 0.28, w * 0.18)
        cx, cy = x + radius + 7, (y + b) / 2
        p.circle(cx, cy, radius, BLACK, DIM)
        p.circle(cx, cy, radius * 0.77, ink or GROUND, "")
        if ink is None:
            p.line(cx - radius * 0.65, cy + radius * 0.65, cx + radius * 0.65, cy - radius * 0.65, color=DIM)
        x = cx + radius + 2
    else:
        bar = 3 if h > 21 else 2
        p.box(x + 2, y + 1, r - 2, y + 1 + bar, ink or GROUND)
        if ink is None:
            p.line(x + 4, y + 1 + bar, x + 10, y + 1, color=DIM)
        y += bar
    tall = b - y >= 28 and value and r - x >= 28
    size = min(18, max(10, min((r - x) * 0.35, (b - y) * (0.41 if tall else 0.62))))
    while size > 10 and p.face(size / p.scale, True).measure(ident) > r - x - 5:
        size -= 1
    if value and not tall and p.face(10 / p.scale, True).measure(ident + "  " + value) <= r - x - 5:
        p.txt(x + 3, (y + b) / 2, ident, mark, 10 / p.scale, "w", True)
        p.txt(r - 3, (y + b) / 2, value, SOFT, 10 / p.scale, "e")
    else:
        p.txt((x + r) / 2, y + (b - y) * (0.30 if tall else 0.5), ident, mark, size / p.scale, bold=True)
        if tall:
            sub = min(15, size * 0.86)
            while sub > 10 and p.face(sub / p.scale).measure(value) > r - x - 3:
                sub -= 1
            p.txt((x + r) / 2, y + (b - y) * 0.75, value, SOFT, sub / p.scale)
    if mode == LABELS[0] and row.values[0] is not None and h >= 18:
        p.box(x + 2, b - 2, r - 2, b - 1, BLACK)
        if row.values[0]:
            p.box(
                x + 2, b - 2, x + 2 + (r - x - 4) * row.values[0] / 65535, b - 1, YELLOW if row.rank else CYAN
            )


class LayoutViewer:
    """One local camera shared by the layout panels. Selection belongs to FixtureSheet."""

    def __init__(self, v):
        self.v = v
        self.mode = 0
        self.grid = False
        self.reset()

    def reset(self):
        self.zoom = 0
        self.focus = None

    def _active(self):
        v = self.v
        return (
            v.active
            and not v.keys
            and not v.modal
            and not v.guard.active
            and not v.desk.closing
            and not v.desk.lost
            and v.process is not None
            and v.process is v.desk.proc
            and v.screen.uses("layout")
        )

    def _page(self):
        v = self.v
        if not v.live or (v.universe, v.start) != (v.data.universe, v.data.start):
            return None
        if v.stage and v.stage._ready and v.stage._last[1][0] > v.data.revision:
            return None
        return v.data

    def action(self, key):
        if not isinstance(key, str) or not key.startswith("layout:"):
            return False
        if not self._active():
            return True
        op = key[7:]
        if op == "setup":
            self.v.desk.open_scene()
        elif op == "local":
            self.v.desk.open_layouts()
        elif op == "fit":
            self.reset()
        elif op == "labels":
            self.mode = (self.mode + 1) % len(LABELS)
        elif op == "grid":
            self.grid = not self.grid
            self.reset()
        elif op in ("minus", "plus"):
            data = self._page()
            if not data or not data.fixtures:
                return True
            self.zoom = max(0, min(len(ZOOM) - 1, self.zoom + (1 if op == "plus" else -1)))
            if not self.zoom:
                self.focus = None
            elif op == "plus":
                selected = min((f for f in data.fixtures if f.rank), key=lambda f: f.rank, default=None)
                self.focus = selected.id if selected else self.focus
        else:
            return False
        self.v.request()
        return True

    def _bar(self, p, box, xy, available, ready, enabled):
        x, y, r, b = box
        w = r - x
        small = w < 475
        size = (10 if w < 335 else 12 if small else min(16, (b - y) * 0.44)) / p.scale
        p.box(x, y, r, b, CAP)
        controls = (
            (
                "local",
                "Local" if small else "Layouts",
                37,
                72,
                "Ouvrir les layouts locaux d’exécuteurs",
                True,
            ),
            (
                "setup",
                "3D" if small else "Setup 3D",
                29,
                83,
                "Setup · Modifier les poses de la scène 3D",
                True,
            ),
            (
                "labels",
                ("%", "DMX", "FID")[self.mode] if small else LABELS[self.mode],
                33,
                64,
                "Légendes · Dimmer, adresse DMX ou FID seul",
                ready,
            ),
            ("plus", "+", 26, 38, "Zoom avant sur la sélection", ready and self.zoom < len(ZOOM) - 1),
            ("minus", "−", 26, 38, "Zoom arrière", ready and self.zoom > 0),
            ("fit", "Fit", 28, 42, "Recadrer l’ensemble", ready),
        )
        for key, title, narrow, broad, tip, live in controls:
            a = r - (narrow if w < 335 else narrow + 9 if small else broad)
            active = key == "fit" and not self.zoom and live
            p.button(
                (a, y, r, b),
                "layout:" + key if live and enabled else "",
                title,
                active,
                fg=None if live else DIM,
                tip=tip,
                size=size,
                bold=key in ("plus", "minus"),
            )
            r = a
        text = "XY" if xy else "Grille"
        start = x + 10
        if r - x >= 220:
            p.icon("grid", x + 22, (y + b) / 2, min(20, b - y - 6), BLACK)
            start += 26
        text = next(
            (
                prefix + text
                for prefix in ("Layout View   ·   ", "Layout  ", "")
                if p.face(size, True).measure(prefix + text) <= r - start - 1
            ),
            text,
        )
        p.box(x + 2, y + 3, x + 6, b - 3, YELLOW if xy else BLACK)
        p.txt(start, (y + b) / 2, text, BLACK, size, "w", True, r - start - 1)
        if enabled and available:
            p.region("layout:grid", (x, y, r, b), "Basculer entre le plan XY et la grille de la page")

    def _footer(self, p, box, data, info, cards, enabled):
        x, y, r, b = box
        size = min(13, (b - y) * 0.55) / p.scale
        p.box(x, y, r, b, KEY)
        if data.total > len(data.fixtures):
            for k, label in (("next", "›"), ("prev", "‹")):
                a = r - max(28, b - y + 4)
                p.button(
                    (a, y, r, b),
                    "fixture:" + k if enabled else "",
                    label,
                    tip="Changer de page de projecteurs",
                    size=size * 1.35,
                    bg=BAR,
                )
                r = a
        used = len(data.fixtures)
        count = f"{data.start+1}–{data.start+used}/{data.total}" if used else f"0/{data.total}"
        zoom = f"×{ZOOM[self.zoom]:g}" if self.zoom else ""
        if len(cards) < used:
            zoom += f"  {len(cards)}/{used}"
        right = f"U{data.universe}   {count}"
        p.txt(r - 6, (y + b) / 2, right, SOFT, size, "e")
        room = r - x - p.face(size).measure(right) - 18
        left = (zoom + "   " + info).strip()
        if p.face(size).measure(left) > room:
            left = (zoom + "   " + info.split()[0]).strip() if info else zoom
        # Keep the selected value legible when a compact tag only has room for its FID.
        target = min(
            (f for f in data.fixtures if f.id in cards and f.rank), key=lambda f: f.rank, default=None
        )
        if target and self.mode != 2:
            value = _label(target, LABELS[self.mode])
            detail = f"F{target.id}   " + ("DMX " if self.mode == 1 else "") + value
            space = p.face(size, True).measure(detail) + 10
            if space + p.face(size).measure(left) <= room:
                p.txt(x + room + 6, (y + b) / 2, detail, YELLOW, size, "e", True)
                room -= space
        p.txt(x + 6, (y + b) / 2, left, CYAN if self.zoom else SOFT, size, "w", width=room)

    def _cards(self, p, box, rows, plan, zoom=1):
        x, y, r, b = box
        w, h = r - x, b - y
        cols, lines = _shape(len(rows), w, h)
        dx, dy = w / cols, h / lines
        center = next((i for i, f in enumerate(rows) if f.id == self.focus), len(rows) // 2)
        oy, ox = divmod(center, cols)
        cards = {}
        for i, row in enumerate(rows):
            j, k = i % cols, i // cols
            a = x + (j + 0.5) * dx if zoom == 1 else (x + r) / 2 + (j - ox) * dx * zoom
            t = y + (k + 0.5) * dy if zoom == 1 else (y + b) / 2 + (k - oy) * dy * zoom
            cw, ch = min(180, dx * zoom - 4, w - 4), min(112, dy * zoom - 4, h - 4)
            if not (x + cw / 2 <= a <= r - cw / 2 and y + ch / 2 <= t <= b - ch / 2):
                continue
            area = a - cw / 2, t - ch / 2, a + cw / 2, t + ch / 2
            _chip(p, area, row, _ink(row, plan), LABELS[self.mode])
            cards[row.id] = area
        return cards

    def _scene(self, p, box, rows, plan):
        x, y, r, b = box
        w, h = r - x, b - y
        zoom = ZOOM[self.zoom]
        focus = self.focus if any(f.id == self.focus for f in rows) else rows[len(rows) // 2].id
        # Keep labels independent of level and rank, including during a sweep.
        mx, my = min(42, w * 0.12), min(32, max(8, h * 0.1))
        view = _projection((x + mx, y + my, r - mx, b - my), plan.points, focus, zoom)
        bounds = (x + 7, y + 7, r - 7, b - 7)
        visible = [f for f in rows if _inside(view.xy(plan.points[f.id]), bounds)]
        anchors = [view.xy(plan.points[f.id]) for f in visible]
        labels = None
        shortest = max(30, max(p.face(10 / p.scale, True).measure(str(f.id)) for f in visible) + 3)
        for tw, th in ((82, 47), (64, 36), (48, 33), (shortest, 32), (shortest, 20)):
            if tw > 0.36 * w or th > 0.5 * h:
                continue
            labels = _tags(box, anchors, tw, th)
            if labels is not None:
                break
        if labels is None:
            # Very dense mounts. Reserve exact XY between two ordered label rows.
            # The key and leader are displaced, never the fixture marker.
            cols = min(math.ceil(len(visible) / 2), max(1, int(w // (shortest + 2))))
            lines = math.ceil(len(visible) / cols)
            dy = min(40, (h - 21) / lines, max(20, h * 0.55 / lines))
            above = lines // 2
            top, bottom = y + above * dy, b - (lines - above) * dy
            box = x, top, r, bottom
            # Preserve every visible anchor even when zoomed into a partial row.
            ratio = (bottom - top - 14) / (b - y - 14)
            view = Projection(
                (x + r) / 2 + ratio * (view.cx - (x + r) / 2),
                (top + bottom) / 2 + ratio * (view.cy - (y + b) / 2),
                view.scale * ratio,
            )
            anchors = [view.xy(plan.points[f.id]) for f in visible]
            order = sorted(range(len(visible)), key=lambda i: (anchors[i][1], anchors[i][0]))
            labels = [None] * len(visible)
            for j in range(lines):
                row = sorted(order[j * cols : (j + 1) * cols], key=lambda i: anchors[i][0])
                dx = min(85, w / len(row))
                t = y + j * dy if j < above else bottom + (j - above) * dy
                for k, index in enumerate(row):
                    a = (x + r - len(row) * dx) / 2 + k * dx
                    labels[index] = (a + 1, t + 1, a + dx - 1, t + dy - 1)
        step = _grid(p, box, view)
        ids = {f.id for f in rows}
        dots = {}
        for ident, pos in plan.points.items():
            pt = view.xy(pos)
            if ident not in ids and _inside(pt, (x + 3, box[1] + 3, r - 3, box[3] - 3)):
                dots[tuple(map(round, pt))] = pt
        for pt in dots.values():
            p.circle(*pt, 2, "#52525b", "")
        for f, (a, t), (l, u, c, d) in zip(visible, anchors, labels):
            p.line(a, t, (l + c) / 2, (u + d) / 2, color=YELLOW if f.rank else "#686873")
        for f, area in zip(visible, labels):
            _chip(p, area, f, _ink(f, plan), LABELS[self.mode])
        for f, pt in sorted(zip(visible, anchors), key=lambda item: bool(item[0].rank)):
            p.circle(*pt, 5, _ink(f, plan) or GROUND, YELLOW if f.rank else SOFT, 2 if f.rank else 1)
        targets = _targets(anchors, labels, dots.values())
        return {f.id: area for f, area in zip(visible, targets)}, step

    def draw(self, p, box):
        x, y, r, b = math.ceil(box[0]), math.ceil(box[1]), math.floor(box[2]), math.floor(box[3])
        w, h = r - x, b - y
        p.box(x, y, r, b, GROUND)
        if w < 239 or h < 104:
            if w >= 75 and h >= 22:
                p.txt((x + r) / 2, (y + b) / 2, "Layout", SOFT, 11 / p.scale)
            return
        data = self._page()
        rows = data.fixtures if data else ()
        active = self._active()
        plan = _plan(self.v) if rows else Plan({}, frozenset(), "")
        placed = [f for f in rows if f.id in plan.points]
        missing = [f for f in rows if f.id not in plan.points]
        top = y + min(38, max(24, h * 0.12))
        floor = b - min(26, max(18, h * 0.09))
        body = x + 3, top + 3, r - 3, floor - 3
        a, t, c, d = body
        # A separate tray for unpositioned fixtures avoids invented XY locations.
        tray = 0
        if missing and placed:
            tray = (math.ceil(len(missing) / max(1, int((d - t - 18) // 23)))) * 49 + 5
            if c - a - tray < 154:
                tray = 0
        available = bool(placed and (not missing or tray))
        xy = available and not self.grid
        self._bar(p, (x, y, r, top), xy, available, bool(rows), active)
        if not rows:
            text = "Page en attente" if data is None else "Aucun projecteur sur cette page"
            p.txt((a + c) / 2, (t + d) / 2, text, SOFT, 12 / p.scale)
            if data:
                self._footer(p, (x, floor, r, b), data, "", {}, active)
            return
        if xy:
            cards, step = self._scene(p, (a, t, c - tray, d), placed, plan)
            info = "XY   ·   " + step
            if len(plan.points) > len(placed) and w >= 575:
                info += "     Gris · hors page"
            if tray:
                p.box(c - tray + 2, t, c, d, "#1e1e22")
                p.txt(c - tray / 2, t + 8, "Sans XY", ORANGE, 10 / p.scale)
                cards.update(self._cards(p, (c - tray + 3, t + 17, c, d), missing, plan))
        else:
            cards = self._cards(p, body, rows, plan, ZOOM[self.zoom])
            info = "Grille" if self.grid else "Poses partielles" if placed else plan.reason or "Sans position"
        if active and cards:
            group = []
            for row in rows:
                if row.id in cards:
                    self.v.sheet.region(p, row, cards[row.id], group)
            self.v.sheet.ranges.append(tuple(group))
        self._footer(p, (x, floor, r, b), data, info, cards, active)
