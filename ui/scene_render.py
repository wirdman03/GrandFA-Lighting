"""Géométrie du plateau et accumulation additive des rayons, sans dépendance graphique."""
from bisect import bisect_left, bisect_right
import math
from typing import NamedTuple

if __package__:
    from . import profiles, scene_masks
else:
    import profiles
    import scene_masks

FLOOR = ((-8, -5, 0), (8, -5, 0), (8, 5, 0), (-8, 5, 0))
ROOM = tuple((x, y, z) for x, y, _ in FLOOR for z in (0, 7.4))
RING = tuple((math.cos(math.tau*i/24), math.sin(math.tau*i/24)) for i in range(24))
OUTLINE = tuple((math.cos(math.tau*i/96), math.sin(math.tau*i/96)) for i in range(96))
MAX_SLOPE = math.tan(math.radians(30))
ANGLE_EPS = 1e-10  # Degrés, comme le contrôle de montage MVR à 45°.


class Camera:
    """La caméra orbite autour du plateau. Les longueurs du repère restent en mètres."""
    def __init__(self, width, height, yaw, pitch, zoom, ortho=False, offset=(0, 0), fit=False):
        self.width, self.height = width, height
        self.ortho = ortho
        self.cx, self.cy = width/2, height/2
        self.c, self.s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        self.cp, self.sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
        self.focal = min(width*1.12, height*1.52) * zoom
        if fit:
            self.focal = 1
            x, y, _ = zip(*(self.project(p) for p in ROOM))
            fx = max(1, width-68) / (max(x)-min(x))
            fy = max(1, height-78) / (max(y)-min(y))
            base = min(fx, fy)
            self.focal = base*zoom
            self.cx += (width-min(x)-max(x)) * self.focal/2
            self.cy += (height-min(y)-max(y)) * self.focal/2
        self.cx += offset[0]*width
        self.cy += offset[1]*height
        self.key = (width, height, yaw, pitch, zoom, ortho, offset, fit)

    def project(self, point):
        x, y, z = point
        z -= 2.6
        forward = self.c*y - self.s*x
        depth = 24 + forward*self.cp - z*self.sp
        if depth <= 0:
            raise ValueError("Point derrière la caméra.")
        scale = self.focal / (24 if self.ortho else depth)
        return (self.cx + (self.c*x+self.s*y)*scale,
                self.cy - (forward*self.sp+z*self.cp)*scale, depth)

    def flat(self, points):
        return [value for point in points for value in self.project(point)[:2]]

    def density(self, depth):
        return self.focal / (24 if self.ortho else depth)

    def plane(self, pixel_y):
        """Profondeur horizontale et échelle d'une ligne de pixels sur Z=0."""
        q = (self.cy-pixel_y)/self.focal
        if self.ortho:
            if self.sp <= 0:
                return None
            return (24*q+2.6*self.cp)/self.sp, self.focal/24
        denominator = self.sp-q*self.cp
        if denominator <= 0:
            return None
        forward = (q*(24+2.6*self.sp)+2.6*self.cp)/denominator
        return forward, self.density(24+self.cp*forward+2.6*self.sp)

    def floor(self, pixel_x, pixel_y):
        """Position visée sur le plateau. La vue de face n'a pas de sol cliquable."""
        row = self.plane(pixel_y)
        if row is None:
            return None
        forward, density = row
        right = (pixel_x-self.cx)/density
        x = self.c*right-self.s*forward
        y = self.s*right+self.c*forward
        if abs(x) > 8+1e-10 or abs(y) > 5+1e-10:
            return None
        return max(-8, min(8, x)), max(-5, min(5, y)), 0


def anchored(offset, scale, x, y, w, h):
    """Décaler le centre pour que le point visé reste sous le pointeur au zoom."""
    return tuple((pixel/size-.5)*(1-scale) + scale*shift
                 for pixel, size, shift in zip((x, y), (w, h), offset))


