"""Édition locale d’une boucle de points PAN/TILT, sans accès au pupitre ni au moteur."""
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, replace
from math import hypot
import tkinter as tk
from tkinter import ttk

if __package__:
    from .gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _label, _row, watch_write
    from .pattern import SHAPES, U32, U64, Cycle, Step, level, nearest, number
else:
    from gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _label, _row, watch_write
    from pattern import SHAPES, U32, U64, Cycle, Step, level, nearest, number


TITLE = "Points libres"
LIMIT = 64
KEYS = ("pan", "tilt", "hold", "fade", "shape")
CURVES = {text: key for key, text in SHAPES.items()}
HEADERS = (("N°", 38), ("PAN", 62), ("TILT", 62), ("Fixe", 90), ("Fondu", 90), ("Courbe", 97))


@dataclass(frozen=True)
class Point:
    pan: int
    tilt: int
    hold: int = 0
    fade: int = 1000
    shape: str = "LIN"

    def step(self, axis):
        return Step(getattr(self, axis), self.hold, self.fade, self.shape)

    def fields(self):
        return str(self.pan), str(self.tilt), str(self.hold), str(self.fade), SHAPES[self.shape]


@dataclass(frozen=True)
class Loop:
    """Une chronologie unique. Le fondu du dernier point rejoint le premier."""
    points: tuple[Point, ...]
    relative: bool = False

    def __post_init__(self):
        if type(self.relative) is not bool or type(self.points) is not tuple or not 2 <= len(self.points) <= LIMIT:
            raise ValueError("Prévoir de 2 à 64 points dans une même couche.")
        for row in self.points:
            if (type(row) is not Point or type(row.shape) is not str or row.shape not in SHAPES
                    or any(type(v) is not int for v in (row.pan, row.tilt, row.hold, row.fade))):
                raise ValueError("Coordonnées, temps ou courbe du point incorrects.")
        self.cycles()  # Mêmes bornes et même contrôle de la somme que les motifs unitaires.

    @property
    def period(self):
        return sum(p.hold + p.fade for p in self.points)

    @property
    def cuts(self):
        return sum(p.fade == 0 and (p.pan, p.tilt) != (q.pan, q.tilt)
                   for p, q in zip(self.points, self.points[1:] + self.points[:1]))

    def limits(self, fit=True):
        if not fit:
            minimum = -65535 if self.relative else 0
            return minimum, 65535, minimum, 65535
        x = [p.pan for p in self.points]
        y = [p.tilt for p in self.points]
        return min(x), max(x), min(y), max(y)

    def cycles(self):
        return tuple(Cycle(tuple(p.step(axis) for p in self.points), self.relative)
                     for axis in ("pan", "tilt"))

    @classmethod
    def starter(cls, relative):
        a, b = (-14000, 14000) if relative else (18768, 46768)
        return cls(tuple(Point(x, y, 0, 1000, "SINE")
                         for x, y in ((a, b), (b, b), (b, a), (a, a))), relative)

    @classmethod
    def from_pair(cls, pair):
        a, b = pair.pan, pair.tilt
        if not a.steps or not b.steps or a.relative != b.relative or len(a.steps) != len(b.steps):
            raise ValueError("Il faut deux motifs occupés, de même couche et de même nombre de pas.")
        points = []
        for i, (p, t) in enumerate(zip(a.steps, b.steps), 1):
            if p[1:] != t[1:]:
                raise ValueError(f"Pas {i} différent. Maintien, fondu et courbe doivent coïncider sur les deux axes.")
            points.append(Point(p.level, t.level, p.hold, p.fade, p.shape))
        return cls(tuple(points), a.relative)

    def reversed(self):
        # Garder le premier repère, les maintiens aux sommets et les fondus sur leurs arêtes.
        result = []
        for j in range(len(self.points)):
            p, q = self.points[-j], self.points[-j-1]
            if not p.hold and not q.fade:
                raise ValueError("Inversion impossible. Un point perdrait toute sa durée.")
            result.append(replace(p, fade=q.fade, shape={"IN": "OUT", "OUT": "IN"}.get(q.shape, q.shape)))
        return Loop(tuple(result), self.relative)


