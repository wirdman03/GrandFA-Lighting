"""Transport de la répétition uniquement. Aucune commande de la conduite principale."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import surface_cue_number as cue_number
    from .gridview import BG, PANEL, INK, DIM as MUTED, LIVE as GREEN, GOLD, watch_write
    from .sequence_rate import duration
else:
    import surface_cue_number as cue_number
    from gridview import BG, PANEL, INK, DIM as MUTED, LIVE as GREEN, GOLD, watch_write
    from sequence_rate import duration

TAGS = count(1)
MAX = 2**64 - 1
POLL, TTL = .25, .4
REPLY = re.compile(
    r"OK CLUSTER RATEVIEW #([0-9]{1,20}) owner=([123]) generation=([0-9]{1,20}) "
    r"commit=([0-9]{1,20}) time_ms=([0-9]{1,20}) copies=([23]) "
    r"seq=([0-9]{1,5}) cue=(-|[0-9.]{1,8}) state=(RUNNING|HELD|IDLE) "
    r"token=(-|R[0-9]{1,20}) rate=([0-9]{1,3}) elapsed_ms=([0-9]{1,20}) "
    r"fraction=([0-9]{1,2}) transition_ms=([0-9]{1,20}) follow_ms=(-|[0-9]{1,20}) "
    r"output=INTERNAL"
)


def fresh(sent, now):
    # Une soustraction flottante peut arrondir l’âge à moins de 400 ms
    # exactement à la date d’expiration.
    return sent <= now < sent + TTL


@dataclass(frozen=True)
class Probe:
    tag: int
    owner: int
    generation: int
    commit: int
    stamp: int
    copies: int
    seq: int
    cue: cue_number.CueId | None
    state: str
    token: int | None
    rate: int
    elapsed: int
    fraction: int
    transition: int
    follow: int | None

    @property
    def identity(self):
        return self.owner, self.generation, self.commit, self.seq, self.cue, self.state, self.rate

    def estimate(self, remaining):
        if not remaining:
            return remaining
        return (remaining * 100 - self.fraction + self.rate - 1) // self.rate

    def follows(self, old):
        # Même jeton : la date est la seule donnée susceptible d’avancer.
        # Intégrer les centièmes évite de masquer une dérive par arrondi.
        if self.identity != old.identity:
            return False
        played = old.elapsed*100 + old.fraction
        if self.state == "RUNNING":
            played += (self.stamp-old.stamp) * self.rate
        delta = self.elapsed-old.elapsed
        return (self.elapsed*100 + self.fraction == min(MAX*100+99, played)
                and self.transition == max(0, old.transition-delta)
                and self.follow == (None if old.follow is None else max(0, old.follow-delta)))


def unsigned(raw, low=0, high=MAX):
    value = int(raw)
    if str(value) != raw or not low <= value <= high:
        raise ValueError("Nombre hors limites dans le relevé de répétition.")
    return value


def parse_probe(line):
    match = REPLY.fullmatch(line)
    if not match:
        raise ValueError("Réponse de répétition illisible ou sortie étrangère.")
    tag, owner, generation, commit, stamp, copies, seq, cue, state, token, rate, elapsed, frac, transition, follow = match.groups()
    p = Probe(unsigned(tag, 1), int(owner), unsigned(generation, 1), unsigned(commit, 1),
              unsigned(stamp), int(copies), unsigned(seq, 1, 65535),
              None if cue == "-" else cue_number.parse_wire(cue), state,
              None if token == "-" else unsigned(token[1:], 1),
              unsigned(rate, 1, 400), unsigned(elapsed), unsigned(frac, 0, 99),
              unsigned(transition), None if follow == "-" else unsigned(follow))
    if state == "IDLE":
        if (p.cue, p.token, p.rate, p.elapsed, p.fraction, p.transition, p.follow) != (
                None, None, 100, 0, 0, 0, None):
            raise ValueError("Lecture annoncée à l’arrêt mais encore armée.")
    elif p.cue is None or p.token is None or p.follow is not None and p.follow < p.transition:
        raise ValueError("Horloge de répétition incohérente.")
    return p


@dataclass(frozen=True)
class Query:
    tag: int
    sent: float
    lease: object
    peers: tuple
    seq: int


class ClusterRate:
    """Le bail et la cadence de renouvellement restent sous la garde de Cluster."""
    def __init__(self, host, row):
        self.host = host
        self.button = ttk.Button(row, text="Pause et vitesse…", width=-1, command=self.open)
        self.button.pack(side="right", padx=2)
        self.win = self.query = self.sample = self.seq = self.expected = None
        self.process = self.host.process
        self.stamp = self.spent = self.high = 0
        self.previous = self.last = self.dated = None
        self.due = self.since = 0
        self.presses = {}
        self.epoch = object()

    def allowed(self):
        h = self.host
        return bool(h.lease and h.status and h.lease.matches(h.status)
                    and h.connected() and time.monotonic() < h.deadline and not h.busy())

    def selected(self):
        raw = self.host.sequence.get().strip()
        return int(raw) if re.fullmatch(r"[0-9]{1,5}", raw) and 1 <= int(raw) <= 65535 else None

    def current(self):
        return bool(self.win and self.sample and self.sample.token and self.allowed()
                    and self.sample.copies == self.host.status.ready
                    and self.sample.seq == self.seq == self.selected()
                    and fresh(self.since, time.monotonic()))

    def invalidate(self):
        self.sample = self.query = None
        self.epoch = object()
        self.due = 0

    def stop(self, reason):
        self.invalidate()
        self.seq = self.expected = None
        self.notice(reason)
        self.render()

    def changed(self, *_):
        if self.win:
            self.stop("Séquence modifiée dans la répétition. Choisir Lire pour consulter la nouvelle cible.")

    def before(self, verb):
        if self.win and verb in ("EXEC", "JOIN", "CUT", "SYNC", "STOP"):
            self.invalidate()

    def status(self, verb, previous, clock_order):
        h = self.host
        if not self.win:
            return
        if previous and previous.peers != h.status.peers:
            self.invalidate()
        if verb == "EXEC":
            # L’accusé EXEC n’indique ni la valeur ni la séquence. Il ne peut
            # jamais valider le geste à lui seul. Un GO, même sur la même
            # cue à la même vitesse, interrompt la vérification précédente.
            if not clock_order:
                self.expected = None
            self.invalidate()

    def read(self):
        if not self.win or not self.host.controlled() or not self.allowed():
            return
        seq = self.selected()
        if not seq:
            self.stop("Saisir une séquence de 1 à 65 535 dans la répétition.")
            return
        pending = self.query
        self.invalidate()
        # Des clics successifs sur Lire ne doivent pas empiler les sondes
        # devant un renouvellement de bail.
        if pending and pending.seq == seq and self.host.lease is pending.lease:
            self.query = pending
        self.seq = seq
        self.draft = None
        self.notice("Comparaison des copies en cours…", MUTED)
        self.render()
        self.tick()

    def tick(self):
        if not self.win or not self.seq:
            return
        h, now = self.host, time.monotonic()
        if self.query and not fresh(self.query.sent, now):
            h.fail("Réponse de vitesse absente. Vérifier les copies avant de reprendre.")
            return
        if self.sample and not fresh(self.since, now):
            self.sample = None
            self.epoch = object()
            self.render()
        if self.query or now < self.due or not self.allowed():
            return
        lease = h.lease
        tag = next(TAGS)
        self.query = Query(tag, now, lease, h.status.peers, self.seq)
        self.due = now + POLL
        h.desk.dispatch(f"CLUSTER RATEVIEW {lease.owner} {lease.generation} {self.seq} {tag} CUES3")

    def check(self, p, req):
        h = self.host
        if ((p.owner, p.generation, p.commit, p.seq) != (
                req.lease.owner, req.lease.generation, req.lease.commit, req.seq)
                or req.lease is not h.lease or not req.lease.matches(h.status)
                or req.peers != h.status.peers or p.copies != h.status.ready):
            raise ValueError("Titulaire, publication ou nombre de voix différent.")
        now = time.monotonic()
        if p.stamp < self.stamp or not fresh(req.sent, now):
            raise ValueError("Relevé de répétition périmé.")
        if self.dated and self.dated[0] is req.lease:
            # Les deux origines monotones sont différentes. Comparer les
            # intervalles d’aller-retour, avec 25 ms de marge de résolution.
            _, stamp, sent, received = self.dated
            delta = p.stamp - stamp
            if not (req.sent-received)*1000 - 25 <= delta <= (now-sent)*1000 + 25:
                raise ValueError("Date de répétition incohérente.")
        if p.token is None:
            self.spent = self.high
            return
        if p.token <= self.spent or p.token < self.high:
            raise ValueError("Jeton de répétition périmé ou déjà utilisé.")
        old = self.previous
        if old and p.token == old.token and not p.follows(old):
            raise ValueError("Horloge modifiée sans nouveau jeton.")

    def receive(self, line):
        h, req = self.host, self.query
        if not req or line.split(maxsplit=4)[3:4] != [f"#{req.tag}"]:
            return
        self.query = None
        if not h.controlled() or not self.win:
            return
        if line.startswith("ERR "):
            h.fail("Lecture de répétition refusée. " + line.split(" ", 4)[-1][:126])
            return
        try:
            p = parse_probe(line)
            self.check(p, req)
        except ValueError as e:
            h.fail(f"Contrôle abandonné. {e}")
            return
        self.stamp = p.stamp
        self.dated = req.lease, p.stamp, req.sent, time.monotonic()
        if p.token is not None:
            self.high, self.previous = p.token, p
        if self.expected:
            cue, state, rate = self.expected
            if (p.cue, p.state, p.rate) != (cue, state, rate):
                self.stop("La lecture ne correspond plus à la demande. Vérifier la séquence puis relire.")
                return
            self.expected = None
            self.notice("Ordre vérifié sur les copies de répétition.", GREEN)
        elif not self.sample or self.sample.token != p.token:
            self.notice("Aucune cue en lecture." if p.cue is None else
                        "Les raccourcis agissent immédiatement sur la répétition.", MUTED)
        if not self.sample or p.token != self.sample.token or not fresh(self.since, time.monotonic()):
            self.epoch = object()
        self.sample, self.since = p, req.sent
        self.render()

    def target(self):
        text = self.value.get().strip()
        if re.fullmatch(r"[0-9]{1,3}", text) and 1 <= int(text) <= 400:
            return int(text)

    def edited(self, *_):
        if self.win and not self.filling:
            if self.draft is None:
                self.draft = self.epoch
            self.buttons()

    def press(self, action):
        self.presses[action] = (self.epoch if self.current() else None,
                                self.target() if action == "SET" else None, time.monotonic())

    def apply(self, action):
        h, now = self.host, time.monotonic()
        pressed = self.presses.pop(action, None)
        if not self.win or not h.controlled() or not self.current():
            return
        if pressed and (pressed[0] is not self.epoch or not pressed[2] <= now < pressed[2] + .75
                        or action == "SET" and pressed[1] != self.target()):
            self.notice("Geste périmé. Vérifier la cue avant un nouvel appui.")
            return
        p = self.sample
        if action == "HOLD":
            state = "RUNNING" if p.state == "HELD" else "HELD"
            verb, value, rate = "HOLDSEQ", "ON" if state == "HELD" else "OFF", p.rate
            key = verb
        else:
            if action == "SET":
                if self.draft is not None and self.draft is not self.epoch:
                    return
                rate = self.target()
            elif type(action) is int and action in self.quick:
                rate = action
            else:
                return
            if not rate:
                return
            verb, value, state, key = "RATESEQ", rate, p.state, rate
        key = h.lease, p.seq, key
        if self.last and self.last[0] == key and now < self.last[1] + .3:
            return
        self.last = key, now
        self.spent = p.token
        self.expected = p.cue, state, rate
        self.draft = None
        self.notice(f"Demande à la répétition   ·   S{p.seq}   /   Cue {p.cue}. Vérification…", MUTED)
        h.send("EXEC", p.owner, p.generation, verb, p.seq, value, f"R{p.token}")

    def open(self):
        if self.win:
            self.win.lift()
            return self.win
        if not self.host.controlled() or not self.allowed():
            return
        self.win = win = tk.Toplevel(self.host.win, bg=BG, padx=14, pady=10)
        win.title("GrandFA   /   Temps de répétition")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _: self.close())

        def row():
            frame = tk.Frame(win, bg=BG)
            frame.pack(fill="x", pady=3)
            return frame

        def label(parent, size, color=MUTED, height=1):
            item = tk.Label(parent, bg=BG, fg=color, width=1, height=height, anchor="w",
                            wraplength=535, justify="left", font=("Helvetica", -size, "bold"))
            item.pack(fill="x", padx=2, pady=2)
            return item

        def button(parent, text, action):
            item = ttk.Button(parent, text=text, width=-1, state="disabled",
                              command=lambda: self.apply(action))

            def release(_):
                # Une activation clavier a pu consommer l’appui et inverser
                # le sens de « Pause » pendant que le pointeur restait enfoncé.
                if action not in self.presses:
                    item.state(("!pressed",))
                    return "break"
                if not item.instate(("pressed", "!disabled")):
                    self.presses.pop(action, None)

            for pattern in ("<ButtonPress-1>", "<KeyPress-space>"):
                item.bind(pattern, lambda _e: self.press(action), add="+")
            item.bind("<ButtonRelease-1>", release, add="+")
            item.pack(side="left", fill="x", expand=True, padx=2, ipady=6)
            return item

        head = row()
        ttk.Button(head, text="Fermer", command=self.close, width=-1).pack(side="right", ipady=3)
        label(head, 17, GOLD).configure(text="RÉPÉTITION   /   Aucune sortie directe")
        self.identity = label(win, 13)
        self.clock = label(win, 13)
        info = row()
        self.read_button = ttk.Button(info, text="Lire la séquence", command=self.read, width=-1)
        self.read_button.pack(side="right", ipady=4)
        self.heading = label(info, 18, INK)
        self.played = label(win, 14, INK)
        table = tk.Frame(win, bg=PANEL, padx=6, pady=5)
        table.pack(fill="x", pady=5)
        self.cells = []
        for i, title in enumerate(("Reste", "Transition", "Enchaînement")):
            cells = []
            for j in range(3):
                table.columnconfigure(j, minsize=122 if j == 0 else 224, weight=int(j > 0))
                item = tk.Label(table, text=title if j == 0 else "", bg=PANEL, fg=MUTED if not i else INK,
                                font=("Helvetica", -13, "bold" if not i else "normal"),
                                anchor="e" if j else "w")
                item.grid(row=i, column=j, sticky="ew", padx=5, pady=2)
                cells.append(item)
            self.cells.append(cells)
        self.cells[0][1].configure(text="Temps local")
        self.legend = label(win, 13, height=2)
        shortcuts = row()
        self.hold = button(shortcuts, "Pause", "HOLD")
        self.quick = {n: button(shortcuts, f"{n} %", n) for n in (50, 100, 200)}
        form = row()
        tk.Label(form, bg=BG, fg=INK, text="Vitesse 1 à 400 %", font=("Helvetica", -14)).pack(side="left")
        self.value = tk.StringVar(win)
        self.entry = ttk.Entry(form, width=5, textvariable=self.value, justify="right")
        self.entry.pack(side="left", padx=8, ipady=4)
        self.entry.bind("<Return>", lambda _: "break")
        self.entry.bind("<KP_Enter>", lambda _: "break")
        self.submit = button(form, "Appliquer à la répétition", "SET")
        self.message = label(win, 14, GOLD, 2)
        self.filling = False
        self.draft = None
        watch_write(win, self.host.sequence, self.changed)
        watch_write(win, self.value, self.edited)
        self.read()
        win.update_idletasks()
        if self.win is win:
            win.minsize(max(586, win.winfo_reqwidth()), win.winfo_reqheight())
        return self.win

    def notice(self, message, color=GOLD):
        if self.win:
            self.message.configure(text=message, fg=color)

    def buttons(self):
        if not self.win:
            return
        self.read_button.configure(state="normal" if self.allowed() else "disabled")
        active = self.current()
        for item in (self.hold, *self.quick.values()):
            item.configure(state="normal" if active else "disabled")
        stale = self.draft is not None and self.draft is not self.epoch
        self.submit.configure(state="normal" if active and self.target() and not stale else "disabled")
        if active and stale:
            self.notice("Saisie périmée. Lire la séquence pour reprendre la valeur des copies.")
        elif active and not self.target():
            self.notice("Saisir une vitesse entière de 1 à 400 %.")

    def controls(self):
        if self.process is not self.host.process:
            self.process = self.host.process
            self.stamp = self.spent = self.high = 0
            self.previous = self.last = self.dated = None
            self.stop("Nouveau moteur. Désigner un titulaire puis relire la séquence.")
        self.button.configure(state="normal" if self.allowed() else "disabled")
        if self.win:
            self.render()

    def render(self):
        if not self.win:
            return
        h, p = self.host, self.sample
        lease = h.lease
        self.identity.configure(text=(f"Nœud {lease.owner} · Bail {lease.generation}"
                                      f" · Pub. {lease.commit}") if lease else
                                "Contrôle inactif. Désigner un titulaire dans la répétition.")
        self.clock.configure(text=(f"Date des copies {p.stamp} ms · {p.copies}/3 concordantes")
                             if p else "Aucun relevé confirmé.")
        title = f"Séquence {self.selected() or '—'}"
        if p:
            title = f"S{p.seq}   /   Cue {p.cue}   ·   {p.rate} %" if p.cue else f"S{p.seq}   /   À l’arrêt"
        self.heading.configure(text=title)
        active = p is not None and p.cue is not None
        held = bool(active and p.state == "HELD")
        state = "En pause" if held else "Lecture"
        self.played.configure(text=(f"{state}   ·   Temps local joué   {p.elapsed},{p.fraction:02d} ms")
                              if active else "Séquence indiquée dans la fenêtre de répétition.",
                              fg=GOLD if held else GREEN if active else MUTED)
        self.cells[0][2].configure(text="Après reprise" if held else "Temps estimé")
        for cells, remainder in zip(self.cells[1:], (p.transition, p.follow) if active else (None, None)):
            cells[1].configure(text=duration(remainder))
            cells[2].configure(text=duration(p.estimate(remainder) if active else None))
        self.legend.configure(text="Estimation à vitesse constante, arrondie à la milliseconde supérieure.\n"
                              "Les départs automatiques nécessitent un prélèvement de trame.")
        self.hold.configure(text="Reprendre" if held else "Pause")
        value = str(p.rate) if active else ""
        if self.draft is None and self.value.get() != value:
            self.filling = True
            self.value.set(value)
            self.filling = False
        self.buttons()

    def close(self, destroy=True):
        if self.win is None:
            return
        win, self.win = self.win, None
        self.stop("")
        self.presses.clear()
        if destroy:
            win.destroy()
        self.identity = self.clock = self.heading = self.played = self.cells = self.legend = None
        self.read_button = self.hold = self.quick = self.value = self.entry = self.submit = self.message = None
