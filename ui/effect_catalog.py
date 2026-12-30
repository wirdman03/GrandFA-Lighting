"""Modèles originaux de Lanterne. Aucune dépendance au pupitre ni au moteur.

build reçoit le nombre d'appareils dans l'ordre de sélection, sans trou.
Un tour dure period_ms à vitesse nominale. reverse inverse la propagation
entre les rangs, sans retourner les pas. Les phases avancent le motif.

Seul un plan linear en mode loop peut se réduire directement à ses axes
partagés sur des rangs consécutifs. Sinon utiliser for_rank(i) ET respecter
position(ms), y compris le retrait de la contribution quand elle vaut None.
La publication, le contrôle des profils de chaque FID et les horloges
appartiennent à l'appelant. Ce module ne mémorise et n'applique rien.
"""
from dataclasses import dataclass, replace
from itertools import combinations
from math import cos, sin, tau
from types import MappingProxyType
from typing import NamedTuple


DIM = ("DIM",)
XY = ("PAN", "TILT")
RGB = ("R", "G", "B")
EXTRA = ("W", "A", "LIME", "UV")
GROUPS = (0, 1, 2, 3, 4, 6, 8, 10, 12, 16)
FULL = 65535
U32 = 2**32 - 1


def _profile(available):
    if isinstance(available, (str, bytes)):
        raise ValueError("Fournir les noms des attributs, pas un nom de profil.")
    try:
        have = frozenset(available)
    except TypeError:
        raise ValueError("Attributs du profil attendus.") from None
    if not all(isinstance(attr, str) for attr in have):
        raise ValueError("Noms des attributs attendus.")
    return have


class Step(NamedTuple):
    level: int
    hold: int
    fade: int
    shape: str = "LIN"

    def token(self):
        suffix = "" if self.shape == "LIN" else ":" + self.shape
        return f"{self.level}:{self.hold}:{self.fade}{suffix}"


@dataclass(frozen=True, slots=True)
class Axis:
    attr: str
    relative: bool
    phase: int
    spread: int
    steps: tuple[Step, ...]


@dataclass(frozen=True, slots=True)
class Item:
    """flash signale un motif d'éclats. Tout motif peut clignoter à haute vitesse."""

    key: str
    name: str
    family: str
    attrs: tuple[str, ...]
    period_ms: int
    mode: str = "loop"
    groups: int = 0
    base: str = ""
    relative: bool = False
    flash: bool = False

    def supports(self, available):
        """Attributs logiques d'un appareil, DIM virtuel inclus s'il existe."""
        return set(self.attrs).issubset(_profile(available))


@dataclass(frozen=True, slots=True)
class _Design:
    # Une ligne commune aux axes, avec poids temporels relatifs au tour.
    frames: tuple = ()
    chase: str = ""
    mirror: bool = False
    direction: int = 1


def _wave(*rows):
    return tuple(((level,), hold, fade, curve) for level, hold, fade, curve in rows)


