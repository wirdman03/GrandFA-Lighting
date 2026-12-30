"""Espaces de travail locaux. Seules les fenêtres du pupitre sont concernées."""
from functools import lru_cache
import json
from math import isclose, isfinite
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox, ttk
from typing import NamedTuple
import unicodedata
from weakref import WeakKeyDictionary

if __package__:
    from .local_files import LocalSetting, writer
    from .gridview import BG, PANEL, FIELD, DIM, LIVE, INK, watch_write
else:
    from local_files import LocalSetting, writer
    from gridview import BG, PANEL, FIELD, DIM, LIVE, INK, watch_write

VIEWS = {
    "desk": "Pupitre",
    "cues": "Feuille de séquence",
    "wing": "Exécuteurs",
    "scene": "Scène 3D",
    "show": "Scène et timecode",
    "pattern": "Édition de cycle",
    "explorer": "OSCQuery",
    "patchbay": "Plan de patch",
    "gridview": "Grille de sélection",
    "remotes": "Télécommandes",
    "preset_batch": "Lots de presets",
    "latency": "Compensation du timecode",
    "tempo": "Tempo MIDI partagé",
    "timeline": "Frise de timecode",
    "collaboration": "Travail partagé",
    "line_time": "Entrée LTC",
    "preset_refs": "Usages des presets",
    "history": "Historique et points de retour",
    "mapper_midi": "Cues MIDI",
    "action_editor": "Atelier de macros",
    "osc_ports": "Ports OSC et timecode",
    "layouts": "Plans tactiles",
    "net_dmx": "Réseau DMX",
    "midi_ports": "Ports MIDI",
    "mapper_link": "Liaison MadMapper",
    "mix": "Priorités et masters",
    "routes": "Routage des entrées",
    "parts": "Parties de cue",
    "cluster": "Répétition à trois nœuds",
    "recipes": "Recettes",
    "calibration": "Calibration et cellules",
    "programmer": "Programmeur et presets",
    "tracking": "Suivi des cues",
    "motion": "Trajectoires Pan / Tilt",
    "mtc_send": "Position vidéo · MTC",
    "palettes": "Palettes de presets",
    "pixel_routes": "Entrées de pixels",
    "dmx_wall": "Mur DMX",
}
MAX_BYTES = 128 * 1024
MAX_SPACES = 32
SCREEN_INTERVAL = 300  # ms sur la seule boucle Tk
# Ces fenêtres peuvent être secourues sans entrer dans les espaces enregistrés.
TRANSIENT_VIEWS = ("recovery_view", "overrides", "gdtf_view", "team_host", "mapper_rehearsal")
LOCK_FILE = "lanterne-workspaces.lock"
FILTERS = ("Toutes", "Ouvertes", "Cochées", "Espace choisi")
ALIASES = {
    "dmx_wall": "canaux univers valeurs écart témoin",
    "cues": "cues", "wing": "faders curseurs", "scene": "plateau",
    "show": "frise scène", "pattern": "cycles effets", "explorer": "recherche osc",
    "patchbay": "adressage projecteurs", "remotes": "midi osc",
    "latency": "latence", "tempo": "horloge", "line_time": "audio timecode",
    "mapper_midi": "madmapper", "osc_ports": "art timecode",
    "layouts": "tactile boutons", "net_dmx": "art net artnet sacn multicast",
    "midi_ports": "instruments", "mapper_link": "osc", "tracking": "séquence",
    "motion": "mouvement cycles", "mtc_send": "madmapper midi timecode",
}


def searchable(text):
    """Tolérer accents, ligatures, ponctuation et ordre des mots."""
    folded = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe").replace("æ", "ae"))
    return "".join(c if c.isalnum() else " " for c in folded if not unicodedata.combining(c))


INDEX = {key: searchable(" ".join((title, key, ALIASES.get(key, "")))) for key, title in VIEWS.items()}


class Rect(NamedTuple):
    x: int
    y: int
    w: int
    h: int

    def overlap(self, other):
        w = min(self.x + self.w, other.x + other.w) - max(self.x, other.x)
        h = min(self.y + self.h, other.y + other.h) - max(self.y, other.y)
        return max(0, w) * max(0, h)

    def visible(self, areas):
        """Surface utile couverte au moins une fois, y compris à cheval sur deux écrans."""
        cuts = [(max(self.x, a.x), min(self.x+self.w, a.x+a.w),
                 max(self.y, a.y), min(self.y+self.h, a.y+a.h))
                for a in areas if self.overlap(a)]
        xs = sorted({x for left, right, _, _ in cuts for x in (left, right)})
        total = 0
        for left, right in zip(xs, xs[1:]):
            end = self.y
            for top, bottom in sorted((y, b) for x, r, y, b in cuts if x <= left and right <= r):
                total += (right-left) * max(0, bottom-max(end, top))
                end = max(end, bottom)
        return total

    def reachable(self, areas):
        """Laisser une prise suffisante en haut de la fenêtre."""
        return any(min(self.x + self.w, a.x + a.w) - max(self.x, a.x) >= min(96, self.w, a.w)
                   and a.y - 32 <= self.y <= a.y + a.h - min(24, self.h, a.h) for a in areas)

    def fit(self, area, minimum=(1, 1)):
        """Préserver les minima Tk et l'accès au titre même sur un petit écran."""
        w = max(minimum[0], min(area.w, self.w))
        h = max(minimum[1], min(area.h, self.h))
        return Rect(max(area.x, min(self.x, area.x + area.w - w)),
                    max(area.y, min(self.y, area.y + area.h - h)), w, h)

    def geometry(self):
        # Un signe moins seul indiquerait une distance au bord droit ou inférieur.
        return f"{self.w}x{self.h}+{self.x}+{self.y}"


@lru_cache(maxsize=1)
def _core_graphics():
    import ctypes as c

    class CGRect(c.Structure):
        _fields_ = [(field, c.c_double) for field in Rect._fields]

    cg = c.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    number = c.c_uint32
    cg.CGGetActiveDisplayList.argtypes = [number, c.POINTER(number), c.POINTER(number)]
    cg.CGDisplayBounds.argtypes = [number]
    cg.CGDisplayBounds.restype = CGRect
    return cg


