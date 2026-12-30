"""Individual time and phaser parameters, independent from level editing."""

from dataclasses import dataclass, replace
import re

if __package__:
    from . import surface_numeric_pad as pad
    from . import surface_phase as phase
    from . import surface_speed as speed
    from . import surface_steps as wave
    from . import surface_panels as panels
    from .surface_encoder_feed import family
    from .surface_time_link import Scope, LinkTiming
    from .surface_paint import BLACK, WHITE, SOFT, YELLOW, SELECT, RED, DIM, DARK, LINE
    from .surface_sequence import duration
else:
    import surface_numeric_pad as pad
    import surface_phase as phase
    import surface_speed as speed
    import surface_steps as wave
    import surface_panels as panels
    from surface_encoder_feed import family
    from surface_time_link import Scope, LinkTiming
    from surface_paint import BLACK, WHITE, SOFT, YELLOW, SELECT, RED, DIM, DARK, LINE
    from surface_sequence import duration

LIMIT = 2**32 - 1
COLORS = {
    "FADE": "#40da71",
    "DELAY": "#ffa959",
    "PHASE": phase.COLOR,
    speed.SPEED: "#99d6ff",
    speed.MASTER: "#b9beff",
    speed.MEASURE: "#62d7c8",
    **wave.COLORS,
}
BUTTONS = {"bar:fade": "FADE", "bar:delay": "DELAY"}
PREFIX = "time:"
EDIT = "ptime:edit:"
KEYS = {
    "PHASE": "pphase:",
    speed.SPEED: "pspeed:",
    speed.MASTER: "psmaster:",
    speed.MEASURE: "pmeasure:",
    wave.ACCEL: "paccel:",
    wave.DECEL: "pdecel:",
    wave.WIDTH: "pwidth:",
    wave.TRANSITION: "ptransition:",
}
EDITS = (EDIT, *(name + "edit:" for name in KEYS.values()))


def feedback(fields):
    if fields[:2] in (["OK", "PSTEP"], ["OK", "PCSTEP"]):
        return wave.feedback(fields)
    if len(fields) >= 2 and fields[1] in ("PSPEED", "PSMASTER", "PMEASURE"):
        return speed.feedback(fields)
    if fields[:2] == ["OK", "PPHASE"]:
        return phase.feedback(fields)
    if len(fields) < 5 or fields[:2] != ["OK", "PTIME"] or fields[2] not in ("FADE", "DELAY"):
        return None

    def value(raw):
        if raw == "OFF":
            return "Off"
        if len(raw) > 10 or not raw.isascii() or not raw.isdigit() or int(raw) > LIMIT:
            raise ValueError()
        return duration(int(raw)) + " s"

    try:
        times = value(fields[4])
        tail = fields[5:]
        if tail[:1] == ["THRU"]:
            times += " → " + value(tail[1])
            tail = tail[2:]
        if tail[:1] == ["FILTER"]:
            name = f"AtFilter × {len(tail[1].split(','))}"
        elif tail[:1] == ["FEATURE"]:
            name = "Feature"
        else:
            name = panels.LABELS.get(fields[3], fields[3])
    except (IndexError, ValueError):
        return None
    return fields[2].title() + " · " + name + " · " + times


