"""Édition isolée de la vue Preset. Les modifications restent locales jusqu’à Store View."""
from dataclasses import replace

if __package__:
    from . import surface_arrange as arrange, surface_views as views
    from .surface_paint import BLACK, BAR, KEY, DARK, EMPTY, SOFT, WHITE, LINE, DIM, CYAN, GREEN, RED, YELLOW
else:
    import surface_arrange as arrange
    import surface_views as views
    from surface_paint import BLACK, BAR, KEY, DARK, EMPTY, SOFT, WHITE, LINE, DIM, CYAN, GREEN, RED, YELLOW


def identifier(panes):
    used = {p.id for p in panes}
    return next(i for i in range(1, len(used)+2) if i not in used)


def with_keys(panes, *, another=False):
    """Make one row available without dropping any existing pane or its ID."""
    if not another and any(w.kind == "preset_keys" for w in panes):
        return panes
    key = views.new_pane(panes, identifier(panes), "preset_keys", 0, views.ROWS-1, views.COLS, 1)
    if another:
        for y in reversed(range(views.ROWS)):
            if arrange.free(panes, 0, y, views.COLS, 1):
                return (*panes, replace(key, y=y))
    # A one-row pool such as Groups may already occupy the bottom. Shift it
    # up with the other panes below a row that can shrink as a whole.
    for row in reversed(range(views.ROWS)):
        crossing = [w for w in panes if w.y <= row < w.y+w.h]
        if row < views.ROWS-1 and not crossing:
            continue
        try:
            proposal = tuple(replace(w, h=w.h-1) if w in crossing else
                             replace(w, y=w.y-1) if w.y > row else w for w in panes) + (key,)
            views._validate(proposal)
        except ValueError:
            continue
        return proposal
    raise ValueError("Libère la dernière rangée ou dessine une zone et choisis Preset Keys.")


def available(panes):
    # Prefer a broad free area. On a fragmented grid every type offered must actually fit.
    blocks = []
    for yi in range(2*views.ROWS):
        for xi in range(2*views.COLS):
            x,y = views.half(xi),views.half(yi)
            for width,height in arrange.rectangles(panes,x,y,fine=True):
                w,h = int(width),int(height)
                if arrange.fits("group", w, h):
                    blocks.append((w*h,w,-y,-x))
    if blocks:
        _, _, ny, nx = max(blocks)
        return -nx, -ny
    raise ValueError("Grille pleine. Réduis une fenêtre, remplace-la ou touche New.")


