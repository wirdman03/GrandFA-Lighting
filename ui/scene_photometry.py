"""Photométrie locale de la scène. Seule une mesure explicite donne une intensité."""
from functools import lru_cache
import json
import math
import re
import tkinter as tk
from tkinter import messagebox, ttk
from time import monotonic
from typing import NamedTuple

if __package__:
    from . import profiles, scene_optics as optics
    from .gridview import watch_write
    from .scene_render import Ellipse, aim, inside, section
    from .scene3d import validate as validate_pose
else:
    import profiles
    import scene_optics as optics
    from gridview import watch_write
    from scene_render import Ellipse, aim, inside, section
    from scene3d import validate as validate_pose

BG, PANEL, SKY = optics.BG, optics.PANEL, optics.SKY
INK, GREEN, AMBER, MUTED = optics.INK, optics.GREEN, optics.AMBER, optics.MUTED
fmt = optics.fmt
MAX_CD, MAX_LX = 10**10, 10**8
ANGLE_TOLERANCE = .05  # Comparaison d'affichage, jamais de correction de flux selon le zoom.


class Reference(NamedTuple):
    unit: str
    value: float
    distance: float | None
    minimum: float
    angle: float
    witness: tuple | None = None

    @property
    def candela(self):
        return self.value if self.unit == "cd" else self.value * self.distance**2


def decimal(text):
    value = text.strip().replace(",", ".")
    if not re.fullmatch(r"(?:[0-9]{1,11}(?:\.[0-9]{0,4})?|\.[0-9]{1,4})", value):
        raise ValueError("Nombre positif attendu, quatre décimales au plus.")
    return float(value)


def bounded(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi and round(value, 4) == value


@lru_cache(maxsize=128)
def channels(mode):
    # Même les attributs auxiliaires doivent être reproductibles. La mesure n'est
    # jamais transférée d'un mode, d'une source ou d'une cellule à l'autre.
    return tuple((name, len(offsets)) for name, offsets in profiles.parse(mode).items()
                 if name not in ("PAN", "TILT", "DIM"))


def codes(mode, values):
    if not values or "DIM" not in values or not channels(mode):
        return None
    return tuple((name, values[name]) for name, _ in channels(mode))


def validate(mode, ref):
    if not isinstance(ref, Reference) or ref.unit not in ("cd", "lx"):
        raise ValueError("Choisir cd ou lx.")
    if not bounded(ref.minimum, .1, 1000):
        raise ValueError("Portée minimale validée de 0,1 à 1 000 m.")
    if not bounded(ref.angle, 1, 60):
        raise ValueError("Ouverture totale du faisceau de 1 à 60°.")
    if ref.unit == "lx":
        if not bounded(ref.value, .0001, MAX_LX):
            raise ValueError("Mesure de 0,0001 à 100 000 000 lx.")
        if not bounded(ref.distance, ref.minimum, 1000):
            raise ValueError("Distance de mesure entre la portée minimale et 1 000 m.")
    elif ref.distance is not None or not bounded(ref.value, .0001, MAX_CD):
        raise ValueError("Intensité de 0,0001 à 10 milliards de cd, sans distance.")
    if not .0001 <= ref.candela <= MAX_CD:
        raise ValueError("Intensité déduite hors plage de 0,0001 à 10 milliards de cd.")
    if ref.witness is None:
        return ref
    expected = channels(mode)
    if ("DIM" not in profiles.parse(mode) or not expected or not isinstance(ref.witness, (tuple, list))
            or len(ref.witness) != len(expected)):
        raise ValueError("Témoin incompatible avec ce mode.")
    normalized = []
    for row, (name, width) in zip(ref.witness, expected):
        if (not isinstance(row, (tuple, list)) or len(row) != 2 or row[0] != name
                or type(row[1]) is not int or not 0 <= row[1] <= 65535
                or width == 1 and row[1] % 257):
            raise ValueError("Code témoin incompatible avec le canal.")
        normalized.append(tuple(row))
    return ref._replace(witness=tuple(normalized))


def decode(raw):
    if len(raw) > optics.MAX_BYTES:
        raise ValueError("Fichier photométrique trop volumineux.")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=optics.unique)
    if (not isinstance(data, dict) or set(data) != {"version", "profiles"}
            or type(data["version"]) is not int or data["version"] != 1
            or not isinstance(data["profiles"], dict) or len(data["profiles"]) > optics.MAX_MODELS):
        raise ValueError("Format inconnu ou limite de 4 096 références dépassée.")
    references = {}
    for name, row in data["profiles"].items():
        if not isinstance(row, dict) or set(row) != set(Reference._fields):
            raise ValueError("Référence photométrique incomplète.")
        references[name] = validate(optics.mode_for(name), Reference(**row))
    return references


