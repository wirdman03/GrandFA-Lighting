"""Réadressage multi-univers. Le calcul porte sur une seule révision complète."""
from dataclasses import dataclass, field, replace
from itertools import count
import re
import struct
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import profiles, routes, sceneio
    from .exchange import _check_breaks
    from .gridview import edited, number, watch_write
    from .patchbay import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, Fixture, table
else:
    import profiles, routes, sceneio
    from exchange import _check_breaks
    from gridview import edited, number, watch_write
    from patchbay import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, Fixture, table

TAGS = count(1 << 60)  # hors de la série des lectures MVR, du patch et des routes
MAX64 = 2**64 - 1
FULL = (1 << 512) - 1
MODES = ("Compacter par adresse", "Compacter par ID", "Garder les écarts")
KEEP = "Conserver les adresses"
SOURCES = ("Par ID", "Par univers")


class Block(NamedTuple):
    universe: int
    start: int
    width: int
    rows: tuple

    @property
    def anchor(self):
        return self.rows[0].ident


def mask(start, width):
    return ((1 << width) - 1) << (start - 1)


def cover(occupied, u, start, width):
    occupied[u] = occupied.get(u, 0) | mask(start, width)


def departure_blocks(fixtures, sections):
    """A direct break is one row. M4 shares one base across all its pixels."""
    _check_breaks(sections.values())
    per_break = {}
    for ident, entry in sections.items():
        b = entry.dmx_break
        n = b.number if isinstance(b, sceneio.PixelBreak) else b.index
        per_break.setdefault((b.anchor, n), []).append(fixtures[ident])
    result = []
    for members in per_break.values():
        members.sort(key=lambda f: f.ident)
        first = members[0]
        b = sections[first.ident].dmx_break
        base = first.start - b.offset + 1 if isinstance(b, sceneio.PixelBreak) else first.start
        result.append(Block(first.universe, base, max(f.end for f in members)-base+1, tuple(members)))
    return result


def blocks(fixtures, cells, sections=None):
    """Vérifier le patch entier, même les matrices chevauchant deux pages."""
    sections = sections or {}
    grouped, actual, result = {}, {}, departure_blocks(fixtures, sections)
    for f in fixtures.values():
        footprint = mask(f.start, f.end - f.start + 1)
        if actual.get(f.universe, 0) & footprint:
            raise ValueError(f"Empreintes superposées à l’ID {f.ident}. Relire le patch.")
        actual[f.universe] = actual.get(f.universe, 0) | footprint
        if f.ident in sections:
            if f.ident in cells:
                raise ValueError("Matrice et départ indépendants sur le même ID.")
            continue
        if f.ident in cells:
            grouped.setdefault(cells[f.ident].anchor, []).append(f)
        else:
            result.append(Block(f.universe, f.start, f.end - f.start + 1, (f,)))
    for anchor, members in grouped.items():
        members.sort(key=lambda f: f.ident)
        first = members[0]
        head = cells[first.ident]
        base = first.start + 1 - head.offset
        if (first.ident != anchor or head.index not in (0, 1) or base < 1
                or len(members) != head.count + 1 - head.index or not 1 <= head.count <= 512):
            raise ValueError(f"Matrice {anchor} incomplète ou origine hors univers.")
        names = set()
        for n, f in enumerate(members):
            cell = cells[f.ident]
            if (f.ident != anchor + n or cell.index != head.index + n or cell.count != head.count
                    or f.universe != first.universe or not 1 <= cell.offset <= 512
                    or f.start != base + cell.offset - 1 or cell.name in names
                    or bool(cell.name) != bool(cell.index)
                    or (not cell.index and not any(1 in v for v in profiles.parse(f.token).values()))):
                raise ValueError(f"Matrice {anchor} incohérente à l’ID {f.ident}. Vérifier les offsets.")
            names.add(cell.name)
        result.append(Block(first.universe, base, max(f.end for f in members) - base + 1, tuple(members)))
    return tuple(sorted(result, key=lambda b: (b.universe, b.start, b.anchor)))


def suffix(word, key, maximum=MAX64):
    k, sep, value = word.partition("=")
    if k != key or not sep:
        raise ValueError(f"Champ {key} absent.")
    return number(value, key, 0, maximum)


