"""CIE 1931 xy sur un triplet sRGB de référence, sans profil photométrique."""
from functools import lru_cache
import math
from typing import NamedTuple

if __package__:
    from .surface_paint import BLACK, DARK, KEY, BAR, LINE, WHITE, SOFT, DIM, YELLOW, RED
else:
    from surface_paint import BLACK, DARK, KEY, BAR, LINE, WHITE, SOFT, DIM, YELLOW, RED


MAX = 65535
BACKGROUND = "#000000"
XMAX, YMAX = .8, .9
D65 = (.3127, .3290)
PRIMARIES = ((.64, .33), (.30, .60), (.15, .06))
AXES = ("x", "y", "B")
CONTROLS = ("color:cie:xy", "color:cie:x", "color:cie:y", "color:cie:B")
OUTSIDE = "Hors gamut sRGB · aucun envoi"
OVER = "B > 100 % · abaisser B"
NO_QUALITY = "Q indisponible · émetteurs non calibrés"


class Point(NamedTuple):
    x: float
    y: float
    b: float


# Primaries, white and transfer functions, https://www.w3.org/TR/css-color-4/#predefined-sRGB
# Barycentric weights are fractions of X+Y+Z, not of Y or of DMX channel levels.
def _weights(x, y):
    (rx, ry), (gx, gy), (bx, by) = PRIMARIES
    area = (gy-by)*(rx-bx) + (bx-gx)*(ry-by)
    red = ((gy-by)*(x-bx) + (bx-gx)*(y-by)) / area
    green = ((by-ry)*(x-bx) + (rx-bx)*(y-by)) / area
    return red, green, 1-red-green


WHITE_WEIGHTS = _weights(*D65)
Y_MIN = min(w*y / D65[1] for w, (_, y) in zip(WHITE_WEIGHTS, PRIMARIES))


def _linear(v):
    return v / 12.92 if v <= .04045 else ((v+.055)/1.055)**2.4


def _encoded(v):
    return 12.92*v if v <= .0031308 else 1.055*v**(1/2.4) - .055


def coordinates(rgb, constant=False, linear=False, black=D65):
    """B is normalized channel maximum, or relative Y at constant brightness.

    Black has no chromaticity. Its local aiming point carries no light.
    """
    channels = tuple(c / MAX for c in rgb)
    amounts = [w*(c if linear else _linear(c)) for c, w in zip(channels, WHITE_WEIGHTS)]
    total = sum(amounts)
    if not total:
        return Point(*black, 0.)
    x = sum(u*a for (u, _), a in zip(PRIMARIES, amounts)) / total
    y = sum(v*a for (_, v), a in zip(PRIMARIES, amounts)) / total
    b = max(channels)
    if constant:
        b = y * total / (D65[1] * Y_MIN)
        # A mix just written at 100% may round up by a fraction of a code.
        if 1 < b <= 1 + 1 / (MAX * Y_MIN):
            b = 1.
    return Point(x, y, b)


def in_gamut(x, y):
    return math.isfinite(x) and math.isfinite(y) and min(_weights(x, y)) >= -1e-12


def mix(point, constant=False, linear=False):
    """Refuse unreachable targets. No nearest-color projection on an edit."""
    x, y, b = point
    if not in_gamut(x, y):
        raise ValueError(OUTSIDE)
    if not 0 <= b <= 1:
        raise ValueError(OVER if b > 1 else "Luminosité incorrecte")
    levels = [max(0., a/w) for a, w in zip(_weights(x, y), WHITE_WEIGHTS)]
    if constant:
        factor = b * Y_MIN * D65[1] / y
    else:
        factor = (b if linear else _linear(b)) / max(levels)
    rgb = [min(1., c * factor) for c in levels]
    return tuple(round(MAX * (c if linear else _encoded(c))) for c in rgb)


