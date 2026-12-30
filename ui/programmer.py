"""Deux pages cohérentes pour le programmeur actif et les presets globaux."""
from itertools import count
import re
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .profiles import ATTRIBUTES
    from .gridview import (BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, _button,
                           _field, _label, _row, _caption, edited, number, watch_write)
else:
    from profiles import ATTRIBUTES
    from gridview import (BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, _button,
                          _field, _label, _row, _caption, edited, number, watch_write)


PAGE = 128
REQUESTS = count(1)
KINDS = {"Absolu": "ABS", "Relatif": "REL"}
LAYERS = ("Absolu", "Relatif", "Trim direct")
TABLES = ("PROGRAMMER", "PRESETS")


class Preset(NamedTuple):
    ident: int
    kind: str
    attr: str
    value: int

    @property
    def title(self):
        return "Absolu" if self.kind == "ABS" else "Relatif"

    def command(self):
        return f"PRESET {self.ident} {'REL ' if self.kind == 'REL' else ''}{self.attr} {self.value}"


class Page(NamedTuple):
    start: int
    total: int
    revision: int
    rows: dict
    blind: bool = False
    selection: int = 0
    ids: tuple = ()


def signed(text):
    if not re.fullmatch(r"[+-]?[0-9]{1,5}", text) or abs(int(text)) > 65535:
        raise ValueError("Valeur entière attendue entre −65 535 et +65 535.")
    return int(text)


def attribute(text):
    if text not in ATTRIBUTES:
        raise ValueError("Choisir un attribut de la liste.")
    return text


def _cell(text, layer):
    if text == "-":
        return text
    if layer == 0:
        if text == "PHASER":
            return text
        if text.startswith("CYCLE"):
            number(text[5:], "Cycle", 1)
            return text
    if layer == 1 and text.startswith("CYCLE"):
        parts = text[5:].split(":")
        if len(parts) != 3 or not re.fullmatch(r"FREE|TC|SYNC(?:[1-9]|1[0-6])", parts[2]):
            raise ValueError("Cycle relatif illisible.")
        number(parts[0], "Cycle", 1)
        number(parts[1], "Phase", 0, 359)
        return text
    if layer != 2 and text.startswith("P"):
        ident, _, offset = text[1:].partition(":")
        number(ident, "Preset", 1)
        signed(offset)
    elif layer == 0:
        number(text, "Absolu")
    else:
        signed(text)
    return text


def caption(cell, detail=False):
    if cell == "-":
        return "—"
    if cell.startswith("CYCLE") and ":" in cell:
        ident, angle, clock = cell[5:].split(":")
        return f"Cycle {ident} · {angle}° · {clock}" if detail else f"± Cycle {ident}"
    return cell


def read_page(table, fields, requested):
    """Vérifier la page entière avant d’en présenter une seule ligne."""
    program = table == "PROGRAMMER"
    head = 5 if program else 2
    if table not in TABLES or not head + 1 <= len(fields) <= head + PAGE + 1:
        raise ValueError("Page du programmeur incomplète ou trop longue.")

    def field(index, name):
        key, sep, value = fields[index].partition("=")
        if not sep or key != name:
            raise ValueError(f"Champ {name} absent.")
        return value

    limit = 65535 * len(ATTRIBUTES) if program else 65535
    start = number(field(0, "start"), "Début", 0, limit)
    total = number(field(1, "total"), "Total", 0, limit)
    revision = number(field(-1, "revision"), "Révision", 0, 2**64 - 1)
    if (start != requested or start % PAGE
            or len(fields) - head - 1 != min(PAGE, max(0, total - start))):
        raise ValueError("Page incomplète ou décalée. Actualiser.")
    blind, selected, ids = False, 0, ()
    if program:
        blind = bool(number(field(2, "blind"), "Mode", 0, 1))
        selected = number(field(3, "selection"), "Sélection")
        raw = field(4, "ids")
        if raw != "-":
            ids = tuple(number(i, "ID", 1) for i in raw.split(",", 12))
        if len(ids) != min(12, selected) or len(set(ids)) != len(ids):
            raise ValueError("Liste de sélection incohérente.")
    rows = {}
    previous = 0
    for token in fields[head:-1]:
        parts = token.split("@")
        if len(parts) != (5 if program else 4):
            raise ValueError("Ligne tronquée ou illisible.")
        ident = number(parts[0], "ID", 1)
        if program:
            key = (ident, attribute(parts[1]))
            cells = tuple(_cell(value, i) for i, value in enumerate(parts[2:]))
            if (key in rows or previous > ident or cells == ("-", "-", "-")
                    or (blind and cells[2] != "-")):
                raise ValueError("Lignes de programmeur incohérentes.")
            rows[key] = cells
        else:
            kind = parts[1]
            index = start + len(rows)
            if (ident <= previous or kind not in KINDS.values()
                    or not index < ident <= 65536 - total + index):
                raise ValueError("Liste de presets non triée, dupliquée ou invalide.")
            value = number(parts[3], "Absolu") if kind == "ABS" else signed(parts[3])
            rows[ident] = Preset(ident, kind, attribute(parts[2]), value)
        previous = ident
    return Page(start, total, revision, rows, blind, selected, ids)


