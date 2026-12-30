"""Repérage et maintien. Une proposition locale n'est pas une commande de sortie."""
from itertools import count
import math
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import BG, PANEL, FIELD, EDGE, INK, DIM, ERROR, GOLD, LIVE, desktop_metrics, edited, watch_write
    from .midi_ports import REPLACEMENTS, enable, fields, visible
    from .parts import number
    from .patchbay import table
    from .profiles import ATTRIBUTES
else:
    from gridview import BG, PANEL, FIELD, EDGE, INK, DIM, ERROR, GOLD, LIVE, desktop_metrics, edited, watch_write
    from midi_ports import REPLACEMENTS, enable, fields, visible
    from parts import number
    from patchbay import table
    from profiles import ATTRIBUTES

TAGS = count(1)
BOUND, MAX, FULL = 1 << 62, 2**64-1, 65535
POLL, TIMEOUT, FRESH, REVIEW = .5, 3., 30., 15.
KEYS = ("revision", "generation", "blind", "selected", "ids", "target", "high", "low", "color",
        "left_ms", "parked")
TARGETS, CAPACITY = 256, 512
ACTIONS = {"HIGHLIGHT": "Repérage", "PARK": "Maintien", "REMOVE": "Retrait individuel",
           "UNPARK": "Retrait sur sélection", "CLEAR": "Libération générale"}
NOTICES = {"HIGHLIGHT": "Repérage accepté.", "PARK": "Maintien actif. Ces niveaux temporaires ne sont pas sauvegardés.",
           "REMOVE": "Maintien retiré.", "UNPARK": "Attribut libéré sur la sélection.",
           "CLEAR": "Maintiens et repérage libérés.", "OFF": "Repérage arrêté. Maintiens conservés."}


class Park(NamedTuple):
    ident: int
    attr: str
    level: int

    @property
    def key(self):
        return self.ident, self.attr


class State(NamedTuple):
    tag: int
    revision: int
    generation: int
    blind: bool
    selected: int
    ids: tuple
    target: int | str | None
    high: int | None
    low: int | str | None
    color: str | None
    left_ms: int
    parked: tuple

    @property
    def active(self):
        return self.target is not None

    @property
    def program(self):
        return self.revision, self.blind, self.selected, self.ids

    @property
    def light(self):
        return self.target, self.high, self.low, self.color

    @property
    def context(self):
        # L’écoulement du temps et les numéros de lecture ne changent pas la commande.
        return self.program, self.generation, self.light, self.parked

    @property
    def levels(self):
        return {p.key: p.level for p in self.parked}


def parse_override(message):
    """Valider la réponse entière avant de présenter un appareil ou un niveau."""
    try:
        if (not isinstance(message, str) or len(message) > 16384 or not message.isascii()
                or not message.isprintable()):
            raise ValueError
        ok, verb, tag, *words = message.split(" ")
        if (ok,verb) != ("OK","OVERRIDE") or not tag.startswith("#"):
            raise ValueError
        request = number(tag[1:], "Requête", 1, MAX)
        rev, gen, blind, size, ids, target, high, low, color, left, holds = fields(words[:len(KEYS)], KEYS)
        revision = number(rev, "Révision", 0, MAX)
        generation = number(gen, "Génération", 0, MAX)
        blind = bool(number(blind, "Aveugle", 0, 1))
        size = number(size, "Effectif", 0)
        ids = () if ids == "-" else tuple(number(i, "ID") for i in ids.split(","))
        if len(ids) != (size if size <= TARGETS else 0) or len(set(ids)) != len(ids):
            raise ValueError
        left = number(left, "Durée restante", 0, 60000)
        if not left:
            if (target, high, low, color) != ("-",)*4:
                raise ValueError
            target = high = low = color = None
        else:
            target = "ALL" if target == "ALL" else number(target, "Cible")
            if blind or not ids or (target != "ALL" and target not in ids) or color not in ("DIM","RGB"):
                raise ValueError
            high = number(high, "Niveau haut", 0)
            low = "KEEP" if low == "KEEP" else number(low, "Niveau bas", 0, high)
        body = words[len(KEYS):]
        if (len(body) != number(holds, "Maintiens", 0, CAPACITY)
                or not generation and (left or body)):
            raise ValueError
        parked = []
        for token in body:
            fixture, attr, value = token.split("@")
            row = Park(number(fixture, "ID"), attr, number(value, "Maintien", 0))
            if attr not in ATTRIBUTES or (parked and parked[-1].key >= row.key):
                raise ValueError
            parked.append(row)
        return State(request, revision, generation, blind, size, ids, target, high, low, color, left, tuple(parked))
    except ValueError:
        raise ValueError("Relevé de repérage et de maintien incomplet ou incohérent.") from None


