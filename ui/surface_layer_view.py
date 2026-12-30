"""Only request layers for the current window. A delayed reply can never retarget a cell."""

from itertools import count
import re
import time

if __package__:
    from . import surface_cue_number as cue_ids
    from . import surface_layers as layers
else:
    import surface_cue_number as cue_ids
    import surface_layers as layers


TAGS = count(1)
PERIOD = 0.75
TTL = 1.45
QUERY = re.compile(
    r"SURFLAYER ([1-9][0-9]{0,19}) (0|[1-9][0-9]{0,19}) ([1-9][0-9]{0,4}) "
    r"(0|[1-9][0-9]{0,4}) ([1-9][0-9]{0,4}) ([0-9.]{1,8}) ([A-Z]{1,14}) ([0-9])"
)


def wire_layer(name):
    """One engine reply supplies the speed and measure displays in both sheets."""
    if name in ("WIDTH","WIDTHREL"):
        return "WIDTHINFO" if name=="WIDTH" else "WIDTHINFOREL"
    if name in ("SPEED", "MEASURE"):
        return "SPEEDINFO"
    if name in ("SPEEDREL", "MEASUREREL"):
        return "SPEEDINFOREL"
    return name


def valid_query(text):
    match = QUERY.fullmatch(text) if type(text) is str else None
    if not match:
        return False
    tag, revision, universe, start, sequence = map(int, match.groups()[:5])
    try:
        cue = cue_ids.parse_wire(match[6], allow_zero=True)
    except ValueError:
        return False
    layer = match[7]
    return (
        tag <= layers.MAX
        and revision <= layers.MAX
        and universe <= 32768
        and max(start, sequence) <= 65535
        and layer in layers.LAYERS
        and bool(cue) == (layer in layers.CUE_LAYERS)
        and int(match[8]) < len(layers.PAGES)
    )


class LayerFeed:
    def __init__(self, sheet):
        self.sheet = sheet
        self.v = sheet.v
        self.page = 0
        self.reset()

    def reset(self):
        self.pending = self.key = self.data = None
        self.until = self.after = 0
        self.note = ""

    def page_label(self):
        return f"{self.page+1}/{len(layers.PAGES)}"

    def action(self, op):
        if op == "page":
            self.page = (self.page + 1) % len(layers.PAGES)
            self.reset()

    def context(self):
        v = self.v
        mode = wire_layer(self.sheet.layer)
        dimmer = getattr(self.sheet, "dimmer", False)
        if (
            mode not in layers.LAYERS
            or not v.live
            or v.data is None
            or v.process is None
            or getattr(v.desk, "proc", v.process) is not v.process
            or v.keys
            or (not v.screen.uses("dimmer") if dimmer else v.cards or not v.screen.uses("fixture"))
        ):
            return None
        d = v.data
        # PFADE/PDELAY use the programmer, including when no cue is running.
        cue = d.active if mode in layers.CUE_LAYERS else 0
        page = 0 if dimmer or mode == "GRIDPOS" else self.page
        return (v.process, v.context(), d.revision, d.blind, d.total, mode, cue, page)

    def current(self):
        return self.data if time.monotonic() < self.until and self.key == self.context() else None

    def tick(self, now):
        key = self.context()
        if self.key != key:
            self.reset()
            self.key = key
            self.v.request()
        if not key:
            return
        mode, cue, page = key[-3:]
        if mode in layers.CUE_LAYERS and not cue:
            if not self.note:
                self.note = f"Séquence {self.v.sequence} · aucune cue en cours"
                self.v.request()
            return
        if self.data and now >= self.until:
            self.data = None
            self.note = "Actualisation de la couche"
            self.v.request()
        if self.pending and now >= self.pending[0] + TTL:
            self.pending = None
            self.note = "Couche en attente du moteur"
            self.v.request()
        if self.pending or now < self.after:
            return
        tag = next(TAGS)
        self.after = now + (0.23 if mode in (*layers.LIVE_LAYERS, "DMX", "ABSOLUTE", "RELATIVE") else PERIOD)
        try:
            query = layers.request(tag, self.v.data, mode, cue, page)
            if not self.v.desk.poll_display(query):
                raise ValueError
            self.pending = (now, tag)
        except ValueError:
            self.note = "Lecture de couche indisponible"
            self.v.request()

    def receive(self, line):
        if not line.startswith(("OK SURFLAYER ", "ERR SURFLAYER ")):
            return False
        ours = self.pending and line.split(" ", 3)[2] == "#" + str(self.pending[1])
        if not ours and getattr(self.sheet, "dimmer", False):
            return False
        if ours:
            (sent, tag), self.pending = self.pending, None
            if self.key != self.context() or not 0 <= time.monotonic() - sent < TTL:
                self.reset()
            else:
                try:
                    result = layers.parse(line, tag, self.v.data, *self.key[-3:])
                except ValueError:
                    self.data = None
                    self.note = "Relecture de la couche"
                else:
                    self.note = ""
                    previous = self.data
                    self.data = result
                    self.until = sent + TTL
                    if previous is not None and result.rows == previous.rows:
                        return True
            self.v.request()
        return True
