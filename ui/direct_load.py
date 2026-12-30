"""Chargements directs. Un examen en vol, une confirmation, jamais de renvoi."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import messagebox
from typing import NamedTuple

if __package__:
    from .gridview import edited
    from .live_save import before_timeout, observed_revision
    from .startup import Directory, MAX_JOURNAL, plain
else:
    from gridview import edited
    from live_save import before_timeout, observed_revision
    from startup import Directory, MAX_JOURNAL, plain


SOURCE = {"LOAD": "show.journal", "RECOVER": "show.journal.bak", "RESTORE": "show.journal.bak",
          "RESUME": "autosave.journal", "STANDBY": "standby.journal"}
PRIVATE = ("FILECHECK", "FILEAPPLY")
MAX = 2**64 - 1
TAGS = count(max(1, time.monotonic_ns()))
LIFETIME = 120
CHECK = re.compile(
    r"OK FILECHECK #([1-9][0-9]{0,19}) (LOAD|RECOVER|RESTORE|RESUME|STANDBY) "
    r"revision=(0|[1-9][0-9]{0,19}) autosave=(on|off) ticket=([1-9][0-9]{0,19}) bytes=([1-9][0-9]{0,8})")
ERROR = re.compile(r"ERR (FILECHECK|FILEAPPLY) #([1-9][0-9]{0,19}) (\S[^\r\n]*)")
CHANGED = "Chargement annulé. Vérifier la sauvegarde et rouvrir le dossier s’il a changé."
EDIT = "Travail modifié pendant la vérification. Contrôler le spectacle et recommencer."


class Answer(NamedTuple):
    revision: int
    auto: str
    ticket: int
    size: int


@dataclass
class Review:
    verb: str
    tag: int
    process: object
    stamps: tuple
    floor: int
    sent: float
    answer: Answer | None = None
    remaining: int = 0
    approved: bool = False
    applied_at: float | None = None


def private(line):
    """Les réponses privées, même incomplètes, ne doivent jamais arriver au journal."""
    return "FILE" in line[:32] and line[:64].split()[1:2] in (["FILECHECK"], ["FILEAPPLY"])


def files(directory, folder, verb):
    """Ne relever que les métadonnées des fichiers visés par cette confirmation."""
    if folder is None or Directory.inspect(directory.absolute()) != folder:
        raise ValueError

    def stamp(name):
        try:
            meta = (folder.path / name).lstat()
        except FileNotFoundError:
            return None
        if not plain(meta):
            raise ValueError
        return meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns

    source = stamp(SOURCE[verb])
    if source is None or not 1 <= source[2] <= MAX_JOURNAL:
        raise ValueError
    # RESTORE préserve puis remplace le fichier actuel, même vide ou endommagé.
    target = stamp("show.journal") if verb == "RESTORE" else None
    folder.verify()
    return source, target


def revision(desk, process):
    floor = observed_revision(desk, process)
    # Une feuille d’un autre écran peut précéder le bandeau DESKVIEW.
    if desk.surface is not None:
        for view in (desk.surface, *desk.surface.displays.extra.values()):
            if view.active and view.process is process and view.data is not None:
                floor = max(floor, view.data.revision)
    return floor


class DirectLoad:
    def __init__(self, desk):
        self.desk = desk
        self.pending = self.idle = self.session = None
        self.tickets = set()
        # Le moteur peut garder son dossier même si son nom est réutilisé.
        try:
            self.folder = Directory.inspect(desk.directory.absolute())
        except (OSError, ValueError, RuntimeError):
            self.folder = None

    def clear(self):
        self.pending = None
        if self.idle is not None:
            try:
                self.desk.root.after_cancel(self.idle)
            except tk.TclError:
                pass
            self.idle = None

    def withdraw(self):
        if self.pending and self.pending.applied_at is None:
            self.clear()

    def fail(self, why):
        self.clear()
        if not self.desk.closing:
            self.desk.note("ERR " + why)

    def interrupted(self, why):
        if self.pending.applied_at is not None:
            why += " Résultat du chargement inconnu. Vérifier la conduite avant toute nouvelle action."
        self.fail(why)

    def start(self, verb):
        d = self.desk
        self.tick()
        if self.pending or d.confirming:
            d.note("ERR Chargement déjà en cours. Attendre sa réponse.")
            return
        process = getattr(d, "proc", None)
        if process is None or process.poll() is not None or d.lost or d.closing:
            d.note("ERR Moteur indisponible. Aucun chargement demandé.")
            return
        if process is not self.session:
            self.session = process
            self.tickets.clear()
        try:
            stamps = files(d.directory, self.folder, verb)
        except (OSError, ValueError, RuntimeError):
            self.fail(CHANGED)
            return
        tag = next(TAGS)
        if not 0 < tag <= MAX:
            self.fail("Numéros de vérification épuisés. Rouvrir le pupitre.")
            return
        self.pending = r = Review(verb, tag, process, stamps, revision(d, process), time.monotonic())
        if self.valid(r):
            self._write(r, f"FILECHECK {verb} {tag}", f"Vérification de {SOURCE[verb]}…")

    def _write(self, r, command, notice):
        # Canal interne. La ligne de commande n’autorise aucun de ces deux verbes.
        try:
            r.process.stdin.write(command + "\n")
            r.process.stdin.flush()
        except (OSError, ValueError):
            self.interrupted("Liaison interrompue.")
            return
        self.desk.note(notice)

    def observe(self, line=""):
        r = self.pending
        if r is None or r.applied_at is not None:
            return
        if line.startswith(("ERR commande appliquée ", "OK AUTOSAVE ")) or edited(line[:128].split()):
            self.fail(EDIT)
            return
        # Ne jamais diminuer cette borne si une page admise disparaît ensuite.
        r.floor = max(r.floor, revision(self.desk, r.process))
        if r.answer and r.answer.revision < r.floor:
            self.fail(EDIT)

    def valid(self, r, *, disk=False):
        if self.pending is not r:
            return False
        d = self.desk
        if d.closing or d.lost or d.proc is not r.process:
            self.interrupted("Liaison interrompue.")
            return False
        if d.monitor.lost_replies() or d._reply_gap and d._reply_gap[0] is d.monitor:
            self.interrupted("Réponses du moteur incomplètes.")
            return False
        if disk:
            try:
                if files(d.directory, self.folder, r.verb) != r.stamps:
                    raise ValueError
            except (OSError, ValueError, RuntimeError):
                self.fail(CHANGED)
                return False
        start = r.sent if r.applied_at is None else r.applied_at
        if r.process.poll() is not None or d.closing or d.lost or d.proc is not r.process:
            self.interrupted("Liaison interrompue.")
        elif not before_timeout(start, time.monotonic(), LIFETIME):
            self.interrupted("Délai de chargement dépassé.")
        else:
            self.observe()
        return self.pending is r

    def tick(self):
        if self.pending:
            self.valid(self.pending)

    def receive(self, line):
        r = self.pending
        if r and r.remaining:
            r.remaining -= 1
        if not private(line):
            # Ces deux retours historiques restent partagés avec toutes les vues.
            # Ils libèrent la demande sans créer de reçu nominatif supplémentaire.
            if r and r.applied_at is not None:
                rev = r.answer.revision + 1
                if (line == f"OK {r.verb} lecture arrêtée revision={rev}"
                        or line.startswith(f"ERR commande appliquée revision={rev} mais AUTOSAVE suspendu : ")):
                    self.clear()
            return False
        if not r:
            return True
        fields = line[:96].split()
        if (len(fields) > 2 and fields[2] != f"#{r.tag}"
                and re.fullmatch(r"#[1-9][0-9]{0,19}", fields[2])):
            return True
        if not self.valid(r):
            return True
        phase = "FILECHECK" if r.applied_at is None else "FILEAPPLY"
        if fields[1] != phase:
            if r.applied_at is None:
                self.fail("Réponse reçue avant toute demande de chargement. Relire la sauvegarde.")
            return True
        error = ERROR.fullmatch(line)
        if (error and error[2] == str(r.tag) and error[3].isprintable()
                and "ticket=" not in error[3] and not any(word in error[3] for word in PRIVATE)):
            self.fail(f"{SOURCE[r.verb]} · {error[3]}")
            return True
        check = CHECK.fullmatch(line)
        if not check or check[1] != str(r.tag) or check[2] != r.verb:
            self.interrupted("Réponse de chargement invalide.")
            return True
        answer = Answer(int(check[3]), check[4], int(check[5]), int(check[6]))
        if r.answer == answer:
            return True
        if (r.answer or answer.revision >= MAX or answer.ticket > MAX
                or answer.ticket in self.tickets or answer.size != r.stamps[0][2]):
            self.fail("Vérification incohérente. Relire la sauvegarde.")
            return True
        self.tickets.add(answer.ticket)
        r.answer = answer
        # Desk.refresh dépile 50 lignes au plus par tour. Attendre les réponses
        # déjà en file sans attendre le silence des lectures périodiques.
        r.remaining = len(self.desk.monitor.messages)
        self.observe()
        return True

    def ready(self):
        """Appelé après avoir programmé le tour suivant, même pendant une boîte."""
        r = self.pending
        if (not r or not r.answer or r.remaining or r.applied_at is not None
                or self.desk.confirming or self.idle is not None):
            return
        if r.approved:
            self._apply(r)
        else:
            self.idle = self.desk.root.after_idle(self._confirm, r)

    def _confirm(self, r):
        if self.pending is not r or not r.answer or r.approved or r.remaining:
            return
        self.idle = None
        if not self.valid(r, disk=True):
            return
        d, answer = self.desk, r.answer
        if d.confirming:
            self.fail("Autre confirmation en cours. Reprendre la vérification.")
            return
        auto = "active" if answer.auto == "on" else "inactive"
        question = ("Remplacer show.journal sur disque et le travail en cours par cette copie précédente ?"
                    if r.verb == "RESTORE" else
                    "Remplacer le travail en cours par la sauvegarde demandée ?")
        text = (f"{SOURCE[r.verb]} · {answer.size} octets vérifiés\n"
                f"Travail actuel · rév. {answer.revision} · sauvegarde automatique {auto}\n\n"
                f"{question}\nEn cas de réussite, les lectures s’arrêteront et les niveaux pourront changer.")
        d.confirming = True
        try:
            approved = messagebox.askyesno("Charger", text, parent=d.root, default="no", icon="warning")
        except tk.TclError:
            approved = False
        finally:
            d.confirming = False
        if self.pending is not r:
            return
        if not approved or d.closing:
            self.clear()
            return
        r.approved = True
        r.remaining = len(d.monitor.messages)
        self.ready()

    def _apply(self, r):
        if not r.approved or r.remaining or r.applied_at is not None or not self.valid(r, disk=True):
            return
        now = time.monotonic()
        if not before_timeout(r.sent, now, LIFETIME):
            self.fail("Vérification expirée. Recommencer le chargement.")
            return
        r.applied_at = now
        self._write(r, f"FILEAPPLY {r.verb} {r.answer.revision} {r.answer.ticket} {r.tag}",
                   f"Chargement demandé · {SOURCE[r.verb]}")
