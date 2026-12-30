"""Visible, expiring consent for the local MCP bridge. Nothing is saved."""
import json
from pathlib import Path
import sys
from time import monotonic
import tkinter as tk

if __package__:
    from . import mcp_desk as host
    from .surface_paint import Paint, CYAN, SOFT, WHITE, DIM, GREEN, RED, YELLOW, BLACK, DARK, BAR, KEY, SELECT
else:
    import mcp_desk as host
    from surface_paint import Paint, CYAN, SOFT, WHITE, DIM, GREEN, RED, YELLOW, BLACK, DARK, BAR, KEY, SELECT


LEVELS = {
    host.READ: ("Lecture", "Patch, presets, cues, DMX, USB", CYAN),
    host.PATCH: ("Patch", "Lecture et ajout de projecteurs", YELLOW),
    host.LIVE: ("Conduite", "Programmation et lecture", RED),
}

# The grants come from the controller. These short captions are presentation
# only. Client arguments, tool results and pairing data never enter this list.
PAGE = 6
CAPTIONS = {
    "status": "Lire l’état du spectacle et de la lecture",
    "fixtures": "Consulter le patch et les modes",
    "library": "Rechercher un modèle dans la bibliothèque",
    "groups": "Vérifier les membres et leur ordre",
    "presets": "Lire les banques de presets et de couleurs",
    "sequences": "Lister les séquences",
    "cues": "Consulter les cues d’une séquence",
    "fixture_output": "Vérifier les valeurs calculées d’un projecteur",
    "dmx": "Lire les canaux DMX calculés",
    "usb_output": "Consulter la dernière trame USB disponible",
    "patch": "Ajouter des projecteurs au patch",
    "store_group": "Créer un groupe sur une case libre",
    "store_dimmer": "Créer un preset Dimmer sur une case libre",
    "store_palette": "Créer une palette RGB ou RGBW",
    "name_slot": "Donner un premier nom à une case",
    "intensity": "Régler l’intensité d’un projecteur",
    "group_intensity": "Régler l’intensité d’un groupe",
    "color": "Régler la couleur et le niveau d’un projecteur",
    "group_color": "Régler la couleur et le niveau d’un groupe",
    "preset": "Rappeler un preset sur un projecteur",
    "group_preset": "Rappeler un preset sur tout un groupe",
    "clear": "Vider le programmeur",
    "store_cue": "Créer une cue avec les valeurs actives",
    "playback": "Jouer, suspendre ou arrêter une séquence",
}
EXAMPLES = {
    host.READ: "Vérifie l’adresse, le mode et les niveaux du projecteur 1.",
    host.PATCH: "Cherche les modes du PAR SHEHDS 18×12 et indique les adresses déjà occupées.",
    host.LIVE: "Crée un preset Dimmer à 10 % dans une case libre, sans le rappeler.",
}


def tools_for(mode):
    allowed = host.SCOPE[mode]
    return [("lanterne_"+key, caption) for key, caption in CAPTIONS.items() if "lanterne_"+key in allowed]


def command():
    root = Path(__file__).resolve().parents[1]
    if sys.platform == "darwin" and root.name == "Resources" and root.parent.name == "Contents":
        return str(root.parent/"MacOS"/"Lanterne"), ["--mcp"]
    if sys.platform == "win32":
        for cli in ("GrandFA-CLI.exe", "Lanterne-CLI.exe"):
            if (root/cli).is_file():
                return str(root/cli), ["--mcp"]
    if sys.platform.startswith("linux") and (root/"launch.py").is_file():
        return sys.executable, ["-I","-B","-S","-X","utf8",str(root/"launch.py"),"pupitre","--mcp"]
    return sys.executable, ["-I", "-B", "-S", "-X", "utf8", str(root/"ui"/"mcp_server.py")]


def config(pairing, toml=False):
    if not pairing:
        raise ValueError("Activer d’abord la liaison.")
    executable, args = command()
    env = {"LANTERNE_MCP_PAIRING": pairing}
    if toml:
        return ("[mcp_servers.lanterne]\ncommand = " + json.dumps(executable, ensure_ascii=False)
                + "\nargs = " + json.dumps(args, ensure_ascii=False)
                + "\n[mcp_servers.lanterne.env]\nLANTERNE_MCP_PAIRING = " + json.dumps(pairing) + "\n")
    return json.dumps({"mcpServers": {"lanterne": {"command": executable, "args": args, "env": env}}},
                      ensure_ascii=False, indent=2)


