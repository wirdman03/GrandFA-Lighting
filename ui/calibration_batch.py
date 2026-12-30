"""Comparer les corrections appliquées avant de les transférer en une édition."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from .calibration import (BG, DIM, EDGE, ERROR, FIELD, GOLD, INK, LINEAR, LIVE,
                              MAX, PANEL, calibrated, interpolate, validate)
    from .gridview import edited, watch_write
    from .profiles import ATTRIBUTES
else:
    from calibration import (BG, DIM, EDGE, ERROR, FIELD, GOLD, INK, LINEAR, LIVE,
                             MAX, PANEL, calibrated, interpolate, validate)
    from gridview import edited, watch_write
    from profiles import ATTRIBUTES


TAGS = count(1)
REV_MAX = 2**64 - 1
DEADLINE, REVIEW = 5, 120
MODES = {"CURVE": "Courbe", "BOUNDS": "Bornes", "BOTH": "Courbe et bornes"}
STATUS = {"SAME": "Identique", "CHANGE": "À modifier", "MISSING": "ID absent",
          "ATTRIBUTE": "Attribut absent", "VIRTUAL": "DIM virtuel différent",
          "WIDTH": "Largeur différente", "MODE": "Mode différent"}
INVALID = set(STATUS) - {"CHANGE", "SAME"}
BLOCKED = {"LIMIT": "Lot trop long. Réduire les cibles et demander un nouvel aperçu.",
           "INVALID": "Lot bloqué. Retirer les cibles incompatibles et demander un nouvel aperçu.",
           "SAME": "Les réglages choisis sont déjà identiques. Aucune modification nécessaire."}


def integer(text, low=0, high=MAX):
    if not re.fullmatch(r"0|[1-9][0-9]{0,19}", text) or not low <= int(text) <= high:
        raise ValueError(f"Entier de {low} à {high} attendu, sans signe ni zéro initial.")
    return int(text)


def targets(text, source):
    """Liste ordonnée et plages croissantes. Borner avant toute expansion."""
    if len(text) > 512 or not re.fullmatch(r"[0-9 ,\-]+", text) or not text.strip():
        raise ValueError("Saisir de 1 à 32 ID. Exemples 2, 8 ou 10-14.")
    result = []
    for group in text.split(","):
        if not group.strip():
            raise ValueError("ID attendu entre les virgules.")
        for token in group.split():
            first, dash, end = token.partition("-")
            start = integer(first, 1)
            last = integer(end, 1) if dash else start
            if last < start:
                raise ValueError("Utiliser des plages croissantes, par exemple 5-12.")
            if len(result) + last - start + 1 > 32:
                raise ValueError("32 ID maximum par copie.")
            for i in range(start, last+1):
                if i == source:
                    raise ValueError(f"Retirer la source {source} des cibles.")
                if i in result:
                    raise ValueError(f"L’ID {i} apparaît plusieurs fois.")
                result.append(i)
    return tuple(result)


@dataclass(frozen=True)
class Settings:
    low: int
    high: int
    curve: tuple | None

    @property
    def bounds(self):
        return f"{self.low} → {self.high}"

    @property
    def name(self):
        return "Défaut" if self.curve is None else f"{len(self.curve)} pts"

    def value(self, raw):
        return calibrated(interpolate(self.curve or LINEAR, raw), self.low, self.high)


@dataclass(frozen=True)
class Target:
    ident: int
    status: str
    before: Settings | None
    after: Settings | None

    @property
    def difference(self):
        if self.status != "CHANGE":
            return STATUS[self.status]
        if self.before.curve == self.after.curve:
            return MODES["BOUNDS"]
        return MODES["CURVE"] if self.before.bounds == self.after.bounds else MODES["BOTH"]


@dataclass(frozen=True)
class Plan:
    width: str
    state: str
    rows: tuple[Target, ...]

    @property
    def changed(self):
        return tuple(row.ident for row in self.rows if row.status == "CHANGE")


@dataclass(frozen=True)
class Request:
    snapshot: object
    process: object
    mode: str
    ids: tuple[int, ...]

    @property
    def args(self):
        return f"{self.snapshot.fixture} {self.snapshot.attr} {self.mode} " + " ".join(map(str, self.ids))


def settings(attr, low, high, curve):
    lo, hi = integer(low), integer(high)
    if attr == "DIM" and lo:
        raise ValueError("Première borne DIM différente de zéro.")
    points = None
    if curve != "LINEAR":
        pairs = curve.split(",")
        if len(pairs) > 32 or any(pair.count(":") != 1 for pair in pairs):
            raise ValueError("Courbe de correction illisible.")
        points = validate([tuple(map(integer, item.split(":"))) for item in pairs], attr)
    return Settings(lo, hi, points)


def parse_plan(message, tag, request):
    """Vérifier les données affichées. Le moteur statue sur les modes et la taille du lot."""
    if not message.isascii() or len(message) > 16384:
        raise ValueError("Réponse inattendue ou trop longue.")
    names = "revision source attr mode width min max curve state changed".split()
    fields = message.split(" ")
    if (fields[:3] != ["OK", "CALIBPLAN", f"#{tag}"]
            or len(fields) != 3 + len(names) + len(request.ids)):
        raise ValueError("Aperçu incomplet ou inattendu.")
    data = {}
    for name, field in zip(names, fields[3:]):
        key, _, value = field.partition("=")
        if key != name or not value:
            raise ValueError("Champs de correction incomplets ou désordonnés.")
        data[key] = value
    view = request.snapshot
    if integer(data["revision"], 0, REV_MAX) != view.revision:
        raise ValueError("Révision différente de la fiche source.")
    attr, mode, width, state = (data[k] for k in ("attr", "mode", "width", "state"))
    if (integer(data["source"], 1) != view.fixture or attr != view.attr or attr not in ATTRIBUTES
            or mode != request.mode or mode not in MODES or width not in {"8", "16", "V"}
            or width == "V" and attr != "DIM"):
        raise ValueError("Source, attribut, largeur ou opération inattendus.")
    source = settings(attr, data["min"], data["max"], data["curve"])
    if source != Settings(view.low, view.high, view.curve):
        raise ValueError("La correction source diffère de la fiche.")
    rows = []
    for ident, text in zip(request.ids, fields[3+len(names):]):
        columns = text.split("@")
        if len(columns) != 5 or integer(columns[0], 1) != ident or columns[1] not in STATUS:
            raise ValueError("ID, ordre ou état de cible inattendu.")
        status = columns[1]
        before = after = None
        if status in INVALID:
            if columns[2:] != ["-"] * 3:
                raise ValueError("Valeurs inattendues sur une cible incompatible.")
        else:
            before = settings(attr, *columns[2:])
            bounds = before if mode == "CURVE" else source
            curve = before if mode == "BOUNDS" else source
            after = Settings(bounds.low, bounds.high, curve.curve)
            if (before != after) != (status == "CHANGE"):
                raise ValueError("Différence de correction non confirmée.")
        rows.append(Target(ident, status, before, after))
    plan = Plan(width, state, tuple(rows))
    invalid = any(row.status in INVALID for row in rows)
    states = {"INVALID"} if invalid else {"READY", "LIMIT"} if plan.changed else {"SAME"}
    if state not in states or integer(data["changed"], 0, 32) != len(plan.changed):
        raise ValueError("Bilan du lot incohérent.")
    if view.revision == REV_MAX and state == "READY":
        raise ValueError("Limite de révision atteinte.")
    return plan


def caption(parent, text="", color=INK, size=14, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    justify="left", font=("Helvetica", -size, "bold"), **kw)


def frame(parent, side="top", fill="x", **kw):
    box = tk.Frame(parent, bg=parent["bg"])
    box.pack(side=side, fill=fill, **kw)
    return box


def table(parent, columns, rows, select="browse"):
    box = frame(parent, fill="both", expand=True)
    view = ttk.Treeview(box, show="headings", columns=list(range(len(columns))),
                        height=rows, selectmode=select)
    for i, (text, width) in enumerate(columns):
        view.heading(i, text=text, anchor="center")
        view.column(i, width=width, minwidth=30, anchor="center")
    scroll = ttk.Scrollbar(box, orient="vertical", command=view.yview)
    view.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    view.pack(fill="both", expand=True)
    return view


class CalibrationBatch:
    def __init__(self, host):
        self.host, self.desk = host, host.desk
        self.win = win = tk.Toplevel(host.win, bg=BG, padx=12, pady=10)
        win.title("GrandFA   /   Copier la calibration")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.escape)
        self.closed = self.confirming = self.copying = False
        self.tag = self.request = self.plan = self.timer = None
        self.preview_tag = 0
        self.pressed = None
        self.deadline = self.review_until = 0
        self.ids = tk.StringVar(win)
        self.mode = tk.StringVar(win, "CURVE")
        self.probe = tk.StringVar(win, str(MAX))
        self.build()
        watch_write(win, self.ids, self.edited)
        watch_write(win, self.mode, self.edited)
        watch_write(win, self.probe, self.draw)
        self.source_changed()
        self.notice("Saisir les ID puis demander un aperçu. Seuls les réglages appliqués servent de source.")
        self.entry.focus_set()
        self.tick()

    def build(self):
        win = self.win
        title = frame(win)
        ttk.Button(title, text="Fermer", width=-1, command=self.close).pack(side="right", ipady=4)
        self.reread = ttk.Button(title, text="Relire la fiche", width=-1, command=self.host.inspect)
        self.reread.pack(side="right", ipady=4, padx=6)
        self.heading = caption(title, color=LIVE, size=16, width=1)
        self.heading.pack(side="left", expand=True, fill="x")
        self.source_label = caption(win, color=DIM, width=1)
        self.source_label.pack(fill="x", pady=(2, 6))

        edit = frame(win)
        caption(edit, "ID cibles   ·   32 max.").pack(side="left", padx=(0, 8))
        self.entry = ttk.Entry(edit, textvariable=self.ids, width=18)
        self.entry.pack(side="left", expand=True, fill="x", ipady=4)
        self.entry.bind("<Return>", lambda _: "break")
        self.entry.bind("<KP_Enter>", lambda _: "break")
        self.preview_button = ttk.Button(edit, text="Aperçu", command=self.preview, width=-1)
        self.preview_button.pack(side="right", ipady=5, padx=(6, 0))
        self.remove_button = ttk.Button(edit, text="Retirer la ligne", command=self.remove, width=-1)
        self.remove_button.pack(side="right", ipady=5, padx=(6, 0))
        options = frame(win, pady=4)
        self.choices = []
        for mode, name in MODES.items():
            item = ttk.Radiobutton(options, text=name, value=mode, variable=self.mode)
            item.pack(side="left", padx=(0, 12), ipady=4)
            self.choices.append(item)
        caption(options, "Exemple   3, 8, 10-14", DIM, 13).pack(side="right")
        body = frame(win, fill="both", expand=True)
        right = tk.Frame(body, bg=PANEL, padx=8, pady=5)
        right.pack(side="right", fill="both", padx=(8, 0))
        self.detail = caption(right, "Choisir une cible", LIVE, width=1)
        self.detail.pack(fill="x")
        self.before = caption(right, "Avant", GOLD, 13, width=1)
        self.after = caption(right, "Après", LIVE, 13, width=1)
        self.before.pack(fill="x")
        self.after.pack(fill="x")
        self.graph = tk.Canvas(right, width=322, height=102, highlightthickness=0, bg=FIELD)
        self.graph.pack(fill="x", pady=3)
        self.graph.bind("<Configure>", self.draw)
        self.points = table(right, (("Points avant", 143), ("Points après", 143)), 3, "none")
        left = frame(body, fill="both", expand=True)
        self.results = table(left, (("ID", 65), ("Différence", 170), ("Courbe avant", 113),
                                    ("Après", 100)), 6)
        self.results.bind("<<TreeviewSelect>>", self.choose)
        caption(left, "Défaut = droite sans points personnalisés.", DIM, 13).pack(anchor="w")
        sample = frame(left, pady=3)
        caption(sample, "Sonde locale", size=13).pack(side="left")
        probe = ttk.Entry(sample, textvariable=self.probe, width=7, justify="right")
        probe.pack(side="left", ipady=3, padx=8)
        probe.bind("<Return>", lambda _: "break")
        probe.bind("<KP_Enter>", lambda _: "break")
        for value in (0, 32768, MAX):
            ttk.Button(sample, width=-1, text=str(value), command=lambda n=value: self.probe.set(n)).pack(
                side="left", ipady=3, padx=2)
        self.code = caption(left, color=LIVE, size=13, width=1, height=2)
        self.code.pack(fill="x")
        self.impact = caption(win, color=GOLD, size=13, width=1, height=2, wraplength=805)
        self.impact.pack(fill="x", pady=2)
        bottom = frame(win, side="bottom")
        self.confirm_button = ttk.Button(bottom, text="Confirmer la copie", command=self.commit, width=-1)
        for gesture in ("<ButtonPress-1>", "<KeyPress-space>"):
            self.confirm_button.bind(gesture, self.press, add="+")
        self.back = ttk.Button(bottom, text="Annuler", command=self.cancel, width=-1)
        self.back.pack(side="right", ipady=5, padx=(6, 0))
        self.review_button = ttk.Button(bottom, text="Vérifier la copie…", command=self.review, width=-1)
        self.review_button.pack(side="right", ipady=5)
        self.info = caption(win, color=DIM, size=14, width=1, height=4, wraplength=805)
        self.info.pack(fill="x")
        win.minsize(860, 600)
        win.geometry("924x622")

    def notice(self, text, color=DIM):
        if not self.closed:
            self.info.configure(text=text, fg=color)

    def source(self):
        h = self.host
        if h.can_edit() and h.connected(h.process) and not h.correction_pending():
            return h.view

    def source_changed(self):
        if self.closed or self.copying:
            return
        h, v = self.host, self.source()
        if self.request and (v is not self.request.snapshot or h.process is not self.request.process):
            self.reset("La fiche source a changé. Reprendre l’aperçu.")
        if v:
            self.heading.configure(text=f"SOURCE   /   ID {v.fixture}   ·   {v.attr}   ·   r{v.revision}", fg=LIVE)
            s = Settings(v.low, v.high, v.curve)
            curve = f"{len(v.curve)} points" if v.curve else "droite par défaut"
            self.source_label.configure(text=f"Réglage appliqué   ·   Courbe {curve}   ·   Bornes {s.bounds}")
        else:
            self.heading.configure(text="SOURCE   /   indisponible", fg=GOLD)
            draft = h.can_edit() and h.connected(h.process) and h.correction_pending()
            self.source_label.configure(text="Brouillon de correction. Appliquer ou relire la fiche avant tout transfert."
                                        if draft else "Choisir l’ID et l’attribut, puis relire la fiche source.")
        self.controls()

    def controls(self):
        if self.closed:
            return
        busy = self.copying or self.confirming
        read = bool(not busy and self.source() and self.mode.get() in MODES)
        can = (read and self.plan and self.plan.state == "READY" and self.tag is None)
        h = self.host
        for item in [*self.choices, self.entry]:
            item.configure(state="disabled" if busy else "normal")
        self.reread.configure(state="disabled" if busy or h.tag is not None or h.sending else "normal")
        self.preview_button.configure(state="normal" if read and self.tag is None else "disabled")
        self.review_button.configure(state="normal" if can else "disabled")
        self.remove_button.configure(state="normal" if not busy and self.selected() else "disabled")
        self.back.configure(state="normal" if self.request and not self.copying else "disabled")
        if self.confirming:
            self.confirm_button.pack(side="left", ipady=5)
        else:
            self.confirm_button.pack_forget()

    def edited(self, *_):
        if not self.closed and not self.copying:
            self.reset("Demander un nouvel aperçu pour cette sélection.")

    def reset(self, text, color=GOLD):
        self.request = self.tag = self.plan = None
        self.confirming = self.copying = False
        self.results.delete(*self.results.get_children())
        self.impact.configure(text="")
        self.choose()
        self.notice(text, color)

    def cancel(self):
        if not self.closed and not self.copying:
            self.reset("Aperçu abandonné. Les ID restent disponibles pour une nouvelle lecture.")

    def escape(self, _):
        if self.request:
            self.cancel()
        else:
            self.close()
        return "break"

    def match(self):
        r = self.request
        return bool(r and r.snapshot is self.source() and r.process is self.host.process
                    and r.mode == self.mode.get() and time.monotonic() < self.review_until)

    def preview(self):
        if self.closed or self.tag is not None or self.confirming:
            return
        v = self.source()
        mode = self.mode.get()
        if not v or mode not in MODES:
            self.source_changed()
            return
        try:
            ids = targets(self.ids.get(), v.fixture)
        except ValueError as e:
            self.reset(str(e), ERROR)
            return
        self.reset("Lecture des corrections appliquées…", DIM)
        self.request = Request(v, self.host.process, mode, ids)
        self.preview_tag = self.tag = next(TAGS)
        self.deadline = time.monotonic() + DEADLINE
        self.controls()
        self.desk.dispatch(f"CALIBPLAN {self.tag} {self.request.args}")

    def show_plan(self, plan):
        self.tag, self.plan = None, plan
        self.review_until = time.monotonic() + REVIEW
        width = "DIM virtuel" if plan.width == "V" else f"{plan.width} bits"
        details = "Le DIM virtuel module les couleurs additives." if plan.width == "V" else (
            "Une inversion de bornes peut inverser le mouvement."
            if self.request.snapshot.attr in ("PAN", "TILT") else
            "Un réglage par défaut efface la correction correspondante.")
        self.impact.configure(text=f"{width}   ·   {details}\n"
                              "La copie peut modifier la sortie dès la prochaine trame, même en aveugle.")
        focus = None
        for row in plan.rows:
            key = str(row.ident)
            curves = (row.before.name, row.after.name) if row.before else ("—", "—")
            self.results.insert("", "end", iid=key, values=(key, row.difference, *curves))
            if focus is None and (row.status in INVALID if plan.state == "INVALID" else row.status == "CHANGE"):
                focus = key
        self.select(focus or str(plan.rows[0].ident))
        total = len(plan.rows)
        count = f"{len(plan.changed)} sur {total} à modifier."
        if plan.state in BLOCKED:
            self.notice(count + "  " + BLOCKED[plan.state], DIM if plan.state == "SAME" else ERROR)
        else:
            self.notice(count + "  Choisir une ligne pour comparer la courbe et les bornes avant et après.", LIVE)

    def select(self, key):
        self.results.selection_set(key)
        self.results.focus(key)
        self.results.see(key)
        self.choose()

    def selected(self):
        row = self.results.selection()
        if row and self.plan:
            return next((item for item in self.plan.rows if row[0] == str(item.ident)), None)

    def remove(self):
        if self.closed:
            return
        item = self.selected()
        if item and not self.confirming and not self.copying:
            self.ids.set(" ".join(str(i) for i in self.request.ids if i != item.ident))

    def choose(self, _event=None):
        if self.closed:
            return
        item = self.selected()
        self.points.delete(*self.points.get_children())
        if item and item.before:
            self.detail.configure(text=f"ID {item.ident}   /   Courbe puis bornes", fg=INK)
            for label, prefix, values in ((self.before, "Avant", item.before), (self.after, "Après", item.after)):
                label.configure(text=f"{prefix}   ·   {values.bounds}   ·   {values.name}")
            def points(s):
                if s.curve is None:
                    return ["Droite par défaut"]
                return [f"{x} → {y}" for x, y in s.curve]
            left, right = points(item.before), points(item.after)
            for i in range(max(len(left), len(right))):
                self.points.insert("", "end", values=(left[i] if i < len(left) else "",
                                                      right[i] if i < len(right) else ""))
        else:
            self.detail.configure(text=(f"ID {item.ident}   /   {STATUS[item.status]}"
                                        if item else "Comparaison des corrections"), fg=ERROR if item else DIM)
            self.before.configure(text="Pas de correction comparable." if item else "Avant")
            self.after.configure(text="Aucun transfert possible." if item else "Après")
        self.draw()
        self.controls()

    def draw(self, *_):
        if self.closed:
            return
        c, item = self.graph, self.selected()
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w <= 1 or h <= 1:
            w, h = int(c["width"]), int(c["height"])
        for j in range(5):
            x, y = 5 + j*(w-10)/4, 5 + j*(h-10)/4
            c.create_line(5, y, w-5, y, fill=EDGE)
            c.create_line(x, 5, x, h-5, fill=EDGE)
        if not item or not item.before:
            self.code.configure(text="Choisir un ID compatible pour comparer les codes.", fg=DIM)
            return
        # Les abscisses de chaque rupture sont conservées, même espacées d’un seul code.
        for s, color, thick, tag in ((item.before, GOLD, 5, "before"), (item.after, LIVE, 2, "after")):
            vertices = [(5+x*(w-10)/MAX, 5+(MAX-s.value(x))*(h-10)/MAX) for x, _ in s.curve or LINEAR]
            c.create_line(*vertices, fill=color, width=thick, tags=tag)
        try:
            raw = integer(self.probe.get())
        except ValueError:
            self.code.configure(text="Sonde attendue de 0 à 65535.", fg=ERROR)
            return
        before, after = item.before.value(raw), item.after.value(raw)
        x = 5 + raw*(w-10)/MAX
        c.create_line(x, 5, x, h-5, fill=INK, dash=(2, 3))
        for value, color, radius in ((before, GOLD, 5), (after, LIVE, 3)):
            y = 5 + (MAX-value)*(h-10)/MAX
            c.create_oval(x-radius, y-radius, x+radius, y+radius, fill=color, outline=FIELD)
        if self.plan.width == "8":
            meaning = f"DMX 8 bits   {(before+128)//257} → {(after+128)//257}"
        elif self.plan.width == "16":
            meaning = f"DMX fort / fin   {before>>8} / {before&255} → {after>>8} / {after&255}"
        else:
            meaning = "DIM virtuel, aucun octet propre."
        self.code.configure(text=f"Correction   {before} → {after}\n{meaning}", fg=LIVE)

    def valid(self):
        if self.closed or self.copying or not self.plan or self.plan.state != "READY":
            return False
        if self.match():
            try:
                if targets(self.ids.get(), self.request.snapshot.fixture) == self.request.ids:
                    return True
            except ValueError:
                pass
        self.reset("Aperçu périmé. Vérifier la source et les cibles avant de recommencer.", ERROR)
        self.source_changed()
        return False

    def review(self):
        if self.confirming or not self.valid():
            return
        r, v = self.request, self.request.snapshot
        self.confirming = True
        ids = self.plan.changed
        lines = [", ".join(map(str, ids[start:start+11])) for start in range(0, len(ids), 11)]
        self.notice(f"{MODES[r.mode]}   /   ID {v.fixture}   ·   {v.attr}. "
                    f"Modifier {len(self.plan.changed)} ID dès la prochaine trame ?\n"
                    + "\n".join(lines), GOLD)
        self.controls()
        self.back.focus_set()

    def press(self, _event):
        self.pressed = self.plan

    def commit(self):
        pressed, self.pressed = self.pressed, None
        if not self.confirming or not self.valid():
            return
        if pressed is not None and pressed is not self.plan:
            self.reset("L’appui ne correspond plus à cet aperçu. Reprendre la vérification.", ERROR)
            return
        request = self.request
        self.confirming = False
        self.copying = True
        self.tag = next(TAGS)
        self.deadline = time.monotonic() + DEADLINE
        self.host.controls()
        self.controls()
        self.notice("Copie envoyée. Attendre la confirmation du moteur…")
        self.desk.dispatch(f"CALIBCOPY {self.tag} {request.snapshot.revision} {request.args}")

    def retire(self, text, color=ERROR):
        """Une réponse absente ou ambiguë ne donne jamais lieu à un nouvel envoi."""
        self.host.ready = False
        self.reset(text, color)
        self.host.controls()
        self.host.say(text, color)

    def receive(self, message, words):
        kind, verb = words[:2]
        if self.closed or kind not in ("OK", "ERR"):
            return False
        if self.copying and message.startswith("ERR commande appliquée "):
            self.retire("Commande appliquée, AUTOSAVE suspendu. Vérifier le résultat et sauvegarder le spectacle.")
            return True
        if (verb == ("CALIBCOPY" if self.copying else "CALIBPLAN") and self.tag is not None
                and words[2:3] == [f"#{self.tag}"]):
            if not self.host.connected(self.request.process) or time.monotonic() >= self.deadline:
                self.timeout()
            elif kind == "ERR":
                reason = " ".join(words[3:])[:135] or "Requête incorrecte."
                if self.copying:
                    self.retire("Copie refusée. " + reason + " Relire la fiche.")
                else:
                    self.reset("Aperçu refusé. " + reason, ERROR)
            elif self.copying:
                revision = self.request.snapshot.revision + 1
                count = len(self.plan.changed)
                if message == f"OK CALIBCOPY #{self.tag} revision={revision} changed={count}":
                    self.retire(f"Copie appliquée à {count} ID   ·   r{revision}. "
                                "Une seule annulation pour le lot. Relire la fiche.", LIVE)
                else:
                    self.retire("Accusé incohérent. La copie a pu être appliquée. Vérifier avant de poursuivre.")
            else:
                try:
                    if self.source() is not self.request.snapshot:
                        raise ValueError("Fiche source indisponible.")
                    self.show_plan(parse_plan(message, self.tag, self.request))
                except ValueError as e:
                    self.retire(f"{e} Relire la fiche source.")
            return True
        if self.copying:
            return False
        if verb == "CALIBPLAN":
            if (self.plan and len(words) > 2 and re.fullmatch(r"#[0-9]{1,20}", words[2])
                    and int(words[2][1:]) > self.preview_tag):
                self.cancel()
            return True
        if (kind == "OK" and verb.startswith("page=") and self.host.ready and self.host.view
                and any(w.startswith("revision=") and w != f"revision={self.host.view.revision}" for w in words)):
            self.retire("Révision du spectacle modifiée. Relire la fiche source.")
        elif self.request:
            if message in ("OK STOP ALL", "OK RELEASE"):
                self.reset("Arrêt général. Reprendre l’aperçu.")
            elif edited(words) or message.startswith("ERR commande appliquée "):
                self.retire("Spectacle modifié. Relire la fiche source et reprendre l’aperçu.", ERROR)
        return False

    def timeout(self):
        if self.copying:
            self.retire("Accusé manquant ou liaison perdue. Copie possible. Relire et vérifier avant de poursuivre.")
        else:
            self.reset("Réponse tardive ou liaison perdue. Reprendre l’aperçu.", ERROR)

    def tick(self):
        if self.closed:
            return
        h, now = self.host, time.monotonic()
        if self.request and (not h.connected(self.request.process)
                             or self.tag is not None and now >= self.deadline):
            self.timeout()
        elif self.plan and not self.copying and now >= self.review_until:
            self.reset("Aperçu expiré. Vérifier les cibles et demander un nouvel aperçu.")
        if h.ready and not h.connected(h.process):
            self.retire("Liaison moteur modifiée. Relire les réglages avant tout transfert.")
        self.timer = self.win.after(150, self.tick)

    def close(self):
        if self.closed:
            return
        if self.copying and not self.host.closed and not self.desk.closing:
            self.notice("La copie a été envoyée. Attendre l’accusé avant de fermer.", GOLD)
            return
        self.closed = True
        self.host.batch = None
        if self.timer is not None:
            self.win.after_cancel(self.timer)
        self.win.destroy()
