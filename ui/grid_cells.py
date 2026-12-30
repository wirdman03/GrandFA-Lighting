"""Cellules M2/M4/M5 et départs M3 sur demande. Seule la grille applique la proposition."""
from itertools import count, islice
import math
import re
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple

if __package__:
    from . import profiles, sceneio
    from .gdtf_cells import IDENTITY, _checked_matrix
    from .gridview import (BG, PANEL, FIELD, INK, DIM, EDGE, LIVE, GOLD, ERROR,
                           Spread, _button, _caption, _field, _label, _row,
                           map_command, number, watch_write)
    from .patch_bulk import Scan
    from .patchbay import table
else:
    import profiles, sceneio
    from gdtf_cells import IDENTITY, _checked_matrix
    from gridview import (BG, PANEL, FIELD, INK, DIM, EDGE, LIVE, GOLD, ERROR,
                          Spread, _button, _caption, _field, _label, _row,
                          map_command, number, watch_write)
    from patch_bulk import Scan
    from patchbay import table


TAGS = count(1 << 61)
FILE = "Ordre du fichier"
AXES = {"XY": (0, 1), "XZ": (0, 2), "YZ": (1, 2)}
EXACT = "Sélection"
MIXED = "Mixte"
ORDERS = ("Lignes", "Serpentin", "Fichier", EXACT, MIXED)
FILTERS = ("Tous", "RVB", "RVBW", *profiles.ATTRIBUTES)
COLORS = ("#225b51", "#23546f", "#584775", "#764e30", "#26605f", "#475779")
PAGE = 96


class Child(NamedTuple):
    ident: int
    rank: int
    offset: int | None
    name: str
    profile: str
    xyz: tuple | None
    attrs: frozenset
    universe: int
    start: int
    departure: int | None
    direct: sceneio.DmxBreak | None = None


class Matrix(NamedTuple):
    anchor: int
    universe: int
    start: int
    name: str
    common: int | None
    children: tuple
    departures: int

    @property
    def headed(self):
        return self.common is not None and self.departures > 1


class Proposal(NamedTuple):
    points: dict
    children: dict
    boxes: tuple
    width: int
    height: int
    skipped: int
    error_mm: float


def cell_of(scan, ident):
    # M3 identifies independent outputs, not necessarily pixels.
    if ident in scan.cells:
        return scan.cells[ident]
    section = scan.sections.get(ident)
    if section and isinstance(section.dmx_break, sceneio.PixelBreak):
        return section.dmx_break
    return None


def attributes(token):
    attrs = set(profiles.parse(token))
    if profiles.ADDITIVE.intersection(attrs):
        attrs.add("DIM")
    return frozenset(attrs)


def matrices(scan, names=None):
    """Le repère de la cellule est déjà exprimé dans le corps de l'appareil."""
    if not scan.scene_done:
        raise ValueError("Lecture de scène incomplète.")
    # Scan has validated the whole patch across pages. Its groups are
    # sorted by physical address, with a separate block per M4/M5 break.
    # Use the original logical ID order instead, including after MOVESET.
    devices = {}
    for ident, fixture in scan.fixtures.items():
        cell = cell_of(scan, ident)
        if cell is not None:
            devices.setdefault(cell.anchor, []).append((fixture, cell))
    result = {}
    for anchor, rows in devices.items():
        first, head = rows[0]
        common = None
        children = []
        for f, cell in rows:
            matrix = _checked_matrix(cell.matrix_m)
            if isinstance(cell, sceneio.PixelBreak) and cell.is_head:
                common = f.ident
                continue
            if cell.index == 0:
                if matrix != IDENTITY:
                    raise ValueError(f"Repère du commun incohérent sur l’ID {f.ident}.")
                common = f.ident
                continue
            if not cell.name.isprintable() or len(cell.name) > 256:
                raise ValueError(f"Nom de cellule incorrect sur l’ID {f.ident}.")
            departure = cell.number if isinstance(cell, sceneio.PixelBreak) else None
            # M5 block 1 is the common head. Pixel ranks on screen start
            # at one before filtering, like M2 with an explicit common.
            rank = cell.index - 1 if isinstance(cell, sceneio.PixelBreak) and cell.headed else cell.index
            children.append(Child(f.ident, rank, cell.offset, cell.name, f.token,
                                  matrix[3], attributes(f.token), f.universe, f.start, departure))
        if not children:
            raise ValueError(f"Matrice sans bloc individuel à l’ID {anchor}.")
        name = (names or {}).get(anchor, "")
        total = head.total if isinstance(head, sceneio.PixelBreak) else 1
        result[anchor] = Matrix(anchor, first.universe, first.start-head.offset+1,
                                name, common, tuple(children), total)
    return dict(sorted(result.items()))


def anchors(text):
    if not isinstance(text, str) or len(text) > 8192 or not re.fullmatch(
            r"[0-9]+(?:(?: +| *, *)[0-9]+)*", text.strip(" ")):
        raise ValueError("Indiquer les ID d’ancre dans l’ordre souhaité, par exemple 101, 201.")
    ids = tuple(number(k, "ID d’ancre", 1) for k in re.split(r"[ ,]+", text.strip(" ")))
    if len(ids) > 1024:
        raise ValueError("Maximum 1 024 appareils.")
    if len(ids) != len(set(ids)):
        raise ValueError("Une ancre est présente plusieurs fois.")
    return ids


def requirements(attribute):
    if attribute not in FILTERS:
        raise ValueError("Choisir un filtre d’attribut.")
    return {"Tous": (), "RVB": ("R", "G", "B"), "RVBW": ("R", "G", "B", "W")}.get(attribute, (attribute,))


def selected(catalog, keys, attribute):
    required = requirements(attribute)
    result, total = [], 0
    for key in keys:
        if key not in catalog:
            raise ValueError(f"Ancre {key} absente. Choisir la première ligne d’une matrice M2, M4 ou M5.")
        device = catalog[key]
        kept = tuple(child for child in device.children if child.attrs.issuperset(required))
        if not kept:
            raise ValueError(f"Ancre {key} sans enfant compatible avec « {attribute} ». Revoir le filtre ou le lot.")
        total += len(kept)
        if total > 1024:
            raise ValueError("Plus de 1 024 cellules après filtrage. Réduire le nombre d’ancres.")
        result.append((device, kept))
    if not result:
        raise ValueError("Choisir au moins une matrice.")
    return result


def microns(raw, title, zero=False):
    """Champs en millimètres, au millième près, sans notation scientifique."""
    match = re.fullmatch(r"([0-9]{1,7})(?:[.,]([0-9]{1,3}))?", raw.strip(" "))
    value = int(match[1])*1000+int((match[2] or "").ljust(3, "0")) if match else -1
    if not (0 if zero else 1) <= value <= 1000000000:
        minimum = "0" if zero else "0,001"
        raise ValueError(f"{title} entre {minimum} et 1 000 000 mm, avec trois décimales au maximum.")
    return value


