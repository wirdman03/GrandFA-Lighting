"""Comparer, sans transfert, les fonctions de deux modes à niveaux logiques constants."""
from dataclasses import dataclass
from pathlib import Path
from queue import SimpleQueue
from threading import Thread, Lock
from time import monotonic
import tkinter as tk
from tkinter import filedialog, ttk

if __package__:
    from .exchange import Fixture, inspect_archive
    from .gdtf_catalog import FILENAME, Snapshot, Store, prepare
    from .gridview import watch_write
    from .local_files import LocalSetting
    from .patchbay import BG, FIELD, INK, DIM, GOLD, ERROR
else:
    from exchange import Fixture, inspect_archive
    from gdtf_catalog import FILENAME, Snapshot, Store, prepare
    from gridview import watch_write
    from local_files import LocalSetting
    from patchbay import BG, FIELD, INK, DIM, GOLD, ERROR


_READER = Lock()


def code(channel, level):
    if type(level) is not int or not 0 <= level <= 65535:
        raise ValueError("Niveau absolu entre 0 et 65 535 attendu.")
    return level if channel.bits == 16 else (level + 128) // 257


def controller(fixture, channel):
    cond = channel.report.condition
    if not cond:
        return None
    found = [c for c in fixture.channels if c.report.node == cond.channel]
    if len(found) != 1 or found[0].bits != cond.bits:
        raise ValueError("Maître absent ou ambigu.")
    return found[0]


def meaning(part):
    return part.function, part.label, part.wheel, part.slot, part.slot_name


def _condition_key(part):
    # Garder l’écriture d’origine au catalogue, comparer les bornes réellement décodées.
    c = part.condition
    return (c.reference, c.bits, c.first, c.last) if c else None


def describe(fixture, channel, master, level, control):
    def line(ch, value, part):
        slot = f" · {part.wheel} position {part.slot or '—'} {part.slot_name}" if part.wheel else ""
        addresses = " + ".join(map(str, ch.addresses))
        return (f"{ch.target} · U{fixture.universe} · {addresses} · {ch.bits} bits · code {value} "
                f"({part.first}–{part.last}) · {part.function} · {part.label or '—'}{slot}")

    text = [f"{fixture.mode} · empreinte {fixture.fingerprint[:16]}"]
    m = code(master, control) if master else None
    if master and master.report.condition:
        ref = master.report.condition.channel
        text.append(f"{master.target} · code {m} · fonction du maître inconnue sans {ref}")
    elif master:
        text.append(line(master, m, master.locate(m)))
    value = code(channel, level)
    part = channel.locate(value, m)
    text.append(part.condition.caption if master else "Sans condition")
    text.append(line(channel, value, part))
    return "\n".join(text)


@dataclass(frozen=True)
class Comparison:
    details: tuple
    differences: tuple
    alerts: tuple
    master: str


def compare_modes(before, after, attr, level, control):
    if before.ident != after.ident or before.revision is None or after.revision is not None:
        raise ValueError("Fiche du patch et proposition du même ID attendues.")
    fixtures = before, after
    channels = tuple(f.channel(attr) for f in fixtures)
    masters = tuple(controller(f, ch) for f, ch in zip(fixtures, channels))
    targets = {m.target for m in masters if m}
    if len(targets) > 1:
        raise ValueError(f"Maître différent ({masters[0].target} → {masters[1].target}). "
                         "Impossible de supposer le même niveau sur deux attributs.")
    if not targets:
        raise ValueError("Aucun des deux canaux ne dépend d’un maître.")
    values = tuple(code(c, level) for c in channels)
    selected = tuple(c.locate(v, code(m, control) if m else None)
                     for c, v, m in zip(channels, values, masters))
    alerts = []
    if meaning(selected[0]) != meaning(selected[1]):
        alerts.append("Fonction, sous-plage ou roue différente")
    if _condition_key(selected[0]) != _condition_key(selected[1]):
        alerts.append("Condition différente")
    if channels[0].levels(selected[0]) != channels[1].levels(selected[1]):
        alerts.append("Plage de niveaux différente")
    if channels[0].bits != channels[1].bits:
        alerts.append(f"{attr} de {channels[0].bits} à {channels[1].bits} bits")
    cascade = any(m and m.report.condition for m in masters)
    if cascade:
        alerts.append("Maître en cascade · comparaison du canal choisi uniquement")
    if all(masters):
        a, b = masters
        if a.bits != b.bits:
            alerts.append(f"Maître de {a.bits} à {b.bits} bits")
        if not cascade:
            left, right = a.locate(code(a, control)), b.locate(code(b, control))
            if meaning(left) != meaning(right):
                alerts.append("Fonction, sous-plage ou roue du maître différente")
            if a.levels(left) != b.levels(right):
                alerts.append("Plage de niveaux du maître différente")
    # Entre deux seuils du maître, la plage dépendante à niveau fixe est constante.
    # Pour le maître 8 bits inclure toute la préimage de l'arrondi du moteur.
    starts = {0, 65536}
    for ch, master in zip(channels, masters):
        if master:
            starts.update(master.report.levels(p.condition)[0] for p in ch.report.ranges)
    cuts = sorted(starts)
    differences = []
    for first, following in zip(cuts, cuts[1:]):
        old, new = (ch.locate(v, code(m, first) if m else None)
                    for ch, v, m in zip(channels, values, masters))
        if meaning(old) != meaning(new):
            if differences and differences[-1][1] == first-1:
                first = differences.pop()[0]
            differences.append((first, following-1))
    details = tuple(describe(f, ch, m, level, control)
                    for f, ch, m in zip(fixtures, channels, masters))
    return Comparison(details, tuple(differences), tuple(alerts), targets.pop())