class Panel:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BLACK)
        self.win.title("GrandFA   /   AI Control   ·   MCP")
        self.win.geometry("864x532")
        self.win.minsize(728, 454)
        self.canvas = tk.Canvas(self.win, bg=BLACK, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.paint = Paint(self.canvas)
        self.win._grandfa_paint = self.paint
        self.level = host.READ
        self.page = None
        self.timer = None
        self.closed = False
        self.confirm = False
        self.recent = []
        self.control = host.Control(desk, self.report)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroy)
        self.win.bind("<Escape>", lambda _: self.close())
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<Button-1>", self.click)
        self.pulse()

    def close(self):
        if not self.closed:
            self.win.destroy()

    def destroy(self, e):
        if e.widget is self.win:
            self.closed = True
            if self.timer is not None:
                self.win.after_cancel(self.timer)
            self.control.stop()
            if self.desk.mcp is self:
                self.desk.mcp = None

    def report(self, text):
        self.recent = ([text]+self.recent)[:3]
        if not self.closed:
            self.draw()

    def pulse(self):
        if not self.closed:
            self.draw()
            self.timer = self.win.after(500, self.pulse)

    def click(self, e):
        key = self.paint.at(e.x, e.y)[0]
        if key:
            self.action(key)

    def action(self, key):
        c = self.control
        if self.closed:
            return
        if key == "close":
            self.close()
            return
        if key == "stop":
            self.confirm = False
            self.page = None
            c.stop()
            self.level = host.READ
        elif key == "catalog":
            self.confirm = False
            self.page = 0 if self.page is None else None
        elif key in LEVELS and not c.bridge:
            self.confirm = False
            self.level = key
            if self.page is not None:
                self.page = 0
        elif self.page is not None:
            if key in ("prev", "next"):
                end = (len(host.SCOPE[self.level])-1)//PAGE
                self.page = max(0, min(end, self.page + (1 if key=="next" else -1)))
            elif key == "return":
                self.page = None
            # No activation, renewal or clipboard action from the catalog.
        elif not c.bridge and key == "start":
            if self.level == host.LIVE and not self.confirm:
                self.confirm = True
            else:
                self.confirm = False
                try:
                    c.start(self.level)
                except (OSError, RuntimeError, ValueError):
                    self.report("Liaison indisponible. Vérifie le pupitre et sa connexion au moteur.")
                else:
                    self.report("Accès ouvert pendant dix minutes.")
        elif c.bridge and key == "renew":
            c.renew()
        elif c.bridge and key in ("json", "toml") and c.authorized():
            try:
                data = config(c.bridge.pairing, key=="toml")
                self.win.clipboard_clear()
                self.win.clipboard_append(data)
            except (ValueError, tk.TclError):
                self.report("Copie impossible. Vérifie le presse-papiers.")
            else:
                self.report("Configuration privée copiée. Colle-la dans ton client MCP local.")
        self.draw()

    def catalog(self, p, top, w, h, step, active):
        entries = tools_for(self.level)
        start = self.page*PAGE
        end = min(len(entries), start+PAGE)
        bottom = h-step-7
        line = (bottom-top-step-29)/PAGE
        p.box(4,top,w-4,top+step-2,DARK)
        if start:
            p.button((4,top,118,top+step-2),"prev","◀   Précédent",bg=BAR,size=13)
        if end < len(entries):
            p.button((w-118,top,w-4,top+step-2),"next","Suivant   ▶",bg=BAR,size=13)
        caption = LEVELS[self.level][0]
        p.txt(w/2,top+step/2,f"{caption}     ·     {start+1} à {end} sur {len(entries)}",WHITE,15,bold=True)
        split = min(310, round(w*.40))
        for i, (name, detail) in enumerate(entries[start:end]):
            a = top+step+i*line
            color = CYAN if name in host.READS else YELLOW if name in host.SCOPE[host.PATCH] else RED
            p.box(4,a,w-4,a+line-2,KEY if i%2 else DARK)
            p.box(4,a,8,a+line-2,color)
            p.txt(18,a+line/2,name,color,13,"w",True,width=split-24,mono=True)
            p.txt(split,a+line/2,detail,WHITE,13,"w",width=w-split-12)
        message = self.recent[0] if self.recent else "Consultation seule. Aucun outil ne peut armer les sorties."
        p.txt(14,bottom-15,message,SOFT,13,"w",width=w-28)
        if active:
            p.button((3,bottom+2,w/2-2,h-2),"stop","Révoquer l’accès MCP",bg="#763635",edge=RED,bold=True)
            p.button((w/2+2,bottom+2,w-3,h-2),"return","Retour à la liaison",bg=BAR)
        else:
            p.button((3,bottom+2,w-3,h-2),"return","Retour aux réglages",bg=BAR)

    def draw(self):
        if self.closed:
            return
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 660 or h < 430:
            return
        p, c = self.paint, self.control
        p.begin(w,h)
        p.scale=1
        active = bool(c.bridge)
        step = min(50, h/10.3)
        p.box(0,0,w,h,BLACK)
        p.box(0,0,w,step,"#9696a1")
        p.txt(13,step/2,"AI Control   /   MCP",BLACK,17,"w",True)
        count = len(host.SCOPE[self.level])
        label = "Retour" if self.page is not None else f"Voir les outils   ·   {count} / {len(host.SCOPE[host.LIVE])}"
        p.button((w/2-108,3,w/2+108,step-3),"catalog",label,fg=CYAN,bg=KEY,bold=True)
        p.button((w-56,0,w,step),"close","×",size=21)
        seconds = max(0, int(c.expires-monotonic()))
        ttl = f"{seconds//60:02d}:{seconds%60:02d}"
        p.txt(w-71,step/2,("Actif   ·   "+ttl) if active else "Désactivé",BLACK,15,"e",True)
        y=step+4
        for i,(name,(caption,detail,color)) in enumerate(LEVELS.items()):
            x, r = 2+i*(w-4)/3, 2+(i+1)*(w-4)/3
            chosen = self.level==name
            p.box(x+2,y,r-2,y+1.5*step,SELECT if chosen else KEY)
            p.box(x+4,y,r-4,y+3,color if chosen else BAR)
            p.txt((x+r)/2,y+step*.47,caption,color if chosen else WHITE,16,bold=True)
            p.txt((x+r)/2,y+step*1.08,detail,SOFT,12,width=r-x-12)
            if not active:
                p.region(name,(x,y,r,y+step*1.5))
        y += step*1.5+5
        if self.page is not None:
            self.catalog(p, y, w, h, step, active)
            p.end()
            return
        p.box(4,y,w-4,y+step*2.38,DARK)
        p.txt(16,y+step*.36,"Sur cet ordinateur uniquement   ·   MCP stdio",CYAN,15,"w",True)
        note = {host.READ:"L’IA peut lire le spectacle, le DMX calculé et la dernière trame USB disponible.",
                host.PATCH:"L’ajout modifie le spectacle. La liaison USB doit être désarmée.",
                host.LIVE:"Les commandes de l’IA peuvent agir immédiatement sur les sorties armées."}[self.level]
        for j,line in enumerate((note, "Aucun accès aux fichiers, aux réglages réseau ou à l’armement des sorties.",
                                 "Fermer cette fenêtre révoque l’accès. Les valeurs et les séquences en cours restent en place.")):
            p.txt(16,y+step*(.96+.51*j),line,RED if not j and self.level==host.LIVE else WHITE,
                  13,"w",width=w-32)
        y += step*2.38+5
        if active:
            p.button((3,y,w/2,y+step),"json","Copier la configuration JSON",True)
            p.button((w/2,y,w-3,y+step),"toml","Copier pour Codex   ·   TOML",bg=BAR)
        else:
            p.box(4,y,w-4,y+step,BAR)
            p.txt(16,y+step/2,"Active l’accès puis copie la configuration dans ton client IA.",WHITE,14,"w")
        y+=step+8
        p.txt(14,y+8,"La configuration contient une clé temporaire privée. Garde-la sur cet ordinateur.",
              YELLOW if active else SOFT,13,"w",width=w-25)
        y+=25
        if not self.recent:
            p.txt(14,y+8,"Exemple de demande",CYAN,13,"w",True,width=w-24)
            p.txt(14,y+30,"« "+EXAMPLES[self.level]+" »",WHITE,13,"w",width=w-24)
        for i, msg in enumerate(self.recent):
            if y+20*i+12 < h-step-12:
                p.txt(14,y+i*20+8,msg,WHITE if i==0 else DIM,13,"w",width=w-24)
        if active:
            split = int(w * .64)
            p.button((3,h-step-5,split-2,h-2),"stop","Révoquer l’accès MCP",bg="#763635",edge=RED,bold=True)
            p.button((split+2,h-step-5,w-3,h-2),"renew","Remettre à 10 min",fg=CYAN,bg=BAR,bold=True)
        else:
            color = LEVELS[self.level][2]
            action = "Confirmer la conduite réelle" if self.confirm else "Activer   /   "+LEVELS[self.level][0]
            p.button((3,h-step-5,w-3,h-2),"start",action,fg=color,bg=BAR,edge=color,bold=True)
        p.end()