def optics(values):
    dim, r, g, b = profiles.light(values)
    warm, cool = values.get("CTO", 0)/65535, values.get("CTB", 0)/65535
    channels = (r*(1-.5*cool), g*(1-.23*warm)*(1-.15*cool), b*(1-.59*warm))
    rgb = tuple(round(v*dim/255) for v in channels)
    pan = values["PAN"] * 270 / 65535 - 135 if "PAN" in values else 0
    return rgb, pan


def sample(frame, fixture):
    return optics(profiles.decode(frame, fixture))


def tilt_edge(degrees):
    """Ramener à la butée le seul résidu de calcul qui la dépasse."""
    return math.copysign(55., degrees) if 55 < abs(degrees) <= 55+ANGLE_EPS else degrees


def _default_ray(pose, values):
    tilt = pose[4]
    if "TILT" in values:
        tilt = pose[4] + values["TILT"] * 70 / 65535 - 35
    zoom = .45 + 1.35 * values["ZOOM"] / 65535 if "ZOOM" in values else 1
    return tilt_edge(tilt), zoom


def optical_pose(pose, values):
    tilt, zoom = _default_ray(pose, values)
    return (*pose[:4], max(-55, min(55, tilt))), zoom


class Light(NamedTuple):
    pose: tuple
    rgb: tuple
    pan: float
    slope: float
    focus: float
    frost: float
    gobos: tuple = ()
    limits: tuple = ()

    @property
    def angle(self):
        return 2*math.degrees(math.atan(self.slope))

    @property
    def axis(self):
        return aim(self.pose, self.pan)

    @property
    def ellipse(self):
        return section(self.pose, self.pan, self.slope)

    @property
    def gain(self):
        """Atténuation indicative selon la surface projetée à ouverture constante."""
        sa = math.sin(math.radians(self.pose[4]))
        scale = 1-(1+self.slope**2)*sa**2
        return min(1, 5/self.pose[2])*scale**.75/(1+.6*self.frost)


def light(pose, values, gobos=False, model=None):
    rgb, pan = optics(values)
    limits = ()
    if model is None or not values:
        tilt, zoom = _default_ray(pose, values)
        slope = .16*zoom
    else:
        pan, tilt, slope = model.ray(pose, values)
    if abs(tilt) > 55:
        limits = ("tilt",)
    pose = (*pose[:4], max(-55, min(55, tilt)))
    iris = 1-.8*values.get("IRIS", 0)/65535
    frost = values.get("FROST", 0)/65535
    focus = values.get("FOCUS", 0)/65535
    # Même après diffusion, tous les rayons gardent au moins 5° sous l'horizon.
    slope = slope*iris*(1+.45*frost)
    if slope > MAX_SLOPE:
        limits += ("ouverture",)
        slope = MAX_SLOPE
    masks = scene_masks.wheels(values) if gobos else ()
    return Light(pose, rgb, pan, slope, focus, frost, masks, limits)


def floor_edge(point):
    """Une intersection sur le bord doit rester sur le plateau malgré sin(π)."""
    return tuple(math.copysign(b, v) if b < abs(v) < b+1e-14 else v
                 for v, b in zip(point, (8, 5)))


def aim(pose, pan):
    x, y, z, azimuth, tilt = pose
    theta = math.radians(azimuth + pan)
    distance = z * math.tan(math.radians(tilt))
    target = x + math.sin(theta)*distance, y - math.cos(theta)*distance
    return (*floor_edge(target), 0)


def circle_sector(a, b):
    """Aire orientée double entre un segment, le centre et le disque unité."""
    x, y = a
    dx, dy = b[0]-x, b[1]-y
    length2 = dx*dx+dy*dy
    if not length2:
        return 0.
    cross = x*dy-y*dx
    disc = length2-cross*cross
    if disc <= 0:
        return math.atan2(cross, x*b[0]+y*b[1])
    q, d = -(x*dx+y*dy), math.sqrt(disc)
    start = max(0., (q-d)/length2)
    end = min(1., (q+d)/length2)
    if start >= end:
        return math.atan2(cross, x*b[0]+y*b[1])
    result = cross*(end-start)
    if start > 0:
        result += math.atan2(cross*start, x*(x+dx*start)+y*(y+dy*start))
    if end < 1:
        result += math.atan2(cross*(1-end), b[0]*(x+dx*end)+b[1]*(y+dy*end))
    return result


