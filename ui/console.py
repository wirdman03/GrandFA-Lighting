"""GrandFA — pupitre de travail local. Lecture réseau OSCQuery à la demande."""
import argparse
import gc
from collections import deque
from pathlib import Path
import os
import re
import subprocess
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
if __package__:
    from . import desk_prompt as simpledialog
    from . import build_info, profiles, appearance, desk_chrome, mapper_rehearsal, port_overview, reattach, render_status
    from .desk_view import Readout
    from . import surface_assign_data, surface_cue_number
    from .live_save import LiveSave
    from .dmx_feed import Feed
    from .gridview import gdtf_reply, signed_read, watch_write
    from .loadcue import route_loadcue
    from .sceneio import SceneIO
    from . import direct_load
    from .wing_guard import GestureGuard, KeyReleases
else:
    import desk_prompt as simpledialog
    import build_info
    import profiles
    import reattach
    import appearance
    import desk_chrome
    import mapper_rehearsal
    import port_overview
    import render_status
    from desk_view import Readout
    import surface_assign_data, surface_cue_number
    from live_save import LiveSave
    from dmx_feed import Feed
    from gridview import gdtf_reply, signed_read, watch_write
    from loadcue import route_loadcue
    from sceneio import SceneIO
    import direct_load
    from wing_guard import GestureGuard, KeyReleases


BG, PANEL, FIELD = appearance.BACKGROUND, appearance.PANEL, appearance.FIELD
FG, DIM, EDGE = appearance.TEXT, appearance.SUBTLE, appearance.BORDER
LIVE, EDIT, ERROR = "#79e6bc", appearance.ACCENT, "#ff8d8f"
FONT = ("Helvetica", 13)
BOLD = ("Helvetica", 13, "bold")
MONO = ("Menlo" if os.name != "nt" else "Consolas", 12)


def decode_frame(line):
    kind, stamp, universe, wire = line.split()
    stamp, universe = int(stamp), int(universe)
    if kind != "FRAME" or stamp < 0 or not 1 <= universe <= 32768 or len(wire) != 1024:
        raise ValueError("Trame incorrecte")
    data = bytes.fromhex(wire)
    if len(data) != 512:
        raise ValueError("Taille DMX incorrecte")
    return stamp, universe, data


