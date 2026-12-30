"""Sequence Sheet. Static definitions follow the revision, transport has its own token."""
from dataclasses import dataclass, replace
from math import ceil, floor
import re
import time

if __package__:
    from . import surface_cue_number as cue_ids
    from . import surface_numeric_pad as pad
    from . import surface_renumber as ren, surface_renumber_panel as ren_view
    from . import cues, parts, sequence_rate, surface_data, surface_sheet, tracking
    from .surface_paint import BLACK, WHITE, SOFT, DIM, KEY, SELECT, YELLOW, GREEN, ORANGE, CYAN
else:
    import surface_cue_number as cue_ids
    import surface_numeric_pad as pad
    import surface_renumber as ren
    import surface_renumber_panel as ren_view
    import cues
    import parts
    import sequence_rate
    import surface_data
    import surface_sheet
    import tracking
    from surface_paint import BLACK, WHITE, SOFT, DIM, KEY, SELECT, YELLOW, GREEN, ORANGE, CYAN


PREFIX = "seqsheet:"
CAP, CHIP, RULER = surface_sheet.CAP, surface_sheet.CHIP, surface_sheet.RULER
VALUE, SELECTED, NOTE = surface_sheet.VALUE, surface_sheet.SELECTED, surface_sheet.NOTE
LIVE, HELD, NEXT = "#244234", "#4d3923", "#283745"
TURQUOISE, AMBER = "#55ddb5", "#efab65"
MAX_TIME = 2**32-1
UNITS = {"j": 86_400_000, "h": 3_600_000, "min": 60_000, "s": 1000, "ms": 1}
_AMOUNT = re.compile(r"([0-9]{1,10})(?:\.([0-9]{1,3}))?(min|ms|j|h|s)")
MAX_INPUT = 26
CLOCK_PERIOD = .18
TIMEOUT = 2.
EDIT_FIELDS = {"fade": "Fade", "delay": "Delay", "follow": "Follow →", "tracking": "Tracking"}


def duration(ms):
    """Exact seconds and milliseconds. OFF and zero have different meanings."""
    if ms is None:
        return "—"
    whole, part = divmod(ms, 1000)
    return (f"{whole}.{part:03d}".rstrip("0").rstrip(".")) if part else str(whole)


def milliseconds(text):
    """Bare integers are always ms. Unit suffixes are explicit and never rounded."""
    if type(text) is not str or not 0 < len(text) <= MAX_INPUT:
        raise ValueError("Indiquer un temps")
    if cues.numeric(text):
        return int(text)
    if text.isascii() and text.isdigit():
        raise ValueError("0 à 4 294 967 295 ms")
    total = pos = 0
    previous = MAX_TIME
    while pos < len(text):
        part = _AMOUNT.match(text, pos)
        if not part:
            raise ValueError("Préciser l’unité · ex. 0.5s")
        factor = UNITS[part[3]]
        if factor >= previous or part[2] and part.end() != len(text):
            raise ValueError("Ordre des unités · j h min s ms")
        milli = int(part[1])*1000 + int((part[2] or "").ljust(3, "0"))
        value, remainder = divmod(milli*factor, 1000)
        if remainder:
            raise ValueError("Milliseconde entière requise")
        total += value
        if total > MAX_TIME:
            raise ValueError("0 à 4 294 967 295 ms")
        pos, previous = part.end(), factor
    return total


def progress(clock):
    """Aggregate transition, including parts. Never extrapolate a sample."""
    if not clock or clock.state == "IDLE":
        return None
    if not clock.transition:
        return 1.
    return (clock.elapsed*100+clock.fraction)/((clock.elapsed+clock.transition)*100)


@dataclass(frozen=True)
class Sheet:
    seq: int
    revision: int
    tracking: bool
    name: str
    rows: tuple
    index: dict[cue_ids.CueId, int]
    counts: tuple

    @classmethod
    def parse(cls, line):
        if len(line) > 65535*230+512:
            raise ValueError
        _, rev, seq, tracked, _, items, name = cues.tagged_sheet(line)
        if len(items) > 65535:
            raise ValueError
        rows, index, counts = [], {}, []
        for number, (fade, delay, follow, count, video, label) in items.items():
            ident = cue_ids.parse_wire(number)
            index[ident] = len(rows)
            rows.append(surface_data.Cue(ident, label, int(delay), int(fade),
                                         None if follow == "OFF" else int(follow),
                                         None if video == "-" else int(video)))
            counts.append(int(count))
        return cls(int(seq), rev, tracked == "ON", name, tuple(rows), index, tuple(counts))

    def matches(self, data):
        return (data and self.seq == data.sequence and self.revision == data.revision
                and (not data.active or data.active in self.index)
                and len(self.rows) == data.cue_total
                and self.rows[data.cue_start:data.cue_start+surface_data.CUES] == data.cues)

    def row(self, cue):
        return self.rows[self.index[cue]]

    def adjacent(self, cue, shift=1):
        # NEXT enters at the first cue. There is no implicit wrap on either side.
        i = self.index.get(cue, -1)+shift
        return self.rows[i] if (not cue or cue in self.index) and 0 <= i < len(self.rows) else None


@dataclass(frozen=True)
class Read:
    seq: int
    revision: int
    tag: int
    sent: float
    cue: cue_ids.CueId = 0
    start: int = 0
    previous: tracking.Page | None = None


def check_pages(old, new):
    """The transport pages contain up to 64 rows, a pane can advance by fewer."""
    if old.identity != new.identity or not old.rows or not new.rows:
        raise ValueError
    left, right = (old, new) if old.start < new.start else (new, old)
    shift = right.start-left.start
    if not 0 < shift <= len(left.rows):
        raise ValueError
    if shift == len(left.rows):
        tracking.consecutive(left.rows[-1], right.rows[0])
    elif left.rows[shift:] != right.rows[:len(left.rows)-shift]:
        raise ValueError


