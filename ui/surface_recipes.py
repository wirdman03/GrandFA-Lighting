"""Recettes d’une cue et simulation en lecture seule sur le pupitre.

Repères de présentation de la liste de cues et des lignes de recette
https://help.malighting.com/grandMA3/2.5/HTML/cue_recipe.html
https://help.malighting.com/grandMA3/2.5/HTML/recipes.html
"""

from dataclasses import dataclass
import re
import time

if __package__:
    from . import surface_cue_number as cue_ids
    from . import recipes, surface_data as data, surface_sheet as sheet
    from .surface_paint import BLACK, WHITE, DIM, SOFT, KEY, SELECT, GREEN, ORANGE, RED, YELLOW, PURPLE
else:
    import surface_cue_number as cue_ids
    import recipes, surface_data as data, surface_sheet as sheet
    from surface_paint import BLACK, WHITE, DIM, SOFT, KEY, SELECT, GREEN, ORANGE, RED, YELLOW, PURPLE


PREFIX = "recipe:"
PERIOD, TIMEOUT = 0.20, 3.0
MODES = {"MERGE": "Fusion", "REPLACE": "Remplacement", "AUTO": "Auto"}
MAX_TAG = 2**32 - 1
MAX_VALUES = 2 * 65535 * len(recipes.ATTRIBUTES)
QUERY = re.compile(
    r"(RECIPES|COOKCHECK) ([1-9][0-9]{0,4}:[0-9.]{1,8})"
    r"(?: (MERGE|REPLACE|AUTO))? (0|[1-9][0-9]{0,6}) ([1-9][0-9]{0,9})"
)
ANSWER = re.compile(r"(?:OK|ERR) (RECIPES|COOKCHECK|SURFACE) #([1-9][0-9]{0,19})(?= |$)")


def valid_query(text):
    """Autoriser uniquement les deux lectures paginées avec ticket de l’éditeur."""
    if type(text) is not str or not (m := QUERY.fullmatch(text)):
        return False
    kind, address, mode, start, tag = m.groups()
    try:
        cue_ids.parse_address(address)
    except ValueError:
        return False
    return (
        (kind == "COOKCHECK") == bool(mode)
        and int(start) < (MAX_VALUES if mode else 65535)
        and int(start) % recipes.PAGE == 0
        and int(tag) <= MAX_TAG
    )


def _surface_tag():
    if __package__:
        from .surface import TAGS
    else:
        from surface import TAGS
    return next(TAGS)


@dataclass(frozen=True, slots=True)
class _Read:
    kind: str
    tag: int
    sent: float
    serial: int


def _adjacent(left, right):
    """Les deux pages se touchent, même en revenant en arrière."""
    older, newer = sorted((left, right), key=lambda p: p.start)
    if (
        older.start + recipes.PAGE != newer.start
        or older.total != newer.total
        or older.mode != newer.mode
        or not older.rows
        or not newer.rows
        or max(older.rows) >= min(newer.rows)
    ):
        raise ValueError
    if isinstance(older, recipes.Preview):
        if (older.erased, older.dropped, older.collisions) != (newer.erased, newer.dropped, newer.collisions):
            raise ValueError
        recipes._counts(newer, older.rows | newer.rows)
    elif older.stale != newer.stale:
        raise ValueError


def _check_links(page, preview):
    # La vérification croisée exige toutes les lignes source. Ne pas déduire
    # qu’un preset manque quand on ne possède qu’une page parmi plusieurs.
    if page.total == len(page.rows):
        links = {(r.attr, r.kind, f"P{r.preset}:{r.offset}") for r in page.rows.values()}
        if any(
            value != "-" and (attr, kind, value) not in links
            for (_, attr, kind), (_, value) in preview.rows.items()
        ):
            raise ValueError
    if not page.stale and (
        preview.dropped or any(action in ("ADD", "UPDATE") for action, _ in preview.rows.values())
    ):
        raise ValueError


