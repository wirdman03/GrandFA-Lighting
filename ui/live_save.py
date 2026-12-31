"""Suivi local des reçus de sauvegarde, piloté par la boucle Tk du pupitre."""
from itertools import count
import re
import time
from typing import NamedTuple


MAX = 2**64 - 1
TAGS = count(max(1, time.monotonic_ns()))
RESPONSE_TIMEOUT = 2.0
POLL = 0.5
FOLLOW_LIMIT = 60.0
BUSY = "enregistrement en conduite en cours, vérifier le reçu avant de réessayer"
START_LABEL = "Enregistrer en conduite"
CHECK_LABEL = "Vérifier le dernier enregistrement en conduite"
FAMILY = re.compile(r"(?:OK|ERR)\s+LIVESAVE(?=\s|$)")
HEADER = re.compile(r"(OK|ERR) LIVESAVE #([1-9][0-9]{0,19}) ")
RECEIPT = re.compile(
    r"ticket=([1-9][0-9]{0,19}) state=(IDLE|WRITING|SAVED|FAILED) "
    r"revision=(0|[1-9][0-9]{0,19}) current=(0|[1-9][0-9]{0,19})"
)


class Receipt(NamedTuple):
    ticket: int
    state: str
    revision: int
    current: int


class Request(NamedTuple):
    purpose: str
    tag: int
    sent: float


def observed_revision(desk, process):
    """Minimum déjà établi par le pupitre pour cette seule liaison."""
    feed = getattr(getattr(desk, "readout", None), "feed", None)
    if process is None or getattr(feed, "process", None) is not process:
        return 0
    floor = getattr(feed, "floor", 0)
    return floor if type(floor) is int and 0 <= floor <= MAX else 0


def publish_revision(desk, process, revision, *, refresh=False):
    """Ne partager qu’une révision établie après corrélation de la réponse."""
    feed = getattr(getattr(desk, "readout", None), "feed", None)
    observe = getattr(feed, "observe_revision", None)
    if observe is not None and process is not None and process is getattr(desk, "proc", None):
        observe(process, revision, refresh=refresh)


def before_timeout(start, now, limit):
    # Soustraire les horloges peut arrondir l’échéance au-dessous du
    # délai, ou le dernier instant encore valable au délai lui-même.
    return start <= now < start + limit


def _receipt(body):
    match = RECEIPT.fullmatch(body)
    if not match:
        raise ValueError
    ticket, state, revision, current = match.groups()
    result = Receipt(int(ticket), state, int(revision), int(current))
    if (result.ticket > MAX or not result.revision <= result.current <= MAX
            or state == "IDLE" and result.revision):
        raise ValueError
    return result


class SaveConfirmation(str):
    """A correlated success for this desk, distinct from a manual status read."""

    def __new__(cls, text, revision):
        value = super().__new__(cls, text)
        value.revision = revision
        return value


