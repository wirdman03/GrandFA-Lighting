"""Programmer gestures and ID lists. No UI state or I/O."""

import re

if __package__:
    from .surface_commands import _dimmer, _fixture, _fixture_count, _id, _level
else:
    from surface_commands import _dimmer, _fixture, _fixture_count, _id, _level

# A short press uses the current engine state. The native CLEAR still empties
# the entire current programmer and remains available for a long press.
CLEAR_STEP = "CLEAR STEP"
_CLEAR = {
    "CL": CLEAR_STEP, "CLEAR": CLEAR_STEP,
    "CS": "SELECT REMOVE ALL", "CLEARS": "SELECT REMOVE ALL", "CLEARSELECTION": "SELECT REMOVE ALL",
    "CA": "CLEAR ACTIVE", "CLEARAC": "CLEAR ACTIVE", "CLEARACTIVE": "CLEAR ACTIVE",
    "CLEARALL": "CLEAR", "CLEARA": "CLEAR",
}
_ALIASES = {"F": "FIXTURE", "FI": "FIXTURE", "G": "GROUP", "A": "AT", "T": "THRU", "FU": "FULL"}
_HEADS = {"FIXTURE", "GROUP", "ATTRIBUTE", "AT", "FULL", "F", "FI", "G", "A", "FU", *_CLEAR}


def _change(fields):
    if fields[:2] == ["AT", "+"] and len(fields) == 2:
        fields = [*fields, "1"]
    if fields[:2] in (["AT", "+"], ["AT", "-"]):
        if len(fields) != 3 or fields[2] == "FULL":
            raise ValueError("Une correction attend une valeur, par exemple At + 5 ou At - 10.")
        delta = _level(fields[2])
        return f"SET DIM BY {delta if fields[1] == '+' else -delta}"
    if len(fields) > 1 and fields[1].startswith(("+", "-")):
        raise ValueError("Séparer le signe de la valeur, par exemple At - 5.")
    return _dimmer(fields)


def _selection(fields):
    """Preserve the first occurrence and the order after remove and re-add."""
    items = " ".join(fields).replace("+", " + ").replace("-", " - ").split()
    items = [_ALIASES.get(t, t) for t in items]
    steps = []
    i = total = 0
    group = items[0] == "GROUP"
    if group:
        if len(items) < 2:
            raise ValueError("Numéro de groupe attendu.")
        steps.append("GROUP " + _id(items[1], "Group"))
        i = 2

    previous = None
    while i < len(items):
        sign = items[i] if items[i] in ("+", "-") else ""
        if i and not sign:
            raise ValueError("Séparer les projecteurs par + ou - ou préciser une plage avec Thru.")
        i += bool(sign)
        if items[i:i+1] in (["FIXTURE"], ["GROUP"]):
            group = items[i] == "GROUP"
            i += 1
        if group:
            if not sign or i == len(items):
                raise ValueError("Indiquer le numéro de groupe après + ou -.")
            operation = "ADD" if sign == "+" else "REMOVE"
            steps.append(f"GROUP {_id(items[i], 'Group')} {operation}")
            i += 1
            previous = None
            continue
        if i == len(items):
            raise ValueError("Indiquer un numéro de projecteur après Fixture, + ou -.")
        a = b = _fixture(items[i])
        term = a
        i += 1
        if items[i:i+1] == ["THRU"]:
            if i + 1 >= len(items):
                raise ValueError("Une plage demande un dernier numéro après Thru.")
            b = _fixture(items[i+1])
            term += " THRU " + b
            i += 2
        total += _fixture_count(a, b)
        if total > 131070:
            raise ValueError("Réduire la sélection à 131070 numéros avant retrait des doublons.")

        remove = sign == "-"
        if previous == remove:
            steps[-1] += " " + term
        else:
            prefix = "SELECT REMOVE" if remove else "SELECT ADD" if sign else "SELECT"
            steps.append(f"{prefix} {term}")
        previous = remove
    return steps


