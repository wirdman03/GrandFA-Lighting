"""Réglages locaux du timecode. La vue ne pilote ni le transport ni les entrées."""
from collections import deque
from dataclasses import dataclass
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import BG, DIM, EDGE, ERROR, FIELD, GOLD, INK, LIVE, PANEL, desktop_metrics, edited, watch_write
    from .midi_ports import REPLACEMENTS, TAGS, enable, fields, visible
    from .timeline import MAX, STATES, integer, stamp
else:
    from gridview import BG, DIM, EDGE, ERROR, FIELD, GOLD, INK, LIVE, PANEL, desktop_metrics, edited, watch_write
    from midi_ports import REPLACEMENTS, TAGS, enable, fields, visible
    from timeline import MAX, STATES, integer, stamp


SOURCES = {"MTC": "MIDI Time Code", "LTC": "Entrée audio", "ART": "ArtTimeCode", "SYNC": "Position simulée"}
MOTION = {"FORWARD": "Avant", "REVERSE": "Arrière", "LOCATE": "Repérage fixe"}
FIELDS = ("generation", "mode", "active", "motion", "raw_ms", "position_ms", "mtc_ms", "ltc_ms",
          "art_ms", "sync_ms", "revision", "editable")
POLL, FRESH, TIMEOUT, REVIEW = .4, 1.25, 4., 20.
LIMIT = 5000


def offset(text):
    if re.fullmatch(r"[+-]?[0-9]{1,4}", text) and abs(int(text)) <= LIMIT:
        return int(text)
    raise ValueError("Saisir un entier de −5 000 à +5 000 ms.")


def signed(ms):
    return f"{ms:+d}" if ms else "0"


def project(raw, direction, correction, elapsed=0):
    if direction == "LOCATE":
        return raw
    step = correction+min(elapsed, 250)
    return min(MAX, max(0, raw+(-step if direction == "REVERSE" else step)))


class Reading(NamedTuple):
    generation: int
    mode: str
    active: str | None
    motion: str | None
    raw: int | None
    position: int
    offsets: tuple
    revision: int
    editable: bool

    def value(self, source):
        return self.offsets[tuple(SOURCES).index(source)]

    @property
    def writable(self):
        return self.editable and self.generation < MAX

    def changed(self, source, value):
        offsets = tuple(value if key == source else self.value(key) for key in SOURCES)
        return self._replace(generation=self.generation+1, offsets=offsets)


def parse(parts):
    """Refuser une réponse partielle ou des indications de transport contradictoires."""
    try:
        data = fields(parts, FIELDS)
        generation, mode, source, motion, raw, position = data[:6]
        values = tuple(map(offset, data[6:10]))
        revision, editable = data[10:]
        s = Reading(integer(generation), mode, None if source == "-" else source,
                    None if motion == "-" else motion, None if raw == "-" else integer(raw),
                    integer(position), values, integer(revision), bool(integer(editable, 0, 1)))
        if (s.mode not in STATES or (s.editable and s.mode != "STOPPED")
                or s.mode == "STOPPED" and s.position or not s.generation and any(values)):
            raise ValueError
        if s.active is None:
            if s.motion or s.raw is not None or s.mode == "REVERSE":
                raise ValueError
        else:
            if s.active not in SOURCES or s.raw is None or s.motion not in MOTION:
                raise ValueError
            if s.motion == "LOCATE":
                if s.active != "MTC" or s.mode != "PAUSED" or s.position != s.raw:
                    raise ValueError
            else:
                reverse = s.motion == "REVERSE"
                if (reverse and s.active not in ("MTC", "LTC")
                        or s.mode not in ("LOST", "REVERSE" if reverse else "SYNC")):
                    raise ValueError
                # Décodage et lecture n'ont pas la même date. La perte fige le dernier
                # échantillon à 250 ms d'extrapolation, y compris en marche arrière.
                bounds = (250, 250) if s.mode == "LOST" else (0, 249)
                lo, hi = sorted(project(s.raw, s.motion, s.value(s.active), t) for t in bounds)
                if not lo <= s.position <= hi:
                    raise ValueError
        return s
    except ValueError:
        raise ValueError("État de compensation incomplet ou incohérent.") from None


