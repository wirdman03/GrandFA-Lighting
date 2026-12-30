"""Usages des presets, avec contrôle des lectures et de la révision au dernier instant."""
from itertools import count
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cues3
    from .gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, number, watch_write
    from .programmer import PAGE as BANK, REQUESTS, Preset, attribute, read_page, signed
else:
    import surface_cue_number as cues3
    from gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, number, watch_write
    from programmer import PAGE as BANK, REQUESTS, Preset, attribute, read_page, signed


MAX = 2**64-1
TAGS = count(time.monotonic_ns())
PAGE = 64
TIMEOUT = 6
SOURCES = {
    "DIRECT": "Programmeur direct",
    "BLIND": "Programmeur aveugle",
    "PALETTE": "Palette",
    "MANUAL": "Saisie de cue",
    "ROW": "Rang de recette",
    "COOKED": "Recette calculée",
    "LIVE": "Lecture en cours",
}
NOTES = {
    "DIRECT": "Le programmeur direct peut agir sur les sorties sans aucune séquence en lecture.",
    "PALETTE": "Ce lien direct change les prochains rappels de la palette et de ses parents.",
    "BLIND": "Le programmeur aveugle reste mémorisé pendant le travail en direct.",
    "MANUAL": "Saisie dans la cue. Elle peut masquer le résultat calculé pour le même attribut.",
    "ROW": "Déclaration de recette. Le rang et le groupe identifient la règle, pas un appareil individuel.",
    "COOKED": "Résultat calculé, même si une saisie le masque ou si la recette a changé depuis.",
    "LIVE": "Lien encore détenu par une lecture. L’attribut peut être masqué dans le mélange.",
}


def integer(text, title, low=0, high=MAX):
    n = number(text, title, low, high)
    if text != str(n):
        raise ValueError(f"{title} mal formé.")
    return n


def ident(text, title="Numéro de preset"):
    return integer(text, title, 1, 65535)


def delta(text):
    value = signed(text)
    if text != str(value):
        raise ValueError("Valeur signée mal formée.")
    return value


def pair(text, title):
    a, sep, b = text.partition(":")
    if not sep:
        raise ValueError(f"{title} incomplet.")
    return ident(a, title), ident(b, title)


def resolve(preset, offset):
    raw = preset.value+offset
    return max(0 if preset.kind == "ABS" else -65535, min(65535, raw))


def formatted(preset, offset=0):
    level = resolve(preset, offset)
    value = f"{level:+}" if preset.kind == "REL" else str(level)
    return value+(" *" if level != preset.value+offset else "")


def describe(preset):
    return f"P{preset.ident}   ·   {preset.title}   ·   {preset.attr}   ·   {formatted(preset)}"


def compatible(first, second):
    return first.ident != second.ident and (first.kind, first.attr) == (second.kind, second.attr)


class Reference(NamedTuple):
    source: str
    address: str
    item: int
    group: int | None
    offset: int

    def position(self):
        if self.source in ("DIRECT", "BLIND"):
            return (int(self.source == "BLIND"), 0, 0, 0, self.item)
        if self.source == "PALETTE":
            return (2, 0, 0, 0, self.item)
        sid, cue = cues3.parse_address(self.address)
        kind = {"MANUAL": 0, "ROW": 1, "COOKED": 2, "LIVE": 3}[self.source]
        return (4 if self.source == "LIVE" else 3, sid, cue, kind, self.item)

    def cells(self, preset, candidate=None):
        row = self.source == "ROW"
        palette = self.source == "PALETTE"
        label = f"Palette {self.item}" if palette else SOURCES[self.source]
        return (label, "—" if self.address == "-" else self.address,
                "—" if row or palette else self.item, self.item if row else "—", self.group or "—",
                f"{self.offset:+}", formatted(preset, self.offset),
                formatted(candidate, self.offset) if candidate else "—")


