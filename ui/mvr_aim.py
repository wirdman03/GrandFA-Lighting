"""Contrôle de pointage sur l'inspection MVR immuable, sans fichier ni moteur."""
from collections import Counter
from dataclasses import dataclass
import math
import queue
import threading
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import profiles
    from .exchange import Fixture, NO_FOCUS
    from .gdtf_cells import IDENTITY, PixelBreak, _checked_matrix, _compose
    from .gridview import watch_write
    from .scene3d import validate as validate_pose
    from .scene_aim import AXES, channels, draw_plan, solve
    from .scene_optics import (AMBER, BG, GREEN, INK, MUTED, PANEL, SKY, Model,
                               decimal, fmt, standard, validate as validate_model)
    from .scene_render import inside
else:
    import profiles
    from exchange import Fixture, NO_FOCUS
    from gdtf_cells import IDENTITY, PixelBreak, _checked_matrix, _compose
    from gridview import watch_write
    from scene3d import validate as validate_pose
    from scene_aim import AXES, channels, draw_plan, solve
    from scene_optics import (AMBER, BG, GREEN, INK, MUTED, PANEL, SKY, Model,
                              decimal, fmt, standard, validate as validate_model)
    from scene_render import inside


FILE, DEFAULT, CUSTOM = "Bornes GDTF", "Modèle standard", "Courses saisies"
SOURCES = (FILE, DEFAULT, CUSTOM)
HIT, MISS, OUT, UNKNOWN, EMPTY = "Dans le seuil", "Écart", "Hors course", "À vérifier", "Sans cible"
STATUS = (HIT, MISS, OUT, UNKNOWN, EMPTY)
ALL = "Tous"
TOL = 1e-5


@dataclass(frozen=True)
class Plan:
    first: int = 1
    keep: bool = False
    issue: str = ""


@dataclass(frozen=True)
class Settings:
    source: str = FILE
    tolerance: float = 10  # mm
    pan: tuple = (-135, 135)
    tilt: tuple = (-35, 35)

    def check(self):
        if self.source not in SOURCES:
            raise ValueError("Choisir une source de courses.")
        if not .1 <= self.tolerance <= 1000:
            raise ValueError("Choisir un seuil entre 0,1 et 1 000 mm.")
        if self.source == CUSTOM:
            validate_model("WASH", Model(self.pan, self.tilt, standard("WASH").opening)._asdict())


@dataclass(frozen=True, slots=True)
class Result:
    status: str
    reason: str
    ids: tuple = ()
    line: Fixture | None = None
    pose: tuple = ()
    model: Model | None = None
    solutions: tuple = ()


def _rigid(matrix, where):
    """Une translation et une rotation directe, sans échelle ni réflexion."""
    u, v, w, _ = _checked_matrix(matrix)
    if any(abs(math.hypot(*row)-1) > TOL for row in (u, v, w)):
        raise ValueError(f"{where} · axe nul ou mise à l’échelle non représentable.")
    if any(abs(sum(i*j for i, j in zip(a, b))) > TOL for a, b in ((u, v), (u, w), (v, w))):
        raise ValueError(f"{where} · cisaillement, axes non orthogonaux.")
    normal = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
    if sum(x*y for x, y in zip(normal, w)) <= 0:
        raise ValueError(f"{where} · repère réfléchi, sens des axes inconnu.")


def mounting(matrix):
    """Même projection de −Z que engine/scenery.rs, en refusant les pertes."""
    _rigid(matrix, "Pose mondiale")
    u, v, w, pos = matrix
    yaw = math.atan2(-w[0], w[1]) if w[0] or w[1] else 0.
    tilt = math.atan2(math.hypot(*w[:2]), w[2])
    if math.degrees(tilt) > 45+1e-10:
        raise ValueError("Montage incliné de plus de 45°. La scène le plafonnerait à 45°.")
    c, s, ca, sa = math.cos(yaw), math.sin(yaw), math.cos(tilt), math.sin(tilt)
    # sceneio._mount ne peut rétablir que ces trois vecteurs à partir de
    # l'azimut et de l'inclinaison, y compris l'azimut nul à la verticale.
    basis = (c, s, 0.), (-s*ca, c*ca, -sa), (-s*sa, c*sa, ca)
    if any(abs(x-y) > TOL for a, b in zip((u, v, w), basis) for x, y in zip(a, b)):
        raise ValueError("Roulis ou orientation autour de la verticale perdue dans la vue de scène.")
    try:
        return validate_pose((*pos, math.degrees(yaw), min(45., math.degrees(tilt))))
    except ValueError as exc:
        raise ValueError("Tête hors plateau. X ±8 m, Y ±5 m, hauteur de 0,5 à 7 m. Aucun repli.") from exc


