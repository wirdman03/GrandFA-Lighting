"""Content Sheet, lecture seule de la cue courante ou d’une cue choisie.

Repères de la feuille, des parties et du choix manuel des cues
https://help.malighting.com/grandMA3/2.5/HTML/cue_content_sheet.html
"""

from dataclasses import dataclass
import re
import time

if __package__:
    from . import surface_cue_number as cue_ids
    from . import surface_data as data, surface_panels as panels, surface_sheet as sheet, tracking
    from .surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, GREEN, BLUE, ORANGE, PURPLE, KEY, SELECT
else:
    import surface_cue_number as cue_ids
    import surface_data as data, surface_panels as panels, surface_sheet as sheet, tracking
    from surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, GREEN, BLUE, ORANGE, PURPLE, KEY, SELECT


PREFIX = "content:"
PERIOD, TIMEOUT = 0.20, 1.55
ORDER = tuple(dict.fromkeys(a for _, attrs in panels.FEATURES for a in attrs)) + tuple(
    a for a in tracking.ATTRIBUTES if not any(a in attrs for _, attrs in panels.FEATURES)
)
LAYERS = ("All", "ABS", "REL")
UNITS = ("16 Bit", "%", "DMX")
FEATURES = {"All": ORDER, **dict(panels.FEATURES)}
QUERY = re.compile(
    r"TRACKVIEW ([1-9][0-9]{0,4}:[0-9.]{1,8}) 1 65535 " r"(0|[1-9][0-9]{0,6}) ([1-9][0-9]{0,19})"
)
ANSWER = re.compile(r"(?:OK|ERR) (TRACKVIEW|SURFACE) #([1-9][0-9]{0,19})(?= |$)")


def valid_query(text):
    """Seule extension nécessaire à la liste de lectures de Desk.poll_display."""
    if type(text) is not str or not (match := QUERY.fullmatch(text)):
        return False
    try:
        cue_ids.parse_address(match[1])
    except ValueError:
        return False
    start, tag = map(int, match.groups()[1:])
    return (
        tag <= data.MAX
        and start < 65535 * len(tracking.ATTRIBUTES) * 2
        and start % tracking.PAGE == 0
    )


def _surface_tag():
    # Import only on a manual page change to avoid a Surface import cycle.
    if __package__:
        from .surface import TAGS
    else:
        from surface import TAGS
    return next(TAGS)


def _next(values, value):
    return values[(values.index(value) + 1) % len(values)] if value in values else values[0]


def _value(row, unit):
    if row.level is None:
        return row.expression_label
    sign = ("−" if row.level < 0 else "+") if row.layer == "REL" else ""
    return sign + panels.readout(abs(row.level), unit)


def _note(row):
    labels = []
    if row.part:
        labels.append(f"Part {row.part}")
    if row.state == "TRACK":
        labels.append(f"↳{row.origin}")
    elif row.state == "BLOCK":
        labels.append("Block")
    if row.level is not None and row.expression.startswith("P"):
        labels.append(row.expression_label)
    return "  ".join(labels)


@dataclass(frozen=True, slots=True)
class _Read:
    kind: str
    tag: int
    sent: float
    target: tuple


