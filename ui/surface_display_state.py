"""Préférences d’un écran du pupitre, indépendantes de Tk et du spectacle."""

from dataclasses import asdict, dataclass, fields
import json
from pathlib import Path
from threading import Lock

if __package__:
    from .local_files import LocalSetting
    from .surface_views import _create_parent
else:
    from local_files import LocalSetting
    from surface_views import _create_parent


SCALES = (75, 80, 90, 100, 110, 125, 150, 175, 200)
FILENAME = "surface-display.json"
FORMAT = "lanterne-ecran-pupitre"
LIMIT = 4096
_MAX_REVISION = 2**64 - 1


@dataclass(frozen=True, slots=True)
class DisplayState:
    title: bool = False
    control: bool = True
    views: bool = True
    top: bool = False
    columns: int = 1
    command: bool = True
    encoders: bool = True
    feedback: bool = True
    scale: int = 100
    width: int = 0
    height: int = 0
    appearance: int = 0
    wing: int = 1
    screen_encoder: bool = True

    def __post_init__(self):
        flags = (
            self.title,
            self.control,
            self.views,
            self.top,
            self.command,
            self.encoders,
            self.feedback,
            self.screen_encoder,
        )
        if any(type(flag) is not bool for flag in flags):
            raise ValueError("Indicateur d’affichage invalide.")
        if type(self.columns) is not int or not 1 <= self.columns <= 3:
            raise ValueError("Choisir une à trois colonnes.")
        if type(self.scale) is not int or self.scale not in SCALES:
            raise ValueError("Échelle d’affichage inconnue.")
        if type(self.width) is not int or (self.width != 0 and not 6 <= self.width <= 48):
            raise ValueError("Largeur automatique ou de 6 à 48 cases attendue.")
        if type(self.height) is not int or (self.height != 0 and not 4 <= self.height <= 32):
            raise ValueError("Hauteur automatique ou de 4 à 32 cases attendue.")
        if type(self.appearance) is not int or not 0 <= self.appearance <= 4:
            raise ValueError("Apparence d’écran inconnue.")
        if type(self.wing) is not int or not 1 <= self.wing <= 65535 // 15:
            raise ValueError("Wing ID de 1 à 4 369 attendu.")


_FIELDS = frozenset(f.name for f in fields(DisplayState))


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Clé répétée dans les réglages d’écran.")
    return result


def _invalid(_):
    raise ValueError("Nombre invalide dans les réglages d’écran.")


def _decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise ValueError("Fichier de réglages d’écran vide ou trop grand.")
    try:
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_invalid,
            parse_float=_invalid,
            parse_int=lambda n: int(n) if len(n) <= 20 and n.isdecimal() else _invalid(n),
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Fichier de réglages d’écran illisible.") from None
    if (
        type(doc) is not dict
        or doc.keys() != {"format", "version", "revision", "state"}
        or doc["format"] != FORMAT
        or type(doc["version"]) is not int
        or doc["version"] not in (1, 2, 3)
        or type(doc["revision"]) is not int
        or not 1 <= doc["revision"] <= _MAX_REVISION
        or type(doc["state"]) is not dict
        or doc["state"].keys()
        != _FIELDS
        - {
            1: {"wing", "screen_encoder"},
            2: {"screen_encoder"},
            3: set(),
        }[doc["version"]]
    ):
        raise ValueError("Format des réglages d’écran invalide.")
    # Existing desktops keep their five rotary controls until the operator
    # explicitly chooses Screen Encoder. New ones use four plus navigation.
    if doc["version"] < 3:
        doc["state"]["screen_encoder"] = False
    return doc["revision"], DisplayState(**doc["state"])


class DisplaySettings:
    """Seule une publication explicite après lecture peut créer le dossier."""

    def __init__(self, view_path, number=1):
        if type(number) is not int or not 1 <= number <= 7:
            raise ValueError("Numéro d’écran de 1 à 7 attendu.")
        filename = FILENAME if number == 1 else f"surface-display-{number}.json"
        try:
            path = Path(view_path)
        except TypeError:
            raise ValueError("Chemin local du fichier de vues attendu.") from None
        if (
            not path.is_absolute()
            or ".." in path.parts
            or str(path).startswith(("//", "\\\\"))
            or "\0" in str(path)
            or ":" in path.name
            or path.suffix.lower() != ".json"
            or path.name.casefold() in (FILENAME, filename)
        ):
            raise ValueError("Emplacement local des vues distinct des réglages d’écran attendu.")
        self._file = LocalSetting(path.with_name(filename), LIMIT)
        self._lock = Lock()
        self._original = None
        self._revision = 0
        self._ready = False

    @property
    def path(self):
        return self._file.path

    @property
    def ready(self):
        return self._ready

    def load(self) -> DisplayState:
        with self._lock:
            self._ready = False
            try:
                raw = self._file.read()
            except FileNotFoundError:
                if self._file.directory is not None:
                    raise
                raw = None
            revision, state = (0, DisplayState()) if raw is None else _decode(raw)
            self._original, self._revision = raw, revision
            self._ready = True
            return state

    def save(self, state: DisplayState) -> None:
        with self._lock:
            if not self._ready:
                raise ValueError("Relire les réglages d’écran avant l’enregistrement.")
            if type(state) is not DisplayState:
                raise ValueError("Réglages d’écran attendus.")
            if self._revision == _MAX_REVISION:
                raise ValueError("Compteur des réglages d’écran épuisé.")
            # The byte comparison under LocalSetting's writer lock must
            # also detect changes followed by a restoration of old values.
            revision = self._revision + 1
            # Preserve the original wire form when no extended setting is needed.
            payload = asdict(state)
            version = 3
            if not state.screen_encoder:
                del payload["screen_encoder"]
                version = 2
                if state.wing == 1:
                    del payload["wing"]
                    version = 1
            doc = dict(format=FORMAT, version=version, revision=revision, state=payload)
            data = (json.dumps(doc, separators=(",", ":")) + "\n").encode("ascii")
            if _decode(data) != (revision, state):
                raise ValueError("Écart avant publication des réglages d’écran.")
            # A failed readback can follow a successful replacement.
            # Do not reuse the old comparison basis after an uncertain save.
            self._ready = False
            if self._file.directory is None:
                _create_parent(self.path.parent)
            self._file.publish(data, self._original)
            self._original, self._revision = data, revision
            self._ready = True
