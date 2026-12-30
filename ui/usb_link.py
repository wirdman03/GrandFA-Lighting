"""Local USB panel. Discovery, attachment and arming are separate user gestures."""

from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk

if __package__:
    from . import port_overview, usb_detection, usb_fixture
    from .surface_paint import (
        Paint,
        BLACK,
        EMPTY,
        DARK,
        KEY,
        BAR,
        SELECT,
        LINE,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        GREEN,
        RED,
        BLUE,
        CYAN,
        ORANGE,
    )
else:
    import port_overview
    import usb_detection
    import usb_fixture
    from surface_paint import (
        Paint,
        BLACK,
        EMPTY,
        DARK,
        KEY,
        BAR,
        SELECT,
        LINE,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        GREEN,
        RED,
        BLUE,
        CYAN,
        ORANGE,
    )

TAGS = count(7_800_000_000_000_000_000)
MAX = 2**64 - 1
DIRECTIONS = {"IN": "Entrée", "OUT": "Sortie", "RAW": "Sortie directe"}
REQUESTS = {
    "SCAN": "Recherche des ports",
    "USBDIM": "Ajout du gradateur",
    "LAB": "Simulation demandée",
    "OPEN": "Ouverture demandée",
    "ARM": "Armement demandé",
    "OFF": "Coupure demandée",
    "DARK": "Noir USB puis coupure",
    "CLOSE": "Fermeture demandée",
}
SIMULATIONS = ("LAB", "LABRAW")
DIRECT = ("RAW", "LABRAW")
MONITOR_KEYS = {
    "r": "mark", "R": "mark", "Delete": "erase", "BackSpace": "erase",
    "Left": "prev_change", "Right": "next_change",
}
HEADER = re.compile(r"^(OK|ERR) USBLINK #([1-9][0-9]{0,19}) (.*)$")
READ = re.compile(r"USBLINK ([1-9][0-9]{0,19}) (?:STATUS|(?:SAMPLE|LAST) (0|[1-9][0-9]{0,19})(?: AGE)?)")
NAME = re.compile(
    r"(?:COM[1-9][0-9]{0,3}|/dev/(?:cu\.usb(?:serial|modem)[A-Za-z0-9._-]*|tty(?:USB|ACM)[0-9]{1,5}))"
)


def valid_read(line):
    m = READ.fullmatch(line)
    return bool(m and int(m[1]) <= MAX and (m[2] is None or int(m[2]) <= MAX))


def port_name(token):
    if not re.fullmatch(r"(?:[0-9A-F]{2}){1,101}", token):
        raise ValueError
    name = bytes.fromhex(token).decode("ascii")
    if not NAME.fullmatch(name) or ".." in name or name.startswith("COM") and int(name[3:]) > 4096:
        raise ValueError
    return name


def value(token, limit=MAX):
    if not re.fullmatch(r"0|[1-9][0-9]{0,19}", token) or int(token) > limit:
        raise ValueError
    return int(token)


@dataclass(frozen=True)
class Snapshot:
    generation: int
    revision: int
    device: str
    ports: tuple
    mode: str
    armed: bool
    source: int
    universe: int
    fault: str
    sent: int
    received: int
    dropped: int
    blocked: int
    applied: int
    ignored: int
    invalid: int

    def context(self):
        return (
            self.generation,
            self.revision,
            self.device,
            self.ports,
            self.mode,
            self.armed,
            self.source,
            self.universe,
            self.fault,
        )

    @property
    def managed(self):
        return self.device != "-"

    @property
    def simulated(self):
        return self.device in SIMULATIONS

    @property
    def frame_request(self):
        if not self.armed or self.fault != "-":
            return ""
        if self.simulated:
            return "SAMPLE"
        if self.managed and self.mode == "OUT":
            return "LAST"
        return ""

    @property
    def direction(self):
        return "RAW" if self.mode in DIRECT else "IN" if self.mode == "IN" else "OUT"



def parse(body, sample=None, *, exact_revision=False, timed=False):
    words = body.split(" ")
    if len(words) < 7 or len(body) > 15500:
        raise ValueError
    g, r, name, ports = port_overview.unpack(words[:4], "generation revision device ports")
    g, r = value(g), value(r)
    device = port_name(name) if name not in ("-", *SIMULATIONS) else name
    found = () if ports == "-" else tuple(port_name(p) for p in ports.split(","))
    if (found and device != "-") or len(found) > 64 or len(set(found)) != len(found):
        raise ValueError
    if sample is not None:
        if (
            not sample.frame_request or words[4:6] != ["USB", sample.frame_request]
            or device != sample.device
            or g != sample.generation
            or r < sample.revision
            or (exact_revision and r != sample.revision)
            or not sample.armed
        ):
            raise ValueError
        if timed:
            universe, sent, age, packet = port_overview.unpack(words[6:], "universe sent age_ms packet")
            age_ms = value(age)
        else:
            universe, sent, packet = port_overview.unpack(words[6:], "universe sent packet")
        raw = sample.mode == "LABRAW"
        expected = "00[0-9A-F]{1024}" if raw else "7E06010200[0-9A-F]{1024}E7"
        if (
            value(universe) != sample.universe
            or value(sent) < max(1, sample.sent)
            or not re.fullmatch(expected, packet)
        ):
            raise ValueError
        data = bytes.fromhex(packet)
        pair = int(sent), data[1:] if raw else data[5:-1]
        return (*pair, age_ms) if timed else pair
    if timed or words[4:6] != ["USB", "STATUS"]:
        raise ValueError
    fields = words[6:]
    port_overview.usb(fields)
    mode, armed, source, universe, fault, *counts = port_overview.unpack(
        fields, "mode armed source universe fault sent dropped blocked received applied ignored invalid"
    )
    sent, dropped, blocked, received, applied, ignored, invalid = map(value, counts)
    if (
        ((device in SIMULATIONS or mode in SIMULATIONS) and device != mode)
        or mode == "RAW" and device == "-"
        or device != "-"
        and mode == "NONE"
        or found
        and mode != "NONE"
        or mode == "LAB"
        and any((dropped, blocked, received, applied, ignored, invalid))
    ):
        raise ValueError
    return Snapshot(
        g,
        r,
        device,
        found,
        mode,
        armed == "true",
        value(source, 65535),
        value(universe, 32768),
        fault,
        sent,
        received,
        dropped,
        blocked,
        applied,
        ignored,
        invalid,
    )


def agrees(prev, order, answer):
    verb, *words = order.split()
    if verb == "STATUS":
        if not prev:
            return True
        if answer.revision < prev.revision or answer.generation < prev.generation:
            return False
        if answer.generation != prev.generation:
            return True
        # A scan can expire and an output can disarm on its own. A new
        # inventory, attachment or managed ARM requires a new generation.
        if answer.device != prev.device or answer.mode != prev.mode:
            return False
        if answer.ports and answer.ports != prev.ports:
            return False
        if prev.managed and answer.armed:
            return prev.armed and answer.source == prev.source and answer.universe == prev.universe
        return True
    if verb == "DARK":
        # Two matching packets on the same attachment before the disarm.
        return bool(prev and prev.managed and prev.armed and prev.mode in ("OUT","LAB")
                    and prev.fault == "-" and words == [str(prev.generation)]
                    and not answer.armed and not answer.ports and answer.fault == "-"
                    and prev.device == answer.device and prev.mode == answer.mode
                    and answer.generation == prev.generation + 1 and answer.revision >= prev.revision
                    and answer.sent >= prev.sent + 2)
    if verb == "OFF":
        # OFF may overtake our own pending command or an external edit.
        return (
            not answer.armed
            and not answer.ports
            and (not prev or (answer.generation > prev.generation and answer.revision >= prev.revision))
        )
    if verb == "CLOSE":
        return (
            bool(prev and prev.managed)
            and answer.generation == prev.generation + 1
            and answer.revision >= prev.revision
            and answer.mode == "NONE"
            and not answer.ports
        )
    if not prev or answer.revision != prev.revision or answer.generation != prev.generation + 1:
        return False
    if verb == "LAB":
        expected = "LABRAW" if words[1:] == ["RAW"] else "LAB"
        return answer.device == expected and not answer.armed and answer.fault == "-"
    if verb == "SCAN":
        return answer.mode == "NONE"
    if verb == "OPEN":
        return (
            not answer.armed and answer.mode == words[-1] and answer.device == prev.ports[int(words[1]) - 1]
        )
    if verb == "ARM":
        return (
            prev.managed
            and not prev.armed
            and answer.armed
            and words[2] == prev.direction
            and answer.device == prev.device
            and answer.mode == prev.mode
            and answer.universe == int(words[-1])
            and answer.source == (int(words[-2]) if words[2] == "IN" else 0)
        )
    return False


def unavailable(desk):
    proc = getattr(desk, "proc", None)
    return (
        getattr(desk, "lost", False)
        or getattr(desk, "closing", False)
        or (proc is not None and proc.poll() is not None)
    )


