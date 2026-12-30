"""Commands and direct reads for the Phase layer of Phaser Overall."""

import re


COLOR = "#bca0ff"
BANKS = ("ABS", "REL")
KEYS = (
    ("0", "0°"),
    ("90", "90°"),
    ("180", "180°"),
    ("270", "270°"),
    ("forward", "0→360"),
    ("reverse", "360→0"),
)
ACTIONS = (
    ("forward", "0→360", False, "Préparer un tour sans répéter le premier angle"),
    ("thru", "Thru", False, "Répartir la phase dans la sélection"),
    ("reverse", "360→0", False, "Préparer le tour inverse"),
)


def degrees(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,3}", value) or int(value) > 360:
        raise ValueError("Phase · degrés entiers de 0 à 360")
    return int(value)


def motion(origin, pixels, fine):
    # One cycle is periodic. A fine turn has ten pixels per whole degree.
    if origin is None:
        return None
    return (origin + (round(pixels / 10) if fine else pixels)) % 360


def endpoints(code):
    if code == "forward":
        return 0, 360
    if code == "reverse":
        return 360, 0
    return degrees(code), None


def description(kind):
    if kind is None:
        return "Lecture en cours"
    if kind == "-":
        return "Aucune valeur"
    if kind == "S":
        return "Valeur fixe"
    if kind == "H":
        return "Phaser"
    return "Cycle " + kind[1:]


def command(target, start, end):
    if target.phase_bank not in BANKS:
        raise ValueError("Relire la couche du phaser")
    multiple = target.selected > 1
    if target.origin is None and not multiple and not target.group and target.scope.mask is None:
        raise ValueError("Créer un phaser sur cet attribut avant de régler sa phase")
    for n in (start,) if end is None else (start, end):
        if type(n) is not int or not 0 <= n <= 360:
            raise ValueError("Phase · degrés entiers de 0 à 360")
    if end is not None and not multiple:
        raise ValueError("Thru demande plusieurs projecteurs")
    text = f"PROGEDIT {target.revision} PPHASE {target.phase_bank} {target.attr} {start}"
    if end is not None:
        text += f" THRU {end}"
    return text + target.scope.options(target.group)


def feedback(fields):
    if len(fields) < 5 or fields[:2] != ["OK", "PPHASE"] or fields[2] not in BANKS:
        return None
    try:
        value = f"{degrees(fields[4])}°"
        tail = fields[5:]
        if tail[:1] == ["THRU"]:
            value += f" → {degrees(tail[1])}°"
            tail = tail[2:]
        name = fields[3]
        if tail[:1] == ["FILTER"]:
            name = f"AtFilter × {len(tail[1].split(','))}"
        elif tail[:1] == ["FEATURE"]:
            name = "Feature"
    except (IndexError, ValueError):
        return None
    return f"Phase {fields[2].title()} · {name} · {value}"
