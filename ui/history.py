"""Historique du spectacle. Seul le moteur lit et écrit les journaux."""
from collections import deque
from itertools import count
import math
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cues3
    from .wing_guard import ButtonGesture
    from .live_save import before_timeout, observed_revision, publish_revision
    from .gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, number, watch_write
else:
    import surface_cue_number as cues3
    from wing_guard import ButtonGesture
    from live_save import before_timeout, observed_revision, publish_revision
    from gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, number, watch_write


TAGS = count(time.monotonic_ns())
MAX = 2**64-1
MAX_COUNT = 2**32-1
PAGE = 64
LIFETIME = 120
TIMEOUT = 15
STAGE_LIMIT = 110
POLL_DELAY = .5
TABS = {"PAST": "À annuler", "FUTURE": "À rétablir", "POINTS": "Points de retour"}
MUTATIONS = {"UNDO", "REDO", "SAVE", "APPLY", "COMMIT"}
MOVE_WARNING = ("Le rendu peut changer immédiatement. Retirer une cue active peut couper sa lecture. "
                "Annuler un effacement peut rallumer des appareils. Les plans MIDI sont révoqués.")
MOVES = {"PAST": "UNDO", "FUTURE": "REDO"}
LABELS = {
    "PATCH": "Ajouter un projecteur", "PATCHSET": "Ajouter un lot de projecteurs",
    "REPATCH": "Déplacer un projecteur", "MOVESET": "Déplacer plusieurs projecteurs",
    "PROFILESET": "Remplacer des modes de projecteurs",
    "LIBMODE": "Changer la fiche du projecteur", "FIXDELETE": "Supprimer un projecteur",
    "POOLCASE": "Modifier une case du pool",
    "POOLPHASER": "Ranger le Phaser Dimmer",
    "POOLCYCLE": "Rappeler le Phaser Dimmer",
    "ALIGN": "Répartition par encodeur", "LINKVALUE": "Réglage lié",
    "POSITION": "Implantation", "GROUP": "Groupe", "GRID": "Grille de sélection",
    "PRESETLOT": "Mise à jour de préréglages", "UNPRESET": "Retrait de préréglage",
    "STOREGROUP": "Enregistrement de groupe", "PRESET": "Préréglage", "USE": "Rappel de préréglage",
    "PALETTE": "Composition de palette", "APPLYPALETTE": "Rappel de palette",
    "UNPALETTE": "Retrait de palette", "PIXELS": "Routage de pixels",
    "ASSIGN": "Affectation d’exécuteur", "CUE_TIME": "Temps de cue", "BLOCK": "Blocage du suivi",
    "TRACKING": "Suivi", "COOK": "Application de recette", "RECIPE": "Recette",
    "ROW": "Rang de séquence", "UNROW": "Retrait d’un rang", "UNLINK": "Retrait de liaison vidéo",
    "SELECT": "Sélection", "SET": "Valeur du programmeur", "CLEAR": "Effacement du programmeur",
    "RENUMBER": "Renumérotation des cues",
    "STORE": "Enregistrement de cue", "UPDATE": "Mise à jour", "COPYCUE": "Copie de cue",
    "MOVECUE": "Déplacement de cue", "DELETECUE": "Suppression de cue", "LABEL": "Nom",
    "TIME": "Temps d’attribut", "UNTIME": "Retrait du temps d’attribut", "PARTTIME": "Temps de partie",
    "PARTSET": "Affectation de partie", "PARTDROP": "Retrait de partie", "FOLLOW": "Enchaînement",
    "PRIORITY": "Priorité", "MODE": "Mode de fusion", "SOFT": "Transition LTP",
    "FADER": "Niveau de séquence", "MASTER": "Grand master", "PLAYMASTER": "Master de lecture",
    "PLAYGROUP": "Groupe de lecture", "PATTERN": "Motif", "CYCLE": "Cycle",
    "SPEED": "Vitesse", "CUE": "Cue", "MACRO": "Macro", "UNMACRO": "Retrait de macro",
    "BATCH": "Opération groupée", "CALIBRATE": "Calibration", "HOME": "Valeur initiale",
    "CURVE": "Courbe", "CELL": "Cellule", "INHIBIT": "Inhibition", "EXEMPT": "Exemption",
    "MCSET": "Message MIDI de cue", "MCDROP": "Retrait MIDI de cue", "MAPSET": "Paramètre OSC",
    "MAPRENAME": "Correction groupée de chemin OSC",
    "MAPDROP": "Retrait de paramètre OSC", "REMOTE": "Télécommande", "TC": "Timecode",
    "TCSET": "Édition de la frise",
    "LINK": "Liaison vidéo", "ROUTE": "Routage", "BLIND": "Mémoire séparée", "PROGMUTE": "Blind",
}


def decimal(value, title, low=0, high=MAX):
    n = number(value, title, low, high)
    if str(n) != value:
        raise ValueError(f"{title} incorrect.")
    return n


def fields(items, names):
    if len(items) != len(names):
        raise ValueError("Réponse d’historique incomplète.")
    result = []
    for field, key in zip(items, names):
        name, sep, value = field.partition("=")
        if not sep or key != name or not value:
            raise ValueError("Champ d’historique manquant ou mal ordonné.")
        result.append(value)
    return result


def encode_name(value):
    if not value or value.strip() != value or not value.isprintable():
        raise ValueError("Indiquer un nom imprimable sans espace en début ou en fin.")
    data = value.encode("utf-8")
    if len(data) > 64:
        raise ValueError("Nom trop long. Limite de 64 octets en UTF-8.")
    return data.hex().upper()


def decode_name(text):
    if not re.fullmatch(r"(?:[0-9A-F]{2}){1,64}", text):
        raise ValueError("Nom de point mal encodé.")
    try:
        value = bytes.fromhex(text).decode("utf-8")
    except UnicodeError:
        raise ValueError("Nom de point illisible.") from None
    if encode_name(value) != text:
        raise ValueError("Nom de point incorrect.")
    return value


class Operation(NamedTuple):
    distance: int
    verb: str
    target: str

    @property
    def description(self):
        return LABELS.get(self.verb, "Édition du spectacle")

    @property
    def summary(self):
        return self.verb + ("   ·   "+self.target if self.target != "-" else "")


