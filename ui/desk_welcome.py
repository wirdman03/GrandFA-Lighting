"""Écran de démarrage local, entièrement indépendant de la session lumière."""
from pathlib import Path
import tkinter as tk

if __package__:
    from . import brand, build_info
else:
    import brand
    import build_info


# Même composition aux trois dimensions natives. Tk ne doit ni étirer les
# écrans ni recalculer un grand aperçu pendant le démarrage.
SIZES = ((1671, 941, "grandfa-start.png"),
         (1184, 667, "grandfa-start-1184.png"),
         (864, 487, "grandfa-start-864.png"))
FOOT = 54
DURATION = 2350


def fitting(width, height):
    """Garder la place du bouton et ne jamais rogner le pupitre."""
    return tuple(item for item in SIZES if item[0] <= width and item[1] <= height - FOOT)


def show(home, *, automatic=False):
    """Une seule apparition automatique par lancement. Un clic sur le logo la rappelle."""
    window = home.win
    root = window._root()
    if (home.closed or home.choosing or getattr(home, "_welcome", None) is not None
            or (automatic and getattr(root, "_grandfa_intro_seen", False))):
        return "break"
    if automatic:
        root._grandfa_intro_seen = True
    cover = LaunchScreen(home, automatic)
    home._welcome = cover
    cover.open()
    return "break"


class LaunchScreen:
    """Calque dans la fenêtre existante, jamais de seconde boucle ou de grab."""

    def __init__(self, home, automatic):
        self.home = home
        self.automatic = automatic
        self.canvas = tk.Canvas(home.win, bg="#000000", highlightthickness=0, bd=0,
                                cursor="hand2", takefocus=True)
        self.timer = self.img = self.size = self.return_to = None

    def open(self):
        c = self.canvas
        self.return_to = self.home.win.focus_lastfor()
        c.bind("<Destroy>", self.destroyed)
        c.bind("<Configure>", self.layout)
        c.bind("<ButtonRelease-1>", self.dismiss)
        # Intercepter le premier geste, jamais d'Entrée sur un bouton caché.
        c.bind("<KeyPress>", self.key)
        c.place(x=0, y=0, relwidth=1, relheight=1)
        c.tk.call("raise", c._w)
        c.focus_set()

    def layout(self, event):
        w, h = event.width, event.height
        if self.canvas is None or min(w, h) < 2:
            return
        c = self.canvas
        for width, height, file in fitting(w, h):
            if self.size == (width, height):
                break
            try:
                art = tk.PhotoImage(master=c, file=str(Path(__file__).with_name(file)))
            except (OSError, tk.TclError):
                continue
            if (art.width(), art.height()) == (width, height):
                self.img, self.size = art, (width, height)
                break
        else:
            # Les médias ne conditionnent jamais l'accès au spectacle.
            self.dismiss()
            return
        c.delete("all")
        y = max(0, (h - height - FOOT) // 2)
        c.create_image(w // 2, y, image=self.img, anchor="n")
        y += height + 22
        c.create_text(w // 2 - 17, y, text="BÊTA  " + build_info.RELEASE, anchor="e",
                      fill=brand.GOLD, font=("TkDefaultFont", -13, "bold"))
        c.create_line(w // 2, y - 8, w // 2, y + 8, fill=brand.EDGE)
        c.create_text(w // 2 + 17, y, text="Voir mes spectacles   ›" if self.automatic else "Retour   ›",
                      anchor="w", fill=brand.LIGHT, font=("TkDefaultFont", -14))
        if self.timer is None and self.automatic:
            self.timer = c.after(DURATION, self.elapsed)

    def elapsed(self):
        self.timer = None
        self.dismiss()

    def key(self, event):
        if event.keysym not in ("Shift_L", "Shift_R", "Control_L", "Control_R",
                                 "Meta_L", "Meta_R", "Alt_L", "Alt_R", "Command"):
            self.dismiss()
        return "break"

    def dismiss(self, _event=None):
        if self.canvas is not None:
            previous = self.return_to
            self.canvas.destroy()
            if not self.home.closed:
                try:
                    if previous and previous != self.home.win and previous.winfo_exists() and previous.winfo_ismapped():
                        previous.focus_set()
                    else:
                        self.home.pick.focus_set()
                except tk.TclError:
                    pass
        return "break"

    def destroyed(self, event):
        if event.widget is not self.canvas:
            return
        if self.timer is not None:
            self.canvas.after_cancel(self.timer)
        self.timer = self.return_to = self.img = self.canvas = None
        self.home._welcome = None
