"""Répétition de conduite dans l'accueil, sans fichier de spectacle à choisir."""
from pathlib import Path
import queue
import runpy
import threading
import tkinter as tk

if __package__:
    from . import desk_chrome
    from .startup import (Action, BG, DIM, ERROR, FIELD, INK, LIVE, PANEL, YELLOW,
                          desktop_metrics, label)
else:
    import desk_chrome
    from startup import (Action, BG, DIM, ERROR, FIELD, INK, LIVE, PANEL, YELLOW,
                         desktop_metrics, label)


PLAN = (
    ("Liaison", "Identifier le moteur et vérifier que les sorties restent inactives."),
    ("HTP", "Changer de priorité et simuler les sorties USB Pro et Open DMX."),
    ("Historique", "Annuler la priorité, puis la rétablir et vérifier les valeurs DMX."),
    ("LTP", "Faire jouer trois séquences et vérifier qui contrôle le gradateur."),
    ("Sauvegarde", "Comparer la dernière version et la précédente."),
    ("Reconnexion", "Détacher le pupitre et retrouver le même moteur en lecture."),
    ("Réouverture", "Ouvrir la sauvegarde sur un moteur neuf et rejouer la cue."),
)


def _worker(verify, engine, events):
    # The worker owns both temporary engines and never touches Tk.
    try:
        report = verify(engine, progress=events.put)
    except Exception:
        report = None
    events.put(("result", report))


class Rehearsal:
    def __init__(self, root, engine, verify):
        self.engine, self.verify = Path(engine), verify
        self.busy = self.closing = self.closed = self.success = False
        self.timer = None
        self.done = 0
        self.rows = []
        desktop_metrics(root)
        w = self.win = tk.Toplevel(root, bg=BG, padx=20, pady=14)
        w.title("GrandFA   /   Répétition de conduite")
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        width, height = max(620, min(sw-70, 964)), max(554, min(sh-105, 620))
        w.geometry(f"{width}x{height}+{max(0,(sw-width)//2)}+{max(0,(sh-height)//2-12)}")
        w.minsize(620, 554)
        desk_chrome.bind_close(w, self.close)
        w.bind("<Escape>", self.close)
        w.bind("<Destroy>", self.destroyed, add="+")
        head = tk.Frame(w, bg=BG)
        head.pack(fill="x")
        self.back = Action(head, "Retour", self.close, width=105)
        self.back.pack(side="right")
        label(head, "DIAGNOSTIC   /   POSTE LOCAL", LIVE, 13, True).pack(anchor="w")
        label(head, "Répétition de conduite", INK, 25, True).pack(anchor="w")
        label(w, "Spectacle temporaire et gradateur 16 bits. Aucun appareil connecté n’est utilisé.",
              DIM, 14, wraplength=576).pack(fill="x", pady=(5, 11))
        bottom = tk.Frame(w, bg=BG)
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        self.again = Action(bottom, "Rejouer", self.start, width=135, primary=True)
        self.again.pack(side="right")
        self.status = label(bottom, "", INK, 15, True)
        self.status.pack(fill="x")
        self.note = label(bottom, "", DIM, 13, wraplength=440, height=2)
        self.note.pack(fill="x", pady=(1, 0))
        table = tk.Frame(w, bg=BG)
        table.pack(fill="both", expand=True)
        table.columnconfigure(0, weight=1)
        for i, (name, _) in enumerate(PLAN):
            table.rowconfigure(i, weight=1, uniform="steps")
            row = tk.Frame(table, bg=PANEL if i % 2 == 0 else FIELD, padx=12)
            row.grid(row=i, column=0, sticky="nsew", pady=1)
            badge = label(row, f"{i+1:02d}", DIM, 13, True, width=3)
            badge.pack(side="left")
            title = label(row, name, INK, 15, True, width=13)
            title.pack(side="left")
            state = label(row, "", DIM, 13, True, width=9)
            state.configure(anchor="e")
            state.pack(side="right")
            detail = label(row, "", DIM, 14, width=1)
            detail.pack(fill="both", expand=True, padx=6)
            detail.bind("<Configure>", lambda e, widget=detail: widget.configure(wraplength=max(1, e.width-3)))
            self.rows.append((badge, state, detail))
        self.start()

    def step(self):
        if self.done < len(PLAN):
            badge, state, _ = self.rows[self.done]
            badge.configure(fg=YELLOW)
            state.configure(text="En cours", fg=YELLOW)
        self.status.configure(text=f"{self.done} / {len(PLAN)}   ·   Vérification en cours", fg=INK)

    def start(self):
        if self.busy or self.closed or self.closing:
            return
        self.done, self.busy, self.success = 0, True, False
        self.again.update_state(enabled=False)
        self.note.configure(text="La répétition se termine par la fermeture de ses deux moteurs.")
        for (_, hint), (badge, state, detail) in zip(PLAN, self.rows):
            badge.configure(fg=DIM)
            state.configure(text="En attente", fg=DIM)
            detail.configure(text=hint, fg=DIM)
        self.step()
        self.events = queue.SimpleQueue()
        work = threading.Thread(target=_worker, args=(self.verify, self.engine, self.events), daemon=False)
        try:
            work.start()
        except RuntimeError:
            self.finish(None)
            return
        self.timer = self.win.after(35, self.poll)

    def poll(self):
        self.timer = None
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "result":
                self.finish(value)
                return
            if self.done < len(PLAN) and kind == PLAN[self.done][0]:
                badge, state, detail = self.rows[self.done]
                badge.configure(fg=LIVE)
                detail.configure(text=value, fg=INK)
                state.configure(text="OK", fg=LIVE)
                self.done += 1
                self.step()
        self.timer = self.win.after(35, self.poll)

    def finish(self, report):
        self.busy = False
        self.success = bool(report and report.get("pret") is True and self.done == len(PLAN))
        if self.closing:
            self.win.destroy()
            return
        self.again.update_state(enabled=True)
        if self.success:
            self.status.configure(text=f"{self.done} / {len(PLAN)}   ·   Répétition réussie", fg=LIVE)
            self.note.configure(text="Les boîtiers USB, les câbles et MadMapper restent à tester séparément.")
        else:
            if self.done < len(PLAN):
                badge, state, _ = self.rows[self.done]
                badge.configure(fg=ERROR)
                state.configure(text="Échec", fg=ERROR)
            self.status.configure(text=f"{self.done} / {len(PLAN)}   ·   Répétition interrompue", fg=ERROR)
            issues = [r["detail"] for r in (report or {}).get("controles", ()) if r.get("etat") == "bloquant"]
            self.note.configure(text=issues[-1] if issues else "Le contrôle n’a pas pu se terminer.")

    def close(self, _event=None):
        if not self.closed and not self.closing:
            if self.busy:
                self.closing = True
                self.back.update_state(enabled=False)
                self.note.configure(text="Retour après la fin de la répétition et l’arrêt des moteurs.")
            else:
                self.win.destroy()

    def destroyed(self, event):
        if event.widget == self.win:
            self.closed = True
            if self.timer:
                self.win.after_cancel(self.timer)
                self.timer = None


def show(root, engine, verify=None):
    if verify is None:
        tool = Path(__file__).resolve().parents[1] / "tools" / "check_rehearsal.py"
        verify = runpy.run_path(str(tool))["verify"]
    view = Rehearsal(root, engine, verify)
    root.wait_window(view.win)
    return view.success
