"""Pure GDTF 1.2 and MVR 1.6 writers. Only original, generic Lanterne GDTF types are included."""
from collections.abc import Iterable
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from itertools import islice
import math
import re
from uuid import NAMESPACE_URL, uuid4, uuid5
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

if __package__:
    from .build_info import RELEASE
    from .profiles import BUILTINS, parse
    from .gdtf_cells import (Block, Cell, HeadBlock, PixelBlock, PixelBreak, _check_basis,
                             check_blocks, gdtf_name, position_text)
    from .exchange import (
        GDTF_ATTRIBUTES, IDENTITY, MB, Container, Fixture, _canonical,
        _checked_matrix, _compose, _distinct_uuid, _metres, _name, _number, _uuid,
        _validate_patch, _pixel_locations, _expand,
        _project_layer, _project_uuid, _project_digest, _PROJECT_START, _PROJECT_END,
    )
else:
    from build_info import RELEASE
    from profiles import BUILTINS, parse
    from gdtf_cells import (Block, Cell, HeadBlock, PixelBlock, PixelBreak, _check_basis,
                            check_blocks, gdtf_name, position_text)
    from exchange import (
        GDTF_ATTRIBUTES, IDENTITY, MB, Container, Fixture, _canonical,
        _checked_matrix, _compose, _distinct_uuid, _metres, _name, _number, _uuid,
        _validate_patch, _pixel_locations, _expand,
        _project_layer, _project_uuid, _project_digest, _PROJECT_START, _PROJECT_END,
    )


_GDTF = {attr: key for key, attr in reversed(GDTF_ATTRIBUTES.items())}
_FEATURES = {
    "Dimmer.Dimmer": ("DIM",),
    "Position.PanTilt": ("PAN", "TILT"),
    "Color.RGB": ("R", "G", "B", "W", "A", "LIME", "UV", "C", "M", "Y"),
    "Color.Color": ("COLOR", "COLOR2", "CTO", "CTB"),
    "Gobo.Gobo": ("GOBO", "GOBO2", "GOBOROT", "GOBOROT2"),
    "Beam.Beam": ("IRIS", "FROST", "PRISM", "PRISMROT", "SHUTTER", "STROBE"),
    "Focus.Focus": ("ZOOM", "FOCUS"),
    "Control.Control": ("CONTROL", "SPEED", "FAN"),
}
_FEATURE = {attr: label for label, attrs in _FEATURES.items() for attr in attrs}