class UsbWatch:
    """Keep the cut available without an open USB window, even after a lost reply."""

    def __init__(self, desk, stop):
        self.desk, self.stop = desk, stop
        self.engaged = False
        self.process = self.pending = self.last = None
        self.next_read = 0.0

    def _sync_process(self):
        current = getattr(self.desk, "proc", None)
        if current is not self.process:
            self.process = current
            self.pending = self.last = None
            self.next_read = 0.0
            if self.engaged:
                self.show("?")

    def show(self, label):
        if label is None:
            self.engaged = False
            self.stop.pack_forget()
            return
        self.engaged = True
        self.stop.configure(text=f"USB {label} · Couper")
        if not self.stop.winfo_manager():
            self.stop.pack(side="left", before=self.desk.command, padx=(0, 6))

    def sent(self, words):
        # Set the indicator before writing. An unconfirmed ARM or OFF and
        # an earlier status receipt must never hide this stop control.
        pos = 1 if words[0] == "USB" else 2
        verb = words[pos] if len(words) > pos else ""
        if verb in ("ARM", "OFF", "DARK", "CLOSE"):
            self.pending = None
            self.next_read = 0.0
            self.show("?")

        # Console commands also enter here, before their replies. Do not
        # let a pending sample or confirmation survive another USB order.
        panel = getattr(self.desk, "usb_link", None)
        if panel and verb in ("ARM", "OFF", "DARK", "CLOSE", "SCAN", "LAB", "OPEN"):
            pending = panel.pending
            if not pending or words != ["USBLINK", str(pending[0]), *pending[1].split()]:
                panel.other_order()

    def tick(self, running):
        if not self.engaged:
            return
        self._sync_process()
        if not running:
            self.pending = None
            self.show("?")
            return
        now = time.monotonic()
        if self.pending is not None:
            if now < self.pending[1]:
                return
            self.pending = None
            self.show("?")
        if now >= self.next_read:
            tag = next(TAGS)
            self.next_read = now + 0.85
            self.pending = tag, now + 3
            if unavailable(self.desk) or not self.desk.poll_display(f"USBLINK {tag} STATUS"):
                self.pending = None
                self.show("?")

    def receive(self, msg):
        if not self.pending:
            return
        hit = HEADER.fullmatch(msg)
        if not hit or int(hit[2]) != self.pending[0]:
            return
        tag, expiry = self.pending
        self.pending = None
        try:
            if (
                time.monotonic() >= expiry
                or hit[1] != "OK"
                or unavailable(self.desk)
                or self.process is not getattr(self.desk, "proc", None)
            ):
                raise ValueError
            state = self.observe(tag, parse(hit[3]), from_panel=False)
        except ValueError:
            self.show("?")
            return
        panel = getattr(self.desk, "usb_link", None)
        if panel and panel.process is self.process:
            panel.watch_status(tag, state)

    def observe(self, tag, state, *, from_panel):
        # Both readers use TAGS. Never let one restore an earlier attachment
        # or conceal a cut revealed by the other, even after closing the panel.
        self._sync_process()
        if self.last:
            previous, known = self.last
            if tag < previous:
                if state.context() != known.context():
                    raise ValueError
                return known
            if not agrees(known, "STATUS", state):
                raise ValueError
        self.last = tag, state
        if self.pending and self.pending[0] < tag:
            self.pending = None
        if state.fault != "-":
            self.show("Défaut")
        elif state.armed:
            label = "Sim" if state.simulated else "Direct" if state.mode == "RAW" else state.mode
            self.show(f"{label} U{state.universe}")
        elif not from_panel:
            # Keep the cut until our own fresh STATUS confirms disarm.
            self.show(None)
        return state

    def cut(self):
        if self.desk.usb_link is not None:
            self.desk.usb_link.action("off")
        elif getattr(self.desk, "proc", None) is not None and not unavailable(self.desk):
            if self.desk.port_overview is not None:
                self.desk.port_overview.invalidate("Coupure USB demandée · relire")
            self.desk.dispatch(f"USBLINK {next(TAGS)} OFF")


