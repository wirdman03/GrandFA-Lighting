"""Translate a bounded lighting expression to one native command. No I/O."""

import re

if __package__:
    from .surface_cue_number import WIRE_FRACTION, parse_input
else:
    from surface_cue_number import WIRE_FRACTION, parse_input

_HEADS = {"FIXTURE", "GROUP", "AT", "FULL", "CLEARALL", "STORE",
          "GO+", "GO-", "GOTO", "OFF", "PAUSE"}
_LIMIT = 4096


def _id(value, label):
    if type(value) is int and 1 <= value <= 65535:
        return str(value)
    if isinstance(value, str) and re.fullmatch("[1-9][0-9]{0,4}", value) and int(value) <= 65535:
        return value
    raise ValueError(f"{label} attend un entier de 1 à 65535, sans signe ni zéro initial.")


def _fixture(word):
    if "." not in word:
        return _id(word, "Fixture")
    anchor, rank = word.split(".", 1)
    return _id(anchor, "Fixture") + "." + _id(rank, "Le rang de cellule")


def _fixture_count(first, last):
    # The point separates a fixture and a rank. 1.1 and 1.10 are distinct.
    anchor, _, a = first.rpartition(".")
    end, _, b = last.rpartition(".")
    if anchor != end:
        raise ValueError("Thru attend deux projecteurs ou deux cellules d’une même matrice.")
    return abs(int(a) - int(b)) + 1


def _thousandths(token, label):
    match = re.fullmatch(r"([0-9]{1,7})(?:\.([0-9]{1,3}))?", token)
    if not match:
        raise ValueError(f"{label} attend un nombre positif ou nul avec au plus trois décimales après le point.")
    return int(match[1]) * 1000 + int((match[2] or "").ljust(3, "0"))


def _level(token):
    if token == "FULL":
        return 65535
    value = _thousandths(token, "At")
    if value > 100_000:
        raise ValueError("At attend un pourcentage de 0 à 100 ou Full.")
    return (value * 65535 + 50_000) // 100_000


def _dimmer(fields):
    match fields:
        case ["FULL"]:
            return "SET DIM 65535"
        case ["AT", a]:
            return f"SET DIM {_level(a)}"
        case ["AT", a, "THRU", b]:
            return f"SET DIM {_level(a)} THRU {_level(b)}"
        case _:
            raise ValueError("Utiliser At 75, At Full ou At 10 Thru 90.")


def _selection(fields):
    if fields[0] == "GROUP":
        if len(fields) < 2:
            raise ValueError("Indiquer le numéro du groupe.")
        return "GROUP " + _id(fields[1], "Group"), fields[2:]

    # Keep THRU compact, including descending ranges. The engine checks the
    # patch and deduplicates overlapping selections in first occurrence order.
    parts = ["SELECT"]
    i, count = 1, 0
    while True:
        if i == len(fields):
            raise ValueError("Indiquer le numéro du projecteur après Fixture ou +.")
        first = last = _fixture(fields[i])
        parts.append(first)
        i += 1
        if fields[i:i+1] == ["THRU"]:
            if i + 1 == len(fields):
                raise ValueError("Indiquer le dernier projecteur après Thru.")
            last = _fixture(fields[i+1])
            parts.extend(("THRU", last))
            i += 2
        count += _fixture_count(first, last)
        if count > 131070:
            raise ValueError("La sélection dépasse 131070 numéros avant retrait des doublons.")
        if fields[i:i+1] != ["+"]:
            break
        i += 1
    return " ".join(parts), fields[i:]


def _sequence(fields, current):
    if not fields:
        return _id(current, "La séquence sélectionnée")
    if len(fields) == 2 and fields[0] == "SEQUENCE":
        return _id(fields[1], "Sequence")
    raise ValueError("Indiquer une seule séquence avec Sequence suivi de son numéro.")


def _cue(verb, fields, current):
    if "CUE" not in fields:
        raise ValueError(f"{verb} attend Cue suivi du numéro de cue.")
    i = fields.index("CUE")
    seq = _sequence(fields[:i], current)
    rest = fields[i+1:]
    if not rest:
        raise ValueError("Numéro de cue manquant.")
    if verb == "GOTO":
        if len(rest) != 1:
            raise ValueError("Utiliser Goto Cue 3 ou Goto Sequence 2 Cue 3, sans autre option.")
        if rest[0] in ("NEXT", "PREVIOUS"):
            return ("NEXT " if rest[0] == "NEXT" else "BACK ") + seq
        return f"GO {seq}:{parse_input(rest[0])}"
    cue = parse_input(rest[0])
    if len(rest) == 1:
        fade = 0
    elif len(rest) == 3 and rest[1] in ("CUEFADE", "FADE"):
        fade = _thousandths(rest[2], "Le fondu en secondes")
        if fade > 4294967295:
            raise ValueError("Le fondu dépasse 4294967.295 secondes.")
    else:
        raise ValueError("Seul le fondu de cue est accepté après Store Cue, par exemple CueFade 1.5.")
    return f"STORE {seq}:{cue} {fade}"


