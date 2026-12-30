"""ArtSync pour une entrée unicast déclarée. Aucun échange réseau dans l’interface."""
from typing import NamedTuple
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import net_dmx as net
else:
    import net_dmx as net

STATES = {"ASYNC": "Direct", "SYNC": "Groupé", "FAULT": "Défaut"}


class Record(NamedTuple):
    slot: int
    generation: int
    mode: str
    age: int | None
    pending: int
    markers: int
    batches: int
    discarded: int
    timeouts: int


class Request(NamedTuple):
    tag: int
    context: tuple
    deadline: float
    verify: int | None


def eligible(spec):
    return spec.protocol == "ARTNET" and spec.direction == "IN"


def check_peers(spec, view):
    if not eligible(spec):
        raise ValueError("ArtSync exige une entrée Art-Net.")
    for n, flow in view.slots.items():
        other = flow.spec
        if n == spec.slot or not eligible(other) or flow.state == "READY":
            continue
        if (other.local_socket == spec.local_socket
                or (other.first <= spec.last and spec.first <= other.last)):
            raise ValueError(f"Adresse locale ou univers partagés avec l’entrée {n}. Couper cette ligne avant ArtSync.")


def parse(fields, view):
    """Valider tout le relevé contre la génération des entrées affichées."""
    if len(fields) != 2 or fields[0] != f"revision={view.revision}":
        raise ValueError("Révision ArtSync différente. Actualiser les lignes.")
    raw = net.take(fields[1], "inputs")
    if raw == "-":
        return ()
    rows = []
    for token in raw.split(","):
        values = token.split("@")
        if len(values) != 9:
            raise ValueError("Ligne ArtSync incomplète.")
        slot = net.number(values[0], "Ligne", 1, 16)
        generation = net.number(values[1], "Génération", 1, view.revision)
        flow = view.slots.get(slot)
        if (not flow or (rows and slot <= rows[-1].slot) or flow.generation != generation
                or not eligible(flow.spec) or flow.state == "READY"):
            raise ValueError("Entrée ArtSync absente, périmée ou dans le désordre.")
        check_peers(flow.spec, view)
        mode = values[2]
        if mode not in STATES or (mode == "FAULT") != (flow.state == "FAULT"):
            raise ValueError("État ArtSync différent du relevé des lignes.")
        age = None if values[3] == "-" else net.number(values[3], "Âge", 0, net.MAX)
        pending = net.number(values[4], "En attente", 0, flow.spec.last-flow.spec.first+1)
        markers, batches, discarded, timeouts = (net.number(x, "Compteur", 0, net.MAX) for x in values[5:])
        if ((age is None) != (markers == 0) or (mode != "SYNC" and pending)
                or (mode == "SYNC" and (age is None or age >= 4000))
                or (mode == "ASYNC" and age is not None and age < 4000)
                or batches > markers or timeouts > markers):
            raise ValueError("Compteurs ArtSync incohérents.")
        rows.append(Record(slot, generation, mode, age, pending, markers, batches, discarded, timeouts))
    return tuple(rows)


