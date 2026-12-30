"""Lecture bornée des règles plusieurs pages à la fois. Aucun ticket ni édition."""
from collections import defaultdict, deque
from dataclasses import dataclass
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import surface_cue_number as cue_number
    from .gridview import BG, DIM, ERROR, GOLD, INK, LIVE, PANEL, _button, _field, _row, number, watch_write
    from .recipe_batch import SIZE, STATES, TAGS, WAIT, Request, enable, label
    from .recipes import KINDS, PAGE, REQUESTS, Row, recipes
else:
    import surface_cue_number as cue_number
    from gridview import BG, DIM, ERROR, GOLD, INK, LIVE, PANEL, _button, _field, _row, number, watch_write
    from recipe_batch import SIZE, STATES, TAGS, WAIT, Request, enable, label
    from recipes import KINDS, PAGE, REQUESTS, Row, recipes


MAX_PAGES, MAX_LINES, BUDGET = 8, 8192, 45
FILTERS = ("Toutes", "À recalculer", "Masquées", "À cocher", "Cochées")
COLUMNS = (("Page", 57), ("Cue", 80), ("Lot", 50), ("État", 94), ("Portée", 69),
           ("Liées", 58), ("Ajouts", 70), ("Modifs", 66), ("Retraits", 72), ("Masqués", 78))


@dataclass(frozen=True, slots=True)
class Link:
    page: int
    cue: cue_number.CueId
    line: int
    rule: Row

    @property
    def nodes(self):
        return f"G{self.rule.group}", f"P{self.rule.preset}"

    @property
    def place(self):
        return f"p{self.page} · C{self.cue} L{self.line}"


class Reach:
    """Shortest witnesses through explicit group-preset rows, never through an unrelated row."""

    def __init__(self, links, seed):
        if seed.startswith("C"):
            seed = f"C{cue_number.parse_input(seed[1:])}"
        elif not re.fullmatch("[GP][1-9][0-9]{0,4}", seed) or int(seed[1:]) > 65535:
            raise ValueError("Point de départ attendu comme C5.2, G8 ou P7.")
        self.seed = seed
        graph = defaultdict(list)
        self.parents = {seed: None}
        self.depth = {seed: 0}
        for link in links:
            a, b = link.nodes
            graph[a].append((b, link))
            graph[b].append((a, link))
            if seed == f"C{link.cue}":
                graph[seed].extend(((a, link), (b, link)))
        todo = deque([seed])
        while todo:
            node = todo.popleft()
            for target, via in graph[node]:
                if target not in self.parents:
                    self.parents[target] = node, via
                    self.depth[target] = self.depth[node] + 1
                    todo.append(target)
        self.hits = defaultdict(list)
        self.direct = set()
        for link in links:
            a, b = link.nodes
            if a in self.parents:
                self.hits[link.cue].append(link)
                if seed in (a, b, f"C{link.cue}"):
                    self.direct.add(link)

    def path(self, link):
        if self.seed == f"C{link.cue}":
            a, b = link.nodes
            return [f"{link.place}    {self.seed} → {a} / {b}"]
        node = min(link.nodes, key=self.depth.get)
        steps = []
        while self.parents[node]:
            origin, witness = self.parents[node]
            steps.append(f"{witness.place}    {origin} → {node}")
            node = origin
        steps.reverse()
        a, b = sorted(link.nodes, key=self.depth.get)
        steps.append(f"{link.place}    {a} → {b}")
        return steps


