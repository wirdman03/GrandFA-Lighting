"""Instantané d'une ligne de cue, pris avant fusion dans le moteur."""
from itertools import count
from time import monotonic, strftime
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cues3
    from .parts import ATTRIBUTES, BG, DIM, ERROR, FIELD, GOLD, INK, LIVE, PANEL, SOURCES, U32, U64
else:
    import surface_cue_number as cues3
    from parts import ATTRIBUTES, BG, DIM, ERROR, FIELD, GOLD, INK, LIVE, PANEL, SOURCES, U32, U64

TAGS = count(1)  # Ne pas réutiliser un numéro après fermeture de la fiche.
KINDS = {"LEVEL": "Valeur", "PRESET": "Preset", "PATTERN": "Cycle", "EFFECT": "Effet"}
LAYERS = {"A": "Absolue", "R": "Relative", "B": "Absolue et relative"}
LIMIT = 4  # secondes de validité d’une demande, sans relance


class Layer(NamedTuple):
    fade: int
    delay: int
    kind: str
    ref: int
    offset: int
    target: int
    sample: int | None


class PlayTrack(NamedTuple):
    tag: int
    address: str
    fixture: int
    attr: str
    order: int
    ticks: int
    rate: int
    held: bool
    gain: int
    absolute: Layer | None
    relative: Layer | None
    revision: int
    limit: tuple[int, int] | None = None


def _number(text, low=0, high=65535):
    if not text or len(text) > 39:
        raise ValueError
    value = int(text)
    if str(value) != text or not low <= value <= high:
        raise ValueError
    return value


def _layer(token, ticks, relative):
    if token == "-":
        return None
    fade, delay, kind, ref, offset, target, sample = token.split(":")
    fade = _number(fade, 0, U32)
    delay = _number(delay, 0, U32)
    ref = _number(ref)
    offset = _number(offset, -(2**31), 2**31-1)
    if (kind not in KINDS or kind == "EFFECT" and relative
            or bool(ref) != (kind in ("PRESET", "PATTERN"))
            or offset and kind != "PRESET" or sample == "-" and ticks >= delay*100):
        raise ValueError
    low = -65535 if relative else 0
    return Layer(fade, delay, kind, ref, offset, _number(target, low),
                 None if sample == "-" else _number(sample, low))


def parse_playtrack(message):
    """Décoder strictement le relevé, sans déduire les couches de la programmation."""
    fields = "cue key order ticks rate held gain a r revision".split()
    if len(message) > 512 or not message.isascii():
        raise ValueError
    words = message.split(" ")
    limit = None
    if len(words) == 14 and words[-2].startswith("limit="):
        before, reachable = words.pop(-2)[6:].split(":")
        limit = _number(before), _number(reachable)
        if abs(limit[0]-limit[1]) <= 1:
            raise ValueError
    if (len(words) != 13 or words[:2] != ["OK", "PLAYTRACK"] or not words[2].startswith("#")
            or any(not word.startswith(name+"=") for name, word in zip(fields, words[3:]))):
        raise ValueError
    tag = _number(words[2][1:], 1, U64)
    cue, key, order, ticks, rate, held, gain, a, r, rev = (w.partition("=")[2] for w in words[3:])
    cues3.parse_address(cue)
    fixture, attr = key.split("@")
    if attr not in ATTRIBUTES:
        raise ValueError
    if limit and (a == "-" or r != "-"):
        raise ValueError
    ticks = _number(ticks, 0, 2**128-1)
    return PlayTrack(tag, cue, _number(fixture, 1), attr, _number(order, 1, U64), ticks,
                     _number(rate, 1, 400), bool(_number(held, 0, 1)), _number(gain),
                     _layer(a, ticks, False), _layer(r, ticks, True), _number(rev, 0, U64), limit)


def phase(layer, ticks):
    elapsed = ticks - layer.delay*100
    if elapsed < 0:
        return "Délai · sans contribution" if layer.sample is None else "Délai · valeur tenue"
    if elapsed >= layer.fade*100:
        return "Transition terminée"
    # Durée en millisecondes, position en centièmes de milliseconde.
    percent = elapsed*100//layer.fade
    return f"Fondu · {percent//100},{percent%100:02} %"


def comparison(key, layer, axis):
    present = key.layer in (axis, "B")
    if layer is None:
        return ("Absente de la lecture", GOLD) if present else ("Aucune couche", DIM)
    if not present:
        return "Absente du programme", GOLD
    if (key.fade, key.delay) != (layer.fade, layer.delay):
        return "Temps différents", GOLD
    return "Temps identiques", LIVE


def description(layer):
    text = KINDS[layer.kind]
    if layer.ref:
        text += f" {layer.ref}"
    if layer.offset:
        text += f"   {layer.offset:+}"
    return text


