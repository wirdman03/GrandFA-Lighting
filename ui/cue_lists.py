"""Suites d’adresses de cues pour les revues OSC et les plans MIDI."""

if __package__:
    from .surface_cue_number import parse_address, parse_wire
else:
    from surface_cue_number import parse_address, parse_wire


def selection(text, *, ordered):
    """Aucune interpolation entre deux décimales. Les plages entières restent inclusives."""
    if (
        type(text) is not str
        or not 1 <= len(text) <= 1024
        or not text.isascii()
        or not text.isprintable()
        or any(not group.strip() for group in text.split(","))
    ):
        raise ValueError("Indiquer de 1 à 64 cues, par exemple 2:7.5 1:3-6.")
    result = {}
    for token in text.replace(",", " ").split():
        address, sep, end = token.partition("-")
        sid, first = parse_address(address)
        if sep:
            last = parse_wire(end)
            if type(first) is not int or type(last) is not int or first > last:
                raise ValueError("Les plages demandent deux entiers croissants. Énumérer les cues décimales.")
            values = range(first, last + 1)
        else:
            values = (first,)
        if len(result) + len(values) > 64:
            raise ValueError("Limiter la sélection à 64 cues.")
        for value in values:
            if (sid, value) in result:
                raise ValueError(f"Cue {sid}:{value} indiquée plusieurs fois.")
            result[sid, value] = None
    return tuple(f"{sid}:{value}" for sid, value in (result if ordered else sorted(result)))
