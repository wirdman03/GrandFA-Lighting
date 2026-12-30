"""Offline preview. Only validated fixture tuples reach the engine."""
import math
from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

if __package__:
    from . import fixture_library as lib
    from .exchange import NO_FOCUS, HeadBlock, PixelBlock, inspect_archive
    from .gridview import BG, FIELD, LIVE, GOLD, INK, DIM, watch_write
    from .profiles import parse, span
else:
    import fixture_library as lib
    from exchange import NO_FOCUS, HeadBlock, PixelBlock, inspect_archive
    from gridview import BG, FIELD, LIVE, GOLD, INK, DIM, watch_write
    from profiles import parse, span


def open_import(desk):
    chosen = filedialog.askopenfilename(parent=desk.root, title="Importer le patch",
                                        filetypes=[("Projecteurs et scènes", ("*.gdtf", "*.mvr"))])
    if not chosen:
        return
    path = Path(chosen)
    try:
        report = inspect_archive(path)
    except ValueError as err:
        messagebox.showerror("Lecture impossible", str(err), parent=desk.root)
        return
    return Preview(desk, path, report)


def _scrolled(parent, widget):
    bar = ttk.Scrollbar(parent, orient="vertical", command=widget.yview)
    widget.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    widget.pack(side="left", fill="both", expand=True)


def _interval(a, b):
    return str(a) if a == b else f"{a} – {b}"


def _number(entry, label, maximum):
    value = entry.get().strip()
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= maximum:
        raise ValueError(f"{label} attendu entre 1 et {maximum}.")
    return int(value)


class Ranges:
    """Consult a single mode. This view has no reference to Desk or its transport."""
    PAGE = 128

    def __init__(self, parent, item):
        self.item = item
        self.window = win = tk.Toplevel(parent)
        win.title("Plages DMX  /  " + item.mode)
        win.geometry(f"{min(1000, win.winfo_screenwidth() - 44)}x{min(640, win.winfo_screenheight() - 94)}")
        win.bind("<Escape>", lambda event: win.destroy())
        box = ttk.Frame(win, padding=14)
        box.pack(fill="both", expand=True)
        heading = [item.mode]
        if item.fixture:
            heading = [f"U{item.fixture.universe}.{item.fixture.address}", item.name, *heading]
        ttk.Label(box, text="  ·  ".join(heading), width=1).pack(fill="x")
        top = ttk.Frame(box)
        top.pack(fill="x", pady=(8, 4))
        ttk.Label(top, text="Canal").pack(side="left", padx=(0, 8))
        self.combo = ttk.Combobox(top, state="readonly", height=14, width=20, values=[
            (f"B{c.dmx_break}   " if item.multi else "") +
            f"{n}   {c.attribute} → {c.target}   ·   {c.bits} bits   ·   "
            f"offsets {','.join(map(str, c.offsets))}   ·   {c.geometry or 'sans géométrie'}"
            for n, c in enumerate(item.channels, 1)])
        self.combo.pack(side="left", fill="x", expand=True)
        self.combo.bind("<<ComboboxSelected>>", self.select_channel)
        self.combo.current(0)
        self.scale = ttk.Label(box, width=1)
        self.scale.pack(fill="x", pady=(0, 6))
        nav = ttk.Frame(box)
        nav.pack(fill="x", pady=(0, 8))
        ttk.Label(nav, text="Valeur DMX").pack(side="left")
        self.query = ttk.Entry(nav, width=12)
        self.query.pack(side="left", padx=6)
        self.query.bind("<Return>", self.find)
        ttk.Button(nav, text="Localiser", command=self.find).pack(side="left")
        self.next = ttk.Button(nav, text="Suivante", command=lambda: self.move(1))
        self.next.pack(side="right")
        self.previous = ttk.Button(nav, text="Précédente", command=lambda: self.move(-1))
        self.previous.pack(side="right")
        self.page = ttk.Label(nav, anchor="center")
        self.page.pack(side="left", fill="x", expand=True)
        foot = ttk.Frame(box)
        foot.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(foot, text="Fermer", command=win.destroy).pack(side="right")
        ttk.Label(foot, text="Lecture seule. Le moteur et l’export reçoivent le plan des octets.",
                  width=1).pack(side="left", fill="x", expand=True)
        lower = ttk.Frame(box)
        lower.pack(side="bottom", fill="x", pady=(6, 0))
        # A hidden Tk 8.6 Text on Aqua can keep scheduling idle layout on
        # replacement. The detail has at most five lines and no editable text.
        self.details = tk.Listbox(lower, height=5, width=1, exportselection=False,
                                  bg="#101013", fg="#f2f2f6", activestyle="none",
                                  font="TkDefaultFont", borderwidth=0)
        bar = ttk.Scrollbar(lower, orient="horizontal", command=self.details.xview)
        self.details.configure(xscrollcommand=bar.set)
        bar.pack(side="bottom", fill="x")
        self.details.pack(fill="x")
        table = ttk.Frame(box)
        table.pack(fill="both", expand=True)
        columns = (("dmx", "DMX inclus", 140), ("from", "DMXFrom", 110),
                   ("function", "Fonction", 166), ("label", "Plage", 156),
                   ("wheel", "Roue", 144), ("slot", "Position", 166))
        ttk.Style(win).configure("GDTF.Treeview", rowheight=29, font=("Helvetica", 13))
        self.tree = ttk.Treeview(table, columns=[k for k, _, _ in columns],
                                 show="headings", height=6, selectmode="browse", style="GDTF.Treeview")
        for key, label, width in columns:
            self.tree.heading(key, text=label, anchor="w")
            self.tree.column(key, width=width, minwidth=min(width, 100), anchor="w")
        bar = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(xscrollcommand=bar.set)
        bar.pack(side="bottom", fill="x")
        _scrolled(table, self.tree)
        self.tree.bind("<<TreeviewSelect>>", self.describe)
        self.select_channel()

    def select_channel(self, event=None):
        self.channel = ch = self.item.channels[self.combo.current()]
        self.query.delete(0, "end")
        basis = "Offsets de la géométrie avant répétition des cellules" if self.item.blocks else (
            "Offsets relatifs au début de l’appareil")
        if self.item.multi:
            basis = f"Offsets du break GDTF {ch.dmx_break}"
            if self.item.addresses:
                u, a = self.item.addresses[int(ch.dmx_break)-1]
                basis += f"   ·   Départ {u}.{a}"
        self.caption = f"DMX 0 – {ch.ranges[-1].last}   ·   {basis}."
        if ch.condition:
            self.caption = f"Saisir maître:DMX · {ch.condition.channel} sur {ch.condition.bits} bits · " + self.caption
        if ch.bits == 16:
            self.caption += " Poids fort en premier."
        self.show(0)

    def move(self, direction):
        index = self.start + direction * self.PAGE
        if 0 <= index < len(self.channel.ranges):
            self.show(index)

    def find(self, event=None):
        raw = self.query.get().strip()
        if self.channel.condition:
            pair = re.fullmatch(r"([0-9]{1,5}):([0-9]{1,5})", raw)
            if not pair:
                self.scale.configure(text=self.caption)
                return
            master, code = map(int, pair.groups())
        else:
            if not re.fullmatch(r"[0-9]{1,5}", raw):
                self.scale.configure(text=f"Saisir une valeur DMX entre 0 et {self.channel.ranges[-1].last}.")
                return
            master, code = None, int(raw)
        try:
            index = self.channel.locate_index(code, master)
        except ValueError as exc:
            self.scale.configure(text=str(exc))
            return
        self.show(index)

    def show(self, index):
        self.scale.configure(text=self.caption)
        self.tree.delete(*self.tree.get_children())
        rows = self.channel.ranges
        self.start = index // self.PAGE * self.PAGE
        end = min(len(rows), self.start + self.PAGE)
        for i in range(self.start, end):
            row = rows[i]
            slot = f"{row.slot} · {row.slot_name}" if row.slot else ""
            self.tree.insert("", "end", iid=str(i), values=(
                _interval(row.first, row.last), row.dmx_from, row.function, row.label, row.wheel, slot))
        self.page.configure(text=f"{self.start+1} – {end} / {len(rows)}")
        self.previous.configure(state="normal" if self.start else "disabled")
        self.next.configure(state="normal" if end < len(rows) else "disabled")
        self.tree.selection_set(str(index))
        self.tree.focus(str(index))
        self.tree.see(str(index))
        self.describe()

    def describe(self, event=None):
        selection = self.tree.selection()
        if not selection:
            return
        ch = self.channel
        row = ch.ranges[int(selection[0])]
        notes = [
            f"{ch.geometry or 'Géométrie non indiquée'} · {ch.attribute} → {ch.target} · "
            f"{ch.bits} bits · offsets {', '.join(map(str, ch.offsets))} · break {ch.dmx_break}",
            f"DMX {_interval(row.first, row.last)} inclus · départ {row.dmx_from} · "
            f"niveau {_interval(*ch.levels(row))} / 65535 avant conversion finale",
            f"Fonction {row.function} (départ {row.function_from}) · initiale {ch.initial}",
        ]
        if row.condition:
            notes[2] = row.condition.caption + " · " + notes[2]
        if row.label:
            notes.append("Plage " + row.label)
        if row.wheel:
            notes.append(f"Roue {row.wheel} · position {row.slot} · {row.slot_name}")
        self.details.delete(0, "end")
        self.details.insert("end", *notes)
        self.details.xview_moveto(0)