class Page(NamedTuple):
    preset: Preset
    blind: bool
    start: int
    total: int
    live: int
    rows: tuple
    playback: tuple
    revision: int

    @property
    def pages(self):
        return max(1, (self.total+PAGE-1)//PAGE)

    @property
    def stamp(self):
        return self.revision, self.playback, self.blind

    @property
    def nonlive(self):
        return self.total-self.live

    def same(self, other):
        return (self.stamp, self.preset, self.total, self.live) == (other.stamp, other.preset, other.total, other.live)


def parse_refs(items, expected, requested):
    if len(items) < 10 or len(items) > 10+PAGE:
        raise ValueError("Réponse d’usages incomplète ou trop longue.")
    values = []
    names = ("id", "kind", "attr", "value", "blind", "start", "total", "live", "playback", "revision")
    for item, name in zip(items[:8]+items[-2:], names):
        field, sep, text = item.partition("=")
        if not sep or field != name or not text:
            raise ValueError(f"Champ {name} absent ou mal ordonné.")
        values.append(text)
    pid, kind, attr, value, blind, start, total, live, playback, revision = values
    n = ident(pid)
    if n != expected or kind not in ("ABS", "REL") or blind not in ("0", "1"):
        raise ValueError("Preset, type ou programmeur différents de la demande.")
    level = integer(value, "Absolu", 0, 65535) if kind == "ABS" else delta(value)
    preset = Preset(n, kind, attribute(attr), level)
    start, total = integer(start, "Début"), integer(total, "Nombre de liens")
    live = integer(live, "Liens en lecture", 0, total)
    serial, sep, active = playback.partition(":")
    if not sep:
        raise ValueError("Compteurs de lecture absents.")
    playback = integer(serial, "Ordre de lecture"), integer(active, "Séquences en cours", 0, 65535)
    if (start != requested or start % PAGE or start and start >= total or len(items)-10 != min(PAGE, total-start)
            or live and not playback[1]):
        raise ValueError("Page d’usages décalée, périmée ou incomplète.")
    rows = []
    previous = None
    playing = {}
    for index, token in enumerate(items[8:-2], start):
        parts = token.split("@")
        if len(parts) != 4 or parts[0] not in SOURCES:
            raise ValueError("Usage de preset illisible.")
        source, address, item, offset = parts
        if (source == "LIVE") != (index >= total-live):
            raise ValueError("Compte des lectures incohérent.")
        if source in ("DIRECT", "BLIND", "PALETTE"):
            if address != "-":
                raise ValueError("Seule une cue peut porter une adresse de séquence.")
        else:
            sid, cue = cues3.parse_address(address)
            if source == "LIVE" and playing.setdefault(sid, cue) != cue:
                raise ValueError("Plusieurs cues actives dans une même séquence.")
        item, group = pair(item, "Rang et groupe") if source == "ROW" else (ident(item, "ID"), None)
        row = Reference(source, address, item, group, delta(offset))
        order = row.position()
        if previous is not None and previous >= order:
            raise ValueError("Usages en double ou désordonnés.")
        rows.append(row)
        previous = order
    if len(playing) > playback[1]:
        raise ValueError("Plus de séquences citées que de lectures.")
    return Page(preset, blind == "1", start, total, live, tuple(rows), playback, integer(revision, "Révision"))


class Plan(NamedTuple):
    source: Page
    target: Page | None

    def checked(self):
        if self.source.blind:
            raise ValueError("Le mode aveugle autorise uniquement la consultation.")
        if self.target:
            if self.target.stamp != self.source.stamp or not compatible(self.source.preset, self.target.preset):
                raise ValueError("Les deux presets doivent être compatibles et provenir du même état.")
        elif self.source.total:
            raise ValueError("Choisir et comparer un remplaçant pour les liens existants.")
        return self

    def body(self):
        body = f"UNPRESET {self.source.preset.ident}"
        return body+f" RELINK {self.target.preset.ident}" if self.target else body

    def command(self):
        self.checked()
        serial, active = self.source.playback
        return f"REFEDIT {self.source.revision} {serial}:{active} "+self.body()


class Request(NamedTuple):
    step: str
    tag: int | None
    deadline: float
    pid: int = 0
    start: int = 0
    plan: Plan | None = None


def line(parent):
    row = tk.Frame(parent, bg=parent["bg"])
    row.pack(fill="x", pady=3)
    return row


def label(parent, text="", color=DIM, size=13, **opts):
    w = tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=("Helvetica", -size, "bold"),
                 anchor="w", justify="left", **opts)
    w.pack(side="left", padx=(0, 6))
    return w


