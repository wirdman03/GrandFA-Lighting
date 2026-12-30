"""Aperçu 3D de la page SURFACE. Lecture seule, sans requête ni stockage local."""
from collections import OrderedDict
import math
import tkinter as tk
from typing import NamedTuple

if __package__:
    from . import profiles, scene3d, scene_optics, scene_render as render, surface_data
    from .surface_paint import BLACK, DARK, BAR, WHITE, SOFT, DIM, YELLOW, ORANGE, RED
else:
    import profiles
    import scene3d
    import scene_optics
    import scene_render as render
    import surface_data
    from surface_paint import BLACK, DARK, BAR, WHITE, SOFT, DIM, YELLOW, ORANGE, RED


# Yaw, pitch, orthographic. The working volume matches the full scene editor.
ANGLES = {"front": (0, 0, True), "orbit": (-23, 22, False), "top": (0, 90, True)}
LABELS = {"front": "Face", "orbit": "Orbite", "top": "Dessus"}
DECK = tuple((x, y, -.32) for x, y, _ in render.FLOOR)
EXTRA = ("A", "LIME", "UV")


class Head(NamedTuple):
    ident: int
    selected: bool
    source: str
    pose: tuple | None
    lamp: render.Light | None
    unseen_colour: bool
    codes: tuple = ()
    emitters: tuple = ()


def _head(item, mount):
    ident, address, token, pose, source, shared = mount
    mode = "CUSTOM" if "=" in token else token
    if (item.id, item.address, item.mode) != (ident, address, mode):
        return None
    layout = profiles.parse(token)
    attrs = set(layout)
    additive = bool(profiles.ADDITIVE & attrs)
    virtual = additive and "DIM" not in attrs
    if item.virtual != virtual:
        return None
    if virtual:
        attrs.add("DIM")
    columns = surface_data.sampled(item.values)
    if len(columns) != len(item.values):
        return None
    values = {k: n for k, n in zip(columns, item.values) if n is not None}
    if values.keys() != attrs.intersection(columns):
        return None
    # SURFACE includes virtual gain in each additive channel. A physical
    # dimmer, on the other hand, still has to modulate the lens once.
    if virtual:
        del values["DIM"]
    # SURFACE is calibrated but still precedes byte packing. Reproduce exactly
    # the codes the full scene reads, including non-adjacent fine channels.
    codes, emitters = [], []
    for name, level in values.items():
        coarse = len(layout[name]) == 1
        if coarse:
            level = (level + 128) // 257
            values[name] = level * 257
        if item.rank == 1 or name in EXTRA:
            code = name, level, 255 if coarse else 65535
            if item.rank == 1:
                codes.append(code)
            if name in EXTRA:
                emitters.append(code)
    lamp = None
    unseen = additive and not profiles.ADDITIVE.intersection(values)
    if pose and not shared:
        if emitters:
            # Keep actual packed codes separately. A UV-only fixture has a
            # black visible component even when its UV channel is at full.
            rgb = surface_data.visible_rgb(*(values.pop(k, None) for k in ("R", "G", "B", "W", *EXTRA)))
            values.update(zip("RGB", rgb))
        lamp = render.light(pose, values, model=scene_optics.standard(token))
        if unseen:
            # Keep the aim of a unit with no sampled emitters. Its channels
            # aren't sampled, so never infer a white beam from DIM alone.
            lamp = lamp._replace(rgb=(0, 0, 0))
    if columns != surface_data.EMITTER_ATTRS:
        emitters.extend((k, None, None) for k in EXTRA if k in layout)
    return Head(ident, bool(item.rank), source, pose, lamp, unseen, tuple(codes), tuple(emitters))


def _mounts(snapshot):
    _, patch, points, origins, roles = snapshot
    mounts = []
    for i, (ident, address, token) in enumerate(patch):
        source = origins.get(ident, "")
        pose = points.get(ident)
        if not source:
            # The full editor lays out pages in RIG order, 32 fixtures each.
            page, index = divmod(i, scene3d.PAGE)
            pose = scene3d.default_pose(index, min(scene3d.PAGE, len(patch)-page*scene3d.PAGE))
        shared = ident in roles and roles[ident].anchor == ident
        mounts.append((ident, address, token, pose, source, shared))
    # SURFACE, unlike RIG, traverses the universe in DMX address order.
    return tuple(sorted(mounts, key=lambda row: row[1]))


