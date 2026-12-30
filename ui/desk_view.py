"""Retour des deux pistes de conduite, indépendant des champs de saisie."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import font

if __package__:
    from . import surface_cue_number as cues3
    from .surface_paint import canvas_fonts
    from .gridview import BG, PANEL, EDGE, INK, DIM, LIVE, GOLD, ERROR, edited
else:
    import surface_cue_number as cues3
    from surface_paint import canvas_fonts
    from gridview import BG, PANEL, EDGE, INK, DIM, LIVE, GOLD, ERROR, edited

TAGS = count(1)
MAX = 2**64 - 1
PERIOD = .32
TTL = 1.6
PRIMARY = {"SAVED": ("Enregistré", LIVE), "LOADED": ("Chargé", LIVE), "NEW": ("Nouveau", DIM),
           "CHANGED": ("À sauvegarder", GOLD), "ERROR": ("Échec sauvegarde", ERROR)}
AUTO = {"ON": "Auto actif", "OFF": "Auto inactif", "ERROR": "Auto suspendu"}


def number(text, high=MAX):
    if (not 1 <= len(text) <= 20 or not text.isascii() or not text.isdecimal()
            or len(text) > 1 and text[0] == "0" or int(text) > high):
        raise ValueError("Nombre incorrect")
    return int(text)


def target(text):
    text = text.strip()
    if text.isascii() and text.isdecimal() and len(text) <= 5 and int(text) <= 65535:
        return int(text)
    return 0


@dataclass(frozen=True)
class Track:
    sid: int
    state: str
    cue: cues3.CueId
    following: cues3.CueId
    total: int
    left: int
    due: int | None
    fader: int
    priority: int
    mode: str
    soft: bool


@dataclass(frozen=True)
class Snapshot:
    revision: int
    patch: int
    sequences: int
    selected: int
    blind: bool
    page: int
    master: int
    tracks: tuple[Track, Track]
    undo: int
    redo: int
    main: str
    auto: str


def track(data, expected):
    seq, state, cue, nxt, total, left, due, fader, priority, mode, soft = data.split("@")
    t = Track(number(seq, 65535), state, cues3.parse_wire(cue, allow_zero=True), cues3.parse_wire(nxt, allow_zero=True),
              number(total), number(left), None if due == "-" else number(due),
              number(fader, 65535), number(priority, 255), mode, bool(number(soft, 1)))
    if t.sid != expected:
        raise ValueError("Piste différente")
    if state == "EMPTY":
        if t != Track(expected, "EMPTY", 0, 0, 0, 0, None, 0, 0, "-", False):
            raise ValueError("Piste absente incohérente")
        return t
    if (not t.sid or state not in ("IDLE", "RUNNING", "HELD")
            or mode not in ("HTP", "LTP", "SWAP", "SUPER")
            or (not t.cue) != (state == "IDLE") or t.left > t.total
            or not t.cue and t.total or t.following and t.following <= t.cue
            or t.due is not None and (not t.following or not t.cue or t.due < t.left)):
        raise ValueError("Lecture incohérente")
    return t


def parse(msg, tag, pair):
    if not msg.isascii() or len(msg) > 700:
        raise ValueError("Longueur ou encodage")
    fields = msg.split(" ")
    if len(fields) != 16 or fields[:3] != ["OK", "DESKVIEW", f"#{tag}"]:
        raise ValueError("Requête différente")

    def field(i, expected):
        key, sep, value = fields[i].partition("=")
        if key != expected or not sep:
            raise ValueError("Champ inattendu")
        return value

    view = Snapshot(number(field(3, "revision")), number(field(4, "patch"), 65535),
                    number(field(5, "sequences"), 65535), number(field(6, "selection"), 65535),
                    bool(number(field(7, "blind"), 1)), number(field(8, "page"), 65535),
                    number(field(9, "master"), 65535),
                    (track(fields[10], pair[0]), track(fields[11], pair[1])),
                    number(field(12, "undo")), number(field(13, "redo")),
                    field(14, "main"), field(15, "auto"))
    if (view.main not in PRIMARY or view.auto not in AUTO or not view.page
            or view.selected > view.patch or view.main == "NEW" and view.revision
            or len({t.sid for t in view.tracks if t.state != "EMPTY"}) > view.sequences
            or pair[0] == pair[1] and view.tracks[0] != view.tracks[1]):
        raise ValueError("État incohérent")
    return view


def seconds(ms):
    if ms >= 3600000:
        return f"{ms//3600000} h {ms//60000%60:02}"
    if ms >= 60000:
        return f"{ms//60000} min {ms//1000%60:02}"
    if 0 < ms < 100:
        return "<0,1 s"
    return f"{ms//1000},{ms%1000//100} s"


def percent(value):
    return (value * 100 + 32767) // 65535


def labels(t):
    if not t.sid:
        return "—", "Numéro à vérifier", "", "", GOLD
    sid = f"S{t.sid}"
    if t.state == "EMPTY":
        return sid, "Sans séquence", "", "", DIM
    cue = f"Cue {t.cue}" if t.cue else "Arrêt"
    if t.following:
        cue += f"   ›   {t.following}"
    if not t.cue:
        status, colour = "", DIM
    elif t.state == "HELD":
        status, colour = "En pause", GOLD
    elif t.left:
        status, colour = "Fondu " + seconds(t.left), LIVE
    elif t.due is not None:
        status, colour = "Suivi " + seconds(t.due), GOLD
    else:
        status, colour = "En cours", LIVE
    return sid, cue, status, f"{t.mode}{'+' if t.soft else ''}  {t.priority}    {percent(t.fader)} %", colour


class Feed:
    """One request at a time. The UI never advances clocks on its own."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.pending = self.process = self.pair = self.view = None
        self.updated = self.floor = self.next_poll = 0
        self.message = "En attente du moteur"
        self.obsolete = self.refreshing = False

    def observe_revision(self, process, revision, *, refresh=False):
        """Liaison courante vérifiée par l’appelant. Seul DESKVIEW confirme le bandeau."""
        if process is not self.process:
            self.reset()
            self.process = process
        if revision > self.floor or refresh:
            self.floor = max(revision, self.floor)
            self.refreshing = True
            # Un reçu de fichier à révision égale invalide même une lecture
            # de cette révision. Une page d’historique fixe seulement un minimum.
            if refresh:
                self.obsolete = self.pending is not None
            self.next_poll = 0

    def tick(self, now, process, pair):
        self.observe_revision(process, 0)
        if process is None:
            self.message = "Liaison interrompue"
            return None
        if self.pair != pair:
            self.pair = pair
            self.view = None
            self.message = "Lecture des pistes"
            self.next_poll = 0
        if self.view and not 0 <= now - self.updated < TTL:
            self.view = None
            self.message = "État à actualiser"
        if self.pending:
            if 0 <= now - self.pending[1] < TTL:
                return None
            self.pending = None
            self.message = "État à actualiser"
            self.next_poll = now + PERIOD
        if now < self.next_poll:
            return None
        tag = next(TAGS)
        self.pending = tag, now, pair
        self.obsolete = False
        self.next_poll = now + PERIOD
        return f"DESKVIEW {tag} {pair[0]} {pair[1]}"

    def receive(self, msg, now, process, pair):
        if not msg.startswith(("OK DESKVIEW ", "ERR DESKVIEW ")):
            # STATUS may arrive while SURFACE, PLAYBACKS and DESKVIEW still
            # agree on the previous revision. Retire their editing rights
            # immediately. Only DESKVIEW can confirm an actual save receipt.
            if process is not None and self.process is process and msg.startswith("OK page="):
                tail = msg.rpartition(" revision=")[2]
                field = re.fullmatch(r"(0|[1-9][0-9]{0,19}) autosave=(?:on|off)", tail)
                if field and self.floor < int(field[1]) <= MAX:
                    self.observe_revision(process, int(field[1]), refresh=True)
                return False
            if (msg.startswith(("OK SAVE ", "ERR SAVE", "OK AUTOSAVE ", "ERR commande appliquée ",
                                "OK LOAD ", "OK RESTORE ", "OK RESUME ", "OK RECOVER ", "OK STANDBY "))
                    or msg.startswith("OK ") and edited(msg[:128].split())):
                # Never display an older SAVE receipt as proof of a new edit.
                self.refreshing = True
                self.obsolete = self.pending is not None
                self.next_poll = min(self.next_poll, now + .08)
            return False
        if self.pending is None or self.process is not process:
            return True
        tag, sent, ids = self.pending
        if not msg.startswith((f"OK DESKVIEW #{tag} ", f"ERR DESKVIEW #{tag} ")):
            return True
        self.pending = None
        if self.obsolete or ids != pair or self.pair != pair:
            return True
        try:
            view = parse(msg, tag, pair)
            if view.revision < self.floor or not 0 <= now - sent < TTL:
                raise ValueError
        except ValueError:
            self.message = "Retour moteur à vérifier"
            self.view = None
            self.next_poll = now + 2
        else:
            self.view = view
            self.refreshing = False
            self.floor = view.revision
            self.updated = sent
        return True


