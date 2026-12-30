"""Revision-bound preset banks. Read only the editor's journal snapshot."""
from dataclasses import dataclass, replace
from itertools import count
import re
from time import monotonic

if __package__:
    from .surface_playbacks import _label
    from . import effect_catalog, profiles, surface_views as views, surface_pool_grid as grid
else:
    from surface_playbacks import _label
    import effect_catalog
    import profiles
    import surface_views as views
    import surface_pool_grid as grid


TAGS = count(1 << 59)
MAX, LAST, PAGE = 2**64-1, 65535, 48
READ = re.compile(r"POOLVIEW ([1-9][0-9]{0,19}) ([1-9][0-9]{0,4}) ([1-9][0-9]?)(?: (?:NAMES|MODES|EFFECTS))?")
PLAN = re.compile(r"POOLPLAN ([1-9][0-9]{0,19}) (0|[1-9][0-9]{0,19}) G ([1-9][0-9]{0,4}) OVERWRITE")
REPLY = re.compile(r"(OK|ERR) (POOLVIEW|POOLTOUCH|POOLSTORE|POOLCHANGE) #([1-9][0-9]{0,19})(?= |$)")
KINDS = ("H", "P", "C", "G")
NAMES = (*views.FAMILIES, "Effets")
# The order is part of POOLVIEW MODES. An absent W, A, LIME or UV differs
# from a present channel saved at zero. Never infer a fourth emitter by length.
COLOR_MODES = {}
for _mask in range(16):
    _base = "RGBW" if _mask & 1 else "RGB"
    _extra = tuple(name for i, name in enumerate(("A", "LIME", "UV"), 1) if _mask & (1 << i))
    COLOR_MODES["+".join((_base,) + _extra)] = tuple(_base) + _extra
ATTRS = ("", "DIM", "PAN TILT", "GOBO GOBOROT GOBO2 GOBOROT2",
         "R G B W A LIME UV C M Y CTO CTB CCT COLOR COLOR2", "IRIS FROST PRISM PRISMROT STROBE SHUTTER",
         "ZOOM FOCUS", "CONTROL")
FAMILY = {attr: family for family, group in enumerate(ATTRS) for attr in group.split()}


def capture_command(text, revision):
    """An explicit group of colour channels. Preserve Store Preset for one attribute."""
    if not re.match(r"(?:STORE|S)[ \t]+PALETTE\b",text,re.I|re.ASCII):
        return None
    match = re.fullmatch(r"(?:STORE|S)[ \t]+PALETTE[ \t]+(?:4\.)?([1-9][0-9]{0,4})",text,re.I|re.ASCII)
    if not match or int(match[1]) > LAST:
        raise ValueError("Utilise Store Palette suivi du numéro d’une case Color libre.")
    if type(revision) is not int or not 0 <= revision < MAX:
        raise ValueError("Attends la relecture du pupitre avant d’enregistrer.")
    return f"POOLSTORE {next(TAGS)} {revision} G {match[1]}"


def valid_query(line):
    m = PLAN.fullmatch(line)
    if m:
        return int(m[1]) <= MAX and int(m[2]) < MAX and int(m[3]) <= LAST
    m = READ.fullmatch(line)
    return bool(m and int(m[1]) <= MAX and int(m[3]) <= PAGE and int(m[2])+int(m[3])-1 <= LAST)


def require(ok):
    if not ok:
        raise ValueError("Page de presets incohérente.")


def number(token, limit=LAST, low=0):
    require(1 <= len(token) <= 20)
    n = int(token)
    require(str(n) == token and low <= n <= limit)
    return n


@dataclass(frozen=True, slots=True)
class Effect:
    layout: str
    groups: int
    reverse: bool
    phase: int
    mirror: bool
    period: int
    steps: str
    mode: str = "LOOP"

    @property
    def timing(self):
        return effect_catalog.effect_timing(self.mode, self.period)