def _label(parent, size=14, color=INK, **kwargs):
    return tk.Label(parent, bg=parent["bg"], fg=color, font=("Helvetica", -size, "bold"),
                    anchor="w", **kwargs)


class Probe:
    """Consultation ponctuelle non modale, attachée à une seule ligne de PARTS."""

    def __init__(self, parts):
        self.parts = parts
        self.win = tk.Toplevel(parts.win, bg=BG, padx=14, pady=12)
        self.win.title("GrandFA   /   Comparer le programme et la lecture")
        self.win.minsize(764, 516)
        self.win.geometry("812x556")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda _: self.close())
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.closed = False
        self.page = self.key = self.tag = self.snapshot = self.timer = None
        self.available = False
        self.link_watch = None
        self.build()

    def build(self):
        top = tk.Frame(self.win, bg=BG)
        top.pack(fill="x")
        self.title = _label(top, 18, LIVE)
        self.title.pack(side="left")
        ttk.Button(top, text="Fermer", command=self.close).pack(side="right", ipady=4)
        self.refresh = ttk.Button(top, text="Actualiser", command=self.read)
        self.refresh.pack(side="right", ipady=4, padx=8)
        program = tk.Frame(self.win, bg=PANEL, padx=10, pady=6)
        program.pack(fill="x", pady=(8, 6))
        self.source = _label(program, 14, LIVE)
        self.source.pack(fill="x")
        self.times = _label(program, 15)
        self.times.pack(fill="x", pady=(2, 0))
        self.status = _label(self.win, 14, GOLD, height=2, justify="left", wraplength=716)
        self.status.pack(side="bottom", fill="x", pady=(4, 0))
        hint = "Après gain et fondu, avant fusion. Vérifier le résultat au moniteur DMX."
        _label(self.win, 13, DIM, text=hint).pack(side="bottom", fill="x", pady=(6, 0))
        self.playing = _label(self.win, 15)
        self.playing.pack(fill="x", pady=2)
        self.elapsed = _label(self.win, 14, DIM)
        self.elapsed.pack(fill="x", pady=(0, 6))
        table = tk.Frame(self.win, bg=BG)
        table.pack(fill="both", expand=True)
        table.columnconfigure(0, minsize=150)
        for c in (1, 2):
            table.columnconfigure(c, weight=1, uniform="layers")
        self.columns = ({}, {})
        for i, (name, title) in enumerate((
                ("head", "LECTURE"), ("comparison", "Comparaison"), ("kind", "Source en lecture"),
                ("fade", "Fondu"), ("delay", "Délai"), ("phase", "Transition"),
                ("target", "Cible brute"), ("sample", "Contribution"))):
            table.rowconfigure(i, weight=1)
            _label(table, 14, DIM, text=title).grid(row=i, column=0, sticky="ew")
            for c, cells in enumerate(self.columns, 1):
                widget = cells[name] = _label(table, 16 if name == "sample" else 14,
                                              LIVE if not i or name == "sample" else INK)
                widget.configure(bg=PANEL if i % 2 else FIELD, padx=10)
                widget.grid(row=i, column=c, sticky="nsew", padx=(2, 0))
        self.columns[0]["head"].configure(text="Absolue")
        self.columns[1]["head"].configure(text="Relative")

    def check_link(self):
        # Contrôle local de la connexion uniquement. Aucune requête périodique.
        self.link_watch = None
        if not self.closed and self.available and not self.parts.desk.closing and self.parts.check_link():
            self.link_watch = self.win.after(600, self.check_link)

    def playback_changed(self, words):
        if not self.available:
            return
        verb = words[1]
        seq = self.page.address.partition(":")[0]
        if verb in ("HOLDSEQ", "RATESEQ"):
            changed = f"seq={seq}" in words[2:]
        elif verb in ("GO", "NEXT", "BACK", "STOP"):
            target = words[2] if len(words) >= 3 else "1"
            if verb == "GO":
                target = target.partition(":")[0] if ":" in target else "1"
            changed = target in (seq, "ALL")
        elif verb == "LOADCUE":
            changed = words[3:4] == ["FIRE"] and f"seq={seq}" in words
        else:
            changed = verb == "RELEASE"
        if changed:
            self.invalidate("La lecture a changé. Actualiser pour la comparer.", retry=True)

    def present(self, page, key):
        if self.closed:
            return
        self.win.lift()
        if self.tag is not None and self.page is page and self.key is key:
            return
        self.clear()
        self.page, self.key = page, key
        self.available = True
        if self.link_watch is None:
            self.link_watch = self.win.after(600, self.check_link)
        self.title.configure(text=f"Cue {page.address} · ID {key.fixture} · {key.attr}")
        self.source.configure(text=f"PROGRAMME RELU · r{page.revision} · Partie {key.part}"
                                   f" · Origine {SOURCES[key.source]}", fg=LIVE)
        self.times.configure(text=f"{LAYERS[key.layer]} · Fondu {key.fade} ms · Délai {key.delay} ms")
        self.read()

    def clear(self):
        self.tag = self.snapshot = None
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.playing.configure(text="Aucun relevé", fg=DIM)
        self.elapsed.configure(text="")
        for cells in self.columns:
            for name, cell in cells.items():
                if name != "head":
                    cell.configure(text="—")

    def invalidate(self, note, *, retry=False):
        if self.closed or not self.available:
            return
        self.clear()
        self.available = retry
        if not retry:
            self.source.configure(text="COMPARAISON PÉRIMÉE", fg=GOLD)
            self.times.configure(text="—")
        self.refresh.configure(state="normal" if retry else "disabled")
        self.status.configure(text=note, fg=GOLD)

    def context(self):
        return (self.available and self.parts.view is self.page
                and self.parts.inspected_key() is self.key and self.parts.check_link())

    def read(self):
        if self.closed or self.tag is not None:
            return
        if not self.context():
            self.invalidate("Contexte modifié. Choisir de nouveau la ligne dans les parties.")
            return
        self.clear()
        self.tag = next(TAGS)
        self.start = monotonic()
        self.timer = self.win.after(LIMIT*1000, self.expire)
        self.refresh.configure(state="disabled")
        self.status.configure(text="Demande de relevé en cours…", fg=DIM)
        request = (f"PLAYTRACK {self.tag} {self.page.revision} {self.page.address} "
                   f"{self.key.fixture} {self.key.attr}")
        if self.parts.desk.dispatch(request) is False:
            self.parts.outdated("Relevé non envoyé. Vérifier la liaison et relire la cue.")

    def expire(self):
        self.invalidate("Pas de réponse dans le délai. Actualiser pour refaire un relevé.", retry=True)

    def receive(self, message, words):
        if self.closed or self.tag is None or words[2:3] != [f"#{self.tag}"]:
            return
        if not self.context():
            self.invalidate("Contexte modifié. Choisir de nouveau la ligne dans les parties.")
            return
        if not 0 <= monotonic() - self.start < LIMIT:
            self.expire()
            return
        if words[0] == "ERR":
            reason = " ".join(words[3:])[:155] or "Lecture indisponible."
            if "révision" in reason.lower():
                self.parts.outdated("Révision périmée. Relire la cue et choisir de nouveau la ligne.")
            else:
                self.invalidate("Relevé refusé. " + reason, retry=True)
            return
        try:
            data = parse_playtrack(message)
        except ValueError:
            self.invalidate("Réponse incomplète ou incohérente. Actualiser pour vérifier.", retry=True)
            return
        if (data.address, data.fixture, data.attr, data.revision) != (
                self.page.address, self.key.fixture, self.key.attr, self.page.revision):
            self.parts.outdated("Le relevé ne correspond pas à la page. Relire la cue.")
            return
        self.clear()
        self.snapshot = data
        self.refresh.configure(state="normal")
        state = "En pause" if data.held else "En cours"
        self.playing.configure(text=f"{state} · Départ n° {data.order} · Vitesse {data.rate} %"
                                    f" · Gain {data.gain}/65535", fg=GOLD if data.held else INK)
        self.elapsed.configure(text=f"Position {data.ticks//100},{data.ticks%100:02} ms"
                                    f" · Relevé {strftime('%H:%M:%S')}")
        changed = False
        for cells, layer, axis in zip(self.columns, (data.absolute, data.relative), "AR"):
            verdict, color = comparison(self.key, layer, axis)
            cells["comparison"].configure(text=verdict, fg=color)
            changed |= color == GOLD
            if layer is not None:
                values = {"kind": description(layer), "phase": phase(layer, data.ticks),
                          "fade": f"{layer.fade} ms", "delay": f"{layer.delay} ms",
                          "target": str(layer.target),
                          "sample": "En attente" if layer.sample is None else str(layer.sample)}
                for name, text in values.items():
                    cells[name].configure(text=text)
        note = ("Écart avec le programme. Les temps du départ restent en vigueur." if changed else
                "Instantané unique. Actualiser pour relever une nouvelle position.")
        if data.limit:
            before, bound = data.limit
            note = (f"Reprise limitée au GO · {before} → {bound} avant master et calibration.\n"
                    + ("Temps du départ conservés. " if changed else "")
                    + "La correction relative a repris la main.")
        self.status.configure(text=note, fg=GOLD if changed or data.limit else LIVE)

    def destroyed(self, event):
        if event.widget is not self.win:
            return
        self.closed = True
        for timer in (self.link_watch, self.timer):
            if timer is not None:
                self.win.after_cancel(timer)
        self.timer = self.link_watch = self.tag = self.snapshot = None
        if self.parts.probe is self:
            self.parts.probe = None

    def close(self):
        if not self.closed:
            self.win.destroy()
