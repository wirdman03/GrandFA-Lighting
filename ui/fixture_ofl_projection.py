"""Projection locale des capacités OFL sur les attributs et les octets DMX."""

from collections import Counter
import math
import re

if __package__:
    from . import profiles
else:
    import profiles


LIGHTS = {"Color Changer", "Moving Head", "Scanner", "Dimmer", "Pixel Bar", "Strobe",
          "Stand", "Flower", "Matrix", "Blinder", "Barrel Scanner"}
# Only these lights have no lighting category in this snapshot.
EXTRA_LIGHTS = {"ikan/stryder-sfb150", "swit/pl-e60d", "swit/pl-e90d",
                "american-dj/uv-eco-bar", "chauvet-dj/corepar-uv-usb",
                "light4me/led-par-18x3w-uv", "generic/color-temperature-fader"}
EXCLUDED = {"soundlight/3204r-h", "showtec/dim-4lc", "chauvet-dj/dmx-4",
            "generic/4-channel-dimmer-pack", "eurolite/edx-4", "elation/uni-bar", "vrsl/flasher"}
HAZARD = re.compile(r"laser|flame|pyro|gasprojector|ignition|sparkular|co2jet|confetti|"
                    r"\b(?:winch|hoist|relay|pump|fog|smoke|hazer|squib|fire)\b", re.I)
COLORS = {"Red": "R", "Green": "G", "Blue": "B", "White": "W", "Warm White": "W",
          "Cold White": "W", "Amber": "A", "Lime": "LIME", "UV": "UV",
          "Cyan": "C", "Magenta": "M", "Yellow": "Y"}
ATTRS = {"Pan": "PAN", "Tilt": "TILT", "Zoom": "ZOOM", "Focus": "FOCUS", "Iris": "IRIS",
         "Frost": "FROST", "Rotation": "ROTATE", "Prism": "PRISM", "PrismRotation": "PRISMROT",
         "PanTiltSpeed": "SPEED", "Speed": "SPEED", "EffectSpeed": "SPEED",
         "ColorPreset": "COLOR", "StrobeSpeed": "STROBE", "Maintenance": "CONTROL"}
ROTATIONS = {"WheelSlotRotation", "PrismRotation", "WheelRotation", "Rotation"}
PROGRAM = {"EffectSpeed", "SoundSensitivity"}
# A numerically exact footprint can still be unsafe at the desk's zero home.
AT_ZERO = re.compile(r"\b(?:reset|fire|lamp (?:on|off)|test mode|ignition|safety)\b", re.I)


class Unsupported(ValueError):
    """An identified mode with a known footprint that one token cannot reproduce."""


def light(key, fixture):
    """Exclude whole products before building either of the two public tables."""
    categories = set(fixture["categories"])
    if key in EXCLUDED or categories & {"Laser", "Smoke", "Hazer", "Fan"}:
        return False
    if not categories & LIGHTS and key not in EXTRA_LIGHTS:
        return False
    # Check fixture and channel names, not the names of gels like "Flame Red".
    names = [key.split("/")[-1], fixture["name"], fixture.get("comment", ""), fixture.get("shortName", "")]
    for mode in fixture.get("modes", ()):
        names.extend((mode["name"], mode.get("shortName", "")))
    for part in ("availableChannels", "templateChannels"):
        for name, channel in fixture.get(part, {}).items():
            names.extend((name, channel.get("name", ""), *channel.get("fineChannelAliases", ())))
            for cap in channel.get("capabilities", (channel.get("capability", {}),)):
                if cap.get("type") in {"Fog", "FogOutput", "FogType"}:
                    return False
                names.extend(cap.get("switchChannels", ()))
    return not any(HAZARD.search(name) for name in names)


def capabilities(channel):
    if "capability" in channel:
        return [channel["capability"]]
    return channel["capabilities"]


def width(fixture, mode):
    """Count physical bytes even for modes rejected before attribute mapping."""
    matrix = fixture.get("matrix", {})
    count = 0
    pixels = None
    for item in mode["channels"]:
        if not isinstance(item, dict):
            count += 1
            continue
        if item["insert"] != "matrixChannels" or item["channelOrder"] != "perPixel":
            raise ValueError("Insertion de canaux inconnue")
        repeat = item["repeatFor"]
        if isinstance(repeat, list):
            n = len(repeat)
        elif repeat == "eachPixelGroup":
            n = len(matrix["pixelGroups"])
        elif repeat in ("eachPixelABC", "eachPixelXYZ", "eachPixelYXZ"):
            if pixels is None:
                if "pixelCount" in matrix:
                    pixels = math.prod(matrix["pixelCount"])
                else:
                    pixels = sum(key is not None for plane in matrix["pixelKeys"] for row in plane for key in row)
            n = pixels
        else:
            raise ValueError("Répétition de matrice inconnue")
        count += n * len(item["templateChannels"])
    return count


