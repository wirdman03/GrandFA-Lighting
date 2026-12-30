"""Géométrie des mouvements du pupitre, indépendante de Tk et des pilotes."""
from dataclasses import replace
from math import cos, hypot, sin, tau

if __package__:
    from . import effect_catalog as fx
else:
    import effect_catalog as fx


DIRECT = {"orbit": "orbit_back", "eight": "eight_back", "east": "west",
          "east_mirror": "west_mirror"}
PAIRS = {**DIRECT, **{b: a for a, b in DIRECT.items()}}
EDITOR_MODELS = {"Cercle": "orbit", "Cercle inverse": "orbit_back"}


def counterpart(item):
    """Changer de tracé sans changer la collection ou le groupe X."""
    fields = item.key.split(".")
    if len(fields) < 2 or fields[1] not in PAIRS:
        return None
    fields[1] = PAIRS[fields[1]]
    other = fx.BY_KEY.get(".".join(fields))
    if other and (other.attrs, other.groups, other.mode) == (item.attrs, item.groups, item.mode):
        return other
    return None


def centred_axes(plan):
    """Conserver les excursions et le temps autour du point de base de chaque lyre."""
    if plan.item.family != "position" or plan.item.relative or not plan.linear:
        raise ValueError("Le tracé relatif demande des axes Position et des phases régulières.")
    return tuple(replace(a, relative=True,
                         steps=tuple(s._replace(level=s.level-32768) for s in a.steps))
                 for a in plan.axes)


def editor_points(name, relative):
    plan = fx.build("shape."+EDITOR_MODELS[name], 1, period_ms=4000)
    pan, tilt = centred_axes(plan) if relative else plan.axes
    return tuple((a.level, b.level, a.hold, a.fade, a.shape)
                 for a, b in zip(pan.steps, tilt.steps, strict=True))


def diameter_points(start, end, period, relative, inverse=False):
    """Passer par les deux extrémités d’un diamètre. Refuser toute saturation."""
    x, y = start
    a, b = end
    if start == end or period < 48:
        raise ValueError("Deux positions distinctes et un tour de 48 ms minimum sont nécessaires.")
    ox, oy, dx, dy = (x+a)/2, (y+b)/2, (x-a)/2, (y-b)/2
    low = -65535 if relative else 0
    radius = hypot(dx, dy)
    if any(c-radius < low or c+radius > 65535 for c in (ox, oy)):
        raise ValueError("Cercle hors course · Rapproche les points ou recentre-les.")
    rows = []
    for i in range(48):
        theta = (-1 if inverse else 1)*tau*i/48
        pan = round(ox+dx*cos(theta)-dy*sin(theta))
        tilt = round(oy+dy*cos(theta)+dx*sin(theta))
        duration = ((i+1)*period+24)//48 - (i*period+24)//48
        rows.append((pan, tilt, 0, duration, "LIN"))
    return tuple(rows)


def project(rect, pan=32768, tilt=32768, zoom=1):
    """Même échelle sur les deux axes. Pan vers la droite et Tilt vers le haut."""
    x, y, r, b = rect
    extent = min(r-x, b-y)*zoom/65535
    return ((x+r)*.5+(pan-32767.5)*extent,
            (y+b)*.5-(tilt-32767.5)*extent)


def arrow(path, size):
    """Chevron tangent au tracé. Ignorer un maintien et les cases minuscules."""
    if size < 2:
        return ()
    for (x, y), (a, b) in zip(path[4:], path[6:]):
        n = hypot(a-x, b-y)
        if n >= 1:
            u, v = (a-x)*size/n, (b-y)*size/n
            return (a-u-.6*v, b-v+.6*u, a, b, a-u+.6*v, b-v-.6*u)
    return ()
