"""Pool Color. Brouillon RGB16 local, écriture ponctuelle et relecture contrôlée.

Repères ergonomiques
https://help.malighting.com/grandMA3/2.5/HTML/presets_pools.html
https://help.malighting.com/grandMA3/2.5/HTML/sc_create_presets.html
"""

from collections import deque
from dataclasses import dataclass, field
from itertools import count
import re
import time

if __package__:
    from . import profiles, surface_preset_creator as creator, surface_sheet as sheet
    from .surface_paint import (
        BLACK,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        RED,
        GREEN,
        BLUE,
        ORANGE,
        PURPLE,
        KEY,
        BAR,
        EMPTY,
        DARK,
        SELECT,
    )
else:
    import profiles, surface_preset_creator as creator, surface_sheet as sheet
    from surface_paint import (
        BLACK,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        RED,
        GREEN,
        BLUE,
        ORANGE,
        PURPLE,
        KEY,
        BAR,
        EMPTY,
        DARK,
        SELECT,
    )


PREFIX = "swatch:"
LAST, MAX = creator.LAST, creator.MAX
# 500 débuts successifs et au plus 220 objets à l’écran tiennent dans une
# même lecture de 720 cases. Le défilement courant reste entièrement local.
BLOCK, CAPACITY = 500, 220
PERIOD, TIMEOUT, CONFIRM = 0.15, 4.0, 5.0
SERIALS = count(1)
NEUTRAL = (LAST, LAST, LAST)
PRIMARIES = tuple(
    tuple(LAST if c in name else 0 for c in "RGB") for name in ("R", "RG", "G", "GB", "B", "RB", "", "RGB")
)
RECEIPT = re.compile(r"(OK|ERR) (PRESETPAGE|PRESETEDIT|COLORPRESET) #([1-9][0-9]{0,19})(?= |$)")
APPLIED = re.compile(
    r"ERR commande appliquée revision=(0|[1-9][0-9]{0,19}) "
    r"mais AUTOSAVE suspendu : .+ #([1-9][0-9]{0,19})"
)
SUCCESS = {"STORE": "Enregistré", "REPLACE": "Remplacé", "REMOVE": "Supprimé", "APPLY": "Appliqué"}


def valid_query(query):
    return (
        type(query) is str
        and len(query) <= 128
        and query.startswith("PRESETPAGE ")
        and " COLOR " in query
        and creator.valid_query(query)
    )


