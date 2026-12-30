"""Jeux de valeurs locaux pour une définition exacte. Aucune commande moteur."""
from dataclasses import dataclass
from hashlib import sha256
import json
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import unicodedata

if __package__:
    from . import extensions as ext
    from .action_series_dialog import SeriesTab
    from .gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _field, _label, _row
else:
    import extensions as ext
    from action_series_dialog import SeriesTab
    from gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _field, _label, _row


FORMAT = "lanterne.action-variants"
MAX_DOCUMENT = 64 * 1024
MAX_VARIANTS = 32
CONFIRM_SECONDS = 60
MISMATCH = "Définition différente. Recharger le modèle lié avant de rappeler une variante."


def fingerprint(model):
    """Le JSON d'origine peut être indenté autrement. L'ordre des listes compte."""
    if type(model) is not ext.Extension or not model.parameters:
        raise ValueError("Utiliser un modèle valide avec au moins un paramètre.")
    # Reprendre le contrat de l'atelier, y compris son plafond d'export.
    doc = json.loads(ext.dumps(model))
    canonical = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def _name(value):
    if (type(value) is not str or not 1 <= len(value) <= 48 or not value.isprintable()
            or value.strip() != value):
        raise ValueError("Nom de variante de 1 à 48 caractères imprimables, sans marge.")
    return unicodedata.normalize("NFC", value.casefold())


def _values(model, values, *, document=False):
    if type(values) is not dict or values.keys() != {p.ident for p in model.parameters}:
        raise ValueError("Le jeu de paramètres est incomplet ou inattendu.")
    if document and any(type(values[p.ident]) is not type(p.default) for p in model.parameters):
        raise ValueError("Type de paramètre incorrect dans la variante.")
    return tuple(p.value(values[p.ident]) for p in model.parameters)


@dataclass(frozen=True)
class Variant:
    name: str
    values: tuple[int | str, ...]


@dataclass(frozen=True)
class Comparison:
    before: tuple[str, ...]
    after: tuple[str, ...]
    changed: tuple[int, ...]  # numéros de ligne à partir de 1
    parameters: tuple[tuple[ext.Parameter, int | str, int | str], ...]


@dataclass(frozen=True)
class Collection:
    """Immuable. Les jeux sont typés dans l'ordre des paramètres du modèle."""
    model: ext.Extension
    items: tuple[Variant, ...] = ()

    def __post_init__(self):
        fingerprint(self.model)
        if type(self.items) is not tuple or len(self.items) > MAX_VARIANTS:
            raise ValueError("Maximum de 32 variantes par collection.")
        names = set()
        for item in self.items:
            if (type(item) is not Variant or type(item.values) is not tuple
                    or len(item.values) != len(self.model.parameters)):
                raise ValueError("Variante mal formée.")
            key = _name(item.name)
            if key in names:
                raise ValueError("Ce nom de variante est déjà pris.")
            names.add(key)
            _values(self.model, self._mapping(item), document=True)

    def _mapping(self, item):
        return {p.ident: value for p, value in zip(self.model.parameters, item.values)}

    def _at(self, index):
        if type(index) is not int or not 0 <= index < len(self.items):
            raise ValueError("Choisir une variante dans la liste.")
        return self.items[index]

    def _require(self, model):
        if model != self.model:
            raise ValueError(MISMATCH)

    def add(self, model, name, values):
        self._require(model)
        item = Variant(name, _values(model, values))
        return Collection(model, self.items + (item,))

    def replace(self, model, index, values):
        self._require(model)
        item = Variant(self._at(index).name, _values(model, values))
        if item == self.items[index]:
            raise ValueError("Cette variante contient déjà ces valeurs.")
        return Collection(model, self.items[:index] + (item,) + self.items[index+1:])

    def remove(self, index):
        self._at(index)
        return Collection(self.model, self.items[:index] + self.items[index+1:])

    def values(self, model, index):
        self._require(model)
        return self._mapping(self._at(index))

    def compare(self, model, index, current):
        target = self.values(model, index)
        before, after = model.resolve(current), model.resolve(target)
        changed = tuple(i for i, (a, b) in enumerate(zip(before, after), 1) if a != b)
        parameters = tuple((p, p.value(current[p.ident]), target[p.ident]) for p in model.parameters)
        return Comparison(before, after, changed, parameters)