def _camera(width, height, angle):
    yaw, pitch, ortho = ANGLES[angle]
    camera = render.Camera(width, height, yaw, pitch, 1, ortho)
    # Perspective extrema lie at vertices. Leave room for vector heads at
    # the corners, including when the panel is only 125 pixels tall.
    camera.cx = camera.cy = 0
    camera.focal = 1
    xs, ys, _ = zip(*(camera.project(pt) for pt in render.ROOM + DECK))
    pad = max(7, min(22, min(width, height)*.07))
    camera.focal = min((width-2*pad)/(max(xs)-min(xs)), (height-2*pad)/(max(ys)-min(ys)))
    camera.cx = (width-camera.focal*(min(xs)+max(xs)))/2
    camera.cy = (height-camera.focal*(min(ys)+max(ys)))/2
    return camera


def _set(view):
    """Scenic reference, rasterized once behind the additive beam layers."""
    def tube(a, b, color, weight=1):
        ax, ay = view.project(a)
        bx, by = view.project(b)
        dx, dy = bx-ax, by-ay
        length = math.hypot(dx, dy)
        if length < .5:
            return
        k = weight/(2*length)
        quad = [(x+t*k*dy, y-t*k*dx)
                for x, y, t in ((ax, ay, 1), (bx, by, 1), (bx, by, -1), (ax, ay, -1))]
        view.paint(view.room, render.spans(quad, view.width, view.height), color)

    # Preserve the existing 1 m grid and the exact analytical floor spans.
    for i, row in enumerate(view.room):
        grey = round(7*i/view.height)
        view.room[i] = row + (render.packed((7+grey, 7+grey, 11+grey))
                              - render.packed((8, 14, 22)))*view.masks[-1]
    for j, a in enumerate(render.FLOOR):
        b = render.FLOOR[j-1]
        if view.cam.project(a)[1] + view.cam.project(b)[1] >= 2*view.cam.project((0, 0, 0))[1]:
            side = (a, b, DECK[j-1], DECK[j])
            view.paint(view.room, view.raster(side), (24, 23, 26))
        tube(a, b, (35, 34, 37))
    for x in range(-8, 8, 2):
        tube((x+.1, -5, 0), (x+.5, -5, 0), (136, 108, 8), 1.6)
    if view.cam.ortho and view.cam.cp < .01:
        return
    # A restrained rear portal, with depth on the uprights and a braced beam.
    steel, trim, web = (48, 48, 54), (26, 26, 30), (21, 21, 24)
    for sign in (-1, 1):
        x = 7.65*sign
        tube((x, 4.4, 0), (x, 4.4, 7.1), steel, 1.4)
        tube((x, 4.8, 0), (x, 4.8, 7.1), web)
        tube((x-.38*sign, 4.4, 0), (x-.38*sign, 4.4, 6.7), trim)
        for i in range(12):
            tube((x-.38*sign*(i % 2), 4.4, i*.56),
                 (x-.38*sign*(1-i % 2), 4.4, (i+1)*.56), web)
    for y, z, color in ((4.8, 7.1, web), (4.4, 7.1, steel), (4.4, 6.7, trim)):
        tube((-7.65, y, z), (7.65, y, z), color, 1.3)
    for i in range(24):
        tube((-7.65+i*.6375, 4.4, 6.7+.4*(i % 2)),
             (-7.65+(i+1)*.6375, 4.4, 7.1-.4*(i % 2)), web)


class _Frame:
    def __init__(self, camera, step):
        self.view = render.Viewport(camera, step)
        _set(self.view)
        self.photo = self.lamps = None
        self._shape = None

    def outline(self, x, y, ellipse):
        # Keep just the last boundary of the selected cone for this framing.
        key = x, y, ellipse
        if self._shape != key:
            pts = ellipse.contour()
            self._line = () if len(pts) < 3 else tuple(
                n+d for pt in (*pts, pts[0]) for n, d in zip(self.view.cam.project(pt), (x, y)))
            self._shape = key
        return self._line

    def image(self, canvas, lamps, shafts):
        if lamps != self.lamps:
            v = self.view
            header = f"P6\n{v.width} {v.height}\n255\n".encode("ascii")
            pixels = v.render(lamps, shafts=shafts, fast=True)
            small = tk.PhotoImage(master=canvas, format="PPM", data=header + pixels)
            if v.step == 1:
                self.photo = small
            else:
                # Tk clips to a fixed-size destination. A final partial pixel
                # block must never cover a neighbour of this console panel.
                final = tk.PhotoImage(master=canvas, width=v.cam.width, height=v.cam.height)
                final.tk.call(str(final), "copy", str(small), "-zoom", v.step, v.step)
                self.photo = final
            self.lamps = lamps
        return self.photo