def effect_cell(parts, selected):
    kind, ident, summary, available = parts
    mode, layout, groups, direction, phase, mirror, period, steps = summary.split(":")
    require(kind == "E" and layout in effect_catalog.EFFECT_AXES)
    require(mode == "LOOP" or effect_catalog.MODE_LAYOUTS.get(mode) == layout)
    groups = number(groups, 16)
    require(groups in effect_catalog.GROUPS and direction in ("FWD", "REV"))
    require(mirror == "N" or mirror == "M" and layout in ("XY", "XYD"))
    period = number(period, 2**32-1, 2)
    if steps in ("CUT", "FADE"):
        require(mode == "LOOP" and layout == "DIM" and period >= max(2, groups)*(2 if steps == "FADE" else 1))
    else:
        number(steps, min(64, period), 2)
    effect = Effect(layout, groups, direction == "REV", number(phase,359), mirror == "M", period, steps, mode)
    return Cell("E", number(ident, low=1), views.EFFECTS, number(available, selected), effect=effect)


@dataclass(frozen=True, slots=True)
class Cell:
    kind: str
    slot: int
    family: int
    compatible: int
    attr: str = ""
    relative: bool = False
    level: int = 0
    members: int = 0
    links: int = 0
    color: tuple = ()
    name: str = ""
    phaser: tuple = ()  # steps, period in ms, phase, spread per rank, clock
    mode: str = ""  # explicit only for extended palettes, preserving old cells
    effect: Effect | None = None

    @property
    def color_mode(self):
        return self.mode or ("RGBW" if len(self.color) == 4 else "RGB" if self.color else "")

    @property
    def color_attrs(self):
        return COLOR_MODES.get(self.color_mode, ())

    @property
    def target(self):
        if self.kind == "P":
            return f"Preset {self.family}.{self.slot}" if self.family < 8 else f"Preset {self.slot}"
        noun = {"H":"Group","C":"ColorPreset","G":"Palette","E":"Effet"}[self.kind]
        return f"{noun} {self.slot}"


def parse_cell(parts, selected, modes=False):
    kind, ident, *args = parts
    slot = number(ident, low=1)
    if kind == "H":
        members, overlap = args
        size = number(members)
        return Cell(kind, slot, 0, number(overlap, min(size, selected)), members=size)
    if kind == "P":
        attr, layer, value, available, links = args
        if layer == "F":
            require(attr == "DIM" and links == "0")
            steps, period, phase, spread, clock = value.split(":")
            n = number(steps, 64, 2)
            require(re.fullmatch(r"FREE|TC|SYNC(?:[1-9]|1[0-6])", clock))
            timing = n, number(period, 2**32-1, n), number(phase, 359), number(spread, 359), clock
            return Cell(kind, slot, 1, number(available, selected), attr, phaser=timing)
        require(attr in profiles.ATTRIBUTES and layer in ("A", "R"))
        return Cell(kind, slot, FAMILY.get(attr, 8), number(available, selected), attr, layer=="R",
                    number(value, LAST, -LAST if layer=="R" else 0), links=number(links))
    require(kind in ("C", "G"))
    if kind == "G" and modes:
        mode, hexcode, available = args
        require(mode in COLOR_MODES)
    else:
        hexcode, available = args
        mode = "RGB" if kind == "C" else "RGBW"
    require(len(hexcode) == 4 * len(COLOR_MODES[mode]) and re.fullmatch(r"[0-9A-F]+", hexcode))
    color = tuple(int(hexcode[i:i+4],16) for i in range(0, len(hexcode), 4))
    return Cell(kind, slot, 4, number(available, selected), color=color, mode=mode if "+" in mode else "")


def parse(line, tag, first, size, revision, selected, *, modes=False, effects=False):
    require(not (modes and effects))
    require(valid_query(f"POOLVIEW {tag} {first} {size}"))
    require(0 <= revision <= MAX and 0 <= selected <= LAST)
    require(len(line) < 40*1024 and line.isascii() and line.isprintable())
    words = line.split(" ")
    require(7 <= len(words) <= 7+(1 if effects else 4)*size)
    require(words[:6] == ["OK", "POOLVIEW", f"#{tag}", f"first={first}", f"count={size}", f"selected={selected}"])
    require(words[-1] == f"revision={revision}")
    previous, data = (0, -1), {}
    for word in words[6:-1]:
        raw, split, encoded = word.partition("~")
        cell = effect_cell(raw.split("@"), selected) if effects else parse_cell(raw.split("@"), selected, modes)
        if split:
            require(encoded not in ("", "-"))
            cell = replace(cell, name=_label(encoded))
        order = cell.slot, 0 if effects else KINDS.index(cell.kind)
        require(first <= cell.slot < first + size and order > previous)
        previous = order
        data[cell.kind, cell.slot] = cell
    return data


