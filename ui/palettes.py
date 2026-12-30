"""Composition locale de palettes. Seule la confirmation transmet une édition au moteur."""
from collections import deque
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, watch_write
    from .midi_ports import REPLACEMENTS, enable, visible
    from .programmer import PAGE, REQUESTS, Preset, attribute, read_page, signed
    from .preset_refs import MAX, delta, formatted, ident, integer, resolve
    from .preset_batch import row, button, label, entry, table
else:
    from gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, watch_write
    from midi_ports import REPLACEMENTS, enable, visible
    from programmer import PAGE, REQUESTS, Preset, attribute, read_page, signed
    from preset_refs import MAX, delta, formatted, ident, integer, resolve
    from preset_batch import row, button, label, entry, table


TIMEOUT, REVIEW = 6., 25.
HEAD = ("id", "exists", "blind", "selection", "ids", "ready", "catalog",
        "direct", "parents", "ancestors", "depth", "total")
LABELS = {"SAVE": "Enregistrer", "LINK": "Rappeler lié", "COPY": "Copier les valeurs",
          "DROP": "Supprimer", "RELINK": "Relier et supprimer"}


class Leaf(NamedTuple):
    preset: Preset
    offset: int
    path: tuple

    @property
    def key(self):
        return self.preset.attr, self.preset.kind

    @property
    def code(self):
        return formatted(self.preset, self.offset)

    def describe(self):
        path = " › ".join(f"G{i}" for i in self.path)
        return f"{path} › P{self.preset.ident}    ·    {self.preset.value}  {self.offset:+}    →    {self.code}"


class Member(NamedTuple):
    name: str
    leaves: tuple

    @property
    def nested(self):
        return self.name.startswith("G")

    @property
    def offset(self):
        return 0 if self.nested else self.leaves[0].offset

    @property
    def token(self):
        return self.name+(f":{self.offset}" if self.offset else "")


def flatten(members):
    return tuple(leaf for member in members for leaf in member.leaves)


def keys(members):
    return {leaf.key for leaf in flatten(members)}


class Palette(NamedTuple):
    ident: int
    blind: bool
    selection: int
    ids: tuple
    ready: str
    catalog: tuple
    members: tuple
    parents: tuple
    ancestors: tuple
    revision: int

    @property
    def context(self):
        return self.revision, self.blind, self.selection, self.ids, self.catalog

    @property
    def exists(self):
        return bool(self.members)

    @property
    def leaves(self):
        return flatten(self.members)

    @property
    def depth(self):
        return max((len(leaf.path) for leaf in self.leaves), default=0)

    def reason(self):
        if ":" in self.ready:
            fixture, attr = self.ready.split(":")
            return f"ID {fixture} sans {attr}"
        return {"NONE": "Palette libre", "OK": "Rappel possible", "EMPTY": "Sélection vide",
                "LIMIT": "Plus de 65 535 écritures"}[self.ready]


def sequence(text, limit, ordered=True):
    parts = [] if text == "-" else text.split(",", limit)
    if len(parts) > limit:
        raise ValueError("Trop de numéros dans la liste.")
    result = tuple(ident(n, "Identifiant") for n in parts)
    if len(set(result)) != len(result) or ordered and result != tuple(sorted(result)):
        raise ValueError("Liste dupliquée ou mal ordonnée.")
    return result


def parse_leaf(token):
    parts = token.split("@")
    if len(parts) != 7 or parts[1] not in ("ABS", "REL"):
        raise ValueError("Valeur de palette illisible.")
    pid, kind, attr, offset, value, result, path = parts
    value = delta(value) if kind == "REL" else integer(value, "Absolu", 0, 65535)
    preset = Preset(ident(pid), kind, attribute(attr), value)
    offset = delta(offset)
    if result != str(resolve(preset, offset)):
        raise ValueError("Le niveau et le décalage du preset ne correspondent pas.")
    ids = path.split(":", 8)
    if len(ids) > 8:
        raise ValueError("Plus de huit niveaux de palettes.")
    return Leaf(preset, offset, tuple(ident(i, "Palette") for i in ids))


def group(leaves):
    """Reconstruire les membres directs depuis les chemins, dans l’ordre du moteur."""
    members = []
    for leaf in leaves:
        if len(leaf.path) == 1:
            members.append(Member(f"P{leaf.preset.ident}", (leaf,)))
        else:
            name = f"G{leaf.path[1]}"
            if members and members[-1].name == name:
                members[-1] = Member(name, members[-1].leaves+(leaf,))
            else:
                members.append(Member(name, (leaf,)))
    return tuple(members)


