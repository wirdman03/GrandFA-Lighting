"""Répétition isolée. Seule une élection demandée dans cette fenêtre autorise le suivi."""
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cue_number
    from .cluster_rate import ClusterRate
    from .gridview import BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR, edited
else:
    import surface_cue_number as cue_number
    from cluster_rate import ClusterRate
    from gridview import BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR, edited


U64 = 2**64 - 1
POLL = .200
POLL_ACTIONS = {"RENEW", "FRAME", "RALLY"}


def number(text, name, low=0, high=U64):
    if (not text.isascii() or not text.isdecimal() or len(text) > len(str(high))
            or not low <= int(text) <= high):
        raise ValueError(f"{name} attendu entre {low} et {high}.")
    return int(text)


def optional(text, name, low=0, high=U64):
    return None if text == "-" else number(text, name, low, high)


def boolean(text):
    if text not in ("true", "false"):
        raise ValueError("Indicateur illisible.")
    return text == "true"


def fields(items, required):
    values = dict(item.split("=", 1) for item in items)
    if len(values) != len(items) or values.keys() != set(required.split()):
        raise ValueError("Réponse de répétition incomplète ou répétée.")
    return values


class Status(NamedTuple):
    active: bool
    primary: int
    source: int | None
    commit: int | None
    ready: int
    peers: tuple
    owner: int | None
    generation: int
    remaining: int
    serial: int | None
    history: int
    size: int
    group: str | None = None

    @property
    def current(self):
        return self.source == self.primary

    @property
    def authority(self):
        # Le temps restant, les lots et la taille de l’historique évoluent à 5 Hz.
        return self.primary, self.source, self.commit, self.peers, self.owner, self.generation, self.group

    def eligible(self, node):
        return (self.active and self.current and self.ready >= 2 and self.owner is None
                and self.generation < U64 and node in (1, 2, 3) and self.peers[node - 1] is not None)


def parse_status(items):
    group = None
    if len(items) >= 2 and items[-2] == "transport=TLS" and items[-1].startswith("group="):
        group = items[-1][6:]
        if len(group) != 64 or any(c not in "0123456789ABCDEF" for c in group):
            raise ValueError("Groupe de réplication invalide.")
        items = items[:-2]
    f = fields(items, "active primary source current commit ready peers owner generation "
               "remaining_ms serial history bytes output")
    peers = tuple(optional(pid, "Processus", 1, 2**32-1) for pid in f["peers"].split(","))
    status = Status(
        boolean(f["active"]), number(f["primary"], "Révision"), optional(f["source"], "Source"),
        optional(f["commit"], "Publication", 1), number(f["ready"], "Copies", 0, 3), peers,
        optional(f["owner"], "Titulaire", 1, 3), number(f["generation"], "Génération"),
        number(f["remaining_ms"], "Bail", 0, 500), optional(f["serial"], "Lot"),
        number(f["history"], "Historique"), number(f["bytes"], "Mémoire"), group)
    online = [pid for pid in peers if pid is not None]
    if (f["output"] != "INTERNAL" or len(peers) != 3 or len(set(online)) != len(online)
            or status.ready != len(online) or boolean(f["current"]) != status.current
            or status.active != (status.commit is not None) or status.active != (status.source is not None)
            or (not status.active and online) or (status.source is not None and status.source > status.primary)
            or bool(status.remaining) != bool(status.owner)
            or (status.owner and (not status.current or not peers[status.owner-1]
                                  or not status.generation or status.ready < 2))):
        raise ValueError("État incohérent. Actualiser avant de poursuivre.")
    return status


class Rally(NamedTuple):
    node: int
    ticket: int = 0
    replay: bool = False

    def read(self, words, request, previous, current):
        if len(words) != 4 or (self.node, previous.owner, previous.generation, self.ticket) != request.args:
            raise ValueError("Demande de ralliement remplacée.")
        slot, prior, following, phase = words
        if (slot != str(self.node) or prior != str(self.ticket)
                or phase not in ("CONNECT", "REPLAY", "READY", "FAILED")
                or (phase == "CONNECT" and self.replay)
                or (phase == "REPLAY" and not self.ticket)
                or (phase == "READY" and not self.replay)):
            raise ValueError("Étape de ralliement inattendue.")
        ticket = number(following, "Identifiant de ralliement")
        terminal = phase in ("READY", "FAILED")
        if (terminal and ticket != 0) or (not terminal and ticket <= self.ticket):
            raise ValueError("Identifiant de ralliement périmé.")
        index = self.node - 1
        if (previous.ready != 2 or previous.peers[index] is not None
                or (current.peers[index] is not None) != (phase == "READY")
                or any(before != after for i, (before, after) in enumerate(
                       zip(previous.peers, current.peers)) if i != index)):
            raise ValueError("Les copies ont changé pendant le ralliement.")
        return None if terminal else Rally(self.node, ticket, phase == "REPLAY")