def _xml(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _zip(entries):
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return out.getvalue()


def _mode_name(value, token):
    if not value:
        return token if token in BUILTINS else "Lanterne DMX"
    return gdtf_name(value)


def _pixel_frame(pose, pixels):
    """Keep M5 pixel poses exact, even with different floating-point sums."""
    _check_basis(pose)  # The head may have been moved since patch validation.
    # Keep the original direct references if the round trip is exact. Three
    # nonzero products can add differently across Python versions.
    if all(0.0 in axis for axis in zip(*pose[:3])):
        try:
            direct = [_relative(pose, pixel.matrix_m) for pixel in pixels]
        except ValueError:
            pass
        else:
            if all(_compose(pose, m) == p.matrix_m for m, p in zip(direct, pixels, strict=True)):
                return (), direct

    # Undo the shared head once. Gauss-Jordan column operations only combine
    # two columns at a time. A full inverse can leave tiny cross terms which
    # move the pixels and change the type UUID again at every re-import.
    steps = []
    axes = (*pose[:3], IDENTITY[3])

    def apply(columns):
        nonlocal axes
        step = _checked_matrix(columns)
        if step != IDENTITY:
            axes = _compose(axes, step)
            steps.append(step)

    for i in range(3):
        j = max(range(i, 3), key=lambda k: abs(axes[k][i]))
        for _ in range(2):  # One more scaling if the reciprocal rounded low.
            if not axes[j][i]:
                raise ValueError("Impossible de repositionner un appareil dans ce repère")
            scale = [list(c) for c in IDENTITY]
            scale[i], scale[j] = scale[j], scale[i]
            scale[i][j] = 1 / axes[j][i]
            apply(scale)
            if axes[i][i] == 1:
                break
            j = i
        clear = [list(c) for c in IDENTITY]
        for k in range(3):
            if k != i:
                clear[k][i] = -axes[k][i]
        apply(clear)
    if axes != IDENTITY:
        raise ValueError("Impossible de conserver le repère des pixels de cette tête M5")
    if pose[3] != IDENTITY[3]:
        steps.append((*IDENTITY[:3], tuple(-x for x in pose[3])))
    return steps, [b.matrix_m for b in pixels]


def _geometry(geometries, blocks, multi):
    # Reference names come from the patch. Generate distinct geometry names
    # even when a user has deliberately named a pixel Base or Emitter.
    names = {b.name for b in blocks if b.name}

    def unused(label):
        candidate = label
        n = 1
        while candidate in names:
            n += 1
            candidate = label + str(n)
        names.add(candidate)
        return candidate

    head = blocks[0] if blocks and isinstance(blocks[0], HeadBlock) else None
    base = head.name if head else unused("Base")
    pose = head.matrix_m if head else IDENTITY
    parent = ET.SubElement(geometries, "Geometry", Name=base, Model="Body", Position=position_text(pose))
    if multi and not isinstance(blocks[0], PixelBlock):
        for block in blocks:
            ET.SubElement(parent, "Geometry", Name=block.name, Model="Pixel",
                          Position=position_text(block.matrix_m))
        return base, {}
    if not blocks:
        return base, {}
    templates = {}
    pixels = [b for b in blocks if b.name and b is not head]
    frames, positions = _pixel_frame(pose, pixels) if head else ((), [b.matrix_m for b in pixels])
    for transform in frames:
        parent = ET.SubElement(parent, "Geometry", Name=unused("Frame"), Position=position_text(transform))
    for block, local in zip(pixels, positions, strict=True):
        if block.profile not in templates:
            geometry = unused("Emitter")
            templates[block.profile] = geometry
            ET.SubElement(geometries, "Geometry", Name=geometry, Model="Pixel",
                          Position=position_text(IDENTITY))
        ref = ET.SubElement(parent, "GeometryReference", Name=block.name,
                            Geometry=templates[block.profile], Position=position_text(local))
        number = block.number if isinstance(block, PixelBlock) else 1
        ET.SubElement(ref, "Break", DMXBreak=str(number), DMXOffset=str(block.offset))
    return base, templates


def _channels(parent, token, name, kind="1", shift=0):
    for attr, offsets in parse(token).items():
        key = _GDTF[attr]
        channel = ET.SubElement(parent, "DMXChannel", Geometry=name, DMXBreak=kind,
                                Offset=",".join(str(i + shift) for i in offsets))
        logical = ET.SubElement(channel, "LogicalChannel", Attribute=key)
        ET.SubElement(logical, "ChannelFunction", Name=key, Attribute=key,
                      DMXFrom="0/1", Default="0/1")


def _generic_block(block):
    # A reflected basis can give exact zeros a negative sign in _relative().
    # Both signs share one definition key. Give the UUID and XML the same
    # representation too, without rounding any nonzero component.
    pose = tuple(tuple(0.0 if x == 0.0 else x for x in row) for row in block.matrix_m)
    return replace(block, matrix_m=pose)


def _gdtf(token, mode, blocks=(), multi=False):
    if blocks:
        blocks = tuple(_generic_block(b) for b in blocks)
        layout = dict.fromkeys(attr for b in blocks for attr in parse(b.profile))
        kind = "breaks" if multi else "cells"
        signature = f"urn:lanterne:{kind}:v1:{(blocks, mode)!r}"
    else:
        layout = parse(token)
        signature = f"urn:lanterne:generic:v1:{token}:{mode}"
    for attr in layout:
        if attr not in _GDTF:
            raise ValueError(f"{attr} sans correspondance GDTF prise en charge")
    type_id = uuid5(NAMESPACE_URL, signature)
    title = "Lanterne " + (token if token in BUILTINS else type_id.hex[:12])
    root = ET.Element("GDTF", DataVersion="1.2")
    model = ET.SubElement(root, "FixtureType", Name=title, ShortName=title,
                          LongName=title, Manufacturer="Lanterne",
                          Description="Generic raw DMX layout", FixtureTypeID=str(type_id))
    definitions = ET.SubElement(model, "AttributeDefinitions")
    features = ET.SubElement(definitions, "FeatureGroups")
    attributes = ET.SubElement(definitions, "Attributes")
    groups = {}
    added = set()
    for attr in layout:
        feature = _FEATURE[attr]
        group, name = feature.split(".")
        if group not in groups:
            groups[group] = ET.SubElement(features, "FeatureGroup", Name=group, Pretty=group)
        if feature not in added:
            ET.SubElement(groups[group], "Feature", Name=name)
            added.add(feature)
        ET.SubElement(attributes, "Attribute", Name=_GDTF[attr], Pretty=attr, Feature=feature)
    # Generic reference volume in metres, without a vendor model or photometry.
    models = ET.SubElement(model, "Models")
    ET.SubElement(models, "Model", Name="Body",
                  Length="0.15", Width="0.15", Height="0.18", PrimitiveType="Cylinder")
    if blocks:
        ET.SubElement(models, "Model", Name="Pixel",
                      Length="0.025", Width="0.025", Height="0.01", PrimitiveType="Cube")
    base, templates = _geometry(ET.SubElement(model, "Geometries"), blocks, multi)
    dmx = ET.SubElement(ET.SubElement(model, "DMXModes"), "DMXMode",
                        Name=mode, Geometry=base, Description="Lanterne")
    channels = ET.SubElement(dmx, "DMXChannels")
    if multi and not isinstance(blocks[0], PixelBlock):
        for index, block in enumerate(blocks, 1):
            _channels(channels, block.profile, block.name, str(index))
    elif not blocks:
        _channels(channels, token, base)
    elif isinstance(blocks[0], HeadBlock):
        _channels(channels, blocks[0].profile, blocks[0].name)
    elif not blocks[0].name:
        _channels(channels, blocks[0].profile, base, shift=blocks[0].offset - 1)
    for profile, name in templates.items():
        _channels(channels, profile, name, "Overwrite")
    doc = _xml(root)
    if len(doc) > 4 * MB or sum(1 for _ in root.iter()) > 50000:
        raise ValueError("Description GDTF trop volumineuse")
    return _zip({"description.xml": doc})


def _matrix(node, matrix):
    def number(v):
        return repr(v).replace("e+", "e")
    ET.SubElement(node, "Matrix").text = "".join(
        "{" + ",".join(map(number, row)) + "}" for row in matrix)


def _local(fixture, world):
    target = _checked_matrix(fixture.matrix_m)
    original = _checked_matrix(fixture.matrix_source)
    if _metres(_compose(world, original)) == target:
        return original
    return _relative(world, target, scale=1000)


def _relative(world, target, *, scale=1):
    # A new or moved fixture supplies world coordinates. Express each vector
    # in the parent's basis, subtracting the parent's origin only for points.
    def cross(a, b):
        return (a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0])

    def dot(a, b):
        return sum(i*j for i, j in zip(a, b))

    u, v, w, origin = world
    dual = cross(v, w), cross(w, u), cross(u, v)
    det = dot(u, dual[0])
    if not math.isfinite(det) or not det:
        raise ValueError("Impossible de repositionner un appareil dans ce repère")
    translation = tuple(scale*x - y for x, y in zip(target[3], origin))
    local = _checked_matrix(tuple(tuple(dot(row, col)/det for col in dual)
                                  for row in (*target[:3], translation)))
    result = _compose(world, local)
    if scale == 1000:
        result = _metres(result)
    if any(not math.isclose(a, b, abs_tol=1e-10)
           for row, check in zip(result, target) for a, b in zip(row, check)):
        raise ValueError("Précision de repositionnement insuffisante")
    return local


