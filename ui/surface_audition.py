"""Local programmer controls with acknowledged state and one-shot writes."""

from itertools import count
import time

if __package__:
    from . import surface_clock as wire
    from .surface_paint import BLACK, EMPTY, DARK, KEY, BAR, SELECT, WHITE, SOFT, DIM, YELLOW, GREEN, RED
else:
    import surface_clock as wire
    from surface_paint import BLACK, EMPTY, DARK, KEY, BAR, SELECT, WHITE, SOFT, DIM, YELLOW, GREEN, RED

TAGS = count(1)
TTL = 1.6


def info(step, sync):
    return "  ·  ".join(part for part in (f"Step {step}" if step else "", "Sync" if sync else "") if part)


class Audition:
    def __init__(self, v):
        self.v = v
        self.state = self.wait = self.owner = None
        self.due = self.until = 0
        self.uncertain = False
        self.error = ""
        self.cursor = [1, 1]

    def reset(self):
        # The engine survives a hidden or reattached desk. A write without an
        # acknowledgement must be checked, never repeated, even after detach.
        self.uncertain |= self.writing()
        self.wait = None
        self.due = self.until = 0
        if self.owner is not self.v.desk.proc:
            self.uncertain |= bool(
                self.state and (self.state.live_step or self.state.live_sync or self.state.step)
            )
            self.state = self.owner = None
            self.cursor = [1, 1]
        if self.v.modal == "clock":
            self.v.modal = None

    def writing(self):
        return self.wait is not None and self.wait[2] is not None

    def current(self):
        v = self.v
        s = self.state
        return (
            s is not None
            and self.owner is v.desk.proc
            and v.live
            and s.revision == v.data.revision
            and s.blind == v.data.blind
            and time.monotonic() < self.until
            and not self.writing()
            and not self.uncertain
        )

    def identity(self):
        s = self.state
        if self.current():
            return (self.owner, s.revision, s.generation, s.blind, s.step, s.sync)

    def indicators(self):
        s = self.state
        notices = []
        if s and s.blind and (s.live_step or s.live_sync):
            notices.append(("clocklive", "Direct  ·  " + info(s.live_step, s.live_sync), False))
        if s and (s.sync or s.step):
            label = ("Blind" if s.blind else "Live") + "  ·  " + info(s.step, s.sync)
            notices.append(
                ("clock", ("Relâcher    |    " + label if self.current() else label + "  ·  ?"), True)
            )
        if self.uncertain or self.writing() and not notices:
            notices.append(
                ("clockcheck", "Lecture des pas à vérifier" if self.uncertain else "Step  ·  …", False)
            )
        return notices

    def reject(self, reason):
        self.uncertain |= self.writing()
        self.error = reason
        self.until = 0
        self.wait = None
        self.due = time.monotonic() + 0.15
        self.v.request()

    def tick(self, now):
        v = self.v
        if self.wait:
            if self.wait[0] is not v.desk.proc or not 0 <= now - self.wait[1] < TTL:
                self.reject("Pas du programmeur sans réponse. Relecture en cours.")
            return
        if not v.live or now < self.due and (self.current() or self.error):
            return
        tag = next(TAGS)
        self.wait = (v.desk.proc, now, None, None, None, tag)
        if not v.desk.poll_display(wire.request(tag)):
            self.reject("Lecture des pas indisponible.")

    def receive(self, line):
        if not line.startswith(("OK PROGCLOCK ", "ERR PROGCLOCK ")):
            return False
        if not self.wait or line.split(" ", 3)[2:3] != [f"#{self.wait[-1]}"]:
            return True
        proc, sent, prior, action, value, tag = self.wait
        now = time.monotonic()
        if proc is not self.v.desk.proc or not 0 <= now - sent < TTL:
            self.reject("Retour des pas périmé.")
            return True
        try:
            state = wire.parse(line, tag, prior, action, value)
        except ValueError:
            if prior:
                self.v.reject("Commande de pas non confirmée. Vérifier la lecture.")
            self.reject("Pas non confirmé. Relecture en cours.")
            return True
        old = self.state
        changed = not old or (old.revision, old.generation, old.blind) != (
            state.revision,
            state.generation,
            state.blind,
        )
        self.wait = None
        self.state, self.owner = state, proc
        self.due = now + (0.28 if self.v.modal == "clock" else 0.46)
        self.until = sent + TTL
        if state.step:
            self.cursor[int(state.blind)] = state.step
        repaint = changed or self.uncertain or self.error or prior
        self.error = ""
        self.uncertain = False
        if prior:
            self.v.next_read = 0
            self.v.pending = None
            self.v.refetch = True
            self.v.sheet.detail.reset()
        if repaint:
            self.v.check_indicators()
            self.v.request()
        return True

    def edit(self, action, value=None):
        v = self.v
        if v.guard.active and action != "OFF":
            return
        if not self.current():
            self.due = 0
            v.reject("Attendre la lecture du programmeur avant de changer ses pas.")
            return
        tag = next(TAGS)
        try:
            line = wire.request(tag, self.state, action, value)
        except ValueError as exc:
            v.reject(str(exc))
            return
        self.wait = (self.owner, time.monotonic(), self.state, action, value, tag)
        try:
            if v.desk.dispatch(line) is False:
                self.reject("Commande de pas non envoyée.")
        except (OSError, RuntimeError, ValueError):
            self.reject("Commande de pas non confirmée. Vérifie la liaison.")
        v.check_indicators()
        v.request()

    def choose(self, n):
        if 1 <= n <= 64 and self.current():
            self.cursor[int(self.state.blind)] = n
            if self.state.step != n:
                self.edit("STEP", n)

    def command(self, line, *, repeat=False):
        """Target a step without switching Single Step on behind the operator's back."""
        v = self.v
        words = line.upper().split()
        if not words or words[0] != "STEP":
            return False
        if repeat or v.guard.active:
            raise ValueError("Saisis le pas sur le pupitre actif.")
        if (not line.replace("\t", " ").isprintable() or len(words) != 2
                or (words[1] != "OFF" and not (words[1].isascii() and words[1].isdecimal()
                    and len(words[1]) <= 2 and 1 <= int(words[1]) <= 64))):
            raise ValueError("Utilise Step 1 à Step 64 ou Step Off.")
        if not self.current():
            self.due = 0
            raise ValueError("Attends la lecture du programmeur avant de choisir le pas.")
        n = 0 if words[1] == "OFF" else int(words[1])
        phase = v.phase if n and v.screen.uses("phaser") and not v.keys else None
        if phase is not None:
            if (phase.preset.source or phase.preset.sent or phase.pending or phase.drag
                    or phase.menu or phase.review):
                raise ValueError("Termine le geste dans Phaser avant de choisir un pas.")
            if n > len(phase.draft.points):
                raise ValueError(f"Ce phaser contient {len(phase.draft.points)} pas.")
        # In normal playback the cursor stays local. A step which is already
        # being auditioned uses the existing revision/generation guard.
        if self.state.step and self.state.step != n:
            self.edit("STEP", n)
            if not self.writing():
                raise ValueError("Changement de pas non envoyé. Vérifie la liaison.")
        if n:
            self.cursor[int(self.state.blind)] = n
            if phase is not None:
                phase.book.focus, phase.book.multi = n - 1, False
            v.feedback = (f"Pas {n} · Single Step" if self.state.step else
                          f"Pas {n} sélectionné · Single Step pour l’isoler")
        else:
            v.feedback = "Fin de Single Step demandée" if self.state.step else "Single Step déjà désactivé"
        v.shade = YELLOW
        v.request()
        return True

    def selected(self):
        return self.cursor[int(bool(self.v.data and self.v.data.blind))]

    def change(self, delta):
        self.choose((self.selected() - 1 + delta) % 64 + 1)

    def action(self, key):
        v = self.v
        if key == "bar:steps":
            v.blur()
            v.modal = "clock"
            v.canvas.focus_set()
            self.due = 0
            v.request()
        elif key == "bar:single":
            n = self.selected()
            if v.screen.uses("phaser") and not v.keys:
                n = v.phase.book.focus + 1
            self.edit("STEP", 0 if self.state and self.state.step else n)
        elif key == "bar:sync":
            self.edit("SYNC", not (self.state and self.state.sync))
        elif key.startswith("clock:") and v.modal == "clock":
            name = key[6:]
            if name == "close":
                v.modal = None
                v.request()
            elif name in ("sync", "single"):
                self.action("bar:" + name)
            elif name == "off":
                self.edit("OFF")
            elif name in ("prev", "next"):
                self.change(1 if name == "next" else -1)
            elif name.isdecimal() and len(name) <= 2:
                self.choose(int(name))
        else:
            return False
        return True

    def key(self, event):
        key = event.keysym.lower()
        if key == "escape":
            self.action("clock:close")
        elif key in ("left", "right"):
            self.change(1 if key == "right" else -1)
        elif key in ("return", "kp_enter"):
            self.action("bar:single")
        elif key == "delete":
            self.edit("OFF")
        return "break"

    def draw(self, p, box):
        x, y, r, b = box
        p.region("clock:close", box, "Fermer sans changer de pas")
        s = p.scale
        w = min(968 * s, r - x - 20 * s)
        h = min(412 * s, b - y - 18 * s)
        x = (x + r - w) / 2
        y = (y + b - h) / 2
        r = x + w
        b = y + h
        head = 43 * s
        p.region("blank", (x, y, r, b))
        p.box(x - 3, y - 3, r + 3, b + 3, BLACK)
        p.box(x, y, r, b, EMPTY, BAR)
        p.box(x, y, r, y + head, "#9a9bac")
        p.txt(x + 14 * s, y + head / 2, "Phaser Steps", BLACK, 18, "w", True)
        state = self.state
        ok = self.current()
        blind = bool(self.v.data and self.v.data.blind)
        step = state.step if state else 0
        sync = state.sync if state else False
        current = info(step, sync) or "Auto"
        mode = ("Blind" if blind else "Live") + "   ·   " + (current if ok else "…")
        p.txt(x + 204 * s, y + head / 2, mode, BLACK, 16, "w", True, width=w - 264 * s)
        p.button((r - 53 * s, y, r, y + head), "clock:close", "×", size=22)
        t = y + head
        note = self.error
        if not note:
            if blind:
                live = info(state.live_step, state.live_sync) if state else ""
                note = "Aveugle  ·  Direct inchangé" + ("  ·  " + live if live else "")
            else:
                note = "Le pas choisi agit immédiatement sur les effets du programmeur en direct."
        p.txt(
            x + 13 * s,
            t + 21 * s,
            note,
            RED if self.error else SOFT if blind else YELLOW,
            14,
            "w",
            width=w - 26 * s,
        )
        grid = t + 41 * s
        footer = b - 61 * s
        dx, dy = (w - 20 * s) / 16, (footer - grid - 4 * s) / 4
        for i in range(64):
            a, c = x + 10 * s + i % 16 * dx, grid + i // 16 * dy
            color = YELLOW if step == i + 1 else WHITE if ok else DIM
            p.button(
                (a, c, a + dx, c + dy),
                "clock:" + str(i + 1) if ok else "blank",
                str(i + 1),
                fg=color,
                bg=SELECT if step == i + 1 else KEY if i // 4 % 2 == 0 else DARK,
                bold=True,
                size=16,
                edge=YELLOW if self.selected() == i + 1 else "",
            )
        a = x + 10 * s
        for label, key, lit, ratio in (
            ("◀", "prev", False, 1),
            ("▶", "next", False, 1),
            ("Single Step", "single", bool(step), 2.4),
            ("Sync", "sync", sync, 1.8),
            ("Off", "off", False, 1.65),
        ):
            z = a + (w - 20 * s) * ratio / 7.85
            enabled = ok and not (key == "sync" and blind)
            p.button(
                (a, footer + 3 * s, z, b - 9 * s),
                "clock:" + key if enabled else "blank",
                label,
                active=lit,
                fg=None if enabled else DIM,
                size=16,
                bold=True,
            )
            a = z