def _pose(body, line):
    # Conteneurs et corps en mm, puis seulement la cellule en mètres.
    world = IDENTITY
    for parent in body.parents:
        _rigid(parent.matrix_source, f"Parent {parent.kind}")
        world = _compose(world, parent.matrix_source)
    _rigid(body.matrix_source, "Appareil")
    world = _compose(world, body.matrix_source)
    world = (*world[:3], tuple(v/1000 for v in world[3]))
    if world != body.matrix_m:
        raise ValueError("Le placement du corps ne correspond plus à ses parents.")
    if section := line.cell or line.dmx_break:
        _rigid(section.matrix_m, "Bloc GDTF")
        world = _compose(world, section.matrix_m)
    if world != line.matrix_m:
        raise ValueError("La pose du bloc diffère du placement prévu à l’import.")
    return mounting(world)


def _controller(lines):
    rows = [f for f in lines if any(a in profiles.parse(f.profile) for a in AXES)]
    if not rows:
        raise ValueError("Aucun canal PAN ou TILT dans le mode. Aucun code de pointage disponible.")
    if len(rows) > 1:
        raise ValueError("Plusieurs blocs portent les axes. Impossible d’associer la cible à une seule tête.")
    return rows[0]


def _model(item, line, settings):
    layout = profiles.parse(line.profile)
    template = standard(line.profile)
    angles = {}
    missing = []
    shifts = set()
    for name in AXES:
        matches = [ch for ch in item.channels if ch.target == name]
        if name not in layout and not matches:
            continue
        if len(matches) != 1 or name not in layout:
            raise ValueError(f"{name} · correspondance de canal absente ou ambiguë.")
        channel = matches[0]
        if (len(channel.ranges) != 1 or channel.ranges[0].wheel or channel.ranges[0].first
                or channel.ranges[0].last != 2**channel.bits-1):
            raise ValueError(f"{name} · canal à plages multiples ou non continu. Modèle linéaire indisponible.")
        if len(channel.offsets) != len(layout[name]):
            raise ValueError(f"{name} · résolution du bloc incohérente.")
        section = line.dmx_break
        if isinstance(section, PixelBreak):
            if channel.dmx_break != str(section.number) or channel.geometry != section.name:
                raise ValueError(f"{name} · pixel ou break différent du contrôleur retenu.")
            shifts.update(effective - local - section.offset + 1
                          for effective, local in zip(channel.offsets, layout[name]))
        else:
            if section and channel.dmx_break != str(section.index):
                raise ValueError(f"{name} · break différent du contrôleur retenu.")
            base = line.address if section else item.fixture.address
            shifts.update(line.address-base+r-l for l, r in zip(channel.offsets, layout[name]))
        if settings.source == FILE:
            if channel.degrees is None:
                missing.append(name)
            else:
                angles[name] = channel.degrees
        elif settings.source == CUSTOM:
            angles[name] = settings.pan if name == "PAN" else settings.tilt
        else:
            angles[name] = getattr(template, name.lower())
    if len(shifts) != 1 or min(shifts) < 0 or (not line.cell or not line.cell.index) and shifts != {0}:
        raise ValueError("Offsets des axes incompatibles avec ceux du bloc physique.")
    if missing:
        raise ValueError(" et ".join(missing)+" sans bornes GDTF simples en degrés. "
                         "Choisir explicitement un modèle pour simuler.")
    model = Model(angles.get("PAN", ()), angles.get("TILT", ()), template.opening)
    try:
        return validate_model(line.profile, model._asdict())
    except ValueError as exc:
        raise ValueError(f"Courses non représentables. {exc}") from exc


