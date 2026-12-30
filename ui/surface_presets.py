"""Translate preset gestures. The engine resolves the selection at the displayed revision."""

import re

if __package__:
    from .profiles import ATTRIBUTES
else:
    from profiles import ATTRIBUTES

_HEAD = re.compile(r"(?:(AT|A|STORE|S)[ \t]+)?(PRESET|PR)(?![A-Z])", re.ASCII | re.IGNORECASE)
_NATIVE = re.compile(r"PRESET[ \t]+\+?[0-9]+[ \t]+(?:REL[ \t]+)?([A-Z0-9]+)[ \t]+[+-]?[0-9]+")
_ADDRESS = re.compile(r"(?:[1-7]\.)?([1-9][0-9]{0,4})")


def _gesture(action, address, revision):
    if type(revision) is not int or not 0 <= revision < (1 << 64) - 1:
        raise ValueError("Actualiser la surface pour obtenir la révision du spectacle.")
    if type(address) is int and 1 <= address <= 65535:
        address = str(address)
    parsed = _ADDRESS.fullmatch(address) if isinstance(address, str) else None
    if not parsed or int(parsed[1]) > 65535:
        raise ValueError("Preset attend un numéro de 1 à 65535, éventuellement précédé de la famille 1 à 7 et d’un point.")
    return f"PROGEDIT {revision} PRESETKEY {action} {address}"


def touch_preset(address: str | int, revision: int) -> str:
    """Select compatible fixtures if the engine selection is empty, otherwise link."""
    return _gesture("TOUCH", address, revision)


def translate_preset(text: str, revision: int) -> str | None:
    """Call before translate_programmer. None defers, ValueError stops."""
    if not isinstance(text, str) or re.search(r"[\x00-\x08\x0a-\x1f\x7f\x85\u2028\u2029]", text):
        raise ValueError("Saisir une seule commande sans caractère de contrôle.")
    line = text.strip()
    head = _HEAD.match(line)
    if not head:
        return None
    if len(text) > 4096 or not text.isascii():
        raise ValueError("Une seule commande de preset ASCII de 4096 caractères au maximum.")
    line = line.upper()
    # PRESET <n> [REL] <attribute> <value> already exists in Lanterne.
    native = _NATIVE.fullmatch(line)
    if native and native[1] in ATTRIBUTES:
        return None

    args = re.fullmatch(r"[ \t]+([0-9.]+)(?:[ \t]*/(OVERWRITE|O))?", line[head.end():])
    if not args:
        raise ValueError("Utiliser Preset 3, At Preset 1.3 ou Store Preset 3 avec l’option éventuelle /Overwrite.")
    verb = (head[1] or "").upper()
    if verb in ("STORE", "S"):
        action = "OVERWRITE" if args[2] else "STORE"
    elif args[2]:
        raise ValueError("Le remplacement explicite /Overwrite est réservé à Store Preset.")
    else:
        action = "AT" if verb else "SELECT"
    return _gesture(action, args[1], revision)