def _mac_displays():
    """CoreGraphics, en points du bureau global, écran principal en premier."""
    import ctypes as c
    cg = _core_graphics()
    ids, count = (c.c_uint32 * 32)(), c.c_uint32()
    if cg.CGGetActiveDisplayList(len(ids), ids, c.byref(count)):
        return []
    result = []
    for display in ids[:count.value]:
        frame = cg.CGDisplayBounds(display)
        result.append(Rect(*(round(getattr(frame, field)) for field in Rect._fields)))
    return result


def screens(root, *, observing=False):
    """Redécouvrir à chaque placement. Tk fournit le repli sur un bureau logique."""
    frames = []
    try:
        backend = root.tk.call("tk", "windowingsystem")
        if sys.platform == "darwin" and backend == "aqua":
            frames = _mac_displays()
        else:
            if __package__:
                from .workspace_displays import displays
            else:
                from workspace_displays import displays
            frames = [Rect(*r) for r in displays(root, backend)]
    except (ImportError, OSError, AttributeError, ValueError, OverflowError, tk.TclError):
        pass
    if not frames or any(r.w <= 0 or r.h <= 0 for r in frames):
        if observing:
            return ()  # Une lecture impossible ne confirme aucun retrait.
        frames = [Rect(0, 0, root.winfo_screenwidth(), root.winfo_screenheight())]
    if observing and any(r.w < 96 or r.h < 120 for r in frames):
        return ()
    # Garder une marge pour les menus, le titre et le bas du bureau.
    return tuple(Rect(r.x, r.y + 32, r.w, r.h - 72) if r.h > 100 else r
                 for r in dict.fromkeys(frames))


def scale_factor(root):
    """Un signal de changement de métriques Tk, jamais un multiplicateur de coordonnées."""
    try:
        scale = float(root.tk.call("tk", "scaling"))
        return scale if isfinite(scale) and scale > 0 else None
    except (tk.TclError, TypeError, ValueError, OverflowError):
        return None


def maximized(win, state):
    if state == "zoomed" or win.attributes("-fullscreen"):
        return True
    if win.tk.call("tk", "windowingsystem") == "x11":
        try:
            return win.tk.getboolean(win.attributes("-zoomed"))
        except tk.TclError:
            pass
    return False


def minimum_size(win, key):
    w, h = win.minsize()
    if key == "wing":
        # La taille utile des faders dépend du thème et du mode des rails.
        return max(w, win.winfo_reqwidth()), max(h, win.winfo_reqheight())
    if key == "explorer":
        return max(w, 500), max(h, 260)
    return w, h


def destination(rect, areas, minimum, primary=False):
    """Garder l’écran le plus proche qui accepte toutes les commandes."""
    possible = [a for a in areas if a.w >= minimum[0] and a.h >= minimum[1]] or areas
    return possible[0] if primary else max(possible, key=rect.overlap)


def bounds(win):
    # Un Toplevel tout juste créé peut encore faire 1 × 1 avant son premier tracé.
    w, h = win.winfo_width(), win.winfo_height()
    if w <= 1 or h <= 1:
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    return Rect(win.winfo_x(), win.winfo_y(), w, h)


def name_for(text):
    name = unicodedata.normalize("NFC", text.strip())
    if not 1 <= len(name) <= 36 or not name.isprintable():
        raise ValueError("Choisir un nom de 1 à 36 caractères sur une ligne.")
    return name


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Clé en double.")
    return result


def _decode(raw):
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if (not isinstance(data, dict) or set(data) != {"version", "touch", "spaces"}
            or type(data["version"]) is not int or data["version"] != 1
            or type(data["touch"]) is not bool or not isinstance(data["spaces"], dict)):
        raise ValueError("Format d’espaces inconnu.")
    if len(data["spaces"]) > MAX_SPACES:
        raise ValueError(f"Limite de {MAX_SPACES} espaces atteinte.")
    names = set()
    for name, views in data["spaces"].items():
        if (name != name_for(name) or name.casefold() in names
                or not isinstance(views, dict) or "desk" not in views
                or not views.keys() <= VIEWS.keys()):
            raise ValueError("Nom ambigu ou vue inconnue.")
        names.add(name.casefold())
        for coords in views.values():
            if (not isinstance(coords, list) or len(coords) != 4
                    or not all(type(n) is int and abs(n) <= 262144 for n in coords)
                    or not all(1 <= n <= 32768 for n in coords[2:])):
                raise ValueError("Dimensions de fenêtre invalides.")
    return data


def _writer(folder):
    return writer(Path(folder)/LOCK_FILE)


class Store:
    def __init__(self, directory):
        self.path = Path(directory) / "lanterne-workspaces.json"
        self._setting = LocalSetting(self.path, MAX_BYTES)
        self.reload()

    def reload(self):
        self.error = ""
        self.original = None
        self.spaces, self.touch = {}, False
        try:
            self.original = self._setting.read()
            if self.original is not None:
                data = _decode(self.original)
                self.spaces, self.touch = data["spaces"], data["touch"]
        except (ValueError, OSError, RecursionError):
            self.error = "Espaces illisibles. Écriture désactivée. Vérifier le fichier puis le relire."

    def save(self, spaces, touch):
        if self.error:
            raise ValueError(self.error)
        raw = json.dumps({"version": 1, "touch": touch, "spaces": spaces},
                         ensure_ascii=False, indent=2).encode("utf-8")
        data = _decode(raw)
        self._setting.publish(raw, self.original)
        self.original, self.spaces, self.touch = raw, data["spaces"], data["touch"]


def _surfaces(work):
    """Les vues ouvertes du pupitre, sans entrée dans les espaces enregistrés."""
    surface = getattr(getattr(work, "desk", None), "surface", None)
    displays = getattr(surface, "displays", None)
    return tuple(v for v in displays.all() if v.active) if displays else ()


