"""Gestion explicite des ports MIDI. Aucun appel système depuis le pupitre."""
from itertools import count
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple
from unicodedata import category

if __package__:
    from .gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR,
                           desktop_metrics, watch_write)
else:
    from gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR,
                          desktop_metrics, watch_write)

DIRECTION = {"IN": "Entrée", "OUT": "Sortie", "IO": "Entrée et sortie"}
MODES = {"REMOTE": "Télécommandes", "MTC": "Timecode MTC", "CLOCK": "Horloge MIDI",
         "REMOTE+MTC": "Télécommandes + MTC", "REMOTE+CLOCK": "Télécommandes + horloge"}
CLOCKS = {"STOPPED": "À l’arrêt", "WAIT": "Acquisition", "LOCKED": "Calée", "LOST": "Horloge perdue"}
REPLACEMENTS = {"LOAD", "RESTORE", "RECOVER", "RESUME", "STANDBY"}
TAGS = count(time.monotonic_ns())
MAX = 2**64-1
POLL = .5


def number(value, low=0, high=MAX):
    if (not value.isascii() or not value.isdecimal() or len(value) > len(str(high))
            or not low <= int(value) <= high):
        raise ValueError("Nombre MIDI hors limites.")
    return int(value)


def optional(value):
    return None if value == "-" else number(value)


def decoded(text, limit):
    if (not 2 <= len(text) <= 8*limit or len(text) % 2 or not re.fullmatch("[0-9A-F]+", text)):
        raise ValueError("Champ MIDI hexadécimal incomplet.")
    try:
        value = bytes.fromhex(text).decode("utf-8")
    except UnicodeError:
        raise ValueError("Texte MIDI illisible.") from None
    if len(value) > limit or not value.strip() or any(category(c) in ("Cc", "Zl", "Zp") for c in value):
        raise ValueError("Libellé MIDI incorrect.")
    return value


def key(text):
    if not re.fullmatch("[A-Za-z0-9-]{1,256}", decoded(text, 256)):
        raise ValueError("Clé de port incorrecte.")
    return text


def visible(value):
    # Un nom peut contenir un caractère de direction de texte invisible.
    return "".join(c if c.isprintable() else " " for c in value).strip()


def fields(parts, names):
    if len(parts) != len(names):
        raise ValueError("Réponse MIDI incomplète.")
    result = []
    for item, name in zip(parts, names):
        field, separator, value = item.partition("=")
        if field != name or not separator or not value:
            raise ValueError("Champs MIDI manquants ou désordonnés.")
        result.append(value)
    return result


def rows(value, width):
    records = [] if value == "-" else [v.split("@") for v in value.split(",")]
    if len(records) > 8 or any(len(row) != width for row in records):
        raise ValueError("Table MIDI incomplète ou trop longue.")
    return records


class Device(NamedTuple):
    direction: str
    key: str
    name: str


def parse_page(parts, offset, expected_total=None):
    start, following, total, ports = fields(parts, ("start", "next", "total", "ports"))
    total = number(total, 0, 256)
    end = min(offset+8, total)
    page = rows(ports, 3)
    if (number(start) != offset or len(page) != end-offset
            or optional(following) != (end if end < total else None)
            or expected_total is not None and expected_total != total):
        raise ValueError("Page de ports périmée ou incomplète.")
    items = []
    for direction, token, name in page:
        if direction not in DIRECTION:
            raise ValueError("Direction de port inconnue.")
        items.append(Device(direction, key(token), visible(decoded(name, 256)) or "Nom non affichable"))
    return total, items


def master(mode):
    return next((kind for kind in ("MTC", "CLOCK") if mode.endswith(kind)), None)


class Link(NamedTuple):
    direction: str
    source: int
    key: str
    mode: str
    generation: int
    state: str
    packets: int
    size: int
    dropped: int
    errors: int
    fault: str
    age: int | None = None
    sense: bool = False
    invalid: int = 0
    ignored: int = 0
    overflow: int = 0
    clock: str = "-"
    ticks: int = 0
    position: int = 0
    bpm: int | None = None
    resets: int = 0

    @property
    def iid(self):
        return f"{self.direction}-{self.source}-{self.generation}"

    @property
    def label(self):
        return f"{DIRECTION[self.direction]} {self.source}"


class Status(NamedTuple):
    master: str
    links: dict


