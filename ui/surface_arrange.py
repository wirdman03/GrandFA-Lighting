"""Geometry and local View commands independent of Tk and of the show engine."""

from dataclasses import dataclass
import re

if __package__:
    from .surface_views import COLS, ROWS, MAX_SLOTS, KINDS, WHOLE_SIZE, _name, min_size, tick, half, canonical
else:
    from surface_views import COLS, ROWS, MAX_SLOTS, KINDS, WHOLE_SIZE, _name, min_size, tick, half, canonical


@dataclass(frozen=True)
class LocalView:
    operation: str
    slot: int
    name: str = ""
    screens: tuple[int, ...] = ()


VERB = re.compile(r"^\s*(?:(Store|Call|Go\+|Delete)\s+)?(View(?:Button)?)(?=\s|/|$)", re.I | re.ASCII)
ARGS = re.compile(
    r'\s*(?:(?P<id>(?:[1-7]\.)?[1-9][0-9]?)|(?P<name>"[^"]+"))?'
    r'(?:\s+(?P<label>"[^"]+"))?'
    r'(?:\s*/\s*Screen\s+(?P<which>"[1-7](?:\s*,\s*[1-7]){0,6}"|[1-7]))?\s*',
    re.I | re.ASCII,
)


def parse(text, slots):
    """Return None for unrelated commands. Malformed View commands never go to the engine."""
    match = VERB.match(text)
    if not match:
        return None
    op = (match[1] or "call").lower()
    if op == "go+":
        op = "call"
    button = match[2].lower() == "viewbutton"
    args = ARGS.fullmatch(text[match.end() :]) if len(text) <= 256 and text.isprintable() else None
    if not args:
        raise ValueError('Exemple : Store View 9 "Face" /Screen "1,2"')
    ident, name, label, which = args.groups()
    screens = ()
    if which:
        screens = tuple(sorted(map(int, which.strip('"').split(","))))
        if len(set(screens)) != len(screens) or op == "delete" or (op == "call" and len(screens) > 1):
            raise ValueError("Vérifie les numéros d’écran de la vue.")
    if label and (not ident or op != "store"):
        raise ValueError("Un nom de bouton suit son numéro lors du Store.")
    if name:
        name = _name(name[1:-1])
        if op == "store":
            label = '"' + name + '"'
        else:
            matches = [i for i, view in slots.items() if view.name.casefold() == name.casefold()]
            if len(matches) != 1:
                raise ValueError("Nom de vue absent ou ambigu. Précise son numéro.")
            ident = str(matches[0])
    if not ident:
        if op != "store":
            raise ValueError("Indique le numéro ou le nom de la vue.")
        ident = next((str(n) for n in range(1, MAX_SLOTS + 1) if n not in slots), None)
        if ident is None:
            raise ValueError("Tous les boutons sont occupés. Précise le numéro de la vue.")
    if "." in ident:
        screen, ident = ident.split(".")
        if not button:
            raise ValueError("Indique un seul numéro de vue.")
        # One bank of buttons shared across local screens.
        if op == "store" and not screens:
            screens = (int(screen),)
    slot = int(ident)
    if slot > MAX_SLOTS:
        raise ValueError(f"Numéro de vue de 1 à {MAX_SLOTS} attendu.")
    if op != "store" and slot not in slots:
        raise ValueError("Ce bouton de vue est vide.")
    return LocalView(op, slot, _name(label[1:-1]) if label else "", screens)


def free(panes, x, y, w, h):
    if not all(tick(n) for n in (x, y, w, h)):
        return False
    return (
        0 <= x < x + w <= COLS
        and 0 <= y < y + h <= ROWS
        and all(p.x >= x + w or x >= p.x + p.w or p.y >= y + h or y >= p.y + p.h for p in panes)
    )


def rectangles(panes, x, y, *, fine=False):
    """Yield the widest free box for each height from a fixed top-left dot."""
    step = 1 if fine else 2
    if not fine and (type(x) is not int or type(y) is not int):
        return
    if not free(panes,x,y,half(step),half(step)):
        return
    right = COLS
    for h in range(step,int((ROWS-y)*2)+1,step):
        edge = y+half(h)
        for p in panes:
            if p.y < edge and p.y+p.h > y and p.x+p.w > x:
                right = min(right,p.x)
        width = int((right-x)*2)//step*step
        if width < step:
            break
        yield half(width),half(h)


def rectangle(panes, x, y, *, fine=False):
    best = max(rectangles(panes,x,y,fine=fine), key=lambda d:(d[0]*d[1],d[0]), default=None)
    return (x,y,*best) if best else None


def fits(kind, w, h):
    if not tick(w) or not tick(h):
        return False
    mw, mh = min_size(kind, w)
    if kind in WHOLE_SIZE and (type(w) is not int or type(h) is not int):
        return False
    return w >= mw and h >= mh


def windows(panes, x, y, *, fine=False):
    """A tap expands each window as far as its own size rules permit."""
    candidates = {}
    for width,height in rectangles(panes,x,y,fine=fine):
        for kind in KINDS:
            w,h = (int(width),int(height)) if kind in WHOLE_SIZE else (width,height)
            choice = w*h,w,h
            if fits(kind,w,h) and choice > candidates.get(kind,(0,0,0)):
                candidates[kind] = choice
    return {kind: (x,y,w,h) for kind,(_,w,h) in candidates.items()}


def drawn(panes, x, y, w, h, *, replace=False):
    """Dimension a bank in whole cells without crossing the drawn rectangle."""
    if not free(panes,x,y,w,h):
        return {}
    options = {}
    for kind in KINDS:
        width,height = (int(w),int(h)) if kind in WHOLE_SIZE and not replace else (w,h)
        if fits(kind,width,height):
            options[kind] = x,y,width,height
    return options
