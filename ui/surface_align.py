"""One guarded Align gesture on fixed absolute programmer values.

The control labels follow the order in the MA 2.5 Align keyword. The engine
owns the live selection, rank calculation, levels, limits and undo record.
https://help.malighting.com/grandMA3/2.5/HTML/keyword_align.html
https://help.malighting.com/grandMA3/2.5/HTML/operate_align.html
"""

from dataclasses import dataclass
import math

if __package__:
    from .surface_paint import WHITE, SOFT, BLACK, KEY, SELECT, YELLOW
else:
    from surface_paint import WHITE, SOFT, BLACK, KEY, SELECT, YELLOW

if __package__:
    from .profiles import ATTRIBUTES
    from .surface_data import ATTRS
else:
    from profiles import ATTRIBUTES
    from surface_data import ATTRS


CURVES = ("Linear", "Sinus", "Slow", "Fast")
SHORT = (
    "Réglage habituel",
    "Éventail symétrique",
    "Premier rang fixe",
    "Dernier rang fixe",
    "Centre variable",
    "Extrémités variables",
)
MODES = ("Off", "/", "<", ">", "><", "<>")
HINTS = (
    "Réglage habituel",
    "Éventail · extrémités en sens opposés",
    "Premier rang fixe · variation vers le dernier",
    "Dernier rang fixe · variation vers le premier",
    "Variation au centre · extrémités fixes",
    "Variation aux extrémités · centre fixe",
)


def _level(value):
    return type(value) is int and 0 <= value <= 65535


@dataclass(frozen=True)
class Gesture:
    target: object
    context: tuple | None
    mode: int
    linked: bool
    origin: int | None
    programmed: int | None


