"""Recettes d’une cue et aperçu des modifications avant calcul."""
from itertools import count
import re
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cue_number
    from .gridview import (BG, PANEL, DIM, LIVE, GOLD, ERROR, _button,
                           _field, _label, _row, _caption, edited, number, watch_write)
    from .programmer import PAGE, attribute, signed
    from .profiles import ATTRIBUTES
else:
    import surface_cue_number as cue_number
    from gridview import (BG, PANEL, DIM, LIVE, GOLD, ERROR, _button,
                          _field, _label, _row, _caption, edited, number, watch_write)
    from programmer import PAGE, attribute, signed
    from profiles import ATTRIBUTES

REQUESTS = count(1)
ENGINE_CHANGED = "Liaison ou moteur modifié. Actualiser la cue."
MODES = {"Fusion figée": "MERGE", "Remplacement figé": "REPLACE", "Dynamique": "AUTO"}
KINDS = {"ABS": "Absolu", "REL": "Relatif"}
ACTIONS = {"KEEP": "Manuel gardé", "ERASE": "Manuel effacé", "DROP": "Calcul retiré",
           "ADD": "Ajout", "UPDATE": "Mise à jour", "SAME": "Identique"}
HELP = {
    "MERGE": "Figer les appareils ciblés. Garder les liens aux presets et les saisies manuelles.",
    "REPLACE": "Figer les appareils ciblés et effacer les saisies de cette cue, même hors collision.",
    "AUTO": "Suivre les groupes au prochain GO et conserver les saisies manuelles.",
}


class Row(NamedTuple):
    group: int
    preset: int
    offset: int
    kind: str
    attr: str


class RecipePage(NamedTuple):
    cue: str
    exists: bool
    mode: str
    stale: bool
    start: int
    total: int
    revision: int
    rows: dict


class Preview(NamedTuple):
    cue: str
    mode: str
    start: int
    total: int
    erased: int
    dropped: int
    collisions: int
    revision: int
    rows: dict


def address(seq, cue):
    # Preserve integer input with leading zeros, including older local drafts.
    value = (number(cue, "Cue", 1) if type(cue) is str and cue.isdecimal()
             else cue_number.parse_input(cue))
    return f"{number(seq, 'Séquence', 1)}:{value}"


def _fields(parts, names, cue, start, maximum):
    cue_number.parse_address(cue)
    if not len(names) + 1 <= len(parts) <= len(names) + PAGE + 1:
        raise ValueError("Page tronquée ou trop longue.")
    fields = {}
    for key, item in zip((*names, "revision"), parts[:len(names)] + parts[-1:]):
        name, sep, value = item.partition("=")
        if name != key or not sep:
            raise ValueError(f"Champ {key} absent.")
        fields[key] = value
    total = number(fields["total"], "Nombre de lignes", 0, maximum)
    records = parts[len(names):-1]
    if (fields["cue"] != cue or start % PAGE or number(fields["start"], "Début", 0, maximum) != start
            or len(records) != min(PAGE, max(0, total - start))):
        raise ValueError("Adresse, position ou nombre de lignes incohérent.")
    revision = number(fields["revision"], "Révision", 0, 2**64 - 1)
    return fields, total, revision, records


def recipes(parts, cue, start):
    fields, total, revision, records = _fields(
        parts, ("cue", "exists", "mode", "stale", "start", "total"), cue, start, 65535)
    exists = bool(number(fields["exists"], "Présence", 0, 1))
    stale = bool(number(fields["stale"], "Calcul à refaire", 0, 1))
    mode = fields["mode"]
    if (mode not in ("AUTO", "COOKED") or (mode == "AUTO" and stale)
            or (not exists and (total or mode != "AUTO"))):
        raise ValueError("État de recette incohérent.")
    rows = {}
    previous = 0
    for index, item in enumerate(records, start):
        parts = item.split("@")
        if len(parts) != 6:
            raise ValueError("Ligne de recette incomplète.")
        row, group, preset, delta, kind, attr = parts
        ident = number(row, "Ligne", 1)
        if (ident <= previous or kind not in KINDS
                or not index < ident <= 65536 - total + index):
            raise ValueError("Lignes désordonnées, dupliquées ou invalides.")
        rows[ident] = Row(number(group, "Groupe", 1), number(preset, "Preset", 1),
                          signed(delta), kind, attribute(attr))
        previous = ident
    return RecipePage(cue, exists, mode, stale, start, total, revision, rows)