def parse_plan(line, tag, cell, revision):
    """A complete cue and reference count plus the exact before/after values."""
    require(cell.kind == "G" and cell.color_attrs and len(cell.color_attrs) == len(cell.color))
    require(isinstance(line, str) and line.isascii() and line.isprintable() and len(line) <= 1024)
    words = line.split(" ")
    require(len(words) == 9+len(cell.color))
    require(words[:5] == ["OK","POOLPLAN",f"#{tag}",f"G{cell.slot}",f"mode={cell.color_mode}"])
    require(words[-1] == f"revision={revision}")
    def field(i, key):
        name, sep, value = words[i].partition("=")
        require(name == key and sep)
        return number(value, MAX)
    changed, links, cues = field(5,"changes"), field(6,"links"), field(7,"cues")
    diffs = []
    used = set()
    for i, (attr, before) in enumerate(zip(cell.color_attrs,cell.color)):
        name, raw, old, new, count = words[8+i].split("@")
        preset = number(raw,low=1)
        require(name == attr and preset not in used and number(old) == before)
        used.add(preset)
        diffs.append((attr,preset,before,number(new),number(count,MAX)))
    moved = [row for row in diffs if row[2] != row[3]]
    require(changed and len(moved) == changed and sum(row[-1] for row in moved) == links and cues <= links)
    return tuple(diffs), links, cues