class Align:
    """No reader, timer or writes on press. Commit consumes its own token once."""

    def __init__(self, v):
        self.v = v
        self.mode = 0
        self.curve = "Linear"
        self.version = 0
        self.attribute = self._pending = None

    @property
    def label(self):
        return MODES[self.mode]

    @property
    def hint(self):
        return HINTS[self.mode]

    def cancel(self):
        """Invalidate the in-flight gesture without changing the encoder mode."""
        self._pending = None

    def choose(self, index):
        if type(index) is not int or not 0 <= index < len(MODES):
            raise ValueError("Align attend un indice de 0 à 5")
        self.cancel()
        self.attribute = None
        self.mode = index
        self.version += 1
        self.v.request()
        return self.mode

    def cycle(self):
        return self.choose((self.mode + 1) % len(MODES))

    def reset(self):
        self.choose(0)

    def state(self):
        return self.version, self.mode, self.curve, self.attribute

    def control(self, *, transition=False, reset=False, mode=None):
        """Change one local encoder setting, without sending a show command."""
        v = self.v
        # Ordinary programmer edits request a new page. Align itself only
        # chooses a local mode. The next edit still needs a fresh target.
        if (
            not v.active
            or v.guard.active
            or v.modal
            or v.desk.lost
            or v.desk.closing
            or v.process is None
            or v.process is not v.desk.proc
        ):
            return False
        if transition:
            self.cancel()
            self.curve = CURVES[0 if reset else (CURVES.index(self.curve) + 1) % len(CURVES)]
            self.version += 1
            v.feedback = "Align Transition · " + self.curve
            v.shade = SOFT if self.curve == "Linear" else YELLOW
        else:
            if reset or mode is not None:
                self.choose(0 if reset else mode)
            else:
                self.cycle()
            if self.mode:
                v.link_values = False
            v.feedback = f"Align {self.label} · {self.hint}"
            v.shade = YELLOW if self.mode else SOFT
        v.request()
        return True

    def execute(self, text, repeat=False):
        words = text.split()
        if not words or words[0].lower() not in ("align", "al"):
            return False
        v = self.v
        mode = None
        if len(words) > 1:
            token = words[1]
            choices = {name.lower(): i for i, name in enumerate(MODES)}
            choices.update({f'"{name.lower()}"': i for i, name in enumerate(MODES)})
            choices.update({str(i): i for i in range(len(MODES))})
            mode = choices.get(token.lower())
            if mode is None or len(words) != 2:
                v.reject("Align · mode 0 à 5, Off, /, <, >, >< ou <>")
                return True
        if not self.control(mode=mode):
            v.reject("Lecture des encodeurs en attente.")
            return True
        if not repeat:
            v.history.append(text)
            v.pos = len(v.history)
            v.entry.delete(0, "end")
        return True

    def show(self):
        v = self.v
        if not v.active or v.guard.active or not v.encoders or v.modal:
            return
        self.cancel()
        v.focused = None
        v.modal = "align"
        v.keys = False
        v.request()

    def held(self, now):
        v = self.v
        if (
            v.focused
            and v.focused[0] == "bar:align"
            and now - v.last_event >= 0.55
            and not v.guard.active
            and v.live
        ):
            zone = v.paint.names.get("bar:align")
            if zone and v.signature("bar:align", zone) == v.focused:
                self.show()

    def action(self, key):
        v = self.v
        if v.modal != "align":
            return False
        if key == "align:close":
            v.modal = None
        elif key.startswith("align:curve:") and key[12:] in CURVES:
            self.cancel()
            self.curve = key[12:]
            self.version += 1
            v.feedback = "Align Transition · " + self.curve
            v.shade = YELLOW
        elif key in {f"align:mode:{i}" for i in range(len(MODES))}:
            self.choose(int(key.rsplit(":", 1)[1]))
            if self.mode:
                v.link_values = False
            v.feedback = f"Align {self.label} · {self.hint}"
            v.shade = YELLOW if self.mode else SOFT
            v.modal = None
        elif key == "bar:align":
            v.modal = None
        else:
            return False
        v.request()
        return True

    def draw(self, p, area):
        a, t, r, b = area
        s = p.scale
        # Keep the current sheet visible above and to the right of the flyout.
        p.region("align:close", area, "Fermer Align")
        w = min(420 * s, r - a - 8 * s)
        h = min(324 * s, b - t - 8 * s)
        x = a + 4 * s
        y = b - h - 4 * s
        row = h / 8
        right = x + w
        p.box(x - 2, y - 2, right + 2, y + h + 2, BLACK, YELLOW, 1)
        p.region("blank", (x, y, right, y + h))
        p.box(x, y, right, y + row, "#a0a0ae")
        p.txt(x + 10 * s, y + row / 2, "Align", BLACK, 15, "w", True)
        p.button((right - row, y, right, y + row), "align:close", "×", size=18)
        for i, mode in enumerate(MODES):
            yy = y + (i + 1) * row
            hot = self.mode == i
            ink = YELLOW if hot else WHITE
            box = (x, yy, right, yy + row)
            p.bevel(x + 1, yy + 1, right - 1, yy + row - 1, SELECT if hot else KEY, 3)
            p.txt(x + w * 0.07, yy + row * 0.5, mode, ink, 15, bold=True)
            for j in range(9):
                f = j / 8
                weight = (0.5, f, f, 1 - f, 1 - abs(2 * f - 1), abs(2 * f - 1))[i]
                if i in (2, 3, 4, 5):
                    weight = self.transition(weight)
                elif i == 1:
                    weight = 0.5 + (0.5 if f >= 0.5 else -0.5) * self.transition(abs(f * 2 - 1))
                u = x + w * (0.145 + j * 0.021)
                p.box(
                    u, yy + row * (0.76 - 0.56 * weight), u + w * 0.015, yy + row * 0.81, ink if hot else SOFT
                )
            p.txt(x + w * 0.35, yy + row * 0.5, SHORT[i], ink, 13, "w", width=w * 0.64)
            p.region("align:mode:" + str(i), box, HINTS[i])
        for i, curve in enumerate(CURVES):
            p.button(
                (x + i * w / 4, y + row * 7, x + (i + 1) * w / 4, y + h),
                "align:curve:" + curve,
                curve,
                self.curve == curve,
                size=13,
                tip="Align Transition · " + curve,
            )

    def transition(self, x):
        if self.curve == "Sinus":
            return (1 - math.cos(x * math.pi)) / 2
        if self.curve == "Slow":
            return x * x
        if self.curve == "Fast":
            return x * (2 - x)
        return x

    def _scope(self, target):
        v = self.v
        if (
            target is None
            or not v.live
            or v.data is None
            or not v.active
            or v.guard.active
            or v.modal not in (None, "calc")
            or getattr(v.screen, "editing", False)
            or v.desk.lost
            or v.desk.closing
            or v.process is None
            or v.process is not target.process
            or v.process is not v.desk.proc
            or v.process.poll() is not None
        ):
            return None
        d = v.data
        master = target.attr == "MASTER"
        if (
            (target.revision, target.first, target.selected, target.blind)
            != (d.revision, d.first, d.selected, d.blind)
            or target.relative != (v.relative and not master)
            or target.master != (d.master if master else None)
        ):
            return None
        views = v.screen.views
        display = getattr(getattr(v, "display", None), "state", None)
        return (
            self.curve,
            v.context(),
            views.screen,
            views.panes,
            getattr(views, "active", None),
            getattr(v.screen, "quick", None),
            v.keys,
            v.feature,
            v.bank,
            getattr(v, "encoders", False),
            getattr(display, "screen_encoder", False),
            tuple((row.id, row.rank, row.mode) for row in d.fixtures if row.rank),
        )

    def _programmed(self, attr):
        if attr in ATTRS:
            return self.v.data.programmer[ATTRS.index(attr)]
        # Optional ENCVIEW. Its level() already verifies the revision, bank,
        # process and TTL. Do not use a live output as a programmer value.
        knobs = getattr(self.v, "knobs", None)
        row = knobs.level(attr) if knobs and attr in ATTRIBUTES else None
        return row.absolute if row is not None and row.active in (1, 2) else None

    def capture(self, target, origin):
        """Call on encoder contact or after opening the calculator, even when Off."""
        context = self._scope(target)
        level = self._programmed(target.attr) if context and self.mode else None
        self._pending = Gesture(target, context, self.mode, self.v.link_values, origin, level)
        return self._pending

    def describe(self, token, code):
        """A signed gesture amplitude, never a claim about a particular output."""
        if (
            token is not None
            and token is self._pending
            and token.context
            and self.mode
            and _level(code)
            and not token.linked
            and not token.target.relative
            and token.target.master is None
            and _level(token.origin)
            and token.programmed == token.origin
            and self.attribute in (None, token.target.attr)
        ):
            return f"Align {self.label}   Δ {code-token.origin:+d}   ·   16 bits"
        return ""

    def _refuse(self, reason):
        self.v.reject("Align · " + reason)
        return True

    def commit(self, token, target, code, *, direct=False):
        """True consumes success, cancellation or refusal. Only False allows the ordinary path."""
        if token is None or token is not self._pending:
            return self._refuse("Geste annulé ou déjà terminé")
        self.cancel()
        v = self.v
        if (
            token.context is None
            or token.mode != self.mode
            or target != token.target
            or self._scope(target) != token.context
            or token.linked is not v.link_values
        ):
            return self._refuse("Cible ou réglage modifié · Recommencer")
        if not self.mode:
            return False
        if target.attr == "MASTER":
            self.reset()
            return False
        if token.linked is not False or getattr(target, "linked", False):
            return self._refuse("Désactiver Link Values avant d’utiliser Align")
        if code is None or self.attribute not in (None, target.attr):
            # Changing attribute resets the curve, holding Align alone does not.
            if self.attribute not in (None, target.attr):
                self.curve = "Linear"
            self.reset()
            return False
        if target.relative:
            return self._refuse("Passer en valeurs absolues")
        if (
            type(target.revision) is not int
            or not 0 <= target.revision < 2**64 - 1
            or type(target.selected) is not int
            or not 2 <= target.selected <= 65535
        ):
            return self._refuse("Sélectionner au moins deux appareils et relire la grille")
        if target.attr not in ATTRS and (target.attr not in ATTRIBUTES or token.programmed is None):
            return self._refuse("Niveau absolu de cet attribut indisponible dans la feuille")
        if not _level(code):
            return self._refuse("Niveau attendu de 0 à 65535")
        if (
            not _level(token.origin)
            or token.programmed != token.origin
            or self._programmed(target.attr) != token.origin
        ):
            return self._refuse("Saisir d’abord une valeur absolue fixe dans le programmeur")
        # SURFACE contains only one fixture page. The engine checks every ID,
        # including off-page fixtures, links and effects, before writing any ID.
        if target.attr in ATTRS:
            i = ATTRS.index(target.attr)
            for row in v.data.fixtures:
                if row.rank and (row.values[i] is None or not (row.cells[i] & 3)):
                    return self._refuse(f"ID {row.id} · {target.attr} absent ou non programmé")
        if code == token.origin:
            return True
        prefix = "DIRECT " if direct else ""
        line = f"PROGEDIT {target.revision} {prefix}ALIGN {target.attr} {self.mode} {token.origin} {code}"
        if self.curve != "Linear":
            line += " TRANSITION " + self.curve.upper()
        try:
            if v.send(line) is False:
                return self._refuse("Envoi non confirmé · Relire le programmeur")
        except (OSError, RuntimeError, ValueError):
            return self._refuse("Envoi non confirmé · Relire le programmeur")
        self.attribute = target.attr
        v.request()
        return True