class Readout:
    """Affichage passif. Aucune écriture dans les champs des pistes."""
    def __init__(self, desk, parent):
        self.desk = desk
        self.feed = Feed()
        self.canvas = tk.Canvas(parent, bg=BG, bd=0, highlightthickness=0, width=1, height=56)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.resize)
        self.last = None
        self.fonts = canvas_fonts(self.canvas)

    def resize(self, _event=None):
        self.last = None
        self.draw()

    def pair(self):
        return tuple(target(strip.sequence.get()) for strip in self.desk.playbacks)

    def receive(self, msg):
        reply = msg.startswith(("OK DESKVIEW ", "ERR DESKVIEW "))
        before = self.feed.view
        used = self.feed.receive(msg, time.monotonic(), getattr(self.desk, "proc", None),
                                 self.pair() if reply else ())
        # Only a newly admitted snapshot may invalidate another view. Unknown
        # tags, stale replies and parser failures are also consumed by Feed.
        if reply and self.feed.view is not None and self.feed.view is not before:
            # Une autre surface (ex. télécommande) peut changer un niveau
            # transitoire sans modifier la révision du spectacle.
            current = self.feed.view
            interrupt = getattr(self.desk, "interrupt_fader", None)
            if before is not None and interrupt is not None:
                if before.master != current.master:
                    interrupt(None)
                for old, new in zip(before.tracks, current.tracks):
                    if old.sid == new.sid and new.sid and old.fader != new.fader:
                        interrupt(str(new.sid))
            bridge = getattr(self.desk, "mapper_link", None)
            if bridge is not None:
                bridge.observe_revision(self.feed.view.revision)
            ports = getattr(self.desk, "port_overview", None)
            if ports is not None:
                ports.observe_revision(current.revision)
            rehearsal = getattr(self.desk, "mapper_rehearsal", None)
            if rehearsal is not None:
                rehearsal.observe_revision(self.feed.view.revision)
        return used

    def tick(self, running):
        req = self.feed.tick(time.monotonic(), self.desk.proc if running else None, self.pair())
        if req:
            self.desk.poll_display(req)
        self.draw()

    def face(self, size, bold):
        key = size, bold
        if key not in self.fonts:
            self.fonts[key] = font.Font(self.canvas, family="Helvetica", size=-size,
                                        weight="bold" if bold else "normal")
        return self.fonts[key]

    def draw(self, w=None, h=None):
        cv, f = self.canvas, self.feed
        w, h = w or cv.winfo_width(), h or cv.winfo_height()
        if w < 70 or h < 16:
            return
        view = f.view
        state = (w, h, view, f.message, f.refreshing)
        if state == self.last:
            return
        self.last = state
        cv.delete("all")
        size = 12 if h < 72 else 13 if h < 108 else 14

        def text(x, y, width, options, colour, bold=False, right=False):
            face = self.face(size, bold)
            for item in options:
                if face.measure(item) <= width - 3:
                    if item:
                        cv.create_text(x+width if right else x, y, text=item, fill=colour, font=face,
                                       anchor="e" if right else "w")
                    return

        if not view:
            text(10, 14, w-20, [f.message], DIM if f.process else GOLD)
            return
        main, colour = PRIMARY[view.main] if not f.refreshing else ("Actualisation", DIM)
        auto = AUTO[view.auto] if not f.refreshing else ""
        auto_colour = ERROR if view.auto == "ERROR" else DIM
        cv.create_rectangle(0, 4, 3, min(23,h-2), width=0, fill=colour)
        y = 13 if h >= 72 else 10
        text(10, y, .64*w-14, [f"{main}   ·   Rév. {view.revision}", main], colour, True)
        text(.64*w, y, .36*w-9, [auto], auto_colour, right=True)
        if h < 52:
            return
        y = 26 if h >= 72 else 20
        room = min(h, 174)
        details = h >= 104
        height = (room - y - (26 if details else 0)) // 2
        for n, t in enumerate(view.tracks):
            top = y + n*height
            sid, cue, status, mix, colour = labels(t)
            cv.create_rectangle(0, top, w, top+height-1, fill=PANEL, width=0)
            centre = top + (height - (5 if height >= 29 else 0))//2
            text(9, centre, w*.15-9, [sid], colour, True)
            text(.15*w, centre, .30*w, [cue, f"Cue {t.cue}" if t.cue else cue], INK)
            text(.45*w, centre, .26*w, [status, status.partition(" ")[2], "Actif" if status else ""], colour)
            text(.71*w, centre, .29*w-9, [mix, f"{t.mode} {percent(t.fader)} %" if mix else ""],
                 DIM, right=True)
            if t.cue and height >= 29 and t.total:
                x, end = w*.15, w-10
                base = top+height-6
                cv.create_rectangle(x, base, end, base+2, fill=EDGE, width=0)
                length = (end-x)*(t.total-t.left)/t.total
                if length >= 1:
                    cv.create_rectangle(x, base, x+length, base+2, fill=colour, width=0)
        if details:
            y += height*2 + 13
            edited_mode = "Aveugle" if view.blind else "Direct"
            text(9, y, .51*w-9, [f"{edited_mode}   ·   Sélection {view.selected} / {view.patch}", edited_mode],
                 GOLD if view.blind else DIM)
            text(.51*w, y, .49*w-9, [f"Annuler {view.undo}   ·   Rétablir {view.redo}",
                                       f"{view.undo}   /   {view.redo}"], DIM, right=True)