def _metric(value):
    if value and (abs(value) < .001 or abs(value) >= 1_000_000):
        text = f"{value:.5g}"
    else:
        text = f"{value or 0:.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _coordinates(point):
    return "    ".join(f"{axis} {_metric(value)}" for axis, value in zip("XYZ", point))+" m"


def sightline(origin, target):
    """World coordinates in metres. Bearings are independent of the DMX axes."""
    dx, dy, dz = (b-a for a, b in zip(origin, target))
    horizontal = math.hypot(dx, dy)
    distance = math.hypot(horizontal, dz)
    azimuth = math.degrees(math.atan2(dy, dx)) % 360 if horizontal else None
    elevation = math.degrees(math.atan2(dz, horizontal)) if distance else None
    return (dx, dy, dz), horizontal, distance, azimuth, elevation


class Sightlines(ttk.Frame):
    """Consultation de la ligne sélectionnée, sans accès au moteur ni à l’archive."""
    def __init__(self, parent, items, move):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        found = sum(item.focus is not None for item in items)
        self.count = ttk.Label(self, text=f"Visées MVR localisées   {found} / {len(items)}    ·    "
                               "Consultation seule, sans enregistrement", width=1)
        self.count.grid(row=0, column=0, sticky="ew")
        self.warnings = tuple(i for i, item in enumerate(items) if item.focus_warning)
        self.next = ttk.Button(self, text="Avertissement suivant", command=move)
        self.next.grid(row=0, column=1, sticky="e")
        if not self.warnings:
            self.next.state(["disabled"])
        self.lines = tk.Listbox(self, height=6, width=1, font=("Helvetica", -13), activestyle="none",
                                exportselection=False, bg=FIELD, fg=INK, borderwidth=0, highlightthickness=0)
        self.lines.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        bar = ttk.Scrollbar(self, orient="horizontal", command=self.lines.xview)
        bar.grid(row=2, column=0, sticky="ew")
        self.lines.configure(xscrollcommand=bar.set)
        self.canvas = tk.Canvas(self, width=232, height=111, bg=BG, highlightthickness=0)
        self.canvas.grid(row=1, column=1, rowspan=2, sticky="nsew", pady=(4, 0))

    def show(self, item, ids, error):
        c = self.canvas
        c.delete("all")
        self.lines.delete(0, "end")
        self.lines.xview_moveto(0)
        if item is None or not item.fixture:
            self.lines.insert("end", item.error if item else "Choisir un appareil dans la scène.")
            return
        f, target = item.fixture, item.focus
        source = f.original_id or "—"
        numeric = f.original_numeric_id
        if numeric and numeric not in ("0", source):
            source += "   ·   numérique "+numeric
        if ids:
            title = f"ID prévu {ids[0]}" if ids[0] == ids[1] else "ID prévus "+_interval(*ids)
        else:
            title = "ID non attribués"
        self.lines.insert("end", f"{title}   ·   U{f.universe}.{f.address}   ·   ID source {source}",
                          "Appareil     "+_coordinates(f.position_m))
        self.lines.itemconfigure(1, fg=LIVE)
        if error:
            self.lines.insert("end", "Plan d’ID bloqué   ·   "+error)
            self.lines.itemconfigure("end", fg=GOLD)
        if target:
            self.lines.insert("end", "Cible            "+_coordinates(target.position_m))
            self.lines.itemconfigure("end", fg=GOLD)
            delta, h, distance, az, elevation = sightline(f.position_m, target.position_m)
            if distance:
                bearing = "indéfini" if az is None else f"{round(az, 2)%360:.2f}°"
                text = (f"Distance {_metric(distance)} m    ·    azimut {bearing}"
                        f"    ·    élévation {elevation:+.2f}°")
                self.lines.insert("end", text.replace(".", ","))
                self.draw(delta, h)
            else:
                c.create_text(116, 52, text="Même position", fill=GOLD, font=("Helvetica", -13, "bold"))
        else:
            c.create_text(116, 52, text="Visée indisponible", fill=DIM, font=("Helvetica", -13, "bold"))
        if item.focus_warning:
            self.lines.insert("end", item.focus_warning)
            self.lines.itemconfigure("end", fg=GOLD)
        if target:
            self.lines.insert("end", f"{target.uuid}   ·   {target.name or 'Point sans nom'}")

    def draw(self, delta, h):
        dx, dy, dz = delta
        span = max(h, abs(dz))
        c = self.canvas
        for x, label, a, b in ((58, "Plan X / Y", dx, dy), (174, "Profil H / Z", h, dz)):
            # Even for extreme finite coordinates, the ratio is bounded before scaling.
            vx, vy = a/span*32, -b/span*32
            sx, sy, tx, ty = x-vx, 55-vy, x+vx, 55+vy
            c.create_text(x, 10, text=label, fill=INK, font=("Helvetica", -12, "bold"))
            c.create_line(x-46, sy, x+46, sy, fill="#435965")
            c.create_line(sx, 18, sx, 92, fill="#435965")
            c.create_line(sx, sy, tx, ty, width=2, fill=DIM)
            c.create_oval(sx-4, sy-4, sx+4, sy+4, fill=LIVE, outline=BG)
            c.create_oval(tx-6, ty-6, tx+6, ty+6, outline=GOLD, width=2)
        c.create_text(58, 102, text="Appareil", fill=LIVE, font=("Helvetica", -12, "bold"))
        c.create_text(174, 102, text="Cible", fill=GOLD, font=("Helvetica", -12, "bold"))


