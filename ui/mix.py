"""Priorités, masters et observation du mélange. Les commandes de niveau sont explicites."""
from collections import deque
from itertools import count
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import desk_prompt as simpledialog
    from . import surface_cue_number as cues3
    from .gridview import BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR, edited, watch_write
    from .parts import decode_label, number
    from .profiles import ATTRIBUTES
else:
    import desk_prompt as simpledialog
    import surface_cue_number as cues3
    from gridview import BG, PANEL, FIELD, EDGE, INK, DIM, LIVE, GOLD, ERROR, edited, watch_write
    from parts import decode_label, number
    from profiles import ATTRIBUTES

MAX, U64, PAGE = 65535, 2**64-1, 32
TAGS = count(1)
MODES = {
    "HTP": "À priorité égale, la plus forte intensité HTP l’emporte sur les LTP ordinaires.",
    "LTP": "Soft LTP permet au fader de mélanger avec les lectures LTP antérieures de même priorité.",
    "SWAP": "SWAP place l’intensité devant les HTP et LTP ordinaires. Les autres attributs suivent le dernier GO.",
    "SUPER": "SUPER peut supplanter le programmeur, la vidéo, SOLO et FLASH. Les masters restent actifs.",
}


class Sequence(NamedTuple):
    sid: int
    name: str
    cue: cues3.CueId | None
    mode: str
    priority: int
    soft: bool
    fader: int
    level: int
    group: int
    absolute: int | None
    relative: int | None
    order: int


class View(NamedTuple):
    fixture: int
    attr: str
    owner: str | None
    value: int | None
    adjust: int | None
    adjust_owner: str | None
    master: int
    groups: dict
    start: int
    total: int
    rows: dict
    revision: int


def level(text):
    return number(text, "Niveau", 0)


def signed(text):
    if not re.fullmatch(r"[+-]?[0-9]{1,5}", text) or abs(int(text)) > MAX:
        raise ValueError("Correction attendue entre −65 535 et +65 535.")
    return int(text)


def owner(text, adjustment=False):
    if text.startswith("SEQ:") and "+" not in text:
        number(text[4:], "Séquence")
        return text
    if adjustment:
        if text not in ("PROGRAMMER", "NONE"):
            raise ValueError("Source relative incorrecte.")
        return text
    tokens = text.split("+")
    if any(suffix not in ("REL", "VDIM") for suffix in tokens[1:]) or len(tokens) > 3:
        raise ValueError("Modificateur de source inconnu.")
    source = tokens[0]
    if source.startswith(("SEQ:", "EXEC:")):
        number(source.partition(":")[2], "Numéro de source")
    elif (source not in ("DEFAULT", "PROGRAMMER", "VIDEO", "PARK", "HIGHLIGHT", "LOWLIGHT")
          and not re.fullmatch(r"VIDEO:(?:(?:ARTNET|USB):[0-9]{1,5}|SACN:[A-F0-9]{32})", source)):
        raise ValueError("Source absolue incorrecte.")
    return text


def title(text):
    tokens = text.split("+")
    key, _, target = tokens[0].partition(":")
    labels = {"DEFAULT": "Repos", "PROGRAMMER": "Programmeur", "VIDEO": "Entrée",
              "EXEC": "Exécuteur", "SEQ": "Séquence", "NONE": "Aucune",
              "PARK": "Maintien", "HIGHLIGHT": "Repérage", "LOWLIGHT": "Niveau bas"}
    name = labels.get(key, key)
    if target:
        name += " " + target
    for suffix in tokens[1:]:
        name += " + " + ("correction" if suffix == "REL" else "DIM virtuel")
    return name