def as_u16(percent):
    return max(0, min(65535, (int(percent) * 65535 + 50) // 100))


class Monitor:
    """Le lecteur ne touche jamais Tk et ne conserve qu'une trame par vue."""

    def __init__(self):
        self.universe = 1
        self.last = None
        self.messages = deque(maxlen=300)
        self._reply_lock = threading.Lock()
        self._lost = 0
        self.lock = threading.Lock()
        self._feed = Feed()

    def follow(self, universes):
        return self._feed.follow(universes)

    def _post(self, line):
        # A notification must not be lost silently when a modal dialog or
        # a busy desktop prevents Tk from draining the bounded deque.
        with self._reply_lock:
            if len(self.messages) == self.messages.maxlen:
                self._lost += 1
            self.messages.append(line)

    def lost_replies(self):
        with self._reply_lock:
            return self._lost

    def next_reply(self):
        # Pop and acknowledge the gap atomically, before routing that reply.
        # The frame sample path never takes this lock.
        with self._reply_lock:
            if not self.messages:
                return None, 0
            lost, self._lost = self._lost, 0
            return self.messages.popleft(), lost

    def read(self, pipe):
        try:
            self._read(pipe)
        except OSError:
            self._post("ERR Lecture du canal moteur interrompue")
        finally:
            self._feed.end()

    def _read(self, pipe):
        with pipe:
            for line in pipe:
                if not line.startswith("FRAME "):
                    # Le format de FILECHECK exclut tout suffixe, même une espace.
                    clean = line.removesuffix("\r\n").removesuffix("\n") if direct_load.private(line) else line.rstrip()
                    self._post(clean)
                    continue
                try:
                    stamp, universe, data = decode_frame(line)
                except ValueError:
                    self._post("ERR Trame DMX illisible")
                    continue
                received = time.monotonic()
                self._feed.record(stamp, universe, data, received)
                with self.lock:
                    if universe == self.universe:
                        self.last = received, stamp, data

    def sample(self, universe):
        with self.lock:
            if universe != self.universe:
                self.universe, self.last = universe, None
            return self.last


def row(parent, pad=1):
    frame = tk.Frame(parent, bg=parent["bg"])
    frame.pack(fill="x", pady=pad)
    return frame


def label(parent, text, color=DIM, **kwargs):
    item = tk.Label(parent, text=text, fg=color, font=FONT, bg=parent["bg"], **kwargs)
    item.pack(side="left", padx=(0, 6))
    return item


def panel(parent, title):
    section = tk.Frame(parent, bg=PANEL, padx=10, pady=5)
    section.pack(fill="x", pady=(0, 7))
    label(row(section, 2), title, FG).configure(font=BOLD)
    return section


class _Press:
    """Une seule activation par geste, y compris avec la répétition clavier."""

    def __init__(self, widget):
        self.widget = widget
        self.gesture = self.idle = self.guard = None
        self.inside = False
        widget.bind("<Enter>", lambda _: self.hover(True))
        widget.bind("<Leave>", lambda _: self.hover(False))
        widget.bind("<Button-1>", self.down)
        widget.bind("<ButtonRelease-1>", self.up)
        for name in ("Return", "space", "KP_Enter"):
            widget.bind(f"<{name}>", self.key)
            widget.bind(f"<KeyRelease-{name}>", self.release)
        for name in ("FocusOut", "Unmap"):
            widget.bind(f"<{name}>", self.cancel)
        widget.bind("<Destroy>", self.cleanup)

    def paint(self):
        border = self.widget.cget("bg")
        if self.gesture and (self.gesture != "mouse" or self.inside):
            border = BG if border in (LIVE, ERROR, EDIT) else LIVE
        elif self.inside:
            border = FG
        self.widget.configure(highlightbackground=border,
                              highlightcolor=border if self.gesture else FG)

    def hover(self, active):
        self.inside = active
        self.paint()

    def down(self, _):
        if (not self.gesture and str(self.widget["state"]) != "disabled"
                and (not self.guard or self.guard.allow())):
            self.widget.focus_set()
            self.gesture = "mouse"
            self.hover(True)

    def up(self, event):
        if self.gesture == "mouse" and (not self.guard or self.guard.allow()):
            self.gesture = None
            b = self.widget
            self.hover(0 <= event.x < b.winfo_width() and 0 <= event.y < b.winfo_height())
            if self.inside and str(b["state"]) != "disabled":
                b.invoke()

    def key(self, event):
        if self.gesture == event.keysym and self.idle:
            # X11 synthétise une paire relâchement/pression par répétition.
            self.widget.after_cancel(self.idle)
            self.idle = None
        if (not self.gesture and str(self.widget["state"]) != "disabled"
                and (not self.guard or self.guard.allow())):
            self.gesture = event.keysym
            self.paint()
            self.widget.invoke()
        return "break"

    def release(self, event):
        if self.gesture == event.keysym and self.idle is None:
            self.idle = self.widget.after_idle(self.released)
        return "break"

    def released(self):
        self.gesture = self.idle = None
        self.paint()

    def cleanup(self, _):
        if self.idle is not None:
            self.widget.after_cancel(self.idle)
        self.gesture = self.idle = None

    def cancel(self, event):
        self.cleanup(event)
        self.hover(False)


def button(parent, title, action, color=EDGE, stretch=False):
    # Les boutons Aqua ne prennent pas partout les couleurs d'état personnalisées.
    b = tk.Label(parent, text=title, font=BOLD, padx=8, pady=5, bg=color,
                 fg=FG if color == EDGE else BG, cursor="hand2", takefocus=True,
                 highlightthickness=1, highlightbackground=color, highlightcolor=FG)
    b.pack(side="left", padx=(0, 4), fill="x", expand=stretch)
    b.invoke = action
    b.press = _Press(b)
    return b


def choices(parent, options):
    value = tk.StringVar(parent, options[0])
    items = {}

    def choose(key):
        value.set(key)
        for name, item in items.items():
            active = name == key
            item.configure(bg=EDIT if active else EDGE, fg=BG if active else FG,
                           highlightbackground=EDIT if active else EDGE)

    for key in options:
        items[key] = button(parent, key, lambda k=key: choose(k), stretch=True)
    choose(options[0])
    return value


def entry(parent, initial, width, action=None, stretch=False):
    e = tk.Entry(parent, width=width, bg=FIELD, fg=FG, insertbackground=LIVE,
                 font=MONO, bd=0, highlightcolor=LIVE, highlightbackground=EDGE,
                 highlightthickness=1, selectbackground=EDGE, selectforeground=FG)
    e.insert(0, initial)
    e.pack(side="left", ipady=6, padx=(0, 6), expand=stretch, fill="x")
    if action:
        e.bind("<Return>", lambda event: action())
    return e


class _SliderPress:
    """Émettre seulement à la fin du geste propriétaire sur le même curseur."""

    KEYS = ("Left", "Right", "Up", "Down", "Home", "End")

    def __init__(self, widget, submit, push):
        self.widget, self.submit, self.push = widget, submit, push
        self.gesture = self.origin = None
        self.blocked = set()
        self.guard = submit.press.guard = GestureGuard(
            widget, lambda: self.gesture or submit.press.gesture, self.invalidate)
        self.releases = KeyReleases(widget, lambda e: self.up(e.keysym))
        widget.bind("<ButtonPress-1>", lambda _: self.down("mouse"))
        widget.bind("<ButtonRelease-1>", lambda _: self.up("mouse"))
        widget.bind("<B1-Motion>", lambda _: None if self.gesture == "mouse" else "break")
        widget.bind("<KeyPress>", self.key_down)
        widget.bind("<KeyRelease>", lambda e: self.releases.up(e) if e.keysym in self.KEYS else None)
        for event in ("<FocusOut>", "<Unmap>", "<Configure>"):
            widget.bind(event, self.cancel)

    def place(self):
        w = self.widget
        return w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()

    def key_down(self, event):
        if event.keysym in self.KEYS:
            self.releases.press(event)
            return self.down(event.keysym)

    def down(self, source):
        if source in self.blocked or not self.guard.allow() or self.gesture not in (None, source):
            if source != "mouse":
                self.blocked.add(source)
            return "break"
        if self.gesture is None:
            self.gesture, self.origin = source, (self.place(), self.widget.get())

    def up(self, source):
        accepted = self.gesture == source and self.guard.allow()
        self.blocked.discard(source)
        if accepted:
            position, level = self.origin
            self.gesture = self.origin = None
            # Un clic immobile ne doit jamais arrondir la valeur réelle
            # sur 16 bits au pourcentage affiché par le curseur.
            if self.place() == position and self.widget.get() != level:
                self.push()

    def cancel(self, _=None):
        if self.gesture not in (None, "mouse"):
            self.blocked.add(self.gesture)
        self.gesture = self.origin = None

    def invalidate(self, *_):
        self.cancel()
        if self.submit.press.gesture:
            self.submit.press.cancel(None)

    def readback(self, value):
        self.invalidate()
        self.widget.set(round(int(value) * 100 / 65535))


def slider(parent, action, submit="Envoyer"):
    """Envoie une valeur 16 bits uniquement sur geste opérateur."""
    level = tk.IntVar(parent, 100)
    scale = tk.Scale(parent, from_=0, to=100, variable=level, resolution=1,
                     orient="horizontal", bg=PANEL, fg=FG, troughcolor=FIELD,
                     activebackground=LIVE, highlightthickness=0, bd=0,
                     sliderlength=22, length=74, showvalue=False)
    scale.pack(side="left", fill="x", expand=True)
    current = label(parent, "100 %", LIVE, width=5)
    watch_write(scale, level, lambda *_: current.configure(text=f"{level.get()} %"))
    push = lambda: action(as_u16(level.get()))
    scale.press = _SliderPress(scale, button(parent, submit, push), push)
    return scale, push


# Sequence numbers and cue numbers have different domains. Parse the entire
# group before updating any field, including the inactive track at reconnect.
_STATUS_SEQUENCE = re.compile(
    r"(?:^| )S([1-9][0-9]{0,4}) cues=\[([0-9., ]*)\] live=(?:None|Some\(([0-9.]{1,8})\))"
    r" priority=(0|[1-9][0-9]{0,2}) fader=(0|[1-9][0-9]{0,4}) mode=(HTP|LTP|SUPER|SWAP)(?= |$)"
)


def playback_status(message):
    rows = {}
    for match in _STATUS_SEQUENCE.finditer(message):
        seq, raw, live, priority, fader, mode = match.groups()
        numbers = raw.split(", ") if raw else []
        if (seq in rows or int(seq)>65535 or int(priority)>255 or int(fader)>65535
                or live is not None and live not in numbers):
            raise ValueError("État de séquence incohérent.")
        last = 0
        for text in numbers:
            n = surface_cue_number.parse_wire(text)
            if n <= last:
                raise ValueError("Ordre des cues incorrect.")
            last = n
        rows[seq] = (live or "", priority, fader, mode, numbers[0] if numbers else "")
    if len(rows) != message.count(" cues=") or len(rows) != message.count(" live="):
        raise ValueError("État des pistes incomplet.")
    return rows


class Playback:
    """Une piste adresse une séquence du moteur par son identifiant."""

    def __init__(self, parent, number, desk):
        self.dispatch = desk.dispatch
        self.note = desk.note
        self.desk = desk
        r = row(parent)
        label(r, "Séq.", LIVE)
        self.sequence = entry(r, str(number), 5)
        label(r, "Cue")
        self.cue = entry(r, "1", 8)
        label(r, "ms")
        self.fade = entry(r, "1000", 6)
        button(r, "STORE", self.store, EDIT, True)
        button(r, "GO", self.go, LIVE, True)
        button(r, "STOP", self.stop, stretch=True)
        r = row(parent)
        label(r, "Priorité")
        self.priority = entry(r, "100", 4, self.apply_priority)
        button(r, "OK", self.apply_priority)
        self.modes = {key: button(r, key, lambda k=key: self.mode(k)) for key in ("HTP", "LTP")}
        self.fader, self.push_fader = slider(r, self.send_fader, "DIM")
        # Même un retour au numéro précédent invalide le geste en cours.
        sequence = tk.StringVar(self.sequence, self.sequence.get())
        self.sequence.configure(textvariable=sequence)
        watch_write(self.sequence, sequence, self.fader.press.invalidate)

    def command(self, verb, *fields):
        if (getattr(self.desk, "initial_sync", False) or getattr(self.desk, "renumber_sync", False)
                or getattr(self.desk, "lost", False)):
            self.note("ERR Attendre la relecture de la piste avant toute commande.")
            return
        seq = self.sequence.get().strip()
        numbers = [seq]
        if verb in ("STORE", "GO"):
            try:
                cue = surface_cue_number.parse_input(self.cue.get().strip())
            except ValueError as exc:
                self.note(f"ERR {exc}")
                return
            seq += ":" + str(cue)
        if verb != "MODE":
            numbers.extend(fields)
        if not all(v.isascii() and v.isdecimal() for v in numbers):
            self.note("ERR Les champs de séquence exigent des nombres entiers positifs ou nuls.")
            return
        self.dispatch(" ".join([verb, seq, *fields]))

    def go(self):
        self.command("GO")

    def store(self):
        self.command("STORE", self.fade.get().strip())

    def stop(self):
        self.command("STOP", self.fade.get().strip())

    def apply_priority(self):
        self.command("PRIORITY", self.priority.get().strip())

    def mode(self, value):
        self.command("MODE", value)

    def sync(self, cue, priority, fader, mode):
        for entry, value in ((self.priority, priority), (self.cue, cue)):
            if value:
                entry.delete(0, "end")
                entry.insert(0, value)
        self.fader.press.readback(fader)
        self.highlight(mode)

    def highlight(self, mode):
        for key, item in self.modes.items():
            item.configure(bg=LIVE if mode == key else EDGE, fg=BG if mode == key else FG)
            item.press.paint()

    def send_fader(self, level):
        self.command("FADER", str(level))


class Desk:
    def __init__(self, root, directory):
        if __package__:
            from .gridview import desktop_metrics
        else:
            from gridview import desktop_metrics
        desktop_metrics(root)
        appearance.install(root)
        self.root = root
        self.monitor = Monitor()
        self._reply_gap = None
        self.directory = Path(directory)
        self.direct_load = direct_load.DirectLoad(self)
        self.guides = None
        self.docs = Path(__file__).resolve().parents[1] / "docs"
        self.sceneio = SceneIO(self)
        self.scene = None
        self.dmx_wall = None
        self.scene_patch = []
        self.patchbay = None
        self.fixture_add = None
        self.fixture_review = None
        self.user_fixture = None
        self.mcp = None
        self.rdm = None
        self.gridview = None
        self.programmer = None
        self.calibration = None
        self.recipes = None
        self.cluster = None
        self.parts = None
        self.routes = None
        self.pixel_routes = None
        self.mix = self.overrides = self.gdtf_view = None
        self.mapper_link = None
        self.midi_ports = None
        self.net_dmx = None
        self.interface_picker = None
        self.port_overview = None
        self.render_status = None
        self.usb_link = None
        self.layouts = None
        self.osc_ports = None
        self.action_editor = None
        self.mapper_rehearsal = None
        self.mapper_midi = None
        self.history = None
        self.recovery_view = None
        self.opening = None
        self.preset_refs = None
        self.line_time = None
        self.collaboration = None
        self.timeline = None
        self.timeline_tags = deque(maxlen=64)
        self.team_host = None
        self.tempo = None
        self.mtc_send = None
        self.latency = None
        self.preset_batch = None
        self.palettes = None
        self.remotes = None
        self.scene_universe = None
        self.scene_refresh = 0
        self.show = None
        self.page = 0
        self.pattern = None
        self.motion = None
        self.cues = None
        self.tracking = None
        self.wing = None
        self.explorer = None
        self.closing = False
        self.refresh_timer = None
        root.bind("<Destroy>", self._end_refresh, add="+")
        self.surface = None
        root.bind("<Shift-F2>", self.switch_surface, add="+")
        root.bind("<F2>", self.menu_shortcut, add="+")
        self.displayed = None
        root.configure(bg=BG, padx=12, pady=6)
        root.title(f"{build_info.PRODUCT}  /  {directory}")
        self.diagnostic_frame = desk_chrome.Frame(root, back=self.switch_surface)
        top = row(root, 4)
        self.runtime = label(top, "LOCAL", DIM)
        for title, cmd in [("État", "STATUS"), ("Annuler", "UNDO"), ("Rétablir", "REDO"),
                           ("Sauvegarder", "SAVE"), ("Charger", "LOAD")]:
            button(top, title, lambda c=cmd: self.dispatch(c))
        self.top = top
        self.shared = False
        self.birth = self.retry = self.handoff = None
        self.lost = self.confirming = False
        self.initial_sync = False
        self.renumber_sync = False
        self.state = label(top, "Démarrage")
        self.state.pack_configure(side="right")

        bottom = row(root, 3)
        bottom.pack_configure(side="bottom")
        label(bottom, "  ›", LIVE).configure(font=("Helvetica", 20))
        self.tempo_state = "OFF"
        self.tempo_poll = 0
        self.tempo_stop = button(bottom, "", self.stop_tempo, ERROR)
        self.tempo_stop.pack_forget()
        self.mtc_state = "OFF"
        self.mtc_poll = self.mtc_seen = 0
        self.mtc_engaged = self.mtc_check_tag = None
        self.mtc_check_deadline = 0
        self.mtc_stop = button(bottom, "", self.stop_mtc, ERROR)
        self.mtc_stop.pack_forget()
        self.line_state = "CLOSED"
        self.line_requests = {}
        self.line_poll = 0
        self.line_stop = button(bottom, "", self.stop_line_time, ERROR)
        self.line_stop.pack_forget()
        if __package__:
            from .usb_link import UsbWatch
        else:
            from usb_link import UsbWatch
        self.usb_stop = button(bottom, "", lambda: self.usb_watch.cut(), ERROR)
        self.usb_stop.pack_forget()
        self.usb_watch = UsbWatch(self, self.usb_stop)
        self.command = entry(bottom, "", 16, self.execute, True)
        button(bottom, "Envoyer  ↵", self.execute, LIVE)
        root.bind("<Control-l>", self.focus_line)
        if root.tk.call("tk", "windowingsystem") == "aqua":
            root.bind("<Command-l>", self.focus_line)

        left = tk.Frame(root, bg=BG)
        left.pack(side="left", fill="y", padx=(0, 10))
        right = tk.Frame(root, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        self.controls(left)
        for event in ("<FocusOut>", "<Deactivate>", "<Unmap>"):
            root.bind(event, self._blur_faders, add="+")
        self.readout = Readout(self, left)
        self.build_menus()
        self.capture(right)
        log_frame = tk.Frame(right, bg=PANEL, padx=10, pady=5)
        log_frame.pack(fill="both", expand=True)
        log_header = row(log_frame)
        label(log_header, "JOURNAL", FG).configure(font=BOLD)
        if __package__:
            from .override_status import Indicator
        else:
            from override_status import Indicator
        action = button(log_header, "Repérage…", self.open_overrides)
        stop = button(log_header, "Arrêt repérage", lambda: self.override_status.request("OFF"), ERROR)
        self.override_status = Indicator(self, action, stop)
        self.log = tk.Text(log_frame, bg=FIELD, fg=FG, bd=0, font=MONO, height=3, highlightthickness=1,
                           highlightbackground=EDGE, highlightcolor=LIVE,
                           width=30, padx=8, pady=6, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("ERR", foreground=ERROR)
        self.log.tag_configure("OK", foreground=LIVE)
        self.log.tag_configure(">", foreground=EDIT)
        self.note(f"Dossier  /  {directory}")
        self.note("Après STORE, libérer le programmeur avec CLEAR avant GO.")
        root.update_idletasks()
        root.minsize(max(990, root.winfo_reqwidth()), max(636, root.winfo_reqheight()))

    def menu_shortcut(self, event=None):
        if self.surface is not None and self.surface.active:
            if not self.surface.guard.active and not self.surface.modal:
                self.surface.menu()
            return "break"
        return self.switch_surface(event)

    def switch_surface(self, event=None):
        if self.closing or self.lost:
            return "break"
        if self.surface is None:
            if __package__:
                from .surface import Surface
            else:
                from surface import Surface
            self.surface = Surface(self)
        if self.surface.active:
            self.surface.hide()
        else:
            self.surface.show()
        return "break"

    def focus_line(self, event=None):
        if self.surface is not None and self.surface.guard.active:
            return "break"
        if self.surface is not None and self.surface.active:
            self.surface.focus_line()
        else:
            self.command.focus_set()
        return "break"

    def open_programmer(self):
        if self.programmer is not None:
            self.programmer.win.lift()
            return
        if __package__:
            from .programmer import Programmer
        else:
            from programmer import Programmer
        self.programmer = Programmer(self)

    def open_calibration(self):
        if self.calibration is not None:
            self.calibration.win.lift()
            return
        if __package__:
            from .calibration import Calibration
        else:
            from calibration import Calibration
        self.calibration = Calibration(self)

    def open_recipes(self):
        if self.recipes is not None:
            self.recipes.win.lift()
            return
        if __package__:
            from .recipes import Recipes
        else:
            from recipes import Recipes
        self.recipes = Recipes(self)

    def open_cluster(self):
        if self.cluster is not None:
            self.cluster.win.lift()
            return
        if __package__:
            from .cluster import Cluster
        else:
            from cluster import Cluster
        self.cluster = Cluster(self)

    def open_parts(self):
        if self.parts is not None:
            self.parts.win.lift()
            return
        if __package__:
            from .parts import Parts
        else:
            from parts import Parts
        self.parts = Parts(self)

    def open_pixel_routes(self):
        if self.pixel_routes is not None:
            self.pixel_routes.win.lift()
            return
        if __package__:
            from .pixel_routes import PixelRoutes
        else:
            from pixel_routes import PixelRoutes
        self.pixel_routes = PixelRoutes(self)

    def open_routes(self):
        if self.routes is not None:
            self.routes.win.lift()
            return
        if __package__:
            from .routes import Routes
        else:
            from routes import Routes
        self.routes = Routes(self)

    def open_gdtf(self,plan=None,pending=None):
        if self.gdtf_view is None:
            if __package__:
                from .gdtf_picker import Picker
            else:
                from gdtf_picker import Picker
            self.gdtf_view = Picker(self)
        else:
            win = self.gdtf_view.win
            if win.state()=="iconic":
                win.deiconify()
            win.lift()
        return self.gdtf_view.offer(plan,pending)

    def open_overrides(self):
        if self.overrides is not None:
            if self.overrides.win.state() == "iconic":
                self.overrides.win.deiconify()
            self.overrides.win.lift()
            return
        if __package__:
            from .overrides import Overrides
        else:
            from overrides import Overrides
        self.overrides = Overrides(self)

    def open_mix(self):
        if self.mix is not None:
            self.mix.win.lift()
            return
        if __package__:
            from .mix import Mix
        else:
            from mix import Mix
        self.mix = Mix(self)

    def open_mapper_link(self):
        if self.mapper_link is not None:
            self.mapper_link.win.lift()
            return
        if __package__:
            from .mapper_link import MapperLink
        else:
            from mapper_link import MapperLink
        self.mapper_link = MapperLink(self)

    def open_midi_ports(self):
        if self.midi_ports is not None:
            self.midi_ports.win.lift()
            return
        if __package__:
            from .midi_ports import MidiPorts
        else:
            from midi_ports import MidiPorts
        self.midi_ports = MidiPorts(self)

    def open_render_status(self):
        if getattr(self, "render_status", None) is None:
            self.render_status = render_status.RenderStatus(self)
        else:
            self.render_status.win.deiconify()
            self.render_status.win.lift()

    def open_port_overview(self):
        if self.port_overview is None:
            self.port_overview = port_overview.Overview(self)
        else:
            self.port_overview.win.deiconify()
            self.port_overview.win.lift()

    def open_guides(self, topic=""):
        if self.closing or (self.surface is not None and self.surface.guard.active):
            return
        if self.surface is not None and self.surface.active:
            self.surface.blur_all()
        if self.guides is not None:
            self.guides.present(topic)
            return
        if __package__:
            from .startup import GuideWindow
        else:
            from startup import GuideWindow
        self.guides = GuideWindow(self, topic)

    def open_interface_picker(self):
        if self.closing or getattr(getattr(getattr(self, "surface", None), "guard", None), "active", False):
            return
        if self.interface_picker is not None:
            self.interface_picker.win.deiconify()
            self.interface_picker.win.lift()
            return
        if __package__:
            from .interface_picker import InterfacePicker
        else:
            from interface_picker import InterfacePicker
        self.interface_picker = InterfacePicker(self, build_info.VERSION)

    def open_usb_link(self):
        if self.usb_link is not None:
            self.usb_link.win.deiconify()
            self.usb_link.win.lift()
            return
        if __package__:
            from .usb_link import UsbLink
        else:
            from usb_link import UsbLink
        self.usb_link = UsbLink(self)

    def open_net_dmx(self):
        if self.net_dmx is not None:
            self.net_dmx.win.lift()
            return
        if __package__:
            from .net_dmx import NetDmx
        else:
            from net_dmx import NetDmx
        self.net_dmx = NetDmx(self)

    def open_layouts(self):
        if self.layouts is not None:
            self.layouts.win.lift()
            return
        if __package__:
            from .layouts import Layouts
        else:
            from layouts import Layouts
        self.layouts = Layouts(self)

    def open_osc_ports(self):
        if self.osc_ports is not None:
            self.osc_ports.win.lift()
            return
        if __package__:
            from .osc_ports import OscPorts
        else:
            from osc_ports import OscPorts
        self.osc_ports = OscPorts(self)

    def open_action_editor(self):
        if self.action_editor is not None:
            self.action_editor.win.lift()
            return
        if __package__:
            from .action_editor import ActionEditor
        else:
            from action_editor import ActionEditor
        self.action_editor = ActionEditor(self)

    def open_mapper_rehearsal(self):
        if self.mapper_rehearsal is None:
            self.mapper_rehearsal = mapper_rehearsal.Rehearsal(self)
        else:
            self.mapper_rehearsal.win.lift()

    def open_mapper_midi(self):
        if self.mapper_midi is not None:
            self.mapper_midi.win.lift()
            return
        if __package__:
            from .mapper_midi import MapperMidi
        else:
            from mapper_midi import MapperMidi
        self.mapper_midi = MapperMidi(self)

    def open_recovery(self):
        if self.recovery_view is not None:
            self.recovery_view.win.lift()
            return
        if __package__:
            from .recovery import Recovery
        else:
            from recovery import Recovery
        self.recovery_view = Recovery(self)

    def open_history(self):
        if self.history is not None:
            self.history.win.lift()
            return
        if __package__:
            from .history import History
        else:
            from history import History
        self.history = History(self)

    def open_preset_refs(self, num=None):
        if self.preset_refs is not None:
            self.preset_refs.win.lift()
            if num is not None:
                self.preset_refs.open_id(num)
            return
        if __package__:
            from .preset_refs import PresetRefs
        else:
            from preset_refs import PresetRefs
        self.preset_refs = PresetRefs(self, 1 if num is None else num)

    def stop_mtc(self):
        self.dispatch("MTCOUT OFF")

    def mtc_indicator(self, state, rate=None, port=None):
        self.mtc_state = state
        if state == "OFF":
            self.mtc_stop.pack_forget()
            return
        if state == "RUNNING":
            label = f"Sortie {port} · {rate.replace('.', ',')} i/s"
        elif state == "PENDING":
            label = f"Retrait {port}"
        elif self.mtc_engaged:
            label = f"Vérifier {self.mtc_engaged[0]}"
        else:
            label = "Perte" if state == "LOST" else "À vérifier"
        self.mtc_stop.configure(text=f"MTC · {label}    ■ Arrêt")
        if not self.mtc_stop.winfo_manager():
            self.mtc_stop.pack(side="left", before=self.command, padx=(0, 6))

    def mtc_response(self, msg):
        if msg.split(" ",3)[2:3] == ["DIAG"]:
            return  # No DIAG, including a late response, can clear the stop reminder.
        if __package__:
            from .mtc_send import parse_mtc
        else:
            from mtc_send import parse_mtc
        if msg.startswith("ERR "):
            self.note("ERR Position vidéo · contrôler la sortie MIDI et la lecture de la frise")
            self.mtc_poll = 0
            return
        try:
            status = parse_mtc(msg)
        except ValueError:
            self.mtc_indicator("UNKNOWN")
            return
        # Only a new STATUS requested by this banner can clear a warning.
        # A delayed OFF, panel response or DIAG is not a completion receipt.
        now = time.monotonic()
        if status.op == "STATUS" and status.tag == self.mtc_check_tag and now < self.mtc_check_deadline:
            self.mtc_check_tag = None
        elif self.mtc_engaged and not status.engaged:
            return
        self.mtc_seen = now
        self.mtc_poll = self.mtc_seen + .75
        if status.engaged:
            output, opening, segment = status.engaged
            if self.mtc_engaged != status.engaged:
                self.note(f"ERR MTC · sortie {output}, ouverture {opening}, segment {segment} · "
                          "un message déjà engagé peut encore partir")
                self.mtc_check_tag = None
            self.mtc_engaged = status.engaged
            self.mtc_indicator("PENDING", port=output)
            return
        if self.mtc_engaged:
            self.note("Position vidéo · retrait MTC terminé, réception vidéo inconnue")
            self.mtc_engaged = self.mtc_check_tag = None
        if status.state == "LOST" and self.mtc_state != "LOST":
            self.note("ERR Sortie MTC perdue · vérifier le port et la frise avant reprise")
        if status.op == "OFF":
            self.note("Position vidéo · arrêt MTC confirmé")
        self.mtc_indicator(status.state, status.rate, status.port)

    def check_mtc(self):
        if __package__:
            from .mtc_send import next_tag
        else:
            from mtc_send import next_tag
        now = time.monotonic()
        self.mtc_poll = now + .75
        if self.mtc_engaged and self.mtc_check_tag is not None and now < self.mtc_check_deadline:
            return
        self.mtc_check_deadline = now + 3
        self.mtc_check_tag = next_tag()
        self.dispatch(f"MTCOUT STATUS {self.mtc_check_tag}")

    def open_mtc_send(self):
        if self.mtc_send is not None:
            self.mtc_send.win.lift()
            return
        if __package__:
            from .mtc_send import MtcSend
        else:
            from mtc_send import MtcSend
        self.mtc_send = MtcSend(self)

    def stop_tempo(self):
        self.dispatch("MCLOCK OFF")

    def tempo_indicator(self, state, bpm=0):
        self.tempo_poll = time.monotonic()+.75
        self.tempo_state = state
        if state == "OFF":
            self.tempo_stop.pack_forget()
            return
        label = ("Perte" if state=="LOST" else
                 f"{bpm/1000:g} BPM".replace(".", ",") if state=="RUNNING" else "À vérifier")
        self.tempo_stop.configure(text=f"MIDI · {label}    ■ Arrêt")
        if not self.tempo_stop.winfo_manager():
            self.tempo_stop.pack(side="left", before=self.command, padx=(0, 6))

    def tempo_response(self, msg):
        if __package__:
            from .tempo import parse_clock
        else:
            from tempo import parse_clock
        fields = msg.split()
        if msg.startswith("ERR "):
            self.note("ERR Tempo MIDI · vérifier la sortie, sa génération et le maître de timecode")
            return
        try:
            clock = parse_clock(fields[4:] if fields[2:3]==["STATUS"] else fields[3:])
        except ValueError:
            self.tempo_indicator("UNKNOWN")
            return
        if clock.state == "LOST" and self.tempo_state != "LOST":
            self.note("ERR Horloge MIDI perdue · vérifier la sortie avant reprise")
        if fields[2:3]==["OFF"]:
            self.note("Tempo MIDI · arrêt confirmé")
        self.tempo_indicator(clock.state, clock.bpm)

    def line_request(self, stop=False):
        if __package__:
            from .line_time import TAGS
        else:
            from line_time import TAGS
        tag = next(TAGS)
        self.line_poll = time.monotonic() + 1
        self.dispatch(f"LTC OFF {tag} ALL" if stop else f"LTC STATUS {tag}")

    def stop_line_time(self):
        if self.line_time is not None:
            self.line_time.off(True)
        else:
            self.line_request(True)

    def line_indicator(self, state):
        self.line_poll = time.monotonic() + 1
        if state == self.line_state:
            return
        self.line_state = state
        if state == "CLOSED":
            self.line_stop.pack_forget()
            return
        name = {"MONITOR": "Écoute", "FAULT": "Défaut", "ARMED": "Maître"}.get(state, "À vérifier")
        self.line_stop.configure(text=f"LTC · {name}    ■ Arrêt")
        self.line_stop.pack(side="left", before=self.command, padx=(0, 6))

    def line_reply(self, msg):
        fields = msg.split(maxsplit=4)
        error = msg.startswith("ERR ")
        tag_at = 2 if error else 3
        if len(fields) <= tag_at:
            return
        tag = fields[tag_at].removeprefix("#")
        op = self.line_requests.get(tag)
        if op is None or (not error and op != fields[2]):
            return
        # Responses older than this one cannot represent the latest state.
        for pending in tuple(self.line_requests):
            del self.line_requests[pending]
            if pending == tag:
                break
        if error:
            if "entrée désarmée" in msg:
                self.line_indicator("CLOSED")
                self.note("ERR Entrée LTC désarmée · vérifier la fermeture du pilote audio")
                return
            if self.line_time is None:
                self.note("ERR Entrée LTC · vérifier l’état de la ligne dans Sorties locales")
            return
        if msg.startswith("OK LTC LIST "):
            return
        if __package__:
            from .line_time import parse_status
        else:
            from line_time import parse_status
        try:
            self.line_indicator(parse_status(msg.split()[4:]).state)
        except ValueError:
            self.line_indicator("UNKNOWN")

    def open_line_time(self):
        if self.line_time is not None:
            self.line_time.win.lift()
            return
        if __package__:
            from .line_time import LineTime
        else:
            from line_time import LineTime
        self.line_time = LineTime(self)

    def open_collaboration(self):
        if self.collaboration is not None:
            self.collaboration.win.lift()
            return
        if __package__:
            from .collaboration import Collaboration
        else:
            from collaboration import Collaboration
        self.collaboration = Collaboration(self)

    def open_timeline(self):
        if self.timeline is not None:
            self.timeline.win.lift()
            return
        if __package__:
            from .timeline import Timeline
        else:
            from timeline import Timeline
        self.timeline = Timeline(self)

    def open_team_host(self):
        if self.team_host is not None:
            self.team_host.win.lift()
            return
        if __package__:
            from .team_host import TeamHost
        else:
            from team_host import TeamHost
        self.team_host = TeamHost(self)

    def open_tempo(self):
        if self.tempo is not None:
            self.tempo.win.lift()
            return
        if __package__:
            from .tempo import Tempo
        else:
            from tempo import Tempo
        self.tempo = Tempo(self)

    def open_latency(self):
        if self.latency is not None:
            self.latency.open()
            return
        if __package__:
            from .latency import Latency
        else:
            from latency import Latency
        self.latency = Latency(self)

    def open_palettes(self, num=None):
        if self.palettes is not None:
            self.palettes.win.lift()
            if num is not None:
                self.palettes.open_id(num)
            return
        if __package__:
            from .palettes import Palettes
        else:
            from palettes import Palettes
        self.palettes = Palettes(self, num or 0)

    def open_preset_batch(self, num=None):
        if self.preset_batch is not None:
            self.preset_batch.win.lift()
            if num is not None:
                self.preset_batch.open_id(num)
            return
        if __package__:
            from .preset_batch import PresetBatch
        else:
            from preset_batch import PresetBatch
        self.preset_batch = PresetBatch(self)
        if num is not None:
            self.preset_batch.open_id(num)

    def open_remotes(self):
        if self.remotes is not None:
            self.remotes.win.lift()
            return
        if __package__:
            from .remotes import Remotes
        else:
            from remotes import Remotes
        self.remotes = Remotes(self)

    def open_gridview(self):
        if self.gridview is not None:
            self.gridview.win.lift()
            return
        if __package__:
            from .gridview import GridView
        else:
            from gridview import GridView
        self.gridview = GridView(self)

    def open_rdm(self, *, universe=None):
        if self.rdm is not None:
            self.rdm.win.lift()
            return self.rdm
        if __package__:
            from .rdm import Panel
        else:
            from rdm import Panel
        self.rdm = Panel(self, universe or getattr(getattr(self, "surface", None),"universe",1))
        return self.rdm

    def open_mcp(self):
        if self.mcp is not None:
            self.mcp.win.lift()
            return
        if __package__:
            from .mcp_panel import Panel
        else:
            from mcp_panel import Panel
        self.mcp = Panel(self)

    def revoke_mcp(self):
        if (panel := getattr(self, "mcp", None)) is not None and panel.control.bridge:
            panel.control.stop()

    def refresh_fixture_library(self, model=None):
        if __package__:
            from . import fixture_library as lib
        else:
            import fixture_library as lib
        lib.reload_library()
        if self.fixture_add is not None:
            self.fixture_add.library_changed(model)
        if self.surface is not None:
            for surface in self.surface.displays.all():
                surface.patch.refresh_types(model)
        if lib.warning():
            self.note("ERR " + lib.warning())

    def open_user_fixture(self, model=None, *, duplicate=False, imported=False):
        if self.surface and self.surface.guard.active:
            return None
        if self.user_fixture is not None:
            self.user_fixture.win.lift()
            return None
        if __package__:
            from .user_fixtures import Editor
        else:
            from user_fixtures import Editor
        self.user_fixture = Editor(self, model, duplicate=duplicate, imported=imported,
                                   on_saved=self.refresh_fixture_library)
        return self.user_fixture

    def open_fixture_review(self, row, revision=None, *, delete=False, model=None):
        if (self.closing or self.lost or self.proc is None or (self.surface and self.surface.guard.active)
                or (delete and model is not None)):
            return
        if self.fixture_review is not None:
            self.fixture_review.win.lift()
            self.note("Aperçu déjà ouvert. Sa cible est conservée.")
            return
        if __package__:
            from .fixture_review import Review
        else:
            from fixture_review import Review
        self.fixture_review = Review(self, row, revision, delete=delete, model=model)
        return self.fixture_review

    def open_fixture_add(self, *, universe=None, picker=None, query=""):
        if self.fixture_add is not None:
            self.fixture_add.win.lift()
            return False
        if __package__:
            from .fixture_add import FixtureAdd
        else:
            from fixture_add import FixtureAdd
        surface = getattr(self, "surface", None)
        if surface and surface.guard.active:
            return False
        self.fixture_add = FixtureAdd(self, universe or getattr(surface, "universe", 1),
                                      picker=picker, query=query)
        return True

    def open_patchbay(self, *, universe=1):
        if self.patchbay is not None:
            self.patchbay.win.lift()
            return
        if __package__:
            from .patchbay import Patchbay
        else:
            from patchbay import Patchbay
        self.patchbay = Patchbay(self, universe=universe)

    def open_motion(self):
        if self.motion is not None:
            self.motion.win.lift()
            return
        if __package__:
            from .motion import Motion
        else:
            from motion import Motion
        self.motion = Motion(self)

    def open_pattern(self):
        if self.pattern is not None:
            self.pattern.win.lift()
            return
        if __package__:
            from .pattern import Pattern
        else:
            from pattern import Pattern
        self.pattern=Pattern(self)

    def open_tracking(self, seq=1, cue=1):
        if self.tracking is not None:
            self.tracking.win.lift()
            self.tracking.open_address(seq, cue)
            return
        if __package__:
            from .tracking import Tracking
        else:
            from tracking import Tracking
        self.tracking = Tracking(self, seq, cue)

    def open_cues(self):
        if self.cues is not None:
            self.cues.win.lift()
            return
        if __package__:
            from .cues import Cues
        else:
            from cues import Cues
        self.cues=Cues(self)

    def open_wing(self):
        if self.wing is not None:
            self.wing.win.lift()
            return
        if __package__:
            from .wing import Wing
        else:
            from wing import Wing
        self.wing=Wing(self)

    def open_dmx_wall(self):
        if self.dmx_wall is not None and not self.dmx_wall.closed:
            self.dmx_wall.win.lift()
            return
        if __package__:
            from .dmx_wall import DmxWall
        else:
            from dmx_wall import DmxWall
        self.dmx_wall = DmxWall(self)

    def open_scene(self):
        if self.scene is not None and not self.scene.closed:
            self.scene.win.lift()
            return
        if __package__:
            from .scene3d import Scene3D
        else:
            from scene3d import Scene3D
        self.scene = Scene3D(self.root, self.directory, desk=self)
        self.scene_refresh = 0
        self.scene_universe = None

    def open_show(self):
        if self.show is not None:
            self.show.win.lift()
            return
        if __package__:
            from .show import Show
        else:
            from show import Show
        self.show = Show(self)

    def import_patch(self):
        if __package__:
            from .importer import open_import
        else:
            from importer import open_import
        return open_import(self)

    def local_sacn(self):
        value=simpledialog.askinteger("sACN local","Priorité de 0 à 200",minvalue=0,maxvalue=200,initialvalue=100,parent=self.root)
        if value is not None:
            self.dispatch(f"OUTPUT SACN {value}")

    def build_menus(self):
        bar = tk.Menu(self.root)
        self.recovery = tk.Menu(bar, tearoff=False)
        bar.add_cascade(label="Sauvegardes", menu=self.recovery)
        for title, cmd in [
                ("Enregistrer", "SAVE"), ("Charger le spectacle", "LOAD"),
                ("Activer la sauvegarde automatique", "AUTOSAVE ON"),
                ("Suspendre la sauvegarde automatique", "AUTOSAVE OFF"),
                ("Créer une copie de secours vérifiée", "REPLICA PUSH"),
                ("Charger la copie de secours vérifiée…", "STANDBY"),
                ("Reprendre la sauvegarde automatique…", "RESUME"),
                ("Charger la version précédente…", "RECOVER"),
                ("Restaurer la version précédente sur disque…", "RESTORE")]:
            self.recovery.add_command(label=title, command=lambda c=cmd: self.dispatch(c))
        self.recovery.add_separator()
        self.live_save = LiveSave(self, self.recovery)
        self.recovery.add_separator()
        self.recovery.add_command(label="Historique et points de retour…", command=self.open_history)
        self.recovery.add_command(label="Comparer les sauvegardes…", command=self.open_recovery)
        self.recovery.add_command(label="Travail partagé…", command=self.open_collaboration)
        self.recovery.add_command(label="Accès des postes invités…", command=self.open_team_host)
        self.recovery.add_command(label="Répétition à trois nœuds…", command=self.open_cluster)
        outputs=tk.Menu(bar,tearoff=False)
        bar.add_cascade(label="Sorties locales",menu=outputs)
        outputs.add_command(label="État des liaisons…", command=self.open_port_overview)
        outputs.add_command(label="Cadence du moteur…", command=self.open_render_status)
        outputs.add_separator()
        outputs.add_command(label="Routage des entrées…", command=self.open_routes)
        outputs.add_command(label="Entrée LTC…", command=self.open_line_time)
        outputs.add_command(label="Arrêt LTC général", command=self.stop_line_time)
        outputs.add_command(label="OSC et ArtTimeCode…", command=self.open_osc_ports)
        outputs.add_command(label="Boîtiers DMX…", command=self.open_interface_picker)
        outputs.add_command(label="Art-Net et sACN…", command=self.open_net_dmx)
        outputs.add_command(label="USB DMX…", command=self.open_usb_link)
        outputs.add_command(label="Tempo MIDI partagé…", command=self.open_tempo)
        outputs.add_command(label="Arrêter le tempo partagé", command=self.stop_tempo)
        outputs.add_command(label="Position vidéo · MTC…", command=self.open_mtc_send)
        outputs.add_command(label="Arrêter la sortie MTC", command=self.stop_mtc)
        outputs.add_command(label="Ports MIDI…", command=self.open_midi_ports)
        outputs.add_command(label="Télécommandes MIDI et OSC…", command=self.open_remotes)
        outputs.add_separator()
        outputs.add_command(label="État des témoins",command=lambda:self.dispatch("OUTPUT"))
        outputs.add_command(label="Activer le témoin sACN…",command=self.local_sacn)
        outputs.add_command(label="Arrêter le témoin sACN",command=lambda:self.dispatch("OUTPUT SACN OFF"))
        outputs.add_separator()
        outputs.add_command(label="Découvrir le patch · Art-Net",command=lambda:self.dispatch("DISCOVER ARTNET"))
        outputs.add_command(label="Découvrir le patch · sACN",command=lambda:self.dispatch("DISCOVER SACN"))
        rig = tk.Menu(bar,tearoff=False)
        rig.add_command(label="Calibration et cellules…", command=self.open_calibration)
        rig.add_command(label="AI Control   /   MCP…", command=self.open_mcp)
        rig.add_command(label="Insert New Fixtures…", command=self.open_fixture_add)
        rig.add_command(label="Nouveau type de projecteur…", command=self.open_user_fixture)
        rig.add_command(label="Plan de patch…", command=self.open_patchbay)
        rig.add_command(label="Importer un patch GDTF ou MVR…",command=self.import_patch)
        rig.add_command(label="Exporter le patch et les positions en MVR…", command=self.sceneio.export_scene)
        rig.add_command(label="Lister l’univers affiché",command=lambda:self.dispatch("RIG "+self.universe.get()))
        rig.add_command(label="Plages GDTF…",command=self.open_gdtf)
        bar.add_cascade(label="Projecteurs",menu=rig)
        self.video_menu = tk.Menu(bar, tearoff=False)
        bar.add_cascade(label="MadMapper", menu=self.video_menu)
        self.video_menu.add_command(label="Position vidéo · MTC…", command=self.open_mtc_send)
        self.video_menu.add_command(label="Répétition à blanc…", command=self.open_mapper_rehearsal)
        self.video_menu.add_command(label="Cues MIDI…", command=self.open_mapper_midi)
        self.video_menu.add_command(label="Entrées de pixels…", command=self.open_pixel_routes)
        self.video_menu.add_command(label="Liaison OSC et catalogue…", command=self.open_mapper_link)
        self.video_menu.add_separator()
        self.video_menu.add_command(label="État du simulateur",command=lambda:self.dispatch("MM STATUS"))
        self.video_menu.add_command(label="Explorer OSCQuery simulé",command=self.open_explorer)
        self.video_menu.add_command(label="Simuler une cue vidéo…",
                                    command=lambda: self.mapper_action("CUE"))
        self.video_menu.add_command(label="Simuler l’opacité…",
                                    command=lambda: self.mapper_action("OPACITY"))
        for i, strip in enumerate(self.playbacks, 1):
            self.video_menu.add_separator()
            for title, verb in [("Lier une cue vidéo…", "LINK"), ("Retirer le lien", "UNLINK")]:
                self.video_menu.add_command(label=f"Piste {i} · {title}",
                                            command=lambda a=verb, b=strip: self.mapper_action(a, b))
        programmer=tk.Menu(bar,tearoff=False)
        bar.add_cascade(label="Programmeur",menu=programmer)
        programmer.add_command(label="Plages GDTF…",command=self.open_gdtf)
        programmer.add_command(label="Usages des presets…", command=self.open_preset_refs)
        programmer.add_command(label="Lots de presets…", command=self.open_preset_batch)
        programmer.add_command(label="Palettes de presets…", command=self.open_palettes)
        programmer.add_command(label="Valeurs et presets…",command=self.open_programmer)
        programmer.add_command(label="Grille de sélection et groupes…",command=self.open_gridview)
        programmer.add_command(label="Recettes de cue…",command=self.open_recipes)
        programmer.add_command(label="Preview · Mémoire séparée",command=lambda:self.dispatch("BLIND ON"))
        programmer.add_command(label="Revenir au programmeur direct",command=lambda:self.dispatch("BLIND OFF"))
        actions=tk.Menu(bar,tearoff=False)
        bar.add_cascade(label="Macros",menu=actions)
        actions.add_command(label="Liste",command=lambda:self.dispatch("MACROS"))
        actions.add_command(label="Atelier et extensions…", command=self.open_action_editor)
        actions.add_command(label="Définir…",command=lambda:self.macro(True))
        actions.add_command(label="Exécuter…",command=lambda:self.macro(False))
        views = tk.Menu(bar, tearoff=False)
        views.add_command(label="Surface de conduite / diagnostic DMX    Maj+F2", command=self.switch_surface)
        views.add_command(label="Compensation du timecode…", command=self.open_latency)
        views.add_command(label="Frise de timecode…", command=self.open_timeline)
        views.add_command(label="Scène et timecode", command=self.open_show)
        views.add_command(label="Mur DMX…", command=self.open_dmx_wall)
        views.add_command(label="Scène 3D en direct", command=self.open_scene)
        views.add_command(label="Priorités et masters…",command=self.open_mix)
        views.add_command(label="Repérage et maintien…", command=self.open_overrides)
        views.add_command(label="Plans tactiles…",command=self.open_layouts)
        views.add_command(label="Exécuteurs",command=self.open_wing)
        views.add_command(label="Parties et noms de cue…",command=self.open_parts)
        views.add_command(label="Feuille de séquence",command=self.open_cues)
        views.add_command(label="Suivi des cues…", command=self.open_tracking)
        views.add_command(label="Édition de cycle",command=self.open_pattern)
        views.add_command(label="Trajectoires Pan / Tilt", command=self.open_motion)
        bar.add_cascade(label="Vues", menu=views)
        if __package__:
            from .workspaces import Workspaces
        else:
            from workspaces import Workspaces
        self.workspaces = Workspaces(self)
        self.workspaces.menu(bar)
        help_menu = tk.Menu(bar, tearoff=False)
        help_menu.add_command(label="Guides locaux", command=self.open_guides)
        help_menu.add_separator()
        for title, topic in (("Sorties USB DMX", "USB DMX"), ("Priorités et fusion", "HTP LTP"),
                             ("MadMapper", "MadMapper")):
            help_menu.add_command(label=title, command=lambda t=topic: self.open_guides(t))
        bar.add_cascade(label="Aide", menu=help_menu)
        self.root.configure(menu=bar)

    def open_explorer(self):
        if self.explorer is None:
            if __package__:
                from .oscquery import Explorer
            else:
                from oscquery import Explorer
            self.explorer=Explorer(self)
        else:
            self.explorer.win.lift()

    def macro(self, define):
        number=simpledialog.askinteger("Macro","Numéro de macro",parent=self.root,minvalue=1,maxvalue=65535)
        if number is None:
            return
        if not define:
            self.dispatch(f"RUN {number}")
            return
        body=simpledialog.askstring("Macro","Éditions séparées par un point-virgule",parent=self.root)
        if body:
            self.dispatch(f"MACRO {number} {body}")

    def mapper_action(self, verb, strip=None):
        if verb == "OPACITY":
            percent = simpledialog.askinteger("MadMapper simulé", "Opacité en pourcentage",
                                               parent=self.root, minvalue=0, maxvalue=100)
            if percent is not None:
                self.dispatch(f"MM OPACITY {percent / 100}")
            return
        if strip is not None:
            try:
                if self.initial_sync or self.renumber_sync or self.lost:
                    raise ValueError
                cue = surface_cue_number.parse_input(strip.cue.get().strip())
                address = f"{strip.sequence.get().strip()}:{cue}"
                surface_cue_number.parse_address(address)
            except ValueError:
                self.note("ERR Séquence ou cue incorrecte")
                return
            if verb == "UNLINK":
                self.dispatch(f"UNLINK {address} MM")
                return
        prompt = "Numéro de cue vidéo" if strip is None else f"Cue vidéo pour la cue lumière {address}"
        cue = simpledialog.askinteger("MadMapper simulé", prompt, parent=self.root,
                                      minvalue=1, maxvalue=65536)
        if cue is not None:
            self.dispatch(f"MM CUE {cue}" if strip is None else f"LINK {address} MM {cue}")

    def controls(self, left):
        patch = panel(left, "01    PATCH")
        button(patch.winfo_children()[0], "Plan de patch", self.open_patchbay).pack_configure(side="right")
        r = row(patch)
        label(r, "ID")
        fixture = entry(r, "1", 5)
        label(r, "Univers")
        universe = entry(r, "1", 5)
        label(r, "Adresse")
        address = entry(r, "1", 4)
        r = row(patch)
        profile = ttk.Combobox(r, values=tuple(profiles.BUILTINS), width=10, font=FONT, state="readonly")
        profile.current(0)
        profile.pack(side="left", padx=(0, 6), expand=True, fill="x")
        button(r, "Ajouter", lambda: self.dispatch(
            f"PATCH {fixture.get()} {universe.get()} {address.get()} {profile.get()}"), LIVE)

        prog = panel(left, "02    PROGRAMMEUR")
        button(prog.winfo_children()[0], "Grille", self.open_gridview).pack_configure(side="right")
        r = row(prog)
        label(r, "IDs")
        ids = entry(r, "1", 10, lambda: self.dispatch("SELECT " + ids.get()), True)
        button(r, "Sélectionner", lambda: self.dispatch("SELECT " + ids.get()))
        r = row(prog)
        label(r, "Attribut")
        attr = ttk.Combobox(r, values=profiles.ATTRIBUTES, width=11, font=FONT, state="readonly")
        attr.current(0)
        attr.pack(side="left", expand=True, fill="x")
        r = row(prog)
        label(r, "16 bits")
        apply = lambda: self.dispatch(f"SET {attr.get()} {value.get()}")
        value = entry(r, "65535", 7, apply, True)
        button(r, "Appliquer", apply, EDIT)
        button(r, "CLEAR", lambda: self.dispatch("CLEAR"))
        r = row(prog)
        for level in (0, 25, 50, 75, 100):
            def set_level(n=level):
                value.delete(0, "end")
                value.insert(0, str(as_u16(n)))
                apply()
            button(r, f"{level} %", set_level, stretch=True)

        mix = tk.Frame(left, bg=PANEL, padx=10, pady=5)
        mix.pack(fill="x", pady=(0, 7))
        r = row(mix)
        label(r, "03    SÉQUENCES", FG).configure(font=BOLD)
        button(r, "Mélange…", self.open_mix)
        button(r, "STOP ALL", lambda: self.dispatch("STOP ALL"), ERROR).pack_configure(side="right")
        one = Playback(mix, 1, self)
        tk.Frame(mix, height=1, bg=EDGE).pack(fill="x", pady=4)
        two = Playback(mix, 2, self)
        self.playbacks = (one, two)
        master = tk.Frame(left, bg=PANEL, padx=10, pady=5)
        master.pack(fill="x")
        r = row(master)
        label(r, "04    GRAND MASTER", FG).configure(font=BOLD)
        self.master, self.push_master = slider(r, lambda n: self.dispatch(f"MASTER {n}"))
        self.ids, self.attribute = ids, attr

    def trace(self):
        ids = self.ids.get().split()
        if not ids or not ids[0].isascii() or not ids[0].isdecimal():
            self.note("ERR Indiquer un projecteur dans le champ IDs.")
            return
        self.dispatch(f"TRACE {ids[0]} {self.attribute.get()}")

    def capture(self, right):
        capture = panel(right, "DMX    /    CAPTURE ART-NET")
        r = row(capture)
        label(r, "Univers")
        self.universe = entry(r, "1", 6)
        button(r, "‹", lambda: self.turn(-1))
        self.range = label(r, "001 – 128", FG)
        button(r, "›", lambda: self.turn(1))
        button(r, "Scène", self.open_show)
        self.clock = label(r, "En attente")
        self.clock.pack_configure(side="right")
        self.grid = tk.Canvas(capture, bg=FIELD, height=295, width=458, highlightthickness=0)
        self.grid.pack(fill="x", pady=5)
        self.grid.bind("<Configure>", lambda _: setattr(self, "displayed", None))
        r = row(capture, 0)
        label(r, "Adresse   /   valeur 0–255")
        button(r, "Tracer le 1er ID et son attribut", self.trace).pack_configure(side="right")

    def turn(self, step):
        self.page = (self.page + step) % 4
        start = self.page * 128
        self.range.configure(text=f"{start+1:03} – {start+128:03}")

    def _end_refresh(self, event):
        if event.widget is self.root:
            self.direct_load.clear()
            if self.refresh_timer is not None:
                self.root.after_cancel(self.refresh_timer)
                self.refresh_timer = None

    def _missed_replies(self, lost):
        if getattr(self, "mcp", None) is not None:
            self.revoke_mcp()
        total = self._reply_gap[1] if self._reply_gap and self._reply_gap[0] is self.monitor else 0
        self._reply_gap = self.monitor, total + lost
        if self.direct_load.pending:
            self.direct_load.interrupted("Réponses du moteur incomplètes.")
        self.live_save.missed_replies()
        if index := getattr(self, "recent_saves", None):
            index.cancel()

    def _after_gap(self, running):
        if not self._reply_gap:
            return
        monitor, lost = self._reply_gap
        if self.monitor is not monitor:
            self._reply_gap = None
            return
        if monitor.messages:
            return
        self._reply_gap = None
        alert = "1 réponse du moteur perdue" if lost == 1 else f"{lost} réponses du moteur perdues"
        self.note(f"ERR {alert}. Vérifier les niveaux et les reçus avant de reprendre.")
        # A status query cannot replay a gesture or start a disk write.
        if running and not self.closing and not self.lost:
            self.dispatch("STATUS")

    def refresh(self):
        self.refresh_timer = None
        for _ in range(50):
            msg, lost = self.monitor.next_reply()
            if msg is None:
                break
            if lost:
                self._missed_replies(lost)
            if index := getattr(self, "recent_saves", None):
                index.receive(self, msg)
            if getattr(self, "rdm", None) is not None and self.rdm.receive(msg):
                continue
            if getattr(self, "mcp", None) is not None and self.mcp.control.receive(msg):
                continue
            if msg.startswith(("OK AIFIXTURE ", "ERR AIFIXTURE ")):
                link = getattr(self, "usb_link", None)
                if link is not None and not link.closed:
                    link.fixture.receive(link, msg, time.monotonic())
                continue
            if self.direct_load.receive(msg):
                continue
            if msg.startswith(("OK SURFACE ", "ERR SURFACE ")):
                if getattr(self, "surface", None) is not None:
                    self.surface.receive(msg)
                    if self.direct_load.pending:
                        self.direct_load.observe()
                continue
            surface = getattr(self, "surface", None)
            if surface and surface.route(msg):
                continue
            if msg.startswith(("OK TIMEVIEW ", "ERR TIMEVIEW ", "OK ASSIGNLIST ", "ERR ASSIGNLIST ", "OK PLAYBACKS ", "ERR PLAYBACKS ", "OK ATVIEW ", "ERR ATVIEW ", "OK PROGCLOCK ", "ERR PROGCLOCK ", "OK ENCVIEW ", "ERR ENCVIEW ", "OK PTIMEVIEW ", "ERR PTIMEVIEW ", "OK PPHASEVIEW ", "ERR PPHASEVIEW ", "OK PSPEEDVIEW ", "ERR PSPEEDVIEW ", "OK PMEASUREVIEW ", "ERR PMEASUREVIEW ", "OK PSTEPVIEW ", "ERR PSTEPVIEW ", "OK PCSTEPVIEW ", "ERR PCSTEPVIEW ")):
                continue
            report = None
            if re.match(r"ERR RENUMEDIT #[1-9][0-9]* commande appliquée revision=[1-9][0-9]* ", msg):
                # The edit reached the renderer. Show the error and retire
                # old addresses even though the subsequent disk write failed.
                report = msg
                msg = "OK RENUMEDIT"
            if msg.startswith("OK RENUMEDIT"):
                self.renumber_sync = True
                self.dispatch("STATUS")
            if getattr(self, "fixture_review", None) is not None and self.fixture_review.receive(msg):
                continue
            if getattr(self, "fixture_add", None) is not None and self.fixture_add.receive(msg):
                continue
            if msg.startswith(("OK USBLINK ", "ERR USBLINK ")):
                self.usb_watch.receive(msg)
                if getattr(self, "usb_link", None) is not None:
                    self.usb_link.receive(msg)
                continue
            if (msg.startswith(("OK PATCHSET ", "ERR PATCHEDIT ", "ERR commande appliquée "))
                    and getattr(self, "usb_link", None) is not None):
                self.usb_link.patch_receipt(msg)
            if render_status.route(self, msg) or port_overview.route(self, msg):
                continue
            if self.live_save.receive(msg):
                continue
            if self.shared and msg.startswith("OK LOCALID "):
                if self.birth is None:
                    self.birth = reattach.identity(msg, self.proc.pid)
                continue
            # Private, potentially long previews must not enter the shared log,
            # even if the originating dialog has already been dismissed.
            if msg.startswith(("OK ACTIONDIFF ", "ERR ACTIONDIFF ")):
                if self.action_editor is not None:
                    self.action_editor.receive(msg)
                continue
            if msg.startswith(("OK COOKPAGE ", "ERR COOKPAGE ", "OK COOKPLAN ", "ERR COOKPLAN ",
                               "OK COOKPROOF ", "ERR COOKPROOF ")):
                if self.recipes is not None:
                    self.recipes.receive(msg)
                continue
            if msg.startswith(("OK CALIBPLAN ", "ERR CALIBPLAN ")):
                if self.calibration is not None:
                    self.calibration.receive(msg)
                continue
            if msg.startswith(("OK MCPLAN ", "ERR MCPLAN ")):
                if self.mapper_midi is not None:
                    self.mapper_midi.receive(msg)
                continue
            # Source IDs in a late reply stay private after the view closes.
            if msg.startswith(("OK ROUTEMIX ", "ERR ROUTEMIX ")):
                if self.routes is not None:
                    self.routes.receive(msg)
                continue
            if msg.startswith(("OK PLAYTRACK ", "ERR PLAYTRACK ")):
                if self.parts is not None:
                    self.parts.receive(msg)
                continue
            if msg.startswith(("OK REMOTE LIST #", "ERR REMOTE LIST #",
                               "OK REMOTE EDIT #", "ERR REMOTE EDIT #",
                               "OK REMOTE STATE #", "ERR REMOTE STATE #",
                               "OK REMOTE TEST #", "ERR REMOTE TEST #")):
                # Le descripteur reste privé. Un refus du simulateur ne doit
                # pas interrompre une autre touche, notamment celle du plan.
                if self.remotes is not None:
                    self.remotes.receive(msg)
                if msg.startswith(("ERR REMOTE TEST #", "ERR REMOTE EDIT #")) or " event=" in msg:
                    self.note(msg)
                continue
            if mapper_rehearsal.route(self, msg):
                continue
            if self.direct_load.pending:
                self.direct_load.observe(msg)
            if self.readout.receive(msg):
                continue
            if msg.startswith(("OK LOADCUE ", "ERR LOADCUE ")):
                msg = route_loadcue(self, msg)
                if not msg:
                    continue
            if msg.startswith(("OK RATEVIEW ", "ERR RATEVIEW ", "OK RATESEQ ", "ERR RATESEQ ")):
                if self.cues is not None:
                    self.cues.receive(msg)
                if msg.startswith(("OK RATESEQ ", "ERR RATESEQ ")):
                    if self.parts is not None:
                        self.parts.receive(msg)
                    self.note(msg)
                continue
            # The sheet shares PARTEDIT with the parts panel. Only its tagged
            # refusals are private. Successful edits reach all relevant views.
            if msg.startswith(("OK SHEET #", "ERR SHEET #", "ERR PARTEDIT #")):
                if self.cues is not None:
                    self.cues.receive(msg)
                elif msg.startswith("ERR PARTEDIT #"):
                    self.note("ERR Feuille de séquence · modification refusée")
                continue
            if msg.startswith("ERR commande appliquée ") and re.search(r" #[1-9][0-9]{0,19}$", msg):
                if self.cues is not None:
                    self.cues.receive(msg)
                self.note(msg)
                self.dispatch("STATUS")
                msg = "OK PARTEDIT"  # invalidate other views without failing their own pending edit
            if self.gdtf_view is not None and self.gdtf_view.receive(msg):
                continue
            if gdtf_reply(msg):
                continue
            # Dispatch reserved SCENEGET replies before the patch planner.
            # Late replies must remain private even after the grid closes.
            if msg.startswith(("OK SCENEGET #", "ERR SCENEGET #")):
                if __package__:
                    from .gridview import cells_reply
                    from .recipe_share import scene_reply
                else:
                    from gridview import cells_reply
                    from recipe_share import scene_reply
                if scene_reply(msg):
                    if self.recipes is not None:
                        self.recipes.receive(msg)
                    continue
                if cells_reply(msg):
                    if self.gridview is not None:
                        self.gridview.receive(msg)
                    continue
            own_override = self.override_status.notice(msg)
            if self.overrides is not None:
                self.overrides.receive(msg)
            if own_override:
                continue
            # The recovery dialog owns its ticket and the private return
            # point name. A successful LOAD still reaches every other view.
            opening = getattr(self, "opening", None)
            if opening is not None:
                loaded = getattr(opening, "loaded", False)
                opening.receive(msg)
                if not loaded and getattr(opening, "loaded", False):
                    if __package__:
                        from . import show_recent
                    else:
                        import show_recent
                    if warning := show_recent.remember(opening):
                        self.note(warning)
            if self.recovery_view is not None:
                self.recovery_view.receive(msg)
            if msg.startswith(("OK RECOVERY ", "ERR RECOVERY ")):
                if self.history is not None and (msg.startswith("ERR ") or " CHECK " in msg):
                    self.history.expire()
                    self.history.choose()
                if msg.startswith("ERR "):
                    self.note("ERR Reprise · opération refusée, comparer à nouveau les sauvegardes")
                continue
            if msg.startswith("OK LOAD RECOVERY "):
                msg = "OK LOAD RECOVERY autosave=off " + msg.rsplit(" ", 1)[-1]
            if self.pixel_routes is not None and self.pixel_routes.receive(msg):
                continue
            if msg.startswith(("OK PIXELPLAN ", "ERR PIXELPLAN ", "OK PIXELSIGNAL ", "ERR PIXELSIGNAL ",
                               "OK PIXELRESET ", "ERR PIXELRESET ")):
                if msg.startswith("ERR "):
                    self.note("ERR Entrées de pixels · demande refusée")
                continue
            if self.motion is not None and self.motion.receive(msg):
                continue
            if self.palettes is not None and self.palettes.receive(msg):
                continue
            if msg.startswith(("OK PALETTEVIEW ", "ERR PALETTEVIEW ")):
                if msg.startswith("ERR "):
                    self.note("ERR Palettes · lecture refusée")
                continue
            if self.tracking is not None and self.tracking.receive(msg):
                continue
            if msg.startswith(("OK TRACKVIEW ", "ERR TRACKVIEW ")):
                if msg.startswith("ERR "):
                    self.note("ERR Suivi des cues · vérifier la séquence et la plage demandées")
                continue
            if self.mtc_send is not None:
                self.mtc_send.receive(msg)
            if msg.startswith(("OK MTCOUT ", "ERR MTCOUT ")):
                self.mtc_response(msg)
                continue
            if self.preset_batch is not None and self.preset_batch.receive(msg):
                continue
            if (msg.startswith(("OK TC LATENCY #", "ERR TC LATENCY #"))
                    and msg.split(" ", 4)[3] in self.timeline_tags):
                # Réserver ces retours à la frise, même après fermeture ou reprise.
                if self.timeline is not None:
                    self.timeline.receive(msg)
                continue
            if self.latency is not None and self.latency.receive(msg):
                continue
            if self.tempo is not None:
                self.tempo.receive(msg)
            if msg.startswith(("OK MCLOCK ", "ERR MCLOCK ")):
                self.tempo_response(msg)
                continue
            if self.team_host is not None and self.team_host.receive(msg):
                continue
            if msg.startswith(("OK COLLAB REQUEST ", "ERR COLLAB REQUEST ")):
                continue
            if self.collaboration is not None:
                self.collaboration.receive(msg)
            if msg.startswith(("OK COLLAB ", "ERR COLLAB ")):
                # Never expose proposal contents, names or access numbers.
                if (msg.startswith("OK COLLAB ACCEPT ") and " state=APPLIED " in msg
                        and " replay=0 " in msg):
                    msg = "OK BATCH partagé " + msg.rsplit(" ", 1)[-1]
                elif msg.startswith("ERR ") and "commande appliquée" in msg:
                    self.note("ERR Lot partagé appliqué · vérifier la sauvegarde automatique")
                    self.dispatch("STATUS")
                    msg = "OK BATCH partagé"
                else:
                    if msg.startswith("ERR ") and self.collaboration is None:
                        self.note("ERR Travail partagé · vérifier les accès et la révision")
                    continue
            if self.timeline is not None:
                self.timeline.receive(msg)
            if msg.startswith(("OK TCVIEW ", "ERR TCVIEW ", "ERR TCEDIT ")):
                if "commande appliquée" in msg:
                    self.note("ERR Frise modifiée · vérifier la sauvegarde automatique")
                    self.dispatch("STATUS")
                    msg = "OK TCEDIT"
                else:
                    if msg.startswith("ERR ") and self.timeline is None:
                        self.note("ERR Frise · vérifier le filtre et la révision")
                    continue
            if self.line_time is not None and msg.startswith(("OK ", "ERR LTC ")):
                self.line_time.receive(msg)
            if msg.startswith(("OK LTC ", "ERR LTC ")):
                self.line_reply(msg)
                continue
            if msg.startswith(("OK LOAD ", "OK RESTORE ", "OK RESUME ", "OK STANDBY ",
                               "OK RECOVER ", "OK RELEASE", "OK TC STOP", "OK STOP ALL")):
                self.line_requests.clear()
                self.line_indicator("CLOSED")
                self.tempo_indicator("OFF")
                if self.mtc_state != "OFF":
                    # The stop command acknowledged withdrawing authority.
                    # Only MTCOUT can report an outstanding driver call.
                    if not self.mtc_engaged:
                        self.mtc_indicator("UNKNOWN")
                    self.mtc_poll = 0
            if self.mtc_state != "OFF" and msg.startswith(("OK TC PLAY", "OK TC SEEK", "OK TC PAUSE",
                                                           "OK MIDI OFF", "OK MIDI OUTPUT")):
                self.mtc_poll = 0
            if self.history is not None and msg.startswith(("OK ", "ERR HISTORY ", "ERR commande appliquée")):
                self.history.receive(msg)
            if msg.startswith(("OK HISTORY ", "ERR HISTORY ")):
                if msg.startswith("ERR "):
                    if "commande appliquée" in msg:
                        # An applied checkpoint may already have disconnected the bridge.
                        # Do not forward the private checkpoint name or validation ticket.
                        if self.mapper_link is not None:
                            self.mapper_link.applied_unknown()
                        self.note("ERR Historique · commande appliquée, sauvegarde automatique suspendue")
                        self.initial_sync = True
                        self.scene_universe = None
                        self.dispatch("STATUS")
                    else:
                        self.note("ERR Historique · opération refusée, actualiser les points et la révision")
                elif " SAVE name=" in msg:
                    self.note("Historique · écriture acquittée, vérifier la liste des points")
                continue
            if msg.startswith("OK LOAD HISTORY "):
                # The history view owns the private checkpoint names and ticket.
                msg = "OK LOAD HISTORY " + msg.rsplit(" ", 1)[-1]
            if self.mapper_midi is not None and msg.startswith(("OK ", "ERR MCVIEW ", "ERR MCLIVE ", "ERR MCEDIT ",
                                                                  "ERR MCCHANGE ", "ERR commande appliquée ", "ERR MIDI ")):
                self.mapper_midi.receive(msg)
            if msg.startswith(("OK MCVIEW ", "ERR MCVIEW ", "OK MCLIVE ", "ERR MCLIVE ")):
                if msg.startswith("ERR "):
                    self.note("ERR MIDI · vérifier la cue et l’autorisation de la sortie")
                elif msg.startswith(("OK MCLIVE ARM ", "OK MCLIVE OFF ")):
                    self.note("MIDI · " + ("autorisation confirmée" if msg.startswith("OK MCLIVE ARM ") else "autorisation retirée"))
                continue
            if msg.startswith(("OK ACTIONVIEW ", "OK ACTIONCHECK ", "ERR ACTIONVIEW ", "ERR ACTIONCHECK ", "ERR ACTIONEDIT ")):
                if self.action_editor is not None:
                    self.action_editor.receive(msg)
                if msg.startswith("ERR "):
                    self.note(msg)
                    if "commande appliquée" in msg:
                        self.dispatch("STATUS")
                continue
            if self.action_editor is not None and (msg.startswith("OK ") or "commande appliquée" in msg):
                self.action_editor.receive(msg)
            if msg.startswith(("OK SOCKET ", "ERR SOCKET ")):
                if self.osc_ports is not None:
                    self.osc_ports.receive(msg)
                elif msg.startswith("ERR "):
                    self.note("ERR SOCKET · vérifier les ports OSC et ArtTimeCode")
                elif not msg.startswith(("OK SOCKET STATUS ", "OK SOCKET BINDINGS ")):
                    self.note("Ports OSC et ArtTimeCode · " + msg.split()[2])
                continue
            if msg.startswith(("OK LOAD", "OK RESTORE", "OK RESUME", "OK STANDBY", "OK RECOVER")):
                for view in (self.net_dmx, self.midi_ports):
                    if view is not None:
                        view.receive(msg)
            if self.osc_ports is not None and msg.startswith("OK "):
                self.osc_ports.receive(msg)
            if msg.startswith(("OK NET ", "ERR NET ")):
                if self.net_dmx is not None:
                    self.net_dmx.receive(msg)
                elif msg.startswith(("OK NET TIMING ", "ERR NET TIMING ", "OK NET ARTSYNC ", "ERR NET ARTSYNC ",
                                     "OK NET SACNSYNC ", "ERR NET SACNSYNC ",
                                     "OK NET SACNSEND ", "ERR NET SACNSEND ")):
                    continue
                elif msg.startswith("ERR "):
                    self.note("ERR NET · commande refusée, vérifier les liaisons DMX")
                elif not msg.startswith("OK NET STATUS "):
                    self.note("Réseau DMX · " + msg.split()[2])
                continue
            if msg.startswith(("OK MIDI ", "ERR MIDI ")):
                if self.midi_ports is not None:
                    self.midi_ports.receive(msg)
                elif msg.startswith("ERR "):
                    self.note("ERR MIDI · commande refusée, vérifier les ports MIDI")
                elif not msg.startswith(("OK MIDI LIST ", "OK MIDI STATUS ")):
                    self.note(msg)
                continue
            if msg.startswith(("OK BRIDGE ", "ERR BRIDGE ")):
                if self.mapper_link is not None:
                    self.mapper_link.receive(msg)
                elif not msg.startswith(("OK BRIDGE STATUS ", "OK BRIDGE MAPPED ", "OK BRIDGE METRICS ")):
                    self.note(msg.split(" ip=")[0])
                continue
            if self.mapper_link is not None and self.mapper_link.receive(msg):
                continue
            if msg.startswith(("OK MAPVIEW ", "ERR MAPVIEW ")):
                continue
            if self.cluster is not None and self.cluster.receive(msg):
                continue
            if msg.startswith(("OK CLUSTER RATEVIEW ", "ERR CLUSTER RATEVIEW ")):
                continue
            if self.sceneio.receive(msg):
                continue
            if msg.startswith("OK SCENE RIG "):
                if int(msg.split()[3]) == self.scene_universe:
                    self.scene_patch = profiles.rig(msg)
                    if self.scene is not None and not self.scene.closed:
                        self.scene.placements(self.scene_universe, msg)
                continue
            if msg.startswith(("OK POSITION ", "ERR SCENEEDIT ")):
                self.scene_refresh = 0
                if self.scene is not None and not self.scene.closed and hasattr(self.scene, "receive"):
                    self.scene.receive(msg)
            if self.gridview is not None and self.gridview.receive(msg):
                continue
            if self.patchbay is not None and self.patchbay.receive(msg):
                continue
            # A page of MVR metadata may arrive after its consumer closed.
            # Do not copy names, positions or UUIDs into the general log.
            if msg.startswith("OK SCENEGET "):
                continue
            if msg.startswith(("OK LOAD","OK RESTORE","OK RESUME", "OK STANDBY","OK RECOVER","OK PATCH ","OK PATCHSET ","OK REPATCH ","OK MOVESET ","OK PROFILESET ","OK LIBMODE ","OK FIXDELETE ","OK UNDO","OK REDO")):
                self.scene_universe = None
            if self.pattern is not None and self.pattern.receive(msg):
                continue
            if self.preset_refs is not None and self.preset_refs.receive(msg):
                continue
            if msg.startswith(("OK REFS ", "ERR REFS ")):
                if msg.startswith("ERR "):
                    self.note("ERR Preset · lecture des usages refusée")
                continue
            if self.programmer is not None and self.programmer.receive(msg):
                continue
            if self.calibration is not None and self.calibration.receive(msg):
                continue
            if self.recipes is not None and self.recipes.receive(msg):
                continue
            if self.parts is not None and self.parts.receive(msg):
                continue
            if self.routes is not None and self.routes.receive(msg):
                continue
            # The pages include complete source IDs. A stale response can
            # outlive its request, even with both video windows still open.
            if msg.startswith(("OK ROUTES ", "ERR ROUTES ")):
                if msg.startswith("ERR "):
                    self.note("ERR Entrées · lecture refusée")
                continue
            if self.mix is not None and self.mix.receive(msg):
                continue
            if self.remotes is not None and self.remotes.receive(msg):
                continue
            if self.cues is not None and self.cues.receive(msg):
                continue
            if msg == "OK PARTEDIT" or msg.startswith(("OK HOLDVIEW ", "ERR HOLDVIEW ")):
                continue
            if self.layouts is not None and self.layouts.receive(msg):
                continue
            if self.wing is not None and self.wing.receive(msg):
                continue
            if self.explorer is not None:
                self.explorer.receive(msg)
            if self.show is not None and self.show.receive(msg):
                continue
            if msg.startswith("OK TCEDIT"):
                self.note("Frise · modification enregistrée dans l’historique")
                continue
            if msg.startswith("OK COOKMERGE "):
                self.note("Recettes · calculs actualisés, lectures en cours conservées")
                self.dispatch("STATUS")
                continue
            if msg.startswith(("OK MCCHANGE ", "OK CALIBCOPY ")):
                midi = msg.startswith("OK MCCHANGE ")
                self.note("MIDI · réattribution enregistrée, vérifier les autorisations" if midi
                          else "Calibration · copie enregistrée, vérifier les niveaux")
                self.dispatch("STATUS")
                continue
            if msg.startswith(("OK ROUTE ", "OK UNROUTE ", "OK REARM ")):
                verb = msg.split()[1]
                receipt = {"ROUTE": "route mémorisée", "UNROUTE": "route retirée",
                           "REARM": "réarmement accepté"}
                self.note("Entrées · " + receipt[verb])
                continue
            if msg.startswith(("ERR ROUTEEDIT ", "ERR ROUTEREARM ")):
                self.note("ERR Entrées · " + re.sub(r"(?i)\b[0-9a-f]{32}\b", "[CID]", msg.split(" ", 2)[2]))
                continue
            if msg.startswith("OK PIXELEDIT "):
                self.note("Entrées de pixels · lot enregistré")
                self.dispatch("STATUS")
                continue
            if msg.startswith(("OK MOTION ", "OK PALCHANGE ")):
                self.note("Trajectoire appliquée" if msg.startswith("OK MOTION ") else "Palette · opération enregistrée")
                self.dispatch("STATUS")
                continue
            if msg.startswith(("OK GRIDVIEW ", "OK PATTERNVIEW ")):
                # Late replies can outlive the dialog that requested them.
                continue
            self.note(report or msg)
            if msg.startswith("OK page="):
                self.synchronize(msg)
            elif msg.startswith("OK ") and msg.split()[1] in (
                    "LOAD", "RESTORE", "RECOVER", "RESUME", "STANDBY", "UNDO", "REDO", "AUTOSAVE", "PAGE", "MACRO", "UNMACRO", "RUN", "BATCH", "PATCHSET", "MOVESET", "PROFILESET", "LIBMODE", "FIXDELETE", "BLIND", "PROGMUTE"):
                if msg.split()[1] in ("LOAD", "RESTORE", "RECOVER", "RESUME", "STANDBY"):
                    self.initial_sync = True
                self.dispatch("STATUS")
            elif msg.startswith("ERR commande appliquée"):
                self.dispatch("STATUS")
            elif re.fullmatch(r"OK MASTER [0-9]{1,5}",msg):
                self.master.press.readback(msg.split()[-1])
            elif re.fullmatch(r"OK (?:MODE|FADER|PRIORITY) [0-9]{1,5} (?:HTP|LTP|SUPER|SWAP|[0-9]{1,5})",msg):
                _, verb, seq, value = msg.split()
                for strip in self.playbacks:
                    if strip.sequence.get() != seq:
                        continue
                    if verb == "MODE":
                        strip.highlight(value)
                    elif verb == "FADER":
                        strip.fader.press.readback(value)
                    elif self.root.focus_get() != strip.priority:
                        strip.priority.delete(0, "end")
                        strip.priority.insert(0, value)
        running = self.proc.poll() is None
        self.direct_load.tick()
        self._after_gap(running)
        if getattr(self, "opening", None) is not None:
            self.opening.tick()
        if self.shared and not running and not self.closing and self._connection_lost():
            return
        if not self.closing:
            self.override_status.tick(running)
            self.usb_watch.tick(running)
            self.live_save.tick(running)
            self.readout.tick(running)
            if getattr(self, "surface", None) is not None:
                self.surface.tick(running)
        if self.mtc_state != "OFF" and not self.closing:
            now = time.monotonic()
            if not running or now - self.mtc_seen > 3:
                self.mtc_indicator("UNKNOWN")
            if running and now >= self.mtc_poll:
                self.check_mtc()
        if self.tempo_state!="OFF" and not self.closing:
            if not running:
                self.tempo_indicator("UNKNOWN")
            elif time.monotonic()>=self.tempo_poll:
                self.tempo_poll = time.monotonic()+.75
                self.dispatch(f"MCLOCK STATUS {time.monotonic_ns()}")
        if (running and self.line_state != "CLOSED" and self.line_time is None
                and not self.closing and time.monotonic() >= self.line_poll):
            self.line_request()
        if not running and self.dmx_wall is not None:
            self.dmx_wall.close()
        if not running and self.wing is not None:
            self.wing.close()
        if not running and self.line_state not in ("CLOSED", "UNKNOWN"):
            self.line_indicator("UNKNOWN")
        if running and self._reply_gap:
            self.state.configure(text="●  Retours incomplets", fg=EDIT)
        else:
            self.state.configure(text="●  Moteur actif" if running else "●  Liaison perdue",
                                 fg=LIVE if running else ERROR)
        try:
            universe = int(self.universe.get())
        except ValueError:
            universe = 0
        sample = self.monitor.sample(universe)
        if not 1 <= universe <= 32768:
            status, color = "Univers invalide", ERROR
        elif not sample:
            status, color = "En attente", DIM
        elif time.monotonic() - sample[0] > 1 or not running:
            status, color = "Capture périmée", ERROR
        else:
            status, color = f"{sample[1] / 1000:.2f} s", LIVE
        self.clock.configure(text=status, fg=color)
        if self.show is not None and 1<=universe<=32768:
            self.show.display(universe, sample[2] if color==LIVE else None)
        if self.scene is not None and not self.scene.closed:
            if self.scene_universe != universe:
                self.scene_patch = []
                self.scene_universe = universe
                self.scene_refresh = 0
            if running and 1<=universe<=32768 and time.monotonic()>=self.scene_refresh:
                self.scene_refresh = time.monotonic()+2
                self.poll_display(f"SCENE {universe}")
            self.scene.display(universe, sample[2] if color==LIVE else None, self.scene_patch)
        offset = self.page * 128
        data = sample[2][offset:offset+128] if color == LIVE else None
        if (data, offset) != self.displayed:
            self.grid.delete("all")
            self.displayed = data, offset
            w, h = self.grid.winfo_width() / 16, self.grid.winfo_height() / 8
            for i in range(128):
                x, y = (i % 16) * w, (i // 16) * h
                v = data[i] if data else 0
                fill = "#%02x%02x%02x" % (25 + v//6, 36 + v//3, 44 + v//5)
                self.grid.create_rectangle(x+1, y+1, x+w-1, y+h-1, fill=fill, outline="")
                self.grid.create_text(x+w/2, y+9, text=str(offset+i+1),
                                      font=(MONO[0], 9), fill=DIM if v < 120 else FG)
                self.grid.create_text(x+w/2, y+24, text=str(v) if data else "·",
                                      font=MONO, fill=FG if v else DIM)
        if not self.closing:
            self.refresh_timer = self.root.after(75, self.refresh)
            self.direct_load.ready()

    def note(self, text):
        # Tk replie chaque ligne à l'insertion. La vue ne reçoit qu'un extrait
        # des très gros lots, les commandes et réponses restent intégrales.
        if len(text) > 768:
            text = f"{text[:704]}…   [{len(text)} caractères]"
        if getattr(self, "surface", None) is not None:
            self.surface.log(text)
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", text.partition(" ")[0])
        if int(self.log.index("end-1c").split(".")[0]) > 300:
            self.log.delete("1.0", "2.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def execute(self):
        line = self.command.get()
        if self.execute_line(line) is not False:
            self.command.delete(0, "end")

    def execute_line(self, line):
        words = line.upper().split()
        if words[:1] == ["OVERRIDE"]:
            if len(words)>1 and words[1] in self.override_status.pending:
                self.note("ERR Numéro de repérage déjà en attente.")
                return False
            self.override_status.typed = True
            try:
                self.dispatch(line)
            finally:
                self.override_status.typed = False
        else:
            self.dispatch(line)

    def poll_display(self, query):
        """Strict allow-list for automatic readbacks, independent of operator actions."""
        if self.closing:
            return False
        if match := re.fullmatch(r"SURFACE ([1-9][0-9]{0,19}) ([1-9][0-9]{0,4}) (0|[1-9][0-9]{0,4}) "
                                r"([1-9][0-9]{0,4}) ([1-9][0-9]{0,4}) (0|[1-9][0-9]{0,4})(?: POOLS 48)?(?: RGBW| EMITTERS)?", query):
            tag, universe, *index = map(int, match.groups())
            if tag >= 2**64 or universe > 32768 or max(index) > 65535:
                return False
        elif match := re.fullmatch(r"GRIDVIEW 0 ([1-9][0-9]{0,9})", query):
            if int(match[1]) >= 2**31:
                return False
        elif match := re.fullmatch(r"MIXVIEW 0 DIM 0 ([1-9][0-9]{9})", query):
            if not 2**30 <= int(match[1]) < 2**31:
                return False
        elif match := re.fullmatch(r"INSPECT ([1-9][0-9]{0,4}) (?:DIM|PAN|TILT|R|G|B|ZOOM) ([1-9][0-9]{9})", query):
            if int(match[1]) > 65535 or not 2**30 <= int(match[2]) < 2**31:
                return False
        elif query.startswith("RENUMPLAN "):
            if __package__:
                from .surface_renumber import valid_query
            else:
                from surface_renumber import valid_query
            if not valid_query(query):
                return False
        elif query.startswith("ATVIEW "):
            if __package__:
                from .surface_filter import valid_query
            else:
                from surface_filter import valid_query
            if not valid_query(query):
                return False
        elif query.startswith(("AISEQ ", "AICUES ", "AIGROUPS ", "AIFIXTURE ")):
            if __package__:
                from .mcp_sequences import valid_query
            else:
                from mcp_sequences import valid_query
            # Only the local diagnostic asks for the patch identity. The
            # existing plain query and wire response stay unchanged for MCP.
            check = query.removesuffix(" LIBRARY") if query.startswith("AIFIXTURE ") else query
            if not valid_query(check):
                return False
        elif query.startswith(("POOLVIEW ", "POOLPLAN ")):
            if __package__:
                from .surface_preset_pools import valid_query
            else:
                from surface_preset_pools import valid_query
            if not valid_query(query):
                return False
        elif query.startswith(("PRESETPAGE ", "PRESETPLAN ")):
            if __package__:
                from .surface_preset_creator import valid_query
            else:
                from surface_preset_creator import valid_query
            if not valid_query(query):
                return False
        elif query.startswith("GROUPPAGE "):
            if __package__:
                from .surface_group_creator import valid_query
            else:
                from surface_group_creator import valid_query
            if not valid_query(query):
                return False
        elif query.startswith(("PATCHVIEW ", "SCENEGET ")):
            if __package__:
                from .surface_patch import valid_query
            else:
                from surface_patch import valid_query
            if not valid_query(query):
                return False
        elif query.startswith(("MAPVIEW ", "MCVIEW ", "BRIDGE ", "MIDI ", "MCLIVE ")):
            if __package__:
                from .surface_mapper import valid_query
            else:
                from surface_mapper import valid_query
            if not valid_query(query):
                return False
        elif query.startswith(("RECIPES ", "COOKCHECK ")):
            if __package__:
                from .surface_recipes import valid_query
            else:
                from surface_recipes import valid_query
            if not valid_query(query):
                return False
        elif query.startswith(("TCVIEW ", "TC LATENCY ")):
            if __package__:
                from .surface_timeline import valid_query
            else:
                from surface_timeline import valid_query
            if not valid_query(query):
                return False
        elif query.startswith("USBRDM "):
            if __package__:
                from .rdm import valid_read
            else:
                from rdm import valid_read
            if not valid_read(query):
                return False
        elif query.startswith("USBLINK "):
            if __package__:
                from .usb_link import valid_read
            else:
                from usb_link import valid_read
            if not valid_read(query):
                return False
        elif query.startswith("TRACKVIEW "):
            if __package__:
                from .surface_content import valid_query
            else:
                from surface_content import valid_query
            if not valid_query(query):
                return False
        elif match := re.fullmatch(r"TIMEVIEW ([1-9][0-9]{0,19}) ([1-9][0-9]{0,4})", query):
            if int(match[1]) >= 2**64 or int(match[2]) > 65535:
                return False
        elif query.startswith(("ENCVIEW ", "PTIMEVIEW ", "PPHASEVIEW ", "PSPEEDVIEW ", "PMEASUREVIEW ", "PSTEPVIEW ", "PCSTEPVIEW ")):
            if __package__:
                from .surface_encoder_feed import valid_query
            else:
                from surface_encoder_feed import valid_query
            if not valid_query(query, query.split(" ", 1)[0]):
                return False
        elif query.startswith("SURFLAYER "):
            if __package__:
                from .surface_layer_view import valid_query
            else:
                from surface_layer_view import valid_query
            if not valid_query(query):
                return False
        elif match := re.fullmatch(r"ACTIONVIEW 0 (0|[1-9][0-9]{0,4}) ([1-9][0-9]{0,19})", query):
            offset, tag = map(int, match.groups())
            if offset % 64 or offset > 65472 or tag >= 2**64:
                return False
        elif match := re.fullmatch(r"(?:SHEET|RATEVIEW) ([1-9][0-9]{0,4}) ([1-9][0-9]{0,19})", query):
            seq, tag = map(int, match.groups())
            if seq > 65535 or tag >= 2**64:
                return False
        elif query.startswith("ASSIGNLIST "):
            if not surface_assign_data.valid_query(query):
                return False
        elif match := re.fullmatch(r"PLAYBACKS ([1-9][0-9]{0,19}) WINGID ([1-9][0-9]{0,3})", query):
            if int(match[1]) >= 2**64 or int(match[2]) > 4369:
                return False
        elif match := re.fullmatch(r"(?:PLAYBACKS|PROGCLOCK) ([1-9][0-9]{0,19})", query):
            if int(match[1]) >= 2**64:
                return False
        elif match := re.fullmatch(r"SCENE ([1-9][0-9]{0,4})", query):
            if int(match[1]) > 32768:
                return False
        elif match := re.fullmatch(r"DESKVIEW ([1-9][0-9]{0,19}) (0|[1-9][0-9]{0,4}) (0|[1-9][0-9]{0,4})(?: TRANSPORT)?", query):
            if int(match[1]) >= 2**64 or max(int(match[2]), int(match[3])) > 65535:
                return False
        else:
            return False
        try:
            self.proc.stdin.write(signed_read(surface_cue_number.versioned(query)) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            return False
        return True

    def _blur_faders(self, event):
        if event.widget is self.root and not self.closing:
            self.master.press.invalidate()
            for strip in self.playbacks:
                strip.fader.press.invalidate()

    def interrupt_fader(self, sequence):
        """Oublier le geste concurrent. Ne pas déplacer le curseur local."""
        if sequence is None:
            sliders = (self.master,)
            name = "Grand master"
        else:
            sequence = sequence.lstrip("0")
            if not re.fullmatch(r"[1-9][0-9]{0,4}", sequence) or int(sequence) > 65535:
                return
            sliders = (s.fader for s in self.playbacks
                       if s.sequence.get().strip().lstrip("0") == sequence)
            name = f"Fader S{sequence}"
        for slider in sliders:
            press = slider.press
            if press.gesture or press.submit.press.gesture == "mouse":
                press.invalidate()
                self.note(f"{name} · geste interrompu. Vérifier le niveau avant de reprendre.")

    def dispatch(self, line):
        limit = 60100 if line.startswith(("PATCHCHECK ", "PATCHEDIT ", "GRIDEDIT ", "SCENEPART ")) else (
            60000 if line.startswith(("PATCHSET ", "MOVESET ", "PROFILESET ", "GRID MAP ")) else
            20000 if line.upper().startswith("MAPCHANGE ") else
            9600 if line.upper().startswith("MCLIVE ") else
            4300 if line.upper().startswith(("MAPSET ", "MAPEDIT ")) else
            4200 if line.upper().startswith(("BRIDGE ", "ACTIONCHECK ", "ACTIONDIFF ", "ACTIONEDIT ", "PATTERNEDIT ", "SURFEDIT ")) else 4096)
        if "\n" in line or "\r" in line or len(line.encode()) > limit:
            self.note(f"ERR Une ligne de {limit} octets maximum.")
            return
        line = line.strip()
        if not line or self.closing:
            return
        verb = line.split()[0].upper()
        if self.lost:
            if verb in ("DETACH", "QUIT"):
                self.close()
            elif verb == "RATTACHER":
                self.retry_local()
            else:
                self.note("ERR Liaison perdue. Commande ignorée.")
            return
        if (getattr(self, "mcp", None) is not None and verb in
                ("LOAD", "RESTORE", "RESUME", "RECOVER", "STANDBY", "FILEAPPLY", "QUIT")):
            self.revoke_mcp()
        if verb in ("USBLINK", "USB"):
            self.usb_watch.sent(line.upper().split())
        if verb == "OVERRIDE":
            self.override_status.sent(line.upper().split())
        if verb == "MTCOUT" and line.upper().split()[1:2] not in (["STATUS"], ["DIAG"]):
            # If the write succeeds but its response is lost, an operator can
            # still stop the output and see that confirmation is outstanding.
            self.mtc_indicator("UNKNOWN")
            self.mtc_poll = time.monotonic() + .75
        reading_ports = bool(port_overview.COMMANDS.fullmatch(line) or render_status.meter.COMMAND.fullmatch(line))
        if verb == "LTC" and not reading_ports:
            parts = line.split()
            if len(parts) >= 3 and parts[2].isascii() and parts[2].isdecimal() and len(parts[2]) <= 20:
                self.line_requests[str(int(parts[2]))] = parts[1].upper()
                while len(self.line_requests) > 32:
                    del self.line_requests[next(iter(self.line_requests))]
        if verb == "QUIT":
            self.close()
            return
        if verb == "DETACH" and self.shared:
            self.detach()
            return
        if verb in direct_load.PRIVATE:
            self.note("ERR Vérification interne. Utiliser le menu Sauvegardes.")
            return False
        if verb in direct_load.SOURCE:
            if line.upper() != verb:
                self.note(f"ERR Utiliser {verb} seul, sans argument.")
                return False
            self.direct_load.start(verb)
            return
        parts = line.upper().split()
        reading_remote = verb == "REMOTE" and parts[1:2] in (["LIST"], ["STATE"], ["FEEDBACK"], ["TEST"], ["EDIT"])
        if verb in ("REMOTE", "PAGE", "ASSIGN", "UNASSIGN", "WINGEDIT") and self.remotes is not None:
            self.remotes.changing(parts)
        reading_cluster = verb == "CLUSTER" and (
            parts[1:2] in (["STATUS"], ["FRAME"], ["RENEW"], ["RALLY"], ["RATEVIEW"])
            or len(parts) == 8 and parts[1] == "EXEC" and parts[4] in ("RATESEQ", "HOLDSEQ")
        )
        reading_latency = line.upper().split()[:2] == ["TC", "LATENCY"]
        reading_touch = verb == "EXEC" and len(parts) in (7, 8) and parts[2] == "MOVE"
        # Ne pas attendre le retour moteur pour arrêter un relâchement
        # concurrent déjà en file dans Tk. Le premier MOVE de prise, au
        # niveau exact de la cible, ne modifie pas encore le fader.
        if reading_touch and parts[3] != parts[5]:
            self.interrupt_fader(parts[4].partition(":")[0])
        change = parts[2:] if verb == "MIXEDIT" else parts
        if verb == "MIXEDIT" and len(change) == 5 and change[3] == "IFLEVEL":
            change = change[:3]
        if len(change) == 3 and change[0] == "FADER":
            self.interrupt_fader(change[1])
        elif len(change) == 2 and change[0] == "MASTER":
            self.interrupt_fader(None)
        if not reading_ports and not reading_touch and not reading_latency and not reading_remote and not reading_cluster and verb not in ("USBLINK","TIMEVIEW","TIMEEDIT","FASTVIEW","FASTEXEC","LOCALID","DESKVIEW","LIVESAVE","OVERRIDE","SOCKET","NET","MIDI","MAPSET","MAPDROP","MAPEDIT","MAPCHANGE","MAPVIEW","BRIDGE","WING","SHEET","LOADCUE","TRACKVIEW","HOLDVIEW","RATEVIEW","PATCHVIEW","PATCHCHECK","PATCHEDIT","PROGRAMMER","PRESETS","DETAILS","INSPECT","RECIPES","COOKCHECK","COOKPAGE","COOKPLAN","COOKMERGE","PARTS","PLAYTRACK","ROUTEMIX","ROUTES","ROUTEEDIT","ROUTEREARM","ROUTE","UNROUTE","REARM","MIXVIEW","PATTERNVIEW","PATTERNEDIT","PALETTEVIEW","PALCHANGE","PIXELS","PIXELPLAN","PIXELEDIT","PIXELSIGNAL","PIXELRESET","RECOVERY","ACTIONVIEW","ACTIONCHECK","ACTIONDIFF","ACTIONEDIT","CALIBPLAN","CALIBCOPY","MCPLAN","MCCHANGE","MCVIEW","MCLIVE","MCEDIT","MCSET","MCDROP","HISTORY","REFS","REFEDIT","LTC","COLLAB","TCVIEW","TCEDIT","MCLOCK","MTCOUT","REFPLAN","GRIDVIEW","SCENEGET","SCENEPART"):
            self.note("> " + line)
        try:
            # Only recognized readbacks opt in. This never changes journal entries or edits.
            self.proc.stdin.write(signed_read(surface_cue_number.versioned(line)) + "\n")
            self.proc.stdin.flush()
            if line.upper() == "SAVE" and (index := getattr(self, "recent_saves", None)):
                index.sent(self)
        except (OSError, ValueError):
            self.note("ERR Moteur indisponible")
            return False
        finally:
            # Write the operator's cut before closing worker sockets. No further
            # MCP call can reach the engine between write and revocation on Tk.
            if getattr(self, "mcp", None) is not None:
                op = 2 if verb in ("USBLINK", "USBRDM") else 1
                if (verb == "RELEASE" or parts == ["STOP", "ALL"] or
                        (verb in ("USB", "USBLINK", "USBRDM", "NET", "BRIDGE", "OUTPUT")
                         and len(parts)>op and parts[op] in ("ARM", "OFF", "DARK", "CLOSE", "OPEN", "LAB", "START", "WIDGET"))):
                    self.revoke_mcp()

    def synchronize(self, message):
        try:
            states = playback_status(message)
        except ValueError as exc:
            self.initial_sync = True
            self.note(f"ERR {exc} Relire le statut avant de commander une piste.")
            return
        page = re.search(r"page=(\d+)", message)
        if page:
            auto = " · AUTO" if "autosave=on" in message else ""
            mode="AVEUGLE" if "blind=true" in message else "LOCAL"
            self.runtime.configure(text=f"{mode} · P{page.group(1)}{auto}")
        master = re.search(r"master=(\d+)", message)
        if master:
            self.master.press.readback(master.group(1))
        selection = re.search(r"sélection=\[([\d, ]*)\]", message)
        if selection:
            self.ids.delete(0, "end")
            self.ids.insert(0, selection.group(1).replace(",", "") or "1")
        initial = self.initial_sync
        reread = initial or getattr(self,"renumber_sync",False)
        self.renumber_sync = False
        if self.initial_sync:
            order = sorted(states, key=lambda n: (not states[n][0], int(n)))
            order.extend(n for n in ("1", "2") if n not in states)
            for strip, seq in zip(self.playbacks, order):
                strip.sequence.delete(0, "end")
                strip.sequence.insert(0, seq)
            self.initial_sync = False
        for strip in self.playbacks:
            row = states.get(strip.sequence.get())
            if row is None:
                if reread:
                    strip.sync("1", "100", "65535", "")
                continue
            live, priority, fader, mode, first = row
            strip.sync(live or (first if reread else ""), priority, fader, mode)

    def start(self, engine, directory, *, shared=False, nodes=None, handoff=None):
        self.nodes = nodes
        options = nodes.options if nodes else ()
        self.shared = shared
        if shared:
            if os.name == "nt":
                if __package__:
                    from .supervisor_windows import Connection
                else:
                    from supervisor_windows import Connection
            elif __package__:
                from .supervisor import Connection
            else:
                from supervisor import Connection
            self.transport = Connection
            self.engine = engine
            if handoff is None:
                self.proc = Connection(engine, directory, options) if options else Connection(engine, directory)
            else:
                self.proc, self.monitor = handoff.connection, handoff.monitor
                self.birth = handoff.birth
            self.note(f"Moteur local  /  PID {self.proc.pid}")
            self.local_button = button(self.top, "Détacher", self.detach)
            if handoff is None:
                self.dispatch("LOCALID")
            else:
                self.live_save.interrupted()
                self.note("Pupitre rattaché. Vérifier les niveaux, les sorties et le dernier reçu de sauvegarde.")
            self.initial_sync = True
            self.dispatch("STATUS")
            self.line_request()
            self.check_mtc()
            self.root.update_idletasks()
            self.root.minsize(max(990, self.root.winfo_reqwidth()), max(636, self.root.winfo_reqheight()))
        else:
            self.proc = subprocess.Popen([str(engine), '--exit-on-eof', *options], cwd=directory, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, text=True, encoding="utf-8",
                                         errors="replace", bufsize=1)
        if handoff is None:
            threading.Thread(target=self.monitor.read, args=(self.proc.stdout,), daemon=True).start()
        desk_chrome.bind_close(self.root, self.close)
        self.refresh()

    def _connection_lost(self):
        if not self.lost:
            self.lost = True
            if getattr(self, "surface", None) is not None:
                self.surface.hide()
            if getattr(self, "port_overview", None) is not None:
                self.port_overview.invalidate("Moteur déconnecté")
            if getattr(self, "render_status", None) is not None:
                self.render_status.invalidate("Moteur déconnecté")
            if getattr(self, "net_dmx", None) is not None:
                self.net_dmx.connected()
            if getattr(self, "usb_link", None) is not None:
                self.usb_link.invalidate("Moteur déconnecté · état USB inconnu")
            if self.wing is not None:
                self.wing.clear()
            if self.layouts is not None and self.layouts.live:
                self.layouts.edit_mode("Liaison perdue. Revoir le plan avant la prochaine conduite.")
            self.master.press.invalidate()
            for strip in self.playbacks:
                strip.fader.press.invalidate()
            if self.remotes is not None:
                self.remotes.disconnected()
            self.live_save.interrupted()
            self.proc.detach()
            self.note("ERR Liaison perdue. Vérifier le dernier geste avant de le répéter.")
            # A press begun on Détacher must not end on a different action.
            self.local_button.press.cancel(None)
            self.local_button.configure(text="Rattacher", bg=EDIT, fg=BG, highlightbackground=EDIT)
            self.local_button.invoke = self.retry_local
        if self.retry is None:
            return False
        result = self.retry.take()
        if result is None:
            return False
        self.retry = None
        self.local_button.configure(text="Rattacher")
        if isinstance(result, str):
            self.note(f"ERR Rattachement refusé · {result}")
            return False
        if result.connection.poll() is not None:
            result.connection.detach()
            self.note("ERR Nouvelle liaison interrompue. Vérifier le moteur.")
            return False
        # All callbacks, unsent edits and old monitor messages belong to this
        # interpreter. A fresh desk will only inherit the verified channel.
        self.closing = True
        self.handoff = result
        for view in (self.cluster, self.layouts, self.team_host, self.wing, self.dmx_wall):
            if view is not None:
                view.close()
        for token in self.root.tk.call("after", "info"):
            self.root.tk.call("after", "cancel", token)
        self.root.destroy()
        return True

    def retry_local(self):
        if not self.lost or self.closing or self.retry is not None or self.confirming:
            return
        if self.birth is None:
            self.note("ERR Identité du moteur inconnue. Rouvrir le dossier pour vérifier la session.")
            return
        self.confirming = True
        try:
            if not messagebox.askyesno(
                    "Rattacher le pupitre",
                    f"Retrouver le moteur {self.proc.pid} et relire ses niveaux ?\n\n"
                    "Les fenêtres et saisies en attente seront fermées. Aucune commande ne sera "
                    "rejouée. Les sorties devront être vérifiées avant réarmement.", parent=self.root):
                return
            if not self.closing:
                self.retry = reattach.Attempt(self.transport, self.engine, self.directory,
                                              self.proc, self.birth, Monitor())
                self.local_button.configure(text="Reprise…")
        except (OSError, RuntimeError, ValueError) as exc:
            self.note(f"ERR Rattachement impossible · {exc}")
        finally:
            self.confirming = False

    def detach(self):
        if getattr(self, "mcp", None) is not None:
            self.revoke_mcp()
        self.direct_load.withdraw()
        if getattr(self, "surface", None):
            self.surface.blur_all()
        question = "Laisser le moteur actif ? Rouvrir le même dossier pour reprendre la conduite."
        if self.direct_load.pending:
            question = ("Chargement demandé sans retour du moteur. Vérifier le spectacle "
                        "au rattachement.\n\n" + question)
        if self.shared and not self.closing and self.proc.poll() is None and messagebox.askyesno(
                "Détacher le pupitre", question, default="no"):
            if self.cluster is not None:
                self.cluster.close()
            if self.layouts is not None:
                self.layouts.close()
            if self.remotes is not None:
                self.remotes.close()
            if self.team_host is not None:
                self.team_host.close()
            if self.wing is not None:
                self.wing.close()
            if self.dmx_wall is not None:
                self.dmx_wall.close()
            self.closing = True
            self.proc.detach()
            self.root.destroy()

    def close(self):
        if getattr(self, "mcp", None) is not None:
            self.revoke_mcp()
        load = getattr(self, "direct_load", None)
        if load is not None:
            load.withdraw()
        if getattr(self, "surface", None):
            self.surface.blur_all()
        if self.closing:
            return
        if self.retry is not None:
            self.retry.cancel()
            self.retry = None
        if self.proc.poll() is None:
            question = "Arrêter le moteur ? Les modifications non sauvegardées seront perdues."
            if load is not None and load.pending:
                question = ("Chargement demandé sans retour du moteur. Vérifier le spectacle "
                            "avant d’arrêter.\n\n" + question)
            if self.live_save.uncertain:
                question = ("Enregistrement en conduite sans reçu confirmé. L’arrêt peut interrompre "
                            "l’écriture. Pour vérifier, choisir Non puis Sauvegardes.\n\n" + question)
            if not messagebox.askyesno("Arrêter GrandFA", question, default="no"):
                return
            if self.cluster is not None:
                self.cluster.close()
            if self.layouts is not None:
                self.layouts.close()
            if self.remotes is not None:
                self.remotes.close()
            if self.team_host is not None:
                self.team_host.close()
            if self.wing is not None:
                self.wing.close()
            try:
                self.proc.stdin.write("QUIT\n")
                self.proc.stdin.close()
            except (OSError, ValueError):
                if self.proc.poll() is None:
                    self.note("ERR Arrêt impossible via le canal de commande")
                    return
        if self.team_host is not None:
            self.team_host.close()
        if self.wing is not None:
            self.wing.close()
        if self.dmx_wall is not None:
            self.dmx_wall.close()
        self.closing = True
        self.await_exit()

    def await_exit(self):
        if self.proc.poll() is None:
            self.state.configure(text="Arrêt demandé", fg=EDIT)
            self.root.after(100, self.await_exit)
        else:
            self.root.destroy()


def _window_icon(root):
    # Le paquet Mac utilise déjà son icône native dans le Dock.
    if root.tk.call("tk", "windowingsystem") == "aqua":
        return
    try:
        art = tk.PhotoImage(master=root, file=str(Path(__file__).with_name("grandfa-icon.png")))
        root.iconphoto(True, *(art.subsample(n) for n in (5, 10, 20, 40, 79)))
    except (tk.TclError, OSError):
        # Un dossier de sources sans illustrations doit toujours démarrer.
        pass


def main(*, nodes=None):
    binary = "lanterne.exe" if os.name == "nt" else "lanterne"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path)
    parser.add_argument("--engine", type=Path,
                        default=Path(__file__).resolve().parents[1] / "target" / "release" / binary)
    parser.add_argument("--docs", type=Path, default=Path(__file__).resolve().parents[1] / "docs")
    args = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    _window_icon(root)
    appearance.install(root)
    work = args.directory
    opening = None
    while work is None:
        if __package__:
            from . import startup
        else:
            import startup
        mode, work = startup.select(root, args.docs, args.engine)
        if mode == "guest":
            if __package__:
                from .invite import TeamGuest, connect
            else:
                from invite import TeamGuest, connect
            TeamGuest(root, connect)
            root.deiconify()
            root.mainloop()
            return
        if mode == "rehearsal":
            if __package__:
                from . import rehearsal
            else:
                import rehearsal
            try:
                rehearsal.show(root, args.engine)
            except (ImportError, OSError, KeyError):
                messagebox.showerror("GrandFA", "Répétition indisponible. Vérifie le dossier du logiciel.", parent=root)
            continue
        if mode == "sync":
            if __package__:
                from . import syncbench
            else:
                import syncbench
            syncbench.show(root, args.engine)
            continue
        if mode == "diagnostic":
            import runpy
            check = Path(__file__).resolve().parents[1] / "tools" / "check_desktop.py"
            try:
                runpy.run_path(str(check))["packaged_main"](args.engine, ["--window"], parent=root)
            except (ImportError, OSError, KeyError) as exc:
                messagebox.showerror("GrandFA", f"Diagnostic indisponible\n{exc}", parent=root)
            continue
        if mode == "load" and work is not None:
            try:
                opening, work = work, work.verify()
            except (ValueError, RuntimeError, OSError) as exc:
                messagebox.showerror("Backup", str(exc), parent=root)
                work, opening = None, None
                continue
            mode = "show"
        if mode != "show" or work is None:
            root.destroy()
            return
    try:
        directory = Path(work).resolve(strict=True)
        engine = args.engine.resolve(strict=True)
    except OSError as exc:
        messagebox.showerror("GrandFA", f"Démarrage impossible\n{exc}")
        root.destroy()
        return
    run_desks(root, engine, directory, nodes, docs=args.docs, **({"opening": opening} if opening else {}))


def run_desks(root, engine, directory, nodes=None, *, opening=None, docs=None):
    handoff = None
    recent_saves = getattr(root, "_grandfa_saves", None)
    while True:
        try:
            desk = Desk(root, directory)
            if docs is not None:
                desk.docs = Path(docs)
            desk.start(engine, directory, shared=os.name in ("posix", "nt"),
                       **({"nodes": nodes} if nodes else {}),
                       **({"handoff": handoff} if handoff else {}))
        except (OSError, tk.TclError) as exc:
            if handoff is not None:
                handoff.connection.detach()
            messagebox.showerror("GrandFA", f"Démarrage impossible\n{exc}")
            root.destroy()
            desk = handoff = None
        else:
            if recent_saves is not None:
                recent_saves.cancel()
                desk.recent_saves = recent_saves
            desk.switch_surface()
            if opening is not None and getattr(getattr(desk, "proc", None), "resumed", None) is True:
                # Ne jamais substituer un fichier au travail du moteur déjà actif.
                desk.note("Session retrouvée. Le spectacle en cours est conservé. Vérifie les niveaux et les sorties.")
                opening = None
            if opening is not None:
                if __package__:
                    from .show_launch import LoadAtStart
                else:
                    from show_launch import LoadAtStart
                desk.opening = LoadAtStart(desk, opening)
                opening = None
                desk.opening.start()
            root.deiconify()
            root.mainloop()
            handoff = desk.handoff
        # Le lecteur du moteur peut déjà tourner. Libérer les cycles de
        # widgets, variables et polices sur le fil Tk, hors de l’exception
        # éventuelle et avant toute création du prochain interpréteur.
        del desk, root
        gc.collect()
        if handoff is None:
            return
        root = tk.Tk()
        root.withdraw()
        _window_icon(root)


if __name__ == "__main__":
    main()