def _blend(rows, start, end):
    """Projeter les niveaux d'une onde sur deux vecteurs de niveaux."""
    return tuple((tuple((a*(FULL-k) + b*k + FULL//2)//FULL for a, b in zip(start, end)),
                  hold, fade, curve) for (k,), hold, fade, curve in rows)


def _path(turn, ratio, span, *, count=48, angle=0):
    # A circle is round in normalized control space. Limit both coordinates
    # to the smaller excursion. The two lobes of an eight share a centre.
    if ratio == 1:
        span = (min(span),) * 2
    # Un pas par sommet. Le tour et les deux axes ont les mêmes bornes.
    points = []
    for i in range(count):
        t = tau * (turn*i/count + angle/360)
        x = round(span[0]*cos(t))
        y = round(span[1]*sin(ratio*t))
        points.append(((32768+x, 32768+y), 0, 1, "LIN"))
    return tuple(points)


def _lift(sign, reach, peak):
    # Le retour de la lyre se fait dans la partie éteinte du mouvement.
    return (((32768-sign*reach, 21300, 0), 1, 2, "OUT"),
            ((32768-sign*reach, 23600, peak), 0, 5, "IN"),
            ((32768+sign*reach, 47600, 0), 1, 3, "EASE"))


def _points(*values, curve="SINE"):
    return tuple((value, 0, 1, curve) for value in values)


# Teintes additives originales en codes linéaires 16 bits, indépendantes
# du profil et des palettes du spectacle. Les clés sont stables et ASCII.
COLORS = (
    ("porcelain", "Porcelaine", (58100, 61760, 65535)),
    ("garnet", "Grenat", (65535, 970, 4800)),
    ("ember", "Braise", (64900, 11900, 560)),
    ("honey", "Miel", (65535, 39300, 1800)),
    ("lime", "Citron", (38200, 60500, 910)),
    ("fern", "Fougère", (4700, 55000, 3800)),
    ("mint", "Menthe", (750, 65535, 23100)),
    ("lagoon", "Lagon", (950, 52800, 61200)),
    ("azure", "Azur", (1750, 16200, 65000)),
    ("iris", "Iris", (9200, 2900, 65535)),
    ("plum", "Prune", (33000, 1600, 55500)),
    ("orchid", "Orchidée", (61900, 1400, 47200)),
    ("coral", "Corail", (65535, 6200, 17700)),
)


def _catalog():
    shapes, presets, recipes, variants = [], [], [], []
    designs = {}

    def add(bank, slug, name, family, attrs, duration, frames=(), *, mode="loop",
            chase="", relative=False, flash=False, direction=1, mirror=False):
        prefix = "shape" if bank is shapes else "preset" if bank is presets else "recipe"
        key = f"{prefix}.{slug}"
        item = Item(key, name, family, attrs, duration, mode, relative=relative, flash=flash)
        bank.append(item)
        designs[key] = _Design(frames, chase, mirror, direction)

    # Sept profils 1D et cinq impulsions dont la seconde moitié reste au repos.
    waves = (
        ("breath", "Respiration", _wave((0, 0, 4, "SINE"), (FULL, 0, 4, "SINE"))),
        ("peak", "Sommet", _wave((0, 0, 3, "LIN"), (FULL, 0, 5, "LIN"))),
        ("rise", "Montée", _wave((0, 0, 7, "IN"), (FULL, 1, 0, "LIN"))),
        ("fall", "Retombée", _wave((FULL, 0, 7, "OUT"), (0, 1, 0, "LIN"))),
        ("gate", "Créneau", _wave((0, 3, 0, "LIN"), (FULL, 5, 0, "LIN"))),
        ("shelf", "Palier", _wave((0, 1, 2, "LIN"), (FULL, 3, 2, "LIN"))),
        ("relay", "Relais", _wave((FULL, 1, 1, "OUT"), (0, 5, 1, "IN"))),
    )
    for slug, label, rows in waves:
        add(shapes, slug, label, "dim", DIM, 1600, rows)
    for slug, label, rows in waves[:5]:
        short = rows + ((rows[0][0], 8, 0, "LIN"),)
        add(shapes, slug+"_half", label+" · demi-tour", "dim", DIM, 1600, short)
    double = _wave((FULL, 1, 0, "LIN"), (0, 2, 0, "LIN"), (42000, 1, 0, "LIN"), (0, 8, 0, "LIN"))
    add(shapes, "double", "Double éclat", "dim", DIM, 2400, double, flash=True)

    for bank, span, speed in ((shapes, (15500, 15500), 3200),
                              (presets, (17600, 10200), 4800),
                              (recipes, (19600, 14300), 3600)):
        # Keep the stable keys. Existing FX1 cards already contain their own
        # steps and must never be recompiled from these defaults on LOAD.
        width = " ample" if bank is recipes else ""
        for slug, label, ratio in (("orbit", "Cercle", 1), ("eight", "Huit", 2)):
            if bank is presets:
                label = "Circle" if ratio == 1 else "Eight"
            inverse = " Inverted" if bank is presets else " inverse"
            for turn, suffix, title in ((1, "", ""), (-1, "_back", inverse)):
                add(bank, slug+suffix, label+width+title, "position", XY, speed,
                    _path(turn, ratio, span))
            if bank is recipes:
                add(bank, slug+"_mirror", label+" en miroir", "position", XY, speed,
                    _path(1, ratio, span, angle=45), mirror=True)
        if bank is not shapes:
            for attr, label, amp in (("TILT", "Tilt Sin", span[1]), ("PAN", "Pan Sin", span[0])):
                add(bank, attr.lower(), label+width, "position", (attr,), speed,
                    _wave((32768-amp, 0, 1, "SINE"), (32768+amp, 0, 1, "SINE")))
        for sign, slug, label in ((1, "east", "Envol est"), (-1, "west", "Envol ouest")):
            name = ("Flyout" if sign == 1 else "Flyout Inverted") if bank is presets else label+width
            add(bank, slug, name, "special", XY+DIM, speed, _lift(sign, span[0], FULL))
            if bank is recipes:
                add(bank, slug+"_mirror", label+" croisé", "special", XY+DIM, speed,
                    _lift(sign, 11500, 53200), mirror=True)
    add(shapes, "relative", "Ondulation relative", "dim", DIM, 1900,
        _wave((-11000, 0, 5, "SINE"), (15600, 0, 3, "SINE")), relative=True)
    wipe = _wave((0, 1, 3, "EASE"), (FULL, 3, 1, "OUT"))
    for sign, slug, label in ((1, "in", "Balayage avant"), (-1, "out", "Balayage arrière")):
        add(shapes, "wipe_"+slug, label, "dim", DIM, 2800, wipe, direction=sign)

    add(presets, "breath", "Souffle doux", "dim", DIM, 2600,
        _wave((3500, 0, 5, "SINE"), (59700, 0, 6, "SINE")))
    add(presets, "chase_cut", "Chenillard coupé", "dim", DIM, 2000, chase="cut")
    add(presets, "chase_fade", "Chenillard fondu", "dim", DIM, 2000, chase="fade")
    add(presets, "attack", "Attaque et traîne", "dim", DIM, 1700,
        _wave((0, 1, 1, "OUT"), (FULL, 0, 5, "IN"), (8100, 0, 3, "OUT")))
    add(presets, "beat", "Deux accents", "dim", DIM, 2300,
        _wave((FULL, 1, 1, "OUT"), (0, 1, 0, "LIN"), (FULL, 1, 1, "OUT"), (0, 7, 0, "LIN")),
        flash=True)
    add(presets, "break", "Accents décalés", "dim", DIM, 3100,
        _wave((42000, 1, 0, "LIN"), (0, 4, 0, "LIN"), (FULL, 1, 0, "LIN"),
              (0, 1, 0, "LIN"), (31000, 1, 0, "LIN"), (0, 9, 0, "LIN")), flash=True)
    add(presets, "zoom", "Zoom de l’aube", "special", ("ZOOM",)+RGB, 5400,
        _points((9100, 4000, 2200, 46000), (58200, 63300, 31000, 8900)))
    add(recipes, "zoom", "Zoom de glace", "special", ("ZOOM",)+RGB, 4300,
        _points((7400, 0, 42000, 52800), (37000, 3600, 15800, 63500),
                (55400, 54600, 62300, FULL)))

    add(presets, "spectrum", "Arc chromatique", "color", RGB, 7800,
        _points(*(color for _, _, color in COLORS[1:]), curve="LIN"))
    for slug, label, color in COLORS:
        # Un accent suivi d'une détente teintée. La fin rend la main à
        # l'état sous-jacent, quelle que soit sa valeur à cet instant.
        light = tuple((3*v+FULL)//4 for v in color)
        add(presets, "release."+slug, label+" · rendre la main", "color", RGB, 1800,
            ((color, 3, 5, "EASE"), (light, 2, 0, "LIN")), mode="release")
    for (a, left, first), (b, right, last) in combinations(COLORS, 2):
        add(presets, f"pair.{a}.{b}", left+" / "+right, "color", RGB, 2400,
            ((first, 1, 3, "SINE"), (last, 1, 3, "SINE")))

    for i, (slug, label, rows) in enumerate(waves):
        add(recipes, slug, label+" · gradateur", "dim", DIM, 2100,
            _blend(rows, (2600,), (61400,)))
        a, b = COLORS[i][2], COLORS[i+6][2]
        add(recipes, "color_"+slug, label+" · duo", "color", RGB, 3500, _blend(rows, a, b))
    add(recipes, "spectrum", "Tour des jardins", "color", RGB, 5900,
        _points(*(COLORS[i][2] for i in (7, 5, 2, 4, 8, 11, 0))))
    for sign, slug, label in ((1, "in", "Vague avant"), (-1, "out", "Vague arrière")):
        add(recipes, "wipe_"+slug, label, "dim", DIM, 1900,
            _blend(wipe if sign == 1 else _wave((FULL, 1, 3, "IN"), (0, 3, 1, "EASE")),
                   (1300,), (54000,)), direction=sign)
    add(recipes, "sparks", "Éclats espacés", "dim", DIM, 2800,
        _blend(double, (3000,), (48700,)), flash=True)
    add(recipes, "accent", "Éclat décroissant", "dim", DIM, 2200,
        _wave((FULL, 1, 0, "LIN"), (11000, 2, 0, "LIN"), (38200, 1, 1, "IN"),
              (0, 7, 0, "LIN")), flash=True)
    for slug, label, rows in (("rise", "Levée", waves[2][2]), ("flash", "Accent", double),
                              ("roll", "Rouleau", wipe), ("wave", "Ressac", waves[6][2])):
        add(recipes, "once_"+slug, label+" · un tour", "once", DIM, 2000, rows, mode="once",
            flash=slug == "flash")
    for i, (slug, label, rows) in enumerate(waves[:6]):
        # Plateau initial propre à chaque mouvement avant de repartir en sens inverse.
        start = 4900 + 2300*i
        path = _blend(rows, (start,), (FULL-start,))
        add(recipes, "alt_"+slug, label+" · aller-retour", "alternate", DIM, 1750,
            (((start,), 1, 2, "EASE"),)+path, mode="alternate")

    order = ("dim", "position", "special", "color", "once", "alternate")
    for bank in (shapes, presets, recipes):
        bank.sort(key=lambda item: order.index(item.family))
    for recipe in recipes:
        design = designs[recipe.key]
        if recipe.mode != "loop" or recipe.flash or (design.mirror and recipe.family == "special"):
            continue
        for g in GROUPS:
            key = f"xgroup.{recipe.key.split('.', 1)[1]}.{g}"
            variants.append(replace(recipe, key=key, name=recipe.name+f" · X{g or ' libre'}",
                                    groups=g, base=recipe.key))
    return tuple(shapes), tuple(presets), tuple(recipes), tuple(variants), MappingProxyType(designs)


SHAPES, PRESETS, RECIPES, XGROUPS, _DESIGNS = _catalog()
ALL = SHAPES + PRESETS + RECIPES + XGROUPS
BY_KEY = MappingProxyType({item.key: item for item in ALL})


def _nearest(n, d):
    return (n + d//2)//d


def _timed(frames, period):
    """Arrondir les frontières cumulées. Ne jamais perdre un pas ou un fondu."""
    units = sum(h+f for _, h, f, _ in frames)
    elapsed = end = 0
    for values, hold, fade, curve in frames:
        start = end
        elapsed += hold
        edge = _nearest(elapsed*period, units)
        elapsed += fade
        end = _nearest(elapsed*period, units)
        if (hold and edge == start) or (fade and end == edge):
            raise ValueError("Tour trop court pour conserver les maintiens et les fondus.")
        yield values, edge-start, end-edge, curve


def _chase(slots, period, lane, fade):
    # Pour un seul appareil, faire une pulsation. Les deux voisins d'une
    # vraie course se partagent exactement le même intervalle [a, b[.
    n = max(2, slots)
    if period < n*(2 if fade else 1):
        raise ValueError("Tour trop court pour le nombre de rangs du chenillard.")
    a = _nearest(lane*period, n)
    b = _nearest((lane+1)*period, n)
    if not fade:
        return tuple(Step(level, hold, 0) for level, hold in
                     ((0, a), (FULL, b-a), (0, period-b)) if hold)
    before = _nearest((lane-1 if lane else n-1)*period, n)
    if not lane:
        return Step(FULL, 0, b), Step(0, before-b, period-before)
    up, down = Step(0, before, a-before), Step(FULL, 0, b-a)
    return (up, down, Step(0, period-b, 0)) if b < period else (up, down)


@dataclass(frozen=True, slots=True)
class Plan:
    item: Item
    count: int
    period_ms: int
    reverse: bool
    axes: tuple[Axis, ...]
    linear: bool

    @property
    def groups(self):
        return self.item.groups

    @property
    def mode(self):
        return self.item.mode

    def position(self, ms):
        """Temps dans les pas. None retire tous les axes sans écrire de zéro."""
        if type(ms) is not int or ms < 0:
            raise ValueError("Temps écoulé entier positif ou nul attendu.")
        if self.mode in ("once", "release"):
            return ms if ms < self.period_ms else None
        if self.mode == "alternate":
            t = ms % (2*self.period_ms)
            # Réfléchir les échantillons [0, durée[. La position durée
            # rejouerait le premier pas, même au sommet d'une coupure.
            return min(t, 2*self.period_ms-1-t)
        return ms % self.period_ms

    def mirrored(self, i):
        design = _DESIGNS[self.item.base or self.item.key]
        return design.mirror and i % (self.groups or self.count) % 2 == 1

    def for_rank(self, i):
        """Axes d'un seul appareil, à appliquer sans nouveau décalage de rang."""
        if type(i) is not int or not 0 <= i < self.count:
            raise ValueError("Rang hors de la sélection.")
        if self.linear:
            return tuple(replace(a, phase=(a.phase+i*a.spread) % 360, spread=0) for a in self.axes)
        slots = self.groups or self.count
        lane = i % slots
        design = _DESIGNS[self.item.base or self.item.key]
        if design.chase:
            num = (-lane if self.reverse else lane) % slots
            steps = _chase(slots, self.period_ms, num, design.chase == "fade")
            return (replace(self.axes[0], steps=steps),)
        # Un motif libre accepte des degrés entiers. Quantifier chaque
        # position évite d'accumuler l'arrondi de 360/slots à chaque rang.
        delta = (1 if self.reverse else -1)*design.direction*_nearest(360*lane, slots)
        result = []
        for axis in self.axes:
            steps = axis.steps
            if axis.attr == "PAN" and self.mirrored(i):
                steps = tuple(s._replace(level=FULL-s.level) for s in steps)
            result.append(replace(axis, phase=(axis.phase+delta) % 360, steps=steps))
        return tuple(result)


def build(item, count, *, period_ms=None, reverse=False, phase=0, available=None):
    """Compiler un modèle sur des rangs denses sans affecter le spectacle.

    available décrit les attributs logiques d'un même profil. Si précisé,
    vérifier ce profil et neutraliser les émetteurs additifs surnuméraires
    pendant les effets RGB. Pour une sélection mixte, vérifier chaque profil
    avec le même count et conserver les indices de rang de toute la sélection.
    """
    if isinstance(item, str):
        item = BY_KEY.get(item)
    if not isinstance(item, Item) or type(item.key) is not str or BY_KEY.get(item.key) != item:
        raise ValueError("Modèle d’effet inconnu.")
    if type(count) is not int or not 1 <= count <= FULL:
        raise ValueError("Sélection de 1 à 65 535 appareils attendue.")
    if item.groups > count:
        raise ValueError(f"Il faut au moins {item.groups} rangs pour cette répartition.")
    if type(phase) is not int or not 0 <= phase < 360 or type(reverse) is not bool:
        raise ValueError("Phase de 0 à 359° et sens explicite attendus.")
    period = item.period_ms if period_ms is None else period_ms
    if type(period) is not int or not 2 <= period <= U32:
        raise ValueError("Tour de 2 à 4 294 967 295 ms attendu.")
    attrs = item.attrs
    if available is not None:
        have = _profile(available)
        if not set(attrs).issubset(have):
            raise ValueError("Attributs manquants " + ", ".join(a for a in attrs if a not in have))
        if all(c in attrs for c in RGB):
            attrs += tuple(a for a in EXTRA if a in have)

    design = _DESIGNS[item.base or item.key]
    slots = item.groups or count
    linear = (360 % slots == 0 and not (design.mirror and slots > 1)
              and not (design.chase and period % slots))
    sign = (1 if reverse else -1)*design.direction
    spread = sign*(360//slots) % 360 if linear else 0
    if design.chase:
        steps = _chase(slots, period, 0, design.chase == "fade")
        axes = (Axis("DIM", False, phase, spread, steps),)
    else:
        frames = tuple(_timed(design.frames, period))
        axes = tuple(Axis(attr, item.relative, phase, spread,
                          tuple(Step(levels[n] if n < len(levels) else 0, hold, fade, shape)
                                for levels, hold, fade, shape in frames))
                     for n, attr in enumerate(attrs))
    return Plan(item, count, period, reverse, axes, linear)

# FX1 captures the timed axes, not a key into a mutable catalogue. Layout
# identifiers and group counts are shared with engine/preset_pools/effect.rs.
EFFECT_MODES = MappingProxyType({"loop": "LOOP", "alternate": "ALT", "once": "ONE", "release": "RELEASE"})
MODE_LAYOUTS = MappingProxyType({"ALT": "DIM", "ONE": "DIM", "RELEASE": "RGB"})


def effect_timing(mode, period):
    if mode in ("RELEASE", "ONE"):
        title = "Release" if mode == "RELEASE" else "Un tour"
        return f"{title}  ·  {period} ms puis reprise"
    if mode == "ALT":
        return f"Aller-retour  ·  2 × {period} ms"
    return f"Boucle  ·  {period} ms"


EFFECT_AXES = MappingProxyType({
    "DIM": DIM, "RDIM": DIM, "PAN": ("PAN",), "TILT": ("TILT",),
    "XY": XY, "XYD": (*XY, "DIM"), "RGB": RGB, "ZRGB": ("ZOOM", *RGB),
})


def effect_record(plan):
    """Serialize one unedited catalogue preview, preserving group and mirror geometry."""
    if not isinstance(plan, Plan) or not plan.axes:
        raise ValueError("Choisis un modèle dans le catalogue.")
    if plan.mode not in EFFECT_MODES:
        raise ValueError("Durée spéciale · Cet effet reste en aperçu local.")
    phase = plan.axes[0].phase
    canonical = build(plan.item, plan.count, period_ms=plan.period_ms, reverse=plan.reverse, phase=phase)
    if canonical != plan:
        raise ValueError("Le modèle a changé. Relance son aperçu.")
    design = _DESIGNS[plan.item.base or plan.item.key]
    layout = next((k for k, attrs in EFFECT_AXES.items() if attrs == plan.item.attrs
                   and plan.item.relative == (k == "RDIM")), None)
    if not layout:
        raise ValueError("Combinaison d’axes non prise en charge.")
    reverse = plan.reverse != (design.direction == -1)
    header = ["FX1", EFFECT_MODES[plan.mode], layout, str(plan.groups), "REV" if reverse else "FWD",
              str(phase), "M" if design.mirror else "N", str(plan.period_ms)]
    if design.chase:
        # The receiver reconstructs pulse boundaries for the new selection.
        return " ".join([*header, design.chase.upper()])
    rows = []
    for steps in zip(*(a.steps for a in plan.axes), strict=True):
        first = steps[0]
        levels = ",".join(str(s.level) for s in steps)
        rows.append(f"{first.hold}:{first.fade}:{first.shape}:{levels}")
    return " ".join(header + rows)
