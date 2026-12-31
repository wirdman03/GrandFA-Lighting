"""Dispositions locales de la console. Ni Tk, ni lecteur de spectacle, ni commande."""
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
import json
import os
from pathlib import Path
import sys
from types import MappingProxyType
import unicodedata

if __package__:
    from .local_files import LocalSetting, _folder, _writer, _read
else:
    from local_files import LocalSetting, _folder, _writer, _read


COLS, ROWS = 12, 8
MAX_SLOTS, MAX_NAME, MAX_BYTES = 10, 36, 64 * 1024
FAMILIES = ("Groups", "Dimmer", "Position", "Gobo", "Color", "Beam", "Focus", "Control", "Other")
DYNAMIC = -1
EFFECTS = len(FAMILIES)
BANK_TYPES = MappingProxyType({**{"bank_" + name.lower(): n for n, name in enumerate(FAMILIES)},
                               "bank_dynamic": DYNAMIC, "bank_effects": EFFECTS})
KINDS = ("fixture", "group", "preset", "seq", "sequence", "history", "playbacks", "stage", "phaser", "help", "macro", "color",
         "dmx", "selection", "dimmer", "quickeys", "preset_keys", "xkeys", "viewpool", "content", "layout", "spread", "recipes", "timeline", "patch", "mapper", "swatches", "banks", *BANK_TYPES)
POOLS = frozenset(("group", "preset", "seq", "quickeys", "preset_keys", "xkeys", "viewpool", *BANK_TYPES))
WHOLE_SIZE = POOLS | {"banks"}
MIN_SIZE = MappingProxyType({k: (2, 2) if k in POOLS else (3, 2) if k == "fixture" else (4, 3) for k in KINDS})
MAX_PANES = COLS * ROWS // 4   # smallest panel occupies four cells
FORMAT = "lanterne-vues-console"


def tick(n):
    """A whole cell is always an int. Only the exact half between two cells is a float."""
    return type(n) is int or (type(n) is float and n % 1 == .5)


def half(units):
    """Convert an integer number of half cells to canonical view coordinates."""
    if type(units) is not int:
        raise ValueError("Nombre entier de demi-cases attendu.")
    return units // 2 if units % 2 == 0 else units / 2


def canonical(n):
    # Adding two half positions can produce e.g. 4.0.
    return int(n) if type(n) is float and n.is_integer() else n


def min_size(kind, w=None):
    """Minimum width and height, allowing wide pools to use a single row."""
    if type(kind) is not str or kind not in MIN_SIZE:
        raise ValueError("Type de panneau inconnu.")
    if w is not None and not tick(w):
        raise ValueError("Largeur en cases ou demi-cases attendue.")
    if kind in POOLS and w is not None and w >= 6:
        return 2, 1
    if kind == "history" and w is not None and w >= 10:
        return 4, 2
    return MIN_SIZE[kind]


def _number(n, high, label):
    if type(n) is not int or not 1 <= n <= high:
        raise ValueError(f"{label} de 1 à {high} attendu.")
    return n


def _slot(n):
    return _number(n, MAX_SLOTS, "Numéro de vue")


def _name(text):
    if type(text) is not str or not text.isprintable():
        raise ValueError("Nom de vue sur une seule ligne attendu.")
    name = unicodedata.normalize("NFC", text.strip())
    if not 1 <= len(name) <= MAX_NAME:
        raise ValueError(f"Choisir un nom de 1 à {MAX_NAME} caractères.")
    return name


PICKER_MODES = ("CIE", "Wheel", "HSB", "Fader", "Book")


@dataclass(frozen=True, slots=True)
class PickerSettings:
    """Only choices made in the window, never its sample, search or a DMX value."""
    mode: str
    faders: str = "RGB"
    constant: bool = False
    linear: bool = False
    collection: int = 0
    view: int = 0
    sort: int = 0
    tabs: tuple[str, ...] = PICKER_MODES
    show_mode: bool = True
    show_constant: bool = True
    show_space: bool = True

    @property
    def visible_tabs(self):
        return self.tabs if self.show_mode else ()

    def __post_init__(self):
        if (type(self.tabs) is not tuple or not 1 <= len(self.tabs) <= len(PICKER_MODES)
                or any(type(t) is not str or t not in PICKER_MODES for t in self.tabs)
                or len(set(self.tabs)) != len(self.tabs)
                or any(type(flag) is not bool for flag in (self.show_mode, self.show_constant, self.show_space))
                or self.mode not in PICKER_MODES or self.faders not in ("RGB", "CMY", "HSV")
                or type(self.constant) is not bool or type(self.linear) is not bool
                or any(type(n) is not int or not 0 <= n <= high
                       for n, high in ((self.collection,6), (self.view,2), (self.sort,2)))):
            raise ValueError("Réglage du sélecteur de couleurs invalide.")


