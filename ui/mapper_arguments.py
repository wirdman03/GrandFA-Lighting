"""Saisie locale d’une liste d’arguments OSC, sans contrôle du transport."""
import time
import tkinter as tk

if __package__:
    from . import query_catalog as catalog
    from .mapper_bindings import LIFETIME, compatible, command
    from .gridview import BG, INK, DIM, LIVE, GOLD, _row, _field, _button, _label, watch_write
else:
    import query_catalog as catalog
    from mapper_bindings import LIFETIME, compatible, command
    from gridview import BG, INK, DIM, LIVE, GOLD, _row, _field, _button, _label, watch_write


KINDS = catalog.FLOAT_METHODS


def label(arg):
    parts = []
    if arg.minimum is not None or arg.maximum is not None:
        low = "−∞" if arg.minimum is None else str(arg.minimum)
        high = "+∞" if arg.maximum is None else str(arg.maximum)
        parts.append(f"[{low} … {high}]")
    if arg.unit:
        parts.append(arg.unit)
    if arg.extended_type:
        parts.append(arg.extended_type)
    if arg.values is not None:
        parts.append(f"{len(arg.values)} choix")
    return "  ·  ".join(parts) or "Réel OSC 32 bits"


class Arguments:
    """The popup edits a draft. Only the parent can decide to send or store it."""
    def __init__(self, owner, entry):
        self.owner = owner
        self.entry = entry
        self.source = owner.catalog
        self.session = owner.session
        self.process = owner.desk.proc
        self.panel = owner.cues
        self.snapshot = self.panel.snapshot if self.panel else None
        self.selection = self._selection()
        self.serial = owner.serial
        self.original = owner.value.get()
        self.read_at = owner.read_at
        # Le détail disparaît avec le volet qui lui a donné sa destination.
        parent = self.panel.win if self.panel else owner.win
        self.win = win = tk.Toplevel(parent, bg=BG, padx=14, pady=12)
        win.title("GrandFA   /   Arguments OSC")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        win.bind("<Destroy>", self.destroyed, add="+")
        _label(win, f"{entry.kind}   ·   {entry.path}", size=14, anchor="w",
               justify="left", wraplength=585, height=2).pack(fill="x")
        _label(win, "Une valeur par ligne. Les valeurs lues restent des repères.",
               color=DIM, size=12).pack(anchor="w")
        proposal = self.original.split(",")
        if len(proposal) > len(entry.arguments):
            proposal = []
        self.fields = []
        for i, arg in enumerate(entry.arguments):
            row = _row(win, 6)
            _label(row, f"{i+1:02}", color=GOLD).pack(side="left", padx=(0, 10))
            text = tk.StringVar(win, proposal[i].strip() if i < len(proposal) else "")
            self.fields.append(text)
            values = tuple(str(v) for v in arg.values or ())
            _field(row, text, width=15, values=values, edit=not values)
            current = "" if entry.current is None else f"Lu   {entry.current[i]:.9g}   ·   "
            _label(row, current + label(arg), color=DIM, size=12, width=39, height=2,
                   anchor="w", justify="left", wraplength=335).pack(side="left", padx=4)
        self.preview = _label(win, color=INK, size=12, anchor="w", height=3, justify="left",
                              wraplength=575)
        self.preview.pack(fill="x")
        row = _row(win)
        _button(row, "Annuler", self.close, True)
        self.apply_button = _button(row, "Reporter dans la saisie", self.apply, True)
        for variable in self.fields:
            watch_write(win, variable, self.update)
        if self.panel:
            self.panel.cancel()
            for variable in (self.panel.seq, self.panel.cue, self.panel.index):
                watch_write(win, variable, self._changed)

    def _selection(self):
        p = self.panel
        if p:
            return p.seq.get(), p.cue.get(), p.index.get(), p.target

    def _changed(self, *_):
        # Même un aller-retour vers le numéro initial clôt le geste.
        if self.panel.snapshot is not self.snapshot or self._selection() != self.selection:
            self.close()

    def _current(self):
        parent, p = self.owner, self.panel
        if (not parent.current_session() or not parent._online() or parent.desk.proc is not self.process
                or parent.desk.mapper_link is not parent or parent.session is not self.session
                or parent.serial != self.serial or parent.blocked
                or parent.catalog is not self.source or parent._entry() is not self.entry
                or parent.value.get() != self.original or parent.job or self.read_at is None
                or self.read_at != parent.read_at or not 0 <= time.monotonic()-self.read_at < LIFETIME
                or parent.cues is not p):
            return False
        return not p or (not p.closed and p.snapshot is self.snapshot and self._selection() == self.selection
                         and not (p.pending or p.sending or p.reload_task or p.verifying)
                         and (not self.snapshot or self.snapshot.revision >= p.last_revision))

    def stage(self):
        if self.owner.arguments is not self or not self._current():
            raise ValueError("Contexte périmé. Reprendre la sélection dans la passerelle.")
        fields = [v.get().strip() for v in self.fields]
        for i, (arg, field) in enumerate(zip(self.entry.arguments, fields), 1):
            try:
                catalog.validate_text(arg, field)
            except ValueError as exc:
                raise ValueError(f"Argument {i}   ·   {exc}") from exc
        draft = ",".join(fields)
        command(0, compatible(self.entry), draft)
        return draft

    def update(self, *_):
        try:
            draft = self.stage()
        except ValueError as exc:
            self.preview.configure(text=str(exc), fg=GOLD)
            self.apply_button.state(["disabled"])
            return
        values = catalog.validate_text(self.entry, draft)
        encoded = ", ".join(format(n, ".9g") for n in values)
        where = ""
        if self.snapshot and self.snapshot.exists:
            where = f"Cue {self.snapshot.cue} · "
            try:
                where += f"ligne {self.panel._index()} · "
            except ValueError:
                where += "ligne à choisir · "
        self.preview.configure(text=f"{where}Aucun envoi\nOSC 32 bits   ·   {encoded}", fg=LIVE)
        self.apply_button.state(["!disabled"])
        return draft

    def apply(self):
        parent = self.owner
        if parent.arguments is not self:
            return
        draft = self.update()
        if draft is None:
            return
        if parent._reading() or parent.pending or parent.expected:
            self.preview.configure(text="Attendre la réponse de la passerelle puis réessayer.", fg=GOLD)
            return
        self.close()
        # Les rappels Tk de fermeture peuvent eux-mêmes changer la sélection.
        if (parent.arguments is None and self._current() and not parent._reading()
                and not parent.pending and not parent.expected):
            if self.panel:
                # Une confirmation peut avoir commencé depuis l’ouverture,
                # même si le texte saisi est finalement identique.
                self.panel.cancel()
            parent.value.set(draft)
        elif not parent.closed:
            parent.say("Contexte modifié. Aucun argument reporté.", GOLD)

    def close(self, _event=None):
        if self.owner.arguments is self:
            self.win.destroy()

    def destroyed(self, event):
        if event.widget is self.win and self.owner.arguments is self:
            self.owner.arguments = None
