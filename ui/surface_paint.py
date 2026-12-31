"""Small retained canvas for the desk. No polling or writes to the engine here."""
import math
import sys
import tkinter as tk
from tkinter import font

if __package__:
    from . import brand
else:
    import brand

BLACK, EMPTY, DARK = "#050506", "#101013", "#19191e"
KEY, BAR, SELECT, LINE = "#27272e", "#36363f", "#565663", "#474752"
WHITE, SOFT, DIM = "#f2f2f6", "#c7c7cf", "#85858f"
YELLOW, GREEN, RED, BLUE = "#ffdb19", "#47e783", "#ff6264", "#79b6f8"
CYAN, ORANGE, PURPLE = "#71dce1", "#ffa955", "#cc89f1"
FAMILY = "Helvetica Neue" if sys.platform == "darwin" else "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
MONO = "Menlo" if sys.platform == "darwin" else "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"


def canvas_fonts(canvas):
    """Release named fonts on Tk's thread, even if a worker later collects the desk."""
    cache = {}
    if not isinstance(canvas, tk.Canvas):
        return cache

    def release(event):
        if event.widget is not canvas:
            return
        for face in cache.values():
            # Font.__del__ calls Tcl and may otherwise run on an MCP reader
            # while it is collecting an unreachable window or display list.
            if face.delete_font:
                face.delete_font = False
                try:
                    canvas.tk.call("font", "delete", face.name)
                except tk.TclError:
                    pass  # The interpreter may already be closing.
        cache.clear()

    canvas.bind("<Destroy>", release, add="+")
    return cache


