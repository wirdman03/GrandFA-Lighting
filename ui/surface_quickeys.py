"""Local strips of nine keys. Named desk keys or numbered views only."""

import json
from pathlib import Path
from tkinter import TclError

if __package__:
    from . import surface_keys as keyboard
    from .local_files import LocalSetting
    from .surface_views import MAX_PANES, MAX_SLOTS, _create_parent
    from .surface_paint import BLACK, WHITE, YELLOW, SOFT, DARK, CYAN, RED
else:
    import surface_keys as keyboard
    from local_files import LocalSetting
    from surface_views import MAX_PANES, MAX_SLOTS, _create_parent
    from surface_paint import BLACK, WHITE, YELLOW, SOFT, DARK, CYAN, RED


PREFIX, FILENAME = "quickey:", "surface-quickeys.json"
PRESET_PREFIX, PRESET_FILENAME = "presetkey:", "surface-preset-quickeys.json"
FORMAT, LIMIT, MAX_REVISION = "lanterne-quickeys", 4096, 2**64 - 1
PRESET_FORMAT = "lanterne-preset-quickeys"
_BANK_FILES = {1: PRESET_FILENAME, **{n: f"surface-preset-quickeys-{n}.json" for n in range(2, MAX_PANES+1)}}
DEFAULTS = ("Store",) + (None,) * 8
# No arbitrary text, Please/Enter, macro IDs, flash, transport, undo or cut.
GROUPS = (
    (
        "Commande",
        (
            "Store",
            "Fixture",
            "Group",
            "Preset",
            "Sequence",
            "Cue",
            "At",
            "Thru",
            "Full",
            "Select",
            "Goto",
            ".",
        ),
    ),
    ("Nombres", ("7", "8", "9", "+", "4", "5", "6", "-", "1", "2", "3", "0")),
    (
        "Sélection",
        (
            "Previous",
            "Set",
            "Next",
            "List",
            "Page-",
            "Page+",
            "Edit",
            "Copy",
            "Time",
            "Align",
            "Highlt",
            "Update",
        ),
    ),
    (
        "Fenêtres",
        (
            "View",
            "Layout",
            "Grid",
            "Phaser",
            "Prvw",
            "DMX",
            "Programmer",
            "Timecode",
            "Fixture Type",
            "Executor",
            "Help",
            "Menu",
        ),
    ),
)
ALLOWED = frozenset(token for _, row in GROUPS for token in row)
# A view can never enter CommandSection.action, including when its name
# happens to be a command or matches one of the existing keys.
VIEWS = {f"@view:{n}": n for n in range(1, MAX_SLOTS + 1)}
TABS = (*GROUPS, ("Vues", tuple(VIEWS)))
SHORT = {
    "Programmer": "PROG.",
    "Fixture Type": "FIX. TYPE",
    "Previous": "PREV",
    "Sequence": "SEQ.",
    "Executor": "EXEC.",
    "Timecode": "TIME",
}
CAP, EMPTY = "#9999a4", "#151519"


def _keyword(line):
    """Show the last keyword in an unfinished command. Never parse or dispatch it."""
    parts = line.split()
    if not parts or not parts[-1].isascii():
        return None
    if len(parts) >= 2 and [part.lower() for part in parts[-2:]] == ["select", "sequence"]:
        return "Select"
    word = parts[-1].capitalize()
    return word if word.isalpha() and word in keyboard.LITERAL else None