def parse_view(items, target):
    expected = set("id attr owner value adjust adjust_owner master groups start total revision".split())
    if len(items) < len(expected):
        raise ValueError("Vue de mixage tronquée.")
    data = dict(v.split("=", 1) for v in items[:10] + items[-1:])
    if data.keys() != expected:
        raise ValueError("Champs de mixage manquants ou répétés.")
    fixture = number(data["id"], "ID", 0)
    attr = data["attr"]
    start, total = number(data["start"], "Début", 0), number(data["total"], "Nombre de séquences", 0)
    if (fixture, attr, start) != target or attr not in ATTRIBUTES:
        raise ValueError("Vue de mixage pour une autre cible.")
    if len(items)-11 != min(PAGE, max(0, total-start)):
        raise ValueError("Page de séquences incomplète.")
    if fixture:
        source, value = owner(data["owner"]), level(data["value"])
        adjust, adjust_owner = signed(data["adjust"]), owner(data["adjust_owner"], True)
    else:
        if attr != "DIM" or any(data[k] != "-" for k in ("owner", "value", "adjust", "adjust_owner")):
            raise ValueError("Cible inattendue dans le relevé général.")
        source = value = adjust = adjust_owner = None
    groups = {}
    for item in data["groups"].split(","):
        key, raw = item.split(":")
        group = number(key, "Master de lecture", 1, 16)
        if group in groups:
            raise ValueError("Master de lecture répété.")
        groups[group] = level(raw)
    if len(groups) != 16:
        raise ValueError("Master de lecture manquant.")
    rows = {}
    for item in items[10:-1]:
        sid, label, cue, mode, pri, soft, fader, effective, group, absolute, relative, order = item.split("@")
        row = Sequence(
            number(sid, "Séquence"), decode_label(label), None if cue == "-" else cues3.parse_wire(cue), mode,
            number(pri, "Priorité", 0, 255), bool(number(soft, "Soft LTP", 0, 1)), level(fader),
            level(effective), number(group, "Master de lecture", 0, 16),
            None if absolute == "-" else level(absolute), None if relative == "-" else signed(relative),
            number(order, "Ordre de GO", 0, U64))
        if (row.sid in rows or row.mode not in MODES or (row.soft and row.mode != "LTP")
                or bool(row.order) != bool(row.cue)
                or ((not fixture or not row.cue) and (row.absolute is not None or row.relative is not None))):
            raise ValueError("État de séquence incohérent.")
        rows[row.sid] = row
    return View(fixture, attr, source, value, adjust, adjust_owner, level(data["master"]), groups,
                start, total, rows, number(data["revision"], "Révision", 0, U64))


def row(parent):
    frame = tk.Frame(parent, bg=parent["bg"])
    frame.pack(fill="x", pady=2)
    return frame


def label(parent, text="", color=DIM, size=13, side="left", **kw):
    widget = tk.Label(parent, text=text, fg=color, bg=parent["bg"], font=("Helvetica", size, "bold"), **kw)
    widget.pack(side=side, padx=(0, 5))
    return widget


def button(parent, text, fn, side="left"):
    widget = ttk.Button(parent, text=text, command=fn)
    widget.pack(side=side, padx=2)
    return widget


def enable(widget, active):
    widget.configure(state="normal" if active else "disabled")


def box(parent, variable, values, width):
    result = ttk.Combobox(parent, textvariable=variable, values=values, state="readonly", width=width)
    result.pack(side="left", padx=(0, 4))
    return result


def entry(parent, variable, width=6):
    item = ttk.Entry(parent, textvariable=variable, width=width)
    item.pack(side="left", ipady=2, padx=(0, 5))
    return item


class Meter:
    """Niveau proposé et repère du dernier relevé, sans envoi durant le geste."""

    def __init__(self, parent, column, text, variable, command):
        card = tk.Frame(parent, bg=PANEL, padx=10, pady=7)
        card.grid(row=0, column=column, sticky="nsew", padx=3)
        self.variable = variable
        self.actual = self.drag = None
        self.active = False
        self.head = row(card)
        self.name = label(self.head, text, LIVE)
        self.track = tk.Canvas(card, height=30, width=240, bg=FIELD, highlightthickness=1,
                               highlightbackground=EDGE, highlightcolor=GOLD, takefocus=True)
        self.track.pack(fill="x", pady=5)
        self.track.bind("<Configure>", self.draw)
        self.track.bind("<ButtonPress-1>", self.press)
        self.track.bind("<B1-Motion>", self.move)
        self.track.bind("<ButtonRelease-1>", self.drop)
        self.track.bind("<Escape>", self.cancel)
        for key, delta in (("Left", -257), ("Right", 257)):
            self.track.bind(f"<{key}>", lambda _, n=delta: self.step(n))
            self.track.bind(f"<Shift-{key}>", lambda _, n=delta: self.step(1 if n > 0 else -1))
        bottom = row(card)
        self.entry = entry(bottom, variable)
        self.percent = label(bottom, "", DIM, 12)
        self.apply = button(bottom, "Appliquer", command, "right")
        watch_write(card, variable, self.draw)

    def update(self, actual, active):
        self.actual, self.active = actual, active
        if not self.active:
            self.drag = None
        enable(self.entry, active)
        enable(self.apply, active)
        self.draw()

    def width(self):
        width = self.track.winfo_width()
        return width if width > 1 else int(self.track["width"])

    def draw(self, *_):
        canvas = self.track
        canvas.delete("all")
        if self.actual is None:
            self.percent.configure(text="—")
            return
        w, margin = self.width(), 8
        try:
            target = level(self.variable.get())
            color = (LIVE if target == self.actual else GOLD) if self.active else DIM
            x = margin + (w-2*margin)*target/MAX
            canvas.create_rectangle(margin, 11, x, 21, fill=color, outline="")
            canvas.create_rectangle(x-3, 4, x+3, 28, fill=color, outline="")
            self.percent.configure(text=f"{target/MAX:.1%}", fg=color)
        except ValueError:
            self.percent.configure(text="0–65535", fg=ERROR)
        at = margin + (w-2*margin)*self.actual/MAX
        canvas.create_line(at, 1, at, 31, fill=INK, dash=(3, 3), width=2)
        for i in range(5):
            x = margin+(w-2*margin)*i/4
            canvas.create_line(x, 23, x, 28, fill=DIM)

    def press(self, event):
        if self.active:
            self.track.focus_set()
            self.drag = self.variable.get(), self.actual
            self.move(event)

    def move(self, event):
        if self.active and self.drag is not None:
            raw = round(MAX*(event.x-8)/max(1, self.width()-16))
            self.variable.set(max(0, min(MAX, raw)))

    def drop(self, _=None):
        self.drag = None

    def cancel(self, _=None):
        if self.active and self.drag is not None:
            draft, reference = self.drag
            # Un exécuteur a pu reprendre le fader pendant le glissement.
            self.variable.set(self.actual if draft == str(reference) else draft)
        self.drag = None
        return "break"

    def step(self, delta):
        if self.active:
            try:
                value = level(self.variable.get())
            except ValueError:
                value = self.actual
            self.variable.set(max(0, min(MAX, value + delta)))
        return "break"


