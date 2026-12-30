"""Poste maître. Toute proposition est relue avant confirmation par le rédacteur."""
from dataclasses import dataclass
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk

if __package__:
    from . import surface_cue_number as cue_number
    from . import action_diff
    from .action_editor import Preview
    from .live_save import observed_revision, publish_revision
    from .gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _caption,
                           _field, _label, _row, edited, number, watch_write)
else:
    import surface_cue_number as cue_number
    import action_diff
    from action_editor import Preview
    from live_save import observed_revision, publish_revision
    from gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _caption,
                          _field, _label, _row, edited, number, watch_write)

MAX = 2**64 - 1
MILLIS = 2**32 - 1
PAGE = 16
ROLES = {"Lecture": "READ", "Édition": "EDIT", "Modèle": "MODEL"}
RIGHTS = {"READ": "Lecture seule", "EDIT": "Lecture et propositions",
          "MODEL": "Modèle en aveugle"}
COLORS = frozenset("DIM R G B W A LIME UV C M Y CTO CTB CCT".split())
STATES = {"PENDING": "En attente", "VIEWED": "Examinée", "APPLIED": "Appliquée",
          "FAILED": "Échec", "UNCERTAIN": "À vérifier", "STALE": "Périmée",
          "EXPIRED": "Expirée", "REVOKED": "Révoquée", "WITHDRAWN": "Retirée",
          "REJECTED": "Refusée"}
ACTIVE = {"PENDING", "VIEWED"}
TITLES = {"LABEL_SEQ": "Nom de séquence", "LABEL_CUE": "Nom de cue",
          "LABEL_PART": "Nom de partie", "CUE_TIME": "Temps de cue",
          "PARTTIME": "Temps de partie", "FOLLOW": "Enchaînement", "TRACKING": "Suivi"}
READS = ("STATUS", "LIST", "PREVIEW", "SCOPE")
ADMIN = {"STATUS", "OPEN", "CLOSE", "SCOPE", "GRANT", "REVOKE", "LIST", "PREVIEW", "ACCEPT", "REJECT"}


@dataclass(frozen=True)
class Member:
    station: int
    generation: int
    role: str
    expires: int
    pending: int
    last_nonce: int


@dataclass(frozen=True)
class Status:
    opened: bool
    session: int
    now: int
    members: dict[int, Member]
    pending: int
    revision: int

    def close_args(self):
        # L'horloge du moteur avance entre lecture et fermeture. Les échéances
        # absolues des droits, elles, identifient aussi leurs renouvellements.
        rows = (f"{m.station}@{m.generation}@{m.role}@{m.expires}@{m.pending}@{m.last_nonce}"
                for m in sorted(self.members.values(), key=lambda member: member.station))
        return " ".join((str(self.session), "IF", str(self.revision), str(self.pending),
                         str(len(self.members)), *rows))


@dataclass(frozen=True)
class Proposal:
    ident: int
    station: int
    generation: int
    nonce: int
    base: int
    state: str
    steps: int
    committed: int | None

    @property
    def key(self):
        return self.ident, self.station, self.generation, self.nonce, self.base, self.steps


@dataclass(frozen=True)
class Page:
    session: int
    start: int
    total: int
    next: int | None
    rows: dict[int, Proposal]
    revision: int


@dataclass(frozen=True)
class Effect:
    kind: str
    target: str
    before: str
    after: str
    spec: str | None = None


@dataclass(frozen=True)
class Scope:
    session: int
    ids: tuple[int, ...]
    revision: int

    @property
    def targets(self):
        return ",".join(map(str, self.ids))


@dataclass(frozen=True)
class PreviewData:
    session: int
    proposal: Proposal
    until: int | None
    effects: tuple[Effect, ...]
    revision: int
    ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class Request:
    verb: str
    sent: float
    target: object = None
    epoch: int = 0


def _num(value, low=0, high=MAX):
    n = number(value, "Nombre", low, high)
    if value != str(n):
        raise ValueError("Nombre non canonique.")
    return n


def _fields(parts, names):
    keys = names.split()
    if len(parts) != len(keys):
        raise ValueError("Nombre de champs incorrect.")
    result = {}
    for expected, part in zip(keys, parts):
        key, sep, value = part.partition("=")
        if not sep or key != expected or not value:
            raise ValueError("Champs de réponse incorrects.")
        result[key] = value
    return result


def _member(row):
    if len(row) != 6 or row[2] not in ROLES.values():
        raise ValueError("Poste ou rôle invalide.")
    sid, gen, role, expiry, pending, nonce = row
    member = Member(_num(sid, 1, 65535), _num(gen, 1), role, _num(expiry, 1),
                    _num(pending, 0, 4), _num(nonce))
    if member.pending > member.last_nonce or (role == "READ" and member.last_nonce):
        raise ValueError("Droits de lecture incohérents.")
    return member


def parse_status(words):
    if not 6 <= len(words) <= 22:
        raise ValueError("État de session incomplet ou trop long.")
    fields = _fields([*words[:5], words[-1]], "state session now members pending revision")
    if fields["state"] not in ("OPEN", "CLOSED"):
        raise ValueError("État de session inattendu.")
    opened = fields["state"] == "OPEN"
    session = _num(fields["session"], int(opened))
    now = _num(fields["now"])
    pending = _num(fields["pending"], 0, 64)
    members = {}
    generations = set()
    for item in words[5:-1]:
        m = _member(item.split("@"))
        if (m.station <= max(members, default=0) or m.generation in generations
                or not now < m.expires <= now+300000):
            raise ValueError("Poste ou bail incohérent.")
        members[m.station] = m
        generations.add(m.generation)
    if (len(members) != _num(fields["members"], 0, 16) or (members and not opened)
            or sum(m.pending for m in members.values()) != pending):
        raise ValueError("Décompte de postes incohérent.")
    return Status(opened, session, now, members, pending, _num(fields["revision"]))


def _proposal(parts, revision):
    if len(parts) != 8 or parts[5] not in STATES:
        raise ValueError("Proposition illisible.")
    ident, station, generation, nonce, base, state, steps, committed = parts
    p = Proposal(_num(ident, 1), _num(station, 1, 65535), _num(generation, 1),
                 _num(nonce, 1), _num(base), state, _num(steps, 1, 16),
                 None if committed == "-" else _num(committed, 1))
    if (p.base > revision or (state in ACTIVE and p.base != revision)
            or (state == "APPLIED") != (p.committed is not None)
            or (p.committed is not None and (p.committed != p.base + 1 or p.committed > revision))):
        raise ValueError("État ou révision de proposition incompatible.")
    return p