class Dependencies:
    def __init__(self, batch):
        self.batch = batch
        self.win = w = tk.Toplevel(batch.win, bg=BG, padx=8, pady=6)
        w.title("GrandFA   /   Dépendances des recettes")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", self.close)
        w.geometry("808x552")
        w.minsize(760, 502)
        page = batch.page
        self.seq, self.revision = page.seq, page.revision
        self.count = (page.total + SIZE-1)//SIZE
        first = 1 + page.start//SIZE
        self.first = tk.StringVar(w, str(first))
        self.last = tk.StringVar(w, str(min(first+1, self.count)))
        self.seed = tk.StringVar(w, f"C{(batch.selected() or page.rows[0]).number}")
        self.filter = tk.StringVar(w, FILTERS[0])
        self.busy = self.closed = self.complete = False
        self.request = self.job = self.reach = None
        self.links, self.pages, self.cues = [], {}, {}
        self.picked = ()
        self.build()
        for var in self.first, self.last:
            watch_write(w, var, self.scope_changed)
        watch_write(w, self.seed, self.seed_changed)
        self.sync()
        self.say("Choisir jusqu’à 8 pages puis Lire. Limite de 8 192 lignes de recette.")

    def build(self):
        w = self.win
        top = _row(w)
        label(top, f"S{self.seq} · r{self.revision}", LIVE, 13).pack(side="left", padx=4)
        label(top, "Pages").pack(side="left", padx=4)
        self.low = _field(top, self.first, 5)
        label(top, "à").pack(side="left", padx=2)
        self.high = _field(top, self.last, 5)
        label(top, f"/ {self.count}").pack(side="left", padx=4)
        self.read_button = _button(top, "Lire", self.read)
        self.stop_button = _button(top, "Arrêter", self.stop)
        bar = _row(w)
        label(bar, "Cue C5.2, groupe G8 ou preset P7", INK, 13).pack(side="left", padx=4)
        self.key = _field(bar, self.seed, 10)
        self.key.bind("<Return>", self.search)
        self.search_button = _button(bar, "Rechercher", self.search)
        self.combo = _field(bar, self.filter, 14, FILTERS, edit=False)
        self.combo.bind("<<ComboboxSelected>>", self.display)
        self.info = label(w, "", GOLD, 13, width=1, anchor="w")
        self.info.pack(fill="x", pady=1)
        actions = _row(w)
        actions.pack_configure(side="bottom")
        self.pick = _button(actions, "Cocher / retirer", self.toggle)
        self.show = _button(actions, "Voir la cue", self.jump)
        _button(actions, "Fermer", self.close).pack_configure(side="right")
        self.counts = label(actions, "", LIVE, 13, width=1)
        self.counts.pack(side="left", expand=True, fill="x")
        label(w, "Totaux par cue · Les saisies masquent des liens. Le chemin indique un lien possible.",
              DIM, 12).pack(side="bottom", fill="x")
        lower = tk.Frame(w, bg=BG)
        lower.pack(side="bottom", fill="x", pady=2)
        lists = []
        for i, title in enumerate(("Lignes liées de la cue", "Chemin par page, cue et ligne")):
            box = tk.Frame(lower, bg=BG)
            lower.columnconfigure(i, weight=1, uniform="cols")
            box.grid(row=0, column=i, sticky="nsew", padx=3)
            label(box, title, INK, 13).pack(fill="x")
            items = tk.Listbox(box, height=4, width=1, exportselection=False, bg=PANEL,
                               fg=INK, font=("Helvetica", -13), relief="flat")
            for side, axis, orient in (("bottom", "x", "horizontal"), ("right", "y", "vertical")):
                scroll = ttk.Scrollbar(box, orient=orient, command=getattr(items, axis+"view"))
                items.configure(**{axis+"scrollcommand": scroll.set})
                scroll.pack(side=side, fill=axis)
            items.pack(fill="both", expand=True)
            lists.append(items)
        self.rules, self.chain = lists
        self.rules.bind("<<ListboxSelect>>", self.trace)
        area = tk.Frame(w, bg=PANEL)
        area.pack(fill="both", expand=True)
        self.table = table = ttk.Treeview(area, style="RecipeBatch.Treeview", selectmode="browse",
                                         columns=tuple(range(len(COLUMNS))), show="headings", height=4)
        for i, (name, width) in enumerate(COLUMNS):
            table.heading(i, text=name)
            table.column(i, width=width, minwidth=width, anchor="center")
        h = ttk.Scrollbar(area, orient="horizontal", command=table.xview)
        v = ttk.Scrollbar(area, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=v.set, xscrollcommand=h.set)
        h.pack(side="bottom", fill="x")
        v.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        table.bind("<<TreeviewSelect>>", self.select)

    def say(self, message, color=GOLD):
        self.info.configure(text=message, fg=color)

    def valid(self):
        b = self.batch
        return (not self.closed and b.matches() and b.page.seq == self.seq and b.page.revision == self.revision
                and not b.plan and not b.confirming)

    def sync(self):
        if self.closed:
            return
        free = self.batch.can_pick()
        for widget in self.low, self.high, self.read_button, self.key:
            enable(widget, free)
        enable(self.stop_button, self.busy)
        enable(self.search_button, free and self.complete)
        enable(self.combo, free and self.reach)
        picked = tuple(self.batch.picked)
        if self.picked != picked:
            self.picked = picked
            self.display(choice=True)
        self.buttons()

    def buttons(self):
        cue = self.selected()
        can = self.batch.can_pick() and cue
        enable(self.pick, can and cue.eligible and (len(self.picked) < SIZE or cue.number in self.picked))
        enable(self.show, can)
        self.counts.configure(text=f"Lot {len(self.picked)} / 32 · {len(self.table.get_children())} cues affichées")

    def scope_changed(self, *_):
        if self.busy:
            self.stop()
        self.complete = False
        self.links.clear()
        self.pages.clear()
        self.cues.clear()
        self.seed_changed()
        self.say("Périmètre modifié. Lire les pages choisies.")

    def seed_changed(self, *_):
        self.reach = None
        self.display()
        self.sync()
        if self.complete:
            self.say("Choisir Rechercher. Les lignes déjà lues restent en mémoire.")

    def read(self):
        if not self.valid() or not self.batch.can_pick():
            return
        self.scope_changed()
        try:
            first = number(self.first.get(), "Première page", 1, self.count)
            last = number(self.last.get(), "Dernière page", first, min(first + MAX_PAGES - 1, self.count))
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.busy = True
        self.deadline = time.monotonic() + BUDGET
        self.starts = deque(range((first-1)*SIZE, last*SIZE, SIZE))
        self.anchor = self.starts[0]
        self.presets = {}
        self.remaining = deque()
        self.expected = 0
        self.fence = False
        self.batch.controls()
        self.step()

    def expired(self):
        now = time.monotonic()
        return now >= self.deadline or (self.request and now >= self.request.deadline)

    def step(self):
        self.job = None
        if not self.busy or self.closed:
            return
        if not self.valid() or self.expired():
            self.batch.expire()
            return
        if self.starts or not self.remaining:
            self.fence = not self.starts
            start = self.anchor if self.fence else self.starts.popleft()
            tag = self.batch.last_tag = next(TAGS)
            self.request = Request("COOKPAGE", tag, start, self.seq, time.monotonic()+WAIT)
            line = f"COOKPAGE {tag} {self.seq} {start} CUES3"
            self.say("Vérification de la révision…" if self.fence else f"Lecture de la page {1+start//SIZE}…")
        else:
            cue, start = self.remaining.popleft()
            tag = (next(REQUESTS)-1) % (2**32-1) + 1
            self.request = Request("RECIPES", tag, start, cue, time.monotonic()+WAIT)
            line = f"RECIPES {self.seq}:{cue.number} {start} {tag} CUES3"
            self.say(f"Cue {cue.number} · {len(self.links)} / {self.expected} lignes lues…")
        self.batch.desk.dispatch(line)

    def receive(self, msg, parts):
        q = self.request
        if not q or parts[1:3] != [q.verb, f"#{q.tag}"]:
            return False
        if not self.valid() or self.expired():
            self.batch.expire()
            return True
        self.request = None
        try:
            if parts[0] != "OK":
                raise ValueError("Lecture des dépendances refusée.")
            if q.verb == "COOKPAGE":
                page = self.batch.checked_page(msg, q)
                if self.fence:
                    if len(self.links) != self.expected:
                        raise ValueError("Lecture incomplète des lignes de recette.")
                    self.busy = False
                    self.complete = True
                    self.batch.controls()
                    self.search()
                    return True
                for cue in page.rows:
                    self.pages[cue.number] = page
                    self.cues[cue.number] = cue
                    self.expected += cue.lines
                    if self.expected > MAX_LINES:
                        self.stop()
                        self.say("Plus de 8 192 lignes. Réduire le nombre de pages.", ERROR)
                        return True
                    for start in range(0, cue.lines, PAGE):
                        self.remaining.append((cue, start))
            else:
                self.accept_rules(msg, q)
        except ValueError as exc:
            self.batch.failed(f"{exc} Relire la séquence.")
            return True
        self.job = self.win.after(4, self.step)
        return True

    def accept_rules(self, msg, q):
        cue = q.context
        if len(msg) > 8192 or not msg.isascii() or not msg.startswith(f"OK RECIPES #{q.tag} "):
            raise ValueError("Réponse de recette trop longue ou illisible.")
        page = recipes(msg.split(" ")[3:], f"{self.seq}:{cue.number}", q.start)
        if (not page.exists or page.revision != self.revision or page.total != cue.lines
                or page.stale != cue.eligible or (page.mode == "AUTO") != (cue.state == "AUTO")
                or q.start and min(page.rows) <= self.links[-1].line):
            raise ValueError("État, révision ou ordre des lignes incohérent.")
        for line, rule in page.rows.items():
            kind = rule.attr, rule.kind
            if self.presets.setdefault(rule.preset, kind) != kind:
                raise ValueError("Preset associé à deux attributs ou couches.")
            self.links.append(Link(1+self.pages[cue.number].start//SIZE, cue.number, line, rule))

    def stop(self):
        if not self.busy:
            return
        if self.job:
            self.win.after_cancel(self.job)
        self.request = self.job = None
        self.busy = False
        if not self.closed:
            self.scope_changed()
            self.say("Lecture interrompue. Choix conservés.")
            self.batch.controls()

    def search(self, _=None):
        if not self.complete or not self.valid() or not self.batch.can_pick():
            return
        try:
            self.reach = Reach(self.links, self.seed.get().strip().upper())
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        hits = self.reach.hits
        stale = sum(self.cues[n].eligible for n in hits)
        orphan = sum(c.state == "ORPHAN" for c in self.cues.values())
        self.say(f"Pages lues · {len(hits)}/{len(self.pages)} cues liées · {stale} à recalculer · "
                 f"{orphan} sans ligne exclues", LIVE if hits else GOLD)
        self.display()
        self.sync()

    def display(self, _=None, *, choice=False):
        if self.closed:
            return
        table = self.table
        selected = table.selection()
        table.delete(*table.get_children())
        if self.reach:
            mode = self.filter.get()
            for number_, rules in self.reach.hits.items():
                cue = self.cues[number_]
                chosen = number_ in self.picked
                if not {FILTERS[0]: True, FILTERS[1]: cue.eligible, FILTERS[2]: cue.collisions,
                        FILTERS[3]: cue.eligible and not chosen, FILTERS[4]: chosen}.get(mode):
                    continue
                scope = "Directe" if any(r in self.reach.direct for r in rules) else "Cascade"
                table.insert("", "end", iid=str(number_), values=(
                    rules[0].page, str(number_), "Oui" if chosen else "·" if cue.eligible else "—",
                    STATES[cue.state], scope, len(rules), cue.added, cue.updated, cue.dropped, cue.collisions))
        # A second tap after changing a filtered row must never act on its neighbour.
        retained = selected and table.exists(selected[0])
        if table.get_children() and (retained or not choice):
            item = selected[0] if retained else table.get_children()[0]
            table.selection_set(item)
            table.focus(item)
            table.see(item)
        self.select()

    def selected(self):
        if self.closed:
            return None
        keys = self.table.selection()
        return self.cues.get(cue_number.parse_wire(keys[0])) if self.reach and keys else None

    def select(self, _=None):
        if self.closed:
            return
        self.rules.delete(0, "end")
        cue = self.selected()
        if cue:
            rows = self.reach.hits[cue.number]
            self.rules.insert("end", *(f"L{r.line}   G{r.rule.group}   P{r.rule.preset}   "
                                       f"{r.rule.attr} {KINDS[r.rule.kind]} {r.rule.offset:+d}" for r in rows))
            self.rules.selection_set(0)
        self.trace()
        self.buttons()

    def trace(self, _=None):
        if self.closed:
            return
        self.chain.delete(0, "end")
        cue = self.selected()
        selection = self.rules.curselection()
        if cue and selection:
            item = self.reach.hits[cue.number][selection[0]]
            self.chain.insert("end", *self.reach.path(item))

    def toggle(self):
        if self.valid():
            self.batch.toggle_choice(self.selected())

    def jump(self):
        cue = self.selected()
        if self.valid() and self.batch.can_pick() and cue:
            b = self.batch
            b.page = self.pages[cue.number]
            b.render(cue.number)
            b.say("Page de la revue. Détail des liens pour examiner les masquages de la cue.")
            b.win.lift()

    def close(self, _=None):
        if not self.closed:
            self.closed = True
            self.stop()
            self.batch.dependencies = None
            self.win.destroy()
            self.batch.controls()
        return "break"
