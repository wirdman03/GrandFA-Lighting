"""Fixture stepping, separate from playback NEXT and attribute SET."""

import re

_ACTIONS = {"NEXT": "NEXT", "N": "NEXT", "PREVIOUS": "PREVIOUS", "PREV": "PREVIOUS", "SET": "TOGGLE"}


def individual_key(key: str, revision: int) -> str:
    """One press on the current surface, never a sequence action."""
    if not isinstance(key, str) or not key.isascii() or key.upper() not in _ACTIONS:
        raise ValueError("Touche Previous, Next ou Set attendue.")
    if type(revision) is not int or not 0 <= revision < (1 << 64) - 1:
        raise ValueError("Actualiser la surface pour obtenir la révision du spectacle.")
    return f"GRIDEDIT {revision} SELECT INDIVIDUAL {_ACTIONS[key.upper()]}"


def translate_individual(text: str, revision: int) -> str | None:
    """Only translate isolated keys. None defers, ValueError stops."""
    if not isinstance(text, str) or re.search(r"[\x00-\x08\x0a-\x1f\x7f\x85\u2028\u2029]", text):
        raise ValueError("Saisir une seule commande sans caractère de contrôle.")
    line = text.strip()
    head = re.match(r"[A-Za-z]+", line)
    if not head or head[0].upper() not in _ACTIONS:
        return None
    key = head[0].upper()
    if not text.isascii() or len(text) > 4096 or ";" in line:
        raise ValueError("Une seule touche de sélection est attendue.")
    if len(line) == len(key):
        return individual_key(key, revision)
    # NEXT <sequence> and SET <attribute> ... belong to the native parser.
    if key == "NEXT" and re.fullmatch(r"[ \t]+\+?[0-9]+", line[len(key):]):
        return None
    if key == "SET" and line[len(key)] in " \t":
        return None
    raise ValueError("Utiliser Previous, Next ou Set sans argument pour la sélection.")
