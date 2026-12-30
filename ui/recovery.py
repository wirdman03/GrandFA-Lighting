"""Inspection des sauvegardes. Seul le moteur peut vérifier et remplacer le spectacle."""
from itertools import count
import math
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from .gridview import BG, PANEL, DIM, ERROR, GOLD, INK, LIVE, desktop_metrics, edited
    from .history import decimal, decode_name
    from .live_save import before_timeout, observed_revision
else:
    from gridview import BG, PANEL, DIM, ERROR, GOLD, INK, LIVE, desktop_metrics, edited
    from history import decimal, decode_name
    from live_save import before_timeout, observed_revision


MAX = 2**64 - 1
MAX_STEPS = 100_000
MAX_BYTES = 128 * 1024 * 1024
TAGS = count(time.monotonic_ns())
TIMEOUT = 30
LIFETIME = 120
FILES = {
    "SHOW": ("Manuelle", "show.journal"),
    "SHOW_BAK": ("Manuelle précédente", "show.journal.bak"),
    "AUTO": ("Automatique", "autosave.journal"),
    "AUTO_BAK": ("Auto. précédente", "autosave.journal.bak"),
    "STANDBY": ("Secours", "standby.journal"),
    "STANDBY_BAK": ("Secours précédent", "standby.journal.bak"),
}
ISSUES = {
    "MISSING": ("Absente", "Aucun journal à cet emplacement."),
    "UNREADABLE": ("Inaccessible", "Le moteur ne peut pas lire ce fichier en sécurité."),
    "LIMIT": ("Hors limites", "La taille ou le nombre d’opérations dépasse les limites du diagnostic."),
    "UTF8": ("Texte illisible", "Ce fichier ne contient pas du texte UTF-8 valide."),
    "UNSUPPORTED": ("Incompatible", "La version du journal est inconnue du moteur."),
    "CHECKSUM": ("CRC incorrect", "Le contrôle d’intégrité a échoué. Conserver l’original et examiner une autre copie."),
    "INVALID": ("Invalide", "L’enveloppe ou la reconstitution du spectacle a échoué."),
}
RELATION = {"SAME": "Identique", "LONGER": "Prolonge", "SHORTER": "Plus court", "DIVERGED": "Diverge"}
FORMAT = {("1", "NONE"): "v1 sans CRC", ("2", "PASS"): "v2 CRC valide",
          ("2", "BAD"): "v2 CRC refusé", ("2", "-"): "v2", ("-", "-"): "—"}


class Counts(NamedTuple):
    entries: int
    fixtures: int
    cues: int

    def text(self):
        return "   ·   ".join(quantity(n, word) for n, word in zip(self, ("édition", "appareil", "cue")))


class Working(NamedTuple):
    revision: int
    autosave: bool
    counts: Counts


class Row(NamedTuple):
    source: str
    state: str
    format: str
    size: int | None
    counts: Counts | None = None
    relation: str | None = None
    common: int | None = None

    def comparison(self):
        if self.state != "OK":
            return ISSUES[self.state][1]
        if self.relation == "DIVERGED":
            return f"Première différence à l’édition {self.common + 1}."
        if self.relation == "SHORTER":
            return f"Cette copie s’arrête après {quantity(self.common, 'édition')} du journal actuel."
        if self.relation == "LONGER":
            return f"Cette copie ajoute {quantity(self.counts.entries - self.common, 'édition')} au journal actuel."
        return "Les éditions sont identiques au travail actuel."


class Ticket(NamedTuple):
    row: Row
    working: Working
    token: int
    until: float


class Load(NamedTuple):
    generation: int
    working: Working
    row: Row


class Request(NamedTuple):
    kind: str
    tag: int
    sent: float
    row: Row | None = None


def remember(records, tag, record):
    records[tag] = record
    if len(records) > 32:
        del records[next(iter(records))]


def quantity(number, text):
    return f"{number:,} {text}".replace(",", " ") + ("s" if number > 1 else "")


