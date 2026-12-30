"""Mur des témoins locaux. Aucune commande, aucune lecture de port du pupitre."""
from collections import deque
from dataclasses import dataclass
from itertools import islice
import math
import re
import time
import tkinter as tk
from tkinter import ttk


if __package__:
    from . import appearance
else:
    import appearance
BG, PANEL, FIELD = appearance.BACKGROUND, appearance.PANEL, appearance.FIELD
INK, MUTED, EDGE = appearance.TEXT, appearance.SUBTLE, appearance.BORDER
LIVE, UP, DOWN, ERROR = "#79e6bc", "#ffba6a", "#76baff", "#ff9098"
POLL_MS, TIMEOUT = 80, .650
HISTORY_MS, HISTORY_COUNT, GAP_MS = 10000, 128, 350
MAX_STAMP = (1 << 64)-1
PPM = b"P6\n32 16\n255\n"


def _integer(raw, label, limit):
    text = raw.strip()
    if not re.fullmatch(r"[0-9]{1,5}", text) or not 1 <= int(text) <= limit:
        raise ValueError(f"{label} de 1 à {limit} attendu.")
    return int(text)


def parse_universes(text):
    """Les intervalles sont fermés, sans répétition et dans l'ordre de saisie."""
    if not isinstance(text, str) or len(text) > 128:
        raise ValueError("Liste d’univers trop longue.")
    ranges = re.sub(r"[ \t]*[-–][ \t]*", "-", text.strip())
    if not re.fullmatch(r"[0-9]+(?:-[0-9]+)?(?:(?:[ \t]+|[ \t]*,[ \t]*)[0-9]+(?:-[0-9]+)?)*", ranges):
        raise ValueError("Indiquer les univers à suivre, par exemple 1-4, 9, 12.")
    result = []
    for pair in re.split(r"[, \t]+", ranges):
        a, _, b = pair.partition("-")
        first = _integer(a, "Univers", 32768)
        last = _integer(b, "Univers", 32768) if b else first
        if first > last:
            raise ValueError("Saisir les plages dans le sens croissant.")
        if last-first+1 > 8-len(result):
            raise ValueError("Huit univers au maximum.")
        result.extend(range(first, last+1))
    if len(set(result)) != len(result):
        raise ValueError("Chaque univers ne doit apparaître qu’une fois.")
    return tuple(result)


def _valid(series, n, now):
    if not isinstance(series, tuple) or len(series) != 3:
        return False
    received, stamp, frames = series
    return (type(received) in (float, int) and 0 <= received <= now
            and type(stamp) is int and 0 <= stamp <= MAX_STAMP
            and isinstance(frames, tuple) and len(frames) == n
            and all(isinstance(f, bytes) and len(f) == 512 for f in frames))


def reading(frame, address, fine=None):
    """Adresses en base un. Le premier octet est toujours le poids fort."""
    high = frame[address-1]
    return high if fine is None else high*256+frame[fine-1]


def percent(x, top):
    return f"{100*x/top:.2f} %".replace(".", ",")


def _palette(start, end):
    return tuple(bytes(round(a+(b-a)*math.sqrt(i/255)) for a, b in zip(start, end)) for i in range(256))


LEVEL = (bytes((22, 36, 46)),)+_palette((21, 83, 83), (121, 240, 179))[1:]
RAISED = _palette((167, 80, 32), (255, 201, 106))
LOWERED = _palette((51, 109, 209), (137, 203, 255))


def pixels(frame, reference=None):
    """512 couleurs contiguës. Une baisse vers zéro reste visible en bleu."""
    if reference is None or reference == frame:
        return b"".join(LEVEL[x] for x in frame), 0, 0
    above = below = 0
    shades = []
    for x, y in zip(frame, reference):
        if x > y:
            shades.append(RAISED[x])
            above += 1
        elif x < y:
            shades.append(LOWERED[x])
            below += 1
        else:
            shades.append(LEVEL[x])
    return b"".join(shades), above, below


