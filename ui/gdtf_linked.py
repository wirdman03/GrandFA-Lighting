"""Édition complète d’un ensemble de canaux GDTF en cascade ou à maître partagé."""
from dataclasses import dataclass
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from .gdtf_program import Choice, LIMIT, check_linked_target, ids_text, linked_context, same_range
    from .gridview import BG, PANEL, INK, DIM, ERROR, GOLD, LIVE, number, watch_write
    from .midi_ports import enable
    from .patchbay import table
    from .tempo import row, label, button
else:
    from gdtf_program import Choice, LIMIT, check_linked_target, ids_text, linked_context, same_range
    from gridview import BG, PANEL, INK, DIM, ERROR, GOLD, LIVE, number, watch_write
    from midi_ports import enable
    from patchbay import table
    from tempo import row, label, button


MAX_WRITES = 8192


def family(fixture, attr):
    """All affected channels, parents first. Matrix roles come from the verified catalogue."""
    if (fixture.cell is not None or fixture.dmx_break is not None) and not fixture.pair_block:
        return ()
    selected = fixture.channel(attr)
    nodes = {c.report.node: c for c in fixture.channels}
    if len(nodes) != len(fixture.channels):
        return ()
    children = {}
    for part in fixture.channels:
        cond = part.report.condition
        if cond:
            parent = nodes.get(cond.channel)
            if parent is None or parent.bits != cond.bits:
                return ()
            children.setdefault(cond.channel, []).append(part)
    root = selected
    for _ in range(len(nodes)):
        if not root.report.condition:
            break
        root = nodes[root.report.condition.channel]
    else:
        return ()
    found = [root]
    for ch in found:
        found.extend(children.get(ch.report.node, ()))
        if len(found) > len(nodes):
            return ()
    return tuple(found) if len(found) >= 3 else ()


@dataclass(frozen=True)
class Proposal:
    channel: object
    master: str
    code: int
    level: int
    function: str
    label: str


def resolve(group, values):
    """Read the proposed DMX codes, never the monitor. Do not infer missing codes."""
    if (not group or len(group) != len(values)
            or set(values) != {c.target for c in group}):
        raise ValueError("Une saisie DMX par canal lié est requise.")
    nodes = {}
    rows = []
    for ch in group:
        cond = ch.report.condition
        master = nodes.get(cond.channel) if cond else None
        code = values[ch.target]
        part = ch.locate(code, master.code if master else None)
        label = (f"{part.slot} · {part.slot_name}" if part.slot_name else part.label)
        proposal = Proposal(ch, master.channel.target if master else "", code, ch.level(code),
                            part.function, label)
        rows.append(proposal)
        nodes[ch.report.node] = proposal
    return tuple(rows)


