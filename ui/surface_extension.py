"""Complementary Dimmer pages. Only a complete, current set reaches the canvas."""

from dataclasses import dataclass
import time

if __package__:
    from . import surface_cue_number as cue_ids
    from . import profiles, surface_data as data, surface_layers as layers, surface_layer_view as feed
else:
    import surface_cue_number as cue_ids
    import profiles
    import surface_data as data
    import surface_layers as layers
    import surface_layer_view as feed


LIMIT = 64
SIZE = data.FIXTURES
TTL = 1.4  # Measured from the first read, including all subsequent pages.
PERIOD = 0.75  # At most six supplemental reads per cycle.
GAP = 0.06  # One outstanding query, never a burst on a single desk tick.


def _state(page):
    # A moving effect can legitimately change numeric levels between samples.
    return (
        page.revision,
        page.universe,
        page.total,
        page.sequence,
        page.cue_total,
        page.active,
        page.mode,
        page.priority,
        page.fader,
        page.master,
        page.blind,
        getattr(page, "muted", False),
        page.selected,
        page.first,
        tuple(n is not None for n in page.programmer),
        page.absolute,
        page.relative,
        page.inactive,
        page.clear,
    )


def _identity(fx):
    return (
        fx.id,
        fx.address,
        fx.mode,
        fx.rank,
        fx.virtual,
        fx.cells,
        tuple(n is not None for n in fx.values),
    )


def _check_fixtures(first, pages):
    ids, ranks = set(), set()
    absolute = relative = inactive = end = 0
    for page in (first, *pages):
        for fx in page.fixtures:
            if fx.id in ids or fx.address <= end or (fx.rank and fx.rank in ranks):
                raise ValueError
            ids.add(fx.id)
            ranks.add(fx.rank)
            end = fx.address + (1 if fx.mode == "CUSTOM" else profiles.span(fx.mode)) - 1
            for marker in fx.cells:
                absolute += bool(marker & 1)
                relative += bool(marker & 4)
                inactive += bool(marker & 2) + bool(marker & 8)
    if absolute > first.absolute or relative > first.relative or inactive > first.inactive:
        raise ValueError


def _sources(layer, rows):
    if layer == "GRIDPOS":
        return tuple(row.grid for row in rows)
    if layer in layers.LIVE_LAYERS:
        return tuple(
            (c.sequence, c.origin, c.priority, c.releasing)
            for row in rows
            for c in row.values
            if c and c.sequence
        )
    if layer == "DMX":
        return tuple(c.slots for row in rows for c in row.values if c and c.slots)
    return ()


@dataclass(frozen=True)
class Window:
    process: object
    context: tuple
    state: tuple
    shape: tuple
    layer: str
    cue: cue_ids.CueId
    sources: tuple
    pages: int