def evaluate(item, lines, settings):
    """Un seul bilan par appareil MVR, même avec des dizaines de cellules."""
    ids = (lines[0].ident, lines[-1].ident)
    if not item.focus:
        return Result(EMPTY if item.focus_warning == NO_FOCUS else UNKNOWN,
                      item.focus_warning or "Cible non résolue.", ids)
    line, pose = None, ()
    try:
        line = _controller(lines)
        pose = _pose(item.fixture, line)
        model = _model(item, line, settings)
    except (ValueError, OverflowError) as exc:
        return Result(UNKNOWN, str(exc), ids, line, pose)
    target = item.focus.position_m
    if target == pose[:3]:
        return Result(UNKNOWN, "Le point et la tête coïncident. Direction indéterminée.", ids, line, pose, model)
    fixture = (line.ident, line.address, line.profile)
    try:
        options = solve(pose, fixture, model, target)
    except ValueError as exc:
        return Result(OUT, str(exc), ids, line, pose, model)
    # Aucune trame dans une archive. Priorité à l'impact intérieur le plus
    # proche de la cible, puis à la course depuis le milieu représentable.
    ordered = tuple(sorted(options, key=lambda s: (not inside(s.impact), s.miss, s.travel2)))
    best = ordered[0]
    if not inside(best.impact):
        status, reason = MISS, "Tous les impacts sortent du plateau après arrondi."
    elif 1000*best.miss > settings.tolerance:
        status, reason = MISS, "Aucun impact intérieur dans la tolérance après arrondi DMX."
    else:
        status, reason = HIT, "Au moins une orientation atteint le seuil dans ce modèle."
    return Result(status, reason, ids, line, pose, model, ordered)


def assess(report, plan=Plan(), settings=Settings(), *, stop=None, progress=None):
    """Rejouer la préparation exacte du lot, sans utiliser le pupitre."""
    if not report.scene or not 1 <= len(report.items) <= 1024:
        raise ValueError("Inspection attendue de 1 à 1 024 appareils MVR.")
    settings.check()
    if stop and stop.is_set():
        return None
    try:
        if plan.issue:
            raise ValueError(plan.issue)
        entries = report.fixtures(plan.first, preserve_ids=plan.keep)
    except ValueError as exc:
        return tuple(Result(UNKNOWN, item.error or f"Lot bloqué · {exc}") for item in report.items)
    rows = []
    cursor = 0
    for n, item in enumerate(report.items, 1):
        if stop and stop.is_set():
            return None
        end = cursor+max(1, len(item.blocks))
        rows.append(evaluate(item, entries[cursor:end], settings))
        cursor = end
        if progress and n % 64 == 0:
            progress(n)
    return tuple(rows)


def _worker(report, plan, settings, stop, replies):
    """Les arguments du fil ne contiennent ni fenêtre, ni rappel Tk, ni Desk."""
    try:
        rows = assess(report, plan, settings, stop=stop, progress=replies.put)
        if rows is not None and not stop.is_set():
            replies.put(rows)
    except Exception as exc:
        if not stop.is_set():
            note = str(exc) if isinstance(exc, ValueError) else "Relire la scène et vérifier les paramètres."
            replies.put(f"Calcul interrompu · {note}")


def _ids(row):
    if not row.ids:
        return "—"
    a, b = row.ids
    return str(a) if a == b else f"{a}–{b}"


def _xyz(point):
    return "   ".join(f"{axis} {fmt(v)}" for axis, v in zip("XYZ", point))+" m"


def _course(pair):
    return " → ".join(fmt(v)+"°" for v in pair) if pair else "fixe au montage"


def _matches(item, row, query):
    if not query:
        return True
    f = item.fixture
    if query.isascii() and query.isdecimal() and len(query) <= 5:
        if row.ids and row.ids[0] <= int(query) <= row.ids[1]:
            return True
        return bool(f and query in (f.original_numeric_id, f.original_id))
    words = [item.name, item.mode, row.reason]
    if item.focus:
        words += [item.focus.name, item.focus.uuid]
    if f:
        words += [f.original_numeric_id, f.original_id, f.source, f"U{f.universe}.{f.address}"]
    if row.line:
        words.append(f"U{row.line.universe}.{row.line.address}")
        if row.line.cell:
            words.append(row.line.cell.name)
        if row.line.dmx_break:
            words.append(row.line.dmx_break.name)
    return any(query in word.casefold() for word in words)


