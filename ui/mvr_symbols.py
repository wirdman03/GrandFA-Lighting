"""MVR 1.6 graphical instances. Index names only, never extract or decode a model."""
from collections import Counter
from dataclasses import dataclass
import re
from unicodedata import normalize
from zipfile import ZIP_DEFLATED, ZIP_STORED

if __package__:
    from .exchange import (CONTAINERS, IDENTITY, OBJECT_KINDS, Container, Matrix, ModelOrigin,
                           SceneObject, SymbolInstance, _matrix, _metres, _name, _one, _placed, _uuid)
else:
    from exchange import (CONTAINERS, IDENTITY, OBJECT_KINDS, Container, Matrix, ModelOrigin,
                          SceneObject, SymbolInstance, _matrix, _metres, _name, _one, _placed, _uuid)


_DEPTH, _INSTANCES, _ORIGINS = 16, 1024, 4096
_OWNERS = (*OBJECT_KINDS, "FocusPoint")


@dataclass(frozen=True, slots=True)
class _Definition:
    uuid: str
    name: str
    parts: tuple
    instances: int  # includes this symbol
    models: int
    depth: int


@dataclass(frozen=True, slots=True)
class _Part:
    key: str  # symbol UUID or archive file name
    matrix: Matrix
    definition: _Definition | None = None


def _known(node):
    try:
        return _uuid(node.get("uuid", ""))
    except ValueError:
        return ""


def _matrix_only(node, attrs):
    if (set(node.attrib) != attrs or (node.text or "").strip()
            or any(c.tag != "Matrix" or c.attrib or (c.tail or "").strip() for c in node)):
        raise ValueError(f"{node.tag} complexe dans un symbole MVR")
    return _matrix(node)


def _bound(instances, models):
    if instances > _INSTANCES or models > _ORIGINS:
        raise ValueError("Plus de 1 024 symboles ou 4 096 origines de modèle dans les calques")


def _children(node):
    if (node.attrib or not len(node) or (node.text or "").strip()
            or any(part.tag not in ("Geometry3D", "Symbol") or (part.tail or "").strip()
                   for part in node)):
        raise ValueError(f"{node.tag} vide ou incompatible avec les symboles MVR")
    return node


