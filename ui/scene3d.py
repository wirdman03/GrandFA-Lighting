"""Vue de scène locale. Toutes les coordonnées sont en mètres, Z vers le haut."""
from bisect import bisect_left
import json
import math
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import profiles, scene_masks, scene_optics
    from .local_files import LocalSetting
    from .gridview import number
    from .scene_render import (FLOOR, ROOM, Camera, Viewport, aim, anchored, clip_floor, footprint,
                               inside, last_inside, light, optical_pose, optics, sample, sampling)
else:
    import profiles
    import scene_masks
    import scene_optics
    from local_files import LocalSetting
    from gridview import number
    from scene_render import (FLOOR, ROOM, Camera, Viewport, aim, anchored, clip_floor, footprint,
                              inside, last_inside, light, optical_pose, optics, sample, sampling)

BG, SKY, INK = "#050506", "#080e16", "#f2f2f6"
GREEN, AMBER, MUTED = "#79e6bc", "#ffcb78", "#94aabc"
LIMITS = ((-8, 8), (-5, 5), (0.5, 7), (-360, 360), (0, 45))
PAGE = 32
MAX_FILE = 2 * 1024 * 1024


def key(universe, fixture):
    return scene_optics.key(universe, fixture)


def validate(pose):
    if (not isinstance(pose, (tuple, list)) or len(pose) != len(LIMITS)
            or any(type(v) not in (int, float) or not lo <= v <= hi
                   for v, (lo, hi) in zip(pose, LIMITS))):
        raise ValueError("X ±8 m   Y ±5 m   Z 0,5–7 m   Azimut ±360°   Inclinaison 0–45°")
    return tuple(pose)


def default_pose(index, count):
    row, column = divmod(index, 8)
    width = min(8, count - 8 * row)
    return ((column - (width - 1) / 2) * 1.65, 3 - row * 1.8, 5.4, 0, 23)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Entrée en double")
    return result


class Plan:
    """Le fichier n'est créé qu'à la première modification explicite."""
    def __init__(self, folder):
        self.path = Path(folder) / "lanterne-scene-v1.json"
        self.poses = {}
        self.blocked = False
        try:
            self._setting = LocalSetting(self.path, MAX_FILE)
            self.original = self._setting.read()
            if self.original is None:
                return
            data = json.loads(self.original, object_pairs_hook=_unique)
            if (not isinstance(data, dict) or set(data) != {"version", "positions"}
                    or type(data["version"]) is not int or data["version"] != 1
                    or not isinstance(data["positions"], dict)):
                raise ValueError("Format incorrect")
            parsed = {}
            for name, pose in data["positions"].items():
                u, i, a, kind = name.split("/")
                if (not 1 <= int(u) <= 32768
                        or not profiles.valid((int(i), int(a), kind))
                        or name != key(int(u), (int(i), int(a), kind))):
                    raise ValueError("Adresse incorrecte")
                parsed[name] = validate(pose)
            self.poses = parsed
        except (ValueError, OSError, RecursionError):
            self.blocked = True

    def change(self, name, pose):
        if self.blocked:
            raise ValueError("Plan illisible, écriture désactivée")
        scene_optics.mode_for(name)
        updated = self.poses.copy()
        if pose is None:
            updated.pop(name, None)
        else:
            updated[name] = validate(pose)
        raw = json.dumps({"version": 1, "positions": updated}, sort_keys=True).encode()
        if len(raw) > MAX_FILE:
            raise ValueError("Plan trop grand")
        self._setting.publish(raw, self.original)
        self.original, self.poses = raw, updated


def tint(rgb, factor, base=(8, 14, 22)):
    return "#" + "".join(f"{min(255, int(b+v*factor)):02x}" for v, b in zip(rgb, base))


class Role(NamedTuple):
    anchor: int
    count: int
    departure: int
    total: int
    head_universe: int
    here: int


def _roles(universe, patch, marked, rows):
    """Check the visible projection of each M5 block, without fetching any other universe."""
    if not rows and not marked:
        return {}
    if (not marked or len(rows) != len(marked)+2 or rows[:2] != ["M5", str(len(marked))]):
        raise ValueError("Liste des rôles M5 incomplète.")
    profiles_by_id = {i: token for i, _, token in patch}
    groups, seen = {}, set()
    for row in rows[2:]:
        fields = row.split(":")
        i, anchor, count, departure, total, head_u = (number(n, "Bloc M5", 1) for n in fields)
        if (row != f"{i}:{anchor}:{count}:{departure}:{total}:{head_u}"
                or i not in marked or i in seen or not 2 <= total <= 32 or not total < count <= 512
                or not anchor <= i < anchor+count <= 65536 or head_u > 32768
                or departure > total or (departure == 1 and head_u != universe)
                or (i <= anchor+1 and departure != 1)
                or (i != anchor and i-anchor < departure) or anchor+count-1-i < total-departure):
            raise ValueError("Rôle ou rang M5 incohérent.")
        layout = profiles.parse(profiles_by_id[i])
        if i == anchor:
            if not any(1 in offsets for offsets in layout.values()):
                raise ValueError("Départ de tête M5 incorrect.")
        elif not (profiles.ADDITIVE | {"DIM"}).intersection(layout):
            raise ValueError("Pixel M5 sans couleur ni gradateur.")
        seen.add(i)
        groups.setdefault(anchor, []).append((i, departure, count, total, head_u))
    result, end = {}, 0
    ids = sorted(profiles_by_id)
    for anchor in sorted(groups):
        members = sorted(groups[anchor])
        first, _, count, total, head_u = members[0]
        if (anchor < end or (first == anchor) != (head_u == universe)
                or (first == anchor and (len(members) < 2 or members[1][0] != anchor+1))
                or bisect_left(ids, anchor+count)-bisect_left(ids, anchor) != len(members)):
            raise ValueError("Ancre ou groupe M5 incomplet.")
        end = anchor+count
        here = len(members) - int(first == anchor)
        previous = None
        for i, departure, size, breaks, u in members:
            if (count, total, head_u) != (size, breaks, u):
                raise ValueError("Départs M5 incompatibles.")
            if previous is not None:
                gap, step = i-previous, departure-last
                if not (0 <= step <= gap and (gap == 1 or step >= 2)):
                    raise ValueError("Plage de pixels M5 incomplète.")
            previous, last = i, departure
            result[i] = Role(anchor, count, departure, total, head_u, here)
        if (not here or (last == total) != (previous == end-1)):
            raise ValueError("Fin de groupe M5 incohérente.")
    return result


def scene_snapshot(universe, message):
    """Compatibility view for callers that do not draw emitters."""
    return _snapshot(universe, message)[:4]


