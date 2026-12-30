"""Origine des valeurs d’une cue. La seule commande émise est TRACKVIEW."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import surface_cue_number as cue_number
    from .gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, watch_write
    from .parts import U32, U64, decode_label, input_cue, number
    from .profiles import ATTRIBUTES
else:
    import surface_cue_number as cue_number
    from gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, watch_write
    from parts import U32, U64, decode_label, input_cue, number
    from profiles import ATTRIBUTES

PAGE, TIMEOUT = 64, 6
TAGS = count(1)
HEADER = ("cue", "first", "last", "tracking", "previous", "seqname", "cuename",
          "fade", "delay", "start", "total")
STATES = {"LOCAL": "Locale", "TRACK": "Héritée", "BLOCK": "Barrière", "DROP": "Libérée"}
KINDS = {"MANUAL": "Saisie", "ROW": "Rang", "COOKED": "Calculée"}
LAYERS = {"ABS": "Absolu", "REL": "Relatif"}
TIMES = {"CUE": "Cue", "PART": "Partie", "KEY": "Individuel"}
ORDERS = ("Par ID", "Origine croissante", "Origine décroissante", "Par état")
COLORS = {"LOCAL": LIVE, "TRACK": "#8acdf5", "BLOCK": GOLD, "DROP": ERROR}


def unsigned(text, low=1, high=65535):
    if len(text) > 1 and text[0] == "0":
        raise ValueError("Nombre non canonique.")
    return number(text, "Nombre", low, high)


def code(text, signed):
    if signed and text.startswith("-"):
        return -unsigned(text[1:])
    return unsigned(text, 0)


def field(word, name):
    key, sep, value = word.partition("=")
    if not sep or key != name or not value:
        raise ValueError("En-tête de suivi incomplet.")
    return value


@dataclass(frozen=True)
class Row:
    fixture: int
    attr: str
    layer: str
    state: str
    origin: cue_number.CueId
    kind: str
    rank: int | None
    group: int | None
    expression: str
    level: int | None
    part: int
    fade: int | None
    delay: int | None
    timing: str

    @property
    def key(self):
        return self.fixture, self.attr, self.layer

    @property
    def expression_label(self):
        name = self.expression
        if name == "PHASER":
            return "Phaser"
        if name.startswith("CYCLE"):
            return "Cycle " + name[5:]
        if name.startswith("P"):
            preset, offset = name.split(":")
            return preset + (f" {int(offset):+d}" if offset != "0" else "")
        return name


@dataclass(frozen=True)
class Page:
    tag: int
    seq: int
    cue: cue_number.CueId
    first: int
    last: int
    tracking: bool
    previous: cue_number.CueId | None
    sequence_name: str
    cue_name: str
    fade: int
    delay: int
    start: int
    total: int
    rows: tuple
    revision: int

    @property
    def address(self):
        return f"{self.seq}:{self.cue}"

    @property
    def query(self):
        return self.seq, self.cue, self.first, self.last

    @property
    def identity(self):
        return (self.query, self.tracking, self.previous, self.sequence_name, self.cue_name,
                self.fade, self.delay, self.total, self.revision)


def parse_row(item, first, last, cue, previous, tracking, times):
    if len(item) > 104:  # 9999.999 occupies three more characters than 65535.
        raise ValueError
    (fixture, attr, layer, state, origin, kind, rank, group, expr, level,
     part, fade, delay, timing) = item.split("@")
    fixture, origin, part = unsigned(fixture, first, last), cue_number.parse_wire(origin), unsigned(part, 0, 32)
    if origin > cue:
        raise ValueError
    if attr not in ATTRIBUTES or layer not in LAYERS or state not in STATES or kind not in KINDS:
        raise ValueError
    if (state in ("LOCAL", "BLOCK") and origin != cue
            or state == "TRACK" and (not tracking or previous is None or origin > previous)
            or state == "DROP" and (tracking or origin != previous)
            or state == "BLOCK" and (not tracking or previous is None or kind != "MANUAL")):
        raise ValueError
    if kind == "ROW":
        rank, group = unsigned(rank), unsigned(group)
    elif (rank, group) == ("-", "-"):
        rank = group = None
    else:
        raise ValueError

    relative = layer == "REL"
    level = None if level == "-" else code(level, relative)
    if expr.startswith("P") and expr != "PHASER":
        preset, delta = expr[1:].split(":")
        unsigned(preset)
        code(delta, True)
        if level is None:
            raise ValueError
    elif kind != "MANUAL":
        raise ValueError
    elif expr.startswith("CYCLE"):
        unsigned(expr[5:])
        if level is not None:
            raise ValueError
    elif expr == "PHASER":
        if relative or level is not None:
            raise ValueError
    elif code(expr, relative) != level:
        raise ValueError

    if state == "DROP":
        if part or (fade, delay, timing) != ("-", "-", "-"):
            raise ValueError
        fade = delay = None
    else:
        fade, delay = unsigned(fade, 0, U32), unsigned(delay, 0, U32)
        if (timing not in TIMES or timing == "PART" and not part or timing == "CUE" and part):
            raise ValueError
        if timing != "KEY" and times.setdefault(part, (fade, delay)) != (fade, delay):
            raise ValueError
    return Row(fixture, attr, layer, state, origin, kind, rank, group, expr, level, part, fade, delay, timing)


def consecutive(left, right):
    if left.key >= right.key:
        raise ValueError("Deux lignes sont dupliquées ou désordonnées.")
    if left.key[:2] == right.key[:2] and "DROP" not in (left.state, right.state):
        if (left.part, left.fade, left.delay, left.timing) != (right.part, right.fade, right.delay, right.timing):
            raise ValueError("Temps différents entre deux couches actives.")


def parse_tracking(msg):
    """Une trame résume une seule révision et deux couches indépendantes par attribut."""
    try:
        if not isinstance(msg, str) or len(msg) >= 8192 or not msg.isascii() or not msg.isprintable():
            raise ValueError
        ok, family, raw, *words = msg.split(" ")
        if (ok != "OK" or family != "TRACKVIEW" or not raw.startswith("#")
                or not len(HEADER) + 1 <= len(words) <= len(HEADER) + 1 + PAGE):
            raise ValueError
        tag = unsigned(raw[1:], 0, U64)
        revision = unsigned(field(words[-1], "revision"), 0, U64)
        (address, first, last, tracking, prev, sequence_name, cue_name, fade, delay, start,
         total) = (field(words[n], key) for n, key in enumerate(HEADER))
        seq, cue = cue_number.parse_address(address)
        first = unsigned(first)
        last = unsigned(last, first)
        previous = None if prev == "-" else cue_number.parse_wire(prev)
        if previous is not None and previous >= cue:
            raise ValueError
        if tracking not in ("ON", "OFF"):
            raise ValueError
        fade, delay = unsigned(fade, 0, U32), unsigned(delay, 0, U32)
        start, total = unsigned(start, 0, U32), unsigned(total, 0, U32)
        records = words[len(HEADER):-1]
        if total > (last-first+1) * len(ATTRIBUTES) * 2 or len(records) != min(PAGE, max(0, total-start)):
            raise ValueError
        tracking = tracking == "ON"
        times = {0: (fade, delay)}
        rows = []
        for item in records:
            r = parse_row(item, first, last, cue, previous, tracking, times)
            if rows:
                consecutive(rows[-1], r)
            rows.append(r)
        return Page(tag, seq, cue, first, last, tracking, previous, decode_label(sequence_name),
                    decode_label(cue_name), fade, delay, start, total, tuple(rows), revision)
    except ValueError:
        raise ValueError("Page de suivi incomplète ou incohérente. Relire la cue.") from None


def ordered(rows, order):
    if order == ORDERS[1]:
        return sorted(rows, key=lambda r: (cue_number.ordinal(r.origin), r.key))
    if order == ORDERS[2]:
        return sorted(rows, key=lambda r: (-cue_number.ordinal(r.origin), r.key))
    if order == ORDERS[3]:
        return sorted(rows, key=lambda r: (tuple(STATES).index(r.state), r.key))
    return rows


def visible(name):
    # Certains noms importés contiennent des marques de formatage invisibles.
    return "".join(c if c.isprintable() else "·" for c in name) or "Sans nom"


def explain(page, r):
    address = f"{page.seq}:{r.origin}"
    head = f"ID {r.fixture}   ·   {r.attr}   ·   {LAYERS[r.layer]}"
    origin = {
        "LOCAL": f"Valeur écrite dans la cue {address}.",
        "TRACK": f"Héritée de la cue {address}, sans nouvelle saisie ici.",
        "BLOCK": "Saisie identique à la valeur suivie. Elle arrête l’héritage antérieur.",
        "DROP": f"Couche de la cue {address} absente ici, suivi désactivé.",
    }[r.state]
    kind = {"MANUAL": "Saisie", "ROW": f"Recette, rang {r.rank}, groupe {r.group}",
            "COOKED": "Résultat de recette calculé"}[r.kind]
    if r.expression == "PHASER" or r.expression.startswith("CYCLE"):
        target = f"{r.expression_label}   ·   valeur variable"
    elif r.expression.startswith("P"):
        preset, offset = r.expression[1:].split(":")
        target = f"Preset {preset}   ·   décalage {int(offset):+d}   ·   niveau {r.level}"
    else:
        target = f"Niveau fixe {r.level}"
    if r.state == "DROP":
        timing = "Dernière valeur indiquée pour mémoire. Aucun temps de restitution dans cette cue."
    else:
        where = {"KEY": "Individuels", "PART": f"Partie {r.part}", "CUE": "Généraux"}[r.timing]
        timing = f"Temps de {page.address}   ·   {where}   ·   fondu {r.fade} ms   ·   délai {r.delay} ms"
    return f"{head}    /    {origin}", f"{kind}   ·   {target}", timing


@dataclass(frozen=True)
class Anchor:
    query: tuple
    start: int
    revision: int
    key: tuple


@dataclass(frozen=True)
class Request:
    tag: int
    query: tuple
    start: int
    deadline: float
    reference: Page | None
    revision: int | None
    key: tuple | None


class Tracking:
    def __init__(self, desk, seq=1, cue=1):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        self.win.title("GrandFA   /   Suivi des cues")
        self.win.geometry(f"{max(894, min(1090, self.win.winfo_screenwidth()-40))}x"
                          f"{max(580, min(715, self.win.winfo_screenheight()-92))}")
        self.win.minsize(894, 580)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.closed = self.setting = False
        self.timer = self.watch = self.pending = self.process = self.view = self.back = None
        self.row_map = {}
        self.inputs = tuple(tk.StringVar(self.win) for _ in range(4))
        self.sequence, self.cue, self.first, self.last = self.inputs
        self.order = tk.StringVar(self.win, ORDERS[0])
        self.sequence_name, self.cue_name = tk.StringVar(self.win), tk.StringVar(self.win)
        self.page_number = tk.StringVar(self.win, "1")
        self.layout()
        for var in self.inputs:
            watch_write(self.win, var, self.changed)
        self.open_address(seq, cue)
        self.monitor()

    def layout(self):
        def bar(bg=BG, side="top"):
            frame = tk.Frame(self.win, bg=bg)
            frame.pack(side=side, fill="x", pady=2)
            return frame

        def label(frame, text="", color=DIM, size=14, side="left", stretch=False):
            item = tk.Label(frame, text=text, bg=frame["bg"], fg=color, anchor="w",
                            font=("Helvetica", -size, "bold"), width=1 if stretch else 0)
            item.pack(side=side, padx=4, fill="x", expand=stretch)
            return item

        def button(frame, title, fn, side="left"):
            item = ttk.Button(frame, text=title, command=fn, width=0, style="Tracking.TButton")
            item.pack(side=side, padx=3, ipady=4, pady=2)
            return item

        def entry(frame, variable, action, width=6):
            item = tk.Entry(frame, textvariable=variable, bg=FIELD, fg=INK, insertbackground=LIVE,
                            font=("Helvetica", -15), justify="center", width=width,
                            relief="flat", highlightthickness=1, highlightbackground="#41525b",
                            highlightcolor=LIVE)
            item.pack(side="left", padx=3, ipady=5, pady=2)
            item.bind("<Return>", lambda _: action())
            return item

        style = ttk.Style(self.win)
        style.configure("Tracking.TButton", font=("Helvetica", -14), padding=(3, 3))
        style.configure("Tracking.Treeview", rowheight=29, font=("Helvetica", -14))
        style.configure("Tracking.Treeview.Heading", font=("Helvetica", -13, "bold"))
        title = bar()
        label(title, "SUIVI DES CUES", LIVE, 19)
        label(title, "Lecture seule", DIM)
        self.rev = label(title, color=INK, side="right")
        self.mode = label(title, color=GOLD, stretch=True)
        query = bar(PANEL)
        for name, var in zip(("Séquence", "Cue", "ID de", "à"), self.inputs):
            label(query, name)
            entry(query, var, self.read, 9 if var is self.cue else 6)
        self.refresh_button = button(query, "Lire la cue", self.read, "right")
        self.cancel_button = button(query, "Annuler", self.cancel, "right")
        self.all_button = button(query, "Tous les ID", self.all_ids, "right")

        titles = bar(PANEL)
        self.names = []
        for title, var in (("Séquence", self.sequence_name), ("Cue", self.cue_name)):
            label(titles, title)
            name = ttk.Entry(titles, textvariable=var, state="readonly", width=8, font=("Helvetica", -15))
            name.pack(side="left", fill="x", expand=True, padx=(2, 7), ipady=3, pady=3)
            self.names.append(name)
        line = bar()
        self.summary = label(line, color=INK, stretch=True)
        label(line, "Tri de la page")
        self.sorter = ttk.Combobox(line, textvariable=self.order, values=ORDERS, state="readonly",
                                   width=19, font=("Helvetica", -14))
        self.sorter.pack(side="left", padx=3, ipady=3)
        self.sorter.bind("<<ComboboxSelected>>", self.sort)

        self.notice = label(bar(side="bottom"), color=GOLD, stretch=True)
        self.notice.configure(anchor="w", justify="left", height=2, wraplength=838)
        nav = bar(side="bottom")
        self.begin = button(nav, "Première", lambda: self.turn(0))
        self.prev = button(nav, "‹  Précédente", lambda: self.step(-1))
        label(nav, "Page")
        self.jump = entry(nav, self.page_number, self.goto, 7)
        self.total = label(nav, "/  —")
        self.go_page = button(nav, "Afficher", self.goto)
        self.next = button(nav, "Suivante  ›", lambda: self.step(1))
        self.end = button(nav, "Dernière", lambda: self.turn(self.final_page()))
        self.interval = label(nav, color=INK, stretch=True)
        details = tk.Frame(self.win, bg=PANEL, padx=9, pady=6)
        details.pack(side="bottom", fill="x", pady=(5, 1))
        sub = tk.Frame(details, bg=PANEL)
        sub.pack(fill="x")
        self.origin = button(sub, "Voir l’origine", self.open_origin, "right")
        self.return_button = button(sub, "Retour", self.go_back, "right")
        self.line = label(sub, color=INK, stretch=True)
        self.line.configure(height=2, wraplength=605, justify="left")
        self.value = tk.Label(details, fg=INK, bg=PANEL, anchor="w", font=("Helvetica", -14), width=1)
        self.value.pack(fill="x", padx=4)
        self.timing = tk.Label(details, fg=DIM, bg=PANEL, anchor="w", font=("Helvetica", -14), width=1)
        self.timing.pack(fill="x", padx=4)

        area = tk.Frame(self.win, bg=PANEL)
        area.pack(fill="both", expand=True, pady=(4, 0))
        columns = (("id", "ID", 56), ("attr", "Attribut", 92), ("layer", "Couche", 72),
                   ("state", "État", 85), ("origin", "Origine", 80), ("kind", "Source", 88),
                   ("expression", "Écriture", 134), ("level", "Niveau", 73),
                   ("part", "Partie", 59), ("timing", "Temps", 89))
        self.tree = ttk.Treeview(area, show="headings", columns=tuple(c[0] for c in columns),
                                 height=5, selectmode="browse", style="Tracking.Treeview")
        for key, title, width in columns:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=42, anchor="center")
        self.tree.heading("origin", command=self.origin_sort)
        self.tree.heading("id", command=lambda: self.order_by(ORDERS[0]))
        self.tree.heading("state", command=lambda: self.order_by(ORDERS[3]))
        for state, color in COLORS.items():
            self.tree.tag_configure(state, foreground=color, background=FIELD)
        scroll = ttk.Scrollbar(area, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)

    def say(self, message, color=DIM):
        self.notice.configure(text=message, fg=color)

    def selected(self):
        items = self.tree.selection()
        return self.row_map.get(items[0]) if len(items) == 1 else None

    def select(self, _event=None):
        r = self.selected()
        if r and self.view:
            text, value, timing = explain(self.view, r)
            self.line.configure(text=text, fg=COLORS[r.state])
            self.value.configure(text=value)
            self.timing.configure(text=timing)
        else:
            self.line.configure(text="Choisir une ligne pour lire son origine et ses temps.", fg=DIM)
            self.value.configure(text="")
            self.timing.configure(text="")
        self.enable()

    def order_by(self, order):
        self.order.set(order)
        self.sort()

    def origin_sort(self):
        self.order_by(ORDERS[2] if self.order.get() == ORDERS[1] else ORDERS[1])

    def sort(self, _event=None):
        r = self.selected()
        if self.view:
            self.populate(r.key if r else None)

    def populate(self, key):
        self.tree.delete(*self.tree.get_children())
        self.row_map = {}
        order = self.order.get()
        preferred = None
        for n, r in enumerate(ordered(self.view.rows, order)):
            item = str(n)
            self.row_map[item] = r
            if r.key == key:
                preferred = item
            self.tree.insert("", "end", iid=item, values=(
                r.fixture, r.attr, LAYERS[r.layer], STATES[r.state], str(r.origin), KINDS[r.kind],
                r.expression_label, r.level if r.level is not None else "Variable",
                r.part if r.state != "DROP" else "—", TIMES.get(r.timing, "—")), tags=(r.state,))
        self.tree.heading("origin", text={ORDERS[1]: "Origine ↑", ORDERS[2]: "Origine ↓"}.get(order, "Origine"))
        if self.row_map:
            item = preferred or "0"
            self.tree.selection_set(item)
            self.tree.focus(item)
            self.tree.see(item)
        self.select()

    def show(self, page, key):
        self.view = page
        self.mode.configure(text=f"{page.address}    /    Suivi {'actif' if page.tracking else 'coupé'}",
                            fg=LIVE if page.tracking else GOLD)
        self.rev.configure(text=f"Révision {page.revision}")
        self.sequence_name.set(visible(page.sequence_name))
        self.cue_name.set(visible(page.cue_name))
        for item in self.names:
            item.xview_moveto(0)
        previous = f"Cue précédente {page.previous}" if page.previous else "Première cue"
        self.summary.configure(text=f"{previous}   ·   Fondu {page.fade} ms   ·   Délai {page.delay} ms")
        self.total.configure(text=f"/ {self.final_page()//PAGE + 1}")
        self.page_number.set(str(page.start//PAGE + 1))
        self.interval.configure(text=(f"{page.start+1}–{page.start+len(page.rows)} sur {page.total}"
                                     if page.rows else "Aucune ligne"))
        self.populate(key)
        if not page.rows:
            self.say("Aucune couche pour cette plage d’ID. Changer les bornes ou choisir « Tous les ID ».", GOLD)
        elif key and self.selected().key != key:
            self.say("Ligne absente de cette page. Consulter les autres pages de l’appareil.", GOLD)
        else:
            self.say("Cible enregistrée avant fusion et masters. « Barrière » désigne une répétition à l’identique. "
                     "Le tri porte sur les lignes de cette page.")

    def clear(self):
        self.view = None
        self.row_map = {}
        self.tree.delete(*self.tree.get_children())
        self.sequence_name.set("")
        self.cue_name.set("")
        self.mode.configure(text="")
        self.rev.configure(text="")
        self.summary.configure(text="")
        self.total.configure(text="/ —")
        self.page_number.set("1")
        self.interval.configure(text="")
        self.select()

    def enable(self):
        p, r = self.view, self.selected()
        for button, allowed in (
            (self.cancel_button, self.pending), (self.begin, p and p.start), (self.prev, p and p.start),
            (self.next, p and p.start < self.final_page()), (self.end, p and p.start < self.final_page()),
            (self.jump, p and p.total > PAGE), (self.go_page, p and p.total > PAGE),
            (self.origin, p and r and r.origin != p.cue), (self.return_button, self.back and not self.pending),
        ):
            button.configure(state="normal" if allowed else "disabled")

    def set_inputs(self, query):
        self.setting = True
        try:
            for var, value in zip(self.inputs, query):
                var.set(str(value))
        finally:
            self.setting = False

    def read_inputs(self):
        seq, cue, first, last = (v.get().strip() for v in self.inputs)
        first = number(first, "Premier ID")
        return number(seq, "Séquence"), input_cue(cue), first, number(last, "Dernier ID", first)

    def open_address(self, seq, cue):
        if not self.closed:
            try:
                cue = input_cue(cue)
            except ValueError as exc:
                self.fail(str(exc))
                return
            self.set_inputs((seq, cue, 1, 65535))
            self.read()

    def all_ids(self):
        if not self.closed:
            self.set_inputs((self.sequence.get(), self.cue.get(), 1, 65535))
            self.read()

    def read(self):
        if self.closed:
            return
        self.back = None
        try:
            query = self.read_inputs()
        except ValueError as exc:
            self.fail(str(exc))
            return
        self.set_inputs(query)
        self.request(query, 0)

    def changed(self, *_):
        if not self.setting and not self.closed and (self.view or self.pending or self.back):
            self.fail("Critères modifiés. Choisir « Lire la cue » pour consulter.", DIM)

    def final_page(self):
        return max(0, self.view.total-1)//PAGE*PAGE if self.view else 0

    def goto(self):
        if self.view:
            try:
                n = number(self.page_number.get().strip(), "Page", 1, self.final_page()//PAGE+1)
            except ValueError as exc:
                self.say(str(exc), GOLD)
                return
            self.turn((n-1)*PAGE)

    def step(self, direction):
        if self.view:
            self.turn(self.view.start + direction*PAGE)

    def turn(self, start):
        if self.closed or self.pending or not self.view or start % PAGE or not 0 <= start <= self.final_page():
            return
        p = self.view
        if start == p.start:
            self.page_number.set(str(start//PAGE+1))
            return
        self.request(p.query, start, reference=p, revision=p.revision)

    def open_origin(self):
        p, r = self.view, self.selected()
        if self.closed or not p or not r or self.pending or r.origin == p.cue:
            return
        self.back = Anchor(p.query, p.start, p.revision, r.key)
        query = p.seq, r.origin, r.fixture, r.fixture
        self.set_inputs(query)
        self.request(query, 0, revision=p.revision, key=r.key)

    def go_back(self):
        if self.closed or self.pending or not self.back:
            return
        anchor = self.back
        self.back = None
        self.set_inputs(anchor.query)
        self.request(anchor.query, anchor.start, revision=anchor.revision, key=anchor.key)

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def request(self, query, start, reference=None, revision=None, key=None):
        if revision is not None and not self.connected():
            self.fail("Connexion remplacée. Relire la cue avant de changer de page.")
            return
        self.stop()
        self.process = self.desk.proc
        if not self.connected():
            self.fail("Moteur déconnecté. Relire la cue après reconnexion.")
            return
        tag = next(TAGS)
        self.pending = Request(tag, query, start, time.monotonic()+TIMEOUT, reference, revision, key)
        self.clear()
        seq, cue, first, last = query
        self.mode.configure(text=f"Lecture de {seq}:{cue}…", fg=GOLD)
        self.say("Lecture du suivi en cours…")
        self.timer = self.win.after(TIMEOUT*1000, self.expire)
        self.desk.dispatch(f"TRACKVIEW {seq}:{cue} {first} {last} {start} {tag} CUES3")

    def stop(self):
        if self.timer:
            self.win.after_cancel(self.timer)
        self.pending = self.timer = None

    def fail(self, reason, color=ERROR):
        self.stop()
        self.process = self.back = None
        self.clear()
        self.say(reason, color)

    def cancel(self, _event=None):
        if not self.closed and self.pending:
            self.fail("Lecture annulée. Aucune modification du spectacle.", DIM)

    def expire(self):
        if self.pending and not self.closed:
            self.fail("Réponse absente. Relire la cue.")

    def monitor(self):
        # Vérification locale du processus uniquement. Aucune lecture périodique du spectacle.
        self.watch = None
        if self.closed or self.desk.closing:
            return
        if self.process and not self.connected():
            self.fail("Liaison perdue ou remplacée. Relire la cue.")
        self.watch = self.win.after(400, self.monitor)

    def receive(self, msg):
        if self.closed or self.desk.closing:
            return False
        head = msg.split(" ", 3)
        if len(head) < 2:
            return False
        req = self.pending
        if head[1] == "TRACKVIEW":
            if not req or head[2:3] != [f"#{req.tag}"]:
                return True
            self.stop()
            try:
                if not self.connected() or time.monotonic() >= req.deadline:
                    raise ValueError("Réponse périmée ou connexion remplacée. Relire la cue.")
                if head[0] == "ERR":
                    reason = visible(head[3])[:155] if len(head) == 4 and head[3] else "Lecture refusée."
                    raise ValueError(reason)
                page = parse_tracking(msg)
                if (page.tag != req.tag or page.query != req.query or page.start != req.start
                        or self.read_inputs() != req.query):
                    raise ValueError("Réponse d’une autre cue, plage ou page. Relire la cue.")
                if req.revision is not None and page.revision != req.revision:
                    raise ValueError(f"Révision modifiée de {req.revision} à {page.revision}. "
                                     "Relire la cue depuis la première page.")
                old = req.reference
                if old:
                    if old.identity != page.identity or not old.rows or not page.rows:
                        raise ValueError("Contenu de la cue modifié entre deux pages. Relire la cue.")
                    left, right = (old, page) if old.start < page.start else (page, old)
                    consecutive(left.rows[-1], right.rows[0])
                self.show(page, req.key)
            except ValueError as exc:
                self.fail(str(exc))
            return True

        if self.view or req:
            revision = self.view.revision if self.view else req.revision
            match = re.search(r"\brevision=([0-9]{1,20})\b", msg) if msg.startswith("OK page=") else None
            if revision is not None and match and int(match[1]) > revision:
                self.fail(f"Révision modifiée de {revision} à {match[1]}. Relire la cue.", GOLD)
            elif edited(msg.split()) or msg.startswith("ERR commande appliquée"):
                self.fail("Spectacle modifié. Relire la cue pour vérifier sa nouvelle révision.", GOLD)
        return False

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        self.stop()
        if self.watch:
            self.win.after_cancel(self.watch)
            self.watch = None
        self.view = self.back = self.process = None
        self.row_map.clear()
        if self.desk.tracking is self:
            self.desk.tracking = None
        if destroy:
            self.win.destroy()