def _specific(line):
    """Compléments directs de la ligne. Aucune interprétation de code libre."""
    attribute = re.fullmatch(
        r'ATTRIBUTE[ \t]+("[A-Z][A-Z0-9]*"|[A-Z][A-Z0-9]*)[ \t]+(?:AT|A)[ \t]+'
        r'([A-Z0-9.]+)(?:[ \t]+(?:THRU|T)[ \t]+([A-Z0-9.]+))?', line, re.I | re.ASCII)
    if attribute:
        if __package__:
            from .profiles import ATTRIBUTES
        else:
            from profiles import ATTRIBUTES
        name, first, last = attribute.groups()
        name = name.strip('"').upper()
        if name == "DIMMER":
            name = "DIM"
        if name not in ATTRIBUTES:
            raise ValueError("Attribut inconnu. Vérifie la liste du projecteur.")
        body = f"SET {name} {_level(first.upper())}"
        if last is not None:
            body += f" THRU {_level(last.upper())}"
        return body
    match = re.match(r'(?:AT|A)[ \t]+GEL(?:[ \t]+|$)', line, re.I | re.ASCII)
    if match:
        if __package__:
            from .surface_book import gel
        else:
            from surface_book import gel
        swatch = gel(line[match.end():])
        return "SET MIX " + " ".join(map(str, swatch.rgb))
    return None


def blind_command(text, page):
    """Operator Blind mutes the programmer. Preview selects the independent memory."""
    terms = tuple(text.upper().split()) if text.isascii() else ()
    if not terms or terms[0] not in ("BLIND", "PREVIEW") and terms not in (("ON", "BLIND"), ("OFF", "BLIND")):
        return None
    if terms[0] in ("ON", "OFF"):
        terms = terms[::-1]
    if terms[1:] not in ((), ("ON",), ("OFF",)):
        raise ValueError("Choisis Blind ou Preview, avec On ou Off si nécessaire.")
    if page is None:
        raise ValueError("Attendre la lecture du programmeur.")
    preview = terms[0] == "PREVIEW"
    muted = getattr(page, "muted", False)
    if preview and muted:
        raise ValueError("Quitte Blind avant de passer en mémoire séparée.")
    if not preview and page.blind:
        raise ValueError("Quitte la mémoire séparée avec Preview Off.")
    enabled = page.blind if preview else muted
    requested = terms[1] if len(terms) == 2 else "OFF" if enabled else "ON"
    return f"PROGEDIT {page.revision} {'BLIND' if preview else 'PROGMUTE'} {requested}"


def translate_programmer(text: str, sequence=1) -> str | None:
    """Call before surface_commands.translate. None defers, ValueError stops."""
    if not isinstance(text, str) or re.search(r"[\x00-\x08\x0a-\x1f\x7f\x85\u2028\u2029]", text):
        raise ValueError("Saisir une seule commande sans caractère de contrôle.")
    line = text.strip()
    head = re.match("[A-Za-z]+", line)
    if not line or (line[0] not in "0123456789+-." and (not head or head[0].upper() not in _HEADS)):
        return None
    if len(text) <= 4096 and head and head[0].upper() in ("AT", "A", "ATTRIBUTE"):
        command = _specific(line)
        if command:
            return command
        if head[0].upper() == "ATTRIBUTE":
            raise ValueError('Utiliser Attribute "Pan" At 40 ou Attribute Tilt At 10 Thru 90.')
    if len(text) > 4096 or not text.isascii() or not re.fullmatch(r"[A-Za-z0-9.+ \t-]+", line):
        raise ValueError("Une seule expression lumière ASCII de 4096 caractères au maximum.")
    if re.fullmatch(r"GROUP\s+\+?[0-9]+", line, re.IGNORECASE):
        return None
    words = line.upper().split()
    if words in (["CLEAR", "STEP"], ["CLEAR", "ACTIVE"]):
        return None  # Explicit native variants pass through unchanged.
    if words[0] in _CLEAR:
        if len(words) != 1:
            raise ValueError("Le geste d’effacement ne prend aucun argument.")
        return _CLEAR[words[0]]

    words = [_ALIASES.get(w, w) for w in words]
    split = next((i for i, w in enumerate(words) if w in ("AT", "FULL")), len(words))
    operations = _selection(words[:split]) if split else []
    if split < len(words):
        operations.append(_change(words[split:]))
    if len(operations) > 64:
        raise ValueError("Un lot est limité à 64 gestes. Réduire les alternances entre + et -.")
    command = operations[0] if len(operations) == 1 else "BATCH " + " ; ".join(operations)
    if len(command) > 4096:
        raise ValueError("Une fois traduite, la commande dépasse 4096 caractères.")
    return command
