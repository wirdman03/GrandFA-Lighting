"""Diagnostic indépendant en lecture seule des quarts d’image MTC."""
from dataclasses import dataclass
import time
import tkinter as tk

if __package__:
    from .mtc_send import (BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, ERROR, RATES, STATES, FAULTS,
                           button, label, row, fields, number, optional, threshold, next_tag, enable)
else:
    from mtc_send import (BG, PANEL, FIELD, INK, DIM, GOLD, LIVE, ERROR, RATES, STATES, FAULTS,
                          button, label, row, fields, number, optional, threshold, next_tag, enable)


COLUMNS = ("state", "generation", "port", "lease", "rate", "transport", "limit_us",
           "admitted", "near", "part", "age_us", "peak_us", "handoff_us", "stage", "fault")
DRIVER_COLUMNS = ("driver", "driver_part", "driver_age_us")
DRIVER_GUIDE = {
    "EXPIRED": "Quart hors délai. Aucun appel du pilote pour cette partie.",
    "FUTURE": "Contrôle avant l’échéance. Aucun appel du pilote pour cette partie.",
    "BUSY": "Le pilote a refusé l’appel non bloquant.",
    "INTERRUPTED": "Le pilote a signalé un appel interrompu.",
    "IO": "Le pilote a signalé une erreur d’entrée/sortie.",
}
CAUSES = {"-": ("-",), "CHECK": ("LATE",), "SUBMIT": ("OUTPUT",), "LEASE": ("OUTPUT",),
          "LOCATE": ("OUTPUT",), "SOURCE": ("REFERENCE", "JUMP"), "CLOCK": ("REGRESSION", "OVERFLOW")}
GUIDE = {
    "CHECK": "Le quart était déjà hors délai au contrôle. Il n’a pas été remis au port.",
    "SUBMIT": "Le port a refusé la remise du quart. Vérifier sa disponibilité et le retard au contrôle.",
    "LOCATE": "La remise du repérage complet a échoué. Vérifier la disponibilité de la sortie.",
    "SOURCE": "Vérifier le mode, la position et la continuité de la frise avant une reprise.",
    "CLOCK": "Compteur ou horloge du moteur en défaut. Vérifier la session avant toute reprise.",
}


def identity(s):
    return s.state, s.generation, s.port, s.lease, s.rate, s.transport, s.fault


@dataclass(frozen=True)
class Diagnostic:
    tag: int
    state: str
    generation: int
    port: int | None
    lease: int | None
    rate: str | None
    transport: int
    limit: int
    admitted: int
    near: int
    part: int | None
    age: int | None
    peak: int
    handoff: int
    stage: str
    fault: str
    driver: str | None = None
    driver_part: int | None = None
    driver_age: int | None = None


def driver_fields(words, state, stage, fault, admitted, limit):
    if not words:
        return None, None, None
    code, part, age = fields(words, DRIVER_COLUMNS)
    if (code,part,age) == ("-","-","-"):
        return None, None, None
    if ((state,stage,fault) != ("LOST","LEASE","OUTPUT") or not admitted
            or code not in DRIVER_GUIDE):
        raise ValueError
    # La file a pu admettre d'autres quarts avant le constat de perte.
    part = number(part,0,7)
    if code == "FUTURE":
        if age != "-":
            raise ValueError
        return code, part, None
    age = number(age)
    if (code == "EXPIRED") != (age >= limit):
        raise ValueError
    return code, part, age


