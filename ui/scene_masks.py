"""Découpes d'essai de la vue 3D. Géométrie locale, sans roues de constructeur."""
import math
import sys
from typing import NamedTuple


NAMES = ("Ouvert", "Flèche", "Stores", "Croisée", "Couronne", "Éventail", "Éclats", "Inconnu, ouvert")
CACHE_LIMIT = 4*1024*1024  # octets retenus pour les découpes de la vue courante
SAMPLES = {
    1: ((0., 0.),),
    4: ((-.46, -.46), (.46, -.46), (.46, .46), (-.46, .46)),
    8: ((-.28, -.28), (.28, -.28), (.28, .28), (-.28, .28), (-.87, 0), (.87, 0), (0, -.87), (0, .87)),
}


def rectangle(x0, y0, x1, y1):
    return (x0, y0), (x1, y0), (x1, y1), (x0, y1)


def rotate(poly, radians):
    c, s = math.cos(radians), math.sin(radians)
    return tuple((x*c-y*s, x*s+y*c) for x, y in poly)


# Union d'ouvertures convexes dans le disque optique de rayon un.
# Les sommets sont projetés depuis le projecteur, jamais tournés à l'écran.
_APERTURE = tuple((.61+.22*math.cos(i*math.tau/12), .22*math.sin(i*math.tau/12)) for i in range(12))
_BLADE = ((.09, 0.), (.81, -.41), (.94, -.09), (.85, .23), (.31, .14))
CUTS = {
    1: (rectangle(-.82, -.18, .11, .18), ((.1, -.57), (.92, 0.), (.1, .57))),
    2: (rectangle(-.84, -.105, .84, .105), rectangle(-.65, -.61, .65, -.40),
        rectangle(-.65, .40, .65, .61)),
    3: tuple(rectangle(u*.085, v*.085, u*.65, v*.65) for u in (1, -1) for v in (1, -1)),
    4: tuple(rotate(_APERTURE, i*math.tau/5) for i in range(5)),
    5: tuple(rotate(_BLADE, i*math.tau/5) for i in range(5)),
    6: (((-.80, -.13), (-.06, -.32), (.74, -.12), (-.23, .06)),
        ((-.46, .19), (.44, .08), (.85, .25), (.16, .5)),
        ((-.51, -.51), (-.28, -.8), (.37, -.47), (-.11, -.43)),
        ((-.62, .56), (-.44, .39), (-.12, .72), (-.32, .86))),
}


class Wheel(NamedTuple):
    sector: int
    rotation: int

    @property
    def holes(self):
        return tuple(rotate(poly, math.tau*self.rotation/65535) for poly in CUTS[self.sector])


def wheels(values):
    """Deux roues indépendantes. Un secteur inconnu ne bloque aucune lumière."""
    masks = []
    for suffix in ("", "2"):
        sector = values.get("GOBO"+suffix, 0) >> 13
        if sector in CUTS:
            angle = values.get("GOBOROT"+suffix, 0)
            masks.append(Wheel(sector, angle % 65535))
    return tuple(masks)


def describe(values):
    labels = []
    for n, suffix in enumerate(("", "2"), 1):
        code = values.get("GOBO"+suffix)
        angle = values.get("GOBOROT"+suffix)
        if code is None:
            if angle is not None:
                labels.append(f"G{n} absent, rotation ignorée")
            continue
        sector = code >> 13
        name = NAMES[sector]
        if sector in CUTS:
            turn = "fixe" if angle is None else f"{angle*360/65535:.1f}°"
            name += " "+turn
        labels.append(f"G{n} {code} · {name}")
    return "    /    ".join(labels) or "Aucun canal de gobo"


class Lens(NamedTuple):
    x: float
    y: float
    z: float
    s: float
    c: float
    sa: float
    ca: float
    slope: float

    def floor(self, u, v):
        """Projection centrale de la pupille sur Z=0, avant découpe au plateau."""
        u *= self.slope
        v *= self.slope
        depth = self.ca-self.sa*v
        if depth <= 0:
            raise ValueError("Rayon parallèle au sol ou dirigé vers le haut.")
        distance = self.z/depth
        along = self.sa+self.ca*v
        return (self.x+distance*(self.s*along+self.c*u),
                self.y+distance*(-self.c*along+self.s*u), 0.)


def lens(emitter):
    x, y, z, azimuth, tilt = emitter.pose
    theta, alpha = math.radians(azimuth+emitter.pan), math.radians(tilt)
    return Lens(x, y, z, math.sin(theta), math.cos(theta), math.sin(alpha), math.cos(alpha), emitter.slope)


def softness(emitter):
    return .085*(1-emitter.focus)**2+.16*emitter.frost


def quality(emitter, fast, count, width, rows):
    """Rester sur une coupe centrale si l'empilement ou le mouvement est important."""
    if not rows or softness(emitter) <= .001:
        return 1
    work = count*width*rows
    if fast:
        return 4 if work <= 95_000 and count <= 4 else 1
    if work <= 200_000 and count <= 4:
        return 8
    return 4 if work <= 800_000 and count <= 12 else 1


class Gate(NamedTuple):
    samples: int
    rows: tuple
    size: int

    def add(self, output, floor, repetitions):
        """Moyenne arrondie sur des voies de 16 bits, indépendamment pour R, V et B."""
        if self.samples == 1:
            for y, fields in self.rows:
                output[y] += floor[y] & fields[0]
            return
        shift = self.samples.bit_length()-1
        bias = (0x000100010001 << (shift-1))*repetitions
        low = 0x00ff00ff00ff*repetitions
        for y, fields in self.rows:
            color = floor[y]
            total = bias
            for bits in fields:
                total += color & bits
            output[y] += (total >> shift) & low


def gate(view, emitter, samples, clip):
    """L'intersection des roues précède la diffusion et le mélange avec les autres appareils."""
    pupil = lens(emitter)
    blur = softness(emitter)
    wheels = tuple(wheel.holes for wheel in emitter.gobos)
    by_row = {}
    for index, (dx, dy) in enumerate(SAMPLES[samples]):
        dx, dy = dx*blur, dy*blur
        common = None
        for holes in wheels:
            union = {}
            for polygon in holes:
                points = [pupil.floor(x+dx, y+dy) for x, y in polygon]
                for y, shift, n in view.raster(clip(points)):
                    bits = ((1 << (48*n))-1) << shift
                    union[y] = union.get(y, 0) | bits
            if common is None:
                common = union
            else:
                common = {y: mask & union[y] for y, mask in common.items() if y in union}
            if not common:
                break
        for y, mask in (common or {}).items():
            if mask:
                if y not in by_row:
                    by_row[y] = [0]*samples
                by_row[y][index] = mask
    lines = tuple((y, tuple(masks)) for y, masks in by_row.items())
    # Les entiers de lignes ont des longueurs variables. Inclure les conteneurs
    # dans l'estimation et surcompter les petits entiers partagés.
    size = sys.getsizeof(lines)
    for entry in lines:
        y, masks = entry
        size += sys.getsizeof(entry)+sys.getsizeof(y)+sys.getsizeof(masks)+sum(map(sys.getsizeof, masks))
    return Gate(samples, lines, size)
