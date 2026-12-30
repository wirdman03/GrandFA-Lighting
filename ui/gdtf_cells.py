"""Géométries répétées d’un mode GDTF, sans ressources ni canaux implicites."""
from dataclasses import dataclass, replace
from decimal import Decimal
import math
import re

if __package__:
    from .profiles import ADDITIVE, span
else:
    from profiles import ADDITIVE, span

Vector = tuple[float, float, float]
Matrix = tuple[Vector, Vector, Vector, Vector]
IDENTITY: Matrix = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.), (0., 0., 0.))


@dataclass(frozen=True)
class Cell:
    """Ancre de l’appareil, rang XML (0 pour les canaux communs) et pose locale."""
    anchor: int
    index: int
    count: int
    offset: int
    name: str
    matrix_m: Matrix = IDENTITY


@dataclass(frozen=True)
class DmxBreak:
    """Départ DMX direct du corps. Son adresse ne dépend pas des autres départs."""
    anchor: int
    index: int
    count: int
    name: str
    matrix_m: Matrix = IDENTITY

    def check(self, ident):
        if (any(type(n) is not int for n in (self.anchor, self.index, self.count, ident))
                or not 2 <= self.count <= 32 or not 1 <= self.index <= self.count
                or not 1 <= self.anchor <= 65536 - self.count
                or ident != self.anchor + self.index - 1):
            raise ValueError(f"Ancre, rang ou taille de break incorrect pour l’ID {ident}")
        gdtf_name(self.name)
        _checked_matrix(self.matrix_m)


@dataclass(frozen=True)
class PixelBreak:
    """M4/M5. Global ID rank and one-based offset within this departure."""
    anchor: int
    index: int
    count: int
    number: int
    total: int
    offset: int
    name: str
    matrix_m: Matrix = IDENTITY
    headed: bool = False

    @property
    def is_head(self):
        return self.headed and self.index == 1

    def check(self, ident):
        if (any(type(n) is not int for n in (self.anchor, self.index, self.count, self.number,
                                             self.total, self.offset, ident))
                or not 2 <= self.total <= 32 or not self.total < self.count <= 512
                or not 1 <= self.index <= self.count or not 1 <= self.number <= self.total
                or not 1 <= self.offset <= 512 or not 1 <= self.anchor <= 65536 - self.count
                or ident != self.anchor + self.index - 1):
            raise ValueError(f"Ancre, rang, départ ou offset de bloc invalide pour l’ID {ident}")
        if (type(self.headed) is not bool or self.headed and
                (self.index <= 2 and self.number != 1 or self.index == 1 and self.offset != 1)):
            raise ValueError("M5 exige une tête à l’offset 1 et un pixel sur le premier break")
        gdtf_name(self.name)
        matrix = _checked_matrix(self.matrix_m)
        if self.is_head:
            _check_basis(matrix)


def _check_basis(matrix, label="tête"):
    # The generic GDTF repositions all references relative to this geometry.
    u, v, w, _ = matrix
    det = (u[0] * (v[1]*w[2]-v[2]*w[1]) + u[1] * (v[2]*w[0]-v[0]*w[2])
           + u[2] * (v[0]*w[1]-v[1]*w[0]))
    if not det or not math.isfinite(det):
        raise ValueError(f"Repère de {label} non inversible")


@dataclass(frozen=True)
class Block:
    """One contiguous profile interval, before the selection of an operator ID."""
    profile: str
    offset: int
    name: str = ""
    matrix_m: Matrix = IDENTITY


@dataclass(frozen=True)
class PixelBlock(Block):
    number: int = 1


@dataclass(frozen=True)
class HeadBlock(PixelBlock):
    """M5 direct channels on the first break, never a reference."""


def _checked_matrix(matrix):
    if (not isinstance(matrix, (tuple, list)) or len(matrix) != 4
            or any(not isinstance(row, (tuple, list)) or len(row) != 3 for row in matrix)):
        raise ValueError("Matrice attendue en quatre triplets")
    try:
        if any(type(v) not in (float, int) or not math.isfinite(v) for row in matrix for v in row):
            raise ValueError("Matrice non finie")
        return tuple(tuple(float(v) for v in row) for row in matrix)
    except OverflowError as exc:
        raise ValueError("Matrice hors limites") from exc


def _compose(parent, local):
    # u, v and w are basis vectors in the parent frame. Only the origin
    # receives the parent's translation. Both operands must use the same unit.
    return _checked_matrix(tuple(
        tuple(sum(row[k] * parent[k][axis] for k in range(3))
              + (parent[3][axis] if i == 3 else 0.) for axis in range(3))
        for i, row in enumerate(local)))


