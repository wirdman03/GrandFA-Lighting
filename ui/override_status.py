"""Visible reminder for active holds, including after the tool is closed."""
from itertools import count
import time

if __package__:
    from .gridview import edited
    from .overrides import BOUND, parse_override
else:
    from gridview import edited
    from overrides import BOUND, parse_override


TAGS = count(BOUND)


class Indicator:
    def __init__(self, desk, action, stop):
        self.desk, self.action, self.stop = desk, action, stop
        self.stop.pack_forget()
        self.state = self.session = None
        self.unknown = False
        self.pending = {}
        self.typed = False
        self.poll = self.end = None
        self.last = None

    def _paint(self, now):
        if self.unknown:
            words = ["À vérifier"]
        else:
            words = []
            if self.state and self.state.parked:
                n = len(self.state.parked)
                words.append(f"{n} maintien" + ("s" if n > 1 else ""))
            if self.state and self.state.active:
                remaining = max(0, self.end-now)
                words.append(f"≈ {remaining:.1f} s" if remaining > 0 else "Fin à vérifier")
        show = bool(self.unknown or self.state and self.state.active)
        style = tuple(words), show, self.unknown
        if style == self.last:
            return
        self.last = style
        text = " · ".join(words) if words else "Repérage…"
        color = "#ff8d8f" if self.unknown else "#ffcb78" if words else "#324751"
        self.action.configure(text=text, bg=color, highlightbackground=color,
                              fg="#101519" if words else "#f0f6f4")
        if show:
            self.stop.pack(side="left", padx=(0,4))
        else:
            self.stop.pack_forget()

    def _attach(self):
        if self.session is not self.desk.proc:
            if self.session is not None:
                self.unknown = True
            self.session = self.desk.proc
            self.state = self.end = self.poll = None
            self.pending.clear()

    def sent(self, fields):
        self._attach()
        tag = fields[1] if len(fields) > 1 else ""
        now = time.monotonic()
        if fields[2:] != ["VIEW"]:
            self.unknown = True
            self._paint(now)
        if tag.isascii() and tag.isdecimal() and len(tag) <= 20:
            self.pending[tag] = now, fields[2:] == ["VIEW"], self.typed
            if self.typed:
                self.desk.note("> " + " ".join(fields))
        while len(self.pending) > 32:
            self.pending.pop(next(iter(self.pending)))

    def request(self, op):
        assert op in ("OFF","VIEW")
        tag = next(TAGS)
        if tag >= 2*BOUND:
            self.desk.note("ERR Relire les maintiens depuis la fenêtre de repérage.")
            return
        self.desk.dispatch(f"OVERRIDE {tag} {op}")

    def notice(self, line):
        """Observe ordinary edits and own the status of the local transient layer."""
        if not line.startswith(("OK OVERRIDE ", "ERR OVERRIDE ")):
            if self.state and (self.state.parked or self.state.active) and (
                    line in ("OK RELEASE","OK STOP ALL") or line.startswith("ERR commande appliquée")
                    or edited(line.split())):
                self.unknown = True
                # One bounded read even when the tool is closed. A change of
                # selection or a cold rebuild may have cleared these values.
                age = time.monotonic()+.1
                self.poll = age if self.poll is None else min(age,self.poll)
            return False
        self._attach()
        now = time.monotonic()
        key = line.split(" ", 3)[2].removeprefix("#")
        sent, reading, typed = self.pending.pop(key, (None, False, False))
        if line.startswith("ERR "):
            self.desk.note(line)
            if self.unknown and not reading:
                self.poll = now+.5
        else:
            try:
                state = parse_override(line)
                if sent is None or now-sent >= 3:
                    raise ValueError("Relevé hors délai ou non demandé.")
                if self.state and (state.revision,state.generation) < (self.state.revision,self.state.generation):
                    raise ValueError("Réponse de repérage périmée.")
            except ValueError as exc:
                self.unknown = True
                self.desk.note(f"ERR {exc} Relire les maintiens.")
            else:
                if typed:
                    self.desk.note(line)
                    tool = self.desk.overrides
                    if tool is not None and not reading and not tool.stale:
                        tool.fail("Commande saisie au pupitre. Relire les niveaux.")
                self.unknown = any(not read for _,read,_ in self.pending.values())
                self.state = state
                self.end = now + state.left_ms/1000
                self.poll = self.end + .1 if state.active else None
        self._paint(now)
        return True

    def tick(self, running):
        self._attach()
        now = time.monotonic()
        if not running:
            if self.pending or self.state and (self.state.active or self.state.parked):
                self.unknown = True
            self.pending.clear()
            self.poll = None
        else:
            for key, (start, _, _) in tuple(self.pending.items()):
                if now-start >= 3:
                    self.pending.pop(key)
                    self.unknown = True
            if not self.pending and self.poll is not None and now >= self.poll:
                self.poll = None
                tool = self.desk.overrides
                if tool is None or tool.stale or not tool.view or not tool.view.active:
                    self.request("VIEW")
                else:
                    # The tool itself is following the active timer.
                    self.poll = now+.5
        self._paint(now)