def percent(level):
    return f"{100*level/FULL:.1f}".replace(".", ",")+" %"


def target_name(target):
    return "Tous les ID" if target == "ALL" else f"ID {target}"


def names(ids, limit=6):
    first = ", ".join(str(i) for i in ids[:limit])
    return first if len(ids) <= limit else first+f"… ({len(ids)} ID)"


def light_description(target, high, low, color):
    value = f"DIM {high}" + (" + R V B à 65535" if color == "RGB" else "")
    rest = "autres DIM inchangés" if low == "KEEP" else f"autres DIM à {low}"
    return value if target == "ALL" else f"{value}   ·   {rest}"


class Choice(NamedTuple):
    op: str
    args: tuple
    keys: tuple
    question: str

    @property
    def command(self):
        return " ".join(map(str, (self.op, *self.args)))

    def matches(self, before, after):
        """Une écriture acquittée ne doit modifier que la cible annoncée."""
        if before.program != after.program or after.generation != min(MAX, before.generation+1):
            return False
        if self.op == "HIGHLIGHT":
            return (after.light == self.args[:4] and after.left_ms <= self.args[4]
                    and before.parked == after.parked)
        if self.op == "CLEAR":
            return not after.active and not after.parked
        if before.light != after.light or before.left_ms < after.left_ms:
            return False
        levels, result = before.levels, after.levels
        if self.op == "PARK":
            value = self.args[1]
            for key in self.keys:
                if key not in result:
                    return False
                levels[key] = result[key] if value == "HOLD" else value
        else:
            for key in self.keys:
                del levels[key]
        return levels == result


def proposal(s, op, form, picked=None):
    """Les seules données interpolées dans le protocole sont vérifiées ici."""
    if op not in ACTIONS or (s.generation == MAX and op in ("PARK", "HIGHLIGHT")):
        raise ValueError("Opération indisponible. Vérifier la génération et la commande.")
    levels = s.levels
    release = "Le retour au mélange peut changer immédiatement les niveaux ou la position."
    if op == "CLEAR":
        if not s.parked:
            raise ValueError("Aucun maintien. Utiliser l’arrêt du repérage si nécessaire.")
        count = "le seul maintien" if len(levels) == 1 else f"les {len(levels)} maintiens"
        return Choice(op, (), tuple(levels),
                      f"Libérer {count} du spectacle et arrêter le repérage ? {release}")
    if op == "REMOVE":
        if picked not in levels:
            raise ValueError("Choisir dans le tableau le maintien à retirer.")
        ident, attr = picked
        return Choice(op, picked, (picked,),
                      f"Retirer le maintien de l’ID {ident} sur {attr} à {levels[picked]} ? {release}")
    if s.blind:
        raise ValueError("Programmeur aveugle. Seuls l’arrêt, le retrait individuel et la libération générale sont permis.")
    if not s.ids:
        if s.selected:
            raise ValueError("Plus de 256 ID. Réduire la sélection dans le programmeur.")
        raise ValueError("Sélectionner des ID dans le programmeur direct.")
    if op == "HIGHLIGHT":
        raw = form["target"]
        target = "ALL" if raw == "ALL" else number(raw, "ID de repérage")
        if target != "ALL" and target not in s.ids:
            raise ValueError("Choisir un ID de la sélection actuelle.")
        high = number(form["high"], "Haut", 0)
        low = "KEEP" if form["low"] == "KEEP" else number(form["low"], "Bas", 0)
        if low != "KEEP" and low > high:
            raise ValueError("Le niveau bas doit être inférieur ou égal au niveau haut.")
        color = form["color"]
        if color not in ("DIM","RGB"):
            raise ValueError("Choisir DIM ou RGB.")
        ms = number(form["ms"], "Durée en ms", 1000, 60000)
        args = target, high, low, color, ms
        who = f"{len(s.ids)} ID" if target == "ALL" else f"ID {target}, rang {s.ids.index(target)+1}"
        action = "Remplacer le repérage" if s.active else "Repérer"
        message = (f"{action} sur {who} pendant {ms} ms ? {light_description(*args[:4])}. "
                   "Effet immédiat puis retour au mélange. Les maintiens restent prioritaires.")
        return Choice(op, args, (), message)
    attr = form["attr"]
    if attr not in ATTRIBUTES:
        raise ValueError("Choisir un attribut de la liste.")
    keys = tuple((ident, attr) for ident in s.ids)
    existing = tuple(k for k in keys if k in levels)
    if op == "UNPARK":
        if not existing:
            raise ValueError(f"Aucun maintien {attr} dans cette sélection.")
        return Choice(op, (attr,), existing,
                      f"Libérer {attr} sur les ID {names([k[0] for k in existing])} ? {release}")
    if existing:
        raise ValueError(f"ID {existing[0][0]} déjà maintenu sur {attr}. Retirer ce maintien avant tout remplacement.")
    if len(levels)+len(keys) > CAPACITY:
        raise ValueError("Le lot dépasserait les 512 maintiens. Réduire la sélection ou libérer des attributs.")
    if form["value"] == "HOLD":
        if s.active:
            raise ValueError("Arrêter le repérage avant une capture HOLD.")
        value = "HOLD"
        verb = "Capturer les niveaux logiques à l’exécution et maintenir"
    else:
        value = number(form["value"], "Valeur à maintenir", 0)
        verb = f"Imposer {value} ({percent(value)}) sur"
    return Choice(op, (attr,value), keys,
                  f"{verb} {attr} pour les ID {names(s.ids)} ? Priorité sur SUPER, le programmeur et le repérage. "
                  "Risque de variation ou de mouvement immédiat.")