def slots(fixture, mode):
    """Resolve explicit master groups. Never guess a pixel name or reorder cells."""
    matrix = fixture.get("matrix", {})
    pixels = [key for plane in matrix.get("pixelKeys", []) for row in plane for key in row
              if key is not None]
    groups = set()
    sorted_pixels = sorted(pixels)
    for name, cells in matrix.get("pixelGroups", {}).items():
        if cells == "all" or (isinstance(cells, list) and pixels and sorted(cells) == sorted_pixels):
            groups.add(name)
    # The FP5 declares one global color and four effect memories as pixel keys.
    if (fixture.get("name") == "FP5 NYX Bulb" and "Master" not in matrix.get("pixelGroups", {})
            and pixels == ["Master", *(f"Effect Color {i}" for i in range(1, 5))]):
        groups.add("Master")
    names = []
    for item in mode["channels"]:
        if not isinstance(item, dict):
            names.append(item)
            continue
        repeat = item["repeatFor"]
        if not isinstance(repeat, list) or len(repeat) != 1 or repeat[0] not in groups:
            raise Unsupported("Matrice à programmer par cellules distinctes")
        names.extend(n.replace("$pixelKey", repeat[0]) if n is not None else None
                     for n in item["templateChannels"])
    definitions = dict(fixture.get("availableChannels", {}))
    wanted = set(names)
    for name in sorted(groups):
        for key, channel in fixture.get("templateChannels", {}).items():
            main = key.replace("$pixelKey", name)
            aliases = [a.replace("$pixelKey", name) for a in channel.get("fineChannelAliases", ())]
            if main not in wanted and wanted.isdisjoint(aliases):
                continue
            if main in definitions:
                raise Unsupported("Nom de canal global ambigu")
            definitions[main] = dict(channel, fineChannelAliases=aliases)
    return names, definitions


def channels(fixture, mode):
    """Pair coarse and fine by alias, even when fine comes first or is not adjacent."""
    names, definitions = slots(fixture, mode)
    owners = {}
    for name, channel in definitions.items():
        for depth, alias in enumerate([name, *channel.get("fineChannelAliases", ())]):
            if alias in owners:
                raise Unsupported("Correspondance de canal ambiguë")
            owners[alias] = (name, depth)

    # One rotation role, or a raw program speed / microphone byte. No nested
    # switch, changing wheel, hidden lamp function or change of byte layout.
    switches = {}
    for master in names:
        if master not in definitions:
            continue
        options = [c.get("switchChannels", {}) for c in capabilities(definitions[master])]
        for alias in sorted(set().union(*options).intersection(names)):
            choices = tuple(row.get(alias) for row in options)
            if alias in owners or alias in switches or any(ch not in owners for ch in choices):
                raise Unsupported("Canal conditionnel ambigu ou désactivable")
            roots, depths = zip(*(owners[ch] for ch in choices))
            caps = [q for root in set(roots) for q in capabilities(definitions[root])]
            kinds = {q["type"] for q in caps}
            rotation = len(kinds) == 1 and kinds <= ROTATIONS
            if (not (rotation or kinds <= PROGRAM) or len(set(depths)) != 1
                    or any("switchChannels" in q for q in caps)
                    or len({q.get("wheel") for q in caps}) != 1
                    or ("WheelSlotRotation" in kinds and not all(q.get("wheel") for q in caps))):
                raise Unsupported("Fonctions ou résolutions commutées")
            switches[alias] = ((master, roots), depths[0])

    layout = {}
    for number, name in enumerate(names, 1):
        if name is None:
            yield number, None, "réservé", (), False
            continue
        if name in owners:
            root, depth = owners[name]
            identity = (None, (root,))
        elif name in switches:
            identity, depth = switches[name]
        else:
            raise Unsupported("Cellule ou référence de canal non résolue")
        if depth >= 2:
            raise Unsupported("Résolution supérieure à 16 bits")
        parts = layout.setdefault(identity, {})
        if depth in parts:
            raise Unsupported("Canal ou alias répété")
        parts[depth] = number, name
    claimed = set()
    for (master, roots), parts in layout.items():
        if not parts.get(0) or claimed.intersection(roots):
            raise Unsupported("Octet fin isolé ou fonction réutilisée")
        claimed.update(roots)
        pos, label = parts[0]
        fine = parts[1][0] if 1 in parts else None
        variants = tuple(definitions[ch] for ch in dict.fromkeys(roots))
        yield pos, fine, label, variants, master is not None


