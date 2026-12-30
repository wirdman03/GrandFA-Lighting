"""Local declarative action templates. No interpreter, discovery or execution hooks."""
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import re
import stat

MAX_BYTES = 4096
MAX_ACTIONS = 64
MAX_DOCUMENT = 32768
MAX_PARAMETERS = 16
MAX_CHOICES = 32
FORMAT = "lanterne.actions"
# Kept in sync with src/actions.rs by tests/actions_ui.py. The engine checks
# the verbs again and is the authority on their argument grammar.
ALLOWED = frozenset("""
SELECT SET ADJUST RESET CLEAR GROUP GRID DISTRIBUTE STOREGROUP USE PRESET PATTERN
SPEED CYCLE PHASER STORE BLOCK UPDATE ONLY TIME UNTIME PARTTIME PARTSET PARTDROP
LABEL COPYCUE MOVECUE UNASSIGN ROW UNROW FOLLOW CUE_TIME TRACKING RECIPE COOK
FADER MODE SOFT PLAYGROUP PLAYMASTER PRIORITY MASTER EXEMPT INHIBIT CALIBRATE
CURVE HOME CELL ASSIGN LINK UNLINK
""".split())
SELECTION = frozenset("SELECT GROUP GRID DISTRIBUTE".split())
PROGRAMMER = frozenset("SET ADJUST RESET CLEAR USE PHASER CYCLE".split())
OUTPUT = frozenset("""
FADER MODE SOFT PLAYGROUP PLAYMASTER PRIORITY MASTER EXEMPT INHIBIT CALIBRATE CURVE HOME
CELL PRESET PATTERN SPEED
""".split())
_IDENT = re.compile(r"[A-Z][A-Z_0-9]{0,23}")
_WORD = re.compile(r"[A-Z0-9_.,:=+-]+")
_INTEGER = re.compile(r"-?(?:0|[1-9][0-9]{0,9})")


def scope(verb):
    if verb not in ALLOWED:
        raise ValueError("Action non autorisée.")
    if verb in SELECTION:
        return "Sélection"
    if verb in PROGRAMMER:
        return "Programmeur"
    if verb in OUTPUT:
        return "Réglage global"
    if verb in ("LINK", "UNLINK"):
        return "Lien vidéo"
    return "Spectacle"


def _label(value, field):
    if (type(value) is not str or not value or value != value.strip()
            or len(value) > 64 or not value.isprintable()):
        raise ValueError(f"{field} attendu sur 1 à 64 caractères imprimables, sans marge.")
    return value


def integer(value):
    if type(value) is str and _INTEGER.fullmatch(value):
        value = int(value)
    if type(value) is not int or not -(2**31) <= value < 2**31:
        raise ValueError("Entier signé sur 32 bits attendu.")
    return value


@dataclass(frozen=True)
class Parameter:
    ident: str
    label: str
    kind: str
    default: int | str
    minimum: int | None = None
    maximum: int | None = None
    choices: tuple[str, ...] = ()

    def __post_init__(self):
        if type(self.ident) is not str or not _IDENT.fullmatch(self.ident):
            raise ValueError("Identifiant de 1 à 24 lettres majuscules, chiffres ou _, commençant par une lettre.")
        _label(self.label, "Libellé")
        if self.kind == "integer":
            if (self.choices != () or any(type(x) is not int for x in
                    (self.minimum, self.maximum, self.default))
                    or integer(self.minimum) > integer(self.maximum)):
                raise ValueError("Vérifier les bornes entières du paramètre.")
        elif self.kind == "choice":
            if (self.minimum is not None or self.maximum is not None
                    or type(self.choices) is not tuple or not 1 <= len(self.choices) <= MAX_CHOICES
                    or any(type(v) is not str or len(v) > 64 or not _WORD.fullmatch(v)
                           for v in self.choices) or len(set(self.choices)) != len(self.choices)):
                raise ValueError("Choisir de 1 à 32 valeurs unitaires distinctes, en majuscules.")
        else:
            raise ValueError("Type de paramètre inconnu.")
        self.value(self.default)

    def value(self, raw):
        if self.kind == "integer":
            try:
                n = integer(raw)
                if self.minimum <= n <= self.maximum:
                    return n
            except ValueError:
                pass
            raise ValueError(f"{self.label} doit être compris entre {self.minimum} et {self.maximum}.")
        if type(raw) is not str or raw not in self.choices:
            raise ValueError(f"Choix interdit pour {self.label}.")
        return raw

    @property
    def bounds(self):
        if self.kind == "integer":
            return f"{self.minimum} à {self.maximum}"
        return " · ".join(self.choices)

    def fields(self):
        obj = dict(id=self.ident, label=self.label, kind=self.kind, default=self.default)
        if self.kind == "integer":
            obj.update(min=self.minimum, max=self.maximum)
        else:
            obj.update(choices=list(self.choices))
        return obj


