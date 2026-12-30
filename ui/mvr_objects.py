"""Carte des origines MVR. Aucune lecture de fichier, commande ou émission."""
import math
import tkinter as tk
from tkinter import ttk

if __package__:
    from .gridview import BG, INK, DIM, LIVE, GOLD, watch_write
else:
    from gridview import BG, INK, DIM, LIVE, GOLD, watch_write

KINDS = {
    "SceneObject": ("Décor", "#81bdff"), "Truss": ("Pont", LIVE), "Support": ("Support", GOLD),
    "VideoScreen": ("Écran", "#ed9fc8"), "Projector": ("Vidéoproj.", "#c7a7ff"),
    "Symbol": ("Symbole", "#ffad66"),
}


def video_lines(row):
    if row.kind not in ("VideoScreen", "Projector"):
        return
    yield ("Écran vidéo" if row.kind == "VideoScreen" else "Vidéoprojecteur") + " · hors patch DMX"
    for tag, label in row.video_labels:
        yield f"{tag} · {label}"
    if not row.sources:
        yield "Aucune source vidéo lisible."
    for source in row.sources:
        label = f"Projection {source.projection}" if source.projection else "Source"
        scale = f" · {source.scale}" if source.scale else ""
        yield f"{label} · {source.kind} · {source.value} · géométrie {source.geometry}{scale}"
    if row.video_pose:
        for axis, vector in zip("UVW", row.video_pose[:3]):
            yield f"Axe {axis}   " + "   ".join(f"{v:.6g}" for v in vector)
    if row.video_marks:
        yield "Repères du plan · G origine Geometry3D · F visée contenue, sans affectation vidéo."
        for mark in row.video_marks:
            label = mark.kind[0]+str(mark.index)
            uuid = f" · {mark.uuid}" if mark.uuid else ""
            where = xyz(mark.pose[3]) if mark.pose else "Pose indisponible"
            yield f"{label} · {mark.name or 'Sans nom'} · {where}{uuid}"
    yield "Déclarations seules · géométries non vérifiées · aucune liaison vidéo."
    yield "Export générique sans modèles, sources, points de visée ni commandes vidéo."


def symbol_paths(rows):
    """Stable within the unfiltered inventory, including duplicate XML references."""
    ranks, paths = {}, {(): "S"}
    for row in rows:
        if not row.symbol:
            yield ""
            continue
        parents = tuple(p.uuid for p in row.symbol.parents if p.kind == "Symbol")
        n = ranks[parents] = ranks.get(parents,0)+1
        code = paths[parents] + str(n)
        paths[(*parents,row.uuid)] = code+"."
        yield code


def symbol_lines(row):
    symbol = row.symbol
    if not symbol:
        return
    yield f"Symbole · Symdef {symbol.symdef}"
    yield "Parenté · " + "  /  ".join(parent.name or parent.kind for parent in symbol.parents)
    yield f"P · origine du parent · {xyz(symbol.parent_m[3])}"
    for n, parent in enumerate(symbol.parents, 1):
        yield f"{n} · {parent.kind} {parent.name} · {parent.uuid}"
    for axis, vector in zip("UVW", symbol.matrix_m[:3]):
        yield f"Axe {axis}   " + "   ".join(f"{v:.6g}" for v in vector)
    for origin in symbol.models:
        yield f"G{origin.index} · {origin.name} · {xyz(origin.matrix_m[3])}"
    if len(symbol.models) > 32:
        yield "Dessin limité aux 32 premières origines de modèle de ce symbole."
    yield "P et G · repères locaux composés. Modèles référencés dans l’archive, sans lecture du contenu."


def project(position, view, turn=0):
    """Parallel projection. The last coordinate increases towards the observer."""
    x, y, z = position
    if view == "XY":
        return x, y, z
    if view == "XZ":
        return x, z, -y
    for _ in range(turn % 4):
        x, y = -y, x
    return (x-y)/math.sqrt(2), (2*z-x-y)/math.sqrt(6), (x+y+z)/math.sqrt(3)


def _compass(canvas, width, turn):
    x, y = width-31, 31
    for i, (letter, color) in enumerate(zip("XYZ", ("#fe9f90", LIVE, "#81bdff"))):
        u, v, _ = project(tuple(int(i == j) for j in range(3)), "3D", turn)
        canvas.create_line(x, y, x+13*u, y-13*v, fill=color, width=2, tags="compass")
        canvas.create_text(x+23*u, y-23*v, text=letter, fill=color, tags="compass")