def linked_choice(catalog, scene, grid, ident, attr, values):
    ids = tuple(grid.points)
    if ident not in grid.points:
        raise ValueError("Sélectionner l’ID consulté dans le programmeur.")
    revision = grid.revision
    source = catalog.lookup(scene, ident, revision=revision)
    group = family(source, attr)
    if not group:
        raise ValueError("Choisir une cascade ou une branche d’au moins trois canaux sur le même ID.")
    if len(ids) > min(LIMIT, MAX_WRITES // len(group)):
        raise ValueError(f"Choisir au plus {MAX_WRITES // len(group)} ID pour ces {len(group)} canaux.")
    rows = resolve(group, values)
    verified = set()
    for i in ids:
        try:
            fixture = catalog.lookup(scene, i, revision=revision)
            check_linked_target(source, fixture, verified)
            if source.repeated_head or source.pixel_kind:
                # All local channels, including every edge and sibling,
                # have just been compared with the source after rebasing.
                continue
            # Recheck each distinct set of physical tables just once.
            key = tuple(id(c.report) for c in fixture.channels)
            if key not in verified:
                other = family(fixture, attr)
                if len(other) != len(group) or not all(same_range(c, d) for c, d in zip(group, other)):
                    raise ValueError("les plages ou les maîtres diffèrent.")
                verified.add(key)
        except ValueError as exc:
            raise ValueError(f"ID {i} · {exc}") from None
    body = "SETLINKED " + " ".join(f"{r.channel.target} {r.level}" for r in rows)
    context = linked_context(source, grid.blind)
    count = len(group) * len(ids)
    question = (f"{context} · {ids_text(ids)} · {len(group)} canaux par ID. "
                f"Remplacer {count} valeurs absolues avant corrections et mélange ?")
    return Choice("LINKED", ident, revision, question, body, "PROGEDIT",
                  (source.fingerprint, ids, attr, grid.blind))


class LinkedEditor:
    """Prepared manual DMX codes and frozen actual codes never share storage."""

    COLUMNS = (("attr", "Attribut", 98), ("parent", "Maître", 100), ("addr", "Adresses", 90),
               ("actual", "Capture", 74), ("code", "DMX saisi", 85), ("level", "Niveau", 72),
               ("function", "Fonction proposée", 166), ("label", "Plage ou position", 166))

    def __init__(self, owner):
        self.owner = owner
        self.fixture = owner.fixture
        self.attr = owner.channel.target
        self.session = s = owner.session
        self.grid, self.process = s.grid, s.process
        self.scene, self.store, self.catalog = s.scene, s.store, s.store.catalog
        self.group = family(self.fixture, self.attr)
        self.by_target = {ch.target: ch for ch in self.group}
        self.by_node = {ch.report.node: ch.target for ch in self.group}
        self.selection = tuple(s.grid.points)
        self.closed = self.reading = False
        self.focus = self.review = self.contact = None
        self.values = {ch.target: "" for ch in self.group}
        self.parts = {}
        self.observed = {}
        self.win = w = tk.Toplevel(owner.win, bg=BG, padx=10, pady=9)
        title = "GrandFA   /   Canaux liés"
        if self.fixture.repeated_head or self.fixture.pixel_kind:
            block = self.fixture.cell or self.fixture.dmx_break
            role = "Pixel" if self.fixture.pixel_kind else "Tête"
            title += f"   /   {role} {block.name}"
        w.title(title)
        w.minsize(890, 470)
        w.geometry("966x535")
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Escape>", self.escape)
        for seq in ("<Deactivate>", "<Unmap>"):
            w.bind(seq, self.blur, add="+")
        header = row(w)
        context = "AVEUGLE" if self.grid.blind else "DIRECT"
        label(header, context, GOLD if self.grid.blind else LIVE, 17)
        label(header, f"ID {self.fixture.ident} · U{self.fixture.universe} · {len(self.group)} canaux"
              f" · révision {self.grid.revision}", INK, 15, width=1)
        button(header, "Fermer", w.destroy, "right")
        label(row(w), f"Sélection   {ids_text(self.selection)} · {self.fixture.mode}", DIM, width=1)
        scan = row(w)
        self.capture = button(scan, "Relire la trame", self.sample)
        self.witness = label(scan, width=1, size=13)
        actions = row(w, "bottom")
        self.ok = button(actions, "Confirmer", self.confirm, "right")
        self.back = button(actions, "Annuler", self.cancel, "right")
        self.preview = button(actions, "Préparer l’ensemble…", self.prepare, "right")
        self.progress = label(actions, color=GOLD, width=1)
        self.ok.bind("<ButtonPress-1>", self.press)
        self.ok.bind("<ButtonRelease-1>", self.release)
        for seq in ("<Key-space>", "<Return>", "<<Invoke>>"):
            self.ok.bind(seq, self.activate)
        self.message = label(row(w, "bottom"), width=1, height=2, wraplength=845)
        entry = row(w, "bottom")
        self.hint = label(entry, color=INK, width=1)
        self.code = tk.StringVar(w)
        self.edit = ttk.Entry(entry, textvariable=self.code, width=7, font=("Helvetica", -16))
        self.edit.pack(side="left", padx=5, ipady=4)
        self.edit.bind("<Return>", self.advance)
        self.next = button(entry, "Suivant", self.advance)
        self.clear = button(entry, "Effacer les saisies", self.reset, "right")
        self.description = label(row(w, "bottom"), width=1, height=2, wraplength=845, size=13)
        panel = tk.Frame(w, bg=PANEL)
        panel.pack(fill="both", expand=True, pady=3)
        self.tree = table(panel, self.COLUMNS, height=3, style="Gdtf.Treeview", selectmode="browse")
        for ch in self.group:
            self.tree.insert("", "end", iid=ch.target)
        watch_write(w, self.code, self.changed)
        self.tree.bind("<<TreeviewSelect>>", self.selected)
        self.tree.selection_set(self.attr)
        self.selected()
        self.sample()

    def valid(self):
        owner, s = self.owner, self.session
        return (not self.closed and not owner.closed and not owner.importing and not owner.review
                and s.ready and s.connected() and s is owner.session and s.process is self.process
                and s.grid is self.grid and tuple(s.grid.points) == self.selection
                and s.scene is self.scene and s.store is self.store and s.store.catalog is self.catalog
                and owner.entries is self.catalog.index
                and owner.fixture is self.fixture and owner.attr.get() == self.attr
                and owner.channel is self.by_target[self.attr]
                and owner.ids.selection() == (str(self.fixture.ident),))

    def sample(self):
        if self.review or self.closed:
            return
        self.observed = {}
        frame = self.owner.tap.read() if self.owner.tap and self.valid() else None
        if frame and 0 <= time.monotonic() - frame[0] <= 0.6:
            data = frame[2][0]
            readings = resolve(self.group, {ch.target: ch.read(data) for ch in self.group})
            self.observed = {p.channel.target: p for p in readings}
            local = self.fixture.repeated_head or self.fixture.pixel_kind
            target = f" · ID {self.fixture.ident} seul" if local else ""
            self.witness.configure(text=f"Capture locale figée{target} · trame {frame[1]} · saisies séparées", fg=LIVE)
        else:
            self.witness.configure(text="Aucune trame récente · saisie manuelle disponible", fg=DIM)
        self.draw()

    def selected(self, *_):
        if self.closed or not self.tree.selection():
            return
        self.focus, = self.tree.selection()
        ch = self.by_target[self.focus]
        self.hint.configure(text=f"{self.focus} · code DMX de 0 à {(1 << ch.bits) - 1}")
        self.reading = True
        self.code.set(self.values[self.focus])
        self.reading = False
        self.edit.selection_range(0, "end")
        self.detail()

    def advance(self, *_):
        if not self.closed and not self.review and self.focus:
            keys = tuple(self.by_target)
            key = keys[(keys.index(self.focus) + 1) % len(keys)]
            self.tree.selection_set(key)
            self.tree.see(key)
            self.selected()
            self.edit.focus_set()
        return "break"

    def reset(self):
        if self.closed or self.review:
            return
        self.values = dict.fromkeys(self.values, "")
        self.selected()
        self.draw()

    def changed(self, *_):
        if self.reading or self.closed or not self.focus:
            return
        if self.review:
            self.cancel()
        self.values[self.focus] = self.code.get()
        self.draw()

    def read(self, ch):
        return number(self.values[ch.target].strip(), f"DMX {ch.target}", 0, (1 << ch.bits) - 1)

    def detail(self):
        if not self.focus:
            return
        ch = self.by_target[self.focus]
        sample = self.observed.get(ch.target)
        text = f"{ch.target} · {ch.bits} bits"
        if sample:
            text += f" · Capture {sample.code} · {sample.function} · {sample.label or '—'}"
        part = self.parts.get(ch.target)
        if part:
            text += f"\nProposé · {part.function} · {part.slot_name or part.label or '—'}"
            if part.condition:
                text += f" · {part.condition.caption}"
        self.description.configure(text=text)

    def draw(self):
        values = {}
        self.parts = {}
        error = ""
        for ch in self.group:
            target = ch.target
            cond = ch.report.condition
            parent = self.by_node[cond.channel] if cond else ""
            try:
                code = self.read(ch)
            except ValueError as exc:
                if self.values[target] and not error:
                    error = str(exc)
                code = None
            label_text = function = "—"
            if code is not None:
                values[target] = code
                if not parent or parent in values:
                    part = ch.locate(code, values.get(parent))
                    self.parts[target] = part
                    function = part.function
                    label_text = part.slot_name or part.label or "—"
                else:
                    function = f"{parent} requis"
            previous = self.observed.get(target)
            self.tree.item(target, values=(target, parent or "—", " + ".join(map(str, ch.addresses)),
                           previous.code if previous else "—", code if code is not None else "—",
                           ch.level(code) if code is not None else "—", function, label_text))
        self.detail()
        self.progress.configure(text=f"{len(values)} / {len(self.group)} codes DMX")
        self.message.configure(text=error or "Saisir chaque code. La capture reste en lecture seule. "
                               "La sélection entière recevra les niveaux proposés.", fg=ERROR if error else DIM)
        self.controls(len(values) == len(self.group))

    def controls(self, complete):
        writing = self.review is None
        for item in (self.next, self.clear, self.capture):
            enable(item, writing)
        self.edit.configure(state="normal" if writing else "disabled")
        enable(self.preview, writing and complete)
        enable(self.back, not writing)
        enable(self.ok, not writing)

    def choice(self):
        if (not self.valid() or not self.focus or self.code.get() != self.values[self.focus]
                or self.tree.selection() != (self.focus,)):
            raise ValueError("Le contexte a changé. Relire le patch et les canaux liés.")
        values = {ch.target: self.read(ch) for ch in self.group}
        return linked_choice(self.session.store.catalog, self.session.scene, self.grid,
                             self.fixture.ident, self.attr, values)

    def prepare(self):
        if self.review or self.closed:
            return
        try:
            proposal = self.choice()
            if self.fixture.pair_block:
                # Do not offer a new review of a stale block. Session.apply
                # checks the file again after the operator has confirmed.
                self.store.check()
        except (ValueError, OSError, RuntimeError) as exc:
            self.message.configure(text=str(exc), fg=ERROR)
            return
        self.review = (proposal, time.monotonic() + 15)
        self.controls(True)
        self.message.configure(text=proposal.question, fg=GOLD)

    def cancel(self):
        self.contact = None
        if self.review and not self.closed:
            self.review = None
            self.draw()
            self.message.configure(text="Proposition annulée. Les codes saisis sont conservés.", fg=GOLD)

    def tick(self):
        if self.closed:
            return
        if not self.valid():
            self.win.destroy()
        elif self.review:
            remaining = self.review[1] - time.monotonic()
            if remaining <= 0:
                self.cancel()
                self.message.configure(text="Confirmation expirée. Préparer à nouveau.", fg=GOLD)
            else:
                self.progress.configure(text=f"Confirmation · {int(remaining) + 1} s")

    def press(self, event):
        self.contact = self.review if event.widget.instate(["!disabled"]) else None

    def release(self, event):
        contact, self.contact = self.contact, None
        if contact is None or contact is not self.review:
            event.widget.state(["!pressed"])
            return "break"

    def activate(self, event):
        self.contact = None
        event.widget.invoke()
        return "break"

    def confirm(self):
        if self.closed or not self.review:
            return
        proposal, deadline = self.review
        self.review = self.contact = None
        try:
            if self.choice() != proposal or time.monotonic() >= deadline:
                raise ValueError("Confirmation périmée. Relire les valeurs.")
            self.session.apply(proposal, deadline=deadline)
        except (ValueError, OSError, RuntimeError) as exc:
            if not self.closed:
                self.draw()
                self.message.configure(text=str(exc), fg=ERROR)

    def blur(self, event):
        if event.widget is self.win:
            self.cancel()

    def escape(self, *_):
        if self.review:
            self.cancel()
        else:
            self.win.destroy()
        return "break"

    def destroyed(self, event):
        if event.widget is self.win:
            self.closed = True
            self.review = self.contact = None
            if self.owner.linked is self:
                self.owner.linked = None
