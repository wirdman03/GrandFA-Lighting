"""Mise à jour facultative des seuls profils publics OFL, hors du fil graphique.

Deux requêtes HTTPS vers des hôtes fixes, sans identifiant, adresse de retour,
cookie ni donnée du pupitre. Le cache associe un commit annoncé par GitHub et
l'empreinte locale des octets reçus. Une relecture vérifie leur cohérence et
refait la conversion. Elle ne peut authentifier un dossier réécrit avec son
manifeste. Aucune fiche OFL ne vaut une certification du fabricant.
"""
from dataclasses import dataclass
import hashlib
import http.client
import ipaddress
import json
import os
import sys
from pathlib import Path
import queue
import re
import socket
import threading
import time

if __package__:
    from . import fixture_ofl_import as ofl, local_files, query_catalog, surface_views
else:
    import fixture_ofl_import as ofl, local_files, query_catalog, surface_views


_API = "api.github.com"
_HOST = "codeload.github.com"
_REPO = "/OpenLightingProject/open-fixture-library"
_API_LIMIT = 128 * 1024
_TIMEOUT = 35
_SHA = re.compile("[0-9a-f]{40}")
_CHANGED = "Cache OFL modifié ailleurs. Relis la bibliothèque."
_DAMAGED = "Cache OFL incomplet ou incohérent."
_DNS = threading.BoundedSemaphore(2)


def _check(cancelled):
    if cancelled is not None and cancelled():
        raise ValueError("Mise à jour OFL annulée.")


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("Délai de mise à jour OFL dépassé.")
    return left


def _resolve(host, deadline):
    # Socket timeouts alone don't bound a blocking system resolver. A late
    # result may only enter this private queue, never initiate an HTTP request.
    result = queue.Queue(maxsize=1)
    if not _DNS.acquire(blocking=False):
        raise OSError("Résolution des adresses GitHub déjà en cours.")

    def lookup():
        try:
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        except OSError:
            addresses = ()
        finally:
            _DNS.release()
        result.put(addresses)

    try:
        threading.Thread(target=lookup, name="OFL DNS", daemon=True).start()
    except RuntimeError:
        _DNS.release()
        raise OSError("Résolution des adresses GitHub indisponible.") from None
    try:
        return result.get(timeout=min(6, _remaining(deadline)))
    except queue.Empty:
        raise TimeoutError("Résolution des adresses GitHub trop lente.") from None


class _Download(query_catalog._Stream):
    def __init__(self, sock, deadline, limit, cancelled):
        super().__init__(sock, deadline, limit)
        self.cancelled = cancelled

    def readinto(self, buffer):
        _check(self.cancelled)
        return super().readinto(buffer)


def _chunks(stream, limit):
    # HTTPResponse.read accepts EOF after a bare zero or an incomplete final
    # trailer. These two endpoints require neither extensions nor trailers.
    data = bytearray()
    while True:
        line = stream.readline(12)
        if not re.fullmatch(rb"[a-fA-F0-9]{1,8}\r\n", line):
            raise ValueError("Taille de fragment HTTPS OFL invalide.")
        size = int(line, 16)
        if size > limit-len(data):
            raise ValueError("Réponse HTTPS OFL trop volumineuse.")
        chunk = stream.read(size+2)
        if len(chunk) != size+2 or chunk[-2:] != b"\r\n":
            raise ValueError("Fragment HTTPS OFL incomplet.")
        if not size:
            return bytes(data)
        data.extend(chunk[:-2])


def _body(response, archive, limit):
    response.begin()
    if response.status != 200:
        raise ValueError(f"Téléchargement OFL refusé (HTTP {response.status}).")
    h = response.headers
    types = ("application/gzip", "application/x-gzip", "application/octet-stream") if archive else (
             "application/json", "application/vnd.github+json")
    if (h.defects or len(h.get_all("Content-Type", [])) != 1 or h.get_content_type() not in types
            or [s.lower() for s in h.get_all("Content-Encoding", [])] not in ([], ["identity"])
            or h.get_all("Content-Range")):
        raise ValueError("Réponse HTTPS OFL inattendue.")
    lengths = h.get_all("Content-Length", [])
    transfers = [s.lower() for s in h.get_all("Transfer-Encoding", [])]
    if lengths:
        if (len(lengths) != 1 or transfers or not re.fullmatch("[1-9][0-9]{0,9}", lengths[0])
                or int(lengths[0]) > limit):
            raise ValueError("Taille HTTPS OFL excessive ou ambiguë.")
    elif transfers != ["chunked"]:
        raise ValueError("Délimitation HTTPS OFL absente ou ambiguë.")
    data = _chunks(response.fp, limit) if transfers else response.read(limit+1)
    if not 0 < len(data) <= limit or lengths and len(data) != int(lengths[0]):
        raise ValueError("Téléchargement OFL interrompu ou excessif.")
    return data