def stamps(paths):
    return tuple((s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                 for s in (p.lstat() for p in paths))


@dataclass(frozen=True)
class Sources:
    before: object
    target: object
    report: object
    indices: tuple
    paths: tuple
    marks: tuple

    def check(self):
        if stamps(self.paths) != self.marks:
            raise ValueError("Catalogue ou fichier modifié. Rouvrir la comparaison.")

    def resolve(self, index):
        if type(index) is not int or index not in self.indices:
            raise ValueError("Choisir explicitement un mode cible de la liste.")
        f = self.target
        plan = prepare(self.report, f.ident, f.universe, f.start, index=index)
        if not plan.simple or plan.entries[0].mode.blocks[0].profile != f.token:
            raise ValueError("Mode différent de la proposition.")
        return plan.lookup(f.ident)


def read_sources(directory, path, revision, source, target):
    if path.suffix.lower() != ".gdtf" or source.ident != target.ident:
        raise ValueError("Fichier GDTF et deux modes du même ID attendus.")
    paths = (Path(directory)/FILENAME, path)
    if not paths[0].exists():
        raise ValueError("Associer le mode actuel dans Plages GDTF avant de comparer.")
    marks = stamps(paths)
    store = Store(directory)
    if store.error:
        raise ValueError(store.error)
    # Le pupitre exclut ici les fiches importées avec métadonnées de scène.
    bare = Fixture(source.ident, source.universe, source.start, source.token)
    before = store.catalog.lookup(Snapshot(revision, [bare]), source.ident, revision=revision)
    raw = LocalSetting(path, 64*1024*1024).read()
    if not raw:
        raise ValueError("Fichier GDTF absent.")
    report = inspect_archive(raw)
    if report.scene:
        raise ValueError("Sélectionner un GDTF simple.")
    indices = tuple(i for i, item in enumerate(report.items)
                    if not (item.error or item.blocks or item.multi) and item.profile == target.token)
    if not indices:
        raise ValueError("Aucun mode simple accepté avec exactement les attributs et offsets proposés.")
    result = Sources(before, target, report, indices, paths, marks)
    result.check()
    return result


def work(out, fn, args):
    # Aucun objet Tk ou accès au transport dans ce fil.
    if not _READER.acquire(blocking=False):
        out.put((None, "Lecture précédente encore en cours. Réessayer."))
        return
    try:
        out.put((fn(*args), None))
    except (OSError, ValueError, TypeError, OverflowError, RuntimeError) as exc:
        out.put((None, str(exc)[:220] or "Lecture impossible."))
    finally:
        _READER.release()


def analyze(sources, index, attr, level, control):
    sources.check()
    after = sources.resolve(index)
    result = compare_modes(sources.before, after, attr, level, control)
    sources.check()
    return result


def context(owner):
    rows = owner.tree.selection()
    if (not owner.connected() or not owner.ready or owner.pending or owner.asking or owner.editor
            or (owner.plan and not owner.checked) or len(rows) != 1):
        raise ValueError("Choisir une ligne du patch ou du lot vérifié.")
    scan = owner.scan
    ident = int(rows[0])
    if ident in scan.imported or ident in scan.cells or ident in scan.sections:
        raise ValueError("Comparaison réservée aux modes simples sans métadonnées de scène.")
    feed = getattr(getattr(owner.desk, "readout", None), "feed", None)
    if feed and feed.process is owner.session and feed.floor > scan.revision:
        raise ValueError("Révision dépassée. Relire le patch.")
    source = scan.fixtures[ident]
    target = owner.arrivals[ident] if owner.plan else source._replace(token=owner.target(source))
    return (id(scan), id(owner.plan), owner.values(), scan.revision, source, target)


def open_review(owner):
    if owner.review:
        owner.review.win.lift()
        return
    try:
        key = context(owner)
        name = filedialog.askopenfilename(parent=owner.win, title="Mode GDTF proposé",
                                          filetypes=[("Projecteur GDTF", "*.gdtf")])
        if not name or owner.closed:
            return
        if key != context(owner):
            raise ValueError("Proposition modifiée. Reprendre la comparaison.")
        owner.review = Review(owner, key, Path(name))
    except (ValueError, OSError, tk.TclError) as exc:
        if not owner.closed:
            owner.say(str(exc), GOLD)


class Review:
    def __init__(self, owner, key, path):
        self.owner, self.key = owner, key
        rev, source, target = key[-3:]
        self.timer = self.sources = self.result = self.job = None
        w = self.win = tk.Toplevel(owner.win, bg=BG, padx=12, pady=12)
        w.title("GrandFA   /   Fonctions avant remplacement")
        w.geometry("820x540")
        w.minsize(640,450)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda _: self.close())
        w.bind("<Unmap>", lambda e: self.close() if e.widget is w and self.owner.review is self else None)
        state = "Lot vérifié" if owner.plan else "Simulation à l’adresse actuelle"
        tk.Label(w, text=f"ID {source.ident}   ·   Rév. {rev}   ·   {state}   ·   Lecture seule",
                 bg=BG, fg=INK, font=("Helvetica",-17,"bold")).pack(anchor="w")
        tk.Label(w, text=f"Cible · {path.name}", width=1, anchor="w", bg=BG, fg=DIM).pack(fill="x")
        self.mode = ttk.Combobox(w, state="readonly")
        self.mode.pack(fill="x", pady=6)
        self.mode.bind("<<ComboboxSelected>>", self.select_mode)
        bar = tk.Frame(w,bg=BG)
        bar.pack(fill="x")
        self.attr = ttk.Combobox(bar, state="readonly", width=10)
        self.attr.pack(side="left")
        self.attr.bind("<<ComboboxSelected>>", self.select_attr)
        self.level, self.control = tk.StringVar(w), tk.StringVar(w)
        for variable, title in ((self.level, "Niveau"), (self.control, "Maître")):
            label = tk.Label(bar, text=title, bg=BG, fg=DIM)
            label.pack(side="left", padx=5)
            ttk.Entry(bar, textvariable=variable, width=7).pack(side="left")
            watch_write(w, variable, self.clear)
        self.button = ttk.Button(bar, text="Comparer", command=self.compare)
        self.button.pack(side="right")
        w.bind("<Return>", lambda _: self.compare())
        tk.Label(w, text="Niveaux absolus de 0 à 65 535 avant corrections et mélange. "
                 "Aucune validation du mode physique.", bg=BG, fg=DIM, anchor="w",
                 wraplength=595, justify="left").pack(fill="x", pady=4)
        self.status = tk.Label(w, text="Lecture des deux fiches…", bg=BG, fg=INK,
                               wraplength=590, anchor="w", justify="left")
        self.status.pack(fill="x", pady=3)
        box = tk.Frame(w,bg=BG)
        box.pack(fill="both", expand=True)
        self.detail = tk.Text(box, wrap="word", bg=FIELD, fg=INK, padx=10, pady=8,
                              height=5, width=1, state="disabled", font=("Helvetica",-14))
        scroll = ttk.Scrollbar(box, command=self.detail.yview)
        scroll.pack(side="right", fill="y")
        self.detail.configure(yscrollcommand=scroll.set)
        self.detail.pack(fill="both", expand=True)
        ttk.Button(w, text="Fermer", command=self.close).pack(anchor="e", pady=4)
        self.start(read_sources, owner.desk.directory, path, rev, source, target)
        self.timer = w.after(40,self.tick)

    def start(self, fn, *args):
        out = SimpleQueue()
        self.deadline = monotonic()+15
        self.job = out
        for widget in (self.mode, self.attr, self.button):
            widget.state(["disabled"])
        Thread(target=work,args=(out,fn,args),daemon=True).start()

    def clear(self, *_):
        self.result = None
        self.detail.configure(state="normal")
        self.detail.delete("1.0","end")
        self.detail.configure(state="disabled")
        self.status.configure(text="Comparer les mêmes niveaux sur les deux modes.",fg=DIM)

    def select_mode(self, *_):
        self.clear()
        if not self.sources or self.mode.current() < 0:
            return
        s = self.sources
        after = s.report.items[s.indices[self.mode.current()]]
        self.channels = {c.target:c for c in after.channels}
        attrs = [c.target for c in s.before.channels if c.target in self.channels
                 and (c.report.condition or self.channels[c.target].condition)]
        self.attr.configure(values=attrs)
        self.attr.set("")
        if not attrs:
            self.status.configure(text="Aucun attribut conditionnel commun à comparer.",fg=GOLD)
            return
        self.attr.current(0)
        self.select_attr()

    def select_attr(self, *_):
        self.clear()
        self.level.set("")
        self.control.set("")
        attr = self.attr.get()
        source = self.sources.before.channel(attr).report
        target = self.channels[attr]
        refs = [c.condition.channel if c.condition else "libre" for c in (source,target)]
        self.status.configure(text=f"Maître actuel · {refs[0]}   /   proposé · {refs[1]}")

    def compare(self):
        if self.job or not self.sources:
            return
        self.clear()
        vals = [v.get().strip() for v in (self.level,self.control)]
        if self.mode.current() < 0 or not self.attr.get():
            self.status.configure(text="Choisir un mode et un attribut conditionnel.",fg=GOLD)
        elif any(not v.isascii() or not v.isdecimal() or len(v)>5 or int(v)>65535 for v in vals):
            self.status.configure(text="Deux niveaux entiers entre 0 et 65 535 attendus.",fg=GOLD)
        else:
            self.status.configure(text="Comparaison des branches…")
            self.request = vals
            self.start(analyze, self.sources, self.sources.indices[self.mode.current()],
                       self.attr.get(), *map(int,vals))

    def show(self, result):
        if self.request != [v.get().strip() for v in (self.level,self.control)]:
            return
        self.result = result
        total = sum(b-a+1 for a,b in result.differences)
        title = " · ".join(result.alerts) or "Aucun écart relevé pour ces deux niveaux"
        self.status.configure(text=title, fg=GOLD if result.alerts or total else INK)
        spans = ", ".join(str(a) if a==b else f"{a}–{b}" for a,b in result.differences)
        before, after = result.details
        text = (f"Actuel   /   {before}\n\nProposé   /   {after}\n\n"
                f"À {self.attr.get()} = {self.request[0]}, la fonction, la sous-plage ou la roue "
                f"diffère pour {total} niveaux de {result.master} sur 65 536.\n"
                f"Intervalles inclusifs du maître · {spans or 'aucun'}\n\n"
                "Des libellés identiques ne garantissent pas un même effet. "
                "Le remplacement conserve les niveaux et ne transfère pas la fiche GDTF.")
        self.detail.configure(state="normal")
        self.detail.insert("1.0",text)
        self.detail.configure(state="disabled")

    def tick(self):
        self.timer = None
        try:
            if self.key != context(self.owner):
                raise ValueError("Ligne ou lot modifié.")
            if self.sources:
                self.sources.check()
            if self.job and monotonic() >= self.deadline:
                raise ValueError("Délai de comparaison dépassé.")
            if self.job and not self.job.empty():
                item, error = self.job.get()
                self.job = None
                if error and not self.sources:
                    raise ValueError(error)
                for widget in (self.mode, self.attr, self.button):
                    widget.state(["!disabled"])
                if error:
                    self.status.configure(text=error,fg=GOLD)
                elif isinstance(item, Sources):
                    item.check()
                    self.sources = item
                    self.mode.configure(values=[item.report.items[i].mode for i in item.indices])
                    if len(item.indices) == 1:
                        self.mode.current(0)
                        self.select_mode()
                    else:
                        self.status.configure(text="Plusieurs modes correspondent. Choisir le mode cible.")
                else:
                    self.show(item)
        except (ValueError, OSError) as exc:
            self.close()
            self.owner.say(str(exc)[:190], ERROR)
            return
        self.timer = self.win.after(40 if self.job else 350,self.tick)

    def close(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.owner.review = self.job = self.sources = self.result = None
        self.win.destroy()
