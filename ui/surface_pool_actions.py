"""Menu d’une case de banque. L’appui qui ouvre le menu ne rappelle jamais son contenu."""
from time import monotonic
import re

if __package__:
    from . import surface_preset_pools as pools, surface_pool_grid as grid
    from .surface_presets import translate_preset
    from .surface_paint import KEY, BLACK, SOFT, YELLOW, CYAN, WHITE, RED, DARK, DIM
else:
    import surface_preset_pools as pools
    import surface_pool_grid as grid
    from surface_presets import translate_preset
    from surface_paint import KEY, BLACK, SOFT, YELLOW, CYAN, WHITE, RED, DARK, DIM

HOLD = 550
MODAL = "poolcase"
PREFIX = "case:"
CHANGES = {"copy":"Copy", "move":"Move", "delete":"Delete"}
SLOT = re.compile(r"pbank:slot:([0-9]):([1-9][0-9]{0,4})")


class CaseActions:
    def __init__(self, v):
        self.v = v
        self.timer = self.held = self.context = None
        self.swipe = self.hover = None
        self.query = self.plan = self.reviewed = None
        self.serial = 0
        self.panel = "main"
        self.picking = False
        self.targets = {}

    def cancel_hold(self, *, drop=False):
        if self.timer is not None:
            self.v.root.after_cancel(self.timer)
            self.timer = None
        if drop and self.held:
            self.v.focused = None
        self.held = None
        self.swipe = self.hover = None

    def close(self, refresh=True):
        self.cancel_hold(drop=True)
        self.context = None
        self.targets.clear()
        self.picking = False
        self.query = self.plan = self.reviewed = None
        self.serial += 1
        if self.v.modal == MODAL:
            self.v.modal = None
            self.v.focused = None
            if refresh:
                self.v.request()

    def back(self):
        if self.picking and self.valid():
            self.pick("pick")
        elif self.panel != "main" and self.valid():
            self.set_panel("main")
        else:
            self.close()
        return "break"

    def target(self, key):
        if not key or not key.startswith("pbank:"):
            return None
        owner = self.v.banks
        pool, op = owner.resolve(key)
        match = SLOT.fullmatch(op)
        if not match or not pool or owner.menu is not None or not pool.current():
            return None
        row, slot = map(int, match.groups())
        if (slot >= min(pools.LAST + 1, pool.first+pool.capacity) or slot < pool.first
                or not pool.top <= row < pool.top + pool.rows
                or (pool.family is not None and row != pool.family)):
            return None
        return pool, row, slot

    def watch(self, key, area, event):
        if not area or not self.v.focused or not self.target(key):
            return
        self.held = key, area, event.x, event.y, self.v.focused, monotonic()
        self.timer = self.v.root.after(HOLD, self.held_open)

    def swipe_target(self, event):
        if not self.swipe or self.panel != "main" or not self.valid():
            return None
        x, y = self.swipe
        a,t,r,b = self.anchor
        # The menu is clamped at the edges of the desk. The opening finger
        # can therefore already cover Store or Delete. Require a real exit.
        if ((a <= event.x < r and t <= event.y < b)
                or (event.x-x)**2+(event.y-y)**2 < max(10, self.v.paint.scale*11)**2):
            return None
        key, _, box = self.v.paint.hit(event.x,event.y)
        if key and key.startswith(PREFIX) and key[len(PREFIX):] in (
                "store","label","delete","setting","assign","move","copy"):
            return key, box
        return None

    def moved(self, event):
        if self.swipe:
            hit = self.swipe_target(event)
            if hit != self.hover:
                self.hover = hit
                self.v.request()
            return True
        if self.held:
            key, area, x, y, _, _ = self.held
            name, _, now = self.v.paint.hit(event.x, event.y)
            radius = max(8, self.v.paint.scale*9)
            if (name, now) != (key, area) or (event.x-x)**2+(event.y-y)**2 > radius**2:
                self.cancel_hold(drop=True)

    def released(self, event):
        if self.swipe:
            # A release alone can never select an item behind a clipped menu.
            hit = self.swipe_target(event)
            selected = self.hover
            self.cancel_hold(drop=True)
            self.v.request()
            if hit and hit == selected:
                self.action(hit[0])
            elif not self.valid():
                self.close()
            return True
        self.moved(event)
        if self.held and (monotonic()-self.held[-1])*1000 >= HOLD:
            # A busy window may receive the release before the scheduled callback.
            self.held_open(track=False)
            return True
        self.cancel_hold()
        return False

    def held_open(self, *, track=True):
        if not self.held:
            return
        v = self.v
        key, area, x, y, old, _ = self.held
        same = v.focused == old
        self.cancel_hold(drop=True)
        name, _, now = v.paint.hit(x, y)
        if same and (name, now) == (key, area) and old == v.signature(key, area):
            self.open(key, area)
            if track and self.valid() and self.panel == "main":
                self.swipe = x, y

    def secondary(self, event):
        v = self.v
        if not v.active or v.guard.active:
            return
        if v.modal == MODAL:
            self.close()
            return "break"
        if v.modal or v.keys:
            return
        name, _, box = v.paint.hit(event.x, event.y)
        if not self.target(name):
            return
        v.blur()
        v.canvas.focus_set()
        self.open(name, box)
        return "break"

    def open(self, key, area, *, storing=False):
        v = self.v
        hit = self.target(key)
        if not hit or not area:
            return
        if v.entry.get().strip() and not storing:
            v.reject("Termine la commande avant d’ouvrir le menu de la case.")
            return
        pool, row, slot = hit
        v.banks.focus = pool
        self.pool, self.row, self.slot = pool, row, slot
        self.cell = pool.cell(row, slot)
        self.anchor = area
        v.focused = None
        v.modal = MODAL
        self.context = self.stamp()
        if not self.context:
            self.close()
            return
        self.set_panel("main")
        if storing and self.cell and self.cell.kind == "G":
            self.check_color()

    def stamp(self):
        v = self.v
        if (not v.active or not v.live or v.guard.active or v.keys or v.modal != MODAL
                or v.banks.busy() or v.banks.panes.get(self.pool.pane_id) is not self.pool
                or self.pool.review is None or self.pool.review != self.pool.stamp(display=True)
                or self.pool.issue or self.pool.cell(self.row, self.slot) != self.cell):
            return None
        return (v.banks.identity(), self.pool.stamp_key(), v.context(), v.feature,
                v.displays.line_revision, v.entry.get(), v.canvas.winfo_width(), v.canvas.winfo_height())

    def valid(self):
        return bool(self.context and self.context == self.stamp())

    def tick(self):
        if self.context and not self.valid():
            self.close()
        elif (self.query and monotonic() >= self.query[1]) or (self.plan and monotonic() >= self.expires):
            self.refuse_color("Lecture expirée. Relis la case.")

    def check_color(self):
        self.set_panel("color")
        v = self.v
        tag = next(pools.TAGS)
        rev = v.data.revision
        self.query = tag, monotonic()+4, rev
        if not v.desk.poll_display(f"POOLPLAN {tag} {rev} G {self.slot} OVERWRITE"):
            self.refuse_color("Lecture indisponible. Relis les presets.")

    def refuse_color(self, reason):
        self.error = reason
        self.query = self.plan = self.reviewed = None
        self.serial += 1
        self.v.request()

    def receive(self, line):
        if not line.startswith(("OK POOLPLAN #", "ERR POOLPLAN #")):
            return False
        if not self.query or self.panel != "color":
            return True
        tag, until, revision = self.query
        words = line.split(" ", 3)
        if words[2] != f"#{tag}" or not self.valid():
            return True
        if monotonic() >= until:
            self.refuse_color("Lecture expirée. Relis la case.")
        elif words[0] == "ERR":
            self.refuse_color(words[-1][:192] if len(words) == 4 else "Modification refusée.")
        else:
            try:
                self.plan = pools.parse_plan(line, tag, self.cell, revision)
            except (TypeError, ValueError, IndexError):
                self.refuse_color("Réponse incohérente. Aucune modification.")
            else:
                self.query = None
                self.serial += 1
                self.expires = monotonic()+30
                self.v.request()
        return True

    def confirm_color(self):
        if not self.plan or self.reviewed != self.serial or monotonic() >= self.expires:
            self.refuse_color("Revois les modifications avant de confirmer.")
            return
        cell = self.cell
        self.close()
        self.pool.store_color(cell.slot, overwrite=cell)

    def color_review(self, p, left, top, right, end, unit, button):
        width = right-left
        enabled = self.plan and not self.error
        self.reviewed = None
        if not enabled:
            text = self.error or "Vérification des niveaux et des liens…"
            face = p.face(13)
            words = text.split()
            i = 0
            while words and i < 4:
                n = 1
                while n < len(words) and face.measure(" ".join(words[:n+1])) <= width-24:
                    n += 1
                p.txt(left+12,top+unit*1.34+max(18,unit*.56)*i," ".join(words[:n]),
                      RED if self.error else SOFT,13,"w",width=width-24)
                del words[:n]
                i += 1
            button(0,4.9,1,"back","Back",SOFT)
            return
        rows, links, cues = self.plan
        size = min(14,unit*.32/p.scale)
        # Do not allow confirmation from a view that cannot show the numbers.
        titles = ("Canal", "Preset", "Avant", "Après", "Liens")
        lines = (titles, *rows)
        cell_h = (end-top-2.65*unit)/len(lines)
        f = p.face(size,True)
        if cell_h < f.metrics("linespace") or width/5 < f.measure("P65535")+4 or links > 99999999:
            p.txt(left+12,top+2.4*unit,"Agrandis la fenêtre pour vérifier les valeurs.",CYAN,13,"w",width=width-24)
            button(0,4.9,1,"back","Back",SOFT)
            return
        for j, row in enumerate(lines):
            y = top+unit*.94+j*cell_h
            change = j and row[2] != row[3]
            p.box(left+3,y,right-3,y+cell_h,KEY if j % 2 else DARK)
            for i, value in enumerate(row):
                text = ("P" if j and i==1 else "")+str(value)
                ink = SOFT if not j else YELLOW if change and i==3 else WHITE if change else DIM
                if f.measure(text) > width/5-3:
                    p.txt((left+right)/2,top+unit*4.5,"Compteur trop long pour cette fenêtre.",RED,13,width=width-14)
                    button(0,4.9,1,"back","Back",SOFT)
                    return
                p.txt(left+(i+.5)*width/5,y+cell_h/2,text,ink,size,bold=bool(change))
        total = f"{links} lien"+("s" if links != 1 else "")+f"   ·   {cues} cue"+("s" if cues != 1 else "")
        note = total+"   ·   Sortie possible"
        if f.measure(note) > width-14:
            note = total
        p.txt((left+right)/2,top+unit*4.55,note, CYAN, size, bold=True,width=width-12)
        self.reviewed = self.serial
        button(0,4.9,2,"back","Cancel",SOFT)
        button(1,4.9,2,"confirm","Overwrite",WHITE,"#486255")

    def set_panel(self, panel):
        self.swipe = self.hover = None
        self.query = self.plan = self.reviewed = None
        self.panel, self.error, self.number = panel, "", ""
        self.targets.clear()
        self.picking = False
        self.serial += 1
        self.v.request()

    def signature(self, key, area):
        if self.valid():
            return (key, area, self.serial, self.context, self.panel, self.number,
                    self.targets.get(key[len(PREFIX):]))
        return None

    def available(self, op):
        if op == "store":
            return (self.cell is None or self.cell.kind == "G" or self.cell.kind == "P" and not self.cell.phaser)
        if op == "setting":
            return True
        if op == "assign":
            return bool(self.row and self.cell)
        return self.cell is not None

    def action(self, key):
        if not self.valid():
            self.close()
            return
        if not key.startswith(PREFIX):
            return
        op = key[len(PREFIX):]
        if op == "close":
            self.close()
        elif op == "back":
            self.back()
        elif self.panel == "main" and self.available(op):
            if op in CHANGES or op == "assign":
                self.set_panel(op)
            elif op == "label":
                self.close()
                self.v.windows.name_pool(self.cell.target, self.cell.name)
            elif op == "setting":
                self.close()
                self.pool.action(f"pbank:title:{self.row}")
            elif op == "store":
                if self.row == pools.views.EFFECTS and not self.cell:
                    self.close()
                    self.v.phase.effects.choose_for_slot(self.slot)
                elif self.cell and self.cell.kind == "G":
                    self.check_color()
                elif self.cell:
                    self.set_panel("replace")
                elif self.row == 1 and ("P", self.slot) not in self.pool.cells:
                    self.set_panel("dimmer")
                else:
                    self.store()
        elif self.panel == "dimmer" and op in ("value","phaser"):
            if op == "phaser":
                self.close()
                self.v.phase.store_preset(self.slot)
            else:
                self.store()
        elif self.panel == "color" and op == "confirm":
            self.confirm_color()
        elif self.panel == "replace" and op == "confirm":
            self.store(replace=True)
        elif self.panel == "assign" and op.startswith("gesture:") and op[8:] in grid.ACTIONS:
            self.close()
            self.pool.action(f"pbank:title:{self.row}")
            self.pool.action("pbank:"+op)
        elif self.panel in CHANGES:
            if self.panel in ("copy","move") and (op == "pick" or op.startswith("to:")):
                self.pick(op)
            elif self.picking:
                return
            elif op == "confirm":
                self.change()
            elif self.panel != "delete":
                self.destination(op)

    def destination_free(self, pool, n):
        """Same family, same source kind, no hidden use of the preset number."""
        if (not pool or not self.cell or not 1 <= n <= pools.LAST or n == self.slot
                or pool.issue or pool.edit or pool.pending or pool.review is None
                or pool.review != pool.stamp(display=True)
                or not pool.first <= n < pool.first+pool.capacity
                or not pool.top <= self.row < pool.top+pool.rows
                or pool.family not in (None,self.row)
                or self.row == 4 and pool.source not in ("auto",self.cell.kind)):
            return False
        return not any((self.cell.kind,n) in window.cells or window.cell(self.row,n)
                       for window in (pool,self.pool))

    def mark_destinations(self, p):
        self.targets.clear()
        for pool in self.v.banks.panes.values():
            for (row,n), bounds in pool.addresses.items():
                if row != self.row or not self.destination_free(pool,n):
                    continue
                key = f"to:{pool.pane_id}:{n}"
                self.targets[key] = pool, pool.stamp_key(), n
                a,t,r,b = bounds
                p.box(a+1,t+2,r-1,b-1,"",YELLOW if self.number == str(n) else CYAN,2)
                p.region(PREFIX+key, bounds, f"{CHANGES[self.panel]}   ·   {pools.NAMES[row]} {n}")
        if self.picking:
            p.button(self.anchor, PREFIX+"pick","123",fg=YELLOW,tip="Retour aux numéros")

    def pick(self, key):
        if key == "pick":
            if not self.picking and not self.targets:
                self.error = "Aucune case libre visible. Saisis le numéro."
            else:
                self.picking = not self.picking
                self.error = ""
        else:
            offer = self.targets.get(key)
            if offer is None:
                return
            pool, stamp, n = offer
            if (self.v.banks.panes.get(pool.pane_id) is not pool or stamp != pool.stamp_key()
                    or not self.destination_free(pool,n)):
                self.close()
                return
            self.number = str(n)
            self.error = ""
            self.picking = False
        self.serial += 1
        self.v.request()

    def destination(self, op):
        if op == "erase":
            self.number = self.number[:-1]
        elif op == "clear":
            self.number = ""
        elif len(op) == 1 and op in "0123456789":
            if self.number+op == "0" or int(self.number+op) > pools.LAST:
                self.error = "Case de 1 à 65 535"
                self.v.request()
                return
            self.number += op
        else:
            return
        self.error = ""
        self.v.request()

    def change(self):
        pool, slot, target = self.pool, self.slot, self.cell
        n = None if self.panel == "delete" else int(self.number or "0")
        if n is not None and (n < 1 or n > pools.LAST or n == slot):
            self.error = "Choisis une autre case libre."
        elif n and ((target.kind, n) in pool.cells or pool.cell(self.row, n)):
            self.error = "La destination est occupée."
        else:
            self.close()
            pool.change(target, self.panel.upper(), n)
            return
        self.v.request()

    def store(self, replace=False):
        v, slot, row = self.v, self.slot, self.row
        self.close()
        if not self.pool.current():
            return
        if row == 4 and self.pool.source in ("auto", "G") and not replace:
            self.pool.store_color(slot)
            return
        if row == 4 and self.pool.source == "C":
            v.open_swatches()
            v.swatches._choose(slot, slot)
            return
        if row and not replace and ("P",slot) in self.pool.cells:
            v.reject(f"Le preset {slot} est déjà utilisé dans une autre banque.")
            return
        target = f"Preset {row}.{slot}" if row and row < 8 else f"Preset {slot}" if row else f"Group {slot}"
        if replace:
            # The anchored Overwrite sheet already named the target and its
            # linked cues. Do not ask a second time in an OS confirmation.
            if self.cell and self.cell.kind == "P" and not self.cell.phaser:
                text = "Store "+target+" /Overwrite"
                try:
                    command = translate_preset(text, v.data.revision)
                except ValueError as exc:
                    v.reject(str(exc))
                else:
                    v.history.append(text)
                    v.pos = len(v.history)
                    v.send(command)
            return
        v.insert("Store " + target)
        v.execute()

    def key(self, event):
        token = event.keysym.lower()
        if token in ("escape", "f12"):
            return self.back()
        if self.panel in ("copy","move") and not self.picking:
            if token in ("return","kp_enter"):
                self.action(PREFIX+"confirm")
            elif token in ("backspace","delete"):
                self.action(PREFIX+"erase")
            elif getattr(event,"char","") in tuple("0123456789"):
                self.action(PREFIX+event.char)
        return "break"

    def draw(self, p, box):
        if not self.valid():
            self.close()
            return
        x,y,r,b = box
        a,t,c,d = self.anchor
        width = min(r-x-8, max(300, min(458, (c-a)*3.4, 384*p.scale)))
        mode, number = self.panel, self.slot
        rows = 5.9 if mode in ("copy","move","color") else 3.3 if mode == "main" else 4
        unit = min(max(43, 62*p.scale), (b-y-12)/rows)
        if unit < 20 or width < 216:
            p.button(box, PREFIX+"close", "Agrandir le pupitre · Fermer")
            return
        height = rows*unit
        left = max(x+4, min(r-width-4, (a+c-width)/2))
        top = max(y+4, min(b-height-4, (t+d-height)/2))
        right, end = left+width, top+height
        self.bounds = left, top, right, end
        if self.picking:
            p.region(PREFIX+"pick",box,"Retour aux numéros")
        else:
            p.region(PREFIX+"close",box,"Fermer le menu de la case")
        if mode in ("copy","move"):
            self.mark_destinations(p)
            if self.picking:
                return
        p.box(left-3,top-3,right+3,end+3,BLACK,KEY)
        p.box(left,top,right,end,DARK)
        p.region("blank",self.bounds)
        cell, row = self.cell, self.row
        target = f"{pools.NAMES[row]} {number}"
        title = (cell.name if cell else "") or target
        def button(i, j, n, key, text, ink=None, bg=None, tip="", size=15):
            bounds = (left+i*width/n,top+j*unit,left+(i+1)*width/n,top+(j+1)*unit)
            active = key and self.hover == (PREFIX+key,bounds)
            p.button(bounds, PREFIX+key if key else "",text,active=bool(active),fg=ink,bg=bg,tip=tip,
                     size=min(size,.34*unit/p.scale),bold=True)
            if active:
                p.box(*bounds,"",YELLOW,2)
        if mode == "main":
            for j, choices in enumerate((("store","label","delete"),("setting",None,"move"),
                                          ("assign",None,"copy"))):
                for i, op in enumerate(choices):
                    if not op:
                        continue
                    available = self.available(op)
                    text = "Edit Setting" if op=="setting" else op.title()
                    detail = text+"   ·   "+target
                    if op=="assign":
                        detail = "Assign   ·   Geste au toucher pour la banque"
                    elif op=="store" and cell and not available:
                        detail = "Case occupée · Utilise une case libre pour la nouvelle valeur."
                    elif not available:
                        detail = "Choisis une case occupée."
                    color = DIM if not available else RED if op=="delete" else YELLOW if op=="store" else WHITE
                    button(i, j*1.1, 3, op if available else "", text, color, tip=detail)
            mid = (left+width/3,top+unit*1.1,right-width/3,top+unit*2.1)
            if cell:
                grid.tile(p,cell,mid,self.v.data.selected,number,row,False)
                info = grid.description(cell, number, grid.swatch(cell))
            else:
                p.box(*mid,grid.EMPTY)
                p.txt((left+right)/2,top+1.6*unit,target,SOFT,13,bold=True,width=width/3-7)
                info = "Case libre"
            p.region(PREFIX+"close",mid, title+"   ·   "+info+"   ·   Fermer")
            return
        caption = {"dimmer":"Store", "color":"Overwrite","replace":"Overwrite", "assign":"Assign"}.get(mode, CHANGES.get(mode))
        p.box(left,top,right,top+.85*unit,grid.PRESET if row else grid.GROUP)
        space = width-unit-12
        if mode in ("copy","move"):
            edge = right-.85*unit
            size = min(width*.29, 1.7*unit)
            p.button((edge-size,top,edge,top+.85*unit),PREFIX+"pick","Cases",fg=CYAN,
                     tip="Masquer le pavé et choisir une case libre",size=13)
            space -= size
        p.txt(left+9,top+unit*.425,caption+"   /   "+target,WHITE,15,"w",True,space)
        p.button((right-.85*unit,top,right,top+.85*unit),PREFIX+"close","×",size=18)
        if mode == "color":
            self.color_review(p,left,top,right,end,unit,button)
        elif mode in ("move","copy"):
            text = self.error or f"Destination    {self.number or '…'}"
            p.txt(left+10,top+unit*1.27,text,RED if self.error else CYAN,16,"w",True,width-22)
            for i,key in enumerate(("7","8","9","erase","4","5","6","clear","1","2","3","0")):
                button(i%4,1.8+i//4,4,key,{"erase":"⌫","clear":"CE"}.get(key,key))
            button(0,4.86,2,"back","Back",SOFT)
            button(1,4.86,2,"confirm",caption,YELLOW)
        elif mode == "assign":
            p.txt((left+right)/2,top+1.4*unit,"Geste au toucher de la banque",CYAN,14,width=width-16)
            actions = ("at", "none") if row == pools.views.EFFECTS else grid.ACTIONS
            for i, key in enumerate(actions):
                label = grid.ACTIONS[key]
                current = self.pool.actions.get(row, "auto") == key
                button(i%2,2+i//2,2,"gesture:"+key,label,YELLOW if current else WHITE)
        else:
            if mode == "dimmer":
                p.txt((left+right)/2,top+1.36*unit,"Source du preset",CYAN,15,bold=True,width=width-12)
                button(0,2,2,"value","Dimmer",YELLOW)
                button(1,2,2,"phaser","Phaser 1D",CYAN)
                button(0,3,1,"back","Back",SOFT)
                return
            deleting = mode == "delete"
            detail = ("Supprimer cette case du spectacle ?" if deleting else
                      "Modifier toutes les cues et fixtures liées ?")
            p.txt((left+right)/2,top+1.35*unit,title,WHITE,16,bold=True,width=width-16)
            p.txt((left+right)/2,top+2.1*unit,detail,SOFT,14,width=width-16)
            button(0,3,2,"back","Cancel",SOFT)
            button(1,3,2,"confirm",caption,WHITE,"#783839" if deleting else "#486255")
