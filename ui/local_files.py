"""Lecture bornée, verrou de pupitre et publication dans un dossier de spectacle vérifié."""
from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import secrets
import stat
import sys


_FLAGS = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
_RELATIVE = os.open in os.supports_dir_fd and os.stat in os.supports_dir_fd


def _alias(meta):
    return bool(getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _id(meta):
    return meta.st_dev, meta.st_ino, getattr(meta, "st_birthtime_ns", getattr(meta, "st_birthtime", None))


def _directory_key(meta, windows):
    if windows:
        # Some Windows volumes synthesize the birth time from the date
        # of the last change. Adding a child then changes it as well.
        # Retain the volume and file identifier and pin the directory while
        # it is open. File signatures still include timestamps and bytes.
        if not meta.st_ino:
            raise ValueError("Identifiant du dossier indisponible.")
        return meta.st_dev, meta.st_ino, None
    return _id(meta)


def _dir_id(meta):
    if not stat.S_ISDIR(meta.st_mode) or _alias(meta):
        raise ValueError("Dossier local sans lien attendu.")
    return _directory_key(meta, os.name == "nt")


def _file_id(meta, limit):
    _regular(meta)
    if not 0 < meta.st_size <= limit:
        raise ValueError("Taille hors limites.")
    return (*_id(meta), meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns)


@dataclass(frozen=True)
class _Folder:
    path: Path
    fd: int | None
    identity: tuple

    def check(self):
        if _dir_id(self.path.lstat()) != self.identity:
            raise ValueError("Dossier remplacé.")

    def meta(self, name):
        if self.fd is not None:
            return os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        self.check()
        return (self.path/name).lstat()

    def open(self, name, flags):
        if self.fd is not None:
            return os.open(name, flags | _FLAGS, 0o600, dir_fd=self.fd)
        self.check()
        return os.open(self.path/name, flags | _FLAGS, 0o600)


@contextmanager
def _pin_directory(path):
    if os.name != "nt":
        yield
        return
    import ctypes as c
    from ctypes import wintypes as w

    kernel = c.WinDLL("kernel32", use_last_error=True)
    create, close = kernel.CreateFileW, kernel.CloseHandle
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    close.argtypes = (w.HANDLE,)
    close.restype = w.BOOL
    # Attribute-only opens do not enforce sharing against a rename. Ask
    # for FILE_LIST_DIRECTORY as well, without enumerating any children.
    # Open the directory itself, never follow a replacement reparse point.
    list_directory, file_read_attributes, share_rw, open_existing = 1, 0x80, 3, 3
    backup_semantics, open_reparse_point = 0x02000000, 0x00200000
    handle = create(str(path), list_directory | file_read_attributes, share_rw, None, open_existing,
                    backup_semantics | open_reparse_point, None)
    if not handle or handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        yield
    finally:
        if not close(handle):
            raise c.WinError(c.get_last_error())


@contextmanager
def _folder(directory):
    path = Path(directory)
    if not path.is_absolute() or ".." in path.parts or str(path).startswith(("//", "\\\\")):
        raise ValueError("Dossier local absolu attendu.")
    # Les chemins sont déjà résolus par le sélecteur de dossier. Ne pas
    # accepter un alias réintroduit entre la sélection et cette lecture.
    for parent in reversed(path.parents):
        _dir_id(parent.lstat())
    identity = _dir_id(path.lstat())
    fd = None
    try:
        if _RELATIVE:
            fd = os.open(path, os.O_RDONLY | _FLAGS | getattr(os,"O_DIRECTORY",0))
            if _dir_id(os.fstat(fd)) != identity:
                raise ValueError("Dossier modifié pendant l’ouverture.")
        with _pin_directory(path):
            folder = _Folder(path, fd, identity)
            folder.check()
            yield folder
            folder.check()
    finally:
        if fd is not None:
            os.close(fd)


def _spelling(folder, fd, name):
    # Vérifier le vrai nom sur les volumes insensibles à la casse, sans
    # énumérer les autres fichiers ni récupérer leurs attributs.
    if sys.platform == "darwin":
        import fcntl
        actual = os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).split(b"\0", 1)[0])
    elif os.name == "nt":
        actual = os.path.realpath(folder.path/name, strict=True)
    elif sys.platform.startswith("linux") and os.path.isdir("/proc/self/fd"):
        actual = os.readlink(f"/proc/self/fd/{fd}")
    else:
        return
    if Path(actual).name != name:
        raise ValueError("Nom de fichier différent du nom attendu.")


def _regular(meta):
    if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or _alias(meta):
        raise ValueError("Fichier ordinaire sans lien attendu.")
    return meta.st_dev, meta.st_ino


def _read(folder, name, limit):
    try:
        meta = folder.meta(name)
    except FileNotFoundError:
        return None
    return _read_file(folder, name, limit, meta, _spelling)[0]


def _same_open_file(path_key, opened_key, windows):
    # Sous Windows, une lecture par chemin peut exposer la date de création
    # dans st_ctime_ns et le handle la date de changement après renommage.
    # Comparer tous les autres champs. Les deux dates sont chacune contrôlées
    # une deuxième fois par la même méthode avant d'accepter les octets.
    if windows:
        return bool(path_key[1]) and path_key[:-1] == opened_key[:-1]
    return path_key == opened_key


