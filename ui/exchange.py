"""Lecture hors ligne des personnalités et du patch, sans extraction sur disque."""
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib

if __package__:
    from .profiles import ADDITIVE, BUILTINS, parse, span
    from .gdtf_ranges import ChannelReport, Wheels, has_cascade, bind_common, bind_conditions, bind_heads, channel_report, declared_angles, head_channels
    from .gdtf_cells import (Block, Cell, DmxBreak, HeadBlock, PixelBlock, PixelBreak, Geometries, IDENTITY, Matrix, Vector,
                             _checked_matrix, _compose, check_common_modules, gdtf_name)
else:
    from profiles import ADDITIVE, BUILTINS, parse, span
    from gdtf_ranges import ChannelReport, Wheels, has_cascade, bind_common, bind_conditions, bind_heads, channel_report, declared_angles, head_channels
    from gdtf_cells import (Block, Cell, DmxBreak, HeadBlock, PixelBlock, PixelBreak, Geometries, IDENTITY, Matrix, Vector,
                            _checked_matrix, _compose, check_common_modules, gdtf_name)


MB = 1024 * 1024
# DIN SPEC 15800:2022-02, Annex A. First name for each attribute is also
# used when building our own generic fixture definitions.
GDTF_ATTRIBUTES = {
    "Dimmer": "DIM", "Pan": "PAN", "Tilt": "TILT",
    "ColorAdd_R": "R", "ColorAdd_G": "G", "ColorAdd_B": "B", "ColorAdd_W": "W",
    "ColorAdd_RY": "A", "ColorAdd_GY": "LIME", "ColorAdd_UV": "UV",
    "ColorSub_C": "C", "ColorSub_M": "M", "ColorSub_Y": "Y",
    "CTO": "CTO", "CTB": "CTB", "Zoom": "ZOOM", "Focus1": "FOCUS",
    "Iris": "IRIS", "Frost1": "FROST", "Gobo1": "GOBO", "Gobo2": "GOBO2",
    "Gobo1PosRotate": "GOBOROT", "Gobo2PosRotate": "GOBOROT2",
    "Color1": "COLOR", "Color2": "COLOR2", "Prism1": "PRISM",
    "Prism1PosRotate": "PRISMROT", "Shutter1": "SHUTTER",
    "Shutter1Strobe": "STROBE", "StrobeFrequency": "STROBE",
    "GlobalMSpeed": "SPEED", "Fans": "FAN", "Control1": "CONTROL",
}


@dataclass(frozen=True)
class Container:
    kind: str
    name: str
    uuid: str
    matrix_source: Matrix


@dataclass(frozen=True)
class Fixture:
    """One patch entry. Basis vectors u, v, w precede the origin in both matrices."""
    ident: int
    universe: int
    address: int
    profile: str
    name: str = ""
    uuid: str = ""
    mode: str = ""
    source: str = ""
    layer: str = ""
    groups: tuple[str, ...] = ()
    matrix_m: Matrix = IDENTITY
    matrix_source: Matrix = IDENTITY
    parents: tuple[Container, ...] = ()
    original_id: str = ""
    original_numeric_id: str = ""
    unit_number: str = ""
    cell: Cell | None = None
    dmx_break: DmxBreak | PixelBreak | None = None

    @property
    def position_m(self) -> Vector:
        return self.matrix_m[3]

    @property
    def command(self) -> str:
        return f"PATCH {self.ident} {self.universe} {self.address} {self.profile}"


@dataclass(frozen=True)
class FocusPoint:
    """Cible de lecture. Son repère est indépendant de celui de l'appareil."""
    uuid: str
    name: str
    parents: tuple[Container, ...]
    matrix_source: Matrix
    matrix_m: Matrix

    @property
    def position_m(self) -> Vector:
        return self.matrix_m[3]


@dataclass(frozen=True)
class ModeReport:
    mode: str
    profile: str
    error: str = ""
    fixture: Fixture | None = None
    name: str = ""
    blocks: tuple[Block, ...] = ()
    channels: tuple[ChannelReport, ...] = ()
    # Consultative only. Fixture and the show transfer keep their former contract.
    focus: FocusPoint | None = None
    focus_warning: str = ""
    multi: bool = False
    addresses: tuple[tuple[int, int], ...] = ()  # GDTF order, supplied by MVR
    reference_breaks: bool = False
    pixel_spans: tuple[int, ...] = ()  # M4/M5, in departure order

    # Keep the source templates separate from the effective preview offsets.
    common_template: tuple[ChannelReport, ...] = ()
    repeated_heads: bool = False  # M4/M5 with fully resolved per-ID reports.
    pixel_template: tuple[ChannelReport, ...] = ()  # M3/M4 without common controls.

    # Optional hint bound to the complete, immutable generic MVR report.
    projection: tuple[str, "ModeReport"] | None = None

    @property
    def pixel_layout(self):
        if not self.pixel_template:
            return ""
        return "M4Pixels" if self.pixel_spans else "M3Pixels"

    @property
    def departures(self):
        if not self.multi:
            return 1
        return len(self.pixel_spans) or len(self.blocks)


def _archive(data):
    # Limit the central directory before creating ZipInfo objects. Reject ZIP64
    # and multi-disk files in this small patch-only reader.
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    if end < 0 or end + 22 > len(data):
        raise ValueError("Fin de ZIP absente")
    disk, origin, n, total, size, offset, comment = struct.unpack_from("<4H2IH", data, end+4)
    if (disk or origin or n != total or not 1 <= total <= 2048 or size > MB
            or offset+size != end or end+22+comment != len(data)):
        raise ValueError("Structure ZIP ou nombre de fichiers hors limites")
    archive = zipfile.ZipFile(BytesIO(data))
    entries = archive.infolist()
    if len(entries) != total or len({e.filename for e in entries}) != total:
        raise ValueError("Index ZIP incohérent ou entrée dupliquée")
    for item in entries:
        # No extraction. Still refuse aliases, traversal and absolute paths
        # anywhere in the container, including assets we do not load.
        path = item.filename.removesuffix("/")
        if (item.orig_filename != item.filename or item.flag_bits & 1
                or (item.create_system == 3 and (item.external_attr >> 16) & 0o170000 == 0o120000)
                or "\\" in path or ":" in path or not path.isprintable()
                or any(part in ("", ".", "..") for part in path.split("/"))):
            raise ValueError("Nom de fichier ambigu ou archive chiffrée")
    return archive