def _snapshot(universe, message):
    """Un plan, ses positions et sa révision doivent provenir de la même réponse."""
    if not isinstance(message, str) or len(message) > 2*1024*1024:
        raise ValueError("Relevé de scène hors limites.")
    line, mark, poses = message.partition(" POSES ")
    rig = line.split(maxsplit=516)
    entries = poses.split(maxsplit=1028)
    if (not mark or len(rig) > 516 or len(entries) > 1028 or rig[:4] != ["OK", "SCENE", "RIG", str(universe)]
            or len(entries) < 2 or entries[0] != str(universe)
            or not entries[-1].startswith("revision=")):
        raise ValueError("Relevé de scène incomplet.")
    revision = number(entries[-1][9:], "Révision", 0, 2**64-1)
    patch = tuple(profiles.rig(line))
    ids = {f[0] for f in patch}
    if len(rig)-4 != len(patch) or len(ids) != len(patch) or len(ids) > 512:
        raise ValueError("Patch de scène incomplet.")
    end = 0
    for _, address, token in sorted(patch, key=lambda item: item[1]):
        if address <= end:
            raise ValueError("Chevauchement des adresses DMX.")
        end = address+profiles.span(token)-1
    points, origins, marked = {}, {}, set()
    split = entries.index("M5") if "M5" in entries else len(entries)-1
    for item in entries[1:split]:
        raw, source, *fields = item.split("@")
        ident = number(raw, "ID", 1)
        if ident not in ids or ident in origins:
            raise ValueError("Position en double ou sans appareil.")
        if source in ("MVR5", "MVRLIMIT5", "USER5", "OUTSIDE5"):
            source = source[:-1]
            marked.add(ident)
        if source in ("MVR", "MVRLIMIT", "USER"):
            points[ident] = validate(tuple(map(float, fields)))
        elif source != "OUTSIDE" or fields:
            raise ValueError("Type de position inconnu.")
        origins[ident] = source
    return revision, patch, points, origins, _roles(universe, patch, marked, entries[split:-1])


class Edit(NamedTuple):
    revision: int
    fixture: tuple
    before: tuple | None
    after: tuple | None
    undo: bool


