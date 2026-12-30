"""Grille logique du programmeur. Coordonnées et dégradés restent locaux avant validation."""
from itertools import count
import re
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import appearance
    from .profiles import ATTRIBUTES
else:
    import appearance
    from profiles import ATTRIBUTES

BG, PANEL, FIELD, EDGE = appearance.BACKGROUND, appearance.PANEL, appearance.FIELD, appearance.BORDER
INK, DIM = appearance.TEXT, appearance.SUBTLE
LIVE, GOLD, ERROR = "#79e6bc", "#ffcb78", "#ff8d8f"
REQUESTS = count(1)  # partagé entre ouvertures de la fenêtre
AXES = {"Ordre": "ORDER", "X": "X", "Y": "Y", "Z": "Z"}
ORDERS = {"Rangées · X": "X", "Colonnes · Y": "Y", "Profondeur · Z": "Z",
          "Serpentin": "SNAKE", "Ordre inverse": "REVERSE",
          "Du centre": "CENTER", "Des bords": "EDGES"}
ROTATIONS = {f"{axis} {label}°": f"{axis} {angle}" for axis in "ZXY"
             for label, angle in (("+90", 90), ("−90", -90), ("180", 180))}
TARGETS = {"Toute la grille": "ALL", "Marques": "MARKS", "Groupe choisi": "GROUP"}
TRANSFORMS = {"Miroir " + a: "FLIP " + a for a in "XYZ"}
TRANSFORMS.update({"Échanger " + a + " et " + b: f"SWAP {a} {b}" for a, b in ("XY", "XZ", "YZ")})
# Réponses sans modification du spectacle et donc sans nouvelle révision.
READ_ONLY = frozenset("ENCVIEW PTIMEVIEW PPHASEVIEW PSPEEDVIEW PMEASUREVIEW PSTEPVIEW PCSTEPVIEW RENUMPLAN DESKVIEW GRIDVIEW GROUPS OUTPUT STEPS SHEET LOADCUE TRACKVIEW HOLDVIEW HOLDSEQ RATEVIEW RATESEQ NEXT BACK WING RIG UNIVERSES "
                      "PERSONALITY CALIBRATION CALIBPLAN MCPLAN PATCHVIEW PATCHCHECK DISCOVER STATS CADENCE MM FEED "
                      "EXEC PAGE RELEASE TRACE OVERRIDE INPUT OSC REARM GO STOP STATUS MACROS SAVE "
                      "TCVIEW LTC HISTORY RECOVERY PALETTEVIEW PIXELPLAN PIXELSIGNAL ACTIONVIEW ACTIONCHECK ACTIONDIFF ACTIONSTATE AUTOSAVE SCENE VIEW PREVIEW REPLICA POSES SCENEGET SCENEPART "
                      "PROGRAMMER PRESETS REFS REFPLAN DETAILS INSPECT CLUSTER RECIPES COOKCHECK COOKPAGE COOKPLAN USB ROUTES ROUTEMIX PARTS PLAYTRACK MIXVIEW PATTERNVIEW BRIDGE MAPVIEW MCVIEW MCLIVE MIDI MCLOCK MTCOUT NET SOCKET".split())


def signed_read(line):
    """Versionner les seules lectures validées qui transportent des coordonnées."""
    if not isinstance(line, str) or len(line) > 128:
        return line
    if line.startswith("GRIDVIEW "):
        match = re.fullmatch(r"GRIDVIEW (0|[1-9][0-9]{0,4}) ([1-9][0-9]{0,9})", line)
        if match and int(match[1]) <= 65535 and int(match[2]) <= 2**32-1:
            return line + " SIGNED"
    elif line.startswith("SURFLAYER ") and " GRIDPOS " in line:
        if __package__:
            from .surface_layer_view import valid_query
        else:
            from surface_layer_view import valid_query
        body = line.removesuffix(" CUES3")
        if valid_query(body):
            return body + " SIGNED" + line[len(body):]
    return line


def desktop_metrics(root):
    """Keep Tk's point fonts and pixel-based instruments on the same scale."""
    if getattr(root, "_lanterne_metrics", False):
        return
    root._lanterne_metrics = True
    if root.tk.call("tk", "windowingsystem") in ("win32", "x11"):
        actual = float(root.tk.call("tk", "scaling"))
        # Local to this Tcl interpreter. Preserve a smaller configured scale
        # and leave room on very dense displays for larger type.
        logical = min(root.winfo_screenwidth()/1920, root.winfo_screenheight()/1080)
        limit = max(1.10, min(1.55, logical))
        if actual > limit:
            root.tk.call("tk", "scaling", limit)


def edited(parts):
    """Les diagnostics et lectures des autres vues n'invalident pas le programmeur."""
    if len(parts) < 2 or parts[0] != "OK":
        return False
    verb = parts[1]
    if verb == "COLLAB":
        return (parts[2:3] == ["ACCEPT"] and "state=APPLIED" in parts and "replay=0" in parts)
    if verb == "TC":
        return len(parts) > 2 and parts[2] in ("ADD", "DELETE", "LEVEL")
    if verb == "REMOTE":
        return len(parts) > 2 and parts[2] in ("BIND", "UNBIND")
    return verb not in READ_ONLY and not verb.startswith("page=")


def gdtf_reply(msg):
    """Plages réservées à la consultation GDTF, même si sa fenêtre a été fermée."""
    if not msg.startswith(("OK SCENEGET #","ERR SCENEGET #","OK GRIDVIEW #","ERR GRIDVIEW #")):
        return False
    match = re.match(r"^(?:OK|ERR) (SCENEGET|GRIDVIEW) #([0-9]{10,19})(?=\s|$)",msg)
    if not match:
        return False
    key = int(match[2])
    return (1 << 62 <= key < 1 << 63) if match[1]=="SCENEGET" else (1 << 31 <= key < 1 << 32)


def cells_reply(msg):
    """Série réservée aux cellules, y compris après la fermeture de l’éditeur."""
    marker = re.match(r"^(?:OK|ERR) SCENEGET #([0-9]{19})(?=\s|$)", msg)
    return bool(marker and 1 << 61 <= int(marker[1]) < 1 << 62)


class Spread(NamedTuple):
    axis: str = "ORDER"
    block: int = 1
    wings: int = 1
    reverse: bool = False
    cycle: int = 0
    offset: int = 0


class Snapshot(NamedTuple):
    group: int
    blind: bool
    groups: dict
    points: dict
    spread: Spread
    revision: int


def number(text, title, low=0, high=65535):
    if (not text.isascii() or not text.isdecimal() or len(text) > len(str(high))
            or not low <= int(text) <= high):
        raise ValueError(f"{title} attendu entre {low} et {high}.")
    return int(text)


def signed(text, title):
    digits = text[1:] if text[:1] in ("-", "+") else text
    if not digits.isascii() or not digits.isdecimal() or len(digits) > 5 or int(digits) > 65535:
        raise ValueError(f"{title} attendu entre −65 535 et 65 535.")
    return int(text)


def _coordinate(text):
    value = signed(text, "Coordonnée")
    if text != str(value):
        raise ValueError("Coordonnée de grille non canonique.")
    return value


def _check_span(points):
    for axis in range(3):
        low = min((p[axis] for p in points.values()), default=0)
        high = max((p[axis] for p in points.values()), default=0)
        if high - low > 65535:
            raise ValueError(f"Amplitude supérieure à 65 535 sur {'XYZ'[axis]}.")