def validate(source, members):
    """Même borne pour un relevé du moteur et pour une proposition locale."""
    leaves = flatten(members)
    if not source.ident or not 1 <= len(members) <= len(leaves) <= 32:
        raise ValueError("Une palette doit réunir de 1 à 32 presets après développement.")
    if not source.exists and len(source.catalog) >= 128:
        raise ValueError("Le catalogue contient déjà 128 palettes.")
    if group(leaves) != tuple(members) or len({m.name for m in members}) != len(members):
        raise ValueError("Membre répété ou chemins incompatibles.")
    # Un parent direct demande au moins un niveau supplémentaire. Un parent
    # indirect en demande au moins deux. Le moteur vérifie chaque arbre réel.
    above = int(bool(source.parents))+int(len(source.ancestors) > len(source.parents))
    presets, attrs, paths = set(), set(), {}
    catalog = set(source.catalog)
    previous = ()
    for leaf in leaves:
        preset, path = leaf.preset, leaf.path
        if (not 1 <= len(path) <= 8-above or path[0] != source.ident
                or not set(path[1:]) <= catalog):
            raise ValueError("Dépendance absente ou profondeur supérieure à huit niveaux.")
        if len(set(path)) != len(path) or set(path).intersection(source.ancestors):
            raise ValueError("Cycle de palettes interdit.")
        # Un même sous-arbre est développé à une seule place et sans interruption.
        for i, node in enumerate(path):
            prefix = path[:i+1]
            if node in paths and (paths[node] != prefix or previous[:i+1] != prefix):
                raise ValueError("Une sous-palette apparaît à plusieurs endroits.")
            paths[node] = prefix
        previous = path
        if preset.ident in presets or leaf.key in attrs:
            raise ValueError(f"{preset.attr} · {preset.title} figure déjà dans cette palette.")
        presets.add(preset.ident)
        attrs.add(leaf.key)
    return tuple(members)


def parse_palette(fields, requested):
    if not len(HEAD)+1 <= len(fields) <= len(HEAD)+33:
        raise ValueError("Aperçu de palette incomplet ou trop long.")
    head = {}
    for name, token in zip((*HEAD, "revision"), [*fields[:len(HEAD)], fields[-1]]):
        key, sep, value = token.partition("=")
        if key != name or not sep or not value:
            raise ValueError(f"Champ {name} de palette absent.")
        head[name] = value
    n = integer(head["id"], "Palette", 0, 65535)
    exists = bool(integer(head["exists"], "Présence", 0, 1))
    blind = bool(integer(head["blind"], "Mode", 0, 1))
    selection = integer(head["selection"], "Sélection", 0, 65535)
    ids = sequence(head["ids"], 12, False)
    catalog, parents, ancestors = (sequence(head[k], 128) for k in ("catalog", "parents", "ancestors"))
    leaves = tuple(parse_leaf(t) for t in fields[len(HEAD):-1])
    ready = head["ready"]
    result = Palette(n, blind, selection, ids, ready, catalog, group(leaves), parents, ancestors,
                     integer(head["revision"], "Révision"))
    if (n != requested or len(ids) != min(12, selection)
            or exists != (n in catalog) or exists != result.exists
            or head["depth"] != str(result.depth) or head["total"] != str(len(leaves))
            or head["direct"] != (",".join(m.token for m in result.members) or "-")):
        raise ValueError("Numéro, sélection ou contenu de la palette incohérent.")
    if (n in ancestors or not set(parents) <= set(ancestors) <= set(catalog)
            or bool(parents) != bool(ancestors) or not exists and parents):
        raise ValueError("Dépendances parentes incohérentes.")
    if exists:
        validate(result, result.members)
    expected = ("NONE" if not exists else "EMPTY" if not selection else
                "LIMIT" if selection*len(leaves) > 65535 else "OK")
    if ready != expected:
        fixture, sep, attr = ready.partition(":")
        if (expected != "OK" or not sep or ident(fixture, "Projecteur") not in ids and selection <= 12
                or attr not in {leaf.preset.attr for leaf in leaves}):
            raise ValueError("État de rappel incohérent.")
    return result


def parse_bank(fields, start):
    bank = read_page("PRESETS", fields, start)
    expected = [f"start={start}", f"total={bank.total}",
                *(f"{p.ident}@{p.kind}@{p.attr}@{p.value}" for p in bank.rows.values()),
                f"revision={bank.revision}"]
    if list(fields) != expected or start and start >= bank.total:
        raise ValueError("Page de presets décalée ou mal formée.")
    return bank


def compare(source, bank, members):
    if source.revision != bank.revision:
        raise ValueError("Le catalogue et la palette ne sont plus de la même révision.")
    presets = {}
    for leaf in (*source.leaves, *flatten(members)):
        p = leaf.preset
        if presets.setdefault(p.ident, p) != p:
            raise ValueError("Deux définitions du même preset.")
    rows = sorted(bank.rows)
    if not rows:
        if presets:
            raise ValueError("Le catalogue vide ne contient pas les presets de la palette.")
        return
    if (len(presets) > bank.total or sum(pid < rows[0] for pid in presets) > bank.start
            or sum(pid > rows[-1] for pid in presets) > bank.total-bank.start-len(rows)
            or any(rows[0] <= pid <= rows[-1] and bank.rows.get(pid) != p for pid, p in presets.items())):
        raise ValueError("Les niveaux de la palette et ceux du catalogue divergent.")


def nested(source, draft, child):
    if source.context != child.context or not child.exists:
        raise ValueError("Palette absente ou contexte modifié.")
    extra = Member(f"G{child.ident}", tuple(
        leaf._replace(path=(source.ident,)+leaf.path) for leaf in child.leaves))
    return validate(source, (*draft, extra))


