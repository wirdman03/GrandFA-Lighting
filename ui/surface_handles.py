"""Quatre fonctions par voie F5. Réglage local sans Tk ni accès au moteur."""

from dataclasses import dataclass, field, replace
import json
from pathlib import Path
from threading import RLock
from types import MappingProxyType

if __package__:
    from . import surface_cue_number as cue_ids
    from .local_files import LocalSetting
    from .surface_views import default_path as views_path, _create_parent
else:
    import surface_cue_number as cue_ids
    from local_files import LocalSetting
    from surface_views import default_path as views_path, _create_parent


ROWS = (400, 300, 200, 100)
DEFAULTS = ("off", "solo", "go", "flash")
ROLES = (*DEFAULTS, "start", "pause", "back", "")
# Conserver le vocabulaire du schéma historique pour ses lecteurs.
ROLES_V2 = (*ROLES, "temp")
MAX_OFF_MS = 60_000
EMPTY = ("",) * len(ROWS)
MAX_PROFILES = 4096
MAX_REVISION = 2**64 - 1
MAX_BYTES = 512 * 1024
FORMAT = "lanterne-touches-executeurs"


def default_path():
    return views_path().with_name("surface-handles.json")


def _address(page, slot, target):
    if any(type(n) is not int or not 1 <= n <= 65535 for n in (page, slot)):
        raise ValueError("Page et case absolue de 1 à 65535 attendues.")
    if target is not None:
        cue_ids.parse_address(target)


def _index(row):
    if type(row) is not int or row not in ROWS:
        raise ValueError("Rangée 400, 300, 200 ou 100 attendue.")
    return ROWS.index(row)


def _role(value):
    if type(value) is not str or value not in ROLES_V2:
        raise ValueError("Fonction de touche inconnue.")


def _validate(roles, locked):
    if type(locked) is not bool:
        raise ValueError("État du verrou invalide.")
    if type(roles) is not tuple or len(roles) != len(ROWS):
        raise ValueError("Quatre fonctions de touche attendues.")
    for role in roles:
        _role(role)
    used = [role for role in roles if role]
    if len(set(used)) != len(used):
        raise ValueError("Une fonction ne peut occuper deux touches de la même voie.")


@dataclass(frozen=True, slots=True)
class Profile:
    page: int
    slot: int
    target: str | None
    roles: tuple[str, ...]
    locked: bool
    saved_target: str | None
    off_ms: int = field(default=0, kw_only=True)

    def __post_init__(self):
        _address(self.page, self.slot, self.target)
        if self.saved_target != self.target:
            _address(self.page, self.slot, self.saved_target)
        _validate(self.roles, self.locked)
        if type(self.off_ms) is not int or not 0 <= self.off_ms <= MAX_OFF_MS:
            raise ValueError("Retrait Temp de 0 à 60 000 ms attendu.")
        if self.off_ms and "temp" not in self.roles:
            raise ValueError("Une durée de retrait exige une touche Temp.")
        if self.target is None and self.roles != EMPTY:
            raise ValueError("Les touches d’une voie libre restent vides.")

    @property
    def stale(self):
        return self.saved_target is not None and self.saved_target != self.target

    def role(self, row):
        return self.roles[_index(row)]


