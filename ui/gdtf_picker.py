"""Pupitre des plages physiques GDTF et affectation au programmeur."""
from bisect import bisect_left
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from .gdtf_cells import DmxBreak
    from .gdtf_links import Inspector
    from .gdtf_linked import LinkedEditor, family
    from .gdtf_compat import controller
    from .gdtf_program import (OPTICS, optical_channels, optical_code, Session, proposed_plan, value_choice, select_choice, pair_master, pair_choice,
                               attach_choice, drop_choice, ids_text, level_page)
    from .gridview import ATTRIBUTES, BG, PANEL, FIELD, INK, DIM, ERROR, GOLD, LIVE, desktop_metrics, number, watch_write
    from .midi_ports import enable
    from .patchbay import table
    from .tempo import row, label, button
else:
    from gdtf_cells import DmxBreak
    from gdtf_links import Inspector
    from gdtf_linked import LinkedEditor, family
    from gdtf_compat import controller
    from gdtf_program import (OPTICS, optical_channels, optical_code, Session, proposed_plan, value_choice, select_choice, pair_master, pair_choice,
                              attach_choice, drop_choice, ids_text, level_page)
    from gridview import ATTRIBUTES, BG, PANEL, FIELD, INK, DIM, ERROR, GOLD, LIVE, desktop_metrics, number, watch_write
    from midi_ports import enable
    from patchbay import table
    from tempo import row, label, button

PAGE = 96
COLORS = {"ok":LIVE, "error":ERROR, "warning":GOLD, "normal":DIM}


def listbox(parent, columns):
    frame = tk.Frame(parent,bg=PANEL)
    frame.pack(fill="both",expand=True,pady=3)
    return table(frame,columns,height=2,style="Gdtf.Treeview",selectmode="browse")


def field(line,var,width=7):
    entry = ttk.Entry(line,textvariable=var,width=width,font=("Helvetica",-15))
    entry.pack(side="left",padx=3,ipady=4)
    return entry


def page_text(offset,size):
    return f"{min(size,offset+1)}–{min(size,offset+PAGE)} / {size}" if size else "Aucune ligne"


def interval_name(item):
    if item.slot_name:
        return f"{item.slot} · {item.slot_name}"
    return item.label or item.function


