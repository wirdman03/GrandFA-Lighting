"""Réattribution préparée sur les rangs enregistrés. Aucun droit MIDI."""
import time
import tkinter as tk
from tkinter import messagebox
from typing import NamedTuple

if __package__:
    from . import mapper_midi as midi
else:
    import mapper_midi as midi


REASONS = {"CHANGE": "À modifier", "MISSING": "Cue absente", "ABSENT": "Source absente",
           "MULTIPLE": "Plusieurs occurrences", "COLLISION": "Destination déjà utilisée",
           "LIMIT": "Plus de 16 messages"}
WARNING = ("Tous les plans de départ MIDI seront coupés. Les anciens lecteurs de Lanterne ne pourront "
           "plus ouvrir ce spectacle. Si AUTOSAVE est actif, le lot sera sauvegardé immédiatement.")


def route(row):
    return row.port, row.channel, row.target


def describe(row):
    return f"Sortie {row.port}   ·   Canal {row.channel}   ·   Nº {row.target}"


class Proposal(NamedTuple):
    source: midi.Row
    target: midi.Row
    addresses: tuple
    revision: int

    def command(self, verb, tag):
        revision = f" {self.revision}" if verb == "MCCHANGE" else ""
        row = self.source
        return (f"{verb} {tag}{revision} {row.port} {row.kind} {row.channel} {row.target} "
                f"{self.target.port} {self.target.channel} {self.target.target} " + " ".join(self.addresses))

    def assess(self, cue):
        if not cue.identity:
            return "MISSING", None, None
        hits = [row for row in cue.rows if row.kind == self.source.kind and route(row) == route(self.source)]
        if len(hits) != 1:
            return "MULTIPLE" if hits else "ABSENT", None, None
        row = hits[0]
        if any(r.kind == row.kind and route(r) == route(self.target) for r in cue.rows):
            return "COLLISION", row, None
        try:
            after = cue.updated(row.slot, self.target._replace(slot=row.slot, value=row.value))
        except ValueError:
            return "LIMIT", row, None
        return "CHANGE", row, after


class Preview(NamedTuple):
    state: str
    report: str
    rows: tuple
    expected: dict


def preview(proposal, batch):
    """Recalculer l'intégralité de la réponse attendue, y compris les valeurs conservées."""
    if batch.status.revision != proposal.revision or tuple(batch.addresses) != proposal.addresses:
        raise ValueError("La révision ou la liste des cues a changé.")
    rows, words, expected = [], [], {}
    source, target = proposal.source, proposal.target
    for addr in proposal.addresses:
        cue = batch.cues[addr]
        reason, hit, after = proposal.assess(cue)
        if after:
            expected[addr] = after
        words.append(f"{addr}@{reason}@{hit.slot if hit else 0}@{hit.value if hit else 0}")
        rows.append((addr, hit.slot if hit else "—", hit.value if hit and hit.kind != "PC" else "—",
                     REASONS[reason], hit.wire if hit else "—",
                     target._replace(value=hit.value).wire if after else "—"))
    armed = {source.port, target.port}.intersection(batch.status.plans)
    state = "ARMED" if armed else "READY" if len(rows) == len(expected) else "INVALID"
    report = (f"revision={proposal.revision} kind={source.kind} from={source.port}:{source.channel}:{source.target} "
              f"to={target.port}:{target.channel}:{target.target} state={state} changed={len(expected)} "
              + " ".join(words))
    return Preview(state, report, tuple(rows), expected)


