"""Passive lifetime counters of the local OSC bridge. No target or output actions."""
from dataclasses import dataclass
import time
import tkinter as tk

if __package__:
    from .gridview import BG, PANEL, INK, DIM, GOLD, LIVE, ERROR, _button, _row, number
    from .mapper_bindings import MAX64
else:
    from gridview import BG, PANEL, INK, DIM, GOLD, LIVE, ERROR, _button, _row, number
    from mapper_bindings import MAX64


REASONS = (
    ("full", "File pleine", "Le pont n’avait plus de place pour un départ."),
    ("closed", "File fermée", "Le traitement interne des départs était arrêté."),
    ("stale", "Configuration", "La configuration avait changé ou avait été retirée."),
    ("replaced", "Remplacement", "La séquence était arrêtée ou déjà passée au départ suivant."),
    ("expired", "Délai dépassé", "Le départ avait plus de 100 ms lors d’un contrôle."),
    ("invalid", "Encodage", "Le numéro vidéo de la cue ne pouvait pas être encodé."),
)
KEYS = ("generation", "dropped", *(key for key, _, _ in REASONS), "max_age_us")


@dataclass(frozen=True)
class Metrics:
    generation: int
    dropped: int
    counts: tuple[int, ...]
    age: int


def parse(message, tag):
    words = message.split(" ")
    if (len(message) > 512 or len(words) != 4+len(KEYS)
            or words[:4] != ["OK", "BRIDGE", "METRICS", f"#{tag}"]):
        raise ValueError("Réponse de diagnostic incomplète ou étrangère.")
    values = []
    for name, pair in zip(KEYS, words[4:]):
        key, sep, raw = pair.partition("=")
        if not sep or key != name or len(raw) > 1 and raw.startswith("0"):
            raise ValueError("Champ de diagnostic incorrect.")
        values.append(number(raw, name, 0, MAX64))
    generation, count, *counts, age = values
    if sum(counts) & MAX64 != count:
        raise ValueError("Le total des rejets ne correspond pas aux six motifs.")
    return Metrics(generation, count, tuple(counts), age)


def _text(parent, text="", color=DIM, size=14, **options):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    font=("Helvetica", -size, "bold"), justify="left", **options)


class Monitor:
    def __init__(self, owner, requests):
        self.owner, self.requests = owner, requests
        self.closed = False
        self.tag = self.reading = self.requested = None
        self.deadline = 0
        self.win = w = tk.Toplevel(owner.win, bg=BG, padx=14, pady=10)
        w.title("GrandFA   /   Passerelle OSC   /   Rejets")
        w.geometry("820x474")
        w.minsize(754, 452)
        w.bind("<Escape>", lambda event: w.destroy())
        w.bind("<Destroy>", self.destroyed, add="+")
        top = _row(w)
        _text(top, "Départs OSC rejetés", INK, 20).pack(side="left")
        close = _button(top, "Fermer", w.destroy)
        close.pack_configure(side="right")
        self.refresh = _button(top, "Actualiser", self.read)
        self.refresh.pack_configure(side="right")
        self.message = _text(w, color=GOLD, wraplength=707, height=2, width=1)
        self.message.pack(fill="x", pady=(0, 5))
        self.cells = []
        rows = tk.Frame(w, bg=PANEL)
        rows.pack(expand=True, fill="both")
        rows.grid_columnconfigure(2, weight=1)
        for i, (_, title, cause) in enumerate(REASONS):
            rows.grid_rowconfigure(i, weight=1, uniform="reasons")
            _text(rows, title, INK, 14).grid(row=i, column=0, sticky="w", padx=(8, 4))
            cell = _text(rows, "—", INK, 14, width=20)
            cell.grid(row=i, column=1, sticky="w", padx=4)
            self.cells.append(cell)
            _text(rows, cause, DIM, 13, wraplength=366, height=2, width=1).grid(
                row=i, column=2, sticky="ew", padx=(3, 8))
        self.age = _text(w, width=1)
        self.age.pack(fill="x", pady=(8, 0))
        _text(w, "Cumul depuis le lancement du moteur. L’âge est mesuré à la première présentation. "
              "Les compteurs ne confirment ni la réception par MadMapper ni l’affichage vidéo.",
              DIM, 13, wraplength=710, width=1, height=2).pack(fill="x")
        self.read()

    def destroyed(self, event):
        if event.widget is self.win:
            self.closed = True
            self.tag = self.requested = self.reading = None
            if self.owner.metrics is self:
                self.owner.metrics = None

    def valid(self):
        p = self.owner
        return (not self.closed and p.current_session() and p._online() and p.state is not None
                and p.state.generation >= p.gateway_floor and not p.pending and not p.expected)

    def reset(self, text, color=ERROR):
        self.tag = self.requested = self.reading = None
        for cell in self.cells:
            cell.configure(text="—", fg=DIM)
        self.message.configure(text=text, fg=color)
        self.age.configure(text="")
        self.refresh.state(["!disabled" if self.valid() else "disabled"])

    def read(self):
        if self.closed or self.tag is not None:
            return
        if not self.valid():
            self.reset("Relire l’état de la passerelle avant le diagnostic.")
            return
        p = self.owner
        p.cancel()
        self.reset("Lecture des compteurs locaux…", GOLD)
        self.tag = next(self.requests)
        self.requested = p.state
        self.deadline = time.monotonic() + 3
        self.refresh.state(["disabled"])
        p.desk.dispatch(f"BRIDGE METRICS {self.tag}")

    def update(self):
        if self.closed:
            return
        ok = self.valid()
        current = self.owner.state
        if self.requested and (not ok or self.requested.generation != current.generation):
            self.reset("La passerelle a changé. Relire les compteurs.")
        elif self.tag and time.monotonic() >= self.deadline:
            self.reset("Réponse absente ou tardive. Aucun renvoi automatique.")
        elif self.reading and self.reading.dropped < current.dropped:
            self.reset("De nouveaux rejets ont été signalés. Actualiser les compteurs.", GOLD)
        self.refresh.state(["!disabled" if ok and not self.tag else "disabled"])

    def receive(self, msg):
        fields = msg.split()
        if not self.tag or len(fields) < 4 or fields[3] != f"#{self.tag}":
            return False
        self.update()
        if not self.tag:
            return True
        try:
            value = parse(msg, self.tag)
            if (value.generation != self.requested.generation
                    or value.dropped < max(self.requested.dropped, self.owner.state.dropped)):
                raise ValueError("Diagnostic périmé. Relire l’état de la passerelle.")
        except ValueError as exc:
            self.reset(str(exc))
            return True
        self.reading = value
        self.tag = None
        self.refresh.state(["!disabled"])
        self.message.configure(text=f"Configuration {value.generation}    /    Total rejeté   {value.dropped}"
                               f"    /    Relevé à {time.strftime('%H h %M min %S s')}",
                               fg=GOLD if value.dropped else LIVE)
        for cell, count in zip(self.cells, value.counts):
            cell.configure(text=str(count), fg=GOLD if count else DIM)
        age = f"{value.age//1000},{value.age%1000:03d}"
        self.age.configure(text=f"Âge maximal avant traitement    {age} ms", fg=INK)
        return True
