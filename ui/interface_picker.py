"""Choisir une sortie par boîtier. La consultation reste locale et sans pilote."""
import sys
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import interface_catalog as cat
    from .interface_routes import Draft, wiring
    from .gridview import (BG, PANEL, INK, LIVE, DIM, ERROR, GOLD, _label, _button,
                           _row, _caption, _field, watch_write)
else:
    import interface_catalog as cat
    from interface_routes import Draft, wiring
    from gridview import (BG, PANEL, INK, LIVE, DIM, ERROR, GOLD, _label, _button,
                          _row, _caption, _field, watch_write)


ALL_BRANDS = "Toutes les marques"
ALL_STATES = "Tous les états"
STATES = (ALL_STATES, *cat.FILTERS, "Réseau", "USB", cat.ART, cat.SACN, cat.OLA)
KINDS = {cat.CHAIN: "En aval", cat.PAIRED: "PixLite", cat.REVIEW: "À étudier"}


class InterfacePicker:
    def __init__(self, desk, version=""):
        self.desk = desk
        self.version = version
        self.closed = self.busy = False
        self.model = self.chain = self.draft = self.timer = None
        self.part = 0
        self.win = w = tk.Toplevel(desk.root, bg=BG, padx=12, pady=9)
        w.title("GrandFA   /   Boîtiers DMX")
        w.minsize(868, 559)
        width = max(868, min(1080, w.winfo_screenwidth() - 80))
        height = max(559, min(665, w.winfo_screenheight() - 110))
        w.geometry(f"{width}x{height}")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Escape>", self.close)
        self.query = tk.StringVar(w)
        self.brand = tk.StringVar(w, ALL_BRANDS)
        self.category = tk.StringVar(w, ALL_STATES)
        self.route = tk.StringVar(w)
        self.first = tk.StringVar(w, "1")
        self.count = tk.StringVar(w, "1")
        self.outcome = tk.StringVar(w, cat.REPORTS[0])
        self.build()
        for v in (self.query, self.brand, self.category):
            watch_write(w, v, self.search)
        for v in (self.route, self.first, self.count):
            watch_write(w, v, self.preview)
        self.search(prefer="ent-pro")

    def build(self):
        head = _row(self.win, 0)
        _label(head, "BOÎTIERS DMX", LIVE, 17).pack(side="left", padx=(0, 14))
        self.total = _label(head, "", DIM, 12)
        self.total.pack(side="left")
        _button(head, "Guide", lambda: self.desk.open_guides("interfaces-dmx")).pack_configure(side="right")
        filters = _row(self.win, 6)
        _caption(filters, "Rechercher")
        self.entry = _field(filters, self.query, 16, stretch=True)
        _field(filters, self.brand, 18, (ALL_BRANDS, *cat.BRANDS), False)
        _field(filters, self.category, 21, STATES, False)
        _button(filters, "Effacer", self.reset)

        self.notice = _label(self.win, "", DIM, 12, anchor="w", justify="left", width=1, height=2, wraplength=820)
        self.notice.pack(side="bottom", fill="x", pady=(3, 0))
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=43, uniform="columns")
        body.columnconfigure(1, weight=57, uniform="columns")
        listing = tk.Frame(body, bg=PANEL)
        listing.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        self.table = tree = ttk.Treeview(listing, columns=("device", "kind"), show="headings",
                                         selectmode="browse", height=6)
        tree.heading("device", text="Marque et modèle", anchor="w")
        tree.heading("kind", text="Liaison", anchor="w")
        tree.column("device", width=238, minwidth=150)
        tree.column("kind", width=82, minwidth=73, stretch=False)
        scroll = ttk.Scrollbar(listing, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        tree.bind("<<TreeviewSelect>>", self.select)

        self.detail = right = tk.Frame(body, bg=PANEL, padx=12, pady=8)
        right.grid(row=0, column=1, sticky="nsew")
        self.text_blocks = []
        self.text_width = 410

        def paragraph(size=12, color=INK):
            item = _label(right, "", color, size, width=1, anchor="w", justify="left", wraplength=410)
            item.pack(fill="x", pady=2)
            self.text_blocks.append(item)
            return item

        self.status = paragraph(12, LIVE)
        self.title = paragraph(17)
        self.proof = paragraph(12, DIM)
        self.note = paragraph()
        docs = _row(right, 4)
        self.source = _button(docs, "Copier la source", lambda: self.copy("source"))
        self.driver = _button(docs, "Lien du pilote", lambda: self.copy("driver"))
        self.mapping = _button(docs, "Copier le routage", lambda: self.copy("mapping"))
        ttk.Separator(right, orient="horizontal").pack(fill="x", pady=5)
        self.inputs = line = _row(right, 3)
        self.selector = _field(line, self.route, 10, ("",), False)
        _caption(line, "Univers")
        self.universe = _field(line, self.first, 5)
        _caption(line, "Nombre")
        self.amount = _field(line, self.count, 3)
        self.summary = paragraph(12, GOLD)
        self.action = _row(right)
        self.go = _button(self.action, "Préparer la sortie…", self.prepare, True)
        self.segment = ttk.Combobox(self.action, state="readonly", width=18)
        self.segment.bind("<<ComboboxSelected>>", self.select_part)
        feedback = _row(right, 3)
        feedback.pack_configure(side="bottom")
        _caption(feedback, "Bêta")
        self.verdict = _field(feedback, self.outcome, 17, cat.REPORTS, False)
        self.report = _button(feedback, "Copier le retour", lambda: self.copy("report"), True)
        right.bind("<Configure>", self.resize)

    def resize(self, event):
        if event.widget is self.detail:
            width = max(250, event.width - 32)
            if self.text_width == width:
                return
            self.text_width = width
            for item in self.text_blocks:
                item.configure(wraplength=width)

    def say(self, text, color=DIM):
        self.notice.configure(text=text, fg=color)

    def reset(self, chain=None):
        self.busy = True
        self.chain = chain
        try:
            self.query.set("")
            self.brand.set(ALL_BRANDS)
            self.category.set(ALL_STATES)
        finally:
            self.busy = False
        self.search(prefer="ent-pro")

    def search(self, *_args, prefer=""):
        if self.busy or self.closed:
            return
        self.cancel()
        brand = self.brand.get()
        category = self.category.get()
        matches = cat.search(self.query.get(), "" if brand == ALL_BRANDS else brand,
                             "" if category == ALL_STATES else category, upstream_of=self.chain)
        self.total.configure(text=f"{len(matches)} / {len(cat.MODELS)} fiches    ·    {len(cat.BRANDS)} marques")
        old_rows = self.table.get_children()
        if old_rows:
            self.table.delete(*old_rows)
        for m in matches:
            self.table.insert("", "end", iid=m.key, values=(m.title, KINDS.get(m.kind, m.kind)))
        self.model = None
        if matches:
            key = prefer if prefer and self.table.exists(prefer) else matches[0].key
            self.table.selection_set(key)
            self.table.focus(key)
            self.table.see(key)
        self.select()

    def select(self, _event=None):
        if self.closed or self.busy:
            return
        selection = self.table.selection()
        m = cat.BY_KEY.get(selection[0]) if selection else None
        if m is not None and m is self.model:
            return
        self.cancel()
        self.part = 0
        self.model = m
        self.busy = True
        try:
            routes = m.routes if m else ()
            self.selector.configure(values=routes)
            self.route.set(self.category.get() if self.category.get() in routes else routes[0] if routes else "")
            self.count.set("1")
            self.outcome.set(cat.REPORTS[0])
            self.status.configure(text=m.status if m else "Aucun résultat",
                                  fg=LIVE if routes else GOLD)
            self.title.configure(text=m.title if m else "Essaie un nom plus court")
            self.proof.configure(text=m.proof if m else "Efface les filtres pour revoir les modèles disponibles.")
            self.note.configure(text=m.note if m else "")
            self.selector.configure(state="readonly" if len(routes) > 1 else "disabled")
            self.universe.configure(state="normal" if routes else "disabled")
            single = self.chain and self.chain.status == cat.CHAIN
            self.amount.configure(state="normal" if m and m.span > 1 and not single else "disabled")
            self.source.configure(state="normal" if m and m.source else "disabled")
            self.driver.configure(state="disabled")
            self.report.configure(state="normal" if m else "disabled")
            self.verdict.configure(state="readonly" if m else "disabled")
            self.go.configure(text="Choisir l’émetteur PixLite…" if m and m.status == cat.PAIRED
                              else "Choisir une sortie en amont…" if m and m.status == cat.CHAIN
                              else "Préparer la sortie…" if routes else "Sortie indisponible")
        finally:
            self.busy = False
        self.preview()
        if self.chain:
            self.say(f"En amont de {self.chain.title} · choisis le boîtier qui l’alimente. Effacer quitte ce filtre.", GOLD)
        else:
            self.say("Consultation locale. Préparer ouvre une configuration modifiable. L’armement reste séparé.")

    def sections(self):
        if not self.model:
            raise ValueError("Sélectionne un boîtier.")
        return cat.sections(self.model.key, self.route.get(), self.first.get(), self.count.get(),
                            downstream=self.chain)

    def proposed(self):
        lines = self.sections()
        if not 0 <= self.part < len(lines):
            raise ValueError("Vérifie la plage d’univers.")
        return lines[self.part]

    def select_part(self, _event=None):
        self.part = self.segment.current()
        self.preview()

    def preview(self, *_args):
        if self.busy or self.closed:
            return
        self.cancel()
        if _args:
            self.part = 0
        self.segment.pack_forget()
        m = self.model
        self.mapping.configure(state="disabled")
        if not m or not m.routes:
            downstream = m and m.status in (cat.CHAIN, cat.PAIRED)
            self.summary.configure(text="Choisis un émetteur de la liste filtrée." if m and m.status == cat.PAIRED
                                   else "Sélectionne d’abord une sortie physique DMX." if downstream
                                   else "Aucun réglage de sortie disponible." if m else "", fg=GOLD)
            self.go.configure(state="normal" if downstream else "disabled")
            return
        route = self.route.get()
        self.driver.configure(state="normal" if m.driver_for(route) else "disabled")
        if self.chain and self.chain.status == cat.CHAIN and m.output == "Pixels et AUX":
            self.status.configure(text=f"{m.status}   ·   AUX DMX   ·   1 U")
            self.proof.configure(text="Configure AUX en sortie DMX dans le PixLite. Vérifie l’univers de ce port.")
        elif route == cat.OLA:
            self.status.configure(text=cat.BRIDGE + "   ·   " + m.output)
            self.proof.configure(text="OLA doit être installé et configuré séparément. Pilote à confirmer sur ce matériel.")
        else:
            self.status.configure(text=f"{m.status}   ·   {m.output}   ·   {m.span} U maximum")
            self.proof.configure(text=m.proof)
        try:
            lines = self.sections()
        except ValueError as exc:
            self.summary.configure(text=str(exc), fg=ERROR)
            self.go.configure(state="disabled")
            return
        if not 0 <= self.part < len(lines):
            self.part = 0
        p = lines[self.part]
        if len(lines) > 1:
            labels = tuple(f"{i}/{len(lines)} · U{line.first}–{line.last}" for i, line in enumerate(lines, 1))
            self.segment.configure(values=labels)
            self.segment.current(self.part)
            self.segment.pack(side="left", padx=(0, 4), before=self.go)
        self.summary.configure(text=p.summary(), fg=GOLD)
        self.mapping.configure(state="normal")
        self.go.configure(state="normal")

    def prepare(self):
        if self.closed or self.draft or not self.model:
            return
        if self.model.status in (cat.CHAIN, cat.PAIRED):
            self.reset(self.model)
            return
        try:
            self.draft = Draft.start(self.desk, self.proposed())
            self.go.configure(state="disabled")
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.finish()

    def finish(self):
        self.timer = None
        if self.closed or self.draft is None:
            return
        request = self.draft
        try:
            result = request.apply(self.desk, self.proposed())
            if result is None:
                self.say("Lecture de l’état de la sortie…")
                self.timer = self.win.after(65, self.finish)
                return
            self.say(result, LIVE)
            request.panel.win.lift()
        except ValueError as exc:
            self.say(str(exc), ERROR)
            if not self.desk.closing:
                self.win.lift()
        finally:
            if self.timer is None:
                self.draft = None
                self.preview()

    def cancel(self):
        if self.timer is not None:
            self.win.after_cancel(self.timer)
        self.timer = self.draft = None

    def copy(self, kind):
        m = self.model
        if not m:
            return
        text = ""
        if kind == "report":
            text = cat.beta_note(m, self.outcome.get(), self.route.get(), self.version, sys.platform)
        elif kind == "mapping":
            try:
                parts = self.sections()
                text = "\n\n".join(wiring(p) for p in parts)
                if self.chain:
                    text = f"En aval · {self.chain.title}\n{self.chain.note}\n\n" + text
            except ValueError as exc:
                self.say(str(exc), ERROR)
                return
        elif kind == "source":
            text = m.source
        elif kind == "driver":
            text = m.driver_for(self.route.get())
        if text:
            try:
                self.win.clipboard_clear()
                self.win.clipboard_append(text)
            except tk.TclError:
                self.say("Presse-papiers indisponible.", ERROR)
                return
            self.say({"report": "Brouillon copié. Complète-le avant de le partager.",
                      "mapping": "Routage copié. Aucune sortie modifiée."}.get(kind, "Lien copié."), LIVE)

    def close(self, _event=None):
        if not self.closed:
            self.win.destroy()

    def destroyed(self, event):
        if event.widget is self.win:
            self.closed = True
            self.cancel()
            if self.desk.interface_picker is self:
                self.desk.interface_picker = None
