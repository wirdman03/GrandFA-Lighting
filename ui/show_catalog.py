"""Catalogue local du dossier choisi. Seules les métadonnées sont consultées.

La présence d’une source ne garantit ni son intégrité, ni la possibilité de
l’ouvrir. Le choix et la lecture du journal restent du ressort de l’accueil.
"""

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import chain
import math
import os
from pathlib import Path
import re
import stat
import unicodedata


NAMES = tuple(
    stem + suffix for stem in ("show", "autosave", "standby") for suffix in (".journal", ".journal.bak")
)
MAX_JOURNAL = 128 * 1024 * 1024
MAX_INSPECTED, MAX_ENTRIES = 2048, 512
_WINDOWS = os.name == "nt"
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])")
_FORBIDDEN = frozenset('<>:"/\\|?*')
_CHANGED = "Le dossier a changé. Actualise la bibliothèque et choisis de nouveau le spectacle."


@dataclass(frozen=True, slots=True)
class Entry:
    name: str
    path: Path
    date: float
    size: int
    source: str
    count: int
    parent: tuple[int, int]
    identity: tuple[int, int]
    stamp: tuple
    versions: tuple

    def filtered(self, accepts):
        active = [v for v in self.versions if accepts(v[0])]
        if not active:
            return None
        name, date, size, stamp = max(active, key=lambda v: (v[0] == NAMES[0], v[1]))
        return replace(self, source=name, date=date, size=size, stamp=stamp, count=len(active))

    @property
    def primary(self):
        return self.source == NAMES[0]

    @property
    def key(self):
        """Stable under filtering, sorting and journal updates, never a list index."""
        return self.parent, self.identity, str(self.path)


@dataclass(frozen=True, slots=True)
class Catalog:
    entries: tuple[Entry, ...]
    inspected: int
    truncated: bool
    errors: int

    @property
    def incomplete(self):
        return self.truncated or bool(self.errors)


def _readable(text):
    return all(unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in text)


def _name(raw):
    """Mirror startup.valid_name without importing Tk. Keep the original path."""
    if (
        not raw
        or raw != raw.strip()
        or raw.endswith(".")
        or _FORBIDDEN.intersection(raw)
        or not _readable(raw)
        or _RESERVED.fullmatch(raw.partition(".")[0].rstrip().upper())
    ):
        raise ValueError("Nom de dossier à vérifier.")
    display = unicodedata.normalize("NFC", raw)
    if len(display.encode("utf-8")) > 255:
        raise ValueError("Nom de dossier trop long.")
    return display


def _chosen(folder):
    # Directory.inspect has already resolved the user's choice. Do not call
    # resolve() on an unchecked path, even to compare it with the previous one.
    try:
        raw = os.fspath(folder.path)
        path = Path(raw)
        device, inode = folder.device, folder.inode
    except (AttributeError, TypeError):
        raise ValueError("Choisis un dossier de bibliothèque.") from None
    if (
        not path.is_absolute()
        or ".." in path.parts
        or raw.startswith(("//", "\\\\"))
        or str(path).startswith(("//", "\\\\"))
        or not _readable(str(path))
        or type(device) is not int
        or type(inode) is not int
        or inode <= 0
    ):
        raise ValueError("Choisis un dossier local absolu dont l’identité est vérifiable.")
    return path, (device, inode)


