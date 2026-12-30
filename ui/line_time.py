"""Écoute locale d'une ligne LTC et attribution explicite de la conduite."""
from collections import deque
from dataclasses import dataclass
from itertools import count
from math import log10
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import BG, PANEL, INK, DIM, GOLD, LIVE, ERROR, FIELD, desktop_metrics, watch_write
    from .midi_ports import MAX, REPLACEMENTS, decoded, enable, fields, key, number, visible
else:
    from gridview import BG, PANEL, INK, DIM, GOLD, LIVE, ERROR, FIELD, desktop_metrics, watch_write
    from midi_ports import MAX, REPLACEMENTS, decoded, enable, fields, key, number, visible


TAGS = count(time.monotonic_ns())
RATES = ("23.976", "24", "25", "29.97", "30")
CHANNELS = {"Mono · canal 1": (1, 1), "Stéréo · canal 1": (2, 1), "Stéréo · canal 2": (2, 2)}
STATES = {"CLOSED": ("Entrée fermée", DIM), "MONITOR": ("Écoute seule", LIVE),
          "ARMED": ("Conduite active", GOLD), "FAULT": ("Entrée en défaut", ERROR)}
DIRECTIONS = {"FWD": "Avant", "REV": "Arrière"}
PAGE = 16
POLL = .32
STATUS_FIELDS = ("state", "generation", "revision", "fps", "channels", "channel", "key", "name",
                 "peak", "blocks", "samples", "dropped", "errors", "readings", "invalid",
                 "position", "direction", "age", "ready")


def integer(raw, low=0, high=MAX):
    value = number(raw, low, high)
    if str(value) != raw:
        raise ValueError("Entier LTC ambigu.")
    return value


def display_name(raw):
    if len(raw) > 1024:
        raise ValueError("Nom d’entrée audio trop long.")
    return visible(decoded(raw, 512)) or "Nom non affichable"


class Device(NamedTuple):
    index: int
    key: str
    name: str


class Page(NamedTuple):
    generation: int
    start: int
    total: int
    devices: tuple


def parse_page(parts, offset=0, generation=0, expected_total=None):
    try:
        serial, start, total = fields(parts[:3], ("generation", "start", "total"))
        serial, start, total = integer(serial, 1), integer(start, 0, 127), integer(total, 0, 128)
        if (start != offset or start % PAGE or start and (not generation or start >= total)
                or generation and serial != generation or expected_total not in (None, total)
                or len(parts)-3 != min(PAGE, total-start)):
            raise ValueError
        devices = []
        for index, raw in enumerate(parts[3:], start+1):
            rank, token, name = raw.split("@")
            if rank != str(index) or any(d.key == token for d in devices):
                raise ValueError
            devices.append(Device(index, key(token), display_name(name)))
        return Page(serial, start, total, tuple(devices))
    except ValueError:
        raise ValueError("Inventaire incomplet ou périmé. Relancer la recherche.") from None


class Status(NamedTuple):
    state: str
    generation: int
    revision: int
    fps: str
    channels: int
    channel: int
    key: str
    name: str
    peak: int
    blocks: int
    samples: int
    dropped: int
    errors: int
    readings: int
    invalid: int
    position: int | None
    direction: str
    age: int | None
    ready: bool

    @property
    def identity(self):
        return self.generation, self.key, self.name, self.channels, self.channel, self.fps


def parse_status(parts):
    try:
        values = fields(parts, STATUS_FIELDS)
        state, serial, revision, fps, channels, channel, token, name = values[:8]
        serial, revision = integer(serial), integer(revision)
        channels, channel = integer(channels, 0, 2), integer(channel, 0, 2)
        peak = integer(values[8], 0, 32768)
        counters = tuple(map(integer, values[9:15]))
        position, direction, age, ready = values[15:]
        ready = bool(integer(ready, 0, 1))
        if (position, direction, age) == ("-", "-", "-"):
            position = age = None
        else:
            position, age = integer(position), integer(age)
            if direction not in DIRECTIONS:
                raise ValueError
        if state == "CLOSED":
            if (any((serial, channels, channel, peak, ready, *counters)) or position is not None
                    or (fps, token, name) != ("-", "-", "-")):
                raise ValueError
        else:
            if (state not in STATES or serial == 0 or fps not in RATES or not 1 <= channel <= channels
                    or ready and (state == "FAULT" or age is None or age >= 100 or counters[4] < 2)
                    or state == "ARMED" and position is None or bool(counters[4]) != (position is not None)):
                raise ValueError
            token, name = key(token), display_name(name)
        return Status(state, serial, revision, fps, channels, channel, token, name, peak,
                      *counters, position, direction, age, ready)
    except ValueError:
        raise ValueError("État LTC incomplet ou incohérent. Vérifier l’entrée.") from None