@dataclass(frozen=True, slots=True)
class PoolSettings:
    """Only presentation and navigation. Neither a selected cell nor a command."""
    first: int = 1
    top: int = 0
    source: str = "auto"
    display: str = "both"
    gestures: tuple[tuple[int, str], ...] = ()
    positions: tuple[tuple[int, int], ...] = ()

    def __post_init__(self):
        _number(self.first, 65535, "Premier numéro")
        if (type(self.top) is not int or not 0 <= self.top < len(FAMILIES)
                or self.source not in ("auto", "P", "G", "C")
                or self.display not in ("both", "text", "symbol")):
            raise ValueError("Présentation de banque invalide.")
        for entries in (self.gestures, self.positions):
            if type(entries) is not tuple or len(entries) > EFFECTS:
                raise ValueError("Liste de réglages de banque invalide.")
            previous = 0
            for entry in entries:
                if (type(entry) is not tuple or len(entry) != 2 or type(entry[0]) is not int
                        or not previous < entry[0] <= EFFECTS):
                    raise ValueError("Familles de banque distinctes et ordonnées attendues.")
                previous = entry[0]
        for row, action in self.gestures:
            if action not in (("none",) if row == EFFECTS else ("none", "extract", "at")):
                raise ValueError("Action de banque invalide.")
        for row, n in self.positions:
            if row == EFFECTS or type(n) is not int or not 2 <= n <= 65535:
                raise ValueError("Position de banque dynamique invalide.")

    def check_kind(self, kind):
        family = BANK_TYPES.get(kind)
        if (kind != "banks" and kind not in BANK_TYPES
                or family != DYNAMIC and self.positions
                or family == DYNAMIC and self.first != 1
                or family is not None and self.top
                or family not in (None, DYNAMIC, 4) and self.source != "auto"
                or family == 0 and self.display != "both"
                or any(row != family and (family not in (None, DYNAMIC) or row == EFFECTS)
                       for row, _ in self.gestures)):
            raise ValueError("Réglages incompatibles avec cette famille de banque.")


@dataclass(frozen=True, slots=True)
class Pane:
    id: int
    kind: str
    x: int | float
    y: int | float
    w: int | float
    h: int | float
    picker: PickerSettings | None = None
    key_bank: int = 1
    pool: PoolSettings | None = None

    def __post_init__(self):
        _number(self.key_bank, MAX_PANES, "Jeu de touches")
        if self.kind != "preset_keys" and self.key_bank != 1:
            raise ValueError("Ce jeu de touches appartient à une fenêtre Preset Keys.")
        if self.picker is not None and (self.kind != "color" or type(self.picker) is not PickerSettings):
            raise ValueError("Ces réglages appartiennent au sélecteur de couleurs.")
        _number(self.id, 2**31-1, "Identifiant de panneau")
        if not all(tick(val) for val in (self.x, self.y, self.w, self.h)):
            raise ValueError("La grille accepte des cases et des demi-cases.")
        mw, mh = min_size(self.kind, self.w)
        if self.pool is not None:
            if type(self.pool) is not PoolSettings or self.pool == PoolSettings():
                raise ValueError("Présentation de banque invalide.")
            self.pool.check_kind(self.kind)
        if self.kind in WHOLE_SIZE and (type(self.w) is not int or type(self.h) is not int):
            raise ValueError("Une banque se dimensionne par cases entières.")
        if self.w < mw or self.h < mh:
            raise ValueError(f"Taille minimale de {mw} × {mh} cases pour ce panneau.")
        if self.x < 0 or self.y < 0 or self.x + self.w > COLS or self.y + self.h > ROWS:
            raise ValueError("Le panneau dépasse la grille de 12 × 8 cases.")

    @property
    def fine(self):
        return (any(type(n) is float for n in (self.x,self.y,self.w,self.h))
                or self.kind == "fixture" and (self.w < 4 or self.h < 3))

    def contains(self, x, y):
        return (tick(x) and tick(y) and self.x <= x < self.x + self.w
                and self.y <= y < self.y + self.h)

    def overlaps(self, other):
        return (self.x < other.x + other.w and other.x < self.x + self.w
                and self.y < other.y + other.h and other.y < self.y + self.h)


