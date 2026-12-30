"""Pointage géométrique local depuis une pose, une optique et une trame figée."""
import math
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import profiles
    from .gridview import watch_write
    from .scene3d import validate as validate_pose
    from .scene_optics import (AMBER, BG, GREEN, INK, MUTED, PANEL, SKY, Model,
                               decimal, fmt, trial_values, validate as validate_model)
    from .scene_render import (ANGLE_EPS as EPS, Light, clip_floor, floor_edge as _edge,
                               inside, last_inside, light, tilt_edge)
else:
    import profiles
    from gridview import watch_write
    from scene3d import validate as validate_pose
    from scene_optics import (AMBER, BG, GREEN, INK, MUTED, PANEL, SKY, Model,
                              decimal, fmt, trial_values, validate as validate_model)
    from scene_render import (ANGLE_EPS as EPS, Light, clip_floor, floor_edge as _edge,
                              inside, last_inside, light, tilt_edge)


AXES = ("PAN", "TILT")


class Solution(NamedTuple):
    pan: int | None
    tilt: int | None
    travel2: int
    lamp: Light
    impact: tuple
    miss: float
    error: float


def reference(fixture, frame):
    """Codes de référence en 16 bits, milieu représentable si aucune trame."""
    if frame is not None:
        if not isinstance(frame, (bytes, bytearray)) or len(frame) != 512:
            raise ValueError("Trame de référence incomplète.")
        data = profiles.decode(frame, fixture)
        return {k: data[k] for k in (*AXES, "ZOOM", "IRIS", "FROST") if k in data}
    return trial_values(fixture[2], 32768)


def channels(fixture, name, code):
    """Adresses DMX absolues et octets, y compris les fins non contigus."""
    offsets = profiles.parse(fixture[2]).get(name, ())
    if not offsets:
        return ()
    if type(code) is not int or not 0 <= code <= 65535 or len(offsets) == 1 and code % 257:
        raise ValueError("Code non représentable sur cet axe.")
    return tuple((fixture[1]+offset-1, value)
                 for offset, value in zip(offsets, divmod(code, 256)))


def _bounds(pair):
    return (min(pair), max(pair)) if pair else (0, 0)


def _pan_options(pair, requested, tolerance=EPS):
    """Tous les tours admissibles, même si la course décroît."""
    low, high = _bounds(pair)
    start = math.ceil((low-requested-tolerance)/360)
    end = math.floor((high-requested+tolerance)/360)
    return tuple(requested+360*k for k in range(start, end+1))


def _codes(pair, requested, old, offsets):
    """Code voisin en premier. Le second reste utile à la limite du tilt."""
    if requested is None or not pair or pair[0] == pair[1]:
        return (old,)
    step = 1 if len(offsets) == 2 else 257
    maximum = 65535//step
    q = maximum*(requested-pair[0])/(pair[1]-pair[0])
    q = min(maximum, max(0, q))
    # Ajouter le voisin intérieur, même si le code idéal est à une limite
    # exacte mais que le calcul direct dépasse 55° d'un arrondi flottant.
    center = round(q)
    indices = {center, max(0, center-1), min(maximum, center+1)}
    return tuple(i*step for i in sorted(indices, key=lambda i: (abs(i-q), abs(i*step-old), i)))


def _projection(pose, model, height, values):
    # La section Z=0 du moteur graphique s'applique aussi au plan de cible
    # si la tête est translatée de -Z. Refuser le plafonnement du tilt.
    lamp = light((*pose[:2], height, *pose[3:]), {"DIM": 65535, **values}, model=model)
    return None if "tilt" in lamp.limits else lamp


def _tilt_bounds(pose, model):
    """Bornes du montage dans le même repère que le rendu et les mesures."""
    return tuple(tilt_edge(value+pose[4]) for value in _bounds(model.tilt))


