"""In-place layout gestures. Rectangles belong to a local screen, never to the show."""
from dataclasses import dataclass, replace
from time import monotonic

if __package__:
    from . import surface_views as views, surface_arrange as layout
    from .surface_preset_layout import identifier
    from .surface_paint import BAR, BLACK, CYAN, DIM, GREEN, KEY, LINE, RED, SOFT, WHITE, YELLOW
else:
    import surface_views as views
    import surface_arrange as layout
    from surface_preset_layout import identifier
    from surface_paint import BAR, BLACK, CYAN, DIM, GREEN, KEY, LINE, RED, SOFT, WHITE, YELLOW


COLS, ROWS = views.COLS, views.ROWS


def changed(panes, pane, box):
    item = replace(pane, x=box[0], y=box[1], w=box[2], h=box[3])
    result = tuple(item if w.id == pane.id else w for w in panes)
    views._validate(result)
    return result


def fitted(panes, pane, x, y, w, h):
    """Largest legal footprint at a given origin up to the requested corner."""
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        return None
    others = tuple(p for p in panes if p.id != pane.id)
    best = None
    for width,height in layout.rectangles(others,x,y,fine=True):
        if height > h:
            break
        width = min(width,w)
        if pane.kind in views.WHOLE_SIZE:
            width,height = int(width),int(height)
        if layout.fits(pane.kind,width,height):
            best = max(best or (0,0,0),(width*height,width,height))
    return (x,y,*best[1:]) if best else None


def largest(panes, pane):
    """Maximize without losing any part of the window or covering a neighbour."""
    previous = pane.x,pane.y,pane.w,pane.h
    best = (pane.w*pane.h,0,previous)
    others = tuple(p for p in panes if p.id != pane.id)
    for xi in range(int(pane.x*2)+1):
        for yi in range(int(pane.y*2)+1):
            x,y = views.half(xi),views.half(yi)
            for width,height in layout.rectangles(others,x,y,fine=True):
                if pane.kind in views.WHOLE_SIZE:
                    width,height = int(width),int(height)
                if (x+width >= pane.x+pane.w and y+height >= pane.y+pane.h
                        and layout.fits(pane.kind,width,height)):
                    best = max(best,(width*height,x+y-pane.x-pane.y,(x,y,width,height)))
    return best[-1]


@dataclass
class Drag:
    source: object
    operation: str
    pane: object
    key: str
    area: tuple
    x: float
    y: float
    origin: tuple
    moved: bool = False
    box: tuple | None = None


