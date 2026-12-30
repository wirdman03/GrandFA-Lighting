"""Private, named operator preferences for the desk. No engine or show commands."""

from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import re
from string import ascii_lowercase
from tkinter import TclError
from types import MappingProxyType
import unicodedata

if __package__:
    from . import surface_keys as keyboard
    from .local_files import LocalSetting
    from .surface_views import _create_parent
    from .surface_paint import (
        BLACK,
        DARK,
        KEY,
        BAR,
        SELECT,
        LINE,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        GREEN,
        CYAN,
        ORANGE,
        RED,
    )
else:
    import surface_keys as keyboard
    from local_files import LocalSetting
    from surface_views import _create_parent
    from surface_paint import (
        BLACK,
        DARK,
        KEY,
        BAR,
        SELECT,
        LINE,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        GREEN,
        CYAN,
        ORANGE,
        RED,
    )


FORMAT, FILENAME = "lanterne-profils-pupitre", "surface-operators.json"
MAX_SLOTS, MAX_NAME, LIMIT = 16, 36, 64 * 1024
LOOKS = {"default": "Standard", "graphite": "Graphite", "contrast": "Contraste", "night": "Nuit"}
LIGHTS = (100, 90, 80, 70)
UNITS = ("Percent", "DMX", "16 Bit")
PREFIX = "operator:"
# Existing, named Command Section operations only. Transport, output, macros,
# editing of the command line, function keys and OS modifiers are not programmable.
TOKENS = (
    "Fixture",
    "Group",
    "Preset",
    "Sequence",
    "Cue",
    "Store",
    "At",
    "Thru",
    "Full",
    "Select",
    "Goto",
    "Set",
    "Previous",
    "Next",
    "Page+",
    "Page-",
    "List",
    "Assign",
    "Edit",
    "Update",
    "Copy",
    "Time",
    "Align",
    "Highlt",
    "Channel",
    "Prvw",
    "Help",
)
CODES = frozenset(ascii_lowercase) | {"ctrl+" + k for k in "bekr"} | {"alt+" + k for k in "jkr"}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _slot(n):
    _require(type(n) is int and 1 <= n <= MAX_SLOTS, "Emplacement de 1 à 16 attendu.")
    return n


def _name(value):
    _require(type(value) is str and value.isprintable(), "Nom sur une seule ligne attendu.")
    value = unicodedata.normalize("NFC", value.strip())
    _require(1 <= len(value) <= MAX_NAME, "Choisir un nom de 1 à 36 caractères.")
    return value


def _master(key):
    if type(key) is not str or not re.fullmatch(r"[pg][1-9][0-9]{0,4}", key):
        return False
    return int(key[1:]) <= (16 if key[0] == "p" else 65535)


def _hint(code):
    return "+".join(k.title() for k in code.split("+"))


def bindings(changes):
    """Compile a new pair of immutable tables, preserving the built-in aliases."""
    _require(type(changes) is tuple and len(changes) <= len(TOKENS), "Liste de raccourcis invalide.")
    custom = {}
    for pair in changes:
        _require(type(pair) is tuple and len(pair) == 2, "Raccourci invalide.")
        token, code = pair
        _require(
            type(token) is str and token in TOKENS and token not in custom,
            "Fonction inconnue, réservée ou en double.",
        )
        _require(type(code) is str and (not code or code in CODES), "Touche réservée ou indisponible.")
        _require(code != keyboard.SHORTCUTS[token].lower(), "Retirer le doublon de la touche standard.")
        custom[token] = code
    # Remove *all* aliases for a reassigned token, e.g. Prior and PageUp.
    keys = {key: token for key, token in keyboard.KEYS.items() if token not in custom}
    hints = dict(keyboard.SHORTCUTS)
    for token, code in custom.items():
        if code:
            if code in keys:
                raise ValueError(f"{_hint(code)} est déjà affecté à {keys[code]}.")
            keys[code] = token
        hints[token] = _hint(code)
    return MappingProxyType(keys), MappingProxyType(hints)


@dataclass(frozen=True, slots=True)
class Profile:
    name: str
    look: str
    light: int
    masters: tuple
    encoders: bool
    unit: str
    rail: bool
    shortcuts: tuple = ()

    def __post_init__(self):
        _require(_name(self.name) == self.name, "Nom non normalisé.")
        _require(type(self.look) is str and self.look in LOOKS, "Thème inconnu.")
        _require(type(self.light) is int and self.light in LIGHTS, "Éclairage inconnu.")
        _require(
            type(self.masters) is tuple
            and len(self.masters) == 4
            and all(map(_master, self.masters))
            and len(set(self.masters)) == 4,
            "Quatre affectations F7 distinctes attendues.",
        )
        _require(type(self.encoders) is bool and type(self.rail) is bool, "Indicateur d’affichage invalide.")
        _require(type(self.unit) is str and self.unit in UNITS, "Unité inconnue.")
        bindings(self.shortcuts)
        _require(tuple(sorted(self.shortcuts)) == self.shortcuts, "Raccourcis non ordonnés.")

    def assign(self, token, code):
        _require(token in TOKENS and type(code) is str, "Affectation invalide.")
        owner = bindings(self.shortcuts)[0].get(code)
        if owner and owner != token:
            raise ValueError(f"{_hint(code)} est déjà affecté à {owner}.")
        current = dict(self.shortcuts)
        if code == keyboard.SHORTCUTS[token].lower():
            current.pop(token, None)
        else:
            current[token] = code
        return replace(self, shortcuts=tuple(sorted(current.items())))


