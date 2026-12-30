"""Ports unicast OSC et ArtTimeCode. Le moteur reste seul propriétaire des sockets."""
from ipaddress import IPv4Address
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _label, _row,
                           number, watch_write)
    from .net_dmx import (MAX, TAGS, POLL, STATES, REPLACEMENTS, Order, PortsDialog,
                          enable, pair_addresses, rate, take)
    from .remotes import Binding, parse_list
else:
    from gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _label, _row,
                          number, watch_write)
    from net_dmx import (MAX, TAGS, POLL, STATES, REPLACEMENTS, Order, PortsDialog,
                         enable, pair_addresses, rate, take)
    from remotes import Binding, parse_list

PROTOCOLS = {"OSC": "OSC", "ART": "ArtTimeCode"}
FAULTS = {"IO": "Erreur d’entrée ou de sortie", "STALE": "Entrée OSC périmée",
          "OVERFLOW": "File des commandes OSC saturée"}
FORM = ("slot", "protocol", "source", "local", "prefix", "local_port", "peer", "peer_port", "stream")
METRICS = ("Reçus", "Émis", "Appliqués", "Refusés", "Invalides", "Étrangers",
           "Doublons", "Échos", "Périmés", "Écartés", "Erreurs")


class Spec(NamedTuple):
    slot: int
    protocol: str
    source: int
    local: str
    prefix: int
    local_port: int
    peer: str
    peer_port: int
    stream: int | None

    @property
    def local_socket(self):
        return f"{self.local}:{self.local_port}"

    @property
    def remote_socket(self):
        return f"{self.peer}:{self.peer_port}"

    @property
    def path(self):
        return f"{self.remote_socket}  →  {self.local_socket}"

    @property
    def label(self):
        suffix = "" if self.stream is None else f"   ·   Flux {self.stream}"
        return f"Nº {self.slot}   ·   {PROTOCOLS[self.protocol]}   ·   Source {self.source}{suffix}"

    def wire(self):
        suffix = "" if self.stream is None else f" {self.stream}"
        return (f"{self.slot} {self.protocol} {self.source} {self.local}/{self.prefix}:{self.local_port} "
                f"{self.remote_socket}{suffix}")

    def as_form(self):
        data = dict(zip(FORM, map(str, self)))
        data.update(protocol=PROTOCOLS[self.protocol], stream="" if self.stream is None else str(self.stream))
        return data


def checked_spec(slot, protocol, source, local, prefix, local_port, peer, peer_port, stream):
    slot = number(slot, "Ligne", 1, 8)
    source = number(source, "Source", 1)
    if protocol == "ART":
        stream = number(stream, "Flux ArtTimeCode", 0, 255)
    elif protocol == "OSC" and stream == "-":
        stream = None
    else:
        raise ValueError("Protocole inconnu ou numéro de flux inattendu.")
    prefix, local_port, peer_port = pair_addresses(local, prefix, local_port, peer, peer_port)
    return Spec(slot, protocol, source, local, prefix, local_port, peer, peer_port, stream)


def form_spec(values):
    data = values.copy()
    if data["protocol"] == PROTOCOLS["ART"]:
        data["protocol"] = "ART"
    elif data["protocol"] == PROTOCOLS["OSC"]:
        data["stream"] = "-"
    else:
        raise ValueError("Choisir OSC ou ArtTimeCode dans la liste.")
    return checked_spec(**data)


def conflicts(a, b):
    if a.slot == b.slot:
        return "numéro de ligne répété"
    if a.source == b.source:
        return "cette source est déjà utilisée"
    if a.local_socket == b.local_socket:
        return "adresse et port locaux déjà utilisés"
    if a.local == b.local and a.prefix != b.prefix:
        return "préfixes différents pour la même interface locale"
    if (a.local_socket == b.remote_socket or a.remote_socket == b.local_socket
            or a.local == b.peer and not IPv4Address(a.local).is_loopback
            or a.peer == b.local and not IPv4Address(a.peer).is_loopback):
        return "le pair de l’une est un point local de l’autre"
    return ""


def check_slots(specs):
    for i, candidate in enumerate(specs):
        for previous in specs[:i]:
            reason = conflicts(previous, candidate)
            if reason:
                raise ValueError(f"Conflit des lignes {previous.slot} et {candidate.slot}. {reason.capitalize()}.")


class Counts(NamedTuple):
    received: int
    sent: int
    applied: int
    refused: int
    invalid: int
    foreign: int
    duplicate: int
    echo: int
    stale: int
    dropped: int
    errors: int

    @property
    def alerts(self):
        return sum(self[3:6]) + sum(self[8:])


