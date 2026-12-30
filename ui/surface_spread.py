"""Matrix Editor. Un axe de répartition, sans déplacer les points ni envoyer de niveaux.

Repères visuels de l’éditeur d’axes
https://help.malighting.com/grandMA3/2.5/HTML/matricks.html
"""

from dataclasses import dataclass
import re
import time

if __package__:
    from . import gridview
    from .surface_paint import BLACK, EMPTY, KEY, BAR, SELECT, WHITE, SOFT, DIM, YELLOW, GREEN, ORANGE, BLUE
else:
    import gridview
    from surface_paint import BLACK, EMPTY, KEY, BAR, SELECT, WHITE, SOFT, DIM, YELLOW, GREEN, ORANGE, BLUE


PREFIX = "spread:"
TIMEOUT = 4.0
CAP, RULER = "#9999a4", "#1b1b1d"
AXES = {
    "ORDER": ("Ordre", SELECT, YELLOW),
    "X": ("X", "#63323c", "#ff9394"),
    "Y": ("Y", "#264972", BLUE),
    "Z": ("Z", "#23523e", GREEN),
}
FIELDS = {
    "block": ("Block", "Bloc", 1, 65535),
    "wings": ("Wings", "Ailes", 1, 32),
    "cycle": ("Groups", "Cycle · 0 pour Auto", 0, 65535),
    "offset": ("Offset", "Décalage", -65535, 65535),
}
DEFAULT = gridview.Spread()


def _command(revision, spread):
    return (
        f"GRIDEDIT {revision} DISTRIBUTE {spread.axis} BLOCK {spread.block} WINGS {spread.wings}"
        + (f" GROUPS {spread.cycle}" if spread.cycle else "")
        + (f" OFFSET {spread.offset}" if spread.offset else "")
        + (" REVERSE" if spread.reverse else "")
    )


@dataclass(frozen=True, slots=True)
class _Target:
    context: tuple
    revision: int
    grid: object
    spread: gridview.Spread
    order: tuple
    points: dict

    def matches(self, context, revision, grid):
        return (
            self.grid is grid
            and self.context[0] is context[0]
            and self.context == context
            and self.revision == revision
        )

    def same_selection(self, grid):
        return self.order == grid.order and self.order == tuple(grid.points) and self.points == grid.points


@dataclass(slots=True)
class _Pending:
    target: _Target
    spread: gridview.Spread
    focus: int | None
    sent: float
    receipt: str
    accepted: bool = False
    refused: bool = False