def preview(parts, cue, start, mode):
    fields, total, revision, records = _fields(
        parts, ("cue", "mode", "start", "total", "erased", "dropped", "collisions"),
        cue, start, 2 * 65535 * len(ATTRIBUTES))
    erased, dropped, collisions = (number(fields[k], "Compteur", 0, total)
                                   for k in ("erased", "dropped", "collisions"))
    if (fields["mode"] != mode or mode not in HELP or erased + dropped > total
            or (erased and mode != "REPLACE")
            or collisions > (erased if mode == "REPLACE" else total - dropped)):
        raise ValueError("Mode de calcul ou compteurs incohérents.")
    rows = {}
    previous = None
    for item in records:
        parts = item.split("@")
        if len(parts) != 5:
            raise ValueError("Ligne d’aperçu incomplète.")
        ident, attr, layer, change, proposal = parts
        key = number(ident, "Appareil", 1), attribute(attr), layer
        if (previous and key <= previous) or layer not in KINDS or change not in ACTIONS:
            raise ValueError("Ligne d’aperçu répétée ou invalide.")
        previous = key
        manual = change in ("KEEP", "ERASE")
        if manual and ((change == "ERASE") != (mode == "REPLACE")):
            raise ValueError("Le sort des saisies ne correspond pas au mode demandé.")
        if proposal != "-":
            if not proposal.startswith("P") or change == "DROP":
                raise ValueError("Proposition inattendue.")
            p, _, d = proposal[1:].partition(":")
            number(p, "Preset", 1)
            signed(d)
        elif not manual and change != "DROP":
            raise ValueError("Proposition manquante.")
        rows[key] = (change, proposal)
    check = Preview(cue, mode, start, total, erased, dropped, collisions, revision, rows)
    _counts(check, rows)
    return check


def _counts(check, rows):
    # Ce qui reste à justifier par les pages encore invisibles doit y tenir.
    rest = check.total - len(rows)
    erased, dropped, overlaps = check.erased, check.dropped, check.collisions
    for change, proposal in rows.values():
        erased -= change == "ERASE"
        dropped -= change == "DROP"
        overlaps -= change in ("ERASE", "KEEP") and proposal != "-"
    if (min(erased, dropped, overlaps) < 0 or max(erased, overlaps) + dropped > rest
            or (check.mode == "REPLACE" and overlaps > erased)):
        raise ValueError("Les compteurs ne concordent pas avec la page de calcul.")


