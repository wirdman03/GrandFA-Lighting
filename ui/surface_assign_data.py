"""Catalogue de cibles d’exécuteur. Aucune fenêtre, sélection ou affectation."""

from dataclasses import dataclass

if __package__:
    from . import surface_cue_number as cue_ids
    from .surface_playbacks import _label
else:
    import surface_cue_number as cue_ids
    from surface_playbacks import _label


SIZE = 32
MAX = 2**64 - 1
_FIELDS = ("revision", "sequence", "start", "total", "previous", "next", "name", "active", "rows")


@dataclass(frozen=True, slots=True)
class Sequence:
    id: int
    name: str
    count: int
    first: cue_ids.CueId
    active: cue_ids.CueId


@dataclass(frozen=True, slots=True)
class Cue:
    id: cue_ids.CueId
    name: str


@dataclass(frozen=True, slots=True)
class Page:
    tag: int
    revision: int
    sequence: int
    start: cue_ids.CueId
    total: int
    previous: cue_ids.CueId
    next: cue_ids.CueId
    name: str
    active: cue_ids.CueId
    entries: tuple[Sequence, ...] | tuple[Cue, ...]


def _require(condition):
    if not condition:
        raise ValueError("Catalogue d’affectation invalide ou périmé.")


def _int(number, low=0, high=65535):
    _require(type(number) is int and low <= number <= high)
    return number


def _number(text, low=0, high=65535):
    _require(1 <= len(text) <= 20 and text.isascii() and text.isdecimal()
             and (text == "0" or not text.startswith("0")))
    return _int(int(text), low, high)


def request(tag, sequence=0, start=1):
    """Séquence zéro pour le catalogue. Le début est un identifiant inclusif."""
    _int(sequence)
    if sequence:
        _require(cue_ids.valid(start))
    else:
        _int(start, 1)
    # CUES3 goes after the inclusive cursor. Sequence zero still uses integers.
    return f"ASSIGNLIST {_int(tag, 1, MAX)} {sequence} {start}"


def valid_query(text):
    """Valider le flux de lecture sans déduire la séquence depuis le curseur."""
    if type(text) is not str or not 0 < len(text) <= 64:
        return False
    try:
        verb, tag, seq, start = text.split(" ")
        if verb != "ASSIGNLIST":
            return False
        sequence = _number(seq)
        cursor = cue_ids.parse_wire(start) if sequence else _number(start, 1)
        return request(_number(tag, 1, MAX), sequence, cursor) == text
    except ValueError:
        return False


def _entry(word, sequence):
    fields = word.split("@")
    if sequence:
        _require(len(fields) == 3 and fields[0] == "C")
        return Cue(cue_ids.parse_wire(fields[1]), _label(fields[2]))
    _require(len(fields) == 6 and fields[0] == "S")
    count = _number(fields[3])
    first, active = (cue_ids.parse_wire(n, allow_zero=True) for n in fields[4:])
    _require(bool(first) == bool(count))
    _require(count <= cue_ids.ordinal(65535) + 1 - cue_ids.ordinal(first))
    if active:
        _require(0 < first <= active and (active == first or count > 1))
    return Sequence(_number(fields[1], 1), _label(fields[2]), count, first, active)


def _check_range(page):
    last = 0
    for row in page.entries:
        _require(row.id >= page.start and row.id > last)
        last = row.id
    previous, following = page.previous, page.next
    _require(previous < page.start)
    _require(not following or (following > last and len(page.entries) == SIZE))

    # Before the first 32 items, previous points to the first key. Further
    # into the catalog there can be another previous page behind that key.
    # A sequence catalog is dense in integer IDs only. A cue catalog may
    # also have hidden fractional keys, including before the first integer.
    position = cue_ids.ordinal if page.sequence else int
    distance = position(page.start) - position(previous)
    before = 0 if not previous else (distance if distance < SIZE else position(previous) - 1 + SIZE)
    after = position(65535) + 1 - position(following) if following else 0
    missing = page.total - len(page.entries)
    minimum = bool(previous) + bool(following)
    if page.active:
        if page.active < page.start:
            _require(previous != 0)
            if page.active < previous:
                _require(distance >= SIZE)
                minimum += SIZE
            elif page.active > previous:
                minimum += 1
        elif following and page.active >= following:
            minimum += int(page.active > following)
        else:
            _require(any(row.id == page.active for row in page.entries))
    _require(minimum <= missing <= before + after)


def parse(message, tag, sequence=0, start=1, *, revision=None):
    """Contrôler l’écho et, si fournie, la révision de la banque d’exécuteurs."""
    request(tag, sequence, start)
    _require(isinstance(message, str) and 0 < len(message) < 8192
             and message.isascii() and message.isprintable())
    parts = message.split(" ")
    head = 3 + len(_FIELDS)
    _require(parts[:3] == ["OK", "ASSIGNLIST", f"#{tag}"] and head <= len(parts) <= head + SIZE)
    fields = {}
    for key, part in zip(_FIELDS, parts[3:head]):
        name, sep, value = part.partition("=")
        _require(sep and name == key)
        fields[name] = value
    version = _number(fields["revision"], 0, MAX)
    if revision is not None:
        _require(version == _int(revision, 0, MAX))
    _require(fields["sequence"] == str(sequence) and fields["start"] == str(start))
    _require(_number(fields["rows"], 0, SIZE) == len(parts) - head)

    def cursor(name):
        return cue_ids.parse_wire(fields[name], allow_zero=True) if sequence else _number(fields[name])

    label, active = _label(fields["name"]), cursor("active")
    _require(sequence or (not label and not active))
    page = Page(
        tag, version, sequence, start, _number(fields["total"]), cursor("previous"),
        cursor("next"), label, active, tuple(_entry(word, sequence) for word in parts[head:])
    )
    _check_range(page)
    return page