class Port(NamedTuple):
    spec: Spec
    generation: int
    state: str
    age: int | None
    position: int | None
    counts: Counts
    fault: str

    @property
    def identity(self):
        return self.spec, self.generation, self.state

    @property
    def packets(self):
        return self.counts.received

    @property
    def can_send(self):
        return self.spec.protocol == "OSC" and self.state == "ARMED"


class Snapshot(NamedTuple):
    revision: int
    slots: dict

    @property
    def master(self):
        return next((p for p in self.slots.values() if p.spec.protocol == "ART" and p.state != "READY"), None)


class Feedback(NamedTuple):
    identity: tuple
    show: int
    route: Binding
    previous: int


def parse_port(row, revision):
    fields = row.split("@")
    if len(fields) != 22:
        raise ValueError("Ligne de port incomplète.")
    slot, protocol, source, local, peer, stream, generation, state, age, position = fields[:10]
    address, slash, suffix = local.partition("/")
    prefix, colon, local_port = suffix.partition(":")
    remote, separator, peer_port = peer.partition(":")
    if not slash or not colon or not separator:
        raise ValueError("Adresse de port incomplète.")
    spec = checked_spec(slot, protocol, source, address, prefix, local_port, remote, peer_port, stream)
    generation = number(generation, "Génération", 0, revision)
    if state not in STATES or (state != "READY" and not generation):
        raise ValueError("État ou génération de port incorrect.")
    fault = fields[-1]
    if (fault not in FAULTS if state == "FAULT" else fault != "-"):
        raise ValueError("État de défaut incohérent.")
    if protocol == "OSC" and position != "-":
        raise ValueError("Position de timecode inattendue sur une ligne OSC.")
    position = None if position == "-" else number(position, "Position", 0, 86399999)
    age = None if age == "-" else number(age, "Âge", 0, MAX)
    counts = Counts(*(number(item, "Compteur", 0, MAX) for item in fields[10:-1]))
    return Port(spec, generation, state, age, position, counts, fault)


def parse_status(parts):
    if len(parts) != 2:
        raise ValueError("Relevé des ports incomplet.")
    revision = number(take(parts[0], "revision"), "Révision", 0, MAX)
    payload = take(parts[1], "slots")
    rows = payload.split(",") if payload != "-" else []
    if len(rows) > 8:
        raise ValueError("Limite de 8 lignes dépassée.")
    ports = [parse_port(row, revision) for row in rows]
    check_slots([port.spec for port in ports])
    if sum(p.spec.protocol == "ART" and p.state != "READY" for p in ports) > 1:
        raise ValueError("Plusieurs maîtres ArtTimeCode dans un même relevé.")
    return Snapshot(revision, {p.spec.slot: p for p in ports})


def parse_bindings(parts):
    if not 1 <= len(parts) <= 65:
        raise ValueError("Relevé de liaisons incomplet ou trop long.")
    show = number(take(parts[0], "show"), "Révision du spectacle", 0, MAX)
    try:
        routes = parse_list(parts[1:])
    except ValueError:
        raise ValueError("Liaison OSC illisible. Relire les liaisons.") from None
    if any(route.midi for route in routes.values()):
        raise ValueError("Liaison non OSC dans le relevé.")
    return show, routes


def clock(ms):
    if ms is None:
        return "—"
    seconds, part = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{part:03}"


def label(parent, text="", color=DIM, size=13, **options):
    item = _label(parent, text, color, -size, anchor="w", justify="left", **options)
    item.pack(side="left", padx=(0, 6))
    return item


def button(parent, text, callback):
    item = ttk.Button(parent, text=text, command=callback, width=0, style="OscPorts.TButton")
    item.pack(side="left", padx=(0, 5), ipady=5)
    return item


def entry(parent, var, width, options=(), stretch=False):
    config = {"width": width, "textvariable": var, "font": ("Helvetica", -14)}
    item = (ttk.Combobox(parent, **config, state="readonly", values=options) if options
            else ttk.Entry(parent, **config))
    item.pack(side="left", padx=(0, 9), ipady=4, expand=stretch, fill="x" if stretch else "none")
    return item