class UsbLink:
    """One controller per desk. No scan or arm on open or reconnect."""

    def __init__(self, desk):
        self.desk = desk
        self.process = getattr(desk, "proc", None)
        self.placement = {}
        self.win = tk.Toplevel(desk.root, bg=BLACK)
        self.win.title("GrandFA   /   USB DMX")
        self.win.minsize(770, 510)
        w = min(1060, max(770, self.win.winfo_screenwidth() - 72))
        h = min(688, max(510, self.win.winfo_screenheight() - 105))
        self.win.geometry(f"{w}x{h}")
        self.canvas = tk.Canvas(self.win, bg=BLACK, highlightthickness=0, bd=0, takefocus=True)
        self.canvas.pack(fill="both", expand=True)
        self.paint = Paint(self.canvas)
        self.win._grandfa_paint = self.paint
        self.state = self.pending = self.approval = self.contact = self.timer = None
        self.page = self.index = 0
        self.universe = self.source = 1
        self.direction = "OUT"
        self.next_read = self.next_sample = self.updated = 0
        self.discovery = self.failure = ""
        self.probe = usb_detection.Probe()
        self.prepared = self.refused = None
        self.error = False
        self.message = "Lecture du moteur…"
        self.tab = ""
        self.reset_monitor()
        self.review_ready = False
        self.guide = False
        self.fixture = usb_fixture.FixtureCheck()
        self.pad = None
        self.closed = False
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroy)
        self.win.bind("<Configure>", self.configure)
        self.win.bind("<KeyPress>", self.key)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<FocusOut>", self.blur)
        self.win.bind("<Unmap>", self.unmap)
        self.canvas.focus_set()
        self.read()
        self.tick()

    def close(self):
        if not self.closed:
            self.win.destroy()

    def destroy(self, event):
        if event.widget is self.win:
            self.closed = True
            self.fixture.close()
            self.probe.clear(history=True)
            self.reset_monitor()
            if self.timer:
                self.win.after_cancel(self.timer)
            if getattr(self.desk, "usb_link", None) is self:
                self.desk.usb_link = None

    def configure(self, event):
        # Observe each window and canvas change, including a return to
        # the original rectangle before the pointer is released.
        box = event.x, event.y, event.width, event.height
        if self.placement.get(event.widget) != box:
            self.placement[event.widget] = box
            if self.contact and self.contact[0] != "off":
                self.contact = None
        if event.widget is self.canvas:
            self.draw()

    def unmap(self, event):
        if event.widget is self.win:
            self.fixture.close()
            self.cancel()

    def blur(self, _event):
        self.contact = None
        if self.approval:
            self.cancel("Confirmation interrompue")

    def connection_changed(self):
        current = getattr(self.desk, "proc", None)
        if self.process is current:
            return False
        self.process = current
        self.contact = None
        self.direction = "OUT"
        self.invalidate("Nouvelle liaison · relire avant de poursuivre")
        return True

    def connected(self):
        return (
            self.process is not None
            and self.process is getattr(self.desk, "proc", None)
            and not unavailable(self.desk)
        )

    def watch_status(self, tag, report):
        # A repatch can disarm without changing the USB generation. Discard
        # stale samples, but leave in-flight orders to their own receipts.
        s, pending = self.state, self.pending
        if self.closed or not s or (pending and not valid_read(f"USBLINK 1 {pending[1]}")):
            return
        if report.context() == s.context():
            return
        # Editing the show alone does not invalidate an active output.
        if (s.armed and report.armed and report.generation == s.generation
                and report.universe == s.universe and report.source == s.source):
            return
        self.invalidate("État USB modifié · relire avant de poursuivre")
        if pending and pending[0] > tag and pending[1] == "STATUS":
            self.pending = pending
        self.next_read = 0.0

    def locked(self):
        return getattr(getattr(getattr(self.desk, "surface", None), "guard", None), "active", False)

    def cancel(self, msg="", *, keep_cut=False):
        self.approval = self.pad = None
        if not (keep_cut and self.contact and self.contact[0] == "off"):
            self.contact = None
        self.tab = ""
        if msg:
            self.message, self.error = msg, False
        self.draw()

    def reset_monitor(self):
        self.frame = self.observed_frame = self.reference = None
        self.serial = self.baseline = 0
        self.from_arm = False
        self.last_advance = self.frame_age_ms = None
        self.frame_revision = self.frame_time = None
        self.cursor = 1
        if self.tab in MONITOR_KEYS.values() or self.tab.startswith("chan:"):
            self.tab = ""

    def forget(self, msg):
        self.fixture.close()
        self.probe.clear(history=True)
        self.prepared = self.refused = None
        self.discovery = self.failure = ""
        self.pending = self.state = None
        self.reset_monitor()
        self.page = self.index = 0
        self.next_read = time.monotonic() + 1
        self.message, self.error = msg, True

    def invalidate(self, msg):
        self.forget(msg)
        # A missing or malformed reply must not swallow a pending cut.
        self.cancel(keep_cut=self.connected())

    def other_order(self):
        # Invalidate now, but write a direct OFF before repainting 512 cells.
        self.forget("Autre commande USB · relire avant de poursuivre")
        self.approval = self.pad = None
        self.tab = ""
        if self.contact and self.contact[0] != "off":
            self.contact = None
        self.desk.root.after_idle(self.draw)

    def send(self, body):
        if not self.connected():
            self.invalidate("Moteur déconnecté · état USB inconnu")
            return
        if body != "OFF" and (self.pending or self.locked()):
            return
        tag = next(TAGS)
        self.pending = tag, body, time.monotonic() + 3
        line = (f"PATCHEDIT 0 {tag} {body}" if body.startswith("USBDIM ")
                else f"USBLINK {tag} {body}")
        if valid_read(line):
            ok = self.desk.poll_display(line)
        else:
            self.prepared = self.refused = None
            self.probe.clear(history=body != "SCAN")
            self.discovery = self.failure = ""
            self.approval = self.contact = self.pad = None
            if getattr(self.desk, "port_overview", None) is not None:
                self.desk.port_overview.invalidate("Liaison USB modifiée · relire")
            ok = self.desk.dispatch(line)
        if ok is False:
            self.invalidate("Transmission impossible · vérifier la liaison")

    def read(self):
        self.send("STATUS")

    def receive(self, msg):
        hit = HEADER.fullmatch(msg)
        if not hit or not self.pending or len(hit[2]) > 20 or int(hit[2]) != self.pending[0]:
            return
        if self.closed or self.connection_changed():
            return
        if not self.connected():
            return self.invalidate("Moteur déconnecté · état USB inconnu")
        _, body, expiry = self.pending
        if body.startswith("USBDIM "):
            return
        self.pending = None
        now = time.monotonic()
        verb = body.split()[0]
        if now >= expiry:
            return self.invalidate("Réponse tardive · vérifier l’état avant de reprendre")
        if hit[1] == "ERR":
            if (self.state and self.state.frame_request == verb and
                    ((verb == "SAMPLE" and hit[3] in ("aucune trame simulée disponible", "échantillon en cours, relire"))
                     or (verb == "LAST" and hit[3] == "aucune trame USB Pro disponible"))):
                # A busy LABRAW snapshot is transient. Hide the comparison
                # until a fresh read. A missing snapshot retires it entirely.
                if hit[3] == "échantillon en cours, relire" or verb == "LAST":
                    self.frame = None
                    if self.contact and self.contact[0] in MONITOR_KEYS.values():
                        self.contact = None
                else:
                    self.reset_monitor()
                self.next_read = now
                self.next_sample = now + 0.19
                self.draw()
                return
            before = self.state
            self.invalidate(hit[3][:126] + " · Relire")
            if verb == "ARM" and before:
                self.refused = before, self.universe, self.source, hit[3][:126]
            if verb in ("SCAN", "OPEN"):
                # STATUS will recover the attachment state. Do not let that
                # passive read erase the operation which brought us here.
                self.discovery = "scan_failed" if verb == "SCAN" else "open_failed"
                self.failure = hit[3][:126]
            return
        try:
            if verb in ("SAMPLE", "LAST"):
                if not self.state or self.state.frame_request != verb:
                    raise ValueError
                request = f"{verb} {self.state.generation}"
                if body == request + " AGE":
                    serial, frame, age_ms = parse(hit[3], self.state, timed=True)
                elif body == request:
                    serial, frame = parse(hit[3], self.state)
                    age_ms = None
                else:
                    raise ValueError
                # One serial identifies one complete packet on this attachment.
                # Keep the last bytes even while a busy reader hides the display.
                if serial < self.serial or (serial == self.serial and (self.observed_frame != frame or
                        age_ms is not None and self.frame_age_ms is not None and age_ms < self.frame_age_ms)):
                    raise ValueError
                if verb == "LAST" and (self.last_advance is None or serial > self.serial):
                    self.last_advance = now
                self.serial, self.frame, self.frame_age_ms = serial, frame, age_ms
                # parse() already validated the revision. The ordinary
                # monitor can outlive an edit, a comparison cannot.
                self.frame_revision = int(hit[3].split(" ", 2)[1].split("=")[1])
                self.frame_time = expiry - 3
                self.observed_frame = frame
                self.next_sample = now + 0.19
                self.draw()
                return
            s = parse(hit[3])
            if not agrees(self.state, body, s):
                raise ValueError
            s = self.desk.usb_watch.observe(int(hit[2]), s, from_panel=True)
        except (ValueError, IndexError, TypeError, KeyError):
            return self.invalidate("Réponse USB incohérente · relire avant toute action")
        prev = self.state
        self.state = s
        if self.refused and not self.arm_problem():
            self.refused = None
        self.next_read = now + 0.82
        self.updated = now
        if prev is None or prev.context() != s.context():
            if prev is None or prev.ports != s.ports or prev.generation != s.generation:
                self.index = self.page = 0
                # A keyboard target belongs to that inventory or attachment.
                # In particular, "close" can now be a different device. Keep OFF.
                if self.tab.startswith("port:") or self.tab in ("prev", "next", "open", "close", "arm", "dark", "widget"):
                    self.tab = ""
            if not prev or prev.generation != s.generation or prev.armed != s.armed or not s.armed:
                self.reset_monitor()
                if s.frame_request == "LAST":
                    self.from_arm = bool(verb == "ARM" and prev and not prev.armed and prev.device == s.device)
                    self.baseline = prev.sent if self.from_arm else s.sent
            if self.approval or self.contact or self.pad:
                self.cancel(keep_cut=True)
            if s.armed:
                self.universe = s.universe
                self.source = s.source or self.source
            if s.mode != "NONE":
                self.direction = s.direction
            self.error = False
            self.message = (
                "Simulation locale · aucun port physique ouvert"
                if s.simulated
                else (
                    "Choisis une interface ou essaie la simulation"
                    if s.mode == "NONE"
                    else "Vérifie le protocole et le modèle avant de poursuivre"
                )
            )
        if verb == "SCAN":
            self.discovery = "listed" if s.ports else "empty"
            self.message = ("Sélectionne le port de ton boîtier · liste valable 60 s" if s.ports else
                            "Aucun port série USB reconnu · clique sur Rechercher les ports après le branchement")
        elif s.mode != "NONE" or prev and prev.generation != s.generation:
            self.discovery = self.failure = ""
            self.probe.clear(history=True)
        elif prev and prev.ports and not s.ports:
            self.discovery = "expired"
            self.message = "Liste expirée · relance la recherche des ports"
            self.probe.clear(history=True)
        elif self.failure and not s.ports:
            self.message, self.error = self.failure, True
        elif s.ports:
            self.discovery, self.failure = "listed", ""
        if self.prepared:
            generation, device, u, warning = self.prepared
            if (s.generation == generation and s.device == device and s.revision == 1
                    and self.universe == u and not s.armed and s.fault == "-"):
                self.message = ("Gradateur ajouté · sauvegarde automatique suspendue · vérifie la sauvegarde"
                                if warning else f"Gradateur ajouté à {u}.001 · vérifie les niveaux avant d’armer")
                self.error = warning
            else:
                self.prepared = None
        if not self.prepared and self.failure and s.managed and not s.armed:
            self.message, self.error = self.failure, True
        if verb == "ARM" and s.mode == "LABRAW":
            self.next_sample = now + 0.16
        if verb in ("OPEN", "LAB", "OFF", "DARK", "CLOSE", "ARM"):
            self.message = {
                "OPEN": "Port ouvert · liaison désarmée",
                "LAB": "Simulation en mémoire · aucune connexion physique",
                "OFF": "Désarmé · les appareils peuvent maintenir la dernière valeur",
                "DARK": ("Simulation désarmée · deux trames d’intensité nulle vérifiées en mémoire" if s.simulated
                         else "Désarmé · deux trames d’intensité nulle remises au pilote · vérifie le noir réel"),
                "CLOSE": "Port fermé · aucune reconnexion automatique",
                "ARM": "Simulation active · aucune émission physique" if s.simulated else "Liaison armée",
            }[verb]
        if s.fault != "-":
            self.message, self.error = f"Défaut {s.fault} · ferme le port et vérifie le branchement", True
        self.draw()

    def tick(self):
        now = time.monotonic()
        if self.closed:
            return
        self.connection_changed()
        if not self.connected():
            if (self.state or self.pending or self.approval or self.pad
                    or (self.contact and self.contact[0] != "guide")):
                self.invalidate("Moteur déconnecté · état USB inconnu")
        elif self.pending and now >= self.pending[2]:
            self.invalidate("Le moteur ne confirme pas la commande · état inconnu")
        elif not (visible := self.win.winfo_viewable()) or self.locked():
            can_release = visible and self.contact and (
                self.contact[0] == "off" or (self.guide and self.contact[0] == "guide")
            )
            if self.approval or self.pad or (self.contact and not can_release):
                self.cancel("Geste interrompu", keep_cut=visible)
        elif self.approval and now >= self.approval[3]:
            self.cancel("Confirmation expirée", keep_cut=True)
        elif not self.pending and not self.contact and not self.approval and not self.pad:
            s = self.state
            if now >= self.next_read:
                self.read()
            elif s and s.frame_request and now >= self.next_sample:
                self.send(f"{s.frame_request} {s.generation} AGE")
        if self.fixture.active:
            self.fixture.tick(self, now)
        if self.probe.update() and self.connected():
            self.draw()
        self.timer = self.win.after(95, self.tick)

    def identity(self, key=""):
        s = self.state
        return (
            s.context() if s else None,
            self.index,
            self.direction,
            self.source,
            self.universe,
            self.page,
            self.guide,
            self.fixture.stamp(self),
            self.pad,
            self.approval,
            (self.serial, self.reference, self.cursor) if key in MONITOR_KEYS.values() else None,
        )

    def press(self, event):
        self.canvas.focus_set()
        key, _ = self.paint.at(event.x, event.y)
        if key == "off":
            # A fresh cut needs no reading, but it belongs to one connection.
            self.connection_changed()
            if not self.connected():
                self.invalidate("Moteur déconnecté · état USB inconnu")
                return
        self.contact = (key, self.identity(key), self.paint.names.get(key), time.monotonic()) if key else None

    def release(self, event):
        if self.connection_changed():
            return
        held, self.contact = self.contact, None
        key, _ = self.paint.at(event.x, event.y)
        if (
            held
            and key == held[0]
            and (
                key == "off"
                or (
                    held[1] == self.identity(key)
                    and self.paint.names.get(key) == held[2]
                    and time.monotonic() - held[3] < 2.5
                )
            )
        ):
            self.action(key)

    def key(self, event):
        code = event.keysym
        if code == "F3":
            if self.contact and self.contact[0] != "off":
                self.contact = None
            self.action("fixture")
        elif self.fixture.active and code == "Escape":
            self.action("fid:cancel" if self.fixture.digits is not None else "fixture")
        elif (self.fixture.active and self.fixture.digits is not None
              and (code in ("BackSpace", "Delete") or
                   (code in ("Return", "KP_Enter") and self.tab not in self.paint.names))):
            self.action("fid:back" if code in ("BackSpace", "Delete") else "fid:go")
        elif self.fixture.active and getattr(event, "char", "") in tuple("0123456789"):
            if self.fixture.digits is None:
                self.action("fid:edit")
            self.action("fid:num:" + event.char)
        elif self.fixture.active and code in ("Left", "Right"):
            self.action("fid:prev" if code == "Left" else "fid:next")
        elif code == "F1" or (code == "Escape" and self.guide):
            self.action("guide")
        elif code == "Escape":
            if self.approval or self.pad:
                self.cancel("Annulé")
            else:
                self.close()
        elif code == "F5":
            self.action("read")
        elif code in ("F9", "Pause"):
            self.cancel()
            surface = getattr(self.desk, "surface", None)
            if surface is not None and surface.active and not self.locked():
                surface.guard.toggle()
                if surface.guard.active:
                    surface.root.lift()
                    self.draw()
        elif self.pad and code in ("BackSpace", "Delete", "Return", "KP_Enter"):
            self.action({"BackSpace": "back", "Delete": "reset"}.get(code, "enter"))
        elif self.pad and event.char in tuple("0123456789"):
            self.action("num:" + event.char)
        elif not self.pad and code in MONITOR_KEYS:
            self.action(MONITOR_KEYS[code])
        elif code in ("Tab", "ISO_Left_Tab"):
            keys = list(self.paint.names)
            if keys:
                step = -1 if event.state & 1 or code == "ISO_Left_Tab" else 1
                i = keys.index(self.tab) + step if self.tab in keys else (0 if step == 1 else -1)
                self.tab = keys[i % len(keys)]
                self.draw()
        elif code in ("Return", "KP_Enter", "space") and self.tab in self.paint.names:
            target, self.tab = self.tab, ""
            self.action(target)
        return "break"

    def stage(self, body, title):
        self.approval = (body, title, self.state.context(), time.monotonic() + 12)
        self.tab = ""

    def action(self, key):
        if self.closed:
            return
        if self.connection_changed() and key not in ("off", "hide", "read", "guide"):
            return
        if key == "fixture":
            if self.fixture.active:
                self.fixture.close()
            elif (not self.guide and not self.approval and not self.pad and self.connected()
                  and not self.locked() and self.win.winfo_viewable() and "fixture" in self.paint.names
                  and (not self.pending or valid_read(f"USBLINK 1 {self.pending[1]}"))):
                self.fixture.open(self)
            else:
                return
            self.cancel(keep_cut=self.connected())
            return
        if self.fixture.active:
            if key in ("off","dark"):
                self.fixture.close()
            elif key != "hide":
                if (key.startswith("fid:") or key == "read") and self.connected() and not self.locked() and self.win.winfo_viewable():
                    self.fixture.action(self, key)
                return
        # Keep the in-flight receipt, even for a read. Only unfinished local
        # gestures are discarded. A cut still belongs to its original motor.
        if key == "guide":
            visible = self.win.winfo_viewable()
            if visible and (self.guide or not self.locked()):
                self.guide = not self.guide
            self.cancel("Geste annulé" if self.approval or self.pad else "",
                        keep_cut=visible and self.connected())
            return
        if self.guide and key not in ("off", "hide"):
            return
        if key == "probe":
            # The Mac check is local to the desk. Never replace a pending
            # receipt or dispatch an engine command for this action.
            if (self.state and self.state.mode == "NONE" and not self.state.ports
                    and self.discovery == "empty" and self.connected()
                    and not self.locked() and self.win.winfo_viewable()
                    and not self.approval and not self.pad and "probe" in self.paint.names):
                self.probe.start()
                self.draw()
            return
        # Inspecting a displayed sample never cancels a pending read.
        if key in MONITOR_KEYS.values() or key.startswith("chan:"):
            return self.inspect(key)
        # A periodic read cannot consume an operator gesture. Its tagged
        # response will be ignored, even after a late return or a close.
        if self.pending and valid_read(f"USBLINK 1 {self.pending[1]}"):
            self.pending = None
        if key == "dark":
            s = self.state
            if (s and s.managed and s.armed and s.mode in ("OUT","LAB") and s.fault == "-"
                    and not self.pending and not self.approval and not self.pad and not self.guide
                    and self.connected() and self.win.winfo_viewable() and not self.locked()
                    and "dark" in self.paint.names):
                self.reset_monitor()
                self.message = "Noir puis coupure · vérification des envois"
                self.send(f"DARK {s.generation}")
            self.draw()
            return
        if key == "off":
            self.approval = self.pad = None
            self.reset_monitor()
            self.message = "Coupure demandée · en attente du moteur"
            self.send("OFF")
        elif key == "hide":
            self.close()
            return
        elif key == "cancel":
            return self.cancel("Annulé")
        elif not self.connected():
            return self.invalidate("Moteur déconnecté · état USB inconnu")
        elif self.locked() or not self.win.winfo_viewable():
            return self.cancel("Geste interrompu")
        elif key == "read":
            self.cancel()
            if not self.pending:
                self.read()
        elif self.pending:
            return
        elif self.approval:
            if key != "confirm" or not self.review_ready:
                return
            body, _, context, until = self.approval
            feed = getattr(getattr(self.desk, "readout", None), "feed", None)
            if (
                self.state
                and getattr(feed, "process", None) is self.process
                and feed.floor > self.state.revision
            ):
                return self.invalidate("Spectacle modifié · relire avant de confirmer")
            if self.state and self.state.context() == context and time.monotonic() < until:
                self.approval = None
                self.message = "En attente du moteur…"
                self.send(body)
            else:
                self.cancel("État modifié · relire avant de confirmer")
        elif self.pad:
            field, raw = self.pad
            if key.startswith("num:") and len(raw) < 5:
                raw = (raw + key[-1]).lstrip("0")
            if key == "back":
                raw = raw[:-1]
            if key == "reset":
                raw = ""
            self.pad = field, raw
            if key == "enter" and raw and int(raw) <= (32768 if field == "universe" else 65535):
                setattr(self, field, int(raw))
                self.pad = None
                self.tab = ""
        elif key == "starter" and "starter" in self.paint.names and self.missing_patch():
            if self.state.revision == 0:
                self.stage(f"USBDIM {self.state.generation} {self.universe}",
                           f"Ajouter un gradateur à {self.universe}.001   ·   Sortie désarmée")
        elif key == "patch" and "patch" in self.paint.names and self.missing_patch():
            self.tab = ""
            opener = getattr(self.desk, "open_fixture_add", None) or self.desk.open_patchbay
            opener(universe=self.universe)
        elif key == "ola" and self.state and self.state.mode == "NONE":
            self.desk.open_net_dmx()
            self.desk.net_dmx.open_ola(self.universe)
        elif key == "widget" and "widget" in self.paint.names:
            self.tab = ""
            panel = self.desk.open_rdm(universe=self.universe)
            panel.check_widget(self.state)
        elif key == "rdm" and "rdm" in self.paint.names:
            self.desk.open_rdm(universe=self.universe)
        elif key in ("network", "sheet"):
            getattr(self.desk, "open_" + ("net_dmx" if key == "network" else "dmx_wall"))()
        elif (s := self.state) is None:
            return
        elif key == "lab" and s.mode == "NONE":
            suffix = " RAW" if self.direction == "RAW" else ""
            self.send(f"LAB {s.generation}{suffix}")
        elif key == "scan" and s.mode == "NONE":
            self.send("SCAN")
        elif key == "prev":
            self.page = max(0, self.page - 1)
        elif key == "next":
            self.page = min((len(s.ports) - 1) // 4, self.page + 1)
        elif key.startswith("port:"):
            i = int(key[5:])
            if 1 <= i <= len(s.ports):
                self.index = i
        elif key in ("pro", "raw") and s.mode == "NONE":
            self.direction = "RAW" if key == "raw" else "OUT"
            self.message = (
                "Open DMX · sortie directe 250 000 bit/s · vérifier le modèle et le pilote"
                if key == "raw" else "DMX USB Pro · entrée ou sortie au choix"
            )
            self.error = False
        elif key in ("IN", "OUT") and s.mode == "NONE" and self.direction != "RAW":
            self.direction = key
        elif key == "open" and s.mode == "NONE" and 0 < self.index <= len(s.ports):
            self.stage(
                f"OPEN {s.generation} {self.index} {self.direction}",
                "Ouvrir en sortie directe · Open DMX USB · 250 000 bit/s · 8N2"
                if self.direction == "RAW" else f"Ouvrir en {DIRECTIONS[self.direction].lower()} · DMX USB Pro",
            )
        elif key == "close" and s.managed and not s.armed:
            self.send(f"CLOSE {s.generation}")
        elif key in ("universe", "source") and not s.armed:
            self.pad = key, ""
            self.tab = ""
        elif key in ("inc", "dec") and not s.armed:
            self.universe = max(1, min(32768, self.universe + (1 if key == "inc" else -1)))
        elif key == "arm" and s.managed and not s.armed and s.fault == "-":
            if self.missing_patch():
                return self.draw()
            route = f"IN {self.source}" if s.mode == "IN" else s.direction
            target = (
                f"Entrée USB · source {self.source}"
                if s.mode == "IN"
                else "Simulation locale" if s.simulated else "Sortie physique"
            )
            profile = "Open DMX USB" if s.mode in DIRECT else "DMX USB Pro"
            self.stage(
                f"ARM {s.generation} {s.revision} {route} {self.universe}",
                f"{target}   ·   U{self.universe}   ·   {profile}",
            )
        self.draw()

    def changes(self):
        if self.reference is None or self.frame is None:
            return ()
        before = self.reference[1]
        return tuple(i for i, (a, b) in enumerate(zip(before, self.frame), 1) if a != b)

    def inspect(self, key):
        if not self.connected():
            return self.invalidate("Moteur déconnecté · état USB inconnu")
        if (self.locked() or not self.win.winfo_viewable() or self.approval or self.pad
                or key not in self.paint.names or self.frame is None
                or not self.state or not self.state.frame_request):
            return
        if self.pending and time.monotonic() >= self.pending[2]:
            return self.invalidate("Réponse tardive · vérifier l’état avant de reprendre")
        if self.contact and self.contact[0] != "off":
            self.contact = None
        self.tab = ""
        if key == "mark":
            # SAMPLE and LAST return immutable bytes. Keep this comparison
            # across ordinary edits while the same attachment stays armed.
            self.reference = self.serial, self.frame
        elif key == "erase":
            self.reference = None
        elif key.startswith("chan:"):
            self.cursor = int(key[5:])
        elif changed := self.changes():
            if key == "next_change":
                self.cursor = next((i for i in changed if i > self.cursor), changed[0])
            else:
                self.cursor = next((i for i in reversed(changed) if i < self.cursor), changed[-1])
        self.draw()

    def draw(self):
        if self.closed:
            return
        p = self.paint
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 100 or h < 100:
            self.review_ready = False
            return
        p.begin(w, h)
        p.scale = k = max(0.83, min(1.4, min(w / 990, h / 654)))
        p.box(0, 0, w, h, BLACK)
        head = round(46 * k)
        foot = h - round(95 * k)
        x = round(w * 0.312)
        s = self.state
        locked = self.locked()
        active = s and s.armed
        unbound = s and s.mode == "NONE"
        attached = s and s.managed
        lab = s and s.simulated
        direct = self.direction == "RAW"
        needs_patch = self.missing_patch()
        can_arm = attached and not active and s.fault == "-" and not needs_patch
        changing = self.pending and not valid_read(f"USBLINK 1 {self.pending[1]}")
        # Preserve the last receipt for agrees(), never present it as the
        # outcome of an outstanding order. STATUS, SAMPLE and LAST remain passive.
        verb = self.pending[1].partition(" ")[0] if changing else ""
        operation = REQUESTS.get(verb, "Commande USB")
        connected = self.connected()
        ready = not locked and connected and not changing

        def button(box, key, label, enabled=True, on=False, accent=None, bg=None, size=15):
            live = enabled and (ready or key in ("off", "hide", "cancel", "guide")
                                or (key == "fixture" and self.fixture.active))
            p.button(
                box,
                key if live else None,
                label,
                on,
                fg=(accent or (YELLOW if on else WHITE)) if live else DIM,
                bg=(bg or (SELECT if on else BAR)) if live else DARK,
                edge=accent if live else "",
                size=size,
                bold=on or bool(accent),
            )

        bottom = foot + 39 * k

        def notice():
            p.box(0, foot, w, h, KEY)
            p.box(0, foot, w, foot + 2, LINE)
            info = "Pupitre verrouillé" if locked else self.message
            problem = self.arm_problem()
            if not changing and not locked and not self.approval:
                if needs_patch:
                    info = f"Univers {self.universe} sans appareil · ajoute un projecteur ou change d’univers"
                elif problem:
                    info = "Armement refusé · " + problem
            if changing:
                info = operation + (" · pupitre verrouillé" if locked else " · en attente du moteur")
            p.txt(
                13 * k,
                (bottom + foot) * 0.5,
                info,
                RED if self.error or problem else YELLOW if self.approval or needs_patch else SOFT,
                14,
                "w",
                width=w - 24 * k,
            )

        def finish():
            if (active and attached and s.mode in ("OUT","LAB") and s.fault == "-"
                    and not self.approval and not self.pad and not self.guide):
                start = w - 430*k if self.fixture.active else x
                button((start, bottom, w-206*k, h-4), "dark", "Noir puis couper", not changing,
                       False, WHITE, "#574022", size=14)
            button((w - 202 * k, bottom, w - 4, h - 4), "off", "Couper USB", True, False, WHITE, "#793636")
            if self.tab in p.names:
                l, t, r, b = p.names[self.tab]
                p.box(l + 1, t + 1, r - 1, b - 1, "", YELLOW, 2)
            p.end()

        p.box(0, 0, w, head - 3, KEY)
        p.box(0, 0, 6, head - 3, YELLOW)
        p.txt(17 * k, head * 0.47, "USB DMX", WHITE, 19, "w", True)
        if not connected:
            badge, color = "Déconnecté", RED
        elif changing:
            badge, color = "En attente", ORANGE
        elif not s:
            badge, color = "État inconnu", RED if self.error else SOFT
        elif s.fault != "-":
            badge, color = "Défaut", RED
        elif lab:
            badge, color = "Simulation", CYAN
        elif active:
            badge, color = "Armé", GREEN
        elif unbound and s.ports:
            n = len(s.ports)
            badge, color = f"{n} candidat" + ("s" if n > 1 else ""), SOFT
        else:
            badge, color = ("Désarmé", SOFT)
            if unbound:
                badge = {"empty": "0 port", "expired": "Liste expirée",
                         "scan_failed": "Échec", "open_failed": "Refus"}.get(self.discovery, "À rechercher")
        p.circle(145 * k, head * 0.47, 4 * k, color, color)
        p.txt(158 * k, head * 0.47, badge, color, 15, "w", True)
        a = w - round(448 * k)
        wide = a >= 448 * k
        end = a - 4 if wide else w - head
        guide_box = (end - 164 * k, 1, end, head - 4)
        if self.fixture.active:
            self.review_ready = False
            self.fixture.draw(self, button, w, head, foot, h, k, time.monotonic())
            finish()
            return
        if self.guide:
            self.review_ready = False
            if wide and s and not unbound and connected:
                profile = "Open DMX" if s.mode in DIRECT else "USB Pro"
                state = "En attente" if changing else f"U{s.universe} · Armé" if active else "Désarmé"
                p.txt((a + w - head) / 2, head * 0.47, f"{profile} · {DIRECTIONS[s.direction]} · {state}",
                      WHITE, 14, bold=True, width=w - head - a - 12 * k)
            button(guide_box, "guide", "Retour   Échap", on=True)
            button((w - head, 1, w - 1, head - 4), "hide", "×", size=21)
            self.choice(p, w, head, foot, k)
            notice()
            p.txt(13 * k, (bottom + h) * 0.5, "Couper USB ne coupe pas le réseau et ne garantit pas le noir.",
                  SOFT, 14, "w", width=w - 226 * k)
            finish()
            return
        if wide and not self.pad and not self.approval:
            button(guide_box, "guide", "Quel profil ?   F1", not locked, accent=CYAN)
        button((a, 1, a + 127 * k, head - 4), "network", "Art-Net / sACN", size=13)
        button((a + 127 * k, 1, a + 229 * k, head - 4), "sheet", "DMX Sheet", size=13)
        button((a + 229 * k, 1, a + 297 * k, head - 4), "rdm", "RDM", size=13)
        button((a + 297 * k, 1, w - head, head - 4), "read", "Relire   F5")
        button((w - head, 1, w - 1, head - 4), "hide", "×", size=21)

        # Interface selection. List positions are valid for one scan only.
        p.box(0, head, x - 3, foot - 3, EMPTY)
        title = head + 32 * k
        p.box(0, head, x - 3, title, BAR)
        p.txt(12 * k, (head + title) * 0.5, "Interfaces", YELLOW, 15, "w", True)
        button((x - 146*k, head, x-4, title), "fixture", "Diagnostic   F3",
               not self.approval and not self.pad, accent=CYAN, size=13)
        y = title + 4
        split = (x - 3) / 2
        button((4, y, split, y + 42 * k), "pro", "USB Pro", unbound or not direct, not direct, size=14)
        button((split, y, x - 7, y + 42 * k), "raw", "Open DMX", unbound or direct, direct, size=14)
        y += 45 * k
        button(
            (4, y, x - 7, y + 40 * k), "lab", "Simulation locale", unbound or lab, lab, CYAN if lab else None
        )
        y += 43 * k
        button((4, y, x - 7, y + 43 * k), "scan", "Rechercher les ports", unbound)
        y += 49 * k
        z = foot - 59 * k
        ports = s.ports if s else ()
        if verb == "SCAN":
            p.txt(split, (y + z) / 2, "Actualisation…", SOFT, 14, width=x - 25 * k)
        elif s and s.mode in ("IN", "OUT", "RAW"):
            p.box(5, y, x - 8, y + 57 * k, KEY)
            p.txt(14 * k, y + 17 * k, DIRECTIONS[s.mode], SOFT, 13, "w", True)
            p.txt(
                14 * k,
                y + 38 * k,
                s.device if attached else "Port de démarrage",
                YELLOW,
                15,
                "w",
                True,
                x - 31 * k,
                mono=True,
            )
            if s.mode == "OUT" and attached and not active and s.fault == "-":
                button((5,y+63*k,x-8,y+106*k), "widget", "Vérifier le boîtier", accent=CYAN, size=14)
                if z > y + 135*k:
                    p.txt(12*k,y+122*k,"Version et cadence USB Pro",SOFT,13,"w",width=x-25*k)
            else:
                p.txt(12 * k, y + 86 * k, "250 000 bit/s · 8N2" if direct else "Interface série configurée", SOFT, 13, "w", width=x - 25 * k)
                p.txt(12 * k, y + 108 * k, "Vérifie le modèle du boîtier.", SOFT, 13, "w", width=x - 25 * k)
        elif ports:
            a = z - 36 * k
            row = (a - y) / 4
            for i, item in enumerate(ports[4 * self.page : 4 * (self.page + 1)]):
                n = self.page * 4 + i + 1
                button(
                    (5, y + i * row, x - 8, y + (i + 1) * row),
                    f"port:{n}",
                    item,
                    True,
                    n == self.index,
                    size=14,
                )
            button((4, a, 56 * k, z - 2), "prev", "◀", self.page > 0)
            button((x - 60 * k, a, x - 7, z - 2), "next", "▶", len(ports) > (self.page + 1) * 4)
            p.txt((x - 3) * 0.5, (a + z) * 0.5, f"{self.page+1} / {(len(ports)+3)//4}", SOFT, 13)
        else:
            lines = (
                ("Boîtier simulé", "Aucun port physique", "n’est sollicité.")
                if lab
                else (
                    "Sortie seule · 250 000 bit/s" if direct else "USB Pro · entrée ou sortie",
                    "Vérifie le modèle avant",
                    "d’ouvrir son port série.",
                )
            )
            for i, line in enumerate(lines):
                p.txt(
                    13 * k,
                    y + (22 + 23 * i) * k,
                    line,
                    WHITE if i == 0 else SOFT,
                    14,
                    "w",
                    i == 0,
                    x - 27 * k,
                )
            if unbound:
                button((4, z - 46 * k, x - 7, z - 2), "ola", "Passerelle OLA…", accent=CYAN)
        if attached:
            button(
                (4, z + 3, x - 7, foot - 7),
                "close",
                "Fermer le port" if not lab else "Quitter la simulation",
                not active,
            )
        else:
            button((4, z + 3, x - 7, foot - 7), "open", "Ouvrir le port…", unbound and bool(self.index))

        # Physical output, input and simulated frames cannot be armed together.
        p.box(x, head, w, foot - 3, EMPTY)
        p.box(x, head, w, title, BAR)
        p.txt(x + 12 * k, (head + title) * 0.5, "Affectation", YELLOW, 15, "w", True)
        p.txt(
            w - 11 * k,
            (head + title) * 0.5,
            ("Armé" if active else "Désarmé") if s and not changing else "—",
            GREEN if active and not changing else SOFT,
            14,
            "e",
            True,
        )
        y = title + 4
        edge = y + 55 * k
        span = w - x - 10
        a = x + 5
        b = a + 0.33 * span
        mid = a + 0.76 * span
        button(
            (a, y, (a + b) / 2, edge),
            "OUT",
            "Sortie",
            not direct and (unbound or self.direction == "OUT"),
            self.direction != "IN",
        )
        button(
            ((a + b) / 2, y, b, edge),
            "IN",
            "Entrée",
            not direct and (unbound or self.direction == "IN"),
            self.direction == "IN",
        )
        button((b + 5, y, b + 51 * k, edge), "dec", "−", not active and self.universe > 1, size=20)
        button((b + 51 * k, y, mid - 45 * k, edge), "universe", f"Univers\n{self.universe}", not active)
        button((mid - 45 * k, y, mid, edge), "inc", "+", not active and self.universe < 32768, size=20)
        if self.direction == "IN":
            button((mid + 5, y, w - 4, edge), "source", f"Source\n{self.source}", not active)
        else:
            p.box(mid + 5, y + 1, w - 5, edge - 1, DARK)
            p.txt((mid + w) / 2, (y + edge) * 0.5, "250 kbit/s\n8N2" if direct else "512 canaux\nDMX", SOFT, 14)
        y = edge + 6 * k
        if s and s.mode == "IN":
            indicators = (
                ("Reçues", s.received),
                ("Appliquées", s.applied),
                ("Ignorées", s.ignored),
                ("Invalides", s.invalid),
            )
        else:
            indicators = (
                ("Simulées" if lab else "Au pilote", max(self.serial, s.sent) if s else "—"),
                ("Remplacées" if direct else "Rejetées", s.dropped if s else "—"),
                ("Blocages", s.blocked if s else "—"),
                ("Défaut", s.fault if s else "—"),
            )
        for i, (label, v) in enumerate(indicators):
            l = x + 4 + span * i / 4
            r = l + span / 4 - 2
            p.box(l, y, r, y + 52 * k, KEY)
            p.txt(l + 10 * k, y + 14 * k, label, SOFT, 13, "w", width=r - l - 14 * k)
            p.txt(
                l + 10 * k,
                y + 35 * k,
                v,
                (
                    RED
                    if v not in (0, "-", "—") and label in ("Défaut", "Invalides", "Blocages", "Rejetées")
                    else WHITE
                ),
                17,
                "w",
                True,
                r - l - 14 * k,
                True,
            )
        y += 59 * k
        self.review_ready = False
        starter = self.approval and self.approval[0].startswith("USBDIM ")
        if starter:
            self.starter_review(p, x + 4, y, w - 5, foot - 7, k)
        elif needs_patch and not changing and not self.approval and connected and not locked:
            self.patch_help(p, x + 4, y, w - 5, foot - 7, k, button)
        elif unbound and not changing and not self.approval and connected and not locked:
            self.discover(p, x + 4, y, w - 5, foot - 7, k, button)
        elif not self.review_port(p, x + 4, y, w - 5, foot - 7, k):
            self.review_ready = bool(self.approval and lab)
            self.monitor(p, x + 4, y, w - 5, foot - 7, k, button, waiting=changing)

        notice()
        if self.pad or self.approval:
            p.hot.clear()
            p.names.clear()
        if self.approval:
            _, title, _, _ = self.approval
            p.box(2, foot + 2, w - 2, bottom, KEY)
            p.txt(13 * k, (bottom + foot) * 0.5, title, YELLOW, 15, "w", True, w - 24 * k)
            button((4, bottom, x - 4, h - 4), "cancel", "Annuler")
            button(
                (x, bottom, w - 206 * k, h - 4),
                "confirm",
                (
                    "Ajouter le gradateur" if starter
                    else "Confirmer l’ouverture" if self.approval[0].startswith("OPEN")
                    else "Confirmer la simulation" if lab else "Confirmer l’armement"
                ),
                self.review_ready,
                self.review_ready,
                YELLOW,
            )
        elif self.pad:
            self.keypad(p, w, h, k)
        else:
            p.txt(
                13 * k,
                (bottom + h) * 0.5,
                ("Simulation active" if lab else "Liaison armée")
                if active and attached and s.mode in ("OUT","LAB") and not changing
                else "Fermer la fenêtre laisse la liaison en place.",
                CYAN if active and not changing else DIM,
                13,
                "w",
                width=x - 17 * k,
            )
            if active and attached and s.mode in ("OUT","LAB") and s.fault == "-":
                finish()
                return
            button(
                (x, bottom, w - 206 * k, h - 4),
                "arm",
                (
                    "En attente du moteur" if changing
                    else "Patch requis" if needs_patch
                    else "Simulation active" if lab and active
                    else "Liaison armée" if active else "Simuler cet univers…" if lab else "Armer la liaison…"
                ),
                can_arm,
                active,
                GREEN if can_arm else None,
            )
        finish()

    def choice(self, p, w, t, b, k):
        """A local, read-only guide. Never derive a profile from a device name."""
        p.box(0, t, w, b - 3, EMPTY)
        if w < 720 or b - t < 310:
            p.txt(w / 2, (t + b) / 2, "Agrandis la fenêtre pour lire le guide", SOFT, 15, width=w - 20)
            return
        p.txt(19 * k, t + 22 * k, "Quelle sortie choisir ?", YELLOW, 19, "w", True)
        p.txt(19 * k, t + 49 * k,
              "Vérifie l’étiquette. Le nom du port ne suffit pas. En cas de doute, reste en simulation.",
              SOFT, 15, "w", width=w - 36 * k)
        rows = (
            ("Sans boîtier", "Simulation locale",
             "Choisis un profil puis Simulation locale pour voir les 512 canaux.",
             "Pour répéter hors ligne, désarme aussi les autres sorties."),
            ("USB Pro", "ENTTEC 70304",
             "Entrée ou sortie. En sortie, le boîtier cadence le DMX.",
             "Vérifie que le boîtier accepte le protocole DMX USB Pro."),
            ("Open DMX", "ENTTEC 70303",
             "Sortie seule. L’ordinateur produit la cadence DMX.",
             "Le pilote doit gérer 250 000 bit/s, 8N2 et BREAK."),
            ("Autre interface", "OLA ou réseau",
             "Si OLA gère ton boîtier, choisis « Vers OLA » dans DMX réseau.",
             "Pour un récepteur réseau, utilise Art-Net ou sACN."),
        )
        y = t + 69 * k
        span = (b - y - 6 * k) / len(rows)
        x = round(w * 0.28)
        for i, (title, hint, first, second) in enumerate(rows):
            top = y + i * span
            mid = top + span / 2
            p.box(6, top + 1, x - 2, top + span - 2, KEY)
            p.box(x, top + 1, w - 6, top + span - 2, DARK)
            p.txt(20 * k, mid - 13 * k, title, WHITE, 17, "w", True, x - 30 * k)
            p.txt(20 * k, mid + 13 * k, hint, CYAN, 14, "w", width=x - 30 * k)
            p.txt(x + 16 * k, mid - 13 * k, first, WHITE, 15, "w", width=w - x - 36 * k)
            p.txt(x + 16 * k, mid + 13 * k, second, SOFT, 15, "w", width=w - x - 36 * k)

    def keypad(self, p, w, h, k):
        l = w * 0.5 - 157 * k
        t = h * 0.5 - 172 * k
        r = l + 314 * k
        p.region("cancel", (0, 0, w, h))
        p.box(l - 6, t - 6, r + 6, t + 348 * k, BLACK, LINE)
        p.box(l, t, r, t + 34 * k, BAR)
        field, raw = self.pad
        maximum = 32768 if field == "universe" else 65535
        valid = bool(raw) and int(raw) <= maximum
        p.txt(
            l + 12 * k,
            t + 17 * k,
            ("Univers" if field == "universe" else "Source") + f"   ·   1 – {maximum}",
            YELLOW,
            15,
            "w",
            True,
        )
        p.button((r - 38 * k, t, r, t + 34 * k), "cancel", "×", size=20)
        p.box(l, t + 36 * k, r, t + 83 * k, DARK)
        p.txt(
            r - 15 * k, t + 59 * k, raw or "—", WHITE if valid or not raw else RED, 22, "e", True, mono=True
        )
        for i, key in enumerate("789456123C0<"):
            a = l + (i % 3) * (r - l) / 3
            b = t + (85 + 51 * (i // 3)) * k
            token = {"<": "back", "C": "reset"}.get(key, "num:" + key)
            p.button(
                (a, b, a + (r - l) / 3, b + 51 * k), token, "⌫" if key == "<" else key, bold=True, size=18
            )
        p.button(
            (l, t + 290 * k, r, t + 341 * k),
            "enter" if valid else None,
            "Please",
            bg="#355b43" if valid else DARK,
            fg=WHITE if valid else DIM,
            size=16,
            bold=True,
        )

    def review_port(self, p, l, t, r, b, k):
        """Render the full identity even for two devices with a common prefix."""
        if not self.approval or not self.state or self.state.simulated:
            return False
        body, title, _, _ = self.approval
        if body.startswith("OPEN "):
            name = self.state.ports[int(body.split()[2]) - 1]
        else:
            name = self.state.device
        width = r - l - 26 * k
        face = p.face(15, True, True)
        lines = []
        while name and len(lines) < 4:
            cut = len(name)
            while cut and face.measure(name[:cut]) > width:
                cut -= 1
            if not cut:
                break
            lines.append(name[:cut])
            name = name[cut:]
        header = "Ouverture du port" if body.startswith("OPEN ") else "Armement du port"
        details = (
            "Sortie seule · cadence produite par cet ordinateur"
            if self.direction == "RAW" else "Protocole DMX USB Pro sur port série virtuel"
        )
        gap = max(21 * k, face.metrics("linespace") + 2)
        fits = not name and bool(lines) and 80 * k + gap * len(lines) <= b - t
        fits = fits and p.face(15, True).measure(title) <= p.canvas.winfo_width() - 28 * k
        self.review_ready = fits
        p.box(l, t, r, b, DARK)
        p.box(l, t, r, t + 33 * k, BAR)
        p.txt(l + 12 * k, t + 16 * k, header, YELLOW, 14, "w", True)
        mid = (l + r) / 2
        if fits:
            center = (t + b) / 2
            for i, line in enumerate(lines):
                p.txt(mid, center + (i - (len(lines) - 1) / 2) * gap, line, WHITE, 15, bold=True, mono=True)
            p.txt(mid, b - 21 * k, details, SOFT, 14, width=width)
        else:
            p.txt(mid, (t + b) / 2, "Agrandis la fenêtre pour vérifier le port", RED, 14, width=width)
        return True

    def patch_receipt(self, msg):
        """Observe a tagged edit without consuming it from the journal and other panels."""
        if (self.closed or not self.pending or not self.pending[1].startswith("USBDIM ")
                or self.connection_changed() or not self.connected()):
            return
        tag, _, expiry = self.pending
        success = msg == f"OK PATCHSET count=1 revision=1 #{tag}"
        refused = msg.startswith(f"ERR PATCHEDIT #{tag} ")
        warning = msg.startswith("ERR commande appliquée ") and msg.endswith(f" [PATCHEDIT #{tag}]")
        if not (success or refused or warning):
            return
        target = self.state
        self.invalidate("Vérification du patch et de la liaison…")
        if time.monotonic() >= expiry or target is None:
            self.message = "Réponse tardive · relis le patch avant toute autre action"
        elif success or warning:
            self.prepared = (target.generation, target.device, self.universe, warning)
        else:
            self.failure = msg.split(" ", 3)[-1][:126]
        self.next_read = 0
        self.draw()

    def starter_review(self, p, l, t, r, b, k):
        p.box(l, t, r, b, DARK)
        p.box(l, t, r, t + 33 * k, BAR)
        p.txt(l + 12 * k, t + 16 * k, "Préparer un test à zéro", YELLOW, 15, "w", True)
        mid = (l + r) / 2
        center = (t + b) / 2
        lines = (f"Gradateur 1   ·   Univers {self.universe}   ·   Adresse 001",
                 "Le gradateur sera ajouté à 0 % dans ton spectacle.",
                 "Tu peux annuler cet ajout avec Undo.",
                 "Pour tester le boîtier seul, débranche le câble DMX.",
                 "L’armement restera une action séparée.")
        self.review_ready = b - t >= 184 * k and all(
            p.face(14, i == 0).measure(line) < r - l - 18 * k for i, line in enumerate(lines)
        )
        if not self.review_ready:
            p.txt(mid, center, "Agrandis la fenêtre pour vérifier le test", RED, 14, width=r-l-12)
            return
        for i, line in enumerate(lines):
            p.txt(mid, center + (i * 28 - 41) * k, line, WHITE if i == 0 else SOFT, 14, bold=i == 0)

    def missing_patch(self):
        """Use only same-process, same-revision observations. The engine checks again."""
        s = self.state
        if not s or not s.managed or s.armed or s.mode == "IN" or s.fault != "-":
            return False
        if self.arm_problem() == "univers sans appareil":
            return True
        feed = getattr(getattr(self.desk, "readout", None), "feed", None)
        if getattr(feed, "process", None) is not self.process or feed.floor > s.revision:
            return False
        view = getattr(feed, "view", None)
        if (view and view.revision == s.revision and not feed.refreshing and view.patch == 0):
            return True
        surface = getattr(self.desk, "surface", None)
        if getattr(surface, "live", False) and getattr(surface, "process", None) is self.process:
            page = surface.data
            return page.revision == s.revision and page.universe == self.universe and page.total == 0
        return False

    def arm_problem(self):
        if self.refused and self.state:
            before, universe, source, reason = self.refused
            s = self.state
            if (s.generation in (before.generation, before.generation + 1)
                    and s.device == before.device and s.mode == before.mode
                    and not s.armed and s.fault == "-" and s.revision == before.revision
                    and self.universe == universe and self.source == source):
                return reason
        return ""

    def patch_help(self, p, l, t, r, b, k, button):
        p.box(l, t, r, b, DARK)
        p.box(l, t, r, t + 33 * k, BAR)
        p.txt(l + 13 * k, t + 16 * k, "Patch requis", YELLOW, 14, "w", True)
        p.txt(r - 12 * k, t + 16 * k, "Sortie désarmée", SOFT, 13, "e")
        mid, center = (l + r) / 2, (t + b - 17 * k) / 2
        p.txt(mid, center - 40 * k, f"Univers {self.universe} sans appareil", WHITE, 18,
              bold=True, width=r - l - 20 * k)
        for i, line in enumerate(("Choisis un univers déjà patché ou ajoute un projecteur.",
                                  "Vérifie son mode, son adresse et les niveaux avant d’armer.",
                                  "La sortie reste désarmée après l’ajout.")):
            p.txt(mid, center + (i * 25 - 5) * k, line, SOFT, 14, width=r - l - 20 * k)
        new = self.state.revision == 0
        if callable(getattr(self.desk, "open_patchbay", None)):
            left, right = (l + 12 * k, mid - 4 * k) if new else (mid - 117 * k, mid + 117 * k)
            button((left, b - 53 * k, right, b - 7 * k), "patch", "Ajouter un projecteur…", accent=CYAN)
        if new:
            button((mid + 4 * k, b - 53 * k, r - 12 * k, b - 7 * k),
                   "starter", "Préparer un test…", accent=YELLOW)

    def discover(self, p, l, t, r, b, k, button):
        """Replace the inactive monitor with the next local operation."""
        s = self.state
        hint = self.discovery
        can_check = usb_detection.MAC and hint == "empty" and not s.ports
        if s.ports:
            if self.index:
                title = "Port sélectionné"
                steps = ("Vérifie le modèle du boîtier et le sens de la liaison.",
                         "Choisis Ouvrir le port… puis confirme le nom affiché.",
                         "L’ouverture laisse la liaison désarmée.")
            else:
                title = "Choisis ton port à gauche"
                steps = ("Vérifie le modèle et choisis le profil du boîtier.",
                         "Sélectionne sa ligne avant d’ouvrir le port.",
                         "La liste reste valable une minute après la recherche.")
        elif hint == "empty":
            title = "Aucun port série USB reconnu"
            steps = ("Essaie un câble de données et un autre port, sans hub.",
                     "Ferme les autres logiciels qui utilisent le boîtier.",
                     "Clique sur Rechercher les ports après le branchement.")
            if can_check and self.probe.box is not None:
                title = "Lecture du bus USB…"
                steps = ("Le port série reste fermé.",)
            elif can_check and self.probe.result is not None:
                title, *steps = self.probe.result
        elif hint == "expired":
            title = "Liste expirée"
            steps = ("Après une minute, le choix du port est annulé.",
                     "Clique sur Rechercher les ports pour refaire la liste.",
                     "Vérifie le boîtier avant de choisir son nouveau port.")
        elif hint in ("scan_failed", "open_failed"):
            title = "Recherche interrompue" if hint == "scan_failed" else "Ouverture refusée"
            steps = ("Consulte le motif affiché en bas de la fenêtre.",
                     "Vérifie le branchement et ferme les autres logiciels DMX.",
                     "Relance la recherche avant de choisir un port.")
        else:
            title = "Connecter un boîtier"
            steps = ("Vérifie son modèle puis choisis le profil à gauche.",
                     "Clique sur Rechercher les ports, puis choisis le port.",
                     "Sans boîtier, choisis Simulation locale.")
        p.box(l, t, r, b, DARK)
        p.box(l, t, r, t + 33 * k, BAR)
        p.txt(l + 13 * k, t + 16 * k, "Connexion USB", YELLOW, 14, "w", True)
        p.txt(r - 12 * k, t + 16 * k, "Port fermé", SOFT, 13, "e")
        mid = (l + r) / 2
        width = r - l - 23 * k
        top = t + 37 * k
        bottom = b - (57 if can_check else 5) * k
        center = (top + bottom) / 2
        p.txt(mid, center - 47 * k, title, WHITE, 18, bold=True, width=width)
        for i, line in enumerate(steps):
            p.txt(mid, center + (i * 26 - 7) * k, line, SOFT, 14, width=width)
        if can_check:
            button((mid - 145 * k, b - 53 * k, mid + 145 * k, b - 7 * k),
                   "probe", "Vérifier l’USB du Mac", self.probe.box is None, accent=CYAN)

    def progress(self):
        # LAST counts complete writes to the driver, even when the 512 slots
        # have not changed. The engine dates the flush. The desk independently
        # checks whether it has observed the counter advancing.
        delta = max(0, self.serial - self.baseline)
        elapsed = 0 if self.last_advance is None else max(0, time.monotonic() - self.last_advance)
        if self.frame_age_ms is not None and self.frame_age_ms >= 1000:
            return f"Pilote USB   ·   dernier envoi il y a {self.frame_age_ms//1000} s au relevé   ·   vérifier la liaison", True
        if elapsed >= 1:
            return f"Pilote USB   ·   compteur inchangé depuis {int(elapsed)} s", True
        origin = "armement" if self.from_arm else "lecture"
        age = "" if self.frame_age_ms is None else f"   ·   {self.frame_age_ms} ms au relevé"
        return f"Pilote USB   ·   +{delta} depuis {origin}{age}   ·   réception DMX inconnue", False

    def monitor(self, p, l, t, r, b, k, button, *, waiting=False):
        s = self.state
        ready = not waiting and s and s.frame_request and self.frame is not None
        pro = s and s.managed and s.mode == "OUT"
        p.box(l, t, r, b, DARK)
        p.box(l, t, r, t + 33 * k, BAR)
        mid = t + 16 * k
        if ready:
            marked = self.reference is not None
            changed = self.changes()
            label = "Reprendre   R" if marked else "Poser un repère   R"
            # La police de repli de Tk varie, notamment sur les petits écrans Linux.
            width = max((122 if marked else 163) * k, p.face(14, True).measure(label) + 10)
            left = r - 81 * k - width
            edge = t + 33 * k
            button((left, t, r - 81 * k, edge), "mark", label,
                   on=marked, accent=CYAN, size=14)
            button((r - 81 * k, t, r, edge), "erase", "Effacer", marked, bg=KEY, size=14)
            if marked:
                a = left - 172 * k
                button((a, t, a + 40 * k, edge), "prev_change", "←", bool(changed), bg=KEY, size=19)
                button((left - 40 * k, t, left, edge), "next_change", "→", bool(changed), bg=KEY, size=19)
                count = f"{len(changed)} écart" + ("s" if len(changed) > 1 else "")
                p.txt((a + left) / 2, mid, count, CYAN, 14, bold=True)
                left = a
            serial = f"U{s.universe}   #{self.serial}"
            available = left - l - 16 * k
            heading = serial if marked else "Moniteur USB   ·   " + serial
            if s.simulated and self.frame_age_ms is not None:
                age = f"   ·   {self.frame_age_ms} ms au relevé"
                if p.face(13, True).measure(heading + age) <= available:
                    heading += age
            # Consolas may be absent under Wine. Its monospace substitute
            # can be wider than the normal face even at a smaller size.
            # Keep the actual universe and all 20 digits before the prefix.
            size, bold, mono = 13, True, False
            if p.face(size, bold).measure(heading) > available:
                heading = serial
                for size, bold, mono in ((13, True, False), (12, True, False),
                                         (12, True, True), (12, False, False)):
                    if p.face(size, bold, mono).measure(serial) <= available:
                        break
            p.txt(l + 9 * k, mid, heading, WHITE, size, "w", bold, available, mono)
        else:
            p.txt(l + 10 * k, mid, "Moniteur USB   ·   DMX512", WHITE, 14, "w", True)
            heading = (
                "USB Pro   ·   en attente" if pro and s.armed
                else "USB Pro   ·   désarmé" if pro
                else "Simulation uniquement" if not s or not s.simulated
                else "Simulation locale" if waiting
                else "Simulation désarmée" if not s.armed else "Première trame…"
            )
            p.txt(r - 9 * k, mid, heading, SOFT, 14, "e", True, r - l - 230 * k)
        t += 37 * k
        if ready:
            if pro:
                detail, stalled = self.progress()
                p.txt(l + 9 * k, t + 9 * k, detail, YELLOW if stalled else CYAN, 13, "w", True,
                      width=r - l - 18 * k)
                t += 22 * k
            dx = (r - l - 47 * k) / 32
            dy = (b - t - 35 * k) / 16
            interactive = "mark" in p.names
            for j in range(16):
                y = t + j * dy
                p.txt(l + 38 * k, y + dy * 0.5, f"{32*j+1:03}", DIM, 12, "e", mono=True)
                for i in range(32):
                    x = l + 43 * k + i * dx
                    n = 32 * j + i + 1
                    v = self.frame[n - 1]
                    ink = f"#{40+v*195//255:02x}{46+v*166//255:02x}{54+v*19//255:02x}" if v else "#282830"
                    different = marked and self.reference[1][n - 1] != v
                    border = WHITE if n == self.cursor else CYAN if different else ""
                    p.box(x, y, x + dx - 1, y + dy - 1, ink, border, 2)
                    if interactive:
                        p.region(f"chan:{n}", (x, y, x + dx, y + dy))
            if self.cursor in changed:
                row, column = divmod(self.cursor - 1, 32)
                x, y = l + 43 * k + column * dx, t + (row + 1) * dy - 3
                p.line(x + 2, y, x + dx - 3, y, color=CYAN, w=2)
            v = self.frame[self.cursor - 1]
            before = ""
            available = r - l - 110 * k
            if marked:
                serial, image = self.reference
                before = f"{image[self.cursor - 1]:3} → "
                label = f"Repère #{serial}"
                available -= p.face(13).measure(label)
                p.txt(r - 88 * k, b - 17 * k, label, CYAN, 13, "e")
            detail = f"Canal {self.cursor:03}  {before}{v:3}  {100*v/255:.1f} %  0x{v:02X}".replace(".", ",")
            size = 14 if p.face(14, True, True).measure(detail) <= available else 12
            p.txt(l + 9 * k, b - 17 * k, detail, YELLOW, size, "w", True, mono=True)
            p.txt(r - 10 * k, b - 17 * k, "513 octets" if s.mode == "LABRAW" else "518 octets", SOFT, 13, "e")
        else:
            mid = (l + r) / 2
            center = (t + b) * 0.5
            if pro:
                title = "En attente d’une trame USB Pro" if s.armed else "Sortie USB Pro désarmée"
                lines = (
                    "Une fois la sortie armée, les 512 valeurs remises au pilote s’affichent ici.",
                    "Le boîtier ne confirme pas l’allumage du projecteur.",
                )
            elif s and s.mode in ("IN", "OUT", "RAW"):
                title = "Entrée physique" if s.mode == "IN" else "Sortie physique"
                lines = (
                    "Utilise DMX Sheet pour voir les valeurs calculées.",
                    "Les compteurs USB ne confirment pas le signal sur le câble.",
                )
            else:
                title = "512 canaux en mémoire"
                lines = (
                    (
                        "Choisis un univers patché et confirme la simulation.",
                        "Sélectionne ensuite une case pour lire sa valeur exacte.",
                    )
                    if s and s.simulated
                    else (
                        "La simulation locale permet de répéter sans matériel.",
                        "Modèle inconnu ? Ouvre le guide avec F1.",
                    )
                )
            p.txt(mid, center - 34 * k, title, WHITE, 19, bold=True, width=r - l - 34 * k)
            for i, line in enumerate(lines):
                p.txt(mid, center + (1 + i * 24) * k, line, SOFT, 14, width=r - l - 31 * k)
