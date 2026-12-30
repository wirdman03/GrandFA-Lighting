"""Assembler une série dans le brouillon local de l’atelier de macros."""
import tkinter as tk
from tkinter import ttk

if __package__:
    from .action_series import compose
    from .gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR,
                           _button, _field, _label, _row, watch_write)
else:
    from action_series import compose
    from gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR,
                          _button, _field, _label, _row, watch_write)


def _permit(widget, enabled):
    widget.state(["!disabled" if enabled else "disabled"])


def _rows(book, plan):
    """Les indices et les lignes proviennent d’une composition déjà validée."""
    chosen = tuple(map(int, plan.order.split())) or tuple(range(1, len(book.items) + 1))
    width = len(book.model.actions)
    for rank, ident in enumerate(plan.ids):
        if not plan.steps:
            number = chosen[rank]
        elif rank == 0:
            number = chosen[0]
        elif rank == len(plan.ids)-1:
            number = chosen[-1]
        else:
            number = None
        label = (f"n° {number}   ·   {book.items[number-1].name}" if number else "Interpolation")
        title = f"{rank+1:02}    ID {ident}    ·    {label}"
        yield title, "\n".join(plan.lines[rank*width:(rank+1)*width]), LIVE if number else DIM


def _impact(plan):
    return (f"À l’exécution, le dernier ID sélectionné sera {plan.ids[-1]}. "
            "Sur chaque couche écrite, la valeur manuelle remplace le lien au preset.")


