"""Convertisseur de définitions QXF en modes de patch simples GrandFA.

Seules les affectations DMX sont prises en compte. Aucune ressource, macro,
image ou commande du fichier source n'est chargée. Compatibilité de format
documentée dans resources/schemas/fixture.xsd du projet QLC+.
"""
from dataclasses import dataclass
from collections import Counter
import re
import unicodedata
import xml.etree.ElementTree as ET

if __package__:
    from . import profiles
    from .fixture_ofl_projection import HAZARD, AT_ZERO
else:
    import profiles
    from fixture_ofl_projection import HAZARD, AT_ZERO


@dataclass(frozen=True)
class Mode:
    name: str
    width: int
    token: str
    detail: str
    cells: int = 1
    common: str = ""
    tail: str = ""


@dataclass(frozen=True)
class Definition:
    make: str
    model: str
    author: str
    modes: tuple[Mode, ...]
    skipped: tuple[tuple[str, str], ...]
    strips: tuple[Mode, ...] = ()


TYPES = {"Moving Head", "Scanner", "Color Changer", "Colour Changer",
         "Strobe", "LED Bar (Pixels)", "LED Bar (Beams)", "Flower", "Effect"}
# QLC+ range aussi de vrais projecteurs monochromes parmi les gradateurs.
# Ces références sont identifiées comme projecteurs dans les fiches constructeur.
SPOTS = {("cameo", "f2tpo"), ("cameo", "p2t"), ("showtec", "actfresnel150ww")}
EXCLUDE = re.compile(r"laser|sparkular|pyro|flame|co2(?:jet|\b)|confetti|"
                     r"\b(?:flames?|winch|hoist|relays?|powerpack|dimmer pack|"
                     r"pump|fog(?:ger)?|mist|smoke|haze[r]?|bubbles?|fan heater|"
                     r"squib|fire|blinder relay|fountain|snow|fireworks?)\b", re.I)
ZERO = re.compile(r"\breset|lamp\s*(?:on|off)|\bignit|\btest\s*(?:mode|program)|"
                  r"\bauto(?:matic)?\s*(?:play|mode|program|run)|sound\s*(?:mode|active)", re.I)
COLORS = dict(Red="R", Green="G", Blue="B", White="W", Amber="A", UV="UV",
              Lime="LIME", Magenta="M", Cyan="C", Yellow="Y")
