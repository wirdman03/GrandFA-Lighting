"""Atelier de macros et modèles locaux. Toute écriture suit un contrôle explicite."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

if __package__:
    from . import extensions as ext
    from .gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button,
                           _caption, _field, _label, _row, edited, number, watch_write)
else:
    import extensions as ext
    from gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button,
                          _caption, _field, _label, _row, edited, number, watch_write)

TAGS = count(1)
PAGE = 64
REV_MAX = 2**64 - 1
TTL = 60
MODES = {
    "Appliquer le brouillon": "BATCH",
    "Mémoriser une macro": "MACRO",
    "Exécuter la macro lue": "RUN",
    "Supprimer la macro lue": "UNMACRO",
}
PROMPTS = {"BATCH": "Appliquer le lot", "MACRO": "Mémoriser", "RUN": "Exécuter",
           "UNMACRO": "Supprimer"}
KINDS = {"Entier borné": "integer", "Liste de choix": "choice"}


@dataclass(frozen=True)
class SeriesSource:
    model: ext.Extension
    signature: tuple
    saved: tuple | None
    history: tuple
    redo: tuple
    position: int
    selected: str | None
    mode: str
    tab: int


@dataclass(frozen=True)
class Page:
    ident: int
    start: int
    total: int
    blind: bool
    selection: int
    ids: tuple[int, ...]
    body: str
    rows: dict
    revision: int


@dataclass(frozen=True)
class Plan:
    op: str
    ident: int
    body: str
    revision: int
    epoch: int

    @property
    def command(self):
        if self.op == "BATCH":
            return "BATCH " + self.body
        if self.op == "MACRO":
            return f"MACRO {self.ident} {self.body}"
        return f"{self.op} {self.ident}"


@dataclass(frozen=True)
class Request:
    kind: str
    tag: int
    ident: int = 0
    start: int = 0
    plan: Plan | None = None


def _values(parts, names):
    if len(parts) != len(names):
        raise ValueError("Réponse du moteur incomplète.")
    result = {}
    for part, expected in zip(parts, names):
        key, sep, value = part.partition("=")
        if not sep or key != expected or not value:
            raise ValueError(f"Champ {expected} absent ou mal placé.")
        result[key] = value
    return result


def _body(token):
    if token == "-":
        return ""
    if len(token) > 2 * ext.MAX_BYTES or not re.fullmatch(r"(?:[A-F0-9]{2})+", token):
        raise ValueError("Corps de macro non hexadécimal ou trop long.")
    text = bytes.fromhex(token).decode()
    steps = text.split(" ; ")
    if (not text.isprintable() or len(steps) > ext.MAX_ACTIONS or len(steps) != text.count(";") + 1
            or any(not s or " ".join(s.split()) != s or s.split(" ")[0] not in ext.ALLOWED
                   for s in steps)):
        raise ValueError("Corps de macro incohérent.")
    return text


def action_page(parts, ident, start):
    if len(parts) < 8:
        raise ValueError("Page de macros tronquée.")
    fields = _values([*parts[:7], parts[-1]],
                     ("id", "start", "total", "blind", "selection", "ids", "body", "revision"))
    if (fields["id"] != str(ident) or fields["start"] != str(start) or start % PAGE
            or not 0 <= start <= 65535 or not 0 <= ident <= 65535):
        raise ValueError("Page ou numéro de macro inattendu.")
    total = number(fields["total"], "Nombre de macros")
    blind = bool(number(fields["blind"], "Aveugle", 0, 1))
    size = number(fields["selection"], "Effectif")
    ids = (() if fields["ids"] == "-" else
           tuple(number(v, "Projecteur", 1) for v in fields["ids"].split(",")))
    if len(ids) != min(size, 16) or len(set(ids)) != len(ids):
        raise ValueError("Sélection incohérente.")
    body = _body(fields["body"])
    if len(parts) - 8 != min(PAGE, max(0, total - start)):
        raise ValueError("Nombre de macros incohérent.")
    rows = {}
    previous = 0
    for n, token in enumerate(parts[7:-1], start):
        values = token.split("@")
        if len(values) != 3:
            raise ValueError("Ligne de macro incomplète.")
        key = number(values[0], "Numéro", 1)
        if key <= previous or not n < key <= 65536 - total + n:
            raise ValueError("Numéros de macros désordonnés ou répétés.")
        steps = number(values[1], "Actions", 1, ext.MAX_ACTIONS)
        width = number(values[2], "Octets", 1, ext.MAX_BYTES)
        if width < steps * 6 - 3:  # shortest admitted verb has three letters
            raise ValueError("Longueur de macro incohérente.")
        rows[key] = steps, width
        previous = key
    if ident in rows:
        if not body or rows[ident] != (body.count(";") + 1, len(body.encode())):
            raise ValueError("La macro lue ne correspond pas à la liste.")
    elif body:
        if (not ident or not total or (rows and min(rows) < ident < max(rows))
                or (rows and not start and ident < min(rows))
                or (rows and start + len(rows) == total and ident > max(rows))):
            raise ValueError("La macro annoncée est absente de sa page.")
    revision = number(fields["revision"], "Révision", 0, REV_MAX)
    return Page(ident, start, total, blind, size, ids, body, rows, revision)


def check_reply(parts, plan, page):
    values = _values(parts, ("op", "id", "exists", "steps", "body", "revision"))
    exists = bool(number(values["exists"], "Présence", 0, 1))
    if (values["op"] != plan.op or values["id"] != str(plan.ident)
            or values["revision"] != str(plan.revision) or page.revision != plan.revision
            or values["steps"] != str(plan.body.count(";") + 1)
            or _body(values["body"]) != plan.body):
        raise ValueError("La vérification diffère de la demande. Relire les macros.")
    if plan.op in ("RUN", "UNMACRO") and (not exists or plan.body != page.body):
        raise ValueError("Cette macro a changé. La relire avant de poursuivre.")
    if exists and plan.op == "MACRO" and page.ident != plan.ident:
        raise ValueError("Numéro déjà utilisé. Lire la macro existante avant de la remplacer.")
    if (exists and plan.op == "BATCH") or (plan.ident and
            ((page.ident == plan.ident and bool(page.body) != exists)
             or (plan.ident in page.rows and not exists))):
        raise ValueError("Présence de la macro incohérente. Relire les macros.")
    return exists


class Preview:
    """A resizable list with line wrapping, including long single arguments."""
    def __init__(self, parent, *, compact=False):
        box = tk.Frame(parent, bg=FIELD)
        box.pack(fill="both", expand=True, pady=4)
        self.width = 156 if compact else 285
        self.rows = ()
        self.canvas = canvas = tk.Canvas(box, background=FIELD, highlightthickness=0,
                                       width=self.width, height=72 if compact else 165,
                                       yscrollincrement=16, takefocus=True)
        scrollbar = ttk.Scrollbar(box, command=canvas.yview, orient="vertical")
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True)
        canvas.bind("<Configure>", self._resize)
        canvas.bind("<MouseWheel>", lambda e: self._scroll(-1 if e.delta > 0 else 1))
        for key, direction in (("<Button-4>", -1), ("<Button-5>", 1), ("<Up>", -1), ("<Down>", 1)):
            canvas.bind(key, lambda e, n=direction: self._scroll(n))
        for key, direction in (("<Prior>", -1), ("<Next>", 1)):
            canvas.bind(key, lambda e, n=direction: self.canvas.yview_scroll(n, "pages"))

    def _scroll(self, direction):
        self.canvas.yview_scroll(direction * 2, "units")

    def _resize(self, event):
        width = max(60, event.width)
        if width != self.width:
            self.width = width
            self._draw()

    def _draw(self):
        self.canvas.delete("all")
        y = 8
        for title, text, color in self.rows:
            if title:
                item = self.canvas.create_text(8, y, text=title, fill=color, anchor="nw",
                                               width=self.width-18, font=("Helvetica", 12, "bold"))
                y = self.canvas.bbox(item)[3] + 2
            item = self.canvas.create_text(8, y, text=text, fill=INK, anchor="nw",
                                           width=self.width-18, font="TkFixedFont")
            y = self.canvas.bbox(item)[3] + 12
        self.canvas.configure(scrollregion=(0, 0, self.width, y))

    def show(self, rows):
        self.rows = tuple(rows)
        self._draw()
        self.canvas.yview_moveto(0)


def _table(parent, columns, height):
    frame = tk.Frame(parent, bg=parent["bg"])
    frame.pack(fill="both", expand=True, pady=(4, 6))
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                        selectmode="browse", height=height, style="ActionEditor.Treeview")
    for name, width in columns:
        tree.heading(name, text=name)
        tree.column(name, width=width, minwidth=38, anchor="center")
    scrollbar = ttk.Scrollbar(frame, command=tree.yview, orient="vertical")
    tree.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    return tree


class ParameterDialog:
    """Édition locale. Les identifiants existants restent liés au même nom."""
    def __init__(self, editor, param):
        self.editor = editor
        self.original = param
        self.win = tk.Toplevel(editor.win, bg=BG, padx=14, pady=12)
        self.win.title("GrandFA   /   Paramètre du modèle")
        self.win.transient(editor.win)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        self.win.minsize(450, 350)
        self.ident = tk.StringVar(self.win, param.ident if param else "")
        self.label = tk.StringVar(self.win, param.label if param else "")
        self.kind = tk.StringVar(self.win, "Liste de choix" if param and param.kind == "choice"
                                 else "Entier borné")
        self.minimum = tk.StringVar(self.win, str(param.minimum) if param and param.kind == "integer" else "0")
        self.maximum = tk.StringVar(self.win, str(param.maximum) if param and param.kind == "integer" else "65535")
        self.choices = tk.StringVar(self.win, " ".join(param.choices) if param else "")
        self.default = tk.StringVar(self.win, str(param.default) if param else "0")
        _label(self.win, "Modifier le paramètre" if param else "Ajouter un paramètre",
               size=16).pack(anchor="w", pady=4)
        self.entries = []
        for title, var in (("Clé sans $", self.ident), ("Libellé", self.label), ("Type", self.kind),
                           ("Minimum", self.minimum), ("Maximum", self.maximum),
                           ("Choix séparés par espaces", self.choices), ("Valeur proposée", self.default)):
            row = _row(self.win)
            _caption(row, title)
            self.entries.append(_field(row, var, 17, tuple(KINDS) if var is self.kind else (),
                                       edit=False, stretch=True))
        if param:
            self.entries[0].state(["readonly"])
        self.note = _label(self.win, "La clé NIVEAU devient $NIVEAU dans une action.",
                           DIM, 12, wraplength=425, height=2, anchor="w", justify="left")
        self.note.pack(fill="x")
        row = _row(self.win)
        _button(row, "Annuler", self.close, True)
        _button(row, "Enregistrer le paramètre", self.commit, True)
        watch_write(self.win, self.kind, self._kind)
        self._kind()
        self.entries[1 if param else 0].focus_set()

    def _kind(self, *_):
        numeric = self.kind.get() == "Entier borné"
        for w in self.entries[3:5]:
            w.state(["!disabled" if numeric else "disabled"])
        self.entries[5].state(["disabled" if numeric else "!disabled"])

    def commit(self):
        try:
            name, title = self.ident.get(), self.label.get()
            if not name.isascii():
                raise ValueError("Clé ASCII attendue.")
            name = name.upper()
            value = self.default.get()
            if self.kind.get() == "Entier borné":
                parameter = ext.Parameter(name, title, "integer", ext.integer(value),
                                          ext.integer(self.minimum.get()), ext.integer(self.maximum.get()))
            elif self.kind.get() == "Liste de choix":
                choices = self.choices.get()
                if not choices.isascii() or not choices.isprintable() or not value.isascii():
                    raise ValueError("Choix ASCII sur une seule ligne.")
                parameter = ext.Parameter(name, title, "choice", value.upper(),
                                          choices=tuple(choices.upper().split()))
            else:
                raise ValueError("Type de paramètre incorrect.")
            self.editor.put_parameter(parameter, self.original)
        except ValueError as exc:
            self.note.configure(text=str(exc), fg=ERROR)
            return
        self.close()

    def close(self, *_):
        self.editor.dialog = None
        self.win.destroy()
        self.editor._enable()


def _permit(widget, enabled):
    widget.state(["!disabled" if enabled else "disabled"])


def _impact(plan, blind, exists):
    """Explain the scope of the requested operation, separately from its recipe."""
    if plan.op == "UNMACRO":
        return "Retire la définition du spectacle. Aucune des actions ne sera exécutée."
    if plan.op == "MACRO":
        change = "Remplace la définition lue." if exists else "Enregistre les valeurs résolues."
        return change + " Seule la structure est contrôlée. Exécution à vérifier séparément."
    verbs = {step.split(" ")[0] for step in plan.body.split(" ; ")}
    notes = []
    if "EXEMPT" in verbs:
        notes.append("EXEMPT peut soustraire des appareils au grand master.")
    if verbs & {"LINK", "UNLINK"}:
        notes.append("Change les futurs appels vidéo.")
    if "PRESET" in verbs:
        notes.append("En aveugle, seuls de nouveaux presets sont admis." if blind
                     else "Remplacer un preset peut modifier le direct.")
    if verbs - ext.SELECTION - ext.PROGRAMMER - {"PRESET"}:
        notes.append("Des éditions globales peuvent modifier le direct, même en aveugle.")
    if verbs & ext.PROGRAMMER:
        notes.append("Programmeur en aveugle." if blind else "Le programmeur agit en direct.")
    if not notes:
        notes.append("Modifie la sélection ou sa répartition.")
    return " ".join(notes)


class ActionEditor:
    def __init__(self, desk):
        self.desk = desk
        self.win = win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=10)
        win.title("GrandFA   /   Atelier de macros")
        win.geometry(f"{max(980, min(1130, win.winfo_screenwidth()-44))}x"
                     f"{max(615, min(710, win.winfo_screenheight()-85))}")
        win.minsize(980, 615)
        win.protocol("WM_DELETE_WINDOW", self.request_close)
        self.closed = self.syncing = self.confirming = False
        self.dialog = self.pending = self.page = self.checked = self.origin = self.loaded = None
        self.timeout = self.expiry = self.health = None
        self.until = self.epoch = 0
        self.exists = False
        self.name = tk.StringVar(win, "Mon modèle")
        self.target = tk.StringVar(win)
        self.mode = tk.StringVar(win, next(iter(MODES)))
        self.verb = tk.StringVar(win, "SELECT")
        self.arguments = tk.StringVar(win)
        self.line = tk.StringVar(win)
        self.lines, self.position = [""], 0
        self.history, self.redo = [], []
        self.parameters, self.values, self.selected = {}, {}, None
        self.variants = self.saved_variants = self.series_source = None
        self._build()
        self.saved = self._signature()
        watch_write(win, self.name, self._change)
        watch_write(win, self.mode, self._change)
        watch_write(win, self.target, self._target_change)
        watch_write(win, self.arguments, self._value_change)
        watch_write(win, self.line, self._line_change)
        self._choose(0)
        self.refresh()
        self._watch()

    def _build(self):
        ttk.Style(self.win).configure("ActionEditor.Treeview", rowheight=27,
                                     background=FIELD, fieldbackground=FIELD, foreground=INK)
        header = _row(self.win)
        _label(header, "Atelier de macros", size=18).pack(side="left", padx=(0, 16))
        self.status = _label(header, color=DIM, anchor="w", width=24)
        self.status.pack(side="left", fill="x", expand=True)
        self.refresh_button = _button(header, "Actualiser", self.refresh)
        self.local_buttons = [_button(header, title, callback) for title, callback in
                              [("Nouveau", self.new), ("Importer JSON…", self.import_model),
                               ("Exporter…", self.export_model)]]
        self.hint = _label(self.win, color=DIM, height=2, width=1, wraplength=912,
                           anchor="w", justify="left")
        self.hint.pack(side="bottom", fill="x")
        bottom = tk.Frame(self.win, bg=BG)
        bottom.pack(side="bottom", fill="x", pady=(8, 0))
        _caption(bottom, "Opération")
        self.operation = _field(bottom, self.mode, 24, tuple(MODES), edit=False)
        self.state = _label(bottom, "Local", color=DIM, width=13)
        self.state.pack(side="left", expand=True, fill="x")
        self.cancel_button = _button(bottom, "Annuler", self.cancel)
        self.check_button = _button(bottom, "1   Vérifier", self.check)
        self.apply_button = _button(bottom, "2   Confirmer", self.apply)
        contents = tk.Frame(self.win, bg=BG)
        contents.pack(fill="both", expand=True, pady=(6, 0))
        contents.rowconfigure(0, weight=1)
        left, center, right = panels = [tk.Frame(contents, bg=PANEL, padx=9, pady=8)
                                       for _ in range(3)]
        for i, panel in enumerate(panels):
            contents.columnconfigure(i, weight=(1, 4, 4)[i])
            panel.grid(row=0, column=i, sticky="nsew", padx=4)
        self._library(left)
        self._draft(center)
        actions = _row(right, 0)
        self.diff_button = _button(actions, "Comparer le DMX…", self.show_diff)
        _label(actions, "Aperçu", size=14).pack(side="right", padx=2)
        self.summary = _label(right, color=DIM, size=12, width=1, anchor="w")
        self.summary.pack(fill="x", pady=(4, 2))
        self.preview = Preview(right)
        self.impact = _label(right, color=GOLD, size=12, width=1, height=5,
                             justify="left", anchor="nw", wraplength=280)
        self.impact.pack(fill="x", pady=(4, 0))
        self.impact.bind("<Configure>", lambda e: self.impact.configure(wraplength=max(1, e.width-6)))

    def _library(self, left):
        _label(left, "Macros du spectacle", size=15).pack(anchor="w")
        self.macros = _table(left, (("N°", 50), ("Actions", 63), ("Octets", 60)), 5)
        self.macros.bind("<<TreeviewSelect>>", self._pick)
        row = _row(left, 0)
        self.prev_button = _button(row, "‹", lambda: self._turn(-1))
        self.counter = _label(row, "—", DIM, 12)
        self.counter.pack(side="left", expand=True, fill="x")
        self.next_button = _button(row, "›", lambda: self._turn(1))
        row = _row(left, 5)
        _caption(row, "N°")
        self.ident_entry = _field(row, self.target, stretch=True)
        self.read_button = _button(row, "Lire", self.read)
        self.current = _label(left, "Aucune macro lue", DIM, 12)
        self.current.pack(anchor="w")
        self.stored = Preview(left, compact=True)
        self.copy_button = _button(_row(left, 0), "Copier vers le brouillon", self.copy_macro, True)

    def _draft(self, center):
        _label(center, "Modèle local", size=15).pack(anchor="w")
        row = _row(center, 5)
        _caption(row, "Nom")
        self.title_entry = _field(row, self.name, 10, stretch=True)
        self.variant_button = _button(row, "Variantes…", self.show_variants)
        self.local_buttons.append(self.variant_button)
        self.tabs = ttk.Notebook(center)
        self.tabs.pack(fill="both", expand=True, pady=4)
        draft, params = [tk.Frame(self.tabs, bg=PANEL, padx=6, pady=5) for _ in range(2)]
        self.tabs.add(draft, text="Brouillon")
        self.tabs.add(params, text="Paramètres")
        self.steps = _table(draft, (("N°", 40), ("Action", 184)), 4)
        self.steps.column("N°", stretch=False)
        self.steps.column("Action", anchor="w")
        self.steps.bind("<<TreeviewSelect>>", self._pick_step)
        row = _row(draft, 1)
        self.line_label = _label(row, "01", LIVE, width=3)
        self.line_label.pack(side="left")
        self.source = _field(row, self.line, 10, stretch=True)
        self.source.configure(validate="key", validatecommand=(self.win.register(self._line_ok), "%P"))
        row = _row(draft, 1)
        _field(row, self.verb, 11, tuple(sorted(ext.ALLOWED)), edit=False, stretch=True)
        self.local_buttons.append(_button(row, "Ajouter", self.add_verb))
        row = _row(draft, 1)
        self.up = _button(row, "↑", lambda: self.move(-1))
        self.down = _button(row, "↓", lambda: self.move(1))
        self.local_buttons.append(_button(row, "Retirer", self.remove_step, True))
        self.undo_button = _button(row, "↶", self.undo_line)
        self.redo_button = _button(row, "↷", lambda: self.undo_line(True))
        self.source.bind("<<Undo>>", self.undo_line)
        self.source.bind("<<Redo>>", lambda e: self.undo_line(True))
        self.param_table = _table(params, (("Clé", 84), ("Valeur", 81), ("Type", 66)), 3)
        self.param_table.bind("<<TreeviewSelect>>", self._parameter)
        self.param_note = _label(params, "Ajouter un entier ou une liste.", DIM,
                                 12, height=2, width=1, wraplength=260, anchor="w", justify="left")
        self.param_note.pack(fill="x")
        self.value_row = _row(params)
        _caption(self.value_row, "Valeur")
        self.input = _field(self.value_row, self.arguments, 10, stretch=True)
        self.choice = ttk.Combobox(self.value_row, textvariable=self.arguments,
                                   width=10, state="readonly")
        row = _row(params, 1)
        self.add_button = _button(row, "Ajouter", self.add_parameter, True)
        self.edit_button = _button(row, "Modifier", self.edit_parameter, True)
        self.remove_button = _button(row, "Retirer", self.remove_parameter, True)
        self.insert_button = _button(_row(params, 1), "Insérer la clé dans le brouillon",
                                     self.insert_parameter, True)

    def _note(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    def _signature(self):
        return self.name.get(), tuple(self.lines), tuple(self.parameters.values()), tuple(self.values.items())

    def _model(self):
        for n, line in enumerate(self.lines, 1):
            if not line.strip():
                raise ValueError(f"Saisir une action à la ligne {n} ou la retirer.")
            if ";" in line or not line.isprintable():
                raise ValueError(f"Une seule action par ligne. Vérifier la ligne {n}.")
        return ext.from_text(self.name.get(), "\n".join(self.lines), self.parameters.values())

    def _replace(self, model=None):
        self.series_source = None
        self.syncing = True
        self.name.set(model.name if model else "Mon modèle")
        self.lines = model.source.split("\n") if model else [""]
        self.history.clear()
        self.redo.clear()
        self.param_table.delete(*self.param_table.get_children())
        self.parameters, self.values = {}, {}
        for parameter in model.parameters if model else ():
            self._store_parameter(parameter)
        self.syncing = False
        self._choose(0)
        self._select_parameter(next(iter(self.parameters), None))
        self.tabs.select(0)
        self.saved = self._signature()
        self.mode.set(next(iter(MODES)))
        self._note("Brouillon local. Vérifier chaque action et sa portée avant toute confirmation.")

    def _discard(self, leaving=False):
        if self.dialog or self.confirming:
            return False
        draft = self.saved != self._signature()
        variants = leaving and self.variants is not None and self.variants != self.saved_variants
        if not (draft or variants or self.series_source):
            return True
        notes = []
        if draft:
            notes.append("Les modifications du brouillon ne sont pas exportées.")
        if self.series_source:
            notes.append("Le brouillon avant la série et son historique seront perdus.")
        if variants:
            notes.append("Les variantes locales ne sont pas exportées.")
        return messagebox.askyesno("Modifications locales", "\n".join(notes) +
            "\n\nAbandonner ces modifications ?", default="no", parent=self.win)

    def new(self):
        if self._discard() and not self.closed:
            self._replace()

    def copy_macro(self):
        page = self.page
        if not self._loaded() or not self._discard() or self.closed or page is not self.page:
            return
        try:
            self._replace(ext.from_text(f"Macro {page.ident}", page.body))
        except ValueError as exc:
            self._note(f"Cette macro ne peut pas devenir un modèle. {exc}", ERROR)

    def import_model(self, path=None):
        self.cancel()
        try:
            path = path or filedialog.askopenfilename(title="Importer un modèle local",
                parent=self.win, filetypes=[("Modèles JSON", "*.json")])
            if not path or self.closed:
                return
            model = ext.read(path)
            if self._discard() and not self.closed:
                self._replace(model)
        except (OSError, ValueError) as exc:
            self._note(f"Import refusé. {exc}", ERROR)

    def export_model(self, path=None):
        self.cancel()
        try:
            signature = self._signature()
            model = self._model().with_defaults(self.values)
            path = path or filedialog.asksaveasfilename(title="Exporter dans un nouveau fichier",
                parent=self.win, defaultextension=".json", filetypes=[("Modèles JSON", "*.json")])
            if not path or self.closed:
                return
            ext.save_new(path, model)
            self.saved = signature
            self._note("Modèle exporté. Les valeurs choisies sont les nouvelles valeurs proposées.", LIVE)
        except FileExistsError:
            self._note("Nom déjà utilisé. Choisir un nouveau fichier JSON.", ERROR)
        except (OSError, ValueError) as exc:
            self._note(f"Export refusé. {exc}", ERROR)

    def show_diff(self):
        if self.closed or self.pending or self.confirming:
            return
        if self.dialog is not None:
            self.dialog.win.lift()
            return
        if not self.page or not self._current():
            self._invalidate("Actualiser les macros avant de comparer.")
            return
        try:
            plan = self._plan()
            if plan.op not in ("RUN", "BATCH"):
                raise ValueError("Sélectionner le brouillon à appliquer ou la macro à exécuter.")
        except ValueError as exc:
            self._note(str(exc), GOLD)
            return
        if __package__:
            from .action_diff import Comparison
        else:
            from action_diff import Comparison
        self._forget()
        self.dialog = Comparison(self, self._plan())
        self._note("Comparaison hors ligne. Vérifier à nouveau avant de confirmer une opération.", GOLD)
        self._render()
        return self.dialog

    def show_variants(self):
        if self.closed or self.confirming or (self.pending and self.pending.kind == "EDIT"):
            return
        if self.dialog:
            self.dialog.win.lift()
            return
        if __package__:
            from .action_variants import VariantDialog, fingerprint
        else:
            from action_variants import VariantDialog, fingerprint
        try:
            if self.variants is None and self.series_source is None:
                fingerprint(self._model())
        except ValueError as exc:
            self._note(f"Importer ou préparer un modèle à paramètres. {exc}", GOLD)
            return
        self._forget()
        self.dialog = VariantDialog(self, Preview)
        self._note("Variantes locales. Toute vérification antérieure est annulée.", GOLD)
        self._render()
        return self.dialog

    def _uses_draft(self):
        return MODES.get(self.mode.get()) in ("BATCH", "MACRO")

    def _recall_values(self, dialog, model, values):
        if (self.closed or self.dialog is not dialog or self.confirming or self.pending
                or self._model() != model or not self._uses_draft()):
            raise ValueError("Brouillon ou contexte modifié. Reprendre la comparaison.")
        model.resolve(values)
        # Conserver la définition, les lignes, l’historique, la macro lue et
        # le mode de l’atelier. Seules les valeurs du brouillon changent.
        self.values = {p.ident: str(p.value(values[p.ident])) for p in model.parameters}
        for key, value in self.values.items():
            self.param_table.set(key, "Valeur", value)
        self._select_parameter(self.selected or next(iter(self.parameters)))
        self.tabs.select(1)
        self._change()
        self._note("Valeurs rappelées dans le brouillon. Aucune action envoyée. Vérifier avant de confirmer.", LIVE)

    def _series_ready(self, dialog):
        if (self.closed or dialog is None or self.dialog is not dialog or dialog.closed
                or self.confirming or self.pending or self.desk.closing):
            raise ValueError("Contexte modifié. Relire la série.")

    def _stage_series(self, dialog, book, series):
        if __package__:
            from .action_series import Series, compose
        else:
            from action_series import Series, compose
        self._series_ready(dialog)
        if (not self._uses_draft() or self.series_source is not None or not book
                or book is not self.variants or self._model() != book.model
                or type(series) is not Series or compose(book, series.order, series.steps) != series):
            raise ValueError("Modèle ou série modifiée. Refaire la comparaison.")
        snapshot = self._series_snapshot(book.model)
        self._forget()
        self._replace(series.flat)
        self.series_source = snapshot
        self.saved = None
        self.mode.set(snapshot.mode)
        self._note("Série au brouillon. Retrouver le modèle dans Variantes. "
                   "Vérifier le lot avant toute application.", GOLD)

    def _series_snapshot(self, model):
        return SeriesSource(model, self._signature(), self.saved, tuple(self.history),
                            tuple(self.redo), self.position, self.selected, self.mode.get(),
                            self.tabs.index("current"))

    def receiving_draft(self):
        """Brouillon à conserver avant un transfert local depuis Travail partagé."""
        if (self.closed or self.desk.closing or self.dialog or self.confirming
                or self.pending or self.checked):
            raise ValueError("Terminer ou annuler l’opération en cours dans l’atelier.")
        if self.series_source is not None:
            raise ValueError("Retrouver d’abord le modèle précédent dans Variantes ou ouvrir un nouveau brouillon.")
        if not self._uses_draft():
            raise ValueError("Dans l’atelier, choisir une opération sur le brouillon.")
        if (self.lines == [""] and not self.history and not self.redo
                and not self.parameters and self._signature() == self.saved):
            return None
        try:
            return self._series_snapshot(self._model())
        except ValueError as exc:
            raise ValueError("Terminer le brouillon incomplet dans l’atelier pour pouvoir le conserver.") from exc

    def receive_series(self, series, page, epoch, previous):
        """Remplacer uniquement le brouillon après une nouvelle vérification du contexte."""
        if __package__:
            from .action_series import Resolved, inspect_series
        else:
            from action_series import Resolved, inspect_series
        if (not self._current() or getattr(self.desk, "lost", False)
                or self.page is not page or page is None or epoch != self.epoch
                or self.receiving_draft() != previous or type(series) is not Resolved
                or inspect_series(series.flat) != series):
            raise ValueError("Atelier ou série modifiés. Relire la préparation.")
        operation = self.mode.get()
        self._forget()
        self._replace(series.flat)
        self.series_source = previous
        self.mode.set(operation)
        message = "Série locale au brouillon. Vérifier avant toute application."
        if previous:
            message += " Retrouver le modèle précédent dans Variantes."
        self._note(message, GOLD)
        self.win.lift()

    def _restore_series(self, dialog):
        self._series_ready(dialog)
        source = self.series_source
        if source is None:
            raise ValueError("Aucun modèle de départ à retrouver.")
        self._forget()
        self._replace(source.model)
        _, lines, _, values = source.signature
        # L'extension mémorise des mots normalisés. Le brouillon peut avoir
        # des espaces et des minuscules, et même un champ en cours de saisie.
        self.lines = list(lines)
        self.values = dict(values)
        for key, value in self.values.items():
            self.param_table.set(key, "Valeur", value)
        self.history, self.redo = list(source.history), list(source.redo)
        self.saved = source.saved
        self._choose(source.position)
        self._select_parameter(source.selected)
        self.tabs.select(source.tab)
        self.mode.set(source.mode)
        self._note("Modèle et historique retrouvés. Aucune commande envoyée.", LIVE)

    def _line_ok(self, value):
        if (len(value) > ext.MAX_DOCUMENT or not value.isascii() or not value.isprintable()
                or ";" in value):
            self._note("Une action ASCII par ligne, sans séparateur. Utiliser Ajouter pour la suivante.", ERROR)
            return False
        return True

    def _pick_step(self, *_):
        picked = self.steps.selection()
        if picked and int(picked[0]) != self.position:
            self._choose(int(picked[0]))

    def _choose(self, position):
        self.syncing = True
        self.position = position
        self.line_label.configure(text=f"{position+1:02}")
        self.line.set(self.lines[position])
        self.steps.delete(*self.steps.get_children())
        for i, text in enumerate(self.lines):
            self.steps.insert("", "end", iid=str(i), values=(i+1, text[:110] or "Saisir une action"))
        self.steps.selection_set(str(position))
        self.steps.see(str(position))
        self.source.icursor("end")
        self.source.xview_moveto(1)
        self.syncing = False
        self._enable()

    def _remember(self):
        self.history.append((tuple(self.lines), self.position))
        del self.history[:-64]
        self.redo.clear()

    def _line_change(self, *_):
        if not self.syncing and self.line.get() != self.lines[self.position]:
            self._remember()
            self.lines[self.position] = self.line.get()
            self.steps.set(str(self.position), "Action", self.line.get()[:110] or "Saisir une action")
            self._change()

    def undo_line(self, forward=False):
        if forward is True:
            stack, target = self.redo, self.history
        else:
            stack, target = self.history, self.redo
        if stack and not self.source.instate(["disabled"]):
            target.append((tuple(self.lines), self.position))
            lines, position = stack.pop()
            self.lines = list(lines)
            self._choose(position)
            self._change()
        return "break"

    def add_verb(self):
        if self.verb.get() not in ext.ALLOWED:
            return
        index = self.position
        if self.lines[index].strip() and len(self.lines) >= ext.MAX_ACTIONS:
            self._note("Maximum de 64 actions.", ERROR)
            return
        self._remember()
        if self.lines[index].strip():
            index += 1
            self.lines.insert(index, "")
        self.lines[index] = self.verb.get() + " "
        self._choose(index)
        self._change()
        self.source.focus_set()

    def remove_step(self):
        self._remember()
        del self.lines[self.position]
        if not self.lines:
            self.lines = [""]
        self._choose(min(self.position, len(self.lines)-1))
        self._change()

    def move(self, delta):
        index = self.position + delta
        if 0 <= index < len(self.lines):
            self._remember()
            self.lines.insert(index, self.lines.pop(self.position))
            self._choose(index)
            self._change()

    def _store_parameter(self, parameter):
        key = parameter.ident
        self.parameters[key] = parameter
        self.values[key] = str(parameter.default)
        labels = ("$" + key, self.values[key], "Entier" if parameter.kind == "integer" else "Choix")
        if self.param_table.exists(key):
            self.param_table.item(key, values=labels)
        else:
            self.param_table.insert("", "end", iid=key, values=labels)

    def _select_parameter(self, key):
        self.syncing = True
        self.selected = key
        param = self.parameters.get(key)
        self.input.pack_forget()
        self.choice.pack_forget()
        choice = param and param.kind == "choice"
        if choice:
            self.choice.configure(values=param.choices)
        (self.choice if choice else self.input).pack(side="left", ipady=4, fill="x", expand=True)
        self.arguments.set(self.values.get(key, ""))
        if param:
            self.param_table.selection_set(key)
            self.param_table.see(key)
        info = f"{param.label}  ·  {param.bounds}" if param else "Ajouter un entier ou une liste."
        self.param_note.configure(text=info[:70] + ("…" if len(info) > 70 else ""))
        self.syncing = False
        self._enable()

    def _parameter(self, *_):
        picked = self.param_table.selection()
        if picked and picked[0] in self.parameters and picked[0] != self.selected:
            self._select_parameter(picked[0])

    def _value_change(self, *_):
        if not self.syncing and self.selected is not None:
            self.values[self.selected] = self.arguments.get()
            self.param_table.set(self.selected, "Valeur", self.arguments.get()[:65])
            self._change()

    def add_parameter(self):
        if not self.dialog:
            self.cancel()
            self.dialog = ParameterDialog(self, None)
            self._enable()

    def edit_parameter(self):
        if not self.dialog and self.selected:
            self.cancel()
            self.dialog = ParameterDialog(self, self.parameters[self.selected])
            self._enable()

    def put_parameter(self, parameter, original=None):
        if original is not None:
            if (original.ident != parameter.ident
                    or self.parameters.get(original.ident) is not original):
                raise ValueError("Définition modifiée, reprendre le paramètre.")
        elif parameter.ident in self.parameters or len(self.parameters) >= ext.MAX_PARAMETERS:
            raise ValueError("Clé déjà utilisée ou limite de 16 paramètres atteinte.")
        self._store_parameter(parameter)
        self._select_parameter(parameter.ident)
        self._change()

    def remove_parameter(self):
        if self.selected and not self.dialog:
            self.param_table.delete(self.selected)
            del self.values[self.selected], self.parameters[self.selected]
            self._select_parameter(next(iter(self.parameters), None))
            self._change()

    def insert_parameter(self):
        if self.selected:
            self.tabs.select(0)
            left = self.line.get()[:self.source.index("insert")]
            prefix = " " if left and not left[-1].isspace() else ""
            self.source.insert("insert", prefix + "$" + self.selected + " ")
            self.source.focus_set()

    def _online(self):
        proc = getattr(self.desk, "proc", None)
        return not self.closed and not self.desk.closing and proc is not None and proc.poll() is None

    def _current(self):
        return self._online() and self.origin is self.desk.proc

    def _loaded(self):
        return bool(self.page and self.page.body and self.loaded is self.page)

    def _enable(self):
        if self.closed:
            return
        locked = self.dialog or self.confirming or (self.pending and self.pending.kind == "EDIT")
        idle = not locked and not self.pending
        active = idle and self.page is not None and self._current()
        for widget in self.local_buttons + [self.title_entry, self.operation, self.param_table,
                                             self.source, self.steps]:
            _permit(widget, not locked)
        _permit(self.up, not locked and self.position > 0)
        _permit(self.down, not locked and self.position + 1 < len(self.lines))
        _permit(self.undo_button, not locked and self.history)
        _permit(self.redo_button, not locked and self.redo)
        _permit(self.ident_entry, not locked and not (self.pending and self.pending.kind == "VIEW"))
        _permit(self.macros, idle)
        _permit(self.refresh_button, idle and self._online())
        _permit(self.read_button, idle and self._online())
        _permit(self.prev_button, active and self.page.start > 0)
        _permit(self.next_button, active and self.page.start + PAGE < self.page.total)
        _permit(self.copy_button, active and self._loaded())
        _permit(self.add_button, not locked and len(self.parameters) < ext.MAX_PARAMETERS)
        for widget in (self.edit_button, self.remove_button, self.insert_button, self.input, self.choice):
            _permit(widget, not locked and self.selected)
        _permit(self.diff_button, active and MODES.get(self.mode.get()) in ("BATCH", "RUN"))
        _permit(self.check_button, active)
        _permit(self.apply_button, active and self.checked and time.monotonic() < self.until)
        _permit(self.cancel_button, not locked and (self.checked or
                (self.pending and self.pending.kind == "CHECK")))
        self.apply_button.configure(text="2   " + (PROMPTS[self.checked.op] if self.checked else "Confirmer"))
        if self.pending:
            label = {"VIEW": "Lecture…", "CHECK": "Contrôle…", "EDIT": "Envoi…"}[self.pending.kind]
        elif self.checked:
            label = "Vérifié  ·  60 s"
        else:
            label = "Local" if self.page else "À relire"
        self.state.configure(text=label, fg=LIVE if self.checked else DIM)
        if self.dialog and hasattr(self.dialog, "refresh_context"):
            self.dialog.refresh_context()

    def _watch(self):
        if self.closed:
            return
        if self.origin is not None and not self._current():
            self._invalidate("Moteur déconnecté ou remplacé. Actualiser avant toute nouvelle opération.")
        elif self.origin is None:
            self._enable()
        self.health = self.win.after(750, self._watch)

    def _stop(self, name):
        handle = getattr(self, name)
        if handle:
            self.win.after_cancel(handle)
            setattr(self, name, None)

    def _forget(self):
        self._stop("expiry")
        self.until = 0
        self.epoch += 1
        self.checked, self.exists = None, False
        if self.pending and self.pending.kind == "CHECK":
            self._stop("timeout")
            self.pending = None

    def _change(self, *_):
        if self.syncing or self.closed:
            return
        was_checked = self.checked or (self.pending and self.pending.kind == "CHECK")
        self._forget()
        if was_checked:
            self._note("Contenu modifié. Vérifier à nouveau avant de confirmer.", GOLD)
        self._render()

    def _target_change(self, *_):
        self.loaded = None
        self._show_stored()
        if self.pending and self.pending.kind == "VIEW" and self.pending.ident:
            self.pending = None
            self._stop("timeout")
            self._note("Numéro modifié. Relire la macro voulue.")
        self._change()

    def _pick(self, *_):
        picked = self.macros.selection()
        if picked and picked[0] != self.target.get() and not self.pending and not self.confirming:
            self.target.set(picked[0])

    def _show_stored(self):
        if self._loaded():
            self.current.configure(text=f"Macro {self.page.ident}  ·  mémorisée", fg=LIVE)
            self.stored.show(("", step, DIM) for step in self.page.body.split(" ; "))
        else:
            self.current.configure(text="Aucune macro lue", fg=DIM)
            self.stored.show(())

    def _show_page(self, page):
        self.page = page
        self.loaded = page if page and page.body else None
        self._show_stored()
        self.macros.delete(*self.macros.get_children())
        if page:
            for key, (steps, width) in page.rows.items():
                self.macros.insert("", "end", iid=str(key), values=(key, steps, width))
            ids = ", ".join(map(str, page.ids[:6])) or "—"
            if page.selection > 6:
                ids += "…"
            state = "AVEUGLE" if page.blind else "DIRECT"
            self.status.configure(text=f"{state}   ·   Sélection ({page.selection})  {ids}   ·   R{page.revision}",
                                  fg=GOLD if page.blind else LIVE)
            start = page.start + 1 if page.rows else 0
            end = page.start + len(page.rows) if page.rows else 0
            self.counter.configure(text=f"{start}–{end} / {page.total}" if page.total else "Aucune")
        else:
            self.counter.configure(text="—")
            self.status.configure(text="Contexte à relire", fg=DIM)
        self._render()

    def _plan(self):
        op = MODES.get(self.mode.get())
        if not op:
            raise ValueError("Sélectionner une opération.")
        ident = 0 if op == "BATCH" else number(self.target.get(), "Numéro de macro", 1)
        if op in ("RUN", "UNMACRO"):
            if not self._loaded() or self.page.ident != ident:
                raise ValueError("Lire la macro dans la liste avant de la traiter.")
            body = self.page.body
        else:
            body = " ; ".join(self._model().resolve(self.values))
        return Plan(op, ident, body, self.page.revision if self.page else -1, self.epoch)

    def _render(self):
        self._enable()
        try:
            plan = self._plan()
        except ValueError as exc:
            self.summary.configure(text="En attente du contenu", fg=DIM)
            self.preview.show([("", str(exc), DIM)])
            self.impact.configure(text="L’aperçu est local. « Vérifier » demande le contrôle du moteur.",
                                  fg=DIM)
            return
        rows = plan.body.split(" ; ")
        stored = plan.op in ("RUN", "UNMACRO")
        name = f"Macro {plan.ident} lue" if stored else "Brouillon"
        if plan.op == "MACRO":
            name += f" → n° {plan.ident}"
        self.summary.configure(text=f"{name}   ·   {len(rows)} / 64   ·   {len(plan.body.encode())} octets",
                               fg=LIVE if self.checked else INK)
        entries = []
        for i, text in enumerate(rows, 1):
            verb = text.split(" ")[0]
            color = LIVE if verb in ext.PROGRAMMER or verb in ext.SELECTION else GOLD
            entries.append((f"{i:02}    {ext.scope(verb)}", text, color))
        self.preview.show(entries)
        exists = self.exists or (self._loaded() and self.page.ident == plan.ident)
        self.impact.configure(text=_impact(plan, self.page and self.page.blind, exists)
                              if self.page else "Actualiser pour connaître la sélection et le mode du programmeur.",
                              fg=GOLD)

    def _invalidate(self, reason, color=ERROR):
        if self.closed:
            return
        if self.pending and self.pending.kind == "EDIT":
            reason += " Envoi non confirmé, sans répétition automatique."
        self._stop("timeout")
        self.pending = self.origin = None
        self._forget()
        self._show_page(None)
        self._note(reason, color)

    def _request(self, request, command):
        if not self._current() or self.pending:
            self._invalidate("Moteur indisponible. Actualiser.")
            return
        self.pending = request
        self.timeout = self.win.after(10000, self._expired_request, request)
        self._enable()
        try:
            self.desk.dispatch(command)
        except (OSError, ValueError):
            self._invalidate("Échec de l’échange avec le moteur. Actualiser.")

    def _expired_request(self, request):
        if self.pending is request:
            self._invalidate("Délai du moteur dépassé. Actualiser pour vérifier l’état.")

    def _view(self, ident, start):
        if self.pending or self.confirming or self.dialog or self.closed:
            return
        if not self._online():
            self._invalidate("Moteur indisponible. Le brouillon reste local.")
            return
        self._forget()
        self.origin = self.desk.proc
        self._show_page(None)
        request = Request("VIEW", next(TAGS), ident, start)
        self._note("Lecture du contexte et de la bibliothèque…")
        self._request(request, f"ACTIONVIEW {ident} {start} {request.tag}")

    def refresh(self):
        self._view(0, 0)

    def _turn(self, direction):
        if self.page:
            start = self.page.start + direction * PAGE
            if 0 <= start < self.page.total:
                self._view(0, start)

    def read(self):
        try:
            ident = number(self.target.get(), "Numéro de macro", 1)
        except ValueError as exc:
            self._note(str(exc), ERROR)
            return
        self._view(ident, self.page.start if self.page else 0)

    def check(self):
        if self.closed or self.pending or self.confirming or self.dialog:
            return
        if not self.page or not self._current():
            self._invalidate("Actualiser les macros pour vérifier les actions.")
            return
        self._forget()
        self._render()
        try:
            plan = self._plan()
            if plan.op == "MACRO" and plan.ident in self.page.rows and not self._loaded():
                raise ValueError("Numéro déjà utilisé. Lire la macro avant de la remplacer.")
        except ValueError as exc:
            self._note(str(exc), ERROR)
            return
        self._note("Contrôle du moteur en cours. Aucune action appliquée.")
        request = Request("CHECK", next(TAGS), plan=plan)
        self._request(request, f"ACTIONCHECK {plan.revision} {request.tag} {plan.command}")

    def cancel(self):
        if self.closed or self.confirming or (self.pending and self.pending.kind != "CHECK"):
            return
        self._forget()
        self._render()
        self._note("Vérification annulée. Le brouillon est conservé.")

    def _expire(self):
        self._forget()
        self._render()
        self._note("Vérification expirée. Contrôler à nouveau avant de confirmer.", GOLD)

    def _valid(self, plan):
        if (not plan or self.closed or self.pending or self.dialog or not self._current()
                or not self.page or self.checked is not plan or time.monotonic() >= self.until):
            return False
        try:
            return plan == self._plan()
        except ValueError:
            return False

    def apply(self):
        plan = self.checked
        if self.closed or self.pending or self.confirming or self.dialog:
            return
        if not self._valid(plan):
            self._expire()
            return
        action = "Remplacer" if plan.op == "MACRO" and self.exists else PROMPTS[plan.op]
        if plan.ident:
            action += f" la macro {plan.ident}"
        desc = _impact(plan, self.page.blind, self.exists)
        size = plan.body.count(";") + 1
        self.confirming = True
        self._enable()
        try:
            approved = messagebox.askyesno(action, f"{action} ?\n\n{size} action(s) · révision {plan.revision}\n"
                                            f"{desc}\n\nLes actions sont détaillées dans l’aperçu.",
                                            icon="warning", default="no", parent=self.win)
        finally:
            self.confirming = False
            self._enable()
        if self.closed:
            return
        if not approved:
            self.cancel()
            return
        # A native prompt runs a nested event loop. Validate again on its return.
        if not self._valid(plan):
            self._expire()
            return
        self._forget()
        request = Request("EDIT", next(TAGS), plan=plan)
        self._note("Opération envoyée une fois. En attente de la réponse du moteur.", GOLD)
        self._request(request, f"ACTIONEDIT {plan.revision} {request.tag} {plan.command}")

    def receive(self, msg):
        if self.closed:
            return False
        parts = msg.split()
        if len(parts) < 2:
            return False
        if parts[1] == "ACTIONDIFF":
            if self.dialog is not None and hasattr(self.dialog, "receive_diff"):
                self.dialog.receive_diff(msg)
            return True
        request = self.pending
        ack = parts[0] == "OK" and parts[2:3] == ["ACTIONEDIT"]
        if ack:
            kind, rest = "EDIT", parts[3:]
        elif parts[0] in ("OK", "ERR") and parts[1] in ("ACTIONVIEW", "ACTIONCHECK", "ACTIONEDIT"):
            kind, rest = parts[1][6:], parts[2:]
        else:
            revision_changed = (self.page and parts[0] == "OK" and parts[1].startswith("page=")
                                and any(field.startswith("revision=") and
                                        field != f"revision={self.page.revision}" for field in parts[2:]))
            if revision_changed or edited(parts) or (parts[0] == "ERR" and "commande appliquée" in msg):
                if self.page or self.pending:
                    self._invalidate("Le spectacle a changé. Actualiser avant de poursuivre.", GOLD)
            return False
        if not request or request.kind != kind or not rest or rest[0] != f"#{request.tag}":
            if ack or (parts[0] == "ERR" and "commande appliquée" in msg):
                self._invalidate("Autre modification de macro. Actualiser avant de poursuivre.", GOLD)
            return False
        if not self._current():
            self._invalidate("Le moteur a changé. Actualiser avant de poursuivre.")
            return not ack
        self._stop("timeout")
        self.pending = None
        if parts[0] == "ERR":
            reason = " ".join(rest[1:]) or "Demande refusée par le moteur."
            if kind == "CHECK" and "révision" not in reason and "commande appliquée" not in reason:
                self._enable()
                self._note(reason, ERROR)
            else:
                self._invalidate(f"{reason}  ·  Actualiser, aucun renvoi automatique.")
            return True
        try:
            if kind == "VIEW":
                page = action_page(rest[1:], request.ident, request.start)
                self._show_page(page)
                if page.ident and not page.body:
                    self._note(f"Numéro {page.ident} libre. Le brouillon reste inchangé.")
                elif page.ident:
                    self._note(f"Macro {page.ident} lue. Choisir l’opération à vérifier.")
                else:
                    self._note("Lire une macro ou préparer un brouillon. La vérification est sans effet.")
            elif kind == "CHECK":
                plan = request.plan
                if not self.page or plan != self._plan():
                    raise ValueError("Brouillon ou contexte modifié. Nouvelle vérification requise.")
                exists = check_reply(rest[1:], plan, self.page)
                if exists and not self._loaded():
                    raise ValueError("Macro existante. Lire sa définition avant de la traiter.")
                self.checked, self.exists = plan, exists
                self.until = time.monotonic() + TTL
                self.expiry = self.win.after(TTL * 1000, self._expire)
                self._render()
                message = ("Structure contrôlée, sans simulation d’exécution." if plan.op == "MACRO"
                           else "Définition vérifiée." if plan.op == "UNMACRO"
                           else "Simulation acceptée, sans modification du spectacle.")
                self._note(message + " Relire l’aperçu avant de confirmer dans les 60 secondes.", LIVE)
            else:
                values = _values(rest[1:], ("id", "revision"))
                plan = request.plan
                if (not ack or parts[1] != plan.op or values["id"] != str(plan.ident)
                        or values["revision"] != str(plan.revision + 1)):
                    raise ValueError("Résultat incertain. Actualiser, aucun renvoi automatique.")
                self._view(0, 0)
        except ValueError as exc:
            self._invalidate(str(exc))
        return not ack

    def request_close(self):
        if self.dialog is not None:
            self.dialog.win.lift()
        elif self._discard(leaving=True) and not self.closed:
            self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        for name in ("timeout", "expiry", "health"):
            self._stop(name)
        self.pending = self.checked = self.page = self.loaded = None
        if self.dialog is not None:
            self.dialog.close()
        self.win.destroy()
        self.desk.action_editor = None
