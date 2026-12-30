"""Trajectoires PAN/TILT. Aperçu local à partir des mêmes pas que les cycles du spectacle."""
from dataclasses import dataclass, field, replace
from itertools import count
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import gridview, motion_points, pattern
    from .gridview import BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, ERROR, desktop_metrics, edited, watch_write
    from .pattern import Cycle, Step, CLOCKS, U32, U64, COLORS, number
else:
    import gridview, motion_points, pattern
    from gridview import BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, ERROR, desktop_metrics, edited, watch_write
    from pattern import Cycle, Step, CLOCKS, U32, U64, COLORS, number


SHAPES = {"ELLIPSE": "Ellipse", "RING": "Anneau", "SWING": "Aller-retour", "EIGHT": "Huit",
          "CUSTOM": "Déphasage libre"}
OFFSETS = {"ELLIPSE": 90, "RING": 90, "SWING": 0, "EIGHT": 45}
DIRECTIONS = ("Normal", "Inversé")
LAYERS = ("Absolu", "Relatif")
TAGS = count(1)
TIMEOUT = 6.
REVIEW = 30.
VISIBLE = 6


@dataclass(frozen=True)
class Spec:
    pan_id: int = 1
    tilt_id: int = 2
    shape: str = "ELLIPSE"
    pan: int = 32768
    tilt: int = 32768
    pan_amp: int = 16384
    tilt_amp: int = 8192
    period: int = 4000
    phase: int = 0
    spread: int = 90
    clock: str = "FREE"
    reverse: bool = False
    relative: bool = False
    offset: int = 90
    loop: motion_points.Loop | None = None

    @classmethod
    def points(cls, loop, *, pan_id=1, tilt_id=2, phase=0, spread=90, clock="FREE"):
        if not isinstance(loop, motion_points.Loop):
            raise ValueError("Définir un tracé de points.")
        return cls(pan_id=pan_id, tilt_id=tilt_id, shape="POINTS", period=loop.period,
                   phase=phase, spread=spread, clock=clock, relative=loop.relative, offset=0, loop=loop)


def check(n, title, low, high):
    if type(n) is not int or not low <= n <= high:
        raise ValueError(f"{title} entre {low} et {high}.")
    return n


@dataclass(frozen=True)
class Path:
    spec: Spec
    pan: Cycle
    tilt: Cycle
    pan_phase: int
    tilt_phase: int

    def phases(self, rank):
        delta = self.spec.spread * check(rank, "Rang interne", 0, 65535)
        return (self.pan_phase + delta) % 360, (self.tilt_phase + delta) % 360

    def sample(self, elapsed_ms, rank=0, speed=100):
        check(elapsed_ms, "Position en ms", 0, U64)
        check(speed, "Vitesse en pour cent", 0, 1600)
        x, y = self.phases(rank)
        return self.pan.sample(elapsed_ms, x, speed), self.tilt.sample(elapsed_ms, y, speed)

    def trace(self, resolution=360):
        """Un tour de référence, y compris la fermeture, indépendamment du gel du groupe."""
        check(resolution, "Résolution de l’aperçu", 4, 4096)
        x, y = self.pan_phase * self.spec.period * 100, self.tilt_phase * self.spec.period * 100
        for index in range(resolution + 1):
            position = self.pan.length * index // resolution
            yield self.pan.at(x + position), self.tilt.at(y + position)

    def body(self):
        s = self.spec
        suffix = " REL" if s.relative else ""
        commands = []
        for cycle, ident in ((self.pan, s.pan_id), (self.tilt, s.tilt_id)):
            commands.append(f"PATTERN {ident}{suffix} " + " ".join(step.token() for step in cycle.steps))
        for attr, ident, phase in (("PAN", s.pan_id, self.pan_phase), ("TILT", s.tilt_id, self.tilt_phase)):
            commands.append(f"CYCLE {attr} {ident} {phase} {s.spread} {s.clock}{suffix}")
        return " ; ".join(commands)

    def command(self, revision, tag):
        check(revision, "Révision", 0, U64)
        check(tag, "Numéro de requête", 0, U32)
        mode = "POINTS " if self.spec.loop else ""
        return f"PATTERNEDIT {revision} MOTION {tag} {mode}{self.body()}"


