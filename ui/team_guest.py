"""Invité E7. L’interface ne dispose que d’un transport de poste injecté."""
from dataclasses import dataclass, replace
from ipaddress import IPv4Address, IPv4Network
from math import ceil
import os
from queue import Empty, SimpleQueue
from threading import Event, Thread
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

if __package__:
    from . import appearance, desk_chrome
    from . import surface_cue_number as cue_number
    from . import collaboration as shared
    from .team_models import ModelPanel
    from .action_editor import Preview
    from .gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _caption,
                           _field, _label, _row, number, watch_write, desktop_metrics)
else:
    import appearance, desk_chrome
    import surface_cue_number as cue_number
    import collaboration as shared
    from team_models import ModelPanel
    from action_editor import Preview
    from gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _caption,
                          _field, _label, _row, number, watch_write, desktop_metrics)


LOCAL = tuple(IPv4Network(s) for s in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
MATERIAL = ("Autorité   ·   ca.pem", "Certificat   ·   identite.crt", "Clé privée   ·   identite.key")
KINDS = {title: key for key, title in shared.TITLES.items()}
PAGE = 64
WRITES = {"SUBMIT", "WITHDRAW", "LEAVE"}
CLOCK = shared.MILLIS
MAX = shared.MAX


def endpoint(host, port):
    try:
        address = IPv4Address(host)
    except ValueError:
        raise ValueError("Indiquer une adresse IPv4 privée numérique ou 127.0.0.1.") from None
    if str(address) != host or (host != "127.0.0.1" and not any(
            address in network and address not in (network.network_address, network.broadcast_address)
            for network in LOCAL)):
        raise ValueError("Adresse privée ou 127.0.0.1 attendue.")
    return host, number(port, "Port", 1024, 65535)


@dataclass(frozen=True)
class Access:
    session: int
    member: shared.Member
    now: int
    revision: int

    @property
    def identity(self):
        m = self.member
        return self.session, m.station, m.generation, m.role


def parse_access(words):
    f = shared._fields(words, "session station generation role expires pending last_nonce now revision")
    m = shared._member([f[k] for k in ("station", "generation", "role", "expires", "pending", "last_nonce")])
    now = shared._num(f["now"])
    if not now < m.expires <= now + 300000:
        raise ValueError("Échéance du poste incohérente.")
    return Access(shared._num(f["session"], 1), m, now, shared._num(f["revision"]))


@dataclass(frozen=True)
class Cue:
    ident: cue_number.CueId
    fade: int
    delay: int
    follow: str
    name: str


@dataclass(frozen=True)
class Sheet:
    session: int
    sequence: int
    name: str
    tracking: str
    start: int
    total: int
    following: int | None
    rows: dict[cue_number.CueId, Cue]
    revision: int


def parse_sheet(words, tag):
    if not 9 <= len(words) <= PAGE + 9 or words[0] != f"#{tag}":
        raise ValueError("Page de feuille manquante, trop longue ou inattendue.")
    f = shared._fields([*words[1:8], words[-1]], "session seq name tracking start total next revision")
    start, total = shared._num(f["start"]), shared._num(f["total"], 0, 65535)
    following = start + PAGE if start + PAGE < total else None
    if (f["next"] != (str(following) if following is not None else "-")
            or len(words)-9 != min(PAGE, max(0, total-start)) or f["tracking"] not in ("ON", "OFF")):
        raise ValueError("Limites ou suivi de la feuille incohérents.")
    shared.decode_name(f["name"])
    rows = {}
    previous = start
    for index, raw in enumerate(words[8:-1], start):
        parts = raw.split("@")
        if len(parts) != 5:
            raise ValueError("Cue incomplète.")
        ident, fade, delay, follow, name = parts
        if follow != "OFF":
            shared._num(follow, 0, CLOCK)
        shared.decode_name(name)
        cue = Cue(cue_number.parse_wire(ident), shared._num(fade, 0, CLOCK),
                  shared._num(delay, 0, CLOCK), follow, name)
        rank = cue_number.ordinal(cue.ident)
        if not previous < rank <= cue_number.ordinal(65535) - (total - index - 1):
            raise ValueError("Cues non ordonnées ou incompatibles avec la page.")
        previous = rank
        rows[cue.ident] = cue
    return Sheet(shared._num(f["session"], 1), shared._num(f["seq"], 1, 65535), f["name"],
                 f["tracking"], start, total, following, rows, shared._num(f["revision"]))


def encode_name(text, erase):
    if erase:
        return "-"
    if not text or len(text) > 80:
        raise ValueError("Indiquer un nom de 1 à 80 octets ou cocher « Effacer le nom ».")
    try:
        value = text.encode("utf-8").hex().upper()
        shared.decode_name(value)
        return value
    except ValueError:
        raise ValueError("Nom hors profil. Vérifier les caractères, les marges et la limite de 80 octets.") from None


@dataclass(frozen=True)
class Step:
    kind: str
    target: str
    before: str | None
    after: str

    def command(self):
        # Revalidate the target and values before building any command.
        shared._effect(f"{self.kind}@{self.target}@{self.before or self.after}@{self.after}")
        target = self.target
        if self.kind in ("LABEL_PART", "PARTTIME"):
            target = " ".join(target.rsplit(":", 1))
        return f"{self.kind.replace('LABEL_', 'LABEL ')} {target} {self.after.replace(':', ' ')}"


def resolve(sheet, selected, kind, *, part="", name="", erase=False, fade="", delay="",
            follow="", automatic=False, tracking=""):
    if kind not in shared.TITLES:
        raise ValueError("Choisir une modification de la feuille.")
    target = str(sheet.sequence)
    cue = sheet.rows.get(selected) if cue_number.valid(selected) else None
    if kind not in ("LABEL_SEQ", "TRACKING"):
        if not cue:
            raise ValueError("Sélectionner une cue dans la feuille.")
        target += f":{cue.ident}"
    if kind in ("LABEL_PART", "PARTTIME"):
        target += ":" + str(number(part, "Partie", 1, 32))
    before = None
    if kind.startswith("LABEL_"):
        after = encode_name(name, erase)
        if kind == "LABEL_SEQ":
            before = sheet.name
        if kind == "LABEL_CUE":
            before = cue.name
    elif kind == "FOLLOW":
        before = cue.follow
        after = str(number(follow, "Attente", 0, CLOCK)) if automatic else "OFF"
    elif kind == "TRACKING":
        before = sheet.tracking
        if tracking not in ("ON", "OFF"):
            raise ValueError("Choisir l’état du suivi.")
        after = tracking
    else:
        if kind == "CUE_TIME":
            before = f"{cue.fade}:{cue.delay}"
        after = f"{number(fade, 'Fondu', 0, CLOCK)}:{number(delay, 'Délai', 0, CLOCK)}"
    step = Step(kind, target, before, after)
    step.command()
    return step


def proposal_body(steps):
    if not 1 <= len(steps) <= 16:
        raise ValueError("Préparer entre une et seize modifications.")
    body = " ; ".join(step.command() for step in steps)
    if len(body) > 2048 or not body.isascii() or not body.isprintable():
        raise ValueError("Lot trop long. Limiter les modifications à 2 048 octets encodés.")
    return body


def descriptions(steps):
    """A prior step can change what a later step on the same field will see."""
    seen = {}
    for i, step in enumerate(steps, 1):
        key = step.kind, step.target
        old = seen.get(key, step.before)
        seen[key] = step.after
        before = "À contrôler au poste maître" if old is None else shared.display_value(step.kind, old)
        text = f"Avant   {before}\nAprès   {shared.display_value(step.kind, step.after)}"
        title = f"{i:02}   {shared.TITLES[step.kind]}   ·   {step.target}"
        yield title, text, GOLD if step.kind in ("FOLLOW", "TRACKING") else LIVE


class _Channel:
    """One worker owns the connection, including its closing. No call into Tcl."""
    def __init__(self, connect, parameters):
        self.stop = Event()
        self.closed = Event()
        self.commands = SimpleQueue()
        self.replies = SimpleQueue()
        # Only TeamGuest can enqueue commands and it waits for each reply.
        Thread(target=self._run, args=(connect, parameters), daemon=True,
               name="lanterne-invite").start()

    def _run(self, connect, parameters):
        wire = None
        try:
            try:
                wire = connect(*parameters)
            finally:
                parameters.clear()
            command = "STATUS"
            while command is not None and not self.stop.is_set():
                sent = time.monotonic()
                answer = wire.request(command)
                if not isinstance(answer, str) or not 1 <= len(answer) <= 32768:
                    raise ValueError("Réponse inutilisable.")
                if self.stop.is_set():
                    return
                self.replies.put((sent, answer))
                del answer, command
                command = self.commands.get()
        except Exception:
            # Never forward a transport exception, traceback or filename to Tk.
            if not self.stop.is_set():
                self.replies.put(None)
        finally:
            try:
                if wire is not None:
                    wire.close()
            except Exception:
                pass
            finally:
                self.closed.set()

    def cancel(self):
        self.stop.set()
        self.commands.put(None)


@dataclass(frozen=True)
class Request:
    verb: str
    sent: float
    target: object = None


@dataclass(frozen=True)
class Unconfirmed:
    verb: str
    identity: tuple
    revision: int
    number: int


def _selected(table):
    keys = table.selection()
    return int(keys[0]) if keys else None


def _selected_cue(table):
    keys = table.selection()
    return cue_number.parse_wire(keys[0]) if keys else None


def _empty(table):
    table.delete(*table.get_children())


def _panel(parent):
    return tk.Frame(parent, bg=PANEL, padx=12, pady=10)


def _page(parent):
    return tk.Frame(parent, bg=BG, padx=3, pady=6)


def _split(parent, ratio):
    parent.rowconfigure(0, weight=1)
    panels = []
    for i, weight in enumerate(ratio):
        box = _panel(parent)
        parent.columnconfigure(i, weight=weight)
        box.grid(row=0, column=i, sticky="nsew", padx=4)
        panels.append(box)
    return panels


class TeamGuest:
    """Dedicated Tk root. The caller supplies a bounded, authenticated connector."""
    def __init__(self, root, connect):
        self.root = self.win = root
        self._connect = connect
        self.closed = self.confirming = False
        self.channel = self.pending = self.access = self.uncertain = None
        self.health = self.sheet = self.page = self.shown = None
        self.expires_at = 0.0
        self.model_revision = None
        self.epoch = self.tag = 0
        self.draft = []
        self.draft_base = None
        self.paths = [""]*3
        self.reviewed = False
        self.valid = False
        self.host = tk.StringVar(root)
        self.port = tk.StringVar(root, "17435")
        self.sequence = tk.StringVar(root, "1")
        self.kind = tk.StringVar(root, shared.TITLES["LABEL_CUE"])
        self.part = tk.StringVar(root)
        self.name = tk.StringVar(root)
        self.erase = tk.BooleanVar(root)
        self.fade = tk.StringVar(root)
        self.delay = tk.StringVar(root)
        self.follow = tk.StringVar(root)
        self.mode = tk.StringVar(root, "Manuel")
        self.tracking = tk.StringVar(root)
        self._build()
        for var in (self.host, self.port):
            watch_write(root, var, self._destination_changed)
        watch_write(root, self.sequence, self._sequence_changed)
        watch_write(root, self.kind, self._target_changed)
        watch_write(root, self.erase, self._toggle)
        watch_write(root, self.mode, self._toggle)
        self._reset_private()
        self._note("Choisir l’adresse du maître et les trois fichiers PEM pour se connecter.")
        self._tick()

    def _build(self):
        root = self.root
        desktop_metrics(root)
        appearance.install(root)
        root.title("GrandFA   /   Poste invité")
        root.configure(bg=BG, padx=12, pady=10)
        root.geometry("1140x710")
        root.minsize(980, 650)
        root.protocol("WM_DELETE_WINDOW", self.request_close)
        desk_chrome.attach(root)
        root.bind("<Destroy>", self._destroyed, add="+")
        style = ttk.Style(root)
        style.configure("Collab.Treeview", rowheight=28, background=FIELD, fieldbackground=FIELD, foreground=INK)
        style.configure("Guest.TNotebook.Tab", padding=(13, 7))
        top = _row(root, 0)
        self.status = _label(top, width=1, anchor="w")
        self.status.pack(side="left", expand=True, fill="x")
        self.clock = _label(top, "Hors ligne", DIM, 14, width=17, anchor="e")
        self.clock.pack(side="right")
        rights = _row(root, 6)
        self.detail = _label(rights, color=DIM, width=1, anchor="w")
        self.detail.pack(side="left", fill="x", expand=True)
        self.refresh_button = _button(rights, "Relire les droits", self.refresh)
        self.renew_button = _button(rights, "Renouveler", self.renew)
        self.leave_button = _button(rights, "Quitter la session…", self.leave)
        self.disconnect_button = _button(rights, "Déconnecter…", self.disconnect)
        self.hint = _label(root, color=DIM, width=1, height=3, anchor="w",
                           wraplength=920, justify="left")
        self.hint.pack(side="bottom", fill="x", pady=(4, 0))
        self.tabs = ttk.Notebook(root, style="Guest.TNotebook")
        self.tabs.pack(fill="both", expand=True)
        self.connection_tab, self.sheet_tab, self.draft_tab, self.model_tab, self.receipt_tab = (
            _page(self.tabs) for _ in range(5))
        for tab, name in ((self.connection_tab, "Connexion"), (self.sheet_tab, "Feuille de conduite"),
                          (self.draft_tab, "Proposition"), (self.model_tab, "Modèle JSON"),
                          (self.receipt_tab, "Reçus et demandes")):
            self.tabs.add(tab, text=name)
        self._build_connection()
        self._build_sheet()
        self._build_draft()
        self._build_receipts()
        self.models = ModelPanel(self, self.model_tab)

    def _build_connection(self):
        left, right = _split(self.connection_tab, (3, 2))
        _label(left, "Rejoindre le poste maître", size=17).pack(anchor="w", pady=(3, 12))
        line = _row(left)
        _caption(line, "Adresse IPv4")
        self.host_field = _field(line, self.host, 16, stretch=True)
        _caption(line, "Port")
        self.port_field = _field(line, self.port, 6)
        _label(left, "Adresse privée ou 127.0.0.1   ·   Port de 1 024 à 65 535", DIM, 12).pack(anchor="w")
        _label(left, "Identité de cette connexion", size=15).pack(anchor="w", pady=(20, 4))
        self.file_labels = []
        self.file_buttons = []
        for i, title in enumerate(MATERIAL):
            line = _row(left)
            _caption(line, title)
            state = _label(line, color=DIM, size=12, anchor="e")
            state.pack(side="left", fill="x", expand=True, padx=7)
            self.file_labels.append(state)
            self.file_buttons.append(_button(line, "Choisir…", lambda n=i: self.choose(n)))
        line = _row(left, 12)
        self.reset_button = _button(line, "Effacer les choix", self.forget_paths, True)
        self.connect_button = _button(line, "Se connecter…", self.join, True)
        _label(right, "Ce que permet ton accès", size=16).pack(anchor="w", pady=5)
        for title, text in (
                ("Lecture", "Consulter la feuille du spectacle, les propositions et leurs reçus."),
                ("Édition", "Préparer des modifications de la feuille. Seul le maître peut les appliquer."),
                ("Modèle", "Proposer des niveaux sur la sélection aveugle autorisée par le maître."),
                ("Accès temporaire", "Le bail se renouvelle ici. Une coupure exige une reconnexion volontaire."),
                ("Fichiers PEM", "Vérifier la destination. Les trois fichiers sont à choisir à chaque connexion. "
                 "Le pupitre n’enregistre ni leurs chemins ni leur contenu.")):
            _label(right, title, LIVE).pack(anchor="w", pady=(8, 1))
            _label(right, text, DIM, 12, anchor="w", justify="left", wraplength=345).pack(anchor="w")

    def _build_sheet(self):
        left, right = _split(self.sheet_tab, (5, 1))
        line = _row(left)
        _caption(line, "Séquence")
        self.seq_field = _field(line, self.sequence, 6)
        self.read_button = _button(line, "Lire la feuille", self.read_sheet, True)
        self.prev_sheet = _button(line, "‹", lambda: self.turn_sheet(-1))
        self.next_sheet = _button(line, "›", lambda: self.turn_sheet(1))
        self.sheet_title = _label(left, size=14, width=1, height=2, anchor="w", wraplength=480, justify="left")
        self.sheet_title.pack(fill="x")
        self.sheet_info = _label(left, size=12, color=DIM, width=1, anchor="w")
        self.sheet_info.pack(fill="x")
        self.cues = shared._tree(left, (("Cue", 80), ("Nom", 120), ("Fondu ms", 87),
                                        ("Délai ms", 86), ("Passage", 101)), 7)
        self.cues.column("Cue", minwidth=80, stretch=False)
        self.cues.bind("<<TreeviewSelect>>", self._target_changed)
        _label(right, "Préparer une modification", size=15).pack(anchor="w")
        self.target = _label(right, color=LIVE, anchor="w", width=1)
        self.target.pack(fill="x", pady=5)
        self.kind_field = _field(_row(right), self.kind, 21, tuple(KINDS), edit=False, stretch=True)
        self.form = tk.Frame(right, bg=PANEL)
        self.form.pack(fill="x", pady=2)
        self.fields = {}
        parts, names, times, follow, tracking = [tk.Frame(self.form, bg=PANEL) for _ in range(5)]
        self.sections = (parts, names, times, follow, tracking)

        def item(box, key, label, variable, choices=()):
            line = _row(box)
            _caption(line, label)
            self.fields[key] = _field(line, variable, 13, choices, edit=False, stretch=True)

        item(parts, "part", "Partie 1–32", self.part)
        item(names, "name", "Nom", self.name)
        self.fields["erase"] = ttk.Checkbutton(names, text="Effacer le nom", variable=self.erase)
        self.fields["erase"].pack(anchor="w", pady=5)
        item(times, "fade", "Fondu (ms)", self.fade)
        item(times, "delay", "Délai (ms)", self.delay)
        item(follow, "mode", "Passage", self.mode, ("Manuel", "Automatique"))
        item(follow, "follow", "Attente (ms)", self.follow)
        item(tracking, "tracking", "Suivi", self.tracking, ("Activé", "Désactivé"))
        self.form_hint = _label(right, color=DIM, size=12, justify="left", anchor="nw",
                                 width=1, height=4, wraplength=302)
        self.form_hint.pack(fill="x", pady=5)
        self.review_button = _button(_row(right, 1), "Voir la proposition", self.review, True)
        self.add_button = _button(_row(right, 3), "Ajouter au lot", self.add, True)

    def _build_draft(self):
        left, right = _split(self.draft_tab, (2, 4))
        _label(left, "Ordre du lot", size=15).pack(anchor="w")
        self.draft_info = _label(left, color=DIM, width=1, anchor="w")
        self.draft_info.pack(fill="x", pady=6)
        self.lines = shared._tree(left, (("N°", 43), ("Cible", 109), ("Modification", 145)), 5)
        self.lines.bind("<<TreeviewSelect>>", lambda _: self._enable())
        line = _row(left)
        self.up_button = _button(line, "Monter", lambda: self.move(-1), True)
        self.down_button = _button(line, "Descendre", lambda: self.move(1), True)
        self.remove_button = _button(line, "Retirer", self.remove, True)
        line = _row(left)
        self.clear_button = _button(line, "Vider…", self.discard, True)
        self.back_button = _button(line, "Retour à la feuille", lambda: self.tabs.select(self.sheet_tab), True)
        _label(right, "Relire avant de proposer", size=15).pack(anchor="w")
        self.draft_view = Preview(right)
        self.draft_note = _label(right, color=GOLD, width=1, size=12, height=4, anchor="nw",
                                 wraplength=430, justify="left")
        self.draft_note.pack(fill="x", pady=3)
        self.propose_button = _button(_row(right, 1), "Envoyer au maître…", self.propose, True)

    def _build_receipts(self):
        left, right = _split(self.receipt_tab, (4, 3))
        line = _row(left)
        self.list_button = _button(line, "Relire les reçus", self.read_list, True)
        self.prev_receipt = _button(line, "‹", lambda: self.turn_list(-1))
        self.next_receipt = _button(line, "›", lambda: self.turn_list(1))
        self.list_info = _label(left, size=12, width=1, color=DIM, anchor="w")
        self.list_info.pack(fill="x")
        self.receipts = shared._tree(left, (("Lot", 45), ("Poste", 54), ("Demande", 76),
                                           ("Révision", 69), ("État", 99)), 6)
        self.receipts.bind("<<TreeviewSelect>>", self._receipt_changed)
        self._selection_watch = self.receipts.register(self._receipt_written)
        self.show_button = _button(_row(left, 1), "Examiner le lot", self.show, True)
        self.withdraw_button = _button(_row(left, 2), "Retirer ma proposition…", self.withdraw, True)
        self.checked_button = _button(_row(left, 2), "J’ai vérifié les reçus…", self.checked, True)
        self.receipt_title = _label(right, "Détail du lot", size=15, width=1, anchor="w")
        self.receipt_title.pack(fill="x")
        self.receipt_view = Preview(right)
        self.receipt_note = _label(right, color=DIM, width=1, height=7, size=12, anchor="nw",
                                   wraplength=337, justify="left")
        self.receipt_note.pack(fill="x")

    def _note(self, text, color=DIM):
        if not self.closed:
            self.hint.configure(text=text, fg=color)

    def _remaining(self):
        if not self.access:
            return 0
        return max(0, ceil(self.expires_at - time.monotonic()))

    def _online(self):
        return bool(not self.closed and self.channel and not self.channel.stop.is_set()
                    and self.access and self._remaining())

    def _idle(self):
        return not self.pending and not self.confirming and not self.closed

    def _ready(self):
        return self._idle() and self._online() and self.valid

    def model_current(self):
        return self.model_revision is None or bool(self.access and self.access.revision == self.model_revision)

    def _writer(self):
        return (self._ready() and self.access.member.role in ("EDIT", "MODEL")
                and self.model_current() and self.uncertain is None)

    def _current_draft(self):
        return (self._writer() and self.access.member.role == "EDIT"
                and (not self.draft or self.draft_base == self.access.revision))

    def _current_sheet(self):
        return bool(self.sheet and self._ready() and self.sheet.revision == self.access.revision
                    and str(self.sheet.sequence) == self.sequence.get())

    def _can_submit(self):
        return bool(self._current_draft() and self.draft and self.access.member.pending < 4
                    and self.access.member.last_nonce < MAX)

    def _chosen(self):
        return self.page.rows.get(_selected(self.receipts)) if self.page else None

    def _owned(self, p):
        if not p or not self.access:
            return False
        m = self.access.member
        return m.role in ("EDIT", "MODEL") and p.station == m.station and p.generation == m.generation

    def _readable(self, p):
        return bool(p and self.access and (self.access.member.role != "MODEL" or self._owned(p)))

    def _can_withdraw(self):
        p = self._chosen()
        return bool(self._writer() and self._owned(p) and p.state in shared.ACTIVE
                    and p.base == self.access.revision and self.shown
                    and p.key == self.shown.proposal.key and self.shown.proposal.state in shared.ACTIVE)

    def _enable(self):
        if self.closed:
            return
        idle, online = self._idle(), self._online()
        free = idle and self.channel is None
        ready = self._ready()
        editable = self._current_draft()
        permit = shared._permit
        for w in (self.host_field, self.port_field, *self.file_buttons, self.reset_button):
            permit(w, free)
        permit(self.connect_button, free and all(self.paths) and self.host.get() and self.port.get())
        permit(self.disconnect_button, self.channel and not self.channel.stop.is_set() and not self.confirming)
        permit(self.refresh_button, idle and online)
        permit(self.renew_button, idle and online and self.model_current())
        permit(self.leave_button, idle and online and self.uncertain is None)
        sheet_access = self.access and self.access.member.role != "MODEL"
        self.tabs.tab(self.receipt_tab, state="normal" if self.access else "disabled")
        self.tabs.tab(self.sheet_tab, state="normal" if sheet_access else "disabled")
        edit_access = self.access and self.access.member.role == "EDIT"
        self.tabs.tab(self.draft_tab, state="normal" if edit_access else "disabled")
        models = self.access and self.access.member.role in ("EDIT", "MODEL")
        self.tabs.tab(self.model_tab, state="normal" if models else "disabled")
        self.models.enable()
        for w in (self.list_button, self.receipts):
            permit(w, ready)
        for w in (self.read_button, self.seq_field, self.cues):
            permit(w, ready and sheet_access)
        permit(self.prev_sheet, ready and self.sheet and self.sheet.start)
        permit(self.next_sheet, ready and self.sheet and self.sheet.following is not None)
        form = editable and self._current_sheet()
        permit(self.kind_field, form)
        for key, w in self.fields.items():
            permit(w, form and not (key == "name" and self.erase.get())
                   and not (key == "follow" and self.mode.get() != "Automatique"))
        needs_cue = KINDS.get(self.kind.get()) not in ("LABEL_SEQ", "TRACKING")
        permit(self.add_button, form and len(self.draft) < 16 and (not needs_cue or _selected_cue(self.cues)))
        permit(self.review_button, idle and edit_access)
        line = _selected(self.lines)
        permit(self.lines, idle)
        permit(self.up_button, editable and line and line > 1)
        permit(self.down_button, editable and line and line < len(self.draft))
        permit(self.remove_button, editable and line)
        permit(self.clear_button, idle and self.draft)
        permit(self.back_button, idle)
        permit(self.propose_button, self._can_submit())
        permit(self.prev_receipt, ready and self.page and self.page.start)
        permit(self.next_receipt, ready and self.page and self.page.next is not None)
        permit(self.show_button, ready and self._readable(self._chosen()))
        permit(self.withdraw_button, self._can_withdraw())
        permit(self.checked_button, ready and self.uncertain and self.reviewed)

    def _display_rights(self):
        if not self.access:
            self.status.configure(text="Aucune session", fg=DIM)
            self.detail.configure(text="Aucun accès actif", fg=DIM)
            self.clock.configure(text="Hors ligne", fg=DIM)
            return
        access, member = self.access, self.access.member
        role = shared.RIGHTS[member.role]
        self.status.configure(text=f"Poste {member.station}   ·   {role}   ·   Session {access.session}", fg=LIVE)
        status = f"Révision {access.revision}   ·   {member.pending} / 4 en attente" if self.valid else "Droits à relire"
        self.detail.configure(text=status, fg=INK if self.valid else GOLD)
        self._show_clock()

    def _show_clock(self):
        left = self._remaining()
        text = f"Bail   ·   {left} s"
        if self.clock["text"] != text:
            self.clock.configure(text=text, fg=GOLD if left <= 15 else LIVE)

    def _confirm(self, title, text, *, interrupt=False):
        if self.closed or self.confirming or (self.pending and not interrupt):
            return False
        epoch, pending = self.epoch, self.pending
        self.confirming = True
        self._enable()
        try:
            approved = messagebox.askyesno(title, text, icon="warning", default="no", parent=self.root)
        except tk.TclError:
            approved = False
        finally:
            self.confirming = False
            self._enable()
        if self.closed or self.epoch != epoch or self.pending is not pending:
            return False
        if not approved:
            self._note("Attente maintenue." if pending else "Opération annulée. Aucun changement envoyé.")
        return approved

    def _destination_changed(self, *_):
        if not self.closed:
            self.forget_paths()

    def _display_paths(self):
        for i, label in enumerate(self.file_labels):
            label.configure(text="Choisi" if self.paths[i] else "À choisir", fg=LIVE if self.paths[i] else DIM)
        self._enable()

    def forget_paths(self):
        self.epoch += 1
        self.paths[:] = [""]*3
        if not self.closed:
            self._display_paths()

    def choose(self, index):
        if not self._idle() or self.channel or index not in (0, 1, 2):
            return
        epoch = self.epoch
        try:
            path = filedialog.askopenfilename(
                parent=self.root, title=MATERIAL[index],
                filetypes=(("PEM", ("*.pem", "*.crt", "*.key", "*.cer")), ("Tous les fichiers", "*")))
        except (OSError, tk.TclError):
            self._note("Choix de fichier indisponible.", ERROR)
            return
        if self.closed or self.channel or self.epoch != epoch or not path:
            return
        if not isinstance(path, str) or not os.path.isabs(path) or any(c in path for c in "\r\n\0"):
            self._note("Fichier non sélectionné. Indiquer un chemin local complet.", ERROR)
            return
        self.paths[index] = path
        self.epoch += 1
        self._display_paths()

    def join(self):
        if not self._idle() or self.channel:
            return
        try:
            host, port = endpoint(self.host.get(), self.port.get())
            if not all(self.paths):
                raise ValueError("Choisir chacun des trois fichiers PEM.")
        except ValueError as e:
            self._note(str(e), ERROR)
            return
        if not self._confirm("Connexion de l’invité", f"Joindre le maître {host} sur le port {port} ?\n\n"
                             "Le certificat de ce poste servira à ouvrir la session. Vérifier la destination."):
            return
        parameters = [host, port, *self.paths]
        self.forget_paths()
        self.pending = Request("CONNECT", time.monotonic())
        try:
            self.channel = _Channel(self._connect, parameters)
        except (OSError, RuntimeError):
            parameters.clear()
            self.pending = None
            self._note("Impossible de démarrer la connexion.", ERROR)
        else:
            self._note("Connexion et lecture des droits en cours.")
            self._wake()
        self._enable()

    def _send(self, verb, suffix="", target=None):
        if not self._idle() or not self._online() or (not self.valid and verb not in ("STATUS", "RENEW", "LEAVE")):
            return
        if verb not in ("STATUS", "RENEW", "LEAVE", "SHEET", "LIST", "SHOW", "SUBMIT", "WITHDRAW"):
            raise ValueError("Opération invitée inconnue.")
        if ((verb in WRITES and self.uncertain) or (verb == "RENEW" and not self.model_current())
                or (verb in ("SUBMIT", "WITHDRAW") and not self._writer())):
            return
        request = verb + (f" {suffix}" if suffix else "")
        if not request.isascii() or not request.isprintable() or len(request) > 2200:
            raise ValueError("Requête hors limites.")
        self.pending = Request(verb, time.monotonic(), target)
        self.channel.commands.put(request)
        self._note("Réponse du maître en attente.")
        self._wake()
        self._enable()

    def refresh(self):
        self._send("STATUS")

    def renew(self):
        self._send("RENEW")

    def leave(self):
        if self.uncertain:
            self._note("Vérifier le reçu en attente avant de quitter la session. Déconnecter reste possible.", GOLD)
            return
        if self._idle() and self._online() and self._confirm(
                "Quitter la session", "Libérer ce poste et retirer ses propositions en attente ?\n\n"
                "Pour revenir, le maître devra accorder un nouveau droit. Le brouillon local sera effacé."):
            self._send("LEAVE")

    def disconnect(self):
        if self.closed or self.confirming or not self.channel or self.channel.stop.is_set():
            return
        if self.pending:
            if self._confirm("Interrompre l’attente", "Fermer la connexion et effacer le brouillon local ?\n\n"
                             "Une demande en cours peut déjà avoir été reçue par le maître.", interrupt=True):
                self._drop("Échange interrompu. Vérifier les droits avant de reprendre.", GOLD)
        elif self._confirm("Déconnexion", "Fermer la connexion et effacer le brouillon local ?\n\n"
                           "Le bail peut rester actif jusqu’à son échéance. Les propositions déjà reçues "
                           "ne sont pas retirées par cette action."):
            self._drop("Connexion fermée. Pour reprendre, choisir les fichiers et se reconnecter.", DIM)

    def _uncertainty(self):
        if not self.uncertain:
            return ""
        lost = self.uncertain
        if lost.verb == "SUBMIT":
            label = f"la demande {lost.number}"
        elif lost.verb == "WITHDRAW":
            label = f"le retrait du lot {lost.number}"
        else:
            label = "le départ du poste"
        return (f"Résultat inconnu pour {label}. Session {lost.identity[0]}, poste {lost.identity[1]}, "
                f"attribution {lost.identity[2]}, révision {lost.revision}. "
                "Vérifier les reçus avec le maître avant de proposer à nouveau.")

    def _uncertain_write(self, request):
        if request and self.access and request.verb in WRITES and not self.uncertain:
            # A replayed receipt can already show the next revision. Always
            # identify the operation at its original base, even after a commit.
            if request.verb == "SUBMIT":
                number, base = request.target[:2]
            elif request.verb == "WITHDRAW":
                number, base = request.target.ident, request.target.base
            else:
                number, base = 0, self.access.revision
            self.uncertain = Unconfirmed(request.verb, self.access.identity, base, number)

    def _drop(self, message, color=ERROR):
        self._uncertain_write(self.pending)
        if self.channel:
            self.channel.cancel()
        self.pending = self.access = self.model_revision = None
        self.valid = False
        self.epoch += 1
        self.reviewed = False
        self._reset_private()
        if self.uncertain:
            message = f"{message} {self._uncertainty()}"
            color = GOLD
        self._note(message, color)
        self._enable()

    def _wake(self):
        if self.health:
            self.root.after_cancel(self.health)
        self.health = self.root.after(15, self._tick)

    def _tick(self):
        self.health = None
        if self.closed:
            return
        if self.channel and self.channel.stop.is_set():
            if self.channel.closed.is_set():
                self.channel = None
                self._enable()
        elif self.channel and self.pending:
            req = self.pending
            timeout = 13 if req.verb == "CONNECT" else 8
            if time.monotonic() - req.sent >= timeout:
                self._drop("Délai dépassé. Se reconnecter pour reprendre.")
            else:
                try:
                    reply = self.channel.replies.get_nowait()
                except Empty:
                    pass
                else:
                    if reply is None:
                        self._drop("Connexion perdue ou indisponible. Vérifier la destination et les fichiers PEM.")
                    else:
                        sent, message = reply
                        self._receive(message, req, sent)
        if self.access:
            if not self._remaining():
                self._drop("Bail arrivé à échéance. Vérifier le droit avec le maître et se reconnecter.", GOLD)
            else:
                self._show_clock()
        self.health = self.root.after(40 if self.pending else 150, self._tick)

    def _reset_private(self):
        self.tabs.select(self.connection_tab)
        self.forget_paths()
        self.sequence.set("1")
        self.kind.set(shared.TITLES["LABEL_CUE"])
        self._clear_sheet()
        self._clear_draft()
        self._clear_receipts()
        self.models.reset()
        self._display_rights()
        self._enable()

    def _sequence_changed(self, *_):
        if not self.closed:
            self.epoch += 1
            self._clear_sheet()

    def _clear_sheet(self):
        self.sheet = None
        if self.access and self.access.member.role == "EDIT":
            self.models.reset()
        _empty(self.cues)
        self.sheet_title.configure(text="Aucune séquence lue", fg=DIM)
        self.sheet_info.configure(text="Choisir la séquence puis lire sa feuille.")
        self._target_changed()

    def _target_changed(self, *_):
        if self.closed:
            return
        self.epoch += 1
        sheet = self.sheet
        cue = sheet.rows.get(_selected_cue(self.cues)) if sheet else None
        kind = KINDS.get(self.kind.get())
        needs_cue = kind not in ("LABEL_SEQ", "TRACKING")
        caption = "Lire la feuille"
        if sheet and needs_cue:
            caption = f"Cue {sheet.sequence}:{cue.ident}" if cue else "Sélectionner une cue"
        elif sheet:
            caption = f"Séquence {sheet.sequence}"
        self.target.configure(text=caption)
        raw = (cue.name if kind == "LABEL_CUE" and cue else
               sheet.name if kind == "LABEL_SEQ" and sheet else "-")
        self.name.set(shared.decode_name(raw) if raw not in ("-", "HIDDEN") else "")
        self.erase.set(False)
        self.part.set("")
        self.fade.set(str(cue.fade) if cue and kind == "CUE_TIME" else "")
        self.delay.set(str(cue.delay) if cue and kind == "CUE_TIME" else "")
        automatic = bool(kind == "FOLLOW" and cue and cue.follow != "OFF")
        self.mode.set("Automatique" if automatic else "Manuel")
        self.follow.set(cue.follow if automatic else "")
        self.tracking.set(shared.display_value("TRACKING", sheet.tracking) if sheet else "")
        display = (kind in ("LABEL_PART", "PARTTIME"), kind in ("LABEL_SEQ", "LABEL_CUE", "LABEL_PART"),
                   kind in ("CUE_TIME", "PARTTIME"), kind == "FOLLOW", kind == "TRACKING")
        for group, visible in zip(self.sections, display):
            group.pack_forget()
            if visible:
                group.pack(fill="x")
        notes = {
            "LABEL_PART": "La partie doit exister ou être créée au préalable dans le lot. Nom public, 80 octets maximum.",
            "PARTTIME": "Une partie absente sera créée. Le maître contrôle son état actuel au moment de la relecture.",
            "CUE_TIME": "Les temps d’une cue peuvent concerner plusieurs attributs.",
            "FOLLOW": "Un passage automatique peut lancer la cue suivante dès l’échéance, même à zéro milliseconde.",
            "TRACKING": "Le suivi change les valeurs héritées aux prochaines lectures de la séquence.",
        }
        hint = notes.get(kind, "Nom public de 1 à 80 octets. Ne pas y inscrire d’identifiants privés.")
        if self.access and self.access.member.role == "READ":
            hint = "Lecture seule. L’accès Édition est nécessaire pour préparer une proposition."
        self.form_hint.configure(text=hint)
        self._enable()

    def _toggle(self, *_):
        self._enable()

    def read_sheet(self, start=0):
        if not self._ready() or self.access.member.role == "MODEL":
            return
        try:
            seq = number(self.sequence.get(), "Séquence", 1, 65535)
        except ValueError as exc:
            self._note(str(exc), ERROR)
            return
        if str(seq) != self.sequence.get():
            self.sequence.set(str(seq))
        self.tag += 1
        self._clear_sheet()
        self._send("SHEET", f"{seq} {start} {self.tag}", (seq, start, self.tag))

    def turn_sheet(self, delta):
        if self._current_sheet() and delta in (-1, 1):
            start = self.sheet.start + delta*PAGE
            if 0 <= start < self.sheet.total:
                self.read_sheet(start)

    def _show_sheet(self, words, req):
        seq, start, tag = req.target
        sheet = parse_sheet(words, tag)
        if sheet.sequence != seq or sheet.start != start or str(seq) != self.sequence.get():
            raise ValueError("Autre page de feuille.")
        self._context(sheet.session, sheet.revision)
        self.sheet = sheet
        self.models.show_context()
        title = shared.decode_name(sheet.name)
        self.sheet_title.configure(text=f"Séquence {seq}   ·   {title}", fg=INK)
        count = len(sheet.rows)
        first, last = (start+1, start+count) if count else (0, 0)
        self.sheet_info.configure(text=f"{first}–{last} sur {sheet.total}   ·   Suivi "
                                  f"{shared.display_value('TRACKING', sheet.tracking).lower()}"
                                  f"   ·   Révision {sheet.revision}")
        for row in sheet.rows.values():
            follow = "Manuel" if row.follow == "OFF" else f"{row.follow} ms"
            self.cues.insert("", "end", iid=str(row.ident), values=(
                str(row.ident), shared.decode_name(row.name), row.fade, row.delay, follow))
        self._target_changed()
        self._note("Feuille relue. Sélectionner une cue pour en voir les valeurs.", LIVE)

    def add(self):
        if not self._current_draft() or not self._current_sheet():
            return
        try:
            kind = KINDS.get(self.kind.get())
            if kind == "FOLLOW" and self.mode.get() not in ("Manuel", "Automatique"):
                raise ValueError("Choisir un passage manuel ou automatique.")
            step = resolve(self.sheet, _selected_cue(self.cues), kind,
                           part=self.part.get(), name=self.name.get(), erase=self.erase.get(),
                           fade=self.fade.get(), delay=self.delay.get(), follow=self.follow.get(),
                           automatic=self.mode.get() == "Automatique",
                           tracking={"Activé": "ON", "Désactivé": "OFF"}.get(self.tracking.get()))
            proposal_body([*self.draft, step])
        except ValueError as exc:
            self._note(str(exc), ERROR)
            return
        self.draft.append(step)
        self.draft_base = self.sheet.revision
        self._draw_draft(len(self.draft))
        self._note(f"Ligne {len(self.draft)} ajoutée au brouillon local. Aucune proposition envoyée.", LIVE)

    def _clear_draft(self):
        self.draft.clear()
        self.draft_base = None
        self._draw_draft()

    def _draw_draft(self, select=None):
        self.epoch += 1
        _empty(self.lines)
        count = len(self.draft)
        if count:
            for i, step in enumerate(self.draft, 1):
                self.lines.insert("", "end", iid=str(i), values=(i, step.target, shared.TITLES[step.kind]))
            if select:
                self.lines.selection_set(str(select))
                self.lines.see(str(select))
            size = len(proposal_body(self.draft))
            self.draft_view.show(descriptions(self.draft))
            stale = self.access and self.draft_base != self.access.revision
            self.draft_info.configure(text=f"R{self.draft_base}   ·   {count} / 16   ·   {size} / 2 048 octets",
                                      fg=ERROR if stale else DIM)
            info = ("Révision dépassée. Vider ce brouillon et repartir d’une feuille à jour."
                    if stale else shared.warning(self.draft))
            self.draft_note.configure(text=info, fg=ERROR if stale else GOLD)
        else:
            self.draft_view.show([("", "Préparer des modifications depuis la feuille de conduite.", DIM)])
            self.draft_info.configure(text="Brouillon vide", fg=DIM)
            self.draft_note.configure(text="Une proposition reste en attente jusqu’à la décision du maître.", fg=DIM)
        self.tabs.tab(self.draft_tab, text=f"Proposition   ({count})" if count else "Proposition")
        self.review_button.configure(text=f"Voir la proposition   ({count})" if count else "Voir la proposition")
        self._enable()

    def review(self):
        if self.access and self.access.member.role == "EDIT":
            self.tabs.select(self.draft_tab)
            if self.access.member.pending >= 4:
                self._note("Quatre lots en attente. Relire les droits ou consulter les reçus avant de proposer.", GOLD)

    def move(self, delta):
        n = _selected(self.lines)
        if self._current_draft() and n and delta in (-1, 1) and 1 <= n+delta <= len(self.draft):
            self.draft.insert(n-1+delta, self.draft.pop(n-1))
            self._draw_draft(n+delta)

    def remove(self):
        n = _selected(self.lines)
        if self._current_draft() and n:
            self.draft.pop(n-1)
            if not self.draft:
                self.draft_base = None
            self._draw_draft(min(n, len(self.draft)))

    def discard(self):
        if self.draft and self._confirm("Vider la proposition", "Effacer les modifications préparées localement ?"):
            self._clear_draft()
            self._note("Brouillon vidé. Les propositions déjà reçues par le maître restent inchangées.")

    def propose(self):
        if not self._can_submit():
            return
        if self.tabs.select() != str(self.draft_tab):
            self.review()
            return
        m = self.access.member
        nonce, base, steps = m.last_nonce+1, self.draft_base, tuple(self.draft)
        body = proposal_body(steps)
        text = (f"Envoyer les {len(steps)} modification(s) au maître ?\n\n"
                f"Poste {m.station}   ·   Demande {nonce}   ·   Révision {base}\n"
                "Les noms seront visibles par les autres membres.\n\n" + shared.warning(steps))
        if (self._confirm("Proposer ce lot", text) and self._can_submit()
                and tuple(self.draft) == steps and self.tabs.select() == str(self.draft_tab)):
            self._send("SUBMIT", f"{nonce} {base} {body}", (nonce, base, len(steps)))

    def _clear_receipts(self):
        self.reviewed = False
        self.page = self.shown = None
        _empty(self.receipts)
        self.list_info.configure(text="Aucun reçu lu")
        self._receipt_changed()

    def _receipt_changed(self, *_):
        if self.closed:
            return
        p = self._chosen()
        if self.shown and (not p or p.key != self.shown.proposal.key):
            self.shown = None
        if not self.shown:
            self.receipt_title.configure(text="Détail du lot")
            self.receipt_view.show([("", "Choisir un lot puis « Examiner le lot ».", DIM)])
            if p:
                who = "Ta proposition" if self._owned(p) else f"Poste {p.station}"
                self.receipt_note.configure(text=f"{who}   ·   Lot {p.ident}   ·   Demande {p.nonce}\n"
                                            f"Attribution {p.generation}   ·   Révision {p.base}", fg=INK)
            elif self.uncertain:
                self.receipt_note.configure(text=self._uncertainty(), fg=GOLD)
            else:
                self.receipt_note.configure(text="Seul l’auteur d’une proposition en attente peut la retirer.",
                                            fg=DIM)
        self._enable()

    def read_list(self, start=0):
        if self._ready():
            self._clear_receipts()
            self._send("LIST", str(start), start)

    def turn_list(self, delta):
        if self.page and delta in (-1, 1):
            start = self.page.start + delta*shared.PAGE
            if 0 <= start < self.page.total:
                self.read_list(start)

    def _show_list(self, words, req):
        page = shared.parse_list(words)
        if req.target != page.start:
            raise ValueError("Page de reçus inattendue.")
        self._context(page.session, page.revision)
        self.page = page
        for p in page.rows.values():
            item = "pending" if p.state in shared.ACTIVE else "done" if p.state == "APPLIED" else "off"
            self.receipts.insert("", "end", iid=str(p.ident), tags=(item,),
                                 values=(p.ident, p.station, p.nonce, p.base, shared.STATES[p.state]))
        count = len(page.rows)
        first, last = (page.start+1, page.start+count) if count else (0, 0)
        self.list_info.configure(text=f"{first}–{last} sur {page.total}   ·   Révision {page.revision}")
        if self.uncertain:
            self.reviewed = True
            self._note(self._uncertainty(), GOLD)
        else:
            self._note("Reçus relus. Choisir un lot pour en vérifier le contenu.", LIVE)

    def show(self):
        p = self._chosen()
        if self._ready() and self._readable(p):
            self.shown = None
            self._receipt_changed()
            self._send("SHOW", str(p.ident), p)

    def _show_detail(self, words, req):
        data = shared.parse_preview(words, guest=True)
        p = data.proposal
        if (p.key != req.target.key or self._chosen() != req.target
                or (req.target.state not in shared.ACTIVE and req.target.state != p.state)
                or bool(data.ids) != (self.access.member.role == "MODEL")
                or (data.ids and not self._owned(p))):
            raise ValueError("Lot différent.")
        self._context(data.session, data.revision)
        if not self.page:
            self._note("Révision modifiée. Relire les reçus.", GOLD)
            return
        self.shown = data
        self.page = replace(self.page, rows={**self.page.rows, p.ident: p})
        self.receipts.set(str(p.ident), "État", shared.STATES[p.state])
        self.receipt_title.configure(text=f"Lot {p.ident}   ·   {shared.STATES[p.state]}")
        self.receipt_view.show(shared.model_rows(data) if data.ids else descriptions(data.effects))
        result = f" → {p.committed}" if p.committed is not None else ""
        who = "Ta proposition" if self._owned(p) else f"Poste {p.station}"
        self.receipt_note.configure(text=f"{who}   ·   Demande {p.nonce}   ·   Révision {p.base}{result}\n"
                                    + shared.warning(data.effects), fg=GOLD)
        self._note("Consultation du lot. L’application est réservée au maître.")

    def _receipt_written(self, command, _):
        # Tk peut rendre la main avant les notifications TreeviewSelect,
        # y compris après un aller-retour sur la ligne initiale.
        words = self.root.tk.splitlist(command)
        if len(words) > 2 and words[1] == "selection":
            self.epoch += 1
            self.shown = None

    def withdraw(self):
        if not self._can_withdraw():
            return
        p = self._chosen()
        first = self.shown.effects[0]
        label = shared.TITLES.get(first.kind, "Modèle")
        question = (f"Retirer le lot {p.ident}, demande {p.nonce} ?\n\n"
                    f"Session {self.access.session}   ·   Poste {p.station}   ·   Attribution {p.generation}\n"
                    f"Révision {p.base}   ·   Première modification   {label} {first.target}\n\n"
                    "Le maître ne pourra plus l’appliquer si le retrait est accepté.")
        trace = ("execution", self.receipts, "enter", self._selection_watch)
        try:
            self.root.tk.call("trace", "add", *trace)
            try:
                approved = self._confirm("Retirer la proposition", question)
            finally:
                if not self.closed:
                    self.root.tk.call("trace", "remove", *trace)
        except tk.TclError:
            approved = False
        if not self.closed and self.access and not self.shown:
            self._receipt_changed()
            self._note("Sélection modifiée. Examiner le lot avant de demander son retrait.", GOLD)
        elif approved and self._can_withdraw() and self._chosen() is p:
            self._send("WITHDRAW", str(p.ident), p)

    def checked(self):
        if not (self._ready() and self.uncertain and self.reviewed and self.page):
            return
        previous, page, access = self.uncertain, self.page, self.access
        member = access.member
        context = (f"Poste actuel   ·   session {access.session}, poste {member.station}, "
                   f"attribution {member.generation}, révision {access.revision}.")
        if previous.identity != access.identity:
            context += "\nL’attribution a changé. La liste actuelle peut ne plus contenir l’ancien reçu."
        else:
            context += "\nAprès un redémarrage, les mêmes numéros peuvent désigner un autre lot. Comparer son contenu."
        prompt = (self._uncertainty() + "\n\n" + context
                  + "\n\nAs-tu vérifié le résultat avec le maître ? Aucun renvoi ne sera effectué.")
        if (self._confirm("Vérification après coupure", prompt) and self._ready()
                and self.uncertain is previous and self.reviewed and self.page is page and self.access is access):
            self.uncertain = None
            self.reviewed = False
            # Les détails examinés pour lever un doute ne valent pas relecture
            # du lot à retirer sur la connexion actuelle.
            self.shown = None
            self._receipt_changed()
            self._note("Vérification signalée. Relire la feuille pour proposer ou examiner le lot pour le retirer.", LIVE)
            self._clear_sheet()
            self._enable()

    def _context(self, session, revision):
        previous = self.access
        if not previous or previous.session != session or previous.revision > revision:
            raise ValueError("Contexte de session inattendu.")
        if previous.revision != revision:
            self.epoch += 1
            self.access = replace(previous, revision=revision)
            self.models.reset()
            self._clear_sheet()
            self._clear_receipts()
            self._draw_draft()

    def _access_reply(self, words, req, sent):
        access = parse_access(words)
        deadline = sent + (access.member.expires - access.now) / 1000
        if req.verb == "CONNECT":
            self.model_revision = access.revision if access.member.role == "MODEL" else None
        else:
            old = self.access
            if (old.identity != access.identity or old.now > access.now
                    or old.member.last_nonce > access.member.last_nonce
                    or old.member.expires > access.member.expires):
                raise ValueError("Identité ou horloge modifiée.")
            # A second observation of the same grant deadline (including a
            # late duplicate) cannot credit time already spent waiting.
            if old.member.expires == access.member.expires:
                deadline = min(deadline, self.expires_at)
            self._context(access.session, access.revision)
            self._clear_receipts()
        self.access = access
        self.valid = True
        self.expires_at = deadline
        self._enable()
        if req.verb == "CONNECT":
            tab = self.model_tab if self.access.member.role == "MODEL" else self.sheet_tab
            self.tabs.select(self.receipt_tab if self.uncertain else tab)
            self.models.show_context()
            self._target_changed()
        if self.uncertain:
            self._note(self._uncertainty(), GOLD)
        elif not self.model_current():
            self._note("Révision modifiée. Demander un nouveau droit Modèle. Les reçus restent accessibles.", GOLD)
        elif req.verb == "RENEW":
            self._note("Droit renouvelé par le maître.", LIVE)
        elif self.access.member.role == "MODEL":
            self._note("Modèle en aveugle. Lire la sélection autorisée ou consulter tes reçus.", LIVE)
        else:
            self._note("Droits confirmés. Lire la feuille ou consulter les reçus.", LIVE)

    def _receipt_reply(self, words, req):
        session, p, replay, revision = shared.parse_receipt(words)
        if not self._owned(p):
            raise ValueError("Reçu d’un autre poste.")
        if not replay and (revision != p.base or p.base != self.access.revision):
            raise ValueError("Le reçu ne correspond pas à la révision de départ.")
        if req.verb == "SUBMIT":
            if (p.nonce, p.base, p.steps) != req.target[:3] or (not replay and p.state != "PENDING"):
                raise ValueError("Demande différente.")
        elif p.key != req.target.key or p.state != "WITHDRAWN":
            raise ValueError("Retrait incohérent.")
        self._context(session, revision)
        self._clear_receipts()
        if replay:
            # A repeated nonce can refer to an earlier session on a recycled
            # endpoint. Only the operator may resolve an uncertain outcome.
            self._uncertain_write(req)
            self.reviewed = self.valid = False
            self._clear_draft()
            self.models.reset()
            self._note("Reçu déjà enregistré. Relire les droits et les reçus avant de poursuivre.", GOLD)
            return
        member = self.access.member
        if req.verb == "SUBMIT":
            if p.nonce != member.last_nonce + 1 or member.pending >= 4:
                raise ValueError("Numéro de demande dépassé.")
            member = replace(member, pending=member.pending+1, last_nonce=p.nonce)
            if req.target[3:] == ("MODEL",):
                self.models.clear()
            else:
                self._clear_draft()
            text = f"Lot {p.ident} reçu par le maître   ·   Demande {p.nonce}   ·   En attente de décision."
        else:
            member = replace(member, pending=max(0, member.pending-1))
            text = f"Retrait du lot {p.ident} confirmé. Le spectacle reste inchangé."
        self.access = replace(self.access, member=member)
        self.tabs.select(self.receipt_tab)
        self._note(text + " Relire les reçus pour connaître la suite.", LIVE)

    def _receive(self, message, req, sent):
        if self.closed or self.pending is not req:
            return
        self.pending = None
        scope = req.verb == "STATUS" and req.target == "MODEL"
        if message.startswith("ERR COLLAB PEER ") and message.isprintable() and len(message.split()) > 3:
            if scope or (self.access and self.access.member.role == "MODEL" and req.verb in ("SUBMIT", "RENEW")):
                self.models.reset()
                self.valid = False
                self._clear_receipts()
                self._display_rights()
                self._note("Modèle refusé. Relire les droits et vérifier les attributs, le mode aveugle et "
                           "la sélection. Toute nouvelle révision exige une nouvelle attribution.", ERROR)
                self._enable()
                return
            if req.verb in ("CONNECT", "STATUS", "RENEW", "LEAVE"):
                self._drop("Accès refusé. Vérifier l’autorisation et le bail avec le maître.")
                return
            self.valid = False
            self.models.reset()
            self._clear_sheet()
            self._clear_receipts()
            self._display_rights()
            self._note("Demande refusée. Relire les droits et la feuille pour vérifier la révision, "
                       "l’ordre des étapes et l’état des propositions.", ERROR)
            self._enable()
            return
        try:
            expected = "SCOPE" if scope else ("MEMBER" if req.verb in ("CONNECT", "STATUS") else req.verb)
            if not message.isascii() or not message.isprintable() or not message.startswith(f"OK COLLAB {expected} "):
                raise ValueError("Réponse inattendue.")
            words = message.split()[3:]
            if scope:
                self.models.scope_reply(shared.parse_scope(words))
            elif req.verb in ("CONNECT", "STATUS", "RENEW"):
                self._access_reply(words, req, sent)
            elif req.verb == "LEAVE":
                f = shared._fields(words, "session station generation revision")
                if (tuple(shared._num(f[k], 1) for k in ("session", "station", "generation"))
                        != self.access.identity[:3] or shared._num(f["revision"]) < self.access.revision):
                    raise ValueError("Autre attribution.")
                self._drop("Départ confirmé. Le maître a libéré le poste.", LIVE)
                return
            elif req.verb == "SHEET":
                self._show_sheet(words, req)
            elif req.verb == "LIST":
                self._show_list(words, req)
            elif req.verb == "SHOW":
                self._show_detail(words, req)
            elif req.verb in ("SUBMIT", "WITHDRAW"):
                self._receipt_reply(words, req)
            else:
                raise ValueError("Opération inconnue.")
        except ValueError:
            self._uncertain_write(req)
            self._drop("Réponse incohérente ou contexte modifié. Se reconnecter pour reprendre.")
            return
        if self.draft and self.draft_base != self.access.revision:
            self._note("Le spectacle a changé. Le brouillon reste consultable. Le vider et repartir "
                       "d’une feuille à jour pour proposer un autre lot.", GOLD)
        self._display_rights()
        self._enable()

    def request_close(self):
        if self.closed or self.confirming:
            return
        if self.pending and self.pending.verb in WRITES:
            self._note("Une demande est en cours. Attendre son reçu ou déconnecter explicitement.", GOLD)
            return
        if self.uncertain and not self._confirm(
                "Résultat à vérifier", self._uncertainty() + "\n\nFermer sans conserver ce rappel ?",
                interrupt=True):
            return
        if not (self.draft or self.models.model) or self._confirm(
                "Fermer le poste", "Fermer la connexion et effacer le brouillon local ?", interrupt=True):
            self.close()

    def _destroyed(self, event):
        if event.widget is self.root and not self.closed:
            self._release()

    def _release(self):
        self.closed = True
        if self.health:
            self.root.after_cancel(self.health)
            self.health = None
        if self.channel:
            self.channel.cancel()
        self.channel = self.access = self.pending = self.uncertain = None
        self.sheet = self.page = self.shown = self.draft_base = None
        self.draft.clear()
        self.models.release()
        self.draft_view.rows = self.receipt_view.rows = ()
        self.paths.clear()
        self.name.set("")

    def close(self):
        """Release only local resources. LEAVE needs a separate confirmation."""
        if self.closed:
            return
        self._release()
        self.root.destroy()