class RecipeSheet:
    """Une fenêtre locale sur les cues, une page de recettes et un aperçu à la demande."""

    def __init__(self, v):
        self.v = v
        self.serial = 0
        self.reset()

    def reset(self):
        self.process, self.seq = self.v.process, self.v.sequence
        self.key = self.window = None
        self.manual = self.fallback = self.cue_start = 0
        self.after = 0
        self._clear()

    def _invalidate(self):
        self.serial += 1
        self.pending = self.neighbor = self.focus = None
        self.error = ""

    def _clear(self):
        self._invalidate()
        self.page = self.check = None
        self.row = self.source_row = 0
        self.inspecting = False
        self.mode = "MERGE"

    def _linked(self):
        return getattr(getattr(self.v, "cues", None), "show_recipes", False) and self.v.screen.uses(
            "sequence"
        )

    def inspect(self, cue):
        if not self._sync():
            return
        if cue and not any(c.id == cue for c in self.v.data.cues):
            sheet = self.v.cues._ready()
            if not sheet or cue not in sheet.index:
                return
        self.manual = cue
        self._sync()
        self.v.request()

    def _visible(self):
        v = self.v
        return (
            v.active
            and not v.keys
            and not v.guard.active
            and not getattr(v, "modal", None)
            and (v.screen.uses("recipes") or self._linked())
            and v.live
            and v.data is not None
            and v.process is not None
            and v.process is v.desk.proc
            and v.process.poll() is None
            and v.sequence == v.data.sequence
        )

    def _sync(self):
        v = self.v
        if self.process is not v.process or self.seq != v.sequence:
            self.reset()
        key = None
        if self._visible():
            d = v.data
            if self.key is None:
                self.cue_start = d.cue_start if d.cues else 0
            if self.key is None or self.key[:2] != (d.revision, d.cue_total):
                self.window = None
                self.fallback = d.cues[0].id if d.cues else 0
                if self.cue_start >= d.cue_total:
                    self.cue_start = 0
                if not d.cue_total:
                    self.manual = 0
            if self.window is None and d.cue_start == self.cue_start:
                self.window = d.cues
            cue = self.manual or d.active or self.fallback
            key = d.revision, d.cue_total, cue
        if key != self.key:
            self._clear()
            self.key = key
            self.v.request()
        return key

    @property
    def _table(self):
        return self.check if self.inspecting else self.page

    def _fail(self):
        # Un aperçu refusé peut révéler une révision plus récente que le
        # dernier SURFACE. Exiger une nouvelle lecture avant édition.
        self._clear()
        self.error = "Lecture non confirmée · Relire"
        self.v.request()

    def tick(self, now):
        key = self._sync()
        if not key or not key[1]:
            return
        if self.pending:
            if not 0 <= now - self.pending.sent < TIMEOUT:
                self._fail()
            return
        if self.error or now < self.after:
            return
        if self.window is None:
            # Garder les curseurs communs de la feuille de conduite intacts.
            kind, tag = "SURFACE", _surface_tag()
            # SURFACE CUES3 must match the main page when enabled.
            query = f"SURFACE {tag} 1 65535 65535 {self.seq} {self.cue_start}"
        elif key[2] and self._table is None:
            tag = (next(recipes.REQUESTS) - 1) % MAX_TAG + 1
            kind = "COOKCHECK" if self.inspecting else "RECIPES"
            mode = " " + self.mode if self.inspecting else ""
            start = self.row // recipes.PAGE * recipes.PAGE
            query = f"{kind} {self.seq}:{key[2]}{mode} {start} {tag}"
            if not valid_query(query):
                self._fail()
                return
        else:
            return
        self.after = now + PERIOD
        self.pending = _Read(kind, tag, now, self.serial)
        try:
            if not self.v.desk.poll_display(query):
                self._fail()
        except (OSError, ValueError):
            self._fail()

    def _read_cues(self, line, tag):
        page = data.parse(line, tag, 1, 65535, 65535, self.seq, self.cue_start)
        if (page.revision, page.cue_total) != self.key[:2] or not page.cues:
            raise ValueError
        d = self.v.data
        positions = dict(enumerate(d.cues, d.cue_start))
        for i, row in enumerate(page.cues, self.cue_start):
            if positions.setdefault(i, row) != row:
                raise ValueError
        last = -1, 0
        for i, row in sorted(positions.items()):
            if cue_ids.ordinal(row.id) - cue_ids.ordinal(last[1]) < i - last[0]:
                raise ValueError
            last = i, row.id
        self.window = page.cues
        if not self.fallback:
            self.fallback = page.cues[0].id

    def _read_table(self, parts):
        cue = f"{self.seq}:{self.key[2]}"
        start = self.row // recipes.PAGE * recipes.PAGE
        if self.inspecting:
            page = recipes.preview(parts, cue, start, self.mode)
            _check_links(self.page, page)
        else:
            page = recipes.recipes(parts, cue, start)
            if not page.exists:
                raise ValueError
        if page.revision != self.key[0] or (self.row and self.row >= page.total):
            raise ValueError
        if self.neighbor:
            _adjacent(self.neighbor, page)
        if self.inspecting:
            self.check = page
        else:
            self.page = page
            if not page.total and page.mode == "COOKED":
                self.mode = "AUTO"
        self.neighbor = None

    def receive(self, line):
        q = self.pending
        if not q or type(line) is not str or not (head := ANSWER.match(line)):
            return False
        if head.groups() != (q.kind, str(q.tag)):
            return False
        self.pending = None
        if not self._sync() or q.serial != self.serial:
            return True
        try:
            if (
                not 0 <= time.monotonic() - q.sent < TIMEOUT
                or not line.startswith("OK ")
                or len(line) >= 8192 - 2
                or not line.isascii()
                or not line.isprintable()
            ):
                raise ValueError
            if q.kind == "SURFACE":
                self._read_cues(line, q.tag)
            else:
                # Les parseurs de l’éditeur acceptent aussi des nombres saisis
                # au clavier. Le moteur répond avec les entiers canoniques.
                if re.search(r"[ =@:](?:0[0-9]|-0|\+)|@P0", line):
                    raise ValueError
                self._read_table(line.split(" ")[3:])
        except ValueError:
            self._fail()
        else:
            self.serial += 1
            self._sync()
            self.v.request()
        return True

    def _ready(self):
        return self.page is not None and not self.pending and not self.error and self.window is not None

    def _can_preview(self):
        return self._ready() and bool(self.page.total or self.page.mode == "COOKED")

    def _can_edit(self):
        return self._ready() and self._table is not None and callable(getattr(self.v, "open_recipes", None))

    def action(self, key):
        if type(key) is not str or not key.startswith(PREFIX):
            return False
        if not self._sync():
            return True
        op = key[len(PREFIX) :]
        table = self._table
        if op == "read":
            self.window = None
            self._clear()
        elif op == "follow":
            self.manual = 0 if self.manual else self.key[2]
            if self._linked():
                self.v.cues.chosen = self.manual
        elif op == "mode" and self._can_preview() and self.page.total:
            order = tuple(MODES)
            self.mode = order[(order.index(self.mode) + 1) % len(order)]
            if self.inspecting:
                self._invalidate()
                self.check, self.row = None, 0
        elif op == "preview" and (self.inspecting or self._can_preview()):
            self._invalidate()
            self.inspecting = not self.inspecting
            self.check = None
            if self.inspecting:
                self.source_row, self.row = self.row, 0
            else:
                self.row = self.source_row
        elif op == f"edit:{self.serial}" and self._can_edit():
            self.v.open_recipes(self.seq, self.key[2])
        elif op.startswith("cue:"):
            for row in self.window or ():
                if op == f"cue:{row.id}":
                    self.manual = row.id
                    if self._linked():
                        self.v.cues.chosen = row.id
                    break
        elif match := re.fullmatch(r"(list|row|focus):(0|[1-9][0-9]{0,6})", op):
            kind, n = match[1], int(match[2])
            if (
                kind == "list"
                and self.window
                and not self.error
                and not self.pending
                and not self.neighbor
                and n < self.key[1]
                and 0 < abs(n - self.cue_start) <= data.CUES
            ):
                self._invalidate()
                self.cue_start, self.window = n, None
            elif kind == "focus" and table and table.start <= n < table.start + len(table.rows):
                self.focus = None if n == self.focus else n
            elif kind == "row" and table and n < table.total and not self.pending and not self.error:
                start = n // recipes.PAGE * recipes.PAGE
                if abs(start - table.start) <= recipes.PAGE:
                    self.row, self.focus = n, None
                    if start != table.start:
                        self._invalidate()
                        self.neighbor = table
                        if self.inspecting:
                            self.check = None
                        else:
                            self.page = None
        self._sync()
        self.v.request()
        return True

    def _header(self, p, box):
        a, y, r, b = box
        s, h = p.scale, b - y
        width = (r - a) / s
        p.box(*box, sheet.CAP)
        tools = (
            (
                "follow",
                "Manuel" if self.manual else "Suivi",
                bool(self.manual),
                self.key and self.key[2],
                "Suivre la cue active ou maintenir la cue affichée",
            ),
            (
                "mode",
                MODES[self.mode],
                False,
                self._can_preview() and self.page.total,
                "Mode de simulation · " + recipes.HELP[self.mode],
            ),
            (
                "preview",
                "Retour" if self.inspecting else "Aperçu",
                self.inspecting,
                self.inspecting or self._can_preview(),
                "Revenir aux recettes" if self.inspecting else "Simuler le calcul sans modifier la cue",
            ),
            (
                f"edit:{self.serial}",
                "Éditer",
                False,
                self._can_edit(),
                "Ouvrir l’éditeur détaillé pour cette cue",
            ),
        )
        step = min(100 * s, (r - a - (86 if r - a < 330 else 108) * s) / len(tools))
        for op, label, active, enabled, tip in reversed(tools):
            left = r - step
            key = PREFIX + op if enabled else ""
            if op == "mode":
                ink = ORANGE if self.mode == "REPLACE" else WHITE
                if self.mode == "REPLACE" and step < 92 * s:
                    label = "Rempl."
                p.box(left + 1, y + 1, r - 1, b - 1, KEY)
                p.txt(
                    r - step / 2,
                    y + h * 0.26,
                    "Simulation" if step > 74 * s else "Mode",
                    SOFT if enabled else DIM,
                    10,
                    width=step - 4,
                )
                p.txt(r - step / 2, y + h * 0.70, label, ink if enabled else DIM, 12, width=step - 4)
                p.region(key, (left, y, r, b), tip)
            else:
                p.button(
                    (left, y, r, b),
                    key,
                    label,
                    active,
                    fg=None if enabled else DIM,
                    tip=tip,
                    size=13 if step > 80 * s else 11,
                    edge=YELLOW if active else "",
                )
            r = left
        x = a + 6 * s
        if width > 570:
            p.icon("grid", x + 10 * s, y + h * 0.5, 20 * s, BLACK)
            x += 25 * s
        title, address = "Recipes", "Hors ligne"
        if self.key:
            cue = self.key[2]
            name = next((c.name for c in self.window or () if c.id == cue), "")
            address = f"Seq {self.seq}   Cue {cue or '–'}" if r - x > 158 * s else f"{self.seq}:{cue or '–'}"
            if name:
                address += "   ·   " + name
            if self.v.data.blind:
                title += "   Blind"
        p.txt(x, y + h * 0.29, title, BLACK, 14, "w", True, width=r - x - 4)
        p.txt(x, y + h * 0.74, address, BLACK, 12, "w", width=r - x - 4)
        p.region(PREFIX + "read", (a, y, r, b), "Relire la cue et les recettes")

    def _ribbon(self, p, box):
        a, y, r, b = box
        s, mid = p.scale, (y + b) / 2
        total = self.key[1] if self.key else 0
        nav = 31 * s
        widest = max(
            (p.face(13, True).measure(str(c.id)) for c in self.window or ()
             if isinstance(c.id, cue_ids.CueNumber)), default=0,
        )
        pitch = max(82 * s, widest + 11 * s)
        capacity = min(data.CUES, max(1, int((r - a - 2 * nav) / pitch)))
        p.box(*box, sheet.RULER)
        for x, text, start, enabled in (
            (a, "‹", max(0, self.cue_start - capacity), self.cue_start > 0),
            (r - nav, "›", self.cue_start + capacity, self.cue_start + capacity < total),
        ):
            enabled = (
                enabled
                and total
                and self.window
                and not self.pending
                and not self.error
                and not self.neighbor
            )
            p.button(
                (x, y, x + nav, b),
                PREFIX + f"list:{start}" if enabled else "",
                text,
                fg=WHITE if enabled else DIM,
                size=18,
                tip="Parcourir les cues sans les lancer",
            )
        if not self.key or not self.window:
            p.txt((a + r) / 2, mid, "Cues" if not total else "Lecture des cues…", SOFT, 12)
            return
        step = (r - a - 2 * nav) / capacity
        for i, cue in enumerate(self.window[:capacity]):
            x = a + nav + i * step
            active, chosen = cue.id == self.v.data.active, cue.id == self.key[2]
            color = "#284869" if chosen else KEY
            p.box(x + 1, y + 2, x + step - 1, b - 2, color, GREEN if active else "", 2)
            label = str(cue.id)
            if cue.name and step > 108 * s:
                if not isinstance(cue.id, cue_ids.CueNumber) or (
                    p.face(13, chosen).measure(label + "   …") <= step - 10 * s
                ):
                    label += "   " + cue.name
            p.txt(
                x + step / 2,
                mid,
                label,
                GREEN if active else YELLOW if chosen else WHITE,
                13,
                bold=chosen,
                width=step - 10 * s,
            )
            p.region(
                PREFIX + f"cue:{cue.id}",
                (x, y, x + step, b),
                f"Afficher la cue {cue.id}  {cue.name} sans la lancer",
            )

    def _status(self, wide):
        if self.error:
            return self.error, RED
        if not self.key:
            return "Lecture suspendue", DIM
        if not self.key[1]:
            return "Aucune cue dans la séquence", SOFT
        if self.inspecting:
            check = self.check
            if not check:
                return "Simulation en cours…", YELLOW
            if wide:
                c = "s" if check.collisions > 1 else ""
                e = "s" if check.erased > 1 else ""
                d = "s" if check.dropped > 1 else ""
                summary = (
                    f"Simulation   ·   {check.collisions} collision{c}   ·   "
                    f"{check.erased} saisie{e} effacée{e}   ·   {check.dropped} calcul{d} retiré{d}"
                )
            else:
                summary = (
                    f"Aperçu · Conflits {check.collisions} · "
                    f"Effacés {check.erased} · Retraits {check.dropped}"
                )
            color = RED if check.erased else ORANGE if check.collisions or check.dropped else GREEN
            return summary, color
        if not self.page:
            return "Lecture des recettes…", SOFT
        if self.page.stale:
            return "Calcul figé   ·   À recalculer", ORANGE
        return ("Dynamique" if self.page.mode == "AUTO" else "Calcul figé"), GREEN

    def _cells(self, item):
        key, row = item
        if not self.inspecting:
            delta = f"{row.offset:+d}" if row.offset else "0"
            text = (
                f"Ligne {key}   ·   Groupe {row.group}   ·   Preset {row.preset}   ·   "
                f"{row.attr} {recipes.KINDS[row.kind]}   ·   Décalage {delta}"
            )
            return (key, f"G {row.group}", f"P {row.preset}", row.attr, row.kind, delta), text, GREEN
        fixture, attr, layer = key
        change, proposal = row
        value = "—" if proposal == "-" else proposal
        color = (
            RED
            if change == "ERASE"
            else ORANGE if change == "DROP" or (change == "KEEP" and proposal != "-") else GREEN
        )
        action = recipes.ACTIONS[change]
        text = (
            f"Simulation   ·   ID {fixture}   ·   {attr} {recipes.KINDS[layer]}   ·   {action}   ·   {value}"
        )
        return (fixture, attr, layer, value, action), text, color

    def _table_draw(self, p, box, table):
        a, y, r, b = box
        s = p.scale
        w = (r - a) / s
        wide = w >= 560
        p.box(*box, sheet.VALUE)
        line, color = self._status(wide)
        p.txt(a + 7 * s, y + 11 * s, line, color, 12, "w", True, width=r - a - 14 * s)
        y += 22 * s
        if not table or not table.rows:
            if self.error:
                p.button(
                    ((a + r) / 2 - 48 * s, y + 3 * s, (a + r) / 2 + 48 * s, y + 31 * s),
                    PREFIX + "read",
                    "Relire",
                )
            elif table:
                label = "Aucune valeur proposée" if self.inspecting else "Aucune ligne de recette"
                p.txt((a + r) / 2, (y + b) / 2, label, SOFT, 14, width=r - a - 10 * s)
            return
        if self.inspecting:
            columns = ("ID", "Attribut", "Couche", "Proposition", "Simulation")
            weights = (12, 17, 14, 24, 33)
        else:
            columns = ("Nº", "Sélection", "Valeurs", "Attribut", "Couche", "Décalage")
            weights = (11, 20, 19, 17, 15, 18)
        if w < 430:
            columns = (
                ("ID", "Attr.", "Type", "Preset", "Effet")
                if self.inspecting
                else ("Nº", "Groupe", "Preset", "Attr.", "Type", "Δ")
            )
        xs = [a + (r - a) * sum(weights[:i]) / 100 for i in range(len(weights) + 1)]
        for i, text in enumerate(columns):
            x, end = xs[i : i + 2]
            p.box(x + 1, y, end, y + 21 * s, sheet.RULER)
            p.txt((x + end) / 2, y + 10 * s, text, SOFT, 12, width=end - x - 4)
        y += 22 * s
        bottom = b - 29 * s
        details = bottom - y >= 85 * s
        if details:
            bottom -= 24 * s
        n = min(recipes.PAGE, max(1, int((bottom - y) / (26 * s))))
        step = min(34 * s, (bottom - y) / n)
        first = (self.row - table.start) // n * n
        rows = tuple(table.rows.items())
        visible = rows[first : first + n]
        detail = (
            recipes.HELP[self.mode]
            if self.inspecting
            else "La dernière ligne ciblant le même attribut et la même couche est prioritaire."
        )
        for j, item in enumerate(visible):
            t = y + j * step
            index = table.start + first + j
            fields, tip, ink = self._cells(item)
            selected = self.focus == index
            if selected:
                detail = tip
            for i, field in enumerate(fields):
                x, end = xs[i : i + 2]
                bg = sheet.SELECTED if j % 2 else KEY
                if not self.inspecting and i in (1, 2):
                    bg = "#254435" if j % 2 else "#213c31"
                p.box(x + 1, t, end, t + step - 1, SELECT if selected else bg)
                fg = PURPLE if field == "REL" else ink if self.inspecting and i == 4 else WHITE
                p.txt(
                    (x + end) / 2,
                    t + step / 2,
                    field,
                    YELLOW if selected else fg,
                    13 if wide else 12,
                    bold=i == 0,
                    width=end - x - 5,
                )
            p.region(PREFIX + f"focus:{index}", (a, t, r, t + step), tip)
        if details:
            p.box(a, bottom, r, bottom + 24 * s, sheet.RULER)
            p.txt(a + 7 * s, bottom + 12 * s, detail, SOFT, 12, "w", width=r - a - 14 * s)
        nav = (43 if wide else 33) * s
        p.box(a, b - 29 * s, r, b, sheet.RULER)
        for x, text, target, tip in (
            (a, "«", table.start - recipes.PAGE, "Page précédente"),
            (a + nav, "‹", table.start + first - 1, "Lignes précédentes"),
            (
                r - 2 * nav,
                "›",
                table.start + first + n if first + n < recipes.PAGE else table.start + recipes.PAGE,
                "Lignes suivantes",
            ),
            (r - nav, "»", table.start + recipes.PAGE, "Page suivante"),
        ):
            enabled = 0 <= target < table.total and not self.pending and not self.error
            p.button(
                (x, b - 29 * s, x + nav, b),
                PREFIX + f"row:{target}" if enabled else "",
                text,
                size=17,
                fg=WHITE if enabled else DIM,
                tip=tip,
            )
        position = f"{table.start+first+1}–{table.start+first+len(visible)} / {table.total}"
        if wide:
            position = ("Valeurs   " if self.inspecting else "Lignes   ") + position
        p.txt((a + r) / 2, b - 14 * s, position, WHITE, 12, width=r - a - 4 * nav - 6 * s)

    def draw(self, p, box):
        a, y, r, b = box
        if min(r - a, b - y) < 32:
            return
        self._sync()
        old = p.scale
        try:
            s = p.scale = min(max(0.94, old), (r - a) / 345, (b - y) / 170)
            self._header(p, (a, y, r, y + 36 * s))
            self._ribbon(p, (a, y + 36 * s, r, y + 68 * s))
            self._table_draw(p, (a, y + 68 * s, r, b), self._table)
        finally:
            p.scale = old