def position_text(position):
    if position is None:
        return "––:––:––.–––"
    seconds, ms = divmod(position, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{ms:03d}"


def level(peak):
    return 20*log10(peak/32768) if peak else float("-inf")


@dataclass(frozen=True)
class Choice:
    op: str
    revision: int
    generation: int
    device: Device
    channels: int
    channel: int
    fps: str
    direction: str

    def arguments(self):
        if self.op == "ARM":
            return f"{self.generation} {self.revision}"
        return (f"{self.generation} {self.device.index} {self.device.key} "
                f"{self.channels} {self.channel} {self.fps}")

    def matches(self, status):
        same = status.identity[1:] == (self.device.key, self.device.name, self.channels, self.channel, self.fps)
        if self.op == "ARM":
            return (same and status.state == "ARMED" and self.generation == status.generation
                    and self.revision == status.revision)
        return same and status.state == "MONITOR" and self.generation < status.generation


@dataclass
class Review:
    choice: Choice
    deadline: float
    approved: bool = False


@dataclass
class Pending:
    op: str
    tag: int
    deadline: float
    review: Review | None = None
    offset: int = 0
    generation: int = 0


def bar(parent, side="top"):
    item = tk.Frame(parent, bg=parent["bg"])
    item.pack(side=side, fill="x", pady=2)
    return item


def label(parent, text="", color=DIM, size=13, side="left", **options):
    item = tk.Label(parent, bg=parent["bg"], text=text, fg=color, justify="left", anchor="w",
                    font=("Helvetica", -size, "bold"), **options)
    item.pack(side=side, padx=(0, 6))
    return item


def button(parent, text, command, side="left"):
    item = ttk.Button(parent, text=text, style="LTC.TButton", width=0, command=command)
    item.pack(side=side, padx=3, ipady=4)
    return item


class LineTime:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        self.win.title("GrandFA   /   Ligne LTC")
        self.win.geometry(f"{max(930, min(1060, self.win.winfo_screenwidth()-42))}x"
                          f"{max(600, min(706, self.win.winfo_screenheight()-92))}")
        self.win.minsize(930, 600)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Unmap>", self.hidden, add="+")
        self.win.bind("<Deactivate>", self.hidden, add="+")
        self.closed = self.driver_warning = False
        self.timer = self.process = self.pending = self.review = None
        self.status = self.page = None
        self.known = {}
        self.recent = deque(maxlen=64)
        self.next_poll = 0.
        self.routing = tk.StringVar(self.win, "Mono · canal 1")
        self.rate = tk.StringVar(self.win, "25")
        self.name = tk.StringVar(self.win)
        self.key = tk.StringVar(self.win)
        self.layout()
        watch_write(self.win, self.routing, self.changed)
        watch_write(self.win, self.rate, self.changed)
        self.render()
        self.tick()

    def layout(self):
        style = ttk.Style(self.win)
        style.configure("LTC.TButton", font=("Helvetica", -14), padding=(8, 3))
        style.configure("LTC.Treeview", rowheight=25, font=("Helvetica", -14))
        style.configure("LTC.Treeview.Heading", font=("Helvetica", -13, "bold"))
        header = bar(self.win)
        label(header, "LTC   /   48 kHz", INK, 19)
        self.badge = label(header, "État inconnu", GOLD, 16)
        self.emergency = button(header, "Arrêt LTC général", lambda: self.off(True), "right")
        self.stop = button(header, "Fermer cette entrée", self.off, "right")
        self.refresh_button = button(header, "Relire l’état", self.refresh, "right")
        footer = bar(self.win, "bottom")
        self.confirm_button = button(footer, "Confirmer", self.confirm, "right")
        self.cancel_button = button(footer, "Annuler", self.cancel, "right")
        self.info = tk.Label(footer, bg=BG, fg=DIM, height=3, anchor="w", justify="left",
                             wraplength=590, font=("Helvetica", -14, "bold"))
        self.info.pack(fill="x", expand=True)
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=5)
        body.rowconfigure(0, weight=1)
        body.columnconfigure((0, 1), weight=1, uniform="LTC")
        left, right = [tk.Frame(body, bg=PANEL, padx=11, pady=8) for _ in range(2)]
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))

        row = bar(left)
        label(row, "1   Source audio", INK, 16)
        self.search = button(row, "Rechercher…", self.inventory, "right")
        row = bar(left)
        self.page_info = label(row)
        self.next_button = button(row, "Suite", lambda: self.navigate(1), "right")
        self.previous = button(row, "Retour", lambda: self.navigate(-1), "right")
        table = tk.Frame(left, bg=PANEL)
        table.pack(fill="both", expand=True, pady=(4, 7))
        self.devices = ttk.Treeview(table, columns=("number", "name"), show="headings",
                                    height=4, selectmode="browse", style="LTC.Treeview")
        self.devices.heading("number", text="Nº", anchor="center")
        self.devices.column("number", width=49, stretch=False, anchor="center")
        self.devices.heading("name", text="Entrée", anchor="w")
        self.devices.column("name", width=210, minwidth=94, anchor="w")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.devices.yview)
        scroll.pack(side="right", fill="y")
        self.devices.configure(yscrollcommand=scroll.set)
        self.devices.pack(fill="both", expand=True)
        self.devices.bind("<<TreeviewSelect>>", self.changed)
        self.hint = tk.Label(table, bg=FIELD, fg=DIM, justify="center", wraplength=315,
                             font=("Helvetica", -14, "bold"))
        for title, variable in (("Nom", self.name), ("Clé", self.key)):
            row = bar(left)
            label(row, title, width=4)
            field = ttk.Entry(row, textvariable=variable, state="readonly", width=15,
                              font=("Helvetica", -14))
            field.pack(fill="x", expand=True, ipady=3)

        row = bar(left)
        self.combos = []
        for var, choices, width, title in ((self.routing, tuple(CHANNELS), 16, "Signal"),
                                           (self.rate, RATES, 7, "i/s")):
            label(row, title)
            item = ttk.Combobox(row, values=choices, state="readonly", textvariable=var, width=width,
                                font=("Helvetica", -14))
            item.pack(side="left", padx=(0, 8), ipady=3)
            self.combos.append(item)
        row = bar(left)
        self.start = button(row, "Écouter…", lambda: self.prepare("MONITOR"), "right")
        self.source = label(row)

        row = bar(right)
        label(row, "2   Signal reçu", INK, 16)
        self.sense = label(row, side="right", size=15)
        self.position = tk.Label(right, fg=INK, bg=FIELD, font=("Helvetica", -36, "bold"), pady=7)
        self.position.pack(fill="x", pady=(6, 1))
        row = bar(right)
        label(row, "Heures · min · s · ms")
        self.age = label(row, side="right")
        row = bar(right)
        label(row, "Crête", INK, 14)
        self.amplitude = label(row, side="right")
        self.meter = tk.Canvas(right, bg=FIELD, highlightthickness=0, height=38, width=160)
        self.meter.pack(fill="x", pady=(0, 6))
        self.meter.bind("<Configure>", self.draw)
        self.counters = {}
        for title, field in (("Blocs reçus", "blocks"), ("Échantillons", "samples"),
                             ("Blocs perdus", "dropped"), ("Erreurs audio", "errors"),
                             ("Positions décodées", "readings"), ("Mots invalides", "invalid")):
            row = bar(right)
            label(row, title)
            self.counters[field] = label(row, "—", INK, side="right")
        row = bar(right, "bottom")
        self.arm = button(row, "Autoriser la conduite…", lambda: self.prepare("ARM"), "right")
        self.signal = label(row)
        self.detail = tk.Label(right, bg=PANEL, fg=DIM, anchor="w", justify="left", height=2,
                               wraplength=390, font=("Helvetica", -13, "bold"))
        self.detail.pack(side="bottom", fill="x", pady=2)

    def say(self, text, color=DIM):
        self.info.configure(text=text, fg=color)

    def draw(self, _event=None):
        meter = self.meter
        width = max(meter.winfo_width()-30, 40)
        meter.delete("all")
        db = level(self.status.peak) if self.status else float("-inf")

        def x(value):
            return 15+width*(1+max(-60, value)/60)

        for left, right, color, base in ((-60, -12, LIVE, "#26453f"),
                                          (-12, -3, GOLD, "#51412e"), (-3, 0, ERROR, "#4a2b33")):
            meter.create_rectangle(x(left), 4, x(right), 17, fill=base, outline="")
            if db > left:
                meter.create_rectangle(x(left), 4, x(min(db, right)), 17, fill=color, outline="")
        for value in (-60, -48, -36, -24, -12, -6, 0):
            meter.create_line(x(value), 4, x(value), 19, fill=FIELD)
            meter.create_text(x(value), 28, text=str(value), font=("Helvetica", -11), fill=DIM)

    def selected(self):
        selected = self.devices.selection()
        if self.page and len(selected) == 1:
            return next((d for d in self.page.devices if str(d.index) == selected[0]), None)
        return None

    def source_info(self):
        s = self.status
        active = s and s.state != "CLOSED"
        source = s if active else self.selected()
        name = source.name if source else ""
        token = bytes.fromhex(source.key).decode("ascii") if source else ""
        if self.name.get() != name:
            self.name.set(name)
        if self.key.get() != token:
            self.key.set(token)
        if active:
            fmt = next(c for c, values in CHANNELS.items() if values == (s.channels, s.channel))
            if self.routing.get() != fmt:
                self.routing.set(fmt)
            if self.rate.get() != s.fps:
                self.rate.set(s.fps)
            self.source.configure(text=f"Flux nº {s.generation}")
        else:
            self.source.configure(text=f"Entrée nº {source.index}" if source else "Mono ou stéréo")
        if self.page and self.page.total:
            text = f"{self.page.start+1}–{self.page.start+len(self.page.devices)} sur {self.page.total}"
        else:
            text = "Source du flux" if active else "Aucune entrée choisie"
        self.page_info.configure(text=text)
        if self.page and self.page.devices:
            self.hint.place_forget()
        else:
            if not s:
                text = "Vérifier l’état du moteur. L’écoute et la conduite peuvent encore être actives."
            elif self.driver_warning and not active:
                text = "Contrôler la fermeture du pilote audio avant de reprendre l’écoute."
            elif active:
                text = "Fermer cette entrée avant de choisir une autre source ou de changer la cadence."
            elif self.pending and self.pending.op == "LIST":
                text = "Recherche des entrées audio…"
            elif self.page:
                text = "Aucune entrée trouvée. Vérifier les branchements et les autorisations audio."
            else:
                text = "Rechercher interroge les entrées audio de ce poste. L’écoute reste arrêtée."
            self.hint.configure(text=text)
            self.hint.place(relx=.02, rely=.25, relwidth=.96, relheight=.70)

    def render(self):
        s = self.status
        active = s and s.state != "CLOSED"
        caption, color = STATES.get(s and s.state, ("État à vérifier", GOLD))
        if not self.process:
            caption, color = "Hors ligne", ERROR
        elif self.driver_warning and not active:
            caption, color = "Pilote à vérifier", ERROR
        self.badge.configure(text=caption, fg=color)
        self.source_info()
        self.position.configure(text=position_text(s.position if s else None),
                                fg=LIVE if s and s.ready else DIM)
        self.sense.configure(text=DIRECTIONS.get(s and s.direction, "—"),
                             fg=GOLD if s and s.direction == "REV" else INK)
        age = s.age if s else None
        self.age.configure(text="—" if age is None else f"Âge {age} ms", fg=GOLD if age and age >= 100 else DIM)
        peak = s.peak if s else 0
        db = f"{level(peak):.1f}" if peak else "−∞"
        self.amplitude.configure(text=f"{peak} / 32768   ·   {db} dBFS" if active else "— dBFS",
                                 fg=ERROR if peak >= 32767 else INK)
        self.draw()
        for field, label_item in self.counters.items():
            value = getattr(s, field) if active else None
            warn = field in ("errors", "dropped", "invalid") and value
            label_item.configure(text=str(value) if value is not None else "—", fg=GOLD if warn else INK)
        if self.driver_warning and not active:
            message, info, tone = "Pilote", "Conduite retirée. La fermeture du pilote audio reste à vérifier.", ERROR
        elif not s:
            message, info, tone = "Inconnu", "Vérifier le moteur avant toute opération.", GOLD
        elif not active:
            message, info, tone = "Sans signal", "Écouter la ligne avant de lui confier la conduite.", DIM
        elif s.state == "FAULT":
            message, info, tone = "Perte", "Fermer cette entrée en défaut, puis reprendre depuis la recherche.", ERROR
        elif s.state == "ARMED":
            message = "Synchronisé" if s.ready else "Signal instable"
            info, tone = "Cette entrée pilote le spectacle. Fermer la fenêtre laisse la conduite active.", GOLD
        else:
            message = "Synchronisé" if s.ready else "Acquisition"
            info = "Écoute sans conduite. Fermer la fenêtre laisse l’écoute active."
            tone = LIVE if s.ready else DIM
        self.signal.configure(text=message, fg=tone)
        self.detail.configure(text=info, fg=tone)
        self.controls()

    def busy(self):
        return bool(self.pending and self.pending.op != "STATUS")

    def controls(self):
        online = self.process is not None
        s = self.status
        idle = online and not self.busy() and not self.review
        closed = idle and s and s.state == "CLOSED"
        enable(self.search, closed)
        enable(self.previous, closed and self.page and self.page.start)
        enable(self.next_button, closed and self.page and self.page.start+PAGE < self.page.total)
        enable(self.start, closed and self.choice("MONITOR"))
        for widget in self.combos:
            widget.configure(state="readonly" if online and s and s.state == "CLOSED"
                             and not self.busy() else "disabled")
        enable(self.arm, idle and self.choice("ARM"))
        enable(self.stop, online and s and s.generation and not (self.pending and self.pending.op == "OFF"))
        enable(self.emergency, online)
        enable(self.refresh_button, idle and not self.pending)
        enable(self.confirm_button, self.review and not self.review.approved)
        enable(self.cancel_button, self.review)
        self.confirm_button.configure(text=("Confirmer l’écoute" if self.review.choice.op == "MONITOR"
                                            else "Confirmer la conduite") if self.review else "Confirmer")

    def choice(self, op):
        s = self.status
        if not s:
            return None
        if op == "MONITOR" and s.state == "CLOSED":
            device = self.selected()
            route = CHANNELS.get(self.routing.get())
            fps = self.rate.get()
            if device and route and fps in RATES:
                return Choice(op, s.revision, self.page.generation, device, *route, fps, "-")
        elif op == "ARM" and s.state == "MONITOR" and s.ready:
            return Choice(op, s.revision, s.generation, Device(0, s.key, s.name),
                          s.channels, s.channel, s.fps, s.direction)
        return None

    def changed(self, *_):
        if self.review and self.review.choice != self.choice(self.review.choice.op):
            self.cancel()
        self.source_info()
        self.controls()

    def prepare(self, op):
        if not self.connected() or self.busy() or self.review:
            return
        choice = self.choice(op)
        if not choice:
            self.say("Vérifier la source, son format et l’état du signal.", GOLD)
            return
        self.review = Review(choice, time.monotonic()+20)
        if op == "MONITOR":
            self.say(f"Ouvrir l’entrée nº {choice.device.index} à 48 kHz, canal {choice.channel}"
                     f" sur {choice.channels}, {choice.fps} i/s ? GrandFA décodera le signal audio"
                     " sans piloter le spectacle.", GOLD)
        else:
            self.say(f"Confier la conduite au flux nº {choice.generation} en lecture "
                     f"{DIRECTIONS[choice.direction].lower()} ? Ses repères peuvent lancer des cues"
                     " et modifier les niveaux du spectacle.", ERROR)
        self.controls()

    def valid(self, review):
        return (review and self.review is review and time.monotonic() < review.deadline
                and self.choice(review.choice.op) == review.choice)

    def confirm(self):
        review = self.review
        if not self.connected() or not review or review.approved or self.busy():
            return
        if not self.valid(review):
            self.cancel()
            return
        review.approved = True
        self.say("Dernière vérification de l’entrée. L’arrêt LTC reste disponible.", GOLD)
        self.controls()
        self.poll_if_due()

    def cancel(self, _event=None):
        if self.review:
            self.review = None
            self.say("Confirmation annulée. Aucune nouvelle commande d’écoute ou de conduite.", GOLD)
            self.controls()

    def hidden(self, event):
        if event.widget == self.win:
            self.cancel()

    def clear_page(self):
        self.page = None
        self.known.clear()
        self.devices.delete(*self.devices.get_children())

    def inventory(self):
        if not self.connected() or self.busy() or self.review or not self.status or self.status.generation:
            return
        self.clear_page()
        self.say("Recherche sur ce poste. Aucun flux audio n’est ouvert.")
        self.send("LIST", "0 0")
        self.source_info()

    def navigate(self, step):
        page = self.page
        if (not self.connected() or self.busy() or self.review or not page or step not in (-1, 1)
                or not self.status or self.status.generation):
            return
        start = page.start+step*PAGE
        if 0 <= start < page.total:
            self.send("LIST", f"{start} {page.generation}", offset=start, generation=page.generation)

    def show_page(self, parts, request):
        page = parse_page(parts, request.offset, request.generation, self.page.total if self.page else None)
        for d in page.devices:
            if (self.known.get(d.index, d) != d
                    or any(d.key == old.key and d.index != old.index for old in self.known.values())):
                raise ValueError("L’inventaire a changé. Relancer la recherche.")
            self.known[d.index] = d
        self.pending = None
        self.page = page
        self.devices.delete(*self.devices.get_children())
        for item in page.devices:
            self.devices.insert("", "end", iid=str(item.index), values=(item.index, item.name))
        self.say("Sélectionner une entrée puis vérifier sa clé, le canal et la cadence avant l’écoute."
                 if page.devices else "Aucune entrée disponible sur ce poste.")
        self.source_info()
        self.controls()

    def send(self, op, args="", review=None, offset=0, generation=0):
        now = time.monotonic()
        tag = next(TAGS) & MAX
        self.recent.append(tag)
        # Un aller-retour trop lent ne peut pas valider une autorisation de conduite.
        timeout = (.5 if review else 3) if op == "STATUS" else 9
        self.pending = Pending(op, tag, now+timeout, review, offset, generation)
        self.next_poll = now+POLL
        self.controls()
        self.desk.dispatch(f"LTC {op} {tag}" + (" "+args if args else ""))

    def off(self, general=False):
        if not self.connected():
            return
        if not general and not (self.status and self.status.generation):
            return
        arg = "ALL" if general else str(self.status.generation)
        self.review = None
        self.clear_page()
        self.say("Arrêt LTC demandé. Attendre la confirmation de fermeture.", GOLD)
        self.send("OFF", arg)
        self.source_info()

    def refresh(self):
        if self.connected() and not self.pending and not self.review:
            self.say("Relecture de l’état du moteur, sans recherche audio.")
            self.send("STATUS")

    def poll_if_due(self):
        if self.pending or time.monotonic() < self.next_poll:
            return
        review = self.review if self.review and self.review.approved else None
        self.send("STATUS", review=review)

    def update_status(self, request, parts):
        s = parse_status(parts)
        op = request.op
        if (op in ("ARM", "MONITOR") and not request.review.choice.matches(s)
                or op == "OFF" and s.state != "CLOSED"):
            raise ValueError("Confirmation LTC incohérente. Contrôler l’état réel de l’entrée.")
        self.pending = None
        previous, self.status = self.status, s
        if s.state != "CLOSED":
            self.driver_warning = False
        if (self.page and s.state != "CLOSED") or op == "OFF":
            self.clear_page()
        if s.state == "FAULT":
            self.say("Défaut LTC. Fermer cette entrée et contrôler la source avant toute reprise.", ERROR)
        elif op == "OFF":
            if self.driver_warning:
                self.say("Aucune entrée LTC dans le moteur. Contrôler la fermeture du pilote audio.", ERROR)
            else:
                self.say("Arrêt confirmé. L’entrée LTC est fermée.", LIVE)
        elif op == "MONITOR":
            self.say("Écoute seule. Pour piloter, vérifier le sens et la cadence puis autoriser la conduite.")
        elif op == "ARM":
            self.say("Conduite LTC autorisée. La fermeture de cette fenêtre ne coupe pas la ligne.", GOLD)
        elif previous and (previous.identity != s.identity or previous.state != s.state):
            self.say("État de l’entrée modifié. Contrôler la source.", GOLD)
        if self.review and not self.valid(self.review):
            self.review = None
            self.say("Confirmation annulée. La source, le spectacle ou la synchronisation a changé.", ERROR)
        self.render()
        if op == "STATUS" and self.valid(request.review) and request.review.approved:
            choice = request.review.choice
            self.review = None
            self.say("Ordre transmis. Attendre la confirmation du moteur.", GOLD)
            self.send(choice.op, choice.arguments(), request.review)

    def reset(self, reason, color=GOLD, retry=True):
        self.pending = self.status = self.review = None
        self.clear_page()
        self.say(reason, color)
        self.next_poll = time.monotonic()+POLL if retry else float("inf")
        self.render()

    def fail(self, reason):
        retry = self.pending is not None and self.pending.op != "STATUS"
        self.reset(reason+" Aucun ordre répété. Vérifier l’état ou utiliser l’arrêt général.", ERROR, retry)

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
                self.process = None
                self.reset("Liaison perdue. Vérifier le LTC à la reprise.", ERROR)
        elif proc is not self.process:
            self.process = proc
            self.reset("Lecture de l’état uniquement. Rechercher consulte les entrées de ce poste.", DIM)
            self.send("STATUS")
        elif self.pending and now >= self.pending.deadline:
            self.fail("Réponse LTC non reçue dans le délai.")
        else:
            if self.review and now >= self.review.deadline:
                self.cancel()
            self.poll_if_due()
        if not self.closed:
            self.timer = self.win.after(110, self.tick)

    def receive(self, message):
        head = message.split(" ", 3)
        if len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        if head[1] != "LTC":
            if (self.connected() and head[0] == "OK"
                    and (head[1] in REPLACEMENTS or head[1] == "RELEASE"
                         or head[1:3] in (["STOP", "ALL"], ["TC", "STOP"]))):
                self.reset("Session modifiée. Vérifier le LTC avant toute nouvelle écoute.")
            return False
        if not self.connected():
            return True
        try:
            parts = message.split()
            ok = parts[0] == "OK"
            index = 3 if ok else 2
            if len(parts) <= index or not re.fullmatch("#[0-9]{1,20}", parts[index]):
                raise ValueError("Réponse LTC sans identifiant.")
            try:
                tag = integer(parts[index][1:])
            except ValueError:
                raise ValueError("Identifiant de réponse LTC incorrect.") from None
            request = self.pending
            if not request or request.tag != tag:
                if ok and tag not in self.recent and parts[2] in ("OFF", "ARM", "MONITOR", "LIST"):
                    self.reset("Commande LTC extérieure à cette vue. Vérifier l’état de la ligne.")
                return True
            if len(message) > 32768 or time.monotonic() >= request.deadline:
                raise ValueError("Réponse LTC périmée ou trop longue.")
            if not ok:
                detail = visible(" ".join(parts[3:]))[:115]
                if request.op == "OFF" and detail.startswith("entrée désarmée"):
                    self.driver_warning = True
                    self.reset("Conduite LTC retirée. Le pilote audio n’a pas confirmé sa fermeture."
                               " Vérifier l’entrée avant de reprendre.", ERROR)
                    return True
                raise ValueError("Refus du moteur. "+detail)
            if parts[2] != request.op or not message.isascii() or not message.isprintable():
                raise ValueError("Opération LTC inattendue.")
            if request.op == "LIST":
                self.show_page(parts[4:], request)
            else:
                self.update_status(request, parts[4:])
        except ValueError as exc:
            self.fail(str(exc))
        return True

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
        self.process = self.pending = self.review = self.page = self.status = None
        self.known.clear()
        if self.desk.line_time is self:
            self.desk.line_time = None
        if destroy:
            self.win.destroy()
