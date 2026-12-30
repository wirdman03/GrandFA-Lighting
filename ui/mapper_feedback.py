"""Comparer une cue à une lecture OSCQuery explicite. Aucune émission OSC ni admission."""
from dataclasses import dataclass, field, replace
from queue import Empty, Queue
import threading
import time
from types import MappingProxyType

if __package__:
    from . import mapper_bindings as maps
    from . import query_catalog as catalog
else:
    import mapper_bindings as maps
    import query_catalog as catalog


LABELS = MappingProxyType({
    "MATCH": "Concordante",
    "DIFFERENT": "Différente",
    "MISSING": "Chemin absent",
    "UNREADABLE": "Non lisible",
    "CHANGED": "Contrat modifié",
    "HOST": "Hôte incohérent",
    "IMPULSE": "Impulsion non vérifiable",
})
TIMEOUT = 2.0
DEADLINE = 3.0
WATCH_SECONDS = 60.
INTERVAL = 2.
HISTORY = 8
_WORKER = threading.BoundedSemaphore(1)


def _clock(now=None):
    return maps._timestamp(time.monotonic() if now is None else now)


def _key(entry):
    """Métadonnées Q1 de la ligne, sans sa description ni son ancienne VALUE."""
    if entry is None:
        return None
    if not isinstance(entry, catalog.Entry):
        raise ValueError("Entrée de catalogue invalide.")
    choices = None if entry.values is None else frozenset(entry.values)
    return (entry.path, maps._semantic(entry.kind), entry.access, entry.minimum, entry.maximum,
            choices, entry.unit, entry.extended_type, entry.critical, entry.reason, entry.clipmode,
            tuple(_key(a) for a in entry.arguments))


def _keys(rows, source):
    # Plusieurs index peuvent viser la même méthode, jusqu’à 1 024 choix
    # par méthode. Une seule copie des métadonnées par chemin suffit.
    keys = {path: _key(source.entries.get(path)) for path in {row.path for row in rows}}
    return tuple(keys[row.path] for row in rows)


def _host(host):
    if (not isinstance(host, catalog.Host) or host.verified is not True or host.reason
            or type(host.name) is not str or not host.name.strip() or not host.name.isprintable()
            or len(host.name) > 256 or host.transport != "UDP" or host.ip != host.osc_ip
            or catalog._ip(host.ip) != host.ip or ":" in host.ip):
        raise ValueError("Identité OSCQuery IPv4 et UDP confirmée requise.")
    catalog._port(host.port)
    catalog._port(host.osc_port)
    return host


@dataclass(frozen=True, slots=True)
class Request:
    snapshot: maps.Snapshot = field(repr=False)
    context: maps.Context = field(repr=False)
    state: str
    started: float
    _keys: tuple = field(repr=False)
    _source: catalog.Catalog = field(repr=False, compare=False)

    def __post_init__(self):
        if (not isinstance(self.snapshot, maps.Snapshot) or not self.snapshot.exists
                or not 1 <= len(self.snapshot.rows) <= maps.LIMIT):
            raise ValueError("Ouvrir une cue contenant de 1 à 32 paramètres.")
        if (not isinstance(self.context, maps.Context) or self.state not in ("READY", "ARMED")
                or type(self._keys) is not tuple or len(self._keys) != len(self.snapshot.rows)):
            raise ValueError("Contexte de lecture incomplet.")
        _host(self.context.host)
        if not 0 <= maps._timestamp(self.started) - self.context.read_at < maps.LIFETIME:
            raise ValueError("Identité expirée. Relire et confirmer la cible.")


def request(snapshot, source, status, bound, authorized_generation, read_at, *, now=None):
    """Figer le geste de lecture sur la cible confirmée. Aucun effet réseau."""
    started = _clock(now)
    if not isinstance(source, catalog.Catalog) or getattr(bound, "mode", None) != "OSCQuery":
        raise ValueError("Choisir une destination confirmée depuis le catalogue OSCQuery.")
    host = _host(source.host)
    state = getattr(status, "state", None)
    generation = maps._integer(authorized_generation, "Génération confirmée", 1)
    if (state not in ("READY", "ARMED") or _host(getattr(bound, "host", None)) != host
            or maps._integer(getattr(status, "generation", None), "Génération", 1) != generation):
        raise ValueError("La cible OSCQuery confirmée a changé.")
    for target in (status, bound):
        if (getattr(target, "ip", None) != host.osc_ip
                or catalog._port(getattr(target, "port", None)) != host.osc_port):
            raise ValueError("La destination ne correspond plus à l’identité OSCQuery.")
    context = maps.Context(host, generation, read_at)
    rows = maps._rows(snapshot).values()
    return Request(snapshot, context, state, started, _keys(rows, source), source)


