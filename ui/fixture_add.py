"""Insert New Fixtures. The chooser and the proposed patch never send live values."""
import tkinter as tk

if __package__:
    from . import fixture_form as form, fixture_library as lib, fixture_edit, patchbay
    from .surface_paint import Paint, WHITE, YELLOW, FAMILY
else:
    import fixture_form as form, fixture_library as lib, fixture_edit, patchbay
    from surface_paint import Paint, WHITE, YELLOW, FAMILY


class FixtureAdd:
    def __init__(self, desk, universe=1, *, picker=None, query=""):
        self.desk, self.universe, self.picker = desk, universe, picker
        self.win = tk.Toplevel(desk.root, bg=form.BLACK)
        self.win.title("GrandFA   /   Insert New Fixtures")
        self.win.minsize(754, 478)
        width = min(1220, max(754, self.win.winfo_screenwidth() - 70))
        height = min(738, max(478, self.win.winfo_screenheight() - 115))
        self.win.geometry(f"{width}x{height}")
        self.canvas = tk.Canvas(self.win, highlightthickness=0, bd=0, bg=form.BLACK)
        self.canvas.pack(fill="both", expand=True)
        self.paint = Paint(self.canvas)
        self.win._grandfa_paint = self.paint
        self.field, self.edits, self.mode = "filter", set(), None
        self.vars = {k: tk.StringVar(self.win, v) for k, v in
                     (("filter", query), ("name", ""), ("qty", "1"), ("fid", "1"), ("patch", ""))}
        self.entry = tk.Entry(self.canvas, bd=0, highlightthickness=1, highlightcolor=YELLOW,
                              highlightbackground="#848491", insertbackground=WHITE,
                              selectbackground="#27277a", selectforeground=WHITE, relief="flat",
                              bg="#51515a", fg=WHITE, font=(FAMILY, -16), exportselection=False)
        self.entry.configure(textvariable=self.vars["filter"])
        self.current, self.available = False, False
        self.details = None
        self.restore_entry = False
        self.detail_first = self.detail_limit = 0
        self.detail_lines = 1
        self.fields, self.fold = set(lib.FILTERS), set()
        self.brands, self.counts = {}, {}
        self.models, self.visible, self.rows = (), (), ()
        self.first = self.index = self.page = 0
        self.lines = 8
        self.job = fixture_edit.PatchJob(desk, self.changed, self.applied)
        self.error, self.plan = "", None
        self.refresh = self.refilter = self.defaults = True
        self.closed = self.keyboard = self.shift = self._editing = False
        self.files = None
        self.repaint = None
        if __package__:
            from . import fixture_catalog
        else:
            import fixture_catalog
        self.catalog = fixture_catalog.Panel(self)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroy)
        self.canvas.bind("<Configure>", self.request)
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Double-Button-1>", self.double)
        self.canvas.bind("<MouseWheel>", lambda e: self.wheel(-1 if e.delta > 0 else 1))
        for button, step in ((4, -1), (5, 1)):
            self.canvas.bind(f"<Button-{button}>", lambda e, n=step: self.wheel(n))
        for key, name in (("Escape", "cancel"), ("Return", "please"), ("KP_Enter", "please"),
                          ("F5", "read"), ("Up", "up"), ("Down", "down"), ("Prior", "prev"),
                          ("Next", "next"), ("Tab", "tab"), ("Shift-Tab", "back")):
            self.entry.bind(f"<{key}>", lambda e, verb=name: self.key(verb))
        for key in ("Control-a", "Command-a"):
            self.entry.bind(f"<{key}>", self.all)
        self.win.bind("<Escape>", lambda e: self.key("cancel"))
        self.win.bind("<F1>", lambda e: self.key("detail"))
        for key, name in (("Prior", "prev"), ("Next", "next"), ("Up", "up"), ("Down", "down")):
            self.canvas.bind(f"<{key}>", lambda e, verb=name: self.key(verb))
        for k, v in self.vars.items():
            v.trace_add("write", lambda *_args, key=k: self.written(key))
        self.request()
        self.job.read()
        self.win.after_idle(self.focus)

    def close(self):
        if not self.closed:
            self.win.destroy()

    def destroy(self, event):
        if event.widget is self.win:
            self.closed = True
            self.catalog.cancel()
            if self.repaint:
                self.win.after_cancel(self.repaint)
            self.job.close()
            if self.desk.fixture_add is self:
                self.desk.fixture_add = None

    def receive(self, msg):
        return self.job.receive(msg)

    def written(self, key):
        if self._editing or self.closed:
            return
        if key == "filter":
            self.refilter = True
        else:
            self.edits.add(key)
            self.refresh = True
            self.defaults |= key == "qty"
        self.page = 0
        self.request()

    def set(self, key, value):
        self._editing = True
        try:
            self.vars[key].set(value)
        finally:
            self._editing = False

    def library_changed(self, model=None):
        # Saving a type creates no patch proposal and never confirms one.
        if self.closed or self.job.plan:
            return
        if self.files:
            self.files.invalidate()
        self.refilter = True
        if model is not None and self.field == "filter":
            self.current = self.keyboard = False
            self.fields = set(lib.FILTERS)
            self.set("filter", model.model[:120])
            self.update()
            if model not in self.visible:
                self.set("filter", "")
                self.refilter = True
                self.update()
            if model in self.visible:
                self.index = self.visible.index(model)
                self.first = max(0, self.index-self.lines//2)
                self.win.after_idle(self.focus)
        # Never mutate a quantity, patch address, selection or pending
        # proposal to refer to a different profile on library publication.
        self.request()

    def changed(self):
        if self.current:
            self.refilter = True
        self.refresh = self.defaults = True
        self.request()

    def applied(self, plan):
        self.close()
        fixture_edit.show_rows(self.desk, plan)

    def request(self, _event=None):
        if not self.closed and not self.repaint:
            self.repaint = self.win.after_idle(self.draw)

    def draw(self):
        self.repaint = None
        if self.closed:
            return
        self.update()
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w >= 720 and h >= 440:
            form.draw(self, w, h)
            if self.restore_entry:
                self.restore_entry = False
                self.win.after_idle(self.restore_focus)

    def restore_focus(self):
        """Attendre le retour du champ sans voler le focus à un autre écran."""
        if (not self.closed and self.details is None and not self.catalog.shown
                and self.entry.winfo_ismapped() and self.win.focus_get() is self.canvas):
            self.entry.focus_set()

    def update(self):
        if self.refilter:
            self.refilter = False
            self.fold.clear()
            self.brands.clear()
            pool = lib.library() if self.picker else lib.insertion_catalog()
            if self.current:
                pool = tuple(self.job.book.modes.values()) if self.job.ready() else ()
            self.models = lib.group_models(lib.search(pool, self.vars["filter"].get(), self.fields,
                                                       available=self.available))
            self.index = self.first = 0
            self.collapse()
        if not self.refresh:
            return
        self.plan, self.error = None, ""
        self.refresh = False
        if not self.job.ready():
            self.error = self.job.error or ("Application…" if self.job.plan else "Lecture du patch…")
            return
        scan = self.job.book.scan
        get = lambda k: self.vars[k].get()
        try:
            if self.defaults:
                count = patchbay.number(get("qty"), "Quantity", 1024)
                if "fid" not in self.edits:
                    ids = count * (self.mode.ids_per_unit if self.mode else 1)
                    self.set("fid", lib.suggested_id(scan.fixtures, ids))
                if self.mode and "patch" not in self.edits:
                    try:
                        addr = lib.free(scan.fixtures, self.universe, self.mode.span, count)
                    except ValueError:
                        addr = ""
                    self.set("patch", addr)
                self.defaults = False
            if self.mode:
                self.plan = lib.proposal(scan, self.mode, get("name"), get("qty"), get("fid"),
                                         get("patch"), self.universe)
                self.rows = self.plan.rows
        except ValueError as exc:
            self.error = str(exc)
        if not self.plan:
            self.rows = ()

    def collapse(self):
        result, previous = [], None
        self.counts.clear()
        for m in self.models:
            brand=m.manufacturer
            models,modes = self.counts.get(brand, (0,0))
            child = previous != m.key
            self.counts[brand] = models+int(child), modes+1
            if not modes or brand not in self.brands and (child or m.key not in self.fold):
                result.append(m)
            previous=m.key
        self.visible=tuple(result)

    def toggle_brand(self, pos):
        row = self.visible[pos]
        make = row.manufacturer
        # Collapsing the parent does not toggle its children. Remember the
        # selected mode separately so expanding cannot choose another mode.
        if make in self.brands:
            target = self.brands.pop(make)
        else:
            current = self.chosen
            self.brands[make] = current if current and current.manufacturer == make else row
            target = None
        self.collapse()
        if target in self.visible:
            self.index = self.visible.index(target)
        else:
            self.index = next(i for i,m in enumerate(self.visible) if m.manufacturer == make)
        self.first = max(0,min(self.index, max(self.first,self.index+1-self.lines)))

    @property
    def chosen(self):
        if 0 <= self.index < len(self.visible):
            entry = self.visible[self.index]
            if entry.manufacturer not in self.brands:
                return entry
        return None

    def focus(self):
        if not self.closed:
            self.entry.focus_set()
            self.all()

    def all(self, _event=None):
        self.entry.selection_range(0, "end")
        self.entry.icursor("end")
        return "break"

    def edit(self, key):
        if key != "filter" and not self.mode:
            return
        if self.files and (key != "filter" or self.current):
            self.files.close()
        self.keyboard = self.shift = False
        self.field = key
        self.entry.configure(textvariable=self.vars[key])
        self.focus()
        self.request()

    def choose(self):
        if 0 <= self.index < len(self.visible) and self.visible[self.index].manufacturer in self.brands:
            self.toggle_brand(self.index)
            return
        mode = self.chosen
        if not mode or not mode.token:
            return
        if self.picker:
            if mode.cells != 1:
                return
            callback = self.picker
            self.close()
            callback(mode)
            return
        if self.mode != mode:
            self.mode = mode
            if "name" not in self.edits:
                self.set("name", mode.suggestion)
        self.page = 0
        self.refresh = self.defaults = True
        self.edit("name")

    def key(self, name):
        self.action(name)
        return "break"

    def click(self, event):
        key = self.paint.at(event.x, event.y)[0]
        if key:
            self.action(key)

    def double(self, event):
        key = self.paint.at(event.x, event.y)[0]
        if key and key == f"row:{self.index}" and self.field == "filter":
            self.action("select")
        elif key and (key.startswith("type:") or key in ("up", "down", "prev", "next")):
            self.action(key)

    def wheel(self, n):
        if self.details is not None:
            self.move_details(n*3)
            return "break"
        if self.catalog.shown:
            return "break"
        if self.field == "filter":
            self.scroll(n * 3)
        else:
            self.page = max(0, min(self.page + n, len(self.rows) - self.lines))
        self.request()
        return "break"

    def scroll(self, n):
        self.first = max(0, min(self.first + n, len(self.visible) - self.lines))
        self.index = max(self.first, min(self.index, self.first + self.lines - 1))

    def type(self, token):
        e = self.entry
        if token == "Shift":
            self.shift = not self.shift
            return
        if token == "Clear":
            e.delete(0, "end")
            return
        if e.selection_present():
            e.delete("sel.first", "sel.last")
        elif token == "Del" and e.index("insert"):
            e.delete(e.index("insert") - 1)
        if token != "Del":
            e.insert("insert", " " if token == "Space" else token)
        e.focus_set()

    def move_details(self, n):
        self.detail_first = min(self.detail_limit, max(0, self.detail_first+n))
        self.request()

    def action(self, key):
        if self.closed:
            return
        if self.details is not None:
            if key in ("cancel", "detail", "detail:back"):
                self.details = None
                self.restore_entry = True
                self.request()
            elif key in ("up", "down", "prev", "next"):
                self.move_details({"up": -1, "down": 1, "prev": -self.detail_lines,
                                   "next": self.detail_lines}[key])
            return
        self.update()
        if key == "detail":
            if not self.job.plan and not self.catalog.shown:
                self.details = self.chosen if self.field == "filter" else self.mode
                if self.details is not None:
                    self.detail_first = self.detail_limit = 0
                    self.canvas.focus_set()
                    self.request()
            return
        if self.catalog.shown or key == "ofl":
            surface = getattr(self.desk, "surface", None)
            if not surface or not surface.guard.active or key in ("cancel", "ofl:back", "ofl:stop"):
                self.catalog.action(key)
            return
        if key == "cancel":
            if self.keyboard:
                self.keyboard = False
                self.request()
            else:
                self.close()
            return
        if self.job.plan:
            return
        op, _, arg = key.partition(":")
        selecting = self.field == "filter"
        if key == "read":
            if selecting:
                lib.reload_library()
                self.refilter=True
            self.job.read()
        elif key in ("show", "library"):
            self.current = key == "show"
            self.refilter = True
            self.edit("filter")
        elif key == "user:files" and selecting and not self.current and not self.picker:
            surface = getattr(self.desk, "surface", None)
            if surface and surface.guard.active:
                return
            if self.files:
                self.files.win.lift()
            else:
                if __package__:
                    from .fixture_files import FixtureFiles
                else:
                    from fixture_files import FixtureFiles
                self.files = FixtureFiles(self, self.chosen)
        elif key in ("user:new", "user:copy", "user:edit") and selecting and not self.current:
            target = self.chosen
            if key == "user:new":
                self.desk.open_user_fixture()
            elif target and target.token and target.cells == 1 and key == "user:copy":
                self.desk.open_user_fixture(target, duplicate=True)
            elif target and target.source == "Utilisateur" and key == "user:edit":
                self.desk.open_user_fixture(target)
        elif key == "import":
            self.close()
            self.desk.import_patch()
            return
        elif key == "rdm":
            self.close()
            self.desk.open_rdm(universe=self.universe)
            return
        elif key == "keyboard":
            self.keyboard = not self.keyboard
        elif op == "type":
            self.type(arg)
        elif op == "field" and arg in self.vars:
            self.edit(arg)
        elif op == "toggle":
            if arg == "available":
                self.available = not self.available
            elif arg in lib.FILTERS:
                if arg not in self.fields:
                    self.fields.add(arg)
                elif len(self.fields) > 1:
                    self.fields.remove(arg)
            self.refilter = True
        elif op == "row" and 0 <= int(arg) < len(self.visible):
            self.index = int(arg)
        elif op == "manufacturer" and selecting and 0 <= int(arg) < len(self.visible):
            self.toggle_brand(int(arg))
        elif op == "fold" and selecting and 0 <= int(arg) < len(self.visible):
            if self.visible[int(arg)].manufacturer in self.brands:
                return
            group = self.visible[int(arg)].key
            self.fold.symmetric_difference_update((group,))
            self.collapse()
            self.index = next(i for i, m in enumerate(self.visible) if m.key == group)
            self.first = min(self.first, max(0, self.index))
        elif key in ("prev", "next", "up", "down"):
            n = (1 if key in ("down", "next") else -1) * (self.lines if key in ("prev", "next") else 1)
            if selecting:
                self.index = max(0, min(self.index+n, len(self.visible)-1))
                self.first = max(0, min(self.index, max(self.first, self.index+1-self.lines)))
            else:
                self.page = max(0, min(self.page+n, len(self.rows)-self.lines))
        elif key in ("select", "please") and selecting:
            self.choose()
        elif key in ("tab", "back", "please"):
            fields = ("name", "qty", "fid", "patch")
            if selecting:
                self.choose()
            else:
                self.edit(fields[(fields.index(self.field) + (-1 if key == "back" else 1)) % 4])
        elif key == "apply" and not selecting and self.plan:
            self.job.submit(self.plan)
        elif key == "free" and self.mode:
            self.edits.discard("patch")
            self.refresh = self.defaults = True
            self.edit("patch")
        self.request()
