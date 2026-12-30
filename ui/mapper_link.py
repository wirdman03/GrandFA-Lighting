"""Passerelle OSC. Aucune lecture distante ni émission à l’ouverture."""
from itertools import count
from math import ceil
from queue import Empty, Queue
import re
import threading
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import mapper_arguments as arguments_ui, query_catalog as catalog
    from .gridview import (BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, _button, _field,
                            _label, _row, _caption, number, watch_write)
    from .mapper_bindings import COLD_LOAD, notified_revision, CUE, OPACITY, SHORTCUTS, LIFETIME, MAX64, compatible, command
else:
    import mapper_arguments as arguments_ui, query_catalog as catalog
    from gridview import (BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, _button, _field,
                            _label, _row, _caption, number, watch_write)
    from mapper_bindings import COLD_LOAD, notified_revision, CUE, OPACITY, SHORTCUTS, LIFETIME, MAX64, compatible, command


PAGE = 128
REQUESTS = count(1)
WORKER = threading.BoundedSemaphore(1)
QUERY, MANUAL = "OSCQuery", "Manuelle"
STATES = {"OFF": "Coupée", "READY": "Cible prête", "ARMED": "Armée", "FAULT": "Défaut"}
TYPES = {"Entier": "i", "Flottant": "f", "Booléen": "T", "Texte": "s", "Impulsion": "I"}
TYPE_NAMES = {code: name for name, code in TYPES.items()} | {"F": "Booléen"}
TYPE_NAMES.update({k: f"{len(k)} réels" for k in arguments_ui.KINDS})


class Status(NamedTuple):
    generation: int
    state: str
    ip: str | None
    port: int | None
    sent: int
    errors: int
    dropped: int
    linked: bool
    mapped: int | None = None


class Target(NamedTuple):
    mode: str
    ip: str
    port: int
    host: catalog.Host | None = None


class Pending(NamedTuple):
    action: str
    generation: int | None
    target: Target | None = None
    link: bool = False
    size: int | None = None
    ticket: int | None = None
    all_maps: bool = False
    reload_http: tuple[str, int] | None = None


def endpoint(ip, port, *, udp=False):
    ip = catalog._ip(ip)
    if udp and ":" in ip:
        raise ValueError("La sortie OSC nécessite une adresse IPv4 unicast.")
    return ip, number(port, "Port", 1)


def _field_value(text, name):
    prefix, sep, value = text.partition("=")
    if not sep or prefix != name:
        raise ValueError(f"Champ {name} absent.")
    return value


def status(fields):
    keys = ("generation", "state", "ip", "port", "sent", "errors", "dropped", "linked")
    mapped = None
    if len(fields) == len(keys) + 1:
        mapped = number(_field_value(fields[-1], "mapped"), "Cues admises", 0, MAX64)
        fields = fields[:-1]
    if len(fields) != len(keys):
        raise ValueError("État de passerelle incomplet.")
    generation, state, ip, port, sent, errors, dropped, linked = (
        _field_value(word, key) for word, key in zip(fields, keys))
    generation = number(generation, "Génération", 0, MAX64)
    if state not in STATES or linked not in ("0", "1") or ((linked == "1" or mapped) and state != "ARMED"):
        raise ValueError("État de passerelle incohérent.")
    if ip == port == "-":
        if state not in ("OFF", "FAULT"):
            raise ValueError("Passerelle active sans destination.")
        ip = port = None
    else:
        ip, port = endpoint(ip, port, udp=True)
        if state == "OFF":
            raise ValueError("Adresse conservée après coupure.")
    return Status(generation, state, ip, port, number(sent, "Envois", 0, MAX64),
                  number(errors, "Erreurs", 0, MAX64), number(dropped, "Rejets", 0, MAX64),
                  linked == "1", mapped)


def previous_change(msg, generation):
    """Un ancien accusé ne participe à aucune confirmation en cours."""
    hit = re.fullmatch(r"OK BRIDGE (?:TARGET|ARM|LINK|MAP|UNMAP|OFF) generation=(0|[1-9][0-9]{0,19})", msg)
    return bool(hit and int(hit[1]) < generation)


