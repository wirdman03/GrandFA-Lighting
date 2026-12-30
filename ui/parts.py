"""Parties d’une cue et temps effectifs. Aucun ordre de lecture depuis cette vue."""
from itertools import count
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple
from unicodedata import category

if __package__:
    from . import surface_cue_number as cue_number
    from .gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, edited, watch_write
    from .profiles import ATTRIBUTES
else:
    import surface_cue_number as cue_number
    from gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, edited, watch_write
    from profiles import ATTRIBUTES

U32, U64, PAGE = 2**32-1, 2**64-1, 128
TAGS = count(1)
SOURCES = {"CUE": "Cue", "PART": "Partie", "KEY": "Individuel"}
LAYERS = {"A": "Absolu", "R": "Relatif", "B": "Les deux"}
ALL = "Tous"


def number(text, title, low=1, high=65535):
    if (not text.isascii() or not text.isdecimal() or len(text) > len(str(high))
            or not low <= int(text) <= high):
        raise ValueError(f"{title} attendu entre {low} et {high}.")
    return int(text)


def input_cue(value):
    """Keep five-digit integer entries accepted by the original input fields."""
    if cue_number.valid(value):
        return value
    if type(value) is str and value.isdecimal():
        return number(value, "Numéro de cue")
    return cue_number.parse_input(value)


def duration(text):
    return number(text, "Temps en ms", 0, U32)


def encode_label(text):
    if not text:
        return "-"
    if text.strip() != text or any(category(c) == "Cc" or 0x2028 <= ord(c) <= 0x202E
                                  or 0x2066 <= ord(c) <= 0x2069 for c in text):
        raise ValueError("Nom sans caractère de contrôle ni espace aux extrémités.")
    raw = text.encode("utf-8")
    if len(raw) > 80:
        raise ValueError(f"Nom trop long. {len(raw)} octets UTF-8 pour 80 maximum.")
    return raw.hex().upper()


def decode_label(token):
    if token == "-":
        return ""
    if not 2 <= len(token) <= 160:
        raise ValueError("Taille de nom incorrecte.")
    label = bytes.fromhex(token).decode("utf-8")
    if encode_label(label) != token:
        raise ValueError("Nom mal encodé.")
    return label


class Part(NamedTuple):
    fade: int
    delay: int
    name: str


class Key(NamedTuple):
    fixture: int
    attr: str
    layer: str
    part: int
    fade: int
    delay: int
    source: str


class Page(NamedTuple):
    address: str
    sequence_name: str
    cue_name: str
    live: bool
    selection: int
    ids: tuple
    parts: dict
    start: int
    total: int
    keys: tuple
    revision: int


def parse_page(items, address, start):
    cue_number.parse_address(address)
    names = "cue seqname cuename fade delay live selection ids parts start total revision".split()
    if len(items) < len(names):
        raise ValueError("Page de cue incomplète.")
    header = dict(item.split("=", 1) for item in items[:11] + items[-1:])
    if header.keys() != set(names) or header["cue"] != address:
        raise ValueError("Mauvaise cue ou en-tête incomplet.")
    offset = number(header["start"], "Début", 0, U32)
    total = number(header["total"], "Nombre d’attributs", 0, 65535*len(ATTRIBUTES))
    if offset != start or len(items)-12 != min(PAGE, max(0, total-start)):
        raise ValueError("La page de temps ne correspond pas à la demande.")
    selection = number(header["selection"], "Sélection", 0)
    ids = () if header["ids"] == "-" else tuple(number(i, "ID") for i in header["ids"].split(","))
    if len(ids) != min(12, selection) or len(ids) != len(set(ids)):
        raise ValueError("Aperçu de sélection incorrect.")
    parts = {0: Part(duration(header["fade"]), duration(header["delay"]), "")}
    if header["parts"] != "-":
        for spec in header["parts"].split(","):
            index, fade, delay, label = spec.split(":")
            ident = number(index, "Partie", 1, 32)
            if ident in parts:
                raise ValueError("Partie répétée.")
            parts[ident] = Part(duration(fade), duration(delay), decode_label(label))
    seen, keys = set(), []
    for spec in items[11:-1]:
        ident, attr, layer, index, fade, delay, source = spec.split("@")
        fixture, part = number(ident, "ID"), number(index, "Partie", 0, 32)
        if (attr not in ATTRIBUTES or layer not in LAYERS or part not in parts
                or source not in SOURCES or (fixture, attr) in seen):
            raise ValueError("Attribut de cue invalide ou répété.")
        key = Key(fixture, attr, layer, part, duration(fade), duration(delay), source)
        if source != "KEY" and (source != ("PART" if part else "CUE")
                                or (key.fade, key.delay) != parts[part][:2]):
            raise ValueError("Temps incohérents avec la partie annoncée.")
        seen.add((fixture, attr))
        keys.append(key)
    return Page(address, decode_label(header["seqname"]), decode_label(header["cuename"]),
                bool(number(header["live"], "Lecture", 0, 1)), selection, ids, parts, start, total,
                tuple(keys), number(header["revision"], "Révision", 0, U64))