class _Sight(NamedTuple):
    ident: int
    origin: tuple | None
    endpoint: tuple | None
    on_floor: bool
    color: str
    captions: tuple
    field: render.Ellipse | None = None


def _metres(value):
    return f"{round(value, 2) or 0:+.2f}".replace(".", ",")


def _sight(heads, first, blind):
    """A single guide, always tied to the first confirmed ID, even with multiple selections."""
    if not heads or not first:
        return None
    head = next((h for h in heads if h.ident == first and h.selected), None)
    if not head or not head.lamp:
        issue = "hors page" if not head else "hors scène" if not head.pose else "tête commune"
        return _Sight(first, None, None, False, SOFT, (f"ID {first} · {issue}",))

    lamp = head.lamp
    origin = lamp.pose[:3]
    target = lamp.axis
    endpoint = render.last_inside(origin, target)
    on_floor = render.inside(target)
    ellipse = lamp.ellipse
    coverage = ellipse.coverage()
    field = "entier" if coverage == 1 else "partiel" if coverage else "hors plateau"
    # SCENE ne donne que la projection de −Z. Un reflet peut changer le
    # sens des axes mobiles tout en donnant exactement le même relevé.
    mounted = head.source in ("MVR", "MVRLIMIT") and any(k in ("PAN", "TILT") for k, _, _ in head.codes)
    uncertain = not head.source or head.source == "MVRLIMIT" or mounted
    limited = "tilt" in lamp.limits
    color = RED if not on_floor else ORANGE if limited or uncertain or coverage < 1 else YELLOW
    caption = f"Axe {first}"
    if blind:
        caption += " direct"
    if not on_floor:
        caption += " hors plateau"
    if limited:
        caption += " · tilt limité"
    if uncertain:
        caption += " · MVR indicatif" if mounted else " · indicatif"
    xy = f"X {_metres(target[0])}   Y {_metres(target[1])} m"
    reach = f"{math.dist(origin, target):.2f} m".replace(".", ",")
    short = f"{caption} · {xy}"
    long = f"{short} · Portée {reach} · Champ {field}"
    brief = f"{'Direct ' if blind else ''}#{first}" + (" hors plateau" if not on_floor else "")
    if limited or uncertain:
        brief += " · indicatif"
    captions = (long, f"{short} · Champ {field}", short, caption, brief)
    if mounted:
        detail = "Axe −Z seul, roulis et réflexion non vérifiés"
        captions = (f"{caption} · {detail} · {xy} · Portée {reach} · Champ {field} · Optique standard", *captions)
    return _Sight(first, origin, endpoint, on_floor, color, captions, ellipse if coverage else None)


def _readout(heads, first, blind, room, face):
    """Physical channel codes. The extra emitters have their own strip, even in compact mode."""
    codes = next((h.codes for h in heads if h.ident == first), ())
    codes = [c for c in codes if c[0] not in EXTRA]
    if codes:
        label = f"ID {first}   ·   DMX" + (" direct" if blind else "")
        for subset in (codes, [row for row in codes if row[0] in ("PAN", "TILT", "ZOOM")]):
            if not subset:
                continue
            # Reserve the full digit count. A fade must not repeatedly hide and restore a code.
            widest = label + "".join(f"    {name} {maximum}/{maximum}" for name, _, maximum in subset)
            if face.measure(widest) <= room:
                return label + "".join(f"    {name} {code}/{maximum}" for name, code, maximum in subset)
    return ""


def _emitter_codes(rows, *, widest=False, short=False):
    fields = []
    for name, code, maximum in rows:
        if code is None:
            fields.append(f"{name} non lu")
        else:
            number = maximum if widest else code
            fields.append(f"{name} {number}" if short else f"{name} {number}/{maximum}")
    return (" " if short else "  ").join(fields)