def _parents(f):
    if not isinstance(f.groups, (tuple, list)) or len(f.groups) > 28:
        raise ValueError("Trop de groupes MVR imbriqués")
    if not f.parents:
        return (Container("Layer", f.layer or "Lanterne", "", IDENTITY),
                *(Container("GroupObject", name, "", IDENTITY) for name in f.groups))
    if (len(f.parents) > 29 or any(not isinstance(p, Container) for p in f.parents)
            or f.parents[0].kind != "Layer" or f.parents[0].name != f.layer
            or tuple(p.name for p in f.parents if p.kind == "GroupObject") != tuple(f.groups)):
        raise ValueError("Hiérarchie MVR incohérente")
    return f.parents


def _child_list(f, layers, branches, used, default_layer=None):
    children = layers
    world = IDENTITY
    for index, p in enumerate(_parents(f)):
        if default_layer and p == Container("Layer", "Lanterne", "", IDENTITY):
            p = default_layer
        kind = "GroupObject" if index else "Layer"
        if index and p.kind not in ("GroupObject", "Truss", "SceneObject", "Support",
                                    "VideoScreen", "Projector"):
            raise ValueError("Parent MVR inconnu")
        name = _name(p.name) if p.name else ""
        matrix = _checked_matrix(p.matrix_source)
        if not index and (matrix[:3] != IDENTITY[:3] or matrix[3][:2] != (0., 0.)):
            raise ValueError("Élévation de calque MVR incorrecte")
        world = _compose(world, matrix)
        key = (children, _uuid(p.uuid), name if not p.uuid else "")
        if key not in branches:
            uid = _distinct_uuid(p.uuid or str(uuid4()), used)
            node = ET.SubElement(children, kind, name=name, uuid=uid)
            _matrix(node, matrix)
            branches[key] = (p, ET.SubElement(node, "ChildList"))
        parent, children = branches[key]
        if p != parent:
            raise ValueError("Deux définitions du même parent MVR")
    return children, world