def _tokens(actions, params):
    if type(actions) is not tuple or not 1 <= len(actions) <= MAX_ACTIONS:
        raise ValueError("Indiquer de 1 à 64 actions.")
    used = set()
    length = 3 * (len(actions) - 1)
    for n, row in enumerate(actions, 1):
        if type(row) is not tuple or not row or any(type(v) is not str for v in row):
            raise ValueError(f"Action {n} vide ou mal formée.")
        if row[0] not in ALLOWED:
            raise ValueError(f"Action {n} interdite. Choisir un verbe d’édition autorisé.")
        length += len(row) - 1
        for word in row:
            if word.startswith("$"):
                key = word[1:]
                if key not in params:
                    raise ValueError(f"Action {n} avec un paramètre absent ou mal formé.")
                used.add(key)
                p = params[key]
                length += (max(map(len, p.choices)) if p.kind == "choice"
                           else max(len(str(p.minimum)), len(str(p.maximum))))
            elif not _WORD.fullmatch(word):
                raise ValueError(f"Action {n} avec un mot invalide ou un paramètre incomplet.")
            else:
                length += len(word)
        if length > MAX_BYTES:
            raise ValueError("Les commandes résolues pourraient dépasser 4 096 octets.")
    if params.keys() != used:
        missing = "$" + min(params.keys() - used)
        raise ValueError(f"Insérer le paramètre {missing} ou le retirer.")


@dataclass(frozen=True)
class Extension:
    name: str
    parameters: tuple[Parameter, ...]
    actions: tuple[tuple[str, ...], ...]

    def __post_init__(self):
        _label(self.name, "Nom du modèle")
        if (type(self.parameters) is not tuple or len(self.parameters) > MAX_PARAMETERS
                or any(type(p) is not Parameter for p in self.parameters)):
            raise ValueError("Un modèle accepte 16 paramètres au maximum.")
        params = {p.ident: p for p in self.parameters}
        if len(params) != len(self.parameters):
            raise ValueError("Identifiant de paramètre répété.")
        _tokens(self.actions, params)

    def resolve(self, values=None):
        if values is None:
            values = {p.ident: p.default for p in self.parameters}
        if type(values) is not dict or values.keys() != {p.ident for p in self.parameters}:
            raise ValueError("Le jeu de paramètres est incomplet ou inattendu.")
        resolved = {"$" + p.ident: str(p.value(values[p.ident])) for p in self.parameters}
        rows = tuple(tuple(resolved.get(word, word) for word in row) for row in self.actions)
        # Validate the result as a flat literal sequence. No second expansion.
        _tokens(rows, {})
        return tuple(" ".join(row) for row in rows)

    def with_defaults(self, values):
        self.resolve(values)
        return replace(self, parameters=tuple(replace(p, default=p.value(values[p.ident]))
                                              for p in self.parameters))

    @property
    def source(self):
        return "\n".join(" ".join(row) for row in self.actions)


def from_text(name, text, parameters=()):
    """A line or a semicolon separates manually edited actions."""
    if (type(text) is not str or len(text) > MAX_DOCUMENT or not text.isascii()
            or any(not c.isprintable() and c not in "\n\t" for c in text)):
        raise ValueError("Brouillon ASCII limité à 32 768 caractères. Une action par ligne.")
    rows = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        for part in line.split(";"):
            rows.append(tuple(part.upper().split()))
            if len(rows) > MAX_ACTIONS:
                raise ValueError("Maximum de 64 actions.")
    return Extension(name, tuple(parameters), tuple(rows))


def _fields(data, expected):
    if type(data) is not dict or data.keys() != expected:
        raise ValueError("Champs manquants ou inconnus dans le modèle JSON.")


def _parameter(data):
    common = {"id", "label", "kind", "default"}
    if type(data) is dict and data.get("kind") == "choice":
        _fields(data, common | {"choices"})
        if type(data["choices"]) is not list:
            raise ValueError("Liste de choix attendue.")
        return Parameter(data["id"], data["label"], "choice", data["default"],
                         choices=tuple(data["choices"]))
    _fields(data, common | {"min", "max"})
    return Parameter(data["id"], data["label"], data["kind"], data["default"],
                     data["min"], data["max"])


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Champ JSON répété.")
        result[key] = value
    return result


def _reject_number(_):
    raise ValueError("Seuls les nombres entiers sont admis.")


