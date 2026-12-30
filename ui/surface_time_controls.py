"""Volatile time controls shared by the local engine.

Every edit is one guarded write. The UI never infers an enabled state
from an unanswered command and never retries an edit on reconnection.
"""

from dataclasses import dataclass, replace
import re
import time

if __package__:
    from . import surface_numeric_pad as pad
    from .surface_paint import BLACK, WHITE, YELLOW, SOFT, KEY, LINE, SELECT, DIM
else:
    import surface_numeric_pad as pad
    from surface_paint import BLACK, WHITE, YELLOW, SOFT, KEY, LINE, SELECT, DIM

PREFIX = "tm:"
MODAL = "timecontrol"
LABELS = {"PROG": "Prog Time", "EXEC": "Exec Time", "USE": "Use Exec Time"}
PICKS = ("0", "0.5", "1", "2", "5")
DIGITS = {*"0123456789.", "back", "del", "home", "end", "left", "right", "clear"}
MINT = "#76d9a6"
NUM = r"(?:0|[1-9][0-9]{0,19})"
RESPONSE = re.compile(
    rf"OK (TIMEVIEW|TIMEEDIT) #({NUM}) revision=({NUM}) generation=({NUM}) seq=({NUM}) "
    rf"exists=([01]) use=([01]) exec=([01]) exec_ms=({NUM}) prog=([01]) prog_ms=({NUM}) blind=([01])"
)


def seconds(ms):
    return f"{ms//1000}.{ms%1000:03d}".rstrip("0").rstrip(".")


def milliseconds(text):
    if type(text) is not str or not re.fullmatch(r"(0|[1-9][0-9]?)(?:\.[0-9]{1,3})?", text):
        raise ValueError("Saisir 0 à 10 secondes, trois décimales maximum")
    whole, _, dec = text.partition(".")
    n = int(whole) * 1000 + int(dec.ljust(3, "0"))
    if n > 10000:
        raise ValueError("Durée maximale de 10 secondes")
    return n


@dataclass(frozen=True, slots=True)
class State:
    revision: int
    generation: int
    seq: int
    exists: bool
    use: bool
    exec_on: bool
    exec_ms: int
    prog_on: bool
    prog_ms: int
    blind: bool

    def value(self, kind):
        if kind == "EXEC":
            return self.exec_on, self.exec_ms
        if kind == "PROG":
            return self.prog_on, self.prog_ms
        if kind == "USE":
            return self.use, 0
        raise ValueError("Master inconnu")

    def order(self, tag, kind, enabled, text):
        if type(tag) is not int or not 0 < tag < 2**64 or type(enabled) is not bool or kind not in LABELS:
            raise ValueError("Réglage de temps invalide")
        if self.generation == 2**64 - 1 or self.revision == 2**64 - 1:
            raise ValueError("Compteur de commandes épuisé")
        line = f"TIMEEDIT {tag} {self.revision} {self.generation} {self.seq} {kind} " + (
            "ON" if enabled else "OFF"
        )
        expected = replace(self, generation=self.generation + 1)
        if kind == "USE":
            if not self.exists:
                raise ValueError("Séquence absente")
            return line, replace(expected, use=enabled)
        ms = milliseconds(text)
        name = kind.lower()
        return f"{line} {ms}", replace(expected, **{name + "_on": enabled, name + "_ms": ms})


def parse(line, tag, verb):
    match = RESPONSE.fullmatch(line) if type(line) is str and len(line) < 256 else None
    if not match or match[1] != verb or type(tag) is not int or not 0 < tag < 2**64 or str(tag) != match[2]:
        raise ValueError("Réponse de temps invalide")
    rev, gen, seq, exists, use, ex, mx, pr, mp, blind = map(int, match.groups()[2:])
    if max(rev, gen) >= 2**64 or not 1 <= seq <= 65535 or max(mx, mp) > 10000 or not (exists or use):
        raise ValueError("Réponse de temps incohérente")
    return State(rev, gen, seq, bool(exists), bool(use), bool(ex), mx, bool(pr), mp, bool(blind))