def change(origin, axis, value):
    if axis == "x":
        return origin._replace(x=value)
    if axis == "y":
        return origin._replace(y=value)
    if axis == "B":
        return origin._replace(b=value)
    raise ValueError(NO_QUALITY)


def aim(origin, key, u, v):
    if key == "color:cie:xy":
        return Point(u*XMAX, (1-v)*YMAX, origin.b)
    axis = key.rsplit(":", 1)[-1]
    return change(origin, axis, (1-v) * {"x": XMAX, "y": YMAX, "B": 1.}[axis])


# Original schematic outline. Only the white triangle is used for hit testing.
# CIE 1931 2° locus reference https://doi.org/10.25039/CIE.DS.mifmy4x4
def _outline():
    x, y = .174, .005
    points = [(x, y)]
    for a, b, c, d, e, f in (
            (.157, .015, .129, .060, .091, .133),
            (.038, .246, .004, .438, .004, .59),
            (.004, .735, .034, .834, .074, .834),
            (.144, .834, .275, .718, .373, .625),
            (.496, .504, .650, .350, .735, .265)):
        for i in range(1, 13):
            t = i/12
            s = 1-t
            points.append((s**3*x + 3*s*s*t*a + 3*s*t*t*c + t**3*e,
                           s**3*y + 3*s*s*t*b + 3*s*t*t*d + t**3*f))
        x, y = e, f
    return (*points, points[0])


OUTLINE = _outline()


@lru_cache(maxsize=3)
def field(width, height):
    """Small cached PPM. The display always uses sRGB encoding, at peak level.

    Out-of-triangle hues are muted and hatched for orientation only.
    """
    lut = [round(_encoded(i/1024)*255) for i in range(1025)]
    dark = bytes.fromhex(BACKGROUND[1:])
    data = bytearray(f"P6\n{width} {height}\n255\n".encode("ascii"))
    wr, wg, wb = WHITE_WEIGHTS
    for j in range(height):
        y = YMAX * (1 - j/(height-1))
        edges = [(e-x)*(y-v)/(f-v)+x for (x, v), (e, f) in zip(OUTLINE, OUTLINE[1:])
                 if min(v, f) <= y < max(v, f)]
        if len(edges) != 2:
            data.extend(dark*width)
            continue
        left = math.ceil(min(edges)*(width-1)/XMAX)
        right = math.floor(max(edges)*(width-1)/XMAX)
        data.extend(dark*left)
        for i in range(left, right+1):
            a, b, c = _weights(i*XMAX/(width-1), y)
            red, green, blue = a/wr, b/wg, c/wb
            gain = 1024 / max(red, green, blue)
            r = lut[max(0, round(red*gain))]
            g = lut[max(0, round(green*gain))]
            z = lut[max(0, round(blue*gain))]
            if min(a, b, c) < -1e-12:
                # Shading is purely visual, not a conversion of the target.
                k = 3 if (i+j) % 7 < 2 else 5
                r, g, z = 12+k*r//8, 12+k*g//8, 15+k*z//8
            data.extend((r, g, z))
        data.extend(dark*(width-right-1))
    return bytes(data)