def _check_depth(text):
    depth = 0
    quoted = escaped = False
    for char in text:
        if escaped:
            escaped = False
        elif quoted and char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif not quoted and char in "[{":
            depth += 1
            if depth > 4:
                raise ValueError("Structure JSON trop profonde.")
        elif not quoted and char in "]}":
            depth -= 1
            if depth < 0:
                raise ValueError("Structure JSON invalide.")


def loads(data):
    if type(data) is not bytes or not 0 < len(data) <= MAX_DOCUMENT:
        raise ValueError("Fichier JSON UTF-8 attendu, de 1 à 32 768 octets.")
    try:
        text = data.decode("utf-8-sig")
        _check_depth(text)
        doc = json.loads(text, object_pairs_hook=_unique, parse_int=integer,
                         parse_float=_reject_number, parse_constant=_reject_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("JSON ou encodage UTF-8 incorrect.") from exc
    _fields(doc, {"format", "version", "name", "parameters", "actions"})
    if doc["format"] != FORMAT or type(doc["version"]) is not int or doc["version"] != 1:
        raise ValueError("Modèle lanterne.actions version 1 attendu.")
    actions, parameters = doc["actions"], doc["parameters"]
    if (type(actions) is not list or len(actions) > MAX_ACTIONS
            or any(type(row) is not list for row in actions)
            or type(parameters) is not list or len(parameters) > MAX_PARAMETERS):
        raise ValueError("Liste de paramètres ou d’actions absente ou trop grande.")
    return Extension(doc["name"], tuple(map(_parameter, parameters)), tuple(map(tuple, actions)))


def dumps(model):
    if type(model) is not Extension:
        raise ValueError("Modèle d’actions attendu.")
    doc = dict(format=FORMAT, version=1, name=model.name, parameters=[p.fields() for p in model.parameters],
               actions=model.actions)
    data = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode()
    if len(data) > MAX_DOCUMENT:
        data = (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    if len(data) > MAX_DOCUMENT:
        raise ValueError("Le modèle dépasse 32 768 octets.")
    return data


def _path(path):
    p = Path(path)
    if (p.suffix.lower() != ".json" or str(p).startswith(("\\\\", "//"))
            or any(":" in part for part in p.parts if part != p.anchor)):
        raise ValueError("Choisir un fichier JSON local.")
    return p


def _ordinary(info, limit):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not 0 < info.st_size <= limit):
        raise ValueError(f"Choisir un fichier ordinaire sans lien de 1 à {limit} octets.")


def read_document(path, limit):
    """Read one model or set of variants, checking both handles and names."""
    path = _path(path)
    before = path.lstat()
    _ordinary(before, limit)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb") as stream:
        opened = os.fstat(stream.fileno())
        _ordinary(opened, limit)
        if not os.path.samestat(before, opened):
            raise ValueError("Fichier JSON remplacé pendant son ouverture.")
        raw = stream.read(limit + 1)
        end = os.fstat(stream.fileno())
        current = path.lstat()
        _ordinary(end, limit)
        _ordinary(current, limit)
        if any(not os.path.samestat(opened, info) or info.st_size != len(raw)
               or info.st_mtime_ns != opened.st_mtime_ns for info in (before, opened, end, current)):
            raise ValueError("Le fichier JSON a changé pendant la lecture.")
    return raw


def write_new(path, data):
    """Création exclusive. Seul le fichier créé ici peut être retiré sur erreur."""
    path = _path(path)
    with path.open("x+b", buffering=0) as stream:
        try:
            if stream.write(data) != len(data):
                raise OSError("Écriture JSON incomplète.")
            os.fsync(stream.fileno())
            stream.seek(0)
            if stream.read(len(data) + 1) != data:
                raise OSError("Impossible de vérifier le fichier JSON.")
            created = os.fstat(stream.fileno())
            current = path.lstat()
            if (not os.path.samestat(created, current) or created.st_nlink != 1
                    or current.st_nlink != 1 or not stat.S_ISREG(current.st_mode)
                    or getattr(current, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise OSError("Fichier substitué pendant l’export.")
        except OSError:
            try:
                # Sous exFAT l’identité peut changer à la synchronisation.
                # Garder le fichier ouvert pour comparer lorsque c’est possible.
                created = os.fstat(stream.fileno())
                if os.name == "nt":
                    stream.close()
                if os.path.samestat(created, path.lstat()):
                    path.unlink()
            except OSError:
                pass
            raise


def read(path):
    return loads(read_document(path, MAX_DOCUMENT))


def save_new(path, model):
    data = dumps(model)
    if loads(data) != model:
        raise ValueError("Le modèle exporté diffère du brouillon.")
    write_new(path, data)