def _assembly(anchor, rows):
    if any(f.dmx_break for f in rows):
        if any(f.dmx_break is None for f in rows):
            raise ValueError("L’ancre d’un break est réutilisée par un autre appareil")
        # _validate_patch has already checked completeness, names, ID order,
        # child identities and each independent footprint.
        rows.sort(key=lambda f: f.dmx_break.index)
        head = rows[0]
        body = _body(head)
        blocks = []
        for f in rows:
            relative = _checked_matrix(f.dmx_break.matrix_m)
            target = _checked_matrix(f.matrix_m)
            if _compose(body, relative) != target:
                relative = _relative(body, target)
            section = f.dmx_break
            profile = _canonical(parse(f.profile))
            if isinstance(section, PixelBreak):
                cls = HeadBlock if section.is_head else PixelBlock
                blocks.append(cls(profile, section.offset, section.name, relative, section.number))
            else:
                blocks.append(Block(profile, 1, section.name, relative))
        locations = (_pixel_locations(rows) if isinstance(head.dmx_break, PixelBreak)
                     else tuple((f.universe, f.address) for f in rows))
        return replace(head, matrix_m=body, dmx_break=None), tuple(blocks), locations
    if any(f.cell is None for f in rows):
        if len(rows) == 1:
            return rows[0], (), ()
        raise ValueError("Ancre de cellule réutilisée par un projecteur simple")
    rows.sort(key=lambda f: f.cell.index)
    head = rows[0]
    first, count = head.cell.index, head.cell.count
    if first not in (0, 1) or len(rows) != count + 1 - first:
        raise ValueError(f"Matrice {anchor} incomplète")
    base = head.address - head.cell.offset + 1
    if base < 1:
        raise ValueError("Origine de matrice hors univers")
    if first == 0:
        body = _checked_matrix(head.matrix_m)
    else:
        # No invented common channel. The first pixel holds the original
        # MVR body transform, separately from the pixel's own world matrix.
        body = _body(head)
    names, blocks = set(), []
    for n, f in enumerate(rows):
        cell = f.cell
        if cell.index != first + n or f.ident != anchor + n or cell.count != count:
            raise ValueError(f"Ordre ou ID incohérent dans la matrice {anchor}")
        if f.universe != head.universe or f.address != base + cell.offset - 1:
            raise ValueError(f"Réaffectation partielle de la matrice {anchor}")
        if n and (f.name not in ("", cell.name) or f.uuid or f.mode or f.source or f.parents
                  or f.layer or f.groups or f.original_id or f.original_numeric_id
                  or f.unit_number or _checked_matrix(f.matrix_source) != IDENTITY):
            raise ValueError("Métadonnées MVR supplémentaires sur une cellule")
        relative = _checked_matrix(cell.matrix_m)
        target = _checked_matrix(f.matrix_m)
        layout = parse(f.profile)
        if cell.index == 0:
            if cell.name != "" or relative != IDENTITY or min(map(min, layout.values())) != 1:
                raise ValueError("Bloc de canaux communs incohérent")
        else:
            name = gdtf_name(cell.name)
            if name in names:
                raise ValueError("Nom de cellule répété")
            names.add(name)
            if _compose(body, relative) != target:
                relative = _relative(body, target)
        blocks.append(Block(_canonical(layout), cell.offset, cell.name, relative))
    check_blocks(blocks)
    return replace(head, address=base, matrix_m=body, cell=None), tuple(blocks), ()