class OpticalPanel:
    """Local wheel browser inside the ranges panel. No output or confirmation."""
    SIZE = 9

    def __init__(self, owner, host, channels):
        self.owner, self.fixture, self.grid = owner, owner.fixture, owner.session.grid
        self.channels = tuple(channels.values())
        self.channel = channels.get(owner.attr.get(), self.channels[0])
        self.frame = box = tk.Frame(host, bg=PANEL, padx=6, pady=6)
        box.place(relwidth=1, relheight=1)
        top = row(box)
        label(top, "Optiques", INK, 16)
        self.selector = ttk.Combobox(top, state="readonly", width=16, font=("Helvetica",-14),
                                    values=tuple(OPTICS[attr] for attr in channels))
        self.selector.pack(side="left", padx=5)
        self.selector.current(self.channels.index(self.channel))
        self.selector.bind("<<ComboboxSelected>>", self.switch)
        button(top, "Retour", owner.close_optics, "right")
        line = row(box)
        self.previous = button(line, "‹", lambda: self.page(self.start-self.SIZE))
        self.info = label(line, width=1, size=13)
        self.next = button(line, "›", lambda: self.page(self.start+self.SIZE), "right")
        self.hint = label(row(box, "bottom"), width=1, height=2, size=13, wraplength=455, color=GOLD)
        self.body = tk.Frame(box, bg=BG)
        self.body.pack(expand=True, fill="both", pady=(4,0))
        for i in range(3):
            self.body.columnconfigure(i, weight=1, uniform="wheel")
            self.body.rowconfigure(i, weight=1, uniform="wheelrow")
        self.page(owner.index if self.channel is owner.channel and owner.index is not None else 0)

    def switch(self, event):
        index = self.selector.current()
        if 0 <= index < len(self.channels):
            self.channel = self.channels[index]
            self.page(0)

    def page(self, index):
        ch = self.channel
        ranges = ch.report.ranges
        if index < 0 or index >= len(ranges):
            return
        self.start = index // self.SIZE * self.SIZE
        end = min(self.start+self.SIZE, len(ranges))
        self.info.configure(text=f"ID {self.owner.ident}  ·  {ch.bits} bits  ·  {self.start+1}–{end} / {len(ranges)}")
        self.hint.configure(text="Choisis une plage pour la revoir avant de préparer la valeur.")
        enable(self.previous, self.start > 0)
        enable(self.next, end < len(ranges))
        for child in self.body.winfo_children():
            child.destroy()
        for i in range(self.start, end):
            part = ranges[i]
            title = interval_name(part)
            detail = " · ".join(dict.fromkeys(x for x in
                (part.wheel, part.function, part.label, title) if x))
            name = title if len(title)<=17 else title[:16]+"…"
            bounds = str(part.first) if part.first == part.last else f"{part.first}–{part.last}"
            cell = tk.Frame(self.body, bg=GOLD if ch is self.owner.channel and i==self.owner.index else "#474752")
            cell.grid(row=(i-self.start)//3, column=(i-self.start)%3, sticky="nsew", padx=2, pady=2)
            tile = ttk.Button(cell, text=f"{name}\nDMX {bounds}", width=1, style="Tempo.TButton",
                              command=lambda n=i, c=ch: self.pick(c,n))
            tile.pack(expand=True, fill="both", pady=(3,0))
            if ch is self.owner.channel and i==self.owner.index:
                tile.state(["selected"])
            for event in ("<Enter>", "<FocusIn>"):
                tile.bind(event, lambda _, t=detail: self.hint.configure(text=t[:150]))

    def pick(self, channel, index):
        v = self.owner
        if v.closed or v.optics is not self:
            return
        if (v.review or v.importing or not v.session.ready or self.fixture is not v.fixture
                or self.grid is not v.session.grid or not v.session.connected() or channel is not self.channel
                or v.ids.selection() != (str(v.ident),)
                or not self.start <= index < self.start+self.SIZE):
            v.close_optics()
            v.say("La sélection a changé. Relire le patch.", "warning")
            return
        try:
            code = optical_code(self.fixture,channel,index)
        except ValueError as exc:
            v.close_optics()
            v.say(str(exc), "error")
            return
        v.close_optics()
        v.attr.set(channel.target)
        v.choose(index=index, code=code)
        v.say(f"{OPTICS[channel.target]} · DMX {code} · Choix local. Vérifie la sélection et la plage.")


class Picker:
    def __init__(self,desk):
        self.desk = desk
        self.session = Session(desk,self.show,self.say)
        self.closed = self.importing = False
        self.review = self.tap = self.fixture = self.channel = self.timer = None
        self.optics = None
        self.observed = self.ident = self.index = None
        self.keys = ()
        self.page = self.start = 0
        self.reading = False
        self.available = False
        self.linked = self.comparison = self.links = None
        self.linked_group = ()
        self.last_attr = ""
        self.last_value = None
        desktop_metrics(desk.root)
        self.win = w = tk.Toplevel(desk.root,bg=BG,padx=11,pady=6)
        w.title("GrandFA   /   Plages GDTF")
        w.geometry(f"{max(974,min(1180,w.winfo_screenwidth()-42))}x"
                   f"{max(625,min(745,w.winfo_screenheight()-90))}")
        w.minsize(970,620)
        w.protocol("WM_DELETE_WINDOW",self.close)
        w.bind("<Escape>",self.cancel)
        w.bind("<Unmap>",self.hide,add="+")
        w.bind("<Deactivate>",self.hide,add="+")
        w.bind("<Destroy>",self.destroyed,add="+")
        self.code,self.search,self.attr = (tk.StringVar(w) for _ in range(3))
        self.pair = self.lookup_master = self.pair_source = self.contact = None
        self.master_code = tk.StringVar(w)
        self.draw_ui()
        watch_write(w,self.master_code,self.changed)
        watch_write(w,self.code,self.changed)
        self.timer = w.after(80,self.tick)

    def draw_ui(self):
        w = self.win
        style = ttk.Style(w)
        style.configure("Tempo.TButton",font=("Helvetica",-14),padding=(3,3))
        style.configure("Gdtf.Treeview",rowheight=32,font=("Helvetica",-14))
        style.configure("Gdtf.Treeview.Heading",font=("Helvetica",-13,"bold"))
        head = row(w)
        label(head,"Plages GDTF",INK,21)
        self.mode = label(head,size=16,width=1)
        self.reload = button(head,"Relire le patch",self.refresh,"right")
        self.links_button = button(head,"Liens GDTF…",self.open_links,"right")
        self.file = button(head,"Ouvrir un fichier…",self.desk.import_patch,"right")
        selection = row(w)
        self.compare = button(selection, "Comparer des niveaux…", self.compare_levels, "right")
        self.selected = label(selection,width=1)
        foot = row(w,"bottom")
        self.ok = button(foot,"Confirmer",self.confirm,"right")
        self.ok.bind("<ButtonPress-1>", self.press_confirm)
        self.ok.bind("<ButtonRelease-1>", self.release_confirm)
        for seq in ("<Key-space>", "<Return>", "<<Invoke>>"):
            self.ok.bind(seq, self.activate_confirm)
        self.back = button(foot,"Annuler",self.cancel,"right")
        self.message = label(foot,width=1,height=3,wraplength=688)
        body = tk.Frame(w,bg=BG)
        body.pack(fill="both",expand=True,pady=4)
        body.columnconfigure(0,weight=2,uniform="panel")
        body.columnconfigure(1,weight=3,uniform="panel")
        body.rowconfigure(0,weight=1)
        left,right = [tk.Frame(body,bg=PANEL,padx=9,pady=6) for _ in range(2)]
        left.grid(row=0,column=0,sticky="nsew",padx=(0,4))
        right.grid(row=0,column=1,sticky="nsew",padx=(4,0))
        self.right = right
        tabs = row(left)
        self.library = button(tabs,"Catalogue",lambda:self.switch(False))
        self.candidate = button(tabs,"Proposition",lambda:self.switch(True))
        self.discard = button(tabs,"Écarter",self.exclude,"right")
        self.origin = label(row(left),size=13,width=1,height=2,wraplength=340)
        line = row(left)
        label(line,"ID")
        self.locator = field(line,self.search,6)
        self.locator.bind("<Return>",self.find)
        self.jump = button(line,"Voir",self.find)
        self.up = button(line,"‹",lambda:self.flip(-1),"right")
        self.down = button(line,"›",lambda:self.flip(1),"right")
        self.count = label(row(left),width=1,size=13)
        self.ids = listbox(left,(("id","ID",57),("patch","U · adr.",84),
                                  ("mode","Mode / bloc",108),("state","Fiche",76)))
        self.ids.tag_configure("invalid",foreground="#ffacac",background="#4e272c")
        self.ids.bind("<<TreeviewSelect>>",self.pick)
        self.detail = label(row(left),width=1,height=3,wraplength=338,size=13)
        ops = row(left)
        self.select = button(ops,"Sélection…",lambda:self.prepare("SELECT"))
        self.unlink = button(ops,"Retirer…",lambda:self.prepare("DROP"),"right")
        self.link = button(ops,"Lier…",lambda:self.prepare("LINK"),"right")
        line = row(right)
        label(line,"Attribut",INK,16)
        self.combo = ttk.Combobox(line,values=(),textvariable=self.attr,width=11,
                                  state="readonly",font=("Helvetica",-14))
        self.combo.pack(side="left",padx=(2,8),ipady=3)
        self.combo.bind("<<ComboboxSelected>>",self.choose)
        self.linked_button = button(line, "Canaux liés…", self.open_linked, "right")
        self.linked_button.pack_configure(ipady=1)
        self.address = label(line,width=1,size=13)
        line = row(right)
        self.optics_button = button(line, "Optiques…", self.open_optics)
        self.range_count = label(line,width=1,size=13)
        self.following = button(line,"›",lambda:self.turn(1),"right")
        self.previous = button(line,"‹",lambda:self.turn(-1),"right")
        self.ranges = listbox(right,(("dmx","Code DMX",107),("function","Fonction",136),
                                      ("title","Plage",126),("slot","Roue · position",151)))
        self.ranges.bind("<<TreeviewSelect>>",self.locate)
        self.description = label(row(right),width=1,height=2,size=13,wraplength=502)
        line = row(right)
        label(line,"DMX",INK,15)
        self.entry = field(line,self.code,6)
        self.entry.bind("<Return>",self.search_code)
        self.find_code = button(line,"Localiser",self.search_code)
        self.presets = [button(line,name,lambda n=n:self.shift(n))
                        for n,name in enumerate(("Début","Milieu","Fin"))]
        self.scale = tk.Canvas(right,width=360,height=34,bg=FIELD,highlightthickness=0)
        self.scale.pack(fill="x",pady=4)
        self.scale.bind("<Configure>",self.draw)
        self.preview = label(row(right),width=1,color=GOLD)
        self.actual = label(row(right),width=1,color=LIVE)
        line = row(right)
        self.set_value = button(line,"Préparer la valeur…",
                                lambda:self.prepare("PAIR" if self.pair else "SET"),"right")
        self.master_label = label(line,"Saisie absolue sur la sélection",DIM,13,width=1)
        self.master_entry = field(line,self.master_code,7)
        self.master_entry.bind("<Return>",self.search_code)
        self.master_entry.pack_forget()

    def open_optics(self):
        if (self.closed or self.review or self.importing or self.optics or not self.session.ready
                or self.ids.selection() != (str(self.ident),)):
            return
        channels = optical_channels(self.fixture)
        if channels:
            self.optics = OpticalPanel(self, self.right, channels)

    def close_optics(self):
        if self.optics is not None:
            old, self.optics = self.optics, None
            old.frame.destroy()

    def open_links(self):
        if self.closed or self.review or (self.linked and self.linked.review):
            return
        if self.links:
            self.links.win.lift()
        else:
            self.links = Inspector(self.win, self)
            self.links.win.bind("<Destroy>", self.links_closed, add="+")

    def links_closed(self, event):
        if self.links and event.widget is self.links.win:
            self.links = None

    def open_linked(self):
        s = self.session
        if (self.closed or not self.linked_group or self.review or self.importing
                or not s.ready or not s.connected() or not self.channel or not self.fixture
                or self.channel.target != self.attr.get() or self.ids.selection() != (str(self.ident),)):
            return
        if self.linked:
            self.linked.win.lift()
        else:
            self.linked = LinkedEditor(self)

    def close_linked(self):
        if self.linked:
            self.linked.win.destroy()

    def compare_levels(self):
        s = self.session
        if self.review or self.importing or not s.ready or not s.connected() or not s.grid.points:
            return
        if self.comparison:
            self.comparison.win.lift()
        else:
            self.comparison = LevelCompare(self)

    def say(self,text,color="normal"):
        if not self.closed:
            self.message.configure(text=text,fg=COLORS[color])

    def offer(self,plan=None,pending=None):
        if self.closed:
            return False
        if plan is not None:
            if self.review or self.session.pending or self.session.task:
                self.say("Attendre la réponse ou annuler la proposition en cours avant de lier le fichier.","warning")
                return False
            self.importing = True
            self.page = 0
            self.session.next_id = next(iter(plan.index))
        elif self.session.ready or self.session.pending or self.session.task:
            return True
        return self.session.start(plan,pending)

    def refresh(self):
        self.cancel()
        self.session.start()

    def switch(self,new):
        if self.session.ready and (not new or self.session.plan):
            self.cancel()
            self.importing = new
            self.page = 0
            self.session.next_id = None
            self.show()

    def exclude(self):
        self.session.plan = None
        self.switch(False)

    def hide(self,event):
        if event.widget is self.win:
            self.cancel()
            if getattr(event, "type", None) == tk.EventType.Unmap:
                self.close_linked()
                if self.comparison:
                    self.comparison.win.destroy()

    def controls(self):
        s = self.session
        if self.closed:
            return
        ready = s.ready and not self.review
        edit = ready and not self.importing
        channel = bool(ready and self.channel)
        count = len(self.channel.report.ranges) if self.channel else 0
        for item,ok in (
                (self.links_button,not self.review),
                (self.file,not s.task and not s.pending and not self.review),
                (self.reload,not s.task and not s.pending and not self.review),
                (self.discard,ready and s.plan),(self.library,ready and self.importing),
                (self.candidate,ready and s.plan and not self.importing),
                (self.link,ready and self.importing and self.available),
                (self.compare,edit and s.grid.points),
                (self.optics_button,edit and optical_channels(self.fixture)),
                (self.linked_button,edit and self.linked_group),
                (self.unlink,edit and self.ident),(self.select,edit and self.fixture),
                (self.set_value,edit and self.channel and self.ident in s.grid.points
                 and (self.pair_ready() if self.pair else not self.fixture.read_only(self.channel.target))),
                (self.jump,ready and self.keys),(self.up,ready and self.page>=PAGE),
                (self.down,ready and self.page+PAGE<len(self.keys)),
                (self.previous,channel and self.start>=PAGE),
                (self.following,channel and self.start+PAGE<count),
                (self.back,self.review),(self.ok,self.review)):
            enable(item,bool(ok))
        for item in (self.find_code,*self.presets):
            enable(item,channel)
        self.entry.configure(state="normal" if channel else "disabled")
        self.master_entry.configure(state="normal" if channel and (self.pair or self.lookup_master) else "disabled")
        self.combo.configure(state="readonly" if self.fixture and ready else "disabled")

    def show(self):
        if self.closed:
            return
        s = self.session
        self.review = self.contact = None
        self.available = False
        self.keys = ()
        self.wipe()
        self.ids.delete(*self.ids.get_children())
        if not s.ready:
            self.mode.configure(text="  ·  À relire",fg=GOLD)
            self.selected.configure(text="La sélection du programmeur reste indépendante de la ligne consultée.")
            self.origin.configure(text="Contrôle du patch complet requis.",fg=DIM)
            self.count.configure(text="")
            self.controls()
            return
        if not s.plan:
            self.importing = False
        grid = s.grid
        self.mode.configure(text="  ·  "+("Aveugle" if grid.blind else "Direct")+f"   /   révision {grid.revision}",
                            fg=GOLD if grid.blind else LIVE)
        self.selected.configure(text="Sélection   "+(ids_text(tuple(grid.points)) or "Aucun ID"))
        if self.importing:
            self.entries = s.plan.index
            try:
                proposed_plan(s.store,s.scene,s.plan)
            except ValueError as exc:
                self.origin.configure(text=str(exc),fg=ERROR)
                self.say("Comparer les adresses. Si un ID est déjà lié, contrôler sa fiche dans Catalogue.","warning")
            else:
                self.available = True
                self.origin.configure(text="Fichier proposé · comparer les ID et les modes avant de les associer.",fg=GOLD)
                self.say("Une association enregistre les plages localement. Elle ne modifie aucun niveau.")
        else:
            self.entries = s.store.catalog.index
            self.origin.configure(text=(f"{len(s.store.catalog.entries)} fiches · {len(s.invalid)} à vérifier\n"
                                        "Lecture seule jusqu’à confirmation."),fg=ERROR if s.invalid else DIM)
            self.say("Après un changement de fichier, retirer et refaire l’association, même à adresses identiques."
                     if self.entries else "Ouvrir un GDTF ou un MVR puis utiliser Associer au patch existant ou préparer les plages lors de l’ajout.")
        self.keys = tuple(sorted(self.entries))
        key = s.next_id
        if key not in self.entries:
            key = next((i for i in grid.points if i in self.entries),self.keys[0] if self.keys else None)
        s.next_id = None
        self.page = self.keys.index(key)//PAGE*PAGE if key else 0
        self.list_ids(key)

    def list_ids(self,key):
        self.ids.delete(*self.ids.get_children())
        for i in self.keys[self.page:self.page+PAGE]:
            entry = self.entries[i]
            block = entry.mode.blocks[i-entry.anchor]
            universe, address = entry.location(block)
            invalid = not self.importing and entry.anchor in self.session.invalid
            state = "Écart" if invalid else "Proposé" if self.importing else "Lié"
            # DMX order can differ from the order of the subfixtures.
            label = (block.name or "Commun") if entry.mode.matrix else entry.mode.name
            self.ids.insert("","end",iid=str(i),values=(i,f"{universe} · {address}",
                            label,state),tags=("invalid",) if invalid else ())
        self.count.configure(text=page_text(self.page,len(self.keys)))
        if key:
            self.ids.selection_set(str(key))
            self.ids.see(str(key))
        self.pick()

    def flip(self,delta):
        start = self.page+PAGE*delta
        if self.session.ready and 0<=start<len(self.keys):
            self.page = start
            self.list_ids(self.keys[start])

    def find(self,event=None):
        if not self.session.ready:
            return
        try:
            ident = number(self.search.get().strip(),"ID",1)
            if ident not in self.entries:
                raise ValueError("ID absent de cette liste.")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc),"warning")
            return
        self.page = bisect_left(self.keys,ident)//PAGE*PAGE
        self.list_ids(ident)

    def wipe(self):
        self.close_optics()
        self.close_linked()
        self.linked_group = ()
        if self.comparison:
            self.comparison.win.destroy()
        if self.channel:
            self.last_attr = self.channel.target
            try:
                code = self.input_code()
            except ValueError:
                code = None
            self.last_value = (self.ident,self.fixture.fingerprint,self.last_attr,code,self.index)
        self.ident = self.fixture = self.channel = self.index = None
        self.release()
        self.detail.configure(text="")
        self.address.configure(text="")
        self.range_count.configure(text="")
        self.description.configure(text="")
        self.ranges.delete(*self.ranges.get_children())
        self.combo.configure(values=())
        self.attr.set("")
        self.reading = True
        self.code.set("")
        self.show_master(None)
        self.reading = False
        self.preview.configure(text="")
        self.actual.configure(text="")
        self.scale.delete("all")

    def pick(self,event=None):
        s = self.session
        selection = self.ids.selection()
        if self.closed or not s.ready or (selection and str(self.ident)==selection[0]):
            return
        self.cancel()
        self.wipe()
        attribute = self.last_attr
        if not selection:
            self.controls()
            return
        ident = int(selection[0])
        self.ident = ident
        if not self.importing and self.entries[ident].anchor in s.invalid:
            self.detail.configure(text="Fiche périmée. Vérifier le patch ou retirer l’association.",fg=ERROR)
            self.controls()
            return
        try:
            fixture = (s.plan.lookup(ident) if self.importing else
                       s.store.catalog.lookup(s.scene,ident,revision=s.grid.revision))
        except ValueError as exc:
            self.detail.configure(text=str(exc),fg=ERROR)
            self.controls()
            return
        self.fixture = fixture
        text = f"ID {ident} · {fixture.mode} · {fixture.fingerprint[:10]}"
        if fixture.cell:
            c = fixture.cell
            part = f"{c.name} · {c.index}/{c.count}" if c.index else "Commun"
            text += f"\nAppareil {c.anchor} · {part}"
        elif fixture.dmx_break:
            b = fixture.dmx_break
            mode = self.entries[ident].mode
            number = b.index if isinstance(b, DmxBreak) else b.number
            if mode.pixel_layout:
                role = f"Pixel {b.index}/{b.count}"
            elif b.is_head:
                role = "Commun"
            elif mode.repeated_heads:
                kind = "Tête" if fixture.repeated_head else "Pixel"
                role = f"{kind} · rang {b.index-int(b.headed)}"
            else:
                role = f"Pixel {b.index-1}/{b.count-1}"
            text += f"\nAppareil {b.anchor} · B{number} · {role} · {b.name}"
        self.detail.configure(text=text,fg=INK)
        values = tuple(c.target for c in fixture.channels)
        self.combo.configure(values=values)
        if not self.importing:
            try:
                self.tap = self.desk.monitor.follow((fixture.universe,))
            except RuntimeError:
                self.actual.configure(text="Capture occupée · refermer un autre moniteur.",fg=GOLD)
        if values:
            self.attr.set(attribute if attribute in values else values[0])
            self.choose()
            if (self.last_value and self.last_value[:3]==(ident,fixture.fingerprint,self.attr.get())
                    and self.last_value[3] is not None):
                # On a matrix block restore the branch but require both codes again.
                if self.channel.report.condition and self.last_value[4] is not None:
                    code = None if self.pair and fixture.pair_block else self.last_value[3]
                    self.list_ranges(self.last_value[4],code)
                else:
                    self.code.set(str(self.last_value[3]))
                    self.search_code()
        else:
            self.controls()

    def show_master(self,ch):
        self.pair = self.lookup_master = self.pair_source = None
        self.master_code.set("")
        detail = "Saisie absolue sur la sélection"
        if (ch and (self.fixture.cell or self.fixture.dmx_break) and self.fixture.read_only(ch.target)
                and (not self.fixture.pair_block or not ch.report.condition or self.linked_group)):
            if ch.report.condition:
                # The catalog has already proved that both belong to this ID.
                self.lookup_master = next(c for c in self.fixture.channels
                                          if c.report.node == ch.report.condition.channel)
                role = f"Maître {self.lookup_master.target} · DMX"
            elif (self.fixture.cell and self.fixture.cell.index
                  or isinstance(self.fixture.dmx_break, DmxBreak)
                  or self.fixture.dmx_break and not self.fixture.dmx_break.is_head):
                role = "Tête répétée" if self.fixture.repeated_head else "Pixel"
            else:
                role = "Tête commune"
            usage = "Canaux liés…" if self.linked_group else "lecture seule"
            detail = f"{role} · {usage}"
        elif ch and ch.report.condition and not self.importing:
            try:
                self.pair = pair_master(self.fixture,ch)
                s = self.session
                self.pair_source = s.process, s.scene, s.grid, s.store
                detail = f"Maître {self.pair.target} · DMX"
            except ValueError as exc:
                detail = str(exc)
                # Looking up a shared controller is safe. Only pair_master may authorize a write.
                try:
                    self.lookup_master = controller(self.fixture, ch)
                except ValueError:
                    pass
                else:
                    cascade = self.lookup_master.report.condition or any(
                        c.report.condition and c.report.condition.channel == ch.report.node
                        for c in self.fixture.channels)
                    usage = "en cascade" if cascade else "partagé"
                    detail = f"{self.lookup_master.target} {usage} · DMX · lecture seule"
        elif ch and not self.importing and self.fixture.read_only(ch.target):
            detail = "Maître · lecture seule"
        if self.pair or self.lookup_master:
            self.master_entry.pack(side="left",padx=3,ipady=4)
        else:
            self.master_entry.pack_forget()
        self.master_label.configure(text=detail)
        self.set_value.configure(text="Préparer la paire…" if self.pair else "Préparer la valeur…")

    def input_master(self):
        master = self.pair or self.lookup_master
        if not master:
            raise ValueError("Choisir un canal avec maître unique.")
        return number(self.master_code.get().strip(),"Code du maître",0,(1<<master.bits)-1)

    def pair_ready(self):
        if self.index is None:
            return False
        try:
            found = self.channel.report.locate_index(self.input_code(),self.input_master())
        except ValueError:
            return False
        return self.index == found

    def choose(self,event=None, *, index=0, code=None):
        if not self.fixture or not self.session.ready:
            return
        self.cancel()
        ch = self.fixture.channel(self.attr.get())
        self.close_linked()
        self.linked_group = family(self.fixture, ch.target) if not self.importing else ()
        self.channel = ch
        self.start = 0
        self.observed = self.index = None
        self.show_master(ch)
        addresses = " + ".join(str(x) for x in ch.addresses)
        self.address.configure(text=f"{ch.bits} bits · U{self.fixture.universe} · {addresses}")
        self.list_ranges(index,code)
        self.monitor()

    def list_ranges(self,index,code=None):
        ranges = self.channel.report.ranges
        self.start = index//PAGE*PAGE
        self.ranges.delete(*self.ranges.get_children())
        for i in range(self.start,min(self.start+PAGE,len(ranges))):
            r = ranges[i]
            span = str(r.first) if r.first==r.last else f"{r.first}–{r.last}"
            slot = f"{r.wheel} · {r.slot} {r.slot_name}" if r.slot is not None else r.wheel
            self.ranges.insert("","end",iid=str(i),values=(span,r.function,r.label,slot))
        self.range_count.configure(text=f"{page_text(self.start,len(ranges))}   ·   {self.channel.report.attribute}")
        self.ranges.selection_set(str(index))
        self.ranges.see(str(index))
        self.locate(code=code)
        self.controls()

    def turn(self,delta):
        start = self.start+PAGE*delta
        if self.channel and 0<=start<len(self.channel.report.ranges):
            self.cancel()
            self.list_ranges(start)

    def locate(self,event=None,code=None):
        if not self.channel or not self.session.ready:
            return
        sel = self.ranges.selection()
        if not sel:
            self.cancel()
            return
        index = int(sel[0])
        if event is not None and self.index==index:
            return
        self.cancel()
        self.index = index
        r = self.channel.report.ranges[index]
        low,high = self.channel.levels(r)
        names = " · ".join(dict.fromkeys(n for n in (r.function,r.label,r.wheel,r.slot_name) if n))
        if r.condition:
            names = f"{r.condition.caption} · {names}"
        self.description.configure(text=f"Niveaux {low}–{high} · {names}")
        if code is None and self.pair and self.fixture.pair_block:
            self.code.set("")
        else:
            self.code.set(str(code if code is not None else (r.first+r.last)//2))

    def shift(self,n):
        if self.channel and self.index is not None:
            r = self.channel.report.ranges[self.index]
            self.code.set(str((r.first,(r.first+r.last)//2,r.last)[n]))

    def input_code(self):
        return number(self.code.get().strip(),"Code DMX",0,(1<<self.channel.bits)-1)

    def search_code(self,event=None):
        if not self.channel:
            return
        self.cancel()
        try:
            code = self.input_code()
        except ValueError as exc:
            self.say(str(exc),"error")
            return
        report = self.channel.report
        # A typed DMX value is scoped to the branch selected in the table.
        master = report.ranges[self.index].condition.first if report.condition else None
        if (self.pair or self.lookup_master) and self.master_code.get().strip():
            try:
                master = self.input_master()
            except ValueError as exc:
                self.say(str(exc),"error")
                return
        index = report.locate_index(code,master)
        self.list_ranges(index,code)

    def changed(self,*_):
        if not self.reading and not self.closed:
            self.cancel()
            self.draw()
            if self.pair:
                self.controls()

    def draw(self,event=None):
        if self.closed or not self.channel or self.index is None:
            return
        ch = self.channel
        self.scale.delete("all")
        width = max(1,self.scale.winfo_width()-16)
        maximum = (1<<ch.bits)-1
        r = ch.report.ranges[self.index]
        def x(n):
            return 8+int(n*width/maximum)
        self.scale.create_rectangle(8,12,width+8,20,fill=PANEL,outline="")
        self.scale.create_rectangle(x(r.first),9,max(x(r.first)+1,x(r.last)),23,fill=DIM,outline="")
        if self.observed is not None:
            pos = x(self.observed)
            self.scale.create_polygon(pos,21,pos-6,31,pos+6,31,fill=LIVE)
        if self.pair and self.fixture.pair_block and not self.code.get():
            self.preview.configure(text="Saisir le code DMX ou choisir Début, Milieu ou Fin.",fg=GOLD)
            return
        try:
            code = self.input_code()
        except ValueError as exc:
            self.preview.configure(text=str(exc),fg=ERROR)
            return
        valid = r.first<=code<=r.last
        color = GOLD if valid else ERROR
        self.scale.create_line(x(code),3,x(code),24,fill=color,width=3)
        text = (f"Proposition · DMX {code} → niveau {ch.level(code)}" if valid else
                "Autre plage · choisir Localiser avant de préparer.")
        if self.pair:
            try:
                master = self.input_master()
                if self.pair_ready():
                    text = (f"Avant mélange · {self.pair.target} {self.pair.level(master)}"
                            f" + {ch.target} {ch.level(code)}")
                else:
                    text,color = "Hors de cette plage · choisir Localiser.",ERROR
            except ValueError as exc:
                text,color = str(exc),GOLD
        elif self.lookup_master and self.master_code.get().strip():
            if self.pair_ready():
                text = f"Lecture seule · DMX {code} · {r.function}"
            else:
                text,color = "Vérifier les deux codes puis choisir Localiser.",ERROR
        elif self.fixture.read_only(ch.target):
            text = f"Lecture seule · DMX {code} · " + ("dans la plage" if valid else "hors plage")
        self.preview.configure(text=text,fg=color)

    def monitor(self):
        if not self.channel:
            return
        if self.importing:
            self.actual.configure(text="Fichier proposé · sans capture de sortie.",fg=DIM)
            return
        if not self.tap:
            return
        frame = self.tap.read()
        if frame and 0<=time.monotonic()-frame[0]<=0.6:
            path = self.fixture.observe_path(self.channel.target, frame[2][0])
            _, code, r = path[-1]
            active = f"{r.condition.channel} = {path[-2][1]} · " if r.condition else ""
            label = interval_name(r)
            if r.condition and label != r.function:
                label = f"{r.function} · {label}"
            if len(path) > 2:
                # Keep the selected value readable even for a long chain.
                controls = " → ".join(f"{ch.target} {n}" for ch, n, _ in path[:-1])
                text = f"DMX {code} · {label} · {controls}"
            else:
                text = f"{active}DMX {code} · {label}"
            self.actual.configure(text=f"Capture · {text}",fg=LIVE)
        else:
            code = None
            self.actual.configure(text="Capture · aucune trame récente.",fg=DIM)
        if code!=self.observed:
            self.observed = code
            self.draw()

    def release(self):
        if self.tap is not None:
            self.tap.close()
            self.tap = None
        self.observed = None

    def choice(self,op):
        s = self.session
        if not s.ready or not s.connected() or not self.ident or self.ids.selection()!=(str(self.ident),):
            raise ValueError("Relire le patch et sélectionner un ID.")
        if op=="LINK" and self.importing and self.available:
            return attach_choice(s.store,s.scene,s.plan)
        if self.importing:
            raise ValueError("Revenir au catalogue pour modifier les valeurs.")
        if op=="DROP":
            return drop_choice(s.store.catalog,s.scene,self.ident)
        if op=="SELECT":
            return select_choice(s.store.catalog,s.scene,s.grid,self.ident)
        if (op not in ("SET","PAIR") or self.channel is None or self.index is None
                or self.ranges.selection()!=(str(self.index),) or self.attr.get()!=self.channel.target):
            raise ValueError("Sélectionner une plage de cet attribut.")
        code = self.input_code()
        if op == "PAIR":
            if not self.pair or not self.pair_ready():
                raise ValueError("Vérifier le maître et le code, puis choisir Localiser.")
            process, scene, grid, store = self.pair_source
            if (s.process is not process or s.scene is not scene or s.grid is not grid or s.store is not store
                    or store.catalog is None or self.entries is not store.catalog.index):
                raise ValueError("Le contexte a changé. Relire le patch et les associations.")
            return pair_choice(s.store.catalog,s.scene,s.grid,self.ident,self.attr.get(),code,self.input_master())
        if self.channel.locate(code)!=self.channel.report.ranges[self.index]:
            raise ValueError("Code hors de la plage sélectionnée. Choisir Localiser.")
        return value_choice(s.store.catalog,s.scene,s.grid,self.ident,self.attr.get(),code)

    def prepare(self,op):
        if self.review or self.closed or self.optics:
            return
        try:
            choice = self.choice(op)
            if op == "PAIR" and self.fixture.pair_block:
                self.session.store.check()
        except (ValueError, OSError, RuntimeError) as exc:
            self.say(str(exc),"error")
            return
        if self.comparison:
            self.comparison.win.destroy()
        self.close_linked()
        self.review = (choice,time.monotonic()+15)
        self.say(choice.question,"warning")
        self.controls()

    def press_confirm(self, event):
        self.contact = self.review if event.widget.instate(["!disabled"]) else None

    def release_confirm(self, event):
        # A ttk button can stay pressed through cancellation and a new proposal.
        contact, self.contact = self.contact, None
        if contact is None or contact is not self.review:
            event.widget.state(["!pressed"])
            return "break"

    def activate_confirm(self, event):
        self.contact = None
        event.widget.invoke()
        return "break"

    def confirm(self):
        if not self.review or self.closed:
            return
        proposed,deadline = self.review
        self.review = self.contact = None
        try:
            if self.choice(proposed.op)!=proposed or time.monotonic()>=deadline:
                raise ValueError("La proposition a expiré ou la sélection a changé.")
            self.session.apply(proposed, deadline=deadline)
        except (ValueError, OSError, RuntimeError) as exc:
            self.say(str(exc),"error")
        self.controls()

    def cancel(self,event=None):
        self.close_optics()
        self.contact = None
        if self.review and not self.closed:
            self.review = None
            self.say("Proposition annulée.")
            self.controls()

    def tick(self):
        self.timer = None
        if self.closed:
            return
        self.session.tick()
        if self.links and self.links.editor:
            self.links.editor.tick()
        if self.linked:
            self.linked.tick()
        if self.review and time.monotonic()>=self.review[1]:
            self.cancel()
            self.say("Proposition expirée. Préparer à nouveau.","warning")
        self.monitor()
        self.timer = self.win.after(80,self.tick)

    def destroyed(self,event):
        if event.widget is self.win:
            self.close(False)

    def close(self,destroy=True):
        if self.closed:
            return
        self.closed = True
        self.review = self.contact = self.pair_source = None
        self.release()
        self.session.close()
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        if self.desk.gdtf_view is self:
            self.desk.gdtf_view = None
        if destroy:
            self.win.destroy()

    def receive(self,msg):
        return self.session.receive(msg)


class LevelCompare:
    """Instantané de la sélection et du catalogue déjà lus par le sélecteur."""
    COLUMNS = (("id", "ID", 52), ("bits", "Bits", 44), ("a", "Code A", 62), ("name", "Plage A", 117),
               ("b", "Code B", 62), ("other", "Plage B", 117), ("master", "Maître", 94),
               ("pair", "Codes maître", 128), ("state", "A → B", 120))

    def __init__(self, owner):
        self.owner = owner
        s = owner.session
        self.grid = s.grid
        self.focus_id = None
        self.start = 0
        self.rows = {}
        self.win = w = tk.Toplevel(owner.win, bg=BG, padx=10, pady=8)
        w.title("GrandFA   /   Comparer des niveaux")
        w.minsize(870, 490)
        w.geometry("910x510")
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Escape>", lambda _: w.destroy())
        title = row(w)
        label(title, f"Catalogue lu · révision {self.grid.revision} · {len(self.grid.points)} ID"
                     f" · {'Aveugle' if self.grid.blind else 'Direct'}", INK, 16, width=1)
        button(title, "Fermer", w.destroy, "right")
        label(row(w), "Niveaux absolus de 0 à 65 535, décalages compris. Les codes DMX sont calculés par ID.",
              width=1)
        self.attr = tk.StringVar(w, owner.attr.get() or "GOBO")
        self.master = tk.StringVar(w, "—")
        self.a, self.b = tk.StringVar(w), tk.StringVar(w)
        self.master_a, self.master_b = tk.StringVar(w), tk.StringVar(w)
        self.master_fields = []
        for caption, target, a, b in (("Attribut", self.attr, self.a, self.b),
                                      ("Maître", self.master, self.master_a, self.master_b)):
            line = row(w)
            label(line, caption, width=8)
            values = ATTRIBUTES if target is self.attr else ("—", *ATTRIBUTES)
            ttk.Combobox(line, values=values, textvariable=target, width=11,
                         state="readonly").pack(side="left", padx=5)
            for title, var in (("Niveau A", a), ("Niveau B", b)):
                label(line, title)
                entry = field(line, var, 6)
                entry.bind("<Return>", lambda _: self.compare())
                if target is self.master:
                    self.master_fields.append(entry)
            if target is self.attr:
                self.go = button(line, "Comparer", self.compare)
                self.next = button(line, "›", lambda: self.compare(self.start+64), "right")
                self.prev = button(line, "‹", lambda: self.compare(self.start-64), "right")
            else:
                self.hint = label(line, width=1)
        self.status = label(row(w), width=1, color=GOLD)
        label(row(w, "bottom"), "Sans mélange ni calibration. Une saisie manuelle peut masquer une recette. "
              "Aucune écriture ni sortie.", width=1)
        detail = row(w, "bottom")
        self.info = tk.Listbox(detail, bg=FIELD, fg=INK, height=3, width=1, exportselection=False,
                               font=("Helvetica", -14), relief="flat")
        bar = ttk.Scrollbar(detail, orient="horizontal", command=self.info.xview)
        bar.pack(side="bottom", fill="x")
        self.info.configure(xscrollcommand=bar.set)
        self.info.pack(fill="x", expand=True)
        self.tree = listbox(w, self.COLUMNS)
        self.tree.bind("<<TreeviewSelect>>", self.detail)
        self.paired = True
        for var in (self.a, self.b, self.attr, self.master_a, self.master_b, self.master):
            watch_write(w, var, self.clear)
        self.clear()

    def destroyed(self, event):
        if event.widget is self.win:
            self.owner.comparison = None

    def clear(self, *_):
        passive = self.master.get() == "—"
        self.hint.configure(text="Maître non renseigné" if passive else "Si la fiche le demande")
        for entry in self.master_fields:
            entry.configure(state="disabled" if passive else "normal")
        selected = self.tree.selection()
        if selected:
            self.focus_id = selected[0]
        self.rows.clear()
        self.tree.delete(*self.tree.get_children())
        self.detail()
        self.status.configure(text="Un même code peut correspondre à des fonctions différentes selon le mode.")
        enable(self.prev, False)
        enable(self.next, False)

    def compare(self, start=None):
        self.clear()
        if start is None:
            start = self.start
        s = self.owner.session
        if not s.ready or not s.connected() or s.grid is not self.grid:
            self.win.destroy()
            return
        try:
            a, b = number(self.a.get(), "Niveau A"), number(self.b.get(), "Niveau B")
            master = None
            if self.master.get() != "—":
                master = (self.master.get(), number(self.master_a.get(), "Niveau A du maître"),
                          number(self.master_b.get(), "Niveau B du maître"))
            rows = level_page(s.store.catalog, s.scene, self.grid, self.attr.get(), a, b, start, master=master)
        except ValueError as exc:
            self.status.configure(text=str(exc))
            return
        self.start = start
        self.rows = {str(item.ident): item for item in rows}
        paired = any(r.master for r in rows)
        if paired != self.paired:
            self.paired = paired
            self.tree.configure(displaycolumns="#all" if paired else
                                ("id", "bits", "a", "name", "b", "other", "state"))
            # Reset nominal widths when switching layouts. Tk retains its stretched widths.
            for col, _, width in self.COLUMNS:
                self.tree.column(col, width=228 if not paired and col in ("name", "other") else width)
        for key, item in self.rows.items():
            pair = " → ".join(map(str, item.master_codes)) or ("requis" if item.master else "")
            self.tree.insert("", "end", iid=key, values=(key, item.width, item.codes[0], item.labels[0],
                                                        item.codes[1], item.labels[1], item.master, pair, item.state))
        end = start + len(rows)
        count = len(self.grid.points)
        unknown = sum(r.state == "Inconnu" for r in rows)
        pending = sum(r.state == "Conditionnel" for r in rows)
        changed = sum(r.state in ("Autre plage", "Plage + branche") for r in rows)
        branches = sum(r.state == "Autre branche" or bool(r.linked) for r in rows)
        self.status.configure(text=f"Rangs {start+1}–{end} / {count} · Cette page   /   Autre plage {changed}"
                              f"   ·   Autre branche {branches}   ·   Maître requis {pending}   ·   Inconnus {unknown}")
        enable(self.prev, bool(start))
        enable(self.next, end < count)
        selected = self.focus_id if self.focus_id in self.rows else str(rows[0].ident)
        self.tree.selection_set(selected)
        self.tree.see(selected)
        self.detail()

    def detail(self, event=None):
        selected = self.tree.selection()
        item = self.rows.get(selected[0]) if selected else None
        self.info.delete(0, "end")
        if item:
            self.info.insert("end", *f"ID {item.ident} · {item.detail}".splitlines())
            self.info.xview_moveto(0)