def build(spec):
    """Définir les deux cycles à partir de bornes entières, sans écrêtage implicite."""
    s = spec
    if not isinstance(s, Spec) or type(s.reverse) is not bool or type(s.relative) is not bool:
        raise ValueError("Couche ou sens incorrect.")
    if (type(s.shape) is not str or (s.shape not in SHAPES and s.shape != "POINTS")
            or type(s.clock) is not str or s.clock not in CLOCKS):
        raise ValueError("Choisir une forme et une horloge de la liste.")
    check(s.pan_id, "Motif PAN", 1, 65535)
    check(s.tilt_id, "Motif TILT", 1, 65535)
    if s.pan_id == s.tilt_id:
        raise ValueError("PAN et TILT demandent deux numéros de motif distincts.")
    for val, title in ((s.phase, "Phase"), (s.spread, "Écart"), (s.offset, "Décalage")):
        check(val, title, 0, 359)
    if s.shape == "POINTS":
        if (type(s.loop) is not motion_points.Loop or s.reverse or s.offset or s.relative != s.loop.relative
                or check(s.period, "Tour en ms", 2, U32) != s.loop.period):
            raise ValueError("Points incohérents. Les deux axes suivent le même temps et la même phase.")
        path = Path(s, *s.loop.cycles(), s.phase, s.phase)
        if len(path.body().encode("ascii")) > 4096:
            raise ValueError("Le tracé dépasse 4 096 octets. Réduire le nombre de points.")
        return path
    if s.loop is not None:
        raise ValueError("Choisir la forme Points libres pour appliquer le tracé.")
    check(s.pan_amp, "Amplitude PAN", 0, 65535)
    check(s.tilt_amp, "Amplitude TILT", 0, 65535)
    if s.shape == "RING":
        s = replace(s, tilt_amp=s.pan_amp)
    if not (s.pan_amp or s.tilt_amp):
        raise ValueError("Indiquer au moins une amplitude non nulle.")
    if s.shape not in ("SWING", "CUSTOM") and not (s.pan_amp and s.tilt_amp):
        raise ValueError("Cette forme demande une amplitude positive sur chaque axe.")
    count_tilt = 4 if s.shape == "EIGHT" else 2
    check(s.period, "Tour en ms", count_tilt, U32)
    if s.period % count_tilt:
        raise ValueError(f"Pour cette forme, la durée du tour doit être un multiple de {count_tilt} ms.")

    def axis(name, center, amplitude, count_steps):
        low = -65535 if s.relative else 0
        check(center, f"Centre {name}", low, 65535)
        limit = min(center-low, 65535-center)
        if amplitude > limit:
            raise ValueError(f"{name} sortirait des bornes. Amplitude maximale {limit} pour ce centre.")
        steps = tuple(Step(center+sign*amplitude, 0, s.period//count_steps, "SINE")
                      for sign in (1, -1) * (count_steps//2))
        return Cycle(steps, s.relative)

    pan = axis("PAN", s.pan, s.pan_amp, 2)
    tilt = axis("TILT", s.tilt, s.tilt_amp, count_tilt)
    shift = OFFSETS.get(s.shape, s.offset)
    phase = (s.phase + (180 if s.shape == "SWING" and s.reverse else 0)) % 360
    tilt_phase = (phase + (-shift if s.reverse else shift)) % 360
    return Path(s, pan, tilt, phase, tilt_phase)


@dataclass(frozen=True)
class Timing:
    phase: int
    spread: int
    clock: str

    def label(self):
        return f"Phase {self.phase}° · écart {self.spread}° · {self.clock}"


def assignment_label(source):
    if isinstance(source, Timing):
        return f"{source.phase}° +{source.spread}° {source.clock}"
    return {"NONE": "sans lien ici", "MIXED": "affectation mixte", None: "non lu"}[source]


def axis_view(parts, ident, role):
    """Accept an older steps-only answer, but never guess part of a timing."""
    raw = None
    if len(parts) >= 2 and parts[-2].startswith("affectation="):
        raw = parts[-2].split("=", 1)[1].split(":")
        parts = parts[:-2]+parts[-1:]
    axis = pattern.parse_view(parts, ident)
    if raw is None:
        return axis, None
    if raw[0] == role:
        if raw[1:] == ["NONE"]:
            return axis, "NONE"
        if axis.steps and axis.selection:
            if raw[1:] == ["MIXED"]:
                return axis, "MIXED"
            if len(raw) == 4 and raw[3] in CLOCKS:
                return axis, Timing(number(raw[1], "Phase", 0, 359), number(raw[2], "Écart", 0, 359), raw[3])
    raise ValueError(f"Affectation {role} absente ou incohérente.")


@dataclass(frozen=True)
class Pair:
    pan: pattern.Snapshot
    tilt: pattern.Snapshot
    grid: gridview.Snapshot
    pan_timing: Timing | str | None = None
    tilt_timing: Timing | str | None = None

    def __post_init__(self):
        if ((self.pan_timing is None) != (self.tilt_timing is None)
                or self.pan.ident == self.tilt.ident or self.pan.revision != self.tilt.revision
                or self.grid.revision != self.pan.revision or self.pan.speeds != self.tilt.speeds
                or self.pan.selection != self.tilt.selection or self.pan.selection != len(self.grid.points)
                or self.grid.group != 0):
            raise ValueError("Les deux motifs et la sélection ne correspondent plus. Relire l’ensemble.")

    @property
    def revision(self):
        return self.pan.revision

    def speed(self, clock):
        return self.pan.speeds[int(clock[4:])-1] if clock.startswith("SYNC") else 100

    def verify(self, path):
        s = path.spec
        if not self.pan.selection:
            raise ValueError("Sélectionner des projecteurs avec PAN et TILT, puis relire.")
        if (self.pan.ident, self.tilt.ident) != (s.pan_id, s.tilt_id):
            raise ValueError("Relire les deux numéros de motif.")
        for old in (self.pan, self.tilt):
            if old.steps and old.relative != s.relative:
                raise ValueError(f"Le motif {old.ident} a un autre type. Choisir un numéro libre.")
        if self.grid.blind and self.replacements(path):
            raise ValueError("En aveugle, prendre des numéros libres ou garder les pas existants à l’identique.")
        if self.revision == U64:
            raise ValueError("Limite de révision atteinte.")

    def replacements(self, path):
        return [old.ident for old, new in ((self.pan, path.pan), (self.tilt, path.tilt))
                if old.steps and old.steps != new.steps]

    def groups(self):
        ranks, _ = gridview.ranks(self.grid.points, self.grid.spread)
        groups = {}
        for ident, rank in ranks.items():
            groups.setdefault(rank, []).append(ident)
        return {rank: tuple(groups[rank]) for rank in sorted(groups)}

    def point_timing(self):
        if self.pan_timing == self.tilt_timing:
            if self.pan_timing in (None, "NONE"):
                return None
            if isinstance(self.pan_timing, Timing):
                return self.pan_timing
        raise ValueError(f"Vérifier les affectations. PAN {assignment_label(self.pan_timing)}, "
                         f"TILT {assignment_label(self.tilt_timing)}. Contrôler les rangs et les horloges.")

    def matches_assignments(self, path, previous):
        if self.pan_timing is None:
            return previous.pan_timing is None
        spread, clock = path.spec.spread, path.spec.clock
        return (self.pan_timing == Timing(path.pan_phase, spread, clock)
                and self.tilt_timing == Timing(path.tilt_phase, spread, clock))

    def recover(self, spec):
        """Reprendre les pas uniquement si le générateur les reproduit à l'identique."""
        p, t = self.pan.steps, self.tilt.steps
        fail = "Choisir deux motifs compatibles, en demi-cosinus égaux sans maintien, maximum en tête."
        if (len(p) != 2 or len(t) not in (2, 4) or self.pan.relative != self.tilt.relative
                or self.pan.ident != spec.pan_id or self.tilt.ident != spec.tilt_id):
            raise ValueError(fail)
        shape = spec.shape
        if len(t) == 4:
            shape = "EIGHT"
        elif p[0].level == p[1].level or t[0].level == t[1].level:
            shape = "SWING"
        elif shape in ("EIGHT", "RING"):
            shape = "ELLIPSE"
        draft = replace(spec, shape=shape, relative=self.pan.relative, period=p[0].fade*2,
                        pan=(p[0].level+p[1].level)//2, pan_amp=(p[0].level-p[1].level)//2,
                        tilt=(t[0].level+t[1].level)//2, tilt_amp=(t[0].level-t[1].level)//2,
                        offset=OFFSETS.get(shape, spec.offset))
        try:
            path = build(draft)
        except ValueError as exc:
            raise ValueError(fail) from exc
        if path.pan.steps != p or path.tilt.steps != t:
            raise ValueError(fail)
        return draft


@dataclass
class Review:
    spec: Spec
    pair: Pair
    deadline: float
    approved: bool = False


@dataclass
class Request:
    tags: dict
    answers: dict
    deadline: float
    review: Review | None = None
    result: Review | None = None
    assignments: dict = field(default_factory=dict)


@dataclass
class Write:
    tag: int
    review: Review
    deadline: float


def label(parent, text="", color=DIM, size=13, **kw):
    return tk.Label(parent, bg=parent["bg"], fg=color, text=text, anchor="w",
                    font=("Helvetica", -size, "bold"), **kw)


def enable(button, active):
    button.configure(state="normal" if active else "disabled")


def pad(widget, extra=3):
    return max(0, min(extra, (34-widget.winfo_reqheight())//2))


def timed_out(obj):
    return time.monotonic() >= obj.deadline


class Motion:
    """Deux motifs et la répartition forment un seul instantané de travail."""

    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = w = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        w.title("GrandFA   /   Trajectoires PAN et TILT")
        w.geometry("992x644")
        w.minsize(936, 608)
        self.closed = self.changing = False
        self.drawing = self.timer = self.pending = self.review = self.pair = self.process = None
        self.last_revision = self.page = 0
        self.rows = ()
        self.restore = None
        self.fit = True
        self.saved_amplitude, self.saved_offset = None, "90"
        self.loop = self.points_editor = None
        self.masks, self.derived = {}, {}
        self.form = {key: tk.StringVar(w, value) for key, value in {
            "pan_id": "1", "tilt_id": "2", "shape": SHAPES["ELLIPSE"], "layer": LAYERS[0],
            "pan": "32768", "tilt": "32768", "pan_amp": "16384", "tilt_amp": "8192",
            "period": "4000", "phase": "0", "spread": "90", "offset": "90",
            "clock": "FREE", "direction": DIRECTIONS[0], "probe": "0",
        }.items()}
        self._layout()
        for key, var in self.form.items():
            watch_write(w, var, lambda *a, key=key: self.changed(key))
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Escape>", self.cancel, add="+")
        w.bind("<Unmap>", self.unmap, add="+")
        w.bind("<FocusOut>", self.focus_out, add="+")
        self.read()
        self.timer = w.after(250, self.tick)

    def _layout(self):
        w = self.win
        heading = tk.Frame(w, bg=BG)
        heading.pack(fill="x", pady=(0, 6))
        label(heading, "Trajectoires", INK, 20).pack(side="left")
        label(heading, "PAN   /   TILT", LIVE, 14).pack(side="left", padx=12)
        self.read_button = ttk.Button(heading, text="Relire motifs et grille", command=self.read)
        self.read_button.pack(side="right", ipady=pad(self.read_button))
        self.points_button = ttk.Button(heading, text="Points libres…", command=self.open_points)
        self.points_button.pack(side="right", ipady=pad(self.points_button), padx=(0, 5))
        self.badge = label(heading, width=1)
        self.badge.pack(side="left", expand=True, fill="x", padx=8)
        actions = tk.Frame(w, bg=BG, height=54)
        actions.pack(side="bottom", fill="x", pady=(6, 0))
        actions.pack_propagate(False)
        self.confirm_button = ttk.Button(actions, text="Confirmer", width=11, command=self.confirm)
        self.cancel_button = ttk.Button(actions, text="Annuler", width=9, command=self.cancel)
        self.prepare_button = ttk.Button(actions, text="Préparer…", width=11, command=self.prepare)
        for btn in (self.confirm_button, self.cancel_button, self.prepare_button):
            btn.pack(side="right", ipady=5, padx=(3, 0))
        self.notice = label(actions, width=1, height=3, justify="left", wraplength=410)
        # Reserve three complete lines at the local font metrics, including
        # the theme border, even while the initial warning is still empty.
        actions.configure(height=max(54, self.notice.winfo_reqheight()))
        self.notice.pack(side="left", expand=True, fill="both")
        self.notice.bind("<Configure>", lambda e: self.notice.configure(wraplength=max(300, e.width-6)))
        body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=4, minsize=438)
        body.grid_columnconfigure(1, weight=1, minsize=429)
        preview = tk.Frame(body, bg=PANEL, padx=9, pady=6)
        preview.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        params = tk.Frame(body, bg=PANEL, padx=11, pady=7)
        params.grid(row=0, column=1, sticky="nsew")
        self._preview(preview)
        self._settings(params)

    def _preview(self, parent):
        bar = tk.Frame(parent, bg=PANEL)
        bar.pack(fill="x", pady=(0, 3))
        self.fit_button = ttk.Button(bar, text="Plage entière", width=13, command=self.toggle_fit)
        self.fit_button.pack(side="right")
        self.chart_title = label(bar, "Aperçu local    ·    positions en codes", INK, width=1)
        self.chart_title.pack(side="left", expand=True, fill="x")
        self.table = table = tk.Frame(parent, bg=PANEL)
        table.pack(fill="x", side="bottom")
        self.cells = []
        for i, (name, minimum) in enumerate(zip(("Rang", "Appareil(s)", "P° / T°", "PAN", "TILT"),
                                                 (54, 95, 84, 66, 66))):
            table.grid_columnconfigure(i, minsize=minimum, weight=1)
            label(table, name, size=12, width=1).grid(row=0, column=i, sticky="ew")
        for row in range(1, VISIBLE+1):
            items = []
            for column in range(5):
                cell = label(table, color=INK, size=12, width=1, pady=0)
                cell.grid(row=row, column=column, sticky="ew")
                items.append(cell)
            self.cells.append(items)
        nav = tk.Frame(parent, bg=PANEL)
        nav.pack(fill="x", side="bottom", pady=(2, 0))
        self.forward = ttk.Button(nav, text="Suite", width=6, command=lambda: self.turn(1))
        self.backward = ttk.Button(nav, text="Retour", width=7, command=lambda: self.turn(-1))
        self.forward.pack(side="right")
        self.backward.pack(side="right")
        self.rank_info = label(nav, color=INK, width=1)
        self.rank_info.pack(side="left", expand=True, fill="x")
        seek = tk.Frame(parent, bg=PANEL)
        seek.pack(fill="x", side="bottom", pady=(5, 0))
        label(seek, "Sonde (ms)").pack(side="left", padx=(0, 3))
        ttk.Entry(seek, textvariable=self.form["probe"], width=11, justify="right").pack(side="left")
        ttk.Button(seek, text="Début", width=6, command=lambda: self.form["probe"].set("0")).pack(side="right")
        self.slider = ttk.Scale(seek, from_=0, to=1000, command=self.slide, orient="horizontal")
        self.slider.pack(side="left", expand=True, fill="x", padx=6)
        self.canvas = tk.Canvas(parent, width=130, height=134, bg=FIELD, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.queue_draw)

    def _settings(self, parent):
        def group():
            frame = tk.Frame(parent, bg=PANEL)
            frame.pack(fill="x", pady=(0, 3))
            return frame

        def slot(frame, col, name, key, choices=None, width=7):
            frame.grid_columnconfigure(col, weight=1)
            label(frame, name).grid(row=0, column=col, sticky="w", padx=(0, 3))
            if choices:
                box = ttk.Combobox(frame, textvariable=self.form[key], state="readonly",
                                   values=choices, width=width)
            else:
                box = ttk.Entry(frame, textvariable=self.form[key], justify="right", width=width)
            box.grid(row=1, column=col, sticky="ew", ipady=pad(box), padx=(0, 4))
            return box

        choices = group()
        self.shapes = slot(choices, 0, "Forme", "shape", tuple(SHAPES.values()), 15)
        self.masks["layer"] = slot(choices, 1, "Couche", "layer", LAYERS, 7)
        self.masks["direction"] = slot(choices, 2, "Sens", "direction", DIRECTIONS, 7)
        axes = group()
        self.headers = []
        for col, title in enumerate(("Axe", "Motif", "Centre", "Amplitude")):
            self.headers.append(label(axes, title))
            self.headers[-1].grid(row=0, column=col, sticky="w")
            if col:
                axes.grid_columnconfigure(col, weight=1)
        for idx, axis in enumerate(("pan", "tilt"), 1):
            label(axes, axis.upper(), LIVE, 14).grid(row=idx, column=0, sticky="w", padx=(0, 7))
            for col, key in enumerate((axis+"_id", axis, axis+"_amp"), 1):
                entry = ttk.Entry(axes, textvariable=self.form[key], justify="right", width=7)
                entry.grid(row=idx, column=col, sticky="ew", ipady=pad(entry), pady=1, padx=(0, 4))
                if col != 1:
                    self.masks[key] = entry
                if key == "tilt_amp":
                    self.tilt_amplitude = entry
        angles = group()
        slot(angles, 0, "Phase (°)", "phase", width=5)
        self.offset = slot(angles, 1, "Décalage T (°)", "offset", width=5)
        self.masks["offset"] = self.offset
        self.offset.configure(state="readonly")
        slot(angles, 2, "Écart (°)", "spread", width=5)
        spread = ttk.Button(angles, text="Répartir", width=8, command=self.distribute)
        spread.grid(row=1, column=3, sticky="ew", ipady=pad(spread, 2))
        timing = group()
        self.masks["period"] = slot(timing, 0, "Tour (ms)", "period", width=10)
        slot(timing, 1, "Horloge", "clock", CLOCKS, 7)
        label(timing, "Vitesse locale").grid(row=0, column=2, columnspan=2, sticky="w")
        self.ratios = []
        for col, (text, factor) in enumerate((("÷ 2", 2), ("× 2", .5)), 2):
            button = ttk.Button(timing, text=text, width=4, command=lambda f=factor: self.adjust(f))
            button.grid(row=1, column=col, sticky="ew", ipady=pad(button, 2))
            self.ratios.append(button)
        self.pace = label(parent, color=GOLD, width=1, wraplength=384, height=2, justify="left")
        self.pace.pack(fill="x", pady=(0, 5))
        ttk.Separator(parent).pack(fill="x", pady=(0, 4))
        row = group()
        label(row, "Motifs lus · phase + écart", INK, 14).pack(side="left")
        self.recover_button = ttk.Button(row, width=18, text="Reprendre les pas", command=self.recover)
        self.recover_button.pack(side="right")
        self.comparison = [label(parent, width=1, size=12) for _ in range(2)]
        for row in self.comparison:
            row.pack(fill="x", pady=1)
        self.detail = label(parent, width=1, height=3, size=13, justify="left", wraplength=385)
        self.detail.pack(fill="x", pady=(2, 0))
        self.detail.bind("<Configure>", lambda e: self.detail.configure(wraplength=max(310, e.width-3)))

    def ids(self):
        pan = number(self.form["pan_id"].get(), "Motif PAN", 1, 65535)
        tilt = number(self.form["tilt_id"].get(), "Motif TILT", 1, 65535)
        if pan == tilt:
            raise ValueError("Choisir deux numéros de motif distincts.")
        return pan, tilt

    @property
    def free(self):
        return self.form["shape"].get() == motion_points.TITLE

    def open_points(self):
        if self.closed or self.review or self.pending:
            return
        if self.points_editor:
            self.points_editor.win.lift()
            return self.points_editor
        loop = self.loop or motion_points.Loop.starter(self.form["layer"].get() == LAYERS[1])
        self.points_editor = motion_points.Editor(self, loop)
        self.controls()
        self.say("Éditeur de points ouvert. Garder ou fermer le brouillon avant de préparer.", GOLD)
        return self.points_editor

    def recorded_loop(self):
        if (self.closed or self.pending or not self.connected() or not self.pair
                or self.ids() != (self.pair.pan.ident, self.pair.tilt.ident)):
            raise ValueError("Fermer le brouillon et relire les deux motifs dans Trajectoires.")
        loop = motion_points.Loop.from_pair(self.pair)
        self.pair.point_timing()
        return loop

    def point_source(self):
        # Compare with the exact read and the local fields at "Reprendre".
        # A user can still change the parent window while editing points.
        draft = tuple(self.form[k].get() for k in ("phase", "spread", "clock"))
        return self.pair, self.pair.point_timing(), draft

    def points_finished(self, editor):
        if self.points_editor is editor:
            self.points_editor = None
            if not self.closed:
                self.say("Éditeur de points fermé. Aucun ordre envoyé.")
                self.queue_draw()

    def use_points(self, editor, loop):
        if self.points_editor is not editor or self.closed or self.pending or self.review:
            return
        timing = None
        if editor.source is not None:
            source, timing, draft = editor.source
            if self.pair is not source or not self.connected() or self.point_source()[2] != draft:
                editor.say("Source ou saisie modifiée. Reprendre la paire après vérification ou annuler.", ERROR)
                return
        self.loop = loop
        editor.close()
        self.shapes.configure(values=(*SHAPES.values(), motion_points.TITLE))
        self.form["shape"].set(motion_points.TITLE)
        if timing is not None:
            for key in ("phase", "spread", "clock"):
                self.form[key].set(str(getattr(timing, key)))
            self.say(f"Tracé gardé localement. {timing.label()}. Vérifier la sonde avant de préparer.", LIVE)
        else:
            self.say("Tracé gardé localement. Contrôler les deux motifs, la couche, la phase et l’horloge.", LIVE)

    def point_fields(self):
        # Afficher les bornes sans modifier la saisie des formes géométriques.
        active = self.free and self.loop is not None
        if active:
            a, b, c, d = self.loop.limits()
            data = dict(pan=a, pan_amp=b, tilt=c, tilt_amp=d, offset=0, period=self.loop.period,
                        layer=LAYERS[int(self.loop.relative)], direction="Points")
            for key, value in data.items():
                if key not in self.derived:
                    self.derived[key] = tk.StringVar(self.win)
                self.derived[key].set(value)
        for key, widget in self.masks.items():
            combo = key in ("direction", "layer")
            state = ("disabled" if combo else "readonly") if active else ("readonly" if combo else "normal")
            widget.configure(textvariable=(self.derived if active else self.form)[key], state=state)
        self.headers[2].configure(text="Minimum" if active else "Centre")
        self.headers[3].configure(text="Maximum" if active else "Amplitude")
        for button in self.ratios:
            enable(button, not active)

    def spec(self):
        data = {key: value.get() for key, value in self.form.items()}
        if self.free:
            pan, tilt = self.ids()
            return Spec.points(self.loop, pan_id=pan, tilt_id=tilt, clock=data["clock"],
                               phase=number(data["phase"], "Phase", 0, 359),
                               spread=number(data["spread"], "Écart", 0, 359))
        if (data["shape"] not in SHAPES.values() or data["layer"] not in LAYERS
                or data["direction"] not in DIRECTIONS):
            raise ValueError("Choisir une forme, une couche et un sens dans les listes.")
        pan, tilt = self.ids()
        return Spec(
            pan_id=pan, tilt_id=tilt, shape=next(k for k, v in SHAPES.items() if v == data["shape"]),
            pan=gridview.signed(data["pan"], "Centre PAN"), tilt=gridview.signed(data["tilt"], "Centre TILT"),
            pan_amp=number(data["pan_amp"], "Amplitude PAN", 0, 65535),
            tilt_amp=number(data["tilt_amp"], "Amplitude TILT", 0, 65535),
            period=number(data["period"], "Tour en ms", 2, U32),
            phase=number(data["phase"], "Phase", 0, 359),
            offset=number(data["offset"], "Décalage TILT", 0, 359),
            spread=number(data["spread"], "Écart", 0, 359),
            clock=data["clock"], relative=data["layer"] == LAYERS[1], reverse=data["direction"] == DIRECTIONS[1],
        )

    def changed(self, key):
        if self.changing or self.closed:
            return
        if key == "probe":
            self.queue_draw()
            return
        self.restore = None
        self.cancel()
        if key in ("pan_id", "tilt_id"):
            if not isinstance(self.pending, Write):
                self.invalidate("Numéro modifié. Relire les deux motifs et la grille.", GOLD)
            else:
                self.clear_pair()
        self.changing = True
        try:
            form = self.form
            if key == "shape":
                self.point_fields()
            if key == "layer" and not self.free:
                old, new = ("32768", "0") if form["layer"].get() == LAYERS[1] else ("0", "32768")
                for axis in ("pan", "tilt"):
                    if form[axis].get() == old:
                        form[axis].set(new)
            if key in ("shape", "pan_amp", "tilt_amp") and not self.free:
                ring = form["shape"].get() == SHAPES["RING"]
                if ring:
                    if self.saved_amplitude is None:
                        self.saved_amplitude = form["tilt_amp"].get()
                    form["tilt_amp"].set(form["pan_amp"].get())
                elif self.saved_amplitude is not None:
                    form["tilt_amp"].set(self.saved_amplitude)
                    self.saved_amplitude = None
                self.tilt_amplitude.configure(state="readonly" if ring else "normal")
            if key == "shape" and not self.free:
                custom = form["shape"].get() == SHAPES["CUSTOM"]
                self.offset.configure(state="normal" if custom else "readonly")
                if custom:
                    form["offset"].set(self.saved_offset)
                else:
                    shape = next((k for k, v in SHAPES.items() if v == form["shape"].get()), None)
                    form["offset"].set(str(OFFSETS.get(shape, 90)))
            if key == "offset" and form["shape"].get() == SHAPES["CUSTOM"]:
                self.saved_offset = form["offset"].get()
        finally:
            self.changing = False
        self.queue_draw()

    def recover(self):
        if self.pending or self.review or not self.pair or self.points_editor:
            return
        if not self.connected():
            self.lost()
            return
        if self.free:
            self.open_points().load()
            return
        try:
            if self.restore is None:
                spec = self.pair.recover(self.spec())
                self.restore = (self.spec(), self.saved_amplitude)
                self.saved_amplitude = None
                info = "Pas repris localement. Vérifier le sens, les phases, l’écart et l’horloge avant de confirmer."
            else:
                spec, self.saved_amplitude = self.restore
                self.restore = None
                info = "Brouillon retrouvé."
            self.changing = True
            for key in ("period", "pan", "tilt", "pan_amp", "tilt_amp", "offset"):
                self.form[key].set(str(getattr(spec, key)))
            self.form["shape"].set(SHAPES[spec.shape])
            self.form["layer"].set(LAYERS[int(spec.relative)])
            self.tilt_amplitude.configure(state="readonly" if spec.shape == "RING" else "normal")
            self.offset.configure(state="normal" if spec.shape == "CUSTOM" else "readonly")
            self.say(info, LIVE)
        except ValueError as exc:
            self.say(str(exc), ERROR)
        finally:
            self.changing = False
            self.queue_draw()

    def adjust(self, factor):
        if self.free:
            self.say("Régler les temps de chaque pas dans Points libres.", GOLD)
            return
        try:
            value = number(self.form["period"].get(), "Tour en ms", 2, U32)
            divisor = 4 if self.form["shape"].get() == SHAPES["EIGHT"] else 2
            updated = value * factor
            if updated < divisor or updated > U32 or updated % divisor:
                raise ValueError(f"Le nouveau tour doit être un multiple de {divisor} ms, dans les limites du moteur.")
            self.form["period"].set(str(int(updated)))
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def distribute(self):
        if not self.rows:
            self.say("Relire la sélection pour la répartir sur un tour.", GOLD)
            return
        span = self.rows[-1][0]+1
        self.form["spread"].set(str(max(1, pattern.nearest(360, span)) % 360))
        if span > 360:
            self.say("Plus de 360 rangs. Un degré par rang, plusieurs tours peuvent se superposer.", GOLD)
        elif 360 % span:
            self.say("Écart arrondi au degré entier. Vérifier les positions par rang.", GOLD)

    def toggle_fit(self):
        self.fit = not self.fit
        self.fit_button.configure(text="Plage entière" if self.fit else "Cadrer")
        self.queue_draw()

    def turn(self, direction):
        self.page = min(max(0, self.page+direction*VISIBLE), max(0, (len(self.rows)-1)//VISIBLE*VISIBLE))
        self.queue_draw()

    def speed(self, clock):
        return self.pair.speed(clock) if self.pair else 100

    def slide(self, value):
        if self.changing or self.closed:
            return
        try:
            spec = build(self.spec()).spec
            speed = self.speed(spec.clock)
            if speed:
                self.form["probe"].set(str(pattern.nearest(round(float(value))*spec.period*100, speed*1000)))
        except ValueError:
            pass

    def queue_draw(self, *_):
        if not self.closed and self.drawing is None:
            self.drawing = self.win.after_idle(self.draw)

    def draw(self):
        self.drawing = None
        if self.closed:
            return
        self.canvas.delete("all")
        for key in (*self.comparison, self.pace, self.detail, self.rank_info):
            key.configure(text="")
        for row in self.cells:
            for cell in row:
                cell.configure(text="")
        ready = False
        try:
            path = build(self.spec())
            self.compare(path)
            self.plot(path)
            if self.pair:
                self.pair.verify(path)
                ready = True
        except ValueError as exc:
            self.detail.configure(text=str(exc), fg=ERROR)
        self.controls(ready)

    def controls(self, ready=False):
        busy = self.pending is not None
        available = not busy and not self.points_editor
        enable(self.read_button, available)
        enable(self.points_button, not busy and not self.review)
        self.recover_button.configure(text="Reprendre la paire" if self.free else
                                      "Rétablir la saisie" if self.restore else "Reprendre les pas")
        enable(self.recover_button, available and not self.review and self.pair
               and self.pair.pan.steps and self.pair.tilt.steps)
        enable(self.prepare_button, ready and self.review is None and available and self.connected())
        enable(self.confirm_button, self.review is not None and not self.review.approved and not busy)
        enable(self.cancel_button, self.review is not None)
        enable(self.backward, self.page > 0)
        enable(self.forward, self.page+VISIBLE < len(self.rows))
        if self.pair:
            mode = "AVEUGLE" if self.pair.grid.blind else "DIRECT"
            text = f"{mode} · {self.pair.pan.selection} ID · r{self.pair.revision}"
            self.badge.configure(text=text, fg=LIVE if self.pair.grid.blind else GOLD)
        else:
            self.badge.configure(text="Brouillon local    ·    sélection à relire", fg=DIM)

    def compare(self, path):
        s = path.spec
        minimum = min(ms for axis in (path.pan, path.tilt)
                      for step in axis.steps for ms in (step.hold, step.fade) if ms)
        speed = self.speed(s.clock)
        nominal = s.clock.startswith("SYNC") and not self.pair
        timing = "100 % supposés" if nominal else f"{speed} %"
        if speed == 0:
            duration = "groupe figé, sonde à l’origine"
        else:
            effective = s.period*100/speed
            duration = f"tour {effective:g} ms" if effective < 1 else f"tour {effective:,.2f} ms"
            duration = duration.replace(",", " ").replace(".", ",")
        warning = speed > 0 and minimum*100 < 25*speed
        cuts = s.loop.cuts if s.loop else 0
        note = ("Pas < 25 ms à 40 Hz." if warning else "")
        if cuts:
            note += f" Sauts en pointillés {cuts}."
        self.pace.configure(text=f"Sonde {s.clock} · {timing} · {duration}\n"
                            + (note.strip() or "Origine locale, sans lecture de la frise."),
                            fg=GOLD if warning or cuts or not speed or nominal else DIM)
        for i, (name, ident, axis) in enumerate((("PAN", s.pan_id, path.pan), ("TILT", s.tilt_id, path.tilt))):
            old = (self.pair.pan, self.pair.tilt)[i] if self.pair else None
            color = DIM
            info = f"{len(axis.steps)} points" if s.loop else f"{len(axis.steps)} × {axis.steps[0].fade} ms"
            if old is None:
                status = "à relire"
            elif not old.steps:
                status, color = "libre", LIVE
            else:
                source = (self.pair.pan_timing, self.pair.tilt_timing)[i]
                phase = (path.pan_phase, path.tilt_phase)[i]
                info = assignment_label(source)
                if isinstance(source, Timing) and source.clock.startswith("SYNC"):
                    info += f" {self.pair.speed(source.clock)} %"
                if old.relative != s.relative:
                    status, color = "type différent", ERROR
                elif old.steps != axis.steps:
                    status, color = f"{len(old.steps)} pas à remplacer", GOLD
                elif source in (None, "NONE", "MIXED"):
                    status, color = "mêmes pas", GOLD if source == "MIXED" else DIM
                elif source != Timing(phase, s.spread, s.clock):
                    status, color = "réglage différent", GOLD
                else:
                    status, color = "réglage identique", LIVE
            text = f"{name} {ident} · {status} · {info}"
            self.comparison[i].configure(text=text, fg=color)
        if self.pair and self.pair.grid.blind:
            text = "En aveugle, seuls les numéros libres et les pas inchangés sont autorisés."
        elif self.pair and self.pair.replacements(path):
            text = "Une modification de motif se répercute sur tous ses usages, y compris les lectures en cours."
        elif self.pair and any(isinstance(t, Timing) and t.clock == "FREE"
                               for t in (self.pair.pan_timing, self.pair.tilt_timing)):
            text = "FREE · Les phases lues sont celles du départ. Les origines peuvent différer entre ID, même à réglage identique."
        elif s.relative:
            text = "Les écarts s’ajoutent à la base de chaque projecteur. La somme finale peut être limitée."
        else:
            text = "Codes 16 bits avant calibration. Les angles de phase se rapportent au tour complet."
        self.detail.configure(text=text, fg=DIM)

    def plot(self, path):
        s, c = path.spec, self.canvas
        w, h = max(220, c.winfo_width()), max(120, c.winfo_height())
        speed = self.speed(s.clock)
        t = self.probe()
        self.changing = True
        try:
            self.slider.configure(state="normal" if speed else "disabled")
            # L’extrémité du curseur reste accessible, même pour une durée non entière.
            total = s.period * 100
            tick = 1000 if speed and t and t == pattern.nearest(total, speed) else (
                (t*speed % total) * 1000/total)
            self.slider.set(tick)
        finally:
            self.changing = False
        if s.loop:
            a, b, d, e = s.loop.limits(self.fit)
            cx, cy, ax, ay = (a+b)/2, (d+e)/2, (b-a)/2, (e-d)/2
        elif self.fit:
            cx, cy = s.pan, s.tilt
            ax, ay = s.pan_amp, s.tilt_amp
        else:
            cx = cy = 0 if s.relative else 32767.5
            ax = ay = 65535 if s.relative else 32767.5
        scale = min((w-76)/(2*max(1, ax)), (h-56)/(2*max(1, ay)))
        x0, y0 = w/2, h/2

        def xy(x, y):
            return x0 + (x-cx)*scale, y0 - (y-cy)*scale

        left, top = xy(cx-ax, cy+ay)
        right, bottom = xy(cx+ax, cy-ay)
        for index in range(-4, 5):
            x = x0 + index * (right-left)/8
            y = y0 + index * (bottom-top)/8
            stroke = "#415b66" if not index else "#283a42"
            c.create_line(x, 20, x, h-20, fill=stroke)
            c.create_line(18, y, w-18, y, fill=stroke)
        c.create_rectangle(left, top, right, bottom, outline="#49616a", dash=(2, 3))
        small = ("Helvetica", -11, "bold")
        c.create_text(9, 11, text=f"TILT   {int(cy+ay)}", anchor="w", fill=DIM, font=small)
        c.create_text(9, h-11, text=f"TILT   {int(cy-ay)}", anchor="w", fill=DIM, font=small)
        c.create_text(w-9, 11, text=f"PAN   {int(cx-ax)}  →  {int(cx+ax)}", anchor="e", fill=DIM, font=small)
        c.create_text(w-9, h-11, text="ÉCARTS" if s.relative else "ABSOLU", anchor="e", fill=DIM, font=small)
        if s.loop:
            motion_points.draw_edges(c, s.loop.points, xy)
            for i, point in enumerate(s.loop.points):
                x, y = xy(point.pan, point.tilt)
                c.create_oval(x-3, y-3, x+3, y+3, outline=INK, fill=FIELD)
                if not i:
                    c.create_text(x, y-11, text="1", font=small, fill=INK)
        else:
            line = tuple(xy(*p) for p in path.trace())
            c.create_line(*line, fill="#5fa7b4", width=2)
            # Flèche dans une portion suffisamment longue, même sur un aller-retour.
            for i in range(10, 360, 9):
                a, b = line[i-9], line[i]
                if abs(a[0]-b[0])+abs(a[1]-b[1]) >= 6:
                    c.create_line(a, b, fill=INK, width=2, arrow="last", arrowshape=(7, 9, 4))
                    break
            pivot_x, pivot_y = xy(s.pan, s.tilt)
            c.create_line(pivot_x-5, pivot_y, pivot_x+5, pivot_y, fill=INK)
            c.create_line(pivot_x, pivot_y-5, pivot_x, pivot_y+5, fill=INK)
        if self.rows:
            shown = self.rows[self.page:self.page+VISIBLE]
            axis = next(k for k, v in gridview.AXES.items() if v == self.pair.grid.spread.axis)
            marker = f"{axis}    ·    rangs {self.page+1}–{self.page+len(shown)} sur {len(self.rows)}"
        else:
            shown = tuple((i, ()) for i in range(4))
            marker = "4 rangs fictifs    ·    exemple local"
        self.rank_info.configure(text=marker)
        self.chart_title.configure(text="Sonde locale    ·    origine théorique" + ("    ·    gel" if not speed else ""))
        coincident = {}
        for i, (rank, ids) in enumerate(shown):
            phases = path.phases(rank)
            pan, tilt = path.sample(t, rank, speed)
            x, y = xy(pan, tilt)
            color = COLORS[i]
            names = "—" if not ids else str(ids[0]) + (f"  +{len(ids)-1}" if len(ids) > 1 else "")
            data = (str(rank+1), names, f"{phases[0]} / {phases[1]}", str(pan), str(tilt))
            for cell, item in zip(self.cells[i], data):
                cell.configure(text=item, fg=color)
            coincident.setdefault((x, y), []).append((i, rank+1))
        for (x, y), values in coincident.items():
            i, n = values[0]
            color = COLORS[i]
            for index, (other, _) in reversed(tuple(enumerate(values))):
                radius = 5+2*index
                c.create_oval(x-radius, y-radius, x+radius, y+radius,
                              fill=FIELD if index else color, outline=COLORS[other], width=1)
            east = x > w*.65
            c.create_text(x+(-10 if east else 10), y+(-12 if y>h/2 else 12), anchor="e" if east else "w",
                          fill=color, text=str(n)+(f" ×{len(values)}" if len(values)>1 else ""), font=small)

    def say(self, text, color=DIM):
        if not self.closed:
            self.notice.configure(text=" ".join(text.split())[:205], fg=color)

    def clear_pair(self):
        self.pair = self.restore = None
        self.rows = ()
        self.page = 0

    def connected(self):
        try:
            return (not self.closed and not self.desk.closing and self.process is not None
                    and self.desk.proc is self.process and self.process.poll() is None)
        except (ValueError, OSError):
            return False

    def invalidate(self, text, color=ERROR):
        self.pending = self.review = None
        self.clear_pair()
        self.say(text, color)
        self.controls()
        self.queue_draw()

    def lost(self):
        unknown = isinstance(self.pending, Write)
        self.process = None
        self.last_revision = 0
        self.invalidate("Liaison modifiée. " + ("Résultat de l’ordre inconnu. " if unknown else "")
                        + "Relire les motifs et la grille avant de reprendre.")

    def read(self):
        if self.closed or self.desk.closing or self.pending or self.points_editor:
            return
        self.cancel()
        if self.process is not self.desk.proc:
            self.process = self.desk.proc
            self.last_revision = 0
        if not self.connected():
            self.lost()
            return
        self.clear_pair()
        self.request()

    def request(self, review=None, result=None):
        try:
            pan, tilt = self.ids()
            if not self.connected():
                self.lost()
                return
            p, t = next(pattern.TAGS) & U32, next(pattern.TAGS) & U32
            g = (next(gridview.REQUESTS)-1) % U32 + 1
            while g in (p, t):
                g = (next(gridview.REQUESTS)-1) % U32 + 1
            refs = {("PATTERNVIEW", f"#{p}"): pan, ("PATTERNVIEW", f"#{t}"): tilt, ("GRIDVIEW", f"#{g}"): 0}
            self.pending = pending = Request(refs, {}, time.monotonic()+TIMEOUT, review, result)
            self.controls()
            self.say("Contrôle final des motifs et de la sélection…" if review else
                     "Ordre confirmé. Vérification des deux motifs…" if result else
                     "Lecture des deux motifs et des rangs…")
            self.queue_draw()
            for (verb, tag), ident in refs.items():
                if self.pending is not pending:
                    break
                if not self.connected():
                    self.lost()
                    break
                role = " MOTION PAN" if ident == pan else " MOTION TILT" if ident == tilt else ""
                self.desk.dispatch(f"{verb} {ident} {tag[1:]}{role}")
        except (ValueError, OSError) as exc:
            self.invalidate(f"Lecture interrompue. {exc}")

    def prepare(self):
        if self.closed or self.pending or self.review or self.pair is None or self.points_editor:
            return
        if not self.connected():
            self.lost()
            return
        try:
            path = build(self.spec())
            self.pair.verify(path)
            self.probe()
            s = path.spec
            self.review = Review(s, self.pair, time.monotonic()+REVIEW)
            mode = "Aveugle" if self.pair.grid.blind else "Direct"
            changed = self.pair.replacements(path)
            points = f" · {len(s.loop.points)} points" if s.loop else ""
            layer = LAYERS[int(s.relative)].lower()
            text = f"{mode} · {self.pair.pan.selection} ID{points} · deux axes en {layer}."
            if len(changed) == 2:
                text += f" Remplacement de {s.pan_id}, {s.tilt_id} (PAN, TILT), même en lecture."
            else:
                text += f" PAN {s.pan_id} + TILT {s.tilt_id}."
                if changed:
                    text += f" Remplacement de {changed[0]}, même en lecture."
            if changed or not self.pair.grid.blind:
                text += " Mouvement possible."
            self.say(text, GOLD)
            self.controls()
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def probe(self):
        return number(self.form["probe"].get(), "Sonde en ms", 0, U64)

    def validate_review(self, review):
        if (self.review is not review or self.pair is not review.pair or timed_out(review)
                or build(self.spec()).spec != review.spec):
            raise ValueError("Proposition modifiée ou périmée. Reprendre la préparation.")
        self.probe()

    def confirm(self):
        if self.closed or self.pending or not self.review or self.review.approved:
            return
        if not self.connected():
            self.lost()
            return
        try:
            self.validate_review(self.review)
            self.review.approved = True
            self.request(review=self.review)
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), GOLD)

    def cancel(self, _event=None):
        if self.closed or not self.review:
            return
        if isinstance(self.pending, Request) and self.pending.review:
            self.pending = None
        self.review = None
        self.say("Préparation annulée. Aucun ordre envoyé.", GOLD)
        self.controls()
        self.queue_draw()

    def accept(self, request):
        pan, tilt = self.ids()
        answers = request.answers
        if set(answers) != {pan, tilt, 0}:
            raise ValueError("Numéros de motif modifiés pendant la consultation.")
        pair = Pair(answers[pan], answers[tilt], answers[0],
                    request.assignments[pan], request.assignments[tilt])
        if pair.revision < self.last_revision:
            raise ValueError("Relevé plus ancien que la dernière révision.")
        self.last_revision = pair.revision
        self.pending = None
        if request.review:
            review = request.review
            self.validate_review(review)
            if (not review.approved or pair != review.pair
                    or tuple(pair.grid.points) != tuple(review.pair.grid.points)):
                raise ValueError("Révision, mode, motifs ou sélection modifiés. Relire avant de confirmer.")
            self.submit(pair, review)
            return
        if request.result:
            old = request.result.pair
            path = build(request.result.spec)
            if (pair.revision != old.revision+1 or not pair.matches_assignments(path, old)
                    or pair.pan.steps != path.pan.steps
                    or pair.tilt.steps != path.tilt.steps or pair.pan.relative != path.spec.relative
                    or pair.tilt.relative != path.spec.relative or pair.pan.speeds != old.pan.speeds
                    or pair.grid != old.grid._replace(revision=pair.revision)
                    or tuple(pair.grid.points) != tuple(old.grid.points)):
                raise ValueError("Ordre accepté, mais relevé différent. Contrôler le spectacle avant de continuer.")
            self.say("Mouvement appliqué. Motifs et grille vérifiés. Une annulation retire le lot.", LIVE)
        else:
            self.say("Les saisies restent locales jusqu’à confirmation. Relire après tout changement de sélection.")
        self.pair = pair
        self.rows = tuple(pair.groups().items())
        self.page = min(self.page, max(0, (len(self.rows)-1)//VISIBLE*VISIBLE))
        self.queue_draw()

    def submit(self, pair, review):
        path = build(review.spec)
        pair.verify(path)
        tag = next(TAGS) & U32
        command = path.command(pair.revision, tag)
        if not self.connected():
            self.lost()
            return
        self.review = None
        self.pending = Write(tag, review, time.monotonic()+TIMEOUT)
        self.controls()
        self.say("Ordre envoyé. Attente de la réponse du moteur…", GOLD)
        try:
            self.desk.dispatch(command)
        except (ValueError, OSError):
            self.invalidate("Transmission interrompue. Résultat à vérifier. Relire avant toute autre opération.")

    def read_reply(self, pending, ref, message):
        if timed_out(pending):
            raise ValueError("Réponse reçue hors délai.")
        ident = pending.tags[ref]
        if ident in pending.answers:
            raise ValueError("Réponse en double.")
        if not message.startswith("OK "):
            raise ValueError("Lecture refusée. "+" ".join(message.split()[3:])[:120])
        if len(message) > (8192 if ident else 3_000_000) or not message.isascii() or not message.isprintable():
            raise ValueError("Relevé trop long ou illisible.")
        parts = message.split(" ")[3:]
        if ident:
            role = "PAN" if ident == self.ids()[0] else "TILT"
            value, pending.assignments[ident] = axis_view(parts, ident, role)
        else:
            value = gridview.snapshot(parts, 0)
        if value.revision < self.last_revision or any(x.revision != value.revision for x in pending.answers.values()):
            raise ValueError("Révisions incompatibles entre les deux motifs et la grille. Relire l’ensemble.")
        pending.answers[ident] = value
        if len(pending.answers) == 3:
            self.accept(pending)

    def write_reply(self, pending, message):
        s = pending.review.spec
        revision = pending.review.pair.revision+1
        if timed_out(pending):
            raise ValueError("Accusé tardif. Résultat à vérifier.")
        if message.startswith("ERR "):
            raise ValueError("Refus du moteur. "+" ".join(message.split()[3:])[:130])
        if message != f"OK MOTION #{pending.tag} pan={s.pan_id} tilt={s.tilt_id} revision={revision}":
            raise ValueError("Accusé incohérent. Vérifier les deux motifs.")
        self.pending = None
        self.last_revision = revision
        self.clear_pair()
        try:
            ids = self.ids()
        except ValueError:
            ids = None
        if (s.pan_id, s.tilt_id) != ids:
            self.invalidate("Mouvement appliqué aux numéros précédents. Relire les nouveaux numéros.", GOLD)
            return
        self.request(result=pending.review)

    def receive(self, message):
        if self.closed or self.desk.closing:
            return False
        parts = message.split(None, 3)
        if len(parts) < 2 or parts[0] not in ("OK", "ERR"):
            return False
        verb = parts[1]
        ref = (verb, parts[2] if len(parts) > 2 else "")
        pending = self.pending
        own_read = isinstance(pending, Request) and ref in pending.tags
        own_write = isinstance(pending, Write) and ref == ("MOTION", f"#{pending.tag}")
        if not self.connected():
            if self.process is not None:
                self.lost()
            return own_read
        try:
            if own_read:
                self.read_reply(pending, ref, message)
            elif own_write:
                self.write_reply(pending, message)
            elif verb in ("PATTERNVIEW", "GRIDVIEW"):
                return False
            elif message.startswith("ERR commande appliquée"):
                self.invalidate("Commande appliquée, sauvegarde à vérifier. Relire les motifs avant de poursuivre.")
            elif isinstance(pending, Write) and message.startswith("ERR PATTERNEDIT"):
                self.invalidate("Édition refusée. Vérifier le journal et relire les motifs.")
            elif parts[:2] == ["OK", "RELEASE"] or parts[:3] == ["OK", "STOP", "ALL"]:
                if self.review:
                    self.invalidate("Arrêt général reçu. Relire les motifs avant de reprendre.", GOLD)
            elif verb.startswith("page=") and parts[0] == "OK":
                for token in message.split():
                    if token.startswith("revision="):
                        revision = number(token[9:], "Révision", 0, U64)
                        if revision > self.last_revision:
                            self.last_revision = revision
                            if self.pair:
                                self.invalidate("Nouvelle révision du spectacle. Relire avant de reprendre.", GOLD)
                        break
            elif edited(message.split() if verb == "COLLAB" else parts) and (self.pair or self.pending):
                self.invalidate("Spectacle modifié. Relire les deux motifs et la sélection.", GOLD)
        except ValueError as exc:
            self.invalidate(f"{exc} Relire avant tout nouvel envoi.")
        return own_read

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        if self.process is not None and not self.connected():
            self.lost()
        elif self.pending and timed_out(self.pending):
            if isinstance(self.pending, Write):
                self.invalidate("Aucun accusé. Résultat inconnu, contrôler le spectacle avant de reprendre.")
            else:
                self.invalidate("Délai de lecture dépassé. Relire les motifs et la grille.")
        elif self.review and timed_out(self.review):
            self.cancel()
            self.say("La confirmation a expiré. Vérifier la proposition avant de reprendre.", GOLD)
        self.timer = self.win.after(250, self.tick)

    def unmap(self, event):
        if event.widget is self.win:
            self.cancel()

    def focus_out(self, event):
        if event.widget is self.win and self.review:
            self.cancel()

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.points_editor:
            self.points_editor.close()
        for timer in (self.timer, self.drawing):
            if timer:
                self.win.after_cancel(timer)
        self.timer = self.drawing = self.pair = self.pending = self.review = self.process = None
        self.rows = ()
        if getattr(self.desk, "motion", None) is self:
            self.desk.motion = None
        if destroy:
            self.win.destroy()