class Point(NamedTuple):
    name: str
    size: int


class Page(NamedTuple):
    kind: str
    start: int
    total: int
    revision: int
    rows: tuple
    past: int | None = None
    future: int | None = None

    @property
    def pages(self):
        return max(1, (self.total+PAGE-1)//PAGE)


def operation(item, expected):
    parts = item.split("@")
    if len(parts) != 3 or not re.fullmatch("[A-Z][A-Z0-9_]{0,31}", parts[1]):
        raise ValueError("Commande d’historique incorrecte.")
    distance, verb, target = parts
    if decimal(distance, "Distance", 1, MAX_COUNT) != expected:
        raise ValueError("Lignes d’historique manquantes ou désordonnées.")
    if target != "-":
        if ":" in target:
            cues3.parse_address(target)
        else:
            decimal(target, "Cible", 0, 65535)
    return Operation(expected, verb, target)


def parse_page(items, kind, start):
    size = 3 if kind == "POINTS" else 4
    if kind not in TABS or start % PAGE or start < 0:
        raise ValueError("Page d’historique invalide.")
    past = future = None
    if kind == "POINTS":
        position, total, revision = fields(items[:size], ("start", "total", "revision"))
        total = decimal(total, "Nombre de points", 0, 1024)
    else:
        position, past, future, revision = fields(items[:size], ("start", "past", "future", "revision"))
        past = decimal(past, "Annulations possibles", 0, MAX_COUNT)
        future = decimal(future, "Rétablissements possibles", 0, MAX_COUNT)
        total = past if kind == "PAST" else future
    revision = decimal(revision, "Révision")
    if (decimal(position, "Début", 0, MAX_COUNT) != start or start and start >= total
            or len(items)-size != min(PAGE, total-start)):
        raise ValueError("Page périmée ou incomplète. Actualiser pour revenir au début.")
    records = []
    if kind == "POINTS":
        names = set()
        for item in items[size:]:
            raw, sep, length = item.partition("@")
            name = decode_name(raw)
            if not sep or name in names:
                raise ValueError("Point de retour en double ou incomplet.")
            names.add(name)
            records.append(Point(name, decimal(length, "Taille du point")))
    else:
        for index, item in enumerate(items[size:], start+1):
            records.append(operation(item, index))
    return Page(kind, start, total, revision, tuple(records), past, future)


class Ticket(NamedTuple):
    name: str
    entries: int
    token: int
    revision: int
    until: float


class Stage(NamedTuple):
    """Une seule préparation, attachée à la sélection ayant demandé le calcul."""
    op: str
    revision: int
    selected: Operation
    until: float
    ticket: int = 0
    ready: bool = False
    next_poll: float = 0
    stale: bool = False


class Pending(NamedTuple):
    kind: str
    tag: int
    issued: float
    start: int = 0
    revision: int | None = None
    point: str = ""
    distance: int = 0
    entries: int = 0
    op: str = ""

    @property
    def reply(self):
        if self.kind == "COMMIT":
            return self.op
        return "PLAN" if self.kind in ("PREPARE", "POLL") else self.kind


class Change(NamedTuple):
    generation: int
    kind: str
    revision: int


class Expected(NamedTuple):
    revision: int
    past: int | None
    future: int | None
    note: str
    point: str = ""


def line(parent):
    row = tk.Frame(parent, bg=parent["bg"])
    row.pack(fill="x", pady=3)
    return row


def label(parent, text="", color=DIM, size=13, **opts):
    item = tk.Label(parent, text=text, fg=color, bg=parent["bg"], font=("Helvetica", -size, "bold"),
                    anchor="w", justify="left", **opts)
    item.pack(side="left", padx=(0, 7))
    return item


def button(parent, text, action, side="left"):
    item = ttk.Button(parent, text=text, style="History.TButton", width=0, command=action)
    item.pack(side=side, padx=(0, 5), ipady=3)
    return item


def enable(item, allowed):
    item.configure(state="normal" if allowed else "disabled")


def count_text(count):
    return f"{count} opération"+("s" if count != 1 else "")


def remember_tags(ranges, first, stop):
    # Compression exacte des suites émises par cette fenêtre, même quand
    # le détail des 32 changements est évincé. Ne jamais combler un trou.
    if ranges and ranges[-1].stop == first:
        first = ranges.pop().start
    ranges.append(range(first, stop))


class History:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=10)
        self.win.title("GrandFA   /   Historique et points de retour")
        self.win.geometry(f"{max(940, min(1090, self.win.winfo_screenwidth()-46))}x"
                          f"{max(620, min(740, self.win.winfo_screenheight()-92))}")
        self.win.minsize(940, 620)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Unmap>", self.unmapped, add="+")
        self.closed = self.confirming = False
        self.pending = self.ticket = self.expected = self.page = None
        self.latest = self.previous_page = self.process = self.timer = None
        self.stage = self.reviewing = self.selection_seen = None
        self.section = "PAST"
        self.epoch = self.remaining = 0
        self._name_touched = False
        self._generation = 0
        self._changes = {}
        self._issued, self._retired = deque(maxlen=8), deque(maxlen=8)
        self.name = tk.StringVar(self.win)
        self.page_number = tk.StringVar(self.win, "1")
        self.build()
        watch_write(self.win, self.name, self.name_changing)
        watch_write(self.win, self.page_number, self.page_changing)
        self.controls()
        self.tick()

    def build(self):
        style = ttk.Style(self.win)
        style.configure("History.TButton", font=("Helvetica", -14), padding=(7, 3))
        style.configure("History.Treeview", rowheight=24, font=("Helvetica", -14))
        style.configure("History.Treeview.Heading", font=("Helvetica", -13, "bold"))
        row = line(self.win)
        label(row, "Historique", INK, 18)
        self.stats = label(row, "En attente du moteur", GOLD, 13)
        self.refresh_button = button(row, "Actualiser", self.refresh, "right")
        row = line(self.win)
        self.tabs = {kind: button(row, title, lambda k=kind: self.request(k)) for kind, title in TABS.items()}
        self.mode = label(row, "", LIVE, 14)
        self.note = tk.Label(self.win, bg=BG, fg=DIM, height=2, wraplength=875, anchor="w", justify="left",
                             font=("Helvetica", -14, "bold"))
        self.note.pack(side="bottom", fill="x", pady=(6, 0))
        panel = tk.Frame(self.win, bg=PANEL, padx=10, pady=7)
        panel.pack(fill="both", expand=True, pady=(4, 0))
        row = line(panel)
        self.first = button(row, "  «  ", lambda: self.jump(1))
        self.previous = button(row, "  ‹  ", lambda: self.step(-1))
        label(row, "Page")
        self.entry = ttk.Entry(row, width=8, textvariable=self.page_number, font=("Helvetica", -14))
        self.entry.pack(side="left", ipady=4, padx=(0, 6))
        self.entry.bind("<Return>", self.go)
        self.pages = label(row, "/ —", INK)
        self.read_button = button(row, "Voir", self.go)
        self.next = button(row, "  ›  ", lambda: self.step(1))
        self.last = button(row, "  »  ", lambda: self.page and self.jump(self.page.pages))
        self.span = label(row, "", DIM)
        box = tk.Frame(panel, bg=PANEL)
        box.pack(fill="both", expand=True, pady=(5, 0))
        self.tree = ttk.Treeview(box, show="headings", selectmode="browse", style="History.Treeview", height=6)
        self.tree.tag_configure("scope", background="#ffe6b6", foreground="#18262c")
        y = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        y.pack(side="right", fill="y")
        x = ttk.Scrollbar(box, orient="horizontal", command=self.tree.xview)
        x.pack(side="bottom", fill="x")
        self.tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.choose)
        self.summary = label(line(panel), "", INK, 13, wraplength=865, height=2)
        row = line(panel)
        self.move_button = button(row, "Annuler la sélection…", self.move)
        self.prepare_button = button(row, "Préparer", self.prepare)
        self.review_button = button(row, "Appliquer…", self.review_stage)
        self.cancel_stage_button = button(row, "Abandonner", self.cancel_stage)
        self.check_button = button(row, "Vérifier le point", self.check)
        self.apply_button = button(row, "Restaurer ce point…", self.apply)
        self.clock = label(row, "", GOLD, 13)
        row = self.save_row = line(self.win)
        label(row, "Nouveau point", INK, 14)
        self.name_entry = ttk.Entry(row, textvariable=self.name, width=24, font=("Helvetica", -14))
        self.name_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
        self.capacity = label(row, "0 / 64 octets")
        self.save_button = button(row, "Créer le point", self.save)
        self.back_row = line(self.win)
        self.back = label(self.back_row, "Un point conserve le spectacle sans remplacer sa sauvegarde manuelle.",
                          DIM, 13, wraplength=880, height=2)
        # Zone distincte des boutons de préparation, sans boîte modale ni capture de la conduite.
        row = self.review_row = tk.Frame(self.win, bg=PANEL, padx=8, pady=6)
        self.commit_button = button(row, "Confirmer l’annulation", self.commit_stage, "right")
        self.back_button = button(row, "Revenir", self.back_from_review, "right")
        self.question = label(row, "", GOLD, 14, width=1, height=3, wraplength=500)
        self.question.pack_configure(fill="x", expand=True)
        self.question.bind("<Configure>", lambda e: self.question.configure(wraplength=max(1, e.width-5)))
        self.win.bind("<Escape>", self.back_from_review, add="+")
        self.win.bind("<Deactivate>", self.cancel_press, add="+")
        self.action_press = ButtonGesture(
            (self.move_button, self.prepare_button, self.review_button, self.commit_button,
             self.cancel_stage_button, self.back_button, self.save_button,
             self.check_button, self.apply_button),
            self.press_context, self.interrupted)
        self.columns()

    def columns(self):
        if self.section == "POINTS":
            headers = (("Point de retour", 510), ("Taille en octets", 195))
        else:
            headers = (("Distance", 95), ("Opération", 245), ("Commande", 202), ("Cible", 135))
        self.tree.configure(columns=tuple(range(len(headers))))
        for i, (title, width) in enumerate(headers):
            self.tree.heading(i, text=title, anchor="w")
            self.tree.column(i, width=width, minwidth=60, anchor="w")
        moves = (self.move_button, self.prepare_button, self.review_button, self.cancel_stage_button)
        if self.section == "POINTS":
            for control in moves:
                control.pack_forget()
            self.check_button.pack(side="left", padx=(0, 5), ipady=3, before=self.clock)
            self.apply_button.pack(side="left", padx=(0, 5), ipady=3, before=self.clock)
            self.mode.configure(text="Vérification valable 120 s")
        else:
            self.check_button.pack_forget()
            self.apply_button.pack_forget()
            for control in moves:
                control.pack(side="left", padx=(0, 5), ipady=3, before=self.clock)
            self.mode.configure(text="« Préparer » calcule sans modifier le spectacle")
        self.move_button.configure(text="Rétablir jusqu’ici…" if self.section == "FUTURE" else "Annuler jusqu’ici…")

    def say(self, text, color=DIM):
        if not self.closed:
            self.note.configure(text=text[:205], fg=color)

    def connected(self):
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def record_revision(self, revision):
        self.latest = revision
        publish_revision(self.desk, self.process, revision)

    def revision_current(self):
        return self.page is not None and self.page.revision >= observed_revision(self.desk, self.process)

    def ready(self):
        return bool(self.revision_current() and not self.pending and not self.confirming
                    and not self.stage and self.connected())

    def selected(self):
        if self.page and not self.closed:
            selected = self.tree.selection()
            if len(selected) == 1:
                index = int(selected[0])
                if 0 <= index < len(self.page.rows):
                    return self.page.rows[index]
        return None

    def current_page(self):
        return bool(self.page and self.page_number.get() == str(self.page.start//PAGE+1))

    def press_target(self, control):
        if not self.connected() or control.instate(["disabled"]):
            return None
        if control is self.cancel_stage_button:
            # Le même calcul peut passer à READY pendant l’appui sur Abandonner.
            return self.stage.ticket if self.can_cancel_stage() else None
        if control in (self.review_button, self.commit_button, self.back_button):
            return self.stage if self.stage_ready() else None
        if not self.ready():
            return None
        if control is self.save_button:
            return self.name.get()
        selected = self.selected()
        if not self.current_page() or not selected or selected != self.selection_seen:
            return None
        if control is self.apply_button:
            return self.ticket if self.valid_ticket() else None
        return selected

    def press_context(self, button):
        target = self.press_target(button)
        if target is not None:
            return id(self.process), self.epoch, target
        return None

    def cancel_press(self, _=None):
        self.action_press.cancel()

    def interrupted(self):
        if self.reviewing:
            self.say("Appui interrompu. Relire la sélection. " + MOVE_WARNING, ERROR)
        elif self.ready():
            self.say("Appui interrompu. Vérifier la sélection ou le nom avant un nouvel appui.", GOLD)

    def name_changing(self, *_):
        # Une correction suivie d’un retour au même texte reste une saisie.
        self._name_touched = True
        held = self.action_press.held
        if held and held[0] is self.save_button:
            self.cancel_press()
        self.controls()

    def page_changing(self, *_):
        if self.page and not self.current_page():
            self.epoch += 1
            self.expire()
            self.stale_stage()
        self.controls()

    def valid_ticket(self):
        point = self.selected()
        return (self.ticket and self.revision_current() and self.ticket.revision == self.page.revision
                and isinstance(point, Point) and point.name == self.ticket.name and time.monotonic() < self.ticket.until)

    def controls(self, *_):
        if self.closed:
            return
        free = self.connected() and not self.confirming and not self.pending and not self.stage
        ready = free and self.revision_current()
        selected = self.selected() if self.current_page() else None
        name = self.name.get()
        try:
            amount = len(name.encode("utf-8"))
            encode_name(name)
            valid = True
        except ValueError:
            valid = False
            amount = len(name.encode("utf-8", errors="replace"))
        self.capacity.configure(text=f"{min(amount, 9999)} / 64 octets", fg=DIM if valid or not name else ERROR)
        enable(self.refresh_button, free)
        for kind, tab in self.tabs.items():
            enable(tab, free and (kind != self.section or not self.page))
        for item in (self.previous, self.first):
            enable(item, ready and self.page.start)
        for item in (self.next, self.last):
            enable(item, ready and self.page.start+PAGE < self.page.total)
        enable(self.read_button, ready)
        enable(self.entry, ready)
        move = ready and isinstance(selected, Operation)
        enable(self.move_button, move)
        enable(self.prepare_button, move)
        usable = self.stage_ready()
        enable(self.review_button, usable and not self.reviewing)
        enable(self.back_button, self.reviewing)
        enable(self.commit_button, usable and self.reviewing is self.stage)
        enable(self.cancel_stage_button, self.can_cancel_stage())
        self.stage_clock()
        enable(self.check_button, ready and isinstance(selected, Point))
        enable(self.apply_button, ready and self.valid_ticket() and self.page.total < 1024)
        enable(self.save_button, ready and valid and (self.section != "POINTS" or self.page.total < 1023))

    def expire(self, *, pending=True):
        # Une autre prévisualisation peut révoquer CHECK avant sa réponse.
        if pending and self.pending and self.pending.kind == "CHECK":
            self.pending = None
        self.ticket = None
        self.remaining = 0
        self.clock.configure(text="")

    def clock_tick(self):
        if not self.ticket:
            return
        remaining = math.ceil(self.ticket.until-time.monotonic())
        if remaining <= 0:
            self.expire()
            self.choose()
            self.say("Vérification expirée. Vérifier à nouveau le point avant de le restaurer.", GOLD)
        elif self.remaining != remaining:
            self.remaining = remaining
            self.clock.configure(text=f"Vérifié   ·   {remaining} s restantes", fg=GOLD if remaining < 21 else LIVE)

    def choose(self, event=None):
        if self.closed:
            return
        selected = self.selected()
        # Deux changements en file peuvent tous deux annoncer la sélection finale.
        # La première notification du choix initial peut elle-même être différée.
        repeated = event is not None and selected == self.selection_seen
        if event is not None:
            if self.selection_seen is not None:
                self.epoch += 1
            self.selection_seen = selected
        if (self.pending and self.pending.kind == "CHECK" and
                (repeated or not isinstance(selected, Point) or self.pending.point != selected.name)):
            self.pending = None
            self.say("Sélection modifiée. Vérifier le nouveau point.", GOLD)
        if repeated or not self.valid_ticket():
            self.expire(pending=False)
        if self.stage and (repeated or not self.stage_matches()):
            self.stale_stage()
        if self.page:
            for i, record in enumerate(self.page.rows):
                highlighted = isinstance(selected, Operation) and record.distance <= selected.distance
                self.tree.item(str(i), tags=("scope",) if highlighted else ())
        if isinstance(selected, Point):
            text = selected.name+"   ·   "+f"{selected.size:,} octets".replace(",", " ")
            if self.ticket:
                text += f"   ·   {count_text(self.ticket.entries)} dans le point"
        elif isinstance(selected, Operation):
            word = "Annuler" if self.section == "PAST" else "Rétablir"
            text = f"{word} {count_text(selected.distance)} jusqu’à {selected.summary} inclus."
            if self.page.start:
                text += f" Ce total inclut {count_text(self.page.start)} des pages précédentes."
        elif self.section == "POINTS":
            text = "Choisir un point, vérifier son contenu puis confirmer la restauration."
        else:
            text = "La distance 1 correspond à une seule opération. Choisir la dernière à inclure."
        self.summary.configure(text=text)
        self.controls()

    def clear(self):
        self.cancel_press()
        self.epoch += 1
        self.drop_stage()
        self.expire()
        self.page = self.expected = self.pending = self.selection_seen = None
        self.tree.delete(*self.tree.get_children())
        self.span.configure(text="")
        self.pages.configure(text="/ —")
        self.stats.configure(text="État à relire", fg=GOLD)
        self.summary.configure(text="")
        self.controls()

    def present(self, page):
        self.page = page
        self.record_revision(page.revision)
        self.columns()
        self.tree.delete(*self.tree.get_children())
        if page.kind == "POINTS":
            text = f"Rév. {page.revision}   ·   {page.total} / 1 024 points"
            for i, row in enumerate(page.rows):
                self.tree.insert("", "end", iid=str(i), values=(row.name, f"{row.size:,}".replace(",", " ")))
        else:
            self.previous_page = page
            text = f"Rév. {page.revision}   ·   {page.past} à annuler   ·   {page.future} à rétablir"
            for i, row in enumerate(page.rows):
                self.tree.insert("", "end", iid=str(i),
                                 values=(row.distance, row.description, row.verb, "—" if row.target == "-" else row.target))
        self.tree.yview_moveto(0)
        self.stats.configure(text=text, fg=LIVE)
        self.page_number.set(str(page.start//PAGE+1))
        self.pages.configure(text=f"/ {page.pages}")
        first = page.start+1 if page.total else 0
        self.span.configure(text=f"Lignes {first} – {page.start+len(page.rows)}")
        self.choose()

    def launch(self, kind, args, *, start=0, point="", distance=0, entries=0, op=""):
        if not self.connected() or self.pending:
            return
        revision = self.page.revision if self.page else None
        if kind not in TABS and kind != "CANCEL" and not self.revision_current():
            self.failure("Le spectacle a changé. Demande non envoyée.")
            return
        if kind != "POLL":
            self.cancel_press()
        tag = next(TAGS) & MAX
        remember_tags(self._issued, tag, tag+1)
        self.expire()
        self.pending = Pending(kind, tag, time.monotonic(), start, revision, point, distance, entries, op)
        if kind in ("UNDO", "REDO", "APPLY", "COMMIT"):
            # Les réponses peuvent arriver après expiration ou changement
            # de moteur. Garder des repères bornés, sans nom ni processus.
            self._changes[tag] = Change(self._generation, self.pending.reply, revision+1)
            if len(self._changes) > 32:
                del self._changes[next(iter(self._changes))]
        self.controls()
        if kind not in ("PREPARE", "POLL", "CANCEL"):
            self.say("Consultation du moteur…" if kind in TABS else "Vérification par le moteur…", GOLD)
        self.desk.dispatch(f"HISTORY {kind} {args} {tag}")

    def request(self, kind, start=0, expected=None):
        if kind not in TABS or not self.connected() or self.pending or self.confirming or self.stage:
            return
        self.clear()
        self.section, self.expected = kind, expected
        self.columns()
        self.page_number.set(str(start//PAGE+1))
        self.launch(kind, str(start), start=start)

    def refresh(self):
        self.request(self.section)

    def jump(self, n):
        if self.ready() and 1 <= n <= self.page.pages:
            self.request(self.section, (n-1)*PAGE)

    def step(self, amount):
        if self.page:
            self.jump(self.page.start//PAGE+1+amount)

    def go(self, _=None):
        if self.ready():
            try:
                self.jump(number(self.page_number.get(), "Numéro de page", 1, self.page.pages))
            except ValueError as exc:
                self.say(str(exc), ERROR)
        return "break"

    def confirm(self, title, question):
        self.cancel_press()
        selected, epoch = self.selected(), self.epoch
        self.confirming = True
        self.controls()
        try:
            answer = messagebox.askyesno(title, question, parent=self.win, default="no", icon="warning")
        except tk.TclError:
            self.cancel()
            self.say("Confirmation interrompue. Aucune commande envoyée.", GOLD)
            return False
        finally:
            self.confirming = False
            self.controls()
        return answer and self.ready() and self.epoch == epoch and self.selected() == selected

    def move(self):
        selected = self.selected()
        if not self.ready() or not self.current_page() or not isinstance(selected, Operation):
            return
        word = "Annuler" if self.section == "PAST" else "Rétablir"
        distance, revision = selected.distance, self.page.revision
        details = [f"{word} {count_text(distance)} à partir de la révision {revision} ?",
                   f"Dernière opération incluse   ·   {selected.summary}"]
        if self.page.start:
            details.append(f"Ce total inclut {count_text(self.page.start)} des pages précédentes.")
        details.append(MOVE_WARNING)
        if self.confirm(f"{word} dans le spectacle", "\n\n".join(details)) and self.current_page():
            self.launch(MOVES[self.section], f"{revision} {distance}", distance=distance)

    def prepare(self):
        selected = self.selected()
        if not self.ready() or not self.current_page() or not isinstance(selected, Operation):
            return
        op, revision = MOVES[self.section], self.page.revision
        self.stage = Stage(op, revision, selected, time.monotonic()+STAGE_LIMIT)
        self.say("Préparation demandée. Le direct reste disponible. Fermer sans abandonner peut "
                 "laisser un calcul en mémoire jusqu’à 120 s.", GOLD)
        self.launch("PREPARE", f"{op} {revision} {selected.distance}")

    def stage_matches(self):
        plan = self.stage
        return bool(plan and self.revision_current() and self.page.revision == plan.revision
                    and self.page.kind == self.section and MOVES.get(self.section) == plan.op
                    and self.current_page() and len(self.tree.selection()) == 1
                    and self.selected() == plan.selected)

    def stage_ready(self):
        plan = self.stage
        return bool(plan and plan.ready and plan.ticket and not plan.stale and not self.pending
                    and not self.confirming and self.connected() and self.stage_matches()
                    and time.monotonic() < plan.until)

    def can_cancel_stage(self):
        return bool(self.stage and self.stage.ticket and self.connected() and not self.confirming
                    and (not self.pending or self.pending.kind == "POLL")
                    and time.monotonic() < self.stage.until)

    def cancel_stage(self):
        if not self.can_cancel_stage():
            return
        self.drop_review()
        self.stage = self.stage._replace(stale=True)
        # Le POLL éventuellement en vol est une lecture. Son tag n’est plus attendu.
        self.pending = None
        self.say("Abandon demandé. Attendre la réponse du moteur.", GOLD)
        self.launch("CANCEL", str(self.stage.ticket))

    def stale_stage(self):
        if self.stage and not self.stage.stale:
            self.drop_review()
            self.stage = self.stage._replace(stale=True)
            if self.pending and self.pending.kind == "POLL":
                self.pending = None
            self.say("Sélection ou affichage modifié. Abandonner cette préparation avant de recommencer. "
                     "Aucune application possible.", GOLD)
            self.controls()

    def drop_review(self):
        if self.reviewing:
            # Une revue rouverte, même avec le même ticket, requiert un nouvel appui.
            self.cancel_press()
            self.reviewing = None
            self.review_row.pack_forget()
            self.save_row.pack(fill="x", pady=3)
            self.back_row.pack(fill="x", pady=3)

    def drop_stage(self):
        self.drop_review()
        if self.stage:
            self.stage = None
            self.clock.configure(text="")

    def review_stage(self):
        if self.reviewing or not self.stage_ready():
            return
        self.reviewing = plan = self.stage
        undo = plan.op == "UNDO"
        action = "Annuler" if undo else "Rétablir"
        self.question.configure(text=f"{action} {count_text(plan.selected.distance)} "
                                     f"à la révision {plan.revision} ?\n"
                                     f"Dernière opération incluse   ·   {plan.selected.summary}")
        self.commit_button.configure(text="Confirmer l’annulation" if undo else "Confirmer le rétablissement")
        self.save_row.pack_forget()
        self.back_row.pack_forget()
        self.review_row.pack(fill="x", pady=3)
        self.say(MOVE_WARNING, ERROR)
        self.controls()
        self.back_button.focus_set()

    def back_from_review(self, _=None):
        self.cancel_press()
        if self.reviewing:
            self.drop_review()
            self.controls()
            self.stage_ready_note()
            return "break"

    def commit_stage(self):
        plan = self.reviewing
        if not plan or self.stage is not plan or not self.stage_ready():
            return
        # Le ticket n’est utilisé qu’une fois, même si le résultat se perd.
        self.drop_stage()
        self.launch("COMMIT", f"{plan.revision} {plan.ticket}", distance=plan.selected.distance, op=plan.op)

    def stage_ready_note(self):
        self.say("Calcul prêt. Relire la sélection avant d’appliquer. La publication et une éventuelle "
                 "sauvegarde automatique restent à effectuer.", LIVE)

    def stage_clock(self):
        plan = self.stage
        if not plan:
            return
        if not plan.ticket:
            self.clock.configure(text="Demande transmise", fg=GOLD)
            return
        if self.pending and self.pending.kind == "CANCEL":
            self.clock.configure(text="Abandon en cours", fg=GOLD)
            return
        if plan.stale:
            state = "À abandonner"
        else:
            state = "Prête" if plan.ready else "Calcul en cours"
        seconds = max(0, math.ceil(plan.until-time.monotonic()))
        text = f"{state}   ·   expire dans {seconds} s"
        if self.clock.cget("text") != text:
            self.clock.configure(text=text, fg=LIVE if plan.ready and not plan.stale and seconds > 20 else GOLD)

    def stage_tick(self):
        plan = self.stage
        if not plan or self.pending and self.pending.kind == "CANCEL":
            return
        now = time.monotonic()
        if now >= plan.until:
            self.failure("Préparation expirée. Aucune application demandée.")
            return
        if not self.stage_matches():
            self.stale_stage()
        elif (not self.pending and not plan.ready and not plan.stale
              and plan.ticket and now >= plan.next_poll):
            self.launch("POLL", f"{plan.revision} {plan.ticket}")
        self.stage_clock()

    def stage_answer(self, request, body):
        plan = self.stage
        if not plan or request.revision != plan.revision:
            raise ValueError("Préparation périmée.")
        if request.kind == "CANCEL":
            ticket, = fields(body, ("ticket",))
            if decimal(ticket, "Ticket", 1) != plan.ticket:
                raise ValueError("Abandon d’une autre préparation.")
            self.drop_stage()
            self.choose()
            self.say("Abandon confirmé. Le spectacle reste inchangé.", LIVE)
            return
        ticket, state, op, revision, amount = fields(body, ("ticket", "state", "op", "revision", "count"))
        ticket = decimal(ticket, "Ticket", 1)
        now = time.monotonic()
        if (now >= plan.until or state not in ("BUILDING", "READY")
                or request.kind == "PREPARE" and state != "BUILDING"
                or request.kind == "POLL" and plan.ticket != ticket
                or op != plan.op or decimal(revision, "Révision") != plan.revision
                or decimal(amount, "Distance", 1, MAX_COUNT) != plan.selected.distance):
            raise ValueError("Calcul périmé ou différent de la demande.")
        self.stage = plan._replace(ticket=ticket, ready=state == "READY", next_poll=now+POLL_DELAY)
        if not self.stage_matches() or plan.stale:
            self.stale_stage()
        elif self.stage.ready:
            self.stage_ready_note()
        else:
            self.say("Calcul en arrière-plan. Le direct reste disponible. Abandonner avant de fermer "
                     "pour libérer la préparation sans attendre son expiration.")

    def save(self):
        if not self.ready():
            return
        if self.section == "POINTS" and self.page.total >= 1023:
            self.say("Limite atteinte. La dernière place est réservée au retour automatique.", GOLD)
            return
        name = self.name.get()
        try:
            raw = encode_name(name)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        if self.section == "POINTS" and any(p.name == name for p in self.page.rows):
            self.say("Ce point existe déjà. Choisir un autre nom pour conserver les deux versions.", GOLD)
            return
        self._name_touched = False
        self.launch("SAVE", f"{self.page.revision} {raw}", point=name)

    def check(self):
        selected = self.selected()
        if self.ready() and self.current_page() and isinstance(selected, Point):
            self.launch("CHECK", encode_name(selected.name), point=selected.name)

    def apply(self):
        if not self.ready() or not self.valid_ticket() or not self.current_page() or self.page.total >= 1024:
            return
        ticket = self.ticket
        details = (f"Restaurer « {ticket.name} » en mémoire ?\n\n"
                   f"Le point contient {count_text(ticket.entries)}. Le moteur crée d’abord un point de retour "
                   "automatique pour l’état actuel. La sauvegarde manuelle reste intacte.\n\n"
                   "Cette action remplace le spectacle et arrête les lectures et les passerelles. "
                   "La pile des opérations à rétablir est effacée.")
        if (self.confirm("Restaurer un point", details) and self.ticket is ticket and self.valid_ticket()):
            self.launch("APPLY", f"{ticket.revision} {ticket.token}", point=ticket.name, entries=ticket.entries)

    def page_answer(self, request, body):
        page = parse_page(body, request.kind, request.start)
        if page.revision < max(self.latest or 0, observed_revision(self.desk, self.process)):
            raise ValueError("Révision antérieure au dernier relevé.")
        prior = self.previous_page
        if page.kind != "POINTS" and prior and page.revision == prior.revision:
            if ((page.past, page.future) != (prior.past, prior.future)
                    or page.kind == prior.kind and page.start == prior.start and page.rows != prior.rows):
                raise ValueError("Historique contradictoire pour cette révision.")
        expected, self.expected = self.expected, None
        if expected and (page.revision != expected.revision or (page.past, page.future) != expected[1:3]):
            raise ValueError("Le relevé a changé après la commande. Vérifier la révision avant toute autre action.")
        self.present(page)
        if expected:
            if expected.point:
                saved = next((row for row in page.rows if row.name == expected.point), None)
                if saved is None:
                    if page.total > len(page.rows):
                        self.say(f"Écriture acquittée. « {expected.point} » ne figure pas sur cette page. "
                                 "Vérifier les autres pages avant de recommencer.", GOLD)
                    else:
                        self.say(f"Point « {expected.point} » absent à la relecture. "
                                 "Contrôler le stockage avant de recommencer.", ERROR)
                    return
                if not saved.size:
                    self.say(f"Point « {expected.point} » vide à la relecture. "
                             "Contrôler le stockage avant de recommencer.", ERROR)
                    return
                if not self._name_touched and self.name.get() == expected.point:
                    self.name.set("")
            self.say(expected.note, LIVE)
        elif page.kind == "POINTS" and page.total >= 1023:
            self.say("La dernière place est réservée au retour automatique." if page.total == 1023 else
                     "Aucune place pour le retour automatique. Restauration indisponible.", GOLD)
        elif page.kind == "POINTS":
            self.say("Les points sont classés par nom. La vérification précède toujours la restauration.")
        elif not page.total:
            self.say("Aucune opération dans cette direction.")
        else:
            self.say("Les opérations les plus proches sont en tête. Toute nouvelle édition efface les rétablissements possibles.")

    def follow_up(self, request, body):
        if not self.page or request.revision != self.page.revision:
            raise ValueError("Révision de départ absente.")
        if request.kind == "CHECK":
            raw, total, token, revision = fields(body, ("name", "entries", "ticket", "revision"))
            if (not self.revision_current() or decode_name(raw) != request.point
                    or decimal(revision, "Révision") != request.revision
                    or not self.selected() or self.selected().name != request.point):
                raise ValueError("Point de retour ou sélection modifiés. Vérifier à nouveau.")
            self.ticket = Ticket(request.point, decimal(total, "Nombre d’opérations", 0, MAX_COUNT),
                                 decimal(token, "Ticket"), request.revision, request.issued+LIFETIME)
            self.clock_tick()
            self.choose()
            self.say("Point vérifié par le moteur. Restaurer arrête les lectures et les passerelles.", GOLD)
            return
        if request.kind == "SAVE":
            raw, revision = fields(body, ("name", "revision"))
            if decode_name(raw) != request.point or decimal(revision, "Révision") != request.revision:
                raise ValueError("La confirmation ne correspond pas au point demandé.")
            if request.revision < observed_revision(self.desk, self.process):
                raise ValueError("Point acquitté pour une ancienne révision. Consulter les points de retour.")
            start = self.page.start if self.section == "POINTS" else 0
            expected = Expected(request.revision, None, None,
                                f"Point « {request.point} » créé. Liste classée par nom.", request.point)
            self.request("POINTS", start, expected)
            return
        revision = request.revision+1
        if request.kind == "APPLY":
            raw, back, current = fields(body, ("name", "back", "revision"))
            name = decode_name(back)
            if (decode_name(raw) != request.point or name == request.point
                    or decimal(current, "Révision") != revision):
                raise ValueError("Restauration non confirmée. Examiner les points de retour.")
            self.back.configure(text=f"Point de retour automatique   ·   {name}", fg=LIVE)
            expected = Expected(revision, request.entries, 0, f"« {request.point} » restauré en mémoire. Lectures arrêtées.")
            direction = "PAST"
        else:
            distance, current = fields(body, ("count", "revision"))
            if (decimal(distance, "Distance", 1, MAX_COUNT) != request.distance
                    or decimal(current, "Révision") != revision):
                raise ValueError("La réponse ne confirme pas la distance et la révision demandées.")
            undo = request.kind == "UNDO"
            delta = -request.distance if undo else request.distance
            past, future = self.page.past+delta, self.page.future-delta
            note = ("Annulation" if undo else "Rétablissement")+f" de {count_text(request.distance)} confirmé."
            expected = Expected(revision, past, future, note)
            direction = self.section
        self.record_revision(revision)
        self.request(direction, expected=expected)

    def failure(self, text, uncertain=False):
        interrupted = self.stage is not None
        self.clear()
        if interrupted:
            self.say(text[:120]+" Un calcul peut rester en mémoire jusqu’à 120 s. Actualiser pour relire.", ERROR)
            return
        suffix = " Vérifier l’état avant de recommencer." if uncertain else " Actualiser pour relire."
        self.say(text[:155]+suffix, ERROR)

    def change_for(self, tag, verb, message):
        change = self._changes.get(tag)
        if change and change.revision <= MAX:
            if verb == "HISTORY":
                prefix = (f"ERR HISTORY #{tag} commande appliquée revision={change.revision} "
                          "mais AUTOSAVE suspendu : ")
                if message.startswith(prefix):
                    return change
            elif (change.kind == ("APPLY" if verb == "LOAD" else verb)
                  and message.endswith(f" revision={change.revision}")):
                return change
        return None

    def applied_error(self, reason, change=None):
        # Une alerte non attribuée impose une relecture, sans importer
        # la révision ni le point de retour d’un autre spectacle.
        if change and change.generation == self._generation:
            self.record_revision(max(self.latest or 0, change.revision))
            back = re.search(r" back=([0-9A-F]{2,128})$", reason)
            if change.kind == "APPLY" and back:
                try:
                    self.back.configure(text="Point de retour automatique   ·   "+decode_name(back[1]), fg=LIVE)
                except ValueError:
                    pass
        self.failure("Commande appliquée mais sauvegarde automatique suspendue. Ne pas renvoyer l’ordre. "
                     "Consulter l’historique et vérifier les points de retour.")

    def receive(self, message):
        head = message.split(" ", 4)
        if len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        result, verb = head[:2]
        own = verb == "HISTORY"
        move = verb in ("UNDO", "REDO", "LOAD") and head[2:3] == ["HISTORY"]
        if not self.connected():
            if not self.closed and (self.stage or self.pending and self.pending.kind == "COMMIT"):
                self.failure("Liaison interrompue. Vérifier le spectacle après reconnexion.", True)
            return own
        if not own and not move:
            if result == "OK" and (verb == "RELEASE" or head[1:3] == ["STOP", "ALL"]):
                if self.ticket or self.pending and self.pending.kind == "CHECK":
                    self.expire()
                    self.choose()
                    self.say("La vérification de restauration a été révoquée.", GOLD)
            elif (result == "OK" and self.stage and verb.startswith("page=")
                  and any(field.startswith("revision=") and field != f"revision={self.stage.revision}"
                          for field in message.split())):
                self.failure("Révision modifiée. Préparation interrompue.")
            elif result == "OK" and edited(head) and (self.page or self.pending):
                self.clear()
                self.say("Spectacle modifié ailleurs. Actualiser avant de choisir une opération.", GOLD)
            elif message.startswith("ERR commande appliquée"):
                self.applied_error(message)
            return False
        request = self.pending
        try:
            index = 2 if own else 3
            if len(head) <= index or not re.fullmatch("#[0-9]{1,20}", head[index]):
                raise ValueError("Numéro de réponse d’historique absent.")
            tag = decimal(head[index][1:], "Numéro de requête")
            change = self.change_for(tag, verb, message)
            if not request or tag != request.tag:
                if any(tag in issued for issued in self._retired):
                    return own
                if change and (change.generation != self._generation
                               or self.latest is not None and change.revision <= self.latest):
                    # Une ancienne réponse ou une révision déjà relue ne
                    # doit pas interrompre le suivi d’un autre ordre.
                    return own
                if move and result == "OK":
                    self.failure("Une opération a été appliquée hors de la demande en cours.")
                elif own and result == "ERR" and "commande appliquée" in message:
                    self.applied_error(message, change)
                elif (own and result == "OK" and self.stage and self.stage.ticket
                      and head[3:] == ["CANCEL", f"ticket={self.stage.ticket}"]
                      and (not request or request.kind == "POLL")):
                    self.pending = None
                    self.drop_stage()
                    self.choose()
                    self.say("Préparation abandonnée ailleurs. Choisir à nouveau les opérations.", GOLD)
                elif (own and result == "OK" and head[3:4] == ["CHECK"]
                      and (self.ticket or request and request.kind == "CHECK")):
                    # Une seule lecture locale peut être en attente. Une réponse
                    # émise pour sa devancière ne doit pas l’annuler à son tour.
                    if request and any(tag in issued for issued in self._issued):
                        return own
                    self.expire()
                    self.choose()
                    self.say("Une autre vérification a remplacé le ticket. Vérifier à nouveau.", GOLD)
                return own
            if result == "ERR":
                reason = message.split(" ", 3)[-1]
                if "commande appliquée" in reason:
                    self.applied_error(reason, change)
                else:
                    self.failure("Demande refusée. "+" ".join(reason.split()), request.kind in MUTATIONS)
                return own
            if len(message) > 32768 or not before_timeout(request.issued, time.monotonic(), TIMEOUT):
                raise ValueError("Réponse trop longue ou hors délai.")
            parts = message.split()
            if len(parts) < 5:
                raise ValueError("Réponse d’historique incomplète.")
            kind = parts[3] if own else "APPLY" if verb == "LOAD" else verb
            if kind != request.reply or own == (kind in ("UNDO", "REDO", "APPLY")):
                raise ValueError("Réponse reçue pour une autre opération.")
            self.pending = None
            if kind in TABS:
                self.page_answer(request, parts[4:])
            elif kind in ("PLAN", "CANCEL"):
                self.stage_answer(request, parts[4:])
            else:
                self.follow_up(request._replace(kind=kind), parts[4:])
            self.controls()
        except ValueError as exc:
            self.failure(str(exc), bool(request and request.kind in MUTATIONS))
        return own

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        process = None if getattr(self.desk, "lost", False) else self.desk.proc
        if process is not None and process.poll() is not None:
            process = None
        if process is not self.process:
            initial = self.process is None and self.latest is None and process is not None
            self.clear()
            self.process = process
            self._generation += 1
            for issued in self._issued:
                remember_tags(self._retired, issued.start, issued.stop)
            self._issued.clear()
            self.latest = self.previous_page = None
            if not initial:
                self.back.configure(text="Les points de retour sont conservés par le moteur.", fg=DIM)
            self.controls()
            if process is not None:
                self.request("PAST")
        if not process:
            self.stats.configure(text="Moteur déconnecté", fg=ERROR)
            self.say("Liaison perdue. Aucun ordre ne sera renvoyé. Vérifier l’historique à la reprise.", ERROR)
        elif self.pending and not before_timeout(self.pending.issued, time.monotonic(), TIMEOUT):
            self.failure("Réponse non reçue. Aucun ordre répété.", self.pending.kind in MUTATIONS)
        elif (self.page and not self.revision_current()
              and (not self.pending or self.pending.kind in ("CHECK", "PREPARE", "POLL"))):
            # Une mutation en vol peut elle-même avoir avancé la révision.
            # Conserver son suivi jusqu’à sa propre réponse ou son échéance.
            self.failure("Le spectacle a changé. Sélection périmée.")
        elif self.stage:
            self.stage_tick()
        else:
            self.clock_tick()
        if not self.closed:
            self.timer = self.win.after(175, self.tick)

    def unmapped(self, event):
        if event.widget == self.win:
            self.cancel()

    def cancel(self):
        """Interruption passive au masquage ou au rappel d’un espace."""
        if self.closed:
            return
        self.cancel_press()
        self.epoch += 1
        self.stale_stage()
        if self.ticket or self.pending and self.pending.kind == "CHECK":
            self.expire()
            self.choose()

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        self.cancel_press()
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.process = self.page = self.previous_page = self.pending = self.expected = self.ticket = None
        self.stage = self.reviewing = self.selection_seen = None
        if self.desk.history is self:
            self.desk.history = None
        if destroy:
            self.win.destroy()