def _read_file(folder, name, limit, meta, spelling):
    stamp = _file_id(meta, limit)
    with os.fdopen(folder.open(name, os.O_RDONLY), "rb") as stream:
        fd = stream.fileno()
        opened = _file_id(os.fstat(fd), limit)
        if not _same_open_file(stamp, opened, os.name == "nt"):
            raise ValueError("Fichier remplacé avant la lecture.")
        spelling(folder, fd, name)
        data = stream.read(limit + 1)
        if len(data) != meta.st_size or _file_id(os.fstat(fd), limit) != opened:
            raise ValueError("Fichier modifié pendant la lecture.")
    if _file_id(folder.meta(name), limit) != stamp:
        raise ValueError("Fichier modifié ou remplacé pendant la lecture.")
    return data, stamp


@contextmanager
def _writer(folder, name):
    # Un fichier de verrou stable commun aux pupitres, distinct du verrou du moteur.
    try:
        before = _regular(folder.meta(name))
    except FileNotFoundError:
        before = None
    flags = os.O_RDWR if before else os.O_RDWR | os.O_CREAT | os.O_EXCL
    fd = folder.open(name, flags)
    try:
        current = _regular(os.fstat(fd))
        if before and current != before:
            raise ValueError("Verrou remplacé avant l’ouverture.")
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if _regular(folder.meta(name)) != current:
            raise ValueError("Verrou remplacé pendant l’ouverture.")
        yield current
    finally:
        os.close(fd)


@contextmanager
def writer(path):
    path = Path(path).absolute()
    with _folder(path.parent) as folder, _writer(folder, path.name):
        yield


def _discard(folder, name, identity):
    # Après déplacement sur POSIX, le descripteur désigne encore le dossier
    # d'origine. Ne pas supprimer un remplaçant qui porterait le même nom.
    try:
        if identity != _regular(folder.meta(name)):
            return
        if folder.fd is None:
            folder.check()
            os.unlink(folder.path/name)
        else:
            os.unlink(name, dir_fd=folder.fd)
    except FileNotFoundError:
        pass


@contextmanager
def _staged(folder, data, limit):
    name = ".lanterne-" + secrets.token_hex(12) + ".tmp"
    fd = folder.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    identity = None
    try:
        with os.fdopen(fd, "wb") as stream:
            try:
                if stream.write(data) != len(data):
                    raise OSError("Écriture incomplète du réglage.")
                stream.flush()
                os.fsync(fd)
            except BaseException:
                # Sur exFAT, l'identifiant provisoire du fichier vide peut
                # changer à la première synchronisation ou à la fermeture.
                identity = _regular(os.fstat(fd))
                if folder.fd is not None:
                    _discard(folder, name, identity)
                    identity = None
                raise
            identity = _regular(os.fstat(fd))
        folder.check()
        if _read(folder, name, limit) != data:
            raise ValueError("Écriture du réglage non vérifiée.")
        yield name, identity
        identity = None  # Le temporaire est devenu le fichier définitif.
    finally:
        if identity is not None:
            _discard(folder, name, identity)


class LocalSetting:
    """Une vue reste liée au dossier ouvert, y compris après relecture."""
    def __init__(self, path, limit):
        self.path = Path(path).absolute()
        self.limit = limit
        self.directory = None

    @contextmanager
    def _open(self):
        with _folder(self.path.parent) as folder:
            if self.directory is None:
                self.directory = folder.identity
            elif self.directory != folder.identity:
                raise ValueError("Dossier de spectacle remplacé. Rouvrir le spectacle.")
            if self.path.is_symlink():
                raise ValueError("Un lien ne peut pas servir de fichier de réglages.")
            yield folder

    def read(self):
        with self._open() as folder:
            return _read(folder, self.path.name, self.limit)

    def publish(self, data, original):
        if not isinstance(data, bytes) or not 0 < len(data) <= self.limit:
            raise ValueError("Taille du réglage hors limites.")
        name = self.path.name
        lock = self.path.with_suffix(".lock").name
        with self._open() as folder, _writer(folder, lock) as owner:
            with _staged(folder, data, self.limit) as (tmp, identity):
                if _read(folder, name, self.limit) != original:
                    raise ValueError("Réglages modifiés ailleurs. Relire avant d’enregistrer.")
                if _regular(folder.meta(lock)) != owner or _regular(folder.meta(tmp)) != identity:
                    raise ValueError("Fichier remplacé pendant l’enregistrement.")
                folder.check()
                if folder.fd is None:
                    os.replace(folder.path/tmp, self.path)
                else:
                    os.replace(tmp, name, src_dir_fd=folder.fd, dst_dir_fd=folder.fd)
            try:
                if folder.fd is not None:
                    os.fsync(folder.fd)
                folder.check()
                if _read(folder, name, self.limit) != data:
                    raise ValueError("Écart à la relecture.")
            except (OSError, ValueError) as error:
                raise OSError("Réglages remplacés, confirmation impossible. Rouvrir le spectacle.") from error
