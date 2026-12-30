"""Bounded GDTF channel reports. The renderer only receives the patch offsets."""
from bisect import bisect_left
from dataclasses import dataclass, replace
import math
import re

if __package__:
    from .gdtf_cells import PixelBlock, gdtf_name, head_roles
    from .profiles import ADDITIVE, parse
else:
    from gdtf_cells import PixelBlock, gdtf_name, head_roles
    from profiles import ADDITIVE, parse


@dataclass(frozen=True, slots=True)
class Condition:
    reference: str
    mode_from: str
    mode_to: str
    bits: int = 0

    @property
    def channel(self):
        return self.reference.split(".", 1)[0]

    @property
    def first(self):
        return dmx_value(self.mode_from, self.bits)

    @property
    def last(self):
        return dmx_value(self.mode_to, self.bits)

    @property
    def caption(self):
        return f"Si {self.reference} · {self.bits} bits · {self.first}–{self.last} inclus"


@dataclass(frozen=True, slots=True)
class Interval:
    first: int
    last: int
    dmx_from: str
    function: str
    function_from: str
    label: str = ""
    wheel: str = ""
    slot: int | None = None
    slot_name: str = ""
    condition: Condition | None = None


@dataclass(frozen=True, slots=True)
class ChannelReport:
    geometry: str
    dmx_break: str
    offsets: tuple[int, ...]
    attribute: str
    target: str
    initial: str
    ranges: tuple[Interval, ...]
    degrees: tuple[float, float] | None = None

    @property
    def bits(self):
        return 8 * len(self.offsets)

    @property
    def node(self):
        return f"{self.geometry}_{self.attribute}"

    @property
    def condition(self):
        return self.ranges[0].condition

    def instance(self, name, number, offsets):
        """Materialize a block whose ModeMaster links were bound within one geometry."""
        parts = self.ranges
        if self.condition and self.geometry != name:
            # Replace only the geometry, keeping the exact node/function suffix.
            reference = name + self.condition.reference[len(self.geometry):]
            parts = tuple(replace(p, condition=replace(p.condition, reference=reference)) for p in parts)
        return replace(self, geometry=name, dmx_break=str(number), offsets=offsets, ranges=parts)

    def locate_index(self, code, master=None):
        if type(code) is not int or not 0 <= code < 1 << self.bits:
            raise ValueError(f"Saisir une valeur DMX entre 0 et {(1 << self.bits) - 1}.")
        start, stop = 0, len(self.ranges)
        if self.condition:
            if type(master) is not int or not 0 <= master < 1 << self.condition.bits:
                raise ValueError(f"Valeur de {self.condition.channel} requise sur {self.condition.bits} bits.")
            # The two sorted partitions are independent. First isolate the
            # active function, then search the channel sets within it.
            start = bisect_left(self.ranges, master, key=lambda p: p.condition.last)
            stop = bisect_left(self.ranges, master + 1, start, key=lambda p: p.condition.first)
        elif master is not None:
            raise ValueError("Canal sans condition.")
        return bisect_left(self.ranges, code, start, stop, key=lambda p: p.last)

    def levels(self, interval):
        """Preimage under the engine's final quantizer, before any other edits."""
        if self.bits == 16:
            return interval.first, interval.last
        return max(0, interval.first * 257 - 128), min(65535, interval.last * 257 + 128)


def dmx_value(text: str, bits: int) -> int:
    """Resolve GDTF DMXValue into a physical byte or word without rounding."""
    if type(bits) is not int or bits not in (8, 16):
        raise ValueError("Résolution DMX attendue de 8 ou 16 bits")
    match = isinstance(text, str) and re.fullmatch(r"([0-9]{1,10})/([1-4])(s?)", text)
    if not match:
        raise ValueError("Valeur DMX attendue sous la forme 0/1, 128/1s ou 32768/2")
    value, size, shift = match.groups()
    value, size = int(value), int(size)
    if value >= 1 << (8 * size):
        raise ValueError(f"Valeur DMX {text} trop grande pour sa résolution")
    if value == 0:
        # Keep zeroes expressed as 0/3 and 0/4 by legacy descriptions.
        return 0
    if size > 2:
        raise ValueError("Valeur DMX non nulle sur plus de deux octets")
    if size * 8 == bits:
        return value
    factor = 256 if shift else 257
    if size == 1:
        return value * factor
    # Source is 16 bits and the channel is 8. Only an exact inverse of
    # mirroring/shifting is accepted, never a silent truncation.
    if value != (value >> 8) * factor:
        raise ValueError(f"Réduction de {text} à 8 bits avec perte de précision")
    return value >> 8