def lock_reason(s):
    if not s:
        return "Données indisponibles. Relire les réglages avant toute modification."
    if s.generation == MAX:
        return "Limite de changements atteinte pour ce processus."
    if s.editable:
        return "Réglages locaux communs aux ports de chaque famille. Un chargement complet les remet à zéro."
    if s.mode == "STOPPED":
        return "Un maître de temps est réservé. Le retirer dans sa vue, même s’il n’émet encore aucune position."
    reason = {"LOST": "Référence perdue, position figée.", "PAUSED": "Timecode en pause.",
              "PLAYING": "Lecture interne en cours.", "SYNC": "Synchronisation en cours.",
              "REVERSE": "Marche arrière en cours."}[s.mode]
    return reason+" Arrêter le timecode et retirer tout maître avant de régler le poste."


class Choice(NamedTuple):
    before: Reading
    source: str
    value: int

    def command(self):
        s = self.before
        return f"SET {s.revision} {s.generation} {self.source} {signed(self.value)}"


@dataclass
class Review:
    choice: Choice
    deadline: float
    approved: bool = False


class Request(NamedTuple):
    tag: str
    sent: float
    review: Review | None
    write: Choice | None


def label(parent, text="", color=DIM, size=14, **options):
    return tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                    font=("Helvetica", -size, "bold"), **options)