def _get(commit, deadline, cancelled):
    if commit is None:
        host, path = _API, "/repos" + _REPO + "/commits?per_page=1"
        accept, limit = "application/vnd.github+json", _API_LIMIT
    else:
        if type(commit) is not str or not _SHA.fullmatch(commit):
            raise ValueError("Commit GitHub invalide.")
        host, path = _HOST, _REPO + "/tar.gz/" + commit
        accept, limit = "application/octet-stream", ofl.MAX_ARCHIVE
    request = (f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Lanterne-OFL\r\n"
               f"Accept: {accept}\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n").encode("ascii")
    _check(cancelled)
    try:
        import ssl
    except ImportError:
        raise OSError("Accès HTTPS indisponible.") from None
    context = ssl.create_default_context()
    # Embedded macOS Python has no framework-relative CA bundle. Use the
    # system roots only if the operator has not selected a different store.
    if (sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]
            and "SSL_CERT_FILE" not in os.environ and "SSL_CERT_DIR" not in os.environ):
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    _remaining(deadline)
    _check(cancelled)
    try:
        for family, kind, protocol, _, address in _resolve(host, deadline)[:8]:
            ip = ipaddress.ip_address(address[0])
            if (family not in (socket.AF_INET, socket.AF_INET6) or address[1] != 443
                    or not ip.is_global or ip.is_multicast):
                continue
            _check(cancelled)
            with socket.socket(family, kind, protocol) as raw:
                raw.settimeout(min(5, _remaining(deadline)))
                try:
                    raw.connect(address)
                except OSError:
                    continue
                raw.settimeout(min(8, _remaining(deadline)))
                with context.wrap_socket(raw, server_hostname=host) as sock:
                    _check(cancelled)
                    sock.settimeout(_remaining(deadline))
                    sock.sendall(request)
                    # Bound even a trickle of headers and chunk delimiters.
                    stream = _Download(sock, deadline, limit, cancelled)
                    with http.client.HTTPResponse(stream) as response:
                        result = _body(response, commit is not None, limit)
                        _remaining(deadline)
                        return result
    except TimeoutError:
        raise TimeoutError("Délai de téléchargement OFL dépassé.") from None
    except ssl.SSLCertVerificationError:
        raise OSError("Certificat HTTPS non vérifié. Le catalogue précédent est conservé.") from None
    except (http.client.HTTPException, OSError, OverflowError):
        raise OSError("Téléchargement HTTPS OFL impossible ou interrompu.") from None
    raise OSError("Hôte GitHub inaccessible.")


def _json(raw):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Clé JSON OFL en double.")
        return data

    def invalid(_):
        raise ValueError("Nombre JSON OFL invalide.")

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid,
                          parse_int=lambda s: int(s) if len(s) <= 24 else invalid(s))
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Réponse ou manifeste OFL illisible.") from None


def _latest(raw):
    # In particular, ignore any URLs or author information in the API data.
    data = _json(raw)
    if (type(data) is not list or len(data) != 1 or type(data[0]) is not dict
            or type(data[0].get("sha")) is not str or not _SHA.fullmatch(data[0]["sha"])):
        raise ValueError("Référence GitHub du catalogue OFL invalide.")
    return data[0]["sha"]


@dataclass(frozen=True)
class _Reference:
    slot: int
    commit: str
    sha256: str
    size: int

    def encode(self):
        doc = dict(format="lanterne-ofl", version=1, slot=self.slot, commit=self.commit,
                   sha256=self.sha256, size=self.size)
        return (json.dumps(doc, separators=(",", ":"))+"\n").encode("ascii")

    @classmethod
    def parse(cls, raw):
        data = _json(raw)
        if not isinstance(data, dict):
            raise ValueError(_DAMAGED)
        ref = cls(*(data.get(k) for k in ("slot", "commit", "sha256", "size")))
        if (type(ref.slot) is not int or ref.slot not in (0, 1) or type(ref.size) is not int
                or not 0 < ref.size <= ofl.MAX_ARCHIVE or type(ref.commit) is not str
                or not _SHA.fullmatch(ref.commit) or type(ref.sha256) is not str
                or not re.fullmatch("[0-9a-f]{64}", ref.sha256) or ref.encode() != raw):
            raise ValueError(_DAMAGED)
        return ref