class MvrAim:
    """La fenêtre ne reçoit ni chemin de fichier, ni référence au pupitre."""
    def __init__(self, parent, report, first, keep, issue, selected=0):
        self.report = report
        self.plan = Plan(first, keep, issue)
        self.window = win = tk.Toplevel(parent, bg=BG, padx=12, pady=9)
        win.title("GrandFA   /   Pointage MVR avant import")
        win.minsize(884, 568)
        win.geometry(f"{max(884, min(980, win.winfo_screenwidth()-44))}x"
                     f"{max(568, min(625, win.winfo_screenheight()-94))}")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        win.bind("<Destroy>", self.destroyed)
        self.index = selected
        self.option = 0
        self.closed = False
        self.rows = self.visible = ()
        self.settings = self.stop = self.replies = self.timer = self.filter_timer = None
        self.build()
        self.run()

    def build(self):
        def label(parent, text="", color=INK, size=13, **kw):
            return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=("Helvetica", -size, "bold"),
                            anchor="w", justify="left", borderwidth=0, padx=0, pady=0, **kw)

        def button(parent, title, call):
            return ttk.Button(parent, text=title, command=call, style="Visée.TButton", width=0)

        def lines(parent, count):
            box = tk.Frame(parent, bg=SKY)
            box.pack(fill="both", expand=True)
            widget = tk.Listbox(box, font=("Helvetica", -13), height=count, width=1,
                                activestyle="none", exportselection=False, bg=SKY, fg=INK,
                                selectbackground="#205b57", selectforeground=INK, borderwidth=0,
                                highlightthickness=0)
            x = ttk.Scrollbar(box, orient="horizontal", command=widget.xview)
            y = ttk.Scrollbar(box, orient="vertical", command=widget.yview)
            widget.configure(xscrollcommand=x.set, yscrollcommand=y.set)
            x.pack(side="bottom", fill="x")
            y.pack(side="right", fill="y")
            widget.pack(side="left", fill="both", expand=True)
            return widget

        win = self.window
        ttk.Style(win).configure("Visée.TButton", font=("Helvetica", -13), padding=(4, 2))
        head = tk.Frame(win, bg=BG)
        head.pack(fill="x", pady=(0, 7))
        button(head, "Fermer", self.close).pack(side="right", ipady=5)
        n = len(self.report.items)
        label(head, f"Pointage MVR    /    {n} appareil{'s' if n > 1 else ''}", GREEN, 18).pack(fill="x")
        label(head, "Simulation avant import   ·   Montage mécanique non vérifié   ·   Aucun envoi ni enregistrement",
              MUTED, 12).pack(fill="x", pady=(2, 0))
        bar = tk.Frame(win, bg=PANEL, padx=8, pady=6)
        bar.pack(fill="x")
        bar.columnconfigure(1, weight=1)
        label(bar, "Courses pour toute la scène", MUTED, 12).grid(row=0, column=0, sticky="w")
        self.choice = tk.StringVar(win, FILE)
        self.selector = ttk.Combobox(bar, textvariable=self.choice, values=SOURCES, state="readonly",
                                     font=("Helvetica", -13), width=18)
        self.selector.grid(row=1, column=0, sticky="ew", padx=(0, 7), ipady=4, pady=2)
        self.hypothesis = label(bar, color=AMBER, size=12, height=2, width=1)
        self.custom = tk.Frame(bar, bg=PANEL)
        self.fields = []
        for i, (name, start) in enumerate(zip(("Pan 0", "Pan max", "Tilt 0", "Tilt max"),
                                             ("-135", "135", "-35", "35"))):
            self.custom.columnconfigure(i, weight=1, uniform="limit")
            label(self.custom, name+"   °", MUTED, 12).grid(row=0, column=i, sticky="w")
            var = tk.StringVar(win, start)
            self.fields.append(var)
            ttk.Entry(self.custom, textvariable=var, width=7, font=("Helvetica", -13)).grid(
                row=1, column=i, sticky="ew", padx=(0, 6), ipady=4, pady=2)
        label(bar, "Seuil (mm)", MUTED, 12).grid(row=0, column=2, sticky="w")
        self.tolerance = tk.StringVar(win, "10")
        ttk.Entry(bar, textvariable=self.tolerance, width=7, font=("Helvetica", -13)).grid(
            row=1, column=2, sticky="ew", ipady=4, pady=2, padx=(0, 6))
        self.calculate = button(bar, "Calculer", self.run)
        self.calculate.grid(row=0, column=3, rowspan=2, sticky="ns")
        self.summary = label(win, color=GREEN, width=1)
        self.summary.pack(fill="x", pady=7)
        panels = tk.Frame(win, bg=BG)
        panels.pack(fill="both", expand=True)
        panels.rowconfigure(0, weight=1)
        panels.columnconfigure(0, weight=2, minsize=332)
        panels.columnconfigure(1, weight=3, minsize=480)
        left = tk.Frame(panels, bg=PANEL, padx=8, pady=7)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right = tk.Frame(panels, bg=PANEL, padx=8, pady=7)
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        label(left, "Rechercher un ID, un appareil ou une cible", MUTED, 12).pack(fill="x")
        search = tk.Frame(left, bg=PANEL)
        search.pack(fill="x", pady=(3, 6))
        self.query = tk.StringVar(win)
        self.category = tk.StringVar(win, ALL)
        ttk.Combobox(search, textvariable=self.category, values=(ALL, *STATUS), width=13, state="readonly",
                     font=("Helvetica", -13)).pack(side="right", ipady=4, padx=(5, 0))
        entry = ttk.Entry(search, width=10, textvariable=self.query, font=("Helvetica", -14))
        entry.pack(fill="x", expand=True, ipady=4)
        entry.bind("<Return>", self.filter)
        self.found = label(left, color=MUTED, size=12, width=1)
        self.found.pack(fill="x", side="bottom", pady=(5, 0))
        self.listing = lines(left, 10)
        self.listing.bind("<<ListboxSelect>>", self.select)
        nav = tk.Frame(right, bg=PANEL)
        nav.pack(fill="x")
        self.next = button(nav, "   ›   ", lambda: self.turn(1))
        self.previous = button(nav, "   ‹   ", lambda: self.turn(-1))
        self.next.pack(side="right", ipady=4)
        self.rank = label(nav, color=INK, size=13)
        self.rank.pack(side="right", padx=5)
        self.previous.pack(side="right", ipady=4)
        self.title = label(nav, color=GREEN, size=14, width=1)
        self.title.pack(fill="both", expand=True)
        self.reason = label(right, color=AMBER, size=12, width=1, height=2, wraplength=444)
        self.reason.pack(fill="x", pady=(2, 4))
        self.chart = tk.Canvas(right, width=370, height=122, bg=SKY, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda _: self.diagram())
        label(right, "Croix   cible    ·    Cercle   impact    ·    Ouverture standard illustrative", MUTED, 12).pack(
            fill="x", pady=(3, 4))
        self.details = lines(right, 6)
        for var in (self.choice, self.tolerance, *self.fields):
            watch_write(win, var, self.changed)
        for var in (self.category, self.query):
            watch_write(win, var, self.schedule_filter)
        self.describe_source()

    def describe_source(self):
        if self.choice.get() == CUSTOM:
            self.hypothesis.grid_remove()
            self.custom.grid(row=0, column=1, rowspan=2, sticky="ew")
        else:
            self.custom.grid_remove()
            text = ("Angles déclarés dans le GDTF, interpolation linéaire.\nSans bornes explicites, aucun code proposé."
                    if self.choice.get() == FILE else
                    "Hypothèse de pan ±135° et de tilt ±35°.\nLes courses déclarées dans le fichier sont ignorées.")
            self.hypothesis.configure(text=text)
            self.hypothesis.grid(row=0, column=1, rowspan=2, sticky="ew")

    def set_plan(self, first, keep, issue):
        plan = Plan(first, keep, issue)
        if not self.closed and self.plan != plan:
            self.plan = plan
            self.changed()
            self.summary.configure(text="ID modifiés dans l’aperçu. Vérifier le plan puis relancer le calcul.")

    def changed(self, *_):
        if not self.closed:
            self.describe_source()
            self.cancel()
            self.clear("Paramètres modifiés. Choisir Calculer pour actualiser le bilan.")

    def clear(self, note):
        self.rows = self.visible = ()
        self.option = 0
        self.settings = None
        self.listing.delete(0, "end")
        self.found.configure(text="")
        self.summary.configure(text=note, fg=AMBER)
        self.calculate.configure(state="normal")
        self.display()

    def cancel(self):
        if self.stop:
            self.stop.set()
        self.stop = self.replies = None
        for token in (self.timer, self.filter_timer):
            if token:
                self.window.after_cancel(token)
        self.timer = self.filter_timer = None

    def run(self):
        if self.closed:
            return
        self.cancel()
        self.clear("Calcul sur la copie inspectée…")
        try:
            source = self.choice.get()
            angles = tuple(decimal(v.get()) for v in self.fields) if source == CUSTOM else ()
            settings = Settings(source, decimal(self.tolerance.get()), angles[:2], angles[2:])
            settings.check()
        except ValueError as exc:
            self.summary.configure(text=str(exc))
            return
        self.settings = settings
        self.stop = threading.Event()
        self.replies = queue.SimpleQueue()
        worker = threading.Thread(target=_worker, args=(self.report, self.plan, settings, self.stop, self.replies),
                                  name="lanterne-pointage-mvr", daemon=True)
        self.calculate.configure(state="disabled")
        try:
            worker.start()
        except RuntimeError:
            self.cancel()
            self.clear("Calcul indisponible. Fermer les analyses inutilisées puis réessayer.")
            return
        self.timer = self.window.after(12, self.poll)

    def poll(self):
        self.timer = None
        if self.closed or self.replies is None:
            return
        while True:
            try:
                reply = self.replies.get_nowait()
            except queue.Empty:
                self.timer = self.window.after(20, self.poll)
                return
            if isinstance(reply, int):
                self.summary.configure(text=f"Calcul   {reply} / {len(self.report.items)}")
                continue
            self.stop = self.replies = None
            if isinstance(reply, str):
                self.clear(reply)
                return
            self.rows = reply
            self.calculate.configure(state="normal")
            totals = Counter(row.status for row in self.rows)
            text = "    /    ".join(f"{status}   {totals[status]}" for status in STATUS)
            self.summary.configure(text=text, fg=GREEN if totals[HIT] == len(self.rows) else INK)
            self.filter()
            return

    def schedule_filter(self, *_):
        if self.closed:
            return
        if self.filter_timer:
            self.window.after_cancel(self.filter_timer)
        self.filter_timer = self.window.after(65, self.filter)

    def jump(self, index):
        if not self.closed:
            self.index = index
            self.query.set("")
            self.category.set(ALL)
            self.filter()
            self.window.lift()

    def filter(self, _=None):
        if self.closed:
            return
        if self.filter_timer:
            self.window.after_cancel(self.filter_timer)
            self.filter_timer = None
        if not self.rows:
            return
        mode, query = self.category.get(), self.query.get().strip().casefold()
        self.visible = tuple(i for i, row in enumerate(self.rows)
                             if mode in (ALL, row.status) and _matches(self.report.items[i], row, query))
        self.listing.delete(0, "end")
        self.found.configure(text=f"{len(self.visible)} / {len(self.rows)} appareils   ·   Bilan sur toute la scène")
        self.option = 0
        if self.visible:
            self.listing.insert("end", *(f"{_ids(self.rows[i])}   ·   {self.rows[i].status}   ·   "
                                         f"{self.report.items[i].name}" for i in self.visible))
            if self.index not in self.visible:
                self.index = self.visible[0]
            idx = self.visible.index(self.index)
            self.listing.selection_set(idx)
            self.listing.activate(idx)
            self.listing.see(idx)
            self.listing.xview_moveto(0)
        self.display()

    def select(self, _=None):
        pick = self.listing.curselection()
        if pick and pick[0] < len(self.visible):
            self.index = self.visible[pick[0]]
            self.option = 0
            self.display()

    def turn(self, step):
        if self.visible and (options := self.rows[self.index].solutions):
            self.option = (self.option+step) % len(options)
            self.display()

    def display(self):
        row = self.rows[self.index] if self.visible else None
        count = len(row.solutions) if row else 0
        for button in (self.previous, self.next):
            button.configure(state="normal" if count > 1 else "disabled")
        self.rank.configure(text=f"{self.option+1} / {count}" if count else "—")
        self.details.delete(0, "end")
        self.details.xview_moveto(0)
        self.diagram()
        if row is None:
            self.title.configure(text="Aucun résultat" if self.rows else "Pointage", fg=MUTED)
            self.reason.configure(text="")
            return
        item = self.report.items[self.index]
        f = row.line or item.fixture
        address = f"U{f.universe}.{f.address}" if f else ""
        ident = str(row.line.ident) if row.line else _ids(row)
        badge = row.status
        status = row.reason
        if count:
            s = row.solutions[self.option]
            ok = inside(s.impact) and 1000*s.miss <= self.settings.tolerance
            badge = HIT if ok else MISS
            status = (f"Écart {1000*s.miss:.3f} mm   ·   {s.error:.5f}°   ·   "
                      + ("Axe hors plateau" if not inside(s.impact) else
                         "Dans le seuil" if ok else "Seuil dépassé")
                      + "\nImpact   "+_xyz(s.impact))
        self.title.configure(text=f"ID {ident}   ·   {address}   ·   {badge}",
                             fg=GREEN if badge == HIT else AMBER)
        self.reason.configure(text=status, fg=INK if badge == HIT else AMBER)
        notes = []
        if count:
            for name, code in zip(AXES, (s.pan, s.tilt)):
                if code is None:
                    notes.append(name+"    ·    axe absent, fixé au montage")
                    continue
                octets = channels((f.ident, f.address, f.profile), name, code)
                line = "   ·   ".join(f"{kind} {addr:03} → {byte}"
                                      for kind, (addr, byte) in zip(("gros", "fin"), octets))
                notes.append(f"{name}    {code} / 65535   ·   {line}")
        else:
            notes.append(row.reason)
        if row.model:
            notes.append(f"{self.settings.source}   ·   Pan {_course(row.model.pan)}   ·   Tilt {_course(row.model.tilt)}")
        if row.pose:
            notes.append("Pose   "+_xyz(row.pose)+f"   ·   Azimut {fmt(row.pose[3])}°   ·   "
                         f"Inclinaison {fmt(row.pose[4])}°")
        elif f:
            notes.append("Position   "+_xyz(f.position_m))
        if item.focus:
            notes.append("Cible   "+_xyz(item.focus.position_m)+"   ·   "+(item.focus.name or "Sans nom"))
        notes.append(f"ID {_ids(row)}   ·   {item.name}   ·   Mode {item.mode}")
        if f and f.cell:
            notes.append(f"Bloc   {f.cell.name or 'Commun'}   ·   ID {f.ident}   ·   Offset {f.cell.offset}")
        if f and f.dmx_break:
            b = f.dmx_break
            number = b.number if isinstance(b, PixelBreak) else b.index
            notes.append(f"Break {number}   ·   ID {f.ident}   ·   {f.universe}.{f.address}")
        if item.fixture:
            body = item.fixture
            notes.append(f"ID source   {body.original_id or '—'}   ·   numérique {body.original_numeric_id or '—'}"
                         f"   ·   {body.source}")
        if item.focus:
            notes.append("UUID cible   "+item.focus.uuid)
        if count:
            notes.append("Bilan de l’appareil   ·   "+row.reason)
        self.details.insert("end", *notes)
        self.details.yview_moveto(0)

    def diagram(self):
        if self.closed:
            return
        self.chart.delete("all")
        if self.visible:
            row = self.rows[self.index]
            item = self.report.items[self.index]
            if row.pose and item.focus:
                draw_plan(self.chart, row.pose, row.model, item.focus.position_m,
                          row.solutions[self.option] if row.solutions else None)
            else:
                self.chart.create_text(max(160, self.chart.winfo_width()/2), max(55, self.chart.winfo_height()/2),
                                       text="Projection indisponible", font=("Helvetica", -14, "bold"), fill=MUTED)

    def destroyed(self, event):
        if event.widget is self.window:
            self.close(destroy=False)

    def close(self, _=None, destroy=True):
        if self.closed:
            return
        self.closed = True
        self.cancel()
        self.rows = self.visible = ()
        if destroy:
            self.window.destroy()