class Ellipse(NamedTuple):
    """Section au sol du cône. Le centre géométrique peut être décalé de l'axe."""
    x: float
    y: float
    major: float
    minor: float
    s: float
    c: float

    @property
    def area(self):
        return math.pi*self.major*self.minor

    @property
    def extents(self):
        return math.hypot(self.minor*self.c, self.major*self.s), math.hypot(self.minor*self.s, self.major*self.c)

    def local(self, point):
        dx, dy = point[0]-self.x, point[1]-self.y
        return (self.c*dx+self.s*dy)/self.minor, (self.s*dx-self.c*dy)/self.major

    def distance2(self, point):
        u, v = self.local(point)
        return u*u+v*v

    def coverage(self):
        """Fraction d'aire du cône sur le plateau, indépendante des pixels et de sa couleur."""
        dx, dy = self.extents
        if abs(self.x)+dx <= 8 and abs(self.y)+dy <= 5:
            return 1.
        if abs(self.x)-dx >= 8 or abs(self.y)-dy >= 5:
            return 0.
        points = [self.local(p) for p in FLOOR]
        ratio = abs(math.fsum(circle_sector(points[i-1], point) for i, point in enumerate(points)))/math.tau
        return 0. if ratio < 1e-12 else 1. if ratio > 1-1e-12 else ratio

    def contour(self):
        """Contour pour le trait de sélection uniquement, enrichi aux intersections des bords."""
        ux, uy = self.minor*self.c, self.minor*self.s
        vx, vy = self.major*self.s, -self.major*self.c
        ring = list(OUTLINE)
        for center, u, v, half in ((self.x, ux, vx, 8), (self.y, uy, vy, 5)):
            radius = math.hypot(u, v)
            for edge in (-half, half):
                delta = (edge-center)/radius
                if abs(delta) < 1:
                    mid, da = math.atan2(v, u), math.acos(delta)
                    for angle in (mid-da, mid, mid+da):
                        ring.append((math.cos(angle), math.sin(angle)))
        if len(ring) > len(OUTLINE):
            ring.sort(key=lambda p: math.atan2(p[1], p[0]))
        return clip_floor([(self.x+ux*u+vx*v, self.y+uy*u+vy*v, 0) for u, v in ring])


def section(pose, pan, slope):
    """Résoudre le cône sur Z=0 par complétion du carré dans le plan d'inclinaison."""
    x, y, z, azimuth, tilt = pose
    theta, alpha = math.radians(azimuth+pan), math.radians(tilt)
    s, c, sa, ca = math.sin(theta), math.cos(theta), math.sin(alpha), math.cos(alpha)
    if not 0 < slope or ca <= abs(sa*slope):
        raise ValueError("Le cône doit être entièrement dirigé vers le sol.")
    a = ca*ca-(slope*sa)**2
    forward = z*ca*sa*(1+slope*slope)/a
    return Ellipse(x+s*forward, y-c*forward, z*slope/a, z*slope/math.sqrt(a), s, c)


def footprint(pose, pan, radius):
    """Intersection des génératrices avec Z=0 avant écrêtage au plateau."""
    x, y, z, azimuth, tilt = pose
    theta, alpha = math.radians(azimuth + pan), math.radians(tilt)
    s, c = math.sin(theta), math.cos(theta)
    sa, ca = math.sin(alpha), math.cos(alpha)
    if not 0 < radius or ca <= abs(sa*radius):
        raise ValueError("Le cône doit être entièrement dirigé vers le sol.")
    points = []
    for left, up in RING:
        u, v = radius*left, radius*up
        length = z / (ca - sa*v)
        points.append((x + length * (s*(sa+ca*v) + c*u),
                       y + length * (-c*(sa+ca*v) + s*u), 0))
    return points


def inside(p):
    return -8 <= p[0] <= 8 and -5 <= p[1] <= 5


