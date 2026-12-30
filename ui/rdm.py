"""One explicit RDM inventory on the selected, disarmed USB Pro. No device settings."""
from dataclasses import replace
from itertools import count
import re
from time import monotonic
import tkinter as tk

if __package__:
    from . import fixture_edit, fixture_form as form, rdm_devices as devices, usb_link
    from .surface_paint import Paint, WHITE, SOFT, DIM, BLACK, YELLOW, GREEN, CYAN, RED, BAR
else:
    import fixture_edit, fixture_form as form, rdm_devices as devices, usb_link
    from surface_paint import Paint, WHITE, SOFT, DIM, BLACK, YELLOW, GREEN, CYAN, RED, BAR


TAGS = count(1 << 57)
POLL = re.compile(r"USBRDM ([1-9][0-9]{0,19}) POLL ([1-9][0-9]{0,19})")


def valid_read(line):
    match = POLL.fullmatch(line)
    return bool(match and all(int(n)<2**64 for n in match.groups()))


def issue(state):
    if not state:
        return "Relis la liaison USB."
    if state.armed:
        return "Désarme d’abord la sortie ou l’entrée dans USB DMX."
    if state.simulated:
        return "La simulation ne peut pas recevoir les réponses d’un projecteur."
    if state.mode != "OUT" or not state.managed:
        return "Dans USB DMX, ouvre le port en USB Pro, mode Sortie, puis laisse-le désarmé."
    if state.fault != "-":
        return "Défaut USB. Ferme puis rouvre le port dans USB DMX."
    return ""