def _invalid(_):
    raise ValueError("Nombre invalide dans les profils.")


def _unique(items):
    obj = dict(items)
    _require(len(obj) == len(items), "Clé répétée dans les profils.")
    return obj


def _exact(obj, keys):
    _require(type(obj) is dict and obj.keys() == set(keys), "Champ de profil inconnu ou manquant.")


def _decode(raw):
    _require(type(raw) is bytes and 0 < len(raw) <= LIMIT, "Fichier de profils vide ou trop grand.")
    try:
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_invalid,
            parse_float=_invalid,
            parse_int=lambda x: int(x) if len(x) <= 5 else _invalid(x),
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Fichier de profils illisible.") from None
    _exact(doc, ("format", "version", "profiles", "default"))
    _require(
        doc["format"] == FORMAT and type(doc["version"]) is int and doc["version"] == 1,
        "Format de profils inconnu.",
    )
    entries = doc["profiles"]
    _require(type(entries) is list and len(entries) <= MAX_SLOTS, "Seize profils maximum.")
    rows, names = {}, set()
    for item in entries:
        _exact(item, ("slot", "name", "look", "light", "masters", "encoders", "unit", "rail", "shortcuts"))
        slot = _slot(item.pop("slot"))
        _require(slot not in rows, "Emplacement de profil répété.")
        _require(
            type(item["masters"]) is list and type(item["shortcuts"]) is dict,
            "Affectations de profil invalides.",
        )
        item["masters"] = tuple(item["masters"])
        item["shortcuts"] = tuple(sorted(item["shortcuts"].items()))
        profile = Profile(**item)
        folded = profile.name.casefold()
        _require(folded not in names, "Ce nom est déjà utilisé.")
        rows[slot] = profile
        names.add(folded)
    default = doc["default"]
    _require(default is None or _slot(default) in rows, "Profil par défaut introuvable.")
    return MappingProxyType(dict(sorted(rows.items()))), default


