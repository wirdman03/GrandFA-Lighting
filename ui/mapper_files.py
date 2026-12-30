"""Inventaire et écarts de deux arbres OSCQuery locaux, sans accès à la passerelle."""
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from queue import Empty, Queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk
from types import MappingProxyType
from typing import Mapping

if __package__:
    from . import query_catalog as catalog
    from .gridview import BG, DIM, ERROR, FIELD, GOLD, INK, PANEL, _button, _field, _label, _row, watch_write
    from .local_files import LocalSetting
    from .mapper_bindings import compatible
    from .mapper_contracts import _contract_changes
    from .mapper_cues import _short
    from .show_catalog import _name as portable_name
else:
    import query_catalog as catalog
    from gridview import BG, DIM, ERROR, FIELD, GOLD, INK, PANEL, _button, _field, _label, _row, watch_write
    from local_files import LocalSetting
    from mapper_bindings import compatible
    from mapper_contracts import _contract_changes
    from mapper_cues import _short
    from show_catalog import _name as portable_name


PAGE = 96
READER = threading.BoundedSemaphore(1)
FILTERS = ("Tous les chemins", "Écarts", "Modifications", "Retraits", "Ajouts", "Limites")
RIGHTS = ("aucun accès", "lecture", "écriture", "lecture et écriture")


@dataclass(frozen=True, slots=True, repr=False)
class Snapshot:
    """Ni Catalog ni identité réseau. Aucune coordonnée utilisable par une commande."""
    methods: Mapping[str, catalog.Entry]
    inferred: frozenset[str]


def _contract(entry):
    # Les choix texte peuvent contenir des libellés privés. Seuls leurs
    # ensembles comptent. Aucun exemple ni aucune empreinte à l'affichage.
    choices = entry.values
    if entry.kind == "s" and choices:
        choices = tuple(sha256(v.encode("ascii")).digest() for v in choices)
    return replace(entry, current=None, description="", values=choices)


def parse(raw):
    root = catalog._document(raw, catalog.LIMIT)
    if "CONTENTS" not in root:
        raise ValueError("Arbre OSCQuery complet avec CONTENTS attendu.")
    tree = catalog._catalog(root, catalog.Host(None, None), False)
    # Le lecteur commun déduit les droits du profil quand ACCESS est absent.
    # Distinguer cette hypothèse des champs explicitement publiés.
    inferred, pending = set(), [root]
    while pending:
        node = pending.pop()
        if "ACCESS" not in node and node["FULL_PATH"] in tree.entries:
            inferred.add(node["FULL_PATH"])
        pending.extend(node.get("CONTENTS", {}).values())
    methods = {path: _contract(item) for path, item in tree.entries.items()}
    return Snapshot(MappingProxyType(methods), frozenset(inferred))


def read(path):
    """Une seule sélection absolue, sans résolution d'alias ni recherche de fichier voisin."""
    try:
        p = Path(path)
        if (not p.is_absolute() or str(p).startswith(("//", "\\\\")) or ".." in p.parts
                or p.suffix.lower() != ".json"):
            raise ValueError
        for part in p.parts[1:]:
            portable_name(part)
        raw = LocalSetting(p, catalog.LIMIT).read()
        if not raw:
            raise ValueError
    except (ValueError, TypeError, OSError):
        raise ValueError("Sélectionner un fichier .json local ordinaire, sans lien, de 1 Mio maximum.") from None
    return parse(raw)


def _reason(entry):
    if entry:
        try:
            compatible(entry)
        except ValueError as exc:
            return str(exc)
    return ""


def _changes(a, b):
    # Même comparaison par position que les contrats A/B des cues, sans
    # attribuer d'identité commune aux deux fichiers.
    for reason in _contract_changes(a, b):
        if reason.startswith("Nombre d’arguments") and "I" in (a.kind, b.kind):
            continue
        if reason.startswith("Choix ") and "s" in (a.kind, b.kind):
            reason = reason.split(" · exemple ", 1)[0]
        yield reason
    # Les positions qui n'ont pas de correspondant ne sont pas dans le
    # zip des arguments communs. Un scalaire f est la première composante.
    floats = catalog.FLOAT_METHODS | {"f"}
    if a.kind in floats and b.kind in floats and len(a.kind) != len(b.kind):
        x = a.arguments if a.kind != "f" else (a,)
        y = b.arguments if b.kind != "f" else (b,)
        if not x or not y:
            return
        if min(len(x), len(y)) == 1:
            # Les droits et la livraison relèvent de la méthode entière.
            # Comparer ici uniquement les domaines du premier réel.
            args = (replace(arg, access=2, critical=False, reason="") for arg in (x[0], y[0]))
            for reason in _contract_changes(*args):
                yield "Arg. 1 · " + reason
        for i in range(min(len(x), len(y)), max(len(x), len(y))):
            yield f"Arg. {i+1} · " + ("ajouté" if i < len(y) else "retiré")