class Paint:
    """Fixed order display list. Only changed canvas items are touched on refresh."""

    def __init__(self, canvas):
        self.canvas = canvas
        self.theme = {}
        self.fonts = canvas_fonts(canvas)
        self.tape = []
        self.hot = []
        self.names = {}
        self.index = 0
        self.scale = 1

    def begin(self, width, height):
        self.index = 0
        self.scale = max(.78, min(1.55, min(width/1350, height/836)))
        self.hot.clear()
        self.names.clear()

    def end(self):
        for _, item in self.tape[self.index:]:
            self.canvas.delete(item)
        del self.tape[self.index:]

    def _put(self, typ, points, **opts):
        i = self.index
        self.index += 1
        if self.theme:
            for field in ("fill","outline"):
                if opts.get(field) in self.theme:
                    opts[field]=self.theme[opts[field]]
        params = (typ, points, opts)
        if i == len(self.tape):
            item = getattr(self.canvas, "create_" + typ)(*points, **opts)
            self.tape.append((params, item))
            return
        previous, item = self.tape[i]
        if previous == params:
            return
        if previous[0] == typ and previous[2].keys() == opts.keys():
            if previous[1] != points:
                self.canvas.coords(item, *points)
            if previous[2] != opts:
                self.canvas.itemconfigure(item, **opts)
        else:
            old = item
            item = getattr(self.canvas, "create_" + typ)(*points, **opts)
            self.canvas.tag_lower(item, old)
            self.canvas.delete(old)
        self.tape[i] = params, item

    def region(self, name, box, tip=""):
        if name:
            self.names[name] = box
            self.hot.append((box, name, tip))

    def at(self,x,y):
        return self.hit(x,y)[:2]

    def hit(self, x, y):
        for (a, b, c, d), name, tip in reversed(self.hot):
            if a <= x < c and b <= y < d:
                return name, tip, (a,b,c,d)
        return None,"",None

    def face(self, size, bold=False, mono=False):
        key = (MONO if mono else FAMILY, -max(10, round(size*self.scale)), "bold" if bold else "normal")
        if key not in self.fonts:
            self.fonts[key] = font.Font(self.canvas, family=key[0], size=key[1], weight=key[2])
        return self.fonts[key]

    def fit(self, value, limit, face):
        if limit < 1:
            return ""
        if face.measure(value) <= limit:
            return value
        left, right = 0, len(value)
        while left < right:
            n = (left + right + 1) // 2
            if face.measure(value[:n] + "…") <= limit:
                left = n
            else:
                right = n-1
        return value[:left]+"…" if left else ""

    def txt(self, x, y, text, color=WHITE, size=14, anchor="center", bold=False, width=None, mono=False):
        face = self.face(size, bold, mono)
        value = str(text)
        if width is not None:
            value = "\n".join(self.fit(line,width,face) for line in value.split("\n"))
        self._put("text", (round(x), round(y)), text=value, fill=color, anchor=anchor,
                  font=face, justify="center")

    def box(self, x, y, r, b, color, stroke="", w=1):
        self._put("rectangle", tuple(map(round,(x, y, r, b))), fill=color, outline=stroke, width=w)

    def rounded(self, x, y, r, b, color, radius=8, stroke="", width=1):
        t=min(radius,(b-y)/3,(r-x)/3)
        pts=(x+t,y, r-t,y, r,y, r,y+t, r,b-t, r,b, r-t,b, x+t,b, x,b, x,b-t, x,y+t, x,y)
        self._put("polygon",pts,outline=stroke,fill=color,width=width,smooth=True,splinesteps=9)

    def bevel(self, x, y, r, b, color, radius=4, stroke=""):
        t = min(radius, (b-y)/3, (r-x)/3)
        self._put("polygon",(x+t,y, r-t,y, r,y+t, r,b-t, r-t,b, x+t,b, x,b-t, x,y+t),
                  outline=stroke, fill=color)

    def line(self, *xy, color=LINE, w=1):
        self._put("line", xy, fill=color, width=w, capstyle="round", joinstyle="round")

    def circle(self, x, y, r, fill="", stroke=SOFT, w=1):
        self._put("oval", (x-r, y-r, x+r, y+r), fill=fill, outline=stroke, width=w)

    def arc(self, x, y, r, start, angle, color, w):
        self._put("arc",(x-r,y-r,x+r,y+r),style=tk.ARC,start=start,extent=angle,outline=color,width=w)

    def button(self, box, key, text, active=False, fg=None, tip="", size=14, edge="", bg=None, bold=False):
        a, b, c, d = box
        self.bevel(a+1,b+1,c-1,d-1,bg or (SELECT if active else KEY),3)
        if edge:
            self.box(a+4,b+1,c-4,b+3,edge)
        self.txt((a+c)/2, (b+d)/2, text, fg or (YELLOW if active else WHITE), size,
                 bold=bold, width=c-a-7 if "\n" not in text else None)
        self.region(key, box, tip or text)

    def icon(self, kind, x, y, side, ink=SOFT):
        k = side/24
        def path(*coords):
            self.line(*(x+t*k if i%2==0 else y+t*k for i,t in enumerate(coords)),color=ink,w=1.45*k)
        def rect(a,b,c,d):
            self.box(x+a*k,y+b*k,x+c*k,y+d*k,"",ink,1.25*k)
        def dot(a,b,r,fill=""):
            self.circle(x+a*k,y+b*k,r*k,fill,ink,1.4*k)
        if kind == "power":
            self.arc(x,y+k,k*8,58,244,ink,1.6*k)
            path(0,-10,0,1)
        elif kind == "gear":
            dot(0,0,3)
            points = []
            for i in range(33):
                theta = math.pi*i/16
                radius = 10.3 if i%4 in (0,1) else 7.6
                points.extend([math.sin(theta)*radius,math.cos(theta)*radius])
            path(*points)
        elif kind == "cube":
            path(-9,-6,0,-10,9,-6,9,6,0,10,-9,6,-9,-6,0,-2,9,-6)
            path(0,-2,0,10)
        elif kind in ("sliders","wing"):
            for i, h in enumerate((-3,4,-5)):
                a = i*7-7
                path(a,-9,a,h-2)
                rect(a-2,h-2,a+2,h+2)
                path(a,h+2,a,9)
            if kind == "wing":
                path(-10,11,10,11)
        elif kind == "wheel":
            dot(0,-3,6.2)
            path(0,-3,3,-6)
            for a in (-7,0,7):
                rect(a-2,6,a+2,9)
        elif kind == "grid":
            for a in (-9,-2,5):
                for b in (-7,0,7):
                    rect(a,b-2,a+4,b+2)
        elif kind == "display":
            rect(-10,-8,10,6)
            path(0,6,0,9)
            path(-5,9,5,9)
        elif kind == "tools":
            path(-7,8,-7,-8,-1,-8)
            path(-10,-5,-7,-8,-4,-5)
            for b in (-8,-1,6):
                rect(1,b-2,8,b+2)
        elif kind == "filter":
            path(-9,-8,9,-8,2,0,2,7,-2,9,-2,0,-9,-8)
        elif kind == "kbd":
            rect(-10,-6,10,7)
            for b in (-3,0):
                for a in (-7,-3,1,5):
                    path(a,b,a+1,b)
            path(-5,4,5,4)
        elif kind == "eye":
            path(-10,0,-6,-4,0,-5,6,-4,10,0,6,4,0,5,-6,4,-10,0)
            dot(0,0,2.8)
        elif kind == "lamp":
            dot(0,-3,6)
            path(-4,4,-2,7,2,7,4,4)
            path(-2,10,2,10)
        elif kind == "save":
            path(-9,-9,5,-9,9,-5,9,9,-9,9,-9,-9)
            rect(-6,-9,3,-3)
            rect(-5,2,5,9)
        elif kind == "clock":
            dot(0,0,9)
            path(0,-6,0,0,5,3)
        elif kind == "network":
            dot(0,0,9)
            self._put("oval",(x-4*k,y-9*k,x+4*k,y+9*k),fill="",outline=ink,width=1.2*k)
            path(-8,0,8,0)
            path(-6,-5,6,-5)
            path(-6,5,6,5)
        elif kind == "file":
            path(-10,7,-10,-8,-2,-8,0,-5,9,-5,9,-2)
            path(-10,7,-7,-2,11,-2,8,7,-10,7)
        elif kind == "logo":
            if not brand.draw(self, brand.LAMP, x, y, side, side):
                # Une source sans image conserve un repère neutre et la zone tactile.
                dot(0, 0, 7)
                dot(0, 0, 2, ink)
        else:
            self.txt(x,y,kind,ink,size=19,bold=True)
