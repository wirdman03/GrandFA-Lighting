"""Entrées déléguées et renvois d’univers déclarés."""
from collections import defaultdict, deque
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import (BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR,
                           _button, _field, _label, _row, _caption, edited, number, watch_write)
    from .profiles import ATTRIBUTES
else:
    from gridview import (BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR,
                          _button, _field, _label, _row, _caption, edited, number, watch_write)
    from profiles import ATTRIBUTES

REQUESTS = count(1)
PAGE, MAX_FORWARD, MAX64 = 16, 1024, 2**64 - 1
PROTOCOLS = {"Art-Net": "ARTNET", "USB": "USB", "sACN": "SACN", "Vidéo v1": "VIDEO"}
NAMES = {value: label for label, value in PROTOCOLS.items()}
LAB_CID = "4C414E5445524E4581337814A4771209"
STATES = {"ARMED": "Armée", "LIVE": "Reçu", "HOLD": "Maintien", "RETURN": "Retour",
          "LOST": "Perdu", "CLOCK": "Horloge"}
REASONS = {"-": "", "TIMEOUT": "Silence", "END": "Fin de flux", "CLOCK": "Horloge incohérente"}


def source_id(proto, text):
    if proto in ("ARTNET", "USB"):
        return str(number(text, "Source", 1))
    if proto == "SACN":
        if not re.fullmatch("[0-9A-Fa-f]{32}", text) or int(text, 16) == 0:
            raise ValueError("CID sACN attendu sur 32 chiffres hexadécimaux, différent de zéro.")
        if text.upper() == LAB_CID:
            raise ValueError("Boucle sACN. Le CID de sortie de Lanterne est réservé.")
        return text.upper()
    if proto == "VIDEO" and text == "-":
        return "-"
    raise ValueError("Choisir le protocole et renseigner sa source.")


def route_key(fixture, attr, proto, source):
    if attr not in ATTRIBUTES:
        raise ValueError("Choisir un attribut de la liste.")
    src = source_id(proto, source)
    # Le moteur trie les routes nommées par cible, protocole et source,
    # puis les anciennes routes VIDEO et enfin les renvois.
    return (int(proto == "VIDEO"), fixture, attr, list(NAMES).index(proto),
            int(src, 16 if proto == "SACN" else 10) if src != "-" else 0)


class Route(NamedTuple):
    fixture: int
    attr: str
    proto: str
    source: str
    upstream: int
    slot: int
    width: int
    downstream: int
    rank: int
    priority: int | None
    hold: int
    fade: int
    state: str
    owner: bool
    age: int | None
    seq: int | None
    at: int | None
    value: int | None
    reason: str

    @property
    def key(self):
        return route_key(self.fixture, self.attr, self.proto, self.source)

    @property
    def setup(self):
        return self[:9] + (self.hold, self.fade)

    @property
    def loss(self):
        # A named route can be rearmed without changing the show revision.
        # A second loss must not inherit the review of the first packet.
        if self.proto != "VIDEO" and self.state == "LOST":
            return self.key, self.at, self.seq, self.value
        return None

    @property
    def label(self):
        return "Vidéo v1" if self.proto == "VIDEO" else f"{NAMES[self.proto]} {self.source}"


class Forward(NamedTuple):
    upstream: int
    downstream: int

    @property
    def key(self):
        return 2, self.upstream, self.downstream

    @property
    def setup(self):
        return tuple(self)


class Page(NamedTuple):
    start: int
    total: int
    revision: int
    rows: dict

    @property
    def setup(self):
        return self.total, tuple(row.setup for row in self.rows.values())


def _route(parts):
    if len(parts) != 20:
        raise ValueError("Route tronquée ou trop longue.")
    (_, i, a, proto, src, u, slot, width, out, rank, net, hold, fade, state, owner,
     age, seq, at, value, reason) = parts
    source = source_id(proto, src)
    def optional(raw, high):
        return None if raw == "-" else number(raw, "Champ du paquet", 0, high)

    row = Route(number(i, "Appareil", 1), a, proto, source,
                number(u, "Univers entrant", 1, 63999 if proto == "SACN" else 32768),
                number(slot, "Adresse", 1, 512), number(width, "Largeur", 1, 2),
                number(out, "Univers de sortie", 1, 32768), number(rank, "Rang", 0, 255),
                optional(net, 200), number(hold, "Maintien", 25, 10000), number(fade, "Retour", 0, 10000),
                state, bool(number(owner, "Propriétaire", 0, 1)), optional(age, MAX64),
                optional(seq, 255), optional(at, MAX64), optional(value, 65535), reason)
    if (a not in ATTRIBUTES or row.slot + row.width > 513 or row.upstream == row.downstream
            or (proto == "VIDEO" and (row.rank, row.hold, row.fade) != (0, 250, 500))):
        raise ValueError("Attribut, univers ou adresse de route impossible.")
    if state == "ARMED":
        if (row.owner or reason != "-" or any(s != "-" for s in (net, age, seq, at, value))):
            raise ValueError("Route armée avec un paquet inattendu.")
        return row
    if (state not in STATES or reason not in REASONS or None in (row.priority, row.seq, row.at, row.value)
            or (proto == "VIDEO" and not row.seq)
            or (proto != "SACN" and (row.priority != 100 or reason == "END"))
            or (row.owner and state in ("CLOCK", "LOST"))):
        raise ValueError("Dernier paquet ou propriétaire incohérent.")
    if state == "CLOCK":
        valid = reason == "CLOCK" and row.age is None
    elif row.age is None:
        valid = False
    elif state == "LIVE":
        valid = reason == "-" and row.age < 25
    elif state == "HOLD":
        valid = reason == "-" and 25 <= row.age < row.hold
    elif state == "RETURN":
        valid = (row.fade > 0 and row.age < row.hold + row.fade
                 and (reason == "END" or reason == "TIMEOUT" and row.age >= row.hold))
    else:
        valid = ((reason == "TIMEOUT" and row.age >= row.hold + row.fade)
                 or (reason == "END" and row.age >= row.fade))
    if not valid:
        raise ValueError("État du flux, horloge et délais incompatibles.")
    return row


