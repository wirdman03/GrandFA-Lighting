"""Éditeur de télécommandes locales. Seul un geste armé peut simuler une entrée."""
from itertools import count
import re
import time
import struct
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cues3
    from .live_save import observed_revision, publish_revision
    from .gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, watch_write
    from .wing_guard import ButtonGesture, GestureGuard, pulse_busy
else:
    import surface_cue_number as cues3
    from live_save import observed_revision, publish_revision
    from gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, watch_write
    from wing_guard import ButtonGesture, GestureGuard, pulse_busy

KINDS = {"NOTE": "Note MIDI", "CC": "CC MIDI", "I": "OSC · entier",
         "F": "OSC · flottant", "B": "OSC · booléen"}
ACTIONS = {"GO": "Lancer une cue", "STOP": "Arrêter la séquence",
           "NEXT": "Cue suivante", "BACK": "Cue précédente",
           "EXEC GO": "Exécuteur · GO", "EXEC STOP": "Exécuteur · STOP",
           "EXEC MOVE": "Exécuteur · Fader", "EXEC DOWN FLASH": "Exécuteur · FLASH",
           "EXEC DOWN SOLO": "Exécuteur · SOLO"}
EDGES = {"DOWN": "Appui reçu", "HOLD": "Maintien", "UP": "Relâché",
         "MOVE": "Fader capturé", "PICKUP": "Rejoindre le niveau de la séquence"}
FORM_DEFAULTS = {
    "id": "1", "source": "1", "kind": KINDS["NOTE"], "channel": "1", "key": "60",
    "path": "/Plateau/Go", "action": ACTIONS["GO"], "target": "1", "cue": "1",
}
REPLACEMENTS = {"LOAD", "RECOVER", "RESTORE", "RESUME", "STANDBY"}
TAGS = count(time.monotonic_ns())
RECEIPT_LIMIT = 2.0


def number(raw, label, maximum=65535, minimum=1):
    if (not raw.isascii() or not raw.isdecimal() or len(raw) > 5
            or not minimum <= int(raw) <= maximum):
        raise ValueError(f"{label} entre {minimum} et {maximum}.")
    return int(raw)


def path_for(text):
    if (not 2 <= len(text) <= 96 or not text.startswith("/") or text.endswith("/")
            or "//" in text or not text.isascii() or not text.isprintable()
            or any(c in " #*,?[]{}" for c in text)):
        raise ValueError("Chemin OSC littéral de 2 à 96 caractères ASCII, par exemple /Plateau/Go.")
    return text


def raw_bytes(value):
    if len(value) > 216 or not re.fullmatch(r"(?:[0-9A-Fa-f]{2})+", value):
        raise ValueError("Octets de télécommande illisibles.")
    return bytes.fromhex(value)


class Binding(NamedTuple):
    ident: int
    source: int
    kind: str
    port: tuple | str
    action: str
    target: int
    cue: cues3.CueId | None

    @property
    def midi(self):
        return self.kind in ("NOTE", "CC")

    @property
    def fader(self):
        return self.action == "EXEC MOVE"

    @property
    def pulse_slot(self):
        return self.target if self.action in ("EXEC DOWN FLASH", "EXEC DOWN SOLO") else 0

    @property
    def maximum(self):
        return 127 if self.midi else 65535

    @property
    def identity(self):
        return self.source, self.kind if self.midi else "OSC", self.port

    def endpoint(self):
        if self.midi:
            return f"{self.source} {self.kind} {self.port[0]} {self.port[1]}"
        return f"{self.source} OSC {self.port.encode('ascii').hex().upper()} {self.kind}"

    def command(self):
        if self.action.startswith("EXEC "):
            action = f"EXEC {self.target} {self.action[5:]}"
        elif self.action == "GO":
            action = f"GO {self.target}:{self.cue}"
        else:
            action = f"{self.action} {self.target}"
        return f"REMOTE BIND {self.ident} {self.endpoint()} {action}"

    def input_name(self):
        if self.midi:
            return f"{KINDS[self.kind]}   ·   canal {self.port[0]}   ·   nº {self.port[1]}"
        return f"{KINDS[self.kind]}   ·   {self.port}"

    def action_name(self):
        if self.action == "GO":
            return f"GO  {self.target}:{self.cue}"
        if self.action.startswith("EXEC "):
            return f"Case {self.target}   ·   {self.action.split()[-1]}"
        return f"{self.action}   ·   séquence {self.target}"

    def osc_prefix(self):
        path = self.port.encode("ascii")
        return path + bytes(4 - len(path) % 4)

    def sample(self, value):
        if not 0 <= value <= self.maximum:
            raise ValueError("Valeur de simulation hors plage.")
        if self.midi:
            status = 0xB0 if self.kind == "CC" else (0x90 if value else 0x80)
            packet = bytes((status + self.port[0] - 1, self.port[1], value))
            protocol = "MIDI"
        else:
            protocol = "OSC"
            packet = self.osc_prefix()
            if self.kind == "B":
                packet += b",T\0\0" if value else b",F\0\0"
            elif self.kind == "I":
                packet += b",i\0\0" + struct.pack(">i", value if self.fader else int(bool(value)))
            else:
                packet += b",f\0\0" + struct.pack(">f", value / 65535)
        return f"REMOTE IN {self.source} {protocol} {packet.hex().upper()}"

    def feedback(self, source, protocol, raw):
        """Décoder un retour pour la liaison consultée sans jamais le réinjecter."""
        if source != str(self.source) or protocol != ("MIDI" if self.midi else "OSC"):
            return None
        data = raw_bytes(raw)
        if self.midi:
            if len(data) != 3 or data[1] != self.port[1] or data[2] > 127:
                return None
            event = data[0] - (self.port[0] - 1)
            if self.kind == "CC" and event == 0xB0:
                return f"CC {self.port[1]}   ·   {data[2]} / 127"
            if self.kind == "NOTE" and event in (0x80, 0x90):
                return "Note active" if event == 0x90 and data[2] else "Note éteinte"
        elif data.startswith(self.osc_prefix()):
            args = data[len(self.osc_prefix()):]
            if self.kind == "B" and args in (b",T\0\0", b",F\0\0"):
                return "OSC vrai" if args[1] == ord("T") else "OSC faux"
            if self.kind == "F" and len(args) == 8 and args[:4] == b",f\0\0":
                value = struct.unpack(">f", args[4:])[0]
                if 0 <= value <= 1:
                    return f"OSC flottant   ·   {value:.5f}".replace(".", ",")
            if self.kind == "I" and len(args) == 8 and args[:4] == b",i\0\0":
                value = struct.unpack(">i", args[4:])[0]
                if 0 <= value <= 65535:
                    return f"OSC entier   ·   {value}"
        return None


