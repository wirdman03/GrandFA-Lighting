"""Émission de tempo MIDI. Seul le moteur cadence les impulsions."""
from collections import deque
from dataclasses import dataclass
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import BG, PANEL, INK, DIM, GOLD, LIVE, ERROR, FIELD, desktop_metrics, watch_write
    from .midi_ports import MAX, REPLACEMENTS, TAGS, enable, fields, number, parse_status, visible
else:
    from gridview import BG, PANEL, INK, DIM, GOLD, LIVE, ERROR, FIELD, desktop_metrics, watch_write
    from midi_ports import MAX, REPLACEMENTS, TAGS, enable, fields, number, parse_status, visible


STATES = {"OFF": ("Arrêtée", DIM), "RUNNING": ("Envoi actif", LIVE), "LOST": ("Horloge perdue", ERROR)}
FAULTS = {"REGRESSION": "Retour en arrière de l’horloge du poste.",
          "LATE": "Retard d’au moins une demi-période.",
          "OUTPUT": "Sortie indisponible ou impulsion refusée.",
          "OVERFLOW": "Limite de calcul de l’horloge atteinte."}
LABELS = {"START": "Démarrer", "TEMPO": "Changer le tempo", "RESUME": "Reprendre"}
METRICS = ("count", "p50_us", "p95_us", "max_us", "drift_us", "ppm_milli")
FIELDS = ("port", "lease", "generation", "state", "bpm_milli", "ticks", "position_ms", "last_us",
          "deadline_us", "losses", "fault", *("send_"+k for k in METRICS), "witness",
          *("recv_"+k for k in METRICS), "recv_pending", "recv_missing", "recv_duplicates", "recv_stale")
POLL, TIMEOUT, REVIEW = .5, 4., 20.
PERIOD = 2_500_000_000       # µs × milli-BPM à 24 impulsions par noire
MINIMUM, MAXIMUM = 30_000, 300_000


def parse_bpm(text):
    match = re.fullmatch(r"([0-9]{2,3})(?:[.,]([0-9]{1,3}))?", text.strip(" "))
    if match:
        bpm = 1000*int(match[1])+int((match[2] or "").ljust(3, "0"))
        if MINIMUM <= bpm <= MAXIMUM:
            return bpm
    raise ValueError("Saisir 30 à 300 BPM, avec trois décimales au plus.")


def decimal(value):
    sign = "−" if value < 0 else ""
    whole, fraction = divmod(abs(value), 1000)
    return sign+f"{whole},{fraction:03d}"


