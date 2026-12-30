"""Inspection locale des arbres OSCQuery. Aucun accès réseau."""
import json
import math
import tkinter as tk
from tkinter import ttk, filedialog

LIMIT = 1024 * 1024
EXPECTED = {
    "/cues/selected/cues/start_by_number": ("i", 1, 65536, "CUE"),
    "/surfaces/selected/opacity": ("f", 0, 1, "OPACITY"),
}


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Clé en double")
    return data


def inspect_tree(raw):
    if len(raw) > LIMIT:
        raise ValueError("Arbre supérieur à 1 Mio")
    root = json.loads(raw, object_pairs_hook=unique)
    found = {}
    todo = [("/", root, 0)]
    count = 0
    while todo:
        path, node, depth = todo.pop()
        count += 1
        if count > 4096 or depth > 32:
            raise ValueError("Arbre trop profond ou trop grand")
        if not isinstance(node, dict) or node.get("FULL_PATH") != path:
            raise ValueError("Chemin incohérent")
        children = node.get("CONTENTS", {})
        if not isinstance(children, dict):
            raise ValueError("Contenu incorrect")
        for name, item in children.items():
            if not name or "/" in name or not name.isprintable() or name in (".",".."):
                raise ValueError("Nom de chemin incorrect")
            todo.append((path.rstrip("/")+"/"+name, item, depth+1))
        if "TYPE" not in node:
            continue
        kind, access = node["TYPE"], node.get("ACCESS", 0)
        if not isinstance(kind, str) or not kind.isprintable() or len(kind)>64:
            raise ValueError("Type incorrect")
        if type(access) is not int or access not in range(4):
            raise ValueError("Droits incorrects")
        reason = "Hors profil"
        if path in EXPECTED:
            target, low, high, _ = EXPECTED[path]
            ranges = node.get("RANGE")
            if kind != target:
                reason = "Type incompatible"
            elif not access & 2:
                reason = "Écriture indisponible"
            elif not isinstance(ranges,list) or len(ranges)!=1 or not isinstance(ranges[0],dict):
                reason = "Plage inconnue"
            else:
                bounds = ranges[0]
                a,b = bounds.get("MIN"),bounds.get("MAX")
                valid = all(type(v) in (int,float) and math.isfinite(v) for v in (a,b))
                reason = "Compatible" if valid and a<=low and b>=high and "VALS" not in bounds else "Plage incompatible"
        found[path] = (kind, ("—","Lecture","Écriture","Les deux")[access], reason)
    for path in EXPECTED:
        found.setdefault(path, ("—","—","Absent"))
    return found


class Explorer:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root)
        self.win.title("GrandFA  /  OSCQuery")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        bar = ttk.Frame(self.win, padding=8)
        bar.pack(fill="x")
        for text, fn in (("Interroger le simulateur",self.refresh),("Inspecter un JSON…",self.open_file)):
            ttk.Button(bar,text=text,command=fn).pack(side="left")
        profiles = ttk.Menubutton(bar,text="Profil simulé")
        profiles.pack(side="right")
        menu = tk.Menu(profiles,tearoff=False)
        profiles.configure(menu=menu)
        for key,label in (("DEFAULT","Standard"),("MISSING","Cue absente"),("RENAMED","Opacité renommée"),("TYPE","Type incorrect"),("READONLY","Lecture seule"),("RANGE","Plage réduite"),("EMPTY","Vide")):
            menu.add_command(label=label,command=lambda k=key:self.desk.dispatch(f"MM PROFILE {k}"))
        self.status = ttk.Label(self.win,padding=8)
        self.status.pack(fill="x")
        self.view = ttk.Treeview(self.win, columns=("path","type","access","state"), show="headings")
        for col,title,width in zip(self.view["columns"],("Chemin","Type","Accès","Contrôle"),(355,55,105,180)):
            self.view.heading(col,text=title)
            self.view.column(col,width=width)
        scroll = ttk.Scrollbar(self.win,command=self.view.yview)
        self.view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y")
        self.view.pack(fill="both",expand=True)
        self.pending = False
        self.refresh()

    def clear(self, text):
        self.view.delete(*self.view.get_children())
        self.status.configure(text=text)

    def refresh(self):
        if not self.pending:
            self.pending = True
            self.clear("Requête locale en cours")
            self.desk.dispatch("MM QUERY")
            self.timer = self.win.after(2500,self.expire)

    def expire(self):
        self.pending = False
        self.clear("Aucune réponse. Relancer la requête.")

    def receive(self, msg):
        if msg.startswith("OK MM PROFILE "):
            self.refresh()
        if self.pending and (msg.startswith("OK MM QUERY {") or msg.startswith("ERR OSCQuery")):
            self.win.after_cancel(self.timer)
            self.pending = False
            if msg.startswith("ERR"):
                self.clear("Simulateur indisponible")
            else:
                self.display(msg.split(" ",3)[3], "Simulateur local")

    def open_file(self):
        path = filedialog.askopenfilename(parent=self.win,filetypes=[("OSCQuery","*.json")])
        if not path:
            return
        if self.pending:
            self.win.after_cancel(self.timer)
            self.pending = False
        try:
            with open(path,"rb") as f:
                self.display(f.read(LIMIT+1),"Fichier local en lecture seule")
        except OSError:
            self.clear("Impossible de lire le fichier")

    def display(self, data, source):
        try:
            rows = inspect_tree(data)
        except (ValueError, RecursionError, OverflowError):
            self.clear("Arbre refusé. Vérifier les chemins, les types et la taille du fichier.")
            return
        n = sum(v[2]=="Compatible" for v in rows.values())
        self.clear(f"{source}   /   {n} sur 2 compatibles    ·    Aucun envoi de commande")
        for path in sorted(rows):
            self.view.insert("", "end", values=(path,*rows[path]))

    def close(self):
        if self.pending:
            self.win.after_cancel(self.timer)
        self.desk.explorer = None
        self.win.destroy()
