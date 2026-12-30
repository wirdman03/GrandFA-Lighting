"""Revue privée d'une série résolue. Aucun droit ni envoi côté invité."""
from dataclasses import dataclass
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

if __package__:
    from . import extensions as ext
    from .action_series import inspect_series
    from .gridview import BG, PANEL, INK, LIVE, GOLD, ERROR, DIM, _button, _row
else:
    import extensions as ext
    from action_series import inspect_series
    from gridview import BG, PANEL, INK, LIVE, GOLD, ERROR, DIM, _button, _row


@dataclass(frozen=True)
class Review:
    rows: tuple
    matches: bool | None
    differences: tuple[int, ...]


def review(series, proof=None):
    """Confronter les tableaux calculés par le moteur, jamais les seuls bouts de THRU."""
    proposed = {}
    if proof:
        if not proof.ids or len(set(proof.ids)) != len(proof.ids):
            raise ValueError("Choisir un aperçu de niveaux en aveugle.")
        for effect in proof.effects:
            key = effect.kind, effect.target
            if effect.kind not in ("SET", "ADJUST") or effect.spec == "OFF":
                raise ValueError("Le lot comporte un retrait. Cette série ne peut pas le représenter.")
            if key in proposed:
                raise ValueError("Le lot modifie deux fois la même couche. Comparaison ambiguë.")
            proposed[key] = dict(zip(proof.ids, effect.after.split(","), strict=True))

    rows, differences = [], []
    rank = 0
    for n, action in enumerate(series.flat.actions, 1):
        value, mismatch = "—", False
        if action[0] == "SELECT":
            ident = series.ids[rank]
            kind = f"Rang {rank+1}"
            if proof:
                if rank < len(proof.ids):
                    value = f"ID {proof.ids[rank]}"
                mismatch = rank >= len(proof.ids) or ident != proof.ids[rank]
                kind = "Ordre différent" if mismatch else "Même rang"
            rank += 1
        else:
            key = action[:2]
            kind = "Absolu" if key[0] == "SET" else "Relatif"
            if proof:
                value = proposed.get(key, {}).pop(ident, "—")
                mismatch = value != action[2]
                kind = ("Absent du lot" if value == "—" else
                        "Niveau différent" if mismatch else "Même niveau")
        if mismatch:
            differences.append(len(rows))
        rows.append((n, ident, series.lines[n-1], value, kind))

    if proof:
        for (verb, attr), levels in proposed.items():
            for ident, value in levels.items():
                differences.append(len(rows))
                rows.append(("—", ident, f"—    ({verb} {attr})", value, "Uniquement dans le lot"))
    return Review(tuple(rows), not differences if proof else None, tuple(differences))


def _text(parent, text="", color=INK, size=14, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w", justify="left",
                    font=("Helvetica", -size, "bold"), **kw)


def _enabled(button, condition):
    button.state(["!disabled" if condition else "disabled"])


def _selection(page):
    ids = ", ".join(map(str, page.ids))
    if page.selection > len(page.ids):
        ids += "…"
    return f"{page.selection} ID" + (f"   ·   {ids}" if ids else "")


