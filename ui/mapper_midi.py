"""Messages MIDI de cue. La programmation ne détient jamais le droit d'émettre."""
from collections import deque
from dataclasses import dataclass, field
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cues3, cue_lists
    from .mapper_bindings import notified_revision
    from .gridview import BG, PANEL, INK, LIVE, GOLD, DIM, ERROR, desktop_metrics, edited, number, watch_write
    from .midi_ports import MAX, REPLACEMENTS, TAGS, decoded, enable, fields, parse_status, visible
else:
    import surface_cue_number as cues3, cue_lists
    from mapper_bindings import notified_revision
    from gridview import BG, PANEL, INK, LIVE, GOLD, DIM, ERROR, desktop_metrics, edited, number, watch_write
    from midi_ports import MAX, REPLACEMENTS, TAGS, decoded, enable, fields, parse_status, visible


KINDS = {"NOTE": "Note", "CC": "Contrôle", "PC": "Programme"}
TYPES = {value: code for code, value in KINDS.items()}
PAGE = 8
LIMIT = 9600
READERS = ("MIDI", "MCLIVE", "MCVIEW")
ACTIONS = ("ARM", "OFF")



def counter(text, title, low=0, high=MAX):
    n = number(text, title, low, high)
    if str(n) != text:
        raise ValueError(f"{title} non canonique.")
    return n


def location(text):
    return cues3.parse_address(text)


def selection(text):
    return cue_lists.selection(text, ordered=False)


class Row(NamedTuple):
    slot: int
    port: int
    kind: str
    channel: int
    target: int
    value: int

    @property
    def packets(self):
        ch = self.channel-1
        if self.kind == "NOTE":
            return bytes((0x90+ch, self.target, self.value)), bytes((0x80+ch, self.target, 0))
        if self.kind == "PC":
            return (bytes((0xC0+ch, self.target)),)
        return (bytes((0xB0+ch, self.target, self.value)),)

    @property
    def token(self):
        # Le contrat du moteur complète chaque PC sur trois octets. Le fil en garde deux.
        return "".join(packet.ljust(3, b"\0").hex().upper() for packet in self.packets)

    @property
    def wire(self):
        return "   /   ".join(packet.hex(" ").upper() for packet in self.packets)

    def command(self, cue):
        value = "" if self.kind == "PC" else f" {self.value}"
        return f"MCSET {cue} {self.slot} {self.port} {self.kind} {self.channel} {self.target}{value}"

    def cells(self):
        label = "Note ON + OFF" if self.kind == "NOTE" else f"{KINDS[self.kind]} ({self.kind})"
        return (self.slot, self.port, label, self.channel, self.target,
                "—" if self.kind == "PC" else self.value, self.wire)


def record(items):
    if len(items) != 6 or items[2] not in KINDS:
        raise ValueError("Rang MIDI incomplet ou type inconnu.")
    slot, port, kind, channel, target, value = items
    return Row(counter(slot, "Rang", 1, 16), counter(port, "Sortie", 1, 65535), kind,
               counter(channel, "Canal", 1, 16),
               counter(target, "Numéro", 0, 119 if kind == "CC" else 127),
               counter(value, "Vélocité" if kind == "NOTE" else "Valeur",
                       1 if kind == "NOTE" else 0, 0 if kind == "PC" else 127))


def check_rows(rows):
    previous = 0
    counts = {}
    for row in rows:
        if previous >= row.slot:
            raise ValueError("Rangs MIDI répétés ou dans le désordre.")
        previous = row.slot
        total = counts.get(row.port, 0)+len(row.packets)
        if total > 16:
            raise ValueError(f"Sortie {row.port} limitée à 16 messages par cue. Une note en utilise deux.")
        counts[row.port] = total


class Cue(NamedTuple):
    address: str
    identity: int
    rows: tuple
    revision: int

    def group(self, port):
        rows = tuple(r for r in self.rows if r.port == port)
        if not self.identity or not rows:
            raise ValueError(f"Aucun message pour la sortie {port} dans la cue {self.address}.")
        return rows

    def updated(self, slot, row):
        updated = {r.slot: r for r in self.rows}
        if row:
            updated[slot] = row
        elif not updated.pop(slot, None):
            raise ValueError("Choisir un rang existant.")
        result = tuple(sorted(updated.values()))
        check_rows(result)
        return self._replace(rows=result, revision=self.revision+1)


def parse_cue(items, expected):
    if len(items) < 5:
        raise ValueError("Relevé de cue MIDI incomplet.")
    address, exists, identity, total, rev = fields(items[:4]+items[-1:],
                                                     ("cue", "exists", "identity", "total", "revision"))
    location(address)
    n = counter(total, "Nombre de rangs", 0, 16)
    identity = counter(identity, "Identité de cue")
    if (address != expected or exists != str(int(bool(identity))) or not identity and n or n+5 != len(items)):
        raise ValueError("Adresse, identité ou nombre de rangs MIDI incohérents.")
    rows = tuple(record(item.split("@")) for item in items[4:-1])
    check_rows(rows)
    return Cue(address, identity, rows, counter(rev, "Révision"))


class Active(NamedTuple):
    generation: int
    valid: bool
    queued: int
    rejected: int
    addresses: tuple
    serial: int | None = None


class Status(NamedTuple):
    revision: int
    plans: dict

    def targets(self):
        # Les compteurs et la validité d'un plan ne changent pas la cible de sa coupure.
        return {port: (self.revision, plan.generation, plan.serial, plan.addresses) for port, plan in self.plans.items()}


def parse_live(items, *, identified=False):
    rev, total = fields(items[:2], ("revision", "total"))
    if identified and items[2:3] != ["plans=1"]:
        raise ValueError("Identifiants de plans MIDI absents. Vérifier la version du moteur.")
    rows = items[3:] if identified else items[2:]
    if counter(total, "Nombre de plans", 0, 8) != len(rows):
        raise ValueError("Table de plans incomplète.")
    plans, generations = {}, set()
    previous = 0
    for token in rows:
        parts = token.split("@")
        if len(parts) != (7 if identified else 6):
            raise ValueError("Plan de sortie MIDI incomplet.")
        serial = counter(parts.pop(5), "Armement", 1) if identified else None
        port, generation, valid, sent, refused, text = parts
        port = counter(port, "Sortie", 1, 65535)
        generation = counter(generation, "Génération", 1)
        addresses = tuple(text.split(","))
        coords = tuple(location(a) for a in addresses)
        if (not 1 <= len(coords) <= 64 or coords != tuple(sorted(set(coords)))
                or port <= previous or generation in generations or valid not in ("0", "1")):
            raise ValueError("Plan MIDI ambigu ou hors limites.")
        previous = port
        generations.add(generation)
        plans[port] = Active(generation, valid == "1", counter(sent, "Groupes en file"),
                             counter(refused, "Groupes refusés"), addresses, serial)
    return Status(counter(rev, "Révision"), plans)


