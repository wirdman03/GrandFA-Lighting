"""Fenêtre de conduite temporelle et aperçu du retour DMX."""
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import surface_cue_number as cues3
    from . import appearance as palette, desk_keys as keys, profiles
    from .stage import Stage
else:
    import surface_cue_number as cues3
    import appearance as palette
    import desk_keys as keys
    import profiles
    from stage import Stage

PANEL, BG, TEXT, MUTED = palette.PANEL, palette.BACKGROUND, palette.TEXT, palette.SUBTLE
GREEN, GOLD, YELLOW = "#79e6bc", "#ffcb78", palette.ACCENT


def stamp(ms):
    return f"{ms//60000:02}:{ms//1000%60:02}.{ms%1000:03}"


def lamps(frame, patch):
    data = bytearray(32)
    if frame is not None:
        for j, fixture in enumerate(patch[:8]):
            data[j*4:j*4+4] = profiles.light(profiles.decode(frame, fixture))
    return bytes(data)


def list_events(message):
    fields = message.split(" ")
    if fields[:3] != ["OK", "TC", "LIST"]:
        raise ValueError("Liste de repères inattendue.")
    result = []
    for field in fields[3:]:
        stamp, _, address = field.partition("@")
        sid, cue = cues3.parse_address(address)
        if (not re.fullmatch(r"0|[1-9][0-9]{0,19}", stamp) or int(stamp) >= 2**64
                or result and result[-1][:2] >= (int(stamp), sid)):
            raise ValueError("Repères hors ordre ou date incorrecte.")
        result.append((int(stamp), sid, cue))
    return result