def binding(ident, source, kind, first, second, action, target, cue=""):
    if kind not in KINDS or action not in ACTIONS:
        raise ValueError("Choisir une entrée et une action dans les listes.")
    if action == "EXEC MOVE" and kind not in ("CC", "I", "F"):
        raise ValueError("Un fader exige un CC ou une valeur OSC entière ou flottante.")
    num = number(ident, "Numéro de liaison", 64)
    origin = number(source, "Numéro de source")
    if kind in ("NOTE", "CC"):
        channel = number(first, "Canal MIDI", 16)
        key = number(second, "Note" if kind == "NOTE" else "Contrôleur", 127 if kind == "NOTE" else 119, 0)
        port = (channel, key)
    else:
        port = path_for(first)
    if action.startswith("EXEC "):
        destination = number(target, "Case d’exécuteur", 8)
    else:
        destination = number(target, "Numéro de séquence")
    cue_id = cues3.parse_input(cue) if action == "GO" else None
    return Binding(num, origin, kind, port, action, destination, cue_id)


def parse_list(items):
    rows, taken = {}, set()
    for item in items:
        num, source, address, action = item.split("@")
        kind, first, second = address.split(":")
        if kind == "OSC":
            if second not in ("I", "F", "B"):
                raise ValueError("Type OSC inconnu.")
            kind, first = second, raw_bytes(first).decode("ascii")
        elif kind not in ("CC", "NOTE"):
            raise ValueError("Entrée inconnue.")
        verb, target, *suffix = action.split(":")
        if verb == "EXEC":
            verb = " ".join((verb, *suffix))
            suffix = []
        if len(suffix) != int(verb == "GO"):
            raise ValueError("Action incomplète.")
        if suffix:
            cues3.parse_wire(suffix[0])
        route = binding(num, source, kind, first, second, verb, target, *suffix)
        if route.ident in rows or route.identity in taken:
            raise ValueError("Liaison en double.")
        taken.add(route.identity)
        rows[route.ident] = route
    return rows


def checked_list(msg, ticket):
    """Vérifier le nombre annoncé avant de conclure qu'un numéro est libre."""
    if len(msg) > 16384 or not msg.isascii() or not msg.isprintable():
        raise ValueError("Liste trop longue ou illisible.")
    fields = msg.split(" ")
    if len(fields) < 6 or len(fields) > 70 or fields[:4] != ["OK", "REMOTE", "LIST", f"#{ticket}"]:
        raise ValueError("Liste de télécommandes non reconnue.")
    revision = re.fullmatch(r"revision=(0|[1-9][0-9]{0,19})", fields[4])
    if not revision or int(revision[1]) >= 1 << 64 or fields[5] != f"count={len(fields)-6}":
        raise ValueError("Liste de télécommandes incomplète.")
    rows = parse_list(fields[6:])
    if list(rows) != sorted(rows):
        raise ValueError("Liaisons hors ordre.")
    names = dict(zip(rows, fields[6:]))
    return int(revision[1]), rows, names


class State(NamedTuple):
    held: bool
    available: bool
    active: bool
    level: int


def parse_state(msg, route):
    match = re.fullmatch(r"OK REMOTE STATE id=([0-9]+) source=([0-9]+) held=([01]) "
                         r"available=([01]) active=([01]) level=([0-9]+)", msg)
    if match and (match[1], match[2]) == (str(route.ident), str(route.source)):
        return State(match[3] == "1", match[4] == "1", match[5] == "1",
                     number(match[6], "Niveau", 65535, 0))
    return None


class Scope(NamedTuple):
    revision: int
    page: str
    target: str

    def command(self, tag, route, value):
        packet = route.sample(value).removeprefix("REMOTE IN ")
        return f"REMOTE TEST {tag} {self.revision} {route.ident} {self.page} {self.target} {packet}"


def checked_state(msg, tag, route, descriptor):
    """Une liaison de même numéro ou de même adresse peut avoir changé d'action."""
    fields = msg.split(" ")
    if (not msg.isascii() or len(msg) > 640 or len(fields) != 14
            or fields[:4] != ["OK", "REMOTE", "STATE", f"#{tag}"]
            or fields[10] != f"route={descriptor}"):
        raise ValueError("Liaison différente de la liste.")
    state = parse_state("OK REMOTE STATE " + " ".join(fields[4:10]), route)
    match = re.fullmatch(r"page=(-|[1-9][0-9]{0,4}) target=(-|[1-9][0-9]{0,4}:[0-9.]{1,8}) "
                         r"revision=(0|[1-9][0-9]{0,19})", " ".join(fields[11:]))
    if state is None or fields[9] != f"level={state.level}" or not match or int(match[3]) >= 1 << 64:
        raise ValueError("État de liaison invalide.")
    page, target = match[1], match[2]
    if route.action.startswith("EXEC "):
        if page == "-" or int(page) > 65535 or state.available != (target != "-"):
            raise ValueError("Affectation de case incohérente.")
        if target != "-":
            cues3.parse_address(target)
    elif page != "-" or target != "-":
        raise ValueError("Page inattendue pour cette liaison.")
    return state, Scope(int(match[3]), page, target)


