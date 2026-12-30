"""Comparaison locale de deux contrats OSCQuery sur une revue déjà terminée."""
from collections import Counter
from dataclasses import dataclass, field, replace
import time
import tkinter as tk
from tkinter import ttk
from types import MappingProxyType

if __package__:
    from . import mapper_bindings as maps, query_catalog as catalog
    from .gridview import BG, DIM, FIELD, GOLD, INK, _button, _label, _row, number
    from .mapper_cues import _short, _value
    from .mapper_plan import REASONS, Line, _table, issues
else:
    import mapper_bindings as maps, query_catalog as catalog
    from gridview import BG, DIM, FIELD, GOLD, INK, _button, _label, _row, number
    from mapper_cues import _short, _value
    from mapper_plan import REASONS, Line, _table, issues


def _subset(source, paths):
    host = maps._identity(source)
    # Aucune valeur publiée ni méthode étrangère à la revue.
    return catalog.Catalog(host, MappingProxyType({
        path: replace(source.entries[path], current=None, description="")
        for path in paths if path in source.entries
    }))


def _host(host):
    return f"{host.name} · HTTP {host.ip}:{host.port} · UDP {host.osc_ip}:{host.osc_port}"


def _identity_changes(a, b):
    result = []
    if a.name != b.name:
        result.append("Nom du serveur")
    if (a.ip, a.port) != (b.ip, b.port):
        result.append("Adresse HTTP")
    if (a.osc_ip, a.osc_port) != (b.osc_ip, b.osc_port):
        result.append("Destination UDP")
    return tuple(result)


def _contract_changes(a, b):
    """Écarts publiés par position, indépendamment de la valeur de la cue."""
    if a is None or b is None:
        if a is not b:
            yield "Chemin disparu" if b is None else "Chemin apparu"
        return
    if maps._semantic(a.kind) != maps._semantic(b.kind):
        yield f"Type {a.kind or '—'} → {b.kind or '—'}"
        # Ne pas interpréter une balise de tableau ou une signature hors profil.
        if all(kind in catalog.KINDS | catalog.FLOAT_METHODS for kind in (a.kind, b.kind)):
            if len(a.kind) != len(b.kind):
                yield f"Nombre d’arguments {len(a.kind)} → {len(b.kind)}"
    if a.access != b.access:
        rights = ("aucun", "lecture", "écriture", "lecture et écriture")
        yield f"Accès {a.access} → {b.access} · {rights[a.access]} → {rights[b.access]}"
    if a.writable != b.writable:
        yield "Écriture indisponible" if not b.writable else "Écriture publiée"
    if a.critical != b.critical:
        yield "Livraison garantie exigée" if b.critical else "Livraison garantie retirée"
    if a.reason != b.reason and b.reason:
        yield b.reason
    if a.arguments and b.arguments:
        def signature(arg):
            return (arg.minimum, arg.maximum, frozenset(arg.values or ()),
                    arg.unit, arg.extended_type, arg.clipmode)
        before, after = (tuple(map(signature, item.arguments)) for item in (a, b))
        if before != after and Counter(before) == Counter(after):
            yield "Ordre des contrats modifié"
    if not a.arguments and not b.arguments:
        pairs = [("", a, b)]
    else:
        pairs = [(f"Arg. {i} · ", x, y) for i, (x, y) in enumerate(zip(a.arguments, b.arguments), 1)]
    for prefix, x, y in pairs:
        for key, name in (("minimum", "Minimum"), ("maximum", "Maximum"), ("unit", "Unité"),
                          ("extended_type", "Type étendu"), ("clipmode", "Limitation")):
            left, right = getattr(x, key), getattr(y, key)
            if left != right:
                before = repr(left) if left is not None else "—"
                after = repr(right) if right is not None else "—"
                yield f"{prefix}{name} {before} → {after}"
        left, right = set(x.values or ()), set(y.values or ())
        for values, label in ((left - right, "retirés"), (right - left, "ajoutés")):
            if values:
                yield f"{prefix}Choix {label} ({len(values)}) · exemple {min(values)!r}"


@dataclass(frozen=True, slots=True, repr=False)
class Reference:
    revision: int
    generation: int
    stamp: float
    cues: int
    source: catalog.Catalog
    lines: tuple[Line, ...]

    @classmethod
    def capture(cls, report, source, generation, stamp):
        lines = tuple(row for cue in report.cues for row in cue.rows)
        paths = dict.fromkeys(row.binding.path for row in lines)
        if not 1 <= len(report.cues) <= 64 or not 1 <= len(lines) <= 2048:
            raise ValueError("Choisir une revue complète contenant des paramètres.")
        return cls(report.revision, generation, maps._timestamp(stamp), len(report.cues),
                   _subset(source, paths), lines)


