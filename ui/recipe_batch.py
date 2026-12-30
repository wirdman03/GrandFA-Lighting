"""Revue d’une séquence et fusion des seules recettes figées devenues périmées."""
from collections import Counter
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import filedialog, ttk

if __package__:
    from . import recipe_share, surface_cue_number as cue_number
    from .gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, _row, _button, _field, _label, edited, number, watch_write
    from .recipes import ACTIONS, ATTRIBUTES, KINDS, PAGE, REQUESTS, preview
else:
    import recipe_share
    import surface_cue_number as cue_number
    from gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, _row, _button, _field, _label, edited, number, watch_write
    from recipes import ACTIONS, ATTRIBUTES, KINDS, PAGE, REQUESTS, preview


SIZE = 32
MAX, MAX_KEYS = 2**64 - 1, 2 * 65535 * len(ATTRIBUTES)
TAGS = count(1)
WAIT, CONFIRM = 8, 20
INVALID_PRESS = object()
STATES = {"EMPTY": "Sans recette", "AUTO": "Dynamique", "FRESH": "Figé à jour",
          "STALE": "À recalculer", "ORPHAN": "Figé sans ligne", "MISSING": "Cue absente"}
COLUMNS = (("Choix", 58), ("Cue", 80), ("État", 120), ("Lignes", 62), ("Avant", 80),
           ("Après", 80), ("Ajouts", 80), ("Modifs", 80), ("Retraits", 82),
           ("Saisies", 80), ("Masqués", 86))
DETAIL = (("ID", 95), ("Attribut", 145), ("Couche", 130), ("Décision", 195), ("Proposition", 215))


def _num(text, high=MAX, low=0):
    if not re.fullmatch(r"0|[1-9][0-9]{0,19}", text) or not low <= int(text) <= high:
        raise ValueError("Compteur ou identifiant de recette incorrect.")
    return int(text)


def _fields(msg, verb, tag, names):
    fields = msg.split(" ")
    if (len(msg) > 8192 or not msg.isascii() or fields[:3] != ["OK", verb, f"#{tag}"]
            or not 0 < tag <= MAX or not 0 <= len(fields) - 3 - len(names) <= SIZE):
        raise ValueError("Réponse de séquence incomplète ou inattendue.")
    values = []
    for name, field in zip(names, fields[3:]):
        key, _, value = field.partition("=")
        if key != name or not value:
            raise ValueError(f"Champ {name} manquant.")
        values.append(value)
    return values, fields[3+len(names):]


@dataclass(frozen=True)
class Cue:
    number: cue_number.CueId
    identity: int
    state: str
    lines: int
    before: int
    after: int
    added: int
    updated: int
    dropped: int
    manual: int
    collisions: int

    @property
    def eligible(self):
        return self.state == "STALE"


@dataclass(frozen=True)
class Review:
    seq: int
    revision: int
    start: int
    total: int
    rows: tuple[Cue, ...]


@dataclass(frozen=True)
class Plan:
    seq: int
    revision: int
    ticket: int
    rows: tuple[Cue, ...]

    @property
    def numbers(self):
        return " ".join(str(row.number) for row in self.rows)


def _cue(word, missing=False):
    fields = word.split("@")
    if len(fields) != 11 or fields[2] not in STATES:
        raise ValueError("Ligne de cue illisible.")
    n, identity, state, lines, *counts = fields
    cue = Cue(cue_number.parse_wire(n), _num(identity), state, _num(lines, 65535),
              *(_num(text, MAX_KEYS) for text in counts))
    a, z, add, update, drop, manual, masked = (cue.before, cue.after, cue.added, cue.updated,
                                              cue.dropped, cue.manual, cue.collisions)
    changed = add + update + drop > 0
    if (a + add != z + drop or drop + update > a or masked > min(manual, z)
            or max(z + drop, z + manual - masked) > MAX_KEYS):
        raise ValueError("Les nombres de liens et de collisions ne concordent pas.")
    if state == "MISSING":
        valid = missing and not (cue.identity or cue.lines or manual or a or z)
    elif state in ("EMPTY", "ORPHAN"):
        valid = cue.identity and not cue.lines and not z and ((state == "ORPHAN") == (a > 0))
    else:
        valid = cue.identity and cue.lines and a and z and changed == cue.eligible
    if not valid:
        raise ValueError("État de recette incompatible avec les compteurs.")
    return cue


def _rows(words, missing=False):
    rows = tuple(_cue(word, missing) for word in words)
    identities = [row.identity for row in rows if row.identity]
    if len(set(identities)) != len(identities) or len(set(r.number for r in rows)) != len(rows):
        raise ValueError("Numéro ou identité de cue en double.")
    return rows


def parse_page(msg, tag, seq, start):
    fields, words = _fields(msg, "COOKPAGE", tag, ("revision", "seq", "start", "total"))
    revision, actual, place, total = fields
    total = _num(total, 65535)
    if (_num(actual, 65535, 1) != seq or _num(place, 65535) != start or start % SIZE
            or start and start >= total or len(words) != min(SIZE, total-start)):
        raise ValueError("Séquence, page ou nombre de cues incorrect.")
    rows = _rows(words)
    previous = 0
    for i, row in enumerate(rows, start):
        # Rank in the numeric domain, distinct from the 65 535 row capacity.
        rank = cue_number.ordinal(row.number)
        if not max(i, previous) < rank <= cue_number.ordinal(65535) - (total - i - 1):
            raise ValueError("Ordre ou rang des cues incorrect.")
        previous = rank
    return Review(seq, _num(revision), start, total, rows)


def parse_plan(msg, tag, page, chosen):
    fields, words = _fields(msg, "COOKPLAN", tag, ("revision", "seq", "ticket", "state", "changed"))
    revision, seq, ticket, state, changed = fields
    if (_num(revision) != page.revision or _num(seq, 65535, 1) != page.seq
            or not 1 <= len(chosen) <= SIZE or len(words) != len(chosen)):
        raise ValueError("Séquence ou révision différente. Relire la séquence.")
    rows = _rows(words, missing=True)
    if any(r.number != selected.number for r, selected in zip(rows, chosen)):
        raise ValueError("La liste ou l’ordre des cues a changé.")
    changed, ticket = _num(changed, SIZE), _num(ticket)
    if changed != sum(r.eligible for r in rows):
        raise ValueError("Le nombre de calculs à refaire est incohérent.")
    ready = changed == len(rows)
    if bool(ticket) != ready or state != ("READY" if ready else "INVALID"):
        raise ValueError("Autorisation de fusion incohérente.")
    if ready and (page.revision == MAX or rows != chosen):
        raise ValueError("Identité ou bilan différent de la revue. Relire la séquence.")
    return Plan(page.seq, page.revision, ticket, rows)


