"""Filtre ponctuel du programmeur. La seule écriture est le lot relu et confirmé."""
from dataclasses import dataclass
from itertools import count
import re
import time

if __package__:
    from .profiles import ATTRIBUTES
    from .surface_panels import FEATURES
    from .surface_paint import BLACK, EMPTY, DARK, KEY, BAR, SELECT, LINE, WHITE, SOFT, DIM, YELLOW, GREEN, RED, CYAN, ORANGE
else:
    from profiles import ATTRIBUTES
    from surface_panels import FEATURES
    from surface_paint import BLACK, EMPTY, DARK, KEY, BAR, SELECT, LINE, WHITE, SOFT, DIM, YELLOW, GREEN, RED, CYAN, ORANGE


_TAGS = count(1)
_TIMEOUT = 2.0
_ALL = frozenset(ATTRIBUTES)
_GROUPS = dict(FEATURES)
# Each row shares its parent with the corresponding feature on the desk.
_ROWS = (
    ("Dimmer", "Intensité", "DIM"),
    ("Position", "Axes", "PAN TILT"),
    ("Position", "Vitesse", "PANSPEED TILTSPEED"),
    ("Gobo", "Roues", "GOBO GOBOROT GOBO2 GOBOROT2 ROTATE"),
    ("Color", "Additif", "R G B W A LIME UV"),
    ("Color", "Soustractif", "C M Y"),
    ("Color", "Filtres", "CTO CTB CCT COLOR COLOR2"),
    ("Beam", "Faisceau", "PRISM PRISMROT FROST"),
    ("Beam", "Obturateur", "SHUTTER STROBE"),
    ("Focus", "Optique", "ZOOM FOCUS IRIS"),
    ("Control", "Commande", "CONTROL FAN SPEED"),
    ("Control", "Aux 1 – 8", "AUX1 AUX2 AUX3 AUX4 AUX5 AUX6 AUX7 AUX8"),
    ("Control", "Aux 9 – 16", "AUX9 AUX10 AUX11 AUX12 AUX13 AUX14 AUX15 AUX16"),
)
_GRID = tuple((group, feature, *body.split()) for group, feature, body in _ROWS)
_SETS = {**_GROUPS, **{r[1]: r[2:] for r in _GRID}, **{a: (a,) for a in _ALL}}
_SHORT = {"PANSPEED": "Pan Spd", "TILTSPEED": "Tilt Spd", "GOBOROT": "Gobo Rot",
          "GOBOROT2": "Gobo2 Rot", "PRISMROT": "Prism Rot", "SHUTTER": "Shutter"}


@dataclass(frozen=True)
class Value:
    name: str
    missing: int
    active: bool
    kind: str
    level: int | None

    @property
    def problem(self):
        if self.missing:
            return f"{self.name} absent du projecteur {self.missing}"
        if self.level is None:
            return f"{self.name} animé ({self.kind})"
        return ""


@dataclass(frozen=True)
class Preview:
    revision: int
    source: int
    target: int
    selected: int
    first: int
    blind: bool
    relative: int
    values: tuple[Value, ...]

    def batch(self, mask, active):
        values = [v for v in self.values if v.name in mask and (v.active or not active)]
        if not values:
            raise ValueError("Aucune valeur absolue retenue. Vérifie le masque et la source.")
        steps = [f"SELECT {self.target}"] if self.target else []
        for value in values:
            if value.problem:
                raise ValueError(value.problem + ". Retire cet attribut ou choisis Compatibles.")
            steps.append(f"SET {value.name} {value.level}")
        return f"SURFEDIT {self.revision} BATCH " + " ; ".join(steps)


def _check(condition):
    if not condition:
        raise ValueError("Réponse At Filter invalide.")


def _number(text, low, high):
    _check(re.fullmatch(r"0|[1-9][0-9]{0,19}", text) and low <= int(text) <= high)
    return int(text)