@dataclass(frozen=True, slots=True)
class Difference:
    line: Line = field(repr=False)
    changes: tuple = field(repr=False)
    issues_b: tuple

    @property
    def alert(self):
        return bool(self.changes or self.line.issues or self.issues_b)

    @property
    def state(self):
        if self.line.issues:
            return "Déjà en écart" if self.issues_b else "Écart en A"
        if self.issues_b:
            return "Rupture"
        return "À vérifier" if self.changes else "Pas d’écart Q1"


def differences(reference, source):
    """Une ligne par occurrence. Aucun rapprochement par similarité de nom."""
    old = reference.source
    host = _identity_changes(old.host, maps._identity(source))
    changes, checked = {}, {}
    for line in reference.lines:
        binding = line.binding
        path = binding.path
        if path not in changes:
            changes[path] = host + tuple(_contract_changes(old.entries.get(path), source.entries.get(path)))
        if binding not in checked:
            checked[binding] = issues(binding, source)
        yield Difference(line, changes[path], checked[binding])


def _value_problems(source, binding):
    entry = source.entries.get(binding.path)
    if (entry and entry.writable and entry.arguments and maps.KINDS[binding.kind] == entry.kind):
        for i, (arg, value) in enumerate(zip(entry.arguments, binding.value, strict=True), 1):
            try:
                catalog.validate(arg, value)
            except ValueError as exc:
                yield f"B · argument {i} · {exc}"


def _issue_text(reasons):
    return ", ".join(REASONS[k] for k in reasons) or "pas d’écart Q1"