class Panel:
    def __init__(self, owner, frame, footer):
        self.owner, self.frame = owner, frame
        self.request = self.sample = None
        self.until = self.next = self.at = 0
        self.option = tk.BooleanVar(owner.win)
        self.box = ttk.Checkbutton(footer, text="Grouper avec ArtSync", variable=self.option,
                                   command=self.choose)
        bar = net._row(frame, 0)
        self.read = net._button(bar, "Lire ArtSync", self.ask)
        self.watch = net._button(bar, "Suivre 60 s", self.toggle)
        self.state = net.caption(bar, "", net.DIM, 12, width=1)
        self.state.pack_configure(fill="x", expand=True)
        columns = (("Entrée", 60), ("Gén.", 54), ("Univers", 94), ("Mode", 78), ("Âge ms", 77),
                   ("Attente", 73), ("Repères", 83), ("Lots", 76), ("Écartés", 78), ("Pertes", 72))
        area = net._row(frame, 1)
        style = ttk.Style(owner.win)
        style.configure("ArtSync.Treeview", rowheight=22, font=("Helvetica", -13))
        style.configure("ArtSync.Treeview.Heading", font=("Helvetica", -12, "bold"))
        table = self.table = ttk.Treeview(area, columns=tuple(k for k, _ in columns),
                                          show="headings", height=3, selectmode="browse",
                                          style="ArtSync.Treeview")
        for key, width in columns:
            table.column(key, width=width, minwidth=32, anchor="center")
            table.heading(key, text=key)
        bar = ttk.Scrollbar(area, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        self.detail = net._label(frame, "", net.DIM, 12, anchor="w", justify="left",
                                 height=2, width=1, wraplength=855)
        self.detail.pack(fill="x")
        self.table.bind("<<TreeviewSelect>>", self.describe)
        self.reset()

    def visible(self):
        return self.owner.book.select() == str(self.frame)

    def status(self, message, color=net.DIM):
        self.state.configure(text=message, fg=color)

    def controls(self, available):
        net.enable(self.read, available and not self.request)
        net.enable(self.watch, self.until or (available and not self.request))
        self.watch.configure(text="Arrêter le suivi" if self.until else "Suivre 60 s")

    def offer(self, plan):
        p = self.owner
        active = bool(plan and plan.verb == "ARM" and eligible(plan.value))
        if active:
            if not self.box.winfo_manager():
                self.box.pack(side="right", before=p.notice, padx=(4, 8), ipady=3)
            p.notice.configure(wraplength=625)
        else:
            if self.box.winfo_manager():
                self.box.pack_forget()
                if not p.announcement.winfo_manager():
                    p.notice.configure(wraplength=880)
            self.option.set(False)
        net.enable(self.box, active and p.ready)

    def choose(self):
        p = self.owner
        plan = p.stage
        if (not p.connected() or not p.ready or not plan or plan.verb != "ARM"
                or not eligible(plan.value)):
            self.option.set(False)
            return
        try:
            if net.time.monotonic() >= plan.expires:
                raise ValueError("Confirmation expirée. Reprendre la préparation.")
            updated = p.order("ARM", plan.expires)
            if plan != updated._replace(line=plan.line):
                raise ValueError("L’entrée a changé. Relire la configuration.")
        except ValueError as exc:
            p.cancel()
            p.say(str(exc), net.ERROR)
            return
        p.stage, p.checked = updated, False
        p.say("ArtSync unicast. Exiger tous les univers numérotés, retour direct après 4 s sans repère."
              if updated.grouped else "Entrée Art-Net directe. Relire la demande avant confirmation.", net.GOLD)
        p.query(passive=True)

    def describe(self, _=None):
        choice = self.table.selection()
        record = next((r for r in self.sample or () if choice == (str(r.slot),)), None)
        if not record:
            self.detail.configure(text="À l’armement d’une entrée Art-Net, cocher « Grouper avec ArtSync »."
                                  " Le pair doit fournir des univers numérotés et des repères unicast."
                                  " Après 4 s sans repère, les niveaux reviennent en direct.", fg=net.DIM)
            return
        flow = self.owner.view.slots[record.slot]
        s = flow.spec
        self.detail.configure(text=f"Nº {s.slot} · {s.path} · Source {s.source} · {s.span}\n"
                              f"Repères {record.markers} · Lots remis au rendu {record.batches} · "
                              f"Lots écartés {record.discarded} · Pertes de synchronisation {record.timeouts}",
                              fg=net.ERROR if record.mode == "FAULT" else net.DIM)

    def reset(self, text="Lire les entrées ArtSync pour voir les derniers repères.", error=False):
        self.until = self.next = self.at = 0
        self.request = self.sample = None
        self.table.delete(*self.table.get_children())
        self.describe()
        self.status(text, net.ERROR if error else net.DIM)

    def stop(self):
        if self.request and self.request.verify:
            return  # La vérification de l’armement survit au changement d’onglet.
        if self.until or self.request:
            self.reset("Suivi arrêté. La réception réseau reste inchangée.")
            self.owner.controls()

    def toggle(self):
        if self.until:
            self.stop()
        elif self.visible() and not self.request:
            self.until = net.time.monotonic()+60
            if not self.ask():
                self.until = 0

    def ask(self, verify=None):
        p = self.owner
        if (not p.connected() or not p.ready or self.request or p.sending or p.expected or p.stage
                or (not verify and (not self.visible() or (p.pending and not p.pending.passive)))):
            return False
        tag = next(net.TAGS) & net.MAX
        self.request = Request(tag, p.view.context, net.time.monotonic()+2, verify)
        self.status("Vérification de l’armement…" if verify else "Lecture du moteur…")
        p.controls()
        p.desk.dispatch(f"NET ARTSYNC {tag}")
        return True

    def fail(self, message):
        p = self.owner
        if self.request and self.request.verify:
            p.say("Réception possible, ArtSync non confirmé. " + message, net.ERROR)
        self.reset(message, True)
        p.controls()

    def tick(self, now):
        if self.request and now >= self.request.deadline:
            self.fail("Délai dépassé. Relire les lignes et ArtSync.")
        elif self.until and (now >= self.until or not self.visible()):
            self.stop()
        elif self.until and not self.request and now >= self.next:
            self.ask()
        elif self.sample is not None and not self.request:
            if now-self.at >= 10:
                self.reset("Relevé périmé. Relire les entrées ArtSync.")
            else:
                follow = f" · suivi {int(self.until-now+.999)} s" if self.until else ""
                count = len(self.sample)
                label = "Aucune entrée" if not count else f"{count} entrée" + ("s" if count > 1 else "")
                self.status(f"{label} · relevé il y a {now-self.at:.1f} s{follow}")

    def receive(self, message, parts):
        p, pending = self.owner, self.request
        if not pending or len(parts) < 4 or parts[3] != f"#{pending.tag}":
            return
        now = net.time.monotonic()
        try:
            if (len(message) > 4096 or parts[0] != "OK" or now >= pending.deadline
                    or pending.context != p.view.context or not p.ready):
                raise ValueError("Réponse ArtSync refusée ou périmée. Actualiser les lignes.")
            rows = parse(parts[4:], p.view)
            old = {r.slot: r for r in self.sample or ()}
            for r in rows:
                before = old.get(r.slot)
                if before and any(n < m for n, m in zip(r[5:], before[5:])):
                    raise ValueError("Compteurs ArtSync en recul. Relire les lignes.")
            if self.sample is not None and set(old) != {r.slot for r in rows}:
                raise ValueError("Les entrées ArtSync ont changé. Relire les lignes.")
            if pending.verify:
                row = next((r for r in rows if r.slot == pending.verify), None)
                if not row or row.mode == "FAULT":
                    raise ValueError("Vérifier la ligne et couper si nécessaire.")
                mode = "lot synchronisé" if row.mode == "SYNC" else "direct en attente de repère"
                p.say(f"Ligne {pending.verify} armée avec ArtSync · {mode}.", net.LIVE)
        except ValueError as exc:
            self.fail(str(exc))
            return
        self.request = None
        self.at, self.next, self.sample = now, now+.5, rows
        for r in rows:
            spec = p.view.slots[r.slot].spec
            age = "—" if r.age is None else str(r.age)
            width = spec.last-spec.first+1
            values = (r.slot, r.generation, f"{spec.first}–{spec.last}", STATES[r.mode], age,
                      f"{r.pending}/{width}", *r[5:])
            key = str(r.slot)
            if self.table.exists(key):
                self.table.item(key, values=values)
            else:
                self.table.insert("", "end", iid=key, values=values)
        if rows and not self.table.selection():
            self.table.selection_set(str(rows[0].slot))
        self.describe()
        self.tick(now)
        p.controls()