def seconds(value):
    """The encoder shows seconds. Never round to a different millisecond."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,7}(?:[.][0-9]{1,3})?", value):
        raise ValueError("Secondes · 3 décimales maximum")
    whole, _, tail = value.partition(".")
    ms = int(whole) * 1000 + int(tail.ljust(3, "0"))
    if ms > LIMIT:
        raise ValueError("Maximum 4 294 967.295 s")
    return ms


@dataclass(frozen=True)
class Target:
    process: object
    revision: int
    first: int
    selected: int
    blind: bool
    bank: tuple
    attr: str
    layer: str
    scope: Scope
    active: int | None
    origin: int | wave.Slope | None
    phase_bank: str | None = None
    kind: str | None = None
    velocity: speed.Speed | None = None
    step: int | None = None
    wave: "wave.Wave | wave.Cycle | None" = None
    preview: tuple | None = None

    @classmethod
    def current(cls, v, attr, *, allow_wait=False):
        t = v.timing
        if (
            not t.layer
            or not v.live
            or v.guard.active
            or v.keys
            or not v.encoders
            or not v.display.state.screen_encoder
            or not v.data.selected
        ):
            return None
        row = v.knobs.timing(attr)
        if row is None and not (allow_wait and v.knobs.timing_assigned(attr)):
            return None
        d = v.data
        return cls(
            v.process,
            d.revision,
            d.first,
            d.selected,
            d.blind,
            (v.screen.views.screen, v.screen.views.panes, v.feature, v.bank, v.context()),
            attr,
            t.layer,
            t.links.snapshot(),
            row.active if row else None,
            t.value(row),
            t.phase_bank,
            row.kind if row and t.phaser else None,
            row if isinstance(row, speed.Speed) else None,
            t.step if t.is_step else None,
            row if isinstance(row, (wave.Wave, wave.Cycle)) else None,
            v.audition.identity() if t.is_step else None,
        )

    def matches(self, current):
        if current is None:
            return False
        if self.active is None:
            return replace(current, active=None, origin=None, kind=None, velocity=None, wave=None) == self
        return current == self

    @property
    def group(self):
        return self.scope.mode == "Feature" and len(family(self.attr)) > 1

    def command(self, start, end=None, *, both=False):
        if self.active is None:
            raise ValueError("Lecture en attente · confirmer après réception")
        if self.layer in wave.LAYERS:
            return wave.command(self, start, end, both)
        if self.layer == "PHASE":
            return phase.command(self, start, end)
        if self.layer in speed.LAYERS:
            return speed.command(self, start, end)
        if start is None:
            if end is not None:
                raise ValueError("Off retire un temps individuel")
            text = "OFF"
        else:
            if (
                self.active != 1
                and self.scope.mask is None
                and not (self.group and (self.scope.active or self.scope.multi))
            ):
                raise ValueError(f"Activer {self.attr} sur la sélection avant de régler ce temps")
            if any(
                type(n) is not int or not 0 <= n <= LIMIT for n in ([start] if end is None else [start, end])
            ):
                raise ValueError("Temps hors limites")
            text = str(start) + ("" if end is None else f" THRU {end}")
        return f"PROGEDIT {self.revision} PTIME {self.layer} {self.attr} {text}" + self.scope.options(
            self.group
        )


@dataclass
class Drag:
    target: Target
    x: float
    y: float
    fine: bool
    size: tuple
    moved: bool = False
    preview: int | wave.Slope | None = None
    invalid: bool = False


class Timing:
    def __init__(self, v):
        self.v = v
        self.layer = None
        self.time_links = LinkTiming(v)
        self.phase_links = LinkTiming(v, "Link Phaser")
        self.last_step = wave.TRANSITION
        self.step = 1
        self.slope_mode = "P"
        self.both = False
        self.selecting = 0
        self.last_overall = "PHASE"
        self.rate_unit = speed.ENCODER_UNITS[0]
        self.drag = self.target = self.all_shown = None

    @property
    def is_phase(self):
        return self.layer == "PHASE"

    @property
    def overall(self):
        return self.layer in speed.OVERALL

    @property
    def is_step(self):
        return self.layer in wave.LAYERS

    @property
    def is_slope(self):
        return self.layer in wave.SLOPES

    @property
    def phaser(self):
        return self.overall or self.is_step

    @property
    def phase_bank(self):
        return ("REL" if self.v.relative else "ABS") if self.phaser else None

    def value(self, row):
        if row is None:
            return None
        if self.is_step:
            return row.layer(self.layer, self.step) if isinstance(row, (wave.Wave, wave.Cycle)) else None
        return row.layer(self.layer)

    @property
    def prefix(self):
        return KEYS.get(self.layer, "ptime:")

    @property
    def name(self):
        return speed.NAMES.get(self.layer, self.layer.title()) if self.layer else ""

    @property
    def unit(self):
        if self.is_step:
            return "%"
        if self.layer == speed.SPEED:
            return speed.RATE_SUFFIX[self.rate_unit]
        return speed.UNITS.get(self.layer, "s")

    def cycle_rate_unit(self):
        if self.layer != speed.SPEED or self.target is not None or self.drag or self.links.visible:
            return
        units = speed.ENCODER_UNITS
        self.rate_unit = units[(units.index(self.rate_unit) + 1) % len(units)]
        self.v.feedback = "Speed   ·   " + self.input_hint
        self.v.request()

    @property
    def input_hint(self):
        return {
            **wave.HINTS,
            "PHASE": "Phase en degrés",
            speed.SPEED: speed.RATE_HINT[self.rate_unit],
            speed.MASTER: "Source de vitesse",
            speed.MEASURE: "Battements par tour, de 1 à 64",
        }.get(self.layer, "Temps en secondes")

    @property
    def links(self):
        return self.phase_links if self.phaser else self.time_links

    def reset(self):
        self.layer = None
        self.last_overall = "PHASE"
        self.rate_unit = speed.ENCODER_UNITS[0]
        self.time_links.reset()
        self.phase_links.reset()
        self.step = 1
        self.last_step = wave.TRANSITION
        self.cancel()

    def cancel(self):
        self.links.close()
        self.both = False
        self.selecting = 0
        self.drag = self.target = self.all_shown = None
        if self.v.modal == "timing":
            self.v.modal = None
            self.v.focused = None
            self.v.request()

    def choose(self, layer):
        v = self.v
        if layer and (not v.encoders or not v.display.state.screen_encoder):
            return
        if layer in wave.LAYERS and not self.is_step:
            self.step = 1
        self.cancel()
        self.layer = layer
        v.align.reset()
        v.knobs.reset()
        if layer:
            if self.is_step:
                self.last_step = layer
                v.feedback = f"Phaser Steps   ·   Step {self.step}   ·   {self.input_hint}"
            elif self.overall:
                self.last_overall = layer
                v.feedback = f"Phaser Overall   ·   {self.name} {self.phase_bank.title()}   ·   {self.unit}"
            else:
                v.feedback = layer.title() + "   ·   Temps individuels en secondes"
            v.shade = COLORS[layer]
        v.request()

    @property
    def feature(self):
        return self.links.mode == "Feature"

    def linked(self):
        self.links.cycle()

    def step_range(self):
        """Use the largest pattern visible in the current bank of the first fixture."""
        v = self.v
        if not (self.is_step and v.live and v.data and v.data.selected):
            return 0, None
        n = panels.encoder_capacity(v)
        group = panels.available_groups(v.data)[v.feature][1]
        best = 0, None
        for attr in group[n * v.bank : n * (v.bank + 1)]:
            item = v.knobs.timing(attr)
            size = item.count if isinstance(item, wave.Cycle) else 2 if item and item.kind == "H" else 0
            if size > best[0]:
                best = size, attr
        return best

    def step_caption(self):
        count = self.step_range()[0]
        if count and self.step > count:
            return f"Step {self.step}*"
        return f"Step {self.step} / {count or '–'}"

    def select_step(self, index):
        self.cancel()
        self.step = index
        self.v.knobs.reset()
        self.v.feedback = f"Step {index}   ·   {self.name}   ·   {self.phase_bank.title()}"
        self.v.request()

    def all_target(self):
        """First readable step in this encoder bank, never a Width/All Off shortcut."""
        if self.layer not in (*wave.SLOPES, wave.TRANSITION):
            return None
        v = self.v
        n = panels.encoder_capacity(v)
        attrs = panels.available_groups(v.data)[v.feature][1]
        for attr in attrs[v.bank * n : (v.bank + 1) * n]:
            t = Target.current(v, attr)
            if t and t.origin is not None and t.wave:
                if isinstance(t.wave, wave.Cycle):
                    if t.step <= t.wave.count:
                        return t
                elif t.wave.kind == "H" and not t.scope.multi:
                    return t
        return None

    def _all_steps(self):
        if self.v.modal or self.target or self.drag or self.links.visible:
            return
        t = self.all_target()
        if not t or t != self.all_shown:
            self.v.reject("All · vérifie la couche, la sélection et les pas de la banque affichée.")
            return
        self.open(t.attr)
        if t != self.target:
            self.cancel()
            self.v.reject("La cible a changé. Rouvre la saisie.")
            return
        # A prefilled value could erase every exception with just Return.
        # All exists solely in this pad, until cancellation or explicit apply.
        self.strings[0] = ""
        self.pick(0)
        self.action("time:both")

    def step_key(self, key):
        if not self.is_step:
            return
        if key == "bar:step_all":
            self._all_steps()
        elif key in ("bar:step_prev", "bar:step_next", "bar:step_pick", "bar:step_flip"):
            size, attr = self.step_range()
            if not size:
                self.v.reject("Sélectionner un mouvement et attendre la lecture des pas.")
            elif key == "bar:step_pick":
                self.open(attr, selecting=size)
            else:
                delta = -1 if key == "bar:step_prev" else 1
                self.select_step(1 if self.step > size else (self.step - 1 + delta) % size + 1)
        elif key in ("bar:step_abs", "bar:step_rel"):
            self.v.relative = key == "bar:step_rel"
            self.step = 1
            self.choose(self.layer)
        elif key in ("bar:step_width", "bar:step_transition", "bar:step_accel", "bar:step_decel"):
            self.overall_key(key)
        elif key == "bar:step_audition":
            self.v.audition.action("bar:steps")
        elif key == "bar:step_editor":
            self.v.desk.open_motion()

    def pick_step(self, token):
        if token == "apply":
            if not self.target.matches(Target.current(self.v, self.target.attr)):
                self.error = "Sélection modifiée · rouvrir le choix du pas"
                return
            raw = self.strings[0]
            if (
                self.overflow[0]
                or not re.fullmatch(r"[0-9]{1,2}", raw)
                or not 1 <= int(raw) <= self.selecting
            ):
                self.error = f"Choisir un pas de 1 à {self.selecting}"
                return
            self.select_step(int(raw))
        elif token in ("step_first", "step_prev", "step_next", "Last"):
            raw = self.strings[0]
            current = (
                int(raw)
                if re.fullmatch(r"[0-9]{1,2}", raw) and 1 <= int(raw) <= self.selecting
                else self.step
            )
            val = {
                "step_first": 1,
                "step_prev": (current - 2) % self.selecting + 1,
                "step_next": current % self.selecting + 1,
                "Last": self.selecting,
            }[token]
            self.strings[0] = str(val)
            self.overflow[0] = False
            self.pick(0)
        elif token == "first":
            self.pick(0)
        elif (
            token in ("clear", "back", "del", "left", "right", "home", "end")
            or len(token) == 1
            and token.isprintable()
        ):
            value, cursor = pad.cursor_edit(self.strings[0], self.cursor, self.selected, token)
            if len(value) > 8:
                self.overflow[0] = True
                self.error = "Saisie trop longue"
                return
            if value != self.strings[0] or token == "clear":
                self.overflow[0] = False
            self.strings[0], self.cursor, self.selected = value, cursor, False
            if value and not re.fullmatch(r"[0-9]{1,2}", value):
                self.error = "Numéro de pas invalide"

    def overall_key(self, key):
        v = self.v
        wanted = {
            "bar:phase_angle": "PHASE",
            "bar:phase_speed": speed.SPEED,
            "bar:phase_master": speed.MASTER,
            "bar:phase_measure": speed.MEASURE,
            "bar:step_accel": wave.ACCEL,
            "bar:step_decel": wave.DECEL,
            "bar:step_transition": wave.TRANSITION,
            "bar:step_width": wave.WIDTH,
        }[key]
        if self.layer != wanted:
            self.choose(wanted)
            return
        attrs = panels.available_groups(v.data)[v.feature][1]
        n = panels.encoder_capacity(v)
        targets = [a for a in attrs[v.bank * n : (v.bank + 1) * n] if v.knobs.timing(a) is not None]
        if not targets:
            v.reject("Sélectionner des projecteurs et attendre la lecture des encodeurs.")
            return
        first = next((a for a in targets if self.read(a)[0] is not None), targets[0])
        self.open(first)

    def intent(self, key=None):
        if key == "bar:step_all":
            return self.all_shown, self.all_target()
        if key in ("bar:step_prev", "bar:step_next", "bar:step_pick", "bar:step_flip"):
            count, attr = self.step_range()
            return count, Target.current(self.v, attr) if attr else None
        if self.target is None:
            return None
        return (
            self.target,
            tuple(self.strings),
            tuple(self.overflow),
            self.off,
            self.thru,
            self.side,
            self.cursor,
            self.selected,
            self.menu.choice if self.menu else None,
            self.both,
            self.slope_mode if self.is_slope else None,
            self.selecting,
        )

    def _size(self):
        c = self.v.canvas
        return c.winfo_width(), c.winfo_height()

    def press(self, key, event):
        if key == "bar:link" and self.layer:
            return self.links.press(event)
        if not (key or "").startswith(EDITS):
            return False
        if not self.layer or not key.startswith(self.prefix):
            return True
        attr = key.rsplit(":", 1)[-1]
        target = Target.current(self.v, attr, allow_wait=True)
        if target is None:
            self.v.reject("Sélectionner des projecteurs et attendre la lecture des encodeurs.")
            return True
        wheel = self.v.wheels.get(attr)
        fine = bool(getattr(event, "state", 0) & 1)
        if wheel:
            x, y, r = wheel
            fine |= (0.73 * r) ** 2 <= (event.x - x) ** 2 + (event.y - y) ** 2 <= (1.23 * r) ** 2
        self.drag = Drag(target, event.x, event.y, fine, self._size())
        return True

    def motion(self, x, y):
        if self.links.motion(x, y):
            return True
        d = self.drag
        if d is None:
            return False
        if not d.invalid:
            d.invalid = (
                self.v.modal is not None
                or self._size() != d.size
                or not d.target.matches(Target.current(self.v, d.target.attr, allow_wait=True))
            )
        dx, dy = x - d.x, d.y - y
        if d.target.active is None and max(abs(dx), abs(dy)) >= 5:
            d.invalid = True
        if d.invalid:
            d.preview = None
        elif d.moved or max(abs(dx), abs(dy)) >= 5:
            d.moved = True
            steps = round(dx if abs(dx) > abs(dy) else dy)
            if d.target.layer == "PHASE":
                d.preview = phase.motion(d.target.origin, steps, d.fine)
            elif d.target.layer in wave.SLOPES:
                if isinstance(d.target.origin, wave.Slope):
                    d.preview = d.target.origin.drag(steps, d.fine)
            elif d.target.layer in wave.LAYERS:
                if d.target.origin is not None and d.target.wave:
                    increment = int(steps / 5) if d.fine else steps
                    high = d.target.wave.limit(d.target.layer)
                    d.preview = (
                        max(0, min(high, round(d.target.origin) + increment))
                        if increment
                        else d.target.origin
                    )
            elif d.target.layer == speed.MASTER:
                # Never change a master on a wheel slip.
                d.invalid = True
            elif d.target.layer == speed.MEASURE:
                if d.target.origin is not None:
                    movement = int(steps / (15 if d.fine else 5))
                    d.preview = max(1, min(64, d.target.origin + movement))
            elif d.target.layer == speed.SPEED:
                if d.target.origin is not None and 1 <= d.target.origin <= speed.TOP:
                    d.preview = max(1, min(speed.TOP, d.target.origin + steps * (1 if d.fine else 100)))
            else:
                value = (d.target.origin or 0) + steps * (1 if d.fine else 10)
                d.preview = max(0, min(LIMIT, value))
        self.v.request()
        return True

    def release(self, x, y):
        if self.links.release(x, y):
            return True
        d = self.drag
        if not d:
            return False
        self.motion(x, y)
        self.drag = None
        v = self.v
        v.focused = None
        if d.invalid:
            v.reject(
                "Toucher la roue pour choisir la source."
                if d.target.layer == speed.MASTER
                else "Geste annulé · la couche ou la sélection a changé."
            )
        elif d.moved:
            if d.target.layer == "PHASE" and d.preview is None:
                v.reject("Le premier projecteur n’a pas de phaser sur cette couche.")
            elif d.target.layer == speed.MEASURE and d.preview is None:
                v.reject("Le premier appareil n’a pas de mesure réglable.")
            elif d.target.layer == speed.SPEED and d.preview is None:
                v.reject("Pas de vitesse réglable à la roue. Relire le premier appareil.")
            elif d.target.layer in wave.LAYERS:
                if d.preview is None:
                    v.reject("Choisir un pas disponible.")
                elif d.preview != d.target.origin and d.target.matches(Target.current(v, d.target.attr)):
                    self.prepare_step(d.target.attr, wave.entry(d.preview))
            elif d.preview is not None and d.preview != d.target.origin:
                self._send(d.target, d.preview)
        elif v.paint.at(x, y)[0] == self.prefix + "edit:" + d.target.attr:
            self.open(d.target.attr, allow_wait=True)
        v.request()
        return True

    def prepare_step(self, attr, code):
        # A transition can invert the live direction of the two ramps.
        # Even a wheel or quick key must pass through the visible confirmation.
        self.open(attr)
        if self.target is not None:
            if code == "OFF":
                self.action("time:off")
            else:
                self.strings[0] = code
                self.pick(0)
                self.v.request()

    def open(self, attr, *, allow_wait=False, selecting=0):
        v = self.v
        self.target = t = Target.current(v, attr, allow_wait=allow_wait and not self.is_step)
        if t is None:
            v.reject("Relire les encodeurs de la sélection.")
            return
        if (
            self.is_slope
            and not selecting
            and t.origin is None
            and not isinstance(t.wave, wave.Cycle)
            and t.selected == 1
            and not t.group
            and t.scope.mask is None
        ):
            self.target = None
            v.reject("Choisir un cycle ou une onde PHASER absolue à deux pas")
            return
        self.selecting = selecting
        self.slope_mode = (t.origin.mode or "P") if isinstance(t.origin, wave.Slope) else "P"
        self.menu = speed.MasterMenu() if t.layer == speed.MASTER else None
        self.both = False
        if self.selecting:
            raw = str(t.step)
        elif t.origin is None or self.menu:
            raw = ""
        elif self.is_step:
            raw = wave.entry(t.origin)
        elif t.layer == speed.SPEED:
            raw = speed.entry_text(t.origin, self.rate_unit) if 1 <= t.origin <= speed.TOP else ""
        else:
            raw = str(t.origin) if self.is_phase or t.layer == speed.MEASURE else duration(t.origin)
        self.strings = [raw, ""]
        self.overflow = [False, False]
        self.side = 0
        self.thru = self.off = False
        self.error = ""
        self.pick(0)
        v.modal = "timing"
        v.focused = None
        v.request()

    def pick(self, i):
        if self.layer == wave.WIDTH:
            self.both = False
        self.side = i
        self.cursor = len(self.strings[i])
        self.selected = bool(self.cursor)
        self.off = False
        self.error = ""

    def _send(self, t, start, end=None):
        v = self.v
        try:
            current = Target.current(v, t.attr, allow_wait=True)
            if not t.matches(current):
                raise ValueError("Sélection ou programmeur modifié · rouvrir la saisie")
            cmd = current.command(start, end, both=self.both)
        except ValueError as exc:
            if v.modal == "timing":
                self.error = str(exc)
                v.request()
            else:
                v.reject(str(exc))
            return
        self.cancel()
        v.send(cmd)

    def _parse(self, text):
        if self.is_slope:
            return wave.Slope.input(self.slope_mode, text)
        if self.is_step:
            return wave.percent(text, self.layer)
        if self.layer == speed.MEASURE:
            return speed.parse_measure(text)
        if self.layer == speed.SPEED:
            return speed.parse_input(text, self.rate_unit)
        return phase.degrees(text) if self.is_phase else seconds(text)

    def action(self, key):
        if self.links.visible:
            self.links.action(key)
            return
        if not key.startswith(PREFIX) or not self.target or self.v.modal != "timing":
            return
        token = key[len(PREFIX) :]
        self.error = ""
        if token == "close":
            self.cancel()
            return
        if self.selecting:
            self.pick_step(token)
            self.v.request()
            return
        if self.menu:
            self.menu.action(self, token)
            return
        if token == "apply":
            try:
                if not self.off and (self.overflow[0] or self.thru and self.overflow[1]):
                    raise ValueError("Saisie trop longue · corriger le champ")
                parse = self._parse
                start = None if self.off else parse(self.strings[0])
                end = parse(self.strings[1]) if self.thru else None
            except ValueError as exc:
                self.error = str(exc)
            else:
                self._send(self.target, start, end)
        elif self.is_slope and token in ("proportional", "free"):
            self.slope_mode = "P" if token == "proportional" else "F"
            if self.off:
                self.pick(0)
        elif self.is_slope and token in ("flat", "linear", "steep"):
            self.strings[0] = {"flat": "-100", "linear": "0", "steep": "200"}[token]
            self.overflow[0] = False
            self.pick(0)
        elif self.is_step and token in ("Half", "Full", "25%", "50%", "100%"):
            self.strings[0] = {"Half": "50", "Full": "100"}.get(token, token[:-1])
            self.overflow[0] = False
            self.pick(0)
        elif self.layer == wave.WIDTH and token == "all_off" and self.cycle_width():
            active = not self.both
            self.pick(0)
            self.both = self.off = active
        elif self.layer == wave.WIDTH and token.startswith("width_pin:") and self.cycle_width():
            t = self.target
            if not t.matches(Target.current(self.v, t.attr)):
                self.error = "Sélection modifiée · rouvrir la saisie"
            elif isinstance(t.wave, wave.Cycle) and t.wave.widths:
                for pin in t.wave.widths.pins:
                    if token == "width_pin:" + str(pin.step):
                        self.select_step(pin.step)
                        return
        elif self.is_slope and (token == "common" or token.startswith("slope_pin:")):
            t = self.target
            if not t.matches(Target.current(self.v, t.attr)):
                self.error = "Sélection modifiée · rouvrir la saisie"
            elif isinstance(t.wave, wave.Cycle):
                if token == "common":
                    common = t.wave.lane(t.layer).common
                    self.strings[0] = wave.entry(common)
                    self.overflow[0] = False
                    self.pick(0)
                    self.slope_mode = common.mode or "P"
                    self.off = not common.mode
                else:
                    for direction, index, _ in self.pins(t):
                        if token == f"slope_pin:{direction}:{index}":
                            if direction != self.layer:
                                self.choose(direction)
                            self.select_step(index)
                            return
        elif (self.is_slope or self.layer == wave.TRANSITION) and token == "both":
            self.both = not self.both
        elif self.is_step and token == "thru":
            self.error = "Un seul pourcentage par geste"
        elif self.layer == speed.MEASURE and token in ("Steps", "2beats", "4beats"):
            self.strings[0] = "Steps" if token == "Steps" else token[0]
            self.overflow[0] = False
            self.pick(0)
        elif self.layer == speed.MEASURE and token == "thru":
            self.error = "Measure · un nombre de temps pour toute la sélection"
        elif token == "thru":
            if self.off or not self.thru and self.target.selected < 2:
                self.error = "Thru demande plusieurs projecteurs"
            else:
                self.thru = not self.thru
                self.pick(int(self.thru))
        elif self.is_phase and token in ("forward", "reverse"):
            if self.target.selected < 2:
                self.error = "Thru demande plusieurs projecteurs"
            else:
                self.thru = True
                self.strings = [str(n) for n in phase.endpoints(token)]
                self.pick(1)
        elif self.is_phase and token == "180°":
            self.strings[self.side] = "180"
            self.pick(self.side)
        elif self.is_phase and token == "off":
            self.error = "Phase · degrés entiers de 0 à 360"
        elif token == "off":
            self.thru = False
            self.pick(0)
            self.off = True
        elif token == "first":
            self.pick(0)
        elif token == "last" and self.thru:
            self.pick(1)
        elif token in ("clear", "back", "del", "left", "right", "home", "end") or (
            len(token) == 1 and token.isprintable()
        ):
            if self.off:
                self.pick(0)
            if self.layer == speed.MEASURE and self.strings[0] == "Steps":
                self.selected = True
                if token in ("left", "right", "home", "end"):
                    return
            value, cursor = pad.cursor_edit(self.strings[self.side], self.cursor, self.selected, token)
            # Keep an invalid decimal or fourth digit visible. Dropping it could
            # turn 12.5 into 125 or 2700 into 270 when Please is pressed.
            if len(value) <= (16 if self.layer == speed.SPEED else 11):
                if value != self.strings[self.side] or token == "clear":
                    self.overflow[self.side] = False
                self.strings[self.side] = value
                self.cursor = cursor
                self.selected = False
                if self.is_slope:
                    if value and value != "-":
                        try:
                            self._parse(value)
                        except ValueError as exc:
                            self.error = str(exc)
                elif any(letter not in "0123456789." for letter in value):
                    self.error = "Caractère invalide · corriger la valeur"
                elif self.is_step and value:
                    try:
                        wave.percent(value, self.layer)
                    except ValueError as exc:
                        self.error = str(exc)
                elif self.layer == speed.MEASURE and value:
                    try:
                        speed.parse_measure(value)
                    except ValueError as exc:
                        self.error = str(exc)
                if self.is_phase and value:
                    try:
                        phase.degrees(value)
                    except ValueError as exc:
                        self.error = str(exc)
            else:
                self.overflow[self.side] = True
                self.error = "Saisie trop longue"
        self.v.request()

    def key(self, event):
        k = event.keysym.lower()
        if self.links.visible:
            return self.links.key(k)
        if self.layer == speed.MEASURE and k == "s":
            self.action("time:Steps")
            return "break"
        if self.layer == speed.MASTER and k in ("f", "t"):
            self.action("time:clock:" + ("FREE" if k == "f" else "TC"))
            return "break"
        token = {
            "escape": "close",
            "return": "apply",
            "kp_enter": "apply",
            "backspace": "back",
            "delete": "del",
            "period": ".",
            "comma": ".",
            "kp_decimal": ".",
            "kp_separator": ".",
            "minus": "-",
            "kp_subtract": "-",
            "plus": "+",
            "kp_add": "+",
            "slash": "/",
            "kp_divide": "/",
            "asterisk": "*",
            "kp_multiply": "*",
            "space": " ",
            "t": "thru",
            "o": "off",
            "tab": "last" if self.side == 0 and self.thru else "first",
        }.get(k, k.removeprefix("kp_"))
        # An unsupported printable symbol belongs to the entry. Dropping a
        # sign, an exponent or an operator could commit a different number.
        char = getattr(event, "char", "")
        if token == k and len(char) == 1 and char.isprintable() and k not in ("s", "t", "o"):
            token = char
        if token == "−":
            token = "-"
        self.action(PREFIX + token)
        return "break"

    def draw(self, p, box):
        if self.links.visible:
            self.links.draw(p, box)
            return
        v, t = self.v, self.target
        if t is None:
            self.cancel()
            return
        self.p = p
        x0, y0, x1, y1 = box
        s = p.scale
        w = min(547 * s, x1 - x0 - 12 * s)
        h = min(498 * s, y1 - y0 - 12 * s)
        x, y = (x1 + x0 - w) * 0.5, (y0 + y1 - h) * 0.5
        r, b = x + w, y + h
        p.region(PREFIX + "close", box, "Annuler la saisie")
        p.box(x - 4, y - 4, r + 4, b + 4, BLACK)
        p.box(x, y, r, b, DARK, LINE)
        p.region("blank", (x, y, r, b))
        title = panels.LABELS.get(t.attr, t.attr) + "   ·   " + self.name
        if self.selecting:
            title = f"Step   ·   {t.phase_bank.title()}   ·   1 – {self.selecting}"
        elif self.is_step:
            target = "All" if self.both else str(t.step)
            title += f" {t.phase_bank.title()}   ·   Step {target}   ·   " + ("Blind" if t.blind else "Live")
        elif self.overall:
            title += " " + t.phase_bank.title()
        if not self.selecting and (t.group or t.scope.mask is not None or t.scope.active or t.scope.multi):
            title += "   ·   " + t.scope.label
        # Keep the scope (including Active and Multi) visible on each
        # platform. X11's bold face can be wider than its macOS counterpart.
        available = w - 2 - round(40 * s) - 41 * s
        face = p.face(14, True)
        if face.measure(title) > available:
            title = title.replace("   ·   ", " · ")
        if face.measure(title) > available:
            parts = title.split(" · ")
            splits = [(" · ".join(parts[:i]), " · ".join(parts[i:])) for i in range(1, len(parts))]
            if splits:
                title = "\n".join(min(splits, key=lambda pair: max(map(face.measure, pair))))
        panels.heading(
            p,
            (x + 1, y + 1, r - 1, y + 0.09 * h),
            title,
            "blank",
            ((PREFIX + "close", "×", 40, False),),
            "wheel",
        )
        x += 5 * s
        r -= 5 * s
        b -= 4 * s
        colour = COLORS[t.layer]
        p.box(x, y + 0.092 * h, r, y + 0.099 * h, colour)
        current = Target.current(v, t.attr, allow_wait=True)
        stale = not t.matches(current)
        waiting = not stale and current.active is None
        if not stale and not waiting:
            t = current
        tip = f"Fixture {t.first}    ·    {t.selected} sél.    ·    " + ("Blind" if t.blind else "Live")
        if t.scope.mask is not None:
            tip = f"At Filter   ·   {len(t.scope.mask)} attributs   ·   {t.selected} sél." + (
                "   ·   Blind" if t.blind else ""
            )
        elif self.is_step:
            if t.wave:
                tip += "   ·   " + t.wave.detail(t.layer, t.step) + (" · Inactif" if t.active == 2 else "")
        elif self.is_phase:
            tip += "    ·    " + phase.description(t.kind) + (" · Inactif" if t.active == 2 else "")
        elif self.overall:
            if t.velocity:
                tip += "   ·   " + t.velocity.description() + (" · Inactif" if t.active == 2 else "")
        elif t.active != 1:
            tip = "Valeur inactive   ·   Off pour retirer le temps"
        if t.origin is not None and not self.menu:
            tip += "    ·    " + self.caption(t.origin, t.attr)
        if self.selecting:
            tip = "Choix du pas   ·   Lecture inchangée"
        elif self.is_step and not self.is_slope and t.origin is not None and not wave.entry(t.origin):
            tip = f"Actuel {wave.display(t.origin)} %  ·  Entrer un entier pour modifier"
        if waiting:
            tip = "Lecture en cours   ·   Saisie possible"
        if stale:
            tip = "Sélection modifiée   ·   Rouvrir le pavé"
        p.txt(
            (x + r) / 2,
            y + 0.144 * h,
            tip if stale else self.error or tip,
            RED if stale or self.error else SOFT,
            13,
            width=r - x - 8,
        )
        if self.menu:
            self.menu.draw(self, (x, y + 0.184 * h, r, b), t, stale or waiting, waiting)
            return
        k = (r - x) / 5
        font = round(min(16 * s, h * 0.048))
        row = y + 0.184 * h
        if self.is_step and not self.selecting:
            if self.is_slope:
                row = self.draw_slopes(t, x, r, row, h, stale or waiting)
                if isinstance(t.wave, wave.Cycle):
                    row = self.draw_slope_pins(t, x, r, row, h, stale or waiting)
                if self.both and isinstance(t.wave, wave.Cycle):
                    message = f"All   ·   Effacer les exceptions {self.name} à la validation"
                elif self.off:
                    message = "Off   ·   Reprendre la pente d’origine"
                elif self.slope_mode == "F":
                    message = "Free   ·   La courbe peut dépasser les niveaux des pas"
                else:
                    message = "Proportional   ·   Pente liée à l’écart entre les niveaux"
                if not t.blind:
                    message = "Direct   ·   " + message
            elif isinstance(t.wave, wave.Cycle) and t.layer == wave.WIDTH:
                row = self.draw_widths(p, t, x, r, row, h, stale or waiting)
                message = (
                    "All Off · retirer toutes les largeurs"
                    if self.both
                    else (
                        "Pas absent · Off retire sa largeur mémorisée"
                        if t.step > t.wave.count
                        else (
                            "Deux largeurs suspendues · libérer un pas avec Off"
                            if t.wave.widths and t.wave.widths.state == "HOLD"
                            else f"Total {t.wave.limit(t.layer)} %   ·   Les pas libres se répartissent le reste"
                        )
                    )
                )
                if not t.blind:
                    message = "Direct   ·   " + message
            elif isinstance(t.wave, wave.Cycle):
                p.txt((x + r) / 2, row + h * 0.021, t.wave.summary(), SOFT, 12, width=r - x - 8)
                row += h * 0.044
                message = (
                    "All efface les exceptions" if self.both else "Le sens peut changer sur tous les pas"
                )
                if not t.blind:
                    message = "Direct   ·   " + message
            elif t.layer == wave.TRANSITION:
                message = "Le sens peut changer sur les deux pas"
                if not t.blind:
                    message = "Direct · niveau susceptible de changer sur les deux pas"
            elif t.wave and t.wave.kind == "H":
                message = f"Pas 1 + 2 = {t.wave.limit(t.layer)} %   ·   Largeurs complémentaires"
            else:
                message = "Width en % du battement   ·   Largeurs complémentaires"
            p.txt((x + r) / 2, row + h * 0.033, message, YELLOW, 13, width=r - x - 8)
            row += h * 0.07
        end = row + 0.105 * h
        split = x + 2 * k
        if self.thru:
            fields = ((x, split, 0), (split + k, r, 1))
            p.txt(split + k / 2, (row + end) / 2, "Thru", YELLOW, 14, width=k)
        else:
            fields = ((x, r, 0),)
        for l, z, i in fields:
            label = "Off" if self.off else self.strings[i]
            if i == self.side:
                pad.input_bar(
                    p,
                    (l, row, z, end),
                    label,
                    self.cursor,
                    self.selected or self.off,
                    font + 3,
                    (
                        "Step"
                        if self.selecting
                        else ("natif" if self.phaser else "hérité") if self.off else self.unit
                    ),
                    colour,
                )
                p.box(l + 4, end - 3, z - 4, end, colour)
            else:
                p.box(l + 3, row + 1, z - 3, end - 1, BLACK, LINE)
                p.txt(
                    (l + z) / 2,
                    (row + end) / 2,
                    (label or "—") + ("°" if self.is_phase else " " + self.unit),
                    SOFT,
                    16,
                    width=z - l - 8,
                )
            p.region(
                PREFIX + ("last" if i else "first"),
                (l, row, z, end),
                self.input_hint,
            )
        grid = end + 4 * s
        step = (b - grid) / 5
        stop = grid + 4 * step
        pad.digits(
            self,
            PREFIX,
            (x, grid, r, stop),
            font,
            decimal=(
                "Last"
                if self.selecting
                else (
                    "-"
                    if self.is_slope
                    else (
                        "50%"
                        if self.is_step
                        else "180°" if self.is_phase else "Steps" if self.layer == speed.MEASURE else "."
                    )
                )
            ),
        )
        for j, (token, caption, active, hint) in enumerate(self.pad_actions(), 2):
            if token == "off":
                active = self.off
            if token == "thru":
                active = self.thru
            if token in ("thru", "forward", "reverse") and (t.selected < 2 or self.off):
                token = ""
            pad.button(
                self,
                PREFIX,
                (x + j * k, stop - step, x + (j + 1) * k, stop),
                token,
                caption,
                font,
                SELECT if active else pad.DARK_KEY,
                YELLOW if active else WHITE if token else DIM,
                hint,
            )
        pad.footer(
            self,
            PREFIX,
            (x, stop, r, b),
            font,
            "" if stale or waiting else "apply",
            (
                "Choisir le pas"
                if self.selecting
                else "Valider " + self.name if self.phaser else "Valider les temps"
            ),
            cancel=True,
            waiting=waiting,
        )

    def draw_slopes(self, t, x, r, row, h, blocked):
        p = self.p
        labels = (
            (
                "proportional",
                "Proportional",
                self.slope_mode == "P" and not self.off,
                0.30,
                "P · selon l’écart entre les deux valeurs",
            ),
            (
                "free",
                "Free",
                self.slope_mode == "F" and not self.off,
                0.19,
                "F · selon la plage entière de l’attribut",
            ),
            ("flat", "−100 %", False, 0.17, "Tangente horizontale"),
            ("linear", "0 %", False, 0.17, "Pente de référence selon le mode"),
            ("steep", "200 %", False, 0.17, "Pente triple selon le mode"),
        )
        left = x
        bottom = row + 0.084 * h
        for token, caption, active, share, hint in labels:
            right = left + (r - x) * share
            pad.button(
                self,
                PREFIX,
                (left, row, right, bottom),
                "" if blocked else token,
                caption,
                round(14 * p.scale),
                SELECT if active else pad.DARK_KEY,
                DIM if blocked else YELLOW if active else WHITE,
                hint,
            )
            left = right
        return bottom

    @staticmethod
    def pins(t):
        return [(k, i, s) for k in wave.SLOPES for i, s in t.wave.lane(k).pins]

    def draw_slope_pins(self, t, x, r, row, h, blocked):
        pins = self.pins(t)
        width = (r - x) / (len(pins) + 1)
        end = row + h * 0.066
        common = t.wave.lane(t.layer).common
        pad.button(
            self,
            PREFIX,
            (x, row, x + width, end),
            "" if blocked else "common",
            f"All  ·  {common.label()}",
            12,
            pad.DARK_KEY,
            DIM if blocked else WHITE,
            "Reprendre la valeur commune pour ce pas sans la valider",
        )
        for n, (k, i, s) in enumerate(pins, 1):
            a = x + n * width
            active = t.layer == k and i == t.step
            name = "" if blocked or active else f"slope_pin:{k}:{i}"
            caption = f"{k[0]}{i}{'*' if i>t.wave.count else ''}  ·  {s.label()}"
            hint = f"{k.title()} · Step {i} · changer de pas sans valider"
            pad.button(
                self,
                PREFIX,
                (a, row, a + width, end),
                name,
                caption,
                12,
                SELECT if active else pad.DARK_KEY,
                DIM if blocked else YELLOW if active else WHITE,
                hint,
            )
        return end

    def cycle_width(self):
        t = self.target
        return (
            t
            and t.layer == wave.WIDTH
            and (isinstance(t.wave, wave.Cycle) or t.phase_bank == "REL" or t.scope.multi)
        )

    def draw_widths(self, p, t, x, r, row, h, blocked):
        data = t.wave.widths
        if not data:
            p.txt((x + r) / 2, row + h * 0.021, t.wave.width_summary(), SOFT, 12, width=r - x - 8)
            return row + h * 0.044
        size = (r - x) / (len(data.pins) + 1)
        end = row + h * 0.067
        title = data.title()
        p.txt(
            x + size / 2, (row + end) / 2, title, YELLOW if data.state != "ON" else SOFT, 12, width=size - 6
        )
        for i, pin in enumerate(data.pins, 1):
            a = x + size * i
            name = "" if blocked or pin.step == t.step else f"width_pin:{pin.step}"
            amount = wave.display(pin.share * data.measure * 100)
            pad.button(
                self,
                PREFIX,
                (a, row, a + size, end),
                name,
                f"Step {pin.step}{'*' if pin.step>data.count else ''}  ·  {amount}%",
                12,
                SELECT if pin.step == t.step else pad.DARK_KEY,
                YELLOW if pin.step == t.step else WHITE,
                "Passer à ce pas sans appliquer la saisie",
            )
        return end

    def pad_actions(self):
        if self.selecting:
            return (
                ("step_first", "First", False, "Premier pas"),
                ("step_prev", "◀", False, "Pas précédent"),
                ("step_next", "▶", False, "Pas suivant"),
            )
        if self.is_slope:
            return (
                ("off", "Off", self.off, "Reprendre la pente d’origine"),
                ("first", self.slope_mode + " %", False, "Sélectionner la valeur en pourcentage"),
                ("both", "All", self.both, "Régler tous les pas de cette couche à la validation"),
            )
        if self.is_step:
            last = (
                ("both", "All", self.both, "Régler tous les pas et effacer les exceptions")
                if self.layer == wave.TRANSITION
                else (
                    ("all_off", "All Off", self.both, "Retirer toutes les largeurs à la validation")
                    if self.cycle_width()
                    else ("25%", "25%", False, "Un quart de battement")
                )
            )
            return (
                ("off", "Off", self.off, "Reprendre la valeur native"),
                ("100%", "100%", False, "Saisir 100 %"),
                last,
            )
        if self.layer == speed.MEASURE:
            return speed.MEASURE_ACTIONS
        if self.is_phase:
            return phase.ACTIONS
        if self.overall:
            return (*speed.ACTIONS[:2], ("first", self.unit, False, "Revenir au premier champ"))
        return (
            ("off", "Off", self.off, "Hériter du temps de la cue ou de la partie"),
            ("thru", "Thru", self.thru, "Répartir le temps sur la grille"),
            ("first", "Sec", False, "Revenir au premier temps en secondes"),
        )

    @property
    def color(self):
        return COLORS[self.layer]

    def caption(self, value, attr=None):
        if value is None:
            return "—"
        if isinstance(value, wave.Slope):
            return value.label() + ("%" if value.mode else "")
        if self.is_step:
            row = self.v.knobs.timing(attr) if attr else None
            auto = row and row.native_mode(self.layer, self.step) and value == self.value(row)
            return ("Auto " if auto else "") + wave.display(value) + "%"
        if self.layer == speed.SPEED:
            row = self.v.knobs.timing(attr) if attr else None
            if row and value == row.local:
                return row.readout(self.rate_unit) + " " + self.unit
            if value and 1 <= value <= speed.TOP:
                return speed.entry_text(value, self.rate_unit) + " " + self.unit
            return speed.decimal(value) + " BPM" if value else "< 0.01 BPM"
        if self.layer == speed.MEASURE:
            row = self.v.knobs.timing(attr) if attr else None
            if row and row.measure is None and row.steps == value:
                return row.readout("Measure")
            return str(value) + " Beats" if value != 1 else "1 Beat"
        if self.layer == speed.MASTER:
            return speed.clock_name(speed.MASTERS[value])
        return f"{value}°" if self.is_phase else duration(value) + " s"

    def fraction(self, value, attr=None):
        if isinstance(value, wave.Slope):
            return (value.amount + 100) / 300 if value.mode else 0
        if self.is_step:
            row = self.v.knobs.timing(attr) if attr else None
            return min(1, float(value) / (row.limit(self.layer) if row else 100))
        if self.layer == speed.MEASURE:
            return value / 64
        if self.layer == speed.MASTER:
            return value / (len(speed.MASTERS) - 1)
        if self.layer == speed.SPEED:
            return min(1, value / 22500)
        return value / 360 if self.is_phase else min(1, value / 10000)

    def read(self, attr):
        row = self.v.knobs.timing(attr)
        value = self.value(row)
        marker = row.active if row else 0
        d = self.drag
        if d and d.target.attr == attr and d.moved and not d.invalid:
            value = d.preview
        return value, marker

    def step_keys(self):
        if self.is_slope:
            return wave.TANGENTS
        return wave.WIDTHS if self.layer == wave.WIDTH else wave.RATES

    def shortcuts(self, p, box):
        x, y, r, b = box
        t = Target.current(self.v, "DIM")
        color = COLORS[self.layer]
        if self.is_step:
            labels = self.step_keys()
        elif self.layer == speed.MEASURE:
            labels = speed.BEATS
        elif self.is_phase:
            labels = phase.KEYS
        elif self.layer == speed.MASTER:
            labels = speed.QUICK
        elif self.layer == speed.SPEED:
            labels = speed.shortcuts(self.rate_unit)
        else:
            labels = (
                ("OFF", "Off"),
                ("0", "0 s"),
                ("500", "0.5 s"),
                ("1000", "1 s"),
                ("2000", "2 s"),
                ("5000", "5 s"),
            )
        step = (r - x) / len(labels)
        p.txt(
            x + 4,
            (3 * y + b) / 4,
            (
                f"Dimmer · Step {self.step} · "
                + (t.wave.detail(self.layer, self.step) if t and t.wave else "—")
                if self.is_step
                else (
                    "Dimmer · " + t.velocity.description()
                    if t and t.velocity
                    else "Dimmer · " + self.name + "   ·   " + (f"Fixture {t.first}" if t else "—")
                )
            ),
            color,
            12,
            "w",
            width=r - x - 8,
        )
        for j, (code, label) in enumerate(labels):
            a = x + j * step
            if self.is_step:
                enabled = t and (
                    t.origin is not None
                    or t.selected > 1
                    or t.scope.mask
                    or (
                        code == "OFF"
                        and isinstance(t.wave, wave.Cycle)
                        and t.layer == wave.WIDTH
                        and t.wave.widths
                        and t.wave.widths.pinned(t.step)
                    )
                )
                if (
                    enabled
                    and t.origin is not None
                    and not t.scope.mask
                    and not t.scope.active
                    and code != "OFF"
                    and not self.is_slope
                ):
                    enabled = int(code) <= t.wave.limit(self.layer)
            elif self.overall:
                enabled = (
                    t
                    and (t.origin is not None or t.selected > 1 or t.scope.mask)
                    and (t.selected > 1 or code not in ("forward", "reverse"))
                )
            else:
                enabled = t and (t.active == 1 or t.scope.mask or code == "OFF" and t.origin is not None)
            p.button(
                (a, (y + b) / 2, a + step, b),
                self.prefix + "dim:" + code if enabled else "blank",
                label,
                fg=WHITE if enabled else DIM,
                size=12,
                bg="#18181d",
                tip=(
                    "Préparer " + self.name + " pour le pas " + str(self.step)
                    if self.is_step
                    else (
                        "Retrouver la vitesse native"
                        if self.layer == speed.SPEED and code == "OFF"
                        else (
                            "Retirer le temps individuel"
                            if code == "OFF"
                            else f"{self.name} du Dimmer   ·   {label}"
                        )
                    )
                ),
            )

    def shortcut(self, value):
        if self.is_step:
            labels = self.step_keys()
            if value in dict(labels) and Target.current(self.v, "DIM"):
                self.prepare_step("DIM", value)
            return
        if self.layer == speed.MEASURE:
            t = Target.current(self.v, "DIM")
            if t and value in dict(speed.BEATS):
                self._send(t, None if value == "OFF" else "STEPS" if value == "STEPS" else int(value))
            return
        if self.layer == speed.MASTER:
            if value in dict(speed.QUICK) and Target.current(self.v, "DIM"):
                self.open("DIM")
                if self.target:
                    self.menu.set(value)
            return
        if self.layer == speed.SPEED:
            t = Target.current(self.v, "DIM")
            if t and value in dict(speed.SHORTCUTS):
                self._send(t, None if value == "OFF" else speed.bpm(value))
            return
        if self.is_phase:
            t = Target.current(self.v, "DIM")
            if t and value in dict(phase.KEYS):
                self._send(t, *phase.endpoints(value))
            return
        if value not in ("OFF", "0", "500", "1000", "2000", "5000"):
            return
        t = Target.current(self.v, "DIM")
        if t:
            self._send(t, None if value == "OFF" else int(value))
