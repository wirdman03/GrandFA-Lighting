"""Éditeur de cycles. Échantillonnage local en centièmes de milliseconde."""
from bisect import bisect_right
from collections import deque
from fractions import Fraction
from functools import lru_cache
from itertools import count
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import tap
    from .gridview import (BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR,
                           desktop_metrics, edited, signed, watch_write)
    from .profiles import ATTRIBUTES
else:
    import tap
    from gridview import (BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR,
                          desktop_metrics, edited, signed, watch_write)
    from profiles import ATTRIBUTES

COLORS = (LIVE, GOLD, "#89bdff", "#d6a6ff", "#ffa6aa", "#bada79")
U32, U64 = 2**32-1, 2**64-1
TAGS = count(1)
CLOCKS = ("FREE", "TC", *(f"SYNC{i}" for i in range(1, 17)))
SHAPES = {"LIN": "Linéaire", "IN": "Accéléré", "OUT": "Décéléré", "EASE": "Lissé", "SINE": "Sinusoïdal"}


def number(raw, title, low, high):
    if (not raw.isascii() or not raw.isdecimal() or len(raw) > len(str(high))
            or not low <= int(raw) <= high):
        raise ValueError(f"{title} entre {low} et {high}.")
    return int(raw)


class Step(NamedTuple):
    level: int
    hold: int
    fade: int
    shape: str = "LIN"

    def token(self):
        return f"{self.level}:{self.hold}:{self.fade}" + ("" if self.shape == "LIN" else ":" + self.shape)


DEFAULT = (Step(0, 0, 400), Step(65535, 300, 200), Step(16384, 100, 0))
MODELS = {
    "Triangle": (Step(0, 0, 500), Step(65535, 0, 500)),
    "Sinus": (Step(0, 0, 500, "SINE"), Step(65535, 0, 500, "SINE")),
    "Impulsion": (Step(0, 450, 100, "IN"), Step(65535, 50, 400, "OUT")),
    "Chenillard": (Step(65535, 250, 0), Step(0, 750, 0)),
}


def level(text, relative):
    return signed(text, "Décalage") if relative else number(text, "Niveau", 0, 65535)


def parse_step(raw, relative=False):
    parts = raw.split(":")
    if len(parts) not in (3, 4):
        raise ValueError("Pas incomplet.")
    shape = parts[3] if len(parts) == 4 else "LIN"
    return Step(level(parts[0], relative), number(parts[1], "Maintien", 0, U32),
                number(parts[2], "Fondu", 0, U32), shape)


def validate(steps, relative=False):
    if not 2 <= len(steps) <= 64:
        raise ValueError("Prévoir de 2 à 64 pas.")
    total = 0
    result = []
    for row in steps:
        if len(row) not in (3, 4):
            raise ValueError("Pas incomplet.")
        step = Step(*row)
        if not (-65535 if relative else 0) <= step.level <= 65535:
            raise ValueError("Décalage de −65 535 à 65 535." if relative else "Niveau de 0 à 65 535.")
        if step.hold < 0 or step.fade < 0 or not step.hold+step.fade:
            raise ValueError("Durée de pas strictement positive.")
        if step.shape not in SHAPES:
            raise ValueError("Choisir une courbe de fondu.")
        total += step.hold + step.fade
        if total > U32:
            raise ValueError("La durée totale dépasse 4 294 967 295 ms.")
        result.append(step)
    return tuple(result), total


UNIT = 1 << 32


