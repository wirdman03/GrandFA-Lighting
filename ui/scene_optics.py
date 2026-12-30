"""Modèles optiques locaux. Ce panneau ne dispose d'aucun chemin d'écriture DMX."""
from functools import lru_cache
import json
import math
from pathlib import Path
import re
from time import monotonic
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import profiles
    from .gridview import watch_write
    from .layouts import unique
    from .local_files import LocalSetting, writer
    from .scene_render import inside, last_inside, light, tilt_edge
else:
    import profiles
    from gridview import watch_write
    from layouts import unique
    from local_files import LocalSetting, writer
    from scene_render import inside, last_inside, light, tilt_edge


MAX_BYTES = 2*1024*1024
MAX_MODELS = 4096
BG, PANEL, SKY = "#050506", "#19191e", "#080e16"
INK, GREEN, AMBER, MUTED = "#edf4fa", "#79e6bc", "#ffcb78", "#94aabc"


def key(universe, fixture):
    ident, address, mode = fixture
    return f"{universe}/{ident}/{address}/{mode}"


def mode_for(name):
    match = re.fullmatch(r"([1-9][0-9]{0,4})/([1-9][0-9]{0,4})/([1-9][0-9]{0,2})/([^/]{1,1024})", name)
    if not match or int(match[1]) > 32768 or not profiles.valid((int(match[2]), int(match[3]), match[4])):
        raise ValueError("Adresse ou personnalité du profil invalide.")
    return match[4]


def opening(distance, diameter):
    if not (0 < distance <= 1000 and 0 < diameter <= 1000):
        raise ValueError("Distance et diamètre positifs attendus, jusqu’à 1 000 m.")
    angle = math.degrees(2*math.atan2(diameter, 2*distance))
    if not 1-1e-10 <= angle <= 60+1e-10:
        raise ValueError("Mesure hors plage. Ouverture totale admise de 1 à 60°.")
    return round(angle, 4)


STANDARD_ZOOM = (opening(1, .144), opening(1, .576))
STANDARD_FIXED = (opening(1, .32),)


@lru_cache(maxsize=256)
def slopes(angles):
    return tuple(math.tan(math.radians(deg/2)) for deg in angles)


def between(pair, code):
    if code == 65535:
        return pair[1]
    return pair[0]+(pair[1]-pair[0])*code/65535


class Model(NamedTuple):
    pan: tuple
    tilt: tuple
    opening: tuple

    def ray(self, pose, data):
        pan = between(self.pan, data["PAN"]) if self.pan and "PAN" in data else 0
        tilt = pose[4]
        if self.tilt and "TILT" in data:
            if self.tilt == (-35, 35):
                tilt = tilt+data["TILT"]*70/65535-35
            else:
                tilt += between(self.tilt, data["TILT"])
        # Les quatre décimales du formulaire ne doivent pas déplacer d'un
        # pixel une ouverture standard lorsqu'on ajuste seulement le pan.
        if self.opening == STANDARD_FIXED or len(self.opening) == 2 and "ZOOM" not in data:
            slope = .16
        elif self.opening == STANDARD_ZOOM:
            slope = .16*(.45+1.35*data["ZOOM"]/65535)
        else:
            k = slopes(self.opening)
            slope = k[0] if len(k) == 1 else between(k, data["ZOOM"])
        return pan, tilt_edge(tilt), slope


