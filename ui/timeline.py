"""Frise multipiste. Le curseur, la sélection et les essais restent locaux."""
from collections import deque
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cues3
    from .gridview import BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, ERROR, desktop_metrics, edited, number, watch_write
    from .desk_view import TTL as TRACK_TTL
    from .midi_ports import TAGS as CLOCK_TAGS, enable, fields, visible
else:
    import surface_cue_number as cues3
    from gridview import BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, ERROR, desktop_metrics, edited, number, watch_write
    from desk_view import TTL as TRACK_TTL
    from midi_ports import TAGS as CLOCK_TAGS, enable, fields, visible


MAX = 2**64-1
PAGE = 256
TIMEOUT = 5
TAGS = count(time.monotonic_ns())
STATES = {"STOPPED": "Arrêt", "PLAYING": "Lecture", "PAUSED": "Pause",
          "SYNC": "Synchro", "REVERSE": "Arrière", "LOST": "Source perdue"}
REPLACE = {"LOAD", "RECOVER", "RESTORE", "RESUME", "STANDBY"}
CUE, LEVEL = "Cue", "Niveau"
BLUE, MINT, GRID = "#8dc7ff", "#72e4c1", "#354650"
GUTTER, RIGHT, RULER, TRACK = 80, 16, 34, 92


def integer(text, low=0, high=MAX):
    value = number(text, "Entier", low, high)
    if str(value) != text:
        raise ValueError("Entier non canonique.")
    return value


def stamp(ms):
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{ms:03d}"


def milliseconds(text, signed=False):
    value = text.strip(" ")
    negative = value.startswith("-")
    if signed and value[:1] in ("+", "-"):
        value = value[1:]
    if re.fullmatch("[0-9]{1,20}", value):
        result = int(value)
    else:
        match = re.fullmatch(r"(?:([0-9]{1,14}):)?([0-5]?[0-9]):([0-5][0-9])(?:[.,]([0-9]{1,3}))?", value)
        if not match:
            raise ValueError("Saisir des millisecondes ou une heure comme 01:02:03.450.")
        result = (int(match[1] or 0)*3600+int(match[2])*60+int(match[3]))*1000
        result += int((match[4] or "").ljust(3, "0"))
    if result > MAX:
        raise ValueError("Position hors de la plage du moteur.")
    return -result if negative else result


def percent(value):
    n = (value*100000+32767)//65535
    return f"{n//1000},{n%1000:03d}".rstrip("0").rstrip(",")


def gain(text):
    raw = text.strip(" ")
    if raw.startswith("#"):
        return number(raw[1:], "Code de niveau")
    match = re.fullmatch(r"([0-9]{1,3})(?:[.,]([0-9]{1,3}))?%?", raw)
    if not match:
        raise ValueError("Niveau de 0 à 100 % avec trois décimales au plus, ou #0 à #65535.")
    value = int(match[1])*1000+int((match[2] or "").ljust(3, "0"))
    if value > 100000:
        raise ValueError("Le niveau doit rester entre 0 et 100 %.")
    return (value*65535+50000)//100000


def clamp(n, low, high):
    return min(high, max(low, n))


class Point(NamedTuple):
    at: int
    sid: int
    level: bool
    value: cues3.CueId

    @property
    def key(self):
        return self.at, self.sid, self.level

    @property
    def label(self):
        return percent(self.value)+" %" if self.level else f"Cue {self.value}"

    def operation(self, add):
        if self.level:
            return f"LEVEL {self.at} {self.sid} {self.value if add else 'OFF'}"
        return f"{'ADD' if add else 'DELETE'} {self.at} {self.sid}:{self.value}"


def parse_point(text):
    match = re.fullmatch("([0-9]{1,20})@([0-9]{1,5})([:=])([0-9.]{1,8})", text)
    if not match:
        raise ValueError("Repère illisible.")
    level = match[3] == "="
    return Point(integer(match[1]), integer(match[2], 1, 65535), level,
                 integer(match[4], 0, 65535) if level else cues3.parse_wire(match[4]))


class Query(NamedTuple):
    sid: int = 0
    start: int = 0
    offset: int = 0

    def command(self, tag):
        return f"TCVIEW {self.sid} {self.start} {self.offset} {tag}"

    def includes(self, point):
        return (not self.sid or self.sid == point.sid) and point.at >= self.start


class Snapshot(NamedTuple):
    query: Query
    total: int
    points: tuple
    revision: int
    mode: str
    position: int

    @property
    def identity(self):
        return self.query, self.total, self.points, self.revision

    @property
    def first(self):
        return self.query.start == 0 and self.query.offset == 0

    @property
    def last(self):
        return self.query.offset+len(self.points) == self.total

    def covers(self, p):
        if not self.query.includes(p):
            return False
        if self.query.offset and p.key < self.points[0].key:
            return False
        return self.last or p.key <= self.points[-1].key


def parse_view(parts, query):
    try:
        seq, start, offset, count_text, mode, pos, tokens, rev = fields(
            parts, ("seq", "from", "offset", "total", "mode", "position_ms", "points", "revision"))
        actual = Query(integer(seq, 0, 65535), integer(start), integer(offset))
        total = integer(count_text)
        if (mode not in STATES or actual != query or actual.offset % PAGE
                or actual.offset and actual.offset >= total):
            raise ValueError
        items = [] if tokens == "-" else tokens.split(",")
        if len(items) != min(PAGE, total-actual.offset):
            raise ValueError
        points = tuple(parse_point(item) for item in items)
        if (any(not query.includes(p) for p in points)
                or any(a.key >= b.key for a, b in zip(points, points[1:]))):
            raise ValueError
        return Snapshot(query, total, points, integer(rev), mode, integer(pos))
    except ValueError:
        raise ValueError("Page temporelle incomplète ou incohérente. Relire la frise.") from None


def parse_transport(parts):
    try:
        mode, pos, events = fields(parts, ("mode", "position_ms", "events"))
        if mode not in STATES:
            raise ValueError
        integer(events)
        return mode, integer(pos)
    except ValueError:
        raise ValueError("État du lecteur incomplet.") from None