def nearest(value, divisor):
    # Même arrondi que le moteur, demi-code vers l'extérieur du zéro.
    rounded = (abs(value) + divisor//2)//divisor
    return -rounded if value < 0 else rounded


@lru_cache(maxsize=4096)
def weight(shape, t):
    """Fractions Q32 identiques au moteur, y compris la symétrie du demi-cosinus."""
    if shape == "IN":
        return nearest(t*t, UNIT)
    if shape == "OUT":
        return UNIT-nearest((UNIT-t)**2, UNIT)
    if shape == "EASE":
        return nearest(t*t*(3*UNIT-2*t), UNIT**2)
    if shape != "SINE":
        raise ValueError("Courbe inconnue.")
    if t == UNIT//2:
        return t
    theta = nearest(min(t, UNIT-t)*13493037705, UNIT)
    term = cosine = UNIT
    for n in range(1, 10):
        term = nearest(term*theta*theta, 2*n*(2*n-1)*UNIT*UNIT)
        cosine += -term if n % 2 else term
    low = nearest(UNIT-min(UNIT, max(0, cosine)), 2)
    return low if t < UNIT//2 else UNIT-low


def blend(a, b, x, width, shape):
    if shape != "LIN":
        x, width = weight(shape, nearest(x*UNIT, width)), UNIT
    return nearest(a*(width-x) + b*x, width)


class Cycle:
    """Aucune horloge murale. Une position combine degrés et centièmes de ms."""

    def __init__(self, steps, relative=False):
        self.steps, self.period = validate(steps, relative)
        self.ends = []
        self.length = 0
        for step in self.steps:
            self.length += (step.hold+step.fade) * 36000
            self.ends.append(self.length)

    def at(self, position):
        pos = position % self.length
        i = bisect_right(self.ends, pos)
        step = self.steps[i]
        width = step.fade*36000
        x = pos-self.ends[i]+width
        if x <= 0:
            return step.level
        return blend(step.level, self.steps[(i+1) % len(self.steps)].level, x, width, step.shape)

    def sample(self, elapsed, phase=0, speed=100):
        return self.at(elapsed*speed*360 + phase*self.period*100)

    def path(self, phase, resolution=512):
        # Inclure précisément les changements de pas évite les fausses pentes
        # lorsqu’un maintien se termine par une coupure franche.
        shift = phase*self.period*100
        points = {self.length*i//resolution for i in range(resolution+1)}
        jumps = {}
        for step, edge in zip(self.steps, self.ends):
            end = (edge-shift) % self.length or self.length
            points.add(end)
            points.add((edge-shift-step.fade*36000) % self.length)
            if not step.fade:
                jumps[end] = step.level
        for x in sorted(points):
            if x in jumps:
                yield x/self.length, jumps[x]
            yield x/self.length, self.at(x+shift)


class Snapshot(NamedTuple):
    ident: int
    selection: int
    speeds: tuple
    steps: tuple
    revision: int
    relative: bool = False


def parse_view(items, requested):
    if len(items) < 5:
        raise ValueError("Lecture de motif tronquée.")
    data = dict(field.split("=", 1) for field in items[:4] + items[-1:])
    if data.keys() != {"id", "exists", "selection", "speeds", "revision"}:
        raise ValueError("Champs du motif incomplets.")
    ident = number(data["id"], "Numéro de motif", 1, 65535)
    exists = number(data["exists"], "Présence", 0, 1)
    speeds = tuple(number(v, "Vitesse", 0, 1600) for v in data["speeds"].split(","))
    if ident != requested or len(speeds) != 16 or bool(items[4:-1]) != bool(exists):
        raise ValueError("Réponse pour un autre motif ou état incohérent.")
    relative = items[4] == "REL"
    encoded = items[5:-1] if relative else items[4:-1]
    steps = validate([parse_step(s, relative) for s in encoded], relative)[0] if exists else ()
    return Snapshot(ident, number(data["selection"], "Sélection", 0, 65535), speeds, steps,
                    number(data["revision"], "Révision", 0, U64), relative)


def row(parent):
    box = tk.Frame(parent, bg=parent["bg"])
    box.pack(fill="x", pady=2)
    return box


def label(parent, title="", color=DIM, size=13, side="left", **kw):
    item = tk.Label(parent, text=title, bg=parent["bg"], fg=color, font=("Helvetica", size, "bold"), **kw)
    item.pack(side=side, padx=(0, 5))
    return item


def button(parent, title, command, side="left"):
    item = ttk.Button(parent, text=title, command=command)
    item.pack(side=side, padx=2)
    return item


def enable(widget, active):
    widget.configure(state="normal" if active else "disabled")


def fit_content(win, width, height):
    size = max(width, win.winfo_reqwidth()), max(height, win.winfo_reqheight())
    if win.minsize() != size:
        win.minsize(*size)
    return size


class Pattern:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=10)
        small = desk.root.winfo_screenwidth() < 1160 or desk.root.winfo_screenheight() < 800
        initial = (1000, 640) if small else (1140, 744)
        self.win.geometry("%sx%s" % initial)
        self.compact, self.short_buttons = False, []
        self.reflowing = False
        self.win.title("GrandFA   /   Édition de cycle")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.view = self.process = self.tag = self.sending = None
        self.timer = self.drawing = self.tap_window = self.width_window = None
        self.closed = self.ready = self.loading = self.confirming = False
        self.review_epoch = 0
        self.history = deque(maxlen=32)
        self.speeds = {}
        self.relative = False
        self.steps = DEFAULT
        self.focus = 0
        self.form = {key: tk.StringVar(self.win, value) for key, value in {
            "id": "1", "attr": "DIM", "clock": "FREE", "phase": "0", "spread": "45",
            "speed": "100", "lanes": "4", "probe": "0", "curve": "LIN", "level": "0",
            "hold": "0", "fade": "400", "layer": "Absolu",
        }.items()}
        self.build()
        self.load(DEFAULT)
        for key, var in self.form.items():
            if key not in ("lanes", "probe"):
                watch_write(self.win, var, self.revoke_review)
        watch_write(self.win, self.form["id"], self.id_changed)
        watch_write(self.win, self.form["clock"], self.clock_changed)
        watch_write(self.win, self.form["speed"], self.speed_changed)
        for key in ("phase", "spread", "lanes", "probe", "level", "hold", "fade", "curve"):
            watch_write(self.win, self.form[key], self.queue_draw)
        self.clock_changed()
        # Les boutons Aqua de Tk 9 demandent davantage de hauteur que Tk 8.6.
        self.win.update_idletasks()
        self.full = max(1040, self.win.winfo_reqwidth()), max(680, self.win.winfo_reqheight())
        self.layout(*initial)
        self.win.bind("<Configure>", self.resize, add="+")
        self.request(1)

    def resize(self, event):
        if not self.closed and event.widget is self.win and min(event.width, event.height) > 1:
            self.layout(event.width, event.height)

    def layout(self, width, height):
        # Sur Aqua une mise à jour de géométrie livre aussi les précédents
        # événements Configure. Conserver les mesures du geste en cours.
        if self.reflowing:
            return
        self.reflowing = True
        try:
            self.fit_layout(width, height)
        finally:
            self.reflowing = False

    def fit_layout(self, width, height):
        # Passer au format réduit avant de toucher la taille minimale normale.
        # Se donner un peu plus de marge pour le quitter, sans oscillation.
        margin = 28 if self.compact else 12
        compact = width < self.full[0]+margin or height < self.full[1]+margin
        if compact != self.compact:
            self.compact = compact
            self.win.configure(padx=7 if compact else 12, pady=4 if compact else 10)
            self.chart.configure(pady=2 if compact else 5)
            self.chart.pack_configure(pady=(2, 2) if compact else (5, 6))
            for box in self.panels:
                box.configure(pady=3 if compact else 7)
                for widget in box.winfo_children():
                    if widget.winfo_manager() == "pack" and isinstance(widget, tk.Frame):
                        widget.pack_configure(pady=1 if compact else (4 if widget is self.raw.master else 2))
            self.plot.configure(height=100 if compact else 164)
            self.caption.configure(text="Val." if compact else "Niveau")
            self.curve.configure(width=5 if compact else 6)
            for item in self.short_buttons:
                item.configure(width=-1 if compact else "")
            self.win.update_idletasks()
        if self.compact:
            fit_content(self.win, 990, 620)
        else:
            self.full = fit_content(self.win, 1040, 680)

    def field(self, parent, name, key, width=6):
        if name:
            caption = label(parent, name)
            if key == "level":
                self.caption = caption
        widget = ttk.Entry(parent, textvariable=self.form[key], width=width)
        widget.pack(side="left", padx=(0, 5), ipady=2)
        return widget

    def options(self, parent, key, values, width):
        widget = ttk.Combobox(parent, textvariable=self.form[key], values=values, width=width, state="readonly")
        widget.pack(side="left", padx=(0, 5))
        return widget

    def build(self):
        top = row(self.win)
        label(top, "CYCLE", LIVE, 17)
        self.number = self.field(top, "Motif", "id")
        self.number.bind("<Return>", lambda _: self.read())
        self.read_button = button(top, "Lire le motif", self.read)
        self.layer = self.options(top, "layer", ("Absolu", "Relatif"), 8)
        self.layer.bind("<<ComboboxSelected>>", self.change_layer)
        self.status = label(top, "En attente", GOLD, 13, height=2, justify="left")
        self.summary = label(top, side="right", color=INK, height=2, justify="right")
        self.chart = chart = tk.Frame(self.win, bg=PANEL, padx=9, pady=5)
        chart.pack(fill="both", expand=True, pady=(5, 6))
        tools = row(chart)
        label(tools, "APERÇU LOCAL", LIVE)
        label(tools, "Rangs")
        self.lanes = self.options(tools, "lanes", tuple(map(str, range(1, 7))), 3)
        self.probe = self.field(tools, "Sonde en ms", "probe", 12)
        self.cycle_title = label(tools, "Cliquer sur le tracé pour sonder.", side="right", size=12)
        self.plot = tk.Canvas(chart, width=780, height=164, bg=FIELD, highlightthickness=0)
        self.plot.pack(fill="both", expand=True, pady=2)
        self.plot.bind("<Configure>", self.queue_draw)
        self.plot.bind("<ButtonPress-1>", self.probe_at)
        self.plot.bind("<B1-Motion>", self.probe_at)
        keys = row(chart)
        self.legend = [label(keys, "", color, 12) for color in COLORS]
        self.info = tk.Label(self.win, text="Lecture…", fg=DIM, bg=BG, wraplength=975, justify="left",
                             anchor="w", height=2, font=("Helvetica", 13, "bold"))
        self.info.pack(side="bottom", fill="x", pady=(3, 0))

        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="x")
        settings = tk.Frame(body, bg=PANEL, padx=9, pady=7)
        settings.pack(side="right", padx=(9, 0), fill="y")
        self.settings(settings)
        editor = tk.Frame(body, bg=PANEL, padx=9, pady=7)
        editor.pack(fill="both", expand=True)
        self.editor(editor)
        self.panels = settings, editor

    def settings(self, parent):
        head = row(parent)
        label(head, "PHASE ET HORLOGE", LIVE)
        self.tap_button = button(head, "Tempo par frappes…", self.open_tap, "right")
        target = row(parent)
        self.attr = self.options(target, "attr", ATTRIBUTES, 9)
        self.phase = self.field(target, "Phase °", "phase", 4)
        self.spread = self.field(target, "Écart °", "spread", 4)
        clocks = row(parent)
        self.clock = self.options(clocks, "clock", CLOCKS, 8)
        self.speed = self.field(clocks, "%", "speed", 5)
        self.speed_save = button(clocks, "Appliquer la vitesse", self.apply_speed, "right")
        self.clock_info = label(row(parent), size=12, wraplength=380, height=2, justify="left")
        tools = row(parent)
        label(tools, "MOTIF LOCAL", LIVE)
        self.width_button = button(tools, "Durée et largeurs…", self.open_widths, "right")
        models = row(parent)
        for name in MODELS:
            self.short_buttons.append(button(models, name, lambda model=name: self.model(model)))
        self.store = button(row(parent), "Enregistrer le motif seul", lambda: self.apply(False))
        self.assign = button(row(parent), "Enregistrer et appliquer à la sélection", lambda: self.apply(True))
        label(row(parent), "Modifier un motif partagé peut changer les lectures en cours, même en aveugle.",
              GOLD, 12, wraplength=365, justify="left", height=2)

    def editor(self, parent):
        tools = row(parent)
        label(tools, "PAS ET FONDUS   /   MS", LIVE)
        self.undo = button(tools, "Annuler le dernier geste", self.undo_local, "right")
        self.dirty = label(tools, side="right", size=12, color=GOLD)
        holder = tk.Frame(parent, bg=PANEL)
        holder.pack(fill="both", expand=True, pady=4)
        ttk.Style(self.win).configure("Pattern.Treeview", rowheight=23, font=("Helvetica", 12))
        cols = ("Pas", "Début", "Niveau", "Maintien", "Fondu", "Courbe")
        self.raw = ttk.Treeview(holder, columns=cols, show="headings", height=5, selectmode="browse",
                                style="Pattern.Treeview")
        for name, width in zip(cols, (45, 96, 72, 92, 92, 104)):
            self.raw.heading(name, text=name)
            self.raw.column(name, width=width, minwidth=38, anchor="center")
        scroll = ttk.Scrollbar(holder, command=self.raw.yview)
        scroll.pack(side="right", fill="y")
        self.raw.configure(yscrollcommand=scroll.set)
        self.raw.pack(fill="both", expand=True)
        self.raw.bind("<<TreeviewSelect>>", self.select)
        for key, op in (("Control-Up", "up"), ("Control-Down", "down"), ("Control-d", "copy")):
            self.raw.bind(f"<{key}>", lambda _, action=op: self.edit(action))
        self.win.bind("<Escape>", self.revert)
        values = row(parent)
        self.values = [self.field(values, name, key, width) for name, key, width in
                       (("Niveau", "level", 7), ("Maintien", "hold", 10), ("Fondu", "fade", 10))]
        self.curve = self.options(values, "curve", tuple(SHAPES), 6)
        buttons = row(parent)
        for name, op in (("Ajouter", "+"), ("Modifier", "="), ("Dupliquer", "copy"),
                         ("Retirer", "-"), ("↑", "up"), ("↓", "down")):
            item = button(buttons, name, lambda op=op: self.edit(op))
            if len(name) == 1:
                item.configure(width=2)
            else:
                self.short_buttons.append(item)
        self.help = label(row(parent), "", DIM, 12)

    def say(self, text, color=DIM):
        self.info.configure(text=text, fg=color)

    def ident(self):
        return number(self.form["id"].get(), "Numéro de motif", 1, 65535)

    def angles(self):
        return (number(self.phase.get(), "Phase en degrés", 0, 359),
                number(self.spread.get(), "Écart en degrés", 0, 359))

    def group(self):
        clock = self.form["clock"].get()
        return int(clock[4:]) if clock in CLOCKS and clock.startswith("SYNC") else None

    def multiplier(self):
        return number(self.form["speed"].get(), "Vitesse en %", 0, 1600) if self.group() else 100

    def speed_changed(self, *_):
        n = self.group()
        if self.loading or not n:
            return
        value = self.form["speed"].get()
        base = self.view.speeds[n-1] if self.view else 100
        # Si un SPEED est en vol, revenir à l'ancienne valeur est aussi une
        # saisie. Seul le prochain relevé permet de savoir si elle est à jour.
        if value == str(base) and self.tag is None and not self.sending:
            self.speeds.pop(n, None)
        else:
            self.speeds[n] = value
        self.queue_draw()
        self.controls()

    def clock_changed(self, *_):
        n = self.group()
        self.loading = True
        current = self.view.speeds[n-1] if n and self.view else 100
        self.form["speed"].set(self.speeds.get(n, current))
        self.loading = False
        if n:
            note = f"SYNC{n} partagé   ·   Vitesse lue {current} %\n0 gèle le groupe. 100 % est la vitesse nominale."
        elif self.form["clock"].get() == "TC":
            note = "TC suit le timecode. L’aperçu utilise le temps local à vitesse nominale."
        else:
            note = "FREE démarre à la programmation ou au départ de l’attribut dans une cue."
        self.clock_info.configure(text=note)
        self.controls()
        self.queue_draw()

    def id_changed(self, *_):
        self.controls()
        if self.view and not self.can_edit():
            self.say("Lire le motif choisi avant d’enregistrer.", GOLD)

    def can_edit(self):
        return bool(not self.closed and not self.desk.closing and self.ready and self.view
                    and self.tag is None and not self.sending and self.form["id"].get() == str(self.view.ident))

    def controls(self):
        if self.width_window and not self.width_window.current():
            self.width_window.close()
        active = self.can_edit()
        group = self.group()
        enable(self.number, not self.sending)
        enable(self.read_button, not self.sending and not self.width_window)
        self.layer.configure(state="readonly" if active and not self.view.steps else "disabled")
        compatible = active and (not self.view.steps or self.view.relative == self.relative)
        if self.tap_window and not self.tap_window.current():
            self.tap_window.close()
        enable(self.width_button, compatible and not self.tap_window)
        enable(self.store, compatible and not self.width_window)
        enable(self.assign, compatible and self.view.selection and not self.width_window)
        enable(self.speed, group)
        enable(self.tap_button, compatible and group and not self.width_window)
        enable(self.speed_save, active and group and not self.tap_window and not self.width_window)
        if self.sending:
            self.status.configure(text="Application…", fg=GOLD)
        elif self.tag is not None:
            self.status.configure(text="Lecture…", fg=GOLD)
        elif active:
            state = "Enregistré" if self.view.steps else "Nouveau"
            self.status.configure(text=f"{state}   ·   Sélection {self.view.selection}\n"
                                       f"Révision {self.view.revision}", fg=LIVE)
        else:
            self.status.configure(text="À relire", fg=GOLD)

    def open_widths(self):
        if self.tap_window or not self.connected() or not self.check_step():
            return
        if self.view.steps and self.view.relative != self.relative:
            self.say("Relire le motif dans le mode enregistré avant de régler les durées.", GOLD)
            return
        try:
            speed = self.multiplier()
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        if self.width_window and not self.width_window.current():
            self.width_window.close()
        if not self.width_window:
            panel = self.width_window = WidthPanel(self, speed)
            panel.refresh()
            panel.fit()
            panel.tick()
            self.controls()
        else:
            self.width_window.win.lift()

    def open_tap(self):
        if self.width_window or not self.connected() or not self.group() or not self.check_step():
            return
        if self.view.steps and self.view.relative != self.relative:
            self.say("Relire le motif dans le mode enregistré avant de mesurer sa vitesse.", GOLD)
            return
        if self.tap_window and not self.tap_window.current():
            self.tap_window.close()
        if not self.tap_window:
            self.tap_window = TapPanel(self)
            self.tap_window.tick()
            self.controls()
        else:
            self.tap_window.win.lift()
        if self.tap_window:
            self.tap_window.pad.focus_set()

    def rows(self):
        return list(self.steps)

    validate = staticmethod(validate)

    def change_layer(self, _=None):
        target = self.form["layer"].get() == "Relatif"
        self.form["layer"].set("Relatif" if self.relative else "Absolu")
        if target == self.relative or not self.can_edit() or self.view.steps or not self.check_step():
            return
        if not target and any(step.level < 0 for step in self.steps):
            self.say("Un motif absolu ne peut pas avoir de pas négatif. Modifier ces pas ou annuler le geste.", ERROR)
            return
        self.save_gesture()
        steps = self.steps
        if target and steps == DEFAULT:
            steps = self.model_steps("Sinus", True)
        self.load(steps, self.focus, target)
        if target:
            self.say("Les pas s’ajoutent à la base de chaque appareil. L’aperçu montre uniquement le décalage signé.", GOLD)
        else:
            self.say("Chaque niveau donne la valeur absolue de l’attribut.")

    @staticmethod
    def model_steps(name, relative):
        if not relative:
            return MODELS[name]
        return tuple(s._replace(level=16384 if s.level else -16384) for s in MODELS[name])

    def load(self, steps, focus=0, relative=None):
        mode = self.relative if relative is None else relative
        self.steps, _ = validate(steps, mode)
        if self.width_window:
            self.width_window.close()
        if self.tap_window:
            self.tap_window.close()
        self.relative = mode
        self.form["layer"].set("Relatif" if mode else "Absolu")
        self.raw.heading("Niveau", text="Écart" if mode else "Niveau")
        self.focus = min(max(0, focus), len(self.steps)-1)
        self.raw.delete(*self.raw.get_children())
        start = 0
        for i, step in enumerate(self.steps):
            self.raw.insert("", "end", iid=str(i), values=(
                i+1, start, step.level, step.hold, step.fade, SHAPES[step.shape] if step.fade else "Saut"))
            start += step.hold + step.fade
        self.raw.selection_set(str(self.focus))
        self.raw.focus(str(self.focus))
        self.raw.see(str(self.focus))
        self.revert()
        enable(self.undo, self.history)
        self.queue_draw()

    def fields(self):
        return tuple(self.form[key].get() for key in ("level", "hold", "fade", "curve"))

    def pending_fields(self):
        return self.fields() != tuple(map(str, self.steps[self.focus]))

    def check_step(self):
        if not self.pending_fields():
            return True
        self.say("Valider le pas avec Ajouter ou Modifier. Échap abandonne la saisie.", GOLD)
        return False

    def has_edits(self):
        initial = self.view.steps if self.view and self.view.steps else DEFAULT
        return (self.relative != bool(self.view and self.view.relative)
                or self.steps != initial or self.pending_fields())

    def select(self, _=None):
        selected = self.raw.selection()
        if selected and self.focus != int(selected[0]):
            if not self.check_step():
                self.raw.selection_set(str(self.focus))
                self.raw.focus(str(self.focus))
                self.raw.see(str(self.focus))
                return
            self.focus = int(selected[0])
            self.revert()

    def revert(self, _=None):
        for key, value in zip(("level", "hold", "fade", "curve"), self.steps[self.focus]):
            self.form[key].set(value)
        return "break"

    def save_gesture(self):
        self.history.append((self.steps, self.focus, self.phase.get(), self.spread.get(), self.lanes.get(), self.relative))

    def undo_local(self):
        if self.history and self.check_step():
            steps, focus, phase, spread, lanes, relative = self.history.pop()
            self.form["phase"].set(phase)
            self.form["spread"].set(spread)
            self.form["lanes"].set(lanes)
            self.load(steps, focus, relative)
            self.controls()
            self.say("Dernier geste local annulé.")

    def model(self, name):
        if not self.check_step():
            return
        self.save_gesture()
        if name == "Chenillard":
            self.form["phase"].set(0)
            self.form["spread"].set(90)
            self.form["lanes"].set(4)
        self.load(self.model_steps(name, self.relative))
        self.say(f"Modèle {name} préparé localement. Aucun ordre envoyé.", GOLD)

    def edit(self, op):
        if op not in ("+", "=") and not self.check_step():
            return "break"
        steps, i = self.rows(), self.focus
        try:
            if op in ("up", "down"):
                j = i+(-1 if op == "up" else 1)
                if not 0 <= j < len(steps):
                    return "break"
                steps[i], steps[j] = steps[j], steps[i]
                i = j
            elif op == "-":
                steps.pop(i)
            elif op in ("+", "=", "copy"):
                if op == "copy":
                    step = steps[i]
                else:
                    value, hold, fade, shape = self.fields()
                    step = Step(level(value, self.relative), number(hold, "Maintien", 0, U32),
                                number(fade, "Fondu", 0, U32), shape)
                if op == "=":
                    steps[i] = step
                else:
                    i += 1
                    steps.insert(i, step)
            else:
                raise ValueError("Modification inconnue.")
            validated, _ = validate(steps, self.relative)
            self.save_gesture()
            self.load(validated, i)
            self.say("Pas modifiés localement. Le dernier fondu rejoint le premier pas.", GOLD)
        except ValueError as e:
            self.say(str(e), ERROR)
        return "break"

    def geometry(self):
        w, h = self.plot.winfo_width(), self.plot.winfo_height()
        if w <= 1 or h <= 1:
            w, h = int(self.plot["width"]), int(self.plot["height"])
        return 48, 12, max(5, w-96), max(5, h-37)

    def probe_at(self, event):
        try:
            speed = self.multiplier()
            if not speed:
                self.say("À 0 %, l’aperçu reste gelé à son origine locale.", GOLD)
                return
            cycle = Cycle(self.steps, self.relative)
            left, _, width, _ = self.geometry()
            frac = max(0, min(1, (event.x-left)/width))
            self.form["probe"].set(round(frac*cycle.period*100/speed))
        except ValueError as e:
            self.say(str(e), ERROR)

    def queue_draw(self, *_):
        if not self.closed and self.drawing is None:
            self.drawing = self.win.after_idle(self.draw)

    def draw(self):
        self.drawing = None
        if self.width_window and not self.width_window.current():
            self.width_window.close()
        if self.tap_window and not self.tap_window.current():
            self.tap_window.close()
        c = self.plot
        c.delete("all")
        for legend in self.legend:
            legend.configure(text="")
        left, top, width, height = self.geometry()
        bottom = top+height
        self.dirty.configure(text="Pas à valider" if self.pending_fields() else
                             "En préparation" if self.has_edits() or self.speeds else "")
        shape = SHAPES.get(self.curve.get(), "Courbe à choisir")
        self.help.configure(text=f"{shape} vers le pas suivant. Un fondu nul donne un saut immédiat.")
        cycle = Cycle(self.steps, self.relative)
        mode = "Décalage" if self.relative else "Niveau"
        self.summary.configure(text=f"{mode}   ·   {len(self.steps)} pas\n{cycle.period} ms")
        try:
            phase, spread = self.angles()
            speed = self.multiplier()
            lanes = number(self.lanes.get(), "Rangs", 1, len(COLORS))
            probe = number(self.probe.get(), "Sonde en ms", 0, U64)
        except ValueError as e:
            self.cycle_title.configure(text="Aperçu suspendu", fg=ERROR)
            c.create_text(left, top+height/2, text=str(e), fill=ERROR, anchor="w")
            return
        if speed:
            period = cycle.period*100/speed
            fast = any((s.hold+s.fade)*100 < 25*speed for s in self.steps)
            hint = "Pas < 25 ms, risque de saut à 40 Hz" if fast else "Cliquer pour sonder"
            ms = f"{period:,.2f}".replace(",", " ").replace(".", ",")
            self.cycle_title.configure(text=f"Un tour  ·  {ms} ms  ·  {hint}",
                                       fg=GOLD if fast else DIM)
            pos = probe*speed % (cycle.period*100)
            cursor = left + width*(pos/(cycle.period*100) if pos or not probe else 1)
        else:
            period, cursor = 0, left
            self.cycle_title.configure(text="Vitesse nulle   ·   Gel à l’origine locale", fg=GOLD)
        floor, extent = (-65535, 131070) if self.relative else (0, 65535)
        for j in range(5):
            x, y = left+width*j/4, bottom-height*j/4
            c.create_line(left, y, left+width, y, fill=DIM if self.relative and j == 2 else EDGE)
            c.create_text(left-6, y, text=round(floor+extent*j/4), fill=DIM, anchor="e", font=("Helvetica", 10))
            c.create_line(x, top, x, bottom, fill=EDGE)
            if speed:
                c.create_text(x, bottom+13, text=f"{period*j/4:.6g}", fill=DIM, font=("Helvetica", 10))
        c.create_line(cursor, top, cursor, bottom, fill=INK, dash=(3, 2))
        for lane in reversed(range(lanes)):
            angle = (phase + lane*spread) % 360
            value = cycle.sample(probe, angle, speed)
            color = COLORS[lane]
            path = cycle.path(angle) if speed else ((0, value), (1, value))
            coords = [(left+x*width, bottom-height*(y-floor)/extent) for x, y in path]
            c.create_line(*coords, fill=color, width=2 if lane == 0 else 1, tags=("trace", f"rank{lane}"))
            y = bottom-height*(value-floor)/extent
            c.create_oval(cursor-3, y-3, cursor+3, y+3, fill=color, outline=FIELD)
            rendered = f"{value:+d}" if self.relative else str(value)
            self.legend[lane].configure(text=f"R{lane+1}  {angle}° · {rendered}  ")

    def draft(self):
        return self.relative, self.steps, self.fields() if self.pending_fields() else None

    def read(self):
        if self.width_window or self.sending or self.closed:
            return
        try:
            ident = self.ident()
        except ValueError as e:
            self.say(str(e), ERROR)
            return
        keep = False
        if self.has_edits():
            keep = messagebox.askyesnocancel(
                "Pas en préparation", f"Conserver les pas locaux pendant la lecture du motif {ident} ?\n"
                "Non les remplace par la définition enregistrée.", parent=self.win, default="cancel")
            if keep is None:
                return
        self.form["id"].set(ident)
        self.request(ident, keep=keep)

    def request(self, ident, keep=False, notice=""):
        self.stop_timer()
        self.target = ident
        self.query_process = self.desk.proc
        self.tag = next(TAGS) & U32
        self.keep, self.before, self.after_notice = keep, self.draft(), notice
        self.wait()
        self.desk.dispatch(f"PATTERNVIEW {ident} {self.tag}")

    def wait(self):
        self.ready = False
        self.controls()
        self.timer = self.win.after(4000, self.expire)

    def stop_timer(self):
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None

    def expire(self):
        self.timer = self.tag = self.sending = None
        self.ready = False
        self.controls()
        self.say("Réponse manquante. Relire le motif avant de poursuivre.", ERROR)

    def display(self, view):
        same = self.view and self.view.ident == view.ident
        keep = self.keep or self.draft() != self.before
        self.view, self.process, self.ready = view, self.desk.proc, True
        if not keep:
            self.history.clear()
            self.load(view.steps or DEFAULT, self.focus if same else 0, view.relative)
        self.speeds = {n: v for n, v in self.speeds.items() if v != str(view.speeds[n-1])}
        self.clock_changed()
        if view.steps and self.relative != view.relative:
            self.say("Le type enregistré et celui du brouillon sont différents. Choisir un numéro libre ou relire sans conserver.", ERROR)
        elif keep and self.has_edits():
            self.say("Lecture actualisée. Les pas saisis localement sont conservés.", GOLD)
        elif self.after_notice:
            self.say(self.after_notice, LIVE)
        elif view.steps:
            self.say(f"Motif {view.ident} chargé. Chaque durée de fondu mène au pas suivant.")
        else:
            self.say(f"Motif {view.ident}   ·   motif absent du spectacle. Un exemple local est proposé.", GOLD)

    def intent(self):
        return self.draft(), tuple(self.form[key].get() for key in ("id", "phase", "spread", "clock", "speed", "attr"))

    def revoke_review(self, *_):
        # Tk processes callbacks inside a native dialog. Returning to the
        # original values cannot reinstate consent to the earlier proposal.
        self.review_epoch += 1

    def confirm(self, question):
        if self.confirming or not self.can_edit():
            return False
        before, view, epoch = self.intent(), self.view, self.review_epoch
        self.confirming = True
        try:
            confirmed = messagebox.askyesno("Modifier le spectacle", question, parent=self.win,
                                            default="no", icon="warning")
            if not confirmed or self.closed or self.desk.closing or not self.win.winfo_exists():
                return False
        except tk.TclError:
            # The desk may have detached while the dialog was open.
            return False
        finally:
            self.confirming = False
        if (not self.can_edit() or self.view is not view or self.review_epoch != epoch
                or self.intent() != before):
            self.say("Confirmation périmée. Le motif ou le contexte a changé. Vérifier avant de reprendre.", GOLD)
            return False
        return True

    def apply(self, assign):
        if self.width_window or not self.connected():
            return
        if not self.check_step():
            return
        try:
            ident = self.ident()
            if self.view.steps and self.relative != self.view.relative:
                raise ValueError("Le type du motif enregistré est fixe. Choisir un numéro libre.")
            steps, _ = validate(self.steps, self.relative)
            suffix = " REL" if self.relative else ""
            command = f"PATTERN {ident}{suffix} " + " ".join(step.token() for step in steps)
            warnings = []
            if self.view.steps and steps != self.view.steps:
                warnings.append(f"Modifier le motif {ident} peut changer immédiatement les lectures "
                                "qui l’utilisent, même en pause ou en aveugle.")
            if assign:
                phase, spread = self.angles()
                attr, clock = self.attr.get(), self.form["clock"].get()
                if attr not in ATTRIBUTES or clock not in CLOCKS:
                    raise ValueError("Choisir un attribut et une horloge de la liste.")
                if not self.view.selection:
                    raise ValueError("Sélectionner des projecteurs dans le programmeur.")
                if attr in ("PAN", "TILT"):
                    warnings.append(f"Affectation de {attr} seul sur {self.view.selection} ID avec {clock}, "
                                    f"phase {phase}°, écart {spread}° par rang. En direct, l’édition dissocie "
                                    "une éventuelle paire FREE. L’annuler peut recaler les deux axes.")
                if self.group() in self.speeds:
                    warnings.append("La vitesse en préparation restera locale. Le moteur garde sa vitesse actuelle.")
                command = f"BATCH {command} ; CYCLE {attr} {ident} {phase} {spread} {clock}{suffix}"
            if warnings and not self.confirm(" ".join(warnings) + " Continuer ?"):
                return
            self.submit(command)
        except ValueError as e:
            self.say(str(e), ERROR)

    def apply_speed(self):
        if self.width_window or self.tap_window or not self.connected() or not self.group():
            return
        try:
            group, speed = self.group(), self.multiplier()
            if self.confirm(f"Appliquer {speed} % à tous les cycles de SYNC{group} ? "
                            "Une vitesse nulle gèle les cycles en cours."):
                self.submit(f"SPEED {group} {speed}")
        except ValueError as e:
            self.say(str(e), ERROR)

    def connected(self):
        if self.confirming or not self.can_edit():
            return False
        if self.process is None or self.desk.proc is not self.process or self.process.poll() is not None:
            self.ready = False
            self.controls()
            self.say("Liaison modifiée. Relire le motif avant de poursuivre.", ERROR)
            return False
        return True

    def submit(self, command):
        if self.width_window or not self.connected():
            return
        self.sending = command
        self.sent_draft = self.draft()
        self.wait()
        self.desk.dispatch(f"PATTERNEDIT {self.view.revision} {command}")

    def receive(self, msg):
        if self.closed or self.desk.closing:
            return False
        parts = msg.split()
        if len(parts) < 2:
            return False
        state, verb = parts[:2]
        if state == "OK" and (verb == "RELEASE" or parts[1:3] == ["STOP", "ALL"]):
            self.revoke_review()
        if verb == "PATTERNVIEW":
            if self.tag is None or parts[2:3] != [f"#{self.tag}"]:
                return False
            self.stop_timer()
            self.tag = None
            try:
                if state != "OK":
                    raise ValueError(" ".join(parts[3:]) or "Relevé refusé.")
                if self.query_process is not self.desk.proc:
                    raise ValueError("Liaison modifiée. Relire le motif.")
                if self.ident() != self.target:
                    raise ValueError("Numéro modifié entre-temps. Relire le motif choisi.")
                view = parse_view(parts[3:], self.target)
                if self.view and self.process is self.desk.proc and view.revision < self.view.revision:
                    raise ValueError("Révision antérieure au dernier relevé.")
                self.display(view)
            except ValueError as e:
                self.ready = False
                self.controls()
                self.say(f"Lecture refusée. {e}", ERROR)
            return True
        if self.sending:
            if self.process is not self.desk.proc:
                self.stop_timer()
                self.sending = None
                self.ready = False
                self.controls()
                self.say("Liaison modifiée, résultat de l’ordre à vérifier. Relire le motif.", ERROR)
                return False
            ack = "OK " + self.sending
            if self.sending.startswith("BATCH "):
                ack += f" revision={self.view.revision+1}"
            if msg == ack:
                self.stop_timer()
                speed = self.sending.startswith("SPEED ")
                self.sending = None
                self.request(self.view.ident, keep=speed or self.draft() != self.sent_draft,
                             notice="Vitesse du groupe appliquée." if speed else "Motif enregistré.")
            elif msg.startswith(("ERR PATTERNEDIT ", "ERR commande appliquée")):
                self.stop_timer()
                self.sending = None
                if verb == "PATTERNEDIT" and "révision" not in msg:
                    self.ready = True
                    self.say("Édition refusée. " + " ".join(parts[2:]), ERROR)
                else:
                    self.ready = False
                    self.say(" ".join(parts[2:] if verb == "PATTERNEDIT" else parts[1:])
                             + ". Relire le motif.", ERROR)
                self.controls()
            return False
        if self.ready and self.view and (edited(parts) or msg.startswith("ERR commande appliquée")):
            if self.can_edit() and not self.width_window and not self.has_edits():
                self.request(self.view.ident)
            else:
                self.ready = False
                self.controls()
                self.say("Spectacle modifié. Relire le motif pour actualiser la sélection et les vitesses.", GOLD)
        return False

    def close(self):
        if self.closed:
            return
        if not self.desk.closing and (self.has_edits() or self.speeds or self.sending):
            warning = "Un ordre est déjà parti. Fermer ne l’annule pas. " if self.sending else ""
            if not messagebox.askyesno("Fermer le cycle", warning + "Abandonner les saisies et fermer ?",
                                       parent=self.win, default="no"):
                return
        self.closed = True
        if self.width_window:
            self.width_window.close()
        if self.tap_window:
            self.tap_window.close()
        self.stop_timer()
        if self.drawing is not None:
            self.win.after_cancel(self.drawing)
        self.desk.pattern = None
        self.win.destroy()