class LiveSave:
    """Une requête en vol. Seule une prélecture sollicitée autorise START."""

    def __init__(self, desk, menu):
        self.desk, self.menu = desk, menu
        self._proc = getattr(desk, "proc", None)
        self._online = self._proc is not None
        self._pending = self._last = self._since = self._due = None
        self._doubt = getattr(self._proc, "resumed", False) is True
        self._own = False
        self._refused_ticket = None
        self._result = ""
        self._style = None
        menu.add_command(label=START_LABEL, command=self.start)
        self._save_index = menu.index("end")
        menu.add_command(label=CHECK_LABEL, command=self.check)
        self._check_index = menu.index("end")
        self._paint()

    @property
    def uncertain(self):
        return (self._doubt or self._since is not None
                or self._pending is not None and self._pending.purpose in ("prepare", "start"))

    @property
    def surface_phase(self):
        if self._since is not None:
            return "writing"
        if self._pending is not None:
            return "pending"
        return "check" if self._doubt else "ready"

    def _paint(self):
        busy = self._pending is not None or self._since is not None
        if self._since is not None:
            suffix = "écriture en cours…"
        elif self._pending:
            suffix = "démarrage…" if self._pending.purpose == "start" else "vérification…"
        elif self._doubt:
            suffix = "à vérifier"
        else:
            suffix = self._result
        enabled = self._online and not busy
        style = suffix, enabled, self._doubt
        if style != self._style:
            self.menu.entryconfigure(
                self._save_index, label=START_LABEL + (" · " + suffix if suffix else ""),
                state="normal" if enabled and not self._doubt else "disabled")
            self.menu.entryconfigure(self._check_index, state="normal" if enabled else "disabled")
            self._style = style

    def _unknown(self, why):
        self._pending = self._since = self._due = None
        self._doubt = True
        self._own = False
        self._paint()
        if why:
            self.desk.note(f"ERR Enregistrement en conduite · {why}. Vérifier le dernier reçu.")

    def missed_replies(self):
        # The engine may still be writing. Only an explicit read of the
        # receipt can re-enable a second request after a lost response.
        if self._pending is not None or self._since is not None:
            self._unknown("réponses incomplètes, résultat inconnu")

    def interrupted(self):
        waiting = self._pending is not None or self._since is not None
        self._online = False
        self._unknown("liaison interrompue, résultat inconnu" if waiting else None)

    def _session(self, running=None):
        proc = getattr(self.desk, "proc", None)
        if proc is not self._proc:
            if self._proc is not None:
                self.interrupted()
                self._last = self._refused_ticket = None
            if getattr(proc, "resumed", False) is True:
                self._doubt = True
            self._proc = proc
            self._online = proc is not None
        if (getattr(self.desk, "closing", False) or getattr(self.desk, "lost", False)
                or running is False):
            if self._online:
                self.interrupted()
            return False
        if running and proc is not None:
            self._online = True
        self._paint()
        return self._online

    def _connected(self):
        if not self._session():
            return False
        poll = getattr(self._proc, "poll", None)
        try:
            stopped = poll is not None and poll() is not None
        except (OSError, ValueError):
            stopped = True
        if stopped:
            self.interrupted()
            return False
        if self._proc is not getattr(self.desk, "proc", None):
            self._session()
            return False
        return self._session()

    def _send(self, purpose, preview=None):
        if not self._connected() or self._pending or self._doubt and purpose not in ("check", "follow"):
            return
        now = time.monotonic()
        if preview and (not before_timeout(preview.sent, now, RESPONSE_TIMEOUT)
                        or self._last.current < observed_revision(self.desk, self._proc)):
            self._unknown("prélecture périmée")
            return
        if not self._fresh(now):
            return
        tag = next(TAGS)
        if not 0 < tag <= MAX:
            self._unknown("numéros de demande épuisés")
            return
        command = f"LIVESAVE 1 STATUS {tag}"
        if purpose == "start":
            command = f"LIVESAVE 1 START {tag} {self._last.ticket} {self._last.current}"
        request = self._pending = Request(purpose, tag, now)
        self._paint()
        try:
            result = self.desk.dispatch(command)
        except (OSError, ValueError):
            result = False
        if result is False and self._pending is request:
            self.interrupted()

    def start(self):
        if self._since is None:
            self._send("prepare")

    def check(self):
        if self._since is None:
            self._send("check")

    def _fresh(self, now):
        if (self._since is not None and not before_timeout(self._since, now, FOLLOW_LIMIT)
                or self._pending and not before_timeout(self._pending.sent, now, RESPONSE_TIMEOUT)):
            self._unknown("délai de vérification dépassé")
            return False
        return True

    def tick(self, running):
        if not self._session(running):
            return
        now = time.monotonic()
        if self._fresh(now) and self._pending is None and self._due is not None and now >= self._due:
            self._send("follow")

    def _consistent(self, purpose, received):
        last = self._last
        if last is None:
            return purpose in ("prepare", "check")
        if received.current < last.current or received.ticket == self._refused_ticket:
            return False
        if purpose == "start":
            return (received.ticket != last.ticket and received.state == "WRITING"
                    and received.revision == last.current)
        if received.ticket != last.ticket:
            # Un autre START ne peut capturer une révision antérieure
            # à la dernière lecture du même moteur, même après LOAD.
            return (purpose != "follow" and received.state != "IDLE"
                    and received.revision >= last.current)
        return (received.revision == last.revision and
                (received.state == last.state or last.state == "WRITING"
                 and received.state in ("SAVED", "FAILED")))

    def receive(self, msg):
        # Une reconnexion peut précéder tick(), dès le premier message ordinaire.
        if self._proc is not getattr(self.desk, "proc", None):
            self._session()
        if not FAMILY.match(msg):
            return False
        if self._pending is None or not self._connected():
            return True
        request = self._pending
        now = time.monotonic()
        if not self._fresh(now):
            return True
        header = HEADER.match(msg)
        if not header or int(header[2]) > MAX:
            self._unknown("identifiant de reçu invalide")
            return True
        if int(header[2]) != request.tag:
            return True
        body = msg[header.end():] if len(msg) <= 512 else ""
        if header[1] == "ERR":
            if not body or not body.isprintable() or body != body.strip():
                self._unknown("réponse de refus illisible")
            elif request.purpose == "start" and body == BUSY:
                # Un autre START a remplacé le ticket de notre prélecture.
                # Son écriture peut encore être interrompue par un arrêt.
                self._refused_ticket = self._last.ticket
                self._unknown("démarrage refusé, une autre écriture est en cours")
            elif request.purpose == "follow" or self._doubt:
                self._unknown(body)
            else:
                self._pending = None
                self._result = "échec"
                self._paint()
                self.desk.note(f"ERR Enregistrement en conduite · {body}")
            return True
        try:
            received = _receipt(body)
        except ValueError:
            self._unknown("reçu invalide")
            return True
        # La copie peut refléter une ancienne révision. Seule la révision
        # courante du reçu doit suivre les observations du pupitre.
        if received.current < observed_revision(self.desk, self._proc):
            self._unknown("reçu antérieur à la révision connue")
            return True
        if not self._consistent(request.purpose, received):
            self._unknown("le reçu ne correspond plus à l’opération suivie")
            return True
        self._accept(request, received, now)
        return True

    def _accept(self, request, receipt, now):
        purpose = request.purpose
        self._pending = None
        # Une écriture terminée peut changer le principal à révision égale.
        # Le reçu décrit une opération, pas l’état actuel des fichiers.
        terminal = receipt.state in ("SAVED", "FAILED") and receipt != self._last
        publish_revision(self.desk, self._proc, receipt.current, refresh=terminal)
        self._last = receipt
        if purpose == "prepare" and receipt.state != "WRITING":
            self._send("start", request)
            return
        # A check may first observe WRITING. Keep the uncertainty warning
        # until a terminal report arrives, even after several more polls.
        if receipt.state == "WRITING":
            self._due = now + POLL
            if self._since is None:
                self._since = now
                self._own = purpose == "start"
                action = "lancé" if self._own else "déjà en cours sur le moteur"
                self.desk.note(f"OK Enregistrement en conduite {action} · révision {receipt.revision}.")
            self._paint()
            return
        self._since = self._due = None
        previous = self._doubt
        self._doubt = False
        confirmed = (self._own and not previous and self._refused_ticket is None
                     and receipt.state == "SAVED" and receipt.current == receipt.revision)
        title = "Enregistrement en conduite" if self._own else "Dernier reçu du moteur"
        self._own = False
        if receipt.state == "FAILED":
            self._result = "échec"
            note = (f"ERR {title} · échec à la révision {receipt.revision}. "
                    "Le disque peut avoir changé. Vérifier le journal principal et sa copie précédente.")
        elif receipt.state == "IDLE":
            self._result = ""
            note = "OK Aucun enregistrement en conduite sur ce moteur."
        else:
            self._result = ""
            note = f"OK {title} · révision {receipt.revision} enregistrée."
            if receipt.revision < receipt.current:
                self._result = "révision plus récente"
                note += (f" Révision actuelle {receipt.current}."
                         " Des modifications plus récentes peuvent rester à enregistrer.")
        if self._refused_ticket is not None:
            self._refused_ticket = None
            note += " Le démarrage demandé ici a été refusé."
        elif previous:
            note += " Une demande interrompue ne peut pas être confirmée par ce seul relevé."
        self._paint()
        self.desk.note(SaveConfirmation(note, receipt.revision) if confirmed else note)
        if confirmed and (index := getattr(self.desk, "recent_saves", None)):
            index.saved(self.desk, self._proc)