def checked_snapshot(msg, tag, route, descriptor):
    """L’état et le paquet de retour appartiennent à un unique échantillon."""
    if not msg.isascii() or len(msg) > 896:
        raise ValueError("Relevé distant illisible.")
    body, marker, feedback = msg.partition(" feedback=")
    state, scope = checked_state(body, tag, route, descriptor)
    if not marker or not route.fader and state.level != (65535 if state.active else 0):
        raise ValueError("État et retour incompatibles.")
    # Le CC est arrondi au plus proche sur 7 bits. Les adresses OSC,
    # le type, les octets de remplissage et la valeur sont aussi vérifiés.
    value = (state.level * 127 + 32767) // 65535 if route.midi else state.level
    if route.sample(value) != f"REMOTE IN {route.source} {feedback}":
        raise ValueError("Les octets reçus ne correspondent pas au niveau affiché.")
    protocol, raw = feedback.split(" ")
    text = route.feedback(str(route.source), protocol, raw)
    if text is None:
        raise ValueError("Retour distant illisible.")
    return state, scope, text, raw


def label(parent, title, color=INK, size=13, **kw):
    return tk.Label(parent, bg=parent["bg"], fg=color, text=title,
                    font=("Helvetica", size, "bold"), **kw)


def row(box):
    frame = tk.Frame(box, bg=box["bg"])
    frame.pack(fill="x", pady=4)
    return frame


def field(parent, title, var, width=6):
    legend = label(parent, title, DIM)
    legend.pack(side="left", padx=(0, 5))
    ttk.Entry(parent, width=width, textvariable=var).pack(side="left", padx=(0, 12), ipady=2)
    return legend