def parse_diagnostic(msg, *, extended=None):
    """CHECK et SUBMIT précèdent l’admission. Le relevé pilote concerne un quart déjà admis."""
    try:
        if not isinstance(msg,str) or len(msg)>768 or not msg.isascii() or not msg.isprintable():
            raise ValueError
        ok, family, verb, tag, *words = msg.split(" ")
        if (ok,family,verb) != ("OK","MTCOUT","DIAG") or not tag.startswith("#"):
            raise ValueError
        tag = number(tag[1:],1)
        base, extra = words[:len(COLUMNS)], words[len(COLUMNS):]
        if extended is not None and bool(extra) != extended:
            raise ValueError
        (state,generation,port,lease,rate,transport,limit,admitted,near,part,age,
         peak,handoff,stage,fault) = fields(base,COLUMNS)
        generation, transport = number(generation), number(transport)
        port, lease = optional(port,1,65535), optional(lease,1)
        part, age = optional(part,0,7), optional(age)
        limit, admitted, near, peak, handoff = map(number,(limit,admitted,near,peak,handoff))
        if (state not in STATES or rate not in (*RATES,"-") or fault not in CAUSES.get(stage,())
                or (rate == "-") != (generation == 0)
                or limit != (0 if rate == "-" else threshold(rate))
                or (port is None) != (lease is None)
                or (port is None) != (state == "OFF")
                or state == "OFF" and (stage not in ("-","LOCATE") or admitted or handoff or peak)
                or state != "OFF" and (not generation or stage == "LOCATE")
                or stage == "LOCATE" and not generation
                or (state == "RUNNING" and stage != "-") or (state == "LOST" and stage == "-")
                or near > admitted or (part is None) != (age is None)):
            raise ValueError
        refused = stage in ("CHECK","SUBMIT")
        checked = admitted + int(refused)
        if (not checked and (part is not None or peak or handoff)
                or checked and (part != (checked-1)%8 or age > peak)
                or (stage == "CHECK") != (bool(limit) and peak >= limit)
                or stage == "CHECK" and (age != peak or not admitted and handoff)
                or near and peak < (limit+1)//2
                or not refused and not near and limit and peak >= (limit+1)//2):
            raise ValueError
        proof = driver_fields(extra,state,stage,fault,admitted,limit)
        return Diagnostic(tag,state,generation,port,lease,None if rate == "-" else rate,transport,limit,
                          admitted,near,part,age,peak,handoff,stage,fault,*proof)
    except ValueError:
        raise ValueError("Diagnostic MTC incomplet ou incohérent.") from None


def count_text(n):
    return f"{n:,}".replace(",", " ")


def us(n):
    return f"{count_text(n)} µs" if n is not None else "—"


def loss_notice(s):
    if s.driver:
        lines = [f"LEASE   ·   Pilote   ·   Partie {s.driver_part} encadrée en rouge   ·   {s.driver}"]
        if s.driver_age is not None:
            lines.append(f"Retard au contrôle préalable du pilote   ·   {us(s.driver_age)}")
        lines.append(DRIVER_GUIDE[s.driver])
        return "\n".join(lines)
    if s.stage == "LEASE":
        return "LEASE   ·   Autorisation de sortie perdue, sans mesure du pilote.\nRelire les ports MIDI."
    return f"{s.stage} · {FAULTS[s.fault]} {GUIDE[s.stage]}"


class Timing:
    """Un seul DIAG à la fois. Un relevé ne peut acquitter aucune écriture."""
    def __init__(self, panel):
        self.panel = panel
        self.pending = self.context = self.sample = None
        self.again = float("inf")
        self.closed = False
        self.win = w = tk.Toplevel(panel.win,bg=BG,padx=14,pady=12)
        w.title("GrandFA   /   Diagnostic de sortie MTC")
        w.geometry("756x468")
        w.minsize(720,445)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Escape>", lambda _: self.close())
        head = row(w)
        label(head,"Quarts d’image   /   MTC",INK,19)
        self.badge = label(head,color=GOLD,size=16)
        button(head,"Fermer",self.close,"right")
        self.refresh = button(head,"Relire",self.read,"right")
        self.line = label(row(w),size=13,width=1,height=2,wraplength=660)
        strip = tk.Frame(w,bg=PANEL,padx=12,pady=9)
        strip.pack(fill="both",expand=True,pady=4)
        self.last = label(row(strip),width=1,size=15)
        self.graph = tk.Canvas(strip,bg=FIELD,height=56,width=500,highlightthickness=0)
        self.graph.pack(fill="x",pady=4)
        self.graph.bind("<Configure>",self.draw)
        self.metrics = {}
        for key, name in (("admitted","Quarts admis"),("near","Dont retard ≥ demi-limite"),
                          ("peak","Pic au contrôle"),("handoff","Durée maximale de remise")):
            line = row(strip)
            label(line,name,size=14)
            self.metrics[key] = label(line,"—",INK,15,side="right")
        self.notice = label(row(w),width=1,size=14,height=3,wraplength=660)
        label(row(w),"Mesures locales. La réception par le matériel ou MadMapper reste inconnue.",GOLD,13,width=1)
        self.show(None,"En attente du relevé de la frise.",GOLD)

    def key(self):
        p = self.panel
        if not p.connected() or p.status is None:
            return None
        return (p.process,identity(p.status))

    def matches(self, key):
        if not key or not self.context:
            return key is self.context
        return key[0] is self.context[0] and key[1] == self.context[1]

    def tick(self):
        if self.closed:
            return
        key = self.key()
        now = time.monotonic()
        if not self.matches(key):
            self.context, self.pending = key, None
            self.again = now if key else float("inf")
            self.show(None,"En attente de la nouvelle position de référence.",GOLD)
        if self.pending and now >= self.pending[1]:
            self.pending = None
            self.show(None,"Diagnostic hors délai. Relire pour réessayer.",ERROR)
        elif key and not self.pending and now >= self.again:
            self.read()

    def read(self):
        if self.closed or self.pending:
            return
        key = self.key()
        if not key or not self.matches(key):
            return
        self.again = float("inf")
        tag = next_tag()
        status = self.panel.status
        extended = status.state == "LOST" and status.fault == "OUTPUT"
        self.pending = tag, time.monotonic()+3., extended
        enable(self.refresh,False)
        self.panel.desk.dispatch(f"MTCOUT DIAG {tag}" + (" DRIVER" if extended else ""))

    def receive(self,msg):
        if self.closed or not self.pending or not isinstance(msg,str):
            return
        tag,deadline,extended = self.pending
        head = msg.split(" ",4)
        if head[0] not in ("OK","ERR") or head[1:4] != ["MTCOUT","DIAG",f"#{tag}"]:
            return
        self.pending = None
        if time.monotonic() >= deadline or not self.context or not self.matches(self.key()):
            self.show(None,"Réponse tardive ou session modifiée. Relire.",GOLD)
            return
        if msg.startswith("ERR "):
            self.show(None,"Diagnostic refusé. Vérifier la version du moteur.",ERROR)
            return
        try:
            s = parse_diagnostic(msg,extended=extended)
            if identity(s) != self.context[1]:
                raise ValueError("Changement de segment ou d’état. Relire après actualisation de la frise.")
            old = self.sample
            if old and any(getattr(s,k) < getattr(old,k) for k in self.metrics):
                raise ValueError("Compteurs MTC en recul. Relire le diagnostic du segment.")
        except ValueError as exc:
            self.show(None,str(exc),ERROR)
            return
        if s.state == "RUNNING":
            self.again = time.monotonic()+.75
        if s.stage != "-":
            self.show(s,loss_notice(s),ERROR)
        elif s.state == "OFF":
            self.show(s,"Envoi arrêté. Les compteurs du segment ont été remis à zéro.",DIM)
        elif not s.admitted:
            self.show(s,"Aucun quart encore admis.",GOLD)
        else:
            self.show(s,f"Les contrôles atteignant {us((s.limit+1)//2)} sont comptés à part. "
                      "Le moteur refuse le quart dès la limite. Le temps de remise inclut l’attente locale.",
                      GOLD if s.near else LIVE)

    def show(self,s,text,color):
        self.sample = s
        enable(self.refresh, bool(self.key() and not self.pending))
        state,tint = STATES[s.state] if s else ("À vérifier",GOLD)
        self.badge.configure(text=state,fg=tint)
        self.notice.configure(text=text,fg=color)
        route = "Lecture seule"
        if s and s.port:
            route = (f"Sortie {s.port}  ·  {RATES[s.rate]} i/s  ·  Génération du port {s.lease}\n"
                     f"Segment {s.generation}  ·  Frise {s.transport}")
        self.line.configure(text=route)
        for name, item in self.metrics.items():
            n = getattr(s,name) if s else None
            value = "—" if n is None else count_text(n) if name in ("admitted","near") else us(n)
            item.configure(text=value,fg=GOLD if n and name == "near" else INK)
        last = "Aucun contrôle de quart"
        if s and s.part is not None:
            part = f"Partie {s.part}"
            if s.stage == "LEASE":
                part = f"Générateur   ·   {part} admise"
            last = f"{part}   ·   {us(s.age)} au contrôle   /   limite {us(s.limit)}"
        self.last.configure(text=last,fg=ERROR if s and s.stage=="CHECK" else INK)
        self.draw()

    def draw(self,_event=None):
        g,s = self.graph,self.sample
        g.delete("all")
        width = max(80,g.winfo_width()-20)
        for part in range(8):
            left = 10+part*width/8
            right = 10+(part+1)*width/8-3
            active = s and s.part == part
            fail = active and s.stage in ("SUBMIT","CHECK")
            shade = ERROR if fail else LIVE if active else PANEL
            g.create_rectangle(left,6,right,28,fill=shade,outline="")
            if s and s.driver_part == part:
                g.create_rectangle(left+1,7,right-1,27,outline=ERROR,width=2,tags="driver")
            g.create_text((left+right)/2,17,text=str(part),fill=BG if active else DIM,
                          font=("Helvetica",-13,"bold"))
        g.create_rectangle(10,36,10+width,47,fill=PANEL,outline="")
        if s and s.age is not None:
            x = 10+width*min(s.age,s.limit)/s.limit
            color = ERROR if s.age>=s.limit else GOLD if s.age*2>=s.limit else LIVE
            if x>10:
                g.create_rectangle(10,36,x,47,fill=color,outline="")
        g.create_line(10+width/2,33,10+width/2,50,fill=GOLD)
        g.create_line(10+width,33,10+width,50,fill=ERROR,width=2)

    def destroyed(self,event):
        if event.widget is self.win:
            self.close(False)

    def close(self,destroy=True):
        if not self.closed:
            self.closed = True
            self.pending = self.context = self.sample = None
            if self.panel.timing is self:
                self.panel.timing = None
            if destroy:
                self.win.destroy()