def _solution(pose, target, lamp, original, codes):
    impact = (*lamp.axis[:2], target[2])
    horizontal = math.dist(impact, target)
    # Les deux rayons ont le même dénivelé. atan2 est stable à très petit écart.
    a, b = target[0]-pose[0], target[1]-pose[1]
    c, d = impact[0]-pose[0], impact[1]-pose[1]
    h = pose[2]-target[2]
    angle = math.atan2(math.hypot(h*horizontal, a*d-b*c), a*c+b*d+h*h)
    travel = sum((value-original[key])**2 for key, value in zip(AXES, codes) if value is not None)
    return Solution(*codes, travel, lamp, impact, horizontal, math.degrees(angle))


def solve(pose, fixture, model, target, frame=None):
    """Une solution quantifiée par branche et par tour, triée par course des codes."""
    pose = validate_pose(pose)
    if not profiles.valid(fixture) or not isinstance(model, Model):
        raise ValueError("Identité de l’appareil ou optique incorrecte.")
    model = validate_model(fixture[2], model._asdict())
    if (not isinstance(target, (list, tuple)) or len(target) != 3
            or any(type(v) not in (int, float) for v in target)
            or not inside(target) or not 0 <= target[2] <= 7):
        raise ValueError("Cible hors plateau. X de −8 à 8 m, Y de −5 à 5 m et Z de 0 à 7 m.")
    h = pose[2]-target[2]
    if h <= 0:
        raise ValueError("Placer la cible sous la hauteur de la tête. Le modèle pointe vers le bas.")
    x, y = target[0]-pose[0], target[1]-pose[1]
    radius = math.hypot(x, y)
    angle = math.degrees(math.atan2(radius, h))
    # Sur une très petite course, soustraire deux coordonnées proches de
    # 8 m amplifie l'erreur de représentation lors du retour en degrés.
    pan_eps = min(1e-6, max(EPS, math.degrees(math.atan2(2e-14, radius))))
    tilt_eps = min(1e-6, max(EPS, math.degrees(math.atan2(2e-14, math.hypot(radius, h)))))
    if angle > 55+tilt_eps:
        raise ValueError(f"Incidence de {angle:.3f}° hors rendu. À cette hauteur, rayon maximal "
                         f"{h*math.tan(math.radians(55)):.3f} m pour 55°.")
    offsets = profiles.parse(fixture[2])
    original = reference(fixture, frame)
    low, high = _tilt_bounds(pose, model)
    if low > 55 or high < -55:
        raise ValueError("Aucune inclinaison dans la limite de ±55° avec ce montage et cette course de tilt.")
    pan = math.degrees(math.atan2(x, -y))-pose[3]
    # À la verticale tout pan convient, on conserve celui de la référence.
    branches = ((None, 0),) if radius <= h*math.radians(EPS) else ((pan, angle), (pan+180, -angle))
    found = {}
    pan_possible = tilt_possible = False
    for heading, tilt in branches:
        turns = (None,) if heading is None else _pan_options(model.pan, heading, pan_eps)
        permitted = low-tilt_eps <= tilt <= high+tilt_eps
        pan_possible |= bool(turns)
        tilt_possible |= permitted
        if not permitted:
            continue
        tc = _codes(model.tilt, tilt-pose[4], original.get("TILT"), offsets.get("TILT"))
        for turn in turns:
            p = _codes(model.pan, turn, original.get("PAN"), offsets.get("PAN"))[0]
            for t in tc:
                codes = p, t
                values = {**original, **{k: v for k, v in zip(AXES, codes) if v is not None}}
                lamp = _projection(pose, model, h, values)
                if lamp is not None:
                    found[codes] = _solution(pose, target, lamp, original, codes)
                    break
    if found:
        return tuple(sorted(found.values(), key=lambda s: (s.travel2, s.miss, s.pan, s.tilt)))
    if not tilt_possible:
        if low == high:
            raise ValueError(f"Tilt fixe à {fmt(low)}° avec le montage. "
                             f"Incidence demandée {angle:.3f}°.")
        raise ValueError(f"Tilt hors course. Inclinaison de {fmt(low)}° à {fmt(high)}° "
                         f"avec le montage, incidence demandée {angle:.3f}°.")
    if not pan_possible:
        if len(set(model.pan)) < 2:
            raise ValueError("Pan fixe. La cible est en dehors du plan de bascule de l’appareil.")
        raise ValueError("Pan hors course. Aucun tour ne rejoint la direction de la cible.")
    raise ValueError("Pan et tilt incompatibles pour cette direction dans la limite de ±55°.")