def dumps(collection):
    if type(collection) is not Collection or not collection.items:
        raise ValueError("Ajouter une variante avant d’exporter.")
    doc = dict(format=FORMAT, version=1, model=collection.model.name,
               fingerprint=fingerprint(collection.model),
               variants=[dict(name=v.name, values=collection._mapping(v)) for v in collection.items])
    raw = (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    if len(raw) > MAX_DOCUMENT:
        raise ValueError("Le fichier de variantes dépasse 64 Kio.")
    return raw


def loads(raw, model):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_DOCUMENT:
        raise ValueError("Fichier JSON de variantes attendu, de 1 à 65 536 octets.")
    try:
        text = raw.decode("utf-8-sig")
        ext._check_depth(text)
        doc = json.loads(text, object_pairs_hook=ext._unique, parse_int=ext.integer,
                         parse_float=ext._reject_number, parse_constant=ext._reject_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("JSON ou encodage UTF-8 incorrect.") from exc
    if (type(doc) is not dict or doc.keys() != {"format", "version", "model", "fingerprint", "variants"}
            or doc["format"] != FORMAT or type(doc["version"]) is not int or doc["version"] != 1):
        raise ValueError("Fichier lanterne.action-variants version 1 attendu.")
    if doc["fingerprint"] != fingerprint(model) or doc["model"] != model.name:
        raise ValueError(MISMATCH)
    rows = doc["variants"]
    if type(rows) is not list or not 1 <= len(rows) <= MAX_VARIANTS:
        raise ValueError("Une collection doit contenir de 1 à 32 variantes.")
    items = []
    for row in rows:
        if type(row) is not dict or row.keys() != {"name", "values"}:
            raise ValueError("Nom et valeurs de chaque variante attendus.")
        items.append(Variant(row["name"], _values(model, row["values"], document=True)))
    return Collection(model, tuple(items))


def read(path, model):
    return loads(ext.read_document(path, MAX_DOCUMENT), model)


def save_new(path, collection):
    data = dumps(collection)
    if loads(data, collection.model) != collection:
        raise ValueError("La relecture des variantes ne correspond pas à la collection.")
    ext.write_new(path, data)


def _enabled(widget, allowed):
    widget.state(["!disabled" if allowed else "disabled"])


class VariantDialog:
    """Le modèle et la collection appartiennent à l’atelier qui verrouille ses envois."""
    def __init__(self, editor, preview):
        self.editor = editor
        self.closed = self.busy = False
        self.context = self.diff = self.model = None
        self.index = None
        self.generation = 0
        self.win = win = tk.Toplevel(editor.win, bg=BG, padx=12, pady=10)
        win.title("GrandFA   /   Variantes de macros")
        win.geometry(f"{min(945, win.winfo_screenwidth()-44)}x{min(605, win.winfo_screenheight()-94)}")
        win.minsize(760, 495)
        win.transient(editor.win)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        self.name = tk.StringVar(win)
        self.all_lines = tk.BooleanVar(win, False)
        head = _row(win, 0)
        _label(head, "Variantes", size=18).pack(side="left", padx=(0, 12))
        self.status = _label(head, color=DIM, width=1, anchor="w")
        self.status.pack(side="left", expand=True, fill="x")
        self.files = tk.Frame(head, bg=BG)
        self.import_button = _button(self.files, "Importer…", self.load)
        self.export_button = _button(self.files, "Exporter les variantes…", self.export)
        self.model_button = _button(self.files, "Exporter le modèle lié…", self.export_model)
        self.link = _label(win, width=1, anchor="w")
        self.link.pack(fill="x", pady=(6, 3))
        bottom = _row(win, 0)
        bottom.pack_configure(side="bottom", pady=(6, 0))
        self.note = _label(bottom, width=1, height=3, anchor="w", justify="left", size=12, wraplength=470)
        self.note.pack(side="left", fill="x", expand=True)
        self.note.bind("<Configure>", lambda e: self.note.configure(wraplength=max(1, e.width-8)))
        _button(bottom, "Fermer", self.close)
        self.recall_box = tk.Frame(bottom, bg=BG)
        self.recall_button = _button(self.recall_box, "Rappeler au brouillon…", self.recall)

        self.sections = ttk.Notebook(win)
        self.sections.pack(fill="both", expand=True, pady=(4, 0))
        area = tk.Frame(self.sections, bg=BG)
        self.sections.add(area, text="Variantes")
        left, right = [tk.Frame(area, bg=PANEL, padx=9, pady=8) for _ in range(2)]
        left.pack(side="left", fill="y", padx=(0, 9))
        right.pack(side="left", fill="both", expand=True)
        self.title = _label(left, size=14, width=1, anchor="w")
        self.title.pack(fill="x")
        holder = tk.Frame(left, bg=FIELD)
        holder.pack(fill="both", expand=True, pady=(8, 2))
        listing = self.listing = tk.Listbox(holder, bg=FIELD, fg=INK, selectbackground=LIVE,
            selectforeground=BG, width=25, height=4, highlightthickness=0, borderwidth=0,
            exportselection=False, activestyle="none", font=("Helvetica", 14))
        vertical = ttk.Scrollbar(holder, orient="vertical", command=listing.yview)
        horizontal = ttk.Scrollbar(holder, orient="horizontal", command=listing.xview)
        listing.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        vertical.pack(side="right", fill="y")
        listing.pack(fill="both", expand=True)
        listing.bind("<<ListboxSelect>>", self.choose)
        tools = _row(left, 3)
        self.replace_button = _button(tools, "Remplacer…", self.replace, True)
        self.remove_button = _button(tools, "Retirer…", self.remove, True)
        self.clear_button = _button(tools, "Vider…", self.clear, True)
        _label(left, "Nouvelle variante", size=14).pack(anchor="w", pady=(10, 4))
        self.entry = _field(_row(left, 0), self.name, 14, stretch=True)
        self.add_button = _button(_row(left), "Ajouter les valeurs du brouillon", self.add, True)
        self.count = _label(right, width=1, anchor="w", size=14)
        self.count.pack(fill="x")
        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill="both", expand=True, pady=(8, 0))
        actions, values = [tk.Frame(self.tabs, bg=PANEL, padx=5) for _ in range(2)]
        self.tabs.add(actions, text="Lignes résolues")
        self.tabs.add(values, text="Paramètres")
        ttk.Checkbutton(actions, text="Afficher aussi les lignes inchangées", variable=self.all_lines,
                        command=self.render).pack(anchor="w", pady=(5, 0))
        self.lines = preview(actions, compact=True)
        self.parameters = preview(values, compact=True)
        self.scope = _label(right, width=1, height=2, wraplength=380, size=12,
                            anchor="w", justify="left")
        self.scope.pack(fill="x")
        self.scope.bind("<Configure>", lambda e: self.scope.configure(wraplength=max(1, e.width-8)))
        self.series = SeriesTab(self, preview)
        if editor.series_source is not None:
            self.sections.select(self.series.frame)
        self._fill(0)
        self.sections.bind("<<NotebookTabChanged>>", self._tab)
        if not editor.variants and not self.series.active():
            self.entry.focus_set()

    def _tab(self, *_):
        if not self.closed and self.section != self.sections.select():
            self.render()

    def _note(self, text, color=DIM):
        if not self.closed:
            self.note.configure(text=text, fg=color)

    def _context(self):
        e = self.editor
        return (self.sections.select(), id(e.series_source), e.confirming,
                e.epoch, e._signature(), e.mode.get(), e.target.get(), id(e.variants),
                id(e.page), id(e.pending), id(getattr(e.desk, "proc", None)), e._current(), e.desk.closing)

    def refresh_context(self):
        if not self.busy and not self.closed and self.context != self._context():
            self.render()
            self._note("Contexte modifié. Relire la comparaison avant tout rappel.", GOLD)

    def _fill(self, index):
        self.listing.delete(0, "end")
        book = self.editor.variants
        self.index = None
        if book and book.items:
            self.listing.insert("end", *(v.name for v in book.items))
            self.index = min(index, len(book.items)-1)
            self.listing.selection_set(self.index)
            self.listing.activate(self.index)
            self.listing.see(self.index)
            self.listing.xview_moveto(0)
        self.render()

    def choose(self, *_):
        if self.closed:
            return
        selected = self.listing.curselection()
        index = selected[0] if selected else None
        if index != self.index:
            self.index = index
            self.listing.xview_moveto(0)
            self.render()

    def _comparison(self, diff):
        rows = []
        for i, (before, after) in enumerate(zip(diff.before, diff.after), 1):
            role = ext.scope(before.partition(" ")[0])
            if i in diff.changed:
                rows.append((f"{i:02}   {role}   ·   Brouillon actuel", before, GOLD))
                rows.append((f"{i:02}   {role}   ·   Après rappel", after, LIVE))
            elif self.all_lines.get():
                rows.append((f"{i:02}   {role}   ·   Inchangée", after, DIM))
        self.lines.show(rows or [("Aucune différence", "Les lignes sont identiques.", DIM)])
        self.parameters.show((f"{p.label}   ·   ${p.ident}", f"{a}   →   {b}" if a != b else f"{a}   ·   inchangé",
                              LIVE if a != b else DIM) for p, a, b in diff.parameters)
        changes = sum(a != b for _, a, b in diff.parameters)
        self.count.configure(text=f"Lignes modifiées   {len(diff.changed)} / {len(diff.after)}"
                                  f"     ·     Paramètres   {changes} / {len(diff.parameters)}", fg=LIVE)
        global_changes = any(s.partition(" ")[0] not in ext.SELECTION | ext.PROGRAMMER for s in diff.after)
        self.scope.configure(text="Si le lot est appliqué, certaines actions peuvent modifier le direct même en aveugle."
                             if global_changes else "Le rappel ne change que les valeurs du brouillon. "
                             "Vérifier le contexte avant toute application.", fg=GOLD if global_changes else DIM)

    def render(self):
        if self.closed:
            return
        self.context = self._context()
        self.section = self.sections.select()
        self.generation += 1
        self.diff = self.model = None
        e, book = self.editor, self.editor.variants
        count = len(book.items) if book else 0
        selected = book and self.index is not None
        dirty = book and e.saved_variants != book
        status = "Contexte à relire"
        current = e.page and e._current()
        if current:
            status = ("AVEUGLE" if e.page.blind else "DIRECT") + f"   ·   R{e.page.revision}"
        self.status.configure(text=status, fg=LIVE if current and not e.page.blind else GOLD)
        if self.series.active():
            self.files.pack_forget()
            self.recall_box.pack_forget()
            self.series.render()
            return
        self.files.pack(side="left")
        self.recall_box.pack(side="left")
        self.title.configure(text=f"{count} / {MAX_VARIANTS} variantes" + ("   ·   à exporter" if dirty else ""),
                             fg=GOLD if dirty else INK)
        compatible = False
        message = "Ajouter les valeurs courantes ou importer une collection de ce modèle."
        color = DIM
        try:
            model = e._model()
            fingerprint(model)
            self.model = model
            if book and book.model != model:
                if book.model.name != model.name:
                    raise ValueError("Nom de modèle différent. Recharger le modèle lié ou exporter puis vider la collection.")
                if book.model.actions != model.actions:
                    raise ValueError("Lignes du modèle modifiées. Rétablir les actions du modèle lié.")
                raise ValueError("Paramètres différents. Rétablir les définitions et les valeurs proposées du modèle lié.")
            model.resolve(e.values)
            compatible = True
            if selected:
                self.diff = book.compare(model, self.index, e.values)
                message = "Comparer les lignes et les paramètres. Le rappel n’envoie rien au moteur."
                if not e._uses_draft():
                    message, color = "Pour rappeler, choisir une opération sur le brouillon dans l’atelier.", GOLD
        except ValueError as exc:
            message, color = str(exc), ERROR
        linked = book.model if book else self.model
        self.link.configure(text=(f"Modèle lié   ·   {linked.name}   ·   {fingerprint(linked)[:12]}"
                                  if linked else "Aucun modèle lié"), fg=INK if compatible else GOLD)
        if self.diff:
            self._comparison(self.diff)
        else:
            self.count.configure(text="Valeurs du brouillon" if compatible else "Comparaison indisponible", fg=INK)
            self.lines.show([("Atelier local", message, color)])
            self.scope.configure(text="Aucun envoi au moteur. Les fichiers restent sur le poste.", fg=DIM)
            self.parameters.show([(f"{p.label}   ·   ${p.ident}", e.values[p.ident], INK)
                                  for p in self.model.parameters] if compatible else [])
        self._note(message, color)
        differs = self.diff and self.diff.changed
        _enabled(self.recall_button, differs and e._uses_draft() and not e.pending)
        _enabled(self.replace_button, differs)
        _enabled(self.remove_button, selected)
        _enabled(self.clear_button, book)
        _enabled(self.add_button, compatible and count < MAX_VARIANTS)
        _enabled(self.import_button, self.model)
        _enabled(self.export_button, book)
        _enabled(self.model_button, book)

    def _ready(self):
        if self.closed or self.busy or self.editor.closed or self.editor.dialog is not self:
            return False
        selected = () if self.index is None else (self.index,)
        if self.context != self._context() or self.listing.curselection() != selected:
            self.choose()
            self.render()
            self._note("Contexte modifié. Relire la comparaison avant de continuer.", GOLD)
            return False
        return True

    def _prompt(self, function, **kwargs):
        """Une boîte native traite aussi les autres événements du pupitre."""
        generation, name = self.generation, self.name.get()
        deadline = time.monotonic() + CONFIRM_SECONDS
        self.busy = True
        try:
            answer = function(parent=self.win, **kwargs)
        finally:
            self.busy = False
        if not self._ready():
            return None
        if generation != self.generation or name != self.name.get() or time.monotonic() >= deadline:
            self.render()
            self._note("Confirmation périmée. Relire la comparaison puis recommencer.", GOLD)
            return None
        return answer

    def _confirm(self, title, question):
        return self._prompt(messagebox.askyesno, title=title, message=question,
                            default="no", icon="question")

    def add(self):
        if not self._ready():
            return
        try:
            model = self.editor._model()
            book = self.editor.variants or Collection(model)
            self.editor.variants = book.add(model, self.name.get(), self.editor.values)
        except ValueError as exc:
            self._note(str(exc), ERROR)
            return
        self.name.set("")
        self._fill(len(book.items))
        self._note("Variante ajoutée en mémoire. Exporter la collection avant de quitter l’atelier.", LIVE)

    def replace(self):
        if not self._ready() or not self.diff or not self.diff.changed:
            return
        book = self.editor.variants
        title = book.items[self.index].name
        if self._confirm("Remplacer la variante", f"Remplacer les valeurs de « {title} » par celles "
                         "du brouillon actuel ?\n\nLe fichier sur disque reste inchangé."):
            self.editor.variants = book.replace(self.model, self.index, self.editor.values)
            self.render()
            self._note("Variante remplacée en mémoire. Exporter pour la conserver.", LIVE)

    def remove(self):
        if not self._ready() or self.index is None:
            return
        book = self.editor.variants
        title = book.items[self.index].name
        if self._confirm("Retirer la variante", f"Retirer « {title} » de la collection locale ?"
                         "\n\nLe fichier sur disque reste inchangé."):
            rest = book.remove(self.index)
            self.editor.variants = rest if rest.items else None
            if not rest.items:
                self.editor.saved_variants = None
            self._fill(self.index)
            self._note("Variante retirée. Aucune modification du brouillon.")

    def clear(self):
        if not self._ready() or not self.editor.variants:
            return
        count = len(self.editor.variants.items)
        if self._confirm("Vider la collection", f"Retirer toutes les variantes en mémoire ({count}) ?"
                         "\n\nLes valeurs non exportées seront perdues. Aucun fichier ne sera supprimé."):
            self.editor.variants = self.editor.saved_variants = None
            self._fill(0)
            self._note("Collection vidée. Le brouillon reste inchangé.")

    def recall(self):
        if (not self._ready() or not self.diff or not self.diff.changed or self.editor.pending
                or not self.editor._uses_draft()):
            return
        book, diff = self.editor.variants, self.diff
        item = book.items[self.index]
        if not self._confirm("Rappeler au brouillon", f"Rappeler « {item.name} » ?\n\n"
                             f"Lignes modifiées après rappel — {len(diff.changed)} sur {len(diff.after)}. "
                             "Les valeurs actuelles du brouillon seront remplacées.\n"
                             "Aucune action ne sera exécutée."):
            return
        self.busy = True
        try:
            model = self.editor._model()
            if book is not self.editor.variants or book.compare(model, self.index, self.editor.values) != diff:
                raise ValueError("Comparaison modifiée. Reprendre le rappel.")
            self.editor._recall_values(self, model, book.values(model, self.index))
        except ValueError as exc:
            self._note(str(exc), ERROR)
            return
        finally:
            self.busy = False
        self.close()

    def load(self, path=None):
        if not self._ready() or self.model is None:
            return
        try:
            path = path or self._prompt(filedialog.askopenfilename, title="Importer une collection de variantes",
                                        filetypes=[("Variantes JSON", "*.json")])
            if not path:
                return
            collection = read(path, self.model)
            previous = self.editor.variants
            if (previous and previous != collection and not self._confirm("Remplacer la collection",
                    f"Remplacer les {len(previous.items)} variantes en mémoire par les "
                    f"{len(collection.items)} variantes du fichier ?\n\n"
                    "Les modifications non exportées seront perdues. Le brouillon restera inchangé.")):
                return
            self.editor.variants = self.editor.saved_variants = collection
            self._fill(0)
            self._note("Variantes importées. Choisir un nom pour comparer ses valeurs au brouillon.", LIVE)
        except (OSError, ValueError) as exc:
            self._note(f"Import refusé. {exc}", ERROR)

    def _export(self, path, model_only):
        if not self._ready() or not self.editor.variants:
            return
        book = self.editor.variants
        title = "Exporter la définition liée" if model_only else "Exporter la collection de variantes"
        try:
            path = path or self._prompt(filedialog.asksaveasfilename, title=title, defaultextension=".json",
                                        filetypes=[("JSON local", "*.json")])
            if not path:
                return
            if model_only:
                ext.save_new(path, book.model)
                if (self.model == book.model and
                        all(self.editor.values[p.ident] == str(p.default) for p in book.model.parameters)):
                    self.editor.saved = self.editor._signature()
                self._note("Modèle lié exporté avec ses valeurs proposées d’origine. "
                           "Exporter aussi les variantes dans un autre fichier.", LIVE)
            else:
                save_new(path, book)
                self.editor.saved_variants = book
                self.render()
                self._note("Variantes exportées. Conserver également le modèle lié.", LIVE)
        except FileExistsError:
            self._note("Nom déjà utilisé. Choisir un nouveau fichier JSON.", ERROR)
        except (OSError, ValueError) as exc:
            self._note(f"Export refusé. {exc}", ERROR)

    def export(self, path=None):
        self._export(path, False)

    def export_model(self, path=None):
        self._export(path, True)

    def close(self, *_):
        if self.closed:
            return
        self.closed = True
        if self.editor.dialog is self:
            self.editor.dialog = None
        self.win.destroy()
        self.editor._enable()