class Plan(NamedTuple):
    action: str
    source: Palette
    draft: tuple
    target: Palette | None = None

    @property
    def proposed(self):
        if self.action == "DROP":
            return ()
        return self.target.members if self.target else self.draft

    def body(self):
        page, action, target = self.source, self.action, self.target
        n = page.ident
        if action not in LABELS or not n or (target is not None) != (action == "RELINK"):
            raise ValueError("Action de palette incorrecte.")
        if action == "SAVE":
            if page.blind or self.draft == page.members:
                raise ValueError("Une nouvelle composition en direct est nécessaire.")
            return f"PALETTE {n} "+" ".join(m.token for m in validate(page, self.draft))
        if not page.exists or self.draft != page.members:
            raise ValueError("Lire une palette enregistrée sans modification locale.")
        if action in ("LINK", "COPY"):
            if page.ready != "OK":
                raise ValueError(page.reason()+".")
            return f"APPLYPALETTE {n}"+(" COPY" if action == "COPY" else "")
        if page.blind:
            raise ValueError("Suppression réservée au direct.")
        if action == "DROP":
            if page.parents:
                raise ValueError("Cette palette a des parents. Choisir un remplaçant.")
            return f"UNPALETTE {n}"
        if (not page.parents or not target.exists or target.context != page.context
                or target.ident == n or target.ident in page.ancestors
                or keys(page.members) != keys(target.members)):
            raise ValueError("Choisir une palette distincte, de mêmes attributs et couches, sans cycle.")
        return f"UNPALETTE {n} RELINK {target.ident}"

    def explain(self):
        s = self.source
        if self.action in ("LINK", "COPY"):
            mode = ("En aveugle. Aucun effet sur le direct." if s.blind else
                    "En direct. Les sorties peuvent changer immédiatement.")
            kind = "en gardant les liens" if self.action == "LINK" else "avec des valeurs figées"
            return f"Rappeler G{s.ident} {kind} sur {count_text(s.selection, 'projecteur')} ? {mode}"
        if self.action == "RELINK":
            parent = "son parent" if len(s.parents) == 1 else f"ses {len(s.parents)} parents"
            return (f"Supprimer G{s.ident} et relier {parent} à G{self.target.ident} ? "
                    "Seuls les prochains rappels des parents changeront.")
        if self.action == "DROP":
            return f"Supprimer G{s.ident} ? Les presets et les rappels déjà effectués resteront intacts."
        verb = "Remplacer" if s.exists else "Créer"
        scope = ("Aucun rappel en cours ne changera." if not s.ancestors else
                 f"Effet au prochain rappel de G{s.ident} et des palettes de l’onglet Parents.")
        return f"{verb} G{s.ident} avec {count_text(len(flatten(self.draft)), 'valeur')} ? {scope}"

    def verify(self, actual):
        s = self.source
        if ((actual.revision, actual.blind, actual.selection, actual.ids)
                != (s.revision+1, s.blind, s.selection, s.ids)):
            raise ValueError("Le spectacle a encore changé après la confirmation.")
        if self.action in ("LINK", "COPY"):
            ok = actual == s._replace(revision=s.revision+1)
        elif self.action == "SAVE":
            ok = (actual.ident == s.ident and actual.members == self.draft and actual.parents == s.parents
                  and actual.ancestors == s.ancestors and set(actual.catalog) == set(s.catalog) | {s.ident})
        else:
            ok = set(actual.catalog) == set(s.catalog) - {s.ident}
            if self.target:
                target = self.target
                ok = (ok and actual.ident == target.ident and actual.members == target.members
                      and set(actual.parents) == (set(target.parents) | set(s.parents)) - {s.ident}
                      and set(actual.ancestors) == (set(target.ancestors) | set(s.ancestors)) - {s.ident})
            else:
                ok = ok and not actual.ident
        if not ok:
            raise ValueError("La palette relue diffère de la confirmation.")


class Request(NamedTuple):
    kind: str
    tag: int
    deadline: float
    number: int
    plan: Plan | None = None


def chooser(parent, variable):
    combo = ttk.Combobox(parent, textvariable=variable, state="readonly", width=7,
                         font=("Helvetica", -15), height=12)
    combo.pack(side="left", padx=(0, 4), ipady=4)
    return combo


def card(parent):
    return tk.Frame(parent, bg=PANEL, padx=5, pady=5)


def first(table):
    selected = table.selection()
    return int(selected[0]) if selected else None


def choose(table, index):
    if index is not None and table.exists(str(index)):
        table.selection_set(str(index))
        table.see(str(index))


def count_text(n, singular):
    return f"{n} {singular}"+("s" if n > 1 else "")


