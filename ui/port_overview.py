"""Relevé ponctuel des liaisons du moteur. Aucune action d’armement ou de découverte."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import font as tkfont, ttk

if __package__:
    from . import (line_time, mapper_link, mapper_midi, midi_ports, mtc_send, net_dmx,
                   net_sacn_send, osc_ports, tempo)
    from .gridview import BG, DIM, ERROR, FIELD, GOLD, INK, LIVE, PANEL
else:
    import line_time, mapper_link, mapper_midi, midi_ports, mtc_send, net_dmx, net_sacn_send, osc_ports, tempo
    from gridview import BG, DIM, ERROR, FIELD, GOLD, INK, LIVE, PANEL


# Même espace de numéros pour toutes les fenêtres, même après rattachement.
TAGS = count(7_300_000_000_000_000_000)
TITLES = {
    "NET": "Art-Net et sACN", "USB": "DMX sur USB", "BRIDGE": "MadMapper · OSC",
    "SOCKET": "OSC et ArtTimeCode", "MIDI": "Ports MIDI", "MCLIVE": "Cues MIDI",
    "MCLOCK": "Tempo MIDI", "MTCOUT": "Timecode MIDI", "LTC": "Audio LTC",
    "DISCOVERY": "Annonces sACN", "SACNSEND": "Sync sACN", "OUTPUT": "Témoins locaux",
}
REQUESTS = {k: "NET " + k if k in ("DISCOVERY", "SACNSEND") else k + " STATUS" for k in TITLES}
PRIVATE = re.compile(r"^(OK|ERR) (" + "|".join(REQUESTS.values()) +
                     r"|MCLIVE) #(73[0-9]{17})(?: |$)")
COMMANDS = re.compile(r"^(" + "|".join(REQUESTS.values()) + r") 73[0-9]{17}$")
DEADLINE = 3.0
FRESH = 8.0
INTERVAL = 3.0
LIMIT = 2


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    role: str
    state: str
    target: str
    detail: str
    active: bool = False
    alert: bool = False
    unknown: bool = False


def problem(family, reason):
    return Row(family, TITLES[family], "—", "Inconnu", reason,
               "Relire depuis le moteur. L’absence de réponse ne permet pas de conclure au désarmement.",
               unknown=True)


def unpack(fields, names):
    keys = names.split()
    if len(fields) != len(keys):
        raise ValueError
    result = []
    for raw, key in zip(fields, keys):
        k, sep, value = raw.partition("=")
        if not sep or k != key or not value:
            raise ValueError
        result.append(value)
    return result


def num(raw, limit=2**64 - 1):
    if len(raw) > 20 or not re.fullmatch(r"0|[1-9][0-9]*", raw) or int(raw) > limit:
        raise ValueError
    return int(raw)


def usb(fields):
    values = unpack(fields, "mode armed source universe fault sent dropped blocked received applied ignored invalid")
    mode, armed, source, universe, fault = values[:5]
    source, universe = num(source, 65535), num(universe, 32768)
    sent, dropped, blocked, received, applied, ignored, invalid = map(num, values[5:])
    active = armed == "true"
    if (mode not in ("NONE", "IN", "OUT", "LAB", "RAW", "LABRAW") or armed not in ("true", "false")
            or fault not in ("-", "DRIVER", "INTERRUPTED", "READ", "WRITE", "STALL")
            or active != bool(universe) or bool(source) != (active and mode == "IN")
            or active and (mode == "NONE" or fault != "-")
            or mode == "NONE" and (fault != "-" or any(map(num, values[5:])))):
        raise ValueError
    if mode == "LAB" and (fault != "-" or any((received, applied, ignored, invalid, blocked, dropped))):
        raise ValueError
    direct = mode in ("RAW", "LABRAW")
    if direct and (fault == "READ" or any((received, applied, ignored, invalid))):
        raise ValueError
    role = {"NONE": "—", "IN": "Entrée", "OUT": "Sortie", "LAB": "Simulation",
            "RAW": "Open DMX", "LABRAW": "Sim. directe"}[mode]
    state = ("Défaut" if fault != "-" else "Absent" if mode == "NONE" else
             "Armé" if active else "Désarmé")
    target = (f"U{universe}" + (f" · source {source}" if source else "")) if active else "—"
    detail = (f"{sent} envois · {dropped} rejets · {blocked} blocages · {received} trames reçues · "
              f"{applied} appliquées · {ignored} ignorées · {invalid} invalides")
    if direct:
        origin = "trames simulées · aucun périphérique" if mode == "LABRAW" else "trames remises au pilote"
        detail = f"{sent} {origin} · {dropped} images non émises · {blocked} attentes d’écriture"
    if fault != "-":
        detail = f"Défaut {fault} · " + detail
    if mode == "LAB":
        detail = f"{sent} trames simulées · aucun périphérique"
    return Row("USB", TITLES["USB"], role, state, target, detail,
               active, bool(fault != "-" or (blocked if direct else dropped) or invalid))


def witness(fields):
    artnet, sacn, *values = unpack(fields, "artnet sacn active sent terminated lost dropped")
    if artnet != "local":
        raise ValueError
    priority = "coupé" if sacn == "OFF" else f"priorité {num(sacn, 200)}"
    active, sent, terminated, lost, dropped = map(num, values)
    return Row("OUTPUT", TITLES["OUTPUT"], "Interne", "Art-Net local", "sACN " + priority,
               f"sACN local · {active} univers actifs · {sent} envois · {terminated} fins de flux · "
               f"{lost} pertes · {dropped} rejets. Ces témoins restent sur ce poste.",
               alert=bool(lost or dropped))


def network(family, view):
    protocol = net_dmx if family == "NET" else osc_ports
    for slot, flow in sorted(view.slots.items()):
        spec, c = flow.spec, flow.counts
        name = f"{protocol.PROTOCOLS[spec.protocol]}  {slot}"
        if family == "NET":
            role = "Sortie" if spec.direction == "OUT" else "Entrée"
            target = spec.span + " · " + (spec.groups if spec.multicast and role == "Sortie"
                                        else spec.remote_socket)
            path = spec.path
        else:
            role = "E/S" if spec.protocol == "OSC" else "Entrée"
            target = f"Source {spec.source} · {spec.remote_socket}"
            path = spec.path + (" · retour OSC possible" if flow.can_send else "")
        detail = (f"{path} · {c.received} reçus · {c.sent} envois · {c.applied} appliqués · "
                  f"{c.alerts} incidents · génération {flow.generation}")
        if flow.fault != "-":
            detail = protocol.FAULTS[flow.fault] + " · " + detail
        yield Row(f"{family}-{slot}", name, role, protocol.STATES[flow.state], target, detail,
                  flow.state == "ARMED", bool(flow.state == "FAULT" or c.alerts))


def bridge(fields):
    info = mapper_link.status(fields)
    if info.mapped is None:
        raise ValueError
    target = f"{info.ip}:{info.port}" if info.ip else "—"
    link = "liés" if info.linked else "non liés"
    return Row("BRIDGE", TITLES["BRIDGE"], "Sortie", mapper_link.STATES[info.state], target,
               f"GO {link} · {info.mapped} cues admises · {info.sent} envois · "
               f"{info.errors} erreurs · {info.dropped} rejets · génération {info.generation}",
               info.state == "ARMED", bool(info.state == "FAULT" or info.errors or info.dropped))


def ports(status):
    for link in status.links.values():
        incoming = link.direction == "IN"
        role = midi_ports.DIRECTION[link.direction]
        name = f"MIDI  {link.source}"
        target = midi_ports.MODES[link.mode] if incoming else f"Ouverture {link.generation}"
        detail = (f"{link.packets} messages · {link.dropped} pertes · {link.errors} erreurs · "
                  f"ouverture {link.generation}")
        if incoming:
            detail += f" · {link.invalid} invalides · {link.overflow} dépassements"
            if link.clock != "-":
                detail += " · " + midi_ports.CLOCKS[link.clock]
        if link.fault:
            detail = link.fault + " · " + detail
        on = link.state == "ON"
        yield Row("MIDI-" + link.iid, name, role, "Ouvert" if on else "Défaut", target,
                  detail, on, bool(not on or link.dropped or link.errors or link.invalid or
                                   link.overflow or link.clock == "LOST"))


def cues(fields, outputs):
    status = mapper_midi.parse_live(fields)
    for port, plan in status.plans.items():
        if plan.valid and (port, plan.generation) not in outputs:
            raise ValueError
        yield Row(f"MCLIVE-{port}", TITLES["MCLIVE"], "Plan", "Admis" if plan.valid else "Expiré",
                  f"MIDI {port} · {len(plan.addresses)} cues",
                  f"Ouverture {plan.generation} · {plan.queued} en file · {plan.rejected} rejets · "
                  f"spectacle nº {status.revision}", plan.valid, bool(not plan.valid or plan.rejected))


def time_output(family, msg, fields, outputs):
    mtc = family == "MTCOUT"
    if mtc:
        info = mtc_send.parse_mtc(msg)
        label = mtc_send.STATES[info.state][0]
        detail = f"{info.quarters} quarts de trame · retard max. {info.max_late_us} µs"
        speed = f"{info.rate} i/s"
    else:
        info = tempo.parse_clock(fields)
        label = tempo.STATES[info.state][0]
        detail = f"{info.ticks} impulsions MIDI"
        speed = f"{info.bpm / 1000:g} BPM"
    target = f"MIDI {info.port} · {speed}" if info.port else "—"
    if info.port:
        detail += f" · ouverture {info.lease}"
    detail += f" · {info.losses} pertes"
    if info.fault != "-":
        detail += f" · défaut {info.fault}"
    if info.state == "RUNNING" and (info.port, info.lease) not in outputs:
        raise ValueError
    pending = mtc and info.engaged is not None
    if pending:
        label = "Appel en cours"
        output, lease, _ = info.engaged
        detail = f"Envoi déjà engagé sur MIDI {output}, ouverture {lease} · " + detail
    return Row(family, TITLES[family], "Sortie", label, target, detail,
               info.state == "RUNNING" or pending,
               bool(pending or info.fault != "-" or info.losses))


def audio(fields):
    info = line_time.parse_status(fields)
    target = "—" if info.state == "CLOSED" else f"Canal {info.channel} · {info.fps} i/s"
    return Row("LTC", TITLES["LTC"], "Entrée", line_time.STATES[info.state][0], target,
               f"{info.readings} lectures · {info.dropped} rejets · {info.errors} erreurs · "
               f"{info.invalid} invalides · génération {info.generation}",
               info.state in ("ARMED", "MONITOR"),
               bool(info.state == "FAULT" or info.errors or info.dropped or info.invalid))


def announcements(fields, view):
    data = net_dmx.parse_discovery(fields, view)
    return Row("DISCOVERY", TITLES["DISCOVERY"], "Sortie", net_dmx.DISCOVERY_STATES[data.state],
               "—" if data.local == "-" else data.local, f"{data.sent} annonces · {data.dropped} rejets · {data.errors} erreurs · "
               f"{data.missed} retards · {len(data.universes)} univers dans la dernière annonce",
               data.state not in ("OFF", "FAULT"),
               bool(data.state in ("LATE", "FAULT") or data.errors or data.missed or data.dropped))


def sync(fields, view):
    retry, rows = net_sacn_send.parse(fields, view)
    if not rows:
        detail = f"Protection · {retry} ms restantes" if retry else "Aucune émission de repère sACN."
        return Row("SACNSEND", TITLES["SACNSEND"], "Sortie", "Coupée", "—", detail)
    e = rows[0]
    return Row("SACNSEND", TITLES["SACNSEND"], "Sortie", net_sacn_send.STATES[e.mode],
               f"Ligne {e.slot} · adresse {e.address}",
               f"{e.markers} repères · {e.aborted} abandons · {e.partial} lots partiels",
               e.mode != "FAULT", bool(e.mode == "FAULT" or e.aborted))


def rows(answers):
    """Les dépendances sont vérifiées dans l’ordre du tableau même si les réponses se croisent."""
    view, outputs = None, set()
    for kind in TITLES:
        msg = answers.get(kind)
        if msg is None:
            yield problem(kind, "Pas de réponse")
            continue
        if not msg.startswith("OK "):
            yield problem(kind, "Lecture refusée")
            continue
        try:
            if len(msg) > 32768 or not msg.isascii() or not msg.isprintable():
                raise ValueError
            fields = msg.split(" ")[4:]
            if kind == "NET":
                view = net_dmx.parse_status(fields)
                result = list(network(kind, view))
            elif kind == "SOCKET":
                result = list(network(kind, osc_ports.parse_status(fields)))
            elif kind == "MIDI":
                status = midi_ports.parse_status(fields)
                result = list(ports(status))
                outputs = {(o.source, o.generation) for o in status.links.values()
                           if o.direction == "OUT" and o.state == "ON"}
            elif kind == "MCLIVE":
                result = list(cues(fields, outputs))
            elif kind in ("MCLOCK", "MTCOUT"):
                result = [time_output(kind, msg, fields, outputs)]
            elif kind in ("DISCOVERY", "SACNSEND"):
                if not view:
                    raise ValueError
                result = [announcements(fields, view) if kind == "DISCOVERY" else sync(fields, view)]
            else:
                handler = {"BRIDGE": bridge, "USB": usb, "LTC": audio, "OUTPUT": witness}[kind]
                result = [handler(fields)]
            if not result:
                result.append(Row(kind, TITLES[kind], "—", "Aucune liaison", "—",
                                  "Aucune ligne configurée pour cette rubrique."))
            yield from result
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            yield problem(kind, "État incohérent · relire")


class Scan:
    def __init__(self, now):
        self.start = now
        self.todo = list(TITLES)
        self.pending = {}
        self.answers = {}

    def revisions(self):
        known = set()
        for family, parser in (("MCLIVE", mapper_midi.parse_live), ("LTC", line_time.parse_status)):
            msg = self.answers.get(family, "")
            if msg.startswith("OK ") and len(msg) <= 32768 and msg.isascii() and msg.isprintable():
                try:
                    known.add(parser(msg.split(" ")[4:]).revision)
                except (ValueError, IndexError, KeyError):
                    pass  # Le relevé en cause apparaîtra comme inconnu.
        return known

    def complete(self, now):
        return not (self.todo or self.pending) or now >= self.start + DEADLINE

    def request(self, now):
        if self.complete(now) or len(self.pending) >= LIMIT or not self.todo:
            return None
        kind, tag = self.todo.pop(0), next(TAGS)
        self.pending[tag] = kind
        return f"{REQUESTS[kind]} {tag}"

    def receive(self, msg, match, now):
        if now >= self.start + DEADLINE:
            return
        result, verb, tag = match.groups()
        kind = self.pending.pop(int(tag), None)
        if not kind:
            return
        if verb == REQUESTS[kind] or (result == "ERR" and verb == kind == "MCLIVE"):
            self.answers[kind] = msg


def route(desk, msg):
    panel = getattr(desk, "port_overview", None)
    hit = PRIVATE.match(msg)
    observers = getattr(desk, "_port_observers", ())
    if hit:
        for observer in tuple(observers):
            observer.receive(msg, hit)
        if panel is not None and panel.scan is not None:
            panel.scan.receive(msg, hit, time.monotonic())
            panel.advance()
        return True
    if (panel is not None or observers) and msg.startswith("OK "):
        # Une réponse d’un autre éditeur ne remplace jamais celle du relevé.
        parts = msg.split(" ", 3)
        if len(parts) >= 2 and (parts[1] in midi_ports.REPLACEMENTS
                or parts[1] == "USB"
                or parts[1] in TITLES and parts[2:3] not in (
                    ["STATUS"], ["LIST"], ["MAPPED"], ["BINDINGS"], ["TIMING"], ["GROUPS"],
                    ["SACNSEND"], ["DISCOVERY"], ["SACNSYNC"], ["ARTSYNC"], ["DIAG"])):
            if panel is not None:
                panel.invalidate("Configuration modifiée · relire")
            for observer in tuple(observers):
                observer.invalidate("Configuration modifiée · relire")
    return False

class Overview:
    """Lecture ponctuelle ou suivi explicitement demandé et limité à la fenêtre visible."""

    def __init__(self, desk):
        self.desk = desk
        self.scan = self.timer = self.stamp = None
        self.model = {}
        self.closed = False
        self.reason = ""
        self.process = self.revision = None
        self.next_read = None
        self.win = w = tk.Toplevel(desk.root, bg=BG, padx=14, pady=12)
        w.title("GrandFA   /   État des liaisons")
        w.geometry("924x630")
        w.minsize(594, 430)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Destroy>", self.destroyed, add="+")
        w.bind("<Escape>", lambda _: self.close())
        w.bind("<F5>", lambda _: self.read())
        w.bind("<Unmap>", self.hidden, add="+")
        w.columnconfigure(0, weight=1)
        w.rowconfigure(3, weight=1)
        header = tk.Frame(w, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        tk.Label(header, text="État des liaisons", bg=BG, fg=INK,
                 font=("Helvetica", 16, "bold")).pack(side="left")
        self.read_button = ttk.Button(header, text="Relire   F5", command=self.read)
        self.read_button.pack(side="right", ipady=4)
        if hasattr(desk, "open_render_status"):
            self.cadence_button = ttk.Button(header, text="Cadence", command=desk.open_render_status)
            self.cadence_button.pack(side="right", ipady=4)
        self.filter = tk.BooleanVar(w)
        self.filter_button = ttk.Checkbutton(header, text="Actives ou à vérifier",
                                             variable=self.filter, command=self.display)
        self.filter_button.pack(side="right", padx=10)
        self.summary = tk.Label(w, bg=PANEL, fg=INK, anchor="w", padx=10, pady=8,
                                font=("Helvetica", 12, "bold"))
        self.summary.grid(row=1, column=0, sticky="ew")
        self.notice = tk.Label(w, anchor="w", bg=BG, fg=DIM)
        self.notice.grid(row=2, column=0, pady=5, sticky="ew")

        area = tk.Frame(w, bg=FIELD)
        area.grid(row=3, column=0, sticky="nsew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        keys = ("name", "role", "state", "target")
        style = ttk.Style(w)
        self.font = tkfont.Font(root=w, font=style.lookup("Treeview", "font") or "TkDefaultFont")
        style.configure("Links.Treeview", rowheight=max(26, self.font.metrics("linespace")+8))
        self.table = table = ttk.Treeview(area, columns=keys, show="headings",
                                          selectmode="browse", style="Links.Treeview", height=10)
        for key, title, width in zip(keys, ("Liaison", "Usage", "État relevé", "Affectation"),
                                     (165, 76, 143, 184)):
            table.heading(key, text=title, anchor="w")
            table.column(key, width=width, minwidth=width, stretch=key == "target", anchor="w")
        for tag, colour in (("issue", GOLD), ("unknown", ERROR), ("on", LIVE), ("off", DIM)):
            table.tag_configure(tag, foreground=colour)
        table.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(area, orient="vertical", command=table.yview)
        horizontal = ttk.Scrollbar(area, orient="horizontal", command=table.xview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.horizontal = horizontal
        table.configure(yscrollcommand=vertical.set, xscrollcommand=self.scrollbar)
        table.bind("<<TreeviewSelect>>", self.explain)
        detail_box = tk.Frame(w, bg=PANEL)
        detail_box.grid(row=4, column=0, sticky="ew", pady=(6, 0))
        self.detail = tk.Text(detail_box, bg=PANEL, fg=INK, font="TkDefaultFont",
                              height=3, width=1, bd=0, highlightthickness=0, wrap="word",
                              padx=10, pady=3, state="disabled")
        detail_scroll = ttk.Scrollbar(detail_box, orient="vertical", command=self.detail.yview)
        detail_scroll.pack(side="right", fill="y")
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.detail.pack(side="left", fill="both", expand=True)
        foot = tk.Frame(w, bg=BG)
        foot.grid(row=5, column=0, sticky="ew", pady=(5, 0))
        self.follow = tk.BooleanVar(w)
        self.follow_button = ttk.Checkbutton(foot, text="Suivre toutes les 3 s",
                                             variable=self.follow, command=self.changed)
        self.follow_button.pack(side="right", ipady=2, padx=(5, 0))
        self.footer = tk.Label(foot, anchor="w", text="État du moteur · réception distante non vérifiée",
                               bg=BG, fg=DIM)
        self.footer.pack(side="left")
        self.read()
        self.tick()

    def scrollbar(self, first, last):
        if float(first) <= 0 and float(last) >= 1:
            self.horizontal.grid_remove()
        else:
            self.horizontal.grid()
        self.horizontal.set(first, last)

    def fit_columns(self):
        # Même sur un petit écran, l’état doit rester lisible sans élargir
        # artificiellement les trois premières colonnes.
        table = self.table
        items = table.get_children()
        if not items:
            return
        for key, minimum in zip(("name", "role", "state", "target"), (140, 65, 126, 180)):
            width = max(minimum, max(self.font.measure(table.set(i, key)) + 17 for i in items))
            if key == "target":
                width = min(width, 430)
            table.column(key, width=width, minwidth=width)

    def connected(self):
        return not (self.closed or self.desk.lost or self.desk.closing)

    def hidden(self, event):
        if event.widget is self.win and not self.closed:
            self.unfollow()

    def unfollow(self):
        self.follow.set(False)
        self.next_read = None

    def changed(self):
        if self.follow.get() and self.connected():
            if not self.scan:
                self.read(keep=True)
        else:
            self.unfollow()

    def observe_revision(self, revision):
        if self.revision is not None and revision > self.revision:
            self.invalidate("Spectacle modifié · relire")

    def read(self, keep=False):
        if self.closed or self.scan:
            return
        if not self.connected():
            self.invalidate("Moteur déconnecté")
            return
        self.reason = ""
        self.process = getattr(self.desk, "proc", None)
        self.next_read = None
        self.scan = Scan(time.monotonic())
        self.read_button.configure(state="disabled")
        if not keep:
            self.stamp = self.revision = None
            self.model.clear()
            self.display()
        self.advance()

    def advance(self):
        if not self.scan:
            return
        if not self.connected():
            self.invalidate("Moteur déconnecté")
            return
        if self.process is not getattr(self.desk, "proc", None):
            self.invalidate("Liaison remplacée · relire")
            return
        while request := self.scan.request(time.monotonic()):
            if self.desk.dispatch(request) is False:
                self.invalidate("Lecture interrompue · relire")
                return
        now = time.monotonic()
        if self.scan.complete(now):
            feed = getattr(getattr(self.desk, "readout", None), "feed", None)
            revisions = self.scan.revisions()
            if len(revisions) > 1 or revisions and min(revisions) < getattr(feed, "floor", 0):
                self.invalidate("Spectacle modifié · relire")
                return
            self.revision = next(iter(revisions), None)
            self.stamp = self.scan.start
            self.duration = round((now - self.stamp) * 1000)
            self.model = {r.key: r for r in rows(self.scan.answers)}
            self.scan = None
            self.read_button.configure(state="normal")
            if any(r.unknown for r in self.model.values()):
                self.unfollow()
            elif self.follow.get():
                self.next_read = now + INTERVAL
            self.display()
        self.age(now)

    def invalidate(self, reason):
        if self.closed:
            return
        self.unfollow()
        self.scan = self.stamp = self.revision = self.process = None
        self.model.clear()
        self.reason = reason
        state = "normal" if self.connected() else "disabled"
        self.read_button.configure(state=state)
        self.follow_button.configure(state=state)
        self.display()
        self.age(time.monotonic())

    def tick(self):
        if self.closed:
            return
        if not self.connected():
            if self.reason != "Moteur déconnecté":
                self.invalidate("Moteur déconnecté")
        elif (self.model or self.scan) and self.process is not getattr(self.desk, "proc", None):
            self.invalidate("Liaison remplacée · relire")
        elif self.scan:
            self.advance()
        elif self.reason == "Moteur déconnecté":
            self.invalidate("Liaison rétablie · relire")
        else:
            now = time.monotonic()
            self.age(now)
            if self.next_read is not None and now >= self.next_read:
                if self.win.winfo_viewable() and self.follow.get():
                    self.read(keep=True)
                else:
                    self.unfollow()
        self.timer = self.win.after(200, self.tick)

    def age(self, now):
        if self.scan:
            if self.stamp is not None and now >= self.stamp + FRESH:
                self.stamp = self.revision = None
                self.model.clear()
                self.display()
            prefix = "" if self.stamp is None else f"Précédent relevé il y a {int(now-self.stamp)} s    ·    "
            self.notice.configure(text=f"{prefix}Lecture en cours    {len(self.scan.answers)} / {len(TITLES)}",
                                  fg=DIM)
        elif self.stamp is None:
            self.notice.configure(text=self.reason, fg=GOLD)
        elif now >= self.stamp + FRESH:
            self.invalidate("Relevé périmé · relire")
        else:
            prefix = "Relevé incomplet" if any(r.unknown for r in self.model.values()) else "Relevé local"
            self.notice.configure(text=f"{prefix}    ·    il y a {int(now-self.stamp)} s    ·    "
                                  f"durée {self.duration} ms", fg=DIM)

    def display(self):
        table = self.table
        selected = next(iter(table.selection()), None)
        table.delete(*table.get_children())
        active = issues = unknown = 0
        first_issue = None
        for row in self.model.values():
            active += row.active
            issues += row.alert or row.unknown
            unknown += row.unknown
            if self.filter.get() and not (row.active or row.alert or row.unknown):
                continue
            if not first_issue and (row.alert or row.unknown):
                first_issue = row.key
            tag = "unknown" if row.unknown else "issue" if row.alert else "on" if row.active else "off"
            state = ("!  " if row.alert else "") + row.state
            table.insert("", "end", iid=row.key, tags=(tag,),
                         values=(row.name, row.role, state, row.target))
        if self.model:
            tally = "—" if unknown and not active else f"≥ {active}" if unknown else str(active)
            desc = f"Actives   {tally}      ·      À vérifier   {issues}      ·      Inconnues   {unknown}"
            self.summary.configure(text=desc, fg=GOLD if issues else INK)
        else:
            self.summary.configure(text="État à confirmer" if self.scan else "État inconnu", fg=DIM)
        if table.get_children():
            self.fit_columns()
            key = selected if selected and table.exists(selected) else first_issue or table.get_children()[0]
            table.selection_set(key)
            table.focus(key)
            if table.winfo_ismapped() or table.index(key) >= 5:
                table.see(key)
            else:
                table.yview_moveto(0)
        self.explain()

    def explain(self, _event=None):
        row = self.model.get(next(iter(self.table.selection()), None))
        if row:
            target = "" if row.target in ("—", "-") else "   ·   " + row.target
            message = f"{row.name}{target}   /   {row.detail}"
        elif self.model:
            message = "Aucune ligne ne correspond au filtre."
        else:
            message = "Un relevé manquant ne confirme aucun arrêt."
        if message != self.detail.get("1.0", "end-1c"):
            self.detail.configure(state="normal")
            self.detail.delete("1.0", "end")
            self.detail.insert("1.0", message)
            self.detail.yview_moveto(0)
            self.detail.configure(state="disabled")

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)

    def close(self, destroy=True):
        if not self.closed:
            self.unfollow()
            self.closed = True
            self.scan = self.stamp = None
            if self.timer is not None:
                self.win.after_cancel(self.timer)
            if self.desk.port_overview is self:
                self.desk.port_overview = None
            if destroy:
                self.win.destroy()
