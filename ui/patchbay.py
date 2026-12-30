"""Patch graphique. Les aperçus restent isolés du spectacle jusqu'à confirmation."""
from itertools import count
import tkinter as tk
from tkinter import font as tkfont, ttk
from typing import NamedTuple

if __package__:
    from . import profiles
    from .gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, watch_write
else:
    import profiles
    from gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, watch_write

CUSTOM = "Sur mesure"
REQUESTS = count(1)  # partagé entre fenêtres successives pour rejeter les anciens retours
CHANGES = {"PATCH", "PATCHSET", "REPATCH", "MOVESET", "PROFILESET", "LIBMODE", "FIXDELETE", "UNDO", "REDO", "LOAD",
           "RECOVER", "RESTORE", "RESUME", "STANDBY", "BATCH", "RUN"}


def number(text, title, maximum):
    text = text.strip()
    if not (text.isascii() and text.isdecimal() and len(text) <= 5
            and 1 <= int(text) <= maximum):
        raise ValueError(f"{title} doit être compris entre 1 et {maximum}.")
    return int(text)


class Fixture(NamedTuple):
    ident: int
    universe: int
    start: int
    token: str
    name: str = ""

    @property
    def end(self):
        return self.start + profiles.span(self.token) - 1

    @property
    def mode(self):
        return self.token if self.token in profiles.BUILTINS else CUSTOM

    def parts(self, moving):
        address = [str(self.ident), str(self.universe), str(self.start)]
        return address if moving else [*address, self.token]

    def channels(self):
        mapping = {}
        for name, offsets in profiles.parse(self.token).items():
            for i, offset in enumerate(offsets):
                mapping[self.start + offset - 1] = name + (" fin" if i else "")
        for slot in range(self.start, self.end + 1):
            yield slot, mapping.get(slot)  # le trou fait partie de l'empreinte


def library_name(raw):
    if __package__:
        from .sceneio import library_text
    else:
        from sceneio import library_text
    return library_text(raw)


def read_view(universe, items):
    """Refuser l'ensemble d'une vue tronquée ou incohérente."""
    fixtures = {}
    for item in items:
        raw_id, raw_start, token, *names = item.split("@")
        if len(names) > 1:
            raise ValueError("Nom de projecteur répété.")
        ident = number(raw_id, "ID", 65535)
        start = number(raw_start, "Adresse", 512)
        fixture = Fixture(ident, universe, start, token, library_name(names[0]) if names else "")
        if ident in fixtures or fixture.end > 512:
            raise ValueError("ID répété ou empreinte hors univers.")
        fixtures[ident] = fixture
    rows = sorted(fixtures.values(), key=lambda f: f.start)
    if any(a.end >= b.start for a, b in zip(rows, rows[1:])):
        raise ValueError("Chevauchement dans la réponse du moteur.")
    return rows


def additions(ident, universe, start, token, count, stride):
    size = profiles.span(token)
    if not 1 <= count <= 1024 or not 1 <= ident <= 65536 - count:
        raise ValueError("Vérifier le nombre et le dernier ID du lot.")
    if not 1 <= start <= 513 - size:
        raise ValueError(f"La première empreinte de {size} canaux dépasse l’adresse 512.")
    if not size <= stride <= 512:
        raise ValueError(f"Pas minimal de {size} canaux pour ce mode.")
    result = []
    for i in range(ident, ident + count):
        if start + size > 513:
            universe += 1
            start = 1
        if not 1 <= universe <= 32768:
            raise ValueError("Le lot dépasse les univers disponibles.")
        result.append(Fixture(i, universe, start, token))
        start += stride
    return result


def moves(rows, universe, start, swap=False):
    if swap:
        if len(rows) != 2:
            raise ValueError("Sélectionner exactement deux projecteurs à permuter.")
        a, b = rows
        result = [a._replace(start=b.start), b._replace(start=a.start)]
    else:
        if not rows:
            raise ValueError("Sélectionner les projecteurs à déplacer.")
        delta = start - rows[0].start
        result = [f._replace(universe=universe, start=f.start + delta) for f in rows]
    if result == rows:
        raise ValueError("Choisir une autre adresse de destination.")
    for f in result:
        if not 1 <= f.universe <= 32768 or f.start < 1 or f.end > 512:
            raise ValueError(f"L’empreinte de l’ID {f.ident} sort de l’univers.")
    return result


def patch_command(rows, moving):
    if not 1 <= len(rows) <= 1024:
        raise ValueError("Préparer de 1 à 1 024 projecteurs.")
    if len(rows) == 1:
        line = " ".join(["REPATCH" if moving else "PATCH", *rows[0].parts(moving)])
    else:
        verb = "MOVESET" if moving else "PATCHSET"
        line = verb + " " + " ".join(":".join(f.parts(moving)) for f in rows)
    if len(line.encode("utf-8")) > 60000:
        raise ValueError("Le lot dépasse 60 000 octets. Réduire le nombre de projecteurs.")
    return line


def slots(rows, universe):
    return {address: (f, name) for f in rows if f.universe == universe
            for address, name in f.channels()}


def conflicts(existing, changes, moving):
    """Vérifier le résultat final, en libérant d'abord toutes les adresses déplacées."""
    new_ids = {f.ident for f in changes}
    kept = [f for f in existing if not moving or f.ident not in new_ids]
    collisions = {}
    # Un lot peut couvrir 1 024 univers. Comparer les intervalles, sans créer
    # une table de toutes les adresses des univers qui ne sont pas affichés.
    rightmost = None
    for item in sorted(kept + changes, key=lambda f: (f.universe, f.start)):
        if rightmost is None or rightmost.universe != item.universe:
            rightmost = item
            continue
        if item.start <= rightmost.end:
            pair = tuple(sorted((rightmost.ident, item.ident)))
            for address in range(item.start, min(item.end, rightmost.end) + 1):
                collisions[item.universe, address] = pair
        if item.end > rightmost.end:
            rightmost = item
    return collisions


def description(token):
    mapping = profiles.parse(token)
    size = profiles.span(token)
    holes = size - sum(map(len, mapping.values()))
    virtual = "DIM" not in mapping and profiles.ADDITIVE.intersection(mapping)
    parts = ["1 canal" if size == 1 else f"{size} canaux"]
    if holes:
        parts.append(f"{holes} réservé" + ("s" if holes > 1 else ""))
    if virtual:
        parts.append("DIM virtuel")
    return "   ·   ".join(parts)


def text(parent, value="", color=INK, size=13, **kw):
    return tk.Label(parent, bg=parent["bg"], fg=color, text=value,
                    font=("Helvetica", size, "bold"), **kw)


