"""Banc local lumière et vidéo accessible depuis l'accueil sans ouvrir de spectacle."""
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog

if __package__:
    from . import av_sync as av
    from . import desk_chrome
    from .startup import (Action, BG, DEEP, DIM, EDGE, ERROR, FIELD, GOLD, INK, LIVE,
                          PANEL, desktop_metrics, field, font, label)
else:
    import av_sync as av
    import desk_chrome
    from startup import (Action, BG, DEEP, DIM, EDGE, ERROR, FIELD, GOLD, INK, LIVE,
                         PANEL, desktop_metrics, field, font, label)


NAMES = {"ARTNET": "Art-Net", "SACN": "sACN"}
KEYS = ("Départs appariés", "Médiane signée", "95e centile absolu", "Maximum absolu", "Fin − début")
IDLE = "Le test utilise uniquement cette machine. Il ne mesure ni l’écran ni les projecteurs."


def ms(value, signed=False):
    if value is None:
        return "—"
    prefix = "−" if value < 0 else "+" if signed and value else ""
    return (prefix+f"{abs(value)/1000:.3f} ms").replace(".", ",")


def seconds(number):
    return f"{number//60000:02d} min {number//1000%60:02d} s"


def incident(key):
    labels = {"acces_simultane": "Accès concurrents", "image_remplacee": "Images remplacées",
              "udp_indisponible": "UDP occupé", "image_perimee": "Images périmées",
              "passage_ignore": "Passages ignorés", "moteur_missed": "Périodes manquées",
              "moteur_lost": "Pertes moteur", "moteur_ui_drops": "Rejets de suivi"}
    if key in labels:
        return labels[key]
    source, _, reason = key.partition("_")
    note = {"emission": "émission", "source": "origine inattendue", "format": "format",
            "sequence": "discontinuité", "hors_plage": "hors plage", "doublon": "doublon",
            "ordre": "désordre", "lecture": "lecture", "absent": "manquant",
            "horloge": "datation", "dropped": "rejet", "errors": "erreurs"}.get(reason, reason)
    return source.upper()+" "+note


def _worker(engine, cfg, queue_out, cancel):
    # All Tk objects stay in the main thread, even when the window is closed.
    try:
        value = av.run(engine, cfg, queue_out.put, cancel)
    except av.Cancelled:
        value = None
    except (OSError, av.MeasurementError) as exc:
        value = str(exc) if isinstance(exc, av.MeasurementError) else "Moteur ou récepteur local indisponible."
    except Exception:
        value = "Mesure interrompue par une erreur interne."
    queue_out.put(value)


