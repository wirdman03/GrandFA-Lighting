"""Feuille de séquence. La sélection de travail est indépendante de la lecture."""
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .desk_chrome import set_title
    from .gridview import BG, PANEL, INK, DIM as MUTED, LIVE as GREEN, GOLD
    from .loadcue import LoadCue
    from . import surface_cue_number as cue_number
    from .sequence_rate import SequenceRate, parse_rate_view
else:
    from desk_chrome import set_title
    from gridview import BG, PANEL, INK, DIM as MUTED, LIVE as GREEN, GOLD
    from loadcue import LoadCue
    import surface_cue_number as cue_number
    from sequence_rate import SequenceRate, parse_rate_view

TAGS = count(1)  # Commun aux ouvertures de la feuille. Aucune réutilisation après fermeture.
TTL = 2
MAX_REVISION = 2**64 - 1


class Edit(NamedTuple):
    tag: int
    sent: float
    revision: int
    serial: int
    command: str
    expected: tuple


CLOCK_TAG = count(1)
CLOCK = re.compile(
    r"OK HOLDVIEW #([0-9]{1,20}) seq=([0-9]{1,5}) cue=(-|[0-9.]{1,8}) "
    r"state=(IDLE|RUNNING|HELD) token=([0-9]{1,20}):([0-9]{1,20}) "
    r"elapsed_ms=([0-9]{1,20}) transition_ms=([0-9]{1,20}) follow_ms=(-|[0-9]{1,20})"
)


def clock_view(msg):
    if msg.startswith("OK RATEVIEW "):
        return parse_rate_view(msg).clock()
    match = CLOCK.fullmatch(msg)
    if match is None:
        raise ValueError
    tag, seq, cue, state, order, generation, elapsed, fade, follow = match.groups()
    values = (tag, seq, order, generation, elapsed, fade, follow)
    if any(str(int(v)) != v or int(v) >= 1 << 64 for v in values if v != "-"):
        raise ValueError
    if not numeric(seq, 1, 65535):
        raise ValueError
    if cue != "-":
        cue_number.parse_wire(cue)
    if state == "IDLE":
        if (cue, order, generation, elapsed, fade, follow) != ("-", "0", "0", "0", "0", "-"):
            raise ValueError
    elif (cue == "-" or order == "0" or int(generation) % 2 != (state == "HELD")
          or (follow != "-" and int(follow) < int(fade))):
        raise ValueError
    return int(tag), seq, cue, state, order + ":" + generation, elapsed, fade, follow


def seconds(ms):
    value = int(ms)
    if value >= 3600_000:
        return f"{value // 3600_000} h {(value // 60_000) % 60:02d}"
    return f"{value // 1000},{(value // 100) % 10} s"


def numeric(s, minimum=0, maximum=4294967295):
    return bool(re.fullmatch("[0-9]{1,10}", s) and minimum <= int(s) <= maximum)


def decode_label(encoded):
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2}){1,80}", encoded):
        raise ValueError
    value = bytes.fromhex(encoded).decode("utf-8")
    if (value.strip() != value or any(ord(c) < 32 or 127 <= ord(c) < 160
                                      or 0x2028 <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069
                                      for c in value)):
        raise ValueError
    return value


def parse_sheet(msg):
    state, verb, seq, tracking, live, *records = msg.split()
    if ((state, verb) != ("OK", "SHEET") or not re.fullmatch(r"seq=[1-9][0-9]{0,4}", seq)
            or int(seq[4:]) > 65535 or tracking not in ("tracking=ON", "tracking=OFF")):
        raise ValueError
    if not live.startswith("live="):
        raise ValueError
    name = ""
    if records and records[0].startswith("name="):
        name = decode_label(records.pop(0)[5:])
    if len(records) > 65535:
        raise ValueError
    rows = {}
    last = 0
    for record in records:
        n, fade, delay, follow, values, video, *extra = record.split("@")
        if len(extra) > 1:
            raise ValueError
        title = decode_label(extra[0]) if extra else ""
        current = cue_number.parse_wire(n)
        if (current <= last or not numeric(fade) or not numeric(delay)
                or (follow != "OFF" and not numeric(follow)) or not numeric(values)
                or (video != "-" and not numeric(video, 1, 65536))):
            raise ValueError
        if any(str(int(v)) != v for v in (fade, delay, follow, values, video) if v not in ("OFF", "-")):
            raise ValueError
        last = current
        rows[n] = (fade, delay, follow, values, video, title)
    playing = live[5:]
    if playing != "-" and playing not in rows:
        raise ValueError
    return seq[4:], tracking[9:], playing, rows, name