class Programmer:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=14, pady=5)
        self.win.title("GrandFA   /   Programmeur et presets")
        self.win.geometry("1050x674")
        self.win.minsize(970, 620)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.ready = self.closed = False
        self.program = self.presets = None
        self.starts = [0, 0]
        self.view_tag = self.sending = self.timer = self.reload_task = self.health = None
        self.incoming = {}
        self.chosen = self.confirm = self.feedback = self.search = self.available = None
        self.confirm_task = self.focus_task = None
        self.tables, self.pages, self.nav = [], [], []
        self.layer = tk.StringVar(self.win, LAYERS[0])
        self.attr = tk.StringVar(self.win, "DIM")
        self.value = tk.StringVar(self.win)
        self.end = tk.StringVar(self.win)
        self.pid = tk.StringVar(self.win)
        self.kind = tk.StringVar(self.win, "Absolu")
        self.pattr = tk.StringVar(self.win, "DIM")
        self.pvalue = tk.StringVar(self.win)
        self.offset = tk.StringVar(self.win)
        self._layout()
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Deactivate>", self.cancel)
        self.win.bind("<FocusOut>", self._focus_out)
        for var in (self.layer, self.attr, self.value, self.end, self.pid,
                    self.kind, self.pattr, self.pvalue, self.offset):
            watch_write(self.win, var, self._changed)
        self.refresh()

    def _layout(self):
        top = _row(self.win)
        self.mode = _label(top, "Lecture…", GOLD, 17)
        self.mode.pack(side="left", padx=(0, 12))
        self.summary = _label(top, color=INK, anchor="w", justify="left", wraplength=320, height=3)
        self.summary.pack(side="left", fill="x", expand=True)
        _button(top, "Grille…", self.desk.open_gridview)
        self.mode_button = _button(top, "Passer en aveugle", self.toggle)
        self.clear_button = _button(top, "Vider tout", self.clear)
        self.refresh_button = _button(top, "Actualiser", self.refresh)
        self.hint = _label(self.win, color=DIM, anchor="w", justify="left", wraplength=890, height=2)
        self.hint.pack(side="bottom", fill="x", pady=(6, 0))
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=(7, 0))
        body.rowconfigure(0, weight=1)
        ttk.Style(self.win).configure("Programmer.Treeview", rowheight=30, font=("Helvetica", 13))
        for i, title in enumerate(("Programmeur actif", "Presets globaux")):
            body.columnconfigure(i, weight=1, uniform="views")
            pane = tk.Frame(body, bg=PANEL, padx=10, pady=6)
            pane.grid(row=0, column=i, sticky="nsew", padx=(6*i, 6*(1-i)))
            header = _row(pane)
            _label(header, title, INK, 16).pack(side="left")
            page = _label(header, color=DIM, anchor="e")
            page.pack(side="left", fill="x", expand=True, padx=6)
            self.pages.append(page)
            self.nav.append([_button(header, arrow, lambda i=i, d=d: self.turn(i, d))
                             for d, arrow in ((-1, "‹"), (1, "›"))])
            if not i:
                self._levels(pane)
                cols = (("ID", 50), ("Attribut", 89), ("Absolu", 109), ("Relatif", 109), ("Trim", 63))
            else:
                self._library(pane)
                cols = (("N°", 70), ("Type", 90), ("Attribut", 100), ("Valeur", 100))
            box = tk.Frame(pane, bg=PANEL)
            box.pack(fill="both", expand=True, pady=(4, 6))
            tree = ttk.Treeview(box, show="headings", selectmode="browse", height=6,
                                columns=[name for name, _ in cols], style="Programmer.Treeview")
            for name, width in cols:
                tree.heading(name, text=name, anchor="center")
                tree.column(name, width=width, anchor="center", minwidth=40)
            bar = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            tree.pack(fill="both", expand=True)
            tree.bind("<<TreeviewSelect>>", self._pick_preset if i else self._inspect)
            self.tables.append(tree)

    def _levels(self, pane):
        panel = tk.Frame(pane, bg=PANEL)
        panel.pack(side="bottom", fill="x")
        self.detail = _label(panel, color=DIM, size=12, anchor="w", justify="left",
                             wraplength=410, height=2)
        self.detail.pack(fill="x", pady=2)
        row = _row(panel)
        _caption(row, "Attribut")
        _field(row, self.attr, 10, ATTRIBUTES, False, True)
        _caption(row, "Couche")
        _field(row, self.layer, 11, LAYERS, False, True)
        row = _row(panel)
        _caption(row, "Valeur")
        _field(row, self.value, 7, stretch=True)
        _caption(row, "Jusqu’à")
        self.end_box = _field(row, self.end, 7, stretch=True)
        _button(row, "Valeur seule", lambda: self.end.set(""))
        self.range_info = _label(panel, color=DIM, size=12, anchor="w", justify="left",
                                 wraplength=410, height=2)
        self.range_info.pack(fill="x", pady=3)
        row = _row(panel)
        self.apply_button = _button(row, "Appliquer à la sélection", self.apply, True)
        self.remove_button = _button(row, "Retirer la couche", self.remove, True)

    def _library(self, pane):
        panel = tk.Frame(pane, bg=PANEL)
        panel.pack(side="bottom", fill="x")
        self.pdetail = _label(panel, color=GOLD, size=12, anchor="w", justify="left",
                              wraplength=410, height=2)
        self.pdetail.pack(fill="x", pady=2)
        row = _row(panel)
        _caption(row, "N°")
        _field(row, self.pid, 6).bind("<Return>", lambda _: self.find())
        self.find_button = _button(row, "Chercher", self.find, True)
        _button(row, "Nouveau", self.new)
        self.store_button = _button(row, "Mémoriser", self.store, True)
        row = _row(panel)
        _field(row, self.kind, 7, tuple(KINDS), False, True)
        _field(row, self.pattr, 10, ATTRIBUTES, False, True)
        _caption(row, "Valeur")
        _field(row, self.pvalue, 7, stretch=True)
        _label(panel, "Un lien suit le preset. Une copie garde la valeur actuelle.\n"
               "Le décalage signé s’ajoute uniquement au rappel.",
               DIM, 12, anchor="w", justify="left", height=2).pack(fill="x", pady=3)
        row = _row(panel)
        _caption(row, "Décalage")
        _field(row, self.offset, 7)
        self.link_button = _button(row, "Lier", self.use, True)
        self.copy_button = _button(row, "Copier", lambda: self.use(True), True)
        self.references_button = _button(row, "Usages…", self._references, True)

    def _references(self):
        if self.ready and self.chosen:
            self.desk.open_preset_refs(self.chosen.ident)

    def say(self, message, color=DIM):
        self.hint.configure(text=message, fg=color)

    def _cancel(self, key):
        task = getattr(self, key)
        if task:
            self.win.after_cancel(task)
            setattr(self, key, None)

    def _online(self):
        proc = getattr(self.desk, "proc", None)
        return not self.closed and not self.desk.closing and proc is not None and proc.poll() is None

    def _connection(self):
        self.health = None
        if self._online():
            self.health = self.win.after(750, self._connection)
        elif not self.closed:
            self._failed("Liaison avec le moteur interrompue.")

    def close(self):
        if self.closed:
            return
        self.closed = True
        for key in ("timer", "reload_task", "health", "confirm_task", "focus_task"):
            self._cancel(key)
        if self.desk.programmer is self:
            self.desk.programmer = None
        self.win.destroy()

    def _focus_out(self, _):
        # FocusOut est également envoyé entre deux contrôles du même éditeur.
        if self.confirm and not self.closed and not self.focus_task:
            self.focus_task = self.win.after_idle(self._check_focus)

    def _check_focus(self):
        self.focus_task = None
        try:
            target = self.win.focus_displayof()
        except KeyError:  # fenêtre native d’une liste déroulante
            target = None
        if not target or target.winfo_toplevel() != self.win:
            self.cancel()

    def _arm(self, target):
        self._cancel("confirm_task")
        self.confirm = target
        self.confirm_task = self.win.after(8000, self.cancel)
        self._enable()

    def cancel(self, _=None):
        if self.closed or not self.confirm:
            return
        self._cancel("confirm_task")
        self.confirm = None
        self.say("Confirmation annulée. Aucune modification envoyée.")
        self._enable()

    def _changed(self, *_):
        if self.closed:
            return
        self.cancel()
        if self.search:
            self.search = None
            self.feedback = "Recherche interrompue après modification de la saisie.", GOLD
        if self.chosen and self.pid.get() != str(self.chosen.ident):
            self._deselect()
        self._enable()

    def _deselect(self):
        self.chosen = None
        tree = self.tables[1]
        tree.selection_remove(*tree.selection())

    def _enable(self):
        def enable(widget, active):
            widget.state(["!disabled"] if active else ["disabled"])

        selected = self.ready and self.program.selection
        blind = self.ready and self.program.blind
        trim = self.layer.get() == "Trim direct"
        if trim:
            info = "Trim signé de −65 535 à +65 535. Direct uniquement, une valeur fixe."
        else:
            info = ("Absolu de 0 à 65 535." if self.layer.get() == "Absolu"
                    else "Relatif de −65 535 à +65 535.")
            info += " La seconde valeur répartit un dégradé selon la grille."
        self.range_info.configure(text=info)
        enable(self.end_box, not trim)
        enable(self.mode_button, self.ready)
        self.mode_button.configure(text="Quitter Preview" if blind else "Preview · Mémoire séparée")
        enable(self.refresh_button, not self.sending)
        enable(self.clear_button, self.ready)
        self.clear_button.configure(text="Confirmer le vidage" if self.confirm == "CLEAR" else "Vider tout")
        for widget in (self.apply_button, self.remove_button):
            enable(widget, selected and not (trim and blind))
        for (back, forward), page in zip(self.nav, (self.program, self.presets)):
            enable(back, self.ready and page.start > 0)
            enable(forward, self.ready and page.start + PAGE < page.total)
        enable(self.find_button, self.ready)
        enable(self.references_button, self.ready and self.chosen is not None)
        enable(self.store_button, self.ready and not (blind and self.chosen))
        self.store_button.configure(text="Remplacer" if isinstance(self.confirm, Preset) else "Mémoriser")
        try:
            matching = self.chosen is not None and self.chosen == self._draft()
        except ValueError:
            matching = False
        for widget in (self.link_button, self.copy_button):
            enable(widget, matching and selected)
        if self.chosen:
            p = self.chosen
            text = f"P{p.ident} · {p.title} {p.attr} · {p.value}"
            if blind:
                text += "  ·  Remplacement réservé au direct."
            elif not matching:
                text += "  ·  Saisie modifiée. Relire la ligne avant rappel."
        else:
            text = "Sélectionner un preset pour le rappeler, ou saisir un nouveau numéro."
        self.pdetail.configure(text=text)

    def _lock(self):
        self.ready = False
        self._cancel("confirm_task")
        self.available = self.confirm = None
        self._deselect()
        self._enable()

    def _failed(self, reason):
        self._cancel("timer")
        self._cancel("reload_task")
        self.view_tag = self.feedback = self.sending = self.search = None
        self.incoming.clear()
        self._lock()
        self.program = self.presets = None
        self.mode.configure(text="Indisponible", fg=ERROR)
        self.summary.configure(text="")
        self.detail.configure(text="")
        for table, label in zip(self.tables, self.pages):
            table.delete(*table.get_children())
            label.configure(text="")
        self.say(reason, ERROR)

    def expire(self):
        self._failed("Délai dépassé. Actualiser pour vérifier l’état. Aucune commande ne sera répétée.")

    def refresh(self):
        if self.closed or self.sending:
            return
        self.feedback = self.search = None
        self._request()

    def _request(self):
        if self.closed:
            return
        if not self._online():
            self._failed("Liaison avec le moteur interrompue.")
            return
        self._cancel("timer")
        self._cancel("reload_task")
        self._lock()
        self.incoming.clear()
        self.view_tag = (next(REQUESTS) - 1) % (2**32 - 1) + 1
        self.mode.configure(text="Lecture…", fg=GOLD)
        self.timer = self.win.after(3000, self.expire)
        if not self.health:
            self.health = self.win.after(750, self._connection)
        for table, start in zip(TABLES, self.starts):
            self.desk.dispatch(f"{table} {start} {self.view_tag}")

    def _reload(self, message="", color=DIM):
        if message:
            self.feedback = message, color
        elif self.chosen or self.confirm or self.search:
            self.feedback = "Édition extérieure. Relire les valeurs et choisir de nouveau le preset.", GOLD
        self._cancel("timer")
        self._cancel("reload_task")
        self.view_tag = self.sending = self.search = None
        self._lock()
        self.reload_task = self.win.after_idle(self._request)

    def receive(self, msg):
        if self.closed or self.desk.closing:
            return False
        parts = msg.split()
        if len(parts) < 2:
            return False
        state, verb = parts[:2]
        if verb in TABLES:
            if not self.view_tag or parts[2:3] != [f"#{self.view_tag}"]:
                return False
            try:
                if state != "OK":
                    raise ValueError(" ".join(parts[3:]) or "Lecture refusée.")
                if verb in self.incoming:
                    raise ValueError("Page reçue deux fois. Actualiser.")
                self.incoming[verb] = read_page(verb, parts[3:], self.starts[TABLES.index(verb)])
                if len(self.incoming) == 2:
                    self._accept(self.incoming["PROGRAMMER"], self.incoming["PRESETS"])
            except ValueError as exc:
                self._failed(str(exc))
            return True
        if state == "ERR":
            if verb == "PROGEDIT" or (self.sending and msg.startswith("ERR commande appliquée")):
                self._reload(" ".join(parts[2:] if verb == "PROGEDIT" else parts[1:])[:200], ERROR)
        elif state == "OK":
            if verb.startswith("page="):
                match = re.search(r"\brevision=([0-9]{1,20})\b", msg)
                if self.ready and match and int(match[1]) != self.program.revision:
                    self._reload()
            elif self.sending and msg == "OK " + self.sending:
                notice = {"BLIND": "Programmeur actif changé.", "CLEAR": "Programmeur actif vidé.",
                          "PRESET": "Preset mémorisé. Choisir sa ligne avant de le rappeler.",
                          "USE": "Preset copié." if " COPY" in msg else "Preset lié."}
                self._reload(notice.get(verb, "Sélection mise à jour."), LIVE)
            elif edited(parts):
                self._reload()
        return False

    def turn(self, table, direction):
        if not self.ready or table not in (0, 1) or direction not in (-1, 1):
            return
        page = (self.program, self.presets)[table]
        target = page.start + direction * PAGE
        if 0 <= target < page.total:
            self.starts[table] = target
            self.refresh()

    def _accept(self, program, presets):
        self._cancel("timer")
        self.view_tag = None
        if (program.revision != presets.revision
                or self.program and program.revision < self.program.revision):
            raise ValueError("Pages de révisions différentes ou périmées. Actualiser.")
        if self.search and self.search[1:3] != (presets.revision, presets.total):
            self.search = None
            self.feedback = "Liste modifiée pendant la recherche. Chercher le numéro de nouveau.", GOLD
        # Une annulation peut avoir supprimé la dernière page.
        starts = [min(p.start, max(0, (p.total-1)//PAGE)*PAGE) for p in (program, presets)]
        if starts != self.starts:
            self.starts = starts
            self._request()
            return
        self.program, self.presets = program, presets
        self.ready = True
        self.mode.configure(text="PREVIEW" if program.blind else "LOCAL",
                            fg=GOLD if program.blind else LIVE)
        ids = ", ".join(map(str, program.ids)) + ("…" if program.selection > len(program.ids) else "")
        summary = (f"Sélection · {program.selection}   /   {ids}" if program.selection
                   else "Sélection vide · choisir les appareils dans la grille")
        self.summary.configure(text=summary)
        self.detail.configure(text="Toutes les valeurs actives. P7:-3 signifie preset 7 moins 3. "
                                   "Cliquer une ligne pour le détail, sans changer la sélection.")
        for table, label, page in zip(self.tables, self.pages, (program, presets)):
            table.delete(*table.get_children())
            label.configure(text=f"{page.start + 1}–{page.start + len(page.rows)} / {page.total}"
                            if page.rows else "Vide")
        for (i, attr), values in program.rows.items():
            self.tables[0].insert("", "end", iid=f"{i}:{attr}",
                                  values=(i, attr, *map(caption, values)))
        for p in presets.rows.values():
            self.tables[1].insert("", "end", iid=str(p.ident), values=(p.ident, p.title, p.attr, p.value))
        self._enable()
        if self.feedback:
            self.say(*self.feedback)
            self.feedback = None
        elif program.blind:
            self.say("Aveugle actif. La sélection et les valeurs de ce programmeur sont séparées du direct.", GOLD)
        else:
            self.say("Direct actif. Les changements s’appliquent à toute la sélection affichée.")
        if self.search:
            self._seek()

    def _inspect(self, _):
        chosen = self.tables[0].selection()
        if not self.ready or not chosen:
            return
        raw, _, attr = chosen[0].partition(":")
        cells = self.program.rows[(int(raw), attr)]
        labels = ("Absolu", "Relatif", "Trim")
        values = "  ·  ".join(f"{label} {caption(cell, True)}" for label, cell in zip(labels, cells) if cell != "-")
        self.detail.configure(text=f"ID {raw}  ·  {attr}  ·  {values}")

    def _pick_preset(self, _):
        selection = self.tables[1].selection()
        if self.ready and selection:
            self._fill(self.presets.rows[int(selection[0])])

    def _fill(self, preset):
        self.chosen = preset
        self.pid.set(str(preset.ident))
        self.kind.set(preset.title)
        self.pattr.set(preset.attr)
        self.pvalue.set(str(preset.value))
        self.offset.set("")
        self.say(f"P{preset.ident} sélectionné. Lier ou copier agit sur la sélection courante.")

    def new(self):
        if self.closed:
            return
        self._deselect()
        self.pid.set("")
        self.pvalue.set("")
        self.offset.set("")
        self.kind.set("Relatif" if self.layer.get() == "Relatif" else "Absolu")
        self.pattr.set(self.attr.get() if self.attr.get() in ATTRIBUTES else "DIM")
        self.say("Saisir un numéro libre de 1 à 65 535, le type, l’attribut et la valeur.")

    def find(self):
        if not self.ready:
            return
        try:
            ident = number(self.pid.get(), "Numéro de preset", 1)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self._deselect()
        self.cancel()
        self.available = None
        p = self.presets
        self.search = (ident, p.revision, p.total, 0, max(0, (p.total - 1)//PAGE))
        self._seek()

    def _seek(self):
        """Recherche binaire bornée aux pages de la même révision."""
        ident, revision, total, lo, hi = self.search
        self.search = None
        page = self.presets
        if str(ident) != self.pid.get().lstrip("0"):
            self.say("Numéro modifié pendant la recherche. Relancer la recherche.", GOLD)
        elif ident in page.rows:
            tree = self.tables[1]
            tree.selection_set(str(ident))
            tree.see(str(ident))
            self._fill(page.rows[ident])
        else:
            if not page.rows or min(page.rows) < ident < max(page.rows):
                hi = -1
            elif ident < min(page.rows):
                hi = page.start//PAGE - 1
            else:
                lo = page.start//PAGE + 1
            if lo > hi:
                self.available = (ident, revision)
                self.say(f"Numéro {ident} disponible pour un nouveau preset.", LIVE)
            else:
                self.search = (ident, revision, total, lo, hi)
                self.starts[1] = (lo + hi)//2 * PAGE
                self._request()
        self._enable()

    def _draft(self):
        ident = number(self.pid.get(), "Numéro de preset", 1)
        kind = KINDS.get(self.kind.get())
        if not kind:
            raise ValueError("Choisir le type du preset.")
        value = (number(self.pvalue.get(), "Absolu") if kind == "ABS" else signed(self.pvalue.get()))
        return Preset(ident, kind, attribute(self.pattr.get()), value)

    def _action(self, build, selection=True):
        if self.closed:
            return
        try:
            if not self.ready or not self._online():
                raise ValueError("Attendre la lecture du programmeur ou actualiser avant l’édition.")
            if selection and not self.program.selection:
                raise ValueError("Choisir des appareils dans la grille.")
            command = build()
            if command:
                self._lock()
                self.sending = command
                self.mode.configure(text="Validation…", fg=GOLD)
                self.timer = self.win.after(3000, self.expire)
                self.desk.dispatch(f"PROGEDIT {self.program.revision} {command}")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def _level(self, remove):
        layer = self.layer.get()
        attr = attribute(self.attr.get())
        if layer not in LAYERS:
            raise ValueError("Choisir une couche du programmeur.")
        if layer == "Trim direct":
            if self.program.blind:
                raise ValueError("Le trim est réservé au direct.")
            if not remove and self.end.get():
                raise ValueError("Le trim est fixe. Effacer la seconde valeur avec « Valeur seule ».")
            return f"REL {attr} {0 if remove else signed(self.value.get())}"
        absolute = layer == "Absolu"
        if remove:
            return f"RESET {attr}" if absolute else f"ADJUST {attr} OFF"

        def value(text):
            return number(text, "Absolu") if absolute else signed(text)

        cmd = f"{'SET' if absolute else 'ADJUST'} {attr} {value(self.value.get())}"
        return cmd + (f" THRU {value(self.end.get())}" if self.end.get() else "")

    def apply(self):
        self._action(lambda: self._level(False))

    def remove(self):
        self._action(lambda: self._level(True))

    def toggle(self):
        self._action(lambda: "BLIND OFF" if self.program.blind else "BLIND ON", False)

    def clear(self):
        def prepare():
            if self.confirm == "CLEAR":
                return "CLEAR"
            self._arm("CLEAR")
            name = "en aveugle" if self.program.blind else "du direct"
            self.say(f"Vider toutes les valeurs, la grille et la sélection {name} ? "
                     "Confirmer dans les 8 s ou annuler avec Échap.", GOLD)
        self._action(prepare, False)

    def store(self):
        def prepare():
            draft = self._draft()
            page = self.presets
            existing = page.rows.get(draft.ident)
            if existing:
                if self.program.blind:
                    raise ValueError("Preset global. Remplacement réservé au direct.")
                if self.chosen != existing:
                    raise ValueError("Numéro occupé. Sélectionner la ligne avant de la modifier.")
                if draft.attr != existing.attr or draft.kind != existing.kind:
                    raise ValueError("Type et attribut immuables. Utiliser un nouveau numéro.")
                if draft.value == existing.value:
                    raise ValueError("La valeur de ce preset est déjà identique.")
                if self.confirm != draft:
                    self._arm(draft)
                    self.say(f"Remplacer P{draft.ident} · {draft.attr} de {existing.value} à {draft.value} ? "
                             "Le direct peut changer. Confirmer dans les 8 s ou annuler avec Échap.", GOLD)
                    return
            elif self.available != (draft.ident, page.revision) and page.rows:
                before = page.start and draft.ident < min(page.rows)
                after = page.start + PAGE < page.total and draft.ident > max(page.rows)
                if before or after:
                    raise ValueError("Numéro hors de la page. Utiliser « Chercher » avant de mémoriser.")
            return draft.command()
        self._action(prepare, False)

    def use(self, copy=False):
        def prepare():
            p = self.chosen
            if not p or p != self.presets.rows.get(p.ident):
                raise ValueError("Sélectionner la ligne du preset à rappeler.")
            if self._draft() != p:
                raise ValueError("La saisie diffère du preset. Utiliser « Chercher » pour le relire.")
            delta = signed(self.offset.get() or "0")
            cmd = f"USE {p.ident}" + (" COPY" if copy else "")
            return cmd + (f" OFFSET {delta}" if delta else "")
        self._action(prepare)