@dataclass(frozen=True, slots=True)
class Observation:
    binding: maps.Binding = field(repr=False)
    state: str
    observed: bool | int | float | str | tuple[float, ...] | None = field(default=None, repr=False)
    reason: str = ""


@dataclass(frozen=True, slots=True)
class Report:
    request: Request
    finished: float
    rows: tuple[Observation, ...]
    disrupted: bool = False
    added_paths: frozenset[str] = field(default=frozenset(), repr=False)

    def age(self, now=None):
        """Âge conservateur de l’observation en secondes depuis le geste de lecture."""
        stamp = _clock(now)
        if stamp < self.finished:
            raise ValueError("Horloge antérieure au relevé.")
        return stamp - self.request.started

    def matches(self, snapshot, source, status, bound, authorized_generation, read_at, *, now=None):
        """Écarter un résultat rattaché à un autre écran, contrat ou spectacle."""
        try:
            current = request(snapshot, source, status, bound, authorized_generation, read_at, now=now)
            return (current.started >= self.finished
                    and replace(current, started=self.request.started) == self.request)
        except ValueError:
            return False


def _observe(row, key, new_key, fresh, host):
    if row.token != "-" and maps._endpoint(row.token) != (host.osc_ip, host.osc_port):
        return Observation(row, "HOST", reason="La ligne désigne une autre destination UDP.")
    entry = fresh.entries.get(row.path)
    if entry is None:
        return Observation(row, "MISSING", reason="Chemin absent du catalogue relu.")
    if entry.path != row.path or new_key != key:
        return Observation(row, "CHANGED", reason="Méthode différente du catalogue de départ.")
    resolution = maps.resolve(row, fresh)
    if not resolution.compatible:
        return Observation(row, "CHANGED", reason=resolution.reason)
    if row.kind == "IMP":
        return Observation(row, "IMPULSE", reason="Une impulsion ne fournit aucun état comparable.")
    if not entry.access & 1:
        return Observation(row, "UNREADABLE", reason="Aucun droit de lecture annoncé.")
    if entry.current is None:
        return Observation(row, "UNREADABLE", reason="Valeur absente ou illisible.")
    try:
        # Comparer la valeur OSC sur le fil. Un serveur peut imprimer le
        # même float32 que celui du paquet avec un autre nombre de décimales.
        if entry.kind in catalog.FLOAT_METHODS:
            value = catalog.validate(entry, entry.current)
        else:
            value = catalog.validate(entry, catalog._scalar(entry.kind, entry.current))
    except ValueError:
        return Observation(row, "UNREADABLE", reason="Valeur hors du type ou des limites annoncées.")
    wanted = row.value
    same = type(value) is type(wanted) and value == wanted
    return Observation(row, "MATCH" if same else "DIFFERENT", value)


def _timely(req, stamp):
    if not isinstance(req, Request):
        raise ValueError("Demande de relecture requise.")
    if not 0 <= stamp - req.started < DEADLINE:
        raise ValueError("Délai de relecture dépassé ou horloge incohérente.")
    if not 0 <= stamp - req.context.read_at < maps.LIFETIME:
        raise ValueError("Identité expirée pendant la relecture.")


def compare(req, fresh_catalog, *, now=None):
    """Comparer un relevé fourni, sans requête, adoption du catalogue ni commande."""
    checked = _clock(now)
    _timely(req, checked)
    if not isinstance(fresh_catalog, catalog.Catalog):
        raise ValueError("Catalogue OSCQuery attendu.")
    host = req.context.host
    rows = req.snapshot.rows
    # Un hôte différent ou non identifié ne fournit aucune valeur affichable.
    try:
        same_host = _host(fresh_catalog.host) == host
    except ValueError:
        same_host = False
    if same_host:
        keys = _keys(rows, fresh_catalog)
        results = tuple(_observe(row, key, new_key, fresh_catalog, host)
                        for row, key, new_key in zip(rows, req._keys, keys, strict=True))
    else:
        results = tuple(Observation(row, "HOST", reason="Identité absente ou cible modifiée.")
                        for row in rows)
    # A trigger or another cue may target a method outside this snapshot.
    # Compare all old write contracts on the HTTP worker, never inside Tk.
    disrupted = not same_host
    added = frozenset()
    if same_host:
        diff = catalog.compare(req._source, fresh_catalog)
        disrupted = any(item.writable and diff.changes[path]
                        for path, item in req._source.entries.items())
        # Une méthode ajoutée ne rompt aucun contrat existant, mais peut
        # contredire l’absence exigée pour une correction de chemin.
        if not disrupted:
            added = frozenset(fresh_catalog.entries.keys() - req._source.entries.keys())
    finished = _clock(now)
    if finished < checked:
        raise ValueError("Horloge incohérente pendant la comparaison.")
    _timely(req, finished)
    return Report(req, finished, results, disrupted, added)


