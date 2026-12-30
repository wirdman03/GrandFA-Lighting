"""Feuille Patch en lecture seule. L’univers et le FID restent propres au panneau.

Repères fonctionnels du menu et de la notation d’adresse
https://help.malighting.com/grandMA3/2.5/HTML/patch.html
https://help.malighting.com/grandMA3/2.5/HTML/keyword_patch.html
"""

from collections import deque
import math
import re
from time import monotonic
from typing import NamedTuple

if __package__:
    from . import patchbay, patch_bulk, sceneio
    from .surface_fixture_types import FixtureTypes
    from .surface_paint import BLACK, DARK, WHITE, SOFT, DIM, YELLOW, CYAN, ORANGE, KEY, BAR, SELECT
else:
    import patchbay, patch_bulk, sceneio
    from surface_fixture_types import FixtureTypes
    from surface_paint import BLACK, DARK, WHITE, SOFT, DIM, YELLOW, CYAN, ORANGE, KEY, BAR, SELECT


PREFIX, VIEW, LOOKUP = "patch:", "PATCHVIEW", "SCENEGET"
TIMEOUT, PERIOD = 1.6, 0.18
MAX = 2**64 - 1
READ = re.compile(r"PATCHVIEW ([1-9][0-9]{0,4}) ([1-9][0-9]{0,19}) REV")
FIND = re.compile(r"SCENEGET ([1-9][0-9]{0,19}) (0|[1-9][0-9]{0,4})")
ANSWER = re.compile(r"(?:OK|ERR) (PATCHVIEW|SCENEGET)(?: ([1-9][0-9]{0,4}))? #([1-9][0-9]{0,19})(?= |$)")
REV = re.compile(r"revision=(0|[1-9][0-9]{0,19})")
ITEM = re.compile(r"[1-9][0-9]{0,4}@[1-9][0-9]{0,2}@[A-Z0-9,+=]{1,1024}(?:@(?:[0-9A-F]{2}){1,80})?")
COLUMNS = {key: i for i, (key, _, _) in enumerate(patchbay.COLUMNS)}
INPUTS = {"fid": ("FID", 65535), "dmx": ("DMX", 512), "universe": ("Univers", 32768)}
CAP, CHIP, RULE, SURFACE = "#9999a4", "#696972", "#232329", "#101014"
PATCHED, FINE, RESERVED = "#345f7b", "#574973", "#73572d"


def valid_query(query):
    """Only the revision-bearing patch and a tagged search after a FID."""
    if type(query) is not str:
        return False
    if match := READ.fullmatch(query):
        return int(match[1]) <= 32768 and int(match[2]) <= MAX
    if match := FIND.fullmatch(query):
        return int(match[1]) <= MAX and int(match[2]) < 65535
    return False


class _Read(NamedTuple):
    kind: str
    tag: int
    sent: float
    key: tuple
    fid: int | None
    labels: tuple = ()


def _library_page(words, targets):
    """Once find_fixture has checked the cursor and order, join a whole page or none."""
    expected = {row.ident: row for row in targets}
    result = {}
    for item in words[1:-1]:
        spec, metadata, _ = item.split("!")
        ident = int(spec.partition(":")[0])
        row = expected.get(ident)
        if row is None:
            continue  # Another universe or a fixture outside the painted rows.
        name, maker, model, mode = sceneio.library_fields(metadata)
        if spec != ":".join(row.parts(False)) or name != row.name:
            raise ValueError
        result[ident] = (maker, model, mode)
    # A zero cursor ends the entire patch. A nonzero cursor includes that FID.
    end = int(words[0].removeprefix("next=")) or 65535
    if any(fid <= end and fid not in result for fid in expected):
        raise ValueError
    return result


def _parse(line, match, request):
    limit = 98304 if request.kind == VIEW else 65536
    if request.labels:
        limit = 48000  # SCENEGET bounds the complete envelope of every L1 page.
    if (
        not line.startswith("OK ")
        or len(line) > limit
        or not line.isascii()
        or not line.isprintable()
    ):
        raise ValueError
    words = line[match.end() + 1 :].split(" ")
    last = REV.fullmatch(words[-1])
    if not last or int(last[1]) > MAX:
        raise ValueError
    if request.kind == LOOKUP:
        if match[2] or not request.fid:
            raise ValueError
        value = patchbay.find_fixture(words, request.fid)
        if request.labels and int(last[1]) == request.key[1]:
            value = _library_page(words, request.labels)
    else:
        universe = request.key[2]
        items = words[:-1]
        if match[2] != str(universe) or len(items) > 512 or not all(map(ITEM.fullmatch, items)):
            raise ValueError
        value = tuple(patchbay.read_view(universe, items))
    return int(last[1]), value