class Output(NamedTuple):
    source: int
    generation: int
    key: str

    @property
    def title(self):
        return f"Sortie {self.source}   ·   Génération {self.generation}   ·   Identifiant {decoded(self.key, 256)}"


def output_for(port, links):
    link = links.get(port)
    if not link or link.state != "ON":
        raise ValueError("Choisir une sortie active dans la fenêtre Ports MIDI.")
    return Output(link.source, link.generation, link.key)


class Review(NamedTuple):
    revision: int
    output: Output
    cues: tuple

    @property
    def addresses(self):
        return tuple(cue.address for cue in self.cues)

    @property
    def lines(self):
        return tuple((cue.address, row) for cue in self.cues for row in cue.group(self.output.source))

    @property
    def size(self):
        return sum(len(row.packets) for _, row in self.lines)

    def command(self, tag):
        out = self.output
        rows = []
        for cue in self.cues:
            token = "".join(row.token for row in cue.group(out.source))
            rows.append(f"{cue.address}@{cue.identity}@{token}")
        command = f"MCLIVE ARM {tag} PLANS {self.revision} {out.source} {out.generation} {out.key} "+" ".join(rows)
        if len(command.encode("ascii")) > LIMIT:
            raise ValueError("Plan trop long. Choisir moins de cues.")
        return command


def make_review(state, outputs, endpoint, addresses, cues):
    if not 1 <= len(addresses) <= 64 or selection(" ".join(addresses)) != addresses or len(cues) != len(addresses):
        raise ValueError("Liste de cues incomplète ou modifiée.")
    if output_for(endpoint.source, outputs) != endpoint:
        raise ValueError("La sortie ou sa génération a changé.")
    if endpoint.source in state.plans:
        raise ValueError("Retirer d’abord le plan de cette sortie.")
    ordered = tuple(cues.get(key) for key in addresses)
    for address, cue in zip(addresses, ordered):
        if not cue or cue.revision != state.revision or cue.address != address:
            raise ValueError("Les cues doivent appartenir à la même révision du spectacle.")
        check_rows(cue.rows)
        cue.group(endpoint.source)
    result = Review(state.revision, endpoint, ordered)
    result.command(MAX)
    return result


class Write(NamedTuple):
    verb: str
    deadline: float
    tag: int | None = None
    payload: str = ""
    cue: Cue | None = None
    review: Review | None = None
    target: tuple | None = None
    serial: int | None = None


@dataclass
class Batch:
    purpose: str
    addresses: tuple
    context: object
    deadline: float
    pending: dict = field(default_factory=dict)
    cues: dict = field(default_factory=dict)
    issued: int = 0
    invalidated: bool = False
    status: Status | None = None
    outputs: dict | None = None


def bar(parent, side="top"):
    line = tk.Frame(parent, bg=parent["bg"])
    line.pack(side=side, fill="x", pady=3)
    return line


def label(parent, text="", color=DIM, size=13, side="left", **options):
    item = tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                    font=("Helvetica", -size, "bold"), **options)
    item.pack(side=side, padx=(0, 6))
    return item


def button(parent, text, action, side="left"):
    item = ttk.Button(parent, text=text, style="MC.TButton", width=0, command=action)
    item.pack(side=side, padx=(0, 5), ipady=3)
    return item


def entry(parent, var, width, values=None, fixed=False, fill=False):
    kwargs = dict(textvariable=var, width=width, font=("Helvetica", -14))
    if values is None:
        item = ttk.Entry(parent, **kwargs)
    else:
        item = ttk.Combobox(parent, values=values, state="readonly" if fixed else "normal", **kwargs)
    item.pack(side="left", padx=(0, 7), ipady=4, fill="x" if fill else "none", expand=fill)
    return item


def tree(parent, columns, height=PAGE):
    frame = tk.Frame(parent, bg=PANEL)
    frame.pack(fill="both", expand=True, pady=(6, 8))
    item = ttk.Treeview(frame, columns=tuple(range(len(columns))), show="headings", height=height,
                        selectmode="browse", style="MC.Treeview")
    for n, (caption, width) in enumerate(columns):
        item.heading(n, text=caption, anchor="w")
        item.column(n, width=width, minwidth=36, anchor="w", stretch=True)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=item.yview)
    scroll.pack(side="right", fill="y")
    item.configure(yscrollcommand=scroll.set)
    item.pack(fill="both", expand=True)
    return item