def parse(line, tag, snapshot, source, target=0):
    """Aucune fusion de réponses. Toutes les dimensions de l'aperçu doivent concorder."""
    selected, first = (1, target) if target else (snapshot.selected, snapshot.first)
    _check(type(tag) is int and 1 <= tag < 2**64 and 0 <= snapshot.revision < 2**64 - 1)
    _check(type(source) is int and 1 <= source <= 65535 and type(target) is int and 0 <= target <= 65535)
    _check(1 <= selected <= 4096 and 1 <= first <= 65535 and source != first)
    prefix = (f"OK ATVIEW #{tag} revision={snapshot.revision} source={source} target={target} "
              f"selected={selected} first={first} blind={int(snapshot.blind)} relative=")
    _check(isinstance(line, str) and len(line) < 4096 and line.isascii() and line.isprintable()
           and line.startswith(prefix))
    relative, n, *rows = line[len(prefix):].split(" ")
    relative = _number(relative, 0, len(_ALL))
    _check(n == f"count={len(rows)}" and len(rows) <= len(_ALL))
    values = []
    for row in rows:
        name, missing, marker, kind, raw = row.split("@")
        _check(name in _ALL and (not values or name > values[-1].name) and marker in ("1", "2"))
        missing = _number(missing, 0, 65535)
        _check(missing != source and (selected > 1 or missing in (0, first)))
        if kind in ("CYCLE", "PHASER"):
            _check(raw == "-")
            level = None
        else:
            if kind != "V":
                _check(kind.startswith("P"))
                _number(kind[1:], 1, 65535)
            level = _number(raw, 0, 65535)
        values.append(Value(name, missing, marker == "1", kind, level))
    return Preview(snapshot.revision, source, target, selected, first, snapshot.blind, relative, tuple(values))


def _identifier(word):
    if not re.fullmatch(r"[1-9][0-9]{0,4}", word) or int(word) > 65535:
        raise ValueError("Numéro de projecteur de 1 à 65535, sans zéro initial.")
    return int(word)


def _attributes(words):
    names = []
    for item in " ".join(words).split("+"):
        word = item.strip()
        if len(word) >= 2 and word[0] == word[-1] == '"':
            word = word[1:-1]
        if word == "DIMMER":
            word = "DIM"
        if word not in _ALL or word in names:
            raise ValueError("Attribut inconnu ou répété. Exemple : If Attribute PAN + TILT.")
        names.append(word)
    return frozenset(names)


def valid_query(query):
    if not isinstance(query, str) or len(query) > 64:
        return False
    parts = query.split(" ")
    if len(parts) not in (4, 5) or parts[0] != "ATVIEW":
        return False
    try:
        _number(parts[1], 1, 2**64-1)
        _number(parts[2], 0, 2**64-1)
        for name in parts[3:]:
            _identifier(name)
    except ValueError:
        return False
    return True


def command(text):
    """None laisse le geste aux traducteurs habituels. Aucun texte libre n'est transmis."""
    words = text.upper().split()
    if words[:1] == ["MENU"] and words[1:2] in (['"ATOVERLAY"'], ["ATOVERLAY"]):
        if len(words) == 2 and text.isascii() and len(text) <= 4096 and not re.search(r"[\r\n]", text):
            return 0, 0, None
        raise ValueError('Utiliser Menu "AtOverlay" sans autre option.')
    if not words or (words[0] not in ("A", "AT", "F", "FI", "FIXTURE", "GROUP", "G")
                     and not words[0][:1].isdigit()):
        return None
    at = next((i for i, w in enumerate(words) if w in ("A", "AT")), -1)
    if at < 0 or at + 1 == len(words):
        return None
    fixture = ("FIXTURE", "FI", "F")
    kind = words[at + 1]
    if kind not in (*fixture, "FILTER", "CUE", "SEQUENCE", "GROUP"):
        return None
    if len(text) > 4096 or not re.fullmatch(r'[A-Za-z0-9"+ \t]+', text):
        raise ValueError("Une seule expression At est admise, sans option ni séparateur.")
    if kind == "FILTER" and not at:
        if len(words) == 2:
            return 0, 0, None
        if words[2] == "ATTRIBUTE":
            return 0, 0, _attributes(words[3:])
        raise ValueError("Utiliser At Filter ou At Filter Attribute R + G + B.")
    if kind not in fixture:
        raise ValueError("Seul un projecteur peut être source de ce transfert At.")
    target = 0
    if at:
        if at == 2 and words[0] in fixture:
            target = _identifier(words[1])
        elif at == 1 and words[0].isdigit():
            target = _identifier(words[0])
        else:
            raise ValueError("Pour plusieurs cibles, sélectionne-les puis saisis At Fixture suivi du numéro source.")
    if at + 2 == len(words):
        raise ValueError("Indique le numéro du projecteur source après At Fixture.")
    source = _identifier(words[at + 2])
    tail = words[at + 3:]
    if not tail:
        return source, target, None
    if tail[:2] != ["IF", "ATTRIBUTE"]:
        raise ValueError("Une seule source. Seul le complément If Attribute PAN + TILT est admis.")
    return source, target, _attributes(tail[2:])