def _clean(node):
    if (node.text or "").strip() or any((child.tail or "").strip() for child in node):
        raise ValueError("Texte inattendu dans une définition de plage ou de roue")


def _physical(node):
    # Check shape only. No inference from physical units, slopes or acceleration.
    for key in ("PhysicalFrom", "PhysicalTo", "Min", "Max", "RealFade", "RealAcceleration"):
        text = node.get(key)
        if text is not None:
            if (len(text) > 64 or not re.fullmatch(
                    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", text)
                    or not math.isfinite(float(text))
                    or (key.startswith("Real") and float(text) < 0)):
                raise ValueError(f"Valeur physique {key} invalide")


def _slots(wheel):
    if (wheel.tag != "Wheel" or set(wheel.attrib) != {"Name"}
            or not 1 <= len(wheel) <= 4096):
        raise ValueError("Roue simple attendue de 1 à 4 096 positions")
    _clean(wheel)
    result = []
    seen = set()
    for slot in wheel:
        if (slot.tag != "Slot" or len(slot)
                or set(slot.attrib) - {"Name", "Color", "Filter", "MediaFileName"}
                or {"Color", "Filter"} <= set(slot.attrib)):
            raise ValueError("Position de roue complexe ou ambiguë")
        _clean(slot)
        label = gdtf_name(slot.get("Name"))
        if label in seen:
            raise ValueError("Nom de position de roue répété")
        seen.add(label)
        result.append(label)
    return tuple(result)


class Wheels:
    """Index wheels once. Use only member names from the ZIP, never read an asset."""

    def __init__(self, fixture, members):
        self._slots = {}
        groups = fixture.findall("Wheels")
        if not groups:
            return
        if len(groups) != 1 or groups[0].attrib:
            raise ValueError("Collection de roues multiple ou inconnue")
        _clean(groups[0])
        for wheel in groups[0]:
            name = gdtf_name(wheel.get("Name"))
            if name in self._slots:
                raise ValueError("Nom de roue répété")
            for node in wheel.iter():
                media = node.get("MediaFileName", "")
                if media and (node.tag != "Slot" or len(media) > 256
                              or not media.strip() or not re.fullmatch(r"[\w -]+", media)
                              or f"wheels/{media}.png" not in members):
                    raise ValueError("Média de roue externe, absent ou nom de ressource ambigu")
            try:
                self._slots[name] = _slots(wheel)
            except ValueError as exc:
                # A mode that never refers to this wheel may still be usable.
                self._slots[name] = str(exc)

    def resolve(self, name):
        slots = self._slots.get(gdtf_name(name))
        if slots is None:
            raise ValueError("Roue GDTF introuvable")
        if isinstance(slots, str):
            raise ValueError(slots)
        return slots


_FUNCTION_FIELDS = {
    "Name", "Attribute", "OriginalAttribute", "DMXFrom", "Default", "PhysicalFrom",
    "PhysicalTo", "RealFade", "RealAcceleration", "Emitter", "Filter", "ColorSpace",
    "Gamut", "Min", "Max", "CustomName", "Wheel", "ModeMaster", "ModeFrom", "ModeTo",
}
_SET_FIELDS = {"Name", "DMXFrom", "WheelSlotIndex", "PhysicalFrom", "PhysicalTo"}


def _intervals(nodes, bits, first, last):
    starts = [dmx_value(node.get("DMXFrom", "0/1"), bits) for node in nodes]
    if starts[0] != first:
        raise ValueError(f"La première plage doit commencer à {first}")
    for index, node in enumerate(nodes):
        start = starts[index]
        end = starts[index + 1] - 1 if index + 1 < len(starts) else last
        if not first <= start <= end <= last:
            raise ValueError("Débuts DMX répétés, décroissants ou hors de la fonction")
        yield node, start, end


def _parts(function, name, wheels, bits, low, high):
    base = function.get("DMXFrom", "0/1")
    wheel = function.get("Wheel")
    slots = wheels.resolve(wheel) if wheel is not None else ()
    if not len(function):
        if slots:
            raise ValueError("Roue sans correspondance de positions")
        yield Interval(low, high, base, name, base)
        return
    for node, start, end in _intervals(function, bits, low, high):
        if (node.tag != "ChannelSet" or len(node) or set(node.attrib) - _SET_FIELDS
                or not (node.get("Name") or "DMXFrom" in node.attrib or "WheelSlotIndex" in node.attrib)):
            raise ValueError("Plage GDTF vide, complexe ou conditionnelle")
        _clean(node)
        _physical(node)
        label = node.get("Name", "")
        if label:
            gdtf_name(label)
        raw = node.get("WheelSlotIndex")
        slot = None
        if slots:
            if (not raw or not re.fullmatch(r"[0-9]{1,9}", raw)
                    or not 1 <= int(raw) <= len(slots)):
                raise ValueError("Position de roue absente ou hors limites")
            slot = int(raw)
        elif raw is not None:
            raise ValueError("Position indiquée sans roue")
        yield Interval(start, end, node.get("DMXFrom", "0/1"), name, base, label,
                       wheel or "", slot, slots[slot - 1] if slot else "")


def declared_angles(fixture):
    """Only explicit, unique axis definitions. Never assume an angular unit."""
    definitions = fixture.findall("AttributeDefinitions")
    if len(definitions) != 1:
        return frozenset()
    groups = definitions[0].findall("Attributes")
    if len(groups) != 1:
        return frozenset()
    names = {}
    for entry in groups[0].findall("Attribute"):
        name = entry.get("Name")
        if name in ("Pan", "Tilt", "Zoom"):
            names[name] = name not in names and entry.get("PhysicalUnit") == "Angle"
    return frozenset(k for k, ok in names.items() if ok)


def _degrees(logical, angles):
    if logical.get("Attribute") not in angles or len(logical) != 1:
        return None
    # All numeric spellings have already been checked by _physical.
    node = logical[0]
    if (len(node) or "PhysicalFrom" not in node.attrib or "PhysicalTo" not in node.attrib
            or {"Wheel", "Emitter", "Filter", "ColorSpace", "Gamut"} & node.attrib.keys()):
        return None
    low, high = float(node.get("PhysicalFrom")), float(node.get("PhysicalTo"))
    if (low == high or float(node.get("Min", low)) != low or float(node.get("Max", high)) != high):
        return None
    return low, high


def _branches(logical, bits):
    maximum = (1 << bits) - 1
    if not any({"ModeMaster", "ModeFrom", "ModeTo"} & f.attrib.keys() for f in logical):
        for function, low, high in _intervals(logical, bits, 0, maximum):
            yield function, low, high, None
        return
    # Each branch owns the complete dependent channel, subdivided by ChannelSet.
    for f in logical:
        if not f.get("ModeMaster") or dmx_value(f.get("DMXFrom", "0/1"), bits):
            raise ValueError("Fonction conditionnelle partielle ou sans maître")
        yield f, 0, maximum, Condition(f.get("ModeMaster"), f.get("ModeFrom", "0/1"),
                                        f.get("ModeTo", "0/1"))


def bind_conditions(reports, *, simple, source=None):
    """Resolve after parsing all channels, including forward references.
    Recheck persisted reports independently of the XML and its original order.
    """
    if not any(part.condition is not None for ch in reports for part in ch.ranges):
        return reports
    if not simple or any(ch.dmx_break != "1" for ch in reports):
        raise ValueError("Fonction conditionnelle réservée aux modes simples")
    return _bind_local(reports, source, simple=True)


def _master_initial(master, raw):
    """Possible starting DMX codes, independently of the dependent's intervals."""
    if raw is None:
        # Catalogs persist the initial function names but no XML defaults.
        # At least one code must activate all the named initial functions.
        initial = [p for p in master.ranges if p.function == master.initial]
        if not initial:
            raise ValueError("Fonction initiale du maître inconnue")
        return initial[0].first, initial[-1].last
    logical = raw[0]
    if len(logical) == 1:
        text = raw.get("Default", logical[0].get("Default", "0/1"))
    else:
        # channel_report already checked the bounds of every supplied Default,
        # unique function names, InitialFunction and any legacy channel default.
        defaults = {fn.get("Name", f"{master.attribute} {number}"): fn.get("Default")
                    for number, fn in enumerate(logical, 1)}
        if None in defaults.values():
            raise ValueError("Un défaut explicite est requis sur chaque fonction du maître")
        text = defaults.get(master.initial)
    value = dmx_value(text, master.bits)
    return value, value


def has_cascade(reports):
    """A physical channel is both a master and a dependent."""
    linked = {c.node for c in reports if c.condition}
    return any(c.condition and c.condition.channel in linked for c in reports)


def _validate_paths(edges):
    """Walk each edge at most once, independent of the order in the XML or catalog."""
    done = set()
    for start in edges:
        path = set()
        node = start
        while node in edges and node not in done:
            if node in path:
                raise ValueError("Cycle entre maîtres de canaux DMX")
            path.add(node)
            node = edges[node]
        done.update(path)


def _bind_local(reports, source, *, simple=False, cascade=False):
    nodes = {ch.node: ch for ch in reports if ch.geometry}
    if len(nodes) != len(reports):
        raise ValueError("Géométrie absente ou canal maître ambigu")
    result = []
    active = {}
    edges = {}
    for ch in reports:
        if not ch.condition:
            if any(p.condition is not None for p in ch.ranges):
                raise ValueError("Fonctions mixtes sur un canal conditionnel")
            result.append(ch)
            continue
        ref = ch.condition.reference
        if not isinstance(ref, str):
            raise ValueError("Référence de maître incorrecte")
        master = nodes.get(ch.condition.channel)
        if (master is None or master is ch
                or ref not in (master.node, f"{master.node}.{master.attribute}.{master.initial}")):
            raise ValueError("Fonction conditionnelle avec maître absent ou ambigu")
        if master.condition:
            # Each branch spans the raw channel. A downstream condition
            # reads those bytes, never the upstream function's name.
            if not (simple or cascade) or ref != master.node:
                raise ValueError("Cascade réservée au canal entier du même bloc, hors commun des têtes répétées")
        elif master.ranges[0].function != master.ranges[-1].function and (not simple or ref != master.node):
            raise ValueError("Maître racine à plusieurs fonctions réservé au canal entier d’un mode simple")
        edges[ch.node] = master.node
        if master.node not in active:
            raw = source[reports.index(master)] if source is not None else None
            active[master.node] = _master_initial(master, raw)
        first, last = active[master.node]
        cursor = 0
        previous = None
        parts = []
        for part in ch.ranges:
            c = part.condition
            if not isinstance(c, Condition) or c.reference != ref:
                raise ValueError("Maître variable ou condition absente")
            if source is not None:
                c = replace(c, bits=master.bits)
            if type(c.bits) is not int or c.bits != master.bits:
                raise ValueError("Résolution du maître incohérente")
            if part.function != previous:
                if part.first != 0 or c.first != cursor or c.last < c.first:
                    raise ValueError("Trou, chevauchement ou ordre incorrect des conditions")
                cursor = c.last + 1
                if part.function == ch.initial:
                    # Shared dependents must agree on at least one common code.
                    first, last = max(c.first, first), min(c.last, last)
                    if first > last:
                        if source is None:
                            raise ValueError("Fonction initiale incompatible avec celle du maître")
                        raise ValueError("Fonction initiale inactive à la valeur par défaut du maître")
                    active[master.node] = first, last
                previous = part.function
            elif parts[-1].condition != c:
                raise ValueError("Condition variable dans la fonction")
            parts.append(replace(part, condition=c) if source is not None else part)
        if cursor != 1 << master.bits or ch.degrees is not None:
            raise ValueError("Couverture incomplète ou angle conditionnel")
        result.append(replace(ch, ranges=tuple(parts)) if source is not None else ch)
    _validate_paths(edges)
    return tuple(result)


def _bind_model(reports, indices, source, *, cascade):
    # XML defaults belong to the original DMXChannels, even for interleaved models.
    channels = tuple(reports[i] for i in indices)
    if len({ch.geometry for ch in channels}) != 1:
        raise ValueError("Plusieurs géométries dans un bloc conditionnel")
    xml = tuple(source[i] for i in indices) if source is not None else None
    return _bind_local(channels, xml, cascade=cascade)


def bind_heads(blocks, reports, *, source=None, templates=None):
    """Resolve the controls of each repeated head independently of the root.

    On reload there is no XML tree. Disjoint attributes identify the template
    of each block. Validate every copy and its placement, not only the first.
    """
    common = not blocks[0].name
    if (len(blocks) < 4+int(common) or len({ch.target for ch in reports}) != len(reports)
            or len({ch.node for ch in reports}) != len(reports)):
        raise ValueError("Têtes M2 incomplètes ou attributs ambigus entre blocs")
    groups, layouts, names = {}, {}, {}
    resolved = list(reports)
    models = ("common", "head", "pixel") if common else ("head", "pixel")
    for role, block in zip(models, blocks[:len(models)], strict=True):
        attrs = parse(block.profile)
        indices = tuple(i for i, ch in enumerate(reports) if ch.target in attrs)
        channels = tuple(reports[i] for i in indices)
        kind = "1" if role == "common" else "Overwrite"
        if (len(indices) != len(attrs) or len({ch.geometry for ch in channels}) != 1
                or any(not ch.geometry or ch.dmx_break != kind for ch in channels)):
            raise ValueError("Géométrie ou break incompatible avec le rôle du bloc")
        name = channels[0].geometry
        if name in names.values() or templates is not None and name != templates[role]:
            raise ValueError("Attribution ambiguë des canaux de tête ou de pixel")
        names[role] = name
        groups[role] = indices
        first = min(min(ch.offsets) for ch in channels)
        shift = 0 if role == "pixel" else first-1
        layouts[role] = {ch.target: tuple(n-shift for n in ch.offsets) for ch in channels}
        if role == "common" and block.offset != first:
            raise ValueError("Décalage des canaux communs incompatible")
        if role == "pixel" and not (ADDITIVE | {"DIM"}).intersection(attrs):
            raise ValueError("Pixel sans couleur additive ni gradateur")
        # Only the optional common above these heads stays single-level.
        # head_roles checks every occurrence and its physical placement.
        bound = _bind_model(reports, indices, source, cascade=role in ("head", "pixel"))
        for i, ch in zip(indices, bound, strict=True):
            resolved[i] = ch
    if sum(map(len, groups.values())) != len(reports):
        raise ValueError("Canaux non affectés aux têtes ou aux pixels")
    head_first = min(min(reports[i].offsets) for i in groups["head"])
    roles = head_roles(blocks, set(names.values()), head_first)
    if any(parse(b.profile) != layouts[k] for b, k in zip(blocks, roles, strict=True)):
        raise ValueError("Profil de tête ou de pixel incompatible avec le modèle")
    return tuple(resolved), tuple(groups[k] for k in roles)


def head_channels(blocks, groups, reports, source, reserve):
    """Expand only after charging the complete set of per-instance ranges."""
    if len({ch.node for ch in reports}) != len(reports):
        raise ValueError("Nom de canal ambigu entre les modèles de tête")
    count = sum(len(reports[i].ranges) for group in groups for i in group)
    reserve(count - sum(len(c.ranges) for c in reports))
    bound, result = {}, []
    for block, indices in zip(blocks, groups, strict=True):
        # head_breaks verifies one local geometry per block and emits
        # PixelBlock for heads and their pixels. The optional M5 common
        # uses the subclass HeadBlock and must remain single-level.
        cascade = type(block) is PixelBlock
        key = indices, cascade
        if key not in bound:
            bound[key] = _bind_model(reports, indices, source, cascade=cascade)
        layout = parse(block.profile)
        for ch in bound[key]:
            offsets = tuple(k+block.offset-1 for k in layout[ch.target])
            result.append(ch.instance(block.name, block.number, offsets))
    if len({ch.node for ch in result}) != len(result):
        raise ValueError("Nom de canal ambigu entre les têtes déployées")
    return tuple(result)


def bind_common(reports, *, source=None):
    """M2 or compact M3–M5. Bind the optional common and the pixel independently."""
    direct = tuple(i for i,ch in enumerate(reports) if ch.dmx_break == "1")
    pixels = tuple(i for i,ch in enumerate(reports) if ch.dmx_break == "Overwrite")
    if not pixels or len(direct)+len(pixels) != len(reports):
        raise ValueError("Commun sur le seul break 1 et pixels Overwrite attendus")
    groups = (direct, pixels) if direct else (pixels,)
    if (len({ch.geometry for ch in reports}) != len(groups)
            or len({ch.node for ch in reports}) != len(reports)):
        raise ValueError("Géométries de tête ou de pixel ambiguës")
    if len({ch.target for ch in reports}) != len(reports):
        raise ValueError("Attribut répété entre tête et pixels")
    if not any(reports[i].target in ADDITIVE or reports[i].target == "DIM" for i in pixels):
        raise ValueError("Pixel sans couleur additive ni gradateur")
    resolved = list(reports)
    for indices in groups:
        bound = _bind_model(reports, indices, source, cascade=True)
        for i, ch in zip(indices, bound, strict=True):
            resolved[i] = ch
    return tuple(resolved), direct, pixels


def channel_report(channel, logical, offsets, target, wheels, reserve, angles=frozenset()):
    """Validate a single physical channel of the already checked logical attribute."""
    if not len(logical):
        raise ValueError("Fonction de canal absente")
    count = sum(max(1, len(function)) for function in logical)
    if count > 4096:
        raise ValueError("Plus de 4 096 plages sur un canal")
    reserve(count)
    _clean(channel)
    _clean(logical)
    bits = len(offsets) * 8
    key = logical.get("Attribute")
    geometry = channel.get("Geometry", "")
    if geometry:
        gdtf_name(geometry)
    link = channel.get("InitialFunction")
    if channel.get("Highlight", "None") != "None":
        dmx_value(channel.get("Highlight"), bits)
    default = dmx_value(channel.get("Default"), bits) if "Default" in channel.attrib else None
    names = set()
    initial = ""
    ranges = []
    for number, (function, low, high, condition) in enumerate(_branches(logical, bits), 1):
        if function.tag != "ChannelFunction" or set(function.attrib) - _FUNCTION_FIELDS:
            raise ValueError("Fonction conditionnelle, courbe ou attribut de fonction inconnu")
        if function.get("Attribute") != key:
            raise ValueError("Attribut de fonction absent ou différent du canal logique")
        _clean(function)
        _physical(function)
        name = gdtf_name(function.get("Name", f"{key} {number}"))
        if name in names:
            raise ValueError("Nom de fonction répété sur le canal")
        names.add(name)
        value = None
        if "Default" in function.attrib:
            value = dmx_value(function.get("Default"), bits)
            if not low <= value <= high:
                raise ValueError("Valeur par défaut hors de la fonction")
        if ((link is None and number == 1)
                or (geometry and link == f"{geometry}_{key}.{key}.{name}")):
            initial = name
            if default is not None and (not low <= default <= high
                                        or value is not None and value != default):
                raise ValueError("Valeur par défaut incompatible avec la fonction initiale")
        for part in _parts(function, name, wheels, bits, low, high):
            ranges.append(replace(part, condition=condition) if condition else part)
    if not initial:
        raise ValueError("Fonction initiale non résolue")
    return ChannelReport(geometry, channel.get("DMXBreak", "1"), offsets, key, target,
                         initial, tuple(ranges), None if ranges[0].condition else _degrees(logical, angles))
