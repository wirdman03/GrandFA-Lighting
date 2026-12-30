"""Étalonnage des projecteurs. Courbe et essais de niveau restent locaux."""
from itertools import count
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import desk_prompt as simpledialog
    from .gridview import BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR, watch_write
    from .profiles import ADDITIVE, ATTRIBUTES
else:
    import desk_prompt as simpledialog
    from gridview import BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR, watch_write
    from profiles import ADDITIVE, ATTRIBUTES

MAX = 65535
LINEAR = ((0, 0), (MAX, MAX))
REQUESTS = count(1)
CHANGES = {"CELL", "HOME", "CURVE", "CALIBRATE", "CALIBCOPY", "EXEMPT", "INHIBIT", "STOREGROUP", "MASTER",
           "UNDO", "REDO", "RESTORE", "LOAD", "RESUME", "STANDBY", "RECOVER", "RUN", "BATCH"}


def number(text, title, minimum=0, maximum=MAX):
    if (not text.isascii() or not text.isdecimal() or len(text) > len(str(maximum))
            or not minimum <= int(text) <= maximum):
        raise ValueError(f"{title} entre {minimum} et {maximum}.")
    return int(text)


def validate(points, attr):
    if not 2 <= len(points) <= 32:
        raise ValueError("Une courbe comporte de 2 à 32 points.")
    if points[0][0] != 0 or points[-1][0] != MAX:
        raise ValueError("La première entrée vaut 0 et la dernière 65535.")
    if attr == "DIM" and points[0][1] != 0:
        raise ValueError("La courbe DIM doit partir du noir.")
    for i, (x, y) in enumerate(points):
        if not 0 <= x <= MAX or not 0 <= y <= MAX:
            raise ValueError("Coordonnées attendues entre 0 et 65535.")
        if i and points[i-1][0] >= x:
            raise ValueError("Les entrées doivent être strictement croissantes.")
        if i and attr == "DIM" and points[i-1][1] > y:
            raise ValueError("La courbe DIM ne peut pas redescendre.")
    return tuple(points)