def wheel(fixture, key, caps):
    names = {cap.get("wheel", key) for cap in caps if cap["type"].startswith("Wheel")}
    if len(names) != 1:
        return "", None
    name = names.pop()
    slots = fixture.get("wheels", {}).get(name, {}).get("slots", ())
    kinds = {s["type"] for s in slots} - {"Open", "Closed", "Iris", "Frost"}
    return {("Color",): "COLOR", ("Gobo",): "GOBO", ("Prism",): "PRISM"}.get(tuple(sorted(kinds)), ""), name


def attribute(fixture, key, caps, wheels):
    """Use capability types. A free byte is preferable to a fabricated function."""
    types = {q["type"] for q in caps} - {"NoFunction"}
    if not types:
        return ""
    if types & {"Intensity", "ColorIntensity"}:
        if len(types) > 1 or len(caps) != 1:
            raise Unsupported("Intensité partagée entre plusieurs plages")
        cap = caps[0]
        if ("brightness" in cap or cap.get("brightnessStart") not in (None, "off", "0%")
                or cap.get("brightnessEnd") not in (None, "bright", "100%")):
            raise Unsupported("Intensité inversée ou discontinue")
        if "ColorIntensity" in types:
            return COLORS.get(cap["color"], "")
        return "" if re.search(r"hue|saturation|color balancing", key, re.I) else "DIM"
    if types <= {"ShutterStrobe", "StrobeSpeed"}:
        return "SHUTTER" if any(q.get("shutterEffect") == "Closed" for q in caps) else "STROBE"
    if types == {"Maintenance"} and key.casefold() in ("fan", "fan control", "fan speed"):
        return "FAN"
    if types == {"ColorTemperature"}:
        hit = re.search(r"\b(CTO|CTB)\b", key, re.I)
        return hit[1].upper() if hit else "CCT"
    if types == {"WheelSlotRotation"}:
        kind, name = wheel(fixture, key, caps)
        if kind == "GOBO" and name in wheels:
            return {"GOBO": "GOBOROT", "GOBO2": "GOBOROT2"}.get(wheels[name], "")
        return ""
    if "WheelSlot" in types and types <= {"WheelSlot", "WheelShake", "WheelRotation", "Effect"}:
        kind, name = wheel(fixture, key, caps)
        return wheels.get(name, kind)
    if types <= {"Iris", "IrisEffect"}:
        return "IRIS"
    if types <= {"Frost", "FrostEffect"}:
        return "FROST"
    if len(types) == 1:
        return ATTRS.get(next(iter(types)), "")
    return ""