_FAST = {
    ">>>": "NEXT", ">": "NEXT", "GOFASTFORWARD": "NEXT",
    "<<<": "BACK", "<": "BACK", "GOFASTBACKWARD": "BACK",
}


def _fast(line, sequence):
    fields=line.upper().split()
    if not fields or fields[0] not in _FAST or not re.fullmatch(r"[a-zA-Z0-9.<> \t]+",line):
        raise ValueError("Saisir >>> ou <<<, puis une seule séquence ou cue.")
    op = _FAST[fields[0]]
    args=fields[1:]
    if "CUE" in args:
        cue = _cue("GOTO", args, sequence)
        if not cue.startswith("GO "):
            raise ValueError("Après Cue, donner le numéro de la destination du saut rapide.")
        return "FAST " + cue
    if args[:1]==["PAGE"]:
        raise ValueError("Un saut rapide vise une seule séquence, pas une page entière.")
    return f"FAST {op} {_sequence(args,sequence)}"


def translate(text: str, sequence=1) -> str | None:
    """Return one native line or defer to the controller. Never retry after ValueError."""
    if not isinstance(text, str) or re.search(r"[\x00-\x08\x0a-\x1f\x7f\x85\u2028\u2029]", text):
        raise ValueError("Saisir une seule commande, sans retour à la ligne ni caractère de contrôle.")
    line = text.strip()
    if line.startswith((">", "<")) or line[:8].upper().startswith("GOFAST"):
        if len(text) > _LIMIT or not text.isascii():
            raise ValueError("Une seule commande de saut ASCII de 4096 caractères au maximum.")
        return _fast(line,sequence)
    head = re.match(r"GO[+-]|[A-Z]+", line, re.ASCII | re.IGNORECASE)
    if not head or head[0].upper() not in _HEADS:
        return None
    if len(text) > _LIMIT or not text.isascii():
        raise ValueError("Saisir une seule commande ASCII de 4096 caractères au maximum.")
    # Keep native STORE [sequence:]cue milliseconds [delay] untouched.
    if re.fullmatch(rf"STORE\s+(?:\+?[0-9]+:)?(?:\+?[0-9]+|{WIRE_FRACTION})"
                    r"(?:\s+\+?[0-9]+){1,2}", line, re.IGNORECASE):
        return None
    if not re.fullmatch(r"[A-Za-z0-9.+ \t-]+", line):
        raise ValueError("Sous-commandes, adresses et options externes ne sont pas acceptées.")
    verb = head[0].upper()
    if verb == "FIXTURE":
        line = line.replace("+", " + ")
    fields = line.upper().split()
    if fields[0] != verb:
        raise ValueError(f"Séparer {verb} des arguments par un espace.")
    args = fields[1:]

    if verb == "GROUP" and len(args) == 1 and re.fullmatch(r"\+?[0-9]+", args[0]):
        _id(args[0].lstrip("+").lstrip("0"), "Group")
        return None
    if verb in ("FIXTURE", "GROUP"):
        selection, tail = _selection(fields)
        if not tail:
            return selection
        result = f"BATCH {selection} ; {_dimmer(tail)}"
        if len(result) > _LIMIT:
            raise ValueError("Sélection trop longue pour une seule édition. Réduire la liste de projecteurs.")
        return result
    if verb in ("AT", "FULL"):
        return _dimmer(fields)
    if verb == "CLEARALL":
        if args:
            raise ValueError("ClearAll ne prend aucun argument.")
        return "CLEAR"
    if verb == "STORE" and args[:1] == ["GROUP"]:
        if len(args) != 2:
            raise ValueError("Utiliser Store Group suivi d’un seul numéro.")
        return "STOREGROUP " + _id(args[1], "Group")
    if verb in ("STORE", "GOTO"):
        return _cue(verb, args, sequence)
    if verb in ("GO+", "GO-"):
        return ("NEXT " if verb == "GO+" else "BACK ") + _sequence(args, sequence)
    if verb == "OFF":
        if args[:1] != ["SEQUENCE"]:
            raise ValueError("Indiquer Off Sequence ou Off Sequence suivi du numéro de la piste.")
        return "STOP " + _sequence(args if len(args) > 1 else [], sequence)
    if verb == "PAUSE":
        state = args.pop(0) if args[:1] in (["ON"], ["OFF"]) else "TOGGLE"
        return f"HOLDSEQ {_sequence(args, sequence)} {state}"
    raise ValueError("Commande lumière incomplète.")
