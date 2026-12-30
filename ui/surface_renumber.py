"""Renumber in Sequence Sheet. An explicit preview is required before each edit."""

from collections import deque
from dataclasses import dataclass, replace
from itertools import count
import re
import time

if __package__:
    from . import history, surface_cue_number as ids
    from .surface_numeric_pad import cursor_edit
    from .surface_paint import CYAN, GREEN, ORANGE
else:
    import history
    import surface_cue_number as ids
    from surface_numeric_pad import cursor_edit
    from surface_paint import CYAN, GREEN, ORANGE


PREFIX = "seqsheet:ren:"
TAGS = count(1 << 56)
MAX = (1 << 64) - 1
LIMIT = 128
TIMEOUT = 3
LIFETIME = 60
_HEADER = re.compile(r"(?:OK|ERR) (RENUMPLAN|RENUMEDIT) #([1-9][0-9]{0,19})(?: |$)")
FIELDS = ("De", "À", "Nouveau", "Pas")


def _within(sent, now, duration):
    # Compare the same absolute deadline in tick, callbacks and gestures.
    # Subtracting sent can round either side of the boundary to the wrong side.
    return sent <= now < sent + duration


def _uint(word, lo=1, hi=MAX):
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,19})", word) or not lo <= int(word) <= hi:
        raise ValueError("Entier hors limite")
    return int(word)


def _millis(value):
    return value * 1000 if type(value) is int else value.thousandths


def _cue(millis):
    whole, part = divmod(millis, 1000)
    if not (0 < millis < 10_000_000 or not part and 10000 <= whole <= 65535):
        raise ValueError("Destination hors limites")
    return ids.CueNumber(millis) if part else whole


@dataclass(frozen=True)
class Spec:
    revision: int
    sequence: int
    first: ids.CueId
    last: ids.CueId
    start: ids.CueId
    step: ids.CueId

    @property
    def args(self):
        return f"{self.sequence} {self.first} {self.last} {self.start} {self.step}"

    def query(self, tag, *, macros=False):
        option = "MACROS " if macros else ""
        return f"RENUMPLAN {tag} {self.revision} {option}{self.args}"

    def command(self, tag, ticket):
        return f"RENUMEDIT {tag} {self.revision} {ticket} {self.args}"


def _cursor(word):
    number, step = word.split("@")
    return _uint(number, 1, 65535), _uint(step, 1, 64)


def valid_query(query):
    """Only the operator's bounded preview belongs on the read channel."""
    if type(query) is not str or len(query) > 144 or not query.isascii():
        return False
    try:
        verb, tag, rev, *args = query.split(" ")
        if verb != "RENUMPLAN":
            return False
        tag, rev = _uint(tag), _uint(rev, 0, MAX - 1)
        if args[:1] == ["MACROPAGE"]:
            _, ticket, cursor = args
            _uint(ticket)
            _cursor(cursor)
            return True
        enhanced = args[:1] == ["MACROS"]
        seq, first, last, start, step = args[1:] if enhanced else args
        spec = Spec(rev, _uint(seq, 1, 65535), *map(ids.parse_wire, (first, last, start, step)))
        return spec.first <= spec.last and query == spec.query(tag, macros=enhanced)
    except ValueError:
        return False


def expected(sheet, spec):
    """Derive all pairs from the current sheet, including unchanged and displaced rows."""
    if (
        (sheet.revision, sheet.seq) != (spec.revision, spec.sequence)
        or spec.first not in sheet.index
        or spec.last not in sheet.index
    ):
        raise ValueError("Cue absente de la feuille")
    first, last = sheet.index[spec.first], sheet.index[spec.last]
    if first > last:
        raise ValueError("Bornes inversées")
    if first and sheet.rows[first - 1].id >= spec.start:
        raise ValueError("Chevauche la cue précédente")
    edits = []
    n, step = _millis(spec.start), _millis(spec.step)
    for i in range(first, len(sheet.rows)):
        before = sheet.rows[i].id
        if i > last and before > edits[-1][1]:
            break
        if len(edits) >= LIMIT:
            raise ValueError("128 cues maximum, décalages inclus")
        edits.append((before, _cue(n)))
        n += step
    if not any(old != new for old, new in edits):
        raise ValueError("Numéros inchangés")
    return tuple(edits), len(edits) - (last - first + 1)


