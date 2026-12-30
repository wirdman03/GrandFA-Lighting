"""Relecture demandée par l’opérateur. Ce panneau n’émet aucune commande de conduite."""
from dataclasses import replace
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import mapper_feedback as fb
    from .mapper_link import WORKER
    from .gridview import BG, PANEL, DIM, ERROR, GOLD, INK, LIVE, _button, _label, _row, watch_write
else:
    import mapper_feedback as fb
    from mapper_link import WORKER
    from gridview import BG, PANEL, DIM, ERROR, GOLD, INK, LIVE, _button, _label, _row, watch_write


VALUES = (("N°", 42), ("Chemin", 290), ("Dans la cue", 140), ("Observé", 140), ("Résultat", 205))
EVENTS = (("N°", 42), ("Temps du suivi", 140), ("Écarts · lignes", 304), ("Retours · lignes", 304))


def lines(indices):
    return ", ".join(map(str, indices)) or "—"


def seconds(elapsed):
    return f"{elapsed:.1f} s".replace(".", ",")


def display(value):
    if value is None:
        return "—"
    if type(value) is bool:
        return "Vrai" if value else "Faux"
    if isinstance(value, float):
        return format(value, ".9g")
    if isinstance(value, tuple):
        return "(" + ", ".join(display(v) for v in value) + ")"
    return repr(value)


def clip(text, limit):
    return text if len(text) <= limit else text[:limit-1] + "…"


def arguments(panel, *, continuing=False):
    panel._guard()
    bridge = panel.bridge
    # An ARMED gateway polls its status every two seconds. A pending read
    # should not clear the previous observation before anything changes.
    if (bridge.pending or bridge.expected or (bridge.tag and not continuing)
            or not getattr(bridge, "_read_authorized", bridge._authorized)()):
        raise ValueError("Confirmer la destination OSCQuery et attendre la réponse du moteur.")
    return (panel.snapshot, panel._catalog(), bridge.state, bridge.bound,
            bridge.authorized_generation, bridge.read_at)


