"""On-screen playback bank. Samples are passive. Every gesture is bound to its WING ticket."""

from dataclasses import dataclass
import time
from tkinter import messagebox

if __package__:
    from . import desk_prompt as simpledialog
    from .surface_cue_number import versioned
    from .surface_playback_controls import draw_playbacks, preset_playbacks
    from .surface_assign import Assign
    from . import surface_playbacks as playback, wing_guard as guard, surface_panels as panels
    from .surface_paint import (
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
        ORANGE,
    )
else:
    import desk_prompt as simpledialog
    from surface_cue_number import versioned
    from surface_playback_controls import draw_playbacks, preset_playbacks
    from surface_assign import Assign
    import surface_playbacks as playback
    import wing_guard as guard
    import surface_panels as panels
    from surface_paint import (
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
        ORANGE,
    )

TTL = 1.65
REFRESH = 0.20


def scope(bank):
    return (
        bank.wing,
        bank.page,
        bank.revision,
        tuple(
            (
                (
                    s.target,
                    s.fader,
                    s.live,
                    (s.active, s.state == "HELD", s.transport_stamp) if bank.wing is not None else None,
                )
                if s
                else None
            )
            for s in bank.strips
        ),
    )


@dataclass
class Slide:
    slot: int
    bounds: tuple
    controls: playback.Controls
    expected: int
    deadline: float
    inflight: tuple | None = None
    queued: int | None = None
    done: bool = False
    point: int | None = None
    wheel: tuple | None = None
    center_y: float | None = None
    prime: bool = True
    pending_pickup: bool = True
    queued_at: float = 0
    sent_at: float = 0

    def same_fader(self, line):
        """A different MOVE can reach this sequence through another case."""
        if not line.startswith("OK EXEC ") or not line.endswith(" captured=true"):
            return False
        fields = line.split()
        if fields[3:4] != ["MOVE"]:
            return False
        bank = self.controls.bank
        sequence = bank.strips[self.slot - bank.first_slot].sequence
        if len(fields) in (9, 10):
            # Both touch forms include the target, even outside this wing.
            return fields[5].partition(":")[0].lstrip("0") == str(sequence)
        # The short console form has only the slot. If we cannot determine
        # its sequence from this bank, require a fresh pickup.
        slot = fields[2].rpartition(":")[2]
        if not slot.isascii() or not slot.isdecimal() or len(slot) > 5:
            return True
        index = int(slot) - bank.first_slot
        if not 0 <= index < len(bank.strips):
            return True
        other = bank.strips[index]
        return not other or other.sequence == sequence


