"""Show Creator. Read the complete patch at one revision, then create groups once."""

from collections import deque
from dataclasses import dataclass
from itertools import count
import struct
import re
import time

if __package__:
    from . import patch_bulk, profiles, sceneio
    from .surface_paint import (
        BLACK,
        WHITE,
        BAR,
        DIM,
        SELECT,
        SOFT,
        DARK,
        KEY,
        YELLOW,
        GREEN,
        RED,
        CYAN,
        ORANGE,
        PURPLE,
    )
else:
    import patch_bulk, profiles, sceneio
    from surface_paint import (
        BLACK,
        WHITE,
        BAR,
        DIM,
        SELECT,
        SOFT,
        DARK,
        KEY,
        YELLOW,
        GREEN,
        RED,
        CYAN,
        ORANGE,
        PURPLE,
    )

TAGS = count((1 << 61) + (1 << 46))
MAX = 2**64 - 1
TICKET = r"([1-9][0-9]{0,19})"
SLOT = r"([1-9][0-9]{0,4})"
REV = re.compile(r"revision=(0|[1-9][0-9]{0,19})")
PAGE = re.compile(rf"GROUPPAGE {SLOT} {TICKET}")
RETURN = re.compile(rf"(OK|ERR) (SCENEGET|GROUPPAGE)(?: {SLOT})? #{TICKET}(?= |$)")
SAVED = re.compile(
    rf"OK CREATEGROUPS #{TICKET} {SLOT} (ALL|SINGLE|ODDEVEN) count={SLOT} revision=(0|[1-9][0-9]{{0,19}})"
)
ITEM = re.compile(rf"{SLOT}@{SLOT}")
PREFIX = "creategrp:"
MODES = dict(ALL="All", SINGLE="Single", ODDEVEN="OddEven")
SOURCES = ("Fixture Types", "Layers", "MVR Groups", "Universes")
LIGHT = "#9999a4"
HEAD = "#696972"
ALT = "#24242b"
ROW = "#1c1c21"
FREE = "#101013"
MARK = "#34465e"


def valid_query(query):
    m = PAGE.fullmatch(query) if type(query) is str else None
    return bool(m and int(m[1]) <= 65535 and int(m[2]) <= MAX)


def version(word):
    m = REV.fullmatch(word)
    if not m or int(m[1]) > MAX:
        raise ValueError
    return int(m[1])


def read_groups(words, first):
    if not 1 <= len(words) <= 513:
        raise ValueError
    sizes = {}
    previous = first - 1
    for word in words[:-1]:
        m = ITEM.fullmatch(word)
        if not m:
            raise ValueError
        n, size = map(int, m.groups())
        if not previous < n <= min(65535, first + 511) or size > 65535:
            raise ValueError
        sizes[n] = size
        previous = n
    return sizes


def read_fixtures(words, cursor, masks):
    """No partial page becomes selectable. Preserve the patch order, including holes."""
    if not 2 <= len(words) <= 66 or (len(words) == 2 and cursor):
        raise ValueError
    m = re.fullmatch(r"next=(0|[1-9][0-9]{0,4})", words[0])
    if not m:
        raise ValueError
    following = int(m[1])
    changes = {}
    rows = []
    for raw in words[1:-1]:
        f = sceneio.decode_entry(raw)
        if (
            not cursor < f.ident <= 65535
            or not 1 <= f.universe <= 32768
            or not profiles.valid((f.ident, f.address, f.profile))
            or raw.split("!", 1)[0] != f"{f.ident}:{f.universe}:{f.address}:{f.profile}"
        ):
            raise ValueError
        bits = ((1 << profiles.span(f.profile)) - 1) << (f.address - 1)
        occupied = changes.get(f.universe, masks.get(f.universe, 0))
        if occupied & bits:
            raise ValueError
        changes[f.universe] = occupied | bits
        cursor = f.ident
        rows.append(f)
    if following and (following != cursor or following >= 65535):
        raise ValueError
    masks.update(changes)
    return following, rows


def title(f):
    return f.mode or (f.profile if f.profile in profiles.BUILTINS else "Custom")


