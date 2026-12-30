"""Review one existing fixture. Changes never implicitly add or move it."""
from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import fixture_edit, fixture_library as lib, patchbay as p, profiles
else:
    import fixture_edit
    import fixture_library as lib
    import patchbay as p
    import profiles


@dataclass(frozen=True)
class Change:
    revision: int
    before: p.Fixture
    target: lib.Model | None

    @property
    def operation(self):
        return "LIBMODE" if self.target else "FIXDELETE"

    @property
    def after(self):
        row = self.before
        if self.target:
            return self.target.item(row.name or f"Fixture {row.ident}", row.ident, row.universe, row.start)

    @property
    def rows(self):
        return (self.before,)

    def message(self, tag):
        if type(tag) is not int or not 1 <= tag <= lib.MAX:
            raise ValueError("Numéro de demande invalide.")
        item = lib._packet(self.after, self.target) if self.target else str(self.before.ident)
        return f"PATCHEDIT {self.revision} {tag} {self.operation} {item}"

    def channels(self):
        old, new = dict(self.before.channels()), dict(self.after.channels()) if self.after else {}
        for slot in sorted(old.keys() | new.keys()):
            name = lambda slots: (slots[slot] or "Réservé") if slot in slots else "—"
            status = ("Libéré" if slot not in new else "Ajouté" if slot not in old
                      else "Affectation" if old[slot] != new[slot] else "=")
            yield f"{self.before.universe}.{slot:03d}", name(old), name(new), status

    def summary(self):
        if not self.target:
            return (f"Supprimer le FID {self.before.ident} du spectacle libère {p.location(self.before)}. "
                    "Sa position, ses niveaux fixes et sa sélection seront retirés. "
                    "La bibliothèque est conservée. Les liens incompatibles bloquent la suppression.")
        old, new = profiles.parse(self.before.token), profiles.parse(self.target.token)
        source = lambda m: "physique" if "DIM" in m else "virtuel" if profiles.ADDITIVE.intersection(m) else "absent"
        text = f"FID et adresse conservés. DIM {source(old)} → {source(new)}."
        if source(old) != source(new):
            text += (" Sans niveau explicite, le gradateur virtuel est ouvert par défaut."
                     if source(new) == "virtuel" else " Sans niveau explicite, le gradateur physique est à zéro.")
        return text + " Vérifie le mode sur le projecteur et les niveaux avant de réarmer."


def prepare(book, fixture, revision, model):
    scan = book.scan
    fid = fixture.ident
    if (not scan.scene_done or scan.revision != revision or type(revision) is not int
            or not 0 <= revision < lib.MAX or scan.fixtures.get(fid) != fixture):
        raise ValueError("Le patch a changé. Referme cet aperçu puis sélectionne de nouveau le projecteur.")
    if fid in scan.sections or fid in scan.cells:
        raise ValueError("Cette partie appartient à un appareil composé. Aucune modification isolée.")
    change = Change(revision, fixture, model)
    if model:
        if fid in scan.imported:
            raise ValueError("Cette fiche dépend d’une scène importée. Utilise le plan d’import de la scène.")
        if not model.token or lib.catalog_index().get((model.fields, model.token)) != model:
            raise ValueError("Ce mode n’est plus disponible dans la bibliothèque. Choisis une fiche à jour.")
        if book.identities.get(fid) == model and fixture.token == model.token:
            raise ValueError("Ce mode est déjà affecté. Choisis un autre mode.")
        if change.after.end > 512:
            raise ValueError("Ce mode dépasserait le canal 512.")
        for other in scan.fixtures.values():
            if (other.ident != fid and other.universe == fixture.universe
                    and other.start <= change.after.end and other.end >= fixture.start):
                raise ValueError(f"Conflit à {p.location(other)} avec le FID {other.ident}.")
    change.message(1)
    return change


def title(model):
    return "  /  ".join((*model.fields, model.source))