def new_pane(panes, ident, kind, x, y, w, h):
    """Keep a row's identity when moved. Only new rows get the first unused local set."""
    bank = 1
    if kind == "preset_keys":
        used = {p.key_bank for p in panes if p.kind == kind}
        bank = next((n for n in range(1, MAX_PANES+1) if n not in used), None)
        if bank is None:
            raise ValueError("Tous les jeux de touches sont utilisés.")
    return Pane(ident, kind, x, y, w, h, key_bank=bank)


@lru_cache(maxsize=128)
def _plain(pane, keep_pool):
    return replace(pane, picker=None, pool=pane.pool if keep_pool else None)


def layout(panes, *, keep_pool=False):
    """Spatial identity. Presentation alone must not reset a gesture or a feed."""
    if not any(getattr(p,"picker",None) or (not keep_pool and getattr(p,"pool",None)) for p in panes):
        return panes
    return tuple(_plain(p, keep_pool) if p.picker or (not keep_pool and p.pool) else p for p in panes)


def _validate(panes):
    if type(panes) is not tuple or len(panes) > MAX_PANES or any(type(p) is not Pane for p in panes):
        raise ValueError("Liste de panneaux invalide.")
    if len({p.id for p in panes}) != len(panes):
        raise ValueError("Deux panneaux portent le même identifiant.")
    for i, p in enumerate(panes):
        if any(p.overlaps(other) for other in panes[:i]):
            raise ValueError("Les panneaux ne peuvent pas se chevaucher.")


@dataclass(frozen=True, slots=True)
class View:
    name: str
    panes: tuple[Pane, ...]
    workspace: str = ""

    def __post_init__(self):
        if type(self.workspace) is not str or self.workspace not in ("", "preset", "frames"):
            raise ValueError("Présentation de la vue inconnue.")
        if _name(self.name) != self.name:
            raise ValueError("Nom de vue non normalisé.")
        _validate(self.panes)


def _pools(x):
    return (Pane(2, "group", x, 0, COLS-x, 3),
            Pane(3, "preset", x, 3, COLS-x, 3),
            Pane(4, "seq", x, 6, COLS-x, 2))


# Preserve the exact factory layout used before preset banks became real panes.
LEGACY_PRESET = View("Preset", _pools(0))
PRESET_BANKS = View("Preset", (Pane(1, "banks", 0, 0, COLS, ROWS),))
PRESET_THREE = View("Preset", (Pane(1, "bank_dynamic", 0, 0, 12, 1),
                               Pane(2, "selection", 0, 1, 5, 7),
                               Pane(3, "color", 5, 1, 7, 7)))
PRESET_HOME = View("Preset", (Pane(1, "bank_dynamic", 0, 0, 12, 3),
                              Pane(2, "selection", 0, 3, 8, 4),
                              Pane(3, "color", 8, 3, 4, 4),
                              Pane(4, "bank_groups", 0, 7, 12, 1)))


# Disposition de travail complémentaire, indépendante de la page enregistrée.
# Les groupes et le sélecteur conservent leurs identifiants de fenêtre.
PRESET_FAMILIES = View("Preset", (
    Pane(4, "bank_groups",   0, 0, 8, 1),
    Pane(5, "bank_color",    0, 1, 8, 2),
    Pane(1, "bank_dimmer",   0, 3, 8, 1),
    Pane(6, "bank_position", 0, 4, 8, 1),
    Pane(7, "bank_gobo",     0, 5, 8, 2),
    Pane(8, "bank_beam",     0, 7, 8, 1),
    Pane(3, "color",         8, 0, 4, 5),
    Pane(2, "selection",     8, 5, 4, 3),
))