class Panel:
    def __init__(self, desk, universe=1):
        self.desk, self.universe = desk, universe
        self.win = tk.Toplevel(desk.root, bg=BLACK)
        self.win.title("GrandFA   /   Live Patch   /   RDM")
        self.win.geometry("1080x628")
        self.win.minsize(764,475)
        self.canvas = tk.Canvas(self.win, highlightthickness=0, bd=0, bg=BLACK)
        self.canvas.pack(fill="both", expand=True)
        self.paint = Paint(self.canvas)
        self.win._grandfa_paint = self.paint
        self.process = desk.proc
        self.job = fixture_edit.PatchJob(desk, self.changed, self.applied)
        self.state = self.confirm = self.pending = self.report = self.plan = self.timer = None
        self.job_id = self.generation = self.revision = 0
        self.first, self.lines = 0, 6
        self.started = self.review_until = self.next_request = 0
        self.closed = self.searching = self.checking = False
        self.widget = None
        self.widget_error = False
        self.note = self.error = ""
        self.models, self.chosen = {}, set()
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroy)
        self.win.bind("<Escape>", lambda _:self.close())
        self.canvas.bind("<Configure>", lambda _:self.draw())
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<MouseWheel>", lambda e:self.action("prev" if e.delta>0 else "next"))
        self.canvas.bind("<Button-4>", lambda _:self.action("prev"))
        self.canvas.bind("<Button-5>", lambda _:self.action("next"))
        self.tick()

    def close(self):
        if not self.closed:
            self.win.destroy()

    def destroy(self, event):
        if event.widget is self.win:
            self.closed = True
            self.abort()
            if self.timer is not None:
                self.win.after_cancel(self.timer)
            self.job.close()
            if self.desk.rdm is self:
                self.desk.rdm = None

    def connected(self):
        d = self.desk
        return (d.proc is self.process and d.proc is not None and not usb_link.unavailable(d)
                and not (getattr(d,"surface",None) and d.surface.guard.active))

    def abort(self):
        if self.searching and self.desk.proc is self.process and not usb_link.unavailable(self.desk):
            self.desk.dispatch(f"USBRDM {next(TAGS)} CANCEL {self.job_id}")
        self.searching = False

    def discard(self, message=""):
        self.widget_error = bool(message and self.checking)
        self.abort()
        self.pending = self.confirm = self.report = self.plan = self.widget = None
        self.checking = False
        self.models.clear()
        self.chosen.clear()
        self.first = 0
        self.note, self.error = "", message
        self.next_request = monotonic()+.4
        if not self.job.plan:
            self.job.stop()

    def check_widget(self, state):
        """Verify only the port shown at the click, with no scan, opening or DMX output."""
        if (self.closed or self.searching or self.confirm or self.job.plan
                or self.job.pending or self.report and self.report.devices
                or not self.connected() or issue(state)):
            return
        if (state.revision < self.desk.readout.feed.floor or
                self.state and self.state.context() != state.context()):
            self.error = "Le port ou le spectacle a changé. Relis la liaison avant de vérifier."
            self.draw()
            return
        self.discard()
        self.state = state
        self.checking = True
        self.request("WIDGET")
        self.draw()

    def request(self, operation):
        if self.pending or not self.connected():
            return
        now, tag = monotonic(), next(TAGS)
        self.pending = tag, operation, now + 4
        if operation == "STATUS":
            sent = self.desk.poll_display(f"USBLINK {tag} STATUS")
        elif operation in ("START", "WIDGET"):
            s = self.state
            self.job_id, self.generation, self.revision = tag, s.generation+1, s.revision
            self.started, self.searching = now, True
            sent = self.desk.dispatch(f"USBRDM {tag} {operation} {s.generation} {s.revision}")
        else:
            sent = self.desk.poll_display(f"USBRDM {tag} POLL {self.job_id}")
        if sent is False:
            self.state = None
            self.discard("La demande n’a pas été confirmée. Relis la liaison.")

    def tick(self):
        if self.closed:
            return
        now = monotonic()
        if not self.connected():
            self.state = None
            self.discard("Connexion interrompue ou pupitre verrouillé. Relis la liaison.")
        elif self.pending and now >= self.pending[2]:
            self.state = None
            self.discard("Délai de réponse dépassé. Relis la liaison.")
        elif self.checking and now - self.started > 6:
            self.discard("Le boîtier n’a pas répondu à temps. Vérifie le port et le modèle.")
        elif self.searching and now - self.started > 125:
            self.discard("Recherche interrompue après expiration du délai.")
        elif self.confirm and now >= self.review_until:
            self.confirm = None
        elif self.widget and now - self.started >= 175:
            self.discard("Relevé expiré. Relis le boîtier.")
        elif self.report and not self.job.plan and now - self.started >= 175:
            self.discard("Relevé expiré. Relance la découverte.")
        elif not self.pending and not self.job.plan and now >= self.next_request:
            self.request("POLL" if self.searching else "STATUS")
        self.draw()
        self.timer = self.win.after(125, self.tick)

    def receive(self, msg):
        if self.closed:
            return False
        if self.job.receive(msg):
            return True
        if not self.pending:
            return False
        tag, op, expiry = self.pending
        name = "USBLINK" if op == "STATUS" else "USBRDM"
        if not msg.startswith((f"OK {name} #{tag} ",f"ERR {name} #{tag} ")):
            return False
        self.pending = None
        now = monotonic()
        if not self.connected() or now >= expiry:
            self.state = None
            self.discard("Réponse tardive. Relis la liaison.")
        elif msg.startswith("ERR "):
            if op == "STATUS":
                self.state = None
            self.searching = False
            self.discard(msg.split(" ",3)[3])
        elif op == "STATUS":
            try:
                state = usb_link.parse(msg.split(" ",3)[3])
            except ValueError:
                self.state = None
                self.discard("État USB incohérent.")
            else:
                if self.state and state.context()!=self.state.context() and not self.job.plan:
                    self.discard("La liaison ou le spectacle a changé. Relis le boîtier." if self.widget else
                                 "La liaison ou le spectacle a changé. Relance la recherche." if self.report else "")
                self.state = state
                self.next_request = now + .85
        else:
            try:
                reader = devices.widget if self.checking else devices.parse
                data = reader(msg,tag,self.job_id,self.generation,self.revision)
                if op in ("START","WIDGET") and data is not None:
                    raise ValueError
            except (ValueError, TypeError):
                self.discard("Réponse du boîtier incomplète ou périmée." if self.checking else
                             "Résultat RDM incomplet ou périmé.")
            else:
                if op in ("START","WIDGET"):
                    self.state = replace(self.state, generation=self.generation)
                if isinstance(data, devices.Widget):
                    self.widget = data
                    self.checking = self.searching = False
                    self.next_request = now
                elif data is not None:
                    self.report = data
                    self.searching = False
                    self.models = {d.uid: devices.match(d) for d in data.devices}
                    if data.devices:
                        self.job.read()
                    self.next_request = now
                else:
                    self.next_request = now+.15
        self.draw()
        return True

    def changed(self):
        self.plan = None
        if not self.report:
            return
        self.error = self.job.error
        if self.job.plan or self.job.pending or self.error:
            self.draw()
            return
        if not self.job.valid() or self.job.book.scan.revision != self.revision:
            self.discard("Le patch a changé. Relance la découverte.")
            return
        choices = [(d,self.models[d.uid]) for d in self.report.devices if d.uid in self.chosen]
        if choices:
            try:
                plan = devices.prepare(self.job.book.scan,choices,self.universe)
                uids = tuple(d.uid for d,_ in choices)
                self.plan = replace(plan,discovery=(self.job_id,self.generation,uids))
                if len(self.plan.message(2**64-1)) > 60100:
                    raise ValueError("Sélection trop longue. Choisis moins de projecteurs.")
            except ValueError as exc:
                self.plan, self.error = None, str(exc)
        self.draw()

    def applied(self, plan):
        self.close()
        fixture_edit.show_rows(self.desk, plan)

    def choose(self, device):
        old = self.report
        def picked(mode):
            if self.closed or self.report is not old or not self.connected():
                return
            if not devices.compatible(device, mode):
                self.error = f"Mode incompatible. Sélectionne une empreinte de {device.footprint} canaux."
            else:
                self.models[device.uid] = mode
                self.chosen.add(device.uid)
                self.changed()
            self.win.lift()
            self.draw()
        if not self.desk.open_fixture_add(universe=self.universe,picker=picked,
                                          query=f"{device.manufacturer} {device.model}".strip()):
            self.error = "Ferme d’abord l’autre fenêtre de bibliothèque."

    def click(self, e):
        op = self.paint.at(e.x,e.y)[0]
        if op:
            self.action(op)

    def action(self, key):
        if self.closed:
            return
        if key == "close":
            self.close()
            return
        if self.job.plan:
            return
        if key == "cancel":
            self.discard("Vérification annulée." if self.checking else "Recherche annulée.")
            self.widget_error = False
        elif key == "read":
            if not self.searching:
                self.discard()
                self.state, self.process = None, self.desk.proc
                self.request("STATUS")
        elif not self.connected():
            return
        elif key == "usb":
            self.confirm = None
            self.desk.open_usb_link()
        elif key == "manual":
            self.confirm = None
            self.desk.open_fixture_add(universe=self.universe)
        elif key == "widget":
            self.check_widget(self.state)
        elif key == "scan" and not issue(self.state) and not self.searching and self.can_scan():
            self.discard()
            self.confirm = self.state.context()
            self.review_until = monotonic()+20
        elif key == "confirm" and self.confirm and not self.searching:
            if (self.state and self.state.context()==self.confirm and not issue(self.state)
                    and monotonic()<self.review_until and self.state.revision>=self.desk.readout.feed.floor):
                self.confirm, self.pending = None, None
                self.request("START")
            else:
                self.discard("Relis la liaison puis confirme à nouveau.")
        elif self.searching or self.confirm:
            return
        elif key in ("minus","plus"):
            self.universe = max(1,min(32768,self.universe+(1 if key=="plus" else -1)))
            if self.report and self.report.devices:
                self.changed()
        elif self.report and self.report.devices:
            rows = self.report.devices
            if key in ("next", "prev"):
                self.first = max(0,min(len(rows)-1,self.first+(self.lines if key=="next" else -self.lines)))
            elif key == "apply" and self.plan:
                self.job.submit(self.plan)
            elif key.startswith(("row:","type:")):
                _,_,uid = key.partition(":")
                d = next((x for x in rows if x.uid==uid),None)
                if not d or self.models.get(uid) is None or key.startswith("type:"):
                    if d:
                        self.choose(d)
                else:
                    self.chosen.symmetric_difference_update((uid,))
                    self.changed()
        self.draw()

    def can_scan(self):
        return self.widget is None or self.widget.major == 2

    def draw(self):
        if self.closed:
            return
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 740 or h < 455:
            return
        p, s, report = self.paint, self.state, self.report
        p.begin(w,h)
        p.scale = 1
        p.box(0,0,w,h,BLACK)
        line = min(44, h/13)
        form.header(p,(2,1,w-3,line),"USB Pro   /   Vérification du boîtier" if self.checking or self.widget or self.widget_error else "Live Patch   /   RDM")
        form.key(p,(w-56,1,w-2,line),"close","×",size=20,fill=form.FIELD)
        y=line+2
        blocked = self.searching or self.confirm or self.job.plan
        actions = (("usb","USB DMX",False,115),("manual","Insert New Fixtures",False,176),
                   ("read","Relire",False,100),("minus","−",False,46),("",f"Univers {self.universe}",False,112),
                   ("plus","+",False,46))
        form.tabs(self,(2,y,w-192,y+line),[(k if not blocked else "",text,on,weight)
                                            for k,text,on,weight in actions])
        command = "" if issue(s) or self.job.plan or not self.can_scan() else "scan"
        if self.searching or self.confirm:
            form.key(p,(w-192,y,w-2,y+line),"cancel","Annuler", fill="#753636")
        else:
            form.key(p,(w-192,y,w-2,y+line),command,"Discover RDM",bool(command))
        y+=line+4
        p.box(3,y,w-3,y+31,BAR)
        name = s.device if s and s.managed else "Aucune interface USB Pro ouverte"
        p.txt(13,y+16,name,WHITE,13,"w",True,width=w-342)
        status = "Sortie désarmée" if not issue(s) else "Non disponible"
        if report:
            status = "Firmware "+report.firmware+"    ·    "+str(len(report.devices))+" réponse(s)"
        p.txt(w-14,y+16,status,GREEN if not issue(s) else SOFT,13,"e",True,width=316)
        y += 34
        bottom=h-line-45
        if self.widget:
            self.widget_card(p,w,y,bottom)
        elif report and report.devices:
            self.table(p,4,y,w-4,bottom)
        else:
            p.box(3,y,w-3,bottom,"#101014")
            if self.confirm:
                title = "Recherche active sur la ligne DMX"
                lines = ("GrandFA interroge le contrôleur et les appareils RDM de cette ligne.",
                         "Utilise une ligne d’essai sans autre contrôleur. La recherche peut interrompre le DMX.",
                         "Elle réinitialise les sourdines de découverte. Elle ne réadresse aucun appareil.")
                button, label = "confirm","Confirmer la découverte"
            elif self.checking:
                title = "Vérification du boîtier USB Pro"
                lines = ("Lecture de la version et de la cadence de l’interface.",
                         "Aucune recherche de projecteurs. Aucun réglage modifié.",
                         "La sortie reste désarmée.")
                button, label = "cancel", "Annuler"
            elif self.searching:
                title = f"Découverte en cours     {int(monotonic()-self.started)} s"
                lines = ("Lecture du contrôleur USB Pro, puis des appareils RDM.",
                         "Le pupitre reste disponible. La sortie USB ne peut pas être armée pendant la recherche.",
                         "La recherche peut prendre jusqu’à deux minutes.")
                button, label = "cancel", "Annuler"
            elif self.widget_error:
                title = "Réponse du boîtier non vérifiée"
                lines = ("Contrôle le port ouvert dans USB DMX et le modèle USB Pro.",
                         "Vérifie le câble USB et ferme les autres logiciels qui utilisent ce boîtier.",
                         "Ce contrôle s’effectue sans projecteur et sans lancer de découverte RDM.")
                button,label = ("usb","Ouvrir USB DMX") if issue(s) else ("widget","Réessayer")
            elif report:
                title = "Aucune réponse RDM exploitable" if report.incomplete else "Aucun projecteur RDM annoncé"
                lines = ("Un projecteur DMX sans RDM ne peut pas transmettre son modèle ni son adresse.",
                         "Tu peux l’ajouter depuis la bibliothèque avec son mode et son adresse.",
                         "Le nombre de réponses ne permet pas de compter tous les projecteurs branchés.")
                button, label = "manual", "Insert New Fixtures"
            else:
                title = "Rechercher les projecteurs connectés"
                lines = ("DMX USB Pro   /   firmware contrôleur RDM 2.x   /   ligne bidirectionnelle",
                         "Seuls les appareils compatibles RDM peuvent répondre à la découverte.",
                         "Pour un projecteur DMX classique, choisis Insert New Fixtures.")
                button,label = ("usb","Ouvrir USB DMX") if issue(s) else ("scan","Discover RDM")
            center = (y+bottom)/2
            p.txt(w/2,center-80,title,WHITE,21,bold=True,width=w-31)
            for n,text in enumerate(lines):
                p.txt(w/2,center-34+n*25,text,SOFT,14,width=w-34)
            if not issue(s) and not self.searching and not self.confirm and not report and not self.widget_error:
                form.key(p,(w/2-270,center+48,w/2-6,center+94),"widget","Vérifier le boîtier",size=15)
                form.key(p,(w/2+6,center+48,w/2+270,center+94),button,label,True,size=15)
            else:
                form.key(p,(w/2-155,center+48,w/2+155,center+94),button,label,True,size=15)
        p.box(2,bottom+2,w-2,h-2,BAR)
        message = self.error or issue(s)
        if self.checking or self.widget or self.widget_error:
            p.txt(13,bottom+20,message or "Le boîtier conserve ses réglages. Le patch reste inchangé.",
                  RED if self.error else SOFT,14,"w",width=w-26)
            p.txt(13,h-line/2-4,"Aucun niveau DMX envoyé par ce contrôle.",WHITE,14,"w",width=w-248)
            form.key(p,(w-230,h-line-6,w-4,h-4),"cancel" if self.checking else "close",
                     "Annuler" if self.checking else "Fermer",size=15)
            p.end()
            return
        if not message and report:
            if report.incomplete:
                message = "Relevé partiel. Vérifie chaque mode et les adresses sur les appareils."
            elif report.devices:
                message = "Sélectionne un ou plusieurs appareils. Touche le mode pour le corriger."
        p.txt(13,bottom+20,message or "Le patch restera inchangé jusqu’à Apply.",RED if self.error else SOFT,
              14,"w",width=w-26)
        info = str(len(self.chosen))+" sélectionné(s)"
        if self.plan:
            info += "    ·    FID  " + ", ".join(str(r.ident) for r in self.plan.rows)
        p.txt(13,h-line/2-4,info,WHITE,14,"w",True,width=w-253)
        form.key(p,(w-230,h-line-6,w-4,h-4),"apply" if self.plan and self.job.valid() else "",
                 "Apply", bool(self.plan and self.job.valid()),size=16)
        p.end()

    def widget_card(self, p, w, y, bottom):
        unit = self.widget
        mid = (y+bottom)/2
        p.box(3,y,w-3,bottom,"#101014")
        p.txt(w/2,mid-100,"Le boîtier USB Pro a répondu",WHITE,20,bold=True,width=w-32)
        fields = (("Firmware", unit.firmware, unit.capability),
                  ("Break", f"{unit.break_ticks*10.67:.0f} µs", f"{unit.break_ticks} unités"),
                  ("MAB", f"{unit.mab_ticks*10.67:.0f} µs", f"{unit.mab_ticks} unité"+("s" if unit.mab_ticks>1 else "")),
                  ("Cadence", f"{unit.rate} Hz" if unit.rate else "Auto", "Réglage du boîtier"))
        span = (w-42)/4
        for i,(key, value, note) in enumerate(fields):
            x = 21+i*span
            p.box(x,mid-76,x+span-3,mid+5,BAR)
            p.txt(x+12,mid-61,key,SOFT,13,"w",True,width=span-22)
            p.txt(x+12,mid-35,value,CYAN,20,"w",True,width=span-22)
            p.txt(x+12,mid-10,note,WHITE,12,"w",width=span-22)
        tip = {1: "Pour les projecteurs DMX, choisis le modèle et le mode dans la bibliothèque.",
               2: "La découverte RDM est disponible pour les projecteurs qui la prennent en charge.",
               3: "Ce firmware sert à observer la ligne. Vérifie le mode du boîtier avant utilisation."}
        p.txt(w/2,mid+27,tip.get(unit.major,"Firmware inconnu. Vérifie les fonctions du boîtier."),WHITE,14,width=w-28)
        p.txt(w/2,mid+51,"La réponse USB ne confirme ni le câblage DMX ni l’allumage du projecteur.",
              SOFT,13,width=w-28)
        form.key(p,(w/2-268,mid+71,w/2-8,mid+111),"widget","Relire le boîtier",size=14)
        op, label = ("manual","Insert New Fixtures") if unit.major==1 else ("usb","Retour à USB DMX")
        form.key(p,(w/2+8,mid+71,w/2+268,mid+111),op,label,True,size=14)

    def table(self,p,x,y,r,b):
        data = self.report.devices
        n = self.lines = max(1,int((b-y-35)/54))
        self.first = max(0,min(self.first,len(data)-n))
        end = r-30
        width = end-x
        points = (x,x+width*.20,x+width*.48,x+width*.61,x+width*.72,end)
        for i,name in enumerate(("UID","Manufacturer / Name","Patch","DMX","Fixture Type / Mode")):
            a,z = points[i:i+2]
            p.box(a,y,z-1,y+30,BAR)
            p.txt(a+6,y+15,name,WHITE,13,"w",True,width=z-a-10)
        y+=32
        dy = (b-y)/n
        for j,d in enumerate(data[self.first:self.first+n]):
            top = y+dy*j
            mode = self.models.get(d.uid)
            on = d.uid in self.chosen
            patch = f"{self.universe}.{d.address:03d}" if 1<=d.address<=512 else "—"
            name = mode.model if mode else "Select…"
            sub = mode.mode if mode else "Bibliothèque"
            fields = ((("✓  " if on else "")+d.uid, d.label or "—"),
                      (d.manufacturer or "—", d.model or "—"), (patch, "DMX"),
                      (str(d.footprint), d.mode or "—"), (name,sub))
            for i,(a,z) in enumerate(zip(points,points[1:])):
                p.box(a,top,z-1,top+dy-1,form.BLUE if on else form.ODD if j%2 else form.EVEN)
                p.txt(a+6,top+dy*.33,fields[i][0],YELLOW if i==4 else CYAN if i==2 else WHITE,13,
                      "w", True, width=z-a-11)
                p.txt(a+6,top+dy*.69,fields[i][1],SOFT,13,"w",width=z-a-11)
            if on:
                p.box(x+1,top,end-2,top+dy-1,"",form.GOLD,1)
            p.region("row:"+d.uid,(x,top,points[-2],top+dy))
            p.region("type:"+d.uid,(points[-2],top,end,top+dy))
        form.arrows(p,end,y,r,b,len(data),self.first,n)