def _diagram(p, box, point, image):
    a, t, r, b = box
    s = p.scale
    ticks = min(r-a, b-t) > 154*s
    pad = round(23*s if ticks else 6*s)
    height = int(min(b-t-pad-6, (r-a-pad-6)*YMAX/XMAX))
    width = round(height*XMAX/YMAX)
    if min(width, height) < 20:
        return
    x = round((a+r-width+pad-5)/2)
    y = round((t+b-height-pad+5)/2)
    right, base = x+width-1, y+height-1

    def px(u, v):
        return x+(width-1)*u/XMAX, base-(height-1)*v/YMAX

    p._put("image", (x,y), image=image("cie",width,height), anchor="nw")
    if ticks:
        for i in range(5):
            pos = i/5
            u, v = px(pos,pos)
            p.line(x-3,v,x,v,color=SOFT)
            p.line(u,base,u,base+3,color=SOFT)
            if i < 4 or v-y >= max(12, 13*s):
                p.txt(x-5,v,f"{pos:.1f}",SOFT,11,"e")
            if 0 < i < 4:
                p.txt(u,base+5,f"{pos:.1f}",SOFT,11,"n")
        p.txt(right,base+5,"x",WHITE,11,"ne",True)
        p.txt(x-5,y,"y",WHITE,11,"e",True)
        p.line(x,y,x,base,right,base,color=DIM)
    p.line(*(n for pair in OUTLINE for n in px(*pair)),color="#888891")
    triangle = [n for pair in (*PRIMARIES, PRIMARIES[0]) for n in px(*pair)]
    p.line(*triangle,color="#252528",w=2.5)
    p.line(*triangle,color=WHITE,w=1.3)
    if ticks:
        for (u, v), label, anchor in zip(PRIMARIES, "RGB", ("w", "s", "e")):
            i, j = px(u,v)
            p.txt(i,j,label,WHITE,11,anchor,True)
    wx, wy = px(*D65)
    p.line(wx-3,wy,wx+3,wy,color=BLACK)
    p.line(wx,wy-3,wx,wy+3,color=BLACK)
    if min(width, height) > 205*s:
        p.txt(wx-6,wy-6,"D65",BLACK,11,"se",True)
    if point:
        u, v = px(point.x, point.y)
        tint = WHITE if in_gamut(point.x, point.y) else RED
        radius = max(3., min(6*s, width*.05))
        p.line(x,v,u,v,u,base,color="#23232c")
        p.circle(u,v,radius,stroke=BLACK,w=4)
        p.circle(u,v,radius,stroke=tint,w=2)
        p.circle(u,v,1,BLACK,tint)
        p.region("color:cie:xy",(x,y,right,base),
                 "CIE xy · Triangle sRGB de référence · Hors triangle, aucun envoi")


def _faders(p, box, point, drag, inset):
    x, top, r, b = box
    s = p.scale
    # B can exceed 100% in constant-Y mode. Reserve that space up front so a
    # different readout never moves a fader during the operator's gesture.
    step = (r-x)/3
    extra = min(step*.2, max(0., p.face(10).measure(">100%")+4-step))
    step -= extra/2
    cap = min(24*s,(b-top)*.21)
    start, end = top+cap, b-cap
    margin = inset(end-start)
    hi, lo = start+margin, end-margin
    for i, axis in enumerate(AXES):
        l, z = x+i*step, r if axis == "B" else x+(i+1)*step
        w = z-l
        mid, half = (l+z)/2, w*.24
        key = "color:cie:"+axis
        enabled = point is not None
        active = drag and drag.key == key
        tint = YELLOW if active else WHITE if enabled else DIM
        p.bevel(l+1,top,z-1,b,DARK,3,LINE if enabled else KEY)
        p.txt(mid,top+cap/2,axis,tint,14,bold=True)
        p.box(mid-half,hi-1,mid+half,lo+1,BLACK)
        text = "—"
        if enabled:
            value = point[AXES.index(axis)]
            limit = {"x":XMAX,"y":YMAX,"B":1.}[axis]
            steps = min(40,max(4,int(lo-hi)))
            for k in range(steps):
                f = 1-k/(steps-1)
                if axis == "B":
                    sample = (round(f*255),)*3
                else:
                    test = change(point._replace(b=1.),axis,f*limit)
                    if not in_gamut(test.x,test.y):
                        continue
                    sample = tuple(round(n/257) for n in mix(test))
                p.box(mid-half,hi+(lo-hi)*k/steps,mid+half,hi+(lo-hi)*(k+1)/steps,
                      "#%02x%02x%02x" % sample)
            if (axis == "B" and value > 1) or (axis != "B" and not in_gamut(point.x,point.y)):
                tint = RED
            pos = lo-(lo-hi)*min(1.,value/limit)
            p.bevel(l+w*.14,pos-5*s,z-w*.14,pos+5*s,BAR,2,BLACK)
            p.line(l+w*.18,pos,z-w*.18,pos,color=tint,w=2)
            text = f"{value:.3f}" if axis != "B" else f"{value*100:.0f}%"
            if w < 50*s and axis != "B":
                text = text.removeprefix("0")
            if w < 58*s and value > 1:
                text = ">100%"
            hint = "Luminosité du mélange" if axis=="B" else "Coordonnée CIE "+axis
            p.region(key,(l+1,start,z-1,end),hint+" · relâcher pour appliquer")
        size = 12
        if text == ">100%" and p.face(size).measure(text) > w-3:
            size = 10
            if p.face(size).measure(text) > w-3:
                text = "!"
        p.txt(mid,b-cap/2,text,tint,size,width=w-3)