class BreakPlan:
    """One address per direct input. Changes stay here until accepted locally."""
    def __init__(self, preview, index):
        self.preview, self.index = preview, index
        self.item = item = preview.report.items[index]
        self.window = win = tk.Toplevel(preview.window)
        win.title("Départs DMX   /   " + item.mode)
        win.geometry(f"{min(926, win.winfo_screenwidth()-44)}x{min(540, win.winfo_screenheight()-94)}")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda event: self.close())
        box = ttk.Frame(win, padding=12)
        box.pack(fill="both", expand=True)
        caption = ("Les adresses viennent du MVR. Le break GDTF 1 correspond au break MVR 0."
                   if item.fixture else
                   "Le départ 1 se règle dans l’import. Saisir les autres univers et adresses ci-dessous.")
        self.ranks = [b.number if isinstance(b, PixelBlock) else i for i, b in enumerate(item.blocks, 1)]
        self.first = {}
        for i, number in enumerate(self.ranks, 1):
            self.first.setdefault(number, i)
        pixels = len(item.blocks) > item.departures
        headed = isinstance(item.blocks[0], HeadBlock)
        if headed:
            caption += " La première ligne porte les canaux communs. Vérifier la compatibilité M5 avant sauvegarde."
        if item.repeated_heads:
            caption += " Chaque tête occupe une ligne, puis ses pixels sur le même départ."
        elif pixels and not headed:
            caption += " Chaque ligne montre un pixel. Les pixels d’un même break partagent son départ."
        ttk.Label(box, text=caption, wraplength=710).pack(anchor="w", pady=(0, 7))
        table = ttk.Frame(box)
        table.pack(fill="both", expand=True)
        columns = (("index", "Break", 60), ("id", "ID", 68), ("from", "Début" if headed or item.repeated_heads else ("Pixel" if pixels else "Départ"), 104),
                   ("last", "Fin", 58), ("size", "Largeur", 79), ("holes", "Trous", 72),
                   ("name", "Bloc", 138), ("profile", "Profil", 166))
        ttk.Style(win).configure("Breaks.Treeview", rowheight=32)
        self.tree = ttk.Treeview(table, style="Breaks.Treeview", height=5, selectmode="browse",
                                 columns=[k for k, _, _ in columns], show="headings")
        for key, title, width in columns:
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, minwidth=min(width, 66), anchor="w")
        bar = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(xscrollcommand=bar.set)
        bar.pack(side="bottom", fill="x")
        _scrolled(table, self.tree)
        self.entries = {}
        for n in range(1, len(item.blocks)+1):
            self.tree.insert("", "end", iid=str(n))
        if not item.fixture:
            for number in range(2, item.departures+1):
                pair = preview.extra_breaks.get(number, ("", ""))
                self.entries[number] = tuple(tk.StringVar(win, v) for v in pair)
                for value in self.entries[number]:
                    watch_write(win, value, self.refresh)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        self.detail = tk.Listbox(box, height=3, width=1, exportselection=False, bg=FIELD,
                                 fg=INK, font="TkDefaultFont", borderwidth=0, activestyle="none")
        self.detail.pack(fill="x", pady=(6, 0))
        bar = ttk.Scrollbar(box, orient="horizontal", command=self.detail.xview)
        self.detail.configure(xscrollcommand=bar.set)
        bar.pack(fill="x")
        if self.entries:
            line = ttk.Frame(box)
            line.pack(fill="x", pady=5)
            self.row = ttk.Label(line, width=10)
            self.row.pack(side="left")
            ttk.Label(line, text="Univers").pack(side="left")
            self.universe = ttk.Entry(line, width=8)
            self.universe.pack(side="left", padx=(5, 16))
            ttk.Label(line, text="Adresse").pack(side="left")
            self.address = ttk.Entry(line, width=8)
            self.address.pack(side="left", padx=5)
            ttk.Button(line, text="Suivant", command=self.next).pack(side="right")
            self.universe.bind("<Return>", lambda _: self.address.focus_set())
            self.address.bind("<Return>", self.next)
        self.status = ttk.Label(box, width=1, wraplength=715)
        self.status.pack(fill="x", pady=6)
        line = ttk.Frame(box)
        line.pack(fill="x")
        if self.entries:
            self.apply = ttk.Button(line, text="Retenir les départs", command=self.accept)
            self.apply.pack(side="right")
        ttk.Button(line, text="Annuler" if self.entries else "Fermer",
                   command=self.close).pack(side="right", padx=6)
        ttk.Label(line, text="Aucun ajout depuis cette fenêtre.").pack(side="left")
        first = str(self.first[2]) if self.entries else "1"
        self.tree.selection_set(first)
        self.tree.focus(first)
        self.refresh()
        self.select()

    def select(self, event=None):
        selected = self.tree.selection()
        if not selected:
            return
        i = int(selected[0])
        self.describe(i)
        self.detail.xview_moveto(0)
        if self.entries:
            number = self.ranks[i-1]
            self.row.configure(text=f"Break {number}")
            pair = self.entries.get(number, self.preview.values[1:])
            for field, value in zip((self.universe, self.address), pair):
                field.configure(textvariable=value, state="normal" if number > 1 else "readonly")

    def describe(self, i):
        block = self.item.blocks[i-1]
        layout = parse(block.profile)

        def codes(delta):
            return "   ·   ".join(f"{attr}  " + " + ".join(str(delta+v) for v in values)
                                   for attr, values in layout.items())

        number = self.ranks[i-1]
        mvr = f"   ·   MVR {number-1}" if self.item.fixture else ""
        if isinstance(block, PixelBlock):
            mvr += f"   ·   Offset {block.offset}"
        if isinstance(block, HeadBlock):
            mvr += "   ·   Tête commune"
        elif self.item.repeated_heads:
            mvr += "   ·   Pixel" if " / " in block.name else "   ·   Tête répétée"
        actual = "Octets DMX   /   Adresse à vérifier"
        if i in self.locations:
            u, a = self.locations[i]
            actual = f"Univers {u}   /   {codes(a-1)}"
            if isinstance(block, PixelBlock):
                mvr += f"   ·   Départ {u}.{a - block.offset + 1}"
        self.detail.delete(0, "end")
        self.detail.insert("end", f"Break GDTF {number}{mvr}   ·   {block.name}",
                           f"Offsets, poids fort en premier   /   {codes(0)}", actual)

    def next(self, event=None):
        selected = self.tree.selection()
        if selected:
            dest = self.ranks[int(selected[0])-1] + 1
            key = str(self.first[dest if dest in self.entries else 2])
            self.tree.selection_set(key)
            self.tree.focus(key)
            self.tree.see(key)
            self.select()
            self.universe.focus_set()
            self.universe.selection_range(0, "end")

    def refresh(self, *_args):
        issue, start = "", None
        preview = self.preview
        try:
            if self.item.fixture:
                issue = preview.id_error
                if preview.id_ranges:
                    start = preview.id_ranges[self.index][0]
            else:
                start = _number(preview.fields[0], "ID", 65535)
        except ValueError as err:
            issue = str(err)
        self.proposed, self.locations = {}, {}
        for i, block in enumerate(self.item.blocks, 1):
            number = self.ranks[i-1]
            width = span(block.profile)
            holes = width - sum(map(len, parse(block.profile).values()))
            first = end = "—"
            try:
                if self.item.fixture:
                    u, a = self.item.addresses[number-1]
                else:
                    left, right = self.entries.get(number, preview.fields[1:])
                    u, a = _number(left, "Univers", 32768), _number(right, "Adresse", 512)
                    if number > 1:
                        self.proposed[number] = (u, a)
                a += block.offset - 1
                first, end = f"{u}.{a}", a+width-1
                if end <= 512:
                    self.locations[i] = u, a
            except ValueError as err:
                issue = issue or f"Break {number} · {err}"
            self.tree.item(str(i), values=(number, start+i-1 if start else "—", first, end, width,
                                           holes, block.name, block.profile))
        if selected := self.tree.selection():
            self.describe(int(selected[0]))
        if self.entries:
            if not issue:
                try:
                    preview.standalone(self.index, self.proposed)
                except ValueError as err:
                    issue = str(err)
            self.apply.configure(state="disabled" if issue else "normal")
        self.status.configure(text=issue or "Plan cohérent. Le moteur vérifiera aussi le patch existant à l’ajout.")
        return not issue

    def accept(self):
        if (self.entries and self.window.winfo_exists() and self.preview.break_editor is self
                and self.preview.items.curselection() == (self.index,) and self.refresh()):
            self.preview.extra_breaks = dict(self.proposed)
            self.close()

    def close(self):
        if self.window.winfo_exists():
            self.window.destroy()
        if self.preview.break_editor is self:
            self.preview.break_editor = None
            self.preview.select()