def parse_detail(msg, tag, page, cue, start, previous=None):
    """COOKCHECK privilégie les saisies, la revue compte aussi les liens sous ces saisies."""
    fields = msg.split(" ")
    address = f"{page.seq}:{cue.number}"
    if len(msg) > 16384 or fields[:3] != ["OK", "COOKCHECK", f"#{tag}"]:
        raise ValueError("Réponse de détail illisible.")
    detail = preview(fields[3:], address, start, "MERGE")
    hidden = cue.dropped - detail.dropped
    if (not detail.rows or detail.revision != page.revision or detail.collisions != cue.collisions
            or not 0 <= hidden <= cue.manual - cue.collisions
            or detail.total != cue.after + cue.manual - cue.collisions + detail.dropped):
        raise ValueError("Le détail ne correspond plus au bilan de la cue.")
    seen = detail.rows
    if previous and previous.start != start:
        earlier, later = sorted((detail, previous), key=lambda p: p.start)
        if earlier[3:7] != later[3:7] or max(earlier.rows) >= min(later.rows):
            raise ValueError("Les deux pages de détail ne concordent pas.")
        seen = earlier.rows | later.rows
    counts = Counter(action for action, _ in seen.values())
    overlaps = sum(action == "KEEP" and value != "-" for action, value in seen.values())
    limits = {"KEEP": cue.manual, "DROP": detail.dropped, "ADD": cue.added,
              "UPDATE": cue.updated, "SAME": cue.after - cue.added - cue.updated}
    if (any(counts[k] > limit for k, limit in limits.items())
            or counts["KEEP"]-overlaps > cue.manual-cue.collisions
            or overlaps > cue.collisions
            or cue.manual - counts["KEEP"] + detail.dropped - counts["DROP"] > detail.total-len(seen)):
        raise ValueError("Le détail dépasse les compteurs de la cue.")
    return detail


@dataclass(frozen=True)
class Request:
    verb: str
    tag: int
    start: int
    context: object
    deadline: float


def label(box, title="", color=INK, size=14, **opts):
    return _label(box, title, color, -size, **opts)


def enable(widget, condition):
    widget.state(["!disabled" if condition else "disabled"])