class Plan(NamedTuple):
    title: str
    snapshot: Snapshot
    removed: tuple
    added: tuple
    tag: int
    line: str

    @property
    def partial(self):
        return any(not self.snapshot.covers(p) for p in self.added)

    @property
    def result(self):
        return tuple(sorted(set(self.snapshot.points).difference(self.removed).union(self.added)))

    @property
    def after(self):
        q = self.snapshot.query
        total = self.snapshot.total-len(self.removed)+sum(q.includes(p) for p in self.added)
        return q._replace(offset=min(q.offset, max(0, total-1)//PAGE*PAGE))


def make_plan(snapshot, removed, added, title, tag):
    """Détecter aussi une collision qui impliquerait un point inchangé du lot."""
    if snapshot is None or snapshot.revision == MAX:
        raise ValueError("Relire une révision valide avant l’édition.")
    old, new = tuple(removed), tuple(added)
    if len(old) != len(set(old)) or not set(old).issubset(snapshot.points):
        raise ValueError("La sélection ne correspond plus à cette page.")
    for p in new:
        if not 0 <= p.at <= MAX:
            raise ValueError("Le déplacement dépasserait une extrémité du temps.")
        valid = (type(p.value) is int and 0 <= p.value <= 65535) if p.level else cues3.valid(p.value)
        if (type(p.at) is not int or type(p.sid) is not int or type(p.level) is not bool
                or not 1 <= p.sid <= 65535 or not valid):
            raise ValueError("Identifiant ou valeur de point incorrecte.")
    occupied = {p.key for p in set(snapshot.points).difference(old)}
    for p in new:
        if p.key in occupied:
            what = "un niveau" if p.level else "une cue"
            raise ValueError(f"Collision à {stamp(p.at)}. La piste {p.sid} a déjà {what} à cet instant.")
        occupied.add(p.key)
    out = tuple(sorted(set(old).difference(new)))
    into = tuple(sorted(set(new).difference(old)))
    if not out and not into:
        raise ValueError("Aucun point ne changerait.")
    if len(out)+len(into) > 128:
        raise ValueError("Ce lot dépasse 128 opérations. Réduire la sélection.")
    operations = [p.operation(False) for p in out]+[p.operation(True) for p in into]
    line = f"TCEDIT {snapshot.revision} {tag} "+" ; ".join(operations)
    if len(line.encode("ascii")) >= 4000:
        raise ValueError("Ce lot atteint 4 000 octets. Réduire la sélection.")
    return Plan(title, snapshot, out, into, tag, line)


def shifted(points, delta):
    return tuple(p._replace(at=p.at+delta) for p in points)


def quantized(points, interval):
    if not interval:
        raise ValueError("Le pas de quantification doit être positif.")
    return tuple(p._replace(at=((p.at+interval//2)//interval)*interval) for p in points)


def interpolate(a, b, at):
    """Arrondi sur la somme pondérée, comme le moteur, même en descente."""
    duration = b.at-a.at
    return (a.value*(b.at-at)+b.value*(at-a.at)+duration//2)//duration


class Window(NamedTuple):
    left: int = 0
    span: int = 10000

    @property
    def right(self):
        return self.left+self.span

    def pan(self, shift):
        return Window(clamp(self.left+shift, 0, MAX-self.span), self.span)

    def zoom(self, focus, shrink):
        focus = clamp(focus, self.left, self.right)
        span = max(10, self.span//2) if shrink else min(MAX, self.span*2)
        left = focus-((focus-self.left)*span+self.span//2)//self.span
        return Window(clamp(left, 0, MAX-span), span)

    def x(self, at, width):
        return GUTTER+((at-self.left)*width+self.span//2)//self.span

    def at(self, x, width):
        pixel = clamp(x-GUTTER, 0, width)
        return self.left+(pixel*self.span+width//2)//width


def frame(points, start=0):
    if not points:
        return Window(min(start, MAX-10000), 10000)
    first, last = min(p.at for p in points), max(p.at for p in points)
    padding = max((last-first)//12, 500)
    span = min(MAX, max(2000, last-first+2*padding))
    return Window(clamp(first-padding, 0, MAX-span), span)


def segments(points, view, first, last):
    """Ne jamais inventer un voisin situé sur une autre page."""
    if not points:
        return
    if first and view.left < points[0].at:
        yield view.left, 65535, min(view.right, points[0].at), 65535, True
    for a, b in zip(points, points[1:]):
        lo, hi = max(a.at, view.left), min(b.at, view.right)
        if lo < hi:
            yield lo, interpolate(a, b, lo), hi, interpolate(a, b, hi), False
    if last and view.right > points[-1].at:
        p = points[-1]
        yield max(view.left, p.at), p.value, view.right, p.value, True


class Request(NamedTuple):
    purpose: str
    tag: int
    query: Query
    deadline: float
    plan: Plan | None = None


class FollowRequest(NamedTuple):
    tag: str
    sent: float
    snapshot: Snapshot


class Gesture(NamedTuple):
    point: Point | None
    x: int
    y: int
    view: Window
    track: int
    moving: tuple


def bar(parent, side="top"):
    item = tk.Frame(parent, bg=parent["bg"])
    item.pack(side=side, fill="x", pady=2)
    return item


def label(parent, text="", fg=DIM, size=13, **kwargs):
    item = tk.Label(parent, text=text, fg=fg, bg=parent["bg"], anchor="w",
                    font=("Helvetica", -size, "bold"), **kwargs)
    item.pack(side="left", padx=(0, 6))
    return item


def button(parent, caption, fn, side="left"):
    item = ttk.Button(parent, text=caption, command=fn, width=0, style="Frise.TButton")
    item.pack(side=side, padx=(0, 4), ipady=5)
    return item


def entry(parent, var, width):
    item = ttk.Entry(parent, textvariable=var, width=width, font=("Helvetica", -14))
    item.pack(side="left", padx=(0, 7), ipady=4)
    return item


class Timeline:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=8)
        self.win.title("GrandFA   /   Frise du timecode")
        self.win.geometry(f"{max(956, min(1250, self.win.winfo_screenwidth()-42))}x"
                          f"{max(600, min(784, self.win.winfo_screenheight()-92))}")
        self.win.minsize(956, 600)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Unmap>", self.hidden, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.closed = self.syncing = self.dirty = False
        self.timer = self.process = self.pending = self.snapshot = self.preview = self.drag = None
        self.reload_at = self.listening = self.high = None
        self.recent = deque(maxlen=64)
        self.follow_tags = getattr(desk, "timeline_tags", deque(maxlen=64))
        self.clock = self.last_clock = None
        self.badges = ()
        self.tracks_since = 0.
        self.notice = None
        self.selected = set()
        self.rows = {}
        self.hits = []
        self.tracks = []
        self.trial = ()
        self.top = self.next_poll = self.expires = 0
        self.view = Window()
        self.mode = self.position = None
        self.query = Query()
        self.follow = tk.BooleanVar(self.win)
        self.extend = tk.BooleanVar(self.win)
        self.filter = tk.StringVar(self.win, "0")
        self.start = tk.StringVar(self.win, stamp(0))
        self.at = tk.StringVar(self.win, stamp(0))
        self.sid = tk.StringVar(self.win, "1")
        self.kind = tk.StringVar(self.win, CUE)
        self.cue = tk.StringVar(self.win, "1")
        self.level = tk.StringVar(self.win, "100")
        self.delta = tk.StringVar(self.win, "+100")
        self.interval = tk.StringVar(self.win, "100")
        self.layout()
        for var in (self.at, self.sid, self.kind, self.cue, self.level, self.delta,
                    self.interval, self.filter, self.start):
            watch_write(self.win, var, self.changed)
        self.controls()
        self.tick()

    def layout(self):
        style = ttk.Style(self.win)
        style.configure("Frise.TButton", font=("Helvetica", -14), padding=(7, 4))
        style.configure("Frise.Treeview", font=("Helvetica", -13), rowheight=32)
        style.configure("Frise.Treeview.Heading", font=("Helvetica", -13, "bold"))
        header = bar(self.win)
        label(header, "Frise", INK, 18)
        # Le bouton ne doit pas glisser quand les horodatages changent de largeur.
        self.follow_button = self.toggle(header, "Suivre", self.follow, self.follow_changed)
        times = tk.Frame(header, bg=BG)
        times.pack(side="left")
        self.time_label = label(times, "––:––:––.–––", LIVE, 16)
        self.time_label.pack_configure(side="top", anchor="w")
        self.raw = label(times, "", DIM, 12)
        self.raw.pack_configure(side="top", anchor="w")
        reference = tk.Frame(header, bg=BG)
        reference.pack(side="left")
        self.state = label(reference, "Hors ligne", GOLD, 14)
        self.state.pack_configure(side="top", anchor="w")
        self.source = label(reference, "", BLUE, 12)
        self.source.pack_configure(side="top", anchor="w")
        self.fit_button = button(header, "Cadrer", self.fit, "right")
        self.forward = button(header, "Après", lambda: self.pan(1), "right")
        self.back = button(header, "Avant", lambda: self.pan(-1), "right")
        self.plus = button(header, "+", lambda: self.zoom(True), "right")
        self.minus = button(header, "−", lambda: self.zoom(False), "right")

        row = bar(self.win)
        label(row, "Piste · 0 toutes")
        filter_field = entry(row, self.filter, 5)
        label(row, "Depuis")
        start_field = entry(row, self.start, 15)
        self.read_button = button(row, "Lire", self.refresh)
        for widget in (filter_field, start_field):
            widget.bind("<Return>", lambda _: self.refresh())
        self.filters = (filter_field, start_field)
        self.next_button = button(row, "Suite", lambda: self.page(1), "right")
        self.previous_button = button(row, "Retour", lambda: self.page(-1), "right")
        self.page_label = label(row, "Aucun relevé")

        footer = tk.Frame(self.win, bg=BG)
        footer.pack(side="bottom", fill="x")
        self.summary = label(bar(footer), "Cliquer pour placer le curseur. Glisser un point pour le déplacer.", BLUE)
        edit = bar(footer)
        label(edit, "Instant")
        time_field = entry(edit, self.at, 15)
        self.head_button = button(edit, "Tête", self.use_head)
        label(edit, "Piste")
        sid_field = entry(edit, self.sid, 5)
        self.combo = ttk.Combobox(edit, width=7, font=("Helvetica", -14), state="readonly",
                                 values=(CUE, LEVEL), textvariable=self.kind)
        self.combo.pack(side="left", ipady=3, padx=(0, 5))
        self.value_label = label(edit, "Nº")
        self.value = entry(edit, self.cue, 9)
        self.change_button = button(edit, "Modifier…", self.replace, "right")
        self.add_button = button(edit, "Ajouter…", self.add, "right")

        group = bar(footer)
        self.count = label(group, "0 choisi", INK)
        label(group, "Écart")
        delta = entry(group, self.delta, 12)
        self.shift_button = button(group, "Décaler…", self.shift)
        label(group, "Pas")
        interval = entry(group, self.interval, 8)
        self.grid_button = button(group, "Quantifier…", self.quantize)
        self.delete_button = button(group, "Retirer…", self.delete, "right")
        self.align_button = button(group, "Au curseur…", self.align, "right")
        self.form = (time_field, sid_field, self.value, delta, interval)
        bottom = bar(footer)
        self.apply_button = button(bottom, "Appliquer le lot", self.confirm, "right")
        self.cancel_button = button(bottom, "Annuler", self.cancel, "right")
        self.info = tk.Label(bottom, bg=BG, fg=DIM, height=3, anchor="w", justify="left",
                             font=("Helvetica", -14, "bold"), wraplength=645)
        self.info.pack(fill="x", expand=True)

        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=(6, 3))
        side = tk.Frame(body, bg=PANEL, padx=6, pady=4)
        side.pack(side="right", fill="y", padx=(7, 0))
        head = bar(side)
        self.more = self.toggle(head, "+ Groupe", self.extend)
        self.none = button(head, "Aucun", lambda: self.select(set()), "right")
        self.all = button(head, "Tous", self.select_page, "right")
        cols = ("track", "at", "event")
        self.table = ttk.Treeview(side, show="headings", columns=cols, height=5,
                                  selectmode="extended", style="Frise.Treeview")
        for ident, caption, width in zip(cols, ("Piste", "Instant", "Repère"), (60, 112, 103)):
            self.table.column(ident, width=width, minwidth=width, stretch=True, anchor="center")
            self.table.heading(ident, text=caption)
        for tag, color in (("add", "#13624d"), ("remove", "#843e43")):
            self.table.tag_configure(tag, foreground="white", background=color)
        scroll = ttk.Scrollbar(side, orient="vertical", command=self.table.yview)
        slide = ttk.Scrollbar(side, orient="horizontal", command=self.table.xview)
        slide.pack(side="bottom", fill="x")
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set, xscrollcommand=slide.set)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.tree_change)
        self.table.bind("<Button-1>", self.tree_press)
        self.scroll = ttk.Scrollbar(body, orient="vertical", command=self.scroll_tracks)
        self.scroll.pack(side="right", fill="y")
        self.canvas = tk.Canvas(body, bg=FIELD, width=380, height=180, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        for event, handler in (("<Configure>", self.resized), ("<ButtonPress-1>", self.press),
                               ("<B1-Motion>", self.motion), ("<ButtonRelease-1>", self.release),
                               ("<MouseWheel>", self.wheel), ("<Button-4>", self.wheel), ("<Button-5>", self.wheel)):
            self.canvas.bind(event, handler)

    def toggle(self, parent, text, var, fn=None):
        item = tk.Checkbutton(parent, text=text, variable=var, command=fn, indicatoron=False,
                              font=("Helvetica", -14, "bold"), bg=PANEL, fg=INK, selectcolor="#1c625c",
                              activeforeground=INK, activebackground="#304859", padx=8, pady=5)
        item.pack(side="left", padx=(0, 4), ipady=4)
        return item

    def say(self, text, color=DIM):
        self.info.configure(text=text, fg=color)

    def connected(self):
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def available(self):
        return (self.connected() and self.snapshot is not None and not self.dirty
                and not self.pending and not self.preview)

    def controls(self):
        snap = self.snapshot
        online = self.connected()
        idle = online and not self.pending and not self.preview
        available = idle and snap is not None and not self.dirty
        size = len(self.selected)
        self.count.configure(text=f"{size} choisi"+("s" if size > 1 else ""))
        enable(self.read_button, idle)
        enable(self.follow_button, online and snap)
        enable(self.previous_button, available and snap.query.offset)
        enable(self.next_button, available and not snap.last)
        for widget in self.filters:
            enable(widget, idle)
        for widget in self.form:
            enable(widget, available)
        self.combo.configure(state="readonly" if available else "disabled")
        for item in (self.all, self.more, self.none, self.add_button):
            enable(item, available)
        enable(self.head_button, available and self.position is not None)
        enable(self.change_button, available and size == 1)
        for widget in (self.align_button, self.shift_button, self.grid_button, self.delete_button):
            enable(widget, available and size)
        enable(self.apply_button, online and self.preview and not self.pending)
        enable(self.cancel_button, self.preview and not (self.pending and self.pending.purpose == "WRITE"))
        self.table.configure(selectmode="extended" if available else "none")

    def changed(self, name="", *_):
        if self.syncing:
            return
        if self.preview:
            self.cancel()
        if self.snapshot and name in (str(self.filter), str(self.start)):
            try:
                self.dirty = (self.filter.get().strip(" ") != str(self.query.sid)
                              or milliseconds(self.start.get()) != self.query.start)
            except ValueError:
                self.dirty = True
            if self.dirty:
                self.say("Filtre modifié. Cliquer sur Lire avant d’éditer les points de la nouvelle page.", GOLD)
            else:
                self.say("Filtre identique à la page affichée.")
            self.controls()
        level = self.kind.get() == LEVEL
        variable = self.level if level else self.cue
        if str(self.value["textvariable"]) != str(variable):
            self.value.configure(textvariable=variable)
        self.value_label.configure(text="%" if level else "Nº")
        self.draw_cursor()

    def cursor(self):
        try:
            return milliseconds(self.at.get())
        except ValueError:
            return None

    def use_head(self):
        if self.available() and self.position is not None:
            self.at.set(stamp(self.position))
            self.reveal(self.position)
            self.say("Position de la dernière lecture copiée au curseur. Le transport reste inchangé.")

    def render_table(self):
        self.rows.clear()
        self.table.delete(*self.table.get_children())
        if self.preview:
            values = [(p, "remove") for p in self.preview.removed]+[(p, "add") for p in self.preview.added]
            values.sort(key=lambda item: item[0].key)
        else:
            values = [(p, "") for p in self.snapshot.points] if self.snapshot else []
        for index, (p, tag) in enumerate(values):
            prefix = {"remove": "− ", "add": "+ ", "": ""}[tag]
            iid = str(index)
            self.rows[iid] = p
            self.table.insert("", "end", iid=iid, values=(p.sid, stamp(p.at), prefix+p.label),
                              tags=(tag,) if tag else ())
        self.table.column("at", width=188 if any(p.at >= 360_000_000 for p, _ in values) else 112)
        self.table.heading("event", text="− / +  Essai" if self.preview else "Repère")
        self.sync_tree()

    def sync_tree(self):
        ids = [] if self.preview else [key for key, p in self.rows.items() if p in self.selected]
        if set(self.table.selection()) != set(ids):
            self.table.selection_set(ids)
        if ids:
            self.table.see(ids[0])

    def tree_press(self, event):
        row = self.table.identify_row(event.y)
        if self.preview and not self.pending and row in self.rows:
            p = self.rows[row]
            action = "Ajout" if p in self.preview.added else "Retrait"
            self.summary.configure(text=f"Aperçu   /   {action}    ·    Piste {p.sid}    ·    {stamp(p.at)}"
                                   f"    ·    {p.label}"+(f"    ·    code {p.value}" if p.level else ""))
            self.reveal(p.at, p.sid)
            self.table.selection_set(row)
            return "break"
        if not self.available():
            return "break"
        if self.extend.get() and row in self.rows:
            self.select(self.selected ^ {self.rows[row]}, reveal=True)
            return "break"

    def tree_change(self, _event=None):
        if self.available():
            found = {self.rows[i] for i in self.table.selection() if i in self.rows}
            if found != self.selected:
                self.select(found, reveal=True, from_tree=True)

    def select(self, points, reveal=False, from_tree=False):
        if not self.available():
            return
        self.selected = set(points).intersection(self.snapshot.points)
        if not from_tree:
            self.sync_tree()
        if self.selected:
            p = min(self.selected)
            if len(self.selected) == 1:
                self.syncing = True
                self.sid.set(str(p.sid))
                self.at.set(stamp(p.at))
                self.kind.set(LEVEL if p.level else CUE)
                if p.level:
                    self.level.set(percent(p.value))
                else:
                    self.cue.set(str(p.value))
                self.syncing = False
                self.changed()
                self.summary.configure(text=f"Piste {p.sid}    ·    {stamp(p.at)}    ·    {p.label}"
                                       +(f"    ·    code {p.value}" if p.level else ""))
            else:
                self.summary.configure(text=f"{len(self.selected)} points    ·    {stamp(p.at)} à "
                                       f"{stamp(max(self.selected).at)}    ·    Glisser pour déplacer ensemble")
            if reveal:
                self.reveal(p.at, p.sid)
        else:
            self.summary.configure(text="Bleu · curseur   /   Rose · lecteur   /   Ambre · cues   /   Vert · niveaux")
        self.controls()
        self.draw()

    def select_page(self):
        if self.available():
            self.select(set(self.snapshot.points))

    # Seules les pistes visibles sont dessinées. Le temps reste entier jusqu'au pixel.
    def dimensions(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 2:
            w, h = self.canvas.winfo_reqwidth(), self.canvas.winfo_reqheight()
        return max(w-GUTTER-RIGHT, 60), max(h, TRACK+RULER)

    def capacity(self):
        return max(1, (self.dimensions()[1]-RULER)//TRACK)

    def resized(self, _event):
        self.drag = None
        self.trial = ()
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete("all")
        self.badges = ()
        w, h = self.dimensions()
        end = w+GUTTER
        self.hits.clear()
        snap = self.snapshot
        if not snap:
            c.create_text((end+RIGHT)//2, h//2, fill=DIM, font=("Helvetica", -15),
                          text="Relire les pistes" if self.connected() else "Moteur déconnecté")
            self.scroll.set(0, 1)
            return
        view = self.view
        proposed = self.preview.added if self.preview else self.trial
        removed = self.preview.removed if self.preview else self.drag.moving if self.drag and self.trial else ()
        rows, tests = {}, {}
        for p in snap.points:
            rows.setdefault(p.sid, []).append(p)
        for p in proposed:
            tests.setdefault(p.sid, []).append(p)
        self.tracks = sorted(set(rows) | set(tests)) or [snap.query.sid or 1]
        count = self.capacity()
        self.top = clamp(self.top, 0, max(0, len(self.tracks)-count))
        self.scroll.set(self.top/len(self.tracks), min(1, (self.top+count)/len(self.tracks)))
        # Repères réguliers selon la largeur réelle et le nombre de chiffres.
        minimum = max(1, (view.span*max(108, len(stamp(view.right))*7)+w-1)//w)
        base = 10**(len(str(minimum))-1)
        tick = next(n*base for n in (1, 2, 5, 10) if n*base >= minimum)
        c.create_rectangle(0, 0, end+RIGHT, RULER, fill=PANEL, outline="")
        c.create_text(10, RULER//2, anchor="w", fill=DIM, text="Piste", font=("Helvetica", -13, "bold"))
        marks = []
        for ms in range(((view.left+tick-1)//tick)*tick, view.right+1, tick):
            x = view.x(ms, w)
            if x > end-20 and marks:
                continue
            marks.append(x)
            c.create_line(x, RULER-6, x, RULER, fill=DIM)
            text = stamp(ms)
            if ms % 1000 == 0 and tick >= 1000:
                text = text[:-4]
            anchor = "w" if x < GUTTER+46 else "e" if x > end-52 else "center"
            c.create_text(x, 14, anchor=anchor, text=text, fill=INK, font=("Helvetica", -12, "bold"))
        c.create_line(0, RULER, end, RULER, fill=GRID)
        for i, sid in enumerate(self.tracks[self.top:self.top+count]):
            y = RULER+i*TRACK
            all_points = rows.get(sid, [])
            selected = any(p in self.selected for p in all_points)
            c.create_rectangle(0, y+1, GUTTER-9, y+TRACK, outline="", fill="#234452" if selected else PANEL)
            c.create_text(8, y+20, anchor="w", text=str(sid), fill=BLUE if selected else INK,
                          font=("Helvetica", -16, "bold"))
            for val, dy in (("100 %", 43), ("0 %", 81)):
                c.create_text(8, y+dy, anchor="w", text=val, font=("Helvetica", -11), fill=DIM)
                c.create_line(GUTTER, y+dy, end, y+dy, fill="#293842")
            c.create_line(0, y+TRACK, end+RIGHT, y+TRACK, fill=GRID)
            for x in marks:
                c.create_line(x, y+1, x, y+TRACK, fill="#27373f")
            levels = [p for p in all_points if p.level]
            self.draw_curve(levels, y, w, MINT)
            if self.preview:
                future = [p for p in self.preview.result if p.level and p.sid == sid and snap.covers(p)]
                if levels != future:
                    self.draw_curve(future, y, w, BLUE, trial=True)
            previous_x = end+100
            for p in reversed(all_points):
                if not view.left <= p.at <= view.right:
                    continue
                x = view.x(p.at, w)
                if p.level:
                    y0 = y+81-(p.value*38+32767)//65535
                    r = 8 if p in self.selected else 6
                    c.create_oval(x-r, y0-r, x+r, y0+r, fill=MINT,
                                  outline=INK if p in self.selected else FIELD, width=2, tags="level")
                else:
                    y0 = y+20
                    c.create_line(x, y+3, x, y+36, fill=GOLD, width=3, tags="cue")
                    c.create_polygon(x-7, y+5, x+7, y+5, x, y+13, fill=GOLD,
                                     outline=INK if p in self.selected else GOLD, tags="cue")
                    if previous_x-x >= len(str(p.value))*8+16 and x+len(str(p.value))*8+12 < end:
                        c.create_text(x+5, y0, text=str(p.value), fill=GOLD, font=("Helvetica", -13, "bold"),
                                      anchor="w", tags="cue")
                    previous_x = x
                if p in self.selected:
                    c.create_rectangle(x-10, y0-10, x+10, y0+10, outline=BLUE, width=2, tags="chosen")
                if p in removed:
                    for sign in (-1, 1):
                        c.create_line(x-10, y0+10*sign, x+10, y0-10*sign, fill=ERROR, width=3, tags="remove")
                self.hits.append((x, y0, p))
            for p in tests.get(sid, ()):
                if view.left <= p.at <= view.right:
                    x = view.x(p.at, w)
                    y0 = y+81-(p.value*38+32767)//65535 if p.level else y+20
                    c.create_polygon(x-9, y0, x, y0-9, x+9, y0, x, y0+9, fill=BLUE,
                                     outline=INK, width=2, tags="trial")
        if not snap.points and not proposed:
            c.create_text(GUTTER+14, RULER+21, text="Piste vide   ·   Placer le premier point", fill=DIM,
                          font=("Helvetica", -14), anchor="w")
        self.draw_cursor()

    def draw_curve(self, points, y, width, color, trial=False):
        snap = self.snapshot
        for a, av, b, bv, hold in segments(points, self.view, snap.first, snap.last):
            x1, x2 = self.view.x(a, width), self.view.x(b, width)
            self.canvas.create_line(x1, y+81-(av*38+32767)//65535, x2, y+81-(bv*38+32767)//65535,
                                    width=2, fill=color, dash=(4, 3) if hold or trial else (),
                                    tags="trycurve" if trial else "curve")

    def visible_playbacks(self):
        """Prolonger le bandeau. Une cue suivie peut différer de celle du repère."""
        panel = getattr(self.desk, "readout", None)
        if not panel or not self.clock or not self.follow.get() or not self.snapshot or not self.connected():
            return ()
        feed, now = panel.feed, time.monotonic()
        if (not feed.view or feed.process is not self.process or feed.obsolete or feed.refreshing
                or feed.updated < self.tracks_since or not 0 <= now-feed.updated < TRACK_TTL
                or feed.view.revision != self.snapshot.revision or feed.pair != panel.pair()):
            return ()
        tracks = {t.sid: t for t in feed.view.tracks if t.state != "EMPTY"}
        return tuple((i, tracks[sid].state, tracks[sid].cue)
                     for i, sid in enumerate(self.tracks[self.top:self.top+self.capacity()]) if sid in tracks)

    def draw_playbacks(self):
        badges = self.visible_playbacks()
        if self.badges == badges:
            return
        self.canvas.delete("playback")
        self.badges = badges
        for i, state, cue in badges:
            caption, color = (("Arrêt", DIM) if not cue else
                              (f"Gel {cue}", GOLD) if state == "HELD" else (f"Cue {cue}", LIVE))
            self.canvas.create_text(6, RULER+i*TRACK+62, anchor="w", text=caption, fill=color,
                                    font=("Helvetica", -11, "bold"), tags="playback")

    def draw_cursor(self):
        self.draw_playbacks()
        c = self.canvas
        c.delete("cursor", "head")
        if not self.snapshot:
            return
        width, height = self.dimensions()
        for ms, name, color in ((self.cursor(), "cursor", BLUE), (self.position, "head", ERROR)):
            if ms is not None and self.view.left <= ms <= self.view.right:
                x = self.view.x(ms, width)
                if name == "head":
                    c.create_polygon(x-5, RULER-10, x+5, RULER-10, x, RULER, fill=color, tags=name)
                    c.create_line(x, RULER, x, height, width=2, fill=color, tags=name)
                else:
                    c.create_line(x, RULER, x, height, width=2, fill=color, dash=(3, 5), tags=name)

    def reveal(self, at, sid=None):
        if not self.view.left <= at <= self.view.right:
            self.view = self.view.pan(at-self.view.left-self.view.span//3)
        if sid in self.tracks:
            i = self.tracks.index(sid)
            if not self.top <= i < self.top+self.capacity():
                self.top = i
        self.draw()

    def fit(self):
        if self.snapshot:
            self.stop_follow()
            self.view = frame(self.preview.result if self.preview else self.snapshot.points, self.query.start)
            self.draw()

    def zoom(self, shrink, focus=None):
        if self.snapshot:
            self.stop_follow()
            if focus is None:
                focus = self.cursor()
                if focus is None or not self.view.left <= focus <= self.view.right:
                    focus = self.view.left+self.view.span//2
            self.view = self.view.zoom(focus, shrink)
            self.draw()

    def pan(self, direction):
        self.stop_follow()
        self.view = self.view.pan(direction*self.view.span//2)
        self.draw()

    def scroll_tracks(self, op, amount, unit=None):
        if op == "moveto":
            self.top = round(float(amount)*len(self.tracks))
        else:
            self.top += int(amount)*(self.capacity() if unit == "pages" else 1)
        self.draw()

    def wheel(self, event):
        if not self.snapshot or self.drag:
            return "break"
        forward = event.num == 4 or event.delta > 0
        if event.state & 4:
            self.zoom(forward, self.view.at(event.x, self.dimensions()[0]))
        elif event.state & 1:
            self.pan(-1 if forward else 1)
        else:
            self.scroll_tracks("scroll", -1 if forward else 1)
        return "break"

    def hit(self, x, y):
        choices = [((xx-x)**2+(yy-y)**2, p) for xx, yy, p in self.hits
                   if abs(xx-x) <= 15 and abs(yy-y) <= 16]
        return min(choices)[1] if choices else None

    def press(self, event):
        if not self.snapshot or self.pending:
            return
        index = self.top+(event.y-RULER)//TRACK
        sid = self.tracks[index] if RULER <= event.y and 0 <= index < len(self.tracks) else 0
        extra = self.extend.get() or bool(event.state & 5)
        if event.x < GUTTER-7:
            if sid and self.available():
                track = {p for p in self.snapshot.points if p.sid == sid}
                self.select(self.selected ^ track if extra else track)
            return
        point = self.hit(event.x, event.y) if self.available() else None
        if point:
            if extra:
                self.select(self.selected ^ {point})
                return
            if point not in self.selected:
                self.select({point})
        self.drag = Gesture(point, event.x, event.y, self.view, sid, tuple(sorted(self.selected)) if point else ())

    def motion(self, event):
        drag = self.drag
        if not drag:
            return
        dx, dy = event.x-drag.x, event.y-drag.y
        width = self.dimensions()[0]
        offset = (abs(dx)*drag.view.span+width//2)//width
        if dx < 0:
            offset = -offset
        if drag.point is None:
            if abs(dx) > 4 or self.view != drag.view:
                self.stop_follow()
                self.view = drag.view.pan(-offset)
                self.draw()
            return
        self.trial = ()
        if abs(dx) > 4 or abs(dy) > 4:
            if abs(dx) <= 4:
                offset = 0
            points = shifted(drag.moving, offset)
            if drag.point.level and len(points) == 1 and abs(dy) > 4:
                value = clamp(drag.point.value-(dy*65535+19)//38, 0, 65535)
                points = (points[0]._replace(value=value),)
            self.trial = points
            if any(p.at < 0 or p.at > MAX for p in points):
                self.say("Position hors limites. Revenir dans la frise.", ERROR)
            else:
                self.say(f"Essai local   ·   {len(points)} point(s)   ·   écart {offset:+d} ms"
                         f"   ·   premier instant {stamp(points[0].at)}   ·   {points[0].label}", BLUE)
        self.draw()

    def release(self, event):
        drag = self.drag
        if not drag:
            return
        self.motion(event)
        trial, self.trial, self.drag = self.trial, (), None
        if trial:
            self.propose("Déplacement", drag.moving, trial)
            return
        if (not drag.point and self.available() and abs(event.x-drag.x) <= 4
                and abs(event.y-drag.y) <= 4):
            self.at.set(stamp(drag.view.at(event.x, self.dimensions()[0])))
            if drag.track:
                self.sid.set(str(drag.track))
            self.say("Curseur local déplacé. Ajouter un point ou déplacer la sélection au curseur.")
        self.draw()

    # L'aperçu est une transformation locale complète. Même le glisser ne
    # déclenche aucune commande d'écriture au relâchement.
    def form_point(self):
        at = milliseconds(self.at.get())
        sid = number(self.sid.get().strip(" "), "Piste", 1)
        if self.kind.get() == LEVEL:
            return Point(at, sid, True, gain(self.level.get()))
        if self.kind.get() != CUE:
            raise ValueError("Choisir Cue ou Niveau.")
        return Point(at, sid, False, cues3.parse_input(self.cue.get().strip(" ")))

    def add(self):
        self.propose("Ajout", (), lambda: (self.form_point(),))

    def replace(self):
        if len(self.selected) == 1:
            self.propose("Modification", self.selected, lambda: (self.form_point(),))

    def delete(self):
        self.propose("Retrait", self.selected, ())

    def shift(self):
        self.propose("Décalage", self.selected, lambda: shifted(self.selected, milliseconds(self.delta.get(), True)))

    def align(self):
        if self.selected:
            self.propose("Déplacement au curseur", self.selected,
                         lambda: shifted(self.selected, milliseconds(self.at.get())-min(self.selected).at))

    def quantize(self):
        self.propose("Quantification", self.selected,
                     lambda: quantized(self.selected, milliseconds(self.interval.get())))

    def propose(self, title, removed, new):
        if not self.available():
            return
        try:
            added = new() if callable(new) else new
            plan = make_plan(self.snapshot, removed, added, title, next(TAGS) & MAX)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            self.draw()
            return
        self.preview = plan
        self.expires = time.monotonic()+120
        self.drag = None
        self.summary.configure(text=f"Aperçu   /   {title}    ·    − {len(plan.removed)} retrait(s)"
                               f"    ·    + {len(plan.added)} ajout(s)    ·    révision {self.snapshot.revision}")
        self.say("Vérifier le lot. Croix rouges pour les retraits, losanges bleus pour les ajouts."
                 " Les niveaux peuvent modifier le direct."
                 +(" Des cibles sont hors page. Le moteur vérifiera les collisions." if plan.partial else ""), GOLD)
        self.controls()
        self.render_table()
        affected = plan.removed+plan.added
        if not all(self.view.left <= p.at <= self.view.right for p in affected):
            self.view = frame(affected)
        self.draw()
        point = (plan.added or plan.removed)[0]
        self.reveal(point.at, point.sid)

    def confirm(self):
        if not self.connected() or self.pending or not self.preview:
            return
        if time.monotonic() >= self.expires:
            self.cancel()
            return
        self.say("Vérification de la révision et des points avant l’application du lot.", GOLD)
        self.request("VERIFY", self.snapshot.query, self.preview)

    def cancel(self, _event=None):
        if self.closed or self.pending and self.pending.purpose == "WRITE":
            return
        if not (self.preview or self.drag):
            return
        if self.pending and self.pending.purpose == "VERIFY":
            self.pending = None
        self.trial, self.drag, self.preview = (), None, None
        self.controls()
        self.render_table()
        self.summary.configure(text="Aperçu annulé. Aucun changement dans le spectacle.")
        self.say("Les champs restent disponibles pour une correction.")
        self.draw()

    def hidden(self, event):
        if not self.closed and event.widget == self.win:
            self.cancel()
            self.stop_follow()

    def follow_changed(self):
        if not self.follow.get() or not self.connected() or not self.snapshot:
            self.stop_follow()
            return
        self.next_poll = 0.
        self.follow_button.configure(text="Suivi actif")
        self.poll_transport()

    def stop_follow(self):
        self.follow.set(False)
        self.forget_clock()
        self.follow_button.configure(text="Suivre")
        if self.mode is not None:
            self.time_label.configure(fg=GOLD if self.mode == "LOST" else DIM)

    def forget_clock(self):
        self.clock = self.listening = None
        self.raw.configure(text="Instantané" if self.position is not None else "")
        self.source.configure(text="")
        self.draw_playbacks()

    def poll_transport(self):
        now = time.monotonic()
        if not self.follow.get() or self.pending or not self.snapshot:
            return
        self.draw_playbacks()
        if self.listening:
            if not 0 <= now-self.listening.sent < 2:
                self.stop_follow()
                self.say("Position du lecteur indisponible. Suivi interrompu.", GOLD)
            return
        if now >= self.next_poll:
            tag = str(next(CLOCK_TAGS) & MAX)
            self.follow_tags.append("#"+tag)
            self.listening = FollowRequest("#"+tag, now, self.snapshot)
            self.next_poll = now+.25
            self.desk.dispatch("TC LATENCY "+tag)

    def new_passage(self, reading):
        """Après un recalage ou un repère, attendre un bandeau plus récent."""
        old = self.clock
        if not old or (old.mode, old.active, old.generation) != (reading.mode, reading.active, reading.generation):
            return True
        if reading.motion == "FORWARD" and reading.raw < old.raw:
            return True
        if reading.motion == "REVERSE" and reading.raw > old.raw:
            return True
        a, b = sorted((old.position, reading.position))
        if a == b:
            return False
        return reading.mode == "PAUSED" or any(not p.level and a < p.at <= b for p in self.snapshot.points)

    def clock_reply(self, head, message):
        if len(head) < 4 or head[3] not in self.follow_tags:
            return False
        request = self.listening
        if not request or head[3] != request.tag:
            return True
        self.listening = None
        # Compensation et frise emploient le même compteur et le même décodeur.
        if __package__:
            from .latency import FRESH, parse
        else:
            from latency import FRESH, parse
        if self.snapshot is not request.snapshot or not self.follow.get() or self.pending:
            return True
        try:
            if (head[0] != "OK" or not 0 <= time.monotonic()-request.sent < FRESH or len(message) > 640
                    or not message.isascii() or not message.isprintable()):
                raise ValueError("Suivi du transport indisponible.")
            reading = parse(message.split(" ")[4:])
            if reading.revision < request.snapshot.revision:
                raise ValueError("Retour d’une ancienne révision. Suivi interrompu.")
            if reading.revision > request.snapshot.revision:
                self.high = reading.revision
                self.invalidate("Spectacle modifié pendant le suivi. Relecture de la frise.")
                return True
            previous = self.last_clock
            if (previous and previous.revision == reading.revision and (
                    reading.generation < previous.generation or
                    reading.generation == previous.generation and reading.offsets != previous.offsets)):
                raise ValueError("Réglages de compensation incohérents. Suivi interrompu.")
            if self.new_passage(reading):
                self.tracks_since = request.sent
            self.clock = self.last_clock = reading
            name = "Sans étiquette" if reading.mode in ("LOST", "SYNC") else ""
            raw = ""
            if reading.active:
                raw = "Brut "+stamp(reading.raw)
                if reading.motion == "LOCATE":
                    name = reading.active+" · fixe"
                else:
                    arrow = "←" if reading.motion == "REVERSE" else "→"
                    name = f"{reading.active} {arrow} {reading.value(reading.active):+d} ms"
            self.raw.configure(text=raw)
            self.source.configure(text=name)
            self.transport(reading.mode, reading.position)
        except ValueError as exc:
            self.stop_follow()
            self.say(str(exc), GOLD)
        return True

    def transport(self, mode, position):
        self.mode, self.position = mode, position
        if not self.clock:
            self.raw.configure(text="Instantané")
        self.state.configure(text=STATES[mode], fg=GOLD if mode == "LOST" else INK)
        self.time_label.configure(text=stamp(position), fg=GOLD if mode == "LOST" else LIVE if self.follow.get() else DIM)
        if self.follow.get() and not self.drag and not self.preview:
            if not self.view.left <= position <= self.view.right:
                self.reveal(position)
                return
        self.draw_cursor()

    def page(self, step):
        if self.available() and step in (-1, 1):
            q = self.query._replace(offset=self.query.offset+step*PAGE)
            if 0 <= q.offset < self.snapshot.total:
                self.request("PAGE", q)

    def refresh(self):
        if not self.connected() or self.pending or self.preview:
            return
        try:
            query = Query(number(self.filter.get().strip(" "), "Filtre de piste"), milliseconds(self.start.get()))
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.request("OPEN", query)

    def request(self, purpose, query, plan=None):
        self.forget_clock()
        self.reload_at = None
        tag = next(TAGS) & MAX
        self.pending = Request(purpose, tag, query, time.monotonic()+TIMEOUT, plan)
        self.recent.append(tag)
        if purpose in ("OPEN", "PAGE"):
            self.notice = None
            self.say("Lecture des repères et des niveaux…")
        self.controls()
        self.desk.dispatch(query.command(tag))

    def write(self, request, check):
        plan = request.plan
        if (not plan or plan is not self.preview or self.snapshot is not plan.snapshot
                or check.identity != plan.snapshot.identity or time.monotonic() >= self.expires):
            raise ValueError("Les points ou la révision ont changé. Refaire l’aperçu.")
        self.pending = Request("WRITE", plan.tag, request.query, time.monotonic()+TIMEOUT, plan)
        self.recent.append(plan.tag)
        self.say("Lot transmis. Attendre la réponse du moteur.", GOLD)
        self.controls()
        self.desk.dispatch(plan.line)

    def acknowledge(self, request, parts):
        if (len(parts) != 1 or parts[0] != f"revision={request.plan.snapshot.revision+1}"):
            raise ValueError("Révision de confirmation inattendue. Vérifier l’état du spectacle.")
        self.high = request.plan.snapshot.revision+1
        self.query = request.plan.after
        self.notice = ("Lot appliqué. La page a été relue depuis le moteur.", LIVE)
        self.clear()
        self.request("AFTER", self.query, request.plan)

    def accept(self, request, snap):
        if self.high is not None and snap.revision < self.high:
            raise ValueError("Lecture d’une ancienne révision. Actualiser la frise.")
        self.high = snap.revision
        if request.purpose == "VERIFY":
            self.write(request, snap)
            return
        if (request.purpose == "PAGE" and self.snapshot and
                (snap.revision != self.snapshot.revision or snap.total != self.snapshot.total)):
            raise ValueError("La liste a changé entre les deux pages. Relire la frise.")
        self.pending = None
        self.snapshot, self.query = snap, snap.query
        self.dirty = False
        self.selected.clear()
        self.preview = self.drag = None
        self.trial = ()
        self.syncing = True
        self.filter.set(str(self.query.sid))
        self.start.set(stamp(self.query.start))
        self.syncing = False
        if request.purpose in ("OPEN", "PAGE") or not snap.points:
            self.view = frame(snap.points, self.query.start)
            self.top = 0
            if self.query.sid:
                self.sid.set(str(self.query.sid))
        first = self.query.offset+1 if snap.total else 0
        count = len(snap.points)
        self.page_label.configure(text=(f"{first}–{self.query.offset+count} sur {snap.total}" if snap.total
                                        else "Aucun point"))
        self.transport(snap.mode, snap.position)
        self.render_table()
        self.controls()
        self.draw()
        if request.purpose == "AFTER" and request.plan:
            chosen = set(request.plan.added).intersection(snap.points)
            self.select(chosen, reveal=True)
            if len(chosen) < len(request.plan.added):
                self.notice = ("Lot appliqué. Au moins une cible se trouve hors de la page relue.", GOLD)
        else:
            self.summary.configure(text="Bleu · curseur   /   Rose · lecteur   /   Ambre · cues   /   Vert · niveaux")
        if self.notice:
            self.say(*self.notice)
            self.notice = None
        else:
            bounded = " Courbes limitées aux voisins connus sur cette page." if not (snap.first and snap.last) else ""
            self.say("Cliquer pour placer le curseur. Glisser un point ou le fond. Les instants acceptent"
                     " les ms ou hh:mm:ss.mmm."+bounded)

    def clear(self):
        self.reset_transport()
        self.forget_clock()
        self.pending = self.preview = self.drag = self.snapshot = None
        self.trial = ()
        self.selected.clear()
        self.rows.clear()
        self.tracks.clear()
        self.table.delete(*self.table.get_children())
        self.page_label.configure(text="À relire")
        self.summary.configure(text="Aucune sélection")
        self.controls()
        self.draw()

    def invalidate(self, reason, replace=False):
        if self.pending and self.pending.purpose == "WRITE" and not replace:
            return
        if not replace and self.reload_at is not None:
            self.reload_at = time.monotonic()+.18
            return
        if replace:
            self.high = self.last_clock = None
            self.stop_follow()
            self.query = Query()
        self.notice = (reason, GOLD)
        self.clear()
        self.say(reason, GOLD)
        self.reload_at = time.monotonic()+.18

    def reset_transport(self):
        self.mode = self.position = None
        self.time_label.configure(text="––:––:––.–––", fg=DIM)
        self.state.configure(text="À relire" if self.connected() else "Hors ligne", fg=GOLD)

    def fail(self, message):
        purpose = self.pending and self.pending.purpose
        if purpose == "WRITE":
            message += " Aucun renvoi. Vérifier la page relue."
        self.clear()
        self.notice = (message, ERROR)
        self.say(*self.notice)
        if purpose in ("WRITE", "VERIFY", "PAGE"):
            self.reload_at = time.monotonic()+.2
            self.query = self.query._replace(offset=0)
        else:
            self.stop_follow()
            self.reload_at = None

    def external(self, head, message):
        verb = head[1]
        if head[0] == "ERR":
            if "commande appliquée" in message and self.snapshot:
                self.invalidate("Modification appliquée ailleurs. Vérifier la sauvegarde automatique.")
            return
        if verb in REPLACE:
            self.invalidate("Spectacle remplacé. Aperçu et sélection retirés.", True)
            return
        revision = re.search(r"\brevision=([0-9]{1,20})\b", message) if verb.startswith("page=") else None
        outdated = revision and self.high is not None and self.high < int(revision[1]) <= MAX
        if outdated:
            self.high = int(revision[1])
        if (outdated or edited(head)) and (self.snapshot or self.reload_at is not None):
            self.invalidate("Spectacle modifié ailleurs. Nouvelle lecture sans appliquer d’aperçu.")

    def receive(self, message):
        head = message.split(" ", 4)
        if len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        kind, verb = head[:2]
        own = verb in ("TCVIEW", "TCEDIT")
        if not self.connected():
            return own
        if not own:
            if head[1:3] == ["TC", "LATENCY"]:
                return self.clock_reply(head, message)
            self.external(head, message)
            return False
        req = self.pending
        try:
            if len(head) < 3 or not re.fullmatch("#[0-9]{1,20}", head[2]):
                raise ValueError("Identifiant de réponse absent.")
            tag = integer(head[2][1:])
            if not req or tag != req.tag:
                if verb == "TCEDIT" and kind == "OK" and tag not in self.recent:
                    self.invalidate("Frise modifiée dans une autre vue. Actualisation en cours.")
                return True
            if ((req.purpose == "WRITE") != (verb == "TCEDIT") or len(message) > 16384
                    or time.monotonic() >= req.deadline):
                raise ValueError("Réponse temporelle incohérente ou périmée.")
            if kind == "ERR":
                if "commande appliquée" in message:
                    raise ValueError("Lot appliqué. La sauvegarde automatique a échoué.")
                raise ValueError("Refus du moteur. "+visible(" ".join(head[3:]))[:122])
            if not message.isascii() or not message.isprintable():
                raise ValueError("Réponse temporelle illisible.")
            if req.purpose == "WRITE":
                self.acknowledge(req, message.split()[3:])
            else:
                self.accept(req, parse_view(message.split()[3:], req.query))
        except ValueError as exc:
            self.fail(str(exc))
        return True

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        proc = self.desk.proc
        if getattr(self.desk, "lost", False) or proc is not None and proc.poll() is not None:
            proc = None
        now = time.monotonic()
        if proc is not self.process:
            self.process, self.high, self.notice, self.reload_at = proc, None, None, None
            self.last_clock = None
            self.stop_follow()
            self.clear()
            self.query = Query()
            if proc:
                self.request("OPEN", self.query)
            else:
                self.say("Moteur déconnecté. Les confirmations et le suivi sont annulés.", ERROR)
        elif proc:
            if self.pending and now >= self.pending.deadline:
                self.fail("Délai de réponse dépassé. L’état du spectacle est à vérifier.")
            elif self.reload_at is not None and now >= self.reload_at:
                self.request("RELOAD", self.query)
            elif self.preview and now >= self.expires:
                self.cancel()
            else:
                self.poll_transport()
        if not self.closed:
            self.timer = self.win.after(85, self.tick)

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
        self.process = self.pending = self.preview = self.snapshot = self.drag = self.listening = None
        self.clock = self.last_clock = None
        self.selected.clear()
        self.hits.clear()
        self.rows.clear()
        if self.desk.timeline is self:
            self.desk.timeline = None
        if destroy:
            self.win.destroy()