def gdtf_name(value):
    # GDTF Annex C, common whitelist for geometry and mode names.
    extra = ' "#%\'()*+-/:;<=>@_' + chr(96)
    if (not isinstance(value, str) or not value.strip() or len(value) > 256
            or not value.isprintable() or any(ord(c) < 128 and not c.isalnum()
                                               and c not in extra for c in value)):
        raise ValueError("Nom incompatible avec GDTF")
    return value


def _position(value):
    if value is None:
        return IDENTITY
    if len(value) > 4096 or not re.fullmatch(r"(?:\s*\{[^{}]*\}){4}\s*", value):
        raise ValueError("Position GDTF attendue en quatre lignes de quatre nombres")
    rows = []
    for raw in re.findall(r"\{([^{}]*)\}", value):
        parts = [v.strip() for v in raw.split(",")]
        if len(parts) != 4 or not all(re.fullmatch(
                r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", v)
                for v in parts):
            raise ValueError("Ligne de position GDTF incorrecte")
        rows.append(tuple(map(float, parts)))
    if rows[3] != (0., 0., 0., 1.):
        raise ValueError("Transformation GDTF non affine")
    # GDTF stores four rows. The desk uses three basis columns and the origin.
    return _checked_matrix(tuple(zip(*rows[:3])))


def position_text(matrix):
    rows = zip(*_checked_matrix(matrix))
    # The published GDTF XSD expects plain decimals, even for a tiny rotation.
    text = "".join("{" + ",".join(format(Decimal(repr(x)), "f") for x in row) + "}"
                   for row in rows) + "{0,0,0,1}"
    if len(text) > 4096:
        raise ValueError("Position GDTF trop longue à représenter sans perte")
    return text


def _bindings(reference):
    if (set(reference.attrib) - {"Name", "Position", "Geometry", "Model"}
            or (reference.text or "").strip() or not 1 <= len(reference) <= 32):
        raise ValueError("Une référence de cellule doit définir un seul Break par départ (1 à 32)")
    entries = []
    explicit = True
    for node in reference:
        if (node.tag != "Break" or len(node) or (node.text or "").strip() or (node.tail or "").strip()
                or set(node.attrib) - {"DMXBreak", "DMXOffset"}
                or not re.fullmatch(r"[1-9]|[12][0-9]|3[0-2]", node.get("DMXBreak", "1"))):
            raise ValueError("Numéro de break GDTF de 1 à 32 attendu")
        number = int(node.get("DMXBreak", "1"))
        explicit = explicit and len(node.attrib) == 2
        if len(reference) > 1 and (not explicit or entries and number <= entries[-1][0]):
            raise ValueError("Départs en ordre croissant avec un seul Break explicite par numéro")
        match = re.fullmatch(r"(?:1\.)?([0-9]{1,9})", node.get("DMXOffset", "1"))
        if not match or not 1 <= int(match[1]) <= 512:
            raise ValueError("DMXOffset hors du premier univers")
        entries.append((number, int(match[1])))
    return tuple(entries), explicit


def _physical(layout, canonical, name="", pose=IDENTITY):
    # These offsets are relative to the body. Retain the start even when
    # a dimmer/control section follows rather than precedes all pixels.
    first = min(min(offsets) for offsets in layout.values())
    reduced = {k: tuple(i - first + 1 for i in offsets) for k, offsets in layout.items()}
    return Block(canonical(reduced), first, name, pose)


def check_blocks(blocks):
    used = 0
    for block in blocks:
        width = span(block.profile)
        if type(block.offset) is not int or not 1 <= block.offset <= 513 - width:
            raise ValueError("Débordement de cellule hors de l’univers")
        mask = ((1 << width) - 1) << (block.offset - 1)
        collision = used & mask
        if collision:
            raise ValueError(f"Collision de cellules à l’offset {(collision & -collision).bit_length()}")
        used |= mask


def check_common_modules(blocks, geometries):
    """Check the flat M2 representation also on catalogue reload."""
    children = blocks if blocks[0].name else blocks[1:]
    if not any(" / " in b.name for b in children):
        if any(b.name in geometries for b in children):
            raise ValueError("Nom de référence confondu avec une géométrie")
        return
    groups = {}
    current = None
    for b in children:
        path = b.name.split(" / ")
        if len(path) != 2 or any(not p or "/" in p or p != p.strip() or p in geometries for p in path):
            raise ValueError("Chemin de pixel conditionnel ambigu")
        module, leaf = path
        if module != current:
            if module in groups:
                raise ValueError("Pixels non consécutifs dans un module")
            current = module
            groups[module] = []
            origin = b.offset
        _check_basis(b.matrix_m, "pixel")
        groups[module].append((leaf, b.offset-origin, b.profile))
    first = next(iter(groups.values()))
    if (len(first) < 2 or any(leaf in groups for leaf, _, _ in first)
            or any(group != first for group in groups.values())):
        raise ValueError("Modules conditionnels de pixels différents ou incomplets")


def head_roles(blocks, geometries, first):
    """M2 in depth-first order. The local control block may follow its pixels."""
    common = int(not blocks[0].name)
    roles = ["common"] * common
    modules = {}
    current, origin = None, 0
    for block in blocks[common:]:
        path = block.name.split(" / ")
        if (len(path) > 2 or any(not s or "/" in s or s.strip() != s or s in geometries
                                 for s in path)):
            raise ValueError("Chemin de tête ou de pixel ambigu")
        _check_basis(block.matrix_m, "tête répétée ou pixel")
        position_text(block.matrix_m)  # The generic export writes one pose per block.
        if len(path) == 1:
            current = path[0]
            if current in modules or block.offset < first:
                raise ValueError("Tête répétée en double ou origine hors de l’univers")
            # _physical trims the leading gap before the module controls.
            # A leaf, in contrast, retains all its local offsets.
            origin = block.offset - first + 1
            modules[current] = []
            roles.append("head")
        else:
            if path[0] != current or block.offset < origin:
                raise ValueError("Pixel hors de sa tête ou avant son origine")
            modules[current].append((path[1], block.offset-origin+1))
            roles.append("pixel")
    if len(modules) < 2:
        raise ValueError("Au moins deux têtes de même modèle attendues")
    pattern = next(iter(modules.values()))
    if (not pattern or any(name in modules for name, _ in pattern)
            or any(values != pattern for values in modules.values())):
        raise ValueError("Ordre, noms ou décalages des pixels différents entre têtes")
    return roles


@dataclass(frozen=True)
class _Reference:
    name: str
    target: str
    bindings: tuple[tuple[int, int], ...]  # (break number, one-based offset)
    explicit: bool
    matrix_m: Matrix

    @property
    def _single(self):
        # Only passive branches have multiple bindings. All consumers of
        # a physical section must still see a single resolved departure.
        if len(self.bindings) != 1:
            raise ValueError("Un bloc physique doit définir un seul Break")
        return self.bindings[0]

    @property
    def number(self):
        return self._single[0]

    @property
    def offset(self):
        return self._single[1]


class Geometries:
    """Resolve static reference instances by mode, never by global XML proximity."""

    _parts = frozenset(("Geometry", "Axis", "Beam", "Display", "FilterBeam", "FilterColor",
                        "FilterGobo", "FilterShaper", "Structure", "Support", "Magnet"))

    def __init__(self, fixture):
        containers = fixture.findall("Geometries")
        if (len(containers) != 1 or len(fixture.findall(".//GeometryReference"))
                != len(containers[0].findall(".//GeometryReference"))):
            raise ValueError("Référence hors de la liste Geometries")
        self.roots = {}
        self.owners = {}
        self.order = {}
        self.beams = set()
        self.placements = {}
        self.references = {}
        self.coverage = {}
        self.non_panel_roots = set()
        self.errors = {}
        self.names = set()
        for top in containers[0]:
            root = gdtf_name(top.get("Name"))
            if root in self.roots or top.tag == "GeometryReference":
                raise ValueError("Géométrie racine ambiguë")
            self.roots[root] = top
            self.references[root] = []
            # Reject duplicate owners globally, even when only one mode visits
            # the second definition. Other incompatibilities are mode-specific.
            for part in top.iter():
                if part.tag in self._parts or part.tag == "GeometryReference":
                    name = gdtf_name(part.get("Name"))
                    if name in self.names:
                        raise ValueError(f"Nom de géométrie répété · {name}")
                    self.names.add(name)
            try:
                self._visit(top, root, IDENTITY)
            except ValueError as exc:
                self.errors[root] = str(exc)

    def _visit(self, node, root, parent):
        pose = _compose(parent, _position(node.get("Position")))
        name = node.get("Name")
        if node.tag == "GeometryReference":
            if len(self.references[root]) == 512:
                raise ValueError("Plus de 512 références de cellules")
            target = gdtf_name(node.get("Geometry"))
            self.references[root].append(_Reference(name, target, *_bindings(node), pose))
            return
        if node.tag not in self._parts:
            raise ValueError(f"Type de géométrie non pris en charge · {node.tag}")
        if node.tag not in ("Geometry", "Beam"):
            self.non_panel_roots.add(root)
        self.order[name] = len(self.owners)
        self.owners[name] = root
        if node.tag == "Beam" and name != root:
            self.beams.add(name)
        self.placements[name] = pose
        first = len(self.references[root])
        for child in node:
            self._visit(child, root, pose)
        if node.tag == "Geometry" and len(self.references[root]) > first:
            self.coverage[name] = len(self.references[root]) - first

    def _root(self, name):
        if name not in self.roots:
            raise ValueError("Géométrie de premier niveau introuvable")
        if name in self.errors:
            raise ValueError(self.errors[name])

    def multiple_reference_breaks(self, root):
        self._root(root)
        return any(len(r.bindings) > 1 or r.number != 1 for r in self.references[root])

    def nested_references(self, root):
        return any(self.references.get(ref.target) for ref in self.references[root])

    def has_head_breaks(self, root, reports):
        """Keep every previously valid single-block emitter on its old path."""
        targets = {r.target for r in self.references[root]}
        by_owner = {}
        for ch in reports:
            owner = self.owners.get(ch.geometry)
            if owner in targets:
                by_owner.setdefault(owner, []).append(ch)
        conditional = any(ch.condition for ch in reports)
        for name, group in by_owner.items():
            if not any(ch.geometry == name for ch in group):
                continue
            if self.references[name]:
                return True  # Previously rejected as non-passive.
            if (any(ch.geometry in self.beams for ch in group)
                    and (conditional or len({ch.target for ch in group}) < len(group)
                         or len({self.placements[ch.geometry] for ch in group}) > 1)):
                return True
        return False

    def head_breaks(self, root, reports, canonical, reserve):
        """One emitting head with local controls and its own beams per reference."""
        refs = self.references[root]
        numbers = {r.number for r in refs}
        if (self.roots[root].tag != "Geometry" or any(n.tag != "GeometryReference" for n in self.roots[root])
                or not 2 <= len(numbers) <= 32 or numbers != set(range(1, len(numbers)+1))
                or not all(r.explicit for r in refs)):
            raise ValueError("Têtes répétées sur des breaks explicites de 1 à N attendues")
        self._preflight(root, dict.fromkeys(self.owners.get(c.geometry) for c in reports),
                        reserve, multiple=True)
        sources = {}
        for i, ch in enumerate(reports):
            sources.setdefault(ch.geometry, []).append(i)
        models = {}
        for name in dict.fromkeys(r.target for r in refs):
            model = self.roots[name]
            if model.tag != "Geometry" or not len(model):
                raise ValueError("Tête intermédiaire avec pixels attendue sur chaque départ")
            if all(n.tag == "Beam" and not len(n) for n in model):
                # These direct children are part of the head's address space.
                # They do not add a second offset or an implicit DMX break.
                models[name] = tuple((n.get("Name"), n.get("Name"), 1, None,
                                      self.placements[n.get("Name")]) for n in model)
            elif all(n.tag == "GeometryReference" for n in model):
                leaves = self.references[name]
                if any(not r.explicit or self.roots[r.target].tag not in ("Beam", "Geometry")
                       or len(self.roots[r.target]) for r in leaves):
                    raise ValueError("Sous-référence terminale et break explicite attendus")
                models[name] = tuple((r.name, r.target, r.offset, r.number, r.matrix_m) for r in leaves)
            else:
                raise ValueError("Une seule couche de Beam ou de références par tête attendue")

        # _preflight has already counted every reference. Bill direct beams
        # separately, once per instance, before materializing the expanded plan.
        reserve(sum(len(models[r.target]) for r in refs if not self.references[r.target]))
        total = int(root in sources) + sum(1+len(models[r.target]) for r in refs)
        if total > 512:
            raise ValueError("Plus de 512 blocs après expansion des têtes")

        blocks, groups, used, names = [], [], set(), set()
        count = 0

        def emit(model, label, number, offset, pose, *, direct=False, trim=False):
            nonlocal count
            if (not all(s and s.strip() == s and "/" not in s for s in label)
                    or (name := gdtf_name(" / ".join(label))) in names):
                raise ValueError("Chemin de tête ou de faisceau ambigu")
            names.add(name)
            _check_basis(pose, "tête ou faisceau")
            position_text(pose)
            indices = sources.get(model)
            if not indices:
                raise ValueError(f"Bloc sans commande propre · {name}")
            count += len(indices)
            if count > 512:
                raise ValueError("Plus de 512 canaux physiques après expansion des têtes")
            layout = {reports[i].target: reports[i].offsets for i in indices}
            kind = "1" if direct else "Overwrite"
            if (len(layout) != len(indices) or any(reports[i].dmx_break != kind for i in indices)):
                raise ValueError(f"Attribut répété ou DMXBreak incompatible · {name}")
            if direct:
                if min(map(min, layout.values())) != 1:
                    raise ValueError("Le commun M5 doit occuper le premier octet du break 1")
            elif not (ADDITIVE | {"DIM"}).intersection(layout):
                raise ValueError(f"Bloc sans gradateur ni couleur additive · {name}")
            section = _physical(layout, canonical) if trim else Block(canonical(layout), 1)
            cls = HeadBlock if direct else PixelBlock
            blocks.append(cls(section.profile, offset+section.offset-1, name, pose, number))
            groups.append(tuple(indices))
            used.add(model)

        if root in sources:
            emit(root, (root,), 1, 1, self.placements[root], direct=True)
        for ref in sorted(refs, key=lambda r: r.number):
            emit(ref.target, (ref.name,), ref.number, ref.offset, ref.matrix_m, trim=True)
            for name, target, offset, number, pose in models[ref.target]:
                if number is not None and number != ref.number:
                    raise ValueError("Même break explicite attendu sur la tête et ses pixels")
                emit(target, (ref.name, name), ref.number, ref.offset+offset-1,
                     _compose(ref.matrix_m, pose), trim=number is None)
        if used != sources.keys():
            raise ValueError("Canal étranger aux modèles de tête et de pixel")
        for number in numbers:
            check_blocks(b for b in blocks if b.number == number)
        return tuple(blocks), tuple(groups)

    def _pixel_paths(self, root, reports, reserve, *, strict_names):
        """Accumulate passive offsets by invariant break, never by XML position."""
        owners = dict.fromkeys(self.owners.get(ch.geometry) for ch in reports)
        self._preflight(root, owners, reserve, multiple=True)
        paths = []
        names = {ch.geometry for ch in reports if self.owners.get(ch.geometry) == root}

        def descend(ref, path, incoming, parent):
            if (not ref.explicit or
                    incoming is not None and any(n not in incoming for n, _ in ref.bindings)):
                raise ValueError("Même break explicite attendu à chaque niveau du module")
            if strict_names and ("/" in ref.name or ref.name != ref.name.strip()):
                raise ValueError("Nom de module ou de pixel ambigu")
            label = path + " / " + ref.name if path else ref.name
            if len(label) > 256:
                raise ValueError("Nom de cellule composé de plus de 256 caractères")
            shifts = {n: (incoming[n] if incoming is not None else 0) + offset - 1
                      for n, offset in ref.bindings}
            if max(shifts.values()) >= 512:
                raise ValueError(f"Débordement de cellule hors de l’univers · {label}")
            pose = _compose(parent, ref.matrix_m)
            children = self.references[ref.target]
            if children:
                if ref.target in owners:
                    raise ValueError("Canal direct dans un module intermédiaire de pixels")
                used = set()
                for child in children:
                    descend(child, label, shifts, pose)
                    used.update(n for n, _ in child.bindings)
                if used != shifts.keys():
                    raise ValueError(f"Départ sans pixel dans le module · {label}")
            else:
                if label in names:
                    raise ValueError(f"Nom de cellule composé ambigu · {label}")
                names.add(label)
                number = ref.number
                binding = ((number, shifts[number] + 1),)
                paths.append(replace(ref, name=label, bindings=binding, matrix_m=pose))

        for ref in self.references[root]:
            descend(ref, "", None, IDENTITY)
        return paths

    def reference_breaks(self, root, reports, canonical, reserve, reserve_ranges=None):
        """Resolve a single output interval per pixel, preserving fixed break numbers."""
        self._root(root)
        refs = self.references[root]
        numbers = {n for ref in refs for n, _ in ref.bindings}
        if not 2 <= len(numbers) <= 32 or numbers != set(range(1, len(numbers) + 1)):
            raise ValueError("Série complète de breaks de 1 à N attendue (2 à 32)")
        # GDTF 1.2 tables 49 and 58. Overwrite applies only to the
        # referenced geometries. Emit the direct section exactly once.
        direct = [ch for ch in reports if self.owners.get(ch.geometry) == root]
        pixel_conditions = not direct and any(ch.condition for ch in reports)
        if not all(r.explicit for r in refs):
            raise ValueError("Chaque break exige DMXBreak et DMXOffset explicites")
        nested = self.nested_references(root)
        # GDTF 1.2 tables 48, 49 and 58. Each terminal reference resolves
        # Overwrite for that instance only. Passive ancestors carry offsets
        # keyed by this number. Never infer a renumbering by child position.
        grouped = any(len(ref.bindings) > 1 for ref in refs)
        passive = nested and not direct and not pixel_conditions
        fixed = passive and all(ch.dmx_break != "Overwrite" for ch in reports)
        assigned = passive and all(ch.dmx_break == "Overwrite" for ch in reports)
        if grouped and not (fixed or assigned):
            raise ValueError("Un seul Break par pixel, plusieurs seulement sur un module passif "
                             "à canaux tous fixes ou tous Overwrite")
        if nested:
            refs = self._pixel_paths(root, reports, reserve, strict_names=fixed or grouped)
        else:
            reserve(len(refs) + int(bool(direct)), len(refs))
        pixels = bool(direct) or len(numbers) < len(refs)
        blocks, pending = [], []
        if direct:
            name = direct[0].geometry
            if any(ch.dmx_break != "1" or ch.geometry != name for ch in direct):
                raise ValueError("Tête commune attendue sur une seule géométrie du break 1")
            # A sibling controller or a parent covering only some pixels
            # cannot safely be promoted to a common parent on re-export.
            if self.coverage.get(name) != len(self.references[root]):
                raise ValueError("La tête commune doit contenir toutes les références de pixels")
            layout = {ch.target: ch.offsets for ch in direct}
            if len(layout) != len(direct):
                raise ValueError("Attribut répété dans la tête commune")
            if not any(1 in offsets for offsets in layout.values()):
                raise ValueError("Le profil de tête doit occuper le premier octet du break 1")
            _check_basis(self.placements[name])
            position_text(self.placements[name])
            blocks.append(HeadBlock(canonical(layout), 1, name, self.placements[name]))
        targets = dict.fromkeys(ref.target for ref in refs).keys()
        for target in targets:
            self._root(target)
            if self.placements[target] != IDENTITY:
                raise ValueError("Position non neutre de la géométrie réutilisée")
        wiring = {}
        if fixed:
            for ref in refs:
                if wiring.setdefault(ref.target, ref.number) != ref.number:
                    raise ValueError(f"Départs incompatibles sur le même modèle fixe · {ref.target}")
        sources, positions = {}, {}
        for channel in reports:
            top = self.owners.get(channel.geometry)
            if top == root:
                continue
            if fixed:
                if (top not in wiring or channel.dmx_break != str(wiring[top])
                        or channel.target not in ADDITIVE | {"DIM"}):
                    raise ValueError(f"Canal de pixel incompatible avec son départ fixe · {channel.geometry}")
            elif top not in targets or channel.dmx_break != "Overwrite":
                raise ValueError("Seuls les canaux Overwrite des références de chaque break sont admis")
            pose = self.placements[channel.geometry]
            if positions.setdefault(top, pose) != pose:
                raise ValueError("Plusieurs positions pour les canaux d’une cellule")
            source = sources.setdefault(top, {})
            if channel.target in source:
                raise ValueError(f"Attribut répété dans une géométrie · {channel.target}")
            source[channel.target] = channel
        if targets != sources.keys():
            raise ValueError("Géométrie référencée sans canaux DMX")
        if len(direct) + sum(len(sources[r.target]) for r in refs) > 512:
            raise ValueError("Plus de 512 canaux DMX dans l’ensemble des breaks")
        for ref in sorted(refs, key=lambda r: r.number):
            source = sources[ref.target]
            if not (ADDITIVE | {"DIM"}).intersection(source):
                raise ValueError(f"Pixel sans gradateur ni couleur additive · {ref.name}")
            pose = _compose(ref.matrix_m, positions[ref.target])
            if nested or pixel_conditions:
                _check_basis(pose, "pixel")
            position_text(pose)
            layout = {}
            for attr, channel in source.items():
                offsets = tuple(k + ref.offset - 1 for k in channel.offsets)
                if max(offsets) > 512:
                    raise ValueError(f"Débordement hors de l’univers · {ref.name}")
                layout[attr] = channel.offsets if pixels else offsets
                # The range viewer and aiming tools need the same effective
                # break, geometry and offsets as the physical patch.
                pending.append((channel, ref, offsets))
            if pixels:
                blocks.append(PixelBlock(canonical(layout), ref.offset, ref.name, pose, ref.number))
            else:
                blocks.append(Block(canonical(layout), 1, ref.name, pose))
        if pixels:
            for number in sorted(numbers):
                check_blocks(b for b in blocks if b.number == number)
        # A physical pixel can own thousands of conditional intervals. Charge
        # only the extra copies, after validating the layout and before cloning.
        count = sum(len(c.ranges) for c in direct) + sum(len(c.ranges) for c, _, _ in pending)
        if reserve_ranges is not None:
            reserve_ranges(count - sum(len(c.ranges) for c in reports))
        elif count > 65536:
            raise ValueError("Plus de 65 536 plages dans les types GDTF")
        expanded = tuple(c.instance(ref.name, ref.number, offsets) for c, ref, offsets in pending)
        return tuple(blocks), tuple(direct) + expanded

    def direct_breaks(self, root, channels, canonical, reserve):
        """One independent patch interval per numbered input, never per reference."""
        self._root(root)
        if self.references[root] or any(kind == "Overwrite" for _, kind, _, _ in channels):
            raise ValueError("Breaks multiples avec référence ou Overwrite non pris en charge")
        layouts, poses, owners, keys = {}, {}, {}, set()
        for geometry, kind, attr, offsets in channels:
            index = int(kind)
            if self.owners.get(geometry) != root:
                raise ValueError(f"Break {index} · géométrie absente ou étrangère au mode")
            pose = self.placements[geometry]
            if poses.setdefault(index, pose) != pose:
                raise ValueError(f"Break {index} · plusieurs poses de canaux")
            layout = layouts.setdefault(index, {})
            if attr in layout or (geometry, attr) in keys:
                raise ValueError(f"Break {index} · attribut ambigu ou répété · {attr}")
            keys.add((geometry, attr))
            owners.setdefault(index, set()).add(geometry)
            layout[attr] = offsets
        if set(layouts) != set(range(1, len(layouts) + 1)) or not 2 <= len(layouts) <= 32:
            raise ValueError("Breaks GDTF consécutifs attendus, de 1 au dernier départ (32 maximum)")
        reserve(len(layouts))
        blocks = []
        # Distinct direct geometries survive by name. Several geometries
        # at the same pose or a shared root get an unambiguous section name.
        used = set()
        for index in range(1, len(layouts) + 1):
            names = owners[index]
            name = next(iter(names))
            if len(names) > 1 or sum(name in group for group in owners.values()) > 1:
                name = f"Break {index}"
                suffix = 1
                while name in self.names or name in used:
                    name = f"Break {index} {suffix}"
                    suffix += 1
                used.add(name)
            position_text(poses[index])  # ensure a lossless generic re-export
            # Do not trim leading holes. The break address itself is the base.
            try:
                profile = canonical(layouts[index])
            except ValueError as exc:
                raise ValueError(f"Break {index} · {exc}") from exc
            blocks.append(Block(profile, 1, name, poses[index]))
        return tuple(blocks)

    def _explicit(self, root, channels, canonical, reserve):
        # Fallback only for a formerly invalid simple layout. A label like
        # "pixel 12" alone is never evidence of an addressable light source.
        layouts = {}
        for geometry, kind, attr, offsets in channels:
            if kind != "1" or self.owners.get(geometry) != root:
                raise ValueError("Canal de cellule sans géométrie de mode valide")
            group = geometry if geometry in self.beams else root
            layout = layouts.setdefault(group, {})
            if attr in layout:
                raise ValueError("Attribut répété sur une même géométrie")
            layout[attr] = offsets
        reserve(len(layouts))
        blocks = []
        if common := layouts.pop(root, None):
            blocks.append(_physical(common, canonical))
        seen = set()
        repeated = False
        for name in sorted(layouts, key=self.order.get):  # Geometry order, independent of DMX.
            controls = (ADDITIVE | {"DIM"}).intersection(layouts[name])
            if not controls:
                raise ValueError("Cellule Beam sans gradateur ni couleur additive")
            repeated |= bool(seen.intersection(controls))
            seen.update(controls)
            blocks.append(_physical(layouts[name], canonical, name, self.placements[name]))
        if not repeated:
            raise ValueError("Canaux répétés sans deux cellules Beam identifiables")
        check_blocks(blocks)
        return tuple(blocks)

    def _preflight(self, root, layouts, reserve, *, multiple=False):
        # Count the expanded tree on its compact graph first. A repeated
        # subtree may be reached at different depths, including on a long
        # path discovered after a short one. Store its remaining height.
        sizes = {}
        active = set()

        def visit(name, depth):
            if name in active:
                raise ValueError(f"Référence cyclique de géométrie · {name}")
            if depth > 16:
                raise ValueError("Plus de 16 niveaux de références imbriquées")
            if name in sizes:
                count, visits, height = sizes[name]
                if depth + height > 16:
                    raise ValueError("Plus de 16 niveaux de références imbriquées")
                # These descendants will be materialized under another path.
                reserve(0, visits)
                return count, visits, height
            self._root(name)
            if multiple and name in self.non_panel_roots:
                raise ValueError("Module imbriqué · géométrie statique Geometry ou Beam attendue")
            if depth and self.placements[name] != IDENTITY:
                raise ValueError("Position non neutre de la géométrie réutilisée")
            active.add(name)
            count = int(name in layouts)
            visits = height = 0
            for child in self.references[name]:
                # Bill each edge before following it. An invalid last reference
                # must not make the entire preflight free for the next mode.
                # Count all offset entries, also on a reused subtree.
                cost = len(child.bindings)
                reserve(0, cost)
                if not multiple and child.number != 1:
                    raise ValueError("Références imbriquées sur plusieurs breaks")
                n, edges, h = visit(child.target, depth + 1)
                count += n
                if count > 512:
                    raise ValueError("Plus de 512 blocs après expansion des références")
                visits += cost + edges
                height = max(height, 1 + h)
            active.remove(name)
            if not count:
                raise ValueError(f"Géométrie référencée sans canaux DMX · {name}")
            sizes[name] = count, visits, height
            return sizes[name]

        count, _, _ = visit(root, 0)
        reserve(count)
        if layouts.keys() - sizes.keys():
            raise ValueError("Géométrie de canal étrangère au mode")

    def _instances(self, root, layouts, positions, canonical):
        # Every top-level geometry owns at most one direct DMX layout.
        # A branch may own a separate section at the end of its children.
        # Reduce just that section to its actual interval, like the common
        # block. A leaf retains leading holes as in a single reference.
        profiles = {}
        for name, layout in layouts.items():
            profiles[name] = (_physical(layout, canonical) if self.references[name]
                              else Block(canonical(layout), 1))
        blocks = []
        names = set()

        def emit(top, path, shift, pose):
            if section := profiles.get(top):
                if top == root:
                    blocks.append(section)
                else:
                    if path in names:
                        raise ValueError(f"Nom de cellule composé ambigu · {path}")
                    names.add(path)
                    blocks.append(Block(section.profile, shift + section.offset, path,
                                        _compose(pose, positions[top])))
            for ref in self.references[top]:
                label = ref.name if not path else path + " / " + ref.name
                if len(label) > 256:
                    raise ValueError("Nom de cellule composé de plus de 256 caractères")
                # DMXOffset=1 leaves the enclosing address unchanged.
                delta = shift + ref.offset - 1
                if delta >= 512:
                    raise ValueError(f"Débordement de cellule hors de l’univers · {label}")
                emit(ref.target, label, delta, _compose(pose, ref.matrix_m))

        emit(root, "", 0, IDENTITY)
        check_blocks(blocks)
        return tuple(blocks)

    def blocks(self, root, channels, canonical, reserve):
        self._root(root)
        refs = self.references[root]
        if not refs and len({c[2] for c in channels}) < len(channels):
            return self._explicit(root, channels, canonical, reserve)
        layouts, breaks, positions = {}, {}, {}
        for geometry, kind, attr, offsets in channels:
            top = self.owners.get(geometry)
            if not top or (not refs and top != root):
                raise ValueError("Géométrie de canal absente ou étrangère au mode")
            if top == root and kind != "1":
                raise ValueError("Overwrite sans référence de cellule")
            if breaks.setdefault(top, kind) != kind:
                raise ValueError("Breaks mixtes dans une même géométrie")
            if top != root:
                pose = self.placements[geometry]
                if positions.setdefault(top, pose) != pose:
                    raise ValueError("Plusieurs positions pour les canaux d’une cellule")
            layout = layouts.setdefault(top, {})
            if attr in layout:
                raise ValueError(f"Attribut répété dans une géométrie · {attr}")
            layout[attr] = offsets
        if not refs:
            return ()
        self._preflight(root, layouts, reserve)
        return self._instances(root, layouts, positions, canonical)
