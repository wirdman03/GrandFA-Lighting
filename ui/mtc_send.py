"""Position vidéo MTC, sans commande de transport de la frise ni accès aux pilotes."""
from dataclasses import dataclass
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from .gridview import BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, ERROR, desktop_metrics, watch_write
    from .midi_ports import MAX, REPLACEMENTS, TAGS, enable, fields, number, parse_status, visible
    from .tempo import Output, button, label, optional, row
else:
    from gridview import BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, ERROR, desktop_metrics, watch_write
    from midi_ports import MAX, REPLACEMENTS, TAGS, enable, fields, number, parse_status, visible
    from tempo import Output, button, label, optional, row


RATES = {"24": "24", "25": "25", "29.97": "29,97 DF", "30": "30"}
STATES = {"OFF": ("Envoi arrêté", DIM), "RUNNING": ("Envoi actif", LIVE), "LOST": ("Envoi perdu", ERROR)}
SOURCES = {"PLAY": "Lecture interne ×1", "STILL": "Frise immobile", "BLOCKED": "Source incompatible"}
FAULTS = {
    "LATE": "Retard d’au moins la moitié d’un quart d’image.",
    "JUMP": "Saut ou dérive de la frise hors du segment.",
    "REFERENCE": "Aucune position de référence fraîche depuis 250 ms.",
    "REGRESSION": "Retour en arrière de l’horloge locale.",
    "OUTPUT": "Sortie indisponible ou message refusé.",
    "OVERFLOW": "Capacité du compteur MTC atteinte.",
}
ACTIONS = {"START": "Démarrer", "LOCATE": "Repérer", "RESUME": "Reprendre"}
FIELDS = ("state", "generation", "port", "lease", "rate", "source", "transport", "position_ms",
          "quarters", "losses", "max_late_us", "drift_us", "fault")
POLL, TIMEOUT, REVIEW = .4, 4., 20.


def frame_count(ms, rate):
    """Image contenant la position et nombre d'images d'un tour de cadran MTC."""
    if rate == "29.97":
        return ms * 30 // 1001, 144 * 17982
    fps = int(rate)
    return ms * fps // 1000, 86400 * fps


def timecode(ms, rate):
    """Même numérotation que le Full Frame du moteur. Aucun calcul flottant."""
    frame, day = frame_count(ms, rate)
    label_number = frame % day
    drop = rate == "29.97"
    if drop:
        blocks, inside = divmod(label_number, 17982)
        minutes = 0 if inside < 1800 else 1 + (inside - 1800) // 1798
        label_number += 18 * blocks + 2 * minutes
    seconds, ff = divmod(label_number, 30 if drop else int(rate))
    hh, rem = divmod(seconds, 3600)
    mm, ss = divmod(rem, 60)
    separator = ";" if drop else ":"
    return f"{hh:02}:{mm:02}:{ss:02}{separator}{ff:02}"


def threshold(rate):
    scale = 1001000 if rate == "29.97" else 1000000
    divisor = 8 * (30 if rate == "29.97" else int(rate))
    return (scale + divisor - 1) // divisor


@dataclass(frozen=True)
class Mtc:
    op: str
    tag: int
    state: str
    generation: int
    port: int | None
    lease: int | None
    rate: str | None
    source: str
    transport: int
    position_ms: int
    quarters: int
    losses: int
    max_late_us: int
    drift_us: int | None
    fault: str
    engaged: tuple[int, int, int] | None = None  # sortie, ouverture, segment

    @property
    def route(self):
        return self.port, self.lease, self.rate

    def older(self, old):
        return (self.generation < old.generation or self.transport < old.transport
                or self.transport == old.transport and self.source == old.source == "PLAY"
                and self.position_ms < old.position_ms
                or self.generation == old.generation and
                (self.quarters < old.quarters or self.losses < old.losses or self.max_late_us < old.max_late_us))

    @property
    def measured(self):
        return bool(self.rate and (self.quarters or self.max_late_us or self.drift_us is not None))