PRESETS = {
    **{"Intensity" + name: attr for name, attr in COLORS.items()},
    # Une composante HSI/HSV n'est pas un émetteur RGB. Garder l'identité
    # jusqu'au contrôle du bloc complet et à l'appariement des octets fins.
    "IntensityHue": "_HUE", "IntensitySaturation": "_SAT",
    "IntensityValue": "_VALUE", "IntensityIndigo": "_INDIGO",
    "IntensityMasterDimmer": "DIM", "IntensityDimmer": "DIM",
    "PositionPan": "PAN", "PositionTilt": "TILT",
    "SpeedPanTiltFastSlow": "SPEED", "SpeedPanTiltSlowFast": "SPEED",
    "SpeedPanFastSlow": "PANSPEED", "SpeedPanSlowFast": "PANSPEED",
    "SpeedTiltFastSlow": "TILTSPEED", "SpeedTiltSlowFast": "TILTSPEED",
    "ColorCTOMixer": "CTO", "ColorCTBMixer": "CTB", "ColorCTCMixer": "CCT",
    "ColorWheel": "COLOR", "ColorMacro": "COLOR",
    "GoboWheel": "GOBO", "GoboIndex": "GOBOROT",
    "ShutterStrobeSlowFast": "STROBE", "ShutterStrobeFastSlow": "STROBE",
    "ShutterIrisMinToMax": "IRIS", "ShutterIrisMaxToMin": "IRIS",
    "ShutterIris": "IRIS", "BeamFocus": "FOCUS",
    "BeamFocusNearFar": "FOCUS", "BeamFocusFarNear": "FOCUS",
    "BeamZoomSmallBig": "ZOOM", "BeamZoomBigSmall": "ZOOM", "BeamZoom": "ZOOM",
    "PrismRotationSlowFast": "PRISMROT", "PrismRotationFastSlow": "PRISMROT",
    "NoFunction": "-",
}
ATTRS = [
    (r"\b(?:pan\s*[/+& -]?\s*tilt|p/?t)\b.*(?:speed|time)|speed.*pan.*tilt", "SPEED"),
    (r"\bpan speed\b", "PANSPEED"), (r"\btilt speed\b", "TILTSPEED"),
    (r"^(?:position )?pan(?: position)?$", "PAN"),
    (r"^(?:position )?tilt(?: position)?$", "TILT"),
    (r"^cct\b|^(?:colou?r )?temp(?:erature)?\b", "CCT"),
    (r"^cto\b", "CTO"), (r"^ctb\b", "CTB"),
    (r"gobo.*(?:rotation|rotate|index)|(?:rotation|index).*gobo", "GOBOROT"),
    (r"^(?:static |rotating )?gobos?(?: wheel)?(?: ?[12])?$", "GOBO"),
    (r"\bprism.*(?:rotation|rotate)|rotation.*prism", "PRISMROT"),
    (r"\bprism\b", "PRISM"), (r"^zoom\b", "ZOOM"), (r"^focus\b", "FOCUS"),
    (r"^frost\b", "FROST"), (r"^iris\b", "IRIS"),
    (r"^shutter", "SHUTTER"), (r"^(?:master |led )?strob", "STROBE"),
    (r"^colou?rs?(?: wheel| preset| macros?)?(?: ?[12])?$", "COLOR"),
    (r"^fan(?: speed)?$", "FAN"), (r"^(?:control|maintenance|reset)\b", "CONTROL"),
]
FINE = re.compile(r"\b(?:fine|lsb|low byte|16bit fine)\b", re.I)
DIMMER = re.compile(r"^(?:(?:main|master|global|general|total|led|lamp|overall)\s*)?"
                     r"(?:dimmer|dim|intensity|brightness|dimming|master)"
                     r"(?:\s*(?:master|coarse|0.?100%|led))?$", re.I)


def clean(value, limit=192):
    text = " ".join((value or "").split())
    if not text or not text.isprintable() or len(text.encode()) > limit:
        raise ValueError("Libellé absent ou hors limite")
    return text


def identity(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if c.isalnum())


def parse(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 1_500_000:
        raise ValueError("Taille QXF invalide")
    text = raw.decode("utf-8-sig")
    text = re.sub(r"<!DOCTYPE\s+FixtureDefinition\s*>", "", text, count=1)
    if "\0" in text or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I):
        raise ValueError("Déclaration XML externe ou ambiguë")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ValueError("Définition XML illisible") from None
    ns = "{http://www.qlcplus.org/FixtureDefinition}"
    if root.tag not in ("FixtureDefinition", ns + "FixtureDefinition"):
        raise ValueError("Type de fichier inconnu")
    for i, element in enumerate(root.iter()):
        if i >= 20000 or element.tag.startswith("{") and not element.tag.startswith(ns):
            raise ValueError("Structure XML inattendue")
        element.tag = element.tag.removeprefix(ns)
    return root