class Workspaces:
    _scale = None

    def __init__(self, desk):
        self.desk, self.root = desk, desk.root
        self.store = Store(desk.directory)
        self.panel = None
        self._wing_defaults = None
        self._areas = self._pending = ()
        self._deferred = WeakKeyDictionary()
        self._timer = None
        self.aqua = self.root.tk.call("tk", "windowingsystem") == "aqua"

    def menu(self, bar):
        menu = tk.Menu(bar, tearoff=False)
        bar.add_cascade(label="Espaces", menu=menu)
        menu.add_command(label="Organiser les fenêtres…   " + self.key(0), command=self.organize)
        self.quick = tk.Menu(menu, tearoff=False)
        menu.add_cascade(label="Rappeler", menu=self.quick)
        menu.add_command(label="Rassembler sur l’écran principal", command=self.rescue)
        self._names()
        mod = "Command" if self.aqua else "Control"
        for n, view in enumerate((None, *VIEWS)):
            if n > 9:
                break
            self.root.bind_all(f"<{mod}-KeyPress-{n}>",
                               lambda e, v=view: self.shortcut(e, v), add="+")
        # Une vue ouverte par le menu Vues doit aussi retrouver les réglages tactiles.
        self.root.bind_class("Toplevel", "<Map>", self._mapped, add="+")
        # Observer à partir de la première apparition du pupitre.
        self.root.bind("<Map>", self._start_watch, add="+")
        self.root.bind("<Destroy>", self._stop_watch, add="+")
        if self.root.winfo_ismapped():
            self._start_watch()

    def _start_watch(self, event=None):
        if (event is None or event.widget is self.root) and self._timer is None:
            self._watch()

    def _stop_watch(self, event):
        if event.widget is self.root and self._timer is not None:
            self.root.after_cancel(self._timer)
            self._timer = None

    def _watch(self):
        self._timer = None
        if self.desk.closing:
            return
        try:
            self.observe()
        except tk.TclError:
            # Une vue a pu être fermée dans un dialogue Tk imbriqué.
            self._pending = ()
        if not self.desk.closing:
            self._timer = self.root.after(SCREEN_INTERVAL, self._watch)

    def _interrupt_window(self, key, win):
        if key in ("desk", "surface"):
            # Cibler la fenêtre effective, sans confondre les réouvertures.
            for view in _surfaces(self):
                if view.root is win:
                    view.section.cancel(True)
                    view.blur()
                    view.play.invalidate_pads()
                    if view.modal == "assign":
                        view.play.editor.change()
        if key != "surface":
            self._interrupt(key)

    def _interrupt(self, key):
        reason = "Affichage modifié. Relâcher les commandes avant de reprendre."
        if key == "wing":
            self.desk.wing.interrupt(reason)
        elif key == "layouts":
            self.desk.layouts.edit_mode(reason)
        elif key == "history":
            # Un rappel de disposition n'envoie ni confirmation ni abandon.
            cancel = getattr(getattr(self.desk, key, None), "cancel", None)
            if cancel:
                cancel()
        elif key == "remotes":
            self.desk.remotes.disarm()
        elif key == "mix":
            mix = self.desk.mix
            for control in (mix.level, mix.master, mix.fader):
                control.cancel()
        elif key == "points":
            self.desk.motion.points_editor.abort_drag()
        elif key == "timeline" and getattr(self.desk.timeline, "drag", None):
            # Une prévisualisation peut coexister avec un déplacement de
            # la caméra. cancel() la jetterait aussi.
            timeline = self.desk.timeline
            timeline.drag = None
            if timeline.trial:
                timeline.trial = ()
                timeline.say("Déplacement interrompu. La sélection est conservée.")
                timeline.draw()
        elif key == "calibration" and getattr(self.desk.calibration, "drag", None):
            self.desk.calibration.revert_drag()
        elif key == "gridview" and getattr(self.desk.gridview, "drag", None):
            # cancel() écarterait tout le tracé local de la grille.
            self.desk.gridview.drag = None
            self.desk.gridview.canvas.delete("ghost")
        elif key == "scene" and getattr(self.desk.scene, "drag", None):
            self.desk.scene.drag = None
        elif key == "desk":
            # Seules les commandes du pupitre principal sont concernées.
            widgets = [self.root]
            while widgets:
                widget = widgets.pop()
                press = getattr(widget, "press", None)
                if getattr(press, "gesture", None):
                    press.cancel(None)
                widgets.extend(w for w in widget.winfo_children() if not isinstance(w, tk.Toplevel))

    def _opened(self):
        """Inclure les outils enfants du pupitre sans les inscrire dans les espaces."""
        opened = [(k, win) for k in (*VIEWS, *TRANSIENT_VIEWS) if (win := self._window(k))]
        if self.panel:
            opened.append(("organizer", self.panel.win))
        opened.extend(("surface", v.root) for v in _surfaces(self)
                      if v.root is not self.root and v.root.winfo_exists())
        seen = {win for _, win in opened}
        # Les Toplevel de travail sont enfants d’une vue enregistrée. Ne pas
        # suivre les boîtes natives, menus ou dialogues modaux du système.
        for key, win in opened:
            if key in ("desk", "surface"):
                continue
            points = getattr(self.desk.motion, "points_editor", None) if key == "motion" else None
            for child in tuple(win.children.values()):
                if (type(child) is tk.Toplevel and child not in seen
                        and child.winfo_exists() and not child.overrideredirect()):
                    seen.add(child)
                    opened.append(("points" if points and child is points.win else "child", child))
        return opened

    def observe(self):
        """Suspendre dès la perte de repère et confirmer avant tout placement."""
        areas = screens(self.root, observing=True)
        scale = scale_factor(self.root)
        scaled = (scale is not None and self._scale is not None
                  and not isclose(scale, self._scale, rel_tol=.001))
        if scaled or self._scale is None:
            self._scale = scale
        if not areas:
            self._pending = ()
            self._positions = None
            if scaled:
                for key, win in self._opened():
                    if key != "history":
                        self._interrupt_window(key, win)
            return
        removed = tuple(area for area in self._areas if area not in areas)
        confirmed = not removed or self._pending == areas and not scaled
        self._pending = areas if removed else ()
        if not confirmed:
            self._positions = WeakKeyDictionary()
        if not removed:
            self._positions = None
            self._areas = areas
            if not self._deferred and not scaled:
                return
        opened = self._opened()
        if self._deferred:
            current = {win for _, win in opened}
            for win in tuple(self._deferred):
                if win not in current:
                    del self._deferred[win]
        moved, skipped, small = 0, False, False
        for key, win in opened:
            if not removed and not scaled and win not in self._deferred:
                continue
            previous = self._deferred.get(win, self._areas)
            state = win.state()
            # Les coordonnées des vues masquées ne sont pas fiables. La perte
            # de support suffit à interrompre un geste, même avec titre visible.
            hidden = state in ("withdrawn", "iconic")
            rect = None if hidden else bounds(win)
            affected = scaled or any(hidden or rect.overlap(area) for area in removed)
            interrupted = affected and (key != "history" or rect is not None and not rect.reachable(areas))
            if interrupted:
                self._interrupt_window(key, win)
            if not removed and win not in self._deferred:
                continue
            if hidden or maximized(win, state):
                if confirmed and (affected or win in self._deferred):
                    self._deferred[win] = previous
                    skipped |= bool(removed and rect and not rect.reachable(areas))
                continue
            if not confirmed:
                self._positions[win] = rect
                continue
            deferred = self._deferred.pop(win, None)
            if not rect.reachable(previous):
                continue
            title_lost = not rect.reachable(areas)
            if not title_lost:
                # Respecter un déplacement effectué entre les deux relevés
                # et une disposition volontaire à cheval sur plusieurs écrans.
                unchanged = self._positions and self._positions.get(win) == rect
                if not (deferred or unchanged) or rect.visible(areas) >= rect.visible(previous):
                    continue
            minimum = minimum_size(win, key)
            area = destination(rect, areas, minimum, primary=title_lost)
            target = rect
            if title_lost or not rect.overlap(area):
                target = rect._replace(x=area.x + 24*moved, y=area.y + 28*moved)
            target = target.fit(area, minimum)
            small |= target.w > area.w or target.h > area.h
            if target == rect:
                continue
            if not interrupted:
                self._interrupt_window(key, win)
            win.geometry(target.geometry())
            moved += 1
        if confirmed:
            self._areas, self._pending = areas, ()
            self._positions = None
            if self.panel and (moved or removed):
                self.panel.refresh()
            if skipped:
                self._say("Quitter le plein écran ou le mode agrandi pour replacer les vues concernées.", True)
            elif small:
                self._say("Écran trop petit pour certaines vues. Les titres restent accessibles.", True)
            elif moved:
                noun = "vue adaptée" if moved == 1 else "vues adaptées"
                self._say(f"Affichage modifié · {moved} {noun}")

    def key(self, number):
        return ("⌘ " if self.aqua else "Ctrl + ") + str(number) if number <= 9 else ""

    def _names(self, selected=None):
        self.quick.delete(0, "end")
        names = sorted(self.store.spaces, key=str.casefold)
        if not names:
            self.quick.add_command(label="Aucun espace enregistré", state="disabled")
        for name in names:
            self.quick.add_command(label=name, command=lambda n=name: self.recall(n))
        if self.panel:
            self.panel.list_names(names, selected)

    def _window(self, key):
        if key == "desk":
            return self.root
        view = getattr(self.desk, key, None)
        if view and not getattr(view, "closed", False) and view.win.winfo_exists():
            return view.win
        return None

    def _busy(self):
        wing = self.desk.wing
        remote = self.desk.remotes
        layouts = getattr(self.desk, "layouts", None)
        sliders = [getattr(self.desk, "master", None)]
        sliders.extend(strip.fader for strip in getattr(self.desk, "playbacks", ()))
        return (self.desk.closing or any(getattr(getattr(s, "press", None), "gesture", None) for s in sliders)
                or any(v.play.moving() or v.focused for v in _surfaces(self))
                or bool(wing and (wing.held or wing.keys or getattr(wing, "moving", False)
                                 or getattr(wing, "touch_active", False)))
                or bool(remote and remote.held) or bool(layouts and layouts.held))

    def _say(self, text, error=False):
        self.desk.note(("ERR " if error else "") + text)
        if self.panel:
            self.panel.status.configure(text=text)

    def _ready(self):
        if self._busy():
            if not self.desk.closing:
                self._say("Relâcher les faders, exécuteurs et télécommandes avant de changer de vue.", True)
            return False
        return True

    def shortcut(self, event, view):
        # ⌘ sur Aqua, Ctrl ailleurs. Refuser les autres accords et les glissés.
        modifier = 0x08 if self.aqua else 0x04
        if (self._busy() or not isinstance(event.widget, tk.Misc)
                or not event.state & modifier or event.state & (0x1f00 | 0x01)
                or event.state & (0x14 if self.aqua else 0x08)):
            return
        try:
            if self.root.grab_current():
                return
        except (KeyError, tk.TclError):  # boîte de dialogue native
            return
        if event.widget.winfo_class() in ("Entry", "Text", "Spinbox", "TEntry",
                                           "TSpinbox", "TCombobox", "Combobox"):
            return
        top = event.widget.winfo_toplevel()
        if not any(top == self._window(k) for k in VIEWS) and not (self.panel and top == self.panel.win):
            return
        if view is None:
            self.organize()
        else:
            self.show(view)
        return "break"

    def _mapped(self, event):
        if self.desk.wing and event.widget == self.desk.wing.win:
            self._touch()

    def _touch(self):
        wing = self.desk.wing
        if not wing or (not self.store.touch and self._wing_defaults is None):
            return
        if self._wing_defaults is None:
            strip = wing.strips[1]
            self._wing_defaults = (strip.fader["width"], strip.fader["sliderlength"],
                                   strip.pads["FLASH"]["pady"], wing.win.minsize())
        width, length, padding = (36, 42, 13) if self.store.touch else self._wing_defaults[:3]
        for strip in wing.strips.values():
            strip.fader.configure(width=width, sliderlength=length)
            for pad in strip.pads.values():
                pad.configure(pady=padding)
        if self.store.touch:
            wing.win.update_idletasks()
            wing.win.minsize(wing.win.winfo_reqwidth(), wing.win.winfo_reqheight())
        else:
            wing.win.minsize(*self._wing_defaults[3])

    def _open(self, key):
        win = self._window(key)
        if win is None:
            getattr(self.desk, "open_" + key)()
            win = self._window(key)
            if key == "wing":
                self._touch()
            win.update_idletasks()
        if win.state() == "iconic":
            win.deiconify()
        return win

    def show(self, key):
        if not self._ready():
            return
        win = self._open(key)
        rect = bounds(win)
        if self.panel:
            self.panel.include[key].set(True)
        if not rect.reachable(screens(self.root)):
            self._layout({key: rect})
        else:
            win.lift()
            if self.panel:
                self.panel.refresh()

    def capture(self, name, selected):
        self.root.update_idletasks()
        views = {}
        for key in VIEWS:
            if key == "desk" or key in selected:
                win = self._window(key)
                if not win:
                    raise ValueError(f"Ouvrir d’abord la vue « {VIEWS[key]} ».")
                views[key] = bounds(win)
        name = name_for(name)
        self.store.save({**self.store.spaces, name: views}, self.store.touch)
        self._names(name)

    def _layout(self, views, gather=False):
        layouts = getattr(self.desk, "layouts", None)
        if layouts:
            layouts.edit_mode()
        # Ouvrir et mesurer avant de relire les écrans. La géométrie peut
        # changer pendant l’exécution des rappels différés de Tk.
        opened = [(key, coords, self._open(key)) for key, coords in views.items()]
        if "wing" in views:
            self.desk.wing.win.update_idletasks()
        if gather:
            # Ces outils ne sont pas des entrées du fichier des espaces.
            # Permettre leur secours manuel même sans inventaire natif.
            for key, win in self._opened():
                if key in ("points", "child", "surface") and win.state() == "normal" and not maximized(win, "normal"):
                    opened.append((key, bounds(win), win))
        areas = screens(self.root)
        moved, small, fullscreen = 0, False, False
        for i, (key, coords, win) in enumerate(opened):
            if win.attributes("-fullscreen"):
                fullscreen = True
                continue
            if gather and key in ("points", "timeline", "scene", "gridview", "calibration", "mix", "surface"):
                self._interrupt_window(key, win)
            if win.state() == "zoomed":
                win.state("normal")
            target = Rect(*coords)
            minimum = minimum_size(win, key)
            area = areas[0] if gather else destination(target, areas, minimum)
            if gather or not target.overlap(area):
                target = target._replace(x=area.x + 24 * i, y=area.y + 28 * i)
            fitted = target.fit(area, minimum)
            moved += fitted != tuple(coords)
            small |= fitted.w > area.w or fitted.h > area.h
            # Avoid starting another layout pass on a restored, unchanged
            # window. A brand new Toplevel still needs its initial geometry.
            if win.winfo_width() <= 1 or win.winfo_height() <= 1 or bounds(win) != fitted:
                win.geometry(fitted.geometry())
            win.lift()
        if self.panel:
            self.root.update_idletasks()
            self.panel.refresh()
        if fullscreen:
            self._say("Quitter le plein écran pour replacer les vues concernées.", True)
        elif small:
            self._say("Écran trop petit pour certaines vues. Les titres restent accessibles.", True)
        elif moved:
            noun = "fenêtre" if moved == 1 else "fenêtres"
            self._say(f"Placement adapté aux écrans disponibles pour {moved} {noun}.")
        else:
            self._say("Disposition appliquée.")

    def recall(self, name):
        if not self._ready():
            return
        views = self.store.spaces[name]
        self._interrupt("desk")
        if self.desk.wing:
            self.desk.wing.cancel_input()
        cancel_cells = getattr(getattr(self.desk, "gridview", None), "cancel_cells", None)
        if cancel_cells:
            cancel_cells()
        stop_batch = getattr(getattr(self.desk, "recipes", None), "cancel_batch", None)
        if stop_batch:
            stop_batch()
        for key in ("calibration", "mapper_midi", "gdtf_view", "overrides", "line_time", "preset_batch", "latency", "timeline", "motion", "mtc_send", "palettes", "pixel_routes", "net_dmx", "patchbay", "history"):
            cancel = getattr(getattr(self.desk, key, None), "cancel", None)
            if cancel:
                cancel()
        if self.panel:
            for key, choice in self.panel.include.items():
                choice.set(key in views)
        self._layout(views)

    def rescue(self):
        if not self._ready():
            return
        current = {key: bounds(win) for key in VIEWS if (win := self._window(key))}
        self._layout(current, gather=True)
        if self.panel:
            area = screens(self.root)[0]
            win = self.panel.win
            win.geometry(bounds(win).fit(area, win.minsize()).geometry())
            win.lift()

    def organize(self):
        if not self._ready():
            return
        if not self.panel:
            self.panel = Organizer(self)
            self._names()
        self.panel.refresh()
        win = self.panel.win
        if win.state() == "iconic":
            win.deiconify()
        win.update_idletasks()
        rect = bounds(win)
        areas = screens(self.root)
        area = max(areas, key=rect.overlap)
        target = rect.fit(area, win.minsize())
        if target != rect:
            win.geometry(target.geometry())
        win.lift()