def _emitter_strip(heads, first, blind, room, face):
    """Describe the page, but show numeric codes only for the confirmed first fixture."""
    present = {name for h in heads for name, _, _ in h.emitters}
    if not present:
        return ""
    notes = []
    if any(code is None for h in heads for _, code, _ in h.emitters):
        return " / ".join(k for k in EXTRA if k in present) + " · hors relevé"
    if "A" in present and "LIME" in present:
        notes.append("A / LIME indicatifs")
    elif "A" in present or "LIME" in present:
        notes.append("Ambre indicatif" if "A" in present else "Lime indicatif")
    if "UV" in present:
        notes.append("UV hors rendu")
    note = " · ".join(notes)
    rows = next((h.emitters for h in heads if h.selected and h.ident == first), ())
    if not rows:
        return note
    prefix = f"#{first} " + ("direct " if blind else "") + "DMX"
    # Reserve the longest possible codes throughout a fade, including 16-bit fine.
    for short, suffix in ((False, note), (False, notes[-1]), (True, notes[-1])):
        if short and any(maximum != 255 for _, _, maximum in rows):
            break
        widest = _emitter_codes(rows, widest=True, short=short)
        if face.measure(f"{prefix} {widest} · {suffix}") <= room:
            return f"{prefix} {_emitter_codes(rows, short=short)} · {suffix}"
    # Preserve both the UV caveat and all codes when 3 fine channels coexist.
    compact = face.measure(_emitter_codes(rows, widest=True)) > room
    return f"{prefix} · {notes[-1]}\n{_emitter_codes(rows, short=compact)}"


def _guide(p, frame, x, y, sight):
    """Under all fixture bodies, labels and hit regions. No extra light or controls."""
    if not sight or not sight.origin:
        return
    camera = frame.view.cam
    if sight.field and camera.sp > 0 and camera.width >= 350 and camera.height >= 150:
        outline = frame.outline(x, y, sight.field)
        if outline:
            for color, width in ((BLACK, 2), (sight.color, 1)):
                p._put("line", outline, fill=color, width=width, dash=(3, 5))
    sx, sy, depth = camera.project(sight.origin)
    ex, ey, _ = camera.project(sight.endpoint)
    distance = math.hypot(ex-sx, ey-sy)
    inset = min(ex, ey, camera.width-ex, camera.height-ey)
    radius = max(3.5, min(8, camera.height*.02))
    if distance < 1:
        # Directly below a head in top view, extend the ticks beyond its ring.
        radius = max(radius, 4 + 1.65*min(12, .19*camera.density(depth)))
    radius = min(radius, inset - 2)
    a, b = x+ex, y+ey
    if distance > 2:
        for color, width in ((BLACK, 3), (sight.color, 1.2)):
            p._put("line", (x+sx, y+sy, a, b), fill=color, width=width, dash=(5, 4))
    for color, width in ((BLACK, 3), (sight.color, 1.4)):
        if sight.on_floor:
            p.line(a-radius, b, a+radius, b, color=color, w=width)
            p.line(a, b-radius, a, b+radius, color=color, w=width)
        else:
            # A clipped ray may leave through a side above the floor.
            p.line(a-radius, b, a, b-radius, a+radius, b, a, b+radius, a-radius, b, color=color, w=width)