def role(node):
    label = clean(node.get("Name"))
    preset = node.get("Preset", "")
    group = node.findtext("Group", "")
    color = node.findtext("Colour", "")
    caps = node.findall("Capability")
    if (node.find(".//Alias") is not None or preset == "Alias"
            or node.find("Capability[@Preset='Alias']") is not None):
        raise ValueError("Canal commuté")
    if node.find("Group") is not None and node.find("Group").get("Byte", "0") not in ("0", "1"):
        raise ValueError("Résolution non reconnue")
    if (EXCLUDE.search(label) or EXCLUDE.search(preset) or HAZARD.search(label)
            or any(child.tag not in {"Group", "Colour", "Capability"} for child in node)):
        raise ValueError("Fonction étrangère ou non prise en charge")
    default = node.get("Default", "0")
    if not re.fullmatch(r"\d{1,3}", default) or int(default) > 255:
        raise ValueError("Niveau initial incorrect")
    if len(node.findall("Group")) > 1 or len(node.findall("Colour")) > 1:
        raise ValueError("Fonction hors éclairage")
    names_at_zero = []
    for cap in caps:
        lo, hi = cap.get("Min", ""), cap.get("Max", "")
        if not lo.isdecimal() or not hi.isdecimal() or not 0 <= int(lo) <= int(hi) <= 255:
            raise ValueError("Plage DMX illisible")
        description = (cap.get("Preset", "")+" "+(cap.text or "")).strip()
        if EXCLUDE.search(description):
            raise ValueError("Fonction hors éclairage")
        if int(lo) == 0:
            names_at_zero.append(description)
    if (any(AT_ZERO.search(s) or ZERO.search(s) for s in names_at_zero)
            or ZERO.search(preset)):
        raise ValueError("Service ou automatisme au zéro")
    if (group == "Maintenance" or ZERO.search(label)) and not names_at_zero:
        raise ValueError("Repos du canal de service non documenté")
    fine = (preset.endswith("Fine") or node.find("Group[@Byte='1']") is not None
            or bool(FINE.search(label)))
    key = FINE.sub("", label).strip(" -_()").lower()
    attr = PRESETS.get(preset.removesuffix("Fine"))
    if preset.startswith("Intensity") and attr is None:
        raise ValueError("Espace colorimétrique non représentable")
    if attr is None and group in ("Pan", "Tilt"):
        attr = group.upper()
    if attr is None and group == "Intensity":
        attr = COLORS.get(color)
        if attr is None and color in ("", "Generic"):
            attr = COLORS.get(key.title())
        if attr is None and color in ("", "Generic") and DIMMER.fullmatch(key):
            attr = "DIM"
    if attr is None and group == "Maintenance":
        attr = "CONTROL"
    if attr is None and group == "Nothing" and re.fullmatch(r"(?:empty|unused|reserved|no function|nothing)", key):
        attr = "-"
    if attr is None:
        attr = next((a for pat,a in ATTRS if re.search(pat,key)), "")
    if attr == "-" and (int(default) or any(cap.get("Preset", "NoFunction") != "NoFunction" for cap in caps)):
        raise ValueError("Repos du canal réservé non représentable")
    if not attr and (group == "Intensity" or preset.startswith("Intensity")):
        raise ValueError("Intensité non résolue")
    return attr, fine, label, preset


def _slots(mode, definitions):
    # Seuls les enfants directs sont des positions. Head contient des références.
    slots = {}
    for ref in mode.findall("Channel"):
        number = ref.get("Number", "")
        if not re.fullmatch(r"[0-9]{1,3}", number):
            raise ValueError("Adresse de canal illisible")
        pos = int(number) + 1
        if pos > 512 or pos in slots:
            raise ValueError("Adresse répétée ou hors univers")
        key = clean(ref.text)
        if key not in definitions:
            raise ValueError("Canal sans définition")
        slots[pos] = definitions[key]
    if not slots or sorted(slots) != list(range(1, len(slots)+1)):
        raise ValueError("Canaux manquants ou non consécutifs")
    for head in mode.findall("Head"):
        for ref in head.findall("Channel"):
            n = (ref.text or "").strip()
            if not re.fullmatch(r"[0-9]{1,3}", n) or int(n)+1 not in slots:
                raise ValueError("Référence de tête inconnue")
    return slots