class Show:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=8, pady=8)
        keys.install(self.win)
        self.win.title("GrandFA   /   Scène et timecode")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.minsize(810, 625)
        self.win.geometry("900x668")
        self.pending = False
        self.preview = None
        self.events = []
        self.levels = {}
        self.position = 0
        self.mode = "STOPPED"
        self.timer = None
        self.patch = []
        self.cue = None
        self.opacity = 1
        self.universe = 1
        self.end = 10000
        head = self.row(palette.HOVER)
        tk.Frame(head, bg=YELLOW, width=3).pack(side="left", fill="y", padx=(0, 8))
        self.clock = self.label(head, "00:00.000", YELLOW, 18)
        self.clock.configure(font=(keys.MONO, -18, "bold"))
        self.state = self.label(head, "ARRÊT")
        self.video = self.label(head, "VIDÉO SIMULÉE")
        self.button(head, "Mesurer", lambda: self.desk.dispatch("MM SYNC"), "right")
        self.button(head, "Variation DMX", lambda: self.send("MM CHANGE"), "right")
        tempo = self.row()
        self.tempo = self.label(tempo, "120 BPM", GREEN)
        self.speed = self.field(tempo, "100", 4)
        self.button(tempo, "Vitesse %", lambda: self.set_speed("RATE",self.speed))
        self.bpm = self.field(tempo, "120", 4)
        self.button(tempo, "BPM", lambda: self.set_speed("BPM",self.bpm))
        self.button(tempo, "Tap", lambda: self.send("TC TAP"))
        self.button(tempo, "Scène 3D", self.desk.open_scene, "right")
        self.stage = Stage(self.win)
        # Seule la scène absorbe l’espace libre. Laisser accessibles les
        # rangées situées après elle même si une légende occupe deux lignes.
        self.stage.configure(height=110)
        self.stage.pack(fill="both", expand=True)
        self.legend = self.label(self.row(), "En attente du patch", MUTED, 12)
        self.legend.configure(wraplength=750, justify="left")
        bar = self.row()
        self.play_key = self.button(bar, "▶  Lecture", lambda: self.send("TC PLAY"))
        self.pause_key = self.button(bar, "Pause", lambda: self.send("TC PAUSE"))
        self.button(bar, "Réarmer", lambda: self.send("TC STOP"))
        self.button(bar, "Tout arrêter", lambda: self.send("STOP ALL")).configure(style=keys.STOP)
        self.label(bar, "Position  /  ms", MUTED)
        self.at = self.field(bar, "0", 9)
        self.button(bar, "Aller", lambda: self.send("TC SEEK "+self.at.get()))
        area = self.row()
        scroll = ttk.Scrollbar(area, orient="vertical")
        scroll.pack(side="right",fill="y")
        self.canvas = tk.Canvas(area, yscrollcommand=scroll.set, height=141, bg=palette.FIELD, highlightthickness=0)
        scroll.configure(command=self.canvas.yview)
        self.canvas.pack(fill="x", pady=4)
        self.canvas.bind("<Button-1>", self.pick)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        edit = self.row()
        self.label(edit, "Séquence")
        self.sequence = self.field(edit, "1", 5)
        self.label(edit, "Cue")
        self.number = self.field(edit, "1", 8)
        self.button(edit, "Ajouter ici", lambda: self.edit("ADD"))
        self.button(edit, "Supprimer", lambda: self.edit("DELETE"))
        self.button(edit, "Actualiser", self.refresh)
        self.preview_key = self.button(edit, "Aperçu", self.inspect)
        self.live_key = self.button(edit, "Direct", self.live)
        self.preview_colors()
        gain = self.row()
        self.label(gain, "Niveau de séquence  /  %")
        self.level = self.field(gain, "100", 5)
        self.button(gain, "Fixer le point", lambda: self.point(False))
        self.button(gain, "Retirer le point", lambda: self.point(True))
        self.hint = self.label(self.row(), "Cliquer pour choisir une position ou un événement. Aller recale les lectures.", MUTED)
        self.hint.configure(wraplength=750, justify="left")
        self.refresh()
        self.poll()

    def row(self, bg=PANEL):
        frame = tk.Frame(self.win, bg=bg, padx=5, pady=3)
        frame.pack(fill="x", pady=1)
        return frame

    def label(self, parent, name, color=TEXT, size=13):
        lab = tk.Label(parent, text=name, fg=color, bg=parent["bg"], font=(keys.FAMILY, -size, "bold"))
        lab.pack(side="left", padx=(0,6))
        return lab

    def button(self, parent, title, action, side="left"):
        btn = keys.Key(parent, title, action)
        btn.pack(side=side, padx=(0,3))
        return btn

    def field(self, parent, value, width):
        field = tk.Entry(parent, width=width, fg=TEXT, bg=palette.FIELD, insertbackground=YELLOW,
                         highlightbackground=palette.BORDER, highlightcolor=YELLOW, relief="flat",
                         selectbackground=palette.SELECT, selectforeground=YELLOW,
                         highlightthickness=1, font=(keys.MONO, -13))
        field.insert(0,value)
        field.pack(side="left", padx=(0,5), ipady=4)
        return field

    def send(self, line):
        self.desk.dispatch(line)

    def set_speed(self,kind,field):
        number=field.get().strip()
        if number.isdecimal():
            self.send(f"TC {kind} {number}")
        else:
            self.hint.configure(text="Saisir un entier.",fg=GOLD)

    def target(self):
        try:
            timestamp, seq, cue = (e.get().strip() for e in (self.at,self.sequence,self.number))
            if (not re.fullmatch("[0-9]{1,20}", timestamp) or int(timestamp) >= 2**64
                    or not re.fullmatch("[1-9][0-9]{0,4}", seq) or int(seq) > 65535):
                raise ValueError
            return int(timestamp), f"{seq}:{cues3.parse_input(cue)}"
        except ValueError:
            self.hint.configure(text="Vérifier l’instant, la séquence et la cue.",fg=GOLD)
            return None

    def edit(self, action):
        if action not in ("ADD", "DELETE"):
            return
        target = self.target()
        if target:
            self.send(f"TC {action} {target[0]} {target[1]}")

    def refresh(self):
        self.send("TC LIST")
        self.send("TC LEVELS")

    def point(self, remove):
        at, sid = self.at.get().strip(), self.sequence.get().strip()
        try:
            value = 0 if remove else float(self.level.get().replace(",","."))
            if not 0 <= value <= 100 or not at.isdecimal() or not sid.isdecimal():
                raise ValueError
        except ValueError:
            self.hint.configure(text="Vérifier la position, la séquence et le niveau de 0 à 100 %.", fg=GOLD)
            return
        level = "OFF" if remove else round(value * 65535 / 100)
        self.send(f"TC LEVEL {at} {sid} {level}")

    def inspect(self):
        target = self.target()
        if target:
            self.send(f"PREVIEW {target[1]} {target[0]} {self.universe}")

    def preview_colors(self):
        isolated = self.preview is not None
        self.preview_key.configure(style=keys.ACTIVE if isolated else keys.NORMAL)
        self.live_key.configure(style=keys.NORMAL if isolated else keys.ACTIVE)

    def live(self):
        self.preview=None
        self.preview_colors()
        self.hint.configure(text="Retour à la capture du moteur.",fg=GREEN)

    def poll(self):
        if self.desk.closing:
            return
        if (not self.pending or time.monotonic()-self.pending>2) and self.desk.proc.poll() is None:
            self.pending = time.monotonic()
            try:
                self.desk.proc.stdin.write(f"VIEW {self.universe}\n")
                self.desk.proc.stdin.flush()
            except (OSError,ValueError):
                self.state.configure(text="HORS LIGNE",fg=GOLD)
                self.pending = False
        self.timer = self.win.after(120, self.poll)

    def receive(self, msg):
        if msg.startswith("OK PREVIEW "):
            _,_,u,n,data=msg.split()
            if int(u)==self.universe:
                self.preview=(bytes.fromhex(data),int(n) or None)
                self.preview_colors()
                self.hint.configure(text="Aperçu isolé de la cue. Les commandes de transport restent actives.",fg=GOLD)
            return True
        if msg.startswith("OK VIEW "):
            self.pending = False
            state = dict(re.findall(r"(\w+)=([^ ]+)",msg))
            if self.mode != state["mode"]:
                self.play_key.configure(style=keys.LIVE if state["mode"] == "PLAYING" else keys.NORMAL)
                self.pause_key.configure(style=keys.ACTIVE if state["mode"] == "PAUSED" else keys.NORMAL)
            self.mode = state["mode"]
            tempo_label = f"{float(state['bpm']):g} BPM   ·   {float(state['rate_pct']):g} %   ·   {state['source']}"
            if state['source'] == 'MIDI' and state['beat_state'] != 'LOCKED':
                tempo_label = "Horloge MIDI   ·   " + {"WAIT":"Synchronisation", "LOST":"Perdue",
                                                        "OFF":"Arrêtée"}.get(state['beat_state'], "En attente")
            self.tempo.configure(text=tempo_label,
                                 fg=GOLD if state["beat_state"]=="LOST" else GREEN)
            self.position = int(state["position_ms"])
            self.cue = int(state["cue"]) if state["cue"]!="-" else None
            self.opacity = float(state["opacity"]) if state["opacity"]!="-" else 1
            if not re.search(rf" RIG {self.universe} ",msg):
                return True
            self.patch = profiles.rig(msg)
            clock = stamp(self.position)
            self.clock.configure(text=clock, font=(keys.MONO, -13 if len(clock) > 13 else -18, "bold"))
            self.state.configure(text={"STOPPED":"ARRÊT","LOST":"SOURCE PERDUE","PAUSED":"PAUSE",
                                        "PLAYING":"LECTURE","SYNC":"SYNCHRO","REVERSE":"ARRIÈRE"}[self.mode],
                                 fg=GOLD if self.mode=="LOST" else TEXT)
            self.video.configure(text=f"VIDÉO SIMULÉE   /   {self.cue or '—'}    {self.opacity:.0%}")
            self.draw()
            return True
        if msg.startswith("OK TC LEVELS"):
            self.levels = {}
            for t,s,v in re.findall(r"(\d+)@(\d+)=(\d+)", msg):
                self.levels.setdefault(int(s),[]).append((int(t),int(v)))
            self.draw()
        if msg.startswith(("OK TC LIST", "ERR TC LIST")):
            try:
                self.events = list_events(msg)
            except ValueError:
                self.events = []
                self.hint.configure(text="Repères illisibles. Actualiser la conduite.",fg=GOLD)
            self.draw()
        if msg.startswith(("OK LOAD","OK RESTORE","OK RECOVER","OK RESUME", "OK STANDBY")):
            self.live()
        if msg.startswith("OK RENUMEDIT"):
            self.number.delete(0,"end")
            self.events=[]
            self.live()
            self.draw()
        if msg.startswith(("OK RENUMEDIT","OK TCEDIT","OK TCSET ","OK TC LEVEL ","OK TC ADD ","OK TC DELETE ","OK UNDO","OK REDO","OK LOAD","OK RESTORE","OK RECOVER","OK RESUME", "OK STANDBY")):
            self.refresh()
        if msg.startswith("ERR "):
            self.hint.configure(text=msg[:90],fg=GOLD)
        if msg.startswith(("OK MM SYNC samples=", "OK MM CHANGE samples=")):
            measure = "Variation DMX" if "MM CHANGE" in msg else "Réceptions locales"
            fields = dict(re.findall(r"(\w+)=([^ ]+)",msg))
            self.hint.configure(text=f"{measure}   /   {fields['samples']} paires    ·    p95 absolu {fields['abs_p95_us']} µs    ·    {fields['pending']} en attente    ·    {fields['missed']} manquées",fg=GREEN if int(fields['samples']) else GOLD)
        return False

    def display(self, universe, frame):
        if universe != self.universe:
            self.patch = []
            self.preview=None
            self.preview_colors()
            self.universe = universe
        if self.preview is not None:
            preview,cue=self.preview
            self.legend.configure(text=f"APERÇU ISOLÉ    /    Univers {universe}     ·     Le direct continue",fg=GOLD)
            self.stage.render(lamps(preview,self.patch),cue,1)
            return
        ids = "  ·  ".join(f"{j+1:02} → {i}" for j,(i,_,_) in enumerate(self.patch[:8]))
        title = f"U{universe}   /   " + (ids or "Aucun appareil")
        self.legend.configure(text=title if frame else "Aucune capture récente", fg=MUTED if frame else GOLD)
        self.stage.render(lamps(frame,self.patch),self.cue,self.opacity)

    def draw(self):
        c = self.canvas
        c.delete("all")
        w=max(10,c.winfo_width()-30)
        self.end=max(10000,self.position+1000,max((e[0] for e in self.events),default=0)+1000)
        tracks = sorted({s for _,s,_ in self.events} | self.levels.keys())
        rows = {s: 35+45*i for i,s in enumerate(tracks)}
        height = max(141, 26+45*len(tracks))
        c.configure(scrollregion=(0,0,w+30,height))
        self.end=max(self.end,max((points[-1][0]+1000 for points in self.levels.values()),default=0))
        for j in range(11):
            x=15+w*j/10
            c.create_line(x,24,x,height,fill=palette.BORDER)
            if j%2==0:
                c.create_text(x,11,text=f"{self.end*j/10000:.1f}s",fill=MUTED,anchor="w" if j==0 else "e" if j==10 else "center")
        self.points=[]
        for s,points in self.levels.items():
            last=None
            for t,v in points:
                x,y=15+w*t/self.end,rows[s]+30-19*v/65535
                if last:
                    c.create_line(*last,x,y,fill=GREEN,width=2)
                c.create_oval(x-3,y-3,x+3,y+3,fill=GREEN,outline="")
                self.points.append((x,y,t,s,None))
                last=x,y
            c.create_line(*last,w+15,last[1],fill=GREEN,dash=(3,3))
            c.create_text(1,rows[s]+20,text=str(s),anchor="w",fill=GREEN)
        for t,s,n in self.events:
            x=15+w*t/self.end
            y=rows[s]
            c.create_rectangle(x-4,y-6,x+3,y+6,fill=GOLD if t<=self.position else MUTED,outline="")
            c.create_text(x+7,y,text=f"{s}:{n}",anchor="w",fill=TEXT)
            self.points.append((x,y,t,s,n))
        x=15+w*self.position/self.end
        c.create_line(x,22,x,height,width=2,fill=YELLOW)

    def pick(self, event):
        pos=round(max(0,min(1,(event.x-15)/max(1,self.canvas.winfo_width()-30)))*self.end)
        py = self.canvas.canvasy(event.y)
        nearest = min(self.points, key=lambda p:(event.x-p[0])**2+(py-p[1])**2,default=None)
        if nearest:
            x,y,t,s,n=nearest
            if abs(x-event.x)<13 and abs(y-py)<10:
                pos=t
                target,value=(self.number,n) if n is not None else (self.level, round(dict(self.levels[s])[t]*100/65535,3))
                for field,val in ((self.sequence,s),(target,value)):
                    field.delete(0,"end")
                    field.insert(0,str(val))
        self.at.delete(0,"end")
        self.at.insert(0,str(pos))
        self.hint.configure(text="Position sélectionnée  /  "+stamp(pos),fg=MUTED)

    def close(self):
        if self.timer:
            self.win.after_cancel(self.timer)
        self.desk.show = None
        self.win.destroy()
