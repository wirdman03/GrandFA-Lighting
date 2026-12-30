"""Pistes et lecteur timecode. Le cadrage et les sélections restent dans le panneau.

Référence fonctionnelle des modes Timeline, Text et Both
https://help.malighting.com/grandMA3/2.5/HTML/timecode_viewer.html
"""

from collections import deque
import math
import re
from time import monotonic
from typing import NamedTuple

if __package__:
    from . import latency, timeline as tc
    from .surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, GREEN, RED, CYAN, ORANGE, KEY, BAR, SELECT
else:
    import latency, timeline as tc
    from surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, GREEN, RED, CYAN, ORANGE, KEY, BAR, SELECT


PREFIX, VIEW, CLOCK = "timeline:", "TCVIEW", "TC LATENCY"
PERIOD = 0.25
PAGE_QUERY = re.compile(r"TCVIEW (0|[1-9][0-9]{0,4}) 0 (0|[1-9][0-9]{0,19}) ([1-9][0-9]{0,19})")
HEAD_QUERY = re.compile(r"TC LATENCY ([1-9][0-9]{0,19})")
ANSWER = re.compile(r"(?:OK|ERR) (TCVIEW|TC LATENCY) #([1-9][0-9]{0,19})(?= |$)")
CAP, CHIP, RULE, CANVAS, GRID = "#9999a4", "#696972", "#202024", "#101014", "#303039"
CUE, LEVEL, HEAD = "#84c8ff", "#64dfb0", "#ff7086"
MODES = ("Timeline", "Text", "Both")


def valid_query(text):
    """Whitelist for poll_display. No seek, transport, edit or calibration suffix."""
    if type(text) is not str:
        return False
    if match := HEAD_QUERY.fullmatch(text):
        return int(match[1]) <= tc.MAX
    if match := PAGE_QUERY.fullmatch(text):
        sid, offset, tag = map(int, match.groups())
        return sid <= 65535 and offset <= tc.MAX and offset % tc.PAGE == 0 and tag <= tc.MAX
    return False


def _stamp(face, ms, width):
    """Drop only leading zeros. For enormous timestamps, give a labelled lower bound."""
    whole = tc.stamp(ms)
    values = [whole, whole.removeprefix("00:")]
    if ms >= 3600000:
        values += [whole.lstrip("0"), f"≥{ms//3600000} h"]
    if ms >= 360000000:
        values.append("≥100 h")
    return next((label for label in values if face.measure(label) <= width), "—")


class _Request(NamedTuple):
    verb: str
    tag: int
    sent: float
    target: tuple


class _Head(NamedTuple):
    mode: str
    position: int
    source: str
    sent: float