class SpreadEditor:
    """Les gestes modifient une proposition. Seul son bouton Apply peut la publier."""

    def __init__(self, v):
        self.v = v
        self.serial = 0
        self.pending = None
        self.reset()

    def reset(self):
        self.notice = "Envoi non confirmé · Relire" if self.pending else ""
        self.confirmed = False
        self.pending = None
        self._detach()

    def _detach(self):
        self.serial += 1
        self.target = self.presented = self.field = None
        self.text = self.error = ""
        self.draft = DEFAULT
        self.before = self.preview = {}
        self.span, self.start = 1, 0

    def _context(self):
        v = self.v
        if (
            not v.active
            or v.keys
            or v.guard.active
            or getattr(v, "modal", None)
            or getattr(v.desk, "lost", False)
            or getattr(v.desk, "closing", False)
            or not v.screen.uses("spread")
            or v.process is None
            or v.process is not v.desk.proc
            or v.process.poll() is not None
        ):
            return None
        views = getattr(v.screen, "views", None)
        return (v.process, v.context(), getattr(views, "screen", 1), getattr(views, "panes", ()))

    def _read(self, context):
        v, reader = self.v, self.v.selection
        if not context or not v.live or not v.data or not v.data.selected or reader.grid is None:
            return None
        # SelectionGrid already checks the order, the visible ranks, the
        # revision and Blind against the same SURFACE snapshot.
        key = reader._context()
        if not key or not reader._matches(key):
            return None
        d, grid = v.data, reader.grid
        if (
            len(grid.order) != d.selected
            or grid.order[0] != d.first
            or type(d.revision) is not int
            or not 0 <= d.revision <= 2**64 - 1
        ):
            return None
        return (*context, d.blind), d.revision, grid

    @property
    def dirty(self):
        return bool(self.target and (self.draft != self.target.spread or self.field))

    def _attach(self, current):
        context, revision, grid = current
        self._detach()
        self.target = _Target(context, revision, grid, grid.spread, grid.order, grid.points.copy())
        self.draft = grid.spread
        self.before, self.span = gridview.ranks(self.target.points, self.draft)
        self.preview, self.original_span = self.before, self.span

    def receive(self, line):
        # GRIDEDIT replies are shared and have no ticket. A matching success
        # alone cannot acknowledge this edit. A refusal must remain sticky
        # even if another client applied the same spread in the meantime.
        q = self.pending
        if q and isinstance(line, str):
            if line == q.receipt and not q.accepted:
                q.accepted = True
            elif line.startswith(("ERR ", "OK DISTRIBUTE ")):
                q.refused = True
        return False

    def _finish(self, current, in_time):
        pending, self.pending = self.pending, None
        old = pending.target
        self.confirmed = False
        if current:
            context, revision, grid = current
            self.confirmed = (
                in_time
                and pending.accepted
                and not pending.refused
                and context[0] is old.context[0]
                and context == old.context
                and revision == old.revision + 1
                and grid is not old.grid
                and grid.spread == pending.spread
                and old.same_selection(grid)
            )
            self.v.selection.focus = (
                pending.focus if self.confirmed and pending.focus in grid.points else grid.order[0]
            )
        self.notice = "Répartition relue" if self.confirmed else "Envoi non confirmé · Vérifier la grille"

    def tick(self, now):
        context = self._context()
        current = self._read(context)
        if self.pending:
            old = self.pending.target
            in_time = 0 <= now - self.pending.sent < TIMEOUT
            if (
                in_time
                and context
                and context[0] is old.context[0]
                and context == old.context[:-1]
                and (not current or current[2] is old.grid)
                and (
                    not self.v.live
                    or (
                        self.v.data.blind == old.context[-1]
                        and self.v.data.selected == len(old.order)
                        and self.v.data.first == old.order[0]
                    )
                )
            ):
                return
            self._finish(current, in_time)
            self.v.request()
        if self.target:
            if current and self.target.matches(*current):
                return
            self.notice = "Aperçu annulé · Contexte modifié" if self.dirty else ""
            self.confirmed = False
            self._detach()
            self.v.request()
        if current:
            self._attach(current)
            self.v.request()

    def _propose(self, draft):
        self.serial += 1
        self.presented = self.field = None
        self.text = self.error = self.notice = ""
        self.confirmed = False
        self.draft = draft
        try:
            if draft == self.target.spread:
                self.preview = self.before
                self.span = self.original_span
            else:
                self.preview, self.span = gridview.ranks(self.target.points, draft)
        except ValueError as error:
            self.error = str(error)
            self.preview, self.span = {}, 1

    def _apply(self, serial):
        target, draft = self.target, self.draft
        if (
            self.serial != serial
            or serial != self.presented
            or self.field
            or not self.dirty
            or self.error
            or not self.preview
            or target.revision >= 2**64 - 1
        ):
            return
        current = self._read(self._context())
        if (
            not current
            or not target.matches(*current)
            or target.grid.spread != target.spread
            or not target.same_selection(target.grid)
        ):
            self._detach()
            self.notice = "Cible modifiée · Relire"
            self.v.selection.reset()
            return
        v = self.v
        command = _command(target.revision, draft)
        self.pending = _Pending(
            target, draft, v.selection.focus, time.monotonic(), "OK " + command.split(" ", 2)[2]
        )
        self._detach()  # Invalidate the button before calling the dispatcher.
        self.notice, self.confirmed = "Vérification…", False
        try:
            if v.send(command) is False:
                raise OSError
        except (OSError, ValueError):
            self._finish(None, False)
        finally:
            # GRIDEDIT has no private receipt. A fresh, validated GRIDVIEW is
            # required even if the write failed without changing the revision.
            v.selection.reset()

    def _key(self, key):
        field = self.field
        _, title, lo, hi = FIELDS[field]
        if key == "close":
            self._propose(self.draft)
        elif key == "ok":
            if self.error:
                return
            try:
                n = (
                    gridview.signed(self.text, title)
                    if field == "offset"
                    else gridview.number(self.text, title, lo, hi)
                )
            except ValueError as exc:
                self.error = str(exc)
            else:
                self._propose(self.draft._replace(**{field: n}))
        elif key == "erase":
            self.text = self.error = ""
        elif key == "back":
            self.text, self.error = self.text[:-1], ""
        elif key == "sign" and field == "offset":
            self.text = self.text[1:] if self.text.startswith("-") else "-" + self.text
            self.error = ""
        elif key in "0123456789" and len(key) == 1:
            if len(self.text.lstrip("-")) < len(str(hi)):
                self.text += key
                self.error = ""
            else:
                self.error = "Trop de chiffres"

    def action(self, key):
        if type(key) is not str or not key.startswith(PREFIX):
            return False
        serial = self.serial
        self.tick(time.monotonic())
        if self.pending or not self.target or serial != self.serial:
            return True
        op = key[len(PREFIX) :]
        if op == "cancel":
            self._propose(self.target.spread)
        elif self.field:
            if op.startswith("key:"):
                self._key(op[4:])
        elif op == "default":
            self._propose(DEFAULT)
        elif op == "reverse":
            self._propose(self.draft._replace(reverse=not self.draft.reverse))
        elif op.startswith("axis:") and op[5:] in AXES:
            self._propose(self.draft._replace(axis=op[5:]))
        elif match := re.fullmatch(r"(input|inc|dec):(block|wings|cycle|offset)", op):
            method, field = match.groups()
            if method == "input":
                self.field, self.text, self.error = field, "", ""
                self.presented = None
                self.serial += 1
            else:
                _, _, low, high = FIELDS[field]
                n = getattr(self.draft, field) + (1 if method == "inc" else -1)
                if low <= n <= high:
                    self._propose(self.draft._replace(**{field: n}))
        elif match := re.fullmatch(r"page:(0|[1-9][0-9]{0,4})", op):
            if int(match[1]) < len(self.target.order):
                self.start = int(match[1])
        elif op == f"apply:{self.serial}":
            self._apply(self.serial)
        self.v.request()
        return True

    def _number_pad(self, p, box):
        x, t, r, b = box
        s = p.scale
        w = min(r - x, 780 * s)
        x = (x + r - w) / 2
        h = min(44 * s, (b - t) * 0.23)
        field = self.field
        title, label, _, _ = FIELDS[field]
        current = getattr(self.draft, field)
        p.box(x, t, x + w, t + h, SELECT)
        p.txt(x + 8 * s, t + h / 2, f"{title}   ·   {current}  →", WHITE, 13, "w", width=w * 0.58)
        p.txt(x + w - 10 * s, t + h / 2, self.text + "▏", YELLOW, 15, "e", True, width=w * 0.38)
        t += h
        keys = [(str(i % 10), str(i % 10)) for i in range(1, 11)]
        keys.extend((("sign", "±"), ("back", "⌫"), ("erase", "Clear"), ("close", "Annuler"), ("ok", "OK")))
        step = (b - t) / 3
        for index, (op, text) in enumerate(keys):
            left = x + index % 5 * w / 5
            y = t + index // 5 * step
            enabled = op != "sign" or field == "offset"
            p.button(
                (left, y, left + w / 5, y + step),
                PREFIX + "key:" + op if enabled else "",
                text,
                op == "ok",
                fg=None if enabled else DIM,
                size=13,
                tip=f"{label} · Saisie locale" if op == "ok" else text,
            )

    def _controls(self, p, box):
        x, t, r, b = box
        s = p.scale
        w = r - x
        d = self.draft
        split = t + (b - t) * 0.41
        for i, (axis, (name, fill, accent)) in enumerate(AXES.items()):
            a = x + i * w / 5
            chosen = d.axis == axis
            p.button(
                (a, t, a + w / 5, split),
                PREFIX + "axis:" + axis,
                name,
                chosen,
                bg=fill if chosen else KEY,
                edge=accent,
                size=14,
                bold=chosen,
                tip="Axe de calcul · " + name,
            )
        p.button(
            (r - w / 5, t, r, split),
            PREFIX + "reverse",
            "Reverse",
            d.reverse,
            edge=YELLOW if d.reverse else "",
            tip="Inverser les rangs",
            size=12,
        )
        h = b - split
        for i, (field, (name, title, lo, hi)) in enumerate(FIELDS.items()):
            a, z = x + i * w / 4, x + (i + 1) * w / 4
            value = getattr(d, field)
            changed = value != getattr(self.target.spread, field)
            caption = "Auto" if field == "cycle" and value == 0 else str(value)
            if w / s >= 545:
                pad = min(47 * s, (z - a) * 0.23)
                for left, key, text, enabled in (
                    (a, "dec", "−", value > lo),
                    (z - pad, "inc", "+", value < hi),
                ):
                    p.button(
                        (left, split, left + pad, b),
                        PREFIX + key + ":" + field if enabled else "",
                        text,
                        size=17,
                        bg=BAR,
                        fg=WHITE if enabled else DIM,
                        tip=f"{title} {text} 1",
                    )
                a, z = a + pad, z - pad
            p.bevel(a + 1, split + 1, z - 1, b - 1, SELECT if changed else KEY, 4)
            p.txt((a + z) / 2, split + h * 0.27, name, SOFT, 11, width=z - a - 5)
            p.txt(
                (a + z) / 2,
                split + h * 0.7,
                caption,
                YELLOW if changed else WHITE,
                15,
                bold=True,
                width=z - a - 5,
            )
            p.region(PREFIX + "input:" + field, (a, split, z, b), f"{title} · {lo} à {hi}")

    def _chart(self, p, box):
        x, t, r, b = box
        s = p.scale
        p.box(*box, RULER)
        if self.error:
            p.txt((x + r) / 2, (t + b) / 2, self.error, ORANGE, 13, width=r - x - 12)
            return
        target = self.target
        size = len(target.order)
        _, fill, ink = AXES[self.draft.axis]
        gap = min(35 * s, (r - x) * 0.1)
        labels = 49 * s
        count = max(1, min(24, int((r - x - 2 * gap - labels) / (62 * s))))
        ids = target.order[self.start : self.start + count]
        if b - t >= 95 * s:
            height = min((b - t) * 0.25, 31 * s)
            title = f"Rangs   ·   {self.start+1}–{self.start+len(ids)} / {size}"
            if r - x > 550 * s:
                title += (
                    "    ·    Trait blanc = rang actuel"
                    if self.dirty
                    else "    ·    Sélection du programmeur"
                )
            p.txt(x + 8 * s, t + height / 2, title, SOFT, 12, "w", width=r - x - 16 * s)
            t += height
        for a, n, caption in ((x, self.start - count, "‹"), (r - gap, self.start + count, "›")):
            enabled = self.start > 0 if a == x else n < size
            p.button(
                (a, t, a + gap, b),
                PREFIX + f"page:{max(0,n)}" if enabled else "",
                caption,
                size=17,
                fg=WHITE if enabled else DIM,
                tip="Parcourir la sélection",
            )
        x, r = x + gap, r - gap
        label_h = min(23 * s, (b - t) * 0.5)
        p.txt(x + labels / 2, t + label_h / 2, "FID", SOFT, 11, width=labels - 3)
        p.txt(x + labels / 2, b - label_h / 2, "Rang", SOFT, 11, width=labels - 3)
        x += labels
        width = min(124 * s, (r - x) / len(ids))
        scale = max(self.span, self.original_span)
        for i, ident in enumerate(ids):
            a, z = x + i * width, x + (i + 1) * width
            rank, old = self.preview[ident], self.before[ident]
            focused = ident == self.v.selection.focus
            p.box(a + 1, t + 1, z - 1, b - 1, fill if focused else KEY, YELLOW if focused else "")
            p.txt((a + z) / 2, t + label_h / 2, ident, WHITE, 12, width=width - 5)
            p.txt(
                (a + z) / 2,
                b - label_h / 2,
                rank,
                YELLOW if rank != old else ink,
                13,
                bold=True,
                width=width - 5,
            )
            if b - t - 2 * label_h > 11 * s:
                y = b - label_h
                space = y - t - label_h
                p.box(a + width * 0.24, y - max(2, space * rank / scale), z - width * 0.24, y, ink)
                if self.dirty:
                    y -= space * old / scale
                    p.line(a + width * 0.14, y, z - width * 0.14, y, color=WHITE, w=1.5)
            xx, yy, zz = target.points[ident]
            p.region(
                PREFIX + "info",
                (a, t, z, b),
                f"#{self.start+i+1} · ID {ident} · X {xx} Y {yy} Z {zz} · Rang {old} → {rank}",
            )

    def draw(self, p, box):
        x, y, r, b = box
        p.box(*box, EMPTY)
        if r - x < 230 or b - y < 120:
            p.txt((x + r) / 2, (y + b) / 2, "Matrix Editor", SOFT, 12, width=r - x - 6)
            return
        original = p.scale
        try:
            p.scale = min(max(0.94, original), (r - x) / 300, (b - y) / 157)
            self._draw(p, box)
        finally:
            p.scale = original

    def _draw(self, p, box):
        x, y, r, b = box
        s = p.scale
        context = self._context()
        current = self._read(context)
        available = bool(self.target and current and self.target.matches(*current))
        header = y + min(40 * s, (b - y) * 0.18)
        foot = b - min(40 * s, (b - y) * 0.19)
        p.box(x, y, r, header, CAP)
        right = r
        if available and not self.field:
            right = r - 62 * s
            p.button(
                (right, y, r, header),
                PREFIX + "default",
                "Reset",
                size=12,
                tip="Préparer la répartition d’origine sans l’appliquer",
            )
        left = x + 7 * s
        if right - x >= 384 * s:
            p.icon("grid", left + 10 * s, (y + header) / 2, 20 * s, BLACK)
            left += 27 * s
        if available:
            blind = self.v.data.blind
            right -= 71 * s
            p.bevel(right, y + 3, right + 68 * s, header - 3, KEY)
            p.txt(
                right + 34 * s,
                (y + header) / 2,
                "BLIND" if blind else "Direct",
                ORANGE if blind else GREEN,
                12,
                bold=True,
                width=62 * s,
            )
        title = "Matrix Editor"
        if available and right - left >= 315 * s:
            title += f"   ·   {len(self.target.order)} ID   ·   Rév. {self.target.revision}"
        p.txt(left, (y + header) / 2, title, BLACK, 14, "w", True, width=right - left - 3 * s)
        if not available:
            text = self.notice if self.pending or self.notice and not self.confirmed else ""
            if not text and context and self.v.live:
                text = (
                    (self.v.selection.note or "Lecture de la grille…")
                    if self.v.data.selected
                    else "Aucune sélection"
                )
            p.txt((x + r) / 2, (header + b) / 2, text or "En attente du pupitre", SOFT, 13, width=r - x - 10)
            return
        if self.field:
            self._number_pad(p, (x, header, r, foot))
        else:
            middle = header + min(133 * s, (foot - header) * 0.59)
            self._controls(p, (x, header, r, middle))
            self._chart(p, (x, middle, r, foot))
        p.box(x, foot, r, b, BAR)
        if self.field:
            _, title, lo, hi = FIELDS[self.field]
            info = self.error or f"{title} · {lo} à {hi}"
            p.txt((x + r) / 2, (foot + b) / 2, info, ORANGE if self.error else SOFT, 12, width=r - x - 8)
            return
        ready = self.dirty and not self.error and self.target.revision < 2**64 - 1
        if ready:
            self.presented = self.serial
        caption = self.notice or (
            "À corriger" if self.error else "Aperçu" if self.dirty else "Rangs du moteur"
        )
        accent = (
            GREEN
            if self.confirmed
            else ORANGE if self.error or self.notice else YELLOW if self.dirty else SOFT
        )
        span = min(113 * s, (r - x) * 0.26)
        p.txt(x + 6 * s, (foot + b) / 2, caption, accent, 12, "w", width=r - x - 2 * span - 10 * s)
        p.button(
            (r - 2 * span, foot, r - span, b),
            PREFIX + "cancel" if self.dirty else "",
            "Annuler",
            fg=WHITE if self.dirty else DIM,
            size=13,
            tip="Abandonner les réglages locaux",
        )
        p.button(
            (r - span, foot, r, b),
            PREFIX + f"apply:{self.serial}" if ready else "",
            "Apply",
            active=ready,
            fg=YELLOW if ready else DIM,
            size=13,
            bold=True,
            tip="Valider une seule répartition sur la sélection affichée",
        )