def preset_template(panes, target):
    """Conserver la présentation des panneaux communs, sans inventer de valeurs."""
    if target not in (PRESET_FAMILIES, PRESET_HOME):
        raise ValueError("Disposition de presets inconnue.")
    current = {(p.id, p.kind): p for p in panes}
    def styled(p):
        previous = current.get((p.id, p.kind))
        if previous is None:
            return p
        return replace(p, picker=previous.picker, pool=previous.pool)
    return tuple(styled(p) for p in target.panes)


FIXTURE_PRESETS = (Pane(1, "fixture", 0, 0, 12, 4), Pane(2, "bank_groups", 0, 4, 12, 1),
                   Pane(3, "bank_dimmer", 0, 5, 12, 1), Pane(4, "bank_color", 0, 6, 12, 1),
                   Pane(5, "bank_position", 0, 7, 12, 1))
FIXTURE_DYNAMIC = (*FIXTURE_PRESETS[:2], Pane(3, "bank_dynamic", 0, 5, 12, 3))


DEFAULTS = MappingProxyType({
    1: View("Fixtures", (Pane(1, "fixture", 0, 0, 12, 6), Pane(2, "group", 0, 6, 12, 2))),
    2: PRESET_HOME,
    3: View("Sequence Sheet", (Pane(1, "sequence", 0, 0, 8, 8), *_pools(8))),
    4: View("Phaser", (Pane(1, "phaser", 0, 0, 12, 8),)),
    5: View("3D", (Pane(1, "stage", 0, 0, 8, 8), Pane(2, "fixture", 8, 0, 4, 8))),
    6: View("Help", (Pane(1, "help", 0, 0, 12, 8),)),
    7: View("Playbacks", (Pane(1, "playbacks", 0, 0, 12, 8),)),
    8: View("Programmer", (Pane(1, "fixture", 0, 0, 8, 8), *_pools(8))),
    9: View("Dimmer", (Pane(1, "dimmer", 0, 0, 12, 5), Pane(2, "history", 0, 5, 12, 2),
                       Pane(3, "quickeys", 0, 7, 12, 1))),
})


def default_path():
    """Resolve only a user preference path, independently of the show and cwd."""
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support" / "Lanterne"
    elif sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        base = (local if local.is_absolute() else home / "AppData" / "Local") / "Lanterne"
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
        base = (config if config.is_absolute() else home / ".config") / "lanterne"
    return base / "surface-views.json"


def _create_parent(path):
    # Only on explicit publication. Pin the parent before creating each child.
    missing = []
    while path != path.parent and not path.exists():
        missing.append(path)
        path = path.parent
    for child in reversed(missing):
        with _folder(child.parent) as folder:
            try:
                if folder.fd is None:
                    child.mkdir(mode=0o700)
                else:
                    os.mkdir(child.name, 0o700, dir_fd=folder.fd)
            except FileExistsError:
                pass  # The next _folder or LocalSetting call verifies it.


def _unique(items):
    data = dict(items)
    if len(data) != len(items):
        raise ValueError("Clé répétée dans les vues.")
    return data


def _keys(obj, keys):
    if type(obj) is not dict or obj.keys() != set(keys):
        raise ValueError("Champ inconnu ou manquant dans les vues.")


def _invalid(_):
    raise ValueError("Nombre invalide dans les vues.")


def _grid_doc(doc, base):
    fine = type(doc) is dict and doc.get("version") in (base + 2, base + 4, base + 6)
    _keys(doc, ("format","version","views","grid") if fine else ("format","version","views"))
    if (doc["format"] != FORMAT or type(doc["version"]) is not int
            or (not fine and doc["version"] != base)
            or (fine and (type(doc["grid"]) is not int or doc["grid"] != 2))):
        raise ValueError("Format de vues inconnu.")
    return fine


_OPTIONAL_PICKER = ("tabs","show_mode","show_constant","show_space")