def parse_mtc(msg):
    """Valider une réponse complète pour le panneau et le bandeau du pupitre."""
    try:
        if not isinstance(msg, str) or len(msg) > 1024 or not msg.isascii() or not msg.isprintable():
            raise ValueError
        ok, family, op, raw, *values = msg.split(" ")
        if (ok != "OK" or family != "MTCOUT" or not raw.startswith("#")
                or op not in (*ACTIONS, "STATUS", "OFF")):
            raise ValueError
        tag = number(raw[1:])
        engaged = None
        if values and values[-1].startswith("pending="):
            output, opening, segment = values.pop()[8:].split(":")
            engaged = (number(output, 1, 65535), number(opening, 1), number(segment, 1))
        (state, generation, port, lease, rate, source, transport, position, quarters,
         losses, late, drift, fault) = fields(values, FIELDS)
        generation, transport, position = map(number, (generation, transport, position))
        quarters, losses, late = map(number, (quarters, losses, late))
        port, lease = optional(port, 1, 65535), optional(lease, 1)
        if drift == "-":
            drift = None
        elif re.fullmatch(r"[+-]?[0-9]{1,19}", drift) and -2**63 <= int(drift) < 2**63:
            drift = int(drift)
        else:
            raise ValueError
        if (state not in STATES or source not in SOURCES or rate not in (*RATES, "-")
                or (port is None) != (lease is None) or (state == "OFF") != (port is None)
                or state != "OFF" and (not generation or rate == "-")
                or state == "OFF" and (fault not in ("-", "OUTPUT") or drift is not None)
                or state == "RUNNING" and (source != "PLAY" or fault != "-")
                or state == "LOST" and (fault not in FAULTS or not losses)
                or not generation and (quarters or losses or late or rate != "-" or fault != "-")
                or op in ("OFF", "LOCATE") and state != "OFF"
                or op == "LOCATE" and (not generation or rate == "-" or source != "STILL" or fault != "-")
                or op in ("START", "RESUME") and state != "RUNNING"):
            raise ValueError
        if engaged and (op not in ("STATUS", "OFF") or not tag and op != "OFF"
                        or state not in ("OFF", "LOST") or rate == "-" or engaged[2] != generation
                        or state == "LOST" and engaged[:2] != (port, lease)
                        or op == "OFF" and fault != "-"):
            raise ValueError
        return Mtc(op, tag, state, generation, port, lease, None if rate == "-" else rate,
                   source, transport, position, quarters, losses, late, drift, fault, engaged)
    except ValueError:
        raise ValueError("État MTC incomplet ou incohérent.") from None


@dataclass(frozen=True)
class Choice:
    op: str
    output: Output
    rate: str
    generation: int
    transport: int
    master: str
    position: int | None  # position exacte en repérage, variable pendant la lecture

    def command(self, tag):
        guard = f"{self.generation} {self.transport}"
        if self.op == "RESUME":
            return f"MTCOUT RESUME {tag} {guard}"
        out = self.output
        line = f"MTCOUT {self.op} {tag} {out.source} {out.generation} {out.key} {self.rate} {guard}"
        return line if self.op == "START" else f"{line} {self.position}"

    def matches(self, s):
        if (s.op != self.op or s.transport != self.transport or s.generation != self.generation + 1
                or s.rate != self.rate or s.fault != "-"):
            return False
        if self.op == "LOCATE":
            return s.state == "OFF" and s.source == "STILL" and s.position_ms == self.position
        return s.state == "RUNNING" and (s.port, s.lease) == (self.output.source, self.output.generation)


@dataclass
class Review:
    choice: Choice
    deadline: float
    approved: bool = False


@dataclass
class Read:
    tag: int
    midi_tag: int
    deadline: float
    review: Review | None = None
    mtc: Mtc | None = None
    outputs: dict | None = None
    master: str | None = None
    inputs: frozenset[str] = frozenset()
    receipt: Mtc | None = None


@dataclass
class Write:
    op: str
    tag: int
    deadline: float
    choice: Choice | None = None
    generation: int | None = None
    interrupted: bool = False


def next_tag():
    return next(TAGS) & MAX or 1