class Playbacks:
    def __init__(self, v):
        self.v = v
        self.desk = v.desk
        self.clock = guard.GestureGuard(v.canvas, self.moving, self.cancel)
        self.owner = self.contact = self.drag = self.timer = None
        self.base = 0
        self.epoch = 0
        self.editor = Assign(self)
        self.wing = 1
        self.mode = 0
        self._pixels = None
        self._pending_draw = False
        self.reset()
        v.canvas.bind("<Configure>", self._configure, add="+")

    def invalidate_pads(self):
        """Les régions de l’ancien dessin ne doivent plus produire de départ."""
        held = getattr(self.v, "focused", None)
        if held and (held[0] or "").startswith(("exec:", "assign:")):
            self.v.focused = None
        self._pending_draw = not self.v.keys and self.visible()
        self.v.request()

    def _configure(self, event):
        pixels = event.width, event.height
        if pixels == self._pixels:
            return
        self._pixels = pixels
        # Deux tailles peuvent se succéder avant le prochain dessin Tk.
        if self.moving():
            self.cancel()
        if self.visible():
            self.invalidate_pads()
            if self.v.modal == "assign":
                self.editor.change()

    def moving(self):
        return bool(self.contact or self.drag)

    def release_contact(self):
        item, self.contact = self.contact, None
        if self.timer is not None:
            self.v.root.after_cancel(self.timer)
            self.timer = None
        if item:
            self.v.section.interrupted(item)
            process, slot, up, action = item
            if action == "temp":
                # Le départ consomme la position de transport affichée. Un second
                # appui exige une lecture commencée après le retrait.
                self.rights = self.arming = self.waiting = None
                self.armed_until = 0
            if self.desk.proc is process and not (self.desk.lost or self.desk.closing):
                self.desk.dispatch(up)
            self.next = 0
            self.v.request()

    def cancel(self):
        if self.drag is not None:
            self.drag = None
            self.v.request()
        self.release_contact()
        self.clock.stop()

    def reset(self):
        self.cancel()
        # Une reconnexion peut restituer les mêmes compteurs sur une autre conduite.
        self.epoch += 1
        self.last_temp = None
        self.temp_refused_until = 0
        self.bank = self.rights = self.waiting = self.arming = None
        self.expire = self.armed_until = self.next = 0
        self.v.request()

    def identity(self):
        return scope(self.bank) if self.allowed() else None

    def preset(self):
        console = getattr(self.v, "preset_console", None)
        return bool(console and console.show_deck())

    def draw_preset(self, p, box):
        preset_playbacks(p, self, box)

    def visible(self):
        return self.v.keys or self.v.screen.uses("playbacks") or self.preset()

    def wanted(self):
        return self.wing if (self.v.screen.quick == "playbacks" or self.preset()) and not self.v.keys else None

    def allowed(self):
        return (
            self.v.live
            and self.visible()
            and self.bank is not None
            and self.bank.wing == self.wanted()
            and self.rights is not None
            and time.monotonic() < min(self.expire, self.armed_until)
            and self.desk.proc is self.owner
            and self.bank.revision == self.v.data.revision
            and scope(self.rights.bank) == scope(self.bank)
        )

    def tick(self, now):
        if self.temp_refused_until and now >= self.temp_refused_until:
            self.temp_refused_until = 0
            self.v.request()
        if not self.visible() or self.desk.proc is not self.owner:
            if self.desk.proc is not self.owner:
                self.owner = self.desk.proc
                self.base = 0
            if self.bank or self.waiting or self.arming:
                self.reset()
            if not self.visible():
                return
        wing = self.wanted()
        if (self.bank and self.bank.wing != wing) or (self.waiting and self.waiting[2] != wing):
            self.reset()
        if (
            self.waiting
            and now - self.waiting[1] >= TTL
            or self.arming
            and now - self.arming[1] >= TTL
            or self.bank
            and now >= self.expire
            or self.drag
            and now >= self.drag.deadline
        ):
            self.reset()
        if self.waiting or self.arming or now < self.next or not self.v.live:
            return
        if self.drag and self.drag.inflight and now < self.expire - 0.4:
            return
        tag = guard.request()
        self.next = now + REFRESH
        if self.desk.poll_display(playback.request(tag, wing)):
            self.waiting = (tag, now, wing)
        else:
            self.reset()

    def receive(self, line):
        if self.editor.receive(line):
            return True
        if line.startswith(("OK PLAYBACKS ", "ERR PLAYBACKS ")):
            if not self.waiting or self.owner is not self.desk.proc:
                return True
            tag, sent, wing = self.waiting
            if line.split(" ", 3)[2] != "#" + str(tag):
                return True
            self.waiting = None
            if not self.visible() or wing != self.wanted() or not 0 <= time.monotonic() - sent < TTL:
                self.reset()
                return True
            try:
                bank = playback.parse(line, tag, wing)
            except ValueError:
                self.reset()
                self.v.reject("Lecture des exécuteurs refusée.")
                return True
            if bank.revision < self.desk.readout.feed.floor:
                self.reset()
                return True
            if self.bank is not None and (
                bank.wing != self.bank.wing
                or bank.revision != self.bank.revision
                or bank.page != self.bank.page
            ):
                self.cancel()
            if self.contact and self.contact[3] == "temp":
                # Le numéro actif peut avancer par Follow. Seule l’affectation
                # d'origine identifie le maintien, jamais la cue en lecture.
                index = self.contact[1] - bank.first_slot
                current = bank.strips[index]
                if not current or current.target != self.bank.strips[index].target:
                    self.cancel()
            if self.drag:
                drag = self.drag
                before = drag.controls.bank.strips[drag.slot - drag.controls.bank.first_slot]
                now = bank.strips[drag.slot - bank.first_slot]
                if (
                    not now
                    or now.target != before.target
                    or (now.fader != drag.expected and (not drag.inflight or now.fader != drag.inflight[2]))
                ):
                    self.cancel()
            previous = self.bank
            self.bank = bank
            self.expire = sent + TTL
            if previous is None or scope(previous) != scope(bank):
                # WING can arrive before the next idle draw. The old regions
                # must not act on new targets, even if the rectangles match.
                self.invalidate_pads()
            elif previous != bank:
                self.v.request()
            if not self.moving() and (
                not self.rights
                or scope(self.rights.bank) != scope(bank)
                or self.armed_until - time.monotonic() < 0.7
            ):
                ticket = guard.request()
                self.arming = (ticket, time.monotonic(), bank)
                self.desk.dispatch(versioned(playback.ticket(ticket, bank.wing)))
            return True
        if line.startswith(("OK WING ", "ERR WING ")):
            if not self.arming or line.split(" ", 3)[2] != "#" + str(self.arming[0]):
                return False
            ticket, sent, bank = self.arming
            self.arming = None
            if (
                self.owner is not self.desk.proc
                or self.bank is not bank
                or bank.wing != self.wanted()
                or not 0 <= time.monotonic() - sent < TTL
            ):
                return True
            try:
                self.rights = playback.authorize(bank, line, ticket, self.base)
                self.base = self.rights.base
                self.armed_until = sent + TTL
            except ValueError:
                self.rights = None
                self.next = 0
            self.v.request()
            return True
        if (self.drag and line.startswith(("OK REMOTE IN ", "OK REMOTE TEST #"))
                and line.endswith(" edge=MOVE")):
            # The remote receipt identifies the route, not the sequence.
            # Require a fresh contact even if the next reading is unchanged.
            self.reset()
        if line.startswith(("ERR EXEC ", "OK EXEC ", "OK ASSIGN ", "OK UNASSIGN ", "ERR WINGEDIT ")):
            tag = guard.receipt(line)
            own_temp = tag is not None and tag == self.last_temp and self.desk.proc is self.owner
            if own_temp:
                self.last_temp = None
            if self.drag and self.drag.inflight and tag == self.drag.inflight[0]:
                self.ack(line)
            elif self.drag and self.drag.same_fader(line):
                self.reset()
            elif line.startswith("ERR ") and tag:
                # Le jeton du UP appartient au contact même si WING a déjà
                # renouvelé le bloc entre son appui et son refus.
                if line.startswith("ERR EXEC ") and self.contact and self.contact[2].endswith(f" UP {tag}"):
                    self.reset()
                elif self.rights and self.base < tag < self.base + guard.BLOCK:
                    if self.contact and self.contact[0] is self.desk.proc:
                        # Autre geste refusé. Exiger une relecture sans lever
                        # la touche encore tenue ni désarmer son retrait.
                        self.rights = self.arming = None
                        self.armed_until = 0
                        self.v.request()
                    else:
                        self.reset()
            if own_temp and line.startswith("ERR EXEC "):
                # Le UP de sécurité peut être accepté malgré le refus du départ.
                self.temp_refused_until = time.monotonic() + 3
                self.v.request()
            self.next = 0
        elif line.startswith(("OK PAGE ", "OK LOAD ", "OK UNDO ", "OK REDO ", "OK RESTORE ")):
            self.reset()
        return False

    def temp_key(self, strip, row):
        """Reprendre la cible, la position et le profil visibles au moment du dessin."""
        if (
            not self.wanted() or not self.allowed() or self.editor.marking
            or self.editor.path != self.v.screen.views.path.with_name("surface-handles.json")
            or strip.active or strip.pulse or strip.transport_stamp in (None, playback.MAX)
        ):
            return None
        profile = self.editor.read_profile(strip.slot, strip)
        if not profile or profile.stale or profile.role(row) != "temp":
            return None
        return (
            f"temp:{strip.slot}:{row}:{self.bank.page}:{strip.target}:{strip.transport_stamp}:"
            f"{self.bank.revision}:{self.base}:{self.epoch}:{self.editor.serial}:{profile.off_ms}"
        )

    def temp_press(self, key, strip, x, y):
        row = key.split(":", 3)[2]
        if not row.isascii() or not row.isdecimal() or len(row) != 3:
            raise ValueError("Touche Temp inconnue.")
        if self.v.paint.hit(x, y)[0] != key or self.temp_key(strip, int(row)) != key:
            raise ValueError("Touche Temp modifiée · Vérifier la voie.")
        self.editor.book.check()
        if not self.allowed():
            raise ValueError("Relever à nouveau la voie avant Temp.")
        return self.rights.temp(strip.slot, self.editor.read_profile(strip.slot, strip).off_ms)

    def press(self, key, x, y):
        if self.v.modal:
            return False
        if self._pending_draw and not self.v.keys and (key or "").startswith("exec:"):
            return True
        if not key or not key.startswith(("flash:", "solo:", "temp:", "fader:", "rotary:")):
            return False
        if self.editor.marking or (self._pending_draw and not self.v.keys):
            return True
        if not self.allowed():
            self.v.reject("Exécuteurs en attente de confirmation.")
            return True
        action, number, *rest = key.split(":", 2)
        if (action == "temp") != bool(rest) or not (number.isascii() and number.isdecimal() and len(number) <= 5):
            return True
        slot = int(number)
        index = slot - self.bank.first_slot
        if not 0 <= index < len(self.bank.strips) or self.moving():
            return True
        strip = self.bank.strips[index]
        if not strip or not self.clock.valid():
            return True
        if action in ("fader", "rotary"):
            # Any read requested before the first MOVE may describe the old level.
            self.waiting = None
            self.drag = Slide(slot, self.v.paint.names[key], self.rights, strip.fader, self.armed_until)
            if action == "rotary":
                self.drag.wheel = (y, strip.fader)
                self.drag.point = strip.fader
            self.motion(x, y)
        elif guard.pulse_busy(self.desk, slot) or strip.pulse:
            self.v.reject("Contact déjà occupé.")
        else:
            try:
                if action == "temp":
                    down, up = self.temp_press(key, strip, x, y)
                else:
                    down, up = self.rights.press(slot, action.upper())
            except (ValueError, OSError) as exc:
                self.reset()
                if action == "temp":
                    self.v.reject(str(exc))
                return True
            self.contact = (self.owner, slot, up, action)
            if self.clock.allow():
                if action == "temp":
                    self.last_temp = int(up.rsplit(" ", 1)[1])
                    self.temp_refused_until = 0
                self.timer = self.v.root.after(5000, self.release_contact)
                if self.desk.dispatch(down) is False:
                    self.cancel()
                self.next = 0
        self.v.request()
        return True

    def motion(self, x, y):
        if not self.drag:
            return bool(self.contact)
        if not self.clock.allow() or not self.drag:
            return True
        drag = self.drag
        if drag.done:
            return True
        _, a, _, b = drag.bounds
        if drag.wheel is not None:
            start, level = drag.wheel
            delta = (start - y) / max(0.7, self.v.paint.scale)
            value = level + round(delta * 65535 / 200) if abs(delta) >= 2 else level
        else:
            # Integer pointer coordinates can miss a 16-bit handle by hundreds
            # of levels. Resolve a touch on its actual center to the exact value.
            length = max(1, b - a)
            center = b - drag.expected * length / 65535
            if drag.point is None and abs(y - center) <= 1:
                drag.center_y = y
            value = drag.expected if y == drag.center_y else round(65535 * (b - y) / length)
            if y != drag.center_y:
                drag.center_y = None
        value = max(0, min(65535, value))
        if value != drag.point:
            # The engine remembers a point per slot, across contacts and
            # screens. Only a continuous motion here can cross the handle.
            previous, drag.point = drag.point, value
            crossed = previous is not None and min(previous, value) <= drag.expected <= max(previous, value)
            if not drag.prime or value == drag.expected or crossed:
                drag.queued, drag.queued_at = value, time.monotonic()
                self.flush()
            self.v.request()
        return True

    def flush(self):
        drag = self.drag
        if drag is None or drag.inflight:
            return
        if drag.queued is None:
            if drag.done:
                self.drag = None
                if not drag.prime:
                    self.rights = None
                    self.next = 0
                self.v.request()
            return
        now = time.monotonic()
        if (
            not self.v.live
            or self.owner is not self.desk.proc
            or not self.v.screen.uses("playbacks")
            or drag.controls.bank.wing != self.wanted()
            or now >= min(drag.deadline, self.expire)
            or not 0 <= now - drag.queued_at < 0.250
            or drag.controls.bank.revision != self.v.data.revision
            or not self.clock.allow()
        ):
            self.cancel()
            return
        # Acquire at the exact 16-bit level for both the rotary and the
        # linear track. Only its own receipt may release the queued point.
        value = drag.expected if drag.prime else drag.queued
        drag.prime = False
        if drag.queued == value:
            drag.queued = None
        try:
            line = drag.controls.move(drag.slot, value, expected=drag.expected)
        except ValueError:
            self.reset()
            return
        drag.inflight = int(line.rsplit(" ", 1)[1]), line, value
        drag.sent_at = now
        self.waiting = None
        if self.desk.dispatch(line) is False:
            self.reset()

    def ack(self, line):
        drag = self.drag
        _, sent, value = drag.inflight
        drag.inflight = None
        now = time.monotonic()
        if (line != "OK " + sent + " captured=true" or now >= min(drag.deadline, self.expire)
                or not 0 <= now - drag.sent_at < 0.500):
            self.reset()
            return
        drag.deadline = now + TTL
        drag.pending_pickup = False
        drag.expected = value
        if drag.queued == value:
            drag.queued = None
        self.next = 0
        self.flush()
        self.v.request()

    def release(self, x, y):
        if self.contact:
            # A delayed pointer release cannot finish a keyboard FLASH.
            if self.v.section.flash_key(self.contact) is None:
                self.release_contact()
            return True
        if self.drag:
            self.motion(x, y)
            if self.drag:
                self.drag.done = True
                self.flush()
            return True
        return False

    def action(self, key):
        if not key.startswith("exec:"):
            return False
        if self.moving() or self.v.modal or (self._pending_draw and not self.v.keys):
            return True
        if key == "exec:arm:0" and self.wanted():
            self.editor.arm()
            return True
        if self.editor.marking and not key.startswith("exec:choose"):
            return True
        if key == "exec:mode:0" and self.wanted():
            self.mode = (self.mode + 1) % 3
            self.v.request()
            return True
        if key.startswith("exec:wing:") and self.wanted():
            change = int(key.split(":")[2])
            before = self.wing
            n = (
                before + change
                if change
                else simpledialog.askinteger(
                    "Wing ID",
                    "Wing  ·  1 – 4369",
                    initialvalue=before,
                    minvalue=1,
                    maxvalue=playback.MAX_WING,
                    parent=self.v.root,
                )
            )
            if n is not None and 1 <= n <= playback.MAX_WING and n != before and self.wanted() == before:
                self.reset()
                self.wing = n
            return True
        if not self.allowed():
            self.v.reject("Vérifier la banque de lecture avant de continuer.")
            return True
        _, action, ident = key.split(":")
        number = int(ident)
        if action == "page":
            before = scope(self.bank)
            n = (
                self.bank.page + number
                if number
                else simpledialog.askinteger(
                    "Page",
                    "Page  ·  1 – 65535",
                    initialvalue=self.bank.page,
                    minvalue=1,
                    maxvalue=65535,
                    parent=self.v.root,
                )
            )
            if (
                n is not None
                and 1 <= n <= 65535
                and self.allowed()
                and scope(self.bank) == before
                and n != self.bank.page
            ):
                self.reset()
                self.v.send(f"PAGE {n}")
            return True
        old = scope(self.bank)
        try:
            if action.startswith("choose") and self.editor.marking and self.wanted():
                self.editor.open(number, int(action[6:]))
                return True
            if action == "assign":
                index = number - self.bank.first_slot
                if not 0 <= index < len(self.bank.strips):
                    raise ValueError
                if self.wanted():
                    self.editor.open(number)
                    return True
                item = self.bank.strips[index]
                value = simpledialog.askstring(
                    "Assign",
                    f"Executor {number+100} · Sequence:Cue   (– pour retirer)",
                    initialvalue=item.target if item else f"{self.v.sequence}:1",
                    parent=self.v.root,
                )
                if value is None:
                    return True
                value = value.strip()
                if value in ("-", "–"):
                    if not item or not messagebox.askyesno(
                        "Assign", f"Retirer {item.target} de cette touche ?", parent=self.v.root
                    ):
                        return True
                    value = None
                if not self.allowed() or scope(self.bank) != old:
                    raise ValueError
                line = self.rights.assign(number, value)
            elif action in ("go", "advance"):
                line = self.rights.next(number) if self.bank.wing else self.rights.go(number)
            elif action in ("start", "padStart"):
                line = self.rights.go(number)
            elif action in ("back", "padBack"):
                line = self.rights.previous(number)
            elif action in ("pause", "padPause"):
                line = self.rights.pause(number)
            elif action == "off":
                line = self.rights.stop(number)
            else:
                return False
            self.desk.dispatch(line)
            self.next = 0
        except ValueError:
            self.v.reject("Cible inchangée, invalide ou périmée. Vérifier la page.")
        return True

    def draw(self, p, v, box):
        self._pixels = v.canvas.winfo_width(), v.canvas.winfo_height()
        self._pending_draw = False
        if self.wanted():
            draw_playbacks(p, self, box)
        elif not self.bank or self.bank.wing is None:
            draw_bank(p, self, box)