@dataclass(frozen=True)
class Plane:
    x: float
    y: float
    cx: float
    cy: float
    scale: float
    low: int

    @classmethod
    def create(cls, loop, width, height, fit):
        a, b, c, d = loop.limits(fit)
        scale = min(max(1, width-68)/max(2, b-a), max(1, height-64)/max(2, d-c))
        return cls(width/2, height/2, (a+b)/2, (c+d)/2, scale, -65535 if loop.relative else 0)

    def xy(self, pan, tilt):
        return self.x + (pan-self.cx)*self.scale, self.y - (tilt-self.cy)*self.scale

    def point(self, x, y):
        a = round(self.cx + (x-self.x)/self.scale)
        b = round(self.cy - (y-self.y)/self.scale)
        if self.low <= a <= 65535 and self.low <= b <= 65535:
            return a, b


def draw_edges(canvas, points, xy, selected=None):
    """Les deux axes partagent exactement le même poids, donc chaque fondu est un segment."""
    for i, p in enumerate(points):
        q = points[(i+1) % len(points)]
        a, b = xy(p.pan, p.tilt), xy(q.pan, q.tilt)
        dist = hypot(a[0]-b[0], a[1]-b[1])
        if dist < 1:
            continue
        mark = i == selected
        color = (LIVE if mark else "#61adbf") if p.fade else GOLD
        canvas.create_line(a, b, width=3 if mark else 2, fill=color,
                           dash=() if p.fade else (4, 5), tags="edge" if p.fade else "cut")
        # Ne pas dessiner de flèche continue sur un saut entre deux positions.
        if p.fade and dist >= 30:
            u = .54 if len(points) != 2 else .72
            x, y = a[0]+(b[0]-a[0])*u, a[1]+(b[1]-a[1])*u
            canvas.create_line(a, (x, y), width=2, fill=color, arrow="last", arrowshape=(7, 9, 4))


def label(parent, title="", color=INK, size=13, **kwargs):
    return _label(parent, title, color, -size, anchor="w", **kwargs)


def enable(widget, available):
    widget.state(["!disabled" if available else "disabled"])


@dataclass(frozen=True)
class Drag:
    plane: Plane
    loop: Loop
    index: int
    start: tuple
    offset: tuple
    insert: bool