class Store(optics.Store):
    """Même verrouillage que l'optique, fichier et geste propres à la mesure."""
    filename = "lanterne-photometrie-v1.json"
    parse = staticmethod(decode)

    def change(self, name, ref):
        mode = optics.mode_for(name)
        updated = self.models.copy()
        if ref is None:
            if updated.pop(name, None) is None:
                raise ValueError("Aucune référence à retirer.")
        else:
            updated[name] = validate(mode, ref)
        before = self.models
        self._write(updated)
        self.before = before


class Estimate(NamedTuple):
    axis: tuple
    ellipse: Ellipse
    incidence: float
    distance: float
    full: float
    linear: float | None
    opening: float
    reason: str


def dim_limit(ref, mode, values, opening, verified):
    if "DIM" not in values:
        return "Pas de DIM physique. Les composantes de couleur ne donnent pas un niveau mesuré."
    emitters = profiles.ADDITIVE.intersection(values)
    if emitters and not any(values[k] for k in emitters):
        return "Composantes additives à zéro. Vérifier la couleur de la mesure."
    if "ZOOM" in values and not verified:
        return "Vérifier puis enregistrer la course de zoom dans Optique."
    if values.get("IRIS", 0) or values.get("FROST", 0):
        return "Iris ou diffusion modifiés. Leurs effets sur la lumière sont inconnus."
    if abs(opening-ref.angle) > ANGLE_TOLERANCE+1e-10:
        return f"Ouverture du modèle {fmt(opening)}°. Vérifier l’optique et le zoom."
    current = codes(mode, values)
    if current is not None:
        if ref.witness is None:
            return "Témoin absent. Vérifier que les codes correspondent à la mesure avant de les figer."
        changed = [name for (name, a), (_, b) in zip(current, ref.witness) if a != b]
        if changed:
            extras = f" et {len(changed)-3} autres" if len(changed) > 3 else ""
            return "Codes différents pour "+", ".join(changed[:3])+extras+"."
    return ""


def estimate(fixture, frame, pose, origin, model, reference, *, verified):
    """E sur l'axe au sol. La section à l'angle mesuré ne dépend pas du dessin RGB."""
    if not reference:
        raise ValueError("Renseigner une référence photométrique.")
    if not profiles.valid(fixture):
        raise ValueError("Appareil absent du patch.")
    mode = fixture[2]
    ref = validate(mode, reference)
    if origin == "Axe MVR indicatif":
        raise ValueError("Axe MVR au-delà de 45° ou indéterminé. Vérifier la pose avant de la régler manuellement.")
    if origin not in ("Spectacle", "MVR", "Plan local"):
        raise ValueError("Pose indicative ou hors plateau. Vérifier l’implantation de cet ID.")
    pose = validate_pose(pose)
    if not isinstance(frame, (bytes, bytearray)) or len(frame) != 512:
        raise ValueError("Trame absente. Les essais optiques ne servent pas de mesure.")
    if not isinstance(model, optics.Model):
        raise ValueError("Réglage optique incomplet.")
    model = optics.validate(mode, model._asdict())
    if (model.pan or model.tilt) and not verified:
        raise ValueError("Vérifier puis enregistrer les courses de pan et tilt dans Optique.")
    values = profiles.decode(frame, fixture)
    pan, tilt, slope = model.ray(pose, values)
    if abs(tilt) > 55:
        raise ValueError("Inclinaison au-delà de 55°. L’axe du dessin est plafonné.")
    directed = (*pose[:4], tilt)
    target = aim(directed, pan)
    if not inside(target):
        raise ValueError("Axe hors plateau. Même une tache partiellement visible ne suffit pas.")
    distance = math.dist(pose[:3], target)
    if distance + 1e-10 < ref.minimum:
        raise ValueError(f"Portée de {fmt(distance)} m inférieure au minimum validé de {fmt(ref.minimum)} m.")
    # Loi photométrique de la distance. cos(incidence) = hauteur / portée.
    full = ref.candela * pose[2] / distance**3
    ellipse = section(directed, pan, math.tan(math.radians(ref.angle/2)))
    opening = math.degrees(2*math.atan(slope))
    reason = dim_limit(ref, mode, values, opening, verified)
    linear = None if reason else full * values["DIM"] / 65535
    return Estimate(target, ellipse, abs(tilt), distance, full, linear, opening, reason)