def _wire(pane, fine):
    fields = asdict(pane)
    if pane.key_bank == 1:
        del fields["key_bank"]
    if pane.pool is None:
        del fields["pool"]
    else:
        for key, field in PoolSettings.__dataclass_fields__.items():
            if fields["pool"][key] == field.default:
                del fields["pool"][key]
    if pane.picker is None:
        del fields["picker"]
    else:
        # Leave files saved with the original button layout byte-compatible.
        for key in _OPTIONAL_PICKER:
            if fields["picker"][key] == PickerSettings.__dataclass_fields__[key].default:
                del fields["picker"][key]
    if fine:
        for key in ("x","y","w","h"):
            fields[key] = int(fields[key]*2)
    return fields


def _unwire(entry, fine, settings=False, *, advanced=False):
    names = ("id", "kind", "x", "y", "w", "h")
    picker = None
    bank = 1
    pool = None
    if advanced and type(entry) is dict and "pool" in entry:
        names += ("pool",)
        data = entry["pool"]
        if type(data) is not dict or not data.keys() <= PoolSettings.__dataclass_fields__.keys():
            raise ValueError("Présentation de banque inconnue.")
        data = data.copy()
        for key in ("positions", "gestures"):
            if key in data:
                if type(data[key]) is not list or not all(type(e) is list for e in data[key]):
                    raise ValueError("Réglages par famille attendus.")
                data[key] = tuple(tuple(e) for e in data[key])
        pool = PoolSettings(**data)
        if pool == PoolSettings():
            raise ValueError("La présentation standard est implicite.")
    if advanced and type(entry) is dict and "key_bank" in entry:
        names += ("key_bank",)
        bank = _number(entry["key_bank"], MAX_PANES, "Jeu de touches")
        if bank == 1:
            raise ValueError("Le premier jeu de touches est implicite.")
    if settings and type(entry) is dict and "picker" in entry:
        names += ("picker",)
        data = entry["picker"]
        required = PickerSettings.__dataclass_fields__.keys() - set(_OPTIONAL_PICKER)
        if type(data) is not dict or not required <= data.keys() <= PickerSettings.__dataclass_fields__.keys():
            raise ValueError("Champ inconnu ou manquant dans le sélecteur de couleurs.")
        if "tabs" in data:
            if type(data["tabs"]) is not list:
                raise ValueError("Liste des boutons du sélecteur attendue.")
            data = {**data, "tabs":tuple(data["tabs"])}
        picker = PickerSettings(**data)
    _keys(entry, names)
    coords = [entry[key] for key in ("x","y","w","h")]
    if any(type(n) is not int for n in coords):
        raise ValueError("Coordonnée de fenêtre invalide.")
    pane = Pane(entry["id"],entry["kind"],*(map(half,coords) if fine else coords), picker=picker, key_bank=bank, pool=pool)
    if not fine and pane.fine:
        raise ValueError("Grille incompatible avec cette disposition.")
    return pane


def _read_workspace(row, keys, advanced):
    """Only explicit copies carry a workspace. A label never enables gestures."""
    if advanced and type(row) is dict and "workspace" in row:
        _keys(row, (*keys, "workspace"))
        if row["workspace"] not in ("preset", "frames"):
            raise ValueError("Présentation de la vue inconnue.")
        return row["workspace"]
    _keys(row, keys)
    return ""


def _view_options(view):
    return {"workspace": view.workspace} if view.workspace else {}


def _decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Fichier de vues vide ou trop grand.")
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid,
                         parse_float=_invalid, parse_int=lambda n: int(n) if len(n) <= 10 else _invalid(n))
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Fichier de vues illisible.") from None
    fine = _grid_doc(doc, 1)
    if type(doc["views"]) is not list or not 1 <= len(doc["views"]) <= MAX_SLOTS:
        raise ValueError("Un à dix boutons de vue attendus.")
    views = {}
    for row in doc["views"]:
        workspace = _read_workspace(row, ("slot", "name", "panes"), doc["version"] == 7)
        slot = _slot(row["slot"])
        if slot == 2 and workspace:
            raise ValueError("Présentation inattendue pour la vue 2.")
        if slot in views:
            raise ValueError("Numéro de vue répété.")
        if type(row["panes"]) is not list or len(row["panes"]) > MAX_PANES:
            raise ValueError("Liste de panneaux invalide.")
        panes = []
        for entry in row["panes"]:
            panes.append(_unwire(entry, fine, doc["version"] >= 5, advanced=doc["version"] == 7))
        views[slot] = View(row["name"], tuple(panes), workspace)
    return MappingProxyType(dict(sorted(views.items())))