def translation_command(points, delta, marked=None):
    """Les anciennes translations restent valides tant que tout reste positif."""
    if len(delta) != 3 or any(type(d) is not int or abs(d) > 65535 for d in delta):
        raise ValueError("Déplacement hors limites · 65 535 cases maximum par axe.")
    targets = points if marked is None else marked
    needs_signed = any(min(p) < 0 for p in points.values()) or any(
        d < 0 and any(points[i][a] < -d for i in targets)
        for a, d in enumerate(delta)
    )
    prefix = "GRID TRANSLATE SIGNED " if needs_signed else "GRID TRANSLATE "
    return prefix + " ".join(map(str, delta))


def marked_ids(points, marked):
    """La cible est un ensemble. Compacter les suites sans modifier l'ordre courant."""
    if not marked or any(type(i) is not int or i not in points for i in marked):
        raise ValueError("Marquer au moins un appareil de la sélection actuelle.")
    ids = sorted(set(marked))
    if len(ids) != len(marked):
        raise ValueError("Appareil marqué deux fois. Effacer les marques.")
    result = []
    start = 0
    for end, ident in enumerate(ids):
        if end+1 < len(ids) and ids[end+1] == ident+1:
            continue
        if end - start >= 3:
            result.append(f"{ids[start]} THRU {ident}")
        else:
            result.extend(map(str, ids[start:end+1]))
        start = end+1
    return " ".join(result)


def selection(text):
    """Grammaire fermée de numéros et plages, y compris décroissantes."""
    if not text or len(text) > 4096 or not text.isascii() or not text.isprintable():
        raise ValueError("Indiquer des ID ou des plages, par exemple 7 2 12-16.")
    text = re.sub(r" +THRU +| *- *", "-", text.upper())
    words = []
    for item in text.replace(",", " ").split():
        parts = item.split("-")
        if len(parts) not in (1, 2):
            raise ValueError("Plage incorrecte. Exemple 12-7.")
        words.append(" THRU ".join(str(number(x, "ID", 1)) for x in parts))
    if not words:
        raise ValueError("Indiquer les ID à sélectionner.")
    return " ".join(words)