def values(items, *keys):
    if len(items) != len(keys):
        raise ValueError("Réponse de reprise incomplète.")
    fields = []
    for key, item in zip(keys, items):
        name, sep, value = item.partition("=")
        if not sep or name != key or not value:
            raise ValueError("Champ de reprise absent ou mal ordonné.")
        fields.append(value)
    return fields


def counts(entries, fixtures, cues):
    result = Counts(decimal(entries, "Éditions", 0, MAX_STEPS),
                    decimal(fixtures, "Appareils", 0, 65535), decimal(cues, "Cues", 0, MAX_STEPS))
    if not result.entries and any(result):
        raise ValueError("Le journal vide ne peut contenir aucune cue ni aucun appareil.")
    return result


def parse_row(text, current, source):
    parts = text.split("@")
    if len(parts) != 10 or parts[0] != source or source not in FILES:
        raise ValueError("Liste de sauvegardes mal ordonnée ou incomplète.")
    _, state, version, crc, size, entries, fixtures, cues, relation, common = parts
    pair = (version, crc)
    if pair not in FORMAT:
        raise ValueError("Contrôle de format incohérent.")
    size = None if size == "-" else decimal(size, "Taille", 0, MAX_BYTES)
    if state != "OK":
        if state not in ISSUES or parts[5:] != ["-"] * 5:
            raise ValueError("État de sauvegarde incohérent.")
        if size is None:
            valid = state in ("MISSING", "UNREADABLE", "UTF8", "LIMIT") and pair == ("-", "-")
        else:
            valid = ((state == "UNSUPPORTED" and pair == ("-", "-"))
                     or (state == "CHECKSUM" and pair == ("2", "BAD"))
                     or (state == "INVALID" and crc != "BAD")
                     or (state == "LIMIT" and pair in (("1", "NONE"), ("2", "-"))))
        if not valid:
            raise ValueError("Diagnostic de sauvegarde incohérent.")
        return Row(source, state, FORMAT[pair], size)
    if pair not in (("1", "NONE"), ("2", "PASS")) or size is None or size < (17 if version == "1" else 32):
        raise ValueError("Version, contrôle ou taille de sauvegarde invalide.")
    saved = counts(entries, fixtures, cues)
    common = decimal(common, "Éditions communes", 0, min(saved.entries, current.entries))
    expected = {(True, True): "SAME", (True, False): "LONGER",
                (False, True): "SHORTER", (False, False): "DIVERGED"}
    if (relation != expected[common == current.entries, common == saved.entries]
            or relation == "SAME" and saved != current):
        raise ValueError("Comparaison avec le journal actuel contradictoire.")
    return Row(source, state, FORMAT[pair], size, saved, relation, common)


def parse_report(items, checked=None):
    keys = ("revision", "autosave", "entries", "fixtures", "cues")
    if checked is not None:
        keys += ("ticket",)
    revision, mode, *rest = values(items[:len(keys)], *keys)
    rows = items[len(keys):]
    sources = tuple(FILES) if checked is None else (checked,)
    if len(rows) != len(sources) or mode not in ("on", "off"):
        raise ValueError("État de travail ou nombre de sauvegardes incorrect.")
    current = Working(decimal(revision, "Révision"), mode == "on", counts(*rest[:3]))
    entries = tuple(parse_row(text, current.counts, key) for text, key in zip(rows, sources))
    token = None
    if checked is not None:
        if entries[0].state != "OK":
            raise ValueError("Cette sauvegarde reste indisponible.")
        token = decimal(rest[3], "Confirmation", 1, MAX)
    return current, entries, token


def point_name(code):
    name = decode_name(code)
    if not re.fullmatch(r"Retour [1-9][0-9]{0,19}", name):
        raise ValueError("Nom du point de retour inattendu.")
    decimal(name[7:], "Identifiant du retour", 1, MAX)
    return name


