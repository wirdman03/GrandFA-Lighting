"""Fenêtres de réseau du pupitre. Les réglages restent dans leurs éditeurs."""
import time
from weakref import WeakSet

if __package__:
    from . import build_info, port_overview as ports
    from .surface_paint import BLACK, DARK, EMPTY, KEY, BAR, SELECT, WHITE, SOFT, YELLOW, GREEN, RED, CYAN
else:
    import build_info
    import port_overview as ports
    from surface_paint import BLACK, DARK, EMPTY, KEY, BAR, SELECT, WHITE, SOFT, YELLOW, GREEN, RED, CYAN


TABS = {"stations":"Stations", "interfaces":"My Interfaces", "control":"Station Control",
        "usb":"USB Configuration"}
CONTROLS = (
    ("Team","collaboration"), ("Host","team_host"), ("Session","cluster"),
    ("MCP","mcp"), ("Télécommandes","remotes"), ("Ports","port_overview"),
    ("MIDI","midi_ports"), ("OSC","osc_ports"), ("MadMapper","mapper_link"),
    ("USB DMX","usb_link"), ("DMX Protocols","net_dmx"), ("DMX Sheet","dmx_wall"),
)
LINKS = (
    ("Ports","port_overview"), ("DMX Protocols","net_dmx"), ("OSC","osc_ports"),
    ("USB DMX","usb_link"), ("MIDI","midi_ports"), ("MadMapper","mapper_link"),
)
USB = (("USB DMX","usb_link"),("RDM","rdm"),("DMX Sheet","dmx_wall"))
FAMILIES = ("NET", "USB", "MIDI", "SOCKET", "BRIDGE")
DEST = {"NET":"net_dmx", "USB":"usb_link", "MIDI":"midi_ports",
        "SOCKET":"osc_ports", "BRIDGE":"mapper_link"}


