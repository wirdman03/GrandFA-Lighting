"""Noms de banques, séquences, cues et parties depuis la ligne de commande du pupitre.

Repères de syntaxe grandMA3 2.5
https://help.malighting.com/grandMA3/2.5/HTML/keyword_label.html
https://help.malighting.com/grandMA3/2.5/HTML/keyword_sequence.html
https://help.malighting.com/grandMA3/2.5/HTML/keyword_cue.html
https://help.malighting.com/grandMA3/2.5/HTML/keyword_part.html

Seules les cibles numériques explicites sont utilisées. La séquence courante
complète une adresse de cue sans séquence. Aucun état de lecture n’est supposé.
"""

import re
from unicodedata import category

if __package__:
    from .surface_cue_number import WIRE_FRACTION, parse_input
else:
    from surface_cue_number import WIRE_FRACTION, parse_input


_HEAD = re.compile(r"(?:LABEL|L)(?![A-Z])", re.ASCII | re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]")
_FORBIDDEN = frozenset(r"\"$&*?,.;^{|}~")
# Native syntax accepts + signs, leading zeroes and an omitted sequence (= 1).
# Keep the older untyped address form on the controller's normal path too.
_NUM = r"\+?[0-9]+"
_CUE = rf"(?:{_NUM}|{WIRE_FRACTION})"
_ADDR = rf"(?:{_NUM}:)?{_CUE}"
_NATIVE = re.compile(
    rf"LABEL (?:SEQ {_NUM}|CUE {_ADDR}|PART {_ADDR} {_NUM}|{_NUM}:{_CUE}|"
    r"(?:GROUP|COLORPRESET|PALETTE|EFFECT) [1-9][0-9]{0,4}|PRESET (?:[1-7]\.)?[1-9][0-9]{0,4}) (?:-|(?:[0-9A-F]{2}){1,80})",
    re.ASCII | re.IGNORECASE,
)


def _number(value, field, limit=65535):
    if type(value) is int and 1 <= value <= limit:
        return str(value)
    if type(value) is str and re.fullmatch(r"[1-9][0-9]{0,4}", value) and int(value) <= limit:
        return value
    raise ValueError(f"{field} attend un entier de 1 à {limit}, sans signe ni zéro initial.")


POOLS = ("GROUP", "PRESET", "COLORPRESET", "PALETTE", "EFFECT")


def _target(fields, current):
    if fields and fields[0] in POOLS:
        if len(fields) != 2:
            raise ValueError("Indique un numéro de case après le type de banque.")
        noun, address = fields
        if noun == "PRESET" and "." in address:
            family, slot = address.split(".",1)
            return f"PRESET {_number(family, 'Famille', 7)}.{_number(slot, 'Case')}"
        return f"{noun} {_number(address, 'Case')}"
    if fields[:1] in (["SEQUENCE"], ["SEQ"]):
        if len(fields) < 2:
            raise ValueError("Indiquer le numéro de la séquence.")
        sequence = _number(fields[1], "Sequence")
        fields = fields[2:]
        if not fields:
            return f"SEQ {sequence}"
    else:
        # Label 3 "Noir" names cue 3 of the selected sequence.
        if fields and fields[0][0].isdecimal():
            fields = ["CUE", *fields]
        if not fields or fields[0] not in ("CUE", "C"):
            raise ValueError("Label attend une case de banque, une séquence, une cue ou une partie de cue.")
        sequence = _number(current, "La séquence sélectionnée")

    if len(fields) not in (2, 4) or fields[0] not in ("CUE", "C"):
        raise ValueError('Utiliser Label Sequence 2 Cue 3 "Intro" ou Label Cue 3 Part 1 "Face".')
    cue = parse_input(fields[1])
    if len(fields) == 2:
        return f"CUE {sequence}:{cue}"
    if fields[2] not in ("PART", "PAR"):
        raise ValueError("Après la cue, seule une partie numérotée peut être indiquée.")
    part = _number(fields[3], "Part", 32)
    return f"PART {sequence}:{cue} {part}"


def _name(text):
    if not text or text.strip() != text:
        raise ValueError("Saisir un nom non vide sans espace aux extrémités.")
    if any(category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in text):
        raise ValueError("Le nom contient un caractère de contrôle ou de format invisible.")
    if _FORBIDDEN.intersection(text):
        raise ValueError("Le nom contient un caractère réservé par Label.")
    data = text.encode("utf-8")
    if len(data) > 80:
        raise ValueError(f"Nom trop long. {len(data)} octets UTF-8 pour 80 maximum.")
    return data.hex().upper()


def feedback(fields):
    if len(fields) == 5 and fields[2] in POOLS:
        head = {"COLORPRESET":"ColorPreset", "EFFECT":"Effet"}.get(fields[2], fields[2].title())
        code = fields[4]
        if code == "-":
            return f"{head} {fields[3]}   ·   Nom retiré"
        if re.fullmatch(r"(?:[0-9A-F]{2}){1,80}",code):
            try:
                label = bytes.fromhex(code).decode("utf-8")
            except ValueError:
                return None
            if label.isprintable():
                return f"{head} {fields[3]}   ·   {label}"
    return None


def translate(line: str, sequence=1) -> str | None:
    """Produce one LABEL command. None defers to native dispatch, ValueError stops."""
    if type(line) is not str or _CONTROL.search(line):
        raise ValueError("Saisir une seule commande sans caractère de contrôle.")
    raw = line.strip()
    if not _HEAD.match(raw):
        return None
    if len(line) > 4096 or ";" in raw:
        raise ValueError("Saisir une seule commande Label de 4096 caractères au maximum, sans point-virgule.")
    if '"' not in raw and _NATIVE.fullmatch(" ".join(raw.split())):
        return None

    # Split before uppercasing or tokenizing. The name keeps its original bytes.
    parts = raw.split('"')
    if len(parts) != 3 or parts[2] or not parts[0].endswith((" ", "\t")):
        raise ValueError(
            'Terminer la commande par un seul nom entre guillemets, par exemple Label Cue 1 "Noir".'
        )
    prefix, name, _ = parts
    if not re.fullmatch(r"[a-zA-Z0-9. \t]+", prefix):
        raise ValueError("Séparer les numéros par des espaces avant le nom.")
    verb, *fields = prefix.upper().split()
    if verb not in ("LABEL", "L"):
        raise ValueError("Séparer Label et la cible par un espace.")
    if fields[:1] == ["EFFET"]:
        fields[0] = "EFFECT"
    target = _target(fields, sequence)
    if not name and fields[0] in POOLS:
        return f"LABEL {target} -"
    return f"LABEL {target} {_name(name)}"