def inventory(report):
    rows = report.objects
    placed = sum(r.position_m is not None for r in rows)
    count = f"{len(rows):,}/{report.object_total:,}".replace(",", " ")
    video = sum(r.kind in ("VideoScreen", "Projector") for r in rows)
    extra = f" dont {video} vidéo" if video else ""
    symbols = sum(r.symbol is not None for r in rows)
    if symbols:
        extra += f" · {symbols} symbole" + ("s" if symbols > 1 else "")
    return f"{count} objets examinés{extra}   ·   {placed} positions en m   ·   Objets non importés"


def coordinates(row):
    if row.position_m is None:
        return "Pose indisponible"
    return xyz(row.position_m)


def xyz(position):
    return "   ".join(f"{axis} {x:.6g} m" for axis,x in zip("XYZ",position))


def scale_key(scale, width):
    """A metric 1/2/5 interval up to 18 % of the available map width."""
    if not math.isfinite(scale) or scale <= 0 or width < 225:
        return None
    limit = min(98, width * .18) / scale
    if not math.isfinite(limit) or limit < .000001:
        return None
    base = 10. ** math.floor(math.log10(limit))
    length = next((k * base for k in (5, 2, 1) if k * base <= limit), None)
    if not length:
        return None
    unit, value = ("mm", length * 1000) if length < 1 else ("m", length)
    return length * scale, f"{value:.5g} {unit}"