def on_track(pose, model, target):
    """Point continu le plus proche sur un axe unique, sans sortir du plateau."""
    if not target or not inside(target) or not 0 <= target[2] < pose[2]:
        return None
    x, y, z, azimuth, _ = pose
    h = z-target[2]
    dx, dy = target[0]-x, target[1]-y
    a, b = _bounds(model.pan)
    near, far = _tilt_bounds(pose, model)
    if (a == b) == (near == far) or near > 55 or far < -55:
        return None
    if a == b:
        # Pan fixe. Projection orthogonale sur le segment, borné par le
        # débattement mécanique et par l'intersection avec le plateau.
        angle = math.radians(azimuth+a)
        u, v = math.sin(angle), -math.cos(angle)
        low = h*math.tan(math.radians(max(-55, near)))
        high = h*math.tan(math.radians(min(55, far)))
        for p, direction, limit in ((x, u, 8), (y, v, 5)):
            if abs(direction) > 1e-14:
                start, end = sorted(((-limit-p)/direction, (limit-p)/direction))
                low, high = max(start, low), min(end, high)
        if low > high:
            return None
        t = min(high, max(low, u*dx+v*dy))
        return _edge((x+t*u, y+t*v))
    # Tilt fixe. Le minimum sur l'arc est radial ou sur une extrémité,
    # y compris celles créées par les quatre bords du plateau.
    r = h*math.tan(math.radians(near))
    if not r:
        return x, y
    directions = [math.degrees(math.atan2(dx, -dy))+(180 if r < 0 else 0)]
    for bound in (-8, 8):
        ratio = (bound-x)/r
        if abs(ratio) <= 1:
            theta = math.degrees(math.asin(ratio))
            directions.extend((theta, 180-theta))
    for bound in (-5, 5):
        ratio = (y-bound)/r
        if abs(ratio) <= 1:
            theta = math.degrees(math.acos(ratio))
            directions.extend((-theta, theta))
    turns = [a, b]
    for direction in directions:
        turns.extend(_pan_options(model.pan, direction-azimuth))
    candidates = []
    for pan in turns:
        theta = math.radians(azimuth+pan)
        point = _edge((x+r*math.sin(theta), y-r*math.cos(theta)))
        if inside(point):
            candidates.append(point)
    return min(candidates, key=lambda p: math.dist(p, target[:2]), default=None)


def guides(pose, model, height):
    """Domaines continus du pointage, à titre indicatif avant quantification."""
    a, b = _bounds(model.pan)
    azimuth = pose[3]+a
    span = min(b-a, 360)
    count = max(1, math.ceil(span/3))
    low, high = _tilt_bounds(pose, model)
    for sign, near, far in ((1, low, high), (-1, -high, -low)):
        near, far = max(0, near), min(55, far)
        if far < near:
            continue
        rings = []
        for tilt in (near, far):
            r = height*math.tan(math.radians(sign*tilt))
            rings.append([(pose[0]+r*math.sin(theta), pose[1]-r*math.cos(theta))
                          for theta in (math.radians(azimuth+span*i/count) for i in range(count+1))])
        if span and near < far:
            yield "area", clip_floor(rings[0]+rings[1][::-1])
        elif span and far:
            # Arc à rayon fixe, découpé par segments pour ne jamais tracer
            # une corde fictive en travers du plateau.
            for p, q in zip(rings[1], rings[1][1:]):
                yield "path", clip_floor([p, q])
        elif near < far:
            yield "path", clip_floor([rings[0][0], rings[1][0]])
        elif inside(rings[0][0]):
            yield "dot", [rings[0][0]]


class Map(NamedTuple):
    x: float
    y: float
    scale: float

    def pixel(self, point):
        return self.x+self.scale*point[0], self.y-self.scale*point[1]

    def point(self, x, y):
        return (x-self.x)/self.scale, (self.y-y)/self.scale


