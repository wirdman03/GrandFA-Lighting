"""Local Preset encoder context. The picker owns all conversion and writes."""
from dataclasses import dataclass
from time import monotonic

if __package__:
    from .surface_paint import BLACK, BAR, DARK, KEY, SOFT, WHITE, DIM, YELLOW
else:
    from surface_paint import BLACK, BAR, DARK, KEY, SOFT, WHITE, DIM, YELLOW


@dataclass
class Contact:
    axis: str
    area: tuple
    stamp: tuple
    start: float
    when: float
    step: float
    delta: float = 0


class PresetConsole:
    def __init__(self, view):
        self.v = view
        self.deck = False
        self.rotaries = True
        self.drag = None

    def cancel(self):
        self.drag = None

    def on_page(self):
        v = self.v
        return (not v.keys and v.encoders and v.display.state.screen_encoder and v.screen.preset_home
                and not v.screen.all_banks and not v.screen.uses("playbacks"))

    def show_deck(self):
        return self.deck and self.on_page()

    def context(self):
        v = self.v
        return (self.on_page() and v.screen.uses("color") and v.color.mode == "CIE"
                and not v.timing.layer and not v.relative and not v.timing.is_step and not v.timing.overall)

    def active(self):
        return self.rotaries and self.context()

    def stamp(self):
        v = self.v
        if self.active() and v.active and not v.modal and v.live and not v.guard.active:
            state = v.color.cie_stamp()
            if state is not None:
                return (v.process, v.screen.views.stamp, v.screen.views.screen, v.data.revision,
                        v.canvas.winfo_width(), v.canvas.winfo_height(), v.display.state, state)
        return None

    def begin(self, key):
        if self.on_page() and (key or "").startswith("color:"):
            self.rotaries = True

    def action(self, key):
        if not self.on_page():
            return False
        if key.startswith("feature:") or key in ("bar:absolute", "bar:relative", "bar:motion", "bar:steps"):
            self.rotaries = False
        if key == "prenc:context":
            self.rotaries = not self.rotaries
        elif key in ("prenc:constant", "prenc:space", "prenc:quality"):
            if self.active():
                self.v.color.action("color:cie:" + key[6:])
        else:
            return False
        self.cancel()
        self.v.request()
        return True

    def press(self, name, area, event):
        self.begin(name)
        if name not in ("prenc:x", "prenc:y", "prenc:B"):
            return False
        stamp = self.stamp()
        if stamp is not None:
            fine = bool(getattr(event,"state",0) & 1)
            self.drag = Contact(name[-1], area, stamp, event.y, monotonic(), .0002 if fine else .002)
        return True

    def motion(self, x, y):
        held = self.drag
        if held is None:
            return False
        diff = held.start-y
        held.delta = min(1., max(-1., diff*held.step)) if abs(diff) >= 3 else 0
        self.v.request()
        return True

    def release(self, x, y):
        held = self.drag
        if held is None:
            return False
        self.motion(x, y)
        self.cancel()
        a, t, r, b = held.area
        if (held.delta and a <= x < r and 0 <= y < self.v.canvas.winfo_height()
                and 0 <= monotonic()-held.when < 10 and held.stamp == self.stamp()
                and self.v.paint.names.get("prenc:"+held.axis) == held.area):
            self.v.color.cie_nudge(held.axis, held.delta, held.stamp[-1])
        self.v.request()
        return True

    def wheel(self, key, up, fine):
        if key in ("prenc:x", "prenc:y", "prenc:B"):
            stamp = self.stamp()
            if stamp is not None and self.drag is None:
                self.v.color.cie_nudge(key[-1], (.0001 if fine else .001) * (1 if up else -1), stamp[-1])

    def draw(self, p, left, first, end, second, bottom):
        v = self.v
        width = end-left
        field = width/5
        band = first+(second-first)*.5
        p.button((left,first,left+field,second),"prenc:context","Mode\nCIE",True,
                 size=12,tip="Revenir aux attributs de la fonction sélectionnée")
        p.button((left+field,first,left+2*field,second),"prenc:constant","Constant\nBrightness",
                 v.color.cie_constant,size=12,tip="Conserver la luminance calculée")
        space = "Linear" if v.color.cie_linear else "sRGB"
        p.button((left+2*field,first,left+3*field,second),"prenc:space","Color Space\n"+space,
                 v.color.cie_linear,size=12,tip="Changer l’espace de calcul du mix théorique")
        p.box(left+3*field,first,end,second,BLACK)
        p.txt(end-5,band,"Special Dialog  ·  CIE",SOFT,12,"e",width=field*2-10)
        values = v.color.cie_values()
        stamp = self.stamp()
        for i, axis in enumerate(("x","y","B","Q")):
            x = left+i*field
            right = x+field
            mid = (bottom+second)/2
            value = values[i]
            ready = stamp is not None and value is not None
            angle = self.drag if self.drag and self.drag.axis == axis and self.drag.stamp == stamp else None
            ink = YELLOW if angle else WHITE if ready else DIM
            p.bevel(x+1,second+2,right-1,bottom-2,KEY,4,BAR)
            p.box(x+2,mid,right-2,bottom-3,DARK)
            cx = (x+right)*.5
            p.txt(cx,second+(bottom-second)*.23,axis,ink,14,bold=True)
            radius = min(field*.155,(bottom-second)*.194)
            dial = x+radius*1.3
            p.circle(dial,mid,radius,ink,BLACK)
            p.circle(dial,mid,radius*.69,"#97979d",ink)
            p.circle(dial,mid,radius*.55,"#d2d2d7" if ready else BAR,BLACK)
            label = "—" if value is None else f"{value:.3f}"
            if angle and angle.delta:
                label = f"{angle.delta:+.4f}"
            p.txt(right-5,second+(bottom-second)*.79,label,ink,12,"e",width=field-9,mono=True)
            if axis == "Q":
                p.region("prenc:quality",(x,second,right,bottom),"Q indisponible sans données spectrales")
            elif ready:
                p.region("prenc:"+axis,(x,second,right,bottom),
                         axis+" · Glisser verticalement ou tourner la molette · Maj pour le réglage fin")
        v.cursor.draw(p,(end-field,second,end,bottom))