def _version(pages):
    """The even partner of each single-display version carries multiple displays."""
    version = 1
    for view in pages:
        if view.workspace:
            return 7
        for p in view.panes:
            if p.key_bank != 1 or p.pool:
                return 7
            version = max(version, 5 if p.picker is not None else 3 if p.fine else 1)
    return version


def _encode(views):
    version = _version(views.values())
    fine = version > 1
    rows = [{"slot": n, "name":v.name, "panes":[_wire(p,fine) for p in v.panes], **_view_options(v)}
            for n,v in views.items()]
    doc = {"format": FORMAT, "version": version, "views": rows}
    if fine:
        doc["grid"] = 2
    return (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


class _DesktopSetting(LocalSetting):
    """Read the previous desk in place. First explicit Store goes to a separate file."""

    def __init__(self, previous, limit):
        super().__init__(previous.with_name("surface-views-panes.json"),limit)
        self.previous = previous
        self.separate = False

    def read(self):
        with self._open() as folder:
            data = _read(folder,self.path.name,self.limit)
            if data is not None:
                self.separate = True
                return data
            if self.separate:
                raise ValueError("Fichier de vues retiré. Rouvre le pupitre pour vérifier les dispositions.")
            return _read(folder,self.previous.name,self.limit)

    def publish(self, data, original):
        if self.separate:
            return super().publish(data,original)
        # The old application still owns its file. Check it under its own lock
        # while creating our independent copy with a no-overwrite precondition.
        with self._open() as folder, _writer(folder,self.previous.with_suffix(".lock").name):
            if _read(folder,self.previous.name,self.limit) != original:
                raise ValueError("Les vues précédentes ont changé. Relire avant d’enregistrer.")
            super().publish(data,None)
            self.separate = True


class SurfaceViews:
    """Only save() writes. A draft can never change a stored button implicitly."""

    def __init__(self, path=None):
        desktop = path is None
        path = default_path() if desktop else Path(path)
        if (not path.is_absolute() or ".." in path.parts or str(path).startswith(("//", "\\\\"))
                or path.suffix.lower() != ".json"):
            raise ValueError("Chemin JSON local absolu attendu pour les vues.")
        self._setting = (_DesktopSetting if desktop else LocalSetting)(path, MAX_BYTES)
        self._original = None
        self._saved = DEFAULTS
        self._reload_required = False
        self.reset()

    @property
    def path(self):
        return self._setting.path

    @property
    def previous_path(self):
        """Only installed desks import the shared preferences of the older releases."""
        return getattr(self._setting,"previous",None)

    @property
    def panes(self):
        return self._panes

    @property
    def slots(self):
        return self._slots

    @property
    def active(self):
        return self._active

    @property
    def dirty(self):
        """Stored buttons awaiting publication, independent of the open draft."""
        return self._slots != self._saved

    def at(self, x, y):
        return next((p for p in self._panes if p.contains(x, y)), None)

    def pane(self, id):
        _number(id, 2**31-1, "Identifiant de panneau")
        for p in self._panes:
            if p.id == id:
                return p
        raise ValueError("Panneau absent de la vue.")

    def fits(self, kind, x, y, w, h, *, ignore=None):
        try:
            current = self.pane(ignore) if ignore is not None else None
            candidate = Pane(1, kind, x, y, w, h)
        except ValueError:
            return False
        return not any(candidate.overlaps(p) for p in self._panes if p is not current)

    def _apply(self, panes):
        if panes != self._panes:
            _validate(panes)
            self._panes, self._active = panes, None

    def can_split_presets(self):
        saved = self.slots.get(2)
        if self.active != 2 or not saved or saved.name != PRESET_HOME.name:
            return False
        original = layout(saved.panes)
        return original == layout(self.panes) and original in (
            PRESET_HOME.panes, PRESET_THREE.panes, PRESET_BANKS.panes, LEGACY_PRESET.panes,
            PRESET_FAMILIES.panes)

    def split_presets(self, *, dynamic=False):
        if not self.can_split_presets():
            raise ValueError("Ouvre la vue Preset d’origine.")
        self._apply(FIXTURE_DYNAMIC if dynamic else FIXTURE_PRESETS)

    def add(self, kind, x, y, w, h):
        used = {p.id for p in self._panes}
        number = next(n for n in range(1, len(used)+2) if n not in used)
        pane = new_pane(self._panes, number, kind, x, y, w, h)
        self._apply((*self._panes, pane))
        return pane

    def edit(self, id, *, kind=None, x=None, y=None, w=None, h=None):
        current = self.pane(id)
        fields = dict(kind=kind, x=x, y=y, w=w, h=h)
        changes = {k: v for k, v in fields.items() if v is not None}
        if kind is not None and kind != current.kind:
            box = (changes.get(k, getattr(current, k)) for k in ("x","y","w","h"))
            pane = new_pane(self._panes, id, kind, *box)
        else:
            pane = replace(current, **changes)
        self._apply(tuple(pane if p is current else p for p in self._panes))
        return pane

    def move(self, id, x, y):
        return self.edit(id, x=x, y=y)

    def resize(self, id, w, h):
        return self.edit(id, w=w, h=h)

    def remove(self, id):
        pane = self.pane(id)
        self._apply(tuple(p for p in self._panes if p is not pane))
        return pane

    def clear(self):
        self._apply(())

    @property
    def workspace(self):
        if self.active is None:
            return ""
        view = self.slots[self.active]
        if self.active == 2:
            return "preset" if view.name == PRESET_HOME.name else "frames"
        return view.workspace

    def store(self, slot, name):
        slot = _slot(slot)
        view = View(_name(name), self._panes, self.workspace if slot != 2 else "")
        self._slots = MappingProxyType(dict(sorted({**self._slots, slot: view}.items())))
        self._active = slot
        return view

    def _view(self, slot):
        if _slot(slot) not in self._slots:
            raise ValueError("Bouton de vue vide.")
        return self._slots[slot]

    def recall(self, slot):
        view = self._view(slot)
        self._panes, self._active = view.panes, slot
        return view

    def delete(self, slot):
        view = self._view(slot)
        if len(self._slots) == 1:
            raise ValueError("Garder au moins une vue mémorisée.")
        self._slots = MappingProxyType({n: v for n, v in self._slots.items() if n != slot})
        if self._active == slot:
            self._active = None
        return view

    def reset(self):
        self._slots = DEFAULTS
        return self.recall(1)

    def _save_change(self, change, *args) -> View:
        # The maps, views and panes are immutable. Keep the same LocalSetting
        # (and pinned directory) while only the candidate changes its buttons.
        from copy import copy
        candidate = copy(self)
        view = change(candidate, *args)
        # A failed confirmation can follow a successful file replacement.
        # Never write the old buttons back or reuse the old comparison bytes.
        self._reload_required = True
        candidate.save()
        self._original = candidate._original
        self._saved = self._slots = candidate.slots
        self._panes, self._active = candidate.panes, candidate.active
        self._reload_required = False
        return view

    def store_saved(self, slot, name) -> View:
        return self._save_change(SurfaceViews.store, slot, name)

    def delete_saved(self, slot) -> View:
        return self._save_change(SurfaceViews.delete, slot)

    def reset_saved(self) -> View:
        return self._save_change(SurfaceViews.reset)

    def load(self):
        self.reload_saved()
        return self.recall(min(self._slots))

    def reload_saved(self) -> None:
        """Reload only the buttons. Never switch the open layout implicitly."""
        self._reload_required = True
        try:
            raw = self._setting.read()
        except FileNotFoundError:
            if self._setting.directory is not None:
                raise
            raw = None
        views = DEFAULTS if raw is None else _decode(raw)
        if self._active is not None and views.get(self._active) != self._slots[self._active]:
            self._active = None
        self._original, self._saved, self._slots = raw, views, views
        self._reload_required = False

    def save(self):
        if self._reload_required:
            raise ValueError("Relire les vues avant de les enregistrer.")
        data = _encode(self._slots)
        if _decode(data) != self._slots:
            raise ValueError("Écart avant publication des vues.")
        if self._setting.directory is None:
            _create_parent(self.path.parent)
        self._setting.publish(data, self._original)
        self._original, self._saved = data, self._slots