class MtcSend:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        self.win.title("GrandFA   /   Position vidéo · MTC")
        self.win.geometry(f"{max(910, min(1060, self.win.winfo_screenwidth()-40))}x"
                          f"{max(600, min(706, self.win.winfo_screenheight()-92))}")
        self.win.minsize(910, 600)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Unmap>", self.hidden, add="+")
        self.win.bind("<Deactivate>", self.hidden, add="+")
        self.closed = self.setting = False
        self.timing = None
        self.timer = self.process = self.status = self.previous = self.pending = self.review = None
        self.outputs = {}
        self.master = self.contact = None
        self.inputs = frozenset()
        self.next_poll = 0.
        self.rate = tk.StringVar(self.win, "25")
        self.key = tk.StringVar(self.win)
        self.layout()
        watch_write(self.win, self.rate, self.rate_changed)
        self.render()
        self.tick()

    def layout(self):
        style = ttk.Style(self.win)
        style.configure("Tempo.TButton", font=("Helvetica", -14), padding=(3, 3))
        style.configure("Mtc.Toolbutton", font=("Helvetica", -14, "bold"), padding=(4, 4))
        style.configure("Mtc.Treeview", rowheight=28, font=("Helvetica", -14))
        style.configure("Mtc.Treeview.Heading", font=("Helvetica", -13, "bold"))
        header = row(self.win)
        label(header, "Position vidéo   /   MTC", INK, 20)
        self.badge = label(header, color=GOLD, size=17)
        self.emergency = button(header, "Arrêt de secours", lambda: self.off(True), "right")
        self.stop = button(header, "Arrêter MTC", self.off, "right")
        self.refresh_button = button(header, "Relire", self.refresh, "right")

        footer = row(self.win, "bottom")
        self.confirm_button = button(footer, "Confirmer l’envoi", self.confirm, "right")
        self.cancel_button = button(footer, "Annuler", self.cancel, "right")
        self.info = label(footer, color=INK, width=1, height=3, wraplength=595)
        warning = row(self.win, "bottom")
        label(warning, "Fermer laisse l’envoi actif. L’arrêt MTC reste accessible depuis le bandeau du pupitre.",
              GOLD, size=14, width=1)
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=4)
        body.rowconfigure(0, weight=1)
        body.columnconfigure((0, 1), weight=1, uniform="mtc")
        left, right = [tk.Frame(body, bg=PANEL, padx=11, pady=8) for _ in range(2)]
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))

        label(row(left), "1   Sortie MIDI dédiée", INK, 17)
        frame = tk.Frame(left, bg=PANEL)
        frame.pack(fill="both", expand=True, pady=(4, 7))
        self.ports = ttk.Treeview(frame, columns=("port", "generation", "state"), show="headings",
                                  height=4, selectmode="browse", style="Mtc.Treeview")
        for key, name, width in (("port", "Sortie", 70), ("generation", "Génération", 186),
                                 ("state", "État", 96)):
            self.ports.heading(key, text=name)
            self.ports.column(key, width=width, minwidth=50, anchor="center")
        scrollbar = ttk.Scrollbar(frame, command=self.ports.yview)
        scrollbar.pack(side="right", fill="y")
        self.ports.configure(yscrollcommand=scrollbar.set)
        self.ports.pack(fill="both", expand=True)
        self.ports.bind("<<TreeviewSelect>>", self.selection_changed)
        self.empty = tk.Label(frame, bg=FIELD, fg=DIM, justify="center", wraplength=320,
                              font=("Helvetica", -14, "bold"))
        line = row(left)
        label(line, "Clé locale")
        self.key_field = ttk.Entry(line, textvariable=self.key, state="readonly", font=("Helvetica", -14))
        self.key_field.pack(fill="x", expand=True, ipady=4)
        self.route = label(row(left), size=13, width=1, height=2, wraplength=388)
        label(row(left), "2   Cadence vidéo   ·   images par seconde", INK, 16)
        line = row(left)
        self.options = {}
        for code, name in RATES.items():
            option = ttk.Radiobutton(line, text=name, value=code, variable=self.rate,
                                     style="Mtc.Toolbutton", width=0)
            option.pack(side="left", padx=2, fill="x", expand=True, ipady=3)
            self.options[code] = option
        self.help = label(row(left), width=1, height=2, wraplength=388)
        line = row(left)
        self.actions = {op: button(line, title+"…", lambda action=op: self.prepare(action))
                        for op, title in ACTIONS.items()}

        for control in (*self.actions.values(), self.confirm_button, self.stop, self.emergency):
            control.bind("<ButtonPress-1>", self.press)
            control.bind("<ButtonRelease-1>", self.release)
            for key in ("<<Invoke>>", "<space>", "<Return>", "<KP_Enter>"):
                if control.bind_class("TButton", key):
                    control.bind(key, self.activate)

        label(row(right), "Frise   /   Position de référence", INK, 17)
        self.position = label(row(right), "--:--:--:--", INK, width=1)
        self.position.configure(font=("Courier", -39, "bold"))
        self.reference = label(row(right), color=INK, size=15, width=1)
        self.address = label(row(right), width=1, size=13)
        self.counters = label(row(right), width=1, size=13, height=2, wraplength=394)
        self.health = label(row(right), width=1, height=2, wraplength=388)
        timing = row(right)
        label(timing, "Mesures locales", INK, 17)
        self.analyze = button(timing, "Diagnostic…", self.open_timing, "right")
        self.graph = tk.Canvas(right, bg=FIELD, width=305, height=64, highlightthickness=0)
        self.graph.pack(fill="both", expand=True, pady=3)
        self.graph.bind("<Configure>", self.draw)
        self.delay = label(row(right), width=1, size=13)
        self.offset = label(row(right), width=1, size=13)
        label(row(right), "Réception MadMapper non mesurée", GOLD, 15)
        label(row(right), "L’arrêt MTC n’arrête ni la frise ni le port MIDI.", size=13, width=1)

    def open_timing(self):
        if self.timing is None:
            if __package__:
                from .mtc_report import Timing
            else:
                from mtc_report import Timing
            self.timing = Timing(self)
            self.timing.tick()
        else:
            if self.timing.win.state() == "iconic":
                self.timing.win.deiconify()
            self.timing.win.lift()

    def say(self, message, color=DIM):
        self.info.configure(text=message, fg=color)

    @staticmethod
    def value(widget, text, size=13):
        # Le panneau garde la même hauteur aux extrémités des compteurs u64.
        while size > 11 and widget.tk.call("font", "measure", ("Helvetica", -size, "bold"), text) > 382:
            size -= 1
        widget.configure(text=text, font=("Helvetica", -size, "bold"))

    def draw(self, _event=None):
        chart = self.graph
        chart.delete("all")
        s = self.status
        if not s or not s.measured:
            chart.create_text(12, 28, text="Aucune mesure de quart d’image", fill=DIM, anchor="w",
                              font=("Helvetica", -14, "bold"))
            return
        width, height = max(305, chart.winfo_width()), max(64, chart.winfo_height())
        left, right = 83, width - 16
        for name, y in (("Pic", height*.28), ("Dérive", height*.72)):
            chart.create_text(10, y, text=name, fill=DIM, anchor="w", font=("Helvetica", -13, "bold"))
            chart.create_rectangle(left, y-5, right, y+5, fill="#293942", outline="")
        top, bottom = height*.28, height*.72
        limit = threshold(s.rate)
        if s.max_late_us:
            x = left + (right-left)*min(s.max_late_us, limit)/limit
            color = GOLD if s.max_late_us >= limit else LIVE
            chart.create_rectangle(left, top-5, max(left+1, x), top+5, fill=color, outline="", tags="peak")
        chart.create_line(right, top-10, right, top+10, width=2, fill=GOLD)
        mid = (left+right)/2
        chart.create_line(mid, bottom-10, mid, bottom+10, width=1, fill=DIM)
        if s.drift_us is not None:
            x = mid + (right-mid)*max(-1000, min(1000, s.drift_us))/1000
            chart.create_line(x, bottom-7, x, bottom+7, width=4, fill=LIVE, tags="drift")

    def render(self):
        s = self.status
        text, color = STATES[s.state] if s else ("À vérifier" if self.connected() else "Hors ligne", GOLD)
        if s and s.engaged:
            text, color = "Écriture engagée", ERROR
        self.badge.configure(text=text, fg=color)
        if s and (s.port or s.engaged) and self.rate.get() != s.rate:
            self.setting = True
            self.rate.set(s.rate)
            self.setting = False
        self.show_position()
        self.value(self.address, f"Frise {s.transport} · MTC {s.generation}" if s else "Frise inconnue")
        self.counters.configure(text=(f"Quarts d’image   {s.quarters}    ·    Pertes   {s.losses}"
                                      if s else "En attente des compteurs"))
        if not s:
            health, color = "Relire la frise et les sorties avant tout envoi.", GOLD
        elif s.engaged:
            health, color = "Un message déjà engagé peut encore partir. Le pilote n’a pas rendu la main.", ERROR
        elif s.fault in FAULTS:
            health, color = FAULTS[s.fault], ERROR
        elif s.state == "RUNNING":
            health, color = f"Quarts d’image vers la sortie {s.port}. Aucun ordre de transport vidéo.", LIVE
        elif s.generation == MAX:
            health, color = "Compteur de génération saturé.", ERROR
        else:
            health, color = "La position est celle de la frise locale.", DIM
        self.health.configure(text=health, fg=color)
        delay, drift = "Pic de retard   —", "Dérive frise / horloge   —"
        if s and s.measured:
            delay = f"Pic {s.max_late_us} µs · Seuil {threshold(s.rate)} µs"
        if s and s.drift_us is not None:
            drift = f"Dérive   {s.drift_us:+d} µs    ·    Échelle ±1 000 µs"
        self.value(self.delay, delay)
        self.value(self.offset, drift)
        self.draw()
        self.show_ports()
        self.selection_changed()
        if self.timing:
            self.timing.tick()

    def show_position(self):
        s, rate = self.status, self.rate.get()
        if not s or rate not in RATES:
            self.position.configure(text="--:--:--:--", fg=DIM)
            self.reference.configure(text="Position indisponible")
            return
        self.position.configure(text=timecode(s.position_ms, rate), fg=LIVE if s.state == "RUNNING" else INK)
        self.value(self.reference, f"{SOURCES[s.source]} · {RATES[rate]} i/s · {s.position_ms} ms", 15)

    def show_ports(self):
        s = self.status
        active = s and (s.engaged[:2] if s.engaged else (s.port, s.lease) if s.port else None)
        self.ports.configure(selectmode="none" if active else "browse")
        for iid in self.ports.get_children():
            if iid not in self.outputs:
                self.ports.delete(iid)
        for index, (iid, output) in enumerate(self.outputs.items()):
            current = active == (output.source, output.generation)
            text = "Défaut" if output.state == "FAULT" else "Réservée" if current else "Ouverte"
            if current and s.engaged:
                text = "Retrait"
            values = (output.source, output.generation, text)
            if self.ports.exists(iid):
                self.ports.item(iid, values=values)
            else:
                self.ports.insert("", index, iid=iid, values=values)
        if active:
            iid = f"{active[0]}-{active[1]}"
            if iid in self.outputs:
                if self.ports.selection() != (iid,):
                    self.ports.selection_set(iid)
                    self.ports.see(iid)
            elif self.ports.selection():
                self.ports.selection_remove(*self.ports.selection())
        if self.outputs:
            self.empty.place_forget()
        else:
            self.empty.configure(text="Ouvrir la sortie dans « Ports MIDI », puis relire." if self.status
                                 else "En attente des sorties ouvertes")
            self.empty.place(relx=.49, rely=.6, anchor="center")

    def selected(self):
        selection = self.ports.selection()
        return self.outputs.get(selection[0]) if len(selection) == 1 else None

    def selection_changed(self, _event=None):
        output = self.selected()
        token = bytes.fromhex(output.key).decode("ascii") if output else ""
        if self.key.get() != token:
            self.key.set(token)
            self.key_field.xview_moveto(0)
        if self.status and self.status.engaged:
            port, opening, segment = self.status.engaged
            text, color = f"Sortie {port} · ouverture {opening}\nSegment MTC {segment}", ERROR
        elif self.status and self.status.port and not output:
            text, color = "Sortie absente ou remplacée. Arrêter MTC et vérifier la liaison.", ERROR
        elif output and output.state != "ON":
            text, color = "Sortie en défaut. Vérifier le port MIDI.", ERROR
        elif output and output.key in self.inputs:
            text, color = "Même clé qu’une entrée MIDI active. Choisir une sortie distincte.", ERROR
        elif self.status and self.status.port:
            text, color = "Sortie réservée à MTC. Arrêter l’envoi pour changer de cadence ou de port.", DIM
        else:
            text, color = ("Vérifier la clé et le routage vers MadMapper." if output else
                           "Choisir une sortie déjà ouverte. Aucun port ne sera ouvert ici."), DIM
        self.route.configure(text=text, fg=color)
        if self.review and not self.valid(self.review):
            self.cancel()
        self.controls()

    def rate_changed(self, *_):
        if self.setting:
            return
        self.cancel()
        self.show_position()
        self.controls()

    def choice(self, op):
        out, rate = self.selected(), self.rate.get()
        s = self.status
        if (not s or s.engaged or not out or out.state != "ON" or rate not in RATES
                or s.generation == MAX or op not in ACTIONS or self.master != "master=-"
                or out.key in self.inputs):
            return None
        if op == "RESUME":
            if (s.state != "LOST" or s.source != "PLAY" or s.quarters == MAX
                    or s.route != (out.source, out.generation, rate)):
                return None
        elif s.state != "OFF" or s.source != ("STILL" if op == "LOCATE" else "PLAY"):
            return None
        # Une demi-lecture peut interdire un geste, jamais le valider. Ne pas
        # l’écraser en confirmant si la sortie ou la frise a déjà changé.
        r = self.pending
        if isinstance(r, Read):
            if r.receipt or (r.outputs is not None and (
                    r.master != self.master or r.outputs.get(out.iid) != out or out.key in r.inputs)):
                return None
            if r.mtc and (r.mtc.engaged or r.mtc.generation != s.generation or r.mtc.state != s.state
                          or r.mtc.source != s.source or r.mtc.transport != s.transport
                          or r.mtc.route != s.route or r.mtc.older(s)
                          or op == "LOCATE" and r.mtc.position_ms != s.position_ms
                          or op == "RESUME" and r.mtc.quarters == MAX):
                return None
        return Choice(op, out, rate, s.generation, s.transport, self.master,
                      s.position_ms if op == "LOCATE" else None)

    def stop_target(self):
        s, r = self.status, self.pending
        if not s or not s.port or isinstance(r, Write):
            return None
        if isinstance(r, Read) and (r.receipt or r.mtc and (
                r.mtc.generation != s.generation or r.mtc.route != s.route)):
            return None
        return s.generation, s.route

    def target(self, widget):
        if widget is self.emergency:
            return True  # tout segment de la même connexion, même pendant une écriture
        if widget is self.stop:
            return self.stop_target()
        if widget is self.confirm_button:
            return self.review if self.review and not self.review.approved else None
        if not self.review and not isinstance(self.pending, Write):
            for op, button in self.actions.items():
                if widget is button:
                    return self.choice(op)
        return None

    def press(self, event):
        self.contact = None
        button = event.widget
        if self.check_connection() and button.instate(["!disabled"]):
            target = self.target(button)
            if target is not None:
                self.contact = button, self.process, target

    def check_contact(self):
        if self.contact:
            button, process, original = self.contact
            current = self.target(button)
            # Deux demandes identiques ne partagent jamais la confirmation.
            changed = original is not current if button is self.confirm_button else original != current
            if changed or process is not self.process or not self.connected():
                self.contact = None

    def release(self, event):
        self.check_connection()
        self.check_contact()
        held, self.contact = self.contact, None
        if held and held[0] is event.widget:
            return  # conserver la règle de relâchement de ttk
        if (event.widget is self.stop and self.stop.instate(["pressed", "!disabled"])
                and self.status and not self.status.engaged and not self.review):
            self.say("Arrêt non transmis. Vérifier le segment avant un nouvel appui.", GOLD)
        event.widget.state(["!pressed"])
        return "break"

    def activate(self, event):
        # L’activation clavier de ttk peut traiter des lectures différées
        # avant l’invocation. Appliquer directement le geste à l’état visible.
        self.contact = None
        event.widget.invoke()
        return "break"

    def controls(self):
        self.check_contact()
        s = self.status
        online = self.connected()
        writing = isinstance(self.pending, Write)
        free = online and not writing and not self.review
        for op, action in self.actions.items():
            enable(action, free and self.choice(op))
        for option in self.options.values():
            enable(option, not writing and not (s and (s.port or s.engaged)))
        enable(self.stop, online and self.stop_target())
        enable(self.emergency, online)
        enable(self.refresh_button, free and self.pending is None)
        enable(self.confirm_button, online and self.review and not self.review.approved)
        enable(self.cancel_button, self.review)
        if not s:
            guidance = "Le moteur doit confirmer l’état de la frise."
        elif s.engaged:
            guidance = "Départ, repérage et reprise bloqués. Attendre la fin du retrait puis vérifier la liaison."
        elif s.generation == MAX or s.state == "LOST" and s.quarters == MAX:
            guidance = "Compteur saturé. Nouveau départ et reprise indisponibles."
        elif self.master != "master=-" or s.source == "BLOCKED":
            guidance = "Maître externe ou vitesse incompatible. Vérifier le transport dans la frise."
        elif s.state == "LOST":
            guidance = ("Reprise manuelle à la position actuelle de la frise." if s.source == "PLAY"
                        else "Reprise possible avec la lecture interne à vitesse normale.")
        elif s.state == "RUNNING":
            guidance = "L’émission suit la position de la frise. L’arrêt libère la sortie dédiée."
        elif s.source == "STILL":
            guidance = "Repérer envoie une seule position Full Frame. Aucun départ de lecture."
        else:
            guidance = "Démarrer transmet des quarts d’image à partir de la position courante."
        self.help.configure(text=guidance)

    def fresh(self):
        if not self.check_connection() or isinstance(self.pending, Write):
            return False
        # Le clic peut précéder le timer Tk au réveil de la fenêtre.
        if self.pending and time.monotonic() >= self.pending.deadline:
            self.fail("Délai de lecture dépassé.")
            return False
        return True

    def prepare(self, op):
        if self.review or not self.fresh():
            return
        choice = self.choice(op)
        if not choice:
            self.say("Vérifier la sortie, la cadence et la source de la frise.", GOLD)
            return
        self.review = Review(choice, time.monotonic()+REVIEW)
        destination = f"sortie {choice.output.source}, génération {choice.output.generation}"
        detail = (f"Full Frame {timecode(choice.position, choice.rate)} à tous les récepteurs de la sortie."
                  if op == "LOCATE" else "Envoi continu de la position de lecture.")
        self.say(f"{ACTIONS[op]} à {RATES[choice.rate]} i/s sur la {destination} ? "
                 f"{detail} Envoi MIDI réel.", ERROR)
        self.controls()

    def valid(self, review):
        return (self.review is review and self.connected() and time.monotonic() < review.deadline
                and self.choice(review.choice.op) == review.choice)

    def confirm(self):
        review = self.review
        if not review or review.approved or not self.fresh():
            return
        if not self.valid(review):
            self.cancel()
            return
        review.approved = True
        self.say("Vérification de la frise et de la sortie. Annulation encore possible.", GOLD)
        self.read(review)

    def cancel(self, _event=None):
        if _event is not None:
            self.contact = None
        if self.review:
            self.review = None
            self.say("Confirmation annulée. Aucun nouvel ordre transmis.", GOLD)
            self.controls()

    def hidden(self, event):
        if event.widget is self.win:
            self.cancel(event)

    def off(self, emergency=False):
        if not self.check_connection() or not emergency and not self.stop_target():
            return
        self.review = None
        tag = 0 if emergency else next_tag()
        generation = None if emergency else self.status.generation
        crossed = isinstance(self.pending, Write) or (
            isinstance(self.pending, Read) and self.pending.receipt is not None)
        self.pending = Write("OFF", tag, time.monotonic()+TIMEOUT, generation=generation, interrupted=crossed)
        self.say("Arrêt de l’envoi demandé. La frise reste indépendante.", GOLD)
        self.controls()
        self.desk.dispatch("MTCOUT OFF" if emergency else f"MTCOUT OFF {tag} {generation}")

    def refresh(self):
        if self.check_connection() and not self.pending and not self.review:
            self.read()

    def read(self, review=None, *, receipt=None):
        request = Read(next_tag(), next_tag(), time.monotonic()+TIMEOUT, review, receipt=receipt)
        self.pending = request
        self.controls()
        self.desk.dispatch(f"MTCOUT STATUS {request.tag}")
        if self.pending is request and self.check_connection():
            self.desk.dispatch(f"MIDI STATUS {request.midi_tag}")

    def accept(self, request, s, outputs):
        """Comparer les deux instantanés avant tout ordre, y compris après confirmation."""
        old = self.previous
        if isinstance(request, Read) and request.receipt:
            cut = request.receipt
            if s.older(cut) or s.generation == cut.generation and s.state != "OFF":
                raise ValueError("Relevé incompatible avec le dernier arrêt MTC.")
        if old:
            if s.older(old):
                raise ValueError("Compteurs, génération ou position de frise périmés.")
            if (old.generation == s.generation and
                    (old.state == "OFF" and s.state != "OFF"
                     or old.state == "LOST" and s.state == "RUNNING"
                     or s.port and s.route != old.route
                     or s.engaged and (s.rate != old.rate
                                       or old.port and s.engaged[:2] != (old.port, old.lease)
                                       or old.engaged and s.engaged != old.engaged))):
                raise ValueError("Compteurs ou sortie incompatibles avec le dernier état MTC.")
            if s.op == "RESUME" and (s.quarters < old.quarters or s.losses != old.losses
                                     or s.max_late_us < old.max_late_us):
                raise ValueError("Compteurs incompatibles avec la reprise.")
        if any(iid in self.outputs and self.outputs[iid].key != out.key for iid, out in outputs.items()):
            raise ValueError("Clé MIDI remplacée sans changement de génération.")
        self.pending = None
        self.previous = self.status = s
        if isinstance(request, Read):
            self.master, self.inputs = request.master, request.inputs
        self.outputs = outputs
        self.next_poll = time.monotonic()+POLL
        if s.engaged:
            self.say("Autorisation retirée. Un message peut encore parvenir à la vidéo.", ERROR)
        elif old and old.engaged and isinstance(request, Read):
            self.say("Retrait terminé. Réception vidéo inconnue. Vérifier avant tout nouveau départ.", GOLD)
        elif isinstance(request, Read) and request.receipt:
            if s.state == "OFF":
                self.say("Envoi MTC arrêté selon le dernier relevé.", LIVE)
            else:
                self.say("Envoi encore réservé. Vérifier la sortie et le segment.", ERROR)
        elif isinstance(request, Write):
            self.next_poll = time.monotonic()
            self.say({"START": "Envoi MTC démarré.", "LOCATE": "Repérage admis localement. Envoi continu arrêté.",
                      "RESUME": "Envoi MTC repris.", "OFF": "Envoi MTC arrêté. La frise conserve son état."}[s.op], LIVE)
        elif old and (s.state, s.source, s.transport) != (old.state, old.source, old.transport):
            self.say("La frise ou l’émission a changé. Vérifier le nouvel état.", GOLD)
        self.render()
        if not isinstance(request, Read) or not request.review:
            return
        review = request.review
        if not review.approved or not self.valid(review):
            return
        choice = review.choice
        self.review = None
        tag = next_tag()
        self.pending = Write(choice.op, tag, time.monotonic()+TIMEOUT, choice=choice)
        self.say("Ordre transmis une seule fois. Attente de l’accusé du moteur.", GOLD)
        self.controls()
        self.desk.dispatch(choice.command(tag))

    def reset(self, message, color=GOLD, retry=True):
        self.pending = self.review = self.status = None
        self.master = None
        self.inputs = frozenset()
        self.outputs = {}
        self.next_poll = time.monotonic()+POLL if retry else float("inf")
        self.say(message, color)
        self.render()

    def fail(self, message):
        self.reset(message+" Aucun ordre répété. Relire ou utiliser l’arrêt de secours.",
                   ERROR, isinstance(self.pending, Write))

    def connected(self):
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and self.process is not None and self.process is self.desk.proc and self.process.poll() is None)

    def check_connection(self):
        if self.connected():
            return True
        if self.process is not None and not self.closed and not self.desk.closing:
            self.previous = self.process = None
            self.reset("Liaison perdue. État de l’envoi MTC inconnu.", ERROR)
        return False

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        now, proc = time.monotonic(), self.desk.proc
        if getattr(self.desk, "lost", False) or proc is None or proc.poll() is not None:
            self.check_connection()
        elif proc is not self.process:
            self.previous = None
            self.process = proc
            self.reset("Consultation seule. Contrôler le routage vidéo avant tout envoi.", DIM)
            self.read()
        elif self.pending and now >= self.pending.deadline:
            self.fail("Délai de réponse dépassé.")
        else:
            if self.review and now >= self.review.deadline:
                self.cancel()
            if not self.pending and now >= self.next_poll:
                self.read()
        if not self.closed:
            if self.timing:
                self.timing.tick()
            self.timer = self.win.after(100, self.tick)

    def receive(self, message):
        head = message.split(" ", 4)
        if len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        own = head[1] == "MTCOUT"
        if not self.check_connection():
            return own
        if own and head[2:3] == ["DIAG"]:
            if self.timing:
                self.timing.receive(message)
            return True
        pending = self.pending
        stopping = isinstance(pending, Write) and pending.op == "OFF"
        ok = head[0] == "OK"
        if not own and head[1:3] != ["MIDI", "STATUS"]:
            if ok and not stopping and (head[1] in REPLACEMENTS | {"RELEASE"}
                    or head[1:3] == ["STOP", "ALL"]
                    or len(head) > 2 and head[2] in {
                        "MIDI": ("OFF", "INPUT", "OUTPUT"), "TC": ("PLAY", "PAUSE", "SEEK", "STOP",
                        "RATE", "BPM", "SYNC", "TAP", "BEAT"), "LTC": ("ARM", "OFF"),
                        "MCLOCK": ("START", "TEMPO", "RESUME", "OFF"), "SOCKET": ("ARM", "OFF"),
                    }.get(head[1], ())):
                self.reset("La session, le maître ou la sortie a changé. Vérifier le nouvel état.")
            return False
        op = head[2] if len(head) > 2 else ""
        tag = head[3] if len(head) > 3 else ""
        if op == "STATUS":
            if not isinstance(pending, Read) or tag != f"#{pending.tag if own else pending.midi_tag}":
                return own
        elif not isinstance(pending, Write) or pending.op != op or tag != f"#{pending.tag}":
            if ok and not stopping:
                if op == "OFF" and tag == "#0" and isinstance(pending, Read) and pending.receipt:
                    # Plusieurs arrêts de secours ont le même numéro. Leurs
                    # réponses peuvent avancer la borne, pas terminer la lecture.
                    try:
                        cut = parse_mtc(message)
                    except ValueError as exc:
                        self.fail(str(exc))
                    else:
                        if not cut.older(pending.receipt):
                            pending.receipt = cut
                    return True
                if op == "OFF" and self.status and self.status.engaged:
                    self.next_poll = time.monotonic()
                    return True
                self.reset("Ordre MTC extérieur ou tardif. Vérifier l’état de l’envoi.")
            return own
        try:
            if time.monotonic() >= pending.deadline or len(message) > 32768:
                raise ValueError("Réponse périmée ou trop longue.")
            if not ok:
                detail = visible(head[4]) if len(head) == 5 else ""
                detail = re.sub(r"[A-F0-9]{16,}", "…", detail)[:108]
                raise ValueError("Refus du moteur. "+detail)
            if isinstance(pending, Read):
                if own and pending.mtc is None:
                    pending.mtc = parse_mtc(message)
                elif not own and pending.outputs is None:
                    if not message.isascii() or not message.isprintable():
                        raise ValueError("Liste des sorties MIDI illisible.")
                    midi = message.split(" ")[4:]
                    ports = parse_status(midi).links.values()
                    pending.master = midi[0]
                    pending.inputs = frozenset(p.key for p in ports if p.direction == "IN" and p.state == "ON")
                    outputs = (Output(p.source, p.generation, p.key, p.state)
                               for p in ports if p.direction == "OUT")
                    pending.outputs = {out.iid: out for out in outputs}
                else:
                    raise ValueError("Deux relevés pour une même requête.")
                if pending.mtc is not None and pending.outputs is not None:
                    self.accept(pending, pending.mtc, pending.outputs)
                elif self.review and not self.valid(self.review):
                    self.cancel()
                else:
                    self.controls()
            else:
                s = parse_mtc(message)
                if op == "OFF":
                    previous = self.previous
                    if not pending.tag and previous and s.older(previous):
                        return True  # #0 est partagé par tous les arrêts de secours.
                    if s.fault != "-" or pending.generation not in (None, s.generation):
                        raise ValueError("Arrêt non confirmé pour cet envoi.")
                    if not s.engaged and (pending.interrupted or previous and previous.engaged):
                        # Un autre ordre était en vol ou le pilote pouvait encore
                        # écrire. Seul un nouveau relevé numéroté lèvera le doute.
                        if not self.status or not self.status.engaged:
                            self.badge.configure(text="Arrêt à vérifier", fg=GOLD)
                        self.say("Arrêt reçu. Vérification du retrait en cours.", GOLD)
                        self.read(receipt=s)
                        return True
                elif not pending.choice.matches(s):
                    raise ValueError("Accusé pour une autre émission, position ou sortie.")
                self.accept(pending, s, self.outputs)
        except ValueError as exc:
            self.fail(str(exc))
        return own

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timing:
            self.timing.close(destroy)
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.pending = self.process = self.previous = self.review = self.status = None
        self.master = self.contact = None
        self.inputs = frozenset()
        self.outputs.clear()
        if self.desk.mtc_send is self:
            self.desk.mtc_send = None
        if destroy:
            self.win.destroy()