def _body(head):
    parent = IDENTITY
    for item in _parents(head):
        parent = _compose(parent, _checked_matrix(item.matrix_source))
    return _metres(_compose(parent, _checked_matrix(head.matrix_source)))


def _devices(fixtures, projections=None):
    fixtures = list(islice(fixtures, 1025))
    _validate_patch(fixtures)
    if any(",RESERVED=" in f.profile for f in fixtures):
        raise ValueError("Export MVR indisponible pour les modes avec des canaux réservés en fin de profil.")
    groups = {}
    for f in fixtures:
        anchor = f.dmx_break.anchor if f.dmx_break else f.ident
        if (c := f.cell) is not None:
            if (not isinstance(c, Cell) or any(type(i) is not int for i in
                    (c.anchor, c.index, c.count, c.offset))
                    or not 1 <= c.anchor <= 65535 or not 0 <= c.index <= c.count
                    or not 1 <= c.count <= 512 or not 1 <= c.offset <= 512):
                raise ValueError("Description de cellule invalide")
            anchor = c.anchor
        groups.setdefault(anchor, []).append(f)
    devices = []
    for anchor, rows in groups.items():
        f, blocks, locations = _assembly(anchor, rows)
        devices.append((f, blocks, locations))
        if projections is None or len(blocks) < 2 or not f.mode or not isinstance(f.source, str):
            continue
        source = re.fullmatch(r"Lanterne-GDTF-([0-9a-f]{64})\.gdtf", f.source)
        if (source and f == Fixture(anchor, f.universe, f.address, f.profile, mode=f.mode, source=f.source)
                and rows == _expand(f, blocks, locations)):
            projections[anchor] = source[1]
    return devices


def _definition(f, blocks, addresses):
    token = "" if blocks else _canonical(parse(f.profile))
    return token, _mode_name(f.mode, token), blocks, bool(addresses)


def gdtf_bytes(fixtures: Iterable[Fixture]) -> bytes:
    """Write exactly one complete device as an original GDTF, without patch bases."""
    devices = _devices(fixtures)
    if len(devices) != 1:
        raise ValueError("Un seul appareil complet est attendu par GDTF")
    return _gdtf(*_definition(*devices[0]))