def small_cap(p, strip, slot, fn, color, a, y, z, cap):
    """Séparer la cible de la fonction et du temps Temp dans la banque de huit."""
    width, mid = z - a - 7, (a + z) / 2
    size = 13
    if p.face(size).measure(strip.target) > width or cap < 2 * p.face(size).metrics("linespace") + 6:
        size = 10 / p.scale
    face = p.face(size)
    line = face.metrics("linespace")
    temp = strip.pulse == "TEMP"
    number = str(slot + 100)
    first = number + (f"   F{slot}" if fn else "")
    if temp:
        n = (strip.pulse_left + 99) // 100
        clock = f"{n // 10}.{n % 10}s"
        short = f"T{(n + 9) // 10}s"
        # Zone enregistrée 6 × 4 : le minimum de dix pixels limite le texte.
        first = next((label for label in (
            f"{first}   Temp {strip.pulse_left} ms", f"{first}   Temp {clock}",
            f"{number} Temp {clock}", f"{number} T{clock}", f"{number} {short}",
        ) if face.measure(label) <= width), number + short[:-1])
    elif face.measure(first) > width:
        first = number
    # Jamais de préfixe de cue tronqué. La cible reste entière au survol.
    rows = [(first, YELLOW if temp else WHITE)]
    if face.measure(strip.target) <= width:
        rows.append((strip.target, color))
    else:
        sequence = f"S{strip.sequence}"
        rows.append((sequence if face.measure(sequence) <= width else str(strip.sequence), color))
        if cap >= 3 * line + 8 and face.measure(f"C{strip.cue}") <= width:
            rows.append((f"C{strip.cue}", color))
    if cap >= (len(rows)+1) * line + 8:
        rows.append((strip.name or "Sequence " + str(strip.sequence), WHITE))
    if cap >= (len(rows)+1) * line + 10:
        active = f"Cue {strip.active}" if strip.active else "Off"
        rows.append((f"{active}  ·  {strip.mode} {strip.priority}", color))
    step = (cap - 6) / len(rows)
    for j, (label, ink) in enumerate(rows):
        p.txt(mid, y + 4 + (j + 0.5) * step, label, ink, size, width=width)