class AtFilter:
    def __init__(self, v):
        self.v = v
        self.armed = None
        self._clear()

    def _clear(self):
        self.pending = self.preview = self.anchor = None
        self.source = self.error = ""
        self.target = 0
        self.mask, self.active_only = self.armed or (_ALL, False)
        self.cursor = None
        self.replace = self.stale = False

    def cancel(self):
        self._clear()
        if self.v.modal == "filter":
            self.v.modal = None
            self.v.request()

    def reset(self):
        self.armed = None
        self.cancel()

    def _scope(self):
        v = self.v
        if v.live and v.active and v.process is v.desk.proc and v.process is not None:
            data = v.data
            return v.process, (v.context(), v.relative), data.revision, data.blind, data.selected, data.first
        return None

    def open(self, source=0, target=0, mask=None):
        v = self.v
        if v.modal:
            return False
        self._clear()
        self.anchor = self._scope()
        if self.anchor is None:
            v.reject("Attendre une lecture du pupitre avant d’ouvrir At Filter.")
            return False
        self.target = target
        if mask is not None:
            self.mask &= mask
        v.modal = "filter"
        v.canvas.focus_set()
        if source:
            self.source = str(source)
            self.replace = True
            self._read()
        v.request()
        return True

    def execute(self, text):
        try:
            parsed = command(text)
        except ValueError as exc:
            self.v.reject(str(exc))
            return True
        if parsed is None:
            return False
        if self.open(*parsed):
            self.v.entry.delete(0, "end")
            self.v.history.append(text)
            self.v.pos = len(self.v.history)
        return True

    def _valid(self):
        if self.v.modal != "filter" or self.stale or self.anchor is None:
            return False
        if self._scope() != self.anchor:
            self.stale = True
            self._fail("Cible ou liaison modifiée. Ferme et rouvre le filtre.")
            return False
        return True

    def _fail(self, message):
        self.pending = self.preview = None
        self.error = message
        self.v.request()

    def _read(self):
        if not self._valid() or self.pending:
            return
        try:
            source = _identifier(self.source)
        except ValueError as exc:
            self._fail(str(exc))
            return
        data = self.v.data
        if self.v.relative:
            self._fail("Passe en absolu pour copier les valeurs du programmeur.")
            return
        if not self.target and not data.selected:
            self._fail("Sélection vide. Prépare le filtre puis sélectionne les destinations.")
            return
        self.preview = None
        self.error = ""
        tag = next(_TAGS)
        query = f"ATVIEW {tag} {data.revision} {source}" + (f" {self.target}" if self.target else "")
        self.pending = time.monotonic(), tag, source
        if not self.v.desk.poll_display(query):
            self._fail("Lecture indisponible. Relance l’aperçu.")
        self.v.request()

    def tick(self, now):
        if self.v.modal != "filter":
            if self.anchor is not None:
                self._clear()
        elif self._valid() and self.pending and not 0 <= now - self.pending[0] < _TIMEOUT:
            self._fail("Le moteur ne répond pas. Relance l’aperçu.")

    def receive(self, line):
        if not line.startswith(("OK ATVIEW ", "ERR ATVIEW ")):
            return False
        if not self.pending or not self._valid():
            return True
        sent, tag, source = self.pending
        if line.split(" ", 3)[2:3] != [f"#{tag}"]:
            return True
        self.pending = None
        self.v.focused = None
        if not 0 <= time.monotonic() - sent < _TIMEOUT or self.source != str(source):
            self._fail("Aperçu expiré. Relance la lecture.")
        elif line.startswith("ERR "):
            self._fail(line.partition(f"#{tag} ")[2][:180] or "Aperçu refusé.")
        else:
            try:
                self.preview = parse(line, tag, self.v.data, source, self.target)
            except ValueError:
                self._fail("Relevé de la source refusé. Relance l’aperçu.")
            self.v.request()
        return True

    def _apply(self):
        if not self._valid():
            return
        if not self.preview or self.source != str(self.preview.source) or self.target != self.preview.target:
            self._fail("Relis la source avant de transférer ses valeurs.")
            return
        try:
            batch = self.preview.batch(self.mask, self.active_only)
        except ValueError as exc:
            self.error = str(exc)
            return
        self.reset()
        self.v.send(batch)

    def action(self, key):
        if not key or not key.startswith("filter:"):
            return False
        self.v.focused = None
        task = key[7:]
        if task == "close":
            self.cancel()
        elif self._valid():
            self.error = ""
            if task == "read":
                self._read()
            elif task == "apply":
                self._apply()
            elif task == "prepare":
                self.armed = (self.mask, self.active_only) if self.mask != _ALL or self.active_only else None
                self.cancel()
                self.v.desk.note("Filtre prêt pour le prochain At Fixture." if self.armed else "Filtre At réinitialisé.")
            elif task in _SETS:
                group = frozenset(_SETS[task])
                self.mask = self.mask - group if group <= self.mask else self.mask | group
            elif task in ("all", "none", "invert"):
                self.mask = {"all": _ALL, "none": frozenset(), "invert": _ALL - self.mask}[task]
            elif task == "active":
                self.active_only = not self.active_only
            elif task == "common":
                if self.preview:
                    self.mask &= frozenset(v.name for v in self.preview.values if not v.problem
                                           and (not self.active_only or v.active))
                else:
                    self.error = "Lis d’abord la source."
            elif task in ("erase", "back", "source") or re.fullmatch("[0-9]", task):
                self.pending = self.preview = None
                if task in ("erase", "source"):
                    self.source = ""
                elif task == "back":
                    self.source = self.source[:-1]
                else:
                    value = ("" if self.replace else self.source) + task
                    self.source = value[:6]
                    try:
                        _identifier(value)
                    except ValueError as exc:
                        self.error = str(exc)
                self.replace = False
            self.v.request()
        return True

    def key(self, event):
        if self.v.modal != "filter":
            return None
        name = event.keysym
        if name.startswith("KP_"):
            name = name[3:]
        if name in ("Left", "Right", "Up", "Down", "Tab", "ISO_Left_Tab"):
            row, col = self.cursor or (0, 0)
            if self.cursor:
                if name in ("Up", "Down"):
                    row = (row + (1 if name == "Down" else -1)) % len(_GRID)
                else:
                    reverse = name in ("ISO_Left_Tab", "Left") or (name == "Tab" and event.state & 1)
                    col += -1 if reverse else 1
                    if col < 0:
                        row = (row - 1) % len(_GRID)
                        col = len(_GRID[row]) - 1
                    if col >= len(_GRID[row]):
                        row, col = (row + 1) % len(_GRID), 0
            self.cursor = row, min(col, len(_GRID[row]) - 1)
            self.v.request()
        elif name == "space" and self.cursor:
            row, col = self.cursor
            self.action("filter:" + _GRID[row][col])
        elif name in ("Return", "Enter"):
            self.action("filter:apply" if event.state & 4 else "filter:read")
        else:
            hot = {"Escape": "close", "BackSpace": "back", "Delete": "erase",
                   "t": "all", "n": "none", "i": "invert", "a": "active", "c": "common", "p": "prepare"}
            task = name if re.fullmatch("[0-9]", name) else hot.get(name)
            if task:
                self.action("filter:" + task)
        return "break"

    def draw(self, p, box):
        x, y, r, b = box
        s = p.scale
        p.region("blank", box)
        p.box(x, y, r, b, BLACK)
        if r - x < 730 * s or b - y < 418 * s:
            p.button((x+4, y+4, r-4, b-4), "filter:close", "Agrandir la vue   ·   Fermer At Filter", fg=YELLOW)
            return
        x, r, y, b = x + 4*s, r - 4*s, y + 4*s, b - 4*s
        head = y + 36*s
        foot = b - 47*s
        side = r - min((r-x)*.24, 250*s)
        p.box(x, y, r, head, "#9999a4")
        p.icon("filter", x+19*s, (y+head)/2, 22*s, BLACK)
        p.txt(x+38*s, (y+head)/2, "At Filter", BLACK, 18, "w", True)
        p.txt(x+138*s, (y+head)/2, "Programmeur   /   Absolu", BLACK, 14, "w", width=(r-x)*.28)
        blind, selected, first = self.anchor[3:]
        if self.target:
            selected, first = 1, self.target
        target = ("Fixture " + str(first) if selected == 1 else f"{selected} projecteurs · 1er {first}"
                  if selected else "Sélection vide")
        p.txt(side-10*s, (y+head)/2, "Cible   →   " + target, BLACK, 15, "e", True, width=(r-x)*.29)
        p.box(side, y, r-44*s, head, DARK)
        p.txt((side+r-44*s)/2, (y+head)/2, "AVEUGLE" if blind else "DIRECT",
              ORANGE if blind else GREEN, 14, bold=True)
        p.button((r-44*s, y, r, head), "filter:close", "×", size=22, tip="Fermer sans transférer   ·   Échap")

        controls = head + 42*s
        keys = (("all", "Tout", self.mask == _ALL, "Activer tous les attributs   ·   T"),
                ("none", "Aucun", not self.mask, "Désactiver tous les attributs   ·   N"),
                ("invert", "Inverser", False, "Inverser les attributs   ·   I"),
                ("active", "Actifs seuls", self.active_only, "Exclure les valeurs désactivées   ·   A"),
                ("common", "Compatibles", False, "Garder les niveaux fixes compatibles déjà cochés   ·   C"))
        stride = (side-x-4*s)/len(keys)
        for i, (name, label, on, tip) in enumerate(keys):
            p.button((x+i*stride, head+2*s, x+(i+1)*stride, controls-2*s), "filter:"+name, label,
                     active=on, edge=YELLOW if on else "", size=14, tip=tip)
        values = {v.name: v for v in self.preview.values} if self.preview else {}
        wanted = [v for v in values.values() if v.name in self.mask and (v.active or not self.active_only)]
        issues = [v for v in wanted if v.problem]
        ready = bool(wanted and not issues and not self.stale)
        self._table(p, (x, controls, side-5*s, foot-3*s), values)
        self._keypad(p, (side, head+2*s, r, foot-3*s), wanted, issues)

        p.box(x, foot, r, b, DARK)
        if self.error:
            text, color = self.error, RED
        elif issues:
            text, color = issues[0].problem + "   ·   Retire l’attribut ou choisis Compatibles.", RED
        elif self.pending:
            text, color = "Lecture du programmeur…", CYAN
        elif ready:
            text = (f"Copie fixe   ·   {len(wanted)} attribut{'s' if len(wanted) > 1 else ''}"
                    f"   ·   {selected} cible{'s' if selected > 1 else ''}   ·   Une annulation")
            color = GREEN
        elif self.preview:
            text, color = "Aucun absolu à copier. Vérifie le filtre et le programmeur.", ORANGE
        elif not selected:
            text, color = "Prépare ton filtre, sélectionne les cibles puis saisis At Fixture 1.", SOFT
        else:
            text, color = "Saisis la source puis lis ses valeurs. Flèches et espace pour filtrer.", SOFT
        width = min((r-x)*.21, 195*s)
        p.txt(x+10*s, (foot+b)/2, text, color, 14, "w", width=r-x-2*width-22*s)
        p.button((r-2*width, foot+2*s, r-width, b-2*s), "filter:prepare", "Préparer   ·   P",
                 tip="Garder ce masque pour le prochain At Fixture, sans copier")
        p.button((r-width, foot+2*s, r, b-2*s), "filter:apply" if ready else "blank",
                 "Appliquer   ·   Ctrl ↵", fg=YELLOW if ready else DIM, bg=SELECT if ready else KEY,
                 edge=YELLOW if ready else "", bold=True, tip="Remplacer les absolus retenus, y compris les liens ou effets existants   ·   Ctrl + Entrée")

    def _table(self, p, box, values):
        x, y, r, b = box
        s = p.scale
        top = y+25*s
        col = min((r-x)*.15, 128*s)
        stride = (r-x-2*col)/8
        row = (b-top)/len(_GRID)
        p.box(x, y, r, b, EMPTY)
        for i, text in enumerate(("Groupes", "Fonctions", f"Attributs    ·    {len(self.mask)} / {len(_ALL)}")):
            left, right = x+i*col, x+(i+1)*col if i < 2 else r
            p.box(left+1, y, right-1, top-1, BAR)
            p.txt(left+8*s, (y+top)/2, text, WHITE, 13, "w", True, right-left-10*s)
        focus = _GRID[self.cursor[0]][self.cursor[1]] if self.cursor else ""
        for i, line in enumerate(_GRID):
            yy = top+i*row
            p.line(x, yy+row, r, yy+row, color=KEY)
            for j, key in enumerate(line):
                if j == 0 and i and key == _GRID[i-1][0]:
                    continue
                xl = x+j*col if j < 2 else x+2*col+(j-2)*stride
                xr = xl+(col if j < 2 else stride)
                bottom = yy+row*(sum(k[0] == key for k in _GRID) if j == 0 else 1)
                group = _SETS[key]
                n = sum(a in self.mask for a in group)
                on = n == len(group)
                current = values.get(key)
                weak = self.preview and j >= 2 and (not current or not current.active and self.active_only)
                problem = current and current.problem and on and not weak
                fg = RED if problem else DIM if weak else YELLOW if on else WHITE if n else SOFT
                bg = "#46252c" if problem else DARK if weak else BAR if n else KEY
                p.bevel(xl+1, yy+1, xr-1, bottom-1, bg, 2*s, WHITE if key == focus else "")
                if n:
                    p.box(xl+3*s, yy+2*s, xl+3*s+(xr-xl-6*s)*n/len(group), yy+4*s,
                          RED if problem else YELLOW)
                label = _SHORT.get(key, key)
                tip = key
                show = current and row >= max(23, 28*s)
                if current:
                    code = str(current.level) if current.level is not None else current.kind
                    tip = current.problem or f"{key}  {code}"
                    if current.kind.startswith("P") and current.level is not None:
                        tip += f"   ·   {current.kind} copié sans lien"
                        code = "P·" + code
                    if not current.active:
                        tip += "   ·   Valeur désactivée"
                        code = "(" + code + ")"
                    if show:
                        p.txt((xl+xr)/2, yy+row*.74, code, fg if problem else SOFT, 12,
                              width=xr-xl-5*s, mono=True)
                p.txt((xl+xr)/2, yy+row*.34 if show else (yy+bottom)/2+s, label, fg,
                      13 if j >= 2 else 14, bold=j == 0, width=xr-xl-5*s)
                p.region("filter:"+key, (xl, yy, xr, bottom), tip)

    def _keypad(self, p, box, wanted, issues):
        x, y, r, b = box
        s = p.scale
        h = b-y
        p.box(x, y, r, b, KEY)
        field, action, stats = y+h*.15, y+h*.62, y+h*.74
        p.box(x+1, y+1, r-1, field-1, EMPTY, LINE)
        p.txt(x+9*s, (y+field)/2, "Source", SOFT, 14, "w", width=(r-x)*.42)
        p.txt(r-10*s, (y+field)/2, self.source or "FID", YELLOW if self.source else DIM,
              22, "e", True, (r-x)*.53, True)
        p.region("filter:source", (x, y, r, field), "Effacer le numéro source")
        stride, step = (r-x)/3, (action-field)/4
        for i, symbol in enumerate(("7", "8", "9", "4", "5", "6", "1", "2", "3", "erase", "0", "back")):
            xx, yy = x+(i%3)*stride, field+(i//3)*step
            p.button((xx, yy, xx+stride, yy+step), "filter:"+symbol, {"erase":"C", "back":"⌫"}.get(symbol, symbol),
                     fg=WHITE if symbol.isdigit() else ORANGE, bg=BAR if symbol.isdigit() else DARK, size=17)
        p.button((x, action, r, stats), "filter:read", "Aperçu   ·   Entrée", fg=CYAN, bg=DARK, bold=True)
        if self.preview:
            presets = sum(v.kind.startswith("P") and v.level is not None for v in wanted)
            relative = self.preview.relative
            info = ((f"{len(wanted)} / {len(self.preview.values)} absolus", RED if issues else WHITE),
                    (f"{presets} preset{'s' if presets > 1 else ''} sans lien", SOFT),
                    (f"{relative} relatif{'s' if relative > 1 else ''} exclu{'s' if relative > 1 else ''}",
                     ORANGE if relative else SOFT))
        else:
            info = (("Valeurs absolues", WHITE), ("Presets sans lien", SOFT), ("Relatifs exclus", SOFT))
        for i, (text, ink) in enumerate(info):
            p.txt((x+r)/2, stats+(b-stats)*(i+.5)/3, text, ink, 13, bold=not i, width=r-x-8*s)