class ResourceBar(ttk.Frame):
    """Keep the status separate from archive text and the scrolling patch."""
    def __init__(self, parent, warnings, show):
        super().__init__(parent)
        self.warnings = warnings
        self.columnconfigure(2, weight=1)
        tk.Label(self, text="Risque de substitution", bg=GOLD, fg=BG, padx=6).grid(
            row=0, column=0, sticky="ew", padx=(0, 8))
        self.kind = ttk.Label(self, anchor="center")
        self.kind.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.names = []
        for n, title in enumerate(("Nom référencé", "Autre fichier du ZIP")):
            ttk.Label(self, text=title).grid(row=n, column=1, sticky="w")
            field = ttk.Entry(self, width=14)
            field.grid(row=n, column=2, sticky="ew", padx=6)
            self.names.append(field)
        self.locate = ttk.Button(self, command=lambda: show(self.warnings[self.index]))
        self.locate.grid(row=0, column=3, sticky="ew")
        self.next = ttk.Button(self, text="Alerte suivante", command=self.advance)
        self.next.grid(row=1, column=3, sticky="ew")
        if len(warnings) == 1:
            self.next.state(["disabled"])
        self.index = -1
        self.advance()

    def advance(self):
        self.index = (self.index + 1) % len(self.warnings)
        current = self.warnings[self.index]
        kind = "Profil GDTF" if current.rows else "Modèle 3D"
        self.kind.configure(text=f"{kind} · {self.index+1}/{len(self.warnings)}")
        self.locate.configure(text="Voir la ligne" if len(current.rows) == 1 else
                              "Parcourir les lignes" if current.rows else "Alertes objets")
        for field, value in zip(self.names, (current.name, current.other)):
            field.configure(state="normal")
            field.delete(0, "end")
            field.insert(0, value)
            field.xview_moveto(0)
            field.configure(state="readonly")