class Review:
    def __init__(self, panel, *, on_activity=None):
        self.panel = panel
        self.on_activity = on_activity
        self.job = self.report = self.timer = None
        self.watch = self.summary = self.origin = None
        self.last_tick = self.earliest = 0.
        self.in_history = self.can_watch = False
        self.closed = False
        self.latest = {}
        self.win = tk.Toplevel(panel.win, bg=BG, padx=14, pady=12)
        self.win.title("GrandFA   /   MadMapper · lecture des paramètres")
        self.win.minsize(780, 492)
        self.win.geometry("964x596")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        self.win.bind("<Destroy>", self._destroyed, add="+")
        self.win.bind("<Unmap>", self._hidden, add="+")
        self.parents = {w: w.bind("<Unmap>", self._hidden, add="+")
                        for w in (panel.win, getattr(panel.bridge, "win", None)) if w}
        self.address_vars = tuple(field for name in ("http_ip", "http_port", "udp_ip", "udp_port", "mode")
                                  if isinstance(field := getattr(panel.bridge, name, None), tk.Variable))
        self.address = tuple(field.get() for field in self.address_vars)
        for field in self.address_vars:
            watch_write(self.win, field, self._target_changed)
        head = _row(self.win)
        _label(head, "Retour OSCQuery", size=17).pack(side="left")
        self.title = _label(head, color=DIM, anchor="w", width=1)
        self.title.pack(side="left", padx=14, expand=True, fill="x")
        self.repeat = _button(head, "Relire maintenant", self.read)
        self.note = _label(self.win, color=GOLD, size=-14, wraplength=730, justify="left", anchor="w", height=2)
        self.note.pack(fill="x")
        summary = _row(self.win)
        self.counts = _label(summary, color=DIM)
        self.counts.pack(side="left")
        self.age = _label(summary, color=DIM)
        self.age.pack(side="right")
        bottom = _row(self.win)
        bottom.pack_configure(side="bottom")
        self.filter = _button(bottom, "Masquer les concordances", self.toggle)
        self.only_problems = False
        self.history_button = _button(bottom, "Historique", self.toggle_history)
        self.watch_button = _button(bottom, "Suivre 60 s", self.toggle_watch)
        for control in (self.filter, self.history_button, self.watch_button):
            control.state(["disabled"])
        _button(bottom, "Fermer", self.close).pack_configure(side="right")
        details = tk.Frame(self.win, bg=PANEL)
        details.pack(side="bottom", fill="x", pady=(8, 2))
        # Read-only fields keep the complete path and long values selectable.
        details.columnconfigure(1, weight=1)
        self.detail, self.captions = [], []
        for line, title in enumerate(("Chemin", "Dans la cue", "Observé")):
            caption = _label(details, title, DIM, 12)
            caption.grid(row=line, column=0, sticky="w", padx=7)
            self.captions.append(caption)
            text = tk.StringVar(self.win)
            item = ttk.Entry(details, width=30, textvariable=text, state="readonly", exportselection=False)
            item.grid(row=line, column=1, sticky="ew", padx=6, pady=2)
            self.detail.append((text, item))
        self.reason = _label(details, color=DIM, size=12, anchor="w", justify="left",
                             height=2, wraplength=720)
        self.reason.grid(row=3, column=0, columnspan=2, sticky="ew", padx=7)
        box = tk.Frame(self.win, bg=PANEL)
        box.pack(fill="both", expand=True)
        ttk.Style(self.win).configure("Review.Treeview", font=("Helvetica", 13), rowheight=30)
        self.table = ttk.Treeview(box, columns=[k for k, _ in VALUES], show="headings", selectmode="browse",
                                  height=5, style="Review.Treeview")
        self._columns()
        for name, color in (("ok", LIVE), ("diff", GOLD), ("unknown", DIM), ("invalid", ERROR)):
            self.table.tag_configure(name, foreground=color, background=PANEL)
        bar = ttk.Scrollbar(box, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.inspect)

    def _columns(self):
        columns = EVENTS if self.in_history else VALUES
        self.table.configure(displaycolumns=tuple(range(len(columns))))
        for index, (title, width) in enumerate(columns):
            self.table.heading(index, text=title)
            self.table.column(index, width=width, minwidth=36, anchor="center" if index == 0 else "w")
        labels = ("Relevé", "En écart", "Retour") if self.in_history else ("Chemin", "Dans la cue", "Observé")
        for caption, title in zip(self.captions, labels):
            caption.configure(text=title)

    def _details(self, path="", expected="", observed="", reason=""):
        for (label, entry), text in zip(self.detail, (path, expected, observed)):
            entry.selection_clear()
            label.set(text)
            entry.xview_moveto(0)
        self.reason.configure(text=reason)

    def inspect(self, _event=None):
        selection = self.table.selection()
        item = self.latest.get(selection[0]) if selection else None
        if item is None:
            self._details("")
            return
        if isinstance(item, fb.Change):
            stamp = f"N° {item.number}   ·   {seconds(item.seconds)}" if item.number else "Référence au départ"
            self._details(stamp, lines(item.gaps), lines(item.returns),
                          "Numéros des lignes qui changent d’état. Les huit derniers changements sont conservés.")
            return
        b = item.binding
        self._details(b.path, display(b.value), display(item.observed),
                      item.reason or fb.LABELS[item.state])

    def _draw(self):
        selected = self.table.selection()
        self.table.delete(*self.table.get_children())
        self.latest.clear()
        if self.in_history and self.summary:
            for event in reversed(self.summary.history):
                key = f"event{event.number}"
                self.latest[key] = event
                self.table.insert("", "end", iid=key, tags=("diff" if event.gaps else "ok",),
                                  values=(event.number, seconds(event.seconds) if event.number else "Départ",
                                          lines(event.gaps), lines(event.returns)))
        elif self.report is not None:
            for item in self.report.rows:
                if self.only_problems and item.state == "MATCH":
                    continue
                b = item.binding
                key = str(b.index)
                self.latest[key] = item
                color = {"MATCH": "ok", "DIFFERENT": "diff", "HOST": "invalid",
                         "CHANGED": "invalid"}.get(item.state, "unknown")
                self.table.insert("", "end", iid=key, tags=(color,),
                                  values=(key, clip(b.path, 52), clip(display(b.value), 27),
                                          clip(display(item.observed), 27), fb.LABELS[item.state]))
        if self.latest:
            key = selected[0] if selected and selected[0] in self.latest else next(iter(self.latest))
            self.table.selection_set(key)
            self.table.focus(key)
            self.table.see(key)
        self.inspect()

    def toggle(self):
        if not self.report or self.in_history:
            return
        self.only_problems = not self.only_problems
        self.filter.configure(text="Toutes les lignes" if self.only_problems else "Masquer les concordances")
        self._draw()

    def toggle_history(self):
        if self.closed or not self.summary or not self.summary.history:
            return
        self.in_history = not self.in_history
        self._columns()
        self._controls()
        self._draw()

    def _controls(self):
        n = len(self.summary.history) if self.summary else 0
        self.history_button.configure(text="Valeurs" if self.in_history else f"Historique · {n}")
        self.history_button.state(["!disabled" if n else "disabled"])
        self.filter.state(["!disabled" if self.report and not self.in_history else "disabled"])
        self.repeat.state(["disabled" if self.job or self.watch else "!disabled"])
        self.watch_button.configure(text="Arrêter" if self.watch else "Suivre 60 s")
        self.watch_button.state(["!disabled" if self.watch or self.can_watch else "disabled"])

    def _set_job(self, job):
        self.job = job
        if self.on_activity and not self.panel.closed:
            self.on_activity()

    def _cancel_job(self):
        if not self.job:
            return False
        alarm = self.job.cancel()
        added = getattr(self.job, "cancelled_paths", ())
        self._set_job(None)
        # La cue peut changer pendant que la réponse attend Tk. Une alerte
        # concerne tout le catalogue de départ, jamais une autre session.
        bridge = self.panel.bridge
        block = getattr(bridge, "block_catalog", None)
        if not (alarm or added) or not block or not self.origin:
            return False
        _, source, proc, serial = self.origin
        if (source is not bridge.catalog or proc is not self.panel.desk.proc
                or serial != bridge.serial or not bridge.current_session()):
            return False
        if alarm:
            block()
            return True
        bridge.note_added_paths(added)
        return False

    def _target_changed(self, *_):
        current = tuple(field.get() for field in self.address_vars)
        if not self.closed and current != self.address and (self.job or self.report):
            self._clear("Destination modifiée. Relire la cue et vérifier la cible.")
        self.address = current

    def _cancel_timer(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None

    def _clear(self, reason):
        self._cancel_timer()
        self._cancel_job()
        self.watch = self.summary = self.report = self.origin = None
        self.can_watch = False
        if self.in_history:
            self.in_history = False
            self._columns()
        self.note.configure(text=reason, fg=GOLD)
        self.title.configure(text="")
        self.counts.configure(text="")
        self.age.configure(text="")
        self._controls()
        self._draw()

    def _context(self, *, continuing=False):
        args = arguments(self.panel, continuing=continuing)
        # Les métadonnées et l’heure peuvent être identiques après une
        # relecture. L’origine du relevé doit rester celle du geste initial.
        bridge = self.panel.bridge
        proc = getattr(getattr(self.panel, "desk", None), "proc", None)
        serial = getattr(bridge, "serial", None)
        if self.origin is None:
            self.origin = args[0], args[1], proc, serial
        else:
            snapshot, source, process, generation = self.origin
            if proc is not process:
                raise ValueError("Processus du moteur remplacé. Confirmer la cible de nouveau.")
            if snapshot is not args[0] or source is not args[1] or generation != serial:
                raise ValueError("La cue ou la cible a été relue. Refaire un relevé.")
        return args

    def read(self):
        if self.closed or self.job or self.watch:
            return
        self.panel.cancel()
        self._clear("")
        try:
            req = fb.request(*self._context())
            self._set_job(fb.start(req, gate=WORKER))
        except ValueError as exc:
            self._clear(str(exc))
            return
        host = req.context.host
        self.title.configure(text=f"Cue {req.snapshot.cue}    ·    HTTP {host.ip}:{host.port}")
        self.note.configure(text="Lecture du catalogue en cours…", fg=DIM)
        self.repeat.state(["disabled"])
        self._schedule()

    def _show(self, report):
        self.report = report
        n = len(report.rows)
        good = sum(v.state == "MATCH" for v in report.rows)
        different = sum(v.state == "DIFFERENT" for v in report.rows)
        self.counts.configure(text=(f"{good}/{n} concordances   ·   {different} écarts   ·   "
                                    f"{n-good-different} non vérifiés"), fg=LIVE if good == n else GOLD)
        if self.watch is None:
            try:
                fb.differences(report)
            except ValueError as exc:
                self.can_watch = False
                self.note.configure(text=f"{exc}\nRelevé ponctuel des valeurs publiées par le serveur.", fg=GOLD)
            else:
                self.can_watch = True
                self.note.configure(text="Instantané des valeurs publiées par le serveur. Le rendu vidéo et la réception "
                                         "d’une commande restent à vérifier séparément.", fg=DIM)
        self._controls()
        self._draw()

    def _watch_text(self, now, mode="Suivi"):
        summary = self.summary
        elapsed = int(min(fb.WATCH_SECONDS, max(0, now - summary.started)))
        text = f"{mode} {elapsed} s   ·   {summary.samples} relevé"+("s" if summary.samples > 1 else "")
        for first, label in ((summary.first_gap, "Écart"), (summary.first_return, "Retour")):
            if first is not None:
                index, when = first
                text += f"   ·   {label} L{index} à {seconds(when)}"
        text += "\nCes durées d’observation ne prouvent ni la réception OSC ni le délai du rendu vidéo."
        if text != self.note["text"]:
            self.note.configure(text=text, fg=LIVE if self.watch else DIM)

    def toggle_watch(self):
        if self.watch:
            self.stop_watch()
        else:
            self.start_watch()

    def start_watch(self):
        if self.closed or self.watch or self.job or not self.report or not self.can_watch:
            return
        self.panel.cancel()
        try:
            args = self._context()
            now = fb._clock()
            if not self.report.matches(*args, now=now):
                raise ValueError("Lecture périmée. Vérifier la cue et la destination.")
            self.watch = self.summary = fb.Watch.begin(self.report, now=now)
            self.last_tick = now
        except ValueError as exc:
            self._clear(str(exc))
            return
        if self.in_history:
            self.in_history = False
            self._columns()
            self._draw()
        self._watch_text(now)
        self._controls()
        self._schedule()

    def stop_watch(self, mode="Arrêt à"):
        if self.closed or not self.watch:
            return
        now = fb._clock()
        if self.job:
            self.earliest = max(self.earliest, now + fb.INTERVAL)
        if self._cancel_job():
            self._clear("Lecture interrompue ou contrat modifié. Relire le catalogue.")
            return
        self.watch = None
        self._watch_text(now, mode)
        self._controls()

    def _hidden(self, event):
        if self.closed or event.widget != self.win and event.widget not in self.parents:
            return
        if self.watch:
            self.stop_watch()
        elif self.job:
            self._clear("Lecture interrompue au masquage de la fenêtre.")

    def _step(self):
        if not self.job and not self.report:
            return
        fresh = fb.request(*self._context(continuing=True))
        req = self.job.request if self.job else self.report.request
        if replace(fresh, started=req.started) != req:
            raise ValueError("La cue, le contrat ou la destination a changé. Relire les valeurs.")
        if self.watch:
            if fresh.started < self.last_tick:
                raise ValueError("Horloge incohérente. Suivi interrompu.")
            self.last_tick = fresh.started
            if fresh.started >= self.watch.deadline:
                self.stop_watch("Terminé à")
        if self.job:
            alarm = getattr(self.panel.bridge, "block_catalog", None)
            try:
                fb._timely(req, fresh.started)
                report = self.job.poll()
            except ValueError:
                if alarm:
                    alarm()
                raise
            if report:
                if (not isinstance(report, fb.Report) or report.request is not req
                        or not report.matches(*self._context(continuing=True))):
                    raise ValueError("Lecture périmée. Vérifier la cue et la destination.")
                if report.disrupted and alarm:
                    alarm()
                elif report.added_paths and alarm:
                    self.panel.bridge.note_added_paths(report.added_paths)
                self._set_job(None)
                if self.watch:
                    self.watch = self.summary = self.watch.record(report)
                self._show(report)
        if self.report:
            age = self.report.age()
            old = age >= fb.INTERVAL + fb.DEADLINE
            label = "Relevé ancien" if old else "Relevé"
            self.age.configure(text=f"{label} · il y a {int(age)} s", fg=GOLD if old else DIM)
        if self.watch:
            self._watch_text(fresh.started)
            if not self.job and fresh.started >= max(self.watch.next_read, self.earliest):
                self._set_job(fb.start(fresh, gate=WORKER, until=self.watch.cutoff))
                self.earliest = fresh.started + fb.INTERVAL

    def _schedule(self):
        if not self.closed and not self.timer and (self.job or self.report):
            self.timer = self.win.after(60 if self.job else 100 if self.watch else 250, self._tick)

    def _tick(self):
        self.timer = None
        if self.closed:
            return
        try:
            self._step()
        except ValueError as exc:
            self._clear(str(exc))
        self._schedule()

    def _destroyed(self, event):
        if event.widget == self.win:
            self.close(destroy=False)

    def close(self, _event=None, *, destroy=True):
        if not self.closed:
            self.closed = True
            self._cancel_timer()
            if not destroy:
                self.on_activity = None
            self._cancel_job()
            self.on_activity = None
            self.watch = self.summary = self.report = self.origin = None
            self.address_vars = self.address = ()
            self.latest.clear()
            for win, token in self.parents.items():
                win.unbind("<Unmap>", token)
            self.parents.clear()
            if self.panel.review is self:
                self.panel.review = None
            if destroy:
                self.win.destroy()
        return "break"