@dataclass
class Form:
    field: str
    sheet: Sheet
    cue: cue_ids.CueId
    serial: int
    context: tuple
    value: str
    stale: bool = False
    fresh: bool = True
    error: str = ""
    cursor: int = 0
    rejected: bool = False

    def amount(self):
        if self.rejected:
            raise ValueError("Corriger la saisie")
        if self.value == "OFF" and self.field == "follow":
            return None
        return milliseconds(self.value)

    def key(self, key):
        if key == "off" and self.field == "follow":
            text, cursor = "OFF", 3
        else:
            if key.startswith("unit:") and key[5:] in (*UNITS, "m", "i", "n"):
                if self.fresh or self.value in ("", "OFF"):
                    self.rejected = True
                    self.error = "Saisir la valeur puis l’unité"
                    return True
                key = key[5:]
            elif key not in ("home", "end", "left", "right", "clear", "erase", "del") and not (
                len(key) == 1 and key in "0123456789."
            ):
                return False
            value = "" if self.value == "OFF" else self.value
            text, cursor = pad.cursor_edit(value, min(self.cursor, len(value)), self.fresh, key)
        if len(text) > MAX_INPUT:
            self.rejected = True
            self.error = "Saisie trop longue"
        else:
            self.value, self.cursor = text, cursor
            self.fresh = self.rejected = False
            self.error = ""
        return True

    def command(self):
        old = self.sheet
        row = old.row(self.cue)
        if self.field == "tracking":
            state = "OFF" if old.tracking else "ON"
            return f"TRACKING {old.seq} {state}", row, not old.tracking
        address = f"{old.seq}:{row.id}"
        n = self.amount()
        row = replace(row, **{self.field: n})
        if self.field == "follow":
            return f"FOLLOW {address} {n if n is not None else 'OFF'}", row, old.tracking
        return f"CUE_TIME {address} {row.fade} {row.delay}", row, old.tracking


@dataclass
class Edit:
    tag: int
    revision: int
    sent: float
    command: str
    row: surface_data.Cue
    tracking: bool
    acknowledged: bool = False