def _cells(box):
    """Title, ordered pads and page button. Keep a full horizontal strip at desk width."""
    x, y, r, b = box
    w, h = r-x, b-y
    if w < 58 or h < 31:
        return box, (), None
    if (w < 195 and h >= 62) or (w < 680 and h >= 110):
        # A compact panel has the same nine reachable keys. Separate the page
        # button from both the settings and the first pad even in two grid cells.
        top = y + min(32, h*.39)
        columns = min(9, max(1, int(w / 66)))
        rows = min(9, max(1, int((b-top)/38)))
        if columns*rows >= 9:
            if min(columns,rows) >= 3:
                rows = columns = 3
            elif columns <= rows:
                rows = (8+columns)//columns
            else:
                columns = (8+rows)//rows
        count = min(9, columns*rows)
        dx, dy = w/columns, (b-top)/rows
        cells = tuple((x+i*dx, top+j*dy, x+(i+1)*dx, top+(j+1)*dy)
                      for j in range(rows) for i in range(columns) if j*columns+i < count)
        edge = r if count == 9 else r-min(94, w*.44)
        return (x,y,edge,top), cells, ((edge,y,r,top) if count < 9 else None)
    if w < 126:
        return box, (), None
    count = 9 if w >= 680 else max(1, min(8, int(w / 68) - 2))
    dx = w / (1 + count + int(count < 9))
    cells = tuple((x+i*dx, y, x+(i+1)*dx, b) for i in range(1,count+1))
    return (x,y,x+dx,b), cells, ((r-dx,y,r,b) if count < 9 else None)


def _distinct(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Champ répété dans les Quickeys.")
    return obj


def _valid_token(token):
    return token is None or type(token) is str and (token in ALLOWED or token in VIEWS)


def _version(slots):
    return 2 if any(t in VIEWS for t in slots) else 1


def _check_bank(preset, bank):
    if (type(preset) is not bool or type(bank) is not int or bank not in _BANK_FILES
            or not preset and bank != 1):
        raise ValueError("Jeu de touches inconnu.")


def _decode(raw, *, preset=False, bank=1):
    _check_bank(preset, bank)
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise ValueError("Taille des Quickeys incorrecte.")
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_distinct)
    except (RecursionError, UnicodeError, json.JSONDecodeError):
        raise ValueError("Fichier Quickeys illisible.") from None
    fields = {"format", "version", "revision", "slots"}
    if bank != 1:
        fields.add("bank")
    if (
        type(doc) is not dict
        or doc.keys() != fields
        or (bank != 1 and (type(doc["bank"]) is not int or doc["bank"] != bank))
        or doc["format"] != (PRESET_FORMAT if preset else FORMAT)
        or type(doc["version"]) is not int
        or type(doc["revision"]) is not int
        or not 1 <= doc["revision"] <= MAX_REVISION
        or type(doc["slots"]) is not list
        or len(doc["slots"]) != 9
        or not all(map(_valid_token, doc["slots"]))
        or doc["version"] != (3 if bank != 1 else _version(doc["slots"]))
    ):
        raise ValueError("Affectations Quickeys invalides.")
    return doc["revision"], tuple(doc["slots"])


class Bindings:
    def __init__(self, view_path, *, preset=False, bank=1):
        _check_bank(preset, bank)
        path = Path(view_path)
        if (
            not path.is_absolute()
            or ".." in path.parts
            or str(path).startswith(("//", "\\\\"))
            or "\0" in str(path)
            or ":" in path.name
            or path.suffix.lower() != ".json"
            or path.name.casefold() in (FILENAME, *_BANK_FILES.values())
        ):
            raise ValueError("Emplacement de vues local attendu.")
        self.preset, self.bank = preset, bank
        self.file = LocalSetting(path.with_name(_BANK_FILES[bank] if preset else FILENAME), LIMIT)
        self.original = None
        self.slots = (None,) * 9
        self.revision = 0
        self.ready = False

    def load(self):
        self.ready = False
        try:
            raw = self.file.read()
        except FileNotFoundError:
            if self.file.directory is not None:
                raise
            raw = None
        defaults = DEFAULTS if self.bank == 1 else (None,) * 9
        self.revision, self.slots = ((0, defaults) if raw is None else
                                     _decode(raw, preset=self.preset, bank=self.bank))
        self.original = raw
        self.ready = True

    def save(self, number, token):
        if (
            not self.ready
            or type(number) is not int
            or not 1 <= number <= 9
            or not _valid_token(token)
        ):
            raise ValueError("Touche non autorisée.")
        slots = self.slots[: number - 1] + (token,) + self.slots[number:]
        if slots == self.slots:
            return
        revision = self.revision + 1
        doc = dict(format=PRESET_FORMAT if self.preset else FORMAT, version=_version(slots),
                   revision=revision, slots=slots)
        if self.bank != 1:
            doc.update(version=3, bank=self.bank)
        raw = (json.dumps(doc, separators=(",", ":")) + "\n").encode("ascii")
        if _decode(raw, preset=self.preset, bank=self.bank) != (revision, slots):
            raise ValueError("Affectation incohérente.")
        # A failed readback can follow a successful replace. Never allow a
        # second attempt from an old snapshot without an explicit reload.
        self.ready = False
        if self.file.directory is None:
            _create_parent(self.file.path.parent)
        self.file.publish(raw, self.original)
        self.revision, self.slots, self.original = revision, slots, raw
        self.ready = True