class Lease(NamedTuple):
    owner: int
    generation: int
    primary: int
    commit: int
    holder_pid: int

    def matches(self, status):
        return (self.owner == status.owner and self.generation == status.generation
                and self.primary == status.primary and self.commit == status.commit
                and status.peers[self.owner - 1] == self.holder_pid
                and status.current and status.ready >= 2)


class Frame(NamedTuple):
    owner: int
    generation: int
    serial: int
    commit: int
    stamp: int
    universe: int
    copies: int
    data: bytes


def parse_frame(items):
    if len(items) != 8 or len(items[-1]) != 1024:
        raise ValueError("Trame de répétition incomplète.")
    f = fields(items[:-1], "node generation serial commit time_ms universe copies")
    data = bytes.fromhex(items[-1])
    if len(data) != 512:
        raise ValueError("Trame de répétition illisible.")
    return Frame(number(f["node"], "Titulaire", 1, 3), number(f["generation"], "Génération", 1),
                 number(f["serial"], "Lot"), number(f["commit"], "Publication", 1),
                 number(f["time_ms"], "Horloge"), number(f["universe"], "Univers", 1, 32768),
                 number(f["copies"], "Copies concordantes", 2, 3), data)


class Request(NamedTuple):
    sent: float
    args: tuple
    release_reason: str = ""

    def timely(self, action, now):
        limit = 16 if action in ("START", "SYNC", "JOIN") else .4 if action in POLL_ACTIONS else 4
        return self.sent <= now < self.sent + limit


def row(parent):
    result = tk.Frame(parent, bg=parent["bg"])
    result.pack(fill="x", pady=1)
    return result


def label(parent, title="", color=DIM, size=13, side="left", **kw):
    item = tk.Label(parent, text=title, bg=parent["bg"], fg=color,
                    font=("Helvetica", -(size+1), "bold"), **kw)
    item.pack(side=side, padx=(0, 6))
    return item


def button(parent, title, fn, side="left"):
    item = ttk.Button(parent, text=title, command=fn, width=-1)
    item.pack(side=side, padx=2)
    return item


def enable(widget, enabled):
    widget.configure(state="normal" if enabled else "disabled")


def entry(parent, title, var, width=6):
    label(parent, title)
    box = ttk.Entry(parent, width=width, textvariable=var)
    box.pack(side="left", padx=(0, 9), ipady=2)
    return box


