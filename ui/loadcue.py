"""Préparation volatile d’une seule cue. Le moteur reste maître de sa validité."""
from dataclasses import dataclass
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import surface_cue_number as cue_number
    from .gridview import BG, PANEL, INK, DIM as MUTED, LIVE as GREEN, GOLD
else:
    import surface_cue_number as cue_number
    from gridview import BG, PANEL, INK, DIM as MUTED, LIVE as GREEN, GOLD

MAX = 2**64 - 1
TAGS = count(1)
REPLY = re.compile(
    r"OK LOADCUE #([0-9]{1,20}) (VIEW|PREP|FIRE|CANCEL) "
    r"seq=([0-9]{1,5}) live=(-|[0-9.]{1,8}) state=(IDLE|RUNNING|HELD) "
    r"guard=([0-9]{1,20}) target=(-|[0-9]{1,5}:[0-9.]{1,8}) "
    r"ticket=([0-9]{1,20}) revision=([0-9]{1,20})"
)


@dataclass(frozen=True)
class Snapshot:
    tag: int
    op: str
    seq: str
    live: str
    state: str
    guard: int
    target: str
    revision: int

    @property
    def key(self):
        return (self.revision, self.target, self.guard) if self.target != "-" else None


def parse_loadcue(line):
    match = REPLY.fullmatch(line)
    if not match:
        raise ValueError
    tag, op, seq, live, state, guard, target, ticket, rev = match.groups()
    for raw in (tag, seq, guard, ticket, rev):
        if str(int(raw)) != raw or int(raw) > MAX:
            raise ValueError
    if not 1 <= int(seq) <= 65535:
        raise ValueError
    if live != "-":
        cue_number.parse_wire(live)
    if target != "-":
        cue_number.parse_address(target)
    if (tag == "0" or guard == "0" or (state == "IDLE") != (live == "-")
            or ticket != ("0" if target == "-" else guard)
            or op == "PREP" and not target.startswith(seq + ":")
            or op in ("FIRE", "CANCEL") and target != "-"
            or op == "FIRE" and state != "RUNNING"):
        raise ValueError
    return Snapshot(int(tag), op, seq, live, state, int(guard), target, int(rev))


def route_loadcue(desk, line):
    """Séparer LOADCUE de LOAD. Informer les autres vues du départ sans le réémettre."""
    if desk.cues is not None:
        desk.cues.receive(line)
    if line.startswith("ERR "):
        if " lecture appliquée" in line:
            desk.note("ERR Cue préparée · départ effectué, vérifier la liaison vidéo.")
        else:
            desk.note("ERR Préparation de cue · vérifier le relevé.")
        return
    try:
        event = parse_loadcue(line)
    except ValueError:
        return
    if event.op == "FIRE":
        return f"OK GO {event.seq}:{event.live}"
    if event.op in ("PREP", "CANCEL"):
        desk.note("Cue préparée   ·   " + event.target if event.op == "PREP"
                  else "Préparation abandonnée")


@dataclass(frozen=True)
class Request:
    tag: int
    op: str
    sent: float
    seq: str
    revision: int
    key: tuple | None = None
    before: tuple | None = None

    def matches(self, reply):
        if (reply.tag, reply.op, reply.seq, reply.revision) != (
                self.tag, self.op, self.seq, self.revision):
            return False
        if self.op == "VIEW":
            return True
        if self.op == "PREP":
            return reply.key == self.key and (reply.live, reply.state) == self.before
        return reply.guard > self.key[2] and (
            self.op == "CANCEL" or self.key[1] == f"{reply.seq}:{reply.live}")