def _decimal(value, digits=3):
    text = f"{float(value):,.{digits}f}".replace(",", " ").replace(".", ",")
    if digits:
        text = text.rstrip("0").rstrip(",")
    return text


def _distance(value):
    return "< 0,001" if 0 < value*1000 < 1 else _decimal(value)


class TapPanel:
    """Mesure locale. Le seul geste de sortie renseigne un champ du formulaire."""

    def __init__(self, owner):
        self.owner = owner
        self.view, self.process = owner.view, owner.process
        self.steps, self.relative = owner.steps, owner.relative
        self.period = validate(self.steps, self.relative)[1]
        self.group = owner.group()
        self.previous = owner.form["speed"].get()
        self.meter = tap.Meter()
        self.closed = self.pressed = self.mouse = False
        self.timer = self.releasing = self.released_at = self.shown = None
        self.win = tk.Toplevel(owner.win, bg=BG, padx=14, pady=12)
        self.win.title(f"GrandFA   /   Tempo par frappes   ·   SYNC{self.group}")
        self.win.geometry("574x532")
        self.win.minsize(556, 514)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        head = row(self.win)
        label(head, f"SYNC{self.group}   ·   Tempo par frappes", LIVE, 16)
        self.restart = button(head, "Recommencer", self.reset, "right")
        mode = "relatif" if self.relative else "absolu"
        origin = "brouillon local" if owner.has_edits() or not self.view.steps else "motif enregistré"
        self.source = label(row(self.win), f"Motif {self.view.ident} {mode}   ·   "
                            f"{_decimal(self.period, 0)} ms   ·   {origin}", INK, 12)
        self.pad = tk.Label(self.win, text="FRAPPER", fg=LIVE, bg=FIELD,
                            font=("Helvetica", 18, "bold"), takefocus=True, cursor="hand2",
                            highlightthickness=2, highlightcolor=LIVE, highlightbackground=EDGE)
        self.pad.pack(fill="x", ipady=11, pady=(6, 2))
        self.pad.bind("<ButtonPress-1>", self.mouse_down)
        self.pad.bind("<ButtonRelease-1>", self.mouse_up)
        self.pad.bind("<KeyPress-space>", self.key_down)
        self.pad.bind("<KeyRelease-space>", self.key_up)
        self.pad.bind("<FocusOut>", self.blur)
        label(row(self.win), "Un clic ou un appui sur Espace par temps, dans la zone ci-dessus.", size=12)

        stats = row(self.win)
        self.tempo = label(stats, color=INK, size=18)
        self.count = label(stats, side="right")
        self.spread = label(row(self.win), size=12)
        choices = row(self.win)
        label(choices, "Un tour en")
        self.division = tk.StringVar(self.win, tap.DEFAULT)
        self.beats = ttk.Combobox(choices, values=tuple(tap.DIVISIONS), textvariable=self.division,
                                  state="readonly", width=15)
        self.beats.pack(side="left", padx=(4, 8))
        self.goal = label(choices, color=INK, size=12, side="right")

        box = tk.Frame(self.win, bg=PANEL, padx=10, pady=6)
        box.pack(fill="x", pady=(5, 3))
        self.exact = label(row(box), color=INK, size=12, wraplength=488, justify="left", height=2)
        self.offer = label(row(box), color=LIVE, size=15)
        self.drift = label(row(box), size=12)
        self.hint = tk.Label(self.win, bg=BG, fg=DIM, font=("Helvetica", 12, "bold"),
                             wraplength=500, justify="left", anchor="w", height=2)
        self.hint.pack(fill="x", expand=True, pady=2)
        buttons = row(self.win)
        self.cancel = button(buttons, "Annuler", self.close)
        self.copy = button(buttons, f"Reporter dans SYNC{self.group}", self.report, "right")
        watch_write(self.win, self.division, self.refresh)

    def current(self):
        p = self.owner
        return (not self.closed and p.tap_window is self and p.can_edit() and p.view is self.view
                and p.process is self.process and p.desk.proc is self.process and self.process.poll() is None
                and p.group() == self.group and p.steps == self.steps and p.relative == self.relative
                and p.form["layer"].get() == ("Relatif" if self.relative else "Absolu")
                and p.form["speed"].get() == self.previous and not p.pending_fields())

    def tick(self):
        self.timer = None
        self.refresh()
        if not self.closed:
            self.timer = self.win.after(200, self.tick)

    def reset(self):
        self.meter.reset()
        self.refresh()
        if not self.closed:
            self.pad.focus_set()

    def hit(self):
        now = time.monotonic_ns()
        try:
            self.meter.strike(now)
        except ValueError as exc:
            self.refresh()
            self.hint.configure(text=str(exc), fg=ERROR)
            return
        self.refresh()

    def _color(self):
        active = self.mouse or self.pressed
        self.pad.configure(bg=LIVE if active else FIELD, fg=BG if active else LIVE)

    def mouse_down(self, _=None):
        self.pad.focus_set()
        if not self.mouse and not self.pressed:
            self.mouse = True
            self._color()
            self.hit()
        return "break"

    def mouse_up(self, _=None):
        self.mouse = False
        self._color()
        return "break"

    def key_down(self, _=None):
        # Some Tk backends deliver an auto-repeat as release + press.
        # A new press just after a release belongs to the held key.
        if self.releasing is not None:
            self.win.after_cancel(self.releasing)
            self.releasing = None
            # The event loop may have been busy past the release timer.
            if time.monotonic_ns() - self.released_at >= 35*tap.NS_PER_MS:
                self.pressed = False
            self.released_at = None
        if not self.pressed and not self.mouse:
            self.pressed = True
            self._color()
            self.hit()
        return "break"

    def key_up(self, _=None):
        if self.pressed and self.releasing is None:
            self.released_at = time.monotonic_ns()
            self.releasing = self.win.after(35, self._released)
        return "break"

    def _released(self):
        self.releasing = self.released_at = None
        self.pressed = False
        self._color()

    def blur(self, _=None):
        if self.closed:
            return
        if self.releasing is not None:
            self.win.after_cancel(self.releasing)
        self.mouse = False
        self._released()

    def close(self, _=None):
        if not self.closed:
            self.closed = True
            for task in (self.timer, self.releasing):
                if task is not None:
                    self.win.after_cancel(task)
            self.timer = self.releasing = None
            if self.owner.tap_window is self:
                self.owner.tap_window = None
            self.win.destroy()
            if not self.owner.closed:
                self.owner.controls()
        return "break"


    def refresh(self, *_):
        if self.closed:
            return None
        if not self.current():
            self.close()
            return None
        now = time.monotonic_ns()
        try:
            estimate = self.meter.measure(self.period, self.division.get(), now)
        except ValueError as exc:
            self.shown = None
            self.paint(None, "")
            self.hint.configure(text=str(exc), fg=ERROR)
            return None
        countdown = ""
        if self.meter.last is not None and self.meter.count >= tap.MIN_TAPS:
            remaining = (tap.MAX_AGE - (now-self.meter.last) + 999_999_999) // 1_000_000_000
            countdown = f"   ·   encore {remaining} s"
        key = estimate, self.meter.count, self.meter.notice, countdown
        if key != self.shown:
            self.shown = key
            self.paint(estimate, countdown)
        return estimate

    def paint(self, estimate, countdown):
        n = self.meter.count
        self.count.configure(text=f"{n} frappe{'s' if n != 1 else ''}{countdown}")
        enable(self.copy, estimate and estimate.ready)
        if estimate is None:
            self.tempo.configure(text="— BPM")
            self.goal.configure(text="")
            self.spread.configure(text="Mesure sur les huit derniers intervalles au maximum.", fg=DIM)
            self.exact.configure(text="Vitesse exacte   —")
            self.offer.configure(text="Réglage entier   —")
            self.drift.configure(text="Dérive d’arrondi   —", fg=DIM)
            self.hint.configure(text="Frapper au moins quatre fois, de 30 à 300 BPM. "
                                "Aucune modification du spectacle.", fg=DIM)
        else:
            self.tempo.configure(text=f"{_decimal(estimate.bpm, 2)} BPM")
            state = "Stable" if estimate.stable else "Instable" if n >= tap.MIN_TAPS else "En cours"
            self.spread.configure(text=f"{state}   ·   écart maximal à la moyenne  "
                                  f"{_distance(estimate.deviation_ms)} ms  ({_decimal(estimate.deviation, 2)} %)",
                                  fg=LIVE if estimate.stable else GOLD)
            self.goal.configure(text=f"Objectif   {_decimal(estimate.target_ms)} ms")
            exact = estimate.exact
            number = _decimal(exact, 6)
            if exact.denominator != 1:
                number = f"{exact} %   ≈   {number}"
            self.exact.configure(text=f"Vitesse exacte   {number} %")
            if estimate.speed is None:
                self.offer.configure(text="Hors plage de 1 à 1 600 %", fg=ERROR)
                self.drift.configure(text="Dérive d’arrondi   —", fg=DIM)
            else:
                self.offer.configure(text=f"Réglage   {estimate.speed} %   ·   "
                                     f"{_decimal(estimate.effective_ms)} ms par tour",
                                     fg=LIVE if estimate.ready else GOLD)
                drift = estimate.drift_ms
                if drift:
                    lead = "Retard" if drift > 0 else "Avance"
                    delta = abs(drift)
                    self.drift.configure(text=f"{lead}   {_distance(delta)} ms par tour   ·   "
                                         f"{_distance(16*delta)} ms en 16 tours", fg=GOLD)
                else:
                    self.drift.configure(text="Aucune dérive d’arrondi", fg=DIM)
            if n < tap.MIN_TAPS:
                self.hint.configure(text="Continuer jusqu’à quatre frappes régulières.", fg=GOLD)
            elif not estimate.stable:
                self.hint.configure(text="Continuer ou recommencer. L’écart maximal doit rester "
                                    "inférieur ou égal à 10 %.", fg=GOLD)
            elif estimate.speed is None:
                advice = "moins" if exact < 1 else "plus"
                self.hint.configure(text=f"Choisir {advice} de temps par tour ou adapter le motif. "
                                    "Le réglage 0 % est réservé au gel.", fg=ERROR)
            else:
                self.hint.configure(text=f"Seule la saisie de SYNC{self.group} sera remplacée. "
                                    "Confirmer ensuite avec « Appliquer la vitesse » pour agir sur le groupe.",
                                    fg=INK)
        notice = {
            "FAST": "Trop rapide, au-delà de 300 BPM. Nouvelle série à partir de cette frappe.",
            "SLOW": "Plus de deux secondes entre deux frappes. Nouvelle série à partir de cette frappe.",
            "BOUNCE": "Double frappe ignorée. La mesure précédente reste inchangée.",
            "EXPIRED": "Mesure expirée après dix secondes. Frapper pour recommencer.",
        }.get(self.meter.notice)
        if notice:
            self.hint.configure(text=notice, fg=GOLD)

    def report(self):
        estimate = self.refresh()
        if not estimate or not estimate.ready:
            return
        self.close()
        self.owner.form["speed"].set(estimate.speed)
        self.owner.say(f"SYNC{self.group}   ·   {estimate.speed} % préparé localement. "
                       "Vérifier puis confirmer avec « Appliquer la vitesse ».", GOLD)


