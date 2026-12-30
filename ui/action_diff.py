"""Comparaison DMX hors ligne de deux copies du spectacle, à un instant donné."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import surface_cue_number as cues3
    from .gridview import BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, EDGE, ERROR, watch_write
else:
    import surface_cue_number as cues3
    from gridview import BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, EDGE, ERROR, watch_write


TAGS = count(1)
CUE, PROGRAMMER = "Cue", "Programmeur"
DEADLINE = 8
COLUMNS, LINES = 32, 16
LOWER, HIGHER = "#ffb574", "#67e7cb"


def nat(value, label, low=1, high=65535):
    if (not re.fullmatch(r"[0-9]{1,10}", value) or str(int(value)) != value
            or not low <= int(value) <= high):
        raise ValueError(f"{label} doit être un entier de {low} à {high}.")
    return int(value)


@dataclass(frozen=True)
class View:
    universe: int
    ms: int
    target: str

    @classmethod
    def read(cls, universe, ms, mode, address):
        u = nat(universe, "L’univers")
        at = nat(ms, "Le temps", 0, 2**32-1)
        if mode == PROGRAMMER:
            return cls(u, at, "PROGRAMMER")
        if mode != CUE or address.count(":") != 1:
            raise ValueError("Utiliser une adresse de cue comme 1:12.")
        cues3.parse_address(address)
        return cls(u, at, address)


@dataclass(frozen=True)
class Frame:
    before: bytes | None
    after: bytes | None
    changes: tuple[int, ...]

    def values(self, slot):
        a, b = (s[slot-1] if s is not None else None for s in (self.before, self.after))
        return a, b, (b-a if None not in (a, b) else None)

    def move(self, slot, direction):
        if not self.changes:
            return slot
        seq = self.changes if direction > 0 else self.changes[::-1]
        return next((x for x in seq if (x-slot)*direction > 0), seq[0])


def decode(data):
    if data == "-":
        return None
    if not re.fullmatch(r"[A-F0-9]{1024}", data):
        raise ValueError("Trame illisible, reprendre la comparaison.")
    return bytes.fromhex(data)


@dataclass(frozen=True)
class Request:
    name = "ACTIONDIFF"
    tag: int
    plan: object
    view: View
    blind: bool | None

    def command(self):
        p, v = self.plan, self.view
        if p.op not in ("BATCH", "RUN"):
            raise ValueError("Choisir le brouillon à appliquer ou la macro à exécuter.")
        return f"ACTIONDIFF {p.revision} {self.tag} {v.universe} {v.ms} {v.target} {p.command}"

    def prefix(self, reply):
        p, v = self.plan, self.view
        return (f"OK ACTIONDIFF #{self.tag} op={p.op} id={p.ident} steps={len(p.body.split(' ; '))} "
                f"universe={v.universe} ms={v.ms} target={v.target} blind={int(self.blind)} changed=")

    def parse(self, reply):
        p, v = self.plan, self.view
        prefix = self.prefix(reply)
        if len(reply) > 2460 or not reply.startswith(prefix):
            raise ValueError("La réponse ne correspond pas à la demande.")
        fields = reply[len(prefix):].split(" ")
        if (len(fields) != 4 or not fields[1].startswith("before=") or not fields[2].startswith("after=")
                or fields[3] != f"revision={p.revision}"):
            raise ValueError("Révision ou détail de la comparaison incohérent.")
        a, b = decode(fields[1][7:]), decode(fields[2][6:])
        if a is None or b is None:
            if a is b or v.target == "PROGRAMMER" or fields[0] != "-":
                raise ValueError("Une trame est manquante.")
            return Frame(a, b, ())
        changes = tuple(i for i, pair in enumerate(zip(a, b), 1) if pair[0] != pair[1])
        if fields[0] != str(len(changes)):
            raise ValueError("Le nombre de changements ne correspond pas aux deux trames.")
        return Frame(a, b, changes)


def label(parent, text="", color=INK, size=14, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=("Helvetica", -size, "bold"), **kw)


def command(parent, text, callback, side="left"):
    button = ttk.Button(parent, text=text, command=callback, width=-1)
    button.pack(side=side, ipady=4, padx=3)
    return button


def row(parent, **kw):
    bar = tk.Frame(parent, bg=kw.pop("bg", parent["bg"]), **kw)
    bar.pack(fill="x", pady=3)
    return bar


class Comparison:
    request_class = Request

    def scope(self):
        p = self.plan
        source = "Brouillon" if p.op == "BATCH" else f"Macro {p.ident}"
        return source, self.owner.page.blind

    def refused(self, message):
        if "révision" in message:
            self.owner._invalidate("Le spectacle a changé. Actualiser l’atelier.")
        else:
            self.show("Comparaison refusée", " ".join(message.split()[3:])[:154], ERROR)

    def __init__(self, owner, plan):
        self.owner, self.plan, self.process = owner, plan, owner.desk.proc
        self.source, self.blind = self.scope()
        self.pending = self.report = self.timer = None
        self.deadline = 0
        self.closed = self.obsolete = False
        self.selected = 1
        self.win = win = tk.Toplevel(owner.win, bg=BG, padx=14, pady=10)
        win.title("GrandFA   /   Comparer le DMX")
        win.minsize(820, 564)
        win.geometry(f"{max(820, min(980, win.winfo_screenwidth()-66))}x"
                     f"{max(564, min(670, win.winfo_screenheight()-95))}")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        win.bind("<Destroy>", self.destroyed, add="+")
        self.universe, self.ms, self.mode, self.address = (
            tk.StringVar(win, default) for default in ("1", "0", PROGRAMMER, "1:1"))
        self.build()
        for variable in (self.universe, self.ms, self.mode, self.address):
            watch_write(win, variable, self.changed)
        self.changed()

    def build(self):
        win = self.win
        head = row(win)
        p = self.plan
        label(head, f"{self.source}   /   Comparaison DMX", size=18).pack(side="left")
        command(head, "Fermer", self.close, "right")
        state = "Feuille" if self.blind is None else ("Aveugle" if self.blind else "Direct")
        label(head, f"{state}  ·  Rév. {p.revision}", GOLD if self.blind else LIVE).pack(side="right", padx=12)
        inputs = row(win, bg=PANEL, padx=7, pady=6)
        def entry(column, title, var, width, options=None):
            label(inputs, title, DIM, 13).grid(row=0, column=column, sticky="w", padx=5)
            if options is None:
                widget = ttk.Entry(inputs, textvariable=var, width=width)
            else:
                widget = ttk.Combobox(inputs, textvariable=var, values=options, state="readonly", width=width)
            widget.grid(row=1, column=column, sticky="ew", padx=5, ipady=3)
            widget.bind("<Return>", self.run)
            inputs.grid_columnconfigure(column, weight=1)
            return widget

        self.mode_widget = entry(0, "Source", self.mode, 14, (PROGRAMMER, CUE))
        self.cue = entry(1, "Adresse", self.address, 14)
        self.line = entry(2, "Univers", self.universe, 6)
        self.offset = entry(3, "Temps (ms)", self.ms, 11)
        self.compare = ttk.Button(inputs, text="Comparer", command=self.run, width=-1)
        self.compare.grid(row=0, rowspan=2, column=4, sticky="se", ipady=4, padx=4)
        self.context = label(win, color=DIM, size=13, height=2, anchor="w", justify="left", wraplength=772)
        self.context.pack(fill="x")
        summary = row(win)
        self.headline = label(summary, size=15, anchor="w", width=1)
        self.headline.pack(side="left", fill="x", expand=True)
        label(summary, "−  Baisse", LOWER, 13).pack(side="right", padx=5)
        label(summary, "+  Hausse", HIGHER, 13).pack(side="right", padx=8)
        self.map = tk.Canvas(win, bg=FIELD, width=700, height=236, highlightthickness=1, takefocus=True,
                             highlightbackground=EDGE, highlightcolor=GOLD)
        self.map.pack(fill="both", expand=True)
        self.map.bind("<Configure>", self.draw)
        self.map.bind("<Button-1>", self.pick)
        for key, step in (("Left", -1), ("Right", 1), ("Up", -COLUMNS), ("Down", COLUMNS)):
            self.map.bind(f"<{key}>", lambda _, n=step: self.select(self.selected+n))
        self.map.bind("<Home>", lambda _: self.select(1))
        self.map.bind("<End>", lambda _: self.select(512))
        self.map.bind("<Prior>", lambda _: self.jump(-1))
        self.map.bind("<Next>", lambda _: self.jump(1))
        foot = row(win, bg=PANEL, padx=5, pady=5)
        self.readout = label(foot, size=15, anchor="w", width=1)
        self.readout.pack(side="left", fill="x", expand=True, padx=6)
        self.forward = command(foot, "Écart suivant  ›", lambda: self.jump(1), "right")
        self.back = command(foot, "‹  Précédent", lambda: self.jump(-1), "right")
        self.info = label(win, color=DIM, size=13, height=2, anchor="w", justify="left", wraplength=772)
        self.info.pack(fill="x")

    def view(self):
        return View.read(self.universe.get(), self.ms.get(), self.mode.get(), self.address.get())

    def valid(self):
        p = self.owner
        if self.closed or self.obsolete or p.closed or p.dialog is not self or not p.page:
            return False
        if p.desk.proc is not self.process or not p._current() or p.page.blind != self.blind:
            return False
        try:
            return p._plan() == self.plan
        except ValueError:
            return False

    def retire(self):
        self.pending = None
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None

    def show(self, title, detail, color=DIM):
        self.info.configure(text=detail, fg=color)
        self.headline.configure(text=title)
        self.compare.state(["disabled" if self.pending or self.obsolete else "!disabled"])
        for btn in (self.back, self.forward):
            btn.state(["!disabled" if self.report and self.report.changes else "disabled"])
        self.draw()

    def refresh_context(self):
        if not self.closed and not self.obsolete and not self.valid():
            self.obsolete = True
            self.retire()
            self.report = None
            self.show("Comparaison périmée", "Contexte modifié. Fermer puis actualiser l’atelier.", ERROR)

    def changed(self, *_):
        if self.closed or self.obsolete:
            return
        self.retire()
        self.report = None
        cue = self.mode.get() == CUE
        self.cue.state(["!disabled" if cue else "disabled"])
        self.context.configure(text=(
            "Cue isolée à partir de son GO. Programmeur effacé, sans FOLLOW ni timecode."
            if cue else "Programmeur direct seul, temps depuis l’origine. Les saisies en aveugle sont exclues."
        ) + "\n" + "Copies hors ligne, sans entrée extérieure. Les réglages globaux s’appliquent aux deux copies.")
        self.show("512 canaux", "Choisir l’univers et l’instant à comparer. Aucune commande ne part vers la scène.")

    def run(self, *_):
        if self.closed or self.pending:
            return
        if not self.valid():
            self.refresh_context()
            return
        self.report = None
        try:
            q = self.request_class(next(TAGS), self.plan, self.view(), self.blind)
            request = q.command()
        except ValueError as exc:
            self.show("Saisie à vérifier", str(exc), ERROR)
            return
        self.pending = q
        self.deadline = time.monotonic()+DEADLINE
        self.timer = self.win.after(DEADLINE*1000, self.expire)
        self.show("Calcul en cours…", "Relecture du spectacle et comparaison des canaux.")
        self.owner.desk.dispatch(request)

    def expire(self):
        if not self.closed and self.pending:
            self.retire()
            self.show("Comparaison interrompue", "Délai dépassé. Lancer une nouvelle comparaison.", ERROR)

    def receive_diff(self, message):
        q = self.pending
        if not q or self.closed:
            return
        if not message.startswith((f"OK {q.name} #{q.tag} ", f"ERR {q.name} #{q.tag} ")):
            return
        if not self.valid():
            self.refresh_context()
            return
        if time.monotonic() >= self.deadline:
            self.expire()
            return
        self.retire()
        if message.startswith("ERR "):
            self.refused(message)
            return
        try:
            if q.view != self.view():
                raise ValueError("Réglages modifiés.")
            self.report = frame = q.parse(message)
        except ValueError as exc:
            self.show("Comparaison interrompue", str(exc), ERROR)
            return
        where = f"U{q.view.universe}   ·   {q.view.ms} ms"
        self.selected = frame.changes[0] if frame.changes else 1
        if frame.before is None or frame.after is None:
            missing = "avant" if frame.before is None else "après"
            self.show(f"{where}   ·   Cue absente {missing}",
                      "Une seule trame disponible. Le tiret indique une valeur absente. Aucun écart calculé.", GOLD)
        else:
            total = len(frame.changes)
            count_text = "1 canal modifié" if total == 1 else f"{total} canaux modifiés"
            self.show(f"{where}   ·   {count_text}" if total else f"{where}   ·   Trames identiques",
                      "Choisir une case ou utiliser les flèches pour lire ses valeurs. Les écarts portent sur les octets."
                      if total else "Aucun écart sur ces 512 octets à cet instant. Vérifier aussi les autres univers et les actions sans effet DMX immédiat.",
                      LIVE if total else GOLD)

    def select(self, n):
        if self.report and 1 <= n <= 512:
            self.selected = n
            self.draw()

    def jump(self, step):
        if self.report:
            self.select(self.report.move(self.selected, step))

    def bounds(self):
        return 42, 19, max(1, self.map.winfo_width()-48)/COLUMNS, max(1, self.map.winfo_height()-25)/LINES

    def pick(self, event):
        if not self.report:
            return
        self.map.focus_set()
        x, y, w, h = self.bounds()
        c, r = int((event.x-x)//w), int((event.y-y)//h)
        if 0 <= c < COLUMNS and 0 <= r < LINES:
            self.select(r*COLUMNS+c+1)

    def draw(self, *_):
        if self.closed:
            return
        canvas, frame = self.map, self.report
        canvas.delete("all")
        self.readout.configure(text="Canal     —         Avant     —         Après     —         Écart     —")
        if canvas.winfo_width() < 80 or canvas.winfo_height() < 64:
            return
        x, y, w, h = self.bounds()
        font = ("Helvetica", -11, "bold")
        for col in range(COLUMNS):
            canvas.create_text(x+w*(col+.5), 10, text=f"+{col}", fill=DIM, font=font)
        for line in range(LINES):
            canvas.create_text(x-8, y+h*(line+.5), text=f"{line*COLUMNS+1:03}",
                               fill=INK, anchor="e", font=font)
        for i in range(512):
            a, b, delta = frame.values(i+1) if frame else (None, None, None)
            left, top = x+w*(i % COLUMNS), y+h*(i//COLUMNS)
            active = bool(frame and i+1 == self.selected)
            fill = HIGHER if delta and delta > 0 else LOWER if delta else EDGE if a or b else PANEL
            canvas.create_rectangle(left+1, top+1, left+w-1, top+h-1, fill=fill,
                                    outline=INK if active else "", width=2)
            if delta:
                canvas.create_text(left+w/2, top+h/2, text="+" if delta > 0 else "−", fill=BG, font=font)
            if active:
                before = "—" if a is None else str(a)
                after = "—" if b is None else str(b)
                change = "—" if delta is None else f"{delta:+d}" if delta else "0"
                self.readout.configure(text=f"Canal {i+1:03}      Avant  {before}      Après  {after}      Écart  {change}")

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(destroy=False)

    def close(self, *_, destroy=True):
        if self.closed:
            return
        self.closed = True
        self.retire()
        if self.owner.dialog is self:
            self.owner.dialog = None
        if destroy:
            self.win.destroy()
        if not self.owner.closed:
            self.owner._enable()