class Bench:
    def __init__(self, root, engine):
        self.engine = Path(engine)
        self.cancel = self.thread = self.timer = self.report = None
        self.closing = self.closed = self.choosing = False
        self.current, self.progress, self.selected = "ARTNET", None, 0
        desktop_metrics(root)
        win = self.win = tk.Toplevel(root, bg=BG, padx=21, pady=14)
        win.title("GrandFA   /   Synchronisation lumière et vidéo")
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w, h = max(904, min(1100, sw-64)), max(586, min(698, sh-98))
        win.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2-12)}")
        win.minsize(904, 586)
        desk_chrome.bind_close(win, self.close)
        win.bind("<Escape>", self.close)
        win.bind("<Destroy>", self._destroy, add="+")
        self.count = tk.StringVar(win, "60")
        self.period = tk.StringVar(win, "250")
        self._layout()
        self.select("ARTNET")
        self._reset()
        self.status(IDLE, DIM)

    def _layout(self):
        top = tk.Frame(self.win, bg=BG)
        top.pack(fill="x")
        self.back = Action(top, "Retour", self.close, width=108)
        self.back.pack(side="right")
        label(top, "SYNCHRONISATION    /    DIAGNOSTIC LOCAL", LIVE, 13, True).pack(anchor="w")
        label(top, "Départs lumière et vidéo", INK, 26, True).pack(anchor="w", pady=(2, 0))
        label(self.win, "Chaque repère envoie une cue OSC et change les deux premiers canaux DMX. "
              "Un écart positif indique que l’ordre vidéo arrive après la lumière.", DIM, 14,
              wraplength=850, height=2).pack(fill="x", pady=(6, 9))

        setup = tk.Frame(self.win, bg=PANEL, padx=11, pady=10)
        setup.pack(fill="x")
        protocols = tk.Frame(setup, bg=PANEL)
        protocols.pack(side="left", padx=(0, 18))
        label(protocols, "Protocole lumière", DIM, 13, True).pack(anchor="w", padx=3)
        self.protocols = {}
        for key, text in NAMES.items():
            action = Action(protocols, text, lambda k=key: self.select(k), width=104)
            action.pack(side="left", pady=(3, 0))
            self.protocols[key] = action
        self.entries = []
        self.launch = Action(setup, "Lancer la mesure", self.toggle, width=185, primary=True)
        self.launch.pack(side="right", anchor="s", padx=(10, 0))
        for title, variable in (("Repères  ·  2 à 4 096", self.count), ("Intervalle  ·  100 à 1 000 ms", self.period)):
            group = tk.Frame(setup, bg=PANEL)
            group.pack(side="left", fill="x", expand=True, padx=9)
            label(group, title, DIM, 13, True).pack(anchor="w")
            entry = field(group, variable)
            entry.pack(fill="x", pady=(6, 3), ipady=10)
            self.entries.append(entry)
        self.bar = tk.Canvas(self.win, bg=EDGE, height=4, width=1, highlightthickness=0, bd=0)
        self.bar.pack(fill="x", pady=(0, 12))
        self.bar.bind("<Configure>", self._progress)
        stats = tk.Frame(self.win, bg=BG)
        stats.pack(fill="x", pady=(0, 10))
        self.headings, self.values = [], []
        for i, title in enumerate(KEYS):
            stats.columnconfigure(i, weight=1, uniform="value")
            box = tk.Frame(stats, bg=BG)
            box.grid(row=0, column=i, sticky="ew", padx=4)
            heading = label(box, title, DIM, 13, True)
            heading.pack(anchor="w")
            value = label(box, "", INK, 19, True, width=1)
            value.pack(fill="x", pady=(3, 0))
            self.headings.append(heading)
            self.values.append(value)

        foot = tk.Frame(self.win, bg=BG)
        foot.pack(side="bottom", fill="x", pady=(8, 0))
        self.export = Action(foot, "Exporter le CSV", self.save, width=166)
        self.export.pack(side="right", padx=(10, 0))
        self.note = label(foot, "", DIM, 14, width=1, height=3, wraplength=652)
        self.note.pack(fill="x", expand=True)
        self.note.bind("<Configure>", lambda e: self.note.configure(wraplength=max(20, e.width-5)))
        self.detail = label(self.win, "", DIM, 14, width=1)
        self.detail.pack(side="bottom", fill="x", pady=(7, 0))
        self.caption = label(self.win, "", INK, 14, True, width=1)
        self.caption.pack(fill="x", pady=(1, 6))
        chart = self.chart = tk.Canvas(self.win, bg=DEEP, width=1, height=136, highlightthickness=1,
                                      highlightbackground=EDGE, highlightcolor=LIVE, bd=0, takefocus=True)
        chart.pack(fill="both", expand=True)
        chart.bind("<Configure>", self.draw)
        chart.bind("<Button-1>", self.pick)
        chart.bind("<B1-Motion>", self.pick)
        for key, step in (("Left", -1), ("Right", 1), ("Home", -av.LIMIT), ("End", av.LIMIT)):
            chart.bind("<"+key+">", lambda _, n=step: self.inspect(self.selected+n))

    def status(self, text, color=INK):
        self.note.configure(text=text, fg=color)

    def select(self, name):
        if self.thread is not None:
            return
        self.current = name
        for key, item in self.protocols.items():
            item.update_state(active=key == name)

    def _reset(self):
        self.export.update_state(enabled=False)
        self.report = self.progress = None
        self.caption.configure(text="Écart à la réception   ·   OSC moins DMX")
        self.detail.configure(text="Seuils du banc   ·   100 % des repères   /   95e centile < 50 ms   /   maximum < 100 ms   /   aucun incident")
        self._stats(KEYS, ("—",)*len(KEYS))
        self._progress()
        self.draw()

    def _stats(self, titles, texts):
        for heading, value, title, text in zip(self.headings, self.values, titles, texts):
            heading.configure(text=title)
            value.configure(text=text)

    def _progress(self, _event=None):
        self.bar.delete("all")
        fraction = (self.progress.done/self.progress.total if self.progress
                    else 1 if self.report else 0)
        self.bar.create_rectangle(0, 0, self.bar.winfo_width()*fraction, 4, outline="", fill=LIVE)

    def toggle(self):
        if self.closing or self.closed or self.choosing:
            return
        if self.thread:
            self.cancel.set()
            self.launch.update_state(title="Arrêt…", enabled=False)
            self.status("Arrêt de la mesure et fermeture des récepteurs locaux.", GOLD)
            return
        try:
            args = self.count.get().strip(), self.period.get().strip()
            if not all(v.isascii() and v.isdigit() and len(v) <= 4 for v in args):
                raise ValueError("Entre deux nombres entiers de quatre chiffres au maximum.")
            cfg = av.Settings(self.current, *map(int, args))
        except ValueError as exc:
            self.status(str(exc), ERROR)
            return
        self._reset()
        self.status("Préparation du spectacle de mesure…", LIVE)
        self.detail.configure(text=f"{NAMES[cfg.protocol]}    /    {cfg.count} repères espacés de {cfg.period} ms")
        self.cancel, self.replies = threading.Event(), queue.SimpleQueue()
        self.thread = threading.Thread(target=_worker, name="lanterne-banc-local",
                                       args=(self.engine, cfg, self.replies, self.cancel))
        try:
            self.thread.start()
        except RuntimeError:
            self.thread = None
            self.status("Impossible de démarrer la mesure.", ERROR)
            return
        self.launch.update_state(title="Arrêter", primary=False)
        self._lock(True)
        self.draw()
        self.timer = self.win.after(50, self.poll)

    def _lock(self, busy):
        for action in self.protocols.values():
            action.update_state(enabled=not busy)
        for entry in self.entries:
            entry.configure(state="disabled" if busy else "normal", disabledforeground=DIM, disabledbackground=FIELD)

    def poll(self):
        self.timer = None
        while not self.closed:
            try:
                item = self.replies.get_nowait()
            except queue.Empty:
                self.timer = self.win.after(50, self.poll)
                return
            if isinstance(item, av.Progress):
                if self.cancel.is_set():
                    continue
                self.progress = item
                self._progress()
                if item.stage == "Mesure":
                    self._stats(("OSC reçus", "DMX distincts", KEYS[0], "Dernier écart", "Temps restant"),
                                (item.video, item.light, item.matched, ms(item.latest_us, True),
                                 seconds(item.total-item.done+999)))
                    self.status("Mesure en cours sur les deux récepteurs locaux.", LIVE)
                else:
                    self.status(f"Préparation des repères   ·   {item.done} / {item.total}", LIVE)
                continue
            self.thread = None
            if self.closing:
                self.win.destroy()
                return
            self._lock(False)
            self.launch.update_state(title="Lancer la mesure", primary=True, enabled=True)
            self._reset()
            if isinstance(item, str):
                self.status(item, ERROR)
            elif self.cancel.is_set() or item is None:
                self.status("Mesure annulée. Les récepteurs sont fermés.", GOLD)
            else:
                self.present(item)
            return

    def present(self, report):
        cfg = report.settings
        self.report = report
        self.export.update_state(enabled=True)
        self._progress()
        self._stats(KEYS, (f"{report.matched} / {cfg.count}", ms(report.center, True),
                           *map(ms, report.bounds), ms(report.shift, True)))
        self.caption.configure(text=f"{NAMES[cfg.protocol]}   /   {cfg.period} ms   ·   "
                              "Écart OSC moins DMX   ·   Cliquer ou utiliser les flèches pour examiner un repère")
        if report.passed and report.timing:
            t = report.timing
            self.status(f"Seuils respectés en local   ·   {report.frames} trames lumière   ·   {seconds(report.measured_ms)}\n"
                        f"{t.taken} images prises en charge   ·   Âge maximal {ms(t.max_age_us)}", LIVE)
        elif report.passed:
            self.status(f"Seuils respectés en local   ·   {report.frames} trames lumière   ·   "
                        f"{seconds(report.measured_ms)}\n{IDLE}", LIVE)
        elif report.faults:
            problems = "   ·   ".join(f"{incident(k)}   {n}" for k, n in report.faults)
            renders = report.render
            summary = ""
            if renders and renders.missed:
                summary = (f"\nPériodes sautées après attente {renders.after_wait}   ·   "
                           f"commande {renders.after_command}   ·   rendu {renders.after_frame}")
            limit = 92 if summary else 155
            self.status("Mesure non validée. "+problems[:limit]+("…" if len(problems)>limit else "")+summary,
                        ERROR)
        else:
            self.status("Seuil dépassé. Le 95e centile doit rester sous 50 ms et le maximum sous 100 ms.", ERROR)
        self.inspect(next((i for i,r in enumerate(report.rows) if r.delta is None),
                          max(range(len(report.rows)), key=lambda i: abs(report.rows[i].delta or 0))))

    def inspect(self, index):
        if self.report is None:
            return
        self.selected = max(0, min(index, len(self.report.rows)-1))
        row = self.report.rows[self.selected]
        def stamp(value):
            return "absent" if value is None else ms(av._us(value))
        self.detail.configure(text=f"Repère {row.number}    /    prévu à {row.at_ms} ms    ·    "
                              f"OSC   {stamp(row.video_ns)}    ·    DMX   {stamp(row.light_ns)}    ·    "
                              f"Écart   {ms(row.delta, True)}")
        self.draw()

    def pick(self, event):
        if self.report:
            self.chart.focus_set()
            size = max(1, self.chart.winfo_width()-97)
            self.inspect(round((event.x-75)/size*(len(self.report.rows)-1)))

    def draw(self, _event=None):
        c = self.chart
        c.delete("all")
        w, h = max(100, c.winfo_width()), max(80, c.winfo_height())
        left, right = 75, w-22
        mid, span = h/2, h/2-22
        if self.report is None:
            for y in (mid-span, mid+span):
                c.create_line(24, y, w-24, y, fill=EDGE)
            c.create_text(w/2, mid, fill=DIM, font=font(15), text=(
                "Réception en cours. Le tracé sera disponible à la fin de la mesure."
                if self.thread else "Le graphique montrera l’écart pour chaque repère."))
            return
        rows = self.report.rows
        peak = max(1000, self.report.bounds[1] or 0)
        scale = next((n for p in range(3, 10) for m in (1, 2, 5) if (n := m*10**p) >= peak), peak)
        for y, text in ((mid-span, f"+{scale//1000} ms"), (mid, "0"), (mid+span, f"−{scale//1000} ms")):
            c.create_line(left, y, right, y, fill=EDGE if y != mid else "#456164")
            c.create_text(left-9, y, anchor="e", fill=DIM, text=text, font=font(12))
        # Preserve the extrema of every group of samples landing in one pixel.
        columns = {}
        step = (right-left)/(len(rows)-1)
        for i, row in enumerate(rows):
            group = columns.setdefault(round(left+i*step), [])
            group.append(row.delta)
        line = []
        for x, group in columns.items():
            if None in group:
                if len(line) > 2:
                    c.create_line(*line, fill=LIVE)
                line.clear()
                c.create_line(x, mid-span, x, mid+span, fill=ERROR, dash=(3, 3))
                group = [n for n in group if n is not None]
                if not group:
                    continue
            y = mid-span*group[0]/scale
            line.extend((x, y))
            worst = max(map(abs, group))
            color = ERROR if worst >= av.MAX_US else GOLD if worst >= av.P95_US else LIVE
            if len(group) > 1:
                c.create_line(x, mid-span*min(group)/scale+1, x, mid-span*max(group)/scale-1, fill=color)
            elif len(rows) < 220 or color != LIVE:
                c.create_oval(x-2, y-2, x+2, y+2, fill=color, outline="")
        if len(line) > 2:
            c.create_line(*line, fill=LIVE)
        x = left+self.selected*step
        c.create_line(x, 8, x, h-8, fill=GOLD)
        selected = rows[self.selected].delta
        if selected is not None:
            y = mid-span*selected/scale
            c.create_oval(x-4, y-4, x+4, y+4, fill=DEEP, outline=GOLD, width=2)

    def save(self):
        if self.choosing or self.report is None or self.closed:
            return
        self.choosing = True
        try:
            name = filedialog.asksaveasfilename(
                parent=self.win, title="Nouvelle mesure CSV", defaultextension=".csv",
                initialfile="Lanterne-"+NAMES[self.report.settings.protocol]+".csv",
                filetypes=[("Mesure CSV", "*.csv")])
            if name and not self.closed:
                self.report.write(name)
                self.status("Mesure exportée." if self.report.passed else "Mesure non validée exportée avec son bilan.",
                            LIVE if self.report.passed else GOLD)
        except FileExistsError:
            self.status("Ce fichier existe déjà. Choisis un autre nom.", GOLD)
        except (OSError, tk.TclError):
            if not self.closed:
                self.status("Impossible d’exporter la mesure.", ERROR)
        finally:
            self.choosing = False

    def close(self, _event=None):
        if self.closed or self.closing or self.choosing:
            return
        if self.thread:
            self.toggle()
            self.closing = True
            self.back.update_state(enabled=False)
        else:
            self.win.destroy()

    def _destroy(self, e):
        if e.widget != self.win or self.closed:
            return
        self.closed = True
        if self.cancel:
            self.cancel.set()
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None


def show(root, engine):
    bench = Bench(root, engine)
    root.wait_window(bench.win)