def row(parent):
    result = tk.Frame(parent, bg=parent["bg"])
    result.pack(fill="x", pady=1)
    return result


def label(parent, title="", color=DIM, size=13, side="left", **kw):
    item = tk.Label(parent, text=title, bg=parent["bg"], fg=color,
                    font=("Helvetica", -max(13,abs(size)), "bold"), **kw)
    item.pack(side=side, padx=(0, 5))
    return item


def panel(parent, title):
    frame = tk.Frame(parent, bg=PANEL, padx=9, pady=3)
    frame.pack(fill="x", pady=(0, 4))
    label(row(frame), title, LIVE, -14)
    return frame


def table(parent, headings, widths, height, mode="browse"):
    holder = tk.Frame(parent, bg=parent["bg"])
    holder.pack(fill="both", expand=True, pady=(0, 4))
    tree = ttk.Treeview(holder, columns=headings, height=height, show="headings",
                        selectmode=mode, style="Parts.Treeview")
    scroll = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
    scroll.pack(side="right", fill="y")
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(fill="both", expand=True)
    for title, width in zip(headings, widths):
        tree.heading(title, text=title)
        tree.column(title, width=width, minwidth=35, anchor="w" if title == "Nom" else "center")
    return tree


class Parts:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=8)
        self.win.title("GrandFA   /   Parties et temps de cue")
        self.win.geometry("1160x748")
        self.win.minsize(1050, 675)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.view = self.process = self.tag = self.timer = self.sending = None
        self.ready = self.closed = self.loading = False
        self.requested = None
        self.pending_process = self.probe = None
        self.drafts = {}
        self.current = 1
        self.form = {key: tk.StringVar(self.win, value) for key, value in {
            "seq": "", "cue": "", "seq_name": "", "cue_name": "", "part": "1",
            "name": "", "fade": "0", "delay": "0", "attr": "DIM", "key_fade": "0",
            "key_delay": "0", "dest_seq": "", "dest_cue": "",
        }.items()}
        self.block = tk.BooleanVar(self.win)
        self.widgets = []
        self.build()
        for name in ("seq", "cue"):
            watch_write(self.win, self.form[name], self.selector_changed)
        for name in ("seq_name", "cue_name", "fade", "delay", "name"):
            watch_write(self.win, self.form[name], self.changed)
        self.controls()

    def field(self, parent, title, key, width=8, editable=True, expand=False):
        if title:
            label(parent, title)
        item = ttk.Entry(parent, width=width, textvariable=self.form[key])
        item.pack(side="left", padx=(0, 5), ipady=2, expand=expand, fill="x" if expand else "none")
        if editable:
            self.widgets.append(item)
        return item

    def button(self, parent, title, command, side="left"):
        item = ttk.Button(parent, text=title, command=command)
        item.pack(side=side, padx=2)
        self.widgets.append(item)
        return item

    def build(self):
        ttk.Style(self.win).configure("Parts.Treeview", rowheight=25, font=("Helvetica", -13))
        top = row(self.win)
        label(top, "PARTIES", LIVE, 17)
        self.seq = self.field(top, "Séquence", "seq", 6, False)
        self.cue = self.field(top, "Cue", "cue", 9, False)
        for widget in (self.seq, self.cue):
            widget.bind("<Return>", lambda _: self.read())
        self.read_button = ttk.Button(top, text="Lire la cue", command=self.read)
        self.read_button.pack(side="left")
        self.state = label(top, "Aucune cue chargée", GOLD, -14, "right")
        self.notice = tk.Label(self.win, text="Saisir une séquence et une cue, puis lire les temps.",
                               height=2, bg=BG, fg=INK, font=("Helvetica", -14, "bold"), justify="left",
                               wraplength=1000, anchor="w")
        self.notice.pack(side="bottom", fill="x")
        self.pending_note = tk.Label(self.win, text="", height=1, bg=BG, fg=GOLD, anchor="w",
                                     font=("Helvetica", -13, "bold"))
        self.pending_note.pack(side="bottom", fill="x")
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=(5, 0))
        right = tk.Frame(body, bg=BG)
        right.pack(side="right", fill="y", padx=(10, 0))
        self.sidebar(right)
        left = tk.Frame(body, bg=PANEL, padx=9, pady=6)
        left.pack(fill="both", expand=True)
        header = row(left)
        label(header, "TEMPS EFFECTIFS (ms)", LIVE)
        self.next = self.button(header, "›", lambda: self.page(1), "right")
        self.next.configure(width=2)
        self.count = label(header, "—", INK, 12, "right")
        self.prev = self.button(header, "‹", lambda: self.page(-1), "right")
        self.prev.configure(width=2)
        self.tree = table(left, ("ID", "Attribut", "Couche", "Partie", "Fondu", "Délai", "Origine"),
                          (55, 85, 75, 54, 90, 90, 80), 8, "extended")
        self.tree.bind("<<TreeviewSelect>>", self.choose_keys)
        self.tree.bind("<Escape>", lambda _: self.tree.selection_remove(*self.tree.selection()))
        selection = row(left)
        self.select_button = self.button(selection, "Sélectionner ces ID", self.select)
        self.selected = label(selection, "Sélection du programmeur inconnue", INK, 12, wraplength=350,
                              height=2, justify="left")
        reading = row(left)
        self.inspect_button = self.button(reading, "Comparer en lecture…", self.inspect)
        label(reading, "Une ligne · surlignage local", DIM, 12)
        self.named(row(left), "Séquence", "seq_name", "SEQ")
        self.named(row(left), "Cue", "cue_name", "CUE")
        label(row(left), "80 octets UTF-8 maximum. Le champ vide efface le nom.", DIM, 12)

    def named(self, parent, title, key, kind):
        label(parent, title, width=9, anchor="w")
        self.button(parent, "Nommer", lambda: self.rename(kind), "right")
        self.field(parent, "", key, 16, expand=True)

    def sidebar(self, parent):
        parts = panel(parent, "PARTIES · 0 SUIT LES TEMPS DE LA CUE")
        parts.pack_configure(expand=True, fill="both")
        self.part_tree = table(parts, ("N°", "Nom", "Fondu", "Délai"), (42, 148, 94, 94), 3)
        self.part_tree.bind("<<TreeviewSelect>>", self.pick_part)
        identity = row(parts)
        label(identity, "N°")
        self.part = ttk.Combobox(identity, textvariable=self.form["part"], width=3,
                                 values=tuple(map(str, range(33))), state="readonly")
        self.part.pack(side="left", padx=(0, 6))
        self.part.bind("<<ComboboxSelected>>", self.choose_part)
        self.part_save = self.button(identity, "Créer la partie", self.set_part)
        self.part_delete = self.button(identity, "Dissoudre…", self.drop, "right")
        times = row(parts)
        self.fade = self.field(times, "Fondu", "fade", 11)
        self.delay = self.field(times, "Délai", "delay", 11)
        name = row(parts)
        self.part_rename = self.button(name, "Nommer", lambda: self.rename("PART"), "right")
        self.part_name = self.field(name, "Nom", "name", 14, expand=True)

        edits = panel(parent, "SÉLECTION DU PROGRAMMEUR")
        target = row(edits)
        self.attr = ttk.Combobox(target, textvariable=self.form["attr"],
                                 values=(*ATTRIBUTES, ALL), width=9, state="readonly")
        self.attr.pack(side="left", padx=(0, 5))
        self.assign_button = self.button(target, "Affecter", self.assign)
        self.unassign_button = self.button(target, "Partie 0…", lambda: self.assign(True), "right")
        key = row(edits)
        self.field(key, "Fondu", "key_fade", 11)
        self.field(key, "Délai", "key_delay", 11)
        times = row(edits)
        self.override = self.button(times, "Temps individuels", self.time)
        self.inherit = self.button(times, "Retirer les temps…", lambda: self.time(True), "right")
        label(row(edits), "Les temps individuels priment sur la partie et la cue.", DIM, 12)

        structure = panel(parent, "ORGANISER LA CUE")
        dest = row(structure)
        self.field(dest, "Vers la séquence", "dest_seq", 6)
        self.field(dest, "Cue", "dest_cue", 9)
        options = row(structure)
        self.block_button = ttk.Checkbutton(options, text="Copier tout l’état suivi", variable=self.block)
        self.block_button.pack(side="left")
        self.widgets.append(self.block_button)
        self.button(options, "Copier", self.copy, "right")
        actions = row(structure)
        self.move_button = self.button(actions, "Déplacer la cue…", self.move)
        self.delete_button = self.button(actions, "Supprimer…", self.delete, "right")

    def say(self, text, color=DIM):
        self.notice.configure(text=text, fg=color)

    def busy(self):
        return self.tag is not None or self.sending is not None

    def address(self, prefix=""):
        s = number(self.form[prefix+"seq"].get(), "Numéro de séquence")
        c = input_cue(self.form[prefix+"cue"].get())
        return f"{s}:{c}"

    def can_edit(self):
        return (self.ready and self.view and not self.busy() and not self.closed and not self.desk.closing
                and f"{self.form['seq'].get()}:{self.form['cue'].get()}" == self.view.address)

    def controls(self):
        active = self.can_edit()
        page = self.view
        exists = bool(page and self.current and self.current in page.parts)
        for widget in self.seq, self.cue, self.read_button:
            widget.configure(state="disabled" if self.busy() else "normal")
        for widget in self.widgets:
            widget.configure(state="normal" if active else "disabled")
        for widget in self.tree, self.part_tree:
            widget.state(["!disabled" if active else "disabled"])
        for widget in self.attr, self.part:
            widget.configure(state="readonly" if active else "disabled")
        self.part_save.configure(text="Appliquer les temps" if exists else "Créer la partie")
        self.assign_button.configure(text=f"Affecter à {self.current}")
        if self.current == 0:
            self.part_save.configure(text="Temps de cue")
            for widget in self.fade, self.delay, self.part_save:
                widget.configure(state="disabled")
        if not exists:
            for widget in self.part_rename, self.part_delete, self.part_name, self.assign_button:
                widget.configure(state="disabled")
        if not page or not page.selection:
            for widget in self.assign_button, self.unassign_button, self.override, self.inherit:
                widget.configure(state="disabled")
        if not self.tree.selection():
            self.select_button.configure(state="disabled")
        self.inspect_state()
        if page:
            if not page.start:
                self.prev.configure(state="disabled")
            if page.start+PAGE >= page.total:
                self.next.configure(state="disabled")
            if page.live:
                self.delete_button.configure(state="disabled")
        if self.busy():
            self.state.configure(text="Lecture…" if self.tag is not None else "Application…", fg=GOLD)
        elif page:
            live = "en lecture" if page.live else "hors lecture"
            suffix = f"{live} au relevé · r{page.revision}" if active else "à relire"
            self.state.configure(text=f"{page.address} · {suffix}", fg=GOLD if not active else LIVE)
        else:
            self.state.configure(text="Aucune cue chargée", fg=GOLD)

    def selector_changed(self, *_):
        if self.loading:
            return
        self.controls()
        if self.view and not self.can_edit():
            self.say("Relire la cue choisie avant de la modifier.", GOLD)

    def baseline(self):
        return self.view.parts.get(self.current, self.view.parts[0])

    def changed(self, *_):
        if self.loading or not self.view:
            return
        f, part, page = self.form, self.baseline(), self.view
        for key, value, before in (
            ("SEQ", f["seq_name"].get(), page.sequence_name),
            ("CUE", f["cue_name"].get(), page.cue_name),
            (("PART", self.current), f["name"].get(), part.name),
            (("PARTTIME", self.current), (f["fade"].get(), f["delay"].get()),
             (str(part.fade), str(part.delay)))):
            if value == before:
                self.drafts.pop(key, None)
            else:
                self.drafts[key] = value
        labels = [s for s in ("SEQ", "CUE") if s in self.drafts]
        parts = sorted({k[1] for k in self.drafts if isinstance(k, tuple)})
        changes = []
        if labels:
            changes.append("nom de séquence" if labels == ["SEQ"] else
                           "nom de cue" if labels == ["CUE"] else "noms de séquence et de cue")
        if parts:
            changes.append("parties " + ", ".join(map(str, parts)))
        self.pending_note.configure(text=("En préparation   /   " + "   ·   ".join(changes)) if changes else "")

    def choose_part(self, _=None):
        if not self.can_edit():
            return
        try:
            index = number(self.form["part"].get(), "Partie", 0, 32)
        except ValueError as e:
            self.say(str(e), ERROR)
            return
        self.load_part(index)
        self.controls()

    def pick_part(self, _=None):
        if not self.can_edit():
            return
        chosen = self.part_tree.selection()
        if chosen and int(chosen[0]) != self.current:
            self.load_part(int(chosen[0]))
            self.controls()

    def load_part(self, index):
        self.loading = True
        self.current = index
        base = self.baseline()
        fade, delay = self.drafts.get(("PARTTIME", index), (base.fade, base.delay))
        self.form["fade"].set(fade)
        self.form["delay"].set(delay)
        self.form["part"].set(index)
        self.form["name"].set(self.drafts.get(("PART", index), base.name))
        if index in self.view.parts:
            self.part_tree.selection_set(str(index))
            self.part_tree.see(str(index))
        else:
            self.part_tree.selection_remove(*self.part_tree.selection())
        self.loading = False
        self.changed()

    def selected_keys(self):
        return [self.view.keys[int(i)] for i in self.tree.selection()]

    def inspected_key(self):
        if self.can_edit() and len(self.tree.selection()) == 1:
            return self.selected_keys()[0]
        return None

    def inspect_state(self):
        key = self.inspected_key()
        self.inspect_button.configure(state="normal" if key else "disabled")
        if self.probe and (self.probe.page is not self.view or self.probe.key is not key):
            self.probe.invalidate("Page ou sélection modifiée. Surligner une ligne et relancer la comparaison.")

    def inspect(self):
        key = self.inspected_key()
        if not key or not self.check_link():
            return
        if self.probe is None:
            if __package__:
                from .playtrack import Probe
            else:
                from playtrack import Probe
            self.probe = Probe(self)
        self.probe.present(self.view, key)

    def choose_keys(self, _=None):
        self.inspect_state()
        if not self.can_edit():
            return
        keys = self.selected_keys()
        if keys and len({k.attr for k in keys}) == 1:
            self.form["attr"].set(keys[0].attr)
        if len(keys) == 1:
            self.form["key_fade"].set(keys[0].fade)
            self.form["key_delay"].set(keys[0].delay)
        self.select_button.configure(state="normal" if keys else "disabled")

    def display(self, page):
        previous = self.view
        same = previous and previous.address == page.address
        self.view = page
        self.process = self.desk.proc
        self.ready = True
        self.loading = True
        self.drafts = dict(self.keep)
        f = self.form
        seq, cue = page.address.split(":")
        f["seq"].set(seq)
        f["cue"].set(cue)
        f["seq_name"].set(self.drafts.get("SEQ", page.sequence_name))
        f["cue_name"].set(self.drafts.get("CUE", page.cue_name))
        if not same:
            f["dest_seq"].set(seq)
            f["dest_cue"].set("")
            f["attr"].set("DIM")
            f["key_fade"].set(page.parts[0].fade)
            f["key_delay"].set(page.parts[0].delay)
            self.block.set(False)
        self.tree.delete(*self.tree.get_children())
        for i, k in enumerate(page.keys):
            self.tree.insert("", "end", iid=str(i), values=(
                k.fixture, k.attr, LAYERS[k.layer], k.part, k.fade, k.delay, SOURCES[k.source]))
        self.part_tree.delete(*self.part_tree.get_children())
        for n, part in sorted(page.parts.items()):
            self.part_tree.insert("", "end", iid=str(n),
                                  values=(n, "Cue" if not n else part.name or "—", part.fade, part.delay))
        first = page.start + 1 if page.total else 0
        self.count.configure(text=f"{first}–{page.start+len(page.keys)} sur {page.total}")
        ids = ", ".join(map(str, page.ids))
        if page.selection > len(page.ids):
            ids += f"… (+{page.selection-len(page.ids)})"
        self.selected.configure(text=f"Programmeur · {page.selection} ID   {ids}" if ids else "Aucun ID sélectionné")
        self.load_part(self.preferred if self.preferred is not None else
                       next((n for n in page.parts if n), 1))
        self.controls()
        self.say(self.notice_after or "Temps en millisecondes. Un temps individuel prime sur la partie et la cue.",
                 LIVE if self.notice_after else DIM)

    def read(self):
        if self.closed or self.sending:
            return
        try:
            seq, cue = cue_number.parse_address(self.address())
            self.open_address(seq, cue)
        except ValueError as e:
            self.outdated(str(e))

    def open_address(self, sid, cue):
        if self.closed or self.sending:
            return
        try:
            address = f"{number(str(sid), 'Numéro de séquence')}:{input_cue(cue)}"
        except ValueError as e:
            self.outdated(str(e))
            return
        same = self.view and self.view.address == address
        keep = {}
        if self.drafts:
            if same:
                choice = messagebox.askyesnocancel(
                    "Relecture", "Conserver les noms et temps de parties en préparation ?\n"
                    "Non les remplace par les valeurs du spectacle.", parent=self.win, default="cancel")
                if choice is None:
                    return
                if choice:
                    keep = self.drafts
            elif not messagebox.askyesno("Changer de cue", "Abandonner les saisies locales de cette cue ?",
                                         parent=self.win, default="no"):
                return
        self.request(address, self.view.start if same else 0, keep, self.current if same else None)

    def page(self, direction):
        if not self.can_edit():
            return
        start = self.view.start + direction*PAGE
        if 0 <= start < self.view.total:
            self.request(self.view.address, start, self.drafts, self.current)

    def request(self, address, start, keep, preferred, notice=""):
        self.stop_timer()
        self.requested = address, start
        self.loading = True
        seq, cue = address.split(":")
        self.form["seq"].set(seq)
        self.form["cue"].set(cue)
        self.loading = False
        self.keep, self.preferred, self.notice_after = dict(keep), preferred, notice
        self.tag = next(TAGS) & U32
        self.wait()
        self.desk.dispatch(f"PARTS {address} {start} {self.tag} CUES3")

    def wait(self):
        self.pending_process = self.desk.proc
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
        self.say("Réponse manquante. Relire la cue avant de poursuivre.", ERROR)

    def confirm(self, title, question):
        view = self.view
        if not messagebox.askyesno(title, question, default="no", icon="warning", parent=self.win):
            return False
        if self.view is not view or not self.can_edit():
            self.say("Cue ou sélection modifiée. Opération abandonnée.", GOLD)
            return False
        return True

    def select(self):
        if not self.can_edit():
            return
        ids = list(dict.fromkeys(k.fixture for k in self.selected_keys()))
        if not ids:
            self.say("Choisir au moins une ligne d’attribut.", GOLD)
            return
        self.submit("SELECT " + " ".join(map(str, ids)), "Sélection du programmeur mise à jour.")

    def rename(self, kind):
        if not self.can_edit():
            return
        page = self.view
        if kind == "SEQ":
            key, field, target = "SEQ", "seq_name", page.address.split(":")[0]
        elif kind == "CUE":
            key, field, target = "CUE", "cue_name", page.address
        elif kind == "PART" and self.current and self.current in page.parts:
            key, field, target = ("PART", self.current), "name", f"{page.address} {self.current}"
        else:
            self.say("Créer la partie avant de la nommer.", GOLD)
            return
        try:
            text = encode_label(self.form[field].get())
            if key not in self.drafts:
                self.say("Le nom est inchangé.")
                return
            if text == "-" and not self.confirm("Effacer le nom", "Supprimer le nom enregistré ?"):
                return
            self.submit(f"LABEL {kind} {target} {text}", "Nom enregistré.", remove=(key,))
        except ValueError as e:
            self.say(str(e), ERROR)

    def times(self, prefix=""):
        return duration(self.form[prefix+"fade"].get()), duration(self.form[prefix+"delay"].get())

    def set_part(self):
        if not self.can_edit() or not self.current:
            return
        try:
            fade, delay = self.times()
            self.submit(f"PARTTIME {self.view.address} {self.current} {fade} {delay}",
                        f"Partie {self.current} enregistrée.", remove=(("PARTTIME", self.current),))
        except ValueError as e:
            self.say(str(e), ERROR)

    def drop(self):
        if not self.can_edit() or not self.current or self.current not in self.view.parts:
            return
        n, address = self.current, self.view.address
        if self.confirm("Dissoudre la partie",
                        f"Supprimer la partie {n} de {address} et rendre tous ses attributs à la partie 0 ? "
                        "Les temps individuels sont conservés."):
            self.submit(f"PARTDROP {address} {n}", f"Partie {n} dissoute.",
                        remove=(("PARTTIME", n), ("PART", n)))

    def attribute(self):
        value = self.form["attr"].get()
        if value in (ALL, "ALL"):
            return "ALL"
        if value not in ATTRIBUTES:
            raise ValueError("Choisir un attribut dans la liste.")
        return value

    def scope(self, attr, action, removing):
        page = self.view
        if not page.selection:
            self.say("Sélectionner les ID du programmeur avant d’appliquer ces temps.", GOLD)
            return False
        chosen = {key.fixture for key in self.selected_keys()}
        different = chosen and chosen != set(page.ids)
        if removing or attr == "ALL" or page.selection > len(page.ids) or different:
            target = "tous les attributs de la cue" if attr == "ALL" else attr
            warning = "Les lignes choisies diffèrent de la sélection du programmeur. " if different else ""
            return self.confirm("Sélection du programmeur", warning +
                                f"{action} pour {target} sur les {page.selection} ID sélectionnés "
                                f"dans le programmeur, cue {page.address} ?")
        return True

    def assign(self, release=False):
        if not self.can_edit():
            return
        n = 0 if release else self.current
        if not release and (not n or n not in self.view.parts):
            self.say("Créer la partie avant d’y affecter des attributs.", GOLD)
            return
        try:
            attr = self.attribute()
            if self.scope(attr, f"Appliquer la partie {n}", release):
                self.submit(f"PARTSET {self.view.address} {n} {attr}",
                            f"Partie {n} appliquée. Les temps individuels gardent la priorité.")
        except ValueError as e:
            self.say(str(e), ERROR)

    def time(self, remove=False):
        if not self.can_edit():
            return
        try:
            attr = self.attribute()
            if remove:
                command = f"UNTIME {self.view.address} {attr}"
                action = "Retirer les temps individuels"
            else:
                fade, delay = self.times("key_")
                command = f"TIME {self.view.address} {attr} {fade} {delay}"
                action = f"Appliquer un fondu de {fade} ms et un délai de {delay} ms"
            if self.scope(attr, action, remove):
                self.submit(command, "Temps individuels retirés." if remove else "Temps individuels appliqués.")
        except ValueError as e:
            self.say(str(e), ERROR)

    def destination(self):
        dest = self.address("dest_")
        if dest == self.view.address:
            raise ValueError("Choisir une destination différente de la cue actuelle.")
        return dest

    def copy(self):
        if not self.can_edit():
            return
        try:
            dest = self.destination()
            suffix = " BLOCK" if self.block.get() else ""
            self.submit(f"COPYCUE {self.view.address} {dest}{suffix}",
                        f"Copie créée en {dest}. La source {self.view.address} reste affichée.")
        except ValueError as e:
            self.say(str(e), ERROR)

    def move(self):
        if not self.can_edit():
            return
        try:
            address, dest = self.view.address, self.destination()
            if dest.split(":")[0] != address.split(":")[0]:
                raise ValueError("Déplacement limité à la même séquence. La copie accepte une autre séquence.")
            if self.confirm("Déplacer la cue",
                            f"Déplacer {address} vers {dest} ? Les exécuteurs, télécommandes et repères "
                            "de timecode suivront. Vérifier les macros et l’ordre du suivi au prochain départ."):
                self.submit(f"MOVECUE {address} {dest}", f"Cue déplacée en {dest}. Vérifier les macros.",
                            destination=dest)
        except ValueError as e:
            self.say(str(e), ERROR)

    def delete(self):
        if not self.can_edit():
            return
        if self.view.live:
            self.say("Suppression indisponible pendant la lecture de cette cue.", ERROR)
            return
        address = self.view.address
        if self.confirm("Supprimer la cue",
                        f"Supprimer {address}, ses parties, son éventuel lien vidéo et ses saisies en attente ? "
                        "Cette opération peut modifier le suivi des cues suivantes."):
            self.submit(f"DELETECUE {address} CONFIRM", f"Cue {address} supprimée.")

    def submit(self, command, notice, *, remove=(), destination=None):
        if not self.can_edit():
            return
        if not self.check_link():
            return
        self.sending = command
        self.keep = {k: v for k, v in self.drafts.items() if k not in remove}
        self.destination_after = destination or self.view.address
        self.notice_after = notice
        self.wait()
        self.desk.dispatch(f"PARTEDIT {self.view.revision} {command}")

    def accepted(self):
        self.stop_timer()
        command, self.sending = self.sending, None
        if command.startswith("DELETECUE "):
            self.view = None
            self.ready = False
            self.drafts.clear()
            self.tree.delete(*self.tree.get_children())
            self.part_tree.delete(*self.part_tree.get_children())
            for key in ("cue", "cue_name", "seq_name", "name", "fade", "delay", "key_fade", "key_delay"):
                self.form[key].set("")
            self.count.configure(text="—")
            self.selected.configure(text="Sélection à relire")
            self.pending_note.configure(text="")
            self.controls()
            self.say(self.notice_after, LIVE)
        else:
            self.request(self.destination_after, self.view.start, self.keep, self.current, self.notice_after)

    def outdated(self, reason):
        self.stop_timer()
        self.tag = self.sending = None
        self.ready = False
        if self.probe:
            self.probe.invalidate(reason)
        self.controls()
        self.say(reason, ERROR)

    def check_link(self):
        expected = self.pending_process if self.busy() else self.process
        if (expected is None or self.desk.proc is not expected or getattr(self.desk, "lost", False)
                or expected.poll() is not None):
            self.outdated("Liaison moteur modifiée. Relire la cue avant de poursuivre.")
            return False
        return True

    def receive(self, message):
        if self.closed or self.desk.closing:
            return False
        parts = message.split()
        if len(parts) < 2:
            return False
        state, verb = parts[:2]
        if (self.ready or self.busy()) and not self.check_link():
            return verb == "PLAYTRACK"
        if verb == "PLAYTRACK":
            if self.probe:
                self.probe.receive(message, parts)
            return True
        if self.probe and state == "OK":
            self.probe.playback_changed(parts)
        if verb == "PARTS":
            if self.tag is None or parts[2:3] != [f"#{self.tag}"]:
                return False
            self.stop_timer()
            self.tag = None
            try:
                if state != "OK":
                    raise ValueError(" ".join(parts[3:]) or "Lecture impossible.")
                page = parse_page(parts[3:], *self.requested)
                if self.view and self.desk.proc is self.process and page.revision < self.view.revision:
                    raise ValueError("Révision antérieure au dernier relevé.")
                if page.start and page.start >= page.total:
                    start = max(0, page.total-1)//PAGE * PAGE
                    self.request(page.address, start, self.keep, self.preferred, self.notice_after)
                else:
                    self.display(page)
            except ValueError as e:
                self.ready = False
                self.controls()
                self.say(f"Lecture de {self.requested[0]} refusée. {e}", ERROR)
            return True
        if self.sending:
            if message == "OK " + self.sending:
                self.accepted()
            elif message.startswith(("ERR PARTEDIT ", "ERR commande appliquée")):
                self.stop_timer()
                self.sending = None
                if verb == "PARTEDIT" and "révision" not in message:
                    self.ready = True
                    self.say("Édition refusée. " + " ".join(parts[2:]), ERROR)
                else:
                    self.ready = False
                    self.say(" ".join(parts[2:] if verb == "PARTEDIT" else parts[1:])
                             + ". Relire la cue.", ERROR)
                self.controls()
            return False
        if self.ready and self.view and (edited(parts) or message.startswith("ERR commande appliquée")):
            # Conserver la saisie après une édition extérieure, sans la renvoyer.
            if self.can_edit() and not self.drafts and not self.tree.selection():
                self.request(self.view.address, self.view.start, {}, self.current)
            else:
                self.ready = False
                self.controls()
                self.say("Le spectacle a changé. Relire la cue et vérifier la sélection du programmeur.", GOLD)
        return False

    def close(self):
        if self.closed:
            return
        if not self.desk.closing and (self.drafts or self.sending):
            warning = "Un ordre a déjà été envoyé. Fermer ne l’annule pas. " if self.sending else ""
            if not messagebox.askyesno("Fermer les parties", warning + "Abandonner les saisies et fermer ?",
                                       parent=self.win, default="no"):
                return
        self.closed = True
        if self.probe:
            self.probe.close()
        self.stop_timer()
        self.desk.parts = None
        self.win.destroy()