def tagged_sheet(msg):
    if not msg.isascii() or not msg.isprintable() or "  " in msg or msg.endswith(" "):
        raise ValueError
    head, _, content = msg.partition(" seq=")
    match = re.fullmatch(r"OK SHEET #([1-9][0-9]{0,19})", head)
    body, sep, revision = content.rpartition(" revision=")
    if (not match or int(match[1]) > MAX_REVISION or not sep
            or not re.fullmatch(r"0|[1-9][0-9]{0,19}", revision) or int(revision) > MAX_REVISION):
        raise ValueError
    return (int(match[1]), int(revision), *parse_sheet("OK SHEET seq=" + body))


class Cues:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=14, pady=10)
        self.win.title("GrandFA   /   Feuille de séquence")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.minsize(880, 515)
        self.win.geometry("915x540")
        self.seq, self.live, self.rows = "1", "-", {}
        self.selected = None
        self.closed = False
        self.revision = self.base = self.query = self.pending = self.process = None
        self.confirmed = None
        self.original = ("", "", "OFF")
        self.definition = self.tail = None
        self.stale = False
        self.floor = self.serial = self.updated = 0
        self.last_action = ("", 0)
        self.timer = None
        self.hold_token = self.clock_request = None
        self.clock_time = 0
        self.last_toggle = -1

        top = self.row()
        self.label(top, "Séquence")
        self.number = self.entry(top, "1", 5)
        self.number.bind("<Return>", lambda event: self.open_sequence())
        self.button(top, "Afficher", self.open_sequence)
        self.status = self.label(top, "En attente", GREEN)
        self.tracking = self.label(top, "Tracking", MUTED)
        self.track_on = self.button(top, "Activer", lambda: self.action("TRACKING", "ON"))
        self.track_off = self.button(top, "Couper", lambda: self.action("TRACKING", "OFF"))
        area = tk.Frame(self.win, bg=BG)
        area.pack(expand=True, fill="both", pady=7)
        style = ttk.Style(self.win)
        style.configure("Cues.Treeview", rowheight=28, font=("Helvetica", 13))
        cols = ("cue", "title", "fade", "delay", "follow", "values", "video")
        self.tree = ttk.Treeview(area, columns=cols, show="headings", height=6,
                                 selectmode="browse", style="Cues.Treeview", takefocus=True)
        headings = ("Cue", "Nom", "Fondu · ms", "Délai · ms", "Enchaîner · ms", "Valeurs saisies", "Vidéo")
        for key, title in zip(cols, headings):
            self.tree.heading(key, text=title)
            self.tree.column(key, anchor="w" if key == "title" else "center", width=169 if key == "title" else 102, minwidth=60)
        self.tree.tag_configure("live", foreground=BG, background=GREEN)
        scroll = ttk.Scrollbar(area, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(expand=True, fill="both")
        self.tree.bind("<<TreeviewSelect>>", self.selection)
        self.tree.bind("<Double-1>", lambda _: "break")
        self.tree.bind("<Home>", lambda _: self.endpoint(0))
        self.tree.bind("<End>", lambda _: self.endpoint(-1))
        self.tree.bind("<Escape>", lambda _: self.reset_fields())
        self.tree.bind("<Control-Return>", lambda _: self.action("GO"))
        self.tree.bind("<Control-Right>", lambda _: self.action("NEXT"))
        self.tree.bind("<Control-Left>", lambda _: self.action("BACK"))

        row = self.row()
        self.hold = ttk.Button(row, text="Pause", width=-9, command=self.toggle_hold, state="disabled")
        self.hold.pack(side="left", padx=(0, 4))
        self.rate = SequenceRate(self, row, TTL)
        self.follow_values = ttk.Button(row, text="Suivi…", width=-1, command=lambda: self.action("TRACKVIEW"))
        self.follow_values.pack(side="right", padx=(4, 0))
        self.clock = self.label(row, "Aucune lecture", MUTED)
        self.clock.configure(font=("Helvetica", -13, "bold"), height=2, justify="left", anchor="w")
        transport = self.row()
        self.button(transport, "Repérer le direct", self.locate)
        for name, verb in (("BACK", "BACK"), ("GO sélection", "GO"), ("NEXT", "NEXT")):
            self.button(transport, name, lambda v=verb: self.action(v))
        self.stop = self.button(transport, "STOP S1", lambda: self.action("STOP"))
        self.button(transport, "Parties…", lambda: self.action("PARTS"))
        self.target = self.label(transport, "Aucune sélection", GOLD)
        self.target.configure(font=("Helvetica", -14, "bold"))
        edit = self.row()
        self.label(edit, "Fondu")
        self.fade = self.entry(edit, "", 10)
        self.label(edit, "Délai")
        self.delay = self.entry(edit, "", 10)
        self.times = self.button(edit, "Régler", lambda: self.action("CUE_TIME"))
        self.label(edit, "Suite après")
        self.follow = self.entry(edit, "OFF", 10)
        self.apply_follow = self.button(edit, "Appliquer", lambda: self.action("FOLLOW"))
        guard = self.row()
        self.load = LoadCue(self, guard, TTL)
        self.revert = self.button(guard, "Reprendre la ligne", self.restore)
        self.edit_state = self.label(guard, "Lecture en cours", MUTED)
        self.version = self.label(guard, "", MUTED)
        for label in (self.edit_state, self.version):
            label.configure(font=("Helvetica", -13, "bold"))
        self.notice = self.label(self.row(), "Temps en ms. OFF désactive l’enchaînement. Ctrl + Entrée lance la sélection.", MUTED)
        self.notice.configure(anchor="w", wraplength=785, height=2, justify="left")
        self.poll()

    def row(self):
        frame = tk.Frame(self.win, bg=BG)
        frame.pack(fill="x", pady=3)
        return frame

    def label(self, frame, text, color=INK):
        widget = tk.Label(frame, bg=BG, fg=color, text=text, font=("Helvetica", 13, "bold"))
        widget.pack(side="left", padx=(0, 6))
        return widget

    def entry(self, frame, value, width):
        widget = ttk.Entry(frame, width=width, font=("Helvetica", 13))
        widget.insert(0, value)
        widget.pack(side="left", padx=(0, 6), ipady=4)
        return widget

    def button(self, frame, name, fn):
        item = ttk.Button(frame, text=name, command=fn, width=-1, takefocus=True)
        item.pack(side="left", padx=(0, 4))
        return item

    def clear_clock(self, text="Lecture à confirmer"):
        self.hold_token = self.clock_request = None
        self.clock_time = 0
        self.hold.configure(state="disabled", text="Pause")
        self.clock.configure(text=text, fg=MUTED)
        self.rate.clear(text)

    def request_clock(self):
        now = time.monotonic()
        self.rate.expiry(now)
        if not self.fresh() or self.live == "-":
            self.clear_clock("Aucune lecture" if self.live == "-" else "Feuille périmée")
            return
        if self.clock_time and now - self.clock_time >= 2:
            self.clear_clock("Horloge périmée")
        if self.clock_request and now - self.clock_request[1] < 2:
            return
        tag = next(CLOCK_TAG)
        self.clock_request = (tag, now)
        self.desk.dispatch(f"RATEVIEW {self.seq} {tag} CUES3")

    def receive_clock(self, msg):
        if not self.clock_request:
            return
        tag, sent = self.clock_request
        if msg.split()[2:3] != [f"#{tag}"]:
            return
        legacy = msg.startswith(("OK HOLDVIEW ", "ERR HOLDVIEW "))
        if legacy:
            # A coincident legacy response can describe times, never grant
            # a live control or consume the pending RATEVIEW.
            if self.rate.sample or self.rate.pending:
                return
        else:
            self.clock_request = None
        try:
            if legacy:
                values = clock_view(msg)
            else:
                data = parse_rate_view(msg)
                data.check_after(self.rate.sample)
                values = data.clock()
            _, seq, cue, state, token, elapsed, fade, follow = values
            if (seq != self.seq or cue != self.live or state == "IDLE"
                    or not self.fresh() or not 0 <= time.monotonic()-sent < TTL):
                raise ValueError
        except ValueError:
            if not legacy:
                self.clear_clock("Lecture à vérifier" if msg.startswith("OK ") else "Horloge refusée")
            return
        held = state == "HELD"
        title = "En pause" if held else "Lecture"
        first = f"{title} · S{seq} / cue {cue} · Temps local {seconds(elapsed)}"
        parts = []
        if fade != "0":
            parts.append("Transition " + seconds(fade))
        if follow != "-":
            parts.append("Suite dans " + seconds(follow))
        self.clock.configure(text=first + ("\n" + " · ".join(parts) if parts else ""),
                             fg=GOLD if held else GREEN)
        if legacy:
            return
        self.clock_time = sent
        self.hold_token = (seq, cue, state, token)
        if self.rate.pending or self.rate.sample and self.rate.sample.token != data.token:
            self.load.invalidate()
        self.rate.receive(data)
        self.hold.configure(text="Reprendre" if held else "Pause", state="normal")

    def toggle_hold(self):
        now = time.monotonic()
        if (not self.connected() or not self.hold_token or now - self.last_toggle < .3
                or not self.rate.accepts("pause")):
            return
        seq, cue, state, token = self.hold_token
        if (seq != self.seq or cue != self.live or self.number.get().strip() != seq
                or not self.rate.fresh()):
            self.clear_clock("Vérifier la séquence et sa lecture")
            return
        self.last_toggle = now
        self.load.invalidate()
        self.clear_clock("En attente du moteur")
        mode = "OFF" if state == "HELD" else "ON"
        self.desk.dispatch(f"HOLDSEQ {seq} {mode} {token}")
        self.request_clock()

    def fresh(self):
        return bool(self.process is not None and self.revision is not None and self.updated
                    and 0 <= time.monotonic()-self.updated < TTL)

    def editable(self):
        return (self.fresh() and not self.pending and not self.confirmed and self.floor <= self.revision < MAX_REVISION
                and not self.stale and self.base == self.revision)

    def controls(self):
        selected = self.selected in self.rows
        ready = self.editable()
        for item in (self.times, self.apply_follow):
            item.configure(state="normal" if selected and ready else "disabled")
        for item in (self.track_on, self.track_off):
            item.configure(state="normal" if self.rows and ready else "disabled")
        reset = (self.fresh() and self.revision >= self.floor and not self.pending
                 and not self.confirmed and (selected or self.stale))
        self.revert.configure(state="normal" if reset else "disabled")
        self.version.configure(text="" if self.revision is None else f"Révision {self.revision}")
        if self.pending:
            state = "Attente de l’accusé de modification"
        elif self.revision == MAX_REVISION:
            state = "Révision maximale atteinte"
        elif self.stale:
            state = "Saisie périmée   ·   vérifier la ligne"
        elif self.confirmed or not self.fresh() or self.revision < self.floor:
            state = "Lecture à confirmer"
        else:
            state = "Temps en ms" if selected else "Choisir une ligne à modifier"
        self.edit_state.configure(text=state, fg=MUTED if ready else GOLD)
        self.load.changed()

    def fields(self):
        values = (w.get().strip() for w in (self.fade, self.delay, self.follow))
        return tuple(str(int(v)) if numeric(v) else v.upper() for v in values)

    def dirty(self):
        return self.stale or self.fields() != self.original

    def clear_sheet(self, keep=False):
        # Un retrait extérieur ne doit pas envoyer la frappe en cours à la
        # ligne qui prend sa place. Le texte ancien reste consultable.
        keep = keep and self.dirty()
        self.clear_clock()
        self.updated = 0
        self.query = self.revision = self.definition = self.tail = self.confirmed = None
        self.selected, self.rows, self.live = None, {}, "-"
        self.tree.delete(*self.tree.get_children())
        if keep:
            self.stale = True
        else:
            self.load_fields()
            self.target.configure(text="Aucune sélection")
        set_title(self.win, f"GrandFA   /   Feuille de séquence {self.seq}")
        self.status.configure(text=f"S{self.seq}   En attente", fg=GOLD)
        self.tracking.configure(text="Tracking")
        self.controls()

    def connected(self):
        if self.closed or getattr(self.desk, "closing", False):
            return False
        proc = getattr(self.desk, "proc", None)
        try:
            if proc is not None and proc.poll() is not None:
                proc = None
        except (OSError, ValueError):
            proc = None
        if proc is not self.process:
            changed = self.process is not None or self.revision is not None
            self.process, self.pending, self.floor = proc, None, 0
            self.clear_sheet(keep=True)
            if changed:
                self.notice.configure(text="Liaison interrompue ou remplacée. Vérifier le spectacle et la dernière modification.", fg=GOLD)
        return proc is not None

    def open_sequence(self):
        value = self.number.get().strip()
        if not numeric(value, 1, 65535):
            self.notice.configure(text="Saisir une séquence entre 1 et 65 535.", fg=GOLD)
            return
        seq = str(int(value))
        self.number.delete(0, "end")
        self.number.insert(0, seq)
        if seq != self.seq:
            self.seq = seq
            self.stop.configure(text=f"STOP S{seq}")
            self.clear_sheet()
        self.tree.focus_set()
        self.request(force=True)

    def request(self, force=False):
        if not self.connected():
            return
        now = time.monotonic()
        if force or not self.query or now - self.query[1] >= TTL:
            tag = next(TAGS)
            self.query = (tag, now)
            self.desk.dispatch(f"SHEET {self.seq} {tag} CUES3")

    def poll(self):
        if self.closed or getattr(self.desk, "closing", False):
            return
        if self.connected():
            if self.pending and time.monotonic()-self.pending.sent >= TTL:
                self.failure("Accusé absent. Vérifier la ligne avant de reprendre.")
            if self.updated and not self.fresh():
                self.status.configure(text=f"S{self.seq}   Réponse périmée", fg=GOLD)
            self.request()
            self.request_clock()
            self.load.tick()
        else:
            self.status.configure(text=f"S{self.seq}   Hors connexion", fg=GOLD)
        self.controls()
        self.timer = self.win.after(500, self.poll)

    def selection(self, event=None):
        selected = self.tree.selection()
        new = selected[0] if selected else None
        if new == self.selected:
            return
        self.selected = new
        self.target.configure(text=f"S{self.seq} / Cue {new}" if new else "Aucune sélection")
        self.load_fields()
        self.controls()

    def load_fields(self):
        self.serial += 1
        self.stale, self.base = False, self.revision
        self.original = self.rows.get(self.selected, ("", "", "OFF"))[:3]
        for field, value in zip((self.fade, self.delay, self.follow), self.original):
            field.delete(0, "end")
            field.insert(0, value)

    def restore(self):
        if (not self.connected() or not self.fresh() or self.pending or self.confirmed
                or self.revision < self.floor):
            return
        self.selection()
        self.load_fields()
        if self.selected is None:
            self.target.configure(text="Aucune sélection")
        self.controls()
        self.notice.configure(text="Champs rétablis depuis la feuille affichée. Aucun ordre envoyé.", fg=MUTED)

    def endpoint(self, index):
        children = self.tree.get_children()
        if children:
            n = children[index]
            self.tree.focus(n)
            self.tree.selection_set(n)
            self.tree.see(n)
            self.selection()
        return "break"

    def reset_fields(self):
        self.tree.selection_remove(*self.tree.selection())
        self.selection()
        self.load_fields()
        self.target.configure(text="Aucune sélection")
        self.controls()
        return "break"

    def locate(self):
        if self.live in self.rows:
            self.tree.selection_set(self.live)
            self.tree.focus(self.live)
            self.tree.see(self.live)
            self.tree.focus_set()
            self.selection()

    def action(self, verb, value=None):
        if self.closed:
            return "break"
        if verb == "STOP":
            self.load.invalidate()
            self.clear_clock()
            self.last_action = ("", 0)
            self.desk.dispatch(f"STOP {self.seq}")
            return "break"
        if self.number.get().strip() != self.seq:
            self.notice.configure(text="Afficher d’abord la séquence demandée.", fg=GOLD)
            return "break"
        if not self.connected() or not self.fresh() or not self.rows:
            self.notice.configure(text="Aucune feuille récente à piloter.", fg=GOLD)
            return "break"
        self.selection()
        if verb in ("GO", "CUE_TIME", "FOLLOW", "PARTS", "TRACKVIEW"):
            if self.selected not in self.rows:
                self.notice.configure(text="Sélectionner une cue dans la feuille.", fg=GOLD)
                return "break"
            if verb == "PARTS":
                self.desk.open_parts()
                self.desk.parts.open_address(int(self.seq), cue_number.parse_wire(self.selected))
                return "break"
            if verb == "TRACKVIEW":
                self.desk.open_tracking(int(self.seq), cue_number.parse_wire(self.selected))
                return "break"
        if verb in ("CUE_TIME", "FOLLOW", "TRACKING"):
            self.submit(verb, value)
            return "break"
        if verb not in ("GO", "NEXT", "BACK"):
            return "break"
        cmd = f"GO {self.seq}:{self.selected}" if verb == "GO" else f"{verb} {self.seq}"
        self.issue(cmd)
        return "break"

    def issue(self, cmd, expected=None):
        now = time.monotonic()
        previous, issued = self.last_action
        if cmd == previous and now - issued < .3:
            return
        self.last_action = (cmd, now)
        self.notice.configure(text=f"Commande envoyée   /   {cmd}", fg=MUTED)
        if expected is not None:
            tag = next(TAGS)
            self.pending = Edit(tag, now, self.revision, self.serial, cmd, expected)
            self.controls()
            self.desk.dispatch(f"PARTEDIT {self.revision} {tag} {cmd}")
        else:
            self.load.invalidate()
            self.clear_clock()
            self.desk.dispatch(cmd)

    def submit(self, verb, value):
        if not self.editable():
            self.notice.configure(text="Attendre une feuille récente puis vérifier la ligne et sa révision.", fg=GOLD)
            return
        fade, delay, after = self.fields()
        address = f"{self.seq}:{self.selected}"
        if verb == "CUE_TIME":
            if not numeric(fade) or not numeric(delay):
                self.notice.configure(text="Fondu et délai en millisecondes entières positives ou nulles.", fg=GOLD)
                return
            fade, delay = str(int(fade)), str(int(delay))
            self.issue(f"CUE_TIME {address} {fade} {delay}", (fade, delay, self.original[2]))
        elif verb == "FOLLOW":
            if after.upper() != "OFF" and not numeric(after):
                self.notice.configure(text="Saisir OFF ou une durée entière en millisecondes.", fg=GOLD)
                return
            after = "OFF" if after.upper() == "OFF" else str(int(after))
            self.issue(f"FOLLOW {address} {after}", (*self.original[:2], after))
        elif verb == "TRACKING" and value in ("ON", "OFF"):
            self.issue(f"TRACKING {self.seq} {value}", self.original)

    def failure(self, text):
        if self.pending and self.pending.serial == self.serial:
            self.stale = True
        self.pending = self.query = self.confirmed = None
        self.updated = 0
        self.notice.configure(text=text, fg=GOLD)
        self.controls()
        self.request()

    def receipt(self, msg):
        edit = self.pending
        if edit is None:
            return
        tag = f"#{edit.tag}"
        if msg.startswith(f"ERR PARTEDIT {tag} "):
            self.failure("Modification refusée. " + msg.split(" ", 3)[3][:95])
            return
        if not msg.endswith(" "+tag):
            return
        revision = edit.revision + 1
        if msg.startswith("ERR commande appliquée "):
            self.failure("Modification appliquée mais sauvegarde automatique suspendue. Vérifier la sauvegarde.")
        elif (msg != f"OK {edit.command} revision={revision} {tag}"
              or not 0 <= time.monotonic()-edit.sent < TTL):
            self.failure("Accusé tardif ou incohérent. Vérifier la dernière modification.")
        else:
            self.pending = None
            self.floor = max(self.floor, revision)
            self.confirmed = edit
            self.notice.configure(text=f"Modification acceptée   /   {edit.command}", fg=GREEN)
            self.controls()
            self.request(force=True)

    def receive(self, msg):
        if self.closed:
            return False
        if msg.startswith(("OK LOADCUE ", "ERR LOADCUE ")):
            self.load.receive(msg)
            return True
        if msg.startswith(("OK RATESEQ ", "ERR RATESEQ ")):
            if self.connected():
                if msg.startswith(f"OK RATESEQ seq={self.seq} "):
                    self.load.invalidate()
                self.rate.acknowledge(msg)
            return False
        if msg.startswith(("OK RATEVIEW ", "ERR RATEVIEW ", "OK HOLDVIEW ", "ERR HOLDVIEW ")):
            if self.connected():
                self.receive_clock(msg)
            return True
        if msg.startswith(("OK SHEET ", "ERR SHEET ")):
            if self.connected():
                self.read_sheet(msg)
            return True
        if msg.startswith(("ERR PARTEDIT #", "OK CUE_TIME ", "OK FOLLOW ", "OK TRACKING ", "ERR commande appliquée ")):
            if self.connected():
                self.receipt(msg)
            return msg.startswith("ERR PARTEDIT #")
        if msg in ("OK RELEASE", "OK STOP ALL"):
            self.load.reset("Préparation libérée par le moteur.")
        if msg.startswith(("OK LOAD ", "OK RESTORE ", "OK RESUME ", "OK RECOVER ", "OK STANDBY ")):
            self.load.reset("Spectacle remplacé. Vérifier la nouvelle feuille.")
            self.pending = None
            self.clear_sheet(keep=True)
        elif msg.startswith(("OK UNDO", "OK REDO", "OK MOVECUE ", "OK DELETECUE ", "OK COPYCUE ")):
            self.clear_clock()
            self.query = None
            self.updated = 0
            self.stale = self.dirty()
            self.controls()
        elif msg.startswith(("OK GO ", "OK NEXT ", "OK BACK ", "OK STOP", "OK HOLDSEQ ")):
            words = msg.split()
            if words[1] == "HOLDSEQ":
                affects = self.rate.sample and words[2:3] == [f"seq={self.seq}"]
            else:
                target = words[2] if len(words) >= 3 else "1"
                if words[1] == "GO":
                    target = target.partition(":")[0] if ":" in target else "1"
                affects = target in (self.seq, "ALL")
            if affects:
                self.load.invalidate()
                self.clear_clock("Nouvelle lecture à vérifier")
        return False

    def read_sheet(self, msg):
        if not self.query:
            return
        tag, sent = self.query
        if not msg.startswith((f"OK SHEET #{tag} ", f"ERR SHEET #{tag} ")):
            return
        self.query = None
        try:
            # Même texte intégral après live= (nom, lignes ET révision).
            # Ne pas redécoder des milliers de noms deux fois par seconde.
            fields = msg.split(" ", 6)
            if (self.tail is not None and len(fields) == 7 and fields[0] == "OK"
                    and fields[3] == f"seq={self.seq}" and fields[4] == f"tracking={self.definition[0]}"
                    and fields[5].startswith("live=") and fields[6] == self.tail):
                revision, seq, (tracking, name), rows = self.revision, self.seq, self.definition, self.rows
                live = fields[5][5:]
                if live != "-" and live not in rows:
                    raise ValueError
            else:
                _, revision, seq, tracking, live, rows, name = tagged_sheet(msg)
            if (seq != self.seq or revision < self.floor or not 0 <= time.monotonic()-sent < TTL
                    or revision == self.revision and (self.definition != (tracking, name) or self.rows != rows)):
                raise ValueError
        except ValueError:
            self.updated = 0
            self.clear_clock()
            self.status.configure(text="Feuille illisible ou périmée", fg=GOLD)
            if msg.startswith("ERR SHEET "):
                self.notice.configure(text="Lecture refusée. " + msg.split(" ", 3)[3][:95], fg=GOLD)
            self.controls()
            return
        edit, self.confirmed = self.confirmed, None
        if edit and self.serial == edit.serial and revision == edit.revision + 1 and not self.stale:
            # Vérifier la relecture exacte. La seconde saisie peut avoir
            # changé pendant l'envoi, elle reste locale sur la nouvelle base.
            current = rows.get(self.selected, ("", "", "OFF"))[:3]
            if (current != edit.expected
                    or edit.command.startswith("TRACKING ") and tracking != edit.command.split()[2]):
                self.stale = True
                self.notice.configure(text="La relecture diffère de la modification acceptée. Vérifier la ligne.", fg=GOLD)
            else:
                self.base, self.original = revision, edit.expected
        self.revision = self.floor = revision
        self.definition = tracking, name
        self.tail = fields[6] if len(fields) == 7 else None
        self.updated = sent
        set_title(self.win, f"GrandFA   /   Feuille de séquence {seq}" + ("   /   " + name if name else ""))
        self.tracking.configure(text="Tracking " + tracking)
        state = ("À l’arrêt" if rows else "Vide") if live == "-" else f"Cue {live}"
        self.status.configure(text=f"S{seq}   /   {state}", fg=GREEN if live != "-" else MUTED)
        if live != self.live:
            self.clear_clock("Aucune lecture" if live == "-" else "Lecture à confirmer")
        old_rows, old_live = self.rows, self.live
        self.live, self.rows = live, rows
        if self.selected not in rows and self.selected is not None:
            if self.dirty():
                self.stale = True
                self.target.configure(text=f"S{seq} / Cue {self.selected}\nretirée")
            self.selected = None
            if not self.stale:
                self.target.configure(text="Aucune sélection")
                self.load_fields()
        if not self.pending or self.pending.serial != self.serial:
            current = rows.get(self.selected, ("", "", "OFF"))[:3]
            if self.dirty():
                if self.base != revision or current != self.original:
                    self.stale = True
            elif current != self.original:
                self.load_fields()
            else:
                self.base = revision
        self.controls()
        if old_rows == rows:
            if old_live == live:
                return
            updates = (("end", n, rows[n]) for n in (old_live, live) if n in rows)
        else:
            for iid in self.tree.get_children():
                if iid not in rows:
                    self.tree.delete(iid)
            updates = ((i, n, fields) for i, (n, fields) in enumerate(rows.items())
                       if old_rows.get(n) != fields or (n == live) != (n == old_live))
        for index, n, fields in updates:
            fade, delay, follow, values, video, title = fields
            active = n == live
            cells = (("▶  " if active else "") + n, title, fade, delay,
                     "Manuel" if follow == "OFF" else follow, values, "—" if video == "-" else video)
            args = dict(values=cells, tags=("live",) if active else ())
            if self.tree.exists(n):
                self.tree.item(n, **args)
            else:
                self.tree.insert("", index, iid=n, **args)
        self.selection()
        if old_live != live and live in rows and self.selected is None:
            self.tree.see(live)

    def close(self):
        if self.closed:
            return
        self.load.shutdown()
        self.closed = True
        self.rate.close()
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.pending = self.query = self.confirmed = self.clock_request = None
        if self.desk.cues is self:
            self.desk.cues = None
        self.win.destroy()