def parse_list(words):
    if not 5 <= len(words) <= PAGE + 5:
        raise ValueError("Liste tronquée ou trop longue.")
    f = _fields([*words[:4], words[-1]], "session start total next revision")
    revision = _num(f["revision"])
    start, total = _num(f["start"]), _num(f["total"], 0, 128)
    following = start+PAGE if start+PAGE < total else None
    if (f["next"] != (str(following) if following is not None else "-")
            or len(words)-5 != min(PAGE, max(0, total-start))):
        raise ValueError("Limites de page incohérentes.")
    rows = {}
    nonces = {}
    owners = {}
    for item in words[4:-1]:
        p = _proposal(item.split("@"), revision)
        if (p.ident <= max(rows, default=start)
                or p.nonce <= nonces.get(p.generation, 0)
                or owners.setdefault(p.generation, p.station) != p.station):
            raise ValueError("Propositions en double ou désordonnées.")
        nonces[p.generation] = p.nonce
        rows[p.ident] = p
    return Page(_num(f["session"], 1), start, total, following, rows, revision)


def decode_name(token):
    if token == "-":
        return "Sans nom"
    if token == "HIDDEN":
        return "Nom non partagé"
    if not re.fullmatch(r"(?:[0-9A-F]{2}){1,80}", token):
        raise ValueError("Nom encodé invalide.")
    text = bytes.fromhex(token).decode()
    if (text.strip() != text or ".." in text or not text
            or any(not (c.isalnum() or c in " -_.,'’()+#") for c in text)):
        raise ValueError("Nom hors du profil de la feuille partagée.")
    return text


def _effect(token):
    parts = token.split("@")
    if len(parts) != 4 or parts[0] not in TITLES:
        raise ValueError("Opération de feuille inconnue.")
    effect = Effect(*parts)
    ids = effect.target.split(":")
    length = 1 if effect.kind in ("LABEL_SEQ", "TRACKING") else (
        3 if effect.kind in ("LABEL_PART", "PARTTIME") else 2)
    if len(ids) != length:
        raise ValueError("Cible invalide.")
    _num(ids[0], 1, 65535)
    if length > 1:
        cue_number.parse_wire(ids[1])
    if length == 3:
        _num(ids[2], 1, 32)
    for previous, value in ((True, effect.before), (False, effect.after)):
        if effect.kind.startswith("LABEL_"):
            if not previous and value == "HIDDEN":
                raise ValueError("Nouveau nom inconnu.")
            decode_name(value)
        elif effect.kind == "TRACKING":
            if value not in ("ON", "OFF"):
                raise ValueError("État de suivi incorrect.")
        elif effect.kind == "FOLLOW":
            if value != "OFF":
                _num(value, 0, MILLIS)
        elif not (previous and effect.kind == "PARTTIME" and value == "-"):
            pair = value.split(":")
            if len(pair) != 2:
                raise ValueError("Temps de cue ou de partie invalides.")
            for n in pair:
                _num(n, 0, MILLIS)
    return effect


def _details(fields, revision, committed="-"):
    keys = ("id", "station", "generation", "nonce", "base", "state", "steps")
    return _proposal([*(fields[key] for key in keys), committed], revision)


def _ids(raw):
    parts = raw.split(",")
    if not 1 <= len(parts) <= 16 or len(set(parts)) != len(parts):
        raise ValueError("Sélection de 1 à 16 appareils distincts attendue.")
    return tuple(_num(word, 1, 65535) for word in parts)


def parse_scope(words):
    f = _fields(words, "session blind ids revision")
    if f["blind"] != "1":
        raise ValueError("Sélection aveugle requise.")
    return Scope(_num(f["session"], 1), _ids(f["ids"]), _num(f["revision"]))


def _level(raw, relative):
    if not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,4})", raw):
        raise ValueError("Niveau entier attendu.")
    n = int(raw)
    if not (-65535 if relative else 0) <= n <= 65535 or raw != str(n):
        raise ValueError("Niveau hors plage ou non canonique.")
    return n


def model_command(verb, attr, spec):
    """Strict reconstruction. Never treat an argument as another command."""
    if attr not in COLORS or verb not in ("SET", "RESET", "ADJUST"):
        raise ValueError("Choisir SET, RESET ou ADJUST sur l’intensité ou la couleur.")
    if verb == "RESET":
        if spec != "-":
            raise ValueError("RESET attend un seul attribut.")
        return f"RESET {attr}"
    if verb == "ADJUST" and spec == "OFF":
        return f"ADJUST {attr} OFF"
    values = spec.split(":")
    if len(values) not in (1, 2):
        raise ValueError("Une valeur ou deux valeurs séparées par THRU sont attendues.")
    for value in values:
        _level(value, verb == "ADJUST")
    return f"{verb} {attr} " + " THRU ".join(values)


def _model_effect(token, count, guest):
    parts = token.split("@")
    if len(parts) != 5:
        raise ValueError("Simulation de modèle incomplète.")
    effect = Effect(*parts)
    model_command(effect.kind, effect.target, effect.spec)
    relative = effect.kind == "ADJUST"
    clear = effect.spec in ("OFF", "-")
    if guest != (effect.before == "HIDDEN"):
        raise ValueError("Anciennes valeurs inattendues.")
    if not guest:
        previous = effect.before.split(",")
        if len(previous) != count:
            raise ValueError("Valeurs antérieures incomplètes.")
        for raw in previous:
            if raw != "-":
                _level(raw, relative)
    reported = effect.after.split(",")
    if len(reported) != count:
        raise ValueError("Résultat incomplet.")
    limits = [] if clear else [int(x) for x in effect.spec.split(":")]
    for raw in reported:
        if (raw == "-") != clear or (not clear and not min(limits) <= _level(raw, relative) <= max(limits)):
            raise ValueError("Niveau simulé incohérent.")
    return effect


def parse_preview(words, *, guest=False):
    if not 11 <= len(words) <= 28:
        raise ValueError("Aperçu incomplet ou trop long.")
    f = _fields([*words[:9], words[-1]],
                "session id station generation nonce base state steps until revision")
    rev = _num(f["revision"])
    p = _details(f, rev, str(_num(f["base"])+1) if f["state"] == "APPLIED" else "-")
    until = None if f["until"] == "-" else _num(f["until"], 1)
    model = words[9].startswith("scope=")
    if (until is not None) != (p.state == "VIEWED") or len(words)-10-2*int(model) != p.steps:
        raise ValueError("Nombre d’étapes ou échéance incohérents.")
    ids = ()
    if model:
        fields = _fields(words[9:11], "scope ids")
        if fields["scope"] != "BLIND":
            raise ValueError("Le modèle exige le programmeur aveugle.")
        ids = _ids(fields["ids"])
        effects = tuple(_model_effect(token, len(ids), guest) for token in words[11:-1])
    else:
        effects = tuple(_effect(token) for token in words[9:-1])
    seen = {}
    for effect in effects:
        layer = ("ABS" if effect.kind == "RESET" or effect.kind == "SET" else effect.kind)
        key = layer, effect.target
        if key in seen and not (guest and model) and seen[key] != effect.before:
            raise ValueError("Étapes successives incohérentes.")
        seen[key] = effect.after
    return PreviewData(_num(f["session"], 1), p, until, effects, rev, ids)


def model_rows(data):
    for i, effect in enumerate(data.effects, 1):
        command = model_command(effect.kind, effect.target, effect.spec)
        values = effect.after.split(",")
        if effect.before == "HIDDEN":
            rows = [f"ID {n}   →   {v}" for n, v in zip(data.ids, values)]
        else:
            rows = [f"ID {n}   {a}   →   {b}" for n, a, b in zip(data.ids, effect.before.split(","), values)]
        yield f"{i:02}   {command}", "\n".join(rows), GOLD if effect.spec in ("-", "OFF") else LIVE


