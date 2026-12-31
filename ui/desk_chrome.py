"""Cadres de travail GrandFA. Les contrôles natifs de la fenêtre restent disponibles.

Les gestes n'ont accès qu'à la géométrie. Une demande de fermeture emprunte
le même gestionnaire que la croix système, y compris en cas de refus.
"""
from dataclasses import dataclass
import sys
import weakref
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import appearance as colors
    from . import brand
else:
    import appearance as colors
    import brand

FAMILY = {"darwin": "Helvetica Neue", "win32": "Segoe UI"}.get(sys.platform, "DejaVu Sans")
HEIGHT = 32
CLOSE = "WM_DELETE_WINDOW"


def caption(title):
    parts = [part.strip() for part in title.split(" / ")]
    if parts[0] == "GrandFA":
        parts = parts[1:]
    return "   /   ".join(p for p in parts if p) or "GrandFA"


def set_title(win, title):
    """Le nom d'une séquence peut changer sans événement de géométrie."""
    win.title(title)
    frame = getattr(win, "_grandfa_frame", None)
    if frame and frame.name and not frame.back:
        value = caption(title)
        if frame.name.cget("text") != value:
            frame.name.configure(text=value)


def _tools():
    if __package__:
        from . import workspaces
    else:
        import workspaces
    return workspaces


def request_close(win):
    """Invoquer la procédure Tk enregistrée. Jamais de destruction de repli."""
    if win.winfo_exists():
        command = win.protocol(CLOSE)
        if command:
            # Préfixe de commande Tcl enregistré par Tkinter, sans évaluation de texte.
            win.tk.call(*win.tk.splitlist(command))
    return "break"


MAC_QUIT = "::tk::mac::Quit"


class MacQuit:
    """Une demande native suit le même chemin que la croix du propriétaire."""

    def __init__(self, root):
        self.root = root
        self.current = None
        self.pending = False

    def own(self, window):
        self.current = weakref.ref(window)

    def __call__(self):
        # Sortir de l'événement Apple avant d'ouvrir une éventuelle question.
        owner = self.current
        if not self.pending and owner is not None and owner() is not None:
            self.pending = True
            try:
                self.root.after_idle(self.deliver, owner)
            except tk.TclError:
                self.pending = False
        return ""

    def deliver(self, owner):
        try:
            window = owner()
            if window is None or owner is not self.current or not window.winfo_exists():
                return
            # Un dialogue modal a déjà la main. Ne jamais arrêter à sa place.
            if window.tk.call("grab", "current", window._w):
                return
            request_close(window)
        finally:
            self.pending = False

    def destroy(self, event):
        if event.widget is self.root:
            self.current = None
            self.root.tk.deletecommand(MAC_QUIT)


def bind_close(window, callback):
    """Propriétaire principal seulement, jamais un panneau auxiliaire."""
    window.protocol(CLOSE, callback)
    route = getattr(window._root(), "_grandfa_mac_quit", None)
    if route is not None:
        route.own(window)


def _limits(size, minimum, maximum):
    return min(max(minimum, maximum), max(minimum, size))


def _axes(win):
    """Tk renvoie selon la plateforme un tuple ou une liste au format Tcl."""
    value = win.resizable()
    if isinstance(value, str):
        value = win.tk.splitlist(value)
    return tuple(win.tk.getboolean(v) for v in value)


@dataclass(frozen=True)
class Gesture:
    kind: str
    x: int
    y: int
    original: tuple
    limits: tuple
    areas: tuple

    def apply(self, x, y):
        box = self.original
        dx, dy = x - self.x, y - self.y
        if self.kind == "move":
            point = box._replace(x=box.x + dx, y=box.y + dy)
            if not self.areas or point.reachable(self.areas):
                return point
            # Conserver une prise sur l'écran le plus proche, y compris à gauche de zéro.
            area = max(self.areas, key=point.overlap)
            return point._replace(
                x=max(area.x - point.w + 96, min(point.x, area.x + area.w - 96)),
                y=max(area.y, min(point.y, area.y + area.h - 24)))
        (mx, my), (nx, ny), (rx, ry) = self.limits
        return box._replace(w=_limits(box.w + dx, mx, nx) if rx else box.w,
                            h=_limits(box.h + dy, my, ny) if ry else box.h)