@dataclass
class Scan:
    revision: int | None = None
    fixtures: dict = field(default_factory=dict)
    cells: dict = field(default_factory=dict)
    groups: tuple = ()
    inputs: set = field(default_factory=set)
    last_route: tuple = ()
    route_count: int | None = None
    imported: set = field(default_factory=set)
    positions: dict = field(default_factory=dict)
    scene_done: bool = False
    route_cursor: int | None = 0
    sections: dict = field(default_factory=dict)

    def with_siblings(self, ids):
        result = set(ids)
        for anchor, size in {(b.anchor, b.count) for i in ids if i in self.sections
                             for b in (self.sections[i].dmx_break,)}:
            result.update(range(anchor, anchor+size))
        return result

    def sections_after(self, changes):
        expected = self.sections.copy()
        for f in changes:
            if f.ident in expected:
                expected[f.ident] = replace(expected[f.ident], universe=f.universe, address=f.start)
        return expected

    def compare(self, revision):
        if self.revision is not None and revision != self.revision:
            raise ValueError("Révision modifiée entre deux pages. Relire le patch.")
        self.revision = revision

    def scene(self, words, cursor):
        if self.scene_done or not 2 <= len(words) <= 66 or cursor != next(reversed(self.fixtures), 0):
            raise ValueError("Page du patch incomplète ou décalée.")
        self.compare(suffix(words[-1], "revision"))
        following = suffix(words[0], "next", 65535)
        if len(words) == 2 and (cursor or following):
            raise ValueError("Fin de patch inattendue.")
        for item in words[1:-1]:
            try:
                location, metadata, position = item.split("!")
                raw_id, raw_u, raw_start, _ = location.split(":")
                ident = number(raw_id, "ID", cursor + 1, 65535)
                u = number(raw_u, "Univers", 1, 32768)
                start = number(raw_start, "Canal", 1, 512)
                data = sceneio.decode_entry(item)
            except (KeyError, ValueError, struct.error, OverflowError) as exc:
                raise ValueError("Adresse ou description de projecteur incohérente.") from exc
            if not profiles.valid((ident, start, data.profile)):
                raise ValueError(f"Mode ou empreinte invalide à l’ID {ident}.")
            library = metadata.startswith("L1~")
            self.fixtures[ident] = Fixture(ident, u, start, data.profile, data.name if library else "")
            if metadata != "-" and not library:
                self.imported.add(ident)
            if position != "-":
                self.positions[ident] = position
            if data.cell:
                self.cells[ident] = data.cell
            if data.dmx_break:
                self.sections[ident] = data
            cursor = ident
        if following and (following != cursor or following == 65535):
            raise ValueError("Curseur du patch incohérent.")
        if not following:
            self.groups = blocks(self.fixtures, self.cells, self.sections)
            self.scene_done = True
        return following

    def routing(self, words, start):
        if not self.scene_done or self.route_cursor != start:
            raise ValueError("Page de routes inattendue. Relire le patch.")
        page = routes.read_page(words, start)
        self.compare(page.revision)
        if self.route_count not in (None, page.total) or start > page.total:
            raise ValueError("Liste des routes modifiée. Relire le patch.")
        self.route_count = page.total
        for key, row in page.rows.items():
            if key <= self.last_route:
                raise ValueError("Routes dupliquées ou désordonnées.")
            self.last_route = key
            if isinstance(row, routes.Route):
                f = self.fixtures.get(row.fixture)
                if not f or f.universe != row.downstream:
                    raise ValueError("Sortie de route incompatible avec le patch.")
                self.inputs.add(row.upstream)
        after = start + len(page.rows)
        if after < page.total:
            self.route_cursor = after
            return after
        if any(b.universe in self.inputs for b in self.groups):
            raise ValueError("Un univers d’entrée figure aussi dans le patch.")
        self.route_cursor = None
        return 0


def intervals(text):
    if len(text) > 8192 or not text.isascii() or not text.isprintable():
        raise ValueError("Saisir des nombres et plages séparés par des virgules.")
    return [word.strip() for word in text.split(",")]


def bounds(text, maximum):
    lo, sep, hi = text.partition("-")
    first = number(lo.strip(), "Début", 1, maximum)
    return first, number(hi.strip(), "Fin", first, maximum) if sep else first


def choose(scan, source, text):
    if source not in SOURCES:
        raise ValueError("Choisir une source.")
    by_id = source == SOURCES[0]
    spans = sorted(bounds(s, 65535 if by_id else 32768) for s in intervals(text))
    if any(a[1] >= b[0] for a, b in zip(spans, spans[1:])):
        raise ValueError("Des numéros ou des plages se répètent.")
    if by_id:
        if sum(hi - lo + 1 for lo, hi in spans) > 1024:
            raise ValueError("Maximum 1 024 ID dans le lot.")
        ids = {n for lo, hi in spans for n in range(lo, hi + 1)}
        absent = ids.difference(scan.fixtures)
        if absent:
            raise ValueError(f"ID {min(absent)} absent du patch.")
    else:
        universes = {u for lo, hi in spans for u in range(lo, hi + 1)}
        ids = {f.ident for f in scan.fixtures.values() if f.universe in universes}
    if not 1 <= len(ids) <= 1024:
        raise ValueError(f"{len(ids)} appareils trouvés. Choisir entre 1 et 1 024 ID.")
    return ids