def classify(fixtures, source):
    """Never collapse two imported layers just because they share a display name."""
    groups = {}
    for f in fixtures:
        if source == 0:
            terms = [((f.profile, f.mode, f.source), title(f), f.source or f.profile)]
        elif source in (1, 2):
            kind = "Layer" if source == 1 else "GroupObject"
            terms = [((p.uuid or p.name), p.name or p.kind, p.uuid) for p in f.parents if p.kind == kind]
        else:
            terms = [(f.universe, f"Universe {f.universe}", "DMX")]
        for k, label, info in terms:
            groups.setdefault(k, (label, info, []))[2].append(f.ident)
    return tuple(v for k, v in (sorted(groups.items()) if source == 3 else groups.items()))


def split_groups(ids, mode):
    if not ids or len(ids) > 512 or len(set(ids)) != len(ids) or mode not in MODES:
        raise ValueError("Choisis de 1 à 512 FID distincts.")
    if mode == "ODDEVEN" and len(ids) < 2:
        raise ValueError("OddEven exige au moins deux FID.")
    if not all(type(i) is int and 1 <= i <= 65535 for i in ids):
        raise ValueError("FID invalide.")
    n = 1 if mode == "ALL" else 2 if mode == "ODDEVEN" else len(ids)
    return tuple(tuple(ids[i::n]) for i in range(n))


@dataclass(frozen=True)
class Proposal:
    revision: int
    first: int
    mode: str
    ids: tuple
    members: tuple

    def command(self, ticket):
        return f"GROUPEDIT {self.revision} {ticket} CREATEGROUPS {self.first} {self.mode} " + " ".join(
            map(str, self.ids)
        )