def trial_values(mode, code):
    """Octet DMX le plus proche sur les courses sans canal fin."""
    coarse = ((code+128)//257)*257
    return {name: code if len(offsets) == 2 else coarse
            for name, offsets in profiles.parse(mode).items() if name in ("PAN", "TILT", "ZOOM")}


@lru_cache(maxsize=128)
def standard(mode):
    offsets = profiles.parse(mode)
    zoom = STANDARD_ZOOM if "ZOOM" in offsets else STANDARD_FIXED
    return Model((-135, 135) if "PAN" in offsets else (),
                 (-35, 35) if "TILT" in offsets else (), zoom)


def validate(mode, fields):
    if not isinstance(fields, dict) or set(fields) != set(Model._fields):
        raise ValueError("Champs de profil optique incomplets.")
    parts = []
    bounds = ((-540, 540, "Pan"), (-135, 135, "Tilt"), (1, 60, "Ouverture"))
    for name, template, (lo, hi, title) in zip(Model._fields, standard(mode), bounds):
        row = fields[name]
        if (not isinstance(row, (tuple, list)) or len(row) != len(template)
                or any(type(v) not in (int, float) or not lo <= v <= hi or round(v, 4) != v for v in row)):
            raise ValueError(f"{title} de {lo} à {hi}° avec quatre décimales au plus.")
        parts.append(tuple(row))
    result = Model(*parts)
    if result.pan and abs(result.pan[1]-result.pan[0]) > 720:
        raise ValueError("La course totale de pan est limitée à 720°.")
    return result


def decode(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Fichier optique trop volumineux.")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if (not isinstance(data, dict) or set(data) != {"version", "profiles"}
            or type(data["version"]) is not int or data["version"] != 1
            or not isinstance(data["profiles"], dict) or len(data["profiles"]) > MAX_MODELS):
        raise ValueError("Format optique inconnu ou limite de 4 096 profils dépassée.")
    return {name: validate(mode_for(name), row) for name, row in data["profiles"].items()}


class Store:
    """Fichier autonome et verrou distinct de la sauvegarde du spectacle."""
    filename = "lanterne-optique-v1.json"
    parse = staticmethod(decode)

    def __init__(self, directory):
        self.path = Path(directory) / self.filename
        self._setting = LocalSetting(self.path, MAX_BYTES)
        self.reload()

    def reload(self):
        self.models, self.original, self.before, self.error = {}, None, None, ""
        try:
            self.original = self._setting.read()
            if self.original is not None:
                self.models = self.parse(self.original)
        except (ValueError, RecursionError, OSError):
            self.error = "Profils illisibles. Écriture bloquée. Vérifier le fichier puis relire."

    def change(self, names, model):
        if not 1 <= len(names) <= 32 or len(set(names)) != len(names):
            raise ValueError("Choisir 1 à 32 appareils distincts.")
        if len({mode_for(name) for name in names}) != 1:
            raise ValueError("La copie exige des personnalités identiques.")
        updated = self.models.copy()
        for name in names:
            if model is None:
                updated.pop(name, None)
            else:
                updated[name] = model
        before = self.models
        self._write(updated)
        self.before = before

    def undo(self):
        if self.before is None:
            raise ValueError("Aucun réglage à annuler dans cette vue.")
        self._write(self.before)
        self.before = None

    def _write(self, updated):
        if self.error:
            raise ValueError(self.error)
        if updated == self.models:
            raise ValueError("Aucun changement de profil.")
        raw = (json.dumps({"version": 1, "profiles": {k: v._asdict() for k, v in updated.items()}},
                          allow_nan=False, sort_keys=True, indent=2)+"\n").encode("utf-8")
        checked = self.parse(raw)
        self._setting.publish(raw, self.original)
        self.models, self.original = checked, raw


class Reading(NamedTuple):
    incidence: float
    throw: float
    nearest: float
    farthest: float
    area: float


def measure(lamp):
    """Distances tête-sol en espace libre. Seule la surface est découpée à la scène."""
    z, alpha = lamp.pose[2], abs(lamp.pose[4])
    beta = lamp.angle/2
    ellipse = lamp.ellipse
    return Reading(alpha, z/math.cos(math.radians(alpha)),
                   z/math.cos(math.radians(max(0, alpha-beta))),
                   z/math.cos(math.radians(alpha+beta)),
                   ellipse.area*ellipse.coverage())


def decimal(raw):
    text = raw.strip().replace(",", ".")
    if not re.fullmatch(r"[+-]?(?:[0-9]{1,4}(?:\.[0-9]{0,4})?|\.[0-9]{1,4})", text):
        raise ValueError("Saisir des nombres décimaux avec quatre décimales au plus.")
    return float(text)


def fmt(value):
    return f"{value:.4f}".rstrip("0").rstrip(".").replace(".", ",")


def gdtf_draft(mode, draft, fixture):
    """Comparer les seuls axes vérifiés du bloc résolu, sans rabattre ni arrondir."""
    updates, details, kept = {}, [], []
    for attr, name, title in (("PAN", "pan", "Pan"), ("TILT", "tilt", "Tilt"),
                              ("ZOOM", "opening", "Zoom")):
        before = getattr(draft, name)
        if len(before) != 2:
            continue
        channel = fixture.channel(attr)
        pair = channel.report.degrees
        if pair is None:
            kept.append(f"{title} sans angles vérifiés")
            continue
        try:
            validate(mode, {**draft._asdict(), name: pair})
        except ValueError:
            kept.append(f"{title} hors limites ou trop précis")
            continue
        if before == pair:
            kept.append(f"{title} identique")
            continue
        updates[name] = pair
        addresses = "+".join(map(str, channel.addresses))
        old, new = (" → ".join(fmt(v)+"°" for v in row) for row in (before, pair))
        details.append(f"{title} · {channel.bits} bits · DMX {addresses}\n{old}   devient   {new}")
    return updates, details, kept


class Editor:
    """Fiche de l'appareil courant. La saisie ne change que son diagramme."""
    def __init__(self, scene):
        self.scene, self.store = scene, scene.optic_store
        self.win = tk.Toplevel(scene.win, bg=BG, padx=12, pady=9)
        self.win.title("GrandFA   /   Optique de prévisualisation")
        self.win.minsize(850, 575)
        self.win.geometry(f"{max(850, min(900, self.win.winfo_screenwidth()-54))}x"
                          f"{max(575, min(610, self.win.winfo_screenheight()-88))}")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed)
        self.win.bind("<Escape>", self.close)
        self.win.bind("<Unmap>", self.hidden)
        self.closed = self.stale = self.busy = self.filling = False
        self.aim = self.photometry = None
        self.candidate = self.preview = self.chart_key = None
        self.undoable = False
        self.serial = 0
        self.trial = None if scene.frame else 32768
        self.vars, self.fields, self.swaps = {}, {}, {}
        self.build()
        self.load()

    def build(self):
        def label(parent, text="", color=INK, size=13):
            return tk.Label(parent, text=text, anchor="w", justify="left", fg=color,
                            bg=parent["bg"], font=("Helvetica", -size, "bold"),
                            borderwidth=0, pady=0, padx=0)

        def action(parent, title, command):
            return ttk.Button(parent, text=title, command=command, style="Scene.TButton", width=0)

        header = tk.Frame(self.win, bg=BG)
        header.pack(fill="x", pady=(0, 8))
        self.read_button = action(header, "Relire la sélection", self.reread)
        self.read_button.pack(side="right", ipady=5)
        self.lux_button = action(header, "Lux…", self.open_photometry)
        self.lux_button.pack(side="right", ipady=5, padx=(0, 5))
        self.aim_button = action(header, "Pointage…", self.open_aim)
        self.aim_button.pack(side="right", ipady=5, padx=(0, 5))
        self.gdtf_button = action(header, "Courses GDTF…", self.from_gdtf)
        self.gdtf_button.pack(side="right", ipady=5, padx=(0, 5))
        self.title = label(header, color=GREEN, size=17)
        self.title.pack(fill="x")
        self.subtitle = label(header, color=MUTED, size=12)
        self.subtitle.pack(fill="x")
        area = tk.Frame(self.win, bg=BG)
        area.pack(fill="both", expand=True)
        area.rowconfigure(0, weight=1)
        for i in range(2):
            area.columnconfigure(i, weight=1, uniform="tile")
        left = tk.Frame(area, bg=PANEL, padx=11, pady=9)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right = tk.Frame(area, bg=PANEL, padx=11, pady=9)
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        label(left, "Courses et ouverture totale", GREEN, 15).pack(fill="x")
        mesh = tk.Frame(left, bg=PANEL)
        mesh.pack(fill="x", pady=(6, 0))
        for i, title in enumerate(("Degrés", "DMX 0", "65 535", "Sens")):
            mesh.columnconfigure(i, weight=i in (1, 2))
            label(mesh, title, MUTED, 12).grid(row=0, column=i, sticky="w")
        for i, (name, label_text) in enumerate(zip(Model._fields, ("Pan", "Tilt", "Ouverture")), 1):
            label(mesh, label_text).grid(row=i, column=0, sticky="w", padx=(0, 6))
            self.vars[name], self.fields[name] = [], []
            for col in (1, 2):
                variable = tk.StringVar(self.win)
                entry = ttk.Entry(mesh, textvariable=variable, width=7, font=("Helvetica", -14))
                entry.grid(row=i, column=col, sticky="ew", padx=(0, 6), ipady=4, pady=3)
                self.vars[name].append(variable)
                self.fields[name].append(entry)
                watch_write(self.win, variable, self.changed)
            swap = self.swaps[name] = action(mesh, "Inverser", lambda n=name: self.swap(n))
            swap.grid(row=i, column=3, sticky="ew", ipady=4)
        label(left, "Pan ±540° · course ≤ 720°     /     Tilt ±135°", MUTED, 12).pack(fill="x", pady=(4, 0))
        self.ranges = label(left, color=MUTED, size=12)
        self.ranges.pack(fill="x")
        ttk.Separator(left).pack(fill="x", pady=6)
        label(left, "Déduire l’ouverture d’une mesure", GREEN, 15).pack(fill="x")
        label(left, "Cible perpendiculaire à l’axe · iris ouvert, sans diffusion", MUTED, 12).pack(fill="x")
        size = tk.Frame(left, bg=PANEL)
        size.pack(fill="x", pady=3)
        self.distance, self.diameter, self.measure_buttons = tk.StringVar(self.win), tk.StringVar(self.win), []
        for i, (name, var, title) in enumerate((("Distance axiale (m)", self.distance, "Vers DMX 0"),
                                                ("Diamètre du faisceau (m)", self.diameter, "Vers 65 535"))):
            size.columnconfigure(i, weight=1, uniform="measure")
            label(size, name, INK, 12).grid(row=0, column=i, sticky="w")
            ttk.Entry(size, textvariable=var, width=6, font=("Helvetica", -14)).grid(
                row=1, column=i, sticky="ew", ipady=4, padx=(0, 5), pady=4)
            assign = action(size, title, lambda col=i: self.fill_angle(col))
            assign.grid(row=2, column=i, sticky="ew", ipady=4, padx=(0, 5))
            self.measure_buttons.append(assign)
        self.angle_result = label(left, color=AMBER, size=12)
        self.angle_result.pack(fill="x")
        for var in (self.distance, self.diameter):
            watch_write(self.win, var, self.calculator)
        controls = tk.Frame(right, bg=PANEL)
        controls.pack(fill="x")
        self.checks = {}
        for i, (code, name) in enumerate(((None, "Trame"), (0, "0"), (32768, "32 768"), (65535, "65 535"))):
            controls.columnconfigure(i, weight=1, uniform="trial")
            item = self.checks[code] = action(controls, name, lambda v=code: self.check(v))
            item.grid(row=0, column=i, sticky="ew", ipady=4, padx=2)
        self.chart_title = label(right, color=AMBER)
        self.chart_title.pack(fill="x", pady=5)
        self.chart = tk.Canvas(right, width=310, height=162, bg=SKY, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda _: self.refresh())
        self.metrics = label(right, color=INK, size=12)
        self.metrics.configure(height=4)
        self.metrics.pack(fill="x", pady=(5, 0))
        self.limit = label(right, color=AMBER, size=12)
        self.limit.pack(fill="x")
        self.note = label(self.win, color=AMBER)
        self.note.configure(height=2, wraplength=772)
        self.note.pack(fill="x", pady=3)
        actions = tk.Frame(self.win, bg=BG)
        actions.pack(fill="x")
        self.preview_button = action(actions, "Aperçu 3D", self.toggle_preview)
        self.save_button = action(actions, "Enregistrer l’ID", self.save)
        self.copy_button = action(actions, "Copier sur la page…", lambda: self.save(group=True))
        self.reset_button = action(actions, "Retirer…", self.remove)
        self.undo_button = action(actions, "Annuler l’écriture", self.undo)
        for widget in (self.preview_button, self.save_button, self.copy_button, self.reset_button, self.undo_button):
            widget.pack(side="left", padx=(0, 4), ipady=6, expand=True, fill="x")
        action(actions, "Fermer", self.close).pack(side="right", ipady=6)

    def scope(self):
        s = self.scene
        return s.universe, s.page, s.patch, s.fixture()

    def open_photometry(self):
        if self.photometry:
            self.photometry.win.lift()
        elif self.current() and self.candidate is not None:
            if __package__:
                from .scene_photometry import Photometry
            else:
                from scene_photometry import Photometry
            self.photometry = Photometry(self)

    def open_aim(self):
        if self.aim:
            self.aim.win.lift()
        elif self.current() and self.candidate is not None:
            if __package__:
                from .scene_aim import Aim
            else:
                from scene_aim import Aim
            self.aim = Aim(self)

    def current(self):
        return (not self.stale and not self.closed and not self.scene.closed and self.anchor == self.scope()
                and self.roles == self.scene.roles and self.scene.optical(self.scene.fixture())
                and (self.scene.desk is None or self.source is self.scene.desk.proc))

    def say(self, note, color=AMBER):
        if not self.closed:
            self.note.configure(text=note, fg=color)

    def load(self):
        self.anchor = self.scope()
        self.roles = self.scene.roles
        self.source = self.scene.desk.proc if self.scene.desk else None
        self.stale = False
        self.serial += 1
        self.preview = None
        self.chart_key = None
        u, page, _, fixture = self.anchor
        ident, addr, self.mode = fixture
        self.key = key(u, fixture)
        self.title.configure(text=f"ID {ident}  ·  U{u}  ·  DMX {addr:03}")
        mode = "Sur mesure" if "=" in self.mode else self.mode
        origin = "Enregistré" if self.key in self.store.models else "Standard"
        self.subtitle.configure(text=f"{origin} · {mode} · Page {page+1} · Sans envoi DMX")
        self.template = standard(self.mode)
        model = self.store.models.get(self.key, self.template)
        self.filling = True
        for name, row in zip(Model._fields, model):
            for i in (0, 1):
                self.vars[name][i].set(fmt(row[i]) if i < len(row) else "—")
        self.filling = False
        self.ranges.configure(text=("Ouverture de 1 à 60°    ·    " +
                                    ("Zoom variable" if len(model.opening) == 2 else "Optique fixe, premier champ")))
        self.candidate = model
        self.say(self.store.error or "Le dessin de droite suit la saisie. L’aperçu 3D est temporaire.",
                 AMBER if self.store.error else MUTED)
        self.controls()
        self.calculator()
        self.refresh()

    def reread(self):
        if self.closed or self.busy:
            return
        if not self.scene.optical(self.scene.fixture()):
            self.say("Choisir un pixel ou un appareil dont l’optique est disponible.")
            return
        self.store.reload()
        self.undoable = False
        self.load()
        self.scene.draw()

    def controls(self):
        valid = self.current()
        working = valid and self.candidate is not None and not self.store.error
        for name, row in zip(Model._fields, self.template):
            for i, entry in enumerate(self.fields[name]):
                entry.configure(state="normal" if valid and i < len(row) else "disabled")
            self.swaps[name].configure(state="normal" if valid and len(row) == 2 else "disabled")
        for i, item in enumerate(self.measure_buttons):
            item.configure(state="normal" if valid and i < len(self.template.opening) else "disabled")
        self.preview_button.configure(text="Fin d’aperçu" if self.preview else "Aperçu 3D")
        for button, enabled in ((self.aim_button, valid and self.candidate is not None),
                                (self.lux_button, valid and self.candidate is not None),
                                (self.gdtf_button, valid and self.scene.desk is not None and self.candidate is not None),
                                (self.preview_button, working and self.scene.frame is not None),
                                (self.save_button, working and self.candidate != self.store.models.get(self.key)),
                                (self.copy_button, working and len(self.targets()) > 1),
                                (self.reset_button, valid and self.key in self.store.models),
                                (self.undo_button, valid and self.undoable and self.store.before is not None)):
            button.configure(state="normal" if enabled else "disabled")

    def invalidate(self, redraw=True):
        if self.stale or self.closed:
            return
        self.serial += 1
        self.stale = True
        if self.photometry:
            self.photometry.monitor()
        if self.aim:
            self.aim.monitor()
        had_preview, self.preview = self.preview is not None, None
        self.undoable = False
        self.chart.delete("all")
        self.chart_title.configure(text="Sélection modifiée")
        self.metrics.configure(text="")
        self.limit.configure(text="")
        self.say("Cible modifiée. La saisie est conservée à l’écran. Relire la sélection pour repartir de l’appareil courant.")
        self.controls()
        if redraw and had_preview:
            self.scene.draw()

    def changed(self, *_):
        if self.filling or self.closed or not self.current():
            return
        self.serial += 1
        had_preview, self.preview = self.preview is not None, None
        try:
            self.candidate = validate(self.mode, {name: tuple(decimal(v.get()) for v in
                self.vars[name][:len(pair)]) for name, pair in zip(Model._fields, self.template)})
            self.say(self.store.error or "Réglage non enregistré. L’aperçu 3D utilise la trame reçue.", AMBER)
        except ValueError as exc:
            self.candidate = None
            self.say(str(exc))
        self.controls()
        self.refresh()
        if had_preview:
            self.scene.draw()

    def gdtf_source(self):
        """Identifier le catalogue ouvert et la totalité du montage, coordonnées DMX comprises."""
        scene = self.scene
        view = getattr(scene.desk, "gdtf_view", None)
        if view is None or view.closed:
            raise ValueError("Ouvrir Projecteurs → Plages GDTF… et vérifier l’association de cet ID.")
        session = view.session
        if view.importing or view.review:
            raise ValueError("Terminer la proposition en cours puis choisir Catalogue dans Plages GDTF.")
        if (not session.ready or session.pending or session.task or not session.connected()
                or session.desk is not scene.desk or getattr(scene.desk, "scene", None) is not scene
                or not scene.editable()):
            raise ValueError("Relire le patch dans Plages GDTF et vérifier le relevé de la scène.")
        snapshot, grid, store = session.scene, session.grid, session.store
        rev = scene.current_revision()
        if (snapshot is None or grid is None or rev is None
                or not rev == snapshot.revision == grid.revision == session.floor):
            raise ValueError("Révisions différentes. Relire le patch dans Plages GDTF et vérifier la scène.")
        if (store is None or store.path.parent != self.store.path.parent
                or store.path.parent != Path(scene.desk.directory)):
            raise ValueError("Catalogue indisponible dans ce dossier de spectacle.")
        store.check()
        ident, address, _ = scene.fixture()
        fixture = store.catalog.lookup(snapshot, ident, revision=rev)
        if fixture.anchor in session.invalid:
            raise ValueError("Association GDTF à vérifier. Relire le patch avant toute reprise.")
        entry = store.catalog.index[ident]
        patch = {i: (a, mode) for i, a, mode in scene.patch}
        if ((fixture.ident, fixture.universe, fixture.address) != (ident, scene.universe, address)
                or len(patch) != len(scene.patch)
                or any(patch.get(i) != (entry.address+block.offset-1, block.profile)
                       for i, block in zip(entry.ids, entry.mode.blocks))):
            raise ValueError("ID, univers, adresse ou mode décalé. Vérifier tout le montage dans le patch.")
        return (view, session, snapshot, grid, store, store.catalog), fixture

    def from_gdtf(self):
        if self.busy or not self.current() or self.candidate is None:
            return
        try:
            source, fixture = self.gdtf_source()
            updates, details, kept = gdtf_draft(self.mode, self.candidate, fixture)
            unchanged = "Conservé · " + " · ".join(kept) if kept else ""
            if not updates:
                self.say("Aucune course à reprendre. " + (unchanged or "Ce mode ne possède pas d’axe réglable."))
                return
            mode = fixture.mode if len(fixture.mode) <= 36 else fixture.mode[:35]+"…"
            block = f" · Ancre {fixture.anchor}" if fixture.cell is not None else ""
            lines = [f"ID {fixture.ident} · U{fixture.universe} · DMX {fixture.address}{block}",
                     f"{mode} · Révision {fixture.revision}", "", *details]
            if unchanged:
                lines.append(unchanged)
            lines.extend(("", "Reprendre ces courses dans le brouillon de cet ID ?",
                          "Confirmation valable 30 s. Aucun enregistrement, aucun envoi DMX."))
            limit = monotonic()+30
            if not self.ask("Comparer les courses GDTF", "\n".join(lines)):
                return
            again, current = self.gdtf_source()
            if (monotonic() >= limit or current != fixture
                    or any(a is not b for a, b in zip(source, again))):
                raise ValueError("Comparaison périmée. Reprendre les courses GDTF après vérification.")
        except ValueError as exc:
            self.say(str(exc))
            return
        except OSError:
            self.say("Catalogue GDTF inaccessible. Vérifier le dossier et relire le patch.")
            return
        self.filling = True
        try:
            for name, pair in updates.items():
                for field, angle in zip(self.vars[name], pair):
                    field.set(fmt(angle))
        finally:
            self.filling = False
        self.changed()
        self.say(self.store.error or ("Brouillon GDTF non enregistré. " + unchanged).rstrip())

    def swap(self, name):
        variables = self.vars[name]
        if not self.current() or len(getattr(self.template, name)) != 2:
            return
        a, b = (v.get() for v in variables)
        self.filling = True
        variables[0].set(b)
        self.filling = False
        variables[1].set(a)

    def calculator(self, *_):
        try:
            self.measured = opening(decimal(self.distance.get()), decimal(self.diameter.get()))
            text = f"Ouverture totale calculée    {fmt(self.measured)}°"
        except ValueError as exc:
            self.measured = None
            text = str(exc) if self.distance.get() and self.diameter.get() else "Renseigner les deux mesures en mètres."
        self.angle_result.configure(text=text)

    def fill_angle(self, index):
        if self.current() and index < len(self.template.opening):
            if self.measured is None:
                self.say("Vérifier la distance et le diamètre de la cible.")
            else:
                self.vars["opening"][index].set(fmt(self.measured))

    def toggle_preview(self):
        if not self.current() or self.candidate is None or self.store.error or self.scene.frame is None:
            return
        self.preview = None if self.preview else self.candidate
        self.say("Aperçu 3D en cours pour cet ID uniquement. Fermer la fiche pour l’arrêter."
                 if self.preview else "Aperçu terminé. La scène utilise les réglages enregistrés.")
        self.controls()
        self.scene.draw()

    def targets(self):
        return tuple(key(self.scene.universe, f) for f in self.scene.visible()
                     if f[2] == self.mode and self.scene.optical(f))

    def hidden(self, event):
        if event.widget == self.win and self.busy:
            self.serial += 1

    def ask(self, title, text):
        if self.busy:
            return False
        serial, self.busy = self.serial, True
        try:
            yes = messagebox.askyesno(title, text, default=messagebox.NO, parent=self.win)
        except tk.TclError:
            self.say("Confirmation interrompue. Aucun profil enregistré.")
            return False
        finally:
            self.busy = False
        if yes and (serial != self.serial or not self.current()):
            self.say("Cible ou saisie modifiée. Aucun profil enregistré.")
            return False
        return yes

    def save(self, group=False):
        if self.busy or not self.current() or self.candidate is None:
            return
        names = self.targets() if group else (self.key,)
        if group:
            if len(names) < 2:
                return
            ids = ", ".join(name.split("/")[1] for name in names)
            replaced = sum(name in self.store.models for name in names)
            summary = "    /    ".join(
                name+" "+" → ".join(fmt(value)+"°" for value in pair)
                for name, pair in zip(("Pan", "Tilt", "Ouverture"), self.candidate) if pair)
            warning = ("Un profil local sera remplacé." if replaced == 1 else
                       f"{replaced} profils locaux seront remplacés." if replaced else "Aucun profil à remplacer.")
            if not self.ask("Copier l’optique sur la page",
                            f"Appliquer les réglages de l’ID {self.anchor[-1][0]} aux {len(names)} appareils du même mode "
                            f"sur la page {self.scene.page+1} de l’univers {self.scene.universe} ?\n\n"
                            f"{summary}\n\nID {ids}\n\n{warning} "
                            "Aucune autre page ne sera modifiée."):
                return
        self.publish(lambda: self.store.change(names, self.candidate),
                     f"Optique enregistrée pour {len(names)} appareils." if group else "Profil local enregistré.")

    def remove(self):
        if self.current() and self.key in self.store.models and self.ask(
                "Retour au modèle standard", f"Retirer le profil local de l’ID {self.anchor[-1][0]} ?"):
            self.publish(lambda: self.store.change((self.key,), None), "Modèle standard restauré.")

    def undo(self):
        if self.current() and self.undoable and not self.busy:
            self.publish(self.store.undo, "Dernière écriture locale annulée.")

    def publish(self, action, note):
        try:
            action()
        except (ValueError, OSError) as exc:
            self.say(str(exc) if isinstance(exc, ValueError) else "Écriture impossible ou verrou occupé. Vérifier le dossier.")
            return
        self.undoable = self.store.before is not None
        self.load()
        self.say(note, GREEN)
        self.scene.draw()

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(destroy=False)

    def close(self, _=None, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.aim:
            self.aim.close()
        if self.photometry:
            self.photometry.close()
        self.scene.optic_editor = None
        if destroy:
            self.win.destroy()
        if self.preview and not self.scene.closed:
            self.preview = None
            self.scene.draw()

    def check(self, code):
        if self.current():
            self.trial = code
            self.refresh()

    def refresh(self):
        if not self.current():
            self.invalidate(redraw=False)
            return
        scene = self.scene
        if self.photometry:
            self.photometry.monitor()
        if self.aim:
            self.aim.monitor()
        if scene.frame is None and self.preview:
            self.preview = None
            self.say("Signal perdu. L’aperçu a été retiré. Les essais restent disponibles dans le diagramme.")
        if self.chart_key is None or self.chart_key[0] != (scene.frame is not None):
            self.controls()
        pose = scene.pose(scene.selected)
        reading = (profiles.decode(scene.frame, scene.fixture()) if self.trial is None
                   else trial_values(self.mode, self.trial))
        # L’essai à focale fixe n’a aucun attribut mobile. Un DIM virtuel
        # permet de conserver l’optique dans le diagramme sans simuler de sortie.
        if self.trial is not None:
            reading["DIM"] = 65535
        state = (scene.frame is not None, self.candidate, self.trial, pose, scene.origin(scene.fixture()),
                 tuple(reading.get(name) for name in ("PAN", "TILT", "ZOOM", "IRIS", "FROST")),
                 self.chart.winfo_width(), self.chart.winfo_height())
        if self.chart_key == state:
            return
        self.chart_key = state
        for code, item in self.checks.items():
            item.configure(state="disabled" if self.trial == code else "normal")
        self.chart.delete("all")
        if not self.candidate or not reading:
            self.metrics.configure(text="")
            self.chart_title.configure(text="Réglage incomplet" if not self.candidate else "Trame absente")
            self.limit.configure(text="Aucun calcul pour le moment.")
            return
        lamp = light(pose, reading, model=self.candidate)
        result, oval = measure(lamp), lamp.ellipse
        source = "TRAME" if self.trial is None else f"ESSAI {self.trial}"
        if self.trial == 32768 and 128*257 in reading.values():
            source += " · 8 bits 128"
        self.chart_title.configure(text=f"{source}    /    Pose · {scene.origin(scene.fixture())}")
        self.metrics.configure(text=(
            f"Pan {lamp.pan:+.1f}°    Tilt {lamp.pose[4]:+.1f}°    Ouverture {lamp.angle:.2f}°\n"
            f"Incidence {result.incidence:.1f}°   Portée {result.throw:.2f} m   Ø normal {2*lamp.slope*result.throw:.2f} m\n"
            f"Distances au sol de {result.nearest:.2f} à {result.farthest:.2f} m\n"
            f"Ellipse {2*oval.major:.2f} × {2*oval.minor:.2f} m    Plateau {result.area:.2f} m²"))
        notices = (["Axe hors plateau"] if not inside(lamp.axis) else [])
        if lamp.limits:
            notices.append("Limite atteinte · "+" et ".join(lamp.limits))
        self.limit.configure(text="   /   ".join(notices) or "Sol théorique · estimation dans Lux…",
                             fg=AMBER if notices else MUTED)
        self.diagram(lamp)

    def diagram(self, lamp):
        c = self.chart
        w, h = max(100, c.winfo_width()), max(90, c.winfo_height())
        scale = min((w-24)/16, (h-20)/10)
        cx, cy = w/2, h/2-5

        def xy(p):
            return (cx+scale*p[0], cy-scale*p[1])

        c.create_rectangle(*xy((-8, 5)), *xy((8, -5)), fill="#0c1921", outline="#62788c")
        for x in range(-7, 8):
            c.create_line(*xy((x, 5)), *xy((x, -5)), fill="#375069" if not x else "#1c3142")
        for y in range(-4, 5):
            c.create_line(*xy((-8, y)), *xy((8, y)), fill="#375069" if not y else "#1c3142")
        points = lamp.ellipse.contour()
        if len(points) >= 3:
            c.create_polygon(*(v for p in points for v in xy(p)), fill="#256553",
                             outline=GREEN, width=2, tags="shape")
        x, y = xy(lamp.pose)
        a, b = xy(last_inside(lamp.pose[:3], lamp.axis))
        c.create_line(x, y, a, b, fill=INK, width=2, dash=(4, 3))
        c.create_oval(x-4, y-4, x+4, y+4, outline=INK, fill=SKY)
        color = AMBER if inside(lamp.axis) else "#ff888c"
        c.create_line(a-5, b, a+5, b, fill=color, width=2, tags="axis")
        c.create_line(a, b-5, a, b+5, fill=color, width=2, tags="axis")
        c.create_text(cx, h-7, text="PUBLIC", fill=MUTED, font=("Helvetica", -10, "bold"))