def tap_bpm(times, now_us):
    """Médiane sur cinq intervalles au plus. Une pause démarre une nouvelle série."""
    if times and not 200_000 <= now_us-times[-1] <= 2_000_000:
        times.clear()
    times.append(now_us)
    if len(times) < 2:
        return None
    intervals = sorted(b-a for a, b in zip(times, list(times)[1:]))
    n = len(intervals)
    twice = intervals[(n-1)//2]+intervals[n//2]
    return (120_000_000_000+twice//2)//twice


def signed(raw):
    if raw == "-":
        return None
    if not re.fullmatch(r"[+-]?[0-9]{1,39}", raw) or not -2**127 <= int(raw) < 2**127:
        raise ValueError
    return int(raw)


def optional(raw, low=0, high=MAX):
    return None if raw == "-" else number(raw, low, high)


class Clock(NamedTuple):
    port: int | None
    lease: int | None
    generation: int
    state: str
    bpm: int
    ticks: int
    position: int
    last: int | None
    deadline: int | None
    losses: int
    fault: str
    p50: int | None
    p95: int | None
    peak: int | None
    drift: int | None
    ppm: int | None

    @property
    def identity(self):
        return self.port, self.lease, self.generation, self.state, self.bpm

    @property
    def threshold(self):
        return (PERIOD//2+self.bpm-1)//self.bpm if self.bpm else None


def parse_clock(parts):
    try:
        values = fields(parts, FIELDS)
        port, lease, generation, state, bpm, ticks, position, last, deadline, losses, fault = values[:11]
        port, lease, generation = optional(port, 1, 65535), optional(lease, 1), number(generation)
        bpm, ticks, position = number(bpm), number(ticks), number(position)
        last, deadline, losses = optional(last), optional(deadline), number(losses)
        if (state not in STATES or (state == "OFF") != (port is None) or (port is None) != (lease is None)
                or (state == "RUNNING") != (deadline is not None)
                or state == "LOST" and (fault not in FAULTS or not losses)
                or state != "LOST" and fault != "-"
                or generation and not MINIMUM <= bpm <= MAXIMUM
                or not generation and (state != "OFF" or bpm or ticks or losses)
                or position != min(MAX, ticks*500//24) or last is not None and not ticks
                or deadline is not None and deadline <= (last or 0)):
            raise ValueError
        count, p50, p95, peak, drift, ppm = values[11:17]
        p50, p95, peak = optional(p50), optional(p95), optional(peak)
        drift, ppm = signed(drift), signed(ppm)
        if (number(count) != ticks or any((v is None) != (ticks == 0) for v in (p50, p95, peak))
                or ticks and not p50 <= p95 <= peak or (drift is None) != (ppm is None)
                or drift is not None and (ticks < 2 or last is None)
                or values[17:] != ["0", "0", "-", "-", "-", "-", "-", "0", "0", "0", "0"]):
            raise ValueError
        return Clock(port, lease, generation, state, bpm, ticks, position, last, deadline, losses,
                     fault, p50, p95, peak, drift, ppm)
    except ValueError:
        raise ValueError("Relevé d’horloge incomplet ou incohérent.") from None


class Output(NamedTuple):
    source: int
    generation: int
    key: str
    state: str

    @property
    def iid(self):
        return f"{self.source}-{self.generation}"


def parse_outputs(parts):
    try:
        outputs = {}
        for link in parse_status(parts).links.values():
            if link.direction == "OUT":
                output = Output(link.source, link.generation, link.key, link.state)
                outputs[output.iid] = output
        return outputs
    except ValueError:
        raise ValueError("Relevé des sorties MIDI incomplet ou incohérent.") from None


@dataclass(frozen=True)
class Choice:
    op: str
    output: Output
    identity: tuple
    bpm: int

    def command(self):
        if self.op == "START":
            return f"MCLOCK START {self.output.source} {self.output.generation} {self.bpm}"
        generation = self.identity[2]
        if self.op == "TEMPO":
            return f"MCLOCK TEMPO {generation} {self.bpm}"
        if self.op == "RESUME":
            return f"MCLOCK RESUME {generation}"
        raise ValueError("Opération inconnue.")

    def matches(self, clock):
        generation = self.identity[2]+int(self.op != "TEMPO")
        return clock.identity == (self.output.source, self.output.generation, generation, "RUNNING", self.bpm)


@dataclass
class Review:
    choice: Choice
    deadline: float
    approved: bool = False


@dataclass
class Read:
    clock_tag: str
    midi_tag: str
    deadline: float
    review: Review | None = None
    clock: Clock | None = None
    outputs: dict | None = None


@dataclass
class Write:
    op: str
    deadline: float
    choice: Choice | None = None
    generation: int | None = None


def row(parent, side="top"):
    item = tk.Frame(parent, bg=parent["bg"])
    item.pack(side=side, fill="x", pady=2)
    return item


def label(parent, text="", color=DIM, size=14, side="left", **options):
    item = tk.Label(parent, bg=parent["bg"], text=text, fg=color, justify="left", anchor="w",
                    font=("Helvetica", -size, "bold"), **options)
    item.pack(side=side, padx=(0, 4), fill="x", expand=options.get("width") == 1)
    return item


def button(parent, text, command, side="left"):
    item = ttk.Button(parent, text=text, style="Tempo.TButton", width=0, command=command)
    item.pack(side=side, padx=2, ipady=4)
    return item


class Tempo:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        self.win.title("GrandFA   /   Tempo MIDI pour MadMapper")
        self.win.geometry(f"{max(930, min(1060, self.win.winfo_screenwidth()-42))}x"
                          f"{max(610, min(706, self.win.winfo_screenheight()-92))}")
        self.win.minsize(930, 610)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Unmap>", self.hidden, add="+")
        self.win.bind("<Deactivate>", self.hidden, add="+")
        self.closed = self.edited = self.setting = False
        self.process = self.timer = self.pending = self.review = self.status = self.previous = None
        self.next_poll = 0.
        self.outputs = {}
        self.taps = deque(maxlen=6)
        self.bpm = tk.StringVar(self.win, "120,000")
        self.key = tk.StringVar(self.win)
        self.layout()
        watch_write(self.win, self.bpm, self.changed)
        self.render()
        self.tick()

    def layout(self):
        style = ttk.Style(self.win)
        style.configure("Tempo.TButton", font=("Helvetica", -14), padding=(3, 3))
        style.configure("Tempo.Treeview", rowheight=27, font=("Helvetica", -14))
        style.configure("Tempo.Treeview.Heading", font=("Helvetica", -13, "bold"))
        header = row(self.win)
        label(header, "MadMapper   /   Tempo MIDI", INK, 19)
        self.badge = label(header, "État inconnu", GOLD, 17)
        self.emergency = button(header, "Arrêt de secours", lambda: self.off(True), "right")
        self.stop = button(header, "Arrêter l’horloge", self.off, "right")
        self.refresh_button = button(header, "Relire", self.refresh, "right")

        footer = row(self.win, "bottom")
        self.confirm_button = button(footer, "Confirmer", self.confirm, "right")
        self.cancel_button = button(footer, "Annuler", self.cancel, "right")
        self.info = tk.Label(footer, bg=BG, fg=DIM, height=3, width=1, anchor="w", justify="left",
                             wraplength=620, font=("Helvetica", -14, "bold"))
        self.info.pack(fill="x", expand=True)
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=4)
        body.rowconfigure(0, weight=1)
        body.columnconfigure((0, 1), weight=1, uniform="tempo")
        left, right = [tk.Frame(body, bg=PANEL, padx=11, pady=8) for _ in range(2)]
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))

        label(row(left), "1   Sorties MIDI ouvertes", INK, 17)
        table = tk.Frame(left, bg=PANEL)
        table.pack(fill="both", expand=True, pady=(4, 7))
        self.ports = ttk.Treeview(table, columns=("port", "generation", "state"), show="headings",
                                  height=4, selectmode="browse", style="Tempo.Treeview")
        for column, title, width in (("port", "Sortie", 78), ("generation", "Génération", 177),
                                     ("state", "État", 102)):
            self.ports.heading(column, text=title)
            self.ports.column(column, width=width, minwidth=50, anchor="center")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.ports.yview)
        scroll.pack(side="right", fill="y")
        self.ports.configure(yscrollcommand=scroll.set)
        self.ports.pack(fill="both", expand=True)
        self.ports.bind("<<TreeviewSelect>>", self.selection_changed)
        self.hint = tk.Label(table, bg=FIELD, fg=DIM, justify="center", wraplength=310,
                             font=("Helvetica", -14, "bold"))
        line = row(left)
        label(line, "Clé locale")
        ttk.Entry(line, textvariable=self.key, state="readonly", font=("Helvetica", -14)).pack(
            fill="x", expand=True, ipady=3)
        self.route = label(row(left), size=13, width=1, height=2, wraplength=390)

        line = row(left)
        label(line, "2   Tempo proposé", INK, 17)
        self.tap_button = button(line, "TAP", self.tap, "right")
        self.recall = button(line, "Tempo actuel", self.current, "right")
        line = row(left)
        self.entry = ttk.Entry(line, textvariable=self.bpm, width=8, justify="center",
                               font=("Helvetica", -19, "bold"))
        self.entry.pack(side="left", ipady=4, padx=(0, 6))
        for step, title in ((-1000, "−1"), (-100, "−0,1"), (100, "+0,1"), (1000, "+1")):
            button(line, title, lambda n=step: self.step(n))
        self.preview = label(row(left), size=13, width=1)
        actions = row(left)
        self.actions = {op: button(actions, title+"…", lambda verb=op: self.prepare(verb))
                        for op, title in LABELS.items()}
        self.actions["TEMPO"].configure(text="Appliquer…")

        label(row(right), "Impulsions F8   ·   24 par noire", INK, 17)
        self.rate = label(row(right), "— BPM", INK, 30, width=1)
        self.segment = label(row(right), width=1)
        self.counters = label(row(right), color=INK, width=1)
        self.position = label(row(right), width=1)
        self.health = label(row(right), width=1, height=2, wraplength=392)
        label(row(right), "Retard d’envoi local", INK, 17)
        self.graph = tk.Canvas(right, bg=FIELD, width=320, height=82, highlightthickness=0)
        self.graph.pack(fill="both", expand=True, pady=3)
        self.graph.bind("<Configure>", self.draw)
        self.limit = label(row(right), size=13, width=1)
        self.drift = label(row(right), width=1, size=13)
        self.ppm = label(row(right), width=1, size=13)
        label(row(right), "Réception MadMapper non mesurée", GOLD, 16)
        label(row(right), "Aucun témoin de réception. Pas de transport FA, FB ou FC.", size=13,
              width=1, height=2, wraplength=390)

    def say(self, message, color=DIM):
        self.info.configure(text=message, fg=color)

    def draw(self, _event=None):
        graph, s = self.graph, self.status
        graph.delete("all")
        width, height = graph.winfo_width(), graph.winfo_height()
        if width < 210 or height < 50:
            return
        font = ("Helvetica", -13, "bold")
        if not s or s.peak is None:
            graph.create_text(width/2, height/2, font=font, fill=DIM, text="Aucun envoi mesuré")
            return
        start, end = 76, width-98
        if len(str(s.peak)) > 9:
            end = width-185
        scale = max(0, end-start)/max(s.threshold, s.peak)
        for i, (title, value) in enumerate((("Médiane", s.p50), ("P95", s.p95), ("Pic", s.peak))):
            y = (2*i+1)*height/6
            graph.create_text(8, y, text=title, fill=DIM, font=font, anchor="w")
            if scale:
                graph.create_rectangle(start, y-5, end, y+5, fill=PANEL, outline="")
                graph.create_rectangle(start, y-5, start+value*scale, y+5, fill=LIVE, outline="")
            graph.create_text(width-7, y, text=f"{value} µs", fill=INK, font=font, anchor="e")
        x = start+s.threshold*scale
        graph.create_line(x, 5, x, height-5, width=2, fill=GOLD)

    def render(self):
        s = self.status
        state, color = STATES[s.state] if s else (("État inconnu", GOLD) if self.process else ("Hors ligne", ERROR))
        self.badge.configure(text=state, fg=color)
        self.rate.configure(text=f"{decimal(s.bpm)} BPM" if s and s.bpm else "— BPM", fg=color)
        segment = f"Segment {s.generation}" if s and s.generation else "Aucun démarrage"
        route = f"Sortie {s.port}" if s and s.port else "Sans sortie réservée"
        self.segment.configure(text=f"{route}   ·   {segment}" if s else "—")
        self.counters.configure(text=f"{s.ticks} impulsions   ·   {s.losses} pertes" if s else "—")
        self.position.configure(text=f"Position musicale   {s.position} ms   ·   base 120 BPM" if s else "—")
        if not s:
            health, color = "État à vérifier. Aucune reprise automatique.", GOLD
        elif (s.generation == MAX and s.state != "RUNNING") or (s.ticks == MAX and s.state == "LOST"):
            health, color = "Compteur saturé. Un nouveau segment est impossible.", ERROR
        elif s.state == "OFF":
            health = "Dernier relevé conservé." if s.generation else "Aucune impulsion en cours."
        elif s.state == "LOST":
            health = FAULTS[s.fault]+" Contrôler la sortie avant de reprendre."
        else:
            health = "La fermeture de cette vue laisse l’horloge active."
        self.health.configure(text=health, fg=color)
        self.limit.configure(text=f"Trait jaune   ·   limite actuelle de retard {s.threshold} µs"
                             if s and s.threshold else "Limite de retard   ·   une demi-période")
        drift = f"{s.drift:+d} µs" if s and s.drift is not None else "—"
        ppm = (("+" if s.ppm >= 0 else "")+decimal(s.ppm)+" ppm"
               if s and s.ppm is not None else "—")
        self.drift.configure(text="Dérive du segment   "+drift)
        self.ppm.configure(text="Écart relatif   "+ppm)
        self.draw()
        self.show_ports()
        self.selection_changed()

    def show_ports(self):
        s = self.status
        active = bool(s and s.port)
        self.ports.configure(selectmode="none" if active else "browse")
        for iid in self.ports.get_children():
            if iid not in self.outputs:
                self.ports.delete(iid)
        for index, (iid, output) in enumerate(self.outputs.items()):
            current = active and (s.port, s.lease) == (output.source, output.generation)
            state = "Défaut" if output.state == "FAULT" else "Réservée" if current else "Ouverte"
            values = (output.source, output.generation, state)
            if self.ports.exists(iid):
                self.ports.item(iid, values=values)
            else:
                self.ports.insert("", index, iid=iid, values=values)
        if active:
            iid = f"{s.port}-{s.lease}"
            if iid in self.outputs:
                if self.ports.selection() != (iid,):
                    self.ports.selection_set(iid)
                    self.ports.see(iid)
            elif self.ports.selection():
                self.ports.selection_remove(*self.ports.selection())
        if self.outputs:
            self.hint.place_forget()
        else:
            self.hint.configure(text="Ouvrir une sortie dans « Ports MIDI », puis relire."
                                if s else "En attente des sorties ouvertes")
            self.hint.place(relx=.49, rely=.6, anchor="center")

    def selected(self):
        selection = self.ports.selection()
        return self.outputs.get(selection[0]) if len(selection) == 1 else None

    def selection_changed(self, _event=None):
        output = self.selected()
        key = bytes.fromhex(output.key).decode("ascii") if output else ""
        if self.key.get() != key:
            self.key.set(key)
        color = DIM
        if self.status and self.status.port and not output:
            text, color = "Sortie réservée absente ou remplacée. Arrêter l’horloge.", ERROR
        elif output and output.state == "FAULT":
            text, color = "Sortie en défaut. Vérifier la liaison dans « Ports MIDI ».", ERROR
        elif self.status and self.status.port:
            text = "Sortie réservée à l’horloge. Arrêter avant tout changement de sortie."
        elif output:
            text = "Vérifier le routage vers MadMapper. Cette sortie sera réservée à l’horloge."
        else:
            text = "Sélectionner une sortie existante. Aucun port ne sera ouvert ici."
        self.route.configure(text=text, fg=color)
        if self.review and not self.valid(self.review):
            self.cancel()
        self.controls()

    def changed(self, *_):
        if not self.setting:
            self.edited = True
            self.taps.clear()
            self.cancel()
        self.controls()

    def set_bpm(self, bpm, edited=True):
        self.setting = True
        try:
            self.bpm.set(decimal(bpm))
        finally:
            self.setting = False
        self.edited = edited

    def current(self):
        if self.status and self.status.bpm:
            self.cancel()
            self.taps.clear()
            self.set_bpm(self.status.bpm, False)

    def step(self, delta):
        self.cancel()
        self.taps.clear()
        try:
            value = parse_bpm(self.bpm.get())
        except ValueError as exc:
            self.say(str(exc), GOLD)
            return
        self.set_bpm(max(MINIMUM, min(MAXIMUM, value+delta)))

    def tap(self):
        self.cancel()
        bpm = tap_bpm(self.taps, round(time.monotonic()*1_000_000))
        if bpm is not None:
            self.set_bpm(bpm)
            n = len(self.taps)-1
            self.say(f"Proposition locale sur {n} intervalle{'s' if n > 1 else ''}. Aucun changement en sortie.")
        else:
            self.say("Taper encore sur TAP à chaque noire. La proposition reste locale.")

    def choice(self, op):
        s, output = self.status, self.selected()
        if not s or not output or output.state != "ON" or op not in LABELS:
            return None
        if op != "TEMPO" and (s.generation == MAX or op == "RESUME" and s.ticks == MAX):
            return None
        if op == "START":
            if s.state != "OFF":
                return None
        elif (s.port, s.lease) != (output.source, output.generation):
            return None
        if op == "RESUME":
            return Choice(op, output, s.identity, s.bpm) if s.state == "LOST" else None
        try:
            bpm = parse_bpm(self.bpm.get())
        except ValueError:
            return None
        if op == "TEMPO" and (s.state != "RUNNING" or bpm == s.bpm):
            return None
        return Choice(op, output, s.identity, bpm)

    def controls(self):
        online = self.connected()
        busy = isinstance(self.pending, Write)
        idle = online and not busy and not self.review
        for op, item in self.actions.items():
            enable(item, idle and self.choice(op))
        enable(self.stop, online and not busy and self.status and self.status.port)
        enable(self.emergency, online)
        enable(self.refresh_button, idle and self.pending is None)
        enable(self.recall, self.status and self.status.bpm)
        enable(self.confirm_button, self.review and not self.review.approved)
        enable(self.cancel_button, self.review)
        self.confirm_button.configure(text="Confirmer l’envoi" if self.review else "Confirmer")
        try:
            bpm = parse_bpm(self.bpm.get())
            interval = decimal((PERIOD+bpm//2)//bpm)
            self.preview.configure(text=f"{decimal(bpm)} BPM   ·   intervalle moyen de {interval} ms", fg=DIM)
        except ValueError as exc:
            self.preview.configure(text=str(exc), fg=GOLD)

    def prepare(self, op):
        if not self.connected() or self.review or isinstance(self.pending, Write):
            return
        choice = self.choice(op)
        if not choice:
            self.say("Vérifier la sortie, l’état et le tempo proposé.", GOLD)
            return
        self.review = Review(choice, time.monotonic()+REVIEW)
        self.say(f"{LABELS[op]} à {decimal(choice.bpm)} BPM sur la sortie {choice.output.source}, "
                 f"génération {choice.output.generation} ? Envoi MIDI réel. La frise suit "
                 "cette horloge et ses repères peuvent déclencher des cues.", ERROR)
        self.controls()

    def valid(self, review):
        return (self.connected() and self.review is review and time.monotonic() < review.deadline
                and self.choice(review.choice.op) == review.choice)

    def confirm(self):
        review = self.review
        if not review or review.approved or isinstance(self.pending, Write):
            return
        if not self.valid(review):
            self.cancel()
            return
        review.approved = True
        self.say("Vérification de la sortie et de l’horloge. L’arrêt reste disponible.", GOLD)
        # Une consultation partie avant la confirmation ne valide jamais l’ordre.
        self.read(review)

    def cancel(self, _event=None):
        if self.review:
            self.review = None
            self.say("Confirmation annulée. Aucun nouvel ordre transmis.", GOLD)
            self.controls()

    def hidden(self, event):
        if event.widget == self.win:
            self.cancel()

    def off(self, emergency=False):
        if not self.connected():
            return
        if not emergency and (not self.status or not self.status.port or isinstance(self.pending, Write)):
            return
        generation = None if emergency else self.status.generation
        self.review = None
        self.pending = Write("OFF", time.monotonic()+TIMEOUT, generation=generation)
        self.say("Arrêt de l’horloge demandé. Attendre le retour du moteur.", GOLD)
        self.controls()
        self.desk.dispatch("MCLOCK OFF"+("" if emergency else f" {generation}"))

    def refresh(self):
        if self.connected() and not self.pending and not self.review:
            self.read()

    def read(self, review=None):
        request = Read(f"#{next(TAGS) & MAX}", f"#{next(TAGS) & MAX}", time.monotonic()+TIMEOUT, review)
        self.pending = request
        self.controls()
        self.desk.dispatch("MCLOCK STATUS "+request.clock_tag[1:])
        if self.pending is request and self.connected():
            self.desk.dispatch("MIDI STATUS "+request.midi_tag[1:])

    def accept(self, request, clock, outputs):
        previous = self.previous
        if (isinstance(request, Write) and request.op == "RESUME" and previous
                and (clock.ticks < previous.ticks or clock.losses != previous.losses)):
            raise ValueError("Le compteur a changé de manière inattendue à la reprise.")
        if previous and (clock.generation < previous.generation
                         or clock.generation == previous.generation and
                         (clock.ticks < previous.ticks or clock.losses < previous.losses
                          or previous.state == "OFF" and clock.state != "OFF"
                          or previous.state == "LOST" and clock.state == "RUNNING"
                          or clock.port and clock.identity[:2] != previous.identity[:2])):
            raise ValueError("Réponse d’une autre génération ou antérieure au dernier relevé.")
        if any(iid in self.outputs and self.outputs[iid].key != out.key for iid, out in outputs.items()):
            raise ValueError("La clé d’une sortie a changé sans nouvelle génération.")
        self.status = self.previous = clock
        self.outputs = outputs
        self.pending = None
        self.next_poll = time.monotonic()+(POLL if clock.port or self.review else 1.5)
        if not self.edited and clock.bpm and self.bpm.get() != decimal(clock.bpm):
            self.set_bpm(clock.bpm, False)
        if isinstance(request, Write):
            message = {"START": "Envoi démarré.", "TEMPO": "Tempo modifié.", "RESUME": "Envoi repris.",
                       "OFF": "Horloge arrêtée. La sortie MIDI reste indépendante."}
            self.say(message[request.op], LIVE)
            self.next_poll = time.monotonic()
        elif previous and previous.state != clock.state:
            self.say("État de l’horloge modifié. Vérifier la sortie avant de poursuivre.", GOLD)
        self.render()
        if not isinstance(request, Read) or not request.review:
            return
        review = request.review
        if not review.approved or not self.valid(review):
            return
        choice = review.choice
        self.review = None
        self.pending = Write(choice.op, time.monotonic()+TIMEOUT, choice)
        self.say("Ordre transmis une fois. Attendre le retour du moteur.", GOLD)
        self.controls()
        self.desk.dispatch(choice.command())

    def reset(self, reason, color=GOLD, retry=True):
        self.pending = self.status = self.review = None
        self.outputs.clear()
        self.taps.clear()
        self.next_poll = time.monotonic()+POLL if retry else float("inf")
        self.say(reason, color)
        self.render()

    def fail(self, reason):
        retry = isinstance(self.pending, Write)
        self.reset(reason+" Aucun ordre répété. Relire ou utiliser l’arrêt de secours.", ERROR, retry)

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        proc = self.desk.proc
        now = time.monotonic()
        if proc is None or proc.poll() is not None:
            if self.process is not None:
                self.previous = self.process = None
                self.reset("Liaison perdue. Vérifier l’état de l’horloge à la reprise.", ERROR)
        elif proc is not self.process:
            self.process = proc
            self.previous = None
            self.reset("Consultation seule. Le tempo proposé reste local jusqu’à confirmation.", DIM)
            self.read()
        elif self.pending and now >= self.pending.deadline:
            self.fail("Délai de réponse dépassé.")
        else:
            if self.review and now >= self.review.deadline:
                self.cancel()
            if not self.pending and now >= self.next_poll:
                self.read()
        if not self.closed:
            self.timer = self.win.after(115, self.tick)

    def receive(self, message):
        head = message.split(" ", 3)
        if len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        own = head[1] == "MCLOCK"
        if not self.connected():
            return own
        ok = head[0] == "OK"
        pending = self.pending
        stopping = isinstance(pending, Write) and pending.op == "OFF"
        if not own and head[1:3] != ["MIDI", "STATUS"]:
            if ok and (head[1] in REPLACEMENTS or head[1] == "RELEASE" or head[1:3] in (
                    ["STOP", "ALL"], ["TC", "STOP"], ["MIDI", "OUTPUT"], ["MIDI", "OFF"])):
                if not stopping:
                    self.reset("La session ou les sorties ont changé. Vérifier le routage.")
            return False
        try:
            op = head[2] if len(head) >= 3 else ""
            if op == "STATUS":
                if not isinstance(pending, Read):
                    return own
                tag = head[3].split(" ", 1)[0] if len(head) == 4 else ""
                if tag != (pending.clock_tag if own else pending.midi_tag):
                    return own
            elif not isinstance(pending, Write) or pending.op != op:
                if ok and not stopping:
                    self.reset("Commande d’horloge extérieure ou tardive. Vérifier l’état.", GOLD)
                return own
            if time.monotonic() >= pending.deadline or len(message) > 32768:
                raise ValueError("Réponse périmée ou trop longue.")
            if not ok:
                detail = visible(" ".join(message.split()[4 if op == "STATUS" else 3:]))[:90]
                raise ValueError("Refus du moteur. "+detail)
            if not message.isascii() or not message.isprintable():
                raise ValueError("Réponse de l’horloge illisible.")
            if isinstance(pending, Read):
                if own and pending.clock is None:
                    pending.clock = parse_clock(message.split()[4:])
                elif not own and pending.outputs is None:
                    pending.outputs = parse_outputs(message.split()[4:])
                else:
                    raise ValueError("Deux réponses pour une même consultation.")
                if pending.clock is not None and pending.outputs is not None:
                    self.accept(pending, pending.clock, pending.outputs)
            else:
                clock = parse_clock(message.split()[3:])
                if op == "OFF":
                    if clock.state != "OFF" or pending.generation not in (None, clock.generation):
                        raise ValueError("Arrêt non confirmé pour cette horloge.")
                elif not pending.choice.matches(clock):
                    raise ValueError("Accusé pour une autre sortie ou un autre tempo.")
                self.accept(pending, clock, self.outputs)
        except ValueError as exc:
            self.fail(str(exc))
        return own

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.process = self.pending = self.review = self.previous = self.status = None
        self.outputs.clear()
        if self.desk.tempo is self:
            self.desk.tempo = None
        if destroy:
            self.win.destroy()