def parse_receipt(words):
    f = _fields(words, "session id station generation nonce base state steps committed replay revision")
    rev = _num(f["revision"])
    p = _details(f, rev, f["committed"])
    return _num(f["session"], 1), p, bool(_num(f["replay"], 0, 1)), rev


def display_value(kind, value):
    if kind.startswith("LABEL_"):
        return f"« {decode_name(value)} »" if value not in ("-", "HIDDEN") else decode_name(value)
    if kind == "TRACKING":
        return "Activé" if value == "ON" else "Désactivé"
    if kind == "FOLLOW":
        return "Manuel" if value == "OFF" else f"Après {value} ms"
    if value == "-":
        return "Partie à créer"
    fade, delay = value.split(":")
    return f"Fondu {fade} ms   ·   Délai {delay} ms"


def warning(effects):
    if any(getattr(e, "spec", None) is not None for e in effects):
        return ("Programmeur aveugle uniquement. Le tiret indique une valeur absente. "
                "Cette édition invalide les autorisations liées à la révision.")
    kinds = {effect.kind for effect in effects}
    lines = []
    if "FOLLOW" in kinds:
        lines.append("FOLLOW peut lancer automatiquement la cue suivante dès l’échéance.")
    if "TRACKING" in kinds:
        lines.append("Le suivi change les valeurs héritées.")
    if kinds & {"PARTTIME", "CUE_TIME"}:
        lines.append("Les temps peuvent toucher plusieurs attributs.")
    if any(e.before == "HIDDEN" for e in effects):
        lines.append("Un nom non partagé sera remplacé.")
    return " ".join(lines) or "Seuls les noms indiqués seront modifiés."


def _tree(parent, columns, height):
    box = tk.Frame(parent, bg=PANEL)
    box.pack(fill="both", expand=True, pady=6)
    table = ttk.Treeview(box, columns=[name for name, _ in columns], show="headings",
                         selectmode="browse", height=height, style="Collab.Treeview")
    for name, width in columns:
        table.heading(name, text=name)
        table.column(name, width=width, minwidth=34, anchor="center")
    scrollbar = ttk.Scrollbar(box, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)
    for tag, color in (("pending", GOLD), ("done", LIVE), ("off", DIM)):
        table.tag_configure(tag, foreground=color)
    return table


def _permit(widget, enabled):
    widget.state(["!disabled" if enabled else "disabled"])


class ProposalRequest(action_diff.Request):
    name = "COLLAB DIFF"

    def command(self):
        p, v = self.plan, self.view
        return (f"{self.name} {p.session} {p.proposal.ident} {p.revision} {self.tag} "
                f"{v.universe} {v.ms} {v.target}")

    def prefix(self, reply):
        p, v = self.plan, self.view
        head = (f"OK {self.name} #{self.tag} session={p.session} proposal={p.proposal.ident} "
                f"until={p.until} op=BATCH id=0 steps={p.proposal.steps} "
                f"universe={v.universe} ms={v.ms} target={v.target} blind=")
        # EDIT has no information on the master's blind programmer state.
        blind = 1 if p.ids or reply.startswith(head+"1 ") else 0
        return f"{head}{blind} changed="

    def parse(self, reply):
        frame = super().parse(reply)
        if frame.before is None or frame.after is None or (self.plan.ids and frame.changes):
            raise ValueError("Trames incompatibles avec les droits du poste.")
        return frame


class ProposalComparison(action_diff.Comparison):
    request_class = ProposalRequest

    def scope(self):
        p = self.plan.proposal
        return f"Lot {p.ident} du poste {p.station}", True if self.plan.ids else None

    def valid(self):
        p = self.owner
        return (not self.closed and not self.obsolete and p.desk.proc is self.process
                and p.proof is self.plan and p._ready() and p._approved())

    def refused(self, message):
        if message.split(" ", 5)[4] == "REVIEW":
            self.owner._invalidate("Revoir le lot et ses autorisations avant de décider.")
        else:
            self.show("Comparaison refusée", " ".join(message.split()[4:])[:154], ERROR)