def parse_link(direction, row):
    if direction == "IN":
        (source, token, mode, generation, state, age, sense, packets, size, dropped, errors,
         invalid, ignored, overflow, clock, ticks, position, bpm, resets, fault) = row
        if mode not in MODES or (clock not in CLOCKS if master(mode) == "CLOCK" else clock != "-"):
            raise ValueError("Mode ou état d’horloge incorrect.")
        if (bpm != "-") != (clock == "LOCKED"):
            raise ValueError("Tempo incohérent avec l’horloge MIDI.")
        extra = (optional(age), bool(number(sense, 0, 1)), number(invalid), number(ignored),
                 number(overflow), clock, number(ticks), number(position),
                 None if bpm == "-" else number(bpm, 1, 2**32-1), number(resets))
    else:
        source, token, generation, state, packets, size, dropped, errors, fault = row
        mode, extra = "", ()
    if state not in ("ON", "FAULT") or (state == "ON") != (fault == "-"):
        raise ValueError("Défaut de liaison mal renseigné.")
    detail = "" if fault == "-" else visible(decoded(fault, 128))
    return Link(direction, number(source, 1, 65535), key(token), mode, number(generation, 1), state,
                number(packets), number(size), number(dropped), number(errors), detail, *extra)


def parse_status(parts):
    clock, inputs, outputs = fields(parts, ("master", "inputs", "outputs"))
    links, generations, expected = {}, set(), "-"
    for direction, table, width in (("IN", inputs, 20), ("OUT", outputs, 9)):
        previous, keys = 0, set()
        for record in rows(table, width):
            link = parse_link(direction, record)
            if link.source <= previous or link.key in keys or link.generation in generations:
                raise ValueError("Source, port ou génération MIDI ambiguë.")
            previous = link.source
            keys.add(link.key)
            generations.add(link.generation)
            links[link.iid] = link
            kind = master(link.mode)
            if kind and link.state == "ON":
                if expected != "-":
                    raise ValueError("Plusieurs maîtres temporels MIDI.")
                expected = f"{kind}@{link.source}"
    if clock != expected:
        raise ValueError("Maître temporel MIDI incohérent.")
    return Status(clock, links)


class Plan(NamedTuple):
    verb: str
    direction: str
    source: int
    key: str
    mode: str
    generation: int
    epoch: int

    def command(self):
        if self.verb == "OFF":
            return f"MIDI OFF {self.direction} {self.source} {self.generation}"
        if self.verb == "INPUT":
            return f"MIDI INPUT {self.source} {self.key} {self.mode}"
        return f"MIDI OUTPUT {self.source} {self.key}"

    def acknowledged(self, parts, high):
        if self.verb == "OFF":
            if parts != [self.direction, str(self.source)]:
                raise ValueError("La fermeture reçue vise une autre liaison.")
            return self
        if self.verb == "INPUT":
            prefix = [str(self.source), f"mode={self.mode}"]
        else:
            prefix = [str(self.source)]
        if parts[:-1] != prefix:
            raise ValueError("L’activation reçue vise une autre liaison.")
        generation, = fields(parts[-1:], ("generation",))
        return self._replace(generation=number(generation, high+1))


class Pending(NamedTuple):
    verb: str
    tag: int | None
    deadline: float
    passive: bool


def panel(parent, bg=PANEL):
    return tk.Frame(parent, bg=bg, padx=10, pady=8)


def row(parent):
    item = tk.Frame(parent, bg=parent["bg"])
    item.pack(fill="x", pady=3)
    return item


def label(parent, text="", fg=DIM, size=13, side="left", **kwargs):
    widget = tk.Label(parent, text=text, bg=parent["bg"], fg=fg, justify="left", anchor="w",
                      font=("Helvetica", size, "bold"), **kwargs)
    widget.pack(side=side, padx=(0, 5))
    return widget


def button(parent, title, fn, side="left"):
    widget = ttk.Button(parent, text=title, command=fn)
    widget.pack(side=side, padx=2)
    return widget


def tree(parent, columns, height):
    frame = tk.Frame(parent, bg=parent["bg"])
    frame.pack(expand=True, fill="both", pady=5)
    names = [item[0] for item in columns]
    view = ttk.Treeview(frame, columns=names, show="headings", height=height, selectmode="browse",
                        style="MidiPorts.Treeview")
    for name, width, stretch in columns:
        view.heading(name, text=name)
        view.column(name, width=width, minwidth=35, stretch=stretch, anchor="w")
    scroll = ttk.Scrollbar(frame, command=view.yview)
    view.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    view.pack(expand=True, fill="both")
    return view