def _markers(p, camera, x, y, heads, sight):
    """Draw back to front, so that overlap and pointer precedence agree."""
    projected = []
    for head in heads:
        if head.pose is None:
            continue
        sx, sy, depth = camera.project(head.pose[:3])
        # The camera fits the entire box. Reserve the full footprint of the
        # rotated housing, selection ring and line antialiasing at every edge.
        inset = min(sx, sy, camera.width-sx, camera.height-sy)
        radius = min((inset-2)/1.65, max(2.6, min(12, .19*camera.density(depth))))
        projected.append((depth, head, sx+x, sy+y, radius))
    occupied, labels = [], []
    for _, head, a, b, r in sorted(projected, key=lambda h: -h[0]):
        lens = head.lamp
        ink = YELLOW if head.selected else DIM
        if lens is None:
            p.bevel(a-r, b-r, a+r, b+r, BAR, 2, ink)
            tip = "Tête commune"
        else:
            tip = "Projecteur"
            # An outward-facing head on the boundary has a zero-length clipped shaft.
            tx, ty, _ = camera.project(lens.axis)
            dx, dy = tx+x-a, ty+y-b
            norm = math.hypot(dx, dy)
            dx, dy = (dx/norm, dy/norm) if norm > .01 else (0, 1)
            body = tuple(coord for u, v in ((-.7, -1), (.7, -1), (1, .36), (-1, .36))
                         for coord in (a+r*(u*dy+v*dx), b+r*(v*dy-u*dx)))
            p._put("polygon", body, fill=BAR, outline=ink)
            lx, ly = a+.43*r*dx, b+.43*r*dy
            p.circle(lx, ly, r*.86, BLACK, ink)
            color = "#%02x%02x%02x" % lens.rgb
            p.circle(lx, ly, r*.62, color, "")
            if max(lens.rgb) > 100 and r >= 5:
                p.circle(lx-.15*r, ly-.15*r, .15*r, WHITE, "")
        if head.selected:
            p.circle(a, b, r*1.56, "", YELLOW, 2 if r > 4 else 1)
        hit = max(7, 1.65*r)
        box = (max(x, a-hit), max(y, b-hit), min(x+camera.width, a+hit), min(y+camera.height, b+hit))
        occupied.append(box)
        tip += f" {head.ident}"
        if not head.source or head.source == "MVRLIMIT":
            tip += " · Pose indicative"
        if head.unseen_colour:
            tip += " · Couleur indisponible"
        if head.emitters:
            tip += " · DMX " + _emitter_codes(head.emitters)
            if any(k == "UV" and n is not None for k, n, _ in head.emitters):
                tip += " · UV hors rendu"
        if sight and sight.ident == head.ident:
            tip += " · " + sight.captions[0]
        p.region(f"fixture:{head.ident}", box, tip + " · Sélectionner")
        if head.selected or camera.width >= 460 and camera.height >= 170:
            labels.append((head, a, b, hit, tip))
    # Place labels outside all targets and do not obscure close neighbours.
    first = sight.ident if sight else None
    for head, a, b, hit, tip in sorted(labels, key=lambda item: (item[0].ident != first, not item[0].selected)):
        size = (12 if head.selected else 10)/p.scale
        s = str(head.ident)
        w = p.face(size, True).measure(s)/2 + 4
        for cy in (b-hit-10, b+hit+10):
            box = (a-w, cy-9, a+w, cy+9)
            if not (x+1 <= a-w and a+w < x+camera.width and y+1 <= cy-9 and cy+9 < y+camera.height):
                continue
            if any(a+w > l and a-w < right and cy+9 > top and cy-9 < bot
                   for l, top, right, bot in occupied):
                continue
            p.bevel(*box, DARK, 2)
            p.txt(a, cy, s, YELLOW if head.selected else SOFT, size, bold=True)
            p.region(f"fixture:{head.ident}", box, tip + " · Sélectionner")
            occupied.append(box)
            break