class Collaboration:
    def __init__(self, desk):
        self.desk = desk
        self.win = w = tk.Toplevel(desk.root, bg=BG, padx=12, pady=10)
        w.title("GrandFA   /   Édition partagée   ·   Poste maître")
        w.geometry("1130x680")
        w.minsize(980, 600)
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.closed = self.confirming = False
        self.dialog = self.series_review = None
        self.snapshot = self.page = self.proof = self.pending = self.origin = None
        self.timeout = self.health = self.outcome = None
        self.rebound = False
        self.check = self.selection_seen = None
        self.epoch = self.last_now = self.last_session = self.last_revision = 0
        self.anchor = 0.0
        self.station = tk.StringVar(w)
        self.role = tk.StringVar(w, "Lecture")
        self.duration = tk.StringVar(w, "60")
        self._build()
        self._selection_watch = self.win.register(self._selection_written)
        for var in (self.station, self.role, self.duration):
            watch_write(w, var, self._form)
        self.refresh(with_list=False)
        self._tick()

    def _build(self):
        ttk.Style(self.win).configure("Collab.Treeview", rowheight=27, background=FIELD,
                                     fieldbackground=FIELD, foreground=INK)
        row = _row(self.win)
        _label(row, "Poste maître", size=18).pack(side="left", padx=(0, 14))
        self.status = _label(row, color=DIM, width=18, anchor="w")
        self.status.pack(side="left", expand=True, fill="x")
        self.refresh_button = _button(row, "Actualiser", self.refresh)
        self.open_button = _button(row, "Ouvrir une session…", self.open_session)
        self.close_button = _button(row, "Fermer la session…", self.close_session)
        self.hint = _label(self.win, color=DIM, width=1, height=2, anchor="w",
                           wraplength=923, justify="left")
        self.hint.pack(side="bottom", fill="x", pady=(5, 0))
        main = tk.Frame(self.win, bg=BG)
        main.pack(fill="both", expand=True, pady=(6, 0))
        main.rowconfigure(0, weight=1)
        left, center, right = panels = [tk.Frame(main, bg=PANEL, padx=10, pady=9)
                                       for _ in range(3)]
        for i, panel in enumerate(panels):
            main.columnconfigure(i, weight=(1, 1, 5)[i])
            panel.grid(row=0, column=i, sticky="nsew", padx=4)
        self._members(left)
        self._proposals(center)
        heading = _row(right, 0)
        _label(heading, "Avant et après", size=15).pack(side="left", expand=True, anchor="w")
        self.diff_button = _button(heading, "Comparer DMX…", self.compare)
        self.summary = _label(right, color=DIM, width=1, anchor="w")
        self.summary.pack(fill="x", pady=(4, 0))
        self.preview = Preview(right)
        self.risk = _label(right, color=GOLD, width=1, height=6, size=12,
                           wraplength=280, anchor="nw", justify="left")
        self.risk.pack(fill="x", pady=(2, 0))
        self.risk.bind("<Configure>", self._wrap_warning)
        self.deadline = _label(right, color=DIM, size=12, anchor="w", width=1)
        self.deadline.pack(fill="x")
        row = _row(right, 2)
        self.cancel_button = _button(row, "Écarter l’aperçu", self.cancel, True)
        self.accept_button = _button(row, "Appliquer…", self.accept, True)

    def _wrap_warning(self, event):
        width = max(60, event.width - 6)
        if int(self.risk["wraplength"]) != width:
            self.risk.configure(wraplength=width)

    def _members(self, panel):
        _label(panel, "Postes autorisés", size=15).pack(anchor="w")
        self.members = _tree(panel, (("Poste", 48), ("Droit", 63), ("Bail", 62), ("Lots", 43)), 4)
        self.members.bind("<<TreeviewSelect>>", self._member_change)
        self.revoke_button = _button(_row(panel, 0), "Révoquer le poste choisi…", self.revoke, True)
        _label(panel, "Accorder un accès", INK, 14).pack(anchor="w", pady=(13, 3))
        row = _row(panel)
        _caption(row, "Poste")
        self.station_field = _field(row, self.station, 6, stretch=True)
        _caption(row, "Durée (s)")
        self.time_field = _field(row, self.duration, 4)
        row = _row(panel)
        self.role_field = _field(row, self.role, 9, tuple(ROLES), edit=False, stretch=True)
        self.grant_button = _button(row, "Accorder…", self.grant)
        _label(panel, "1 à 300 s   ·   16 postes au plus", DIM, 12).pack(anchor="w", pady=(4, 0))

    def _proposals(self, panel):
        _label(panel, "Propositions", size=15).pack(anchor="w")
        self.count = _label(panel, "Aucune liste lue", DIM, 12, anchor="w", width=1)
        self.count.pack(fill="x", pady=(4, 0))
        self.table = _tree(panel, (("N°", 44), ("Poste", 51), ("Lignes", 53), ("État", 89)), 6)
        self.table.bind("<<TreeviewSelect>>", self._pick)
        row = _row(panel)
        self.prev_button = _button(row, "‹", lambda: self.turn(-1))
        self.list_button = _button(row, "Lire la liste", self.refresh, True)
        self.next_button = _button(row, "›", lambda: self.turn(1))
        self.preview_button = _button(_row(panel, 1), "Examiner le lot", self.review, True)
        self.reject_button = _button(_row(panel, 1), "Refuser le lot…", self.reject, True)
        self.series_button = _button(_row(panel, 3), "Série locale…", self.open_series, True)

    def _note(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    def _online(self):
        proc = getattr(self.desk, "proc", None)
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and proc is not None and proc.poll() is None)

    def _connected(self):
        return self._online() and self.origin is self.desk.proc

    def _current(self):
        return self.snapshot is not None and self.snapshot.revision >= observed_revision(self.desk, self.origin)

    def _ready(self):
        return not self.pending and not self.confirming and self._connected() and self._current()

    def _now(self):
        # Anchor the displayed lease at the time of sending STATUS. Latency
        # can only shorten the local window. The master verifies its own clock.
        elapsed = int(max(0, time.monotonic()-self.anchor)*1000)
        return self.snapshot.now + elapsed if self.snapshot else 0

    def _remaining(self, until):
        return max(0, (until-self._now()+999)//1000)

    def _member(self):
        keys = self.members.selection()
        if self.snapshot and keys:
            return self.snapshot.members.get(int(keys[0]))
        return None

    def _chosen(self):
        keys = self.table.selection()
        if self.page and keys:
            return self.page.rows.get(int(keys[0]))
        return None

    def _actionable(self, p):
        if not p or not self._current() or not self.page or p.state not in ACTIVE:
            return False
        m = self.snapshot.members.get(p.station)
        return bool(self.page.session == self.snapshot.session
                    and p.base == self.page.revision == self.snapshot.revision
                    and m and m.role in ("EDIT", "MODEL") and p.generation == m.generation
                    and self._remaining(m.expires) and self._chosen() == p)

    def peer_ended(self, session, station, generation, key=None):
        """Only a verified withdrawal key or a lost grant. No transport payload."""
        if (not self.snapshot or not self._connected() or self.snapshot.session != session
                or (self.pending and self.pending.verb != "PREVIEW")):
            # Do not discard the receipt of an already dispatched decision.
            return
        p = self.pending.target if self.pending else self._chosen()
        if (p and p.state in ACTIVE and (p.station, p.generation) == (station, generation)
                and (key is None or key == p.key)):
            self._invalidate("Proposition retirée ou attribution terminée. Actualiser avant de décider.", GOLD)

    def _approved(self):
        p = self._chosen()
        proof = self.proof
        return bool(proof and self._actionable(p) and proof.proposal.key == p.key
                    and proof.session == self.snapshot.session and proof.revision == p.base
                    and proof.proposal.state == "VIEWED" and self._remaining(proof.until))

    def _enable(self):
        if self.closed:
            return
        idle = not self.pending and not self.confirming
        ready = self._ready()
        opened = ready and self.snapshot.opened
        _permit(self.refresh_button, idle and self._online())
        _permit(self.open_button, ready and not opened)
        _permit(self.close_button, opened)
        for widget in (self.members, self.table, self.station_field, self.time_field,
                       self.role_field, self.list_button):
            _permit(widget, opened)
        _permit(self.grant_button, opened and len(self.snapshot.members) < 16)
        m = self._member()
        _permit(self.revoke_button, opened and m and self._remaining(m.expires))
        _permit(self.prev_button, opened and self.page and self.page.start)
        _permit(self.next_button, opened and self.page and self.page.next is not None)
        active = opened and self._actionable(self._chosen())
        local = self.series_review is not None
        _permit(self.preview_button, active and not local)
        _permit(self.reject_button, active and not local)
        decision = active and self._approved() and not self.dialog and not local
        _permit(self.diff_button, decision)
        _permit(self.accept_button, decision)
        compare = self.proof and self.proof.ids
        self.series_button.configure(text="Comparer au fichier…" if compare else "Série locale…")
        _permit(self.series_button, ready and not self.dialog and not local
                and (not self.proof or compare and decision))
        _permit(self.cancel_button, opened and self.proof)

    def _tick(self):
        if self.closed:
            return
        if self.origin is not None and not self._connected():
            self.rebound = True
            self.origin = None
            self._invalidate("Liaison au moteur interrompue ou remplacée. Actualiser pour reprendre.")
        elif self.snapshot and not self._current() and (not self.pending or self.pending.verb in READS):
            # Une écriture déjà envoyée doit encore recevoir sa propre réponse.
            self._invalidate("Le spectacle a changé. Actualiser les propositions.", GOLD)
        if self.snapshot:
            for m in self.snapshot.members.values():
                left = self._remaining(m.expires)
                label = f"{left} s" if left else "Expiré"
                if self.members.set(str(m.station), "Bail") != label:
                    self.members.set(str(m.station), "Bail", label)
                    if not left and not self.pending and not self.confirming:
                        self._note("Un bail local est arrivé à échéance. Actualiser pour vérifier son renouvellement.", GOLD)
            if self.proof:
                if not self._approved():
                    self._forget()
                    self._note("Aperçu ou droit expiré. Actualiser avant de poursuivre.", GOLD)
                else:
                    text = f"Confirmation valable encore {self._remaining(self.proof.until)} s"
                    if self.deadline["text"] != text:
                        self.deadline.configure(text=text, fg=LIVE)
        self._enable()
        if self.series_review:
            self.series_review.refresh_context()
        self.health = self.win.after(500, self._tick)

    def _forget(self):
        self.proof = None
        if self.series_review:
            self.series_review.close()
        if self.dialog:
            self.dialog.close()
        self.epoch += 1
        self.summary.configure(text="Aucun lot vérifié", fg=DIM)
        self.preview.show([("", "Sélectionner une proposition puis cliquer sur « Examiner le lot ».", DIM)])
        self.deadline.configure(text="Validation réservée au maître", fg=DIM)
        self.risk.configure(text="Le lot accepté forme une seule étape dans l’historique du spectacle.", fg=DIM)

    def _form(self, *_):
        if not self.closed:
            if self.proof or self.confirming:
                self._forget()
            self._enable()

    def _member_change(self, *_):
        if self.closed:
            return
        if self.series_review:
            self.series_review.refresh_context()
        m = self._member()
        if m and self._ready() and not self.proof:
            right = RIGHTS[m.role]
            self._note(f"Poste {m.station}   ·   Attribution {m.generation}   ·   {right}   ·   "
                       f"{m.pending} lot(s) en attente")
        self._enable()

    def _pick(self, event=None):
        if self.closed:
            return
        p = self._chosen()
        # Deux notifications différées peuvent désigner la même ligne finale.
        repeated = event is not None and p is self.selection_seen
        self.selection_seen = p
        if self.confirming:
            self.epoch += 1
        if (self.pending and self.pending.verb == "PREVIEW"
                and (repeated or p is not self.pending.target)):
            self.epoch += 1
        if self.series_review:
            self.series_review.refresh_context()
        if self.proof and (repeated or not p or self.proof.proposal.key != p.key):
            self._forget()
        if p and self._ready() and not self.proof:
            detail = f"Lot {p.ident}   ·   Poste {p.station}   ·   {STATES[p.state]}   ·   Révision {p.base}"
            color = DIM
            if p.committed is not None:
                detail += f" → {p.committed}"
                color = LIVE
            elif p.state in ("FAILED", "UNCERTAIN"):
                detail += "   ·   Vérifier l’historique avant toute reprise."
                color = ERROR
            elif p.state == "STALE":
                detail += "   ·   Une nouvelle proposition est nécessaire."
                color = GOLD
            elif p.state in ACTIVE:
                detail += "   ·   Examiner le lot avant de l’appliquer."
            self._note(detail, color)
        self._enable()

    def _clear(self):
        self._forget()
        self.snapshot = self.page = self.check = self.selection_seen = None
        self.members.delete(*self.members.get_children())
        self.table.delete(*self.table.get_children())
        self.status.configure(text="État à relire", fg=DIM)
        self.count.configure(text="Aucune liste lue")

    def _stop(self, key):
        job = getattr(self, key)
        if job:
            self.win.after_cancel(job)
            setattr(self, key, None)

    def _invalidate(self, message, color=ERROR):
        if self.closed:
            return
        self._stop("timeout")
        if self.pending and self.pending.verb not in READS:
            message += " Résultat non confirmé, aucun renvoi automatique."
        self.pending = self.outcome = None
        self._clear()
        self._note(message, color)
        self._enable()

    def cancel(self):
        if self._ready():
            self._forget()
            self._note("Aperçu écarté. La proposition reste dans la liste.")
            self._enable()

    def _send(self, verb, args="", target=None):
        if self.pending or self.confirming or self.closed:
            return
        if not self._connected():
            self._invalidate("Moteur indisponible. Actualiser.")
            return
        request = Request(verb, time.monotonic(), target, self.epoch)
        self.pending = request
        self.timeout = self.win.after(10000, self._timeout, request)
        self._enable()
        self._note("En attente du moteur…", DIM)
        if verb == "STATUS" and self.rebound:
            # Après rattachement, seule une réponse numérotée peut présenter
            # la session. Son numéro et ceux des postes peuvent être réutilisés.
            self._check_read(None)
            return
        try:
            self.desk.dispatch(f"COLLAB {verb}" + (f" {args}" if args else ""))
        except (OSError, ValueError):
            self._invalidate("Échec de l’échange avec le moteur. Actualiser.")

    def _timeout(self, request):
        if self.pending is request:
            self._invalidate("Délai dépassé. Relire l’état avant toute nouvelle décision.")

    def refresh(self, with_list=True, *, outcome=None):
        if self.pending or self.confirming or self.closed:
            return
        if not self._online():
            self._invalidate("Aucun moteur disponible. Actualiser après reconnexion.")
            return
        if self.origin is not self.desk.proc:
            self.rebound = (self.rebound or self.origin is not None
                            or getattr(self.desk.proc, "resumed", False) is True)
            self.last_now = self.last_session = self.last_revision = 0
            self.last_closed = 0
            self.origin = self.desk.proc
        self._clear()
        self.outcome = outcome
        self._send("STATUS", target=0 if with_list else None)

    def _read_list(self, start):
        if self._ready() and self.snapshot.opened:
            self._forget()
            self.page = None
            self.table.delete(*self.table.get_children())
            self._send("LIST", f"{self.snapshot.session} {start}", start)

    def turn(self, delta):
        if self.page and delta in (-1, 1):
            start = self.page.start + delta * PAGE
            if 0 <= start < self.page.total:
                self._read_list(start)

    def _selection_written(self, command, _):
        # Une boîte native peut rendre la main avant <<TreeviewSelect>>.
        # Observer seulement les écritures des deux sélections pendant le dialogue.
        words = self.win.tk.splitlist(command)
        if len(words) > 2 and words[1] == "selection":
            self.epoch += 1

    def _ask(self, title, question, verb, args="", target=None, valid=None):
        if not self._ready():
            return
        epoch, snapshot = self.epoch, self.snapshot
        page, proof = self.page, self.proof
        self.confirming = True
        self._enable()
        watched = []
        try:
            if verb in ("ACCEPT", "REJECT"):
                for tree in (self.table, self.members):
                    self.win.tk.call("trace", "add", "execution", tree, "enter", self._selection_watch)
                    watched.append(tree)
            approved = messagebox.askyesno(title, question, icon="warning", default="no", parent=self.win)
        except tk.TclError:
            # An interrupted native confirmation never constitutes approval.
            approved = False
        finally:
            if not self.closed:
                for tree in watched:
                    self.win.tk.call("trace", "remove", "execution", tree, "enter", self._selection_watch)
            self.confirming = False
            self._enable()
        if self.closed:
            return
        if not approved:
            self.cancel()
            if self.snapshot:
                self._note("Opération annulée. Aucun changement envoyé.")
            return
        if (not self._ready() or epoch != self.epoch or self.snapshot is not snapshot
                or (verb in ("ACCEPT", "REJECT") and (self.page is not page or self.proof is not proof
                                                       or self._chosen() is not target))
                or (valid is not None and not valid())):
            self._invalidate("Le contexte ou l’autorisation a changé. Actualiser avant de poursuivre.")
            return
        self._forget()
        self._send(verb, args, target)

    def open_session(self):
        if self._ready() and not self.snapshot.opened:
            self._ask("Nouvelle session", "Ouvrir une session d’édition partagée ?\n\n"
                      "Chaque poste devra recevoir un droit séparément.", "OPEN")

    def close_session(self):
        if self._ready() and self.snapshot.opened:
            s = self.snapshot
            self._ask("Fermer la session", f"Fermer la session {s.session} à la révision {s.revision} ?\n\n"
                      f"Cette action retire les accès de {len(s.members)} poste(s), "
                      f"{s.pending} proposition(s) en attente et les reçus. "
                      "Les éditions appliquées restent dans le spectacle.", "CLOSE", s.close_args())

    def _grant(self):
        sid = number(self.station.get(), "Poste", 1)
        seconds = number(self.duration.get(), "Bail en secondes", 1, 300)
        role = ROLES.get(self.role.get())
        if not role or sid in self.snapshot.members or len(self.snapshot.members) >= 16:
            raise ValueError("Vérifier le rôle, le numéro libre et la limite de 16 postes.")
        return sid, role, seconds

    def grant(self):
        if not self._ready() or not self.snapshot.opened:
            return
        try:
            sid, role, seconds = target = self._grant()
        except ValueError as exc:
            self._note(str(exc), ERROR)
            return
        if role == "MODEL":
            self._forget()
            self._send("SCOPE", str(self.snapshot.session), target)
            return
        help_text = ("Ce poste pourra consulter la feuille et proposer des éditions. "
                     "Seul le maître pourra les appliquer." if role == "EDIT" else
                     "Ce poste pourra consulter les noms, temps et propositions de la session.")
        self._ask("Accorder un accès", f"Accorder au poste {sid} le droit « {self.role.get()} » "
                  f"pour {seconds} s renouvelables ?\n\n{help_text}",
                  "GRANT", f"{self.snapshot.session} {sid} {role} {seconds*1000}", target)

    def _grant_model(self, scope, request):
        if (not self._ready() or self._grant() != request.target
                or (scope.session, scope.revision) != (self.snapshot.session, self.snapshot.revision)):
            raise ValueError("Sélection ou droits modifiés.")
        sid, role, duration = request.target
        if role != "MODEL":
            raise ValueError("Rôle différent.")
        self._ask("Propositions en aveugle",
                  f"Autoriser le poste {sid} à proposer des niveaux d’intensité et de couleur "
                  f"pendant {duration} s ?\n\nAppareils en aveugle   {scope.targets}\n"
                  f"Révision   {scope.revision}\n\nCes identifiants sont partagés avec ce poste. "
                  "Chaque lot exige ta confirmation. Tout changement de révision impose un nouvel accès.",
                  "GRANT", f"{scope.session} {sid} MODEL {duration*1000} {scope.revision} {scope.targets}",
                  request.target, lambda: self._grant() == request.target)

    def revoke(self):
        m = self._member()
        if self._ready() and m and self._remaining(m.expires):
            self._ask("Révoquer un accès", f"Révoquer le poste {m.station} ?\n\n"
                      "Ses propositions en attente seront retirées.",
                      "REVOKE", f"{self.snapshot.session} {m.station} {m.generation}", m,
                      lambda: self._member() == m and self._remaining(m.expires))

    def review(self):
        p = self._chosen()
        if not self.series_review and self._ready() and self._actionable(p):
            self._forget()
            self._send("PREVIEW", f"{self.snapshot.session} {p.ident} {p.base}", p)

    def reject(self):
        p = self._chosen()
        if not self.series_review and self._ready() and self._actionable(p):
            self._ask("Refuser la proposition", f"Refuser le lot {p.ident} du poste {p.station} ?\n\n"
                      "Le spectacle restera inchangé.", "REJECT", f"{self.snapshot.session} {p.ident}",
                      p, lambda: self._actionable(p))

    def open_series(self):
        if self.series_review:
            self.series_review.win.lift()
            return
        if self.dialog or not self._ready() or (self.proof and (not self.proof.ids or not self._approved())):
            return
        if __package__:
            from .team_series import SeriesReview
        else:
            from team_series import SeriesReview
        self.series_review = SeriesReview(self)
        self._enable()
        return self.series_review

    def compare(self):
        if self.series_review or self.dialog or not self._ready() or not self._approved():
            return
        self.dialog = ProposalComparison(self, self.proof)
        for effect in self.proof.effects:
            if not self.proof.ids and ":" in effect.target:
                self.dialog.address.set(":".join(effect.target.split(":")[:2]))
                self.dialog.mode.set(action_diff.CUE)
                break
        self._enable()

    def accept(self):
        if not self.series_review and not self.dialog and self._ready() and self._approved():
            p = self._chosen()
            scope = "Appareils en aveugle   " + ", ".join(map(str, self.proof.ids)) + "\n" if self.proof.ids else ""
            self._ask("Appliquer le lot", f"Appliquer le lot {p.ident} du poste {p.station} ?\n\n"
                      f"{p.steps} modification(s) en une étape d’historique, révision {p.base}.\n"
                      f"{scope}{warning(self.proof.effects)}", "ACCEPT",
                      f"{self.snapshot.session} {p.ident} {p.base} CONFIRM", p, self._approved)

    def _show_status(self, s, request):
        if (s.now < self.last_now or s.session < self.last_session or s.revision < self.last_revision
                or s.revision < observed_revision(self.desk, self.origin)
                or (s.opened and s.session <= self.last_closed)):
            raise ValueError("État ancien.")
        if request.verb == "OPEN" and (not s.opened or s.session <= self.last_session or s.members):
            raise ValueError("Ouverture incohérente.")
        if request.verb == "STATUS" and self.rebound:
            publish_revision(self.desk, self.origin, s.revision)
        changed = s.session != self.last_session
        self.last_now, self.last_session, self.last_revision = s.now, s.session, s.revision
        if not s.opened:
            self.last_closed = s.session
        self._clear()
        if changed or not s.opened:
            self.outcome = None
            self.station.set("")
            self.role.set("Lecture")
            self.duration.set("60")
        self.snapshot = s
        self.anchor = request.sent
        caption = f"Session {s.session}   ·   {len(s.members)} / 16 postes" if s.opened else "Session fermée"
        self.status.configure(text=f"{caption}   ·   R{s.revision}", fg=LIVE if s.opened else DIM)
        for m in s.members.values():
            role = next(label for label, code in ROLES.items() if code == m.role)
            self.members.insert("", "end", iid=str(m.station),
                                values=(m.station, role, f"{self._remaining(m.expires)} s", m.pending))
        self._enable()
        if not s.opened:
            self._note("Aucun droit actif. Ouvrir une session pour attribuer des accès.")
        elif request.target is not None:
            self._read_list(request.target)
        else:
            self._note(f"{s.pending} proposition(s) en attente. Utiliser « Lire la liste » pour les consulter.")

    def _show_list(self, page, request):
        if (not self._current() or page.session != self.snapshot.session or page.start != request.target
                or page.revision != self.snapshot.revision):
            raise ValueError("Liste périmée.")
        for p in page.rows.values():
            if p.state in ACTIVE:
                m = self.snapshot.members.get(p.station)
                if not m or m.generation != p.generation or m.role not in ("EDIT", "MODEL"):
                    raise ValueError("Nouvelle attribution de droits.")
        self.page = page
        self.table.delete(*self.table.get_children())
        for p in page.rows.values():
            tag = "pending" if p.state in ACTIVE else "done" if p.state == "APPLIED" else "off"
            self.table.insert("", "end", iid=str(p.ident), tags=(tag,),
                              values=(p.ident, p.station, p.steps, STATES[p.state]))
        start = page.start+1 if page.rows else 0
        end = page.start + len(page.rows) if page.rows else 0
        self.count.configure(text=f"{start}–{end} sur {page.total}   ·   {self.snapshot.pending} en attente")
        # A completed lot may now be on a different page, or already outside
        # the bounded receipt history. Show the confirmed result once.
        if self.outcome and self.outcome[:2] == (page.session, page.revision):
            expected = self.outcome[2]
            if page.rows.get(expected.ident, expected) != expected:
                raise ValueError("Le lot relu contredit le reçu de décision.")
            self._note(self.outcome[3], LIVE)
        else:
            self._note("Sélectionner un lot pour l’examiner. Actualiser pour voir les nouvelles propositions.")
        self.outcome = None
        self._enable()

    def _show_preview(self, data, request):
        p = request.target
        if (request.epoch != self.epoch or not self._actionable(p) or data.session != self.snapshot.session
                or data.proposal.key != p.key or data.revision != self.snapshot.revision
                or bool(data.ids) != (self.snapshot.members[p.station].role == "MODEL")
                or data.proposal.state != "VIEWED" or not data.until
                or not self._now() < data.until <= min(self.snapshot.members[p.station].expires,
                                                        self._now()+60010)):
            raise ValueError("Aperçu périmé ou différent.")
        self.proof = data
        self.summary.configure(text=f"Lot {p.ident}   ·   Poste {p.station}   ·   {p.steps} ligne(s)", fg=LIVE)
        rows = []
        if data.ids:
            rows.extend(model_rows(data))
            self.summary.configure(text=f"Lot {p.ident}   ·   Aveugle   ·   {len(data.ids)} appareil(s)", fg=GOLD)
        else:
            for i, e in enumerate(data.effects, 1):
                title = f"{i:02}   {TITLES[e.kind]}   ·   {e.target}"
                value = f"Avant    {display_value(e.kind, e.before)}\nAprès    {display_value(e.kind, e.after)}"
                rows.append((title, value, GOLD if e.kind in ("FOLLOW", "TRACKING") else LIVE))
        self.preview.show(rows)
        self.risk.configure(text=warning(data.effects), fg=GOLD)
        self.deadline.configure(text=f"Confirmation valable encore {self._remaining(data.until)} s", fg=LIVE)
        self._note("Relire chaque ligne avant de confirmer. Le spectacle reste inchangé pendant l’aperçu.", LIVE)
        self._enable()

    def _access_reply(self, words, request):
        verb = request.verb
        if verb == "GRANT":
            f = _fields(words, "session station generation role expires pending last_nonce revision")
            m = _member([f[k] for k in ("station", "generation", "role", "expires", "pending", "last_nonce")])
            station, role, duration = request.target
            if (m.station != station or m.role != role or m.pending or m.last_nonce
                    or m.generation <= max((member.generation for member in self.snapshot.members.values()),
                                           default=0)
                    or not self.snapshot.now < m.expires <= self._now() + duration*1000 + 10):
                raise ValueError("Attribution incohérente.")
        elif verb == "REVOKE":
            f = _fields(words, "session station generation revision")
            if (_num(f["station"]) != request.target.station
                    or _num(f["generation"]) != request.target.generation):
                raise ValueError("Poste révoqué différent.")
        else:
            f = _fields(words, "session revision")
        if _num(f["session"]) != self.snapshot.session or _num(f["revision"]) != self.snapshot.revision:
            raise ValueError("Contexte modifié.")
        # Sur une nouvelle liaison, un ancien reçu peut porter les mêmes
        # numéros. Seul le CHECK demandé ci-dessous confirme la fermeture.
        if verb == "CLOSE" and not self.rebound:
            self.last_closed = self.snapshot.session
        self.refresh(with_list=verb != "CLOSE")

    def _decision_reply(self, words, request):
        session, p, replay, rev = parse_receipt(words)
        if (session != self.snapshot.session or request.target.key != p.key or
                (request.verb == "REJECT" and p.state != "REJECTED") or
                (request.verb == "ACCEPT" and p.state not in ("APPLIED", "FAILED", "UNCERTAIN"))):
            raise ValueError("Décision incohérente.")
        if replay:
            self._invalidate("Reçu déjà enregistré. Actualiser pour consulter le résultat.", GOLD)
        elif p.state in ("FAILED", "UNCERTAIN"):
            self._invalidate("Résultat du lot à vérifier. Actualiser avant de poursuivre.")
        elif rev != p.base + int(p.state == "APPLIED"):
            raise ValueError("Révision inattendue.")
        else:
            # Même précaution pour une ancienne décision. Après rattachement,
            # ne publier au menu de sauvegarde que la révision du CHECK.
            if not self.rebound:
                self.last_revision = rev
                if p.state == "APPLIED":
                    publish_revision(self.desk, self.origin, rev, refresh=True)
            outcome = (f"Lot {p.ident} appliqué   ·   Révision {p.base} → {rev}   ·   Une étape dans l’historique."
                       if p.state == "APPLIED" else f"Lot {p.ident} refusé. Le spectacle reste inchangé.")
            self.refresh(outcome=(session, rev, p, outcome))

    def _other_decision(self, verb, words):
        try:
            session, p, _, revision = parse_receipt(words)
        except ValueError:
            return False
        if ((verb == "ACCEPT" and p.state not in ("APPLIED", "FAILED", "UNCERTAIN"))
                or (verb == "REJECT" and p.state != "REJECTED")):
            return False
        if session < self.last_session or self.outcome and self.outcome[:3] == (session, revision, p):
            return True
        # Une autre réponse ne termine pas la décision déjà transmise.
        return (self.pending and self.pending.verb in ("ACCEPT", "REJECT")
                and (session != self.snapshot.session or self.pending.target.ident != p.ident))

    def _check_read(self, message):
        # Le contrôle numéroté sert directement de relevé de session. Pour
        # LIST et PREVIEW, garder la première réponse sans la publier. Sur
        # le tube ordonné, la vraie réponse précède forcément le CHECK.
        if __package__:
            from .team_transport import NEXT
        else:
            from team_transport import NEXT
        tag = next(NEXT)
        self.check = tag, message
        try:
            sent = self.desk.dispatch(f"COLLAB CHECK {tag}")
        except (OSError, ValueError):
            sent = False
        if sent is False:
            self._invalidate("Contrôle de la lecture indisponible. Actualiser.")

    def _checked(self, message):
        tag, buffered = self.check
        self.check = None
        prefix = f"OK COLLAB CHECK #{tag} "
        if (not message.startswith(prefix) or len(message) > 32768
                or not message.isascii() or not message.isprintable()):
            raise ValueError
        if self.pending.verb == "STATUS":
            return "OK COLLAB STATUS " + message[len(prefix):]
        s = parse_status(message[len(prefix):].split())
        previous = self.snapshot
        if (not previous or not s.opened or s.session != previous.session or s.now < self.last_now
                or s.revision != previous.revision):
            raise ValueError
        if self.pending.verb == "PREVIEW":
            station = self.pending.target.station
            if s.members.get(station) != previous.members.get(station):
                raise ValueError
        elif s.members != previous.members:
            raise ValueError
        # Le contrôle ne renouvelle pas le bail et ne remplace pas la liste
        # affichée. Il ne peut que raccourcir la durée restante.
        self.anchor = min(self.anchor, self.pending.sent - (s.now-previous.now)/1000)
        self.last_now = s.now
        return buffered

    def receive(self, message):
        if self.closed:
            return False
        if not message.startswith(("OK COLLAB ", "ERR COLLAB ")):
            if self.snapshot or self.pending:
                revision_changed = (self.snapshot and (not self.pending or self.pending.verb in ("LIST", "PREVIEW"))
                                    and message.startswith("OK page=")
                                    and any(field.startswith("revision=")
                                            and field != f"revision={self.snapshot.revision}"
                                            for field in message.split()[2:]))
                if (revision_changed or edited(message.split())
                        or message.startswith("ERR ") and "commande appliquée" in message):
                    self._invalidate("Le spectacle a changé. Actualiser les propositions.", GOLD)
            return False
        request = self.pending
        head = message.split(" ", 3)
        verb = head[2]
        if verb == "DIFF":
            if self.dialog:
                self.dialog.receive_diff(message)
            return True
        if verb == "REQUEST":  # Enveloped peer replies belong to the transport.
            return False
        if verb == "STATUS" and self.check and request and request.verb == "STATUS":
            return True  # Réponse de la liaison précédente, sans numéro.
        checked = verb == "CHECK"
        if checked:
            if not self.check or not request or message.split(" ", 4)[3:4] != [f"#{self.check[0]}"]:
                return True
            if not self._connected():
                self._invalidate("La connexion a changé. Actualiser les postes.")
                return True
            try:
                message = self._checked(message)
            except ValueError:
                self._invalidate("Session ou accès modifiés. Actualiser avant de poursuivre.")
                return True
            head = message.split(" ", 3)
            verb = head[2]
        if (head[0] == "OK" and verb in ("ACCEPT", "REJECT") and len(head) == 4
                and len(message) <= 32768 and message.isascii() and message.isprintable()
                and self._other_decision(verb, head[3].split())):
            return verb != "ACCEPT"
        if verb not in ADMIN or not request or request.verb != verb:
            if head[0] == "ERR" and "commande appliquée" in message:
                self._invalidate("Modification appliquée. Vérifier la sauvegarde et actualiser les propositions.")
            elif (head[0] == "ERR" and verb in ("ACCEPT", "REJECT", "CLOSE")
                    and self.check and request and request.verb == "STATUS"):
                self._invalidate("Réponses contradictoires. Actualiser les accès et les lots sans renvoyer la demande.")
            elif (head[0] == "OK" and verb in ("OPEN", "CLOSE", "GRANT", "REVOKE", "LEAVE",
                                               "ACCEPT", "REJECT", "WITHDRAW")
                    and " replay=1 " not in message and (self.snapshot or self.pending)):
                self._invalidate("La session a changé. Actualiser les accès et les lots.", GOLD)
            return False
        # Native dialogs can defer Tk timers. A response arriving at the
        # deadline must not revive an expired preview before its timer runs.
        if time.monotonic() >= request.sent + 10:
            self._timeout(request)
            return verb != "ACCEPT"
        if not self._connected():
            self._invalidate("La connexion a changé. Actualiser les postes.")
            return True
        if self.check:
            self._invalidate("Deux réponses pour une même lecture. Actualiser et examiner à nouveau le lot.")
            return True
        if (self.rebound and not checked and verb in ("LIST", "PREVIEW") and head[0] == "OK"
                and len(message) <= 32768 and message.isascii() and message.isprintable()):
            self._check_read(message)
            return True
        self._stop("timeout")
        self.pending = None
        if head[0] == "ERR":
            if "commande appliquée" in message:
                reason = "Lot appliqué. Vérifier sa sauvegarde avant de poursuivre."
            elif verb in ("PREVIEW", "ACCEPT", "REJECT"):
                reason = "Décision refusée. Vérifier la révision, le bail et l’état du lot."
            elif verb == "SCOPE":
                reason = "Activer Aveugle et sélectionner de 1 à 16 appareils avant d’accorder le rôle Modèle."
            elif verb == "CLOSE":
                reason = "Fermeture non confirmée. Relire les accès et les lots avant toute nouvelle décision."
            elif verb in ("GRANT", "REVOKE"):
                reason = "Accès refusé. Vérifier le numéro du poste, ses droits et son bail."
            else:
                reason = "Opération de session refusée. Vérifier l’état du maître."
            self._invalidate(reason + " Actualiser.")
            return True
        try:
            if len(message) > 32768 or len(head) != 4 or not message.isascii() or not message.isprintable():
                raise ValueError("Réponse incomplète ou hors limites.")
            words = head[3].split()
            if verb in ("STATUS", "OPEN"):
                self._show_status(parse_status(words), request)
            elif verb == "LIST":
                self._show_list(parse_list(words), request)
            elif verb == "PREVIEW":
                self._show_preview(parse_preview(words), request)
            elif verb == "SCOPE":
                self._grant_model(parse_scope(words), request)
            elif verb in ("GRANT", "REVOKE", "CLOSE"):
                self._access_reply(words, request)
            else:
                self._decision_reply(words, request)
        except ValueError:
            self._invalidate("Réponse incohérente ou périmée. Actualiser sans répéter la demande.")
        return verb != "ACCEPT"

    def close(self):
        """Close the panel only. Ending the session requires its own confirmation."""
        if self.closed:
            return
        self.closed = True
        if self.series_review:
            self.series_review.close()
        if self.dialog:
            self.dialog.close()
        self._stop("health")
        self._stop("timeout")
        self.snapshot = self.page = self.proof = self.pending = self.origin = self.outcome = None
        self.check = self.selection_seen = None
        self.preview.rows = ()
        self.win.destroy()
        self.desk.collaboration = None
