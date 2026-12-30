"""Types du spectacle et copies de travail du Patch intégré.

La liste provient des pages SCENEGET d'une révision complète. Le choix d'un
type prépare le formulaire existant. Ici aucune commande d'édition du patch.
"""
from collections import deque
from dataclasses import dataclass
import re

if __package__:
    from . import fixture_library as lib, patch_bulk, patchbay, profiles, sceneio
    from .surface_paint import BLACK, DARK, WHITE, SOFT, DIM, YELLOW, CYAN, ORANGE, KEY, BAR, SELECT
else:
    import fixture_library as lib, patch_bulk, patchbay, profiles, sceneio
    from surface_paint import BLACK, DARK, WHITE, SOFT, DIM, YELLOW, CYAN, ORANGE, KEY, BAR, SELECT


CAP, SURFACE = "#9999a4", "#101014"
USER = "Utilisateur"
LIMIT = 128
PREFIX = "patch:type:"
INVALID = "Lecture incomplète. Relire les types du spectacle."
COLUMNS = (
    ("number", "N°", 57), ("model", "Name", 192), ("mode", "Mode", 144),
    ("maker", "Manufacturer", 146), ("count", "Qty", 63), ("span", "DMX", 61),
    ("source", "Source", 104), ("universes", "Univers", 131),
    ("fid", "Premier FID", 106), ("profile", "Canaux DMX", 271),
)
ACTIONS = (
    (("insert", "Insert New Fixture Type", 4), ("cut", "Cut", 2),
     ("paste", "Paste", 2), ("oops", "Oops", 2)),
    (("delete", "Delete", 2), ("copy", "Copy", 2), ("import", "Import", 2),
     ("export", "Export", 2), ("edit", "Edit", 2)),
)
HELP = {
    "insert": "Créer un type dans la bibliothèque utilisateur",
    "add": "Ajouter au patch depuis la bibliothèque",
    "cut": "Couper le brouillon local", "paste": "Créer une copie locale",
    "oops": "Annuler la dernière modification locale", "delete": "Retirer le brouillon local",
    "copy": "Dupliquer dans la bibliothèque utilisateur et copier pour Paste",
    "import": "Ouvrir l’import GDTF ou MVR",
    "export": "Exporter le patch complet au format MVR, hors brouillons",
    "edit": "Éditer le profil utilisateur ou créer une copie personnelle",
    "use": "Préparer Insert New Fixtures avec ce modèle et ce mode",
    "inspect": "Consulter les canaux et les FID affectés",
}


def _model(item, fixture):
    """Don't infer a manufacturer, model or physical device from a channel map."""
    _, meta, _ = item.split("!")
    if meta.startswith("L1~"):
        _, maker, name, mode = sceneio.library_fields(meta)
        if maker:
            known = lib.catalog_index().get(((maker, name, mode), fixture.token))
            return known or lib.Model(maker, name, mode, fixture.token, source="Show")
    elif meta != "-":
        # One row per imported block. Its source path / UUID and fixture name
        # are not manufacturer data. Never reuse an isolated pixel or break.
        data = sceneio.decode_entry(item)
        kind = meta[:2]
        if len(data.mode) > 1024 or not data.mode.isprintable():
            raise ValueError
        return lib.Model("", "", data.mode or fixture.mode, fixture.token,
                         "Bloc importé. Utiliser le fichier GDTF ou MVR d’origine.",
                         source=f"Import {kind} · {fixture.ident}")
    return lib.Model("", "", fixture.mode, fixture.token,
                     "Modèle non renseigné. Edit prépare un profil utilisateur.", source="Profil")


@dataclass(frozen=True)
class Row:
    number: int
    model: lib.Model
    members: tuple
    universes: str
    draft: bool = False

    @classmethod
    def create(cls, number, model, members=(), *, draft=False):
        used = sorted({f.universe for f in members})
        summary = ", ".join(map(str, used[:6])) + ("…" if len(used) > 6 else "")
        return cls(number, model, tuple(members), summary, draft)

    @property
    def reusable(self):
        return all(self.model.fields) and bool(self.model.token)

    def field(self, key):
        if key == "number":
            return self.number
        m = self.model
        return {
            "model": m.model or "—", "mode": m.mode,
            "maker": m.manufacturer or "—", "count": len(self.members), "span": m.span,
            "source": "Brouillon" if self.draft else m.source,
            "universes": self.universes or "—", "fid": self.members[0].ident if self.members else 0,
            "profile": profiles.BUILTINS.get(m.token, m.token),
        }[key]