def _ratio(text, digits, low, high, error):
    # Exclure notamment signes, exposants et séparateurs de milliers.
    if not re.fullmatch(rf"[0-9]{{1,3}}(?:[.,][0-9]{{1,{digits}}})?", text):
        raise ValueError(error)
    value = Fraction(text.replace(",", "."))
    if not low <= value <= high:
        raise ValueError(error)
    return value


def tempo_period(bpm, division):
    """Durée nominale exacte en ms. Un seul arrondi lors du choix du tour."""
    if division not in tap.DIVISIONS:
        raise ValueError("Choisir le nombre de temps par tour.")
    tempo = _ratio(bpm, 3, 30, 300, "Tempo de 30 à 300 BPM, trois décimales au plus.")
    return 60_000 * tap.DIVISIONS[division] / tempo


def percent_width(percent, period):
    ratio = _ratio(percent, 2, Fraction(1, 100), Fraction(9999, 100),
                   "Largeur de 0,01 à 99,99 %, deux décimales au plus.")
    return tap.rounded(period * ratio / 100)


def resize_steps(steps, period, *, relative=False, equal=False, fixed=None):
    """Un tour entier sans créer ni retirer un segment. fixed = (index base 0, ms)."""
    steps, _ = validate(steps, relative)
    if any(type(v) is not int for step in steps for v in step[:3]):
        raise ValueError("Niveaux et durées entiers requis.")
    minimum = [int(s.hold > 0) + int(s.fade > 0) for s in steps]
    floor = sum(minimum)
    if type(period) is not int or not floor <= period <= U32:
        raise ValueError(f"Tour de {floor} à 4 294 967 295 ms pour préserver les segments actifs.")
    weights = [1 if equal else s.hold + s.fade for s in steps]
    widths = [0] * len(steps)
    available = period
    pending = list(range(len(steps)))
    if fixed is not None:
        index, span = fixed
        if equal or type(index) is not int or index not in pending:
            raise ValueError("Choisir un seul pas à fixer.")
        maximum = period - floor + minimum[index]
        if type(span) is not int or not minimum[index] <= span <= maximum:
            raise ValueError(f"Pas {index+1} de {minimum[index]} à {maximum} ms pour ce tour.")
        pending.remove(index)
        widths[index] = span
        available -= span

    # Figer d’abord les pas en dessous de leur minimum, puis recalculer
    # les parts restantes. Tout calcul porte sur des entiers exacts.
    while pending:
        weight_sum = sum(weights[i] for i in pending)
        small = [i for i in pending if available * weights[i] < minimum[i] * weight_sum]
        if not small:
            remainders = []
            for i in pending:
                widths[i], rest = divmod(available * weights[i], weight_sum)
                remainders.append((-rest, i))
            for _, i in sorted(remainders)[:period-sum(widths)]:
                widths[i] += 1
            break
        for i in small:
            pending.remove(i)
            widths[i] = minimum[i]
            available -= widths[i]

    result = []
    for step, width in zip(steps, widths):
        hold = nearest(width * step.hold, step.hold + step.fade)
        if step.hold and step.fade:
            hold = min(width-1, max(1, hold))
        result.append(step._replace(hold=hold, fade=width-hold))
    return tuple(result)