def _pairs(rows):
    """Résolution forte et fine par sémantique, jamais par simple proximité."""
    fine = {}
    for pos, (attr, low, label, _) in rows.items():
        if not low:
            continue
        if not attr or attr == "-":
            raise ValueError("Octet fin non identifié")
        matches = [i for i, (a, f, _, _) in rows.items() if a == attr and not f]
        if len(matches) > 1:
            name = identity(FINE.sub("", label))
            matches = [i for i in matches if identity(rows[i][2]) == name]
        if len(matches) != 1 or matches[0] in fine:
            raise ValueError("Octet fin isolé ou ambigu")
        fine[matches[0]] = pos
    return fine


def _segment(rows, pos, size):
    """DMX numéroté à partir de 1 dans le segment. Les têtes QXF partent de 0."""
    return {i: rows[pos+i] for i in range(1, size+1)}


def _sides(rows, label):
    """Bloc commun séparé. Aucune composante d'une cellule ne peut en sortir."""
    if not rows:
        return "", []
    counts = Counter(a for a, low, _, _ in rows.values() if not low)
    if counts["DIM"] > 1 or any(counts[k] > 1 for k in profiles.ADDITIVE):
        raise ValueError("Canaux communs à décomposer")
    token, notes, reserved = _flat(rows, counts, shared=True)
    if reserved:
        notes.append("réservés " + ", ".join(map(str, reserved)))
    return token, [f"{label} {s}" for s in notes]


def _strip(mode, rows, name):
    """Isoler une seule série contiguë de pixels, y compris en 16 bits.

    Une tête déclarée doit couvrir exactement sa cellule. Sans têtes, on exige
    la répétition exacte d'un bloc de plusieurs composantes identifiables.
    Un octet fin ou une couleur ne peut pas fuir vers le bloc voisin.
    """
    heads = sorted(tuple(sorted(int(c.text) for c in head.findall("Channel")))
                   for head in mode.findall("Head"))
    if not all(heads):
        raise ValueError("Tête sans adresse")
    levels = profiles.ADDITIVE | {"DIM"}
    if heads:
        start, size, count = heads[0][0], len(heads[0]), len(heads)
        if count < 2 or start + count*size > len(rows):
            raise ValueError("Nombre ou étendue des têtes incohérents")
        for n, head in enumerate(heads):
            i = start + size*n
            if head != tuple(range(i, i+size)):
                raise ValueError("Découpage des têtes incompatible avec l’ordre DMX")
    else:
        counts = Counter(a for a, low, _, _ in rows.values() if a in levels and not low)
        repeated = {a for a, n in counts.items() if n > 1}
        if len(repeated) < 2 or len({counts[a] for a in repeated}) != 1:
            raise ValueError("Gradateurs multiples ou nombre de composantes ambigu")
        positions = [pos-1 for pos, row in rows.items() if row[0] in repeated]
        start, count = positions[0], max(counts.values())
        size, extra = divmod(positions[-1]+1-start, count)
        if extra:
            raise ValueError("Gradateurs ou pixels indépendants à décomposer")
    end = start + count*size
    first = _segment(rows, start, size)
    attrs = [(a, low) for a, low, _, _ in first.values()]
    coarse = Counter(a for a, low in attrs if not low)
    if (not coarse or not set(coarse) <= levels or max(coarse.values()) != 1
            or not heads and len(coarse) < 2):
        raise ValueError("Fonctions de cellule non représentables")
    for n in range(count):
        part = _segment(rows, start + size*n, size)
        if [(a, low) for a, low, _, _ in part.values()] != attrs:
            raise ValueError("Gradateurs ou pixels indépendants à décomposer")
        for hi, lo in _pairs(part).items():
            # Rejeter par exemple « Red 2 fine » dans la cellule « Red 1 ».
            numbers = [re.findall(r"\d+", FINE.sub("", part[pos][2])) for pos in (hi, lo)]
            if numbers[0] != numbers[1]:
                raise ValueError("Octet fin d'une autre cellule")
    token, _, _ = _flat(first, coarse)
    common, prefix = _sides(_segment(rows, 0, start), "début")
    tail, suffix = _sides(_segment(rows, end, len(rows)-end), "fin")
    if (profiles.span(token)*count + sum(profiles.span(s) for s in (common, tail) if s)
            != len(rows)):
        raise ValueError("Largeur des cellules incohérente")
    heads_note = f"{count+bool(common)+bool(tail)} FID consécutifs par appareil"
    notes = [heads_note, f"{size} canaux par cellule"]
    if common:
        notes.extend([f"Premier FID commun ({common})", *prefix])
    if tail:
        notes.extend([f"Dernier FID commun ({tail})", *suffix])
    detail = clean(" · ".join(notes), 1024)
    return Mode(clean(f"{name} · {count} cellules"), len(rows), token, detail, count, common, tail)