class Organizer:
    """Palette non modale. Les filtres ne changent jamais la liste à mémoriser."""
    def __init__(self, work):
        self.work = work
        self.win = w = tk.Toplevel(work.root, bg=BG, padx=12, pady=10)
        w.title("GrandFA   /   Espaces de travail")
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.include, self.checks, self.buttons, self.displays = {}, {}, {}, {}
        self.rows, self.controls, self.targets = {}, {}, []
        self.visible, self.active, self.opened = (), "desk", set()
        self.query = tk.StringVar(w)
        self.scope = tk.StringVar(w, FILTERS[0])
        self.touch = tk.BooleanVar(w, work.store.touch)
        self.name = tk.StringVar(w)
        self.closed = False
        style = ttk.Style(w)
        style.configure("Spaces.TButton", font=("Helvetica", -13), padding=(4, 3))
        style.configure("Spaces.TCheckbutton", background=PANEL)
        style.configure("Spaces.TMenubutton", font=("Helvetica", -13))
        w.grid_columnconfigure(0, weight=3)
        w.grid_columnconfigure(1, weight=2)
        w._grandfa_grid_bar = True
        w.grid_rowconfigure(2, weight=1)

        title = tk.Frame(w, bg=BG)
        title.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.label(title, "Espaces de travail", INK, 20).pack(side="left")
        self.label(title, "Vues et écrans", LIVE, 14).pack(side="left", padx=16)
        ttk.Checkbutton(title, text="Cibles tactiles agrandies", variable=self.touch,
                        command=self.set_touch).pack(side="right")

        pane = tk.Frame(w, bg=PANEL, padx=10, pady=9)
        pane.grid(row=2, column=0, sticky="nsew", padx=(0, 10))
        self._catalog(pane)
        saved = tk.Frame(w, bg=PANEL, padx=10, pady=9)
        saved.grid(row=2, column=1, sticky="nsew")
        self._saved(saved)

        for col, (text, command) in enumerate((("Rassembler sur l’écran principal", work.rescue),
                                                ("Relire les espaces", self.reload))):
            button = self.button(w, text, command)
            button.grid(row=3, column=col, sticky="ew", pady=(8, 0), padx=(0, 10 if col == 0 else 0))
        self.status = self.label(w, work.store.error or
                                 "Le rappel garde les autres fenêtres ouvertes et conserve les saisies.",
                                 width=1, height=2, justify="left", wraplength=811)
        self.status.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        self.status.bind("<Configure>", lambda e: self.status.configure(wraplength=max(510, e.width-6)))
        w.bind("<FocusIn>", lambda e: self.refresh() if e.widget == w else None, add="+")
        w.bind("<Destroy>", self._destroyed, add="+")
        mod = "Command" if work.aqua else "Control"
        w.bind(f"<{mod}-KeyPress-f>", self.find, add="+")
        w.bind("<Escape>", self.reset_filter, add="+")
        watch_write(w, self.query, self.filter)
        watch_write(w, self.scope, self.filter)
        self.refresh()
        self.resize(first=True)

    @staticmethod
    def label(parent, text="", color=DIM, size=13, **kwargs):
        return tk.Label(parent, text=text, anchor="w", bg=parent["bg"], fg=color,
                        font=("Helvetica", -size, "bold"), **kwargs)

    def button(self, parent, text, command, width=0):
        button = ttk.Button(parent, text=text, command=command, width=width, style="Spaces.TButton")
        self.targets.append(button)
        return button

    def _catalog(self, pane):
        pane.grid_columnconfigure(0, weight=1)
        pane.grid_rowconfigure(2, weight=1)
        self.summary = self.label(pane, color=INK, size=14, width=1)
        self.summary.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))

        filters = tk.Frame(pane, bg=PANEL)
        filters.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 7))
        filters.grid_columnconfigure(1, weight=1)
        self.label(filters, "Filtrer").grid(row=0, column=0, sticky="w", padx=(0, 4))
        self.search = ttk.Entry(filters, textvariable=self.query, width=13)
        self.search.grid(row=0, column=1, sticky="ew")
        self.search.bind("<Down>", lambda _: self.go_edge(False))
        self.search.bind("<Up>", lambda _: self.go_edge(True))
        self.mode = ttk.Combobox(filters, state="readonly", textvariable=self.scope, values=FILTERS, width=13)
        self.mode.grid(row=0, column=2, padx=5)
        self.targets.extend((self.search, self.mode))
        self.button(filters, "Effacer", self.reset_filter).grid(row=0, column=3, sticky="ew")

        # Le cadre parent découpe la liste de vrais contrôles Tk. Sur Aqua
        # 8.6 un canvas.create_window masqué peut boucler au premier tracé.
        self.viewport = tk.Frame(pane, width=473, height=180, bg=FIELD)
        self.viewport.grid(row=2, column=0, sticky="nsew")
        self.scroll = ttk.Scrollbar(pane, command=self.yview)
        self.scroll.grid(row=2, column=1, sticky="ns")
        self.top = 0
        self.remainder = 0.
        self.inner = tk.Frame(self.viewport, bg=FIELD)
        self.inner.grid_columnconfigure(0, weight=1)
        self.inner.place(x=0, y=0, relwidth=1)
        self.empty = self.label(self.inner, "Aucune vue trouvée. Modifier le filtre ou l’effacer.")
        for i, (key, title) in enumerate(VIEWS.items(), 1):
            row = self.rows[key] = tk.Frame(self.inner, bg=PANEL, padx=3)
            row.grid(row=i, column=0, sticky="ew", pady=(0, 1))
            row.grid_columnconfigure(1, weight=1)
            choice = self.include[key] = tk.BooleanVar(self.win, bool(self.work._window(key)))
            check = self.checks[key] = ttk.Checkbutton(row, variable=choice, style="Spaces.TCheckbutton",
                                                        command=lambda: self.filter(reset=False))
            check.grid(row=0, column=0, padx=3)
            button = self.buttons[key] = self.button(row, title, lambda k=key: self.work.show(k), width=1)
            button.grid(row=0, column=1, sticky="ew")
            hint = self.label(row, self.work.key(i), LIVE, 12, width=8)
            hint.grid(row=0, column=2, padx=3)
            display = self.displays[key] = ttk.Menubutton(row, text="Écran…", width=10, style="Spaces.TMenubutton")
            display.grid(row=0, column=3, sticky="ew")
            menu = tk.Menu(display, tearoff=False, postcommand=lambda k=key: self.choices(k))
            display.configure(menu=menu)
            self.targets.extend((check, display))
            for col, widget in enumerate((check, button, display)):
                self.controls[widget] = (key, col)
                widget.configure(takefocus=key == self.active)
            # Uniquement les descendants de cette liste. Pas de bind_all,
            # y compris pour la molette au-dessus des boutons et menus.
            for widget in (row, check, button, hint, display):
                tags = widget.bindtags()
                widget.bindtags((tags[0], str(self.inner), *tags[1:]))
        self.viewport.bind("<Configure>", self._region)
        self.inner.bind("<Configure>", self._region)
        self.inner.bind("<FocusIn>", self._focused)
        for key in ("Up", "Down", "Prior", "Next", "Home", "End", "Return", "KP_Enter"):
            self.inner.bind(f"<KeyPress-{key}>", self.navigate)
        for target in (self.inner, self.viewport, self.empty):
            target.bind("<MouseWheel>", self.wheel)
            if self.win.tk.call("tk", "windowingsystem") == "x11":
                target.bind("<Button-4>", self.wheel)
                target.bind("<Button-5>", self.wheel)
        self.label(pane, "Cocher pour mémoriser. Le nom ouvre la vue, le menu la place.", size=12).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(5, 0))

    def _saved(self, pane):
        pane.grid_columnconfigure(0, weight=1)
        pane.grid_rowconfigure(1, weight=1)
        self.label(pane, "Espaces enregistrés", INK, 14).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.names = tk.Listbox(pane, height=4, width=25, font=("Helvetica", -14), bg=FIELD, fg=INK,
                                selectbackground=LIVE, selectforeground=BG, activestyle="underline",
                                highlightthickness=1, relief="flat", exportselection=False, selectmode="browse")
        self.names.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(pane, command=self.names.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.names.configure(yscrollcommand=scroll.set)
        self.names.bind("<<ListboxSelect>>", self.select)
        self.button(pane, "Rappeler", self.recall).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        self.label(pane, "Nom de la disposition").grid(row=3, column=0, sticky="w", pady=(11, 2))
        self.entry = ttk.Entry(pane, textvariable=self.name, width=25)
        self.entry.grid(row=4, column=0, columnspan=2, sticky="ew")
        self.targets.append(self.entry)
        self.button(pane, "Mémoriser la disposition", self.save).grid(
            row=5, column=0, columnspan=2, pady=(5, 0), sticky="ew")
        actions = tk.Frame(pane, bg=PANEL)
        actions.grid(row=6, column=0, columnspan=2, pady=(5, 0), sticky="ew")
        for i, (title, fn) in enumerate((("Renommer", self.rename), ("Supprimer…", self.delete))):
            actions.grid_columnconfigure(i, weight=1)
            self.button(actions, title, fn).grid(row=0, column=i, sticky="ew")

    def resize(self, first=False):
        for widget in self.targets:
            widget.grid_configure(ipady=8 if self.work.store.touch else 2)
        self.win.update_idletasks()
        req = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        self.win.minsize(*req)
        if first:
            area = screens(self.win)[0]
            width = max(req[0], min(1100, area.w-24))
            height = max(req[1], min(822, area.h-12))
            initial = Rect(area.x+max(0, (area.w-width)//2), area.y+max(0, (area.h-height)//2), width, height)
            self.win.geometry(initial.geometry())
        self.reveal(self.active)

    def refresh(self):
        areas = screens(self.win)
        self.opened.clear()
        for key, display in self.displays.items():
            win = self.work._window(key)
            check = self.checks[key]
            if not win:
                text = "Placer…"
                self.include[key].set(False)
                check.state(["disabled"])
            else:
                self.opened.add(key)
                if key != "desk" and check.instate(["disabled"]):
                    check.state(["!disabled"])
                    self.include[key].set(True)
                if key == "desk":
                    check.state(["disabled"])
                rect = bounds(win)
                area = max(areas, key=rect.overlap)
                text = f"Écran {areas.index(area)+1}" if rect.reachable(areas) else "Hors écran"
            display.configure(text=text)
        self.filter(reset=False)

    def _region(self, event):
        if event.widget in (self.inner, self.viewport):
            self.scroll_to(self.top)

    def scroll_to(self, y):
        height = max(1, self.viewport.winfo_height())
        full = max(height, self.inner.winfo_reqheight())
        y = max(0, min(round(y), full-height))
        if self.top != y:
            self.top = y
            self.inner.place_configure(y=-y)
        self.scroll.set(y/full, (y+height)/full)

    def yview(self, action, amount, unit="units"):
        if action == "moveto":
            self.scroll_to(float(amount)*self.inner.winfo_reqheight())
        elif action == "scroll" and self.visible:
            line = self.rows[self.visible[0]].winfo_reqheight()+1
            step = max(line, self.viewport.winfo_height()-line) if unit == "pages" else line
            self.scroll_to(self.top + int(amount)*step)

    def find(self, _event=None):
        self.search.focus_set()
        self.search.selection_range(0, "end")
        return "break"

    def reset_filter(self, _event=None):
        self.scope.set(FILTERS[0])
        self.query.set("")
        return self.find()

    def filter(self, *_args, reset=True):
        if self.closed:
            return
        checked = {key for key, variable in self.include.items() if variable.get()}
        selected = self.names.curselection()
        name = self.names.get(selected[0]) if selected else ""
        scope = self.scope.get()
        allowed = {FILTERS[0]: VIEWS, FILTERS[1]: self.opened, FILTERS[2]: checked,
                   FILTERS[3]: self.work.store.spaces.get(name, {})}.get(scope, {})
        terms = searchable(self.query.get()).split()
        visible = tuple(key for key in VIEWS if key in allowed and all(t in INDEX[key] for t in terms))
        info = f"{len(visible)} / {len(VIEWS)} vues    ·    {len(self.opened)} ouvertes    ·    {len(checked)} à mémoriser"
        self.summary.configure(text=info)
        if visible != self.visible:
            for key in self.visible:
                if key not in visible:
                    self.rows[key].grid_remove()
            for key in visible:
                if key not in self.visible:
                    self.rows[key].grid()
            self.visible = visible
        if not visible:
            self.empty.configure(text="Choisir un espace dans la liste de droite." if scope == FILTERS[3] and not name
                                 else "Aucune vue trouvée. Modifier le filtre ou l’effacer.")
            self.empty.grid(row=0, column=0, sticky="ew", padx=10, pady=12)
        else:
            self.empty.grid_remove()
        if reset or self.active not in visible:
            self._activate(visible[0] if visible else None)
        if reset:
            self.scroll_to(0)

    def _activate(self, key):
        if key != self.active:
            for current in (self.active, key):
                if current:
                    for controls in (self.checks, self.buttons, self.displays):
                        controls[current].configure(takefocus=current == key)
            self.active = key

    def _focused(self, event):
        if event.widget in self.controls:
            key, _ = self.controls[event.widget]
            if key in self.visible:
                self._activate(key)
                self.reveal(key)

    def reveal(self, key):
        if key not in self.visible:
            return
        h = self.viewport.winfo_height()
        if h <= 1:
            return
        row = self.rows[key]
        y = row.winfo_y()
        if y < self.top:
            self.scroll_to(y)
        elif y+row.winfo_height() > self.top+h:
            self.scroll_to(y+row.winfo_height()-h)

    def jump(self, index, column=1):
        if self.visible:
            key = self.visible[max(0, min(index, len(self.visible)-1))]
            target = (self.checks, self.buttons, self.displays)[column][key]
            if target.instate(["disabled"]):
                target = self.buttons[key]
            self._activate(key)
            self.reveal(key)
            target.focus_set()
        return "break"

    def go_edge(self, last):
        return self.jump(len(self.visible)-1 if last else 0)

    def navigate(self, event):
        if event.widget not in self.controls:
            return
        key, col = self.controls[event.widget]
        if key not in self.visible:
            return "break"
        if event.keysym in ("Return", "KP_Enter"):
            if col == 1:
                if not getattr(event, "state", 0) & 0x1f1d:
                    self.work.show(key)
                return "break"
            return
        n = max(1, self.viewport.winfo_height()//max(1, self.rows[key].winfo_reqheight()+1)-1)
        delta = {"Up": -1, "Down": 1, "Prior": -n, "Next": n, "Home": -len(VIEWS), "End": len(VIEWS)}
        return self.jump(self.visible.index(key)+delta[event.keysym], col)

    def wheel(self, event):
        if not self.visible:
            return "break"
        n = getattr(event, "num", None)
        delta = 1 if n == 4 else -1 if n == 5 else event.delta
        if delta:
            unit = 1 if self.work.aqua or n in (4, 5) else 120
            amount = self.rows[self.visible[0]].winfo_reqheight()+1
            self.remainder += min(5, max(-5, delta/unit))*amount
            pixels = round(self.remainder)
            self.remainder -= pixels
            self.scroll_to(self.top-pixels)
        return "break"

    def choices(self, key):
        display = self.displays[key]
        menu = display.nametowidget(display["menu"])
        menu.delete(0, "end")
        for i, area in enumerate(screens(self.win), 1):
            label = f"Écran {i}   ·   {area.w} × {area.h}"
            menu.add_command(label=label, command=lambda a=area: self.place(key, a))

    def place(self, key, area):
        if not self.work._ready():
            return
        if area not in screens(self.win):
            self.refresh()
            self.status.configure(text="La configuration des écrans a changé. Choisir à nouveau.")
            return
        win = self.work._open(key)
        win.update_idletasks()
        rect = bounds(win)
        target = rect._replace(x=area.x + max(0, (area.w - rect.w) // 2),
                               y=area.y + max(0, (area.h - rect.h) // 2))
        self.include[key].set(True)
        self.work._layout({key: target.fit(area)})

    def list_names(self, names, selected):
        self.names.delete(0, "end")
        for name in names:
            self.names.insert("end", name)
        if selected in names:
            i = names.index(selected)
            self.names.selection_set(i)
            self.names.see(i)
        self.name.set(selected or "")
        self.filter(reset=self.scope.get() == FILTERS[3])

    def selection(self):
        selected = self.names.curselection()
        if selected:
            return self.names.get(selected[0])
        self.status.configure(text="Sélectionner un espace dans la liste.")
        return None

    def select(self, event):
        self.filter(reset=self.scope.get() == FILTERS[3])
        if name := self.selection():
            self.name.set(name)
            keys = tuple(self.work.store.spaces[name])
            preview = "  ·  ".join(VIEWS[k] for k in keys[:3])
            if len(keys) > 3:
                preview += f"  ·  +{len(keys)-3} autres. Filtrer par « Espace choisi » pour tout voir."
            self.status.configure(text=preview)

    def recall(self):
        if name := self.selection():
            self.work.recall(name)

    def save(self):
        if not self.work._ready():
            return
        try:
            name = name_for(self.name.get())
            if name in self.work.store.spaces and not messagebox.askyesno(
                    "Remplacer un espace", f"Remplacer la disposition « {name} » ?",
                    parent=self.win, default="no"):
                return
            self.work.capture(name, [key for key, value in self.include.items() if value.get()])
            self.work._say(f"Espace « {name} » mémorisé.")
        except (OSError, ValueError) as exc:
            self.work._say(str(exc), True)

    def rename(self):
        name = self.selection()
        if not name or not self.work._ready():
            return
        store = self.work.store
        try:
            new = name_for(self.name.get())
            if new in store.spaces:
                raise ValueError("Choisir un nouveau nom disponible.")
            updated = {new if k == name else k: v for k, v in store.spaces.items()}
            store.save(updated, store.touch)
            self.work._names(new)
            self.work._say(f"Espace renommé en « {new} ».")
        except (OSError, ValueError) as exc:
            self.work._say(str(exc), True)

    def delete(self):
        name = self.selection()
        if not name or not self.work._ready() or not messagebox.askyesno(
                "Supprimer un espace", f"Supprimer la disposition « {name} » ?",
                parent=self.win, default="no"):
            return
        store = self.work.store
        try:
            store.save({k: v for k, v in store.spaces.items() if k != name}, store.touch)
            self.work._names()
            self.work._say(f"Espace « {name} » supprimé.")
        except (OSError, ValueError) as exc:
            self.work._say(str(exc), True)

    def set_touch(self):
        store = self.work.store
        if self.work._ready():
            try:
                store.save(store.spaces, self.touch.get())
                self.work._touch()
                self.resize()
                self.status.configure(text="Réglage appliqué aux espaces et aux exécuteurs.")
            except (OSError, ValueError) as exc:
                self.work._say(str(exc), True)
        self.touch.set(store.touch)

    def reload(self):
        if not self.work._ready():
            return
        self.work.store.reload()
        self.work._names()
        self.touch.set(self.work.store.touch)
        self.resize()
        self.work._touch()
        self.refresh()
        self.status.configure(text=self.work.store.error or "Espaces relus.")

    def _destroyed(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.work.panel is self:
            self.work.panel = None
        if destroy:
            self.win.destroy()
