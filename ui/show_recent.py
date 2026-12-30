"""Un seul raccourci par compte. Ni lecture de journal au démarrage, ni ordre au moteur."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import secrets

if __package__:
    from . import show_launch, startup, surface_views
    from .local_files import LocalSetting, _folder
else:
    import show_launch
    import startup
    import surface_views
    from local_files import LocalSetting, _folder


LIMIT = 16 * 1024
FILES = show_launch.recovery.FILES
INVALID = "Préférence du dernier spectacle illisible."


def _unique(items):
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError(INVALID)
    return fields


def _local(text):
    # Contrôle lexical uniquement. Un support absent ne doit pas être sollicité.
    if type(text) is not str or text.startswith(("//", "\\\\")) or not startup.readable(text):
        raise ValueError(INVALID)
    path = Path(text)
    if not path.is_absolute() or ".." in path.parts or str(path) != text:
        raise ValueError(INVALID)
    return path


def _decode(data):
    if not 0 < len(data) <= LIMIT:
        raise ValueError(INVALID)
    try:
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, RecursionError, ValueError):
        raise ValueError(INVALID) from None
    if (
        type(obj) is not dict or obj.keys() != {"version", "generation", "enabled", "last"}
        or type(obj["version"]) is not int or obj["version"] != 1
        or type(obj["generation"]) is not str or len(obj["generation"]) != 32
        or any(c not in "0123456789abcdef" for c in obj["generation"])
        or type(obj["enabled"]) is not bool
    ):
        raise ValueError(INVALID)
    item = obj["last"]
    if item is None:
        return obj["enabled"], None
    if (
        not obj["enabled"] or type(item) is not dict
        or item.keys() != {"folder", "device", "inode", "source", "stamp"}
        or type(item["source"]) is not str or item["source"] not in FILES
        or type(item["stamp"]) is not list or len(item["stamp"]) != 5
    ):
        raise ValueError(INVALID)
    stamp = tuple(item["stamp"])
    keys = (item["device"], item["inode"], *stamp)
    if (any(type(n) is not int or not 0 <= n < 2**128 for n in keys)
            or not item["inode"] or not stamp[1] or not 0 < stamp[2] <= startup.MAX_JOURNAL):
        raise ValueError(INVALID)
    folder = startup.Directory(_local(item["folder"]), item["device"], item["inode"])
    return True, show_launch.Opening(folder, item["source"], stamp)


@dataclass(frozen=True, slots=True)
class Recent:
    """Instantané du réglage présenté. Un oubli invalide aussi les accusés en vol."""

    _setting: LocalSetting
    _raw: bytes | None = field(repr=False)
    enabled: bool
    last: show_launch.Opening | None

    @classmethod
    def read(cls):
        path = surface_views.default_path().with_name("show-recent.json")
        setting = LocalSetting(_local(str(path)), LIMIT)
        try:
            raw = setting.read()
        except FileNotFoundError:
            if setting.directory is not None:
                raise
            raw = None
        enabled, last = (False, None) if raw is None else _decode(raw)
        return cls(setting, raw, enabled, last)

    def _write(self, enabled, last):
        entry = None if last is None else {
            "folder": str(last.folder.path), "device": last.folder.device, "inode": last.folder.inode,
            "source": last.source, "stamp": last.stamp,
        }
        obj = {"version": 1, "generation": secrets.token_hex(16), "enabled": enabled, "last": entry}
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        if _decode(data) != (enabled, last):
            raise ValueError(INVALID)
        if self._setting.directory is None:
            surface_views._create_parent(self._setting.path.parent)
        self._setting.publish(data, self._raw)
        return Recent(self._setting, data, enabled, last)

    def toggle(self):
        return self._write(not self.enabled, None)

    def forget(self):
        return self._write(self.enabled, None)

    def track(self, plan):
        if not self.enabled or isinstance(plan, _Choice):
            return plan
        return _Choice(plan.folder, plan.source, plan.stamp, self, False, preset=plan.preset)

    def _current(self):
        if self._setting.read() != self._raw:
            raise ValueError("Dernier spectacle modifié ailleurs. Relis la préférence dans Backup.")

    def recall(self):
        """None impose une nouvelle sélection dans le dossier reconnu."""
        p = self.last
        if not self.enabled or p is None:
            raise ValueError("Aucun spectacle mémorisé.")
        self._current()
        with _folder(p.folder.path):
            path = p.folder.verify()
            current = startup.record(path / FILES[p.source][1])
        self._current()
        # SAVE remplace la manuelle, même après ouverture d’une copie de secours.
        # Ne pas lui substituer une ancienne copie qui, elle, n’a pas bougé.
        if p.source != "SHOW" or current.stamp != p.stamp:
            return None
        return _Choice(p.folder, p.source, p.stamp, self, True)


@dataclass(frozen=True, slots=True)
class _Choice(show_launch.Opening):
    preference: Recent
    recalled: bool

    def verify(self):
        if not self.recalled:
            return show_launch.Opening.verify(self)
        # Avant de résoudre le chemin enregistré, refuser les liens ou jonctions
        # introduits depuis le choix. Le même contrôle précède CHECK et APPLY.
        self.preference._current()
        with _folder(self.folder.path):
            path = show_launch.Opening.verify(self)
        self.preference._current()
        return path


def remember(opening):
    """Après l'accusé final de LoadAtStart seulement. Ne jamais relancer un chargement."""
    plan = opening.plan
    if not opening.loaded or not isinstance(plan, _Choice) or plan.recalled:
        return None
    try:
        opening._session()
        if plan.verify() != opening.desk.directory:
            raise ValueError("Dossier modifié.")
        opening._session()
        plan.preference._write(True, show_launch.Opening(plan.folder, plan.source, plan.stamp))
    except (OSError, RuntimeError, ValueError):
        return "Backup · Spectacle chargé, raccourci non enregistré. Vérifie le dernier spectacle."
    return None