@dataclass(frozen=True, slots=True)
class Draft(Profile):
    """Chaque modification produit un autre brouillon. Seul save() publie."""

    _source: Profile = field(repr=False)
    _epoch: object = field(repr=False)

    def __post_init__(self):
        Profile.__post_init__(self)
        source = self._source
        if (
            type(source) is not Profile
            or (self.target is None and not source.locked)
            or (self.page, self.slot, self.target, self.saved_target)
            != (source.page, source.slot, source.target, source.saved_target)
        ):
            raise ValueError("Ce brouillon ne correspond pas à la voie ouverte.")
        if source.locked and (self.roles != source.roles or self.off_ms != source.off_ms):
            raise ValueError("Enregistrer d’abord le déverrouillage de la voie.")

    @property
    def dirty(self):
        return (
            self.roles != self._source.roles
            or self.locked != self._source.locked
            or self.off_ms != self._source.off_ms
        )

    def lock(self, locked):
        return replace(self, locked=locked)

    def with_roles(self, roles):
        """Valider un jeu complet dans l’ordre de ROWS."""
        if self.locked or self._source.locked:
            raise ValueError("Réglage verrouillé. Enregistrer d’abord le déverrouillage.")
        keep = type(roles) is tuple and "temp" in roles
        return replace(self, roles=roles, off_ms=self.off_ms if keep else 0)

    def with_off_ms(self, ms):
        if self.locked or self._source.locked or "temp" not in self.roles:
            raise ValueError("Une touche Temp modifiable est nécessaire.")
        return replace(self, off_ms=ms)

    def defaults(self):
        return self.with_roles(DEFAULTS)

    def swap(self, first, second):
        a, b = _index(first), _index(second)
        roles = list(self.roles)
        roles[a], roles[b] = roles[b], roles[a]
        return self.with_roles(tuple(roles))

    def assign(self, row, role):
        """Échanger avec l’ancienne touche d’une fonction déjà présente."""
        index = _index(row)
        _role(role)
        if role and role in self.roles:
            return self.swap(row, ROWS[self.roles.index(role)])
        roles = list(self.roles)
        roles[index] = role
        return self.with_roles(tuple(roles))


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Clé répétée dans les réglages de touches.")
    return obj


def _invalid(_):
    raise ValueError("Nombre invalide dans les réglages de touches.")


def _fields(obj, expected):
    if type(obj) is not dict or obj.keys() != set(expected):
        raise ValueError("Champ inconnu ou manquant dans les réglages de touches.")


def _decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Fichier de touches vide ou trop grand.")
    try:
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_invalid,
            parse_float=_invalid,
            parse_int=lambda n: int(n) if len(n) <= 20 else _invalid(n),
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Fichier de touches illisible.") from None
    _fields(doc, ("format", "version", "revision", "profiles"))
    if doc["format"] != FORMAT or type(doc["version"]) is not int or doc["version"] not in (1, 2):
        raise ValueError("Format de réglages de touches inconnu.")
    revision = doc["revision"]
    if type(revision) is not int or not 1 <= revision <= MAX_REVISION:
        raise ValueError("Révision des réglages de touches invalide.")
    rows = doc["profiles"]
    if type(rows) is not list or len(rows) > MAX_PROFILES:
        raise ValueError(f"Liste de {MAX_PROFILES} voies au maximum attendue.")
    records = {}
    for item in rows:
        fields = ("page", "slot", "target", "roles", "locked")
        temp = type(item) is dict and type(item.get("roles")) is list and "temp" in item["roles"]
        if temp and doc["version"] == 1:
            raise ValueError("Temp exige le format de touches 2.")
        _fields(item, (*fields, "off_ms") if temp else fields)
        if type(item["roles"]) is not list or item["target"] is None:
            raise ValueError("Quatre fonctions et une cible explicite attendues.")
        profile = Profile(
            item["page"], item["slot"], item["target"], tuple(item["roles"]), item["locked"], item["target"],
            off_ms=item.get("off_ms", 0),
        )
        key = (profile.page, profile.slot)
        if key in records:
            raise ValueError("Une voie apparaît deux fois sur la même page.")
        records[key] = profile
    return revision, MappingProxyType(records)


def _encode(revision, records):
    if not 1 <= revision <= MAX_REVISION:
        raise ValueError("Compteur de réglages épuisé.")
    if len(records) > MAX_PROFILES:
        raise ValueError(f"Limite de {MAX_PROFILES} réglages atteinte.")
    rows, version = [], 1
    for _, p in sorted(records.items()):
        row = dict(page=p.page, slot=p.slot, target=p.target, roles=p.roles, locked=p.locked)
        if "temp" in p.roles:
            version = 2
            row["off_ms"] = p.off_ms
        rows.append(row)
    data = dict(format=FORMAT, version=version, revision=revision, profiles=rows)
    return (json.dumps(data, separators=(",", ":")) + "\n").encode("ascii")


