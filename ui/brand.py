"""Identité du pupitre. Une banque d’images par interpréteur, sans accès au spectacle."""
from pathlib import Path
import tkinter as tk

NIGHT = "#060f1e"
NAVY = "#101e31"
EDGE = "#29415c"
GOLD = "#edc38c"
LIGHT = "#fff1d6"
WORD = "grandfa.png"
LAMP = "grandfa-icon.png"

# Fenêtres sur les marges sombres des originaux. Un même pas sur les deux
# axes conserve le dessin et le lettrage, même sur un affichage compact.
_SOURCE = {
    WORD: ((0, 246, 1672, 738), (4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 22, 24, 26, 29)),
    LAMP: ((0, 0, 1254, 1254), (14, 18, 22, 25, 27, 29, 32, 35, 37, 40, 42, 45, 49, 53, 57, 63, 70, 79, 90, 105, 126, 157)),
}


def step_for(name, width, height):
    (x, y, r, b), steps = _SOURCE[name]
    w, h = int(width), int(height)
    return next((step for step in steps if w * step >= r - x and h * step >= b - y), None)


def _load(root, name):
    """Décoder chaque original une fois. Seules les petites tailles restent en mémoire."""
    bounds, steps = _SOURCE[name]
    result = {}
    try:
        art = tk.PhotoImage(master=root, file=str(Path(__file__).with_name(name)))
        if art.width() < bounds[2] or art.height() < bounds[3]:
            return {}
        for step in steps:
            part = tk.PhotoImage(master=root)
            root.tk.call(str(part), "copy", str(art), "-from", *bounds, "-subsample", step, step)
            result[step] = part
    except (OSError, tk.TclError):
        # Des sources incomplètes doivent permettre l'accès au spectacle.
        return {}
    return result


def image(widget, name, width, height):
    step = step_for(name, width, height)
    if step is None or not isinstance(widget, getattr(tk, "Misc", ())):
        return None
    root = widget._root()
    cache = getattr(root, "_grandfa_marks", None)
    if cache is None:
        root._grandfa_marks = cache = {}

        def release(event):
            if event.widget is root:
                cache.clear()  # Libérer les images sur le fil de Tk.

        root.bind("<Destroy>", release, add="+")
    if name not in cache:
        cache[name] = _load(root, name)
    return cache[name].get(step)


def draw(paint, name, x, y, width, height):
    """Utiliser la liste d'affichage retenue sans créer une nouvelle zone tactile."""
    art = image(getattr(paint, "canvas", None), name, width, height)
    if art is None:
        return False
    paint._put("image", (round(x), round(y)), image=art, anchor="center")
    return True