@dataclass(frozen=True, slots=True)
class Change:
    """Indices uniquement. Le relevé zéro est la référence déjà affichée."""
    number: int
    seconds: float
    gaps: tuple[int, ...]
    returns: tuple[int, ...]


def differences(report):
    """Refuser de suivre une cue dont la comparaison n'est pas fiable."""
    if (not isinstance(report, Report) or not isinstance(report.request, Request)
            or not isinstance(report.rows, tuple)
            or len(report.rows) != len(report.request.snapshot.rows)):
        raise ValueError("Relevé incomplet.")
    _timely(report.request, maps._timestamp(report.finished))
    gaps = []
    observed = {}
    for row, binding in zip(report.rows, report.request.snapshot.rows, strict=True):
        if not isinstance(row, Observation) or row.binding != binding:
            raise ValueError("Lignes modifiées depuis le début du relevé.")
        if row.state == "IMPULSE" and binding.kind == "IMP" and row.observed is None:
            continue
        if row.state not in ("MATCH", "DIFFERENT"):
            reason = LABELS.get(row.state, "État inconnu")
            raise ValueError(f"Ligne {binding.index} · {reason}. Suivi indisponible.")
        want = binding.value
        if (want is None or type(want) is not type(row.observed)
                or (want == row.observed) != (row.state == "MATCH")):
            raise ValueError(f"Ligne {binding.index} · Valeur de comparaison incohérente.")
        # Un seul VALUE par méthode dans cette réponse, même lorsque les
        # valeurs attendues de plusieurs lignes de la cue sont distinctes.
        if binding.kind in maps.VECTORS:
            if len(row.observed) != len(want) or any(type(v) is not float for v in row.observed):
                raise ValueError("Observation multi-arguments incorrecte.")
            value = tuple(catalog._scalar("f", v) for v in row.observed)
        else:
            value = catalog._scalar(maps.KINDS[binding.kind], row.observed)
        reading = type(value), value
        if value != row.observed or observed.setdefault(binding.path, reading) != reading:
            raise ValueError(f"Ligne {binding.index} · Valeur OSC incohérente.")
        if row.state == "DIFFERENT":
            gaps.append(binding.index)
    if report.disrupted:
        raise ValueError("Contrat du catalogue modifié. Suivi interrompu, vérifier la passerelle.")
    if not observed:
        raise ValueError("Le suivi exige au moins une valeur lisible, hors impulsions.")
    return tuple(gaps)


@dataclass(frozen=True, slots=True)
class Watch:
    """État d'une observation bornée. Aucun appel réseau ni réveil automatique."""
    request: Request = field(repr=False)
    started: float
    next_read: float
    samples: int = 0
    gaps: tuple[int, ...] = ()
    history: tuple[Change, ...] = ()
    first_gap: tuple[int, float] | None = None
    first_return: tuple[int, float] | None = None

    @property
    def deadline(self):
        return self.started + WATCH_SECONDS

    @property
    def cutoff(self):
        return min(self.deadline, self.request.context.read_at + maps.LIFETIME)

    @classmethod
    def begin(cls, report, *, now=None):
        stamp = _clock(now)
        gaps = differences(report)
        report.age(stamp)
        result = cls(report.request, stamp, max(stamp, report.finished + INTERVAL))
        if stamp >= result.cutoff:
            raise ValueError("Confirmation du serveur expirée.")
        return result._changed(gaps, 0.)

    def _changed(self, gaps, seconds):
        entered = tuple(i for i in gaps if i not in self.gaps)
        back = tuple(i for i in self.gaps if i not in gaps)
        if not entered and not back:
            return self
        event = Change(self.samples, seconds, entered, back)
        return replace(self, gaps=gaps, history=(*self.history, event)[-HISTORY:],
                       first_gap=self.first_gap or ((entered[0], seconds) if entered else None),
                       first_return=self.first_return or ((back[0], seconds) if back else None))

    def record(self, report, *, now=None):
        stamp = _clock(now)
        gaps = differences(report)
        req = report.request
        _timely(req, stamp)
        report.age(stamp)
        if (not self.next_read <= req.started <= stamp < self.cutoff
                or replace(req, started=self.request.started) != self.request):
            raise ValueError("Délai, cue, contrat ou destination modifiés pendant le suivi.")
        # Laisser deux secondes entières après la fin du travail précédent,
        # même si sa remise au pupitre a été retardée.
        result = replace(self, samples=self.samples+1, next_read=report.finished + INTERVAL)
        return result._changed(gaps, report.finished - self.started)