class _Reader:
    def __init__(self):
        self.left = 48 * MB
        self.blocks_left = 32768  # includes unused GDTF modes in nested archives
        self.references_left = 131072  # also charge modules with no direct DMX channels
        self.ranges_left = 65536

    def reserve_ranges(self, count):
        if count > self.ranges_left:
            raise ValueError("Plus de 65 536 plages dans les types GDTF")
        self.ranges_left -= count

    def reserve_blocks(self, count, references=0):
        # Charge attempts before allocating. Invalid modes must not turn a
        # short template into unbounded repeated layout work.
        if count > self.blocks_left:
            raise ValueError("Plus de 32 768 blocs de cellules dans les types GDTF")
        if references > self.references_left:
            raise ValueError("Plus de 131 072 instances de références dans les types GDTF")
        self.blocks_left -= count
        self.references_left -= references

    def read(self, archive, name, limit):
        if name not in archive.NameToInfo:
            raise ValueError(f"Fichier absent de l’archive · {name}")
        item = archive.getinfo(name)
        if (item.file_size > min(limit, self.left)
                or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
            raise ValueError("Taille ou compression non prise en charge")
        with archive.open(item) as stream:
            data = stream.read(item.file_size + 1)
        if len(data) != item.file_size:
            raise ValueError("Contenu ZIP tronqué")
        self.left -= len(data)
        return data

    def xml(self, archive, name):
        return self.parse_xml(self.read(archive, name, 4*MB))

    @staticmethod
    def parse_xml(raw):
        data = raw.decode("utf-8-sig")
        if "\0" in data or "<!DOCTYPE" in data or "<!ENTITY" in data:
            raise ValueError("Déclaration XML interdite")
        root = None
        depth = count = 0
        for action, node in ET.iterparse(BytesIO(data.encode()), events=("start", "end")):
            if action == "start":
                if root is None:
                    root = node
                depth += 1
                count += 1
                if depth > 64 or count > 50000:
                    raise ValueError("XML trop profond ou trop volumineux")
            else:
                depth -= 1
        return root


def _one(element, tag):
    children = element.findall(tag)
    if len(children) != 1:
        raise ValueError(f"{tag} absent ou multiple")
    return children[0]


def _number(value, maximum):
    if not re.fullmatch(r"[0-9]{1,9}", value) or not 1 <= int(value) <= maximum:
        raise ValueError("Valeur numérique hors plage")
    return int(value)


def _name(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 256 or not text.isprintable():
        raise ValueError("Nom manquant ou invalide")
    return text


def _canonical(channels):
    ordered = sorted(channels.items(), key=lambda entry: min(entry[1]))
    token = ",".join(f"{key}=" + "+".join(map(str, offsets)) for key, offsets in ordered)
    layout = parse(token)  # Shared checks for overlaps, length, names and DMX range.
    return next((key for key in BUILTINS if parse(key) == layout), token)


def _channels(mode, wheels, reserve, angles=frozenset()):
    if mode.find(".//Relation") is not None or mode.find(".//FTMacro") is not None:
        raise ValueError("relations ou macros entre canaux")
    channels = []
    reports = []
    for channel in _one(mode, "DMXChannels"):
        kind = channel.get("DMXBreak", "1")
        if kind != "Overwrite" and not re.fullmatch(r"[1-9]|[12][0-9]|3[0-2]", kind):
            raise ValueError("DMXBreak GDTF de 1 à 32 ou Overwrite attendu")
        if (channel.tag != "DMXChannel"
                or len(channel) != 1 or set(channel.attrib) - {
                    "DMXBreak", "Offset", "InitialFunction", "Geometry", "Highlight", "Default"}):
            raise ValueError("canal multiple ou inconnu")
        logical = _one(channel, "LogicalChannel")
        key = _name(logical.get("Attribute"))
        attr = GDTF_ATTRIBUTES.get(key)
        if not attr:
            raise ValueError(f"attribut GDTF inconnu {key}")
        if (logical.get("Snap", "No") not in ("No", "Off")
                or set(logical.attrib) - {"Attribute", "Snap", "Master", "MibFade", "DMXChangeTimeLimit"}):
            raise ValueError("canal logique non pris en charge")
        master = logical.get("Master", "None")
        if (master != "None" and not (attr == "DIM" and master == "Grand")
                or any(not re.fullmatch(r"[+-]?(?:0+(?:\.0*)?|\.0+)(?:[Ee][+-]?[0-9]+)?",
                                        logical.get(k, "0")) for k in ("MibFade", "DMXChangeTimeLimit"))):
            raise ValueError("master ou temps de transition spécifique")
        offsets = channel.get("Offset", "None").split(",")
        if len(offsets) > 2:
            raise ValueError("plus de 16 bits")
        physical = tuple(_number(x.strip(), 512) for x in offsets)
        try:
            reports.append(channel_report(channel, logical, physical, attr, wheels, reserve, angles))
        except ValueError as err:
            raise ValueError(f"{key} · {err}") from err
        channels.append((channel.get("Geometry"), kind, attr, physical))
        if len(channels) > 512:
            raise ValueError("Plus de 512 canaux DMX")
    if len(mode.findall(".//DMXChannel")) != len(channels):
        raise ValueError("Canal DMX en dehors du plan du mode")
    return channels, tuple(reports)


def _profile(channels):
    layout = {}
    for _, kind, attr, offsets in channels:
        if kind != "1" or attr in layout:
            raise ValueError("attribut répété ou break sans référence")
        layout[attr] = offsets
    return _canonical(layout)


def _special_attributes(fixture):
    names, special = set(), set()
    for node in fixture.iterfind("AttributeDefinitions/Attributes/Attribute"):
        name = node.get("Name")
        if (name in names or len(node) or node.get("PhysicalUnit", "None") != "None"
                or set(node.attrib) - {"Name", "Pretty", "Feature", "PhysicalUnit"}):
            special.add(name)
        names.add(name)
    return special


def _panel_channels(mode, reports, special):
    # Generic M3/M4/M5 exports carry raw profiles, not curves, custom default
    # levels, angular calibration or multiple functions. Only admit nested
    # panels when all their channels can be expressed by that representation.
    for node, report in zip(_one(mode, "DMXChannels"), reports, strict=True):
        logical = node[0]
        fn = logical[0]
        if report.attribute in special:
            raise ValueError(f"Module imbriqué · unité ou définition de {report.attribute} ambiguë ou non exportable")
        if (report.target not in ADDITIVE | {"DIM", "PAN", "TILT"}
                or report.target in {"PAN", "TILT"} and report.dmx_break != "1"
                or logical.get("Master", "None") != "None"
                or len(logical) != 1 or len(fn)
                # GDTF 1.2 table 60. One function, no physical endpoints or
                # DMX profile. Some writers spell out the default name and Max.
                or set(fn.attrib) - {"Name", "Attribute", "DMXFrom", "Default", "Max"}
                or fn.get("Name", report.attribute) not in (report.attribute, f"{report.attribute} 1")
                or not re.fullmatch(r"1(?:\.0+)?", fn.get("Max", "1"))
                or node.get("Highlight", "None") != "None"
                or not all(re.fullmatch(r"0+/[1-4]s?", field.get("Default", "0/1"))
                           for field in (node, fn))):
            raise ValueError(f"Module imbriqué · fonction DMX simple attendue pour {report.attribute}")


def _common_channels(geometries, mode, reports):
    root = mode.get("Geometry")
    geometries._root(root)
    if geometries.multiple_reference_breaks(root):
        # reference_breaks later verifies coverage of the common geometry,
        # break order, explicit bindings, collisions and all physical offsets.
        refs = geometries.references[root]
        targets = {r.target for r in refs}
        if (len(targets) != 1 or geometries.nested_references(root)
                or {root, *targets} & geometries.non_panel_roots
                or any(" / " in ref.name for ref in refs)):
            raise ValueError("Matrice conditionnelle M3 à M5 · références directes à un seul modèle statique attendues")
        return bind_common(reports, source=_one(mode, "DMXChannels"))[0], None

    def children(name):
        node, refs = geometries.roots[name], geometries.references[name]
        if (node.tag != "Geometry" or any(c.tag != "GeometryReference" for c in node)
                or not refs or len({ref.target for ref in refs}) != 1
                or any(ref.number != 1 or not ref.explicit or " / " in ref.name for ref in refs)):
            raise ValueError("Tête conditionnelle M2 · références de même modèle et break 1 explicite attendus")
        target = refs[0].target
        geometries._root(target)
        return target

    template = children(root)
    head = None
    if geometries.references[template]:
        if any(ch.geometry == template for ch in reports):
            head = template
        template = children(template)
        if geometries.references[template]:
            raise ValueError("Tête conditionnelle M2 · un seul niveau de modules admis")
    pixel = geometries.roots[template]
    if pixel.tag not in ("Geometry", "Beam") or len(pixel):
        raise ValueError("Modèle de pixel terminal unique attendu")
    if head:
        # Resolve local controls only after the bounded M2 expansion has
        # validated the physical intervals and computed each module origin.
        if any(ch.geometry == root for ch in reports) and geometries.placements[root] != IDENTITY:
            raise ValueError("Position neutre du commun M2 attendue avec des têtes répétées")
        return reports, {"common": root, "head": head, "pixel": template}
    if any(ch.geometry != (root if ch.dmx_break == "1" else template) for ch in reports):
        raise ValueError("Conditions réservées à la tête racine et modèle de pixel unique attendu")
    return bind_common(reports,source=_one(mode,"DMXChannels"))[0], None


def _modes(reader, archive, *, identity=None):
    root = reader.xml(archive, "description.xml")
    if root.tag != "GDTF" or root.get("DataVersion") not in ("1.0", "1.1", "1.2"):
        raise ValueError("GDTF 1.0 à 1.2 attendu")
    fixture = _one(root, "FixtureType")
    if identity is not None:
        identity.extend((fixture.get("Manufacturer", ""), fixture.get("Name", "")))
    wheels = Wheels(fixture, archive.NameToInfo)
    angles = declared_angles(fixture)
    special = None
    modes = {}
    geometries = None
    reference_error = ""
    referenced = fixture.find(".//GeometryReference") is not None
    for mode in _one(fixture, "DMXModes").findall("DMXMode"):
        name = _name(mode.get("Name"))
        if name in modes or len(modes) >= 256:
            raise ValueError("Mode non unique ou trop de modes")
        try:
            channels, reports = _channels(mode, wheels, reader.reserve_ranges, angles)
            repeated = len({c[2] for c in channels}) < len(channels)
            multi = any(kind not in ("1", "Overwrite") for _, kind, _, _ in channels)
            blocks = ()
            reference_breaks = False
            template = pixel_template = ()
            heads = None
            repeated_heads = False
            conditional = any(ch.condition for ch in reports)
            if conditional and referenced:
                if multi or root.get("DataVersion") != "1.2":
                    raise ValueError("Tête conditionnelle GDTF 1.2 sur le break 1 et pixels Overwrite attendus")
                if geometries is None:
                    geometries = Geometries(fixture)
                body = mode.get("Geometry")
                repeated_heads = (geometries.multiple_reference_breaks(body)
                                  and geometries.has_head_breaks(body, reports))
                if not repeated_heads:
                    reports, heads = _common_channels(geometries,mode,reports)
            elif conditional:
                reports = bind_conditions(reports, simple=root.get("DataVersion") == "1.2",
                                          source=_one(mode, "DMXChannels"))
                if repeated:
                    raise ValueError("Fonction conditionnelle avec attribut répété")
                if geometries is None:
                    geometries = Geometries(fixture)
                body = mode.get("Geometry")
                if (body not in geometries.roots or body in geometries.errors
                        or any(geometries.owners.get(ch.geometry) != body for ch in reports)):
                    raise ValueError("Géométrie de la fonction conditionnelle hors du mode")
            if multi or referenced or (repeated and fixture.find("Geometries") is not None):
                if reference_error:
                    raise ValueError(reference_error)
                if geometries is None:
                    try:
                        geometries = Geometries(fixture)
                    except ValueError as exc:
                        reference_error = str(exc)
                        raise
                body = mode.get("Geometry")
                reference_breaks = geometries.multiple_reference_breaks(body)
                multi = multi or reference_breaks
                if multi and root.get("DataVersion") != "1.2":
                    raise ValueError("Les breaks multiples exigent un mode GDTF 1.2")
                if reference_breaks and not conditional:
                    repeated_heads = geometries.has_head_breaks(body, reports)
                if repeated_heads:
                    blocks, groups = geometries.head_breaks(body, reports, _canonical, reader.reserve_blocks)
                    reports = head_channels(blocks, groups, reports, _one(mode, "DMXChannels"),
                                            reader.reserve_ranges)
                elif reference_breaks:
                    if geometries.nested_references(body):
                        if special is None:
                            special = _special_attributes(fixture)
                        _panel_channels(mode, reports, special)
                    blocks, expanded = geometries.reference_breaks(
                        body, reports, _canonical, reader.reserve_blocks, reader.reserve_ranges)
                    if conditional:
                        if isinstance(blocks[0], HeadBlock):
                            template = reports
                        else:
                            pixel_template = reports
                    reports = expanded
                else:
                    build = geometries.direct_breaks if multi else geometries.blocks
                    blocks = build(body, channels, _canonical, reader.reserve_blocks)
                    if heads:
                        reports, _ = bind_heads(blocks, reports, templates=heads,
                                                source=_one(mode, "DMXChannels"))
                    elif conditional and blocks:
                        check_common_modules(blocks, {c.geometry for c in reports})
            if blocks:
                gdtf_name(name)  # A matrix mode must also be writable verbatim.
                widths = []
                if isinstance(blocks[0], PixelBlock):
                    widths = [0] * blocks[-1].number
                    for b in blocks:
                        widths[b.number-1] = max(widths[b.number-1], b.offset+span(b.profile)-1)
                modes[name] = ModeReport(name, blocks[0].profile, blocks=blocks,
                                         channels=reports, multi=multi, reference_breaks=reference_breaks,
                                         pixel_spans=tuple(widths), common_template=template,
                                         repeated_heads=repeated_heads, pixel_template=pixel_template)
            else:
                modes[name] = ModeReport(name, _profile(channels), channels=reports)
        except ValueError as exc:
            modes[name] = ModeReport(name, "", str(exc))
    if not modes:
        raise ValueError("Aucun mode DMX")
    return modes


def _address(node):
    text = (node.text or "").strip()
    if "." in text:
        u, a = text.split(".", 1)
        return _number(u, 32768), _number(a, 512)
    u, a = divmod(_number(text, 32768*512)-1, 512)
    return u+1, a+1


def _locations(fixture, count):
    addresses = _one(fixture, "Addresses")
    if count == 1:
        node = _one(addresses, "Address")
        if len(addresses) != 1 or len(node) or node.get("break", "0") != "0":
            raise ValueError("Un seul break 0 MVR attendu")
        return (_address(node),)
    # No fallback to XML order or a guessed universe. Require a complete
    # zero-based MVR set and pair n with the GDTF channel break n + 1.
    if (len(addresses) != count or addresses.attrib or (addresses.text or "").strip()
            or len(fixture.findall(".//Address")) != count):
        raise ValueError(f"{count} adresses MVR explicites attendues pour les breaks 0 à {count-1}")
    locations = {}
    for node in addresses:
        key = node.get("break", "")
        if (node.tag != "Address" or len(node) or set(node.attrib) != {"break"}
                or (node.tail or "").strip() or not re.fullmatch(r"0|[1-9][0-9]?", key)
                or int(key) >= count or int(key) in locations):
            raise ValueError(f"Break MVR absent, répété ou invalide · série 0 à {count-1} attendue")
        try:
            locations[int(key)] = _address(node)
        except ValueError as exc:
            raise ValueError(f"Adresse du break MVR {key} hors limites") from exc
    return tuple(locations[n] for n in range(count))


def _optional(parent, tag, default="", *, strip=True):
    children = parent.findall(tag)
    if not children:
        return default
    if len(children) != 1 or len(children[0]):
        raise ValueError(f"{tag} multiple ou complexe")
    text = children[0].text or ""
    return text.strip() if strip else text


def _uuid(value):
    if value == "":
        return ""
    if not isinstance(value, str) or len(value) != 36:
        raise ValueError("UUID MVR invalide")
    try:
        ident = UUID(value)
    except ValueError as exc:
        raise ValueError("UUID MVR invalide") from exc
    if not ident.int or value.lower() != str(ident):
        raise ValueError("UUID MVR non canonique ou nul")
    return str(ident)


def _distinct_uuid(value, seen):
    key = _uuid(value)
    if key and key in seen:
        raise ValueError(f"UUID MVR répété {key}")
    if key:
        seen.add(key)
    return key


def _matrix(node):
    text = _optional(node, "Matrix", None)
    if text is None:
        return IDENTITY
    if len(text) > 1024 or not re.fullmatch(r"(?:\s*\{[^{}]*\}){4}", text):
        raise ValueError("Matrice MVR incorrecte")
    rows = []
    for entry in re.findall(r"\{([^{}]*)\}", text):
        numbers = [v.strip() for v in entry.split(",")]
        if len(numbers) != 3 or not all(re.fullmatch(
                r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", n)
                for n in numbers):
            raise ValueError("Triplet MVR incorrect")
        rows.append(tuple(map(float, numbers)))
    matrix = _checked_matrix(rows)
    if node.tag == "Layer" and (matrix[:3] != IDENTITY[:3] or matrix[3][:2] != (0., 0.)):
        raise ValueError("Un calque MVR accepte uniquement une élévation")
    return matrix


def _metres(world):
    return (*world[:3], tuple(v / 1000 for v in world[3]))


CONTAINERS = ("GroupObject", "Truss", "SceneObject", "Support", "VideoScreen", "Projector")
NO_FOCUS = "Aucun lien Focus fourni pour cet appareil"


def _placed(world, local):
    """A reported point needs a usable frame at every ancestor."""
    world = _compose(world, local)
    # Scale each axis before the determinant so large finite values
    # cannot overflow the preview's singularity check.
    axes = []
    for axis in world[:3]:
        scale = max(map(abs, axis))
        if not scale:
            raise ValueError("Axe nul")
        axes.append(tuple(v/scale for v in axis))
    (a,b,c), (d,e,f), (g,h,i) = axes
    if abs(a*(e*i-f*h) - b*(d*i-f*g) + c*(d*h-e*g)) < 1e-12:
        raise ValueError("Repère dégénéré")
    return world


class _FocusIndex:
    """Index one Scene before resolving forward, cross-layer and shared references."""
    def __init__(self, scene, layers):
        self.layers = layers
        self.objects = {}
        self.parents = {}
        self.resolved = {}
        self.frames = {}
        if scene.find(".//Focus") is None and scene.find(".//FocusPoint") is None:
            return
        for node in scene.iter():
            for child in node:
                self.parents[child] = node
            try:
                key = _uuid(node.get("uuid", ""))
            except ValueError:
                # Required fixture and placement identities are checked in _walk.
                # An invalid optional object cannot be the target of a valid UUID.
                continue
            if key:
                if key in self.objects and "FocusPoint" in (node.tag, self.objects[key].tag):
                    raise ValueError(f"UUID MVR répété entre objets de scène, dont un FocusPoint · {key}")
                self.objects[key] = node

    def _frame(self, node):
        # Follow only actual ChildList relationships. A library or geometry
        # containing the same XML names is not a world-space object.
        children = self.parents.get(node)
        parent = self.parents.get(children)
        if (children is None or children.tag != "ChildList" or parent is None
                or parent.tag not in (*CONTAINERS, "Layer", "Fixture")):
            raise ValueError("point hors de la hiérarchie de scène prise en charge")
        if parent in self.frames:
            return self.frames[parent]
        if len(parent.findall("ChildList")) != 1:
            raise ValueError("plusieurs listes d’enfants sur le parent de la visée")
        if parent.find("ChildPosition") is not None or parent.find("Alignments/Alignment") is not None:
            raise ValueError(f"pose du parent {parent.tag} liée à une géométrie")
        if parent.tag == "Layer":
            if self.parents.get(parent) is not self.layers:
                raise ValueError("point hors des calques de la scène")
            ancestors, world = (), IDENTITY
        else:
            ancestors, world = self._frame(parent)
        local = _matrix(parent)
        name = _name(parent.get("name")) if parent.get("name") else ""
        container = Container(parent.tag, name, _uuid(parent.get("uuid", "")), local)
        self.frames[parent] = (*ancestors, container), _placed(world, local)
        return self.frames[parent]

    def _point(self, node, key):
        if len(node.findall("Geometries")) != 1:
            raise ValueError("Geometries absent ou multiple sur le point")
        if any(child.tag not in ("Matrix", "Classing", "Geometries") for child in node):
            raise ValueError("structure de FocusPoint non prise en charge")
        parents, world = self._frame(node)
        local = _matrix(node)
        name = _name(node.get("name")) if node.get("name") else ""
        return FocusPoint(key, name, parents, local, _metres(_placed(world, local)))

    def resolve(self, fixture):
        refs = fixture.findall("Focus")
        if "Focus" in fixture.attrib or any(r.attrib or len(r) for r in refs):
            return None, "Focus attend un UUID en texte, sans attribut ni sous-élément"
        if not refs:
            return None, NO_FOCUS
        if len(refs) > 1:
            return None, "Plusieurs liens Focus pour le même appareil"
        try:
            key = _uuid((refs[0].text or "").strip())
        except ValueError:
            return None, "Focus invalide · UUID non nul au format 8-4-4-4-12 attendu"
        if not key:
            return None, "Lien Focus vide"
        if key not in self.resolved:
            node = self.objects.get(key)
            try:
                if node is None:
                    raise ValueError("point de visée introuvable")
                if node.tag != "FocusPoint":
                    raise ValueError(f"la cible est un objet {node.tag[:48]}, FocusPoint attendu")
                self.resolved[key] = self._point(node, key), ""
            except ValueError as exc:
                self.resolved[key] = None, f"{exc} · {key}"
        return self.resolved[key]


def _walk(node, parents, world, seen):
    ident = _distinct_uuid(node.get("uuid", ""), seen)
    name = _name(node.get("name")) if node.get("name") else ""
    local = _matrix(node)
    parent = Container(node.tag, name, ident, local)
    path = (*parents, parent)
    combined = _compose(world, local)
    if node.find("ChildList") is None:
        return
    for child in _one(node, "ChildList"):
        if child.tag == "Fixture":
            yield child, path, combined, _distinct_uuid(child.get("uuid", ""), seen)
        elif child.tag in CONTAINERS:
            if child.find(".//Fixture") is not None:
                if child.find("ChildPosition") is not None or child.find("Alignments/Alignment") is not None:
                    raise ValueError("Position de parent MVR liée à une géométrie")
                yield from _walk(child, path, combined, seen)


VIDEO_KINDS = ("VideoScreen", "Projector")
OBJECT_KINDS = ("SceneObject", "Truss", "Support", *VIDEO_KINDS)
VIDEO_LIMIT = 32
OBJECT_LIMIT = 1024


@dataclass(frozen=True)
class VideoSource:
    kind: str
    value: str
    geometry: str
    projection: int | None
    scale: str


@dataclass(frozen=True)
class VideoMark:
    kind: str
    index: int
    name: str
    pose: Matrix | None
    uuid: str = ""


@dataclass(frozen=True, slots=True)
class ModelOrigin:
    """An inert archive name and the transformed origin of a Geometry3D."""
    index: int
    name: str
    matrix_m: Matrix


@dataclass(frozen=True, slots=True)
class SymbolInstance:
    """The same XML Symbol may be reached through several different parents."""
    symdef: str
    parents: tuple[Container, ...]
    parent_m: Matrix
    matrix_source: Matrix
    matrix_m: Matrix
    models: tuple[ModelOrigin, ...]


@dataclass(frozen=True)
class SceneObject:
    kind: str
    name: str
    uuid: str
    layer: str
    class_name: str
    position_m: Vector | None
    placement_parent: bool
    issues: tuple[str, ...]
    sources: tuple[VideoSource, ...] = ()
    video_pose: Matrix | None = None
    video_labels: tuple[tuple[str, str], ...] = ()
    video_marks: tuple[VideoMark, ...] = ()
    symbol: SymbolInstance | None = None


def _video_labels(node, issues):
    """Keep the declared references as text only, independently of fixture lookup."""
    labels = []
    tags = ("GDTFSpec", "GDTFMode")
    if node.tag == "VideoScreen":
        tags = ("Function", *tags)
    for tag in tags:
        try:
            text = _optional(node, tag, None)
        except ValueError:
            issues.append(f"{tag} vidéo multiple ou complexe")
            continue
        if text is not None:
            if text and len(text) <= 256 and text.isprintable():
                labels.append((tag, text))
            else:
                issues.append(f"{tag} vidéo vide, trop long ou invalide")
    if node.find("GDTFSpec") is not None and node.find("GDTFMode") is None:
        issues.append("Mode vidéo absent pour le GDTF déclaré")
    if len(node.findall("Geometries")) != 1:
        issues.append("Liste de géométries vidéo absente ou multiple")
    return tuple(labels)


def _video_sources(node, issues):
    """MVR tables 32, 34, 37–40, 47–48. Names are inert, never opened."""
    screen = node.tag == "VideoScreen"
    tag = "Sources" if screen else "Projections"
    result = []

    def warn(message):
        if message not in issues:
            issues.append(message)

    def simple(value):
        return bool(value and len(value) <= 256 and value.isprintable() and value.strip())

    def collect(source, projection=None, scale=""):
        if set(source.attrib) - {"type", "linkedGeometry"}:
            warn("Attribut de source vidéo non interprété")
        if source.tag != "Source" or len(source):
            warn("Source vidéo complexe ou inconnue")
            return
        kind = source.get("type")
        value = (source.text or "").strip()
        geometry = source.get("linkedGeometry")
        if kind not in ("NDI", "File", "CITP", "CaptureDevice"):
            warn("Type de source vidéo absent ou inconnu")
            return
        if not simple(value) or not simple(geometry):
            warn("Source ou géométrie vidéo absente, trop longue ou invalide")
            return
        result.append(VideoSource(kind, value, geometry, projection, scale))

    def scale_name(projection):
        # Table 40 uses text. The public schema uses an Enum attribute.
        fields = projection.findall("ScaleHandeling")
        if not fields:
            return ""
        field = fields[0]
        value = (field.text or "").strip()
        if not value and set(field.attrib) == {"Enum"}:
            value = field.get("Enum")
        elif field.attrib:
            value = ""
        if (len(fields) != 1 or len(field)
                or value not in ("ScaleKeepRatio", "ScaleIgnoreRatio", "KeepSizeCenter")):
            warn("Mise à l’échelle inconnue ou ambiguë")
            return ""
        return value

    groups = node.findall(tag)
    if node.find("Projections" if screen else "Sources") is not None:
        warn("Liste vidéo placée sur le mauvais type d’objet")
    if not groups:
        if not screen:
            warn("Liste de projections absente")
        return ()
    if len(groups) != 1:
        warn("Plusieurs listes vidéo sur le même objet")
        return ()
    group = groups[0]
    if (group.text or "").strip() or not len(group):
        warn("Liste vidéo vide ou texte sans source structurée")
    if len(group) > VIDEO_LIMIT:
        warn("Relevé limité aux 32 premières entrées vidéo")
    remaining = VIDEO_LIMIT
    for number, child in enumerate(group[:VIDEO_LIMIT], 1):
        if (child.tail or "").strip():
            warn("Texte vidéo non structuré")
        if screen:
            collect(child)
            continue
        if child.tag != "Projection":
            warn("Élément de projection inconnu")
            continue
        if (child.attrib or (child.text or "").strip() or any((part.tail or "").strip() or
                part.tag not in ("Source", "ScaleHandeling") for part in child)):
            warn("Contenu de projection non interprété")
        sources = child.findall("Source")
        if not sources:
            warn("Projection sans source structurée")
            continue
        scale = scale_name(child)
        if len(sources) > remaining:
            warn("Relevé limité à 32 sources vidéo")
        for source in sources[:remaining]:
            collect(source, number, scale)
            remaining -= 1
    return tuple(result)


def _video_marks(node, world, invalid, focuses, issues):
    """MVR Geometry3D origins and contained FocusPoints. Never infer a link."""
    result = []
    for field in ("CustomCommands", "Overwrites", "Connections", "Addresses", "Focus"):
        if node.find(field) is not None:
            issues.append(f"{field} vidéo hors patch et hors export")
    sets = node.findall("Geometries")
    if len(sets) == 1:
        if len(sets[0]) > VIDEO_LIMIT:
            issues.append("Relevé limité aux 32 premières géométries vidéo")
        for index, part in enumerate(sets[0][:VIDEO_LIMIT], 1):
            if part.tag == "Symbol":
                continue  # Validated separately and listed as an actual instance.
            if part.tag != "Geometry3D":
                issues.append(f"G{index} · géométrie inconnue")
                continue
            name = ""
            pose = None
            try:
                name = _name(part.get("fileName"))
                if (set(part.attrib) != {"fileName"} or (part.text or "").strip()
                        or any(c.tag != "Matrix" or c.attrib or (c.tail or "").strip() for c in part)):
                    raise ValueError("Geometry3D complexe")
                if not invalid:
                    pose = _metres(_placed(world, _matrix(part)))
            except ValueError as exc:
                issues.append(f"G{index} · {exc}")
            result.append(VideoMark("Geometry3D", index, name, pose))

    def descendants(parent):
        # Stop at the next object. A focus inside a fixture, a truss or
        # another screen must not be attributed to the current object.
        for children in parent.findall("ChildList"):
            for child in children:
                if child.tag == "FocusPoint":
                    yield child
                elif child.tag == "GroupObject":
                    yield from descendants(child)

    for index, part in enumerate(descendants(node), 1):
        if index > VIDEO_LIMIT:
            issues.append("Relevé limité aux 32 premiers points de visée")
            break
        try:
            key = _uuid(part.get("uuid", ""))
            if not key:
                raise ValueError("UUID de visée absent")
            point = focuses._point(part, key)
            result.append(VideoMark("FocusPoint", index, point.name, point.matrix_m, key))
        except ValueError as exc:
            issues.append(f"F{index} · {exc}")
    return tuple(result)


@dataclass(frozen=True, slots=True)
class ResourceWarning:
    """Two exact archive names. Zero-based fixture rows, or none for a model."""
    name: str
    other: str
    rows: tuple[int, ...]


class _ResourceReview:
    """Consult central directory metadata only. Never resolve or repair a name."""
    def __init__(self, archive):
        self.pairs = {}
        self.used = {}
        for name, entry in archive.NameToInfo.items():
            # A 256-character GDTFSpec may omit the final .gdtf.
            if (name.isascii() or len(name) > 261 or "/" in name
                    or not name.lower().endswith((".gdtf", ".3ds", ".glb", ".gltf"))):
                continue
            # A UTF-8 reference interpreted as ZIP's legacy CP437 can name
            # another member. Check this one direction only, without guessing
            # which of the two files an operator intended.
            try:
                alternate = name.encode("cp437").decode("utf-8")
            except UnicodeError:
                continue
            other = archive.NameToInfo.get(alternate)
            if other is not None and (entry.file_size, entry.CRC) != (other.file_size, other.CRC):
                self.pairs[name] = alternate

    def fixture(self, name, row):
        if name in self.pairs:
            self.used.setdefault(name, []).append(row)

    def models(self, names):
        if not self.pairs:
            return ()
        flagged = False
        for name in names:
            if not name or len(name) > 256:
                continue
            if "." not in name:
                name += ".3ds"
            if name in self.pairs and not name.lower().endswith(".gdtf"):
                self.used.setdefault(name, [])
                flagged = True
        return ("Modèle à vérifier · risque de substitution de fichier",) if flagged else ()

    def warnings(self):
        return tuple(ResourceWarning(name, self.pairs[name], tuple(rows)) for name, rows in self.used.items())


def _object_inventory(scene, layers, focuses, symbols, review):
    """Inspect origins and inert video declarations independently of patch acceptance."""
    from collections import Counter

    def key(node):
        try:
            return _uuid(node.get("uuid", ""))
        except ValueError:
            return ""

    def title(node):
        raw = node.get("name", "")
        return raw if len(raw) <= 256 and raw.isprintable() else ""

    # Skip fixture-only branches and compute every necessary frame at most once.
    relevant = set()
    for node in reversed(list(layers.iter())):
        if node.tag in OBJECT_KINDS or node in symbols or any(child in relevant for child in node):
            relevant.add(node)
    if not relevant:
        return (), 0
    identities = Counter(key(node) for node in scene.iter() if "uuid" in node.attrib)
    classes = {key(c): title(c) for c in scene.findall("AUXData/Class") if key(c)}
    rows = []
    total = 0

    def visit(node, layer, world, invalid):
        nonlocal total
        if node not in relevant:
            return
        if total < OBJECT_LIMIT and not invalid:
            try:
                if node.find("ChildPosition") is not None or node.find("Alignments/Alignment") is not None:
                    raise ValueError("Position liée à une géométrie")
                world = _placed(world, _matrix(node))
            except ValueError as err:
                invalid = f"{node.tag} · {err}"
        if node.tag in OBJECT_KINDS:
            notices = review.models(g.get("fileName") for g in node.iterfind("Geometries/Geometry3D"))
            total += 1
            if total <= OBJECT_LIMIT:
                ident, name = key(node), title(node)
                issues = list(notices)
                if not ident:
                    issues.append("UUID absent ou invalide")
                elif identities[ident] > 1:
                    issues.append("UUID ambigu")
                if not name and node.get("name"):
                    issues.append("Nom ignoré")
                group = ""
                if node.find("Classing") is not None:
                    try:
                        ref = _uuid(_optional(node, "Classing"))
                        if not ref or ref not in classes:
                            issues.append("Classe inconnue")
                        elif identities[ref] != 1:
                            issues.append("Classe ambiguë")
                        else:
                            group = classes[ref] or ref
                    except ValueError:
                        issues.append("Classe invalide")
                if node.get("multipatch"):
                    issues.append("Multipatch non interprété")
                if invalid:
                    issues.append(invalid)
                pose = None if invalid else _metres(world)
                video = node.tag in VIDEO_KINDS
                labels = _video_labels(node, issues) if video else ()
                sources = _video_sources(node, issues) if video else ()
                marks = _video_marks(node, world, invalid, focuses, issues) if video else ()
                rows.append(SceneObject(node.tag, name, ident, layer, group,
                                        pose[3] if pose else None,
                                        node.find(".//Fixture") is not None, tuple(issues),
                                        sources, pose if video else None, labels, marks))
        for instance in symbols.get(node, ()):
            notices = review.models(m.name for m in instance.symbol.models)
            if total < OBJECT_LIMIT:
                if notices:
                    instance = replace(instance, issues=instance.issues + notices)
                rows.append(instance)
            total += 1
        lists = node.findall("ChildList")
        if len(lists) > 1:
            invalid = "Plusieurs listes d’enfants"
        for children in lists:
            for child in children:
                if child.tag in CONTAINERS or child.tag == "Fixture" or child in symbols:
                    visit(child, layer, world, invalid)

    for layer in layers.findall("Layer"):
        visit(layer, title(layer), IDENTITY, "")
    return tuple(rows), total


# MVR 1.6 allows provider data before Scene. Its published schema defines
# no child or text content for Data. A disposable XML comment adds neither.
_PROJECT_START = b'<UserData><Data provider="Lanterne" ver="1"><!--GDTF '
_PROJECT_END = b'--></Data></UserData>'
# 64 hex digits and up to 512 records of " 65535:<64 hex digits>".
_PROJECT_LIMIT = len(_PROJECT_START) + 64 + 512 * 71 + len(_PROJECT_END)


def _project_layer(records):
    uid = uuid5(NAMESPACE_URL, "urn:lanterne:projection:layer:v1:" + records.decode("ascii"))
    return Container("Layer", "Lanterne", str(uid), IDENTITY)


def _project_uuid(ident, source, mode, blocks, multi):
    # The same generic GDTF may represent several different links. Bind the
    # generated fixture identity to this source, all local poses and wiring.
    def key(block):
        pose = tuple(float(x or 0.0).hex() for row in block.matrix_m for x in row)
        return (block.name, block.profile, block.offset, getattr(block, "number", 0),
                isinstance(block, HeadBlock), pose)
    signature = (mode, multi, tuple(map(key, blocks)))
    return str(uuid5(NAMESPACE_URL, f"urn:lanterne:projection:v1:{ident}:{source}:{signature!r}"))


def _project_digest(xml, types, records):
    # A consistency check, not authentication. Bind the actual embedded files,
    # even when two definitions have identical DMX layouts or type UUIDs.
    check = sha256(xml)
    for name, digest in sorted(types.items()):
        check.update(name.encode("utf-8") + b"\0" + digest)
    check.update(records)
    return check.hexdigest().encode("ascii")


def _project_sources(xml, types):
    # Accept only our exact encoding. At most 512 two-block devices fit.
    start = xml.find(_PROJECT_START, 0, 512)
    if start < 0:
        return None
    end = xml.find(_PROJECT_END, start, start + _PROJECT_LIMIT)
    if end < 0:
        return None
    stamp, _, records = xml[start + len(_PROJECT_START):end].partition(b" ")
    plain = xml[:start] + xml[end + len(_PROJECT_END):]
    if not plain.startswith(b"<Scene>", start) or stamp != _project_digest(plain, types, records):
        return None
    sources = {}
    previous = 0
    for record in records.split(b" ", 512):
        if not re.fullmatch(rb"[1-9][0-9]{0,4}:[0-9a-f]{64}", record):
            return None
        ident, digest = record.decode("ascii").split(":")
        if not previous < int(ident) <= 65535 or len(sources) == 512:
            return None
        previous = int(ident)
        sources[ident] = f"Lanterne-GDTF-{digest}.gdtf"
    return sources, _project_layer(records)


def _project_report(item, sources, layer):
    # The witness never substitutes for the actual imported profile, geometry,
    # addresses or numbers. Strip only the precise synthetic defaults on use.
    f = item.fixture
    if f is None or len(item.blocks) < 2 or item.focus:
        return item
    ident = f.original_numeric_id
    source = sources.get(ident)
    if not source or not re.fullmatch(r"Lanterne_[0-9]{3}\.gdtf", f.source):
        return item
    uid = _project_uuid(ident, source, item.mode, item.blocks, item.multi)
    expected = Fixture(f.ident, f.universe, f.address, item.profile, name=f"Appareil {ident}",
                       uuid=uid, mode=item.mode, source=f.source,
                       layer=layer.name, parents=(layer,), original_id=ident,
                       original_numeric_id=ident, unit_number=ident)
    return replace(item, projection=(source, item)) if f == expected else item


def _scene(reader, archive, inventory=None):
    xml = reader.read(archive, "GeneralSceneDescription.xml", 4*MB)
    root = reader.parse_xml(xml)
    if (root.tag != "GeneralSceneDescription" or root.get("verMajor") != "1"
            or root.get("verMinor") not in {"4", "5", "6"}):
        raise ValueError("MVR 1.4 à 1.6 attendu")
    scene = _one(root, "Scene")
    layers = _one(scene, "Layers")
    candidate = (root.get("provider") == "Lanterne" and root.get("verMinor") == "6"
                 and len(root) == 2 and root[0].tag == "UserData" and len(root[0]) == 1
                 and root[0][0].tag == "Data" and root[0][0].attrib == {"provider": "Lanterne", "ver": "1"}
                 and _PROJECT_START in xml[:512])
    if not candidate:
        xml = b""
    types = {}
    count = len(root.findall(".//Fixture"))
    if not 1 <= count <= 1024:
        raise ValueError("Scène attendue de 1 à 1 024 projecteurs")
    symbols = {}
    if layers.find(".//Symbol") is not None:
        if root.get("verMinor") != "6":
            raise ValueError("Les symboles de calque exigent une scène MVR 1.6")
        if __package__:
            from .mvr_symbols import collect_symbols
        else:
            from mvr_symbols import collect_symbols
        # Validate even when only fixtures are requested, before building a patch.
        symbols = collect_symbols(scene, layers, archive)
    review = _ResourceReview(archive) if inventory is not None else None
    focuses = _FocusIndex(scene, layers)
    seen = set()
    cache = {}
    items = []
    for layer in layers.findall("Layer"):
        for node, parents, world, ident in _walk(layer, (), IDENTITY, seen):
            name = _name(node.get("name") or f"Appareil {len(items)+1}")
            mode = "?"
            try:
                mode = _name(_optional(node, "GDTFMode", strip=False))
                ref = _name(_optional(node, "GDTFSpec", strip=False))
                if any(c in ref for c in '/\\:*?"<>|') or ref.lower() in (".", "..", ".gdtf"):
                    raise ValueError("référence GDTF hors racine")
                if not ref.lower().endswith(".gdtf"):
                    ref += ".gdtf"
                if review is not None:
                    review.fixture(ref, len(items))
                if ref not in cache:
                    if len(cache) >= 128:
                        raise ValueError("trop de types GDTF")
                    payload = reader.read(archive, ref, 16*MB)
                    if candidate:
                        types[ref] = sha256(payload).digest()
                    with _archive(payload) as nested:
                        del payload
                        cache[ref] = _modes(reader, nested)
                spec = cache[ref].get(mode)
                if not spec:
                    raise ValueError("mode GDTF introuvable")
                if spec.error:
                    raise ValueError(spec.error)
                if spec.multi and root.get("verMinor") != "6":
                    raise ValueError("Les breaks multiples exigent une scène MVR 1.6")
                locations = _locations(node, spec.departures)
                if spec.pixel_spans:
                    _pixel_envelopes(locations, spec.pixel_spans)
                u, a = locations[0]
                for axis in ("Pan", "Tilt"):
                    if _optional(node, f"DMXInvert{axis}", "false").lower() not in ("false", "0"):
                        raise ValueError(f"{axis} inversé")
                if (node.get("multipatch") or node.find("ChildPosition") is not None
                        or any(node.find(f".//{t}") is not None
                               for t in ("Overwrite", "Alignment", "CustomCommand"))):
                    raise ValueError("multipatch, alignement ou substitution locale")
                matrix = _matrix(node)
                labels = tuple(_optional(node, key) for key in ("FixtureID", "FixtureIDNumeric", "UnitNumber"))
                for label in labels:
                    if label:
                        _name(label)
                fixture = Fixture(
                    len(items)+1, u, a, spec.profile, name=name, uuid=ident, mode=mode,
                    source=ref, layer=parents[0].name, parents=parents,
                    groups=tuple(p.name for p in parents[1:] if p.kind == "GroupObject"),
                    matrix_m=_metres(_compose(world, matrix)), matrix_source=matrix,
                    original_id=labels[0], original_numeric_id=labels[1], unit_number=labels[2])
                focus, warning = focuses.resolve(node)
                if focus and focus.position_m == fixture.position_m:
                    warning = "Le point et l’appareil coïncident, direction indéterminée"
                items.append(replace(spec, fixture=fixture, name=name, focus=focus,
                                     focus_warning=warning, addresses=locations if spec.multi else ()))
            except ValueError as exc:
                items.append(ModeReport(mode, "", str(exc), name=name))
    if len(items) != count:
        raise ValueError("Projecteur indirect ou parent MVR non pris en charge")
    if inventory is not None:
        inventory.extend(_object_inventory(scene, layers, focuses, symbols, review))
        inventory.append(review.warnings())
    if (candidate and sum(max(1, len(item.blocks)) for item in items) <= 1024
            and (evidence := _project_sources(xml, types))):
        return [_project_report(item, *evidence) for item in items]
    return items


def _parse(path, *, gdtf=None, inventory=None):
    raw = isinstance(path, bytes)
    if not raw:
        path = Path(path)
        if path.suffix.lower() not in (".mvr", ".gdtf") or not path.is_file():
            raise ValueError("Sélectionner un fichier local .gdtf ou .mvr")
        gdtf = path.suffix.lower() == ".gdtf"
    try:
        if raw:
            data = path
        else:
            with path.open("rb") as stream:
                data = stream.read(64*MB+1)
        if len(data) > 64*MB:
            raise ValueError("Archive de plus de 64 Mio")
        reader = _Reader()
        with _archive(data) as archive:
            if raw and gdtf is True and "GeneralSceneDescription.xml" in archive.NameToInfo:
                raise ValueError("Choisir un type GDTF seul. Utiliser l’import du patch pour une scène MVR.")
            if gdtf is None:
                gdtf = "description.xml" in archive.NameToInfo
                if gdtf == ("GeneralSceneDescription.xml" in archive.NameToInfo):
                    raise ValueError("Archive sans type GDTF ou MVR unique")
            if gdtf:
                return False, tuple(_modes(reader, archive, identity=inventory).values())
            return True, tuple(_scene(reader, archive, inventory))
    except (OSError, ET.ParseError, zipfile.BadZipFile, zlib.error, EOFError,
            RuntimeError, LookupError, struct.error) as exc:
        raise ValueError(f"Fichier illisible · {exc}") from exc


def _condition_scope(channels):
    if not any(c.condition and c.dmx_break == "Overwrite" for c in channels):
        return "tête conditionnelle"
    if any(c.condition and c.dmx_break == "1" for c in channels):
        return "conditions sur tête et pixels"
    return "conditions par pixel"


def _rows(items):
    result = []
    for item in items:
        prefix = f"{item.name} · " if item.name else ""
        f = item.fixture
        location = f" · {f.universe}.{f.address}" if f else ""
        status = f"non pris en charge ({item.error})" if item.error else item.profile
        conditional = any(ch.condition for ch in item.channels)
        heads = 0
        if item.multi:
            status = f"{item.departures} breaks · {len(item.blocks)} ID"
            if item.repeated_heads:
                common = isinstance(item.blocks[0], HeadBlock)
                pixels = sum(" / " in b.name for b in item.blocks)
                heads = len(item.blocks)-pixels-int(common)
                layout = "M5 + commun" if common else "M4"
                status += f" · {heads} têtes répétées {layout} · {pixels} pixels"
            elif isinstance(item.blocks[0], HeadBlock):
                status += f" · tête + {len(item.blocks)-1} pixels M5"
            elif item.departures < len(item.blocks):
                status += " · pixels M4"
            elif item.reference_breaks:
                status += " · 1 pixel par départ, export direct"
            if item.addresses:
                location = " · " + " / ".join(f"{u}.{a}" for u, a in item.addresses)
        elif item.blocks:
            common = not item.blocks[0].name
            count = len(item.blocks) - int(common)
            if conditional and len({c.geometry for c in item.channels if c.dmx_break == "Overwrite"}) == 2:
                heads = sum(bool(b.name) and " / " not in b.name for b in item.blocks)
                status = f"{heads} têtes répétées M2 · {count-heads} pixels"
            else:
                status = f"{count} cellule{'s' if count > 1 else ''}"
            if common:
                status += " + commun"
            end = max(b.offset + span(b.profile) - 1 for b in item.blocks)
            status += f", {len(item.blocks)} ID, dernier canal +{end - 1}"
        if item.repeated_heads:
            if conditional:
                status += " · conditions en lecture seule"
            status += " · catalogue local v3"
        elif item.pixel_template:
            status += f" · conditions par pixel {item.pixel_layout[:2]} en lecture seule, catalogue local v4"
        elif item.common_template:
            status += f" · {_condition_scope(item.common_template)} M5 en lecture seule, catalogue local v2"
        elif heads:
            status += " · conditions en lecture seule, patch des offsets seuls"
        elif conditional and item.blocks:
            pixels = item.blocks if item.blocks[0].name else item.blocks[1:]
            if pixels and " / " in pixels[0].name:
                count = len({b.name.split(" / ")[0] for b in pixels})
                status += " · 1 module passif" if count == 1 else f" · {count} modules passifs"
            status += f" · {_condition_scope(item.channels)} M2 en lecture seule, patch des offsets seuls"
        elif conditional:
            qualifier = " en cascade" if has_cascade(item.channels) else ""
            status += f" · aperçu des conditions{qualifier} en lecture seule, patch des offsets seuls"
        result.append(f"{prefix}{item.mode} · {status}{location}")
    return tuple(result)


@dataclass(frozen=True)
class Inspection:
    """An immutable preview. No media, source bytes or file handles are retained."""
    scene: bool
    items: tuple[ModeReport, ...]
    rows: tuple[str, ...]
    objects: tuple[SceneObject, ...] = ()
    object_total: int = 0
    resource_warnings: tuple[ResourceWarning, ...] = ()
    manufacturer: str = ""
    model: str = ""

    def scene_ids(self, first_id=1, *, preserve_ids=False):
        """Inclusive physical ID ranges, before the engine checks the live patch."""
        if not self.scene:
            raise ValueError("Une scène MVR est attendue")
        return tuple(_id_ranges(self.items, first_id, preserve_ids))

    def fixtures(self, first_id=1, universe=1, address=1, *, index=None, preserve_ids=False,
                 breaks=None):
        if self.scene:
            if index is not None or universe != 1 or address != 1 or breaks is not None:
                raise ValueError("Les modes et les adresses sont définis par la scène MVR")
            selected = self.items
        else:
            if type(index) is not int or not 0 <= index < len(self.items):
                raise ValueError("Choisir un mode GDTF")
            if preserve_ids:
                raise ValueError("Les identifiants sources sont réservés aux scènes MVR")
            selected = (self.items[index],)
        return _fixtures(selected, first_id, universe, address, preserve_ids=preserve_ids, breaks=breaks)


def inspect_fixture(data: bytes) -> Inspection:
    """Aperçu en mémoire d'un type seul. Ne jamais parcourir une scène MVR jointe."""
    if not isinstance(data, bytes):
        raise ValueError("Contenu GDTF attendu.")
    inventory = []
    _, items = _parse(data, gdtf=True, inventory=inventory)
    return Inspection(False, items, _rows(items), manufacturer=inventory[0], model=inventory[1])


def inspect_archive(path: Path | bytes) -> Inspection:
    inventory = []
    scene, items = _parse(path, inventory=inventory)
    if not scene:
        return Inspection(False, items, _rows(items), manufacturer=inventory[0], model=inventory[1])
    objects, total, warnings = inventory
    rows = list(_rows(items))
    for warning in warnings:
        for index in warning.rows:
            rows[index] = "GDTF à vérifier · " + rows[index]
    return Inspection(True, items, tuple(rows), objects, total, warnings)


def inspect_file(path: Path | bytes) -> list[str]:
    return list(inspect_archive(path).rows)


def _pixel_envelopes(origins, widths):
    previous, end = None, 0
    for (u, start), width in sorted(zip(origins, widths, strict=True)):
        if start + width > 513:
            raise ValueError(f"Débordement de pixels à partir de {u}.{start}")
        if u == previous and start < end:
            raise ValueError("Chevauchement des breaks du même appareil")
        previous, end = u, start + width


def _pixel_locations(rows):
    """Sorted M4/M5 rows. As in the engine, derive each origin from the live patch."""
    if not isinstance(rows[0].dmx_break, PixelBreak):
        raise ValueError("Mélange de breaks directs et de pixels")
    total = rows[0].dmx_break.total
    origins, widths = [], []
    for f in rows:
        b = f.dmx_break
        if not isinstance(b, PixelBreak) or b.total != total or b.headed != rows[0].dmx_break.headed:
            raise ValueError("Versions ou nombres de breaks incompatibles")
        layout = parse(f.profile)
        if b.is_head:
            if not any(1 in offsets for offsets in layout.values()):
                raise ValueError("Le profil de tête doit occuper le premier octet du break 1")
        elif not (ADDITIVE | {"DIM"}).intersection(layout):
            raise ValueError(f"Pixel {f.ident} sans gradateur ni couleur additive")
        base = f.address - b.offset + 1
        if base < 1:
            raise ValueError(f"Origine du break {b.number} hors univers")
        origin = (f.universe, base)
        if b.number == len(origins) + 1:
            origins.append(origin)
            widths.append(0)
        elif b.number != len(origins) or origins[-1] != origin:
            raise ValueError(f"Ordre, univers ou origine incohérents pour le break {b.number}")
        widths[-1] = max(widths[-1], b.offset + span(f.profile) - 1)
    if len(origins) != total:
        raise ValueError("Break de pixels absent")
    _pixel_envelopes(origins, widths)
    return tuple(origins)


def _check_breaks(fixtures):
    """Validate each whole multi-break device, including rows collected across transfer pages."""
    devices = {}
    for f in fixtures:
        b = f.dmx_break
        if b is None:
            continue
        if f.cell is not None or not isinstance(b, (DmxBreak, PixelBreak)):
            raise ValueError("Marqueurs de break et de cellule incompatibles")
        b.check(f.ident)
        if b.index == 1:
            gdtf_name(f.mode)
            if f.unit_number and not re.fullmatch(r"[+-]?[0-9]{1,255}", _name(f.unit_number)):
                raise ValueError(f"UnitNumber MVR non entier pour l’appareil {f.ident}")
        elif (f.name not in ("", b.name) or f.uuid or f.mode or f.source or f.parents or f.layer
                or f.groups or f.original_id or f.original_numeric_id or f.unit_number
                or _checked_matrix(f.matrix_source) != IDENTITY):
            raise ValueError(f"Identité MVR réservée au premier break de l’appareil {b.anchor}")
        devices.setdefault(b.anchor, []).append(f)
    for anchor, rows in devices.items():
        n = len(rows)
        if (any(f.dmx_break.count != n for f in rows)
                or len({f.dmx_break.index for f in rows}) != n
                or len({f.dmx_break.name for f in rows}) != n):
            raise ValueError(f"Breaks incomplets ou ambigus pour l’appareil {anchor}")
        if any(isinstance(f.dmx_break, PixelBreak) for f in rows):
            _pixel_locations(sorted(rows, key=lambda f: f.ident))
        if sum(len(parse(f.profile)) for f in rows) > 512:
            raise ValueError(f"Plus de 512 canaux DMX sur l’appareil {anchor}")


def _validate_patch(fixtures):
    if not 1 <= len(fixtures) <= 1024:
        raise ValueError("Scène attendue de 1 à 1 024 projecteurs")
    used = {}
    ids = set()
    for f in fixtures:
        if not isinstance(f, Fixture) or not isinstance(f.profile, str):
            raise ValueError("Projecteur invalide")
        ident, u, a = f.ident, f.universe, f.address
        if type(ident) is not int or not 1 <= ident <= 65535 or ident in ids:
            raise ValueError("Identifiant invalide ou répété")
        ids.add(ident)
        width = span(f.profile)
        if (type(u) is not int or type(a) is not int or not 1 <= u <= 32768
                or not 1 <= a <= 513-width):
            raise ValueError(f"Adresse invalide ou débordement pour {ident}")
        mask = ((1 << width) - 1) << (a - 1)
        collision = used.get(u, 0) & mask
        if collision:
            raise ValueError(f"Collision à {u}.{(collision & -collision).bit_length()}")
        used[u] = used.get(u, 0) | mask
    _check_breaks(fixtures)


def _expand(fixture, blocks, locations=()):
    if not blocks:
        return [fixture]
    first = 1 if blocks[0].name else 0
    count = len(blocks) + first - 1
    result = []
    for n, block in enumerate(blocks):
        world = _compose(fixture.matrix_m, block.matrix_m)
        # The first interval owns the MVR identity. Do not create an extra
        # parent ID or introduce a second dimmer operation.
        source = fixture if n == 0 else Fixture(fixture.ident + n, fixture.universe, 1,
                                                block.profile, name=block.name)
        if locations:
            if isinstance(block, PixelBlock):
                section = PixelBreak(fixture.ident, n + 1, len(blocks), block.number, len(locations),
                                     block.offset, block.name, block.matrix_m,
                                     headed=isinstance(blocks[0], HeadBlock))
                section.check(source.ident)
                u, a = locations[block.number - 1]
                a += block.offset - 1
            else:
                section = DmxBreak(fixture.ident, n + 1, len(blocks), block.name, block.matrix_m)
                u, a = locations[n]
            entry = replace(source, universe=u, address=a, profile=block.profile,
                            matrix_m=world, dmx_break=section)
        else:
            cell = Cell(fixture.ident, n + first, count, block.offset, block.name, block.matrix_m)
            start = fixture.address + block.offset - 1
            entry = replace(source, address=start, profile=block.profile, matrix_m=world, cell=cell)
        result.append(entry)
    return result


def _id_ranges(items, first_id, preserve_ids):
    if type(first_id) is not int or not 1 <= first_id <= 65535:
        raise ValueError("Plage d’identifiants incorrecte")
    if type(preserve_ids) is not bool or (preserve_ids and first_id != 1):
        raise ValueError("Choisir les ID MVR ou un premier ID réaffecté")
    count, occupied = 0, set()
    for item in items:
        if item.error:
            raise ValueError(f"{item.name or item.mode} · {item.error}")
        size = max(1, len(item.blocks))
        if count + size > 1024:
            raise ValueError("Plus de 1 024 projecteurs après expansion des cellules et des breaks")
        ident = first_id + count
        if preserve_ids:
            source = item.fixture.original_numeric_id
            if source in ("", "0"):
                source = item.fixture.original_id
            try:
                ident = _number(source, 65535)
            except ValueError as exc:
                raise ValueError(f"{item.name} sans ID MVR numérique utilisable. Réaffecter les ID.") from exc
        if ident + size > 65536:
            raise ValueError(f"ID hors plage après expansion de {item.name or item.mode}")
        ids = range(ident, ident + size)
        if conflict := occupied.intersection(ids):
            raise ValueError(f"ID {min(conflict)} déjà affecté à un appareil ou une cellule. Réaffecter les ID.")
        occupied.update(ids)
        count += size
        yield ident, ident + size - 1


def _fixtures(items, first_id, universe, address, *, preserve_ids=False, breaks=None):
    result = []
    for item, (ident, _) in zip(items, _id_ranges(items, first_id, preserve_ids), strict=True):
        if breaks is not None and (not item.multi or item.fixture is not None):
            raise ValueError("Les adresses supplémentaires sont réservées aux modes GDTF à plusieurs breaks")
        locations = ()
        if item.fixture:
            top = replace(item.fixture, ident=ident)
            hint = item.projection
            if preserve_ids and type(hint) is tuple and len(hint) == 2:
                source, original = hint
                if (isinstance(source, str) and re.fullmatch(r"Lanterne-GDTF-[0-9a-f]{64}\.gdtf", source)
                        and isinstance(original, ModeReport) and replace(item, projection=None) == original
                        and top.uuid == _project_uuid(ident, source, item.mode, item.blocks, item.multi)):
                    top = Fixture(ident, top.universe, top.address, top.profile, mode=top.mode, source=source)
            if item.multi:
                locations = item.addresses
        else:
            if type(address) is not int or not 1 <= address <= 512:
                raise ValueError("Adresse de départ invalide")
            top = Fixture(ident, universe, address, item.profile, mode=item.mode)
            if item.multi:
                count = item.departures
                numbers = range(2, count + 1)
                if (type(breaks) is not dict or len(breaks) != count - 1
                        or any(type(i) is not int or i not in numbers for i in breaks)):
                    raise ValueError(f"Indiquer les adresses de tous les breaks GDTF de 2 à {count}")
                locations = ((universe, address), *(breaks[i] for i in numbers))
        if item.multi and (len(locations) != item.departures or not 2 <= len(locations) <= 32
                           or any(type(t) is not tuple or len(t) != 2
                                  or type(t[0]) is not int or type(t[1]) is not int
                                  or not 1 <= t[0] <= 32768 or not 1 <= t[1] <= 512
                                  for t in locations)
                           or locations[0] != (top.universe, top.address)):
            raise ValueError("Un couple univers et adresse est requis par break")
        result.extend(_expand(top, item.blocks, locations))
    _validate_patch(result)
    return result


def mvr_fixtures(path: Path | bytes, first_id: int = 1, *, preserve_ids=False) -> list[Fixture]:
    """Expand each MVR device in XML order. Optionally reserve original numeric IDs."""
    if not isinstance(path, bytes) and Path(path).suffix.lower() != ".mvr":
        raise ValueError("Fichier MVR attendu")
    _, items = _parse(path, gdtf=False)
    return _fixtures(items, first_id, 1, 1, preserve_ids=preserve_ids)


def gdtf_fixtures(path: Path | bytes, first_id=1, universe=1, address=1, mode="",
                  *, breaks=None) -> list[Fixture]:
    """Choose one GDTF mode, assigning consecutive physical IDs and preserving cells."""
    if not isinstance(path, bytes) and Path(path).suffix.lower() != ".gdtf":
        raise ValueError("Fichier GDTF attendu")
    _, items = _parse(path, gdtf=True)
    if mode:
        items = [item for item in items if item.mode == mode]
    if len(items) != 1:
        raise ValueError("Indiquer le nom exact d’un mode GDTF unique")
    return _fixtures(items, first_id, universe, address, breaks=breaks)


def patch_commands(path: Path, first_id: int, universe: int, address: int,
                   mode: str = "") -> list[str]:
    if Path(path).suffix.lower() == ".gdtf":
        fixtures = gdtf_fixtures(path, first_id, universe, address, mode)
    else:
        if mode:
            raise ValueError("Les modes sont définis par la scène MVR")
        fixtures = mvr_fixtures(path, first_id)
    if any(f.dmx_break for f in fixtures):
        raise ValueError("Transfert de scène complet requis pour conserver les breaks")
    return [f.command for f in fixtures]
