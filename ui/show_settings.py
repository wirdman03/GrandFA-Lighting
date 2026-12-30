"""Réglages facultatifs d’une copie locale. Aucun inventaire général du dossier."""
from dataclasses import dataclass, field
import json
import os

if __package__:
    from .local_files import _directory_key, _file_id, _folder, _id, _read_file, _spelling
    from . import layouts, scene3d, scene_optics, scene_photometry, workspaces
else:
    from local_files import _directory_key, _file_id, _folder, _id, _read_file, _spelling
    import layouts, scene3d, scene_optics, scene_photometry, workspaces


def _scene(raw):
    # Plan.__init__ sait lire un chemin. Ici, vérifier uniquement l'instantané
    # déjà borné, avec les mêmes validateurs de personnalité et de position.
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=scene3d._unique)
    if (not isinstance(data, dict) or set(data) != {"version", "positions"}
            or type(data["version"]) is not int or data["version"] != 1
            or not isinstance(data["positions"], dict)):
        raise ValueError("Format de scène inconnu.")
    for key, pose in data["positions"].items():
        scene_optics.mode_for(key)
        scene3d.validate(pose)


_FILES = {
    "lanterne-scene-v1.json": ("Positions de scène", scene3d.MAX_FILE, _scene),
    "lanterne-optique-v1.json": ("Profils optiques", scene_optics.MAX_BYTES, scene_optics.decode),
    "lanterne-photometrie-v1.json": ("Mesures photométriques", scene_optics.MAX_BYTES, scene_photometry.decode),
    "lanterne-layouts.json": ("Plans tactiles", layouts.MAX_BYTES, layouts.decode),
    "lanterne-workspaces.json": ("Espaces de travail", workspaces.MAX_BYTES, workspaces._decode),
}
NAMES = tuple(_FILES)
LABELS = tuple(row[0] for row in _FILES.values())

@dataclass(frozen=True, slots=True)
class Setting:
    name: str
    label: str
    state: str
    reason: str = ""
    data: bytes = field(default=b"", repr=False)
    identity: tuple = field(default=(), repr=False)

    @property
    def size(self):
        return len(self.data)


def _capture(folder, name):
    label, limit, decode = _FILES[name]
    raw, stamp = _read_file(folder, name, limit, folder.meta(name), _spelling)
    try:
        decode(raw)
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise ValueError("Format invalide ou non pris en charge.") from exc
    if _file_id(folder.meta(name), limit) != stamp:
        raise ValueError("Réglage remplacé pendant la validation.")
    folder.check()
    return Setting(name, label, "ready", data=raw, identity=(folder.identity, stamp))


def inspect(directory):
    """Cinq états indépendants. Ne crée aucun verrou et n’ouvre aucun périphérique."""
    rows = []
    with _folder(directory) as src:
        for name, (label, _, _) in _FILES.items():
            try:
                src.meta(name)
            except FileNotFoundError:
                rows.append(Setting(name, label, "missing", "Absent."))
                continue
            except OSError:
                rows.append(Setting(name, label, "invalid", "Accès impossible."))
                continue
            try:
                rows.append(_capture(src, name))
            except ValueError as exc:
                rows.append(Setting(name, label, "invalid", str(exc)))
            except OSError:
                rows.append(Setting(name, label, "invalid", "Lecture impossible ou interrompue."))
    return tuple(rows)


def _selected(settings, names):
    rows = tuple(settings)
    chosen = tuple(names)
    if (len(rows) != len(NAMES) or any(type(row) is not Setting for row in rows)
            or tuple(row.name for row in rows) != NAMES
            or any(type(n) is not str or n not in NAMES for n in chosen)
            or len(set(chosen)) != len(chosen)):
        raise ValueError("Sélection de réglages incorrecte.")
    return tuple(row for row in rows if row.name in chosen)


def _verify(src, rows):
    for row in rows:
        if (row.state != "ready" or type(row.data) is not bytes
                or _capture(src, row.name) != row):
            raise ValueError("Réglage indisponible ou modifié. Relire le dossier.")


def verify_selected(directory, settings, names):
    """Garde finale de la source avant publication du dossier par l’appelant."""
    rows = _selected(settings, names)
    with _folder(directory) as src:
        _verify(src, rows)


def copy_selected(directory, staging, settings, names):
    """Staging privé appartenant à l’appelant. Toute erreur interdit sa publication."""
    rows = _selected(settings, names)
    with _folder(directory) as src, _folder(staging) as dst:
        if src.identity == dst.identity:
            raise ValueError("Dossier de copie distinct requis.")
        _verify(src, rows)
        written = {}
        for row in rows:
            with os.fdopen(dst.open(row.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as stream:
                fd = stream.fileno()
                if stream.write(row.data) != row.size:
                    raise OSError("Écriture incomplète.")
                stream.flush()
                os.fsync(fd)
                written[row.name] = _id(os.fstat(fd))
        for row in rows:
            result = _capture(dst, row.name)
            if result.identity[1][:3] != written[row.name] or result.data != row.data:
                raise ValueError("Écart à la relecture de la copie.")
        _verify(src, rows)
    return tuple(written)