class FixtureTypes:
    def __init__(self, sheet):
        self.sheet, self.v = sheet, sheet.v
        self.serial = 0
        self.tickets = deque(maxlen=40)
        self.reset()

    def reset(self):
        self.serial += 1
        self.pending = self.scan = None
        self.groups = {}
        self.cursor = self.first = self.shift = self.last_shift = 0
        self.fixtures = 0
        self.count = self.next_number = 1
        self.order, self.reverse = "number", False
        self.items = self.rows = self.drafts = self.saved = ()
        self.clip = self.selected = self.review = None
        self.history = deque(maxlen=24)
        self.notice = self.error = self.detail = ""
        self.wanted = None
        self.variants = ()
        self.variant = self.offset = 0
        self.local = self.ready = False
        self.bounds = None

    def leave(self):
        self.serial += 1
        self.pending = None
        self.wanted = None
        self.detail = ""

    def open(self, fixture):
        self.serial += 1
        self.wanted = fixture
        self.notice = self.detail = ""
        if self.ready:
            self._select_target()

    def _select_target(self):
        target, self.wanted = self.wanted, None
        if target is not None:
            self.local = False
            self._rebuild(None)
        f = target if target is not None else self.sheet.selected
        if f is not None:
            self.selected = next((i for i, row in enumerate(self.rows) if f in row.members), None)
            self._reveal()
        if target is not None and self.row:
            self._details("modes" if self.row.reusable else "channels")

    def _current(self):
        return (getattr(self.v, "modal", None) == "patch" and self.sheet.in_types
                and self.sheet._sync() and self.sheet.in_types)

    def _bad(self):
        self.pending = self.scan = None
        self.groups.clear()
        self.cursor = 0
        self.error = INVALID
        self.serial += 1
        self.v.request()

    def tick(self, now, timeout):
        if self.ready or self.error:
            return
        if self.pending:
            if not 0 <= now - self.pending[1] < timeout:
                self._bad()
            return
        if self.scan is None:
            self.scan = patch_bulk.Scan()
        tag = next(patch_bulk.TAGS)
        self.pending = tag, now, self.sheet.key
        self.tickets.append(str(tag))
        try:
            if not 0 < tag <= lib.MAX or not self.v.desk.poll_display(f"SCENEGET {tag} {self.cursor}"):
                self._bad()
        except (OSError, RuntimeError, ValueError):
            self._bad()

    def receive(self, line, match, now, timeout):
        if match[1] != "SCENEGET" or match[3] not in self.tickets:
            return False
        req = self.pending
        if not req or str(req[0]) != match[3]:
            return True
        self.pending = None
        if not self._current() or self.sheet.key != req[2] or self.scan is None:
            return True
        try:
            if (not 0 <= now - req[1] < timeout or match[2] or not line.startswith("OK ")
                    or len(line) > 65536 or not line.isascii() or not line.isprintable()):
                raise ValueError
            words = line[match.end()+1:].split(" ")
            if (not re.fullmatch(r"next=(0|[1-9][0-9]{0,4})", words[0])
                    or not re.fullmatch(r"revision=(0|[1-9][0-9]{0,19})", words[-1])):
                raise ValueError
            revision = int(words[-1][9:])
            if revision > self.sheet.key[1] and revision <= lib.MAX:
                self.sheet.floor = revision
                self.sheet._sync()
                return True
            if revision != self.sheet.key[1]:
                raise ValueError
            self.cursor = self.scan.scene(words, self.cursor)
            for item in words[1:-1]:
                f = self.scan.fixtures[int(item.partition(":")[0])]
                self.groups.setdefault(_model(item, f), []).append(f)
            if not self.cursor:
                self._finish()
        except (ValueError, IndexError, KeyError, OverflowError):
            self._bad()
        self.v.request()
        return True

    def _finish(self):
        patch = self.sheet
        if patch.rows is not None:
            received = {i: f for i, f in self.scan.fixtures.items() if f.universe == patch.universe}
            if received != {f.ident: f for f in patch.rows}:
                raise ValueError
            # PATCHVIEW returns the user label and token. The earlier SCENEGET
            # labels, if known, must match the entire named mode as well.
            labels = {f.ident: model.fields if model.manufacturer else ("", "", "")
                      for model, members in self.groups.items() for f in members
                      if f.name and f.universe == patch.universe}
            if any(labels.get(i) != fields for i, fields in patch.labels.items()):
                raise ValueError
            patch.labels.update(labels)
        self.items = tuple(Row.create(n, m, members)
                           for n, (m, members) in enumerate(self.groups.items(), 1))
        self.fixtures = len(self.scan.fixtures)
        self.next_number = len(self.items) + 1
        self._user_rows()
        self.ready = True
        self.scan = None
        self.groups.clear()
        self._rebuild(None)
        self._select_target()

    def _user_rows(self):
        # An assigned user type appears once. A later edition does not
        # rewrite the original mode or the token in an already patched show.
        assigned = {r.model for r in self.items}
        previous = {r.model: r for r in self.saved}
        rows = []
        for model in lib.library():
            if model.source != USER or not model.token or model in assigned:
                continue
            if model not in previous:
                previous[model] = Row.create(self.next_number, model)
                self.next_number += 1
            rows.append(previous[model])
        self.saved = tuple(rows)

    def refresh(self, model):
        # Other screens may publish changes too. Refresh the catalog in place,
        # following a new choice only for the initiating, unchanged screen.
        follow = model is not None and self.review is not None and self._valid(self.review)
        self.review = None
        if not self.ready:
            self.pending = self.scan = None
            self.cursor = 0
            self.groups.clear()
            return
        old = self.row
        selected = old.number if old else None
        first, page = self.first, self.detail
        previous = self.variants[self.variant] if page == "modes" else None

        def rebind(row):
            m = row.model
            if row.reusable:
                exact = lib.catalog_index().get((m.fields, m.token))
                if exact != m:
                    m = exact or lib.Model(*m.fields, m.token, source="Show")
                    return Row.create(row.number, m, row.members)
            return row

        self.items = tuple(map(rebind, self.items))
        self._user_rows()
        if follow:
            number = next((r.number for r in self.items + self.saved if r.model == model), None)
            follow = number is not None
            if follow:
                selected, self.local, self.detail = number, False, ""
                self.notice = "Type enregistré · Utiliser pour préparer l’ajout au patch."
        self._rebuild(selected)
        if not follow:
            self.first = first
            self._reveal()
            if not self.row:
                self.detail = ""
            elif page == "modes":
                self._details("modes")
                if previous in self.variants:
                    self.variant = self.variants.index(previous)
        self.v.request()

    def _rebuild(self, selected):
        rows = self.items + self.saved
        if self.local:
            u = self.sheet.universe
            rows = tuple(Row.create(row.number, row.model, here) for row in self.items
                         if (here := tuple(f for f in row.members if f.universe == u)))

        def sort(row):
            value = row.field(self.order)
            return value.casefold() if isinstance(value, str) else value

        self.rows = tuple(sorted(rows + self.drafts, key=sort, reverse=self.reverse))
        self.selected = next((i for i, r in enumerate(self.rows) if r.number == selected), None)
        self.first = 0
        self._reveal()
        self.serial += 1

    @property
    def row(self):
        return self.rows[self.selected] if self.selected is not None else None

    def _reveal(self):
        if self.selected is not None:
            self.first = min(self.selected, max(self.first, self.selected+1-self.count))
        self.first = min(self.first, max(0, len(self.rows)-self.count))

    def _change(self, model=None, *, remove=False):
        old = self.row
        if (remove and (not old or not old.draft)) or (not remove and len(self.drafts) >= LIMIT):
            return
        self.history.append((self.drafts, old.number if old else None))
        if remove:
            self.drafts = tuple(row for row in self.drafts if row != old)
            self._rebuild(None)
        else:
            self.drafts += (Row.create(self.next_number, model, draft=True),)
            self.next_number += 1
            self._rebuild(self.next_number-1)
        self.notice = "Brouillon retiré." if remove else "Brouillon local · Utiliser pour préparer l’ajout."

    def _proof(self):
        return self.serial, self.sheet.key

    def _valid(self, proof):
        return self._current() and self.ready and proof == self._proof()

    def _focus_after(self, win):
        # A popup may go away after this desk has switched shows, or another
        # toplevel may already own focus. Never force application activation.
        v, proof = self.v, self._proof()

        def focus():
            # On save, publication is synchronous with closing the editor.
            # On cancellation a future save elsewhere may not steer this page.
            if self.review == proof:
                self.review = None
            if not self._valid(proof):
                return
            current = v.root.focus_displayof()
            if current is v.root or current is v.canvas:
                (v.entry if v.display.state.command else v.canvas).focus_set()

        def closed(event):
            if event.widget is win and v.active and v.root.winfo_exists():
                v.root.after_idle(focus)

        win.bind("<Destroy>", closed, add="+")

    def _manage(self, op):
        model = None if op == "insert" else self.row.model
        duplicate = bool(model and (op == "copy" or self.row.draft or model.source != USER))
        self.review = self._proof()
        editor = self.v.desk.open_user_fixture(model=model, duplicate=duplicate)
        if editor is not None:
            self._focus_after(editor.win)
        else:
            self.review = None
            self.notice = "Gestion indisponible ou déjà ouverte. Saisie conservée."

    def _add(self):
        desk = self.v.desk
        if not desk.open_fixture_add(universe=self.sheet.universe):
            self.notice = "Ajout déjà ouvert. Sa saisie a été conservée."
            return None
        self._focus_after(desk.fixture_add.win)
        return desk.fixture_add

    def _use(self, model):
        proof = self._proof()
        form = self._add()
        if not form or not self._valid(proof) or form.closed or form.mode or form.edits:
            return
        # Populate just the newly created form. It will read the patch itself,
        # propose a free address, and require its own explicit Apply.
        form.mode = model
        form.set("name", model.suggestion)
        form.refresh = form.defaults = True
        form.edit("name")

    def _details(self, page):
        self.detail, self.offset = page, 0
        if page == "modes":
            current = self.row.model
            alternatives = tuple(m for m in lib.library() if m.key == current.key and m != current)
            self.variants, self.variant = (current, *alternatives), 0

    def _fixture(self):
        selected = self.sheet.selected
        if selected in self.row.members and selected.universe == self.sheet.universe:
            return selected
        if len(self.row.members) == 1 and self.row.members[0].universe == self.sheet.universe:
            return self.row.members[0]
        return None

    def replacement(self):
        """Return a fresh, explicit FID and exact catalog alternative, or None."""
        if not self._current() or self.detail != "modes" or not self.variant or not self.row:
            return None
        fixture = self._fixture()
        candidate = self.variants[self.variant]
        if (fixture and candidate.token
                and lib.catalog_index().get((candidate.fields, candidate.token)) == candidate):
            return fixture, candidate
        return None

    def _replace(self):
        choice = self.replacement()
        if not choice:
            return
        f, candidate = choice
        self.v.blur()
        if self.sheet.rows and f in self.sheet.rows:
            self.sheet._choose(f)
        if hasattr(self.v, "open_patch_mode"):
            self.v.open_patch_mode(f.universe, f.ident, candidate)
        elif self.sheet.selected == f:
            self.v.open_patch(f.universe, f.ident)

    def enabled(self, op):
        if not self.ready:
            return False
        row, space = self.row, len(self.drafts) < LIMIT
        return {
            "insert": True, "add": True, "cut": bool(row and row.draft), "delete": bool(row and row.draft),
            "copy": bool(row and row.reusable), "paste": bool(self.clip and space),
            "oops": bool(self.history), "import": True, "export": 0 < self.fixtures <= 1024,
            "use": bool(row and row.reusable), "inspect": bool(row),
            "edit": bool(row and (row.reusable or row.model.source == "Profil")),
        }.get(op, False)

    def _invoke(self, op):
        if not self.enabled(op):
            return
        if op in ("copy", "cut"):
            self.clip = self.row.model
            self.notice = "Type copié · Paste crée un brouillon local."
        if op in ("delete", "cut"):
            self._change(remove=True)
        elif op == "paste":
            self._change(self.clip)
        elif op == "oops":
            self.drafts, selected = self.history.pop()
            self._rebuild(selected)
            self.notice = "Dernière modification locale annulée."
        elif op == "inspect":
            self._details("members" if self.row.members else "channels")
        elif op in ("insert", "copy", "edit", "add", "use", "import", "export"):
            self.v.blur()
            if op in ("insert", "copy", "edit"):
                self._manage(op)
            elif op == "add":
                self._add()
            elif op == "use":
                self._use(self.row.model)
            elif op == "import":
                preview = self.v.desk.import_patch()
                if preview is not None:
                    self._focus_after(preview.window)
            else:
                self.v.desk.sceneio.export_scene()

    def _move(self, n):
        self.notice = ""
        if self.detail == "modes":
            self.variant = max(0, min(len(self.variants)-1, self.variant+n))
            self.offset = min(self.variant, max(self.offset, self.variant+1-self.count))
        elif self.detail:
            self.offset = min(max(0, self.length-self.count), max(0, self.offset+n))
        elif self.rows:
            pos = self.selected if self.selected is not None else self.first - (n > 0)
            self.selected = min(len(self.rows)-1, max(0, pos+n))
            self._reveal()

    @property
    def length(self):
        if self.detail == "modes":
            return len(self.variants)
        if self.detail:
            return len(self.row.members) if self.detail == "members" else self.row.model.span
        return len(self.rows)

    def _apply(self, op):
        if op == "back":
            if self.detail:
                self.detail = ""
                self._reveal()
            else:
                self.sheet.close_types()
        elif op == "read" and self.error:
            self.error = ""
        elif not self.ready:
            return
        elif op in ("scroll-up", "scroll-down", "scroll-prev", "scroll-next") and not self.detail:
            step = self.count if op in ("scroll-prev", "scroll-next") else 1
            delta = -step if op in ("scroll-up", "scroll-prev") else step
            self.first = max(0, min(self.length-self.count, self.first+delta))
            if self.selected is not None and not self.first <= self.selected < self.first+self.count:
                self.selected = None
        elif op in ("up", "down", "prev", "next", "home", "end"):
            self._move({"up": -1, "down": 1, "prev": -self.count, "next": self.count,
                        "home": -self.length, "end": self.length}[op])
        elif op == "modes" and self.row and self.row.reusable:
            self._details("modes")
        elif self.detail:
            if op in ("members", "channels") and (op == "channels" or self.row.members):
                self.detail, self.offset = op, 0
            elif self.detail == "modes":
                if op.startswith("variant-"):
                    for i in range(self.offset, min(self.offset+self.count, self.length)):
                        if op == f"variant-{i}":
                            self.variant = i
                            break
                elif op == "replace":
                    self._replace()
                elif op == "add-mode" and self.variants[self.variant].token:
                    self.v.blur()
                    self._use(self.variants[self.variant])
            elif op.startswith("fid-") and self.detail == "members":
                for f in self.row.members[self.offset:self.offset+self.count]:
                    if op == f"fid-{f.ident}":
                        self.sheet.close_types(f)
                        break
        elif op in ("left", "right"):
            self.shift = min(self.last_shift, max(0, self.shift + (1 if op == "right" else -1)))
        elif op.startswith("offset-") and op[7:] in map(str, range(self.last_shift+1)):
            self.shift = int(op[7:])
        elif op == "local":
            self.local = not self.local
            self._rebuild(self.row.number if self.row else None)
        elif op.startswith("sort-") and op[5:] in {col[0] for col in COLUMNS}:
            self.reverse = self.order == op[5:] and not self.reverse
            self.order = op[5:]
            self._rebuild(self.row.number if self.row else None)
        elif op.startswith(("row-", "mode-")):
            for i in range(self.first, min(self.first+self.count, len(self.rows))):
                if op == f"mode-{self.rows[i].number}":
                    self.selected = i
                    self._details("modes" if self.row.reusable else "channels")
                    break
                elif op == f"row-{self.rows[i].number}":
                    if self.selected == i:
                        self._invoke("inspect")
                    else:
                        self.selected = i
                    break
        else:
            self._invoke(op)

    def invoke(self, op):
        if self._current():
            self.serial += 1
            self.notice = ""
            self._apply(op)
            self.v.request()

    def action(self, key):
        prefix = f"{PREFIX}{self.serial}:"
        if key.startswith(prefix):
            self.invoke(key[len(prefix):])
        return key.startswith(PREFIX)

    def wheel(self, reverse, horizontal):
        if horizontal:
            self.invoke("left" if reverse else "right")
        else:
            self.invoke(("" if self.detail else "scroll-") + ("up" if reverse else "down"))

    def keyboard(self, name):
        op = {"Up": "up", "Down": "down", "Left": "left", "Right": "right",
              "Prior": "prev", "Next": "next", "Home": "home", "End": "end",
              "Insert": "insert", "Delete": "delete", "F2": "edit",
              "Return": "inspect", "KP_Enter": "inspect", "Escape": "back"}.get(name)
        if not op:
            return False
        self.invoke(op)
        return True

    def _key(self, op):
        return f"{PREFIX}{self.serial}:{op}"

    def _button(self, p, box, op, label, enabled=True, selected=False, *, tip="", prominent=False):
        p.button(box, self._key(op) if enabled else "", label, selected,
                 size=self.size, fg=None if enabled else DIM, bold=prominent,
                 edge=YELLOW if enabled and prominent else "",
                 tip=tip or HELP.get(op, label), bg=None if enabled else DARK)

    def _vertical(self, p, box, first):
        x, y, r, b = box
        step = min(r-x, (b-y)*.29)
        last = max(0, self.length-self.count)
        prefix = "" if self.detail else "scroll-"
        self._button(p, (x, y, r, y+step), prefix+"up", "▲", first > 0, tip="Ligne précédente")
        self._button(p, (x, b-step, r, b), prefix+"down", "▼", first < last, tip="Ligne suivante")
        y, b = y+step, b-step
        p.box(x+1, y, r-1, b, KEY)
        if last:
            height = min(b-y, max(11, (b-y)*self.count/self.length))
            top = y + (b-y-height)*first/last
            p.box(x+3, top, r-3, top+height, CAP)
            for op, a, end, tip in (("prev", y, top, "Page précédente"),
                                    ("next", top+height, b, "Page suivante")):
                if end-a > 2:
                    p.region(self._key(prefix+op), (x, a, r, end), tip)

    def _columns(self, width):
        # Keep the type number and name visible while scrolling the other fields.
        factor = min(1.25, max(.81, width/1040))
        fixed = (COLUMNS[0], COLUMNS[1])
        rest = COLUMNS[2:]
        room = width / factor - sum(c[2] for c in fixed)
        self.last_shift = 0
        while len(rest) > self.last_shift+1 and sum(c[2] for c in rest[self.last_shift:]) > room:
            self.last_shift += 1
        self.shift = min(self.last_shift, self.shift)
        result = list(fixed)
        for col in rest[self.shift:]:
            if col[2] > room and len(result) > 2:
                break
            room -= col[2]
            result.append(col)
        return result

    def _table(self, p, box):
        x, y, r, b = box
        step = min(32, max(20, (b-y)*.14), self.line)
        r -= step
        b -= step
        head = y + min(self.line, (b-y)/2)
        cols = self._columns(r-x)
        factor = (r-x)/sum(c[2] for c in cols)
        fields = []
        a = x
        for name, title, weight in cols:
            end = a + weight*factor
            fields.append((name, a, end))
            active = self.order == name
            p.box(a, y, end-1, head-1, SELECT if active else BAR)
            arrow = (" ▼" if self.reverse else " ▲") if active else ""
            p.txt(a+5, (head+y)/2, title+arrow, YELLOW if active else SOFT, self.size, "w",
                  True, width=end-a-8)
            p.region(self._key("sort-"+name), (a, y, end, head), "Trier par " + title)
            a = end
        self.count = max(1, int((b-head)/self.line))
        self._reveal()
        dy = (b-head)/self.count
        for i in range(self.count):
            n, top = self.first+i, head+i*dy
            chosen = self.selected == n
            p.box(x, top, r, top+dy-1, "#41405b" if chosen else "#222228" if i % 2 else DARK)
            if n >= len(self.rows):
                continue
            row = self.rows[n]
            model = row.model
            tip = " · ".join(v for v in (*model.fields, patchbay.description(model.token), model.source) if v)
            start = x
            for name, a, end in fields:
                value = row.field(name)
                if name == "fid" and not value:
                    value = "—"
                if name == "mode":
                    p.region(self._key(f"row-{row.number}"), (start, top, a, top+dy), tip)
                    p.region(self._key(f"mode-{row.number}"), (a, top, end, top+dy),
                             "Voir les modes du modèle" if row.reusable else "Voir les canaux du profil")
                    start = end
                strong = name in ("number", "model") or chosen
                color = (YELLOW if chosen else ORANGE if row.draft and name == "source" else
                         CYAN if name == "mode" else WHITE if strong else SOFT)
                p.txt(a+6, top+dy/2, value, color, self.size, "w", strong, width=end-a-10)
            if r-start > 1:
                p.region(self._key(f"row-{row.number}"), (start, top, r, top+dy), tip)
            if chosen:
                p.box(x, top+1, x+3, top+dy-1, YELLOW)
                p.box(x+1, top, r-1, top+dy-1, "", YELLOW)
        for _, a, _ in fields[1:]:
            p.line(a, head, a, b, color=BLACK)
        if not self.rows:
            p.txt((x+r)/2, (head+b)/2, "Aucun type · Insert New Fixture Type", SOFT, self.size,
                  width=r-x-8)
        self._vertical(p, (r, y, r+step, b), self.first)
        # The horizontal track above the two action rows never moves the row cursor.
        page = (f"{self.first+1}–{min(self.length, self.first+self.count)} / {self.length}"
                if self.length else "0 / 0")
        left = x + min(154, (r-x)*.32)
        p.box(x, b, left, b+step, BAR)
        p.txt((x+left)/2, b+step/2, page, SOFT, self.size, width=left-x-5)
        self._button(p, (left, b, left+step, b+step), "left", "◀", self.shift > 0,
                     tip="Colonnes précédentes")
        self._button(p, (r, b, r+step, b+step), "right", "▶", self.shift < self.last_shift,
                     tip="Colonnes suivantes")
        left += step
        p.box(left, b+1, r, b+step-1, KEY)
        width = (r-left)/(self.last_shift+1)
        if self.last_shift:
            off = left + self.shift*width
            p.box(off+1, b+4, off+width-1, b+step-4, CAP)
            for i in range(self.last_shift+1):
                p.region(self._key(f"offset-{i}"), (left+i*width, b, left+(i+1)*width, b+step),
                         f"Colonnes {i+1}/{self.last_shift+1}")

    def _info(self):
        if self.notice:
            return self.notice
        if len(self.drafts) >= LIMIT:
            return f"{LIMIT} brouillons locaux · Retirer un brouillon avant d’en créer un autre."
        if self.fixtures > 1024:
            return "Export MVR limité à 1 024 FID. Couper et supprimer sont réservés aux brouillons."
        if not self.row:
            return "Cut, Delete et Oops sur les brouillons locaux · Export du patch MVR complet."
        if self.row.draft:
            return "Brouillon local · Delete retire la copie. Le profil enregistré reste dans la bibliothèque."
        if not self.row.reusable:
            return self.row.model.note
        if self.row.model.source == USER:
            return "Utilisateur · Edit modifie la fiche. Les FID déjà affectés restent inchangés."
        return f"{self.row.model.source}   ·   U {self.row.universes}   ·   FID protégés. Edit crée une copie utilisateur."

    def _summary(self, p, box):
        x, y, r, b = box
        cap = min(40, self.line+5)
        p.box(x, y, r, y+cap, CAP)
        a = r
        for op, label, width, allowed in (
            ("use", "Utiliser…", 98, self.enabled("use")),
            ("add", "Bibliothèque…", 126, True),
            ("inspect", "Détails", 83, self.enabled("inspect")),
            ("local", f"U{self.sheet.universe}", 84, True),
        ):
            wide = min(width*self.factor, (r-x)*.168)
            if op == "add" and wide < 92:
                label = "Ajout…"
            self._button(p, (a-wide, y, a, y+cap), op, label, allowed,
                         op == "local" and self.local, tip="Filtrer cet univers" if op == "local" else "")
            a -= wide
        title = "Fixture Types"
        if a-x >= 302:
            number = len(self.items)+len(self.saved)
            title += f"   ·   {number} type{'s' if number>1 else ''}   ·   {self.fixtures} FID"
        p.txt(x+8, y+cap/2, title, BLACK, self.size, "w", True, width=a-x-14)
        bar = min(48*self.factor, (b-y)*.156)
        note = min(self.line, (b-y)*.115)
        foot = b-2*bar
        self._table(p, (x, y+cap, r, foot-note))
        p.box(x, foot-note, r, foot, BAR)
        p.txt(x+6, foot-note/2, self._info(), ORANGE if self.notice else SOFT,
              self.size, "w", width=r-x-12)
        for j, buttons in enumerate(ACTIONS):
            a = x
            for op, label, weight in buttons:
                end = a + (r-x)*weight/10
                self._button(p, (a, foot+j*bar, end, foot+(j+1)*bar), op, label,
                             self.enabled(op), prominent=op == "insert")
                a = end

    def _detail(self, p, box):
        x, y, r, b = box
        row = self.row
        model = row.model
        title = "  ·  ".join(v for v in (*model.fields, model.source) if v)
        bar = min(self.line+6, (b-y)*.157)
        p.box(x, y, r, y+bar, CAP)
        p.txt(x+7, y+bar/2, title, BLACK, self.size, "w", True, width=r-x-12)
        y += bar
        a = x
        for op, caption, on in (("back", "‹ Types", True), ("members", "FID", bool(row.members)),
                                ("channels", "Canaux", True), ("modes", "Modes", row.reusable)):
            length = min((r-x)/4, 127*self.factor)
            self._button(p, (a, y, a+length, y+bar), op, caption, on, op == self.detail)
            a += length
        y += bar
        if self.detail == "modes":
            candidate = self.variants[self.variant]
            target = self._fixture()
            split = x+(r-x)*.48
            self._button(p, (x, b-bar, split, b), "add-mode", "Préparer un ajout…",
                         bool(candidate.token), tip="Ouvrir Insert New Fixtures sur ce mode")
            replace = hasattr(self.v, "open_patch_mode")
            title = "Remplacer…" if replace else "Ouvrir le patch"
            if target:
                title += f"   FID {target.ident}"
            self._button(p, (split, b-bar, r, b), "replace", title,
                         bool(target and self.variant and candidate.token and (replace or self.sheet.rows)),
                         tip="Préparer le remplacement du mode" if replace else "Ouvrir la fiche du FID")
            b -= bar
            info = (candidate.note or patchbay.description(candidate.token)) if candidate.token else (
                "Mode indisponible · " + candidate.note)
            if not target and row.members:
                info = "Choisir la cellule Mode du FID dans son univers pour remplacer."
            elif target and not self.variant:
                suffix = "Choisir un autre mode pour remplacer." if len(self.variants) > 1 else "Aucune autre variante connue."
                info = f"FID {target.ident}   ·   {patchbay.location(target)}   ·   {suffix}"
        elif self.detail == "members":
            info = "Toucher un FID pour le retrouver dans le Patch."
        else:
            info = model.note or patchbay.description(model.token)
        note = min(self.line, (b-y)*.23)
        b -= note
        p.box(x, b, r, b+note, BAR)
        p.txt(x+6, b+note/2, info, SOFT, self.size, "w", width=r-x-12)
        right = r-min(33, self.line)
        self.count = max(1, int((b-y)/self.line))
        self.offset = min(max(0, self.length-self.count), self.offset)
        if self.detail == "modes":
            self.offset = min(self.variant, max(self.offset, self.variant+1-self.count))
        dy = (b-y)/self.count
        channels = model.channels if self.detail == "channels" else ()
        for i in range(self.count):
            n, top = self.offset+i, y+dy*i
            selected = self.detail == "modes" and n == self.variant
            fill = "#41405b" if selected else DARK if i % 2 else "#202026"
            p.box(x, top, right, top+dy-1, fill)
            if n >= self.length:
                continue
            if self.detail == "members":
                f = row.members[n]
                cells = ((f"FID {f.ident}", .22), (patchbay.location(f), .29), (f.name or "—", .49))
                p.region(self._key(f"fid-{f.ident}"), (x, top, right, top+dy), "Afficher dans le Patch")
            elif self.detail == "modes":
                m = self.variants[n]
                state = ("Brouillon" if row.draft else "Affecté" if row.members else "Enregistré") if not n else (
                    "Disponible" if m.token else "Indisponible")
                cells = ((m.mode, .30), (str(m.span or "—") + " ch", .16), (m.source, .18), (state, .36))
                p.region(self._key(f"variant-{n}"), (x, top, right, top+dy),
                         " · ".join(v for v in (*m.fields, m.note) if v))
            else:
                attr = channels[n]
                cells = ((f"{n+1:03d}", .20), (attr if attr != "—" else "Réservé", .80))
            a = x
            for j, (value, weight) in enumerate(cells):
                width = (right-x)*weight
                p.txt(a+6, top+dy/2, value, YELLOW if selected else CYAN if not j else SOFT,
                      self.size, "w", selected or not j, width=width-10)
                a += width
            if selected:
                p.box(x+1, top, right-1, top+dy-1, "", YELLOW)
        self._vertical(p, (right, y, r, b), self.offset)

    def draw(self, p, box, active):
        if self.bounds != box:
            self.bounds = box
            self.serial += 1
        x, y, r, b = box
        w, h = r-x, b-y
        p.box(x, y, r, b, SURFACE)
        self.factor = min(1.25, max(.82, min(w/880, h/460)))
        self.size = min(16, max(11, round(14*self.factor)))/p.scale
        self.line = 29*self.factor
        if w < 382 or h < 183:
            if w >= 160 and h >= 38:
                self._button(p, (x, y, r, y+32), "back", "‹ Fixture Types · Agrandir", active)
            return
        if not self.ready or not active:
            self._button(p, (x+1, y, x+102, y+34), "back", "‹ Patch", active)
            text = "Fixture Types · En attente"
            if active:
                text = self.error or f"Fixture Types · Lecture du spectacle   ·   {self.cursor}…"
            p.txt((x+r)/2, (y+b)/2, text, ORANGE if self.error else SOFT, self.size, width=w-16)
            if active and self.error:
                self._button(p, (x, b-38, r, b), "read", "Relire")
            return
        if self.detail:
            self._detail(p, box)
        else:
            self._summary(p, box)