def layout(edges):
    """Rangs topologiques et rangée stable, sans récursion sur les longues chaînes."""
    targets = defaultdict(set)
    incoming = defaultdict(int)
    for a, b in set(edges):
        targets[a].add(b)
        incoming.setdefault(a, 0)
        incoming[b] += 1
    queue = deque(sorted(u for u, n in incoming.items() if not n))
    columns, heights = defaultdict(int), defaultdict(int)
    positions = {}
    while queue:
        u = queue.popleft()
        x = columns[u]
        positions[u] = (x, heights[x])
        heights[x] += 1
        for v in sorted(targets[u]):
            columns[v] = max(columns[v], x+1)
            incoming[v] -= 1
            if not incoming[v]:
                queue.append(v)
    if len(positions) != len(incoming):
        raise ValueError("Boucle de renvoi. Vérifier les univers d’entrée et de sortie.")
    return positions


def read_page(fields, start):
    if not 3 <= len(fields) <= PAGE + 3:
        raise ValueError("Page de routes incomplète ou trop longue.")

    def field(index, title):
        name, sep, value = fields[index].partition("=")
        if not sep or name != title:
            raise ValueError(f"Champ {title} absent.")
        return value

    total = number(field(0, "total"), "Total", 0, MAX64)
    expected = str(start + PAGE) if start + PAGE < total else "-"
    revision = number(field(-1, "revision"), "Révision", 0, MAX64)
    if (start % PAGE or not 0 <= start <= MAX64 or len(fields) - 3 != min(PAGE, max(0, total - start))
            or field(1, "next") != expected):
        raise ValueError("Page décalée ou incomplète.")
    rows, owners, outputs, inputs = {}, set(), {}, set()
    previous = None
    for item in fields[2:-1]:
        parts = item.split("@")
        if parts[0] == "R":
            row = _route(parts)
            target = row.fixture, row.attr
            if row.owner and target in owners:
                raise ValueError("Plusieurs propriétaires pour une cible.")
            if row.owner:
                owners.add(target)
            if outputs.setdefault(row.fixture, row.downstream) != row.downstream:
                raise ValueError("Plusieurs univers de sortie pour le même appareil.")
            inputs.add(row.upstream)
        elif parts[0] == "F" and len(parts) == 3:
            row = Forward(*(number(u, "Univers du renvoi", 1, 63999) for u in parts[1:]))
        else:
            raise ValueError("Déclaration de route ou de renvoi invalide.")
        key = row.key
        if previous and key <= previous:
            raise ValueError("Routes désordonnées ou dupliquées.")
        previous = key
        rows[key] = row
    if inputs.intersection(outputs.values()):
        raise ValueError("Boucle entre un univers entrant et une sortie.")
    layout((r.upstream, r.downstream) for r in rows.values())
    return Page(start, total, revision, rows)