def draw_bank(p, ctl, box):
    x, y, r, b = box
    s = p.scale
    w = r - x
    h = min(36 * s, (b - y) * 0.23)
    bank = ctl.bank
    page = bank.page if bank else "—"
    title = f"Playbacks   ·   Page {page}" if w >= 465 * s else f"Page {page}"
    buttons = [
        ("exec:page:-1", "◀", 40, False),
        ("exec:page:1", "▶", 40, False),
        ("play:edit", "Edit", 55, False),
    ]
    if ctl.v.screen.quick == "playbacks":
        buttons.append(("screen:done", "×", 43, False))
    if ctl.v.section.enabled and w > 725 * s:
        title += "    ·    Ctrl Go     Alt Flash     Ctrl+Alt Off"
    panels.heading(
        p, (x, y, r, y + h), title, "play:edit", buttons, "wing", GREEN if ctl.allowed() else ORANGE
    )
    y += h
    p.box(x, y, r, b, BLACK)
    if not bank:
        p.txt((x + r) / 2, (y + b) / 2, "Reading playbacks…", DIM, 13, width=w - 8)
        return
    if w < 535 * s or b - y < 207 * s:
        # Compact cue overview. No shortened faders or ambiguous contact pads.
        row = (b - y) / 4
        for i, strip in enumerate(bank.strips):
            a = x + (i % 2) * w / 2
            t = y + (i // 2) * row
            content = (strip.name or strip.target) if strip else "—"
            if strip and strip.pulse == "TEMP":
                content = f"Temp {strip.pulse_left} ms   {content}"
            caption = f"{101+i}   {content}"
            p.button(
                (a, t, a + w / 2, t + row),
                f"exec:assign:{i+1}",
                caption,
                fg=GREEN if strip and strip.active else SOFT,
                size=13,
                tip="Assign · " + caption + (" · " + strip.target if strip else ""),
            )
        return
    stride = w / 8
    for i, strip in enumerate(bank.strips):
        slot = i + 1
        a = x + i * stride
        z = a + stride
        cap = min(100 * s, (b - y) * 0.21)
        ok = strip and strip.live
        color = (
            YELLOW
            if strip and strip.state == "HELD"
            else GREEN if ok else ORANGE if strip and strip.active else SOFT
        )
        target = f"  {strip.target}" if strip else ""
        text = (strip.name or "Sequence " + str(strip.sequence)) if strip else ""
        if strip and strip.pulse == "TEMP":
            text = f"Temp {strip.pulse_left} ms · {text}"
        p.bevel(
            a + 2,
            y + 2,
            z - 2,
            y + cap - 1,
            SELECT if ok else BAR if strip else DARK,
            4,
            color if ok else LINE,
        )
        p.box(a + 4, y + 3, z - 4, y + 6, color if strip and strip.active else DIM)
        label_width = stride * (0.37 if ctl.v.section.enabled else 0.54)
        tight = bool(strip and (p.face(13).measure(target) > label_width
            or cap * 0.28 < p.face(15, True).metrics("linespace")
            or strip.pulse == "TEMP" and p.face(15, True).measure(text) > stride - 12 * s))
        if tight:
            small_cap(p, strip, slot, ctl.v.section.enabled, color, a, y, z, cap)
        else:
            p.txt(a + 10 * s, y + cap * 0.25, slot + 100, WHITE, 14, "w", True, width=stride * 0.4)
        if not tight and ctl.v.section.enabled and stride >= 89 * s:
            p.txt(
                a + stride * 0.45,
                y + cap * 0.25,
                "F" + str(slot),
                "#bfacf8",
                12,
                bold=True,
                width=stride * 0.20,
            )
        if strip and not tight:
            p.txt(
                z - 10 * s,
                y + cap * 0.25,
                target,
                color,
                13,
                "e",
                width=label_width,
            )
            p.txt((z + a) / 2, y + cap * 0.53, text, WHITE, 15, bold=True, width=stride - 12 * s)
            if cap > 59 * s:
                state = "Off" if not strip.active else f"Cue {strip.active}"
                p.txt(
                    (z + a) / 2,
                    y + cap * 0.80,
                    state + "  ·  " + strip.mode + " " + str(strip.priority),
                    color,
                    12,
                    width=stride - 9 * s,
                )
        elif not strip:
            p.txt((z + a) / 2, y + cap * 0.68, "Assign", DIM, 13, width=stride - 9)
        if strip and strip.total:
            p.box(
                a + 2, y + cap - 4, a + 2 + (stride - 4) * (1 - strip.left / strip.total),
                y + cap - 1, GREEN,
            )
        p.region("exec:assign:" + str(slot), (a, y, z, y + cap),
                 f"Assign · {slot+100}{target} · {text}")
        at = y + cap
        p.box(a + 2, at, z - 2, b, EMPTY)
        if not strip:
            continue
        wide = stride >= 110 * s
        tall = b - y > 318 * s
        step = min(43 * s, (b - at) * 0.136)
        bed = b - step * 3
        active_drag = ctl.drag if ctl.drag and ctl.drag.slot == slot else None
        value = (active_drag.point if active_drag and active_drag.point is not None
                 and not active_drag.pending_pickup else strip.fader)
        p.box(a + 3, at + 1, z - 3, bed - 1, DARK)
        mid = (a + z) / 2
        band = min(28 * s, (bed - at) * 0.24)
        p.txt(
            mid,
            at + band / 2,
            (panels.percent(value) + "%"),
            YELLOW if active_drag else color,
            15,
            bold=True,
            width=stride - 5,
        )
        upper, lower = at + band + 9 * s, bed - 14 * s
        track = lower - upper
        if track < 24 * s:
            continue
        p.bevel(mid - 6 * s, upper - 3, mid + 6 * s, lower + 3, BLACK, 3, LINE)
        mark = lower - value * track / 65535
        p.box(mid - 2 * s, mark, mid + 2 * s, lower, GREEN if strip.active else "#6d6d7a")
        for j in range(11):
            yy = lower - j * track / 10
            span = 13 * s if j % 5 == 0 else 8 * s
            p.line(mid + 10 * s, yy, mid + 10 * s + span, yy, color=SOFT if j % 5 == 0 else LINE)
            p.line(mid - 10 * s, yy, mid - 10 * s - span, yy, color=SOFT if j % 5 == 0 else LINE)
            if wide and j % 5 == 0 and tall:
                p.txt(mid + 28 * s, yy, j * 10, DIM, 10, "w")
        sample = active_drag.point if active_drag and active_drag.pending_pickup else strip.sample
        if sample is not None and sample != value:
            pos = lower - sample * track / 65535
            p.line(a + 6 * s, pos, z - 6 * s, pos, color=ORANGE, w=2 * s)
        handle = min(25 * s, stride * 0.34)
        p.bevel(mid - handle, mark - 10 * s, mid + handle, mark + 10 * s, "#93939d", 4, "#111117")
        p.box(mid - handle + 2, mark - 7 * s, mid + handle - 2, mark + 7 * s, "#444450")
        p.line(
            mid - handle + 4, mark, mid + handle - 4, mark, color=YELLOW if active_drag else WHITE, w=2 * s
        )
        p.region("fader:" + str(slot), (a + 3, upper, z - 3, lower), "Fader · " + str(slot + 100))
        for j, op in enumerate(("solo", "flash", "go")):
            t = bed + j * step
            lit = op.upper() == strip.pulse or bool(
                ctl.contact and ctl.contact[1] == slot and op == ctl.contact[3]
            )
            if op == "go":
                p.button(
                    (a + 2, t, a + stride * 0.43, t + step - 1),
                    "exec:off:" + str(slot),
                    "Off",
                    fg=SOFT,
                    size=13,
                )
                p.button(
                    (a + stride * 0.43, t, z - 2, t + step - 1),
                    "exec:go:" + str(slot),
                    "Go",
                    fg=GREEN if ok else WHITE,
                    bg="#2c4539" if ok else BAR,
                    size=15,
                    bold=True,
                )
            else:
                label = op.capitalize()
                if lit and strip.pulse_left and wide:
                    label += f"  {strip.pulse_left/1000:.1f}"
                p.button(
                    (a + 2, t, z - 2, t + step - 1),
                    op + ":" + str(slot),
                    label,
                    fg=BLACK if lit else WHITE,
                    bg=YELLOW if lit else KEY if op == "solo" else BAR,
                    size=14,
                )