def clip_floor(points):
    """Sutherland-Hodgman. Les plans de coupe verticaux conservent la cote Z."""
    for axis, sign, edge in ((0, 1, 8), (0, -1, 8), (1, 1, 5), (1, -1, 5)):
        if not points:
            break
        result = []
        a = points[-1]
        for b in points:
            valid = sign*b[axis] <= edge
            if valid != (sign*a[axis] <= edge):
                t = (sign*edge - a[axis]) / (b[axis] - a[axis])
                p = [x+t*(y-x) for x, y in zip(a, b)]
                p[axis] = sign*edge
                result.append(tuple(p))
            if valid:
                result.append(b)
            a = b
        points = result
    return points


def last_inside(start, end):
    t = 1
    for x, target, limit in zip(start, end, (8, 5)):
        if abs(target) > limit:
            t = min(t, (math.copysign(limit, target)-x)/(target-x))
    return tuple(x+t*(y-x) for x, y in zip(start, end))


def hull(points):
    """Enveloppe convexe projetée du volume, y compris si la caméra regarde dans l’axe."""
    ordered = sorted(set(points))
    if len(ordered) < 3:
        return ordered

    def half(sequence):
        result = []
        for x, y in sequence:
            while len(result) >= 2:
                ax, ay = result[-2]
                bx, by = result[-1]
                if (bx-ax)*(y-ay) > (by-ay)*(x-ax):
                    break
                result.pop()
            result.append((x, y))
        return result[:-1]

    return half(ordered)+half(reversed(ordered))


def spans(points, width, height):
    """Tranches horizontales d'un polygone convexe. Test au centre du pixel."""
    if len(points) < 3:
        return ()
    ys = [p[1] for p in points]
    top = max(0, math.ceil(min(ys)-.5))
    bottom = min(height, math.ceil(max(ys)-.5))
    if bottom <= top:
        return ()
    left = [None]*(bottom-top)
    result = []
    previous = points[-1]
    for current in points:
        (ax, ay), (bx, by) = (previous, current) if previous[1] < current[1] else (current, previous)
        previous = current
        lo = max(top, math.ceil(ay-.5))
        hi = min(bottom, math.ceil(by-.5))
        if lo >= hi:
            continue
        slope = (bx-ax)/(by-ay)
        x = ax+(lo+.5-ay)*slope
        for y in range(lo, hi):
            edge = math.ceil(x-.5)
            x += slope
            other = left[y-top]
            if other is None:
                left[y-top] = edge
                continue
            x0, x1 = (edge, other) if edge < other else (other, edge)
            if x0 < 0:
                x0 = 0
            if x1 > width:
                x1 = width
            if x0 < x1:
                result.append((y, x0*48, x1-x0))
    return tuple(result)


def packed(rgb):
    return rgb[0] | (rgb[1] << 16) | (rgb[2] << 32)


_CLIP = bytes([0] + [255]*255)


def pixels(rows, width):
    """Seize bits par composante. Les contributions de 32 appareils s’additionnent sans retenue."""
    raw = b"".join(row.to_bytes(width*6, "little") for row in rows)
    low, high = raw[::2], raw[1::2]
    if high.count(0) == len(high):
        return low
    return (int.from_bytes(low, "little") | int.from_bytes(high.translate(_CLIP), "little")).to_bytes(
        len(low), "little")


def sampling(camera, spots, fast, emitters=()):
    """Limiter aussi le travail des plages très superposées après un zoom."""
    w, h = camera.width, camera.height
    budget = 165000 if fast else 640000
    area = cut_lines = cut_area = 0.
    for i, (_, ellipse) in enumerate(spots):
        dx, dy = ellipse.extents
        x0, x1 = max(-8, ellipse.x-dx), min(8, ellipse.x+dx)
        y0, y1 = max(-5, ellipse.y-dy), min(5, ellipse.y+dy)
        if x0 >= x1 or y0 >= y1:
            continue
        xs, ys, _ = zip(*(camera.project((x, y, 0)) for x in (x0, x1) for y in (y0, y1)))
        visible_width = max(0, min(w, max(xs))-max(0, min(xs)))
        visible_height = max(0, min(h, max(ys))-max(0, min(ys)))
        area += visible_width*visible_height
        if visible_width and emitters and emitters[i].gobos:
            # Les découpes traitent des tranches par ouverture et des mots
            # binaires dont la longueur peut atteindre toute la largeur.
            cut_lines += visible_height*sum(len(scene_masks.CUTS[m.sector]) for m in emitters[i].gobos)
            cut_area += w*visible_height
    overlap = 590000 if fast else 1400000
    work = max(w*h/budget, area/overlap, cut_area/(1_200_000 if fast else 2_700_000))
    return max(1, math.ceil(math.sqrt(work)), math.ceil(cut_lines/(28_000 if fast else 65_000)),
               math.ceil(w/1440), math.ceil(h/1024))