class Stage:
    """One console's camera. A disconnect invalidates all previous rig data."""
    def __init__(self):
        self.angle = "orbit"
        self.reset()

    def reset(self):
        self._last = None
        self._ready = False
        self._rig = ()
        self._frames = OrderedDict()

    def receive(self, universe, line):
        self._ready = False
        if (type(universe) is not int or not 1 <= universe <= 32768
                or not isinstance(line, str) or len(line) > 2*1024*1024
                or not line.isascii() or not line.isprintable()):
            return False
        try:
            snapshot = scene3d._snapshot(universe, line)
        except (ValueError, OverflowError):
            return False
        if self._last:
            previous, old = self._last
            if snapshot[0] < old[0]:
                return False
            if snapshot[0] == old[0] and previous == universe and snapshot != old:
                return False
        self._rig = _mounts(snapshot)
        self._last = universe, snapshot
        self._ready = True
        return True

    def action(self, key):
        for angle in ANGLES:
            if key == "stage:" + angle:
                self.angle = angle
                return True
        return False

    def _page(self, v):
        data = v.data
        if not self._ready or data is None:
            return None
        universe, snapshot = self._last
        if (universe != v.universe or universe != data.universe or data.start != v.start
                or snapshot[0] != data.revision or len(self._rig) != data.total):
            return None
        rows = self._rig[data.start:data.start+surface_data.FIXTURES]
        if len(rows) != len(data.fixtures):
            return None
        heads = tuple(_head(item, row) for item, row in zip(data.fixtures, rows))
        return None if None in heads else heads

    def _image(self, canvas, width, height, heads):
        lamps = tuple(h.lamp for h in heads if h.lamp and max(h.lamp.rgb))
        camera = _camera(width, height, self.angle)
        spots = tuple((i, lamp.ellipse) for i, lamp in enumerate(lamps))
        step = render.sampling(camera, spots, True, lamps)
        key = (canvas.tk, width, height, self.angle, step)
        frame = self._frames.get(key)
        if frame is None:
            frame = self._frames[key] = _Frame(camera, step)
            if len(self._frames) > 2:
                self._frames.popitem(last=False)
        self._frames.move_to_end(key)
        return frame, frame.image(canvas, lamps, self.angle != "top")

    def draw(self, p, v, box):
        x, y, right, bottom = math.ceil(box[0]), math.ceil(box[1]), math.floor(box[2]), math.floor(box[3])
        width, height = right-x, bottom-y
        p.box(x, y, right, bottom, BLACK)
        heads = self._page(v)
        sight = _sight(heads, v.data.first, v.data.blind) if heads else None
        tip = "Ouvrir l’éditeur de scène 3D"
        p.region("rail:3D", box, tip + (" · "+sight.captions[0] if sight else ""))
        compact = width < 455 or height < 205
        top = y + (24 if compact else 32)
        end = bottom - (18 if compact else 23)
        size = (11 if compact else 14)/p.scale
        p.box(x, y, right, top, BAR)
        step = 58 if compact else 85
        buttons = right - 3*step - 2
        title = "Stage 3D" if width < 350 else f"Stage 3D   ·   U{v.universe}"
        p.txt(x+7, (y+top)/2, title, WHITE, size, "w", True, buttons-x-12)
        if sight and buttons-x > 220:
            room = buttons-x-28-p.face(size, True).measure(title)
            value = _readout(heads, sight.ident, v.data.blind, room, p.face(12/p.scale))
            if value:
                p.txt(buttons-7, (y+top)/2, value, WHITE, 12/p.scale, "e")
        for i, (name, label) in enumerate(LABELS.items()):
            left = buttons+i*step
            p.button((left, y+1, left+step, top-1), "stage:"+name, label,
                     active=self.angle == name, tip="Caméra · "+label, size=size)
        if heads:
            pt = (10 if compact else 12)/p.scale
            strip = _emitter_strip(heads, v.data.first, v.data.blind, width-12, p.face(pt))
            if strip:
                for line in strip.splitlines():
                    edge = top + (16 if compact else 20)
                    p.box(x, top, right, edge, DARK)
                    p.txt(x+6, (top+edge)/2, line, SOFT, pt, "w", width=width-12)
                    top = edge
        frame, photo = self._image(p.canvas, width, end-top, heads or ())
        p._put("image", (x, top), image=photo, anchor="nw")
        if heads:
            _guide(p, frame, x, top, sight)
            _markers(p, frame.view.cam, x, top, heads, sight)
        else:
            msg = "En attente de la scène" if heads is None else "Page vide"
            cx, cy = (x+right)/2, (top+end)/2
            span = max(182, p.face(size).measure(msg)+12)
            p.bevel(cx-span/2, cy-14, cx+span/2, cy+14, DARK)
            p.txt(cx, cy, msg, SOFT, size, width=span-8)
        p.box(x, end, right, bottom, DARK)
        maximum = len(v.data.programmer) if v.data else len(surface_data.EMITTER_ATTRS)
        notes = [f"{maximum} attr. max." if compact else f"{maximum} attributs max."]
        warning = False
        if heads is not None:
            notes.insert(0, f"{len(heads)} ID/{v.data.total}")
            outside = sum(h.pose is None for h in heads)
            if outside:
                notes.append(f"{outside} hors scène")
                warning = True
            if any(not h.source or h.source == "MVRLIMIT" or h.lamp and h.lamp.limits for h in heads):
                notes.append("Indicatif" if compact else "Pose ou axe indicatif")
                warning = True
        else:
            notes.insert(0, "Page de 16 ID max.")
        size = (10 if compact else 12)/p.scale
        status = " · ".join(notes)
        if compact and p.face(size).measure(status) > width-12:
            status = status.replace(f"{maximum} attr. max.", f"≤{maximum} attr.").replace(" · ", "  ")
        if sight:
            face = p.face(size)
            # Keep at least the page count. Never truncate the paired X and Y coordinates.
            for left in (status, notes[0]):
                room = width - 24 - face.measure(left)
                caption = next((t for t in sight.captions if face.measure(t) <= room), None)
                if caption:
                    p.txt(right-6, (end+bottom)/2, caption, sight.color, size, "e")
                    status = left
                    break
        p.txt(x+6, (end+bottom)/2, status, YELLOW if warning else SOFT, size, "w", width=width-12)