class Contracts:
    """A reste historique après coupure. B ne peut jamais servir à l'activation."""
    def __init__(self, plan):
        self.plan = plan
        self.ref = Reference.capture(plan.report, plan.source, plan.key[0], plan.bridge.read_at)
        self.process = plan.process
        self.pinned = self.last = time.monotonic()
        self.job = self.iterator = self.key = self.source = None
        self.rows = self.visible = ()
        self.alerts = self.closed = False
        self.win = w = tk.Toplevel(plan.win, bg=BG, padx=10, pady=8)
        w.title("GrandFA   /   MadMapper · contrats des paramètres")
        w.geometry("940x564")
        w.minsize(804, 490)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda _: self.close())
        w.bind("<Destroy>", self._destroy, add="+")
        head = _row(w)
        ref = self.ref
        _label(head, f"A · rév. {ref.revision} · génération {ref.generation} · {ref.cues} cues"
               f" · {len(ref.lines)} lignes", INK, -14, width=1, anchor="w").pack(
                   side="left", expand=True, fill="x")
        _button(head, "Fermer", self.close).pack_configure(side="right")
        self.hosts = []
        for side in ("A", "B"):
            row = _row(w)
            _label(row, side, INK, -14).pack(side="left", padx=4)
            var = tk.StringVar(w)
            ttk.Entry(row, textvariable=var, state="readonly", exportselection=False).pack(
                side="left", fill="x", expand=True)
            self.hosts.append(var)
        self.hosts[0].set(_host(ref.source.host))
        row = _row(w)
        self.compare_button = _button(row, "Comparer B", self.compare)
        self.filter_button = _button(row, "Écarts seuls", self.toggle)
        self.summary = _label(row, color=GOLD, size=-13, width=1, anchor="w")
        self.summary.pack(side="left", fill="x", expand=True)
        _label(_row(w), "Paramètres seuls. Admissions passées de A. Aucune sortie autorisée ou coupée ici.", DIM, -13).pack(side="left")
        detail = tk.Frame(w, bg=BG)
        detail.pack(side="bottom", fill="x")
        self.details = tk.Listbox(detail, bg=FIELD, fg=INK, width=1, height=7, exportselection=False,
                                  font=("Helvetica", -14), relief="flat")
        for orient, side, fill, axis in (("horizontal", "bottom", "x", "x"), ("vertical", "right", "y", "y")):
            bar = ttk.Scrollbar(detail, orient=orient, command=getattr(self.details, axis+"view"))
            bar.pack(side=side, fill=fill)
            self.details.configure(**{axis+"scrollcommand": bar.set})
        self.details.pack(fill="both", expand=True)
        self.table = _table(w, (("Cue", 86), ("N°", 43), ("Chemin", 176), ("Admis en A", 96),
                                ("Bilan", 135), ("Premier écart", 192)), 4)
        self.table.bind("<<TreeviewSelect>>", self.inspect)
        self.reset("Dans la passerelle, lire B puis choisir Comparer B ici.")

    def reset(self, text):
        if self.job:
            self.win.after_cancel(self.job)
        self.job = self.iterator = self.key = self.source = None
        self.rows = self.visible = ()
        self.alerts = False
        self.table.delete(*self.table.get_children())
        self.details.delete(0, "end")
        self.hosts[1].set("")
        self.summary.configure(text=text)
        self.filter_button.configure(text="Écarts seuls", state="disabled")
        self.compare_button.configure(state="normal")

    def candidate(self):
        b = self.plan.bridge
        if b.blocked or b.pending or b.expected or self.plan.panel.sending or self.plan.change:
            raise ValueError("Lecture indisponible. Vérifier la passerelle.")
        stamp = maps._timestamp(b.read_at)
        if not self.pinned <= stamp <= self.last or stamp <= self.ref.stamp:
            raise ValueError("Relire un catalogue B après la revue A.")
        source = self.plan.panel._catalog()
        host = maps._identity(source)
        if host.ip != b.http_ip.get() or host.port != number(b.http_port.get(), "Port", 1):
            raise ValueError("Vérifier la cible HTTP.")
        return source, (stamp, b.serial, b.state.generation if b.state else None)

    def verify(self):
        if self.closed:
            return False
        now, p = time.monotonic(), self.plan
        if (not p.panel._online() or self.process is not p.panel.desk.proc
                or p.panel.last_revision != self.ref.revision or now < self.last
                or now - self.ref.stamp >= maps.LIFETIME):
            self.close()
            p.say("Référence A périmée. Reprendre la revue.", GOLD)
            return False
        self.last = now
        if self.source is not None:
            try:
                source, key = self.candidate()
                if source is self.source and key == self.key:
                    return True
            except ValueError:
                pass
            self.reset("Catalogue ou cible modifiés. Comparer à nouveau.")
            return False
        return True

    def compare(self):
        if self.job or not self.verify():
            return
        self.reset("Comparaison locale…")
        try:
            self.source, self.key = self.candidate()
        except ValueError:
            self.summary.configure(text="Vérifier la cible et lire B dans la passerelle.")
            return
        self.hosts[1].set(_host(self.source.host))
        self.compare_button.configure(state="disabled")
        self.iterator = differences(self.ref, self.source)
        self.rows = []
        self._step()

    def _step(self):
        self.job = None
        if not self.verify() or not self.iterator:
            return
        deadline = time.monotonic() + .008
        for _ in range(64):
            row = next(self.iterator, None)
            if row is None:
                self.iterator = None
                self.rows = tuple(self.rows)
                self.compare_button.configure(state="normal")
                self.filter_button.configure(state="normal")
                self.display()
                return
            self.rows.append(row)
            if time.monotonic() >= deadline:
                break
        self.job = self.win.after(5, self._step)

    def toggle(self):
        if self.verify() and self.rows and not self.iterator:
            self.alerts = not self.alerts
            self.display()

    def display(self):
        self.table.delete(*self.table.get_children())
        self.details.delete(0, "end")
        self.visible = tuple(d for d in self.rows if not self.alerts or d.alert)
        self.filter_button.configure(text="Tout afficher" if self.alerts else "Écarts seuls")
        broken = [r for r in self.rows if not r.line.issues and r.issues_b]
        historical = sum(d.line.admitted for d in broken)
        self.summary.configure(text=f"Ruptures {len(broken)} · admises en A {historical} · "
                               f"écarts {sum(d.alert for d in self.rows)} / {len(self.rows)}")
        for i, d in enumerate(self.visible):
            line = d.line
            changes = d.changes or tuple(REASONS[k] for k in d.issues_b or line.issues)
            tag = "critical" if line.admitted and d.issues_b else "alert" if d.alert else ""
            self.table.insert("", "end", iid=str(i), tags=(tag,) if tag else (),
                              values=(line.cue, line.binding.index, _short(line.binding.path, 42),
                                      "Oui" if line.admitted else "Non", d.state,
                                      _short(changes[0], 45) if changes else "—"))
        if self.visible:
            self.table.selection_set("0")
            self.inspect()

    def inspect(self, _=None):
        if not self.verify():
            return
        self.details.delete(0, "end")
        d = self.plan._selected(self.table, self.visible)
        if not d:
            return
        line = d.line
        self.details.insert("end", line.binding.path, f"Valeur de cue · {line.binding.kind} · {_value(line.binding)}",
                            f"A · {_issue_text(line.issues)}", f"B · {_issue_text(d.issues_b)}",
                            *_value_problems(self.source, line.binding), *d.changes)
        self.details.xview_moveto(0)
        self.details.yview_moveto(0)

    def _destroy(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.job:
            self.win.after_cancel(self.job)
        self.ref = self.source = self.iterator = self.job = self.key = self.process = None
        self.rows = self.visible = ()
        self.plan.contracts = None
        if not self.plan.closed and self.plan.contract_button.winfo_exists():
            self.plan._contract_state()
        if destroy:
            self.win.destroy()