def parse_receipt(items, row, current):
    key, back, mode, revision = values(items, "source", "back", "autosave", "revision")
    if key != row.source or mode != "off" or decimal(revision, "Révision") != current.revision + 1:
        raise ValueError("Le résultat ne correspond pas à la reprise demandée.")
    return point_name(back)


def enable(widget, allowed):
    widget.configure(state="normal" if allowed else "disabled")


def note(parent, text="", color=DIM, lines=1, size=13):
    item = tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=("Helvetica", -size, "bold"),
                    anchor="w", justify="left", height=lines, wraplength=760)
    item.pack(fill="x", pady=3)
    return item


class Recovery:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=14, pady=12)
        self.win.title("GrandFA   /   Choisir une sauvegarde")
        width = max(830, min(1080, self.win.winfo_screenwidth() - 48))
        height = max(540, min(610, self.win.winfo_screenheight() - 92))
        self.win.geometry(f"{width}x{height}")
        self.win.minsize(830, 540)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Unmap>", self.unmapped, add="+")
        self.closed = self.confirming = False
        self.process = desk.proc
        self._generation = 0
        self._loads, self._reads = {}, {}
        self._uncertain = False
        self._unconfirmed = self._last_point = None
        self.latest = self.timer = None
        self.pending = self.ticket = self.current = None
        self.rows = {}
        self.build()
        self.controls()
        if self.connected():
            self.refresh()
        self.tick()

    def build(self):
        style = ttk.Style(self.win)
        style.configure("Recovery.TButton", font=("Helvetica", -14), padding=(7, 4))
        style.configure("Recovery.Treeview", rowheight=29, font=("Helvetica", -14))
        style.configure("Recovery.Treeview.Heading", font=("Helvetica", -13, "bold"))

        def line(side="top"):
            row = tk.Frame(self.win, bg=BG)
            row.pack(side=side, fill="x", pady=4)
            return row

        def button(row, title, action, side="left"):
            item = ttk.Button(row, text=title, width=0, style="Recovery.TButton", command=action)
            item.pack(side=side, padx=(0, 5), ipady=3)
            return item

        row = line()
        self.refresh_button = button(row, "Actualiser", self.refresh, "right")
        self.points_button = button(row, "Historique…", self.open_history, "right")
        note(row, "Choisir une sauvegarde", INK, size=19)
        self.stats = note(self.win, "En attente du moteur", GOLD, 2, 14)
        self.back = note(self.win, "Le chargement crée un point de retour pour le travail en cours.")
        panel = tk.Frame(self.win, bg=PANEL, padx=9, pady=7)
        self.summary = tk.Label(panel, anchor="w", justify="left", bg=PANEL, fg=INK,
                                height=2, wraplength=760, font=("Helvetica", -14, "bold"))
        self.summary.pack(side="bottom", fill="x", pady=(7, 0))
        cols = (("Copie", 178), ("Diagnostic", 119), ("Format", 107), ("Éditions", 72),
                ("Appareils", 81), ("Cues", 65), ("Journal", 100))
        self.tree = ttk.Treeview(panel, columns=tuple(range(len(cols))), show="headings", height=6,
                                 style="Recovery.Treeview", selectmode="browse")
        for n, (title, width) in enumerate(cols):
            anchor = "e" if 3 <= n <= 5 else "w"
            self.tree.heading(n, text=title, anchor=anchor)
            self.tree.column(n, width=width, minwidth=width, anchor=anchor)
        self.tree.tag_configure("refused", foreground="#9b2727", background="#fce7e7")
        self.tree.tag_configure("absent", foreground="#4b5f69", background="#e5eaed")
        x = ttk.Scrollbar(panel, orient="horizontal", command=self.tree.xview)
        y = ttk.Scrollbar(panel, orient="vertical", command=self.tree.yview)
        x.pack(side="bottom", fill="x")
        y.pack(side="right", fill="y")
        self.tree.configure(xscrollcommand=x.set, yscrollcommand=y.set)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.choose)
        self.note = note(self.win, lines=2, size=14)
        self.note.pack_configure(side="bottom")
        row = line("bottom")
        self.check_button = button(row, "Vérifier cette copie", self.check)
        self.apply_button = button(row, "Charger en mémoire…", self.apply)
        self.clock = note(row, color=LIVE, size=14)
        panel.pack(fill="both", expand=True, pady=4)

    def connected(self):
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and self.process is not None
                and self.desk.proc is self.process and self.process.poll() is None)

    def say(self, text, color=DIM):
        if not self.closed:
            self.note.configure(text=text, fg=color)

    def selected(self):
        if not self.closed:
            keys = self.tree.selection()
            if len(keys) == 1:
                return self.rows.get(keys[0])
        return None

    def free(self):
        return self.connected() and not self.confirming and not self.pending

    def up_to_date(self):
        return self.current and self.current.revision >= observed_revision(self.desk, self.process)

    def valid_ticket(self):
        ticket = self.ticket
        return bool(ticket and self.free() and self.up_to_date() and self.current == ticket.working
                    and self.selected() == ticket.row and time.monotonic() < ticket.until)

    def controls(self):
        if self.closed:
            return
        free, row = self.free(), self.selected()
        enable(self.refresh_button, free)
        enable(self.points_button, free)
        enable(self.check_button, free and self.up_to_date() and self.current.revision < MAX and row and row.counts)
        enable(self.apply_button, self.valid_ticket())

    def expire(self):
        self.ticket = None
        self.clock.configure(text="")

    def revoke(self, reason):
        self.expire()
        if self.pending and self.pending.kind == "CHECK":
            self.pending = None
        self.controls()
        self.say(reason, GOLD)

    def choose(self, _=None):
        if self.closed:
            return
        row = self.selected()
        if ((self.ticket and self.ticket.row != row)
                or (self.pending and self.pending.kind == "CHECK" and self.pending.row != row)):
            self.revoke("Sélection modifiée. Vérifier la nouvelle copie.")
        if row:
            info = [FILES[row.source][1]]
            if row.size is not None:
                info.append(quantity(row.size, "octet"))
            info.append(row.comparison())
            self.summary.configure(text="   ·   ".join(info), fg=INK if row.counts else GOLD)
        else:
            self.summary.configure(text="Choisir une copie lisible puis vérifier son contenu.", fg=DIM)
        self.controls()

    def reset(self):
        self.expire()
        self.pending = self.current = None
        self.rows.clear()
        self.tree.delete(*self.tree.get_children())
        self.stats.configure(text="État du travail à relire", fg=GOLD)
        self.summary.configure(text="")
        self.controls()

    def failed(self, reason, uncertain=False):
        self.reset()
        self._uncertain = self._uncertain or bool(uncertain)
        suffix = (" Résultat incertain. Contrôler le spectacle et les points de retour avant toute autre action."
                  if self._uncertain else " Actualiser pour relire les copies.")
        self.say(reason + suffix, ERROR)

    def request(self, kind, args=(), row=None):
        tag = next(TAGS) & MAX
        self.expire()
        self.pending = Request(kind, tag, time.monotonic(), row)
        if kind == "APPLY":
            # Les consultations répétées ne doivent pas évincer un reçu attendu.
            remember(self._loads, tag, Load(self._generation, self.current, row))
            self._unconfirmed = tag
            previous = f"Point antérieur   ·   {self._last_point}   ·   " if self._last_point else ""
            self.back.configure(text=previous + "Nouveau point de retour non confirmé.", fg=GOLD)
        else:
            remember(self._reads, tag, self._generation)
        self.controls()
        self.say({"SCAN": "Lecture des sauvegardes…", "CHECK": "Vérification du journal sélectionné…",
                  "APPLY": "Création du point de retour et chargement en mémoire…"}[kind], GOLD)
        self.desk.dispatch(" ".join(map(str, ("RECOVERY", kind, *args, tag))))

    def refresh(self):
        if self.free():
            self.reset()
            self.request("SCAN")

    def open_history(self):
        if self.free():
            self.revoke("La restauration d’un point requiert sa propre vérification.")
            self.desk.open_history()

    def check(self):
        row = self.selected()
        if self.free() and self.up_to_date() and self.current.revision < MAX and row and row.counts:
            self.request("CHECK", (self.current.revision, row.source), row)

    def apply(self):
        if not self.valid_ticket():
            return
        ticket = self.ticket
        row, state = ticket.row, ticket.working
        autosave = "sera suspendue" if state.autosave else "restera désactivée"
        lines = [f"Charger « {FILES[row.source][0]} » en mémoire ?",
                 f"{FILES[row.source][1]}   ·   {quantity(row.size, 'octet')}   ·   {row.format}",
                 row.counts.text() + "\n" + row.comparison(),
                 f"Le travail actuel (rév. {state.revision}) sera conservé dans un nouveau point de retour.",
                 "Les lectures et les passerelles seront arrêtées. Les niveaux peuvent changer immédiatement. "
                 f"La pile de rétablissement sera effacée et la sauvegarde automatique {autosave}."]
        if row.counts.entries == 0:
            lines.insert(3, "Attention, cette sauvegarde est vide.")
        self.confirming = True
        self.controls()
        try:
            approved = messagebox.askyesno("Confirmer la reprise", "\n\n".join(lines),
                                           parent=self.win, default="no", icon="warning")
        except tk.TclError:
            approved = False
        finally:
            self.confirming = False
            self.controls()
        if self.closed or self.ticket is not ticket:
            return
        if not approved:
            self.revoke("Chargement annulé. Vérifier de nouveau pour reprendre.")
        elif not self.valid_ticket():
            self.revoke("Confirmation périmée. Aucun chargement demandé.")
        else:
            self.request("APPLY", (state.revision, row.source, ticket.token), row)

    def present(self, current, rows):
        self._uncertain = False
        self.current = current
        self.latest = current.revision
        self.rows = {row.source: row for row in rows}
        mode = "active" if current.autosave else "suspendue"
        self.stats.configure(text=f"Travail actuel   ·   Rév. {current.revision}   ·   {current.counts.text()}\n"
                             f"Sauvegarde automatique {mode}", fg=INK)
        for row in rows:
            if row.counts:
                numbers = tuple(f"{n:,}".replace(",", " ") for n in row.counts)
                state = "Vide" if not row.counts.entries else "Lisible"
                relation = RELATION[row.relation]
                tags = ()
            else:
                numbers = ("—",) * 3
                state, relation = ISSUES[row.state][0], "—"
                tags = ("absent",) if row.state == "MISSING" else ("refused",)
            self.tree.insert("", "end", iid=row.source, tags=tags,
                             values=(FILES[row.source][0], state, row.format, *numbers, relation))
        self.choose()

    def accept(self, request, body):
        row = request.row
        if request.kind == "SCAN":
            current, rows, _ = parse_report(body)
            if current.revision < max(self.latest or 0, observed_revision(self.desk, self.process)):
                raise ValueError("Relevé antérieur au travail actuel.")
            if row and (current.revision != self.latest or current.autosave or current.counts != row.counts):
                raise ValueError("État du travail différent du résultat attendu.")
            self.present(current, rows)
            if row:
                source = self.rows[row.source]
                if (source.relation != "SAME" or source.format != row.format or source.size != row.size):
                    self.say("Chargement confirmé. La copie sur disque a changé depuis la vérification.", GOLD)
                else:
                    self.say("Copie chargée en mémoire. Lectures arrêtées et sauvegarde automatique suspendue.", LIVE)
            elif any(item.counts for item in rows):
                self.say("La comparaison porte sur les éditions enregistrées. Les lectures en cours ne sont pas comparées.")
            else:
                self.say("Aucune copie lisible. Examiner le diagnostic ou consulter les points de retour.", GOLD)
        elif request.kind == "CHECK":
            current, rows, token = parse_report(body, row.source)
            if not self.up_to_date() or current != self.current or row != rows[0] or self.selected() != row:
                raise ValueError("La copie, le travail ou la sélection a changé.")
            self.ticket = Ticket(row, current, token, request.sent + LIFETIME)
            self.countdown()
            self.say("Copie vérifiée. Contrôler le fichier et les écarts avant le chargement.", GOLD)
        else:
            name = parse_receipt(body, row, self.current)
            self._unconfirmed = None
            self.latest = self.current.revision + 1
            self.show_point(name, LIVE)
            self.reset()
            self.request("SCAN", row=row)

    def show_point(self, name, color):
        self._last_point = name
        self.back.configure(text=f"Point de retour créé   ·   {name}", fg=color)

    def error_point(self, parts):
        # Le moteur ajoute back= en fin de refus uniquement après création du point.
        if any(part.startswith("back=") for part in parts[3:-1]):
            raise ValueError("Point de retour ambigu.")
        if len(parts) >= 5 and parts[-1].startswith("back="):
            self.show_point(point_name(parts[-1][5:]), GOLD)

    def late(self, tag, attempt, parts, load):
        # Ne jamais rejouer APPLY ou lancer une relecture depuis un reçu tardif.
        # La génération, la source et la révision attendue lient le point au geste.
        revision = attempt.working.revision + 1
        if load:
            name = parse_receipt(parts[4:], attempt.row, attempt.working)
        if self._unconfirmed != tag:
            if load and revision > (self.latest or 0):
                raise ValueError("Chargement extérieur à la reprise en cours.")
            return
        if load:
            self.latest = max(revision, self.latest or 0)
            self.show_point(name, GOLD)
        else:
            self.error_point(parts)
        self._unconfirmed = None
        # Une lecture explicitement demandée reste valable si elle confirme
        # au moins cette révision. Son ticket ne doit pas être perdu.
        if ((self.pending and self.pending.tag == tag)
                or (load and self.current and self.current.revision < revision)
                or not self.pending and not self.current):
            self.failed("Reçu de reprise tardif." if load else "Refus tardif du moteur.", True)

    def other(self, msg):
        head = msg.split(" ", 4)
        if not self.current and not self.pending:
            return
        if msg.startswith("OK page=") and self.current:
            status = re.search(r" revision=([0-9]{1,20}) autosave=(on|off)$", msg)
            if (not status or int(status[1]) != self.current.revision
                    or (status[2] == "on") != self.current.autosave):
                self.failed("L’état du travail a changé.", self.pending and self.pending.kind == "APPLY")
        elif (msg.startswith(("OK SAVE ", "OK REPLICA PUSH ", "OK AUTOSAVE "))
              or ("commande appliquée" in msg and head[:1] == ["ERR"])
              or edited(msg.split() if head[1:2] == ["COLLAB"] else head)):
            self.failed("Travail ou fichiers modifiés.", self.pending and self.pending.kind == "APPLY")
        elif msg.startswith(("OK RELEASE", "OK STOP ALL", "ERR HISTORY ")) or (
                head[:2] == ["OK", "HISTORY"] and head[3:4] == ["CHECK"]):
            if self.ticket or self.pending and self.pending.kind == "CHECK":
                self.revoke("Vérification révoquée. Vérifier de nouveau la copie.")

    def receive(self, msg):
        own = msg.startswith(("OK RECOVERY ", "ERR RECOVERY "))
        load = msg.startswith("OK LOAD RECOVERY ")
        if not self.connected():
            return own
        if not own and not load:
            self.other(msg)
            return False
        request = self.pending
        timely = request and before_timeout(request.sent, time.monotonic(), TIMEOUT)
        try:
            if len(msg) > 2048 or not msg.isprintable():
                raise ValueError("Réponse de reprise mal formée.")
            parts = msg.split()
            index = 3 if load else 2
            if len(parts) < index + 2 or not parts[index].startswith("#") or " ".join(parts) != msg:
                raise ValueError("Réponse de reprise incomplète.")
            tag = decimal(parts[index][1:], "Numéro de demande")
            if own and self._reads.get(tag, self._generation) != self._generation:
                return own
            attempt = self._loads.get(tag)
            if attempt and (load or parts[0] == "ERR"):
                if attempt.generation != self._generation:
                    return own
                if not request or tag != request.tag or load and not timely:
                    self.late(tag, attempt, parts, load)
                    return own
            if not request or tag != request.tag:
                if load:
                    self.failed("Un chargement a été reçu hors de la demande en cours.", True)
                elif self.ticket and (parts[0] == "ERR" or parts[3] == "CHECK"):
                    self.revoke("Une autre vérification a remplacé la confirmation.")
                return own
            if parts[0] == "ERR":
                if request.kind == "APPLY":
                    self._unconfirmed = None
                    self.error_point(parts)
                if "limite de points" in msg:
                    self.failed("Plus de place pour le point de retour. Charger est impossible.")
                elif "source modifiée" in msg or "source indisponible" in msg:
                    self.failed("Fichier modifié ou indisponible. Chargement refusé.")
                elif "périmée" in msg:
                    self.failed("Révision ou confirmation périmée.")
                else:
                    self.failed("Le moteur a refusé la demande.", request.kind == "APPLY")
                return own
            if not timely:
                raise ValueError("Délai de réponse dépassé.")
            if not msg.isascii() or load != (request.kind == "APPLY") or not load and parts[3] != request.kind:
                raise ValueError("Réponse reçue pour une autre opération.")
            self.pending = None
            self.accept(request, parts[4:])
            self.controls()
        except ValueError as exc:
            self.failed(str(exc), load or request and request.kind == "APPLY")
        return own

    def countdown(self):
        if self.ticket:
            left = math.ceil(self.ticket.until - time.monotonic())
            if left <= 0:
                self.revoke("Vérification expirée. Aucun chargement demandé.")
            else:
                self.clock.configure(text=f"Vérification valable {left} s", fg=GOLD if left <= 20 else LIVE)

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        process = None if getattr(self.desk, "lost", False) else self.desk.proc
        if process and process.poll() is not None:
            process = None
        if process is not self.process:
            pending = self.pending
            self.process, self.latest = process, None
            self._generation += 1
            self.failed("Moteur changé. Aucun ordre répété." if process else "Connexion au moteur perdue.",
                        pending and pending.kind == "APPLY")
            if process is None and self._last_point:
                self.back.configure(text=f"Point connu de la liaison interrompue   ·   {self._last_point}", fg=GOLD)
            else:
                self.back.configure(text="Les points de retour se consultent dans l’historique.", fg=DIM)
            self._unconfirmed = self._last_point = None
        elif self.pending and not before_timeout(self.pending.sent, time.monotonic(), TIMEOUT):
            self.failed("Aucune réponse. Aucun ordre répété.", self.pending.kind == "APPLY")
        elif self.current and not self.up_to_date() and not (self.pending and self.pending.kind == "APPLY"):
            self.failed("L’état du travail a changé.")
        else:
            self.countdown()
        if not self.closed:
            self.timer = self.win.after(200, self.tick)

    def unmapped(self, event):
        if (not self.closed and event.widget is self.win and
                (self.ticket or self.pending and self.pending.kind == "CHECK")):
            self.revoke("Fenêtre masquée. Vérifier de nouveau la copie.")

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.current = self.process = self.pending = self.ticket = None
        self._loads.clear()
        self._reads.clear()
        self.rows.clear()
        if self.desk.recovery_view is self:
            self.desk.recovery_view = None
        if destroy:
            self.win.destroy()