def _release(gate):
    if gate is not None:
        gate.release()
    _WORKER.release()


def _read(req, cancelled, result, gate, until):
    """Hors Tk. La file privée reçoit au plus un résultat, jamais le catalogue."""
    try:
        if cancelled.is_set():
            return
        now = _clock()
        _timely(req, now)
        host = req.context.host
        deadline = min(req.started + DEADLINE, req.context.read_at + maps.LIFETIME)
        if until is not None:
            deadline = min(deadline, until)
        if now >= deadline:
            raise ValueError("Délai du suivi dépassé.")

        def stop():
            return cancelled.is_set() or not req.started <= _clock() < deadline

        # Dès la toute première demande, vérifier l’annulation avant
        # chacun des GET, y compris entre la racine et HOST_INFO.
        fresh = catalog.fetch(host.ip, host.port, timeout=min(TIMEOUT, deadline-now), cancelled=stop)
        if cancelled.is_set():
            return
        outcome = compare(req, fresh)
    except ValueError as exc:
        outcome = str(exc)[:220] or "Lecture OSCQuery impossible."
    except Exception:
        outcome = "Lecture OSCQuery interrompue."
    finally:
        _release(gate)
    if not cancelled.is_set():
        result.put_nowait(outcome)


class Job:
    """Un seul consommateur. Chaque demande se termine sans nouvelle tentative."""

    def __init__(self, req, until=None):
        self._request = req
        self._until = until
        self._cancelled = threading.Event()
        self._result = Queue(maxsize=1)
        self.cancelled_paths = frozenset()

    @property
    def request(self):
        return self._request

    def cancel(self):
        """Abandonner les valeurs. Signaler seulement une alerte déjà remise par ce lecteur."""
        if self._cancelled.is_set():
            return False
        self._cancelled.set()
        try:
            outcome = self._result.get_nowait()
        except Empty:
            return False
        if isinstance(outcome, Report) and outcome.request is self.request:
            self.cancelled_paths = outcome.added_paths
            return outcome.disrupted
        return isinstance(outcome, str)

    def poll(self):
        """Renvoyer une fois un Report, lever ValueError une fois ou renvoyer None."""
        if self._cancelled.is_set():
            return None
        try:
            now = _clock()
            _timely(self.request, now)
            if self._until is not None and now >= self._until:
                raise ValueError("Délai du suivi dépassé.")
            outcome = self._result.get_nowait()
        except Empty:
            return None
        except ValueError:
            self.cancel()
            raise
        self.cancel()
        if isinstance(outcome, str):
            raise ValueError(outcome)
        stamp = _clock()
        _timely(self.request, stamp)
        if self._until is not None and stamp >= self._until:
            raise ValueError("Délai du suivi dépassé.")
        outcome.age(stamp)
        return outcome


def start(req, *, gate=None, until=None):
    """Lancer une seule relecture, éventuellement sous le verrou du lecteur de catalogue."""
    now = _clock()
    _timely(req, now)
    if until is not None:
        until = min(_clock(until), req.started + DEADLINE, req.context.read_at + maps.LIFETIME)
        if now >= until:
            raise ValueError("Délai du suivi dépassé.")
    job = Job(req, until)
    if not _WORKER.acquire(blocking=False):
        raise ValueError("Une relecture de paramètres se termine déjà.")
    try:
        if gate is not None and not gate.acquire(blocking=False):
            raise ValueError("Une lecture OSCQuery est déjà en cours.")
    except Exception:
        _WORKER.release()
        raise
    try:
        threading.Thread(target=_read, args=(req, job._cancelled, job._result, gate, until),
                         daemon=True, name="OSCQuery-feedback").start()
    except Exception as exc:
        _release(gate)
        raise ValueError("Impossible de lancer la relecture OSCQuery.") from exc
    return job