def button(parent, text, command, side="left"):
    item = ttk.Button(parent, text=text, style="Latency.TButton", width=0, command=command)
    item.pack(side=side, padx=2, ipadx=max(0, (49-item.winfo_reqwidth())//2),
              ipady=max(0, (47-item.winfo_reqheight())//2))
    return item


class Latency:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=8)
        self.win.title("GrandFA   /   Compensation du timecode")
        self.win.geometry(f"{max(920, min(1060, self.win.winfo_screenwidth()-42))}x"
                          f"{max(590, min(680, self.win.winfo_screenheight()-92))}")
        self.win.minsize(920, 590)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Unmap>", self.hidden, add="+")
        self.win.bind("<Deactivate>", self.hidden, add="+")
        self.closed = self.setting = self.stale = False
        self.process = self.timer = self.pending = self.review = self.status = self.previous = None
        self.next_poll = self.fresh_until = 0.
        self.tags = deque(maxlen=64)
        self.source = "MTC"
        self.drafts = {}
        self.amount = tk.StringVar(self.win)
        self.layout()
        watch_write(self.win, self.amount, self.changed)
        self.render()
        self.tick()

    def open(self):
        if self.closed:
            if self.desk.latency is None:
                self.desk.latency = self
                self.__init__(self.desk)
        else:
            if self.win.state() == "iconic":
                self.win.deiconify()
            self.win.lift()
            self.refresh()
        return self

    def layout(self):
        ttk.Style(self.win).configure("Latency.TButton", font=("Helvetica", -14), padding=(3, 4))
        header = tk.Frame(self.win, bg=BG)
        header.pack(fill="x")
        label(header, "Compensation du timecode", INK, 21).pack(side="left")
        self.refresh_button = button(header, "Relire", self.refresh, "right")
        self.badge = label(header, size=16)
        self.badge.pack(side="right", padx=12)
        footer = tk.Frame(self.win, bg=BG)
        footer.pack(side="bottom", fill="x")
        self.confirm_button = button(footer, "Confirmer", self.confirm, "right")
        self.cancel_button = button(footer, "Annuler", self.cancel, "right")
        self.prepare_button = button(footer, "Préparer…", self.prepare, "right")
        self.info = label(footer, "Lecture des réglages du poste…", width=1, height=3, wraplength=510)
        self.info.pack(fill="x", expand=True)

        editor = tk.Frame(self.win, bg=PANEL, padx=10, pady=8)
        editor.pack(side="bottom", fill="x", pady=(0, 5))
        form = tk.Frame(editor, bg=PANEL)
        form.pack(fill="x")
        self.title = label(form, color=INK, size=16)
        self.title.pack(side="left", padx=(0, 6))
        self.recall = button(form, "Valeur actuelle", self.current, "right")
        self.zero = button(form, "Zéro", lambda: self.change(0), "right")
        self.steps = {}
        for n in (-100, -10, -1, 1, 10, 100):
            if n == 1:
                self.entry = ttk.Entry(form, width=7, font=("Helvetica", -19, "bold"),
                                       textvariable=self.amount, justify="center")
                self.entry.pack(side="left", ipady=4, padx=3)
            self.steps[n] = button(form, signed(n).replace("-", "−"), lambda d=n: self.step(d))
        self.preview = label(editor, width=1, height=2, wraplength=840)
        self.preview.pack(fill="x", pady=3)
        self.reason = label(editor, width=1, height=2, wraplength=840)
        self.reason.pack(fill="x")

        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, pady=7)
        body.rowconfigure(0, weight=1)
        body.columnconfigure((0, 1), weight=1, uniform="latency")
        left, right = [tk.Frame(body, bg=PANEL, padx=10, pady=8) for _ in range(2)]
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        header = tk.Frame(left, bg=PANEL)
        header.pack(fill="x", pady=(0, 4))
        label(header, "Source à régler", INK, 17).pack(side="left")
        label(header, "Réglage appliqué").pack(side="right")
        self.rows = {}
        for source, name in SOURCES.items():
            row = tk.Frame(left, bg=FIELD, takefocus=True, cursor="hand2", highlightthickness=2,
                           highlightbackground=FIELD, highlightcolor=GOLD, padx=8, height=48)
            row.pack(fill="both", expand=True, pady=2)
            row.pack_propagate(False)
            code = label(row, source, INK, 16, width=6)
            code.pack(side="left")
            value = label(row, color=INK, size=17)
            value.pack(side="right")
            title = label(row, name)
            title.pack(side="left", fill="x", expand=True)
            for widget in (row, code, value, title):
                widget.bind("<Button-1>", lambda _, s=source: self.select(s))
            for key in ("<Return>", "<space>"):
                row.bind(key, lambda _, s=source: self.select(s))
            self.rows[source] = (row, code, value, title)
        self.version = label(left, size=13, width=1, height=2, wraplength=384)
        self.version.pack(fill="x", pady=(4, 0))
        self.transport = label(right, color=INK, size=17, width=1)
        self.transport.pack(fill="x", pady=(0, 3))
        self.times = []
        for title in ("Dernière position brute décodée", "Position utilisée par la frise"):
            panel = tk.Frame(right, bg=FIELD, padx=9, pady=4)
            panel.pack(fill="both", expand=True, pady=3)
            label(panel, title, size=13).pack(fill="x")
            clock = label(panel, color=INK, size=25, width=1)
            clock.pack(fill="both", expand=True)
            ms = label(panel, width=1, size=13)
            ms.pack(fill="x")
            self.times.append((clock, ms))
        self.detail = label(right, size=14, width=1, height=3, wraplength=386)
        self.detail.pack(fill="x", pady=(3, 0))

    def say(self, text, color=DIM):
        self.info.configure(text=text, fg=color)

    def show_rows(self):
        s = self.status
        for source, (row, code, value, title) in self.rows.items():
            selected = source == self.source
            bg = "#23423f" if selected else FIELD
            row.configure(bg=bg, highlightbackground=LIVE if selected else EDGE)
            code.configure(bg=bg, fg=LIVE if selected else INK)
            cue = ""
            if s and s.active == source:
                cue = "figée" if s.mode == "LOST" else "fixe" if s.motion == "LOCATE" else "suivie"
            title.configure(bg=bg, text=SOURCES[source]+("   ·   "+cue if cue else ""))
            value.configure(bg=bg, text=(signed(s.value(source))+" ms" if s else "—")
                            +("  *" if source in self.drafts else ""))
        self.title.configure(text=f"{self.source}  ms")

    def render(self):
        s = self.status
        self.show_rows()
        if not s:
            badge, color = "État inconnu", GOLD
            transport, detail, version = "Frise indisponible", "En attente d’un relevé valide.", "Aucun relevé actuel."
        else:
            badge, color = ("Réglage disponible", LIVE) if s.writable else ("Réglage verrouillé", GOLD)
            transport = "   ·   ".join(filter(None, (STATES[s.mode], s.active, MOTION.get(s.motion))))
            version = f"Révision {s.revision}   ·   génération {s.generation}"
            if s.motion == "LOCATE":
                detail = "Repérage absolu MTC. Le décalage et l’extrapolation sont suspendus."
            elif s.active:
                delay = s.value(s.active)
                corrected = project(s.raw, s.motion, delay)
                note = "Position figée après 250 ms." if s.mode == "LOST" else "Extrapolation jusqu’à 250 ms."
                detail = f"À réception avec {signed(delay)} ms de correction, la position vaut {corrected} ms. {note}"
            else:
                detail = "Aucune position externe attachée. La correction ne s’applique ni au tempo ni à MIDI Clock."
            if s.mode == "LOST":
                color = ERROR
        self.version.configure(text=version)
        self.badge.configure(text=badge, fg=color)
        self.reason.configure(text=lock_reason(s), fg=DIM if s and s.writable else color)
        self.transport.configure(text=transport, fg=ERROR if s and s.mode == "LOST" else INK)
        self.detail.configure(text=detail)
        for index, (clock, ms) in enumerate(self.times):
            value = (s.position if index else s.raw) if s else None
            clock.configure(text=stamp(value) if value is not None else "—", fg=LIVE if index and s else INK)
            ms.configure(text=f"{value} ms" if value is not None else "—")
        self.load_amount()
        self.controls()

    def load_amount(self):
        text = self.drafts.get(self.source)
        if text is None:
            text = signed(self.status.value(self.source)) if self.status else ""
        if text != self.amount.get():
            self.setting = True
            self.amount.set(text)
            self.setting = False

    def select(self, source):
        if self.closed or source not in SOURCES:
            return
        if source != self.source:
            self.cancel()
            self.source = source
            self.load_amount()
            self.show_rows()
            self.controls()
        self.rows[source][0].focus_set()

    def changed(self, *_):
        if self.setting or self.closed:
            return
        self.cancel()
        text = self.amount.get()
        if self.status and text == signed(self.status.value(self.source)):
            self.drafts.pop(self.source, None)
        else:
            self.drafts[self.source] = text
        self.show_rows()
        self.controls()

    def change(self, ms):
        if self.can_type() and abs(ms) <= LIMIT:
            self.amount.set(signed(ms))

    def step(self, delta):
        try:
            self.change(offset(self.amount.get())+delta)
        except ValueError as exc:
            self.say(str(exc), GOLD)

    def current(self):
        if self.can_type():
            self.cancel()
            self.drafts.pop(self.source, None)
            self.render()

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def can_type(self):
        return (self.connected() and self.status is not None and self.status.writable
                and time.monotonic() < self.fresh_until and not (self.pending and self.pending.write))

    def choice(self):
        try:
            ms = offset(self.amount.get())
        except ValueError:
            return None
        if self.can_type() and ms != self.status.value(self.source):
            return Choice(self.status, self.source, ms)
        return None

    def controls(self):
        ready = self.can_type()
        review = self.review
        enable(self.entry, ready and not review)
        enable(self.recall, ready and not review and self.source in self.drafts)
        enable(self.zero, ready and not review and self.amount.get() != "0")
        enable(self.refresh_button, self.connected() and not review and self.pending is None)
        enable(self.prepare_button, not review and self.choice())
        enable(self.confirm_button, review and not review.approved and self.valid(review))
        enable(self.cancel_button, review)
        try:
            value = offset(self.amount.get())
            intent = "Avance" if value > 0 else "Retard" if value < 0 else "Sans décalage"
            text = f"{intent}   ·   {signed(value)} ms"
            if self.source in self.drafts:
                text += "   ·   * Proposition locale"
            text += f"\nExemple à 10 000 ms, hors extrapolation. Avant {10000+value} ms"
            if self.source in ("MTC", "LTC"):
                text += f"   ·   Arrière {10000-value} ms"
            self.preview.configure(text=text, fg=LIVE if value else DIM)
        except ValueError as exc:
            value = None
            self.preview.configure(text=str(exc) if self.status else "", fg=GOLD)
        for delta, widget in self.steps.items():
            enable(widget, ready and not review and value is not None and abs(value+delta) <= LIMIT)

    def prepare(self):
        if self.review or not (choice := self.choice()):
            return
        self.review = Review(choice, time.monotonic()+REVIEW)
        self.say(f"Régler {choice.source} sur ce poste de {signed(choice.before.value(choice.source))} à "
                 f"{signed(choice.value)} ms ? La frise utilisera cette valeur à la reprise.", GOLD)
        self.controls()

    def valid(self, review):
        return (self.review is review and time.monotonic() < review.deadline
                and self.choice() == review.choice)

    def confirm(self):
        review = self.review
        if not review or review.approved:
            return
        if not self.valid(review):
            self.cancel()
            return
        review.approved = True
        self.say("Vérification de la source, de la révision et du verrouillage…", GOLD)
        # Une consultation envoyée avant le geste de confirmation ne peut pas le valider.
        self.send(review=review)

    def cancel(self, _event=None):
        if self.review:
            self.review = None
            self.say("Confirmation annulée. La proposition reste locale.", GOLD)
            self.controls()

    def hidden(self, event):
        if event.widget == self.win:
            self.cancel()

    def send(self, review=None, write=None):
        tag = str(next(TAGS) & MAX)
        self.tags.append("#"+tag)
        self.pending = Request("#"+tag, time.monotonic(), review, write)
        self.controls()
        self.desk.dispatch(f"TC LATENCY {tag}"+(f" {write.command()}" if write else ""))

    def refresh(self):
        if self.connected() and not self.pending and not self.review:
            self.send()

    def accept(self, request, snapshot):
        previous = self.previous
        if previous and (snapshot.revision < previous.revision
                         or snapshot.revision == previous.revision and
                         (snapshot.generation < previous.generation or snapshot.generation == previous.generation
                          and snapshot.offsets != previous.offsets)):
            raise ValueError("Relevé plus ancien que l’état affiché ou génération incohérente.")
        write = request.write
        if write:
            if snapshot != write.before.changed(write.source, write.value):
                raise ValueError("Accusé différent du réglage demandé.")
            self.drafts.pop(write.source, None)
            self.say(f"Réglage {write.source} confirmé à {signed(write.value)} ms sur ce poste.", LIVE)
        elif previous and (snapshot.generation != previous.generation or snapshot.offsets != previous.offsets):
            self.say("Les réglages du poste ont changé. Vérifier les valeurs appliquées.", GOLD)
        elif self.stale:
            self.say("État relu. Revoir les valeurs avant de préparer un changement.")
        self.stale = False
        self.pending = None
        self.status = self.previous = snapshot
        self.next_poll = time.monotonic()+POLL
        self.fresh_until = request.sent+FRESH
        if self.review and not self.valid(self.review):
            self.review = None
            self.say("Le contexte a changé ou le délai est dépassé. Revoir les réglages avant de confirmer.", GOLD)
        self.render()
        review = request.review
        if review and review.approved and self.valid(review):
            self.review = None
            self.say("Réglage transmis. Vérification de l’accusé…", GOLD)
            self.send(write=review.choice)

    def reset(self, reason, color=GOLD, retry=True, forget=False):
        self.pending = self.status = self.review = None
        self.stale = False
        if forget:
            self.previous = None
            self.drafts.clear()
        self.next_poll = time.monotonic()+POLL if retry else float("inf")
        self.say(reason, color)
        self.render()

    def fail(self, reason):
        writing = self.pending and self.pending.write
        if writing:
            reason += " Relire l’état. Aucun renvoi automatique."
        self.reset(reason, ERROR, retry=bool(writing))

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        now, proc = time.monotonic(), self.desk.proc
        if proc is None or proc.poll() is not None:
            if self.process is not None or self.next_poll == 0.:
                self.process = None
                self.reset("Liaison perdue. Vérifier le poste à la reconnexion.", ERROR, forget=True)
        elif proc is not self.process:
            self.process = proc
            self.reset("Consultation seule. Une valeur positive avance dans le sens de lecture.", DIM, forget=True)
            self.send()
        elif self.pending and now-self.pending.sent >= TIMEOUT:
            self.fail("Délai de réponse dépassé.")
        else:
            if self.review and now >= self.review.deadline:
                self.cancel()
            if self.status and now >= self.fresh_until:
                self.status = self.review = None
                self.stale = True
                self.say("Affichage périmé. Attendre une nouvelle lecture.", GOLD)
                self.render()
            if not self.pending and now >= self.next_poll:
                self.send()
        if not self.closed:
            self.timer = self.win.after(100, self.tick)

    def receive(self, message):
        head = message.split(" ", 4)
        if self.closed or len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        if head[1:3] != ["TC", "LATENCY"]:
            if head[0] == "OK" and self.connected():
                if head[1] in REPLACEMENTS:
                    self.reset("Spectacle remplacé. Relecture des réglages du poste.", forget=True)
                elif self.review and (edited(message.split()) or head[1] == "RELEASE" or head[1:3] in (
                        ["STOP", "ALL"], ["TC", "STOP"], ["TC", "PLAY"], ["TC", "PAUSE"], ["TC", "SEEK"],
                        ["TC", "MTC"], ["TC", "LTC"], ["TC", "ART"], ["TC", "SYNC"], ["MIDI", "INPUT"],
                        ["MIDI", "OFF"], ["LTC", "ARM"], ["LTC", "OFF"], ["SOCKET", "ARM"], ["SOCKET", "OFF"],
                        ["MCLOCK", "START"], ["MCLOCK", "OFF"], ["MCLOCK", "RESUME"])):
                    self.reset("Conduite ou spectacle modifié. Confirmation annulée.")
            return False
        tag = head[3] if len(head) > 3 else None
        if tag not in self.tags:
            if self.review and head[0] == "OK" and self.connected() and len(message) <= 640:
                # Une consultation lancée dans un autre pupitre n'autorise jamais
                # notre proposition. Seul un changement de contexte l'annule.
                try:
                    external = parse(message.split()[4:])
                except ValueError:
                    return False
                if external != self.review.choice.before:
                    self.reset("Autre état reçu. Relecture du poste et annulation de la confirmation.")
            return False
        request = self.pending
        if not request or tag != request.tag or not self.connected():
            return True
        try:
            age = time.monotonic()-request.sent
            if age >= TIMEOUT or (not request.write and age >= FRESH):
                raise ValueError("Réponse périmée. Relire les réglages.")
            if head[0] == "ERR":
                reason = visible(head[4][:105]) if len(head) == 5 else "Relire les réglages."
                raise ValueError("Refus du moteur. "+reason)
            if len(message) > 640 or not message.isascii() or not message.isprintable():
                raise ValueError("Réponse de compensation illisible.")
            self.accept(request, parse(message.split()[4:]))
        except ValueError as exc:
            self.fail(str(exc))
        return True

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.process = self.pending = self.review = self.previous = self.status = None
        self.drafts.clear()
        if self.desk.latency is self:
            self.desk.latency = None
        if destroy:
            self.win.destroy()