def _convert(mode, definitions, name, cache):
    slots = _slots(mode, definitions)
    width = len(slots)
    for n in re.findall(r"\b(\d+)[ -]?(?:ch(?:annel)?s?|canaux)\b", name, re.I):
        if int(n) != width:
            raise ValueError("Largeur annoncée différente du nombre de canaux")
    rows = {}
    for pos in sorted(slots):
        node = slots[pos]
        if node not in cache:
            cache[node] = role(node)
        rows[pos] = cache[node]
    counts = Counter(a for a, f, _, _ in rows.values() if not f)
    levels = profiles.ADDITIVE | {"DIM"}
    if any(counts[k] > 1 for k in levels):
        if any(int(n.get("Default", "0")) for n in slots.values()):
            raise ValueError("Valeurs de repos multiples")
        return _strip(mode, rows, name)
    token, aux, reserved = _flat(rows, counts)
    notes = ["QXF · plages brutes"]
    if not (counts["DIM"] or counts["_VALUE"]):
        notes.append("gradateur virtuel")
    if reserved:
        notes.append("réservés " + ", ".join(map(str, reserved)))
    if any(int(n.get("Default", "0")) for n in slots.values()):
        notes.append("valeurs par défaut non reprises")
    notes.extend(aux)
    detail = clean(" · ".join(notes), 1024)
    if not re.search(r"\b\d+[ -]?ch(?:annel)?s?\b", name, re.I):
        name = f"{name} · {width} CH"
    return Mode(clean(name), width, token, detail)


