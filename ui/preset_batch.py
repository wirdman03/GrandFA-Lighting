"""Lots bornés de presets. Les valeurs capturées et les liens sont vérifiés avant l'unique édition."""
from collections import Counter, deque
from dataclasses import dataclass
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import BG, DIM, GOLD, ERROR, INK, LIVE, PANEL, desktop_metrics, edited, number, watch_write
    from .midi_ports import REPLACEMENTS, enable, visible
    from .programmer import PAGE as BANK, REQUESTS, Preset, attribute, read_page, signed
    from .preset_refs import (MAX, NOTES, PAGE, SOURCES, TAGS, Reference, compatible, delta,
                              formatted, ident, integer, pair, parse_refs, resolve)
else:
    from gridview import BG, DIM, GOLD, ERROR, INK, LIVE, PANEL, desktop_metrics, edited, number, watch_write
    from midi_ports import REPLACEMENTS, enable, visible
    from programmer import PAGE as BANK, REQUESTS, Preset, attribute, read_page, signed
    from preset_refs import (MAX, NOTES, PAGE, SOURCES, TAGS, Reference, compatible, delta,
                             formatted, ident, integer, pair, parse_refs, resolve)


ACTIONS = {"Fixer une valeur": "SET", "Sélection entière": "ALL",
           "ID sélectionné": "ID", "Relier et retirer": "RELINK"}
LABELS = {action: text for text, action in ACTIONS.items()}
COLUMNS = tuple(SOURCES)
LIMIT, TIMEOUT, REVIEW = 32, 6., 25.
HEAD = ("start", "total", "live", "count", "plan", "stats", "playback", "revision")


class Operation(NamedTuple):
    pid: int
    action: str
    arg: int | None

    def encode(self):
        if self.action in ("ALL", "ID"):
            return f"TAKE:{self.pid}:{self.arg if self.action == 'ID' else 'ALL'}"
        return f"{self.action}:{self.pid}:{self.arg}"

    @property
    def proposal(self):
        if self.action == "ALL":
            return "Tous"
        return {"ID": "ID ", "SET": "", "RELINK": "P"}[self.action]+str(self.arg)


def operation(pid, mode, text):
    source = ident(pid, "Preset à modifier")
    action = ACTIONS.get(mode)
    if action == "SET":
        arg = signed(text)
    elif action == "ALL":
        arg = None
    elif action in ("RELINK", "ID"):
        arg = ident(text, "Preset cible" if action == "RELINK" else "ID à capturer")
    else:
        raise ValueError("Choisir une action de la liste.")
    return Operation(source, action, arg)


def validate(draft, bank=None, program=None):
    """Même avec un catalogue partiel, chaque jeton envoyé est reconstruit depuis des entiers."""
    if not 1 <= len(draft) <= LIMIT:
        raise ValueError("Le lot doit contenir de 1 à 32 presets.")
    ids = {op.pid for op in draft}
    if len(ids) != len(draft):
        raise ValueError("Une seule action par preset source.")
    if program and program.blind:
        raise ValueError("Opération réservée au direct. Revenir au direct dans le programmeur.")
    for op in draft:
        if op.action not in LABELS or operation(str(op.pid), LABELS[op.action], str(op.arg)) != op:
            raise ValueError("Action de preset incorrecte.")
        if op.action == "RELINK" and op.arg in ids:
            raise ValueError(f"P{op.arg} ne peut pas être à la fois une cible et une source du lot.")
        preset = bank.rows.get(op.pid) if bank else None
        if bank and bank.total == len(bank.rows) and not preset:
            raise ValueError(f"P{op.pid} absent du catalogue.")
        if op.action == "RELINK" and bank:
            target = bank.rows.get(op.arg)
            if bank.total == len(bank.rows) and not target:
                raise ValueError(f"Remplaçant P{op.arg} absent.")
            if preset and target and not compatible(preset, target):
                raise ValueError("Le remplaçant doit avoir le même type et le même attribut.")
        if op.action == "SET" and preset:
            if preset.kind == "ABS" and op.arg < 0:
                raise ValueError("Valeur absolue de 0 à 65 535.")
            if preset.value == op.arg:
                raise ValueError(f"P{op.pid} a déjà cette valeur.")
        if op.action in ("ID", "ALL") and program:
            if not program.selection:
                raise ValueError("Sélectionner les projecteurs dans le programmeur.")
            if op.action == "ID" and program.selection == len(program.ids) and op.arg not in program.ids:
                raise ValueError(f"ID {op.arg} absent de la sélection.")
    return tuple(sorted(draft, key=lambda item: item.pid))


class Tally(NamedTuple):
    direct: int
    blind: int
    palette: int
    manual: int
    row: int
    cooked: int
    live: int
    changed: int
    clipped: int

    @property
    def total(self):
        return sum(self[:7])


class Change(NamedTuple):
    operation: Operation
    before: Preset
    after: Preset
    tally: Tally

    def encode(self):
        p, q = self.before, self.after
        middle = f"{p.ident}:{p.kind}:{p.attr}:{p.value}"
        return f"R:{middle}:{q.ident}:{q.value}" if self.operation.action == "RELINK" else f"V:{middle}:{q.value}"


class Link(NamedTuple):
    preset: int
    ref: Reference
    before: int
    after: int

    def order(self, p):
        # Le moteur parcourt d'abord les absolus puis les relatifs. Seuls les
        # calculs de recette entrelacent les deux couches d'un attribut.
        head = self.ref.position()[:-1]
        key = (self.ref.item, p.attr)
        layer = int(p.kind == "REL")
        if self.ref.source == "PALETTE":
            return head+(self.ref.item, self.preset)
        if self.ref.source == "ROW":
            return head+(self.ref.item,)
        if self.ref.source == "COOKED":
            return head+key+(layer,)
        return head+(layer,)+key