class TimelineSheet:
    """One page, one outstanding read and one clock for all visible timeline panes."""

    def __init__(self, v):
        self.v = v
        # The two verb-specific counters belong to the corresponding detailed editors.
        # Keep a bounded list of our own tickets even across resets to drain late replies.
        self.tickets = deque(maxlen=48)
        self.serial = 0
        self.reset()

    def reset(self):
        self.process = self.v.process
        self.key = self.last_clock = None
        self.after = self.floor = 0
        self.follow = self.filtered = False
        self.mode = MODES[0]
        self._clear()

    def _clear(self, offset=0, boundary=None):
        self.serial += 1
        self.offset, self.boundary = offset, boundary
        self.pending = self.page = self.head = None
        self.error = ""
        self.attempts = self.top = 0
        self.track = self.selected = None
        self.tracks = {}
        self.view = tc.Window()

    def _context(self):
        v = self.v
        if (
            not v.active
            or v.keys
            or v.guard.active
            or getattr(v, "modal", None)
            or not v.screen.uses("timeline")
            or not v.live
            or v.data is None
            or v.sequence != v.data.sequence
            or v.process is None
            or v.process is not v.desk.proc
            or v.desk.closing
            or v.desk.lost
            or v.data.revision < self.floor
        ):
            return None
        try:
            if v.process.poll() is not None:
                return None
        except (OSError, ValueError, RuntimeError):
            return None
        return (id(v.process), v.data.revision, v.sequence if self.filtered else 0)

    def _sync(self):
        if self.process is not self.v.process:
            self.reset()
        key = self._context()
        if key != self.key:
            self._clear()
            self.key = key
            self.last_clock = None
            self.v.request()
        return key

    def _fail(self, now):
        self.pending = self.head = None
        self.after = now + 0.8
        self.error = "Lecture à renouveler" if self.attempts < 2 else "Relire"
        self.v.request()

    def tick(self, now):
        if not self._sync():
            return
        if self.head and not 0 <= now - self.head.sent < latency.FRESH:
            self.head = None
            self.v.request()
        if self.pending:
            if not 0 <= now - self.pending.sent < latency.FRESH:
                self._fail(now)
            return
        if self.attempts >= 2 or now < self.after:
            return
        if self.page is None:
            verb, tag = VIEW, next(tc.TAGS)
            command = tc.Query(self.key[2], 0, self.offset).command(tag)
        else:
            verb, tag = CLOCK, next(tc.CLOCK_TAGS)
            command = f"{CLOCK} {tag}"
        self.after = now + PERIOD
        self.attempts += 1
        if not valid_query(command):
            self._fail(now)
            return
        self.pending = _Request(verb, tag, now, (self.key, self.offset))
        self.tickets.append((verb, str(tag)))
        try:
            if not self.v.desk.poll_display(command):
                self._fail(now)
        except (OSError, ValueError, RuntimeError):
            self._fail(now)

    def _accept_page(self, page):
        if self.boundary:
            total, forward, edge = self.boundary
            if (
                page.total != total
                or not page.points
                or (page.points[0].key <= edge if forward else page.points[-1].key >= edge)
            ):
                raise ValueError
        self.page, self.boundary = page, None
        self.view = tc.frame(page.points)
        for index, event in enumerate(page.points):
            self.tracks.setdefault(event.sid, []).append(index)
        self.tracks = dict(sorted(self.tracks.items()))

    def _accept_clock(self, reading):
        prev = self.last_clock
        if prev and (
            reading.generation < prev.generation
            or reading.generation == prev.generation
            and reading.offsets != prev.offsets
        ):
            raise ValueError
        self.last_clock = reading

    def receive(self, line):
        if type(line) is not str or not (match := ANSWER.match(line)) or match.groups() not in self.tickets:
            return False
        req = self.pending
        if not req or match.groups() != (req.verb, str(req.tag)):
            return True
        self.pending = None
        if not self._sync() or req.target != (self.key, self.offset):
            return True
        now = monotonic()
        try:
            if (
                not line.startswith("OK ")
                or not 0 <= now - req.sent < latency.FRESH
                or len(line) > (16384 if req.verb == VIEW else 640)
                or not line.isascii()
                or not line.isprintable()
            ):
                raise ValueError
            fields = line[match.end() + 1 :].split(" ")
            if req.verb == VIEW:
                sample = tc.parse_view(fields, tc.Query(self.key[2], 0, self.offset))
                if sample.mode == "STOPPED" and sample.position:
                    raise ValueError
                source = ""
            else:
                sample = latency.parse(fields)
                source = sample.active or ""
            if sample.revision < self.key[1]:
                raise ValueError
            if sample.revision > self.key[1]:
                # Wait for SURFACE to catch up. Never overlay a new head on old events.
                self.floor = sample.revision
                self._sync()
                return True
            if req.verb == VIEW:
                self._accept_page(sample)
            else:
                self._accept_clock(sample)
        except ValueError:
            self._fail(now)
            return True
        current = _Head(sample.mode, sample.position, source, req.sent)
        changed = not self.head or current[:3] != self.head[:3] or bool(self.error)
        self.head, self.attempts, self.error = current, 0, ""
        self.floor = sample.revision
        if self.follow:
            self._follow()
        if changed:
            self.v.request()
        return True

    def _follow(self):
        if self.head and 0 <= monotonic() - self.head.sent < latency.FRESH:
            position, view = self.head.position, self.view
            margin = view.span // 10
            if position < view.left + margin or position > view.right - margin:
                self.view = view.pan(position - view.left - view.span // 3)

    def _indices(self):
        return self.tracks[self.track] if self.track else range(len(self.page.points))

    def _pick(self, index, reveal=False):
        event = self.page.points[index]
        self.selected = index
        if self.track != event.sid:
            self.track = None
        if reveal:
            self.top = tuple(self.tracks).index(event.sid)
        self.follow = False
        if not self.view.left <= event.at <= self.view.right:
            self.view = self.view.pan(event.at - self.view.left - self.view.span // 2)

    def _zoom(self, closer):
        window = self.view
        focus = window.left + window.span // 2
        if self.head and window.left <= self.head.position <= window.right:
            focus = self.head.position
        if self.selected is not None:
            at = self.page.points[self.selected].at
            if window.left <= at <= window.right:
                focus = at
        self.view = window.zoom(focus, closer)
        self.follow = False

    def _key(self, name, value):
        return f"{PREFIX}{name}:{self.serial}:{value}"

    def action(self, key):
        if not isinstance(key, str) or not key.startswith(PREFIX):
            return False
        if not self._sync():
            return True
        op = key[len(PREFIX) :]
        page = self.page
        if op == "setup":
            self.v.open_timeline()
        elif op == "read":
            if self.error and self.pending is None:
                self.after = self.attempts = 0
                self.error = ""
        elif op == "filter":
            self.filtered = not self.filtered
            self._sync()
        elif op in ("mode", "compact"):
            modes = MODES if op == "mode" else MODES[:2]
            current = self.mode if self.mode in modes else modes[0]
            self.mode = modes[(modes.index(current) + 1) % len(modes)]
        elif page is None:
            return True
        elif op == "head":
            self._follow()
        elif op == "follow":
            self.follow = not self.follow
            if self.follow:
                self._follow()
        elif op in ("plus", "minus"):
            self._zoom(op == "plus")
        elif op == "fit":
            self.view = tc.frame(page.points)
            self.follow = False
        elif op in ("left", "right"):
            self.follow = False
            delta = max(1, self.view.span // 2)
            self.view = self.view.pan(delta if op == "right" else -delta)
        elif op in ("before", "after"):
            forward = op == "after"
            if not page.last if forward else not page.first:
                edge = page.points[-1 if forward else 0].key
                offset = self.offset + (tc.PAGE if forward else -tc.PAGE)
                self._clear(offset, (page.total, forward, edge))
        elif op in ("prev", "next"):
            items = self._indices()
            if items:
                forward = op == "next"
                i = items.index(self.selected) if self.selected in items else (-1 if forward else 0)
                self._pick(items[(i + (1 if forward else -1)) % len(items)], True)
        elif match := re.fullmatch(
            r"(pick|row|block|track|scroll):([1-9][0-9]{0,19}):(0|[1-9][0-9]{0,4})", op
        ):
            name, serial, index = match[1], int(match[2]), int(match[3])
            if serial != self.serial:
                return True
            if name == "scroll" and index < len(self.tracks):
                self.top = index
            elif name == "track" and index in self.tracks:
                self.track = None if self.track == index else index
                self.selected = None
            elif name not in ("scroll", "track") and index < len(page.points):
                self._pick(index, name != "pick")
            else:
                return False
        else:
            return False
        self.v.request()
        return True

    def _bar(self, p, box, active, mode, head):
        x, y, r, b = box
        w, h = r - x, b - y
        compact = w < 595
        live = active and self.page is not None
        scale = min(1.25, max(1, w / 930))
        size = (10 if w < 345 else 12 if compact else 13 * scale) / p.scale
        p.box(*box, CAP)
        tools = [
            ("setup", "Edit", "Setup", 37, 61, False, "Ouvrir la frise détaillée", active),
            (
                "mode" if not compact else "compact",
                "View Mode",
                mode,
                39,
                76,
                mode != MODES[0],
                "Frise, liste ou affichage côte à côte",
                active,
            ),
            (
                "filter",
                "Tracks",
                f"S{self.v.sequence}" if self.filtered else "All",
                30,
                68,
                self.filtered,
                f"Afficher la séquence {self.v.sequence} ou toutes les pistes",
                active,
            ),
        ]
        if mode != "Text":
            tools.extend(
                [
                    (
                        "follow",
                        "Follow",
                        "On" if self.follow else "Off",
                        30,
                        58,
                        self.follow,
                        "Faire défiler la vue avec la tête de lecture",
                        live,
                    ),
                    ("plus", "", "+", 24, 36, False, "Zoom avant", live and self.view.span > 10),
                    ("fit", "", "Fit", 27, 42, False, "Cadrer la page temporelle", live),
                    ("minus", "", "−", 24, 36, False, "Zoom arrière", live and self.view.span < tc.MAX),
                ]
            )
        for op, title, value, small, width, lit, tip, enabled in tools:
            step = small + (7 if w >= 345 else 0) if compact else width * scale
            a = r - step
            if compact or h < 34 or not title:
                if compact:
                    value = {"Timeline": "Frise", "Both": "Mix"}.get(value, value)
                    if op == "filter" and self.filtered:
                        value = "Seq"
                    if op == "follow":
                        value = "Auto"
                p.button(
                    (a, y, r, b),
                    PREFIX + op if enabled else "",
                    value,
                    lit,
                    fg=None if enabled else DIM,
                    size=size,
                    bg=SELECT if lit else KEY,
                    tip=tip,
                )
            else:
                p.box(a, y, r - 1, b, SELECT if lit else CHIP)
                p.txt((a + r) / 2, y + h * 0.28, title, SOFT, 10 * scale / p.scale, width=step - 4)
                p.txt(
                    (a + r) / 2,
                    y + h * 0.71,
                    value,
                    YELLOW if lit else WHITE,
                    size,
                    bold=True,
                    width=step - 4,
                )
                if enabled:
                    p.region(PREFIX + op, (a, y, r, b), tip)
            r = a
        if active and self.error:
            p.button(
                (x, y, r, b),
                PREFIX + "read" if not self.pending else "",
                "Relire" if r - x >= 45 else "↻",
                fg=ORANGE,
                tip="Relancer la lecture du timecode",
                size=size,
            )
            return
        start = x + 6
        if r - x >= 141:
            radius = min(h * 0.31, 13)
            cx, cy = x + radius + 6, (y + b) / 2
            p.circle(cx, cy, radius, CAP, BLACK, 1.7)
            p.line(cx, cy - radius * 0.62, cx, cy, cx + radius * 0.54, cy + radius * 0.19, color=BLACK, w=1.7)
            start += radius * 2 + 7
        text = "Timecode" if r - start >= 72 else "TC"
        if self.filtered and r - start >= 175:
            text += f"   ·   Seq {self.v.sequence}"
        if head:
            state = tc.STATES[head.mode]
            if r - start >= 215 and head.source:
                state = head.source + " · " + state
            if p.face(size, True).measure(text + "   ·   " + state) <= r - start - 5:
                text += "   ·   " + state
            elif head.mode == "LOST":
                text = "Perdu" if r - start >= 40 else "!"
        p.txt(start, (y + b) / 2, text, BLACK, size, "w", True, width=r - start - 3)

    def _status(self, p, box, head):
        x, y, r, b = box
        h, w = b - y, r - x
        p.box(*box, BLACK)
        color = DIM
        text, name = "—", "En attente"
        if head:
            text, name = tc.stamp(head.position), tc.STATES[head.mode]
            if head.source:
                name = head.source + " · " + name
                if p.face(10 / p.scale).measure(name) > w - 5:
                    name = head.source + " · Perdu" if head.mode == "LOST" else tc.STATES[head.mode]
            color = {"PLAYING": GREEN, "SYNC": CYAN, "LOST": RED, "REVERSE": ORANGE, "PAUSED": YELLOW}.get(
                head.mode, SOFT
            )
        size = min(15, max(10, (w - 10) / 8)) / p.scale
        label = text
        while size * p.scale > 10 and p.face(size, True, True).measure(label) > w - 9:
            size -= 1 / p.scale
        if head:
            label = _stamp(p.face(size, True, True), head.position, w - 7)
        if h >= 32:
            p.txt((x + r) / 2, y + h * 0.26, name, color, 10 / p.scale, width=w - 5)
        else:
            p.box(x + 1, y + 2, x + 3, b - 2, color)
        p.txt(
            (x + r) / 2,
            y + h * (0.71 if h >= 32 else 0.5),
            label,
            color,
            size,
            bold=True,
            mono=True,
            width=w - 7,
        )
        if head:
            p.region(PREFIX + "head", box, f"{name} · {text} · Recentrer la vue")

    def _tracks(self, p, box, rows, pitch):
        x, y, r, b = box
        for i, sid in enumerate(rows):
            top = y + i * pitch
            indices = self.tracks[sid]
            chosen = self.track == sid
            lit = chosen or self.selected in indices
            p.box(x, top + 1, r - 1, top + pitch - 1, "#46412b" if lit else KEY)
            p.box(x + 1, top + 2, x + 4, top + pitch - 2, YELLOW if lit else CUE)
            roomy = r - x > 105
            label = f"Seq {sid}" if roomy else f"S{sid}"
            size = (14 if roomy else 11) / p.scale
            p.txt(
                x + 8, top + pitch * 0.33, label, YELLOW if lit else WHITE, size, "w", True, width=r - x - 11
            )
            cue_count = sum(not self.page.points[n].level for n in indices)
            count = f"{len(indices)} pts"
            if roomy and pitch >= 57:
                count = f"{cue_count} cues   {len(indices)-cue_count} niv."
            p.txt(x + 8, top + pitch * 0.71, count, SOFT, 10 / p.scale, "w", width=r - x - 11)
            p.region(
                self._key("track", sid),
                (x, top, r - 1, top + pitch),
                f"Séquence {sid} · Filtrer la liste et le parcours des événements",
            )

    def _ruler(self, p, box, top, left, width):
        x, y, r, b = box
        p.box(x, y, r, top, RULE)
        font = 11 / p.scale
        minimum = max(1, (self.view.span * 83 + width - 1) // width)
        base = 10 ** (len(str(minimum)) - 1)
        step = next(n * base for n in (1, 2, 5, 10) if n * base >= minimum)
        division = max(1, step // 5)
        end = x + 22
        for at in range(
            (self.view.left + division - 1) // division * division, self.view.right + 1, division
        ):
            a = left + self.view.x(at, width) - tc.GUTTER
            if at % step:
                p.line(a, top - 4, a, top, color=CHIP)
                continue
            p.line(a, top - 6, a, top, color=SOFT)
            p.line(a, top + 1, a, b - 1, color=GRID)
            text = tc.stamp(at)
            if step >= 1000 and at % 1000 == 0:
                text = text[:-4]
            if text.startswith("00:"):
                text = text[3:]
            length = p.face(font, False, True).measure(text)
            start = max(x + 23, min(a - length / 2, r - 23 - length))
            if start >= end and start + length <= r - 20:
                p.txt(start, (y + top) / 2 - 1, text, SOFT, font, "w", mono=True)
                end = start + length + 5
        for op, a, glyph, live in (
            ("left", x, "‹", self.view.left > 0),
            ("right", r - 20, "›", self.view.right < tc.MAX),
        ):
            p.button(
                (a, y, a + 20, top),
                PREFIX + op if live else "",
                glyph,
                fg=WHITE if live else DIM,
                size=15 / p.scale,
                tip="Décaler uniquement la fenêtre temporelle",
            )

    def _lane(self, p, lane, indices, left, width, levels):
        x, y, r, b = lane
        view, page = self.view, self.page

        def px(at):
            return left + view.x(at, width) - tc.GUTTER

        def py(code):
            return b - 5 - (b - y - 10) * code / 65535

        if levels:
            marks = [page.points[n] for n in indices]
            for start, a, end, c, tail in tc.segments(marks, view, page.first, page.last):
                p.line(px(start), py(a), px(end), py(c), color="#39735e" if tail else LEVEL, w=1.6)
        # A shared hit area cycles dense points. The text list still exposes each one.
        groups = []
        for n in indices:
            mark = page.points[n]
            if not view.left <= mark.at <= view.right:
                continue
            a = px(mark.at)
            if not groups or a - groups[-1][0] >= 14:
                groups.append((a, []))
            groups[-1][1].append(n)
            color = YELLOW if self.selected == n else LEVEL if levels else CUE
            if levels:
                p.circle(a, py(mark.value), 3.6, color, BLACK)
            else:
                p.line(a, y + 3, a, b - 2, color=color, w=2)
                p._put("polygon", (a - 4, y + 3, a + 5, y + 3, a, y + 9), fill=color, outline="")
        for i, (anchor, members) in enumerate(groups):
            chosen = self.selected in members
            n = self.selected if chosen else members[0]
            mark = page.points[n]
            a = px(mark.at)
            end = groups[i + 1][0] - 6 if i + 1 < len(groups) else r - 1
            color = YELLOW if chosen else LEVEL if levels else CUE
            if chosen:
                p.box(a - 5, y + 1, a + 5, b - 1, "", YELLOW)
            text = mark.label if len(members) == 1 else f"×{len(members)}"
            hit_right = max(a + 21, px(page.points[members[-1]].at) + 6)
            if end - a >= 23:
                caption = f"C{mark.value}" if not levels and len(members) == 1 and end - a < 58 else text
                size = min(13, max(10, (b - y) * 0.4)) / p.scale
                if p.face(size, chosen).measure(caption) <= end - a - 8:
                    ypos = (y + b) / 2
                    if levels and b - y >= 28:
                        ypos = y + 9 if mark.value < 32768 else b - 9
                    p.txt(a + 7, ypos, caption, color, size, "w", chosen)
                    hit_right = max(hit_right, a + 10 + p.face(size, chosen).measure(caption))
            target = members[(members.index(n) + 1) % len(members)] if chosen else n
            tip = f"Seq {mark.sid} · {tc.stamp(mark.at)} · {mark.label}"
            if len(members) > 1:
                tip += f" · Parcourir {len(members)} points"
            hit = (max(x, anchor - 6), y, min(end, hit_right), b)
            p.region(self._key("pick", target), hit, tip)

    def _graph(self, p, box, top, rows, pitch, head):
        x, y, r, b = box
        left, width = x + 7, max(1, int(r - x - 14))
        for i in range(len(rows)):
            u = top + i * pitch
            p.box(x, u + 1, r, u + pitch - 1, "#19191e" if i % 2 else "#141418")
        self._ruler(p, box, top, left, width)
        for i, sid in enumerate(rows):
            u = top + i * pitch
            cues, levels = [], []
            for n in self.tracks[sid]:
                (levels if self.page.points[n].level else cues).append(n)
            split = u + pitch * 0.48 if levels and cues else u if levels else u + pitch
            if cues and levels:
                p.line(x, split, r, split, color=GRID)
            if cues:
                self._lane(p, (x, u + 1, r, split), cues, left, width, False)
            if levels:
                self._lane(p, (x, split, r, u + pitch - 1), levels, left, width, True)
        if head and self.view.left <= head.position <= self.view.right:
            a = left + self.view.x(head.position, width) - tc.GUTTER
            color = RED if head.mode == "LOST" else HEAD
            p.line(a, top - 1, a, b - 1, color=color, w=1.6)
            p._put("polygon", (a - 6, top - 6, a + 6, top - 6, a, top + 3), fill=color, outline="")

    def _table(self, p, box, top):
        x, y, r, b = box
        w = r - x
        rows = self._indices()
        count = max(1, int((b - top) / max(22, min(33, w * 0.1))))
        index = rows.index(self.selected) if self.selected in rows else 0
        start = index // count * count
        pitch = min(37, (b - top) / count)
        p.box(x, y, r, top, RULE)
        first = min(w * 0.44, 141)
        second = min(w * 0.21, 65)
        for a, title in (
            (x + first / 2 + 7, "Time"),
            (x + first + second / 2, "Seq"),
            ((x + first + second + r) / 2 - 7, "Event"),
        ):
            p.txt(a, (y + top) / 2, title, SOFT, (11 if w >= 208 else 10) / p.scale)
        for a, target, glyph in ((x, start - count, "‹"), (r - 21, start + count, "›")):
            if 0 <= target < len(rows):
                p.button(
                    (a, y, a + 21, top),
                    self._key("block", rows[target]),
                    glyph,
                    size=16 / p.scale,
                    tip="Autres événements de cette page",
                )
        for i, n in enumerate(rows[start : start + count]):
            event = self.page.points[n]
            selected = n == self.selected
            u = top + i * pitch
            area = (x, u, r, u + pitch)
            color = YELLOW if selected else LEVEL if event.level else CUE
            p.box(x, u + 1, r, u + pitch - 1, "#474022" if selected else KEY if i % 2 else RULE)
            p.box(x + 1, u + 2, x + 4, u + pitch - 2, color)
            full = tc.stamp(event.at)
            size = (12 if w >= 239 else 10) / p.scale
            mid = u + pitch / 2
            text = _stamp(p.face(size, False, True), event.at, first - 10)
            p.txt(x + 7, mid, text, WHITE, size, "w", width=first - 10, mono=True)
            p.txt(x + first + second / 2, mid, str(event.sid), SOFT, size, width=second - 1)
            label = event.label
            if p.face(size, selected).measure(label) > w - first - second - 8:
                label = label.replace("Cue ", "C").replace(" %", "%")
            p.txt(r - 5, mid, label, color, size, "e", selected, width=w - first - second - 8)
            p.region(self._key("row", n), area, f"Seq {event.sid} · {full} · {event.label}")

    def _footer(self, p, box, first, capacity):
        x, y, r, b = box
        w, h = r - x, b - y
        page = self.page
        size = min(14, max(10, h * 0.45), max(10, w / 27)) / p.scale
        # At most six touch targets share the strip with the page and selection.
        dx = max(21, min(h * 1.25, 41, (w - 141) / 6))
        p.box(*box, RULE)
        if len(self.tracks) > capacity:
            for target, glyph, live in (
                (first - 1, "↑", first > 0),
                (first + 1, "↓", first + capacity < len(self.tracks)),
            ):
                p.button(
                    (x, y, x + dx, b),
                    self._key("scroll", target) if live else "",
                    glyph,
                    fg=WHITE if live else DIM,
                    size=size,
                    tip="Faire défiler les pistes",
                )
                x += dx
        if page.total > tc.PAGE:
            r -= dx
            p.button(
                (r, y, r + dx, b),
                PREFIX + "after" if not page.last else "",
                "›",
                size=size * 1.15,
                fg=WHITE if not page.last else DIM,
                tip="Page temporelle suivante",
            )
            text = f"{self.offset//tc.PAGE+1}/{(page.total+tc.PAGE-1)//tc.PAGE}"
            room = min(w * 0.17, p.face(size).measure(text) + 11)
            p.txt(r - room / 2, (y + b) / 2, text, SOFT, size, width=room - 2)
            r -= room + dx
            p.button(
                (r, y, r + dx, b),
                PREFIX + "before" if not page.first else "",
                "‹",
                size=size * 1.15,
                fg=WHITE if not page.first else DIM,
                tip="Page temporelle précédente",
            )
        if page.points:
            p.button(
                (x, y, x + dx, b),
                PREFIX + "prev",
                "‹",
                size=size * 1.25,
                bg=BAR,
                tip="Sélectionner le point précédent",
            )
            p.button(
                (r - dx, y, r, b),
                PREFIX + "next",
                "›",
                size=size * 1.25,
                bg=BAR,
                tip="Sélectionner le point suivant",
            )
            x += dx
            r -= dx
        if self.selected is not None:
            point = page.points[self.selected]
            label = f"S{point.sid}   {point.label}"
            if p.face(size).measure(label) > r - x - 6:
                label = f"{point.sid}{'=' if point.level else ':'}{point.value}"
            stamp = tc.stamp(point.at)
            if p.face(size).measure(label + "   " + stamp) < r - x - 6:
                label += "   " + stamp
        elif self.track:
            label = f"Seq {self.track}   ·   {len(self._indices())} pts"
        elif w < 380:
            label = f"{len(page.points)} pts"
        else:
            label = f"{len(self.tracks)} pistes   ·   {len(page.points)} points"
            if page.total > tc.PAGE and r - x > 360:
                label += "   ·   Courbes limitées à la page"
        while size * p.scale > 10 and p.face(size).measure(label) > r - x - 6:
            size -= 1 / p.scale
        p.txt(
            (x + r) / 2,
            (y + b) / 2,
            label,
            YELLOW if self.selected is not None else SOFT,
            size,
            width=r - x - 6,
        )

    def draw(self, p, box):
        x, y, r, b = math.ceil(box[0]), math.ceil(box[1]), math.floor(box[2]), math.floor(box[3])
        w, h = r - x, b - y
        p.box(x, y, r, b, CANVAS)
        if w < 239 or h < 105:
            if w >= 78 and h >= 20:
                p.txt((x + r) / 2, (y + b) / 2, "Timecode", SOFT, 11 / p.scale)
            return
        active = bool(self._sync())
        mode = "Timeline" if self.mode == "Both" and w < 595 else self.mode
        bar = y + max(23, min(44, h * 0.12))
        top = bar + max(20, min(38, h * 0.108))
        foot = b - max(21, min(37, h * 0.10))
        gutter = x + max(74, min(151, w * 0.18))
        head = self.head if self.head and 0 <= monotonic() - self.head.sent < latency.FRESH else None
        self._bar(p, (x, y, r, bar), active, mode, head)
        if not self.page:
            note = self.error or ("Lecture des pistes" if active else "Timecode en attente")
            p.txt((x + r) / 2, (bar + b) / 2, note, ORANGE if self.error else SOFT, 12 / p.scale)
            return
        self._status(p, (x, bar, gutter, top), head)
        capacity = max(1, int((foot - top) / min(78, max(41, w * 0.075))))
        first = min(self.top, max(0, len(self.tracks) - capacity))
        rows = tuple(self.tracks)[first : first + capacity]
        pitch = min(140, (foot - top) / max(len(rows), 1))
        self._tracks(p, (x, top, gutter, foot), rows, pitch)
        table = r - min(340, max(220, w * 0.30))
        if mode != "Text":
            self._graph(p, (gutter, bar, table - 1 if mode == "Both" else r, foot), top, rows, pitch, head)
        if mode != "Timeline":
            self._table(p, (table if mode == "Both" else gutter, bar, r, foot), top)
        if not rows:
            name = f" · Seq {self.key[2]}" if self.filtered else ""
            p.txt((x + r) / 2, (top + foot) / 2, "Aucun événement" + name, DIM, 12 / p.scale, width=w - 12)
        self._footer(p, (x, foot, r, b), first, capacity)