class Review:
    """One frozen target survives selection changes. A reread must match it."""
    def __init__(self, desk, row, revision, *, delete=False, model=None):
        self.desk, self.row, self.revision = desk, row, revision
        self.delete, self.model = delete, model
        self.proposal = self.identity = None
        self.closed = False
        self.session = desk.proc
        self.variants = ()
        self.job = fixture_edit.PatchJob(desk, self.update, self.applied)
        self.win = tk.Toplevel(desk.root, bg=p.BG)
        self.win.title("GrandFA   /   Patch   /   " + ("Delete" if delete else "Mode"))
        self.win.geometry(f"{min(940,max(690,self.win.winfo_screenwidth()-64))}x"
                          f"{min(622,max(485,self.win.winfo_screenheight()-120))}")
        self.win.minsize(690,485)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroy)
        self.win.bind("<Escape>", lambda _: self.close())
        self._build()
        self.job.read()

    def _build(self):
        p.patch_styles(self.win)
        row = self.row
        head = tk.Frame(self.win, bg=p.CAP)
        head.pack(fill="x")
        op = "Delete" if self.delete else "Changer de mode"
        p.text(head, op, p.ERROR if self.delete else p.INK, -17).pack(side="left", padx=10, pady=8)
        p.text(head, p.location(row), p.ACCENT, -15).pack(side="right", padx=10)
        p.text(head, f"FID {row.ident}    {row.name}", p.INK, -15, anchor="w", width=1).pack(
            side="left", expand=True, fill="x")
        self.current = p.text(self.win, "Lecture du spectacle…", p.INK, -14, anchor="w", width=1)
        self.current.pack(fill="x", padx=10, pady=8)
        if not self.delete:
            line = tk.Frame(self.win, bg=p.PANEL, padx=7, pady=6)
            line.pack(fill="x")
            p.text(line, "Nouveau mode", p.ACCENT, -13).pack(side="left", padx=(0,8))
            self.browse = p.button(line, "Library…", self.library)
            self.browse.pack(side="right", padx=(8,0))
            self.modes = ttk.Combobox(line, state="readonly", width=1, style="Patch.TCombobox",
                                      font=("Helvetica",-14))
            self.modes.bind("<<ComboboxSelected>>", self.select)
            self.modes.pack(fill="x", expand=True, ipady=3)
        controls = tk.Frame(self.win, bg=p.PANEL, padx=6, pady=6)
        controls.pack(side="bottom", fill="x")
        self.confirm = ttk.Button(controls, text="Confirmer la suppression" if self.delete else "Confirmer le mode",
                                  style="Publish.Patch.TButton", command=self.commit, state="disabled")
        self.confirm.pack(side="right", ipady=5, ipadx=9)
        self.cancel = p.button(controls, "Annuler", self.close)
        self.cancel.pack(side="right", padx=6, ipady=5, ipadx=6)
        p.text(controls, "Sorties coupées requises   ·   Oops pour annuler", p.DIM, -12, width=1,
               anchor="w").pack(side="left", padx=5, fill="x", expand=True)
        self.hint = p.text(self.win, "", p.GOLD, -13, justify="left", anchor="w", width=1, height=4)
        self.hint.pack(side="bottom", fill="x", padx=10, pady=3)
        self.hint.bind("<Configure>", lambda e: self.hint.configure(wraplength=max(256,e.width-12)))
        frame = tk.Frame(self.win, bg=p.PANEL)
        frame.pack(fill="both", expand=True, padx=6, pady=(5,0))
        self.table = ttk.Treeview(frame, columns=("dmx","before","after","where"), show="headings",
                                  style="Patch.Treeview", selectmode="none", height=6)
        for key, name, width in (("dmx","Adresse DMX",118),("before","Mode actuel",166),
                                 ("after","Après validation",166),("where","Canal",126)):
            self.table.column(key, anchor="center", width=width, minwidth=92)
            self.table.heading(key, text=name)
        self.table.tag_configure("changed", foreground=p.ACCENT)
        self.table.tag_configure("released", foreground=p.COOL)
        scroll=ttk.Scrollbar(frame, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y")
        self.table.pack(fill="both",expand=True)

    def library(self):
        if self.closed or not self.job.valid() or self.job.plan:
            return
        self.desk.open_fixture_add(universe=self.row.universe, picker=self.choose,
                                   query=self.identity.manufacturer if self.identity else "")

    def choose(self, model):
        if self.closed or self.delete or self.job.plan or self.session is not self.desk.proc:
            return
        self.model = model
        self.update()
        self.win.lift()

    def select(self, _=None):
        i = self.modes.current()
        if 0 <= i < len(self.variants):
            self.choose(self.variants[i])

    def update(self):
        if self.closed:
            return
        j = self.job
        self.proposal = None
        self.confirm.state(["disabled"])
        self.cancel.state(["disabled" if j.plan else "!disabled"])
        if not self.delete:
            for control in (self.modes, self.browse):
                control.state(["!disabled" if j.ready() and not j.plan else "disabled"])
        if not j.ready():
            self.hint.configure(text=j.error or ("Application…" if j.plan else "Lecture en cours…"),
                                fg=p.ERROR if j.error else p.DIM)
            return
        book = j.book
        f = self.row
        # Classic PATCHVIEW carries a tag but no revision. Bind the preview
        # to the first complete SCENEGET that matches the exact displayed row.
        if self.revision is None:
            self.revision = book.scan.revision
        ident = self.identity = book.identities.get(f.ident)
        self.current.configure(text="Actuel    " + (title(ident) if ident else f.mode))
        self.table.delete(*self.table.get_children())
        if not self.delete:
            models = lib.variants().get(ident.key, ()) if ident else ()
            self.variants = tuple(m for m in models if m != ident)
            if self.model and self.model not in self.variants:
                self.variants = (self.model, *self.variants)
            self.modes.configure(values=[title(m) for m in self.variants])
            self.modes.set(title(self.model) if self.model else "Choisir un mode ou ouvrir Library…")
            if not self.model:
                self.hint.configure(text="Choisis le mode du projecteur. Library permet de chercher un autre modèle ou une fiche utilisateur.", fg=p.DIM)
                for slot, attr in f.channels():
                    self.table.insert("", "end", values=(f"{f.universe}.{slot:03d}",attr or "Réservé","—","—"))
                return
        try:
            change = prepare(book, f, self.revision, self.model)
        except (ValueError, KeyError) as exc:
            self.hint.configure(text=str(exc), fg=p.ERROR)
            return
        for line in change.channels():
            tags = () if line[3]=="=" else ("released",) if line[3]=="Libéré" else ("changed",)
            self.table.insert("", "end", values=line, tags=tags)
        self.hint.configure(text=change.summary(), fg=p.GOLD)
        self.proposal = change
        self.confirm.state(["!disabled"])

    def commit(self):
        plan = self.proposal
        if self.closed or not plan or self.job.plan:
            return
        if not self.job.valid() or self.session is not self.desk.proc:
            self.job.fail("Le spectacle ou le verrouillage a changé. Referme cet aperçu et relis le patch.")
            return
        # The library may have changed on disk in another desk after the preview.
        if plan.target:
            lib.reload_library()
        try:
            fresh = prepare(self.job.book, self.row, self.revision, self.model)
            if fresh != plan:
                raise ValueError("La proposition a changé. Relis le patch.")
        except (ValueError, KeyError) as exc:
            self.job.fail(str(exc))
            return
        self.job.submit(plan)

    def receive(self, msg):
        return self.job.receive(msg)

    def applied(self, plan):
        self.close()
        f = plan.before
        note = (f"FID {f.ident} supprimé du spectacle · {p.location(f)} libéré · bibliothèque conservée"
                if not plan.target else f"FID {f.ident} · {plan.target.mode} · {p.location(plan.after)}")
        self.desk.note(note)
        self.desk.dispatch("STATUS")

    def close(self):
        if not self.closed and not self.job.plan:
            self.win.destroy()
        return "break"

    def destroy(self, event):
        if event.widget is self.win:
            self.closed = True
            self.job.close()
            if self.desk.fixture_review is self:
                self.desk.fixture_review = None