def _flat(rows, counts, *, shared=False):
    """Un bloc simple ou le contrôleur commun, en adresses locales de 1 à N."""
    width = len(rows)
    levels = profiles.ADDITIVE | {"DIM"}
    cmy = all(counts[k] == 1 for k in "CMY") and not profiles.ADDITIVE.intersection(counts)
    fine = _pairs(rows)
    if counts["_HUE"] or counts["_SAT"] or counts["_VALUE"]:
        if (counts["_HUE"] != 1 or counts["_SAT"] != 1
                or counts["DIM"] + counts["_VALUE"] != 1):
            raise ValueError("Triplet HSI ou HSV incomplet ou ambigu")
    if counts["_INDIGO"] and (counts["_INDIGO"] != 1 or counts["DIM"] != 1):
        raise ValueError("Indigo sans gradateur unique")
    if counts["_VALUE"]:
        counts = counts.copy()
        counts["DIM"] = 1
    if not shared and not levels.intersection(counts):
        raise ValueError("Pas de gradateur ou de mélange additif pilotable")
    if not counts["DIM"] and any(counts[k] for k in "CMY"):
        raise ValueError("Composantes non liées au gradateur virtuel")
    mapping, aux, reserved = {}, [], []
    for pos, (attr, low, label, _) in rows.items():
        if low:
            continue
        if attr == "_VALUE":
            attr = "DIM"
        elif attr in ("_HUE", "_SAT", "_INDIGO"):
            label = {"_HUE": "teinte", "_SAT": "saturation", "_INDIGO": "indigo"}[attr]
            attr = ""
        if attr == "-":
            reserved.append(pos)
            continue
        if attr in ("C", "M", "Y") and not cmy:
            attr = ""
        if attr in mapping and attr in ("PAN", "TILT"):
            raise ValueError("Axes multiples à décomposer")
        if attr in mapping and attr in ("GOBO", "COLOR", "GOBOROT"):
            attr += "2"
        if not attr or attr in mapping:
            if len(aux) == 16:
                raise ValueError("Plus de seize auxiliaires")
            if re.search(r"\b(?:dimmer|intensity|brightness|red|green|blue|amber|white|uv|lime)\b",
                         label, re.I) and not re.search(r"curve|speed|macro|mode|balance|temp", label, re.I):
                raise ValueError("Émetteur ou intensité sans correspondance")
            attr = "AUX" + str(len(aux)+1)
            aux.append(f"{attr}={label}")
        mapping[attr] = (pos, fine[pos]) if pos in fine else (pos,)
    token = ",".join(k+"="+"+".join(map(str, pair)) for k, pair in mapping.items())
    used = [p for pair in mapping.values() for p in pair]
    if not used:
        raise ValueError("Bloc entièrement réservé")
    if max(used) < width:
        token += f",RESERVED={width}"
    if (profiles.span(token) != width or profiles.parse(token) != mapping
            or sorted(used + reserved) != list(range(1, width+1))):
        raise ValueError("Plan de canaux incomplet")
    return token, aux, reserved


def read(raw):
    """Lire des octets locaux en mémoire. Les modes refusés gardent leur motif."""
    root = parse(raw)
    if any(len(root.findall(tag)) != 1 for tag in ("Manufacturer", "Model", "Type")):
        raise ValueError("Identité du projecteur incomplète ou ambiguë")
    make, model, kind = (clean(root.findtext(k)) for k in ("Manufacturer", "Model", "Type"))
    if not identity(make) or not identity(model):
        raise ValueError("Nom de modèle ou marque illisible")
    spot = kind == "Dimmer" and (identity(make), identity(model)) in SPOTS
    if (kind not in TYPES and not spot) or HAZARD.search(model) or EXCLUDE.search(model):
        raise ValueError("Type de projecteur non pris en charge")
    author = " ".join((root.findtext("Creator/Author") or "").split())
    if not author.isprintable() or len(author.encode()) > 300:
        author = ""
    definitions = {}
    for node in root.findall("Channel"):
        label = clean(node.get("Name"))
        if label in definitions and ET.tostring(node).strip() != ET.tostring(definitions[label]).strip():
            raise ValueError("Noms de canaux en double")
        definitions[label] = node
    modes = root.findall("Mode")
    if not 1 <= len(modes) <= 128 or len(definitions) > 2048:
        raise ValueError("Nombre de modes ou de canaux invalide")
    # Les noms « 4*-Channel » et « 4-Channel » désignent parfois deux modes
    # distincts. Le moteur de recherche ignore les signes de ponctuation.
    labels = [clean(clean(item.get("Name")).replace("*", " variante étoile ")) for item in modes]
    if len(set(map(identity, labels))) != len(modes):
        raise ValueError("Noms de modes en double")
    converted, skipped, strips, cache = [], [], [], {}
    for mode, label in zip(modes, labels):
        try:
            if not identity(label) or HAZARD.search(label) or EXCLUDE.search(label):
                raise ValueError("Mode non représentable")
            item = _convert(mode, definitions, label, cache)
        except ValueError as exc:
            skipped.append((label, str(exc)))
        else:
            (strips if item.cells > 1 else converted).append(item)
    if len({identity(m.name) for m in converted + strips}) != len(converted) + len(strips):
        raise ValueError("Noms de modes convertis en double")
    return Definition(make, model, author, tuple(converted), tuple(skipped), tuple(strips))