@dataclass(frozen=True, slots=True)
class Read:
    tag: int
    context: tuple
    deadline: float
    expected: State | None = None

    @property
    def verb(self):
        return "TIMEEDIT" if self.expected is not None else "TIMEVIEW"


class TimeControls:
    def __init__(self, v, tags):
        self.v = v
        self.tags = tags
        self.serial = 0
        self.cache = self.pending = self.basis = None
        self.next_read = self.expires = 0.0
        self.error = self.kind = self.text = ""
        self.enabled = self.selected = self.stale = self.invalid = False
        self.cursor = 0

    @property
    def p(self):
        return self.v.paint

    def data_key(self):
        v = self.v
        if (
            not v.active
            or v.guard.active
            or v.process is None
            or v.process is not v.desk.proc
            or v.desk.lost
            or v.desk.closing
            or v.data is None
        ):
            return None
        return v.process, v.data.revision, v.sequence, v.data.blind

    def current(self):
        if self.cache and self.data_key() == self.cache[0] and time.monotonic() < self.expires:
            return self.cache[1]
        return None

    def intent(self):
        return (
            self.serial,
            self.kind,
            self.basis,
            self.stale,
            self.text,
            self.cursor,
            self.selected,
            self.invalid,
            self.enabled,
            self.writing(),
        )

    def writing(self):
        return bool(self.pending and self.pending.expected is not None)

    def close(self):
        v = self.v
        self.basis = None
        self.kind = ""
        self.error = ""
        self.stale = False
        self.serial += 1
        if v.modal == MODAL:
            v.focused = None
            v.modal = None
            v.request()

    def reset(self):
        self.close()
        self.cache = self.pending = None
        self.next_read = self.expires = 0.0

    def changed(self, reason):
        v = self.v
        if v.modal == MODAL:
            self.stale = True
            self.error = reason
            v.focused = None
            self.serial += 1
        self.cache = None
        self.next_read = 0
        v.request()

    def visible(self):
        v = self.v
        return v.active and not v.guard.active and v.encoders and not v.screen.editing

    def tick(self, now):
        v = self.v
        context = self.data_key()
        if self.pending and (self.pending.context != context or now >= self.pending.deadline):
            writing = self.writing()
            self.pending = None
            self.changed("Résultat inconnu · relire" if writing else "Lecture expirée · relire")
            if writing:
                v.reject("Reçu des temps absent · vérifier avant une nouvelle modification.")
            self.next_read = now + 0.4
        if v.modal == MODAL and (self.basis and self.basis[0] != context or context is None):
            if not self.stale:
                self.changed("Séquence ou spectacle modifié · relire")
        if not (context and v.live and (self.visible() or v.modal == MODAL)):
            return
        if self.pending or self.next_read > now:
            return
        # Identical views share one poll, but never a pending change or draft.
        if any(
            peer.times.pending and peer.times.pending.context == context
            for peer in v.displays.all()
            if peer is not v and peer.active
        ):
            return
        tag = next(self.tags)
        self.pending = Read(tag, context, now + 2.5)
        self.next_read = now + 0.8
        if not v.desk.poll_display(f"TIMEVIEW {tag} {v.sequence}"):
            self.pending = None
            self.changed("Temps indisponibles · relire")
            self.next_read = now + 1.0

    def refill(self):
        if not self.basis:
            return
        entry = self.basis[1]
        self.enabled, ms = entry.value(self.kind)
        self.text = seconds(ms)
        self.cursor = len(self.text)
        self.selected = True
        self.error = ""
        self.invalid = False
        self.serial += 1
        self.v.focused = None

    def publish(self, target, state, now):
        # Another local display may already know a later generation.
        if self.writing() or self.data_key() != target:
            return
        if self.cache and self.cache[0] == target and self.cache[1].generation > state.generation:
            return
        new = (target, state)
        changed = self.cache != new
        self.cache = new
        self.expires = now + 2.5
        self.next_read = now + 0.8
        if self.v.modal == MODAL and not self.stale:
            if not self.basis:
                self.basis = new
                self.refill()
            elif self.basis != new:
                self.stale = True
                self.error = "Réglage modifié · relire"
                self.serial += 1
                self.v.focused = None
        if changed:
            self.v.request()

    def receive(self, line):
        if not line.startswith(("OK TIMEVIEW ", "ERR TIMEVIEW ", "OK TIMEEDIT ", "ERR TIMEEDIT ")):
            return False
        v = self.v
        call = self.pending
        if not call or line.split(" ", 3)[1:3] != [call.verb, f"#{call.tag}"]:
            return True
        self.pending = None
        now = time.monotonic()
        try:
            if self.data_key() != call.context or now >= call.deadline:
                raise ValueError("Réponse périmée")
            if line.startswith("ERR "):
                raise ValueError(line.split(" ", 3)[-1][:78])
            state = parse(line, call.tag, call.verb)
            if (
                (state.revision, state.seq, state.blind) != call.context[1:]
                or call.expected is not None
                and call.expected != state
            ):
                raise ValueError("Reçu incohérent")
        except ValueError as exc:
            self.changed("Relire · " + str(exc))
            self.next_read = now + 0.3
            if call.expected:
                v.reject("Vérifier les temps · " + str(exc))
            return True
        if call.expected:
            label = LABELS.get(self.kind, "Time")
            self.close()
            v.feedback = label + "   ·   Réglage confirmé"
            v.shade = MINT
        for peer in v.displays.all():
            panel = peer.times
            if peer is not v:
                if panel.writing():
                    continue
                if (
                    panel.cache
                    and panel.cache[0][0] is v.process
                    and panel.cache[1].generation < state.generation
                    and panel.data_key() != call.context
                ):
                    panel.changed("Temps modifiés sur un autre écran · relire")
            panel.publish(call.context, state, now)
        return True

    def open(self, kind):
        v = self.v
        if v.modal or v.guard.active or not v.live or self.writing() or not self.visible():
            v.reject("Attendre la lecture des temps.")
            return
        v.focused = None
        v.keys = False
        v.modal = MODAL
        self.kind = kind
        self.stale = False
        self.basis = self.cache if self.current() else None
        self.invalid = False
        self.error = ""
        self.serial += 1
        if self.basis:
            self.refill()
        self.next_read = 0.0
        self.tick(time.monotonic())
        v.request()

    def reload(self):
        if self.writing():
            return
        self.basis = self.pending = self.cache = None
        self.next_read = 0.0
        self.error = ""
        self.invalid = self.stale = False
        self.serial += 1
        self.v.focused = None
        self.tick(time.monotonic())
        self.v.request()

    def apply(self):
        v = self.v
        if v.modal != MODAL or self.stale or self.writing() or v.focused:
            return
        if not self.basis or not v.live or self.current() != self.basis[1] or self.basis != self.cache:
            self.changed("Relire les temps avant de confirmer")
            return
        if self.invalid:
            self.error = "Saisie refusée · corriger la durée"
            v.request()
            return
        tag = next(self.tags)
        context, state = self.basis
        try:
            line, expected = state.order(tag, self.kind, self.enabled, self.text)
        except ValueError as exc:
            self.error = str(exc)
            v.request()
            return
        # A stale read cannot authorize a second write.
        self.pending = Read(tag, context, time.monotonic() + 2.5, expected)
        self.serial += 1
        self.error = ""
        if v.desk.dispatch(line) is False:
            self.pending = None
            self.changed("Commande non confirmée · relire")
        v.request()

    def down(self, event, code):
        v = self.v
        key = event.keysym.lower()
        v.section.held[key] = "timecontrol"
        if code in v.guard.KEYS:
            self.close()
            v.section.framework(key, code)
            return "break"
        token = {
            "return": "apply",
            "kp_enter": "apply",
            "escape": "close",
            "backspace": "back",
            "delete": "del",
            "period": ".",
            "comma": ".",
            "kp_decimal": ".",
            "kp_separator": ".",
        }.get(code, code)
        if token.startswith("kp_") and len(token) == 4 and token[3] in "0123456789":
            token = token[-1]
        if token in DIGITS or token in ("apply", "close"):
            if token == "close" or not v.focused:
                self.action(PREFIX + token)
        return "break"

    def action(self, key):
        if not key.startswith(PREFIX) or self.v.modal != MODAL:
            return
        token = key[len(PREFIX) :]
        if token == "close":
            self.close()
            return
        if self.writing():
            return
        if token == "reload":
            self.reload()
            return
        if self.stale or not self.basis:
            return
        if token == "apply":
            self.apply()
            return
        if token in ("USE", "EXEC") and self.kind in ("USE", "EXEC") and self.basis[1].exists:
            on, ms = self.basis[1].value(self.kind)
            if self.enabled != on or self.invalid or self.text != seconds(ms):
                self.error = "Valider ou relire avant de changer de réglage"
                self.v.request()
                return
            self.kind = token
            self.refill()
        elif token in ("on", "off"):
            self.enabled = token == "on"
            self.error = ""
        elif self.kind == "USE":
            return
        elif token in ("subtract", "add"):
            try:
                if self.invalid:
                    raise ValueError("Saisie refusée · corriger la durée")
                ms = milliseconds(self.text) + (100 if token == "add" else -100)
                if not 0 <= ms <= 10000:
                    raise ValueError("Temps limité à 0 – 10 secondes")
            except ValueError as exc:
                self.error = str(exc)
            else:
                self.error = ""
                self.text = seconds(ms)
                self.cursor = len(self.text)
                self.selected = True
        elif token.startswith("pick:") and token[5:] in PICKS:
            self.text = token[5:]
            self.cursor = len(self.text)
            self.selected = True
            self.error = ""
            self.invalid = False
        elif token == "field":
            self.cursor = len(self.text)
            self.selected = True
        elif token in DIGITS:
            value, cursor = pad.cursor_edit(self.text, self.cursor, self.selected, token)
            if not re.fullmatch(r"(?:[0-9]{0,2})(?:\.[0-9]{0,3})?", value):
                self.error = "Saisie refusée · corriger la durée"
                self.invalid = True
            else:
                if value != self.text or token == "clear":
                    self.error = ""
                    self.invalid = False
                self.text, self.cursor, self.selected = value, cursor, False
        else:
            return
        self.serial += 1
        self.v.request()

    def header(self, p, area, kind):
        x, y, r, b = area
        state = self.current()
        caption = LABELS[kind]
        on, ms = state.value(kind) if state else (False, 0)
        bypass = bool(on and kind == "EXEC" and state.exists and not state.use)
        fg = YELLOW if bypass else MINT if on else WHITE
        if on:
            name = caption.split()[0]
            value = seconds(ms) + "s"
            if bypass:
                value = f"S{state.seq} Off"
            caption = name + "\n" + value
        elif p.face(12).measure(caption) > r - x - 7:
            caption = caption.replace(" ", "\n")
        hint = LABELS[kind] + " · " + (seconds(ms) + " s" if on else "Off" if state else "Relire")
        if bypass:
            hint += f" · Séquence {state.seq} exclue"
        button = "bar:prog_time" if kind == "PROG" else "bar:exec_time"
        if bypass and p.face(11).measure(caption.splitlines()[1]) > r - x - 6:
            caption = "Exec\nBypass"
        p.button(area, button, caption, on, fg=fg, edge=fg if on else "", size=11 if on else 12, tip=hint)
        if state is None or self.writing():
            p.circle(r - 6 * p.scale, y + 6 * p.scale, 2 * p.scale, YELLOW, YELLOW, 0)

    def draw(self, p, area):
        left, top, right, bottom = area
        s = p.scale
        w = max(1, min(565 * s, right - left - 20 * s))
        h = max(1, min((331 if self.kind == "USE" else 528) * s, bottom - top - 18 * s))
        x = (left + right - w) / 2
        y = (top + bottom - h) / 2
        r = x + w
        end = y + h
        p.region(PREFIX + "close", area, "Annuler la saisie")
        p.box(x - 4, y - 4, r + 4, end + 4, BLACK)
        p.box(x, y, r, end, "#19191e", LINE)
        p.region("blank", (x, y, r, end))
        big = self.kind != "USE"
        k = h / (10 if big else 6)
        head = y + k
        center = x + w / 2
        state = self.basis[1] if self.basis else None
        blocked = self.stale or self.writing() or not state
        font = max(10, round(min(16 * s, k * 0.40)))
        title = LABELS[self.kind]
        if state:
            if self.kind == "EXEC":
                title += "    ·    Global"
            elif self.kind == "USE":
                title += f"    ·    Sequence {state.seq}"
            elif state.blind:
                title += "    ·    Blind"
        p.box(x + 1, y + 1, r - 1, head - 3, "#35353e")
        p.box(x, y, x + 4, head - 2, YELLOW)
        p.txt(x + 14 * s, y + k / 2, title, WHITE, 16, "w", True, width=w - 2 * k - 29 * s)
        p.button(
            (r - 2 * k, y, r - k, head - 2),
            PREFIX + "reload",
            "↻",
            size=18,
            tip="Abandonner la saisie et relire",
        )
        p.button((r - k, y, r, head - 2), PREFIX + "close", "×", size=20)
        if not state:
            p.txt(center, y + 3 * k, self.error or "Lecture des temps…", YELLOW, 15, width=w - 14 * s)
            return

        def button(a, b, i, j, name, label, active=False, hint="", fill=pad.DARK_KEY):
            box = (x + a * w, y + b * k, x + (a + i) * w, y + (b + j) * k)
            pad.button(
                self,
                PREFIX,
                box,
                "" if blocked else name,
                label,
                font,
                SELECT if active else fill,
                DIM if blocked else YELLOW if active else WHITE,
                hint,
            )

        reach = 0.5 if self.kind == "PROG" else 0.22
        button(0, 1, reach, 1, "off", "Off", not self.enabled)
        button(reach, 1, reach, 1, "on", "On", self.enabled)
        if self.kind == "EXEC":
            caption = f"Seq {state.seq}   ·   Use Exec Time   ·   " + ("On" if state.use else "Off")
            button(
                0.44,
                1,
                0.56,
                1,
                "USE" if state.exists else "",
                caption if state.exists else "Sequence vide",
                False,
                "Régler la participation de cette séquence",
            )
        elif self.kind == "USE":
            button(0.44, 1, 0.56, 1, "EXEC", "Exec Time…", False, "Retour au temps commun")
        waiting = self.writing()
        if self.kind == "PROG":
            message = (
                "Programmeur   ·   Roues directes" if self.enabled else "Retirer le temps du programmeur"
            )
        elif self.kind == "EXEC":
            message = (
                "Prochains départs des séquences participantes"
                if self.enabled
                else "Rétablir les temps des cues à leur prochain départ"
            )
            if state.exists and not state.use:
                message = f"Sequence {state.seq} exclue   ·   Durée commune aux autres séquences"
        else:
            message = f"Sequence {state.seq}   ·   " + (
                "Suivre Exec Time" if self.enabled else "Garder les temps mémorisés"
            )
        message = self.error or ("Confirmation en attente…" if waiting else message)
        p.txt(
            center, y + 2.5 * k, message, YELLOW if self.error or self.enabled else SOFT, 13, width=w - 12 * s
        )
        if big:
            box = (x, y + 3 * k, r, y + 4 * k)
            pad.input_bar(p, box, self.text, self.cursor, self.selected, round(19 * s), "0 – 10 s", MINT)
            p.region(PREFIX + "field", box, "Remplacer la durée")
            for n, pick in enumerate(PICKS):
                button(n / 5, 4, 0.2, 1, "pick:" + pick, pick + " s", pick == self.text)
            pad.digits(self, PREFIX, (x, y + 5 * k, r, y + 9 * k), font)
            for n, (key, label) in enumerate(
                (("clear", "Clear"), ("subtract", "−0.1 s"), ("add", "+0.1 s")), 2
            ):
                button(n / 5, 8, 0.2, 1, key, label)
        else:
            p.txt(
                center,
                y + 3.75 * k,
                "Exec Time   ·   "
                + seconds(state.exec_ms)
                + " s   ·   "
                + ("On" if state.exec_on else "Off"),
                MINT,
                16,
                width=w - 12 * s,
            )
        last = 9 if big else 5
        pad.button(self, PREFIX, (x, end - k, center, end), "close", "Cancel", font)
        button(0.5, last, 0.5, 1, "apply", "Please" if not waiting else "…", fill=pad.ACCEPT)