class Frames:
    def __init__(self, screen):
        self.s = screen
        self.v = screen.v
        self.current = self.bar = self.drag = self.last = self.bound = None
        self.undo, self.redo = [], []

    @property
    def enabled(self):
        s = self.s
        return bool(s.views.workspace) and not (s.history or s.quick or s.editing or self.v.keys or s.all_banks)

    @property
    def panes(self):
        # The oldest Preset button presents its three pools as one bank. Give
        # the visible window its own handles without converting the stored view.
        m = self.s.views
        if m.workspace == "preset" and m.panes == views.LEGACY_PRESET.panes:
            return views.PRESET_BANKS.panes
        return m.panes

    def offer_home(self):
        m = self.s.views
        return (views.layout(self.panes) == views.PRESET_BANKS.panes
                and m.can_split_presets() and len(m.targets(2)) == 1)

    def template(self):
        """Basculer entre les deux modèles sans remplacer une vue personnalisée."""
        m = self.s.views
        if (m.workspace != "preset" or m.active != 2 or len(m.targets(2)) != 1
                or getattr(self.s, "effects_tab", False)):
            return None
        panes = views.layout(m.panes)
        if panes == views.PRESET_HOME.panes:
            return views.PRESET_FAMILIES
        if panes == views.PRESET_FAMILIES.panes:
            return views.PRESET_HOME
        return None

    def state(self):
        m = self.s.views
        return (m.screen, m.active, views.layout(m.panes), m.slots.get(m.active),
                m.targets(m.active) if m.active else (), m.workspace)

    def sync(self):
        if self.state() != self.bound:
            self.undo.clear()
            self.redo.clear()
            self.last = None
            self.bound = self.state()

    def cancel(self):
        self.drag = None

    def stamp(self):
        s, v = self.s,self.v
        if not self.enabled or not v.active or v.guard.active or v.modal or v.desk.closing:
            return None
        if v.banks.menu is not None or v.banks.busy() or v.selection.setup.active:
            return None
        return (v.process, v.desk.proc, v.displays.main.screen.views.stamp, s.views.screen,
                s.box,s._first_row,v.canvas.winfo_width(),v.canvas.winfo_height(),v.display.state)

    def apply(self, panes, history=None):
        self.sync()
        m = self.s.views
        if not self.enabled or m.panes == panes or (history is None and self.panes == panes):
            return
        previous = m.panes
        if history is not None:
            # Geometry undo preserves the latest presentation of surviving windows.
            styles = {(p.id, p.kind):p for p in previous}
            panes = tuple(replace(p, picker=styles[p.id,p.kind].picker, pool=styles[p.id,p.kind].pool)
                          if (p.id,p.kind) in styles else p for p in panes)
        m.arrange_current(panes,m.stamp)
        if history is None:
            self.undo.append(previous)
            self.redo.clear()
            del self.undo[:-32]
        else:
            first,second = history
            first.pop()
            second.append(previous)
        self.bound = self.state()
        self.last = None
        self.s.selected = None
        self.v.banks.prepare(moving=True)
        self.v.request()

    def add(self, kind, box):
        panes = self.s.views.panes
        self.apply((*panes, views.new_pane(panes,identifier(panes),kind,*box)))

    def signature(self, key, area):
        self.sync()
        stamp = self.stamp()
        if stamp is None:
            return None
        return key,area,stamp,self.bound,tuple(self.undo),tuple(self.redo)

    def action(self, key):
        if not key.startswith("frame:"):
            return False
        self.sync()
        if self.stamp() is None:
            return True
        if key == "frame:home" and self.offer_home():
            self.apply(views.PRESET_HOME.panes)
        elif key in ("frame:families", "frame:dynamic"):
            target = views.PRESET_FAMILIES if key == "frame:families" else views.PRESET_HOME
            if self.template() is target:
                # Retrouver aussi les réglages des banques momentanément masquées.
                previous = next((p for p in reversed(self.undo)
                                 if views.layout(p) == target.panes), ())
                self.apply(views.preset_template(previous + self.s.views.panes, target))
        elif key == "frame:save":
            slot = self.s.views.active
            prompt = "Enregistrer cette disposition sur cet écran ?"
            if any(p.pool is not None for p in self.s.views.panes):
                prompt = ("Enregistrer les fenêtres, pages et actions des banques ? La 11 conserve sa propre disposition."
                          if self.s.views.previous_path else
                          "Enregistrer ces réglages ? Les versions 11 et antérieures ne liront plus ce fichier de vues.")
            elif any(p.key_bank != 1 for p in self.s.views.panes):
                prompt = ("Enregistrer ces fenêtres et leurs jeux de touches ? La 11 conserve sa propre disposition."
                          if self.s.views.previous_path else
                          "Enregistrer les rangées ? Les versions 11 et antérieures ne liront plus ce fichier de vues.")
            elif any(p.picker is not None for p in self.s.views.panes):
                prompt = ("Enregistrer les fenêtres et leurs onglets ? La 11 conserve sa propre disposition."
                          if self.s.views.previous_path else
                          "Enregistrer les fenêtres et leurs onglets ? Les versions 11 et antérieures ne liront plus ce fichier de vues.")
            self.v.windows._question("arrange", f"Store View {slot}   ·   {prompt}", slot)
        elif key in ("frame:undo","frame:redo"):
            a,b = (self.undo,self.redo) if key == "frame:undo" else (self.redo,self.undo)
            if a:
                self.apply(a[-1],(a,b))
        return True

    def tools(self,p,box):
        if not self.enabled:
            return
        self.sync()
        x,t,r,b = box
        dirty = self.s.views.screen in self.s.views.modified
        if self.offer_home():
            width = min((r-x)*.38, max(110,145*p.scale))
            p.button((r-width,t,r,b),"frame:home","Fenêtres",fg=CYAN,bold=True,size=14,
                     tip="Essayer Dimmer, Selection Grid, Special Dialog et Groups · Annulable")
            r -= width
        target = self.template()
        history = bool(dirty or self.undo or self.redo)
        if target and r-x >= (132 if history else 64):
            family = target is views.PRESET_FAMILIES
            width = min((r-x)*(.44 if history else .64), max(89, round(130*p.scale)))
            if not history and r-width-x < 105*p.scale:
                # Sous le titre compact, pas de demi-mot ni d’icône recouverte.
                p.box(x,t,r,b,BAR)
                width = r-x
            p.button((r-width,t,r,b), "frame:families" if family else "frame:dynamic",
                     "Familles" if family else "Dynamique", fg=CYAN, bold=True, size=14,
                     tip=("Voir ensemble groupes, couleurs, intensités, positions, gobos et faisceau"
                          if family else "Retrouver la banque dynamique et la grande grille de sélection"))
            r -= width
        if not history:
            return
        size = min((r-x)*.25,max(28,b-t))
        p.box(x,t,r,b,BAR)
        for i,(key,text,can,tip) in enumerate((
            ("undo","↶",self.undo,"Annuler la dernière modification des fenêtres"),
            ("redo","↷",self.redo,"Rétablir la disposition"),
        )):
            p.button((x+i*size,t,x+(i+1)*size,b),"frame:"+key if can else "blank",text,
                     size=17,fg=WHITE if can else DIM,tip=tip)
        left = x+2*size
        available = r-left
        if dirty:
            width = min(available, max(75,116*p.scale))
            p.button((left,t,left+width,b),"frame:save","Store View" if width>=71 else "Store",
                     fg=YELLOW,tip=f"Mémoriser la disposition de cet écran dans la vue {self.s.views.active}",size=12,bold=True)
            left += width
        if r-left > 84*p.scale:
            name = self.s.views.slots[self.s.views.active].name
            p.txt(left+9,(t+b)/2,name + ("  *" if dirty else ""),WHITE,14,"w",True,r-left-12)

    def title(self,p,box):
        """Reserve the close target on the right end of an existing header."""
        a,t,r,b = box
        width = min((r-a)/5,b-t)
        self.bar = (a,t,r-width,b)
        p.button((r-width,t,r,b),"frame:close:"+str(self.current.id),"×",fg=WHITE,bg=BAR,
                 size=20,tip="Fermer la fenêtre · Conserver les données")
        return width

    def begin(self,p,pane,box,label):
        self.current = self.bar = None
        if not self.enabled or (pane.kind=="selection" and self.v.selection.setup.active):
            return box
        self.current = pane
        self.start = len(p.hot)
        a,t,r,b = box
        ident = str(pane.id)
        if pane.kind in views.POOLS or pane.kind == "banks":
            # The pool's own first tile remains its title and settings menu.
            side = min(max(20,round(26*p.scale)),(b-t)*.5,(r-a)*.18)
            # On a single short row reserve a second, narrow column for
            # the grip. Neither × nor resize can cover the drag target.
            compact = b-t < side*2+14
            rail = side + (min(20*p.scale,side) if compact else 0)
            p.box(r-rail,t,r,b,BAR)
            self.title(p,(a,t,r,t+side))
            self.bar = None
            grip = (r-rail,t,r-side,b) if compact else (r-side,t+side,r,b-side)
            left,top,right,bottom = grip
            middle = (top+bottom)/2
            for j in (-4,0,4):
                p.line(left+(right-left)*.24,middle+j,right-(right-left)*.24,middle+j,color=SOFT)
            p.region("frame:move:"+ident,grip,"Glisser pour déplacer "+label+" · Double-clic pour agrandir")
            self.handle_side = side
            return a,t,r-rail-1,b
        self.handle_side = min(max(17,21*p.scale),(b-t)*.22)
        if pane.kind in ("selection","color"):
            return box
        height = min(max(22,23*p.scale),(b-t)*.22)
        p.box(a,t,r,t+height,BAR)
        self.title(p,(a,t,r,t+height))
        p.txt(a+10,(2*t+height)*.5,label,WHITE,12,"w",True,r-a-height-34)
        return a,t+height+1,r,b

    def finish(self,p,box,label):
        w = self.current
        if w is None:
            return False
        a,t,r,b = box
        ident = str(w.id)
        close = "frame:close:"+ident
        drag = "frame:move:"+ident
        tip = "Glisser le titre pour déplacer · Double-clic pour agrandir"
        if close not in p.names:
            # E.g. a window below its minimum pixel size, on a narrow display.
            self.title(p,(a,t,r,t+min(24,(b-t)*.28)))
        if self.bar:
            left,top,right,bottom = self.bar
            # The settings square is its own target to the left of the title.
            if w.kind == "color":
                for (x,y,z,d),name,_ in p.hot[self.start:]:
                    if name.startswith("color:") and name.endswith(":settings"):
                        left = max(left,z)
            for (x,y,z,d),name,_ in p.hot[self.start:]:
                if name not in ("blank",close) and y < bottom and d > top and z > left:
                    right = min(right,max(x,left))
            if right-left >= 24:
                p.region(drag,(left,top,right,bottom),tip)
        elif w.kind in views.BANK_TYPES:
            # Single tap on the upper part retains the pool settings action.
            title = next((q for q,name,_ in p.hot[self.start:] if name.startswith(f"pbank:w{ident}:title:")),None)
            if title:
                left,top,right,bottom = title
                p.region(drag,(left,top+(bottom-top)*.53,right,bottom),tip)
        side = self.handle_side
        p.box(r-side,b-side,r,b,BAR)
        for ratio in (.32,.54,.76):
            p.line(r-side*ratio,b-3,r-3,b-side*ratio,color=SOFT,w=1.3)
        p.region("resize:"+ident,(r-side,b-side,r,b),"Redimensionner "+label)
        self.current = self.bar = None
        return True

    def press(self,key,x,y):
        pool_title = key.startswith("pbank:w") and ":title:" in key
        row_title = key.startswith(("quickey:", "presetkey:")) and key.endswith(":edit")
        if not self.enabled or not (pool_title or row_title or
                                    key.startswith(("frame:move:","resize:","frame:close:"))):
            return False
        stamp = self.stamp()
        if stamp is None:
            return not (pool_title or row_title)
        operation = "move" if pool_title or row_title else key.split(":")[-2]
        if row_title:
            # Old layouts may show the same set twice. Move only the one held.
            pane = self.s.views.at(*self.s.fine_cell(x, y))
            if pane is None or pane.kind not in ("preset_keys", "quickeys"):
                return True
        else:
            number = int(key.split(":")[1][1:] if pool_title else key.split(":")[-1])
            pane = next((p for p in self.panes if p.id == number),None)
        if pane is None:
            return True
        name,_,area = self.v.paint.hit(x,y)
        if name == key:
            self.drag = Drag(stamp, operation, pane, key, area, x, y, self.s.fine_cell(x,y))
            self.s.gesture = ("frame",*self.drag.origin,self.s.box)
        return True

    def second_contact(self,x,y):
        """Resize on the second contact. Consume both releases, even on a rejected size."""
        held = self.drag
        if held is None:
            return False
        s = self.s
        valid = held.operation=="move" and not held.moved and held.source==self.stamp()
        s.cancel()
        self.last = None
        if valid:
            tx,ty = s.cell(x,y)
            if 0 <= tx < COLS and 0 <= ty < ROWS:
                w = held.pane
                box = fitted(self.panes,w,w.x,w.y,*s.resized(w,x,y))
                if box:
                    self.apply(changed(self.panes,w,box))
                else:
                    self.v.reject("Taille impossible · Choisis le coin en bas à droite.")
        self.v.request()
        return True

    def motion(self,x,y):
        held = self.drag
        if not held:
            return False
        held.box = None
        if held.source != self.stamp():
            self.s.cancel()
            self.v.request()
            return True
        dx,dy = x-held.x,y-held.y
        if dx*dx+dy*dy >= 16:
            held.moved = True
        if held.operation=="close" or not held.moved:
            return True
        s = self.s
        tx,ty = s.fine_cell(x,y,held.origin)
        if 0 <= tx < COLS and 0 <= ty < ROWS:
            pane = held.pane
            sx,sy = held.origin
            if held.operation == "resize":
                target = (pane.x,pane.y,*s.resized(pane,x,y))
            else:
                # Preserve the grabbed point, including a grip on the far right.
                target = (max(0,views.canonical(pane.x+tx-sx)),
                          max(0,views.canonical(pane.y+ty-sy)),pane.w,pane.h)
            held.box = fitted(self.panes,pane,*target)
            if held.box and held.operation == "move":
                a,t,width,height = held.box
                if not (a<=tx<a+width and t<=ty<t+height):
                    held.box = None
        self.v.request()
        return True

    def release(self,x,y):
        held = self.drag
        if held is None:
            return False
        self.motion(x,y)
        s = self.s
        same = self.drag is held and self.stamp() == held.source
        s.cancel()
        self.v.request()
        if not same:
            return True
        panes = self.panes
        if held.moved:
            self.last = None
            if held.box:
                self.apply(changed(panes,held.pane,held.box))
            elif held.operation != "close":
                self.v.reject("Pas assez de place ici · La fenêtre reste à sa position.")
            return True
        key,_,area = self.v.paint.hit(x,y)
        if (key,area) != (held.key,held.area):
            return True
        if held.key.startswith("pbank:"):
            self.v.banks.action(held.key)
        elif held.key.startswith(("quickey:", "presetkey:")):
            self.v.quickeys.action(held.key)
        elif held.operation == "close":
            self.apply(tuple(pane for pane in panes if pane.id != held.pane.id))
        elif held.operation == "move":
            now = monotonic()
            if self.last and self.last[:2] == (held.source,key) and 0 <= now-self.last[2] < .42:
                self.last = None
                self.apply(changed(panes,held.pane,largest(panes,held.pane)))
            else:
                self.last = (held.source,key,now)
        return True

    def preview(self,p):
        held = self.drag
        if not held or not held.moved or held.operation == "close":
            return
        s = self.s
        step = 2 if held.operation=="resize" and held.pane.kind in views.WHOLE_SIZE else 1
        for col in range(0,COLS*2+1,step):
            for row in range(0,ROWS*2+1,step):
                x,y,_,_ = s.rect(views.half(col),views.half(row),0,0)
                dot = 1 if col%2 or row%2 else 2
                p.circle(x-1,y-1,dot,SOFT,BLACK)
        pane = held.pane
        box = held.box or (pane.x,pane.y,pane.w,pane.h)
        a,t,r,b = s.rect(*box)
        color = GREEN if held.box else RED
        p.box(a,t,r,b,"",color,3)
        text = f"{box[2]} × {box[3]}" if held.box else "Zone occupée"
        p.box(a+3,t+3,a+min(r-a-2,125),t+min(26,b-t-3),BAR)
        p.txt(a+8,t+14,text,color,13,"w",True,width=r-a-14)
