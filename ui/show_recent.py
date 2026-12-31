"""Spectacles récents du compte, sans ouvrir de journal ni démarrer le moteur."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import secrets
import re
import time

if __package__:
    from . import show_launch, startup, surface_views
    from .local_files import LocalSetting, _folder
else:
    import show_launch
    import startup
    import surface_views
    from local_files import LocalSetting, _folder


LIMIT = 16 * 1024
MAX_SHOWS = 50
FILES = show_launch.recovery.FILES
INVALID = "Liste des spectacles récents illisible."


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
        type(obj) is not dict or type(obj.get("version")) is not int
        or obj["version"] not in (1, 2)
        or obj.keys() != ({"version", "generation", "enabled", "last"}
                         | ({"others"} if obj["version"] == 2 else set()))
        or type(obj["generation"]) is not str or len(obj["generation"]) != 32
        or any(c not in "0123456789abcdef" for c in obj["generation"])
        or type(obj["enabled"]) is not bool
    ):
        raise ValueError(INVALID)
    others = obj.get("others", [])
    if type(others) is not list or len(others) >= MAX_SHOWS:
        raise ValueError(INVALID)
    if obj["last"] is None:
        if others:
            raise ValueError(INVALID)
        return obj["enabled"], None, ()
    if not obj["enabled"]:
        raise ValueError(INVALID)
    entries = tuple(_parse(item) for item in (obj["last"], *others))
    if (len({p.folder.path for p in entries}) != len(entries)
            or len({(p.folder.device, p.folder.inode) for p in entries}) != len(entries)):
        raise ValueError(INVALID)
    return True, entries[0], entries[1:]


def _parse(item):
    if (
        type(item) is not dict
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
    return show_launch.Opening(folder, item["source"], stamp)


def _encode(plan):
    return {
        "folder": str(plan.folder.path), "device": plan.folder.device, "inode": plan.folder.inode,
        "source": plan.source, "stamp": plan.stamp,
    }


@dataclass(frozen=True, slots=True)
class Recent:
    """Instantané du réglage présenté. Un oubli invalide aussi les accusés en vol."""

    _setting: LocalSetting
    _raw: bytes | None = field(repr=False)
    enabled: bool
    last: show_launch.Opening | None
    others: tuple = ()

    @property
    def entries(self):
        return () if self.last is None else (self.last, *self.others)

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
        # Une première sauvegarde locale peut créer la liste. Ne pas écrire
        # de préférence à l’ouverture, ni réactiver un refus déjà enregistré.
        values = (True, None, ()) if raw is None else _decode(raw)
        return cls(setting, raw, *values)

    def _publish(self, enabled, entries):
        entries = tuple(entries[:MAX_SHOWS])
        obj = {"version": 2, "generation": secrets.token_hex(16), "enabled": enabled,
               "last": _encode(entries[0]) if entries else None,
               "others": [_encode(p) for p in entries[1:]]}
        while True:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            if len(data) <= LIMIT or not obj["others"]:
                break
            obj["others"].pop()
            entries = entries[:-1]
        values = enabled, entries[0] if entries else None, entries[1:]
        if _decode(data) != values:
            raise ValueError(INVALID)
        if self._setting.directory is None:
            surface_views._create_parent(self._setting.path.parent)
        self._setting.publish(data, self._raw)
        return Recent(self._setting, data, *values)

    def promote(self, plan):
        """Seuls les chemins choisis sont indexés. Le plus récent passe en tête."""
        if not self.enabled:
            return self
        self._current()
        fresh = show_launch.Opening(plan.folder, plan.source, plan.stamp)
        if fresh == self.last:
            return self
        folder = fresh.folder
        keep = (p for p in self.entries if p.folder.path != folder.path
                and (p.folder.device, p.folder.inode) != (folder.device, folder.inode))
        return self._publish(True, (fresh, *keep))

    def add_library(self, rows):
        """Ajout explicite des manuelles affichées, sans toucher aux récents existants."""
        plans = list(self.entries)
        paths = {p.folder.path for p in plans}
        seen = {(p.folder.device, p.folder.inode) for p in plans}
        for row in rows:
            if len(plans) >= MAX_SHOWS:
                break
            if not row.primary or row.path in paths or row.identity in seen:
                continue
            folder = startup.Directory(row.path, *row.identity)
            plans.append(show_launch.Opening(folder, "SHOW", row.stamp))
            paths.add(row.path)
            seen.add(row.identity)
        if len(plans) == len(self.entries):
            return self
        return self._publish(True, plans)

    def toggle(self):
        return self._publish(not self.enabled, ())

    def forget(self, entry=None):
        if entry is not None and entry not in self.entries:
            raise ValueError(INVALID)
        keep = () if entry is None else tuple(p for p in self.entries if p != entry)
        return self._publish(self.enabled, keep)

    def track(self, plan):
        # Sans choix préexistant, le premier raccourci vient d’un SAVE
        # confirmé, jamais d’une simple consultation ou d’un essai.
        if not self.enabled or self._raw is None or isinstance(plan, _Choice):
            return plan
        return _Choice(plan.folder, plan.source, plan.stamp, self, False, preset=plan.preset)

    def _current(self):
        try:
            current = self._setting.read()
        except FileNotFoundError:
            if self._raw is not None or self._setting.directory is not None:
                raise
            current = None  # Compte neuf. publish contrôle encore sous verrou.
        if current != self._raw:
            raise ValueError("Liste modifiée ailleurs. Actualise les spectacles avec F5.")

    def recall(self, entry=None):
        """None impose une nouvelle sélection dans le dossier reconnu."""
        p = self.last if entry is None else entry
        if not self.enabled or p is None or p not in self.entries:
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
    if not opening.loaded or not isinstance(plan, _Choice):
        return None
    try:
        opening._session()
        if plan.verify() != opening.desk.directory:
            raise ValueError("Dossier modifié.")
        opening._session()
        updated = plan.preference.promote(plan)
        index = getattr(opening.desk, "recent_saves", None)
        if index is not None and index.preference is plan.preference:
            index.preference = updated
    except (OSError, RuntimeError, ValueError):
        return "Spectacle chargé, raccourci non enregistré. Vérifie la liste des spectacles."
    return None


@dataclass(slots=True)
class SaveIndex:
    """Consentement et identité issus du sélecteur, limités à ce pupitre local."""

    preference: Recent
    folder: startup.Directory
    _manual: tuple | None = field(default=None, repr=False)

    @classmethod
    def for_result(cls, preference, result):
        mode, work = result
        if preference is None or not preference.enabled or mode not in ("load", "show") or work is None:
            return None
        try:
            folder = work.folder if mode == "load" else startup.Directory.inspect(work)
            return cls(preference, folder)
        except (OSError, RuntimeError, ValueError):
            return None  # Une préférence ne doit jamais empêcher de travailler.

    def _matches(self, desk, proc):
        return (desk.shared is True and not desk.closing and not desk.lost and proc is not None
                and desk.proc is proc and desk.directory == self.folder.path and proc.poll() is None)

    def sent(self, desk):
        # SAVE n’a pas de ticket. Ne pas associer une réponse spontanée ou une
        # réponse perdue à un nouveau pupitre. LIVESAVE possède son propre suivi.
        self._manual = (desk.proc, time.monotonic())

    def cancel(self):
        self._manual = None

    def receive(self, desk, msg):
        if self._manual is None or not msg.startswith(("OK SAVE", "ERR ")):
            return
        proc, start = self._manual
        self.cancel()
        match = re.fullmatch(r"OK SAVE revision=(0|[1-9][0-9]{0,19})", msg)
        if (match and int(match[1]) < 2**64 and start <= time.monotonic() < start + 20
                and int(match[1]) >= show_launch.observed_revision(desk, proc)):
            self.saved(desk, proc)

    def saved(self, desk, proc):
        """L'accusé confirme l'écriture. Seule la métadonnée du journal est relue."""
        try:
            if not self._matches(desk, proc):
                return
            self.preference._current()
            with _folder(self.folder.path):
                plan = show_launch.Opening.choose(self.folder, 0)
                if plan.verify() != desk.directory or not self._matches(desk, proc):
                    return
            self.preference = self.preference.promote(plan)
        except (OSError, RuntimeError, ValueError):
            desk.note("Spectacle enregistré. Liste des spectacles récents non actualisée.")