MACRO_OPS = frozenset(
    "STORE BLOCK UPDATE ONLY TIME UNTIME PARTTIME PARTSET PARTDROP ROW UNROW FOLLOW CUE_TIME "
    "RECIPE COOK LINK UNLINK COPYCUE MOVECUE ASSIGN LABEL".split()
)


@dataclass(frozen=True)
class MacroHit:
    number: int
    step: int
    verb: str
    position: int
    cue: ids.CueId
    before: int | None
    after: int | None
    moved_to: ids.CueId | None

    @property
    def state(self):
        return "Réutilisée" if self.before and self.after else "Libérée" if self.before else "Occupée"

    @property
    def role(self):
        if self.verb in ("COPYCUE", "MOVECUE"):
            return "source" if self.position == 1 else "destination"
        return ""


@dataclass(frozen=True)
class MacroPage:
    total: int
    cursor: str
    following: str
    offset: int
    hits: tuple[MacroHit, ...]


@dataclass(frozen=True)
class Plan:
    spec: Spec
    ticket: int
    pairs: tuple
    shifted: int
    identities: tuple
    sent: float
    macros: MacroPage | None = None

    @property
    def macro_key(self):
        return f"macros:{self.ticket}:{self.macros.cursor}"

    def more(self, tag):
        return f"RENUMPLAN {tag} {self.spec.revision} MACROPAGE {self.ticket} {self.macros.following}"


def _check_line(line, ok):
    if not (
        type(line) is str
        and 0 < len(line) <= 8190
        and line.isprintable()
        and (not ok or line.isascii())
        and len(line.encode("utf-8")) <= 8190
    ):
        raise ValueError("Réponse incomplète")


def _macro_page(fields, plan):
    previous = plan.macros
    cursor = previous.following if previous else "1@1"
    lower = _cursor(cursor)
    if len(fields) < 4:
        raise ValueError("Revue des macros absente")
    total = _uint(fields[0].removeprefix("macros="), 0, 65535)
    following = fields[2].removeprefix("next=")
    upper = _cursor(following) if following != "-" else (65536, 1)
    count = _uint(fields[3].removeprefix("refs="), 0, 64)
    header = [f"macros={total}", f"from={cursor}", f"next={following}", f"refs={count}"]
    if (
        fields[:4] != header or len(fields) != 4 + count or upper <= lower
        or previous and total != previous.total
        or not total and (following != "-" or count)
    ):
        raise ValueError("Page de macros incohérente")
    # A short page can continue only on the scan budget, at the start of
    # another macro. At most 4096 bytes per script and 512 KiB per pass.
    if following != "-" and count < 63 and (upper[1] != 1 or upper[0] - lower[0] < 128 or total <= 128):
        raise ValueError("Curseur de macros incohérent")
    before = {a: (b, ident) for (a, b), ident in zip(plan.pairs, plan.identities)}
    after = {b: ident for (_, b), ident in zip(plan.pairs, plan.identities)}
    alerts, prior = [], (0, 0, 0)
    for cell in fields[4:]:
        macro, step, op, slot, raw = cell.split("@")
        number, index = _uint(macro, 1, 65535), _uint(step, 1, 64)
        pos = _uint(slot, 1, 2 if op in ("COPYCUE", "MOVECUE") else 1)
        number_at = ids.parse_wire(raw)
        moved, old = before.get(number_at, (None, None))
        new = after.get(number_at)
        if (
            op not in MACRO_OPS or old == new or not lower <= (number, index) < upper
            or (number, index, pos) <= prior
            or (number, index) == prior[:2] and alerts[-1].verb != op
        ):
            raise ValueError("Référence de macro étrangère à cet aperçu")
        prior = number, index, pos
        alerts.append(MacroHit(number, index, op, pos, number_at, old, new, moved))
    if len({hit.number for hit in alerts}) > total:
        raise ValueError("Nombre de macros incohérent")
    offset = previous.offset + len(previous.hits) if previous else 0
    if offset + count > 128 * total:
        raise ValueError("Trop de références")
    return MacroPage(total, cursor, following, offset, tuple(alerts))


