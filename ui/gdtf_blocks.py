"""Prepare one explicit inter-block patch or one programmer operation."""
from dataclasses import dataclass
from queue import Empty, SimpleQueue
from threading import Thread
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import gdtf_projection as projected, gdtf_targets as targets, profiles
    from .gdtf_compat import stamps, work
    from .gdtf_links import read_file
    from .gdtf_program import Choice, ids_text
    from .gridview import BG, INK, DIM, ERROR, GOLD, LIVE, number, watch_write
    from .midi_ports import enable
    from .patchbay import table
    from .tempo import row, label, button
else:
    import gdtf_projection as projected
    import gdtf_targets as targets
    import profiles
    from gdtf_compat import stamps, work
    from gdtf_links import read_file
    from gdtf_program import Choice, ids_text
    from gridview import BG, INK, DIM, ERROR, GOLD, LIVE, number, watch_write
    from midi_ports import enable
    from patchbay import table
    from tempo import row, label, button


@dataclass(frozen=True)
class Plan:
    choice: Choice
    fixtures: tuple
    stamp: tuple


def origins(words, count):
    if len(words) > 384 or len(words.split()) != count:
        raise ValueError(f"Indiquer {count} départ(s) séparés par des espaces, au format univers.adresse.")
    values = []
    for i, token in enumerate(words.split(), 1):
        left, dot, right = token.partition(".")
        if not dot:
            raise ValueError(f"Départ {i} · indiquer univers.adresse, par exemple 1.101.")
        values.append((number(left, f"Univers du départ {i}", 1, 32768),
                       number(right, f"Adresse du départ {i}", 1, 512)))
    return tuple(values)


def check_room(scene, fixtures):
    """Projected intervals vs existing complete devices. The engine checks again."""
    added = {f.ident for f in fixtures}
    masks = {}
    for f in fixtures:
        masks[f.universe] = masks.get(f.universe, 0) | (((1 << profiles.span(f.profile))-1) << (f.address-1))
    for collection in (scene.devices, scene.heads):
        for d in collection.values():
            for i, b in enumerate(d.blocks):
                if d.anchor+i in added:
                    raise ValueError(f"ID {d.anchor+i} déjà utilisé. Choisir une autre ancre.")
                u, start = d.origins[b.number-1] if d.origins else (d.universe, d.address)
                at = start + b.offset - 1
                if masks.get(u, 0) & (((1 << profiles.span(b.profile))-1) << (at-1)):
                    raise ValueError(f"Conflit DMX avec l’ID {d.anchor+i} à {u}.{at}.")


def build(book, mode, link, path, scene, grid, op, anchor, values):
    """Called off the Tk thread, before review AND after explicit confirmation."""
    if scene.revision != grid.revision or not 0 <= scene.revision < (1 << 64)-1:
        raise ValueError("Relire le patch et la sélection sur une même révision.")
    before = stamps((path,))
    current = read_file(path)
    if (current.sha256 != book.sha256 or not any(m is mode for m in book.modes)
            or not any(e is link for e in mode.links)):
        raise ValueError("Le fichier, le mode ou le lien a changé. Rouvrir le GDTF.")
    if op == "PATCH":
        rows = projected.project(book, mode, anchor, values)
        check_room(scene, rows)
        question = (f"Ajouter {len(rows)} blocs du mode {mode.name[:35]} "
                    f"sur les ID {anchor} à {anchor+len(rows)-1} ? Vérifier les adresses du tableau.")
        choice = Choice(op, anchor, scene.revision, question, binding=(book.sha256, values))
    elif op == "SELECT":
        rows = projected.verify(book, mode, scene, anchor)
        places = targets.component(mode, link)
        ids = tuple(dict.fromkeys(anchor + p.block - 1 for p in places))
        context = "Aveugle" if grid.blind else "Direct"
        choice = Choice(op, anchor, scene.revision,
                        f"{context} · Remplacer la sélection courante par les {len(ids)} ID suivants ? {ids_text(ids)}",
                        "SELECT " + " ".join(map(str, ids)), "GRIDEDIT", (book.sha256, ids))
    elif op == "BLOCKS":
        choice = targets.choice(book, mode, link, scene, grid, anchor, values)
        rows = choice.binding[3]
    else:
        raise ValueError("Action de bloc inconnue.")
    if before != stamps((path,)):
        raise ValueError("Fichier modifié au cours de la vérification. Relire les liens.")
    return Plan(choice, rows, before)


@dataclass(frozen=True, eq=False)
class Request:
    op: str
    session: object
    process: object
    directory: object
    grid: object
    scene: object
    anchor: int
    values: tuple
    deadline: float
    first: Plan | None = None