class Plan(NamedTuple):
    start: int
    total: int
    live: int
    changes: tuple
    links: tuple
    playback: tuple
    revision: int

    @property
    def signature(self):
        return self.total, self.live, self.changes, self.playback, self.revision

    @property
    def pages(self):
        return max(1, (self.total+PAGE-1)//PAGE)

    @property
    def draft(self):
        return tuple(change.operation for change in self.changes)

    @property
    def counts(self):
        return Tally(*(sum(column) for column in zip(*(c.tally for c in self.changes))))

    def body(self):
        return "PRESETLOT "+",".join(change.encode() for change in self.changes)

    def command(self):
        serial, count = self.playback
        return f"REFEDIT {self.revision} {serial}:{count} "+self.body()


def level(value, kind):
    return delta(value) if kind == "REL" else integer(value, "Absolu", 0, 65535)


def count_text(count, unit):
    return f"{count} {unit}"+("s" if count > 1 else "")


def check_capture(op, preset, program, expected):
    if program is None or op.action not in ("ALL", "ID"):
        return
    for fixture in ((op.arg,) if op.action == "ID" else program.ids):
        row = program.rows.get((fixture, preset.attr))
        if not row and program.total > len(program.rows):
            continue
        cell = row[int(preset.kind == "REL")] if row else "-"
        if not re.fullmatch(r"[+-]?[0-9]{1,5}", cell) or int(cell) != expected:
            raise ValueError(f"Capture différente de la valeur fixe du programmeur sur l’ID {fixture}.")


def parse_changes(tokens, stats, draft, bank, program):
    plans, tallies = tokens.split(","), stats.split(",")
    if len(plans) != len(draft) or len(tallies) != len(draft):
        raise ValueError("Nombre de presets ou de bilans incohérent.")
    extended = tallies[0].count("@") == 9
    changes, targets = {}, {}
    for op, token, summary in zip(draft, plans, tallies):
        relink = op.action == "RELINK"
        raw = token.split(":")
        if len(raw) != 6+relink or raw[0] != ("R" if relink else "V") or raw[2] not in ("ABS", "REL"):
            raise ValueError("Plan illisible.")
        pid, kind, attr = ident(raw[1]), raw[2], attribute(raw[3])
        if pid != op.pid or relink and ident(raw[5]) != op.arg:
            raise ValueError("Le plan vise un autre preset ou un autre remplaçant.")
        p = Preset(pid, kind, attr, level(raw[4], kind))
        q = Preset(op.arg if relink else pid, kind, attr, level(raw[-1], kind))
        if not relink and (p.value == q.value or op.action == "SET" and q.value != op.arg):
            raise ValueError("Valeur proposée différente de la demande.")
        if targets.setdefault(q.ident, q) != q:
            raise ValueError("Deux valeurs différentes pour le même remplaçant.")
        if bank and (bank.rows.get(pid, p) != p or relink and bank.rows.get(q.ident, q) != q):
            raise ValueError("Le catalogue et l’aperçu des modifications divergent.")
        check_capture(op, p, program, q.value)
        counts = summary.split("@")
        if len(counts) != 9+extended or ident(counts[0]) != pid:
            raise ValueError("Bilan de preset absent ou désordonné.")
        if not extended:
            counts.insert(3, "0")
        tally = Tally(*(integer(n, "Nombre de liens") for n in counts[1:]))
        if (max(tally.changed, tally.clipped) > tally.total or p.value == q.value and tally.changed
                or tally.palette > 128 or max(tally.direct, tally.blind) > 65535):
            raise ValueError("Totaux des liens incohérents.")
        change = Change(op, p, q, tally)
        if change.encode() != token:
            raise ValueError("Proposition de preset non canonique.")
        changes[pid] = change
    if extended and not any(c.tally.palette for c in changes.values()):
        raise ValueError("Le bilan étendu doit inclure une palette.")
    return changes


def parse_links(tokens, start, total, live, active, changes):
    observed = {pid: Counter() for pid in changes}
    previous, playing, rows = None, {}, []
    for index, token in enumerate(tokens, start):
        parts = token.split("@")
        if len(parts) != 7 or parts[1] not in SOURCES:
            raise ValueError("Lien de preset illisible.")
        pid, source, address, item, raw, old, new = parts
        pid = ident(pid)
        if pid not in changes or (source == "LIVE") != (index >= total-live):
            raise ValueError("Emplacement de lien inattendu.")
        if source in ("DIRECT", "BLIND", "PALETTE"):
            if address != "-":
                raise ValueError("Seule une cue peut porter une adresse de séquence.")
        else:
            sid, cue = pair(address, "Adresse")
            if source == "LIVE" and playing.setdefault(sid, cue) != cue:
                raise ValueError("Plusieurs cues en lecture pour une même séquence.")
        item, group = pair(item, "Rang et groupe") if source == "ROW" else (ident(item, "ID"), None)
        ref = Reference(source, address, item, group, delta(raw))
        change = changes[pid]
        p, q = change.before, change.after
        link = Link(pid, ref, level(old, p.kind), level(new, p.kind))
        if (link.before, link.after) != (resolve(p, ref.offset), resolve(q, ref.offset)):
            raise ValueError("Le calcul des valeurs avec décalage ne correspond pas à l’aperçu.")
        order = link.order(p)
        if previous is not None and previous >= order:
            raise ValueError("Liens en double ou désordonnés.")
        previous = order
        count = observed[pid]
        count[source] += 1
        count["changed"] += int(link.before != link.after)
        count["clipped"] += int(q.value+ref.offset != link.after)
        rows.append(link)
    if len(playing) > active:
        raise ValueError("Nombre de lectures incohérent.")
    for pid, counts in observed.items():
        tally = changes[pid].tally
        sample = Tally(*(counts[key] for key in (*COLUMNS, "changed", "clipped")))
        if any(n > allowed for n, allowed in zip(sample, tally)) or (
                max(tally.changed-sample.changed, tally.clipped-sample.clipped) > tally.total-sample.total):
            raise ValueError("Les totaux ne correspondent pas à cette page.")
    return tuple(rows)


def parse_plan(parts, operations, requested=0, bank=None, program=None):
    draft = validate(operations, bank, program)
    if not len(HEAD) <= len(parts) <= len(HEAD)+PAGE:
        raise ValueError("Aperçu incomplet ou trop long.")
    data = []
    for token, name in zip(parts[:6]+parts[-2:], HEAD):
        key, sep, value = token.partition("=")
        if key != name or not sep or not value:
            raise ValueError("Champ d’aperçu absent ou mal ordonné.")
        data.append(value)
    start, total, live, count, encoded, stats, playback, revision = data
    start, total = integer(start, "Début"), integer(total, "Total")
    live = integer(live, "Liens actifs", 0, total)
    if (start != requested or start % PAGE or start and start >= total
            or len(parts)-len(HEAD) != min(PAGE, total-start) or integer(count, "Presets") != len(draft)):
        raise ValueError("Page incomplète ou différente de la demande.")
    serial, sep, active = playback.partition(":")
    if not sep:
        raise ValueError("État des lectures absent.")
    marker = integer(serial, "Ordre de lecture"), integer(active, "Lectures en cours", 0, 65535)
    revision = integer(revision, "Révision")
    if (live and not marker[1] or bank and revision != bank.revision
            or program and revision != program.revision):
        raise ValueError("La révision ou le nombre de lectures a changé.")
    changes = parse_changes(encoded, stats, draft, bank, program)
    links = parse_links(parts[6:-2], start, total, live, marker[1], changes)
    page = Plan(start, total, live, tuple(changes.values()), links, marker, revision)
    if (page.counts.total, page.counts.live) != (total, live) or len(page.command()) > 4096:
        raise ValueError("Bilan incomplet ou proposition trop longue.")
    return page


class Request(NamedTuple):
    step: str
    tag: int | None
    deadline: float
    start: int = 0
    draft: tuple = ()
    pid: int = 0


@dataclass
class Review:
    first: Plan
    page: Plan
    deadline: float
    approved: bool = False


def row(parent):
    frame = tk.Frame(parent, bg=parent["bg"])
    frame.pack(fill="x", pady=2)
    return frame


def label(parent, text="", color=DIM, size=14, **opts):
    item = tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                    font=("Helvetica", -size, "bold"), **opts)
    item.pack(side="left", padx=(0, 5), fill="x", expand="width" in opts)
    return item


