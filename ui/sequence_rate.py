"""Vitesse locale de la lecture montrée dans la feuille, indépendante de sa sélection."""
from dataclasses import dataclass
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import surface_cue_number as cue_number
    from .gridview import BG, PANEL, INK, DIM as MUTED, LIVE as GREEN, GOLD, watch_write
else:
    import surface_cue_number as cue_number
    from gridview import BG, PANEL, INK, DIM as MUTED, LIVE as GREEN, GOLD, watch_write

MAX = 2**64 - 1
CHANGE = re.compile(
    r"OK RATESEQ seq=([1-9][0-9]{0,4}) "
    rf"cue=([1-9][0-9]{{0,4}}|{cue_number.WIRE_FRACTION}) "
    r"state=(RUNNING|HELD) token=([0-9]{1,20}):([0-9]{1,20}) rate=([0-9]{1,3})"
)
VIEW = re.compile(
    r"OK RATEVIEW #([0-9]{1,20}) seq=([0-9]{1,5}) cue=(-|[0-9.]{1,8}) "
    r"state=(IDLE|RUNNING|HELD) token=([0-9]{1,20}):([0-9]{1,20}) rate=([0-9]{1,3}) "
    r"elapsed_ms=([0-9]{1,20}) fraction=([0-9]{1,2}) transition_ms=([0-9]{1,20}) "
    r"follow_ms=(-|[0-9]{1,20})"
)


@dataclass(frozen=True)
class Reading:
    tag: int
    seq: str
    cue: str
    state: str
    order: int
    generation: int
    rate: int
    elapsed: int
    fraction: int
    transition: int
    follow: int | None

    @property
    def token(self):
        return f"{self.order}:{self.generation}"

    @property
    def identity(self):
        return self.seq, self.cue, self.state, self.token, self.rate

    def clock(self):
        return (self.tag, self.seq, self.cue, self.state, self.token, str(self.elapsed),
                str(self.transition), "-" if self.follow is None else str(self.follow))

    def estimate(self, remaining):
        # The engine deadlines are integral local milliseconds. The reported
        # remainder already rounds up. Remove the played fraction exactly once.
        if remaining is None or remaining == 0:
            return remaining
        return (remaining * 100 - self.fraction + self.rate - 1) // self.rate

    def check_after(self, old):
        if old is None or self.seq != old.seq:
            return
        if self.order < old.order:
            raise ValueError
        if self.order == old.order:
            if (self.cue != old.cue or self.generation < old.generation
                    or self.generation - old.generation < 2 and self.rate != old.rate
                    or old.state == "HELD" and self.generation == old.generation
                    and (self.elapsed, self.fraction) != (old.elapsed, old.fraction)
                    or (self.elapsed, self.fraction) < (old.elapsed, old.fraction)):
                raise ValueError


def parse_rate_view(line):
    match = VIEW.fullmatch(line)
    if not match:
        raise ValueError
    tag, seq, cue, state, order, generation, rate, elapsed, fraction, transition, follow = match.groups()
    for raw in (tag, seq, order, generation, rate, elapsed, fraction, transition, follow):
        if raw != "-" and (int(raw) > MAX or str(int(raw)) != raw):
            raise ValueError
    if not 1 <= int(seq) <= 65535 or not 1 <= int(rate) <= 400:
        raise ValueError
    if cue != "-":
        cue_number.parse_wire(cue)
    if state == "IDLE":
        if (cue, order, generation, rate, elapsed, fraction, transition, follow) != (
                "-", "0", "0", "100", "0", "0", "0", "-"):
            raise ValueError
    elif (cue == "-" or order == "0" or int(generation) % 2 != (state == "HELD")
          or follow != "-" and int(follow) < int(transition)):
        raise ValueError
    return Reading(int(tag), seq, cue, state, int(order), int(generation), int(rate),
                   int(elapsed), int(fraction), int(transition), None if follow == "-" else int(follow))


def duration(ms):
    if ms is None:
        return "—"
    if ms < 1000:
        return f"{ms} ms"
    seconds, fraction = divmod(ms, 1000)
    if seconds < 60:
        return f"{seconds},{fraction:03d} s"
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d},{fraction:03d}"