def reserves(text):
    result = {}
    if not text:
        return result
    for item in intervals(text):
        universe, sep, channels = item.partition(".")
        u = number(universe.strip(), "Univers réservé", 1, 32768)
        lo, hi = bounds(channels, 512) if sep else (1, 512)
        cover(result, u, lo, hi - lo + 1)
    return result


def ranges(ids):
    """Raccourcir les ID contigus sans introduire de projecteur supplémentaire."""
    runs = []
    for n in sorted(ids):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


class Plan(NamedTuple):
    rows: tuple
    changes: tuple
    fixed: dict
    reserved: dict
    proposed: dict
    submitted: tuple

    @property
    def command(self):
        return "MOVESET " + " ".join(":".join(f.parts(True)) for f in self.submitted)


def prepare(scan, source, selection, mode, universe, start, last, exclusions):
    """Adresses sur 512 bits par univers. Déplacer chaque bloc entier ou tout refuser."""
    ids = choose(scan, source, selection)
    if mode not in MODES:
        raise ValueError("Choisir le type de déplacement.")
    missing = scan.with_siblings(ids) - ids
    if missing:
        b = scan.sections[min(missing)].dmx_break
        raise ValueError(f"Prendre tous les départs de l’appareil {b.anchor}, "
                         f"ID {b.anchor} à {b.anchor + b.count - 1}.")
    return place(scan, ids, mode, universe, start, last, exclusions)


def place(scan, ids, mode, universe, start, last, exclusions, replacements=None):
    """Seules les empreintes du lot sont libérées, avant la recherche des nouvelles."""
    if mode == KEEP:
        u, a, end = 1, 1, 32768
    else:
        u = number(universe.strip(), "Premier univers", 1, 32768)
        a = number(start.strip(), "Premier canal", 1, 512)
        end = number(last.strip(), "Dernier univers", u, 32768)
    reserved = reserves(exclusions)
    reserved.update({n: FULL for n in scan.inputs if n <= 32768})
    fixed, moving, proposed = {}, [], {}
    for b in scan.groups:
        count_in = sum(f.ident in ids for f in b.rows)
        if count_in and replacements is not None:
            # Les fiches de scène ne sont jamais détachées ici. Le moteur vérifie
            # leur compatibilité lors du contrôle de la proposition sans écriture.
            gaps = mask(b.start, b.width)
            for f in b.rows:
                gaps &= ~mask(f.start, f.end-f.start+1)
                if f.ident in ids:
                    g = f._replace(token=replacements[f.ident])
                    moving.append(Block(g.universe, g.start, profiles.span(g.token), (g,)))
                else:
                    cover(fixed, f.universe, f.start, f.end-f.start+1)
            if gaps:
                fixed[b.universe] = fixed.get(b.universe, 0) | gaps
        elif count_in == len(b.rows):
            moving.append(b)
        elif count_in:
            raise ValueError(f"Prendre la matrice complète, ID {b.anchor} à {b.rows[-1].ident}.")
        else:
            cover(fixed, b.universe, b.start, b.width)
    if not moving:
        raise ValueError("Le patch doit être lu entièrement.")
    if mode == MODES[1]:
        moving.sort(key=lambda b: b.anchor)
    elif replacements is not None:
        moving.sort(key=lambda b: (b.universe, b.start, b.anchor))
    delta = (u - moving[0].universe) * 512 + a - moving[0].start
    rows, changes = [], []
    for b in moving:
        strict = mode in (KEEP, MODES[2])
        if mode == KEEP:
            u, a = b.universe, b.start
        elif strict:
            target = (b.universe - 1) * 512 + b.start - 1 + delta
            u, a = target // 512 + 1, target % 512 + 1
        while True:
            if u > end:
                raise ValueError(f"Plus de place pour le bloc {b.anchor} ({b.width} canaux) avant la fin de U{end}.")
            occupied = fixed.get(u, 0) | reserved.get(u, 0) | proposed.get(u, 0)
            if a + b.width > 513:
                if strict:
                    raise ValueError(f"Le bloc {b.anchor} franchirait le canal 512 de U{u}.")
            else:
                busy = (occupied >> (a - 1)) & ((1 << b.width) - 1)
                if not busy:
                    break
                if strict:
                    channel = a + (busy & -busy).bit_length() - 1
                    raise ValueError(f"Conflit du bloc {b.anchor} à {u}.{channel:03}, occupé ou réservé.")
                # Aucun départ antérieur au dernier canal occupé ne peut convenir.
                if occupied != FULL:
                    a += busy.bit_length()
                    continue
            u, a = u + 1, 1
        cover(proposed, u, a, b.width)
        for f in b.rows:
            g = f._replace(universe=u, start=a + f.start - b.start)
            rows.append(g)
            if scan.fixtures[g.ident] != g:
                changes.append(g)
        a += b.width
    if not changes:
        raise ValueError("Tous les modes et adresses sont inchangés." if replacements is not None
                         else "Toutes les adresses sont déjà en place.")
    # A MOVESET must include the whole device even when one departure
    # stays put. Report only actual relocations in the confirmation.
    submitted = tuple(changes)
    if replacements is None and scan.sections:
        include = scan.with_siblings({g.ident for g in changes})
        submitted = tuple(g for g in rows if g.ident in include)
        if len(submitted) != len(include):
            raise ValueError("Déplacement incomplet. Inclure tous les départs de l’appareil.")
    return Plan(tuple(rows), tuple(changes), fixed, reserved, proposed, submitted)