@dataclass(frozen=True, slots=True)
class Tile:
    """Une grille de 32 par 16, agrandie par pas entiers sans interpolation."""
    left: int
    top: int
    width: int
    height: int
    x: int
    y: int
    dx: int
    dy: int

    def contains(self, x, y):
        return self.left <= x < self.left+self.width and self.top <= y < self.top+self.height

    def address(self, x, y):
        if self.x <= x < self.x+32*self.dx and self.y <= y < self.y+16*self.dy:
            return int((x-self.x)//self.dx)+32*int((y-self.y)//self.dy)+1
        return None

    def rect(self, address):
        row, col = divmod(address-1, 32)
        x, y = self.x+self.dx*col, self.y+self.dy*row
        return x, y, x+self.dx-1, y+self.dy-1


def tiles(width, height, count):
    cols = count if count <= 2 else (count+1)//2
    rows = (count+cols-1)//cols
    w, h = width//cols-4, height//rows-4
    dx, dy = max(1, (w-8)//32), max(1, (h-30)//16)
    # Les images agrandies d'un très grand écran restent sous deux mégapixels.
    budget = 2000000//(count*512)
    factor = min(1., math.sqrt(budget/(dx*dy)))
    dx, dy = max(1, int(dx*factor)), max(1, int(dy*factor))
    dx, dy = min(dx, budget), min(dy, budget)
    result = []
    for i in range(count):
        row, col = divmod(i, cols)
        left, top = 2+col*(w+4), 2+row*(h+4)
        x = left+(w-32*dx)//2
        y = top+24+(h-24-16*dy)//2
        result.append(Tile(left, top, w, h, x, y, dx, dy))
    return tuple(result)


def _size(canvas):
    w, h = canvas.winfo_width(), canvas.winfo_height()
    return (w if w > 1 else int(canvas["width"]), h if h > 1 else int(canvas["height"]))


class Panel:
    """Un seul transfert d'image par univers modifié. Le quadrillage reste fixe."""
    def __init__(self, canvas, tile, universe):
        self.canvas, self.tile = canvas, tile
        self.last = None
        self.above = self.below = 0
        self.base = tk.PhotoImage(master=canvas)
        self.large = tk.PhotoImage(master=canvas)
        t, c = tile, canvas
        end = t.left+t.width
        self.border = c.create_rectangle(t.left, t.top, end-1, t.top+t.height-1,
                                         width=2, fill=FIELD, outline=EDGE)
        c.create_text(t.left+8, t.top+13, text=f"U{universe}", anchor="w", fill=INK,
                      font=("Helvetica", -14, "bold"))
        self.count = c.create_text(end-7, t.top+13, anchor="e", fill=MUTED, font=("Helvetica", -12, "bold"))
        self.image = c.create_image(t.x, t.y, image=self.large, anchor="nw", state="hidden")
        self.placeholder = c.create_text(t.x+16*t.dx, t.y+8*t.dy, text="Aucune série", fill=MUTED,
                                         font=("Helvetica", -13, "bold"))
        # Les cellules très petites gardent un repère tous les quatre canaux.
        self.grid = []
        for i in range(1, 32):
            if t.dx >= 6 or i % 4 == 0:
                x = t.x+i*t.dx
                self.grid.append(c.create_line(x, t.y, x, t.y+16*t.dy-1, fill=FIELD,
                                               width=2 if i % 8 == 0 and t.dx >= 9 else 1, state="hidden"))
        for i in range(1, 16):
            if t.dy >= 5 or i % 4 == 0:
                y = t.y+i*t.dy
                self.grid.append(c.create_line(t.x, y, t.x+32*t.dx-1, y, fill=FIELD, state="hidden"))

    def update(self, frame, reference):
        key = frame, reference
        if self.last == key:
            return
        c = self.canvas
        if self.last is None or (self.last[0] is None) != (frame is None):
            state = "hidden" if frame is None else "normal"
            c.itemconfigure(self.image, state=state)
            for item in self.grid:
                c.itemconfigure(item, state=state)
            c.itemconfigure(self.placeholder, state="normal" if frame is None else "hidden")
        self.last = key
        if frame is None:
            self.above = self.below = 0
            c.itemconfigure(self.count, text="")
            return
        rgb, self.above, self.below = pixels(frame, reference)
        self.base.configure(data=PPM+rgb, format="PPM")
        self.large.tk.call(str(self.large), "copy", str(self.base), "-zoom", self.tile.dx, self.tile.dy, "-shrink")
        active = 512-frame.count(0)
        text = f"{active} actif{'s' if active != 1 else ''}" if reference is None else f"↑ {self.above}    ↓ {self.below}"
        c.itemconfigure(self.count, text=text, fill=UP if self.above or self.below else MUTED)


class DmxWall:
    """Un abonnement indépendant pour le mur entier. Aucun accès au témoin principal."""
    def __init__(self, desk):
        self.desk, self.monitor, self.process = desk, desk.monitor, desk.proc
        self.closed = False
        self.timer = self.redraw = self.tap = None
        self.sample = self.reference = self.last = None
        self.history = deque(maxlen=HISTORY_COUNT)
        self.universes = (1,)
        self.universe, self.address, self.fine = 1, 1, None
        self.panels = ()
        self.differences = ()
        self.overview = self.mapping = self.marks = self.detail_key = self.strip_key = self.graph_key = None
        self.probe = None
        self.started = time.monotonic()
        self.win = win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=7)
        win.title("GrandFA   /   Mur DMX")
        win.minsize(880, 586)
        win.geometry(f"{max(880, min(1000, win.winfo_screenwidth()-44))}x"
                     f"{max(586, min(660, win.winfo_screenheight()-92))}")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        win.bind("<Destroy>", self.destroyed)
        self.build()
        if not self.follow((1,)):
            self.render()
            self.status.configure(text="Aucun abonnement   ·   Reprendre avec Suivre", fg=ERROR)
        if not self.closed:
            self.timer = win.after(POLL_MS, self.poll)

    def build(self):
        def label(parent, text="", color=INK, size=13, **kw):
            return tk.Label(parent, text=text, fg=color, bg=parent["bg"], font=("Helvetica", -size, "bold"),
                            anchor="w", justify="left", borderwidth=0, padx=0, pady=0, **kw)

        def action(parent, text, call, side="left"):
            item = ttk.Button(parent, style="Mur.TButton", width=0, command=call, text=text)
            item.pack(side=side, padx=3, ipady=5)
            return item

        def field(parent, var, width, call, expand=False):
            entry = ttk.Entry(parent, textvariable=var, width=width, font=("Helvetica", -15))
            entry.pack(side="left", ipady=5, padx=(4, 3), fill="x" if expand else "none", expand=expand)
            entry.bind("<Return>", lambda _: call())
            return entry

        win = self.win
        ttk.Style(win).configure("Mur.TButton", padding=(4, 2), font=("Helvetica", -13))
        header = tk.Frame(win, bg=BG)
        header.pack(fill="x")
        label(header, "Mur DMX", LIVE, 19).pack(side="left", padx=(0, 15))
        action(header, "Fermer", self.close, side="right")
        self.status = label(header, color=MUTED, size=14, width=1)
        self.status.pack(side="left", fill="x", expand=True)
        controls = tk.Frame(win, bg=PANEL, padx=7, pady=4)
        controls.pack(fill="x", pady=(3, 0))
        label(controls, "Univers", MUTED).pack(side="left")
        self.request = tk.StringVar(win, "1")
        self.request_entry = field(controls, self.request, 16, self.apply, True)
        self.apply_button = action(controls, "Suivre", self.apply)
        self.capture_button = action(controls, "Capturer la réf.", self.capture)
        self.clear_button = action(controls, "Effacer", self.clear_reference)
        self.diff_button = action(controls, "Écart suivant", self.next_difference)
        self.counter = label(controls, "Sans référence", MUTED, 12, width=15)
        self.counter.pack(side="left", padx=(5, 0))
        self.note = label(win, color=MUTED, size=12, width=1)
        self.note.pack(fill="x", pady=(4, 2))

        self.canvas = tk.Canvas(win, bg=BG, borderwidth=0, highlightthickness=0, takefocus=True,
                                width=834, height=228)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self.pick)
        self.canvas.bind("<Shift-Button-1>", lambda e: self.pick(e, True))
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Leave>", self.leave)
        self.canvas.bind("<FocusIn>", lambda _: self.mark(True))
        self.canvas.bind("<FocusOut>", lambda _: self.mark(True))
        self.strip = tk.Canvas(win, height=51, width=834, bg=BG, borderwidth=0,
                               highlightthickness=0, takefocus=True)
        self.strip.pack(fill="x", pady=(2, 4))
        self.strip.bind("<Button-1>", self.pick_strip)
        self.strip.bind("<Shift-Button-1>", lambda e: self.pick_strip(e, True))
        self.strip.bind("<FocusIn>", lambda _: self.draw_strip(True))
        self.strip.bind("<FocusOut>", lambda _: self.draw_strip(True))
        for surface in (self.canvas, self.strip):
            for key in ("Left", "Right", "Up", "Down", "Prior", "Next", "Home", "End"):
                surface.bind("<"+key+">", self.key)
        line = tk.Frame(win, bg=PANEL, padx=7, pady=4)
        line.pack(fill="x")
        self.channel = tk.StringVar(win, "1")
        self.second = tk.StringVar(win, "")
        self.choice = tk.StringVar(win, "1")
        label(line, "U", MUTED).pack(side="left")
        self.chooser = ttk.Combobox(line, textvariable=self.choice, state="readonly", width=6,
                                     font=("Helvetica", -14), values=("1",))
        self.chooser.pack(side="left", ipady=4, padx=(4, 7))
        self.chooser.bind("<<ComboboxSelected>>", self.choose)
        label(line, "Adresse", MUTED).pack(side="left")
        self.channel_entry = field(line, self.channel, 4, self.choose)
        label(line, "Fin", MUTED).pack(side="left", padx=(4, 0))
        self.second_entry = field(line, self.second, 4, self.choose)
        self.view_button = action(line, "Voir", self.choose)
        self.link_button = action(line, "Fin +1", self.link)
        self.single_button = action(line, "8 bits", self.single)
        self.scope = label(line, size=13, width=1)
        self.scope.pack(side="left", fill="x", expand=True, padx=(7, 0))
        bottom = tk.Frame(win, bg=BG)
        bottom.pack(fill="x", pady=(5, 3))
        bottom.columnconfigure(0, weight=1)
        bottom.columnconfigure(1, minsize=378)
        trace = tk.Frame(bottom, bg=FIELD, padx=8, pady=4)
        trace.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self.graph_title = label(trace, size=12, width=1)
        self.graph_title.pack(fill="x")
        self.graph = tk.Canvas(trace, width=300, height=82, bg=FIELD, highlightthickness=0)
        self.graph.pack(fill="both", expand=True)
        details = tk.Frame(bottom, bg=FIELD, padx=10, pady=5)
        details.grid(row=0, column=1, sticky="nsew")
        self.level = label(details, size=21, width=1, color=LIVE)
        self.level.pack(fill="x", pady=(1, 2))
        self.bytes = label(details, size=12, width=1)
        self.bytes.pack(fill="x")
        self.baseline = label(details, size=13, width=1, color=MUTED)
        self.baseline.pack(fill="x", pady=(5, 1))
        self.recorded = label(details, size=12, width=1, color=MUTED)
        self.recorded.pack(fill="x")
        footer = tk.Frame(win, bg=BG)
        footer.pack(fill="x")
        for text, color in (("Niveau", LIVE), ("Hausse", UP), ("Baisse", DOWN)):
            label(footer, text, color, 12).pack(side="left", padx=(0, 13))
        label(footer, "Témoins locaux sous-échantillonnés   ·   Aucune capture réseau", MUTED, 12).pack(
            side="right")
        for surface in (self.canvas, self.strip, self.graph):
            surface.bind("<Configure>", self.resize)

    def say(self, text, color=UP):
        if not self.closed:
            self.note.configure(text=text, fg=color)

    def hint(self):
        self.say("Jusqu’à 8 univers, par exemple 1-4, 9, 12. Toucher une grille puis une case agrandie. "
                 "Maj + clic pour le canal fin.", MUTED)

    def connected(self):
        if self.closed or not self.process or self.process is not self.desk.proc or self.monitor is not self.desk.monitor:
            return False
        try:
            return self.process.poll() is None
        except (OSError, ValueError):
            return False

    def apply(self):
        return self.follow(self.request.get())

    def follow(self, universes):
        if self.closed:
            return False
        try:
            if isinstance(universes, str):
                numbers = parse_universes(universes)
            else:
                try:
                    numbers = tuple(islice(universes, 9))
                except TypeError as exc:
                    raise ValueError("Liste d’univers attendue.") from exc
                if (isinstance(universes, (bytes, bytearray)) or not 1 <= len(numbers) <= 8
                        or not all(type(n) is int and 1 <= n <= 32768 for n in numbers)
                        or len(set(numbers)) != len(numbers)):
                    raise ValueError("Indiquer 1 à 8 univers distincts de 1 à 32 768.")
            if not self.connected():
                self.say("Moteur indisponible.", ERROR)
                return False
            if self.tap and numbers == self.universes:
                self.hint()
                return True
            # Résoudre le nouvel abonnement avant d'abandonner l'ancien.
            new = self.monitor.follow(numbers)
        except (ValueError, RuntimeError) as exc:
            self.say(str(exc)+" Le suivi reste inchangé.", ERROR)
            return False
        if self.tap:
            self.tap.close()
        self.tap = new
        self.universes = numbers
        self.request.set(", ".join(map(str, numbers)))
        self.chooser.configure(values=tuple(map(str, numbers)))
        if self.universe not in numbers:
            self.universe = numbers[0]
        self.sample = self.reference = self.last = None
        self.started = time.monotonic()
        self.history.clear()
        self.differences = ()
        self.mapping = None
        self.fill_selection()
        self.hint()
        self.render()
        self.tick()
        return True

    def poll(self):
        self.timer = None
        if self.closed:
            return
        start = time.monotonic()
        self.tick()
        if not self.closed:
            delay = max(8, POLL_MS-round((time.monotonic()-start)*1000))
            self.timer = self.win.after(delay, self.poll)

    def lost(self, reason):
        if self.sample is not None:
            self.sample = None
            self.render()
        self.status.configure(text=reason, fg=ERROR)

    def tick(self):
        """Ne jamais fusionner deux instants ni rajeunir la dernière série par une relecture."""
        if not self.connected():
            self.close()
            return
        if self.tap is None:
            return
        try:
            current = self.tap.read()
        except (OSError, RuntimeError, ValueError):
            self.tap.close()
            self.tap = None
            self.lost("Lecture interrompue   ·   Reprendre avec Suivre")
            return
        now = time.monotonic()
        if current is None:
            if self.last or now-self.started >= TIMEOUT:
                self.lost("Série absente   ·   Vérifier que tous les univers sont présents")
            else:
                self.status.configure(text="En attente d’une série complète…", fg=MUTED)
            return
        if not _valid(current, len(self.universes), now):
            self.lost("Série invalide ou incomplète")
            return
        received, stamp, frames = current
        previous = self.last
        if previous:
            if stamp < self.last[1] or received < self.last[0]:
                self.lost("Série antérieure refusée")
                return
            if stamp == self.last[1]:
                if frames != self.last[2]:
                    self.lost("Même instant   ·   Valeurs contradictoires")
                    return
                current = self.last
                received = self.last[0]
        self.last = current
        if now-received >= TIMEOUT:
            self.lost("Signal perdu   ·   Dernière série périmée")
            return
        if current is previous and self.sample is None:
            self.lost("En attente d’une nouvelle série")
            return
        if current is not previous:
            interrupted = self.sample is None or received-self.sample[0] > GAP_MS/1000
            self.sample = current
            self.record(interrupted)
            self.render()
        age = int((now-received)*1000)
        self.status.configure(text=f"{len(self.universes)} univers   ·   {stamp} ms moteur   ·   reçu il y a {age} ms",
                              fg=LIVE)
        return self.sample

    def capture(self):
        if self.tick() is None:
            self.say("Attendre une série complète et récente avant de prendre la référence.")
            return False
        self.reference = self.sample
        self.hint()
        self.render()
        return True

    def clear_reference(self):
        if not self.closed:
            self.reference = None
            self.render()
            self.hint()

    def next_difference(self):
        if self.tick() is None or not self.differences:
            return
        where = self.universes.index(self.universe)*512+self.address-1
        found = next((i for i in self.differences if i > where), self.differences[0])
        row, col = divmod(found, 512)
        self.select(self.universes[row], col+1)

    def choose(self, _=None, mode="both"):
        try:
            universe = _integer(self.choice.get(), "Univers", 32768)
            address = _integer(self.channel.get(), "Adresse", 512)
            if mode == "link":
                if address == 512:
                    raise ValueError("Le canal 512 n’a pas de voisin suivant. Indiquer une adresse fine distincte.")
                fine = address+1
            elif mode == "single" or not self.second.get().strip():
                fine = None
            else:
                fine = _integer(self.second.get(), "Fin", 512)
            return self.select(universe, address, fine)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return False

    def single(self):
        return self.choose(mode="single")

    def link(self):
        return self.choose(mode="link")

    def select(self, universe, address, fine=None):
        if self.closed:
            return False
        if type(universe) is not int or universe not in self.universes:
            self.say("Choisir un univers parmi ceux du mur.", ERROR)
            return False
        if type(address) is not int or not 1 <= address <= 512 or (fine is not None and
                (type(fine) is not int or not 1 <= fine <= 512 or fine == address)):
            self.say("Choisir une adresse de 1 à 512 et, si besoin, un canal fin distinct.", ERROR)
            return False
        if (universe, address, fine) != (self.universe, self.address, self.fine):
            self.universe, self.address, self.fine = universe, address, fine
            self.history.clear()
            if self.sample:
                self.record(True)
        self.fill_selection()
        self.hint()
        self.render()
        return True

    def fill_selection(self):
        self.choice.set(str(self.universe))
        self.channel.set(str(self.address))
        self.second.set(str(self.fine) if self.fine else "")
        kind = f"Gros {self.address}  +  Fin {self.fine}    ·    16 bits" if self.fine else (
            f"Adresse {self.address}    ·    8 bits")
        self.scope.configure(text=f"U{self.universe}    ·    {kind}")

    def key(self, event):
        key = event.keysym
        if key in ("Prior", "Next"):
            offset = -1 if key == "Prior" else 1
            idx = (self.universes.index(self.universe)+offset) % len(self.universes)
            self.select(self.universes[idx], self.address, self.fine)
        else:
            step = 16 if event.widget is self.strip else 32
            moves = {"Left": -1, "Right": 1, "Up": -step, "Down": step, "Home": -512, "End": 512}
            nxt = max(1, min(512, self.address+moves[key]))
            if nxt != self.address:
                self.select(self.universe, nxt)
        return "break"

    def pick(self, event, fine=False):
        self.canvas.focus_set()
        for p, universe in zip(self.panels, self.universes):
            if p.tile.contains(event.x, event.y):
                address = p.tile.address(event.x, event.y)
                if fine:
                    if address is not None and self.universe == universe:
                        self.select(universe, self.address, address)
                    else:
                        self.say("Les deux octets doivent appartenir au même univers.")
                elif address is not None:
                    self.select(universe, address)
                else:
                    self.select(universe, self.address, self.fine)
                break
        return "break"

    def pick_strip(self, event, fine=False):
        self.strip.focus_set()
        width, _ = _size(self.strip)
        if 0 <= event.x < width:
            col = int(event.x*18//width)
            if col in (0, 17):
                delta = -16 if col == 0 else 16
                if not fine and 1 <= self.address+delta <= 512:
                    self.select(self.universe, self.address+delta)
            else:
                address = (self.address-1)//16*16+col
                if fine:
                    self.select(self.universe, self.address, address)
                else:
                    self.select(self.universe, address)
        return "break"

    def leave(self, _):
        self.probe = None
        self.canvas.delete("probe")

    def hover(self, event):
        self.probe = (event.x, event.y)
        self.draw_probe()

    def draw_probe(self):
        c = self.canvas
        c.delete("probe")
        if self.probe is None:
            return
        px, py = self.probe
        for index, p in enumerate(self.panels):
            address = p.tile.address(px, py)
            if address is None:
                continue
            text = f"U{self.universes[index]}   ·   {address}"
            if self.sample:
                value = self.sample[2][index][address-1]
                text += f"    /    {value}   0x{value:02X}"
            w, h = _size(c)
            x, y = max(7, min(w-215, px+14)), max(16, min(h-17, py+18))
            key = c.create_text(x, y, anchor="w", text=text, font=("Helvetica", -13, "bold"),
                                fill=INK, tags="probe")
            left, top, right, base = c.bbox(key)
            bg = c.create_rectangle(left-5, top-4, right+5, base+4, fill=FIELD, outline=MUTED, tags="probe")
            c.tag_lower(bg, key)
            break

    def record(self, interrupted):
        _, stamp, frames = self.sample
        value = reading(frames[self.universes.index(self.universe)], self.address, self.fine)
        if self.history and stamp-self.history[-1][0] > GAP_MS:
            interrupted = True
        self.history.append((stamp, value, interrupted))
        while self.history[0][0] < stamp-HISTORY_MS:
            self.history.popleft()

    def resize(self, _):
        if not self.closed and not self.redraw:
            self.redraw = self.win.after_idle(self.render)

    def render(self):
        if self.closed:
            return
        if self.redraw:
            self.win.after_cancel(self.redraw)
            self.redraw = None
        c = self.canvas
        geometry = (*_size(c), self.universes)
        if self.mapping != geometry:
            self.mapping = geometry
            self.marks = self.overview = None
            c.delete("all")
            positions = tiles(*geometry[:2], len(self.universes))
            self.panels = tuple(Panel(c, tile, u) for tile, u in zip(positions, self.universes))
        current = self.sample[2] if self.sample else None
        fixed = self.reference[2] if self.reference else None
        if self.overview != (current, fixed):
            self.overview = (current, fixed)
            for i, panel in enumerate(self.panels):
                panel.update(current[i] if current else None, fixed[i] if fixed else None)
            if current and fixed:
                self.differences = tuple(512*i+j for i, (a, b) in enumerate(zip(current, fixed))
                                         if a != b for j, (x, y) in enumerate(zip(a, b)) if x != y)
            else:
                self.differences = ()
            n = len(self.differences)
            self.counter.configure(text="Sans référence" if not fixed else "Réf. conservée" if not current
                                   else f"{n} écart{'s' if n != 1 else ''}", fg=UP if n else MUTED)
            self.capture_button.configure(state="normal" if current else "disabled")
            self.clear_button.configure(state="normal" if fixed else "disabled")
            self.diff_button.configure(state="normal" if n else "disabled")
            if self.probe is not None:
                self.draw_probe()
        self.mark()
        self.draw_strip()
        self.details()
        self.draw_graph()

    def mark(self, force=False):
        if self.closed:
            return
        key = self.universe, self.address, self.fine, self.sample is not None
        if not force and self.marks == key:
            return
        self.marks = key
        c = self.canvas
        c.delete("mark")
        for p, u in zip(self.panels, self.universes):
            color = (INK if c.focus_get() is c else LIVE) if u == self.universe else EDGE
            c.itemconfigure(p.border, outline=color)
            if u == self.universe and self.sample:
                for channel, color in ((self.address, INK), (self.fine, UP)):
                    if channel is not None:
                        c.create_rectangle(*p.tile.rect(channel), outline=color, width=2, tags="mark")

    def draw_strip(self, force=False):
        if self.closed:
            return
        start = (self.address-1)//16*16
        index = self.universes.index(self.universe)
        row = self.sample[2][index][start:start+16] if self.sample else None
        base = self.reference[2][index][start:start+16] if self.reference else None
        c = self.strip
        w, h = _size(c)
        key = (w, h, row, base, self.address, self.fine)
        if not force and self.strip_key == key:
            return
        self.strip_key = key
        c.delete("all")
        for col in range(18):
            x, right = w*col/18, w*(col+1)/18-2
            mid = (x+right)/2
            if col in (0, 17):
                enabled = start > 0 if col == 0 else start < 496
                c.create_rectangle(x, 1, right, h-2, fill=PANEL, outline=EDGE)
                c.create_text(mid, h/2, text="‹" if col == 0 else "›", fill=INK if enabled else EDGE,
                              font=("Helvetica", -25, "bold"))
                continue
            n = start+col
            primary, secondary = n == self.address, n == self.fine
            outline = (INK if c.focus_get() is c else LIVE) if primary else UP if secondary else EDGE
            c.create_rectangle(x+1, 1, right, h-2, fill=PANEL if primary or secondary else FIELD,
                               outline=outline, width=2 if primary or secondary else 1)
            c.create_text(mid, 13, text=f"{n:03}", fill=INK if primary or secondary else MUTED,
                          font=("Helvetica", -12, "bold"))
            value = row[col-1] if row else None
            color = LIVE if value else MUTED
            if value is not None and base and base[col-1] != value:
                color = UP if value > base[col-1] else DOWN
            c.create_text(mid, 34, text=str(value) if value is not None else "—", fill=color,
                          font=("Helvetica", -16, "bold"), tags="value")

    def details(self):
        idx = self.universes.index(self.universe)
        frame = self.sample[2][idx] if self.sample else None
        value = reading(frame, self.address, self.fine) if frame else None
        ref = reading(self.reference[2][idx], self.address, self.fine) if self.reference else None
        stamp = self.reference[1] if self.reference else None
        key = (self.address, self.fine, value, ref, stamp)
        if self.detail_key == key:
            return
        self.detail_key = key
        top, digits = (65535, 4) if self.fine else (255, 2)
        if value is not None:
            self.level.configure(text=f"{value}    0x{value:0{digits}X}    {percent(value, top)}", fg=LIVE)
            if self.fine:
                notes = [f"{kind}  {v}  0x{v:02X}  {100*v/255:.1f} %".replace(".", ",")
                         for kind, v in zip(("Gros", "Fin"), divmod(value, 256))]
                self.bytes.configure(text="    /    ".join(notes))
            else:
                self.bytes.configure(text="Un octet   ·   Renseigner Fin pour une paire 16 bits.")
        else:
            self.level.configure(text="—", fg=MUTED)
            self.bytes.configure(text="Lecture actuelle indisponible.")
        if ref is not None:
            delta = None if value is None else value-ref
            color = UP if delta and delta > 0 else DOWN if delta else MUTED
            text = f"Réf.   {ref}   0x{ref:0{digits}X}"
            self.baseline.configure(text=text+(f"     Δ {delta:+}" if delta is not None else ""), fg=color)
            self.recorded.configure(text=f"Référence au temps moteur {stamp} ms")
        else:
            self.baseline.configure(text="Aucune référence", fg=MUTED)
            self.recorded.configure(text="Capturer pour comparer tous les univers du mur.")

    def draw_graph(self):
        c = self.graph
        w, h = _size(c)
        top = 65535 if self.fine else 255
        idx = self.universes.index(self.universe)
        ref = reading(self.reference[2][idx], self.address, self.fine) if self.reference else None
        end = self.history[-1][0] if self.history else 0
        points = tuple((stamp-end, value, cut) for stamp, value, cut in self.history)
        key = w, h, top, ref, points, self.sample is None
        if key == self.graph_key:
            return
        self.graph_key = key
        c.delete("all")
        left, right, bottom = 10, w-10, h-19
        def y(value):
            return bottom-(bottom-6)*value/top
        for fraction in (0, .5, 1):
            height = y(top*fraction)
            c.create_line(left, height, right, height, fill=EDGE)
        for tick in range(11):
            x = left+(right-left)*tick/10
            c.create_line(x, 6, x, bottom, fill=EDGE if not tick % 5 else PANEL)
            if not tick % 5:
                c.create_text(x, h-8, text="0 s" if tick == 10 else f"−{10-tick} s", fill=MUTED,
                              anchor={0:"w", 5:"center", 10:"e"}[tick], font=("Helvetica", -11, "bold"))
        if ref is not None:
            c.create_line(left, y(ref), right, y(ref), fill=UP, dash=(5, 4), tags="baseline")
        if not points:
            self.graph_title.configure(text="Historique de l’adresse   ·   En attente", fg=MUTED)
            return
        values = [v for _, v, _ in points]
        mode = "Historique" if self.sample else "Historique figé"
        count = f"{len(points)} relevé{'s' if len(points) != 1 else ''}"
        self.graph_title.configure(text=f"{mode}   ·   {count}   ·   min {min(values)}    max {max(values)}",
                                   fg=INK if self.sample else MUTED)
        color = LIVE if self.sample else MUTED
        segments = []
        for offset, value, cut in points:
            x = right+(right-left)*offset/HISTORY_MS
            if cut or not segments:
                segments.append([])
            segments[-1].extend((x, y(value)))
        for coords in segments:
            if len(coords) > 2:
                c.create_line(*coords, fill=color, width=2, tags="trace")
            else:
                x, level = coords
                c.create_oval(x-2, level-2, x+2, level+2, fill=color, outline="", tags="trace")
        c.create_oval(right-3, y(values[-1])-3, right+3, y(values[-1])+3, fill=color, outline=INK)

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)

    def close(self, _=None, destroy=True):
        if self.closed:
            return
        self.closed = True
        for token in (self.timer, self.redraw):
            if token:
                self.win.after_cancel(token)
        self.timer = self.redraw = None
        if self.tap:
            self.tap.close()
            self.tap = None
        self.sample = self.last = self.reference = self.overview = self.mapping = None
        self.probe = self.marks = self.detail_key = self.strip_key = self.graph_key = None
        self.history.clear()
        self.panels = self.differences = ()
        if getattr(self.desk, "dmx_wall", None) is self:
            self.desk.dmx_wall = None
        if destroy:
            self.win.destroy()