class GroupCreator:
    def __init__(self, v):
        self.v = v
        self.seen = deque(maxlen=40)
        self.serial = 0
        self.advanced = False
        self.sheet = False
        self.reset()

    def reset(self):
        self.process = self.v.process
        self.revision = None
        self.floor = 0
        self.sent = None
        self.message = ""
        self.tone = SOFT
        self.first = self.start = 1
        self.auto = True
        self.kind = 0
        self._clear()

    def _clear(self):
        self.serial += 1
        self.waiting = self.preview = self.input = None
        self.cursor = 0
        self.done = False
        self.fail = False
        self.after = 0
        self.rows = {}
        self.masks = {}
        self.pages = {}
        self.types = ()
        self.checked = set()
        self.except_ids = set()
        self.scope = ()
        self.t0 = self.f0 = 0
        self.tlen = self.flen = self.glen = 1
        self.by_address = False
        self.mode = "ALL"

    def active(self):
        v = self.v
        return (
            v.active
            and not v.guard.active
            and v.modal == "creategroups"
            and not v.keys
            and not v.desk.closing
            and not v.desk.lost
            and v.process is v.desk.proc
            and v.process is not None
            and v.process.poll() is None
        )

    def ready(self):
        v = self.v
        return bool(
            self.active()
            and self.process is v.process
            and v.live
            and v.data
            and self.revision == v.data.revision
            and self.revision >= self.floor
            and not self.fail
            and self.done
            and not self.sent
        )

    def notice(self, message, color=SOFT):
        self.message = message
        self.tone = color
        self.v.request()

    def cancel(self):
        if self.preview:
            self.preview = None
            self.serial += 1
            self.notice("Aperçu annulé.")

    def _invalidate(self, message):
        self._clear()
        self.fail = True
        self.notice(message, RED)

    @staticmethod
    def block(g):
        return ((g - 1) // 512) * 512 + 1

    def tick(self, now):
        v = self.v
        if self.process is not v.process:
            self.reset()
        if self.preview and not self.ready():
            self.cancel()
        if self.sent and now - self.sent[1] >= 5:
            self.sent = None
            self._invalidate("Réponse manquante. Vérifie les groupes avant toute nouvelle création.")
        if not self.active():
            if self.revision is not None:
                self.revision = None
                self._clear()
            return
        if self.sent:
            return
        if not v.live or not v.data or v.data.revision < self.floor:
            self.cancel()
            return
        if self.revision != v.data.revision:
            old = self.revision
            self.revision = v.data.revision
            self._clear()
            if old is not None:
                self.notice("Spectacle modifié. Choisis de nouveau les appareils.", ORANGE)
        if self.waiting and now - self.waiting[-1] >= 3:
            self._invalidate("Lecture incomplète. Choisis Relire.")
        if self.waiting or self.fail or now < self.after:
            return
        if not self.done:
            what, at, tag = "SCENEGET", self.cursor, next(patch_bulk.TAGS)
            line = f"SCENEGET {tag} {at}"
        else:
            blocks = (
                self.block(self.start),
                self.block(min(65535, self.start + self.glen - 1)),
                self.block(self.first),
                self.block(min(65535, self.first + 511)),
            )
            at = next((n for n in blocks if n not in self.pages), None)
            if not at:
                return
            what, tag = "GROUPPAGE", next(TAGS)
            line = f"GROUPPAGE {at} {tag}"
        self.after = now + 0.04
        self.waiting = what, tag, at, now
        self.seen.append((what, tag))
        try:
            if not v.desk.poll_display(line):
                self._invalidate("Lecture non disponible. Choisis Relire.")
        except (OSError, ValueError):
            self._invalidate("Lecture interrompue.")

    def receive(self, line):
        if self.sent and (
            line.startswith(("OK CREATEGROUPS #", "ERR GROUPEDIT #", "ERR commande appliquée "))
        ):
            return self._receipt(line)
        if not (m := RETURN.match(line)):
            return False
        what, tag = m[2], int(m[4])
        if (what, tag) not in self.seen:
            return False
        if not self.waiting or self.waiting[:2] != (what, tag):
            return True
        at = self.waiting[2]
        self.waiting = None
        if not self.active() or self.v.process is not self.process:
            return True
        try:
            if (
                m[1] != "OK"
                or len(line) > 65536
                or not line.isascii()
                or not line.isprintable()
                or m[3] != (str(at) if what == "GROUPPAGE" else None)
            ):
                raise ValueError
            words = line[m.end() + 1 :].split(" ")
            other = version(words[-1])
            if other != self.revision:
                self.floor = max(self.floor, other)
                self._invalidate("Révision différente. Actualisation du spectacle…")
                return True
            if what == "SCENEGET":
                self.cursor, fixtures = read_fixtures(words, at, self.masks)
                self.rows.update((f.ident, f) for f in fixtures)
                if not self.cursor:
                    self.done = True
                    self._source(self.kind)
                    self.serial += 1
            else:
                self.pages[at] = read_groups(words, at)
                if self.auto and at == self.block(self.first):
                    free = next((n for n in range(at, min(65536, at + 512)) if n not in self.pages[at]), None)
                    self.auto = free is None and at + 512 <= 65535
                    self.first = free or (at + 512 if self.auto else 1)
                    self.start = ((self.first - 1) // self.glen) * self.glen + 1
            self.v.request()
        except (
            ValueError,
            IndexError,
            KeyError,
            OverflowError,
            TypeError,
            ArithmeticError,
            UnicodeError,
            struct.error,
        ):
            self._invalidate("Réponse du patch ou des groupes incohérente. Choisis Relire.")
        return True

    def _receipt(self, line):
        tag, _, plan = self.sent
        if self.v.process is not self.process or self.v.desk.proc is not self.process:
            return False
        ok = SAVED.fullmatch(line)
        failed = line.startswith(f"ERR GROUPEDIT #{tag} ")
        autosave = line.startswith("ERR commande appliquée ") and line.endswith(f" #{tag}")
        if not (ok and int(ok[1]) == tag or failed or autosave):
            return False
        self.sent = None
        self._clear()
        self.revision = None
        self.auto = False
        if ok and (int(ok[2]), ok[3], int(ok[4]), int(ok[5])) == (
            plan.first,
            plan.mode,
            len(plan.members),
            plan.revision + 1,
        ):
            self.floor = plan.revision + 1
            count = len(plan.members)
            text = (
                f"Groupe {plan.first} créé."
                if count == 1
                else f"Groupes {plan.first} à {plan.first+count-1} créés."
            )
            self.notice(text, GREEN)
        elif failed:
            self.notice(line.split(" ", 3)[-1][:165], RED)
        else:
            self.notice("Création à vérifier. Contrôle le spectacle et la sauvegarde.", RED)
        # Continue routing the authoritative write response to history,
        # saved-state tracking and the other windows.
        return False

    def _source(self, source):
        types = classify(self.rows.values(), source)
        self.types = types
        self.kind = source
        self.checked.clear()
        self.t0 = 0
        self._scope()

    def _scope(self):
        selected = set()
        for idx in self.checked:
            selected.update(self.types[idx][2])
        self.scope = tuple(
            sorted(
                selected,
                key=(lambda i: (self.rows[i].universe, self.rows[i].address, i)) if self.by_address else None,
            )
        )
        self.except_ids.clear()
        self.f0 = 0

    def ids(self):
        if not self.advanced or not self.except_ids:
            return self.scope
        return tuple(n for n in self.scope if n not in self.except_ids)

    def _size(self, i):
        block = self.pages.get(self.block(i))
        return block.get(i, 0) if block is not None else None

    def propose(self, mode):
        if not self.ready():
            raise ValueError("Attends la fin de la lecture.")
        ids = self.ids()
        members = split_groups(ids, mode)
        if not 1 <= self.first <= 65536 - len(members):
            raise ValueError("Dernier numéro de groupe supérieur à 65 535.")
        for ident in range(self.first, self.first + len(members)):
            size = self._size(ident)
            if size is None:
                raise ValueError("Lecture des groupes en cours.")
            if size:
                raise ValueError(f"Groupe {ident} occupé. Choisis une autre destination.")
        return Proposal(self.revision, self.first, mode, ids, members)

    def _choose(self, n):
        if not 1 <= n <= 65535:
            return
        self.auto = False
        self.first = n
        if not self.start <= n < self.start + self.glen:
            self.start = ((n - 1) // self.glen) * self.glen + 1

    def _pad(self, op):
        if op == "cancel":
            self.input = None
        elif op == "clear":
            self.input = ""
        elif op == "back":
            self.input = self.input[:-1]
        elif op == "enter":
            n = int(self.input or "0")
            if not 1 <= n <= 65535:
                self.notice("Numéro de groupe de 1 à 65 535 attendu.", RED)
                return
            self._choose(n)
            self.input = None
        elif len(op) == 1 and op in "0123456789":
            if len(self.input) < 5:
                self.input += op

    def _submit(self):
        old, self.preview = self.preview, None
        if not old:
            return
        try:
            if old != self.propose(old.mode):
                raise ValueError("Aperçu périmé. Relis les groupes.")
        except ValueError as exc:
            self.notice(str(exc), RED)
            return
        tag = next(TAGS)
        self.sent = (tag, time.monotonic(), old)
        self.waiting = None
        self.serial += 1
        self.notice("Création en cours…", YELLOW)
        try:
            self.v.send(old.command(tag))
        except (OSError, ValueError):
            self.sent = None
            self._invalidate("Création à vérifier. Aucune répétition automatique.")

    def _event(self, op):
        if not self.active() or self.sent:
            return
        if self.preview:
            if op == "apply":
                self._submit()
            elif op == "cancel":
                self.cancel()
            elif op in ("next", "prev"):
                if op == "prev":
                    self.offset = max(0, self.offset - self.height)
                elif self.offset + self.height < self.more:
                    self.offset += self.height
            return
        if op == "reload":
            self._clear()
            self.notice("Lecture du patch…")
            return
        if not self.ready():
            return
        self.message = ""
        if self.input is not None:
            self._pad(op.removeprefix("pad."))
            return
        if op == "advanced":
            self.advanced = not self.advanced
            self.except_ids.clear()
        elif op == "sheet":
            self.sheet = not self.sheet
            self.start = self.first
        elif op == "source":
            for n in range(1, len(SOURCES) + 1):
                index = (self.kind + n) % len(SOURCES)
                if index in (0, 3) or classify(self.rows.values(), index):
                    self._source(index)
                    break
        elif op == "order":
            self.by_address = not self.by_address
            previous = self.except_ids.copy()
            self._scope()
            self.except_ids = previous
        elif op in ("all", "none", "odd", "even", "invert") and self.advanced:
            if op == "all":
                self.except_ids.clear()
            elif op == "none":
                self.except_ids = set(self.scope)
            elif op == "invert":
                self.except_ids = set(self.scope) - self.except_ids
            else:
                self.except_ids = set(self.scope[int(op == "odd") :: 2])
        elif op == "pad":
            self.input = ""
        elif op in MODES:
            try:
                self.preview = self.propose(op)
                self.mode = op
                self.offset = 0
                self.height = self.more = 1
                self.notice("Aperçu   ·   Aucun remplacement   ·   Une annulation pour tout le lot", GREEN)
            except ValueError as exc:
                self.notice(str(exc), RED)
        elif op in ("types", "clear"):
            self.checked = set(range(len(self.types))) if op == "types" else set()
            self._scope()
        elif op in ("next", "prev", "first", "last"):
            delta = self.glen if op == "next" else -self.glen
            if op == "first":
                self.start = 1
            elif op == "last":
                self.start = ((65535 - 1) // self.glen) * self.glen + 1
            elif 1 <= self.start + delta <= 65535:
                self.start += delta
            elif op == "prev":
                self.start = 1
        elif op in ("tback", "tmore", "fback", "fmore"):
            use_types = op.startswith("t")
            total, n, at = (
                (len(self.types), self.tlen, self.t0) if use_types else (len(self.scope), self.flen, self.f0)
            )
            new = max(0, min(at + (-n if op.endswith("back") else n), ((max(1, total) - 1) // n) * n))
            if use_types:
                self.t0 = new
            else:
                self.f0 = new
        elif m := re.fullmatch(r"(type|fixture|slot)\.([0-9]{1,5})", op):
            what, number = m[1], int(m[2])
            if what == "type" and self.t0 <= number < min(self.t0 + self.tlen, len(self.types)):
                self.checked.symmetric_difference_update({number})
                self._scope()
            elif what == "fixture" and self.advanced and number in self.scope[self.f0 : self.f0 + self.flen]:
                self.except_ids.symmetric_difference_update({number})
            elif (
                what == "slot"
                and self.start <= number < self.start + self.glen
                and self._size(number) is not None
            ):
                self._choose(number)

    def key(self, event):
        code = event.keysym.lower()
        op = {
            "escape": "cancel",
            "return": "enter",
            "kp_enter": "enter",
            "backspace": "back",
            "prior": "prev",
            "next": "next",
            "delete": "clear",
        }.get(code, code.removeprefix("kp_"))
        if op == "cancel" and not self.preview and self.input is None:
            return None
        # A held key or OS key repeat can never publish an edit.
        if len(op) == 1 and op in "0123456789" and self.input is None and not self.preview:
            self._event("pad")
        if self.input is not None and (op in ("cancel", "enter", "back", "clear") or len(op) == 1):
            self._event("pad." + op)
        elif op in ("cancel", "next", "prev"):
            self._event(op)
        else:
            return "break"
        self.serial += 1
        self.v.request()
        return "break"

    def _key(self, op):
        return f"{PREFIX}{self.serial}:{op}"

    def action(self, key):
        if not key.startswith(PREFIX):
            return False
        raw, sep, op = key[len(PREFIX) :].partition(":")
        if sep and raw == str(self.serial):
            self._event(op)
            self.serial += 1
            self.v.request()
        return True

    def draw(self, p, box):
        x, y, r, b = box
        w, h = r - x, b - y
        p.box(*box, BLACK)
        p.region("blank", box)
        if w < 420 or h < 186:
            p.txt((x + r) / 2, (y + b) / 2, "Agrandis la fenêtre de création", SOFT, 13, width=w - 8)
            return
        s = min(p.scale, w / 870, h / 370)
        hh = max(24, round(40 * s))
        fh = max(28, round(50 * s))
        h0 = y + hh
        bt = b - fh
        tip = bt - max(18, round(30 * s))
        mid = tip - max(22, round(36 * s))
        active = self.ready()
        total = len(self.ids()) if self.done else 0
        p.bevel(x, y, r, h0 - 1, LIGHT)
        left = r
        controls = (
            ("reload", "Relire", False),
            ("sheet", "Sheet Style", self.sheet),
            ("advanced", "Advanced", self.advanced),
            ("order", "DMX Order" if self.by_address else "FID Order", not self.by_address),
        )
        for op, label, on in controls:
            ww = max(59, round((86 if op == "reload" else 115) * s))
            p.button((left - ww, y, left, h0), self._key(op), label, on, size=13, bg=HEAD, bold=True)
            left -= ww
        p.icon("grid", x + 16 * s, (y + h0) / 2, 16 * s, BLACK)
        p.txt(x + 32 * s, (y + h0) / 2, "Create Groups", BLACK, 15, "w", True, left - x - 38 * s)
        if self.preview:
            self._preview(p, (x, h0, r, tip), s)
        elif active:
            side = x + round(w * (0.27 if self.advanced else 0.42))
            center = x + round(w * 0.6) if self.advanced else side
            self._fixtures(p, (x, h0, side, mid), s, False)
            if self.advanced:
                self._fixtures(p, (side, h0, center, mid), s, True)
            self._destinations(p, (center, h0, r, mid), s)
            for col, a, z, current, n, amount in (
                ("t", x, side, self.t0, self.tlen, len(self.types)),
                ("f", side, center, self.f0, self.flen, len(self.scope)),
                ("g", center, r, self.start - 1, self.glen, 65535),
            ):
                if z <= a:
                    continue
                button = min((z - a) / 5, 46 * s)
                p.box(a + 1, mid, z - 1, tip, DARK)
                if col == "g":
                    for i, (op, label) in enumerate(
                        (("first", "«"), ("prev", "‹"), ("next", "›"), ("last", "»"))
                    ):
                        start = a + i * button if i < 2 else z - (4 - i) * button
                        p.button((start, mid, start + button, tip), self._key(op), label, size=16)
                    button *= 2
                else:
                    p.button((a, mid, a + button, tip), self._key(col + "back"), "‹", size=16)
                    p.button((z - button, mid, z, tip), self._key(col + "more"), "›", size=16)
                text = f"{current+1} – {min(current+n,amount)}" if amount else "—"
                p.txt((a + z) / 2, (mid + tip) / 2, text, SOFT, 12, width=z - a - 2 * button - 2)
        else:
            p.box(x, h0, r, tip, DARK)
            progress = "Chargement du patch"
            if self.sent:
                progress = "Création en cours…"
            elif self.fail:
                progress = "Lecture interrompue"
            elif self.done:
                progress = "Actualisation de la sélection…"
            p.txt((x + r) / 2, (h0 + tip) / 2, progress, YELLOW, 16, bold=True, width=w - 16)
            if not self.fail and not self.sent and not self.done:
                p.txt((x + r) / 2, (h0 + tip) / 2 + 25 * s, f"{len(self.rows)} FID", SOFT, 13)
        p.box(x, tip, r, bt, DARK)
        message = self.message or (
            f"{total} FID   ·   Groupe {self.first}   ·   Révision {self.revision}"
            if total
            else "Choisis un type à gauche, puis une case libre à droite."
        )
        p.txt(
            x + 9 * s,
            (tip + bt) / 2,
            message,
            self.tone if self.message else WHITE,
            13,
            "w",
            False,
            w - 18 * s,
        )
        if self.preview:
            self._buttons(
                p, (x, bt, r, b), (("cancel", "Annuler"), ("apply", "Confirmer la création")), ("apply",)
            )
        else:
            modes = tuple(
                (op, "Create Groups /" + label if w / p.scale >= 830 else "/" + label)
                for op, label in MODES.items()
            )
            self._buttons(p, (x, bt, r, b), modes, (), not (total and active))
        if self.input is not None and active:
            self._number(p, box, s)

    def _buttons(self, p, box, items, hot=(), off=False, size=13):
        x, y, r, b = box
        for i, (op, label) in enumerate(items):
            on = op in hot and not off
            p.button(
                (x + (r - x) * i / len(items), y, x + (r - x) * (i + 1) / len(items), b),
                self._key(op) if not off else "blank",
                label,
                on,
                DIM if off else None,
                bg=SELECT if on else KEY,
                size=size,
                edge=YELLOW if on else "",
                bold=on,
            )

    def _fixtures(self, p, box, s, detail):
        x, y, r, b = box
        h = max(23, round(38 * s))
        buttons = (
            (("all", "All"), ("none", "None"), ("odd", "Odd"), ("even", "Even"), ("invert", "Inv"))
            if detail
            else (("types", "All"), ("clear", "None"))
        )
        if detail:
            label = f"Fixtures   ·   {len(self.ids())}/{len(self.scope)}"
            p.box(x + 1, y, r - 1, y + h - 1, HEAD)
            p.txt((x + r) / 2, y + h / 2, label, WHITE, 14, bold=True, width=r - x - 6 * s)
        else:
            p.button(
                (x, y, r, y + h), self._key("source"), SOURCES[self.kind] + "  ▸", size=14, bg=HEAD, bold=True
            )
        self._buttons(p, (x, y + h, r, y + h * 2), buttons, size=12)
        y += h * 2
        count = max(1, int((b - y) / max(19, round(32 * s))))
        if detail:
            self.flen = count
        else:
            self.tlen = count
        at = self.f0 if detail else self.t0
        rows = self.scope if detail else self.types
        for j in range(count):
            i = at + j
            a = y + j * (b - y) / count
            z = y + (j + 1) * (b - y) / count
            bg = ROW if j % 2 else ALT
            if i >= len(rows):
                p.box(x + 1, a, r - 1, z - 1, FREE)
                continue
            if detail:
                f = self.rows[rows[i]]
                n = f.ident
                name = f.name or title(f)
                meta = f"{f.universe}.{f.address:03}"
                action = f"fixture.{n}"
                chosen = n not in self.except_ids
            else:
                name, extra, group = rows[i]
                n = i + 1
                meta = str(len(group))
                action = f"type.{i}"
                chosen = i in self.checked
            p.box(x + 1, a, r - 1, z - 1, MARK if chosen else bg)
            if chosen:
                p.box(x + 1, a, x + 4 * s, z - 1, YELLOW)
            left = min(64 * s, (r - x) * 0.23)
            right = min((96 if detail else 58) * s, (r - x) * (0.32 if detail else 0.22))
            p.txt(
                x + left / 2,
                (a + z) / 2,
                str(n),
                YELLOW if chosen else SOFT,
                12,
                "center",
                True,
                left - 6 * s,
            )
            p.txt(x + left, (a + z) / 2, name, WHITE, 13, "w", True, r - x - left - right - 5 * s)
            p.txt(r - 8 * s, (a + z) / 2, meta, CYAN if detail else WHITE, 12, "e", False, right - 6 * s)
            p.region(self._key(action), (x + 1, a, r - 1, z - 1), name if detail else extra)

    def _destinations(self, p, box, s):
        x, y, r, b = box
        h = max(23, round(38 * s))
        split = r - min((r - x) * 0.5, 148 * s)
        p.box(x + 1, y, split, y + h - 1, HEAD)
        p.txt(x + 10 * s, y + h / 2, "Groups", WHITE, 14, "w", True, split - x - 15 * s)
        p.button(
            (split, y, r, y + h), self._key("pad"), f"At  {self.first}", True, size=14, bg=SELECT, bold=True
        )
        y += h
        cols = 1 if self.sheet else max(2, min(7, int((r - x) / max(66, 94 * s))))
        rows = max(1, int((b - y) / max(22 if self.sheet else 42, (30 if self.sheet else 67) * s)))
        self.glen = cols * rows
        for j in range(self.glen):
            ident = self.start + j
            row, col = divmod(j, cols)
            l = x + col * (r - x) / cols
            rr = x + (col + 1) * (r - x) / cols
            a = y + row * (b - y) / rows
            z = y + (row + 1) * (b - y) / rows
            if ident > 65535:
                p.box(l, a, rr - 1, z - 1, BLACK)
                continue
            size = self._size(ident)
            chosen = ident == self.first
            border = RED if size and chosen else YELLOW if chosen else ""
            p.bevel(l + 1, a + 1, rr - 1, z - 1, SELECT if chosen else KEY if size else FREE, 4, border)
            color = border or (WHITE if size else DIM)
            label = f"Group {ident}" if size else "…" if size is None else ""
            if self.sheet:
                p.txt(l + 8 * s, (a + z) / 2, ident, color, 13, "w", True, (rr - l) * 0.25)
                p.txt(
                    l + (rr - l) * 0.32,
                    (a + z) / 2,
                    label or "Libre",
                    color,
                    13,
                    "w",
                    bool(size),
                    (rr - l) * 0.40,
                )
                p.txt(
                    rr - 9 * s,
                    (a + z) / 2,
                    f"{size} F" if size else "—",
                    SOFT,
                    12,
                    "e",
                    False,
                    (rr - l) * 0.22,
                )
            else:
                p.txt(l + 6 * s, a + 10 * s, str(ident), color, 12, "w", chosen, rr - l - 12 * s)
                if label:
                    p.txt((l + rr) / 2, (a + z) / 2, label, color, 13, bold=bool(size), width=rr - l - 6 * s)
                if size:
                    p.txt((l + rr) / 2, z - 11 * s, f"{size} F", SOFT, 11, width=rr - l - 6 * s)
            if size is not None:
                p.region(
                    self._key(f"slot.{ident}"),
                    (l + 1, a + 1, rr - 1, z - 1),
                    f"Groupe {ident}   ·   {size} FID",
                )

    def _preview(self, p, box, s):
        x, y, r, b = box
        plan = self.preview
        total = len(plan.members)
        hh = max(24, round(39 * s))
        p.box(x + 1, y, r - 1, y + hh - 1, HEAD)
        start = y
        y += hh
        left = x + min((r - x) * 0.22, 150 * s)
        right = r - min((r - x) * 0.2, 100 * s)
        # Fit complete identifiers, including FID 65535. No ellipsis can
        # silently hide the tail of a group in the approval view.
        font = p.face(13, False, True)
        cell = max(1, font.measure("65535   "))
        cap = max(1, int((right - left - 10 * s - font.measure("FID   ")) / cell))
        lines = []
        for index, ids in enumerate(plan.members):
            for offset in range(0, len(ids), cap):
                lines.append((plan.first + index, offset + 1, ids[offset : offset + cap], len(ids)))
        self.more = len(lines)
        self.height = max(1, int((b - y) / max(21, 32 * s)))
        self.offset = max(0, min(self.offset, self.more - 1))
        end = min(self.more, self.offset + self.height)
        title = f"/{MODES[plan.mode]}     {len(plan.ids)} FID   →   {total} groupe{'s' if total>1 else ''}"
        p.txt(x + 12 * s, (start + y) / 2, title, WHITE, 15, "w", True, r - x - 236 * s)
        p.txt(
            r - 124 * s,
            (start + y) / 2,
            f"{self.offset+1} – {end} / {self.more}",
            WHITE,
            12,
            "e",
            False,
            101 * s,
        )
        for i, (op, symbol) in enumerate((("prev", "‹"), ("next", "›"))):
            p.button((r - (2 - i) * 58 * s, start, r - (1 - i) * 58 * s, y), self._key(op), symbol, size=16)
        for j in range(self.height):
            a = y + j * (b - y) / self.height
            z = y + (j + 1) * (b - y) / self.height
            idx = self.offset + j
            if idx >= end:
                p.box(x + 1, a, r - 1, z - 1, FREE)
                continue
            group, num, members, count = lines[idx]
            p.box(x + 1, a, r - 1, z - 1, MARK if j % 2 == 0 else ALT)
            p.txt(x + 9 * s, (a + z) / 2, f"Group {group}", YELLOW, 13, "w", True, left - x - 12 * s)
            p.txt(
                left,
                (a + z) / 2,
                "FID   " + "   ".join(map(str, members)),
                WHITE,
                13,
                "w",
                False,
                right - left - 8 * s,
                True,
            )
            info = f"{count} F" if count <= cap else f"{num+len(members)-1}/{count}"
            p.txt(r - 10 * s, (a + z) / 2, info, CYAN, 13, "e", True, r - right - 12 * s)

    def _number(self, p, box, s):
        x, y, r, b = box
        p.region(self._key("pad.cancel"), box)
        w = min(r - x - 8, max(240, 355 * s))
        h = min(b - y - 8, max(232, 350 * s))
        l = (r + x - w) / 2
        a = (y + b - h) / 2
        step = h / 6
        p.box(l - 5, a - 4, l + w + 5, a + h + 4, BLACK, BAR)
        p.box(l, a, l + w, a + step, HEAD)
        p.region("blank", (l, a, l + w, a + h))
        p.txt(l + 10 * s, a + step / 2, "At Group", WHITE, 14, "w", True, w * 0.5 - 14 * s)
        p.txt(
            l + w - 12 * s,
            a + step / 2,
            self.input or "1 – 65535",
            YELLOW if self.input else SOFT,
            16,
            "e",
            True,
            w * 0.49,
        )
        for i, keys in enumerate(("789", "456", "123", ("clear", "0", "back"))):
            labels = {"clear": "Clear", "back": "⌫"}
            self._buttons(
                p,
                (l, a + (i + 1) * step, l + w, a + (i + 2) * step),
                tuple(("pad." + k, labels.get(k, k)) for k in keys),
                size=17,
            )
        self._buttons(
            p,
            (l, a + step * 5, l + w, a + h),
            (("pad.cancel", "Esc"), ("pad.enter", "Please")),
            ("pad.enter",),
        )