class Remap:
    def __init__(self, owner, cue, source, listing):
        self.owner, self.process = owner, owner.process
        self.cue, self.source = cue, source
        self.from_review = owner.book.index("current") == 1
        self.origin = self.context()
        self.request = self.result = self.pending = None
        self.closed = self.confirming = self.sent = self.ready = False
        self.win = tk.Toplevel(owner.win, bg=midi.PANEL, padx=12, pady=10)
        self.win.title("GrandFA   /   Réattribuer des messages MIDI")
        self.win.geometry("842x530")
        self.win.minsize(750, 465)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda _: self.close())
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.port, self.channel, self.number, self.listing = self.inputs = tuple(
            tk.StringVar(self.win, str(v)) for v in (*route(source), listing))
        line = midi.bar(self.win)
        midi.label(line, f"{midi.KINDS[source.kind]} ({source.kind})    ·    Cue {cue.address}    ·    Rang {source.slot}",
                   midi.INK, 17)
        midi.label(line, f"Révision {cue.revision}", midi.GOLD, side="right")
        midi.label(midi.bar(self.win), "Source fixe    /    "+describe(source), midi.INK)
        line = midi.bar(self.win)
        self.entries = []
        for text, var in zip(("Nouvelle sortie", "Canal", "Nº (0–119)" if source.kind == "CC" else "Nº (0–127)"),
                             self.inputs):
            midi.label(line, text)
            self.entries.append(midi.entry(line, var, 7))
        midi.label(line, "Rangs et valeurs conservés", midi.LIVE)
        line = midi.bar(self.win)
        midi.label(line, "Cues (1 à 64)")
        self.entries.append(midi.entry(line, self.listing, 20, fill=True))
        self.prepare_button = midi.button(line, "Vérifier le lot", self.prepare)
        midi.label(midi.bar(self.win), "Exemple 1:1-8 2:3    ·    Aucun port ouvert, aucun départ envoyé par cette opération.")
        line = midi.bar(self.win, "bottom")
        self.close_button = midi.button(line, "Fermer", self.close)
        self.apply_button = midi.button(line, "Réattribuer…", self.apply, "right")
        self.info = tk.Label(self.win, fg=midi.DIM, bg=midi.PANEL, anchor="w", justify="left",
                             height=2, wraplength=700, font=("Helvetica", -14, "bold"))
        self.info.pack(side="bottom", fill="x")
        midi.label(midi.bar(self.win, "bottom"), WARNING, midi.GOLD, wraplength=695)
        self.tree = midi.tree(self.win, (("Cue", 85), ("Rang", 52), ("Valeur", 62), ("Bilan", 186),
                                         ("Avant · octets", 146), ("Après · octets", 146)), 7)
        for var in self.inputs:
            midi.watch_write(self.win, var, self.changed)
        self.say("Choisir une destination différente et vérifier la liste des cues.")
        self.controls()

    def say(self, text, color=midi.DIM):
        self.info.configure(text=text, fg=color)

    def context(self):
        panel = self.owner
        if self.from_review:
            return panel.book.index("current"), panel.destination.get(), panel.listing.get()
        return panel.address.get(), panel.records.selection(), panel.values()

    def check_source(self):
        if self.sent or self.context() == self.origin:
            return True
        self.close()
        self.owner.say("Sélection source modifiée. Choisir de nouveau le rang à réattribuer.", midi.GOLD)
        return False

    def current(self):
        return (not self.closed and self.owner.remap is self and self.owner.process is self.process
                and self.owner.connected() and self.owner.ready and self.owner.state
                and self.owner.state.revision == self.cue.revision
                and (self.sent or self.cue.revision >= self.owner.revision_floor()) and self.check_source())

    def controls(self):
        busy = self.confirming or self.sent or self.pending or self.owner.batch
        midi.enable(self.prepare_button, not busy)
        midi.enable(self.apply_button, not busy and self.ready)
        for widget in self.entries:
            midi.enable(widget, not self.sent and not self.confirming)

    def retire(self):
        if self.pending:
            verb, tag, _ = self.pending
            self.owner.remap_tags.append((verb, f"#{tag}"))
            self.pending = None

    def clear(self):
        self.retire()
        self.request = self.result = None
        self.ready = False
        self.tree.delete(*self.tree.get_children())

    def changed(self, *_):
        if self.closed or self.sent:
            return
        if self.owner.batch and self.owner.batch.context is self:
            self.owner.batch = None
        self.clear()
        self.say("Saisie modifiée. Vérifier de nouveau le lot.")
        self.controls()

    def draft(self):
        row = self.source
        target = midi.record((str(row.slot), self.port.get(), row.kind, self.channel.get(),
                              self.number.get(), str(row.value)))
        if route(row) == route(target):
            raise ValueError("Modifier la sortie, le canal ou le numéro.")
        return Proposal(row, target, midi.selection(self.listing.get()), self.cue.revision)

    def prepare(self):
        if not self.current() or self.sent or self.confirming or self.owner.batch or self.pending:
            return
        self.clear()
        try:
            self.request = self.draft()
        except ValueError as exc:
            self.say(str(exc), midi.ERROR)
            self.controls()
            return
        self.say("Relecture des cues et des plans actifs…")
        self.owner.start_read("REMAP", self.request.addresses, self)
        if not self.closed:
            self.controls()

    def read_done(self, batch):
        if batch.purpose == "REMAP_VERIFY":
            if (batch.status.revision != self.request.revision+1 or batch.status.plans
                    or batch.cues != self.result.expected):
                raise ValueError("Lot appliqué, relecture différente. Contrôler les cues et les plans.")
            owner = self.owner
            self.close(reconcile=False)
            owner.present(batch.cues.get(owner.address.get()))
            owner.say(f"{len(batch.cues)} cues MIDI vérifiées   ·   Rév. {batch.status.revision}"
                      "   ·   Tous les plans sont coupés.", midi.LIVE)
            return
        if (not self.current() or self.draft() != self.request
                or batch.cues.get(self.cue.address, self.cue) != self.cue):
            raise ValueError("Source ou spectacle modifié. Relire la cue.")
        self.result = preview(self.request, batch)
        self.send("MCPLAN")

    def send(self, verb):
        tag = next(midi.TAGS) & midi.MAX
        self.pending = verb, tag, time.monotonic()+6
        self.controls()
        self.say("En attente de confirmation du moteur…" if self.sent else "Comparaison avec le moteur…")
        self.owner.desk.dispatch(self.request.command(verb, tag))

    def apply(self):
        if not self.current() or not self.ready or self.pending or self.sent or self.confirming:
            return
        request = self.request
        self.confirming = True
        self.controls()
        text = (f"Révision {request.revision}    ·    {len(request.addresses)} cues    ·    {self.source.kind}\n\n"
                f"Avant    {describe(self.source)}\nAprès    {describe(request.target)}\n\n{WARNING}\n\n"
                "Réattribuer les rangs vérifiés ?")
        try:
            yes = messagebox.askyesno("Confirmer la réattribution MIDI", text, parent=self.win,
                                      icon="warning", default="no")
        finally:
            self.confirming = False
            if not self.closed:
                self.controls()
        if (yes and self.current() and self.ready and self.request is request
                and self.draft() == request and not self.pending and not self.owner.batch):
            self.sent = True
            self.ready = False
            self.send("MCCHANGE")

    def abort(self, reason):
        self.owner.synchronize()
        self.owner.say(reason+" Aucun ordre répété. Relire les cues.", midi.ERROR)

    def receive(self, message):
        parts = message.split(" ", 3)
        if (not self.pending or len(parts) != 4 or parts[1] != self.pending[0]
                or parts[2] != f"#{self.pending[1]}"):
            if message.startswith("OK MCCHANGE ") or self.ready and message.startswith("OK MCPLAN "):
                self.abort("Autre opération MIDI reçue.")
            return
        if not self.current() or time.monotonic() >= self.pending[2]:
            self.abort("Réponse MIDI périmée.")
            return
        self.retire()
        if parts[0] == "ERR":
            self.abort("Refus du moteur. "+midi.visible(parts[3])[:100])
        elif parts[1] == "MCCHANGE":
            expected = f"revision={self.request.revision+1} changed={len(self.request.addresses)}"
            if parts[3] != expected:
                self.abort("Accusé différent du lot demandé.")
                return
            self.say("Lot appliqué. Vérification des rangs et de la coupure des plans…", midi.GOLD)
            self.owner.start_read("REMAP_VERIFY", self.request.addresses, self)
        elif parts[3] != self.result.report:
            self.abort("Le bilan du moteur diffère des rangs relus.")
        else:
            for row in self.result.rows:
                self.tree.insert("", "end", values=row)
            self.ready = self.result.state == "READY"
            if self.ready:
                self.say(f"{len(self.result.rows)} cues à modifier. Vérifier les rangs et les valeurs avant de confirmer.",
                         midi.LIVE)
            elif self.result.state == "ARMED":
                self.say("Un plan subsiste sur la source ou la destination. Fermer et le retirer dans Sorties et plans actifs.",
                         midi.GOLD)
            else:
                self.say("Lot bloqué. Vérifier chaque ligne. Aucun changement partiel.", midi.ERROR)
            self.controls()

    def tick(self, now):
        if self.pending and now >= self.pending[2]:
            self.abort("Délai dépassé. Résultat à vérifier." if self.sent else "Aperçu expiré.")

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(destroy=False)

    def close(self, reconcile=True, destroy=True):
        if self.closed:
            return
        self.closed = True
        self.retire()
        owner = self.owner
        owner.remap = None
        if owner.batch and owner.batch.context is self:
            owner.batch = None
        if destroy:
            self.win.destroy()
        if not owner.closed and owner.stop_button.winfo_exists():
            if self.sent and reconcile and owner.connected():
                owner.synchronize()
                owner.say("Demande déjà envoyée. Contrôler les cues avant de continuer.", midi.GOLD)
            owner.controls()