def entry(parent, variable, size):
    field = ttk.Entry(parent, textvariable=variable, width=size, font=("Helvetica", -14))
    field.pack(side="left", padx=(0, 6), ipady=4)
    return field


def button(parent, title, action):
    item = ttk.Button(parent, text=title, width=0, style="Refs.TButton", command=action)
    item.pack(side="left", padx=(0, 5), ipady=3)
    return item


def table(parent, columns):
    box = tk.Frame(parent, bg=PANEL)
    box.pack(fill="both", expand=True, pady=(5, 4))
    widget = ttk.Treeview(box, show="headings", columns=tuple(range(len(columns))), height=8,
                          selectmode="browse", style="Refs.Treeview")
    for n, (text, width) in enumerate(columns):
        widget.heading(n, text=text, anchor="w")
        widget.column(n, width=width, minwidth=44, anchor="w")
    scroll = ttk.Scrollbar(box, orient="vertical", command=widget.yview)
    scroll.pack(side="right", fill="y")
    widget.configure(yscrollcommand=scroll.set)
    widget.pack(fill="both", expand=True)
    return widget


def enable(widget, enabled):
    widget.configure(state="normal" if enabled else "disabled")


class PresetRefs:
    def __init__(self, desk, num=1):
        ident(str(num))
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=11, pady=9)
        self.win.title("GrandFA   /   Usages des presets")
        self.win.geometry(f"{max(955, min(1130, self.win.winfo_screenwidth()-40))}x"
                          f"{max(595, min(705, self.win.winfo_screenheight()-92))}")
        self.win.minsize(955, 595)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Unmap>", self.unmapped, add="+")
        self.closed = self.confirming = self.syncing = False
        self.process = self.timer = self.pending = self.source = self.candidate = self.bank = None
        self.latest = None
        self.epoch = 0
        self.pid = tk.StringVar(self.win, str(num))
        self.to = tk.StringVar(self.win)
        self.page_number = tk.StringVar(self.win, "1")
        self.bank_number = tk.StringVar(self.win, "1")
        self.build()
        watch_write(self.win, self.pid, self.different_source)
        watch_write(self.win, self.to, self.different_target)
        watch_write(self.win, self.page_number, self.controls)
        self.tick()

    def build(self):
        style = ttk.Style(self.win)
        style.configure("Refs.TButton", font=("Helvetica", -14), padding=(6, 3))
        style.configure("Refs.Treeview", rowheight=24, font=("Helvetica", -13))
        style.configure("Refs.Treeview.Heading", font=("Helvetica", -12, "bold"))
        row = line(self.win)
        label(row, "Usages du preset", INK, 17)
        self.source_entry = entry(row, self.pid, 7)
        self.source_entry.bind("<Return>", self.refresh)
        self.refresh_button = button(row, "Lire", self.refresh)
        self.origin = label(row, "En attente du moteur", GOLD, 14)
        self.mode = label(row, "", GOLD, 14)
        row = line(self.win)
        self.tally = label(row, "", LIVE, 13)
        self.meta = label(row, "", DIM, 13)
        self.note = tk.Label(self.win, bg=BG, fg=DIM, anchor="w", justify="left", wraplength=872,
                            height=2, font=("Helvetica", -14, "bold"))
        self.note.pack(side="bottom", fill="x", pady=(5, 0))

        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=(5, 5))
        left = tk.Frame(body, bg=PANEL, padx=8, pady=5)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        right = tk.Frame(body, bg=PANEL, padx=7, pady=5)
        right.pack(side="right", fill="y")

        row = line(left)
        self.first = button(row, " « ", lambda: self.jump(1))
        self.previous = button(row, " ‹ ", lambda: self.turn(-1))
        self.page_entry = entry(row, self.page_number, 6)
        self.page_entry.bind("<Return>", self.go)
        self.pages = label(row, "/ —", INK)
        self.go_button = button(row, "Voir", self.go)
        self.next = button(row, " › ", lambda: self.turn(1))
        self.last = button(row, " » ", lambda: self.jump(self.source.pages) if self.source else None)
        self.playing = button(row, "En lecture", self.find_live)
        self.rows = table(left, (("Origine", 151), ("Cue", 124), ("ID", 50), ("Rang", 48), ("Groupe", 57),
                                 ("Décalage", 69), ("Actuel", 68), ("Après", 70)))
        self.rows.tag_configure("playing", background="#9aedd3", foreground="#16332a")
        self.rows.bind("<<TreeviewSelect>>", self.describe)
        self.detail = label(line(left), "", INK, 13, height=2, wraplength=602)

        row = line(right)
        self.list_button = button(row, "Voir les presets", self.catalog)
        self.bank_total = label(row, "", GOLD, 12)
        self.options = table(right, (("Preset", 65), ("Attr.", 55), ("Valeur", 70)))
        self.options.bind("<<TreeviewSelect>>", self.pick)
        row = line(right)
        self.bank_previous = button(row, " ‹ ", lambda: self.bank_turn(-1))
        self.bank_entry = entry(row, self.bank_number, 4)
        self.bank_entry.bind("<Return>", self.catalog_go)
        self.bank_page = label(row, "/ —", INK, 12)
        self.bank_next = button(row, " › ", lambda: self.bank_turn(1))

        row = line(self.win)
        label(row, "Remplaçant", INK, 14)
        self.target_entry = entry(row, self.to, 7)
        self.target_entry.bind("<Return>", self.compare)
        self.compare_button = button(row, "Comparer", self.compare)
        self.destination = label(row, "", LIVE, 13, height=2, wraplength=555)
        row = line(self.win)
        self.relink_button = button(row, "Remplacer et supprimer…", self.relink)
        self.remove_button = button(row, "Supprimer sans lien…", self.remove)
        label(row, "Valeurs avant mélange   ·   * Limite atteinte", DIM, 13)
        self.clear()

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def ready(self):
        return self.connected() and not self.pending and not self.confirming

    def current(self):
        return bool(self.source and self.pid.get() == str(self.source.preset.ident)
                    and self.page_number.get() == str(self.source.start//PAGE+1))

    def reviewed(self):
        return bool(self.current() and self.candidate and self.to.get() == str(self.candidate.preset.ident)
                    and self.source.stamp == self.candidate.stamp and compatible(self.source.preset, self.candidate.preset))

    def controls(self, *_):
        if self.closed:
            return
        ready = self.ready()
        available = ready and self.source
        writing = self.pending and self.pending.step in ("WRITE", "VERIFY")
        enable(self.source_entry, not writing)
        enable(self.refresh_button, ready)
        enable(self.list_button, ready)
        enable(self.target_entry, not writing)
        enable(self.compare_button, available and self.current() and self.to.get())
        enable(self.page_entry, available)
        enable(self.go_button, available)
        for item in (self.first, self.previous):
            enable(item, available and self.source.start)
        for item in (self.last, self.next):
            enable(item, available and self.source.start+PAGE < self.source.total)
        enable(self.playing, available and self.source.live)
        enable(self.bank_previous, ready and self.bank and self.bank.start)
        enable(self.bank_next, ready and self.bank and self.bank.start+BANK < self.bank.total)
        enable(self.bank_entry, ready and self.bank)
        can = available and not self.source.blind and self.current()
        enable(self.remove_button, can and not self.source.total and not self.to.get())
        enable(self.relink_button, can and self.source.total and self.reviewed())

    def say(self, message, color=DIM):
        if not self.closed:
            self.note.configure(text=message[:202], fg=color)

    def clear_catalog(self):
        self.bank = None
        self.options.delete(*self.options.get_children())
        self.bank_number.set("1")
        self.bank_page.configure(text="/ —")
        self.bank_total.configure(text="")
        self.list_button.configure(text="Compatibles" if self.source else "Voir les presets")

    def clear(self):
        self.epoch += 1
        self.pending = self.source = self.candidate = None
        self.clear_catalog()
        self.rows.delete(*self.rows.get_children())
        self.pages.configure(text="/ —")
        self.origin.configure(text="Lire un numéro ou consulter la liste.", fg=GOLD)
        for field in (self.detail, self.tally, self.meta, self.destination, self.mode):
            field.configure(text="")
        self.controls()

    def fail(self, text):
        self.clear()
        self.say(text+" Relire les usages avant de poursuivre.", ERROR)

    def different_source(self, *_):
        if self.closed or self.syncing:
            return
        if not self.pending or self.pending.step not in ("WRITE", "VERIFY"):
            self.clear()
            self.set_text(self.to, "")

    def different_target(self, *_):
        if self.closed or self.syncing:
            return
        self.epoch += 1
        if self.pending and self.pending.step in ("COMPARE", "SOURCE", "TARGET"):
            self.pending = None
            self.say("Remplaçant modifié. Comparer à nouveau les presets.", GOLD)
        if self.candidate:
            self.candidate = None
            self.paint()
        self.destination.configure(text="")
        self.controls()

    def set_text(self, variable, value):
        self.syncing = True
        try:
            variable.set(str(value))
        finally:
            self.syncing = False

    def describe(self, _=None):
        if self.closed:
            return
        current = self.rows.selection()
        if current and self.source and int(current[0]) < len(self.source.rows):
            text = NOTES[self.source.rows[int(current[0])].source]
        else:
            text = "Les liens masqués sont inclus. Une référence en lecture ne garantit pas la priorité dans le mélange."
        self.detail.configure(text=text)

    def paint(self, focus=False):
        page = self.source
        self.origin.configure(text=describe(page.preset), fg=INK)
        self.mode.configure(text="AVEUGLE   ·   Lecture seule" if page.blind else "DIRECT",
                            fg=GOLD if page.blind else LIVE)
        self.tally.configure(text=f"{page.total} liens   ·   {page.live} en lecture")
        self.meta.configure(text=f"Rév. {page.revision}   ·   {page.playback[1]} séquences actives"
                                 f"   ·   Relevé à {time.strftime('%H:%M:%S')}")
        self.pages.configure(text=f"/ {page.pages}")
        self.set_text(self.page_number, page.start//PAGE+1)
        self.list_button.configure(text="Compatibles")
        self.rows.delete(*self.rows.get_children())
        other = self.candidate.preset if self.candidate else None
        for i, row in enumerate(page.rows):
            self.rows.insert("", "end", iid=str(i), values=row.cells(page.preset, other),
                             tags=("playing",) if row.source == "LIVE" else ())
        self.rows.yview_moveto(0)
        if focus and page.live:
            i = str(page.nonlive-page.start)
            if self.rows.exists(i):
                self.rows.selection_set(i)
                self.rows.see(i)
        self.destination.configure(text=(f"{describe(other)}   ·   {self.candidate.total} liens"
                                         f" dont {self.candidate.live} en lecture") if other else "")
        self.describe()
        self.controls()

    def show_catalog(self, page):
        for data in (self.source, self.candidate):
            if data and data.preset.ident in page.rows and data.preset != page.rows[data.preset.ident]:
                raise ValueError("Le catalogue et le relevé des usages indiquent des valeurs différentes.")
        self.bank = page
        self.options.delete(*self.options.get_children())
        for preset in page.rows.values():
            if not self.source or compatible(self.source.preset, preset):
                kind = "±" if preset.kind == "REL" else ""
                self.options.insert("", "end", iid=str(preset.ident),
                                    values=(str(preset.ident)+kind, preset.attr, formatted(preset)))
        total = max(1, (page.total+BANK-1)//BANK)
        self.bank_number.set(str(page.start//BANK+1))
        self.bank_page.configure(text=f"/ {total}")
        self.bank_total.configure(text=str(len(self.options.get_children())))
        self.say("Remplaçants de même type et attribut sur cette page de la liste complète." if self.source else
                 "Tous les presets de cette page. ± indique un relatif. Sélectionner puis choisir Lire.")

    def pick(self, _=None):
        selected = self.options.selection()
        if not self.bank or not selected or not self.ready():
            return
        ident = selected[0]
        if self.source:
            self.to.set(ident)
            self.say("Comparer les deux presets pour calculer les nouvelles valeurs.")
        else:
            self.pid.set(ident)
            self.say("Choisir Lire pour examiner les usages du preset.")

    def open_id(self, num):
        if self.closed or self.confirming or self.pending and self.pending.step in ("WRITE", "VERIFY"):
            return
        try:
            pid = ident(str(num))
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.set_text(self.pid, pid)
        self.set_text(self.to, "")
        self.clear()
        self.get("OPEN", pid)

    def refresh(self, _=None):
        if self.ready():
            self.open_id(self.pid.get())
        return "break"

    def jump(self, page, live=False):
        if self.ready() and self.source and 1 <= page <= self.source.pages:
            self.get("LIVE" if live else "PAGE", self.source.preset.ident, (page-1)*PAGE)

    def go(self, _=None):
        if self.ready() and self.source:
            try:
                self.jump(number(self.page_number.get(), "Page", 1, self.source.pages))
            except ValueError as exc:
                self.say(str(exc), ERROR)
        return "break"

    def turn(self, direction):
        if self.source:
            self.jump(self.source.start//PAGE+1+direction)

    def find_live(self):
        if self.source and self.source.live:
            self.jump(self.source.nonlive//PAGE+1, True)

    def catalog(self, start=0):
        if self.ready():
            tag = (next(REQUESTS)-1) % (2**32-1)+1
            self.pending = Request("BANK", tag, time.monotonic()+TIMEOUT, start=start)
            self.controls()
            self.desk.dispatch(f"PRESETS {start} {tag}")

    def bank_turn(self, delta):
        if self.bank:
            start = self.bank.start+delta*BANK
            if 0 <= start < self.bank.total:
                self.catalog(start)

    def catalog_go(self, _=None):
        if self.ready() and self.bank:
            try:
                pages = max(1, (self.bank.total+BANK-1)//BANK)
                self.catalog((number(self.bank_number.get(), "Page des presets", 1, pages)-1)*BANK)
            except ValueError as exc:
                self.say(str(exc), ERROR)
        return "break"

    def compare(self, _=None):
        if self.ready() and self.current():
            try:
                other = ident(self.to.get(), "Remplaçant")
                if other == self.source.preset.ident:
                    raise ValueError("Choisir deux presets différents.")
                self.candidate = None
                self.paint()
                self.get("COMPARE", other)
            except ValueError as exc:
                self.say(str(exc), ERROR)
        return "break"

    def get(self, step, pid, start=0, plan=None):
        if not self.ready():
            return
        tag = next(TAGS) & MAX
        self.pending = Request(step, tag, time.monotonic()+TIMEOUT, pid, start, plan)
        self.controls()
        self.say("Contrôle final du spectacle et des lectures…" if step in ("SOURCE", "TARGET") else
                 "Lecture des usages du preset…")
        self.desk.dispatch(f"REFS {pid} {start} {tag}")

    def matches(self, plan):
        if not self.connected() or not self.current() or self.source != plan.source or self.source.blind:
            return False
        if plan.target:
            return self.reviewed() and self.candidate == plan.target
        return not self.to.get() and not self.source.total

    def remove(self):
        self.confirm(False)

    def relink(self):
        self.confirm(True)

    def confirm(self, relink):
        if not self.ready() or not self.current() or self.source.blind:
            return
        if relink and (not self.reviewed() or not self.source.total):
            return
        plan = Plan(self.source, self.candidate if relink else None)
        if not self.matches(plan):
            return
        page, target = plan.source, plan.target
        text = [f"Supprimer {describe(page.preset)} ?"]
        if target:
            text.extend((f"Réaffecter les {page.total} liens, dont {page.live} en lecture, à {describe(target.preset)}.",
                         f"Le preset de destination possède déjà {target.total} liens, dont {target.live} en lecture.",
                         "Toutes les pages et tous les liens masqués sont inclus. Les décalages sont conservés. "
                         "Les niveaux peuvent changer immédiatement."))
        else:
            text.append("Aucun lien dans les programmeurs, les cues, les recettes ou les lectures.")
        text.append(f"Révision {page.revision}. Cette édition retire les autorisations MIDI de cue.")
        epoch = self.epoch
        self.confirming = True
        self.controls()
        try:
            answer = messagebox.askyesno("Remplacer et supprimer" if target else "Supprimer le preset",
                                         "\n\n".join(text), parent=self.win, default="no", icon="warning")
        finally:
            self.confirming = False
            self.controls()
        if answer and self.ready() and self.epoch == epoch and self.matches(plan):
            self.get("SOURCE", page.preset.ident, page.start, plan)

    def send(self, plan):
        if not self.ready() or not self.matches(plan):
            raise ValueError("Choix modifié. Aucun ordre envoyé.")
        command = plan.command()
        self.pending = Request("WRITE", None, time.monotonic()+TIMEOUT, plan=plan)
        self.controls()
        self.say("Attente de la confirmation du moteur…", GOLD)
        self.desk.dispatch(command)

    def acknowledge(self, plan, message):
        if message != "OK "+plan.body():
            raise ValueError("Le moteur a confirmé une autre suppression.")
        self.clear()
        self.latest = plan.source.revision+1
        self.set_text(self.to, "")
        if plan.target:
            self.set_text(self.pid, plan.target.preset.ident)
            self.get("VERIFY", plan.target.preset.ident, plan=plan)
        else:
            self.set_text(self.pid, "")
            self.say(f"Preset {plan.source.preset.ident} supprimé. Aucun lien à réaffecter.", LIVE)

    def verified(self, plan, page):
        first, second = plan.source, plan.target
        if (page.revision != first.revision+1 or page.preset != second.preset
                or page.blind or page.nonlive != first.nonlive+second.nonlive
                or page.playback == first.playback and page.live != first.live+second.live):
            raise ValueError("La suppression est confirmée, mais le résultat a changé.")
        self.source = page
        self.paint()
        self.say(f"P{first.preset.ident} supprimé. Affichage des usages de P{second.preset.ident} après réaffectation.", LIVE)

    def accept(self, request, page):
        if self.latest is not None and page.revision < self.latest:
            raise ValueError("Révision de spectacle périmée.")
        self.latest = page.revision
        step, plan = request.step, request.plan
        if step in ("OPEN", "PAGE", "LIVE"):
            if self.pid.get() != str(page.preset.ident):
                raise ValueError("Le numéro de preset a changé.")
            if step != "OPEN" and (not self.source or not self.source.same(page)
                                   or self.source.start == page.start and self.source.rows != page.rows):
                raise ValueError("Les usages ou les lectures ont changé entre les pages.")
            self.source = page
            self.paint(step == "LIVE")
            if page.blind:
                self.say("En aveugle, les usages restent consultables. Revenir au direct pour modifier les liens.", GOLD)
            elif not page.total:
                self.say("Aucun lien. La suppression de ce preset est possible après confirmation.")
            else:
                self.say("Choisir un remplaçant compatible puis comparer les valeurs. Lire actualise les usages.")
        elif step == "COMPARE":
            if not self.current() or self.source.stamp != page.stamp:
                raise ValueError("La révision, les lectures ou le programmeur ont changé.")
            if self.bank and page.preset.ident in self.bank.rows and page.preset != self.bank.rows[page.preset.ident]:
                raise ValueError("La valeur du remplaçant ne correspond pas à la liste.")
            if not compatible(self.source.preset, page.preset):
                self.say("Choisir un preset de même type et de même attribut. La cible lue est "+describe(page.preset)+".",
                         ERROR)
                return
            if self.to.get() != str(page.preset.ident):
                raise ValueError("Le remplaçant a changé.")
            self.candidate = page
            self.paint()
            self.say("Comparaison locale de toutes les lignes visibles. Le remplacement porte sur toutes les pages.", GOLD)
        elif step in ("SOURCE", "TARGET"):
            if not self.matches(plan) or page != (plan.source if step == "SOURCE" else plan.target):
                raise ValueError("Le preset ou les lectures ont changé depuis la confirmation. Aucun ordre envoyé.")
            if step == "SOURCE" and plan.target:
                self.get("TARGET", plan.target.preset.ident, plan=plan)
            else:
                self.send(plan)
        elif step == "VERIFY":
            self.verified(plan, page)

    def receive(self, message):
        head = message.split(" ", 4)
        if len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        kind, verb = head[:2]
        own = verb == "REFS"
        if not self.connected():
            return own
        request = self.pending
        try:
            if verb == "UNPRESET" and kind == "OK":
                if request and request.step == "WRITE" and time.monotonic() < request.deadline:
                    self.acknowledge(request.plan, message)
                else:
                    self.fail("Suppression reçue hors de l’opération en cours.")
            elif kind == "ERR" and (verb == "REFEDIT" or message.startswith("ERR commande appliquée")):
                if request and request.step == "WRITE":
                    if "commande appliquée" in message:
                        self.fail("Commande appliquée mais sauvegarde automatique suspendue. Ne pas renvoyer l’ordre.")
                    else:
                        self.fail("Suppression refusée. "+" ".join(message.split()[2:])[:112])
            elif verb in ("REFS", "PRESETS"):
                if not request or request.step == "WRITE" or (verb == "PRESETS") != (request.step == "BANK"):
                    return own
                if len(head) < 3 or not re.fullmatch("#[0-9]{1,20}", head[2]):
                    if verb == "PRESETS":
                        return False
                    raise ValueError("Numéro de réponse d’usages incorrect.")
                if head[2] != f"#{request.tag}":
                    return own
                own = True
                if len(message) > 32768 or time.monotonic() >= request.deadline:
                    raise ValueError("Réponse trop longue ou hors délai.")
                items = message.split()[3:]
                self.pending = None
                if kind == "ERR":
                    if request.step == "COMPARE":
                        self.say("Remplaçant indisponible. "+" ".join(items)[:112], ERROR)
                        self.controls()
                        return True
                    raise ValueError("Lecture refusée. "+" ".join(items)[:112])
                if request.step == "BANK":
                    bank = read_page("PRESETS", items, request.start)
                    if (self.latest is not None and bank.revision < self.latest
                            or self.source and self.source.revision != bank.revision
                            or self.bank and (self.bank.revision, self.bank.total) != (bank.revision, bank.total)):
                        raise ValueError("Catalogue d’une autre révision.")
                    self.latest = bank.revision
                    self.show_catalog(bank)
                else:
                    self.accept(request, parse_refs(items, request.pid, request.start))
                self.controls()
            elif kind == "OK":
                change = verb in ("GO", "STOP", "NEXT", "BACK") or (
                    verb == "EXEC" and head[3:4] in (["GO"], ["STOP"]))
                revision = re.search(r"\brevision=([0-9]{1,20})\b", message) if verb.startswith("page=") else None
                stale = revision and self.latest is not None and self.latest < int(revision[1]) <= MAX
                if stale:
                    self.latest = int(revision[1])
                if request and request.step == "OPEN":
                    # Des états du pupitre peuvent encore arriver avant le premier relevé.
                    # Il n'y a ici ni formulaire armé ni aperçu à annuler.
                    return False
                if request and request.step == "VERIFY" and change:
                    return False  # L'édition est confirmée. Le compte des lectures peut encore varier.
                if ((change or stale or edited(head)) and (self.source or self.bank or request)
                        and not (request and request.step == "WRITE")):
                    self.fail("Le spectacle ou les lectures ont changé.")
        except ValueError as exc:
            self.fail(str(exc))
        return own

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        process = self.desk.proc
        if process is not None and process.poll() is not None:
            process = None
        if process is not self.process:
            self.process = process
            self.latest = None
            self.clear()
            self.set_text(self.to, "")
            if process is not None:
                self.refresh()
        if process is None:
            self.say("Moteur déconnecté. Les confirmations sont annulées.", ERROR)
        elif self.pending and time.monotonic() >= self.pending.deadline:
            self.fail("Réponse non reçue. Aucune commande ne sera répétée.")
        if not self.closed:
            self.timer = self.win.after(175, self.tick)

    def unmapped(self, event):
        if event.widget == self.win and not self.closed:
            self.epoch += 1
            if self.pending and self.pending.step in ("SOURCE", "TARGET"):
                self.pending = None
                self.controls()
                self.say("Confirmation abandonnée.", GOLD)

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
        self.source = self.candidate = self.pending = self.bank = self.process = None
        if self.desk.preset_refs is self:
            self.desk.preset_refs = None
        if destroy:
            self.win.destroy()
