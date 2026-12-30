"""Traduction locale d’AutoCreate en une seule édition versionnée.

https://help.malighting.com/grandMA3/2.5/HTML/keyword_autocreate.html
"""

from itertools import count
import re

_HEAD = re.compile(r"(?:AUTOCREATE|AC|AU)(?![A-Za-z])", re.IGNORECASE | re.ASCII)
_DEST = re.compile(r"(.+) AT (?:GROUP|G) ([1-9][0-9]{0,4})(?: ?/(SINGLE|ALL|ODDEVEN))?")
_DIM = re.compile(
    r'PRESET (?:DIMMER|"DIMMER") AT PRESET 1\.([1-9][0-9]{0,4}) '
    r'(?:DIMMERINCREMENT|"DIMMERINCREMENT") ([1-9][0-9]?)'
)
_KEYS = count(1 << 56)
_LIMIT = 512
_MAX = 2**64 - 1


def _number(s):
    if not re.fullmatch("[1-9][0-9]{0,4}", s) or int(s) > 65535:
        raise ValueError("Indiquer un numéro entier de 1 à 65535.")
    return int(s)


def _fixtures(text):
    words = text.replace("+", " + ").replace("-", " - ").split()
    if not words or words[0] not in ("FIXTURE", "FI", "F"):
        raise ValueError("Indiquer Selection ou Fixture suivi des numéros de projecteurs.")
    ids = {}
    i, budget = 1, 4096
    while True:
        remove = False
        if i > 1:
            if words[i] not in ("+", "-"):
                raise ValueError("Séparer les projecteurs avec + ou -.")
            remove = words[i] == "-"
            i += 1
            if i < len(words) and words[i] in ("FIXTURE", "FI", "F"):
                i += 1
        if i >= len(words):
            raise ValueError("Numéro de projecteur manquant.")
        a = b = _number(words[i])
        i += 1
        if i < len(words) and words[i] in ("THRU", "T"):
            if i + 1 == len(words):
                raise ValueError("Indiquer le dernier numéro après Thru.")
            b = _number(words[i + 1])
            i += 2
        budget -= abs(a - b) + 1
        if budget < 0:
            raise ValueError("Réduire les plages à 4096 numéros avant retrait des doublons.")
        step = 1 if b >= a else -1
        for n in range(a, b + step, step):
            if remove:
                ids.pop(n, None)
            else:
                ids[n] = None
        if i == len(words):
            break
    if not 1 <= len(ids) <= _LIMIT:
        raise ValueError("Sélectionner de 1 à 512 projecteurs.")
    return tuple(ids)


def translate_autocreate(text, revision):
    """None laisse la suite de la ligne de commande traiter les autres mots-clés."""
    if not isinstance(text, str):
        raise ValueError("Commande attendue.")
    head = _HEAD.match(text.lstrip())
    if not head:
        return None
    if len(text) > 4096 or not re.fullmatch(r"[\t -~]+", text):
        raise ValueError("Saisir une seule commande AutoCreate de 4096 caractères ASCII au maximum.")
    if type(revision) is not int or not 0 <= revision < _MAX:
        raise ValueError("Attendre la lecture du pupitre puis valider de nouveau.")
    words = text.upper().split()
    if len(words) < 2 or words[0] not in ("AUTOCREATE", "AC", "AU"):
        raise ValueError("Indiquer la source après AutoCreate.")
    body = " ".join(words[1:])
    dim = _DIM.fullmatch(body)
    if dim:
        first = _number(dim[1])
        step = int(dim[2])
        if not 5 <= step <= 50:
            raise ValueError("DimmerIncrement attend un entier de 5 à 50.")
        if first + (99 + step) // step > 65535:
            raise ValueError("Le dernier preset dépasserait 65535.")
        return f"PRESETEDIT {revision} {next(_KEYS)} CREATEPRESETS DIM {first} {step}"
    if words[1] == "PRESET":
        raise ValueError('Utiliser AutoCreate Preset "Dimmer" At Preset 1.11 "DimmerIncrement" 25.')
    dest = _DEST.fullmatch(body)
    if not dest:
        raise ValueError("Utiliser AutoCreate Selection At Group 1 avec /All, /Single ou /OddEven.")
    first = _number(dest[2])
    mode = dest[3] or "SINGLE"
    if dest[1] == "SELECTION":
        # Résolution côté moteur même si le pupitre n’affiche qu’une page.
        members, size = "SELECTION", None
    else:
        ids = _fixtures(dest[1])
        members, size = " ".join(map(str, ids)), len(ids)
    if mode == "ODDEVEN" and size == 1:
        raise ValueError("OddEven exige au moins deux projecteurs.")
    width = 2 if mode == "ODDEVEN" else size if mode == "SINGLE" else 1
    if width is not None and first + width - 1 > 65535:
        raise ValueError("Le dernier groupe dépasserait 65535.")
    return f"GROUPEDIT {revision} {next(_KEYS)} CREATEGROUPS {first} {mode} {members}"