def fmt(value):
    return f"{value:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def steps(group, axis):
    values = [child.xyz[axis] for child in group]
    if any(not math.isfinite(x) or abs(x) > 100000 for x in values):
        raise ValueError("Coordonnée locale hors plage (±100 km). Vérifier la scène ou choisir l’ordre du fichier.")
    return values


def estimate(devices, projection, tolerance):
    """Écart adjacent minimal par axe, indicatif en présence de creux ou de bruit."""
    if projection not in AXES:
        raise ValueError("Choisir une projection locale pour estimer les pas.")
    limit = 2*microns(tolerance, "Tolérance", True)
    result = []
    for axis in AXES[projection]:
        best = None
        for _, children in devices:
            values = sorted(steps(children, axis))
            for lo, hi in zip(values, values[1:]):
                delta = round((hi-lo)*1000000)
                if limit < delta <= 1000000000 and (best is None or delta < best):
                    best = delta
        result.append(None if best is None else fmt(best/1000))
    return tuple(result)


def projected(group, axis, step, tolerance):
    values = steps(group, axis)
    origin = min(values)
    indices, error = [], 0.
    for value, child in zip(values, group):
        shift = (value - origin)*1000000
        index = math.floor(shift/step+.5)
        if index > 65535:
            raise ValueError(f"ID {child.ident} au-delà de la case 65 535 en {'XYZ'[axis]}. Augmenter le pas.")
        delta = abs(shift-index*step)
        # Une marge inférieure au millionième de mm couvre la soustraction
        # de deux translations binaires et leur remise à l’échelle.
        if delta > tolerance+.0001:
            raise ValueError(f"ID {child.ident}, axe {'XYZ'[axis]} hors tolérance. "
                             f"Écart de {delta/1000:.6g} mm. Vérifier les pas ou l’ordre du fichier.")
        indices.append(index)
        error = max(error, delta)
    return indices, error/1000


def _direct_group(scan, part):
    """Freeze the whole validated M3, even if only one departure is selected."""
    group = []
    for n in range(part.count):
        ident = part.anchor + n
        fixture = scan.fixtures.get(ident)
        row = scan.sections.get(ident)
        section = row and row.dmx_break
        if (not fixture or fixture.ident != ident or not isinstance(section, sceneio.DmxBreak)
                or (section.anchor, section.index, section.count) != (part.anchor, n+1, part.count)
                or (row.ident, row.universe, row.address, row.profile)
                != (ident, fixture.universe, fixture.start, fixture.token)):
            raise ValueError(f"Départs M3 incohérents pour l’ancre {part.anchor}. Relire les matrices.")
        group.append(row)
    return tuple(group)


def mixed_devices(catalog, scan, active, attribute, include_m3=False):
    """One tile per active head, single fixture, opted-in M3 ID or active matrix."""
    required = requirements(attribute)
    if not scan.scene_done or not 1 <= len(active) <= 1024:
        raise ValueError("Mixte exige un patch complet et de 1 à 1 024 ID actifs.")
    tiles, support, seen, size = {}, {}, set(), 0
    for ident, point in active:
        if type(ident) is not int or ident not in scan.fixtures or ident in seen:
            raise ValueError("ID absent ou répété dans la sélection mixte.")
        if (not isinstance(point, tuple) or len(point) != 3
                or any(type(v) is not int or not 0 <= v <= 65535 for v in point)):
            raise ValueError(f"Position active de l’ID {ident} invalide.")
        seen.add(ident)
        f = scan.fixtures[ident]
        cell = cell_of(scan, ident)
        direct = None
        if cell is None and ident in scan.sections:
            direct = scan.sections[ident].dmx_break
            if not isinstance(direct, sceneio.DmxBreak):
                raise ValueError(f"Départ inconnu à l’ID {ident}. Relire les matrices.")
            if include_m3 is not True:
                raise ValueError(f"ID {ident} sur un départ M3. Cocher « Départs M3 isolés » "
                                 "ou retirer cet ID de la sélection.")
            direct.check(ident)
            if direct.anchor not in support:
                support[direct.anchor] = _direct_group(scan, direct)
        matrix = catalog.get(cell.anchor) if cell else None
        if cell and not matrix:
            raise ValueError(f"Matrice incomplète pour l’ID {ident}. Relire le patch.")
        attrs = attributes(f.token)
        if not attrs.issuperset(required):
            raise ValueError(f"ID {ident} incompatible avec « {attribute} ». Aucun ID ne sera retiré.")
        if matrix and matrix.anchor not in support:
            # Keep the common profile too, even when the active pixels all
            # belong to another break and the head has no projected tile.
            head = scan.fixtures.get(matrix.common)
            support[matrix.anchor] = matrix, head, cell_of(scan, matrix.common)
        if direct:
            # The patch anchor identifies the body, not a common control.
            # Never read a local pose as a pitch, rank or relative pixel offset.
            key = ("direct", ident)
            role = f"M3 D{direct.index}"
            item = Child(ident, 0, None, role, f.token, None, attrs, f.universe, f.start, direct.index, direct)
            tile = Matrix(ident, f.universe, f.start, role, None, (item,), 1)
        elif matrix and ident != matrix.common:
            # Reserve the full pixel footprint before selecting. Filter changes
            # must not shift the remaining IDs or close edge gaps in mixed mode.
            key = ("pixels", matrix.anchor)
            if key in tiles:
                continue
            tile = matrix
        else:
            key = ("control", ident)
            role = ("Tête" if matrix.headed else "Commun") if matrix else "Simple"
            item = Child(ident, 0, cell.offset if cell else 1, role, f.token, None, attrs, f.universe, f.start,
                         1 if matrix and matrix.headed else None)
            tile = Matrix(ident, f.universe, f.start, role, ident if matrix else None, (item,), 1)
        size += len(tile.children)
        if size > 1024:
            raise ValueError("Plus de 1 024 emplacements à projeter, pixels absents compris. Réduire le lot.")
        tiles[key] = tile
    return tuple(tiles.values()), tuple(support.values())


def mixed(catalog, scan, active, target, projection, step_h, step_v, tolerance, width,
          panels, gap, invert_h, invert_v, attribute, include_m3=False):
    tiles, support = mixed_devices(catalog, scan, active, attribute, include_m3)
    plane = number(target.strip(), "Plan Z") if target.strip() else None
    plan = _place([(t, t.children) for t in tiles], projection, step_h, step_v, tolerance,
                  width, panels, gap, invert_h, invert_v)
    if any(i not in plan.points for i, _ in active):
        raise ValueError("ID absent de la projection mixte. Relire le patch.")
    points = {i: (*plan.points[i][:2], xyz[2] if plane is None else plane) for i, xyz in active}
    members = {i: plan.children[i] for i in points}
    return (plan._replace(points=points, children=members, skipped=len(plan.points)-len(points)),
            (tiles, support))