@dataclass(frozen=True, slots=True, repr=False)
class Row:
    path: str
    a: catalog.Entry | None
    b: catalog.Entry | None
    state: str
    changes: tuple[str, ...]
    inferred: tuple[str, ...]

    @property
    def limited(self):
        return bool(_reason(self.a) or _reason(self.b))

    def matches(self, scope):
        if scope == FILTERS[0]:
            return True
        if scope == FILTERS[1]:
            return self.state in ("Modification", "Retrait", "Ajout")
        if scope == FILTERS[-1]:
            return self.limited
        return self.state + "s" == scope


def rows(first, second):
    if any(s is not None and not isinstance(s, Snapshot) for s in (first, second)):
        raise ValueError("Deux emplacements de fichiers sont attendus.")
    a, b = (s.methods if s else {} for s in (first, second))
    result = []
    for path in sorted(a.keys() | b.keys()):
        x, y = a.get(path), b.get(path)
        changes = ()
        if not first or not second:
            state = "Inventaire"
        elif x is None:
            state = "Ajout"
        elif y is None:
            state = "Retrait"
        else:
            changes = tuple(_changes(x, y))
            if changes:
                state = "Modification"
            else:
                state = "Limité" if _reason(x) or _reason(y) else "Sans écart"
        inferred = tuple(side for side, s in (("A", first), ("B", second)) if s and path in s.inferred)
        result.append(Row(path, x, y, state, changes, inferred))
    return tuple(result)


def _domain(item):
    def short(arg):
        if arg.values:
            return f"{len(arg.values)} choix"
        if arg.minimum is not None or arg.maximum is not None:
            start, end = (str(v) if v is not None else "—" for v in (arg.minimum, arg.maximum))
            return f"{start} à {end}" + (f" {arg.unit}" if arg.unit else "")
        return arg.unit or {"s": "Texte", "T": "Booléen", "F": "Booléen", "I": "Impulsion"}.get(
            arg.kind, "Bornes non publiées")
    if item.arguments:
        return " · ".join(f"{i}   {short(arg)}" for i, arg in enumerate(item.arguments, 1))
    return short(item)


def details(row):
    """Descriptions des domaines sur les deux côtés. Les valeurs VALUE restent exclues."""
    yield from row.changes
    for side, item in (("A", row.a), ("B", row.b)):
        if not item:
            continue
        why = _reason(item)
        access = RIGHTS[item.access] + (" (accès présumé)" if side in row.inferred else "")
        yield f"{side}   ·   {item.kind or 'sans type'}   ·   {access}" + ("   ·   " + why if why else "")
        if not item.arguments and item.kind not in catalog.KINDS:
            continue
        for index, arg in enumerate(item.arguments or (item,), 1):
            spec = []
            if arg.kind in ("i", "f"):
                for key, value in (("min", arg.minimum), ("max", arg.maximum)):
                    spec.append(f"{key} {value if value is not None else '—'}")
            if arg.values:
                spec.append(f"{len(arg.values)} choix")
            for name, value in (("unité", arg.unit), ("type étendu", arg.extended_type),
                                ("limitation", arg.clipmode)):
                if value is not None:
                    spec.append(f"{name} {value!r}")
            if spec:
                yield f"{side}   ·   Arg. {index}   ·   " + "   ·   ".join(spec)


def _worker(path, slot, other, result):
    """Un fichier borné et des données immuables. Aucun objet Tk dans ce fil."""
    try:
        try:
            current = read(path)
        except ValueError as exc:
            current, error = None, str(exc)
        else:
            error = ""
        pair = (other, current) if slot else (current, other)
        outcome = pair, rows(*pair), error
    except Exception:
        # Ne jamais remettre une exception de fichier ni son chemin à Tk.
        outcome = (None, None), (), "Lecture impossible. Reprendre les deux sélections."
    finally:
        READER.release()
    result.put_nowait(outcome)


def present(parent):
    current = parent.children.get("mapper_files")
    if current is None:
        return Files(parent)
    if current.state() == "iconic":
        current.deiconify()
    current.lift()
    return current


