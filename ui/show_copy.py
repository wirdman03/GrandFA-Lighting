"""Copie hors ligne. Seul le moteur interprète ou publie le journal."""
from dataclasses import dataclass, field
import hashlib
import os
import re
import stat
import subprocess
import threading

if __package__:
    from . import show_settings, startup
else:
    import show_settings, startup


NAMES = tuple(stem+suffix for _, stem in startup.JOURNALS for suffix in (".journal", ".journal.bak"))
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIMEOUT = 120


@dataclass(frozen=True, slots=True)
class Review:
    folder: startup.Directory
    name: str
    version: int
    steps: int
    digest: str
    settings: tuple
    identity: tuple
    payload: bytes = field(repr=False)


def _identity(folder, name):
    if name not in NAMES:
        raise ValueError("Choisis un des six journaux de ce spectacle.")
    meta = (folder.verify()/name).lstat()
    if not startup.plain(meta) or not 0 < meta.st_size <= startup.MAX_JOURNAL:
        raise ValueError("Choisis un journal ordinaire, non vide et de 128 Mio au maximum.")
    return meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns


def inspect(engine, folder, name):
    stamp = _identity(folder, name)
    try:
        result = subprocess.run([engine, "--show-copy", "inspect", folder.path/name],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=FLAGS, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ValueError("Lecture trop longue. Vérifie le support et recommence.") from None
    header, _, payload = result.stdout.partition(b"\n")
    match = re.fullmatch(rb"OK SHOW ([12]) ([0-9]{1,15}) ([0-9]{1,9})", header)
    if (result.returncode or not match or int(match[3]) != len(payload) or stamp[2] != len(payload)):
        raise ValueError("Lecture refusée. Vérifie le chemin et l’intégrité du journal ou essaie une autre sauvegarde.")
    settings = show_settings.inspect(folder.verify())
    if _identity(folder, name) != stamp:
        raise ValueError("Le journal a changé pendant la lecture. Relance la vérification.")
    return Review(folder, name, int(match[1]), int(match[2]), hashlib.sha256(payload).hexdigest(),
                  settings, stamp, payload)


def destination(review, parent, name):
    target = parent.verify()/startup.valid_name(name)
    if name.startswith("._") or name.lower() == "lanterne.journal.lock":
        raise ValueError("Ce nom est réservé au stockage. Choisis un autre nom.")
    if review.folder.verify() in target.parents:
        raise ValueError("Choisis un emplacement en dehors du spectacle d’origine.")
    try:
        target.lstat()
    except FileNotFoundError:
        return target
    raise FileExistsError


def _check(review):
    if _identity(review.folder, review.name) != review.identity:
        raise ValueError("Le journal a changé depuis la vérification. Relis la sauvegarde.")


def _created(parent, target):
    parent.verify()
    meta = target.lstat()
    if (not stat.S_ISDIR(meta.st_mode)
            or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Vérifie l’emplacement de la copie.")
    folder = startup.Directory.inspect(target)
    if (folder.device, folder.inode) != (meta.st_dev, meta.st_ino) or folder.path.parent != parent.path:
        raise ValueError("Vérifie le dossier créé. Son emplacement a changé.")
    return folder


def _exchange(child, review, parent, target, names):
    outgoing, incoming = child.stdin, child.stdout
    outgoing.write(len(review.payload).to_bytes(8, "big"))
    outgoing.write(review.payload)
    outgoing.flush()
    if incoming.readline(64) != b"OK DIRECTORY\n":
        raise ValueError("Création refusée. Relis la source et vérifie le nom et les droits du dossier parent.")
    created = _created(parent, target)
    show_settings.copy_selected(review.folder.verify(), created.verify(), review.settings, names)
    _check(review)
    show_settings.verify_selected(review.folder.verify(), review.settings, names)
    parent.verify()
    created.verify()
    outgoing.write(b"PUBLISH\n")
    outgoing.close()
    if incoming.read(64) != b"OK COPIED\n" or child.wait(timeout=TIMEOUT):
        raise ValueError("La publication du journal n’a pas été confirmée.")
    parent.verify()
    created.verify()
    return created


def create(engine, review, parent, name, names):
    """Publier en dernier. Ne supprime aucun dossier en cas d’interruption."""
    names = tuple(names)
    _check(review)
    target = destination(review, parent, name)
    show_settings.verify_selected(review.folder.verify(), review.settings, names)
    with subprocess.Popen([engine, "--show-copy", "create", review.folder.path/review.name, target],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=FLAGS) as child:
        deadline = threading.Timer(TIMEOUT, child.kill)
        deadline.daemon = True
        deadline.start()
        try:
            return _exchange(child, review, parent, target, names)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            detail = startup.error_message(exc) if isinstance(exc, ValueError) else "Échange interrompu."
            if os.path.lexists(target):
                detail += " La copie peut être incomplète. Vérifie le nouveau dossier."
            raise ValueError(detail) from None
        finally:
            deadline.cancel()
            if child.poll() is None:
                child.kill()
                child.wait()