class Palettes:
    def __init__(self, desk, num=0):
        self.initial = integer(str(num), "Palette", 0, 65535)
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=9, pady=7)
        self.win.title("GrandFA   /   Palettes de presets")
        self.win.geometry(f"{max(960, min(1160, self.win.winfo_screenwidth()-42))}x"
                          f"{max(605, min(750, self.win.winfo_screenheight()-92))}")
        self.win.minsize(960, 605)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Deactivate>", self.hidden, add="+")
        self.win.bind("<Unmap>", self.hidden, add="+")
        self.closed = self.filling = False
        self.process = self.pending = self.timer = self.review = self.latest = None
        self.source = self.bank = self.index = None
        self.draft, self.incoming, self.owned = (), {}, deque(maxlen=128)
        self.records = []
        self.pid = tk.StringVar(self.win, str(num) if num else "")
        self.child = tk.StringVar(self.win)
        self.target = tk.StringVar(self.win)
        self.shift = tk.StringVar(self.win)
        self.bank_num = tk.StringVar(self.win, "1")
        self.layout()
        for variable in (self.pid, self.child, self.target, self.shift, self.bank_num):
            watch_write(self.win, variable, self.changed)
        self.reset()
        self.tick()

    def layout(self):
        style = ttk.Style(self.win)
        style.configure("PresetBatch.TButton", font=("Helvetica", -14), padding=(3, 3))
        style.configure("PresetBatch.Treeview", rowheight=30, font=("Helvetica", -14))
        style.configure("PresetBatch.Treeview.Heading", font=("Helvetica", -13, "bold"))
        head = row(self.win)
        label(head, "Palette G", INK, 18)
        self.selector = chooser(head, self.pid)
        self.selector.bind("<Return>", self.refresh)
        self.selector.bind("<<ComboboxSelected>>", self.refresh)
        self.read_button = button(head, "Lire", self.refresh)
        self.new_button = button(head, "Nouvelle", self.new)
        self.mode = label(head, width=1, size=15)
        self.summary = label(row(self.win), width=1)
        footer = row(self.win)
        footer.pack_configure(side="bottom")
        self.confirm_button = button(footer, "Confirmer", self.confirm, "right")
        self.cancel_button = button(footer, "Annuler", self.cancel, "right")
        self.info = label(footer, width=1, height=3, wraplength=655)
        actions = row(self.win)
        actions.pack_configure(side="bottom")
        self.link_button = button(actions, "Rappel lié…", lambda: self.prepare("LINK"))
        self.copy_button = button(actions, "Copie figée…", lambda: self.prepare("COPY"))
        self.save_button = button(actions, "Enregistrer…", lambda: self.prepare("SAVE"))
        self.drop_button = button(actions, "Supprimer…", lambda: self.prepare("DROP"))
        label(actions, "  Vers G", DIM, 13)
        self.replacement = chooser(actions, self.target)
        self.redirect_button = button(actions, "Relier et supprimer…", self.redirect)

        main = tk.Frame(self.win, bg=BG)
        main.pack(fill="both", expand=True, pady=4)
        left, middle, right = (card(main) for _ in range(3))
        left.pack(side="left", fill="both", expand=True, padx=(0, 5))
        middle.pack(side="left", fill="both", expand=True, padx=(0, 5))
        right.pack(side="left", fill="both", expand=True)
        self.count = label(row(left), width=1, color=INK, size=16)
        self.presets = table(left, (("Preset", 58), ("Attribut", 82), ("Type", 47), ("Niveau", 74)), 5)
        self.presets.bind("<<TreeviewSelect>>", self.controls)
        line = row(left)
        self.prev_button = button(line, "‹", lambda: self.page(-1))
        self.page_entry = entry(line, self.bank_num, 4)
        self.page_entry.bind("<Return>", self.page)
        self.pages = label(line, "/ —", INK, 13)
        self.next_button = button(line, "›", lambda: self.page(1))
        self.page_button = button(line, "Voir", self.page)
        self.add_button = button(row(left), "Ajouter le preset  →", self.add)
        line = row(left)
        label(line, "G", INK)
        self.group = chooser(line, self.child)
        self.nest_button = button(line, "Imbriquer  →", self.nest)

        self.heading = label(row(middle), "Composition", INK, 16, width=1)
        self.members = table(middle, (("Membre", 72), ("Écart", 71), ("Valeurs", 62)), 5)
        self.members.bind("<<TreeviewSelect>>", self.pick)
        line = row(middle)
        self.up_button = button(line, "↑", lambda: self.move(-1))
        self.down_button = button(line, "↓", lambda: self.move(1))
        self.remove_button = button(line, "Retirer", self.remove)
        line = row(middle)
        self.shift_entry = entry(line, self.shift, 7)
        self.shift_entry.bind("<Return>", self.offset)
        self.offset_button = button(line, "Décaler P", self.offset)
        self.revert_button = button(row(middle), "Rétablir la composition", self.revert)

        self.notebook = ttk.Notebook(right)
        self.notebook.pack(fill="both", expand=True)
        values, owners = (tk.Frame(self.notebook, bg=PANEL) for _ in range(2))
        self.notebook.add(values, text="  Niveaux  ")
        self.notebook.add(owners, text="  Parents  ")
        self.values = table(values, (("Attr.", 81), ("Type", 45), ("G lue", 73), ("Projet", 73), ("Preset", 61)), 6)
        self.values.tag_configure("removed", foreground="#6f292d", background="#ffe8e2")
        self.values.bind("<<TreeviewSelect>>", self.describe)
        self.detail = label(row(values), size=13, width=1, height=3, wraplength=307)
        label(row(values), "* Limite atteinte   ·   Avant mélange", GOLD, 13, width=1)
        self.parents = table(owners, (("Palette", 100), ("Lien", 145)), 5)
        self.parents.bind("<<TreeviewSelect>>", self.controls)
        self.parent_button = button(row(owners), "Lire la palette parente", self.parent)
        label(row(owners), "Une nouvelle composition agit au prochain rappel de chaque parent.",
              size=13, width=1, height=3, wraplength=297)

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def idle(self):
        return self.connected() and not self.pending and not self.review

    def current(self):
        return self.source and self.pid.get() == str(self.source.ident or "")

    def editable(self):
        return (self.idle() and self.current() and self.source.ident and not self.source.blind
                and (self.source.exists or len(self.source.catalog) < 128))

    def dirty(self):
        return self.source and self.source.members != self.draft

    def selected(self):
        if self.index is not None and 0 <= self.index < len(self.draft):
            return self.draft[self.index]
        return None

    def unfinished(self):
        member = self.selected()
        return bool(member and not member.nested and self.shift.get() != str(member.offset))

    def controls(self, *_):
        if self.closed:
            return
        idle = self.idle()
        s = self.source
        current = idle and self.current()
        changed = self.dirty() or self.unfinished()
        editable = self.editable()
        add = editable and not self.unfinished() and len(flatten(self.draft)) < 32
        selected = self.selected()
        can = current and s.exists and not changed
        link = can and s.ready == "OK"
        self.selector.configure(state="normal" if idle and not changed else "disabled")
        enable(self.read_button, idle and not changed)
        enable(self.new_button, idle and not changed and s and len(s.catalog) < 128)
        enable(self.prev_button, current and self.bank and self.bank.start)
        enable(self.next_button, current and self.bank and self.bank.start+PAGE < self.bank.total)
        enable(self.page_entry, current and self.bank)
        enable(self.page_button, current and self.bank)
        enable(self.add_button, add and self.presets.selection() and self.on_page())
        self.group.configure(state="readonly" if add else "disabled")
        enable(self.nest_button, add and self.child.get())
        move = editable and selected and not self.unfinished()
        enable(self.up_button, move and self.index > 0)
        enable(self.down_button, move and self.index+1 < len(self.draft))
        enable(self.remove_button, move)
        shift = editable and selected and not selected.nested
        enable(self.shift_entry, shift)
        enable(self.offset_button, shift and self.unfinished())
        enable(self.revert_button, idle and changed)
        enable(self.link_button, link)
        enable(self.copy_button, link)
        enable(self.save_button, editable and self.dirty() and self.draft and not self.unfinished())
        enable(self.drop_button, can and not s.blind and not s.parents)
        redirect = can and not s.blind and s.parents
        self.replacement.configure(state="readonly" if redirect else "disabled")
        enable(self.redirect_button, redirect and self.target.get())
        enable(self.parent_button, current and not changed and self.parents.selection())
        enable(self.confirm_button, self.review and self.connected() and not self.pending)
        enable(self.cancel_button, self.review or self.pending and self.pending.kind in ("RELINK", "NEST"))

    def put(self, variable, text):
        self.filling = True
        try:
            variable.set(str(text))
        finally:
            self.filling = False

    def say(self, text, color=DIM):
        self.info.configure(text=text[:210], fg=color)

    def changed(self, *_):
        if self.closed or self.filling:
            return
        if self.review or self.pending and self.pending.kind in ("RELINK", "NEST"):
            self.cancel()
        if self.source and not self.current():
            self.say("Lire le numéro choisi avant de poursuivre.", GOLD)
        elif self.bank and not self.on_page():
            self.say("Utiliser Voir pour charger la page demandée avant d’ajouter un preset.", GOLD)
        elif self.unfinished():
            self.say("Valider le décalage du preset ou rétablir la composition.", GOLD)
        self.controls()

    def reset(self, forget=False):
        self.pending = self.review = self.source = self.bank = self.index = None
        self.incoming.clear()
        self.records.clear()
        self.draft = ()
        if forget:
            self.latest = None
            self.put(self.pid, "")
        for variable in (self.shift, self.child, self.target):
            self.put(variable, "")
        self.put(self.bank_num, "1")
        for combo in (self.group, self.replacement, self.selector):
            combo.configure(values=())
        for tree in (self.presets, self.members, self.values, self.parents):
            tree.delete(*tree.get_children())
        self.heading.configure(text="Composition")
        self.mode.configure(text="Aucune palette lue", fg=GOLD)
        self.summary.configure(text="")
        self.notebook.tab(1, text="  Parents  ")
        self.detail.configure(text="")
        self.pages.configure(text="/ —")
        self.count.configure(text="Presets")
        self.controls()

    def bank_display(self, bank):
        self.bank = bank
        self.presets.delete(*self.presets.get_children())
        for pid, p in bank.rows.items():
            self.presets.insert("", "end", iid=str(pid), values=(pid, p.attr, p.kind, formatted(p)))
        self.count.configure(text=count_text(bank.total, "preset"))
        self.put(self.bank_num, bank.start//PAGE+1)
        self.pages.configure(text=f"/ {max(1, (bank.total+PAGE-1)//PAGE)}")

    def on_page(self):
        return self.bank and self.bank_num.get() == str(self.bank.start//PAGE+1)

    def display(self, source, bank):
        self.source = source
        self.latest = source.revision
        self.draft = source.members
        self.bank_display(bank)
        self.selector.configure(values=source.catalog)
        choices = tuple(i for i in source.catalog if i != source.ident and i not in source.ancestors)
        for field in (self.group, self.replacement):
            field.configure(values=choices)
        ids = ", ".join(map(str, source.ids)) or "aucun"
        if source.selection > len(source.ids):
            ids += "…"
        mode = "AVEUGLE" if source.blind else "DIRECT"
        ready = source.reason() if source.ident else "Catalogue"
        self.mode.configure(text=f"{mode}   ·   {ready}   ·   Révision {source.revision}",
                            fg=GOLD if source.blind or source.ready != "OK" else LIVE)
        self.summary.configure(text=(f"{len(source.catalog)} / 128 palettes    ·    "
                                     f"{count_text(source.selection, 'projecteur')}    ·    ID {ids}"))
        for n in source.ancestors:
            self.parents.insert("", "end", iid=str(n), values=(f"G{n}", "Direct" if n in source.parents else "Indirect"))
        self.notebook.tab(1, text=f"  Parents  ·  {len(source.ancestors)}  ")
        self.paint()
        if not source.ident:
            self.say("Choisir un numéro de palette dans la liste ou utiliser Nouvelle.")
        elif source.blind:
            self.say("Le rappel agit dans le programmeur en aveugle. Revenir au direct pour modifier le catalogue.", GOLD)
        elif not source.exists:
            if len(source.catalog) == 128:
                self.say("128 palettes dans le catalogue. Retirer une palette avant un nouvel ajout.", GOLD)
            else:
                self.say(f"G{source.ident} est libre. Ajouter un preset ou imbriquer une palette.")
        else:
            self.say("Le rappel lié suit les futurs changements des presets. La copie fige les valeurs.")

    def paint(self, index=None):
        self.index = None
        self.put(self.shift, "")
        self.members.delete(*self.members.get_children())
        for i, m in enumerate(self.draft):
            values = (m.name, "—" if m.nested else f"{m.offset:+}", len(m.leaves))
            self.members.insert("", "end", iid=str(i), values=values)
        choose(self.members, index)
        self.pick()
        self.heading.configure(text=("Brouillon" if self.dirty() else "Composition")
                               +f" · {len(flatten(self.draft))}/32", fg=GOLD if self.dirty() else INK)
        self.show_values(self.draft)

    def show_values(self, members):
        self.records.clear()
        self.values.delete(*self.values.get_children())
        self.notebook.select(0)
        before = {leaf.key: leaf for leaf in self.source.leaves}
        after = {leaf.key: leaf for leaf in flatten(members)}
        for key in dict.fromkeys((*after, *before)):
            old, new = before.get(key), after.get(key)
            row = new or old
            values = (*key, old.code if old else "—", new.code if new else "—",
                      f"P{new.preset.ident}" if new else "—")
            tags = ("removed",) if not new else ("clip",) if "*" in new.code else ()
            self.values.insert("", "end", iid=str(len(self.records)), values=values, tags=tags)
            self.records.append(row)
        if self.selected() and not self.review:
            self.locate()
        else:
            choose(self.values, 0)
        self.describe()
        self.controls()

    def describe(self, _=None):
        if self.closed:
            return
        n = first(self.values)
        self.detail.configure(text=self.records[n].describe() if n is not None else "Choisir un membre pour voir son origine.")

    def locate(self):
        choose(self.values, sum(len(member.leaves) for member in self.draft[:self.index]))

    def pick(self, _=None):
        if self.closed:
            return
        n = first(self.members)
        if n != self.index:
            if self.unfinished():
                choose(self.members, self.index)
                return
            self.index = n
            m = self.selected()
            self.put(self.shift, str(m.offset) if m and not m.nested else "")
            if m and not self.review:
                self.locate()
        self.controls()

    def propose(self, members, index=None):
        if members:
            validate(self.source, members)
            compare(self.source, self.bank, members)
        self.draft = tuple(members)
        self.paint(index)
        if self.dirty():
            self.say("Brouillon local. Contrôler les niveaux puis choisir Enregistrer ou rétablir la composition.", GOLD)
        else:
            self.say("La composition correspond à celle du moteur.")

    def add(self):
        if not self.editable() or self.unfinished() or not self.on_page():
            return
        p = self.bank.rows.get(first(self.presets))
        if p:
            try:
                member = Member(f"P{p.ident}", (Leaf(p, 0, (self.source.ident,)),))
                self.propose((*self.draft, member), len(self.draft))
            except ValueError as exc:
                self.say(str(exc), ERROR)

    def offset(self, _=None):
        member = self.selected()
        if not self.editable() or not member or member.nested:
            return
        try:
            leaf = member.leaves[0]._replace(offset=signed(self.shift.get()))
            draft = list(self.draft)
            draft[self.index] = Member(member.name, (leaf,))
            self.propose(draft, self.index)
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def move(self, step):
        if not self.editable() or self.unfinished() or self.index is None:
            return
        draft = list(self.draft)
        pos = self.index+step
        if 0 <= pos < len(draft):
            draft.insert(pos, draft.pop(self.index))
            self.propose(draft, pos)

    def remove(self):
        if self.editable() and not self.unfinished() and self.index is not None:
            draft = list(self.draft)
            draft.pop(self.index)
            self.propose(draft, min(self.index, len(draft)-1) if draft else None)

    def revert(self):
        if self.idle() and self.source:
            self.propose(self.source.members)

    def nest(self):
        if self.editable() and not self.unfinished():
            self.dependency("NEST", self.child.get())

    def redirect(self):
        if self.editable() and not self.dirty() and self.source.parents and not self.unfinished():
            self.dependency("RELINK", self.target.get())

    def dependency(self, kind, token):
        try:
            n = ident(token, "Palette")
            if n not in self.source.catalog or n == self.source.ident or n in self.source.ancestors:
                raise ValueError("Palette absente ou cycle de palettes.")
            if kind == "NEST" and any(m.name == f"G{n}" for m in self.draft):
                raise ValueError("Palette déjà présente dans cette composition.")
            self.request(kind, n)
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def parent(self):
        if self.idle() and self.source:
            n = first(self.parents)
            if n in self.source.ancestors:
                self.open_id(n)

    def page(self, step=0):
        if not self.idle() or not self.current() or not self.bank:
            return
        try:
            if isinstance(step, int) and step:
                start = self.bank.start+PAGE*step
            else:
                start = (integer(self.bank_num.get(), "Page", 1, 512)-1)*PAGE
            if not 0 <= start < max(1, self.bank.total):
                raise ValueError("Page absente du catalogue.")
            self.request("BANK", start)
        except ValueError as exc:
            self.put(self.bank_num, self.bank.start//PAGE+1)
            self.say(str(exc), ERROR)
            self.controls()

    def new(self):
        if self.source:
            num = next((n for n in range(1, 129) if n not in self.source.catalog), None)
            if num:
                self.open_id(num)

    def refresh(self, _=None):
        self.open_id(self.pid.get() or 0)

    def open_id(self, num):
        if not self.idle():
            return
        if self.dirty() or self.unfinished():
            self.say("Enregistrer le brouillon ou rétablir la composition avant de changer de palette.", GOLD)
            return
        try:
            self.load(integer(str(num), "Palette", 0, 65535))
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def load(self, n, plan=None):
        self.reset()
        self.put(self.pid, n or "")
        self.request("OPEN", n, plan)

    def request(self, kind, number, plan=None):
        tag = next(REQUESTS)
        req = self.pending = Request(kind, tag, time.monotonic()+TIMEOUT, number, plan)
        self.incoming.clear()
        self.controls()
        if kind == "WRITE":
            self.say("Édition envoyée. Attendre la réponse sans renvoyer de commande.", GOLD)
            self.desk.dispatch(f"PALCHANGE {plan.source.revision} {tag} {plan.body()}")
            return
        self.say("Vérification de l’édition…" if plan else "Lecture du moteur…", GOLD)
        if kind != "BANK":
            self.desk.dispatch(f"PALETTEVIEW {number} {tag}")
        if kind in ("OPEN", "BANK") and self.pending is req and self.connected():
            self.owned.append(f"#{tag}")
            self.desk.dispatch(f"PRESETS {number if kind == 'BANK' else 0} {tag}")

    def prepare(self, action, target=None):
        if not self.idle() or not self.current() or self.unfinished():
            return
        try:
            plan = Plan(action, self.source, self.draft, target)
            plan.body()
            compare(self.source, self.bank, plan.proposed)
            if self.source.revision == MAX:
                raise ValueError("Révision hors limites.")
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.review = plan, time.monotonic()+REVIEW
        self.show_values(plan.proposed)
        self.say(plan.explain(), GOLD)
        self.controls()

    def confirm(self):
        if self.closed or not self.review or self.pending:
            return
        plan, deadline = self.review
        if (not self.connected() or not self.current() or self.source != plan.source
                or self.latest != plan.source.revision or self.draft != plan.draft
                or self.unfinished() or time.monotonic() >= deadline
                or plan.target and self.target.get() != str(plan.target.ident)):
            self.cancel()
            return
        self.review = None
        self.request("WRITE", plan.source.ident, plan)

    def cancel(self, _=None):
        if self.closed:
            return
        if self.pending and self.pending.kind in ("NEST", "RELINK"):
            self.pending = None
        elif self.review:
            self.review = None
            self.show_values(self.draft)
        else:
            return
        self.say("Confirmation abandonnée. Aucun ordre envoyé.", GOLD)
        self.controls()

    def fail(self, reason):
        pending = self.pending
        self.reset()
        if pending and pending.kind == "WRITE":
            reason = "Résultat incertain. "+reason+" Relire sans renvoyer l’ordre."
        elif pending and pending.plan:
            reason = "Édition confirmée. "+reason+" Vérifier sans renvoyer l’ordre."
        else:
            reason += " Relire la palette."
        self.say(reason, ERROR)

    def loaded(self, req, verb, fields):
        if verb in self.incoming:
            if self.incoming[verb] != fields:
                raise ValueError("Deux résultats différents pour la même lecture.")
            return
        self.incoming[verb] = fields
        if len(self.incoming) != 2:
            return
        source = parse_palette(self.incoming["PALETTEVIEW"], req.number)
        bank = parse_bank(self.incoming["PRESETS"], 0)
        self.incoming.clear()
        if self.pid.get() != str(req.number or "") or self.latest is not None and source.revision < self.latest:
            raise ValueError("Palette ou révision périmée.")
        compare(source, bank, source.members)
        if req.plan:
            req.plan.verify(source)
        self.pending = None
        self.display(source, bank)
        if req.plan:
            plan = req.plan
            note = {"LINK": "Rappel lié confirmé", "COPY": "Copie des valeurs confirmée",
                    "SAVE": "Composition enregistrée et relue", "DROP": "Palette supprimée",
                    "RELINK": f"Palette supprimée et parents redirigés vers G{source.ident}"}[plan.action]
            self.say(f"G{plan.source.ident}   ·   {note}.", LIVE)

    def accept(self, req, verb, fields):
        if req.kind == "WRITE":
            plan = req.plan
            revision = plan.source.revision+1
            if fields != [f"revision={revision}"]:
                raise ValueError("Accusé de réception incohérent.")
            self.latest = revision
            target = plan.target.ident if plan.target else 0 if plan.action == "DROP" else req.number
            self.load(target, plan)
            return
        if req.kind == "OPEN":
            self.loaded(req, verb, fields)
            return
        if not self.current():
            raise ValueError("La palette en cours a changé.")
        if req.kind == "BANK":
            page = parse_bank(fields, req.number)
            if page.total != self.bank.total:
                raise ValueError("La taille du catalogue a changé.")
            compare(self.source, page, self.draft)
            self.pending = None
            self.bank_display(page)
            self.say("Catalogue actualisé. Le brouillon reste local.")
            return
        child = parse_palette(fields, req.number)
        if (self.source.context != child.context or not child.exists
                or (self.child if req.kind == "NEST" else self.target).get() != str(req.number)):
            raise ValueError("La palette, la sélection ou la révision a changé.")
        compare(self.source, self.bank, child.members)
        self.pending = None
        if req.kind == "NEST":
            try:
                self.propose(nested(self.source, self.draft, child), len(self.draft))
            except ValueError as exc:
                self.say(str(exc), ERROR)
        else:
            self.prepare("RELINK", child)

    def external(self, message, verb):
        if verb in REPLACEMENTS:
            self.reset(True)
            self.say("Spectacle remplacé. Relire le catalogue.", GOLD)
            return
        if self.pending and self.pending.kind == "WRITE":
            return  # Le moteur vérifie la révision à l’écriture.
        if verb.startswith("page=") or verb == "PALCHANGE":
            revision = re.search(r"\brevision=([0-9]{1,20})\b", message)
            if revision and self.latest is not None and int(revision[1]) <= self.latest:
                return
            if revision:
                self.latest = int(revision[1])
            elif verb != "PALCHANGE":
                return
        elif not edited(message.split()):
            return
        if not self.source and not self.pending:
            return
        if self.pending and self.pending.kind == "OPEN" and not self.incoming and not self.pending.plan:
            return
        self.fail("Le spectacle a changé. Les propositions locales sont annulées.")

    def receive(self, message):
        head = message.split(" ", 3)
        if self.closed or len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        ok, verb = head[0] == "OK", head[1]
        token = head[2] if len(head) > 2 else ""
        own = verb == "PALETTEVIEW" or verb == "PRESETS" and token in self.owned
        if not self.connected():
            return own
        req = self.pending
        try:
            if verb in ("PALETTEVIEW", "PALCHANGE", "PRESETS"):
                if not req or token != f"#{req.tag}":
                    if ok and verb == "PALCHANGE":
                        self.external(message, verb)
                    return own
                expected = {"WRITE": ("PALCHANGE",), "OPEN": ("PRESETS", "PALETTEVIEW"),
                            "BANK": ("PRESETS",)}.get(req.kind, ("PALETTEVIEW",))
                if verb not in expected:
                    return own
                if len(message) > (32768 if verb == "PRESETS" else 8192) or time.monotonic() >= req.deadline:
                    raise ValueError("Réponse trop longue ou tardive.")
                if not ok:
                    reason = visible(head[3])[:112] if len(head) == 4 else "Commande refusée."
                    if req.kind == "WRITE" and "commande appliquée" not in reason:
                        self.pending = None
                        reason = "Refus du moteur. "+reason
                    raise ValueError(reason)
                if not message.isascii() or not message.isprintable() or len(head) != 4:
                    raise ValueError("Réponse illisible.")
                self.accept(req, verb, head[3].split(" "))
                self.controls()
            elif not ok and "commande appliquée" in message:
                self.fail("Commande appliquée mais sauvegarde automatique suspendue.")
            elif ok:
                self.external(message, verb)
        except ValueError as exc:
            self.fail(str(exc))
        return own

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        proc = self.desk.proc
        if proc is not None and proc.poll() is not None:
            proc = None
        if self.process is not proc:
            self.process = proc
            self.reset(True)
            if proc is not None:
                self.load(self.initial)
                self.initial = 0
        if not proc:
            self.say("Moteur déconnecté. Les propositions sont abandonnées. Vérifier toute édition en cours.", ERROR)
        elif self.pending and time.monotonic() >= self.pending.deadline:
            self.fail("Aucune réponse dans le délai prévu.")
        elif self.review and time.monotonic() >= self.review[1]:
            self.cancel()
        if not self.closed:
            self.timer = self.win.after(175, self.tick)

    def hidden(self, event):
        if event.widget == self.win:
            self.cancel()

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
        self.pending = self.review = self.process = self.bank = self.source = None
        self.incoming.clear()
        self.records.clear()
        self.draft = ()
        if getattr(self.desk, "palettes", None) is self:
            self.desk.palettes = None
        if destroy:
            self.win.destroy()