class SeriesReview:
    """Soit revue locale vers un brouillon, soit comparaison avec un lot aveugle."""

    def __init__(self, owner):
        self.owner = owner
        self.desk = owner.desk
        self.origin = owner.origin
        self.snapshot = owner.snapshot
        self.epoch = owner.epoch
        self.proof = owner.proof
        self.selection = self._selection()
        self.closed = self.busy = False
        self.series = self.result = self.raw = self.path = None
        self.editor = self.prepared = self.waiting = None
        self.win = w = tk.Toplevel(owner.win, bg=BG, padx=14, pady=12)
        w.geometry("866x574")
        w.minsize(794, 540)
        w.title("GrandFA   /   Travail partagé   ·   Série locale")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", self.close)
        w.bind("<Destroy>", self._destroyed, add="+")
        self._build()
        self._clear()
        self._enable()

    def _build(self):
        row = _row(self.win, 0)
        self.load_button = _button(row, "Ouvrir le fichier…", self.load)
        caption = "Comparer au lot aveugle" if self.proof else "Série reçue   /   Fichier local"
        _text(row, caption, LIVE, 17).pack(side="left", padx=12)
        context = (f"Session {self.snapshot.session}" if self.snapshot.opened else "Session fermée")
        self.context = _text(self.win, f"{context}   ·   Révision {self.snapshot.revision}", DIM)
        self.context.pack(fill="x", pady=(6, 0))
        if self.proof:
            p = self.proof.proposal
            note = f"Lot {p.ident}   ·   Poste {p.station}   ·   Attribution {p.generation}"
        else:
            note = "Le nom du fichier et le titre de la série ne prouvent pas qui l’a créée."
        _text(self.win, note, GOLD, 13).pack(fill="x", pady=(2, 6))
        tools = _row(self.win, 0)
        tools.pack_configure(side="bottom")
        self.close_button = _button(tools, "Fermer", self.close)
        if self.proof:
            self.jump_button = _button(tools, "Écart suivant", self.next_difference, True)
        else:
            self.prepare_button = _button(tools, "1   Lire l’atelier", self.prepare, True)
            self.stage_button = _button(tools, "2   Au brouillon…", self.stage, True)
        self.note = _text(self.win, width=1, height=3, wraplength=728)
        self.note.pack(side="bottom", fill="x", pady=4)
        self.scope = _text(self.win, color=GOLD, width=1, height=2, wraplength=728, size=13)
        self.scope.pack(side="bottom", fill="x", pady=(5, 0))
        self.title = _text(self.win, color=INK, width=1, height=2, wraplength=728)
        self.title.pack(fill="x")
        self.summary = _text(self.win, color=LIVE, width=1)
        self.summary.pack(fill="x", pady=(0, 6))
        box = tk.Frame(self.win, bg=PANEL)
        box.pack(fill="both", expand=True)
        columns = ("N°", "ID", "Commande du fichier", "Lot proposé", "Lecture")
        tree = self.table = ttk.Treeview(box, columns=columns, height=4, show="headings",
                                         selectmode="browse", style="Collab.Treeview")
        for name, width in zip(columns, (50, 74, 242, 116, 193)):
            tree.heading(name, text=name)
            tree.column(name, width=width, minwidth=36,
                        anchor="w" if name == columns[2] else "center")
        if not self.proof:
            tree.configure(displaycolumns=columns[:3]+columns[4:])
        scroll = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        tree.tag_configure("id", foreground=LIVE)
        tree.tag_configure("diff", foreground=GOLD)

    def _selection(self):
        return self.owner.table.selection(), self.owner.members.selection()

    def _current(self):
        o = self.owner
        return (not self.closed and not o.closed and not getattr(self.desk, "lost", False)
                and self.desk.collaboration is o and o.series_review is self and o.origin is self.origin
                and o.snapshot is self.snapshot and o.epoch == self.epoch and o._ready()
                and o.proof is self.proof and (not self.proof or o._approved())
                and self._selection() == self.selection)

    def _enable(self):
        if self.closed:
            return
        _enabled(self.load_button, not self.busy)
        if self.proof:
            _enabled(self.jump_button, not self.busy and self.result and self.result.differences)
        else:
            _enabled(self.prepare_button, not self.busy and self.series and not self.waiting)
            _enabled(self.stage_button, not self.busy and self.prepared)

    def _note(self, text, color=DIM):
        if not self.closed:
            self.note.configure(text=text, fg=color)

    def _unprepare(self):
        self.editor = self.waiting = self.prepared = None
        self.scope.configure(text="")

    def _clear(self):
        self._unprepare()
        self.series = self.result = self.raw = self.path = None
        self.title.configure(text="Aucune série chargée")
        self.summary.configure(text="SELECT avec un ID, puis SET ou ADJUST. De 1 à 32 ID distincts.")
        self.table.delete(*self.table.get_children())
        self._note("Ouvrir un export JSON sans paramètre. La lecture du fichier reste sur le poste maître.")

    def load(self, path=None):
        if self.busy or not self._current():
            return
        self._clear()
        self.busy = True
        self._enable()
        try:
            if path is None:
                path = filedialog.askopenfilename(parent=self.win, title="Série locale résolue",
                                                  filetypes=(("Série GrandFA", "*.json"),))
            if not path or not self._current():
                return
            raw = ext.read_document(path, ext.MAX_DOCUMENT)
            series = inspect_series(ext.loads(raw))
            comparison = review(series, self.proof)
            if not self._current():
                return
            self.series, self.result = series, comparison
            self.path, self.raw = path, raw
            self.title.configure(text=f"Fichier local    ·    {series.flat.name}")
            self.summary.configure(text=f"{len(series.ids)} ID    ·    {len(series.keys)} couche(s) par ID"
                                   f"    ·    {len(series.lines)} actions    ·    {series.size} octets")
            for i, row in enumerate(comparison.rows):
                tag = "diff" if i in comparison.differences else "id" if row[2].startswith("SELECT ") else ""
                self.table.insert("", "end", iid=str(i), values=row, tags=(tag,) if tag else ())
            if self.proof:
                self.scope.configure(text="Le lot conserve la grille aveugle. Une application locale de la série "
                                          f"changerait la sélection et laisserait l’ID {series.ids[-1]} sélectionné.")
                if comparison.matches:
                    self._note("Ordre des ID et niveaux concordants. Fermer pour retrouver la décision sur "
                               "le lot. Cette comparaison n’établit pas la provenance du fichier.", LIVE)
                else:
                    self.next_difference()
                    self._note(f"{len(comparison.differences)} ligne(s) en écart. La fermeture écartera "
                               "l’aperçu. La proposition restera en attente d’une nouvelle revue.", GOLD)
            else:
                self.scope.configure(text=f"Une application remplacera la sélection jusqu’à l’ID {series.ids[-1]}. "
                                          "Une valeur manuelle peut remplacer une liaison ou un effet.")
                self._note("Fichier local uniquement. Lire l’atelier pour connaître le mode et la sélection. "
                           "Seul le moteur pourra ensuite vérifier les appareils et les attributs.", LIVE)
        except (OSError, tk.TclError):
            self._note("Fichier local indisponible ou lecture interrompue.", ERROR)
        except ValueError as exc:
            self._note(f"Série refusée. {exc}", ERROR)
        finally:
            self.busy = False
            self._enable()

    def next_difference(self):
        if not self.result or not self.result.differences:
            return
        selected = self.table.selection()
        index = int(selected[0]) if selected else -1
        choices = self.result.differences
        row = str(next((i for i in choices if i > index), choices[0]))
        self.table.selection_set(row)
        self.table.see(row)

    def prepare(self):
        if self.proof or self.busy or not self.series or self.waiting or not self._current():
            return
        self._unprepare()
        try:
            e = self.desk.action_editor
            before = None
            if e is None:
                self.desk.open_action_editor()
                e = self.desk.action_editor
            else:
                before = e.receiving_draft()
                e.refresh()
            self.win.lift()
            if not e or not e._current() or not e.pending or e.pending.kind != "VIEW":
                raise ValueError("Aucune demande de lecture de l’atelier. Vérifier la liaison.")
            self.editor = e
            self.waiting = e.pending, e.epoch, before
            self._note("Lecture de la sélection de l’atelier…", DIM)
        except ValueError as exc:
            self._note(str(exc), GOLD)
        self._enable()

    def _verify_editor(self, epoch, before, page):
        e = self.editor
        if (not self._current() or e is None or e is not self.desk.action_editor
                or not e._current() or e.epoch != epoch or e.page is not page or page is None
                or page.revision != self.snapshot.revision or e.receiving_draft() != before):
            raise ValueError("Atelier, sélection ou révision modifiés. Actualiser Travail partagé et relire l’atelier.")

    def refresh_context(self):
        if self.closed:
            return
        if not self._current():
            self.close()
            return
        if self.busy or self.proof or self.editor is None:
            return
        e = self.editor
        try:
            if self.waiting:
                request, epoch, before = self.waiting
                if e.pending is request and e is self.desk.action_editor:
                    return
                self._verify_editor(epoch, before, e.page)
                self.waiting = None
                self.prepared = epoch, before, e.page
                mode = "AVEUGLE" if e.page.blind else "DIRECT"
                self.scope.configure(text=f"{mode}    ·    Sélection actuelle    ·    {_selection(e.page)}")
                self._note(f"Le brouillon recevra les {len(self.series.lines)} lignes. Seule une application "
                           f"ultérieure modifiera le programmeur et laissera l’ID {self.series.ids[-1]} sélectionné.",
                           GOLD)
            elif self.prepared:
                self._verify_editor(*self.prepared)
        except ValueError as exc:
            self._unprepare()
            self._note(str(exc), GOLD)
        self._enable()

    def stage(self):
        if self.proof or self.busy or not self.prepared or not self._current():
            return
        ticket, editor = self.prepared, self.editor
        epoch, before, page = ticket
        path, raw, series = self.path, self.raw, self.series
        self.busy = True
        self._enable()
        try:
            self._verify_editor(epoch, before, page)
            mode = "Aveugle" if page.blind else "Direct"
            backup = ("Le brouillon précédent et son historique seront récupérables dans Variantes."
                      if before else "L’atelier recevra la série comme brouillon.")
            question = (f"Copier les {len(self.series.lines)} lignes dans le brouillon du maître ?\n\n"
                        f"Révision {page.revision}   ·   {mode}   ·   {len(self.series.ids)} appareils\n"
                        f"Opération conservée   ·   {editor.mode.get()}\n{backup}\n\n"
                        "Aucune action envoyée. Une application ultérieure peut remplacer "
                        f"un effet ou un lien et laissera l’ID {self.series.ids[-1]} sélectionné.")
            approved = messagebox.askyesno("Préparer le brouillon local", question,
                                           default="no", icon="warning", parent=self.win)
            if self.closed:
                return
            if not approved:
                self._unprepare()
                self._note("Transfert annulé. Le brouillon est inchangé.")
                return
            # Une boîte native peut différer les notifications de Tk. Figer ensemble
            # la lecture de l’atelier, la fenêtre destinataire et les octets examinés.
            if self.prepared is not ticket or self.editor is not editor:
                raise ValueError("Destination modifiée. Relire l’atelier.")
            self._verify_editor(epoch, before, page)
            if (self.path != path or self.raw != raw or self.series is not series
                    or ext.read_document(path, ext.MAX_DOCUMENT) != raw
                    or inspect_series(ext.loads(raw)) != series):
                self._clear()
                raise ValueError("Fichier modifié. Rouvrir la série avant toute copie.")
            self._verify_editor(epoch, before, page)
            editor.receive_series(series, page, epoch, before)
            self.close()
        except (OSError, tk.TclError, ValueError) as exc:
            if not self.closed:
                self._unprepare()
                self._note(str(exc) if isinstance(exc, ValueError) else
                           "Confirmation interrompue ou fichier indisponible. Vérifier l’atelier.", ERROR)
        finally:
            self.busy = False
            self._enable()

    def _destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)

    def close(self, *_, destroy=True):
        if self.closed:
            return
        matched = self.proof and self.result and self.result.matches and self._current()
        self.closed = True
        o = self.owner
        if o.series_review is self:
            o.series_review = None
        if destroy:
            self.win.destroy()
        if not o.closed:
            if self.proof and o.proof is self.proof and not matched:
                o._forget()
                o._note("Comparaison incomplète ou en écart. Examiner de nouveau le lot avant toute décision.", GOLD)
            o._enable()
        self.editor = self.waiting = self.prepared = self.proof = self.origin = None
        self.path = self.raw = self.series = self.result = None