class Mix:
    def __init__(self, desk):
        self.desk = desk
        self.process = desk.proc
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        self.win.title("GrandFA   /   Priorités et masters")
        self.win.geometry("1160x750")
        self.win.minsize(1020, 676)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.view = self.selected = self.timer = self.tag = self.sending = None
        self.ready = self.closed = self.loading = self.following = self.confirming = False
        self.background = False
        self.contact = None
        self.moved_faders = set()
        self.level_group = 1  # groupe de la carte, même si le sélecteur Tk a déjà changé
        self.expires = self.next_poll = 0
        self.target = (0, "DIM", 0)
        self.drafts = {}
        self.ignored = deque(maxlen=16)
        self.form = {k: tk.StringVar(self.win, v) for k, v in {
            "id": "", "attr": "DIM", "mode": "HTP", "priority": "100", "fader": "65535",
            "playgroup": "0", "group": "1", "level": "65535", "master": "65535",
        }.items()}
        self.build()
        for key, control in (("mode", self.mode_button), ("soft", self.soft_button),
                             ("priority", self.priority_button), ("playgroup", self.assign_button),
                             ("fader", self.fader.apply), ("level", self.level.apply), ("master", self.master.apply)):
            control.bind("<ButtonPress-1>", lambda event, k=key: self.hold(event.widget, k))
            control.bind("<ButtonRelease-1>", self.release)
            for stroke in ("<<Invoke>>", "<space>", "<Return>", "<KP_Enter>"):
                if control.bind_class("TButton", stroke):
                    control.bind(stroke, self.activate)
        for stroke in ("<Escape>", "<Unmap>", "<Deactivate>"):
            self.win.bind(stroke, self.cancel_press, add="+")
        for field in ("mode", "priority", "playgroup", "fader", "level", "master"):
            watch_write(self.win, self.form[field], lambda *_, key=field: self.changed(key))
        self.request(self.target)
        self.schedule()

    def build(self):
        top = row(self.win)
        label(top, "PRIORITÉS ET MASTERS", LIVE, 16)
        label(top, "ID")
        self.id = entry(top, self.form["id"])
        self.id.bind("<Return>", lambda _: self.observe())
        self.attr = box(top, self.form["attr"], ATTRIBUTES, 10)
        self.observe_button = button(top, "Observer à 5 Hz", self.observe)
        self.pause_button = button(top, "Suspendre", self.pause)
        self.reset_button = button(top, "Sans sonde", self.reset)
        self.reload_button = button(top, "Actualiser", self.refresh, "right")

        inspection = tk.Frame(self.win, bg=PANEL, padx=8, pady=4)
        inspection.pack(fill="x", pady=4)
        self.source = label(inspection, "Lecture du mixage…", INK, 13, height=2, anchor="w",
                            justify="left", wraplength=760)
        self.state = label(inspection, "En attente", DIM, 12, "right")

        self.notice = tk.Label(self.win, bg=BG, fg=DIM, anchor="w", height=2, justify="left",
                               wraplength=980, font=("Helvetica", 13, "bold"))
        self.notice.pack(side="bottom", fill="x")
        footer = tk.Frame(self.win, bg=BG)
        footer.pack(side="bottom", fill="x")
        self.editor(footer)

        header = row(self.win)
        label(header, "SÉQUENCES", INK)
        self.dirty = label(header, "", GOLD, 12)
        self.next_button = button(header, "›", lambda: self.page(1), "right")
        self.next_button.configure(width=2)
        self.count = label(header, "—", INK, 12, "right")
        self.prev_button = button(header, "‹", lambda: self.page(-1), "right")
        self.prev_button.configure(width=2)
        self.discard_button = button(header, "Écarter les saisies", self.discard, "right")
        holder = tk.Frame(self.win, bg=BG)
        holder.pack(fill="both", expand=True, pady=(2, 6))
        ttk.Style(self.win).configure("Mix.Treeview", rowheight=26, font=("Helvetica", 12))
        cols = ("Séq.", "Nom", "Cue", "Mode", "Priorité", "Fader", "Effectif", "Master", "Absolu", "Relatif", "Ordre GO")
        widths = (54, 145, 58, 87, 70, 70, 74, 65, 78, 77, 88)
        self.tree = ttk.Treeview(holder, columns=cols, show="headings", height=6,
                                 selectmode="browse", style="Mix.Treeview")
        for name, width in zip(cols, widths):
            self.tree.heading(name, text=name)
            self.tree.column(name, width=width, minwidth=46, anchor="w" if name == "Nom" else "center")
        scroll = ttk.Scrollbar(holder, command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("absolute", background="#235c51", foreground=INK)
        self.tree.tag_configure("relative", background="#735329", foreground=INK)
        self.tree.tag_configure("super", background="#642735", foreground=INK)
        self.tree.bind("<<TreeviewSelect>>", self.select)

    def editor(self, parent):
        options = row(parent)
        self.selected_name = label(options, "Choisir une séquence", INK, 13)
        self.mode = box(options, self.form["mode"], tuple(MODES), 7)
        self.mode_button = button(options, "Appliquer le mode", self.apply_mode)
        self.soft_button = button(options, "Activer Soft LTP", self.soft)
        self.priority = entry(options, self.form["priority"], 4)
        self.priority_button = button(options, "Priorité", self.apply_priority)
        self.playgroup = box(options, self.form["playgroup"], tuple(map(str, range(17))), 3)
        self.assign_button = button(options, "Affecter au master", self.assign)
        self.help = tk.Label(parent, bg=BG, fg=DIM, height=1, font=("Helvetica", 12, "bold"), anchor="w")
        self.help.pack(fill="x", pady=(0, 6))
        meters = row(parent)
        meters.columnconfigure((0, 1, 2), weight=1, uniform="meter")
        self.fader = Meter(meters, 0, "FADER DE SÉQUENCE", self.form["fader"], self.apply_fader)
        self.level = Meter(meters, 1, "MASTER DE LECTURE", self.form["level"], self.apply_level)
        self.group = box(self.level.head, self.form["group"], tuple(map(str, range(1, 17))), 3)
        self.group.bind("<<ComboboxSelected>>", self.choose_group)
        self.master = Meter(meters, 2, "GRAND MASTER", self.form["master"], self.apply_master)
        self.group_chart = tk.Canvas(parent, width=900, height=44, bg=FIELD, highlightthickness=0)
        self.group_chart.pack(fill="x", pady=3)
        self.group_chart.bind("<Configure>", self.draw_groups)
        self.group_chart.bind("<Button-1>", self.pick_group)
        label(row(parent), "Masters de lecture 1 à 16   ·   Cliquer pour choisir. Le repère blanc indique "
              "la valeur lue. Appliquer transmet le réglage au spectacle.", DIM, 12)

    def say(self, text, color=DIM):
        self.notice.configure(text=text, fg=color)

    def connected(self):
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and self.process is not None and self.process is self.desk.proc and self.process.poll() is None)

    def busy(self):
        return self.sending is not None or (self.tag is not None and not self.background)

    def active(self):
        return bool(self.view and self.ready and not self.busy() and self.connected()
                    and (self.tag is None or time.monotonic() < self.expires))

    def selected_row(self):
        return self.view.rows.get(self.selected) if self.view else None

    def group_index(self):
        return number(self.form["group"].get(), "Master de lecture", 1, 16)

    def actual(self, key):
        if not self.view:
            return None
        if key == "master":
            return self.view.master
        if key == "level":
            return self.view.groups[self.level_group]
        item = self.selected_row()
        if item is None:
            return None
        return getattr(item, "group" if key == "playgroup" else key)

    def token(self, key):
        return key, (0 if key == "master" else self.level_group if key == "level" else self.selected)

    def intent(self, key):
        # Les sélections Tk peuvent précéder la mise à jour des champs.
        if not self.active():
            return None
        if key == "fader" and self.selected in self.moved_faders:
            return None
        if key == "level":
            if self.form["group"].get() != str(self.level_group):
                return None
        elif key != "master" and (not self.selected or self.tree.selection() != (str(self.selected),)):
            return None
        draft = self.form["mode" if key == "soft" else key].get()
        return self.view.revision, self.token(key), self.actual(key), draft

    def hold(self, button, key):
        intent = self.intent(key)
        self.contact = (button, key, self.process, intent) if intent is not None else None

    def check_contact(self):
        if self.contact:
            _, key, process, before = self.contact
            if self.process is not process or self.intent(key) != before:
                self.contact = None
        return self.contact

    def cancel_press(self, event):
        # Les deux dialogues SUPER prennent eux-mêmes le focus.
        if self.contact and self.contact[0] is not None:
            self.contact = None

    def release(self, event):
        held = self.check_contact()
        self.contact = None
        if held and held[0] is event.widget:
            return  # ttk vérifie aussi que le pointeur est revenu sur le bouton.
        if event.widget.instate(["pressed", "!disabled"]) and self.active():
            self.say("Appui interrompu. Actualiser et vérifier le réglage avant de reprendre.", GOLD)
        event.widget.state(["!pressed"])
        return "break"

    def activate(self, event):
        # L’animation clavier de ttk peut traiter une autre sélection avant invoke.
        self.contact = None
        event.widget.invoke()
        return "break"

    def changed(self, key):
        if self.loading or not self.view:
            return
        self.check_contact()
        actual = self.actual(key)
        if actual is None:
            return
        target = self.token(key)
        value = self.form[key].get()
        if value == str(actual):
            self.drafts.pop(target, None)
        else:
            self.drafts[target] = value
        if key == "mode":
            self.mode_help()
        elif key == "level":
            self.draw_groups()
        self.draft_status()

    def draft_status(self):
        count = len(self.drafts)
        self.dirty.configure(text=f"{count} réglage{'s' if count != 1 else ''} en préparation" if count else "")
        enable(self.discard_button, count and not self.busy())

    def discard(self):
        if self.drafts and not self.busy() and messagebox.askyesno(
                "Écarter les saisies", "Abandonner tous les réglages locaux de toutes les pages ?",
                parent=self.win, default="no"):
            self.drafts.clear()
            self.sync_form()
            self.say("Saisies locales écartées.")

    def sync_form(self):
        self.loading = True
        group = self.group_index()
        if self.level_group != group:
            self.level.drag = None
            self.level_group = group
        for key in ("mode", "priority", "playgroup", "fader", "level", "master"):
            actual = self.actual(key)
            token = self.token(key)
            value = self.drafts.get(token, str(actual) if actual is not None else "")
            if value == str(actual):
                self.drafts.pop(token, None)
            if self.form[key].get() != value:
                self.form[key].set(value)
        self.loading = False
        self.controls()

    def mode_help(self):
        selected = self.selected_row()
        mode = self.form["mode"].get()
        if selected:
            self.help.configure(text=MODES.get(mode, ""), fg=ERROR if mode == "SUPER" else DIM)
        else:
            self.help.configure(text="Choisir une séquence pour modifier son mode, son fader et son master. "
                                      "Le numéro 0 retire l’affectation.", fg=DIM)
        self.soft_button.configure(text="Retirer Soft LTP" if selected and selected.soft else "Activer Soft LTP")
        enable(self.soft_button, self.active() and selected and mode == selected.mode == "LTP")

    def controls(self):
        self.check_contact()
        active = self.active()
        view, selected = self.view, self.selected_row()
        for widget in (self.id, self.observe_button, self.reload_button, self.reset_button):
            enable(widget, not self.busy())
        self.attr.configure(state="disabled" if self.busy() else "readonly")
        enable(self.pause_button, self.following and not self.busy())
        enable(self.prev_button, active and view.start > 0)
        enable(self.next_button, active and view.start+PAGE < view.total)
        self.tree.state(["!disabled" if active else "disabled"])
        self.selected_name.configure(text=f"S {selected.sid}" if selected else "Séquence —")
        for widget in self.mode, self.playgroup:
            widget.configure(state="readonly" if active and selected else "disabled")
        for widget in self.mode_button, self.priority_button, self.priority, self.assign_button:
            enable(widget, active and selected)
        self.group.configure(state="readonly" if active else "disabled")
        self.fader.update(selected.fader if selected else None, bool(active and selected))
        self.level.update(self.actual("level"), active)
        self.master.update(self.actual("master"), active)
        self.mode_help()
        self.draft_status()
        self.draw_groups()
        if self.busy():
            self.state.configure(text="Application…" if self.sending else "Lecture…", fg=GOLD)
        elif not active:
            self.state.configure(text="À actualiser", fg=ERROR)
        else:
            mode = "Suivi 5 Hz" if self.following else "Dernier relevé"
            self.state.configure(text=f"{mode}   ·   r{view.revision}", fg=LIVE if self.following else DIM)

    def group_width(self):
        width = self.group_chart.winfo_width()
        return width if width > 1 else int(self.group_chart["width"])

    def draw_groups(self, *_):
        c = self.group_chart
        c.delete("all")
        if not self.view:
            return
        step = self.group_width()/16
        for n, value in self.view.groups.items():
            x = (n-1)*step
            color = GOLD if ("level", n) in self.drafts else LIVE
            c.create_rectangle(x+1, 1, x+step-1, 43, fill=PANEL,
                               outline=color if n == self.group_index() else FIELD)
            c.create_rectangle(x+5, 37, x+5+(step-10)*value/MAX, 40, fill=color, outline="")
            c.create_text(x+step/2, 10, text=n, fill=INK, font=("Helvetica", 12, "bold"))
            c.create_text(x+step/2, 25, text=f"{value/MAX:.0%}", fill=DIM, font=("Helvetica", 11))

    def pick_group(self, event):
        if self.active():
            self.form["group"].set(max(1, min(16, 1 + int(event.x*16/self.group_width()))))
            self.choose_group()

    def choose_group(self, _=None):
        if self.active():
            self.sync_form()

    def select(self, _=None):
        if self.loading or not self.active():
            return
        selected = self.tree.selection()
        sid = int(selected[0]) if selected else None
        if sid != self.selected:
            self.fader.drag = None
            self.selected = sid
            self.sync_form()

    def display(self, view):
        old = self.view
        self.view = view
        self.moved_faders.clear()
        self.ready = True
        if view.fixture:
            self.source.configure(
                text=f"ID {view.fixture}  ·  {view.attr}     {title(view.owner)}    →    {view.value} / 65535\n"
                     f"Correction relative {view.adjust:+d}   ·   {title(view.adjust_owner)}",
                fg=INK)
        else:
            self.source.configure(text="Choisir un ID et un attribut pour comparer les candidats et leur sortie.\n"
                                       "Les réglages restent locaux jusqu’au clic sur un bouton d’application.", fg=DIM)
        first = view.start + 1 if view.total else 0
        self.count.configure(text=f"{first}–{view.start+len(view.rows)} sur {view.total}")
        self.loading = True
        if self.selected not in view.rows:
            self.selected = None
        if not old or tuple(view.rows) != tuple(old.rows):
            self.tree.delete(*self.tree.get_children())
        for sid, item in view.rows.items():
            key = str(sid)
            values = (sid, item.name or "—", item.cue or "—", "Soft LTP" if item.soft else item.mode,
                      item.priority, item.fader, item.level, item.group or "—",
                      item.absolute if item.absolute is not None else "—",
                      f"{item.relative:+d}" if item.relative is not None else "—", item.order or "—")
            tag = ("absolute" if (view.owner or "").split("+")[0] == f"SEQ:{sid}" else
                   "relative" if view.adjust_owner == f"SEQ:{sid}" else "super" if item.mode == "SUPER" else "")
            tags = (tag,) if tag else ()
            if self.tree.exists(key):
                if (old.rows[sid] != item or old.owner != view.owner or old.adjust_owner != view.adjust_owner):
                    self.tree.item(key, values=values, tags=tags)
            else:
                self.tree.insert("", "end", iid=key, values=values, tags=tags)
        if self.selected and not self.tree.selection():
            self.tree.selection_set(str(self.selected))
        self.loading = False
        confirmed = False
        if self.receipt:
            token, expected, draft = self.receipt
            key = token[0]
            confirmed = self.token(key) == token and self.actual(key) == expected
            if confirmed and self.drafts.get(token) == draft:
                self.drafts.pop(token, None)
        # Un exécuteur peut déplacer le fader sans changer le journal.
        live_move = (self.selected and old and self.selected in old.rows
                     and old.rows[self.selected].fader != view.rows[self.selected].fader)
        if not self.background or not old or old.revision != view.revision or live_move:
            self.sync_form()
        if self.receipt:
            if confirmed:
                self.say("Réglage appliqué. Les autres saisies restent locales.", LIVE)
            else:
                self.say("Valeur différente à la relecture. Vérifier les réglages avant de reprendre.", GOLD)
        elif not self.background:
            self.say("Les candidats absolus et relatifs sont affichés avant les corrections finales. "
                     "Activer SUPER peut prendre la main sur le programmeur et la vidéo.")

    def observe(self):
        if self.busy() or self.confirming:
            return
        try:
            fixture = number(self.form["id"].get(), "ID de projecteur")
            attr = self.form["attr"].get()
            if attr not in ATTRIBUTES:
                raise ValueError("Choisir un attribut de la liste.")
            self.following = True
            self.request((fixture, attr, self.target[2]))
        except ValueError as e:
            self.say(str(e), ERROR)

    def abandon_read(self):
        if self.tag is not None:
            self.ignored.append(f"#{self.tag}")
            self.tag = None

    def pause(self):
        if self.busy():
            return
        self.following = False
        self.abandon_read()
        self.controls()
        self.say("Suivi suspendu. L’affichage conserve le dernier relevé.", GOLD)

    def reset(self):
        if self.busy():
            return
        self.following = False
        self.form["id"].set("")
        self.form["attr"].set("DIM")
        self.request((0, "DIM", self.target[2]))

    def refresh(self):
        if not self.busy():
            self.request(self.target)

    def page(self, direction):
        if not self.active():
            return
        start = self.view.start + PAGE*direction
        if 0 <= start < self.view.total:
            self.request((self.view.fixture, self.view.attr, start))

    def request(self, target, *, background=False, receipt=None):
        if self.closed or self.desk.closing or self.sending or (self.confirming and background):
            return
        if self.desk.proc is not self.process:
            if background or receipt:
                self.fail("Liaison modifiée. Actualiser la vue.")
                return
            self.process = self.desk.proc
            self.view = self.selected = None
            self.tree.delete(*self.tree.get_children())
        if not self.connected():
            self.fail("Moteur indisponible.")
            return
        self.abandon_read()
        self.target = target
        self.background = background
        self.receipt = receipt
        self.tag = next(TAGS) & 0xffffffff
        now = time.monotonic()
        self.next_poll = now+.2
        self.expires = now + (1 if background else 4)
        if not background:
            self.ready = False
            self.controls()
        fixture, attr, start = target
        self.desk.dispatch(f"MIXVIEW {fixture} {attr} {start} {self.tag}")

    def fail(self, reason):
        self.ready = self.following = False
        self.abandon_read()
        self.sending = None
        self.controls()
        self.say(reason, ERROR)

    def schedule(self):
        if self.closed:
            return
        delay = 100
        if self.following and self.ready and self.tag is None and not self.confirming:
            delay = max(1, min(delay, int(1000*(self.next_poll-time.monotonic()) + .999)))
        self.timer = self.win.after(delay, self.tick)

    def tick(self):
        self.timer = None
        if self.closed:
            return
        now = time.monotonic()
        if not self.connected():
            if self.ready or self.tag is not None or self.sending:
                self.fail("Liaison perdue. Les valeurs affichées datent du dernier relevé.")
        elif (self.tag is not None or self.sending) and now >= self.expires:
            self.fail("Réponse manquante. Actualiser avant de poursuivre.")
        elif self.following and self.ready and self.tag is None and now >= self.next_poll:
            self.request(self.target, background=True)
        self.schedule()

    def apply_mode(self):
        item = self.selected_row()
        if not item or self.confirming or self.intent("mode") is None:
            return
        mode = self.form["mode"].get()
        if mode not in MODES:
            self.say("Choisir un mode de fusion.", ERROR)
            return
        if item.mode == mode:
            self.say("Ce mode est déjà actif.")
            return
        if mode == "SUPER":
            self.confirming = True
            self.abandon_read()
            self.hold(None, "mode")
            review = self.contact
            try:
                if not review or not messagebox.askyesno(
                        "Donner la priorité SUPER",
                        f"La séquence {item.sid} pourra supplanter le programmeur, les entrées vidéo, "
                        "SOLO et FLASH. Les niveaux peuvent changer immédiatement. Continuer ?",
                        icon="warning", parent=self.win, default="no"):
                    return
                if self.check_contact() is not review:
                    if self.active():
                        self.say("Activation de SUPER abandonnée. Vérifier la sélection.", GOLD)
                    return
                typed = simpledialog.askstring("Confirmer SUPER",
                                               f"Retape le numéro de séquence {item.sid} pour confirmer.",
                                               parent=self.win)
                if typed != str(item.sid) or self.check_contact() is not review:
                    if self.active():
                        self.say("Activation de SUPER abandonnée.", GOLD)
                    return
            finally:
                self.contact = None
                self.confirming = False
        self.submit(f"MODE {item.sid} {mode}", "mode", mode)

    def soft(self):
        item = self.selected_row()
        if not self.active() or not item or item.mode != "LTP" or self.form["mode"].get() != "LTP":
            return
        self.submit(f"SOFT {item.sid} {'OFF' if item.soft else 'ON'}", "soft", not item.soft)

    def apply_priority(self):
        if not self.active() or not self.selected:
            return
        try:
            raw = number(self.form["priority"].get(), "Rang de priorité", 0, 255)
            self.submit(f"PRIORITY {self.selected} {raw}", "priority", raw)
        except ValueError as e:
            self.say(str(e), ERROR)

    def assign(self):
        if not self.active() or not self.selected:
            return
        try:
            raw = number(self.form["playgroup"].get(), "Master de lecture", 0, 16)
            self.submit(f"PLAYGROUP {self.selected} {raw}", "playgroup", raw)
        except ValueError as e:
            self.say(str(e), ERROR)

    def apply_fader(self):
        if not self.active() or not self.selected:
            return
        if self.selected in self.moved_faders:
            self.say("Prise d’exécuteur. Actualiser et vérifier le fader avant de reprendre.", GOLD)
            return
        try:
            raw = level(self.form["fader"].get())
            self.submit(f"FADER {self.selected} {raw}", "fader", raw)
        except ValueError as e:
            self.say(str(e), ERROR)

    def apply_level(self):
        if not self.active():
            return
        try:
            group = self.group_index()
            raw = level(self.form["level"].get())
            self.submit(f"PLAYMASTER {group} {raw}", "level", raw)
        except ValueError as e:
            self.say(str(e), ERROR)

    def apply_master(self):
        if not self.active():
            return
        try:
            raw = level(self.form["master"].get())
            self.submit(f"MASTER {raw}", "master", raw)
        except ValueError as e:
            self.say(str(e), ERROR)

    def submit(self, command, field, expected):
        if self.confirming or self.intent(field) is None:
            return
        self.abandon_read()
        self.sending = command
        token = self.token(field)
        self.sent_value = token, expected, self.drafts.get(token)
        self.ready = False
        self.expires = time.monotonic()+4
        self.controls()
        reference = f" IFLEVEL {self.actual(field)}" if field == "fader" else ""
        if self.desk.dispatch(f"MIXEDIT {self.view.revision} {command}{reference}") is False and self.sending:
            self.fail("Envoi interrompu. Vérifier le réglage avant de reprendre.")

    def receive(self, message):
        if self.closed or self.desk.closing:
            return False
        parts = message.split()
        if len(parts) < 2:
            return False
        state, verb = parts[:2]
        if verb == "MIXVIEW":
            if len(parts) >= 3 and parts[2] in self.ignored:
                self.ignored.remove(parts[2])
                return True
            if self.tag is None or parts[2:3] != [f"#{self.tag}"]:
                return False
            self.tag = None
            try:
                if state != "OK":
                    raise ValueError(" ".join(parts[3:]) or "Lecture impossible.")
                if not self.connected() or time.monotonic() >= self.expires:
                    raise ValueError("Relevé périmé. Actualiser la vue.")
                view = parse_view(parts[3:], self.target)
                if self.view and view.revision < self.view.revision:
                    raise ValueError("Révision antérieure au dernier relevé.")
                if self.receipt and (not self.view or view.revision == self.view.revision):
                    raise ValueError("Réglage non confirmé. Actualiser la vue.")
                if self.view and self.background and self.drafts and view.revision != self.view.revision:
                    raise ValueError("Le spectacle a changé. Actualiser et vérifier les saisies avant application.")
                if view.start and view.start >= view.total:
                    self.request((view.fixture, view.attr, max(0, view.total-1)//PAGE * PAGE))
                else:
                    self.display(view)
            except ValueError as e:
                self.fail(f"Lecture interrompue. {e}")
            return True
        if self.sending:
            if not self.connected() or time.monotonic() >= self.expires:
                self.fail("Réponse périmée. Actualiser et vérifier le réglage.")
            elif message == "OK " + self.sending:
                self.sending = None
                self.request(self.target, receipt=self.sent_value)
            elif message.startswith(("ERR MIXEDIT ", "ERR commande appliquée")):
                if verb == "MIXEDIT" and "révision" not in message and "fader repris" not in message:
                    self.sending = None
                    self.ready = True
                    self.controls()
                    self.say("Réglage refusé. " + " ".join(parts[2:]), ERROR)
                else:
                    self.fail(" ".join(parts[2:] if verb == "MIXEDIT" else parts[1:]) + ". Actualiser la vue.")
            return False
        # Entre deux MIXVIEW, un MOVE capturé change le fader à révision égale.
        # Sans adresse séquence:cue, la case seule ne désigne pas la séquence.
        if (self.ready and state == "OK" and verb == "EXEC" and len(parts) in (6, 9, 10)
                and parts[3] == "MOVE" and parts[-1] == "captured=true"):
            target = None if len(parts) == 6 else parts[5].partition(":")[0].lstrip("0")
            level_text = parts[4].lstrip("0") or "0"
            self.moved_faders.update(
                sid for sid, row in self.view.rows.items()
                if target in (None, str(sid)) and str(row.fader) != level_text
            )
            self.check_contact()
        if self.ready and (edited(parts) or message.startswith("ERR commande appliquée")):
            if self.drafts or self.confirming:
                self.fail("Le spectacle a changé. Actualiser et vérifier les saisies avant application.")
            else:
                # La révision affichée n’est déjà plus utilisable pour un réglage.
                self.request(self.target)
        elif (self.active() and not self.following and not self.view.fixture and state == "OK"
              and verb in ("GO", "STOP", "NEXT", "BACK")):
            self.request(self.target, background=True)
        return False

    def close(self):
        self.contact = None
        if self.closed:
            return
        if not self.desk.closing and (self.drafts or self.sending):
            self.confirming = True
            warning = "Un réglage est déjà parti. Fermer ne l’annule pas. " if self.sending else ""
            try:
                if not messagebox.askyesno("Fermer le mixage", warning + "Écarter les saisies et fermer ?",
                                           parent=self.win, default="no"):
                    return
            finally:
                self.confirming = False
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.desk.mix = None
        self.win.destroy()
