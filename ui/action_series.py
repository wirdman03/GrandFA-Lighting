"""Assembler hors ligne des valeurs de programmeur à partir de variantes nommées."""
from dataclasses import dataclass
import re

if __package__:
    from . import extensions as ext
    from .profiles import ATTRIBUTES
else:
    import extensions as ext
    from profiles import ATTRIBUTES


@dataclass(frozen=True)
class Series:
    flat: ext.Extension
    ids: tuple[int, ...]
    lines: tuple[str, ...]
    size: int
    order: str
    steps: str


def _order(text, length):
    if type(text) is not str or len(text) > 128 or not re.fullmatch(r"[ 0-9]*", text):
        raise ValueError("Indiquer les numéros de variantes séparés par des espaces.")
    words = text.split()
    if not words:
        return tuple(range(length))
    if len(words) > 32 or any(len(s) > 2 or s.startswith("0") or int(s) > length for s in words):
        raise ValueError(f"Indiquer de 1 à 32 numéros de variantes entre 1 et {length}.")
    return tuple(int(s)-1 for s in words)


def _shape(actions):
    first, *rest = actions
    if len(first) != 2 or first[0] != "SELECT" or not rest:
        raise ValueError("Commencer par SELECT et un ID, puis saisir des lignes SET ou ADJUST.")
    keys = set()
    for row in rest:
        if len(row) != 3 or row[0] not in ("SET", "ADJUST") or row[1] not in ATTRIBUTES:
            raise ValueError("Après SELECT, utiliser SET ou ADJUST avec attribut fixe et niveau entier.")
        if row[:2] in keys:
            raise ValueError(f"Couche répétée dans le modèle pour {row[1]}.")
        keys.add(row[:2])
    return tuple(row[:2] for row in rest)


def _value(word, low, field):
    if (not re.fullmatch(r"0|-?[1-9][0-9]{0,4}", word) or not low <= int(word) <= 65535):
        raise ValueError(f"{field} attendu entre {low} et 65 535, en chiffres sans zéro de tête.")
    return int(word)


def _mix(a, b, rank, last):
    # Round the signed value itself. Reversing both endpoints must reverse
    # exactly the same rows, including halfway samples on either side of zero.
    raw = (last-rank)*a + rank*b
    value = (abs(raw)*2 + last) // (2*last)
    return -value if raw < 0 else value


def _ramp(a, b, count):
    if any(a[key] != b[key] and type(a[key]) is str for key in a):
        raise ValueError("Les paramètres de liste doivent être identiques aux deux extrémités.")
    for rank in range(count):
        yield {k: _mix(v, b[k], rank, count-1) if type(v) is int else v for k, v in a.items()}


def compose(book, order="", steps=""):
    """Un seul déroulement borné. Pas de lecture du spectacle ou de commande implicite."""
    if __package__:
        from .action_variants import Collection
    else:
        from action_variants import Collection
    if type(book) is not Collection or not book.items:
        raise ValueError("Ajouter au moins une variante au modèle.")
    model = book.model
    _shape(model.actions)
    indices = _order(order, len(book.items))
    if type(steps) is not str or (steps and (not re.fullmatch(r"[1-9][0-9]?", steps)
                                            or not 2 <= int(steps) <= 32)):
        raise ValueError("Laisser le nombre vide ou saisir un effectif de 2 à 32, bornes incluses.")
    if steps and len(indices) != 2:
        raise ValueError("Indiquer deux variantes pour les extrémités du dégradé.")
    count = int(steps) if steps else len(indices)
    if count * len(model.actions) > ext.MAX_ACTIONS:
        raise ValueError("La série dépasserait la limite de 64 actions.")
    values = tuple(book.values(model, i) for i in indices)
    samples = _ramp(*values, count) if steps else values
    ids, lines = [], []
    for sample in samples:
        rows = model.resolve(sample)
        ident = _value(rows[0].split()[1], 1, "ID")
        if ident in ids:
            raise ValueError(f"ID {ident} répété. Choisir des ID distincts ou réduire l’effectif.")
        ids.append(ident)
        for row in rows[1:]:
            verb, attr, word = row.split()
            _value(word, -65535 if verb == "ADJUST" else 0, f"Niveau {attr} de l’ID {ident}")
        lines.extend(rows)
    # Rebuild through the standard validator, including the separators and
    # the wire budget. Nothing in the export can re-evaluate a parameter.
    flat = ext.from_text(("Série · " + model.name)[:64].rstrip(), "\n".join(lines))
    if flat.resolve() != tuple(lines):
        raise ValueError("Résolution différente. Vérifier la série.")
    return Series(flat, tuple(ids), tuple(lines), len(" ; ".join(lines).encode("ascii")), order, steps)


@dataclass(frozen=True)
class Resolved:
    """Le fichier décrit des actions explicites, sans preuve de leur provenance."""
    flat: ext.Extension
    ids: tuple[int, ...]
    keys: tuple[tuple[str, str], ...]
    lines: tuple[str, ...]

    @property
    def size(self):
        return len(" ; ".join(self.lines))


def inspect_series(model):
    """Retrouver et contrôler TOUS les blocs du fichier, sans réinterpolation."""
    if type(model) is not ext.Extension or model.parameters:
        raise ValueError("Choisir une série résolue sans paramètre.")
    blocks = []
    for i, action in enumerate(model.actions, 1):
        if action[0] == "SELECT":
            blocks.append([])
        if not blocks:
            raise ValueError(f"Ligne {i} · chaque série commence par SELECT et un seul ID.")
        blocks[-1].append(action)
    if not 1 <= len(blocks) <= 32:
        raise ValueError("Une série attend de 1 à 32 appareils distincts.")
    ids, keys = [], None
    for block in blocks:
        shape = _shape(block)
        ident = _value(block[0][1], 1, "ID")
        if ident in ids:
            raise ValueError(f"ID {ident} répété dans la série.")
        if keys is not None and shape != keys:
            raise ValueError(f"ID {ident} · reprendre les mêmes couches et attributs dans le même ordre.")
        ids.append(ident)
        keys = shape
        for verb, attr, word in block[1:]:
            _value(word, -65535 if verb == "ADJUST" else 0, f"Niveau {attr} de l’ID {ident}")
    return Resolved(model, tuple(ids), keys, model.resolve())
