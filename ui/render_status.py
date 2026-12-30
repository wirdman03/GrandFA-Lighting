"""Cadence du moteur, lecture privée sans contrôle des sorties physiques."""
from itertools import count
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import render_meter as meter
    from .appearance import ACCENT, BACKGROUND, FIELD, PANEL, SUBTLE, TEXT
    from .gridview import ERROR, GOLD, LIVE
else:
    import render_meter as meter
    from appearance import ACCENT, BACKGROUND, FIELD, PANEL, SUBTLE, TEXT
    from gridview import ERROR, GOLD, LIVE

TICKETS = count(7_400_000_000_000_000_000)
FRESH = 8.
TIMEOUT = 3.
INTERVAL = 1.
FOLLOW = 60.


def route(desk, message):
    match = meter.PRIVATE.match(message)
    if not match:
        return False
    panel = getattr(desk, "render_status", None)
    if panel is not None:
        panel.receive(message, match[2])
    return True


def elapsed(us, detail=False):
    sec, part = divmod(us, 1_000_000)
    minutes, seconds = divmod(sec, 60)
    hours, minute = divmod(minutes, 60)
    stamp = f"{hours:02}:{minute:02}:{seconds:02}"
    return stamp + f",{part//1000:03}" if detail else stamp


def ms(us):
    return f"{us//1000},{us%1000:03}"


def digits(number):
    return f"{number:,}".replace(",", "\u202f")


def label(parent, text, color=SUBTLE, size=13, bold=False, **kwargs):
    return tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w",
                    font=("Helvetica", -size, "bold" if bold else "normal"), **kwargs)