def interpolate(points, sample):
    """Interpolation sur 16 bits, les demi-unités vont vers le haut."""
    if not 0 <= sample <= MAX:
        raise ValueError("Entrée de courbe entre 0 et 65535.")
    x0, y0 = points[0]
    for x1, y1 in points[1:]:
        if sample <= x1:
            width = x1 - x0
            return (y0 * (x1 - sample) + y1 * (sample - x0) + width//2) // width
        x0, y0 = x1, y1
    raise ValueError("Courbe incomplète.")


def calibrated(raw, low, high):
    return (low * (MAX - raw) + high * raw + 32767) // MAX


def pair(item):
    a, b = item.split(":")
    return number(a, "Entrée"), number(b, "Sortie")


class Snapshot(NamedTuple):
    fixture: int
    attr: str
    home: int
    editable: bool
    low: int
    high: int
    curve: tuple | None
    parent: int | None
    children: tuple
    exempt: bool
    master: int
    groups: dict
    revision: int


def parse_snapshot(items, target):
    keys = {"id", "attr", "home", "editable", "min", "max", "curve", "parent", "children",
            "exempt", "master", "groups", "revision"}
    data = dict(item.split("=", 1) for item in items)
    if len(items) != len(keys) or data.keys() != keys:
        raise ValueError("Inspection incomplète ou répétée.")
    fixture = number(data["id"], "ID", 1)
    attr = data["attr"]
    if (fixture, attr) != target or attr not in ATTRIBUTES:
        raise ValueError("Réponse pour un autre projecteur ou attribut.")
    editable = bool(number(data["editable"], "Droit de réglage", 0, 1))
    exempt = bool(number(data["exempt"], "Exemption", 0, 1))
    low, high = number(data["min"], "Minimum"), number(data["max"], "Maximum")
    if editable != (attr != "DIM" and attr not in ADDITIVE) or (attr == "DIM" and low != 0):
        raise ValueError("Paramètres de sécurité incohérents.")
    curve = None
    if data["curve"] != "LINEAR":
        curve = validate([pair(p) for p in data["curve"].split(",")], attr)
    parent = None if data["parent"] == "-" else number(data["parent"], "Parent", 1)
    children = () if data["children"] == "-" else tuple(
        number(child, "Cellule", 1) for child in data["children"].split(","))
    if (len(set(children)) != len(children) or parent == fixture or fixture in children
            or parent in children):
        raise ValueError("Hiérarchie incohérente.")
    groups = {}
    if data["groups"] != "-":
        for item in data["groups"].split(","):
            group, level = pair(item)
            if not group or group in groups:
                raise ValueError("Groupe invalide ou répété.")
            groups[group] = level
    return Snapshot(fixture, attr, number(data["home"], "Repos"), editable, low, high, curve,
                    parent, children, exempt, number(data["master"], "Grand master"), groups,
                    number(data["revision"], "Révision", 0, 2**64 - 1))


def row(parent):
    frame = tk.Frame(parent, bg=parent["bg"])
    frame.pack(fill="x", pady=2)
    return frame


def label(parent, title, color=DIM, size=13, **kw):
    return tk.Label(parent, text=title, bg=parent["bg"], fg=color,
                    font=("Helvetica", -size, "bold"), **kw)


def panel(parent, title):
    frame = tk.Frame(parent, bg=PANEL, padx=8, pady=5)
    frame.pack(fill="x", pady=(0, 6))
    label(frame, title, LIVE).pack(anchor="w", pady=(0, 2))
    return frame


def field(parent, title, var, width=6):
    label(parent, title).pack(side="left", padx=(0, 4))
    entry = ttk.Entry(parent, width=width, textvariable=var)
    entry.pack(side="left", padx=(0, 6), ipady=2)
    return entry


class Calibration:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=8)
        self.win.title("GrandFA   /   Étalonnage et cellules")
        self.win.minsize(1020, 676)
        self.win.geometry("1100x720")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.closed = self.ready = False
        self.view = self.tag = self.sending = self.timer = None
        self.redraw = self.drag = self.curve = None
        self.active_group = self.process = self.request_process = None
        self.batch = None
        self.keep = {}
        self.group_drafts = {}
        self.selected = 0
        self.form = {key: tk.StringVar(self.win, value) for key, value in {
            "id": "", "attr": "DIM", "lo": "0", "hi": str(MAX), "home": "0",
            "parent": "", "children": "", "group": "", "limit": "", "probe": "32768",
            "x": "0", "y": "0",
        }.items()}
        self.actions = []
        self.build()
        for key in ("id", "attr"):
            watch_write(self.win, self.form[key], self.selector_changed)
        for key in ("lo", "hi", "probe", "x", "y", "home", "parent", "limit"):
            watch_write(self.win, self.form[key], self.queue_draw)
        self.controls()
        self.queue_draw()

    def button(self, parent, title, command, side="left"):
        item = ttk.Button(parent, text=title, command=command)
        item.pack(side=side, padx=2)
        self.actions.append(item)
        return item

    def build(self):
        header = row(self.win)
        label(header, "ÉTALONNAGE", LIVE, 17).pack(side="left", padx=(0, 12))
        self.id_entry = field(header, "ID", self.form["id"])
        self.id_entry.bind("<Return>", lambda _: self.inspect())
        self.picker = ttk.Combobox(header, textvariable=self.form["attr"], values=ATTRIBUTES,
                                   width=12, state="readonly")
        self.picker.pack(side="left", padx=(0, 8))
        self.read = ttk.Button(header, text="Lire les réglages", width=-1, command=self.inspect)
        self.read.pack(side="left")
        self.copy_button = ttk.Button(header, text="Copier…", width=-1, command=self.open_batch)
        self.copy_button.pack(side="left", padx=6)
        self.status = label(header, "Aucun projecteur chargé", GOLD, wraplength=272, justify="right")
        self.status.pack(side="right")
        self.hint = label(self.win, "Saisir un ID patché, choisir un attribut puis lire les réglages.",
                          INK, 13, height=2, anchor="w", justify="left", wraplength=990)
        self.hint.pack(side="bottom", fill="x")
        self.drafts = label(self.win, "", GOLD, 12, anchor="w")
        self.drafts.pack(side="bottom", fill="x")
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=(4, 0))
        right = tk.Frame(body, bg=BG)
        right.pack(side="right", fill="y", padx=(8, 0))
        self.right(right)
        graph = tk.Frame(body, bg=PANEL, padx=8, pady=8)
        graph.pack(fill="both", expand=True)
        self.chart(graph)

    def right(self, box):
        f = self.form
        correction = panel(box, "BORNES ET REPOS   /   16 BITS")
        bounds = row(correction)
        self.low = field(bounds, "De", f["lo"])
        self.high = field(bounds, "À", f["hi"])
        self.button(bounds, "Appliquer", self.apply_bounds, "right")
        self.bounds_note = label(correction, "", DIM, 12, anchor="w")
        self.bounds_note.pack(fill="x", pady=(0, 5))
        home = row(correction)
        self.home = field(home, "Repos", f["home"])
        self.home_reset = self.button(home, "Réinitialiser", lambda: self.apply_home(True), "right")
        self.home_save = self.button(home, "Appliquer", self.apply_home, "right")
        self.home_note = label(correction, "", DIM, 12, anchor="w")
        self.home_note.pack(fill="x")

        hierarchy = panel(box, "CELLULES")
        link = row(hierarchy)
        self.parent = field(link, "Parent", f["parent"])
        self.detach = self.button(link, "Détacher", lambda: self.attach(True), "right")
        self.button(link, "Rattacher", self.attach, "right")
        children = row(hierarchy)
        label(children, "Enfants directs").pack(side="left", padx=(0, 6))
        ttk.Entry(children, textvariable=f["children"], state="readonly", width=22).pack(
            side="left", fill="x", expand=True)

        limits = panel(box, "INHIBITION DE GROUPE")
        group = row(limits)
        self.groups = ttk.Combobox(group, width=7, textvariable=f["group"], state="readonly")
        self.groups.pack(side="left", padx=(0, 8))
        self.groups.bind("<<ComboboxSelected>>", self.choose_group)
        self.limit = field(group, "Limite", f["limit"])
        self.inhibit_button = self.button(group, "Appliquer", self.inhibit, "right")
        self.group_note = label(limits, "", DIM, 12, wraplength=356, justify="left", anchor="w", height=2)
        self.group_note.pack(fill="x")

        master = panel(box, "GRAND MASTER")
        master.pack_configure(pady=0)
        self.master = label(master, "État inconnu", INK, anchor="w")
        self.master.pack(fill="x")
        self.warning = label(master, "", ERROR, 12, wraplength=352, justify="left", anchor="w", height=3)
        self.warning.pack(fill="x")
        self.exempt_button = self.button(row(master), "Exempter l’intensité…", self.exempt)

    def chart(self, parent):
        legend = row(parent)
        label(legend, "●  Courbe", GOLD).pack(side="left", padx=(0, 18))
        label(legend, "●  Après les bornes", LIVE).pack(side="left")
        self.amount = label(legend, "2 / 32 points")
        self.button(legend, "›", lambda: self.select(self.selected + 1), "right").configure(width=2)
        self.amount.pack(side="right")
        self.button(legend, "‹", lambda: self.select(self.selected - 1), "right").configure(width=2)
        self.canvas = tk.Canvas(parent, bg=FIELD, width=535, height=302, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, pady=5)
        self.canvas.bind("<Configure>", self.queue_draw)
        self.canvas.bind("<ButtonPress-1>", self.pick)
        self.canvas.bind("<B1-Motion>", self.move)
        self.canvas.bind("<ButtonRelease-1>", self.drop)
        self.win.bind("<Escape>", self.revert_drag)
        standard = "Faire glisser un point pour le modifier. Cliquer ailleurs pour sonder la courbe."
        compact = "X = entrée, Y = sortie. Glisser un point ou cliquer ailleurs pour sonder."
        guide = label(parent, standard, DIM, 12, anchor="w")
        guide.pack(fill="x")
        point = row(parent)
        self.x = field(point, "Entrée", self.form["x"])
        self.y = field(point, "Sortie", self.form["y"])
        # Certains thèmes réservent onze caractères à chaque bouton.
        # Partager toute la place libre après les deux champs numériques.
        for text, operation in (("Ajouter", "add"), ("Modifier", "edit"), ("Retirer", "remove")):
            action = self.button(point, text, lambda op=operation: self.point(op))
            action.configure(width=-1)
            action.pack_configure(fill="x", expand=True)
        # Sur une police large, déplacer les noms des axes dans l’aide.
        axes = [widget for widget in point.winfo_children() if isinstance(widget, tk.Label)]
        names = ("Entrée", "Sortie")

        def fit_axes(event):
            # Toujours comparer à la largeur des libellés complets,
            # pour éviter d’osciller entre les deux versions à la limite.
            required = point.winfo_reqwidth()
            for item, name in zip(axes, names):
                font = item["font"]
                required += point.tk.call("font", "measure", font, name) - point.tk.call(
                    "font", "measure", font, item["text"])
            short = event.width < required
            if short == (axes[0]["text"] == "X"):
                return
            for item, text in zip(axes, ("X", "Y") if short else names):
                item.configure(text=text)
            guide.configure(text=compact if short else standard)

        point.bind("<Configure>", fit_axes)
        apply = row(parent)
        self.button(apply, "Préparer une droite", self.reset_curve)
        self.button(apply, "Appliquer la courbe", self.apply_curve, "right")
        probe = row(parent)
        field(probe, "Sonde", self.form["probe"])
        self.preview = label(probe, "", LIVE, 12, anchor="w", justify="left", height=2)
        self.preview.pack(fill="x", expand=True)
        label(parent, "La sonde reçoit l’entrée après mélange et masters. Les gestes sur le graphe restent locaux.",
              DIM, 12, anchor="w", justify="left", wraplength=550).pack(fill="x")

    @property
    def points(self):
        return self.curve or LINEAR

    def say(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    def open_batch(self):
        if self.batch:
            self.batch.win.lift()
            return self.batch
        if not self.can_edit():
            return
        if self.correction_pending():
            self.say("Courbe ou bornes en préparation. Appliquer ou relire ces réglages avant la copie.", GOLD)
            return
        if not self.connected(self.process):
            self.ready = False
            self.controls()
            self.say("Liaison moteur modifiée. Relire les réglages avant de copier.", ERROR)
            return
        if __package__:
            from .calibration_batch import CalibrationBatch
        else:
            from calibration_batch import CalibrationBatch
        self.batch = CalibrationBatch(self)
        return self.batch

    def copying(self):
        return bool(self.batch and self.batch.copying)

    def correction_pending(self):
        return self.drag is not None or bool(self.draft().keys() & {"CURVE", "CALIBRATE"})

    def connected(self, process):
        try:
            return (not self.closed and not self.desk.closing and process is not None
                    and process is self.desk.proc and process.poll() is None)
        except (OSError, ValueError):
            return False

    def cancel(self):
        if self.batch:
            self.batch.cancel()

    def can_edit(self):
        return bool(self.view and self.ready and not self.closed and not self.desk.closing
                    and self.tag is None and not self.sending and not self.copying()
                    and self.form["id"].get() == str(self.view.fixture)
                    and self.form["attr"].get() == self.view.attr)

    def controls(self):
        busy = self.tag is not None or self.sending or self.copying()
        view = self.view
        active = self.can_edit()
        self.read.configure(state="disabled" if busy else "normal")
        self.id_entry.configure(state="disabled" if busy else "normal")
        self.picker.configure(state="disabled" if busy else "readonly")
        self.copy_button.configure(state="normal" if active else "disabled")
        for item in self.actions + [self.x, self.y, self.low, self.high, self.parent]:
            item.configure(state="normal" if active else "disabled")
        if not active or view.attr == "DIM":
            self.low.configure(state="disabled")
        for item in self.home, self.home_save, self.home_reset:
            item.configure(state="normal" if active and view.editable else "disabled")
        if not active or view.parent is None:
            self.detach.configure(state="disabled")
        self.groups.configure(state="readonly" if active and view.groups else "disabled")
        for item in self.limit, self.inhibit_button:
            item.configure(state="normal" if active and view.groups else "disabled")
        if busy:
            self.status.configure(text="Lecture…" if self.tag is not None else "Application…", fg=GOLD)
        elif view:
            suffix = f"r{view.revision}" if active else "à relire"
            self.status.configure(text=f"ID {view.fixture} · {view.attr} · {suffix}",
                                  fg=LIVE if active else GOLD)
        else:
            self.status.configure(text="Aucun projecteur chargé", fg=GOLD)
        if self.batch:
            self.batch.source_changed()

    def selector_changed(self, *_):
        self.controls()
        if self.view:
            if self.can_edit():
                self.say("Chaque bouton applique uniquement le réglage associé.")
            else:
                self.say("Lire les réglages pour actualiser le graphe et autoriser les modifications.", GOLD)

    def geometry(self):
        canvas = self.canvas
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if w <= 1 or h <= 1:
            w, h = int(canvas["width"]), int(canvas["height"])
        return 52, 15, max(1, w - 77), max(1, h - 47)

    def xy(self, x, y):
        left, top, width, height = self.geometry()
        return left + width * x / MAX, top + height * (MAX - y) / MAX

    def coordinates(self, event):
        left, top, width, height = self.geometry()
        return (max(0, min(MAX, round((event.x - left) * MAX / width))),
                max(0, min(MAX, round((top + height - event.y) * MAX / height))))

    def queue_draw(self, *_):
        if self.batch:
            self.batch.source_changed()
        if self.redraw is None and not self.closed:
            self.redraw = self.win.after_idle(self.draw)

    def bounds(self):
        low = number(self.form["lo"].get(), "Première borne")
        high = number(self.form["hi"].get(), "Dernière borne")
        if self.view.attr == "DIM" and low:
            raise ValueError("La première borne du DIM doit rester à zéro.")
        return low, high

    def draw(self):
        self.redraw = None
        c = self.canvas
        c.delete("all")
        left, top, width, height = self.geometry()
        right, bottom = left + width, top + height
        for level in (0, 16384, 32768, 49152, MAX):
            x, y = self.xy(level, level)
            c.create_line(x, top, x, bottom, fill=EDGE)
            c.create_line(left, y, right, y, fill=EDGE)
            c.create_text(x, bottom + 15, text=level, fill=DIM, font=("Helvetica", 10))
            c.create_text(left - 8, y, text=level, fill=DIM, anchor="e", font=("Helvetica", 10))
        if not self.view:
            c.create_text(left + width/2, top + height/2, text="Lire un projecteur pour commencer",
                          fill=INK, font=("Helvetica", 14, "bold"))
            self.preview.configure(text="Essai local sur 16 bits.", fg=DIM)
            return
        changes = self.draft()
        names = {"CURVE": "courbe", "CALIBRATE": "bornes", "HOME": "repos", "CELL": "parent",
                 "INHIBIT": "limites de groupe"}
        pending = "  ·  ".join(names[verb] for verb in changes)
        self.drafts.configure(text=f"En préparation  /  {pending}" if pending else "")
        points = self.points
        self.amount.configure(text=f"Point {self.selected + 1} sur {len(points)}  ·  32 max.")
        c.create_line(left, bottom, right, top, fill=DIM, dash=(4, 4))
        try:
            lo, hi = self.bounds()
            corrected = [self.xy(x, calibrated(y, lo, hi)) for x, y in points]
            c.create_line(*corrected, fill=LIVE, width=5, tags="corrected")
            value = number(self.form["probe"].get(), "Sonde")
            y = interpolate(points, value)
            v = calibrated(y, lo, hi)
            x, yp = self.xy(value, v)
            c.create_line(x, top, x, bottom, fill=INK, dash=(2, 3))
            c.create_oval(x-5, yp-5, x+5, yp+5, outline=INK, width=2, fill=LIVE)
            self.preview.configure(
                text=f"Courbe {y}   →   avec bornes {v}\n8 bits  {(v+128)//257}      ·      16 bits  fort {v >> 8}  ·  fin {v & 255}",
                fg=LIVE)
        except ValueError as e:
            self.preview.configure(text=str(e), fg=ERROR)
        c.create_line(*[self.xy(x, y) for x, y in points], fill=GOLD, width=2, tags="curve")
        for i, point in enumerate(points):
            x, y = self.xy(*point)
            selected = i == self.selected
            r = 7 if selected else 5
            c.create_oval(x-r, y-r, x+r, y+r, fill=GOLD if selected else FIELD,
                          outline=INK if selected else GOLD, width=2, tags="knot")

    def select(self, index):
        self.selected = max(0, min(len(self.points) - 1, index))
        x, y = self.points[self.selected]
        self.form["x"].set(x)
        self.form["y"].set(y)
        self.queue_draw()

    def pick(self, event):
        if not self.can_edit():
            return
        pixels = [self.xy(*p) for p in self.points]
        distances = [((event.x-x)**2 + (event.y-y)**2, i) for i, (x, y) in enumerate(pixels)]
        d, index = min(distances)
        if d <= 13**2:
            self.drag = self.curve, self.selected
            self.select(index)
            self.say("Échap annule ce déplacement. Appliquer la courbe pour modifier le spectacle.", GOLD)
        else:
            self.form["probe"].set(self.coordinates(event)[0])

    def move(self, event):
        if self.drag is None or not self.can_edit():
            return
        points, i = list(self.points), self.selected
        x, y = self.coordinates(event)
        if i in (0, len(points)-1):
            x = points[i][0]
        else:
            x = min(points[i+1][0]-1, max(points[i-1][0]+1, x))
        if self.view.attr == "DIM":
            ceiling = points[i+1][1] if i+1 < len(points) else MAX
            y = min(ceiling, max(points[i-1][1], y)) if i else 0
        if points[i] != (x, y):
            points[i] = x, y
            self.curve = tuple(points)
            self.select(i)

    def drop(self, _):
        self.drag = None
        if self.batch:
            self.batch.source_changed()

    def revert_drag(self, _=None):
        if self.drag is not None:
            self.curve, self.selected = self.drag
            self.drag = None
            self.say("Déplacement annulé.")
        self.select(self.selected)
        return "break"

    def point(self, operation):
        if not self.can_edit():
            return
        try:
            points, index = list(self.points), self.selected
            if operation == "remove":
                if index in (0, len(points)-1):
                    raise ValueError("Les points de départ et d’arrivée sont nécessaires.")
                points.pop(index)
            else:
                point = (number(self.form["x"].get(), "Entrée"), number(self.form["y"].get(), "Sortie"))
                if operation == "add":
                    points.append(point)
                    points.sort()
                    index = points.index(point)
                elif operation == "edit":
                    points[index] = point
                else:
                    raise ValueError("Modification inconnue.")
            self.curve = validate(points, self.view.attr)
            self.select(index)
            self.say("Point modifié localement. Appliquer la courbe pour l’envoyer.", GOLD)
        except ValueError as e:
            self.say(str(e), ERROR)

    def reset_curve(self):
        if self.can_edit():
            self.curve = None
            self.select(0)
            self.say("Droite préparée. Appliquer la courbe pour retirer les points enregistrés.", GOLD)

    def pending_point(self):
        return (self.form["x"].get(), self.form["y"].get()) != tuple(map(str, self.points[self.selected]))

    def apply_curve(self):
        if not self.can_edit():
            return
        if self.pending_point():
            self.say("Utiliser Ajouter ou Modifier pour inclure la saisie, ou Échap pour l’abandonner.", ERROR)
            return
        value = "RESET" if self.curve is None else " ".join(f"{x}:{y}" for x, y in self.curve)
        self.submit(f"CURVE {self.view.fixture} {self.view.attr} {value}")

    def apply_bounds(self):
        if not self.can_edit():
            return
        try:
            lo, hi = self.bounds()
            self.submit(f"CALIBRATE {self.view.fixture} {self.view.attr} {lo} {hi}")
        except ValueError as e:
            self.say(str(e), ERROR)

    def apply_home(self, reset=False):
        if not self.can_edit() or not self.view.editable:
            return
        try:
            home = "RESET" if reset else number(self.form["home"].get(), "Repos")
            self.submit(f"HOME {self.view.fixture} {self.view.attr} {home}")
        except ValueError as e:
            self.say(str(e), ERROR)

    def attach(self, detach=False):
        if not self.can_edit():
            return
        try:
            if detach:
                if self.view.parent is None:
                    raise ValueError("Ce projecteur n’a pas de parent.")
                parent = "OFF"
            else:
                parent = number(self.form["parent"].get(), "ID du parent", 1)
                if parent == self.view.fixture or parent in self.view.children:
                    raise ValueError("Un projecteur ne peut pas devenir son propre parent ou ancêtre.")
            self.submit(f"CELL {parent} {self.view.fixture}")
        except ValueError as e:
            self.say(str(e), ERROR)

    def note_group(self, drafts):
        if self.active_group is not None:
            text = self.form["limit"].get()
            if text == str(self.view.groups[self.active_group]):
                drafts.pop(self.active_group, None)
            else:
                drafts[self.active_group] = text

    def choose_group(self, _=None):
        self.note_group(self.group_drafts)
        self.active_group = None
        group = self.form["group"].get()
        levels = self.view.groups
        if group not in tuple(map(str, levels)):
            self.form["limit"].set("")
            self.group_note.configure(text="Ce projecteur n’appartient à aucun groupe.")
            return
        self.active_group = int(group)
        self.form["limit"].set(self.group_drafts.get(self.active_group, levels[self.active_group]))
        self.group_note.configure(text=f"Tout le groupe {group}   ·   65535 lève la limite.\n"
                                       f"Limite la plus basse pour cet ID   ·   {min(levels.values())}")

    def inhibit(self):
        if not self.can_edit():
            return
        try:
            group = number(self.form["group"].get(), "Groupe", 1)
            if group != self.active_group or group not in self.view.groups:
                raise ValueError("Choisir un groupe contenant ce projecteur.")
            level = number(self.form["limit"].get(), "Limite du groupe")
            self.submit(f"INHIBIT {group} {level}")
        except ValueError as e:
            self.say(str(e), ERROR)

    def exempt(self):
        if not self.can_edit():
            return
        view = self.view
        if not view.exempt:
            if not messagebox.askyesno(
                    "Exempter du grand master",
                    f"Le projecteur {view.fixture} pourra rester allumé même avec le grand master à zéro. "
                    "Sa lumière peut augmenter immédiatement. Poursuivre ?",
                    parent=self.win, icon="warning", default="no"):
                return
            if self.view is not view or not self.can_edit():
                self.say("Les réglages ont changé. Exemption abandonnée.", ERROR)
                return
            typed = simpledialog.askstring("Confirmer l’exemption",
                                           f"Retape l’ID {view.fixture} pour ignorer le grand master.",
                                           parent=self.win)
            if typed != str(view.fixture) or self.view is not view or not self.can_edit():
                self.say("Exemption abandonnée. Aucun ordre envoyé.", GOLD)
                return
        self.submit(f"EXEMPT {view.fixture} {'OFF' if view.exempt else 'ON'}")

    def draft(self):
        """Ne réappliquer aucune modification en attente après une lecture."""
        if not self.view:
            return {}
        view, f = self.view, self.form
        draft = {}
        if self.curve != view.curve or self.pending_point():
            draft["CURVE"] = self.curve, self.selected, f["x"].get(), f["y"].get()
        if (f["lo"].get(), f["hi"].get()) != (str(view.low), str(view.high)):
            draft["CALIBRATE"] = f["lo"].get(), f["hi"].get()
        if view.editable and f["home"].get() != str(view.home):
            draft["HOME"] = f["home"].get()
        if f["parent"].get() != str(view.parent or ""):
            draft["CELL"] = f["parent"].get()
        if self.active_group is not None:
            levels = self.group_drafts.copy()
            self.note_group(levels)
            if levels:
                draft["INHIBIT"] = levels
        return draft

    def display(self, view):
        previous = self.view
        same = previous and (previous.fixture, previous.attr) == (view.fixture, view.attr)
        group = self.active_group if same else None
        selected = self.selected if same else 0
        self.view = view
        self.ready = False
        f, keep = self.form, self.keep
        f["lo"].set(keep.get("CALIBRATE", (view.low, view.high))[0])
        f["hi"].set(keep.get("CALIBRATE", (view.low, view.high))[1])
        f["home"].set(keep.get("HOME", view.home))
        f["parent"].set(keep.get("CELL", view.parent or ""))
        f["children"].set(", ".join(map(str, view.children)) or "Aucun")
        self.bounds_note.configure(text="Pour DIM, la première borne reste à zéro."
                                   if view.attr == "DIM" else "Inverser les bornes inverse le sens de sortie.")
        self.home_note.configure(text="Valeur avant correction en l’absence de source."
                                 if view.editable else "Repos réservé par le moteur pour cet attribut.")
        self.groups.configure(values=tuple(map(str, view.groups)))
        self.active_group = None
        self.group_drafts = {g: level for g, level in keep.get("INHIBIT", {}).items()
                             if g in view.groups}
        f["group"].set(group if group in view.groups else next(iter(view.groups), ""))
        self.choose_group()
        state = "EXEMPTÉ" if view.exempt else "Intensité liée"
        self.master.configure(text=f"{state}   ·   Grand master {view.master} ({view.master/MAX:.1%})",
                              fg=ERROR if view.exempt else INK)
        self.warning.configure(text="Un appareil exempté peut rester allumé avec le grand master à zéro. "
                                    "Le parent et les limites de groupe restent actifs.")
        self.exempt_button.configure(text="Rétablir le grand master" if view.exempt else "Exempter l’intensité…")
        self.curve = view.curve
        if "CURVE" in keep:
            self.curve, selected, x, y = keep["CURVE"]
            self.select(selected)
            f["x"].set(x)
            f["y"].set(y)
        else:
            self.select(selected)
        self.ready = True
        self.controls()
        if self.draft():
            self.say("Réglages relus. Les saisies conservées restent locales jusqu’à application.", GOLD)
        else:
            self.say("Réglages à jour. Chaque bouton applique uniquement le réglage associé.", LIVE)
        self.keep = {}

    def inspect(self):
        if self.closed or self.tag is not None or self.sending or self.copying():
            return
        try:
            ident = number(self.form["id"].get(), "ID de projecteur", 1)
            attr = self.form["attr"].get()
            if attr not in ATTRIBUTES:
                raise ValueError("Choisir un attribut de la liste.")
        except ValueError as e:
            self.say(str(e), ERROR)
            return
        keep = self.draft()
        if keep:
            if (ident, attr) == (self.view.fixture, self.view.attr):
                choice = messagebox.askyesnocancel(
                    "Saisies locales", "Conserver les réglages en préparation après relecture ?\n"
                    "Oui conserve les saisies locales. Non les remplace par les valeurs du spectacle.",
                    parent=self.win, default="cancel")
                if choice is None:
                    return
                if not choice:
                    keep = {}
            else:
                if not messagebox.askyesno("Changer de cible", "Abandonner les saisies en préparation ?",
                                           parent=self.win, default="no"):
                    return
                keep = {}
        self.form["id"].set(ident)
        self.begin((ident, attr), keep)

    def begin(self, target, keep):
        self.target, self.keep = target, keep
        self.tag = next(REQUESTS) & 0xffffffff
        self.wait()
        self.desk.dispatch(f"INSPECT {target[0]} {target[1]} {self.tag}")

    def submit(self, command):
        if not self.can_edit():
            return
        if not self.connected(self.process):
            self.ready = False
            self.controls()
            self.say("Liaison moteur modifiée. Relire les réglages avant de poursuivre.", ERROR)
            return
        self.keep = self.draft()
        verb = command.split()[0]
        if verb == "INHIBIT":
            self.keep.get(verb, {}).pop(self.active_group, None)
        else:
            self.keep.pop(verb, None)
        self.sending = command
        self.wait()
        self.desk.dispatch(f"CALIBEDIT {self.view.revision} {command}")

    def wait(self):
        self.request_process = self.desk.proc
        self.drag = None
        self.ready = False
        self.controls()
        self.say("En attente du moteur…")
        self.timer = self.win.after(4000, self.expire)

    def stop_timer(self):
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None

    def expire(self):
        self.timer = None
        self.tag = self.sending = None
        self.ready = False
        self.controls()
        self.say("Réponse manquante. Relire les réglages avant de poursuivre.", ERROR)

    def receive(self, message):
        if self.closed:
            return False
        parts = message.split()
        if len(parts) < 2:
            return False
        if self.batch and self.batch.receive(message, parts):
            return parts[1] == "CALIBPLAN"
        if parts[1] == "CALIBPLAN":
            return True
        if parts[1] == "INSPECT":
            if (self.tag is None or len(parts) < 3 or parts[2] != f"#{self.tag}"
                    or parts[0] not in ("OK", "ERR")):
                return False
            self.stop_timer()
            self.tag = None
            try:
                if not self.connected(self.request_process):
                    raise ValueError("Liaison moteur modifiée. Relire la fiche.")
                if parts[0] == "ERR":
                    raise ValueError(" ".join(parts[3:]) or "Lecture impossible.")
                view = parse_snapshot(parts[3:], self.target)
                if self.view and view.revision < self.view.revision and self.desk.proc is self.process:
                    raise ValueError("Révision antérieure à la dernière lecture.")
                self.process = self.desk.proc
                self.display(view)
            except ValueError as e:
                self.ready = False
                self.controls()
                self.say(f"Lecture refusée. {e}", ERROR)
            return True

        if self.sending:
            if not self.connected(self.request_process):
                self.stop_timer()
                self.sending = None
                self.ready = False
                self.controls()
                self.say("Liaison moteur modifiée. Vérifier les réglages avant de poursuivre.", ERROR)
            elif message == "OK " + self.sending:
                self.stop_timer()
                self.sending = None
                self.begin((self.view.fixture, self.view.attr), self.keep)
            elif message.startswith(("ERR CALIBEDIT ", "ERR commande appliquée")):
                self.stop_timer()
                self.sending = None
                if parts[1] == "CALIBEDIT" and "révision" not in message:
                    self.ready = True
                    self.say("Réglage refusé. " + " ".join(parts[2:]), ERROR)
                else:
                    self.ready = False
                    self.say(" ".join(parts[2:] if parts[1] == "CALIBEDIT" else parts[1:])
                             + ". Relire les réglages.", ERROR)
                self.controls()
            return False

        if self.view and self.ready and parts[0] == "OK" and parts[1] in CHANGES:
            if self.can_edit() and not self.draft() and self.drag is None:
                self.begin((self.view.fixture, self.view.attr), {})
            else:
                self.ready = False
                self.controls()
                self.say("Spectacle modifié ailleurs. Relire avant de poursuivre. Les saisies sont conservées.", GOLD)
        return False

    def close(self):
        if self.closed:
            return
        if not self.desk.closing and (self.sending or self.copying() or self.draft()):
            warning = "Un ordre a déjà été envoyé. Fermer ne l’annule pas. " if self.sending or self.copying() else ""
            if not messagebox.askyesno("Fermer l’étalonnage",
                                       warning + "Abandonner les saisies locales et fermer ?",
                                       parent=self.win, default="no"):
                return
        self.closed = True
        if self.batch:
            self.batch.close()
        self.stop_timer()
        if self.redraw is not None:
            self.win.after_cancel(self.redraw)
            self.redraw = None
        self.desk.calibration = None
        self.win.destroy()
