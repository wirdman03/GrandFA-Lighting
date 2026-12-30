"""Local JSON templates for an invited operator. Only typed, resolved rows leave Tk."""
from dataclasses import dataclass
import re
import tkinter as tk
from tkinter import filedialog

if __package__:
    from . import surface_cue_number as cue_number
    from . import collaboration as shared, extensions
    from .action_editor import Preview
    from .gridview import (PANEL, DIM, ERROR, GOLD, LIVE, _button, _field, _label, _row, watch_write)
else:
    import surface_cue_number as cue_number
    import collaboration as shared
    import extensions
    from action_editor import Preview
    from gridview import (PANEL, DIM, ERROR, GOLD, LIVE, _button, _field, _label, _row, watch_write)


def _level(word, signed):
    if not re.fullmatch(r"[+-]?[0-9]{1,5}" if signed else r"[0-9]{1,5}", word):
        raise ValueError("Niveau entier attendu, avec signe facultatif pour ADJUST.")
    return str(int(word))


def _blind(line):
    words = line.split()
    match words:
        case ["RESET", attr]:
            spec = "-"
        case ["ADJUST", attr, "OFF"]:
            spec = "OFF"
        case [("SET" | "ADJUST"), attr, n]:
            spec = _level(n, words[0] == "ADJUST")
        case [("SET" | "ADJUST"), attr, start, "THRU", end]:
            spec = ":".join(_level(v, words[0] == "ADJUST") for v in (start, end))
        case ["SELECT", *_]:
            raise ValueError("Retirer SELECT du modèle. Le maître choisit les appareils en aveugle.")
        case _:
            raise ValueError("Seuls SET, ADJUST et RESET sont proposés en aveugle.")
    return shared.model_command(words[0], attr, spec)


def _sheet(line, sheet):
    """Require the actual statement to match an explicit target in the page just read."""
    words = line.split()
    match words:
        case ["LABEL", ("SEQ" | "CUE") as what, target, value]:
            kind = "LABEL_" + what
        case ["LABEL", "PART", cue, part, value]:
            kind, target = "LABEL_PART", f"{cue}:{part}"
        case ["CUE_TIME", target, fade, delay]:
            kind, value = "CUE_TIME", f"{fade}:{delay}"
        case ["PARTTIME", cue, part, fade, delay]:
            kind, target, value = "PARTTIME", f"{cue}:{part}", f"{fade}:{delay}"
        case [("FOLLOW" | "TRACKING") as kind, target, value]:
            pass
        case _:
            raise ValueError("Action absente des éditions de feuille autorisées.")
    # The writer will supply the true previous value, including existing parts.
    effect = shared._effect(f"{kind}@{target}@{value}@{value}")
    address = target.split(":")
    if (address[0] != str(sheet.sequence)
            or (len(address) > 1 and cue_number.parse_wire(address[1]) not in sheet.rows)):
        raise ValueError("Cible absente de la page lue. Relire la séquence et la page voulues.")
    args = target.rsplit(":", 1) if kind in ("PARTTIME", "LABEL_PART") else [target]
    canonical = " ".join((kind.replace("LABEL_", "LABEL "), *args, value.replace(":", " ")))
    if canonical != line:
        raise ValueError("Séparer les arguments et utiliser des numéros canoniques.")
    return effect


@dataclass(frozen=True)
class Plan:
    session: int
    revision: int
    commands: tuple[str, ...]
    body: str
    targets: str
    warning: str


def resolve(template, values, role, source):
    if role not in ("MODEL", "EDIT") or source is None:
        raise ValueError("Relire le périmètre autorisé.")
    commands = template.resolve(values)
    if len(commands) > 16:
        raise ValueError("Les propositions comportent au plus 16 actions. Aucun découpage automatique.")
    if role == "MODEL":
        if not isinstance(source, shared.Scope):
            raise ValueError("Sélection aveugle absente.")
        commands = tuple(_blind(line) for line in commands)
        body = f"MODEL BLIND {source.targets} " + " ; ".join(commands)
        targets = f"Appareils en aveugle   {source.targets}"
        warning = ("Seule la sélection aveugle autorisée sera visée. "
                   "Le maître vérifiera les valeurs et la distribution de sa grille.")
    else:
        effects = tuple(_sheet(line, source) for line in commands)
        body = " ; ".join(commands)
        targets = f"Feuille de la séquence {source.sequence}"
        warning = "Les noms sont publics dans cette session. " + shared.warning(effects)
    if not body.isascii() or not body.isprintable() or len(body) > 2048:
        raise ValueError("Lot trop long. Limite de 2 048 octets, sélection comprise.")
    return Plan(source.session, source.revision, commands, body, targets, warning)