def _place(devices, projection, step_h, step_v, tolerance, width, panels, gap, invert_h, invert_v):
    per_row = number(panels.strip(), "Appareils par rangée", 1, 1024) if panels.strip() else len(devices)
    border = number(gap.strip(), "Espace")
    if projection == FILE:
        cols = number(width.strip(), "Largeur de lecture", 1, 1024)
    elif projection in AXES:
        sh, sv = microns(step_h, "Pas horizontal"), microns(step_v, "Pas vertical")
        slack = microns(tolerance, "Tolérance", True)
        if 2*slack >= min(sh, sv):
            raise ValueError("La tolérance doit rester strictement inférieure à la moitié de chaque pas.")
        ah, av = AXES[projection]
    else:
        raise ValueError("Choisir le plan XY, XZ, YZ ou l’ordre du fichier.")
    x = y = line = right = bottom = skipped = 0
    largest = 0.
    taken, points, children, boxes = {}, {}, {}, []
    for n, (device, subset) in enumerate(devices):
        if n and not n % per_row:
            x, y, line = 0, y+line+border, 0
        skipped += len(device.children)-len(subset)
        if subset[0].xyz is None:
            xs = ys = [0]
        elif projection == FILE:
            xs = [i % cols for i in range(len(subset))]
            ys = [i // cols for i in range(len(subset))]
        else:
            xs, eh = projected(subset, ah, sh, slack)
            ys, ev = projected(subset, av, sv, slack)
            largest = max(largest, eh, ev)
        w, h = max(xs)+1, max(ys)+1
        if x+w > 65536 or y+h > 65536:
            raise ValueError(f"La matrice {device.anchor} déborde de la grille. Réduire les écarts ou changer de rangée.")
        boxes.append((device.anchor, x, y, w, h))
        for child, a, b in zip(subset, xs, ys):
            p = x+(w-1-a if invert_h else a), y+(h-1-b if invert_v else b), 0
            if p in taken:
                raise ValueError(f"ID {taken[p]} et {child.ident} dans la même case en {projection}. "
                                 "Vérifier les pas, changer de plan ou choisir l’ordre du fichier.")
            if child.ident in points:
                raise ValueError(f"ID {child.ident} présent dans deux blocs de grille.")
            taken[p] = child.ident
            points[child.ident] = p
            children[child.ident] = device.anchor, child
        line, right, bottom = max(line, h), max(right, x+w), max(bottom, y+h)
        x += w+border
    return Proposal(points, children, tuple(boxes), right, bottom, skipped, largest)


def prepare(catalog, text, projection, step_h, step_v, tolerance, width, panels, gap,
            invert_h, invert_v, attribute, order, selection=()):
    """Un rectangle par appareil, sans interprétation de sa pose mondiale."""
    devices = selected(catalog, anchors(text), attribute)
    if order not in ORDERS or order == MIXED:
        raise ValueError("Choisir un ordre de parcours de cellules.")
    plan = _place(devices, projection, step_h, step_v, tolerance, width, panels, gap, invert_h, invert_v)
    points, children, skipped = plan.points, plan.children, plan.skipped
    if order == EXACT:
        # Place the full compatible geometry first. Removing an edge or
        # reversing the active IDs must not compress or reflect the matrix.
        ids = tuple(islice(selection, 1025))
        if not 1 <= len(ids) <= 1024:
            raise ValueError("Le parcours Sélection exige de 1 à 1 024 ID actifs.")
        for ident in ids:
            if type(ident) is int and ident in catalog and catalog[ident].headed:
                raise ValueError(f"ID {ident} de tête commune. Retirer la tête de la sélection ou choisir un parcours complet.")
            if type(ident) is not int or ident not in points:
                raise ValueError(f"ID {ident} hors des cellules retenues. Vérifier les ancres, le filtre et les communs.")
        if len(set(ids)) != len(ids):
            raise ValueError("ID répété dans la sélection active.")
        active = {children[i][0] for i in ids}
        for device, _ in devices:
            if device.anchor not in active:
                raise ValueError(f"Ancre {device.anchor} sans cellule sélectionnée. Reprendre la sélection en cours.")
        skipped += len(points)-len(ids)
        points = {i: points[i] for i in ids}
        children = {i: children[i] for i in ids}
    elif order != "Fichier":
        def rank(item):
            a, b, _ = item[1]
            return b, -a if order == "Serpentin" and b % 2 else a
        points = dict(sorted(points.items(), key=rank))
    return plan._replace(points=points, children=children, skipped=skipped)


def coord(value):
    """Affichage en mm sans produire de très grandes chaînes de caractères."""
    return fmt(value*1000) if abs(value) <= 100000 else "hors plage"


def compact(name, maximum=72):
    text = "".join(ch if ch.isprintable() else " " for ch in name).strip()
    return text if len(text) <= maximum else text[:maximum-1]+"…"


class GridCells:
    """Aucune écriture depuis la fenêtre. Le propriétaire garde le verrou de la grille."""

    def __init__(self, owner):
        self.owner = owner
        self.win = win = tk.Toplevel(owner.win, bg=BG, padx=10, pady=7)
        win.title("GrandFA   /   Cellules de la grille")
        win.geometry("978x608")
        win.minsize(904, 570)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _: self.cancel())
        self.closed = self.ready = self.asking = self.submitting = False
        self.view = self.session = self.pending = self.timer = self.redraw = None
        self.plan = self.signature = self.command = self.scan = self.support = None
        self.catalog = {}
        self.names = {}
        self.page = 0
        self.detail_mode = False
        self.geometry = None
        self.anchors = tk.StringVar(win)
        self.projection = tk.StringVar(win, "XY")
        self.step_h, self.step_v = tk.StringVar(win, "100"), tk.StringVar(win, "100")
        self.tolerance = tk.StringVar(win, "1")
        self.width = tk.StringVar(win, "16")
        self.panels, self.gap = tk.StringVar(win), tk.StringVar(win, "0")
        self.invert_h = tk.BooleanVar(win)
        self.invert_v = tk.BooleanVar(win)
        attr = owner.attribute.get()
        self.filter = tk.StringVar(win, attr if attr in profiles.ATTRIBUTES else "DIM")
        self.order = tk.StringVar(win, ORDERS[0])
        self.target_z = tk.StringVar(win)
        self.include_m3 = tk.BooleanVar(win, False)
        self.m3_ids = ()
        self.fields = (self.anchors, self.projection, self.step_h, self.step_v, self.tolerance,
                       self.width, self.panels, self.gap, self.invert_h, self.invert_v,
                       self.filter, self.order)
        self.build()
        for v in (*self.fields, self.target_z, self.include_m3):
            watch_write(win, v, self.edited)
        self.enable()

    def build(self):
        line = _row(self.win, (0, 3))
        _caption(line, "CELLULES   /   GRILLE", LIVE)
        self.state = _label(line, "", GOLD, 14, width=1, anchor="w")
        self.reload = ttk.Button(line, text="Relire les matrices", command=self.refresh, width=0)
        self.reload.pack(side="right", padx=5, ipady=3)
        ttk.Button(line, text="Fermer", command=self.close, width=0).pack(side="right", ipady=3)
        self.state.pack(side="left", padx=8, fill="x", expand=True)

        line = _row(self.win, 2)
        self.anchor_bar = tk.Frame(line, bg=BG)
        self.mixed_bar = tk.Frame(line, bg=BG)
        self.anchor_bar.pack(side="left", fill="x", expand=True)
        _caption(self.mixed_bar, "ID actifs", LIVE)
        self.m3_check = ttk.Checkbutton(self.mixed_bar, text="Départs M3 isolés", variable=self.include_m3)
        self.m3_check.pack(side="left", padx=(1, 10), fill="y")
        _caption(self.mixed_bar, "Z cible")
        self.z_input = _field(self.mixed_bar, self.target_z, 6)
        self.z_input.bind("<Return>", lambda _: self.preview())
        _caption(self.mixed_bar, "Vide = Z conservés")
        filters = tk.Frame(line, bg=BG)
        filters.pack(side="right")
        line = self.anchor_bar
        _caption(line, "Ancres")
        self.source = _field(line, self.anchors, 14, stretch=True)
        self.source.bind("<Return>", lambda _: self.preview())
        self.take_current = _button(line, "Sélection en cours", self.use_selection)
        self.take_all = _button(line, "Toutes", lambda: self.include(self.catalog))
        _button(line, "Effacer", lambda: self.anchors.set(""))
        _caption(filters, "Filtre", LIVE)
        _field(filters, self.filter, 10, FILTERS, edit=False)

        line = _row(self.win, 2)
        _caption(line, "Plan")
        _field(line, self.projection, 17, (*AXES, FILE), edit=False)
        _caption(line, "Pas H")
        self.fh = _field(line, self.step_h, 6)
        _caption(line, "V")
        self.fv = _field(line, self.step_v, 6)
        _caption(line, "Tol.")
        self.ft = _field(line, self.tolerance, 6)
        _caption(line, "mm")
        self.estimate_button = _button(line, "Estimer", self.suggest)
        _caption(line, "Largeur")
        self.fw = _field(line, self.width, 4)

        line = _row(self.win, 2)
        self.per_label = _label(line, "Appareils par rangée", DIM)
        self.per_label.pack(side="left", padx=(0, 5))
        _field(line, self.panels, 4)
        _caption(line, "Écart")
        _field(line, self.gap, 5)
        for name, var in (("Inverser H", self.invert_h), ("Inverser V", self.invert_v)):
            ttk.Checkbutton(line, text=name, variable=var).pack(side="left", padx=5)
        _caption(line, "Parcours")
        _field(line, self.order, 11, ORDERS, edit=False, stretch=True)

        foot = tk.Frame(self.win, bg=BG)
        foot.pack(side="bottom", fill="x", pady=(4, 0))
        actions = tk.Frame(foot, bg=BG)
        actions.pack(side="right")
        self.cancel_button = _button(actions, "Annuler", self.cancel)
        self.check = _button(actions, "Aperçu", self.preview)
        self.confirm = _button(actions, "Sélectionner…", self.commit)
        self.hint = _label(foot, color=DIM, width=1, height=3, anchor="w", justify="left", wraplength=490)
        self.hint.pack(fill="x", expand=True, padx=(0, 6))
        self.photo = _label(self.win, color=DIM, width=1, anchor="w", padx=7, pady=2)
        self.detail = _label(self.win, color=INK, width=1, anchor="w", padx=7, pady=2)
        for info in self.photo, self.detail:
            info.configure(bg=PANEL)
            info.pack(side="bottom", fill="x")
        body = _row(self.win, 1)
        body.pack_configure(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=2)
        body.columnconfigure(1, weight=3)
        self.tabs = ttk.Notebook(body)
        self.tabs.grid(row=0, column=0, sticky="nsew", padx=(0,6))
        self.inventory = tk.Frame(self.tabs, bg=BG)
        self.results = tk.Frame(self.tabs, bg=BG)
        self.tabs.add(self.inventory, text="Appareils")
        self.tabs.add(self.results, text="Cellules retenues", state="disabled")
        self.tabs.bind("<<NotebookTabChanged>>", self.inspect)
        controls = _row(self.inventory, 2)
        self.back = _button(controls, "‹", lambda: self.turn(-1))
        self.page_title = _label(controls, "0 / 0", size=12, width=9)
        self.page_title.pack(side="left", padx=1)
        self.next = _button(controls, "›", lambda: self.turn(1))
        self.use = _button(controls, "Prendre", self.pick, stretch=True)
        self.add = _button(controls, "Ajouter", lambda: self.pick(True), stretch=True)
        style = ttk.Style(self.win)
        style.configure("Cells.Treeview", rowheight=27, font=("Helvetica",-13))
        style.configure("Cells.Treeview.Heading", font=("Helvetica",-12,"bold"))
        self.devices = table(self.inventory, (
            ("anchor","Ancre",61), ("address","Base 1",81), ("common","Commun",76),
            ("count","Blocs",56), ("name","Appareil",115)),
            style="Cells.Treeview", height=4, selectmode="extended")
        self.devices.bind("<Double-Button-1>", lambda _: self.pick(True))
        self.devices.bind("<<TreeviewSelect>>", self.inspect)
        self.devices.tag_configure("in", background="#215043", foreground=INK)
        self.children = table(self.results, (
            ("rank","Ordre",60), ("anchor","Ancre",60), ("id","ID",58),
            ("xml","Rang",75), ("x","X",62), ("y","Y",62)),
            style="Cells.Treeview", height=4, selectmode="browse")
        self.children.bind("<<TreeviewSelect>>", self.inspect)

        stage = tk.Frame(body, bg=PANEL, padx=4, pady=4)
        stage.grid(row=0, column=1, sticky="nsew")
        title = tk.Frame(stage, bg=PANEL)
        title.pack(fill="x")
        self.zoom = ttk.Button(title, text="Gros plan", width=0, command=self.toggle)
        self.zoom.pack(side="right", ipady=3)
        self.summary = _label(title, width=1, anchor="w")
        self.summary.pack(side="left", fill="x", expand=True, padx=3)
        frame = tk.Frame(stage, bg=PANEL)
        frame.pack(fill="both", expand=True, pady=(4,0))
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(frame, bg=FIELD, highlightthickness=0, width=345, height=137)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=self.canvas.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self.canvas.xview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.canvas.bind("<Configure>", self.queue_draw)
        self.canvas.bind("<Button-1>", self.point)
        self.legend = _label(stage, width=1, size=12, color=DIM, anchor="w")
        self.legend.pack(fill="x", pady=(4,0))

    def say(self, text, color=DIM):
        if not self.closed:
            self.hint.configure(text=text, fg=color)

    @property
    def mixed(self):
        return self.order.get() == MIXED

    def mode(self):
        if self.mixed:
            self.anchor_bar.pack_forget()
            self.mixed_bar.pack(side="left", fill="x", expand=True)
        else:
            if self.include_m3.get():
                self.include_m3.set(False)
            self.mixed_bar.pack_forget()
            self.anchor_bar.pack(side="left", fill="x", expand=True)
        self.per_label.configure(text="Blocs par rangée" if self.mixed else "Appareils par rangée")
        if self.scan and self.scan.scene_done and self.view:
            self.ready = bool(self.catalog or self.mixed and self.view.points)

    def enable(self):
        if self.closed:
            return
        active = self.ready and not self.asking
        file_mode = self.projection.get() == FILE
        for widget, can in ((self.fh, not file_mode), (self.fv, not file_mode), (self.ft, not file_mode),
                            (self.fw, file_mode), (self.reload, not self.asking), (self.use, active and not self.mixed),
                            (self.add, active and not self.mixed), (self.take_current, active), (self.take_all, active),
                            (self.back, active and self.page > 0),
                            (self.next, active and (self.page+1)*PAGE < len(self.catalog)),
                            (self.estimate_button, active and not file_mode), (self.check, active),
                            (self.confirm, active and self.plan is not None),
                            (self.m3_check, active and self.mixed and bool(self.m3_ids)),
                            (self.cancel_button, self.pending is not None or self.plan is not None or self.include_m3.get()),
                            (self.zoom, self.plan is not None)):
            widget.state(["!disabled" if can else "disabled"])

    def stop(self):
        if self.timer:
            self.win.after_cancel(self.timer)
        self.timer = self.pending = None

    def context(self):
        view, session = self.owner.cells_context()
        if self.owner.cells is not self or self.view is not view or self.session is not session:
            raise ValueError("Grille ou moteur remplacé. Relire les matrices.")

    def invalidate(self, message):
        if self.closed or self.submitting:
            return
        self.stop()
        self.ready = False
        self.session = self.view = self.scan = None
        self.catalog.clear()
        self.names.clear()
        self.m3_ids = ()
        if self.include_m3.get():
            self.include_m3.set(False)
        self.page = 0
        self.anchors.set("")
        self.discard()
        self.show_page()
        self.state.configure(text="À relire", fg=GOLD)
        self.say(message, GOLD)

    def refresh(self):
        if self.closed:
            return
        if self.asking:
            self.cancel()
            return
        self.invalidate("Lecture du patch…")
        try:
            self.view, self.session = self.owner.cells_context()
            self.scan = Scan(revision=self.view.revision)
            self.request(0)
        except ValueError as exc:
            self.invalidate(str(exc))

    def request(self, cursor):
        self.context()
        tag = next(TAGS)
        if tag >= 1 << 62:
            raise ValueError("Numéros de lecture épuisés. Rouvrir le pupitre.")
        self.pending = tag, cursor
        self.state.configure(text=f"Lecture des matrices   ·   {len(self.scan.fixtures)} ID lus", fg=GOLD)
        self.timer = self.win.after(7000, self.expire)
        self.enable()
        self.owner.desk.dispatch(f"SCENEGET {tag} {cursor}")

    def expire(self):
        self.invalidate("Délai de lecture dépassé. Relire les matrices.")

    def receive(self, msg):
        if self.closed or not self.pending:
            return False
        tag, cursor = self.pending
        words = msg.split()
        if words[1:3] != ["SCENEGET",f"#{tag}"]:
            return False
        self.stop()
        try:
            self.context()
            if words[0] != "OK" or "\r" in msg or "\n" in msg:
                raise ValueError("Page de scène refusée. Vérifier le patch et la révision.")
            if words[-1] != f"revision={self.view.revision}":
                raise ValueError("Révision absente ou modifiée. Actualiser la grille, puis relire les matrices.")
            after = self.scan.scene(words[3:], cursor)
            for row in words[4:-1]:
                ident = int(row.partition(":")[0])
                cell = cell_of(self.scan, ident)
                if cell and cell.anchor == ident:
                    physical = self.scan.sections.get(ident) or sceneio.decode_entry(row)
                    self.names[ident] = compact(physical.name or physical.mode)
            if after:
                self.request(after)
            else:
                self.loaded()
        except (KeyError, ValueError, OverflowError) as exc:
            self.invalidate(str(exc))
        return True

    def loaded(self):
        self.catalog = matrices(self.scan, self.names)
        self.m3_ids = tuple(i for i in self.view.points if i in self.scan.sections
                            and isinstance(self.scan.sections[i].dmx_break, sceneio.DmxBreak))
        self.mode()
        self.state.configure(text=("AVEUGLE" if self.view.blind else "DIRECT")
                             +f"   ·   {len(self.catalog)} matrices   ·   Révision {self.view.revision}", fg=LIVE)
        self.show_page()
        if self.mixed:
            self.mixed_hint()
            return
        if not self.catalog:
            self.say("Aucune matrice M2, M4 ou M5. Pour les ID simples ou les départs M3 sélectionnés, choisir Mixte.", GOLD)
            return
        current = self.current_ids()
        if 1 <= len(current) <= 1024:
            self.include(current)
            self.say("Ancres reprises. Sélection conserve les pixels actifs. "
                     "Mixte garde aussi les têtes et les appareils simples sélectionnés.")
        else:
            self.say("Choisir des appareils puis « Prendre ». Pour reprendre les seuls ID actifs, choisir Mixte.")
        if self.m3_ids:
            self.say("Départs M3 exclus de la liste des matrices. Pour les garder, choisir Mixte "
                     "et cocher « Départs M3 isolés ».", GOLD)

    def current_ids(self):
        return tuple(dict.fromkeys(cell.anchor for i in self.view.points if (cell := cell_of(self.scan, i))))

    def use_selection(self):
        if self.ready:
            self.include(self.current_ids())

    def include(self, ids, append=False):
        if self.closed or self.asking or not self.ready or self.mixed:
            return False
        if self.plan:
            self.discard()
        try:
            chosen = tuple(islice(ids, 1025))
            if not chosen or len(chosen) > 1024:
                raise ValueError("Choisir de 1 à 1 024 appareils matriciels.")
            if any(type(i) is not int or i not in self.catalog for i in chosen):
                raise ValueError("Une ancre est inconnue. Vérifier les lignes sélectionnées.")
            previous = anchors(self.anchors.get()) if append and self.anchors.get() else ()
            result = tuple(dict.fromkeys((*previous, *chosen)))
            if len(result) > 1024:
                raise ValueError("La liste dépasserait 1 024 ancres.")
            self.anchors.set(", ".join(map(str, result)))
            title = "Une ancre" if len(result) == 1 else f"{len(result)} ancres dans l’ordre de saisie"
            self.say(f"{title}. Le commun est toujours exclu.")
            return True
        except (ValueError, TypeError) as exc:
            self.say(str(exc), ERROR)
            return False

    def pick(self, append=False):
        self.include((int(s) for s in self.devices.selection()), append)

    def show_page(self):
        self.devices.delete(*self.devices.get_children())
        start = self.page*PAGE
        self.page_title.configure(text=f"{int(bool(self.catalog))+self.page} / {(len(self.catalog)+PAGE-1)//PAGE}")
        for key in islice(self.catalog, start, start+PAGE):
            m = self.catalog[key]
            prefix = f"{m.departures} dép. · " if m.departures > 1 else ""
            self.devices.insert("", "end", iid=str(key), values=(
                key, f"{m.universe}.{m.start:03}", m.common or "—", len(m.children), prefix+(m.name or "—")))
        if rows := self.devices.get_children():
            self.devices.selection_set(rows[0])
            self.devices.focus(rows[0])
        self.mark_devices()
        self.inspect()
        self.enable()

    def mark_devices(self):
        try:
            ids = set(anchors(self.anchors.get()))
        except ValueError:
            ids = set()
        for row in self.devices.get_children():
            self.devices.item(row, tags=("in",) if int(row) in ids else ())

    def turn(self, delta):
        if 0 <= (self.page+delta)*PAGE < len(self.catalog):
            self.page += delta
            self.show_page()

    def values(self):
        if self.mixed:
            return (tuple(islice(self.view.points.items(), 1025)), self.target_z.get(),
                    *(var.get() for var in self.fields[1:-1]), self.include_m3.get())
        current = tuple(islice(self.view.points, 1025)) if self.view and self.order.get() == EXACT else ()
        return tuple(v.get() for v in self.fields) + (current,)

    def make(self, signature):
        if self.mixed:
            if self.scan.revision != self.view.revision:
                raise ValueError("Révision du patch modifiée. Relire les matrices.")
            plan, support = mixed(self.catalog, self.scan, *signature)
            if tuple(i for i, (_, child) in plan.children.items() if child.direct) != self.m3_ids:
                raise ValueError("Départs M3 modifiés. Relire les matrices.")
            return plan, support
        plan = prepare(self.catalog, *signature)
        return plan, tuple(self.catalog[box[0]] for box in plan.boxes)

    def m3_count(self):
        n = len(self.m3_ids)
        return f"{n} départ{'s' if n > 1 else ''} M3"

    def mixed_hint(self):
        if self.m3_ids:
            state = "Une case par ID, sans géométrie déduite." if self.include_m3.get() else (
                "Cocher « Départs M3 isolés » pour une case par ID.")
            self.say(f"{self.m3_count()} dans la sélection. {state} "
                     "Ordre conservé. Z vide conserve les plans.", GOLD)
        else:
            self.say("Mixte conserve tous les ID actifs dans leur ordre. Têtes et appareils simples ont chacun "
                     "une case logique. Z vide garde le plan de chaque ID.", GOLD)

    def edited(self, *args):
        if self.closed:
            return
        if self.plan:
            self.discard()
            self.say("Proposition modifiée. Relire l’aperçu avant de sélectionner.", GOLD)
        if args and args[0] == str(self.order):
            self.mode()
            self.inspect()
            self.queue_draw()
        if self.mixed and self.ready:
            self.mixed_hint()
        elif self.order.get() == EXACT and self.ready:
            self.say("Le parcours Sélection conserve les pixels actifs dans leur ordre. "
                     "Choisir Mixte pour garder les têtes et les appareils simples.", GOLD)
        elif args and args[0] == str(self.order) and self.scan and self.scan.scene_done:
            self.say("Tous les pixels compatibles seront retenus. Têtes et appareils simples exclus."
                     if self.ready else "Aucune matrice. Choisir Mixte pour les ID simples déjà actifs.", GOLD)
        self.mark_devices()
        self.enable()

    def suggest(self):
        if not self.ready or self.asking:
            return
        try:
            self.context()
            if self.mixed:
                tiles, _ = mixed_devices(self.catalog, self.scan, self.values()[0], self.filter.get(),
                                         self.include_m3.get())
                devices = [(m, m.children) for m in tiles if m.children[0].rank]
            else:
                devices = selected(self.catalog, anchors(self.anchors.get()), self.filter.get())
            sh, sv = estimate(devices, self.projection.get(), self.tolerance.get())
            if sh is None and sv is None:
                raise ValueError("Aucun intervalle exploitable. Vérifier la tolérance ou utiliser l’ordre du fichier.")
            if sh is not None:
                self.step_h.set(sh)
            if sv is not None:
                self.step_v.set(sv)
            label = "H et V" if sh and sv else "H seul" if sh else "V seul"
            basis = "matrices entières" if self.mixed else "cellules filtrées"
            self.say(f"Pas estimé sur {label} par le plus petit intervalle des {basis}. Vérifier les valeurs.", GOLD)
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def cancel(self):
        if self.closed:
            return
        if self.pending:
            self.invalidate("Lecture interrompue. Relire les matrices.")
        elif self.plan or self.include_m3.get():
            self.discard()
            if self.include_m3.get():
                self.include_m3.set(False)
            self.say("Proposition retirée. La grille reste inchangée.")

    def discard(self):
        self.plan = self.signature = self.command = self.geometry = self.support = None
        self.tabs.select(self.inventory)
        self.tabs.tab(self.results, state="disabled")
        self.children.delete(*self.children.get_children())
        self.summary.configure(text="Implantation locale")
        self.legend.configure(text="Chaque rectangle correspond à une ancre.")
        self.queue_draw()
        self.inspect()
        self.enable()

    def preview(self):
        if self.closed or not self.ready or self.asking:
            return False
        self.discard()
        try:
            self.context()
            signature = self.values()
            plan, support = self.make(signature)
            if (tuple(plan.points.items()) == tuple(self.view.points.items())
                    and self.view.spread == Spread()):
                raise ValueError("Ces cellules occupent déjà cette grille dans cet ordre.")
            command = map_command(plan.points)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return False
        # Immutable references to the complete chosen devices. A partial
        # selection alone cannot prove the identity of omitted departures.
        self.support = support
        self.signature, self.plan, self.command = signature, plan, command
        self.tabs.tab(self.results, state="normal")
        self.tabs.select(self.results)
        columns = ("rank", "anchor", "id", "xml", "x", "y") + (("z",) if self.mixed else ())
        self.children.configure(columns=columns)
        for key, caption, size in zip(columns, ("Ordre", "Ancre", "ID", "Rang", "X", "Y", "Z"),
                                      (51, 55, 53, 71, 51, 51, 51)):
            self.children.heading(key, text=caption)
            self.children.column(key, width=size, minwidth=40, anchor="center")
        mixed_mode = self.mixed
        for rank, (ident, (x, y, z)) in enumerate(plan.points.items(), 1):
            key, child = plan.children[ident]
            anchor = child.direct.anchor if child.direct else key
            values = (rank, anchor, ident, child.rank or child.name, x, y)
            self.children.insert("", "end", iid=str(ident), values=values + ((z,) if mixed_mode else ()))
        first = str(next(iter(plan.points)))
        self.children.selection_set(first)
        self.children.focus(first)
        self.detail_mode = False
        levels = {p[2] for p in plan.points.values()}
        layer = f"Z {next(iter(levels))}" if len(levels) == 1 else f"{len(levels)} plans Z"
        self.summary.configure(text=f"{len(plan.points)} ID · {plan.width}×{plan.height} · {layer}")
        plane = self.projection.get()
        if plane == FILE:
            text = "Rangs du fichier" if self.mixed else "Rangs du fichier filtrés"
        else:
            text = f"{plane[0]} {'←' if self.invert_h.get() else '→'}   {plane[1]} {'↑' if self.invert_v.get() else '↓'}"
            delta = "< 0,001" if 1e-7 < plan.error_mm < .001 else fmt(plan.error_mm)
            text += f"   ·   Écart maximal {delta} mm"
        if self.mixed:
            singles = sum(child.name == "Simple" and not child.rank for _, child in plan.children.values())
            pixels = sum(bool(child.rank) for _, child in plan.children.values())
            direct = len(self.m3_ids)
            common = len(plan.points)-pixels-singles-direct
            legend = f"{text}   ·   {plan.skipped} pixels omis" if pixels else "Cases logiques individuelles"
            self.legend.configure(text=legend)
            more = f"{direct} M3   ·   " if direct else ""
            self.say(f"{more}Têtes ou communs {common}   ·   Simples {singles}   ·   Pixels {pixels}\n"
                     "Plans Z superposés. Répartition remise sur Ordre.", GOLD)
        elif self.order.get() == EXACT:
            self.legend.configure(text=f"{text}   ·   {plan.skipped} écartés")
            self.say("Même sélection, même ordre. Vérifier les cases libres. La répartition revient à Ordre.", GOLD)
        else:
            self.legend.configure(text=f"{text}   ·   {plan.skipped} écartés par le filtre")
            self.say("Vérifier les rangs et les cellules. La sélection sera remplacée et la répartition remise sur Ordre.", GOLD)
        self.inspect()
        self.enable()
        self.queue_draw()
        return True

    def commit(self):
        if self.closed or self.asking or not self.ready or not self.plan:
            return
        plan, view, session = self.plan, self.view, self.session
        try:
            self.context()
            if self.values() != self.signature:
                raise ValueError("Saisie modifiée. Reprendre l’aperçu.")
        except ValueError as exc:
            self.invalidate(str(exc))
            return
        self.asking = True
        self.enable()
        try:
            active = "aveugle" if view.blind else "directe"
            if self.mixed:
                layer = f"plan Z {self.target_z.get().strip()}" if self.target_z.get().strip() else "plans Z conservés"
                scope = f"Replacer les {len(plan.points)} ID de la sélection {active} dans leur ordre actuel ?"
                ids = ", ".join(map(str, islice(plan.points, 10)))
                if len(plan.points) > 10:
                    ids += f" et {len(plan.points)-10} autres"
                devices = f"ID   ·   {ids}\nTêtes, communs et appareils simples sélectionnés inclus."
                if self.m3_ids:
                    devices += f"\n{self.m3_count()}, une case par ID sélectionné, sans extension."
                note = "Les cases isolées sont logiques. "
            else:
                ids = ", ".join(str(box[0]) for box in plan.boxes[:10])
                if len(plan.boxes) > 10:
                    ids += f" et {len(plan.boxes)-10} autres"
                target = "Ancre" if len(plan.boxes) == 1 else "Ancres"
                layer = "plan Z 0"
                scope = f"Remplacer la sélection {active} de {len(view.points)} ID par {len(plan.points)} ID ?"
                devices = f"{target}   ·   {ids}"
                note = "Les commandes communes sont exclues. "
            answer = messagebox.askyesno("Sélectionner les cellules",
                f"{scope}\n\n{devices}\n"
                f"{self.projection.get()}   ·   {self.filter.get()}   ·   {self.order.get()}\n"
                f"Grille {plan.width} × {plan.height}, {layer}. Révision {view.revision}.\n\n"
                f"{note}La répartition revient à Ordre. "
                "Une seule annulation, aucun réglage de niveau.",
                icon="question", default="no", parent=self.win)
        except tk.TclError:
            answer = False
        finally:
            self.asking = False
            if not self.closed:
                self.enable()
        if self.closed:
            return
        if not answer:
            self.cancel()
            return
        try:
            self.context()
            if (self.plan is not plan or self.session is not session or self.view is not view
                    or self.values() != self.signature or self.command != map_command(plan.points)):
                raise ValueError("Aperçu modifié pendant la confirmation. Recommencer.")
            checked, support = self.make(self.signature)
            if support != self.support:
                raise ValueError("Matrice ou départ modifié. Relire les matrices.")
            if checked != plan or self.command != map_command(checked.points):
                raise ValueError("Cellules ou ordre modifiés. Relire les matrices.")
            self.submitting = True
            self.owner.apply_cells(self, view, session, plan.points)
            self.close()
        except ValueError as exc:
            self.submitting = False
            self.invalidate(str(exc))

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop()
        if self.redraw:
            self.win.after_cancel(self.redraw)
            self.redraw = None
        if self.owner.cells is self:
            self.owner.cells = None
        self.win.destroy()

    def inspect(self, _=None):
        if self.closed:
            return
        if self.tabs.select() == str(self.results) and self.plan:
            picked = self.children.selection()
            if not picked:
                return
            ident = int(picked[0])
            anchor, child = self.plan.children[ident]
            rank = f"Rang {child.rank}"
            if not child.rank:
                rank = child.name
            elif (device := self.catalog.get(anchor)) and device.headed:
                rank = f"Pixel {child.rank}   ·   Bloc {child.rank+1}"
            link = f"D{child.departure} " if child.departure else ""
            xyz = ("Position locale en mm    " + "   ".join(f"{name} {coord(v)}" for name,v in zip("XYZ",child.xyz))
                   if child.xyz is not None else "Case logique individuelle")
            if child.direct:
                d = child.direct
                link = f"M3 D{d.index}/{d.count}   ·   "
                rank, label = f"Ancre {d.anchor}", compact(d.name, 26)
            else:
                label = compact(child.name, 55) if child.rank else compact(child.profile, 42)
            self.detail.configure(text=f"ID {ident}   ·   {link}U{child.universe}.{child.start:03}   ·   "
                                   f"{rank}   ·   {label}")
            physical = profiles.parse(child.profile)
            attrs = ", ".join(attr if attr in physical else "DIM virtuel"
                              for attr in profiles.ATTRIBUTES if attr in child.attrs)
            self.photo.configure(text=f"{xyz}      /      {compact(attrs, 62)}")
            self.pin()
            return
        if self.mixed:
            self.detail.configure(text="Mixte reprend la sélection du programmeur, sans utiliser la liste des ancres.")
            text = ("M3 sur demande. Seuls les départs sélectionnés ont une case. Chaque ID doit respecter le filtre."
                    if self.m3_ids else
                    "Un bloc par matrice de pixels, tête ou appareil simple. Le filtre vérifie chaque ID actif.")
            self.photo.configure(text=text)
            return
        rows = self.devices.selection()
        active = self.devices.focus()
        item = active if active in rows else rows[0] if rows else None
        device = self.catalog.get(int(item)) if item else None
        if not device:
            self.detail.configure(text="Les ID d’ancre désignent les appareils entiers.")
            self.photo.configure(text="Un commun est exclu. Sans commun, le premier bloc garde son ID d’ancre.")
            return
        shared = f"Commun ID {device.common} exclu" if device.common else "Sans commun, premier bloc inclus"
        if device.departures > 1:
            role = shared if device.headed else "premier pixel inclus"
            shared = f"{device.departures} départs, {role}"
        self.detail.configure(text=f"Ancre {device.anchor}   ·   {shared}   ·   {len(device.children)} blocs   ·   "
                               f"{compact(device.name, 50)}")
        if len(rows) > 1:
            self.photo.configure(text=f"{len(rows)} lignes choisies sur la page. Prendre remplace les ancres, Ajouter les complète.")
            return
        ranges = []
        for i, name in enumerate("XYZ"):
            coords = [child.xyz[i] for child in device.children]
            ranges.append(f"{name} {coord(min(coords))} à {coord(max(coords))}")
        self.photo.configure(text="Repère de l’appareil en mm      " + "     ·     ".join(ranges))

    def queue_draw(self, _=None):
        if not self.closed and not self.redraw:
            self.redraw = self.win.after_idle(self.draw)

    def toggle(self):
        if self.plan:
            self.detail_mode = not self.detail_mode
            self.queue_draw()

    def draw(self):
        self.redraw = self.geometry = None
        if self.closed:
            return
        c = self.canvas
        c.delete("all")
        width, height = c.winfo_width(), c.winfo_height()
        width = width if width > 1 else int(c["width"])
        height = height if height > 1 else int(c["height"])
        self.zoom.configure(text="Ensemble" if self.detail_mode and self.plan else "Gros plan")
        if not self.plan:
            c.configure(scrollregion=(0,0,width,height))
            c.xview_moveto(0)
            c.yview_moveto(0)
            c.create_text(width/2, height/2-12, fill=INK, font=("Helvetica",-15,"bold"),
                          text="Aperçu de la grille")
            c.create_text(width/2, height/2+14, fill=DIM, font=("Helvetica",-13),
                          text="Vérifier les ID actifs et le filtre." if self.mixed else
                          "Choisir les ancres et vérifier leurs pas.")
            return
        plan = self.plan
        if self.detail_mode:
            dx, dy = 68, 44
        else:
            dx = min(68, max(1, width-16)/plan.width)
            dy = min(44, max(1, height-16)/plan.height)
        ox, oy = max(8, (width-dx*plan.width)/2), max(8, (height-dy*plan.height)/2)
        wide, high = max(width, ox*2+plan.width*dx), max(height, oy*2+plan.height*dy)
        c.configure(scrollregion=(0,0,wide,high))
        c.xview_moveto(0)
        c.yview_moveto(0)
        self.geometry = ox, oy, dx, dy, wide, high
        colors = {}
        for n, (key,a,b,w,h) in enumerate(plan.boxes):
            colors[key] = COLORS[n % len(COLORS)]
            x, y = ox+dx*a, oy+dy*b
            if w*dx > 9 and h*dy > 9:
                c.create_rectangle(x, y, x+w*dx, y+h*dy, fill="#17252d", outline=EDGE, tags="device")
        # Tracé borné aux cellules retenues, y compris à la coordonnée 65 535.
        inset = 1.5 if min(dx,dy) >= 11 else 0
        for ident, (a,b,_) in plan.points.items():
            x, y = ox+dx*a, oy+dy*b
            key, child = plan.children[ident]
            outline = GOLD if not child.rank and inset else ""
            c.create_rectangle(x+inset, y+inset, x+max(dx-inset,1), y+max(dy-inset,1),
                               fill=colors[key], outline=outline, tags="pixel")
            if dx >= len(str(ident))*8+7 and dy >= 18:
                c.create_text(x+dx/2,y+dy/2,text=str(ident),fill=INK,font=("Helvetica",-13,"bold"),tags="id")
        self.pin()

    def pin(self):
        if not self.geometry or not self.plan:
            return
        c = self.canvas
        c.delete("pin")
        rows = self.children.selection()
        if not rows:
            return
        ox, oy, dx, dy, wide, high = self.geometry
        a,b,_ = self.plan.points[int(rows[0])]
        x, y = ox+(a+.5)*dx, oy+(b+.5)*dy
        h, v = max(4, dx/2-1), max(4, dy/2-1)
        c.create_rectangle(x-h, y-v, x+h, y+v, outline=LIVE, width=2, tags="pin")
        if self.detail_mode:
            c.xview_moveto(max(0, (x-c.winfo_width()/2)/wide))
            c.yview_moveto(max(0, (y-c.winfo_height()/2)/high))

    def point(self, event):
        if not self.plan or not self.geometry:
            return
        c = self.canvas
        x,y = c.canvasx(event.x), c.canvasy(event.y)
        ox, oy, dx, dy, _, _ = self.geometry
        if min(dx, dy) < 1:
            self.say("Cases trop petites. Utiliser Gros plan ou la liste des cellules.", GOLD)
            return
        # An empty slot must stay empty even when cells are only a few pixels wide.
        slot = math.floor((x-ox)/dx), math.floor((y-oy)/dy)
        for ident, point in self.plan.points.items():
            if point[:2] != slot:
                continue
            self.tabs.select(self.results)
            iid = str(ident)
            self.children.focus(iid)
            self.children.selection_set(iid)
            self.children.see(iid)
            self.inspect()
            return