def level(value):
    if value is None:
        return "Indisponible"
    if value == 0:
        return "0 lx"
    if value < .01:
        return "< 0,01 lx"
    if value >= 100:
        return f"≈ {value:,.0f} lx".replace(",", " ")
    return f"≈ {value:.2f} lx".replace(".", ",")


class Photometry:
    """La trame, la pose et l'optique sont lues en mémoire, pour le seul ID affiché."""
    def __init__(self, editor):
        self.editor = editor
        self.store = Store(editor.store.path.parent)
        self.win = tk.Toplevel(editor.win, bg=BG, padx=12, pady=10)
        self.win.title("GrandFA   /   Éclairement estimé au sol")
        self.win.minsize(830, 555)
        self.win.geometry(f"{max(830, min(880, self.win.winfo_screenwidth()-54))}x"
                          f"{max(555, min(600, self.win.winfo_screenheight()-88))}")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        self.win.bind("<Destroy>", self.destroyed)
        self.win.bind("<Unmap>", self.hidden)
        self.closed = self.busy = self.stale = self.filling = False
        self.serial = self.code_serial = 0
        self.last = self.shape = self.reference = self.result = self.observed = None
        self.build()
        self.load()

    def build(self):
        def label(parent, text="", color=INK, size=13, **kw):
            return tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                            font=("Helvetica", -size, "bold"), borderwidth=0, padx=0, pady=0, **kw)

        def action(parent, text, command):
            return ttk.Button(parent, text=text, style="Scene.TButton", command=command, width=0)

        header = tk.Frame(self.win, bg=BG)
        header.pack(fill="x", pady=(0, 8))
        action(header, "Fermer", self.close).pack(side="right", ipady=6)
        self.read_button = action(header, "Relire l’ID", self.reread)
        self.read_button.pack(side="right", ipady=6, padx=5)
        self.title = label(header, color=GREEN, size=17, width=1)
        self.title.pack(fill="x")
        self.subtitle = label(header, color=MUTED, size=12, width=1)
        self.subtitle.pack(fill="x", pady=(2, 0))

        panels = tk.Frame(self.win, bg=BG)
        panels.pack(fill="both", expand=True)
        panels.rowconfigure(0, weight=1)
        panels.columnconfigure((0, 1), weight=1, uniform="reading")
        left = tk.Frame(panels, bg=PANEL, padx=10, pady=10)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right = tk.Frame(panels, bg=PANEL, padx=10, pady=10)
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))

        label(left, "Donnée à pleine puissance", GREEN, 15).pack(fill="x")
        tabs = tk.Frame(left, bg=PANEL)
        tabs.pack(fill="x", pady=(6, 4))
        self.unit = tk.StringVar(self.win, "cd")
        self.tabs = {}
        for unit, name in (("cd", "Intensité en cd"), ("lx", "Mesure en lx")):
            self.tabs[unit] = action(tabs, name, lambda u=unit: self.unit.set(u))
            self.tabs[unit].pack(side="left", expand=True, fill="x", ipady=4, padx=2)
        self.fields = {k: tk.StringVar(self.win) for k in ("cd", "lx", "distance", "angle", "minimum")}
        for var in (*self.fields.values(), self.unit):
            watch_write(self.win, var, self.changed)

        form = tk.Frame(left, bg=PANEL)
        form.pack(fill="x")
        form.columnconfigure((0, 1), weight=1, uniform="columns")
        self.inputs = {}
        labels = (("value", ""), ("distance", "Distance de mesure (m)"),
                  ("angle", "Ouverture totale (°)"), ("minimum", "Portée minimale (m)"))
        for i, (key, name) in enumerate(labels):
            row, col = divmod(i, 2)
            title = label(form, name, MUTED, 12)
            title.grid(row=row*2, column=col, sticky="w", padx=2)
            if key == "value":
                self.value_title = title
            field = ttk.Entry(form, width=8, font=("Helvetica", -15),
                              textvariable=self.fields["cd" if key == "value" else key])
            field.grid(row=row*2+1, column=col, sticky="ew", padx=2, ipady=4, pady=(2, 5))
            self.inputs[key] = field
        self.intensity = label(left, color=AMBER, size=13, height=2, width=1, wraplength=360)
        self.intensity.pack(fill="x")
        self.help = label(left, color=MUTED, size=12, height=3, width=1, wraplength=360)
        self.help.pack(fill="x")
        ttk.Separator(left).pack(fill="x", pady=6)
        label(left, "Témoin de couleur et d’accessoires", GREEN, 14).pack(fill="x")
        self.witness_info = label(left, color=INK, size=12, height=2, width=1, wraplength=360)
        self.witness_info.pack(fill="x", pady=(3, 1))
        capture = tk.Frame(left, bg=PANEL)
        capture.pack(fill="x")
        self.capture_button = action(capture, "Figer les codes…", self.capture)
        self.unpin_button = action(capture, "Effacer le témoin", self.unpin)
        for item in (self.capture_button, self.unpin_button):
            item.pack(side="left", expand=True, fill="x", ipady=4, padx=2)
        local = tk.Frame(left, bg=PANEL)
        local.pack(side="bottom", fill="x", pady=(6, 0))
        self.save_button = action(local, "Enregistrer l’ID", self.save)
        self.drop_button = action(local, "Retirer…", self.remove)
        self.undo_button = action(local, "Annuler", self.undo)
        for item in (self.save_button, self.drop_button, self.undo_button):
            item.pack(side="left", expand=True, fill="x", ipady=5, padx=2)

        self.full_title = label(right, color=MUTED, size=13, width=1)
        self.full_title.pack(fill="x")
        self.full = label(right, color=GREEN, size=25, width=1)
        self.full.pack(fill="x", pady=(1, 4))
        self.dim_title = label(right, color=MUTED, size=13, width=1)
        self.dim_title.pack(fill="x")
        self.linear = label(right, color=INK, size=20, width=1)
        self.linear.pack(fill="x")
        self.reason = label(right, color=AMBER, size=12, height=3, width=1, wraplength=365)
        self.reason.pack(fill="x", pady=(3, 4))
        self.chart = tk.Canvas(right, width=315, height=125, bg=SKY, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda _: self.diagram())
        label(right, "Croix   axe     /     Cercle   centre de l’ellipse", MUTED, 12).pack(fill="x", pady=(4, 1))
        self.metrics = label(right, color=INK, size=13, height=3, width=1)
        self.metrics.pack(fill="x", pady=(2, 0))
        self.note = label(self.win, color=AMBER, size=13, width=1, height=2, wraplength=775)
        self.note.pack(fill="x", pady=(5, 1))
        label(self.win, "Estimation locale   ·   Source ponctuelle   ·   Sans obstacles ni autres appareils   ·   Vérifier au luxmètre.",
              MUTED, 12).pack(fill="x")

    def say(self, text, color=AMBER):
        if not self.closed:
            self.note.configure(text=text, fg=color)

    def available(self):
        e = self.editor
        if self.closed or not e.current() or not e.scene.fixture():
            return False
        desk = e.scene.desk
        if desk is None:
            return True
        try:
            return (not desk.closing and e.source is not None and e.source.poll() is None
                    and e.scene.process is e.source and e.scene.current_revision() is not None)
        except (OSError, ValueError):
            return False

    def current(self):
        return (not self.stale and self.available() and self.editor.scope() == self.scope
                and self.source is self.editor.source)

    def load(self):
        e = self.editor
        self.serial += 1
        self.scope, self.source = e.scope(), e.source
        self.fixture, self.key = self.scope[-1], e.key
        ident, addr, self.mode = self.fixture
        self.stale = False
        self.title.configure(text=f"Estimation au sol    /    ID {ident}   ·   U{self.scope[0]}   ·   DMX {addr:03}")
        ref = self.store.models.get(self.key)
        self.witness = ref.witness if ref else None
        self.filling = True
        try:
            self.unit.set(ref.unit if ref else "cd")
            for name, var in self.fields.items():
                v = None
                if ref and name in ("angle", "minimum", "distance"):
                    v = getattr(ref, name)
                elif ref and name == ref.unit:
                    v = ref.value
                var.set("" if v is None else fmt(v))
        finally:
            self.filling = False
        self.say(self.store.error or "Indiquer la portée minimale validée pour la loi du carré inverse. Les codes d’essai de la fiche sont ignorés.",
                 AMBER if self.store.error else MUTED)
        self.changed(reloaded=True)

    def reread(self):
        if not self.busy and self.available():
            self.store.reload()
            self.load()

    def changed(self, *_, reloaded=False):
        if self.closed or self.filling:
            return
        self.serial += 1
        if self.witness and not reloaded:
            self.witness = None
            self.say("Mesure modifiée. Vérifier à nouveau la couleur et les accessoires avant de figer les codes.")
        unit = self.unit.get()
        cd = unit == "cd"
        if str(self.inputs["value"]["textvariable"]) != str(self.fields[unit]):
            self.inputs["value"].configure(textvariable=self.fields[unit])
        self.value_title.configure(text="Intensité axiale (cd)" if cd else "Éclairement mesuré (lx)")
        self.help.configure(text=("Intensité dans l’axe optique. " if cd else
                                  "Capteur perpendiculaire à l’axe. ") +
                            "Angle total à 50 % de l’intensité axiale. Utiliser une mesure ou une fiche vérifiée.")
        try:
            values = self.fields
            needed = (unit, "angle", "minimum") if cd else (unit, "distance", "angle", "minimum")
            if any(not values[k].get().strip() for k in needed):
                raise ValueError("Renseigner les champs actifs de la référence.")
            self.reference = validate(self.mode, Reference(
                unit, decimal(values[unit].get()), None if cd else decimal(values["distance"].get()),
                decimal(values["minimum"].get()), decimal(values["angle"].get()), self.witness))
            self.intensity.configure(text=f"Intensité axiale   ≈ {self.reference.candela:.7g} cd".replace(".", ","), fg=GREEN)
        except ValueError as exc:
            self.reference = None
            self.intensity.configure(text=str(exc), fg=AMBER)
        self.monitor(force=True)

    def controls(self):
        ready = self.current()
        ref = self.reference
        self.read_button.configure(state="normal" if self.available() else "disabled")
        for unit, button in self.tabs.items():
            button.configure(state="normal" if ready and self.unit.get() != unit else "disabled")
        for key, widget in self.inputs.items():
            enabled = ready and (key != "distance" or self.unit.get() == "lx")
            widget.configure(state="normal" if enabled else "disabled")
        saved = self.store.models.get(self.key)
        available = ready and not self.store.error
        for button, enabled in (
                (self.capture_button, ready and ref and self.observed and self.observed != self.witness),
                (self.unpin_button, ready and self.witness),
                (self.save_button, available and ref and ref != saved),
                (self.drop_button, available and saved),
                (self.undo_button, available and self.store.before is not None)):
            button.configure(state="normal" if enabled else "disabled")

    def monitor(self, force=False):
        """Notifier aussi les seules variations de DIM, avant le cache du dessin optique."""
        if self.closed:
            return
        e, s = self.editor, self.editor.scene
        if not self.current():
            self.stale = True
            state = ("stale", self.available())
            if force or self.last != state:
                self.last = state
                self.observed = None
                self.subtitle.configure(text="Sélection ou moteur modifié", fg=AMBER)
                self.witness_info.configure(text="Codes suspendus.")
                self.report(None, "Vérifier la sélection dans Optique puis choisir Relire l’ID.")
                self.controls()
            return
        pose, origin = s.pose(s.selected), s.origin(self.fixture)
        model, frame = e.candidate, s.frame
        saved = model is not None and model == e.store.models.get(self.key)
        values = profiles.decode(frame, self.fixture)
        state = (model, saved, values, pose, origin, bool(s.pending), e.store.error)
        if not force and self.last == state:
            return
        self.last = state
        observed = codes(self.mode, values)
        update_controls = force or observed != self.observed
        if observed != self.observed:
            self.code_serial += 1
            self.observed = observed
        local = self.store.models.get(self.key)
        kind = ("Référence enregistrée" if self.reference and self.reference == local else
                "Brouillon" if self.reference else "Référence incomplète")
        profile = "optique enregistrée" if saved else "optique standard" if model == e.template else "optique saisie"
        self.subtitle.configure(text=f"{kind}   /   {origin}   /   {profile}   /   " +
                                ("Trame" if values else "Sans trame"), fg=MUTED if values else AMBER)
        if "DIM" not in profiles.parse(self.mode):
            status = "Pas de DIM physique. Seule la référence à pleine puissance est calculable."
        elif not channels(self.mode):
            status = "Aucun canal à comparer hors DIM, pan et tilt."
        elif self.witness:
            status = f"{len(self.witness)} codes figés hors DIM, pan et tilt."
            if observed and self.witness != observed:
                name, before = next(stored for stored, live in zip(self.witness, observed) if stored != live)
                status += f"\n{name}   témoin {before}   ·   trame {values[name]}"
        else:
            status = "Facultatif pour la référence. Nécessaire pour estimer l’effet du DIM sur ce mode."
        self.witness_info.configure(text=status)
        try:
            if s.pending or e.store.error:
                raise ValueError("Vérifier la pose et le fichier optique avant le calcul.")
            result = estimate(self.fixture, frame, pose, origin, model, self.reference, verified=saved)
        except ValueError as exc:
            self.report(None, str(exc), values)
        else:
            self.report(result, result.reason, values)
        if update_controls:
            self.controls()

    def report(self, result, reason, values=None):
        self.result = result
        angle = f"   ·   {fmt(self.reference.angle)}°" if self.reference else ""
        self.full_title.configure(text=f"Référence à 100 % sur l’axe{angle}")
        self.full.configure(text=level(result.full if result else None), fg=GREEN if result else MUTED)
        dim = values.get("DIM") if values else None
        code = f"   ·   {dim} / 65 535" if dim is not None else ""
        self.dim_title.configure(text="Hypothèse de DIM linéaire"+code)
        scaled = result.linear if result else None
        self.linear.configure(text=level(scaled), fg=INK if scaled is not None else MUTED)
        self.reason.configure(text=reason or "Même faisceau et mêmes réglages supposés. La réponse réelle du gradateur reste à mesurer.",
                              fg=AMBER if reason else MUTED)
        text = ""
        if result:
            ellipse = result.ellipse
            text = (f"Portée {result.distance:.2f} m    ·    Incidence {result.incidence:.2f}°\n"
                    f"Diamètres de référence {2*ellipse.major:.2f} × {2*ellipse.minor:.2f} m\n"
                    f"Axe   X {result.axis[0]:+.2f} m    Y {result.axis[1]:+.2f} m").replace(".", ",")
        self.metrics.configure(text=text)
        shape = result and (result.axis, result.ellipse)
        if shape != self.shape:
            self.shape = shape
            self.diagram()

    def diagram(self):
        if self.closed:
            return
        c = self.chart
        c.delete("all")
        w, h = max(100, c.winfo_width()), max(90, c.winfo_height())
        if self.result is None:
            c.create_text(w/2, h/2, text="Projection indisponible", fill=MUTED, font=("Helvetica", -13, "bold"))
            return
        scale = min((w-20)/16, (h-24)/10)

        def pixel(x, y, *_):
            return w/2+x*scale, h/2-5-y*scale

        c.create_rectangle(*pixel(-8, 5), *pixel(8, -5), fill="#0c1921", outline="#617a92")
        for x in range(-6, 7, 2):
            c.create_line(*pixel(x, -5), *pixel(x, 5), fill="#33485c")
        for y in range(-4, 5, 2):
            c.create_line(*pixel(-8, y), *pixel(8, y), fill="#33485c")
        ellipse = self.result.ellipse
        polygon = ellipse.contour()
        if len(polygon) >= 3:
            c.create_polygon([pixel(*p) for p in polygon], outline=GREEN, fill="#206052", width=2, tags="reference")
        if inside(ellipse):
            x, y = pixel(*ellipse[:2])
            c.create_oval(x-4, y-4, x+4, y+4, outline=INK, width=2, tags="center")
        x, y = pixel(*self.result.axis)
        c.create_line(x-7, y, x+7, y, fill=AMBER, width=2, tags="axis")
        c.create_line(x, y-7, x, y+7, fill=AMBER, width=2, tags="axis")
        c.create_text(w/2, h-6, text="PUBLIC     /     MAILLE 2 m", fill=MUTED, font=("Helvetica", -10, "bold"))

    def hidden(self, event):
        if event.widget == self.win and self.busy:
            self.serial += 1

    def ask(self, title, body, *, pin=False):
        if self.busy or not self.current():
            return False
        serial, current, until = self.serial, self.code_serial, monotonic()+30
        self.busy = True
        try:
            accepted = messagebox.askyesno(title, body, parent=self.win, default=messagebox.NO)
        except tk.TclError:
            self.say("Confirmation interrompue. Aucun changement.")
            return False
        finally:
            self.busy = False
        if not accepted:
            return False
        self.monitor()
        if (not self.current() or self.serial != serial or monotonic() >= until
                or pin and self.code_serial != current):
            self.say("Confirmation périmée. Vérifier l’ID, la saisie et les codes. Aucun changement.")
            return False
        return True

    def capture(self):
        self.monitor()
        if self.busy or not self.current() or not self.reference or not self.observed or self.observed == self.witness:
            return
        words = [f"{key}={code}" for key, code in self.observed]
        legend = "\n".join("   ".join(words[i:i+3]) for i in range(0, len(words), 3))
        if not self.ask("Témoin de la mesure",
                        f"ID {self.fixture[0]}   ·   Ouverture de référence {fmt(self.reference.angle)}°\n"
                        f"Ces codes correspondent-ils aux conditions de la mesure à pleine puissance ?\n\n{legend}\n\n"
                        "Codes ramenés sur 16 bits. Le DIM, le pan et le tilt restent libres. "
                        "Le témoin reste dans le brouillon. Aucun envoi.", pin=True):
            return
        self.witness = self.observed
        self.changed(reloaded=True)
        self.say("Codes figés dans le brouillon. Vérifier l’estimation puis enregistrer l’ID.")

    def unpin(self):
        if self.current() and not self.busy and self.witness:
            self.witness = None
            self.changed(reloaded=True)
            self.say("Témoin retiré du brouillon. La mesure de référence est conservée.")

    def publish(self, action, text):
        if self.busy or not self.current():
            return
        try:
            action()
        except (OSError, ValueError) as exc:
            self.say(str(exc) if isinstance(exc, ValueError) else "Écriture impossible ou verrou occupé. Vérifier le dossier.")
            return
        self.load()
        self.say(text, GREEN)

    def save(self):
        if not self.current() or not self.reference or self.busy:
            return
        old, new = self.store.models.get(self.key), self.reference
        if new == old or (old and not self.ask("Remplacer la référence",
                f"Remplacer la référence photométrique de l’ID {self.fixture[0]} ?\n\n"
                f"Avant   {old.candela:.7g} cd à {fmt(old.angle)}°   ·   dès {fmt(old.minimum)} m\n"
                f"Après   {new.candela:.7g} cd à {fmt(new.angle)}°   ·   dès {fmt(new.minimum)} m\n"
                f"Témoin après remplacement   {'oui' if new.witness else 'non'}")):
            return
        self.publish(lambda: self.store.change(self.key, new), "Référence photométrique enregistrée pour cet ID uniquement.")

    def remove(self):
        if (self.current() and self.key in self.store.models and self.ask("Retirer la référence",
                f"Retirer la référence de l’ID {self.fixture[0]} et son témoin éventuel ?\n"
                "La pose et les courses optiques restent intactes.")):
            self.publish(lambda: self.store.change(self.key, None), "Référence et témoin retirés.")

    def undo(self):
        if self.store.before is not None:
            self.publish(self.store.undo, "Dernière écriture photométrique annulée.")

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(destroy=False)

    def close(self, _=None, destroy=True):
        if not self.closed:
            self.closed = True
            self.editor.photometry = None
            if destroy:
                self.win.destroy()