class Review(NamedTuple):
    choice: Choice
    before: State
    expires: float


class Request(NamedTuple):
    tag: int
    op: str
    sent: float
    before: State | None = None
    choice: Choice | None = None
    poll: bool = False


def label(parent, text="", fg=DIM, size=14, **options):
    return tk.Label(parent, text=text, fg=fg, bg=parent["bg"], font=("Helvetica", -size, "bold"),
                    anchor="w", justify="left", **options)


def line(parent):
    strip = tk.Frame(parent, bg=parent["bg"])
    strip.pack(fill="x", pady=1)
    return strip


def button(parent, text, action, side="left", height=43):
    item = ttk.Button(parent, text=text, command=action, style="Override.TButton", width=0)
    item.pack(side=side, padx=2, ipady=max(0, (height-item.winfo_reqheight()+1)//2),
              ipadx=max(0, (48-item.winfo_reqwidth()+1)//2))
    return item


class Overrides:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=6)
        win.title("GrandFA   /   Repérage et maintien")
        width = max(920, min(1100, win.winfo_screenwidth()-42))
        height = max(582, min(724, win.winfo_screenheight()-92))
        win.geometry(f"{width}x{height}")
        win.minsize(920, 582)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.cancel)
        win.bind("<Unmap>", self.hidden, add="+")
        win.bind("<Deactivate>", self.hidden, add="+")
        win.bind("<Destroy>", self.destroyed, add="+")
        self.closed = self.loading = self.stale = False
        self.process = self.view = self.pending = self.review = self.timer = None
        self.last_sent = self.next_poll = self.light_end = self.light_span = 0.
        self.revision_floor = 0
        self.last_tag = 0
        self.picked = None
        self.form = {k: tk.StringVar(win,v) for k,v in {
            "target": "ALL", "high": "32768", "low": "KEEP", "color": "DIM",
            "ms": "3000", "attr": "DIM", "value": "HOLD"}.items()}
        self.inputs = {}
        self.build()
        for name, v in self.form.items():
            watch_write(win,v,lambda *_, field=name: self.changed(field))
        self.refresh()
        self.schedule()

    def build(self):
        style = ttk.Style(self.win)
        style.configure("Override.TButton", font=("Helvetica",-14,"bold"), padding=(4,4))
        style.configure("Override.Treeview", rowheight=40, font=("Helvetica",-14))
        style.configure("Override.Treeview.Heading", font=("Helvetica",-13,"bold"))
        header = line(self.win)
        label(header, "Repérage et maintien", INK, 21).pack(side="left",padx=(0,14))
        self.mode = label(header, "Lecture…", LIVE, 15)
        self.mode.pack(side="left")
        stop = tk.Frame(header, bg="#8d3946", pady=2, padx=1)
        stop.pack(side="right", padx=(6,0))
        self.stop_button = button(stop, "Arrêter le repérage", self.off, height=45)
        self.reload_button = button(header, "Relire", self.refresh, "right", 45)
        self.state = label(header, size=13, width=1)
        self.state.pack(side="left",fill="x",expand=True,padx=8)
        meter = tk.Frame(self.win, bg=FIELD, padx=10, pady=5)
        meter.pack(fill="x",pady=4)
        self.dot = tk.Canvas(meter, width=32, height=48, highlightthickness=0, bg=FIELD)
        self.dot.pack(side="left",padx=(0,6))
        self.time = label(meter, "—", INK, 28, width=7)
        self.time.pack(side="left",padx=(0,6))
        readout = tk.Frame(meter, bg=FIELD)
        readout.pack(side="left",fill="both",expand=True)
        self.running = label(readout,"État inconnu",GOLD,17,width=1)
        self.running.pack(fill="x")
        self.summary = label(readout,width=1)
        self.summary.pack(fill="x")
        self.gauge = tk.Canvas(readout, height=5, width=100, highlightthickness=0, bg=EDGE)
        self.gauge.pack(fill="x",pady=(4,1))
        self.gauge.bind("<Configure>",self.clock)

        note = tk.Frame(self.win,bg=BG)
        note.pack(side="bottom",fill="x")
        self.version = label(note,size=12,width=1)
        self.version.pack(side="left",fill="x",expand=True)
        label(note, "Fermer conserve les maintiens et laisse finir le repérage.", DIM, 12).pack(side="right")
        self.footer = tk.Frame(self.win, bg=FIELD, padx=9, pady=5)
        self.footer.pack(side="bottom", fill="x", pady=(5,0))
        self.confirm_button = button(self.footer, "Confirmer", self.confirm, "right", 48)
        self.cancel_button = button(self.footer, "Annuler", self.cancel, "right", 48)
        self.cancel_button.configure(default="active")
        self.notice = label(self.footer, width=1, height=4, wraplength=630)
        self.notice.pack(fill="x",expand=True,padx=(0,6))
        body = tk.Frame(self.win,bg=BG)
        body.pack(fill="both",expand=True,pady=(2,0))
        body.columnconfigure((0,1),weight=1,uniform="overview")
        body.rowconfigure(0,weight=1)
        left, right = [tk.Frame(body,bg=PANEL,padx=8,pady=5) for _ in range(2)]
        left.grid(row=0,column=0,sticky="nsew",padx=(0,4))
        right.grid(row=0,column=1,sticky="nsew",padx=(4,0))
        self.selection = label(left,"Sélection   ·   —",INK,16,width=1)
        self.selection.pack(fill="x")
        self.holds = label(right,"Maintiens   ·   —",INK,16,width=1)
        self.holds.pack(fill="x")
        left_form = tk.Frame(left,bg=PANEL)
        left_form.pack(side="bottom",fill="x",pady=(4,0))
        row = line(left_form)
        self.target_label = label(row,"Cible",LIVE,15,width=12)
        self.target_label.pack(side="left")
        self.all_button = button(row,"Tous",self.all_targets)
        self.field(row,"Couleur","color",5,("DIM","RGB"),True)
        row = line(left_form)
        self.field(row,"Haut","high",6)
        self.field(row,"Bas","low",6,("KEEP","0","16384","32768","65535"))
        self.field(row,"ms","ms",6)
        row = line(left_form)
        self.highlight_button = button(row,"Repérer…",lambda: self.prepare("HIGHLIGHT"),"right",46)
        label(row,"KEEP laisse les autres DIM inchangés.\nRGB force R, V et B à 65535.",size=13).pack(side="left")
        right_form = tk.Frame(right,bg=PANEL)
        right_form.pack(side="bottom",fill="x",pady=(4,0))
        row = line(right_form)
        self.field(row,"Attribut","attr",10,ATTRIBUTES,True)
        self.field(row,"Valeur","value",6,("HOLD","0","16384","32768","65535"))
        row = line(right_form)
        self.park_button = button(row,"Maintenir…",lambda: self.prepare("PARK"))
        self.unpark_button = button(row,"Libérer sur sélection…",lambda: self.prepare("UNPARK"))
        row = line(right_form)
        self.remove_button = button(row,"Retirer la ligne…",lambda: self.prepare("REMOVE"), height=46)
        self.clear_button = button(row,"Tout libérer…",lambda: self.prepare("CLEAR"),"right",46)

        self.id_note = label(left,"Choisir une ligne pour cibler cet ID.",width=1,height=2,size=13,wraplength=400)
        self.id_note.pack(side="bottom",fill="x")
        self.hold_note = label(right, width=1, height=2, size=13, wraplength=400)
        self.hold_note.pack(side="bottom",fill="x")
        self.ids = self.table(left, (("rank","Rang",55),("id","ID",61),("role","Repérage DIM",125),
                                     ("park","Maintiens",121)))
        self.ids.tag_configure("high", foreground=INK,background="#7a5022")
        self.ids.tag_configure("low", foreground=INK,background="#27485c")
        self.ids.tag_configure("blocked", foreground=INK,background="#763544")
        self.ids.bind("<<TreeviewSelect>>",self.select)
        self.parked = self.table(right,(("id","ID",68),("attr","Attribut",112),("level","Brut",88),
                                        ("percent","Échelle",88)))
        self.parked.tag_configure("held",foreground=INK,background="#553763")
        self.parked.bind("<<TreeviewSelect>>",self.choose)

    def field(self, strip, name, key, width, options=(), fixed=False):
        label(strip,name).pack(side="left",padx=(2,4))
        kw = dict(textvariable=self.form[key], width=width, font=("Helvetica",-15), justify="center")
        if options:
            w = ttk.Combobox(strip,values=options,state="readonly" if fixed else "normal",**kw)
        else:
            w = ttk.Entry(strip,**kw)
        w.pack(side="left",padx=(0,5),ipady=max(0,(40-w.winfo_reqheight())//2))
        self.inputs[key] = (w,fixed)

    def table(self, parent, columns):
        frame = tk.Frame(parent,bg=PANEL)
        frame.pack(fill="both",expand=True,pady=3)
        return table(frame,columns,style="Override.Treeview",height=2,selectmode="browse")

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.desk.proc is self.process and self.process.poll() is None)

    def busy(self):
        return bool(self.pending and not self.pending.poll)

    def ready(self):
        return (not self.busy() and not self.stale and self.view is not None and self.connected()
                and time.monotonic() < self.last_sent+FRESH
                and (not self.view.active or time.monotonic() < self.light_end))

    def say(self,text,color=DIM):
        if not self.closed:
            self.notice.configure(text=text,fg=color)

    def form_values(self):
        return {k:v.get() for k,v in self.form.items()}

    def all_targets(self):
        if self.ready() and not self.review and self.view.ids:
            self.form["target"].set("ALL")
            self.ids.selection_remove(*self.ids.selection())

    def select(self,_=None):
        selected = self.ids.selection()
        if self.loading or self.closed or not selected:
            return
        if self.form["target"].get() != selected[0]:
            self.form["target"].set(selected[0])

    def pick(self,ident,attr):
        if self.closed or not self.view or (ident,attr) not in self.view.levels:
            return False
        key = f"{ident}:{attr}"
        self.parked.selection_set(key)
        self.parked.focus(key)
        self.parked.see(key)
        self.choose()
        return True

    def choose(self,_=None):
        if self.loading or self.closed:
            return
        row = self.parked.selection()
        key = None
        if row:
            raw,attr = row[0].split(":")
            key = int(raw),attr
        if key != self.picked:
            self.picked = key
            self.changed()

    def changed(self,field=None):
        if not self.loading and not self.closed:
            self.cancel()
            if field == "target":
                ident = self.form["target"].get()
                if re.fullmatch("[1-9][0-9]{0,4}",ident) and self.ids.exists(ident):
                    if self.ids.selection() != (ident,):
                        self.ids.selection_set(ident)
                        self.ids.focus(ident)
                        self.ids.see(ident)
                elif self.ids.selection():
                    self.ids.selection_remove(*self.ids.selection())
            self.controls()

    def controls(self):
        if self.closed:
            return
        s = self.view
        operational = bool(self.ready() and not self.review)
        selection = bool(operational and s.ids and not s.blind)
        enable(self.stop_button,self.connected() and not (self.pending and self.pending.op == "OFF"))
        enable(self.reload_button,not self.busy() and not self.review)
        for w,fixed in self.inputs.values():
            w.configure(state=("readonly" if fixed else "normal") if selection else "disabled")
        enable(self.all_button,selection)
        enable(self.highlight_button,selection)
        enable(self.park_button,selection)
        enable(self.unpark_button,selection and s.parked)
        enable(self.remove_button, operational and self.picked is not None)
        enable(self.clear_button,operational and s.parked)
        enable(self.confirm_button, self.review and self.valid(self.review))
        enable(self.cancel_button, self.review)
        raw = self.form["target"].get()
        try:
            target = "ALL" if raw == "ALL" else number(raw,"ID")
            title = target_name(target) if s and s.ids and (target == "ALL" or target in s.ids) else "Cible —"
        except ValueError:
            title = "Cible invalide"
        self.target_label.configure(text=title)
        if self.stale:
            text,color = "À relire",ERROR
        elif self.busy():
            text,color = ("Lecture…" if self.pending.op == "VIEW" else "Réponse attendue…"),GOLD
        elif self.review:
            text,color = "Confirmation en attente",GOLD
        elif s:
            text,color = ("Suivi du repérage" if s.active else "Dernier relevé"),LIVE
        else:
            text,color = "État inconnu",GOLD
        self.state.configure(text=text,fg=color)
        held = s.levels.get(self.picked) if s and self.picked else None
        if held is not None:
            extra = f"ID {self.picked[0]}   ·   {self.picked[1]}   ·   {held}   ·   {percent(held)}"
        else:
            extra = "HOLD capture le niveau logique de chaque ID."
        self.hold_note.configure(text=extra+"\nNiveau brut de 0 à 65535, avant masters et calibration.")

    def show_tables(self,s):
        self.loading = True
        self.ids.delete(*self.ids.get_children())
        self.parked.delete(*self.parked.get_children())
        record = {}
        for p in s.parked:
            record.setdefault(p.ident,[]).append(p.attr)
            key = f"{p.ident}:{p.attr}"
            self.parked.insert("","end",iid=key,values=(p.ident,p.attr,p.level,percent(p.level)),tags=("held",))
        if self.picked and self.picked in s.levels:
            self.parked.selection_set(f"{self.picked[0]}:{self.picked[1]}")
        else:
            self.picked = None
        for rank,ident in enumerate(s.ids,1):
            role,tag = "—",None
            held = record.get(ident,[])
            if s.active:
                bright = s.target in ("ALL",ident)
                if bright:
                    role,tag = f"Haut {s.high}","high"
                elif s.low != "KEEP":
                    role,tag = f"Bas {s.low}","low"
                if tag and "DIM" in held:
                    role,tag = "Priorité maintien","blocked"
                elif bright and s.color == "RGB" and set(held).intersection("RGB"):
                    tag = "blocked"
            traits = ", ".join(held) if held else "—"
            if len(traits)>14:
                traits = f"{len(held)} attributs"
            self.ids.insert("","end",iid=str(ident),values=(rank,ident,role,traits),tags=(tag,) if tag else ())
        target = self.form["target"].get()
        if re.fullmatch("[1-9][0-9]{0,4}",target) and self.ids.exists(target):
            self.ids.selection_set(target)
            self.ids.focus(target)
            self.ids.see(target)
        self.loading = False

    def clock(self,_event=None):
        if self.closed:
            return
        s = self.view
        if not s or self.stale:
            text,tint,ratio = "—", ERROR, 0
        elif not s.active:
            text,tint,ratio = "—",DIM,0
        else:
            remaining = max(0, self.light_end-time.monotonic())
            # Estimation prudente depuis l'envoi de la demande, sans prétendre
            # connaître la latence aller. Le moteur seul confirme l'extinction.
            tenths = math.ceil(remaining*10-1e-8)
            text = f"{tenths//10},{tenths%10} s" if tenths else "Fin ?"
            tint = GOLD if tenths > 10 else ERROR
            ratio = min(1,remaining/max(self.light_span,.001))
        self.time.configure(text=text,fg=tint)
        self.gauge.delete("all")
        if ratio:
            self.gauge.create_rectangle(0,0,ratio*self.gauge.winfo_width(),5,fill=tint,outline="")

    def show(self):
        s = self.view
        self.dot.delete("all")
        if self.stale or not s:
            self.mode.configure(text="—",fg=DIM)
            self.version.configure(text="Aucun relevé utilisable.")
            self.selection.configure(text="Sélection   ·   —")
            self.holds.configure(text="Maintiens   ·   —")
            self.ids.delete(*self.ids.get_children())
            self.parked.delete(*self.parked.get_children())
            self.picked = None
            self.id_note.configure(text="Attendre un relevé valide avant toute modification.",fg=DIM)
            self.running.configure(text="État du repérage inconnu",fg=ERROR if self.stale else GOLD)
            self.summary.configure(text="L’arrêt du repérage reste indépendant de la lecture.")
            tint = ERROR if self.stale else GOLD
        else:
            self.mode.configure(text="AVEUGLE" if s.blind else "DIRECT",fg=GOLD if s.blind else LIVE)
            self.version.configure(text=f"Révision {s.revision}   ·   Génération {s.generation}")
            self.selection.configure(text=f"Sélection   ·   {s.selected} ID")
            self.holds.configure(text=f"Maintiens prioritaires   ·   {len(s.parked)} / 512",
                                 fg=GOLD if s.parked else INK)
            if s.blind:
                hint = "Aveugle. Seuls les retraits individuels ou globaux et l’arrêt restent disponibles."
            elif s.selected > TARGETS:
                hint = "Plus de 256 ID. Réduire la sélection directe dans le programmeur."
            elif not s.ids:
                hint = "Aucun ID. Sélectionner les appareils depuis le programmeur direct."
            else:
                hint = "Choisir une ligne ou Tous. Durée de 1000 à 60000 ms. Attributs vérifiés par le moteur."
            self.id_note.configure(text=hint,fg=DIM if s.ids and not s.blind else GOLD)
            if s.active:
                tint = GOLD
                self.running.configure(text=f"Repérage actif   ·   {target_name(s.target)}   ·   temps restant estimé",
                                       fg=tint)
                self.summary.configure(text=light_description(*s.light))
                if s.color == "RGB":
                    for index,color in enumerate((ERROR,LIVE,"#6daaf6")):
                        x = 2+index*10
                        self.dot.create_oval(x,34,x+8,42,fill=color,outline="")
            else:
                tint = LIVE
                self.running.configure(text="Repérage arrêté",fg=INK)
                self.summary.configure(text="Les maintiens restent prioritaires sur le programmeur et les séquences.")
        self.dot.create_oval(6,8,26,28,fill=tint,outline="")
        self.clock()
        self.controls()

    def prepare(self,op):
        if self.closed or self.review:
            return False
        if not self.ready():
            self.say("Relire les niveaux ou attendre la réponse avant de préparer une intervention.",GOLD)
            return False
        try:
            choice = proposal(self.view,op,self.form_values(),self.picked)
        except ValueError as exc:
            self.say(str(exc),ERROR)
            return False
        self.review = Review(choice,self.view,time.monotonic()+REVIEW)
        self.say(choice.question,GOLD)
        self.controls()
        self.cancel_button.focus_set()
        return True

    def valid(self,review):
        if (self.review is not review or not self.ready() or self.view.context != review.before.context
                or time.monotonic() >= review.expires):
            return False
        # Les notifications Treeview peuvent arriver après le geste qui change
        # la sélection. Vérifier aussi les lignes réellement surlignées.
        if review.choice.op == "REMOVE":
            ident,attr = review.choice.args
            if self.parked.selection() != (f"{ident}:{attr}",):
                return False
        if review.choice.op == "HIGHLIGHT":
            target = review.choice.args[0]
            if self.ids.selection() != (() if target == "ALL" else (str(target),)):
                return False
        try:
            return review.choice == proposal(self.view,review.choice.op,self.form_values(),self.picked)
        except ValueError:
            return False

    def confirm(self):
        review = self.review
        if not review or self.closed:
            return False
        if not self.valid(review):
            self.cancel()
            self.say("La proposition a expiré ou la sélection a changé. Relire avant de recommencer.",GOLD)
            return False
        self.review = None
        self.say("Attente du moteur. L’arrêt du seul repérage reste disponible.",GOLD)
        return self.send(review.choice.op, review.choice)

    def cancel(self,_event=None):
        if self.review and not self.closed:
            self.review = None
            self.say("Proposition retirée. Aucun ordre envoyé.")
            self.controls()

    def hidden(self,event):
        if event.widget is self.win:
            self.cancel()

    def off(self):
        """Prioritaire même sur un ordre en vol. Son accusé antérieur sera ignoré."""
        if self.closed or (self.pending and self.pending.op == "OFF"):
            return False
        self.review = None
        self.say("Arrêt du repérage demandé. Les maintiens ne sont pas retirés.",GOLD)
        return self.send("OFF")

    def refresh(self):
        if self.closed:
            return False
        if self.process is not self.desk.proc:
            self.process = self.desk.proc
            self.view = self.pending = self.review = None
            self.stale = False
            self.revision_floor = 0
            self.show()
        if self.busy():
            return False
        self.review = None
        self.say("Lecture de la sélection et des maintiens…")
        return self.send("VIEW")

    def send(self,op,choice=None,poll=False):
        if choice is None and op not in ("VIEW","OFF"):
            return False
        if not self.connected():
            self.fail("Moteur déconnecté ou remplacé. Relire avant toute intervention.")
            return False
        tag = next(TAGS)
        if tag >= BOUND:
            self.fail("Numéros de requête épuisés. Rouvrir le pupitre.")
            return False
        self.last_tag = tag
        body = op if choice is None else f"{self.view.revision} {self.view.generation} {choice.command}"
        now = time.monotonic()
        self.pending = Request(tag,op,now,self.view,choice,poll)
        self.next_poll = now+POLL
        if not poll:
            self.controls()
        self.desk.dispatch(f"OVERRIDE {tag} {body}")
        return True

    def fail(self,message):
        if self.closed:
            return
        self.stale = True
        self.pending = self.review = None
        self.show()
        self.say(message,ERROR)

    def schedule(self):
        if not self.closed and self.timer is None:
            self.timer = self.win.after(100,self.tick)

    def tick(self):
        self.timer = None
        if self.closed:
            return
        now = time.monotonic()
        if not self.connected():
            if self.pending or not self.stale:
                self.fail("Liaison perdue. État inconnu. Relire après reconnexion.")
        elif self.pending and now >= self.pending.sent+TIMEOUT:
            self.fail("Aucune réponse. Relire pour vérifier l’état. Aucune commande ne sera répétée.")
        elif not self.stale and self.view:
            if self.review and not self.valid(self.review):
                self.cancel()
                self.say("Confirmation expirée. Reprendre la proposition si nécessaire.",GOLD)
            if self.view.active:
                self.clock()
                if now >= self.light_end:
                    self.controls()
                if not self.pending and now >= self.next_poll:
                    self.send("VIEW",poll=True)
            elif now >= self.last_sent+FRESH and not self.pending:
                self.fail("Dernier relevé trop ancien. Utiliser Relire avant une intervention.")
        self.schedule()

    def accept(self,request,s):
        before = request.before
        if s.revision < self.revision_floor:
            raise ValueError("Révision périmée. Relire les maintiens.")
        if before and s.revision == before.revision:
            if (s.program != before.program or s.generation < before.generation
                    or (s.generation == before.generation and s.generation != MAX
                        and (s.context != before.context or s.left_ms > before.left_ms))):
                raise ValueError("État incohérent pour cette révision. Relire les maintiens.")
        if request.op == "OFF" and s.active:
            raise ValueError("L’arrêt du repérage n’a pas été confirmé. Vérifier les niveaux.")
        if request.choice and not request.choice.matches(before,s):
            raise ValueError("Réponse différente de l’action demandée. Vérifier les niveaux avant de continuer.")
        same = bool(before and before.context == s.context)
        if self.review and not same:
            self.cancel()
            self.say("État modifié pendant la confirmation. Aucun nouvel ordre envoyé.",GOLD)
        if not before or s.program != before.program:
            self.loading = True
            self.form["target"].set(s.ids[0] if s.ids else "ALL")
            self.loading = False
            self.picked = None
        rebuild = not same or self.stale
        self.view = s
        self.stale = False
        self.last_sent = request.sent
        self.revision_floor = s.revision
        self.light_end = request.sent+s.left_ms/1000
        if (not before or not s.active or before.light != s.light or s.left_ms > before.left_ms
                or request.op == "HIGHLIGHT" or not self.light_span):
            self.light_span = s.left_ms/1000
        if rebuild:
            self.show_tables(s)
        self.show()
        if request.op != "VIEW":
            self.say(NOTICES[request.op],LIVE)
        elif not request.poll:
            self.say("Le repérage agit sur la cible de gauche. Maintenir s’applique à toute la sélection. "
                     "HOLD capture au moment de la commande, avant masters et calibration.")
        elif before and before.active and not s.active:
            self.say("Repérage terminé. Le moteur confirme le retour au mélange sous les maintiens éventuels.")

    def receive(self,msg):
        if self.closed or self.desk.closing:
            return False
        prefix = re.match(r"^(OK|ERR) OVERRIDE(?= |$)",msg)
        if not prefix:
            self.external(msg)
            return False
        tag = re.match(r"^(OK|ERR) OVERRIDE #([1-9][0-9]{0,19})(?= |$)",msg)
        if not tag or int(tag[2]) > MAX:
            self.fail("Réponse non identifiée. Vérifier le repérage et les maintiens.")
            return True
        ident = int(tag[2])
        request = self.pending
        if not request or request.tag != ident:
            # Les acquittements de nos requêtes déjà retirées, y compris à la
            # réouverture, n’appartiennent plus au relevé en cours.
            if ident > self.last_tag and prefix[1] == "OK":
                self.fail("Repérage ou maintiens modifiés ailleurs. Relire avant de continuer.")
            return True
        self.pending = None
        if not self.connected() or time.monotonic() >= request.sent+TIMEOUT:
            self.fail("Session changée ou réponse tardive. Relire avant de continuer.")
        elif prefix[1] == "ERR":
            detail = visible(msg[tag.end():])[:180]
            self.fail("Refus du moteur. "+(detail or "Vérifier la sélection.")+" Relire avant de recommencer.")
        else:
            try:
                self.accept(request,parse_override(msg))
            except ValueError as exc:
                self.fail(str(exc))
        return True

    def external(self,msg):
        """Les autres fenêtres restent destinataires des notifications ordinaires."""
        parts = msg.split()
        if len(parts) < 2:
            return
        rev = None
        if parts[0] == "OK" and parts[1].startswith("page="):
            match = re.search(r"\brevision=([0-9]{1,20})\b",msg)
            if match and int(match[1]) <= MAX:
                rev = int(match[1])
                self.revision_floor = max(rev,self.revision_floor)
            if rev is None or not self.view or self.view.revision == rev or self.stale:
                return
        elif not (msg.startswith("ERR commande appliquée") or msg in ("OK RELEASE","OK STOP ALL")
                  or edited(parts) or (parts[0] == "OK" and parts[1] in REPLACEMENTS)):
            return
        if not self.stale or self.pending:
            self.fail("Spectacle ou sélection modifiés ailleurs. Relire les maintiens et le repérage.")

    def destroyed(self,event):
        if event.widget is self.win:
            self.finish()

    def finish(self):
        if not self.closed:
            self.closed = True
            if self.timer:
                self.win.after_cancel(self.timer)
            self.timer = self.pending = self.review = None
            if self.desk.overrides is self:
                self.desk.overrides = None

    def close(self):
        if not self.closed:
            self.finish()
            self.win.destroy()