class Objects:
    def __init__(self, parent, report):
        self.rows = report.objects
        self.paths = tuple(symbol_paths(self.rows))
        self.search = tuple(" ".join((KINDS[r.kind][0],r.kind,r.name,r.uuid,r.layer,r.class_name,
                                      code,*r.issues,*video_lines(r),*symbol_lines(r))).casefold()
                            for code,r in zip(self.paths,self.rows))
        self.window = win = tk.Toplevel(parent)
        win.title("MVR   /   Objets de scène")
        win.minsize(585,390)
        win.geometry(f"{min(940,win.winfo_screenwidth()-48)}x{min(605,win.winfo_screenheight()-94)}")
        inner = ttk.Frame(win,padding=10)
        inner.pack(fill="both",expand=True)
        ttk.Label(inner,text=inventory(report),wraplength=550).pack(anchor="w")
        if report.object_total > len(self.rows):
            ttk.Label(inner,text="Limite atteinte. Seuls les 1 024 premiers objets figurent dans le bilan.").pack(anchor="w")
        controls = ttk.Frame(inner)
        controls.pack(fill="x",pady=5)
        self.find = tk.StringVar(win)
        ttk.Label(controls,text="Filtrer").pack(side="left")
        ttk.Entry(controls,textvariable=self.find,width=14).pack(side="left",padx=6,fill="x",expand=True)
        self.issues = tk.BooleanVar(win)
        ttk.Checkbutton(controls,text="À vérifier",variable=self.issues,command=self.refresh).pack(side="left")
        self.summary = ttk.Label(controls)
        self.summary.pack(side="right")
        middle = ttk.Frame(inner)
        middle.pack(fill="both",expand=True)
        box = ttk.Frame(middle)
        box.pack(side="left",fill="both",expand=True)
        self.view = ttk.Treeview(box,columns=("type","name","status"),show="headings",height=5,selectmode="browse")
        for col,label,width in zip(self.view["columns"],("Type","Objet","Pose"),(92,126,82)):
            self.view.column(col,width=width,minwidth=52)
            self.view.heading(col,text=label)
        bar = ttk.Scrollbar(box,command=self.view.yview)
        self.view.configure(yscrollcommand=bar.set)
        bar.pack(side="right",fill="y")
        self.view.pack(fill="both",expand=True)
        self.view.bind("<<TreeviewSelect>>",self.select)
        self.canvas = tk.Canvas(middle,bg=BG,width=213,height=115,highlightthickness=0)
        self.canvas.pack(side="left",fill="both",expand=True,padx=(6,0))
        self.canvas.bind("<Configure>",self.draw)
        self.canvas.bind("<Button-1>",self.pick)
        box = ttk.Frame(inner)
        box.pack(fill="x",pady=(6,0))
        self.bar = ttk.Scrollbar(box,command=lambda *args: self.text.yview(*args))
        self.bar.pack(side="right",fill="y")
        self.text = None
        self.detail = None
        footer = ttk.Frame(inner)
        footer.pack(fill="x",pady=(5,0))
        self.plane = tk.StringVar(win, "XY")
        self.turn = 0
        for mode in ("XY", "XZ", "3D"):
            ttk.Radiobutton(footer,text=mode,value=mode,variable=self.plane,
                            command=self.draw).pack(side="left", padx=3)
        self.rotate = ttk.Button(footer,text="Tourner 90°",command=self.orbit)
        self.rotate.pack(side="left", padx=5)
        ttk.Label(footer,text="Origines seules").pack(side="left")
        ttk.Button(footer,text="Fermer",command=win.destroy).pack(side="right")
        self.visible = []
        self.points = {}
        self.index = None
        watch_write(win,self.find,self.refresh)
        self.refresh()

    def refresh(self,*_):
        term = self.find.get().strip().casefold()
        self.view.delete(*self.view.get_children())
        self.visible = []
        for i,r in enumerate(self.rows):
            title = KINDS[r.kind][0]
            if self.issues.get() and not r.issues:
                continue
            if term not in self.search[i]:
                continue
            status = "Absente" if r.position_m is None else "Alerte" if r.issues else "Calculée"
            name = r.name or f"Objet {i+1}"
            if r.symbol:
                name = f"{self.paths[i]} · {name}"
            self.view.insert("","end",iid=str(i),values=(title,name,status))
            self.visible.append(i)
        if self.visible:
            self.view.selection_set(str(self.visible[0]))
        self.summary.configure(text=f"{len(self.visible)} lignes  ·  {sum(bool(self.rows[i].issues) for i in self.visible)} alertes")
        self.select()

    def select(self,event=None):
        chosen = self.view.selection()
        self.index = int(chosen[0]) if chosen else None
        lines = ["Aucun objet pour ce filtre."]
        if self.index is not None:
            r = self.rows[self.index]
            title = f"Symbole {self.paths[self.index]}" if r.symbol else r.kind
            lines = [f"{title}   ·   {r.name or 'Sans nom'}   ·   Calque {r.layer or 'sans nom'}",
                     coordinates(r), f"UUID   {r.uuid or 'indisponible'}   ·   Classe {r.class_name or '—'}",
                     "Parent de Fixture. Seul le repère peut accompagner le patch."
                     if r.placement_parent else "Objet hors patch. Il ne sera pas réexporté.",
                     *r.issues,*video_lines(r),*symbol_lines(r)]
        detail = "\n".join(lines)
        if self.detail != detail:
            self.detail = detail
            # On macOS Tk 8.6.15, rewriting an unmapped Text can leave
            # the update loop spinning. Keep mapped widgets and scrollbars.
            if self.text is None or not self.text.winfo_ismapped():
                if self.text is not None:
                    self.text.destroy()
                self.text = tk.Text(self.bar.master,height=6,width=48,wrap="char",font=("Helvetica",12),
                                    yscrollcommand=self.bar.set)
                self.text.pack(fill="x",expand=True)
            else:
                self.text.configure(state="normal")
                self.text.delete("1.0","end")
            self.text.insert("1.0",detail)
            self.text.configure(state="disabled")
        self.draw()

    def orbit(self):
        self.turn = (self.turn+1) % 4
        self.draw()

    def draw(self,event=None):
        plane = self.plane.get()
        self.rotate.configure(state="normal" if plane == "3D" else "disabled")
        c = self.canvas
        w,h = c.winfo_width(),c.winfo_height()
        c.delete("all")
        self.points = {}
        if w < 100 or h < 96:
            return
        if plane == "3D":
            c.create_text(8,12,anchor="w", text="3D" if w < 190 else "3D · isométrique",fill=INK)
            if w >= 164 and h >= 140:
                _compass(c, w, self.turn)
        else:
            axes = "Y ↑     X →" if plane == "XY" else "Z ↑     X →"
            c.create_text(8,12,anchor="w",text=axes if w < 420 else f"{axes}     ·     Plan {plane}",fill=INK)
        # Keep a second legend row for video and symbols at small widths.
        kinds = {self.rows[i].kind for i in self.visible}
        legend = [KINDS[k] for k in KINDS if k in kinds]
        lines = 2 if len(legend) > 3 and w < 470 else 1
        if w >= 205:
            for line in range(lines):
                labels = legend if lines == 1 else legend[line*3:line*3+3]
                for j,(name,color) in enumerate(labels):
                    c.create_text((j+.5)*w/len(labels),h-12-17*(lines-line-1),text=name,fill=color)
        else:
            lines = 0
        bottom = 17 * lines
        top = 49 if plane == "3D" and w >= 164 and h >= 140 else 17
        center_y = (h+top-bottom)/2
        placed = {i:project(self.rows[i].position_m, plane, self.turn) for i in self.visible
                  if self.rows[i].position_m is not None}
        if not placed:
            c.create_text(w/2,h/2,text="Aucune pose à tracer",fill=DIM)
            return
        marks = []
        if self.index in placed:
            row = self.rows[self.index]
            marks = [(m.kind[0]+str(m.index), project(m.pose[3], plane, self.turn))
                     for m in row.video_marks if m.pose]
            if row.symbol:
                marks.append(("P", project(row.symbol.parent_m[3], plane, self.turn)))
                marks.extend((f"G{m.index}", project(m.matrix_m[3], plane, self.turn))
                             for m in row.symbol.models[:32])
        xs,ys,_ = zip(*placed.values(), *(position for _, position in marks))
        x0,y0 = (max(xs)+min(xs))/2,(max(ys)+min(ys))/2
        scale = min((w-32)/max(.01,max(xs)-min(xs)),(h-36-top-bottom)/max(.01,max(ys)-min(ys)))
        key = None if plane == "3D" else scale_key(scale, w)
        if key:
            distance, label = key
            x = w - distance - 12
            c.create_line(x, 9, x, 15, x + distance, 15, x + distance, 9, fill=DIM)
            c.create_text(x - 6, 12, anchor="e", text=label, fill=INK)

        def screen(x,y):
            return w/2+(x-x0)*scale,center_y-(y-y0)*scale

        if self.index in placed and self.rows[self.index].symbol:
            base = screen(*placed[self.index][:2])
            for label,(x,y,_) in marks:
                dest = screen(x,y)
                if math.dist(base,dest) > 9:
                    c.create_line(*base,*dest,fill=LIVE if label == "P" else DIM,
                                  dash=(4,4),tags="parentage")
        order = sorted(placed, key=lambda i:placed[i][2]) if plane == "3D" else placed
        for i in order:
            x,y,_ = placed[i]
            u,v = screen(x,y)
            self.points[i] = u,v
            kind = self.rows[i].kind
            color = KINDS[kind][1]
            if kind == "Symbol":
                c.create_polygon(u,v-6,u+6,v+5,u-6,v+5,fill=color,tags="symbol")
            elif kind == "VideoScreen":
                c.create_rectangle(u-6,v-3,u+6,v+3,outline=color,width=2)
            elif kind == "Projector":
                c.create_polygon(u,v-6,u+6,v,u,v+6,u-6,v,fill=color)
            else:
                draw = c.create_rectangle if kind=="Truss" else c.create_oval
                draw(u-4,v-4,u+4,v+4,outline="",fill=color)
        labels = {}
        for label, (x,y,_) in marks:
            labels.setdefault((x,y), []).append(label)
        for (x,y), names in labels.items():
            label = names[0] if len(names) == 1 else f"{names[0]} +{len(names)-1}"
            u,v = screen(x,y)
            color = GOLD if label.startswith("G") else LIVE
            c.create_line(u-4,v,u+4,v,fill=color,tags="reference")
            c.create_line(u,v-4,u,v+4,fill=color,tags="reference")
            side = 1 if u < w/2 else -1
            text = c.create_text(u+9*side,v,anchor="w" if side == 1 else "e",
                                 text=label,fill=color,tags="reference")
            if self.rows[self.index].symbol:
                # Keep the origin when no label fits. All XYZ values remain in the detail.
                for dx,dy,anchor in ((9*side,0,"w" if side == 1 else "e"),
                                     (-9*side,0,"e" if side == 1 else "w"),
                                     (0,-8,"s"), (0,8,"n")):
                    c.coords(text,u+dx,v+dy)
                    c.itemconfigure(text,anchor=anchor)
                    a,b,r,t = c.bbox(text)
                    if (1 <= a and 1 <= b and r < w and t < h and not any(
                            item != text and c.type(item) == "text"
                            for item in c.find_overlapping(a,b,r,t))):
                        break
                else:
                    c.delete(text)
        if self.index in self.points:
            u,v = self.points[self.index]
            c.create_oval(u-8,v-8,u+8,v+8,outline=INK,width=2)

    def pick(self,event):
        hits = [i for i,(x,y) in self.points.items() if (x-event.x)**2+(y-event.y)**2 <= 81]
        if hits:
            # Plusieurs origines peuvent partager XY à des hauteurs différentes.
            i = hits[(hits.index(self.index)+1)%len(hits)] if self.index in hits else hits[0]
            self.view.selection_set(str(i))
            self.view.see(str(i))
            self.select()