def _entry(bar, var, width):
    field = ttk.Entry(bar, textvariable=var, width=width, font=("Helvetica", -15))
    field.pack(side="left", padx=4, ipady=4)
    return field


class Blocks:
    """One window, fixed source. No implicit patch, selection or level writes."""
    def __init__(self, owner, reader):
        self.owner, self.reader = owner, reader
        self.book, self.mode, self.link, self.path = reader.book, reader.mode, reader.chosen, reader.path
        self.count = projected.origins_count(self.book, self.mode)
        self.places = targets.component(self.mode, self.link)
        self.closed = self.waiting = False
        self.task = self.review = self.contact = self.active = None
        self.awaiting = self._controls_state = None
        self.batch = False
        self.window = w = tk.Toplevel(reader.win, bg=BG, padx=12, pady=8)
        w.title("GrandFA   /   Blocs du projecteur")
        w.geometry("1030x650")
        w.minsize(884, 540)
        w.bind("<Escape>", self.escape)
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Unmap>", self.hide, add="+")
        w.bind("<Deactivate>", self.hide, add="+")
        self.anchor = tk.StringVar(w, "41" if reader.example else "1")
        initial = "3.101" if reader.example else " ".join(f"{i}.1" for i in range(1, self.count+1))
        self.starts = tk.StringVar(w, initial)
        preset = ("32767", "63", "128", "192") if reader.example else ("",)*len(self.places)
        self.codes = tuple(tk.StringVar(w, code) for code in preset)
        self.page = "PATCH"
        self.last_snapshot = False
        self.make_widgets(w)
        watch_write(w, self.anchor, self.edit)
        watch_write(w, self.starts, self.edit)
        for var in self.codes:
            watch_write(w, var, self.edit)
        self.change_page("PATCH")
        self.tick()

    def make_widgets(self, w):
        top = row(w)
        label(top, "Blocs GDTF", INK, 20)
        button(top, "Fermer", w.destroy, "right")
        self.refresh = button(top, "Relire le patch", self.reload, "right")
        self.heading = label(top, f"{self.mode.kind}   /   {self.mode.name}", GOLD, 16, width=1)
        self.identity = label(row(w), f"{self.book.digest}    ·    {self.book.name}", width=1)
        bar = row(w)
        label(bar, "ID de l’ancre", INK)
        self.anchor_entry = _entry(bar, self.anchor, 7)
        self.tab_patch = button(bar, "1   Patch", lambda: self.change_page("PATCH"))
        self.tab_values = button(bar, "2   Niveaux", lambda: self.change_page("VALUES"))
        self.state = label(bar, width=1)
        self.patch_bar = tk.Frame(w, bg=BG)
        label(self.patch_bar, f"Départs ({self.count})", INK)
        self.origin_entry = _entry(self.patch_bar, self.starts, 35)
        label(self.patch_bar, "Univers.adresse, dans l’ordre du fichier", width=1)
        self.value_bar = tk.Frame(w, bg=BG)
        self.range = label(self.value_bar, "Code DMX", INK)
        self.editor = _entry(self.value_bar, self.codes[0], 7)
        self.editor.bind("<Return>", self.next)
        self.repeat = button(self.value_bar, "Copier aux mêmes canaux", self.copy_values)
        self.follow = button(self.value_bar, "Suivant", self.next)
        self.detail = label(row(w, "bottom"), width=1, height=2, wraplength=826)
        buttons = row(w, "bottom")
        self.prepare_patch = button(buttons, "Préparer l’ajout", lambda: self.prepare("PATCH"))
        self.prepare_select = button(buttons, "Sélectionner ces ID…", lambda: self.prepare("SELECT"))
        self.prepare_write = button(buttons, "Préparer les niveaux", lambda: self.prepare("BLOCKS"))
        self.accept = button(buttons, "Confirmer", self.confirm, "right")
        self.reject = button(buttons, "Annuler", self.cancel, "right")
        self.accept.bind("<ButtonPress-1>", self.press)
        self.accept.bind("<ButtonRelease-1>", self.release)
        self.accept.bind("<Return>", self.activate)
        self.accept.bind("<space>", self.activate)
        self.help = label(row(w, "bottom"), width=1, height=2, wraplength=826)
        self.area = tk.Frame(w, bg=BG)
        self.area.pack(fill="both", expand=True, pady=5)
        self.summary = tk.Frame(self.area, bg=BG)
        self.patch = table(self.summary, (("id", "ID", 65), ("port", "Départ", 64),
                           ("block", "Bloc", 205), ("address", "Univers.adresse", 147),
                           ("profile", "Profil et octets locaux", 298)),
                           style="Gdtf.Treeview", height=5, selectmode="browse")
        self.sheet = tk.Frame(self.area, bg=BG)
        self.levels = table(self.sheet, (("id", "ID", 65), ("port", "Départ", 64), ("block", "Bloc", 158),
                            ("attr", "Attribut", 86), ("bytes", "Octets", 95), ("code", "Code", 76),
                            ("value", "Niveau", 83), ("label", "Fonction", 169)),
                            style="Gdtf.Treeview", height=5, selectmode="browse")
        self.levels.bind("<<TreeviewSelect>>", self.pick)
        for i in range(len(self.places)):
            self.levels.insert("", "end", iid=str(i), values=())
        self.levels.selection_set("0")
        self.levels.focus("0")

    def same_source(self):
        r = self.reader
        return (not self.closed and not r.closed and not r.busy and r.book is self.book
                and r.mode is self.mode and r.chosen is self.link and r.selected() is self.link
                and r.path == self.path and not self.owner.closed)

    def ready(self):
        s = self.owner.session
        return (self.same_source() and s.connected() and s.ready and not s.pending and not s.task
                and not self.owner.review and not (self.owner.linked and self.owner.linked.review)
                and self.owner.desk.sceneio.tag is None)

    def say(self, text, color=DIM):
        self.detail.configure(text=text, fg=color)

    def controls(self):
        preview = bool(self.review)
        busy = bool(self.task or self.waiting)
        unlocked = not busy and self.ready()
        ready = unlocked and not preview and not self.awaiting
        patch = self.page == "PATCH"
        complete = ready and not patch and all(var.get() for var in self.codes)
        refresh = not busy and not preview and not self.awaiting and self.same_source()
        state = (preview, bool(self.task), self.waiting, unlocked, ready, patch,
                 self.active is not None, complete, refresh)
        if state == self._controls_state:
            return
        self._controls_state = state
        enable(self.prepare_patch, ready and patch)
        enable(self.prepare_select, ready and not patch)
        enable(self.prepare_write, complete)
        enable(self.accept, preview and unlocked)
        enable(self.reject, preview or bool(self.task))
        enable(self.refresh, refresh)
        for btn in (self.anchor_entry, self.origin_entry, self.tab_patch, self.tab_values):
            enable(btn, not self.waiting)
        for btn in (self.editor, self.repeat, self.follow):
            enable(btn, self.active is not None and not self.waiting)

    def forget(self):
        self.review = self.contact = self.task = None

    def cancel(self):
        self.forget()
        self.say("Proposition annulée. Aucun envoi.")
        self.controls()

    def escape(self, event):
        if self.review or self.task:
            self.cancel()
        else:
            self.window.destroy()
        return "break"

    def hide(self, event):
        if event.widget is self.window and (self.review or self.task):
            self.cancel()

    def destroyed(self, event):
        if event.widget is self.window:
            self.closed = True
            self.forget()
            if self.reader.editor is self:
                self.reader.editor = None

    def reload(self):
        if not self.waiting and not self.awaiting:
            self.forget()
            self.owner.refresh()
            self.say("Relecture du patch et de la sélection…")
            self.controls()

    def change_page(self, new):
        if self.waiting:
            return
        self.forget()
        self.page = new
        patch = new == "PATCH"
        for widget in (self.patch_bar, self.value_bar, self.summary, self.sheet):
            widget.pack_forget()
        bar = self.patch_bar if patch else self.value_bar
        bar.pack(fill="x", before=self.area, pady=3)
        (self.summary if patch else self.sheet).pack(fill="both", expand=True)
        self.tab_patch.state(["selected" if patch else "!selected"])
        self.tab_values.state(["!selected" if patch else "selected"])
        if patch:
            self.help.configure(fg=DIM, text="Un ID par bloc. Vérifie chaque départ avant l’ajout. "
                                "Pour un appareil déjà ajouté depuis ce fichier, ouvre Niveaux avec le même ID d’ancre.")
            self.draw_patch()
        else:
            self.pick()
            self.draw_values()
        self.say("Aucun envoi avant confirmation.")
        self.controls()

    def edit(self, *_):
        if self.closed or self.batch or self.waiting:
            return
        self.forget()
        self.say("Modification locale. Préparer pour vérifier.")
        if self.page == "PATCH":
            self.draw_patch()
        else:
            self.draw_values()
        self.controls()

    def get_anchor(self):
        return number(self.anchor.get().strip(), "Ancre", 1, 65536-len(self.mode.blocks))

    def get_codes(self):
        return tuple(number(v.get().strip(), f"Bloc {p.block} · {p.channel.target}",
                            0, (1 << p.channel.bits)-1) for p, v in zip(self.places, self.codes))

    def draw_patch(self):
        self.patch.delete(*self.patch.get_children())
        try:
            start = self.get_anchor()
            at = origins(self.starts.get(), self.count)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        for i, block in enumerate(self.mode.blocks):
            n = getattr(block, "number", i+1 if self.mode.kind == "M3" else 1)
            u, a = at[n-1]
            self.patch.insert("", "end", iid=str(i), values=(start+i, n, block.name or "Commun",
                              f"{u}.{a+block.offset-1}", block.profile))

    def draw_values(self):
        try:
            start = self.get_anchor()
        except ValueError:
            start = None
        try:
            intervals = targets.resolve(self.mode, self.link, self.get_codes())
        except ValueError:
            intervals = ()
        ids = []
        for i, (p, v) in enumerate(zip(self.places, self.codes)):
            ident = start+p.block-1 if start is not None else "—"
            if ident not in ids:
                ids.append(ident)
            try:
                code = number(v.get().strip(), "Code", 0, (1 << p.channel.bits)-1)
                level = code * (257 if p.channel.bits == 8 else 1)
            except ValueError:
                level = "!" if v.get() else "—"
            label_text = "—"
            if intervals:
                part = intervals[i]
                label_text = " · ".join(s for s in (part.function, part.label) if s)
            self.levels.item(str(i), values=(ident, p.number, p.name, p.channel.target,
                             "+".join(map(str, p.offsets)), v.get()[:7] or "—", level, label_text))
        if start is None:
            self.help.configure(text="Vérifier l’ID de l’ancre.", fg=ERROR)
        else:
            filled = sum(bool(v.get()) for v in self.codes)
            self.help.configure(text=f"ID à sélectionner · {ids_text(ids)}    /    "
                                f"{filled} sur {len(self.codes)} codes renseignés. "
                                "Les fonctions sont calculées pour l’ensemble avant mélange.",
                                fg=GOLD if filled == len(self.codes) and not intervals else DIM)

    def pick(self, event=None):
        selected = self.levels.selection()
        self.active = int(selected[0]) if selected else None
        if self.active is not None:
            p = self.places[self.active]
            self.range.configure(text=f"{p.channel.target} · DMX 0–{(1 << p.channel.bits)-1}")
            self.editor.configure(textvariable=self.codes[self.active])
        self.controls()

    def next(self, event=None):
        if self.active is not None and not self.waiting:
            i = str((self.active+1) % len(self.codes))
            self.levels.selection_set(i)
            self.levels.focus(i)
            self.levels.see(i)
            self.pick()
            self.editor.focus_set()
            self.editor.selection_range(0, "end")
        return "break"

    def copy_values(self):
        if self.active is None or self.waiting:
            return
        channel = self.places[self.active].channel
        text = self.codes[self.active].get().strip()
        try:
            number(text, "Code", 0, (1 << channel.bits)-1)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        count = 0
        self.batch = True
        try:
            for p, var in zip(self.places, self.codes):
                if p.channel is channel and var.get() != text:
                    var.set(text)
                    count += 1
        finally:
            self.batch = False
        self.edit()
        self.say(f"Copie locale sur {count} autre(s) occurrence(s) du canal {channel.node}.")

    def inputs(self, op):
        if op == "PATCH" and self.page == "PATCH":
            return origins(self.starts.get(), self.count)
        if self.page == "VALUES":
            if op == "SELECT":
                return ()
            if op == "BLOCKS":
                return self.get_codes()
        raise ValueError("Revenir à la page de la proposition.")

    def valid(self, req):
        s = self.owner.session
        if (not self.ready() or req.session is not s or req.process is not s.process
                or req.directory != s.directory or req.grid is not s.grid or req.scene is not s.scene
                or time.monotonic() >= req.deadline):
            return False
        try:
            return self.get_anchor() == req.anchor and self.inputs(req.op) == req.values
        except ValueError:
            return False

    def prepare(self, op):
        if self.closed or self.task or self.waiting or self.review or self.awaiting:
            return
        if not self.ready():
            self.say("Relire le patch et attendre la fin de la commande en cours.", ERROR)
            return
        try:
            s = self.owner.session
            req = Request(op, s, s.process, s.directory, s.grid, s.scene, self.get_anchor(),
                          self.inputs(op), time.monotonic()+15)
            self.launch(req)
        except (ValueError, RuntimeError, OSError) as exc:
            self.say(str(exc), ERROR)
        self.controls()

    def launch(self, req):
        args = (self.book, self.mode, self.link, self.path, req.scene, req.grid,
                req.op, req.anchor, req.values)
        out = SimpleQueue()
        Thread(target=work, args=(out, build, args), daemon=True).start()
        self.task = (req, out)
        self.say("Vérification du fichier, des blocs et de la sélection…", GOLD)

    def press(self, event):
        self.contact = self.review if event.widget.instate(["!disabled"]) else None

    def release(self, event):
        hit, self.contact = self.contact, None
        if not hit or hit is not self.review:
            event.widget.state(["!pressed"])
            return "break"

    def activate(self, event):
        self.contact = None
        event.widget.invoke()
        return "break"

    def confirm(self):
        if not self.review or self.closed or self.task or self.waiting:
            return
        req, plan = self.review
        self.forget()
        try:
            if not self.valid(req):
                raise ValueError("Proposition périmée. Relire le patch avant de recommencer.")
            self.launch(Request(req.op, req.session, req.process, req.directory, req.grid,
                                req.scene, req.anchor, req.values, req.deadline, plan))
        except (OSError, ValueError, RuntimeError) as exc:
            self.say(str(exc), ERROR)
        self.controls()

    def deliver(self, req, plan):
        if plan != req.first or not self.valid(req) or stamps((self.path,)) != plan.stamp:
            raise ValueError("Le contexte a changé pendant la vérification. Aucun envoi.")
        if req.op == "PATCH":
            if time.monotonic() >= req.deadline:
                raise ValueError("Confirmation expirée avant le transfert.")
            self.waiting = True
            self.say("Ajout transmis. Attente de la confirmation du moteur…", GOLD)
            try:
                self.owner.desk.sceneio.import_scene(
                    plan.fixtures, revision=req.scene.revision, completed=self.patched)
            except (OSError, ValueError, RuntimeError):
                self.waiting = False
                raise
        else:
            req.session.apply(plan.choice, deadline=req.deadline)
            self.say("Commande transmise. Attente de la réponse du moteur…", GOLD)
            self.awaiting = (req, plan.choice)

    def patched(self, ok, message):
        self.waiting = False
        if self.closed:
            return
        if ok:
            self.owner.session.start()
            self.change_page("VALUES")
            self.say("Appareil ajouté. Relire les ID puis préparer leur sélection.", LIVE)
        else:
            self.say(message or "Ajout non confirmé. Relire le patch.", ERROR)
        self.controls()

    def tick(self):
        if self.closed:
            return
        if not self.same_source():
            self.window.destroy()
            return
        s = self.owner.session
        if self.awaiting and (s is not self.awaiting[0].session or not s.connected()
                              or s.pending != ("EDIT", self.awaiting[1])):
            req, choice = self.awaiting
            self.awaiting = None
            if s is req.session and s.connected() and s.last_edit is choice:
                self.say("Sélection confirmée." if req.op == "SELECT" else
                         "Niveaux saisis ensemble. Vérifier le mélange avant la conduite.", LIVE)
            else:
                self.say("État du moteur à vérifier. Aucun renvoi automatique.", ERROR)
        snapshot = s.grid if s.ready else None
        if snapshot is not self.last_snapshot:
            self.last_snapshot = snapshot
            if s.ready:
                context = "Aveugle" if s.grid.blind else "Direct"
                self.state.configure(text=f"{context}   ·   Rév. {s.grid.revision}   ·   "
                                     f"{len(s.grid.points)} ID sélectionnés", fg=LIVE)
            else:
                self.state.configure(text="Actualisation ou relecture nécessaire", fg=GOLD)
        if self.review and not self.valid(self.review[0]):
            self.forget()
            self.say("Proposition périmée ou contexte modifié. Aucun envoi.", ERROR)
        if self.task:
            req, out = self.task
            if not self.valid(req):
                self.forget()
                self.say("Contrôle périmé. Relire la sélection et le patch.", ERROR)
            else:
                try:
                    plan, error = out.get_nowait()
                except Empty:
                    pass
                else:
                    self.task = None
                    if error:
                        self.say(error, ERROR)
                    elif not req.first:
                        self.review = (req, plan)
                        self.say(plan.choice.question, GOLD)
                    else:
                        try:
                            self.deliver(req, plan)
                        except (OSError, ValueError, RuntimeError) as exc:
                            self.say(str(exc), ERROR)
        self.controls()