class LoadCue:
    """Une consultation à la fois. Aucune réponse ne provoque de départ."""
    def __init__(self, sheet, row, ttl):
        self.sheet, self.ttl = sheet, ttl
        self.win = self.process = self.sample = self.pending = self.owned = None
        self.trusted = self.watching = False
        self.since = self.floor = 0
        self.presses = {}
        self.message = ""
        self.button = ttk.Button(row, text="Préparation…", width=-1, command=self.open)
        self.button.pack(side="right")

    def note(self, text):
        self.message = text
        if self.win:
            self.notice.configure(text=text)

    def reset(self, message):
        """Révocation du contexte. Ne jamais adresser l’ancien ticket au nouveau processus."""
        self.sample = self.pending = self.owned = None
        self.trusted = self.watching = False
        self.note(message)
        self.render()

    def uncertain(self, text):
        self.pending = self.sample = None
        self.trusted = False
        self.note(text)
        self.render()

    def changed(self):
        # Rappelé pour la sélection, les éditions, le remplacement du moteur
        # et chaque nouvelle feuille. Ne lance aucune commande.
        s = self.sheet
        if self.process is not s.process:
            active = self.win or self.watching
            self.process = s.process
            self.floor = 0
            self.reset("Liaison modifiée. Vérifier la séquence et la préparation." if active else "")
        if not (self.win or self.watching):
            return
        if self.pending and self.pending.op == "VIEW" and self.pending.seq != s.seq:
            self.pending = None
        if self.trusted and not 0 <= time.monotonic()-self.since < self.ttl:
            self.trusted = False
            self.note("Préparation à vérifier. Abandonner puis préparer à nouveau.")
        a = self.sample
        if a and (a.seq != s.seq or a.revision != s.revision or a.live != s.live
                  or not s.fresh() or not 0 <= time.monotonic()-self.since < self.ttl):
            self.sample = None
            if a.seq == s.seq:
                self.trusted = False
            self.note("Lecture modifiée ou périmée. Vérifier la préparation.")
        self.render()

    def invalidate(self):
        """Un geste de conduite local précède la prochaine interrogation."""
        if self.win or self.watching:
            self.sample = None
            if self.pending and self.pending.op == "VIEW":
                self.pending = None
            self.render()

    def tick(self):
        s = self.sheet
        if s.closed or not (self.win or self.watching):
            return
        self.changed()
        now = time.monotonic()
        if self.pending:
            if 0 <= now-self.pending.sent < self.ttl:
                return
            self.uncertain("Réponse absente. Vérifier le direct. Aucun ordre ne sera répété.")
        if not s.connected() or not s.fresh() or s.pending or s.confirmed:
            return
        tag = next(TAGS)
        self.pending = Request(tag, "VIEW", now, s.seq, s.revision)
        s.desk.dispatch(f"LOADCUE VIEW {tag} {s.seq} CUES3")

    def aligned(self):
        s, a = self.sheet, self.sample
        return bool(a and s.fresh() and s.process is self.process is getattr(s.desk, "proc", None)
                    and a.seq == s.seq and a.live == s.live and a.revision == s.revision
                    and s.revision >= s.floor and not s.closed and not s.pending and not s.confirmed
                    and 0 <= time.monotonic()-self.since < self.ttl)

    def intent(self, op):
        """Figer la cible au premier appui et la comparer à nouveau au relâchement."""
        if not self.win or not self.aligned() or self.pending and self.pending.op != "VIEW":
            return None
        s, a = self.sheet, self.sample
        if op == "CANCEL":
            return a.key
        if (s.number.get().strip() != s.seq or s.stale or
                (a.live != "-" and (not s.rate.fresh() or a.state != s.rate.sample.state))):
            return None
        if op == "PREP" and not a.key and s.selected in s.rows and not s.dirty():
            return a.revision, f"{a.seq}:{s.selected}", a.guard
        if (op == "FIRE" and self.trusted and self.owned and a.key == self.owned
                and a.target.startswith(s.seq + ":") and a.target.split(":")[1] in s.rows):
            return a.key
        return None

    def press(self, op):
        self.presses[op] = self.process, self.intent(op), time.monotonic()

    def command(self, op):
        s = self.sheet
        gesture = self.presses.pop(op, None)
        if not self.win or not s.connected():
            return
        s.selection()
        key = self.intent(op)
        now = time.monotonic()
        if (not key or gesture and (gesture[0] is not self.process or gesture[1] != key
                                    or not 0 <= now-gesture[2] < self.ttl)):
            self.note("Geste périmé. Vérifier la cible affichée.")
            self.render()
            return
        revision, target, token = key
        tag = next(TAGS)
        self.pending = Request(tag, op, now, target.split(":")[0], revision, key,
                               (self.sample.live, self.sample.state))
        # Une éventuelle VIEW en vol est désormais dépassée. Seul le nouvel
        # accusé identifié pourra être pris en compte, même après un double clic.
        self.sample = self.owned = None
        self.trusted = False
        self.watching = True
        if op == "FIRE":
            s.clear_clock("Départ à confirmer")
        self.note({"PREP": "Préparation", "FIRE": "Départ demandé", "CANCEL": "Abandon demandé"}[op]
                  + f"   ·   {target}   ·   attente du moteur")
        self.render()
        s.desk.dispatch(f"LOADCUE {op} {tag} {revision} {target} {token}")

    def receive(self, line):
        s, req = self.sheet, self.pending
        if not req or line.split(maxsplit=3)[2:3] != [f"#{req.tag}"] or not s.connected():
            return
        if req is not self.pending or self.process is not s.process:
            return
        self.pending = None
        if not 0 <= time.monotonic()-req.sent < self.ttl:
            self.uncertain("Réponse tardive. Vérifier le direct avant toute nouvelle demande.")
            return
        if line.startswith("ERR "):
            text = line.split(" ", 3)[-1]
            label = "Départ effectué. " if text.startswith("lecture appliquée") else "Refus. "
            self.uncertain(label + text[:112])
            if req.op != "VIEW":
                s.request(force=True)
            return
        try:
            a = parse_loadcue(line)
            if a.guard < self.floor or not req.matches(a):
                raise ValueError
            if req.op == "VIEW":
                if (a.seq != s.seq or a.live != s.live or a.revision != s.revision or not s.fresh()
                        or a.target.startswith(s.seq + ":") and a.target.split(":")[1] not in s.rows):
                    raise ValueError
        except ValueError:
            self.uncertain("Relevés discordants. Vérifier la séquence et la révision.")
            return
        self.floor = a.guard
        if req.op == "VIEW":
            if self.trusted and not 0 <= time.monotonic()-self.since < self.ttl:
                self.trusted = False
                self.note("Contrôle interrompu. Abandonner puis préparer à nouveau.")
            if self.owned and self.owned != a.key:
                self.owned = None
                self.trusted = False
                self.note("La préparation précédente n’est plus disponible.")
            self.sample, self.since = a, req.sent
            self.watching = a.key is not None
            if self.trusted and a.key == self.owned and a.target.startswith(a.seq + ":"):
                self.note("Cible vérifiée. GO lance la cue indiquée en jaune.")
        elif req.op == "PREP":
            # Le départ reste désactivé jusqu’à une VIEW indépendante du PREP.
            self.owned = a.key
            self.since = req.sent
            self.trusted = (a.seq == s.seq and a.revision == s.revision and a.live == s.live
                            and s.fresh() and not s.pending and not s.confirmed)
            self.note(f"Préparation reçue pour {a.target}. Vérification en cours.")
        else:
            address = req.key[1]
            self.note(f"Départ confirmé   ·   {address}" if req.op == "FIRE"
                      else f"Préparation abandonnée   ·   {address}")
            if req.op == "FIRE":
                s.request(force=True)
        self.render()

    def open(self):
        if self.win:
            self.win.lift()
            return self.win
        s = self.sheet
        if s.closed:
            return
        self.win = win = tk.Toplevel(s.win, bg=BG, padx=16, pady=12)
        win.title("GrandFA   /   Préparation de cue")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _: self.close())

        def label(parent, text="", size=14, color=INK, height=1, bold=False):
            field = tk.Label(parent, text=text, font=("Helvetica", -size, "bold" if bold else "normal"),
                             bg=parent["bg"], fg=color, anchor="w", justify="left",
                             width=1, height=height, wraplength=498)
            field.pack(fill="x", pady=2)
            return field

        def command(parent, action, name):
            item = ttk.Button(parent, text=name, width=-1, state="disabled",
                              command=lambda: self.command(action))
            for event in ("<ButtonPress-1>", "<KeyPress-space>"):
                item.bind(event, lambda _e: self.press(action), add="+")
            return item

        def card():
            frame = tk.Frame(win, bg=PANEL, padx=12, pady=7)
            frame.pack(fill="x", pady=6)
            return frame

        header = tk.Frame(win, bg=BG)
        header.pack(fill="x")
        ttk.Button(header, text="Fermer", width=-1, command=self.close).pack(side="right", ipady=4)
        self.direct = label(header, size=17, color=GREEN, bold=True)
        self.direct.pack_configure(side="left", expand=True, fill="both")
        first = card()
        label(first, "SÉLECTION   /   Préparer sans départ", 13, MUTED, bold=True)
        self.selected = label(first, size=17, bold=True)
        row = tk.Frame(first, bg=PANEL)
        row.pack(fill="x", pady=(2, 0))
        self.prepare = command(row, "PREP", "Préparer")
        self.prepare.pack(side="right", ipady=6)
        self.explain = label(row, size=13, color=MUTED, height=2)
        self.explain.configure(wraplength=335)
        self.explain.pack_configure(side="left", expand=True, fill="both")

        second = card()
        label(second, "CUE EN ATTENTE   /   Cible indépendante de la sélection", 13, GOLD, bold=True)
        self.ready = label(second, size=21, color=GOLD, bold=True)
        self.detail = label(second, size=14, height=2)
        actions = tk.Frame(second, bg=PANEL)
        actions.pack(fill="x", pady=(4, 2))
        self.cancel = command(actions, "CANCEL", "Abandonner")
        self.cancel.pack(side="right", fill="x", ipady=7)
        self.fire = command(actions, "FIRE", "GO préparée")
        self.fire.pack(side="left", ipady=7, padx=(0, 25), expand=True, fill="x")
        label(win, "GO préparée agit sur le direct et peut déclencher la vidéo ou le MIDI.\n"
                   "Fermer le panneau conserve la préparation dans la feuille.", 13, MUTED, height=2)
        self.notice = label(win, size=14, height=2)
        win.minsize(552, 400)
        self.sample = None
        self.render()
        self.tick()
        win.update_idletasks()
        if self.win is win:
            win.minsize(max(552, win.winfo_reqwidth()), win.winfo_reqheight())
        return self.win

    def render(self):
        s, a = self.sheet, self.sample if self.aligned() else None
        armed = bool(a and a.key and a.key == self.owned and self.trusted)
        if a and a.key:
            self.button.configure(text=("Prête " if armed else "Vérifier ") + a.target + "…")
        else:
            self.button.configure(text="À vérifier…" if self.watching else "Préparation…")
        if not self.win:
            return
        direct = "Lecture à vérifier"
        if a:
            direct = "À l’arrêt" if a.live == "-" else (
                ("Pause" if a.state == "HELD" else "Direct") + f"   ·   Cue {a.live}")
        self.direct.configure(text=f"S{s.seq}   /   {direct}", fg=GREEN if a else MUTED)
        current = s.rows.get(s.selected)
        display = f"{s.seq}:{s.selected}   {current[5]}" if current else "Aucune ligne sélectionnée"
        self.caption(self.selected, display)
        if not self.process:
            hint = "Moteur indisponible."
        elif s.number.get().strip() != s.seq:
            hint = "Afficher la séquence demandée dans la feuille."
        elif not a:
            hint = "Vérification du relevé…"
        elif a.key:
            hint = "Abandonner la préparation avant d’en créer une autre."
        elif not current:
            hint = "Choisir une ligne dans la feuille."
        elif s.dirty():
            hint = "Appliquer les temps ou reprendre la ligne."
        elif not self.intent("PREP"):
            hint = "Vérifier la lecture dans la feuille."
        else:
            hint = f"Fondu {current[0]} ms   ·   délai {current[1]} ms\nRévision {s.revision}"
        self.explain.configure(text=hint)
        goal = a.target if a and a.key else None
        caption = "Aucune préparation" if a else "Vérification…"
        detail = "Seul un clic sur GO préparée lance cette cible."
        if goal:
            seq, cue = goal.split(":")
            row = s.rows.get(cue) if seq == s.seq else None
            caption = goal + ("   " + row[5] if row else "")
            if not armed:
                detail = "Préparation non confirmée ici. Abandonner puis préparer à nouveau pour lancer."
            elif row is None:
                detail = f"Afficher la séquence {seq} dans la feuille pour lancer cette cue."
            elif self.intent("FIRE"):
                fade, delay, after, _, video, _ = row
                follow = "Manuel" if after == "OFF" else f"Suite après {after} ms"
                link = "" if video == "-" else f"   ·   Vidéo {video}"
                detail = f"Fondu {fade} ms   ·   délai {delay} ms\n{follow}{link}"
            else:
                detail = "Vérifier la feuille et la lecture avant le départ."
        self.caption(self.ready, caption)
        self.ready.configure(fg=GOLD if goal else MUTED)
        self.detail.configure(text=detail)
        self.fire.configure(text=f"GO   {goal}" if goal else "GO préparée")
        self.cancel.configure(text=f"Abandonner {goal}" if goal else "Abandonner")
        for op, button in (("PREP", self.prepare), ("FIRE", self.fire), ("CANCEL", self.cancel)):
            button.configure(state="normal" if self.intent(op) else "disabled")
        self.notice.configure(text=self.message)

    @staticmethod
    def caption(label, text):
        # Conserver l’adresse, même avec un nom de 80 octets en caractères larges.
        def fits(value):
            return int(label.tk.call("font", "measure", label["font"], value)) <= 478
        if not fits(text):
            left, right = 0, len(text)
            while left + 1 < right:
                n = (left + right) // 2
                if fits(text[:n] + "…"):
                    left = n
                else:
                    right = n
            text = text[:left] + "…"
        label.configure(text=text)

    def close(self):
        if not self.win:
            return
        if not self.watching:
            self.pending = self.sample = None
        self.win.destroy()
        self.win = self.direct = self.selected = self.explain = self.ready = None
        self.detail = self.notice = self.prepare = self.fire = self.cancel = None
        self.presses.clear()

    def shutdown(self):
        """Fermeture de la feuille. Un seul retrait ciblé, jamais après remplacement du moteur."""
        self.close()
        process, key = self.process, self.owned
        if self.pending and self.pending.op == "PREP":
            key = self.pending.key
        self.reset("")
        if key and process is not None and self.sheet.connected() and process is self.sheet.process:
            revision, target, token = key
            self.sheet.desk.dispatch(f"LOADCUE CANCEL {next(TAGS)} {revision} {target} {token}")