class SequenceRate:
    """A single RATEVIEW snapshot feeds both Pause and Vitesse. No wall-clock animation."""

    def __init__(self, sheet, row, ttl):
        self.sheet, self.ttl = sheet, ttl
        self.win = self.sample = self.pending = None
        self.identity = object()
        self.gestures = {}
        self.refusal = ""
        self.last = None
        self.reason = "Aucune lecture"
        self.button = ttk.Button(row, text="Vitesse…", width=-1, state="disabled", command=self.open)
        self.button.pack(side="left")
        self.badge = tk.Label(row, bg=BG, fg=MUTED, text="—", width=5, font=("Helvetica", -15, "bold"))
        self.badge.pack(side="left", padx=(2, 5))
        self.protect(sheet.hold, "pause")

    def protect(self, button, action):
        # ttk normally dispatches on release. Bind the press to the THEN
        # current launch, not to a new cue painted while the button is down.
        for event in ("<ButtonPress-1>", "<KeyPress-space>"):
            button.bind(event, lambda _e: self.press(action), add="+")

    def press(self, action):
        identity = self.identity if self.fresh() and not self.pending else None
        target = self.target() if action == "custom" else None
        self.gestures[action] = identity, target, time.monotonic()

    def accepts(self, action):
        gesture = self.gestures.pop(action, None)
        return (gesture is None or gesture[0] is self.identity
                and (action != "custom" or gesture[1] == self.target())
                and 0 <= time.monotonic()-gesture[2] < self.ttl)

    def fresh(self):
        s, data = self.sheet, self.sample
        return bool(data and not s.closed and s.process is getattr(s.desk, "proc", None)
                    and s.fresh() and s.seq == s.number.get().strip() == data.seq
                    and s.live == data.cue and 0 <= time.monotonic()-s.clock_time < self.ttl
                    and s.hold_token == data.clock()[1:5])

    def clear(self, reason):
        self.reason = reason
        self.sample = self.pending = None
        self.identity = object()
        self.button.configure(state="disabled")
        self.badge.configure(text="—", fg=MUTED)
        self.note("", MUTED)
        self.render()

    def receive(self, reading):
        old = self.sample
        if not old or old.identity != reading.identity:
            self.identity = object()
            if not self.pending:
                self.hint()
        self.sample = reading
        self.reason = ""
        self.button.configure(state="normal")
        self.badge.configure(text=f"{reading.rate} %", fg=GOLD if reading.state == "HELD" else GREEN)
        if self.pending:
            expected, sent = self.pending
            self.pending = None
            if expected == reading.identity and 0 <= time.monotonic()-sent < self.ttl:
                self.note(f"Vitesse relue sur S{reading.seq}   ·   {reading.rate} %", GREEN)
            elif self.refusal:
                self.note(self.refusal)
            else:
                self.note("La lecture ou la vitesse a changé. Vérifier le relevé avant tout nouvel essai.")
            self.refusal = ""
        self.render()

    def expiry(self, now):
        if self.pending and not 0 <= now-self.pending[1] < self.ttl:
            self.sheet.clear_clock("Vitesse non confirmée. Relire la séquence.")
            self.note("Réponse absente. Aucune nouvelle commande de vitesse envoyée.")

    def acknowledge(self, line):
        # RATESEQ has no request tag. A matching reply alone can never
        # enable the controls. Wait for our post-command tagged RATEVIEW.
        if self.pending:
            (seq, cue, state, token, rate), _ = self.pending
            expected = (f"OK RATESEQ seq={seq} cue={cue} state={state} "
                        f"token={token} rate={rate}")
            if line == expected:
                self.note("Commande reçue. Vérification sur le moteur…", MUTED)
            elif line.startswith("ERR RATESEQ "):
                self.refusal = "Refus du moteur. " + line[12:118]
                self.note(self.refusal)
        elif self.sample and (change := CHANGE.fullmatch(line)):
            data = self.sample
            if (change[1] == data.seq and
                    (int(change[4]), int(change[5])) > (data.order, data.generation)):
                self.sheet.clear_clock("Vitesse à vérifier")

    def note(self, message, color=GOLD):
        if self.win:
            self.message.configure(text=message, fg=color)

    def open(self):
        if self.win:
            self.win.lift()
            return self.win
        if not self.sheet.connected() or not self.fresh():
            return None
        self.win = win = tk.Toplevel(self.sheet.win, bg=BG, padx=16, pady=12)
        win.title("GrandFA   /   Vitesse de séquence")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _: self.close())
        top = tk.Frame(win, bg=BG)
        top.pack(fill="x")
        self.percent = tk.Label(top, bg=BG, fg=GREEN, font=("Helvetica", -36, "bold"))
        self.percent.pack(side="right")
        self.heading = tk.Label(top, bg=BG, fg=INK, font=("Helvetica", -18, "bold"), anchor="w")
        self.heading.pack(fill="x")
        self.played = tk.Label(top, bg=BG, fg=MUTED, font=("Helvetica", -13), anchor="w")
        self.played.pack(fill="x")
        frame = tk.Frame(win, bg=PANEL, padx=9, pady=7)
        frame.pack(fill="x", pady=(10, 8))
        self.table = []
        for row, caption in enumerate(("Reste", "Transition", "Enchaînement")):
            cells = []
            for col in range(3):
                label = tk.Label(frame, text=caption if not col else "", bg=PANEL,
                                 font=("Helvetica", -13, "bold" if row == 0 else "normal"),
                                 fg=MUTED if row == 0 else INK, anchor="e" if col else "w")
                label.grid(row=row, column=col, padx=5, pady=2, sticky="ew")
                frame.columnconfigure(col, weight=col != 0, minsize=122 if not col else 189)
                cells.append(label)
            self.table.append(cells)
        self.table[0][1].configure(text="Temps local")
        self.legend = tk.Label(win, bg=BG, fg=MUTED, justify="left", anchor="w", wraplength=515,
                               font=("Helvetica", -13), height=2)
        self.legend.pack(fill="x")
        quick = tk.Frame(win, bg=BG)
        quick.pack(fill="x", pady=(10, 7))
        self.quick = {}
        for n, label in ((50, "50 %"), (100, "100 %   ·   Normal"), (200, "200 %")):
            button = ttk.Button(quick, text=label, command=lambda n=n: self.apply(n))
            button.pack(side="left", expand=True, fill="x", ipady=5, padx=2)
            self.protect(button, n)
            self.quick[n] = button
        form = tk.Frame(win, bg=BG)
        form.pack(fill="x")
        tk.Label(form, text="Vitesse de 1 à 400 %", fg=INK, bg=BG, font=("Helvetica", -14)).pack(side="left")
        self.input = tk.StringVar(win)
        self.draft = None
        self.entry = ttk.Entry(form, textvariable=self.input, width=5, justify="right")
        self.entry.pack(side="left", padx=8, ipady=5)
        self.entry.bind("<Return>", lambda _: "break")
        self.entry.bind("<KP_Enter>", lambda _: "break")
        self.submit = ttk.Button(form, text="Appliquer", command=self.apply)
        self.submit.pack(side="left", ipady=4)
        self.protect(self.submit, "custom")
        self.restore = ttk.Button(form, text="Reprendre le relevé", command=self.reset)
        self.restore.pack(side="right", ipady=4)
        self.message = tk.Label(win, bg=BG, fg=GOLD, wraplength=510, anchor="w", justify="left",
                                width=1, height=2, font=("Helvetica", -13, "bold"))
        self.message.pack(fill="x", pady=(7, 5))
        bottom = tk.Frame(win, bg=BG)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Fermer", command=self.close).pack(side="right", ipady=4)
        tk.Label(bottom, bg=BG, fg=MUTED, font=("Helvetica", -13), justify="left", anchor="w",
                 text="La vitesse suit les prochains départs de cette séquence.\nSTOP la ramène à 100 %."
                 ).pack(side="left")
        self.filling = False
        watch_write(win, self.input, self.edited)
        self.reset()
        win.update_idletasks()
        if self.win is win:
            win.minsize(win.winfo_reqwidth(), win.winfo_reqheight())
        return self.win

    def reset(self):
        if self.win and self.fresh():
            self.draft = None
            self.hint()
            self.render()

    def hint(self):
        self.note("Les trois raccourcis changent immédiatement la vitesse de la cue en lecture.", MUTED)

    def edited(self, *_args):
        if not self.filling and self.win:
            if self.draft is None:
                self.draft = self.identity
            if self.target() is not None:
                self.note("Choisir « Appliquer » pour changer la vitesse du direct.", MUTED)
            self.buttons()

    def target(self):
        raw = self.input.get().strip()
        if re.fullmatch("[0-9]{1,3}", raw) and 1 <= int(raw) <= 400:
            return int(raw)
        return None

    def buttons(self):
        active = self.fresh() and self.pending is None
        stale = self.draft is not None and self.draft is not self.identity
        for button in (*self.quick.values(), self.restore):
            button.configure(state="normal" if active else "disabled")
        self.submit.configure(state="normal" if active and not stale and self.target() else "disabled")
        if stale and active:
            self.note("Lecture modifiée. Pour remplacer la saisie précédente, choisir « Reprendre le relevé ».")
        elif active and not self.target():
            self.note("Saisir un entier de 1 à 400 puis choisir « Appliquer ».")

    def render(self):
        if not self.win:
            return
        data = self.sample
        if not data:
            self.percent.configure(text="—", fg=MUTED)
            self.heading.configure(text=f"S{self.sheet.seq}   /   Relevé indisponible")
            self.played.configure(text=self.reason)
            self.table[0][2].configure(text="Temps estimé")
            for row in self.table[1:]:
                for label in row[1:]:
                    label.configure(text="—")
            self.legend.configure(text="Aucune vitesse active confirmée.")
        else:
            held = data.state == "HELD"
            title = "En pause" if held else "Lecture"
            self.percent.configure(text=f"{data.rate} %", fg=GOLD if held else GREEN)
            self.heading.configure(text=f"{title}   ·   S{data.seq}   /   Cue {data.cue}")
            self.played.configure(text=f"Temps local joué   ·   {data.elapsed},{data.fraction:02d} ms")
            self.table[0][2].configure(text="Après reprise" if held else "Temps estimé")
            for row, value in zip(self.table[1:], (data.transition, data.follow)):
                row[1].configure(text=duration(value))
                row[2].configure(text=duration(data.estimate(value)))
            self.legend.configure(text=("Horloge en pause. Estimation à partir de la reprise, à vitesse constante."
                                        if held else "Estimation à vitesse constante, au moment du relevé.")
                                  + " Les deux colonnes sont arrondies à la milliseconde supérieure.")
            if self.draft is None and self.input.get() != str(data.rate):
                self.filling = True
                self.input.set(str(data.rate))
                self.filling = False
        self.buttons()

    def apply(self, preset=None):
        if (not self.win or self.pending or not self.sheet.connected()
                or not self.fresh() or not self.accepts("custom" if preset is None else preset)):
            self.note("Geste périmé. Vérifier la lecture et sa vitesse.")
            return
        if preset is None:
            if self.draft is not None and self.draft is not self.identity:
                self.buttons()
                return
            rate = self.target()
        else:
            rate = preset if type(preset) is int and preset in self.quick else None
        if rate is None:
            self.buttons()
            return
        now = time.monotonic()
        if self.last is not None and self.last[0] == rate and now-self.last[1] < .3:
            return
        data = self.sample
        generation = data.generation + (0 if data.rate == rate else 2)
        if generation > MAX:
            self.note("Limite du compteur atteinte. Attendre un nouveau départ.")
            return
        self.last = rate, now
        self.draft = None
        self.refusal = ""
        self.sheet.clear_clock("Vérification de la vitesse")
        token = f"{data.order}:{generation}"
        self.pending = ((data.seq, data.cue, data.state, token, rate), now)
        self.note(f"Demande de {rate} % sur S{data.seq}   ·   vérification en cours", MUTED)
        self.sheet.desk.dispatch(f"RATESEQ {data.seq} {rate} {data.token}")
        self.sheet.request_clock()

    def close(self):
        if self.win:
            win, self.win = self.win, None
            self.gestures = {k: v for k, v in self.gestures.items() if k == "pause"}
            self.draft = None
            win.destroy()
            self.quick = self.table = None
            self.input = self.entry = self.submit = self.restore = None
            self.heading = self.percent = self.played = self.legend = self.message = None