class Recipes:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=14, pady=10)
        self.win.title("GrandFA   /   Recettes de cue")
        width = min(1090, max(1000, self.win.winfo_screenwidth()-20))
        self.win.geometry(f"{width}x680")
        self.win.minsize(1000, 620)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.closed = self.syncing = False
        self.batch = self.process = None
        self.target = self.page = self.check = self.chosen = None
        self.pending = self.sending = self.feedback = self.confirm = None
        self.timer = self.health = self.reload_task = self.confirm_task = self.focus_task = None
        self.search = self.available = None
        self.start = 0
        self.sequence = tk.StringVar(self.win, "1")
        self.cue = tk.StringVar(self.win)
        self.mode = tk.StringVar(self.win, next(iter(MODES)))
        self.line = tk.StringVar(self.win)
        self.group = tk.StringVar(self.win)
        self.preset = tk.StringVar(self.win)
        self.offset = tk.StringVar(self.win)
        self.form = self.line, self.group, self.preset, self.offset
        self.tables, self.pages, self.nav = [], [], []
        self._layout()
        for var in (self.sequence, self.cue):
            watch_write(self.win, var, self._address_changed)
        for var in self.form:
            watch_write(self.win, var, self._changed)
        watch_write(self.win, self.mode, self._changed)
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Deactivate>", self.cancel)
        self.win.bind("<FocusOut>", self._focus_out)
        self._forget()
        self._enable()
        self.say("Saisir une séquence et une cue puis choisir Ouvrir. Cette fenêtre n’envoie aucun GO.")

    def _layout(self):
        top = _row(self.win)
        self.inputs = []
        for label, var in (("Séquence", self.sequence), ("Cue", self.cue)):
            _caption(top, label)
            field = _field(top, var, 9 if var is self.cue else 6)
            field.bind("<Return>", lambda _: self.open())
            self.inputs.append(field)
        self.open_button = _button(top, "Ouvrir", self.open)
        self.status = _label(top, "Aucune cue", GOLD, -14, width=1, anchor="w", wraplength=225)
        self.status.pack(side="left", fill="x", expand=True, padx=10)
        _button(top, "Groupes…", self.desk.open_gridview)
        _button(top, "Presets…", self.desk.open_programmer)
        self.refresh_button = _button(top, "Actualiser", self.refresh)
        self.hint = _label(self.win, color=DIM, anchor="w", wraplength=950, justify="left", height=2)
        self.hint.pack(side="bottom", fill="x", pady=(6, 0))
        area = tk.Frame(self.win, bg=BG)
        area.pack(fill="both", expand=True, pady=(7, 0))
        area.rowconfigure(0, weight=1)
        ttk.Style(self.win).configure("Recipes.Treeview", rowheight=30, font=("Helvetica", 13))
        for i, title in enumerate(("Lignes de recette", "Aperçu du calcul")):
            area.columnconfigure(i, weight=1, uniform="panes")
            pane = tk.Frame(area, bg=PANEL, padx=9, pady=9)
            pane.grid(row=0, column=i, sticky="nsew", padx=(6*i, 6*(1-i)))
            top = _row(pane)
            _label(top, title, size=16).pack(side="left")
            label = _label(top, color=DIM, anchor="e")
            label.pack(side="left", fill="x", expand=True, padx=5)
            self.pages.append(label)
            self.nav.append([_button(top, arrow, lambda i=i, d=d: self.turn(i, d))
                             for d, arrow in ((-1, "‹"), (1, "›"))])
            if not i:
                self._editor(pane)
                columns = (("N°", 49), ("Groupe", 65), ("Preset", 65), ("Type", 64),
                           ("Attribut", 87), ("Décalage", 78))
            else:
                self._calculator(pane)
                columns = (("ID", 48), ("Attribut", 87), ("Type", 66),
                           ("Décision", 112), ("Proposition", 107))
            box = tk.Frame(pane, bg=PANEL)
            box.pack(fill="both", expand=True, pady=(3, 5))
            tree = ttk.Treeview(box, show="headings", selectmode="browse", height=4,
                                columns=[name for name, _ in columns], style="Recipes.Treeview")
            for name, width in columns:
                tree.heading(name, text=name, anchor="center")
                tree.column(name, width=width, minwidth=42, anchor="center")
            bar = ttk.Scrollbar(box, command=tree.yview, orient="vertical")
            tree.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            tree.pack(fill="both", expand=True)
            self.tables.append(tree)
        self.tables[0].bind("<<TreeviewSelect>>", self._pick)
        self.tables[1].bind("<<TreeviewSelect>>", self._explain)
        self.tables[1].tag_configure("erase", foreground=BG, background=ERROR)
        self.tables[1].tag_configure("collision", foreground=BG, background=GOLD)

    def _editor(self, pane):
        box = tk.Frame(pane, bg=PANEL)
        box.pack(side="bottom", fill="x")
        self.context = _label(box, "Pour une même cible, la dernière ligne par numéro l’emporte.",
                              DIM, 12, anchor="w", justify="left", height=2, wraplength=440)
        self.context.pack(fill="x")
        row = _row(box)
        _caption(row, "Ligne")
        field = _field(row, self.line, 6)
        field.bind("<Return>", lambda _: self.find())
        self.entries = [field]
        self.find_button = _button(row, "Chercher", self.find, True)
        self.new_button = _button(row, "Effacer la saisie", self.new, True)
        row = _row(box)
        for title, var in (("Groupe", self.group), ("Preset", self.preset), ("Décalage", self.offset)):
            _caption(row, title)
            width = 6 if var is self.offset else 5  # sign, then up to five digits
            self.entries.append(_field(row, var, width, stretch=True))
        _label(box, "Groupe et preset par numéro. Le décalage signé est facultatif.",
               DIM, 12, anchor="w", justify="left", height=2, wraplength=440).pack(fill="x")
        row = _row(box)
        self.save_button = _button(row, "Mémoriser la ligne", self.store, True)
        self.delete_button = _button(row, "Retirer la ligne", self.remove, True)

    def _calculator(self, pane):
        box = tk.Frame(pane, bg=PANEL)
        box.pack(side="bottom", fill="x")
        self.totals = _label(box, color=GOLD, size=13, anchor="w", justify="left", height=2, wraplength=442)
        self.totals.pack(fill="x")
        row = _row(box)
        _caption(row, "Mode")
        self.picker = _field(row, self.mode, 16, tuple(MODES), False, True)
        self.inspect_button = _button(row, "Prévisualiser", self.inspect, True)
        self.guidance = _label(box, color=DIM, size=12, anchor="w", justify="left", height=2, wraplength=440)
        self.guidance.pack(fill="x", pady=4)
        _label(box, "Une collision oppose une proposition à une saisie manuelle.",
               DIM, 12, anchor="w", justify="left", height=2, wraplength=440).pack(fill="x")
        apply = _row(box)
        self.apply_button = _button(apply, "Appliquer le calcul", self.apply, True)
        self.batch_button = _button(apply, "Lot de cues…", self.open_batch, True)
        self.edit_buttons = self.save_button, self.delete_button, self.inspect_button, self.apply_button
        for button in self.edit_buttons:
            button.bind("<ButtonPress-1>", self._check_press)
            button.bind("<KeyPress-space>", self._check_press)

    def open_batch(self):
        if self.closed:
            return
        if self.batch:
            self.batch.win.lift()
            return self.batch
        if self.pending or self.sending or self.reload_task or self.confirm:
            self.say("Terminer la demande ou annuler la confirmation avant la revue de séquence.", GOLD)
            return
        if self.dirty:
            self.say("Mémoriser la ligne ou effacer la saisie avant de consulter la séquence.", GOLD)
            return
        if not self._online():
            self.say("Liaison avec le moteur interrompue.", ERROR)
            return
        try:
            seq = number(self.sequence.get(), "Séquence", 1)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        if __package__:
            from .recipe_batch import RecipeBatch
        else:
            from recipe_batch import RecipeBatch
        self._forget()
        self._stop("health")
        self.batch = RecipeBatch(self, seq)
        self._enable()
        self.say("Revue de séquence ouverte. Fermer le lot pour modifier une seule cue.")
        self.batch.read()
        return self.batch

    def cancel_batch(self):
        if self.batch:
            self.batch.cancel()

    @property
    def ready(self):
        return bool(self.page and not self.closed and not self.pending and not self.batch
                    and not self.sending and not self.reload_task)

    @property
    def dirty(self):
        if self.page and self.chosen in self.page.rows:
            row = self.page.rows[self.chosen]
            expected = (self.chosen, row.group, row.preset, row.offset)
            return any(v.get() != str(x) for v, x in zip(self.form, expected))
        return any(v.get() for v in self.form)

    def say(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    def _enable(self):
        def enable(widget, condition):
            widget.state(["!disabled"] if condition else ["disabled"])

        ready = self.ready
        verb = self.confirm.split()[0] if self.confirm else ""
        for widget in (*self.inputs, self.open_button):
            enable(widget, not self.sending and not self.batch)
        enable(self.refresh_button, self.target and not self.sending and not self.batch)
        enable(self.batch_button, not (self.pending or self.sending or self.confirm or self.reload_task))
        for widget in (*self.entries, self.picker, self.find_button, self.new_button, self.save_button):
            enable(widget, ready)
        enable(self.delete_button, ready and self.chosen and not self.dirty)
        self.save_button.configure(text="Confirmer le remplacement" if verb == "ROW" else "Mémoriser la ligne")
        self.delete_button.configure(text="Confirmer le retrait" if verb == "UNROW" else "Retirer la ligne")
        for (prev, nxt), page in zip(self.nav, (self.page, self.check)):
            enable(prev, ready and page and page.start)
            enable(nxt, ready and page and page.start + PAGE < page.total)
        mode = MODES.get(self.mode.get())
        self.guidance.configure(text=HELP.get(mode, "Choisir le mode de calcul."),
                                fg=ERROR if mode == "REPLACE" else DIM)
        inspect = (ready and not self.dirty and self.page.exists and mode
                   and (self.page.total or (self.page.mode == "COOKED" and mode == "AUTO")))
        enable(self.inspect_button, inspect)
        enable(self.apply_button, inspect and self.check and self.check.mode == mode)
        label = {"MERGE": "Figer en fusion", "REPLACE": "Remplacer…", "AUTO": "Revenir au dynamique"}
        self.apply_button.configure(text="Confirmer l’effacement" if verb == "COOK"
                                    else label.get(mode, "Appliquer le calcul"))

    def _stop(self, name):
        job = getattr(self, name)
        if job:
            self.win.after_cancel(job)
            setattr(self, name, None)

    def _online(self):
        proc = getattr(self.desk, "proc", None)
        try:
            return not self.closed and not self.desk.closing and proc is not None and proc.poll() is None
        except (ValueError, OSError):
            return False

    def _attached(self):
        if self._online() and self.process is self.desk.proc:
            return True
        if self.page or self.pending or self.sending:
            self._failed(ENGINE_CHANGED)
        return False

    def _check_press(self, _event):
        # À l'appui et à l'action. Le premier moteur peut revenir avant le relâchement.
        if not self.ready or not self._attached():
            return "break"

    def _connection(self):
        self.health = None
        if self.target and self._online() and self.process is self.desk.proc:
            self.health = self.win.after(750, self._connection)
        elif self.target and not self.closed:
            self._failed("Liaison avec le moteur interrompue.")

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.batch:
            self.batch.close()
        for name in ("timer", "health", "reload_task", "confirm_task", "focus_task"):
            self._stop(name)
        if self.desk.recipes is self:
            self.desk.recipes = None
        self.win.destroy()

    def _focus_out(self, _):
        if self.confirm and not self.focus_task and not self.closed:
            self.focus_task = self.win.after_idle(self._check_focus)

    def _check_focus(self):
        self.focus_task = None
        try:
            widget = self.win.focus_displayof()
        except KeyError:
            widget = None
        if not widget or widget.winfo_toplevel() != self.win:
            self.cancel()

    def cancel(self, _=None):
        if self.confirm and not self.closed:
            self._stop("confirm_task")
            self.confirm = None
            self.say("Confirmation annulée. Aucune modification envoyée.")
            self._enable()

    def _forget(self):
        # ttk garde « pressed » même sur un bouton désactivé puis réactivé.
        for button in self.edit_buttons:
            button.state(["!pressed", "!active"])
        self.cancel()
        self.check = None
        self.pages[1].configure(text="")
        self.tables[1].delete(*self.tables[1].get_children())
        self.totals.configure(text="Prévisualiser pour vérifier les collisions et les retraits.", fg=DIM)

    def _clear(self):
        self._stop("timer")
        self._stop("reload_task")
        self.pending = self.sending = self.page = self.search = self.feedback = None
        self.pages[0].configure(text="")
        self.tables[0].delete(*self.tables[0].get_children())
        self.context.configure(text="La dernière ligne par numéro l’emporte pour une même cible.", fg=DIM)
        self._fill(None)

    def _address_changed(self, *_):
        if self.closed:
            return
        self.cancel_batch()
        self.target = None
        self.start = 0
        self._clear()
        self.status.configure(text="Adresse à ouvrir", fg=GOLD)
        self.say("Ouvrir l’adresse pour voir ses lignes.")

    def _changed(self, *_):
        if self.closed or self.syncing:
            return
        if self.chosen and self.line.get() != str(self.chosen):
            self.chosen = None
            self.tables[0].selection_remove(*self.tables[0].selection())
        self._forget()
        self._enable()
        if self.dirty:
            self.say("Saisie locale. Mémoriser la ligne ou effacer la saisie avant de calculer.", GOLD)
        else:
            self.say("Prévisualiser le mode choisi avant de l’appliquer.")

    def _fill(self, ident):
        self._forget()
        self.chosen = ident
        self.available = None
        values = (ident, *self.page.rows[ident][:3]) if ident else ("",) * 4
        self.syncing = True
        try:
            for var, value in zip(self.form, values):
                var.set(value)
        finally:
            self.syncing = False
        self._enable()

    def new(self):
        if not self.ready:
            return
        self.tables[0].selection_remove(*self.tables[0].selection())
        self._fill(None)
        self.say("Saisir un numéro de ligne, un groupe et un preset.")

    def _pick(self, _):
        selection = self.tables[0].selection()
        if not self.ready or not selection:
            return
        self._fill(int(selection[0]))
        self.say(f"Ligne {self.chosen} chargée. Modifier sa saisie ou la retirer.")

    def _failed(self, message):
        self._clear()
        self.status.configure(text="Lecture indisponible", fg=ERROR)
        self.say(message, ERROR)

    def expire(self):
        self._failed("Délai dépassé. Actualiser pour vérifier le résultat. Aucune commande ne sera répétée.")

    def open(self):
        if self.closed or self.sending or self.batch:
            return
        try:
            self.target = address(self.sequence.get(), self.cue.get())
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.start = 0
        self.refresh()

    def refresh(self):
        if self.target and not self.closed and not self.sending and not self.batch:
            self.feedback = self.search = None
            self._read()

    def _read(self, mode=None, start=0):
        if not self.target or self.closed or self.batch:
            return
        if not self._online():
            self._failed("Liaison avec le moteur interrompue.")
            return
        if self.desk.proc is not self.process:
            self._clear()
            self.process = self.desk.proc
            self.start = 0
            if mode:
                self.say("Le moteur a changé. Actualiser la cue.", ERROR)
                return
        self._stop("timer")
        self._stop("reload_task")
        self.cancel()
        if not self.health:
            self.health = self.win.after(750, self._connection)
        verb = "COOKCHECK" if mode else "RECIPES"
        tag = (next(REQUESTS)-1) % (2**32-1) + 1
        if not mode:
            start = self.start
            self._forget()
        self.pending = verb, tag, start, mode
        self.status.configure(text=f"Cue {self.target} · lecture…", fg=GOLD)
        self._enable()
        self.timer = self.win.after(3000, self.expire)
        cmd = f"{verb} {self.target}" + (f" {mode}" if mode else "")
        self.desk.dispatch(f"{cmd} {start} {tag}" + ("" if mode else " CUES3"))

    def _reload(self, reason, color=GOLD):
        if not self.target:
            return
        self._stop("timer")
        self._stop("reload_task")
        self.search = self.pending = self.sending = None
        self.feedback = reason, color
        self.reload_task = self.win.after_idle(self._read)
        self._fill(None)
        self._enable()

    def receive(self, msg):
        if self.closed or self.desk.closing:
            return False
        if self.batch:
            return self.batch.receive(msg)
        private = msg.startswith(("OK COOKPAGE ", "ERR COOKPAGE ", "OK COOKPLAN ", "ERR COOKPLAN "))
        if not self.target or not self._attached():
            return private
        if private:
            return True
        parts = msg.split()
        if len(parts) < 2:
            return False
        state, verb = parts[:2]
        if verb in ("RECIPES", "COOKCHECK"):
            if (not self.pending or self.pending[0] != verb
                    or parts[2:3] != [f"#{self.pending[1]}"]):
                return False
            _, _, start, mode = self.pending
            self.pending = None
            self._stop("timer")
            try:
                if state != "OK":
                    raise ValueError(" ".join(parts[3:])[:200] or "Lecture refusée.")
                if mode:
                    self._show_check(preview(parts[3:], self.target, start, mode))
                else:
                    self._show_rows(recipes(parts[3:], self.target, start))
            except ValueError as exc:
                self._failed(str(exc))
            return True
        if state == "ERR":
            if self.sending and (verb == "RECEDIT" or msg.startswith("ERR commande appliquée")):
                self._reload(" ".join(parts[2:] if verb == "RECEDIT" else parts[1:])[:200], ERROR)
        elif state == "OK":
            if verb.startswith("page="):
                current = re.search(r"\brevision=([0-9]{1,20})\b", msg)
                if self.ready and current and int(current[1]) != self.page.revision:
                    self._reload("Le spectacle a changé. Relire les lignes et refaire l’aperçu.")
            elif self.sending and msg == "OK " + self.sending:
                self._reload({"ROW": "Ligne mémorisée.", "UNROW": "Ligne retirée.",
                              "COOK": "Calcul appliqué. Aucune cue déclenchée."}[verb], LIVE)
            elif edited(parts) and not self.sending:
                self._reload("Modification extérieure. Relire les lignes et refaire l’aperçu.")
        return False

    def _status(self):
        page = self.page
        if not page.exists:
            text = "Adresse libre"
        elif page.stale:
            text = "Figé · à recalculer"
        else:
            text = "Figé" if page.mode == "COOKED" else "Dynamique"
        self.status.configure(text=f"Cue {self.target} · {text}", fg=GOLD if page.stale or not page.exists else LIVE)

    def _table(self, index, page):
        tree = self.tables[index]
        tree.delete(*tree.get_children())
        self.pages[index].configure(text=f"{page.start + 1}–{page.start + len(page.rows)} / {page.total}"
                                    if page.rows else "Vide")
        return tree

    def _show_rows(self, page):
        if self.page and page.revision < self.page.revision:
            raise ValueError("Révision périmée. Actualiser.")
        if self.search and self.search[1:3] != (page.revision, page.total):
            self.search = None
            self.feedback = "Liste modifiée pendant la recherche. Chercher de nouveau la ligne.", GOLD
        if page.start and not page.rows:
            self.start = max(0, (page.total-1)//PAGE)*PAGE
            self._read()
            return
        self.page = page
        self._status()
        if not self.search:
            self._fill(None)
        tree = self._table(0, page)
        for ident, row in page.rows.items():
            tree.insert("", "end", iid=str(ident), values=(
                ident, row.group, row.preset, KINDS[row.kind], row.attr, row.offset))
        text = "La dernière ligne par numéro l’emporte pour une même cible."
        if not page.exists:
            text = "La première ligne créera cette cue avec des temps nuls."
        elif page.stale:
            text = "Les lignes ou les groupes ont changé. Le calcul figé reste en place jusqu’au prochain calcul."
        elif not page.total:
            text = "Cette cue existe sans ligne de recette."
        self.context.configure(text=text, fg=GOLD if page.stale or not page.exists else DIM)
        if self.feedback:
            self.say(*self.feedback)
            self.feedback = None
        else:
            self.say("Sélectionner une ligne ou en saisir une nouvelle. Aucun GO n’est envoyé.")
        if self.search:
            self._seek()
        self._enable()

    def _show_check(self, check):
        if check.revision != self.page.revision:
            self._reload("Révision modifiée pendant le calcul. Refaire l’aperçu.", ERROR)
            return
        if check.mode != MODES.get(self.mode.get()) or self.dirty:
            self._forget()
            self._status()
            self._enable()
            self.say("Saisie modifiée. Refaire l’aperçu.", GOLD)
            return
        if (self.check and self.check[3:7] != check[3:7]) or (check.start and not check.rows):
            raise ValueError("Aperçu incomplet ou compteurs différents entre deux pages.")
        if self.page.total == len(self.page.rows):
            links = {(r.attr, r.kind, f"P{r.preset}:{r.offset}") for r in self.page.rows.values()}
            if any(p != "-" and (attr, kind, p) not in links
                   for (_, attr, kind), (_, p) in check.rows.items()):
                raise ValueError("L’aperçu contient une proposition étrangère aux recettes de cette cue.")
        if self.check and self.check.rows and check.rows:
            older, newer = sorted((self.check, check), key=lambda p: p.start)
            if newer.start > older.start and min(newer.rows) <= max(older.rows):
                raise ValueError("Aperçu désordonné entre deux pages.")
            _counts(check, newer.rows | older.rows)
        self.check = check
        self._status()
        tree = self._table(1, check)
        for (ident, attr, kind), (action, proposal) in check.rows.items():
            tag = "erase" if action == "ERASE" else (
                "collision" if action == "KEEP" and proposal != "-" else "")
            values = ident, attr, KINDS[kind], ACTIONS[action], "—" if proposal == "-" else proposal
            tree.insert("", "end", iid=f"{ident}:{attr}:{kind}", values=values, tags=(tag,) if tag else ())
        self.totals.configure(text=f"Collisions {check.collisions}   ·   Saisies effacées {check.erased}\n"
                              f"Anciennes valeurs calculées retirées {check.dropped}",
                              fg=ERROR if check.erased else GOLD if check.collisions or check.dropped else LIVE)
        self.say(f"Aperçu de toute la cue {self.target}. Les compteurs couvrent toutes les pages. "
                 "P7:-3 indique le preset 7 avec un décalage de −3.")
        self._enable()

    def _explain(self, _):
        selection = self.tables[1].selection()
        if not self.ready or not self.check or not selection:
            return
        self.cancel()
        raw, attr, kind = selection[0].split(":")
        action, proposal = self.check.rows[(int(raw), attr, kind)]
        linked = proposal != "-"
        text = {
            "KEEP": (f"La saisie manuelle reste prioritaire sur {proposal}." if linked else
                     "La saisie manuelle reste en place. Aucune proposition pour cette cible."),
            "ERASE": (f"La saisie manuelle sera remplacée par {proposal}." if linked else
                      "Saisie effacée sans remplacement local. Une valeur héritée peut réapparaître."),
            "DROP": "Ancien calcul retiré. Une valeur héritée peut réapparaître.",
            "ADD": f"Nouveau lien à {proposal}.",
            "UPDATE": f"Le lien calculé devient {proposal}.",
            "SAME": f"Le lien {proposal} est conservé.",
        }[action]
        self.say(f"ID {raw} · {attr} · {KINDS[kind]}   /   {text}", ERROR if action == "ERASE" else DIM)

    def turn(self, index, direction):
        if not self.ready or index not in (0, 1) or direction not in (-1, 1):
            return
        page = self.check if index else self.page
        if not page:
            return
        start = page.start + direction*PAGE
        if 0 <= start < page.total:
            if index:
                self._read(page.mode, start)
            elif self.dirty:
                self.say("Mémoriser la ligne ou effacer la saisie avant de changer de page.", GOLD)
            else:
                self.start = start
                self.refresh()

    def find(self):
        if not self.ready:
            return
        try:
            ident = number(self.line.get(), "Ligne", 1)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self._forget()
        self.available = None
        p = self.page
        self.search = (ident, p.revision, p.total, 0, max(0, (p.total-1)//PAGE))
        self._seek()

    def _seek(self):
        ident, revision, total, lo, hi = self.search
        self.search = None
        page = self.page
        if self.line.get().lstrip("0") != str(ident):
            self.say("Numéro modifié. Chercher de nouveau la ligne.", GOLD)
        elif ident in page.rows:
            self.tables[0].selection_set(str(ident))
            self.tables[0].see(str(ident))
            self._fill(ident)
            self.say(f"Ligne {ident} chargée.")
        else:
            if not page.rows or min(page.rows) < ident < max(page.rows):
                hi = -1
            elif ident < min(page.rows):
                hi = page.start//PAGE - 1
            else:
                lo = page.start//PAGE + 1
            if lo > hi:
                self.available = ident, revision
                self.say(f"Ligne {ident} disponible.", LIVE)
            else:
                self.search = (ident, revision, total, lo, hi)
                self.start = (lo + hi)//2 * PAGE
                self._read()
        self._enable()

    def _guard(self):
        if self.ready and not self._attached():
            raise ValueError(ENGINE_CHANGED)
        if (not self.ready or self.page.cue != self.target
                or self.target != address(self.sequence.get(), self.cue.get())):
            raise ValueError("Ouvrir l’adresse ou attendre la réponse du moteur.")

    def inspect(self):
        if self.closed:
            return
        try:
            self._guard()
            if self.dirty:
                raise ValueError("Mémoriser la ligne ou effacer la saisie avant le calcul.")
            mode = MODES.get(self.mode.get())
            if not mode:
                raise ValueError("Choisir le mode de calcul.")
            if not self.page.total and not (self.page.mode == "COOKED" and mode == "AUTO"):
                raise ValueError("Aucune ligne de recette à calculer.")
            self._forget()
            self._read(mode)
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def _action(self, prepare):
        if self.closed:
            return
        try:
            self._guard()
            command, warning = prepare()
            if warning and self.confirm != command:
                self.cancel()
                self.confirm = command
                self.confirm_task = self.win.after(8000, self.cancel)
                self.say(warning + " Confirmer dans les 8 s ou annuler avec Échap.", ERROR)
                self._enable()
                return
            self.cancel()
            self.sending = command
            self.status.configure(text=f"Cue {self.target} · validation…", fg=GOLD)
            self.say("Validation en cours. Aucune commande de lecture envoyée.")
            self._enable()
            self.timer = self.win.after(3000, self.expire)
            self.desk.dispatch(f"RECEDIT {self.page.revision} {command}")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def store(self):
        def prepare():
            ident = number(self.line.get(), "Ligne", 1)
            group = number(self.group.get(), "Groupe", 1)
            preset = number(self.preset.get(), "Preset", 1)
            delta = signed(self.offset.get() or "0")
            page = self.page
            row = page.rows.get(ident)
            warning = ""
            if row:
                if self.chosen != ident:
                    raise ValueError("Ligne occupée. La sélectionner avant de la remplacer.")
                if row[:3] == (group, preset, delta):
                    raise ValueError("Ligne inchangée.")
                warning = (f"Remplacer la ligne {ident} de la cue {self.target} "
                           f"(G{row.group}, P{row.preset}, {row.offset}) par G{group}, P{preset}, {delta} ?")
            elif page.rows and (ident, page.revision) != self.available:
                if ((page.start and ident < min(page.rows))
                        or (page.start+PAGE < page.total and ident > max(page.rows))):
                    raise ValueError("Numéro hors de cette page. Utiliser Chercher pour vérifier la ligne.")
            cmd = f"ROW {self.target} {ident} {group} {preset}"
            return cmd + (f" OFFSET {delta}" if delta else ""), warning
        self._action(prepare)

    def remove(self):
        def prepare():
            if self.chosen not in self.page.rows or self.dirty:
                raise ValueError("Sélectionner la ligne à retirer, sans modifier sa saisie.")
            row = self.page.rows[self.chosen]
            return (f"UNROW {self.target} {self.chosen}",
                    f"Retirer la ligne {self.chosen} de la cue {self.target} (G{row.group}, P{row.preset}) ?")
        self._action(prepare)

    def apply(self):
        def prepare():
            check = self.check
            if (not check or self.dirty or check.cue != self.target or check.revision != self.page.revision
                    or MODES.get(self.mode.get()) != check.mode):
                raise ValueError("Prévisualiser le mode choisi avant de l’appliquer.")
            cmd = f"COOK {self.target} {check.mode}"
            if check.mode == "REPLACE":
                return cmd + " CONFIRM", (f"Cue {self.target} · effacer {check.erased} saisies manuelles, "
                                         f"dont {check.collisions} en collision, et retirer "
                                         f"{check.dropped} anciennes valeurs calculées ?")
            return cmd, ""
        self._action(prepare)