class NetworkPage:
    """One finite read of the local engine. Never polls the LAN or hardware."""
    def __init__(self, menu):
        self.menu = menu
        self.v = menu.v
        self.tab = "stations"
        self.origin = ""
        self.offset = 0
        self.visible = 1
        self.generation = 0
        self.reset()

    def reset(self):
        self.generation += 1
        observers = getattr(self.v.desk, "_port_observers", None)
        if observers is not None:
            observers.discard(self)
        self.scan = self.process = self.stamp = None
        self.rows = ()
        self.note = "Relire les interfaces"

    def items(self):
        return {"usb":USB,"interfaces":LINKS,"control":CONTROLS}.get(self.tab)

    def open(self, tab="stations", origin=""):
        self.origin = origin
        self.tab = tab
        self.menu.pos = self.offset = 0
        self.refresh()

    def connected(self):
        v = self.v
        return (v.modal == "menu" and self.menu.page == "network" and v.live and v.active
                and v.process is not None and v.process is v.desk.proc and not v.desk.lost
                and not v.desk.closing and not v.guard.active)

    def refresh(self):
        self.reset()
        self.v.request()
        if not self.connected():
            self.note = "Moteur indisponible"
            return
        desk = self.v.desk
        if not hasattr(desk, "_port_observers"):
            desk._port_observers = WeakSet()
        desk._port_observers.add(self)
        self.process = self.v.process
        self.scan = ports.Scan(time.monotonic())
        self.scan.todo = list(FAMILIES)
        self.note = "Lecture en cours…"

    def invalidate(self, reason):
        self.reset()
        self.note = reason
        self.v.request()

    def receive(self, msg, match):
        if self.scan and int(match.group(3)) in self.scan.pending:
            if self.connected() and self.process is self.v.process:
                self.scan.receive(msg,match,time.monotonic())
            else:
                self.invalidate("Liaison remplacée · relire")

    def tick(self, now):
        if self.process is None:
            return
        if self.process is not self.v.process or not self.connected():
            self.invalidate("Liaison interrompue · relire")
            return
        if self.stamp is not None and now >= self.stamp+ports.FRESH:
            self.invalidate("Relevé expiré · relire")
            return
        scan = self.scan
        if not scan:
            return
        while request := scan.request(now):
            if self.v.desk.dispatch(request) is False:
                self.invalidate("Lecture interrompue · relire")
                return
            if self.scan is not scan:
                return
        if scan.complete(now):
            self.rows = tuple(r for r in ports.rows(scan.answers)
                              if r.key.partition("-")[0] in FAMILIES)
            self.stamp = scan.start
            self.scan = None
            bad = sum(r.unknown for r in self.rows)
            self.note = ("Relevé incomplet · relire" if bad else
                         "Relevé local · " + str(sum(r.active for r in self.rows)) + " liaisons actives")
            self.v.request()

    def select(self,key):
        if key.startswith("net.row."):
            fields = key.split(".")
            if (len(fields) != 5 or self.tab not in ("usb", "interfaces")
                    or fields[4] != str(self.generation) or not self.rows):
                return True
            if not self.connected() or self.process is not self.v.process:
                self.invalidate("Liaison remplacée · relire")
                return True
            if self.stamp is None or time.monotonic() >= self.stamp+ports.FRESH:
                self.invalidate("Relevé expiré · relire")
                return True
            rows = [q for q in self.rows if self.tab != "usb" or q.key == "USB"]
            for i in range(self.offset, min(len(rows), self.offset+self.visible)):
                dest = DEST[rows[i].key.partition("-")[0]]
                if fields[2:4] == [dest, str(i)]:
                    self.v.pick_menu(dest)
                    break
            return True
        if key.startswith("net."):
            action = key[4:]
            if action in TABS:
                self.tab = action
                self.offset = self.menu.pos = 0
                if not self.scan and not self.rows:
                    self.refresh()
            elif action == "read":
                if not self.scan:
                    self.refresh()
            elif action in ("next","prev"):
                self.offset += self.visible if action == "next" else -self.visible
            self.v.request()
            return True
        return False

    def draw(self,p,box,show):
        a,t,r,b = box
        p.region("blank",box)
        p.box(*box,BLACK)
        if r-a < 380 or b-t < 175:
            p.button((a,t,r,b),"menu:back","Retour au menu")
            return
        original = p.scale
        s = p.scale = min(original,(r-a)/794,(b-t)/358)
        try:
            head = t+45*s
            side = a+111*s
            p.box(a,t,r,head,"#9899ab")
            p.button((a,t,a+48*s,head),"menu:back","◀",tip="Retour au menu")
            title = "Network" if self.tab == "stations" else TABS[self.tab]
            p.txt(a+62*s,(t+head)/2,title,BLACK,19,"w",True,width=r-a-438*s)
            accent = YELLOW if self.scan else GREEN if self.rows and not any(q.unknown for q in self.rows) else SOFT
            p.box(r-366*s,t,r-146*s,head,BAR)
            p.txt(r-256*s,(t+head)/2,self.note,accent,13,width=208*s)
            p.button((r-146*s,t,r-49*s,head),"menu:net.read","Relire",fg=CYAN,
                     tip="Lire les états du moteur sans modifier les sorties")
            p.button((r-49*s,t,r,head),"menu:close","×",size=23,tip="Fermer")
            p.box(a,head,side,b,DARK)
            slot = min(74*s,(b-head)/4)
            for i,(tab, label) in enumerate(TABS.items()):
                y=head+i*slot
                p.button((a,y,side,y+slot),"menu:net."+tab,label.replace(" ","\n",1),
                         active=self.tab==tab,size=13,tip=label)
            body = (side+3*s,head+2*s,r,b)
            if self.tab=="control":
                self.controls(p,body)
            else:
                items = self.menu.items()
                rows = (len(items)+2)//3
                foot = b-rows*43*s
                self.table(p,(side+3*s,head+2*s,r,foot-2*s),show)
                col=(r-side-3*s)/3
                for i,(name,key) in enumerate(items):
                    x,y=side+3*s+i%3*col,foot+i//3*43*s
                    self.button(p,(x,y,x+col,y+43*s),i,name.replace("\n"," "),key)
        finally:
            p.scale = original

    def button(self,p,box,i,title,key):
        hot = self.v.focused and self.v.focused[0]=="menu:"+key
        p.button(box,"menu:"+key,title,active=bool(hot or self.menu.pos==i),size=14,
                 tip=title+" · Ouvrir les réglages")

    def controls(self,p,box):
        a,t,r,b=box
        s=p.scale
        top=t+42*s
        p.box(a,t,r,b,EMPTY)
        items=self.items()
        sections=("Station","Session","In & Out","DMX")
        w=(r-a)/4
        h=(b-top-40*s)/3
        for col,title in enumerate(sections):
            p.txt(a+(col+.5)*w,t+21*s,title,WHITE,16,bold=True,width=w-10*s)
        for i,(title,key) in enumerate(items):
            col,row=divmod(i,3)
            x,y=a+col*w,top+row*h
            p.box(x+3*s,y+2*s,x+w-3*s,y+h-2*s,DARK)
            self.button(p,(x+4*s,y+3*s,x+w-4*s,y+h-22*s),i,title,key)
            kind=next((k for k,dest in DEST.items() if dest==key),None)
            if kind:
                found=[row for row in self.rows if row.key.partition("-")[0]==kind]
                status,ink="État inconnu",SOFT
                if found and not any(q.unknown for q in found):
                    if any(q.alert for q in found):
                        status,ink="À vérifier",RED
                    elif len(found)==1:
                        status,ink=found[0].state, GREEN if found[0].active else SOFT
                    else:
                        count=sum(q.active for q in found)
                        status,ink=f"{count} / {len(found)} actifs", GREEN if count else SOFT
                p.txt(x+w/2,y+h-12*s,status,ink,11,width=w-16*s)
        p.txt((a+r)/2,b-19*s,"Chaque touche ouvre ses réglages. L’armement reste dans la fenêtre du protocole.",
              SOFT,12,width=r-a-20*s)

    def table(self,p,box,show):
        a,t,r,b=box
        s=p.scale
        v=self.v
        w=r-a
        def row(y,h,cells,widths,ink=SOFT,fill=DARK):
            x=a
            for value,frac in zip(cells,widths):
                right=x+frac*w
                p.box(x,y,right-1,y+h-1,fill)
                p.txt(x+6*s,y+h/2,str(value),ink,13,"w",bold=ink==WHITE,width=right-x-12*s)
                x=right
        top=t+38*s
        if self.tab=="stations":
            cols=(.065,.172,.195,.235,.148,.185)
            row(t,38*s,("No","Name","Session","Show File","Revision","Status"),cols)
            live=self.connected()
            rev=v.data.revision if live and v.data else "—"
            row(top,36*s,(v.number,"GrandFA","Moteur séparé" if v.desk.shared else "Local",
                          show,rev,"Connecté" if live else "Hors ligne"),cols,
                          GREEN if live else SOFT,"#062909" if live else EMPTY)
            p.box(a,top-2*s,r,top,YELLOW)
            p.box(a,top+36*s,r,top+38*s,YELLOW)
            p.txt(a+9*s,top+57*s,build_info.VERSION,SOFT,13,"w",width=w-20*s)
            p.txt(a+9*s,b-24*s,"Station locale · Team pour les propositions · Session pour la répétition isolée.",
                  SOFT,12,"w",width=w-20*s)
            return
        only_usb=self.tab=="usb"
        cols=(.07,.23,.16,.22,.32)
        row(t,38*s,("No","Name","Direction","Status","Destination"),cols)
        rows = [q for q in self.rows if not only_usb or q.key=="USB"]
        h=33*s
        self.visible=max(1,int((b-top-40*s)//h))
        last = (max(0,len(rows)-1)//self.visible)*self.visible
        self.offset=min(last,max(0,self.offset//self.visible*self.visible))
        if not rows:
            p.txt((a+r)/2,top+h*.6,self.note,SOFT,13,width=w-20*s)
        for i,item in enumerate(rows[self.offset:self.offset+self.visible]):
            y=top+i*h
            fg=RED if item.alert else SOFT if item.unknown else GREEN if item.active else WHITE
            row(y,h,(self.offset+i+1,item.name,item.role,item.state,item.target),cols,fg,
                "#062909" if item.active and not item.alert else (EMPTY if i%2 else DARK))
            dest=DEST[item.key.partition("-")[0]]
            p.region(f"menu:net.row.{dest}.{self.offset+i}.{self.generation}",(a,y,r,y+h),
                     item.detail+" · Ouvrir les réglages")
        if only_usb:
            if rows:
                info=rows[0]
                p.txt(a+6*s,top+1.7*h,info.detail,SOFT,13,"w",width=w-20*s)
            p.txt(a+6*s,b-25*s,"Le relevé décrit le pilote. La réception DMX dépend de la ligne et du projecteur.",
                  YELLOW,12,"w",width=w-20*s)
        else:
            p.txt(a+6*s,b-19*s,f"{len(rows)} lignes · Touche une ligne pour ouvrir le réglage correspondant.",
                  SOFT,12,"w",width=w-147*s)
            if last:
                for op,label,x in (("prev","◀",r-108*s),("next","▶",r-54*s)):
                    p.button((x,b-37*s,x+54*s,b),"menu:net."+op,label,size=14,tip="Changer de page")
