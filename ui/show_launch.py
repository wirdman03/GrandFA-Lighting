"""Ouverture demandée dans Backup. Un moteur rejoint ne reçoit jamais un chargement."""

from dataclasses import dataclass, field
import time

if __package__:
    from . import recovery, show_copy
    from .live_save import observed_revision
else:
    import recovery
    import show_copy
    from live_save import observed_revision


@dataclass(frozen=True, slots=True)
class Opening:
    folder: object
    source: str
    stamp: tuple
    preset: bool = field(default=False, kw_only=True)

    @classmethod
    def choose(cls, folder, index, *, preset=False):
        if type(index) is not int or not 0 <= index < len(show_copy.NAMES):
            raise ValueError("Choisis une sauvegarde disponible.")
        if type(preset) is not bool or (preset and index != 0):
            raise ValueError("Vue d’exercice réservée au journal manuel.")
        name = show_copy.NAMES[index]
        source = next(source for source, (_, filename) in recovery.FILES.items() if name == filename)
        return cls(folder, source, show_copy._identity(folder, name), preset=preset)

    def verify(self):
        name = recovery.FILES[self.source][1]
        if show_copy._identity(self.folder, name) != self.stamp:
            raise ValueError("La sauvegarde a changé depuis la sélection.")
        return self.folder.verify()


class LoadAtStart:
    """Single request on the UI loop. Never repeat an unacknowledged APPLY."""

    def __init__(self, desk, plan):
        self.desk, self.plan, self.proc = desk, plan, desk.proc
        self.phase, self.ticket, self.reason = "", None, ""
        self.tag, self.until = 0, 0.0
        self.started = False
        self.loaded = False
        self.view_stamp = None
        if getattr(plan, "preset", False) is True:
            surface = getattr(desk, "surface", None)
            if surface is not None and surface.active:
                self.view_stamp = surface.screen.views.stamp

    def _failure(self, reason):
        self.phase = ""
        self.reason = reason
        self.desk.note("ERR Backup · " + reason)

    def _session(self):
        d = self.desk
        if d.closing or d.lost or self.proc is None or d.proc is not self.proc or self.proc.poll() is not None:
            raise ValueError("Connexion perdue. Vérifie la conduite avant de reprendre.")
        if d.shared is not True or getattr(self.proc, "resumed", None) is not False:
            raise ValueError("Moteur déjà actif ou non identifié. Son spectacle en mémoire est conservé.")

    def _send(self, phase):
        self._session()
        if self.plan.verify() != self.desk.directory:
            raise ValueError("Dossier différent de celui du pupitre.")
        # Le support a pu tarder à répondre. Ne pas transférer le ticket à un
        # autre moteur ni renouveler son délai pendant la relecture du fichier.
        self._session()
        if getattr(self.desk, "recovery_view", None) is not None:
            raise ValueError("Utilise la comparaison de sauvegardes déjà ouverte.")
        if observed_revision(self.desk, self.proc):
            raise ValueError("Le travail en mémoire a changé. Chargement annulé.")
        now = time.monotonic()
        if phase == "APPLY":
            if self.phase != "CHECK":
                return
            if now >= self.until:
                raise ValueError("Vérification expirée. Aucun chargement demandé.")
        self.phase = phase
        self.tag = next(recovery.TAGS) & recovery.MAX
        self.until = now + recovery.LIFETIME
        argument = f" {self.ticket}" if phase == "APPLY" else ""
        self.desk.dispatch(f"RECOVERY {phase} 0 {self.plan.source}{argument} {self.tag}")

    def start(self):
        if self.started:
            return
        self.started = True
        try:
            self._send("CHECK")
        except (ValueError, RuntimeError, OSError) as exc:
            self._failure(str(exc))

    def tick(self):
        if not self.phase:
            return
        try:
            self._session()
        except (ValueError, RuntimeError, OSError):
            self._failure("Liaison interrompue. Vérifie le spectacle en mémoire.")
            return
        if time.monotonic() >= self.until:
            self._failure("Chargement non confirmé. Vérifie le spectacle en mémoire.")

    def receive(self, message):
        if not self.phase or not message.startswith(("OK RECOVERY ", "ERR RECOVERY ", "OK LOAD RECOVERY ")):
            return
        self.tick()
        if not self.phase:
            return
        fields = message.split()
        load = message.startswith("OK LOAD RECOVERY ")
        start = 3 if load else 2
        if fields[start : start + 1] != [f"#{self.tag}"]:
            return
        if fields[0] == "ERR":
            self._failure("Chargement refusé. Utilise Comparer les sauvegardes.")
            return
        try:
            if (len(message) > 2048 or not message.isascii() or not message.isprintable()
                    or " ".join(fields) != message):
                raise ValueError("Réponse inattendue.")
            if self.phase == "CHECK":
                if load or fields[3:4] != ["CHECK"]:
                    raise ValueError("Accusé de vérification manquant.")
                state, (row,), ticket = recovery.parse_report(fields[4:], self.plan.source)
                if (
                    state.revision != 0
                    or state.autosave
                    or state.counts != recovery.Counts(0, 0, 0)
                    or row.size != self.plan.stamp[2]
                ):
                    raise ValueError("Le moteur ou le fichier a changé. Chargement annulé.")
                self.state, self.row, self.ticket = state, row, ticket
                self._send("APPLY")
            else:
                if not load:
                    raise ValueError("Reçu de chargement inattendu.")
                recovery.parse_receipt(fields[4:], self.row, self.state)
                # Le reçu concerne la mémoire de ce moteur. Une rotation
                # ultérieure du fichier ne retire pas la validité de ce reçu.
                if self.plan.folder.verify() != self.desk.directory:
                    raise ValueError("Le dossier du spectacle a changé.")
                self._session()
                if time.monotonic() >= self.until or observed_revision(self.desk, self.proc) > 1:
                    raise ValueError("Reçu périmé.")
                self.phase, self.loaded = "", True
                self.desk.note("OK Backup · " + recovery.FILES[self.plan.source][0] + " chargée")
        except (ValueError, RuntimeError, OSError) as exc:
            self._failure("Résultat du chargement à vérifier." if self.phase == "APPLY" else str(exc))
            return
        if self.loaded and self.view_stamp is not None:
            # The show receipt stands even if the user has switched screens.
            surface = getattr(self.desk, "surface", None)
            if surface is not None and surface.active:
                surface.screen.plateau_loaded(self.view_stamp)
