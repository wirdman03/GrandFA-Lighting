"""Revue ordonnée de cues à partir de l'éditeur local et du catalogue déjà confirmé."""
from collections import Counter
from dataclasses import dataclass, field
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import mapper_bindings as maps, query_catalog as catalog, cue_lists
    from .gridview import BG, PANEL, INK, LIVE, GOLD, ERROR, DIM, _label, _row, _button, _field, edited, watch_write
    from .mapper_cues import LABELS, REQUESTS, _short, _value
else:
    import mapper_bindings as maps, query_catalog as catalog, cue_lists
    from gridview import BG, PANEL, INK, LIVE, GOLD, ERROR, DIM, _label, _row, _button, _field, edited, watch_write
    from mapper_cues import LABELS, REQUESTS, _short, _value


LIMIT = 64
TIMEOUT, DURATION = 3., 45.
REASONS = {"PREVIEW": "Sans contrat", "DEST": "Autre cible", "MISSING": "Chemin absent",
           "ACCESS": "Écriture refusée", "TYPE": "Type modifié", "VALUE": "Hors plage ou choix",
           "CONTRACT": "Contrat modifié"}
RELATIONS = {"FIRST": "Premier emploi", "SAME": "Identique", "CHANGE": "Modifiée", "TRIGGER": "Impulsion",
             "AGAIN": "Impulsion répétée"}


def selection(text):
    return cue_lists.selection(text, ordered=True)


def issues(binding, source):
    """La résolution Q1 fait autorité. Les motifs secondaires servent au diagnostic."""
    if maps.resolve(binding, source).compatible:
        return ()
    found = []
    if binding.token == "-":
        found.append("PREVIEW")
    elif maps._endpoint(binding.token) != (source.host.osc_ip, source.host.osc_port):
        found.append("DEST")
    entry = source.entries.get(binding.path)
    if entry is None:
        found.append("MISSING")
    else:
        if not entry.writable or entry.critical:
            found.append("ACCESS")
        if maps._semantic(entry.kind) != maps._semantic(maps.KINDS[binding.kind]):
            found.append("TYPE")
        elif entry.writable:
            try:
                catalog.validate(entry, binding.value)
                if binding.path in maps.SHORTCUTS:
                    catalog.validate(maps.SHORTCUTS[binding.path], binding.value)
            except ValueError:
                found.append("VALUE")
    return tuple(found) or ("CONTRACT",)


@dataclass(frozen=True, slots=True)
class Line:
    cue: str
    binding: maps.Binding = field(repr=False)
    admitted: bool
    issues: tuple[str, ...]
    repeated: bool
    conflict: bool
    previous: tuple[str, int] | None
    relation: str

    @property
    def alert(self):
        return self.repeated or bool(self.issues)


@dataclass(frozen=True, slots=True)
class Group:
    name: str = field(repr=False)
    rows: tuple[Line, ...]
    snapshot: maps.Snapshot | None = field(default=None, repr=False)

    @property
    def alert(self):
        return not self.rows or any(row.alert for row in self.rows)

    @property
    def state(self):
        if not self.rows:
            return "Sans paramètre" if self.snapshot.exists else "Cue absente"
        if any(row.admitted and row.issues for row in self.rows):
            return "Active à revoir"
        if any(row.issues for row in self.rows):
            return "À vérifier"
        if any(row.conflict for row in self.rows):
            return "Conflit interne"
        if any(row.repeated for row in self.rows):
            return "Répétition"
        return "Compatible"


@dataclass(frozen=True, slots=True)
class Report:
    revision: int
    cues: tuple[Group, ...]
    paths: tuple[Group, ...]


def cue_group(snapshot, source, admissions, previous):
    """Comparer à la dernière écriture du chemin dans une cue antérieure du lot."""
    counts = Counter(binding.path for binding in snapshot.rows)
    values, last = {}, {}
    for binding in snapshot.rows:
        key = binding.kind, maps._argument(binding)
        values.setdefault(binding.path, set()).add(key)
        last[binding.path] = snapshot.cue, binding.index, key
    rows = []
    for binding in snapshot.rows:
        path = binding.path
        prior = previous.get(path)
        key = binding.kind, maps._argument(binding)
        if binding.kind == "IMP":
            relation = "AGAIN" if prior and prior[2] == key else "TRIGGER"
        else:
            relation = "FIRST" if not prior else "SAME" if prior[2] == key else "CHANGE"
        rows.append(Line(snapshot.cue, binding, binding.index in admissions,
                         issues(binding, source), counts[path] > 1, len(values[path]) > 1,
                         prior[:2] if prior else None, relation))
    previous.update(last)
    return Group(snapshot.cue, tuple(rows), snapshot)