class _Cache:
    def __init__(self, directory):
        try:
            self.folder = path = Path(directory)
        except TypeError:
            raise ValueError("Dossier de cache OFL attendu.") from None
        if (not path.is_absolute() or path == path.parent or ".." in path.parts
                or str(path).startswith(("//", "\\\\"))):
            raise ValueError("Dossier local absolu attendu pour le cache OFL.")
        self.manifest = local_files.LocalSetting(path/"manifest.json", 1024)
        try:
            self.original = self.manifest.read()
        except FileNotFoundError:
            if self.manifest.directory is not None:
                raise
            self.original = None
        self.ref = _Reference.parse(self.original) if self.original is not None else None
        self.previous = self.archive(self.ref.slot).read() if self.ref else None
        self.intact = bool(self.ref and self.previous and len(self.previous) == self.ref.size
                           and hashlib.sha256(self.previous).hexdigest() == self.ref.sha256)

    def archive(self, slot):
        file = local_files.LocalSetting(self.folder/f"ofl-{slot}.tgz", ofl.MAX_ARCHIVE)
        file.directory = self.manifest.directory
        return file

    def unchanged(self):
        if (self.manifest.read() != self.original
                or self.ref and self.archive(self.ref.slot).read() != self.previous):
            raise ValueError(_CHANGED)

    def load(self):
        ref = self.ref
        if not ref:
            return None
        if not self.intact:
            raise ValueError(_DAMAGED)
        catalog = ofl.read_archive(self.previous, ref.commit)
        self.unchanged()
        return catalog

    def publish(self, catalog, data, cancelled):
        # Never replace the working slot. If the active archive was truncated,
        # repair that slot itself and keep the previous good download intact.
        slot = self.ref.slot if self.ref else 0
        if self.intact:
            slot = 1-slot
        if self.manifest.directory is None:
            surface_views._create_parent(self.folder)
        with self.manifest._open() as folder, local_files._writer(folder, "ofl.guard"):
            self.unchanged()
            target = self.archive(slot)
            before = target.read()
            if not self.ref and before is not None and before != data:
                # An interrupted first promotion may have left an unreferenced file.
                slot = 1
                target = self.archive(slot)
                before = target.read()
                if before is not None and before != data:
                    raise ValueError("Archives OFL non référencées. Vérifie le dossier du cache.")
            ref = _Reference(slot, catalog.commit, catalog.sha256, len(data))
            _check(cancelled)
            if before != data:
                target.publish(data, before)
            name = target.path.name
            created = (local_files._regular(folder.meta(name))
                       if before is None and self.ref is None else None)
            try:
                if target.read() != data:
                    raise ValueError(_CHANGED)
                _check(cancelled)
                self.manifest.publish(ref.encode(), self.original)
            except (OSError, ValueError):
                # Cancelling a first publication repeatedly must not consume
                # both slots. A completed manifest always takes precedence.
                if created and self.manifest.read() is None and target.read() == data:
                    local_files._discard(folder, name, created)
                raise


def load(directory) -> ofl.Catalog | None:
    """Lecture locale uniquement. Aucune création de fichier ou de dossier."""
    return _Cache(directory).load()


def update(directory, *, enabled=False, cancelled=None) -> ofl.Catalog:
    """Synchrone. L'appelant gère le consentement et la fréquence des demandes."""
    if enabled is not True:
        raise ValueError("Mise à jour Internet de la bibliothèque désactivée.")
    if cancelled is not None and not callable(cancelled):
        raise ValueError("Contrôle d’annulation OFL invalide.")
    _check(cancelled)
    cache = _Cache(directory)
    deadline = time.monotonic()+_TIMEOUT
    commit = _latest(_get(None, deadline, cancelled))
    _check(cancelled)
    if cache.intact and cache.ref.commit == commit:
        catalog = cache.load()
        _check(cancelled)
    else:
        data = _get(commit, deadline, cancelled)
        _check(cancelled)
        catalog = ofl.read_archive(data, commit)
        _check(cancelled)
        cache.publish(catalog, data, cancelled)
    return catalog