class MapperMidi:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        self.win.title("GrandFA   /   MadMapper · MIDI de cue")
        self.win.geometry(f"{max(960, min(1100, self.win.winfo_screenwidth()-42))}x"
                          f"{max(610, min(716, self.win.winfo_screenheight()-92))}")
        self.win.minsize(960, 610)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.closed = self.confirming = self.syncing = False
        self.timer = self.process = self.batch = self.write = self.state = None
        self.remap = self.review = self.cue = None
        self.remap_tags = deque(maxlen=32)
        self.high = self.floor = self.page = self.next_poll = self.epoch = 0
        self.checked = set()
        self.picked = ()
        self.outputs = {}
        self.ready = False
        self.address = tk.StringVar(self.win, "1:1")
        self.slot = tk.StringVar(self.win, "1")
        self.port = tk.StringVar(self.win, "1")
        self.kind = tk.StringVar(self.win, KINDS["NOTE"])
        self.channel = tk.StringVar(self.win, "1")
        self.target = tk.StringVar(self.win, "60")
        self.value = tk.StringVar(self.win, "127")
        self.destination = tk.StringVar(self.win)
        self.listing = tk.StringVar(self.win)
        self.edit_fields = self.slot, self.port, self.kind, self.channel, self.target, self.value
        self.layout()
        for var in (self.address, *self.edit_fields):
            watch_write(self.win, var, self.changed)
        for var in (self.destination, self.listing):
            watch_write(self.win, var, self.request_changed)
        self.win.bind("<Escape>", self.cancel)
        self.controls()
        self.tick()

    def layout(self):
        style = ttk.Style(self.win)
        style.configure("MC.TButton", font=("Helvetica", -14), padding=(8, 3))
        style.configure("MC.Treeview", rowheight=24, font=("Helvetica", -14))
        style.configure("MC.Treeview.Heading", font=("Helvetica", -13, "bold"))
        header = bar(self.win)
        label(header, "MadMapper   /   MIDI", INK, 18)
        self.status = label(header, "En attente du moteur", GOLD, 13, width=40)
        self.stop_button = button(header, "Couper tous les plans", self.off, "right")
        self.reload_button = button(header, "Actualiser", self.refresh, "right")
        self.info = tk.Label(self.win, bg=BG, fg=DIM, height=2, justify="left", anchor="w",
                             wraplength=895, font=("Helvetica", -14, "bold"))
        self.info.pack(side="bottom", fill="x", pady=(6, 0))
        self.book = ttk.Notebook(self.win)
        self.book.pack(fill="both", expand=True, pady=(5, 0))
        edit, plan, live = [tk.Frame(self.book, bg=PANEL, padx=10, pady=7) for _ in range(3)]
        for panel, caption in ((edit, "   1   Messages de cue   "), (plan, "   2   Revue et armement   "),
                               (live, "   3   Sorties et plans actifs   ")):
            self.book.add(panel, text=caption)

        line = bar(edit)
        label(line, "Séquence:cue", INK)
        self.address_entry = entry(line, self.address, 12)
        self.address_entry.bind("<Return>", self.read)
        self.read_button = button(line, "Lire", self.read)
        self.cue_info = label(line, "", LIVE)
        self.add_button = button(line, "Ajouter au plan", self.add, "right")
        columns = (("Rang", 55), ("Sortie", 64), ("Message", 145), ("Canal", 65), ("Nº", 52),
                   ("Valeur", 69), ("Octets MIDI", 210))
        self.records = tree(edit, columns)
        self.records.bind("<<TreeviewSelect>>", self.pick)
        line = bar(edit)
        label(line, "Rang")
        entry(line, self.slot, 4)
        label(line, "Sortie")
        self.port_combo = entry(line, self.port, 7, ())
        label(line, "Type")
        entry(line, self.kind, 12, tuple(TYPES), True)
        label(line, "Canal")
        entry(line, self.channel, 4)
        label(line, "Nº")
        entry(line, self.target, 5)
        self.value_title = label(line, "Vélocité")
        self.value_entry = entry(line, self.value, 5)
        self.preview = label(bar(edit), "", INK, 14)
        line = bar(edit)
        self.new_button = button(line, "Rang libre", self.new)
        self.save_button = button(line, "Enregistrer le rang", self.save)
        self.drop_button = button(line, "Retirer le rang…", self.drop)
        self.remap_button = button(line, "Réattribuer…", self.open_remap)
        label(line, "Toute édition coupe les plans MIDI.", GOLD, 13, wraplength=170)

        line = bar(plan)
        label(line, "Sortie", INK)
        self.dest_combo = entry(line, self.destination, 8, (), True)
        label(line, "Cues")
        entry(line, self.listing, 24, fill=True)
        self.prepare_button = button(line, "Préparer la revue", self.prepare)
        button(line, "Annuler", self.cancel)
        self.destination_label = label(bar(plan), "", INK, 13, wraplength=810, height=4)
        self.destination_label.configure(font=("Courier", -12, "bold"))
        self.rows = tree(plan, (("Cue", 105), *columns))
        line = bar(plan)
        self.back_button = button(line, "  ‹  ", lambda: self.turn(-1))
        self.page_label = label(line, "Aucune page", INK)
        self.forward_button = button(line, "  ›  ", lambda: self.turn(1))
        self.check_button = button(line, "Page vérifiée", self.check)
        self.arm_button = button(line, "Armer la sortie…", self.arm, "right")
        self.tally = label(line, "", LIVE, 13)
        line = bar(plan)
        self.remap_review = button(line, "Réattribuer le rang…", self.open_remap, "right")
        self.rows.bind("<<TreeviewSelect>>", lambda _: self.controls())
        label(line, "Exemple 1:1-8 2:3   ·   Choisir un rang pour le réattribuer. Vérifier MadMapper.", GOLD)

        line = bar(live)
        label(line, "État des sorties connues du moteur", INK, 15)
        button(line, "Ports MIDI…", lambda: self.desk.open_midi_ports(), "right")
        self.targeted = button(line, "Couper le plan choisi", self.off_selected, "right")
        self.sessions = tree(live, (("Sortie", 72), ("Génération", 127), ("Port", 95),
                                    ("Plan", 105), ("Cues", 62), ("En file", 119), ("Refusés", 119)), 6)
        self.sessions.bind("<<TreeviewSelect>>", self.details)
        self.link_info = label(bar(live), "", INK, 13, height=4, wraplength=810)
        self.link_info.configure(font=("Courier", -12, "bold"))
        frame = bar(live)
        self.addresses = tk.Text(frame, bg=BG, fg=INK, relief="flat", wrap="word", width=50, height=3,
                                 state="disabled", font=("Helvetica", -14), padx=7, pady=4)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.addresses.yview)
        scroll.pack(side="right", fill="y")
        self.addresses.configure(yscrollcommand=scroll.set)
        self.addresses.pack(fill="both", expand=True)
        label(bar(live), "Fermer cette fenêtre conserve les plans actifs. Les compteurs ne confirment pas la réception.", GOLD)

    def say(self, text, color=DIM):
        if not self.closed:
            self.info.configure(text=text[:222], fg=color)

    def busy(self):
        return bool(self.remap or self.confirming or self.write or self.batch and self.batch.purpose != "POLL")

    def revision_floor(self):
        # DESKVIEW est consommé par le bandeau, y compris pendant un dialogue
        # de confirmation. N'utiliser que sa borne validée pour ce moteur.
        feed = getattr(getattr(self.desk, "readout", None), "feed", None)
        if (feed is not None and self.process is not None and self.process is self.desk.proc
                and feed.process is self.process):
            self.floor = max(self.floor, feed.floor)
        return self.floor

    def available(self):
        if (not self.ready or self.busy() or not self.connected() or not self.state
                or self.state.revision < self.revision_floor()):
            return False
        # Un sondage peut avoir déjà annoncé un autre plan avant la réponse des ports.
        incoming = self.batch and self.batch.status
        return not incoming or (incoming.revision == self.state.revision
                                and incoming.targets() == self.state.targets())

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def values(self):
        return tuple(var.get() for var in self.edit_fields)

    def row(self):
        slot, port, kind, channel, target, value = self.values()
        code = TYPES.get(kind)
        return record((slot, port, code, channel, target, "0" if code == "PC" else value))

    def eligible(self):
        return bool(self.cue and self.cue.identity and self.address.get() == self.cue.address
                    and self.state and self.state.revision == self.cue.revision >= self.revision_floor())

    def controls(self):
        if self.closed:
            return
        can = self.available()
        edit = can and self.eligible()
        checking = self.review is not None
        enable(self.stop_button, self.connected())
        enable(self.reload_button, self.connected() and not self.busy())
        enable(self.read_button, self.connected() and not self.busy())
        enable(self.add_button, edit and self.cue.rows)
        enable(self.new_button, edit and len(self.cue.rows) < 16)
        enable(self.prepare_button, can and self.destination.get() and self.listing.get())
        enable(self.back_button, checking and self.page > 0 and not self.busy())
        enable(self.forward_button, checking and self.page+1 < self.pages() and not self.busy())
        enable(self.check_button, checking and can and self.page not in self.checked)
        enable(self.arm_button, checking and can and len(self.checked) == self.pages())
        enable(self.targeted, self.connected() and self.chosen() is not None and not self.confirming)
        pc = self.kind.get() == KINDS["PC"]
        self.value_title.configure(text="Vélocité" if self.kind.get() == KINDS["NOTE"] else "Valeur")
        enable(self.value_entry, not pc)
        try:
            slot = counter(self.slot.get(), "Rang", 1, 16)
        except ValueError:
            slot = None
        old = next((r for r in self.cue.rows if r.slot == slot), None) if self.cue else None
        enable(self.remap_review, checking and can and self.rows.selection())
        enable(self.remap_button, edit and old and self.records.selection() == (str(slot),))
        enable(self.drop_button, edit and old)
        self.save_button.configure(text="Remplacer le rang…" if old else "Enregistrer le rang")
        try:
            row = self.row()
            if self.cue:
                self.cue.updated(row.slot, row)
            suffix = ("sortie active" if self.ready and self.outputs.get(row.port) and self.outputs[row.port].state == "ON"
                      else "programmation hors ligne")
            self.preview.configure(text=f"{row.wire}   ·   {suffix}", fg=INK)
            enable(self.save_button, edit and row != old)
        except ValueError as exc:
            self.preview.configure(text=str(exc), fg=GOLD)
            enable(self.save_button, False)

    def open_remap(self):
        if self.remap:
            self.remap.win.lift()
            return
        if not self.available():
            return
        if __package__:
            from .midi_remap import Remap
        else:
            from midi_remap import Remap
        try:
            if self.book.index("current") == 1:
                if not self.review or not self.rows.selection():
                    raise ValueError("Choisir un rang dans la revue.")
                index = self.page*PAGE+self.rows.index(self.rows.selection()[0])
                address, row = self.review.lines[index]
                cue = next(c for c in self.review.cues if c.address == address)
                listing = " ".join(self.review.addresses)
            else:
                if not self.eligible() or not self.records.selection():
                    raise ValueError("Choisir un rang enregistré dans la cue.")
                cue, row = self.cue, self.row()
                if row not in cue.rows or self.records.selection() != (str(row.slot),):
                    raise ValueError("Sélectionner le rang enregistré ou valider sa modification avant la copie.")
                listing = cue.address
            self.batch = None  # Un sondage en vol ne fait pas partie de la revue.
            self.clear_review()
            self.remap = Remap(self, cue, row, listing)
            self.controls()
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def changed(self, variable=None, *_):
        if self.closed or self.syncing:
            return
        self.epoch += 1
        if variable == str(self.slot):
            picked = self.records.selection()
            if picked and picked != (self.slot.get(),):
                self.records.selection_remove(*picked)  # Saisie manuelle d'un autre rang.
            if not self.records.selection():
                self.picked = ()
        if self.remap:
            self.remap.check_source()
        if self.batch and self.batch.purpose in ("PREARM", "PREPARE"):
            self.batch = None
            self.say("Préparation modifiée. Refaire la revue avant l’armement.", GOLD)
        self.clear_review()
        self.controls()

    def request_changed(self, *_):
        if self.closed or self.syncing:
            return
        self.changed()
        self.describe_output()

    def pick(self, _=None):
        selected = self.picked = self.records.selection()
        if not self.cue or not selected:
            if self.remap:
                self.remap.check_source()
            return
        row = next((r for r in self.cue.rows if str(r.slot) == selected[0]), None)
        if row:
            self.syncing = True
            for var, value in zip(self.edit_fields, row._replace(kind=KINDS[row.kind])):
                var.set(str(value))
            self.syncing = False
            self.changed()

    def new(self):
        if self.eligible():
            used = {r.slot for r in self.cue.rows}
            free = next((n for n in range(1, 17) if n not in used), None)
            if free:
                self.records.selection_remove(self.records.selection())
                self.slot.set(str(free))

    def open_address(self, sid, cue):
        if self.connected() and not self.confirming and not self.write and (
                not self.batch or self.batch.purpose in ("READ", "POLL")):
            address = f"{sid}:{cue}"
            location(address)
            self.batch = None
            self.book.select(0)
            self.address.set(address)
            self.read()

    def read(self, _=None):
        if self.connected() and not self.busy():
            try:
                location(self.address.get())
                self.clear_review()
                self.start_read("READ", (self.address.get(),))
            except ValueError as exc:
                self.say(str(exc), ERROR)
        return "break"

    def refresh(self):
        if self.connected() and not self.busy():
            try:
                location(self.address.get())
            except ValueError:
                self.say("Adresse de cue incorrecte. Seuls les états des sorties sont actualisés.", GOLD)
                self.start_read("REFRESH")
            else:
                self.read()

    def add(self):
        if not self.available() or not self.eligible():
            return
        address = self.cue.address
        try:
            text = self.listing.get().strip()
            if address not in (selection(text) if text else ()):
                text = (text+" "+address).strip()
                selection(text)
                self.listing.set(text)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.book.select(1)
        self.say("Choisir la sortie puis préparer la revue de ses messages.")

    def present(self, cue):
        self.picked = ()
        self.cue = cue
        self.records.delete(*self.records.get_children())
        if not cue:
            self.cue_info.configure(text="Relire la cue avant de modifier ses rangs.", fg=GOLD)
            return
        if not cue.identity:
            self.cue_info.configure(text=f"Cue {cue.address} absente", fg=GOLD)
            return
        self.cue_info.configure(text=f"Cue {cue.address}   ·   {len(cue.rows)} / 16 rangs   ·   Rév. {cue.revision}", fg=LIVE)
        for row in cue.rows:
            self.records.insert("", "end", iid=str(row.slot), values=row.cells())

    def confirm(self, title, text):
        epoch, proc = self.epoch, self.process
        self.confirming = True
        self.controls()
        try:
            accepted = messagebox.askyesno(title, text, parent=self.win, default="no", icon="warning")
        finally:
            self.confirming = False
            # Une reconnexion pendant le dialogue a pu différer la première lecture.
            if self.process is not proc and self.connected() and not self.ready and not self.batch:
                self.refresh()
            self.controls()
        return accepted and self.available() and self.epoch == epoch and self.process is proc

    def save(self):
        self.edit(False)

    def drop(self):
        self.edit(True)

    def edit(self, remove):
        if not self.available() or not self.eligible():
            return
        cue = self.cue
        picked = self.records.selection()
        if picked and picked != self.picked:
            # Le numéro peut déjà être le bon alors que les champs viennent encore de l'ancien rang.
            self.pick()
            self.say("Rang modifié. Vérifier avant de recommencer.", GOLD)
            return
        try:
            slot = counter(self.slot.get(), "Rang", 1, 16)
            row = None if remove else self.row()
            before = next((r for r in cue.rows if r.slot == slot), None)
            if row == before:
                raise ValueError("Le rang est inchangé ou absent.")
            expected = cue.updated(slot, row)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        if before or self.state.plans:
            details = [f"Cue {cue.address}   ·   Rang {slot}"]
            if before:
                details.append(f"Avant   ·   Sortie {before.port}   ·   {before.wire}")
            if row:
                details.append(f"Après   ·   Sortie {row.port}   ·   {row.wire}")
            if self.state.plans:
                details.append("Cette édition coupe tous les plans MIDI actifs.")
            details.append("Retirer ce rang du spectacle ?" if remove else "Enregistrer cette modification ?")
            targets = self.state.targets()
            if not self.confirm("Message MIDI de cue", "\n\n".join(details)) or self.cue != cue:
                return
            if self.records.selection() != picked or self.state.targets() != targets:
                self.say("Rang ou plans modifiés pendant la confirmation. Vérifier avant de recommencer.", GOLD)
                return
        payload = f"MCDROP {cue.address} {slot}" if remove else row.command(cue.address)
        self.clear_review()
        self.send(Write("EDIT", time.monotonic()+5, payload=payload, cue=expected),
                  f"MCEDIT {cue.revision} {payload}")

    def endpoint(self):
        return output_for(number(self.destination.get(), "Sortie", 1), self.outputs)

    def describe_output(self):
        if self.closed:
            return
        try:
            text = self.endpoint().title
        except ValueError:
            text = ("Sélectionner une sortie déjà ouverte. Aucun port n’est ouvert par cette fenêtre."
                    if self.outputs else "Aucune sortie disponible. Voir Sorties et plans actifs → Ports MIDI.")
        self.destination_label.configure(text=text)

    def clear_review(self):
        self.review = None
        self.checked.clear()
        self.page = 0
        self.show_page()

    def cancel(self, _=None):
        if not self.closed:
            if self.remap:
                self.remap.close()
            self.epoch += 1
            if self.batch and self.batch.purpose in ("PREPARE", "PREARM"):
                self.batch = None
            self.clear_review()
            self.controls()
            self.say("Revue locale annulée. Les plans déjà transmis restent à contrôler dans Sorties et plans actifs.")
        return "break"

    def prepare(self):
        if not self.available():
            return
        self.clear_review()
        try:
            output = self.endpoint()
            addresses = selection(self.listing.get())
            if output.source in self.state.plans:
                raise ValueError("Retirer le plan de cette sortie avant d’en préparer un autre.")
            self.start_read("PREPARE", addresses, (output, self.epoch, self.state.revision))
        except ValueError as exc:
            self.say(str(exc), ERROR)
            self.controls()

    def pages(self):
        return (len(self.review.lines)+PAGE-1)//PAGE if self.review else 0

    def show_page(self):
        self.rows.delete(*self.rows.get_children())
        if not self.review:
            self.tally.configure(text="")
            self.page_label.configure(text="Aucune page")
            return
        start = self.page*PAGE
        for address, row in self.review.lines[start:start+PAGE]:
            self.rows.insert("", "end", values=(address, *row.cells()))
        self.rows.yview_moveto(0)
        checked = self.page in self.checked
        self.page_label.configure(text=f"Page {self.page+1} / {self.pages()}" + ("   ·   Vérifiée" if checked else ""),
                                  fg=LIVE if checked else INK)
        self.tally.configure(text=f"{len(self.checked)} / {self.pages()} vérifiées   ·   {self.review.size} messages")

    def turn(self, step):
        if self.review and not self.busy() and 0 <= self.page+step < self.pages():
            self.page += step
            self.show_page()
            self.controls()

    def check(self):
        if self.available() and self.review:
            self.checked.add(self.page)
            self.show_page()
            self.controls()
            if len(self.checked) == self.pages():
                self.say("Revue complète. Vérifier la destination et les affectations MadMapper avant d’armer.", GOLD)
            else:
                self.say("Page vérifiée. Parcourir les autres pages avec les flèches.")

    def arm(self):
        review = self.review
        if not self.available() or not review or self.checked != set(range(self.pages())):
            return
        ports = getattr(self.desk, "midi_ports", None)
        name = ""
        if ports and ports.process is self.process:
            device = ports.ports.get(review.output.key)
            if device and device.direction in ("OUT", "IO"):
                name = f"\nDernier inventaire local   ·   {device.name}"
        message = (f"{review.output.title}{name}\n\nRévision {review.revision}   ·   {len(review.cues)} cues"
                   f"   ·   {review.size} messages en tout\n\n"
                   "Les prochains départs de ces cues pourront émettre sur ce port, y compris les départs automatiques. "
                   "Des affectations MIDI et OSC en double peuvent déclencher deux fois la même action.\n\n"
                   "Les affectations dans MadMapper sont-elles vérifiées et cette sortie doit-elle être armée ?")
        if self.confirm("Armer les cues MIDI", message) and review is self.review:
            self.start_read("PREARM", context=(review, self.epoch))

    def session_rows(self):
        plans = self.state.plans if self.state else {}
        return sorted(set(self.outputs) | set(plans))

    def present_status(self):
        count = sum(1 for plan in self.state.plans.values() if plan.valid)
        issues = (any(row.rejected or not row.valid for row in self.state.plans.values())
                  or any(link.state == "FAULT" for link in self.outputs.values()))
        self.status.configure(text=f"{len(self.outputs)} sorties   ·   {count} plans armés   ·   Rév. {self.state.revision}",
                              fg=ERROR if issues else GOLD if count else LIVE)
        ports = tuple(str(n) for n, out in self.outputs.items() if out.state == "ON")
        self.dest_combo.configure(values=ports)
        self.port_combo.configure(values=ports)
        if self.destination.get() not in ports and self.destination.get():
            self.destination.set("")
        self.describe_output()
        names = self.session_rows()
        # Ne jamais reporter une sélection d'un plan sur une nouvelle génération.
        ids = set()
        for n in names:
            plan = self.state.plans.get(n)
            link = self.outputs.get(n)
            generation = plan.generation if plan else link.generation
            iid = f"{n}-{generation}"
            ids.add(iid)
            live = "Armé" if plan and plan.valid else "Périmé" if plan else "—"
            port = ("Actif" if link.state == "ON" else "Défaut") if link else "Absent"
            if link and plan and link.generation != generation:
                port = "Remplacé"
            values = (n, generation, port, live, len(plan.addresses) if plan else "—",
                      plan.queued if plan else "—", plan.rejected if plan else "—")
            if self.sessions.exists(iid):
                self.sessions.item(iid, values=values)
            else:
                self.sessions.insert("", "end", iid=iid, values=values)
            self.sessions.move(iid, "", "end")
        for iid in self.sessions.get_children():
            if iid not in ids:
                self.sessions.delete(iid)
        self.details()

    def chosen(self):
        picked = self.sessions.selection()
        if self.state and picked and self.state.revision >= self.revision_floor():
            n, gen = map(int, picked[0].split("-"))
            incoming = self.batch and self.batch.status
            if incoming and incoming.targets().get(n) != self.state.targets().get(n):
                return None
            plan = self.state.plans.get(n)
            if plan and plan.generation == gen and plan.serial is not None:
                return n, gen, plan.serial
        return None

    def details(self, _=None):
        if self.closed:
            return
        selected = self.sessions.selection()
        text = ("Choisir une ligne pour examiner son plan." if self.outputs else
                "Aucune sortie MIDI active. Le bouton Ports MIDI ouvre la gestion des liaisons.")
        addresses = "Aucune cue autorisée sur la sortie choisie."
        if selected and self.state:
            n = int(selected[0].split("-")[0])
            link = self.outputs.get(n)
            plan = self.state.plans.get(n)
            if link:
                text = Output(n, link.generation, link.key).title
                if link.state != "ON":
                    text = "Défaut de port. Consulter Ports MIDI avant de reprendre."
            if plan:
                addresses = "   ·   ".join(plan.addresses)
                if not plan.valid:
                    text = "Plan périmé. Retirer le plan et vérifier la génération du port avant une nouvelle revue."
        self.link_info.configure(text=text)
        if self.addresses.get("1.0", "end-1c") != addresses:
            self.addresses.configure(state="normal")
            self.addresses.delete("1.0", "end")
            self.addresses.insert("1.0", addresses)
            self.addresses.configure(state="disabled")
        enable(self.targeted, self.connected() and self.chosen() is not None and not self.confirming)

    def off_selected(self):
        target = self.chosen()
        if target:
            self.off(target)

    def off(self, target=None):
        if not self.connected():
            return
        if target is not None and target != self.chosen():
            return
        if self.remap:
            self.remap.close(reconcile=False)
        tag = next(TAGS) & MAX
        line = f"MCLIVE OFF {tag}"
        if target:
            line += f" PLANS {target[0]} {target[1]} {target[2]}"
        self.epoch += 1
        self.clear_review()
        # Toujours prioritaire, y compris pendant une relecture ou un armement non confirmé.
        self.send(Write("OFF", time.monotonic()+5, tag, target=target), line)

    def send(self, write, command):
        if not self.connected():
            return
        self.batch = None
        self.write = write
        self.controls()
        self.say("Attente de la confirmation du moteur…", GOLD)
        self.desk.dispatch(command)

    def start_read(self, purpose, addresses=(), context=None):
        if not self.connected() or self.write:
            return
        batch = Batch(purpose, addresses, context, time.monotonic()+4+len(addresses)*.12)
        self.batch = batch
        if purpose in ("PREPARE", "PREARM"):
            self.say("Vérification du spectacle, de la génération et du port MIDI…", GOLD)
        self.controls()
        commands = []
        for verb in ("MIDI", "MCLIVE"):
            tag = next(TAGS) & MAX
            batch.pending[tag] = (verb, None)
            commands.append(f"{verb} STATUS {tag}" + (" PLANS" if verb == "MCLIVE" else ""))
        for command in commands:
            if self.batch is batch:
                self.desk.dispatch(command)
        self.read_more(batch)

    def read_more(self, batch):
        # Quatre demandes en vol au plus pour ne pas saturer le flux du pupitre.
        while self.batch is batch and batch.issued < len(batch.addresses) and len(batch.pending) < 4:
            address = batch.addresses[batch.issued]
            batch.issued += 1
            tag = next(TAGS) & MAX
            batch.pending[tag] = ("MCVIEW", address)
            self.desk.dispatch(f"MCVIEW {address} {tag}")

    def answer(self, batch, tag, parts):
        verb, address = batch.pending.pop(tag)
        if verb == "MIDI":
            links = parse_status(parts).links.values()
            batch.outputs = {link.source: link for link in links if link.direction == "OUT"}
        elif verb == "MCLIVE":
            batch.status = parse_live(parts, identified=True)
            self.floor = max(self.floor, batch.status.revision)
            if batch.pending and batch.purpose == "POLL":
                self.controls()
        else:
            batch.cues[address] = parse_cue(parts, address)
        self.read_more(batch)
        if self.batch is batch and not batch.pending:
            self.finish(batch)

    def validate(self, batch):
        state = batch.status
        outputs = batch.outputs
        if state is None or outputs is None or len(batch.addresses) != len(batch.cues):
            raise ValueError("Relevé MIDI incomplet.")
        if state.revision < self.revision_floor():
            raise ValueError("Révision du spectacle périmée.")
        for cue in batch.cues.values():
            if cue.revision != state.revision:
                raise ValueError("Le spectacle a changé pendant la lecture des cues.")
            if (self.cue and self.cue.address == cue.address and self.cue.revision == cue.revision
                    and cue != self.cue):
                raise ValueError("Messages incohérents pour cette révision.")
        for port, link in outputs.items():
            old = self.outputs.get(port)
            if link.generation <= self.high:
                if (not old or old.generation != link.generation or old.key != link.key
                        or old.state == "FAULT" and link.state != "FAULT"):
                    raise ValueError("Génération de port périmée. Vérifier les liaisons MIDI.")
        for port, plan in state.plans.items():
            if plan.valid and output_for(port, outputs).generation != plan.generation:
                raise ValueError("Le plan et la sortie MIDI ne correspondent plus.")

    @staticmethod
    def verify(write, state):
        if write.verb == "ARM":
            review = write.review
            plan = state.plans.get(review.output.source)
            if (state.revision != review.revision or not plan or not plan.valid
                    or plan.generation != review.output.generation or plan.addresses != review.addresses
                    or plan.serial is None or write.serial is not None and plan.serial != write.serial):
                raise ValueError("L’armement n’est pas confirmé. Vérifier les sorties et les plans actifs.")
        elif write.verb == "OFF":
            if write.target is None:
                if state.plans:
                    raise ValueError("Coupure générale non confirmée.")
            else:
                port, generation, serial = write.target
                plan = state.plans.get(port)
                if plan and (plan.generation, plan.serial) == (generation, serial):
                    raise ValueError("Coupure du plan non confirmée.")
                if plan:
                    raise ValueError("Un autre plan occupe cette sortie. Vérifier sa sélection.")

    def finish(self, batch):
        if batch.invalidated:
            self.start_read("RECOVER")
            return
        self.validate(batch)
        state, outputs = batch.status, batch.outputs
        purpose = batch.purpose
        self.batch = None
        if self.review:
            link = outputs.get(self.review.output.source)
            if (state.revision != self.review.revision or not link or link.state != "ON"
                    or output_for(link.source, outputs) != self.review.output or link.source in state.plans):
                self.clear_review()
                self.say("Sortie, plan ou spectacle modifiés. Refaire la revue.", GOLD)
        if self.cue and self.cue.revision != state.revision:
            self.present(None)
            if purpose == "POLL":
                self.say("Spectacle modifié. Relire la cue avant de valider la saisie.", GOLD)
        if self.destination.get():
            old = next((link for n, link in self.outputs.items() if str(n) == self.destination.get()), None)
            if old and (old.source not in outputs or old.generation != outputs[old.source].generation):
                self.destination.set("")
        selected = self.sessions.selection()
        if selected and self.state:
            port = int(selected[0].split("-")[0])
            if self.state.targets().get(port) != state.targets().get(port):
                self.sessions.selection_remove(*selected)
        self.state, self.outputs = state, outputs
        self.high = max([self.high]+[out.generation for out in outputs.values()])
        self.ready = True
        self.next_poll = time.monotonic()+(1 if outputs or state.plans else 3)
        self.present_status()
        if purpose in ("REMAP", "REMAP_VERIFY"):
            if self.remap is batch.context:
                self.remap.read_done(batch)
        elif purpose == "READ":
            cue = batch.cues[batch.addresses[0]]
            if cue.address == self.address.get():
                self.present(cue)
                if cue.identity:
                    self.say("Choisir un rang ou saisir un nouveau message. Le numéro de sortie est celui des Ports MIDI.")
                else:
                    self.say("Cue absente. Lire une cue existante ou l’enregistrer d’abord dans le spectacle.", GOLD)
        elif purpose == "PREPARE":
            output, epoch, rev = batch.context
            if self.epoch != epoch or rev != state.revision:
                raise ValueError("Préparation modifiée. Relire les messages.")
            self.review = make_review(state, outputs, output, batch.addresses, batch.cues)
            self.show_page()
            self.say(f"Révision {rev}   ·   {len(batch.cues)} cues. Vérifier chaque page avant l’armement.", GOLD)
        elif purpose == "PREARM":
            review, epoch = batch.context
            if (self.review is not review or self.epoch != epoch or self.endpoint() != review.output
                    or selection(self.listing.get()) != review.addresses or len(self.checked) != self.pages()):
                raise ValueError("Confirmation annulée. Aucun ordre d’armement transmis.")
            tag = next(TAGS) & MAX
            self.send(Write("ARM", time.monotonic()+5, tag, review=review), review.command(tag))
        elif purpose == "VERIFY":
            write = batch.context
            self.verify(write, state)
            if write.verb == "EDIT":
                cue = batch.cues[write.cue.address]
                if cue != write.cue or state.plans:
                    raise ValueError("Le relevé ne confirme pas l’édition et la coupure des plans. Relire la cue.")
                self.present(cue if self.address.get() == cue.address else None)
                self.say(f"Cue {cue.address} actualisée. Aucun plan MIDI actif.", LIVE)
            elif write.verb == "ARM":
                if output_for(write.review.output.source, outputs) != write.review.output:
                    raise ValueError("La sortie a changé depuis l’armement.")
                self.book.select(2)
                out = write.review.output
                self.sessions.selection_set(f"{out.source}-{out.generation}")
                self.say(f"Sortie {out.source} armée. Les prochains départs autorisés pourront émettre.", GOLD)
            else:
                self.say("Coupure du plan confirmée." if write.target else "Tous les plans MIDI sont coupés.", LIVE)
        self.controls()

    def acknowledge(self, write, parts):
        if write.verb == "EDIT":
            if " ".join(parts[1:]) != write.payload:
                raise ValueError("Le moteur a confirmé une autre édition MIDI.")
            addresses = (write.cue.address,)
        else:
            if parts[2] != write.verb:
                raise ValueError("Confirmation d’une autre commande de plan MIDI.")
            # Un arrêt général reste disponible avec le dialogue historique.
            status = parse_live(parts[4:], identified=write.verb == "ARM" or write.target is not None)
            self.verify(write, status)
            if write.verb == "ARM":
                plan = status.plans[write.review.output.source]
                write = write._replace(serial=plan.serial)
            addresses = ()
        self.write = None
        self.clear_review()
        self.start_read("VERIFY", addresses, write)

    def forget(self):
        if self.remap:
            self.remap.close(reconcile=False)
        self.epoch += 1
        self.write = self.batch = None
        self.ready = False
        self.clear_review()
        self.present(None)
        self.destination.set("")
        self.dest_combo.configure(values=())
        self.port_combo.configure(values=())
        self.sessions.delete(*self.sessions.get_children())
        self.link_info.configure(text="")
        self.addresses.configure(state="normal")
        self.addresses.delete("1.0", "end")
        self.addresses.configure(state="disabled")
        self.status.configure(text="État à vérifier", fg=GOLD)
        self.controls()

    def fail(self, reason):
        reconcile = bool(self.write)
        self.forget()
        self.say(reason+" Aucun ordre n’est répété. Vérifier l’état des plans.", ERROR)
        if reconcile and self.connected():
            self.start_read("RECOVER")

    def reset(self, process):
        self.process = process
        self.state = None
        self.outputs = {}
        self.high = self.floor = 0
        self.forget()
        self.listing.set("")

    def synchronize(self):
        if self.batch and self.batch.purpose == "RECOVER":
            # Une rafale d'éditions ne doit pas produire deux lectures par notification.
            self.batch.invalidated = True
            return
        self.forget()
        self.say("Configuration modifiée. Relire la cue et préparer un nouveau plan.", GOLD)
        self.start_read("RECOVER")

    def _can_invalidate(self):
        # Une opération déjà transmise garde sa relecture de contrôle.
        return (self.ready and not self.write and not (self.remap and self.remap.sent)
                and (not self.batch or self.batch.purpose in ("POLL", "PREPARE", "PREARM", "REMAP")))

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        proc = self.desk.proc
        now = time.monotonic()
        if proc is None or proc.poll() is not None:
            if self.process is not None:
                self.reset(None)
            self.status.configure(text="Moteur déconnecté", fg=ERROR)
            self.say("Liaison perdue. Vérifier les sorties à la reprise. Aucun armement automatique.", ERROR)
        elif proc is not self.process:
            self.reset(proc)
            self.refresh()
        elif ((self.batch and now >= self.batch.deadline) or (self.write and now >= self.write.deadline)):
            self.fail("Réponse MIDI non reçue dans le délai.")
        elif self._can_invalidate() and self.state and self.state.revision < self.revision_floor():
            self.synchronize()
        elif self.remap:
            self.remap.tick(now)
        elif self.ready and not self.batch and not self.busy() and now >= self.next_poll:
            self.start_read("POLL")
        if not self.closed:
            self.timer = self.win.after(150, self.tick)

    def receive(self, message):
        head = message.split(" ", 2)
        if len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        kind, verb = head[:2]
        consumed = verb in ("MCVIEW", "MCLIVE", "MCPLAN", "MCCHANGE")
        if not self.connected():
            return consumed
        revision = notified_revision(message)
        newer = revision is not None and revision > self.floor
        if newer:
            self.floor = revision
        if message.startswith("OK page="):
            if newer and self._can_invalidate():
                self.synchronize()
            return False
        if verb in ("MCPLAN", "MCCHANGE"):
            key = verb, head[2].partition(" ")[0] if len(head) > 2 else ""
            if key in self.remap_tags:
                return True
            if self.remap:
                self.remap.receive(message)
            elif verb == "MCCHANGE" and kind == "OK":
                self.synchronize()
            return True
        if message.startswith("ERR commande appliquée "):
            self.synchronize()
            self.say("Édition appliquée, AUTOSAVE suspendu. Vérifier les cues et sauvegarder le spectacle.", ERROR)
            return False
        parts = message.split()
        operation = parts[2] if len(parts) > 2 else ""
        if kind == "OK" and verb in REPLACEMENTS:
            self.listing.set("")
            self.synchronize()
            return False
        if kind == "OK" and (verb == "RELEASE" or parts[1:3] == ["STOP", "ALL"]
                             or verb == "MIDI" and operation in ("OUTPUT", "OFF")):
            self.synchronize()
            return False
        try:
            write, batch = self.write, self.batch
            if verb in ("MCSET", "MCDROP", "MCEDIT"):
                if write and write.verb == "EDIT":
                    if time.monotonic() >= write.deadline:
                        raise ValueError("Confirmation de cue périmée.")
                    if kind == "ERR":
                        raise ValueError("Édition refusée. "+visible(" ".join(parts[2:]))[:115])
                    self.acknowledge(write, parts)
                elif kind == "OK":
                    self.synchronize()
            elif verb in READERS:
                if verb == "MIDI" and operation != "STATUS":
                    return False
                index = 2 if verb == "MCVIEW" or verb == "MCLIVE" and kind == "ERR" else 3
                if len(parts) <= index or not re.fullmatch("#[0-9]{1,20}", parts[index]):
                    raise ValueError("Numéro de requête MIDI absent ou invalide.")
                tag = counter(parts[index][1:], "Requête")
                expects_write = write and write.tag == tag and verb == "MCLIVE"
                expects_read = batch and tag in batch.pending and batch.pending[tag][0] == verb
                if not expects_write and not expects_read:
                    if kind == "OK" and verb == "MCLIVE" and operation in ACTIONS and not write:
                        self.synchronize()
                    return consumed
                deadline = write.deadline if expects_write else batch.deadline
                if time.monotonic() >= deadline or len(message) > 65536:
                    raise ValueError("Réponse MIDI périmée ou trop longue.")
                if kind == "ERR":
                    raise ValueError("Refus du moteur. "+visible(" ".join(parts[index+1:]))[:122])
                if expects_write:
                    self.acknowledge(write, parts)
                elif verb != "MCVIEW" and operation != "STATUS":
                    raise ValueError("Opération MIDI inattendue.")
                else:
                    self.answer(batch, tag, parts[index+1:])
            elif edited(parts):
                if self.remap or self.review or self.cue or self.state and self.state.plans or self.batch or self.write:
                    self.synchronize()
        except ValueError as exc:
            self.fail(str(exc))
        return consumed

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.remap:
            self.remap.close(reconcile=False)
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.outputs.clear()
        self.state = self.cue = self.process = None
        self.batch = self.write = self.review = None
        if self.desk.mapper_midi is self:
            self.desk.mapper_midi = None
        if destroy:
            self.win.destroy()