class Remotes:
    def __init__(self, desk):
        self.desk = desk
        self.process = desk.proc
        self.position = None
        self.win = tk.Toplevel(desk.root, bg=BG, padx=16, pady=12)
        self.win.title("GrandFA   /   Télécommandes MIDI et OSC")
        self.win.geometry("1030x655")
        self.win.minsize(980, 612)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<FocusOut>", self.blur)
        self.win.bind("<Deactivate>", self.blur)
        self.win.bind("<Configure>", self.relocated)
        self.win.bind("<Unmap>", self.blur)
        self.win.bind("<Escape>", lambda _: self.disarm())
        self.win.bind("<Destroy>", self.destroyed)
        self.closed = False
        self.routes = {}
        self.descriptors = {}
        self.scope = self.read_tag = self.last_report = None
        self.receipts = {}
        self.receipt_timer = None
        self.route = self.state = self.held = None
        self.contacts = {}
        self.timer = self.guard = self.motion = None
        self.loading = self.ready = self.dirty = self.again = False
        self.pending_lists = self.list_tag = self.edit_tag = 0
        self.list_revision = self.floor = 0
        self.deadline = 0.0
        self.stale_list = self.confirming = False
        self.form_epoch = self.edit_epoch = 0
        self.reading = self.editing = None
        self.armed = tk.BooleanVar(self.win)
        self.values = {key: tk.StringVar(self.win, value) for key, value in FORM_DEFAULTS.items()}
        self.payload = tk.StringVar(self.win)
        self.level = tk.StringVar(self.win, "0")
        self.build()
        self.action_press = ButtonGesture(
            (self.save_button, self.remove_button, self.arm, self.send_button), self.intent)
        watch_write(self.win, self.level, lambda *_: self.action_press.cancel())
        watch_write(self.win, self.armed, lambda *_: self.action_press.cancel())
        self.focus = GestureGuard(self.win, self.armed.get, self.disarm)
        for key, value in self.values.items():
            watch_write(self.win, value, lambda *_, k=key: self.edited(k))
        self.fields()
        self.refresh()

    def build(self):
        head = row(self.win)
        label(head, "TÉLÉCOMMANDES", LIVE, 17).pack(side="left", padx=(0, 12))
        self.count = label(head, "Lecture…", DIM)
        self.count.pack(side="left")
        ttk.Button(head, text="Actualiser la liste", command=self.refresh).pack(side="right")
        label(head, "Sources locales simulées", GOLD).pack(side="right", padx=10)

        self.hint = label(self.win, "", DIM, 13, height=2, anchor="w", justify="left", wraplength=936)
        self.hint.pack(fill="x", side="bottom", pady=(4, 0))
        self.simulator()
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=(6, 0))
        form = tk.Frame(body, bg=PANEL, padx=14, pady=8)
        form.pack(side="right", fill="y", padx=(12, 0))
        self.form(form)
        table = tk.Frame(body, bg=FIELD)
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=("id", "source", "input", "action"),
                                 show="headings", selectmode="browse", height=8)
        for col, title, width in (("id", "Nº", 42), ("source", "Source", 65),
                                  ("input", "Entrée", 230), ("action", "Action", 165)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, minwidth=38, anchor="center" if width < 80 else "w")
        scroll = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)

    def form(self, form):
        values = self.values
        top = row(form)
        label(top, "LIAISON", LIVE).pack(side="left")
        ttk.Button(top, text="Nouvelle", command=self.new).pack(side="right")
        ids = row(form)
        field(ids, "Nº", values["id"], 4)
        field(ids, "Source", values["source"])
        for title, key, options in (("Entrée", "kind", KINDS), ("Action", "action", ACTIONS)):
            line = row(form)
            label(line, title, DIM, width=7, anchor="w").pack(side="left")
            ttk.Combobox(line, textvariable=values[key], values=tuple(options.values()),
                         state="readonly", width=23).pack(side="left", expand=True, fill="x")
            if key == "kind":
                address = row(form)
                self.midi = tk.Frame(address, bg=PANEL)
                field(self.midi, "Canal", values["channel"], 4)
                self.key_title = field(self.midi, "Note", values["key"], 5)
                self.osc = tk.Frame(address, bg=PANEL)
                field(self.osc, "Chemin", values["path"], 24)
        destination = row(form)
        self.target_title = field(destination, "Séquence", values["target"])
        self.cue = tk.Frame(destination, bg=PANEL)
        field(self.cue, "Cue", values["cue"])
        self.rule = label(form, "", DIM, 12, height=2, wraplength=348, justify="left", anchor="w")
        self.rule.pack(fill="x")
        commands = row(form)
        self.remove_button = ttk.Button(commands, text="Retirer…", command=self.unbind)
        self.remove_button.pack(side="left")
        self.save_button = ttk.Button(commands, text="Enregistrer la liaison", command=self.save)
        self.save_button.pack(side="right")

    def simulator(self):
        box = tk.Frame(self.win, bg=PANEL, padx=12, pady=8)
        box.pack(fill="x", side="bottom", pady=(12, 0))
        header = row(box)
        label(header, "SIMULATEUR LOCAL", GOLD).pack(side="left")
        self.arm = ttk.Checkbutton(header, text="Armer · agit sur la conduite",
                                   variable=self.armed, command=self.toggle)
        self.arm.pack(side="left", padx=18)
        self.up = ttk.Button(header, text="Relâcher mes gestes", command=self.disarm)
        self.up.pack(side="right")
        self.query = ttk.Button(header, text="Lire le retour", command=self.inspect)
        self.query.pack(side="right", padx=(0, 8))
        self.title = label(box, "", INK, 13, wraplength=900, anchor="w", height=2, justify="left")
        self.title.pack(fill="x")
        controls = row(box)
        self.pad = label(controls, "Maintenir l’appui", BG, 14, width=19, pady=14)
        self.pad.bind("<ButtonPress-1>", self.press)
        self.pad.bind("<ButtonRelease-1>", self.release)
        self.pad.bind("<Leave>", self.release)
        self.slider = tk.Frame(controls, bg=PANEL)
        self.scale = tk.Canvas(self.slider, width=305, height=50, bg=FIELD, highlightthickness=0)
        self.scale.pack(side="left")
        self.scale.bind("<Configure>", lambda _: self.draw())
        self.scale.bind("<ButtonPress-1>", self.drag_start)
        self.scale.bind("<B1-Motion>", self.drag_move)
        self.scale.bind("<ButtonRelease-1>", self.drag_end)
        self.scale.bind("<Leave>", self.drag_cancel)
        self.value_field = ttk.Entry(self.slider, width=6, textvariable=self.level)
        self.value_field.pack(side="left", padx=6)
        self.send_button = ttk.Button(self.slider, text="Envoyer", command=self.send_value)
        self.send_button.pack(side="left")
        self.live = label(controls, "Choisir une liaison enregistrée.", DIM, 12,
                          justify="right", anchor="e", wraplength=412, height=3)
        self.live.pack(side="right")
        output = row(box)
        self.returned = label(output, "Retour en attente", DIM, 12)
        self.returned.pack(side="left", padx=(0, 12))
        ttk.Entry(output, textvariable=self.payload, state="readonly", width=28).pack(
            side="left", fill="x", expand=True)

    def say(self, message, color=DIM):
        self.hint.configure(text=message, fg=color)

    def kind(self):
        return next(k for k, title in KINDS.items() if title == self.values["kind"].get())

    def action(self):
        return next(k for k, title in ACTIONS.items() if title == self.values["action"].get())

    def fields(self):
        kind, action = self.kind(), self.action()
        midi = kind in ("NOTE", "CC")
        self.key_title.configure(text="Note" if kind == "NOTE" else "CC")
        self.midi.pack_forget()
        self.osc.pack_forget()
        (self.midi if midi else self.osc).pack(side="left")
        self.target_title.configure(text="Case" if action.startswith("EXEC ") else "Séquence")
        if action == "GO":
            self.cue.pack(side="left")
        else:
            self.cue.pack_forget()
        if midi:
            tip = "Canal de 1 à 16. " + ("Note de 0 à 127." if kind == "NOTE" else "CC de 0 à 119.")
        else:
            tip = "Chemin ASCII, majuscules et minuscules distinctes."
        if action.startswith("EXEC "):
            tip += " Case de 1 à 8 sur la page active."
        self.rule.configure(text=tip)

    def linked(self):
        return (self.process is not None and self.process is self.desk.proc
                and not self.desk.closing and not getattr(self.desk, "lost", False)
                and self.process.poll() is None)

    def disconnected(self):
        if self.closed or self.process is None:
            return
        # La liste et les relâchements restent liés au canal d'origine.
        # Un rattachement exige une liste neuve et de nouveaux gestes.
        self.process = None
        self.stop_timer()
        self.pending_lists = 0
        self.ready = self.again = False
        self.editing = self.reading = self.state = self.scope = None
        self.disarm(send=False)
        self.count.configure(text="Hors ligne")
        self.returned.configure(text="Retour indisponible")
        self.payload.set("")
        self.say("Liaison interrompue. Rouvrir les télécommandes après rattachement.", ERROR)

    def available(self):
        if self.closed or self.desk.closing:
            return False
        if not self.linked():
            self.disconnected()
            return False
        return True

    def edited(self, key):
        if self.loading:
            return
        self.form_epoch += 1
        self.dirty = True
        self.armed.set(False)
        if self.route and self.route.fader and self.contacts:
            self.disarm()
        if key in ("kind", "action"):
            self.fields()
        self.controls()
        self.say("Saisie locale. Enregistrer la liaison ou reprendre une ligne de la liste.")

    def draft(self):
        v = {k: entry.get() for k, entry in self.values.items()}
        kind = self.kind()
        first = v["channel"] if kind in ("NOTE", "CC") else v["path"]
        return binding(v["id"], v["source"], kind, first, v["key"],
                       self.action(), v["target"], v["cue"])

    def fill(self, values):
        self.form_epoch += 1
        self.loading = True
        try:
            for key, value in values.items():
                self.values[key].set(value)
        finally:
            self.loading = False
        self.dirty = False
        self.fields()

    def load(self, route=None):
        # La prise peut survivre à la fin normale d'un glissé, mais pas
        # au choix d'une autre liaison, même si on revient à la première.
        if self.contacts or self.receipts:
            self.disarm()
        self.route, self.state, self.scope = route, None, None
        self.armed.set(False)
        self.level.set("0")
        if route:
            values = {"id": route.ident, "source": route.source, "kind": KINDS[route.kind],
                      "action": ACTIONS[route.action], "target": route.target, "cue": route.cue or 1}
            if route.midi:
                values.update(channel=route.port[0], key=route.port[1])
            else:
                values.update(path=route.port)
        else:
            values = {"id": next((n for n in range(1, 65) if n not in self.routes), "")}
        self.fill(values)
        self.returned.configure(text="Retour en attente")
        self.payload.set("")
        self.controls()
        if route:
            self.inspect()

    def new(self):
        if not self.ready or self.held or self.editing:
            return
        self.tree.selection_remove(*self.tree.selection())
        self.load()
        self.say("Nouvelle liaison. Les numéros vont de 1 à 64." if len(self.routes) < 64
                 else "Les 64 numéros sont occupés. Sélectionner une liaison à modifier.")

    def select(self, _=None):
        chosen = self.tree.selection()
        if chosen and self.ready and not self.editing:
            row = self.routes[int(chosen[0])]
            if row != self.route or self.dirty:
                self.load(row)

    def intent(self, button):
        if not self.linked() or not self.ready or self.confirming or self.editing or self.held:
            return None
        context = self.list_tag, self.form_epoch, self.tree.selection(), self.route
        if button in (self.save_button, self.remove_button):
            return context if self.can_edit() else None
        if self.eligible():
            return context, self.scope, self.armed.get(), self.level.get()
        return None

    def can_edit(self):
        return (self.ready and not self.editing and not self.held and not self.confirming
                and self.tree.selection() == ((str(self.route.ident),) if self.route else ()))

    def confirm(self, old, new=None):
        # Une boîte native traite les rappels Tk. La sélection réelle peut
        # déjà avoir changé avant la livraison de <<TreeviewSelect>>.
        def description(route):
            return f"Source {route.source}   ·   {route.input_name()}   →   {route.action_name()}"

        title = "Remplacer la liaison" if new else "Retirer la liaison"
        question = f"{title} {old.ident} ?\n\n{description(old)}"
        if new:
            question += f"\n\nNouvelle affectation\n{description(new)}"
        routes, epoch = self.routes, self.form_epoch
        self.confirming = True
        try:
            agreed = messagebox.askyesno(title, question, default="no", parent=self.win)
        finally:
            self.confirming = False
            if self.available():
                self.controls()
        return (agreed and self.available() and self.routes is routes and self.form_epoch == epoch
                and self.can_edit())

    def save(self):
        if not self.available() or not self.can_edit():
            return
        try:
            current = self.draft()
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        for route in self.routes.values():
            if route.ident != current.ident and route.identity == current.identity:
                self.say(f"Cette entrée appartient déjà à la liaison {route.ident}.", ERROR)
                return
        if current == self.routes.get(current.ident):
            self.say("Cette liaison est déjà enregistrée.")
            return
        old = self.routes.get(current.ident)
        if old and not self.confirm(old, current):
            return
        try:
            if current != self.draft():
                return
        except ValueError:
            return
        self.edit(current.command())

    def unbind(self):
        route = self.route
        if self.available() and self.can_edit() and route and not self.dirty and self.confirm(route):
            self.edit(f"REMOTE UNBIND {route.ident}")

    def edit(self, line):
        if not self.available() or not self.can_edit():
            return
        self.disarm()
        if (self.list_revision == (1 << 64) - 1 or
                self.list_revision < max(self.floor, observed_revision(self.desk, self.process))):
            self.refresh(notice="Le spectacle a changé. Vérifier la liaison avant de reprendre.")
            return
        self.edit_epoch = self.form_epoch
        self.edit_tag = next(TAGS)
        self.editing = line
        self.reading = None
        self.controls()
        self.wait()
        self.say("Validation de la liaison par le moteur…")
        statement = line.removeprefix("REMOTE ")
        tag = self.edit_tag
        sent = self.desk.dispatch(f"REMOTE EDIT {tag} {self.list_revision} {statement}")
        if sent is False and self.editing and self.edit_tag == tag:
            self.reject("Envoi interrompu. Vérifier le résultat sans répéter l’ordre.")

    def eligible(self):
        route = self.route
        return bool(self.ready and route and self.scope and self.state and self.state.available
                    and not self.dirty and not self.editing and not self.confirming and not self.desk.closing
                    and self.tree.selection() == (str(route.ident),)
                    and (route.fader or not self.state.held or route.identity in self.contacts))

    def controls(self):
        route, state = self.route, self.state
        enabled = self.eligible()
        active = enabled and self.armed.get()
        can_edit = self.can_edit()
        for widget, usable in ((self.save_button, can_edit),
                               (self.remove_button, can_edit and route and not self.dirty),
                               (self.query, self.ready and route and not self.editing),
                               (self.arm, enabled or self.armed.get()),
                               (self.up, self.contacts),
                               (self.send_button, active and not self.held)):
            widget.state(["!disabled" if usable else "disabled"])
        self.title.configure(text=(f"Nº {route.ident}   ·   Source {route.source}   ·   "
                                   f"{route.input_name()}   →   {route.action_name()}") if route
                             else "Choisir une liaison dans la liste pour consulter son état.")
        if route and route.fader:
            self.pad.pack_forget()
            if not self.slider.winfo_manager():
                self.slider.pack(side="left")
            self.draw()
        else:
            self.slider.pack_forget()
            if not self.pad.winfo_manager():
                self.pad.pack(side="left")
            self.pad.configure(text="Relâcher" if self.held else "Maintenir l’appui",
                               bg=LIVE if self.held else GOLD if active else DIM,
                               cursor="hand2" if active else "arrow")
        if not state:
            self.live.configure(text="État en attente" if route else "Simulation désarmée", fg=DIM)
            return
        if not state.available:
            message = "Cible indisponible sur la page ou la séquence"
        elif route.fader:
            message = (f"Niveau réel  {state.level} / 65 535   ·   {state.level / 655.35:.1f} %\n"
                       + ("Capture active" if state.active else "Rejoindre le repère du niveau réel"))
        else:
            message = ("Entrée haute" if state.held else "Entrée basse") + "    ·    "
            message += "Voyant actif" if state.active else "Voyant éteint"
        if self.scope and self.scope.page != "-":
            message = f"Page {self.scope.page}   ·   " + (
                f"Cue {self.scope.target}" if state.available else "Case libre") + "\n" + message
        self.live.configure(text=message, fg=LIVE if state.active else DIM if state.available else GOLD)

    def toggle(self):
        if not self.available():
            return
        if not self.armed.get() or not self.eligible() or not self.focus.allow():
            self.disarm()
        else:
            self.controls()
            self.say("Simulation armée. Les gestes commandent la conduite locale.", GOLD)

    def can_send(self, fader):
        return (self.available() and self.eligible() and self.armed.get()
                and self.route.fader == fader and self.focus.allow())

    def changing(self, parts):
        """Empêcher la bascule dans le même tour de boucle Tk, avant l'accusé."""
        if self.editing:
            return
        binding = parts[0] == "REMOTE" and len(parts) >= 2 and parts[1] in ("BIND", "UNBIND", "EDIT")
        # Une fiche Nouvelle dépend aussi des numéros encore libres. Une
        # liste demandée avant la réattribution ne peut plus les garantir.
        if not self.ready:
            if binding and self.pending_lists:
                self.stale_list = True
            return
        case = parts[0] in ("PAGE", "ASSIGN", "UNASSIGN", "WINGEDIT")
        if not binding and not (case and self.route and self.route.action.startswith("EXEC ")):
            return
        if not self.available():
            return
        self.stop_timer()
        self.reading = self.state = self.scope = None
        if binding:
            self.ready = False
        self.disarm()
        self.payload.set("")
        self.returned.configure(text="Retour en attente")
        self.say("Affectation à vérifier. En cas de refus, actualiser la liste avant de réarmer.", GOLD)

    def reject(self, reason):
        self.stop_timer()
        self.pending_lists = 0
        self.ready = self.again = False
        self.editing = self.reading = self.state = self.scope = None
        self.disarm()
        self.count.configure(text="Liste à actualiser")
        self.payload.set("")
        self.returned.configure(text="Retour indisponible")
        self.say(f"{reason[:144]} Actualiser la liste et vérifier la cible avant de réarmer.", ERROR)

    def check_receipts(self):
        if self.receipt_timer:
            self.win.after_cancel(self.receipt_timer)
            self.receipt_timer = None
        if self.receipts and self.available():
            elapsed = time.monotonic() - next(iter(self.receipts.values()))
            if not 0 <= elapsed < RECEIPT_LIMIT:
                self.reject("Geste sans reçu. Vérifier la conduite.")
                return
            delay = int((RECEIPT_LIMIT - elapsed) * 1000) + 1
            self.receipt_timer = self.win.after(delay, self.check_receipts)

    def sent(self, value):
        if len(self.receipts) >= 64:
            self.reject("Trop de gestes en attente.")
            return
        route, tag = self.route, next(TAGS)
        self.contacts[route.identity] = route
        self.receipts[f"#{tag}"] = time.monotonic()
        if not self.receipt_timer:
            self.check_receipts()
            if not self.scope:
                return
        sent = self.desk.dispatch(self.scope.command(tag, route, value))
        if sent is False and f"#{tag}" in self.receipts:
            self.reject("Envoi du geste interrompu. Vérifier la conduite avant de réarmer.")
            return
        self.controls()

    def tested(self, parts):
        if len(parts) < 4:
            return
        sent = self.receipts.pop(parts[3], None)
        if sent is None:
            return
        self.check_receipts()
        if not self.scope or not self.route:
            return
        if parts[0] == "ERR":
            self.reject(" ".join(parts[4:]) or "Geste refusé.")
            return
        edge = parts[5].removeprefix("edge=") if len(parts) >= 6 else ""
        expected = ("MOVE", "PICKUP") if self.route.fader else ("DOWN", "HOLD")
        if (not 0 <= time.monotonic() - sent < RECEIPT_LIMIT or edge not in expected
                or parts[4:6] != [f"id={self.route.ident}", f"edge={edge}"]
                or len(parts) > 6 and (edge != "DOWN" or not re.fullmatch(r"event=[0-9]{1,20}", parts[6]))):
            self.reject("Reçu de geste incorrect. Vérifier la conduite.")
            return
        if edge == "MOVE" and hasattr(self.desk, "interrupt_fader"):
            self.desk.interrupt_fader(self.scope.target.partition(":")[0])
        self.say(EDGES[edge], LIVE if edge == "MOVE" else GOLD)
        self.inspect()

    def press(self, _=None):
        if self.held or not self.can_send(False):
            return
        slot = self.route.pulse_slot
        if slot and pulse_busy(self.desk, slot):
            self.say(f"Case {slot} maintenue dans une autre fenêtre. Relâcher d’abord.", GOLD)
            return
        # Le relâchement de la touche précédente a déjà été transmis. Un
        # ancien refus ne doit jamais relâcher la touche qui lui succède.
        self.receipts.clear()
        self.check_receipts()
        self.held = self.route
        self.guard = self.win.after(4800, self.disarm)
        self.sent(self.route.maximum)

    def stop_gesture(self):
        for timer in (self.guard, self.motion):
            if timer:
                self.win.after_cancel(timer)
        self.held = self.guard = self.motion = None

    def release(self, _=None):
        route = self.held
        if not route or route.fader or not self.available():
            return
        self.stop_gesture()
        self.contacts.pop(route.identity, None)
        # Une liaison peut avoir changé de numéro ou devenir un fader pendant
        # l'appui. UP cible l'entrée d'origine et ne peut jamais envoyer MOVE 0.
        self.desk.dispatch("REMOTE UP " + route.endpoint())
        self.controls()

    def disarm(self, send=True):
        self.focus.stop()
        self.receipts.clear()
        self.check_receipts()
        self.armed.set(False)
        self.stop_gesture()
        contacts, self.contacts = self.contacts, {}
        if send:
            for route in contacts.values():
                if not self.linked():
                    break
                self.desk.dispatch("REMOTE UP " + route.endpoint())
        if not self.closed and not self.desk.closing:
            self.controls()

    def blur(self, event):
        if self.closed:
            return
        if (event.widget == self.win or self.held and getattr(event, "type", None) == tk.EventType.Unmap
                and event.widget == (self.scale if self.held.fader else self.pad)):
            self.disarm()

    def relocated(self, event):
        if self.closed or event.widget != self.win:
            return
        old = self.position
        self.position = event.x, event.y, event.width, event.height
        if self.position != old:
            self.action_press.cancel()
        if self.position != old and (self.held or self.contacts or self.armed.get()):
            self.disarm()
            self.say("Fenêtre déplacée ou redimensionnée. Relâcher puis réarmer la simulation.", GOLD)

    def draw(self):
        if not self.route or not self.route.fader:
            return
        w = int(self.scale["width"]) - 28
        limit = self.route.maximum
        self.scale.delete("all")
        self.scale.create_line(14, 17, 14 + w, 17, width=6, fill="#324751")
        if self.state:
            target = 14 + self.state.level * w / 65535
            self.scale.create_line(target, 3, target, 31, fill=LIVE, width=3)
        try:
            value = number(self.level.get(), "Valeur", limit, 0)
            x = 14 + value * w / limit
            color = GOLD if self.armed.get() else DIM
            self.scale.create_rectangle(x-7, 6, x+7, 28, fill=color, outline=FIELD)
        except ValueError:
            pass
        self.scale.create_text(14, 40, text=0, fill=DIM)
        self.scale.create_text(w+14, 40, text=limit, fill=DIM, anchor="e")
        self.scale.create_text(14+w/2, 40, text="Position simulée", fill=DIM)

    def drag_start(self, event):
        if self.held or not self.can_send(True):
            return
        self.held = self.route
        self.last_sample = None
        self.drag_move(event)
        self.flush_move()

    def drag_move(self, event):
        if not self.held or not self.held.fader or self.held != self.route:
            return
        w = int(self.scale["width"]) - 28
        self.drag_sample = round(max(0, min(w, event.x - 14)) * self.held.maximum / w)
        self.level.set(self.drag_sample)
        self.draw()
        if self.guard:
            self.win.after_cancel(self.guard)
        self.guard = self.win.after(2500, self.disarm)
        if not self.motion:
            self.motion = self.win.after(35, self.flush_move)

    def flush_move(self):
        if self.motion:
            self.win.after_cancel(self.motion)
            self.motion = None
        if self.held and self.held == self.route and self.can_send(True):
            value = self.drag_sample
            if value != self.last_sample:
                self.last_sample = value
                self.sent(value)

    def drag_end(self, event):
        if self.held and self.held.fader:
            self.drag_move(event)
            self.flush_move()
            self.stop_gesture()
            self.controls()

    def drag_cancel(self, _=None):
        if self.held and self.held.fader:
            self.disarm()

    def send_value(self):
        if self.held or not self.can_send(True):
            return
        try:
            self.sent(number(self.level.get(), "Valeur", self.route.maximum, 0))
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def refresh(self, preferred=None, notice=""):
        if not self.available():
            return
        self.disarm()
        self.preferred = preferred if preferred is not None else (self.route.ident if self.route else None)
        self.notice = notice
        self.ready = False
        self.editing = self.reading = self.state = self.scope = None
        # Un seul ticket peut rouvrir la saisie. L’ordre d’arrivée des
        # réponses ne permet pas de distinguer deux demandes concurrentes.
        self.pending_lists = 1
        tag = self.list_tag = next(TAGS)
        self.stale_list = False
        self.controls()
        self.count.configure(text="Lecture…")
        self.wait()
        sent = self.desk.dispatch(f"REMOTE LIST {tag} CUES3")
        if sent is False and self.pending_lists and tag == self.list_tag:
            self.reject("Lecture de la liste interrompue.")

    def display(self, rows):
        self.routes = rows
        self.ready = True
        self.tree.delete(*self.tree.get_children())
        for n, route in sorted(rows.items()):
            self.tree.insert("", "end", iid=str(n),
                             values=(n, route.source, route.input_name(), route.action_name()))
        self.count.configure(text=f"{len(rows)} / 64 liaisons")
        if self.dirty:
            # Conserver même une saisie incomplète, sans la rattacher à une
            # ligne réattribuée ni lancer une simulation sur son adresse.
            self.route = None
            self.payload.set("")
            self.returned.configure(text="Retour en attente")
            self.controls()
            note = self.notice + " " if self.notice.startswith("ERR ") else ""
            self.say(note + "Saisie conservée. Vérifier le numéro et la cible avant d’enregistrer.",
                     ERROR if note else GOLD)
            return
        route = rows.get(self.preferred)
        if route:
            self.tree.selection_set(str(route.ident))
            self.tree.see(str(route.ident))
        self.load(route)
        self.say(self.notice or "La simulation reste désarmée à l’ouverture et au changement de liaison.")

    def inspect(self):
        if not self.available() or not self.route or not self.ready or self.editing:
            return
        if self.reading:
            self.again = True
            return
        self.reading = self.route
        self.last_report = None
        tag = self.read_tag = next(TAGS)
        self.again = False
        self.wait()
        sent = self.desk.dispatch(f"REMOTE STATE {self.route.ident} {tag} FEEDBACK")
        if sent is False and self.reading and self.read_tag == tag:
            self.reject("Lecture de l’état interrompue.")

    def finish_read(self, msg):
        self.stop_timer()
        if time.monotonic() >= self.deadline:
            self.reject("Relevé reçu trop tard.")
            return
        if self.route == self.reading:
            state, scope, text, raw = checked_snapshot(
                msg, self.read_tag, self.reading, self.descriptors[self.reading.ident])
            if scope.revision < max(self.floor, observed_revision(self.desk, self.process)):
                self.reject("Révision du relevé périmée.")
                return
            if self.scope != scope and (self.armed.get() or self.contacts):
                self.disarm()
                self.say("Affectation ou révision modifiée. Vérifier puis réarmer la simulation.", GOLD)
            self.state, self.scope, self.last_report = state, scope, msg
            self.floor = scope.revision
            publish_revision(self.desk, self.process, self.floor)
            self.returned.configure(text=text)
            self.payload.set(raw)
            self.controls()
        self.reading = None
        if self.again:
            self.inspect()

    def stop_timer(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None

    def wait(self):
        self.stop_timer()
        self.deadline = time.monotonic() + 3
        self.timer = self.win.after(3000, self.expire)

    def expire(self):
        self.timer = None
        if self.pending_lists or self.editing:
            self.ready = False
            self.count.configure(text="Liste à actualiser")
        self.pending_lists = 0
        self.editing = self.reading = self.state = self.scope = None
        self.returned.configure(text="Retour indisponible")
        self.payload.set("")
        self.disarm()
        self.say("Réponse absente ou incorrecte. Actualiser la liste avant de réessayer.", ERROR)

    def listed(self, msg, fields):
        if not self.pending_lists or fields[3] != f"#{self.list_tag}":
            return
        self.pending_lists = 0
        self.stop_timer()
        if self.stale_list or time.monotonic() >= self.deadline:
            self.reject("Liste reçue trop tard ou antérieure à la réattribution.")
            return
        if fields[0] == "ERR":
            self.reject(" ".join(fields[4:]) or "Lecture refusée.")
            return
        try:
            revision, rows, names = checked_list(msg, self.list_tag)
        except ValueError:
            self.reject("Liste incomplète ou illisible.")
            return
        if revision < max(self.floor, observed_revision(self.desk, self.process)):
            self.reject("Liste antérieure à la dernière modification.")
            return
        self.list_revision = self.floor = revision
        self.descriptors = names
        publish_revision(self.desk, self.process, revision)
        self.display(rows)

    def edited_reply(self, msg, fields):
        if not self.editing or fields[3] != f"#{self.edit_tag}":
            return
        if time.monotonic() >= self.deadline:
            self.reject("Réponse tardive. Résultat à vérifier sans répéter l’ordre.")
            return
        if fields[0] == "ERR":
            self.refresh(notice=msg)
            return
        kind, number = self.editing.split()[1:3]
        revision = self.list_revision + 1
        if msg != f"OK REMOTE EDIT #{self.edit_tag} {kind} {number} revision={revision}":
            self.reject("Reçu incohérent. Vérifier le résultat sans répéter l’ordre.")
            return
        if self.edit_epoch == self.form_epoch:
            self.dirty = False
        self.floor = revision
        publish_revision(self.desk, self.process, revision, refresh=True)
        self.refresh(int(number) if kind == "BIND" else None,
                     "Liaison enregistrée." if kind == "BIND" else "Liaison retirée.")

    def receive(self, msg):
        if not self.available():
            return False
        parts = msg.split()
        if len(parts) < 2:
            return False
        if (len(parts) >= 4 and parts[1] == "REMOTE" and parts[3].startswith("#")
                and parts[0] in ("OK", "ERR")):
            if parts[2] == "LIST":
                self.listed(msg, parts)
                return True
            if parts[2] == "EDIT":
                self.edited_reply(msg, parts)
                return True
        if parts[1:3] == ["REMOTE", "TEST"] and parts[0] in ("OK", "ERR"):
            self.tested(parts)
            return True
        if parts[1:3] == ["REMOTE", "STATE"] and len(parts) >= 4 and parts[3].startswith("#"):
            if parts[3] != f"#{self.read_tag}":
                return True
            if not self.reading:
                if self.last_report and self.scope and self.last_report != msg:
                    self.reject("Relevés contradictoires.")
                return True
            if parts[0] == "ERR":
                self.reject(" ".join(parts[4:]) or "Lecture refusée.")
                return True
            try:
                self.finish_read(msg)
            except (ValueError, KeyError) as exc:
                self.reject(str(exc))
            return True
        if parts[:3] in (["OK", "REMOTE", "BIND"], ["OK", "REMOTE", "UNBIND"]):
            # Une réponse de la console texte ne vaut jamais accusé de la fiche.
            self.refresh(notice="Liste actualisée.")
        elif parts[0] == "OK" and parts[1] in REPLACEMENTS | {"UNDO", "REDO", "MOVECUE", "RENUMEDIT", "RUN", "BATCH"}:
            if parts[1] in REPLACEMENTS:
                self.disarm(send=False)
                # Ne pas déplacer l’ancienne saisie au premier numéro libre
                # du spectacle rechargé, même si la liaison n’existe plus.
                self.fill(FORM_DEFAULTS)
            self.refresh()
        elif msg.startswith("ERR commande appliquée"):
            self.refresh(notice=msg)
        elif parts[0] == "ERR" and self.editing:
            # Une erreur non étiquetée ne doit pas désarmer l’attente de
            # l’accusé, même si elle est suivie d’une seconde pression.
            return False
        elif parts[0] == "ERR" and self.contacts:
            self.say(msg, ERROR)
        elif parts[0] == "OK" and self.route:
            if parts[1] == "REMOTE" and len(parts) >= 3:
                if parts[2] == "IN" and len(parts) >= 5 and parts[3] == f"id={self.route.ident}":
                    edge = parts[4].removeprefix("edge=")
                    self.say(EDGES.get(edge, "État reçu."), LIVE if edge == "MOVE" else GOLD)
                    self.inspect()
                elif parts[2] in ("UP", "RELEASE"):
                    if parts[2] == "RELEASE" and len(parts) == 4 and parts[3].lstrip("0") == str(self.route.source):
                        self.disarm(send=False)
                    self.inspect()
            elif parts[1] in ("PAGE", "ASSIGN", "UNASSIGN", "RELEASE", "GO", "NEXT", "BACK", "STOP", "EXEC", "FADER"):
                if parts[1:] == ["RELEASE"] or parts[1:3] == ["STOP", "ALL"]:
                    self.disarm(send=False)
                elif parts[1] in ("PAGE", "ASSIGN", "UNASSIGN", "RELEASE"):
                    self.disarm()
                self.inspect()
        return False

    def destroyed(self, event):
        if event.widget == self.win and not self.closed:
            self.closed = True
            self.stop_timer()
            self.disarm()
            if getattr(self.desk, "remotes", None) is self:
                self.desk.remotes = None

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop_timer()
        self.disarm()
        if getattr(self.desk, "remotes", None) is self:
            self.desk.remotes = None
        self.win.destroy()