def table(parent, columns, **kw):
    tree = ttk.Treeview(parent, show="headings", columns=[c[0] for c in columns], **kw)
    bar = ttk.Scrollbar(parent, command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    for key, title, width in columns:
        tree.heading(key, text=title)
        tree.column(key, width=width, minwidth=36, anchor="center")
    return tree



ACCENT, CAP, CHIP, DARK, SELECTED = "#ffdb19", "#36363f", "#44444e", "#27272e", "#565663"
COOL = "#80c4e8"
ALL = "Tous"
MIN_WIDTH, SIDE_WIDTH, MAP_WIDTH = 1000, 117, 546
# Outer padding twice, plus the two gutters beside the fixture sheet.
SHEET_WIDTH = MIN_WIDTH - 8 - 2*3 - SIDE_WIDTH - MAP_WIDTH
COPY_LABEL, SELECT_LABEL = "Copier pour ajout", "Sélectionner au pupitre"
COMPACT = ("id", "address", "mode", "span")
COLUMNS = (("id", "FID", 56), ("address", "Patch", 111), ("mode", "Mode DMX", 91),
           ("span", "Can.", 48), ("dim", "Dimmer", 80), ("bits", "16 bits", 67),
           ("holes", "Réservés", 83), ("attrs", "Attributs", 226), ("name", "Name", 138))


def location(f):
    start = f"{f.universe}.{f.start:03}"
    return f"{start}–{f.end:03}" if f.end > f.start else start


def row_values(f):
    layout = profiles.parse(f.token)
    dim = layout.get("DIM")
    virtual = profiles.ADDITIVE.intersection(layout)
    dimmer = f"{len(dim)*8} bits" if dim else "Virtuel" if virtual else "—"
    size = f.end-f.start+1
    holes = size-sum(map(len, layout.values()))
    ordered = sorted(layout, key=lambda k: layout[k][0])
    attrs = "  ".join(ordered)
    if len(attrs) > 27:
        attrs = "  ".join(ordered[:3])+f"  +{len(ordered)-3}"
    return (f.ident, location(f), f.mode, size, dimmer,
            sum(len(v) == 2 for v in layout.values()), holes, attrs, f.name)


def brief(token):
    return description(token).replace("   ·   ", " · ").replace("canaux", "can.").replace("réservés", "rés.")


def matches(f, query):
    """A numeric term matches a FID. U.AAA matches even fine and reserved slots."""
    for term in query.upper().split():
        if term.isdecimal():
            if term not in str(f.ident):
                return False
        elif "." in term:
            universe, slot = term.split(".", 1)
            if (not universe.isascii() or not universe.isdecimal() or len(universe) > 5
                    or int(universe) != f.universe or not slot.isascii() or not slot.isdecimal()
                    or len(slot) > 3 or not f.start <= int(slot) <= f.end):
                return False
        elif term in profiles.ATTRIBUTES:
            layout = profiles.parse(f.token)
            if term not in layout and not (term == "DIM" and profiles.ADDITIVE.intersection(layout)):
                return False
        elif term not in f.name.upper() and term not in f.mode.upper() and term not in description(f.token).upper():
            return False
    return True


def find_fixture(words, ident):
    """SCENEGET returns FIDs strictly after the cursor. Do not expose metadata."""
    if not 2 <= len(words) <= 66:
        raise ValueError
    def suffix(raw, key, limit):
        k, sep, value = raw.partition("=")
        if (k != key or not sep or not value.isascii() or not value.isdecimal()
                or len(value) > 20 or str(int(value)) != value or int(value) > limit):
            raise ValueError
        return int(value)
    following = suffix(words[0], "next", 65535)
    suffix(words[-1], "revision", 2**64-1)
    last = ident - 1
    result = None
    for record in words[1:-1]:
        spec, meta, pose = record.split("!")
        n, universe, start, token = spec.split(":")
        row = Fixture(number(n, "FID", 65535), number(universe, "Univers", 32768),
                      number(start, "Adresse", 512), token,
                      library_name(meta.split("~")[1]) if meta.startswith("L1~") else "")
        if (not meta or not pose or row.ident <= last or row.end > 512
                or (n, universe, start) != tuple(map(str, row[:3]))):
            raise ValueError
        last = row.ident
        if row.ident == ident:
            result = row
    if following and (len(words) == 2 or following != last or following == 65535):
        raise ValueError
    return result


def patch_styles(win):
    # Scope all changes to this window's controls. Other tools also use table().
    style = ttk.Style(win)
    style.configure("Patch.TButton", font=("Helvetica", -13, "bold"), padding=(6, 4), width=-2, anchor="center")
    style.configure("Header.Patch.TButton", padding=(5, 1))
    style.configure("Patch.TCombobox", padding=(4, 3))
    style.configure("Patch.TNotebook.Tab", font=("Helvetica", -13, "bold"))
    style.configure("Patch.Treeview", rowheight=24, font=("Helvetica", -13), background=FIELD,
                    fieldbackground=FIELD, foreground=INK)
    style.map("Patch.Treeview", background=[("selected", SELECTED)],
              foreground=[("selected", ACCENT)])
    style.configure("Patch.Treeview.Heading", font=("Helvetica", -12, "bold"),
                    padding=(1, 4), background=DARK, foreground=DIM)
    style.configure("Publish.Patch.TButton", background=ACCENT, foreground=BG)
    style.map("Publish.Patch.TButton", background=[("disabled", PANEL), ("pressed", INK),
                                                  ("active", "#ffe666"), ("!disabled", ACCENT)],
              foreground=[("disabled", "#85858f"), ("!disabled", BG)])


def fit_patch_fonts(win):
    # Tk can substitute a wider face or round the requested pixel size up.
    # Leave 21 px for both compact buttons' borders, padding and separator,
    # and two 18 px lines in the 44 px title bar. Keep the normal font
    # unless a control actually exceeds its available space.
    style = ttk.Style(win)
    face = tkfont.Font(win, font=style.lookup("Patch.TButton", "font"))
    available = SHEET_WIDTH + MAP_WIDTH - 32*16 - 21
    for size in (13, 12, 11):
        face.configure(size=-size)
        if (face.metrics("linespace") <= 18 and face.measure("Univers DMX")+18 <= SIDE_WIDTH
                and face.measure(COPY_LABEL)+face.measure(SELECT_LABEL) <= available):
            break
    if size < 13:
        for name in ("Patch.TButton", "Patch.TNotebook.Tab", "Patch.Treeview", "Patch.Treeview.Heading"):
            family, _, *options = win.tk.splitlist(style.lookup(name, "font"))
            style.configure(name, font=(family, -size+int(name.endswith(".Heading")), *options))


def edit_field(master, var, width):
    return tk.Entry(master, textvariable=var, font=("Helvetica", -15), width=width,
                    bg=FIELD, fg=INK, insertbackground=ACCENT, selectbackground=SELECTED,
                    selectforeground=ACCENT, highlightcolor=ACCENT, highlightbackground=CHIP,
                    highlightthickness=1, relief="flat", exportselection=False)


def button(master, label, command, **kw):
    return ttk.Button(master, text=label, command=command, style="Patch.TButton", **kw)


def patch_sheet(parent, columns, mode):
    # A full table can scroll without resizing the DMX map or pushing away controls.
    wrapper = tk.Frame(parent, bg=FIELD, width=286, height=160)
    wrapper.pack(fill="both", expand=True)
    wrapper.grid_propagate(False)
    wrapper.columnconfigure(0, weight=1)
    wrapper.rowconfigure(0, weight=1)
    tree = ttk.Treeview(wrapper, show="headings", columns=[k for k, _, _ in columns],
                        style="Patch.Treeview", selectmode=mode)
    vertical = ttk.Scrollbar(wrapper, command=tree.yview)
    horizontal = ttk.Scrollbar(wrapper, orient="horizontal", command=tree.xview)

    def scroll(start, end):
        horizontal.set(start, end)
        if float(start) <= 0 and float(end) >= 1:
            horizontal.grid_remove()
        else:
            horizontal.grid(row=1, column=0, sticky="ew")

    tree.configure(yscrollcommand=vertical.set, xscrollcommand=scroll)
    tree.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    style = ttk.Style(tree)
    heading = tkfont.Font(tree, font=style.lookup("Patch.Treeview.Heading", "font"))
    cell = tkfont.Font(tree, font=style.lookup("Patch.Treeview", "font"))
    # Reserve space for the longest FID, address range, mode and span. The
    # widest digit need not be the same for every font substituted by Tk.
    digit = max("0123456789", key=cell.measure)
    samples = {"id": (digit*5,), "address": (f"{digit*5}.{digit*3}–{digit*3}",),
               "mode": (*profiles.BUILTINS, CUSTOM), "span": (digit*3,)}
    # The sort arrow can move between fixture columns. The channel sheet
    # has no sorting and keeps its own column widths.
    arrows = (" ▲", " ▼") if columns is COLUMNS else ("",)
    for key, label, width in columns:
        title = max(heading.measure(label+suffix) for suffix in arrows)+8
        if columns is COLUMNS and key in samples:
            width = max(map(cell.measure, samples[key]))+6
        minimum = max(width, title)
        tree.heading(key, text=label)
        tree.column(key, width=minimum, minwidth=minimum,
                    anchor="w" if key == "attrs" else "center")
    if columns is COLUMNS:
        # Scrollbar plus the borders of the notebook and the tree.
        tree.compact_width = sum(tree.column(k, "minwidth") for k in COMPACT) + vertical.winfo_reqwidth()+8
    tree.tag_configure("even", background="#1f1f24")
    tree.tag_configure("odd", background=PANEL)
    return tree

class ModeEditor:
    """L'édition d'un mode porte uniquement sur la copie des prochains ajouts."""
    def __init__(self, patch, token, accept_text="Utiliser pour les ajouts"):
        self.patch = patch
        self.mapping = profiles.parse(token)
        self.win = tk.Toplevel(patch.win, bg=BG, padx=16, pady=14)
        self.win.title("GrandFA   /   Mode sur mesure")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        text(self.win, "MODE SUR MESURE", LIVE, 16).pack(anchor="w")
        text(self.win, "Positions dans l’empreinte à partir de 1. Laisser l’octet fin vide pour 8 bits.",
             DIM).pack(anchor="w", pady=6)
        box = tk.Frame(self.win)
        box.pack(fill="both", expand=True)
        self.tree = table(box, [("attr", "Attribut", 170), ("coarse", "Octet fort", 140),
                                ("fine", "Octet fin", 140)], height=10, selectmode="browse")
        self.tree.bind("<<TreeviewSelect>>", self.select)
        fields = tk.Frame(self.win, bg=BG)
        fields.pack(fill="x", pady=8)
        self.attribute = ttk.Combobox(fields, values=profiles.ATTRIBUTES, width=12, state="readonly")
        self.attribute.pack(side="left")
        self.attribute.current(0)
        self.coarse = ttk.Entry(fields, width=5)
        self.fine = ttk.Entry(fields, width=5)
        for title, field in (("Fort", self.coarse), ("Fin", self.fine)):
            text(fields, title).pack(side="left", padx=6)
            field.pack(side="left")
        ttk.Button(fields, text="Ajouter / remplacer", command=self.put).pack(side="right")
        self.hint = text(self.win, color=GOLD, wraplength=470, anchor="w")
        self.hint.pack(fill="x", pady=(2, 8))
        actions = tk.Frame(self.win, bg=BG)
        actions.pack(fill="x")
        ttk.Button(actions, text="Retirer la ligne", command=self.remove).pack(side="left")
        ttk.Button(actions, text=accept_text, command=self.accept).pack(side="right")
        ttk.Button(actions, text="Annuler", command=self.close).pack(side="right", padx=6)
        self.refresh()

    @staticmethod
    def token(mapping):
        return ",".join(k + "=" + "+".join(map(str, v)) for k, v in mapping.items())

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for attr, offsets in self.mapping.items():
            self.tree.insert("", "end", iid=attr, values=(attr, *offsets))
        self.hint.configure(text=description(self.token(self.mapping)) if self.mapping
                            else "Ajouter un attribut pour utiliser ce mode.")
        for field in (self.coarse, self.fine):
            field.delete(0, "end")
        used = {n for offsets in self.mapping.values() for n in offsets}
        self.coarse.insert(0, str(next(n for n in range(1, 513) if n not in used)))
        self.attribute.set(next((a for a in profiles.ATTRIBUTES if a not in self.mapping), "DIM"))
        self.original = self.values()

    def values(self):
        return self.attribute.get(), self.coarse.get(), self.fine.get()

    def select(self, _):
        selected = self.tree.selection()
        if selected:
            name = selected[0]
            self.attribute.set(name)
            for field in (self.coarse, self.fine):
                field.delete(0, "end")
            for field, value in zip((self.coarse, self.fine), self.mapping[name]):
                field.insert(0, value)
            self.original = self.values()

    def put(self):
        try:
            offsets = [number(self.coarse.get(), "Octet fort", 512)]
            if self.fine.get().strip():
                offsets.append(number(self.fine.get(), "Octet fin", 512))
            copy = {**self.mapping, self.attribute.get(): offsets}
            self.mapping = profiles.parse(self.token(copy))
            self.refresh()
        except ValueError as exc:
            self.hint.configure(text=str(exc))

    def remove(self):
        selected = self.tree.selection()
        if selected:
            del self.mapping[selected[0]]
            self.refresh()

    def accept(self):
        if self.values() != self.original:
            self.hint.configure(text="Valider la ligne avec « Ajouter / remplacer » avant de continuer.")
        elif self.mapping:
            self.patch.use_mode(self.token(self.mapping))
            self.close()

    def close(self):
        self.patch.editor = None
        self.win.destroy()


class Patchbay:
    def __init__(self, desk, *, universe=1):
        if type(universe) is not int or not 1 <= universe <= 32768:
            raise ValueError("Univers de départ incorrect")
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=4, pady=4)
        self.win.title("GrandFA   /   Patch des projecteurs")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        width = min(1360, self.win.winfo_screenwidth()-24)
        height = min(800, self.win.winfo_screenheight()-104)
        self.win.geometry(f"{max(width, MIN_WIDTH)}x{max(height, 608)}")
        self.win.minsize(MIN_WIDTH, 608)
        self.editor = self.bulk = self.profiles = self.timer = self.redraw = self.reload_task = None
        self.current = universe
        self.rows, self.occupied = [], {}
        self.ready = False
        self.view_tag = self.check_tag = None
        self.pending_lists = 0
        self.sending = None
        self.checked = False
        self.command = self.caption = ""
        self.overlay, self.errors = {}, set()
        self.chosen = self.changes = ()
        self.custom = "DIM=1"
        self.universe = tk.StringVar(self.win, str(universe))
        self.ident = tk.StringVar(self.win, "1")
        self.quantity = tk.StringVar(self.win, "1")
        self.stride = tk.StringVar(self.win)
        self.mode = tk.StringVar(self.win, "DIM")
        self.destination = tk.StringVar(self.win, str(universe))
        self.address = tk.StringVar(self.win, "1")
        self.build()
        for value in (self.universe, self.ident, self.quantity, self.stride,
                      self.mode, self.destination, self.address):
            watch_write(self.win, value, self.edited)
        self.refresh()

    def build(self):
        patch_styles(self.win)
        fit_patch_fonts(self.win)
        self.search = tk.StringVar(self.win)
        self.lookup = tk.StringVar(self.win)
        self.locating = self.lookup_timer = self.expected = None
        self.lookup_tag = None
        self.session = None
        self.visible = []
        self.known = ()
        self.filter_mode = ALL
        self.order, self.reverse = "address", False
        self.full, self.split, self.show_map, self.map_mode = False, "universes", True, False
        self.return_map = False
        self.modes = []
        self.map_source = None
        self.row_cache = {}
        self.identities, self.identity_request = {}, None
        self.header()
        self.controls()
        self.body = tk.Frame(self.win, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.body.columnconfigure(1, weight=1)
        self.body.rowconfigure(0, weight=1)
        self.body.bind("<Configure>", self.resize)

        self.sidebar = tk.Frame(self.body, bg=PANEL, width=SIDE_WIDTH)
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 3))
        self.sidebar.pack_propagate(False)
        self.by_universe = button(self.sidebar, "Univers DMX", lambda: self.divide("universes"))
        self.by_mode = button(self.sidebar, "Types DMX", lambda: self.divide("types"))
        for w in (self.by_universe, self.by_mode):
            w.pack(fill="x", pady=(0, 1))
        self.options = tk.Listbox(self.sidebar, width=10, bg=PANEL, fg=INK, selectbackground=SELECTED,
                                  selectforeground=ACCENT, selectmode="browse", exportselection=False,
                                  font=("Helvetica", -14, "bold"), relief="flat", activestyle="none",
                                  highlightbackground=DARK, highlightcolor=ACCENT, highlightthickness=1)
        self.options.bind("<<ListboxSelect>>", self.pick_split)
        scroll = ttk.Scrollbar(self.sidebar, command=self.options.yview)
        self.options.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.options.pack(fill="both", expand=True)

        center = tk.Frame(self.body, bg=PANEL)
        center.grid(row=0, column=1, sticky="nsew")
        self.tabs = ttk.Notebook(center, style="Patch.TNotebook")
        self.tabs.pack(fill="both", expand=True)
        current, planned = tk.Frame(self.tabs, bg=PANEL), tk.Frame(self.tabs, bg=PANEL)
        self.tabs.add(current, text="Patch actuel")
        self.tabs.add(planned, text="Aperçu", state="disabled")
        self.tree = patch_sheet(current, COLUMNS, "extended")
        self.tree.configure(displaycolumns=COMPACT)
        self.plan = patch_sheet(planned, COLUMNS, "browse")
        self.plan.configure(displaycolumns=COMPACT)
        for key, _, _ in COLUMNS:
            self.tree.heading(key, command=lambda k=key: self.sort(k))
        self.tree.bind("<<TreeviewSelect>>", self.selection)
        self.tree.bind("<Double-Button-1>", self.drill)
        self.tree.bind("<ButtonRelease-1>", self.mode_cell)
        self.tree.bind("<Delete>", lambda _: self.review(True))
        self.tree.bind("<Return>", self.edit_address)
        self.tree.bind("<F2>", self.edit_address)
        self.plan.bind("<<TreeviewSelect>>", self.inspect_plan)
        self.tabs.bind("<<NotebookTabChanged>>", self.inspect_plan)
        self.selected = text(center, "Sélection locale", ACCENT, -12, width=1, height=2, anchor="w", justify="left")
        self.selected.bind("<Configure>", lambda _: self.fit_info(self.selected))
        self.selected.pack(fill="x", padx=5, pady=2)
        row = tk.Frame(center, bg=BG)
        row.pack(fill="x")
        self.copy_button = button(row, COPY_LABEL, self.copy_mode)
        self.select_button = button(row, SELECT_LABEL, self.send_selection)
        # A wider substitute for Helvetica can make the action row request
        # more space than the entire sheet. Keep both labels at full size.
        pair = self.copy_button, self.select_button
        if sum(w.winfo_reqwidth() for w in pair)+1 > SHEET_WIDTH:
            for w in pair:
                w.configure(padding=(2, 4))
        self.sheet_width = max(self.tree.compact_width, sum(w.winfo_reqwidth() for w in pair)+1)
        self.copy_button.pack(side="left", fill="x", expand=True, padx=(0, 1))
        self.select_button.pack(side="left", fill="x", expand=True)
        actions = tk.Frame(center, bg=BG)
        actions.pack(fill="x", pady=(1,0))
        self.mode_button = button(actions, "Changer le mode…", self.review)
        self.delete_button = button(actions, "Delete · Supprimer…", lambda: self.review(True))
        self.mode_button.pack(side="left", fill="x", expand=True, padx=(0,1))
        self.delete_button.pack(side="left", fill="x", expand=True)
        self.map_panel()
        self.headings()
        self.divide(self.split)
        self.status()
        for mod in ("Control", "Command") if self.win.tk.call("tk", "windowingsystem") == "aqua" else ("Control",):
            self.tree.bind(f"<{mod}-a>", self.select_all)
            self.win.bind(f"<{mod}-f>", lambda _: self.focus(self.search_field))
            self.win.bind(f"<{mod}-g>", lambda _: self.focus(self.fid_field))
        self.win.bind("<F5>", lambda _: self.refresh())
        self.win.bind("<Escape>", self.escape)
        watch_write(self.win, self.search, self.filter_rows)
        watch_write(self.win, self.lookup, self.stop_lookup)

    def header(self):
        top = tk.Frame(self.win, bg=CAP, height=44)
        top.pack(fill="x", pady=(0, 2))
        top.pack_propagate(False)
        tile = tk.Canvas(top, bg=CAP, width=44, height=44, highlightthickness=0)
        tile.pack(side="left")
        for x in (8, 24):
            for y in (8, 24):
                tile.create_rectangle(x, y, x+12, y+12, fill=ACCENT if x == y else DARK, outline=BG)
        text(top, "Patch", INK, -19).pack(side="left", padx=(1, 12))
        self.actions = {}
        for key, command in (("close", self.close), ("reload", self.refresh), ("map", self.toggle_map),
                             ("split", self.toggle_split), ("columns", self.toggle_columns)):
            w = ttk.Button(top, style="Header.Patch.TButton", command=command, width=-8)
            w.pack(side="right", fill="y", padx=(1, 0))
            self.actions[key] = w
        self.summary = tk.Label(top, bg=CAP, fg=INK, anchor="w", justify="left",
                                font=ttk.Style(top).lookup("Patch.TButton", "font"))
        self.summary.pack(side="left", fill="y", padx=(0, 8))
        self.strip = tk.Canvas(top, width=1, height=36, bg=CAP, highlightthickness=0)
        self.strip.pack(fill="both", expand=True, padx=(6, 16))
        self.strip.bind("<Configure>", self.draw_strip)

        bar = tk.Frame(self.win, bg=PANEL, padx=6, pady=4)
        bar.pack(fill="x", pady=(0, 3))
        text(bar, "Univers", DIM, -13).pack(side="left", padx=(0, 4))
        self.picker = ttk.Combobox(bar, textvariable=self.universe, width=6, font=("Helvetica", -14),
                                   style="Patch.TCombobox")
        self.picker.pack(side="left", padx=(0, 4))
        self.picker.bind("<Return>", lambda _: self.open_universe())
        self.picker.bind("<<ComboboxSelected>>", lambda _: self.open_universe())
        for title, step in (("◀", -1), ("▶", 1), ("Afficher", 0)):
            button(bar, title, lambda d=step: self.open_universe(d)).pack(side="left", padx=(0, 1))
        text(bar, "Filtre", DIM, -13).pack(side="left", padx=(14, 4))
        self.search_field = edit_field(bar, self.search, 7)
        self.search_field.pack(side="left", expand=True, fill="x", ipady=5)
        self.search_field.bind("<Return>", self.focus_match)
        button(bar, "×", self.clear_filter, width=3).pack(side="left", padx=(2, 3))
        text(bar, "FID", ACCENT, -13).pack(side="left", padx=(10, 4))
        self.fid_field = edit_field(bar, self.lookup, 6)
        self.fid_field.pack(side="left", ipady=5)
        self.fid_field.bind("<Return>", self.find_id)
        button(bar, "Localiser", self.find_id).pack(side="left", padx=(3, 12))
        button(bar, "Lots…", self.open_bulk).pack(side="left")
        button(bar, "Modes par lot…", self.open_profiles).pack(side="left", padx=(2, 0))

    def controls(self):
        panel = tk.Frame(self.win, bg=BG)
        panel.pack(side="bottom", fill="x", pady=(3, 0))
        first = tk.Frame(panel, bg=PANEL, padx=7, pady=4)
        first.pack(fill="x")
        second = tk.Frame(panel, bg=PANEL, padx=7, pady=4)
        second.pack(fill="x", pady=(1, 0))

        def field(parent, label, var, width=5):
            text(parent, label, DIM, -13).pack(side="left", padx=(0, 4))
            w = edit_field(parent, var, width)
            w.pack(side="left", ipady=4, padx=(0, 12))
            return w

        field(first, "Premier FID", self.ident, 6)
        field(first, "Quantité", self.quantity)
        text(first, "Mode DMX", DIM, -13).pack(side="left", padx=(0, 5))
        ttk.Combobox(first, textvariable=self.mode, width=12, state="readonly",
                     style="Patch.TCombobox", font=("Helvetica", -14),
                     values=(*profiles.BUILTINS, CUSTOM)).pack(side="left", padx=(0, 3))
        button(first, "Personnaliser…", self.edit_mode).pack(side="left", padx=(0, 12))
        field(first, "Pas", self.stride, 4)
        self.mode_info = text(first, "1 canal", LIVE, -12, width=1, anchor="w", justify="left")
        self.info_font = tkfont.Font(first, font=self.mode_info["font"])
        self.compact_font = tkfont.Font(first, font=ttk.Style(first).lookup("Patch.Treeview.Heading", "font"))
        self.mode_info.configure(height=1, borderwidth=0, pady=0)
        self.mode_info.bind("<Configure>", lambda _: self.fit_info(self.mode_info))
        self.mode_info.pack(fill="both", expand=True)
        field(second, "Univers cible", self.destination, 6)
        self.address_field = field(second, "Adresse", self.address)
        button(second, "Prochaine libre", self.find_free).pack(side="left")
        self.proposals = {}
        for title, key in (("Permuter deux", "swap"), ("Déplacer", "move"), ("Ajouter", "add")):
            w = button(second, title, lambda op=key: self.prepare(op))
            w.pack(side="right", ipadx=7, padx=(2, 0))
            self.proposals[key] = w
        text(second, "Aperçu", ACCENT, -13).pack(side="right", padx=9)
        footer = tk.Frame(panel, bg=BG)
        footer.pack(fill="x", pady=(3, 0))
        self.confirm = ttk.Button(footer, text="Confirmer le patch", command=self.commit,
                                  style="Publish.Patch.TButton", state="disabled")
        self.confirm.pack(side="right", ipadx=10, fill="y")
        self.cancel_button = button(footer, "Annuler l’aperçu", self.cancel_preview)
        self.cancel_button.pack(side="right", padx=3, ipadx=7, fill="y")
        self.hint = text(footer, color=DIM, size=-13, width=1, wraplength=590,
                         justify="left", anchor="w", height=2)
        self.hint.pack(fill="x", expand=True, padx=6, pady=3)

    def map_panel(self):
        frame = self.card = tk.Frame(self.body, bg=BG, height=250)
        frame.grid(row=0, column=2, sticky="nsew", padx=(3, 0))
        frame.pack_propagate(False)
        row = tk.Frame(frame, bg=DARK)
        row.pack(fill="x", pady=(0, 2))
        self.dmx_button = button(row, "Carte DMX", lambda: self.set_map_mode(False))
        self.dmx_button.pack(side="left")
        self.attr_button = button(row, "Attributs", lambda: self.set_map_mode(True))
        self.attr_button.pack(side="left", padx=1)
        self.map_title = tk.Label(row, bg=DARK, fg=INK, anchor="w", width=1,
                                  font=ttk.Style(frame).lookup("Patch.TButton", "font"))
        self.map_title.pack(fill="both", expand=True, padx=5)
        self.detail = text(frame, "", DIM, -12, anchor="w", width=1, height=2, justify="left")
        self.fit_map(MIN_WIDTH-8)
        self.detail.pack(side="bottom", fill="x", pady=(3, 0))
        self.legend = tk.Frame(frame, bg=PANEL)
        for label, color in (("□ Libre", DIM), ("■ Occupé", COOL), ("╱ Réservé", GOLD),
                             ("■ Sélection", ACCENT), ("■ Aperçu", LIVE), ("■ Conflit", ERROR)):
            text(self.legend, label, color, -12).pack(side="left", expand=True)
        self.canvas = tk.Canvas(frame, bg=BG, highlightthickness=0)
        self.canvas.bind("<Configure>", self.queue_draw)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Button-1>", self.pick)
        self.sheet_box = tk.Frame(frame, bg=FIELD)
        self.channels = patch_sheet(self.sheet_box, (
            ("number", "Décalage", 82), ("address", "Patch", 104),
            ("attr", "Attribut", 110), ("byte", "Octet", 82), ("bits", "Résolution", 92)), "browse")
        self.set_map_mode(False)

    def fit_map(self, width):
        available = width - (SIDE_WIDTH+3 if self.split else 0)
        normal = max(MAP_WIDTH, min(930, int(available*.505)))
        # At least 16 pixels for each of the 32 addresses on a row.
        card = max(32*16, min(normal, available-3-self.sheet_width))
        self.card.configure(width=card)
        self.detail.configure(wraplength=card-6)

    def resize(self, event):
        self.fit_map(event.width)
        self.hint.configure(wraplength=max(350, event.width-380))

    def status(self):
        values = {"columns": ("Colonnes\n" + ("Toutes" if self.full else "Compactes"), self.full),
                  "split": ("Vue divisée\n" + ("Oui" if self.split else "Non"), bool(self.split)),
                  "map": ("Carte DMX\n" + ("Oui" if self.show_map else "Non"), self.show_map),
                  "reload": ("Actualiser", False), "close": ("Fermer", False)}
        for key, (caption, on) in values.items():
            self.actions[key].configure(text=caption)
            self.actions[key].state(["selected" if on else "!selected"])

    def toggle_columns(self):
        self.full = not self.full
        total = sum(max(w, self.tree.column(key, "minwidth")) for key, _, w in COLUMNS)
        if self.full and self.show_map and self.tree.winfo_width() < total:
            self.toggle_map()
            self.return_map = True
        elif not self.full and self.return_map:
            self.toggle_map()
        for tree in (self.tree, self.plan):
            tree.configure(displaycolumns="#all" if self.full else COMPACT)
            for key, _, width in COLUMNS:
                minimum = tree.column(key, "minwidth")
                tree.column(key, width=max(width, minimum) if self.full else minimum,
                            stretch=(not self.full or key == "attrs"))
            tree.xview_moveto(0)
        self.status()

    def toggle_map(self):
        self.return_map = False
        self.show_map = not self.show_map
        if self.show_map:
            self.card.grid()
            self.queue_draw()
        else:
            self.card.grid_remove()
        self.status()

    def toggle_split(self):
        self.divide("" if self.split else "universes")

    def divide(self, kind):
        self.split = kind
        if self.body.winfo_width() > 1:
            self.fit_map(self.body.winfo_width())
        if kind:
            self.sidebar.grid()
        else:
            self.sidebar.grid_remove()
        if kind != "types" and self.filter_mode != ALL:
            self.filter_mode = ALL
            self.filter_rows()
        self.by_universe.state(["selected" if kind == "universes" else "!selected"])
        self.by_mode.state(["selected" if kind == "types" else "!selected"])
        self.fill_split()
        self.status()

    def fill_split(self):
        if not self.split:
            return
        self.options.delete(0, "end")
        if self.split == "types":
            counts = {}
            for f in self.rows:
                counts[f.mode] = counts.get(f.mode, 0)+1
            self.modes = [ALL, *sorted(counts)]
            if self.filter_mode not in self.modes:
                self.filter_mode = ALL
            for mode in self.modes:
                self.options.insert("end", " "+mode)
            pos = self.modes.index(self.filter_mode)
        else:
            self.universes = sorted(set(self.known) | {self.current})
            for u in self.universes:
                self.options.insert("end", f" U {u}")
            pos = self.universes.index(self.current)
        self.options.selection_set(pos)
        self.options.activate(pos)
        self.options.see(pos)

    def pick_split(self, _=None):
        selected = self.options.curselection()
        if not self.split or not selected:
            return
        if self.sending:
            self.fill_split()
            return
        i = selected[0]
        if self.split == "types":
            self.filter_mode = self.modes[i]
            self.filter_rows()
        elif self.universes[i] != self.current:
            self.universe.set(self.universes[i])
            self.open_universe()

    def clear_filter(self):
        self.filter_mode = ALL
        self.fill_split()
        self.search.set("")

    def filter_rows(self, *_):
        self.stop_lookup()
        self.cancel_preview()
        self.render_rows()

    def headings(self):
        for key, label, _ in COLUMNS:
            suffix = (" ▼" if self.reverse else " ▲") if key == self.order else ""
            self.tree.heading(key, text=label+suffix)

    def sort(self, key):
        if key != self.order:
            self.reverse = False
            self.order = key
        else:
            self.reverse = not self.reverse
        self.headings()
        self.filter_rows()

    def render_rows(self):
        previous = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        query = self.search.get().strip()
        self.visible = [f for f in self.rows if (self.filter_mode == ALL or f.mode == self.filter_mode)
                        and len(query) <= 128 and matches(f, query)]
        column = [key for key, _, _ in COLUMNS].index(self.order)
        def by(f):
            primary = f.start if self.order == "address" else self.row_cache[f.ident][column]
            return primary, f.start
        self.visible.sort(key=by, reverse=self.reverse)
        for i, f in enumerate(self.visible):
            self.tree.insert("", "end", iid=str(f.ident), values=self.row_cache[f.ident],
                             tags=("odd" if i%2 else "even",))
            if f in self.identities:
                self.tree.set(str(f.ident),"mode",self.identities[f][1])
        retained = [str(f.ident) for f in self.visible if str(f.ident) in previous]
        if retained:
            self.tree.selection_set(retained)
            self.tree.focus(retained[0])
            self.tree.see(retained[0])
        self.tabs.tab(0, text=f"Patch actuel  {len(self.visible)}/{len(self.rows)}")
        self.selection()
        if query and len(query) > 128:
            self.say("Filtre limité à 128 caractères.", GOLD)
        elif not self.visible and self.ready and self.rows:
            self.say("Aucun résultat sur cet univers. × efface les filtres.", GOLD)
        elif query or self.filter_mode != ALL:
            self.say(f"{len(self.visible)} lignes visibles. La carte garde toutes les empreintes de l’univers.")
        elif self.ready:
            self.say("Filtre par FID, mode, attribut ou adresse U.CCC. Entrée dans FID pour localiser.")

    @staticmethod
    def focus(field):
        field.focus_set()
        field.selection_range(0, "end")
        return "break"

    def focus_match(self, _=None):
        if self.visible and self.available():
            self.reveal(self.visible[0])
        return "break"

    def edit_address(self, _=None):
        rows = self.selection_rows()
        if not self.available() or len(rows) != 1:
            self.say("Sélectionner un seul FID sur une vue à jour pour reprendre son adresse.", GOLD)
            return "break"
        f = rows[0]
        self.destination.set(f.universe)
        self.address.set(f.start)
        self.say(f"FID {f.ident} · Ajuster la destination, puis cliquer sur Déplacer pour voir l’aperçu.")
        return self.focus(self.address_field)

    def drill(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        if self.tree.identify_column(event.x) == "#2":
            return self.edit_address()
        if self.tree.identify_column(event.x) == "#3":
            return self.review()
        if not self.show_map:
            self.toggle_map()
        self.set_map_mode(True)
        return "break"

    def set_map_mode(self, attributes):
        self.map_mode = attributes
        self.dmx_button.state(["!selected" if attributes else "selected"])
        self.attr_button.state(["selected" if attributes else "!selected"])
        if attributes:
            self.canvas.pack_forget()
            self.legend.pack_forget()
            self.sheet_box.pack(fill="both", expand=True)
        else:
            self.sheet_box.pack_forget()
            self.legend.pack(side="bottom", fill="x")
            self.canvas.pack(fill="both", expand=True)
            self.detail.configure(text="Une case libre fixe la destination. Une case occupée sélectionne le FID.")
        self.inspect_plan()

    def fit_info(self, label, value=None):
        # Keep both the number of reserved slots and the virtual dimmer
        # visible. Restore the normal spacing when the row widens again.
        if value is not None:
            label.full_text = value
        message = getattr(label, "full_text", label["text"])
        width = label.winfo_width()-6
        face = self.info_font
        if width > 0 and max(map(face.measure, message.split("\n"))) > width:
            face = self.compact_font
            first, newline, detail = message.rpartition("\n")
            detail = detail.replace(" · ", " ").replace("réservé", "rés.")
            if label is self.mode_info and face.measure(detail) > width:
                detail = detail.replace(" DIM virtuel", "\nDIM virtuel")
            message = first+newline+detail
        label.configure(text=message, font=face)

    def inspect_plan(self, _=None):
        planned = bool(self.command and self.tabs.index("current") == 1)
        chosen = self.plan.selection() if planned else self.tree.selection()
        fixture = None
        if len(chosen) == 1:
            items = self.changes if planned else self.rows
            fixture = next((f for f in items if str(f.ident) == chosen[0]), None)
        elif planned and self.changes and not chosen:
            fixture = self.changes[0]
        prefix = "Aperçu  " if planned else ""
        if fixture:
            mode = fixture.mode
            label = fixture.name
            if not planned:
                info = self.identities.get(fixture)
                if info:
                    label, mode = info
            detail = "   ·   " + label if label else ""
            caption = f"{prefix}FID {fixture.ident}  ·  {location(fixture)}{detail}\n{mode} · {brief(fixture.token)}"
        else:
            caption = f"{len(chosen)} FID sélectionnés" if chosen else "Sélection locale"
        self.fit_info(self.selected, caption)
        if not self.map_mode:
            used = len(self.occupied)
            label = f"{used}/512 canaux occupés" if self.ready else "En attente"
            self.map_title.configure(text=f"Univers {self.current} · {label}")
            return
        title = (f"{prefix}FID {fixture.ident}  ·  {location(fixture)}"
                 if fixture else "Choisir un seul FID")
        self.map_title.configure(text=title)
        self.detail.configure(text=description(fixture.token) if fixture else "Choisir une ligne pour lire ses canaux.")
        if self.map_source == fixture:
            return
        self.map_source = fixture
        self.channels.delete(*self.channels.get_children())
        if not fixture:
            return
        parsed = profiles.parse(fixture.token)
        for n, (slot, name) in enumerate(fixture.channels(), 1):
            attr = name.split()[0] if name else "Réservé"
            part = ("Fin" if name.endswith(" fin") else "Fort" if len(parsed[attr]) == 2 else "Simple") if name else "—"
            bits = f"{8*len(parsed[attr])} bits" if name else "—"
            self.channels.insert("", "end", values=(n, f"{fixture.universe}.{slot:03}", attr, part, bits),
                                 tags=("even" if n%2 else "odd",))

    def escape(self, _=None):
        if self.command:
            self.cancel_preview()
        elif self.locating or self.expected:
            self.stop_lookup()
            self.say("Recherche de FID annulée.")
        elif self.search.get() or self.filter_mode != ALL:
            self.clear_filter()
        else:
            self.tree.focus_set()
        return "break"

    def stop_lookup(self, *_):
        if self.lookup_timer:
            self.win.after_cancel(self.lookup_timer)
        self.lookup_timer = self.lookup_tag = self.locating = self.expected = None

    def lookup_expired(self):
        self.lookup_timer = None
        self.stop_lookup()
        self.say("FID sans réponse. Réessayer après actualisation.", ERROR)

    def reveal(self, fixture):
        self.cancel_preview()
        if fixture not in self.visible:
            self.clear_filter()
        iid = str(fixture.ident)
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self.tree.see(iid)
        self.tree.focus_set()
        self.selection()
        self.say(f"FID {iid}   ·   {location(fixture)}   ·   {fixture.mode}   ·   Sélection locale", ACCENT)

    def find_id(self, _=None):
        if not self.available():
            return "break"
        try:
            ident = number(self.lookup.get(), "Le FID", 65535)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return "break"
        if self.locating == ident:
            return "break"
        self.stop_lookup()
        self.cancel_preview()
        for f in self.rows:
            if f.ident == ident:
                self.reveal(f)
                return "break"
        # Same number series as the patch planner. Other SCENEGET clients
        # reserve their own ranges before messages reach Patchbay.receive.
        if __package__:
            from .patch_bulk import TAGS
        else:
            from patch_bulk import TAGS
        self.locating = ident
        self.lookup_tag = next(TAGS)
        self.lookup_timer = self.win.after(5000, self.lookup_expired)
        self.say(f"Recherche du FID {ident}…")
        try:
            self.desk.dispatch(f"SCENEGET {self.lookup_tag} {ident-1}")
        except (ValueError, OSError):
            self.stop_lookup()
            self.say("Recherche du FID indisponible.", ERROR)
        return "break"

    def located(self, msg):
        words = msg.split(" ")
        if not self.lookup_tag or words[2:3] != [f"#{self.lookup_tag}"]:
            return False
        ident = self.locating
        self.stop_lookup()
        if not self.available():
            return True
        try:
            if not msg.startswith("OK ") or len(msg) > 65536 or not msg.isascii() or not msg.isprintable():
                raise ValueError
            f = find_fixture(words[3:], ident)
        except ValueError:
            self.say("Lecture de FID refusée ou incohérente. Actualiser avant de réessayer.", ERROR)
            return True
        if f is None:
            self.say(f"FID {ident} absent du patch.", GOLD)
            return True
        self.current = f.universe
        self.universe.set(f.universe)
        self.destination.set(f.universe)
        self.refresh(expected=f)
        return True

    def connected(self):
        return (self.session is not None and self.desk.proc is self.session
                and self.session.poll() is None and not self.desk.closing)

    def say(self, message, color=DIM):
        self.hint.configure(text=message, fg=color)

    def selection(self, _=None):
        chosen = self.tree.selection()
        if chosen != self.chosen:
            self.chosen = chosen
            if self.locating:
                self.stop_lookup()
            if self.command and chosen != self.preview_selection:
                self.cancel_preview()
            self.queue_draw()
        self.selection_buttons()
        self.inspect_plan()
        if len(chosen)==1 and self.ready and not self.command:
            row = next((f for f in self.rows if str(f.ident)==chosen[0]), None)
            if row and row not in self.identities and (row.name or row.mode == CUSTOM):
                self.read_identity(row)

    def read_identity(self, row):
        # PATCHVIEW is intentionally compact. Verify the complete SCENEGET
        # row before replacing the generic "Sur mesure" caption on selection.
        if not self.connected() or not hasattr(self.desk,"poll_display"):
            return
        if self.identity_request and self.identity_request[1] == row:
            return
        if __package__:
            from .patch_bulk import TAGS
        else:
            from patch_bulk import TAGS
        tag = next(TAGS)
        self.identity_request = tag, row, self.session
        if not self.desk.poll_display(f"SCENEGET {tag} {row.ident-1}"):
            self.identity_request = None

    def identity_received(self, msg):
        tag, row, process = self.identity_request
        if not msg.startswith((f"OK SCENEGET #{tag} ", f"ERR SCENEGET #{tag} ")):
            return False
        self.identity_request = None
        if (not self.ready or not self.connected() or process is not self.session
                or self.tree.selection() != (str(row.ident),) or row not in self.rows
                or not msg.startswith("OK ") or len(msg)>65536 or not msg.isascii() or not msg.isprintable()):
            return True
        if __package__:
            from . import sceneio
        else:
            import sceneio
        try:
            parts = msg.split(" ")[3:]
            if find_fixture(parts,row.ident) != row:
                return True
            entry = parts[1]
            raw = entry.split("!")[1]
            if raw.startswith("L1~"):
                name, maker, model, mode = sceneio.library_fields(raw)
                label = " · ".join(v for v in (name,maker,model) if v)
            else:
                data = sceneio.decode_entry(entry)
                label, mode = data.name, data.mode
            if not mode:
                return True
            self.identities[row] = label, mode
            if self.hint.cget("text") == f"FID {row.ident}   ·   {location(row)}   ·   {row.mode}   ·   Sélection locale":
                self.say(f"FID {row.ident}   ·   {location(row)}   ·   {mode}   ·   Sélection locale", ACCENT)
            self.tree.set(str(row.ident),"mode",mode)
            self.inspect_plan()
        except (ValueError, KeyError, IndexError, OverflowError):
            pass
        return True

    def selection_buttons(self):
        free = self.ready and self.connected() and not self.sending
        enabled = free and not self.command
        self.cancel_button.state(["!disabled" if self.command else "disabled"])
        for key, minimum in (("add", 0), ("move", 1), ("swap", 2)):
            active = free and len(self.chosen) >= minimum and (key != "swap" or len(self.chosen) == 2)
            self.proposals[key].state(["!disabled" if active else "disabled"])
        for control in (self.copy_button, self.mode_button, self.delete_button):
            control.state(["!disabled" if enabled and len(self.chosen) == 1 else "disabled"])
        self.select_button.state(["!disabled" if enabled and self.chosen else "disabled"])

    def selection_rows(self):
        ids = set(self.tree.selection())
        return [f for f in self.rows if str(f.ident) in ids]

    def mode_cell(self, event):
        if (self.tree.identify_region(event.x, event.y) == "cell"
                and self.tree.identify_column(event.x) == "#3"
                and self.tree.selection() == (self.tree.identify_row(event.y),)
                and not getattr(event, "state", 0) & 13):
            return self.review()

    def review(self, delete=False):
        if self.command or not self.available():
            return "break"
        rows = self.selection_rows()
        if len(rows) == 1 and (str(rows[0].ident),) == self.chosen:
            self.desk.open_fixture_review(rows[0], delete=delete)
        else:
            self.say("Sélectionne une seule fixture.", GOLD)
        return "break"

    def open_bulk(self):
        if self.bulk is not None:
            self.bulk.win.deiconify()
            self.bulk.win.lift()
            return
        if self.sending or self.desk.closing:
            return
        if __package__:
            from .patch_bulk import PatchBulk
        else:
            from patch_bulk import PatchBulk
        self.stop_lookup()
        self.cancel_preview()
        self.bulk = PatchBulk(self)

    def open_profiles(self):
        if self.profiles is not None:
            self.profiles.win.deiconify()
            self.profiles.win.lift()
            return
        if self.sending or self.desk.closing:
            return
        if __package__:
            from .patch_profiles import PatchProfiles
        else:
            from patch_profiles import PatchProfiles
        self.stop_lookup()
        self.cancel_preview()
        self.profiles = PatchProfiles(self)

    def select_all(self, _):
        self.tree.selection_set(self.tree.get_children())
        return "break"

    def token(self):
        return self.custom if self.mode.get() == CUSTOM else self.mode.get()

    def use_mode(self, token):
        if token in profiles.BUILTINS:
            self.mode.set(token)
        else:
            self.custom = token
            self.mode.set(CUSTOM)

    def edit_mode(self):
        if self.editor is None:
            self.editor = ModeEditor(self, self.token())
        else:
            self.editor.win.lift()

    def copy_mode(self):
        if self.command:
            return
        rows = self.selection_rows()
        if len(rows) != 1:
            self.say("Sélectionner un seul appareil pour reprendre son mode.", GOLD)
            return
        self.use_mode(rows[0].token)
        self.say(f"Mode de l’ID {rows[0].ident} repris pour les prochains ajouts.", LIVE)

    def edited(self, *_):
        self.stop_lookup()
        self.cancel_preview()
        self.fit_info(self.mode_info, brief(self.token()))

    def find_free(self):
        if not self.available():
            return
        try:
            start = number(self.address.get(), "L’adresse", 512)
            size = profiles.span(self.token())
            for i in range(512):
                a = 1 + (start - 1 + i) % 512
                if a + size <= 513 and all(n not in self.occupied for n in range(a, a + size)):
                    self.destination.set(self.current)
                    self.address.set(a)
                    self.say(f"Emplacement libre pour un appareil à {self.current}.{a:03}.", LIVE)
                    return
            self.say("Aucune plage libre pour ce mode dans l’univers affiché.", GOLD)
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def queue_draw(self, _=None):
        if self.redraw is None:
            self.redraw = self.win.after_idle(self.draw)

    def metrics(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        return (640 if w <= 1 else w) / 32, (340 if h <= 1 else h) / 16

    def draw_strip(self, _=None):
        """A full-universe overview stays visible when the larger DMX grid is closed."""
        strip = self.strip
        strip.delete("all")
        w, h = strip.winfo_width(), strip.winfo_height()
        if not self.ready or w < 115:
            return
        strip.create_rectangle(0, 7, w, h-12, fill=DARK, outline="")
        step = w/512
        chosen = set(self.chosen)
        first, last = 1, None
        for i in range(1, 514):
            current = self.occupied.get(i)
            color = (ERROR if i in self.errors else LIVE if i in self.overlay else
                     None if not current else ACCENT if str(current[0].ident) in chosen else COOL)
            if last != color:
                if last:
                    x = (first-1)*step
                    strip.create_rectangle(x, 8, max(x+1, (i-1)*step), h-13, fill=last, outline="")
                last, first = color, i
        stride = 64 if w >= 390 else 128 if w >= 220 else 512
        for n in range(0, 513, stride):
            x = max(1, min(n*step, w-1))
            strip.create_line(x, h-16, x, h-12, fill=INK)
            strip.create_text(x, h-6, text=n or 1, fill=INK, font=("Helvetica", -10, "bold"),
                              anchor="w" if not n else "e" if n == 512 else "center")

    def draw(self):
        self.redraw = None
        self.draw_strip()
        canvas = self.canvas
        canvas.delete("all")
        width, height = self.metrics()
        selected = set(self.chosen)
        point = max(8, min(14, int(height*.62)))
        self.map_font = tkfont.Font(canvas, family="Helvetica", size=-point, weight="bold")
        while point > 8 and self.map_font.measure("888") > int(width)-2:
            point -= 1
            self.map_font.configure(size=-point)
        for a in range(1, 513):
            row, col = divmod(a - 1, 32)
            x, y = col * width, row * height
            tags = ["channel", f"slot{a}"]
            fill, ink, edge = FIELD, DIM, BG
            current = self.occupied.get(a)
            if current:
                f, name = current
                fill, ink = ("#204b64" if f.ident % 2 else "#285464"), INK
                tags.append("occupied")
                if name is None:
                    fill, ink = "#503d23", GOLD
                    tags.append("hole")
                if str(f.ident) in selected:
                    fill, ink, edge = "#51492a", ACCENT, ACCENT
                    tags.append("selected")
            if a in self.overlay:
                fill, ink = "#14503f", LIVE
                tags.append("proposal")
            if a in self.errors:
                fill, ink = "#69333a", ERROR
                tags.append("conflict")
            canvas.create_rectangle(x, y, x + width, y + height, fill=fill, outline=edge, tags=tags)
            hit = self.overlay.get(a, current)
            if hit:
                if hit[1] is None:
                    canvas.create_line(x + 1, y + height - 2, x + width - 1, y + 2, fill="#886237")
                if a == hit[0].start:
                    canvas.create_line(x + 1, y + 2, x + width - 1, y + 2, fill=ink, width=2)
            canvas.create_text(x + width/2, y + height/2 + 1, text=a, fill=ink,
                               font=self.map_font, tags=("address",))

    def channel(self, event):
        w, h = self.metrics()
        if 0 <= event.x < 32 * w and 0 <= event.y < 16 * h:
            return int(event.y / h) * 32 + int(event.x / w) + 1

    def hover(self, event):
        if a := self.channel(event):
            parts = [f"{self.current}.{a:03}"]
            for layer, prefix in ((self.occupied, ""), (self.overlay, "Aperçu  ")):
                if a in layer:
                    f, name = layer[a]
                    parts.append(f"{prefix}ID {f.ident}  {f.mode}  {name or 'réservé'}")
            if len(parts) == 1:
                parts.append("Libre" if self.ready else "Lecture en attente")
            self.detail.configure(text="   ·   ".join(parts))

    def pick(self, event):
        a = self.channel(event)
        if not a or not self.available():
            return
        self.stop_lookup()
        self.cancel_preview()
        if a in self.occupied:
            iid = str(self.occupied[a][0].ident)
            if not self.tree.exists(iid):
                self.clear_filter()
            self.tree.focus(iid)
            if event.state & 0x0d:
                self.tree.selection_toggle(iid)
            else:
                self.tree.selection_set(iid)
            self.tree.see(iid)
            self.selection()
        else:
            self.destination.set(self.current)
            self.address.set(a)
            self.say(f"Destination proposée à {self.current}.{a:03}. Préparer l’ajout ou le déplacement.")

    def disconnected(self):
        self.ready = False
        self.view_tag = self.sending = None
        self.pending_lists = 0
        self.stop_lookup()
        self.stop_timer()
        self.cancel_preview()
        self.selection_buttons()
        self.inspect_plan()
        self.summary.configure(text="Patch à relire")
        self.say("Connexion perdue ou remplacée. Actualiser le patch.", ERROR)
        self.queue_draw()

    def available(self):
        if self.desk.closing:
            return False
        if not self.connected():
            self.disconnected()
            return False
        if self.sending:
            self.say("Attendre la réponse du moteur.", GOLD)
            return False
        if not self.ready:
            self.say("Actualiser le patch avant cette opération.", GOLD)
            return False
        if self.universe.get().strip() != str(self.current):
            self.say("Afficher l’univers saisi avant de continuer.", GOLD)
            return False
        return True

    def cancel(self):
        """Rappel d’espace. Retirer les propositions et laisser les accusés arriver."""
        self.stop_lookup()
        self.cancel_preview()
        for view in (self.bulk, self.profiles):
            if view is not None:
                view.passive()

    def cancel_preview(self):
        if not self.command:
            return
        self.stop_timer()
        self.check_tag = None
        self.checked = False
        self.command = ""
        self.selection_buttons()
        self.overlay, self.errors = {}, set()
        self.confirm.state(["disabled"])
        self.tabs.select(0)
        self.tabs.tab(1, state="disabled", text="Aperçu")
        self.changes = ()
        self.plan.delete(*self.plan.get_children())
        self.inspect_plan()
        self.queue_draw()
        self.say("Aperçu annulé. Le patch reste inchangé.")

    @staticmethod
    def addresses(f):
        return f"{f.start:03} – {f.end:03}" if f.start != f.end else f"{f.start:03}"

    def prepare(self, action):
        if not self.available():
            return
        self.stop_lookup()
        self.cancel_preview()
        moving = action != "add"
        try:
            if action == "swap":
                changes = moves(self.selection_rows(), None, None, swap=True)
            else:
                dest = number(self.destination.get(), "L’univers cible", 32768)
                start = number(self.address.get(), "L’adresse", 512)
                if moving:
                    changes = moves(self.selection_rows(), dest, start)
                else:
                    ident = number(self.ident.get(), "L’ID", 65535)
                    amount = number(self.quantity.get(), "Le nombre", 1024)
                    token = self.token()
                    stride = (number(self.stride.get(), "Le pas", 512) if self.stride.get().strip()
                              else profiles.span(token))
                    changes = additions(ident, dest, start, token, amount, stride)
            self.command = patch_command(changes, moving)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return

        self.changes = changes
        self.preview_selection = self.tree.selection()
        self.selection_buttons()
        self.overlay = slots(changes, self.current)
        clashes = conflicts(self.rows, changes, moving)
        self.errors = {a for u, a in clashes if u == self.current}
        self.queue_draw()
        for i, f in enumerate(changes):
            self.plan.insert("", "end", iid=str(f.ident), values=row_values(f),
                             tags=("odd" if i%2 else "even",))
        self.tabs.tab(1, state="normal", text=f"Aperçu  {len(changes)}")
        self.tabs.select(1)
        self.plan.selection_set(str(changes[0].ident))
        self.inspect_plan()
        first, last = min(changes, key=lambda f: (f.universe, f.start)), max(
            changes, key=lambda f: (f.universe, f.end))
        label = {"add": "Ajout", "move": "Déplacement", "swap": "Permutation"}[action]
        self.caption = (f"{label}   ·   {len(changes)} ID   ·   "
                        f"{first.universe}.{first.start:03} → {last.universe}.{last.end:03}")
        if not moving:
            duplicate = {f.ident for f in self.rows}.intersection(f.ident for f in changes)
            if duplicate:
                self.say(f"L’ID {min(duplicate)} est déjà utilisé.", ERROR)
                return
        if clashes:
            (u, a), (one, two) = next(iter(clashes.items()))
            self.say(f"Conflit à {u}.{a:03} entre les ID {one} et {two}.", ERROR)
            return
        self.check_tag = next(REQUESTS)
        self.say(self.caption + "   ·   Vérification du spectacle…", GOLD)
        self.wait()
        self.desk.dispatch(f"PATCHCHECK {self.check_tag} {self.command}")

    def commit(self):
        if not self.checked or not self.command or not self.available():
            return
        if self.tree.selection() != self.preview_selection:
            self.cancel_preview()
            return
        line = self.command
        self.cancel_preview()
        self.send(line)

    def send_selection(self):
        if self.command or not self.available():
            return
        chosen = self.selection_rows()
        if not chosen:
            self.say("Sélectionner des appareils dans le patch actuel.", GOLD)
            return
        self.cancel_preview()
        self.old_ids = self.desk.ids.get()
        self.send("SELECT " + " ".join(str(f.ident) for f in chosen))

    def send(self, line):
        self.stop_lookup()
        self.sending = line
        self.selection_buttons()
        self.say("Envoi au moteur…", GOLD)
        self.wait()
        self.desk.dispatch(line)

    def open_universe(self, step=0):
        if self.sending:
            return
        try:
            desired = str(self.current + step) if step else self.universe.get()
            universe = number(desired, "L’univers", 32768)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.current = universe
        self.universe.set(universe)
        self.destination.set(universe)
        self.refresh()

    def refresh(self, notice="", expected=None):
        if self.sending or self.desk.closing:
            return
        self.stop_lookup()
        if self.session is not self.desk.proc:
            self.pending_lists, self.known = 0, ()
            self.picker.configure(values=())
        self.session = self.desk.proc
        self.expected = expected
        if self.reload_task:
            self.win.after_cancel(self.reload_task)
            self.reload_task = None
        self.cancel_preview()
        self.ready = False
        self.rows, self.occupied = [], {}
        self.chosen, self.visible, self.row_cache = (), [], {}
        self.identities, self.identity_request = {}, None
        self.filter_mode = ALL
        self.fill_split()
        self.render_rows()
        self.queue_draw()
        self.summary.configure(text=f"Univers {self.current}   ·   Lecture…")
        self.detail.configure(text="Lecture du patch en cours…")
        self.notice = notice
        if not self.connected():
            self.say("Connexion indisponible. Actualiser après reconnexion.", ERROR)
            return
        self.say(notice or "Consultation du moteur…")
        self.view_tag = next(REQUESTS)
        self.pending_lists += 1
        self.wait()
        self.desk.dispatch("UNIVERSES")
        self.desk.dispatch(f"PATCHVIEW {self.current} {self.view_tag}")

    def display(self, items):
        try:
            self.rows = read_view(self.current, items)
        except ValueError:
            self.summary.configure(text="Patch indisponible")
            self.say("Réponse de patch incohérente. Actualiser pour réessayer.", ERROR)
            return
        self.occupied = slots(self.rows, self.current)
        self.ready = True
        self.row_cache = {f.ident: row_values(f) for f in self.rows}
        self.fill_split()
        self.render_rows()
        count = 512-len(self.occupied)
        free = "1 canal libre" if count == 1 else f"{count} canaux libres"
        self.summary.configure(text=f"Univers {self.current}  ·  {len(self.rows)} FID\n{free}")
        if not self.map_mode:
            self.detail.configure(text="Cliquer sur une adresse libre pour fixer la destination.")
        if self.notice:
            self.say(self.notice)
        if self.expected:
            fixture, self.expected = self.expected, None
            if fixture in self.rows:
                self.reveal(fixture)
            else:
                self.say("La position ou le mode du FID a changé. Vérifier le patch.", ERROR)
        self.queue_draw()

    def wait(self):
        self.stop_timer()
        self.timer = self.win.after(5000, self.expire)

    def stop_timer(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None

    def expire(self):
        self.timer = None
        if self.sending or self.view_tag:
            self.ready = False
            self.summary.configure(text="Patch à actualiser")
        self.view_tag = self.check_tag = self.sending = None
        self.pending_lists = 0
        self.stop_lookup()
        self.selection_buttons()
        self.say("Réponse absente. Actualiser le patch avant de réessayer.", ERROR)

    def changed(self, notice):
        # Une rafale de PATCH lue dans un même tour Tk exige une seule consultation.
        self.sending = self.view_tag = None
        self.stop_lookup()
        self.ready = False
        self.stop_timer()
        self.cancel_preview()
        if self.reload_task:
            self.win.after_cancel(self.reload_task)
        def reload_view():
            self.reload_task = None
            self.refresh(notice)
        self.reload_task = self.win.after_idle(reload_view)

    def receive(self, msg):
        if self.desk.closing:
            return False
        if self.identity_request and self.identity_received(msg):
            return True
        if msg.startswith(("OK SCENEGET #", "ERR SCENEGET #")) and self.located(msg):
            return True
        # Les deux lots utilisent la même série de numéros. Chacun doit voir
        # sa réponse, même si l’autre reconnaît aussi le préfixe réservé.
        handled = False
        for view in (self.bulk, self.profiles):
            if view is not None and view.receive(msg):
                handled = True
        if handled:
            return True
        words = msg.split()
        if len(words) < 2:
            return False
        status, verb = words[:2]
        if not self.connected():
            if self.ready or self.view_tag or self.check_tag or self.sending:
                self.disconnected()
            return False
        if status == "OK" and verb == "UNIVERSES" and self.pending_lists:
            self.pending_lists -= 1
            if not self.pending_lists:
                try:
                    values = {number(s, "L’univers", 32768) for s in words[2:]}
                    self.known = sorted(values | {self.current})
                except ValueError:
                    self.known = (self.current,)
                self.picker.configure(values=self.known)
                self.fill_split()
            return True
        if status == "OK" and verb == "PATCHVIEW" and self.view_tag:
            if words[2:4] != [str(self.current), f"#{self.view_tag}"]:
                return False
            self.stop_timer()
            self.view_tag = None
            self.pending_lists = 0
            self.display(words[4:])
            return True
        if status == "OK" and verb == "PATCHCHECK" and self.check_tag:
            if words[2:3] != [f"#{self.check_tag}"]:
                return False
            self.stop_timer()
            self.check_tag = None
            self.checked = words[3:] == ["READY"]
            if self.checked:
                self.confirm.state(["!disabled"])
                self.say(self.caption + "   ·   Vérifié. Confirmer pour appliquer.", LIVE)
            else:
                self.say(" ".join(words[4:]) or "Aperçu refusé par le moteur.", ERROR)
            return True
        if status == "OK" and verb == "SELECT" and msg == "OK " + (self.sending or ""):
            if self.desk.ids.get() == self.old_ids:
                self.desk.ids.delete(0, "end")
                self.desk.ids.insert(0, " ".join(words[2:]))
            self.sending = None
            self.stop_timer()
            self.selection_buttons()
            self.say("Sélection transmise au programmeur.", LIVE)
        if ((status == "OK" and verb in CHANGES)
                or msg.startswith("ERR commande appliquée") or (status == "ERR" and self.sending)):
            self.changed(msg[:160] if status == "ERR" else "Patch actualisé.")
        return False

    def close(self):
        self.stop_lookup()
        for view in (self.bulk, self.profiles):
            if view is not None:
                view.close()
        self.stop_timer()
        if self.redraw:
            self.win.after_cancel(self.redraw)
            self.redraw = None
        if self.reload_task:
            self.win.after_cancel(self.reload_task)
            self.reload_task = None
        self.desk.patchbay = None
        try:
            self.win.destroy()
        finally:
            # Release the named fonts on the Tk thread, even if retained by a view cycle.
            self.info_font = self.compact_font = None
