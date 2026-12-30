"""Correction explicite d’un chemin OSCQuery dans la revue locale des cues."""
from dataclasses import dataclass, field, replace
from math import ceil
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import mapper_arguments as arguments_ui, mapper_bindings as maps, query_catalog as catalog
    from .gridview import BG, PANEL, DIM, ERROR, GOLD, INK, LIVE, _button, _label, _row, watch_write
    from .mapper_cues import LABELS, REQUESTS, _short, _value
    from .mapper_plan import LIMIT, REASONS, Line, Report, _table, issues
else:
    import mapper_arguments as arguments_ui, mapper_bindings as maps, query_catalog as catalog
    from gridview import BG, PANEL, DIM, ERROR, GOLD, INK, LIVE, _button, _label, _row, watch_write
    from mapper_cues import LABELS, REQUESTS, _short, _value
    from mapper_plan import LIMIT, REASONS, Line, Report, _table, issues


MAX_BYTES = 20000
SUGGESTIONS = 100


@dataclass(frozen=True, slots=True)
class Row:
    cue: str
    identity: int
    before: maps.Binding = field(repr=False)
    after: maps.Binding | None = field(repr=False)
    reason: str = ""


@dataclass(frozen=True, slots=True)
class Preview:
    revision: int
    host: catalog.Host = field(repr=False)
    old: str = field(repr=False)
    entry: catalog.Entry = field(repr=False)
    rows: tuple[Row, ...]
    unaffected: int
    blocker: str

    @property
    def ready(self):
        return (not self.blocker and 1 <= len(self.rows) <= LIMIT
                and all(r.after is not None and not r.reason for r in self.rows))


def _at_path(entry, path):
    return replace(entry, path=path, arguments=tuple(replace(arg, path=path) for arg in entry.arguments))


def _replacement(host, entry, row):
    """Reconstituer le contrat original avec le seul chemin d’origine."""
    if row.token == "-":
        raise ValueError("Ancienne ligne sans contrat Q1.")
    if maps._endpoint(row.token) != (host.osc_ip, host.osc_port):
        raise ValueError("Autre destination UDP.")
    maps.compatible(entry)
    if maps._semantic(entry.kind) != maps._semantic(maps.KINDS[row.kind]):
        raise ValueError("Type OSC différent.")
    catalog.validate(entry, row.value)
    if maps._token(host, _at_path(entry, row.path), row) != row.token:
        raise ValueError("Identité, contrat ou valeur modifiés.")
    # Ne pas repasser par le texte affiché, en particulier pour −0 et les chaînes.
    candidate = replace(row, path=entry.path, token="-")
    return replace(candidate, token=maps._token(host, entry, candidate))


def preview(report, source, old, new):
    """Vérifier toute la revue, indépendamment des filtres ou du focus dans les tableaux."""
    host = maps._identity(source)
    if not isinstance(report, Report) or not 1 <= len(report.cues) <= LIMIT:
        raise ValueError("Revue complète de 1 à 64 cues requise.")
    catalog._path(old)
    catalog._path(new)
    if old == new:
        raise ValueError("Choisir deux chemins distincts.")
    entry = source.entries.get(new)
    if not entry or entry.path != new:
        raise ValueError("Le nouveau chemin doit figurer dans le catalogue vérifié.")
    if old in source.entries:
        raise ValueError("Ancien chemin toujours présent. Vérifier son usage ligne par ligne.")
    if old in maps.SHORTCUTS or new in maps.SHORTCUTS:
        raise ValueError("Raccourci MadMapper réservé. Modifier chaque ligne séparément.")
    rows, seen = [], set()
    blocker, unaffected = "", 0
    for group in report.cues:
        snap = group.snapshot
        if (not snap or snap.cue != group.name or snap.cue in seen or snap.revision != report.revision
                or tuple(line.binding for line in group.rows) != snap.rows
                or any(line.cue != snap.cue for line in group.rows)):
            raise ValueError("Revue incohérente. Relire le lot.")
        seen.add(snap.cue)
        if not snap.exists:
            blocker = "La liste contient une adresse libre. Relire les seules cues existantes."
        if any(line.admitted for line in group.rows):
            blocker = "Des paramètres sont actifs. Couper la passerelle avant de redéfinir la cible."
        found = [row for row in snap.rows if row.path == old]
        conflicts = [str(row.index) for row in snap.rows if row.path == new]
        if not found:
            unaffected += 1
        for row in found:
            after, reason = None, ""
            if len(found) > 1:
                reason = "Chemin d’origine répété."
            elif conflicts:
                reason = "Destination déjà utilisée en ligne " + ", ".join(conflicts) + "."
            else:
                try:
                    after = _replacement(host, entry, row)
                except ValueError as exc:
                    reason = str(exc)
            rows.append(Row(snap.cue, snap.identity, row, after, reason))
    if not rows:
        raise ValueError("Choisir un ancien chemin utilisé dans cette revue.")
    return Preview(report.revision, host, old, entry, tuple(rows), unaffected, blocker)