def draw(p, box, point, constant, linear, drag, image, inset, *, white=False, show_constant=True, show_space=True):
    """Keep the entire height for xy and return the independent W slider's box."""
    a, t, r, b = box
    w, h, s = r-a, b-t, p.scale
    count = 4 if white else 3
    font = p.face(12)
    # On a wide cell reserve about two thirds for the chart. Keep the tick
    # units identical even in a short row and never crop the gamut to fill it.
    faders = count * max(36*s, font.measure("100%")+6)
    settings = max(font.measure("Constant Brightness"), font.measure("Color Space · sRGB"))+7
    room = min(w*.59, max(min(w*.36,228*s), faders, min(w*.42, settings+35*s)))
    left = r-room
    _diagram(p, (a,t,left,b), point, image)

    # La case Q décrit une limite du modèle, sans suggérer un niveau modifiable.
    side = r-min(35*s,room*.19)
    bar = min(28*s,max(17,h*.19))
    stacked = show_constant and show_space and (h >= 165*s or
               (h >= 106*s and side-left < font.measure("Const BLinear sRGB")+20))
    if not (show_constant and show_space):
        button = space_box = (left,t,side,t+bar)
    elif stacked:
        button = (left,t,side,t+bar)
        space_box = (left,t+bar,side,t+2*bar)
    else:
        split = left+(side-left)*.45
        button = (left,t,split,t+bar)
        space_box = (split,t,side,t+bar)
    label = "Constant Brightness" if font.measure("Constant Brightness") <= button[2]-left-7 else "Const B"
    if font.measure(label) > button[2]-left-7:
        label = "B fixe"
    space = "Linear sRGB" if linear else "sRGB"
    if font.measure("Color Space · "+space) <= side-space_box[0]-7:
        space = "Color Space · "+space
    elif linear and font.measure(space) > side-space_box[0]-7:
        space = "Lin."
    if show_constant:
        p.button(button,"color:cie:constant",label,constant,size=12,
                 tip="Constant Brightness · Y de référence limité à la primaire la moins lumineuse")
    if show_space:
        p.button(space_box,"color:cie:space",space,linear,size=12,
                 tip="Color Space · sRGB ou sRGB linéaire · D65 théorique, sans calibration")
    top = space_box[3]
    if not (show_constant or show_space):
        top = t
    elif stacked:
        p.bevel(side+1,t+1,r-1,top-1,KEY,3)
        p.txt((side+r)/2,t+bar*.55,"Q",SOFT,13)
        p.txt((side+r)/2,t+bar*1.45,"—",DIM,12)
        p.region("color:cie:quality",(side,t,r,top),NO_QUALITY)
    else:
        p.button((side,t,r,top),"color:cie:quality","Q",fg=DIM,size=13,tip=NO_QUALITY)
    end = r-room/count if white else r
    _faders(p,(left,top+2,end,b),point,drag,inset)
    if white:
        return end, top+2, r, b