class Editor:
    """Un tracé de travail en mémoire. Seul Garder le tracé le restitue à la fenêtre mère."""

    def __init__(self, host, loop):
        self.host = host
        self.win = w = tk.Toplevel(host.win, bg=BG, padx=12, pady=8)
        w.title("GrandFA   /   Points libres   ·   brouillon local")
        w.geometry("982x656")
        w.minsize(930, 600)
        self.loop, self.index = loop, 0
        self.source = None
        self.past, self.future = deque(maxlen=LIMIT), deque(maxlen=LIMIT)
        self.closed = self.syncing = self.fit = self.inserting = False
        self.drag = self.ghost = self.redraw = self.plane = None
        self.form = {key: tk.StringVar(w) for key in KEYS}
        self.probe = tk.StringVar(w, "0")
        self.build()
        for var in self.form.values():
            watch_write(w, var, self.changed)
        watch_write(w, self.probe, self.queue)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Escape>", self.close)
        w.bind("<Unmap>", self.lost)
        w.bind("<FocusOut>", self.lost)
        w.bind("<Deactivate>", self.abort_drag)
        self.refresh()
        self.say("Déplacer un point ou modifier sa ligne. Le dernier fondu rejoint le premier point.")

    def build(self):
        bar = _row(self.win)
        self.header = label(bar, color=LIVE, size=16, width=1)
        self.header.pack(side="left", fill="x", expand=True)
        self.tools = [
            _button(bar, "Carré absolu", lambda: self.starter(False)),
            _button(bar, "Carré relatif", lambda: self.starter(True)),
            _button(bar, "Reprendre la paire", self.load),
        ]
        self.undo_button = _button(bar, "Annuler", self.undo)
        self.redo_button = _button(bar, "Rétablir", self.redo)
        footer = _row(self.win)
        footer.pack_configure(side="bottom")
        self.hint = label(footer, color=DIM, width=1, wraplength=510, height=3, justify="left")
        self.hint.pack(side="left", fill="x", expand=True)
        self.hint.bind("<Configure>", lambda e: self.hint.configure(wraplength=max(230, e.width-5)))
        _button(footer, "Fermer sans garder", self.close)
        self.keep_button = _button(footer, "Garder le tracé", self.keep)
        label(self.win, "BROUILLON LOCAL   ·   Garder le tracé revient à la préparation. Aucun ordre envoyé.",
              LIVE).pack(side="bottom", fill="x")
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=4)
        body.columnconfigure(0, weight=3, minsize=345)
        body.columnconfigure(1, weight=1, minsize=490)
        body.rowconfigure(0, weight=1)
        plane = tk.Frame(body, bg=PANEL, padx=8, pady=6)
        plane.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        edit = tk.Frame(body, bg=PANEL, padx=8, pady=6)
        edit.grid(row=0, column=1, sticky="nsew")
        self._plot_area(plane)
        self._table_area(edit)

    def _plot_area(self, box):
        top = _row(box)
        self.mode = label(top, size=14, width=1)
        self.mode.pack(side="left", fill="x", expand=True)
        self.add_button = _button(top, "Ajouter au clic", self.insert_mode)
        self.fit_button = _button(top, "Cadrer", self.zoom)
        self.result = label(box, color=LIVE, height=3, width=1, justify="left")
        self.result.pack(side="bottom", fill="x")
        bar = _row(box)
        bar.pack_configure(side="bottom")
        label(bar, "Sonde (ms)", DIM).pack(side="left", padx=(0, 4))
        self.time = ttk.Entry(bar, textvariable=self.probe, width=10, justify="right")
        self.time.pack(side="left", ipady=3)
        self.slider = ttk.Scale(bar, orient="horizontal", length=52, from_=0, to=1000, command=self.slide)
        self.seek_button = _button(bar, "Au point", self.seek)
        self.seek_button.pack_configure(side="right")
        self.slider.pack(side="left", expand=True, fill="x", padx=5)
        self.timing = label(box, color=DIM, height=2, width=1, justify="left")
        self.timing.pack(side="bottom", fill="x", pady=(4, 0))
        self.canvas = c = tk.Canvas(box, width=230, height=190, bg=FIELD, highlightthickness=0)
        c.pack(fill="both", expand=True)
        c.bind("<Configure>", self.resize)
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<B1-Motion>", self.move)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<Leave>", self.abort_drag)

    def _table_area(self, box):
        self.point_label = label(box, size=14, width=1)
        self.point_label.pack(fill="x", pady=(2, 6))
        form = tk.Frame(box, bg=PANEL)
        form.pack(side="bottom", fill="x")
        row = _row(form)
        self.insert_button = _button(row, "Insérer", self.insert, True)
        self.drop_button = _button(row, "Retirer", self.drop, True)
        self.earlier = _button(row, "↑", lambda: self.shift(-1), True)
        self.later = _button(row, "↓", lambda: self.shift(1), True)
        self.reverse_button = _button(row, "Inverser", self.reverse, True)
        self.fields = {}
        for group in ((("pan", "PAN"), ("tilt", "TILT")),
                      (("hold", "Maintien (ms)"), ("fade", "Fondu (ms)"), ("shape", "Courbe"))):
            row = _row(form)
            for i, (key, title) in enumerate(group):
                row.grid_columnconfigure(i, weight=1)
                label(row, title, DIM).grid(row=0, column=i, sticky="ew")
                if key == "shape":
                    entry = ttk.Combobox(row, textvariable=self.form[key], state="readonly",
                                         values=tuple(CURVES), width=11)
                else:
                    entry = ttk.Entry(row, textvariable=self.form[key], justify="right", width=11)
                    entry.bind("<Return>", self.apply)
                    entry.bind("<KP_Enter>", self.apply)
                entry.grid(row=1, column=i, sticky="ew", ipady=3, padx=(0, 4))
                self.fields[key] = entry
        row = _row(form)
        self.reset_button = _button(row, "Rétablir les champs", self.reset_form, True)
        self.apply_button = _button(row, "Valider le point", self.apply, True)
        area = tk.Frame(box, bg=PANEL)
        area.pack(fill="both", expand=True, pady=(0, 4))
        style = ttk.Style(self.win)
        style.configure("MotionPoints.Treeview", rowheight=32, font=("Helvetica", -13))
        style.configure("MotionPoints.Treeview.Heading", font=("Helvetica", -12, "bold"))
        self.table = t = ttk.Treeview(area, columns=("index",)+KEYS, show="headings", height=4,
                                      selectmode="browse", style="MotionPoints.Treeview")
        for i, (title, width) in enumerate(HEADERS):
            t.heading(i, text=title)
            t.column(i, width=width, anchor="center" if not i or i == 5 else "e", minwidth=30)
        bar = ttk.Scrollbar(area, command=t.yview, orient="vertical")
        t.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        t.bind("<<TreeviewSelect>>", self.selected)

    @property
    def dirty(self):
        return tuple(v.get() for v in self.form.values()) != self.loop.points[self.index].fields()

    def say(self, text, color=DIM):
        if not self.closed:
            self.hint.configure(text=text, fg=color)

    def controls(self):
        blocked = self.dirty or self.drag is not None
        rows = len(self.loop.points)
        for widget in (*self.tools, self.reverse_button, self.keep_button, self.fit_button):
            enable(widget, not blocked)
        enable(self.undo_button, self.past and not blocked)
        enable(self.redo_button, self.future and not blocked)
        enable(self.earlier, not blocked and self.index > 0)
        enable(self.later, not blocked and self.index+1 < rows)
        enable(self.drop_button, not blocked and rows > 2)
        for widget in self.add_button, self.insert_button:
            enable(widget, not blocked and rows < LIMIT)
        self.add_button.configure(text="Annuler l’ajout" if self.inserting else "Ajouter au clic")
        enable(self.reset_button, self.dirty)
        enable(self.apply_button, self.dirty)
        for field in self.fields.values():
            enable(field, not self.drag)

    def changed(self, *_):
        if self.syncing or self.closed:
            return
        self.inserting = False
        self.controls()
        self.say("Valider le point avant de poursuivre, ou rétablir les champs." if self.dirty else
                 "Champs conformes au tracé local.", GOLD if self.dirty else DIM)

    def refresh(self):
        self.inserting = False
        rows = self.loop.points
        self.table.delete(*self.table.get_children())
        for i, p in enumerate(rows):
            self.table.insert("", "end", iid=str(i), values=(i+1, *p.fields()))
        self.header.configure(text=f"Points libres   ·   {len(rows)} / {LIMIT}")
        self.mode.configure(text="Relatif" if self.loop.relative else "Absolu")
        self.axes = self.loop.cycles()
        self.select(self.index)

    def select(self, index):
        self.index = index
        t, key = self.table, str(index)
        if t.selection() != (key,):
            t.selection_set(key)
        t.focus(key)
        t.see(key)
        start = 0 if not index else self.axes[0].ends[index-1] // 36000
        self.point_label.configure(text=f"Point {index+1}    →    {1 + (index+1) % len(self.loop.points)}"
                                  f"      ·      début à {start} ms")
        self.reset_form()

    def selected(self, _event):
        if self.closed:
            return
        sel = self.table.selection()
        if not sel or sel == (str(self.index),):
            return
        if self.drag or self.dirty:
            self.table.selection_set(str(self.index))
            self.table.focus(str(self.index))
            self.table.see(str(self.index))
        else:
            self.inserting = False
            self.select(int(sel[0]))

    def reset_form(self):
        self.syncing = True
        try:
            for var, value in zip(self.form.values(), self.loop.points[self.index].fields()):
                var.set(value)
        finally:
            self.syncing = False
        self.controls()
        self.queue()
        self.say("Le maintien précède le fondu vers le point suivant. Un fondu nul provoque un saut.")

    def ready(self):
        return not self.closed and not self.drag and not self.dirty

    def change(self, points, index, relative=None, *, source=...):
        if self.closed or self.drag:
            return
        try:
            updated = Loop(tuple(points), self.loop.relative if relative is None else relative)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        if source is ...:
            source = self.source
        if self.loop != updated or self.source != source:
            self.past.append((self.loop, self.index, self.source))
            self.future.clear()
            self.loop, self.source = updated, source
        self.index = index
        self.refresh()
        self.say("Brouillon modifié. Annuler et Rétablir n’agissent que dans cette fenêtre.", LIVE)

    def undo(self):
        self.restore(self.past, self.future)

    def redo(self):
        self.restore(self.future, self.past)

    def restore(self, source, target):
        if self.ready() and source:
            target.append((self.loop, self.index, self.source))
            self.loop, self.index, self.source = source.pop()
            self.refresh()
            timing = self.source and self.source[1]
            self.say("Étape locale retrouvée. " + (timing.label() if timing else "Réglages de la fenêtre mère conservés."))

    def starter(self, relative):
        if self.ready():
            self.change(Loop.starter(relative).points, 0, relative, source=None)

    def load(self):
        if not self.ready():
            return
        try:
            loop = self.host.recorded_loop()
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        source = self.host.point_source()
        self.change(loop.points, 0, loop.relative, source=source)
        timing = source[1]
        if timing is None:
            self.say("Pas seuls. Affectations indisponibles. Vérifier phase, écart et horloge dans Trajectoires.", GOLD)
        else:
            self.say(f"{timing.label()}. Garder le tracé pour reprendre ces réglages dans Trajectoires.", LIVE)

    def apply(self, _event=None):
        if not self.closed and not self.drag and self.dirty:
            f = {k: v.get() for k, v in self.form.items()}
            try:
                if f["shape"] not in CURVES:
                    raise ValueError("Choisir une courbe dans la liste.")
                point = Point(level(f["pan"], self.loop.relative), level(f["tilt"], self.loop.relative),
                              number(f["hold"], "Maintien", 0, U32), number(f["fade"], "Fondu", 0, U32),
                              CURVES[f["shape"]])
                self.replace_point(point)
            except ValueError as exc:
                self.say(str(exc), ERROR)
        return "break"

    def replace_point(self, point):
        points = list(self.loop.points)
        points[self.index] = point
        self.change(points, self.index)

    def insert(self, xy=None):
        if self.ready() and len(self.loop.points) < LIMIT:
            points = list(self.loop.points)
            p, q = points[self.index], points[(self.index+1) % len(points)]
            if xy is None:
                xy = nearest(p.pan+q.pan, 2), nearest(p.tilt+q.tilt, 2)
            points.insert(self.index+1, replace(p, pan=xy[0], tilt=xy[1]))
            self.change(points, self.index+1)

    def drop(self):
        if self.ready() and len(self.loop.points) > 2:
            result = list(self.loop.points)
            result.pop(self.index)
            self.change(result, min(self.index, len(result)-1))

    def shift(self, delta):
        i, j = self.index, self.index + delta
        if self.ready() and 0 <= j < len(self.loop.points):
            result = list(self.loop.points)
            result[i], result[j] = result[j], result[i]
            self.change(result, j)

    def reverse(self):
        if not self.ready():
            return
        try:
            self.change(self.loop.reversed().points, (-self.index) % len(self.loop.points))
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def insert_mode(self):
        if self.ready() and len(self.loop.points) < LIMIT:
            self.inserting = not self.inserting
            self.controls()
            self.say("Toucher la grille pour insérer après le point sélectionné, avec ses propres temps et courbe."
                     if self.inserting else "Ajout au clic désactivé.", GOLD if self.inserting else DIM)

    def resize(self, _event):
        self.abort_drag()
        self.queue()

    def zoom(self):
        if self.ready():
            self.fit = not self.fit
            self.fit_button.configure(text="Plage entière" if self.fit else "Cadrer")
            self.queue()

    def lost(self, event):
        if event.widget is self.win:
            self.abort_drag()

    def abort_drag(self, _event=None):
        if self.drag and not self.closed:
            self.drag = self.ghost = None
            self.inserting = False
            self.controls()
            self.queue()
            self.say("Geste interrompu. Le brouillon reste inchangé.", GOLD)

    def press(self, event):
        self.abort_drag()
        if not self.ready() or not self.plane:
            return "break"
        if self.redraw is not None:
            # Ne pas saisir une position sur le cadrage du tracé précédent.
            self.win.after_cancel(self.redraw)
            self.draw()
        self.canvas.focus_set()
        x, y = event.x, event.y
        if self.inserting:
            if self.plane.point(x, y) is None:
                self.say("Choisir une position dans le cadre de commande.", GOLD)
                return "break"
            dx = dy = 0
        else:
            def proximity(i):
                p = self.loop.points[i]
                a, b = self.plane.xy(p.pan, p.tilt)
                return hypot(x-a, y-b), i != self.index, i, a-x, b-y

            distance, _, i, dx, dy = min(map(proximity, range(len(self.loop.points))))
            if distance > 16:
                self.say("Saisir un point en le touchant. Utiliser Ajouter au clic pour en insérer un autre.")
                return "break"
            self.select(i)
        self.drag = Drag(self.plane, self.loop, self.index, (x, y), (dx, dy), self.inserting)
        self.controls()
        self.move(event)
        return "break"

    def move(self, event):
        d = self.drag
        if not d or self.closed:
            return
        x, y = event.x, event.y
        if (self.loop is not d.loop or self.index != d.index or self.dirty or x < 0 or y < 0
                or x >= self.canvas.winfo_width() or y >= self.canvas.winfo_height()):
            self.abort_drag()
            return
        self.ghost = d.plane.point(x+d.offset[0], y+d.offset[1])
        if self.ghost:
            a, b = self.ghost
            self.say(f"PAN {a}   ·   TILT {b}   /   Relâcher pour valider dans le brouillon.", LIVE)
        else:
            self.say("Hors de la plage de commande. Aucun point ne sera déplacé.", GOLD)
        self.queue()

    def release(self, event):
        self.move(event)
        d, xy = self.drag, self.ghost
        if not d or self.closed:
            return
        self.drag = self.ghost = None
        self.inserting = False
        self.controls()
        if xy is not None:
            if d.insert:
                self.insert(xy)
            elif hypot(event.x-d.start[0], event.y-d.start[1]) >= 3:
                self.replace_point(replace(self.loop.points[self.index], pan=xy[0], tilt=xy[1]))
            else:
                self.say(f"Point {self.index+1} sélectionné. Déplacer sur la grille ou modifier les champs.")
        self.queue()

    def slide(self, value):
        if not self.syncing and not self.closed:
            self.probe.set(str(nearest(round(float(value))*self.loop.period, 1000)))

    def seek(self):
        if not self.closed:
            self.probe.set(str(sum(p.hold+p.fade for p in self.loop.points[:self.index])))

    def queue(self, *_):
        if not self.closed and self.redraw is None:
            self.redraw = self.win.after_idle(self.draw)

    def draw(self):
        self.redraw = None
        if self.closed:
            return
        canvas = self.canvas
        canvas.delete("all")
        w, h = max(160, canvas.winfo_width()), max(120, canvas.winfo_height())
        self.plane = plane = self.drag.plane if self.drag else Plane.create(self.loop, w, h, self.fit)
        a, b, c, d = self.loop.limits(self.fit)
        left, top = plane.xy(a, d)
        right, bottom = plane.xy(b, c)
        for k in range(9):
            x, y = left + k*(right-left)/8, top + k*(bottom-top)/8
            color = "#47606c" if k == 4 else "#24383f"
            canvas.create_line(x, 24, x, h-24, fill=color)
            canvas.create_line(12, y, w-12, y, fill=color)
        canvas.create_rectangle(left, top, right, bottom, outline="#526571")
        small = ("Helvetica", -12, "bold")
        for x, y, text, anchor in ((6, 11, f"TILT {d}", "w"), (6, h-11, f"TILT {c}", "w"),
                                   (w-6, 11, f"PAN {a} → {b}", "e")):
            canvas.create_text(x, y, text=text, font=small, anchor=anchor, fill=DIM)
        draw_edges(canvas, self.loop.points, plane.xy, self.index)
        clip = self.loop.cuts
        self.timing.configure(text=f"Tour {self.loop.period} ms   ·   Départ au point 1\n"
                              + (f"Sauts instantanés {clip}   ·   pointillés" if clip else
                                 "Chaque flèche indique un fondu."), fg=GOLD if clip else DIM)
        for i in (*[k for k in range(len(self.loop.points)) if k != self.index], self.index):
            p = self.loop.points[i]
            x, y = plane.xy(p.pan, p.tilt)
            chosen = i == self.index
            r = 8 if chosen else 5
            color = LIVE if chosen else INK
            canvas.create_oval(x-r, y-r, x+r, y+r, fill=color if chosen else FIELD, outline=color,
                               width=2, tags="vertex")
            if chosen or not i or len(self.loop.points) <= 12:
                canvas.create_text(x-11 if x>w*.7 else x+11, y-12 if y>h/2 else y+12, text=str(i+1),
                                   anchor="e" if x>w*.7 else "w", font=small, fill=color)
        if self.drag and self.ghost:
            x, y = plane.xy(*self.ghost)
            old = self.loop.points[self.index]
            p = old if self.drag.insert else self.loop.points[self.index-1]
            q = self.loop.points[(self.index+1) % len(self.loop.points)]
            canvas.create_line(plane.xy(p.pan, p.tilt), (x, y), plane.xy(q.pan, q.tilt),
                               dash=(3, 3), fill=LIVE, tags="ghost")
            canvas.create_oval(x-9, y-9, x+9, y+9, outline=LIVE, width=2)
        try:
            t = number(self.probe.get(), "Sonde en millisecondes", 0, U64)
            pan, tilt = (axis.sample(t) for axis in self.axes)
            first = self.axes[0]
            at = t % self.loop.period
            i = bisect_right(first.ends, at * 36000)
            outgoing = self.loop.points[i]
            following = (i + 1) % len(self.loop.points) + 1
            stage = (f"Maintien au point {i+1}" if at < first.ends[i]//36000-outgoing.fade else
                     f"Fondu {i+1} → {following}")
            x, y = plane.xy(pan, tilt)
            canvas.create_oval(x-11, y-11, x+11, y+11, outline="#89bdff", width=3, tags="probe")
            self.result.configure(text=f"PAN {pan}   ·   TILT {tilt}\n{stage}   ·   {at} ms\n"
                                  "Tour local à 100 %   ·   sans phase ni écart", fg=LIVE)
            self.syncing = True
            self.slider.set(1000 if t == self.loop.period else 1000 * (t % self.loop.period) / self.loop.period)
        except ValueError:
            self.result.configure(text="Sonde invalide. Indiquer un nombre entier\nde millisecondes, positif ou nul.", fg=ERROR)
        finally:
            self.syncing = False

    def keep(self):
        if self.ready():
            self.host.use_points(self, self.loop)

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)

    def close(self, _event=None, *, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.redraw is not None:
            self.win.after_cancel(self.redraw)
        self.drag = self.ghost = self.redraw = None
        self.past.clear()
        self.future.clear()
        self.source = None
        self.host.points_finished(self)
        if destroy:
            self.win.destroy()
        return "break"
