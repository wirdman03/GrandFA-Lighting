"""Aperçu scénique des huit RGB de l'univers 1 et mire vidéo locale."""
from functools import lru_cache
from math import exp, sin, sqrt
import tkinter as tk


def _plane(samples):
    # Un entier par plan, avec 24 bits par pixel. Les produits de huit
    # projecteurs et du fond tiennent dans chaque case, sans retenue voisine.
    raw = bytearray(3 * len(samples))
    raw[::3] = samples
    return int.from_bytes(raw, "little")


_CLIP = bytes([0] + [255] * 255)


def _channel(plane, size):
    raw = plane.to_bytes(3 * size, "little")
    high = raw[2::3]
    values = raw[1::3]
    if high.count(0) == size:
        return values
    clipped = int.from_bytes(high.translate(_CLIP), "little")
    return (int.from_bytes(values, "little") | clipped).to_bytes(size, "little")


@lru_cache(maxsize=512)
def _profile(radius, spot):
    if spot:
        return bytes(round(240 * exp(-4.5 * (x/radius)**2))
                     for x in range(-radius, radius+1))
    return bytes(round(190 * exp(-1.5 * (x/radius)**2)
                       + 65 * exp(-8 * (x/radius)**2))
                 for x in range(-radius, radius+1))


@lru_cache(maxsize=256)
def _level(level):
    return bytes((x * level) // 255 for x in range(256))


def _beam(w, h, index):
    mask = bytearray(w*h)
    head = (index + 1) * w / 9
    foot = (.097 + index * .115) * w
    start, end = round(.165*h), round((.805 + (index % 2) * .039)*h)
    for y in range(start, end):
        t = (y-start)/(end-start)
        centre = round(head + (foot-head)*t)
        radius = max(1, round(w * (.013+.065*t)))
        row = _profile(radius, False).translate(_level(round(172/(1+2.7*t))))
        i = y*w+centre-radius
        mask[i:i+len(row)] = row
    # Superposition du halo elliptique et de la colonne éclairée.
    radius = round(.098*w)
    profile = _profile(radius, True)
    for y in range(end-round(.087*h), end+round(.087*h)):
        falloff = exp(-((y-end)/(.038*h))**2)
        row = profile.translate(_level(round(235*falloff)))
        x = round(foot)-radius
        a, b = max(0, x), min(w, x+len(row))
        i = y*w+a
        part = row[a-x:b-x]
        mask[i:i+b-a] = bytes(min(255, u+v) for u, v in zip(part, mask[i:i+b-a]))
    return _plane(mask)


def _room(w, h):
    channels = []
    x0, x1 = round(.275*w), round(.725*w)
    for c, base in enumerate((8, 13, 22)):
        plane = bytearray(w*h)
        for y in range(h):
            t = y/h
            tone = int(base * (.55 + .65*t)) if t < .68 else int(base * (2.3-1.7*(t-.68)))
            if t > .935:
                tone = base // 2
            plane[y*w:(y+1)*w] = bytes([tone])*w
            if .68 <= t < .935:
                # Dalles fuyantes éclairées par les huit halos.
                if y in (round(h*.71), round(h*.76), round(h*.829), round(h*.918)):
                    plane[y*w:(y+1)*w] = bytes([tone+6])*w
                stride = .059 + .28 * (t-.68)
                for i in range(-8, 9):
                    x = round((.5 + stride*i)*w)
                    if 0 <= x < w:
                        plane[y*w+x] = tone+5
            if .09 < t < .68:
                # Plis latéraux et marches au pied de l'écran.
                for i in range(10):
                    d = round((.066+i*.019)*w)
                    width = max(1, w//90)
                    colour = bytes([tone+3])*width
                    plane[y*w+d:y*w+d+width] = colour
                    plane[y*w+w-d-width:y*w+w-d] = colour
            if .212 < t < .655:
                plane[y*w+x0:y*w+x1] = bytes([3+c*2])*(x1-x0)
        channels.append(_plane(plane)*256)
    return channels


def _screen(w, h, cue):
    """Quatre mires synthétiques dans l'écran central."""
    x0, x1 = round(.275*w), round(.725*w)
    y0, y1 = round(.212*h), round(.655*h)
    rgb = [bytearray(w*h) for _ in range(3)]
    if not cue:
        return (0, 0, 0)
    theme = (int(cue)-1) % 4

    def span(y, a, b, colour):
        left = max(x0, round(a))
        right = min(x1, round(b))
        if right > left:
            for samples, val in zip(rgb, colour):
                samples[y*w+left:y*w+right] = bytes([int(val)]) * (right-left)

    centre = (x0+x1)/2
    radius = min((x1-x0)*.2, (y1-y0)*.365)
    for y in range(y0, y1):
        t = (y-y0)/(y1-y0)
        if theme == 0:
            span(y, x0, x1, (32+88*t, 11+18*t, 61+34*t))
            z = (t-.49)*(y1-y0)/radius
            if abs(z) < 1 and (t < .48 or (y-y0) % max(3, h//45) > 1):
                dx = sqrt(1-z*z)*radius
                span(y, centre-dx, centre+dx, (250, 196-130*t, 111-62*t))
        elif theme == 1:
            for n in range(11):
                scale = .825**n
                dx = (t-.5)*1.25+scale*.55
                if t <= .5+.36*scale and dx > 0:
                    r = dx*(y1-y0)
                    col = (12, 18, 42) if n % 2 else (18+7*n, 72+15*n, 164+7*n)
                    span(y, centre-r, centre+r, col)
        elif theme == 2:
            span(y, x0, x1, (12+10*t, 25+24*t, 37+30*t))
        else:
            for n in range(13):
                a = x0+(x1-x0)*n/13
                b = a+(x1-x0)*.065
                if abs(t-.5) < .12+.32*(.5+.5*sin(.85*n)):
                    span(y, a, b, (222-10*n, 48+n*12, 162+n*5))

    if theme in (0, 2):
        for x in range(x0, x1):
            t = (x-x0)/(x1-x0)
            for n in range(3 if theme == 0 else 12):
                if theme == 0:
                    u = .57+.11*n+.13*sin(4*t-.49*n)+.035*sin(29*t+n)
                    a = y0+round(u*(y1-y0))
                    b = y1
                    col = (65-25*n, 21-6*n, 82-23*n)
                else:
                    u = .24+n*.047+.14*sin(6*t+.2*n)+.061*sin(13*t-.08*n)
                    a = y0+round(u*(y1-y0))
                    b = a+max(1, h//200)
                    col = (40+10*n, 218-5*n, 158+8*n)
                for samples, val in zip(rgb, col):
                    samples[a*w+x:b*w+x:w] = bytes([val])*(b-a)
    return tuple(map(_plane, rgb))


class Stage(tk.Canvas):
    """Échantillonnage piloté par le pupitre. Aucun minuteur ni accès réseau."""

    def __init__(self, parent):
        super().__init__(parent, width=480, height=275, bg="#080e15", highlightthickness=0)
        self._size = None
        self._last = None
        self._args = (None, None, 0)
        self.bind("<Configure>", lambda _: self.render(*self._args))

    def _build(self, w, h):
        self.delete("all")
        self._size = (w, h)
        self._last = None
        self._cue = None
        self._screen = (0, 0, 0)
        self._room = _room(w, h)
        self._beams = [_beam(w, h, i) for i in range(8)]
        self._image = tk.PhotoImage(master=self, width=w, height=h)
        self.create_image(0, 0, anchor="nw", image=self._image)
        steel = "#38485b"
        dark = "#172334"

        def line(x, y, a, b, colour=steel, width=1):
            self.create_line(x*w, y*h, a*w, b*h, fill=colour, width=width)

        # Structure du pont, tours et arête au premier plan.
        for side in (.048, .952):
            for d in (-.013, .013):
                line(side+d, .07, side+d, .695, steel, 2)
            for i in range(12):
                a = .013*(-1)**i
                line(side-a, .07+i*.052, side+a, .07+(i+1)*.052, steel)
        for i in range(42):
            y = .045 if i % 2 else .092
            line(.027+i*.0225, y, .027+(i+1)*.0225, .137-y, steel)
        for y in (.045, .092):
            line(.026, y, .974, y, "#526377", 2)
        for i in range(6):
            x = .14+i*.144
            line(x, 0, x, .045, dark, 2)
        line(0, .935, 1, .935, steel, 2)
        for i in range(10):
            line(.10*i, .94, .10*i, 1, dark, 2)
            line(.10*i+.01, .972, .10*i+.09, .972, dark)
        for x in (.275, .725):
            line(x, .212, x, .655, dark)
        for y in (.212, .655):
            line(.275, y, .725, y, dark)

        for x in (.013, .925):
            for i in range(3):
                top = (.46+i*.075)*h
                self.create_rectangle(x*w, top, (x+.062)*w, top+.07*h,
                                      outline=steel, fill="#090f18")
                for dx in (.017, .045):
                    r = min(w*.011, h*.026)
                    cx, cy = (x+dx)*w, top+.035*h
                    self.create_oval(cx-r, cy-r, cx+r, cy+r, fill=dark, outline="#283849")
        self._lenses = []
        for i in range(8):
            x = (i+1)*w/9
            r = min(.018*w, .034*h)
            self.create_line(x, .09*h, x, .13*h, width=3, fill=steel)
            self.create_rectangle(x-r, .115*h, x+r, .164*h, fill="#101a28", outline=steel)
            self.create_line(x-r+2, .124*h, x+r-2, .124*h, fill="#405065")
            self._lenses.append(self.create_oval(x-r, .145*h, x+r, .181*h,
                                                  fill=dark, outline=steel))
            self.create_text(x, .971*h, text=f"{i+1:02}", fill="#95a5b8",
                             font=("Helvetica", 9, "bold"))

    def render(self, data, cue, opacity):
        pixels = bytes(data[:32]) if data is not None and len(data) >= 32 else bytes(32)
        self._args = pixels, cue, opacity
        w, h = self.winfo_width(), self.winfo_height()
        if w < 120 or h < 80:
            w, h = 480, 275
        if self._size != (w, h):
            self._build(w, h)
        opacity = round(256*max(0., min(1., float(opacity or 0.))))
        key = pixels, cue, opacity
        if self._last == key:
            return
        if self._cue != cue:
            self._screen = _screen(w, h, cue)
            self._cue = cue
        levels = []
        for i, lens in enumerate(self._lenses):
            dim, r, g, b = pixels[4*i:4*i+4]
            colour = tuple(round(channel*sqrt(dim/255)) for channel in (r, g, b))
            levels.append(colour)
            rim = tuple(min(255, int(17+v*1.3+max(colour)*.26)) for v in colour)
            self.itemconfigure(lens, fill="#%02x%02x%02x" % rim)
        frame = bytearray(w*h*3)
        for channel in range(3):
            light = self._room[channel] + self._screen[channel]*opacity
            for beam, colour in zip(self._beams, levels):
                if colour[channel]:
                    light += beam*colour[channel]
            frame[channel::3] = _channel(light, w*h)
        header = f"P6\n{w} {h}\n255\n".encode()
        self._image.configure(data=header + bytes(frame), format="PPM")
        self._last = key