class SurfaceHandles:
    """Une seule configuration de touches par page et case, liée à sa cible."""

    def __init__(self, path=None):
        path = default_path() if path is None else Path(path)
        if (
            not path.is_absolute()
            or ".." in path.parts
            or str(path).startswith(("//", "\\\\"))
            or path.suffix.lower() != ".json"
            or ":" in path.name
        ):
            raise ValueError("Chemin JSON local absolu attendu pour les touches.")
        self._setting = LocalSetting(path, MAX_BYTES)
        self._lock = RLock()
        self._original = None
        self._revision = 0
        self._profiles = MappingProxyType({})
        self._epoch = None

    @property
    def path(self):
        return self._setting.path

    @property
    def profiles(self):
        return self._profiles

    def _read(self):
        try:
            return self._setting.read()
        except FileNotFoundError:
            if self._setting.directory is not None:
                raise
            return None

    def load(self):
        """Préserver la dernière vue complète si la nouvelle lecture échoue."""
        with self._lock:
            self._epoch = None
            raw = self._read()
            revision, profiles = (0, MappingProxyType({})) if raw is None else _decode(raw)
            self._revision, self._profiles = revision, profiles
            self._original, self._epoch = raw, object()
            return self

    def check(self):
        with self._lock:
            if self._epoch is None:
                raise ValueError("Relire les réglages de touches avant de continuer.")
            if self._read() != self._original:
                self._epoch = None
                raise ValueError("Touches modifiées ailleurs. Relire avant de continuer.")

    def recall(self, page, slot, target):
        """Lecture en mémoire. Une autre cible n’hérite jamais des touches."""
        _address(page, slot, target)
        saved = self._profiles.get((page, slot))
        if saved and saved.target == target:
            return saved
        return Profile(
            page,
            slot,
            target,
            DEFAULTS if target else EMPTY,
            saved.locked if saved else False,
            saved.target if saved else None,
        )

    def draft(self, page, slot, target):
        with self._lock:
            opened = self.recall(page, slot, target)
            if target is None and not opened.locked:
                raise ValueError("Affecter d’abord une séquence et une cue à cette voie.")
            self.check()
            return Draft(
                page, slot, target, opened.roles, opened.locked, opened.saved_target, opened, self._epoch,
                off_ms=opened.off_ms,
            )

    def save(self, draft, page, slot, target):
        """Le pupitre fournit à nouveau l’adresse et la cible actuelles."""
        with self._lock:
            current = self.recall(page, slot, target)
            if (
                type(draft) is not Draft
                or self._epoch is None
                or draft._epoch is not self._epoch
                or current != draft._source
            ):
                raise ValueError("Page, case, cible ou réglages modifiés. Rouvrir le brouillon.")
            self.check()
            # Merely acknowledging the defaults on a new target must not
            # remove the previous target's profile.
            if not draft.dirty:
                return current
            key = (page, slot)
            if current.locked:
                if draft.roles != current.roles or draft.off_ms != current.off_ms or draft.locked:
                    raise ValueError("Réglage verrouillé. Déverrouiller séparément.")
                # Unlock the stored profile, even when a new target is on screen.
                record = replace(self._profiles[key], locked=False)
            else:
                record = Profile(page, slot, target, draft.roles, draft.locked, target, off_ms=draft.off_ms)
            updated = dict(self._profiles)
            if record.roles == DEFAULTS and not record.locked:
                updated.pop(key, None)
            else:
                updated[key] = record
            if updated != self._profiles:
                # Include the revision in LocalSetting's byte comparison so
                # that a concurrent change followed by a reset still conflicts.
                raw = _encode(self._revision + 1, updated)
                revision, verified = _decode(raw)
                if revision != self._revision + 1 or verified != updated:
                    raise ValueError("Écart avant publication des touches.")
                if self._setting.directory is None:
                    _create_parent(self.path.parent)
                self._setting.publish(raw, self._original)
                self._revision, self._profiles, self._original = revision, verified, raw
            self._epoch = object()
            return self.recall(page, slot, target)