class Pool:
    def __init__(self, owner, pane_id, family, prefix):
        self.owner, self.v = owner, owner.v
        self.dynamic = family == views.DYNAMIC
        self.pane_id, self.family, self.prefix = pane_id, family, prefix
        self.capacity, self.rows = 16, 7
        self.addresses = {}
        self.display = "both"
        self.reset()

    def reset(self):
        self.positions = {}
        self.actions = {views.EFFECTS: "at"} if self.family == views.EFFECTS else {}
        if self.dynamic:
            self.family = self.v.feature+1
        self.first, self.top, self.source = 1, self.family or 0, "auto"
        self.menu = self.review = self.pending = self.edit = None
        self.cells, self.issue = {}, ""
        self.preview, self.next_read, self.attempts = None, 0, 0
        self.last = None
        self.backdrop = None

    def restore(self, settings):
        """Start a fresh read at the saved address. No cell survives a view recall."""
        if settings is None:
            return
        self.source, self.display = settings.source, settings.display
        self.actions.update(settings.gestures)
        self.positions = dict(settings.positions)
        self.first = self.positions.get(self.family, settings.first)
        if self.family is None:
            self.top = settings.top

    def settings(self):
        pages = {}
        if self.dynamic:
            pages.update(self.positions)
            pages[self.family] = self.first
        state = views.PoolSettings(
            first=1 if self.dynamic else self.first,
            top=self.top if self.family is None else 0,
            source=self.source,
            display=self.display,
            gestures=tuple(sorted((row, mode) for row, mode in self.actions.items()
                                  if (row, mode) != (views.EFFECTS, "at"))),
            positions=tuple(sorted((row, n) for row, n in pages.items() if n > 1)),
        )
        return None if state == views.PoolSettings() else state

    def follow(self):
        """A POOLVIEW page covers all families. Only a page turn needs another read."""
        if not self.dynamic or self.family == self.v.feature+1:
            return False
        self.positions[self.family] = self.first
        self.top = self.family = self.v.feature+1
        self.menu = None
        first = self.positions.get(self.family, 1)
        if self.first != first:
            self.first = first
            self.invalidate()
        return True

    def visible(self):
        return self.owner.visible() and self.owner.panes.get(self.pane_id) is self

    def stamp(self, display=False):
        v = self.v
        # Keep the existing image behind Add Window. Never accept a touch from it.
        backdrop = display and v.modal in ("windows","poolcase") and not v.guard.active and not v.desk.lost
        if not (self.visible() or backdrop) or not v.data or v.process is None or v.process is not v.desk.proc:
            return None
        return v.process, self.first, v.data.revision, v.data.selected, v.data.blind

    def current(self):
        return (self.review is not None and self.v.live and self.stamp() == self.review
                and (not self.dynamic or self.family == self.v.feature+1)
                and not self.issue and not self.pending and not self.owner.busy())

    def retain(self, process, revision, now):
        # POOLTOUCH cannot change the definitions. Preserve pixels only,
        # with no tappable region, while refreshing selection and link counts.
        if (self.review and self.review[0] is process and self.review[2] == revision
                and self.review == self.stamp() and not self.issue):
            self.backdrop = (self.review, self.cells, now+1.5, self.family, self.source)

    def retained(self):
        if not self.backdrop:
            return None
        stamp, cells, deadline, family, source = self.backdrop
        context = self.stamp()
        if (not context or self.issue or monotonic() >= deadline or context[0] is not stamp[0]
                or context[1] != stamp[1] or context[2] not in (stamp[2], stamp[2]+1)
                or context[4] != stamp[4] or family != self.family or source != self.source
                or self.v.desk.readout.feed.floor > stamp[2]+1):
            return None
        return cells, stamp[3]

    def invalidate(self):
        self.cells, self.pending, self.review, self.preview = {}, None, None, None
        self.issue, self.next_read, self.attempts = "", 0, 0

    def fail(self, reason):
        self.backdrop = None
        self.pending = self.review = None
        self.cells = {}
        self.issue = reason
        self.next_read = monotonic()+.7
        self.v.request()

    def tick(self, now, can_poll):
        context = self.stamp()
        if self.backdrop and not self.retained():
            self.backdrop = None
            self.v.request()
        if self.edit and (now >= self.edit[1] or self.edit[2] is not self.v.desk.proc):
            storing = self.edit[-1] in ("STORE","MOVE","COPY","DELETE")
            self.edit = None
            self.invalidate()
            self.v.reject("Enregistrement non confirmé. Relis la banque avant de poursuivre." if storing
                          else "Rappel non confirmé. Vérifie le programmeur avant de poursuivre.")
        if not context:
            if self.review and self.review == self.stamp(display=True):
                self.menu = None
                return
            if self.preview or self.menu is not None:
                self.invalidate()
                self.menu = None
            return
        if self.preview != context:
            self.invalidate()
            self.preview = context
            self.v.request()
        if self.pending and now >= self.pending[1]:
            self.fail("Délai dépassé")
        if (not can_poll or self.review or self.pending or self.owner.busy() or not self.v.live or now < self.next_read
                or self.attempts >= 2):
            return
        tag = next(TAGS)
        n = min(PAGE, LAST - self.first + 1)
        self.attempts += 1
        self.pending = tag, now+3, n, context
        source = "EFFECTS" if self.family == views.EFFECTS else "MODES"
        if not self.v.desk.poll_display(f"POOLVIEW {tag} {self.first} {n} {source}"):
            self.fail("Lecture impossible")
        return True

    def receive(self, line):
        if self.edit:
            tag, expires, process, revision, cell, action = self.edit
            expected = ("POOLSTORE" if action == "STORE" else
                        "POOLCHANGE" if action in ("MOVE","COPY","DELETE") else "POOLTOUCH")
            if line.startswith("ERR commande appliquée ") and f"[{expected} #{tag}]" in line:
                self.edit = None
                self.invalidate()
                self.v.request()
                return False
        match = REPLY.match(line)
        if not match:
            return False
        ok, verb, raw = match.groups()
        now = monotonic()
        if verb == "POOLVIEW":
            if not self.pending or raw != str(self.pending[0]):
                return False
            tag, expires, n, context = self.pending
            self.pending = None
            if context != self.stamp():
                self.invalidate()
                return True
            try:
                require(now < expires and ok == "OK")
                _, first, revision, selected, _ = context
                effects = self.family == views.EFFECTS
                cells = parse(line, tag, first, n, revision, selected, modes=not effects, effects=effects)
            except (ValueError, TypeError, IndexError):
                self.fail("Relire les presets")
            else:
                self.backdrop = None
                self.cells, self.review = cells, context
                self.issue = ""
                self.v.request()
            return True
        if not self.edit or raw != str(self.edit[0]) or verb != expected:
            return False
        self.edit = None
        if (verb == "POOLTOUCH" and ok == "OK" and process is self.v.desk.proc and now < expires
                and line == f"OK POOLTOUCH #{tag} {action} revision={revision+1}"):
            for pane in self.owner.panes.values():
                pane.retain(process, revision, now)
        self.invalidate()
        if ok == "OK" and process is self.v.desk.proc and now < expires:
            token = f"G{cell.slot}" if action == "STORE" else action
            if line == f"OK {expected} #{tag} {token} revision={revision+1}":
                self.v.desk.readout.feed.observe_revision(process, revision+1, refresh=True)
                title = NAMES[cell.family]
                value = "   ·   " + grid.percent(cell) if cell.attr == "DIM" else ""
                detail = {"SELECT":"Sélection", "APPLY":"At", "STORE":"Store", "EXTRACT":"Extract",
                          "MOVE":"Move", "COPY":"Copy", "DELETE":"Delete"}[action]
                if cell.effect and action == "APPLY":
                    value = "   ·   "+cell.effect.timing
                self.last = line, f"{detail}   {title} {cell.slot}{value}"
                self.v.refetch = True
                self.v.pending = None
                self.v.next_read = 0
            else:
                self.v.reject("Résultat inattendu. Vérifie le programmeur.")
        self.v.request()
        return False

    def feedback(self, line):
        if self.last and line == self.last[0]:
            return self.last[1]
        return "Preset   ·   " + ("Sélection" if " SELECT " in line else "At")

    def cell(self, row, number, cells=None):
        cells = self.cells if cells is None else cells
        if row == views.EFFECTS:
            return cells.get(("E", number))
        if row == 0:
            return cells.get(("H", number))
        if row == 4:
            kinds = ("G", "C", "P") if self.source == "auto" else (self.source,)
            for kind in kinds:
                value = cells.get((kind, number))
                if value and value.family == row:
                    return value
            return None
        preset = cells.get(("P", number))
        return preset if preset and preset.family == row else None

    def stamp_key(self):
        return (self.first, self.top, self.source, self.display, tuple(sorted(self.actions.items())),
                self.menu, self.review, self.edit,
                self.capacity, self.rows, self.v.feature if self.dynamic else None)

    def page(self, step):
        # A saved address need not be aligned to the current window capacity.
        first = max(1, self.first + step*self.capacity)
        if first <= LAST and first != self.first:
            self.first = first
            self.invalidate()

    def families(self, down):
        self.top = max(0, min(len(views.FAMILIES)-self.rows, self.top+(1 if down else -1)))
        self.menu = None
        self.v.request()

    def action(self, key):
        if not key.startswith("pbank:"):
            return False
        if not self.visible() or self.owner.busy() or self.follow():
            return True
        v = self.v
        op, _, part = key[6:].partition(":")
        if self.menu is not None and op not in ("back", "source", "display", "gesture", "edit", "first", "refresh",
                                               "mix", "dynamic", "label", "store"):
            return True
        if self.family == views.EFFECTS and (
                op not in ("title", "slot", "first", "refresh", "back", "gesture", "display", "label", "prev", "next", "down", "up")
                or op == "gesture" and part not in ("at", "none")):
            return True
        if op == "title":
            if not part.isdecimal() or len(part) > 1:
                return True
            row = int(part)
            if (self.family is None and row < len(views.FAMILIES)) or self.family == row:
                self.menu = row
        elif op == "back":
            self.menu = None
        elif op in ("mix", "dynamic") and self.menu is not None and v.screen.views.can_split_presets():
            self.menu = None
            v.screen.views.split_presets(dynamic=op=="dynamic")
            v.screen.finish(None)
        elif op == "source" and self.family in (None, 4) and part in ("auto", "P", "C", "G"):
            self.source, self.menu = part, None
        elif op == "display":
            if not self.menu or part not in grid.DISPLAY:
                return True
            self.display, self.menu = part, None
        elif op == "gesture":
            if not self.menu or part not in grid.ACTIONS:
                return True
            if part == "auto":
                self.actions.pop(self.menu, None)
            else:
                self.actions[self.menu] = part
            self.menu = None
        elif op == "store" and self.menu == 4 and self.source in ("auto","G"):
            self.menu = None
            if v.entry.get().strip():
                v.reject("Termine la commande avant d’enregistrer une couleur.")
            elif not self.current() or v.data.blind or not v.data.selected:
                v.reject("Sélectionne les projecteurs en direct et règle la couleur à enregistrer.")
            else:
                v.insert("Store Palette")
        elif op == "label" and self.menu is not None:
            self.menu = None
            if v.entry.get().strip():
                v.reject("Termine la commande avant de renommer une case.")
            else:
                v.insert("Label")
        elif op == "edit":
            self.menu = None
            if part == "fixture":
                v.screen.choose(1)
            elif part == "group":
                v.open_creator("creategroups")
            elif part == "dimmer":
                v.open_creator("createpresets")
            elif part == "rgb":
                v.open_swatches()
            elif part == "palette":
                v.desk.open_palettes()
            elif part == "batch":
                v.pick_menu("preset_batch")
        elif op == "first" or op == "refresh":
            self.menu = None
            if op == "first":
                self.first, self.top = 1, self.family or 0
            self.invalidate()
        elif op in ("prev", "next"):
            self.page(-1 if op == "prev" else 1)
        elif op in ("down", "up"):
            if self.family is None:
                self.families(op == "down")
            else:
                self.page(1 if op == "down" else -1)
        elif op == "slot":
            row, slot = map(int, part.split(":"))
            if (self.current() and self.first <= slot < min(LAST+1,self.first+self.capacity)
                    and self.top <= row < self.top+self.rows
                    and (self.family is None or self.family == row)):
                self.touch(row, slot)
        if op in ("source", "display", "gesture", "first", "prev", "next", "down", "up"):
            self.owner.remember(self)
        v.request()
        return True

    def change(self, cell, action, destination=None):
        v = self.v
        if (not self.current() or action not in ("COPY", "MOVE", "DELETE")
                or cell is None or self.cell(cell.family, cell.slot) != cell
                or v.data.revision >= MAX or v.entry.get().strip()):
            return
        if action == "DELETE":
            if destination is not None:
                return
            tail = ""
        elif type(destination) is int and 1 <= destination <= LAST and destination != cell.slot:
            tail = f" {destination}"
        else:
            return
        tag = next(TAGS)
        self.edit = tag, monotonic()+5, v.process, v.data.revision, cell, action
        v.send(f"POOLCHANGE {tag} {v.data.revision} {cell.kind} {cell.slot} {action}{tail}")

    def store_color(self, slot, *, overwrite=None):
        v = self.v
        if not self.current() or self.source not in ("auto", "G") or not 1 <= slot <= LAST:
            return
        existing = self.cell(4,slot)
        if existing != overwrite:
            if existing and existing.kind == "G" and overwrite is None:
                key = f"{self.prefix}slot:4:{slot}"
                v.cases.open(key, v.paint.names.get(key), storing=True)
            else:
                v.reject("Cette case Color est occupée ou a changé. Relis la banque.")
            return
        if overwrite and (overwrite.kind != "G" or getattr(v.data, "muted", False)):
            v.reject("Quitte Blind avant de modifier une couleur liée.")
        elif v.data.blind or not v.data.selected:
            v.reject("Sélectionne les projecteurs en direct et règle la couleur à enregistrer.")
        else:
            tag = next(TAGS)
            self.edit = tag, monotonic()+5, v.process, v.data.revision, Cell("G",slot,4,0), "STORE"
            v.entry.delete(0,"end")
            suffix = " OVERWRITE" if overwrite else ""
            v.send(f"POOLSTORE {tag} {v.data.revision} G {slot}{suffix}")

    def touch(self, row, slot):
        v = self.v
        cell = self.cell(row, slot)
        command = v.entry.get().strip()
        if command.upper() in ("LABEL","L"):
            if cell:
                v.windows.name_pool(cell.target, cell.name)
            else:
                v.reject("Choisis une case occupée à renommer.")
            return
        if row == views.EFFECTS:
            if command:
                v.reject("Termine la commande avant de rappeler un effet.")
            elif self.actions.get(row) == "none":
                return
            elif not cell:
                v.phase.effects.choose_for_slot(slot)
            elif v.data.blind:
                v.reject("Effets   ·   Reviens en direct avant le rappel.")
            elif not v.data.selected or v.data.selected != cell.compatible:
                v.reject("Sélectionne uniquement des projecteurs compatibles avec cet effet.")
            elif cell.effect.groups > v.data.selected:
                v.reject(f"XGroup   ·   Il faut au moins {cell.effect.groups} projecteurs.")
            else:
                tag = next(TAGS)
                self.edit = tag, monotonic()+5, v.process, v.data.revision, cell, "APPLY"
                v.send(f"POOLTOUCH {tag} {v.data.revision} E {slot} AT")
            return
        if row == 4 and self.source in ("auto","G") and command.isascii() and re.fullmatch(
                r"(?:STORE|S)(?:[ \t]+(?:PALETTE|PRESET|PR))?",command.upper()):
            self.store_color(slot)
            return
        if command and (cell and cell.kind in ("C", "G") or row == 4 and self.source in ("C", "G")):
            v.reject("Termine la commande avant de rappeler une couleur composée.")
            return
        if command:
            noun = "Group" if row==0 else "Preset"
            address = str(slot) if row in (0, 8) else f"{row}.{slot}"
            v.insert(address if command.lower().endswith(noun.lower()) else f"{noun} {address}")
            return
        mode = self.actions.get(row, "auto")
        if mode == "none":
            return
        if not cell:
            # Empty tiles can only prepare a command or open a separate editor.
            if row == 0:
                v.insert(f"Store Group {slot}")
            elif row == 4 and self.source in ("auto", "G"):
                v.insert(f"Store Palette {slot}")
            elif row == 4 and self.source == "C":
                v.open_swatches()
                v.swatches._choose(slot, slot)
            elif ("P", slot) in self.cells:
                used = self.cells["P", slot]
                v.reject(f"Le preset {slot} appartient déjà à {NAMES[used.family]}. Choisis une case libre.")
            else:
                v.insert(f"Store Preset {row}.{slot}" if row < 8 else f"Store Preset {slot}")
            return
        if cell.kind != "H" and v.data.selected and not cell.compatible:
            v.reject("Aucun projecteur compatible dans la sélection.")
            return
        select = cell.kind == "H" or not v.data.selected or cell.compatible < v.data.selected
        if mode == "at" and select:
            v.reject("At   ·   Sélectionne uniquement des projecteurs compatibles.")
            return
        if cell.phaser and v.data.blind and not select:
            v.reject("Phaser   ·   Reviens en direct avant de rappeler cet effet.")
            return
        tag = next(TAGS)
        action = "SELECT" if select else "EXTRACT" if mode == "extract" else "APPLY"
        suffix = {"auto":"", "at":" AT", "extract":" EXTRACT"}[mode]
        self.edit = tag, monotonic()+5, v.process, v.data.revision, cell, action
        v.send(f"POOLTOUCH {tag} {v.data.revision} {cell.kind} {slot}{suffix}")

    def draw(self, p, box):
        grid.draw(self, p, box, NAMES if self.family == views.EFFECTS else views.FAMILIES, PAGE)