def _block_origins(report):
    """Compare the actual ID-preserving plan with its generic MVR preview once."""
    if not report.scene or not any(item.projection is not None for item in report.items):
        return {}
    try:
        fixtures = report.fixtures(preserve_ids=True)
    except ValueError:
        return {}  # A refused plan cannot promise recovery, even for one row.
    origins = {}
    start = 0
    for index, item in enumerate(report.items):
        head = fixtures[start]
        start += max(1, len(item.blocks))
        # An archive can contain a generic file named like a projection.
        # Only the reader can restore a different source on this exact anchor.
        if item.projection is not None and item.fixture and head.source != item.fixture.source:
            found = re.fullmatch(r"Lanterne-GDTF-([0-9a-f]{64})\.gdtf", head.source)
            if found:
                origins[index] = head.ident, found[1]
    return origins


class BlockLinks(tk.Frame):
    """Read-only context outside the horizontal scroll area and archive labels."""
    def __init__(self, parent, origins, count, move):
        super().__init__(parent, bg=FIELD, padx=8, pady=4)
        self.origins = origins
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        label = f"Liaisons GDTF entre blocs  ·  {len(origins)}/{count} appareil" + ("s" if count > 1 else "")
        common = dict(bg=FIELD, fg=INK, anchor="w", padx=0, pady=0)
        self.title = tk.Label(self, text=label, font=("Helvetica", -13, "bold"), **common)
        self.title.grid(row=0, column=0, sticky="w", padx=(0, 12))
        self.detail = tk.Label(self, font=("Helvetica", -13), **common)
        self.detail.grid(row=1, column=0, sticky="w", padx=(0, 12))
        self.status = tk.Label(self, font=("Helvetica", -13, "bold"), **common)
        self.status.grid(row=0, column=1, sticky="w", padx=(0, 12))
        several = len({digest for _, digest in origins.values()}) > 1
        tip = "Conserver les GDTF originaux" if several else "Conserver le GDTF original"
        self.reminder = tk.Label(self, text=tip, font=("Helvetica", -13), **common)
        self.reminder.grid(row=1, column=1, sticky="w", padx=(0, 12))
        self.next = ttk.Button(self, command=move,
                               text="Appareil lié suivant" if len(origins) > 1 else "Voir l’appareil lié")
        self.next.grid(row=0, column=2, rowspan=2, sticky="e")

    def show(self, index, keep, blocked):
        if index in self.origins:
            ident, digest = self.origins[index]
            detail = f"ID MVR {ident}  ·  SHA-256 {digest[:12]}…"
        else:
            detail = "Choisir un appareil" if index is None else f"Ligne {index+1}  ·  import générique"
        self.detail.configure(text=detail)
        if blocked:
            self.status.configure(text="Plan d’ID bloqué", fg=GOLD)
        elif keep:
            self.status.configure(text="ID conservés · reprise possible", fg=LIVE)
        else:
            self.status.configure(text="Renumérotation · liens perdus", fg=GOLD)


_PLAN_HINT = lib.GDTF_PLAN_HINT
_library_model = lib.gdtf_draft