class Quickeys:
    def __init__(self, v, *, preset=False, bank=1):
        _check_bank(preset, bank)
        self.v = v
        self.bank = bank
        self._strips = {}
        self.kind = "preset_keys" if preset else "quickeys"
        self.title = "Preset Keys" if preset else "Quickeys"
        self.prefix = PRESET_PREFIX if preset else PREFIX
        if bank != 1:
            self.title = f"{bank} · Preset Keys"
            self.prefix += f"b{bank}:"
        self.layout = False
        self.path = v.screen.views.path
        self.book = None
        self.slot = self.first = 1
        self.group = self.serial = 0
        self.paint = self.owner = self.row = None
        self.row_box = None
        self.buttons = {}
        self.focus = ""
        self.pending = None
        self.review = False
        # Companion displays share a book by set number, never the focus,
        # draft, popup owner or generation of the original display.
        main = getattr(getattr(v, "displays", None), "main", v)
        peer = getattr(main, "quickeys", None) if main is not v else None
        if peer and preset:
            peer = peer.for_bank(bank)
        if peer and peer.path == self.path and peer.book is not None:
            self.book, self.error = peer.book, peer.error
        else:
            self._load()
        self.preset = None if preset else self.for_bank(1)

    def for_bank(self, bank):
        """Open the book lazily. New windows do not create files."""
        _check_bank(True, bank)
        if self.kind != "quickeys":
            raise ValueError("La rangée doit appartenir au pupitre.")
        if bank not in self._strips:
            self._strips[bank] = Quickeys(self.v, preset=True, bank=bank)
        return self._strips[bank]

    def _dialog(self):
        return next((row for row in self._strips.values() if row.owner is not None), None)

    def _present(self, panes):
        return any(p.kind == self.kind and getattr(p, "key_bank", 1) == self.bank for p in panes)

    @property
    def ready(self):
        return self.book is not None and self.book.ready

    def _load(self):
        try:
            if self.book is None:
                self.book = Bindings(self.path, preset=self.kind == "preset_keys", bank=self.bank)
            self.book.load()
            self.error = ""
        except (TypeError, ValueError, OSError):
            self.error = "Affectations illisibles"
            if self.book is not None:
                self.book.ready = False

    def _notify(self):
        displays = getattr(self.v, "displays", None)
        if displays is None:
            return
        for screen in displays.all():
            if screen is self.v:
                continue
            peer = screen.quickeys if self.kind == "quickeys" else screen.quickeys._strips.get(self.bank)
            if peer is not None and peer.book is self.book:
                editing = peer.owner is not None and screen.modal == "quickey"
                peer._clear()
                peer.error = self.error
                if editing:
                    screen.reject(self.title + " modifiées sur un autre écran. Reprends l’affectation.")
                screen.request()

    def _available(self):
        v = self.v
        return (
            v.active
            and not v.keys
            and not v.guard.active
            and not v.desk.closing
            and not v.desk.lost
            and v.process is not None
            and v.process is v.desk.proc
            and v.screen.views.path == self.path
        )

    def _active(self):
        screen = self.v.screen
        if not self._available():
            return False
        if self.layout:
            return self._editing()
        return screen.uses(self.kind) and (
            self.kind == "quickeys" or self._present(screen.views.panes))

    def _draft(self):
        screen = self.v.screen
        return getattr(screen, "editing_panes", screen.views.panes)

    def _editing(self):
        screen = self.v.screen
        editor = getattr(screen, "composer", None)
        if editor and editor.active and (not editor.current() or editor.drag or editor.wish):
            return False
        return (screen.editing and not screen.gesture and not screen.preview and not screen.target
                and self._present(self._draft()))

    def _board(self):
        # LocalViews.stamp is a fresh copy for secondary displays. Compare
        # the main immutable board instead, retaining it across the press.
        main = getattr(getattr(self.v, "displays", None), "main", self.v)
        return getattr(main.screen.views, "stamp", None)

    def _context(self):
        v = self.v
        m = v.screen.views
        board = self._board()
        panes = self._draft() if self.layout else m.panes
        editor = getattr(v.screen, "composer", None) if self.layout else None
        draft = (editor.session, editor.generation) if editor and editor.active else None
        displays = getattr(v, "displays", None)
        basis = (id(v.process), v.process, tuple(panes), draft, self.bank, getattr(m, "screen", None),
                 id(board), board, getattr(m, "_reload_required", False),
                 displays.all() if displays else (), self.ready,
                 (self.book.revision, self.book.slots) if self.book else None)
        return basis, getattr(displays, "line_revision", None), v.entry.get()

    def _view(self, token):
        m = self.v.screen.views
        slot = VIEWS[token]
        view = getattr(m, "slots", {}).get(slot)
        if view is None or getattr(m, "_reload_required", False):
            return None
        # A multi-display view may deliberately leave one screen empty.
        group = getattr(self._board(), "groups", {}).get(slot)
        members = group.values() if group else (view,)
        if not any(member.panes for member in members):
            return None
        return view.name

    def _label(self, token):
        if token in VIEWS:
            return f"Vue {VIEWS[token]} · {self._view(token) or 'Vide'}"
        return token or "Libre"

    def _advance(self, focus=""):
        self.serial += 1
        self.buttons.clear()
        self.row = None
        self.focus = focus

    def reset(self):
        for row in self._strips.values():
            row._clear()
        self._clear()

    def _clear(self):
        owns = self.owner is not None
        self._advance()
        self.owner = self.pending = self.paint = None
        self.review = self.layout = False
        if owns and self.v.modal == "quickey":
            self.v.modal = None
            if self.v.active and not self.v.desk.closing:
                self.v.request()

    def back(self):
        if (row := self._dialog()) is not None:
            return row.back()
        if self.v.modal == "quickey":
            if self.review and self._usable():
                if self.pending is None:
                    self.pending = self.book.slots[self.slot - 1]
                self.review = False
                self._advance("cancel")
                self.v.request()
            else:
                self.reset()
        return "break"

    def _usable(self):
        if self.v.modal != "quickey" or self.owner is None or not self._active():
            return False
        try:
            return self.owner == self._context()
        except TclError:
            return False

    def _select(self, number):
        self.slot = number
        self.pending = self.book.slots[number - 1] if self.ready else None
        fallback = len(TABS) - 1 if self.layout else 0
        self.group = next((i for i, (_, row) in enumerate(TABS) if self.pending in row), fallback)
        self.review = False
        self._advance(f"slot:{number}" if self.ready else "reload")

    def _open(self, number, store):
        # A superseded dialog may belong to a strip that is no longer drawn.
        # It must not reclaim the shared popup or receive a new confirmation.
        main = getattr(self.v, "quickeys", None)
        if main:
            for other in (main, *main._strips.values()):
                if other is not self and other.owner is not None:
                    other._clear()
        if store:
            self.v.entry.delete(0, "end")
        self.owner = self._context()
        self.v.modal = "quickey"
        self._select(number)

    def edit_layout(self):
        """Edit one local strip without leaving or saving the view draft."""
        v = self.v
        if not self._available() or not self._editing() or v.modal or v.focused:
            return False
        v.blur()
        self.layout = True
        self._open(self.slot, False)
        self.group = len(TABS) - 1
        v.canvas.focus_set()
        v.request()
        return True

    def _press(self, op):
        context = self._context()
        value = context[2].strip(" \t")
        store = value.isascii() and value.lower() == "store"
        # A typed Store can precede repaint. It is safe to open the chooser,
        # never to play a key drawn for another command line or view.
        if self.row is None or self.row[0] != context[0] or self.row != context and not store:
            return
        if op == "edit":
            self._open(self.slot, store)
        elif op.startswith("page:"):
            self.first = int(op[5:])
            self._advance()
        elif op.startswith("slot:"):
            number = int(op[5:])
            token = self.book.slots[number - 1] if self.ready else None
            if not self.ready or store or token is None:
                self._open(number, store)
            elif token in VIEWS:
                if value:
                    self.v.reject("Terminer ou effacer la ligne avant de rappeler la vue.")
                    return
                if self._view(token) is None:
                    self.v.reject(f"Vue {VIEWS[token]} vide ou indisponible.")
                    return
                self._advance()
                # Only the numeric slot reaches the standard recall route.
                # It owns display routing and any draft-discard confirmation.
                self.v.windows.recall(VIEWS[token])
            elif token in ALLOWED:
                # Always reuse the normal key route and its live/revision checks.
                # A pending command can only receive more literal tokens.
                if value and token not in keyboard.LITERAL and token != "Select":
                    self.v.reject("Terminer ou effacer la ligne avant cette touche.")
                    return
                self._advance()
                self.v.section.action(token)

    def _commit(self):
        if self.pending in VIEWS and self._view(self.pending) is None:
            self.reset()
            self.v.reject("Vue vide ou indisponible. Reprends l’affectation.")
            return
        try:
            self.book.save(self.slot, self.pending)
        except (OSError, ValueError) as exc:
            self.error = "Écriture non confirmée" if isinstance(exc, OSError) else "Enregistrement refusé"
            self.book.ready = False
            self.owner = self._context()
            self._select(self.slot)
        else:
            self.first = self.slot
            self.reset()
        self._notify()

    def _choose(self, op):
        if op == "cancel":
            self.reset()
        elif op == "back":
            self.back()
        elif op == "reload":
            before = (self.ready, self.book.original if self.book else None)
            self._load()
            self.owner = self._context()
            self._select(self.slot)
            if before != (self.ready, self.book.original if self.book else None):
                self._notify()
        elif not self.ready:
            return
        elif self.review:
            if op == "confirm":
                self._commit()
        elif op.startswith("slot:"):
            self._select(int(op[5:]))
        elif op.startswith("group:"):
            self.group = int(op[6:])
            self._advance(op)
        elif op.startswith("pick:"):
            token = TABS[self.group][1][int(op[5:])]
            if token in VIEWS and self._view(token) is None:
                return
            self.pending = token
            self._advance(op)
        elif op in ("save", "remove"):
            if op == "remove":
                self.pending = None
            if self.book.slots[self.slot - 1] is not None:
                self.review = True
                self._advance("back")
            else:
                self._commit()

    def _key(self, op):
        return f"{self.prefix}{self.serial}:{op}"

    def action(self, key):
        if not isinstance(key, str):
            return False
        if self.preset is not None and key.startswith(PRESET_PREFIX):
            if key.startswith(PRESET_PREFIX + "b"):
                for number, row in self._strips.items():
                    if number != 1 and key.startswith(row.prefix):
                        return row.action(key)
                return True
            return self.preset.action(key)
        if not key.startswith(self.prefix):
            return False
        if self.v.modal == "quickey" and self.owner is None:
            return True
        if not self._active() or self.v.modal not in (None, "quickey"):
            self.reset()
            return True
        if self.v.focused or self.paint is None or key not in self.paint.names:
            return True
        op = key[len(self.prefix):].partition(":")[2]
        if key != self._key(op):
            return True
        try:
            if self.v.modal == "quickey":
                if not self._usable():
                    self.reset()
                elif op in self.buttons:
                    self._choose(op)
            elif self.owner is None:
                self._press(op)
        except (TclError, ValueError, OSError):
            self.reset()
            self.v.reject("Touche indisponible. Vérifier la ligne et les réglages locaux.")
        self.v.request()
        return True

    def _move(self, key):
        order = tuple(self.buttons)
        if self.focus not in self.buttons:
            self.focus = order[0]
        elif key in ("tab", "prevtab"):
            self.focus = order[(order.index(self.focus) + (1 if key == "tab" else -1)) % len(order)]
        else:
            vertical, reverse = key in ("up", "down"), key in ("left", "up")

            def position(op):
                x, y, r, b = self.buttons[op]
                return (y + b, x + r) if vertical else (x + r, y + b)

            a, t = position(self.focus)
            choices = []
            for name in order:
                x, y = position(name)
                delta = (a - x) if reverse else (x - a)
                if delta > 2:
                    choices.append((delta + abs(y - t) * 2, name))
            if choices:
                self.focus = min(choices)[1]

    def key(self, event):
        if (row := self._dialog()) is not None:
            return row.key(event)
        if not self._usable():
            self.reset()
            return "break"
        name = event.keysym.lower()
        if name in ("escape", "f2", "f12"):
            return self.back()
        if self.v.focused or not self.buttons:
            return "break"
        if name == "iso_left_tab" or name == "tab" and int(event.state) & 1:
            name = "prevtab"
        elif keyboard.symbol(event) != name:
            return "break"
        if name in ("tab", "prevtab", "left", "right", "up", "down"):
            self._move(name)
            self.v.request()
        elif name in ("return", "kp_enter", "space") and self.focus in self.buttons:
            self.action(self._key(self.focus))
        return "break"

    def draw(self, p, box):
        x, y, r, b = box
        w, h = r - x, b - y
        # A compact row can still contain pad 1 after a resize. Invalidate the
        # held key even when the same pad number is visible at the new size.
        if self.row_box != tuple(box):
            self.row_box = tuple(box)
            if self.row is not None and self.owner is None:
                self._advance()
        if w <= 2 or h <= 2:
            return
        if self.owner is not None and self.v.modal != "quickey":
            self.reset()
        self.paint = p
        active = self._active() and not self.v.modal
        if active:
            try:
                context = self._context()
            except TclError:
                active = False
                self._advance()
            else:
                if self.row is not None and self.row != context:
                    self._advance()
                self.row = context
        p.box(*box, BLACK)
        title, cells, pager = _cells(box)
        a, t, c, d = title
        size = min(c-a,d-t)
        px = max(10, min(18, int(size * 0.145))) / p.scale
        p.bevel(a + 1, t + 1, c - 1, d - 1, "#292932", 5)
        if size >= 48:
            p.icon("kbd", (a+c)/2, t+(d-t)*.4, min(50, size*.45), WHITE)
        if d-t > 14:
            label = self.title
            if c-a < 64:
                label = f"K{self.bank}" if self.kind == "preset_keys" else "Keys"
            p.txt((a+c)/2, t+(d-t)*(.79 if size >= 48 else .5), label,
                  WHITE if self.ready else RED, px, bold=True, width=c-a-5)
        if active:
            p.region(self._key("edit"), title, "Affecter ou modifier les " + self.title)
        count = len(cells)
        if not count:
            return
        first = (self.first-1) // count * count + 1
        keyword = _keyword(self.row[2]) if active and self.row else None
        for number, rect in enumerate(cells, first):
            self._pad(p, rect, number, active, keyword)
        if pager:
            following = first + count if first + count <= 9 else 1
            label = f"{first}–{min(9,first+count-1)}  ›" if count > 1 else f"{first} ›"
            if pager[2]-pager[0] < 40:
                label = "›"
            p.button(pager, self._key(f"page:{following}") if active else "", label,
                     tip="Touches suivantes", size=px, bold=True)

    def _indicator(self, token, keyword):
        if token in VIEWS:
            if self._view(token) is None:
                return RED
            return WHITE if self.v.screen.views.active == VIEWS[token] else BLACK
        if token == "Align" and getattr(getattr(self.v, "align", None), "mode", None):
            return WHITE
        if token == "Phaser" and self.v.screen.uses("phaser"):
            return WHITE
        return "#96969e" if token == keyword else BLACK

    def _pad(self, p, box, number, active, keyword):
        a,y,c,b = box
        dx,h = c-a,b-y
        size = min(dx,h)
        px = max(10, min(18, int(size*.145))) / p.scale
        if number > 9:
            p.box(a+1,y+1,c-1,b-1,EMPTY)
            return
        token = self.book.slots[number-1] if self.ready else None
        p.bevel(a+1,y+1,c-1,b-1,"#35353e" if token else EMPTY,4)
        p.txt(a+6,y+min(12,h*.24),number,YELLOW if token else SOFT,px,"w",True)
        if token:
            label,ink = token.upper(),WHITE
            lamp = self._indicator(token,keyword)
            radius = max(2.5,min(5,size*.065))
            top = y+min(12,h*.24)
            p.circle(c-6-radius,top,radius,lamp,"#777780")
            if token in VIEWS:
                name = self._view(token)
                label,ink = name or "Vide",WHITE if name else RED
                if dx >= 46:
                    p.txt(c-10-2*radius,top,f"V{VIEWS[token]}",CYAN if name else RED,
                          px,"e",True,width=dx-26-2*radius)
            for points in range(max(10,int(min(22,size*.19))),9,-1):
                if p.face(points/p.scale,True).measure(label) <= dx-9:
                    break
            else:
                label = SHORT.get(token,label)
            p.txt((a+c)/2,y+h*(.68 if h<47 else .58),label,ink,points/p.scale,bold=True,width=dx-7)
        if active:
            tip = keyboard.TIPS.get(token,self._label(token)) if token else "Affecter une touche"
            p.region(self._key(f"slot:{number}"),box,f"{self.title} {number} · {tip}")

    def popup(self, p, box):
        if (owner := self._dialog()) is not None:
            return owner.popup(p, box)
        if not self._usable():
            self.reset()
            return
        self.paint = p
        self.buttons.clear()
        p.box(*box, BLACK)
        p.region("blank", box)
        x, y, r, b = box
        width, height = r - x, b - y
        scale = max(0.8, min(1.45, p.scale))
        w, h = min(820 * scale, width - 8), min(510 * scale, height - 8)
        x, y = x + (width - w) / 2, y + (height - h) / 2
        r, b = x + w, y + h
        row = h / 8
        size = min(18, max(10, min(row * 0.35, w / 46))) / p.scale

        def button(op, area, label, selected=False, tip="", color=None):
            self.buttons[op] = area
            p.button(area, self._key(op), label, selected, fg=color, tip=tip, size=size, bold=True)
            if self.focus == op:
                a, t, c, d = area
                p.box(a + 2, t + 2, c - 3, d - 3, "", CYAN)

        if w < 348 or h < 219:
            self.focus = "cancel"
            button(
                "cancel", (x, y, r, b), "Fermer " + self.title, tip="Agrandir le pupitre pour modifier les touches"
            )
            return
        p.box(x, y, r, b, DARK)
        p.box(x, y, r, y + row, CAP)
        p.icon("kbd", x + row * 0.52, y + row / 2, row * 0.58, BLACK)
        p.txt(
            x + row,
            y + row / 2,
            f"{self.title}   ·   Touche {self.slot}" + ("   ·   Réglage local" if self.layout else ""),
            BLACK,
            size * 1.25,
            "w",
            True,
            width=w - 2 * row - 6,
        )
        button("cancel", (r - row, y, r, y + row), "×", tip="Fermer sans modifier")
        if not self.ready:
            p.txt(
                x + w / 2,
                y + 3 * row,
                self.error or "Affectations indisponibles",
                RED,
                size * 1.2,
                bold=True,
                width=w - 12,
            )
            p.txt(x + w / 2, y + 4 * row, "Vérifier le fichier local puis relire.", SOFT, size, width=w - 12)
            button("reload", (x + w * 0.23, y + 5 * row, x + w * 0.77, y + 6 * row), "Relire", True)
            return

        old = self.book.slots[self.slot - 1]
        view_change = old in VIEWS or self.pending in VIEWS
        summary = f"{self._label(old)}    →    {self._label(self.pending)}"
        if self.review:
            title = "Remplacer cette touche ?" if self.pending else "Libérer cette touche ?"
            p.txt(x + w / 2, y + 2.55 * row, title, WHITE, size * 1.25, bold=True, width=w - 10)
            if view_change:
                p.txt(x + w/2, y + 3.6*row, self._label(old), SOFT, size, width=w - 10)
                p.txt(x + w/2, y + 4.6*row, "→ " + self._label(self.pending),
                      YELLOW, size, bold=True, width=w - 10)
            else:
                p.txt(x + w / 2, y + 4 * row, summary, YELLOW, size * 1.1, bold=True, width=w - 10)
            button("back", (x + w * 0.12, b - 2 * row, x + w * 0.49, b - row), "Retour")
            button("confirm", (x + w * 0.51, b - 2 * row, x + w * 0.88, b - row), "Confirmer", True)
            return

        for i, token in enumerate(self.book.slots):
            a, c = x + i * w / 9, x + (i + 1) * w / 9
            button(
                f"slot:{i+1}",
                (a, y + row, c, y + 2 * row),
                str(i + 1),
                i + 1 == self.slot,
                f"Touche {i+1} · {self._label(token)}",
            )
            if token:
                p.box(a + 6, y + 2 * row - 5, c - 6, y + 2 * row - 3, YELLOW if i + 1 == self.slot else SOFT)
        dx = w / len(TABS)
        for i, (title, _) in enumerate(TABS):
            button(
                f"group:{i}", (x + i * dx, y + 2 * row, x + (i + 1) * dx, y + 3 * row), title, i == self.group
            )
        dx = w / 4
        for i, token in enumerate(TABS[self.group][1]):
            line, col = divmod(i, 4)
            a, t = x + col * dx, y + (line + 3) * row
            rect = a, t, a + dx, t + row
            if token in VIEWS:
                name = self._view(token)
                if not name:
                    p.button(rect, "", f"{i+1} · Vide", fg=SOFT, bg=EMPTY, size=size)
                    continue
                label, tip = f"{i+1} · {name}", self._label(token)
            else:
                label = token
                tip = keyboard.TIPS.get(token) or keyboard.PANELS.get(token, ("", token))[1]
            button(f"pick:{i}", rect, label, token == self.pending, tip)
        note = (f"Touche {self.slot}    ·    {self._label(self.pending)}"
                if view_change or self.pending == old else summary)
        p.txt(
            x + w / 2,
            b - 1.5 * row,
            note,
            YELLOW if self.pending != old else SOFT,
            size,
            bold=True,
            width=w - 12,
        )
        button("reload", (x, b - row, x + dx, b), "Relire", tip="Relire les affectations du disque")
        if old:
            button("remove", (x + dx, b - row, x + 2 * dx, b), "Libérer", color=RED)
        if self.pending and self.pending != old:
            button("save", (x + 2 * dx, b - row, r, b), "Remplacer" if old else "Affecter", True,
                   "Affectation locale indépendante de l’enregistrement de la vue")