def ranks(points, spread):
    """Même repli triangulaire à entiers que Grid::ranks, trous compris."""
    axis, block, wings, reverse, cycle, offset = spread
    if (axis not in AXES.values() or not 1 <= block <= 65535 or not 1 <= wings <= 32
            or not 0 <= cycle <= 65535 or not -65535 <= offset <= 65535):
        raise ValueError("Répartition incorrecte.")
    if not points:
        return {}, 1
    if axis == "ORDER":
        coords = range(len(points))
    else:
        dim = "XYZ".index(axis)
        coords = [p[dim] for p in points.values()]
    start = min(coords)
    full = (max(coords) - start) // block + 1
    if cycle > full:
        raise ValueError(f"Groupes trop nombreux. La grille contient {full} bloc(s).")
    extent = (cycle or full) - 1
    if wings > 1 and wings > extent:
        raise ValueError("Trop d’ailes pour cette étendue. Réduire les blocs ou le nombre d’ailes.")
    height = extent // wings
    result = {}
    for ident, x in zip(points, coords):
        value = ((x - start) // block + offset) % (extent+1)
        if wings > 1:
            pos = value * wings % (2 * extent)
            value = min(pos, 2 * extent - pos) // wings
        result[ident] = height - value if reverse else value
    return result, max(1, height)


def gradient(ranks_by_id, span, start, end):
    return {i: (start * (span-r) + end * r + span//2) // span for i, r in ranks_by_id.items()}


def snapshot(parts, requested):
    """Contrôler les comptes et les rangs avant d’afficher une réponse identifiée."""
    def take(item, name):
        key, sep, value = item.partition("=")
        if not sep or name != key or not value:
            raise ValueError(f"Réponse incomplète, champ {name}.")
        return value

    if len(parts) < 10:
        raise ValueError("Réponse de grille tronquée.")
    fields = ("group", "axis", "block", "wings", "reverse")
    if parts[5].startswith("cycle="):
        fields += ("cycle", "offset")
    fields += ("span", "blind", "count", "groups")
    if len(parts) <= len(fields):
        raise ValueError("Réponse de grille tronquée.")
    header = {k: take(item, k) for k, item in zip(fields, parts)}
    group = number(header["group"], "Groupe")
    size = number(header["count"], "Effectif")
    revision = number(take(parts[-1], "revision"), "Révision", 0, 2**64-1)
    if group != requested or size != len(parts) - len(fields) - 1:
        raise ValueError("Groupe ou nombre de projecteurs incohérent.")
    spread = Spread(header["axis"], number(header["block"], "Bloc", 1),
                    number(header["wings"], "Ailes", 1, 32),
                    bool(number(header["reverse"], "Inversion", 0, 1)),
                    number(header.get("cycle", "0"), "Groupes"),
                    signed(header.get("offset", "0"), "Décalage"))
    if "cycle" in header and (not size or not (spread.cycle or spread.offset)):
        raise ValueError("Motif de répartition inattendu.")
    blind = bool(number(header["blind"], "Aveugle", 0, 1))
    groups = {}
    if header["groups"] != "-":
        for pair in header["groups"].split(","):
            g, _, n = pair.partition(":")
            ident = number(g, "Groupe", 1)
            if ident in groups:
                raise ValueError("Groupe répété.")
            groups[ident] = number(n, "Effectif du groupe", 1)
    if group and groups.get(group) != size:
        raise ValueError("Effectif du groupe incohérent.")
    points, expected, taken = {}, {}, set()
    for token in parts[len(fields):-1]:
        nums = token.split("@")
        if len(nums) != 5:
            raise ValueError("Point de grille incomplet.")
        ident = number(nums[0], "ID", 1)
        point = tuple(_coordinate(s) for s in nums[1:4])
        if ident in points or point in taken:
            raise ValueError("ID ou emplacement en double.")
        points[ident] = point
        taken.add(point)
        expected[ident] = number(nums[4], "Rang")
    _check_span(points)
    if (expected, number(header["span"], "Étendue", 1)) != ranks(points, spread):
        raise ValueError("Rangs de répartition incohérents.")
    return Snapshot(group, blind, groups, points, spread, revision)


def translate(points, marked, anchor, target):
    if (not marked or type(anchor) is not int or anchor not in marked
            or any(type(i) is not int or i not in points for i in marked)):
        raise ValueError("Marquer au moins un appareil à déplacer.")
    if (not isinstance(target, tuple) or len(target) != 3
            or any(type(n) is not int or abs(n) > 65535 for n in target)):
        raise ValueError("Destination hors grille.")
    delta = tuple(b-a for a, b in zip(points[anchor], target))
    result = points.copy()
    for ident in marked:
        pos = tuple(x+d for x, d in zip(points[ident], delta))
        if any(abs(c) > 65535 for c in pos):
            raise ValueError(f"L’ID {ident} sortirait des limites de la grille.")
        result[ident] = pos
    _check_span(result)
    if len(set(result.values())) != len(points):
        raise ValueError("Case occupée. Choisir une case vide ou permuter deux appareils.")
    return result


def map_command(points):
    if not 1 <= len(points) <= 1024:
        raise ValueError("Le déplacement accepte de 1 à 1 024 appareils dans la grille.")
    if any(type(i) is not int or not 1 <= i <= 65535 or not isinstance(p, tuple)
           or len(p) != 3 or any(type(c) is not int or abs(c) > 65535 for c in p)
           for i, p in points.items()):
        raise ValueError("ID ou coordonnées de grille invalides.")
    _check_span(points)
    if len(set(points.values())) != len(points):
        raise ValueError("Plusieurs appareils sur une case.")
    prefix = "GRID MAP SIGNED " if any(min(p) < 0 for p in points.values()) else "GRID MAP "
    return prefix + " ".join(f"{i}:{x}:{y}:{z}" for i, (x, y, z) in points.items())


def watch_write(win, variable, callback):
    """Retirer les traces Tcl quand le composant propriétaire disparaît."""
    traces = getattr(win, "_lanterne_write_traces", None)
    if traces is None:
        traces = []

        def detach(event):
            # Un Toplevel reçoit aussi les événements de ses composants.
            if event.widget is win:
                for item, token in traces:
                    if any(name == token for _, name in item.trace_info()):
                        item.trace_remove("write", token)
                traces.clear()

        win.bind("<Destroy>", detach, add="+")
        win._lanterne_write_traces = traces
    token = variable.trace_add("write", callback)
    traces.append((variable, token))
    return token


def _label(parent, title="", color=INK, size=13, **kwargs):
    return tk.Label(parent, text=title, bg=parent["bg"], fg=color,
                    font=("Helvetica", size, "bold"), **kwargs)


def _row(parent, pady=3):
    row = tk.Frame(parent, bg=parent["bg"])
    row.pack(fill="x", pady=pady)
    return row


def _caption(row, text, color=DIM):
    _label(row, text, color).pack(side="left", padx=(0, 5))


def _touch_pad(widget):
    # Native Aqua controls grew in Tk 9. Allocate up to 8 extra points
    # to short controls without adding that full amount twice.
    if widget.tk.call("tk", "windowingsystem") == "aqua" and tk.TkVersion >= 9:
        return max(0, min(4, (31 - widget.winfo_reqheight()) // 2))
    return 4


def _field(row, variable, width=5, values=(), edit=True, stretch=False):
    if values:
        widget = ttk.Combobox(row, textvariable=variable, width=width, values=values,
                              state="normal" if edit else "readonly")
    else:
        widget = ttk.Entry(row, textvariable=variable, width=width)
    widget.pack(side="left", padx=(0, 5), ipady=_touch_pad(widget), expand=stretch, fill="x" if stretch else "none")
    return widget


def _button(row, label, action, stretch=False):
    w = ttk.Button(row, text=label, command=action, takefocus=True, width=0)
    w.pack(side="left", padx=(0, 4), ipady=_touch_pad(w), expand=stretch, fill="x" if stretch else "none")
    return w


class GridView:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=8)
        self.win.title("GrandFA   /   Grille de sélection")
        self.win.geometry("1080x720")
        self.win.minsize(920, 610)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.closed = self.ready = False
        self.cells = self.session = self.session_revision = None
        self.view = None
        self.requested = 0
        self.view_tag = self.sending = self.overwrite = None
        self.timer = self.reload_task = self.redraw = self.health = None
        self._index({})
        self.marked, self.preview, self.projected, self.ribbon_values = [], {}, {}, ()
        self.follow_marks = None
        self.drag = self.feedback = None
        self.origin = [0, 0, 0]
        self.cell = 82
        self.isometric = False
        self.rotation = 0
        self.write_buttons = []
        self.syncing = self.distributed = False
        self.ids = tk.StringVar(self.win)
        self.group = tk.StringVar(self.win, "1")
        self.width = tk.StringVar(self.win, "4")
        self.height = tk.StringVar(self.win)
        self.order = tk.StringVar(self.win, next(iter(ORDERS)))
        self.order_block = tk.StringVar(self.win, "1")
        self.scope = tk.StringVar(self.win, next(iter(TARGETS)))
        self.turn_angle = tk.StringVar(self.win, next(iter(ROTATIONS)))
        self.delta = [tk.StringVar(self.win, "0") for _ in "XYZ"]
        self.transform = tk.StringVar(self.win, next(iter(TRANSFORMS)))
        self.seed = tk.StringVar(self.win, "42")
        self.axis = tk.StringVar(self.win, "Ordre")
        self.block = tk.StringVar(self.win, "1")
        self.wings = tk.StringVar(self.win, "1")
        self.cycle = tk.StringVar(self.win)
        self.offset = tk.StringVar(self.win, "0")
        self.reverse = tk.BooleanVar(self.win)
        self.attribute = tk.StringVar(self.win, "DIM")
        self.start = tk.StringVar(self.win, "0")
        self.end = tk.StringVar(self.win, "65535")
        self.target = [tk.StringVar(self.win, "0") for _ in "XYZ"]
        self.multi = tk.BooleanVar(self.win)
        self._build()
        for v in (self.axis, self.block, self.wings, self.cycle, self.offset,
                  self.reverse, self.start, self.end, self.attribute):
            watch_write(self.win, v, self.preview_changed)
        watch_write(self.win, self.group, self._cancel_overwrite)
        watch_write(self.win, self.order, self._order_changed)
        self._order_changed()
        self.request(0)

    def _connection(self):
        self.health = None
        if self.closed or self.desk.closing:
            return
        if not self._online() or self.session is not self.desk.proc:
            self._failed("Liaison perdue. Relire la grille après reconnexion.")
            return
        self.health = self.win.after(750, self._connection)

    def _write_button(self, *args, **kwargs):
        widget = _button(*args, **kwargs)
        self.write_buttons.append(widget)
        return widget

    def _build(self):
        top = _row(self.win, (0, 4))
        _label(top, "GRILLE DE SÉLECTION", LIVE, 16).pack(side="left", padx=(0, 16))
        self.state = _label(top, "Lecture…", GOLD)
        self.state.pack(side="left")
        ttk.Button(top, text="Actualiser", command=self.refresh).pack(side="right", ipady=4)
        self.cells_button = ttk.Button(top, text="Cellules…", command=self.open_cells, width=0)
        self.cells_button.pack(side="right", padx=6, ipady=_touch_pad(self.cells_button))
        self.write_buttons.append(self.cells_button)
        self.total = _label(top, color=DIM)
        self.total.pack(side="right", padx=10)

        row = _row(self.win)
        _caption(row, "ID")
        self.id_field = _field(row, self.ids, 15, stretch=True)
        self.id_field.bind("<Return>", lambda _: self.select())
        for title, op in (("Choisir", ""), ("Ajouter", "ADD"), ("Retirer", "REMOVE"),
                          ("Tout", "ALL"), ("Vider", "REMOVE ALL")):
            self._write_button(row, title, lambda op=op: self.select(op))
        ttk.Checkbutton(row, text="Multi", variable=self.multi).pack(side="left", padx=6)
        _button(row, "Effacer les marques", self.unmark)
        row = _row(self.win, (3, 6))
        _caption(row, "Groupe")
        self.group_picker = _field(row, self.group, 5, ("1",))
        self.group_picker.bind("<Return>", lambda _: self.inspect())
        _button(row, "Voir", self.inspect)
        self.recall_button = _button(row, "Rappeler", self.recall)
        self.store_button = self._write_button(row, "Mémoriser", self.store)
        _button(row, "Ma sélection", lambda: self.request(0))
        self.shelf = tk.Frame(row, bg=BG)
        self.shelf.pack(side="left", fill="x", expand=True)

        self.hint = _label(self.win, color=DIM, anchor="w", justify="left", height=2, wraplength=870)
        self.hint.pack(side="bottom", fill="x", pady=(5, 0))
        inspector = tk.Frame(self.win, bg=PANEL, padx=10, pady=6)
        self.inspector = inspector
        inspector.pack(side="right", fill="y", padx=(8, 0))
        self._inspector(inspector)
        board = tk.Frame(self.win, bg=BG)
        board.pack(fill="both", expand=True)
        self._board(board)
        self.compact = False
        self.win.bind("<Configure>", self._resize, add="+")

    def _resize(self, event):
        if event.widget != self.win or self.compact == (event.height < 706):
            return
        self.compact = event.height < 706
        # Tk 9 Aqua uses taller controls. Gain vertical space at the window
        # edges before shrinking touch targets in the compact layout.
        self.win.configure(pady=2 if self.compact else 8)
        self.inspector.configure(pady=1 if self.compact else 6)

        def adapt(frame):
            for child in frame.winfo_children():
                if isinstance(child, tk.Frame):
                    adapt(child)
                elif isinstance(child, (ttk.Button, ttk.Combobox, ttk.Entry)):
                    child.pack_configure(ipady=0 if self.compact else _touch_pad(child))
        adapt(self.win)
        self.queue_draw()

    def _inspector(self, panel):
        _caption(_row(panel, 1), "IMPLANTATION", LIVE)
        row = _row(panel, 1)
        _caption(row, "L")
        _field(row, self.width, 5)
        _caption(row, "H")
        _field(row, self.height, 5)
        self._write_button(row, "Ranger", self.fit, stretch=True)
        row = _row(panel, 1)
        _field(row, self.order, 12, tuple(ORDERS), edit=False, stretch=True)
        _caption(row, "Bloc")
        self.order_field = _field(row, self.order_block, 5)
        self._write_button(row, "Parcourir", self.reorder)
        row = _row(panel, 1)
        _field(row, self.transform, 15, tuple(TRANSFORMS), edit=False, stretch=True)
        self._write_button(row, "Transformer", self.permute)
        row = _row(panel, 1)
        _caption(row, "Graine")
        _field(row, self.seed, 10, stretch=True)
        self._write_button(row, "Mélanger", self.shuffle)

        _caption(_row(panel, (6, 2)), "RÉPARTITION", LIVE)
        row = _row(panel, 1)
        _field(row, self.axis, 6, tuple(AXES), edit=False)
        _caption(row, "Bloc")
        _field(row, self.block, 5)
        _caption(row, "Ailes")
        _field(row, self.wings, 3)
        row = _row(panel, 1)
        _caption(row, "Groupes")
        _field(row, self.cycle, 5)
        _caption(row, "Décalage")
        _field(row, self.offset, 6)
        row = _row(panel, 1)
        ttk.Checkbutton(row, text="Inverser", variable=self.reverse).pack(side="left", padx=(0, 5))
        self.distribute_button = self._write_button(row, "Répartir", self.distribute, stretch=True)

        _caption(_row(panel, (6, 2)), "APERÇU DU DÉGRADÉ   /   16 BITS", LIVE)
        row = _row(panel, 1)
        _field(row, self.attribute, 8, ATTRIBUTES, edit=False, stretch=True)
        _field(row, self.start, 5)
        _caption(row, "→")
        _field(row, self.end, 5)
        self.ribbon = tk.Canvas(panel, height=26, width=270, bg=FIELD, highlightthickness=0)
        self.ribbon.pack(fill="x", pady=3)
        self.ribbon.bind("<Configure>", self.queue_draw)
        self.apply_button = self._write_button(_row(panel, 1), "Appliquer le dégradé", self.apply, stretch=True)
        self.spread_status = _label(panel, color=DIM, size=12, wraplength=282, anchor="w", justify="left")
        self.spread_status.pack(fill="x", pady=(4, 0))

    def _board(self, board):
        row = _row(board)
        self.projection = _button(row, "Vue 3D", self.toggle_projection)
        self.plane_title = _label(row, "Z 0", LIVE)
        self.plane_title.pack(side="left", padx=6)
        for label, delta in (("−", -1), ("+", 1)):
            _button(row, label, lambda d=delta: self.plane(d))
        self.next_plane_button = _button(row, "Z occupé ›",
                                         lambda: self.turn() if self.isometric else self.next_plane())
        for label, delta in (("A−", -1), ("A+", 1)):
            _button(row, label, lambda d=delta: self.zoom(d))
        box = tk.Frame(board, bg=FIELD)
        box.pack(fill="both", expand=True, pady=(4, 0))
        self.canvas = tk.Canvas(box, bg=FIELD, width=478, height=204, highlightthickness=0)
        self.vscroll = ttk.Scrollbar(box, orient="vertical", command=lambda *a: self.scroll(1, *a))
        self.hscroll = ttk.Scrollbar(box, orient="horizontal", command=lambda *a: self.scroll(0, *a))
        self.vscroll.grid(row=0, column=1, sticky="ns")
        self.hscroll.grid(row=1, column=0, sticky="ew")
        self.canvas.grid(row=0, column=0, sticky="nsew")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.canvas.bind("<Configure>", self.queue_draw)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Shift-MouseWheel>", lambda event: self.wheel(event, 0))
        self.canvas.bind("<Escape>", lambda _: self.unmark())
        self.detail = _label(board, color=DIM, anchor="w", size=12, wraplength=510, justify="left")
        self.detail.pack(fill="x", pady=3)
        row = _row(board)
        for name, var in zip("XYZ", self.target):
            _caption(row, name)
            _field(row, var, 6).bind("<Return>", lambda _: self.locate())
        _button(row, "Aller", self.locate)
        self.move_button = _button(row, "Déplacer", self.move)
        row = _row(board)
        self.swap_button = _button(row, "Permuter deux ID", self.swap_marks)
        self.cancel_button = _button(row, "Annuler le tracé", self.cancel)
        self.commit_button = _button(row, "Valider les positions", self.commit, stretch=True)
        row = _row(board, (6, 1))
        _caption(row, "Cible", LIVE)
        _field(row, self.scope, 14, tuple(TARGETS), edit=False, stretch=True)
        _field(row, self.turn_angle, 8, tuple(ROTATIONS), edit=False)
        self.rotate_button = self._write_button(row, "Pivoter", self.rotate)
        row = _row(board)
        for axis, var in zip("XYZ", self.delta):
            _caption(row, "Δ" + axis)
            _field(row, var, 6)
        self.translate_button = self._write_button(row, "Translater", self.translate, stretch=True)

    @property
    def dirty(self):
        return bool(self.view and self.points is not self.view.points and self.points != self.view.points)

    def say(self, message, color=DIM):
        self.hint.configure(text=message, fg=color)

    def _cancel_overwrite(self, *_):
        self.overwrite = None
        self.store_button.configure(text="Mémoriser")

    def _stop(self, key):
        pending = getattr(self, key)
        if pending:
            self.win.after_cancel(pending)
            setattr(self, key, None)

    def _online(self):
        proc = getattr(self.desk, "proc", None)
        return not self.closed and not self.desk.closing and proc is not None and proc.poll() is None

    def _lock(self):
        self.ready = False
        self.drag = None
        if self.cells:
            self.cells.invalidate("La grille change. Attendre la fin de sa lecture, puis relire les matrices.")
        self._cancel_overwrite()
        self._enable()

    def _enable(self):
        direct = self.ready and self.view is not None and not self.view.group
        libre = direct and not self.dirty

        def enable(widget, active):
            widget.state(["!disabled"] if active else ["disabled"])

        for widget in self.write_buttons:
            enable(widget, libre)
        enable(self.recall_button, self.ready and not self.dirty)
        staged = direct and len(self.points) <= 1024
        enable(self.move_button, staged and bool(self.marked))
        enable(self.swap_button, staged and len(self.marked) == 2)
        enable(self.rotate_button, libre and bool(self.points))
        enable(self.translate_button, libre and bool(self.points))
        enable(self.cancel_button, direct and self.dirty)
        enable(self.commit_button, direct and self.dirty)
        self.next_plane_button.configure(text="Vue ↻" if self.isometric else "Z occupé ›")
        enable(self.apply_button, libre and bool(self.preview) and self.distributed)

    def _failed(self, message):
        self._stop("timer")
        self.view_tag = self.sending = self.feedback = None
        self._lock()
        self.view = None
        self._index({})
        self.preview, self.marked, self.ribbon_values = {}, [], ()
        self.follow_marks = None
        self.total.configure(text="")
        self.spread_status.configure(text="")
        self.state.configure(text="Grille indisponible", fg=ERROR)
        self._shelf({})
        self.say(message, ERROR)
        self.queue_draw()

    def expire(self):
        self._failed("Aucune réponse. Actualiser avant de réessayer. Aucune commande ne sera répétée.")

    def refresh(self):
        self.request(self.requested)

    def request(self, group, force=False):
        if self.closed:
            return
        if type(group) is not int or not 0 <= group <= 65535:
            self.say("Identifiant de groupe invalide.", ERROR)
            return
        if self.session is not None and self.session is not getattr(self.desk, "proc", None):
            # La grille, les marques et les révisions appartiennent au moteur
            # qui les a fournies. Un autre processus peut repartir de zéro.
            self._failed("Moteur remplacé. Relecture de la sélection en cours.")
            self.session_revision = None
            group = 0
        if not force and (self.dirty or self.sending):
            self.say("Valider ou annuler le tracé en cours, ou attendre la réponse du moteur.", GOLD)
            return
        if not self._online():
            self._failed("Liaison avec le moteur interrompue.")
            return
        self._stop("timer")
        self._stop("reload_task")
        self._lock()
        self.session = self.desk.proc
        self.requested = group
        if not force:
            self.follow_marks = None
        if not self.health:
            self.health = self.win.after(750, self._connection)
        self.view_tag = (next(REQUESTS)-1) % (2**31-1) + 1
        self.state.configure(text="Lecture…", fg=GOLD)
        self.queue_draw()
        self.timer = self.win.after(3000, self.expire)
        self.desk.dispatch(f"GRIDVIEW {group} {self.view_tag}")

    def _reload(self, note="", color=DIM, group=None, follow=False):
        # Regrouper les notifications du même tour Tk. Une réponse précédente
        # ne doit jamais annuler la sélection ou le contexte de la relecture.
        if self.dirty and not self.sending:
            note, color = "Grille modifiée ailleurs. Tracé local écarté, vérifier les positions.", GOLD
        if note:
            self.feedback = note, color
        self._stop("timer")
        self._stop("reload_task")
        self._lock()
        self.follow_marks = self.view.revision + 1 if follow else None
        self.view_tag = self.sending = None
        if group is not None:
            self.requested = group
        self.reload_task = self.win.after_idle(lambda: self.request(self.requested, True))

    def receive(self, msg):
        if self.closed or self.desk.closing:
            return False
        if cells_reply(msg):
            if self.cells:
                self.cells.receive(msg)
            return True
        parts = msg.split()
        if len(parts) < 2:
            return False
        state, verb = parts[:2]
        if verb == "GRIDVIEW":
            if not self.view_tag or parts[2:3] != [f"#{self.view_tag}"]:
                return False
            self._stop("timer")
            self.view_tag = None
            try:
                if not self._online() or self.session is not self.desk.proc:
                    raise ValueError("Moteur remplacé. Relire la grille.")
                if state != "OK":
                    raise ValueError(" ".join(parts[3:]) or "Lecture refusée.")
                view = snapshot(parts[3:], self.requested)
                if self.session_revision is not None and view.revision < self.session_revision:
                    raise ValueError("Révision de grille périmée. Actualiser.")
                self.session_revision = view.revision
                self.display(view)
            except ValueError as error:
                self._failed(str(error))
            return True
        if state == "ERR":
            if verb == "GRIDEDIT" or msg.startswith("ERR commande appliquée"):
                reason = " ".join(parts[2:] if verb == "GRIDEDIT" else parts[1:])
                self._reload(reason[:200], ERROR, 0)
            return False
        if state != "OK":
            return False
        if verb.startswith("page="):
            match = re.search(r"\brevision=([0-9]{1,20})\b", msg)
            if self.ready and match and int(match[1]) != self.view.revision:
                self._reload()
        elif self.sending and msg == "OK " + self.sending:
            notice = {"SET": "Dégradé appliqué au programmeur.",
                      "STOREGROUP": "Groupe mémorisé avec sa répartition.",
                      "GROUP": "Groupe rappelé dans le programmeur."}
            follow = self.sending.startswith(("GRID ROTATE ", "GRID TRANSLATE "))
            self._reload(notice.get(verb, "Grille actualisée."), LIVE, 0, follow=follow)
        elif edited(parts):
            reset = verb in ("LOAD", "RESTORE", "RESUME", "STANDBY", "RECOVER")
            if reset:
                self.marked = []
            self._reload(group=0 if reset else None)
        return False

    def _guard(self, *, marking=False, recall=False):
        if not self.ready or not self.view or not self._online() or self.session is not self.desk.proc:
            raise ValueError("Relire la grille ou attendre le moteur avant d’éditer.")
        if self.view.group and not recall:
            raise ValueError("Groupe en consultation. Le rappeler avant de l’éditer.")
        if self.dirty and not marking:
            raise ValueError("Valider ou annuler les positions en attente.")

    def _send(self, command):
        if len(command.encode()) > 60000:
            raise ValueError("Édition trop longue. Réduire le nombre de projecteurs.")
        self._lock()
        self.sending = command
        self.state.configure(text="Validation…", fg=GOLD)
        self.queue_draw()
        self.timer = self.win.after(3000, self.expire)
        self.desk.dispatch(f"GRIDEDIT {self.view.revision} {command}")

    def _action(self, prepare, *, recall=False, marking=False):
        try:
            self._guard(recall=recall, marking=marking)
            command = prepare()
            if command:
                self._send(command)
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def cells_context(self):
        self._guard()
        if self.view_tag or self.sending or self.reload_task or self.drag:
            raise ValueError("Terminer le geste ou attendre la grille avant de choisir des cellules.")
        return self.view, self.session

    def open_cells(self):
        try:
            self.cells_context()
        except ValueError as exc:
            self.say(str(exc), GOLD)
            return
        if self.cells:
            if self.cells.win.state() == "iconic":
                self.cells.win.deiconify()
            self.cells.win.lift()
            return
        if __package__:
            from .grid_cells import GridCells
        else:
            from grid_cells import GridCells
        self.cells = GridCells(self)
        self.cells.refresh()

    def cancel_cells(self):
        if self.cells:
            self.cells.cancel()

    def apply_cells(self, source, view, session, points):
        current, process = self.cells_context()
        if source is not self.cells or current is not view or process is not session:
            raise ValueError("Le contexte a changé. Relire les matrices.")
        self._send(map_command(points))

    def _shelf(self, groups):
        for child in self.shelf.winfo_children():
            child.destroy()
        self.group_picker.configure(values=list(groups) or ["1"])
        if not groups:
            _caption(self.shelf, "Aucun groupe mémorisé")
        for g, size in list(groups.items())[:2]:
            button = _button(self.shelf, f"G{g} · {size}", lambda g=g: self.inspect(g))
            if self.compact:
                button.pack_configure(ipady=0)
        if len(groups) > 2:
            _caption(self.shelf, f"+{len(groups)-2}")

    def _index(self, points):
        # Les mouvements du plan relisent ces index sans reparcourir le parc.
        self.points = points
        self.positions = {point: i for i, point in points.items()}
        self.order_by_id = {i: rank for rank, i in enumerate(points, 1)}
        self.bounds = tuple(max((p[a] for p in points.values()), default=0) for a in (0, 1))
        self.minimum = tuple(min((p[a] for p in points.values()), default=0) for a in (0, 1))
        self.first_by_plane = {}
        for p in points.values():
            self.first_by_plane.setdefault(p[2], p)

    def display(self, view):
        previous = self.view
        self.view = view
        self._index(view.points)
        self.ready = True
        self.state.configure(text=("AVEUGLE" if view.blind else "DIRECT") +
                             (f"   /   G{view.group} · consultation" if view.group else ""),
                             fg=GOLD if view.blind or view.group else LIVE)
        self._shelf(view.groups)
        same = previous and previous.group == view.group and previous.blind == view.blind
        # Mapping equality ignores selection order. The same occupied slots
        # in a different order change the gradient and invalidate old marks.
        same_order = (same and len(previous.points) == len(self.points)
                      and all(a == b for a, b in zip(previous.points, self.points)))
        if not same_order or previous.points != view.points:
            # Suivre l'ancre uniquement sur la réponse à notre propre déplacement.
            if not (same_order and self.follow_marks == view.revision):
                self.marked = []
            p = self.points[self.marked[0]] if self.marked else next(iter(self.points.values()), (0, 0, 0))
            self._focus(p)
        self.follow_marks = None
        self._load_spread(view.spread)
        if self.feedback:
            self.say(*self.feedback)
            self.feedback = None
        elif view.group:
            self.say("Consultation seule. « Rappeler » remplace la sélection du programmeur.", GOLD)
        elif not self.points:
            self.say("Saisir des ID, par exemple 7 2 12-16, ou choisir tout le patch.")
        elif len(self.points) > 1024:
            self.say("Grand parc. Utiliser Cible puis Pivoter ou Translater sur toute la grille, les marques ou le groupe choisi.")
        else:
            self.say("Marquer un appareil puis cliquer dans une case vide ou le faire glisser. Maj ou Multi étend la marque.")

    def inspect(self, group=None):
        try:
            g = group if group is not None else number(self.group.get(), "Groupe", 1)
            self.group.set(str(g))
            self.request(g)
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def recall(self):
        def prepare():
            group = number(self.group.get(), "Groupe", 1)
            if self.view.group and self.view.group != group:
                raise ValueError(f"Consulter le groupe {group} avant de le rappeler.")
            return f"GROUP {group}"
        self._action(prepare, recall=True)

    def store(self):
        def prepare():
            if not self.points:
                raise ValueError("Sélection vide. Sélectionner des appareils avant de mémoriser.")
            group = number(self.group.get(), "Groupe", 1)
            if group in self.view.groups and self.overwrite != group:
                self.overwrite = group
                self.store_button.configure(text="Remplacer")
                self.say(f"Le groupe {group} existe. Appuyer sur Remplacer pour confirmer son écrasement.", GOLD)
                return None
            return f"STOREGROUP {group}"
        self._action(prepare)

    def select(self, op=""):
        def prepare():
            if op in ("ALL", "REMOVE ALL"):
                return "SELECT " + op
            if op not in ("", "ADD", "REMOVE"):
                raise ValueError("Opération de sélection invalide.")
            return " ".join(s for s in ("SELECT", op, selection(self.ids.get())) if s)
        self._action(prepare)

    def fit(self):
        def prepare():
            width = number(self.width.get(), "Largeur", 1)
            h = self.height.get()
            return f"GRID FIT {width}" + (" " + str(number(h, "Hauteur", 1)) if h else "")
        self._action(prepare)

    @staticmethod
    def _choice(choices, var):
        value = choices.get(var.get())
        if value is None:
            raise ValueError("Choisir une option de la liste.")
        return value

    def _order_changed(self, *_):
        by_block = ORDERS.get(self.order.get()) in ("CENTER", "EDGES")
        self.order_field.state(["!disabled"] if by_block else ["disabled"])
        if by_block:
            self.say("Indiquer la taille des blocs à côté du parcours. Les appareils d’un bloc gardent leur ordre.")

    def reorder(self):
        def prepare():
            order = self._choice(ORDERS, self.order)
            size = ""
            if order in ("CENTER", "EDGES"):
                size = f' BLOCK {number(self.order_block.get(), "Taille des blocs", 1)}'
            return f"GRID ORDER {order}{size}"
        self._action(prepare)

    def _scope(self):
        if not self.points:
            raise ValueError("Aucun appareil à transformer.")
        scope = self._choice(TARGETS, self.scope)
        if scope == "MARKS":
            return " ONLY " + marked_ids(self.points, self.marked)
        if scope == "GROUP":
            group = number(self.group.get(), "Groupe", 1)
            if group not in self.view.groups:
                raise ValueError("Choisir un groupe mémorisé en haut de la fenêtre.")
            if self.view.groups[group] > len(self.points):
                raise ValueError("Tous les appareils du groupe doivent être sélectionnés.")
            return f" ONLY GROUP {group}"
        return ""

    def rotate(self):
        def prepare():
            turn = self._choice(ROTATIONS, self.turn_angle)
            return f"GRID ROTATE {turn}{self._scope()}"
        self._action(prepare)

    def translate(self):
        def prepare():
            deltas = tuple(signed(v.get(), "Δ" + a) for v, a in zip(self.delta, "XYZ"))
            if not any(deltas):
                raise ValueError("Saisir au moins un déplacement non nul.")
            scope = self._scope()
            marks = self.marked if TARGETS[self.scope.get()] == "MARKS" else None
            return translation_command(self.points, deltas, marks) + scope
        self._action(prepare)

    def permute(self):
        self._action(lambda: "GRID " + self._choice(TRANSFORMS, self.transform))

    def shuffle(self):
        self._action(lambda: f'GRID SHUFFLE {number(self.seed.get(), "Graine", 0, 2**32-1)}')

    def _load_spread(self, spread):
        self.syncing = True
        self.axis.set("Ordre" if spread.axis == "ORDER" else spread.axis)
        self.block.set(str(spread.block))
        self.wings.set(str(spread.wings))
        self.cycle.set(str(spread.cycle) if spread.cycle else "")
        self.offset.set(str(spread.offset))
        self.reverse.set(spread.reverse)
        self.syncing = False
        self.preview_changed()

    def _spread(self):
        if not self.points:
            raise ValueError("Aucun projecteur dans cette sélection.")
        return Spread(self._choice(AXES, self.axis), number(self.block.get(), "Bloc", 1),
                      number(self.wings.get(), "Ailes", 1, 32), self.reverse.get(),
                      number(self.cycle.get(), "Groupes", 1) if self.cycle.get() else 0,
                      signed(self.offset.get(), "Décalage"))

    def _levels(self):
        attr = self.attribute.get()
        if attr not in ATTRIBUTES:
            raise ValueError("Attribut inconnu.")
        return attr, number(self.start.get(), "Départ"), number(self.end.get(), "Arrivée")

    def preview_changed(self, *_):
        if self.syncing or self.closed:
            return
        self.preview, self.distributed, self.ribbon_values = {}, False, ()
        try:
            spread = self._spread()
            order, span = ranks(self.points, spread)
            attr, a, b = self._levels()
            self.preview = gradient(order, span, a, b)
            self.ribbon_values = tuple(self.preview.values())
            self.distributed = self.view is not None and self.view.spread == spread
            label = (f"{attr}   ·   {min(self.preview.values())} – {max(self.preview.values())}"
                     if self.distributed else "Aperçu local. Répartir avant d’appliquer.")
            self.spread_status.configure(text=label, fg=DIM if self.distributed else GOLD)
        except ValueError as exc:
            self.spread_status.configure(text=str(exc), fg=GOLD)
        self._enable()
        self.queue_draw()

    def distribute(self):
        def prepare():
            s = self._spread()
            ranks(self.points, s)
            return (f"DISTRIBUTE {s.axis} BLOCK {s.block} WINGS {s.wings}"
                    + (f" GROUPS {s.cycle}" if s.cycle else "")
                    + (f" OFFSET {s.offset}" if s.offset else "")
                    + (" REVERSE" if s.reverse else ""))
        self._action(prepare)

    def apply(self):
        def prepare():
            s = self._spread()
            if s != self.view.spread:
                raise ValueError("Répartir avant d’appliquer le dégradé.")
            attr, a, b = self._levels()
            return f"SET {attr} {a} THRU {b}"
        self._action(prepare)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.cells:
            self.cells.close()
        for key in ("timer", "redraw", "reload_task", "health"):
            self._stop(key)
        if getattr(self.desk, "gridview", None) is self:
            self.desk.gridview = None
        self.win.destroy()

    # Navigation et marquage n’agissent que dans cette fenêtre.
    def _metrics(self):
        width = max(1, self.canvas.winfo_width())
        height = max(1, self.canvas.winfo_height())
        if width == 1:
            width, height = 560, 290
        dx, dy = self.cell, self.cell * 3 // 4
        return width, height, dx, dy, max(1, (width-46)//dx), max(1, (height-26)//dy)

    def _target(self, point):
        for var, value in zip(self.target, point):
            var.set(str(value))

    def _destination(self):
        return tuple(signed(v.get(), a) for v, a in zip(self.target, "XYZ"))

    def _focus(self, point):
        _, _, _, _, nx, ny = self._metrics()
        self._target(point)
        self.origin = [max(-65535 if min(point[a], self.minimum[a]) < 0 else 0, point[a]-n//2)
                       for a, n in enumerate((nx, ny))] + [point[2]]

    def locate(self):
        try:
            self._focus(self._destination())
            self.isometric = False
            self.queue_draw()
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def plane(self, delta):
        self.isometric = False
        self.origin[2] = min(65535, max(-65535, self.origin[2] + delta))
        self.target[2].set(str(self.origin[2]))
        self.queue_draw()

    def next_plane(self):
        planes = sorted(self.first_by_plane)
        if planes:
            z = next((z for z in planes if z > self.origin[2]), planes[0])
            self._focus(self.first_by_plane[z])
            self.plane(0)

    def toggle_projection(self):
        if not self.isometric and len(self.points) > 1024:
            self.say("La vue 3D accepte jusqu’à 1 024 appareils. Utiliser les plans Z.", GOLD)
            return
        self.isometric = not self.isometric
        self.queue_draw()

    def turn(self):
        self.rotation = (self.rotation+1) % 4
        self.queue_draw()

    def zoom(self, step):
        self.cell = min(130, max(66, self.cell + 8*step))
        self.queue_draw()

    def scroll(self, axis, action, value, unit=None):
        if self.isometric:
            return
        visible = self._metrics()[4+axis]
        if action == "moveto":
            first, extent = self._extent(axis, visible)
            position = first + round(float(value) * extent)
        else:
            position = self.origin[axis] + int(value) * (max(1, visible-1) if unit == "pages" else 1)
        self.origin[axis] = max(-65535, min(65536-visible, position))
        self.queue_draw()

    def _extent(self, axis, visible):
        first = max(-65535, min(self.minimum[axis], self.origin[axis], 0)-visible)
        end = min(65536, max(self.bounds[axis]+visible, self.origin[axis]+visible, visible*2))
        return first, end-first

    def wheel(self, event, axis=1):
        self.scroll(axis, "scroll", -1 if event.delta > 0 else 1)
        return "break"

    def _hit(self, event):
        _, _, dx, dy, nx, ny = self._metrics()
        x, y = (event.x-46)//dx, (event.y-26)//dy
        if 0 <= x < nx and 0 <= y < ny:
            return (self.origin[0]+x, self.origin[1]+y, self.origin[2])
        return None

    def press(self, event):
        if not self.ready:
            return
        self.canvas.focus_set()
        self.drag = None
        if self.isometric:
            for ident, (x, y) in reversed(self.projected.items()):
                if (event.x-x)**2 + (event.y-y)**2 <= max(18, self.cell//5)**2:
                    self.marked = [ident]
                    self._focus(self.points[ident])
                    self.isometric = False
                    self.queue_draw()
                    break
            return
        pos = self._hit(event)
        if pos is None:
            return
        self._target(pos)
        ident = self.positions.get(pos)
        if ident is None:
            if self.marked:
                self.move()
            return
        if self.multi.get() or event.state & 1:
            if ident in self.marked:
                # En mode Multi, attendre le relâchement pour différencier
                # le retrait d’une marque du glissement de tout le bloc.
                self.drag = ident, pos, True
                return
            self.marked.append(ident)
        elif ident not in self.marked:
            self.marked = [ident]
        self.marked.remove(ident)
        self.marked.insert(0, ident)
        if not self.view.group:
            self.drag = ident, pos, False
        self.queue_draw()

    def motion(self, event):
        if self.drag:
            self.canvas.delete("ghost")
            dest = self._hit(event)
            if dest:
                x, y, z = dest
                self.canvas.create_text(event.x+12, event.y-12, text=f"{x} · {y} · {z}",
                                        fill=GOLD, anchor="sw", tags="ghost",
                                        font=("Helvetica", 14, "bold"))

    def release(self, event):
        self.canvas.delete("ghost")
        if self.drag:
            anchor, pos, toggle = self.drag
            self.drag = None
            dest = self._hit(event)
            if toggle and dest == pos and anchor in self.marked:
                self.marked.remove(anchor)
                self.queue_draw()
            elif dest and dest != pos and anchor in self.marked:
                self.marked.remove(anchor)
                self.marked.insert(0, anchor)
                self._target(dest)
                self.move()

    def unmark(self):
        self.drag = None
        self.marked = []
        self.queue_draw()

    def _stage(self, positions):
        map_command(positions)  # même capacité que GRID MAP
        if self.cells:
            self.cells.invalidate("Un tracé local a changé. Le terminer avant de relire les matrices.")
        self._index(positions)
        self._cancel_overwrite()
        self._load_spread(Spread() if self.dirty else self.view.spread)
        if self.dirty:
            self.say("Tracé local. Valider les positions remplacera la grille et remettra la répartition sur Ordre.", GOLD)
        else:
            self.say("Positions initiales rétablies.")

    def move(self):
        try:
            self._guard(marking=True)
            if not self.marked:
                raise ValueError("Marquer l’appareil de départ.")
            if len(self.points) > 1024:
                raise ValueError("Au-delà de 1 024 appareils, choisir Cible → Marques puis Translater.")
            target = self._destination()
            result = translate(self.points, self.marked, self.marked[0], target)
            if result != self.points:
                self._stage(result)
                _, _, _, _, nx, ny = self._metrics()
                if (target[2] != self.origin[2] or self.isometric
                        or not 0 <= target[0]-self.origin[0] < nx
                        or not 0 <= target[1]-self.origin[1] < ny):
                    self.locate()
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def swap_marks(self):
        try:
            self._guard(marking=True)
            if len(self.marked) != 2:
                raise ValueError("Marquer deux appareils en mode Multi.")
            a, b = self.marked
            positions = self.points.copy()
            positions[a], positions[b] = positions[b], positions[a]
            self._stage(positions)
            self._target(positions[a])
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def cancel(self):
        if self.ready and self.dirty:
            self._stage(self.view.points)
            self.unmark()
            self._focus(next(iter(self.points.values())))

    def commit(self):
        def prepare():
            if not self.dirty:
                raise ValueError("Aucune position à valider.")
            return map_command(self.points)
        self._action(prepare, marking=True)

    # Rendu borné au rectangle visible, même avec une case à X=65 535.
    def queue_draw(self, *_):
        if self.redraw is None and not self.closed:
            self.redraw = self.win.after_idle(self.draw)

    @staticmethod
    def _color(value):
        if value is None:
            return EDGE
        return "#{:02x}{:02x}{:02x}".format(
            *(a+(b-a)*value//65535 for a, b in ((55, 121), (86, 230), (135, 188))))

    def draw(self):
        self.redraw = None
        self.canvas.delete("all")
        self.ribbon.delete("all")
        self.projected = {}
        if len(self.points) > 1024:
            self.isometric = False
        self.projection.configure(text="Vue XY" if self.isometric else "Vue 3D")
        self.plane_title.configure(text="Ensemble" if self.isometric else f"Z {self.origin[2]}")
        planes = len(self.first_by_plane)
        self.total.configure(text=f"{len(self.points)} ID   ·   {planes} plan" + ("s" if planes != 1 else ""))
        self._enable()
        if not self.ready:
            self.canvas.create_text(46, 26, anchor="nw", fill=DIM, text=self.state["text"])
            self.detail.configure(text="Édition verrouillée jusqu’à réception de la grille.")
            return
        values = self.ribbon_values
        if values:
            width = max(1, self.ribbon.winfo_width())
            n = min(len(values), width)
            for j in range(n):
                color = self._color(values[j*(len(values)-1)//max(1,n-1)])
                self.ribbon.create_rectangle(j*width//n, 1, (j+1)*width//n, 26,
                                             fill=color, outline="")
        if self.isometric:
            self._draw_isometric()
        else:
            self._draw_xy()
        if self.isometric:
            detail = "Cliquer sur un ID pour rejoindre son plan Z. « Vue ↻ » change uniquement la représentation."
        elif self.marked:
            ident = self.marked[0]
            x, y, z = self.points[ident]
            detail = (f"{len(self.marked)} marqué(s)   ·   Ancre {ident}   ·   X {x}  Y {y}  Z {z}"
                      f"   ·   Aperçu {self.attribute.get()} {self.preview.get(ident, '—')}")
        else:
            detail = "Cases   /   ID, rang dans la sélection et valeur prévue. Les trous conservent leur place."
        self.detail.configure(text=detail, fg=GOLD if self.dirty else DIM)

    def _draw_xy(self):
        _, _, dx, dy, nx, ny = self._metrics()
        for axis, visible, scrollbar in ((0, nx, self.hscroll), (1, ny, self.vscroll)):
            self.origin[axis] = min(self.origin[axis], 65536-visible)
            first, extent = self._extent(axis, visible)
            start = self.origin[axis]-first
            scrollbar.set(start/extent, (start+visible)/extent)
        ox, oy, z = self.origin
        c = self.canvas
        c.create_text(21, 13, fill=DIM, text="Y / X")
        for col in range(nx):
            c.create_text(46+(col+.5)*dx, 13, fill=DIM, text=str(ox+col))
        order = self.order_by_id
        marks = set(self.marked)
        for row in range(ny):
            top = 26 + row*dy
            c.create_text(22, top+dy/2, fill=DIM, text=str(oy+row))
            for col in range(nx):
                left = 46 + col*dx
                ident = self.positions.get((ox+col, oy+row, z))
                marked = ident in marks
                c.create_rectangle(left+2, top+2, left+dx-3, top+dy-3,
                                   fill=PANEL if ident else FIELD,
                                   outline=appearance.ACCENT if marked else EDGE, width=2 if marked else 1)
                if ident is None:
                    c.create_oval(left+dx/2-2, top+dy/2-2, left+dx/2+2, top+dy/2+2,
                                  fill=EDGE, outline="")
                    continue
                value = self.preview.get(ident)
                c.create_rectangle(left+6, top+5, left+dx-7, top+9, fill=self._color(value), outline="")
                c.create_text(left+dx/2, top+dy*.42, text=str(ident),
                              fill=appearance.ACCENT if marked else INK, font=("Helvetica", 15, "bold"))
                caption = str(value) if value is not None else "—"
                if dx >= 82 and len(caption)+len(str(order[ident])) <= 8:
                    caption = f"{order[ident]} · {caption}"
                c.create_text(left+dx/2, top+dy*.73, fill=DIM, text=caption, font=("Helvetica", 11))

    def _draw_isometric(self):
        self.hscroll.set(0, 1)
        self.vscroll.set(0, 1)
        if not self.points:
            return
        w, h = self._metrics()[:2]
        coords = []
        for i, (x, y, z) in self.points.items():
            for _ in range(self.rotation):
                x, y = -y, x
            coords.append((x+y+z, i, (x-y)*.8660254, (x+y)*.5-z))
        xs, ys = zip(*[(x,y) for _, _, x, y in coords])
        cx, cy = (max(xs)+min(xs))/2, (max(ys)+min(ys))/2
        scale = max(.0001, min((w-64)/max(1, max(xs)-min(xs)), (h-64)/max(1, max(ys)-min(ys))))
        labelled = len(coords) <= 100
        radius = self.cell // (5 if labelled else 12)
        for _, i, vx, vy in sorted(coords):
            x, y = w/2+(vx-cx)*scale, h/2+(vy-cy)*scale
            self.projected[i] = x, y
            color = self._color(self.preview.get(i))
            self.canvas.create_oval(x-radius, y-radius, x+radius, y+radius, fill=color,
                                    outline=appearance.ACCENT if i in self.marked else FIELD, width=2)
            if labelled:
                self.canvas.create_text(x, y, text=str(i), fill=appearance.text_on_swatch(color),
                                        font=("Helvetica", 11 if i < 1000 else 9, "bold"))