class Viewport:
    """Rendu logiciel borné à la page visible. Une seule génération de géométrie est retenue."""
    def __init__(self, camera, step=1):
        self.cam = camera
        self.step = step
        self.width = math.ceil(camera.width/step)
        self.height = math.ceil(camera.height/step)
        self.masks = [0]
        for _ in range(self.width):
            self.masks.append((self.masks[-1] << 48) + 1)
        self.room = [packed((8, 14, 22))*self.masks[-1]]*self.height
        self.cache = {}
        self.gates = {}
        self.gate_bytes = 0
        self.simplified = False
        ground = self.raster(FLOOR)
        self.paint(self.room, ground, (12, 21, 29))
        self.floor_rows = []
        for y, shift, length in ground:
            coords = camera.plane((y+.5)*step)
            if coords is not None:
                forward, density = coords
                left = shift//48
                self.floor_rows.append((forward, y, density/step, left, left+length))
        self.floor_rows.sort()
        self.depths = [item[0] for item in self.floor_rows]
        for axis, limit, length in ((0, 8, 5), (1, 5, 8)):
            for i in range(-limit+1, limit):
                a, b = (self.project((i, n, 0) if axis == 0 else (n, i, 0)) for n in (-length, length))
                dx, dy = b[0]-a[0], b[1]-a[1]
                distance = math.hypot(dx, dy)
                if distance < 1 or self.cam.ortho and self.cam.sp == 0:
                    continue
                k = (.53 if i else .76)/distance
                quad = [(x+s*k*dy, y-s*k*dx) for (x, y), s in ((a, 1), (b, 1), (b, -1), (a, -1))]
                self.paint(self.room, spans(quad, self.width, self.height),
                           (8, 12, 15) if i else (23, 30, 34))

    def project(self, point):
        x, y, _ = self.cam.project(point)
        return x/self.step, y/self.step

    def raster(self, points):
        return spans([self.project(p) for p in points], self.width, self.height)

    def paint(self, rows, strips, rgb):
        color = packed(rgb)
        if color:
            masks = self.masks
            last_shift = last_n = -1
            for y, shift, n in strips:
                if shift != last_shift or n != last_n:
                    run = color*masks[n] << shift
                    last_shift, last_n = shift, n
                rows[y] += run

    def ground_mask(self, ellipse):
        """Intersection analytique ellipse / ligne de sol, au centre de chaque pixel."""
        cam = self.cam
        x = cam.c*ellipse.x+cam.s*ellipse.y
        y = cam.c*ellipse.y-cam.s*ellipse.x
        # Grand axe dans les coordonnées horizontales de la caméra.
        p = cam.c*ellipse.s-cam.s*ellipse.c
        q = -cam.c*ellipse.c-cam.s*ellipse.s
        delta = ellipse.major**2-ellipse.minor**2
        ry2 = ellipse.minor**2+delta*q*q
        ry = math.sqrt(ry2)
        slope = delta*p*q/ry2
        width = ellipse.major*ellipse.minor/ry
        center = cam.cx/self.step-.5
        lo = bisect_left(self.depths, y-ry)
        hi = bisect_right(self.depths, y+ry)
        result = []
        for index in range(lo, hi):
            forward, row, density, left, right = self.floor_rows[index]
            dy = forward-y
            mid = center+(x+dy*slope)*density
            half = width*math.sqrt(max(0., 1-dy*dy/ry2))*density
            a, b = max(left, math.ceil(mid-half)), min(right, math.ceil(mid+half))
            if a < b:
                result.append((row, a*48, b-a))
        return tuple(result)

    def shapes(self, emitter, shafts, layers):
        """Les volumes s'arrêtent aux côtés du plateau. Le sol a ses propres courbes."""
        origin = emitter.pose[:3]
        source = self.project(origin)
        spot = tuple(self.ground_mask(section(emitter.pose, emitter.pan, emitter.slope*i/layers))
                     for i in range(layers, 0, -1))
        beam = []
        if not shafts:
            return beam, spot
        bands = min(9, max(3, layers//4))
        for step in range(bands, 0, -1):
            ring = footprint(emitter.pose, emitter.pan, emitter.slope*step/bands)
            on_floor = all(map(inside, ring))
            footprint_points = ring if on_floor else clip_floor(ring)
            ground = [self.project(p) for p in footprint_points]
            edge = [source, *ground]
            if not on_floor:
                edge.extend(self.project(last_inside(origin, p)) for p in ring if not inside(p))
            beam.append(spans(hull(edge), self.width, self.height))
        return beam, spot

    def render(self, emitters, shafts=True, fast=False):
        rows = self.room.copy()
        next_cache = {}
        next_gates = {}
        gate_bytes = 0
        self.simplified = False
        lamps = [emitter for emitter in emitters if max(emitter.rgb)]
        count = len(lamps)
        masked = sum(bool(lamp.gobos) for lamp in lamps)
        if fast:
            layers = 12 if count <= 8 else 6
        elif self.step == 1:
            layers = 42 if count <= 4 else 32 if count <= 8 else 18 if count <= 16 else 12
        else:
            layers = 24 if count <= 4 else 18 if count <= 8 else 12 if count <= 16 else 6
        for emitter in lamps:
            key = (emitter.pose, emitter.pan, emitter.slope, shafts, layers)
            shapes = self.cache.get(key) or next_cache.get(key)
            if shapes is None:
                shapes = self.shapes(emitter, shafts, layers)
            next_cache[key] = shapes
            beam, spot = shapes
            softness = min(1, .87*(1-emitter.focus)+emitter.frost)
            previous = (0, 0, 0)
            for i, strips in enumerate(beam, 1):
                t = i/len(beam)
                power = .222*t*(.38+.62*t)/(1+.6*emitter.frost)
                total = tuple(round(v*power) for v in emitter.rgb)
                if total != previous:
                    self.paint(rows, strips, tuple(a-b for a, b in zip(total, previous)))
                    previous = total
            # Pénombre lissée. Arrondir le cumul évite les dérives de couleur sur les faibles niveaux.
            gain = .88*emitter.gain
            previous = (0, 0, 0)
            floor = [0]*self.height if emitter.gobos else rows
            for i, strips in enumerate(spot):
                t = min(1., (i+.5)/(len(spot)*(.22+.78*softness)))
                power = gain*t*t*(3-2*t)
                total = tuple(round(v*power) for v in emitter.rgb)
                if total != previous:
                    self.paint(floor, strips, tuple(a-b for a, b in zip(total, previous)))
                    previous = total
            if emitter.gobos and spot[0]:
                samples = scene_masks.quality(emitter, fast, masked, self.width, len(spot[0]))
                if samples == 1 and scene_masks.softness(emitter) > .001:
                    self.simplified = True
                key = (emitter.pose, emitter.pan, emitter.slope, emitter.gobos,
                       scene_masks.softness(emitter) if samples > 1 else 0, samples)
                gate = next_gates.get(key) or self.gates.get(key)
                if gate is None:
                    gate = scene_masks.gate(self, emitter, samples, clip_floor)
                gate.add(rows, floor, self.masks[-1])
                if key not in next_gates and gate_bytes+gate.size <= scene_masks.CACHE_LIMIT:
                    next_gates[key] = gate
                    gate_bytes += gate.size
        self.cache = next_cache
        self.gates = next_gates
        self.gate_bytes = gate_bytes
        return pixels(rows, self.width)