class Scene3D:
    def __init__(self, parent, directory, desk=None):
        self.desk = desk
        self.plan = Plan(directory)
        self.optic_store = scene_optics.Store(directory)
        self.optic_editor = None
        self.closed = False
        self.patch, self.frame, self.universe = (), None, 1
        self.mounts, self.origins, self.mount_patch = {}, {}, ()
        self.mount_universe = self.revision = self.selection_revision = None
        self.last_read = None
        self.roles, self.suspended = {}, False
        self.process = self.pending = self.last_edit = None
        self.acknowledged = False
        self.history = []
        self.initial = ()
        self.page = self.selected = 0
        self.yaw, self.pitch, self.zoom = 18, 26, 1
        self.ortho, self.offset = False, (0, 0)
        self.drag = self.repeat = None
        self.targets, self.hits, self.labels, self.spots = [], [], [], ()
        self.floor_camera = self.saved_camera = None
        self.refine = self.expiry = self.redraw = None
        self.viewport = self.image_key = self.small = self.large = None
        self.win = tk.Toplevel(parent, bg=BG, padx=10, pady=7)
        self.win.title("GrandFA   /   Implantation 3D")
        self.win.geometry(f"{max(936, min(990, self.win.winfo_screenwidth()-40))}x"
                          f"{max(586, min(674, self.win.winfo_screenheight()-88))}")
        self.win.minsize(936, 586)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed)
        self.win.bind("<Unmap>", self.cancel_drag)
        self.win.bind("<FocusOut>", self.cancel_drag)
        self.show_ids = tk.BooleanVar(self.win, True)
        self.shafts = tk.BooleanVar(self.win, True)
        self.isolate = tk.BooleanVar(self.win, False)
        self.show_aim = tk.BooleanVar(self.win, True)
        self.floor_view = tk.BooleanVar(self.win, False)
        self.gobos = tk.BooleanVar(self.win, False)
        self.build()
        self.draw()
        self.update_controls()
        if not desk and self.plan.blocked:
            self.message("Plan illisible. Écriture désactivée.", AMBER)

    def build(self):
        style = ttk.Style(self.win)
        style.configure("Scene.TButton", font=("Helvetica", -13), padding=(3, 2))
        head = self.row()
        self.status = self.label(head, "En attente du patch", GREEN)
        self.previous = self.button(head, "  ‹  ", lambda: self.turn(-1))
        self.pager = self.label(head, "Page 1 / 1")
        self.next = self.button(head, "  ›  ", lambda: self.turn(1))
        self.label(head, "ID", MUTED)
        self.ids = ttk.Combobox(head, width=7, font=("Helvetica", -14))
        self.ids.pack(side="left", padx=(0, 5), ipady=4)
        self.ids.bind("<<ComboboxSelected>>", self.find)
        self.ids.bind("<Return>", self.find)
        self.button(head, "Trouver", self.find)
        self.plan_button = self.check(head, "Plan au sol", self.floor_view, self.switch_floor)
        nav = self.row()
        for title, action in (("Face", lambda: self.camera(0, 0, True)),
                              ("Dessus", lambda: self.camera(0, 90, True)),
                              ("Orbite", lambda: self.camera(18, 26, False)),
                              ("Cadrer", self.fit), ("Cibler", self.center),
                              ("  −  ", lambda: self.scale(1/1.2)), ("  +  ", lambda: self.scale(1.2))):
            self.button(nav, title, action)
        self.check(nav, "ID", self.show_ids, self.draw)
        self.beams_button = self.check(nav, "Faisceaux", self.shafts, self.draw)
        self.aim_button = self.check(nav, "Visée", self.show_aim, self.draw)
        self.check(nav, "Isoler", self.isolate, self.draw)
        self.canvas = tk.Canvas(self.win, bg=SKY, highlightthickness=0, width=760, height=270)
        self.canvas.pack(fill="both", expand=True, pady=(4, 3))
        self.canvas.bind("<Configure>", self.resize)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Leave>", lambda _: self.canvas.delete("hover"))
        for n in (1, 2, 3):
            self.canvas.bind(f"<ButtonPress-{n}>", self.press)
            self.canvas.bind(f"<B{n}-Motion>", self.orbit)
            self.canvas.bind(f"<ButtonRelease-{n}>", self.release)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Button-4>", self.wheel)
        self.canvas.bind("<Button-5>", self.wheel)
        self.info = self.label(self.row(), "", AMBER)
        self.detail = self.label(self.row(), "", MUTED, 12)
        self.coverage = self.label(self.row(), "Empreinte au sol", GREEN, 12)
        # Preserve the full patch address when the platform substitutes a
        # wider font or a pixel also carries a local optical calibration.
        for item in (self.info, self.detail, self.coverage):
            item.configure(wraplength=890, justify="left")
        masks = self.row()
        self.optic_button = self.button(masks, "Optique…", self.open_optics)
        self.mask_button = self.check(masks, "Gobos fictifs", self.gobos, self.draw)
        self.mask_icon = tk.Canvas(masks, bg=BG, highlightthickness=0, width=86, height=39)
        self.mask_icon.pack(side="left", padx=(4, 9))
        self.mask_note = self.label(masks, "", MUTED, 12)
        self.mask_note.configure(width=1, height=2, justify="left", wraplength=550)
        self.mask_note.pack_configure(fill="x", expand=True)
        bar = self.row()
        self.editors = []
        for column, title in enumerate(("X  /  m", "Y  /  m", "Z  /  m", "Azimut °", "Inclinaison °")):
            bar.columnconfigure(column, weight=1, uniform="coord")
            tk.Label(bar, text=title, bg=BG, fg=MUTED, font=("Helvetica", -12, "bold")).grid(
                row=0, column=column, sticky="w")
            field = ttk.Entry(bar, width=6, font=("Helvetica", -14))
            field.grid(row=1, column=column, sticky="ew", padx=(0, 7), ipady=3)
            field.bind("<Return>", lambda _: self.apply())
            self.editors.append(field)
        actions = tk.Frame(bar, bg=BG)
        actions.grid(row=0, column=5, rowspan=2, sticky="s")
        self.save = self.button(actions, "Enregistrer", self.apply)
        self.reset = self.button(actions, "Position initiale", lambda: self.apply(reset=True))
        self.revert = self.button(actions, "Relire", self.revert_form)
        self.undo_button = self.button(actions, "Annuler la position", self.undo)
        self.hint = self.label(self.row(), "Glisser pour tourner ou déplacer le plan au sol. Toucher une tête ou une tache pour l’identifier.",
                               MUTED, 12)

    def row(self):
        item = tk.Frame(self.win, bg=BG)
        item.pack(fill="x", pady=2)
        return item

    @staticmethod
    def label(row, text, color=INK, size=13):
        item = tk.Label(row, text=text, fg=color, bg=BG, font=("Helvetica", -size, "bold"), anchor="w")
        item.pack(side="left", padx=(0, 7))
        return item

    @staticmethod
    def button(row, title, action):
        item = ttk.Button(row, text=title, command=action, style="Scene.TButton", width=0)
        item.pack(side="left", padx=(0, 4), ipady=3)
        return item

    @staticmethod
    def check(row, title, variable, action):
        item = tk.Checkbutton(row, text=title, variable=variable, command=action, bg=BG, fg=INK,
                              highlightthickness=0, activeforeground=GREEN, activebackground=BG,
                              selectcolor=SKY, disabledforeground=MUTED, font=("Helvetica", -13, "bold"))
        item.pack(side="left", padx=3, ipady=7)
        return item

    def message(self, text, color=MUTED):
        if not self.closed:
            self.hint.configure(text=text[:119], fg=color)

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.optic_editor:
            self.optic_editor.close()
        for token in (self.redraw, self.refine, self.expiry):
            if token:
                self.win.after_cancel(token)
        self.redraw = self.refine = self.expiry = self.pending = None
        self.last_read = self.process = None
        self.viewport = self.image_key = self.small = self.large = None
        self.floor_camera = self.saved_camera = None
        self.spots = ()
        if self.desk is not None and getattr(self.desk, "scene", None) is self:
            self.desk.scene = None
        if destroy:
            self.win.destroy()

    def visible(self):
        return self.patch[PAGE*self.page:PAGE*(self.page+1)]

    def fixture(self):
        current = self.visible()
        return current[self.selected] if current else None

    def optical(self, fixture):
        if not fixture or self.suspended:
            return False
        role = self.roles.get(fixture[0])
        return not role or role.anchor != fixture[0]

    def open_optics(self):
        if not self.optical(self.fixture()):
            return
        if self.optic_editor:
            self.optic_editor.win.lift()
        elif self.fixture() and not self.closed:
            self.optic_editor = scene_optics.Editor(self)

    def emitter(self, index, fixture, data, gobos=False):
        if not self.optical(fixture):
            return None
        model = None
        if self.optic_store.models:
            model = self.optic_store.models.get(key(self.universe, fixture))
        if (index == self.selected and self.optic_editor and self.optic_editor.preview is not None
                and self.optic_editor.current()):
            model = self.optic_editor.preview
        return light(self.pose(index), data, gobos, model)

    def current_revision(self):
        if self.mount_universe == self.universe and self.mount_patch == self.patch:
            return self.revision
        return None

    def pose(self, index):
        fixtures = self.visible()
        ident = fixtures[index][0]
        if self.mount_universe == self.universe and ident in self.mounts:
            return self.mounts[ident]
        name = key(self.universe, fixtures[index])
        return self.plan.poses.get(name, default_pose(index, len(fixtures)))

    def origin(self, fixture):
        if self.mount_universe == self.universe:
            source = self.origins.get(fixture[0])
            if source:
                return {"MVR": "MVR", "MVRLIMIT": "Axe MVR indicatif",
                        "OUTSIDE": "MVR hors plateau", "USER": "Spectacle"}[source]
        return "Plan local" if key(self.universe, fixture) in self.plan.poses else "Indicatif"

    def display(self, universe, frame, patch):
        if self.closed:
            return
        patch = tuple(f for f in patch if profiles.valid(f))[:512] if 1 <= universe <= 32768 else ()
        try:
            frame = bytes(frame) if isinstance(frame, (bytes, bytearray, memoryview, list, tuple)) and len(frame) == 512 else None
            if frame is not None and len(frame) != 512:
                frame = None
        except (TypeError, OverflowError, ValueError):
            frame = None
        if self.desk and self.process is not None and self.process is not self.desk.proc:
            self.invalid("Moteur remplacé. En attente du plan.")
        if (universe, patch) != (self.universe, self.patch):
            old = self.fixture() if universe == self.universe else None
            self.universe, self.patch, self.frame = universe, patch, frame
            if self.mount_universe != universe or self.mount_patch != patch:
                self.revision = None
                self.suspended = self.suspended or bool(self.roles)
                self.mounts, self.origins, self.roles = {}, {}, {}
            elif self.revision is not None:
                self.suspended = False
            self.cancel_pending()
            self.last_edit = None
            self.ids.configure(values=tuple(str(item[0]) for item in patch))
            index = patch.index(old) if old in patch else 0
            self.page, self.selected = divmod(index, PAGE)
            self.select(self.selected)
        elif self.frame != frame:
            self.frame = frame
            self.draw(fast=True)

    def turn(self, step):
        page = (self.page + step) % max(1, math.ceil(len(self.patch)/PAGE))
        if page != self.page:
            self.page = page
            self.select(0)

    def find(self, _=None):
        try:
            ident = number(self.ids.get(), "ID", 1)
            index = next(i for i, f in enumerate(self.patch) if f[0] == ident)
        except (ValueError, StopIteration):
            self.message("Cet ID n’existe pas dans l’univers affiché.", AMBER)
            self.ids.set(str(self.fixture()[0]) if self.fixture() else "")
        else:
            self.page, index = divmod(index, PAGE)
            self.select(index)
            self.center()
        return "break"

    def select(self, index, keep_repeat=False):
        if self.closed:
            return
        self.drag = None
        if not keep_repeat:
            self.repeat = None
        if not 0 <= index < len(self.visible()) and (self.visible() or index != 0):
            return
        self.selected = index
        if self.visible():
            self.ids.current(self.page*PAGE+index)
        else:
            self.ids.set("")
        self.revert_form()
        self.draw()

    def values(self):
        return tuple(e.get() for e in self.editors)

    def dirty(self):
        return bool(self.initial and self.values() != self.initial)

    def revert_form(self):
        pose = self.pose(self.selected) if self.visible() else ()
        for field in self.editors:
            field.configure(state="normal")
            field.delete(0, "end")
        for field, value in zip(self.editors, pose):
            field.insert(0, f"{value:.15g}")
        self.initial = self.values()
        self.selection_revision = self.current_revision()
        self.update_controls()

    def editable(self):
        if self.pending or not self.fixture() or self.closed:
            return False
        if self.desk is None:
            return not self.plan.blocked
        return (not self.desk.closing and self.process is not None and self.process is self.desk.proc
                and self.process.poll() is None and self.selection_revision is not None
                and self.selection_revision == self.current_revision())

    def update_controls(self):
        if self.closed:
            return
        allowed = self.editable()
        position = self.fixture()
        for button in (self.optic_button, self.aim_button):
            button.configure(state="normal" if self.optical(position) else "disabled")
        undoable = bool(self.history) if not self.desk else (
            self.last_edit and self.last_edit.fixture == position and self.last_edit.revision+1 == self.current_revision())
        resettable = (self.origins.get(position[0]) == "USER" if self.desk and position else True)
        for button, enabled in ((self.save, allowed), (self.reset, allowed and resettable),
                                (self.undo_button, undoable and (allowed or not self.desk)),
                                (self.revert, position and not self.pending)):
            button.configure(state="normal" if enabled else "disabled")
        for field in self.editors:
            field.configure(state="normal" if position and not self.pending else "disabled")

    def cancel_pending(self):
        self.pending = None
        self.acknowledged = False
        if self.expiry:
            self.win.after_cancel(self.expiry)
            self.expiry = None

    def invalid(self, reason):
        self.cancel_pending()
        self.selection_revision = self.revision = self.process = self.last_edit = None
        self.suspended = True
        self.update_controls()
        self.message(reason, AMBER)
        if self.optic_editor:
            self.optic_editor.invalidate(redraw=False)
        self.draw()

    def expired(self):
        self.expiry = None
        self.invalid("Position non confirmée. Vérifier le prochain relevé avant de poursuivre.")

    def placements(self, universe, message):
        if self.closed:
            return
        try:
            revision, patch, points, origins, roles = _snapshot(universe, message)
            proc = self.desk.proc if self.desk else None
            snapshot = universe, patch, points, origins, roles
            previous_view = self.mount_universe, self.mount_patch, self.mounts, self.origins, self.roles
            changed = self.suspended or snapshot != previous_view
            if self.last_read and self.last_read[0] is proc:
                _, last_revision, previous = self.last_read
                if revision < last_revision:
                    raise ValueError("Révision de scène périmée.")
                if revision == last_revision and previous[0] == universe and snapshot != previous:
                    raise ValueError("Position modifiée sans nouvelle révision.")
        except (ValueError, OverflowError):
            self.invalid("Plan incomplet ou périmé. Simulation et écriture suspendues.")
            return
        if proc is not self.process:
            self.cancel_pending()
            self.selection_revision = self.last_edit = None
        self.process = proc
        self.last_read = proc, revision, snapshot
        self.mount_universe, self.mount_patch, self.revision = universe, patch, revision
        self.mounts, self.origins, self.roles = points, origins, roles
        self.suspended = self.universe != universe or self.patch != patch
        if self.last_edit and self.last_edit.revision+1 != revision:
            self.last_edit = None
        if self.universe != universe or self.patch != patch:
            return
        synced = False
        if self.pending and self.acknowledged:
            edit = self.pending
            actual = points.get(edit.fixture[0]) if origins.get(edit.fixture[0]) == "USER" else None
            self.cancel_pending()
            if revision == edit.revision+1 and actual == edit.after:
                self.last_edit = None if edit.undo else edit
                synced = self.fixture() == edit.fixture
                self.message("Position confirmée dans le spectacle.", GREEN)
            else:
                self.message("Le relevé ne confirme pas la position envoyée. Vérifier la scène.", AMBER)
        if self.visible() and not self.pending:
            if synced or not self.dirty() and (changed or self.selection_revision != revision):
                self.revert_form()
            elif self.dirty() and self.selection_revision != revision:
                self.message("Spectacle modifié. La saisie reste visible. Relire la position avant d’enregistrer.", AMBER)
        self.update_controls()
        if changed:
            self.draw()

    def receive(self, message):
        if self.closed:
            return False
        if message.startswith("ERR SCENEEDIT "):
            self.invalid(message[14:]+" · Relire la position.")
        elif message.startswith("OK POSITION "):
            parts = message.split()
            edit = self.pending
            try:
                ident = number(parts[2], "ID", 1)
                value = None if parts[3:] == ["RESET"] else validate(tuple(map(float, parts[3:])))
                if not edit or ident != edit.fixture[0] or value != edit.after:
                    raise ValueError("Autre position")
                self.acknowledged = True
            except (ValueError, IndexError):
                self.invalid("Position modifiée ailleurs. Vérification du plan en cours.")
        return False

    def send_position(self, pose, undo=False):
        if not self.editable():
            self.message("Relire le plan et vérifier la position avant de poursuivre.", AMBER)
            return
        current = self.fixture()
        old = self.mounts.get(current[0]) if self.origins.get(current[0]) == "USER" else None
        if old == pose:
            self.message("Cette position est déjà en place.")
            return
        args = "RESET" if pose is None else " ".join(map(str, pose))
        self.pending = Edit(self.revision, current, old, pose, undo)
        self.expiry = self.win.after(5000, self.expired)
        self.update_controls()
        self.message("Vérification de la position par le moteur…")
        self.desk.dispatch(f"SCENEEDIT {self.revision} POSITION {current[0]} {args}")

    def apply(self, reset=False):
        if not self.visible() or self.closed:
            return
        if self.ids.get() != str(self.fixture()[0]):
            self.message("Valider la recherche d’ID avant de modifier une position.", AMBER)
            return
        name = key(self.universe, self.fixture())
        old = self.plan.poses.get(name)
        try:
            pose = None if reset else validate(tuple(float(e.get().replace(",", ".")) for e in self.editors))
            if self.desk is not None:
                self.send_position(pose)
                return
            self.plan.change(name, pose)
        except (ValueError, OSError) as exc:
            self.message(str(exc), AMBER)
            return
        self.history = self.history[-63:] + [(name, old)]
        self.message(f"Position enregistrée   /   {name}", GREEN)
        self.select(self.selected)

    def undo(self):
        if self.fixture() and self.ids.get() != str(self.fixture()[0]):
            self.message("Valider la recherche d’ID avant d’annuler une position.", AMBER)
            return
        if self.desk is not None:
            if (self.last_edit and self.editable() and self.last_edit.fixture == self.fixture()
                    and self.last_edit.revision+1 == self.revision and not self.dirty()):
                self.send_position(self.last_edit.before, undo=True)
            else:
                self.message("Aucune position confirmée à annuler pour cet appareil et cette révision.", AMBER)
            return
        if not self.history:
            self.message("Aucune position à restaurer.")
            return
        name, old = self.history[-1]
        try:
            self.plan.change(name, old)
        except (ValueError, OSError) as exc:
            self.message(str(exc), AMBER)
            return
        self.history.pop()
        self.message(f"Position restaurée   /   {name}", GREEN)
        self.select(self.selected)

    def size(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        return (w, h) if min(w, h) > 1 else (960, 410)

    def view(self):
        return Camera(*self.size(), self.yaw, self.pitch, self.zoom, self.ortho, self.offset, True)

    def camera(self, yaw, pitch, ortho=None):
        self.floor_view.set(False)
        self.saved_camera = None
        self.beams_button.configure(state="normal")
        self.yaw = yaw % 360
        self.pitch = max(0, min(90, pitch))
        self.ortho = self.pitch in (0, 90) if ortho is None else ortho
        self.fit()

    def switch_floor(self):
        if self.floor_view.get():
            self.saved_camera = self.yaw, self.pitch, self.ortho, self.offset, self.zoom
            self.yaw, self.pitch, self.ortho = 0, 90, True
            self.beams_button.configure(state="disabled")
            self.fit()
        else:
            if self.saved_camera:
                self.yaw, self.pitch, self.ortho, self.offset, self.zoom = self.saved_camera
            self.saved_camera = self.drag = self.repeat = None
            self.beams_button.configure(state="normal")
            self.draw()

    def fit(self):
        self.offset, self.zoom = (0, 0), 1
        self.drag = self.repeat = None
        self.draw()

    def center(self):
        if not self.visible():
            return
        self.drag = self.repeat = None
        fixture = self.fixture()
        emitter = self.emitter(self.selected, fixture, profiles.decode(self.frame, fixture))
        p = self.pose(self.selected)[:3]
        q = last_inside(p, emitter.axis) if emitter else p
        self.offset, self.zoom = (0, 0), 1
        cam = self.view()
        points = emitter.ellipse.contour() if emitter and self.floor_view.get() and self.frame else []
        x, y, _ = zip(*(cam.project(point) for point in (points or (p, q))))
        sx, sy, tx, ty = min(x), min(y), max(x), max(y)
        w, h = self.size()
        self.zoom = min(3, max(.55, min(.65*w/max(1, abs(sx-tx)), .65*h/max(1, abs(sy-ty)))))
        self.offset = ((.5-(sx+tx)/(2*w))*self.zoom, (.5-(sy+ty)/(2*h))*self.zoom)
        self.draw()

    def scale(self, factor, x=None, y=None):
        old = self.zoom
        self.zoom = min(3, max(.55, old*factor))
        if self.zoom == old:
            return
        w, h = self.size()
        x, y = (w/2, h/2) if x is None or y is None else (x, y)
        self.offset = anchored(self.offset, self.zoom/old, x, y, w, h)
        self.limit_offset()
        self.drag = self.repeat = None
        self.draw(fast=True)

    def limit_offset(self):
        cam = self.view()
        x, y, _ = zip(*(cam.project(point) for point in ROOM))
        dx = max(.1*cam.width-max(x), min(.9*cam.width-min(x), 0))
        dy = max(.1*cam.height-max(y), min(.9*cam.height-min(y), 0))
        self.offset = self.offset[0]+dx/cam.width, self.offset[1]+dy/cam.height

    def wheel(self, event):
        direction = {4: 1, 5: -1}.get(getattr(event, "num", None), getattr(event, "delta", 0))
        if direction:
            self.scale(1.12 if direction > 0 else 1/1.12, event.x, event.y)
        return "break"

    def resize(self, _):
        self.drag = self.repeat = None
        self.queue_draw()

    def queue_draw(self):
        if not self.closed and self.redraw is None:
            self.redraw = self.win.after(12, self.quick_draw)

    def quick_draw(self):
        self.redraw = None
        self.draw(fast=True)

    def cancel_drag(self, event):
        if event.widget == self.win:
            self.drag = None

    def press(self, event):
        self.canvas.delete("hover")
        pan = getattr(event, "num", 1) in (2, 3) or bool(getattr(event, "state", 0) & 4)
        self.drag = (event.x, event.y, self.yaw, self.pitch, self.offset, pan, False)

    def orbit(self, event):
        if self.drag is None:
            return
        x, y, yaw, pitch, offset, pan, moved = self.drag
        dx, dy = event.x-x, event.y-y
        if not moved and dx*dx+dy*dy < 25:
            return
        self.drag = (*self.drag[:6], True)
        self.repeat = None
        if pan or self.floor_view.get():
            w, h = self.size()
            self.offset = tuple(max(-2, min(2, value)) for value in (offset[0]+dx/w, offset[1]+dy/h))
            self.limit_offset()
        else:
            self.ortho = False
            self.yaw = (yaw+.35*dx) % 360
            self.pitch = max(4, min(90, pitch+.35*dy))
            self.limit_offset()
        self.queue_draw()

    def at(self, x, y):
        hits = []
        for sx, sy, radius, depth, index in self.hits:
            distance = math.hypot(x-sx, y-sy)
            if distance <= radius:
                hits.append((round(distance, 5), depth, index))
        if hits and not self.floor_view.get():
            return tuple(item[2] for item in sorted(hits))
        for (ax, ay, bx, by), index in self.labels:
            if ax <= x <= bx and ay <= y <= by:
                return (index,)
        if self.floor_camera is None:
            return ()
        point = self.floor_camera.floor(x, y)
        if point is None:
            return ()
        inside_spots = []
        for index, ellipse in self.spots:
            distance = ellipse.distance2(point)
            if distance < 1:
                inside_spots.append((round(distance, 9), index))
        if not inside_spots:
            return tuple(item[2] for item in sorted(hits))
        return tuple(i for _, i in sorted(inside_spots))

    def release(self, event):
        if self.drag is None:
            return
        self.orbit(event)
        *_, pan, moved = self.drag
        self.drag = None
        if moved:
            self.draw()
        elif not pan:
            choices = self.at(event.x, event.y)
            if not choices:
                self.repeat = None
                return
            index = choices[0]
            if self.repeat == choices and self.selected in choices:
                index = choices[(choices.index(self.selected)+1) % len(choices)]
            self.repeat = choices
            if index != self.selected:
                self.select(index, keep_repeat=True)
            if len(choices) > 1:
                self.message(f"{len(choices)} appareils proches. Cliquer à nouveau pour parcourir leurs ID.", AMBER)

    def hover(self, event):
        c = self.canvas
        c.delete("hover")
        if self.drag:
            return
        choices = self.at(event.x, event.y)
        if not choices:
            return
        ident, address, token = self.visible()[choices[0]]
        w, h = self.size()
        role = self.roles.get(ident)
        kind = profile_title(token)
        if role and not self.suspended:
            kind = "Tête commune" if ident == role.anchor else f"Pixel de {role.anchor}"
        text = f"ID {ident}   ·   DMX {address}   ·   {kind}"
        marker = c.create_text(min(w-270, event.x+15), max(25, min(h-24, event.y-26)),
                               anchor="w", text=text, fill=INK, font=("Helvetica", -13, "bold"), tags="hover")
        a, b, x, y = c.bbox(marker)
        backing = c.create_rectangle(a-6, b-4, x+6, y+4, fill=BG, outline=GREEN, tags="hover")
        c.tag_lower(backing, marker)

    def illuminate(self, cam, emitters, fast):
        step = sampling(cam, self.spots, fast, emitters)
        shafts = self.shafts.get() and not self.floor_view.get()
        key = (cam.key, step, emitters, shafts, fast)
        if self.image_key == key:
            return
        if not self.viewport or self.viewport.cam.key != cam.key or self.viewport.step != step:
            self.viewport = Viewport(cam, step)
        viewport = self.viewport
        data = viewport.render(emitters, shafts, fast)
        header = f"P6\n{viewport.width} {viewport.height}\n255\n".encode()
        if self.small is None:
            self.small = tk.PhotoImage(master=self.canvas)
        self.small.configure(data=header+data, format="PPM")
        image = self.small
        if step != 1:
            if self.large is None:
                self.large = tk.PhotoImage(master=self.canvas)
            self.large.tk.call(str(self.large), "copy", str(self.small), "-zoom", step, step, "-shrink")
            image = self.large
        if self.image_key is None:
            self.canvas.create_image(0, 0, anchor="nw", image=image, tags="room")
        else:
            self.canvas.itemconfigure("room", image=image)
        self.image_key = key

    def draw(self, fast=False):
        if self.closed:
            return
        for token in (self.redraw, self.refine):
            if token:
                self.win.after_cancel(token)
        self.redraw = self.refine = None
        if fast:
            self.refine = self.win.after(220, self.draw)
        fixtures = self.visible()
        n = len(self.patch)
        pages = max(1, math.ceil(n/PAGE))
        count = f"{n} ID" if self.roles or self.suspended else f"{n} appareil{'s' if n != 1 else ''}"
        self.status.configure(text=f"U{self.universe}    ·    {count}    ·    "
                              + ("Signal absent" if self.frame is None else "Capture DMX"),
                              fg=AMBER if self.frame is None else GREEN)
        self.pager.configure(text=f"Page {self.page+1} / {pages}")
        for button in (self.previous, self.next):
            button.configure(state="normal" if pages > 1 else "disabled")
        self.canvas.delete("overlay", "hover")
        cam = self.view()
        values = [profiles.decode(self.frame, fixture) for fixture in fixtures]
        gobos = self.gobos.get()
        if self.optic_editor:
            self.optic_editor.refresh()
        lamps = [self.emitter(i, f, v, gobos) for i, (f, v) in enumerate(zip(fixtures, values))]
        isolated = self.isolate.get()
        self.floor_camera = cam
        self.spots = tuple((i, lamp.ellipse) for i, lamp in enumerate(lamps)
                           if lamp and max(lamp.rgb) and (not isolated or self.selected == i))
        emitters = tuple(lamps[i] for i, _ in self.spots)
        self.illuminate(cam, emitters, fast)
        self.draw_room(cam, fixtures)
        if fixtures and lamps[self.selected] and self.show_aim.get():
            self.draw_aim(cam, lamps[self.selected])
        if self.floor_view.get():
            self.draw_floor(cam, fixtures)
        else:
            self.draw_heads(cam, fixtures, lamps)
        self.details(fixtures, lamps, values)
        w, h = self.size()
        if not fixtures:
            self.canvas.create_text(w/2, h/2, text="Aucun projecteur sur cet univers",
                                    fill=INK, font=("Helvetica", -16, "bold"), tags="overlay")
        elif self.suspended:
            self.canvas.create_text(w-10, 10, anchor="ne", text="Simulation suspendue",
                                    fill=AMBER, font=("Helvetica", -12, "bold"), tags="overlay")
        elif self.floor_view.get() and not self.targets:
            self.canvas.create_text(w-10, 10, anchor="ne", text="Aucune tache active sur le plateau",
                                    fill=AMBER, font=("Helvetica", -12, "bold"), tags="overlay")
        title = "FACE" if self.ortho and self.pitch == 0 else "DESSUS" if self.ortho else "ORBITE"
        if self.floor_view.get():
            title = "PLAN AU SOL"
        qualifier = "    ·    VUE ISOLÉE" if isolated else ""
        self.canvas.create_text(10, 10, anchor="nw", fill=AMBER if isolated else MUTED, tags="overlay",
                                text=f"{title}   ·   {self.yaw:.0f}° / {self.pitch:.0f}°   ·   ×{self.zoom:.2f}{qualifier}",
                                font=("Helvetica", -12, "bold"))
        self.canvas.create_text(10, h-9, anchor="sw", text="16 × 10 m   ·   Maille 1 m",
                                fill=MUTED, font=("Helvetica", -12, "bold"), tags="overlay")
        outside = sum(s == "OUTSIDE" for s in self.origins.values())
        note = f"{outside} pose(s) MVR hors plateau   ·   Repli indicatif" if outside else "Optique indicative"
        limited = sum(s == "MVRLIMIT" for s in self.origins.values())
        if limited:
            note = f"{limited} axe(s) MVR indicatif(s)" + ("   ·   " + note if outside else "")
        warning = self.optic_store.error
        if warning:
            note = "Profils optiques illisibles   ·   Modèle standard"
        elif self.optic_editor and self.optic_editor.preview is not None:
            note = f"APERÇU LOCAL   ·   ID {self.fixture()[0]}   ·   {note}"
            warning = True
        if fixtures and lamps[self.selected] and lamps[self.selected].limits:
            note = "Limite de rendu   ·   " + " et ".join(lamps[self.selected].limits) + "   /   " + note
            warning = True
        self.canvas.create_text(w-10, h-9, anchor="se", text=note, fill=AMBER if outside or limited or warning else MUTED,
                                font=("Helvetica", -12, "bold"), tags="overlay")

    def draw_room(self, cam, fixtures):
        c = self.canvas

        def line(*points, color="#293f51", width=1):
            c.create_line(cam.flat(points), fill=color, width=width, tags="overlay")

        line(*FLOOR, FLOOR[0], color="#45667b")
        line(FLOOR[0], FLOOR[1], color="#72bcac", width=2)
        c.create_text(*cam.project((0, -5, 0))[:2], text="P U B L I C", fill="#85c6b9",
                      anchor="n", font=("Helvetica", -11, "bold"), tags="overlay")
        if self.floor_view.get():
            return
        for x in (-8, 8):
            line((x, 5, 0), (x, 5, 7))
        line((-8, 5, 7), (8, 5, 7))
        for row in sorted({i//8 for i, f in enumerate(fixtures) if self.origin(f) == "Indicatif"}):
            y = 3-row*1.8
            line((-6.5, y, 5.85), (6.5, y, 5.85), color="#314655", width=2)
            line((-6.5, y, 6.04), (6.5, y, 6.04), color="#44596a", width=1)
            line(*[(-6.5+i/2, y, 5.85+(i%2)*.19) for i in range(27)], color="#314655")

    def draw_aim(self, cam, lamp):
        c = self.canvas
        axis = lamp.axis
        sx, sy, _ = cam.project(lamp.pose[:3])
        tx, ty, _ = cam.project(last_inside(lamp.pose[:3], axis))
        if not self.floor_view.get():
            c.create_line(sx, sy, tx, ty, fill="#bdab84", dash=(4, 4), tags=("overlay", "aim"))
        if self.frame and cam.sp > 0:
            ellipse = lamp.ellipse
            coverage = ellipse.coverage()
            points = ellipse.contour() if coverage else ()
            if len(points) >= 3:
                outline = cam.flat((*points, points[0]))
                tone = GREEN if coverage == 1 else AMBER
                c.create_line(outline, width=3, fill=SKY, tags=("overlay", "footprint"))
                c.create_line(outline, width=1, fill=tone if max(lamp.rgb) else MUTED,
                              dash=() if max(lamp.rgb) else (4, 4), tags=("overlay", "footprint"))
        tone = AMBER if inside(axis) else "#ff888c"
        for dx, dy in ((7, 0), (0, 7)):
            c.create_line(tx-dx, ty-dy, tx+dx, ty+dy, fill=SKY, width=3, tags=("overlay", "aim"))
            c.create_line(tx-dx, ty-dy, tx+dx, ty+dy, fill=tone, width=1, tags=("overlay", "aim"))

    def draw_floor(self, cam, fixtures):
        """Les étiquettes restent accessibles même pour une empreinte plus petite qu’un doigt."""
        self.targets, self.hits, self.labels = [], [], []
        markers = []
        for i, ellipse in self.spots:
            point = (ellipse.x, ellipse.y, 0)
            if not inside(point):
                if not ellipse.coverage():
                    continue
                points = ellipse.contour()
                if len(points) < 3:
                    continue
                point = tuple(sum(values)/len(points) for values in zip(*points))
            sx, sy, depth = cam.project(point)
            radius = min(24, max(6, ellipse.minor*cam.density(depth)))
            self.targets.append((sx, sy, i))
            markers.append((depth, i, sx, sy, radius))
            if radius < 12:
                self.hits.append((sx, sy, 12, depth, i))
        self.draw_names(fixtures, markers)

    def draw_heads(self, cam, fixtures, lamps):
        c = self.canvas
        w, h = self.size()
        self.targets, self.hits, self.labels = [], [], []
        heads = []
        for i, lamp in enumerate(lamps):
            sx, sy, depth = cam.project((lamp.pose if lamp else self.pose(i))[:3])
            radius = max(4.5, min(21, cam.density(depth)*.165))
            heads.append((depth, i, sx, sy, radius))
            self.targets.append((sx, sy, i))
            if 0 <= sx < w and 0 <= sy < h:
                self.hits.append((sx, sy, max(10, radius+4), depth, i))
        for depth, i, sx, sy, radius in sorted(heads, reverse=True):
            lamp = lamps[i]
            if lamp is None:
                c.create_rectangle(sx-radius, sy-radius, sx+radius, sy+radius, fill=BG,
                                   outline=MUTED if self.suspended else AMBER, width=2,
                                   tags=("overlay", "mount"))
                continue
            pos = lamp.pose[:3]
            x, y, z = pos
            tx, ty, _ = cam.project(last_inside(pos, lamp.axis))
            selected = i == self.selected
            if not -48 <= sx <= w+48 or not -48 <= sy <= h+48:
                continue
            c.create_line(cam.flat(((x, y, z+.38), pos)), fill="#516577", width=3, tags="overlay")
            distance = max(1, math.hypot(tx-sx, ty-sy))
            k = min(.08, 1.5*radius/distance)
            c.create_line(sx+(sx-tx)*k, sy+(sy-ty)*k, sx, sy, fill="#324250",
                          width=radius*2.55, capstyle="round", tags="overlay")
            rgb = lamp.rgb if selected or not self.isolate.get() else (0, 0, 0)
            c.create_oval(sx-radius, sy-radius, sx+radius, sy+radius,
                          fill=tint(rgb, .96, (21, 29, 39)), outline="#9bafbd",
                          width=1, tags=("overlay", "fixture"))
        if not heads:
            return
        _, _, x, y, radius = heads[self.selected]
        radius += 4
        c.create_oval(x-radius, y-radius, x+radius, y+radius, outline=AMBER, width=2, tags="overlay")
        self.draw_names(fixtures, heads)

    def draw_names(self, fixtures, heads):
        c = self.canvas
        w, h = self.size()
        positions = [(x, y, r) for _, _, x, y, r in heads]
        ordered = sorted(heads, key=lambda item: (item[1] != self.selected, item[0]))
        for _, i, sx, sy, r in ordered:
            picked = self.selected == i
            if (not self.show_ids.get() and (not picked or not self.show_aim.get())
                    or not 0 <= sx < w or not 0 <= sy < h):
                continue
            text = str(fixtures[i][0])
            if not self.suspended and not self.optical(fixtures[i]):
                text = "T" + text
            half = max(9, len(text)*4+4)
            pad = r+13
            for cx, cy in ((sx, sy-pad), (sx, sy+pad), (sx+half+r+5, sy), (sx-half-r-5, sy)):
                rect = cx-half, cy-8, cx+half, cy+8
                if cx < half or cx+half >= w or cy < 9 or cy+9 >= h:
                    continue
                if any(a < rect[2] and b < rect[3] and d > rect[0] and e > rect[1]
                       for (a, b, d, e), _ in self.labels):
                    continue
                if any(abs(x-cx) < half+q+1 and abs(y-cy) < 9+q for x, y, q in positions):
                    continue
                self.labels.append((rect, i))
                c.create_rectangle(*rect, fill=AMBER if picked else "#16202b", outline="", tags="overlay")
                c.create_text(cx, cy, text=text, fill=BG if picked else INK,
                              font=("Helvetica", -12, "bold"), tags=("overlay", "id"))
                break

    def mask_detail(self, data):
        """Les vignettes montrent chaque roue de face, avant inclinaison et diffusion."""
        icon = self.mask_icon
        icon.delete("all")
        demo = self.gobos.get()
        if not data:
            self.mask_note.configure(text="Aucune donnée pour les roues de gobos.", fg=MUTED)
            return
        if not demo:
            raw = "   ·   ".join(f"{key} {data[key]}" for key in ("GOBO", "GOBOROT", "GOBO2", "GOBOROT2")
                                if key in data)
            self.mask_note.configure(text=raw+"    /    Découpes désactivées" if raw else "Aucun canal de gobo.",
                                     fg=MUTED)
            return
        for suffix, x in (("", 20), ("2", 65)):
            code = data.get("GOBO"+suffix)
            sector = code >> 13 if code is not None else None
            icon.create_oval(x-17, 2, x+17, 36, fill=GREEN if sector == 0 else SKY, outline=MUTED)
            if sector in scene_masks.CUTS:
                angle = data.get("GOBOROT"+suffix, 0)
                for hole in scene_masks.Wheel(sector, angle).holes:
                    points = [p for u, v in hole for p in (x+17*u, 19+17*v)]
                    icon.create_polygon(*points, fill=GREEN, tags="cut")
            elif sector != 0:
                icon.create_text(x, 19, text="—" if sector is None else "?", fill=AMBER, font=("Helvetica", -14))
        note = "Masques d’essai au sol. Les roues réelles restent inconnues."
        if self.viewport.simplified:
            note += " Bords simplifiés."
        self.mask_note.configure(text=scene_masks.describe(data)+"\n"+note, fg=AMBER)

    def head_details(self, context, block, fixture, data):
        _, address, token = fixture
        self.info.configure(text=f"{context}   ·   DMX {block}   ·   {self.origin(fixture)}")
        az, tilt = self.pose(self.selected)[3:]
        self.detail.configure(text=f"Montage   ·   Azimut {az:+.1f}°   ·   Inclinaison {tilt:+.1f}°   ·   "
                              "Mouvement et niveau de tête non simulés sur les pixels.")
        self.coverage.configure(text="Tête commune   ·   Émission inconnue, sans simulation optique.",
                                fg=AMBER)
        codes = []
        for name, offsets in profiles.parse(token).items():
            if name in ("DIM", "PAN", "TILT"):
                slots = [address+k-1 for k in offsets]
                raw = " + ".join(map(str, slots))
                if data:
                    raw += " = " + " ".join(f"{self.frame[k-1]:02X}" for k in slots)
                codes.append(f"{name} {raw}")
        prefix = "Adresses DMX et octets hex" if data else "Sans trame · adresses DMX"
        self.mask_note.configure(text=prefix+"\n"+"   ·   ".join(codes) if codes else
                                 "Aucun canal DIM, PAN ou TILT.", fg=MUTED)

    def details(self, fixtures, lamps, values):
        self.mask_detail(values[self.selected] if fixtures and lamps[self.selected] else {})
        if not fixtures:
            self.info.configure(text="Aucun appareil à identifier.")
            self.detail.configure(text="Le choix de l’univers suit la capture du pupitre.")
            self.coverage.configure(text="")
            return
        i = self.selected
        ident, address, token = fixture = fixtures[i]
        lamp, data = lamps[i], values[i]
        last = address+profiles.span(token)-1
        block = f"{address:03}" + (f"–{last:03}" if last != address else "")
        status = f"ID {ident}   ·   {profile_title(token)}   ·   DMX {block}   ·   {self.origin(fixture)}"
        if self.suspended:
            self.info.configure(text=f"ID {ident}   ·   DMX {block}   ·   Plan non confirmé")
            self.detail.configure(text="En attente d’un relevé de scène complet.")
            self.coverage.configure(text="Faisceaux et visées suspendus.", fg=AMBER)
            return
        role = self.roles.get(ident)
        if role:
            total = role.count-1
            context = (f"Tête {role.anchor} en U{role.head_universe}   ·   "
                       f"Départ {role.departure}/{role.total}   ·   "
                       f"{role.here}/{total} pixels en U{self.universe}")
            if ident == role.anchor:
                self.head_details(context, block, fixture, data)
                return
            status = (f"ID {ident} · Pixel {ident-role.anchor}   ·   {context}   ·   "
                      f"DMX {block}   ·   {self.origin(fixture)}")
        if key(self.universe, fixture) in self.optic_store.models:
            status += "   ·   Optique locale"
        if data:
            dim = f'{100*data["DIM"]/65535:.1f} %' if "DIM" in data else "Couleurs DMX"
            status += f"   ·   {dim}"
            if not role:
                status += f"   ·   RVB {' / '.join(map(str, lamp.rgb))}"
        self.info.configure(text=status.replace("   ·   ", " · ") if role else status)
        if not data:
            self.detail.configure(text="Pas de trame valide. L’orientation dessinée indique la position de montage.")
            self.coverage.configure(text="Empreinte indisponible." +
                                    ("   ·   Mouvement de tête non déduit." if role else ""), fg=MUTED)
            return
        x, y, _ = lamp.axis
        where = "Sol" if inside(lamp.axis) else "Axe hors plateau"
        target = f"{where} ({x:+.2f}   {y:+.2f}) m"
        detail = f"Pan {lamp.pan:+.1f}°   ·   Inclinaison {lamp.pose[4]:+.1f}°   ·   Ouverture {lamp.angle:.1f}°   ·   {target}"
        if role:
            detail = (f"Axe local indicatif {lamp.pose[3]+lamp.pan:+.1f}° / {lamp.pose[4]:+.1f}°   ·   "
                      f"Ouverture {lamp.angle:.1f}°   ·   {target}   ·   Sans mouvement de tête déduit")
        for channel in ("SHUTTER", "STROBE"):
            if channel in data:
                detail += f"   ·   {channel} {data[channel]}"
        self.detail.configure(text=detail)
        ellipse = lamp.ellipse
        ratio = ellipse.coverage()
        if ratio == 1:
            limit, color = "Entière sur le plateau", GREEN
        elif ratio == 0:
            limit, color = "Entièrement hors plateau", "#ff888c"
        else:
            amount = "< 1" if ratio < .01 else "> 99" if ratio > .99 else str(round(100*ratio))
            limit, color = f"Découpée   ·   {amount} % de la surface sur le plateau", AMBER
        note = "   ·   Niveau nul" if not max(lamp.rgb) else ""
        if self.ortho and self.pitch == 0:
            note += "   ·   Sol de profil"
        self.coverage.configure(text=(f"Empreinte {2*ellipse.major:.2f} × {2*ellipse.minor:.2f} m"
                                      f"   ·   {limit}   ·   Portée théorique {math.dist(lamp.pose[:3], lamp.axis):.2f} m"
                                      +note), fg=color)


def profile_title(token):
    return "Mode personnalisé" if "=" in token else token