class SequenceSheet:
    """One shared selection for all Sequence Sheet panes on a surface."""
    def __init__(self, v):
        self.v = v
        self.serial = 0
        self.edit = None
        self.renumber = ren.Renumber(self)
        self.reset()

    def reset(self):
        changed = self.edit or self.renumber.pending
        self.message = "Édition à vérifier après reconnexion" if changed else ""
        self.renumber.reset()
        self.prepared = None
        self.color = ORANGE
        self.until = 0
        self.process = self.v.process
        self.seq = self.v.sequence
        self.sheet = self.clock = self.last_clock = self.edit = self.form = None
        self.chosen = self.floor = 0
        self.queries = {}
        self.next_clock = self.next_sheet = self.clock_at = 0
        self.detail = self.view = None
        self.menu = False
        self.offset = 0
        self.detail_size = 1
        self.compact_times = False
        self.show_recipes = False

    def _visible(self):
        v = self.v
        return v.active and not v.modal and not v.keys and v.screen.uses("sequence")

    def _live(self):
        v = self.v
        return (self.process is v.process is v.desk.proc and self.process is not None
                and self.process.poll() is None and v.live and v.data is not None
                and self.seq == v.sequence == v.data.sequence and v.cue_start == v.data.cue_start
                and v.data.revision >= self.floor)

    def _ready(self):
        return self.sheet if self._live() and self.sheet and self.sheet.matches(self.v.data) else None

    def _clock(self, now):
        if (self._live() and self.clock and str(self.v.data.active) == self.clock.cue
                and 0 <= now-self.clock_at < TIMEOUT):
            return self.clock
        return None

    def _say(self, text, color=ORANGE):
        self.message, self.color = text, color
        self.until = time.monotonic()+4 if color != ORANGE else 0
        self.v.request()

    def _forget_clock(self):
        self.clock = None
        self.next_clock = 0
        self.queries.pop("RATEVIEW", None)

    def press(self, name, area, x, y):
        return self.renumber.press(name, area, x, y)

    def motion(self, x, y):
        return self.renumber.motion(x, y)

    def release(self, x, y):
        return self.renumber.release(x, y)

    def cancel(self, full=True):
        self.renumber.cancel(full)
        if full:
            self.menu = False
            self.form = self.detail = self.view = None
            self.queries.pop("PARTS", None)
            self.queries.pop("TRACKVIEW", None)
            self.v.request()

    def _request(self, kind, now, cue=0, start=0, previous=None):
        if kind in self.queries or not self._live():
            return
        v = self.v
        tags = {"SHEET": cues.TAGS, "RATEVIEW": cues.CLOCK_TAG, "PARTS": parts.TAGS, "TRACKVIEW": tracking.TAGS}
        tag = next(tags[kind])
        if kind == "PARTS":
            tag &= parts.U32
        # poll_display versions its own queries. These two direct reads do it here.
        self.queries[kind] = Read(self.seq, v.data.revision, tag, now, cue, start, previous)
        try:
            if kind in ("SHEET", "RATEVIEW"):
                if not v.desk.poll_display(f"{kind} {self.seq} {tag}"):
                    raise OSError
            elif kind == "PARTS":
                v.desk.dispatch(cue_ids.versioned(f"PARTS {self.seq}:{cue} 0 {tag}"))
            else:
                v.desk.dispatch(cue_ids.versioned(f"TRACKVIEW {self.seq}:{cue} 1 65535 {start} {tag}"))
        except (OSError, ValueError):
            self._fail(kind)

    def _fail(self, kind):
        self.queries.pop(kind, None)
        if kind == "RATEVIEW":
            self.clock = None
            self.v.request()
        elif kind == "SHEET":
            self.sheet = None
            self._say("Feuille indisponible · Temps de base uniquement")
        else:
            self.cancel()
            self._say("Détail incomplet ou périmé · Relire la cue")

    def tick(self, now):
        v = self.v
        if self.process is not v.process or self.seq != v.sequence or v.process is not v.desk.proc:
            self.reset()
        if self.prepared and self.v.entry.get() != self.prepared[1]:
            self.prepared = None
        self.renumber.tick(now)
        if self.until and now >= self.until:
            self.message, self.until = "", 0
            v.request()
        if self.edit and not 0 <= now-self.edit.sent < TIMEOUT:
            self._uncertain("Réponse manquante · Vérifier la dernière édition")
        for kind, q in tuple(self.queries.items()):
            if not 0 <= now-q.sent < TIMEOUT:
                self._fail(kind)
        if not self._visible():
            if self.form or self.detail or self.menu:
                self.cancel()
            if self.clock:
                self._forget_clock()
            return
        if not self._live():
            if self.form:
                self.form.stale = True
                self.form.error = "Liaison ou cible à vérifier"
            return
        d = v.data
        if self.sheet and not self.sheet.matches(d):
            if self.form:
                self.form.stale = True
                self.form.error = "Révision modifiée · Annuler"
            if self.detail:
                self.cancel()
            self.sheet = None
            self.chosen = 0
            self.next_sheet = 0
            self.queries.clear()
            self._forget_clock()
            self.last_clock = None
        if self.form and not self.form.stale and not self._form_valid():
            self.form.error, self.form.stale = "Cible modifiée · Annuler", True
            v.request()
        if self.sheet is None and now >= self.next_sheet:
            self.next_sheet = now+TIMEOUT
            self._request("SHEET", now)
        if self.clock and self._clock(now) is None:
            self._forget_clock()
            v.request()
        if d.active and now >= self.next_clock and "RATEVIEW" not in self.queries:
            self.next_clock = now+CLOCK_PERIOD
            self._request("RATEVIEW", now, d.active)

    def _answer(self, kind, q, line):
        now = time.monotonic()
        if (not self._live() or q.seq != self.seq or q.revision != self.v.data.revision
                or not 0 <= now-q.sent < TIMEOUT or not line.startswith("OK ")):
            raise ValueError
        if kind == "SHEET":
            sheet = Sheet.parse(line)
            if not sheet.matches(self.v.data):
                raise ValueError
            self.sheet = sheet
            self.floor = sheet.revision
            self.renumber.verify(sheet)
            if self.edit and self.edit.acknowledged:
                edit, self.edit = self.edit, None
                if (sheet.revision == edit.revision+1 and sheet.tracking == edit.tracking
                        and edit.row.id in sheet.index and sheet.row(edit.row.id) == edit.row):
                    self._say("Édition vérifiée · 1 Undo", GREEN)
                else:
                    self._say("Édition reçue · Contrôler la feuille")
            elif self.message.startswith("Feuille indisponible"):
                self.message = ""
        elif kind == "RATEVIEW":
            sample = sequence_rate.parse_rate_view(line)
            if (int(sample.seq) != self.seq or sample.cue != str(q.cue)
                    or q.cue != self.v.data.active):
                raise ValueError
            sample.check_after(self.last_clock)
            self.clock = self.last_clock = sample
            self.clock_at = q.sent
        elif self.detail and self.detail == (kind, q.cue) and q.start == self.offset:
            sheet = self._ready()
            if not sheet or len(line) > 65536 or not line.isascii() or not line.isprintable():
                raise ValueError
            row = sheet.row(q.cue)
            if kind == "PARTS":
                page = parts.parse_page(line.split(" ")[3:], f"{q.seq}:{q.cue}", 0)
                timing = page.parts[0]
                # PARTS counts effective keys including tracked values,
                # whereas SHEET counts only locally stored keys.
                if (timing.fade, timing.delay) != (row.fade, row.delay):
                    raise ValueError
            else:
                page = tracking.parse_tracking(line)
                prev = sheet.adjacent(row.id, -1)
                if (page.query != (q.seq, q.cue, 1, 65535) or page.start != q.start
                        or page.tracking != sheet.tracking or page.previous != (prev.id if prev else None)
                        or (page.fade, page.delay) != (row.fade, row.delay)):
                    raise ValueError
                if q.previous:
                    check_pages(q.previous, page)
            if (page.revision, page.sequence_name, page.cue_name) != (q.revision, sheet.name, row.name):
                raise ValueError
            self.view = page
        self.v.request()

    def _uncertain(self, reason):
        self.edit = None
        self.sheet = None
        self.next_sheet = 0
        self.queries.clear()
        self._forget_clock()
        self._say(reason)

    def receive(self, line):
        """Consume only our private reads. Keep shared receipts on the console bus."""
        if not line.startswith(("OK ", "ERR ")):
            return False
        head = line.split(" ", 3)
        if len(head) < 2:
            return False
        kind = head[1]
        query = self.queries.get(kind)
        own = bool(query and head[2:3] == [f"#{query.tag}"])
        if self.process is not self.v.desk.proc or self.seq != self.v.sequence:
            self.reset()
            return own
        if self.renumber.receive(line):
            return True
        if own:
            del self.queries[kind]
            try:
                self._answer(kind, query, line)
            except (ValueError, OverflowError, KeyError):
                self._fail(kind)
            return True
        if line.startswith(("OK GO ", "OK NEXT ", "OK BACK ", "OK STOP", "OK RELEASE",
                            "OK HOLDSEQ ", "ERR HOLDSEQ ", "OK RATESEQ ")):
            self._forget_clock()
            self.v.request()
        edit = self.edit
        if edit and not edit.acknowledged:
            suffix = f" #{edit.tag}"
            if line.startswith("ERR PARTEDIT"+suffix+" "):
                self._uncertain("Édition refusée · "+head[-1][:120])
            elif line.endswith(suffix) and line.startswith("ERR commande appliquée "):
                self.floor = edit.revision+1
                self._uncertain("Édition appliquée · Vérifier la sauvegarde")
            elif line.endswith(suffix) and kind in ("CUE_TIME", "FOLLOW", "TRACKING"):
                now = time.monotonic()
                expected = f"OK {edit.command} revision={edit.revision+1}{suffix}"
                if line != expected or not 0 <= now-edit.sent < TIMEOUT:
                    self._uncertain("Accusé incertain · Vérifier le spectacle")
                else:
                    self.floor = edit.revision+1
                    edit.acknowledged, edit.sent = True, now
                    self.sheet = None
                    self.next_sheet = 0
                    self.queries.clear()
                    self._forget_clock()
                    self._say("Édition acceptée · Relecture…", CYAN)
        return False

    def _target(self):
        sheet = self._ready()
        if sheet and sheet.rows:
            return self.chosen if self.chosen in sheet.index else self.v.data.active or (self.v.data.cues or sheet.rows)[0].id
        return 0

    def _inspect(self, kind, cue, start=0):
        previous = (self.view if kind == "TRACKVIEW" and self.detail == (kind, cue)
                    and self.offset != start else None)
        self.cancel()
        if not cue or not self._ready():
            self._say("Choisir une cue sur une feuille à jour")
            return
        self.detail, self.offset = (kind, cue), start
        self.message = ""
        self._request(kind, time.monotonic(), cue, start, previous)

    def _step(self, advance):
        delta = 1 if advance else -1
        if self.detail:
            if self.view:
                kind, cue = self.detail
                pos = max(0, self.offset+delta*self.detail_size)
                if kind == "PARTS" and pos < len(self.view.parts):
                    self.offset = pos
                elif kind == "TRACKVIEW" and pos != self.offset and pos < self.view.total:
                    self._inspect(kind, cue, pos)
            return
        self._jump(max(0, self.v.cue_start+delta*self.v.cue_visible))

    def _jump(self, start):
        v = self.v
        if start != v.cue_start and 0 <= start < v.data.cue_total:
            v.cue_start = start
            v.refetch = True
            v.pending, v.next_read = None, 0

    def _prepare(self, ident):
        v, sheet = self.v, self._ready()
        if (sheet and ident in sheet.index) or any(c.id == ident for c in v.data.cues):
            self.chosen = ident
            self.message = ""
            if self.show_recipes:
                v.recipes.inspect(ident)
                return
            v.entry.delete(0, "end")
            command = f"Goto Sequence {self.seq} Cue {ident}"
            v.insert(command)
            self.prepared = (ident, command) if hasattr(v.entry, "get") else None

    def discard_moved_goto(self, pairs):
        # Only remove a still-unchanged Goto generated by this pane.
        if self.prepared:
            number, command = self.prepared
            if any(old == number and old != new for old, new in pairs):
                if self.v.entry.get() == command:
                    self.v.entry.delete(0, "end")
                self.prepared = None

    def _open(self):
        desk = self.v.desk
        old = desk.cues
        desk.open_cues()
        view = desk.cues
        if view is not None and view.seq != str(self.v.sequence):
            if old and (view.pending or view.confirmed or view.dirty() or view.number.get().strip() != view.seq):
                self._say("Éditeur déjà ouvert · Saisie conservée")
                return
            view.number.delete(0, "end")
            view.number.insert(0, str(self.v.sequence))
            view.open_sequence()

    def _begin(self, field, ident):
        sheet = self._ready()
        if (not sheet or ident not in sheet.index or field not in EDIT_FIELDS
                or sheet.revision == cues.MAX_REVISION or self.edit or self.renumber.pending):
            self._say("Relire la feuille avant de modifier")
            return
        row = sheet.row(ident)
        value = getattr(row, field, None)
        self.serial += 1
        text = "OFF" if value is None else str(value)
        self.form = Form(field, sheet, ident, self.serial, self._form_context(), text, cursor=len(text))
        self.chosen = ident

    def _form_context(self):
        v, views = self.v, self.v.screen.views
        return v.context(), getattr(views, "screen", 1), views.panes

    def _form_valid(self):
        f, v = self.form, self.v
        return (f and not f.stale and self._visible() and f.sheet is self._ready()
                and not getattr(getattr(v, "guard", None), "active", False)
                and not getattr(v.screen, "editing", False) and not getattr(v.desk, "closing", False)
                and not getattr(v.desk, "lost", False) and f.cue == self.chosen
                and f.context == self._form_context())

    def _key(self, key):
        f = self.form
        if key == "close":
            self.cancel()
            return
        if not self._form_valid():
            f.error, f.stale = "Cible modifiée · Annuler", True
            return
        f.error = ""
        if key == f"apply:{f.serial}":
            try:
                command, row, tracked = f.command()
            except ValueError as exc:
                f.error = str(exc)
                return
            if f.sheet.row(f.cue) == row and tracked == f.sheet.tracking:
                self.cancel()
                self._say("Temps inchangés", SOFT)
                return
            tag, rev = next(cues.TAGS), f.sheet.revision
            self.edit = Edit(tag, rev, time.monotonic(), command, row, tracked)
            self.form = None
            self._say("Édition envoyée · Attente…", CYAN)
            try:
                self.v.send(f"PARTEDIT {rev} {tag} {command}")
            except (ValueError, OSError):
                self._uncertain("Envoi interrompu · Vérifier le spectacle")
        elif f.field != "tracking" and f.key(key):
            # A pressed Please button must not validate a later keyboard edit.
            self.serial += 1
            f.serial = self.serial

    def action(self, key):
        if not isinstance(key, str):
            return False
        local = key.startswith(PREFIX)
        standard = key in ("cue:go", "cue:back", "cue:off", "cue:prev", "cue:next", "cue:details")
        if not (local or standard or key.startswith("cuepick:")) or not self._visible():
            return False
        v = self.v
        op = key[len(PREFIX):] if local else key
        sheet = self._ready()
        if not self.form and self.renumber.action(op):
            v.request()
            return True
        self.menu = op == "menu"
        if self.form:
            if local:
                self._key(op)
        elif op == "menu":
            pass
        elif op == "cue:details":
            self._open()
        elif op == "close":
            self.cancel()
        elif op == "dismiss":
            self.message = ""
        elif op == "recipes" and hasattr(v,"recipes"):
            self.show_recipes=not self.show_recipes
            if self.show_recipes:
                v.recipes.inspect(self.chosen)
        elif op == "columns":
            self.compact_times = not self.compact_times
        elif not self._live():
            self._say("Vérifier la liaison et la page")
        elif op in ("cue:go", "cue:back", "cue:off"):
            self._forget_clock()
            v.send({"cue:go": "NEXT ", "cue:back": "BACK ", "cue:off": "STOP "}[op]+str(self.seq))
        elif op in ("cue:prev", "cue:next"):
            self._step(op == "cue:next")
        elif op.startswith("cuepick:"):
            try:
                ident = cue_ids.parse_wire(op[8:])
            except ValueError:
                return True
            self._prepare(ident)
        elif op.startswith("hold:"):
            sample = self._clock(time.monotonic())
            if sample and op == f"hold:{sample.seq}:{sample.cue}:{sample.token}":
                self._forget_clock()
                state = "OFF" if sample.state == "HELD" else "ON"
                v.send(f"HOLDSEQ {self.seq} {state} {sample.token}")
            else:
                self._say("Départ ou pause modifié · Relire")
        elif op == "locate" and sheet and v.data.active:
            self.cancel()
            self._jump(sheet.index[v.data.active]//v.cue_visible*v.cue_visible)
        elif op.startswith("edit:") and op.count(":") == 2:
            _, name, raw = op.split(":")
            try:
                ident = cue_ids.parse_wire(raw)
            except ValueError:
                return True
            self._begin(name, ident)
        elif op in ("parts", "track"):
            self._inspect("PARTS" if op == "parts" else "TRACKVIEW", self._target())
        elif op == "tracking":
            self._begin("tracking", self._target())
        elif op == "expand" and self.detail and sheet:
            if self.detail[0] == "PARTS":
                v.desk.open_parts()
                v.desk.parts.open_address(self.seq, self.detail[1])
            else:
                v.desk.open_tracking(self.seq, self.detail[1])
        v.request()
        return True

    def draw(self, p, box):
        if not self.show_recipes or self.form or self.detail or self.menu or self.renumber.entry:
            _Panel(self, p, box).draw()
            return
        x,y,r,b=box
        h=b-y
        if h>=306 and r-x>=262:
            middle=y+round(h*.48)
            _Panel(self,p,(x,y,r,middle-1)).draw()
        else:
            middle=min(b,y+max(27,round(35*p.scale)))
            p.button((x,y,r,middle),PREFIX+"recipes","‹   Sequence Sheet",True,tip="Masquer les recettes")
        if b-middle>=32:
            self.v.recipes.draw(p,(x,middle,r,b))


class _Panel:
    def __init__(self, ctl, paint, box):
        self.c, self.p = ctl, paint
        self.v = ctl.v
        self.sheet = ctl._ready()
        self.data = self.v.data if ctl._live() else None
        self.clock = ctl._clock(time.monotonic())
        x, y, r, b = box
        self.x, self.y, self.r, self.b = ceil(x), ceil(y), floor(r), floor(b)
        self.w, self.h = self.r-self.x, self.b-self.y
        self.s = min(paint.scale, max(.8, self.w/680), max(.8, self.h/250))
        self.large = self.w/self.s >= 640 and self.h/self.s >= 235
        self.font = max(10, round(self.s*13))
        self.cap = round(max(27, self.s*38))
        self.bar = round(max(23, self.s*32))
        self.active = self.data.active if self.data else 0
        self.next = None
        if self.sheet:
            self.next = self.sheet.adjacent(self.active)
        elif self.data:
            for i, row in enumerate(self.data.cues):
                if ((not self.active and i+self.data.cue_start == 0)
                        or (i and self.data.cues[i-1].id == self.active)):
                    self.next = row
                    break

    def txt(self, box, text, ink=SOFT, bold=False, left=False, size=None):
        x, y, r, b = box
        font = size or self.font
        while font > 10 and self.p.face(font/self.p.scale, bold).measure(text) > r-x-6:
            font -= 1
        self.p.txt(x+4 if left else (x+r)/2, (y+b)/2, text, ink, font/self.p.scale,
                   "w" if left else "center", bold, r-x-6)

    def button(self, box, key, label, active=False, tip="", color=None):
        self.p.button(box, key, label, active, fg=color, tip=tip or label, size=self.font/self.p.scale,
                      edge=YELLOW if active else "")

    def draw(self):
        p, c = self.p, self.c
        box = self.x, self.y, self.r, self.b
        first = PREFIX+"bounds" not in p.names
        p.box(*box, BLACK)
        p.region(PREFIX+"bounds", box, "Sequence Sheet")
        if self.w < 228 or self.h < 103:
            if c.renumber.entry or c.form:
                self.button(box, PREFIX+"close", "Annuler")
            else:
                self.button(box, "cue:details", "Sequence Sheet")
            return
        if c.renumber.entry:
            ren_view.draw(self, first)
            return
        if c.form:
            self.form()
            return
        if c.menu:
            self.menu()
            return
        self.header()
        self.transport()
        y, b = self.y+self.cap, self.b-self.bar
        if c.detail:
            self.details(y, b, first)
        else:
            self.rows(y, b, first)

    def header(self):
        p, c, d = self.p, self.c, self.data
        x, y, r, h, s = self.x, self.y, self.r, self.cap, self.s
        p.box(x, y, r, y+h, CAP)
        w = self.w/s
        prev, nxt = ("cue:prev", "", "◀", 36, False), ("cue:next", "", "▶", 36, False)
        chips = []
        if c.detail:
            chips += [(PREFIX+"expand", "", "Open", 54, False), (PREFIX+"close", "", "Back", 50, True)]
        else:
            if w>=807 and hasattr(self.v,"recipes"):
                chips.append((PREFIX+"recipes","Show","Recipes",80,c.show_recipes))
            if w >= 718:
                state = "On" if self.sheet and self.sheet.tracking else "Off" if self.sheet else "—"
                chips.append((PREFIX+"tracking", "Tracking", state, 70, state == "On"))
            if w >= 553:
                chips += [(PREFIX+"parts", "Cue", "Parts", 60, False),
                          (PREFIX+"track", "Track", "Sheet", 62, False)]
            if w >= 421:
                chips.append((PREFIX+"columns", "Columns", "Trig" if c.compact_times else "Time", 70,
                              c.compact_times))
            chips.append((PREFIX+"menu", "", "•••", 43, False))
        for key, label, value, width, on in reversed(chips+[prev, nxt]):
            a = r-round(width*s)
            p.box(a, y, r-1, y+h, SELECT if on else CHIP)
            if label:
                self.txt((a, y, r, y+h*.5), label, WHITE, size=max(10, round(10*s)))
                p.box(r-8*s, y+2, r-4*s, y+5*s, YELLOW if on else KEY)
            self.txt((a, y+h*.4 if label else y, r, y+h), value, YELLOW if on else WHITE)
            p.region(key, (a, y, r, y+h), label+" "+value)
            r = a
        start = x+2
        if r-x >= 165*s:
            p.icon("logo", x+14*s, y+h/2, 17*s, BLACK)
            p.icon("grid", x+36*s, y+h/2, 18*s, WHITE)
            start = x+49*s
        title = f"Sequence {self.v.sequence}" if r-start > 132*s else f"S{self.v.sequence}"
        if self.sheet and self.sheet.name:
            title += "  ·  "+self.sheet.name
        status = "En attente"
        if d:
            status = f"{d.cue_total} cues"
            if d.mode != "-":
                status += f"   {d.mode}  P{d.priority}  {round(d.fader*100/65535)}%"
        if c.detail:
            title = ("Track " if c.detail[0] == "TRACKVIEW" else "Parts ")+f"{c.seq}:{c.detail[1]}"
            status = "Lecture…" if not c.view else (
                f"{c.view.total} attributs" if c.detail[0] == "PARTS" else
                f"{min(c.offset+1,c.view.total)}–{min(c.offset+c.detail_size,c.view.total)} / {c.view.total}")
        if not c.detail and d and p.face(10/p.scale).measure(status) > r-start-18:
            status = f"{d.cue_total}   {d.mode} P{d.priority}" if d.mode != "-" else f"{d.cue_total} cues"
        self.txt((start, y, r, y+h*.55), title, BLACK, True, True, self.font+1)
        p.circle(start+6, y+h*.76, 3, YELLOW if c.chosen else GREEN if self.active else CHIP, CHIP)
        self.txt((start+10, y+h*.5, r, y+h), status, BLACK, left=True, size=max(10, self.font-2))
        p.region("cue:details", (x, y, r, y+h), title+" · Ouvrir la feuille complète")

    def transport(self):
        p, c, sample, s = self.p, self.c, self.clock, self.s
        x, y, r, b = self.x, self.b-self.bar, self.r, self.b
        p.box(x, y, r, b, RULER)
        key, paused = PREFIX+"wait", False
        if sample:
            key = f"{PREFIX}hold:{sample.seq}:{sample.cue}:{sample.token}"
            paused = sample.state == "HELD"
        controls = [("cue:back", "Go−", 55), (key, "Resume" if paused else "Pause", 73),
                    ("cue:go", "Go+", 58), ("cue:off", "Off", 48)]
        scale = min(s, (self.w-78)/234)
        for cmd, title, width in reversed(controls):
            a = r-round(width*scale)
            active = bool(self.data and (paused if cmd == key else cmd == "cue:go"))
            enabled = self.data and (cmd != key or sample)
            ink = DIM if not enabled else GREEN if cmd == "cue:go" else None
            self.button((a, y, r, b), cmd, title, active, color=ink)
            r = a
        if c.message:
            self.txt((x, y, r, b), c.message, c.color, left=True)
            p.region(PREFIX+"dismiss", (x, y, r, b), c.message+" · Fermer")
            return
        if self.data is None:
            self.txt((x, y, r, b), "Attente…", NOTE)
            return
        live = str(self.active) if self.active else "—"
        upcoming = str(self.next.id) if self.next else "—"
        available = r-x
        state = ("Pause" if paused else "Live" if sample else "Cue") if self.active else "Off"
        if available >= 160:
            caption = f"{state} {live}   ›   Next {upcoming}"
        else:
            caption = f"{live}  ›  {upcoming}"
        color = ORANGE if paused else GREEN if self.active else SOFT
        text = caption
        if sample and available >= 320:
            left = sample.transition if paused else sample.estimate(sample.transition)
            follow = sample.follow if paused else sample.estimate(sample.follow)
            text += f"    {sample.rate}%"
            if left:
                text += f"   Δ {duration(left)}s"
            if follow is not None:
                text += f"   F {duration(follow)}s"
        self.txt((x, y, r, b-2), text, color, True)
        tip = f"{state} {live} · Prochaine {upcoming}"
        if self.active and not sample:
            tip += " · Horloge et état de pause à vérifier"
        if sample:
            tip += (f" · {sample.rate}% · Écoulé {sample.elapsed} ms"
                    f" · Transition restante {sample.transition} ms")
            if sample.follow is not None:
                tip += f" · Enchaînement dans {sample.follow} ms"
        p.region(PREFIX+"locate", (x, y, r, b), tip+" · Centrer la lecture")
        if sample and sample.transition:
            p.box(x, b-3, x+(r-x)*progress(sample), b, color)

    def columns(self):
        width = self.w/self.s
        columns = [("id", "No.", 58), ("name", "Name", 0)]
        trig = [("trigger", "Trig Type", 76), ("wait", "Trig Time", 77)]
        timing = [("fade", "Fade", 75), ("delay", "Delay", 75)]
        follow = ("follow", "Follow →", 79)
        if self.c.compact_times:
            columns.extend(trig+[follow])
            if width >= 496:
                columns.append(("video", "Video", 63))
            if width >= 630:
                columns.append(("count", "Stored", 66))
        else:
            if width >= 587:
                columns.extend(trig)
            columns.extend(timing)
            if width >= 413:
                columns.append(follow)
            if width >= 670:
                columns.append(("video", "Video", 63))
            if width >= 755:
                columns.append(("count", "Stored", 66))
        # Preserve millisecond digits. Hide optional metadata before shrinking
        # a number into an ambiguous prefix in small panes.
        face = self.p.face(10/self.p.scale)
        num = face.measure(duration(MAX_TIME))+9
        minimum = {name: num for name in ("fade", "delay", "wait", "follow")}
        # Reserve the full decimal label only where the pane may show one.
        start = self.data.cue_start if self.data else 0
        rows = (self.sheet.rows[start:start+64] if self.sheet
                else self.data.cues if self.data else ())
        fractional = any(isinstance(row.id, cue_ids.CueNumber) for row in rows)
        minimum["id"] = (self.p.face(10/self.p.scale, True).measure("9999.999")
                         if fractional else face.measure("65535"))+10
        minimum["trigger"] = face.measure("Trig Type")+10
        sized = [(key, title, max(minimum.get(key, 0), units*self.s)) for key, title, units in columns]
        for spare in ("count", "video", "trigger", "wait"):
            if sum(w for _, _, w in sized)+38 <= self.w:
                break
            sized = [col for col in sized if col[0] != spare]
        fixed = sum(w for _, _, w in sized)
        return [(key, title, width or self.w-fixed) for key, title, width in sized]

    def rows(self, y, b, first):
        p, c, d, sheet = self.p, self.c, self.data, self.sheet
        columns = self.columns()
        numbers = c.renumber
        span = numbers.span or numbers.selection
        header = round(max(17, (37 if self.large else 20)*self.s))
        p.box(self.x, y, self.r, y+header, RULER)
        x = self.x
        for name, label, width in columns:
            end = x+width
            if end < self.r-1:
                p.line(end-1, y+1, end-1, y+header-1, color=BLACK)
            if self.large:
                sub = {"fade": "Cue", "delay": "Cue", "wait": "Trigger", "trigger": "Trigger",
                       "follow": "Next", "count": "Keys", "video": "MM"}.get(name, "Cue")
                self.txt((x, y, end, y+header*.5), sub, NOTE, size=self.font-1)
            if name == "id" and span:
                label = "Edit ✓" if numbers.armed else "Edit"
                p.region(ren.PREFIX+"arm", (x, y, end, y+header),
                         "Edit · Toucher ensuite un numéro sélectionné")
            self.txt((x, y+(header*.48 if self.large else 0), end, y+header), label,
                     YELLOW if name == "id" and span else WHITE, True)
            x = end
        y += header
        cap = max(1, min(64, int((b-y)/max(17, 23*self.s))))
        if not sheet:
            cap = min(surface_data.CUES, cap)
        self.v.cue_visible = cap if first else min(self.v.cue_visible, cap)
        rows = sheet.rows[d.cue_start:d.cue_start+cap] if sheet else d.cues[:cap] if d else ()
        if not rows:
            self.txt((self.x, y, self.r, b), "Aucune cue" if d else "En attente de la séquence", NOTE)
            return
        step = min(max(18, round(self.s*25)), (b-y)/len(rows))
        for i, row in enumerate(rows):
            top = y+i*step
            prev = sheet.adjacent(row.id, -1) if sheet else rows[i-1] if i else None
            wait = prev.follow if prev else None
            known = sheet or prev or not d.cue_start
            current = row.id == self.active
            selected = span[0] <= row.id <= span[1] if span else row.id == c.chosen
            upcoming = self.next and row.id == self.next.id
            paused = current and self.clock and self.clock.state == "HELD"
            ink = ORANGE if paused else GREEN
            base = HELD if paused else LIVE if current else SELECTED if selected else NEXT if upcoming else VALUE
            fields = {"id": str(row.id), "name": row.name or "—",
                      "trigger": "Follow" if wait is not None else "Go" if known else "—",
                      "wait": duration(wait), "fade": duration(row.fade), "delay": duration(row.delay),
                      "follow": duration(row.follow), "video": str(row.video or "—"),
                      "count": str(sheet.counts[sheet.index[row.id]]) if sheet else "—"}
            x = self.x
            for name, _, width in columns:
                end = x+width
                box = x, top, end, top+step
                p.box(x, top, end-1, top+step-1, KEY if name == "id" and base == VALUE else base)
                color = {"fade": TURQUOISE, "delay": AMBER, "follow": CYAN,
                         "name": YELLOW if selected else WHITE, "id":
                         YELLOW if selected else ink if current else CYAN if upcoming else WHITE}.get(name, NOTE)
                self.txt(box, fields[name], color, name == "id", name == "name")
                if name == "id" and sheet:
                    p.region(ren.PREFIX+f"id:{row.id}", box, "Choisir un numéro ou glisser sur une plage · Edit")
                    if selected and span:
                        p.box(x+1, top+1, end-2, top+step-2, "", YELLOW)
                elif name == "name":
                    p.region(f"cuepick:{row.id}", (x if sheet else self.x, top, end, top+step),
                             f"Cue {row.id} · {row.name} · Préparer Goto, sans lancer")
                elif name in ("fade", "delay", "follow"):
                    value = getattr(row, name)
                    raw = f"{value} ms" if value is not None else "Off"
                    tip = f"Cue {row.id} · {EDIT_FIELDS[name]} {raw}"
                    if name == "follow":
                        tip += " · Attente après cette cue"
                    p.region(f"{PREFIX}edit:{name}:{row.id}", box, tip)
                elif name == "wait":
                    p.region(PREFIX+"trigger", box, "Attente portée par la cue précédente")
                x = end
            if selected or upcoming:
                p.box(self.x+2, top+2, self.x+5, top+step-2, YELLOW if selected else CYAN)
            if current:
                p.box(self.x+1, top, self.r-2, top+step-1, "", ink)
                if self.clock and self.clock.transition:
                    p.box(self.x+2, top+step-4, self.x+2+(self.w-5)*progress(self.clock), top+step-1, ink)

    def details(self, y, b, first):
        p, c, page = self.p, self.c, self.c.view
        if not page or not self.sheet:
            self.txt((self.x, y, self.r, b), "Lecture de la cue…" if self.sheet else "Relire la feuille", SOFT)
            return
        is_parts = c.detail[0] == "PARTS"
        w = self.w/self.s
        header = round(max(17, 22*self.s))
        cap = min(tracking.PAGE, max(1, int((b-y-header)/max(17, 23*self.s))))
        c.detail_size = cap if first else min(c.detail_size, cap)
        if is_parts:
            columns = [("Part", 54), ("Name", 0), ("Fade", 82), ("Delay", 82)]
            entries = list(sorted(page.parts.items()))[c.offset:c.offset+cap]
            rows = [([str(number), item.name or ("Base" if not number else "—"),
                      duration(item.fade), duration(item.delay)], SOFT) for number, item in entries]
        else:
            columns = [("ID", 58), ("Attr", 72), ("Layer", 54), ("Origin", 64), ("Value", 0)]
            if w >= 435:
                columns.extend([("State", 74), ("Part", 56)])
            if w >= 630:
                columns.extend([("Fade", 78), ("Delay", 78)])
            if w >= 795:
                columns.append(("Time", 76))
            rows = []
            for row in page.rows[:cap]:
                value = row.expression_label if row.level is None else str(row.level)
                if row.state == "DROP":
                    value = "Release"
                state = {"TRACK": CYAN, "LOCAL": WHITE, "BLOCK": YELLOW, "DROP": ORANGE}[row.state]
                values = [str(row.fixture), row.attr, row.layer, str(row.origin), value,
                          row.state, str(row.part), duration(row.fade), duration(row.delay), row.timing]
                rows.append((values, state))
        num = self.p.face(10/self.p.scale).measure(duration(MAX_TIME))+9
        widths = [max(units*self.s, num if name in ("Fade", "Delay") else 0)
                  for name, units in columns]
        fixed = sum(widths)
        edges = [self.x]
        for (label, _), width in zip(columns, widths):
            a = edges[-1]
            end = a+(width or self.w-fixed)
            p.box(a, y, end-1, y+header, RULER)
            self.txt((a, y, end, y+header), label, WHITE, True)
            edges.append(end)
        y += header
        if not rows:
            self.txt((self.x, y, self.r, b), "Aucune valeur dans la cue")
            return
        step = min((b-y)/len(rows), max(18, round(self.s*25)))
        for i, (values, color) in enumerate(rows):
            t = y+i*step
            for j, (label, _) in enumerate(columns):
                a, end = edges[j:j+2]
                p.box(a, t, end-1, t+step-1, KEY if not j else VALUE)
                self.txt((a, t, end, t+step), values[j], color, not j, label == "Name")
            p.region(PREFIX+"expand", (self.x, t, self.r, t+step), " · ".join(values))

    def menu(self):
        x, y, r, b = self.x, self.y, self.r, self.b
        target = self.c._target()
        state = "On" if self.sheet and self.sheet.tracking else "Off" if self.sheet else "—"
        self.p.box(x, y, r, y+self.cap, CAP)
        title = f"S{self.c.seq} · Cue {target or '—'}"
        self.txt((x, y, r-62, y+self.cap), title, BLACK, True, True)
        self.button((r-62, y, r, y+self.cap), PREFIX+"close", "Retour")
        y += self.cap
        items = [("columns", "Columns"), ("tracking", f"Tracking {state}"), ("parts", "Parts"),
                 ("track", "Track Sheet"), ("locate", "Live"), ("details", "Settings"),
                 ("ren:open", "Renumber")]
        if hasattr(self.v,"recipes"):
            items.append(("recipes","Hide Recipes" if self.c.show_recipes else "Show Recipes"))
        n = 3 if self.w >= 300 else 2
        w, h = self.w/n, min(self.cap*1.4, (b-y)/ceil(len(items)/n))
        for i, (action, label) in enumerate(items):
            row, col = divmod(i, n)
            box = x+col*w, y+row*h, x+(col+1)*w, y+(row+1)*h
            self.button(box, "cue:details" if action == "details" else PREFIX+action, label)

    def form(self):
        c, p, x, y, r, b = self.c, self.p, self.x, self.y, self.r, self.b
        f = c.form
        valid = c._form_valid()
        key = f"{PREFIX}apply:{f.serial}" if valid else PREFIX+"invalid"
        p.box(x, y, r, y+self.cap, CAP)
        if f.field == "tracking":
            title = f"Sequence {c.seq} · Tracking"
            self.txt((x, y, r, y+self.cap), title, BLACK, True)
            label = "Désactiver" if f.sheet.tracking else "Activer"
            question = f"{label} le suivi de toute la séquence ?"
            self.txt((x, y+self.cap, r, b-self.bar), question if valid else "Cible modifiée · Annuler", ORANGE)
            middle = (x+r)/2
            self.button((x, b-self.bar, middle, b), PREFIX+"close", "Annuler")
            self.button((middle, b-self.bar, r, b), key, label, bool(valid))
            return
        self.time_pad(f, valid)

    def time_pad(self, f, valid):
        p = self.p
        scale = min(max(1, p.scale), self.w/480, self.h/389)
        width = min(self.w, max(320, round(480*scale)))
        height = min(self.h, round(389*scale))
        side = min(self.w-width, round(314*scale)) if height >= 206 else 0
        number_width = p.face(10/p.scale).measure("4294967.295 s")
        if side < max(184, (number_width + 8)/.34):
            side = 0
            width = min(self.w, max(width, 480))
        x, y = self.x+(self.w-width-side)//2, self.y+(self.h-height)//2
        r, b = x+width, y+height
        head = max(14, round(48*scale))
        line = max(14, round(31*scale))
        font = max(10, round(18*scale))
        row = f.sheet.row(f.cue)
        address = f"{self.c.seq}:{f.cue}"
        name = EDIT_FIELDS[f.field]
        title = f"Cue {address}   ·   {name}"
        if width >= 406:
            title += "   ·   0 … 4 294 967 295 ms"
        error = f.error or ("" if valid else "Cible modifiée · Annuler")
        try:
            value = f.amount()
            readable = True
        except ValueError as exc:
            value, readable = None, False
            hint = str(exc)
        if readable:
            if value is None:
                hint = "Enchaînement coupé"
            elif f.value.isdigit():
                hint = f"{duration(value)} s"
            else:
                hint = f"{value} ms"
        p.box(self.x, self.y, self.r, self.b, BLACK)
        p.box(x, y, r+side, y+head, pad.TITLE)
        close = max(26, head)
        end = r+side-close
        if error:
            p.box(x, y, end, y+head, "#5d3018")
        self.txt((x, y, end, y+head), error or title, ORANGE if error else BLACK, size=font)
        p.region(PREFIX+"notice", (x, y, end, y+head), error or title)
        pad.button(self, PREFIX, (end, y, r+side, y+head), "close", "×", font+6, pad.TITLE, BLACK, "Annuler")
        y += head
        if side:
            self.time_details((r, y, r+side, b), f, row, readable, value)
        text = f.value + (" ms" if f.value.isdigit() else "")
        pad.input_bar(p, (x, y, r, y+line), text, f.cursor, f.fresh, font,
                      hint, TURQUOISE if readable else ORANGE)
        y += line
        step, col = (b-y)/6, (r-x)/5
        pad.digits(self, PREFIX, (x, y, r, y+4*step), font, back="erase")
        spare = (x+2*col, y+3*step, r, y+4*step)
        if f.field == "follow":
            a, t, _, bottom = spare
            pad.button(self, PREFIX, (x+4*col, t, r, bottom), "off", "Off", font,
                       SELECT if f.value == "OFF" else KEY, ORANGE, "Désactiver l’enchaînement de cette cue")
            alert = "Peut agir en direct" if width >= 315 else "Direct possible"
            self.txt((a, t, x+4*col, bottom), alert, ORANGE, size=font-2)
            p.region(PREFIX+"notice", (a, t, x+4*col, bottom),
                     "Attente après cette cue · Peut agir sur la lecture en cours · 0 et Off sont distincts")
        else:
            old = getattr(row, f.field)
            self.txt(spare, f"Avant  {old} ms", SOFT, size=font-2)
        for i, (unit, caption) in enumerate(zip(UNITS, ("Jours", "Heures", "Minutes", "Secondes", "Millisecondes"))):
            box = x+i*col, y+4*step, x+(i+1)*col, y+5*step
            pad.button(self, PREFIX, box, "unit:"+unit, unit, font, RULER, CYAN,
                       caption + " · Ajouter après la valeur")
        action = f"apply:{f.serial}" if valid and readable else ""
        pad.footer(self, PREFIX, (x, y+5*step, r, b), font, action,
                   f"Valider {name} de {address} · {hint}", cancel=True)

    def time_details(self, box, f, row, readable, value):
        x, y, r, b = box
        p, w, h = self.p, r-x, b-y
        p.box(*box, VALUE)
        line = min(h/7, 42*self.s)
        p.box(x, y, r, y+line, RULER)
        self.txt((x, y, r, y+line), f"Cue {row.id}    {row.name}", WHITE, True)
        y += line
        columns = x, x+.31*w, x+.65*w, r
        for i, caption in enumerate(("Temps", "Avant", "Après")):
            self.txt((columns[i], y, columns[i+1], y+line), caption, SOFT, True)
        y += line
        for op in ("fade", "delay", "follow"):
            active = op == f.field
            if active:
                p.box(x, y, r, y+line, SELECTED)
            before = getattr(row, op)
            previous = "Off" if before is None else duration(before)+" s"
            after = previous
            if active:
                after = "—" if not readable else "Off" if value is None else duration(value)+" s"
            for i, text in enumerate((EDIT_FIELDS[op], previous, after)):
                cell = columns[i], y, columns[i+1], y+line
                self.txt(cell, text, YELLOW if active else WHITE, active and i == 0)
            y += line
        note = "Attente après cette cue" if f.field == "follow" else "Temps de base"
        self.txt((x, y, r, y+line), note, SOFT)
        note = "0 enchaîne · Off désactive" if f.field == "follow" else "Sans unité · millisecondes"
        self.txt((x, y+line, r, b), note, ORANGE if f.field == "follow" else CYAN)