class Banks:
    """One page per visible pane. Only one recall at a time on this surface."""

    def __init__(self, v):
        self.v = v
        self.reset()

    def reset(self):
        self.panes = {}
        self.focus = self.retiring = self.layout = None
        self.legacy = False

    def identity(self):
        model = self.v.screen.views
        panes = getattr(self.v.screen, "content_panes", model.panes)
        return model.screen, model.active, views.layout(panes, keep_pool=True), model.slots.get(model.active)

    def remember(self, pool):
        # Transient all-bank and Effects shortcuts do not own a real window.
        screen = self.v.screen
        model = screen.views
        if (self.legacy or getattr(screen, "all_banks", False)
                or not hasattr(model, "set_pool") or not pool.visible()):
            return
        pane = model.pane(pool.pane_id)
        if getattr(screen, "effects_tab", False) and pane.kind == "bank_dynamic":
            return
        model.set_pool(pane, pool.settings())
        # Only this presentation changed. Keep the rest of the grid on screen.
        self.layout = self.identity()

    def prepare(self, *, moving=False):
        layout = self.identity()
        if self.layout == layout:
            for pool in self.panes.values():
                pool.follow()
            return self.legacy
        _, active, panes, preset = layout
        # Moving a window on the same screen does not change the POOLVIEW
        # source. Keep the page, options and validated cells of surviving banks.
        # A real recall, a retiring edit or a changed source still starts fresh.
        keep = {}
        if (moving and self.layout and self.layout[:2] == layout[:2] and active is not None
                and not self.legacy and not self.busy() and self.menu is None):
            keep = {p.id:(p.kind,p.pool) for p in self.layout[2]}
        self.layout = layout
        self.legacy = (panes == views.LEGACY_PRESET.panes
                       and (active == 2 and preset == views.LEGACY_PRESET
                            or getattr(self.v.screen.views, "workspace", "") == "preset"))
        previous = self.panes
        self.panes = {}
        # A late reply must still be accounted for if the operator changed views.
        for pool in previous.values():
            if pool.edit:
                self.retiring = pool
        if self.legacy:
            self.panes[0] = Pool(self, 0, None, "pbank:")
        else:
            for pane in panes:
                if pane.kind == "banks" or pane.kind in views.BANK_TYPES:
                    prefix = "pbank:" if pane.kind == "banks" and len(panes)==1 else f"pbank:w{pane.id}:"
                    existing = previous.get(pane.id)
                    if existing and keep.get(pane.id) == (pane.kind,pane.pool) and existing.prefix == prefix:
                        existing.follow()
                        self.panes[pane.id] = existing
                    else:
                        pool = Pool(self,pane.id,views.BANK_TYPES.get(pane.kind),prefix)
                        pool.restore(pane.pool)
                        self.panes[pane.id] = pool
        if self.focus not in self.panes.values():
            self.focus = next(iter(self.panes.values()),None)
        return self.legacy

    def busy(self):
        return bool(self.retiring and self.retiring.edit or any(p.edit for p in self.panes.values()))

    def visible(self):
        v = self.v
        screen = v.screen
        return (bool(self.panes) and self.layout == self.identity()
                and not (screen.quick or screen.editing or screen.history)
                and v.active and not v.modal and not v.keys and not v.guard.active
                and not v.desk.lost and not v.desk.closing)

    def tick(self, now):
        self.prepare()
        if self.retiring:
            self.retiring.tick(now, False)
            if not self.retiring.edit:
                self.retiring = None
        # Spread refreshes across ticks. Rendering many panes must never
        # enqueue their entire read traffic on one tick of the desk.
        can_poll = True
        for pool in self.panes.values():
            if pool.tick(now, can_poll):
                can_poll = False

    def receive(self, line):
        if not any(verb in line for verb in ("POOLVIEW #","POOLTOUCH #","POOLSTORE #","POOLCHANGE #")):
            return False
        if self.retiring:
            self.retiring.receive(line)
        return any(pool.receive(line) for pool in self.panes.values())

    def feedback(self, line):
        for pool in self.panes.values():
            if pool.last and pool.last[0] == line:
                return pool.feedback(line)
        return "Preset   ·   " + ("Sélection" if " SELECT " in line else "At")

    @property
    def menu(self):
        return self.focus.menu if self.focus else None

    def resolve(self, key):
        if key.startswith("pbank:w"):
            part, _, op = key[7:].partition(":")
            return self.panes.get(int(part)) if part.isdecimal() else None, "pbank:"+op
        return self.focus, key

    def wheel(self, key, reverse):
        pool, _ = self.resolve(key)
        return (pool.prefix if pool else "pbank:") + ("up" if reverse else "down")

    def stamp_key(self, key):
        pool, _ = self.resolve(key)
        return (self.identity(), pool, pool.stamp_key() if pool else None, self.menu, self.busy())

    def action(self, key):
        if not key.startswith("pbank:"):
            return False
        pool, op = self.resolve(key)
        if pool and self.visible() and (self.menu is None or pool is self.focus):
            self.focus = pool
            pool.action(op)
        return True

    def draw(self, p, box, pane_id):
        self.panes[pane_id].draw(p,box)

    def overlay(self, p, box):
        if self.menu is not None and self.visible():
            grid.options(self.focus,p,box,NAMES)