def plan_map(c):
    w, h = max(100, c.winfo_width()), max(90, c.winfo_height())
    return Map(w/2, h/2-6, min((w-25)/16, (h-34)/10))


def draw_plan(c, pose, model, target, solution=None):
    """Plan à la hauteur de cible, commun au pointage et au contrôle avant import."""
    c.delete("all")
    s = solution
    grid = plan_map(c)
    xy = grid.pixel
    c.create_rectangle(*xy((-8, 5)), *xy((8, -5)), fill="#0c1921", outline="#617a92")
    valid = target and 0 <= target[2] < pose[2]
    paths = []
    if valid and model is not None:
        for kind, nodes in guides(pose, model, pose[2]-target[2]):
            if kind == "area" and len(nodes) >= 3:
                c.create_polygon([xy(p) for p in nodes], fill="#1b3755", outline="#5d98ce", tags="course")
            elif nodes:
                paths.append((kind, nodes))
    for x in range(-7, 8):
        c.create_line(*xy((x, -5)), *xy((x, 5)), fill="#45617a" if x == 0 else "#243e55")
    for y in range(-4, 5):
        c.create_line(*xy((-8, y)), *xy((8, y)), fill="#45617a" if y == 0 else "#243e55")
    for kind, nodes in paths:
        if kind == "dot":
            x, y = xy(nodes[0])
            c.create_oval(x-5, y-5, x+5, y+5, outline="#72b1ed", width=2, tags="course")
        elif len(nodes) >= 2:
            c.create_line([xy(p) for p in nodes], fill="#72b1ed", width=2, tags="course")
    a, b = xy(pose)
    if s is not None:
        shape = s.lamp.ellipse.contour()
        if len(shape) >= 3:
            c.create_polygon([xy(p) for p in shape], fill="#206052", outline=GREEN, tags="beam")
        x, y = xy(last_inside(pose, s.impact))
        c.create_line(a, b, x, y, fill=INK, dash=(4, 3))
        c.create_oval(x-7, y-7, x+7, y+7, outline=GREEN if inside(s.impact) else "#ff8896",
                      width=2, tags="impact")
    c.create_rectangle(a-4, b-4, a+4, b+4, fill=SKY, outline=INK, width=2)
    if target and inside(target):
        x, y = xy(target)
        c.create_line(x-5, y, x+5, y, fill=AMBER, width=2, tags="target")
        c.create_line(x, y-5, x, y+5, fill=AMBER, width=2, tags="target")
    c.create_text(grid.x, grid.y+5*grid.scale+13, text="PUBLIC    /    −Y", fill=MUTED,
                  font=("Helvetica", -10, "bold"))