class PatchBulk:
    """Lecture paginée, simulation locale, validation moteur puis échange protégé."""

    verb = "MOVESET"
    owner_key = "bulk"
    title = "Déplacement multi-univers"
    heading = "PATCH   /   LOTS"
    modes = MODES
    action = "Déplacement"
    result = "déplacés"
    instruction = "Choisir les appareils, la destination et les réserves. Vérifier avant d’appliquer."

    def __init__(self, patch):
        self.patch, self.desk = patch, patch.desk
        self.win = tk.Toplevel(patch.win, bg=BG, padx=14, pady=10)
        self.win.title(f"GrandFA   /   {self.title}")
        self.win.geometry("986x646")
        self.win.minsize(884, 578)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda _: self.cancel())
        self.closed = self.checked = self.asking = self.ready = False
        self.timer = self.watch = self.pending = self.session = None
        self.plan = self.signature = self.proof = None
        self.scan = Scan()
        self.region = tk.StringVar(self.win, str(patch.current))
        self.visible = {}
        rows = patch.selection_rows() if patch.ready else []
        self.fields = [tk.StringVar(self.win, v) for v in (
            SOURCES[0] if rows else SOURCES[1], ",".join(str(f.ident) for f in rows) or str(patch.current),
            self.modes[0], patch.destination.get(), patch.address.get(), "32768", "")]
        (self.source, self.selection, self.mode, self.first, self.address,
         self.last, self.exclusions) = self.fields
        self.build()
        for variable in self.fields:
            watch_write(self.win, variable, self.edited)
        self.refresh()
        self.monitor()

    def build(self):
        def line(bg=BG):
            frame = tk.Frame(self.win, bg=bg)
            frame.pack(fill="x", pady=2)
            return frame

        def label(frame, value, color=DIM, size=14):
            w = tk.Label(frame, text=value, font=("Helvetica", -size, "bold"),
                         anchor="w", fg=color, bg=frame["bg"])
            w.pack(side="left", padx=5)
            return w

        def entry(frame, var, width, stretch=False):
            w = tk.Entry(frame, textvariable=var, font=("Helvetica", -16), width=width,
                         bg=FIELD, fg=INK, insertbackground=LIVE, relief="flat",
                         highlightthickness=1, highlightcolor=LIVE, highlightbackground="#41525b")
            w.pack(side="left", padx=4, pady=4, ipady=5, expand=stretch, fill="x")
            return w

        def button(frame, title, action, side="left"):
            w = ttk.Button(frame, text=title, command=action)
            w.pack(side=side, padx=4, pady=3, ipady=4)
            return w

        def choice(frame, value, values, width):
            w = ttk.Combobox(frame, textvariable=value, values=values, state="readonly",
                             width=width, font=("Helvetica", -14))
            w.pack(side="left", ipady=4, padx=4, pady=4)
            return w

        head = line()
        label(head, self.heading, LIVE, 19)
        self.reload = button(head, "Relire le patch", self.refresh, "right")
        self.summary = label(head, "", INK)
        source = line(PANEL)
        choice(source, self.source, SOURCES, 12)
        entry(source, self.selection, 12, True)
        label(source, "Ex. 1-5, 9, 12-18")
        button(source, "Sélection du patch", self.use_selection, "right")
        self.extra_controls(line, label, button, choice)
        target = line(PANEL)
        choice(target, self.mode, self.modes, 23)
        self.destination_fields = []
        for title, var, size in (("Vers U", self.first, 6), ("Canal", self.address, 4),
                                  ("Jusqu’à U", self.last, 6)):
            label(target, title)
            self.destination_fields.append(entry(target, var, size))
        blocked = line(PANEL)
        label(blocked, "Réserves")
        entry(blocked, self.exclusions, 12, True)
        label(blocked, "Ex. 3, 4.1-32, 5.512   ·   Ce lot uniquement")
        footer = tk.Frame(self.win, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(5, 0))
        self.confirm = button(footer, "Appliquer…", self.commit, "right")
        self.check = button(footer, "Vérifier", self.preview, "right")
        self.cancel_button = button(footer, "Annuler l’aperçu", self.cancel, "right")
        self.hint = label(footer, "", INK)
        self.hint.configure(justify="left", wraplength=456, width=1, height=3)
        self.hint.pack_configure(fill="x", expand=True)
        bar = line()
        self.browser = tk.Frame(bar, bg=BG)
        label(self.browser, "Univers du patch", INK)
        self.picker = choice(self.browser, self.region, (), 7)
        self.picker.bind("<<ComboboxSelected>>", self.browse)
        button(self.browser, "Prendre les lignes", lambda: self.pick(False))
        button(self.browser, "Ajouter au lot", lambda: self.pick(True))
        self.legend = label(bar, "", INK)
        self.legend.configure(width=1)
        self.legend.pack_configure(fill="x", expand=True)
        panel = tk.Frame(self.win, bg=PANEL)
        panel.pack(side="bottom", fill="x", pady=(5, 0))
        self.strip = tk.Canvas(panel, bg=PANEL, height=62, highlightthickness=0, width=20)
        self.strip.pack(fill="x")
        self.strip.bind("<Configure>", self.draw)
        self.detail = label(panel, "")
        self.detail.configure(width=1)
        self.detail.pack_configure(fill="x", expand=True)
        middle = tk.Frame(self.win, bg=PANEL)
        middle.pack(fill="both", expand=True)
        ttk.Style(self.win).configure("PatchLot.Treeview", rowheight=29, font=("Helvetica", -14))
        self.build_table(middle)
        self.tree.bind("<<TreeviewSelect>>", self.draw)
        self.tree.tag_configure("moved", foreground=LIVE, background=FIELD)
        self.tree.tag_configure("kept", foreground=DIM, background=PANEL)

    def extra_controls(self, line, label, button, choice):
        pass

    def build_table(self, middle):
        self.tree = table(middle, (
            ("id", "ID", 65), ("mode", "Mode", 113), ("matrix", "Matrice", 108),
            ("old", "Départ", 143), ("new", "Arrivée", 143), ("size", "Canaux", 80),
            ("status", "Opération", 103)),
            style="PatchLot.Treeview", selectmode="browse", height=4)

    def use_selection(self):
        rows = self.patch.selection_rows() if self.patch.ready else []
        if not rows:
            self.say("Choisir des appareils dans le plan de patch.", GOLD)
            return
        self.source.set(SOURCES[0])
        self.selection.set(",".join(str(f.ident) for f in rows))

    def pick(self, extend):
        if self.plan or not self.ready:
            return
        ids = {f.ident for item in self.tree.selection() for f in self.visible[int(item)].rows}
        if not ids:
            self.say("Choisir une ou plusieurs lignes du tableau.", GOLD)
            return
        if self.verb == "MOVESET":
            ids = self.scan.with_siblings(ids)
        try:
            if extend and self.selection.get():
                ids.update(choose(self.scan, self.source.get(), self.selection.get()))
            if len(ids) > 1024:
                raise ValueError("Maximum 1 024 ID. Le lot précédent reste inchangé.")
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.source.set(SOURCES[0])
        self.selection.set(ranges(ids))
        self.say(f"{len(ids)} ID dans le lot. Vérifier les appareils et les univers de destination.", LIVE)

    def browse(self, event=None):
        if self.plan or not self.ready:
            return
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(selectmode="extended")
        self.visible = {}
        self.occupied = 0
        if self.region.get():
            u = int(self.region.get())
            for b in self.scan.groups:
                if b.universe == u:
                    self.occupied |= mask(b.start, b.width)
                    for f in b.rows:
                        self.visible[f.ident] = b
                        self.add_row(f, None)
        self.draw()

    def values(self):
        return tuple(field.get() for field in self.fields)

    def say(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    def enable(self):
        free = not self.pending and not self.asking
        for widget, enabled in ((self.check, free and self.ready),
                                (self.confirm, free and self.ready and self.checked),
                                (self.cancel_button, self.plan and not self.sending()),
                                (self.reload, not self.asking and not self.sending() and not self.proof)):
            widget.state(["!disabled" if enabled else "disabled"])

    @staticmethod
    def location(f):
        span = f"–{f.end:03}" if f.end > f.start else ""
        return f"{f.universe}.{f.start:03}{span}"

    def show_plan(self):
        self.tree.delete(*self.tree.get_children())
        self.strip.delete("all")
        self.detail.configure(text="")
        self.browser.pack_forget()
        self.visible = {}
        if not self.plan:
            if self.ready and self.scan.groups:
                self.browser.pack(side="left", before=self.legend)
                self.legend.configure(text="Matrices entières")
                self.browse()
            else:
                self.legend.configure(text="Les ID, modes et références restent attachés aux projecteurs.")
                self.draw()
            return
        p = self.plan
        self.tree.configure(selectmode="browse")
        self.legend.configure(text=(f"{len(p.changes)} ID à déplacer   ·   {len(p.rows)-len(p.changes)} inchangés"
                                    f"   ·   {len(p.proposed)} univers d’arrivée   ·   Une seule annulation"))
        self.arrivals = {}
        for g in p.rows:
            self.arrivals[g.ident] = g
            self.add_row(self.scan.fixtures[g.ident], g)
        self.tree.selection_set(str(p.changes[0].ident))
        self.tree.see(str(p.changes[0].ident))
        self.draw()

    def add_row(self, f, g):
        cell = self.scan.cells.get(f.ident)
        group = f"{cell.anchor}  +{cell.offset-1}" if cell else "—"
        if f.ident in self.scan.sections:
            b = self.scan.sections[f.ident].dmx_break
            n = b.number if isinstance(b, sceneio.PixelBreak) else b.index
            group = f"{b.anchor}  D{n}"
        target = self.location(g) if g else "—"
        action = ("Déplacer" if f != g else "Garder") if g else "—"
        self.tree.insert("", "end", iid=str(f.ident), values=(
            f.ident, f.mode, group, self.location(f), target, f.end-f.start+1, action),
            tags=("moved" if g and f != g else "kept",))

    def draw(self, event=None):
        self.strip.delete("all")
        selection = self.tree.selection()
        if self.plan and selection:
            g = self.arrivals[int(selection[0])]
            u = g.universe
            layers = ((self.plan.fixed.get(u, 0), "#537289"), (self.plan.reserved.get(u, 0), GOLD),
                      (self.plan.proposed[u], "#2e997c"), (mask(g.start, g.end-g.start+1), LIVE))
            holes = g.end - g.start + 1 - sum(len(v) for v in profiles.parse(g.token).values())
            self.detail.configure(text=f"ID {g.ident}   ·   {self.location(g)}   ·   {holes} trous internes"
                                  "     /     Bleu  fixe     Or  réservé     Vert  lot     Menthe  ID choisi")
        elif self.visible:
            u = int(self.region.get())
            highlight = 0
            for item in selection:
                b = self.visible[int(item)]
                highlight |= mask(b.start, b.width)
            layers = ((self.occupied, "#537289"), (highlight, LIVE))
            free = 512 - self.occupied.bit_count()
            self.detail.configure(text=f"{len(self.visible)} ID   ·   {free} canaux libres avant réserves"
                                  "   ·   Les boutons du tableau alimentent la saisie locale.")
        else:
            self.detail.configure(text="")
            self.strip.create_text(14, 28, anchor="w", fill=DIM, font=("Helvetica", -15),
                                   text="Vérifier un lot pour comparer les adresses et les empreintes.")
            return
        left = 106
        step = (max(640, self.strip.winfo_width()) - left - 16) / 512
        self.strip.create_text(10, 23, text=f"U{u}", anchor="w", fill=INK, font=("Helvetica", -16, "bold"))
        self.strip.create_rectangle(left, 12, left + 512*step, 33, fill=BG, outline="")
        for bits, color in layers:
            # Tracer les intervalles contigus plutôt que 512 rectangles par clic.
            while bits:
                first = (bits & -bits).bit_length() - 1
                run = (bits >> first)
                end = first + (run ^ (run + 1)).bit_length() - 1
                x = left + first * step
                self.strip.create_rectangle(x, 12, max(x+1, left + end*step), 33,
                                            fill=color, outline="", tags="occupancy")
                bits &= ~((1 << end) - 1)
        for index in range(0, 513, 64):
            x = left + index * step
            self.strip.create_line(x, 34, x, 39, fill=DIM)
            self.strip.create_text(x, 49, fill=DIM, font=("Helvetica", -12),
                                   text=str(index or 1))

    def connected(self):
        return (not self.closed and not self.desk.closing and self.session is not None
                and self.session is self.desk.proc and self.session.poll() is None)

    def monitor(self):
        self.watch = None
        if self.closed or self.desk.closing:
            return
        if self.session and not self.connected():
            self.fail("Connexion perdue ou remplacée. Relire le patch.")
        self.watch = self.win.after(300, self.monitor)

    def stop_request(self):
        if self.timer:
            self.win.after_cancel(self.timer)
        self.timer = self.pending = None

    def sending(self):
        return self.pending and self.pending[0] == "PATCHEDIT"

    def expire(self):
        if self.pending:
            self.fail("Résultat inconnu. Relire avant toute autre édition." if self.sending() else
                      "Délai dépassé. Relire le patch.")

    def request(self, verb, cursor=0):
        if not self.connected():
            self.fail("Connexion perdue. Relire le patch.")
            return
        tag = next(TAGS)
        self.pending = (verb, tag, cursor)
        self.timer = self.win.after(12000, self.expire)
        self.enable()
        if verb == "SCENEGET":
            line = f"SCENEGET {tag} {cursor}"
        elif verb == "ROUTES":
            line = f"ROUTES {cursor} {tag}"
        elif verb == "PATCHCHECK":
            line = f"PATCHCHECK {tag} {self.plan.command}"
        else:
            assert verb == "PATCHEDIT"
            line = f"PATCHEDIT {self.scan.revision} {tag} {self.plan.command}"
        self.desk.dispatch(line)

    def discard(self):
        self.plan = self.signature = None
        self.arrivals = {}
        self.checked = False
        self.show_plan()
        self.enable()

    def cancel(self):
        if self.plan and not self.sending():
            self.stop_request()
            self.discard()
            self.say("Aperçu retiré. Aucune écriture.")

    def passive(self):
        """Un rappel ne doit ni enchaîner les lectures ni perdre un accusé."""
        if self.sending() or self.proof:
            return
        if self.pending and self.pending[0] in ("SCENEGET", "ROUTES"):
            self.fail("Lecture interrompue. Relire le patch.")
        else:
            self.cancel()

    def edited(self, *_):
        if self.sending():
            self.say("Lot déjà envoyé. Les saisies suivantes restent locales.", GOLD)
        else:
            self.cancel()

    def fail(self, notice):
        self.stop_request()
        self.session = self.proof = None
        self.ready = False
        self.discard()
        self.scan = Scan()
        self.summary.configure(text="À relire")
        self.say(notice, ERROR)

    def refresh(self, proof=None):
        if self.closed or self.sending():
            return
        self.stop_request()
        self.ready = False
        self.discard()
        self.session = self.desk.proc
        self.scan = Scan()
        self.proof = proof
        self.summary.configure(text="Lecture du patch…")
        self.say(f"{self.action} accepté. Contrôle du patch…" if proof else
                 "Inventaire et contrôle des univers d’entrée…")
        self.request("SCENEGET")

    def read_complete(self):
        scan = self.scan
        if self.proof:
            expected, before, plan = self.proof
            if scan.revision != expected:
                raise ValueError("Lot accepté, spectacle modifié depuis. Relire le patch.")
            if (len(before.fixtures) != len(scan.fixtures) or scan.cells != before.cells
                    or scan.sections != before.sections_after(plan.changes)
                    or scan.imported != before.imported or scan.positions != before.positions
                    or scan.fixtures != {**before.fixtures, **{f.ident: f for f in plan.changes}}):
                raise ValueError("Résultat différent du lot confirmé. Vérifier le patch.")
            self.say(f"{len(plan.changes)} ID {self.result} et relus. Annulation globale disponible.", LIVE)
            self.proof = None
        else:
            self.say(self.instruction)
        self.summary.configure(text=(f"{len(scan.fixtures)} ID   ·   {len(scan.inputs)} univers d’entrée"
                                     f"   ·   Révision {scan.revision}"))
        self.ready = True
        regions = sorted({b.universe for b in scan.groups})
        self.picker.configure(values=regions)
        if not self.region.get() or int(self.region.get()) not in regions:
            self.region.set(str(regions[0]) if regions else "")
        self.show_plan()
        self.enable()

    def proposal(self):
        return prepare(self.scan, *self.signature)

    def preview(self):
        if self.closed or self.asking or self.pending or not self.ready:
            return
        if self.plan:
            self.discard()
        try:
            self.signature = self.values()
            self.plan = self.proposal()
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.show_plan()
        self.say("Vérification du lot par le moteur…", GOLD)
        self.request("PATCHCHECK")

    def confirmation(self, scan, plan):
        targets = sorted(plan.proposed)
        amount = len(plan.changes)
        fixed = len(plan.submitted) - amount
        grouped = (f"{fixed} ID inchangés seront transmis avec leur appareil.\n" if fixed else "")
        return ("Déplacer le lot",
                f"Appliquer le déplacement de {amount} ID sur {len(targets)} univers "
                f"(U{targets[0]} à U{targets[-1]}) ?\n\n"
                f"{grouped}{self.mode.get()}   ·   Révision {scan.revision}\n"
                "Les sorties peuvent changer immédiatement, y compris pendant une lecture. "
                "Vérifier les adresses des appareils et les réglages optiques locaux.\n\n"
                "Cette opération formera une seule entrée d’historique.")

    def commit(self):
        if self.closed or self.pending or self.asking or not self.checked or not self.plan:
            return
        if not self.connected() or self.values() != self.signature:
            self.fail("Contexte différent. Relire le patch.")
            return
        scan, plan = self.scan, self.plan
        self.asking = True
        self.enable()
        try:
            confirmed = messagebox.askyesno(*self.confirmation(scan, plan),
                                            icon="warning", default="no", parent=self.win)
        except tk.TclError:
            # Fermeture de l'application ou du dialogue natif pendant la boucle modale.
            confirmed = False
        finally:
            self.asking = False
            if not self.closed:
                self.enable()
        # Les rappels Tk, révisions et saisies continuent durant le dialogue.
        if self.closed:
            return
        if not confirmed:
            self.cancel()
            return
        if (not self.connected() or not self.ready or self.pending or not self.checked
                or self.plan is not plan or self.scan is not scan or self.values() != self.signature):
            self.fail("La proposition a changé pendant la confirmation. Relire le patch.")
            return
        self.checked = False
        self.say(f"{self.action} envoyé. Attente de l’accusé…", GOLD)
        self.request("PATCHEDIT")

    def accept(self, verb, tag, cursor, words):
        if verb == "SCENEGET":
            after = self.scan.scene(words[3:], cursor)
            self.summary.configure(text=f"{len(self.scan.fixtures)} appareils lus…")
            self.request("SCENEGET" if after else "ROUTES", after)
        elif verb == "ROUTES":
            if words[2] != str(cursor):
                raise ValueError("Page de routes décalée.")
            after = self.scan.routing(words[4:], cursor)
            if after:
                self.request("ROUTES", after)
            else:
                self.read_complete()
        elif verb == "PATCHCHECK":
            if words[3:] == ["READY"] and self.values() == self.signature:
                self.checked = True
                self.say("Lot vérifié. Contrôler l’aperçu puis choisir « Appliquer… ».", LIVE)
            else:
                self.say(" ".join(words[4:])[:180] if words[3:4] == ["INVALID"] and len(words) > 4
                         else "Aperçu refusé. Relire le patch si nécessaire.", ERROR)
            self.enable()
        else:
            revision = self.scan.revision + 1
            if words != ["OK", self.verb, f"count={len(self.plan.submitted)}", f"revision={revision}", f"#{tag}"]:
                raise ValueError("Accusé du lot incomplet. Relire le patch.")
            self.refresh((revision, self.scan, self.plan))

    def receive(self, msg):
        if self.closed or self.desk.closing:
            return False
        words = msg.split()
        if len(words) < 2:
            return False
        status, verb = words[:2]
        if self.pending:
            request, tag, cursor = self.pending
            expected = self.verb if request == "PATCHEDIT" and status == "OK" else request
            idx = (3 if verb == "ROUTES" else -1 if verb == self.verb else 2) if status == "OK" else 2
            if verb == expected and len(words) > idx and words[idx] == f"#{tag}":
                self.stop_request()
                try:
                    if not self.connected():
                        raise ValueError("Connexion remplacée. Relire le patch.")
                    if status != "OK":
                        raise ValueError(" ".join(words[3:])[:170] or "Opération refusée.")
                    if any(ch in msg for ch in "\n\r"):
                        raise ValueError("Réponse du moteur invalide.")
                    self.accept(request, tag, cursor, words)
                except ValueError as exc:
                    self.fail(str(exc))
                return verb not in (self.verb, "PATCHEDIT")
        if verb in ("SCENEGET", "PATCHCHECK", "ROUTES"):
            # Lectures de cette vue déjà annulées ou remplacées. Les autres
            # fenêtres disposent de leurs propres séries de numéros.
            at = 3 if verb == "ROUTES" and status == "OK" else 2
            return (len(words) > at and re.fullmatch(r"#[0-9]{19,20}", words[at]) is not None
                    and int(words[at][1:]) >= 1 << 60)
        if (status == "OK" and verb == self.verb and len(words) == 5
                and re.fullmatch(r"#[0-9]{1,20}", words[4])
                and re.fullmatch(r"revision=[0-9]{1,20}", words[3])):
            # Un ancien accusé n'acquitte jamais l’envoi courant. Le moteur
            # tranchera son éventuel conflit de révision avec le numéro attendu.
            known = self.proof[0] if self.proof else self.scan.revision
            if (known is not None and int(words[3][9:]) <= known
                    and int(words[4][1:]) >= 1 << 60 and self.connected()):
                return True
            if self.sending():
                return False
        if msg.startswith("ERR commande appliquée"):
            self.fail("Opération appliquée, sauvegarde à vérifier. Relire avant de continuer.")
        elif edited(words):
            if self.sending():
                self.fail("Changement pendant l’envoi. Vérifier le résultat en relisant le patch.")
            elif verb in ("UNDO", "REDO", "LOAD", "RESTORE", "RECOVER", "RESUME", "STANDBY"):
                self.refresh()
            elif self.session:
                self.fail("Spectacle modifié. Relire le patch et vérifier le lot.")
        elif self.session and self.scan.revision is not None and msg.startswith("OK page="):
            rev = re.search(r"\brevision=([0-9]{1,20})\b", msg)
            if rev and int(rev[1]) > self.scan.revision and not self.sending():
                self.fail("Nouvelle révision. Relire le patch et vérifier le lot.")
        return False

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop_request()
        if self.watch:
            self.win.after_cancel(self.watch)
        if getattr(self.patch, self.owner_key, None) is self:
            setattr(self.patch, self.owner_key, None)
        self.win.destroy()