def _available(win):
    grab = win.grab_current()
    return grab is None or grab.winfo_toplevel() == win


class Frame:
    """Un cadre par fenêtre. Aucune boucle de rafraîchissement ni touche globale."""
    def __init__(self, win, *, back=None, integrated=None):
        self.win, self.back, self.drag = win, back, None
        self.grip = self.bar = self.head = self.name = None
        self.integrated = integrated
        if integrated is None:
            self._build()
        else:
            # Le contenu existant possède déjà son propre titre et sa croix.
            self._bind(integrated.canvas)
        if not back and any(_axes(win)):
            self._resize_corner()
        win.bind("<Unmap>", self.cancel, add="+")
        win.bind("<FocusOut>", self.cancel, add="+")
        if self.bar:
            win.bind("<FocusIn>", self._refresh, add="+")
            win.bind("<Configure>", self._refresh, add="+")

    def _build(self):
        w = self.win
        self.bar = bar = tk.Frame(w, name="grandfa_header", bg=brand.NAVY,
                                  height=HEIGHT, bd=0, highlightthickness=0)
        bar.pack_propagate(False)
        stripe = tk.Frame(bar, height=2, bg=brand.GOLD)
        stripe.pack(side="bottom", fill="x")
        art = brand.image(bar, brand.WORD, 100, HEIGHT-2)
        self.head = tk.Label(bar, image=art, text="" if art else "GrandFA",
                             font=(FAMILY, -13, "bold"), bg=brand.NIGHT, bd=0,
                             fg=brand.LIGHT, padx=0 if art else 10, pady=0, cursor="fleur")
        self.head.pack(side="left", fill="y")
        style = ttk.Style(w)
        style.configure("WindowKey.TButton", padding=(4, 0), font=(FAMILY, -17, "bold"),
                        width=3, anchor="center", borderwidth=0, relief="flat")
        style.map("WindowKey.TButton", background=[("pressed", colors.ACCENT),
                                                   ("active", colors.SELECT)],
                  foreground=[("pressed", colors.INK), ("active", colors.ACCENT)])
        close = ttk.Button(bar, text="×", style="WindowKey.TButton",
                           command=self.back or (lambda: request_close(w)))
        close.pack(side="right", fill="y", padx=(1, 0))
        if self.back:
            ttk.Button(bar, text="Retour au pupitre   F2", command=self.back).pack(side="right", fill="y")
        elif all(_axes(w)):
            ttk.Button(bar, text="□", style="WindowKey.TButton", command=self.zoom).pack(
                side="right", fill="y", padx=(1, 0))
        self.name = tk.Label(bar, text="Diagnostic DMX" if self.back else caption(w.title()),
                             fg=colors.TEXT, bg=brand.NAVY, anchor="w", padx=10,
                             font=(FAMILY, -15, "bold"), cursor="fleur")
        self.name.pack(side="left", fill="both", expand=True)
        for target in (self.name, self.head, stripe):
            self._bind(target)
        children = w.pack_slaves()
        if getattr(w, "_grandfa_grid_bar", False):
            # L'organisateur d'espaces réserve une ligne en tête de sa grille.
            bar.grid(row=0, column=0, columnspan=max(1, w.grid_size()[0]), sticky="ew", pady=(0, 3))
        elif children:
            bar.pack(side="top", before=children[0], fill="x", pady=(0, 2))
        else:
            bar.pack(side="top", fill="x", pady=(0, 2))

    def _resize_corner(self):
        v = self.grip = tk.Canvas(self.win, name="grandfa_resize", width=13, height=13,
                                 bg=colors.BUTTON, bd=0, highlightthickness=0, takefocus=False)
        for i in (3, 7, 11):
            v.create_line(12-i, 12, 12, 12-i, fill=colors.SUBTLE, width=1.5)
        try:
            v.configure(cursor="bottom_right_corner")
        except tk.TclError:
            v.configure(cursor="crosshair")
        v.place(relx=1, rely=1, anchor="se")
        tk.Misc.tkraise(v)
        self._bind(v, resize=True)

    def _refresh(self, event):
        if not self.back and event.widget is self.win:
            title = caption(self.win.title())
            if self.name.cget("text") != title:
                self.name.configure(text=title)

    def _bind(self, node, resize=False):
        kind = "resize" if resize else "move"
        node.bind("<ButtonPress-1>", lambda e: self.press(e, kind), add="+")
        node.bind("<B1-Motion>", self.motion, add="+")
        node.bind("<ButtonRelease-1>", self.release, add="+")
        if not resize:
            node.bind("<Double-Button-1>", self.zoom, add="+")

    def hit(self, e):
        if self.integrated is None or e.widget is not self.integrated.canvas:
            return True
        return (0 <= e.y < 27 and 0 <= e.x <= min(200, e.widget.winfo_width()-90)
                and self.integrated.hit(e.x, e.y)[0] is None)

    def press(self, e, kind):
        self.drag = None
        w = self.win
        if not self.hit(e):
            return
        ws = _tools()
        if not _available(w) or ws.maximized(w, w.state()):
            return
        self.drag = Gesture(kind, e.x_root, e.y_root, ws.bounds(w),
                            (w.minsize(), w.maxsize(), _axes(w)),
                            ws.screens(w))
        return "break"

    def motion(self, e):
        if self.drag is not None:
            self.win.geometry(self.drag.apply(e.x_root, e.y_root).geometry())
            return "break"

    def release(self, _event):
        if self.drag is not None:
            self.drag = None
            return "break"

    def cancel(self, event):
        if event.widget is self.win:
            self.drag = None

    def zoom(self, event=None):
        self.drag = None
        w = self.win
        if event is not None and not self.hit(event):
            return
        if not _available(w) or w.attributes("-fullscreen") or not all(_axes(w)):
            return "break"
        zoomed = _tools().maximized(w, w.state())
        if w.tk.call("tk", "windowingsystem") == "x11":
            w.attributes("-zoomed", not zoomed)
        else:
            w.state("normal" if zoomed else "zoomed")
        return "break"