class Routes:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        self.win.title("GrandFA   /   Routage des entrées vidéo et USB")
        self.process = desk.proc
        self.win.geometry("1190x730")
        self.win.minsize(1060, 672)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.closed = self.syncing = self.ready = False
        self.mix = None
        self.auto = True
        self.stamp = self.requested_at = 0
        self.page = self.chosen = self.available = None
        self.pending = self.sending = self.feedback = self.confirm = None
        self.lookup = self.scan = self.forwards = self.signature = None
        self.timer = self.reload_task = self.watch = self.confirm_task = self.focus_task = None
        self.fields = [tk.StringVar(self.win, default) for default in
                       ("", "DIM", "Art-Net", "", "", "1", "100", "250", "500")]
        (self.fixture, self.attr, self.proto, self.source, self.universe, self.slot,
         self.rank, self.hold, self.fade) = self.fields
        self.up = tk.StringVar(self.win)
        self.down = tk.StringVar(self.win)
        self.rise = tk.StringVar(self.win, "0")
        self._layout()
        for var in (*self.fields, self.up, self.down, self.rise):
            watch_write(self.win, var, self._changed)
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Deactivate>", self.cancel)
        self.win.bind("<FocusOut>", self._focus_out)
        self.refresh()

    def _layout(self):
        top = _row(self.win)
        _label(top, "Entrées", GOLD, 17).pack(side="left", padx=(0, 10))
        self.status = _label(top, color=DIM, anchor="w", wraplength=335, height=2, justify="left")
        self.status.pack(side="left", expand=True, fill="x")
        self.mix_button = _button(top, "Mélange…", self.open_mix)
        self.auto_button = _button(top, "Suivi actif", self.toggle)
        self.refresh_button = _button(top, "Actualiser", self.refresh)
        self.pages = _label(top, color=DIM)
        self.pages.pack(side="left", padx=9)
        self.back = _button(top, "‹", lambda: self.turn(-1))
        self.next = _button(top, "›", lambda: self.turn(1))
        self.hint = _label(self.win, color=DIM, anchor="w", wraplength=999, height=2, justify="left")
        self.hint.pack(side="bottom", fill="x", pady=(5, 0))
        area = tk.Frame(self.win, bg=BG)
        area.pack(fill="both", expand=True)
        area.columnconfigure(0, weight=3)
        area.columnconfigure(1, weight=2)
        area.rowconfigure(0, weight=1)
        left = tk.Frame(area, bg=PANEL, padx=9, pady=8)
        left.grid(row=0, column=0, padx=(0, 9), sticky="nsew")
        right = tk.Frame(area, bg=PANEL, padx=9, pady=8)
        right.grid(row=0, column=1, sticky="nsew")
        self._editor(left)
        self._watch_table(left)
        self._network(right)

    def _watch_table(self, pane):
        columns = (("Cible", 102), ("Source", 104), ("Entrée", 95), ("Sortie", 65),
                   ("Rang", 49), ("Flux", 75), ("Âge ms", 70), ("Main", 51))
        box = tk.Frame(pane, bg=PANEL)
        box.pack(fill="both", expand=True)
        ttk.Style(self.win).configure("Routes.Treeview", rowheight=30, font=("Helvetica", 13))
        self.table = ttk.Treeview(box, columns=[n for n, _ in columns], show="headings", selectmode="browse",
                                  height=6, style="Routes.Treeview")
        for title, width in columns:
            self.table.heading(title, text=title, anchor="center")
            self.table.column(title, width=width, minwidth=39, anchor="center")
        bar = ttk.Scrollbar(box, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self._pick)
        for key, color in (("winner", LIVE), ("warn", GOLD), ("lost", ERROR)):
            self.table.tag_configure(key, foreground=BG, background=color)

    def _editor(self, pane):
        box = tk.Frame(pane, bg=PANEL)
        box.pack(side="bottom", fill="x")
        self.detail = _label(box, color=INK, anchor="w", justify="left", height=5, wraplength=606, size=12)
        self.detail.pack(fill="x", pady=5)
        row = _row(box)
        _caption(row, "ID")
        _field(row, self.fixture, 5)
        _caption(row, "Attribut")
        _field(row, self.attr, 10, ATTRIBUTES, False, True)
        _caption(row, "Protocole")
        _field(row, self.proto, 9, tuple(PROTOCOLS), False, True)
        self.new_button = _button(row, "Nouvelle", self.new)
        row = _row(box)
        _caption(row, "Source")
        _field(row, self.source, 29, stretch=True).bind("<Return>", lambda _: self.find())
        _caption(row, "U entrée")
        _field(row, self.universe, 5)
        _caption(row, "Canal")
        _field(row, self.slot, 4)
        row = _row(box)
        for label, var, digits in (("Rang", self.rank, 3), ("Maintien ms", self.hold, 5),
                                   ("Retour ms", self.fade, 5)):
            _label(row, label, DIM, 12).pack(side="left", padx=(0, 3))
            _field(row, var, digits, stretch=True)
        _label(row, "Reprise ms", LIVE, 12).pack(side="left", padx=(0, 3))
        self.rise_field = _field(row, self.rise, 5, stretch=True)
        row = _row(box)
        self.find_button = _button(row, "Chercher", self.find, True)
        self.store_button = _button(row, "Mémoriser", self.store, True)
        self.remove_button = _button(row, "Retirer", self.remove, True)
        self.rearm_button = _button(row, "Réarmer", self.rearm, True)

    def _network(self, pane):
        row = _row(pane)
        _label(row, "Chemins déclarés", size=14).pack(side="left", fill="x", expand=True)
        self.scan_button = _button(row, "Tous les renvois", self.read_forwards)
        self.graph_info = _label(pane, color=DIM, anchor="w", height=2, wraplength=330,
                                 justify="left", size=12)
        self.graph_info.pack(fill="x", pady=3)
        box = tk.Frame(pane, bg=PANEL)
        box.pack(side="bottom", fill="x")
        row = _row(box)
        _caption(row, "Route visible", LIVE)
        _caption(row, "  ·  Renvoi", GOLD)
        row = _row(box)
        _caption(row, "De U")
        _field(row, self.up, 5, stretch=True)
        _caption(row, "vers U")
        _field(row, self.down, 5, stretch=True)
        self.locate = _button(row, "Chercher", lambda: self.find(True))
        row = _row(box)
        self.add_forward = _button(row, "Déclarer", self.forward, True)
        self.del_forward = _button(row, "Retirer le renvoi", self.unforward, True)
        _label(box, "Déclarer un renvoi modélise un chemin externe. Aucun paquet n’est transmis.",
               DIM, 12, anchor="w", height=2, wraplength=330, justify="left").pack(fill="x", pady=3)
        board = tk.Frame(pane, bg=FIELD)
        board.pack(fill="both", expand=True, pady=4)
        board.columnconfigure(0, weight=1)
        board.rowconfigure(0, weight=1)
        self.graph = tk.Canvas(board, bg=FIELD, width=300, height=180, highlightthickness=0)
        h = ttk.Scrollbar(board, orient="horizontal", command=self.graph.xview)
        v = ttk.Scrollbar(board, orient="vertical", command=self.graph.yview)
        self.graph.configure(xscrollcommand=h.set, yscrollcommand=v.set)
        self.graph.grid(row=0, column=0, sticky="nsew")
        h.grid(row=1, column=0, sticky="ew")
        v.grid(row=0, column=1, sticky="ns")
        self.graph.bind("<MouseWheel>", lambda e: self.graph.yview_scroll(-e.delta, "units"))
        self.graph.bind("<Shift-MouseWheel>", lambda e: self.graph.xview_scroll(-e.delta, "units"))

    def _edges(self):
        routes = {(r.upstream, r.downstream) for r in self.page.rows.values() if isinstance(r, Route)}
        forwards = self.forwards
        if forwards is None:
            forwards = {tuple(r) for r in self.page.rows.values() if isinstance(r, Forward)}
        return routes, forwards

    def _draw(self):
        routes, forwards = self._edges()
        row = self.page.rows.get(self.chosen)
        focus = (row.upstream, row.downstream) if row else None
        signature = routes, forwards, focus, self.forwards is not None
        if self.signature == signature:
            return
        edges = routes | forwards
        pos = {u: (51 + x*135, 26 + y*48) for u, (x, y) in layout(edges).items()}
        self.signature = signature
        board = self.graph
        board.delete("all")
        scope = "Renvois sur cette page" if self.forwards is None else "Tous les renvois"
        self.graph_info.configure(text=f"{scope} · {len(forwards)}\n"
                                  "Le moteur vérifie aussi les cellules DIM.")
        for a, b in sorted(edges):
            x, y = pos[a]
            p, q = pos[b]
            active = focus == (a, b)
            line = LIVE if (a, b) in routes else GOLD
            bend = -23 if p-x > 135 and y == q else 0
            board.create_line(x+37, y, x+60, y+bend, p-60, q+bend, p-37, q, smooth=True,
                              arrow="last", width=4 if active else 2, fill=INK if active else line)
        for u, (x, y) in pos.items():
            active = focus and u in focus
            board.create_rectangle(x-36, y-15, x+36, y+15, fill=PANEL,
                                   outline=INK if active else EDGE, width=2)
            board.create_text(x, y, text=f"U{u}", fill=INK, font=("Helvetica", 13, "bold"))
        if not edges:
            board.create_text(15, 16, text="Aucun chemin sur cette page.", fill=DIM, anchor="nw")
        w, h = board.bbox("all")[2:]
        board.configure(scrollregion=(0, 0, w+12, h+12))
        if focus:
            x, y = pos[focus[0]]
            board.xview_moveto(max(0, x-55)/(w+12))
            board.yview_moveto(max(0, y-30)/(h+12))

    def say(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    @property
    def fresh(self):
        return bool(self.ready and self.page and self.process is self.desk.proc
                    and self.stamp <= time.monotonic() < self.stamp + 1.6)

    @property
    def selected(self):
        return self.page.rows.get(self.chosen) if self.page else None

    def _stop(self, name):
        job = getattr(self, name)
        if job:
            self.win.after_cancel(job)
            setattr(self, name, None)

    def _online(self):
        proc = getattr(self.desk, "proc", None)
        return (not self.closed and not self.desk.closing and proc is not None
                and proc is self.process and proc.poll() is None)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.mix:
            self.mix.close()
        for name in ("timer", "watch", "reload_task", "confirm_task", "focus_task"):
            self._stop(name)
        if self.desk.routes is self:
            self.desk.routes = None
        self.win.destroy()

    def _focus_out(self, _):
        if self.confirm and not self.focus_task and not self.closed:
            self.focus_task = self.win.after_idle(self._check_focus)

    def _check_focus(self):
        self.focus_task = None
        try:
            widget = self.win.focus_displayof()
        except KeyError:
            widget = None
        if not widget or widget.winfo_toplevel() != self.win:
            self.cancel()

    def cancel(self, _=None):
        if self.confirm and not self.closed:
            self._stop("confirm_task")
            self.confirm = None
            self.say("Confirmation annulée. Aucune modification envoyée.")
            self._enable()

    def _mix_target(self):
        row = self.selected
        return (self.ready and self._online() and isinstance(row, Route) and row.proto != "VIDEO"
                and self._same(row) and not self.confirm)

    def open_mix(self):
        if not self.fresh or not self._mix_target():
            return
        if self.mix:
            self.mix.win.lift()
            return
        if __package__:
            from .route_mix import RouteMix
        else:
            from route_mix import RouteMix
        self.mix = RouteMix(self)
        self.mix.read()

    def _enable(self):
        def enable(widget, active):
            widget.state(["!disabled"] if active else ["disabled"])

        row = self.selected
        fresh = self.fresh
        route = isinstance(row, Route)
        link = isinstance(row, Forward)
        legacy = self.proto.get() == "Vidéo v1"
        same = route and self._same(row)
        enable(self.mix_button, fresh and self._mix_target())
        if self.mix:
            self.mix.sync()
        enable(self.back, self.ready and self.page.start)
        enable(self.next, self.ready and self.page.start + PAGE < self.page.total)
        enable(self.refresh_button, not self.sending)
        enable(self.scan_button, self.ready and self.page.total)
        enable(self.new_button, self.ready)
        enable(self.store_button, fresh and not legacy)
        enable(self.remove_button, fresh and same and not legacy)
        enable(self.rearm_button, fresh and same)
        enable(self.rise_field, fresh and same and row.loss is not None)
        enable(self.add_forward, fresh)
        enable(self.del_forward, fresh and link and (self.up.get(), self.down.get()) == tuple(map(str, row)))
        enable(self.find_button, self.ready)
        enable(self.locate, self.ready)
        verb = self.confirm.split()[0] if self.confirm else ""
        self.store_button.configure(text="Remplacer" if verb == "ROUTE" else "Mémoriser")
        self.remove_button.configure(text="Confirmer le retrait" if verb == "UNROUTE" else "Retirer")
        self.rearm_button.configure(text=("Confirmer la reprise" if " RISE " in (self.confirm or "")
                                          else "Confirmer le réarmement" if verb == "REARM" else "Réarmer"))
        self.del_forward.configure(text="Confirmer le retrait" if verb == "UNFORWARD" else "Retirer le renvoi")
        self.auto_button.configure(text="Suivi actif" if self.auto else "Suivi arrêté")

    def _changed(self, *_):
        if self.closed or self.syncing:
            return
        self.cancel()
        if self.lookup:
            self.lookup = None
            self.refresh()
            self.say("Saisie modifiée. Recherche interrompue.", GOLD)
        self._enable()

    def _reset_rise(self):
        if self.rise.get() != "0":
            self.rise.set("0")

    def _deselect(self):
        self._reset_rise()
        self.chosen = self.available = None
        self.table.selection_remove(*self.table.selection())

    def _fill(self, row):
        self.syncing = True
        try:
            self._reset_rise()
            self.up.set(str(row.upstream) if isinstance(row, Forward) else "")
            self.down.set(str(row.downstream) if isinstance(row, Forward) else "")
            values = ((row.fixture, row.attr, NAMES[row.proto], row.source,
                       row.upstream, row.slot, row.rank, row.hold, row.fade)
                      if isinstance(row, Route) else ("", "DIM", "Art-Net", "", "", "1", "100", "250", "500"))
            for var, value in zip(self.fields, values):
                var.set(str(value))
        finally:
            self.syncing = False

    def new(self):
        if not self.ready:
            return
        self.cancel()
        self._deselect()
        self._fill(None)
        self._draw()
        self._describe()
        self._enable()
        self.say("Source Art-Net ou USB de 1 à 65 535. En sACN, saisir les 32 chiffres hexadécimaux du CID.")

    def _pick(self, _):
        selection = self.table.selection()
        if self.ready and selection:
            self._select(tuple(self.page.rows)[int(selection[0])])

    def _select(self, key):
        self.cancel()
        self.chosen = key
        row = self.selected
        self._fill(row)
        self._draw()
        self._describe()
        self._enable()
        if isinstance(row, Route) and row.loss:
            self.say("Reprise en ms sur le prochain niveau reçu après réarmement. "
                     "0 pour une prise immédiate, de 1 à 10 000 pour un fondu.", GOLD)
        elif isinstance(row, Route) and row.proto == "VIDEO":
            self.say("Route vidéo historique. Seul le réarmement est proposé ici.", GOLD)
        else:
            self.say("Changer l’adresse d’entrée ou les délais remplace la route sélectionnée. "
                     "Changer la cible ou la source désigne une autre route." if isinstance(row, Route)
                     else "Renvoi déclaré dans le modèle du spectacle. Aucun envoi externe.")

    def _describe(self):
        row = self.selected
        color = DIM
        if not row:
            text = ("Choisir une route pour lire son dernier paquet et sa priorité.\n"
                    "Main indique la source propriétaire avant master. Le programmeur absolu reste prioritaire.")
        elif isinstance(row, Forward):
            text = f"Renvoi externe déclaré de U{row.upstream} vers U{row.downstream}."
        elif not self.fresh:
            text = "Données anciennes. Actualiser pour vérifier la source et le propriétaire."
            color = ERROR
        else:
            text = f"ID {row.fixture} · {row.attr} · {row.label} · {row.width*8} bits"
            if row.seq is None:
                text += "\nArmée · aucun paquet reçu depuis la déclaration ou le réarmement."
            else:
                packet = "Sans compteur" if row.proto == "ARTNET" and not row.seq else f"Paquet {row.seq}"
                text += (f"\n{packet} à {row.at} ms · priorité {row.priority} · valeur {row.value}"
                         f"\n{STATES[row.state]}")
                if row.age is not None:
                    text += f" · niveau reçu il y a {row.age} ms"
                if row.reason != "-":
                    text += " · " + REASONS[row.reason]
                text += " · propriétaire" if row.owner else " · sans la main"
            color = (ERROR if row.state in ("CLOCK", "LOST") else GOLD if row.state == "RETURN"
                     else LIVE if row.owner else INK)
        self.detail.configure(text=text, fg=color)

    def _render(self, rebuild):
        if rebuild:
            self.table.delete(*self.table.get_children())
        counts = defaultdict(int)
        for idx, row in enumerate(self.page.rows.values()):
            tag = ""
            if isinstance(row, Route):
                counts[row.state] += 1
                label = row.label if row.proto != "SACN" else f"sACN …{row.source[-5:]}"
                age = "—" if row.age is None else str(row.age) if row.age < 1000000 else "≥ 10⁶"
                values = (f"{row.fixture} {row.attr}", label, f"{row.upstream}:{row.slot}",
                          row.downstream, row.rank, STATES[row.state], age, "Oui" if row.owner else "—")
                tag = ("lost" if row.state in ("LOST", "CLOCK") else "warn" if row.state == "RETURN"
                       else "winner" if row.owner else "")
            else:
                values = ("Renvoi", "Déclaré", row.upstream, row.downstream, "—", "—", "—", "—")
            attrs = dict(values=values, tags=(tag,) if tag else ())
            if rebuild:
                self.table.insert("", "end", iid=str(idx), **attrs)
            else:
                self.table.item(str(idx), **attrs)
        page = self.page
        self.pages.configure(text=f"{page.start + 1}–{page.start + len(page.rows)} / {page.total}"
                             if page.total else "Vide")
        if counts["LOST"] or counts["CLOCK"] or counts["RETURN"]:
            text = f"Perdus {counts['LOST']} · retour {counts['RETURN']} · horloge {counts['CLOCK']}"
            color = ERROR if counts["LOST"] or counts["CLOCK"] else GOLD
        else:
            text = f"Réception {counts['LIVE']} · maintien {counts['HOLD']} · armées {counts['ARMED']}"
            color = LIVE
        if not self.fresh:
            text, color = "État ancien · actualiser", ERROR
        self.status.configure(text=text, fg=color)
        self._draw()
        self._describe()
        self._enable()

    def _stale(self):
        self.cancel()
        self.status.configure(text="État ancien · actualiser", fg=ERROR)
        for idx, row in enumerate(self.page.rows.values()):
            if isinstance(row, Route):
                values = self.table.item(str(idx), "values")[:5]
                self.table.item(str(idx), values=(*values, "Ancien", "—", "—"), tags=("warn",))
        self._describe()
        self._enable()

    def _failed(self, reason):
        self._stop("timer")
        self._stop("reload_task")
        self._stop("watch")
        self.cancel()
        self.ready = self.auto = False
        self.scan = self.lookup = self.forwards = self.signature = None
        self.pending = self.sending = self.page = self.feedback = None
        self._deselect()
        self.table.delete(*self.table.get_children())
        self.graph.delete("all")
        for label in (self.pages, self.detail, self.graph_info):
            label.configure(text="")
        self.status.configure(text="État non fiable", fg=ERROR)
        self.say(reason, ERROR)
        self._enable()

    def expire(self):
        self._failed("Aucune réponse. Actualiser pour vérifier le résultat. Aucune écriture ne sera répétée.")

    def toggle(self):
        self.auto = not self.auto
        self._enable()
        if self.auto and not self.pending and not self.sending:
            self.refresh()
        elif not self.auto:
            self.cancel()
            self.say("Suivi arrêté. Les mesures ne seront bientôt plus fiables. Actualiser avant d’éditer.", GOLD)

    def _tick(self):
        self.watch = None
        if self.closed:
            return
        if not self._online():
            self._failed("Liaison avec le moteur interrompue.")
            return
        if self.ready and not self.fresh:
            self._stale()
        self.watch = self.win.after(400, self._tick)
        if self.auto and self.ready and not self.pending:
            self._request(self.page.start, "poll")

    def _request(self, start, purpose):
        if self.closed:
            return
        if not self._online():
            self._failed("Liaison avec le moteur interrompue.")
            return
        self._stop("timer")
        self._stop("reload_task")
        if purpose != "poll":
            self.cancel()
            self.ready = False
            text = "Lecture…" if not self.scan else f"Renvois · {len(self.scan)} lus"
            self.status.configure(text=text, fg=GOLD)
            self._enable()
        tag = (next(REQUESTS)-1) % MAX64 + 1
        self.pending = start, tag, purpose
        self.requested_at = time.monotonic()
        self.timer = self.win.after(3000, self.expire)
        if not self.watch:
            self.watch = self.win.after(400, self._tick)
        self.desk.dispatch(f"ROUTES {start} {tag}")

    def refresh(self):
        if self.closed or self.sending:
            return
        if self.process is not self.desk.proc:
            self._failed("Nouveau moteur. Relire la page et choisir la route.")
            self.process = self.desk.proc
        self.scan = self.lookup = self.feedback = None
        self._request(self.page.start if self.page else 0, "read")

    def turn(self, direction):
        if not self.ready or direction not in (-1, 1):
            return
        start = self.page.start + direction*PAGE
        if 0 <= start < self.page.total:
            self._fill(None)
            self._request(start, "read")

    def _reload(self, notice, color=GOLD):
        self._stop("timer")
        self._stop("reload_task")
        self.cancel()
        self.pending = self.sending = self.lookup = self.scan = None
        self.ready = False
        self._reset_rise()
        self.feedback = notice, color
        self._enable()
        self.reload_task = self.win.after_idle(lambda: self._request(self.page.start if self.page else 0, "read"))

    def receive(self, msg):
        if self.closed or self.desk.closing:
            return False
        if self.process is not self.desk.proc:
            if self.page or self.pending or self.sending:
                self._failed("Moteur remplacé. Actualiser avant toute action.")
            return False
        fields = msg.split()
        if len(fields) < 2:
            return False
        state, verb = fields[:2]
        if verb == "ROUTEMIX":
            return bool(self.mix and self.mix.receive(msg, fields))
        if verb == "ROUTES":
            if not self.pending:
                return False
            start, tag, purpose = self.pending
            at = 3 if state == "OK" else 2
            if fields[at:at+1] != [f"#{tag}"]:
                return False
            self.pending = None
            self._stop("timer")
            try:
                if state != "OK":
                    raise ValueError(" ".join(fields[3:])[:210] or "Lecture refusée.")
                if fields[2] != str(start):
                    raise ValueError("Début de page inattendu.")
                self._accept(read_page(fields[4:], start), purpose)
            except ValueError as exc:
                self._failed(str(exc))
            return True
        if state == "ERR":
            if self.sending and (verb in ("ROUTEEDIT", "ROUTEREARM") or msg.startswith("ERR commande appliquée")):
                reason = fields[2:] if verb in ("ROUTEEDIT", "ROUTEREARM") else fields[1:]
                self._reload(" ".join(reason)[:210], ERROR)
        elif state == "OK":
            if self.sending and msg == "OK " + self.sending:
                notice = {"REARM": "Réarmement accepté. Vérifier le dernier paquet.",
                          "UNROUTE": "Route retirée.", "ROUTE": "Route mémorisée.",
                          "FORWARD": "Renvoi déclaré.", "UNFORWARD": "Renvoi retiré."}
                if verb == "REARM" and " RISE " in self.sending:
                    duration = self.sending.split()[6]
                    notice[verb] = f"Reprise de {duration} ms armée. Le premier niveau valide lance le fondu."
                self._reload(notice[verb], LIVE)
            elif verb.startswith("page="):
                current = re.search(r"\brevision=([0-9]{1,20})\b", msg)
                if self.ready and current and int(current[1]) != self.page.revision:
                    self._reload("Révision modifiée. Vérifier la page avant de continuer.")
            elif verb == "REARM" and self.page and not self.sending:
                self._reload("Réarmement extérieur. Vérifier l’état des sources.")
            elif edited(fields) and not self.sending and (self.page or self.pending):
                self._reload("Modification extérieure. Vérifier la page avant de continuer.")
        return False

    def _accept(self, page, purpose):
        prev = self.page
        changed = prev and page.revision != prev.revision
        if prev and page.revision < prev.revision:
            raise ValueError("Révision ancienne. Actualiser.")
        same = prev and not changed and prev.start == page.start
        if prev and not changed and (prev.total != page.total or same and prev.setup != page.setup):
            raise ValueError("Configuration différente pour la même révision. Actualiser.")
        if changed:
            self.cancel()
            self.forwards = None
            if self.chosen:
                self._fill(None)
            self._deselect()
            if purpose in ("scan", "lookup", "finish"):
                self._reload("Révision modifiée pendant la recherche. Relancer la lecture.")
                return
        if page.start and not page.rows:
            self._request(max(0, (page.total-1)//PAGE)*PAGE, "read")
            return
        if purpose == "scan":
            self._scan_page(page)
            return
        if purpose == "lookup":
            self._seek(page)
            return
        if purpose == "finish":
            self.forwards = frozenset(self.scan)
            self.scan = None
            self.feedback = f"{len(self.forwards)} renvois lus. Les routes vertes sont celles de la page.", LIVE
        if page.start + PAGE >= page.total and (page.start == 0 or any(isinstance(r, Route) for r in page.rows.values())):
            self.forwards = frozenset(tuple(r) for r in page.rows.values() if isinstance(r, Forward))
        if self.forwards is not None and any(isinstance(r, Forward) and tuple(r) not in self.forwards
                                             for r in page.rows.values()):
            raise ValueError("Renvois incohérents entre les pages.")
        if not same:
            self._deselect()
        elif isinstance(self.selected, Route):
            before = self.selected
            after = page.rows[self.chosen]
            inactive = ("ARMED", "LOST", "CLOCK")
            if before.loss != after.loss and (self.rise.get() != "0" or self.confirm):
                self.cancel()
                self._reset_rise()
                self.say("La perte a changé. Vérifier la source et la durée de reprise.", GOLD)
            elif self.confirm and (before.owner != after.owner
                                   or (before.state in inactive) != (after.state in inactive)):
                self.cancel()
                self.say("La source a changé d’état ou de priorité. Vérifier avant de confirmer.", GOLD)
        self.page = page
        self.ready = True
        self.stamp = self.requested_at
        self._render(not same)
        if not self.fresh:
            self._stale()
        if self.feedback:
            self.say(*self.feedback)
            self.feedback = None
        elif purpose != "poll" or changed:
            self.say("Une entrée armée peut modifier le direct. Le rang local précède la priorité réseau.")

    def read_forwards(self):
        if not self.ready or not self.page.total:
            return
        self.scan = set()
        self._request((self.page.total-1)//PAGE*PAGE, "scan")

    def _scan_page(self, page):
        # Les F terminent la liste triée. Les pages R antérieures sont inutiles,
        # même sur un spectacle où les entrées nommées sont très nombreuses.
        edges = {tuple(r) for r in page.rows.values() if isinstance(r, Forward)}
        if self.scan and edges and max(edges) >= min(self.scan):
            raise ValueError("Renvois répétés ou désordonnés.")
        self.scan.update(edges)
        if len(self.scan) > MAX_FORWARD:
            raise ValueError("Plus de 1 024 renvois annoncés.")
        if page.start and len(edges) == len(page.rows):
            self._request(page.start-PAGE, "scan")
        else:
            layout(self.scan)
            self._request(self.page.start, "finish")

    def find(self, forward=False):
        if not self.ready:
            return
        try:
            key = self._edge().key if forward else self._key()
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.cancel()
        self._deselect()
        self.lookup = key, 0, max(0, (self.page.total-1)//PAGE)
        self._seek(self.page)

    def _seek(self, page):
        key, lo, hi = self.lookup
        self.lookup = None
        if page.rows and key < min(page.rows):
            hi = page.start//PAGE - 1
        elif page.rows and key > max(page.rows):
            lo = page.start//PAGE + 1
        else:
            hi = -1
        if lo <= hi:
            self.lookup = key, lo, hi
            self._request((lo+hi)//2*PAGE, "lookup")
            return
        if page is not self.page:
            self._accept(page, "found")
        if key in page.rows:
            iid = str(list(page.rows).index(key))
            self.table.selection_set(iid)
            self.table.see(iid)
            self._select(key)
        else:
            self.available = key, page.revision
            self.say("Aucune déclaration pour cette identité dans cette révision.", LIVE)
            self._draw()
            self._describe()
            self._enable()

    def _key(self):
        return route_key(number(self.fixture.get(), "Appareil", 1), self.attr.get(),
                         PROTOCOLS.get(self.proto.get()), self.source.get())

    def _settings(self):
        limit = 63999 if PROTOCOLS.get(self.proto.get()) == "SACN" else 32768
        return (number(self.universe.get(), "Univers entrant", 1, limit),
                number(self.slot.get(), "Adresse", 1, 512),
                number(self.rank.get(), "Rang", 0, 255),
                number(self.hold.get(), "Maintien", 25, 10000),
                number(self.fade.get(), "Retour", 0, 10000))

    def _same(self, row):
        try:
            return (self._key() == row.key and
                    self._settings() == (row.upstream, row.slot, row.rank, row.hold, row.fade))
        except ValueError:
            return False

    def _edge(self):
        return Forward(number(self.up.get(), "Univers amont", 1, 63999),
                       number(self.down.get(), "Univers aval", 1, 63999))

    def _action(self, prepare):
        if self.closed:
            return
        try:
            if not self.fresh or not self._online():
                raise ValueError("État non fiable. Actualiser avant de modifier ou de réarmer.")
            cmd, warning = prepare()
            if warning and self.confirm != cmd:
                self.cancel()
                self.confirm = cmd
                self.confirm_task = self.win.after(8000, self.cancel)
                self.say(warning + " Confirmer dans les 8 s ou annuler avec Échap.", ERROR)
                self._enable()
                return
            self.cancel()
            self._stop("timer")
            self.pending = None  # Un retour tardif du suivi ne doit pas réactiver les boutons.
            self.ready = False
            self.sending = cmd
            self.status.configure(text="Validation…", fg=GOLD)
            self._enable()
            self.timer = self.win.after(3000, self.expire)
            guard = "ROUTEREARM" if cmd.startswith("REARM ") else "ROUTEEDIT"
            self.desk.dispatch(f"{guard} {self.page.revision} {cmd}")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def store(self):
        def prepare():
            key = self._key()
            fixture, attr = key[1:3]
            proto = PROTOCOLS[self.proto.get()]
            if proto == "VIDEO":
                raise ValueError("Une route historique peut être consultée et réarmée uniquement.")
            source = source_id(proto, self.source.get())
            upstream, slot, rank, hold, fade = self._settings()
            existing = self.page.rows.get(key)
            warning = ""
            if existing:
                if self.chosen != key:
                    raise ValueError("Source déjà affectée. Sélectionner sa ligne avant de la remplacer.")
                if self._same(existing):
                    raise ValueError("Route inchangée. Utiliser Réarmer pour effacer son dernier paquet.")
                warning = (f"Remplacer {existing.label} pour {fixture} {attr} ? "
                           "Son dernier niveau sera libéré. Le direct peut changer.")
            elif self.page.rows and self.available != (key, self.page.revision):
                keys = self.page.rows
                if ((self.page.start and key < min(keys))
                        or (self.page.start+PAGE < self.page.total and key > max(keys))):
                    raise ValueError("Source hors de cette page. Utiliser Chercher avant de mémoriser.")
            routes = [r for r in self.page.rows.values() if isinstance(r, Route)]
            for r in routes:
                if r.downstream == upstream:
                    raise ValueError(f"Boucle. U{upstream} est déjà une sortie du spectacle.")
                if (r.fixture, r.attr) == (fixture, attr):
                    if r.proto == "VIDEO":
                        raise ValueError("Une route vidéo historique occupe cette cible.")
                    if slot + r.width > 513:
                        raise ValueError("La valeur 16 bits dépasse le canal 512.")
            output = next((r.downstream for r in routes if r.fixture == fixture), None)
            if output:
                edges = {(r.upstream, r.downstream) for r in routes if r.key != key}
                layout(edges | self._edges()[1] | {(upstream, output)})
            cmd = (f"ROUTE {fixture} {attr} {proto} {source} {upstream} {slot} {rank}"
                   f" HOLD {hold} FADE {fade}")
            return cmd, warning
        self._action(prepare)

    def _selected_route(self, verb):
        row = self.selected
        if not isinstance(row, Route) or not self._same(row):
            raise ValueError("Choisir la route à traiter sans modifier ses champs.")
        if row.proto == "VIDEO" and verb != "REARM":
            raise ValueError("Le retrait de routes historiques n’est pas proposé ici.")
        cmd = f"{verb} {row.fixture} {row.attr}"
        if row.proto != "VIDEO":
            cmd += f" {row.proto} {row.source}"
        if verb == "REARM" and self.rise.get() != "0":
            duration = number(self.rise.get(), "Reprise en ms", 1, 10000)
            if row.loss is None:
                raise ValueError("Reprise réservée aux sources nommées perdues après le retour.")
            cmd += f" RISE {duration} IF {row.at} {row.seq} {row.value}"
            return cmd, (f"Reprendre {row.label} sur {row.fixture} {row.attr} en {duration} ms ? "
                         "Le prochain niveau valide peut modifier le direct.")
        operation = "Réarmer" if verb == "REARM" else "Retirer"
        return cmd, (f"{operation} {row.label} pour {row.fixture} {row.attr} ? "
                     "Tout niveau reçu avant validation sera libéré. Le direct peut changer.")

    def remove(self):
        self._action(lambda: self._selected_route("UNROUTE"))

    def rearm(self):
        self._action(lambda: self._selected_route("REARM"))

    def forward(self):
        def prepare():
            edge = self._edge()
            routes, links = self._edges()
            if edge in links:
                raise ValueError("Renvoi déjà déclaré.")
            if len(links) >= MAX_FORWARD:
                raise ValueError("Le spectacle contient déjà 1 024 renvois.")
            layout(routes | links | {edge})
            return f"FORWARD {edge.upstream} {edge.downstream}", ""
        self._action(prepare)

    def unforward(self):
        def prepare():
            edge = self._edge()
            if edge != self.selected:
                raise ValueError("Choisir le renvoi à retirer sans modifier ses univers.")
            return (f"UNFORWARD {edge.upstream} {edge.downstream}",
                    f"Retirer U{edge.upstream} → U{edge.downstream} du contrôle des boucles ?")
        self._action(prepare)