@dataclass(frozen=True, slots=True)
class Query:
    cue: str
    start: int
    tag: int
    mapped: bool = False
    check: bool = False
    generation: int | None = None

    def command(self):
        if self.check:
            if self.mapped or self.start != 0:
                raise ValueError("Première page de la revue attendue.")
            gen = maps._integer(self.generation, "Génération", 1, maps.MAX64 - 1)
            tag = maps._integer(self.tag, "Requête", 1)
            return f"{maps.mapview(self.cue, self.start, tag)} IFBRIDGE {gen}"
        return maps.mapped(self.cue, self.tag) if self.mapped else maps.mapview(self.cue, self.start, self.tag)

    def matches(self, text):
        parts = text.split(" ", 4)
        if not parts or parts[0] not in ("OK", "ERR"):
            return False
        if self.mapped:
            return parts[1:4] == ["BRIDGE", "MAPPED", f"#{self.tag}"]
        return parts[1:3] == ["MAPVIEW", f"#{self.tag}"]


class Scan:
    """Machine de lecture sans E/S. Une seule question en vol. Aucun bilan partiel."""
    def __init__(self, text, source, generation, mapped, minimum=0):
        self.addresses = selection(text)
        maps._identity(source)
        self.source = source
        self.generation = maps._integer(generation, "Génération", 1, maps.MAX64 - 1)
        self.mapped = maps._integer(mapped, "Cues admises")
        self.minimum = maps._integer(minimum, "Révision minimale")
        self.revision = self.pending = self.snapshot = self.anchor = None
        self.cues, self.pages, self.previous = [], [], {}
        self.done = False
        self.active = 0

    def query(self, tag):
        if self.done or self.pending:
            raise ValueError("La lecture est terminée ou attend déjà une réponse.")
        if len(self.cues) == len(self.addresses):
            item = Query(self.addresses[0], 0, tag, check=True, generation=self.generation)
        else:
            cue = self.addresses[len(self.cues)]
            item = Query(cue, maps.PAGE*len(self.pages), tag, mapped=self.snapshot is not None)
        command = item.command()
        self.pending = item
        return command

    def accept(self, message):
        req = self.pending
        if not req or not req.matches(message):
            raise ValueError("Aucune lecture correspondante.")
        self.pending = None
        try:
            if not message.startswith("OK "):
                if req.check:
                    raise ValueError("Admissions modifiées ou contrôle IFBRIDGE refusé. Relire la passerelle.")
                raise ValueError(f"Cue {req.cue} · lecture refusée par le moteur.")
            if req.mapped:
                if self.snapshot.exists:
                    admitted = maps.admitted(message, self.snapshot, self.generation, req.tag)
                else:
                    if message != (f"OK BRIDGE MAPPED #{req.tag} generation={self.generation} "
                                   f"cue={req.cue} identity=0 indices=-"):
                        raise ValueError("Cible ou admissions modifiées pour une adresse libre.")
                    admitted = frozenset()
                self.active += int(bool(admitted))
                if self.active > self.mapped:
                    raise ValueError("Admissions modifiées pendant la revue.")
                self._finish_cue(admitted)
                return None
            page = maps.read_page(message, req.cue, req.start, req.tag)
            if page.revision < self.minimum or self.revision is not None and page.revision != self.revision:
                raise ValueError("Révision modifiée. Reprendre toute la revue.")
            if req.check:
                if page != self.anchor:
                    raise ValueError("Le contenu de la première cue a changé.")
                self.done = True
                by_path = {}
                for cue in self.cues:
                    for line in cue.rows:
                        by_path.setdefault(line.binding.path, []).append(line)
                return Report(self.revision, tuple(self.cues),
                              tuple(Group(path, tuple(by_path[path])) for path in sorted(by_path)))
            if self.anchor is None:
                self.anchor, self.revision = page, page.revision
            if self.pages and (self.pages[0].identity, self.pages[0].total) != (page.identity, page.total):
                raise ValueError(f"Cue {req.cue} modifiée entre deux pages.")
            self.pages.append(page)
            if page.start+len(page.rows) >= page.total:
                self.snapshot = maps.assemble(self.pages)
                self.pages.clear()
            return None
        except ValueError:
            self.done = True
            raise

    def _finish_cue(self, admitted):
        self.cues.append(cue_group(self.snapshot, self.source, admitted, self.previous))
        self.snapshot = None