def _alias(meta):
    return stat.S_ISLNK(meta.st_mode) or bool(
        getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _identity(meta):
    if not stat.S_ISDIR(meta.st_mode) or _alias(meta) or meta.st_ino <= 0:
        raise ValueError(_CHANGED)
    return meta.st_dev, meta.st_ino


@lru_cache(maxsize=1)
def _attribute_reader():
    import ctypes

    reader = ctypes.WinDLL("kernel32", use_last_error=True).GetFileAttributesW
    reader.argtypes = (ctypes.c_wchar_p,)
    reader.restype = ctypes.c_uint32
    return reader


def _windows_meta(path):
    # On Windows, DirEntry.stat() may return zero for device and inode. Check
    # for all reparse points before lstat, even those not exposed as symlinks.
    import ctypes

    attributes = _attribute_reader()(str(path))
    if attributes == 0xFFFFFFFF:
        code = ctypes.get_last_error()
        if code in (2, 3):
            raise FileNotFoundError
        raise ctypes.WinError(code)
    if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Lien ou point de jonction ignoré.")
    return path.lstat()


@contextmanager
def _pin_windows(path, child):
    if __package__:
        from .local_files import _pin_directory
    else:
        from local_files import _pin_directory

    # The parent remains pinned when entering its direct child. Keep rename
    # sharing disabled until the final identity comparison.
    with ExitStack() as pins:
        components = (path,) if child else chain(reversed(path.parents), (path,))
        for part in components:
            meta = _windows_meta(part)
            if not stat.S_ISDIR(meta.st_mode) or _alias(meta):
                raise ValueError(_CHANGED)
            pins.enter_context(_pin_directory(part))
            meta = _windows_meta(part)
            if not stat.S_ISDIR(meta.st_mode) or _alias(meta):
                raise ValueError(_CHANGED)
        yield


@contextmanager
def _descriptor(path, parent_fd):
    # Every component is relative to a checked directory. Only directories
    # are opened, never a journal, even if its name points at a device.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    fd = None
    try:
        for piece in path.parts if parent_fd is None else (path.name,):
            previous = fd
            fd = os.open(piece, flags, dir_fd=previous if previous is not None else parent_fd)
            if previous is not None:
                os.close(previous)
        yield fd
    finally:
        if fd is not None:
            os.close(fd)


@dataclass(frozen=True, slots=True)
class _Folder:
    path: Path
    identity: tuple
    fd: int | None

    def meta(self, name):
        if self.fd is None:
            return _windows_meta(self.path / name)
        return os.stat(name, dir_fd=self.fd, follow_symlinks=False)


@contextmanager
def _directory(path, expected, parent=None):
    if _WINDOWS:
        with _pin_windows(path, parent is not None):
            if _identity(_windows_meta(path)) != expected:
                raise ValueError(_CHANGED)
            yield _Folder(path, expected, None)
            if _identity(_windows_meta(path)) != expected:
                raise ValueError(_CHANGED)
    else:
        with _descriptor(path, parent.fd if parent else None) as fd:
            if _identity(os.fstat(fd)) != expected:
                raise ValueError(_CHANGED)
            yield _Folder(path, expected, fd)
            if parent:
                if _identity(parent.meta(path.name)) != expected:
                    raise ValueError(_CHANGED)
            else:
                with _descriptor(path, None) as check:
                    if _identity(os.fstat(check)) != expected:
                        raise ValueError(_CHANGED)


def _summary(parent, child, display):
    """Prefer the main show. Otherwise identify the newest available recovery file."""
    versions = []
    errors = 0
    for filename in NAMES:
        try:
            meta = child.meta(filename)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            errors += 1
            continue
        if (
            not stat.S_ISREG(meta.st_mode)
            or _alias(meta)
            or meta.st_nlink != 1
            or not 0 < meta.st_size <= MAX_JOURNAL
            or not math.isfinite(meta.st_mtime)
        ):
            errors += 1
            continue
        stamp = tuple(
            getattr(meta, field, None)
            for field in ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
        )
        versions.append((filename, meta.st_mtime, meta.st_size, stamp))
    if not versions:
        return None, errors
    name, date, size, stamp = max(versions, key=lambda v: (v[0] == NAMES[0], v[1]))
    return (
        Entry(
            display,
            child.path,
            date,
            size,
            name,
            len(versions),
            parent.identity,
            child.identity,
            stamp,
            tuple(versions),
        ),
        errors,
    )


def _candidate(parent, item):
    raw = item.name
    if not item.is_dir(follow_symlinks=False):
        return None, 0
    display = _name(raw)
    identity = _identity(parent.meta(raw))
    with _directory(parent.path / raw, identity, parent) as child:
        return _summary(parent, child, display)


def scan(folder) -> Catalog:
    """Inspect one explicitly chosen directory. Never descend beyond its immediate children.

    Only one extra name is requested to detect a truncated enumeration.
    Unavailable or replaced roots raise OSError or ValueError. An inaccessible
    child or an unsafe journal is counted as a warning on the returned result.
    """
    path, expected = _chosen(folder)
    entries = []
    errors = inspected = 0
    truncated = False
    with _directory(path, expected) as parent:
        with os.scandir(parent.fd if parent.fd is not None else path) as children:
            while True:
                try:
                    item = next(children)
                except StopIteration:
                    break
                except OSError:
                    errors += 1
                    break
                if inspected >= MAX_INSPECTED or len(entries) >= MAX_ENTRIES:
                    truncated = True
                    break
                inspected += 1
                try:
                    row, warnings = _candidate(parent, item)
                except (OSError, ValueError):
                    errors += 1
                    continue
                errors += warnings
                if row is not None:
                    entries.append(row)
    return Catalog(tuple(entries), inspected, truncated, errors)


def revalidate(folder, entry, inspect=None):
    """Recheck both identities and the presence of a source, without opening a file.

    With inspect=Directory.inspect, return the inspected Directory and verify it
    before releasing the directory handles. Without a callback return the Path.
    """
    path, expected = _chosen(folder)
    if (
        not isinstance(entry, Entry)
        or entry.parent != expected
        or not isinstance(entry.path, Path)
        or str(entry.path.parent) != str(path)
        or _name(entry.path.name) != entry.name
    ):
        raise ValueError(_CHANGED)
    with _directory(path, expected) as parent:
        if _identity(parent.meta(entry.path.name)) != entry.identity:
            raise ValueError(_CHANGED)
        with _directory(entry.path, entry.identity, parent) as child:
            current, _ = _summary(parent, child, entry.name)
            if current is None:
                raise ValueError("Aucun journal ordinaire disponible. Actualise la bibliothèque.")
            if inspect is None:
                return child.path
            # The callback takes a path, not our handles. Recheck that path
            # immediately before handing it off, as well as on context exit.
            if not _WINDOWS:
                with _descriptor(path, None) as check:
                    if _identity(os.fstat(check)) != expected:
                        raise ValueError(_CHANGED)
            if _identity(parent.meta(child.path.name)) != child.identity:
                raise ValueError(_CHANGED)
            chosen = inspect(child.path)
            checked, identity = _chosen(chosen)
            if checked != child.path or identity != child.identity:
                raise ValueError(_CHANGED)
            return chosen


def _fold(text):
    normal = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe").replace("æ", "ae"))
    return "".join(c for c in normal if unicodedata.category(c) != "Mn")


def visible(catalog, query="", sort="date", reverse=True):
    """Order a fresh tuple. The immutable entries keep their keys across changes."""
    if sort not in ("date", "name", "size") or type(reverse) is not bool or type(query) is not str:
        raise ValueError("Filtre de spectacles ou ordre de tri incorrect.")
    needle = _fold(query.strip())

    def order(entry):
        name = (_fold(entry.name), entry.name, entry.path.name)
        if sort == "name":
            return name
        return (entry.date if sort == "date" else entry.size, *name)

    rows = (entry for entry in catalog.entries if needle in _fold(entry.name))
    return tuple(sorted(rows, key=order, reverse=reverse))


def index(rows, selected):
    """Return None when the selected key is hidden. Keep the key to restore it later."""
    return next((position for position, entry in enumerate(rows) if entry.key == selected), None)