def attach(win):
    if (not win.winfo_exists() or win.overrideredirect() or
            getattr(win, "_grandfa_display", False)):
        return None
    existing = getattr(win, "_grandfa_frame", None)
    if existing is not None:
        return existing
    if win.grid_slaves() and not getattr(win, "_grandfa_grid_bar", False):
        return None
    integrated = getattr(win, "_grandfa_paint", None)
    limits = win.minsize()
    original = win.winfo_width(), win.winfo_height()
    frame = win._grandfa_frame = Frame(win, integrated=integrated)
    if not integrated:
        # Ne pas comprimer la zone de contenu quand le minimum du panneau est atteint.
        padding = win.winfo_pixels(win.cget("pady"))
        gain = 2 * max(0, padding-2)
        if gain:
            win.configure(pady=2)
        extra = max(0, HEIGHT+3-gain)
        if limits[1] > 1:
            win.minsize(limits[0], limits[1]+extra)
        if (original[1] > 1 and extra and win.state() == "normal" and
                original[1] < limits[1]+extra):
            win.geometry(f"{original[0]}x{limits[1]+extra}")
    return frame


def _on_map(event):
    win = event.widget
    if isinstance(win, tk.Toplevel) and not getattr(win, "_grandfa_frame", None):
        attach(win)


def install(root):
    if not getattr(root, "_grandfa_binding", None):
        root._grandfa_binding = root.bind_class("Toplevel", "<Map>", _on_map, add="+")
        if (sys.platform == "darwin" and isinstance(root, tk.Tk)
                and root.tk.call("tk", "windowingsystem") == "aqua"
                and not root.tk.call("info", "commands", MAC_QUIT)):
            route = MacQuit(root)
            root.tk.createcommand(MAC_QUIT, route)
            root._grandfa_mac_quit = route
            root.bind("<Destroy>", route.destroy, add="+")