class _Graph:
    """Resolve only instantiated definitions. Memoize the size and height of each subtree."""
    def __init__(self, scene, layers, archive):
        self.layers = layers
        self.parents = {c:n for n in scene.iter() for c in n}
        self.identities = Counter(_known(n) for n in scene.iter() if "uuid" in n.attrib)
        self.library = {_known(n):n for n in _one(scene, "AUXData").findall("Symdef")}
        self.archive = archive.NameToInfo
        if len({normalize("NFC", path.casefold()) for path in self.archive}) != len(self.archive):
            raise ValueError("Fichiers MVR identiques à la casse près")
        self.frames = {}
        self.definitions = {}
        self.active = set()

    def ident(self, node):
        key = _known(node)
        if not key or self.identities[key] != 1:
            raise ValueError(f"UUID absent, invalide ou ambigu dans la branche de symbole · {node.tag}")
        return key

    def model(self, node):
        local = _matrix_only(node, {"fileName"})
        name = _name(node.get("fileName"))
        if "." not in name:
            name += ".3ds"
        base, _, suffix = name.rpartition(".")
        if (not base or base.strip(" .") != base or len(name) > 256
                or any(c in name for c in '/\\:*?"<>|') or suffix.lower() not in ("3ds","glb","gltf")
                or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", base.split(".")[0], re.I)):
            raise ValueError("Nom ou extension de modèle MVR hors contrat")
        info = self.archive.get(name)
        if (info is None or info.file_size <= 0 or info.is_dir()
                or info.external_attr & 0x10
                or info.create_system == 3 and (info.external_attr >> 16) & 0o170000 not in (0,0o100000)
                or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
            raise ValueError(f"Modèle MVR absent, vide ou de compression inconnue · {name}")
        return _Part(name, local)

    def symbol(self, node, depth):
        local = _matrix_only(node, {"uuid", "symdef"})
        ident = self.ident(node)
        target = _uuid(node.get("symdef"))
        definition = self.library.get(target)
        if not target or definition is None or self.identities[target] != 1:
            raise ValueError("Symdef MVR manquant ou ambigu dans AUXData")
        if target in self.active:
            raise ValueError("Cycle de références Symdef dans les calques")
        if depth > _DEPTH:
            raise ValueError("Plus de 16 niveaux de symboles MVR")
        if target not in self.definitions:
            self.active.add(target)
            self.definitions[target] = self.plan(definition, target, depth)
            self.active.remove(target)
        result = self.definitions[target]
        if depth+result.depth-1 > _DEPTH:
            raise ValueError("Plus de 16 niveaux de symboles MVR")
        return _Part(ident, local, result)

    def plan(self, node, key, depth):
        if (set(node.attrib) - {"uuid","name"} or len(node) != 1 or (node.text or "").strip()
                or (node[0].tail or "").strip()):
            raise ValueError("Structure de Symdef MVR invalide")
        title = _name(node.get("name")) if node.get("name") else ""
        parts = []
        instances, models, height = 1, 0, 1
        for child in _children(_one(node, "ChildList")):
            if child.tag == "Symbol":
                part = self.symbol(child, depth+1)
                instances += part.definition.instances
                models += part.definition.models
                height = max(height, part.definition.depth+1)
            else:
                part = self.model(child)
                models += 1
            _bound(instances, models)
            parts.append(part)
        return _Definition(key, title, tuple(parts), instances, models, height)

    def frame(self, owner):
        if owner in self.frames:
            return self.frames[owner]
        if (owner.get("multipatch") or owner.find("ChildPosition") is not None
                or any(owner.find(tag) is not None for tag in
                       ("Alignments/Alignment", "Overwrites/Overwrite", "Alignment", "Overwrite"))
                or any(m.attrib for m in owner.findall("Matrix"))):
            raise ValueError(f"Pose ou substitution de symbole non résolue · {owner.tag}")
        if owner.tag == "Layer":
            if self.parents.get(owner) is not self.layers:
                raise ValueError("Symbole hors d’un calque MVR")
            parents, world = (), IDENTITY
        else:
            children = self.parents.get(owner)
            parent = self.parents.get(children)
            if (parent is None or parent.tag not in ("Layer", "Fixture", *CONTAINERS)
                    or _one(parent, "ChildList") is not children):
                raise ValueError("Parent du symbole hors de la hiérarchie des calques MVR")
            parents, world = self.frame(parent)
        name = _name(owner.get("name")) if owner.get("name") else ""
        current = Container(owner.tag, name, self.ident(owner), _matrix(owner))
        self.frames[owner] = (*parents, current), _placed(world, current.matrix_source)
        return self.frames[owner]


def _expand(part, parents, world):
    """Keep every instance path, even when the source UUID belongs to a shared definition."""
    definition = part.definition
    here = _placed(world, part.matrix)
    pose = _metres(here)
    models = tuple(ModelOrigin(i, item.key, _metres(_placed(here, item.matrix)))
                   for i, item in enumerate(definition.parts, 1) if item.definition is None)
    data = SymbolInstance(definition.uuid, parents, _metres(world), part.matrix, pose, models)
    yield SceneObject("Symbol", definition.name, part.key, parents[0].name, "", pose[3],
                      False, (), symbol=data)
    path = (*parents, Container("Symbol", definition.name, part.key, part.matrix))
    for child in definition.parts:
        if child.definition is not None:
            yield from _expand(child, path, here)


def collect_symbols(scene, layers, archive):
    """MVR 1.6 tables 8–10, 18, 35 and 41–46. Never insert a fixture from AUXData."""
    graph = _Graph(scene, layers, archive)
    containers = dict.fromkeys(graph.parents[n] for n in layers.iter("Symbol"))
    plans = {}
    instances = origins = 0
    for group in containers:
        owner = graph.parents.get(group)
        if (owner is None or owner.tag not in _OWNERS or _one(owner, "Geometries") is not group):
            raise ValueError("Symbol MVR attendu dans les géométries d’un objet pris en charge")
        parents, world = graph.frame(owner)
        parts = []
        for node in _children(group):
            if node.tag == "Symbol":
                part = graph.symbol(node, 1)
                instances += part.definition.instances
                origins += part.definition.models
                parts.append(part)
            else:
                # A direct Geometry3D belongs to the owner, never to its sibling Symbol.
                _placed(world, graph.model(node).matrix)
                origins += 1
            _bound(instances, origins)
        plans[owner] = parts, parents, world
    # Expand only after charging every reachable placement, including those
    # beyond the inspection table's row limit. Validate every composed frame.
    return {owner:tuple(row for part in parts for row in _expand(part, parents, world))
            for owner, (parts, parents, world) in plans.items()}