class RecipeBatch:
    def __init__(self, host, seq):
        self.host, self.desk = host, host.desk
        self.win = win = tk.Toplevel(host.win, bg=BG, padx=12, pady=8)
        win.title("GrandFA   /   Recettes par séquence")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.minsize(946, 632)
        win.geometry("974x664")
        self.closed = self.changed = False
        self.process = self.desk.proc
        self.pending = self.page = self.plan = self.detail = self.subject = None
        self.confirming = self.pressed = self.timer = self.focus_job = None
        self.last_tag = self.confirm_until = 0
        self.picked, self.fences, self.known = {}, {}, {}
        self.dependencies = self.projection = None
        self.simulation = None
        self.share = None
        self.offer = ()
        self.sequence = tk.StringVar(win, str(seq))
        self.index = tk.StringVar(win, "1")
        self.build()
        watch_write(win, self.sequence, self.address_changed)
        win.bind("<Escape>", self.cancel)
        win.bind("<Deactivate>", self.blur)
        win.bind("<FocusOut>", self.focus_out)
        self.render()
        self.tick()

    def build(self):
        win = self.win
        top = _row(win)
        label(top, "RECETTES   /   Séquence", LIVE, 16).pack(side="left", padx=(0, 8))
        self.seq_input = _field(top, self.sequence, 6)
        self.read_button = _button(top, "Lire la séquence", self.read)
        self.status = label(top, color=GOLD, width=1)
        self.status.pack(side="left", fill="x", expand=True, padx=6)
        self.export_button = _button(top, "Exporter…", self.export_share)
        self.import_button = _button(top, "Ouvrir un lot…", self.import_share)
        _button(top, "Fermer", self.close)
        nav = _row(win)
        self.title = label(nav, color=INK, size=15, width=1)
        self.title.pack(side="left", fill="x", expand=True)
        self.dependencies_button = _button(nav, "Dépendances…", self.open_dependencies)
        self.previous = _button(nav, "‹", lambda: self.turn(-1))
        self.next = _button(nav, "›", lambda: self.turn(1))
        for item in self.previous, self.next:
            item.configure(width=3)
        label(nav, "Page", DIM, 13).pack(side="left", padx=(8, 4))
        self.page_input = _field(nav, self.index, 6)
        self.page_count = label(nav, "/ 1", DIM, 13)
        self.page_count.pack(side="left", padx=(0, 8))
        self.jump_button = _button(nav, "Aller", self.jump)
        for entry in self.seq_input, self.page_input:
            entry.bind("<Return>", lambda _: "break")
            entry.bind("<KP_Enter>", lambda _: "break")
        bar = _row(win)
        self.toggle_button = _button(bar, "Cocher / retirer", self.toggle, True)
        self.mark_button = _button(bar, "Cocher la page", self.mark_page, True)
        self.clear_button = _button(bar, "Vider le lot", self.clear, True)
        self.detail_button = _button(bar, "Détail des liens…", self.inspect, True)
        self.render_button = _button(bar, "Fondu…", self.open_projection, True)
        self.return_button = _button(bar, "Retour au bilan", self.back, True)
        bottom = _row(win)
        bottom.pack_configure(side="bottom")
        self.confirm_button = ttk.Button(bottom, text="Confirmer la fusion", width=0, command=self.commit)
        for event in ("<ButtonPress-1>", "<KeyPress-space>"):
            self.confirm_button.bind(event, self.press)
        self.cancel_button = _button(bottom, "Annuler", self.cancel)
        self.cancel_button.pack_configure(side="right")
        self.plan_button = _button(bottom, "Prévisualiser le lot", self.preview)
        self.plan_button.pack_configure(side="right")
        self.verify_button = _button(bottom, "Vérifier la fusion…", self.prepare)
        self.verify_button.pack_configure(side="right")
        self.plan_buttons = self.import_button, self.export_button, self.plan_button, self.verify_button
        for button in self.plan_buttons:
            button.bind("<ButtonPress-1>", self.check_press)
            button.bind("<KeyPress-space>", self.check_press)

        def strip(size, color, lines, text=""):
            widget = label(win, text, color, size, height=lines, width=1, wraplength=882,
                           anchor="w", justify="left")
            widget.pack(side="bottom", fill="x", pady=1)
            return widget

        strip(13, GOLD, 1, "Fusion figée au prochain départ. Saisies conservées. "
              "L’édition désarme les plans MIDI de cues, même en aveugle.")
        self.hint = strip(14, DIM, 2)
        # Long fractional cue IDs may wrap to a fourth line on X11.
        self.selection = strip(13, LIVE, 4)
        self.effects = strip(13, INK, 2)
        self.context = strip(13, GOLD, 2)

        area = tk.Frame(win, bg=PANEL)
        area.pack(fill="both", expand=True, pady=(3, 4))
        style = ttk.Style(win)
        style.configure("RecipeBatch.Treeview", rowheight=30, font=("Helvetica", -14))
        style.configure("RecipeBatch.Treeview.Heading", font=("Helvetica", -13, "bold"))
        self.table = table = ttk.Treeview(area, style="RecipeBatch.Treeview", selectmode="browse",
                                         show="headings", height=5)
        self.columns = None
        scroll = ttk.Scrollbar(area, command=table.yview, orient="vertical")
        table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        table.tag_configure("picked", foreground=BG, background=LIVE)
        table.tag_configure("warn", foreground=BG, background=GOLD)
        table.bind("<<TreeviewSelect>>", self.explain)
        table.bind("<Button-1>", self.tap)
        table.bind("<space>", self.toggle)
        table.bind("<Double-Button-1>", lambda _: "break")

    @property
    def writing(self):
        return bool(self.pending and self.pending.verb == "COOKMERGE")

    @property
    def chosen(self):
        return tuple(self.picked[i] for i in sorted(self.picked))

    def current(self):
        if self.closed or self.process is None:
            return False
        if self.desk.proc is self.process and self.host._online():
            return True
        # Un aller-retour A → B → A peut précéder le prochain tick. Ne jamais
        # retrouver l'accord de A, même à révision et ticket identiques.
        self.process = None
        self.changed = True
        return False

    def attached(self):
        # Les prédicats de dessin peuvent observer une rupture. Fermer les
        # fenêtres seulement à l'entrée d'un geste, d'un reçu ou du minuteur.
        if self.current():
            return True
        if not self.closed and (self.page or self.pending):
            self.failed("Liaison perdue. Vérifier toute fusion déjà envoyée puis relire la séquence.")
        return False

    def matches(self):
        return bool(self.current() and self.page and self.sequence.get().lstrip("0") == str(self.page.seq))

    def say(self, text, color=DIM):
        if not self.closed:
            self.hint.configure(text=text, fg=color)

    def rows(self):
        if self.offer:
            return self.offer
        return self.plan.rows if self.plan else self.page.rows if self.page else ()

    def selected(self):
        selection = self.table.selection()
        if selection and not self.detail:
            return next((r for r in self.rows() if str(r.number) == selection[0]), None)

    def position(self):
        if self.detail:
            return self.detail.start, self.detail.total, PAGE
        if self.page and not self.plan and not self.offer:
            return self.page.start, self.page.total, SIZE
        return 0, len(self.rows()), SIZE

    def controls(self):
        if self.closed:
            return
        if self.projection:
            self.projection.sync()
        idle = not self.scanning and not self.pending and not self.confirming and not self.projection
        active = idle and self.matches()
        browse = active and not self.plan and not self.detail and not self.offer
        self.import_button.configure(text="Retenir ce lot" if self.offer else "Ouvrir un lot…")
        enable(self.import_button, active and not self.picked and not self.plan and not self.detail)
        enable(self.export_button, active and self.reviewed())
        enable(self.render_button, active and self.reviewed())
        start, total, step = self.position()
        row = self.selected()
        if self.dependencies:
            self.dependencies.sync()
        enable(self.dependencies_button, browse and self.page.rows)
        enable(self.seq_input, idle)
        enable(self.read_button, idle)
        enable(self.previous, active and start > 0)
        enable(self.next, active and start + step < total)
        enable(self.page_input, active and step < total)
        enable(self.jump_button, active and step < total)
        enable(self.toggle_button, browse and row and row.eligible)
        enable(self.mark_button, browse and any(r.eligible for r in self.rows()))
        enable(self.clear_button, browse and self.picked)
        enable(self.detail_button, active and row and row.lines and (not self.plan or self.plan.ticket))
        enable(self.return_button, active and self.detail)
        enable(self.plan_button, browse and self.picked)
        enable(self.verify_button, active and self.plan and self.plan.ticket and not self.detail)
        enable(self.cancel_button, not self.writing and (
            self.scanning or self.plan or self.pending or self.detail or self.picked or self.offer))
        if self.confirming:
            self.confirm_button.pack(side="left", ipady=4)
        else:
            self.confirm_button.pack_forget()

    def render(self, focus=None):
        if self.closed:
            return
        table, rows = self.table, self.rows()
        columns = DETAIL if self.detail else COLUMNS
        table.delete(*table.get_children())
        if columns is not self.columns:
            table.configure(columns=tuple(range(len(columns))))
            for i, (text, width) in enumerate(columns):
                table.heading(i, text=text)
                table.column(i, anchor="center", width=width, minwidth=40)
            self.columns = columns
        start, total, step = self.position()
        page = 1 + start//step
        self.index.set(page)
        self.page_count.configure(text=f"/ {max(1, (total+step-1)//step)}")
        self.status.configure(text=(f"S{self.page.seq}   ·   r{self.page.revision}" if self.page
                                    else "Séquence à lire"), fg=LIVE if self.page else GOLD)
        if self.detail:
            d = self.detail
            title = f"Cue {d.cue}   /   Liens {start+1}–{start+len(d.rows)} sur {total}"
            for (ident, attr, kind), (action, proposal) in d.rows.items():
                collision = action == "KEEP" and proposal != "-"
                table.insert("", "end", iid=f"{ident}:{attr}:{kind}",
                             values=(ident, attr, KINDS[kind], ACTIONS[action],
                                     "—" if proposal == "-" else proposal),
                             tags=("warn",) if collision or action == "DROP" else ())
        else:
            if self.offer:
                title = f"Comparaison locale   /   {total} cues proposées"
            elif self.plan:
                title = f"Aperçu du lot   /   Cues retenues {total}" if self.plan.ticket else "Lot refusé"
            else:
                title = (f"Rangs {start+1}–{start+len(rows)} sur {total}   ·   "
                         f"{sum(r.eligible for r in rows)} à recalculer ici") if rows else "Revue de séquence"
            for r in rows:
                picked = r.number in self.picked
                tag = "picked" if picked and r.eligible else "warn" if r.state in ("ORPHAN", "MISSING") else ""
                table.insert("", "end", iid=str(r.number), tags=(tag,) if tag else (),
                             values=("Oui" if picked else "·" if r.eligible else "—", str(r.number),
                                     STATES[r.state], r.lines, r.before, r.after, r.added,
                                     r.updated, r.dropped, r.manual, r.collisions))
        self.title.configure(text=title)
        if table.get_children():
            if focus is None or not table.exists(str(focus)):
                focus = None if self.detail else next((r.number for r in rows if r.eligible), None)
            key = str(focus) if focus is not None else table.get_children()[0]
            table.selection_set(key)
            table.focus(key)
            table.see(key)
        self.explain()
        self.summary()

    def summary(self):
        rows = self.offer or (self.plan.rows if self.plan else self.chosen)
        if not rows:
            self.selection.configure(text="Lot vide   /   Cocher jusqu’à 32 cues à recalculer, même sur plusieurs pages.")
            self.effects.configure(text="Avant et Après comptent les liens de recette, y compris sous les saisies.\n"
                                   "« Masqués » indique combien de propositions sont couvertes par une saisie de même couche.")
            return
        names = ", ".join(str(r.number) for r in rows)
        prefix = "Proposition non retenue" if self.offer else "Lot"
        self.selection.configure(text=f"{prefix}   {len(rows)} / 32   ·   Cues   " + names)
        totals = [sum(getattr(r, key) for r in rows) for key in
                  ("before", "after", "added", "updated", "dropped", "manual", "collisions")]
        self.effects.configure(text=(
            "Liens {} → {}   ·   Ajouts {}   ·   Modifications {}   ·   Retraits {}\n"
            "Saisies conservées {}   ·   Propositions masquées {}   ·   Un retrait peut révéler un niveau hérité."
        ).format(*totals))

    def explain(self, _event=None):
        if self.closed:
            return
        text = "Choisir une ligne pour examiner ses effets."
        if self.detail and self.table.selection():
            ident, attr, kind = self.table.selection()[0].split(":")
            item = self.detail.rows.get((int(ident), attr, kind))
            if item:
                action, proposal = item
                note = {
                    "KEEP": "La saisie reste prioritaire." if proposal != "-" else "La saisie reste en place.",
                    "ADD": "Nouveau lien au preset.", "UPDATE": "Le lien calculé change.",
                    "DROP": "Lien retiré. Une valeur héritée peut redevenir visible.",
                    "SAME": "Le lien calculé reste identique.",
                }[action]
                text = f"ID {ident}   ·   {attr}   ·   {KINDS[kind]}   /   {note}"
                masked = self.subject.dropped - self.detail.dropped
                text += f"\nRetraits visibles {self.detail.dropped}   ·   Retraits sous une saisie {masked}."
        elif not self.detail:
            r = self.selected()
            if r:
                text = f"Cue {self.page.seq}:{r.number}   /   " + {
                    "EMPTY": "Aucune recette à calculer.",
                    "FRESH": "Liens figés conformes aux recettes.",
                    "AUTO": "Les groupes sont lus à chaque départ. Le lot garde ce mode dynamique.",
                    "STALE": "Le calcul figé diffère des lignes actuelles. Cette cue peut rejoindre le lot.",
                    "ORPHAN": "Plus de ligne. Revoir cette cue seule dans le mode Dynamique pour retirer le calcul.",
                    "MISSING": "Cette cue ne figure plus dans la séquence. Relire la revue.",
                }[r.state]
                text += f"\nSaisies conservées {r.manual}   ·   Propositions masquées par ces saisies {r.collisions}."
        self.context.configure(text=text)
        self.controls()

    @property
    def scanning(self):
        return bool(self.dependencies and self.dependencies.busy)

    def open_projection(self):
        if self.projection:
            self.projection.win.lift()
        elif not self.confirming and self.reviewed():
            self.projection = TransitionDialog(self)
            self.controls()

    def close_projection(self):
        if self.projection:
            self.projection.destroy()

    def open_dependencies(self):
        if self.dependencies:
            self.dependencies.win.lift()
        elif self.can_pick() and self.page.rows:
            if __package__:
                from .recipe_dependencies import Dependencies
            else:
                from recipe_dependencies import Dependencies
            self.dependencies = Dependencies(self)

    def close_dependencies(self):
        if self.dependencies:
            self.dependencies.close()

    def can_pick(self):
        return (not self.offer and not self.scanning and not self.pending and not self.plan and not self.confirming
                and not self.detail and self.matches())

    def tap(self, event):
        t = self.table
        if (self.can_pick() and t.identify_region(event.x, event.y) == "cell"
                and t.identify_column(event.x) == "#1"):
            key = t.identify_row(event.y)
            if key:
                t.selection_set(key)
                self.toggle()
            return "break"

    def toggle(self, _event=None):
        if self.can_pick():
            self.toggle_choice(self.selected())
        return "break"

    def toggle_choice(self, row):
        if not self.can_pick() or not row or not row.eligible or self.known.get(row.identity) != row.number:
            return
        focus = self.selected()
        if row.number in self.picked:
            self.picked.pop(row.number)
        elif len(self.picked) == SIZE:
            self.say("Le lot contient déjà 32 cues. Retirer une cue avant d’en ajouter une autre.", GOLD)
            return
        else:
            self.picked[row.number] = row
        self.render(focus.number if focus else None)
        self.say("Choix local. Prévisualiser le lot pour revoir toutes les cues cochées.")

    def mark_page(self):
        if not self.can_pick():
            return
        additions = {r.number: r for r in self.page.rows if r.eligible}
        if len(self.picked.keys() | additions.keys()) > SIZE:
            self.say("Cette page dépasserait 32 cues. Choisir des lignes individuelles. Lot inchangé.", ERROR)
            return
        self.picked.update(additions)
        self.render()
        self.say("Les calculs périmés de cette page sont cochés. Les autres pages gardent leur sélection.")

    def clear(self):
        if self.can_pick():
            self.picked.clear()
            self.render()
            self.say("Choix local effacé. Aucune cue modifiée.")

    def reset(self):
        # Un relâchement tardif ne doit pas préparer le nouvel aperçu.
        for button in self.plan_buttons:
            button.state(["!pressed", "!active"])
        self.close_projection()
        self.simulation = None
        self.share = None
        self.offer = ()
        self.close_dependencies()
        self.confirming = self.pending = self.detail = self.subject = self.page = self.plan = None
        self.picked.clear()
        self.fences.clear()
        self.known.clear()
        self.render()

    def failed(self, message, *, changed=True):
        self.changed |= changed
        self.reset()
        self.say(message, ERROR)

    def address_changed(self, *_):
        if not self.closed and not self.writing:
            self.reset()
            self.say("Choisir Lire la séquence pour charger ses cues.")

    def cancel(self, _event=None):
        if not self.attached():
            return "break"
        self.close_projection()
        if self.share or self.offer:
            self.reset()
            self.say("Échange annulé. Relire la séquence. Aucune fusion envoyée.")
            return "break"
        if self.scanning:
            self.close_dependencies()
            self.say("Lecture interrompue. Choix du lot conservés.")
            return "break"
        if self.writing:
            self.say("Ordre déjà envoyé. Attendre le résultat puis vérifier les cues.", GOLD)
        else:
            if self.plan and not self.plan.ticket:
                self.reset()
            elif not (self.pending or self.plan or self.detail):
                self.picked.clear()
            self.pending = self.detail = self.subject = self.plan = self.confirming = None
            self.render()
            self.say("Revue interrompue. Aucune fusion envoyée. Refaire l’aperçu avant de confirmer.")
        return "break"

    def focus_out(self, _event):
        if self.confirming and not self.focus_job and not self.closed:
            self.focus_job = self.win.after_idle(self.check_focus)

    def check_focus(self):
        self.focus_job = None
        if self.confirming and not self.closed:
            try:
                widget = self.win.focus_displayof()
            except KeyError:
                widget = None
            if not widget or widget.winfo_toplevel() != self.win:
                self.cancel()

    def blur(self, _event=None):
        if self.confirming:
            self.cancel()

    def query(self, verb, args, start=0, context=None):
        if not self.current() or self.pending or self.scanning:
            return
        if verb in ("COOKCHECK", "RECIPES"):
            tag = (next(REQUESTS)-1) % (2**32-1) + 1
            mode = " MERGE" if verb == "COOKCHECK" else ""
            line = f"{verb} {self.page.seq}:{context.number}{mode} {start} {tag}"
        elif verb == "SCENEGET":
            tag = next(recipe_share.SCENES)
            if tag >= 1 << 60:
                raise ValueError("Numéros de lecture du patch épuisés.")
            line = f"SCENEGET {tag} {start}"
        else:
            self.last_tag = tag = next(TAGS)
            line = f"{verb} {tag} {args}"
        if verb in ("COOKPAGE", "COOKPROOF", "RECIPES"):
            line += " CUES3"
        self.pending = Request(verb, tag, start, context, time.monotonic()+WAIT)
        self.controls()
        self.say("Fusion envoyée. Attendre le résultat." if self.writing else "Lecture en cours…", GOLD)
        self.desk.dispatch(line)

    def export_share(self):
        if not self.reviewed() or self.confirming or self.projection:
            return
        plan = self.plan
        path = filedialog.asksaveasfilename(parent=self.win, title="Exporter la proposition sans ticket",
                                          defaultextension=".json", filetypes=[("Proposition JSON", "*.json")])
        if path and plan is self.plan and self.reviewed() and not self.confirming and not self.projection:
            self.begin_share(path)

    def import_share(self):
        if (not self.attached() or not self.matches() or self.scanning or self.pending
                or self.detail or self.confirming or self.picked or self.plan):
            return
        if self.offer:
            self.picked = {cue.number: cue for cue in self.offer}
            self.offer = ()
            self.render()
            self.say("Choix locaux retenus. Ajuster les coches puis prévisualiser le lot avant toute fusion.")
            return
        page = self.page
        path = filedialog.askopenfilename(parent=self.win, title="Comparer une proposition de recettes",
                                         filetypes=[("Proposition JSON", "*.json")])
        if not path or self.page is not page or not self.can_pick() or self.picked:
            return
        try:
            doc = recipe_share.loads(recipe_share.read_document(path, recipe_share.MAX_BYTES))
        except (OSError, ValueError) as exc:
            self.say(f"Proposition refusée · {exc}", ERROR)
            return
        self.begin_share(path, doc)

    def begin_share(self, path, remote=None, measurement=None):
        self.close_dependencies()
        self.plan = None
        self.simulation = (recipe_share.Transition.from_report(remote["transition"], remote["cues"])
                           if remote and remote["version"] == 7 else
                           measurement.transition if measurement else None)
        self.share = recipe_share.scan(self, path, remote, measurement)
        self.render()
        self.share_step()

    def share_step(self, reply=None):
        try:
            if not self.matches():
                raise ValueError("Moteur ou séquence modifié.")
            request = self.share.send(reply)
            self.query(*request)
            self.say(f"Comparaison des recettes et du patch · {request[0]}… Échap pour interrompre.", GOLD)
        except StopIteration as done:
            self.share = None
            self.offer = done.value
            self.render()
            if self.simulation:
                note = ("Lot et six trames concordants. Retenir ce lot ou annuler." if self.offer
                        else "Proposition v7 créée sans ticket. Refaire l’aperçu avant fusion.")
                self.say(self.simulation.describe() + "\n" + note, LIVE)
            elif self.offer:
                self.say("Règles, liens, presets, saisies et patch concordants. Vérifier le rendu. "
                         "Retenir ce lot pour le sélectionner ou annuler.", LIVE)
            else:
                self.say("Proposition JSON créée sans ticket. Refaire l’aperçu pour une fusion locale.", LIVE)
        except (OSError, ValueError) as exc:
            self.failed(f"Échange interrompu · {exc} Relire la séquence.")

    def read(self):
        if self.closed or self.scanning or self.pending or self.confirming or self.projection:
            return
        self.reset()
        if not self.host._online():
            self.failed("Moteur indisponible. Reprendre la lecture après reconnexion.")
            return
        try:
            seq = number(self.sequence.get(), "Séquence", 1)
        except ValueError as e:
            self.say(str(e), ERROR)
            return
        if self.process is not self.desk.proc:
            self.changed = True
        self.process = self.desk.proc
        self.query("COOKPAGE", f"{seq} 0", context=seq)

    def turn(self, delta):
        start, total, size = self.position()
        self.goto(start + delta*size)

    def jump(self):
        _, total, size = self.position()
        try:
            index = number(self.index.get(), "Page", 1, max(1, (total+size-1)//size))
        except ValueError as e:
            self.say(str(e), GOLD)
            return
        self.goto((index - 1)*size)

    def goto(self, start):
        if self.scanning or self.pending or self.confirming or not self.matches():
            return
        old, total, size = self.position()
        if not 0 <= start < total or start % size or start == old:
            return
        if self.detail:
            self.query("COOKCHECK", "", start, self.subject)
        elif not self.plan:
            self.query("COOKPAGE", f"{self.page.seq} {start}", start, self.page.seq)

    def inspect(self):
        if self.scanning or self.pending or self.confirming or self.detail or self.projection or not self.matches():
            return
        row = self.selected()
        if row and row.lines and (not self.plan or self.plan.ticket):
            self.query("COOKCHECK", "", context=row)

    def back(self):
        if self.pending or not self.detail or self.closed:
            return
        focus = self.subject.number
        self.detail = self.subject = None
        self.render(focus)
        self.say("Proposition non retenue. Vérifier le rendu." if self.offer else
                 "Bilan du lot vérifié." if self.plan else "Choisir les calculs à actualiser.")

    def preview(self):
        if not self.can_pick() or not 1 <= len(self.picked) <= SIZE:
            return
        rows = self.chosen
        if any(not r.eligible for r in rows):
            self.failed("Le lot contient une cue inéligible. Reprendre la revue.")
            return
        ids = " ".join(str(r.number) for r in rows)
        self.close_dependencies()
        self.query("COOKPLAN", f"{self.page.revision} {self.page.seq} {ids}", context=rows)

    def reviewed(self):
        plan = self.plan
        return bool(plan and plan.ticket and not self.detail and not self.pending and self.matches()
                    and plan.seq == self.page.seq and plan.revision == self.page.revision
                    and plan.rows == self.chosen and all(r.eligible for r in plan.rows))

    def prepare(self):
        if not self.attached() or self.confirming or self.projection or not self.reviewed():
            return
        self.confirming = self.plan
        self.confirm_until = time.monotonic() + CONFIRM
        self.controls()
        self.cancel_button.focus_set()
        self.say(f"Fusionner le lot de S{self.plan.seq} à la révision {self.plan.revision} ?   ·   "
                 f"Cues retenues {len(self.plan.rows)}\n"
                 "Contrôler les numéros du lot. Confirmer dans les 20 s ou annuler avec Échap.", GOLD)

    def check_press(self, _event):
        if not self.attached():
            return "break"

    def press(self, _event):
        if not self.attached() or self.confirming is None:
            # None est réservé à une activation sans appui préalable.
            self.pressed = INVALID_PRESS
            return "break"
        self.pressed = self.confirming

    def commit(self):
        pressed, self.pressed = self.pressed, None
        if not self.attached() or not self.confirming or self.writing:
            return
        if (self.confirming is not self.plan or pressed is not None and pressed is not self.plan
                or time.monotonic() >= self.confirm_until or not self.reviewed()):
            self.cancel()
            self.say("Confirmation périmée. Reprendre l’aperçu du lot.", ERROR)
            return
        p = self.plan
        self.confirming = None
        self.query("COOKMERGE", f"{p.revision} {p.ticket} {p.seq} {p.numbers}", context=p)

    def checked_page(self, msg, q):
        page = parse_page(msg, q.tag, q.context, q.start)
        if self.page and (page.revision != self.page.revision or page.total != self.page.total):
            raise ValueError("Séquence modifiée entre deux pages. Relire la séquence.")
        if self.host.page and (self.host.process is not self.process or self.host.page.revision != page.revision):
            self.changed = True
        if page.rows:
            lo, hi = page.rows[0].number, page.rows[-1].number
            # Conserver les mots validés sans le numéro de requête. Même les lignes
            # non cochées d’une page déjà consultée doivent rester identiques.
            codes = msg.split(" ", 7)[7]
            for start, (first, last, previous) in self.fences.items():
                if start == page.start and codes != previous:
                    raise ValueError("Bilan modifié à la relecture d’une page.")
                # Even unseen intervening pages need space for every cue.
                gap = abs(page.start - start) - SIZE
                if (start < page.start and cue_number.ordinal(lo) - cue_number.ordinal(last) <= gap
                        or start > page.start and cue_number.ordinal(first) - cue_number.ordinal(hi) <= gap):
                    raise ValueError("Ordre des cues incohérent entre pages.")
            for row in page.rows:
                if (self.known.get(row.identity, row.number) != row.number
                        or self.picked.get(row.number, row) != row):
                    raise ValueError("Identité de cue modifiée entre pages.")
                self.known[row.identity] = row.number
            self.fences[page.start] = (lo, hi, codes)
        return page

    def page_reply(self, msg, q):
        page = self.page = self.checked_page(msg, q)
        self.render()
        self.say("Cocher une ligne dans la première colonne ou avec Espace. "
                 "Seules les cues à recalculer sont admissibles." if page.rows else
                 "Aucune cue dans cette séquence. Vérifier son numéro.")

    def plan_reply(self, msg, q):
        plan = parse_plan(msg, q.tag, self.page, q.context)
        if q.context != self.chosen:
            raise ValueError("Sélection modifiée pendant l’aperçu.")
        self.plan = plan
        self.render()
        if not plan.ticket:
            self.changed = True
            self.say("Lot bloqué. Certaines cues ne sont plus à recalculer. Relire la séquence.", ERROR)
        else:
            self.say("Examiner les effets. « Fondu… » simule le lot et propose un export v7. "
                     "« Exporter… » garde la proposition sans simulation.", LIVE)

    def merge_reply(self, msg, q):
        plan = q.context
        expected = (f"OK COOKMERGE #{q.tag} revision={plan.revision+1} seq={plan.seq} "
                    f"changed={len(plan.rows)}")
        if msg != expected:
            raise ValueError("Accusé inattendu. Fusion possible. Vérifier les cues avant toute nouvelle tentative.")
        self.changed = True
        self.reset()
        self.say(f"S{plan.seq}   ·   Cues actualisées {len(plan.rows)}   ·   r{plan.revision+1}. "
                 "Une seule annulation pour le lot. Relire la séquence.", LIVE)

    def detail_reply(self, msg, q):
        self.detail = parse_detail(msg, q.tag, self.page, q.context, q.start, self.detail)
        self.subject = q.context
        self.render()
        self.say("P7:-3 désigne le preset 7 décalé de −3. Une saisie peut masquer un ancien lien retiré. "
                 "Les saisies manuelles sont toutes conservées.")

    def receive(self, msg):
        parts = msg.split(maxsplit=3)
        if self.closed or len(parts) < 2 or parts[0] not in ("OK", "ERR"):
            return False
        state, verb = parts[:2]
        private = verb in ("COOKPAGE", "COOKPLAN", "COOKPROOF")
        q = self.pending or (self.dependencies and self.dependencies.request)
        if not self.attached():
            return private or bool(q and verb in ("RECIPES", "COOKCHECK", "SCENEGET")
                                   and parts[1:3] == [q.verb, f"#{q.tag}"])
        if self.dependencies and self.dependencies.receive(msg, parts):
            return True
        q = self.pending
        if msg.startswith("ERR commande appliquée "):
            self.failed("Commande appliquée, sauvegarde automatique suspendue. "
                        "Vérifier les cues et sauvegarder le spectacle.")
            return False
        if q and q.verb == verb and parts[2:3] == [f"#{q.tag}"]:
            if time.monotonic() >= q.deadline:
                self.expire()
                return private or verb in ("COOKCHECK", "RECIPES", "SCENEGET")
            self.pending = None
            try:
                if self.projection and verb == "COOKPROOF" and (
                        state == "OK" or parts[3:] in (["univers absent du patch"], ["cue de départ indisponible"])):
                    self.projection.receive(msg, q)
                    self.controls()
                    self.say("Simulation locale uniquement. Fermer le fondu pour revenir à la revue du lot.")
                    return True
                if state != "OK":
                    raise ValueError((parts[3] if len(parts) == 4 else "Demande refusée.")[:150])
                if self.share:
                    self.share_step((msg, q))
                elif verb == "COOKPAGE":
                    self.page_reply(msg, q)
                elif verb == "COOKPLAN":
                    self.plan_reply(msg, q)
                elif verb == "COOKMERGE":
                    self.merge_reply(msg, q)
                else:
                    self.detail_reply(msg, q)
            except ValueError as exc:
                self.failed(f"{exc} Relire la séquence.")
            return private or verb in ("COOKCHECK", "RECIPES", "SCENEGET")
        if private:
            if (verb != "COOKPROOF" and self.plan and not self.writing and len(parts) > 2 and re.fullmatch("#[0-9]{1,20}", parts[2])
                    and int(parts[2][1:]) > self.last_tag):
                self.cancel()
            return True
        if state == "OK" and edited(msg.split()):
            self.changed = True
            if not self.writing and (self.page or self.pending):
                self.failed("Spectacle modifié. Relire la séquence avant une nouvelle sélection.")
        elif state == "OK" and verb.startswith("page="):
            rev = re.search(r"\brevision=([0-9]{1,20})\b", msg)
            if rev and self.host.page and int(rev[1]) != self.host.page.revision:
                self.changed = True
            if rev and self.page and not self.writing and int(rev[1]) != self.page.revision:
                self.failed("Révision du spectacle modifiée. Relire la séquence.")
        elif msg in ("OK RELEASE", "OK STOP ALL") and not self.writing:
            self.cancel()
        return False

    def expire(self):
        self.failed("Réponse manquante. Vérifier la fusion avant toute nouvelle tentative." if self.writing
                    else "Lecture interrompue ou périmée. Relire la séquence.")

    def tick(self):
        if self.closed:
            return
        if self.attached():
            if self.scanning and self.dependencies.expired():
                self.expire()
            elif self.pending and time.monotonic() >= self.pending.deadline:
                self.expire()
            elif self.confirming and time.monotonic() >= self.confirm_until:
                self.cancel()
                self.say("Confirmation expirée. Reprendre l’aperçu du lot.", GOLD)
        self.timer = self.win.after(150, self.tick)

    def close(self):
        if self.closed:
            return
        h = self.host
        if self.writing and not h.closed and not self.desk.closing:
            self.say("Fusion déjà envoyée. Attendre l’accusé avant de fermer.", GOLD)
            return
        self.closed = True
        self.close_projection()
        self.share = None
        self.offer = ()
        self.close_dependencies()
        for job in self.timer, self.focus_job:
            if job:
                self.win.after_cancel(job)
        h.batch = None
        self.win.destroy()
        if not h.closed:
            if h.target and (self.changed or h.process is not h.desk.proc or not h._online()):
                h._failed("Revue terminée. Actualiser la cue pour vérifier ses lignes.")
            else:
                h.say("Revue terminée. Prévisualiser avant de recalculer la cue.")
                h._enable()
                if h.target:
                    h._connection()


class TransitionDialog:
    """One reversible local simulation, never a launch or a confirmation."""

    def __init__(self, batch):
        self.batch, self.plan = batch, batch.plan
        self.measurement = self.choice = None
        win = self.win = tk.Toplevel(batch.win, bg=BG, padx=12, pady=8)
        win.title("GrandFA   /   Simulation du fondu")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        win.minsize(776, 440)
        win.geometry("850x518")
        top = _row(win)
        count = len(self.plan.rows)
        label(top, f"SIMULATION   /   S{self.plan.seq}   ·   Lot de {count} cue{'s' if count > 1 else ''}",
              LIVE, 15).pack(side="left")
        self.close_button = _button(top, "Fermer", self.close)
        self.close_button.pack_configure(side="right")
        self.export_button = _button(top, "Exporter v7…", self.export)
        self.export_button.pack_configure(side="right")
        self.entries = []
        row = _row(win)

        def field(title, initial, width, values=()):
            label(row, title, DIM, 13).pack(side="left", padx=(4, 3))
            value = tk.StringVar(win, initial)
            widget = _field(row, value, width, values, edit=False)
            self.entries.append(widget)
            if not values:
                for key in ("<Return>", "<KP_Enter>"):
                    widget.bind(key, self.measure)
            watch_write(win, value, self.invalidate)
            return value

        chosen = batch.selected() or self.plan.rows[0]
        self.target = field("Cible", str(chosen.number), 10, tuple(str(r.number) for r in self.plan.rows))
        self.universe = field("Univers", "1", 6)
        self.source = field("Départ", "", 10)
        self.hold = field("Durée avant GO (ms)", "0", 9)
        row = _row(win)
        self.step = field("Intervalle (ms)", "500", 9)
        self.read_button = _button(row, "Simuler le lot", self.measure)
        label(row, "Départ vide et durée 0 pour un GO isolé.", INK, 13).pack(side="left", padx=6)
        self.status = label(win, color=GOLD, width=1, wraplength=724, anchor="w", justify="left", height=2)
        self.status.pack(fill="x", pady=(3, 5))
        label(win, "Octets DMX simulés avant → après fusion. Écarts en premier.\n"
              "Aucun ordre envoyé en scène. Programmeur écarté, sans FOLLOW automatique.",
              DIM, 13, justify="left", anchor="w").pack(side="bottom", fill="x", pady=(6, 0))
        area = tk.Frame(win, bg=PANEL)
        area.pack(fill="both", expand=True)
        self.table = table = ttk.Treeview(area, style="RecipeBatch.Treeview", show="headings",
                                         columns=("address", "t0", "t1", "t2"), height=4)
        table.heading("address", text="Adresse")
        for key in table["columns"]:
            table.column(key, width=115 if key == "address" else 180, minwidth=85, anchor="center")
        scroll = ttk.Scrollbar(area, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        table.tag_configure("changed", foreground=BG, background=GOLD)
        self.invalidate()

    def valid(self):
        b = self.batch
        return b.projection is self and b.plan is self.plan and not b.confirming and b.reviewed()

    def sync(self):
        ready = self.valid()
        for item in (*self.entries, self.read_button):
            enable(item, ready)
        enable(self.export_button, ready and self.measurement)

    def invalidate(self, *_):
        self.measurement = self.choice = None
        self.table.delete(*self.table.get_children())
        for index in range(3):
            self.table.heading(f"t{index}", text="—")
        self.status.configure(text="Comparer les 512 adresses d’un univers à trois instants.\n"
                              "Le départ facultatif utilise une autre cue de la même séquence.", fg=INK)
        self.sync()

    def measure(self, _event=None):
        if self.valid():
            self.invalidate()
            limit = recipe_share.MAX_MS
            try:
                choice = recipe_share.Transition(
                    self.target.get(), number(self.universe.get(), "Univers", 1, 32768),
                    str(cue_number.parse_input(self.source.get())) if self.source.get() else None,
                    number(self.hold.get(), "Durée", 0, limit), number(self.step.get(), "Intervalle", 1, limit))
                self.choice = choice
                self.status.configure(text=choice.describe() + "\nLecture des copies du spectacle…", fg=GOLD)
                self.batch.query(*choice.request(self.plan))
            except ValueError as exc:
                self.status.configure(text=str(exc), fg=ERROR)
        return "break"

    def receive(self, message, request):
        if not self.valid() or self.choice is not request.context:
            raise ValueError("Les réglages de simulation ont changé.")
        if message.startswith("ERR "):
            self.invalidate()
            self.status.configure(text=message.split(" ", 3)[3] + " · Corriger la simulation.", fg=ERROR)
            return
        result = self.choice.read(self.plan, message, request)
        changes = [0, 0, 0]
        for index in range(3):
            self.table.heading(f"t{index}", text=f"+{index * self.choice.step} ms")
        # Insert in address order within both groups, preserving all 512 bytes.
        rows = []
        for slot in range(512):
            pairs = [(a[slot], b[slot]) for a, b in zip(result.before, result.after, strict=True)]
            changed = any(a != b for a, b in pairs)
            for i, (a, b) in enumerate(pairs):
                changes[i] += int(a != b)
            rows.append((not changed, slot + 1, [f"{a} → {b}" for a, b in pairs]))
        for same, address, values in sorted(rows):
            self.table.insert("", "end", iid=str(address), values=(address, *values),
                              tags=() if same else ("changed",))
        self.table.yview_moveto(0)
        self.measurement = result
        self.status.configure(text=self.choice.describe() + "\nAdresses différentes sur 512   ·   "
                              + "  /  ".join(map(str, changes)), fg=LIVE)
        self.sync()

    def export(self):
        result = self.measurement
        if not result or not self.valid():
            return
        path = filedialog.asksaveasfilename(parent=self.win, title="Exporter le lot et les empreintes simulées",
                                           defaultextension=".json", filetypes=[("Proposition JSON", "*.json")])
        if path and self.valid() and self.measurement is result:
            self.destroy()
            self.batch.begin_share(path, measurement=result)

    def destroy(self):
        self.batch.projection = None
        self.measurement = self.choice = None
        self.win.destroy()

    def close(self, _event=None):
        batch = self.batch
        if batch.projection is self:
            self.destroy()
            if batch.pending:
                batch.cancel()
            else:
                batch.controls()
                batch.say("Simulation fermée. Aucun départ ni fusion envoyé.")
        return "break"