def _hex(rgb):
    return "#%02x%02x%02x" % tuple((c + 128) // 257 for c in rgb)


def _paint(rgb):
    # Le thème du pupitre traduit uniquement les couleurs d’interface #rrggbb.
    # Tk accepte les trois composantes 16 bits des échantillons directement.
    return "#%04x%04x%04x" % rgb


def _numbers(rgb):
    return " ".join(map(str, rgb))


def _mix_mode(fixture):
    # A hidden custom layout needs the engine's complete channel map. Never
    # infer a subtractive triplet from the absence of red on a fixture.
    if len(fixture.values) >= 6 and None not in fixture.values[3:6]:
        return "RGB"
    if fixture.mode == "CUSTOM":
        return "?"
    return "CMY" if set("CMY") <= profiles.parse(fixture.mode).keys() else ""


@dataclass(frozen=True, slots=True)
class _Target:
    context: tuple
    revision: int
    selected: int
    first: int
    blind: bool
    fixtures: tuple
    programmer: tuple = field(compare=False)

    def selection(self):
        return self.selected, self.first, self.blind, self.fixtures

    @property
    def incompatible(self):
        return next((ident for ident, _, _, mode in self.fixtures if not mode), None)

    @property
    def uncertain(self):
        return len(self.fixtures) < self.selected or any(row[3] == "?" for row in self.fixtures)

    @property
    def usable(self):
        return self.selected and self.first and self.incompatible is None


@dataclass(frozen=True, slots=True)
class _Read:
    tag: int
    target: _Target
    start: int
    sent: float


@dataclass(slots=True)
class _Edit:
    tag: int
    target: _Target
    slot: int
    op: str
    rgb: tuple | None
    sent: float
    accepted: bool = False
    autosave: bool = True


class Swatches:
    """Le clic sur une case ne fait que sélectionner l’objet. Aucun glissement n’écrit."""

    def __init__(self, v):
        self.v = v
        self.tickets = deque(maxlen=64)
        self.edit = None
        self.reset()

    def _touch(self):
        # Un ancien bouton, même dessiné sur un autre pupitre, devient inerte.
        self.serial = next(SERIALS)
        self.controls = set()

    def _detach(self):
        self._touch()
        self.target = self.page = self.pending = self.edit = None
        self.draft = self.confirm = self.field = None
        self.digits = ""
        self.blocked = False

    def reset(self):
        self.notice = "Écriture non confirmée · Relire" if self.edit else ""
        self.ink = ORANGE
        self.process = self.v.process
        self.start = self.slot = 1
        self.after = 0
        self._detach()

    def blur(self):
        self.field = self.confirm = None
        self.digits = ""
        self._touch()
        self.v.request()

    def _context(self):
        v = self.v
        modal = getattr(v, "modal", None)
        if (
            not v.active
            or v.keys
            or v.guard.active
            or v.process is None
            or v.process is not v.desk.proc
            or getattr(v.desk, "lost", False)
            or getattr(v.desk, "closing", False)
            or not (modal == "swatches" or not modal and v.screen.uses("swatches"))
        ):
            return None
        try:
            if v.process.poll() is not None:
                return None
        except (OSError, RuntimeError, ValueError):
            return None
        views = getattr(v.screen, "views", None)
        return (
            id(v.process),
            getattr(v, "number", 1),
            modal,
            getattr(views, "screen", 1),
            getattr(views, "panes", ()),
            v.context(),
            getattr(v, "relative", False),
        )

    def _target(self, context):
        d = self.v.data
        if not context or not d or not self.v.live:
            return None
        # Seule la présence des canaux compte ici, jamais leur valeur en sortie.
        fixtures = tuple((f.id, f.rank, f.mode, _mix_mode(f)) for f in d.fixtures if f.rank)
        return _Target(context, d.revision, d.selected, d.first, d.blind, fixtures, d.programmer[3:6])

    def _fail(self, message=None):
        if self.edit and not self.edit.autosave:
            message = "Appliqué · AUTOSAVE suspendu · Vérifier"
        self._detach()
        self.notice, self.ink = message or "Lecture refusée · Relire", RED
        self.blocked = True
        self.v.request()

    def _sync(self, now):
        if self.v.process is not self.process:
            self.reset()
        context = self._context()
        target = self._target(context)
        edit = self.edit
        if edit:
            old = edit.target
            # Surface.send suspend la lecture commune jusqu’au prochain SURFACE.
            # Un accusé seul ne suffit pas à réactiver les boutons.
            if (
                context != old.context
                or not 0 <= now - edit.sent < TIMEOUT
                or target
                and (
                    target.selection() != old.selection()
                    or target.revision not in (old.revision, old.revision + 1)
                )
            ):
                self._fail("Écriture non confirmée · Relire")
                return None
            if not target or target.revision != old.revision + 1 or not edit.accepted:
                return None
            self.target = target
            return target
        if self.blocked:
            return None
        if target != self.target:
            prior = self.target
            self._detach()
            self.target = target
            if prior:
                self.notice, self.ink = "Contexte modifié · Relire", ORANGE
            self.v.request()
        # Un phaser peut modifier les niveaux échantillonnables sans changer
        # la révision. Ces niveaux ne remplacent jamais le brouillon local.
        self.target = target
        if self.confirm and not 0 <= now - self.confirm[1] < CONFIRM:
            self.confirm = None
            self.notice, self.ink = "Confirmation expirée", ORANGE
            self._touch()
            self.v.request()
        return target

    @property
    def _anchor(self):
        return (self.start - 1) // BLOCK * BLOCK + 1

    def _value(self, slot):
        if self.page and 0 <= slot - self.page.start < len(self.page.values):
            return self.page.values[slot - self.page.start]
        return None

    def _ready(self):
        return bool(
            self.target
            and self.page
            and not self.blocked
            and not self.edit
            and not self.pending
            and self.page.start == self._anchor
            and self.page.revision == self.target.revision
        )

    def tick(self, now):
        target = self._sync(now)
        if not target:
            return
        if self.pending:
            if not 0 <= now - self.pending.sent < TIMEOUT:
                self._fail("Réponse expirée · Relire")
            return
        if self.page or now < self.after:
            return
        tag = next(creator.TAGS)
        query = f"PRESETPAGE {tag} COLOR {self._anchor}"
        self.pending = _Read(tag, target, self._anchor, now)
        self.tickets.append(str(tag))
        self.after = now + PERIOD
        try:
            if not valid_query(query) or not self.v.desk.poll_display(query):
                self._fail("Lecture indisponible · Relire")
        except (OSError, RuntimeError, ValueError):
            self._fail("Lecture indisponible · Relire")

    def _page(self, line, request, now):
        current = self._sync(now)
        if self.pending is not request:
            return
        if (
            current != request.target
            or self._anchor != request.start
            or not 0 <= now - request.sent < TIMEOUT
        ):
            raise ValueError
        page = creator.parse_page(line, request.tag, "COLOR", request.start)
        if page.revision != current.revision:
            raise ValueError
        self.page, self.pending = page, None
        rgb = self._value(self.slot)
        if self.edit:
            edit = self.edit
            if (
                self.slot != edit.slot
                or rgb != edit.rgb
                or edit.op == "APPLY"
                and current.programmer != edit.rgb
            ):
                self._fail("Écriture non confirmée · Relire")
                return
            self.notice = f"{SUCCESS[edit.op]} · Color {edit.slot}"
            self.ink = GREEN if edit.autosave else RED
            if not edit.autosave:
                self.notice = f"AUTOSAVE suspendu · Color {edit.slot} modifié"
            self.edit = None
        else:
            self.notice = ""
        self.draft = rgb or NEUTRAL
        self._touch()
        self.v.request()

    def receive(self, line):
        if type(line) is not str:
            return False
        hit = RECEIPT.match(line)
        now = time.monotonic()
        request, edit = self.pending, self.edit
        if hit and hit[2] == "PRESETPAGE":
            if not request or hit[3] != str(request.tag):
                return hit[3] in self.tickets
            try:
                self._page(line, request, now)
            except ValueError:
                self._fail("Relecture non confirmée · Relire")
            return True
        if not edit:
            return False
        warning = APPLIED.fullmatch(line) if len(line) <= 8192 else None
        own_warning = bool(warning and warning[2] == str(edit.tag))
        if not own_warning and not (
            hit and hit[2] in ("PRESETEDIT", "COLORPRESET") and hit[3] == str(edit.tag)
        ):
            return False
        self._sync(now)
        if self.edit is edit:
            expected = edit.target.revision + 1
            if own_warning and int(warning[1]) == expected:
                edit.accepted, edit.autosave = True, False
                self.notice, self.ink = "Appliqué · AUTOSAVE suspendu", RED
            elif line == f"OK COLORPRESET #{edit.tag} {edit.slot} {edit.op} revision={expected}":
                edit.accepted = True
            elif line.startswith(f"ERR PRESETEDIT #{edit.tag} "):
                reason = line.partition(f"#{edit.tag} ")[2]
                self._fail("Refus · " + reason[:100] if reason.isprintable() else "Écriture refusée · Relire")
            else:
                self._fail("Écriture non confirmée · Relire")
            self.v.request()
        # Les accusés d’édition et erreurs de sauvegarde doivent aussi atteindre
        # le journal de la console et les autres lecteurs de la révision.
        return False

    def _can(self, op):
        target = self.target
        if (
            not self._ready()
            or target.revision >= MAX
            or self.field
            or self.draft is None
            or self.confirm
            and self.confirm[0] != op
        ):
            return False
        stored = self._value(self.slot)
        if op == "STORE":
            return stored is None
        if op == "REPLACE":
            return stored is not None and stored != self.draft and not target.blind
        if op == "REMOVE":
            return stored is not None and not target.blind
        return op == "APPLY" and target.usable and stored is not None and stored == self.draft

    def _write(self, op, now, confirmed=False):
        if not self._can(op) or self.target != self._target(self._context()):
            return
        if op in ("REPLACE", "REMOVE"):
            if not confirmed:
                self.confirm = op, now
                self.field = None
                return
            if not self.confirm or self.confirm[0] != op or not 0 <= now - self.confirm[1] < CONFIRM:
                return
        tag, slot, target = next(creator.TAGS), self.slot, self.target
        if type(tag) is not int or not 1 <= tag <= MAX:
            self._fail("Numéro de requête indisponible")
            return
        rgb = None if op == "REMOVE" else self.draft
        command = f"PRESETEDIT {target.revision} {tag} COLORPRESET {slot} {op}"
        if op in ("STORE", "REPLACE"):
            command += " " + _numbers(rgb)
        self.edit = _Edit(tag, target, slot, op, rgb, now)
        self.page = self.draft = self.confirm = None
        self.notice, self.ink = "Vérification moteur…", SOFT
        self._touch()
        try:
            if self.v.send(command) is False:
                raise OSError
        except (OSError, RuntimeError, ValueError):
            self._fail("Écriture non confirmée · Relire")

    def _choose(self, start, slot):
        self.slot, self.start = slot, start
        self.confirm = self.field = None
        self.notice = self.digits = ""
        if self.page and self.page.start != self._anchor:
            self.page = None
        self.draft = (self._value(slot) or NEUTRAL) if self.page else None

    def _channel(self, index, value):
        rgb = list(self.draft)
        rgb[index] = max(0, min(LAST, value))
        self.draft = tuple(rgb)

    def _keypad(self, op):
        if op == "cancel":
            self.field = None
        elif op == "back":
            self.digits = self.digits[:-1]
        elif op == "full":
            self.digits = str(LAST)
        elif op == "clear":
            self.digits = ""
        elif op == "ok" and self.digits:
            number = int(self.digits)
            if self.field == "slot":
                if number:
                    self._choose(number, number)
            else:
                self._channel("RGB".index(self.field), number)
                self.field = None
        elif op.startswith("digit:"):
            candidate = int(self.digits + op[-1])
            if len(self.digits) < 5 and candidate <= LAST:
                self.digits = str(candidate)

    def action(self, key):
        if type(key) is not str or not key.startswith(PREFIX):
            return False
        now = time.monotonic()
        self._sync(now)
        if key not in self.controls or not self._context() or self.edit:
            return True
        op = key.split(":", 2)[2]
        self._touch()
        if op == "read":
            self._detach()
            self.notice = ""
            self._sync(now)
        elif op in ("expand", "creator"):
            self.blur()
            if op == "expand":
                self.v.open_swatches()
            else:
                self.v.open_creator("createpresets")
        elif self._ready():
            self.notice = ""
            if self.confirm:
                if op == "confirm":
                    self._write(self.confirm[0], now, True)
                else:
                    self.confirm = None
            elif self.field:
                self._keypad(op)
            elif op in SUCCESS:
                self._write(op, now)
            elif op.startswith("move:"):
                _, first, slot = op.split(":")
                self._choose(int(first), int(slot))
            elif op.startswith("pick:"):
                self._choose(self.start, int(op.split(":")[1]))
            elif op.startswith("field:"):
                self.field = op.split(":")[1]
                self.digits = ""
            elif op.startswith("step:"):
                _, index, delta = op.split(":")
                self._channel(int(index), self.draft[int(index)] + int(delta))
            elif op.startswith("mix:"):
                self.draft = PRIMARIES[int(op[-1])]
            elif op == "reset":
                self.draft = self._value(self.slot) or NEUTRAL
            elif op == "sample" and None not in self.target.programmer:
                self.draft = self.target.programmer
        self.v.request()
        return True

    def _key(self, op, enabled=True):
        if not enabled:
            return ""
        name = f"{PREFIX}{self.serial}:{op}"
        self.controls.add(name)
        return name

    def _button(self, p, box, op, label, enabled, tip="", ink=WHITE, size=13, active=False):
        p.button(
            box,
            self._key(op, enabled),
            label,
            active and enabled,
            fg=ink if enabled else DIM,
            tip=tip,
            size=size,
            edge=ink if enabled and active else "",
        )

    def _status(self):
        if self.notice:
            return self.notice, self.ink
        if not self.target:
            return "Lecture suspendue", DIM
        if not self.page:
            return "Lecture des couleurs…", SOFT
        if self.confirm:
            return "Confirmer ou annuler", ORANGE
        t = self.target
        mode = "Blind" if t.blind else "Live"
        if not t.selected:
            return f"{mode} · Aucune sélection", SOFT
        if t.incompatible is not None:
            return f"{mode} · ID {t.incompatible} · RGB absent ou incomplet, CMY incomplet", ORANGE
        if t.uncertain:
            return f"{mode} · {t.selected} sélectionnés · RGB ou CMY à vérifier", ORANGE
        systems = {row[3] for row in t.fixtures}
        label = "RGB + CMY" if len(systems) > 1 else next(iter(systems))
        return f"{mode} · {label} × {t.selected} · ID {t.first}", GREEN

    def _header(self, p, box, wide):
        a, t, r, b = box
        s, mid = p.scale, (t + b) / 2
        p.box(*box, sheet.CAP)
        available = not self.confirm and not self.field and not self.edit and bool(self._context())
        if not wide and not self.v.modal and callable(getattr(self.v, "open_swatches", None)):
            left = r - 66 * s
            self._button(p, (left, t, r, b), "expand", "Agrandir", available, "Éditer le pool RGB", size=12)
            r = left
        if callable(getattr(self.v, "open_creator", None)):
            left = r - (122 if wide else 72) * s
            self._button(
                p,
                (left, t, r, b),
                "creator",
                "Create Presets" if wide else "Créer…",
                available,
                "Ouvrir le générateur de presets",
                size=12,
            )
            r = left
        x = a + 5 * s
        if r - a > 170 * s:
            p.icon("logo", x + 10 * s, mid, 16 * s, BLACK)
            x += 24 * s
        title = "Color Presets   U"
        if p.face(14, True).measure(title) > r - x - 80 * s:
            title = "Color   U"
        p.txt(x, mid, title, BLACK, 14, "w", True, width=r - x - 80 * s)
        p.txt(r - 6 * s, mid, f"#{self.slot}", BLACK, 13, "e", True, width=73 * s)
        p.region(
            self._key("read", available and not self.pending),
            (a, t, r, b),
            "Relire les couleurs enregistrées dans le spectacle",
        )

    def _cell(self, p, box, slot, available):
        x, y, r, b = box
        s = p.scale
        current = slot == self.slot
        rgb = self._value(slot)
        exists = rgb is not None
        ink = YELLOW if current else WHITE if exists else DIM
        p.bevel(
            x + 1,
            y + 1,
            r - 1,
            b - 1,
            SELECT if current else BAR if exists else EMPTY,
            3,
            YELLOW if current else "#43434c" if exists else DARK,
        )
        stripe = PURPLE
        if exists and self.target.selected:
            if self.target.incompatible is not None:
                stripe = ORANGE
            elif not self.target.uncertain:
                stripe = GREEN
        p.box(x + 4, y + 2, r - 4, y + 4, stripe if exists else BAR)
        split = y + min((b - y) * 0.49, 23 * s)
        p.txt((x + r) / 2, (y + split) / 2 + 1, slot, ink, 12, bold=current, width=r - x - 7)
        if exists:
            # Garder l’aplat au-dessus du noir et distinct d’une case vide.
            p.box(x + 5, split, r - 5, b - 5, _paint(rgb), "#787881")
            tip = f"Color {slot}   ·   RGB 16 bits   {_numbers(rgb)}"
        else:
            p.txt((x + r) / 2, (split + b) / 2, "+", DIM, 14)
            tip = f"Color {slot}   ·   Case libre"
        p.region(self._key(f"pick:{slot}", available), box, tip)

    def _pool(self, p, box):
        a, y, r, b = box
        s = p.scale
        h = b - y - 32 * s
        columns = min(22, max(1, round((r - a) / (79 * s))))
        rows = min(10, max(1, round(h / (68 * s))))
        capacity = min(CAPACITY, columns * rows)
        first = max(self.start, self.slot - capacity + 1)
        last = min(LAST, first + capacity - 1)
        width, height = (r - a) / columns, min(112 * s, h / rows)
        p.box(*box, BLACK)
        ready = self._ready()
        enabled = ready and not self.confirm and not self.field
        if ready:
            for i in range(last - first + 1):
                x, t = a + i % columns * width, y + i // columns * height
                self._cell(p, (x, t, x + width, t + height), first + i, enabled)
        else:
            label = "Relire" if self.blocked else "Lecture…" if self.target else "Hors ligne"
            if self.blocked:
                mid = (a + r) / 2
                self._button(
                    p,
                    (mid - 44 * s, y + h * 0.18, mid + 44 * s, y + h * 0.82),
                    "read",
                    label,
                    bool(self._context()),
                    ink=YELLOW,
                )
            else:
                p.txt((a + r) / 2, y + h / 2, label, SOFT, 14, width=r - a - 8)
        t, nav = b - 32 * s, min(50 * s, (r - a) * 0.116)
        p.box(a, t, r, b, sheet.RULER)
        extra = min(6 * s, nav * 0.22)
        for i, (text, target) in enumerate(
            (
                ("«", 1),
                ("−100", first - 100),
                ("‹", first - capacity),
                ("›", first + capacity),
                ("+100", first + 100),
                ("»", LAST),
            )
        ):
            x = (a if i < 3 else r - 3 * nav) + (0, nav - extra, 2 * nav + extra)[i % 3]
            width = nav + 2 * extra if i % 3 == 1 else nav - extra
            slot = min(LAST, max(1, target))
            start = min(slot, LAST - capacity + 1)
            active = first > 1 if i < 3 else last < LAST or i == 5 and self.slot != LAST
            self._button(
                p,
                (x, t, x + width, b),
                f"move:{start}:{slot}",
                text,
                enabled and active,
                f"Color {slot}",
                size=11 if len(text) > 1 else 16,
            )
        self._button(
            p,
            (a + 3 * nav, t, r - 3 * nav, b),
            "field:slot",
            f"{first}–{last}",
            enabled,
            "Aller au numéro de preset",
            ink=YELLOW,
            size=12,
        )

    def _number_pad(self, p, box):
        a, y, r, b = box
        s, w = p.scale, (r - a) / 4
        p.box(*box, sheet.RULER)
        number = self.field == "slot"
        label = "Nº Color" if number else f"{self.field}   ·   16 bits"
        h = min((b - y) * 0.23, 64 * s)
        p.txt(a + 8 * s, y + h / 2, label, SOFT, 15, "w", True, width=(r - a) * 0.52)
        p.txt(r - 8 * s, y + h / 2, self.digits or "–", YELLOW, 20, "e", True, width=(r - a) * 0.4)
        y += h
        labels = {"clear": "Effacer", "full": "65535", "back": "‹", "cancel": "Annuler", "ok": "OK"}
        step = (b - y) / 4
        for i, code in enumerate(
            ("7", "8", "9", "back", "4", "5", "6", "clear", "1", "2", "3", "full", "cancel", "0", "ok")
        ):
            x, t = a + i % 4 * w, y + i // 4 * step
            enabled, op = True, code
            if code.isdigit():
                op = "digit:" + code
                enabled = len(self.digits) < 5 and int(self.digits + code) <= LAST
            elif code == "ok":
                enabled = self.digits and (not number or int(self.digits) > 0)
            self._button(
                p,
                (x, t, r if code == "ok" else x + w, t + step),
                op,
                labels.get(code, code),
                enabled,
                ink=YELLOW if code == "ok" else WHITE,
                size=16 if code.isdigit() else 12,
                active=code == "ok",
            )

    def _confirm_panel(self, p, box):
        a, y, r, b = box
        s, mid = p.scale, (a + r) / 2
        p.box(*box, sheet.RULER)
        remove = self.confirm[0] == "REMOVE"
        label = "Supprimer" if remove else "Remplacer"
        color = RED if remove else ORANGE
        h = min((b - y) / 6, 84 * s)
        p.txt(mid, y + h * 0.52, f"{label} Color {self.slot} ?", color, 16, bold=True, width=r - a - 8)
        for j, rgb in enumerate((self._value(self.slot), None if remove else self.draft)):
            t = y + (1 + j) * h
            if rgb is not None:
                p.box(a + 10 * s, t + h * 0.1, a + 60 * s, t + h * 0.87, _hex(rgb), DIM)
                p.txt(a + 68 * s, t + h * 0.5, _numbers(rgb), WHITE, 13, "w", width=r - a - 74 * s)
        # La confirmation n’occupe pas la zone du premier appui.
        self._button(
            p,
            (a + 6 * s, y + 3.1 * h, r - 6 * s, y + 4.3 * h),
            "confirm",
            f"Confirmer · #{self.slot}",
            True,
            ink=color,
            active=True,
        )
        self._button(p, (a + 6 * s, y + 4.65 * h, r - 6 * s, y + 6 * h - 4 * s), "cancel", "Annuler", True)

    def _editor(self, p, box):
        a, y, r, b = box
        s, mid = p.scale, (a + r) / 2
        p.box(*box, sheet.RULER)
        if not self._ready():
            p.txt(mid, (y + b) / 2, "Color   ·   RGB 16 bits", SOFT, 14, width=r - a - 8 * s)
            return
        if self.field:
            self._number_pad(p, box)
            return
        if self.confirm:
            self._confirm_panel(p, box)
            return
        value, draft, target = self._value(self.slot), self.draft, self.target
        step = min((b - y) / 8.4, 60 * s)
        desc = "Case libre" if value is None else "Brouillon" if value != draft else "Enregistré"
        p.box(a + 5 * s, y + 6 * s, a + 82 * s, y + step * 1.5, _paint(draft), DIM)
        p.txt(a + 91 * s, y + 0.49 * step, f"#{self.slot}   ·   {desc}", SOFT, 12, "w", width=r - a - 95 * s)
        p.txt(a + 91 * s, y + step * 1.08, _hex(draft).upper(), WHITE, 17, "w", True, width=r - a - 95 * s)
        y += step * 1.65
        for i, (name, color) in enumerate(zip("RGB", ("#ff8382", GREEN, BLUE))):
            t, side = y + i * step, 35 * s
            p.txt(a + 15 * s, t + step * 0.5, name, color, 15, bold=True)
            left = a + 29 * s
            for x, sign, delta in ((left, "−", -257), (r - side, "+", 257)):
                active = draft[i] > 0 if delta < 0 else draft[i] < LAST
                self._button(
                    p,
                    (x, t, x + side, t + step),
                    f"step:{i}:{delta}",
                    sign,
                    active,
                    "Un pas sur 8 bits · toucher la valeur pour saisir sur 16 bits",
                    size=16,
                )
            x1, x2 = left + side + 1, r - side - 1
            p.box(x1, t + 1, x2, t + step - 1, KEY)
            if draft[i]:
                p.box(x1, t + step - 4, x1 + (x2 - x1) * draft[i] / LAST, t + step - 2, color)
            p.txt((x1 + x2) / 2, t + step * 0.46, draft[i], WHITE, 15, bold=True, width=x2 - x1 - 6)
            p.region(self._key("field:" + name), (x1, t, x2, t + step), f"{name} de 0 à 65535")
        y += step * 3.1
        width = (r - a) / len(PRIMARIES)
        for i, rgb in enumerate(PRIMARIES):
            x = a + i * width
            p.box(
                x + 2,
                y + 2,
                x + width - 2,
                y + step * 0.94,
                _paint(rgb),
                YELLOW if draft == rgb else DIM,
                2 if draft == rgb else 1,
            )
            p.region(self._key(f"mix:{i}"), (x, y, x + width, y + step), "Brouillon RGB   " + _numbers(rgb))
        y += step * 1.05
        sample = bool(target.selected and None not in target.programmer)
        caption = f"Prog. #{target.first}" if sample else "Prog. —"
        self._button(
            p,
            (a, y, mid, y + step),
            "sample",
            caption,
            sample,
            "Copier dans le brouillon le RGB du premier appareil sélectionné",
        )
        self._button(
            p,
            (mid, y, r, y + step),
            "reset",
            "Rétablir",
            draft != (value or NEUTRAL),
            "Abandonner le brouillon",
        )
        y += step
        end = y + step * 1.45
        pos = a + (r - a) * 0.57
        op = "STORE" if value is None else "REPLACE"
        label = "Enregistrer" if value is None else "Remplacer"
        self._button(p, (a, y, pos, end), op, label, self._can(op), ink=YELLOW, active=True)
        self._button(p, (pos, y, r, end), "REMOVE", "Supprimer", self._can("REMOVE"), ink=RED)
        if target.blind and value is not None and b - end > 18 * s:
            p.txt(mid, (b + end) / 2, "Blind · Case protégée", ORANGE, 12, width=r - a - 6 * s)

    def _footer(self, p, box):
        a, y, r, b = box
        s = p.scale
        p.box(*box, sheet.RULER)
        status, ink = self._status()
        caption = f"Appliquer ABS · #{self.slot}" if r - a > 540 * s else "Appliquer"
        left = r - (168 if r - a > 540 * s else 99) * s
        self._button(
            p,
            (left, y, r, b),
            "APPLY",
            caption,
            self._can("APPLY"),
            "Copier les trois valeurs absolues enregistrées sur toute la sélection",
            ink=YELLOW,
            active=True,
        )
        p.txt(a + 5 * s, (y + b) / 2, status, ink, 12, "w", width=left - a - 10 * s)

    def draw(self, p, box):
        a, y, r, b = box
        w, h = r - a, b - y
        if min(w, h) < 32:
            return
        self._sync(time.monotonic())
        old = p.scale
        try:
            wide = w >= 610 and h >= 318 or self.v.modal == "swatches" and w >= 525 and h >= 290
            s = p.scale = min(max(0.94, old), w / (650 if wide else 324), h / (345 if wide else 150))
            if not wide and self.field:
                self._number_pad(p, box)
                return
            if not wide and self.confirm:
                self._confirm_panel(p, box)
                return
            self._header(p, (a, y, r, y + 34 * s), wide)
            self._footer(p, (a, b - 34 * s, r, b))
            edge = r
            if wide:
                edge = r - min(350 * s, max(252 * s, w * 0.34))
                self._editor(p, (edge, y + 34 * s, r, b - 34 * s))
            self._pool(p, (a, y + 34 * s, edge, b - 34 * s))
        finally:
            p.scale = old