def _encode(rows, default):
    items = [{"slot": n, **asdict(row), "shortcuts": dict(row.shortcuts)} for n, row in sorted(rows.items())]
    doc = {"format": FORMAT, "version": 1, "default": default, "profiles": items}
    return (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


class Profiles:
    """Bound to the same preference directory as the local view buttons."""

    def __init__(self, view_path):
        path = Path(view_path)
        _require(
            path.is_absolute()
            and ".." not in path.parts
            and path.suffix.lower() == ".json"
            and not str(path).startswith(("//", "\\\\"))
            and path.name.casefold() != FILENAME,
            "Emplacement local des vues attendu.",
        )
        self._file = LocalSetting(path.with_name(FILENAME), LIMIT)
        self._slots = MappingProxyType({})
        self._default = self._original = None
        self.ready = False

    @property
    def path(self):
        return self._file.path

    @property
    def slots(self):
        return self._slots

    @property
    def default(self):
        return self._default

    def _read(self):
        try:
            return self._file.read()
        except FileNotFoundError:
            if self._file.directory is not None:
                raise
            return None

    def load(self):
        self.ready = False
        raw = self._read()
        slots, default = (MappingProxyType({}), None) if raw is None else _decode(raw)
        self._slots, self._default, self._original = slots, default, raw
        self.ready = True

    def _get(self, slot):
        _require(self.ready and _slot(slot) in self._slots, "Relire ou choisir un profil existant.")
        return self._slots[slot]

    def recall(self, slot):
        profile = self._get(slot)
        self.ready = False
        _require(self._read() == self._original, "Profils modifiés ailleurs. Relire avant le rappel.")
        self.ready = True
        return profile

    def _publish(self, rows, default):
        _require(self.ready, "Relire les profils avant tout changement.")
        raw = _encode(rows, default)
        checked, initial = _decode(raw)
        _require((checked, initial) == (rows, default), "Écart avant enregistrement du profil.")
        self.ready = False
        if self._file.directory is None:
            _create_parent(self.path.parent)
        self._file.publish(raw, self._original)
        self._slots, self._default, self._original = checked, initial, raw
        self.ready = True

    def store(self, slot, profile, *, overwrite=False):
        slot = _slot(slot)
        _require(type(profile) is Profile, "Profil invalide.")
        _require(
            type(overwrite) is bool and overwrite == (slot in self._slots),
            "Confirmer le remplacement de ce profil.",
        )
        self._publish({**self._slots, slot: profile}, self._default)

    def rename(self, slot, name):
        self.store(slot, replace(self._get(slot), name=_name(name)), overwrite=True)

    def delete(self, slot):
        self._get(slot)
        self._publish(
            {n: row for n, row in self._slots.items() if n != slot},
            None if self._default == slot else self._default,
        )

    def set_default(self, slot):
        if slot is not None:
            self._get(slot)
        self._publish(self._slots, slot)


def groups(v, profile):
    """Report proven absences separately from groups outside the current page."""
    ids = [int(m[1:]) for m in profile.masters if m.startswith("g")]
    if not ids:
        return ""
    page = v.data if v.live else None
    counts = {row.id: row.group for row in page.pools} if page is not None else {}
    missing = ", ".join(f"G{n}" for n in ids if counts.get(n) == 0)
    unknown = ", ".join(f"G{n}" for n in ids if n not in counts)
    return "   ·   ".join(
        t
        for t in (
            ("Groupe absent ou vide   " + missing) if missing else "",
            ("À vérifier hors page   " + unknown) if unknown else "",
        )
        if t
    )


class Operator:
    """One local overlay. Opening it never applies or saves a profile."""

    def __init__(self, v):
        self.v = v
        self._view_path = Path(v.screen.views.path)
        self.book = Profiles(self._view_path)
        self.changes = ()
        self.keys, self.hints = bindings(self.changes)
        self.serial = 0
        self.slot = 1
        self._clear()

    def _clear(self):
        self.draft = self.review = self.token = None
        self.text = self.message = self.modifier = ""
        self.ink = SOFT
        self.rename = self.highlight = self.upper = False
        self.page = 0
        self._show("home", f"slot{self.slot}")

    def _show(self, mode, focus=None):
        self.mode = mode
        self.focus = focus
        self.serial += 1
        self.buttons = {}
        self.message = ""

    def _say(self, message, ink=ORANGE):
        self.message, self.ink = message, ink

    def _usable(self):
        v = self.v
        return v.active and not v.guard.active and not v.desk.closing and v.modal == "operator"

    def _checked_path(self):
        _require(
            self._view_path == self.v.screen.views.path, "Emplacement des vues modifié. Rouvrir le pupitre."
        )

    def _reload(self):
        self._clear()
        try:
            self._checked_path()
            self.book.load()
            self.slot = self.book.default or next(iter(self.book.slots), 1)
            self.focus = f"slot{self.slot}"
            self._say("Sélectionner une case puis choisir une action.", SOFT)
        except (ValueError, OSError):
            self.book.ready = False
            self._say("Profils illisibles · Aucun changement · Relire", RED)

    def open(self):
        v = self.v
        if not v.active or v.guard.active or v.desk.closing or v.modal not in (None, "menu"):
            return False
        v.modal = "operator"
        self._reload()
        v.request()
        return True

    def reset(self):
        self._clear()
        if self.v.modal == "operator":
            self.v.modal = None
            self.v.request()

    def cancel(self):
        """A focus loss never validates an open confirmation or a key capture."""
        if self.v.modal == "operator" and self.mode in ("confirm", "capture"):
            self.back()
            self._say("Validation interrompue · Vérifier avant de reprendre")

    def back(self):
        if not self._usable():
            return "break"
        if self.mode == "home":
            self.v.modal = "menu"
            self.v.main_menu.open("settings")
        elif self.mode == "confirm":
            self._show(self.review[0])
            self.review = None
        elif self.mode == "capture":
            self._show("keys", "token" + str(TOKENS.index(self.token)))
        elif self.mode == "keys":
            self._show("edit", "keys")
        elif self.mode == "name" and not self.rename:
            self._show("edit", "name")
        else:
            self._clear()
        self.v.request()
        return "break"

    def _capture(self, name):
        v = self.v
        return Profile(
            name,
            v.main_menu.look,
            v.main_menu.light,
            tuple(v.masters.slots),
            v.encoders,
            v.unit,
            v.rail,
            self.changes,
        )

    def _naming(self, rename=False):
        self.rename = rename
        self.text, self.highlight = self.draft.name, True
        self.upper = False
        self._show("name", "okname")

    def _stage(self, verb, profile):
        self.review = self.mode, verb, profile, self.slot, self.book.slots, self.v.process
        self._show("confirm", "cancel")

    def _recall(self, profile):
        v = self.v
        # No command dispatch, macro, flash release or fabricated group membership.
        _require(
            not v.section.flash and not v.play.moving() and not v.masters.pending and not v.masters.drag,
            "Attendre la fin du contact ou du réglage en cours.",
        )
        keys, hints = bindings(profile.shortcuts)
        old = v.main_menu.look, v.main_menu.light
        v.main_menu.look, v.main_menu.light = profile.look, profile.light
        try:
            v.main_menu.scheme()
        except (TclError, ValueError, OSError):
            v.main_menu.look, v.main_menu.light = old
            v.main_menu.scheme()
            raise
        v.section.cancel()
        v.section.enabled = v.section.latched = False
        v.masters.reset()
        v.masters.slots = list(profile.masters)
        v.encoders, v.unit, v.rail = profile.encoders, profile.unit, profile.rail
        self.changes, self.keys, self.hints = profile.shortcuts, keys, hints
        v.geometry = None

    def _commit(self):
        previous, verb, profile, slot, rows, process = self.review
        self.review = None
        self._show(previous)
        self._checked_path()
        _require(
            self.slot == slot and self.book.slots is rows and process is self.v.process,
            "Contexte modifié. Vérifier la sélection.",
        )
        message = "Profil enregistré · Rappeler pour appliquer"
        if verb == "save":
            self.book.store(slot, profile, overwrite=slot in rows)
        elif verb == "rename":
            self.book.rename(slot, profile.name)
            message = "Profil renommé"
        elif verb == "delete":
            self.book.delete(slot)
            message = "Profil supprimé · Réglages du pupitre conservés"
        elif verb == "default":
            self.book.set_default(None if self.book.default == slot else slot)
            message = "Présélection mise à jour · Aucun rappel automatique"
        elif verb == "recall":
            _require(self.book.recall(slot) == profile, "Profil différent. Relire.")
            self._recall(profile)
            message = "Profil rappelé · ShCuts désactivé"
        else:
            raise ValueError("Action inconnue.")
        self._clear()
        self._say(message, GREEN)

    def _home(self, op):
        if op == "reload":
            self._reload()
            return
        if not self.book.ready:
            return
        if op.startswith("slot"):
            self.slot = _slot(int(op[4:]))
            self._show("home", op)
            return
        selected = self.book.slots.get(self.slot)
        if op == "store":
            self.draft = self._capture(selected.name if selected else f"Profil {self.slot}")
            if selected:
                self._show("edit", "save")
                self._say("Copie du pupitre actuel · Le profil reste intact avant validation", CYAN)
            else:
                self._naming()
        elif selected:
            if op == "edit":
                self.draft = selected
                self._show("edit", "keys")
            elif op == "rename":
                self.draft = selected
                self._naming(True)
            elif op in ("recall", "delete", "default"):
                self._stage(op, selected)

    def _edit(self, op):
        if op == "name":
            self._naming()
        elif op == "keys":
            self.page = 0
            self._show("keys", "token0")
        elif op == "save":
            self._stage(op, self.draft)
        else:
            if op == "masters":
                value = tuple(self.v.masters.slots)
            elif op in ("encoders", "rail"):
                value = not getattr(self.draft, op)
            elif op in ("look", "light", "unit"):
                options = {"look": tuple(LOOKS), "light": LIGHTS, "unit": UNITS}[op]
                value = options[(options.index(getattr(self.draft, op)) + 1) % len(options)]
            else:
                return
            self.draft = replace(self.draft, **{op: value})
            self._show("edit", op)

    def _type(self, text):
        value = unicodedata.normalize("NFC", ("" if self.highlight else self.text) + text)
        _require(value.isprintable() and len(value) <= MAX_NAME, "Nom de 36 caractères maximum.")
        self.text, self.highlight = value, False
        self.message = ""

    def _name_action(self, op):
        if op == "okname":
            profile = replace(self.draft, name=_name(self.text))
            if self.rename:
                self._stage("rename", profile)
            else:
                self.draft = profile
                self._show("edit", "save")
        elif op == "erase":
            self._type("")
            self.text = self.text[:-1]
        elif op == "case":
            self.upper = not self.upper
            self._show("name", "case")
        elif op.startswith("letter:"):
            self._type(op[7:])

    def _keys_action(self, op):
        if op.startswith("token"):
            self.token = TOKENS[int(op[5:])]
            self.modifier = ""
            self._show("capture", "back")
        elif op in ("prev", "next"):
            self.page = (self.page + (-1 if op == "prev" else 1)) % 3
            self._show("keys", op)
        elif op == "resetkeys":
            self.draft = replace(self.draft, shortcuts=())
            self._show("keys", op)
            self._say("Touches standard dans le brouillon", CYAN)
        elif op == "donekeys":
            self._show("edit", "keys")

    def _assign(self, code):
        self.draft = self.draft.assign(self.token, code)
        self._show("keys", "token" + str(TOKENS.index(self.token)))
        self._say("Brouillon modifié · Enregistrer le profil puis le rappeler", CYAN)

    def _capture_action(self, op):
        if op in ("ctrl", "alt"):
            self.modifier = "" if self.modifier == op + "+" else op + "+"
            self._show("capture", op)
        elif op.startswith("code:"):
            self._assign(self.modifier + op[5:])
        elif op == "unassign":
            self._assign("")
        elif op == "standard":
            self._assign(keyboard.SHORTCUTS[self.token].lower())

    def _error(self, exc):
        if not self.book.ready or isinstance(exc, OSError):
            self._clear()
            if isinstance(exc, ValueError) and "ailleurs" in str(exc):
                self._say("Profils modifiés ailleurs · Relire avant de poursuivre", RED)
            else:
                self._say("Résultat non confirmé · Relire avant de poursuivre", RED)
        elif isinstance(exc, TclError):
            self._say("Affichage indisponible · Vérifier le pupitre", RED)
        else:
            self._say(str(exc), ORANGE)

    def _activate(self, op):
        if op not in self.buttons:
            return
        self.message = ""
        self.focus = op
        try:
            if op == "close":
                self.reset()
            elif op in ("back", "cancel"):
                self.back()
            elif self.mode == "confirm" and op == "apply":
                self._commit()
            elif self.mode == "home":
                self._home(op)
            elif self.mode == "edit":
                self._edit(op)
            elif self.mode == "name":
                self._name_action(op)
            elif self.mode == "keys":
                self._keys_action(op)
            elif self.mode == "capture":
                self._capture_action(op)
        except (ValueError, OSError, TclError) as exc:
            self._error(exc)
        self.v.request()

    def region(self, op):
        return f"{PREFIX}{self.serial}:{op}"

    def action(self, key):
        if not self._usable() or not key or not key.startswith(PREFIX):
            return False
        op = key.split(":", 2)[-1]
        if key == self.region(op):
            self._activate(op)
        return True

    def _move(self, direction):
        if not self.buttons:
            return
        order = list(self.buttons)
        if self.focus not in self.buttons:
            self.focus = order[0]
            return
        if direction in ("tab", "prevtab"):
            offset = 1 if direction == "tab" else -1
            self.focus = order[(order.index(self.focus) + offset) % len(order)]
            return
        forward = direction in ("right", "down")
        vertical = direction in ("up", "down")

        def center(rect):
            x, y, r, b = rect
            return ((y + b) / 2, (x + r) / 2) if vertical else ((x + r) / 2, (y + b) / 2)

        a, t = center(self.buttons[self.focus])
        candidates = []
        for name, box in self.buttons.items():
            x, y = center(box)
            dx = (x - a) if forward else (a - x)
            if dx > 1:
                candidates.append((dx + abs(y - t) * 2, name))
        if candidates:
            self.focus = min(candidates)[1]

    def key(self, event):
        if not self._usable() or self.v.focused:
            return "break"
        key = event.keysym.lower()
        if list(self.buttons) == ["close"]:
            if key in ("f2", "f12", "return", "kp_enter", "escape"):
                self.reset()
            return "break"
        code = keyboard.symbol(event)
        if key == "escape":
            return self.back()
        if key in ("f2", "f12") and self.mode != "capture":
            self.reset()
            return "break"
        if key in ("control_l", "control_r", "alt_l", "alt_r", "shift_l", "shift_r"):
            return "break"
        try:
            if key == "iso_left_tab" or (key == "tab" and int(event.state) & 1):
                self._move("prevtab")
            elif code in ("tab", "left", "right", "up", "down"):
                self._move(code)
            elif code in ("return", "kp_enter") or code == "space" and self.mode != "name":
                self._activate(self.focus)
            elif self.mode == "name":
                if code == "backspace":
                    self._name_action("erase")
                elif event.char and event.char.isprintable() and not int(event.state) & 0x4C:
                    self._type(event.char)
                    self.focus = "okname"
            elif self.mode == "capture":
                if not code or code not in CODES:
                    raise ValueError("Touche réservée ou indisponible.")
                self._assign(code)
            elif code == "backspace":
                return self.back()
        except ValueError as exc:
            self._error(exc)
        self.v.request()
        return "break"

    def draw(self, p, box):
        self.buttons = {}
        if self._usable():
            _Dialog(self, p, box).draw()


class _Dialog:
    def __init__(self, controller, paint, box):
        self.o, self.p = controller, paint
        self.box = box
        x, y, r, b = box
        self.s = min(paint.scale, max(0.72, (r - x) / 900), max(0.72, (b - y) / 510))
        w, h = min(r - x - 10, 1024 * self.s), min(b - y - 10, 632 * self.s)
        self.x, self.y = (x + r - w) / 2, (y + b - h) / 2
        self.r, self.b = self.x + w, self.y + h
        self.w, self.h = w, h
        self.gap = max(3, round(6 * self.s))
        self.step = max(24, round(41 * self.s))
        self.small = self.w < 720 * self.s

    def text(self, box, text, ink=WHITE, size=16, bold=False, align="center"):
        x, y, r, b = box
        if r - x < 10 or b - y < 9:
            return
        point = max(10, min(round(size * self.s), int((b - y) * 0.72)))
        while point > 10 and self.p.face(point / self.p.scale, bold).measure(text) > r - x - 7:
            point -= 1
        at = x + 4 if align == "w" else r - 4 if align == "e" else (x + r) / 2
        self.p.txt(at, (y + b) / 2, text, ink, point / self.p.scale, align, bold, r - x - 7)

    def register(self, op, box, tip):
        self.o.buttons[op] = box
        self.p.region(self.o.region(op), box, tip)

    def tile(
        self,
        box,
        op,
        label,
        detail="",
        *,
        enabled=True,
        active=False,
        ink=WHITE,
        accent=CYAN,
        bg=KEY,
        tip="",
        size=16,
    ):
        x, y, r, b = box
        p, o = self.p, self.o
        key = o.region(op)
        focused = enabled and o.focus == op
        pressed = enabled and o.v.focused and o.v.focused[0] == key
        bg = SELECT if pressed or active else bg if enabled else DARK
        radius = min(8 * self.s, (b - y) * 0.2)
        p.rounded(x + 1, y + 1, r - 1, b - 1, bg, radius, SOFT if focused else "", max(1, self.s * 1.5))
        if active:
            p.box(x + 5, y + 1, r - 5, y + 4, YELLOW)
        if enabled:
            self.register(op, box, tip or " · ".join(v for v in (label, detail) if v))
        fg = DIM if not enabled else YELLOW if active else ink
        if detail and b - y >= 36:
            mid = y + (b - y) * 0.51
            self.text((x + 2, y + 2, r - 2, mid), label, fg, size, True)
            self.text((x + 2, mid, r - 2, b - 2), detail, accent if enabled else DIM, size - 1, True)
        else:
            caption = label + "  " + detail if detail else label
            self.text((x, y, r, b), caption, fg, size, True)

    def grid(self, box, cols, rows, i):
        x, y, r, b = box
        gap = self.gap
        dx, dy = (r - x + gap) / cols, (b - y + gap) / rows
        col, row = i % cols, i // cols
        return (x + dx * col, y + dy * row, x + dx * (col + 1) - gap, y + dy * (row + 1) - gap)

    def draw(self):
        p, o = self.p, self.o
        p.region("blank", self.box)
        if self.w < 330 or self.h < 228:
            self.tile(self.box, "close", "Profils · Agrandir ou fermer")
            return
        x, y, r, b = self.x, self.y, self.r, self.b
        p.box(x - 3, y - 3, r + 3, b + 3, BLACK)
        p.rounded(x, y, r, b, "#9a9bac", 10 * self.s)
        bottom = b - 5 * self.s
        head = y + min(58 * self.s, self.h * 0.14)
        p.rounded(x + 3, head, r - 3, bottom, BLACK, 7 * self.s)
        p.box(x + 3, head, r - 3, head + 12, BLACK)
        side = min(56 * self.s, (r - x) * 0.105)
        p.line(x + side, y, x + side, head, color=BLACK)
        p.line(r - side, y, r - side, head, color=BLACK)
        self.register("back", (x, y, x + side, head), "Retour")
        self.register("close", (r - side, y, r, head), "Fermer sans autre changement")
        self.text((x, y, x + side, head), "‹", BLACK, 36, True)
        self.text((r - side, y, r, head), "×", BLACK, 30, True)
        right = r - side
        if o.mode == "home":
            q = right - round(84 * self.s)
            self.tile((q + 1, y + 1, right - 2, head - 1), "reload", "Relire", bg="#585862")
            right = q
        title = {
            "home": "Profils opérateur",
            "edit": "Modifier le profil",
            "name": "Nom du profil",
            "keys": f"ShCuts   ·   Touches   {o.page+1}/3",
            "capture": "ShCuts   ·   " + str(o.token),
            "confirm": "Vérification",
        }[o.mode]
        if not self.small and o.mode == "home":
            title += f"    ·    {len(o.book.slots)}/16"
        elif not self.small:
            title += f"    ·    {o.slot:02d}"
        self.text((x + side + 7, y, right - 4, head), title, BLACK, 21, True, "w")
        pad = max(6, round(13 * self.s))
        x, r = x + pad, r - pad
        footer = bottom - min(40 * self.s, self.h * 0.113)
        self.body = x, head + pad, r, footer - self.gap
        getattr(self, o.mode)()
        p.box(x, footer, r, bottom - 1, DARK)
        hints = {
            "home": "Le profil par défaut est présélectionné. Le rappel reste manuel.",
            "edit": "Brouillon local · Enregistrer puis rappeler pour appliquer",
            "name": "Saisir un nom unique · 36 caractères au maximum",
            "keys": "Choisir une fonction pour modifier sa touche",
            "capture": "Choisir une lettre ou presser une touche du clavier",
            "confirm": "Annuler avec Échap · Aucune commande envoyée",
        }
        self.text(
            (x + 3, footer, r - 3, bottom - 1),
            o.message or hints[o.mode],
            o.ink if o.message else SOFT,
            15,
            True,
            "w",
        )

    def _summary(self, box, row):
        x, y, r, b = box
        self.p.box(*box, DARK)
        warning = groups(self.o.v, row)
        masters = "   ".join(key.upper() for key in row.masters)
        label = f"{row.name}   ·   {LOOKS[row.look]}  {row.light}%   ·   {row.unit}"
        details = f"F7   {masters}   ·   ShCuts   {len(row.shortcuts)} modif."
        line = y + (b - y) * 0.5
        if warning:
            self.text((x + 4, y, r - 4, line), label + "   ·   " + details, WHITE, 15, True, "w")
            self.text((x + 4, line, r - 4, b), warning, ORANGE, 15, True, "w")
        else:
            self.text((x + 4, y, r - 4, line), label, WHITE, 15, True, "w")
            self.text((x + 4, line, r - 4, b), details, CYAN, 15, False, "w")

    def home(self):
        x, y, r, b = self.body
        o, p = self.o, self.p
        if not o.book.ready:
            self.text((x, y, r, b), "Profils indisponibles · Utiliser Relire", ORANGE, 18, True)
            return
        rows = 2 if self.small else 1
        top = b - min((b - y) * (0.29 if self.small else 0.2), 59 * self.s * rows)
        end = top - self.gap
        band = end - min(66 * self.s, (end - y) * 0.24)
        for slot in range(1, MAX_SLOTS + 1):
            row = o.book.slots.get(slot)
            area = self.grid((x, y, r, band - self.gap), 4, 4, slot - 1)
            l, t, a, d = area
            text = row.name if row else "Libre"
            current, default = o.slot == slot, o.book.default == slot
            op = f"slot{slot}"
            pressed = o.v.focused and o.v.focused[0] == o.region(op)
            p.rounded(
                l + 1,
                t + 1,
                a - 1,
                d - 1,
                SELECT if current or pressed else KEY if row else DARK,
                7 * self.s,
                SOFT if o.focus == op else "",
                max(1, self.s * 1.5),
            )
            if current:
                p.box(l + 5, t + 1, a - 5, t + 4, YELLOW)
            number = l + min(47 * self.s, (a - l) * 0.28)
            self.text((l, t, number, d), f"{slot:02d}", YELLOW if current else SOFT, 18, True)
            p.line(number, t + (d - t) * 0.22, number, d - (d - t) * 0.22, color=LINE)
            if default:
                p.circle(a - 10, t + 9, 3.3, GREEN, "")
            if row and d - t > 43:
                mid = t + (d - t) * 0.54
                self.text((number + 4, t + 2, a - 5, mid), text, YELLOW if current else WHITE, 17, True, "w")
                detail = "Par défaut" if default else f"{LOOKS[row.look]}   {row.light}%"
                self.text((number + 4, mid, a - 3, d - 2), detail, GREEN if default else SOFT, 14, False, "w")
            else:
                self.text(
                    (number + 2, t, a - 3, d),
                    text,
                    YELLOW if current else WHITE if row else DIM,
                    15,
                    bool(row),
                    "w",
                )
            self.register(op, area, f"{slot} · {text}" + (" · Par défaut" if default else ""))
        selected = o.book.slots.get(o.slot)
        if selected:
            self._summary((x, band, r, end), selected)
        else:
            p.box(x, band, r, end, DARK)
            self.text((x, band, r, end), f"Case {o.slot:02d} libre   ·   Créer depuis le pupitre", SOFT, 15)
        actions = (
            ("store", "Mémoriser" if selected else "Créer"),
            ("recall", "Rappeler"),
            ("edit", "Modifier"),
            ("rename", "Renommer"),
            ("default", "Sans défaut" if o.slot == o.book.default else "Par défaut"),
            ("delete", "Supprimer"),
        )
        for i, (key, caption) in enumerate(actions):
            area = self.grid((x, top, r, b), 6 // rows, rows, i)
            self.tile(
                area,
                key,
                caption,
                enabled=bool(selected or not i),
                ink=RED if key == "delete" else YELLOW if key == "recall" else WHITE,
            )

    def edit(self):
        row = self.o.draft
        x, y, r, b = self.body
        warning = groups(self.o.v, row)
        if warning:
            h = min(self.step, (b - y) * 0.14)
            self.text((x, y, r, y + h), warning, ORANGE, 15, True)
            y += h
        tiles = (
            ("name", "Nom", row.name),
            ("look", "Thème", LOOKS[row.look]),
            ("light", "Éclairage", f"{row.light} %"),
            ("unit", "Unité", row.unit),
            ("encoders", "Encodeurs", "Visibles" if row.encoders else "Masqués"),
            ("rail", "Colonne latérale", "Visible" if row.rail else "Masquée"),
            ("masters", "Copier F7 actuel", " ".join(key.upper() for key in row.masters)),
            ("keys", "ShCuts", f"{len(row.shortcuts)} modif."),
            ("save", "Enregistrer", "Profil local"),
        )
        for i, (op, label, value) in enumerate(tiles):
            self.tile(
                self.grid((x, y, r, b), 3, 3, i),
                op,
                label,
                value,
                size=18,
                accent=keyboard.LILAC if op == "keys" else CYAN,
                active=op == "save",
            )

    def _letters(self, box, rows, writing=False):
        o = self.o
        keys = bindings(o.draft.shortcuts)[0] if not writing else {}
        x, y, r, b = box
        w = (r - x) / max(map(len, rows))
        for row, letters in enumerate(rows):
            h = (b - y + self.gap) / len(rows)
            left = (x + r - len(letters) * w) / 2
            for i, key in enumerate(letters):
                l, t = left + i * w, y + row * h
                op = "letter:" + key if writing else "code:" + key
                code = o.modifier + key
                conflict = keys.get(code)
                allowed = writing or (code in CODES and conflict in (None, o.token))
                tip = "" if allowed else f"Affecté à {conflict}" if conflict else "Touche réservée"
                self.tile(
                    (l + 1, t, l + w - 1, t + h - self.gap),
                    op,
                    key if writing else key.upper(),
                    active=not writing and conflict == o.token,
                    ink=WHITE if allowed else DIM,
                    tip=tip,
                    size=19,
                )

    def name(self):
        o = self.o
        x, y, r, b = self.body
        base = y + min((b - y) * 0.15, 67 * self.s)
        self.p.box(x, y, r, base, SELECT if o.highlight else BAR)
        self.text((x + 5, y, r - 5, base), o.text + ("" if o.highlight else "▏"), YELLOW, 22, True, "w")
        bottom = b - min((b - y) * 0.16, 67 * self.s)
        keys = ("1234567890", "azertyuiop", "qsdfghjklm", "wxcvbn.-_'", "éèàçùâêîôû")
        self._letters(
            (x, base + self.gap, r, bottom - self.gap),
            tuple(s.upper() for s in keys) if o.upper else keys,
            True,
        )
        actions = (
            ("case", "abc" if o.upper else "ABC"),
            ("letter: ", "Espace"),
            ("erase", "Effacer"),
            ("okname", "Valider"),
        )
        for i, (op, label) in enumerate(actions):
            self.tile(self.grid((x, bottom, r, b), 4, 1, i), op, label, active=op == "okname")

    def keys(self):
        x, y, r, b = self.body
        o = self.o
        row = o.draft
        hints = bindings(row.shortcuts)[1]
        bottom = b - min((b - y) * 0.2, 59 * self.s)
        start = o.page * 9
        for i, token in enumerate(TOKENS[start : start + 9]):
            area = self.grid((x, y, r, bottom - self.gap), 3, 3, i)
            self.tile(
                area,
                f"token{start+i}",
                token,
                hints[token] or "Sans touche",
                active=token in dict(row.shortcuts),
                accent=keyboard.LILAC,
                size=18,
            )
        for i, (op, label) in enumerate(
            (("prev", "‹   Page"), ("next", "Page   ›"), ("resetkeys", "Standard"), ("donekeys", "Terminer"))
        ):
            self.tile(
                self.grid((x, bottom, r, b), 4, 1, i),
                op,
                label,
                ink=YELLOW if i == 3 else WHITE,
                tip="Rétablir les raccourcis standard du brouillon" if i == 2 else "",
            )

    def capture(self):
        o = self.o
        x, y, r, b = self.body
        hints = bindings(o.draft.shortcuts)[1]
        h = min((b - y) * 0.19, 60 * self.s)
        self.p.box(x, y, r, y + h, DARK)
        shown = hints[o.token] or "Sans touche"
        self.text((x + 4, y, r - 4, y + h), f"{o.token}    ·    {shown}", keyboard.LILAC, 20, True)
        self._letters((x, y + h + self.gap, r, b - h - self.gap), ("azertyuiop", "qsdfghjklm", "wxcvbn"))
        for i, (key, label) in enumerate(
            (("ctrl", "Ctrl"), ("alt", "Alt"), ("unassign", "Sans touche"), ("standard", "Standard"))
        ):
            self.tile(self.grid((x, b - h, r, b), 4, 1, i), key, label, active=o.modifier == key + "+")

    def confirm(self):
        _, action, row, slot, rows, _ = self.o.review
        x, y, r, b = self.body
        label = {
            "recall": "Rappeler",
            "rename": "Renommer",
            "delete": "Supprimer",
            "save": "Remplacer" if slot in rows else "Enregistrer",
            "default": "Retirer la présélection" if self.o.book.default == slot else "Choisir par défaut",
        }[action]
        target = rows[slot].name + "  →  " + row.name if action == "rename" else row.name
        message = {
            "recall": "ShCuts sera désactivé. Les niveaux restent inchangés.",
            "rename": "Les réglages mémorisés sont conservés.",
            "delete": "Le profil sera effacé de ce pupitre.",
            "save": "Seul le fichier local des profils sera modifié.",
            "default": "Ce choix règle la présélection à l’ouverture.",
        }[action]
        end = b - min((b - y) * 0.24, 66 * self.s)
        step = (end - y - self.gap) / 5
        self.p.box(x, y, r, end - self.gap, DARK)
        self.text(
            (x, y, r, y + step),
            f"{label} le profil {slot:02d}" if action != "default" else label,
            SOFT,
            21,
            True,
        )
        self.text((x, y + step, r, y + step * 2), target, WHITE, 26, True)
        values = "  ".join(m.upper() for m in row.masters)
        self.text(
            (x, y + step * 2, r, y + step * 3),
            f"{LOOKS[row.look]}  {row.light}%    ·    {row.unit}    ·    F7   {values}",
            CYAN,
            17,
        )
        detail = groups(self.o.v, row)
        if not detail:
            detail = (
                "Encodeurs "
                + ("visibles" if row.encoders else "masqués")
                + "    ·    Colonne "
                + ("visible" if row.rail else "masquée")
                + f"    ·    ShCuts   {len(row.shortcuts)} modif."
            )
        self.text((x, y + step * 3, r, y + step * 4), detail, ORANGE if groups(self.o.v, row) else SOFT, 16)
        self.text((x, y + step * 4, r, end - self.gap), message, YELLOW, 17, True)
        box = x, end, r, b
        self.tile(self.grid(box, 2, 1, 0), "cancel", "Annuler", size=18)
        self.tile(self.grid(box, 2, 1, 1), "apply", label, ink=RED if action == "delete" else YELLOW, size=18)