def parse_more(line, tag, plan):
    _check_line(line, True)
    prefix = f"OK RENUMPLAN #{tag} revision={plan.spec.revision} ticket={plan.ticket} seq={plan.spec.sequence} "
    if not plan.macros or plan.macros.following == "-" or not line.startswith(prefix):
        raise ValueError("Page sans ticket ou d’une autre cible")
    return replace(plan, macros=_macro_page(line[len(prefix):].split(" "), plan))


def parse_plan(line, tag, sheet, spec, sent, *, macros=False):
    _check_line(line, True)
    pairs, shifted = expected(sheet, spec)
    words = line.split(" ")
    end = 12 + len(pairs)
    if len(words) < end or not macros and len(words) != end:
        raise ValueError("Nombre de lignes incohérent")
    ticket = _uint(words[4].removeprefix("ticket="))
    header = (
        f"OK RENUMPLAN #{tag} revision={spec.revision} ticket={ticket} seq={spec.sequence} "
        f"first={spec.first} last={spec.last} start={spec.start} step={spec.step} "
        f"count={len(pairs)} shifted={shifted}"
    )
    if " ".join(words[:12]) != header:
        raise ValueError("Aperçu d’une autre cible")
    identities = []
    for item, (before, after) in zip(words[12:end], pairs):
        old, new, identity = item.split("@")
        if (old, new) != (str(before), str(after)):
            raise ValueError("Aperçu différent de la feuille")
        identities.append(_uint(identity))
    if len(set(identities)) != len(pairs):
        raise ValueError("Identité répétée")
    plan = Plan(spec, ticket, pairs, shifted, tuple(identities), sent)
    return replace(plan, macros=_macro_page(words[end:], plan)) if macros else plan


def receipt(line, tag, plan):
    """The return point is not proof of success. Verify both the receipt and a fresh sheet."""
    _check_line(line, True)
    spec = plan.spec
    header = (
        f"OK RENUMEDIT #{tag} revision={spec.revision + 1} ticket={plan.ticket} "
        f"seq={spec.sequence} count={len(plan.pairs)} shifted={plan.shifted} back="
    )
    if not line.startswith(header):
        raise ValueError("Accusé incohérent")
    return history.decode_name(line[len(header) :])


def _error(line, verb, tag):
    _check_line(line, False)
    prefix = f"ERR {verb} #{tag} "
    if not line.startswith(prefix) or not line[len(prefix) :].strip():
        raise ValueError("Réponse illisible")
    reason, sep, token = line[len(prefix) :].rpartition(" back=")
    if not sep:
        return token[:120], ""
    return reason[:120], history.decode_name(token)


@dataclass
class Entry:
    values: list[str]
    field: int = 2
    cursor: int = 0
    fresh: bool = True
    error: str = ""

    @property
    def text(self):
        return self.values[self.field]

    def select(self, field):
        self.field, self.fresh, self.error = field, True, ""
        self.cursor = len(self.text)

    def key(self, key):
        if key not in ("home", "end", "left", "right", "clear", "back", "del") and not (
            len(key) == 1 and key in "0123456789."
        ):
            return
        text, pos = cursor_edit(self.text, self.cursor, self.fresh, key)
        if not re.fullmatch(r"[0-9]{0,5}(?:\.[0-9]{0,3})?", text):
            self.error = "Saisie refusée"
            return
        self.values[self.field] = text
        self.cursor, self.fresh, self.error = pos, False, ""

    def spec(self, sheet):
        values = []
        for i, text in enumerate(self.values):
            try:
                values.append(ids.parse_input(text))
            except ValueError:
                self.select(i)
                raise ValueError(f"{FIELDS[i]} · Numéro invalide") from None
        return Spec(sheet.revision, sheet.seq, *values)


@dataclass
class Pending:
    tag: int
    sent: float
    sheet: object
    plan: Plan
    back: str = ""
    suspended: bool = False