def profile(fixture, mode):
    n = width(fixture, mode)
    if not 1 <= n <= 512:
        raise Unsupported("Empreinte hors univers")
    for text in mode["name"], mode.get("shortName", ""):
        if any(int(v) != n for v in re.findall(r"\b(\d+)[ -]?ch(?:annels?)?\b", text, re.I)):
            raise Unsupported("Nombre de canaux contradictoire")
    wanted = fixture.get("helpWanted", "")
    if wanted and re.search(r"order|correct|exist|which leds|same as|channels", wanted, re.I):
        raise Unsupported("Affectations à confirmer dans la fiche OFL")
    parts = sorted(channels(fixture, mode))
    # Allocate wheels before rotations. A rotation can precede its selector.
    wheels = {}
    wheel_counts = Counter()
    physical = []
    for pos, fine, name, variants, switched in parts:
        caps = [q for c in variants for q in capabilities(c)]
        if any(c.get("constant") for c in variants):
            raise Unsupported("Canal constant non verrouillable")
        if any(q.get("helpWanted") and q["type"] in ("Intensity", "ColorIntensity", "Maintenance")
               for q in caps):
            raise Unsupported("Intensité ou service incertain dans la fiche OFL")
        if any(q["type"] == "Maintenance" and q.get("dmxRange", [0])[0] == 0
               and AT_ZERO.search(q.get("comment", "")) for q in caps):
            raise Unsupported("Fonction de service au niveau zéro")
        if any(q["type"] == "WheelSlot" for q in caps):
            kind, link = wheel(fixture, name, caps)
            if kind in ("GOBO", "COLOR") and link not in wheels:
                wheel_counts[kind] += 1
                wheels[link] = {1: kind, 2: kind + "2"}.get(wheel_counts[kind], "")
        physical.append((pos, fine, name, variants, switched, caps))

    planned = [attribute(fixture, row[2], row[5], wheels) for row in physical]
    cmy = {"C", "M", "Y"} <= set(planned) and not profiles.ADDITIVE.intersection(planned)
    table = {}
    aux = []
    reserved = []
    flags = set()
    for (pos, fine, name, variants, switched, caps), attr in zip(physical, planned):
        if not caps or all(q["type"] == "NoFunction" for q in caps):
            if any(ch.get("defaultValue", 0) not in (0, "0%") for ch in variants):
                raise Unsupported("Repos non nul sur un canal réservé")
            reserved.extend((pos,) if fine is None else (pos, fine))
            continue
        if attr in ("C", "M", "Y") and not cmy:
            attr = ""
        if attr in table and (attr in profiles.ADDITIVE or attr == "DIM"):
            raise Unsupported("Plusieurs zones d’intensité ou de couleur")
        if not attr or attr in table:
            if any(c["type"] == "ColorIntensity" for c in caps) and "DIM" not in planned:
                raise Unsupported("Composante hors du gradateur virtuel")
            if len(aux) == 16:
                raise Unsupported("Plus de 16 canaux auxiliaires")
            attr = f"AUX{len(aux)+1}"
            aux.append(f"{attr}={name}")
        table[attr] = (pos,) if fine is None else (pos, fine)
        if switched:
            if {q["type"] for q in caps} == PROGRAM:
                flags.add(f"{attr} vitesse/sensibilité commutée")
            elif any(q["type"] in PROGRAM for q in caps):
                flags.add(f"{attr} vitesse de programme commutée")
            else:
                flags.add("rotation commutée")
        if any(q.get("helpWanted") for q in caps):
            flags.add(f"{attr} à vérifier dans la notice")
        if any("capabilities" in ch for ch in variants):
            flags.add("plages brutes")
        if any(ch.get("defaultValue", 0) not in (0, "0%") for ch in variants):
            flags.add("repos OFL non repris")
        if any("precedence" in ch for ch in variants):
            flags.add("priorités OFL non reprises")
        if any("highlightValue" in ch for ch in variants):
            flags.add("surbrillance OFL non reprise")
        if any(q["type"] == "Maintenance" for q in caps):
            flags.add("service manuel")
        if any(q.get("color") in ("Cold White", "Warm White") for q in caps):
            flags.add("blanc " + ("chaud" if caps[0]["color"] == "Warm White" else "froid"))
    if "DIM" not in table:
        if not profiles.ADDITIVE.intersection(table):
            raise Unsupported("Aucune intensité compatible avec le master")
        flags.add("gradateur virtuel")
    token = ",".join(a + "=" + "+".join(map(str, offsets)) for a, offsets in table.items())
    used = [p for offsets in table.values() for p in offsets]
    if max(used) < n:
        token += f",RESERVED={n}"
    if (profiles.parse(token) != table or profiles.span(token) != n
            or sorted(used + reserved) != list(range(1, n + 1))):
        raise ValueError("Conversion incomplète")
    if reserved:
        flags.add("DMX réservés " + ",".join(map(str, sorted(reserved))))
    if wanted:
        flags.add("fiche OFL à confirmer")
    comment = fixture.get("comment", "")
    if "Only controllable via dimmer pack" in comment:
        flags.add("gradateur externe requis")
    if "PowerDMX" in comment:
        flags.add("PowerDMX 4 broches")
    notes = sorted(flags)
    if aux:
        notes.append(", ".join(aux))
    return token, " · ".join(notes)


def convert(brands, fixtures):
    return project(brands, sorted(fixtures.items()))


def project(brands, rows):
    """Accept an ordered iterator so only one source fixture needs decoding at a time."""
    modes, skipped, credits = [], [], []
    for key, fixture in rows:
        if "redirectTo" in fixture or not light(key, fixture):
            continue
        brand = brands[key.split("/")[0]]["name"].strip()
        model = fixture["name"].strip()
        credits.append((key, tuple(fixture["meta"]["authors"])))
        for mode in fixture["modes"]:
            identity = brand, model, mode["name"].strip()
            try:
                token, notes = profile(fixture, mode)
            except Unsupported as reason:
                skipped.append((*identity, width(fixture, mode), str(reason)))
            else:
                modes.append((*identity, token, notes))
    if len({r[:3] for r in modes + skipped}) != len(modes) + len(skipped):
        raise ValueError("Deux noms de modes identiques")
    return tuple(sorted(modes)), tuple(sorted(skipped)), tuple(credits)