class ModelPanel:
    """One immutable context per import. Reopening a file cannot submit a batch."""
    def __init__(self, guest, tab):
        self.guest = guest
        self.tab = tab
        self.scope = self.context = self.model = self.checked = self.current = None
        self.values = {}
        self.loading = False
        self.value = tk.StringVar(tab)
        tab.rowconfigure(0, weight=1)
        panels = []
        for i in range(2):
            tab.columnconfigure(i, weight=i+2)
            box = tk.Frame(tab, bg=PANEL, padx=12, pady=9)
            box.grid(row=0, column=i, sticky="nsew", padx=4)
            panels.append(box)
        left, right = panels
        _label(left, "Modèle local", size=16).pack(anchor="w")
        row = _row(left, 6)
        self.scope_button = _button(row, "Lire la sélection", self.read_scope, True)
        self.import_button = _button(row, "Importer JSON…", self.load, True)
        self.title = _label(left, color=LIVE, width=1, height=2, anchor="w", wraplength=315, justify="left")
        self.title.pack(fill="x")
        self.table = shared._tree(left, (("Clé", 82), ("Paramètre", 142), ("Valeur", 95)), 4)
        self.table.bind("<<TreeviewSelect>>", self._pick)
        self.hint = _label(left, color=DIM, size=12, width=1, height=3,
                           anchor="w", wraplength=312, justify="left")
        self.hint.pack(fill="x")
        row = _row(left)
        self.field = _field(row, self.value, 18, ("",), stretch=True)
        self.default_button = _button(row, "Par défaut", self.default)
        _label(right, "Proposition résolue", size=16).pack(anchor="w")
        self.targets = _label(right, color=GOLD, width=1, height=3, anchor="w",
                              wraplength=395, justify="left")
        self.targets.pack(fill="x")
        self.preview = Preview(right, compact=True)
        self.info = _label(right, color=DIM, size=12, width=1, height=4,
                           anchor="nw", justify="left", wraplength=410)
        self.info.pack(fill="x")
        row = _row(right)
        self.clear_button = _button(row, "Effacer", self.clear)
        self.verify_button = _button(row, "Vérifier", self.verify, True)
        self.submit_button = _button(row, "Proposer…", self.submit, True)
        watch_write(tab, self.value, self._changed)

    def _role(self):
        return self.guest.access.member.role if self.guest.access else None

    def _source(self):
        return self.scope if self._role() == "MODEL" else self.guest.sheet

    def _key(self):
        g = self.guest
        source = self._source()
        if not g._writer() or not source or source.revision != g.access.revision or source.session != g.access.session:
            return None
        return g.access.identity, source

    def _ready(self):
        return bool(self.model and self.context and self.context == self._key())

    def _prepared(self):
        g = self.guest
        if not self._ready() or not self.checked:
            return False
        m = g.access.member
        return (m.pending < 4 and m.last_nonce < shared.MAX and self.checked[0] == m.last_nonce+1
                and self.checked[1].revision == g.access.revision)

    def enable(self):
        g = self.guest
        role = self._role()
        permit = shared._permit
        self.scope_button.configure(text="Lire la sélection" if role == "MODEL" else "Vers la feuille")
        permit(self.scope_button, g._writer())
        permit(self.import_button, self._key())
        ready = self._ready()
        permit(self.clear_button, g._idle() and self.model)
        permit(self.verify_button, ready)
        permit(self.submit_button, self._prepared())
        permit(self.table, ready)
        permit(self.field, ready and self.current)
        permit(self.default_button, ready and self.current)

    def reset(self):
        self.scope = None
        self.clear()

    def release(self):
        """The parent window may already have destroyed its Tcl children."""
        self.scope = self.model = self.context = self.current = self.checked = None
        self.values.clear()
        self.preview.rows = ()
        # The guest owns this panel. Drop the reverse reference on close
        # so a transport thread cannot collect the retired Tk variables.
        self.guest = None

    def clear(self):
        self.checked = self.model = self.context = self.current = None
        self.values.clear()
        self.value.set("")
        self.field.configure(values=())
        self.table.delete(*self.table.get_children())
        self.title.configure(text="Aucun modèle importé")
        self.hint.configure(text="Choisir un modèle lanterne.actions local. Le fichier reste sur ce poste.")
        self.preview.show([("", "L’import ne transmet rien. Vérifier les valeurs avant de proposer un lot.", DIM)])
        self.info.configure(text="La validation finale appartient au maître.", fg=DIM)
        self.show_context()
        self.enable()

    def show_context(self):
        source = self._source()
        if self._role() == "MODEL":
            if not self.guest.model_current():
                text = "Révision modifiée. Demander une nouvelle attribution au maître."
            else:
                text = (f"R{source.revision}   ·   Aveugle   ·   ID {source.targets}" if source else
                        "Lire la sélection en aveugle avant l’import. Intensité et couleur uniquement.")
        else:
            text = (f"R{source.revision}   ·   Séquence {source.sequence}   ·   Page lue" if source else
                    "Lire la page souhaitée dans la feuille de conduite avant l’import.")
        self.targets.configure(text=text)

    def read_scope(self):
        if self.guest._writer():
            if self._role() == "MODEL":
                self.checked = None
                self.guest._send("STATUS", "MODEL", "MODEL")
            else:
                self.guest.tabs.select(self.guest.sheet_tab)

    def scope_reply(self, scope):
        g = self.guest
        if (self._role() != "MODEL" or scope.session != g.access.session or scope.revision != g.access.revision
                or (self.scope and self.scope != scope)):
            raise ValueError("Sélection modifiée.")
        self.scope = scope
        self.show_context()
        g._note("Périmètre aveugle confirmé. Importer un modèle JSON pour préparer une proposition.", LIVE)

    def load(self):
        g = self.guest
        key, epoch = self._key(), g.epoch
        if not key:
            return
        self.checked = None
        self.enable()
        path = filedialog.askopenfilename(parent=g.root, title="Modèle local de proposition",
                                          filetypes=(("Modèle GrandFA", "*.json"),))
        if not path or g.closed or self._key() != key or epoch != g.epoch:
            return
        try:
            model = extensions.read(path)
        except (ValueError, OSError):
            g._note("Import refusé. Choisir un modèle JSON local v1 valide de 32 Kio maximum.", ERROR)
            return
        self.clear()
        self.context = key
        self.model = model
        self.title.configure(text=model.name)
        for p in model.parameters:
            self.values[p.ident] = str(p.default)
            self.table.insert("", "end", iid=p.ident, values=(p.ident, p.label, p.default))
        if model.parameters:
            self.table.selection_set(model.parameters[0].ident)
            self._pick()
        else:
            self.hint.configure(text="Ce modèle ne contient aucun paramètre.")
        self._draw()
        g._note("Le modèle reste local. Seules les commandes affichées pourront être proposées.")

    def _pick(self, *_):
        ids = self.table.selection()
        if not self.model or not ids:
            return
        self.current = next((p for p in self.model.parameters if p.ident == ids[0]), None)
        if self.current:
            p = self.current
            self.loading = True
            try:
                self.field.configure(values=p.choices, state="readonly" if p.choices else "normal")
                self.value.set(self.values[p.ident])
                self.hint.configure(text=f"{p.label}   ·   " + (p.bounds if not p.choices else "Choisir dans la liste"))
            finally:
                self.loading = False
            self.enable()

    def default(self):
        if self._ready() and self.current:
            self.value.set(str(self.current.default))

    def _changed(self, *_):
        if self.loading or not self.current or self.guest.closed:
            return
        self.checked = None
        raw = self.value.get()
        self.values[self.current.ident] = raw
        self.table.set(self.current.ident, "Valeur", raw[:64])
        self._draw()

    def _resolve(self):
        if not self._ready():
            raise ValueError("Le contexte a changé. Relire le périmètre et réimporter le modèle.")
        return resolve(self.model, self.values, self._role(), self._source())

    def _draw(self, verify=False):
        self.checked = None
        try:
            plan = self._resolve()
        except ValueError as exc:
            self.preview.show([("", "Aucun lot vérifié.", DIM)])
            self.info.configure(text=str(exc), fg=ERROR)
        else:
            self.preview.show((f"{i:02}", row, LIVE) for i, row in enumerate(plan.commands, 1))
            title = "Vérification locale réussie" if verify else "À vérifier"
            self.info.configure(text=f"{title}   ·   {len(plan.commands)} / 16   ·   "
                                f"{len(plan.body)} / 2 048 octets\n{plan.warning}", fg=LIVE if verify else GOLD)
            if verify:
                self.checked = self.guest.access.member.last_nonce+1, plan
        self.enable()

    def verify(self):
        if self._ready():
            self._draw(True)
            if self.checked and not self._prepared():
                self.guest._note("Relire les reçus et les droits avant de proposer un autre lot.", GOLD)

    def submit(self):
        g = self.guest
        if not self._prepared() or g.tabs.select() != str(self.tab):
            return
        checked, key = self.checked, self._key()
        nonce, plan = checked
        message = (f"Proposer {len(plan.commands)} action(s) au maître ?\n\n"
                   f"Poste {g.access.member.station}   ·   Demande {nonce}   ·   Révision {plan.revision}\n"
                   f"{plan.targets}\n\n{plan.warning}")
        if not g._confirm("Proposer le modèle résolu", message):
            return
        if (not self._prepared() or self.checked != checked or self._key() != key
                or g.tabs.select() != str(self.tab) or self._resolve() != plan):
            g._note("Périmètre ou modèle modifié. Vérifier à nouveau.", ERROR)
            return
        self.checked = None
        g._send("SUBMIT", f"{nonce} {plan.revision} {plan.body}", (nonce, plan.revision, len(plan.commands), "MODEL"))