class Preview:
    def __init__(self, desk, path, report):
        self.desk = desk
        self.path = path
        self.report = report
        self.detail = None
        self.busy = False
        self.break_editor = self.current = None
        self.extra_breaks = {}
        self.has_breaks = any(item.multi for item in report.items)
        self.aim = self.aim_button = None
        self.is_scene = report.scene
        origins = _block_origins(report)
        self.block_links = None
        self.refused = next((n for n, item in enumerate(report.items, 1)
                             if self.is_scene and item.error), None)
        self.window = tk.Toplevel(desk.root)
        self.window.title("Patch  /  " + path.name)
        if self.is_scene:
            self.window.geometry(f"{min(1000, self.window.winfo_screenwidth()-44)}x"
                                 f"{min(700, self.window.winfo_screenheight()-94)}")
        box = ttk.Frame(self.window, padding=12 if self.is_scene else 16)
        box.pack(fill="both", expand=True)
        rows = report.rows
        title = (f"{len(rows)} appareils · Adresses du MVR" if self.is_scene
                 else "Sélectionner un mode GDTF")
        self.objects = self.object_button = None
        if self.is_scene and report.object_total:
            if __package__:
                from .mvr_objects import inventory
            else:
                from mvr_objects import inventory
            heading = ttk.Frame(box)
            heading.pack(fill="x")
            self.object_button = ttk.Button(heading, text="Objets MVR…", command=self.show_objects)
            self.object_button.pack(side="right")
            ttk.Label(heading, text=f"{title}   ·   {inventory(report)}", wraplength=700).pack(side="left", fill="x", expand=True)
        else:
            ttk.Label(box, text=title).pack(anchor="w")
        if self.refused:
            ttk.Label(box, text=f"Scène bloquée. Vérifier la ligne {self.refused} avant l’ajout."
                      ).pack(anchor="w")
        self.resources = None
        if report.resource_warnings:
            self.resources = ResourceBar(box, report.resource_warnings, self.locate_resource)
            self.resources.pack(fill="x", pady=(5, 0))
        table = ttk.Frame(box)
        table.pack(fill="both", expand=True, pady=(8, 4))
        height = min(6 if self.is_scene else 10, max(4, len(rows)))
        self.items = tk.Listbox(table, exportselection=False, width=72,
                                height=3 if self.resources or origins else height)
        bar = ttk.Scrollbar(table, orient="horizontal", command=self.items.xview)
        self.items.configure(xscrollcommand=bar.set)
        bar.pack(side="bottom", fill="x")
        _scrolled(table, self.items)
        if self.is_scene:
            def badge(item):
                if item.error:
                    return "Bloqué"
                if item.focus_warning == NO_FOCUS:
                    return "Sans visée"
                return "À vérifier" if item.focus_warning else "Visée"
            rows = [("GDTF entre blocs   ·   " if i in origins else "") + f"{badge(item)}   ·   {text}"
                    for i, (item, text) in enumerate(zip(report.items, rows))]
        self.items.insert("end", *rows)
        for warning in report.resource_warnings:
            for index in warning.rows:
                self.items.itemconfigure(index, background=FIELD, foreground=GOLD)
        self.items.selection_set((self.refused or 1) - 1)
        self.items.see((self.refused or 1) - 1)
        self.items.bind("<<ListboxSelect>>", self.select)
        info = ttk.Frame(box)
        info.pack(fill="x", pady=(0, 10))
        self.review = ttk.Button(info, text="Voir les plages DMX…", command=self.show_ranges)
        self.review.pack(side="right")
        if self.has_breaks:
            self.break_button = ttk.Button(info, text="Départs DMX…", command=self.show_breaks)
            self.break_button.pack(side="right", padx=(0, 5))
        if self.is_scene:
            self.aim_button = ttk.Button(info, text="Pointage MVR…", command=self.show_aim)
            self.aim_button.pack(side="right", padx=(0, 5))
        self.summary = ttk.Label(info, width=1)
        self.summary.pack(side="left", fill="x", expand=True)
        self.focus_panel = None
        self.id_ranges, self.id_error = (), ""
        if self.is_scene:
            self.focus_panel = Sightlines(box, report.items, self.next_warning)
            self.focus_panel.pack(fill="x", pady=(0, 5))
            self.first = tk.StringVar(self.window, "1")
        self.fields, self.values = [], []
        fields = box
        self.library_button = self.library_choice = self.library_press = None
        if not self.is_scene:
            options = ttk.Frame(box)
            options.pack(fill="x")
            fields = ttk.Frame(options)
            fields.pack(side="left")
            library = ttk.Frame(options)
            library.pack(side="right", anchor="n", padx=(12, 0))
            self.library_button = ttk.Button(library, text="Enregistrer dans Library…",
                                             command=self.save_library)
            self.library_button.pack(anchor="w")
            self.library_button.bind("<ButtonPress-1>", self._press_library)
            self.library_button.bind("<ButtonRelease-1>", self._release_library)
            self.library_hint = ttk.Label(library, justify="left", wraplength=270)
            self.library_hint.pack(anchor="w")
        for name in (["Premier ID"] if self.is_scene else ["ID", "Univers", "Adresse"]):
            row = ttk.Frame(fields)
            row.pack(fill="x")
            ttk.Label(row, text=name, width=18).pack(side="left")
            if self.is_scene:
                entry = ttk.Entry(row, width=9, textvariable=self.first)
            else:
                self.values.append(tk.StringVar(self.window, "1"))
                entry = ttk.Entry(row, width=9, textvariable=self.values[-1])
            entry.pack(side="left")
            self.fields.append(entry)
        self.keep_ids = tk.BooleanVar(self.window, False)
        if self.is_scene:
            ttk.Checkbutton(row, text="Conserver les ID numériques du MVR",
                            variable=self.keep_ids).pack(side="left", padx=15)
            if origins:
                self.block_links = BlockLinks(box, origins, len(rows), self.next_block_link)
                self.block_links.pack(fill="x", pady=(4, 0))
        self.m5_scene = self.is_scene and any(item.blocks and isinstance(item.blocks[0], HeadBlock)
                                              for item in report.items)
        self.format_notice = ttk.Label(box, justify="left")
        self.format_notice.pack(anchor="w", pady=5)
        self.catalog_after = tk.BooleanVar(self.window, False)
        self.catalog_check = ttk.Checkbutton(box, variable=self.catalog_after,
            text="Proposer les plages au catalogue local après l’ajout")
        self.catalog_check.pack(anchor="w", pady=(0, 6))
        actions = ttk.Frame(box)
        actions.pack(fill="x")
        self.link_existing = ttk.Button(actions, text="Associer au patch existant…", command=self.associate)
        self.link_existing.pack(side="left")
        self.apply = ttk.Button(actions, text="Ajouter le patch", command=self.commit)
        self.apply.pack(side="right")
        ttk.Button(actions, text="Annuler", command=self.window.destroy).pack(side="right", padx=8)
        if self.is_scene:
            watch_write(self.window, self.first, self.toggle_ids)
            watch_write(self.window, self.keep_ids, self.toggle_ids)
            self.toggle_ids()
        else:
            if self.has_breaks:
                for value in self.values:
                    watch_write(self.window, value, lambda *_: self.select())
            self.select()

    def select(self, event=None):
        idx = self.items.curselection()
        item = self.report.items[idx[0]] if idx else None
        if self.current is not item:
            self.current = item
            self.extra_breaks = {}
            if self.break_editor:
                self.break_editor.window.destroy()
                self.break_editor = None
        if self.library_button is not None:
            self.library_choice = None
            try:
                mode = _library_model(self.report, idx[0] if len(idx) == 1 else None)
                if not callable(getattr(self.desk, "open_user_fixture", None)):
                    raise ValueError("Éditeur indisponible.")
                self.library_choice = (self.report, idx[0], mode)
                hint = _PLAN_HINT
            except ValueError as err:
                hint = str(err)
            self.library_hint.configure(text=hint)
            self.library_button.configure(state="normal" if self.library_choice else "disabled")
        if self.has_breaks:
            self.break_button.configure(state="normal" if item and item.multi else "disabled")
        if self.detail and self.detail.item is not item:
            if self.detail.window.winfo_exists():
                self.detail.window.destroy()
            self.detail = None
        m5 = self.m5_scene or (not self.is_scene and item and item.blocks and isinstance(item.blocks[0], HeadBlock))
        prefix = ("M5 · Anciennes versions incompatibles. Garder une copie avant l’ajout."
                  if m5 else "Les blocs d’un appareil occupent des ID consécutifs.")
        self.format_notice.configure(text=prefix+"\nAucun média ni modèle 3D. Rouvrir le fichier s’il a changé.")
        usable = item and item.channels and not item.error
        self.review.configure(state="normal" if usable else "disabled")
        if usable:
            n = len(item.channels)
            ranges = sum(len(c.ranges) for c in item.channels)
            summary = (f"{n} canal" if n == 1 else f"{n} canaux") + (
                " · 1 plage" if ranges == 1 else f" · {ranges} plages")
        else:
            summary = item.error if item else "Sélectionner une ligne"
        if self.focus_panel:
            ids = self.id_ranges[idx[0]] if idx and self.id_ranges else None
            self.focus_panel.show(item, ids, self.id_error)
        ready = not (self.refused or self.id_error) if self.is_scene else usable
        candidates = self.report.items if self.is_scene else (item,) if item else ()
        unavailable = any(m.multi and not (m.common_template or m.repeated_heads or m.pixel_template)
                          for m in candidates)
        pixel_catalog = any(m.pixel_template for m in candidates)
        head_catalog = any(m.repeated_heads for m in candidates)
        m5_catalog = any(m.common_template for m in candidates)
        if item and item.multi and not self.is_scene:
            try:
                self.standalone(idx[0], self.extra_breaks)
                summary = f"{item.departures} départs vérifiés"
            except ValueError as err:
                ready = False
                summary = str(err)
        if self.break_editor:
            self.break_editor.refresh()
            if not self.is_scene:
                ready = False
        self.summary.configure(text=summary)
        self.apply.configure(state="normal" if ready else "disabled")
        if self.block_links:
            self.block_links.show(idx[0] if idx else None, self.keep_ids.get(), not ready)
        if unavailable:
            self.catalog_after.set(False)
        caption = "Proposer les plages au catalogue local après l’ajout"
        if unavailable:
            caption = "Catalogue indisponible pour ces breaks multiples"
        elif pixel_catalog:
            caption = "Proposer le catalogue local v4 après l’ajout · lecteur récent requis"
        elif head_catalog:
            caption = "Proposer le catalogue local v3 après l’ajout · lecteur récent requis"
        elif m5_catalog:
            caption = "Proposer le catalogue local v2 après l’ajout · lecteur récent requis"
        self.catalog_check.configure(text=caption)
        for control in (self.catalog_check, self.link_existing):
            control.configure(state="normal" if ready and not unavailable else "disabled")

    def _press_library(self, _event):
        self.library_press = self.library_choice or False

    def _release_library(self, _event):
        # The ttk class binding invokes the button after this binding. Also
        # clear an abandoned press when the pointer was released outside it.
        press = self.library_press

        def forget():
            if self.library_press is press:
                self.library_press = None
        self.window.after_idle(forget)

    def save_library(self):
        choice, press = self.library_choice, self.library_press
        self.library_press = None
        if (self.busy or not choice or not self.window.winfo_exists()
                or getattr(self.desk, "closing", False)):
            return
        self.busy = True
        try:
            report, index, model = choice
            if ((press is not None and press is not choice) or self.report is not report
                    or self.items.curselection() != (index,) or self.current is not report.items[index]):
                raise ValueError("Sélection modifiée. Vérifier le mode puis recommencer.")
            opener = getattr(self.desk, "open_user_fixture", None)
            if not callable(opener):
                raise ValueError("Éditeur indisponible.")
            self.library_hint.configure(text=_PLAN_HINT)
            if opener(model, imported=True) is None:
                self.library_hint.configure(text="Aucune nouvelle copie.\nVérifier l’éditeur et le pupitre.")
        except (ValueError, OSError, RuntimeError, ImportError, tk.TclError) as err:
            messagebox.showerror("Copie impossible", str(err), parent=self.window)
        finally:
            self.busy = False

    def standalone(self, index, extra):
        return self.report.fixtures(_number(self.fields[0], "ID", 65535),
                                    _number(self.fields[1], "Univers", 32768),
                                    _number(self.fields[2], "Adresse", 512), index=index, breaks=extra)

    def show_breaks(self):
        self.select()
        if self.current and self.current.multi:
            if self.break_editor:
                self.break_editor.window.lift()
            else:
                self.break_editor = BreakPlan(self, self.items.curselection()[0])
                self.select()
            return self.break_editor

    def locate_resource(self, risk):
        if risk.rows:
            self.items.xview_moveto(0)
            self._next_row(risk.rows)
        else:
            panel = self.show_objects()
            panel.issues.set(True)
            panel.find.set("Modèle à vérifier")

    def next_block_link(self):
        self.items.xview_moveto(0)
        self._next_row(tuple(self.block_links.origins))

    def next_warning(self):
        self._next_row(self.focus_panel.warnings)

    def _next_row(self, warnings):
        selected = self.items.curselection()
        index = selected[0] if selected else -1
        if warnings:
            target = next((i for i in warnings if i > index), warnings[0])
            self.items.selection_clear(0, "end")
            self.items.selection_set(target)
            self.items.activate(target)
            self.items.see(target)
            self.select()

    def show_ranges(self):
        self.select()
        idx = self.items.curselection()
        if not idx or not self.report.items[idx[0]].channels:
            return
        if self.detail and self.detail.window.winfo_exists():
            self.detail.window.lift()
        else:
            self.detail = Ranges(self.window, self.report.items[idx[0]])
        return self.detail

    def show_objects(self):
        if self.object_button is None:
            return
        if self.objects:
            self.objects.window.lift()
        else:
            if __package__:
                from .mvr_objects import Objects
            else:
                from mvr_objects import Objects
            self.objects = Objects(self.window, self.report)
            self.objects.window.bind("<Destroy>", self.objects_closed, add="+")
        return self.objects

    def objects_closed(self, event):
        if self.objects and event.widget is self.objects.window:
            self.objects = None

    def show_aim(self):
        if not self.is_scene:
            return
        selection = self.items.curselection()
        index = selection[0] if selection else 0
        if self.aim:
            self.aim.jump(index)
        else:
            if __package__:
                from .mvr_aim import MvrAim
            else:
                from mvr_aim import MvrAim
            self.aim = MvrAim(self.window, self.report, *self.aim_plan, index)
            self.aim.window.bind("<Destroy>", self.aim_closed, add="+")
        return self.aim

    def aim_closed(self, event):
        if self.aim and event.widget is self.aim.window:
            self.aim = None

    def toggle_ids(self, *_args):
        keep = self.keep_ids.get()
        self.fields[0].configure(state="disabled" if keep else "normal")
        self.id_ranges, self.id_error = (), ""
        first = 1
        try:
            first = 1 if keep else _number(self.first, "ID", 65535)
            self.id_ranges = self.report.scene_ids(first, preserve_ids=keep)
            if self.has_breaks:
                self.report.fixtures(first, preserve_ids=keep)
        except ValueError as err:
            self.id_error = str(err)
        self.aim_plan = first, keep, self.id_error
        if self.aim:
            self.aim.set_plan(*self.aim_plan)
        self.select()

    def _selection(self):
        if self.break_editor and not self.is_scene:
            raise ValueError("Terminer le réglage des départs DMX avant l’ajout.")
        keep = self.is_scene and self.keep_ids.get()
        args = [1] if keep else [_number(self.fields[0], "ID", 65535)]
        if not self.is_scene:
            args += [_number(self.fields[1], "Univers", 32768),
                     _number(self.fields[2], "Numéro d’adresse", 512)]
        if self.desk.proc is None or self.desk.proc.poll() is not None or getattr(self.desk, "closing", False):
            raise ValueError("Liaison au moteur interrompue")
        idx = self.items.curselection()
        index = None if self.is_scene or not idx else idx[0]
        options = dict(index=index, preserve_ids=keep)
        if index is not None and self.report.items[index].multi:
            if self.report.items[index] is not self.current:
                raise ValueError("Terminer le réglage des départs DMX avant l’ajout.")
            options["breaks"] = dict(self.extra_breaks)
        return args, options

    def _propose(self, args, options, proc, pending):
        # Pas de relecture du chemin. Le même objet immuable sert à former
        # le lot et les plages, avec les mêmes champs et la même numérotation.
        if __package__:
            from .gdtf_catalog import prepare
        else:
            from gdtf_catalog import prepare
        plan = prepare(self.report, *args, **options)
        if proc is not self.desk.proc or proc.poll() is not None or getattr(self.desk, "closing", False):
            raise ValueError("Liaison au moteur modifiée. Relire le patch.")
        if pending and self.desk.sceneio.tag != pending:
            raise ValueError("Transfert de scène modifié. Relire le patch.")
        opener = getattr(self.desk, "open_gdtf", None)
        if not callable(opener) or opener(plan, pending=pending) is False:
            raise ValueError("Catalogue indisponible. Vérifier la fenêtre du catalogue.")

    def associate(self):
        """Proposer les plages à une scène déjà patchée, sans aucun ajout."""
        if self.busy or not self.window.winfo_exists():
            return
        self.busy = True
        try:
            args, options = self._selection()
            self._propose(args, options, self.desk.proc, None)
        except (ValueError, OSError, RuntimeError, ImportError, tk.TclError) as err:
            messagebox.showerror("Association impossible", str(err), parent=self.window)
        finally:
            self.busy = False

    def commit(self):
        if self.busy or not self.window.winfo_exists():
            return
        self.busy = True
        try:
            args, options = self._selection()
            proc = self.desk.proc
            offer = self.catalog_after.get()
            fixtures = self.report.fixtures(*args, **options)
            transfer = self.is_scene or any(f.cell is not None or f.dmx_break is not None for f in fixtures)
            if transfer:
                self.desk.sceneio.import_scene(fixtures)
            else:
                # Une métadonnée M1 sans pose ferait passer ce projecteur
                # hors plateau et interdirait le remplacement de sa personnalité.
                self.desk.dispatch("PATCHSET " + " ".join(
                    f"{f.ident}:{f.universe}:{f.address}:{f.profile}" for f in fixtures))
        except (ValueError, OSError, RuntimeError) as err:
            messagebox.showerror("Import refusé", str(err), parent=self.window)
            self.busy = False
            return

        # La demande est déjà partie. Un refus du catalogue ne doit jamais
        # rouvrir l’ajout, ni déclencher une nouvelle commande de patch.
        warning = None
        if offer:
            try:
                pending = getattr(self.desk.sceneio, "tag", None) if transfer else 0
                if transfer and (type(pending) is not int or not 1 <= pending < 1 << 64):
                    raise ValueError("Numéro de transfert de scène indisponible.")
                self._propose(args, options, proc, pending)
            except (ValueError, OSError, RuntimeError, ImportError, tk.TclError) as err:
                warning = str(err)
        if self.window.winfo_exists():
            self.window.destroy()
        if warning is not None:
            messagebox.showwarning("Plages non proposées",
                "L’ajout a été demandé. Vérifier la réponse du moteur avant de réessayer."
                "\nAucune association au catalogue n’a été enregistrée.\n\n" + warning,
                parent=self.desk.root)