def enable(widget, enabled):
    widget.configure(state="normal" if enabled else "disabled")


class MidiPorts:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=10)
        self.win.title("GrandFA   /   Ports MIDI")
        self.win.geometry("1130x738")
        self.win.minsize(1050, 670)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.process = self.timer = self.pending = self.intent = self.expected = None
        self.closed = self.ready = self.confirming = False
        self.view = Status("-", {})
        self.high = self.epoch = self.next_poll = 0
        self.ports, self.partial, self.total = {}, [], None
        self.source = tk.StringVar(self.win, "1")
        self.direction = tk.StringVar(self.win)
        self.mode = tk.StringVar(self.win, MODES["REMOTE"])
        self.build()
        for variable in (self.source, self.direction, self.mode):
            watch_write(self.win, variable, self.controls)
        self.tick()

    def build(self):
        top = row(self.win)
        label(top, "PORTS MIDI", LIVE, 17)
        self.connection = label(top, "Liaison en attente", GOLD)
        self.refresh_button = button(top, "Relire l’état", self.refresh, "right")
        self.tally = label(top, fg=INK, side="right")
        self.info = tk.Label(self.win, text="", bg=BG, fg=DIM, height=2, anchor="w", justify="left",
                             wraplength=973, font=("Helvetica", 13, "bold"))
        self.info.pack(side="bottom", fill="x", pady=(5, 0))
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=(6, 0))
        left = panel(body)
        left.pack(side="left", fill="y", padx=(0, 9))
        right = panel(body)
        right.pack(fill="both", expand=True)
        ttk.Style(self.win).configure("MidiPorts.Treeview", rowheight=23, font=("Helvetica", 12))
        header = row(left)
        label(header, "PORTS DU POSTE", LIVE)
        self.forget_button = button(header, "Effacer la liste", self.forget, "right")
        self.scan_button = button(header, "Rechercher", self.discover, "right")
        self.scan_info = label(row(left), "Aucune recherche lancée.", size=12)
        self.catalog = tree(left, (("Nº", 36, False), ("Sens", 112, False), ("Nom local", 250, True)), 8)
        self.catalog.bind("<<TreeviewSelect>>", self.choose)
        label(row(left), "NOUVELLE LIAISON", LIVE)
        edit = row(left)
        self.dir_box = ttk.Combobox(edit, textvariable=self.direction, width=12, state="readonly")
        self.dir_box.pack(side="left", padx=(0, 12))
        label(edit, "Source")
        self.number = ttk.Entry(edit, textvariable=self.source, width=7)
        self.number.pack(side="left")
        line = row(left)
        label(line, "Mode d’entrée")
        self.mode_box = ttk.Combobox(line, textvariable=self.mode, values=tuple(MODES.values()),
                                    state="readonly", width=28)
        self.mode_box.pack(side="left")
        self.proposal = label(row(left), size=12, height=3, wraplength=390)
        self.open_button = button(row(left), "Activer la liaison…", self.activate)
        label(row(left), "Une entrée active peut commander le spectacle. Aucune sortie ne reçoit de retour automatique.",
              GOLD, 12, height=3, wraplength=390)
        head = row(right)
        label(head, "LIAISONS DU MOTEUR", LIVE)
        self.master = label(head, "Horloge libre", INK, 12, side="right")
        self.sessions = tree(right, (("Source", 98, False), ("Mode", 116, True), ("État", 116, True),
                                     ("Paquets", 80, True), ("Pertes", 66, True), ("Erreurs", 65, True)), 9)
        self.sessions.tag_configure("fault", foreground="#ffacac", background="#4e272c")
        self.sessions.bind("<<TreeviewSelect>>", self.details)
        diag = row(right)
        label(diag, "DIAGNOSTIC", LIVE)
        self.off_button = button(diag, "Déconnecter…", self.remove, "right")
        holder = row(right)
        self.detail = tk.Canvas(holder, background=FIELD, highlightthickness=0, height=140, width=480)
        scroll = ttk.Scrollbar(holder, command=self.detail.yview)
        self.detail.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.detail.pack(side="left", fill="x", expand=True)
        self.detail.bind("<Configure>", self.details)
        label(row(right), "Fermer cette fenêtre laisse les ports dans leur état actuel.", GOLD, 12,
              height=2, wraplength=495)
        self.controls()
        self.details()

    def say(self, message, color=DIM):
        self.info.configure(text=message, fg=color)

    def selected_device(self):
        picked = self.catalog.selection()
        return self.ports.get(picked[0]) if picked else None

    def selected_link(self):
        picked = self.sessions.selection()
        return self.view.links.get(picked[0]) if picked else None

    def choose(self, _=None):
        device = self.selected_device()
        choices = [DIRECTION[k] for k in ("IN", "OUT") if device and device.direction in (k, "IO")]
        self.dir_box.configure(values=choices)
        self.direction.set(choices[0] if len(choices) == 1 else "")
        self.controls()

    def proposal_for(self, verb):
        if verb == "OFF":
            link = self.selected_link()
            if not link:
                raise ValueError("Sélectionner une liaison pour la déconnecter.")
            return Plan(verb, link.direction, link.source, link.key, link.mode, link.generation, self.epoch)
        device = self.selected_device()
        if not device:
            raise ValueError("Rechercher les ports du poste puis sélectionner un périphérique.")
        direction = next((k for k in ("IN", "OUT") if DIRECTION[k] == self.direction.get()), "")
        if not direction or device.direction not in (direction, "IO"):
            raise ValueError("Choisir le sens de la liaison.")
        try:
            source = number(self.source.get(), 1, 65535)
        except ValueError:
            raise ValueError("Source attendue de 1 à 65 535.") from None
        mode = ""
        if direction == "IN":
            mode = next((k for k, text in MODES.items() if text == self.mode.get()), "")
            if not mode:
                raise ValueError("Sélectionner un mode d’entrée.")
        links = [link for link in self.view.links.values() if link.direction == direction]
        if len(links) >= 8:
            raise ValueError("Huit liaisons dans ce sens. Déconnecter un port avant tout ajout.")
        if any(link.source == source or link.key == device.key for link in links):
            raise ValueError("Port ou numéro déjà attribué dans ce sens. Déconnecter la liaison existante.")
        if master(mode) and self.view.master != "-":
            raise ValueError("Un maître temporel MIDI est déjà actif. Le déconnecter avant de changer.")
        return Plan("INPUT" if direction == "IN" else "OUTPUT", direction, source, device.key,
                    mode, 0, self.epoch)

    def busy(self):
        return self.confirming or self.pending and not self.pending.passive

    def controls(self, *_):
        if self.closed:
            return
        free = self.process is not None and not self.busy()
        available = free and self.ready
        enable(self.refresh_button, free)
        enable(self.scan_button, available)
        enable(self.forget_button, not self.busy() and self.ports)
        enable(self.off_button, available and self.selected_link())
        self.mode_box.configure(state="readonly" if self.direction.get() == DIRECTION["IN"] else "disabled")
        try:
            plan = self.proposal_for("OPEN")
        except ValueError as exc:
            enable(self.open_button, False)
            self.proposal.configure(text=str(exc), fg=DIM if not self.selected_device() else GOLD)
        else:
            enable(self.open_button, available)
            mode = MODES.get(plan.mode, "Sortie sans émission automatique")
            self.proposal.configure(text=f"{DIRECTION[plan.direction]} {plan.source}   ·   {mode}", fg=INK)
        if self.process is None:
            state, color = "Moteur déconnecté", ERROR
        elif self.pending and not self.pending.passive:
            state, color = ("Contrôle du moteur…" if self.pending.tag is not None else "Opération en cours…"), GOLD
        elif not self.ready:
            state, color = "État à relire", GOLD
        else:
            state, color = "État reçu", LIVE
        self.connection.configure(text=state, fg=color)

    def present(self, view):
        for link in view.links.values():
            prior = self.view.links.get(link.iid)
            if link.generation <= self.high and (not prior or link.key != prior.key or link.mode != prior.mode
                                                or prior.state == "FAULT" and link.state != "FAULT"):
                raise ValueError("Génération MIDI périmée. Relire l’état du moteur.")
        self.high = max([self.high] + [link.generation for link in view.links.values()])
        self.view = view
        self.ready = True
        self.next_poll = time.monotonic() + POLL
        for item in self.sessions.get_children():
            if item not in view.links:
                self.sessions.delete(item)
        inputs = faults = 0
        for i, (item, link) in enumerate(view.links.items()):
            inputs += link.direction == "IN"
            faults += link.state == "FAULT"
            role = {"REMOTE": "Commandes", "REMOTE+MTC": "Cmd + MTC", "REMOTE+CLOCK": "Cmd + horl.",
                    "CLOCK": "Horloge", "MTC": "MTC", "": "Sortie"}[link.mode]
            alarm = link.state == "FAULT" or link.clock == "LOST"
            state = "Défaut" if link.state == "FAULT" else CLOCKS.get(link.clock, "Ouverte")
            values = (link.label, role, state, link.packets, link.dropped, link.errors)
            tags = ("fault",) if alarm else ()
            if self.sessions.exists(item):
                self.sessions.item(item, values=values, tags=tags)
                self.sessions.move(item, "", i)
            else:
                self.sessions.insert("", i, iid=item, values=values, tags=tags)
        title = f"Entrées {inputs}/8   ·   Sorties {len(view.links)-inputs}/8"
        self.tally.configure(text=title + (f"   ·   Défauts {faults}" if faults else ""), fg=ERROR if faults else INK)
        if view.master == "-":
            self.master.configure(text="Aucun maître MIDI")
        else:
            kind, source = view.master.split("@")
            self.master.configure(text=f"Maître   ·   {MODES[kind]}   ·   {source}")
        self.details()

    def details(self, _=None):
        if self.closed:
            return
        link = self.selected_link()
        text, alarm, tag = [], "", "on"
        if not link:
            text.append("Sélectionner une liaison pour afficher ses compteurs et l’état du pilote."
                        if self.view.links else "Aucune liaison MIDI à afficher.")
        else:
            device = self.ports.get(link.key)
            name = device.name if device else "Nom local non consulté"
            text.append(f"{link.label}   ·   génération {link.generation}   ·   {name}")
            text.append(f"{link.packets} paquets   ·   {link.size} octets   ·   {link.dropped} pertes   ·   "
                        f"{link.errors} erreurs")
            if link.direction == "IN":
                age = "Aucun paquet reçu" if link.age is None else f"Dernier paquet il y a {link.age} ms"
                text.append(f"{age}   ·   Active Sensing {'actif' if link.sense else 'inactif'}")
                text.append(f"Invalides {link.invalid}   ·   Ignorés {link.ignored}   ·   Débordements {link.overflow}"
                            f"   ·   Réinitialisations {link.resets}")
                if link.clock in CLOCKS:
                    bpm = "—" if link.bpm is None else f"{link.bpm/1000:.3f}".replace(".", ",")
                    text.append(f"{CLOCKS[link.clock]}   ·   {bpm} BPM   ·   {link.ticks} impulsions   ·   "
                                f"{link.position} ms")
            if link.fault:
                tag, alarm = "fault", f"Défaut terminal. {link.fault}. Déconnecter avant une nouvelle activation."
            elif link.clock == "LOST":
                tag, alarm = "warn", "Horloge perdue. Position gelée jusqu’à un nouveau départ ou une reprise."
            elif link.direction == "OUT":
                alarm = "Sortie ouverte. Aucun renvoi automatique vers l’entrée."
            else:
                alarm = f"Entrée ouverte   ·   {MODES[link.mode]}"
        if not self.ready and link:
            tag, alarm = "warn", "Dernier état mémorisé. Relire les liaisons avant toute action."
        width = self.detail.winfo_width()
        width = width - 20 if width > 30 else 460
        self.detail.delete("all")
        self.detail.create_text(10, 6, width=width, text="\n".join(text), anchor="nw", fill=INK,
                                font=("Helvetica", 13), tags="description")
        if alarm:
            self.detail.create_text(10, self.detail.bbox("all")[3]+3, width=width, text=alarm,
                                    anchor="nw", fill={"fault": ERROR, "warn": GOLD, "on": LIVE}[tag],
                                    font=("Helvetica", 13, "bold"), tags="alarm")
        self.detail.configure(scrollregion=(0, 0, width+20, self.detail.bbox("all")[3]+7))
        self.controls()

    def clear_ports(self):
        self.epoch += 1
        self.partial, self.total, self.ports = [], None, {}
        self.catalog.delete(*self.catalog.get_children())
        self.scan_info.configure(text="Aucune liste locale. Lancer une recherche pour choisir un port.")
        self.choose()

    def forget(self):
        if not self.closed and not self.busy():
            self.clear_ports()
            self.details()
            self.say("Liste locale effacée. Les liaisons du moteur restent inchangées.")

    def reset(self):
        self.pending = self.intent = self.expected = None
        self.high = 0
        self.view = Status("-", {})
        self.ready = False
        self.sessions.delete(*self.sessions.get_children())
        self.tally.configure(text="")
        self.master.configure(text="")
        self.clear_ports()
        self.details()

    def connected(self):
        if self.closed or self.desk.closing:
            return False
        process = self.desk.proc
        if process is not None and process.poll() is not None:
            process = None
        if process is self.process:
            return process is not None
        self.process = process
        self.reset()
        if process is None:
            self.say("Liaison au moteur perdue. Vérifier l’état des ports après reconnexion.", ERROR)
        else:
            self.say("Seules les liaisons du moteur sont consultées. Rechercher interroge les ports du poste.")
            self.query()
        return False

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        if self.connected():
            now = time.monotonic()
            if self.pending and now >= self.pending.deadline:
                self.fail("Réponse manquante. Relire l’état du moteur. Aucun ordre ne sera répété.")
            elif (not self.pending and self.ready and not self.confirming and self.view.links
                  and now >= self.next_poll):
                self.query(passive=True)
        if not self.closed:
            self.timer = self.win.after(125, self.tick)

    def send(self, verb, line, tag=None, passive=False):
        self.pending = Pending(verb, tag, time.monotonic() + (6 if verb != "STATUS" else 4), passive)
        self.controls()
        self.desk.dispatch(line)

    def query(self, passive=False):
        tag = next(TAGS) & MAX
        self.send("STATUS", f"MIDI STATUS {tag}", tag, passive)

    def refresh(self):
        if self.connected() and not self.busy():
            self.say("Relecture des liaisons du moteur sans recherche de périphériques.")
            self.query()

    def discover(self):
        if not self.connected() or self.busy() or not self.ready:
            return
        self.clear_ports()
        self.details()
        self.scan_info.configure(text="Recherche demandée sur ce poste…")
        tag = next(TAGS) & MAX
        self.send("LIST", f"MIDI LIST {tag}", tag)

    def page(self, parts, tag):
        self.total, page = parse_page(parts, len(self.partial), self.total)
        self.partial.extend(page)
        n = len(self.partial)
        if len({port.key for port in self.partial}) != n:
            raise ValueError("Clé de port en double dans l’inventaire.")
        if n < self.total:
            self.scan_info.configure(text=f"Chargement de la liste   ·   {n} / {self.total}")
            self.send("LIST", f"MIDI LIST {tag} {n}", tag)
            return
        self.ports = {port.key: port for port in self.partial}
        self.partial = []
        for i, port in enumerate(self.ports.values(), 1):
            self.catalog.insert("", "end", iid=port.key, values=(i, DIRECTION[port.direction], port.name))
        self.scan_info.configure(text=f"{n} ports sur ce poste. Actualiser après un branchement."
                                 if n else "Aucun port MIDI détecté sur ce poste.")
        self.say("Inventaire local terminé. Aucun port activé.")
        self.query()

    def activate(self):
        self.confirm("OPEN")

    def remove(self):
        self.confirm("OFF")

    def confirm(self, verb):
        if not self.connected() or not self.ready or self.busy():
            return
        try:
            plan = self.proposal_for(verb)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        device = self.ports.get(plan.key)
        title = f"{DIRECTION[plan.direction]} {plan.source}"
        if device:
            ordinal = self.catalog.index(plan.key) + 1
            title += f"   ·   Port {ordinal}   ·   {device.name}"
        if verb == "OFF":
            question = f"Déconnecter cette liaison de génération {plan.generation} ?"
        elif plan.direction == "OUT":
            question = "Ouvrir cette sortie physique ? Aucun message ne sera envoyé par cette fenêtre."
        else:
            question = (f"Ouvrir cette entrée physique en mode {MODES[plan.mode]} ? "
                        "Les messages reçus peuvent agir immédiatement sur le spectacle.")
            if master(plan.mode):
                question += " Le timecode doit être à l’arrêt. TC STOP déconnectera cette entrée."
        self.confirming = True
        self.controls()
        try:
            answer = messagebox.askyesno("Ports MIDI du poste", f"{title}\n\n{question}",
                                         parent=self.win, default="no", icon="warning")
        finally:
            self.confirming = False
            self.controls()
        if not answer or not self.connected() or not self.ready or self.busy():
            return
        self.intent = plan
        self.say("Vérification de la liaison avant l’opération…", GOLD)
        self.query()

    def validate_action(self):
        plan = self.intent
        if self.proposal_for(plan.verb) != plan:
            raise ValueError("Sélection modifiée. Opération abandonnée.")
        self.send(plan.verb, plan.command())

    def acknowledge(self, parts):
        self.expected = self.intent.acknowledged(parts, self.high)
        self.intent = None
        self.query()

    def verify_action(self):
        plan, self.expected = self.expected, None
        iid = f"{plan.direction}-{plan.source}-{plan.generation}"
        link = self.view.links.get(iid)
        if plan.verb == "OFF":
            if link:
                raise ValueError("Déconnexion non confirmée par le moteur.")
            self.say(f"{DIRECTION[plan.direction]} {plan.source} déconnectée.", LIVE)
            return
        if not link or (link.mode, link.key) != (plan.mode, plan.key):
            raise ValueError("Le relevé ne confirme pas le port activé.")
        self.sessions.selection_set(iid)
        self.sessions.focus(iid)
        self.sessions.see(iid)
        self.details()
        if link.fault:
            self.say("Défaut à l’ouverture. Consulter le diagnostic puis déconnecter la liaison.", ERROR)
        else:
            self.say(f"{link.label} activée. Aucune émission automatique.", LIVE)

    def fail(self, reason):
        self.ready = False
        self.pending = self.intent = self.expected = None
        self.clear_ports()
        self.details()
        self.say(reason, ERROR)

    def receive(self, message):
        parts = message.split()
        if len(parts) < 2 or parts[0] not in ("OK", "ERR"):
            return False
        if self.closed or self.desk.closing:
            return parts[1] == "MIDI"
        if parts[0] == "OK" and parts[1] in REPLACEMENTS:
            if self.connected():
                self.reset()
                self.say("Spectacle remplacé. Relire les ports du poste pour toute nouvelle liaison.", GOLD)
                self.query()
            return False
        if parts[1] != "MIDI":
            return False
        if not self.connected():
            return True
        request = self.pending
        verb = parts[2] if len(parts) > 2 else ""
        if verb in ("STATUS", "LIST"):
            if not request or request.verb != verb:
                return True
            if len(parts) < 4 or not re.fullmatch("#[0-9]{1,20}", parts[3]):
                self.fail("Numéro de lecture MIDI manquant ou invalide. Relire les liaisons.")
                return True
            if parts[3] != f"#{request.tag}":
                return True
        elif verb in ("INPUT", "OUTPUT", "OFF"):
            if not request or request.verb != verb:
                if parts[0] == "OK":
                    self.reset()
                    self.say("Configuration MIDI modifiée. Vérifier le nouveau relevé.", GOLD)
                    self.query()
                return True
        elif verb in ("SEND", "NOTE") or not request:
            return True
        else:
            self.fail("Réponse MIDI sans opération identifiable. Relire les liaisons.")
            return True
        try:
            if time.monotonic() >= request.deadline:
                raise ValueError("Réponse MIDI périmée. Relire les liaisons.")
            if len(message) > 65536:
                raise ValueError("Réponse MIDI trop longue.")
            if parts[0] == "ERR":
                detail = visible(" ".join(parts[4:] if request.tag is not None else parts[3:]))[:180]
                raise ValueError(f"Opération refusée. {detail} Relire les liaisons.")
            self.pending = None
            if verb == "LIST":
                self.page(parts[4:], request.tag)
            elif verb == "STATUS":
                self.present(parse_status(parts[4:]))
                if self.intent:
                    self.validate_action()
                elif self.expected:
                    self.verify_action()
            else:
                self.acknowledge(parts[3:])
        except ValueError as exc:
            self.fail(str(exc))
        return True

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.ports, self.partial, self.view = {}, [], Status("-", {})
        self.pending = self.intent = self.expected = self.process = None
        if self.desk.midi_ports is self:
            self.desk.midi_ports = None
        if destroy:
            self.win.destroy()