class Extension:
    def __init__(self, v, tags=None):
        if tags is None:
            if __package__:
                from .surface import TAGS as tags
            else:
                from surface import TAGS as tags
        self.v, self.tags = v, tags
        self.capacity = SIZE
        self.reset()

    def reset(self):
        self.window = self.ready = None
        self.until = self.after = self.next_send = self.failures = 0
        self.note = ""
        self._discard()

    def _discard(self):
        self.pending = self.began = None
        self.pages, self.details = [], []

    def _context(self):
        v = self.v
        if (
            type(self.capacity) is not int
            or not SIZE < self.capacity <= LIMIT
            or not v.active
            or not v.live
            or v.keys
            or v.guard.active
            or not v.screen.uses("dimmer")
            or v.process is None
            or v.process is not v.desk.proc
            or v.process.poll() is not None
        ):
            return None
        d = v.data
        if (
            not d
            or d.revision < v.desk.readout.feed.floor
            or len(d.fixtures) != SIZE
            or v.context() != (d.universe, d.start, d.base, d.sequence, d.cue_start)
        ):
            return None
        needed = min(self.capacity, d.total - d.start) - SIZE
        if needed <= 0:
            return None
        layer = v.dimmer.layer
        cue = d.active if layer in layers.CUE_LAYERS else 0
        sources = ()
        if layer != "OUTPUT":
            if layer not in layers.LAYERS or (layer in layers.CUE_LAYERS and not cue):
                return None
            head = v.dimmer.detail.current()
            if (
                not head
                or head.revision != d.revision
                or head.layer != layer
                or head.page
                or head.attrs != data.ATTRS
                or head.universe != d.universe
                or head.start != d.start
                or head.total != d.total
                or head.blind != d.blind
                or head.sequence != d.sequence
                or head.cue != cue
                or len(head.rows) != SIZE
                or any((r.id, r.address) != (f.id, f.address) for r, f in zip(head.rows, d.fixtures))
            ):
                return None
            sources = _sources(layer, head.rows)
        return Window(
            v.process,
            v.context(),
            _state(d),
            tuple(map(_identity, d.fixtures)),
            layer,
            cue,
            sources,
            (needed + SIZE - 1) // SIZE,
        )

    def _matches(self, window):
        return self.window == window and (window is None or self.window.process is window.process)

    def _current(self, part):
        if self.ready and time.monotonic() < self.until and self._matches(self._context()):
            return self.ready[part][: self.capacity - SIZE]
        return ()

    def fixtures(self):
        return self._current(0)

    def rows(self):
        return self._current(1)

    def _fail(self, now):
        self._discard()
        self.ready = None
        self.note = "Fiches supplémentaires en attente de relecture"
        self.after = now + (0.45, 0.95, 2)[min(2, self.failures)]
        self.failures += 1
        self.v.request()

    def tick(self, now):
        window = self._context()
        if not self._matches(window):
            next_send = self.next_send
            self.reset()
            self.next_send = next_send
            self.window = window
            if window:
                self.note = "Lecture des fiches supplémentaires…"
            self.v.request()
        if not window:
            return
        if self.ready and now >= self.until:
            self.ready = None
            self.note = "Actualisation des fiches supplémentaires…"
            self.v.request()
        if self.began is not None and not 0 <= now - self.began < TTL:
            self._fail(now)
            return
        if self.pending or now < max(self.after, self.next_send):
            return
        if self.began is None:
            self.began = now
        self.next_send = now + GAP
        try:
            if len(self.pages) < window.pages:
                d = self.v.data
                verb = "SURFACE"
                tag = next(self.tags)
                args = (tag, d.universe, d.start + SIZE * (1 + len(self.pages)), 65535, d.sequence, 65535)
                # Even an inactive emitter has a position in the leading
                # page's programmer and marker arrays. Never mix formats.
                line = verb + " " + " ".join(map(str, args))
                columns = data.sampled(d.programmer)
                if columns == data.EMITTER_ATTRS:
                    line += " EMITTERS"
                elif columns == data.RGBW_ATTRS:
                    line += " RGBW"
            else:
                verb = "SURFLAYER"
                tag = next(feed.TAGS)
                args = (tag, self.pages[len(self.details)], window.layer, window.cue, 0)
                line = layers.request(*args)
            if type(tag) is not int or not 1 <= tag <= data.MAX:
                raise ValueError
            self.pending = verb, args
            if not self.v.desk.poll_display(line):
                raise ValueError
        except (ValueError, OSError):
            self._fail(now)

    def receive(self, line):
        if not self.pending or not isinstance(line, str):
            return False
        verb, args = self.pending
        parts = line[:48].split(" ", 3)
        if not parts or parts[0] not in ("OK", "ERR") or parts[1:3] != [verb, f"#{args[0]}"]:
            return False
        self.pending = None
        now = time.monotonic()
        if not self._matches(self._context()):
            self.reset()
            self.v.request()
            return True
        try:
            if not 0 <= now - self.began < TTL or len(line) + 2 > 8192:
                raise ValueError
            if verb == "SURFACE":
                columns = data.sampled(self.v.data.programmer)
                page = data.parse(line, *args, rgbw=columns == data.RGBW_ATTRS,
                                  emitters=columns == data.EMITTER_ATTRS)
                if _state(page) != self.window.state:
                    raise ValueError
                self.pages.append(page)
                _check_fixtures(self.v.data, self.pages)
            else:
                self.details.append(layers.parse(line, *args))
            if len(self.pages) == self.window.pages and (
                self.window.layer == "OUTPUT" or len(self.details) == self.window.pages
            ):
                self._publish()
        except ValueError:
            self._fail(now)
        return True

    def _publish(self):
        fixtures = tuple(f for page in self.pages for f in page.fixtures)
        rows = tuple(row for sheet in self.details for row in sheet.rows)
        # The per-page decoders cannot see collisions across a boundary.
        if self.details:
            head = self.v.dimmer.detail.current()
            if not head or len(rows) != len(fixtures):
                raise ValueError
            all_rows = head.rows + rows
            if self.window.layer == "GRIDPOS":
                layers._check_grid(all_rows)
            elif self.window.layer == "DMX":
                layers._check_dmx(all_rows, self.v.data.fixtures + fixtures, 0)
            elif self.window.layer in layers.LIVE_LAYERS:
                layers._check_live(all_rows, data.ATTRS)
        changed = self.ready != (fixtures, rows) or self.note
        self.ready = fixtures, rows
        self.until, self.after = self.began + TTL, self.began + PERIOD
        self.note = ""
        self.failures = 0
        self._discard()
        if changed:
            self.v.request()