class Cluster:
    def __init__(self, desk):
        self.desk = desk
        self.process = desk.proc
        self.gateway = getattr(desk, "nodes", None)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=14, pady=10)
        self.win.title("GrandFA   /   Répétition à trois répliques")
        self.win.minsize(950, 660)
        self.win.geometry("1060x725")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed)
        self.closed = False
        self.context = object()
        self.status = self.lease = self.frame = self.following = None
        self.timer = self.redraw = None
        self.rally = None
        self.pending = {}
        self.retired = []
        self.deadline = self.renew_at = self.frame_at = 0
        self.serial = self.page = self.first_serial = 0
        self.universe = tk.StringVar(self.win, desk.universe.get())
        self.sequence = tk.StringVar(self.win, "1")
        self.cue = tk.StringVar(self.win, "1")
        self.nodes = {}
        self.build()
        self.controls()
        self.refresh()
        self.schedule()

    def build(self):
        top = row(self.win)
        label(top, "RÉPÉTITION ISOLÉE", LIVE, 17)
        self.transport = label(top, "État des répliques en attente")
        self.majority = label(top, "État inconnu", GOLD, 14, "right")
        actions = row(self.win)
        self.start_button = button(actions, "Démarrer", lambda: self.action("START"))
        self.sync_button = button(actions, "Synchroniser", lambda: self.action("SYNC"))
        self.stop_button = button(actions, "Arrêter les copies", lambda: self.action("STOP"))
        self.refresh_button = button(actions, "Actualiser", self.refresh, "right")
        self.revisions = label(actions, side="right", size=12)
        self.revisions.configure(font=("Helvetica", -12, "bold"), justify="right")
        nodes = row(self.win)
        nodes.columnconfigure((0, 1, 2), weight=1, uniform="node")
        for node in (1, 2, 3):
            card = tk.Frame(nodes, bg=PANEL, padx=9, pady=6)
            card.grid(row=0, column=node-1, sticky="nsew", padx=3)
            name = row(card)
            label(name, f"NŒUD  {node}", INK, 14)
            pid = label(name, side="right", size=12)
            role = label(row(card), "En attente", DIM, 14)
            tools = row(card)
            elect = button(tools, "Désigner titulaire", lambda n=node: self.elect(n))
            link = button(tools, "Couper", lambda n=node: self.toggle_node(n), "right")
            self.guard(elect)
            self.guard(link)
            self.nodes[node] = pid, role, elect, link

        authority = row(self.win)
        self.resign_button = button(authority, "Rendre la main", self.resign, "right")
        self.authority = label(authority, "Aucun bail", GOLD)
        self.capacity = label(authority, side="right", size=12)
        self.authority.configure(font=("Helvetica", -13, "bold"))
        self.capacity.configure(font=("Helvetica", -12, "bold"))
        controls = row(self.win)
        entry(controls, "Séquence", self.sequence)
        entry(controls, "Cue", self.cue, 9)
        self.go_button = button(controls, "GO de répétition", self.go)
        self.halt_button = button(controls, "STOP séquence", self.halt)
        self.halt_all_button = button(controls, "STOP toutes", lambda: self.halt(True))
        for item in (self.start_button, self.sync_button, self.stop_button,
                     self.resign_button, self.halt_all_button):
            self.guard(item)
        self.guard(self.go_button, lambda: (self.sequence.get(), self.cue.get()))
        self.guard(self.halt_button, lambda: self.sequence.get())
        self.rate = ClusterRate(self, controls)

        self.notice = tk.Label(self.win, text="Interrogation de la répétition…", bg=BG, fg=DIM,
                               anchor="w", justify="left", wraplength=900, height=2,
                               font=("Helvetica", -14, "bold"))
        self.notice.pack(side="bottom", fill="x")
        box = tk.Frame(self.win, bg=PANEL, padx=10, pady=6)
        box.pack(fill="both", expand=True, pady=(7, 0))
        tools = row(box)
        self.universe_box = entry(tools, "Univers", self.universe)
        self.follow_button = button(tools, "Suivre à 5 Hz", self.toggle_follow)
        self.guard(self.follow_button, lambda: (self.following, self.universe.get()))
        self.next_button = button(tools, "›", lambda: self.turn(1), "right")
        self.next_button.configure(width=3)
        self.interval = label(tools, side="right")
        self.prev_button = button(tools, "‹", lambda: self.turn(-1), "right")
        self.prev_button.configure(width=3)
        self.frame_info = label(tools, side="right", size=12)
        self.graph = tk.Canvas(box, width=840, height=220, bg=FIELD, highlightthickness=0)
        self.graph.pack(fill="both", expand=True, pady=3)
        self.graph.bind("<Configure>", self.queue_draw)
        self.graph.bind("<Button-1>", self.pick)
        self.graph.bind("<B1-Motion>", self.pick)
        foot = row(box)
        label(foot, "Cliquer sur le graphique pour lire 64 adresses. Niveaux de 0 à 255.", DIM, 12)
        self.stats = label(foot, side="right", size=12)
        self.queue_draw()

    def guard(self, item, target=None):
        # ttk invoque la commande au relâchement, même si « Couper » est
        # devenu « Rallier » pendant l’appui. Filtrer avant la liaison de classe.
        pressed = None

        def key():
            return self.context, target() if target else None

        def press(_):
            nonlocal pressed
            pressed = key() if item.instate(("!disabled",)) and self.connected() else None

        def release(_):
            nonlocal pressed
            start, pressed = pressed, None
            if (item.instate(("pressed", "!disabled"))
                    and (not self.connected() or start != key())):
                item.state(("!pressed",))
                self.say("Geste interrompu. Vérifier la cible et les copies avant un nouvel appui.", GOLD)
                return "break"

        item.bind("<ButtonPress-1>", press, add="+")
        item.bind("<ButtonRelease-1>", release, add="+")

    def say(self, text, color=DIM):
        self.notice.configure(text=text, fg=color)

    def connected(self):
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and self.process is self.desk.proc and self.running())

    def running(self):
        try:
            return self.desk.proc is not None and self.desk.proc.poll() is None
        except (OSError, ValueError):
            return False

    def busy(self):
        return any(verb not in POLL_ACTIONS for verb in self.pending)

    def controls(self):
        s = self.status
        free = self.connected() and not self.busy()
        active = bool(s and s.active)
        mode = "État en attente"
        if s:
            mode = "Trois processus locaux" if s.group is None else "TLS · groupe " + s.group[:12]
        self.transport.configure(text=mode + " · Aucune sortie physique")
        authorized = free and self.lease is not None
        enable(self.refresh_button, not self.busy() and self.running())
        self.rate.controls()
        enable(self.start_button, free and s is not None and not active)
        enable(self.sync_button, free and active and s.ready >= 2 and s.owner is None)
        enable(self.stop_button, free and active)
        enable(self.resign_button, self.lease is not None)
        for widget in self.go_button, self.halt_button, self.halt_all_button:
            enable(widget, authorized)
        self.follow_button.configure(text="Suspendre" if self.following else "Suivre à 5 Hz")
        enable(self.follow_button, authorized or self.following)
        enable(self.universe_box, not self.following)
        for node, (pid, role, elect, link) in self.nodes.items():
            identity = s.peers[node-1] if s else None
            title = f"PID {identity}" if identity else "—"
            if s and s.group is not None:
                title = self.gateway.destinations[node-1].split(" · ", 1)[-1]
            pid.configure(text=title)
            if not active:
                state, color = ("Arrêté" if s else "État inconnu"), DIM
            elif not identity and self.rally and self.rally.node == node:
                state, color = ("Rattrapage…" if self.rally.replay else "Connexion…"), GOLD
            elif not identity:
                state, color = "Déconnecté", ERROR
            elif s.owner == node:
                state, color = ("Titulaire ici", LIVE) if self.lease else ("Titulaire externe", GOLD)
            elif not s.current:
                state, color = "Copie à synchroniser", GOLD
            elif s.ready < 2:
                state, color = "Copie isolée", ERROR
            else:
                state, color = "Copie à jour", INK
            role.configure(text=state, fg=color)
            enable(elect, free and s and s.eligible(node))
            link.configure(text="Couper" if identity else "Rallier")
            enable(link, free and active and not self.rally)
        if active:
            color = ERROR if s.ready < 2 else LIVE if s.current else GOLD
            self.majority.configure(text=f"{s.ready}/3 copies   ·   " +
                                    ("Majorité" if s.ready >= 2 else "Majorité perdue"), fg=color)
            revisions = f"Pupitre {s.primary}   ·   Source {s.source}"
            separator = "   ·   "
            if len(revisions) + len(str(s.commit)) > 36:
                separator = "\n"
                if s.current:
                    revisions = f"Pupitre = source {s.primary}"
            self.revisions.configure(text=f"{revisions}{separator}Publication {s.commit}",
                                     fg=LIVE if s.current else GOLD)
            self.capacity.configure(text=f"{s.history} opérations · {s.size / 1048576:.2f} / 64 Mio")
        else:
            self.majority.configure(text="Copies arrêtées" if s else "État inconnu", fg=DIM)
            self.revisions.configure(text=f"Révision du pupitre {s.primary}" if s else "")
            self.capacity.configure(text="")
        if self.lease:
            self.authority.configure(text=f"Titulaire {s.owner} · Génération {s.generation} · "
                                          "Bail à 5 Hz", fg=LIVE)
        elif s and s.owner:
            self.authority.configure(text=f"Titulaire observé {s.owner}   ·   Aucun contrôle dans cette fenêtre", fg=GOLD)
        else:
            self.authority.configure(text="Aucun contrôle   ·   Désignation manuelle uniquement", fg=DIM)

    def send(self, verb, *args, release_reason=""):
        if not self.connected() or verb in self.pending:
            return
        self.pending[verb] = Request(time.monotonic(), args, release_reason)
        if verb not in POLL_ACTIONS:
            # Un autre geste commence à l’envoi. Son accusé ne doit pas
            # invalider un abandon de bail commencé entre-temps.
            if verb != "STATUS":
                self.context = object()
            self.rate.before(verb)
            self.controls()
        self.desk.dispatch(" ".join(("CLUSTER", verb, *map(str, args))))

    def refresh(self):
        if self.closed or self.busy():
            return
        if self.process is not self.desk.proc:
            self.clear()
            self.retired.clear()
            self.status = None
            self.process = self.desk.proc
            self.serial = 0
        if self.connected():
            self.send("STATUS")
        else:
            self.fail("Moteur indisponible.", release=False)

    def action(self, verb):
        s = self.status
        if not s or self.busy() or not self.connected():
            return
        if ((verb == "START" and not s.active) or (verb == "STOP" and s.active)
                or (verb == "SYNC" and s.active and s.ready >= 2 and s.owner is None)):
            if verb == "START" and self.gateway:
                targets = "\n".join(self.gateway.destinations)
                question = (f"Envoyer une copie complète du journal aux trois répliques ?\n\n{targets}\n\n"
                            f"Groupe {self.gateway.group}\n\n"
                            "Les synchronisations et ralliements suivants utiliseront ce groupe.")
                if not messagebox.askyesno("Répétition chiffrée", question, parent=self.win, default="no"):
                    return
                if self.closed or self.status is not s or self.busy() or not self.connected():
                    return
                self.send(verb, "TLS", self.gateway.group)
            else:
                self.send(verb)
            self.say("Mise à jour des copies en cours…")

    def toggle_node(self, node):
        s = self.status
        if s and s.active and not self.busy() and not self.rally and node in (1, 2, 3):
            verb = "CUT" if s.peers[node-1] else "JOIN"
            if verb == "JOIN" and self.lease:
                # Keep renewals and frames running while a third copy is
                # outside the voting set. Only RENEW can move our deadline.
                if not self.controlled():
                    return
                if "RENEW" not in self.pending:
                    self.send("RENEW", self.lease.owner, self.lease.generation)
                    self.renew_at = time.monotonic() + POLL
                self.rally = Rally(node)
                self.context = object()
                self.rate.before("JOIN")
                self.controls()
                self.say(f"Connexion de la copie {node}. La conduite continue sur deux copies.", GOLD)
                self.poll_rally()
                return
            self.send(verb, node)

    def poll_rally(self):
        if self.rally and "RALLY" not in self.pending and self.controlled() and not self.busy():
            self.send("RALLY", self.rally.node, self.lease.owner, self.lease.generation,
                      self.rally.ticket)

    def elect(self, node):
        if not self.status or self.busy() or self.lease or not self.status.eligible(node):
            return
        self.send("ELECT", node)

    def clear(self):
        self.context = object()
        self.rally = self.lease = None
        self.deadline = 0
        self.rate.stop("Contrôle interrompu. Vérifier les copies et relire la séquence.")
        # La passerelle répond dans l’ordre. Une erreur CLUSTER ne nomme pas
        # son action. Écarter les retours déjà en route avant le prochain STATUS.
        if self.connected():
            self.retired.extend(self.pending)
        self.pending.clear()
        self.hide_frame()

    def resign(self):
        if not self.lease:
            return
        self.fail("Contrôle rendu. Une nouvelle désignation est nécessaire.", color=GOLD)

    def fail(self, reason, *, release=True, color=ERROR, request=None):
        # Le bail peut déjà avoir été retiré par le moteur. Garder le motif
        # de l'abandon (notamment un ordre déjà consigné) avec ce seul RESIGN.
        request = request or self.pending.get("RESIGN")
        if request and request.release_reason:
            reason = f"{request.release_reason}\nRestitution non confirmée · {reason}"
        old = self.lease
        self.clear()
        self.status = None
        if old and release and self.connected():
            self.send("RESIGN", old.owner, old.generation, release_reason=reason)
        self.controls()
        self.say(reason, color)
        self.rate.notice(reason[:125])

    def controlled(self):
        if not self.lease:
            return False
        if not self.connected() or time.monotonic() >= self.deadline:
            self.fail("Bail échu ou liaison perdue. Actualiser avant de reprendre.")
            return False
        return True

    def go(self):
        if not self.controlled() or self.busy():
            return
        try:
            seq = number(self.sequence.get(), "Numéro de séquence", 1, 65535)
            text = self.cue.get()
            cue = number(text, "Numéro de cue", 1, 65535) if text.isdecimal() else cue_number.parse_input(text)
            self.send("EXEC", self.lease.owner, self.lease.generation, "GO", f"{seq}:{cue}")
        except ValueError as e:
            self.say(str(e), ERROR)

    def halt(self, all_sequences=False):
        if not self.controlled() or self.busy():
            return
        try:
            seq = "ALL" if all_sequences else number(self.sequence.get(), "Numéro de séquence", 1, 65535)
            self.send("EXEC", self.lease.owner, self.lease.generation, "STOP", seq)
        except ValueError as e:
            self.say(str(e), ERROR)

    def toggle_follow(self):
        if self.following:
            self.hide_frame()
            self.say("Suivi suspendu. Le bail reste actif.")
        elif self.controlled() and not self.busy():
            try:
                self.following = number(self.universe.get(), "Univers", 1, 32768)
                self.frame_at = 0
                self.first_serial = self.serial + 1
                self.request_frame()
                self.say("Suivi des copies à 5 Hz. Le moniteur du pupitre reste indépendant.")
            except ValueError as e:
                self.say(str(e), ERROR)
        self.controls()

    def request_frame(self):
        if not self.following or "FRAME" in self.pending or not self.controlled():
            return
        if self.serial == U64:
            self.fail("Numéros de lot épuisés.")
            return
        self.serial += 1
        self.send("FRAME", self.lease.owner, self.lease.generation, self.serial, self.following)
        self.frame_at = time.monotonic() + POLL

    def schedule(self):
        if self.closed:
            return
        now = time.monotonic()
        delay = .1
        if self.lease:
            delay = min(.05, self.deadline - now)
            if not self.busy() and "RENEW" not in self.pending:
                delay = min(delay, self.renew_at - now)
            if self.following and not self.busy() and "FRAME" not in self.pending:
                delay = min(delay, self.frame_at - now)
        self.timer = self.win.after(max(1, int(delay*1000 + .999)), self.tick)

    def tick(self):
        self.timer = None
        if self.closed:
            return
        now = time.monotonic()
        if not self.connected():
            if self.pending or self.status or self.lease:
                self.fail("Liaison perdue. Contrôle abandonné.", release=False)
        elif any(not request.timely(action, now) for action, request in self.pending.items()):
            self.fail("Aucune réponse. Actualiser l’état des copies.")
            self.retired.clear()
        elif self.controlled() and not self.busy():
            if now >= self.renew_at and "RENEW" not in self.pending:
                self.send("RENEW", self.lease.owner, self.lease.generation)
                self.renew_at = now + POLL
            if self.following and now >= self.frame_at:
                self.request_frame()
            self.poll_rally()
            self.rate.tick()
        self.schedule()

    def accept_status(self, verb, request, state):
        now = time.monotonic()
        previous = self.status
        if request and not request.timely(verb, now):
            raise ValueError("Réponse trop tardive. Actualiser l’état des copies.")
        if state.group != (self.gateway.group if self.gateway else None):
            raise ValueError("Groupe du moteur différent. Rattacher le pupitre avec les mêmes liaisons.")
        if previous and (state.primary < previous.primary or state.generation < previous.generation
                         or (state.serial or 0) < (previous.serial or 0)):
            raise ValueError("État de répétition périmé.")
        self.serial = max(self.serial, state.serial or 0)
        if not previous or previous.authority != state.authority:
            self.context = object()
        self.status = state
        if verb == "ELECT" and request:
            # Observer un titulaire, y compris via STATUS, ne donne aucun contrôle.
            if not previous or not previous.eligible(request.args[0]):
                raise ValueError("Désignation inattendue.")
            holder = request.args[0]
            lease = Lease(holder, previous.generation + 1, previous.primary, previous.commit,
                          previous.peers[holder-1])
            if not lease.matches(state):
                raise ValueError("Titulaire ou génération inattendus.")
            self.lease = lease
            self.deadline = request.sent + state.remaining/1000
            self.renew_at = request.sent + POLL
        elif self.lease:
            if now >= self.deadline:
                raise ValueError("Réponse après expiration du bail.")
            if not self.lease.matches(state):
                self.clear()
                self.controls()
                self.say("Bail retiré. Contrôler la majorité et désigner de nouveau le titulaire.", GOLD)
                return
            if verb == "RENEW" and request:
                self.deadline = request.sent + state.remaining/1000
        if self.lease and now >= self.deadline:
            raise ValueError("Réponse trop tardive. Bail abandonné.")
        clock_order = (verb == "EXEC" and request is not None
                       and request.args[2:3] in (("HOLDSEQ",), ("RATESEQ",)))
        self.rate.status(verb, previous, clock_order)
        self.controls()
        if verb in ("RESIGN", "RENEW", "RALLY"):
            return
        if not state.active:
            self.say("La répétition est arrêtée. Démarrer crée trois copies du spectacle, lectures à l’arrêt.")
        elif state.ready < 2:
            self.say("Majorité perdue. Rallier une deuxième copie avant de désigner un titulaire.", ERROR)
        elif not state.current:
            self.say("Spectacle modifié. Synchroniser les copies puis désigner un titulaire.", GOLD)
        elif verb == "EXEC" and request:
            if clock_order:
                self.say("Ordre d’horloge reçu en répétition. Vérifier le relevé des copies.", LIVE)
            else:
                command = " ".join(map(str, request.args[2:]))
                self.say(f"{command} accepté dans la répétition uniquement.", LIVE)
        elif self.lease:
            self.say("Contrôle actif. Choisir un univers patché puis Suivre à 5 Hz pour voir les niveaux.", LIVE)
        elif state.owner:
            self.say("Bail observé. Cette fenêtre ne le renouvelle pas. Actualiser après sa libération.", GOLD)
        else:
            self.say("Choisir un titulaire pour prendre le contrôle. Aucune désignation automatique.")

    def accept_frame(self, request, frame):
        if not self.lease:
            return
        if ((frame.owner, frame.generation, frame.serial, frame.universe) != request.args
                or frame.commit != self.lease.commit or frame.serial != self.serial
                or frame.stamp < self.rate.stamp
                or (self.frame and frame.stamp < self.frame.stamp)
                or not request.timely("FRAME", time.monotonic())):
            raise ValueError("Trame tardive ou incompatible avec le bail.")
        self.rate.stamp = frame.stamp
        if frame.copies != self.status.ready:
            # FRAME peut constater la perte d’une copie avant RENEW.
            # Seul l’état complet permet de savoir quelle carte a changé.
            self.context = object()
            self.rate.invalidate()
            self.refresh()
        if not self.following or self.following != frame.universe or frame.serial < self.first_serial:
            return
        changed = not self.frame or frame.data != self.frame.data
        self.frame = frame
        self.frame_info.configure(text=f"U{frame.universe}   ·   Lot {frame.serial}   ·   {frame.copies} copies",
                                  fg=LIVE if frame.copies == 3 else GOLD)
        if changed:
            self.queue_draw()

    def receive(self, message):
        if self.closed or self.desk.closing:
            return False
        parts = message.split()
        if len(parts) < 2:
            return False
        if parts[1] != "CLUSTER":
            if not self.status or not self.status.active:
                return False
            if (edited(parts) or message in ("OK RELEASE", "OK STOP ALL")
                    or message.startswith("ERR commande appliquée")):
                # Le moteur retire déjà le bail avant de répondre à ces commandes.
                self.clear()
                self.status = None
                self.say("Changement au pupitre. Contrôle abandonné.", GOLD)
                self.refresh()
            return False
        if not self.connected():
            self.fail("Liaison perdue. Contrôle abandonné.", release=False)
            return False
        if parts[2:3] == ["RATEVIEW"]:
            # Les sondes d’horloge portent un identifiant, contrairement
            # aux erreurs historiques des prélèvements et renouvellements.
            self.rate.receive(message)
            return True
        if self.retired and (parts[0] == "ERR" or parts[2:3] == self.retired[:1]):
            self.retired.pop(0)
            return True
        if parts[0] == "ERR":
            if not self.pending and not self.lease:
                return False
            request = self.pending.pop(next(iter(self.pending))) if self.pending else None
            self.fail(" ".join(parts[2:]) or "Erreur de répétition.", request=request)
            return True
        if parts[0] != "OK" or len(parts) < 3:
            return False
        verb = parts[2]
        request = self.pending.pop(verb, None)
        if request:
            self.retired.clear()
        if not request and not self.lease:
            return False
        try:
            if verb == "RALLY":
                if not request or not self.rally or not self.status or not self.lease:
                    return False
                current = parse_status(parts[7:])
                previous = self.rally
                self.rally = previous.read(parts[3:7], request, self.status, current)
                self.accept_status(verb, request, current)
                if self.lease and not self.rally:
                    if parts[6] == "READY":
                        self.say(f"Copie {previous.node} à jour. Trois copies disponibles.", LIVE)
                    else:
                        self.say(f"Copie {previous.node} non confirmée. Deux copies restent en service.", GOLD)
            elif verb == "FRAME":
                if not request:
                    return False
                if self.controlled():
                    self.accept_frame(request, parse_frame(parts[3:]))
            else:
                self.accept_status(verb, request, parse_status(parts[3:]))
        except ValueError as e:
            self.fail(f"Contrôle abandonné. {e}", color=ERROR, request=request)
        return request is not None

    def hide_frame(self):
        self.following = self.frame = None
        self.frame_info.configure(text="")
        self.stats.configure(text="")
        self.queue_draw()

    def queue_draw(self, *_):
        if not self.closed and self.redraw is None:
            self.redraw = self.win.after_idle(self.draw)

    def geometry(self):
        w, h = self.graph.winfo_width(), self.graph.winfo_height()
        if w <= 1 or h <= 1:
            w, h = int(self.graph["width"]), int(self.graph["height"])
        return max(80, w), max(140, h)

    def turn(self, delta):
        self.page = (self.page + delta) % 8
        self.queue_draw()

    def pick(self, event):
        width, height = self.geometry()
        if event.y <= max(36, height-174):
            self.page = min(7, max(0, int((event.x-36)*8/(width-56))))
            self.queue_draw()

    def draw(self):
        self.redraw = None
        c = self.graph
        c.delete("all")
        w, h = self.geometry()
        start = self.page*64
        self.interval.configure(text=f"{start+1:03} – {start+64:03}")
        if not self.frame:
            c.create_text(w/2, h/2, fill=DIM, text="Aucune trame de répétition affichée",
                          font=("Helvetica", 15, "bold"))
            return
        data = self.frame.data
        left, top, bottom, step = 36, 9, max(36, h-174), (w-56)/512
        c.create_rectangle(left+start*step, top, left+(start+64)*step, bottom,
                           fill="#26424b", outline="")
        for v in (0, 128, 255):
            y = bottom - v*(bottom-top)/255
            c.create_line(left, y, w-20, y, fill=EDGE)
            c.create_text(left-6, y, text=v, fill=DIM, anchor="e", font=("Helvetica", 10))
        outline = [left, bottom]
        for i, v in enumerate(data):
            y = bottom - v*(bottom-top)/255
            outline.extend((left + i*step, y, left + (i+1)*step, y))
        c.create_polygon(*outline, w-20, bottom, fill=LIVE, outline="")
        for i in range(0, 513, 64):
            c.create_text(left+i*step, bottom+12, text=i or 1, fill=DIM, font=("Helvetica", 10))
        first = bottom+25
        cw, ch = w/16, (h-first)/4
        for cell, value in enumerate(data[start:start+64]):
            x, y = (cell % 16)*cw, first+(cell//16)*ch
            color = "#%02x%02x%02x" % (22+value//8, 34+value//3, 43+value//4)
            c.create_rectangle(x+1, y+1, x+cw-1, y+ch-1, fill=color, outline="")
            c.create_text(x+cw/2, y+.27*ch, text=start+cell+1, fill=INK if value >= 120 else DIM,
                          font=("Helvetica", 10))
            c.create_text(x+cw/2, y+.70*ch, text=value, fill=INK if value else DIM,
                          font=("Helvetica", 13, "bold"))
        self.stats.configure(text=f"{512-data.count(0)} adresses actives   ·   Maximum {max(data)}")

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.rate.close(destroy=destroy)
        if self.gateway and self.connected() and ("START" in self.pending or self.status and self.status.active):
            self.desk.dispatch("CLUSTER STOP")
        elif self.lease and self.connected():
            self.desk.dispatch(f"CLUSTER RESIGN {self.lease.owner} {self.lease.generation}")
        self.closed = True
        for task in (self.timer, self.redraw):
            if task is not None:
                self.win.after_cancel(task)
        self.rally = self.lease = self.following = self.frame = None
        self.pending.clear()
        self.desk.cluster = None
        try:
            if destroy:
                self.win.destroy()
        finally:
            # ClusterRate references this panel. Tcl variables must be
            # released here on Tk's thread, never by a worker's cyclic GC.
            self.universe = self.sequence = self.cue = None
