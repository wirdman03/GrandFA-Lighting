"""Sélection, échange local et retrait de modes utilisateur. Aucune commande de patch."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

if __package__:
    from . import fixture_library as lib, patchbay as p, user_fixtures as user
else:
    import fixture_library as lib, patchbay as p, user_fixtures as user


FILES = (("Fiches GrandFA", "*.json"),)
IMPORTS = (("Fiches compatibles", ("*.json", "*.qxf", "*.QXF", "*.gdtf", "*.GDTF")),
           *FILES, ("GDTF • Modes simples", ("*.gdtf", "*.GDTF")),
           ("QLC+ • QXF", ("*.qxf", "*.QXF")))
COLUMNS = (("pick", "Choix", 54), ("make", "Fabricant", 125), ("model", "Modèle", 156),
           ("mode", "Mode", 128), ("span", "DMX", 52), ("state", "État", 106))
BUTTONS = (("reload", "Relire"), ("import", "Importer…"), ("export", "Exporter…"),
           ("delete", "Supprimer…"), ("close", "Fermer"))


def identity(entry):
    return "\n".join(f"{name}   {value}" for name, value in zip(user.TITLES, entry.fields))


class FixtureFiles:
    def __init__(self, owner, model=None, *, path=None):
        self.owner = owner
        self.library = user.Library(lib.builtins(), path=path)
        self.closed = self.busy = self.refreshing = False
        self.incoming = None
        self.rows = ()
        self.marked = set()
        self.win = tk.Toplevel(owner.win, bg=p.BG)
        self.win.title("GrandFA   /   Fiches utilisateur")
        self.win.minsize(680, 400)
        self.win.geometry(f"{min(940, max(680, self.win.winfo_screenwidth()-68))}x"
                          f"{min(580, max(400, self.win.winfo_screenheight()-116))}")
        self.win.bind("<Destroy>", self._destroy)
        self.win.bind("<Escape>", self.cancel)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        try:
            self.library.load()
        except (ValueError, OSError) as error:
            self.show()
            self.error(error)
        else:
            self.show((model,) if model and model.source == user.SOURCE else ())

    def _build(self):
        style = "LibraryFiles.TButton"
        ttk.Style(self.win).configure(style, font=("Helvetica", -13, "bold"), padding=(3, 5), width=-2)
        self.buttons = {}
        top = tk.Frame(self.win, bg=p.CAP, padx=8, pady=6)
        top.pack(fill="x")
        for key, label in (("none", "Aucune"), ("all", "Toutes"), ("new", "Nouvelles")):
            button = ttk.Button(top, text=label, command=lambda k=key: self.action(k), style=style)
            button.pack(side="right", padx=2)
            self.buttons[key] = button
        self.title = p.text(top, color=p.INK, size=-15, anchor="w")
        self.title.pack(fill="x", expand=True)
        foot = tk.Frame(self.win, bg=p.DARK, padx=5, pady=5)
        foot.pack(side="bottom", fill="x")
        for i, (key, label) in enumerate(BUTTONS):
            foot.columnconfigure(i, weight=1, uniform="action")
            button = ttk.Button(foot, text=label, command=lambda k=key: self.action(k), style=style)
            button.grid(row=0, column=i, padx=2, sticky="ew")
            self.buttons[key] = button
        self.hint = p.text(self.win, color=p.DIM, size=-13, wraplength=650, height=2,
                           justify="left", anchor="w")
        self.hint.pack(side="bottom", fill="x", padx=10, pady=5)
        detail = tk.Frame(self.win, bg=p.PANEL)
        detail.pack(side="bottom", fill="x", padx=8)
        self.detail = tk.Text(detail, height=4, width=1, padx=6, pady=4, bg=p.PANEL, fg=p.INK,
                              font=("Helvetica", -13), bd=0, wrap="char", state="disabled")
        bar = ttk.Scrollbar(detail, command=self.detail.yview)
        self.detail.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.detail.pack(fill="x")
        body = tk.Frame(self.win, bg=p.PANEL)
        body.pack(fill="both", expand=True, padx=8, pady=6)
        self.tree = p.table(body, COLUMNS, selectmode="extended", height=6)
        self.tree.tag_configure("blocked", foreground=p.ERROR)
        self.tree.bind("<Button-1>", self.toggle)
        self.tree.bind("<<TreeviewSelect>>", self.controls)

    def close(self):
        if not self.closed:
            self.win.destroy()

    def _destroy(self, event):
        if event.widget is self.win:
            self.closed = True
            if self.owner.files is self:
                self.owner.files = None

    def cancel(self, _event):
        if self.incoming:
            self.action("reload")
        else:
            self.close()
        return "break"

    def invalidate(self):
        if not self.refreshing and not self.closed:
            self.library.ready = False
            self.incoming = None
            self.show()
            self.error(ValueError(user.CHANGED))

    def refresh(self):
        self.refreshing = True
        try:
            self.owner.desk.refresh_fixture_library()
        finally:
            self.refreshing = False

    def toggle(self, event):
        if self.tree.identify_column(event.x) == "#1" and (item := self.tree.identify_row(event.y)):
            self.tree.focus(item)
            self.tree.selection_toggle(item)
            return "break"

    def selected(self):
        return tuple(self.rows[i] for i in sorted(map(int, self.tree.selection())))

    def show(self, checked=(), message=""):
        self.tree.delete(*self.tree.get_children())
        self.marked = set()
        self.rows = self.incoming.entries if self.incoming else self.library.entries if self.library.ready else ()
        self.buttons["reload"].configure(text="Retour" if self.incoming else "Relire")
        self.buttons["import"].configure(text="Ajouter…" if self.incoming else "Importer…")
        checked = set(checked)
        selection = []
        for i, entry in enumerate(self.rows):
            blocked = self.incoming and entry in self.incoming.conflicts
            state = "Existant" if blocked else "Nouveau" if self.incoming else "Utilisateur"
            self.tree.insert("", "end", iid=str(i), values=("", *entry.fields, entry.span, state),
                             tags=("blocked",) if blocked else ())
            if entry in checked:
                selection.append(str(i))
        if selection:
            self.tree.selection_set(selection)
            self.tree.focus(selection[0])
            self.tree.see(selection[0])
        if self.incoming:
            message = ("Des modes existent déjà. Décoche-les ou choisis Nouvelles." if self.incoming.conflicts
                       else "Vérifie les canaux puis choisis Ajouter pour importer les fiches cochées.")
            if self.incoming.skipped:
                message = (f"{self.incoming.format_name} · {len(self.incoming.skipped)} mode(s) écarté(s). "
                           "Détails ci-dessus. Seuls les modes cochés seront ajoutés.")
        elif not message:
            message = ("Touche la colonne Choix pour cocher plusieurs fiches. Le patch ne change pas."
                       if self.rows else "Aucune fiche utilisateur. Importe un fichier ou utilise New dans Library.")
        self.hint.configure(text=message, fg=p.DIM)
        self.controls()

    def controls(self, _event=None):
        if self.closed:
            return
        incoming = self.incoming
        chosen = self.selected()
        marked = set(self.tree.selection())
        for item in self.marked ^ marked:
            self.tree.set(item, "pick", "✓" if item in marked else "")
        self.marked = marked
        name = "Aperçu d’import" if incoming else "Fiches utilisateur"
        self.title.configure(text=f"{name}    {len(chosen)} / {len(self.rows)}")
        active = {"all": bool(self.rows), "none": bool(chosen),
                  "new": incoming and len(incoming.conflicts) < len(self.rows),
                  "import": self.library.ready and (not incoming or
                            chosen and not incoming.conflicts.intersection(chosen)),
                  "delete": not incoming and len(chosen) == 1,
                  "export": not incoming and bool(chosen)}
        for key, enabled in active.items():
            self.buttons[key].configure(state="normal" if enabled else "disabled")
        detail = ""
        if chosen:
            focus = self.tree.focus()
            row = self.rows[int(focus)] if focus in marked else chosen[0]
            detail = (f"{identity(row)}   ·   {p.description(row.token)}\n{row.token}"
                      + (f"\n{row.note}" if row.note else ""))
        if incoming and incoming.skipped:
            detail += f"\nModes {incoming.format_name} écartés\n" + "\n".join(
                f"{name} — {reason}" for name, reason in incoming.skipped)
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", detail)
        self.detail.configure(state="disabled")

    def error(self, error):
        if isinstance(error, FileExistsError):
            text = "Cette destination existe déjà. Choisis un nouveau nom de fichier."
        elif isinstance(error, ValueError):
            text = str(error)
        else:
            text = "Opération non confirmée. Vérifie l’accès au fichier puis choisis Relire."
        self.hint.configure(text=text, fg=p.ERROR)
        self.controls()

    def check(self, before=None):
        owner = self.owner
        surface = getattr(owner.desk, "surface", None)
        if (self.closed or owner.closed or owner.files is not self or owner.current
                or getattr(owner.desk, "fixture_add", owner) is not owner
                or owner.field != "filter" or owner.job.plan or getattr(owner.desk, "closing", False)):
            raise ValueError("Rouvre les fiches depuis Library.")
        if surface and surface.guard.active:
            raise ValueError("Déverrouille le pupitre avant de continuer.")
        if before is not None and (not self.library.ready or self.selected() != before):
            raise ValueError("Sélection ou bibliothèque modifiée. Vérifie les fiches et recommence.")

    def action(self, key):
        if self.closed or self.busy:
            return
        if key == "close":
            self.close()
            return
        self.busy = True
        try:
            self.check()
            if key == "reload":
                if self.incoming:
                    self.incoming = None
                    self.show()
                else:
                    self.library.load()
                    self.show()
                    self.refresh()
            elif key in ("all", "none", "new"):
                self.tree.selection_set([str(i) for i, row in enumerate(self.rows)
                                         if key == "all" or key == "new" and self.incoming
                                         and row not in self.incoming.conflicts])
                self.controls()
            elif self.library.ready:
                self.transfer(key, self.selected())
        except (ValueError, OSError, tk.TclError) as error:
            if not self.closed:
                if not self.library.ready:
                    self.incoming = None
                    self.show()
                self.error(error)
        finally:
            self.busy = False

    def transfer(self, key, chosen):
        # Each native dialog runs a nested event loop. Keep the original
        # selection and check both the owner and the library again afterwards.
        if key == "import" and not self.incoming:
            path = filedialog.askopenfilename(parent=self.win, title="Importer des fiches", filetypes=IMPORTS)
            if path:
                self.check(chosen)
                self.incoming = self.library.preview_import(path)
                self.show(self.incoming.entries)
        elif key == "import" and chosen:
            if self.incoming.conflicts.intersection(chosen):
                raise ValueError("Décoche les modes existants ou choisis Nouvelles.")
            text = identity(chosen[0]) if len(chosen) == 1 else f"{len(chosen)} fiches cochées"
            if messagebox.askyesno("Ajouter à la bibliothèque utilisateur",
                                   f"Importer cette sélection ?\n\n{text}\n\nAucune fiche ne sera remplacée.",
                                   parent=self.win, default="no"):
                self.check(chosen)
                added = self.library.import_profiles(self.incoming, chosen)
                self.incoming = None
                self.show(added, f"Import terminé · {len(added)} fiche(s). Patch inchangé.")
                self.refresh()
        elif key == "export" and chosen and not self.incoming:
            path = filedialog.asksaveasfilename(parent=self.win, title="Exporter dans un nouveau fichier",
                                                initialfile="Fiches-GrandFA.json", defaultextension=".json",
                                                filetypes=FILES)
            if path:
                self.check(chosen)
                self.library.export_profiles(path, chosen)
                self.hint.configure(text=f"Export vérifié · {len(chosen)} fiche(s).", fg=p.ACCENT)
        elif key == "delete" and len(chosen) == 1 and not self.incoming:
            row, = chosen
            text = (f"Supprimer cette fiche de la bibliothèque utilisateur ?\n\n{identity(row)}\n"
                    f"{p.description(row.token)}\n\nLes autres modes et les spectacles restent inchangés.")
            if messagebox.askyesno("Supprimer une fiche", text, parent=self.win, icon="warning", default="no"):
                self.check(chosen)
                self.library.delete(row)
                self.show(message="Fiche supprimée. Aucun appareil retiré du patch.")
                self.refresh()