class RenderStatus:
    def __init__(self, desk):
        self.desk = desk
        self.closed = False
        self.pending = self.timer = self.mark = self.sample = self.received = None
        self.process = self.monitor = self.directory = None
        self.pages = self.page_end = None
        self.until = self.due = self.sent = 0.
        self.problem = ""
        self.last_display = None
        w = self.win = tk.Toplevel(desk.root, bg=BACKGROUND, padx=14, pady=12)
        w.title("GrandFA   /   Cadence du moteur")
        w.geometry("894x558")
        w.minsize(695, 475)
        w.columnconfigure(0, weight=1)
        w.rowconfigure(5, weight=1)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Unmap>", self.hidden, add="+")
        w.bind("<Escape>", lambda _: self.close())
        w.bind("<F5>", lambda _: self.read())
        w.bind("<Alt-Left>", lambda _: self.browse(True))
        w.bind("<Alt-Right>", lambda _: self.browse(False))
        top = tk.Frame(w, bg=BACKGROUND)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 9))
        self.title = label(top, "Cadence du moteur", TEXT, 21, True)
        self.title.pack(side="left")
        self.read_button = ttk.Button(top, text="Relire   F5", command=self.read)
        self.read_button.pack(side="right", ipady=4)
        self.track_button = ttk.Button(top, text="Suivre 60 s", command=self.toggle)
        self.track_button.pack(side="right", padx=6, ipady=4)
        self.mark_button = ttk.Button(top, text="Poser un repère", command=self.pin)
        self.mark_button.pack(side="right", ipady=4)

        head = tk.Frame(w, bg=PANEL)
        head.grid(row=1, column=0, sticky="ew")
        self.origin = label(head, "", TEXT, 13, True, padx=10, pady=7)
        self.origin.pack(side="left")
        self.age = label(head, "", ACCENT, 13, False, padx=10)
        self.age.pack(side="right")

        strip = tk.Frame(w, bg=PANEL)
        strip.grid(row=2, column=0, sticky="ew", pady=(2, 0))
        self.numbers = []
        titles = ("Images calculées", "Périodes sautées", "Pertes du témoin", "Rejets d’affichage")
        for i, text in enumerate(titles):
            strip.columnconfigure(i, weight=1, uniform="meter")
            box = tk.Frame(strip, bg=FIELD, padx=10, pady=7)
            box.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 1, 0))
            label(box, text, size=13).pack(fill="x")
            number = label(box, "—", TEXT, 24, True)
            number.pack(fill="x")
            self.numbers.append(number)
        info = tk.Frame(w, bg=FIELD, padx=10, pady=5)
        info.grid(row=3, column=0, sticky="ew", pady=(1, 7))
        self.breakdown = label(info, "")
        self.breakdown.pack(fill="x")
        self.witness = label(info, "")
        self.witness.pack(fill="x")

        section = tk.Frame(w, bg=BACKGROUND)
        section.grid(row=4, column=0, sticky="ew", pady=(3, 6))
        self.caption = label(section, "Derniers incidents", TEXT, 14, True)
        self.caption.pack(side="left")
        self.timing = label(section, "")
        self.timing.pack(side="right")

        area = tk.Frame(w, bg=FIELD)
        area.grid(row=5, column=0, sticky="nsew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        columns = ("id", "when", "after", "late", "spacing", "overdue", "skipped")
        table = self.table = ttk.Treeview(area, show="headings", height=8, columns=columns, selectmode="browse")
        table.grid(row=0, column=0, sticky="nsew")
        for col, width, title in zip(columns, (43, 121, 94, 100, 86, 102, 61),
                 ("Nº", "Horloge moteur", "Après", "Retard (ms)", "Garde (ms)", "Au-delà (ms)", "Sauts")):
            anchor = "center" if col == "after" else "e"
            table.column(col, minwidth=width, width=width, anchor=anchor)
            table.heading(col, text=title, anchor=anchor)
        table.tag_configure("old", foreground=SUBTLE)
        table.tag_configure("issue", foreground=GOLD)
        ybar = ttk.Scrollbar(area, orient="vertical", command=table.yview)
        ybar.grid(row=0, column=1, sticky="ns")
        xbar = ttk.Scrollbar(area, orient="horizontal", command=table.xview)
        xbar.grid(row=1, column=0, sticky="ew")
        table.configure(xscrollcommand=lambda a, b: self.scroll(xbar, a, b),
                        yscrollcommand=lambda a, b: self.scroll(ybar, a, b))
        table.bind("<<TreeviewSelect>>", self.explain)
        self.empty = label(area, "Lecture…", SUBTLE, 14)
        self.empty.place(relx=.5, rely=.56, anchor="center")
        foot = tk.Frame(w, bg=BACKGROUND)
        foot.grid(row=6, column=0, sticky="ew", pady=(5, 0))
        foot.columnconfigure(0, weight=1)
        self.detail = label(foot, "", TEXT, 13, False, padx=4, pady=5)
        self.detail.grid(row=0, column=0, sticky="ew")
        self.older = ttk.Button(foot, text="Plus anciens", width=-1, command=lambda: self.browse(True))
        self.newer = ttk.Button(foot, text="Plus récents", width=-1, command=lambda: self.browse(False))
        label(w, "Les pertes du témoin concernent la boucle locale. Les sorties réseau et USB ont leurs propres compteurs.",
              size=12, padx=4).grid(row=7, column=0, sticky="ew")
        self.draw()
        self.read()
        self.tick()

    def scroll(self, bar, a, b):
        if self.closed:
            return
        bar.set(a, b)
        if float(a) == 0 and float(b) == 1:
            bar.grid_remove()
        else:
            bar.grid()

    def connected(self):
        return not (self.closed or self.desk.closing or self.desk.lost)

    def same(self):
        return (self.connected() and self.process is getattr(self.desk, "proc", None)
                and self.monitor is getattr(self.desk, "monitor", None)
                and self.directory == getattr(self.desk, "directory", None))

    def fresh(self, now):
        return self.received is not None and now - self.received < FRESH

    def controls(self, now):
        if self.closed:
            return
        can = self.connected()
        mark = can and not self.pending and (self.mark is not None or self.fresh(now))
        if self.problem:
            text, ink = self.problem, ERROR
        elif self.pending:
            text, ink = "Lecture…", ACCENT
        elif self.received is not None:
            age = int(max(now - self.received, 0))
            if age >= FRESH:
                text, ink = f"Ancien relevé   ·   {age} s", GOLD
            elif self.until:
                text, ink = f"Suivi   ·   {int(max(0, self.until-now)+.99)} s restantes", LIVE
            else:
                text, ink = f"Relevé il y a {age} s", TEXT
        else:
            text, ink = "Relire avec F5", SUBTLE
        ready = can and not self.pending and not self.problem and self.pages is not None
        older = ready and self.pages.older is not None
        newer = ready and self.pages.newer is not None
        key = (can, bool(self.pending), bool(self.until), mark, bool(self.mark),
               text, ink, older, newer, self.page_end)
        if self.last_display == key:
            return
        self.last_display = key
        self.read_button.configure(state="normal" if can and not self.pending else "disabled")
        self.older.configure(state="normal" if older else "disabled")
        self.newer.configure(state="normal" if newer else "disabled")
        self.track_button.configure(state="normal" if can and self.page_end is None else "disabled",
                                    text="Arrêter le suivi" if self.until else "Suivre 60 s")
        self.mark_button.configure(state="normal" if mark else "disabled",
                                   text="Retirer le repère" if self.mark else "Poser un repère")
        self.age.configure(text=text, fg=ink)

    def read(self):
        if self.closed or self.pending is not None:
            return
        if not self.connected():
            self.invalidate("Moteur déconnecté")
            return
        if self.sample and not self.same():
            self.invalidate("Moteur remplacé")
        self.process = getattr(self.desk, "proc", None)
        self.monitor = getattr(self.desk, "monitor", None)
        self.directory = getattr(self.desk, "directory", None)
        self.problem = ""
        self.pending = str(next(TICKETS))
        self.sent = time.monotonic()
        self.due = self.sent + INTERVAL
        self.controls(self.sent)
        if self.desk.dispatch("CADENCE STATUS " + self.pending) is False:
            self.invalidate("Lecture interrompue")

    def browse(self, older):
        """One navigation per gesture. The current STATUS remains the reference."""
        if self.closed or self.pending or self.problem or not self.pages:
            return
        if not self.same():
            self.invalidate("Liaison remplacée")
            return
        end = self.pages.older if older else self.pages.newer
        if end is None:
            return
        self.stop()
        if end == self.sample.episodes:
            self.pages = self.pages.first()
            self.draw()
            self.controls(time.monotonic())
            return
        self.page_end = end
        tag = self.pending = str(next(TICKETS))
        self.sent = time.monotonic()
        self.controls(self.sent)
        if self.desk.dispatch(f"CADENCE PAGE {tag} {end}") is False and self.pending == tag:
            if self.same():
                self.page_error("Lecture interrompue")
            else:
                self.invalidate("Liaison remplacée")

    def page_error(self, reason):
        """Return to the original eight rows without refreshing their age."""
        self.pending = self.page_end = None
        self.pages = self.pages.first()
        self.problem = reason + " · relevé initial · F5"
        self.draw()
        self.controls(time.monotonic())

    def receive_page(self, message, now):
        if message.startswith("ERR"):
            self.page_error("Page indisponible")
            return
        try:
            self.pages = meter.parse_page(message, self.pending, self.page_end, self.pages)
        except ValueError:
            self.page_error("Page incohérente")
            return
        self.pending = self.page_end = None
        self.draw()
        self.controls(now)

    def toggle(self):
        if self.closed or self.page_end is not None:
            return
        if (self.pending or self.sample) and not self.same():
            self.invalidate("Liaison remplacée")
            return
        if self.until:
            self.stop()
        elif self.connected():
            now = time.monotonic()
            if self.pages and self.pages.newer is not None:
                self.pages = self.pages.first()
                self.draw()
            self.until = now + FOLLOW
            if not self.pending and now >= self.due:
                self.read()
        self.controls(time.monotonic())

    def stop(self):
        self.until = 0.

    def pin(self):
        if self.closed or self.pending:
            return
        now = time.monotonic()
        if not self.same():
            self.invalidate("Liaison remplacée")
            return
        if self.mark:
            self.mark = None
        elif self.fresh(now):
            self.mark = self.sample
        self.draw()
        self.controls(now)

    def invalidate(self, message):
        if self.closed:
            return
        self.stop()
        self.pending = self.mark = self.sample = self.received = None
        self.process = self.monitor = self.directory = None
        self.pages = self.page_end = None
        self.problem = message
        self.draw()
        self.controls(time.monotonic())

    def receive(self, message, tag):
        if self.closed or self.pending != tag:
            return
        now = time.monotonic()
        if not self.same():
            self.invalidate("Liaison remplacée")
        elif now >= self.sent + TIMEOUT:
            self.timeout("Lecture trop tardive")
        elif (self.page_end is not None) != message.startswith(("OK CADENCE PAGE ", "ERR CADENCE PAGE ")):
            return
        elif self.page_end is not None:
            self.receive_page(message, now)
        elif message.startswith("ERR"):
            self.invalidate("Lecture refusée par le moteur")
        else:
            try:
                sample = meter.parse(message, tag, self.sample)
                if self.pages and sample.episodes < self.pages.total:
                    raise ValueError
            except ValueError:
                self.invalidate("Relevé incohérent")
                return
            self.sample = sample
            self.pages = meter.History.initial(sample)
            self.pending = None
            self.received = now
            self.draw()
            self.controls(now)

    def timeout(self, reason):
        if self.page_end is not None:
            self.page_error(reason)
        else:
            self.invalidate(reason)

    def tick(self):
        self.timer = None
        if self.closed:
            return
        now = time.monotonic()
        if (self.pending or self.sample) and not self.same():
            self.invalidate("Moteur déconnecté" if not self.connected() else "Liaison remplacée")
        elif self.pending and now >= self.sent + TIMEOUT:
            self.timeout("Sans réponse du moteur")
        elif self.until:
            if now >= self.until or not self.win.winfo_viewable():
                self.stop()
            elif not self.pending and now >= self.due:
                self.read()
        self.controls(now)
        self.timer = self.win.after(200, self.tick)

    def hidden(self, event):
        if not self.closed and event.widget is self.win:
            self.stop()
            self.pending = self.page_end = None
            self.controls(time.monotonic())

    def draw(self):
        s, ref = self.sample, self.mark
        if s and s.episodes > meter.LIMIT:
            self.older.grid(row=0, column=1, padx=3)
            self.newer.grid(row=0, column=2)
            # Leave space for both native buttons at the minimum window width.
            available = 695 - 28 - 18 - self.older.winfo_reqwidth() - self.newer.winfo_reqwidth()
            self.detail.configure(wraplength=max(150, available))
        else:
            self.older.grid_remove()
            self.newer.grid_remove()
            self.detail.configure(wraplength=0)
        if s is None:
            self.origin.configure(text="Mesures locales   ·   40 Hz")
            for number in self.numbers:
                number.configure(text="—", fg=TEXT)
            self.breakdown.configure(text="Dernière phase avant un saut   ·   —")
            self.witness.configure(text="Boucle locale   ·   —")
            self.caption.configure(text="Derniers incidents")
            self.timing.configure(text="")
        else:
            def delta(key):
                return getattr(s, key) - (getattr(ref, key) if ref else 0)
            if ref:
                origin = f"Depuis le repère à {elapsed(ref.at_us, True)}   ·   +{elapsed(s.at_us - ref.at_us, True)}"
            else:
                origin = f"Depuis le démarrage   ·   {elapsed(s.at_us, True)}   ·   40 Hz"
            self.origin.configure(text=origin)
            for i, key in enumerate(("ticks", "missed", "lost", "ui_drops")):
                n = delta(key)
                color = TEXT if not i else (ERROR if n else LIVE)
                size = 24 if n < 100_000_000 else 17 if n < 10**13 else 11
                self.numbers[i].configure(text=digits(n), fg=color, font=("Helvetica", -size, "bold"))
            self.breakdown.configure(text=(
                f"Sauts après attente   {digits(delta('wait'))}     ·     commande   {digits(delta('command'))}"
                f"     ·     image   {digits(delta('frame'))}          dont {digits(delta('gate_skipped'))} au-delà de la garde"))
            self.witness.configure(text=(
                f"Boucle locale   {digits(delta('packets'))} paquets reçus     ·     pertes en file   {digits(delta('queue_lost'))}"
                f"     ·     pertes UDP   {digits(delta('udp_lost'))}"))
            n = s.episodes
            caption = f"Incidents   ·   {len(s.recent)} sur {digits(n)}" if n else "Derniers incidents"
            if self.pages.end != n:
                end = self.pages.end
                span = f"{digits(max(1, end - meter.LIMIT + 1))}–{digits(end)}" if end > 1 else "1"
                caption = f"Nº {span} sur {digits(n)}"
            self.caption.configure(text=caption)
            self.timing.configure(text=f"Moteur depuis le départ    P99 ≤ {ms(s.p99_us)} ms    ·    Pic {ms(s.peak_us)} ms",
                                  fg=GOLD if s.p99_us > 5000 else SUBTLE)
        latest = () if s is None else self.pages.recent
        identities = tuple(str(self.pages.end - i) for i in range(len(latest)))
        selected = self.table.selection()
        keep = selected and selected[0] in identities
        for item in self.table.get_children():
            if item not in identities:
                self.table.delete(item)
        for i, (key, event) in enumerate(zip(identities, latest)):
            old = ref and int(key) <= ref.episodes
            values = (key, elapsed(event.at, True), meter.PHASES[event.phase], ms(event.late),
                      ms(event.spacing), ms(event.overdue), event.skipped)
            style = ("old" if old else "issue",)
            if self.table.exists(key):
                self.table.item(key, values=values, tags=style)
                if self.table.index(key) != i:
                    self.table.move(key, "", i)
            else:
                self.table.insert("", i, iid=key, values=values, tags=style)
        if latest:
            self.empty.place_forget()
            if not keep:
                self.table.selection_set(identities[0])
                self.table.focus(identities[0])
                self.table.see(identities[0])
        else:
            self.empty.configure(text="Aucune période sautée" if s else "Pas de relevé")
            self.empty.place(relx=.5, rely=.56, anchor="center")
        self.explain()

    def explain(self, _event=None):
        if self.closed:
            return
        selected = self.table.selection()
        if self.sample is None:
            text = "Une lecture est nécessaire pour afficher les incidents."
        elif selected and selected[0].isdigit() and self.table.exists(selected[0]):
            ident = int(selected[0])
            e = self.pages.recent[self.pages.end - ident]
            before = self.mark and ident <= self.mark.episodes
            prefix = "" if not self.mark else "Avant le repère   ·   " if before else "Depuis le repère   ·   "
            text = (f"{prefix}Nº {ident}   ·   {e.skipped} période{'s' if e.skipped > 1 else ''} de 25 ms"
                    f"   ·   Retard hors garde    {ms(e.overdue)} ms")
            if self.pages.end > meter.LIMIT and self.pages.older is None:
                text += f"   ·   Limite des {meter.CAPACITY} derniers incidents"
        else:
            text = "La colonne « Après » indique l’opération précédente sans établir la cause du retard."
        self.detail.configure(text=text)

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        self.stop()
        self.pending = self.mark = self.sample = self.received = None
        self.process = self.monitor = self.directory = None
        self.pages = self.page_end = None
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        if getattr(self.desk, "render_status", None) is self:
            self.desk.render_status = None
        if destroy:
            self.win.destroy()