class OscPorts(PortsDialog):
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=8)
        self.win.title("GrandFA   /   Ports OSC et ArtTimeCode")
        self.win.geometry("980x640")
        self.win.minsize(920, 600)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Unmap>", self.unmap)
        self.closed = self.ready = self.loading = self.checked = False
        self.process = self.pending = self.timer = None
        self.stage = self.sending = self.expected = None
        self.selected = self.original = None
        self.view = Snapshot(0, {})
        self.rates = {}
        self.last = self.next_poll = 0
        self.form = {key: tk.StringVar(self.win) for key in FORM}
        self.choice = tk.StringVar(self.win)
        self.show = self.binding_key = self.query_key = None
        self.routes = {}
        self.initial = {}
        self.build()
        self.load(None)
        for variable in (*self.form.values(), self.choice):
            watch_write(self.win, variable, self.changed)
        self.tick()

    def build(self):
        style = ttk.Style(self.win)
        style.configure("OscPorts.TButton", font=("Helvetica", -13), padding=(7, 2))
        style.configure("OscPorts.Treeview", rowheight=22, font=("Helvetica", -13))
        style.configure("OscPorts.Treeview.Heading", font=("Helvetica", -12, "bold"))
        style.configure("OscPorts.TNotebook.Tab", font=("Helvetica", -13, "bold"))
        head = _row(self.win, 1)
        label(head, "OSC  /  ART TIMECODE", LIVE, 16)
        self.status = label(head, "État en attente", GOLD)
        self.halt = tk.Label(head, text="TOUT COUPER", fg=BG, bg=ERROR, padx=10, pady=6, cursor="hand2",
                             font=("Helvetica", -14, "bold"), takefocus=True, highlightthickness=2,
                             highlightcolor=INK, highlightbackground=ERROR)
        self.halt.pack(side="right", padx=(5, 0))
        for sequence in ("<Button-1>", "<Return>", "<space>"):
            self.halt.bind(sequence, self.emergency)
        self.refresh = button(head, "Actualiser", self.read)
        self.refresh.pack_configure(side="right")
        self.tally = label(head, color=INK, size=12)
        label(_row(self.win, 0), "Tout couper arrête et retire les huit lignes OSC et ArtTimeCode."
              " Fermer la fenêtre laisse les ports en place.", GOLD, 12)
        foot = tk.Frame(self.win, bg=PANEL, padx=7, pady=3)
        foot.pack(side="bottom", fill="x", pady=(3, 0))
        actions = tk.Frame(foot, bg=PANEL)
        actions.pack(side="right")
        self.confirm = button(actions, "Confirmer", self.commit)
        self.abort = button(actions, "Annuler", self.cancel)
        self.question = label(foot, "", INK, 13, height=4, wraplength=605)
        self.notice = _label(self.win, "", DIM, -13, anchor="w", justify="left", height=2, wraplength=868)
        self.notice.pack(side="bottom", fill="x")

        holder = tk.Frame(self.win, bg=PANEL)
        holder.pack(fill="both", expand=True, pady=(5, 0))
        columns = (("Nº", 40), ("Protocole", 109), ("Source", 64), ("Flux", 49), ("État", 76), ("Âge ms", 73),
                   ("Position reçue", 122), ("Reçus", 74), ("Appliqués", 86), ("Émis", 68), ("Alertes", 64))
        self.table = ttk.Treeview(holder, columns=[n for n, _ in columns], show="headings", height=5,
                                  selectmode="browse", style="OscPorts.Treeview")
        for name, width in columns:
            self.table.column(name, width=width, minwidth=32, anchor="center")
            self.table.heading(name, text=name)
        self.table.tag_configure("alarm", foreground="#ffacac", background="#4e272c")
        self.table.tag_configure("warning", foreground="#ffce85", background="#42311d")
        scroll = ttk.Scrollbar(holder, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(expand=True, fill="both")
        self.table.bind("<<TreeviewSelect>>", self.select)
        actions = _row(self.win)
        self.new_button = button(actions, "Nouvelle ligne", self.new)
        self.discard_button = button(actions, "Annuler la saisie", self.discard)
        self.arm = button(actions, "Préparer l’armement…", lambda: self.prepare("ARM"))
        self.off = button(actions, "Couper la ligne", lambda: self.prepare("OFF"))
        self.drop = button(actions, "Retirer…", lambda: self.prepare("DROP"))
        self.marker = label(actions, color=GOLD, size=12)
        self.book = ttk.Notebook(self.win, style="OscPorts.TNotebook")
        self.book.pack(fill="x", pady=2)
        self.setup = self.tab("Configuration")
        self.feedback = self.tab("Retour OSC")
        self.diagnostics = self.tab("Trafic et horloge")
        self.build_form()
        self.build_feedback()
        self.metrics = tk.Canvas(self.diagnostics, height=142, width=775, highlightthickness=0, bg=FIELD)
        self.metrics.pack(fill="both", expand=True)
        self.metrics.bind("<Configure>", self.draw)
        self.book.bind("<<NotebookTabChanged>>", self.cancel)

    def build_form(self):
        self.widgets = {}

        def field(row, key, text, width, choices=()):
            label(row, text)
            self.widgets[key] = entry(row, self.form[key], width, choices)

        first = _row(self.setup, 1)
        field(first, "slot", "Nº", 3)
        field(first, "protocol", "Protocole", 13, tuple(PROTOCOLS.values()))
        field(first, "source", "Source", 6)
        field(first, "stream", "Flux ART", 4)
        self.save = button(first, "Enregistrer la ligne", lambda: self.prepare("CONFIG"))
        second = _row(self.setup, 1)
        field(second, "local", "IPv4 locale", 16)
        field(second, "prefix", "/", 3)
        field(second, "local_port", "Port", 6)
        self.master = label(second, color=GOLD, size=12)
        third = _row(self.setup, 1)
        field(third, "peer", "IPv4 distante", 16)
        field(third, "peer_port", "Port", 6)
        label(third, "UDP unicast  ·  Aucune recherche automatique", DIM, 12)
        self.check = label(_row(self.setup, 0), "", INK, 13, height=2, wraplength=835)

    def build_feedback(self):
        first = _row(self.feedback, 2)
        self.lookup = button(first, "Lire les liaisons", self.list_bindings)
        self.picker = entry(first, self.choice, 24, ("",), True)
        self.send_button = button(first, "Préparer le retour…", lambda: self.prepare("SEND"))
        self.detail = label(_row(self.feedback, 1), "", INK, 13, height=3, wraplength=830)
        label(_row(self.feedback, 1), "Un envoi transmet une seule fois l’état courant de la liaison choisie au pair "
              "de cette ligne. Aucune recopie automatique des messages reçus.", GOLD, 12, height=2, wraplength=830)

    def key(self):
        port = self.current()
        if (not port or port.spec.protocol != "OSC" or port.state == "FAULT"
                or port.spec != self.original or self.dirty()):
            return None
        return self.view.revision, port.identity

    def clear_routes(self):
        self.show = self.binding_key = self.query_key = None
        self.routes.clear()
        self.picker.configure(values=())
        loading = self.loading
        self.loading = True
        try:
            self.choice.set("")
        finally:
            self.loading = loading

    def load(self, slot):
        self.loading = True
        try:
            self.clear_routes()
            self.selected = slot if slot in self.view.slots else None
            port = self.current()
            if port:
                self.original = port.spec
                values = self.original.as_form()
                self.table.selection_set(str(slot))
                self.table.focus(str(slot))
                self.table.see(str(slot))
            else:
                self.original = None
                values = dict.fromkeys(FORM, "")
                values.update(slot=next((str(n) for n in range(1, 9) if n not in self.view.slots), ""),
                              protocol=PROTOCOLS["OSC"])
                self.table.selection_remove(*self.table.selection())
            for key, value in values.items():
                self.form[key].set(value)
            self.initial = values
        finally:
            self.loading = False
        self.changed()
        self.draw()

    def discard(self):
        self.load(self.selected)
        self.say("Saisie locale annulée. Aucun ordre envoyé.")

    def proposal(self):
        candidate = form_spec(self.values())
        old = self.view.slots.get(candidate.slot)
        if old and old.spec.slot != self.selected:
            raise ValueError("Numéro déjà utilisé. Sélectionner d’abord cette ligne.")
        if self.selected and (not old or old.spec != self.original):
            raise ValueError("La ligne a changé. Annuler la saisie avant de reprendre.")
        if old and old.state != "READY":
            raise ValueError("Couper cette ligne avant de la modifier.")
        check_slots([p.spec for n, p in self.view.slots.items() if n != candidate.slot]+[candidate])
        return candidate

    def controls(self):
        if self.closed:
            return
        port = self.current()
        writing = bool(self.sending or self.expected)
        busy = writing or self.pending and not self.pending.passive
        active = self.process is not None and self.ready and not busy
        clean = not self.dirty()
        available = active and clean and port and port.state == "READY" and port.spec == self.original
        master = self.view.master
        reserved = master and port and port.spec.protocol == "ART"
        enable(self.refresh, self.process is not None and not writing)
        enable(self.new_button, active and clean and len(self.view.slots) < 8)
        enable(self.discard_button, not writing and not clean)
        enable(self.drop, available and not self.stage)
        enable(self.arm, available and not reserved and not self.stage)
        enable(self.off, active and port and port.state != "READY")
        self.marker.configure(text="Saisie locale" if not clean else "")
        self.master.configure(text=(f"Maître ArtTimeCode réservé par la ligne {master.spec.slot}."
                                    if master else "Maître ArtTimeCode libre. Vérifier le MIDI et le TC interne."))
        art = self.form["protocol"].get() == PROTOCOLS["ART"]
        blocked = writing or port and port.state != "READY"
        for name, widget in self.widgets.items():
            disabled = blocked or name == "slot" and self.selected is not None or name == "stream" and not art
            widget.configure(state="disabled" if disabled else "readonly" if name == "protocol" else "normal")
        try:
            proposal = self.proposal()
        except ValueError as exc:
            enable(self.save, False)
            hint = ("Le flux ART va de 0 à 255. Un seul maître à la fois." if art
                    else "La source correspond au numéro utilisé dans Télécommandes.")
            self.check.configure(text=f"{exc} {hint}", fg=DIM if clean else GOLD)
        else:
            enable(self.save, active and proposal != self.original and not self.stage)
            self.check.configure(text=f"{proposal.label}   ·   {proposal.path}\n"
                                 "Vérification locale valide. L’enregistrement n’ouvre aucun port.", fg=LIVE)
        self.status.configure(text=("Moteur hors ligne" if self.process is None else "Opération en cours…" if writing
                                    else "Lecture…" if busy else f"Révision {self.view.revision}" if self.ready
                                    else "État à relire"), fg=LIVE if self.ready and not writing else GOLD)
        can_read = active and self.key() is not None
        selectable = can_read and self.binding_key == self.key() and self.routes
        enable(self.lookup, can_read and not self.stage)
        self.picker.configure(state="readonly" if selectable else "disabled")
        route = self.routes.get(self.choice.get()) if selectable else None
        enable(self.send_button, route and port.can_send and not self.stage)
        if not self.key():
            detail = "Sélectionner une ligne OSC prête ou armée pour consulter les liaisons disponibles."
        elif not self.ready:
            detail = "Relire les ports avant de choisir une liaison."
        elif self.binding_key is None:
            detail = "Lire les liaisons OSC enregistrées pour cette source, puis choisir le retour souhaité."
        elif not self.routes:
            detail = "Aucune liaison OSC pour cette source. Consulter la vue Télécommandes."
        elif route:
            mode = "" if port.can_send else "   ·   Désarmée, lecture seule"
            detail = (f"Source {route.source}   ·   Liaison {route.ident}   ·   {route.action_name()}{mode}\n"
                      f"{route.input_name()}")
        else:
            detail = f"{len(self.routes)} liaison(s) disponibles pour cette source. Choisir la destination du retour."
        self.detail.configure(text=detail)
        self.display_action()

    def display_action(self):
        plan, port = self.stage, self.current()
        if not plan:
            text = f"{port.spec.label}   ·   {port.spec.path}" if port else (
                "Aucun port activé à l’ouverture. Configurer et armer une ligne à la fois.")
            self.question.configure(text=text, fg=INK)
            self.confirm.configure(text="Confirmer")
        else:
            seconds = max(0, int(plan.expires-time.monotonic()+.999))
            action = {"ARM": "Armer", "CONFIG": "Remplacer", "DROP": "Retirer", "SEND": "Envoyer"}[plan.verb]
            if plan.verb == "SEND":
                route = plan.value.route
                text = (f"Retour OSC unique   ·   Source {route.source}   ·   Liaison {route.ident}"
                        f"   →   {port.spec.remote_socket}\n{route.port}")
            else:
                spec = plan.value
                effect = ""
                if plan.verb == "ARM":
                    effect = ("Maître exclusif. Les repères peuvent déclencher des cues. Arrêter le TC et le MIDI maître."
                              if spec.protocol == "ART" else "Les commandes OSC reçues peuvent agir sur le spectacle.")
                text = f"{spec.label}   ·   {spec.path}\n{effect}"
            self.question.configure(text=text, fg=GOLD)
            self.confirm.configure(text=f"{action} nº {plan.slot} ({seconds} s)")
        enable(self.confirm, plan and self.checked and self.ready)
        enable(self.abort, plan)

    def show_table(self):
        for item in self.table.get_children():
            if int(item) not in self.view.slots:
                self.table.delete(item)
        active = faults = 0
        for index, (n, port) in enumerate(sorted(self.view.slots.items())):
            spec, counters = port.spec, port.counts
            active += port.state == "ARMED"
            faults += port.state == "FAULT"
            values = (n, PROTOCOLS[spec.protocol], spec.source, "—" if spec.stream is None else spec.stream,
                      STATES[port.state], "—" if port.age is None else port.age, clock(port.position),
                      counters.received, counters.applied, counters.sent, counters.alerts)
            tags = ("alarm",) if port.state == "FAULT" else ("warning",) if counters.alerts else ()
            item = str(n)
            if self.table.exists(item):
                self.table.item(item, values=values, tags=tags)
                self.table.move(item, "", index)
            else:
                self.table.insert("", index, iid=item, values=values, tags=tags)
        self.tally.configure(text=f"Lignes {len(self.view.slots)}/8   ·   Armées {active}   ·   Défauts {faults}",
                             fg=ERROR if faults else INK)

    def draw(self, _=None):
        if self.closed:
            return
        self.metrics.delete("all")
        width = max(780, self.metrics.winfo_width())

        def write(x, y, text, color=INK):
            self.metrics.create_text(x, y, text=text, fill=color, anchor="w", font=("Helvetica", -13, "bold"))

        port = self.current()
        if not port:
            write(10, 58, "Sélectionner une ligne pour voir le trafic et les défauts.", DIM)
            return
        spec = port.spec
        speed = self.rates.get(spec.slot)
        pace = "Débit en attente" if speed is None else f"{speed:.1f} paquets/s".replace(".", ",")
        write(10, 14, f"{spec.label}   ·   {spec.path}   ·   {pace}")
        for i, (name, value) in enumerate(zip(METRICS, port.counts)):
            column, row = i % 6, i//6
            number_text = str(value) if value < 10000000 else f"{value:.3g}"
            color = GOLD if value and i in (3, 4, 5, 8, 9, 10) else DIM
            write(10+column*(width-16)/6, 42+row*22, f"{name} {number_text}", color)
        age = "Aucune entrée" if port.age is None else f"Dernière entrée il y a {port.age} ms"
        timecode = "" if spec.protocol == "OSC" else "   ·   Dernière position reçue " + clock(port.position)
        write(10, 94, f"{age}{timecode}   ·   Génération {port.generation}")
        if not self.ready:
            write(10, 120, "Relevé non confirmé. Actualiser avant toute action.", GOLD)
        elif port.fault != "-":
            write(10, 120, FAULTS[port.fault] + ". Couper la ligne avant de reprendre.", ERROR)
        elif port.state == "READY":
            write(10, 120, "Ligne désarmée. Les compteurs restent ceux de la dernière activation.", DIM)
        elif spec.protocol == "ART":
            text = ("Référence récente. Vérifier la lecture dans la vue Scène et timecode."
                    if port.age is not None and port.age < 250 else
                    "Aucune référence récente. Vérifier la source et la position du lecteur.")
            write(10, 120, text, LIVE if port.age is not None and port.age < 250 else GOLD)
        else:
            write(10, 120, "Les doublons et les échos filtrés sont comptés à part. Aucun retour automatique.", DIM)

    def order(self, verb, expires):
        rev = self.view.revision
        if verb == "CONFIG":
            spec = self.proposal()
            if spec == self.original:
                raise ValueError("Cette ligne est déjà enregistrée.")
            return Order(verb, f"SOCKET CONFIG {rev} {spec.wire()}", spec.slot, rev, spec, expires)
        port = self.current()
        if (not port or verb not in ("ARM", "OFF", "DROP", "SEND")
                or self.table.selection() != (str(self.selected),) or port.spec != self.original):
            raise ValueError("Sélectionner une ligne dans le relevé.")
        spec = port.spec
        if verb == "SEND":
            route = self.routes.get(self.choice.get())
            if (not port.can_send or not self.key() or self.key() != self.binding_key or self.show is None
                    or not route or route.midi or route.source != spec.source
                    or self.book.select() != str(self.feedback)):
                raise ValueError("Choisir une liaison de la source OSC armée dans Retour OSC.")
            target = Feedback(port.identity, self.show, route, port.counts.sent)
            line = f"SOCKET SEND {rev} {self.show} {route.ident} {route.source}"
            return Order(verb, line, spec.slot, rev, target, expires)
        if verb == "OFF":
            if port.state == "READY":
                raise ValueError("Cette ligne est déjà coupée.")
        elif self.dirty() or port.state != "READY":
            raise ValueError("Choisir une ligne désarmée sans modification en attente.")
        if verb == "ARM" and spec.protocol == "ART" and self.view.master:
            raise ValueError("Couper le maître ArtTimeCode actuel, même s’il est en défaut.")
        return Order(verb, f"SOCKET {verb} {rev} {spec.slot}", spec.slot, rev, spec, expires)

    def list_bindings(self):
        if not self.connected() or not self.ready or self.stage or self.sending or self.expected:
            return
        if not self.key() or self.table.selection() != (str(self.selected),):
            self.say("Sélectionner une ligne OSC prête ou armée.", GOLD)
            return
        self.clear_routes()
        self.query_bindings()

    def query_bindings(self, checking=False):
        self.query_key = self.key(), checking
        tag = next(TAGS) & MAX
        self.send("BINDINGS", f"SOCKET BINDINGS {tag}", tag, checking)

    def present_bindings(self, show, routes):
        requested = self.query_key
        self.query_key = None
        if not requested or requested[0] != self.key() or not self.key():
            self.controls()
            return
        source = self.current().spec.source
        visible = {f"Nº {r.ident}   ·   {r.port}": r for r in routes.values() if r.source == source}
        if requested[1]:
            if self.stage and self.stage.verb == "SEND":
                valid = (show == self.show and visible == self.routes and self.same_request()
                         and self.stage.expires > time.monotonic())
                if valid:
                    self.checked = True
                else:
                    self.stage = None
                    self.clear_routes()
                    self.say("La liaison ou le spectacle a changé. Relire les liaisons avant de confirmer.", GOLD)
        else:
            self.show, self.binding_key = show, requested[0]
            self.routes = visible
            self.picker.configure(values=tuple(visible))
            self.say(f"Source {source}   ·   {len(visible)} liaison(s) OSC. Aucun paquet envoyé.")
        self.controls()

    def same_request(self):
        try:
            return self.stage == self.order(self.stage.verb, self.stage.expires)
        except ValueError:
            return False

    def emergency(self, _=None):
        if self.closed or self.desk.closing:
            return "break"
        process = self.desk.proc
        if process is None or process.poll() is not None:
            self.connected()
            self.say("Coupure impossible. Vérifier le moteur et les équipements avant toute reprise.", ERROR)
            return "break"
        if process is not self.process:
            self.process = process
            self.reset()
        self.clear_routes()
        self.submit(Order("OFF", "SOCKET OFF", 0, self.view.revision, None, 0))
        self.say("Coupure générale demandée. Vérifier le retour du moteur.", GOLD)
        return "break"

    def submit(self, order):
        self.stage = self.expected = None
        self.checked = False
        self.sending = order
        self.submitted_generation = self.current().generation if self.current() else 0
        self.sent_values = self.values()
        self.send(order.verb, order.line, None, False)

    def query(self, passive=False):
        tag = next(TAGS) & MAX
        self.send("STATUS", f"SOCKET STATUS {tag}", tag, passive)

    def fail(self, message):
        self.ready = self.checked = False
        self.pending = self.stage = self.expected = self.sending = None
        self.clear_routes()
        self.controls()
        self.draw()
        self.say(message, ERROR)

    def reset(self):
        self.ready = self.checked = False
        self.pending = self.stage = self.expected = self.sending = None
        self.view = Snapshot(0, {})
        self.rates = {}
        self.table.delete(*self.table.get_children())
        self.tally.configure(text="")
        self.load(None)

    def verify(self):
        plan, self.expected = self.expected, None
        port = self.view.slots.get(plan.slot)
        confirmed = self.view.revision == self.ack_revision
        if not plan.slot:
            if not confirmed or self.view.slots:
                raise ValueError("Coupure générale non confirmée. Vérifier les ports immédiatement.")
            self.load(None)
            self.say("Coupure générale confirmée. Le moteur a retiré les lignes OSC et ArtTimeCode.", LIVE)
            return
        if plan.verb == "SEND":
            if (not confirmed or not port or port.identity != plan.value.identity
                    or port.counts.sent < min(MAX, plan.value.previous+1)):
                raise ValueError("Retour non vérifié. Contrôler les compteurs avant tout nouvel envoi.")
            self.say(f"Le moteur a émis un retour OSC pour la liaison {plan.value.route.ident}. "
                     "La réception par le pair reste à vérifier.", LIVE)
            return
        if plan.verb == "DROP":
            confirmed = confirmed and not port
        else:
            generation = {"ARM": self.ack_revision, "CONFIG": 0, "OFF": self.submitted_generation}[plan.verb]
            confirmed = confirmed and port and port.spec == plan.value and port.generation == generation
            if confirmed and plan.verb == "ARM" and port.state == "FAULT":
                self.say("Défaut à l’armement. Examiner les compteurs et couper cette ligne.", ERROR)
                return
            confirmed = confirmed and port.state == ("ARMED" if plan.verb == "ARM" else "READY")
        if not confirmed:
            raise ValueError("Le relevé ne confirme pas l’opération. Vérifier les ports.")
        if self.sent_values == self.values():
            self.load(plan.slot)
        result = {"ARM": "armée", "CONFIG": "enregistrée sans ouverture du port",
                  "DROP": "retirée", "OFF": "désarmée"}[plan.verb]
        self.say(f"Ligne {plan.slot} {result}.", LIVE)

    def present(self, view):
        if view.revision < self.view.revision:
            raise ValueError("Relevé de ports périmé. Actualiser les lignes.")
        if self.ready and view.revision == self.view.revision:
            if view.slots.keys() != self.view.slots.keys():
                raise ValueError("Lignes modifiées sans changement de révision.")
            for n, port in view.slots.items():
                old = self.view.slots[n]
                if (port.spec != old.spec or port.generation != old.generation
                        or port.state != old.state and (old.state, port.state) != ("ARMED", "FAULT")):
                    raise ValueError("État incompatible avec la révision des ports.")
                if any(new < previous for new, previous in zip(port.counts, old.counts)):
                    raise ValueError("Compteur en recul sans nouvelle activation. Relire les ports.")
        now = time.monotonic()
        self.rates = {n: rate(p, self.view.slots.get(n), now-self.last) for n, p in view.slots.items()}
        self.last, self.next_poll = now, now+POLL
        self.ready, self.view = True, view
        self.show_table()
        if self.binding_key and self.binding_key != self.key():
            self.clear_routes()
        if self.stage:
            if not self.same_request():
                self.stage = None
                self.checked = False
                self.say("Configuration modifiée. Confirmation annulée.", GOLD)
            elif self.stage.verb == "SEND" and not self.checked:
                self.query_bindings(True)
            else:
                self.checked = True
        if self.expected:
            self.verify()
        elif not self.dirty() and (self.original != (self.current().spec if self.current() else None)
                                   or not self.selected and self.form["slot"].get() in self.table.get_children()):
            self.load(self.selected)
        self.controls()
        self.draw()

    def acknowledge(self, parts):
        plan = self.sending
        tail = parts[3:]
        if plan.slot:
            key = plan.value.route.source if plan.verb == "SEND" else plan.slot
            if tail[:1] != [str(key)]:
                raise ValueError("L’accusé concerne une autre ligne ou source.")
            tail = tail[1:]
        if len(tail) != 1:
            raise ValueError("Accusé de port incomplet.")
        revision = number(take(tail[0], "revision"), "Révision", 0, MAX)
        if not plan.slot:
            if revision < min(MAX, plan.revision+1):
                raise ValueError("Révision de coupure périmée.")
        elif revision != plan.revision + int(plan.verb != "SEND"):
            raise ValueError("Révision de réponse incorrecte.")
        self.ack_revision = revision
        self.sending, self.expected = None, plan
        self.query()

    def receive(self, message):
        parts = message.split()
        if len(parts) < 2 or parts[0] not in ("OK", "ERR"):
            return False
        if self.closed or self.desk.closing:
            return parts[1] == "SOCKET"
        if parts[1] != "SOCKET":
            if parts[0] == "OK" and parts[1] in REPLACEMENTS:
                if self.connected():
                    self.reset()
                    self.say("Spectacle remplacé. Vérifier les ports avant toute reprise.", GOLD)
                    self.query()
            elif (parts[:3] in (["OK", "STOP", "ALL"], ["OK", "TC", "STOP"])
                  and self.view.master and self.connected() and not self.sending and not self.expected):
                self.cancel()
                self.clear_routes()
                self.say("Arrêt du timecode. Vérification du maître ArtTimeCode.", GOLD)
                self.query()
            elif parts[0] == "OK" and (parts[1] in ("UNDO", "REDO", "BATCH", "RUN")
                    or parts[1] == "REMOTE" and parts[2:3] in (["BIND"], ["UNBIND"])):
                if self.stage and self.stage.verb == "SEND":
                    self.cancel()
                    self.say("Liaisons modifiées. Relire les destinations OSC.", GOLD)
                self.clear_routes()
                self.controls()
            return False
        if not self.connected():
            return True
        pending = self.pending
        verb = parts[2] if len(parts) >= 3 else ""
        if verb in ("STATUS", "BINDINGS"):
            if not pending or pending.verb != verb:
                return True
            if len(parts) < 4 or not re.fullmatch("#[0-9]{1,20}", parts[3]):
                self.fail("Numéro de relevé absent. Relire les ports.")
                return True
            if parts[3] != f"#{pending.tag}":
                return True
        elif self.sending:
            # Un accusé ciblé peut encore arriver après le bouton de coupure générale.
            if not self.sending.slot and (verb != "OFF" or
                    parts[0] == "OK" and len(parts) > 3 and parts[3].isdecimal()):
                return True
            if verb != self.sending.verb:
                self.fail("Réponse inattendue. Actualiser avant de reprendre.")
                return True
        elif parts[0] == "OK" and verb in ("CONFIG", "ARM", "DROP", "OFF", "SEND"):
            if not self.expected:
                self.stage = None
                self.clear_routes()
                self.say("Opération extérieure au plan des ports. Vérifier les lignes.", GOLD)
                self.query()
            return True
        else:
            return True
        try:
            if not pending or time.monotonic() >= pending.deadline:
                raise ValueError("Réponse périmée. Vérifier les ports avant toute reprise.")
            if len(message) > 32768:
                raise ValueError("Réponse de port trop longue.")
            if parts[0] == "ERR":
                detail = " ".join(parts[4:] if pending.tag is not None else parts[3:])[:165]
                raise ValueError(f"Demande refusée. {detail} Actualiser avant de continuer.")
            self.pending = None
            if verb == "STATUS":
                self.present(parse_status(parts[4:]))
            elif verb == "BINDINGS":
                self.present_bindings(*parse_bindings(parts[4:]))
            else:
                self.acknowledge(parts)
        except ValueError as exc:
            self.fail(str(exc))
        return True

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.stage = self.expected = self.pending = self.sending = self.process = None
        self.query_key = self.binding_key = self.show = None
        self.routes.clear()
        self.view = Snapshot(0, {})
        if self.desk.osc_ports is self:
            self.desk.osc_ports = None
        if destroy:
            self.win.destroy()