class Files(tk.Toplevel):
    """Fenêtre non modale. Le seul lien au reste du pupitre est son parent Tk."""
    def __init__(self, parent):
        super().__init__(parent, name="mapper_files", bg=BG, padx=10, pady=8)
        self.title("GrandFA   /   MadMapper · fichiers OSCQuery")
        self.geometry("1000x620")
        self.minsize(804, 490)
        self.closed = self.choosing = self.refreshing = False
        self.job = self.timer = None
        self.pair = (None, None)
        self.lines = self.filtered = self.shown = ()
        self.start = 0
        self.term, self.scope = tk.StringVar(self), tk.StringVar(self, FILTERS[0])
        self._layout()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _: self.destroy())
        self.bind("<Destroy>", self._destroyed, add="+")
        for var in (self.term, self.scope):
            watch_write(self, var, self._filter)
        self.reset()

    def _layout(self):
        top = _row(self)
        _label(top, "OSCQuery   ·   HORS LIGNE", GOLD, -16).pack(side="left", padx=(0, 14))
        self.pick = (_button(top, "Ouvrir A…", lambda: self.choose(0)),
                     _button(top, "Ouvrir B…", lambda: self.choose(1)))
        self.sources = _label(top, color=INK, size=-14, width=1, anchor="w")
        self.sources.pack(side="left", fill="x", expand=True, padx=6)
        self.clear_button = _button(top, "Vider", self.reset)
        _button(top, "Fermer", self.destroy)
        _label(self, "Lecture seule   ·   Aucune cible vérifiée   ·   Les départs déjà admis restent possibles.",
               DIM, -13, anchor="w").pack(fill="x")
        self.note = _label(self, color=GOLD, size=-14, anchor="w", justify="left",
                           wraplength=770, width=1, height=2)
        self.note.pack(fill="x")
        bar = _row(self)
        _label(bar, "Chemin", size=-13).pack(side="left", padx=(0, 6))
        self.search = _field(bar, self.term, 9, stretch=True)
        self.search.configure(exportselection=False, validate="key",
                              validatecommand=(self.register(lambda s: len(s) <= catalog.MAX_PATH), "%P"))
        self.kind = _field(bar, self.scope, 16, FILTERS, False)
        self.back = _button(bar, "‹", lambda: self.turn(-1))
        self.page = _label(bar, color=DIM, size=-13, width=16)
        self.page.pack(side="left")
        self.forward = _button(bar, "›", lambda: self.turn(1))
        body = tk.Frame(self, bg=PANEL)
        body.pack(fill="both", expand=True)
        columns = (("Bilan", 114), ("Chemin OSC", 210), ("Type A", 62), ("Type B", 62), ("Détail", 267))
        ttk.Style(self).configure("MapperFiles.Treeview", rowheight=26, font=("Helvetica", -14))
        self.table = ttk.Treeview(body, columns=[k for k, _ in columns], show="headings", height=4,
                                  style="MapperFiles.Treeview", selectmode="browse")
        for name, size in columns:
            self.table.heading(name, text=name)
            self.table.column(name, width=size, minwidth=32, anchor="center" if name.startswith("Type ") else "w")
        scrollbar = ttk.Scrollbar(body, command=self.table.yview)
        scrollbar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.pack(fill="both", expand=True)
        for state, bg, fg in (("Modification", "#392e1e", "#ffdf9a"), ("Retrait", "#3f222a", "#ffc0b5"),
                              ("Ajout", "#172f42", "#b4e2ff"), ("Limité", "#362847", "#e7cafc")):
            self.table.tag_configure(state, background=bg, foreground=fg)
        self.table.bind("<<TreeviewSelect>>", self.inspect)
        self.table.bind("<Prior>", lambda _: self.turn(-1))
        self.table.bind("<Next>", lambda _: self.turn(1))
        line = _row(self)
        self.address = tk.StringVar(self)
        self.path = ttk.Entry(line, textvariable=self.address, state="readonly", exportselection=False)
        self.path.pack(side="left", fill="x", expand=True)
        _label(line, "* accès présumé     — non publié", color=DIM, size=-13).pack(side="left", padx=(8, 0))
        report = tk.Frame(self, bg=FIELD)
        report.pack(fill="x")
        self.detail = tk.Listbox(report, width=1, height=7, bg=FIELD, fg=INK, relief="flat",
                                 font=("Helvetica", -14), exportselection=False)
        for orient, side, axis in (("horizontal", "bottom", "x"), ("vertical", "right", "y")):
            scroll = ttk.Scrollbar(report, orient=orient, command=getattr(self.detail, axis+"view"))
            scroll.pack(side=side, fill=axis)
            self.detail.configure(**{axis+"scrollcommand": scroll.set})
        self.detail.pack(fill="both", expand=True)

    def _destroyed(self, event):
        if event.widget is self:
            self.closed = True
            self._discard()

    def _discard(self):
        if self.timer:
            self.after_cancel(self.timer)
        self.job = self.timer = None
        self.pair = (None, None)
        self.lines = self.filtered = self.shown = ()

    def reset(self):
        self._discard()
        self._refresh()

    def choose(self, slot):
        if self.closed or self.job or self.choosing:
            return
        self.choosing = True
        try:
            name = filedialog.askopenfilename(parent=self, title=f"Catalogue {'AB'[slot]} · arbre OSCQuery",
                                              filetypes=[("OSCQuery", "*.json")])
        except tk.TclError:
            if not self.closed:
                self.reset()
                self.note.configure(text="Sélecteur indisponible. Reprendre les sélections.", fg=ERROR)
            return
        finally:
            self.choosing = False
        if self.closed or not name:
            return
        if not READER.acquire(blocking=False):
            self.note.configure(text="Une lecture se termine. Sélection inchangée, réessayer.", fg=GOLD)
            return
        other = self.pair[1-slot]
        self._discard()
        result = Queue(maxsize=1)
        self.job = slot, result
        self._refresh()
        try:
            threading.Thread(target=_worker, args=(name, slot, other, result), daemon=True).start()
        except RuntimeError:
            READER.release()
            self.reset()
            self.note.configure(text="Lecteur indisponible. Reprendre les sélections.", fg=ERROR)
            return
        self.timer = self.after(30, self._poll)

    def _poll(self):
        self.timer = None
        if self.closed or not self.job:
            return
        slot, result = self.job
        try:
            self.pair, self.lines, error = result.get_nowait()
        except Empty:
            self.timer = self.after(30, self._poll)
            return
        self.job = None
        self._refresh()
        if error:
            self.note.configure(text=f"{'AB'[slot]} refusé. Aucune comparaison. {error}", fg=ERROR)

    def _refresh(self):
        for control in (*self.pick, self.search, self.kind):
            control.state(["disabled" if self.job else "!disabled"])
        self.clear_button.state(["!disabled" if self.job or any(self.pair) else "disabled"])
        self.refreshing = True
        self.term.set("")
        self.scope.set(FILTERS[0])
        self.refreshing = False
        self.table.heading("Bilan", text="Bilan" if all(self.pair) else "Accès")
        self.table.heading("Détail", text="Premier écart ou limite" if all(self.pair) else "Domaine ou limite")
        self._filter()
        counts = [str(len(s.methods)) if s else "—" for s in self.pair]
        self.sources.configure(text=f"A   {counts[0]}     ·     B   {counts[1]}")
        if self.job:
            text = f"Lecture du fichier {'AB'[self.job[0]]}…"
        elif all(self.pair):
            n = [sum(row.matches(f) for row in self.lines) for f in FILTERS[2:]]
            text = f"A → B     Ajouts {n[2]}     ·     Retraits {n[1]}     ·     Modifications {n[0]}     ·     Limites {n[3]}"
        elif any(self.pair):
            x, y = "AB" if self.pair[0] else "BA"
            text = f"Inventaire {x}. Ouvrir {y} pour comparer les contrats. Limites {sum(r.limited for r in self.lines)}."
        else:
            text = "Choisir un arbre JSON OSCQuery. A sert de référence et B décrit le projet à examiner."
        self.note.configure(text=text, fg=GOLD)

    def _filter(self, *_):
        if self.refreshing:
            return
        self.start = 0
        text = self.term.get().strip().casefold()
        scope = self.scope.get()
        self.filtered = tuple(row for row in self.lines if row.matches(scope) and text in row.path.casefold())
        self._draw()

    def turn(self, direction):
        new = self.start + direction * PAGE
        if 0 <= new < len(self.filtered):
            self.start = new
            self._draw()
        return "break"

    def _draw(self):
        self.table.delete(*self.table.get_children())
        n = len(self.filtered)
        self.shown = self.filtered[self.start:self.start + PAGE]
        end = self.start + len(self.shown)
        self.page.configure(text=f"{self.start+1}–{end} / {n}" if n else "0 chemin")
        self.back.state(["!disabled" if self.start else "disabled"])
        self.forward.state(["!disabled" if end < n else "disabled"])
        def kind(item):
            return "—" if item is None else _short(item.kind or "?", 7)

        for i, row in enumerate(self.shown):
            state = tag = row.state
            reason = row.changes[0] if row.changes else _reason(row.b) or _reason(row.a)
            if state == "Inventaire":
                item = row.a or row.b
                state = ("Aucun", "Lecture", "Écriture", "Lire et écrire")[item.access]
                if row.inferred:
                    state += " *"
                tag = "Limité" if reason else ""
                reason = reason or _domain(item)
            self.table.insert("", "end", iid=str(i), tags=(tag,) if tag else (),
                              values=(state, _short(row.path, 35), kind(row.a), kind(row.b),
                                      _short(reason or "—", 45)))
        if self.shown:
            self.table.selection_set("0")
            self.table.focus("0")
            self.table.see("0")
        self.inspect()

    def inspect(self, _=None):
        self.address.set("")
        self.detail.delete(0, "end")
        selection = self.table.selection()
        if selection:
            row = self.shown[int(selection[0])]
            self.address.set(row.path)
            self.detail.insert("end", *details(row))
        self.path.xview_moveto(0)
        self.detail.xview_moveto(0)
        self.detail.yview_moveto(0)