class ContentSheet:
    """A single 64-value matrix and eight cue names, shared by all visible panes."""

    def __init__(self, v):
        self.v = v
        self.reset()

    def reset(self):
        self.process, self.seq = self.v.process, self.v.sequence
        self.manual = self.tracked = False
        self.layer, self.feature, self.unit = LAYERS[0], "All", UNITS[0]
        self.part = self.focus = None
        self.tools = self.after = self.attempts = 0
        self.chosen = self.cue_start = self.start = self.row = self.col = 0
        self.key = self.pending = self.window = self.page = self.boundary = None
        self.error = ""

    def _visible(self):
        v = self.v
        return (
            v.active
            and not v.keys
            and not v.guard.active
            and not getattr(v, "modal", None)
            and v.screen.uses("content")
            and v.live
            and v.data is not None
            and v.process is not None
            and v.process is v.desk.proc
            and v.process.poll() is None
            and v.sequence == v.data.sequence
        )

    def _context(self):
        if not self._visible():
            return None
        d = self.v.data
        cue = self.chosen if self.manual else d.active
        return self.v.process, d.sequence, d.revision, d.cue_total, self.manual, cue if d.cue_total else 0

    def _target(self):
        return self.key, self.start, self.cue_start

    def _clear_rows(self):
        self.pending = self.page = self.boundary = self.focus = None
        self.part = None
        self.start = self.row = self.col = self.attempts = 0
        self.error = ""

    def _sync(self):
        if self.process is not self.v.process or self.seq != self.v.sequence:
            self.reset()
        key = self._context()
        if key != self.key:
            if not key or not self.key or self.key[:4] != key[:4]:
                self.window = None
            self._clear_rows()
            self.key = key
            if key and self.cue_start >= key[3]:
                self.cue_start = 0
            self.v.request()
        return key

    def _cues(self):
        if not self.key:
            return ()
        d = self.v.data
        if d.cue_start == self.cue_start:
            return d.cues
        return self.window or ()

    def _fail(self, now):
        self.pending = None
        self.after = now + 1
        self.error = "Lecture à renouveler" if self.attempts < 2 else "Lecture indisponible · Relire"
        self.v.request()

    def tick(self, now):
        key = self._sync()
        if not key:
            return
        if self.pending:
            if not 0 <= now - self.pending.sent < TIMEOUT:
                self._fail(now)
            return
        if now < self.after or self.attempts >= 2:
            return
        _, seq, _, total, manual, cue = key
        if manual and total and not self._cues():
            kind, tag = "SURFACE", _surface_tag()
            # Ask for no fixtures and only the last pool slot. Never move
            # the common Fixture or Sequence Sheet cursors.
            # SURFACE CUES3 must match the main page when enabled.
            query = f"SURFACE {tag} 1 65535 65535 {seq} {self.cue_start}"
        elif cue and not self.page:
            kind, tag = "TRACKVIEW", next(tracking.TAGS)
            query = f"TRACKVIEW {seq}:{cue} 1 65535 {self.start} {tag}"
            if not valid_query(query):
                return
        else:
            return
        self.after = now + PERIOD
        self.attempts += 1
        self.pending = _Read(kind, tag, now, self._target())
        try:
            if not self.v.desk.poll_display(query):
                self._fail(now)
        except (OSError, ValueError):
            self._fail(now)

    def _check_windows(self, start, cues, page):
        # Cursor positions are ordinal. Cue IDs can have gaps but must
        # increase by at least the number of intervening positions.
        d = self.v.data
        positions = dict(enumerate(d.cues, d.cue_start))
        for i, row in enumerate(cues, start):
            if positions.setdefault(i, row) != row:
                raise ValueError
        previous = None
        for i, row in sorted(positions.items()):
            if previous and cue_ids.ordinal(row.id) - cue_ids.ordinal(previous[1]) < i - previous[0]:
                raise ValueError
            previous = i, row.id
            if page and row.id == page.cue:
                if (
                    (row.name, row.fade, row.delay) != (page.cue_name, page.fade, page.delay)
                    or bool(i) != bool(page.previous)
                    or i - 1 in positions
                    and page.previous != positions[i - 1].id
                ):
                    raise ValueError

    def _check_page(self, page):
        _, seq, revision, _, _, cue = self.key
        if (
            page.query != (seq, cue, 1, 65535)
            or page.revision != revision
            or page.start != self.start
            or page.start
            and not page.rows
        ):
            raise ValueError
        self._check_windows(self.cue_start, self._cues(), page)
        if self.boundary:
            identity, before, neighbor = self.boundary
            if identity != page.identity:
                raise ValueError
            if before:
                tracking.consecutive(neighbor, page.rows[0])
            else:
                tracking.consecutive(page.rows[-1], neighbor)

    def receive(self, line):
        q = self.pending
        if not q or type(line) is not str or not (head := ANSWER.match(line)):
            return False
        if head.groups() != (q.kind, str(q.tag)):
            return False
        self.pending = None
        now = time.monotonic()
        if q.target != self._target() or self.key != self._context():
            self._sync()
            return True
        try:
            if not 0 <= now - q.sent < TIMEOUT:
                raise ValueError
            if q.kind == "SURFACE":
                page = data.parse(line, q.tag, 1, 65535, 65535, self.seq, self.cue_start)
                if page.revision != self.key[2] or page.cue_total != self.key[3] or not page.cues:
                    raise ValueError
                self._check_windows(page.cue_start, page.cues, self.page)
                self.window = page.cues
            else:
                page = tracking.parse_tracking(line)
                self._check_page(page)
                self.page, self.boundary = page, None
        except ValueError:
            self._fail(now)
        else:
            self.attempts, self.error = 0, ""
            self.v.request()
        return True

    def _rows(self):
        if not self.page:
            return ()
        return tuple(
            r
            for r in self.page.rows
            if r.state in ("LOCAL", "BLOCK") or (self.tracked and r.state == "TRACK")
        )

    def _matrix(self):
        # The mask applies to this transport page. A fixture split at a
        # boundary is never presented as a complete cross-page snapshot.
        result, attrs = {}, set()
        for row in self._rows():
            if (
                (self.part is None or self.part == row.part)
                and row.attr in FEATURES[self.feature]
                and self.layer in ("All", row.layer)
            ):
                result.setdefault((row.fixture, row.layer), {})[row.attr] = row
                attrs.add(row.attr)
        columns = tuple(a for a in ORDER if a in attrs)
        return columns, tuple(sorted(result.items()))

    def action(self, key):
        if type(key) is not str or not key.startswith(PREFIX):
            return False
        if not self._sync():
            return True
        op = key[len(PREFIX) :]
        page = self.page
        if op == "mode":
            self.manual = not self.manual
            d = self.v.data
            self.window, self.cue_start = None, d.cue_start
            self.chosen = d.active or (d.cues[0].id if d.cues else 0)
        elif op == "tools":
            self.tools += 1
        elif op == "read":
            self.window = None
            self._clear_rows()
        elif op in ("tracked", "part", "feature", "layer", "unit"):
            if op == "tracked":
                self.tracked = not self.tracked
                self.part = None
            elif op == "part":
                self.part = _next((None, *sorted({r.part for r in self._rows()})), self.part)
            elif op == "feature":
                attrs = {r.attr for r in self._rows()}
                choices = tuple(n for n, names in FEATURES.items() if n == "All" or attrs.intersection(names))
                self.feature = _next(choices, self.feature)
            elif op == "layer":
                self.layer = _next(LAYERS, self.layer)
            else:
                self.unit = _next(UNITS, self.unit)
            self.row = self.col = 0
            self.focus = None
        elif op.startswith("cue:") and self.manual:
            for row in self._cues():
                if op == f"cue:{row.id}":
                    self.chosen = row.id
                    break
        elif match := re.fullmatch(r"(list|page|row|col|cell):(0|[1-9][0-9]{0,6})", op):
            name, n = match[1], int(match[2])
            if name == "list" and self.manual and n < self.v.data.cue_total:
                self.window, self.cue_start = None, n
                self.pending, self.attempts, self.error = None, 0, ""
            elif name == "page" and page and abs(n - page.start) == tracking.PAGE and n < page.total:
                before = n > page.start
                edge = page.rows[-1] if before else page.rows[0]
                part = self.part
                self._clear_rows()
                self.part = part
                self.start, self.boundary = n, (page.identity, before, edge)
            elif name == "row" and n < len(self._matrix()[1]):
                self.row = n
            elif name == "col" and n < len(self._matrix()[0]):
                self.col = n
            elif name == "cell" and page and n < len(page.rows) and page.rows[n] in self._rows():
                self.focus = n if self.focus != n else None
        self._sync()
        self.v.request()
        return True

    def _header(self, p, box, key, page):
        a, y, r, b = box
        s, h = p.scale, b - y
        w = (r - a) / s
        p.box(*box, sheet.CAP)
        label = "Off" if not self.tracked else "On"
        if page and not page.tracking:
            label = "Inactif"
        tools = (
            ("mode", "Cue Mode", "Manual" if self.manual else "Current", self.manual),
            ("tracked", "Show Tracked", label, self.tracked and bool(page and page.tracking)),
            ("part", "Part", str(self.part) if self.part is not None else "All", self.part is not None),
            ("layer", "Layer", self.layer, self.layer != "All"),
            ("feature", "Mask", self.feature, self.feature != "All"),
            ("unit", "Readout", self.unit, False),
        )
        if w < 166 + 80 * len(tools):
            n = max(1, int((w - 166) / 80))
            loop = tools[1:] if n > 1 else tools
            visible = tuple(loop[(self.tools + i) % len(loop)] for i in range(n - 1 if n > 1 else 1))
            tools = (tools[0], *visible) if n > 1 else visible
            p.button((r - 28 * s, y, r, b), PREFIX + "tools", "›", size=17, tip="Autres filtres et unités")
            r -= 28 * s
        for op, title, value, active in reversed(tools):
            l = r - min(80 * s, (r - a) - 92 * s)
            p.box(l, y, r - 1, b, SELECT if active else sheet.CHIP)
            p.txt((l + r) / 2, y + h * 0.27, title, SOFT, 10, width=r - l - 5)
            p.txt((l + r) / 2, y + h * 0.71, value, YELLOW if active else WHITE, 13, width=r - l - 4)
            p.region(PREFIX + op, (l, y, r, b), title + " · " + value)
            r = l
        x = a + 6 * s
        if r - a > 165 * s:
            p.icon("grid", a + 16 * s, y + h * 0.5, 20 * s, BLACK)
            x += 24 * s
        title = "Content Sheet"
        if page and page.sequence_name:
            title += "   ·   " + page.sequence_name
        address = f"{key[1]}:{key[-1] or '–'}" if key else "—"
        if r - x > 152 * s:
            address = f"Seq {key[1]}   Cue {key[-1] or '–'}" if key else "Hors ligne"
        if page and page.cue_name:
            address += "   ·   " + page.cue_name
        p.txt(x, y + h * 0.3, title, BLACK, 14, "w", True, width=r - x - 4)
        p.txt(x, y + h * 0.74, address, BLACK, 12, "w", width=r - x - 4)
        p.region(PREFIX + "read", (a, y, r, b), "Relire le contenu de la cue")

    def _list(self, p, box, total, selected, column):
        a, y, r, b = box
        s, d = p.scale, self.v.data
        head = min(30 * s, (b - y) * 0.36)
        capacity = min(data.CUES, max(1, int((b - y - head) / (27 * s))))
        rows = self._cues()[:capacity]
        p.box(*box, sheet.RULER)
        mid = (a + r) / 2
        nav = min(31 * s, (r - a) * 0.5)
        for x, caption, target, allowed in (
            (a, "‹", max(0, self.cue_start - capacity), self.cue_start > 0),
            (r - nav, "›", self.cue_start + capacity, self.cue_start + capacity < total),
        ):
            p.button(
                (x, y, x + nav, y + head),
                PREFIX + f"list:{target}" if allowed else "",
                caption,
                fg=WHITE if allowed else DIM,
                size=16,
                tip="Parcourir les cues",
            )
        if r - a - 2 * nav > 36 * s:
            p.txt(
                mid,
                y + head / 2,
                f"{self.cue_start+1} / {total}" if total else "Cue",
                SOFT,
                11,
                width=r - a - 2 * nav - 4,
            )
        y += head
        step = min(40 * s, (b - y) / capacity)
        for i, cue in enumerate(rows):
            t = y + i * step
            active = cue.id == d.active
            chosen = cue.id == selected
            color = "#284869" if chosen else sheet.SELECTED if i % 2 else KEY
            p.box(a + 1, t, r - 2, t + step - 1, color, GREEN if active else "", 2)
            p.txt(
                a + 6 * s,
                t + step * 0.5,
                cue.id,
                GREEN if active else WHITE,
                13,
                "w",
                chosen,
                width=min(r - a - 10 * s, column),
            )
            if r - a > column + 36 * s:
                p.txt(
                    a + 6 * s + column,
                    t + step * 0.5,
                    cue.name,
                    WHITE if chosen else SOFT,
                    12,
                    "w",
                    width=r - a - column - 11 * s,
                )
            p.region(
                PREFIX + f"cue:{cue.id}",
                (a, t, r - 1, t + step),
                f"Cue {cue.id}  {cue.name} · Afficher sans la lancer",
            )

    def _matrix_draw(self, p, box, page):
        x, y, r, b = box
        s = p.scale
        columns, rows = self._matrix()
        if not rows:
            text = "Aucune valeur sur cette page" if page.rows else "Cue sans valeur"
            p.txt((x + r) / 2, (y + b) / 2, text, SOFT, 13, width=r - x - 8)
            return (), 0
        head = min(32 * s, (b - y) * 0.38)
        capacity = min(len(rows), max(1, int((b - y - head) / (36 * s))))
        step = min(40 * s, (b - y - head) / capacity)
        gutter = min(78 * s, (r - x) * 0.42)
        count = min(len(columns), max(1, int((r - x - gutter) / (80 * s))))
        width = min(162 * s, (r - x - gutter) / count)
        p.box(x, y, r, y + head - 1, sheet.RULER)
        p.txt(x + gutter / 2, y + head / 2, "FID", WHITE, 12, width=gutter - 4)
        for j, attr in enumerate(columns[self.col : self.col + count]):
            l = x + gutter + j * width
            p.line(l, y, l, y + head, color=BLACK)
            p.txt(
                l + width / 2,
                y + head / 2,
                panels.LABELS.get(attr, attr),
                sheet.COLORS.get(attr, WHITE),
                12,
                width=width - 4,
            )
        indices = {row.key: i for i, row in enumerate(page.rows)}
        y += head
        for i, ((fixture, layer), cells) in enumerate(rows[self.row : self.row + capacity]):
            t = y + i * step
            mid = t + step / 2
            p.box(x, t, r, t + step - 1, sheet.VALUE if i % 2 else sheet.RULER)
            p.box(x, t, x + gutter - 1, t + step - 1, KEY)
            p.txt(x + gutter / 2, t + step * 0.25, fixture, WHITE, 13, bold=True, width=gutter - 5)
            p.txt(
                x + gutter / 2,
                t + step * 0.75,
                layer,
                PURPLE if layer == "REL" else sheet.NOTE,
                10,
                width=gutter - 4,
            )
            for j, attr in enumerate(columns[self.col : self.col + count]):
                l = x + gutter + j * width
                p.line(l, t, l, t + step, color=BLACK)
                if attr not in cells:
                    continue
                row = cells[attr]
                index = indices[row.key]
                if index == self.focus:
                    p.box(l + 1, t, l + width - 1, t + step - 1, sheet.SELECTED, YELLOW)
                color = {"TRACK": BLUE, "BLOCK": YELLOW}.get(row.state, PURPLE if layer == "REL" else WHITE)
                note = _note(row)
                p.txt(
                    l + width / 2,
                    t + step * 0.25 if note else mid,
                    _value(row, self.unit),
                    color,
                    13,
                    width=width - 6,
                )
                if note:
                    p.txt(l + width - 5, t + step * 0.75, note, SOFT, 10, "e", width=width - 8)
                p.region(
                    PREFIX + f"cell:{index}",
                    (l, t, l + width, t + step),
                    "  ·  ".join(tracking.explain(page, row)),
                )
        nav = []
        if self.col or count < len(columns):
            nav.append(("col", self.col, count, len(columns), "←", "→", "Attributs"))
        if self.row or capacity < len(rows):
            nav.append(("row", self.row, capacity, len(rows), "↑", "↓", "Lignes"))
        return nav, sum(len(cells) for _, cells in rows)

    def _footer(self, p, box, page, nav, count):
        x, y, r, b = box
        s = p.scale
        p.box(*box, KEY)
        info = ""
        if page:
            first = page.start + 1 if page.total else 0
            info = f"{first}–{page.start+len(page.rows)} / {page.total}"
            if r - x >= 470 * s:
                info += f" entrées   ·   {count} après filtre sur cette page"
            if page.total > tracking.PAGE:
                nav = [("page", page.start, tracking.PAGE, page.total, "◀", "▶", "Page de valeurs"), *nav]
        if nav:
            width = min(36 * s, (r - x - 65 * s) / (2 * len(nav)))
            for name, at, n, total, back, forward, tip in nav:
                for l, caption, target, enabled in (
                    (x, back, max(0, at - n), bool(at)),
                    (r - width, forward, at + n, at + n < total),
                ):
                    p.button(
                        (l, y, l + width, b),
                        PREFIX + f"{name}:{target}" if enabled else "",
                        caption,
                        fg=WHITE if enabled else DIM,
                        size=13,
                        tip=tip,
                    )
                x, r = x + width, r - width
        p.txt(
            (x + r) / 2,
            (y + b) / 2,
            self.error or info or "Lecture seule",
            ORANGE if self.error else SOFT,
            12,
            width=r - x - 6,
        )
        p.region(PREFIX + "read", (x, y, r, b), "Relire la cue · Filtres appliqués à cette page de valeurs")

    def draw(self, p, box):
        x, y, r, b = box
        original = p.scale
        try:
            # A 4 × 3 pane must remain usable even on a scaled desktop.
            p.scale = min(original, max(0.75, min((r - x) / 270, (b - y) / 135)))
            self._draw(p, box)
        finally:
            p.scale = original

    def _draw(self, p, box):
        x, y, r, b = box
        s = p.scale
        h = b - y
        p.box(*box, sheet.GAP)
        if r - x < 200 * s or h < 110 * s:
            p.txt((x + r) / 2, (y + b) / 2, "Agrandir Content Sheet", SOFT, 12, width=r - x - 4)
            return
        key = self._context()
        if key != self.key:
            key = None
        page = self.page if key else None
        top, end = y + min(43 * s, h * 0.3), b - min(30 * s, h * 0.21)
        self._header(p, (x, y, r, top), key, page)
        left = x
        if key and self.manual:
            # Deux cues peuvent ne différer que par leur dernier millième.
            widest = max(
                (p.face(13, True).measure(str(c.id)) for c in self._cues()
                 if isinstance(c.id, cue_ids.CueNumber)), default=0,
            )
            column = max(54 * s, widest + 4 * s)
            left += min(222 * s, max(57 * s, (r - x) * 0.24, widest + 12 * s))
            self._list(p, (x, top, left, end), key[3], key[5], column)
        nav, count = (), 0
        if page:
            if self.focus is not None and end - top >= 118 * s:
                row = page.rows[self.focus]
                end -= 37 * s
                lines = tracking.explain(page, row)
                p.box(left, end, r, end + 37 * s, sheet.SELECTED)
                for i, text in enumerate((lines[0], f"{lines[1]}   ·   {lines[2]}")):
                    p.txt(
                        left + 5 * s,
                        end + (10 + 16 * i) * s,
                        text,
                        YELLOW if not i else SOFT,
                        11,
                        "w",
                        width=r - left - 10 * s,
                    )
                p.region(PREFIX + f"cell:{self.focus}", (left, end, r, end + 37 * s), "Fermer le détail")
            nav, count = self._matrix_draw(p, (left + 1, top, r, end), page)
        else:
            text = "En attente du pupitre"
            if key:
                text = self.error or (
                    "Lecture…" if key[5] else "Aucune cue active · Manual" if key[3] else "Séquence sans cue"
                )
            p.txt(
                (left + r) / 2, (top + end) / 2, text, ORANGE if self.error else SOFT, 13, width=r - left - 8
            )
        self._footer(p, (x, b - min(30 * s, h * 0.21), r, b), page, nav, count)