@dataclass(frozen=True, slots=True)
class Reference:
    snapshot: maps.Snapshot = field(repr=False)
    line: Line = field(repr=False)
    origin: bool
    collision: bool
    problems: tuple[str, ...]
    arguments: tuple[int, ...]

    @property
    def alert(self):
        return self.collision or self.line.repeated or bool(self.problems)

    @property
    def diagnostic(self):
        parts = []
        if self.collision:
            parts.append("Collision")
        if self.line.repeated:
            parts.append("Répétition variable" if self.line.conflict else "Répétition identique")
        for problem in self.problems:
            if problem == "VALUE" and self.arguments:
                parts.append("Hors limites ou choix · arg. " + ", ".join(map(str, self.arguments)))
            else:
                parts.append(REASONS[problem])
        return " · ".join(parts) or ("Q1 vérifié" if self.origin else "Autre cue · Q1 vérifié")


def references(report, result):
    """Après preview(), examiner les deux chemins sans fabriquer de nouvelle liaison."""
    entry = result.entry
    # Comparer sous le nom historique comme dans _replacement, y compris en cas
    # de collision. Ce catalogue local ne sort jamais du diagnostic.
    comparison = catalog.Catalog(result.host, {result.old: _at_path(entry, result.old),
                                               entry.path: entry})
    for group in report.cues:
        paths = {line.binding.path for line in group.rows}
        collision = result.old in paths and entry.path in paths
        for line in group.rows:
            row = line.binding
            if row.path not in comparison.entries:
                continue
            problems = issues(row, comparison)
            arguments = []
            if "VALUE" in problems and entry.arguments:
                for i, (arg, value) in enumerate(zip(entry.arguments, row.value, strict=True), 1):
                    try:
                        catalog.validate(arg, value)
                    except ValueError:
                        arguments.append(i)
            yield Reference(group.snapshot, line, row.path == result.old, collision,
                            problems, tuple(arguments))


def command(result, generation, tag):
    """Construire une seule édition du journal. Aucune valeur ni autorisation à transférer."""
    if not isinstance(result, Preview) or not result.ready:
        raise ValueError("Au moins une ligne bloque la correction. Aucune édition partielle.")
    maps._integer(generation, "Génération", 1)
    maps._integer(tag, "Requête", 1)
    maps._integer(result.revision, "Révision")
    header = (f"MAPCHANGE {result.revision} {generation} {tag} MAPRENAME "
              f"{maps._hex(result.old)} {maps._hex(result.entry.path)} {len(result.rows)}")
    rows = [f"{r.cue}@{r.identity}@{r.before.index}@{r.before.token}@{r.after.token}"
            for r in result.rows]
    line = " ".join([header, *rows])
    if len(line.encode("ascii")) > MAX_BYTES:
        raise ValueError("Lot supérieur à 20 000 octets. Reprendre la revue sur moins de cues.")
    return line