def _table(parent, columns, height):
    box = tk.Frame(parent, bg=PANEL)
    box.pack(fill="both", expand=True, pady=3)
    tree = ttk.Treeview(box, columns=[k for k, _ in columns], show="headings", height=height,
                        selectmode="browse", style="MapperPlan.Treeview")
    for name, width in columns:
        tree.heading(name, text=name)
        tree.column(name, width=width, minwidth=35, anchor="w")
    scroll = ttk.Scrollbar(box, command=tree.yview)
    scroll.pack(side="right", fill="y")
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(fill="both", expand=True)
    tree.tag_configure("critical", background="#ffe0dc", foreground="#652324")
    tree.tag_configure("alert", background="#ffe9c6", foreground="#502709")
    return tree


class MapperPlan:
    def __init__(self, panel):
        self.panel, self.bridge = panel, panel.bridge
        self.win = tk.Toplevel(panel.win, bg=BG, padx=12, pady=7)
        self.win.title("GrandFA   /   MadMapper · revue de plusieurs cues")
        width = max(804, min(1024, self.win.winfo_screenwidth()-36))
        height = max(530, min(686, self.win.winfo_screenheight()-84))
        self.win.geometry(f"{width}x{height}")
        self.win.minsize(804, 530)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self._destroyed, add="+")
        self.win.bind("<Unmap>", self._hidden, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.closed = self.by_path = self.alerts = False
        self.scan = self.report = self.timer = self.next_task = None
        self.process = self.source = self.key = None
        self.remap = self.change = self.contracts = self.run = None
        self._change_context = self._receipt = None
        self.groups = self.lines = ()
        self.addresses = tk.StringVar(self.win)
        self._layout()
        watch_write(self.win, self.addresses, self._changed)
        for name in ("mode", "http_ip", "http_port", "udp_ip", "udp_port"):
            field = getattr(self.bridge, name, None)
            if isinstance(field, tk.Variable):
                watch_write(self.win, field, self._changed)
        self._clear("Saisir de 1 à 64 adresses dans l’ordre à comparer, par exemple 2:7 1:3-6.")
        self._tick()

    def _layout(self):
        style = ttk.Style(self.win)
        style.configure("MapperPlan.Treeview", rowheight=27, font=("Helvetica", -14))
        style.configure("MapperPlan.Treeview.Heading", font=("Helvetica", -13, "bold"))
        head = _row(self.win)
        _label(head, "Revue des paramètres", INK, -18).pack(side="left")
        self.badge = _label(head, color=DIM, size=-14, width=1, anchor="w")
        self.badge.pack(side="left", expand=True, fill="x", padx=12)
        _button(head, "Fermer", self.close).pack_configure(side="right")
        self.run_button = _button(head, "Conduite…", self.open_run)
        entry = _row(self.win)
        _label(entry, "Cues", size=-14).pack(side="left", padx=(0, 7))
        self.entry = _field(entry, self.addresses, stretch=True)
        self.entry.bind("<Return>", self.read)
        self.read_button = _button(entry, "Comparer", self.read)
        self.cancel_button = _button(entry, "Annuler", self.cancel)
        self.contract_button = _button(entry, "Contrats A/B…", self.open_contracts)
        self.rename_button = _button(entry, "Corriger un chemin…", self.open_remap)
        bar = _row(self.win)
        self.group_button = _button(bar, "Par chemin", self.toggle_group)
        self.alert_button = _button(bar, "Alertes seules", self.toggle_alerts)
        self.summary = _label(bar, color=GOLD, size=-14, width=1, anchor="w")
        self.summary.pack(side="left", fill="x", expand=True, padx=6)
        bottom = _row(self.win)
        bottom.pack_configure(side="bottom")
        self.open_button = _button(bottom, "Ouvrir dans Paramètres", self.open_selected)
        self.open_button.pack_configure(side="right")
        self.note = _label(bottom, color=DIM, size=-14, justify="left", anchor="w", wraplength=545, height=2)
        self.note.pack(side="left", fill="x", expand=True)
        detail = tk.Frame(self.win, bg=PANEL, padx=6, pady=2)
        detail.pack(side="bottom", fill="x", pady=(3, 0))
        detail.columnconfigure(1, weight=1)
        self.details = []
        for i, name in enumerate(("Chemin", "Valeur")):
            _label(detail, name, DIM, -13).grid(row=i, column=0, padx=(0, 6), sticky="w")
            text = tk.StringVar(self.win)
            field = ttk.Entry(detail, state="readonly", textvariable=text, width=10, exportselection=False)
            field.grid(row=i, column=1, sticky="ew", pady=1)
            self.details.append((text, field))
        self.group_table = _table(self.win, (
            ("Groupe", 212), ("Diagnostic", 150), ("Lignes", 68), ("Admises", 74),
            ("Invalides", 76), ("Doublons", 79), ("Reprises", 78), ("Variations", 83)), 4)
        self.group_table.bind("<<TreeviewSelect>>", self.show_group)
        self.table = _table(self.win, (
            ("Cue", 86), ("N°", 40), ("Chemin", 187), ("Type", 85), ("Valeur", 102),
            ("Contrat", 144), ("Admis", 55), ("Comparaison", 148)), 5)
        self.table.bind("<<TreeviewSelect>>", self.inspect)
        self.table.bind("<Double-1>", self.open_selected)
        self.table.bind("<Return>", self.open_selected)

    @property
    def pending(self):
        return self.scan.pending if self.scan else None

    def say(self, text, color=DIM):
        self.note.configure(text=text, fg=color)

    def _details(self, path="", value=""):
        for (text, field), content in zip(self.details, (path, value)):
            field.selection_clear()
            text.set(content)
            field.xview_moveto(0)

    def _contract_state(self):
        available = self.contracts or self.report and self.report.paths
        self.contract_button.state(["!disabled" if available else "disabled"])

    def _controls(self):
        self.read_button.state(["disabled" if self.scan or self.change else "!disabled"])
        self._contract_state()
        self.run_button.state(["!disabled" if self.report and not self.change else "disabled"])
        self.rename_button.state(["!disabled" if self.report and self.report.paths else "disabled"])
        self.cancel_button.state(["!disabled" if self.scan else "disabled"])
        self.group_button.configure(text="Par cue" if self.by_path else "Par chemin")
        self.alert_button.configure(text="Tout afficher" if self.alerts else "Alertes seules")
        for button in (self.alert_button, self.group_button):
            button.state(["!disabled" if self.report else "disabled"])
        self.open_button.state(["!disabled" if self._target() else "disabled"])

    def _clear(self, text, color=DIM):
        self._receipt = None
        if self.run:
            self.run.close()
        if self.remap:
            self.remap.close()
        if self.closed:  # Un rappel de fermeture peut avoir détruit la revue.
            return
        if self.next_task is not None:
            self.win.after_cancel(self.next_task)
            self.next_task = None
        self.panel.abandon_handoff()
        self.scan = self.report = self.source = self.process = self.key = None
        self.groups = self.lines = ()
        self.by_path = self.alerts = False
        self.group_table.delete(*self.group_table.get_children())
        self.group_table.heading("Groupe", text="Cue")
        self.table.delete(*self.table.get_children())
        self._details()
        self.badge.configure(text="Lecture locale  ·  Aucune activation ni émission")
        self.summary.configure(text="Ordre de saisie   ·   Plages numériques inclusives", fg=GOLD)
        self.say(text, color)
        self._controls()

    def _forget_receipt(self):
        if self._receipt and not self.closed:
            self._receipt = None
            self.say("Contexte modifié. Relire le lot pour vérifier la correction.", GOLD)

    def _changed(self, *args):
        self._change_context = None  # Même si la saisie revient au texte de départ.
        self._forget_receipt()
        if self.contracts:
            if not args or args[0] == str(self.addresses):
                self.contracts.close()
            else:
                self.contracts.reset("Vérifier la cible puis comparer B.")
        if not self.closed and (self.report or self.scan):
            self._clear("Adresses ou cible modifiées. Relancer la revue.", GOLD)

    def cancel(self, _=None):
        if self.change:
            self.say("Édition déjà transmise. Attendre son accusé avant de relire les cues.", GOLD)
            return "break"
        if not self.closed:
            if self.contracts:
                self.contracts.close()
            self._clear("Revue annulée. Aucune nouvelle demande envoyée.", GOLD)
        return "break"

    def _context(self, *, rename=None):
        b = self.bridge
        busy = b.pending and (rename is None or not b.renaming(rename))
        if (not self.panel._online() or self.panel.sending or busy or b.expected or
                not b.state or b.state.mapped is None or not b._authorized()):
            raise ValueError("Confirmer une cible OSCQuery disponible et attendre la fin des opérations.")
        source = self.panel._catalog()
        state = b.state
        # À l'échéance exacte, soustraire une origine fractionnaire peut donner un âge inférieur à 300 s.
        read_at = maps._timestamp(b.read_at)
        if (state.state not in ("READY", "ARMED") or b.bound.host != source.host
                or b.bound.mode != "OSCQuery" or state.state == "READY" and state.mapped
                or state.generation != b.authorized_generation
                or (state.ip, state.port) != (source.host.osc_ip, source.host.osc_port)
                or not read_at <= time.monotonic() < read_at + maps.LIFETIME):
            raise ValueError("Cible, autorisations ou catalogue périmés.")
        return source, (state.generation, state.state, state.mapped, state.linked, b.serial, b.read_at)

    def _guard(self):
        now = time.monotonic()
        source, key = self._context()
        if (self.process is not self.panel.desk.proc or self.source is not source or self.key != key
                or now < self.last_tick):
            raise ValueError("Session, autorisations, horloge ou catalogue modifiés.")
        self.last_tick = now
        if self.scan and (now >= self.expires or self.pending and now >= self.deadline):
            if self.pending and self.pending.check:
                raise ValueError("Contrôle IFBRIDGE sans réponse. Vérifier la version du moteur et la passerelle.")
            raise ValueError("Délai de lecture dépassé. Aucune relance automatique.")
        revision = self.scan.revision if self.scan else self.report.revision
        if revision is not None and revision < self.panel.last_revision:
            raise ValueError("Le spectacle a changé. Reprendre toute la revue.")
        if self.report:
            self._check_single()

    def _check_single(self):
        """Le volet unitaire et la revue peuvent finir dans les deux ordres."""
        p = self.panel
        sample = p.snapshot or (p.pages[0] if p.pages else None)
        if not sample or sample.revision != self.report.revision:
            return
        saved = next((g.snapshot for g in self.report.cues if g.name == sample.cue), None)
        if saved is None:
            return
        if p.snapshot:
            same = p.snapshot == saved
        else:
            same = all(page.identity == saved.identity and page.total == len(saved.rows)
                       and page.rows == saved.rows[page.start:page.start+maps.PAGE] for page in p.pages)
        if not same:
            raise ValueError(f"Cue {saved.cue} différente à révision identique. Actualiser la cue puis relancer Comparer.")

    def verify(self):
        if self._receipt and (not self.panel._online()
                              or self._receipt != (self.bridge.session, self.panel.last_revision)):
            self._forget_receipt()
        if self.contracts:
            self.contracts.verify()
        if self.closed or not (self.scan or self.report):
            return False
        try:
            self._guard()
            return True
        except ValueError as exc:
            self._clear(str(exc), ERROR)
            return False

    def read(self, _=None):
        if self.closed or self.scan or self.change:
            return
        if self.contracts:
            self.contracts.close()
        self.panel.cancel()
        self._clear("Lecture de la sélection de cues…")
        try:
            if self.panel.pending or self.panel.reload_task or self.panel.verifying or self.bridge.tag:
                raise ValueError("Attendre la fin de la lecture de la cue ou de la passerelle.")
            self.source, self.key = self._context()
            self.process = self.panel.desk.proc
            # Une revue interrompue peut rester ouverte pendant un changement de moteur.
            self.scan = Scan(self.addresses.get(), self.source, self.key[0], self.key[2],
                             self.panel.last_revision)
            self.last_tick = time.monotonic()
            self.expires = self.last_tick+DURATION
            self._send()
        except ValueError as exc:
            self._clear(str(exc), ERROR)

    def _send(self):
        self.next_task = None
        if not self.scan or not self.verify():
            return
        line = self.scan.query(next(REQUESTS))
        req = self.pending
        self.deadline = time.monotonic()+TIMEOUT
        count, total = len(self.scan.cues), len(self.scan.addresses)
        self.summary.configure(text=f"{count} / {total} cues lues     ·     {req.cue}", fg=GOLD)
        step = ("Vérification de la révision et des admissions" if req.check else "Contrôle des admissions" if req.mapped
                else f"Lecture de la page {req.start//maps.PAGE+1}")
        self.say(step+"…")
        self._controls()
        self.panel.desk.dispatch(line)

    def open_run(self):
        if not self.report or self.change or not self.verify():
            return
        if self.run:
            self.run.win.lift()
            return
        if __package__:
            from .mapper_rehearsal import Rehearsal
        else:
            from mapper_rehearsal import Rehearsal
        desk = self.panel.desk
        self.run = desk.mapper_run = Rehearsal(desk, self)

    def combined(self, scan, rows):
        """Only annotate the matching, complete OSC review. Never infer a trigger."""
        bridge = scan.context["BRIDGE STATUS"]
        if (not bridge or scan.revision != self.report.revision
                or tuple(g.name for g in self.report.cues) != scan.addresses
                or (bridge.generation, bridge.state, bridge.mapped, bridge.linked) != self.key[:4]
                or (bridge.ip, bridge.port) != (self.source.host.osc_ip, self.source.host.osc_port)):
            raise ValueError("La revue OSC ne correspond plus au relevé de conduite.")
        for group in self.report.cues:
            address = group.name
            indices = frozenset(line.binding.index for line in group.rows if line.admitted)
            if group.snapshot != scan.maps[address] or indices != scan.indices[address]:
                raise ValueError(f"Paramètres ou admissions modifiés pour {address}.")
            cols, detail, warning = rows[address]
            if not group.snapshot.exists:
                continue
            video, mapped, midi, state, possible = cols
            link = "LINK" in possible
            faults = [r for r in group.rows if r.issues]
            active = [r for r in faults if r.admitted]
            notes = []
            if active:
                state = "Contrat divergent admis"
            elif faults:
                state = "Contrat à vérifier"
            elif len(possible) > 1:
                state = "Envois multiples possibles"
            elif possible and not warning:
                state = "Envoi possible"
            if video != "-":
                video += " ✓" if link else " ×"
            if possible:
                notes.append("Envoi possible au relevé · " + " + ".join(possible))
            if midi.startswith("?"):
                notes.append("Admission MIDI inconnue.")
            if (group.rows or cols[0] != "-") and bridge.state == "READY":
                notes.append("Sortie OSC désarmée.")
            for row in faults:
                reasons = " · ".join(REASONS[k] for k in row.issues)
                status = "encore admis" if row.admitted else "non admis"
                notes.append(f"MAP {row.binding.index} · {status} · {reasons} · {row.binding.path}")
            if len(possible) > 1:
                notes.append("Des messages distincts peuvent avoir des fonctions différentes.")
            notes.append(detail)
            active_text = " + ".join(possible)
            if midi.startswith("?"):
                active_text += (" + " if active_text else "") + "MIDI ?"
            rows[address] = ((video, mapped, midi, state, active_text or "—"), "\n".join(notes),
                             warning or bool(faults) or len(possible) > 1)
        return rows

    def open_contracts(self):
        if self.contracts:
            self.contracts.verify()
            if self.contracts:
                if self.contracts.win.state() == "iconic":
                    self.contracts.win.deiconify()
                self.contracts.win.lift()
            return
        if not self.report or not self.report.paths or not self.verify():
            return
        if __package__:
            from .mapper_contracts import Contracts
        else:
            from mapper_contracts import Contracts
        self.contracts = Contracts(self)

    def open_remap(self):
        if not self.report or not self.report.paths or not self.verify():
            return
        if self.remap:
            if self.remap.win.state() == "iconic":
                self.remap.win.deiconify()
            self.remap.win.lift()
            return
        if __package__:
            from .mapper_remap import MapperRemap
        else:
            from mapper_remap import MapperRemap
        self.remap = MapperRemap(self)

    def submit_change(self, line, tag, count):
        if self.change or not self.remap or not self.verify():
            raise ValueError("Revue périmée. Relire les cues.")
        revision = self.report.revision
        change = tag, count, revision, self.process, time.monotonic()
        self.bridge.begin_rename(self.panel, tag)
        self.change = change
        self._change_context = self.source, self.key
        if self.contracts:
            self.contracts.close()
        if self.closed:
            return
        if self.panel.target:
            self.panel.target = None
            self.panel._failed("Correction en cours. Rouvrir la cue après l’accusé.")
        self._clear("Correction transmise au moteur. Attente de l’accusé…", GOLD)
        # Destroy et les traces Tk peuvent avoir remplacé le catalogue ou le
        # moteur, même à identité de cue, génération et révision égales.
        if self.closed:
            return
        if self.change is not change or self.panel.last_revision != revision or not self._current_change():
            if self.change is change:
                self.change = self._change_context = None
                self.bridge.end_rename(tag, False)
            if not self.change:
                self.say("Contexte modifié. Aucune correction envoyée. Relire le lot.", ERROR)
                self._controls()
            return
        self.panel.desk.dispatch(line)

    def _current_change(self):
        tag, _, revision, proc, started = self.change
        if (self.closed or not self._change_context or self.panel.plan is not self
                or not self.bridge.renaming(tag) or proc is not self.panel.desk.proc
                or self.panel.last_revision > revision + 1
                or not 0 <= time.monotonic() - started < TIMEOUT):
            return False
        try:
            current, identity = self._context(rename=tag)
        except ValueError:
            return False
        source, key = self._change_context
        return source is current and key == identity

    def _finish_change(self, message=""):
        tag, count, revision = self.change[:3]
        current = self._current_change()
        self.change = self._change_context = None
        success = current and message == f"OK MAPCHANGE #{tag} count={count} revision={revision+1}"
        refused = current and message.startswith(f"ERR MAPCHANGE #{tag} ")
        # Une autre commande peut avoir pris exactement la révision attendue.
        # Seul le suffixe du moteur rattache l’alerte au lot en attente.
        applied = (current and message.count(" [MAPCHANGE #") == 1 and re.fullmatch(
            rf"ERR commande appliquée revision={revision+1} mais AUTOSAVE suspendu"
            rf"(?: : [^\r\n]*\S)? \[MAPCHANGE #{tag}\]", message))
        self.bridge.end_rename(tag, success)
        if self.closed:
            return
        if success or applied:
            self.panel.last_revision = max(self.panel.last_revision, revision+1)
            self._receipt = self.bridge.session, revision+1
        if success:
            label = "1 ligne corrigée" if count == 1 else f"{count} lignes corrigées"
            self.say(f"{label} · rév. {revision+1}. Relire le lot avant toute activation.", LIVE)
        elif refused:
            self.say("Édition refusée. " + message.split(" ", 3)[3][:120] + ". Vérifier la cible et relire le lot.", ERROR)
        elif applied:
            self.say("Correction appliquée. Sauvegarde automatique suspendue. Vérifier et sauvegarder.", ERROR)
        elif message.startswith("ERR commande appliquée"):
            alert = "Sauvegarde automatique suspendue. " if " mais AUTOSAVE suspendu" in message else ""
            self.say(f"Correction non confirmée. {alert}Relire le lot et vérifier l’édition appliquée.", ERROR)
        else:
            self.say("Résultat incertain. Vérifier le spectacle et la cible. Aucun renvoi automatique.", ERROR)
        self._controls()

    def _watch_change(self):
        tag, _, _, proc, started = self.change
        if (not self.bridge.renaming(tag) or not self.panel._online() or proc is not self.panel.desk.proc
                or not 0 <= time.monotonic() - started < TIMEOUT):
            self._finish_change()

    def receive(self, message):
        if self.contracts or self._receipt:
            words = message.split(None, 3)
            if (edited(message.split() if words[1:2] == ["COLLAB"] else words)
                    or message.startswith("ERR commande appliquée")):
                self._forget_receipt()
                if self.contracts:
                    self.contracts.close()
            elif message.startswith("OK page="):
                match = re.search(r"\brevision=([0-9]{1,20})\b", message)
                if self._receipt and (not match or int(match[1]) != self._receipt[1]):
                    self._forget_receipt()
                if self.contracts and (not match or int(match[1]) != self.contracts.ref.revision):
                    self.contracts.close()
        if self.change:
            # L’accusé doit également invalider les autres vues de l’éditeur.
            words = message.split(" ", 3)
            if (words[:3] in (["OK", "MAPCHANGE", f"#{self.change[0]}"],
                              ["ERR", "MAPCHANGE", f"#{self.change[0]}"])
                    or message.startswith("ERR commande appliquée")):
                self._finish_change(message)
            return False
        if self.closed or not (self.scan or self.report):
            return False
        if self.pending and self.pending.matches(message):
            if self.verify():
                try:
                    result = self.scan.accept(message)
                    if self.scan.revision is not None:
                        self.panel.last_revision = self.scan.revision
                    if self.verify():
                        if result:
                            self.scan = None
                            self.report = result
                            self._check_single()
                            self._display()
                        else:
                            self.next_task = self.win.after_idle(self._send)
                except ValueError as exc:
                    self._clear(str(exc), ERROR)
            return True
        parts = message.split()
        if len(parts) < 2:
            return False
        if parts[0] == "OK" and parts[1].startswith("page="):
            revision = self.scan.revision if self.scan else self.report.revision
            if revision is not None and revision < self.panel.last_revision:
                self._clear("La révision du spectacle a changé. Relancer la revue.", GOLD)
        elif (parts[1] != "MAPVIEW" and edited(parts)) or message.startswith("ERR commande appliquée"):
            self._clear("Spectacle modifié. Relancer la revue.", GOLD)
        return False

    def _display(self):
        report = self.report
        count = sum(len(cue.rows) for cue in report.cues)
        bad = sum(bool(row.issues) for cue in report.cues for row in cue.rows)
        risky = sum(bool(row.issues) and row.admitted for cue in report.cues for row in cue.rows)
        host = self.source.host
        self.badge.configure(text=f"Rév. {report.revision}   ·   {host.osc_ip}:{host.osc_port}"
                                  f"   ·   {len(report.cues)} cues, {len(report.paths)} chemins")
        self.summary.configure(text=f"{count} lignes   ·   {bad} incompatibles dont {risky} admises",
                               fg=ERROR if risky else GOLD if bad else LIVE)
        self.group_table.delete(*self.group_table.get_children())
        self.group_table.heading("Groupe", text="Chemin" if self.by_path else "Cue")
        groups = report.paths if self.by_path else report.cues
        self.groups = tuple(g for g in groups if not self.alerts or g.alert)
        self.lines = ()
        for i, group in enumerate(self.groups):
            rows = group.rows
            values = (_short(group.name, 65), group.state, len(rows), sum(r.admitted for r in rows),
                      sum(bool(r.issues) for r in rows), sum(r.repeated for r in rows),
                      sum(r.relation == "SAME" for r in rows), sum(r.relation == "CHANGE" for r in rows))
            tags = (("critical",) if any(r.admitted and r.issues for r in rows)
                    else ("alert",) if group.alert else ())
            self.group_table.insert("", "end", iid=str(i), values=values, tags=tags)
        self._focus(self.group_table, self.groups)
        self.show_group()

    @staticmethod
    def _focus(table, items):
        if items:
            first = str(next((i for i, item in enumerate(items) if item.alert), 0))
            table.selection_set(first)
            table.focus(first)
            table.see(first)

    @staticmethod
    def _selected(table, items):
        chosen = table.selection()
        if len(chosen) == 1 and chosen[0].isdecimal() and int(chosen[0]) < len(items):
            return items[int(chosen[0])]
        return None

    def toggle_group(self):
        if self.report and self.verify():
            self.by_path = not self.by_path
            self._display()

    def toggle_alerts(self):
        if self.report and self.verify():
            self.alerts = not self.alerts
            self._display()

    def show_group(self, _=None):
        if self.closed or not self.report:
            return
        group = self._selected(self.group_table, self.groups)
        rows = group.rows if group else ()
        lines = tuple(r for r in rows if not self.alerts or r.alert)
        if lines != self.lines or not lines:
            self.lines = lines
            self.table.delete(*self.table.get_children())
            for i, row in enumerate(lines):
                b = row.binding
                values = (row.cue, b.index, _short(b.path, 65), LABELS[b.kind], _short(_value(b), 32),
                          REASONS[row.issues[0]] if row.issues else "Valide", "Oui" if row.admitted else "—",
                          RELATIONS[row.relation])
                tags = (("critical",) if row.admitted and row.issues else ("alert",) if row.alert else ())
                self.table.insert("", "end", iid=str(i), values=values, tags=tags)
            self._focus(self.table, lines)
        self.inspect()

    def inspect(self, _=None):
        if self.closed or not self.report:
            return
        self._controls()
        row = self._selected(self.table, self.lines)
        if row is None:
            self._details()
            group = self._selected(self.group_table, self.groups)
            if group and not group.rows:
                self.say(f"Cue {group.name} · {group.state}.", GOLD)
            elif not self.groups:
                self.say("Aucun chemin à afficher avec ces critères.")
            else:
                self.say("Choisir une ligne pour connaître le détail et la cue précédente.")
            return
        self._details(row.binding.path, _value(row.binding))
        notes = [REASONS[reason] for reason in row.issues]
        if row.admitted and row.issues:
            notes.insert(0, "Encore admise")
        if row.repeated:
            notes.append("Valeurs en conflit dans la cue" if row.conflict else "Répétée dans la cue")
        if row.previous:
            cue, index = row.previous
            notes.append(f"Précédente {cue} n° {index}")
        self.say("  ·  ".join(notes) or "Première occurrence de ce chemin dans la liste.",
                 ERROR if row.admitted and row.issues else GOLD if row.alert else DIM)

    def _target(self):
        if not self.report:
            return None
        group = self._selected(self.group_table, self.groups)
        if not group:
            return None
        row = self._selected(self.table, self.lines)
        if row:
            if group.name != (row.binding.path if self.by_path else row.cue):
                return None
            cue = next(g for g in self.report.cues if g.name == row.cue)
            return cue.snapshot, row.binding.index
        if group.snapshot and group.snapshot.exists and not group.rows:
            return group.snapshot, None
        return None

    def open_selected(self, event=None):
        if self.closed or not self.report or not self.verify():
            return
        if self.remap:
            self.remap.cancel()
        if event and event.type == tk.EventType.ButtonPress:
            row = self.table.identify_row(event.y)
            if not row or self.table.selection() != (row,):
                return
        target = self._target()
        if target:
            try:
                self.panel.open_from_plan(*target)
            except ValueError as exc:
                self.say(str(exc), GOLD)
        return "break"

    def _tick(self):
        self.timer = None
        if not self.closed:
            self.verify()
            if self.change:
                self._watch_change()
            if self.remap:
                self.remap.tick()
            self.timer = self.win.after(150, self._tick)

    def _hidden(self, event):
        if event.widget is self.win and self.run:
            self.run.close()
        if event.widget is self.win and self.remap:
            self.remap.cancel()
        if event.widget is self.win and self.scan:
            self.cancel()

    def _destroyed(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.run:
            self.run.close()
        if self.contracts:
            self.contracts.close()
        if self.remap:
            self.remap.close()
        if self.change:
            self._finish_change()
        for callback in (self.timer, self.next_task):
            if callback is not None:
                self.win.after_cancel(callback)
        self.scan = self.report = self.source = self.process = self.key = None
        self.timer = self.next_task = None
        self.groups = self.lines = ()
        if self.panel.plan is self:
            self.panel.plan = None
        if destroy:
            self.panel.abandon_handoff()
            self.win.destroy()