class Renumber:
    def __init__(self, owner):
        self.c = owner
        self.v = owner.v
        self.tickets = deque(maxlen=32)
        self.pending = None
        self.reset()

    def reset(self):
        self.pending = None
        self.cancel()

    def cancel(self, full=True):
        self.drag = self.span = None
        if full:
            self.stamp = self.sheet = self.selection = self.entry = self.query = self.plan = None
            self.armed = self.expanded = self.reviewing = False
            self.page, self.size = 0, 1

    def _context(self):
        v, c = self.v, self.c
        if (
            self.pending
            or c.edit
            or c.form
            or c.detail
            or not c._visible()
            or getattr(v.screen, "editing", False)
            or getattr(getattr(v, "guard", None), "active", False)
            or getattr(v.desk, "closing", False)
            or getattr(v.desk, "lost", False)
            or c._ready() is None
            or c.sheet.revision >= MAX
        ):
            return None
        d, views = v.data, v.screen.views
        return (
            id(v.process),
            v.context(),
            getattr(views, "screen", 1),
            views.panes,
            c.chosen,
            d.revision,
            d.first,
            d.selected,
            d.blind,
        )

    def valid(self):
        return self.sheet is not None and self.sheet is self.c.sheet and self.stamp == self._context()

    def _invalidate(self):
        was_open = self.entry or self.armed
        self.cancel()
        if was_open:
            self.c._say("Cible modifiée · Renumber annulé")
        else:
            self.v.request()

    def _select(self, first, last):
        c = self.c
        if self._context() is None or first not in c.sheet.index or last not in c.sheet.index:
            return
        if self.armed:
            valid = self.valid() and first == last and self.selection[0] <= first <= self.selection[1]
            self.armed = False
            if valid:
                self.open()
                return
        self.cancel()
        self.selection = min(first, last), max(first, last)
        self.sheet = c.sheet
        c.chosen = first
        self.stamp = self._context()
        c.message = ""
        self.v.request()

    def open(self):
        c = self.c
        if self.selection and not self.valid():
            self._invalidate()
            return
        if not self.selection:
            target = c._target()
            if not target or self._context() is None:
                c._say("Relire la feuille avant Renumber")
                return
            self._select(target, target)
        first, last = self.selection
        self.entry = Entry([str(first), str(last), str(first), "1"])
        self.entry.select(2)
        self.expanded = first != last
        self.armed = c.menu = False
        self.v.request()

    # Capture only the number column of one rendered pane. Another copy of
    # Sequence Sheet on the same display must never extend this selection.
    def press(self, name, area, x, y):
        if not (name or "").startswith(PREFIX + "id:") or self.entry:
            return False
        stamp = self._context()
        if stamp is None or self.c.menu:
            return True
        cells, inside = {}, False
        for box, key, _ in self.v.paint.hot:
            if key == "seqsheet:bounds":
                a, t, r, b = box
                inside = a <= x < r and t <= y < b
            elif inside and key.startswith(PREFIX + "id:"):
                cells[box] = key
        if cells.get(area) != name:
            return True
        try:
            first = ids.parse_wire(name[len(PREFIX + "id:") :])
        except ValueError:
            return True
        self.drag = stamp, self.c.sheet, cells, first
        self.span = first, first
        self.v.request()
        return True

    def motion(self, x, y):
        if not self.drag:
            return False
        stamp, sheet, cells, first = self.drag
        key, _, area = self.v.paint.hit(x, y)
        if (
            not key
            or not area
            or key != cells.get(area)
            or self.c.sheet is not sheet
            or stamp != self._context()
        ):
            self.cancel(False)
        else:
            last = ids.parse_wire(key[len(PREFIX + "id:") :])
            self.span = min(first, last), max(first, last)
        self.v.request()
        return True

    def release(self, x, y):
        if not self.motion(x, y):
            return False
        if self.drag:
            first = self.drag[3]
            last = self.span[0] if self.span[0] != first else self.span[1]
            self.cancel(False)
            self._select(first, last)
        return True

    def _preview(self):
        if self.query or self.plan or not self.valid():
            return
        f = self.entry
        if f.error == "Saisie refusée":
            return
        try:
            spec = f.spec(self.sheet)
            expected(self.sheet, spec)
        except ValueError as exc:
            f.error = str(exc)
            if f.field != 2:
                self.expanded = True
            return
        tag = next(TAGS)
        self._read(tag, spec, spec.query(tag, macros=True))

    def _read(self, tag, spec, text):
        self.query = tag, time.monotonic(), spec
        self.tickets.append(str(tag))
        self.entry.error = ""
        try:
            if not valid_query(text) or not self.v.desk.poll_display(text):
                raise OSError
        except (OSError, ValueError, RuntimeError):
            self._expire()
            self.entry.error = "Aperçu indisponible"

    def _continue(self):
        plan = self.plan
        if not _within(plan.sent, time.monotonic(), LIFETIME):
            self._expire()
            return
        if plan.macros.following != "-":
            tag = next(TAGS)
            self._read(tag, plan.spec, plan.more(tag))
        else:
            self.page = 0
            self.reviewing = False

    def _commit(self, ticket):
        plan, now = self.plan, time.monotonic()
        if (
            not plan or ticket != str(plan.ticket) or not self.valid() or self.query or self.reviewing
            or not plan.macros or plan.macros.following != "-"
        ):
            return
        if not _within(plan.sent, now, LIFETIME):
            self._expire()
            return
        try:
            unchanged = self.entry.spec(self.sheet) == plan.spec
        except ValueError:
            unchanged = False
        if not unchanged:
            self._invalidate()
            return
        tag = next(TAGS)
        self.c.discard_moved_goto(plan.pairs)
        self.pending = Pending(tag, now, self.sheet, plan)
        self.cancel()
        self.c._say("Renumber · Attente du moteur", CYAN)
        try:
            self.v.send(plan.spec.command(tag, plan.ticket))
        except (OSError, RuntimeError, ValueError):
            self._uncertain()

    def _expire(self):
        self.query = self.plan = None
        self.reviewing = False
        self.entry.error = "Relire l’aperçu"
        self.v.request()

    def _uncertain(self, message="Renumber à vérifier · Relire le spectacle"):
        self.pending = None
        self.c._uncertain(message)
        self.v.refetch = True

    def tick(self, now):
        if self.drag and self.drag[0] != self._context():
            self.cancel(False)
        if self.selection and not self.valid():
            self._invalidate()
        if self.plan and not _within(self.plan.sent, now, LIFETIME):
            self._expire()
        if self.query and not _within(self.query[1], now, TIMEOUT):
            self._expire()
        if self.pending and not _within(self.pending.sent, now, TIMEOUT):
            self._uncertain()

    def _accept(self, line, tag):
        q = self.query
        if not q or tag != str(q[0]):
            return
        self.query = None
        if not self.valid():
            self._invalidate()
            return
        try:
            now = time.monotonic()
            if not _within(q[1], now, TIMEOUT) or (
                self.plan and not _within(self.plan.sent, now, LIFETIME)
            ):
                raise ValueError
            if line.startswith("ERR "):
                error = _error(line, "RENUMPLAN", tag)[0]
                self._expire()
                if error == "séquence, première, dernière, départ et pas attendus":
                    error = "Revue des macros indisponible · Vérifier le moteur"
                self.entry.error = error
            else:
                if self.plan:
                    self.plan = parse_more(line, q[0], self.plan)
                else:
                    self.plan = parse_plan(line, q[0], self.sheet, q[2], q[1], macros=True)
                self.page = 0
                self.reviewing = bool(self.plan.macros.hits)
                if not self.reviewing and self.plan.macros.following != "-":
                    self._continue()
        except ValueError:
            self._expire()
            self.entry.error = "Aperçu incohérent · Relire"
        self.v.request()

    def _ack(self, line, pending):
        now, spec = time.monotonic(), pending.plan.spec
        try:
            if not _within(pending.sent, now, TIMEOUT):
                raise ValueError
            if line.startswith("ERR "):
                reason, back = _error(line, "RENUMEDIT", pending.tag)
                if not reason.startswith("commande appliquée"):
                    point = " · Point " + back if back else ""
                    self._uncertain("Renumber refusé" + point + " · " + reason)
                    return
                if not back or not reason.startswith(
                    f"commande appliquée revision={spec.revision + 1} mais AUTOSAVE suspendu"
                ):
                    raise ValueError
                pending.back, pending.suspended = back, True
            else:
                pending.back = receipt(line, pending.tag, pending.plan)
        except ValueError:
            self._uncertain()
            return
        pending.sent = now
        self.c.floor = spec.revision + 1
        self.c._uncertain(
            "Sauvegarde suspendue · Relire" if pending.suspended else "Renumber reçu · Relecture…"
        )
        self.c.last_clock = None
        self.c.chosen = 0

    def receive(self, line):
        if self.plan or self.query:
            if line.startswith(("OK RELEASE", "OK STOP ALL")):
                self._expire()
        match = _HEADER.match(line)
        if not match:
            return False
        verb, tag = match.groups()
        if verb == "RENUMPLAN":
            if tag in self.tickets:
                self._accept(line, tag)
                return True
            if self.plan and line.startswith("OK "):
                self._expire()  # A second preview invalidates the global ticket.
        elif self.pending and not self.pending.back and tag == str(self.pending.tag):
            self._ack(line, self.pending)
        return False

    def verify(self, sheet):
        pending = self.pending
        if not pending or not pending.back:
            return
        self.pending = None
        old, plan = pending.sheet, pending.plan
        before, after = plan.pairs[0]
        shifted = old.index[before]
        matches = (
            sheet.revision == old.revision + 1
            and sheet.seq == old.seq
            and (sheet.name, sheet.tracking, sheet.counts) == (old.name, old.tracking, old.counts)
            and len(old.rows) == len(sheet.rows)
        )
        if matches:
            stop = shifted + len(plan.pairs)
            matches = (
                sheet.rows[:shifted] == old.rows[:shifted]
                and sheet.rows[stop:] == old.rows[stop:]
                and all(
                    sheet.rows[shifted + i] == replace(old.row(number), id=dest)
                    for i, (number, dest) in enumerate(plan.pairs)
                )
            )
        point = " · Point " + pending.back
        if not matches:
            self.c._say("Renumber reçu · Vérifier la feuille" + point)
            return
        self.c.chosen = after
        if pending.suspended:
            self.c._say("Renuméroté · Sauvegarde suspendue" + point)
        else:
            self.c._say("Renuméroté · 1 Undo" + point, GREEN)

    def action(self, op):
        if self.entry:
            if op in ("ren:close", "close"):
                self.cancel()
            elif not self.valid():
                self._invalidate()
            elif op.startswith("ren:"):
                self._key(op[4:])
            elif self.plan and op in ("cue:prev", "cue:next"):
                self._key("prev" if op == "cue:prev" else "next")
            return True
        if op == "ren:open":
            self.c.menu = False
            self.open()
        elif op == "ren:arm":
            if self.selection and self.valid():
                self.armed = not self.armed
        elif op.startswith("ren:id:"):
            try:
                number = ids.parse_wire(op[len("ren:id:") :])
            except ValueError:
                return True
            self._select(number, number)
        elif op.startswith("ren:"):
            pass  # Stale control after cancel or commit.
        else:
            if self.selection and op not in ("menu", "bounds", "close"):
                self.cancel()
            return False
        return True

    def _key(self, key):
        if self.query:
            return
        if self.plan:
            if key.startswith("apply:"):
                self._commit(key[6:])
            elif self.reviewing and key == self.plan.macro_key:
                self._continue()
            elif key == "modify":
                self.plan = None
                self.reviewing = False
                self.entry.select(2)
            elif key in ("next", "prev"):
                candidate = self.page + (self.size if key == "next" else -self.size)
                entries = self.plan.macros.hits if self.reviewing else self.plan.pairs
                if candidate < len(entries):
                    self.page = max(0, candidate)
            return
        if key == "please":
            self._preview()
        elif key == "fields":
            self.expanded = not self.expanded
            self.entry.select(2)
        elif key in ("field:0", "field:1", "field:2", "field:3") and self.expanded:
            self.entry.select(int(key[-1]))
        else:
            self.entry.key(key)

    def key(self, code):
        """Physical keys can request a preview. Only a click on its exact ticket commits."""
        if code == "escape":
            self.cancel()
        elif self.selection and not self.entry and code == "e":
            self.action("ren:arm")
        elif self.entry:
            token = {
                "return": "please",
                "kp_enter": "please",
                "period": ".",
                "kp_decimal": ".",
                "backspace": "back",
                "delete": "del",
                "prior": "prev",
                "next": "next",
            }.get(code, code.removeprefix("kp_"))
            if token == "tab" and not self.plan and not self.query:
                self.expanded = True
                token = f"field:{(self.entry.field + 1) % 4}"
            if len(token) <= 8 and not token.startswith("apply:"):
                self.action("ren:" + token)
        self.v.request()