class Editor:
    def __init__(self, screen):
        self.s = screen
        self.v = screen.v
        self.reset()

    def reset(self):
        self.bound = self.slot = None
        self.caption = ""
        self.panes = ()
        self.past, self.future = [], []
        self.selected = self.replace = None
        self.wish = ""
        self.notice = ""
        self.generation = 0
        self.session = object()
        self.cancel()

    @property
    def active(self):
        return self.bound is not None

    def cancel(self):
        self.drag = self.preview = None

    def open(self):
        s, v, m = self.s, self.v, self.s.views
        if (self.active or v.modal or s.quick or s.history or s.editing or s.all_banks
                or not m.workspace or v.guard.active or v.keys):
            return
        if m.dirty or m._reload_required:
            v.reject("Relis les vues avant de modifier la disposition.")
            return
        v.blur()
        self.reset()
        s.target = s.selected = None
        s.editing = True
        v.section.latched = False
        self.bound = m.stamp
        self.slot = m.active
        self.caption = f"{self.slot} {m.slots[self.slot].name}"
        self.panes = m.panes
        v.canvas.focus_set()
        v.request()

    def current(self):
        return self.active and self.s.editing and self.s.views.stamp == self.bound

    def signature(self, key, area):
        board = self.v.displays.main.screen.views.stamp
        return (key,area,self.session,self.generation,self.s.views.screen,id(board),board,
                self.v.process,self.v.desk.proc,self.v.modal,self.s.box)

    def changed(self, panes, selected=None):
        views._validate(panes)
        if self.panes != panes:
            self.past = (self.past[-31:] + [(self.panes, self.selected)])
            self.future = []
            self.panes = panes
        self.selected = selected
        self.wish = self.notice = ""
        self.replace = None
        self.generation += 1
        self.v.request()

    def pane(self, ident=None):
        return next((w for w in self.panes if w.id == (self.selected if ident is None else ident)), None)

    def install(self, kind, box):
        if not self.current():
            raise ValueError("La vue a changé sur un autre écran.")
        if self.replace is not None:
            old = self.pane(self.replace)
            if old is None or box != (old.x, old.y, old.w, old.h):
                raise ValueError("Choisis à nouveau la fenêtre.")
            item = old if kind == old.kind else views.new_pane(self.panes, old.id, kind, *box)
            panes = tuple(item if w.id == old.id else w for w in self.panes)
            new = old.id
        else:
            new = identifier(self.panes)
            panes = (*self.panes, views.new_pane(self.panes, new, kind, *box))
        self.changed(panes, new)

    def open_windows(self, box=None, change=False):
        self.replace = None
        if change:
            old = self.pane()
            if not old:
                raise ValueError("Sélectionne d’abord une fenêtre.")
            self.replace = old.id
            box = (old.x,old.y,old.w,old.h)
        self.v.windows.add(*(box or available(self.panes)))
        if self.v.windows.mode == "add":
            self.v.windows.tab = 2

    def undo(self, first, last):
        if first:
            last.append((self.panes,self.selected))
            self.panes,self.selected = first.pop()
            self.replace = None
            self.generation += 1

    def escape(self):
        if self.wish:
            self.wish = ""
        elif self.panes != self.s.views.panes and self.current():
            self.wish = "cancel"
        else:
            self.s.leave()
        self.generation += 1
        self.v.request()
        return "break"

    def used_banks(self):
        return {w.key_bank for w in self.panes if w.kind == "preset_keys" and w.id != self.selected}

    def select_bank(self, name):
        target = self.pane()
        if not target or target.kind != "preset_keys":
            return
        if name == "bank":
            self.wish = "bank"
            return
        number = next((n for n in range(1, views.MAX_PANES+1) if name == f"bank:{n}"), None)
        if number is None or number in self.used_banks():
            return
        item = replace(target, key_bank=number)
        self.changed(tuple(item if w.id == self.selected else w for w in self.panes), target.id)
        self.notice = f"Preset Keys   ·   Jeu {number}   ·   Affecter pour modifier ses neuf touches."

    def act(self, name):
        if not self.active:
            return
        self.cancel()
        self.generation += 1
        self.notice = ""
        try:
            if name == "close":
                self.escape()
            elif name == "back":
                self.wish = ""
            elif name == "confirm" and self.wish == "cancel":
                self.s.leave()
            elif not self.current():
                raise ValueError("La vue a changé ailleurs. Ferme le brouillon et rouvre la vue.")
            elif name == "confirm" and self.wish == "save":
                self.wish = ""
                result = self.s.views.replace_active_saved(self.slot, self.panes, self.bound)
                message = f"Vue {self.slot} enregistrée   ·   {result.name}"
                self.s.leave()
                self.v.windows._message(message)
            elif self.wish == "bank" and name.startswith("bank:"):
                self.select_bank(name)
            elif self.wish:
                return
            elif name == "bank":
                self.select_bank(name)
            elif name == "save":
                if not self.panes:
                    raise ValueError("Ajoute une fenêtre avant de mémoriser la vue.")
                if self.panes == self.s.views.panes and self.s.views.screen not in self.s.views.modified:
                    self.s.leave()
                else:
                    self.wish = "save"
            elif name == "undo":
                self.undo(self.past,self.future)
            elif name == "redo":
                self.undo(self.future,self.past)
            elif name == "keys":
                panes = with_keys(self.panes, another=True)
                target = panes[-1]
                self.changed(panes,target.id)
                self.notice = f"Preset Keys   ·   Jeu {target.key_bank}   ·   Touche Affecter pour choisir les raccourcis."
            elif name == "assign":
                target = self.pane()
                if not target or target.kind not in ("preset_keys","quickeys"):
                    raise ValueError("Choisis une rangée de touches dans la grille.")
                keys = self.v.quickeys.for_bank(target.key_bank) if target.kind == "preset_keys" else self.v.quickeys
                if not keys.edit_layout():
                    raise ValueError("Touche indisponible. Termine la saisie en cours.")
            elif name == "new":
                self.changed(())
            elif name == "factory":
                self.changed(views.preset_template(self.panes, views.PRESET_HOME))
            elif name == "families":
                self.changed(views.preset_template(self.panes, views.PRESET_FAMILIES))
            elif name == "all":
                self.changed(views.PRESET_BANKS.panes)
            elif name == "remove" or name.startswith("close:"):
                target = (self.pane() if name == "remove" else
                          next((w for w in self.panes if name == f"close:{w.id}"), None))
                if not target:
                    raise ValueError("Sélectionne d’abord une fenêtre.")
                self.changed(tuple(w for w in self.panes if w.id != target.id))
            elif name in ("add","replace"):
                self.open_windows(change=name=="replace")
        except (ValueError,OSError) as exc:
            self.notice = str(exc) if isinstance(exc, ValueError) else "Enregistrement non confirmé. Relis les vues."
        self.v.request()

    def press(self, key, x, y):
        if not self.current() or self.wish or not key or not key.startswith("pdrag:"):
            return False
        _, action, slot = key.split(":")
        self.selected = int(slot) or None
        self.notice = ""
        self.drag = (action,self.s.fine_cell(x,y),self.s.box,self.panes,self.generation)
        self.v.request()
        return True

    def motion(self, x, y):
        if not self.drag:
            return False
        op, (sx,sy), area, panes, generation = self.drag
        self.preview = None
        if not self.current() or area != self.s.box or panes != self.panes or self.generation != generation:
            return True
        tx,ty = self.s.fine_cell(x,y,(sx,sy))
        if not (0 <= tx < views.COLS and 0 <= ty < views.ROWS):
            self.v.request()
            return True
        pane = self.pane()
        if op == "new":
            box = self.s.drawn(sx,sy,x,y)
            valid = arrange.free(panes,*box)
        elif pane:
            if op == "size":
                box = pane.x,pane.y,*self.s.resized(pane,x,y)
            else:
                box = views.canonical(pane.x+tx-sx),views.canonical(pane.y+ty-sy),pane.w,pane.h
            others = tuple(w for w in panes if w.id != self.selected)
            valid = arrange.free(others,*box) and arrange.fits(pane.kind,*box[2:])
            if op == "move" and not valid:
                # Exchanging two occupied regions must respect both minimum sizes.
                target = next((other for other in others if other.contains(tx,ty)),None)
                if (target and arrange.fits(pane.kind,target.w,target.h)
                        and arrange.fits(target.kind,pane.w,pane.h)):
                    op = "swap"
                    box = target.x,target.y,target.w,target.h
                    valid = True
        else:
            return True
        self.preview = op, box, valid
        self.v.request()
        return True

    def release(self, x, y):
        if not self.motion(x,y):
            return False
        result = self.preview
        self.cancel()
        if result:
            op, box, valid = result
            if not valid:
                self.notice = "Déplacement refusé. Vérifie les dimensions et les cases libres."
            elif op == "new":
                self.open_windows(box[:2] if max(box[2:])<=1 else box)
            elif op == "swap":
                source = self.pane()
                target = next(w for w in self.panes if (w.x,w.y,w.w,w.h) == box)
                swapped = {target.id: replace(target,x=source.x,y=source.y,w=source.w,h=source.h),
                           source.id: replace(source,x=box[0],y=box[1],w=box[2],h=box[3])}
                self.changed(tuple(swapped.get(w.id,w) for w in self.panes),source.id)
            else:
                pane = self.pane()
                updated = replace(pane,x=box[0],y=box[1],w=box[2],h=box[3])
                self.changed(tuple(updated if w == pane else w for w in self.panes),pane.id)
        self.v.request()
        return True

    def draw(self, p, box):
        x,y,r,b = box
        s = p.scale
        width = r-x
        line = min(round(38*s), (b-y)*.144)
        footer = min(round(32*s), (b-y)*.104)
        p.box(x,y,r,b,BLACK)
        p.region("blank",box)
        def button(action, label, l, t, end, bottom, *, enabled=True, active=False, fg=None, tip=""):
            p.button((l,t,end,bottom),"pedit:"+action if enabled else "blank",label,
                     active=active,fg=fg if enabled else DIM,tip=tip,size=13,bold=True,
                     edge=CYAN if active else "",bg=None if enabled else EMPTY)
        head = x + min(width*.33,round(250*s))
        p.box(x,y,head,y+line,BAR)
        p.box(x+1,y+2,x+5,y+line-2,CYAN)
        p.txt(x+12*s,y+line*.5,"Edit View   /   "+self.caption,WHITE,15,"w",True,head-x-18*s)
        actions = (("new","New"),("factory","Départ"),("families","Familles"),("undo","Undo"),("redo","Redo"),
                   ("save","Store View"),("close","Fermer"))
        weights = (7,9,11,7,7,14,9)
        unit = (r-head)/sum(weights)
        for i,(action,title) in enumerate(actions):
            end = head+unit*weights[i]
            ok = bool(self.past) if action=="undo" else bool(self.future) if action=="redo" else True
            button(action,title,head,y,end,y+line,enabled=ok,active=action=="save",fg=CYAN if action=="save" else WHITE)
            head = end
        y += line
        selected = self.pane()
        options = (("add","Add Window",True),("replace","Remplacer",bool(selected)),
                   ("remove","Delete",bool(selected)),("all","Banques",True),
                   ("keys","+ Preset Keys",True),("assign","Affecter",bool(selected and selected.kind in ("quickeys","preset_keys"))))
        if selected and selected.kind == "preset_keys":
            options += (("bank", f"Jeu {selected.key_bank}  ▾", True),)
        step = width / len(options)
        for i,(action,title,ok) in enumerate(options):
            button(action,title,x+i*step,y,x+(i+1)*step,y+line,enabled=ok,fg=CYAN if i in (0,4,5,6) else WHITE)
        self.s.box = x,y+line,r,b-footer
        p.region("pdrag:new:0",self.s.box,"Touche ou trace un rectangle pour ouvrir Add Window")
        for col in range(views.COLS):
            for row in range(views.ROWS):
                a,t,c,d = self.s.rect(col,row,1,1)
                p.box(a,t,c,d,DARK if (col+row)%2 else EMPTY)
                p.line(a+2,t+6,a+2,t+2,a+6,t+2,color=LINE)
                for mx,my in (((a+c)/2,t+2),(a+2,(t+d)/2),((a+c)/2,(t+d)/2)):
                    p.circle(mx,my,1,SOFT,LINE)
        for pane in self.panes:
            a,t,c,d = self.s.rect(pane.x,pane.y,pane.w,pane.h)
            focus = pane.id == self.selected
            keys = pane.kind in ("preset_keys","quickeys")
            tint = YELLOW if focus else CYAN if keys else SOFT
            p.bevel(a,t,c,d,"#264144" if keys else KEY,4,tint if focus else LINE)
            title = "Special Dialog" if pane.kind == "color" else self.s.titles[pane.kind]
            if pane.kind == "preset_keys":
                title = f"Jeu {pane.key_bank}   ·   Preset Keys"
            hh = min(d-t,round(31*s))
            p.box(a+2,t+2,c-2,t+hh-1,BAR)
            assign = keys and focus and c-a > 233*s
            p.txt(a+9*s,t+hh/2,title,tint,14,"w",True,c-a-(141 if assign else 38)*s)
            if d-t > 67*s:
                p.txt((a+c)/2,(t+hh+d)/2,f"{pane.w} × {pane.h}",SOFT,14)
            p.region(f"pdrag:move:{pane.id}",(a,t,c,d),"Déplacer "+title)
            if assign:
                button("assign", "Affecter",c-128*s,t+1,c-32*s,t+hh-1,fg=CYAN)
            grab = min(28*s,(c-a)*.32,(d-t)*.48)
            button(f"close:{pane.id}", "×", c-30*s,t,c,t+grab,tip="Fermer cette fenêtre sans effacer ses données")
            for fraction in (.27,.49,.71):
                p.line(c-grab*fraction,d-3,c-3,d-grab*fraction,color=tint,w=1.5*s)
            p.region(f"pdrag:size:{pane.id}",(c-grab,d-grab,c,d),"Redimensionner "+title)
        note = self.notice or "Trace une zone vide, glisse une fenêtre ou tire son angle. Les touches se sauvegardent séparément."
        if self.preview:
            op,(cx,cy,w,h),valid = self.preview
            tone = GREEN if valid else RED
            if 0 <= cx < views.COLS and 0 <= cy < views.ROWS and w>0 and h>0:
                a,t,c,d = self.s.rect(cx,cy,min(w,views.COLS-cx),min(h,views.ROWS-cy))
                p.line(a,t,c,t,c,d,a,d,a,t,color=tone,w=2*s)
            note = "Échanger les deux fenêtres" if op=="swap" else f"{w} × {h}" if valid else "Emplacement occupé ou fenêtre trop petite"
        p.box(x,b-footer,r,b,BAR)
        p.txt(x+10*s,b-footer/2,note,CYAN if self.notice else WHITE,13,"w",width=width-20*s)
        if self.wish == "bank" and selected and selected.kind == "preset_keys":
            p.region("blank",box)
            w,h = min(width-8,610*s),min(b-y-6,316*s)
            a,top = (x+r-w)/2,(y+b-h)/2
            col, row = w/6, h/6
            p.box(a-2,top-2,a+w+2,top+h+2,BLACK)
            p.box(a,top,a+w,top+h,BAR)
            p.txt(a+10*s,top+row/2,"Preset Keys   /   Choisir un jeu de neuf touches",YELLOW,15,
                  "w",True,w-row-18*s)
            button("back","×",a+w-row,top,a+w,top+row,tip="Revenir à la disposition")
            used = self.used_banks()
            for number in range(1, views.MAX_PANES+1):
                j,i = divmod(number-1,6)
                enabled = number not in used
                button(f"bank:{number}",str(number),a+i*col,top+(j+1)*row,
                       a+(i+1)*col,top+(j+2)*row,enabled=enabled,
                       active=number == selected.key_bank,tip="Choisir ce jeu" if enabled else "Déjà affiché")
            p.txt(a+w/2,top+5.5*row,"Les jeux grisés sont déjà affichés. Chaque jeu est commun aux vues du poste.",
                  SOFT,12,width=w-14)
            return
        if self.wish:
            p.region("blank",box)
            save = self.wish == "save"
            a,t,c,d = self.s.box
            mid = (a+c)/2
            size = min(width-8,442*s)
            high = min(d-t-6,154*s)
            top = (t+d-high)/2
            a,c = mid-size/2,mid+size/2
            p.box(a-2,top-2,c+2,top+high+2,BLACK)
            p.box(a,top,c,top+high,BAR)
            p.txt(mid,top+high*.16,"Store View   /   "+self.caption if save else "Fermer Edit View",YELLOW,16,bold=True,width=size-18)
            title = f"Enregistrer la disposition affichée sur le bouton {self.slot} ?" if save else "Abandonner les changements de disposition ?"
            p.txt(mid,top+high*.42,title,WHITE,14,width=size-22)
            button("back","Retour",a+3,top+high*.63,mid-1,top+high-3)
            button("confirm","Enregistrer" if save else "Abandonner",mid+1,top+high*.63,c-3,top+high-3,active=True)
