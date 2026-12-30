"""Assistant de copie à l’accueil. Les lectures du moteur ont lieu hors du fil Tk."""
from queue import Empty, SimpleQueue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

if __package__:
    from . import show_copy, startup as home
else:
    import show_copy
    import startup as home

Action, field, label = home.Action, home.field, home.label
BG, PANEL, INK, DIM, LIVE, GOLD, ERROR = home.BG, home.PANEL, home.INK, home.DIM, home.LIVE, home.GOLD, home.ERROR


def _run(queue, fn, args):
    # Only plain values cross the thread boundary, including on errors.
    try:
        result = fn(*args)
    except Exception as exc:
        queue.put((None, home.error_message(exc)))
    else:
        queue.put((result, ""))


class Duplicate:
    def __init__(self, owner):
        self.owner = owner
        self.engine = owner.engine
        self.source = owner.folders["open"]
        self.records = home.inventory(self.source)
        self.parent = home.Directory.inspect(self.source.path.parent)
        self.selected = self.review = self.copied = None
        self.busy = self.closed = False
        self.timer = None
        self.queue = SimpleQueue()
        self.win = tk.Toplevel(owner.win, bg=BG, padx=18, pady=12)
        self.win.title("GrandFA   /   Dupliquer un spectacle")
        self.win.transient(owner.win)
        self.win.minsize(890, 580)
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        w, h = max(890, min(1060, sw-54)), max(580, min(665, sh-88))
        self.win.geometry(f"{w}x{h}+{max(0, (sw-w)//2)}+{max(0, (sh-h)//2-16)}")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        self.win.bind("<Map>", self.mapped, add="+")
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.name = tk.StringVar(self.win)
        self.location = tk.StringVar(self.win, value=str(self.parent.path))
        self.original = tk.StringVar(self.win, value=str(self.source.path))
        self.options = [tk.BooleanVar(self.win) for _ in show_copy.show_settings.NAMES]
        self.layout()
        home.watch_write(self.win, self.name, self.refresh)
        self.refresh()
        self.note("Choisis une sauvegarde et vérifie-la avant de préparer la copie.")

    def mapped(self, event):
        if event.widget is self.win and self.win.winfo_viewable():
            self.win.grab_set()

    def layout(self):
        head = tk.Frame(self.win, bg=BG)
        head.pack(fill="x", pady=(0, 10))
        label(head, "Dupliquer un spectacle", INK, 21, True).pack(side="left", padx=(0, 18))
        self.path = field(head, self.original, True)
        self.path.pack(fill="x", expand=True, ipady=7)
        self.path.xview_moveto(1)

        footer = tk.Frame(self.win, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(10, 0))
        self.accept = Action(footer, "Créer la copie…", self.submit, width=208, primary=True)
        self.accept.pack(side="right")
        self.cancel = Action(footer, "Fermer", self.close, width=104)
        self.cancel.pack(side="right", padx=9)
        self.status = label(footer, "", DIM, 14, True, height=3, width=1, wraplength=480)
        self.status.pack(fill="x", expand=True)
        self.status.bind("<Configure>", lambda e: self.status.configure(wraplength=max(1, e.width-6)))

        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure((0, 1), weight=1, uniform="halves")
        body.rowconfigure(0, weight=1)
        left, right = (tk.Frame(body, bg=PANEL, padx=12, pady=10) for _ in range(2))
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        label(left, "1    Choisir un journal", LIVE, 16, True).pack(fill="x", pady=(0, 6))
        self.files = []
        for i, item in enumerate(self.records):
            title = home.JOURNALS[i//2][0] + (" · précédent" if i%2 else "")
            stamp = f"{item.date}   {item.size}".rstrip()
            button = Action(left, title, lambda index=i: self.select(index), width=1, subtitle=stamp)
            button.configure(height=48)
            button.pack(fill="x", expand=True)
            self.files.append(button)
        self.inspect = Action(left, "Vérifier la sauvegarde", self.read, width=1)
        self.inspect.pack(fill="x", pady=(4, 0))
        self.summary = label(left, "Aucune lecture", DIM, 14, height=3, width=1)
        self.summary.pack(fill="x", pady=(3, 0))

        label(right, "2    Créer un dossier séparé", LIVE, 16, True).pack(fill="x", pady=(0, 4))
        line = tk.Frame(right, bg=PANEL)
        line.pack(fill="x")
        self.pick = Action(line, "Parent…", self.browse, width=103)
        self.pick.pack(side="right", padx=(6, 0))
        self.directory = field(line, self.location, True)
        self.directory.pack(fill="x", expand=True, ipady=10)
        self.directory.xview_moveto(1)
        label(right, "Nom du nouveau dossier", DIM, 14, True).pack(fill="x", pady=(4, 4))
        self.entry = field(right, self.name)
        self.entry.pack(fill="x", ipady=9)
        label(right, "Réglages actuels à inclure", INK, 15, True).pack(fill="x", pady=(12, 3))
        self.choices = []
        for index, key in enumerate(show_copy.show_settings.LABELS):
            row = tk.Frame(right, bg=PANEL)
            row.pack(fill="both", expand=True)
            button = Action(row, key,
                            lambda n=index: self.toggle(n), width=1)
            button.configure(height=39)
            button.pack(side="left", fill="both", expand=True)
            info = label(row, "À vérifier", DIM, 13, width=12)
            info.pack(side="right", padx=(6, 0))
            self.choices.append((button, info))
        warning = label(right, "Ces réglages peuvent être plus récents que le journal et contenir des libellés privés.",
                        GOLD, 13, width=1, height=3, wraplength=370)
        warning.pack(fill="x", pady=(2, 0))
        warning.bind("<Configure>", lambda e: warning.configure(wraplength=max(1, e.width-6)))

    def note(self, message, shade=DIM):
        self.status.configure(text=message, fg=shade)

    def refresh(self, *_):
        if self.closed:
            return
        unlocked = not self.busy and self.copied is None
        self.cancel.update_state(enabled=not self.busy)
        self.entry.configure(state="normal" if unlocked else "disabled", disabledforeground=INK,
                             disabledbackground=home.DEEP)
        self.pick.update_state(enabled=unlocked)
        for i, (button, record) in enumerate(zip(self.files, self.records)):
            button.update_state(active=self.selected == i, enabled=unlocked and bool(record.size))
        self.inspect.update_state(enabled=unlocked and self.selected is not None)
        for i, ((button, info), option) in enumerate(zip(self.choices, self.options)):
            item = self.review.settings[i] if self.review else None
            ready = item is not None and item.state == "ready"
            button.update_state(active=option.get(), enabled=unlocked and ready)
            if item is None:
                info.configure(text="À vérifier", fg=DIM)
            elif ready:
                info.configure(text="Inclus" if option.get() else home.size_text(item.size),
                               fg=LIVE if option.get() else INK)
            elif item.state == "invalid":
                info.configure(text="Invalide", fg=GOLD)
            else:
                info.configure(text="Absent", fg=DIM)
        enabled = self.copied is not None or (unlocked and self.review is not None and self.name.get().strip())
        self.accept.update_state(title="Sélectionner la copie" if self.copied else "Créer la copie…",
                                 enabled=bool(enabled) and not self.busy)

    def select(self, index):
        if self.closed or self.busy or self.copied or not self.records[index].size:
            return
        self.selected = index
        self.reset_review()
        self.note("Clique sur « Vérifier la sauvegarde » pour lire ce journal.")

    def reset_review(self):
        self.review = None
        for selected in self.options:
            selected.set(False)
        self.summary.configure(text="Aucune lecture", fg=DIM)
        self.refresh()

    def toggle(self, i):
        if self.closed or self.busy or self.copied or not self.review or self.review.settings[i].state != "ready":
            return
        option = self.options[i]
        option.set(not option.get())
        self.refresh()

    def browse(self):
        if self.closed or self.busy or self.copied:
            return
        self.busy = True
        self.refresh()
        try:
            choice = filedialog.askdirectory(parent=self.win, title="Dossier parent de la copie",
                                             initialdir=self.parent.path, mustexist=True)
            if choice and not self.closed:
                self.parent = home.Directory.inspect(choice)
                self.location.set(str(self.parent.path))
                self.directory.xview_moveto(1)
        except (OSError, ValueError, RuntimeError, tk.TclError) as exc:
            if not self.closed:
                self.note(home.error_message(exc), ERROR)
        finally:
            self.busy = False
            self.refresh()

    def read(self):
        if self.closed or self.busy or self.copied or self.selected is None:
            return
        self.reset_review()
        self.note("Relecture du journal et des réglages…", LIVE)
        self.start(show_copy.inspect, self.engine, self.source, show_copy.NAMES[self.selected])

    def start(self, fn, *args):
        self.busy = True
        self.refresh()
        thread = threading.Thread(target=_run, args=(self.queue, fn, args), daemon=False)
        try:
            thread.start()
        except RuntimeError:
            self.busy = False
            self.refresh()
            self.note("Impossible de démarrer la vérification. Réessaie après avoir libéré des ressources.", ERROR)
        else:
            self.timer = self.win.after(30, self.receive)

    def receive(self):
        self.timer = None
        if self.closed:
            return
        try:
            result, problem = self.queue.get_nowait()
        except Empty:
            self.timer = self.win.after(30, self.receive)
            return
        self.busy = False
        if problem:
            self.reset_review()
            self.note(problem, ERROR)
        elif isinstance(result, show_copy.Review):
            self.review = result
            self.summary.configure(text=f"{result.name}    ·    format v{result.version}\n"
                                   f"{result.steps} éditions    ·    {home.size_text(len(result.payload))}\n"
                                   f"SHA-256    {result.digest[:20]}…", fg=LIVE)
            self.note("Journal vérifié. La copie sera enregistrée au format v2. Choisis les réglages à inclure.", LIVE)
            self.entry.focus_set()
        else:
            self.copied = result
            self.note("Copie créée et vérifiée. Sélectionne son dossier à l’accueil ou ferme pour conserver l’original.", LIVE)
        self.refresh()

    def submit(self):
        if self.closed or self.busy:
            return
        if self.copied:
            try:
                self.copied.verify()
            except (OSError, ValueError, RuntimeError) as exc:
                self.note(home.error_message(exc), ERROR)
                return
            self.owner.folders["open"] = self.copied
            self.owner.show_folder()
            self.close()
            return
        if not self.review:
            return
        name = self.name.get()
        review, parent = self.review, self.parent
        try:
            target = show_copy.destination(review, parent, name)
        except (OSError, ValueError, RuntimeError) as exc:
            self.note(home.error_message(exc), ERROR)
            return
        rows = [item for item, selected in zip(review.settings, self.options) if selected.get()]
        settings = ", ".join(item.label for item in rows) or "Aucun réglage local"
        self.busy = True
        self.refresh()
        try:
            confirmed = messagebox.askokcancel(
                "Créer la copie ?", "Créer ce dossier avec un nouveau journal de spectacle ?",
                detail=f"{target}\n\nSource   {review.folder.path/review.name}\n"
                       f"SHA-256   {review.digest}\n\n{settings}\n\n"
                       "Le journal peut contenir des adresses et des noms privés. Aucun départ ne sera exécuté.",
                parent=self.win, default="cancel")
        finally:
            self.busy = False
            self.refresh()
        if confirmed and not self.closed:
            self.note("Copie et relecture en cours. Laisse les deux dossiers en place.", LIVE)
            self.start(show_copy.create, self.engine, review, parent, name, tuple(item.name for item in rows))

    def destroyed(self, event):
        if event.widget is self.win:
            self.closed = True
            if self.timer is not None:
                self.win.after_cancel(self.timer)
                self.timer = None
            # Le lecteur n'a que sa file et ses données. Détacher les variables
            # de cette fenêtre sur le fil Tk, y compris si son parent disparaît.
            self.busy = False
            self.name = self.location = self.original = None
            self.options = []
            self.review = None
            self.owner.duplicate = None
            self.owner.choosing = False

    def close(self, _event=None):
        if not self.closed and not self.busy:
            self.win.destroy()
        return "break"