class SeriesTab:
    def __init__(self, dialog, preview):
        self.dialog = dialog
        self.book = self.plan = None
        self.syncing = False
        self.frame = frame = tk.Frame(dialog.sections, bg=BG)
        dialog.sections.add(frame, text="Série")
        self.order = tk.StringVar(frame)
        self.steps = tk.StringVar(frame)

        left, right = [tk.Frame(frame, bg=PANEL, padx=9, pady=7) for _ in range(2)]
        left.pack(side="left", fill="y", padx=(0, 9))
        right.pack(side="left", fill="both", expand=True)
        self.title = _label(left, size=14, width=1, anchor="w")
        self.title.pack(fill="x")
        group = tk.Frame(left, bg=FIELD)
        group.pack(fill="both", expand=True, pady=(6, 2))
        self.listing = listing = tk.Listbox(group, bg=FIELD, fg=INK, selectbackground=LIVE,
            selectforeground=BG, width=23, height=3, highlightthickness=0, borderwidth=0,
            exportselection=False, activestyle="none", font=("Helvetica", 14))
        vertical = ttk.Scrollbar(group, orient="vertical", command=listing.yview)
        horizontal = ttk.Scrollbar(group, orient="horizontal", command=listing.xview)
        listing.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        vertical.pack(side="right", fill="y")
        listing.pack(fill="both", expand=True)
        tools = _row(left)
        self.append_button = _button(tools, "Ajouter le n°", self.append, True)
        self.all_button = _button(tools, "Toutes", self.reset, True)
        row = _row(left)
        _label(row, "Ordre").pack(side="left", padx=(0, 6))
        self.order_entry = _field(row, self.order, 12, stretch=True)
        _label(left, "Vide = toutes. Exemple 2 1", color=DIM, size=12).pack(anchor="w")
        row = _row(left)
        _label(row, "Dégradé").pack(side="left", padx=(0, 6))
        self.steps_entry = _field(row, self.steps, 4, stretch=True)
        _label(row, "appareils", color=DIM, size=12).pack(side="left")
        _label(left, "Vide = sans interpolation", color=DIM, size=12).pack(anchor="w")
        self.summary = _label(right, width=1, anchor="w", size=13)
        self.summary.pack(fill="x", pady=(0, 4))
        tools = _row(right, 0)
        tools.pack_configure(side="bottom", pady=(3, 0))
        self.restore_button = _button(tools, "Retrouver le modèle…", self.restore, True)
        self.stage_button = _button(tools, "Au brouillon…", self.stage, True)
        self.warning = _label(right, size=12, width=1, height=3, wraplength=380,
                              anchor="w", justify="left", color=GOLD)
        self.warning.pack(side="bottom", fill="x")
        self.warning.bind("<Configure>", lambda e: self.warning.configure(wraplength=max(1, e.width-6)))
        self.preview = preview(right, compact=True)
        self._sources(dialog.editor.variants)
        for value in (self.order, self.steps):
            watch_write(frame, value, self._edit)

    def active(self):
        d = self.dialog
        return not d.closed and d.sections.select() == str(self.frame)

    def _edit(self, *_):
        if self.syncing or self.dialog.closed:
            return
        # Un aller-retour dans un champ pendant le dialogue invalide le consentement.
        if self.dialog.busy:
            self.dialog.generation += 1
        elif self.active():
            self.dialog.render()

    def append(self):
        if not self.active() or not self.dialog._ready() or not self.book:
            return
        selected = self.listing.curselection()
        if selected:
            self.order.set((self.order.get().rstrip(" ") + " " + str(selected[0]+1)).lstrip(" "))
            self.order_entry.xview_moveto(1)

    def reset(self):
        if self.active() and self.dialog._ready():
            self._reset_fields()
            self.dialog.render()

    def _reset_fields(self):
        self.syncing = True
        try:
            self.order.set("")
            self.steps.set("")
        finally:
            self.syncing = False

    def _sources(self, book):
        if book is self.book:
            return
        self.book = book
        # La même position peut désigner une autre variante après un retrait.
        self._reset_fields()
        self.listing.delete(0, "end")
        if book and book.items:
            self.listing.insert("end", *(f"{i:2}    {v.name}" for i, v in enumerate(book.items, 1)))
            self.listing.selection_set(0)
            self.listing.activate(0)
            self.listing.see(0)
            self.listing.xview_moveto(0)

    def _compose(self):
        e = self.dialog.editor
        if not self.book or not self.book.items:
            raise ValueError("Ajouter des variantes dans le premier onglet, puis revenir à Série.")
        if self.book is not e.variants or e._model() != self.book.model:
            raise ValueError("Le modèle lié diffère du brouillon. Rétablir la même définition.")
        return compose(self.book, self.order.get(), self.steps.get())

    def render(self):
        d = self.dialog
        e = d.editor
        source = e.series_source
        self.plan = None
        self._sources(e.variants)
        book = self.book
        usable = not (e.pending or e.confirming or e.desk.closing or e.closed)
        self.title.configure(text=f"Variantes   ·   {len(book.items) if book else 0}")
        for control in (self.order_entry, self.steps_entry, self.append_button, self.all_button):
            _permit(control, book and book.items and not source)
        _permit(self.stage_button, False)
        _permit(self.restore_button, source and usable)
        if source:
            d.link.configure(text=f"Modèle conservé   ·   {source.model.name}", fg=LIVE)
            self.summary.configure(text=f"Modèle initial   ·   {len(source.model.actions)} lignes"
                                        f"   ·   {len(source.model.parameters)} paramètres", fg=INK)
            self.preview.show([("Définition conservée", source.model.source, LIVE),
                               ("Restauration locale", "Les valeurs, le mode et l’historique du modèle "
                                "seront rétablis. Le numéro de macro reste inchangé.", DIM)])
            self.warning.configure(text="Retrouver le modèle remplace le brouillon actuel, y compris ses modifications.")
            d._note("Exporter d’abord la série depuis l’atelier si nécessaire. "
                    "La collection de variantes reste inchangée.", GOLD)
            return
        d.link.configure(text=f"Collection   ·   {book.model.name}" if book else "Aucune collection", fg=INK)
        self.warning.configure(text="Dégradé entre deux numéros de variantes. "
                                    "De 2 à 32 appareils, extrémités comprises.")
        try:
            plan = self._compose()
        except ValueError as exc:
            self.summary.configure(text="Série à préparer", fg=GOLD)
            self.preview.show([("À vérifier", str(exc), ERROR if book else GOLD),
                               ("Modèle attendu", "SELECT et un ID, puis SET ou ADJUST "
                                "avec un attribut fixe et une valeur entière.", DIM),
                               ("Ordre des variantes", "Saisir les numéros séparés par des espaces "
                                "ou sélectionner un nom et utiliser « Ajouter le n° ».", DIM)])
            d._note("Aucune commande préparée. Les variantes et le brouillon restent inchangés.", DIM)
            return
        self.plan = plan
        self.summary.configure(text=f"{len(plan.ids)} ID   ·   {len(plan.lines)}/64 lignes"
                                    f"   ·   {plan.size}/4 096 octets", fg=LIVE)
        self.preview.show(_rows(book, plan))
        self.warning.configure(text=_impact(plan))
        if not e._uses_draft():
            d._note("Choisir une opération sur le brouillon dans l’atelier pour y transférer la série.", GOLD)
        elif not usable:
            d._note("Une opération est en cours. Revoir la série après sa fin.", GOLD)
        else:
            d._note("Seules les variantes mémorisées servent au calcul. Pour un dégradé, choisir deux "
                    "numéros et 2 à 32 appareils. Aucune sortie avant confirmation dans l’atelier.")
            _permit(self.stage_button, True)

    def _ready(self):
        d = self.dialog
        e = d.editor
        return self.active() and d._ready() and not (e.pending or e.confirming or e.desk.closing)

    def _transfer(self, plan, source, book):
        d = self.dialog
        e = d.editor
        if not self._ready():
            return
        d.busy = True
        try:
            if source is not e.series_source or book is not e.variants:
                raise ValueError("Source modifiée. Reprendre la comparaison.")
            if source is not None:
                e._restore_series(d)
            else:
                if not e._uses_draft() or plan is not self.plan or plan != self._compose():
                    raise ValueError("Série modifiée. Reprendre la comparaison.")
                e._stage_series(d, book, plan)
        except ValueError as exc:
            d.render()
            d._note(str(exc), ERROR)
            return
        finally:
            d.busy = False
        d.close()

    def stage(self):
        d = self.dialog
        e = d.editor
        plan, book = self.plan, self.book
        if not (self._ready() and plan and e._uses_draft() and e.series_source is None):
            return
        if d._confirm("Préparer la série", f"Remplacer le brouillon par {len(plan.lines)} lignes "
                      f"pour {len(plan.ids)} ID ?\n\nLe modèle et ses valeurs actuelles "
                      "seront conservés en mémoire. Seules les variantes alimentent la série.\n\n"
                      + _impact(plan) + "\nAucune sortie avant confirmation dans l’atelier."):
            self._transfer(plan, None, book)

    def restore(self):
        d = self.dialog
        source, book = d.editor.series_source, d.editor.variants
        if self._ready() and source and d._confirm("Retrouver le modèle",
                f"Retrouver « {source.model.name} » et son historique ?\n\n"
                "Le brouillon actuel et ses modifications seront remplacés. "
                "La collection reste inchangée. Aucune commande ne sera envoyée."):
            self._transfer(None, source, book)