def describe(entry):
    if not entry.writable:
        return entry.reason or "Écriture indisponible"
    pieces = ["Type OSC " + entry.kind,
              "Lecture et écriture" if entry.access & 1 else "Écriture seule"]
    if entry.minimum is not None:
        pieces.append(f"Min. {entry.minimum}")
    if entry.maximum is not None:
        pieces.append(f"Max. {entry.maximum}")
    if entry.values is not None:
        pieces.append(f"{len(entry.values)} choix")
    if entry.unit:
        pieces.append(entry.unit)
    if entry.extended_type:
        pieces.append(entry.extended_type)
    for i, arg in enumerate(entry.arguments, 1):
        pieces.append(f"{i}. {arguments_ui.label(arg)}")
    if entry.critical:
        pieces.append("Livraison garantie requise")
    return "  ·  ".join(pieces)


class MapperRemap:
    """Les choix, la preuve et la confirmation disparaissent avec la revue d’origine."""
    def __init__(self, plan):
        self.plan = plan
        self.report, self.source = plan.report, plan.source
        self.result = self.confirmed_at = self.focus_task = None
        self.refs = ()
        self.job = self.scan = None
        self.closed = False
        self.win = tk.Toplevel(plan.win, bg=BG, padx=12, pady=7)
        self.win.title("GrandFA   /   MadMapper · corriger un chemin")
        width = max(804, min(1000, self.win.winfo_screenwidth() - 36))
        height = max(530, min(650, self.win.winfo_screenheight() - 84))
        self.win.geometry(f"{width}x{height}")
        self.win.minsize(804, 530)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        self.win.bind("<Destroy>", self._destroyed, add="+")
        self.win.bind("<Unmap>", self._hidden, add="+")
        self.parents = {win: win.bind("<Unmap>", self._hidden, add="+")
                        for win in (plan.panel.win, plan.bridge.win)}
        self.win.bind("<Deactivate>", self.cancel, add="+")
        self.win.bind("<FocusOut>", self._focus_out, add="+")
        self.old, self.new = tk.StringVar(self.win), tk.StringVar(self.win)
        self.value, self.metadata = tk.StringVar(self.win), tk.StringVar(self.win)
        self._layout()
        self._choices(self.old, self.old_box, self.old_count, tuple(g.name for g in self.report.paths))
        self._choices(self.new, self.new_box, self.new_count, tuple(sorted(self.source.entries)))
        self._clear()

    def _layout(self):
        head = _row(self.win)
        _label(head, "Correction d’un chemin", INK, -18).pack(side="left")
        h = self.source.host
        count = len(self.report.cues)
        self.badge = _label(head, color=DIM, size=-14, width=1, anchor="w")
        self.badge.pack(side="left", fill="x", expand=True, padx=10)
        self.epoch = (f"{count} {'cue' if count == 1 else 'cues'}  ·  Rév. {self.report.revision}  ·  "
                      f"Gén. {self.plan.key[0]}")
        _button(head, "Fermer", self.close).pack_configure(side="right")
        self.identity = tk.StringVar(self.win, f"OSCQuery   {h.ip}:{h.port}      UDP   {h.osc_ip}:{h.osc_port}      {h.name}")
        ttk.Entry(self.win, textvariable=self.identity, state="readonly",
                  exportselection=False).pack(fill="x", pady=(0, 5))

        def choice(title, variable):
            line = _row(self.win)
            _label(line, title, INK, -14, anchor="w", width=20).pack(side="left")
            box = ttk.Combobox(line, textvariable=variable, height=12, exportselection=False)
            box.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 6))
            count = _label(line, "", DIM, -14, anchor="e", width=11)
            count.pack(side="right")
            return box, count

        self.old_box, self.old_count = choice("Ancien · revue", self.old)
        self.new_box, self.new_count = choice("Nouveau · catalogue", self.new)
        self.meta_box = ttk.Entry(self.win, textvariable=self.metadata, state="readonly", exportselection=False)
        self.meta_box.pack(fill="x", pady=3)
        bar = _row(self.win)
        self.check_button = _button(bar, "Vérifier les lignes", self.check)
        self.conflicts_button = _button(bar, "Conflits", self.conflicts)
        self.summary = _label(bar, "", DIM, -14, width=1, anchor="w")
        self.summary.pack(side="left", fill="x", expand=True, padx=5)
        foot = _row(self.win)
        foot.pack_configure(side="bottom")
        self.prepare_button = _button(foot, "Préparer la correction", self.prepare)
        self.cancel_button = _button(foot, "Annuler", self.cancel)
        self.read_button = _button(foot, "Relire la ligne", self.reread)
        self.confirm_button = _button(foot, "Confirmer", self.commit)
        self.confirm_button.pack_configure(side="right")
        self.note = _label(self.win, "", DIM, -14, height=2, anchor="w", justify="left", wraplength=705)
        self.note.pack(side="bottom", fill="x", pady=(3, 0))
        line = _row(self.win)
        line.pack_configure(side="bottom")
        _label(line, "Valeur initiale", DIM, -14).pack(side="left", padx=(0, 8))
        self.value_box = ttk.Entry(line, textvariable=self.value, state="readonly", exportselection=False)
        self.value_box.pack(fill="x", expand=True)
        self.table = _table(self.win, (("Cue", 100), ("N°", 40), ("Type", 80), ("Valeur", 116),
                                       ("Contrat", 94), ("Diagnostic", 290)), 3)
        self.table.bind("<<TreeviewSelect>>", self.inspect)

    def _choices(self, variable, box, label, paths):
        def change(*_):
            if self.closed:
                return
            self._clear()
            key = variable.get().casefold()
            matches = [path for path in paths if key in path.casefold()]
            box.configure(values=matches[:SUGGESTIONS])
            label.configure(text=f"{len(matches)} trouvé" + ("s" if len(matches) > 1 else ""))
        watch_write(self.win, variable, change)
        change()

    def _say(self, text, color=DIM):
        self.note.configure(text=text, fg=color)

    def _stop_scan(self):
        if self.job:
            self.win.after_cancel(self.job)
        self.job = self.scan = None
        self.refs = ()

    def _clear(self):
        self.confirmed_at = self.result = None
        self._stop_scan()
        self.table.heading("Contrat", text="Contrat")
        self.table.delete(*self.table.get_children())
        self.value.set("")
        self.metadata.set("")
        self.summary.configure(text="Aucune correction préparée.", fg=DIM)
        if reason := self._conflict():
            self._say(reason, ERROR)
        else:
            self._say("Saisir les chemins exacts ou filtrer les listes (100 premiers résultats). "
                      "Vérification locale de toute la revue, sans activation ni émission OSC.")
        self._controls()

    def _conflict(self):
        added = self.plan.bridge.remap_additions
        if added is None:
            return "Trop de chemins ajoutés. Dans la passerelle, choisir Lire puis reprendre la revue."
        if self.old.get() in added:
            return ("Ancien chemin réapparu dans un relevé. Dans la passerelle, choisir Lire, "
                    "vérifier la cible puis relancer Comparer.")
        return ""

    def paths_changed(self):
        if not self.closed and self._conflict():
            self._clear()

    def _controls(self):
        remaining = self.plan.bridge._remaining()
        self.badge.configure(text=f"{self.epoch}  ·  Accord {remaining} s", fg=GOLD if remaining < 30 else DIM)
        pending = self.confirmed_at is not None
        details = bool(self.scan or self.refs)
        ready = not details and self.result and self.result.ready and not self._busy()
        readable = self.refs and self.table.selection() and not self._panel_busy()
        self.read_button.state(["!disabled" if readable else "disabled"])
        self.conflicts_button.state(["!disabled" if self.result and not details else "disabled"])
        self.check_button.configure(text="Voir la passerelle" if self._conflict() else
                                    "Retour au lot" if details else "Vérifier les lignes")
        for button, enabled in ((self.prepare_button, ready and not pending),
                                (self.cancel_button, pending), (self.confirm_button, pending and ready)):
            button.state(["!disabled" if enabled else "disabled"])
        seconds = 0 if not pending else max(1, ceil(maps.CONFIRMATION + self.confirmed_at - time.monotonic()))
        self.confirm_button.configure(text=f"Confirmer · {seconds} s" if pending else "Confirmer")

    def _busy(self):
        b = self.plan.bridge
        if not b.state or b.state.state != "READY" or b.state.linked or b.state.mapped != 0:
            return "Sortie active. Utiliser Arrêt total, redéfinir la cible sans armer puis relire les cues."
        if (self._panel_busy() or b.confirm or b.pending or b.expected or b.job or b.tag
                or self.plan.change):
            return "Terminer les opérations et fermer le relevé de la cue avant toute confirmation."
        return ""

    def _guard(self):
        return (not self.closed and self.plan.remap is self and self.plan.report is self.report
                and self.plan.source is self.source and self.plan.verify())

    def check(self):
        if not self._guard():
            return
        self._clear()
        if self._conflict():
            win = self.plan.bridge.win
            if win.state() == "iconic":
                win.deiconify()
            win.lift()
            return
        try:
            result = preview(self.report, self.source, self.old.get(), self.new.get())
        except ValueError as exc:
            self._say(str(exc), ERROR)
            return
        self.result = result
        self.metadata.set(describe(result.entry))
        self.meta_box.xview_moveto(0)
        blocked = sum(bool(row.reason) for row in result.rows)
        for i, row in enumerate(result.rows):
            before = row.before
            values = (row.cue, before.index, LABELS[before.kind], _short(_value(before), 36),
                      "Refusé" if row.reason else "Q1 vérifié", row.reason or "Valeur et type conservés")
            self.table.insert("", "end", iid=str(i), values=values, tags=("critical",) if row.reason else ())
        count = len(result.rows)
        self.summary.configure(text=f"{count} {'ligne' if count == 1 else 'lignes'}   ·   {blocked} refus   ·   "
                                    f"Cues sans ce chemin  {result.unaffected}", fg=LIVE if result.ready else ERROR)
        selected = str(next((i for i, row in enumerate(result.rows) if row.reason), 0))
        self.table.selection_set(selected)
        self.table.focus(selected)
        self.table.see(selected)
        self.inspect()
        self._controls()

    def conflicts(self):
        if not self.result or self.scan or self.refs or not self._guard():
            return
        self.cancel()
        self.scan = references(self.report, self.result), []
        self.value.set("")
        self.table.delete(*self.table.get_children())
        self.summary.configure(text="Vérification des deux chemins…", fg=DIM)
        self._say("Lecture locale. Retour au lot pour interrompre.")
        self._controls()
        self._step()

    def _step(self):
        self.job = None
        if not self.scan or not self._guard():
            return
        iterator, rows = self.scan
        deadline = time.monotonic() + .008
        for _ in range(64):
            ref = next(iterator, None)
            if ref is None:
                if self._guard():
                    self.scan = None
                    self.refs = tuple(rows)
                    self._display_references()
                return
            rows.append(ref)
            if time.monotonic() >= deadline:
                break
        self.job = self.win.after(5, self._step)

    def _display_references(self):
        self.table.heading("Contrat", text="Chemin")
        collisions = set()
        targets = len(self.refs) - len(self.result.rows)
        for i, ref in enumerate(self.refs):
            line, row = ref.line, ref.line.binding
            if ref.collision:
                collisions.add(line.cue)
            values = (line.cue, row.index, LABELS[row.kind], _short(_value(row), 24),
                      "Ancien" if ref.origin else "Nouveau", ref.diagnostic)
            self.table.insert("", "end", iid=str(i), values=values,
                              tags=("critical",) if ref.alert else ())
        self.summary.configure(text=f"Index ancien / nouveau   {len(self.result.rows)} / {targets}"
                                    f"   ·   Cues en collision   {len(collisions)}", fg=INK)
        self.plan._focus(self.table, self.refs)
        self.inspect()

    def _panel_busy(self):
        p = self.plan.panel
        return p.pending or p.sending or p.verifying or p.reload_task or p.confirm or p.review

    def reread(self):
        if not self.refs or not self._guard() or self._panel_busy():
            return
        ref = self.plan._selected(self.table, self.refs)
        if ref:
            try:
                self.plan.panel.open_from_plan(ref.snapshot, ref.line.binding.index)
            except ValueError as exc:
                if not self.closed:
                    self._say(str(exc), ERROR)
            if not self.closed:
                self._controls()

    def inspect(self, _=None):
        if self.closed or self.scan or not self.result:
            return
        if self.refs:
            ref = self.plan._selected(self.table, self.refs)
            self.value.set(_value(ref.line.binding) if ref else "")
            self.value_box.xview_moveto(0)
            if ref:
                role = "Ancien" if ref.origin else "Nouveau"
                admission = "admis" if ref.line.admitted else "non admis"
                self._say(f"{ref.line.cue} n° {ref.line.binding.index} · {role} · {admission} · "
                          f"{ref.diagnostic}", GOLD if ref.alert else DIM)
            else:
                self._say("Sélectionner une ligne à examiner.")
            self._controls()
            return
        row = self.plan._selected(self.table, self.result.rows)
        self.value.set(_value(row.before) if row else "")
        self.value_box.xview_moveto(0)
        if self.confirmed_at is not None:
            return
        problem = self.result.blocker or (row.reason if row else "") or self._busy()
        if problem:
            self._say(problem, ERROR)
        elif self.result.ready:
            self._say("Seul le chemin change. Vérifier que la nouvelle méthode a bien la même fonction. "
                      "Une seule édition annulable, sans activation.", LIVE)
        else:
            self._say("Une autre ligne bloque le lot. Aucune correction partielle.", ERROR)

    def _validate(self):
        if reason := self._conflict() or self._busy():
            raise ValueError(reason)
        updated = preview(self.report, self.source, self.old.get(), self.new.get())
        if not updated.ready or self.result != updated:
            raise ValueError("Aperçu invalide ou modifié. Vérifier à nouveau les lignes.")
        return updated

    def prepare(self):
        if self.scan or self.refs or not self._guard() or self.confirmed_at is not None:
            return
        try:
            result = self._validate()
            if not self._guard():
                return
        except ValueError as exc:
            self._say(str(exc), ERROR)
            return
        self.confirmed_at = time.monotonic()
        count = len(result.rows)
        self._say(f"Confirmer sous huit secondes pour {count} {'ligne' if count == 1 else 'lignes'}. "
                  "Comme toute édition, la correction retire les autorisations MIDI de cues.", GOLD)
        self._controls()

    def commit(self):
        if self.scan or self.refs or not self._guard() or self.confirmed_at is None:
            return
        stamp, self.confirmed_at = self.confirmed_at, None
        self._controls()
        try:
            result = self._validate()
            tag = next(REQUESTS)
            line = command(result, self.plan.key[0], tag)
            if not self._guard():
                return
            if not 0 <= time.monotonic() - stamp < maps.CONFIRMATION:
                raise ValueError("Confirmation expirée. Reprendre la préparation.")
            self.plan.submit_change(line, tag, len(result.rows))
        except ValueError as exc:
            if not self.closed:
                self._say(str(exc), ERROR)

    def tick(self):
        if self.closed:
            return
        if self.confirmed_at is not None and (self._busy()
                or not 0 <= time.monotonic() - self.confirmed_at < maps.CONFIRMATION):
            self.cancel()
        self._controls()

    def cancel(self, _=None):
        if not self.closed and self.confirmed_at is not None:
            self.confirmed_at = None
            self._say("Confirmation annulée ou expirée. Aucune correction envoyée.", GOLD)
            self._controls()

    def _focus_out(self, _):
        if self.confirmed_at is not None and not self.focus_task and not self.closed:
            self.focus_task = self.win.after_idle(self._check_focus)

    def _check_focus(self):
        self.focus_task = None
        try:
            focus = self.win.focus_displayof()
        except KeyError:
            focus = None
        if focus is None or focus.winfo_toplevel() != self.win:
            self.cancel()

    def _hidden(self, event):
        if event.widget is self.win or event.widget in self.parents:
            self.cancel()

    def _destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)

    def close(self, _=None, *, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.focus_task:
            self.win.after_cancel(self.focus_task)
        for win, token in self.parents.items():
            win.unbind("<Unmap>", token)
        self.parents.clear()
        if self.plan.remap is self:
            self.plan.remap = None
        self._stop_scan()
        self.result = self.confirmed_at = self.source = self.report = None
        if destroy:
            self.win.destroy()