def _wire_size(entry, text):
    # Chaînes OSC terminées par NUL et complétées au multiple de quatre.
    def padded(raw):
        return (len(raw) // 4 + 1) * 4

    if entry.kind in arguments_ui.KINDS:
        return padded(entry.path) + padded("," + entry.kind) + 4 * len(entry.kind)
    value = padded(text) if entry.kind == "s" else 4 if entry.kind in ("i", "f") else 0
    return padded(entry.path) + 4 + value


def _worker(ip, port, result):
    # Aucune référence au pupitre ou à Tk ne quitte le fil graphique.
    try:
        result.put(catalog.fetch(ip, port, timeout=2.0))
    except ValueError as exc:
        result.put(str(exc)[:220])
    except Exception:
        result.put("Lecture OSCQuery interrompue.")
    finally:
        WORKER.release()


class _Session:
    """Repère de connexion locale sans référence à un processus ni à une vue."""
    def __init__(self):
        self.revision = self.gateway_floor = 0


def _session(desk):
    proc = getattr(desk, "proc", None)
    if proc is None:
        return None
    if not hasattr(proc, "_lanterne_mapper_session"):
        proc._lanterne_mapper_session = _Session()
    return proc._lanterne_mapper_session


class MapperLink:
    def __init__(self, desk):
        self.desk = desk
        self.session = _session(desk)
        self.flight_generation = 0
        feed = getattr(getattr(desk, "readout", None), "feed", None)
        if self.session and feed and feed.process is desk.proc:
            self.session.revision = max(self.session.revision, feed.floor)
        self.cues = self.arguments = self.metrics = None
        self.win = tk.Toplevel(desk.root, bg=BG, padx=13, pady=10)
        self.win.title("GrandFA   /   MadMapper · passerelle OSC")
        width = max(1000, min(1180, self.win.winfo_screenwidth()-40))
        height = max(610, min(748, self.win.winfo_screenheight()-90))
        self.win.geometry(f"{width}x{height}")
        self.win.minsize(1000, 610)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.closed = self.syncing = False
        self.state = self.bound = self.authorized_generation = None
        self.catalog = self.previous = self.selection = None
        self.remap_additions = set()
        self.blocked = False
        self.changes, self.filtered = {}, []
        self.start = self.serial = self.flight_serial = 0
        self.last_status = self.flight_at = self.confirm_until = self.query_id = 0
        self.read_at = self.granted_at = None
        self.job = self.query_task = self.query_source = None
        self.query_online = False
        self.tag = self.pending = self.expected = self.feedback = self.confirm = None
        self.timer = self.watch = self.confirm_task = self.focus_task = None
        self.wait_at = None
        self.mode = tk.StringVar(self.win, QUERY)
        self.http_ip, self.http_port = tk.StringVar(self.win), tk.StringVar(self.win)
        self.udp_ip, self.udp_port = tk.StringVar(self.win), tk.StringVar(self.win)
        self.search = tk.StringVar(self.win)
        self.path, self.kind = tk.StringVar(self.win), tk.StringVar(self.win, "Entier")
        self.value = tk.StringVar(self.win)
        self._layout()
        for variables, callback in (
                ((self.http_ip, self.http_port), self._address_changed),
                ((self.udp_ip, self.udp_port), self._target_changed),
                ((self.path, self.kind), self._method_changed),
                ((self.mode,), self._mode_changed), ((self.value,), self._input_changed),
                ((self.search,), self._filter)):
            for variable in variables:
                watch_write(self.win, variable, callback)
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Deactivate>", self.cancel)
        self.win.bind("<FocusOut>", self._focus_out)
        self._catalog_info()
        self._detail()
        self._update()
        self.refresh()
        self.watch = self.win.after(500, self._tick)

    def _layout(self):
        top = _row(self.win)
        _label(top, "Passerelle OSC", size=18).pack(side="left", padx=(0, 12))
        self.status = _label(top, color=GOLD, size=15, anchor="w", wraplength=325, height=2, justify="left")
        self.status.pack(side="left", fill="x", expand=True)
        self.counts = _label(top, color=DIM, size=12, wraplength=255, height=2)
        self.counts.pack(side="left", padx=8)
        self.status_button = _button(top, "État", self.refresh)
        self.metrics_button = _button(top, "Rejets", self.open_metrics)
        self.off_button = _button(top, "Arrêt total", self.off)
        for button in (self.off_button, self.status_button, self.metrics_button):
            button.pack_configure(before=self.status, side="right")
        self.notice = _label(self.win, color=GOLD, size=13, justify="left", anchor="w",
                             wraplength=1010, height=2)
        self.notice.pack(fill="x", pady=(0, 6))
        self.hint = _label(self.win, color=DIM, size=13, justify="left", anchor="w",
                           wraplength=1010, height=2)
        self.hint.pack(side="bottom", fill="x", pady=(7, 0))
        area = tk.Frame(self.win, bg=BG)
        area.pack(expand=True, fill="both")
        area.rowconfigure(0, weight=1)
        for i, builder in enumerate((self._catalog_pane, self._control_pane)):
            area.columnconfigure(i, weight=1, uniform="views")
            pane = tk.Frame(area, bg=PANEL, padx=11, pady=7)
            pane.grid(row=0, column=i, sticky="nsew", padx=(5*i, 5*(1-i)))
            builder(pane)

    def _catalog_pane(self, pane):
        heading = _row(pane)
        title = _label(heading, "Catalogue OSCQuery", size=-16, width=1, anchor="w")
        title.pack(side="left", expand=True, fill="x")
        needed = int(title.tk.call("font", "measure", title["font"], title["text"])) + 6
        title.bind("<Configure>", lambda e: title.configure(
            text="Catalogue OSCQuery" if e.width >= needed else "OSCQuery"))
        self.files_button = _button(heading, "Fichiers A/B…", self.open_files)
        self.cut_button = _button(heading, "Couper puis relire", self.cut_query)
        row = _row(pane)
        _caption(row, "IP")
        _field(row, self.http_ip, 17, stretch=True)
        _caption(row, "Port HTTP")
        _field(row, self.http_port, 6)
        self.query_button = _button(row, "Lire", self.query)
        self.source = _label(pane, color=DIM, anchor="w", wraplength=457, height=2, justify="left", size=12)
        self.source.pack(fill="x", pady=2)
        row = _row(pane)
        _caption(row, "Filtrer")
        _field(row, self.search, 11, stretch=True)
        self.pages = _label(row, color=DIM, size=12)
        self.pages.pack(side="left", padx=7)
        self.back = _button(row, "‹", lambda: self.turn(-1))
        self.next = _button(row, "›", lambda: self.turn(1))
        box = tk.Frame(pane, bg=PANEL)
        box.pack(expand=True, fill="both", pady=3)
        columns = (("Chemin", 220), ("Type", 47), ("Accès", 77), ("Contrat", 88))
        ttk.Style(self.win).configure("MapperLink.Treeview", rowheight=29, font=("Helvetica", 13))
        self.table = ttk.Treeview(box, show="headings", columns=[key for key, _ in columns],
                                  style="MapperLink.Treeview", selectmode="browse", height=6)
        for name, width in columns:
            self.table.heading(name, text=name)
            self.table.column(name, width=width, anchor="w" if name == "Chemin" else "center", minwidth=45)
        bar = ttk.Scrollbar(box, orient="vertical", command=self.table.yview)
        bar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=bar.set)
        self.table.pack(fill="both", expand=True)
        self.table.tag_configure("changed", foreground=BG, background=GOLD)
        self.table.bind("<<TreeviewSelect>>", self._pick)

    def _control_pane(self, pane):
        _label(pane, "Destination UDP", size=16, anchor="w").pack(fill="x")
        row = _row(pane)
        self.mode_box = _field(row, self.mode, 10, (QUERY, MANUAL), False)
        _caption(row, "IP")
        self.ip_box = _field(row, self.udp_ip, 14, stretch=True)
        _caption(row, "Port")
        self.port_box = _field(row, self.udp_port, 6)
        self.binding = _label(pane, color=GOLD, anchor="w", justify="left", height=2, wraplength=460, size=12)
        self.binding.pack(fill="x")
        row = _row(pane)
        self.target_button = _button(row, "Définir la cible", self.target, True)
        self.arm_button = _button(row, "Armer", self.arm, True)
        self.link_button = _button(row, "Lier les GO", self.link, True)
        row = _row(pane, 5)
        _label(row, "Commande OSC", size=16).pack(side="left", expand=True, fill="x", anchor="w")
        self.cue_button = _button(row, "Cue…", lambda: self.shortcut(CUE))
        self.opacity_button = _button(row, "Opacité…", lambda: self.shortcut(OPACITY))
        row = _row(pane)
        _caption(row, "Chemin")
        self.path_box = _field(row, self.path, 34, stretch=True)
        self.detail = _label(pane, color=DIM, size=12, anchor="w", justify="left", wraplength=460, height=3)
        self.detail.pack(fill="x")
        row = _row(pane)
        self.type_box = _field(row, self.kind, 10, tuple(TYPES), False)
        _caption(row, "Valeur")
        self.value_box = _field(row, self.value, 16, ("",), True, True)
        self.args_button = ttk.Button(row, text="Détail…", command=self.open_arguments, width=0)
        self.preview = _label(pane, color=DIM, size=12, anchor="w", justify="left", height=2, wraplength=460)
        self.preview.pack(fill="x")
        row = _row(pane)
        self.send_button = _button(row, "Envoyer une fois", self.send, True)
        self.maps_button = _button(row, "Paramètres de cue…", self.open_cues, True)

    def open_arguments(self):
        self.cancel()
        if self.arguments:
            self.arguments.win.lift()
            return
        try:
            entry = compatible(self._entry())
            if self.mode.get() != QUERY or entry.kind not in arguments_ui.KINDS:
                return
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        self.arguments = arguments_ui.Arguments(self, entry)
        self.arguments.update()

    def _close_arguments(self):
        if self.arguments:
            self.arguments.close()

    def open_files(self):
        if not self.closed:
            if __package__:
                from .mapper_files import present
            else:
                from mapper_files import present
            return present(self.win)

    def open_cues(self):
        if self.closed:
            return
        self.cancel()
        if self.cues:
            self.cues.win.lift()
            return
        if __package__:
            from .mapper_cues import MapperCues
        else:
            from mapper_cues import MapperCues
        self.cues = MapperCues(self)
        self.cues._enable()

    def say(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    def _stop(self, name):
        task = getattr(self, name)
        if task:
            self.win.after_cancel(task)
            setattr(self, name, None)

    @property
    def gateway_floor(self):
        return self.session.gateway_floor if self.session else 0

    @gateway_floor.setter
    def gateway_floor(self, generation):
        if self.session:
            self.session.gateway_floor = max(self.session.gateway_floor, generation)

    def open_metrics(self):
        if (not self._check_session() or not self._online() or self.pending or self.expected
                or not self.state or self.state.generation < self.gateway_floor):
            return
        self.cancel()
        if self.metrics:
            self.metrics.win.lift()
            return
        if __package__:
            from .mapper_metrics import Monitor
        else:
            from mapper_metrics import Monitor
        self.metrics = Monitor(self, REQUESTS)

    def _online(self):
        proc = getattr(self.desk, "proc", None)
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and proc is not None and proc.poll() is None)

    def current_session(self):
        return not self.closed and self.session is _session(self.desk)

    def _check_session(self):
        if self.current_session():
            return True
        if not self.closed:
            self.session = _session(self.desk)
            self.flight_generation = 0
            self.query_id += 1
            self._failed("Moteur remplacé. Relire son état et confirmer de nouveau la cible.")
            if self.cues:
                self.cues.target = None
                self.cues._failed("Moteur remplacé. Relire la cue après vérification de la cible.")
        return False

    def close(self):
        if self.closed:
            return
        self.closed = True
        self._close_arguments()
        if self.cues:
            self.cues.close()
        for name in ("timer", "watch", "query_task", "confirm_task", "focus_task"):
            self._stop(name)
        self.job = self.query_source = self.catalog = self.previous = self.selection = self.state = None
        self.confirm = self.expected = self.pending = self.bound = None
        self.filtered.clear()
        self.remap_additions = set()
        self.changes.clear()
        if self.desk.mapper_link is self:
            self.desk.mapper_link = None
        self.win.destroy()
        for variable in (self.http_ip, self.http_port, self.udp_ip, self.udp_port,
                         self.path, self.kind, self.value, self.mode, self.search):
            variable.set("")

    def _focus_out(self, _):
        if self.confirm and not self.focus_task and not self.closed:
            self.focus_task = self.win.after_idle(self._check_focus)

    def _check_focus(self):
        self.focus_task = None
        try:
            widget = self.win.focus_displayof()
        except KeyError:
            widget = None
        if not widget or widget.winfo_toplevel() != self.win:
            self.cancel()

    def cancel(self, _=None):
        if self.confirm and not self.closed:
            self._stop("confirm_task")
            self.confirm = None
            self._captions()
            self.say("Confirmation annulée. Aucune commande envoyée.")

    def _captions(self):
        linked = self.state and self.state.linked
        seconds = max(1, ceil(self.confirm_until - time.monotonic()))
        for widget, verb, label in (
                (self.cut_button, "OFF", "Couper puis relire"),
                (self.target_button, "TARGET", "Définir la cible"),
                (self.arm_button, "ARM", "Armer"),
                (self.link_button, "LINK", "Couper les GO" if linked else "Lier les GO")):
            if self.confirm and self.confirm.action == verb:
                label = f"Confirmer · {seconds} s"
            widget.configure(text=label)

    def _confirm(self, request, text):
        if self.confirm == request and time.monotonic() < self.confirm_until:
            self.cancel()
            return True
        self.cancel()
        self.confirm = request
        self.confirm_until = time.monotonic() + 8
        self._captions()
        self.say(text + " Appuyer de nouveau sous 8 s pour confirmer.", GOLD)
        self.confirm_task = self.win.after(8000, self.cancel)
        return False

    def _stop_review(self, reason):
        review = self.cues.review if self.cues else None
        if review and not review.closed and (review.job or review.report):
            review._clear(reason)

    def _revoke(self):
        self._close_arguments()
        self._stop_review("Confirmation de cible interrompue. Vérifier la destination.")
        self.cancel()
        self.bound = self.authorized_generation = self.granted_at = None
        self.serial += 1

    def _address_changed(self, *_):
        self.catalog = self.read_at = None
        self.remap_additions = set()
        self.changes = {}
        if self.mode.get() == QUERY:
            self._mode_changed()
        self._filter()
        self._catalog_info()

    def _mode_changed(self, *_):
        self.query_id += 1
        self._revoke()
        self._suggest()
        self._select(None)
        self._catalog_info()
        self.say("Lire le catalogue puis choisir une commande." if self.mode.get() == QUERY
                 else "Saisie manuelle. Vérifier la cible, le chemin et le type sur le récepteur.", GOLD)

    def _suggest(self):
        ip = port = ""
        if self.mode.get() == QUERY and self.catalog:
            host = self.catalog.host
            if host.verified and host.transport == "UDP" and ":" not in host.osc_ip:
                ip, port = host.osc_ip, str(host.osc_port)
        self.syncing = True
        self.udp_ip.set(ip)
        self.udp_port.set(port)
        self.syncing = False

    def _target_changed(self, *_):
        if not self.syncing:
            self._revoke()
            self._update()

    def _method_changed(self, *_):
        if not self.syncing:
            self.syncing = True
            self.value.set("")
            self.syncing = False
            self._input_changed()

    def _input_changed(self, *_):
        if not self.syncing:
            self._close_arguments()
            self.cancel()
            self._detail()
            self._update()

    def _catalog_info(self):
        if self.job:
            text, color = "Lecture en cours… Deux requêtes au maximum.", GOLD
        elif not self.catalog:
            text, color = "Indiquer l’IP et le port HTTP. Seul Lire interroge le serveur.", DIM
        else:
            host = self.catalog.host
            age = int(time.monotonic() - self.read_at)
            name = host.name or "Sans nom"
            who = name if len(name) <= 50 else name[:49] + "…"
            result, color = "Destination UDP déclarée sur la même IP.", LIVE
            if age >= LIFETIME:
                result, color = "Catalogue expiré. Relire pour continuer.", ERROR
            elif not host.verified:
                result, color = host.reason, GOLD
            elif host.transport != "UDP" or ":" in host.osc_ip:
                result, color = "Consultation seule. Sortie en IPv4 UDP uniquement.", GOLD
            text = f"{who}  ·  {age} s\n{result}"
        self.source.configure(text=text, fg=color)

    def cut_query(self):
        """Only a matching OFF receipt followed by a tagged OFF status may start HTTP."""
        try:
            state = self._ready()
            if (self.mode.get() != QUERY or self.tag or state.state != "ARMED"
                    or state.generation >= MAX64 or state.mapped is None):
                raise ValueError("Vérifier la passerelle armée avant de couper et relire.")
            ip, port = endpoint(self.http_ip.get(), self.http_port.get())
            request = Pending("OFF", state.generation, reload_http=(ip, port))
            if self._confirm(request, f"Couper tous les GO et paramètres OSC vers {state.ip}:{state.port}, "
                                     f"oublier la cible puis lire {ip}:{port} ?"):
                # Keep only the old comparison baseline. Even if the HTTP
                # worker is busy, the old catalog must no longer allow edits.
                self._address_changed()
                self._send(request, f"BRIDGE OFF IF {state.generation}")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def note_added_paths(self, paths):
        """Une mesure peut démentir une absence, jamais la rétablir sans Lire."""
        if self.remap_additions is None or self.closed:
            return
        self.remap_additions.update(paths)
        if len(self.remap_additions) > catalog.MAX_NODES:
            # Ne pas évincer une alerte ancienne en cas de renouvellement massif.
            self.remap_additions = None
        plan = self.cues and self.cues.plan
        if plan and plan.remap:
            plan.remap.paths_changed()

    def block_catalog(self):
        """Keep diagnostic reads possible without renewing any write permission."""
        if self.closed or self.blocked or self.mode.get() != QUERY:
            return
        self.blocked = True
        self.cancel()
        self._close_arguments()
        self.say("Retour OSCQuery interrompu ou contrat modifié. Relire le catalogue avant tout envoi.", ERROR)
        self._update()
        if self.cues:
            self.cues.cancel()
            self.cues.sync_status(catalog_only=True)

    def query(self):
        if self.job or self.mode.get() != QUERY or self.pending or self.expected:
            return
        self.cancel()
        try:
            ip, port = endpoint(self.http_ip.get(), self.http_port.get())
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        # Une réponse peut déjà attendre dans la file Tk alors que le
        # verrou HTTP est libéré. Le clic invalide aussi cette réponse.
        self._stop_review("Actualisation du catalogue demandée. Relire la cue.")
        self.query_online = self._online()
        if not WORKER.acquire(blocking=False):
            self.say("Une autre lecture OSCQuery se termine. Réessayer dans un instant.", GOLD)
            return
        result = Queue(maxsize=1)
        self.job = self.query_id, time.monotonic(), result
        try:
            threading.Thread(target=_worker, args=(ip, port, result), daemon=True).start()
        except RuntimeError:
            WORKER.release()
            self.job = None
            self.say("Impossible d’ouvrir le lecteur OSCQuery.", ERROR)
            return
        self.query_source = self.catalog
        self._catalog_info()
        self._update()
        self.query_task = self.win.after(35, self._poll)
        if self.cues:
            self.cues.sync_status(catalog_only=True)

    def _poll(self):
        self.query_task = None
        query_id, started, result = self.job
        try:
            message = result.get_nowait()
        except Empty:
            if time.monotonic() - started < 3.0:
                self.query_task = self.win.after(35, self._poll)
                return
            message = "Lecture interrompue après 3 s."
        source = self.query_source
        self.job = self.query_source = None
        if self._check_session() and query_id == self.query_id and self.mode.get() == QUERY:
            # Le processus peut déjà avoir quitté avant le remplacement de
            # son objet. Une consultation lancée hors ligne reste possible.
            if self.query_online and not self._online():
                message = "Moteur déconnecté pendant la lecture. Réponse ignorée. Relire le catalogue."
            elif time.monotonic() - started >= 3.0:
                message = "Réponse tardive après 3 s. Relire le catalogue."
            self._adopt(message, started)
        elif source is not None and source is self.catalog:
            # Après LOAD ou changement de session, refuser aussi le repli
            # sur le catalogue que cette lecture devait actualiser.
            self._address_changed()
            if self.mode.get() == QUERY:
                self.say("Actualisation interrompue. Relire le catalogue avant de confirmer la cible.", ERROR)
        self._catalog_info()
        self._update()
        if self.cues:
            self.cues.sync_status(catalog_only=True)

    def _adopt(self, message, started):
        self._close_arguments()
        self._stop_review("Catalogue actualisé. Refaire un relevé.")
        old = self.previous
        if not isinstance(message, catalog.Catalog):
            self._address_changed()
            self.say(message, ERROR)
            return
        now = time.monotonic()
        stale = self.blocked or self.read_at is None or now - self.read_at >= LIFETIME
        self.blocked = False
        diff = catalog.compare(old, message) if old else None
        self.changes = dict(diff.changes) if diff else {}
        if diff and diff.same_host:
            for path, entry in old.entries.items():
                if not entry.writable and message.entries.get(path) == entry:
                    self.changes[path] = ""
        self.catalog = self.previous = message
        self.remap_additions = set()
        self.read_at = started
        self._suggest()
        changed = diff and (not diff.same_host or any(
            self.changes[path] for path, entry in old.entries.items() if entry.writable))
        if stale or changed:
            self._revoke()
            self._select(None)
        self._filter()
        self._detail()
        if changed:
            self.say((diff.reason or "Contrat modifié.") +
                     " Vérifier les différences et redéfinir la cible. Les liens déjà actifs restent à couper.", GOLD)
        elif not message.host.verified:
            self.say(message.host.reason + " Consultation seule.", GOLD)
        else:
            self.say(f"{len(message.entries)} commandes publiées. Choisir un chemin dans la liste.", LIVE)

    def _filter(self, *_):
        self.cancel()
        lookup = self.search.get().strip().casefold()
        self.filtered = []
        if self.catalog:
            for path in self.changes or self.catalog.entries:
                entry = self.catalog.entries.get(path)
                row = f"{path} {entry.description} {entry.kind} {entry.unit or ''}" if entry else path
                if lookup in row.casefold():
                    self.filtered.append(path)
        self.start = 0
        if self.selection:
            if self.selection in self.filtered:
                self.start = self.filtered.index(self.selection) // PAGE * PAGE
            else:
                self._select(None)
        self._draw()

    def turn(self, step):
        new = self.start + step * PAGE
        if 0 <= new < len(self.filtered):
            self.cancel()
            if self.selection:
                self._select(None)
            self.start = new
            self._draw()

    def _draw(self):
        self.table.delete(*self.table.get_children())
        n = len(self.filtered)
        stop = min(self.start + PAGE, n)
        self.pages.configure(text=f"{self.start+1}–{stop} / {n}" if n else "0")
        self.back.state(["!disabled" if self.start else "disabled"])
        self.next.state(["!disabled" if stop < n else "disabled"])
        for i in range(self.start, stop):
            path = self.filtered[i]
            entry = self.catalog.entries.get(path)
            change = self.changes.get(path)
            if entry is None:
                kind, access, info = "—", "—", "Retiré"
            else:
                kind = entry.kind or "—"
                access = ["Aucun", "Lecture", "Écriture", "L + É"][entry.access]
                try:
                    compatible(entry)
                    info = "Nouveau" if change == "Nouveau chemin." else "Modifié" if change else "Valide"
                except ValueError:
                    info = "Bloqué"
            self.table.insert("", "end", iid=str(i), values=(path, kind, access, info),
                              tags=("changed",) if change else ())
            if path == self.selection and self.mode.get() == QUERY:
                self.table.selection_set(str(i))

    def _pick(self, _):
        selected = self.table.selection()
        if selected and self.mode.get() == QUERY:
            path = self.filtered[int(selected[0])]
            if path != self.selection:
                self._select(path)
        elif selected:
            self.table.selection_remove(*selected)
            self.say("Sélectionner OSCQuery pour utiliser le catalogue.", GOLD)

    def _select(self, path):
        self._close_arguments()
        self.cancel()
        if not path and self.table.selection():
            self.table.selection_remove(*self.table.selection())
        self.selection = path if self.mode.get() == QUERY else None
        self.syncing = True
        self.path.set(path or "")
        item = self._entry()
        self.kind.set(TYPE_NAMES.get(item.kind, "—") if item else "Entier")
        self.value.set("")
        self.syncing = False
        self._detail()
        self._update()

    def shortcut(self, path):
        if path not in SHORTCUTS:
            return
        if self.mode.get() == QUERY:
            if not self.catalog or path not in self.catalog.entries:
                self.say("Ce chemin est absent du catalogue. Vérifier le projet MadMapper.", ERROR)
                return
            self.search.set("")
            self.start = self.filtered.index(path) // PAGE * PAGE
        self._select(path)
        if self.mode.get() == QUERY:
            self._draw()
            self.table.see(str(self.filtered.index(path)))

    def _entry(self):
        path = self.path.get()
        if self.mode.get() == QUERY:
            if self.catalog and self.selection == path:
                return self.catalog.entries.get(path)
        elif path in SHORTCUTS:
            return SHORTCUTS[path]
        elif path and self.kind.get() in TYPES:
            return catalog.Entry(path, TYPES[self.kind.get()], 2)
        return None

    def _detail(self):
        entry = self._entry()
        manual = self.mode.get() == MANUAL
        fixed = manual and self.path.get() in SHORTCUTS
        if fixed:
            self.syncing = True
            self.kind.set(TYPE_NAMES[entry.kind])
            self.syncing = False
        self.type_box.state(["!disabled" if manual and not fixed else "disabled"])
        self.path_box.state(["!readonly" if manual else "readonly"])
        kind = entry.kind if entry else ""
        details = []
        if not manual and kind in arguments_ui.KINDS and entry.writable:
            details.append("Point décimal, virgule entre les valeurs.")
            self.args_button.pack(side="left", padx=4)
        else:
            self.args_button.pack_forget()
        if self.selection and self.changes.get(self.selection):
            details.append(self.changes[self.selection])
        if not entry:
            if not details:
                details.append("Saisir un chemin OSC littéral." if manual else "Sélectionner un chemin du catalogue.")
        else:
            if entry.current is not None:
                sample = "Vrai" if entry.current is True else "Faux" if entry.current is False else repr(entry.current)
                details.append("À la lecture  " + (sample if len(sample) <= 50 else sample[:49] + "…"))
            if entry.minimum is not None or entry.maximum is not None:
                low = entry.minimum if entry.minimum is not None else "−∞"
                high = entry.maximum if entry.maximum is not None else "+∞"
                details.append(f"De {low} à {high} {entry.unit or ''}".strip())
            if entry.values is not None:
                details.append(f"{len(entry.values)} choix")
            if kind == "I":
                details.append("Impulsion sans valeur.")
            if entry.description:
                details.append(entry.description[:130])
            elif manual:
                details.append("Contrat déclaré manuellement.")
        self.detail.configure(text="  ·  ".join(details))
        choices = entry.values if entry and entry.values is not None else ()
        if kind in ("T", "F"):
            choices = tuple("Vrai" if v else "Faux" for v in choices or (True, False))
        self.value_box.configure(values=tuple(map(str, choices)),
                                 state="disabled" if kind == "I" else "readonly" if choices else "normal")
        try:
            if not entry:
                raise ValueError("Aucune méthode sélectionnée.")
            command(0, entry, self.value.get())
            value = catalog.validate_text(entry, self.value.get())
            if kind in ("T", "F"):
                kind = "T" if value else "F"
            payload = {"I": "impulsion", "s": repr(value)}.get(kind, str(value))
            self.preview.configure(text=f"OSC   {kind}   ·   {payload[:96]}", fg=LIVE)
        except ValueError as exc:
            self.preview.configure(text=str(exc), fg=GOLD)

    def _candidate(self):
        mode = self.mode.get()
        if mode == QUERY:
            if not self.catalog:
                raise ValueError("Lire le catalogue et vérifier l’identité du serveur.")
            if time.monotonic() - self.read_at >= LIFETIME:
                raise ValueError("Identité expirée. Relire le catalogue.")
            host = self.catalog.host
            if not host.verified or host.transport != "UDP":
                raise ValueError(host.reason or "Transport UDP requis.")
            ip, port = endpoint(host.osc_ip, str(host.osc_port), udp=True)
            if (ip, str(port)) != (self.udp_ip.get(), self.udp_port.get()):
                raise ValueError("La cible ne correspond plus à l’identité OSCQuery.")
            return Target(mode, ip, port, host)
        if mode == MANUAL:
            return Target(mode, *endpoint(self.udp_ip.get(), self.udp_port.get(), udp=True))
        raise ValueError("Mode de destination inconnu.")

    def _remaining(self):
        stamp = self.granted_at if self.mode.get() == MANUAL else self.read_at
        return max(0, LIFETIME - int(time.monotonic() - stamp)) if stamp is not None else 0

    def _authorized(self):
        return (self.mode.get() != QUERY or not self.blocked) and self._read_authorized()

    def _read_authorized(self):
        return bool(self.current_session() and self._online() and self.bound and self.state and self._remaining()
                    and self.authorized_generation == self.state.generation >= self.gateway_floor
                    and self.state.state in ("READY", "ARMED")
                    and (self.bound.ip, self.bound.port) == (self.state.ip, self.state.port)
                    and self.bound == self._candidate())

    def _cue_contract(self):
        if self.mode.get() == QUERY:
            compatible(self.catalog.entries.get(CUE) if self.catalog else None)

    def _reading(self):
        review = self.cues.review if self.cues else None
        return self.job or (review and review.job)

    def _update(self):
        manual = self.mode.get() == MANUAL
        for field in (self.ip_box, self.port_box):
            field.state(["!readonly" if manual else "readonly"])
        online = self._online()
        status = self.state
        idle = online and not self.pending and not self.expected
        ready = bool(idle and status and not self._reading())
        armed = bool(status and status.state == "ARMED")
        linked = bool(status and status.linked)
        self.query_button.state(["!disabled" if not manual and not self.job and not self.pending
                                 and not self.expected else "disabled"])
        cut = (ready and armed and not manual and not self.tag and status.mapped is not None
               and status.generation < MAX64)
        self.cut_button.state(["!disabled" if cut else "disabled"])
        self.status_button.state(["!disabled" if idle else "disabled"])
        self.metrics_button.state(["!disabled" if idle and status and status.generation >= self.gateway_floor
                                   else "disabled"])
        if self.metrics:
            self.metrics.update()
        self.off_button.state(["!disabled" if online and not (
            self.pending and self.pending.action == "OFF" and not self.pending.reload_http) else "disabled"])
        self._captions()
        can_target = can_arm = can_send = can_link = False
        try:
            candidate = self._candidate()
            if self.blocked and not manual:
                raise ValueError("Écriture bloquée après le retour OSCQuery. Relire le catalogue.")
            can_target = ready and not armed
            if self._authorized():
                can_arm = ready and status.state == "READY"
                remaining = self._remaining()
                text = f"Cible confirmée  ·  accord local valable encore {remaining} s."
                color = LIVE
                if ready and armed:
                    try:
                        self._cue_contract()
                        can_link = True
                    except ValueError:
                        text += " Chemin Cue indisponible pour les GO liés."
                    try:
                        command(status.generation, self._entry(), self.value.get())
                        can_send = True
                    except ValueError:
                        pass
            elif armed:
                text, color = "Sortie déjà armée. Utiliser Arrêt total avant de définir une cible.", GOLD
            else:
                label = "Saisie sans catalogue" if manual else "Destination déclarée"
                text = f"{label}  ·  {candidate.ip}:{candidate.port}. Cible à confirmer."
                color = GOLD
        except ValueError as exc:
            text, color = str(exc), GOLD
        self.binding.configure(text=text, fg=color)
        if status:
            destination = f"  ·  {status.ip}:{status.port}" if status.ip else ""
            self.status.configure(text=f"{STATES[status.state]}{destination}",
                                  fg=ERROR if status.state == "FAULT" else GOLD if armed else LIVE)
            self.counts.configure(text=f"{status.sent} envoyés   {status.errors} erreurs   {status.dropped} rejetés")
            line = "GO LIÉS ACTIFS" if linked else "GO non liés"
            if status.mapped:
                line += f"  ·  Cues avec paramètres actifs  {status.mapped}"
            warning = (f"{line}  ·  La fermeture et le délai de 5 min ne coupent aucune sortie."
                       " Arrêt total désarme et oublie la cible.")
            if armed and not manual and (self.blocked or not self.bound or not self._remaining()):
                warning = (f"{line}  ·  Accord local absent. Les départs autorisés continuent. "
                           "Utiliser Couper puis relire ou Arrêt total.")
            self.notice.configure(text=warning, fg=ERROR if linked or status.mapped else GOLD if armed else DIM)
        else:
            self.status.configure(text="État inconnu", fg=GOLD if self.tag else ERROR)
            self.counts.configure(text="")
            self.notice.configure(text="État des GO liés inconnu. Vérifier l’état ou utiliser Arrêt total.", fg=GOLD)
        for button, enable in ((self.target_button, can_target), (self.arm_button, can_arm),
                               (self.link_button, idle if linked else can_link), (self.send_button, can_send)):
            button.state(["!disabled" if enable else "disabled"])

    def _tick(self):
        self.watch = None
        if self.closed:
            return
        self._check_session()
        if not self._online():
            if self.state or self.pending or self.tag:
                self._failed("Liaison avec le moteur interrompue. Vérifier la coupure avant de reprendre.")
        elif self.bound and not self._remaining():
            self._revoke()
            self.say("Autorisation expirée. Tout envoi local est bloqué. Les GO déjà liés restent actifs.", ERROR)
        elif (self.state and self.state.state == "ARMED" and not self.confirm and not self.tag
              and not self.pending and time.monotonic() - self.last_status >= 2):
            self._read_status()
        self._catalog_info()
        self._update()
        self.watch = self.win.after(500, self._tick)

    def _ready(self, *, stop_links=False, preview=False):
        if not self._check_session() or not self._online() or not self.state or self.pending or self.expected:
            raise ValueError("Vérifier l’état de la passerelle avant de continuer.")
        if not stop_links and (self.job or (not preview and self._reading())):
            raise ValueError("Attendre la fin de la lecture OSCQuery.")
        return self.state

    def target(self):
        try:
            state = self._ready()
            if state.state == "ARMED":
                raise ValueError("Couper la sortie avec Arrêt total avant de redéfinir la cible.")
            if self.mode.get() == QUERY and self.blocked:
                raise ValueError("Relire le catalogue avant de définir la destination.")
            target = self._candidate()
            cmd = Pending("TARGET", state.generation, target)
            source = "Saisie manuelle sans contrôle OSCQuery." if not target.host else "Identité déclarée par OSCQuery."
            if self._confirm(cmd, f"{source} Définir la sortie UDP vers {target.ip}:{target.port} ?"):
                self._send(cmd, f"BRIDGE TARGET {state.generation} {target.ip} {target.port}")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def arm(self):
        try:
            # A first click only previews. A second must wait for any
            # pending feedback result (including one already queued by Tk).
            state = self._ready(preview=self.confirm is None)
            if not self._authorized() or state.state != "READY":
                raise ValueError("Confirmer une destination valide avant d’armer.")
            cmd = Pending("ARM", state.generation, self.bound)
            if self._confirm(cmd, f"Armer les envois OSC réels vers {state.ip}:{state.port} ?"):
                self._send(cmd, f"BRIDGE ARM {state.generation}")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def link(self):
        try:
            # Seule une coupure peut devancer un retour OSCQuery. Une réponse
            # encore en attente dans Tk peut retirer le contrat des GO.
            state = self._ready(stop_links=bool(self.state and self.state.linked))
            if state.state != "ARMED":
                raise ValueError("La passerelle doit être armée.")
            if state.linked:
                cmd = Pending("LINK", state.generation, self.bound)
                direction = "OFF"
            else:
                if not self._authorized():
                    raise ValueError("Une destination confirmée et valide est nécessaire.")
                self._cue_contract()
                cmd = Pending("LINK", state.generation, self.bound, True)
                direction = "ON"
                if not self._confirm(cmd, f"Les GO liés enverront des cues à {state.ip}:{state.port}"
                                     " même après fermeture ou expiration."):
                    return
            self._send(cmd, f"BRIDGE LINK {state.generation} {direction}")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def send(self):
        try:
            state = self._ready()
            if not self._authorized() or state.state != "ARMED":
                raise ValueError("Envoi bloqué. Vérifier l’identité et l’armement de la destination.")
            entry, text = self._entry(), self.value.get()
            line = command(state.generation, entry, text)
            self._send(Pending("SEND", state.generation, self.bound, state.linked, _wire_size(entry, text)), line)
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def begin_rename(self, panel, ticket):
        """Bloquer les opérations concurrentes du volet sauf l’arrêt prioritaire."""
        state = self._ready()
        if (panel is not self.cues or self.tag or self.confirm or state.state != "READY"
                or state.linked or state.mapped != 0 or self.mode.get() != QUERY or not self._authorized()):
            raise ValueError("Cible OSCQuery confirmée et désarmée requise.")
        self.pending = Pending("MAPCHANGE", state.generation, self.bound, ticket=ticket)
        self._update()

    def renaming(self, ticket):
        return bool(self.pending and self.pending.action == "MAPCHANGE" and self.pending.ticket == ticket)

    def end_rename(self, ticket, success):
        if not self.renaming(ticket):
            return
        self.pending = None
        if not self.closed:
            if not success:
                self._revoke()
                self.say("Correction non vérifiée. Contrôler la cible et le spectacle.", ERROR)
            self._update()

    def begin_edit(self, panel, ticket):
        """Sérialiser une édition qui peut retirer une admission existante."""
        if panel is not self.cues or self.pending or self.expected or self._reading() or not self._online():
            raise ValueError("Une opération est déjà en cours ou la fenêtre a changé.")
        state = self.state
        if state and state.mapped:
            self.cancel()
            self.tag = None
            target = self.bound if self.mode.get() == QUERY and self._authorized() else None
            self.pending = Pending("MAPEDIT", state.generation, target, state.linked, ticket=ticket)
            self.flight_serial = self.serial
            self._timeout()
            self._update()

    def finish_edit(self, panel, ticket, applied):
        if (panel is not self.cues or not self.pending or self.pending.action != "MAPEDIT"
                or self.pending.ticket != ticket):
            return
        if not applied:
            self._failed("Édition non vérifiée. Relire l’état et contrôler les admissions.")
            return
        if not self._timely():
            raise ValueError("Édition hors délai. Vérifier la cue et les admissions.")
        self.expected = self.pending
        self.pending = None
        self.feedback = "Édition reçue. Les paramètres modifiés nécessitent une nouvelle activation."
        self._read_status()

    def submit_map(self, panel, ticket, verb, line):
        if (panel is not self.cues or not panel or panel.closed or panel.sending != (verb, ticket)
                or verb not in ("MAP", "UNMAP")):
            raise ValueError("Demande abandonnée par la fenêtre d’origine.")
        state = self._ready(stop_links=verb == "UNMAP")
        prefix = f"BRIDGE {verb} {state.generation}"
        if (state.state != "ARMED" or state.mapped is None or len(line) > 3061
                or not line.isascii() or not line.isprintable()
                or not (line.startswith(prefix + " ") or (verb == "UNMAP" and line == prefix))):
            raise ValueError("Destinataire ou génération de passerelle incohérents.")
        if verb == "MAP" and (self.mode.get() != QUERY or not self._authorized()):
            raise ValueError("Autorisation OSCQuery locale périmée.")
        self._send(Pending(verb, state.generation, self.bound, state.linked,
                           ticket=ticket, all_maps=line == prefix), line)

    def _finish_map(self, pending, success, reason):
        if pending and pending.action in ("MAP", "UNMAP") and pending.ticket and self.cues:
            self.cues.completed(pending.ticket, success, reason)

    def off(self):
        self._check_session()
        if not self._online():
            self.say("Moteur indisponible. Coupure non vérifiée.", ERROR)
            return
        if self.pending and self.pending.action == "OFF" and not self.pending.reload_http:
            return
        interrupted = self.pending or self.expected
        self._revoke()
        self._send(Pending("OFF", None), "BRIDGE OFF")
        self._finish_map(interrupted, False, "Arrêt total prioritaire. Vérifier la coupure.")

    def _send(self, pending, line):
        if pending.action != "SEND":
            self._stop_review("Changement de passerelle demandé. Vérifier la destination.")
        self.cancel()
        self.tag = self.expected = self.feedback = None
        self.pending = pending
        self.flight_serial = self.serial
        self.flight_at = time.monotonic()
        self.flight_generation = self.gateway_floor
        self._timeout()
        self.say("Commande en attente de confirmation du moteur…", GOLD)
        self._update()
        self.desk.dispatch(line)

    def _failed(self, message):
        interrupted = self.pending or self.expected
        self._stop("timer")
        self._revoke()
        self.state = self.tag = self.pending = self.expected = self.feedback = None
        self._update()
        self.say(message, ERROR)
        self._finish_map(interrupted, False, message)
        if self.cues:
            self.cues.sync_status()

    def _timeout(self):
        self._stop("timer")
        self.wait_at = time.monotonic()
        self.timer = self.win.after(3000, lambda: self._failed(
            "Aucune réponse. Vérifier l’état. Aucune commande ne sera répétée."))

    def _timely(self):
        # Le tube peut être traité avant le rappel Tk déjà arrivé à échéance.
        if self.timer and self._online() and self.wait_at <= time.monotonic() < self.wait_at + 3:
            return True
        self._failed("Réponse tardive ou liaison perdue. Vérifier l’état avant de reprendre.")
        return False

    def refresh(self):
        self._check_session()
        if not self.pending and not self.expected:
            self.cancel()
            self._read_status()

    def _read_status(self):
        if not self._online():
            self._failed("Moteur indisponible. Vérifier la liaison avec le pupitre.")
            return
        self.tag = next(REQUESTS)
        self._timeout()
        self._update()
        self.desk.dispatch(f"BRIDGE STATUS {self.tag}")

    @property
    def last_revision(self):
        return self.session.revision if self.session else 0

    @last_revision.setter
    def last_revision(self, revision):
        if self.session and self.current_session() and revision > self.session.revision:
            self.session.revision = revision
            rehearsal = getattr(self.desk, "mapper_rehearsal", None)
            if rehearsal:
                rehearsal.observe_revision(revision)

    def observe_revision(self, revision):
        """Lecture contrôlée par le bandeau ou la répétition, sans nouvel envoi."""
        if self.closed or self.desk.closing:
            return
        self._check_session()
        if revision <= self.last_revision:
            return
        self.last_revision = revision
        if self.cues:
            writing = self.cues.sending
            if writing and writing[0] in ("MAPSET", "MAPDROP") and revision == writing[2]+1:
                # Le volet a fermé son retour au départ de l’édition. Laisser
                # son accusé et sa relecture contrôler cette révision possible.
                return
            self.cues.observe_revision()

    def observe_gateway(self, observed):
        """Lecture privée de la répétition. Elle peut invalider, jamais confirmer."""
        if not self.current_session() or not self._online():
            return
        state = self.state
        if observed.generation < max(self.gateway_floor, state.generation if state else 0):
            raise ValueError("Génération de passerelle périmée.")
        self.gateway_floor = observed.generation
        if not state or self.pending or self.expected:
            # L’effet d’une commande en vol exige son accusé et notre propre STATUS.
            return
        if (observed[:4], observed.linked, observed.mapped) != (state[:4], state.linked, state.mapped):
            self._failed("Passerelle modifiée pendant la répétition. Relire l’état et vérifier la cible.")

    def note_revision(self, msg):
        revision = notified_revision(msg)
        if revision is not None:
            self.last_revision = revision
        return revision

    def applied_unknown(self):
        """L’échec d’autosauvegarde peut masquer un chargement déjà appliqué."""
        if self._check_session() and not self.desk.closing:
            self.query_id += 1
            self._failed("Sauvegarde suspendue. Vérifier l’état de la passerelle avant de reprendre.")

    def receive(self, msg):
        if not self._check_session():
            return False
        if not msg.startswith(("OK BRIDGE ", "ERR BRIDGE ")):
            if self.cues:
                handled = self.cues.receive(msg)
            else:
                self.note_revision(msg)
                handled = False
            # Un chargement coupe le pont. READY n’est pas interrogé
            # périodiquement et OFF peut conserver sa génération. Oublier
            # aussi les doubles appuis et la réponse HTTP encore en file.
            if COLD_LOAD.match(msg):
                self.query_id += 1
                self._failed("Spectacle rechargé. Vérifier et confirmer à nouveau la destination.")
                self._read_status()
            elif msg.startswith("ERR commande appliquée revision="):
                self.applied_unknown()
            return handled
        parts = msg.split()
        if len(parts) < 3:
            return False
        action = parts[2]
        if action == "METRICS":
            return self.metrics.receive(msg) if self.metrics else False
        if action == "MAPCHANGE":  # Jamais un accusé BRIDGE.
            return False
        if action == "MAPPED":
            return self.cues.receive(msg) if self.cues else False
        if action == "STATUS":
            if self.tag is None or len(parts) < 4 or parts[3] != f"#{self.tag}":
                return False
            if not self._timely():
                return True
            if parts[0] == "ERR":
                self._failed(" ".join(parts[4:]) or "État refusé.")
            else:
                try:
                    self._accept(status(parts[4:]))
                except ValueError as exc:
                    self._failed(str(exc))
            return True
        floor = self.gateway_floor
        if self.pending and action == self.pending.action:
            # Même OFF sans condition avance la génération (sauf saturation).
            # Une répétition peut avoir observé le résultat avant son accusé.
            floor = max(floor, min(MAX64, self.flight_generation+1))
        if previous_change(msg, floor):
            return False
        if not self.pending or action != self.pending.action:
            if (parts[0] == "OK" and action in ("ARM", "LINK", "TARGET", "OFF", "MAP", "UNMAP")
                    and not (self.pending and self.pending.action == "OFF")):
                self._failed("La passerelle a changé hors de cette fenêtre. Vérifier la destination.")
                self._read_status()
            return False
        if not self._timely():
            return True
        if parts[0] == "ERR":
            self._failed(" ".join(parts[3:]) or "Commande refusée.")
            self._read_status()
            return True
        try:
            self._ack(parts[3:])
        except ValueError as exc:
            self._failed(str(exc))
        return True

    def _ack(self, fields):
        pending = self.pending
        send = pending.action == "SEND"
        if len(fields) != (2 if send else 1):
            raise ValueError("Accusé de commande incomplet. Vérifier l’état.")
        generation = number(_field_value(fields[0], "generation"), "Génération", 0, MAX64)
        if fields[0] != f"generation={generation}":
            raise ValueError("Génération de commande illisible.")
        if pending.generation is not None and generation != pending.generation + (0 if send else 1):
            raise ValueError("La génération a changé. Vérifier la destination.")
        if send:
            size = number(_field_value(fields[1], "bytes"), "Octets", 1)
            if size != pending.size:
                raise ValueError("Taille UDP inattendue. Vérifier l’état sans répéter l’envoi.")
            self.feedback = f"{size} octets envoyés en UDP. Réception non confirmée."
        else:
            self.feedback = {
                "TARGET": "Cible définie. Armer pour permettre les envois.",
                "ARM": "Sortie armée. Chaque clic sur Envoyer déclenche un seul envoi.",
                "LINK": "GO liés actifs." if pending.link else "Envoi des GO liés coupé.",
                "OFF": "Sortie coupée. Destination oubliée.",
                "MAP": "Paramètres autorisés. Ils seront émis au départ de la cue.",
                "UNMAP": "Révocation des paramètres confirmée par le moteur.",
            }[pending.action]
        # Un arrêt prioritaire peut interrompre la relecture de cet accusé.
        # Conserver le numéro déjà vu sans valider l’état avant notre STATUS.
        self.gateway_floor = max(self.gateway_floor, generation)
        self.expected = pending._replace(generation=generation)
        self.pending = None
        self._read_status()

    def _accept(self, new):
        if new.generation < self.gateway_floor:
            raise ValueError("État de passerelle périmé. Relire la sortie.")
        self.gateway_floor = new.generation
        self._stop("timer")
        old, expected = self.state, self.expected
        self.tag = self.expected = None
        self.state = new
        self.last_status = time.monotonic()
        accepted = False
        if expected:
            target = expected.target
            desired = {"OFF": "OFF", "TARGET": "READY"}.get(expected.action, "ARMED")
            matches = (new.generation == expected.generation and new.state == desired
                       and new.linked == expected.link
                       and (not target or (target.ip, target.port) == (new.ip, new.port)))
            if expected.reload_http:
                matches = matches and new.mapped == 0
            elif expected.action == "MAPEDIT":
                # Une édition locale confirmée peut uniquement conserver le nombre
                # d’admissions ou retirer celle de la cue éditée. Jamais en ajouter.
                current = (old and old.state == new.state == "ARMED" and old.mapped and
                           old.generation == expected.generation and old.linked == new.linked and
                           (old.ip, old.port) == (new.ip, new.port))
                retired = (current and target and self.bound == target and self.flight_serial == self.serial
                           and self.authorized_generation == expected.generation and self._remaining()
                           and target == self._candidate() and new.generation == expected.generation+1
                           and new.mapped == old.mapped-1)
                matches = current and ((matches and old.mapped == new.mapped) or retired)
            elif expected.ticket:
                before = old.mapped if old else None
                if before is None or new.mapped is None:
                    matches = False
                elif expected.action == "MAP":
                    matches = matches and new.mapped > 0 and new.mapped in (before, before+1)
                elif expected.all_maps:
                    matches = matches and new.mapped == 0
                else:
                    matches = matches and new.mapped in (before, before-1)
            if not matches:
                self._revoke()
                self.say("L’état reçu diffère de l’accusé. Vérifier la destination et les liens.", ERROR)
            elif target and self.flight_serial != self.serial:
                self._revoke()
                self.say("Commande reçue par le moteur. Destination locale modifiée. Vérifier la sortie.", GOLD)
            else:
                accepted = True
                self.say(self.feedback, LIVE)
                if target:
                    if expected.action == "TARGET":
                        self.bound = target
                        self.granted_at = self.flight_at
                    if self.bound == target:
                        self.authorized_generation = new.generation
            self.feedback = None
        elif old and (old[:4], old.linked, old.mapped) != (new[:4], new.linked, new.mapped):
            self._revoke()
            self.say("Changement de passerelle. Vérifier la destination avant de reprendre.", GOLD)
        if new.state == "FAULT":
            self.say("Défaut de transport. Vérifier la destination et utiliser Arrêt total.", ERROR)
        self._update()
        self._finish_map(expected, accepted, self.hint["text"])
        if expected and expected.reload_http and accepted:
            if (self.flight_serial == self.serial and self.mode.get() == QUERY
                    and self.current_session() and self._online()
                    and (self.http_ip.get(), self.http_port.get()) ==
                    (expected.reload_http[0], str(expected.reload_http[1]))):
                self.query()
            else:
                self.say("Sortie coupée. Adresse modifiée, lecture annulée.", GOLD)
        if self.cues:
            self.cues.sync_status()
