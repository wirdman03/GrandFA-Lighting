"""DMX des témoins graphiques, toujours lu dans la trame du moteur."""
from functools import lru_cache
import re


ATTRIBUTES = (
    "DIM R G B W A LIME UV C M Y CTO CTB PAN TILT ZOOM FOCUS IRIS FROST GOBO "
    "GOBOROT GOBO2 GOBOROT2 COLOR COLOR2 PRISM PRISMROT STROBE SHUTTER SPEED "
    "PANSPEED TILTSPEED ROTATE FAN CONTROL CCT AUX1 AUX2 AUX3 AUX4 AUX5 AUX6 "
    "AUX7 AUX8 AUX9 AUX10 AUX11 AUX12 AUX13 AUX14 AUX15 AUX16"
)
ATTRIBUTES = tuple(ATTRIBUTES.split())
ADDITIVE = frozenset(("R", "G", "B", "W", "A", "LIME", "UV"))
BUILTINS = {
    "DIM": "DIM=1",
    "DIM16": "DIM=1+2",
    "RGB": "DIM=1,R=2,G=3,B=4",
    "PAN16": "DIM=1,PAN=2+3",
    "RGBW": "DIM=1,R=2,G=3,B=4,W=5",
    "RGBAW": "DIM=1,R=2,G=3,B=4,A=5,W=6",
    "PIXEL": "R=1,G=2,B=3",
    "PIXELW": "R=1,G=2,B=3,W=4",
    "WASH": "DIM=1,PAN=2+3,TILT=4+5,R=6,G=7,B=8,W=9,ZOOM=10,STROBE=11",
    "SPOT": ("DIM=1+2,PAN=3+4,TILT=5+6,C=7,M=8,Y=9,CTO=10,ZOOM=11,FOCUS=12,"
             "IRIS=13,GOBO=14,GOBOROT=15,PRISM=16,SHUTTER=17"),
}


@lru_cache(maxsize=512)
def _layout(token):
    if not token or len(token) > 1024:
        raise ValueError("Personnalité vide ou trop longue")
    used = set()
    result = {}
    body, separator, end = BUILTINS.get(token, token).partition(",RESERVED=")
    if separator and not re.fullmatch(r"[1-9][0-9]{0,2}", end):
        raise ValueError("Fin de réservation DMX invalide")
    for item in body.split(","):
        name, _, text = item.partition("=")
        if name not in ATTRIBUTES or name in result:
            raise ValueError("Attribut répété ou inconnu")
        if not re.fullmatch(r"[1-9][0-9]{0,2}(?:\+[1-9][0-9]{0,2})?", text):
            raise ValueError("Offsets DMX attendus de 1 à 512")
        offsets = tuple(map(int, text.split("+")))
        for x in offsets:
            if x > 512 or x in used:
                raise ValueError("Offset hors plage ou répété")
            used.add(x)
        result[name] = offsets
    last = max(used)
    if separator and not last < int(end) <= 512:
        raise ValueError("La réservation doit prolonger le mode DMX")
    return tuple(result.items()), int(end) if separator else last


def parse(token):
    """Donner une nouvelle table d’offsets, numérotés à partir de un."""
    return dict(_layout(token)[0])


def span(token):
    return _layout(token)[1]


def valid(fixture):
    ident, start, token = fixture
    try:
        return 1 <= ident <= 65535 and 1 <= start <= 513 - span(token)
    except (TypeError, ValueError):
        return False


def rig(response):
    """Ignorer les autres champs des réponses VIEW, SCENE ou RIG."""
    result = []
    for item in response.split():
        if match := re.fullmatch(r"([0-9]{1,5})@([0-9]{1,3})@([^@]+)", item):
            fixture = (int(match[1]), int(match[2]), match[3])
            if valid(fixture):
                result.append(fixture)
    return result


def decode(frame, fixture):
    """Décoder sans perdre l’octet fin. Un DIM virtuel est déjà appliqué."""
    if frame is None or len(frame) != 512 or not valid(fixture):
        return {}
    _, start, token = fixture
    data = {}
    for name, offsets in _layout(token)[0]:
        value = frame[start + offsets[0] - 2]
        if len(offsets) == 2:
            data[name] = value * 256 + frame[start + offsets[1] - 2]
        else:
            data[name] = value * 257
    return data


def light(values):
    """Illustration additive et soustractive sur 8 bits, sans photométrie."""
    if not values:
        return bytes(4)
    dim = values.get("DIM", 65535 if ADDITIVE.intersection(values) else 0)
    if ADDITIVE.intersection(values):
        r, g, b = (values.get(a, 0) + values.get("W", 0) for a in "RGB")
        amber, lime, uv = (values.get(a, 0) for a in ("A", "LIME", "UV"))
        rgb = (r + amber + lime//2 + uv//3, g + amber//2 + lime, b + uv)
    else:
        rgb = (65535,)*3
    color = [(min(65535, v) * (65535-values.get(c, 0)) + 32767)//65535
             for v, c in zip(rgb, "CMY")]
    return bytes((v+128)//257 for v in (dim, *color))