class WidthPanel:
    """Projection du brouillon en mémoire, sans commande moteur ni vitesse partagée."""
    UNIT = ("Millisecondes", "Tempo en BPM")
    MODE = ("Proportions actuelles", "Pas égaux", "Fixer un pas en ms", "Fixer un pas en %")

    def __init__(self, owner, speed):
        self.owner, self.speed = owner, speed
        self.view, self.process, self.source = owner.view, owner.process, owner.intent()
        self.relative, self.steps = owner.relative, owner.steps
        self.period = validate(self.steps, self.relative)[1]
        self.index = owner.focus
        self.clock = owner.form["clock"].get()
        self.closed = self.confirming = False
        self.version = 0
        self.timer = self.proposal = None
        self.win = tk.Toplevel(owner.win, bg=BG, padx=12, pady=10)
        self.win.title("GrandFA   /   Durée et largeurs du cycle")
        self.win.geometry("950x586")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        step = self.steps[self.index]
        self.form = {key: tk.StringVar(self.win, value) for key, value in {
            "unit": self.UNIT[0], "ms": str(self.period), "bpm": "120", "beats": tap.DEFAULT,
            "mode": self.MODE[0], "width": str(step.hold+step.fade), "percent": "25",
        }.items()}
        top = row(self.win)
        label(top, "DURÉE ET LARGEURS", LIVE, 16)
        layer = "relatif" if self.relative else "absolu"
        label(top, f"Motif {self.view.ident} {layer}   ·   {len(self.steps)} pas", INK)
        label(top, f"Révision {self.view.revision}", side="right", size=12)
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=(6, 4))
        left = tk.Frame(body, bg=PANEL, padx=10, pady=8)
        left.pack(side="left", fill="y", padx=(0, 8))
        right = tk.Frame(body, bg=PANEL, padx=10, pady=8)
        right.pack(fill="both", expand=True)
        self.inputs(left)
        self.preview(right)
        self.note = tk.Label(self.win, fg=GOLD, bg=BG, font=("Helvetica", 12, "bold"),
                             justify="left", anchor="w", wraplength=870, height=2)
        self.note.pack(fill="x")
        bar = row(self.win)
        self.cancel = button(bar, "Annuler", self.close)
        label(bar, "Aucun envoi au moteur", DIM, 12)
        self.commit = button(bar, "Reporter dans le brouillon…", self.report, "right")
        for variable in self.form.values():
            watch_write(self.win, variable, self.refresh)
        self.win.bind("<Configure>", self.fit, add="+")

    def fit(self, event=None):
        if self.closed or (event and event.widget is not self.win and getattr(event.widget, "master", None) is not self.win):
            return
        if not event:
            self.win.update_idletasks()
        if not self.closed:
            fit_content(self.win, 900, 542)

    def inputs(self, parent):
        def choice(key, options):
            box = ttk.Combobox(parent, state="readonly", values=options, textvariable=self.form[key], width=20)
            box.pack(fill="x", pady=3)
            return box

        label(row(parent), "TOUR À 100 %", LIVE)
        choice("unit", self.UNIT)
        line = row(parent)
        self.total = ttk.Entry(line, width=12)
        self.total.pack(side="left", fill="x", expand=True, ipady=2)
        self.unit = label(line, color=INK, side="right")
        self.beats = choice("beats", tuple(tap.DIVISIONS))
        self.drift = label(row(parent), size=12, wraplength=254, height=2, justify="left")
        label(row(parent), "LARGEURS DES PAS", LIVE)
        choice("mode", self.MODE)
        line = row(parent)
        self.target = label(line, color=INK)
        self.width = ttk.Entry(line, width=11)
        self.width.pack(side="left", fill="x", expand=True, ipady=2)
        self.suffix = label(line, color=INK, side="right")
        self.help = label(row(parent), size=12, wraplength=254, height=3, justify="left")
        label(row(parent), "HORLOGE DE L’APERÇU", LIVE)
        self.effective = label(row(parent), size=12, wraplength=254, height=3, justify="left")
        self.total.focus_set()

    def preview(self, parent):
        line = row(parent)
        label(line, "TOUR À PHASE NULLE", INK, 12)
        label(line, "Après", LIVE, 12, "right")
        label(line, "Avant", GOLD, 12, "right")
        self.chart = tk.Canvas(parent, bg=FIELD, highlightthickness=0, width=510, height=105)
        self.chart.pack(fill="both", expand=True, pady=(2, 5))
        self.chart.bind("<Configure>", self.draw)
        self.impact = label(row(parent), color=INK, size=13)
        table = tk.Frame(parent, bg=PANEL)
        table.pack(fill="both", expand=True, pady=3)
        columns = ("Pas", "Avant ms", "Après ms", "Maintien", "Fondu", "Part %")
        self.table = ttk.Treeview(table, selectmode="browse", columns=columns,
                                  style="Pattern.Treeview", show="headings", height=6)
        for name, width in zip(columns, (43, 98, 98, 98, 98, 75)):
            self.table.heading(name, text=name)
            self.table.column(name, anchor="center", minwidth=32, width=width)
        scroll = ttk.Scrollbar(table, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        for i in range(len(self.steps)):
            self.table.insert("", "end", iid=str(i))
        self.table.selection_set(str(self.index))
        self.table.focus(str(self.index))
        self.table.see(str(self.index))
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.detail = label(row(parent), size=12, wraplength=510, height=2, justify="left")

    def current(self):
        p = self.owner
        return (not self.closed and p.width_window is self and p.can_edit() and p.view is self.view
                and p.process is self.process and p.desk.proc is self.process and self.process.poll() is None
                and p.intent() == self.source and not p.pending_fields()
                and p.form["layer"].get() == ("Relatif" if self.relative else "Absolu"))

    def tick(self):
        self.timer = None
        if self.current():
            self.timer = self.win.after(250, self.tick)
        elif not self.closed:
            self.close()
            if self.owner.ready:
                self.owner.say("Contexte modifié. Vérifier le motif avant de régler les durées.", GOLD)

    def close(self, _=None):
        if not self.closed:
            self.closed = True
            if self.timer is not None:
                self.win.after_cancel(self.timer)
                self.timer = None
            self.win.destroy()
            p = self.owner
            if p.width_window is self:
                p.width_window = None
                if not p.closed:
                    if p.process is self.process and (p.desk.proc is not self.process or self.process.poll() is not None):
                        p.ready = False
                        p.say("Liaison modifiée. Relire le motif avant de poursuivre.", ERROR)
                    p.controls()
        return "break"

    def select(self, _=None):
        if self.closed:
            return
        selected = self.table.selection()
        if not selected:
            self.table.selection_set(str(self.index))
        elif int(selected[0]) != self.index:
            self.index = int(selected[0])
            self.refresh()

    def calculate(self):
        fields = {key: var.get() for key, var in self.form.items()}
        if fields["unit"] == self.UNIT[1]:
            wanted = tempo_period(fields["bpm"], fields["beats"])
        elif fields["unit"] == self.UNIT[0]:
            wanted = number(fields["ms"], "Tour en ms", 2, U32)
        else:
            raise ValueError("Choisir une unité de durée.")
        period = tap.rounded(wanted)
        mode = fields["mode"]
        if mode not in self.MODE:
            raise ValueError("Choisir une répartition de largeurs.")
        fixed = None
        if mode == self.MODE[2]:
            fixed = self.index, number(fields["width"], "Largeur en ms", 1, U32)
        elif mode == self.MODE[3]:
            fixed = self.index, percent_width(fields["percent"], period)
        result = resize_steps(self.steps, period, relative=self.relative, equal=mode == self.MODE[1], fixed=fixed)
        return result, period, period - wanted

    def refresh(self, *_):
        if not self.current():
            self.close()
            return
        self.version += 1
        tempo = self.form["unit"].get() == self.UNIT[1]
        mode = self.form["mode"].get()
        percent = mode == self.MODE[3]
        fixed = mode in self.MODE[2:]
        self.unit.configure(text=" BPM" if tempo else " ms")
        self.total.configure(textvariable=self.form["bpm" if tempo else "ms"])
        self.beats.configure(state="readonly" if tempo else "disabled")
        self.target.configure(text=f"Pas {self.index+1}")
        self.width.configure(textvariable=self.form["percent" if percent else "width"])
        enable(self.width, fixed)
        self.suffix.configure(text=" %" if percent else " ms")
        self.help.configure(text="Sélectionner la ligne à fixer. Le reste du tour se répartit au prorata."
                            if fixed else "Sélectionner une ligne pour la suivre. Chaque segment actif garde au moins 1 ms.")
        self.proposal = None
        self.drift.configure(text="")
        self.effective.configure(text=self.clock)
        self.impact.configure(text="Durées en ms   ·   proposition indisponible", fg=GOLD)
        self.note.configure(text="", fg=DIM)
        try:
            self.proposal, period, drift = self.calculate()
        except ValueError as exc:
            self.note.configure(text=str(exc), fg=ERROR)
        else:
            changes = sum(a != b for a, b in zip(self.steps, self.proposal))
            self.impact.configure(text=f"{_decimal(self.period, 0)}  →  {_decimal(period, 0)} ms   ·   "
                                  f"{changes} pas modifié{'s' if changes != 1 else ''}", fg=INK)
            rounding = "Retard" if drift > 0 else "Avance"
            self.drift.configure(text=(f"{rounding} de {_distance(abs(drift))} ms par tour à 100 %"
                                       if drift else "Durée exacte à 100 %"), fg=GOLD if drift else DIM)
            speed = self.speed
            text = f"{self.clock}   ·   {speed} %"
            if self.owner.group() in self.owner.speeds:
                text += " en préparation"
            text += f"\n{_decimal(Fraction(period*100, speed))} ms par tour" if speed else "\nAperçu gelé"
            self.effective.configure(text=text)
            notes = []
            if not changes:
                notes.append("Durées identiques au brouillon.")
            if any((s.hold+s.fade)*100 < 25*speed for s in self.proposal):
                notes.append("Pas inférieur à 25 ms à la vitesse choisie, risque de saut à 40 Hz.")
            if self.view.steps:
                notes.append("L’enregistrement ultérieur peut modifier des lectures en cours, même en aveugle.")
            self.note.configure(text=" ".join(notes) or "Les niveaux, les courbes et les transitions instantanées sont conservés.",
                                fg=GOLD if notes else DIM)
        self.rows()
        self.draw()
        enable(self.commit, not self.confirming and self.proposal and self.proposal != self.steps)

    def rows(self):
        period = sum(s.hold+s.fade for s in self.proposal or ())
        for i, old in enumerate(self.steps):
            after = ("—",)*4
            if self.proposal:
                new = self.proposal[i]
                span = new.hold + new.fade
                part = nearest(10_000 * span, period)
                share = "< 0,01" if not part else "> 99,99" if part == 10_000 else _decimal(part/100, 2)
                after = (span, new.hold, new.fade, share)
            self.table.item(str(i), values=(i+1, old.hold+old.fade, *after))
        s = self.steps[self.index]
        ratio = ""
        if self.proposal:
            new = self.proposal[self.index]
            if s.hold * new.fade != s.fade * new.hold:
                ratio = "   ·   proportion arrondie"
        self.detail.configure(text=f"Pas {self.index+1}   ·   {'Écart' if self.relative else 'Niveau'} {s.level}   ·   {s.shape}{ratio}\n"
                              f"Avant   ·   maintien {s.hold} ms   ·   fondu {s.fade} ms")

    def draw(self, _=None):
        c = self.chart
        c.delete("all")
        w, h = max(2, c.winfo_width()-8), max(2, c.winfo_height()-10)
        floor, extent = (-65535, 131070) if self.relative else (0, 65535)
        if self.proposal:
            spans = [s.hold+s.fade for s in self.proposal]
            start = sum(spans[:self.index])
            scale = w/sum(spans)
            c.create_rectangle(4+scale*start, 0, 4+scale*(start+spans[self.index]), h+10,
                               fill=EDGE, outline="", tags="selected")
        for i in range(1, 4):
            x = 4+w*i/4
            c.create_line(x, 0, x, h+10, fill=DIM, dash=(1, 5))
        if self.relative:
            c.create_line(0, 5+h/2, w+8, 5+h/2, fill=DIM)
        for name, steps, color, thickness in (("before", self.steps, GOLD, 3), ("after", self.proposal, LIVE, 2)):
            if steps:
                points = [(4+x*w, 5+h*(1-(level-floor)/extent))
                          for x, level in Cycle(steps, self.relative).path(0, 256)]
                c.create_line(*points, fill=color, width=thickness, tags=name)

    def report(self):
        if self.confirming or not self.current() or not self.proposal or self.proposal == self.steps:
            return
        if self.table.selection() != (str(self.index),):
            self.select()
            return
        before, version = self.proposal, self.version
        start = time.monotonic_ns()
        period = sum(s.hold+s.fade for s in before)
        count = sum(a != b for a, b in zip(self.steps, before))
        question = (f"Motif {self.view.ident}   ·   révision {self.view.revision}\n"
                    f"{self.period} → {period} ms à 100 %   ·   {count} pas modifié{'s' if count != 1 else ''}.\n\n"
                    "Reporter ces durées dans le brouillon local ? Ce geste est annulable et ne transmet aucun ordre.")
        self.confirming = True
        enable(self.commit, False)
        try:
            accepted = messagebox.askyesno("Durées du cycle", question, default="no", parent=self.win)
        except tk.TclError:
            if not self.closed:
                raise
            return
        finally:
            self.confirming = False
        if not self.current():
            self.close()
            return
        if (not accepted or self.version != version or self.proposal != before
                or self.table.selection() != (str(self.index),)
                or not 0 <= time.monotonic_ns() - start < 60_000_000_000):
            self.refresh()
            if accepted:
                self.note.configure(text="Proposition modifiée ou expirée. Vérifier puis confirmer à nouveau.", fg=GOLD)
            return
        p = self.owner
        self.close()
        p.save_gesture()
        p.load(before, self.index)
        p.say("Durées reportées dans le brouillon. « Annuler le dernier geste » les rétablit. Aucun ordre envoyé.", GOLD)