class PatchSheet:
    """One checked universe and at most one pending operation for all Patch panes."""

    def __init__(self, v):
        self.v = v
        self.serial = 0
        self.tickets = deque(maxlen=40)
        self.types = FixtureTypes(self)
        self.reset()

    @property
    def universe(self):
        return self.fixed if self.fixed is not None else self.v.universe

    def reset(self):
        self.process = self.v.process
        self.fixed = self.key = None
        self.floor = self.after = 0
        self.full = self.map = self.reverse = False
        self.in_types = False
        self.order = "address"
        self._clear()

    def _clear(self):
        self.serial += 1
        self.types.reset()
        self.pending = self.expected = self.lookup = None
        self.rows = self.selected = self.slot = None
        self.values, self.slots = {}, {}
        self.labels, self._painted = {}, {}
        self._unavailable = set()
        self.visible = ()
        self._page = (0,1,0)
        self.start = self.address = self.attempts = 0
        self.error = self.note = self.edit = self.digits = ""

    def _context(self):
        v = self.v
        modal = getattr(v, "modal", None)
        if (
            not v.active
            or v.keys
            or v.guard.active
            or modal not in (None, "patch")
            or (modal is None and not v.screen.uses("patch"))
            or not v.live
            or v.data is None
            or v.universe != v.data.universe
            or v.data.revision < self.floor
            or v.process is None
            or v.process is not v.desk.proc
            or v.desk.closing
            or v.desk.lost
        ):
            return None
        try:
            if v.process.poll() is not None:
                return None
        except (OSError, RuntimeError, ValueError):
            return None
        return id(v.process), v.data.revision, self.universe, modal

    def _sync(self):
        if self.process is not self.v.process:
            self.reset()
        if getattr(self.v, "modal", None) != "patch":
            self.in_types = False
        key = self._context()
        if key != self.key:
            self._clear()
            self.key = key
            self.v.request()
        return key

    def open_types(self, fixture=None):
        if getattr(self.v, "modal", None) != "patch":
            return
        self._sync()
        if fixture is not None and (not self.rows or fixture not in self.rows):
            return
        if self.pending:
            self.pending = None
            self.attempts = self.after = 0
        self.lookup = None
        self.edit = self.digits = ""
        self.serial += 1
        self.in_types = True
        self.types.open(fixture)
        self.v.request()

    def refresh_types(self, model=None):
        self.types.refresh(model)

    def close_types(self, fixture=None):
        self.types.leave()
        self.serial += 1
        self.in_types = False
        if fixture is not None:
            self.map = False
            self._pin(fixture.universe)
            if self.rows is None:
                self.expected = fixture
            elif fixture in self.rows:
                self._choose(fixture)
        self.v.request()

    def back(self):
        if getattr(self.v, "modal", None) != "patch":
            return False
        if self.in_types:
            if self.types.detail:
                self.types.invoke("back")
            else:
                self.close_types()
        elif self.edit:
            self.action("patch:key:cancel")
        elif self.lookup:
            self.action("patch:cancel")
        else:
            return False
        return True

    def keyboard(self, keysym):
        if getattr(self.v, "modal", None) != "patch":
            return False
        if keysym == "Escape":
            return self.back()
        if self.in_types:
            return self.types.keyboard(keysym)
        if (keysym == "Delete" and self.selected and not self.edit and not self.lookup
                and self.rows and not self.error and self.key == self._context()):
            return self.action(self._key("delete", self.selected.ident))
        if self.edit:
            op = {"BackSpace": "erase", "Delete": "clear", "Return": "enter", "KP_Enter": "enter"}.get(keysym)
            if op or re.fullmatch(r"(?:KP_)?[0-9]", keysym):
                return self.action("patch:key:" + (op or keysym[-1]))
        if not self.edit and not self.lookup and not self.error and self.rows is not None and self.key==self._context():
            if keysym in ("Up","Down","Home","End","Prior","Next"):
                return self._navigate(keysym)
            if keysym in ("Return","KP_Enter") and self.selected and not self.map:
                return self.action(self._key("mode",self.selected.ident))
        return False

    def _navigate(self, key):
        if self.map:
            total = 512
            current = self.slot-1 if self.slot else None
        else:
            total = len(self.visible)
            current = self.visible.index(self.selected) if self.selected else None
        if not total:
            return False
        first, count, _ = self._page
        if current is None:
            current = min(first+count-1,total-1) if key=="Up" else first
            move = 0
        else:
            move = -1 if key=="Up" else 1
        target = {"Home":0, "End":total-1, "Prior":current-count, "Next":current+count}.get(key,current+move)
        target = max(0,min(total-1,target))
        self._leave_page()
        if self.map:
            self._select_slot(target+1)
        else:
            self._choose(self.visible[target])
        self.v.request()
        return True

    def wheel(self, reverse, horizontal=False):
        if getattr(self.v, "modal", None) != "patch":
            return False
        if self.in_types:
            self.types.wheel(reverse,horizontal)
            return True
        if (self.edit or self.lookup or horizontal or self.error or self.rows is None
                or self.key!=self._context()):
            return False
        first, count, total = self._page
        if total <= count:
            return False
        new = first+(-count if reverse else count)
        if 0<=new<total:
            return self.action(self._key("block" if self.map else "page",new))
        return True

    def _leave_page(self):
        self._painted.clear()
        if self.pending and self.pending.labels:
            self.pending = None

    def _fail(self, now, request):
        self.pending = None
        if request.labels:
            # Optional details must never lock the patch or start a retry loop.
            self._unavailable.update(row.ident for row in request.labels)
            self.v.request()
            return
        self.error = "Lecture indisponible" if self.attempts < 2 else "Relire le patch"
        self.after = now + 0.8
        self.v.request()

    def tick(self, now):
        if not self._sync():
            return
        if self.in_types:
            self.types.tick(now, TIMEOUT)
            return
        if self.pending:
            if not 0 <= now - self.pending.sent < TIMEOUT:
                self._fail(now, self.pending)
            return
        if self.attempts >= 2 or now < self.after:
            return
        targets = ()
        fid = self.lookup
        if self.rows is None:
            kind, tag = VIEW, next(patchbay.REQUESTS)
            command = f"PATCHVIEW {self.universe} {tag} REV"
        else:
            if fid is None:
                if self.edit or self.map or not self._painted:
                    return
                wanted = self._painted.keys() - self.labels.keys() - self._unavailable
                if not wanted:
                    return
                targets = tuple(self._painted[i] for i in sorted(wanted))
                fid = targets[0].ident
            kind, tag = LOOKUP, next(patch_bulk.TAGS)
            command = f"SCENEGET {tag} {fid-1}"
        if not targets:
            self.attempts += 1
        self.after = now + PERIOD
        request = _Read(kind, tag, now, self.key, fid, targets)
        if not valid_query(command):
            self._fail(now, request)
            return
        self.pending = request
        self.tickets.append((kind, str(tag)))
        try:
            if not self.v.desk.poll_display(command):
                self._fail(now, request)
        except (OSError, RuntimeError, ValueError):
            self._fail(now, request)

    def _value(self, row, key):
        if key in ("type", "mode"):
            fields = self.labels.get(row.ident)
            if fields and fields[1]:
                return fields[1] if key == "type" else fields[2]
            if row.name and fields is None and row.ident not in self._unavailable and not self.map:
                return "…"
            return "—" if key == "type" else row.mode
        return self.values[row.ident][COLUMNS[key]]

    def _description(self, row):
        fields = self.labels.get(row.ident)
        if fields and fields[1]:
            return " · ".join(fields)
        if row.ident in self._unavailable:
            return row.mode + " · Fiche indisponible"
        return self._value(row, "mode")

    def _sort(self):
        def primary(row):
            part = row.start if self.order == "address" else self._value(row, self.order)
            return part, row.start

        self.visible = tuple(sorted(self.rows, key=primary, reverse=self.reverse))
        self.start = self.visible.index(self.selected) if self.selected else 0

    def _choose(self, row, address=None):
        self.selected = row
        self.slot = address if address else (row.start if row else None)
        if self.slot:
            self.address = self.slot - 1
        if row:
            self.start = self.visible.index(row)
        self.note = ""

    def _accept(self, rows):
        if self.expected and self.expected not in rows:
            raise ValueError
        self.rows = rows
        self.slots = patchbay.slots(rows, self.universe)
        self.values = {f.ident: patchbay.row_values(f) for f in rows}
        self._sort()
        if self.expected:
            self._choose(self.expected)
            self.expected = None

    def _located(self, fixture):
        fid = self.lookup
        if fixture is None:
            self.lookup = None
            self.note = f"FID {fid} absent"
        elif fixture.universe == self.universe:
            # Local rows were complete at this revision. A new FID cannot appear here.
            raise ValueError
        else:
            self.fixed = fixture.universe
            self._sync()
            self.expected = fixture

    def receive(self, line):
        if type(line) is not str or not (match := ANSWER.match(line)):
            return False
        if self.types.receive(line, match, monotonic(), TIMEOUT):
            return True
        token = match[1], match[3]
        if token not in self.tickets:
            return False
        req = self.pending
        if not req or token != (req.kind, str(req.tag)):
            return True
        if req.kind == VIEW and match[2] and int(match[2]) != req.key[2]:
            return False
        self.pending = None
        if self._sync() != req.key or self.lookup != (None if req.labels else req.fid):
            return True
        now = monotonic()
        try:
            if not 0 <= now - req.sent < TIMEOUT:
                raise ValueError
            rev, value = _parse(line, match, req)
            if rev < self.key[1]:
                raise ValueError
            if rev > self.key[1]:
                self.floor = rev
                self._sync()
                return True
            if req.kind == VIEW:
                self._accept(value)
            elif req.labels:
                self.labels.update((i, fields) for i, fields in value.items() if i in self._painted)
            else:
                self._located(value)
        except ValueError:
            self._fail(now, req)
            return True
        self.floor = rev
        self.attempts = 0
        self.error = ""
        self.v.request()
        return True

    def _pin(self, universe):
        if universe is None or 1 <= universe <= 32768:
            self.fixed = universe
            self._sync()

    def _key(self, op, value):
        return f"{PREFIX}{op}:{self.serial}:{value}"

    def _select_slot(self, slot):
        self._choose(self.slots.get(slot, (None, None))[0], slot)

    def _search(self, op):
        if op in INPUTS:
            self.edit, self.digits = op, ""
        elif op == "cancel":
            self.edit = self.digits = ""
        elif op == "erase":
            self.digits = self.digits[:-1]
        elif op == "clear":
            self.digits = ""
        elif op == "enter" and self.digits and 0 < int(self.digits) <= INPUTS[self.edit][1]:
            mode, value = self.edit, int(self.digits)
            self.edit = self.digits = ""
            if mode == "universe":
                self._pin(value)
            elif mode == "dmx":
                self.map = True
                self._select_slot(value)
            else:
                row = next((f for f in self.rows if f.ident == value), None)
                self._choose(row)
                if not row:
                    self.lookup = value
        elif len(op) == 1 and op in "0123456789" and len(self.digits) < len(str(INPUTS[self.edit][1])):
            self.digits = str(int(self.digits + op))

    def _target(self, op, value):
        current = self.selected.ident if self.selected else 0
        if op == "setup" and value == current and not self.error:
            self.v.open_patch(self.universe, current or None)
        elif (op in ("delete", "replace") and value == current and current and not self.error
              and getattr(self.v, "modal", None) == "patch" and self.selected in self.rows):
            self.v.open_patch_mode(self.universe, value, delete=op=="delete")
        elif (op in ("prevrow","nextrow") and getattr(self.v,"modal",None)=="patch"
              and not self.map and value==current and not self.error):
            self._navigate("Up" if op=="prevrow" else "Down")
        elif op == "mode" and not self.map and getattr(self.v, "modal", None) == "patch":
            row = next((f for f in self.rows if f.ident == value), None)
            if row:
                self._choose(row)
                self.open_types(row)
        elif op == "row" and not self.map:
            row = next((f for f in self.rows if f.ident == value), None)
            if row:
                self._choose(row if current != value else None)
        elif op == "slot" and self.map and 1 <= value <= 512:
            self._select_slot(value)
        elif op == "page" and not self.map and value < len(self.rows):
            self._leave_page()
            self.start = value
            self._choose(None)
        elif op == "block" and self.map and value < 512:
            self.address = value
            self._choose(None)

    def action(self, key):
        if not isinstance(key, str) or not key.startswith(PREFIX):
            return False
        if not self._sync():
            return True
        op = key[len(PREFIX) :]
        if getattr(self.v, "modal", None) == "patch" and op.startswith("nav:"):
            if op == "nav:types" and not self.in_types:
                self.open_types()
            elif op in ("nav:patch","nav:universes"):
                if self.in_types:
                    self.close_types()
                if self.lookup:
                    self.lookup = self.pending = None
                    self.error = ""
                    self.attempts = self.after = 0
                self._leave_page()
                self.edit = self.digits = ""
                self.map = op == "nav:universes"
                self._page = (0,1,0)
                self.v.request()
            elif op in ("nav:gdtf","nav:rdm","nav:stage","nav:calibration"):
                self.v.blur()
                if op=="nav:rdm":
                    self.v.desk.open_rdm(universe=self.universe)
                elif op=="nav:stage":
                    self.v.desk.open_scene()
                elif op=="nav:calibration":
                    self.v.desk.open_calibration()
                else:
                    self.v.desk.open_gdtf()
            return True
        if self.in_types:
            return self.types.action(key)
        if self.edit:
            if op.startswith("key:"):
                self._search(op[4:])
        elif op == "lower":
            self._pin(self.universe - 1)
        elif op == "higher":
            self._pin(self.universe + 1)
        elif op == "link":
            self._pin(None if self.fixed is not None else self.v.universe)
        elif op == "read" and self.error and not self.pending:
            self.error = ""
            self.attempts = self.after = 0
        elif self.lookup:
            if op == "cancel":
                self.lookup = self.pending = None
                self.error = ""
                self.attempts = 0
        elif self.rows is None:
            return True
        elif op == "columns":
            self.map = False
            self.full = not self.full
        elif op == "map":
            self._leave_page()
            self.map = not self.map
        elif op in ("universe", "find"):
            self._leave_page()
            self._search("fid" if op == "find" else "universe")
        elif op.startswith("sort:") and (op[5:] in COLUMNS or op[5:] == "type") and not self.map:
            self._leave_page()
            self.reverse = self.order == op[5:] and not self.reverse
            self.order = op[5:]
            self._sort()
        elif match := re.fullmatch(r"(row|mode|slot|page|block|setup|delete|replace|nextrow|prevrow):([1-9][0-9]{0,19}):(0|[1-9][0-9]{0,4})", op):
            if int(match[2]) == self.serial:
                self._target(match[1], int(match[3]))
        else:
            return False
        self.v.request()
        return True

    def _pad(self, p, box):
        a, t, c, d = box
        w, h = min(474, c - a), min(310, d - t)
        x, y = (a + c - w) / 2, (t + d - h) / 2
        r, b = x + w, y + h
        unit = min(17, max(10, min(h * 0.073, w / 20))) / p.scale
        line = max(22, h * 0.175)
        p.bevel(x, y, r, b, RULE, 5, CHIP)
        for i, (name, (title, _)) in enumerate(INPUTS.items()):
            p.button(
                (x + i * w / 4, y, x + (i + 1) * w / 4, y + line),
                PREFIX + "key:" + name,
                title,
                self.edit == name,
                size=unit,
                tip="Rechercher par " + title,
            )
        p.button((r - w / 4, y, r, y + line), PREFIX + "key:cancel", "×", size=unit * 1.28, tip="Annuler")
        value, high = int(self.digits or 0), INPUTS[self.edit][1]
        enabled = 1 <= value <= high
        prompt = {
            "fid": "FID · Tous les univers",
            "universe": "Univers local",
            "dmx": f"Adresse · U{self.universe}",
        }[self.edit]
        if not enabled and self.digits:
            prompt = f"Choisir de 1 à {high}"
        p.box(x + 2, y + line + 1, r - 2, y + 2 * line - 1, BLACK)
        p.txt(x + 8, y + 1.5 * line, prompt, SOFT, unit, "w", width=w * 0.68)
        p.txt(
            r - 10, y + 1.5 * line, self.digits or "—", YELLOW if enabled else ORANGE, unit * 1.25, "e", True
        )
        t = y + 2 * line
        dx, dy = w / 5, (b - t) / 3
        for i, token in enumerate(("7", "8", "9", "erase", "4", "5", "6", "clear", "1", "2", "3", "0")):
            row, col = divmod(i, 4)
            label = {"clear": "C", "erase": "⌫"}.get(token, token)
            tip = {"clear": "Effacer la saisie", "erase": "Retirer le dernier chiffre"}.get(token, label)
            area = (x + col * dx, t + row * dy, x + (col + 1) * dx, t + (row + 1) * dy)
            p.button(area, PREFIX + "key:" + token, label, size=unit * 1.25, tip=tip, bg=BAR)
        p.button(
            (r - dx, t, r, b),
            PREFIX + "key:enter" if enabled else "",
            "OK",
            enabled,
            fg=YELLOW if enabled else DIM,
            size=unit * 1.15,
            bold=True,
            tip="Afficher la cible sans modifier le patch",
        )

    def _bar(self, p, box, active):
        x, y, r, b = box
        w, h = r - x, b - y
        small = w < 418
        size = (10 if small else 12 if w < 710 else 14) / p.scale
        ready = active and self.rows is not None and not self.lookup
        ident = self.selected.ident if self.selected else 0
        p.box(*box, CAP)
        buttons = (
            (
                self._key("setup", ident),
                "Edit",
                "Edit Patch",
                32,
                81,
                False,
                "Ouvrir la fenêtre Patch sur cette cible",
            ),
            (
                PREFIX + "find",
                "FID",
                "Find FID",
                26,
                72,
                False,
                "Rechercher un FID, une adresse ou un univers",
            ),
            (
                PREFIX + "map",
                "DMX",
                "DMX Map",
                33,
                77,
                self.map,
                "Carte des canaux affectés, fins et réservés",
            ),
            (
                PREFIX + "columns",
                "Col",
                "Columns",
                27,
                88,
                self.full and not self.map,
                "Colonnes réduites ou complètes",
            ),
        )
        for key, short, title, narrow, wide, lit, tip in buttons:
            width = narrow if small else wide - 16 if w < 555 else wide
            a = r - width
            if h >= 35 and w >= 555 and key == PREFIX + "columns":
                p.box(a, y, r - 1, b, SELECT if lit else CHIP)
                p.txt((a + r) / 2, y + h * 0.27, title, SOFT, 10 / p.scale)
                p.txt(
                    (a + r) / 2,
                    y + h * 0.71,
                    "Full" if self.full else "Condensed",
                    YELLOW if lit else WHITE,
                    12 / p.scale,
                    bold=True,
                )
                if ready:
                    p.region(key, (a, y, r, b), tip)
            else:
                label = short if small or p.face(size).measure(title) > width - 7 else title
                p.button(
                    (a, y, r, b),
                    key if ready else "",
                    label,
                    lit,
                    fg=None if ready else DIM,
                    tip=tip,
                    size=size,
                )
            r = a
        step, field = (18, 47) if small else (27, 67) if w < 555 else (34, 88)
        a = r - 2 * step - field
        for op, l, glyph, on in (
            ("lower", a, "‹", self.universe > 1),
            ("higher", r - step, "›", self.universe < 32768),
        ):
            p.button(
                (l, y, l + step, b),
                PREFIX + op if active and on else "",
                glyph,
                size=size * 1.35,
                fg=WHITE if on else DIM,
                tip="Changer l’univers de cette feuille",
            )
        p.button(
            (a + step, y, r - step, b),
            PREFIX + "universe" if ready else "",
            f"U{self.universe}",
            self.fixed is not None,
            size=size,
            tip="Saisir un univers sans déplacer le pupitre",
        )
        p.box(x + 1, y + 2, x + 4, b - 2, YELLOW if self.fixed is None else BLACK)
        start = x + 6
        if a - x >= 106:
            p.icon("grid", x + 18, (y + b) / 2, min(21, h * 0.6), BLACK)
            start += 25
        title = "Patch"
        if ready:
            summary = title + f"   ·   {len(self.rows)} FID   ·   {512-len(self.slots)} libres"
            if p.face(size, True).measure(summary) <= a - start - 6:
                title = summary
        p.txt(start, (y + b) / 2, title, BLACK, size, "w", True, width=a - start - 2)
        if active:
            p.region(
                PREFIX + "link",
                (x, y, a, b),
                "Suivre l’univers du pupitre" if self.fixed else "Fixer cet univers",
            )

    def _columns(self, width):
        if width >= 324 and (getattr(self.v, "modal", None) == "patch" or any(f.name for f in self.rows or ())):
            core = (("id", 55), ("name", 133))
            if getattr(self.v, "modal", None) == "patch" and width < 680:
                # Preserve the route to mode selection with the left rail open.
                if width >= 500:
                    core += (("type", 151),)
                core += (("mode", 115),)
            elif width >= (543 if self.full else 680):
                core += (("type", 184), ("mode", 132))
            core += (("address", 108), ("span", 54))
            if self.full:
                for minimum, key, weight in (
                    (727, "dim", 77), (787, "bits", 55), (853, "holes", 67), (1046, "attrs", 193)
                ):
                    if width >= minimum:
                        core += ((key, weight),)
            return core
        if not self.full:
            return (("id", 46), ("mode", 69), ("address", 82), ("span", 42))
        if width < 454:
            return (("id", 44), ("address", 71), ("dim", 53), ("bits", 35), ("holes", 36))
        return tuple((key, weight) for key, _, weight in patchbay.COLUMNS if key != "name" and (key != "attrs" or width >= 706))

    def _table(self, p, box):
        x, y, r, b = box
        w, h = r - x, b - y
        size = (10 if w < 350 else 12 if w < 620 else 14) / p.scale
        head = y + min(33, max(21, h * 0.11))
        count = max(1, int((b - head) / min(31, max(20, w * 0.031))))
        dy = (b - head) / count
        first = self.start // count * count
        columns = self._columns(w)
        page = self.visible[first:first + count]
        self._painted.update((row.ident, row) for row in page if row.name)
        library = any(key == "type" for key, _ in columns)
        touch_mode = getattr(self.v, "modal", None) == "patch"
        total = sum(n for _, n in columns)
        fields = []
        a = x
        for key, n in columns:
            end = a + w * n / total
            fields.append((a, end, key))
            chosen = key == self.order
            p.box(a, y, end - 1, head - 1, SELECT if chosen else BAR)
            if key == "type":
                caption, short = "Fixture Type", "Type"
            elif key == "mode" and library:
                caption = short = "Mode"
            else:
                column = COLUMNS[key]
                caption = patchbay.COLUMNS[column][1]
                short = ("FID", "Patch", "Mode", "Can.", "Dim", "16b", "Rés.", "Attr.", "Name")[column]
            tip = "Trier par " + caption
            if library and key in ("type", "mode"):
                tip += " (valeurs déjà lues)"
            room = end - a - (12 if chosen else 4)
            if p.face(size, True).measure(caption) > room:
                caption = short
            p.txt(
                (a + end) / 2 - (4 if chosen else 0),
                (y + head) / 2,
                caption,
                YELLOW if chosen else SOFT,
                size,
                bold=True,
                width=room,
            )
            if chosen:
                cy = (y + head) / 2
                sign = -1 if self.reverse else 1
                p._put(
                    "polygon",
                    (end - 10, cy + 2 * sign, end - 4, cy + 2 * sign, end - 7, cy - 2 * sign),
                    fill=YELLOW,
                    outline="",
                )
            p.region(PREFIX + "sort:" + key, (a, y, end, head), tip)
            a = end
        for i in range(count):
            t = head + i * dy
            row = page[i] if i < len(page) else None
            lit = bool(row and self.selected == row)
            fill = "#504627" if lit else "#222228" if i % 2 else "#1a1a1e"
            if touch_mode:
                fill = "#131317" if lit else BLACK
            p.box(x, t, r, t + dy - 1, fill)
            if not row:
                continue
            mode_area = None
            for a, end, key in fields:
                text = str(self._value(row, key))
                if touch_mode and key in ("name","mode","address"):
                    tile = "#181866" if key=="name" and lit else "#242529" if key=="name" else "#1e1e21"
                    p.box(a,t,end-1,t+dy-1,tile)
                room = end - a - 6
                strong = lit or key == "id"
                color = YELLOW if lit else WHITE if key == "id" else CYAN if key == "address" else SOFT
                if touch_mode and key == "mode":
                    color = YELLOW if lit else CYAN
                    mode_area = a, end
                face = p.face(size, strong)
                if face.measure(text) > room:
                    if key == "address":
                        text = f"{row.universe}.{row.start:03d}"
                    elif key == "mode" and text == patchbay.CUSTOM:
                        text = "Custom"
                    elif key == "attrs":
                        text = f"{len(patchbay.profiles.parse(row.token))} attr."
                left = key in ("attrs", "name", "type")
                p.txt(
                    a + 5 if left else (a + end) / 2,
                    t + dy / 2,
                    text,
                    color,
                    size,
                    "w" if left else "center",
                    strong,
                    width=room,
                )
            if lit and touch_mode:
                p.box(x,t,r,t+1,YELLOW)
                p.box(x,t+dy-2,r,t+dy-1,YELLOW)
                for l,edge,column in fields:
                    if column=="name":
                        p.box(l,t,edge-1,t+dy-1,"",WHITE)
            elif lit:
                p.box(x + 1, t + 1, x + 4, t + dy - 2, YELLOW)
            tip = f"FID {row.ident} · {patchbay.location(row)} · {self._description(row)} · {patchbay.brief(row.token)}"
            last = r
            if mode_area:
                last, end = mode_area
                if end < r-1:
                    p.region(self._key("row", row.ident), (end, t, r, t + dy), tip)
                p.region(self._key("mode", row.ident), (last, t, end, t+dy),
                         f"FID {row.ident} · Voir les modes et préparer un remplacement")
            p.region(self._key("row", row.ident), (x, t, last, t + dy), tip)
        for a, _, _ in fields[1:]:
            p.line(a, head, a, b, color="#08080a")
        return first, count, len(self.visible)

    def _slot_info(self, slot):
        row, attr = self.slots.get(slot, (None, None))
        if not row:
            return "Libre", "#212128"
        if attr is None:
            return "Réservé", RESERVED
        return attr, FINE if attr.endswith(" fin") else PATCHED

    def _map(self, p, box):
        x, y, r, b = box
        w, h = r - x, b - y
        cols = 32 if w >= 1056 else 16 if w >= 510 else 8
        lines = min(512 // cols, max(1, int(h / 24)))
        dx, dy = w / cols, h / lines
        count = cols * lines
        first = self.address // count * count
        size = min(15, max(10, min(dx * 0.33, dy * 0.51))) / p.scale
        for i in range(min(count, 512 - first)):
            slot = first + i + 1
            row = self.slots.get(slot, (None, None))[0]
            name, fill = self._slot_info(slot)
            lit = row is not None and row == self.selected
            focus = self.slot == slot
            a, t = x + (i % cols) * dx, y + (i // cols) * dy
            label = row.ident if row else None
            p.box(
                a + 1,
                t + 1,
                a + dx - 1,
                t + dy - 1,
                YELLOW if focus else "#635634" if lit else fill,
                YELLOW if lit and not focus else "",
            )
            multi = dy >= 38
            color = BLACK if focus else YELLOW if lit else WHITE if row else DIM
            p.txt(a + dx / 2, t + dy * (0.32 if multi else 0.5), f"{slot:03d}", color, size, bold=bool(row))
            if multi:
                lower = name
                if p.face(10 / p.scale).measure(lower) > dx - 4:
                    lower = "Rés." if name == "Réservé" else "Fin" if name.endswith(" fin") else "Attr"
                p.txt(a + dx / 2, t + dy * 0.73, lower, color, 10 / p.scale, width=dx - 4)
            tip = f"{self.universe}.{slot:03d} · {name}"
            if label:
                tip += f" · FID {label} · {self._description(row)}"
            p.region(self._key("slot", slot), (a, t, a + dx, t + dy), tip)
        return first, count, 512

    def _strip(self, p, box):
        """All 512 addresses including reserved channels, never sampled levels."""
        x, y, r, b = box
        p.box(*box, BLACK)
        step = (r - x - 4) / 512
        first = 1
        previous = None
        for slot in range(1, 514):
            row = self.slots.get(slot, (None, None))[0]
            fill = (
                YELLOW if row and row == self.selected else self._slot_info(slot)[1] if slot <= 512 else None
            )
            if fill != previous:
                if previous:
                    p.box(x + 2 + (first - 1) * step, y + 2, x + 2 + (slot - 1) * step, b - 3, previous)
                previous, first = fill, slot
        for tick in range(0, 513, 32):
            a = x + 2 + tick * step
            p.line(a, b - 5, a, b - 2, color=DIM)

    def _footer(self, p, box, first, count, total):
        x, y, r, b = box
        w, h = r - x, b - y
        size = (10 if w < 360 else 12 if w < 600 else 14) / p.scale
        p.box(x, y, r, b, RULE)
        if total > count:
            step = min(45, max(24, h * 0.99))
            op = "block" if self.map else "page"
            nxt = self._key(op, first + count) if first + count < total else ""
            prev = self._key(op, first - count) if first else ""
            text = f"{first//count+1}/{math.ceil(total/count)}"
            mid = p.face(size).measure(text) + 12
            for key, label in ((nxt, "›"), (prev, "‹")):
                p.button(
                    (r - step, y, r, b),
                    key,
                    label,
                    fg=WHITE if key else DIM,
                    tip="Page suivante" if label == "›" else "Page précédente",
                    size=size * 1.35,
                )
                r -= step
                if label == "›":
                    p.txt(r - mid / 2, (y + b) / 2, text, SOFT, size)
                    r -= mid
        if getattr(self.v, "modal", None) == "patch" and r-x >= 388:
            has_target = self.selected and not self.error and self.key and self.key == self._context()
            for op, title, width, tip in (("delete", "Delete", 90, "Supprimer la fixture du spectacle…"),
                                          ("replace", "Mode…", 98, "Changer le mode à cette adresse…")):
                key = self._key(op, self.selected.ident) if has_target else ""
                p.button((r-width, y, r, b), key, title, fg=(WHITE if key else DIM),
                         tip=tip, size=size, bold=True)
                r -= width
        if self.note:
            choices = [self.note]
        elif self.selected:
            row = self.selected
            attr = self._slot_info(self.slot)[0]
            address = f"{self.universe}.{self.slot:03d}" if self.map else patchbay.location(row)
            mode = attr if self.map else self._description(row)
            choices = [
                f"FID {row.ident}   ·   {address}   ·   {mode}   ·   {patchbay.brief(row.token)}",
                f"FID {row.ident}   ·   {address}   ·   {mode}",
                f"F{row.ident}   {self.slot:03d}   {mode if self.map else self._value(row, 'mode')}",
                f"FID {row.ident}   {self.slot:03d}",
            ]
        elif self.slot is not None:
            choices = [f"{self.universe}.{self.slot:03d}   ·   Libre"]
        else:
            text = f"{len(self.rows)} FID   ·   {512-len(self.slots)} libres"
            choices = [
                (
                    text + "     ·     Bleu  Canaux       Violet  Fins       Ocre  Réservés"
                    if self.map
                    else text + f"     ·     Révision {self.key[1]}"
                ),
                text,
            ]
        label = next((s for s in choices if p.face(size).measure(s) <= r - x - 14), choices[-1])
        color = ORANGE if self.note else YELLOW if self.selected else SOFT
        p.txt(x + 6, (y + b) / 2, label, color, size, "w", width=r - x - 10)

    def _navigation(self, p, box, active):
        x, y, r, b = box
        if r-x < 498 or b-y < 186:
            return x
        wide = b-y >= 280
        right = x+min(134,max(97,(r-x)*.083))
        tabs = [
            ("patch","Live Patch","Adresses et projecteurs",not self.in_types and not self.map),
            ("types","Fixture Types","Types du spectacle et copies locales",self.in_types),
        ]
        if wide:
            tabs += [
                ("calibration","Calibration","Réglages des paramètres et courbes de sortie",False),
                ("universes","DMX Universes","Voir les 512 adresses de l’univers et changer d’univers",
                 self.map and not self.in_types),
                ("stage","Stage 3D","Ouvrir la vue de scène",False),
                ("rdm","RDM","Ouvrir RDM sur cet univers, sans lancer de recherche",False),
            ]
        tabs.append(("gdtf","GDTF","Ouvrir le catalogue GDTF",False))
        height = min(64,max(34,(b-y)/(len(tabs)+1)))
        size = min(16,max(11,round((right-x)*.132)))/p.scale
        p.box(x,y,right,b,DARK)
        for i,(op,name,tip,lit) in enumerate(tabs):
            top = y+i*height
            text = name.replace(" ","\n",1) if height >= 42 and " " in name else name
            p.button((x,top,right-2,top+height),PREFIX+"nav:"+op if active else "",
                     text,lit,size=size,bold=lit,fg=None if active else DIM,tip=tip)
            if lit:
                p.box(x+1,top+2,x+4,top+height-2,YELLOW)
        p.txt((x+right)/2,b-height/2,f"U{self.universe}",CYAN,size,
              bold=True,width=right-x-8)
        return right

    def _selection_buttons(self,p,box,stack=0):
        x,t,r,b=box
        p.box(x,t,r,b,DARK)
        available=bool(self.rows and not self.lookup and not self.error)
        ident=self.selected.ident if self.selected else 0
        entries=(
            ("prevrow","Select up","Sélectionner le projecteur précédent"),
            ("nextrow","Select down","Sélectionner le projecteur suivant"),
        )
        step=min(162,(r-x)/5)
        for i,(op,label,tip) in enumerate(entries):
            a = r-step*(1 if stack else 2-i)
            cell = (a,b,a+step,stack) if stack and i else (a,t,a+step,b)
            key=self._key(op,ident) if available else ""
            p.button(cell,key,label,fg=WHITE if key else DIM,tip=tip,size=13/p.scale)
        if available and self.selected:
            title=f"FID {ident}    {self.selected.name or '—'}    ·    {len(self.visible)} projecteurs"
        elif available:
            title=f"{len(self.visible)} projecteurs"
        else:
            title="Aucun projecteur dans cet univers"
        p.txt(x+8,(t+b)/2,title,SOFT,13/p.scale,"w",width=r-x-2*step-16)
        return r-step if stack else r

    def draw(self, p, box, *, overlay=False, toolbar=None):
        # Paint.begin clears all regions. Keep the union of the actual panes,
        # or the fullscreen overlay alone when it covers the grid.
        if getattr(self.v, "modal", None) == "patch" or PREFIX + "sort:id" not in p.names:
            self._painted.clear()
        x, y, r, b = math.ceil(box[0]), math.ceil(box[1]), math.floor(box[2]), math.floor(box[3])
        w, h = r - x, b - y
        p.box(x, y, r, b, SURFACE)
        if w < 235 or h < 113:
            if w >= 65 and h >= 20:
                p.txt((x + r) / 2, (y + b) / 2, "Patch", SOFT, 12 / p.scale)
            return
        active = bool(self._sync())
        if toolbar:
            self._bar(p,toolbar,active)
        if getattr(self.v, "modal", None) == "patch":
            if overlay or "sheetwin:close" in p.names:
                x = self._navigation(p, (x, y, r, b), active)
                w = r-x
                if self.in_types:
                    self.types.draw(p, (x, y, r, b), active)
                    return
            elif self.in_types:
                return  # The same panel can also be behind the full window.
        if self.edit:
            self._pad(p, (x, y, r, b))
            return
        top = y if toolbar else y + min(41, max(25, h * 0.112))
        foot = b - min(35, max(24, h * 0.09))
        if not toolbar:
            self._bar(p, (x, y, r, top), active)
        if self.rows is None or self.lookup:
            text = self.error or (f"Recherche du FID {self.lookup}" if self.lookup else "Lecture du patch")
            if not active:
                text = "Patch en attente"
            mid = (top + foot) / 2
            p.txt((x + r) / 2, mid, text, ORANGE if self.error else SOFT, 12 / p.scale)
            if self.error and not self.pending:
                p.button((x + 2, foot, r - 102, b), PREFIX + "read", "Relire", size=12 / p.scale)
            if self.lookup:
                p.button((r - 100, foot, r - 2, b), PREFIX + "cancel", "Annuler", size=12 / p.scale)
            return
        actions = overlay and not self.map and h >= 278 and w >= 554
        bottom = foot
        if actions:
            foot -= min(42,max(32,h*.085))
        if h >= 197 and w >= 375:
            height = min(19, max(10, h * 0.038))
            self._strip(p, (x, top, r, top + height))
            top += height
        if not self.rows and not self.map:
            p.txt((x + r) / 2, (top + foot) / 2, "Univers sans projecteur", SOFT, 12 / p.scale)
            page = (0, 1, 0)
        else:
            page = (self._map if self.map else self._table)(p, (x, top, r, foot))
        if overlay:
            self._page = page
        if actions:
            r = self._selection_buttons(p,(x,foot,r,bottom),b if toolbar and w>=760 else 0)
        self._footer(p, (x,bottom,r,b),*page)
