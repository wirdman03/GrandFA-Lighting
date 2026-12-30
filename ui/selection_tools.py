"""Outils de Selection Grid. Simuler le résultat entier avant GRIDEDIT."""
if __package__:
    from . import gridview
else:
    import gridview


# The four columns follow the operator's gestures. The two local controls
# still enter Setup without sending an edit to the engine.
TOOLS = {
    "number": ("Trier par FID", "GRID LINEARIZE NUMERICAL"),
    "left": ("Aligner à gauche", "GRID ALIGN LEFT"),
    "transpose": ("Transposer X et Y", "GRID TRANSPOSE"),
    "twice": ("Espacer × 2", "GRID MULTIPLY 2"),
    "rows": ("Lire par rangées", "GRID LINEARIZE LEFTTORIGHT"),
    "center": ("Centrer", "GRID ALIGN CENTER"),
    "cw": ("+90°", "GRID ROTATE Z 90"),
    "half": ("Resserrer ÷ 2", "GRID DIVIDE 2"),
    "columns": ("Lire par colonnes", "GRID LINEARIZE TOPTOBOTTOM"),
    "right": ("Aligner à droite", "GRID ALIGN RIGHT"),
    "ccw": ("−90°", "GRID ROTATE Z -90"),
    "balance": ("Centrer sans arrondi", "GRID MAKESYMMETRICAL"),
    "gaps": ("Supprimer les espaces", "GRID REMOVEGAPS"),
    "lasso": ("Lasso", None),
    "flipx": ("Miroir X", "GRID FLIP X"),
    "commit": ("Figer la répartition", "GRID USEMATRICKSPOSITIONS"),
    "offset": ("Ramener à l’origine", "GRID REMOVEOFFSET"),
    "plane": ("Plan Z", None),
    "flipy": ("Miroir Y", "GRID FLIP Y"),
}
COMPACT = ("flipx", "flipy", "ccw", "cw", "lasso", "plane")


_ACTIONS = frozenset(tuple(line.split()[1:]) for _,line in TOOLS.values() if line)
_TURNS = {("ROTATE","LEFT"):("ROTATE","Z","-90"), ("ROTATE","RIGHT"):("ROTATE","Z","90")}


def translate_tool(text, revision):
    """Only known grid gestures enter the desk history. Keep native MAP and TRANSLATE paths."""
    head = text.split(maxsplit=1)
    if len(head) != 2 or head[0].upper() != "GRID":
        return None
    parts = head[1].upper().split()
    if len(parts) > 3:
        return None
    args = tuple(p[1:-1] if len(p)>=2 and p.startswith('"') and p.endswith('"') else p
                 for p in parts)
    args = _TURNS.get(args, args)
    if len(args)==2 and args[0] in ("MULTIPLY","DIVIDE"):
        n=args[1]
        if not (len(n)<=5 and n.isascii() and n.isdecimal() and 1<=int(n)<=65535):
            raise ValueError("Le facteur doit être compris entre 1 et 65 535.")
        args = args[0], str(int(n))
    elif args not in _ACTIONS:
        return None
    if not text.isascii() or not text.isprintable() or len(text)>160:
        raise ValueError("Commande de grille illisible ou trop longue.")
    if type(revision) is not int or not 0<=revision<2**64-1:
        raise ValueError("Relis la sélection avant de la transformer.")
    return f"GRIDEDIT {revision} GRID " + " ".join(args)


def _aligned(points, tool, start, width):
    rows = {}
    for x, y, z in points.values():
        lo, hi = rows.get((y,z), (x,x))
        rows[y,z] = min(lo,x), max(hi,x)
    scale = 1
    if tool == "balance" and any((width-hi+lo) % 2 for lo,hi in rows.values()):
        scale = 2
    result = {}
    for fid, (x,y,z) in points.items():
        lo, hi = rows[y,z]
        room = scale*(width-hi+lo)
        shift = 0 if tool == "left" else room if tool == "right" else room//2
        result[fid] = start + shift + scale*(x-lo), y, z
    return result


def arrange(source, tool):
    """Return a fresh ordered table and its distribution, or refuse the entire operation."""
    if tool not in TOOLS or not TOOLS[tool][1]:
        raise ValueError("Outil de transformation inconnu")
    src = source.points
    spread = source.spread
    x0, y0 = source.minimum
    x1, y1 = source.maximum
    if tool in ("number", "rows", "columns"):
        def rank(fid):
            x,y,z = src[fid]
            if tool == "number":
                return fid
            return (z,y,x) if tool == "rows" else (z,x,y)
        points = {fid: (index,0,0) for index,fid in enumerate(sorted(src,key=rank))}
        spread = gridview.Spread()
    elif tool == "commit":
        ranks, _ = gridview.ranks(src, spread)
        depths, points = {}, {}
        for fid, x in ranks.items():
            depth = depths.get(x,0)
            points[fid] = x, depth, 0
            depths[x] = depth+1
        spread = gridview.Spread()
    elif tool == "gaps":
        mapping = []
        for dim in range(3):
            axis = sorted({p[dim] for p in src.values()})
            mapping.append({v:axis[0]+j for j,v in enumerate(axis)})
        points = {fid:tuple(m[k] for m,k in zip(mapping,p)) for fid,p in src.items()}
    elif tool in ("left", "center", "right", "balance"):
        points = _aligned(src,tool,x0,x1-x0)
    else:
        z0 = min(source.levels)
        operation = {
            "flipx": lambda x,y,z: (x0+x1-x,y,z),
            "flipy": lambda x,y,z: (x,y0+y1-y,z),
            "cw": lambda x,y,z: (x0+y1-y,y0+x-x0,z),
            "ccw": lambda x,y,z: (x0+y-y0,y0+x1-x,z),
            "transpose": lambda x,y,z: (y,x,z),
            "twice": lambda x,y,z: (x0+2*(x-x0),y,z),
            "half": lambda x,y,z: (x0+(x-x0)//2,y,z),
            "offset": lambda x,y,z: (x-x0,y-y0,z-z0),
        }[tool]
        points = {fid:operation(*p) for fid,p in src.items()}
        if tool in ("cw", "ccw", "transpose"):
            spread = gridview.Spread()
    if len(set(points.values())) != len(points):
        raise ValueError("Deux projecteurs se superposeraient")
    for a in range(3):
        lo,hi = min(p[a] for p in points.values()), max(p[a] for p in points.values())
        if lo < -65535 or hi > 65535 or hi-lo > 65535:
            if tool in ("cw","ccw"):
                raise ValueError("Rotation hors grille")
            raise ValueError("Transformation hors grille")
    if points == src and tuple(points) == source.order and spread == source.spread:
        raise ValueError("Positions inchangées")
    gridview.ranks(points,spread)
    return points, spread

PAGES = (
    COMPACT,
    ("number","left","rows","center","columns","right"),
    ("gaps","twice","offset","half","transpose","balance"),
    ("transpose","commit","flipx","flipy","lasso","plane"),
)