def button(parent, text, command, side="left"):
    item = ttk.Button(parent, text=text, width=0, command=command, style="PresetBatch.TButton")
    item.pack(side=side, padx=2, ipadx=max(0, (46-item.winfo_reqwidth())//2),
              ipady=max(0, (42-item.winfo_reqheight())//2))
    return item


def entry(parent, variable, width):
    item = ttk.Entry(parent, textvariable=variable, width=width, font=("Helvetica", -15))
    item.pack(side="left", padx=(0, 5), ipady=4)
    return item


def table(parent, columns, height):
    box = tk.Frame(parent, bg=PANEL)
    box.pack(fill="both", expand=True, pady=3)
    widget = ttk.Treeview(box, columns=tuple(range(len(columns))), height=height,
                          show="headings", selectmode="browse", style="PresetBatch.Treeview")
    for i, (name, width) in enumerate(columns):
        widget.heading(i, text=name, anchor="w")
        widget.column(i, width=width, minwidth=38, anchor="w")
    scroll = ttk.Scrollbar(box, orient="vertical", command=widget.yview)
    scroll.pack(side="right", fill="y")
    widget.configure(yscrollcommand=scroll.set)
    widget.pack(fill="both", expand=True)
    widget.tag_configure("playing", background="#d7f6e9", foreground="#112e23")
    widget.tag_configure("clip", background="#ffe9c6", foreground="#502709")
    return widget


class PresetBatch:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=7)
        self.win.title("GrandFA   /   Lots de presets")
        self.win.geometry(f"{max(944, min(1170, self.win.winfo_screenwidth()-42))}x"
                          f"{max(602, min(750, self.win.winfo_screenheight()-92))}")
        self.win.minsize(944, 602)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Deactivate>", self.hidden, add="+")
        self.win.bind("<Unmap>", self.hidden, add="+")
        self.closed = self.filling = False
        self.timer = self.pending = self.review = self.process = self.latest = None
        self.bank = self.program = self.first = self.page = self.last = None
        self.follow = self.notice = None
        self.incoming, self.draft, self.results = {}, {}, {}
        self.owned = deque(maxlen=128)
        self.section = 0
        self.pid = tk.StringVar(self.win)
        self.action = tk.StringVar(self.win, LABELS["SET"])
        self.arg = tk.StringVar(self.win)
        self.page_num = tk.StringVar(self.win, "1")
        self.bank_num = tk.StringVar(self.win, "1")
        self.layout()
        for variable in (self.pid, self.action, self.arg):
            watch_write(self.win, variable, self.changed)
        self.show(0)
        self.tick()

    def layout(self):
        style = ttk.Style(self.win)
        style.configure("PresetBatch.TButton", font=("Helvetica", -14), padding=(3, 3))
        style.configure("PresetBatch.Treeview", rowheight=30, font=("Helvetica", -14))
        style.configure("PresetBatch.Treeview.Heading", font=("Helvetica", -13, "bold"))
        head = row(self.win)
        label(head, "Lots de presets", INK, 19)
        self.tabs = [button(head, text, lambda i=i: self.show(i))
                     for i, text in enumerate(("1   Composer", "2   Impacts", "3   Suivi"))]
        self.refresh_button = button(head, "Actualiser", self.refresh, "right")
        self.badge = label(head, size=14, width=1)
        footer = tk.Frame(self.win, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(4, 0))
        self.confirm_button = button(footer, "Confirmer", self.confirm, "right")
        self.cancel_button = button(footer, "Annuler", self.cancel, "right")
        self.prepare_button = button(footer, "Appliquer…", self.prepare, "right")
        self.preview_button = button(footer, "Aperçu", self.preview, "right")
        self.info = label(footer, "Lecture du programmeur et des presets…", width=1, height=4, wraplength=455)
        self.frames = [tk.Frame(self.win, bg=PANEL, padx=9, pady=5) for _ in range(3)]
        form, impact, follow = self.frames

        line = row(form)
        label(line, "Preset", INK)
        self.source_entry = entry(line, self.pid, 6)
        self.combo = ttk.Combobox(line, state="readonly", textvariable=self.action, values=tuple(ACTIONS),
                                  font=("Helvetica", -14), width=17)
        self.combo.pack(side="left", padx=5, ipady=4)
        self.arg_title = label(line, "Valeur", INK)
        self.arg_entry = entry(line, self.arg, 8)
        self.new_button = button(line, "Nouvelle ligne", self.new, "right")
        self.remove_button = button(line, "Retirer", self.remove, "right")
        self.store_button = button(line, "Ajouter", self.store, "right")
        self.hint = label(row(form), width=1, height=2, wraplength=858)
        self.selection = label(row(form), width=1, size=13)
        split = tk.Frame(form, bg=PANEL)
        split.pack(fill="both", expand=True)
        left, right = [tk.Frame(split, bg=PANEL) for _ in range(2)]
        left.pack(side="left", fill="y", padx=(0, 10))
        right.pack(fill="both", expand=True)
        line = row(left)
        self.bank_prev = button(line, "‹", lambda: self.catalog(-1))
        self.bank_entry = entry(line, self.bank_num, 4)
        self.bank_entry.bind("<Return>", self.catalog)
        self.bank_pages = label(line, "/ —", INK, 13)
        self.bank_next = button(line, "›", lambda: self.catalog(1))
        self.lookup = button(line, "Voir", self.catalog)
        line = row(right)
        self.count = label(line, color=INK, size=16, width=1)
        self.pick_target = button(line, "Comme cible", lambda: self.pick(True), "right")
        self.pick_source = button(line, "Choisir", lambda: self.pick(False), "right")
        self.catalogue = table(left, (("Preset", 62), ("Type", 72), ("Attr.", 92), ("Valeur", 83)), 6)
        self.catalogue.bind("<Double-1>", lambda _: self.pick(False))
        self.catalogue.bind("<<TreeviewSelect>>", self.controls)
        self.operations = table(right, (("Preset", 64), ("Type", 68), ("Attr.", 98), ("Avant", 71),
                                        ("Action", 136), ("Demande", 90)), 6)
        self.operations.bind("<<TreeviewSelect>>", self.choose)
        self.form_detail = label(row(form), size=13, width=1, wraplength=860, height=2)

        self.summary = label(row(impact), color=INK, size=15, width=1)
        self.tallies = table(impact, (("Preset", 65), ("Type", 82), ("Attr.", 92), ("Avant", 84),
                                       ("Après", 85), ("Cible", 73), ("Liens", 78), ("En jeu", 78),
                                       ("Modifiés", 92), ("Saturés", 87)), 3)
        self.tallies.bind("<<TreeviewSelect>>", self.explain)
        self.tally_note = label(row(impact), size=13, width=1)
        line = row(impact)
        self.prev = button(line, "‹", lambda: self.jump(-1))
        self.page_entry = entry(line, self.page_num, 5)
        self.page_entry.bind("<Return>", self.jump)
        self.pages = label(line, "/ —", INK)
        self.next = button(line, "›", lambda: self.jump(1))
        self.go = button(line, "Voir", self.jump)
        self.jump_live = button(line, "Lectures actives", lambda: self.jump(live=True))
        self.playback = label(line, size=13, width=1)
        self.links = table(impact, (("Preset", 66), ("Origine", 178), ("Cue", 124), ("ID", 64), ("Rang", 60),
                                    ("Groupe", 74), ("Décalage", 90), ("Avant", 94), ("Après", 94)), 4)
        self.links.bind("<<TreeviewSelect>>", self.explain)
        self.link_note = label(row(impact), size=13, width=1, wraplength=853, height=2)

        line = row(follow)
        self.history_button = button(line, "Historique…", self.history, "right")
        self.refs_button = button(line, "Usages…", self.usages, "right")
        self.result_title = label(line, "Dernier lot appliqué depuis cette fenêtre", INK, 16, width=1)
        self.result_table = table(follow, (("Source", 84), ("Avant", 88), ("Demande", 121), ("Relu", 78),
                                           ("Type", 82), ("Attr.", 82), ("Actuel", 85),
                                           ("Liens", 74), ("En jeu", 78)), 7)
        self.result_table.bind("<<TreeviewSelect>>", self.controls)
        self.result_note = label(row(follow), width=1, height=3, wraplength=840)

    def say(self, message, color=DIM):
        self.info.configure(text=message, fg=color)

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def ready(self):
        return self.connected() and not self.pending and not self.review

    def show(self, index):
        if self.closed or self.review:
            return
        for i, frame in enumerate(self.frames):
            if index == i:
                frame.pack(fill="both", expand=True, pady=4)
            else:
                frame.pack_forget()
        self.section = index
        self.controls()

    def controls(self, _event=None):
        if self.closed:
            return
        ready = self.ready()
        valid = ready and self.program and not self.program.blind
        enable(self.refresh_button, ready)
        for i, tab in enumerate(self.tabs):
            enable(tab, ready and i != self.section and (i == 0 or (self.page if i == 1 else self.last)))
        enable(self.source_entry, ready)
        self.combo.configure(state="readonly" if ready else "disabled")
        action = ACTIONS.get(self.action.get())
        self.arg_title.configure(text={"ALL": "Tous", "ID": "ID", "SET": "Valeur", "RELINK": "Cible"}.get(action, "—"))
        enable(self.arg_entry, ready and action != "ALL")
        existing = self.pid.get() in {str(n) for n in self.draft}
        self.store_button.configure(text="Modifier" if existing else "Ajouter")
        enable(self.store_button, valid and (existing or len(self.draft) < LIMIT))
        enable(self.remove_button, ready and existing)
        enable(self.new_button, ready)
        enable(self.pick_source, ready and self.catalogue.selection())
        enable(self.pick_target, ready and self.catalogue.selection() and self.pid.get())
        enable(self.lookup, ready and self.bank)
        enable(self.bank_entry, ready and self.bank)
        enable(self.bank_prev, ready and self.bank and self.bank.start)
        enable(self.bank_next, ready and self.bank and self.bank.start+BANK < self.bank.total)
        self.count.configure(text=f"Lot   ·   {len(self.draft)} / {LIMIT}")
        self.hint.configure(text={
            "SET": "Code entier de 0 à 65 535 pour un absolu, de −65 535 à +65 535 pour un relatif. "
                   "La modification porte sur tous les liens du preset.",
            "ALL": "Capture sur toute la sélection. Chaque ID doit avoir la même valeur fixe du programmeur direct, "
                   "sur le type et l’attribut du preset.",
            "ID": "Capture la valeur fixe d’un projecteur sélectionné dans le programmeur direct. Les liens, cycles "
                  "et valeurs du mélange ne sont pas des valeurs fixes.",
            "RELINK": "Réaffecte tous les liens à la cible puis supprime le preset source. Type et attribut doivent "
                      "correspondre. Une cible ne peut pas être modifiée dans ce lot."
        }.get(action, "Choisir une action."), fg=GOLD if action == "RELINK" else DIM)
        self.form_detail.configure(text="Sélectionner un preset du catalogue puis Choisir ou Comme cible. "
                                   "Cliquer sur une ligne du lot pour la modifier. Retirer agit seulement sur le lot.")
        enable(self.preview_button, valid and self.draft and self.section != 2)
        enable(self.prepare_button, valid and self.page and self.section == 1 and self.page.revision < MAX)
        review = self.review
        enable(self.confirm_button, review and not review.approved and self.matches(review))
        enable(self.cancel_button, review)
        enable(self.prev, ready and self.page and self.page.start)
        enable(self.next, ready and self.page and self.page.start+PAGE < self.page.total)
        enable(self.go, ready and self.page)
        enable(self.page_entry, ready and self.page)
        enable(self.jump_live, ready and self.page and self.page.live)
        enable(self.history_button, ready and hasattr(self.desk, "open_history"))
        enable(self.refs_button, ready and self.result_table.selection() and hasattr(self.desk, "open_preset_refs"))

    def fill(self, pid="", action="SET", arg=""):
        self.filling = True
        self.pid.set(str(pid))
        self.action.set(LABELS[action])
        self.arg.set("" if arg is None else str(arg))
        self.filling = False
        self.controls()

    def changed(self, *args):
        if self.filling or self.closed:
            return
        if args[0] == str(self.action):
            self.filling = True
            self.arg.set("")
            self.filling = False
        if self.review:
            self.cancel()
        if self.pending and self.pending.step in ("PREVIEW", "PAGE", "LIVE"):
            self.pending = None
        self.clear_impact()
        self.controls()

    def open_id(self, num):
        if self.closed or self.review or self.pending and self.pending.step != "CATALOG":
            return
        try:
            pid = ident(str(num))
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.show(0)
        op = self.draft.get(pid)
        if not op:
            self.clear_impact()
        self.fill(pid, op.action if op else "SET", op.arg if op else "")

    def new(self):
        if self.ready():
            self.operations.selection_remove(*self.operations.selection())
            self.fill()
            self.source_entry.focus_set()

    def choose(self, _event=None):
        current = self.operations.selection()
        if current and self.ready() and self.section == 0:
            self.open_id(current[0])

    def pick(self, target):
        current = self.catalogue.selection()
        if not self.ready() or not current:
            return
        if target and self.pid.get():
            self.fill(self.pid.get(), "RELINK", current[0])
            self.clear_impact()
            self.controls()
        elif not target:
            self.open_id(current[0])

    def store(self):
        if not self.ready() or not self.program:
            return
        try:
            op = operation(self.pid.get(), self.action.get(), self.arg.get())
            draft = {**self.draft, op.pid: op}
            checked = validate(tuple(draft.values()), self.bank, self.program)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.draft = {item.pid: item for item in checked}
        self.clear_impact()
        self.fill()
        self.paint_draft()
        self.say(f"P{op.pid} enregistré dans le lot local. Choisir Aperçu pour vérifier les liens.")

    def remove(self):
        if not self.ready():
            return
        try:
            pid = ident(self.pid.get())
        except ValueError:
            return
        if self.draft.pop(pid, None):
            self.clear_impact()
            self.fill()
            self.paint_draft()
            self.say("Ligne retirée du lot local. Aucun preset du spectacle n’a été supprimé.")

    def paint_draft(self):
        self.operations.delete(*self.operations.get_children())
        for op in self.draft.values():
            p = self.bank and self.bank.rows.get(op.pid)
            self.operations.insert("", "end", iid=str(op.pid), values=(
                op.pid, p.title if p else "—", p.attr if p else "—", formatted(p) if p else "—",
                LABELS[op.action], op.proposal))
        self.controls()

    def paint_catalog(self):
        bank, program = self.bank, self.program
        self.catalogue.delete(*self.catalogue.get_children())
        if bank and program:
            self.badge.configure(text=f"{'Aveugle' if program.blind else 'Direct'}   ·   Rév. {bank.revision}",
                                 fg=GOLD if program.blind else LIVE)
            self.bank_num.set(str(bank.start//BANK+1))
            self.bank_pages.configure(text=f"/ {max(1, (bank.total+BANK-1)//BANK)}")
            ids = ", ".join(str(i) for i in program.ids) or "—"
            if program.selection > len(program.ids):
                ids += "…"
            self.selection.configure(text=f"{count_text(bank.total, 'preset')}   ·   Sélection de {program.selection} ID   ·   {ids}")
            for p in bank.rows.values():
                self.catalogue.insert("", "end", iid=str(p.ident), values=(p.ident, p.title, p.attr, formatted(p)))
        else:
            self.badge.configure(text="À relire", fg=GOLD)
            self.bank_pages.configure(text="/ —")
            self.selection.configure(text="Aucune sélection vérifiée.")
        self.paint_draft()

    def clear_impact(self):
        self.first = self.page = None
        self.tallies.delete(*self.tallies.get_children())
        self.links.delete(*self.links.get_children())
        for item in self.summary, self.playback, self.tally_note, self.link_note, self.pages:
            item.configure(text="")

    def paint_impact(self, focus=False):
        page = self.page
        counts = page.counts
        self.summary.configure(text=f"{count_text(len(page.changes), 'preset')}   ·   {count_text(page.total, 'lien')}   ·   "
                               f"Modifications {counts.changed}   ·   Saturations {counts.clipped}   ·   "
                               f"{page.live} en lecture", fg=GOLD if page.live or counts.direct else INK)
        selected = self.tallies.selection()
        self.tallies.delete(*self.tallies.get_children())
        changes = {}
        for change in page.changes:
            p, q, t = change.before, change.after, change.tally
            changes[p.ident] = change
            self.tallies.insert("", "end", iid=str(p.ident), values=(
                p.ident, p.title, p.attr, formatted(p), formatted(q), "P"+str(q.ident) if p.ident != q.ident else "—",
                t.total, t.live, t.changed, t.clipped), tags=("clip",) if t.clipped else ())
        select = selected[0] if selected and self.tallies.exists(selected[0]) else str(page.changes[0].before.ident)
        self.tallies.selection_set(select)
        self.tallies.see(select)
        self.page_num.set(str(page.start//PAGE+1))
        self.pages.configure(text=f"/ {page.pages}")
        self.playback.configure(text=f"Rév. {page.revision}   ·   {count_text(page.playback[1], 'séquence')} en cours")
        self.links.delete(*self.links.get_children())
        for index, link in enumerate(page.links, page.start):
            change = changes[link.preset]
            cells = link.ref.cells(change.before, change.after)
            tags = ("playing",) if link.ref.source == "LIVE" else ("clip",) if "*" in cells[-1] else ()
            self.links.insert("", "end", iid=str(index), values=(link.preset, *cells), tags=tags)
        self.links.yview_moveto(0)
        if focus and page.live:
            iid = str(page.total-page.live)
            self.links.selection_set(iid)
            self.links.see(iid)
        self.explain()
        self.show(1)

    def explain(self, event=None):
        if self.closed or not self.page:
            return
        selected = self.links.selection()
        index = int(selected[0])-self.page.start if selected else -1
        if event and event.widget == self.links and 0 <= index < len(self.page.links):
            source = str(self.page.links[index].preset)
            self.tallies.selection_set(source)
            self.tallies.see(source)
        selected = self.tallies.selection()
        chosen = next((c for c in self.page.changes if selected and str(c.before.ident) == selected[0]), None)
        if chosen:
            t = chosen.tally
            self.tally_note.configure(text=f"P{chosen.before.ident}   ·   Direct {t.direct}   ·   Aveugle {t.blind}"
                                      f"   ·   Palettes {t.palette}   ·   Cues {t.manual}   ·   Rangs {t.row}   ·   Calculs {t.cooked}"
                                      f"   ·   Lectures {t.live}")
        detail = (NOTES[self.page.links[index].ref.source] if 0 <= index < len(self.page.links)
                  else "Les liens masqués sont inclus. Les niveaux indiqués précèdent le mélange.")
        self.link_note.configure(text=detail+" L’astérisque indique une valeur saturée.")

    def paint_results(self):
        self.result_table.delete(*self.result_table.get_children())
        if self.last:
            for c in self.last.changes:
                p, q = c.before, c.after
                pid = p.ident if self.follow == "UNDO" else q.ident
                page = self.results.get(pid)
                preset = page.preset if page else None
                self.result_table.insert("", "end", iid=str(p.ident), values=(
                    p.ident, formatted(p), f"P{q.ident} · {formatted(q)}", pid,
                    preset.title if preset else "—", preset.attr if preset else "—",
                    formatted(preset) if preset else "—", page.total if page else "—",
                    page.live if page else "—"))
        self.controls()

    def history(self):
        if self.ready() and hasattr(self.desk, "open_history"):
            self.desk.open_history()

    def usages(self):
        selected = self.result_table.selection()
        if self.ready() and selected and hasattr(self.desk, "open_preset_refs"):
            pid = int(self.result_table.item(selected[0], "values")[3])
            if pid in self.results:
                self.desk.open_preset_refs(pid)

    def read_catalog(self, start=0, follow=None):
        if not self.connected():
            return
        self.pending = self.review = None
        self.incoming.clear()
        self.clear_impact()
        if follow:
            self.follow = follow
            self.results.clear()
            self.paint_results()
            self.result_note.configure(text="Relecture du catalogue et des liens…")
            self.show(2)
        elif self.section == 1:
            self.show(0)
        # Les deux vues réutilisent le compteur du programmeur sans se voler les réponses.
        tag = (next(REQUESTS)-1) % (2**32-1)+1
        self.pending = request = Request("SYNC" if follow else "CATALOG", tag, time.monotonic()+TIMEOUT, start)
        self.controls()
        for verb in ("PRESETS", "PROGRAMMER"):
            if self.pending is not request or not self.connected():
                return
            self.owned.append((verb, f"#{tag}"))
            self.desk.dispatch(f"{verb} {start if verb == 'PRESETS' else 0} {tag}")

    def refresh(self):
        if self.ready():
            self.read_catalog(follow=self.follow if self.last and self.section == 2 else None)

    def catalog(self, step=None):
        if self.ready() and self.bank:
            pages = max(1, (self.bank.total+BANK-1)//BANK)
            try:
                page = (self.bank.start//BANK+1+step if isinstance(step, int)
                        else number(self.bank_num.get(), "Page de presets", 1, pages))
                if 1 <= page <= pages:
                    self.read_catalog((page-1)*BANK)
            except ValueError as exc:
                self.say(str(exc), ERROR)
        return "break"

    def load_bank(self, request, verb, items):
        if verb in self.incoming:
            raise ValueError("Page du programmeur reçue en double.")
        self.incoming[verb] = read_page(verb, items, request.start if verb == "PRESETS" else 0)
        if len(self.incoming) < 2:
            return
        bank, program = self.incoming["PRESETS"], self.incoming["PROGRAMMER"]
        if (bank.revision != program.revision or self.latest is not None and bank.revision < self.latest
                or bank.start and bank.start >= bank.total):
            raise ValueError("Catalogue incomplet ou révision du programmeur différente.")
        self.latest = bank.revision
        self.bank, self.program = bank, program
        self.pending = None
        self.incoming.clear()
        self.paint_catalog()
        if request.step == "SYNC":
            self.verify_next()
        elif program.blind:
            self.say("Programmeur aveugle. Revenir au direct dans le programmeur puis actualiser.", GOLD)
        elif not bank.total:
            self.say("Créer d’abord des presets dans le programmeur.")
        else:
            self.say("Composer le lot local. Seules les lignes ajoutées sont incluses dans l’aperçu.")

    def local(self):
        if not self.bank or not self.program:
            raise ValueError("Actualiser le catalogue et la sélection.")
        return validate(tuple(self.draft.values()), self.bank, self.program)

    def query(self, step, start=0):
        draft = self.local()
        tag = next(TAGS) & MAX
        line = f"REFPLAN {start} {tag} "+" ".join(op.encode() for op in draft)
        if len(line) > 4096:
            raise ValueError("Lot trop long. Réduire le nombre d’opérations.")
        self.pending = Request(step, tag, time.monotonic()+TIMEOUT, start, draft)
        self.owned.append(("REFPLAN", f"#{tag}"))
        self.controls()
        self.desk.dispatch(line)

    def preview(self):
        if not self.ready() or self.section == 2:
            return
        try:
            self.local()
            if self.pid.get() or self.arg.get():
                current = operation(self.pid.get(), self.action.get(), self.arg.get())
                if self.draft.get(current.pid) != current:
                    raise ValueError("Ajouter ou modifier la ligne saisie avant de demander l’aperçu.")
            self.say("Calcul des liens, des valeurs et des saturations…")
            self.query("PREVIEW")
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def jump(self, step=None, live=False):
        if self.ready() and self.page:
            try:
                if live and self.page.live:
                    page = (self.page.total-self.page.live)//PAGE+1
                elif isinstance(step, int):
                    page = self.page.start//PAGE+1+step
                else:
                    page = number(self.page_num.get(), "Page de liens", 1, self.page.pages)
                if 1 <= page <= self.page.pages:
                    self.query("LIVE" if live else "PAGE", (page-1)*PAGE)
            except ValueError as exc:
                self.say(str(exc), ERROR)
        return "break"

    def prepare(self):
        if (not self.ready() or not self.first or not self.page or self.section != 1
                or self.page.revision == MAX or self.page.draft != tuple(self.draft.values())):
            return
        page = self.page
        if self.page_num.get() != str(page.start//PAGE+1):
            self.say("Ouvrir la page demandée avec Voir avant de poursuivre.", GOLD)
            return
        self.review = Review(self.first, page, time.monotonic()+REVIEW)
        removed = sum(c.operation.action == "RELINK" for c in page.changes)
        self.say(f"Appliquer le lot à toutes les pages ? Presets supprimés {removed} · liens en lecture {page.live} "
                 f"· liens directs {page.counts.direct}. Les sorties peuvent changer immédiatement. "
                 "Autorisations MIDI de cue retirées.", ERROR)
        self.controls()

    def matches(self, review):
        return (self.connected() and review is self.review and time.monotonic() < review.deadline
                and self.first == review.first and self.page == review.page and self.section == 1
                and tuple(self.draft.values()) == review.first.draft)

    def confirm(self):
        review = self.review
        if not review or review.approved:
            return
        if not self.matches(review):
            self.cancel()
            return
        review.approved = True
        self.say("Vérification de la première page, des captures et des lectures…", GOLD)
        try:
            self.query("CHECK")
        except ValueError as exc:
            self.fail(str(exc))

    def cancel(self, _event=None):
        if self.review:
            self.review = None
            if self.pending and self.pending.step in ("CHECK", "CHECK_PAGE"):
                self.pending = None
            self.say("Confirmation annulée. Aucun lot transmis.", GOLD)
            self.controls()

    def hidden(self, event):
        if event.widget == self.win:
            self.cancel()

    def accept(self, request, page):
        if request.draft != tuple(self.draft.values()):
            raise ValueError("Lot modifié pendant la consultation.")
        if request.step != "PREVIEW" and (not self.first or self.first.signature != page.signature
                                          or not page.start and self.first != page
                                          or self.page.start == page.start and self.page != page):
            raise ValueError("Les liens, les lectures ou la révision ont changé entre les pages.")
        if request.step in ("CHECK", "CHECK_PAGE"):
            review = self.review
            if not review or not review.approved or not self.matches(review):
                raise ValueError("Confirmation expirée ou annulée. Aucun lot transmis.")
            if request.step == "CHECK" and review.page.start:
                self.query("CHECK_PAGE", review.page.start)
                return
            if page != review.page:
                raise ValueError("La page examinée n’est plus celle du lot courant.")
            self.review = None
            self.pending = Request("WRITE", None, time.monotonic()+TIMEOUT)
            self.say("Lot transmis. Attente de l’accusé du moteur…", GOLD)
            self.controls()
            self.desk.dispatch(page.command())
            return
        self.pending = None
        if request.step == "PREVIEW":
            self.first = page
        self.page = page
        self.paint_impact(request.step == "LIVE")
        if not page.total:
            self.say("Aucun lien existant. Les définitions des presets seront tout de même modifiées.", GOLD)
        elif any(c.operation.action == "RELINK" for c in page.changes):
            self.say("Une cible indique un remplacement. Le preset source sera supprimé et tous ses liens "
                     "seront réaffectés, y compris les liens masqués.", GOLD)
        else:
            self.say("L’édition porte sur toutes les pages. Vérifier les niveaux, le direct et les lectures actives.")

    def acknowledge(self, warning=False):
        plan = self.first
        self.latest = plan.revision+1
        self.last, self.pending = plan, None
        self.notice = ("Sauvegarde automatique en échec. Vérifier les valeurs relues. Ne pas renvoyer le lot."
                       if warning else None)
        self.draft.clear()
        self.fill()
        self.say(self.notice or "Lot confirmé. Vérification des presets résultants…", ERROR if warning else LIVE)
        self.read_catalog(follow="APPLY")

    def verify_next(self):
        # Une seule lecture par destination, même si plusieurs sources y convergent.
        ids = {c.before.ident if self.follow == "UNDO" else c.after.ident for c in self.last.changes}
        waiting = sorted(ids-self.results.keys())
        if waiting:
            pid = waiting[0]
            tag = next(TAGS) & MAX
            self.owned.append(("REFS", f"#{tag}"))
            self.pending = Request("VERIFY", tag, time.monotonic()+TIMEOUT, pid=pid)
            self.controls()
            self.desk.dispatch(f"REFS {pid} 0 {tag}")
            return
        self.pending = None
        self.paint_results()
        exact = self.follow == "APPLY" and self.bank.revision == self.last.revision+1
        valid = True
        for c in self.last.changes:
            expected = c.before if self.follow == "UNDO" else c.after
            current = self.results[expected.ident]
            if current.preset != expected:
                valid = False
        if exact:
            if any(c.before.ident != c.after.ident and c.before.ident in self.bank.rows for c in self.last.changes):
                valid = False
            for pid, current in self.results.items():
                affected = [c for c in self.last.changes if c.after.ident == pid]
                stored = sum(c.tally.total-c.tally.live for c in affected)
                live = sum(c.tally.live for c in affected)
                relinked = any(c.before.ident != pid for c in affected)
                same_playback = current.playback == self.last.playback
                if (current.nonlive < stored or same_playback and current.live < live
                        or not relinked and (current.nonlive != stored or same_playback and current.live != live)):
                    valid = False
        action = {"APPLY": "Après application", "UNDO": "Après annulation", "REDO": "Après rétablissement"}
        title = "État relu" if self.notice else action[self.follow]
        self.result_title.configure(text=f"{title}   ·   Rév. {self.bank.revision}")
        self.result_note.configure(text="Les liens relus sont ceux du preset indiqué, y compris ses liens antérieurs. "
                                   "Une même cible peut figurer sur plusieurs lignes. Après annulation, la relecture "
                                   "porte sur les sources du lot. Aucun lot n’est réarmé.")
        if self.notice:
            status = "Valeurs attendues retrouvées." if valid and exact else "Application du lot non vérifiée."
            self.say(status+" "+self.notice, ERROR)
        elif not valid:
            self.say("L’état relu diffère du lot. Examiner les définitions et les usages actuels.", GOLD)
        elif exact:
            self.say("Lot appliqué et presets vérifiés. Une seule entrée dans l’historique.", LIVE)
        else:
            self.say("État actuel relu. Les valeurs correspondent à la colonne attendue. Aucune édition préparée.", LIVE)

    def verify(self, request, items):
        page = parse_refs(items, request.pid, 0)
        if (page.revision != self.bank.revision or self.bank.rows.get(page.preset.ident, page.preset) != page.preset
                or self.program.blind != page.blind or any(p.stamp != page.stamp for p in self.results.values())):
            raise ValueError("Le spectacle ou les lectures ont changé pendant le suivi.")
        self.results[request.pid] = page
        self.verify_next()

    def reset(self, forget=False):
        self.review = self.pending = self.bank = self.program = None
        self.incoming.clear()
        self.results.clear()
        if forget:
            self.draft.clear()
            self.notice = self.last = self.latest = self.follow = None
            self.fill()
        self.clear_impact()
        self.paint_catalog()
        self.paint_results()
        self.result_title.configure(text="Résultats à relire")
        self.result_note.configure(text="Le suivi doit être relu.")
        if self.section == 1 or forget:
            self.show(0)

    def fail(self, reason):
        writing = self.pending and self.pending.step == "WRITE"
        following = self.pending and self.pending.step in ("SYNC", "VERIFY")
        self.reset()
        if writing:
            reason = "État du lot à vérifier. "+reason+" Aucun renvoi automatique."
        elif following:
            reason = "Suivi interrompu. "+reason+" Actualiser sans renvoyer le lot."
        self.say(reason, ERROR)

    def external(self, message, head):
        verb = head[1]
        if verb in REPLACEMENTS:
            self.reset(True)
            self.read_catalog()
            return
        if verb in ("UNDO", "REDO"):
            self.notice = None
            self.reset()
            self.read_catalog(follow=verb if self.last else None)
            return
        if self.pending and self.pending.step == "WRITE":
            return  # le moteur arbitre la dernière course et répond à l'édition
        change = verb in ("GO", "NEXT", "BACK", "STOP", "RELEASE") or (
            verb == "EXEC" and head[3:4] in (["GO"], ["STOP"]))
        if change and not self.first and not self.review and not (
                self.pending and self.pending.step in ("PREVIEW", "VERIFY")):
            return
        revision = re.search(r"\brevision=([0-9]{1,20})\b", message) if verb.startswith("page=") else None
        stale = revision and self.latest is not None and self.latest < int(revision[1]) <= MAX
        if self.pending and self.pending.step == "CATALOG":
            return
        if (change or stale or edited(message.split())) and (self.bank or self.pending or self.first):
            self.fail("Spectacle ou lectures modifiés. Actualiser et revoir le lot.")

    def receive(self, message):
        head = message.split(" ", 4)
        if self.closed or len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        ok, verb = head[0] == "OK", head[1]
        tagged = verb in ("REFPLAN", "REFS", "PRESETS", "PROGRAMMER")
        own = tagged and len(head) > 2 and (verb, head[2]) in self.owned
        request = self.pending
        if not self.connected():
            return own
        try:
            if tagged:
                if not own or not request or head[2] != f"#{request.tag}":
                    return own
                expected = (("PRESETS", "PROGRAMMER") if request.step in ("CATALOG", "SYNC") else
                            ("REFS",) if request.step == "VERIFY" else ("REFPLAN",))
                if verb not in expected:
                    return own
                if len(message) > 32768 or time.monotonic() >= request.deadline:
                    raise ValueError("Réponse trop longue ou périmée.")
                if not ok:
                    raise ValueError(visible(" ".join(message.split()[3:]))[:140] or "Consultation refusée.")
                if not message.isascii() or not message.isprintable():
                    raise ValueError("Réponse du moteur illisible.")
                items = message.split()[3:]
                if verb in ("PRESETS", "PROGRAMMER"):
                    self.load_bank(request, verb, items)
                elif verb == "REFS":
                    self.verify(request, items)
                else:
                    self.accept(request, parse_plan(items, request.draft, request.start, self.bank, self.program))
            elif request and request.step == "WRITE" and (
                    ok and verb == "PRESETLOT" or not ok and
                    (verb == "REFEDIT" or message.startswith("ERR commande appliquée "))):
                if time.monotonic() >= request.deadline:
                    raise ValueError("Accusé trop tardif.")
                if ok:
                    if message != "OK "+self.first.body():
                        raise ValueError("Accusé d’un autre lot.")
                    self.acknowledge()
                elif "commande appliquée" in message:
                    # Le diagnostic non balisé peut aussi provenir d'une autre
                    # édition du poste. Confronter la révision puis les valeurs.
                    version = re.search(r"\brevision=([0-9]{1,20})\b", message)
                    if not version or int(version[1]) != self.first.revision+1:
                        raise ValueError("Échec de sauvegarde automatique sans révision correspondante.")
                    self.acknowledge(True)
                else:
                    raise ValueError("Refus du moteur. "+visible(message[12:])[:110])
            elif ok:
                self.external(message, head)
        except ValueError as exc:
            self.fail(str(exc))
        return own

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        process = self.desk.proc
        if process is not None and process.poll() is not None:
            process = None
        if self.process is not process:
            self.process = process
            self.reset(True)
            if self.process:
                self.read_catalog()
        if not self.process:
            self.say("Moteur déconnecté. Confirmation et propositions abandonnées.", ERROR)
        elif self.pending and time.monotonic() >= self.pending.deadline:
            self.fail("Délai de réponse dépassé. Actualiser les données.")
        elif self.review and time.monotonic() >= self.review.deadline:
            self.cancel()
        if not self.closed:
            self.timer = self.win.after(150, self.tick)

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.pending = self.review = self.process = self.bank = self.program = None
        self.first = self.page = self.last = None
        self.incoming.clear()
        self.draft.clear()
        self.results.clear()
        if self.desk.preset_batch is self:
            self.desk.preset_batch = None
        if destroy:
            self.win.destroy()