def _numbering(f):
    """Only the validated anchor carries scene numbers. Units are independent of patch IDs."""
    current = str(f.ident)
    label, source, unit = f.original_id, f.original_numeric_id, f.unit_number
    if not all(isinstance(x, str) for x in (label, source, unit)):
        raise ValueError("Numérotation MVR invalide")
    # Same source and limits as « Conserver les ID » on import.
    if source in ("", "0"):
        source = label
    try:
        same = _number(source, 65535) == f.ident
    except ValueError:
        same = False
    if not same or not label or (label.isdecimal() and label.lstrip("0") != current):
        label = current
    # Older single-break scenes also allow non-integer units in the journal.
    if not re.fullmatch(r"[+-]?[0-9]{1,255}", unit):
        unit = current
    return _name(label), unit


def _project_defaults(devices, projections):
    if not projections:
        return None, {}, b""
    records = b" ".join(f"{i}:{h}".encode("ascii") for i, h in sorted(projections.items()))
    layer = _project_layer(records)
    ids = {f.ident: _project_uuid(f.ident, f.source, f.mode, blocks, bool(locations))
           for f, blocks, locations in devices if f.ident in projections}
    reserved = {layer.uuid, *ids.values()}
    # An earlier generic import may already own one of these identities. Keep
    # every explicit UUID and fall back to the original export in that case.
    for f, _, _ in devices:
        if (_uuid(f.uuid) in reserved
                or any(p != layer and _uuid(p.uuid) in reserved for p in _parents(f))):
            return None, {}, b""
    return layer, ids, records


def mvr_bytes(fixtures: Iterable[Fixture]) -> bytes:
    """Build a new MVR archive solely from patch and placement metadata."""
    projections = {}
    devices = _devices(fixtures, projections)
    default, projected_ids, records = _project_defaults(devices, projections)
    root = ET.Element("GeneralSceneDescription", verMajor="1", verMinor="6",
                      provider="Lanterne", providerVersion=RELEASE)
    layers = ET.SubElement(ET.SubElement(root, "Scene"), "Layers")
    used, specs, branches, entries = set(), {}, {}, {}
    for f, blocks, locations in devices:
        key = _definition(f, blocks, locations)
        mode = key[1]
        if key not in specs:
            if len(specs) == 128:
                raise ValueError("Trop de types GDTF distincts")
            ref = f"Lanterne_{len(specs)+1:03}.gdtf"
            entries[ref] = _gdtf(*key)
            specs[key] = ref
        children, world = _child_list(f, layers, branches, used, default)
        name = _name(f.name or f"Appareil {f.ident}")
        uid = _distinct_uuid(f.uuid or projected_ids.get(f.ident) or str(uuid4()), used)
        node = ET.SubElement(children, "Fixture", name=name, uuid=uid)
        _matrix(node, _local(f, world))
        ET.SubElement(node, "GDTFSpec").text = specs[key]
        ET.SubElement(node, "GDTFMode").text = mode
        label, unit = _numbering(f)
        ET.SubElement(node, "FixtureID").text = label
        ET.SubElement(node, "FixtureIDNumeric").text = str(f.ident)
        ET.SubElement(node, "UnitNumber").text = unit
        addresses = ET.SubElement(node, "Addresses")
        # Integer form is understood by both the MVR text and its published XSD.
        for index, (u, a) in enumerate(locations or ((f.universe, f.address),)):
            number = (u - 1) * 512 + a
            ET.SubElement(addresses, "Address", {"break": str(index)}).text = str(number)
    data = _xml(root)
    nodes = sum(1 for _ in root.iter())
    if len(data) > 4 * MB or nodes > 50000:
        raise ValueError("Description MVR trop volumineuse")
    if records and nodes + 2 <= 50000:
        types = {name: sha256(raw).digest() for name, raw in entries.items()}
        digest = _project_digest(data, types, records)
        extra = _PROJECT_START + digest + b" " + records + _PROJECT_END
        if len(data) + len(extra) <= 4 * MB:
            data = data.replace(b"<Scene>", extra + b"<Scene>", 1)
    return _zip({"GeneralSceneDescription.xml": data, **entries})