class Aim:
    """Aucun ordre, même en lecture. La référence provient de la scène en mémoire."""
    def __init__(self, editor):
        self.editor = editor
        self.win = tk.Toplevel(editor.win, bg=BG, padx=12, pady=10)
        self.win.title("GrandFA   /   Pointage hors ligne")
        self.win.minsize(850, 575)
        self.win.geometry(f"{max(850, min(900, self.win.winfo_screenwidth()-54))}x"
                          f"{max(575, min(610, self.win.winfo_screenheight()-88))}")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        self.win.bind("<Destroy>", self.destroyed)
        self.closed = self.fresh = self.filling = False
        self.exact = self.snapshot = self.target = None
        self.waiting = self.snap = self.frame = None
        self.items = ()
        self.index = 0
        self.build()
        self.read()

    def build(self):
        def label(parent, text="", color=INK, size=13, **options):
            return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                            justify="left", font=("Helvetica", -size, "bold"),
                            borderwidth=0, padx=0, pady=0, **options)

        def action(parent, title, command):
            return ttk.Button(parent, text=title, style="Scene.TButton", command=command, width=0)

        header = tk.Frame(self.win, bg=BG)
        header.pack(fill="x", pady=(0, 8))
        action(header, "Fermer", self.close).pack(side="right", ipady=6)
        self.read_button = action(header, "Reprendre le relevé", self.read)
        self.read_button.pack(side="right", ipady=6, padx=6)
        self.title = label(header, color=GREEN, size=17, width=1)
        self.title.pack(fill="x")
        self.subtitle = label(header, color=MUTED, size=12, width=1)
        self.subtitle.pack(fill="x", pady=(2, 0))

        panels = tk.Frame(self.win, bg=BG)
        panels.pack(fill="both", expand=True)
        panels.rowconfigure(0, weight=1)
        panels.columnconfigure((0, 1), weight=1, uniform="aim")
        left = tk.Frame(panels, bg=PANEL, padx=11, pady=10)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right = tk.Frame(panels, bg=PANEL, padx=11, pady=10)
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        target = tk.Frame(left, bg=PANEL)
        target.pack(fill="x")
        self.snap_button = action(target, "Projeter sur la course", self.project)
        label(target, "Cible en mètres", GREEN, 15).pack(side="left")
        form = tk.Frame(left, bg=PANEL)
        form.pack(fill="x", pady=(5, 1))
        self.fields = []
        for i, title in enumerate(("X   −8 à 8", "Y   −5 à 5", "Z   hauteur")):
            form.columnconfigure(i, weight=1, uniform="fields")
            label(form, title, MUTED, 12).grid(row=0, column=i, sticky="w")
            var = tk.StringVar(self.win, "0")
            self.fields.append(var)
            watch_write(self.win, var, lambda *_, col=i: self.changed(col))
            ttk.Entry(form, width=6, font=("Helvetica", -15), textvariable=var).grid(
                row=1, column=i, sticky="ew", padx=(0, 4), ipady=5, pady=3)
        tools = tk.Frame(left, bg=PANEL)
        tools.pack(fill="x")
        self.center_button = action(tools, "Centre", lambda: self.set_xy((0, 0)))
        self.vertical_button = action(tools, "Verticale", lambda: self.set_xy(self.pose[:2], True))
        self.axis_button = action(tools, "Axe relevé", self.axis)
        self.floor_button = action(tools, "Sol", lambda: self.fields[2].set("0"))
        for button in (self.center_button, self.vertical_button, self.axis_button, self.floor_button):
            button.pack(side="left", expand=True, fill="x", padx=(0, 3), ipady=5)
        self.map_title = label(left, color=INK, size=12, width=1)
        self.map_title.pack(fill="x", pady=(8, 4))
        self.chart = tk.Canvas(left, width=340, height=192, bg=SKY, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda _: self.diagram())
        self.chart.bind("<Button-1>", self.pick)
        label(left, "Bleu   course théorique     /     Vert   faisceau obtenu", MUTED, 12).pack(
            fill="x", pady=(6, 1))
        label(left, "Croix   cible     /     Cercle   impact     /     Carré   tête", INK, 12).pack(fill="x")

        navigation = tk.Frame(right, bg=PANEL)
        navigation.pack(fill="x", pady=(0, 4))
        self.next = action(navigation, "    ›    ", lambda: self.turn(1))
        self.previous = action(navigation, "    ‹    ", lambda: self.turn(-1))
        self.next.pack(side="right", ipady=5)
        self.previous.pack(side="right", ipady=5, padx=4)
        self.rank = label(navigation, size=15, color=GREEN, width=1)
        self.rank.pack(fill="both", expand=True)
        self.reason = label(right, color=AMBER, size=13, height=3, width=1, wraplength=376)
        self.reason.pack(fill="x")
        table = tk.Frame(right, bg=SKY, padx=8, pady=6)
        table.pack(fill="x", pady=5)
        self.rows = []
        for i, title in enumerate(("Axe", "Réf.", "Code 16", "Gros", "Fin")):
            table.columnconfigure(i, weight=1)
            label(table, title, MUTED, 12).grid(row=0, column=i, sticky="w", padx=2)
        for row, axis in enumerate(AXES, 1):
            label(table, axis).grid(row=row, column=0, sticky="w", padx=2)
            cells = []
            self.rows.append(cells)
            for col in range(1, 5):
                cell = label(table, "—", (MUTED, GREEN, INK, INK)[col-1])
                cell.grid(row=row, column=col, sticky="w", padx=2, pady=(6, 2))
                cells.append(cell)
        label(right, "Gros et fin   /   adresse → octet   ·   Code 16 de 0 à 65 535", MUTED, 12).pack(fill="x")
        self.angles = label(right, color=INK, size=12, height=2, width=1)
        self.angles.pack(fill="x", pady=(6, 3))
        ttk.Separator(right).pack(fill="x", pady=4)
        self.error = label(right, color=GREEN, size=15, width=1)
        self.error.pack(fill="x", pady=(3, 4))
        self.detail = label(right, color=INK, size=12, height=3, width=1)
        self.detail.pack(fill="x")
        self.loupe = tk.Canvas(right, width=340, height=70, bg=SKY, highlightthickness=0)
        self.loupe.pack(fill="both", expand=True, pady=(5, 0))
        self.loupe.bind("<Configure>", lambda _: self.magnify())
        self.source = label(self.win, color=MUTED, size=13, width=1)
        self.source.pack(fill="x", pady=(7, 1))
        label(self.win, "Simulation locale   ·   Aucune écriture ni sortie   ·   Vérifier la pose et les courses avant utilisation.",
              MUTED, 12).pack(fill="x")

    def state(self):
        e = self.editor
        if not e.current() or e.candidate is None:
            return None
        scene = e.scene
        return e.scope(), e.candidate, scene.pose(scene.selected), scene.origin(scene.fixture())

    def read(self):
        if self.closed:
            return
        snapshot = self.state()
        if snapshot is None:
            self.monitor()
            return
        first = self.snapshot is None
        self.snapshot = snapshot
        scope, self.model, self.pose, origin = snapshot
        self.fixture = scope[-1]
        self.frame = self.last = self.editor.scene.frame
        self.ref = reference(self.fixture, self.frame)
        ident, addr, _ = self.fixture
        self.title.configure(text=f"Pointage hors ligne    /    ID {ident}    ·    U{scope[0]}    ·    DMX {addr:03}")
        e = self.editor
        kind = ("profil enregistré" if self.model == e.store.models.get(e.key) else
                "modèle standard" if self.model == e.template else "saisie optique")
        # Un relevé SCENE ne transporte pas la base de la matrice MVR.
        mobile = origin == "MVR" and bool(self.model.pan or self.model.tilt)
        label = "MVR · axe −Z seul" if mobile else origin
        warning = mobile or origin in ("Indicatif", "MVR hors plateau", "Axe MVR indicatif")
        self.subtitle.configure(text=f"Pose · {label}    /    {kind}    /    "
                                f"X {fmt(self.pose[0])}   Y {fmt(self.pose[1])}   Z {fmt(self.pose[2])} m",
                                fg=AMBER if warning else MUTED)
        self.fresh = True
        self.waiting = None
        if sum(len(set(row)) == 2 for row in self.model[:2]) == 1:
            self.snap_button.pack(side="right", ipady=4)
        else:
            self.snap_button.pack_forget()
        self.set_source()
        if first and any(len(set(pair)) < 2 for pair in self.model[:2]) and self.axis():
            return
        self.compute()

    def set_source(self):
        if self.frame is None:
            warning = ("Nouvelle trame disponible" if self.last is not None else "Sans trame")
            text = warning+"   ·   Référence théorique au milieu des courses, iris ouvert et sans diffusion."
        elif self.last is None:
            text = "Signal perdu   ·   Les codes de référence restent ceux du relevé figé."
        elif reference(self.fixture, self.last) != self.ref:
            text = "Trame modifiée   ·   Les codes restent figés jusqu’à « Reprendre le relevé »."
        else:
            self.source.configure(text="Référence figée sur la trame reçue   ·   Aucune poursuite des mouvements.", fg=MUTED)
            return
        self.source.configure(text=text, fg=AMBER)

    def monitor(self):
        """Ne jamais modifier la proposition si les codes changent pendant la lecture."""
        if self.closed:
            return
        snapshot = self.state()
        if self.fresh and snapshot == self.snapshot:
            frame = self.editor.scene.frame
            if frame != self.last:
                self.last = frame
                self.set_source()
        elif self.fresh or self.waiting != bool(snapshot):
            self.waiting = bool(snapshot)
            self.read_button.configure(state="normal" if snapshot else "disabled")
            self.fresh = False
            self.items = ()
            self.source.configure(text=("Reprendre le relevé pour utiliser la pose et l’optique courantes." if snapshot else
                                        "Vérifier la saisie optique et la sélection de la fiche."), fg=AMBER)
            self.report("Sélection, pose ou optique modifiée. Calcul retiré.")

    def changed(self, col):
        if self.filling or self.closed:
            return
        if col != 2:
            self.exact = None
        self.compute()

    def set_xy(self, point, exact=False):
        if not self.fresh:
            return
        self.filling = True
        self.exact = tuple(point[:2]) if exact else None
        for var, value in zip(self.fields[:2], point):
            var.set(fmt(value))
        self.filling = False
        self.compute()

    def pick(self, event):
        if self.fresh:
            xy = self.mapping().point(event.x, event.y)
            if inside(xy):
                self.set_xy(xy)

    def baseline(self):
        try:
            z = decimal(self.fields[2].get())
        except ValueError:
            return None
        if self.fresh and 0 <= z < self.pose[2]:
            lamp = _projection(self.pose, self.model, self.pose[2]-z, self.ref)
            if lamp and inside(lamp.axis):
                return lamp.axis[:2]

    def axis(self):
        point = self.baseline()
        if point is not None:
            self.set_xy(point, True)
            return True
        return False

    def project(self):
        if self.fresh and self.snap is not None:
            self.set_xy(self.snap, True)

    def compute(self):
        if self.closed or not self.fresh:
            return
        if self.state() != self.snapshot:
            self.monitor()
            return
        self.items = ()
        self.index = 0
        self.target = None
        try:
            x, y, z = (decimal(v.get()) for v in self.fields)
            self.target = (*(self.exact or (x, y)), z)
            self.items = solve(self.pose, self.fixture, self.model, self.target, self.frame)
        except ValueError as exc:
            self.report(str(exc))
            return
        self.report()

    def turn(self, step):
        if self.fresh and self.items:
            if self.state() != self.snapshot:
                self.monitor()
                return
            self.index = (self.index+step) % len(self.items)
            self.report()

    def report(self, reason=""):
        s = self.items[self.index] if self.items else None
        self.snap = on_track(self.pose, self.model, self.target) if self.fresh and not s else None
        self.snap_button.configure(state="normal" if self.snap else "disabled")
        for button in (self.next, self.previous):
            button.configure(state="normal" if len(self.items) > 1 else "disabled")
        for button in (self.center_button, self.floor_button, self.vertical_button):
            button.configure(state="normal" if self.fresh else "disabled")
        self.axis_button.configure(state="normal" if self.baseline() else "disabled")
        self.axis_button.configure(text="Axe relevé" if self.frame is not None else "Axe simulé")
        self.rank.configure(text=f"Solution   {self.index+1} / {len(self.items)}" if s else "Pointage indisponible",
                            fg=GREEN if s else AMBER)
        for name, cells in zip(AXES, self.rows):
            reference_code = self.ref.get(name) if self.fresh else None
            code = getattr(s, name.lower()) if s else None
            words = [str(reference_code) if reference_code is not None else "—",
                     str(code) if code is not None else ("Fixe" if s else "—")]
            if code is not None:
                words.extend(f"{address:03} → {value}" for address, value in channels(self.fixture, name, code))
            for cell, word in zip(cells, words+["—", "—"]):
                cell.configure(text=word)
        self.map_title.configure(text="Cible exacte calculée   ·   X et Y affichés arrondis" if self.exact
                                 else "Toucher le plan pour modifier X et Y   ·   Grille de 1 m")
        if s:
            pose = self.pose
            if all(len(set(pair)) < 2 for pair in self.model[:2]):
                reason = "Pan et tilt fixes. La cible se trouve sur l’axe optique."
            elif self.target[:2] == pose[:2]:
                reason = ("À la verticale, l’azimut est indéterminé. "
                          + ("Le pan de référence est conservé." if self.model.pan else "Pan fixe."))
            else:
                reason = ("Course minimale depuis les codes de référence." if not self.index else
                          "Autre orientation. La solution 1 minimise la course des codes.")
                if len(self.items) > 1:
                    reason += " Comparer avec les flèches."
            angles = tuple("fixe" if not pair else f"{value:+.4f}°"+(" fixe" if pair[0] == pair[1] else "")
                           for pair, value in zip(self.model[:2], (s.lamp.pan, s.lamp.pose[4]-pose[4])))
            self.angles.configure(text=(
                f"Montage   azimut {fmt(pose[3])}°   ·   inclinaison {fmt(pose[4])}°\n"
                f"Optique   pan {angles[0]}   ·   tilt {angles[1]}"))
            self.error.configure(text=f"Écart au point demandé    {s.miss*1000:.3f} mm")
            warnings = []
            if not inside(s.impact):
                warnings.append("Axe hors plateau")
            if s.lamp.ellipse.distance2(self.target) > 1+EPS:
                warnings.append("Cible hors cône")
            if "ouverture" in s.lamp.limits:
                warnings.append("Ouverture limitée")
            check = "   ·   ".join(warnings) or "Cible dans le cône théorique"
            self.detail.configure(text=(
                f"Impact    X {s.impact[0]:+.5f}    Y {s.impact[1]:+.5f}    Z {fmt(self.target[2])} m\n"
                f"Inclinaison {s.lamp.pose[4]:+.4f}°    ·    Erreur {s.error:.5f}°\n"+check),
                fg=AMBER if warnings else INK)
        else:
            self.angles.configure(text="")
            self.error.configure(text="Aucun code proposé")
            self.detail.configure(text="")
        self.reason.configure(text=reason, fg=INK if s else AMBER)
        self.diagram()
        self.magnify()

    def mapping(self):
        return plan_map(self.chart)

    def diagram(self):
        if self.closed or not self.fresh:
            self.chart.delete("all")
            return
        draw_plan(self.chart, self.pose, self.model, self.target,
                  self.items[self.index] if self.items else None)

    def magnify(self):
        """Montrer les écarts invisibles à l'échelle du plateau, sans simuler de précision."""
        c = self.loupe
        c.delete("all")
        if not self.items:
            return
        s = self.items[self.index]
        dx, dy = ((s.impact[i]-self.target[i])*1000 for i in (0, 1))
        # Plus petit cercle 1 / 2 / 5 contenant l'impact, au moins un dixième de mm.
        r = max(.1, s.miss*1000)
        base = 10**math.floor(math.log10(r))
        scale = next(base*k for k in (1, 2, 5, 10, 20) if base*k >= r)
        w, h = max(320, c.winfo_width()), max(65, c.winfo_height())
        radius = min((h-14)/2, w/6)
        a, b = w*.21, h/2
        c.create_oval(a-radius, b-radius, a+radius, b+radius, outline="#5d7891")
        c.create_line(a-radius, b, a+radius, b, fill="#375069")
        c.create_line(a, b-radius, a, b+radius, fill="#375069")
        x, y = a+dx*radius/scale, b-dy*radius/scale
        c.create_oval(x-4, y-4, x+4, y+4, fill=GREEN, outline=GREEN, tags="offset")
        c.create_line(a-5, b, a+5, b, fill=AMBER, width=2)
        c.create_line(a, b-5, a, b+5, fill=AMBER, width=2)
        c.create_text(.43*w, b, anchor="w", text=(
            f"Loupe   ·   rayon {fmt(scale)} mm\n"
            f"ΔX    {dx:+.3f} mm\nΔY    {dy:+.3f} mm"),
            fill=INK, font=("Helvetica", -12, "bold"))

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(destroy=False)

    def close(self, _=None, destroy=True):
        if self.closed:
            return
        self.closed = True
        self.editor.aim = None
        if destroy:
            self.win.destroy()
