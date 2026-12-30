"""Catalogue local facultatif. Aucun chemin de commande vers le moteur."""
from dataclasses import dataclass, field, replace
from hashlib import sha256
from itertools import islice, zip_longest
import json
import math
from pathlib import Path
import re
import struct
from types import MappingProxyType
from uuid import UUID

if __package__:
    from . import profiles
    from .local_files import LocalSetting
    from .exchange import GDTF_ATTRIBUTES, Container, Fixture, Inspection, _check_breaks, _pixel_envelopes, _pixel_locations
    from .gdtf_cells import Block, Cell, DmxBreak, HeadBlock, PixelBlock, PixelBreak, IDENTITY, _check_basis, _checked_matrix, check_blocks, check_common_modules, gdtf_name, position_text
    from .gdtf_ranges import ChannelReport, Condition, Interval, _bind_local, bind_common, bind_conditions, bind_heads, dmx_value
else:
    import profiles
    from local_files import LocalSetting
    from exchange import GDTF_ATTRIBUTES, Container, Fixture, Inspection, _check_breaks, _pixel_envelopes, _pixel_locations
    from gdtf_cells import Block, Cell, DmxBreak, HeadBlock, PixelBlock, PixelBreak, IDENTITY, _check_basis, _checked_matrix, check_blocks, check_common_modules, gdtf_name, position_text
    from gdtf_ranges import ChannelReport, Condition, Interval, _bind_local, bind_common, bind_conditions, bind_heads, dmx_value


U64 = (1 << 64) - 1
MAX_BYTES = 16 * 1024 * 1024
MAX_MODES, MAX_IDS, MAX_CHANNELS, MAX_RANGES = 256, 4096, 8192, 65536
FILENAME = "lanterne-catalogue-gdtf-v1.json"


def _uint(n, maximum=65535, minimum=1):
    if type(n) is not int or not minimum <= n <= maximum:
        raise ValueError(f"Entier attendu entre {minimum} et {maximum}.")
    return n


def _text(value, optional=False):
    if (type(value) is not str or len(value) > 256
            or ((value or not optional) and not value.strip()) or not value.isprintable()):
        raise ValueError("Libellé du catalogue absent, illisible ou trop long.")
    return value


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}",value):
        raise ValueError("Empreinte de catalogue mal formée.")
    return value


def _json(value):
    # Un nom de roue répété sur des milliers de plages peut produire un
    # document nettement plus gros que l'archive analysée. Borner dès l'encodage.
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",",":"))
    raw = bytearray()
    for part in encoder.iterencode(value):
        raw.extend(part.encode("utf-8"))
        if len(raw)>MAX_BYTES:
            raise ValueError("Le catalogue dépasserait 16 Mio.")
    return bytes(raw)


def _fingerprint(value):
    return sha256(_json(value)).hexdigest()


def _matrix(value):
    # SCENEGET abrège l’identité par un tiret. +0 et -0 désignent le même
    # repère, y compris dans les matrices de parents utilisées par l'empreinte.
    return tuple(tuple(v or 0.0 for v in row) for row in _checked_matrix(value))


def _block(block):
    if not isinstance(block, Block) or not isinstance(block.profile,str):
        raise ValueError("Bloc de personnalité invalide.")
    profiles.parse(block.profile)
    _uint(block.offset,512)
    if block.name != "":
        gdtf_name(block.name)
    if isinstance(block, PixelBlock):
        _uint(block.number,32)
        return replace(block, matrix_m=_matrix(block.matrix_m))
    return Block(block.profile,block.offset,block.name,_matrix(block.matrix_m))


def _block_data(block):
    data = [block.profile,block.offset,block.name,block.matrix_m]
    if isinstance(block, PixelBlock):
        data.append(block.number)
    return data


def _check_layout(blocks,matrix):
    if not blocks or len(blocks)>512 or type(matrix) is not bool:
        raise ValueError("Disposition de blocs invalide.")
    check_blocks(blocks)
    if not matrix:
        if len(blocks)!=1 or blocks[0]!=Block(blocks[0].profile,1):
            raise ValueError("Un mode simple exige un seul profil à l’origine.")
        return
    first = int(not blocks[0].name)
    if first and (blocks[0].matrix_m!=IDENTITY
                  or not any(1 in o for o in profiles.parse(blocks[0].profile).values())):
        raise ValueError("Canaux communs incohérents.")
    labels = {b.name for b in blocks[first:]}
    if not labels or "" in labels or len(labels)!=len(blocks)-first:
        raise ValueError("Nom de cellule manquant ou répété.")


def _compact_assignment(blocks, channels, pixel_layout):
    """Check each compact Overwrite template against its actual patch intervals."""
    count = len(blocks)
    headed = not pixel_layout
    first = int(headed)
    direct_breaks = pixel_layout == "M3Pixels"
    if (count < 2+first or headed and not isinstance(blocks[0], HeadBlock)
            or any(type(b) is not PixelBlock for b in blocks[first:])
            or not any(ch.condition for ch in channels)):
        raise ValueError("Modèle conditionnel à deux départs au minimum attendu.")
    _, direct, pixels = bind_common(channels)
    names = {ch.geometry for ch in channels}
    if (bool(direct) != headed or headed and blocks[0].name != channels[direct[0]].geometry
            or len({b.name for b in blocks}) != count
            or any(b.name in names or " / " in b.name for b in blocks[first:])):
        raise ValueError("Commun ou géométrie de pixel ambiguë.")
    total = blocks[-1].number
    if len(direct)+(count-first)*len(pixels) > 512:
        raise ValueError("Plus de 512 canaux physiques de pixels.")
    assignment = ((direct,) if headed else ()) + (pixels,)*(count-first)
    if sum(len(channels[i].ranges) for group in assignment for i in group) > MAX_RANGES:
        raise ValueError("Plus de 65 536 plages physiques de pixels.")
    groups = {}
    for i, (block, group) in enumerate(zip(blocks, assignment, strict=True), 1):
        layout = profiles.parse(block.profile)
        expected = {channels[j].target: channels[j].offsets for j in group}
        if direct_breaks:
            # M3 reserves from the departure origin. The profile already
            # includes one uniform shift, even across non-contiguous bytes.
            DmxBreak(1, i, count, block.name, block.matrix_m).check(i)
            if block.number != i or block.offset != 1 or layout.keys() != expected.keys():
                raise ValueError("Départ direct ou attributs M3 incohérents.")
            attr = channels[group[0]].target
            shift = layout[attr][0] - expected[attr][0]
            if shift < 0:
                raise ValueError("Décalage M3 négatif.")
            expected = {key:tuple(k+shift for k in offsets) for key,offsets in expected.items()}
        else:
            # M4 and M5 keep the unshifted profile. Only the block moves.
            PixelBreak(1, i, count, block.number, total, block.offset, block.name,
                       block.matrix_m, headed=headed).check(i)
        if not headed:
            _check_basis(block.matrix_m, "pixel")
        if block.number not in (len(groups), len(groups)+1):
            raise ValueError("Ordre des départs de pixels incorrect.")
        groups.setdefault(block.number, []).append(block)
        if layout != expected or headed and i == 1 and not any(1 in pair for pair in layout.values()):
            raise ValueError("Offsets ou attributs des pixels incompatibles avec les plages.")
    for group in groups.values():
        check_blocks(group)
    return assignment


def _repeated_assignment(blocks, channels):
    """V3 stores physical ranges in block order. Never infer a master from a neighbour."""
    total = blocks[-1].number
    headed = isinstance(blocks[0], HeadBlock)
    if any(type(b) is not PixelBlock for b in blocks[int(headed):]):
        raise ValueError("Un seul commun est possible devant les têtes")
    groups, assignment = {}, []
    names, heads, pixels = set(), set(), set()
    pixel_blocks = set()
    cursor = 0
    parent = None
    has_pixel = False
    for i, b in enumerate(blocks, 1):
        marker = PixelBreak(1, i, len(blocks), b.number, total, b.offset, b.name,
                            b.matrix_m, headed=headed)
        marker.check(i)
        _check_basis(b.matrix_m, "tête ou faisceau")
        position_text(b.matrix_m)
        if b.number not in (len(groups), len(groups)+1):
            raise ValueError("Ordre des départs des têtes incorrect")
        groups.setdefault(b.number, []).append(b)
        path = b.name.split(" / ")
        if (b.name in names or len(path) > 2 or any(not s or s.strip() != s or "/" in s for s in path)):
            raise ValueError("Chemin de bloc ambigu dans la fiche des têtes")
        names.add(b.name)
        layout = profiles.parse(b.profile)
        if marker.is_head:
            if len(path) != 1 or not any(1 in offsets for offsets in layout.values()):
                raise ValueError("Commun M5 incompatible avec la première adresse")
        elif not (profiles.ADDITIVE | {"DIM"}).intersection(layout):
            raise ValueError("Bloc de tête sans gradateur ni couleur additive")
        elif len(path) == 1:
            if parent and not has_pixel:
                raise ValueError("Tête sans pixel associé")
            parent = b.number, b.name
            heads.add(b.name)
            has_pixel = False
        else:
            if parent != (b.number, path[0]):
                raise ValueError("Pixel hors de sa tête ou sur un autre départ")
            pixels.add(path[1])
            pixel_blocks.add(i-1)
            has_pixel = True

        stop = cursor+len(layout)
        local = channels[cursor:stop]
        if ({ch.target for ch in local} != layout.keys() or any(
                ch.geometry != b.name or ch.dmx_break != str(b.number)
                or ch.offsets != tuple(b.offset+n-1 for n in layout[ch.target]) for ch in local)):
            raise ValueError("Canaux, départ ou adresses différents du bloc de tête")
        _bind_local(local, None, cascade=b.name in heads or (i-1) in pixel_blocks)
        assignment.append(tuple(range(cursor, stop)))
        cursor = stop
    if (cursor != len(channels) or len({ch.node for ch in channels}) != len(channels)
            or not has_pixel or len(heads) < total
            or pixels.intersection(names) or len(groups) != total):
        raise ValueError("Fiche de têtes incomplète ou ambiguë")
    for group in groups.values():
        check_blocks(group)
    # Only names entered in the parent branch above. A first M5 common
    # control and a pixel can expose the exact same attributes as the head.
    parents = frozenset(i for i, b in enumerate(blocks) if b.name in heads)
    return tuple(assignment), parents, frozenset(pixel_blocks)


def _expanded(mode):
    """Reconcile the compact catalogue and every offset shown before import."""
    for block, group in zip(mode.blocks, mode.assignment):
        layout = profiles.parse(block.profile)
        for i in group:
            ch = mode.channels[i]
            offsets = tuple(k+block.offset-1 for k in layout[ch.target])
            yield ch.instance(block.name, block.number, offsets)


_BREAK_IDS = tuple(str(n) for n in range(1,33))


def _check_channel(ch, wheels, slot_names, *, physical=False):
    if (not isinstance(ch, ChannelReport)
            or ch.dmx_break not in (_BREAK_IDS if physical else ("1","Overwrite"))
            or type(ch.offsets) is not tuple or len(ch.offsets) not in (1,2)
            or type(ch.ranges) is not tuple or not 1 <= len(ch.ranges) <= 4096
            or GDTF_ATTRIBUTES.get(_text(ch.attribute)) != _text(ch.target)):
        raise ValueError("Description de canal GDTF incompatible.")
    if ch.geometry != "":
        gdtf_name(ch.geometry)
    for offset in ch.offsets:
        _uint(offset,512)
    if len(set(ch.offsets))!=len(ch.offsets):
        raise ValueError("Les deux octets d’un canal doivent être distincts.")
    maximum = (1 << ch.bits)-1
    seen = set()
    cursor = 0
    current = start = wheel = None
    for part in ch.ranges:
        if not isinstance(part,Interval):
            raise ValueError("Description de plage incorrecte.")
        if part.condition is not None:
            if not isinstance(part.condition,Condition):
                raise ValueError("Condition de plage incorrecte.")
            if current is not None and current != part.function:
                if cursor != maximum+1:
                    raise ValueError("Fonction conditionnelle incomplète.")
                cursor = 0
        _uint(part.first,maximum,0)
        _uint(part.last,maximum,part.first)
        if part.first!=cursor or dmx_value(part.dmx_from,ch.bits)!=cursor:
            raise ValueError("Plage DMX manquante ou décalée.")
        if current!=part.function:
            current = gdtf_name(part.function)
            start, wheel = part.function_from, part.wheel
            if current in seen or dmx_value(start,ch.bits)!=cursor:
                raise ValueError("Fonction non contiguë ou décalée.")
            seen.add(current)
        elif (part.function_from,part.wheel)!=(start,wheel):
            raise ValueError("Départ ou roue variable dans la fonction.")
        if part.label!="":
            gdtf_name(part.label)
        if part.wheel!="":
            name = gdtf_name(part.wheel)
            slot = _uint(part.slot,4096)
            label = gdtf_name(part.slot_name)
            if (wheels.setdefault((name,slot),label)!=label
                    or slot_names.setdefault((name,label),slot)!=slot):
                raise ValueError("Positions contradictoires pour une même roue.")
        elif part.slot is not None or part.slot_name!="":
            raise ValueError("Position sans roue.")
        cursor = part.last+1
    if cursor!=maximum+1 or gdtf_name(ch.initial) not in seen:
        raise ValueError("Couverture incomplète ou fonction initiale inconnue.")
    if ch.degrees is not None:
        if (ch.target not in ("PAN","TILT","ZOOM") or type(ch.degrees) is not tuple
                or len(ch.degrees)!=2 or ch.degrees[0]==ch.degrees[1]
                or any(type(v) is not float or not math.isfinite(v) for v in ch.degrees)
                or len(ch.ranges)!=1 or ch.ranges[0].wheel or ch.ranges[0].label):
            raise ValueError("Bornes angulaires incompatibles avec ce canal.")


def _match(blocks,channels,matrix):
    """Retenir seulement une affectation prouvée par les données du rapport.

    Une référence conserve les offsets de sa feuille. Un commun ou un module
    ayant des descendants retranche le même décalage de tous ses octets. Les
    faisceaux explicitement adressés portent le nom de la géométrie source.
    """
    by_target, by_geometry = {}, {}
    for i,ch in enumerate(channels):
        by_target.setdefault(ch.target,[]).append(i)
        if matrix:
            if not ch.geometry:
                raise ValueError("Canal de matrice sans géométrie source.")
            by_geometry.setdefault(ch.geometry,set()).add(i)
    # Les noms des GeometryReference et des géométries sont uniques dans
    # un GDTF accepté. Un chemin composé peut en revanche imiter un nom.
    explicit = any(b.name and " / " not in b.name and b.name in by_geometry for b in blocks)
    names = {b.name for b in blocks if b.name}
    used, shared, owner = set(), set(), {}
    result = []
    for block in blocks:
        layout = profiles.parse(block.profile)
        direct = not block.name or explicit
        reduce = (not direct and any(1 in o for o in layout.values())
                  and any(label.startswith(block.name+" / ") for label in names))
        possible = None
        choices = []
        for attr,local in layout.items():
            candidates = {}
            for index in by_target.get(attr,()):
                ch = channels[index]
                if index in shared or len(local)!=len(ch.offsets):
                    continue
                shift = ch.offsets[0]-local[0]
                if (not 0<=shift<block.offset
                        or any(a+shift!=b for a,b in zip(local,ch.offsets))):
                    continue
                if direct:
                    if ch.dmx_break!="1" or shift!=block.offset-1:
                        continue
                    if explicit and (ch.geometry!=block.name if block.name else ch.geometry in names):
                        continue
                elif shift and not reduce and not (
                        ch.geometry==block.name and ch.dmx_break=="1" and shift==block.offset-1):
                    continue
                candidates.setdefault((ch.dmx_break,shift), []).append(index)
            possible = set(candidates) if possible is None else possible.intersection(candidates)
            choices.append(candidates)
        label = block.name or "commun ou mode simple"
        if not possible:
            raise ValueError(f"Canaux absents ou offsets incompatibles pour {label}.")
        if len(possible)!=1:
            raise ValueError(f"Plusieurs décalages possibles pour {label}.")
        key = next(iter(possible))
        if any(len(values[key])!=1 for values in choices):
            raise ValueError(f"Origine GDTF ambiguë pour {label}.")
        match = tuple(sorted(values[key][0] for values in choices))
        if matrix:
            for i in match:
                geometry = channels[i].geometry
                if not by_geometry[geometry].issubset(match) or owner.setdefault(geometry,match)!=match:
                    raise ValueError(f"Géométrie source incomplète ou ambiguë pour {label}.")
        if direct:
            shared.update(match)
        used.update(match)
        result.append(match)
    if len(used)!=len(channels):
        raise ValueError("Certains canaux du rapport sont sans correspondance.")
    return tuple(result)


def _channel_data(ch):
    ranges = [[p.first,p.last,p.dmx_from,p.function,p.function_from,p.label,p.wheel,p.slot,p.slot_name]
              + ([[p.condition.reference,p.condition.mode_from,p.condition.mode_to,p.condition.bits]]
                 if p.condition else []) for p in ch.ranges]
    return [ch.geometry,ch.dmx_break,ch.offsets,ch.attribute,ch.target,ch.initial,ranges,ch.degrees]


@dataclass(frozen=True,slots=True)
class Mode:
    # L’empreinte couvre chaque champ validé. Comparer deux catalogues
    # n’exige pas de reparcourir les mêmes plages pour chaque appareil.
    name: str = field(compare=False)
    matrix: bool = field(compare=False)
    blocks: tuple = field(compare=False)
    channels: tuple = field(compare=False)
    repeated_heads: bool = field(default=False,compare=False)
    pixel_layout: str = field(default="",compare=False)
    fingerprint: str = field(init=False)
    assignment: tuple = field(init=False,repr=False,compare=False)
    single_common: bool = field(init=False,repr=False,compare=False)
    repeated_blocks: frozenset[int] = field(init=False,repr=False,compare=False)
    pixel_blocks: frozenset[int] = field(init=False,repr=False,compare=False)
    size: int = field(init=False,repr=False,compare=False)

    def __post_init__(self):
        _text(self.name)
        if (type(self.blocks) is not tuple or not 1<=len(self.blocks)<=512
                or type(self.channels) is not tuple or not 1<=len(self.channels)<=512):
            raise ValueError("Nombre de canaux ou de blocs invalide.")
        blocks = tuple(_block(b) for b in self.blocks)
        if (type(self.repeated_heads) is not bool or self.pixel_layout not in ("", "M3Pixels", "M4Pixels")
                or self.repeated_heads and self.pixel_layout):
            raise ValueError("Type de mode GDTF incorrect.")
        if self.pixel_layout:
            if self.matrix is not True or any(type(b) is not PixelBlock for b in blocks):
                raise ValueError("Marqueurs de pixels M3 ou M4 incohérents.")
        elif self.repeated_heads:
            if self.matrix is not True or any(not isinstance(b, PixelBlock) for b in blocks):
                raise ValueError("Marqueurs de têtes M4 ou M5 incohérents.")
        elif any(isinstance(b, PixelBlock) for b in blocks):
            if self.matrix is not True or not isinstance(blocks[0], HeadBlock):
                raise ValueError("Marqueurs de départ M5 incohérents.")
        else:
            _check_layout(blocks,self.matrix)
        object.__setattr__(self,"blocks",blocks)
        wheels, names = {}, {}
        count = 0
        for channel in self.channels:
            _check_channel(channel,wheels,names,physical=self.repeated_heads)
            count += len(channel.ranges)
            if count>MAX_RANGES:
                raise ValueError("Plus de 65 536 plages dans le mode.")
        # Rank zero (M2) and is_head (M5) can also identify the shared
        # controls above repeated heads. Only the full layout proves the role.
        single_common = False
        repeated_blocks = pixel_blocks = frozenset()
        if self.repeated_heads:
            assignment, repeated_blocks, pixel_blocks = _repeated_assignment(blocks, self.channels)
        elif self.m5 or self.pixel_layout:
            assignment = _compact_assignment(blocks, self.channels, self.pixel_layout)
            single_common = self.m5
            pixel_blocks = frozenset(range(int(self.m5), len(blocks)))
        else:
            assignment = _match(blocks,self.channels,self.matrix)
        if not self.multiple and self.matrix and any(p.condition for c in self.channels for p in c.ranges):
            # Recheck both the source roles and their mapping to the flat patch.
            if len({c.geometry for c in self.channels if c.dmx_break == "Overwrite"}) == 2:
                _, expected = bind_heads(blocks, self.channels)
                if assignment != expected:
                    raise ValueError("Affectation ambiguë des têtes répétées.")
                # bind_heads proved disjoint source groups and identical head
                # copies in depth-first order, after the optional common block.
                first = int(not blocks[0].name)
                repeated_blocks = frozenset(i for i, group in enumerate(expected) if group == expected[first])
                pixel_blocks = frozenset(i for i, group in enumerate(expected) if group == expected[first+1])
            else:
                _,head,pixels = bind_common(self.channels)
                names = {c.geometry for c in self.channels}
                common = not blocks[0].name
                if (common != bool(head) or common and assignment[0] != head
                        or any(group != pixels for group in assignment[int(common):])):
                    raise ValueError("Tête conditionnelle ou modèle de pixel ambigu.")
                check_common_modules(blocks, names)
                single_common = common
                pixel_blocks = frozenset(range(int(common), len(blocks)))
        elif not self.multiple:
            bind_conditions(self.channels, simple=not self.matrix)
        raw = _json(self.data())
        object.__setattr__(self,"assignment",assignment)
        object.__setattr__(self,"single_common",single_common)
        object.__setattr__(self,"repeated_blocks",repeated_blocks)
        object.__setattr__(self,"pixel_blocks",pixel_blocks)
        object.__setattr__(self,"size",len(raw))
        object.__setattr__(self,"fingerprint",sha256(raw).hexdigest())

    @property
    def m5(self):
        return isinstance(self.blocks[0], HeadBlock)

    @property
    def multiple(self):
        return self.m5 or self.repeated_heads or bool(self.pixel_layout)

    @property
    def version(self):
        if self.pixel_layout:
            return 4
        return 3 if self.repeated_heads else 2 if self.m5 else 1

    def data(self):
        data = {"name":self.name, "matrix":self.matrix, "blocks":[_block_data(b) for b in self.blocks],
                "channels":[_channel_data(ch) for ch in self.channels]}
        if self.pixel_layout:
            data["layout"] = self.pixel_layout
        elif self.repeated_heads:
            data["layout"] = "M5Heads" if self.m5 else "M4Heads"
        elif self.m5:
            data["layout"] = "M5"
        return data


@dataclass(frozen=True,slots=True)
class _Device:
    anchor: int
    universe: int
    address: int
    name: str
    matrix: bool
    blocks: tuple
    signature: str
    origins: tuple = ()


def _uuid(raw):
    if raw=="":
        return ""
    if type(raw) is not str or len(raw)!=36:
        raise ValueError("Identité MVR incorrecte.")
    key = UUID(raw)
    if not key.int or str(key)!=raw.lower():
        raise ValueError("Identité MVR inconnue.")
    return key.hex


def _identity(f, identities):
    """Ne pas conserver de chemin, de nom d'appareil ni de position monde."""
    _checked_matrix(f.matrix_m)
    local = _matrix(f.matrix_source)
    labels = [_text(v,True) for v in (f.name,f.mode,f.source,f.original_id,f.original_numeric_id,f.unit_number)]
    if type(f.parents) is not tuple or len(f.parents)>29:
        raise ValueError("Hiérarchie de scène incorrecte.")
    prefix = ""
    allowed = {"GroupObject","SceneObject","Truss","Support","VideoScreen","Projector"}
    for depth,node in enumerate(f.parents):
        if (not isinstance(node,Container)
                or node.kind not in (allowed if depth else {"Layer"})):
            raise ValueError("Conteneur MVR inconnu.")
        key = _uuid(node.uuid)
        prefix = _fingerprint([prefix,node.kind,key,_text(node.name,True),_matrix(node.matrix_source)])
        if key and identities.setdefault(key,prefix)!=prefix:
            raise ValueError("Identité de parent MVR ambiguë.")
    key = _uuid(f.uuid)
    if key:
        if key in identities:
            raise ValueError("UUID d’appareil déjà utilisé.")
        identities[key] = None
    return [key,prefix,labels,local]


def _device(anchor,rows,identities):
    head = rows[0]
    is_matrix = head.cell is not None
    if head.ident!=anchor:
        raise ValueError(f"Ancre absente pour la matrice {anchor}.")
    start = head.address
    if is_matrix:
        first = head.cell.index
        if first not in (0,1) or len(rows)!=head.cell.count+1-first:
            raise ValueError(f"Matrice {anchor} incomplète.")
        start -= head.cell.offset-1
        _uint(start,512)
    elif len(rows)!=1:
        raise ValueError(f"Conflit sur l’ancre {anchor}.")
    blocks, meta = [], []
    for n,f in enumerate(rows):
        identity = _identity(f,identities)
        if is_matrix:
            c = f.cell
            if (not c or f.ident!=anchor+n or f.universe!=head.universe or c.count!=head.cell.count
                    or c.index!=n+first or f.address!=start+c.offset-1 or bool(c.name)!=bool(c.index)):
                raise ValueError(f"Rang ou offset de cellule incohérent pour l’ID {f.ident}.")
            if n>0 and (f.name not in ("",c.name) or any((f.uuid,f.mode,f.source,f.original_id,
                            f.original_numeric_id,f.unit_number,f.parents)) or f.matrix_source!=IDENTITY):
                raise ValueError("Identité MVR réservée à l’ancre.")
            block = Block(f.profile,c.offset,c.name,c.matrix_m)
        else:
            block = Block(f.profile,1)
        blocks.append(_block(block))
        meta.append(identity)
    blocks = tuple(blocks)
    _check_layout(blocks,is_matrix)
    signature = _fingerprint([anchor,head.universe,start,is_matrix,[_block_data(b) for b in blocks],meta])
    return _Device(anchor,head.universe,start,head.mode,is_matrix,blocks,signature)


def _departures(rows, identities):
    """Snapshot complete M3/M4/M5 devices, never an isolated break."""
    rows.sort(key=lambda f:f.ident)
    head = rows[0]
    direct = isinstance(head.dmx_break, DmxBreak)
    if direct:
        origins = tuple((f.universe, f.address) for f in rows)
        layout = "M3"
    else:
        origins = _pixel_locations(rows)
        layout = "M5" if head.dmx_break.headed else "M4"
    blocks, meta = [], []
    for f in rows:
        b = f.dmx_break
        if direct:
            block = PixelBlock(f.profile, 1, b.name, b.matrix_m, b.index)
        else:
            kind = HeadBlock if b.is_head else PixelBlock
            block = kind(f.profile, b.offset, b.name, b.matrix_m, b.number)
        blocks.append(_block(block))
        meta.append(_identity(f, identities))
    signature = _fingerprint([layout, head.ident, origins, [_block_data(b) for b in blocks], meta])
    # In M4 the first ID can start well after the physical origin of its break.
    return _Device(head.ident, *origins[0], head.mode, True, tuple(blocks), signature, origins)


@dataclass(frozen=True,slots=True,init=False)
class Snapshot:
    """Scène complète d'un même processus. Les poses utilisateur sont sans incidence."""
    revision: int
    devices: MappingProxyType
    heads: MappingProxyType

    def device(self, anchor):
        return self.devices.get(anchor) or self.heads.get(anchor)

    def __init__(self,revision,fixtures):
        _uint(revision,U64,0)
        by_id, groups, occupied = {}, {}, {}
        breaks = []
        for f in islice(fixtures,65536):
            if not isinstance(f,Fixture) or not isinstance(f.profile,str):
                raise ValueError("Projecteur de scène attendu.")
            ident = _uint(f.ident)
            universe = _uint(f.universe,32768)
            width = profiles.span(f.profile)
            address = _uint(f.address,513-width)
            if ident in by_id:
                raise ValueError("ID de projecteur en double.")
            mask = ((1<<width)-1)<<(address-1)
            if occupied.get(universe,0)&mask:
                raise ValueError(f"Collision de patch à l’ID {ident}.")
            occupied[universe] = occupied.get(universe,0)|mask
            anchor = ident
            if f.cell is not None:
                if not isinstance(f.cell,Cell):
                    raise ValueError("Métadonnées de cellule absentes.")
                anchor = _uint(f.cell.anchor)
                _uint(f.cell.index,_uint(f.cell.count,512),0)
                _uint(f.cell.offset,512)
            by_id[ident] = anchor
            if f.dmx_break is not None:
                # Validate the complete patch, but never match an isolated
                # interval of a multi-break device to a simple catalog entry.
                breaks.append(f)
                continue
            groups.setdefault(anchor,[]).append(f)
        _check_breaks(breaks)
        identities = {}
        headed = {}
        for f in breaks:
            headed.setdefault(f.dmx_break.anchor, []).append(f)
        heads = {a: _departures(rows,identities) for a,rows in headed.items()}
        object.__setattr__(self,"heads",MappingProxyType(heads))
        devices = {a:_device(a,sorted(rows,key=lambda f:f.ident),identities) for a,rows in groups.items()}
        object.__setattr__(self,"revision",revision)
        object.__setattr__(self,"devices",MappingProxyType(devices))


def _decimal(word,limit=65535):
    if not isinstance(word,str) or not re.fullmatch(r"0|[1-9][0-9]{0,19}",word):
        raise ValueError("Entier décimal de scène invalide.")
    return _uint(int(word),limit,0)


def _row(item):
    if __package__:
        from .sceneio import decode_entry
    else:
        from sceneio import decode_entry
    address,metadata,override = item.split("!")
    ident,u,start,profile = address.split(":")
    _uint(_decimal(ident))
    _uint(_decimal(u,32768),32768)
    _uint(_decimal(start,512),513-profiles.span(profile))
    if len(metadata)>32768 or not metadata or (metadata!="-" and not metadata.startswith(("M1~","M2,","M3,","M4,","M5,"))):
        raise ValueError("Métadonnées de projecteur invalides.")
    if metadata!="-":
        fields = metadata.split("~")
        if not 10<=len(fields)<=39 or not all(fields):
            raise ValueError("Champs de placement manquants.")
        if fields[0].startswith("M2,"):
            _,anchor,rank,count,offset,label,relative = fields[0].split(",")
            _uint(_decimal(anchor))
            _decimal(rank,_uint(_decimal(count,512),512))
            _uint(_decimal(offset,512),512)
            if not label or not relative:
                raise ValueError("Métadonnées de cellule tronquées.")
        # UUID() tolère aussi des tirets et des accolades, absents du fil.
        identifiers = [fields[1]]
        for parent in fields[10:]:
            kind,uid,label,pose = parent.split(",")
            if not all((kind,label,pose)):
                raise ValueError("Métadonnées de parent tronquées.")
            identifiers.append(uid)
        if any(uid!="-" and not re.fullmatch(r"[a-fA-F0-9]{32}",uid) for uid in identifiers):
            raise ValueError("UUID de scène incorrect.")
    if override!="-":
        values = override.split(",")
        limits = ((-8,8),(-5,5),(0.5,7),(-360,360),(0,45))
        if len(values)!=5 or any(not re.fullmatch(r"-?[0-9]+(?:[.][0-9]+)?",value)
                                 or not low<=float(value)<=high
                                 for value,(low,high) in zip(values,limits)):
            raise ValueError("Pose locale invalide.")
    # Le montage utilisateur ne participe jamais à la résolution. Vérifier
    # la matrice de l'import même quand une position utilisateur la masque.
    return decode_entry(f"{address}!{metadata}!-")


class PatchReader:
    """Ne commande rien. L'appelant fournit les réponses et les tags attendus."""
    def __init__(self):
        self.revision = None
        self.cursor = 0
        self.done = self.failed = False
        self._rows = []
        self._tags = set()
        self._size = 0

    def page(self,message,tag):
        try:
            if (self.done or self.failed or _uint(tag,U64,0) in self._tags or type(message) is not str
                    or len(message)>65535 or not message.isascii() or not message.isprintable()):
                raise ValueError
            self._size += len(message)
            if self._size>64*1024*1024:
                raise ValueError
            self._tags.add(tag)
            ok,verb,key,nxt,*body,end = message.split(" ")
            if ((ok,verb,key)!=("OK","SCENEGET",f"#{tag}") or not nxt.startswith("next=")
                    or not end.startswith("revision=") or len(body)>64):
                raise ValueError
            rev = _decimal(end[9:],U64)
            if self.revision is not None and rev!=self.revision:
                raise ValueError
            self.revision = rev
            after = _decimal(nxt[5:])
            if not body and (self.cursor or after):
                raise ValueError
            for item in body:
                f = _row(item)
                if not self.cursor<f.ident<=65535:
                    raise ValueError
                self._rows.append(f)
                self.cursor = f.ident
            if after and (after!=self.cursor or after==65535):
                raise ValueError
            self.done = not after
            return after
        except (TypeError,ValueError,KeyError,OverflowError,struct.error):
            self.failed = True
            self._rows.clear()
            raise ValueError("Page SCENEGET invalide, incomplète ou périmée. Reprendre le relevé.") from None

    def finish(self):
        if self.failed or not self.done:
            raise ValueError("Relevé du patch incomplet. Reprendre les pages depuis le début.")
        return Snapshot(self.revision,self._rows)


@dataclass(frozen=True,slots=True)
class Channel:
    report: ChannelReport
    offsets: tuple
    addresses: tuple

    @property
    def target(self):
        return self.report.target

    @property
    def bits(self):
        return self.report.bits

    def locate(self,code,master=None):
        """Valeur physique 8 ou 16 bits. Les deux extrémités sont incluses."""
        return self.report.ranges[self.report.locate_index(code,master)]

    def levels(self,interval):
        if (not isinstance(interval,Interval) or self.locate(
                interval.first, interval.condition.first if interval.condition else None)!=interval):
            raise ValueError("Plage étrangère à ce canal.")
        return self.report.levels(interval)

    def level(self,code):
        """Niveau représentatif exact avant traitement aval du moteur."""
        _uint(code,(1<<self.bits)-1,0)
        return code*257 if self.bits==8 else code

    def read(self,frame):
        if type(frame) not in (bytes,bytearray) or len(frame)!=512:
            raise ValueError("Trame locale de 512 octets attendue.")
        return int.from_bytes(bytes(frame[a-1] for a in self.addresses),"big")


@dataclass(frozen=True,slots=True)
class Resolved:
    ident: int
    anchor: int
    mode: str
    fingerprint: str
    universe: int
    address: int
    cell: Cell | None
    revision: int | None
    channels: tuple
    dmx_break: DmxBreak | PixelBreak | None = None
    common_head: bool = False
    repeated_head: bool = False
    pixel_kind: str = ""

    @property
    def pair_head(self):
        """Associated matrix head eligible for a pair or a complete linked group."""
        return self.revision is not None and (self.common_head or self.repeated_head)

    @property
    def pair_block(self):
        """Verified matrix block for a closed pair or a complete linked group."""
        return self.pair_head or (self.revision is not None and bool(self.pixel_kind))

    def read_only(self,attr):
        ch = self.channel(attr)
        return bool(ch.report.condition or any(c.report.condition and
                    c.report.condition.channel == ch.report.node for c in self.channels))

    def observe_path(self, attr, frame):
        """One immutable frame, from the root master down to the chosen channel."""
        ch = self.channel(attr)
        if type(frame) is bytearray:
            if len(frame) != 512:
                raise ValueError("Trame locale de 512 octets attendue.")
            frame = bytes(frame)
        stack = [ch]
        if ch.report.condition:
            by_node = {c.report.node: c for c in self.channels}
            while stack[-1].report.condition:
                condition = stack[-1].report.condition
                current = by_node.get(condition.channel)
                if current is None or len(stack) >= len(self.channels) or current.bits != condition.bits:
                    raise ValueError("Chaîne de maîtres incohérente.")
                stack.append(current)
        rows = []
        master = None
        for part in reversed(stack):
            code = part.read(frame)
            rows.append((part, code, part.locate(code, master)))
            master = code
        return tuple(rows)

    def observe(self,attr,frame):
        """Return the selected channel and its immediate controller."""
        path = self.observe_path(attr, frame)
        _, code, part = path[-1]
        return code, path[-2][1] if len(path) > 1 else None, part

    def channel(self,attr):
        for ch in self.channels:
            if ch.target==attr:
                return ch
        raise ValueError(f"Aucun canal physique correspondant sur l’ID {self.ident}.")


@dataclass(frozen=True,slots=True)
class Entry:
    anchor: int
    universe: int
    address: int
    mode: Mode
    signature: str
    origins: tuple = ()

    def location(self, block):
        u, start = self.origins[block.number-1] if self.mode.multiple else (self.universe, self.address)
        return u, start+block.offset-1

    @property
    def ids(self):
        return range(self.anchor,self.anchor+len(self.mode.blocks))

    def matches(self,device):
        # A simple PATCHSET has no scene metadata. Its association is explicitly
        # bound to that absence, using the exact fingerprint of a bare fixture.
        return bool(device and device.origins==self.origins and (device.name==self.mode.name or (not device.name and not device.matrix))
                    and (device.anchor,device.universe,device.address,device.matrix,device.blocks,
                         device.signature)==(self.anchor,self.universe,self.address,self.mode.matrix,
                                              self.mode.blocks,self.signature))

    def _resolve(self,ident,revision):
        n = ident-self.anchor
        b = self.mode.blocks[n]
        layout = profiles.parse(b.profile)
        universe, base = self.location(b)
        cell = section = None
        if self.mode.pixel_layout == "M3Pixels":
            section = DmxBreak(self.anchor, n+1, len(self.mode.blocks), b.name, b.matrix_m)
        elif self.mode.multiple:
            section = PixelBreak(self.anchor, n+1, len(self.mode.blocks), b.number, len(self.origins),
                                 b.offset, b.name, b.matrix_m, headed=self.mode.m5)
        elif self.mode.matrix:
            first = int(bool(self.mode.blocks[0].name))
            cell = Cell(self.anchor,n+first,len(self.mode.blocks)+first-1,b.offset,b.name,b.matrix_m)
        pixel_kind = ""
        if n in self.mode.pixel_blocks:
            if cell:
                pixel_kind = "M2"
            elif isinstance(section, DmxBreak):
                pixel_kind = "M3"
            else:
                pixel_kind = "M5" if section.headed else "M4"
        result = []
        for i in self.mode.assignment[n]:
            source = self.mode.channels[i]
            offsets = layout[source.target]
            result.append(Channel(source,offsets,tuple(base+x-1 for x in offsets)))
        return Resolved(ident,self.anchor,self.mode.name,self.mode.fingerprint,universe,
                        base,cell,revision,tuple(result),section,
                        common_head=revision is not None and n == 0 and self.mode.single_common,
                        repeated_head=n in self.mode.repeated_blocks, pixel_kind=pixel_kind)


def _require(snapshot,revision):
    if not isinstance(snapshot,Snapshot) or _uint(revision,U64,0)!=snapshot.revision:
        raise ValueError("Le relevé du patch ne correspond pas à la révision courante.")


def _agree(confirmed):
    if confirmed is not True:
        raise ValueError("Confirmation explicite requise.")


def _widths(blocks):
    """Span from each validated departure origin, including any leading holes."""
    widths = [0]*blocks[-1].number
    for b in blocks:
        widths[b.number-1] = max(widths[b.number-1], b.offset+profiles.span(b.profile)-1)
    return tuple(widths)


def _index(entries):
    if type(entries) is not tuple or len(entries)>MAX_IDS:
        raise ValueError("Trop d’appareils dans le catalogue.")
    index, modes, occupied = {}, {}, {}
    channels = ranges = size = 0
    for item in entries:
        if not isinstance(item,Entry) or not isinstance(item.mode,Mode):
            raise ValueError("Association de catalogue invalide.")
        _uint(item.anchor,65536-len(item.mode.blocks))
        _uint(item.universe,32768)
        _uint(item.address,512)
        _digest(item.signature)
        shared = modes.get(item.mode.fingerprint)
        if shared is not None and shared is not item.mode:
            item = replace(item,mode=shared)
        if item.mode.multiple:
            if type(item.origins) is not tuple or len(item.origins) != item.mode.blocks[-1].number:
                raise ValueError("Départs manquants pour cet appareil.")
            for pair in item.origins:
                if type(pair) is not tuple or len(pair)!=2:
                    raise ValueError("Départ de l’appareil incomplet.")
                _uint(pair[0],32768)
                _uint(pair[1],512)
            if item.origins[0] != (item.universe,item.address):
                raise ValueError("Origine du premier départ incohérente.")
            _pixel_envelopes(item.origins, _widths(item.mode.blocks))
        elif item.origins != ():
            raise ValueError("Départs inattendus dans un mode simple ou M2.")
        for ident,block in zip(item.ids,item.mode.blocks):
            if ident in index:
                raise ValueError(f"ID {ident} déjà associé. Retirer d’abord l’appareil entier.")
            universe, base = item.location(block)
            start = base-1
            width = profiles.span(block.profile)
            if start+width>512:
                raise ValueError("Le profil déborde de l’univers.")
            mask = ((1<<width)-1)<<start
            if occupied.get(universe,0)&mask:
                raise ValueError("Adresses déjà associées. Vérifier les anciennes fiches.")
            occupied[universe] = occupied.get(universe,0)|mask
            index[ident] = item
        mode = item.mode
        if mode.fingerprint not in modes:
            modes[mode.fingerprint] = mode
            channels += len(mode.channels)
            ranges += sum(len(c.ranges) for c in mode.channels)
            size += mode.size
        if (len(index)>MAX_IDS or len(modes)>MAX_MODES or channels>MAX_CHANNELS
                or ranges>MAX_RANGES or size>MAX_BYTES):
            raise ValueError("Capacité du catalogue GDTF dépassée.")
    return MappingProxyType(index),MappingProxyType(modes)


@dataclass(frozen=True,slots=True)
class Plan:
    entries: tuple
    simple: bool = False
    index: MappingProxyType = field(init=False,repr=False,compare=False)

    def __post_init__(self):
        if not self.entries:
            raise ValueError("Aucun mode à associer.")
        if type(self.simple) is not bool or self.simple and len(self.entries)!=1:
            raise ValueError("Un seul projecteur GDTF simple attendu.")
        index,_ = _index(self.entries)
        object.__setattr__(self,"entries",tuple(index[e.anchor] for e in self.entries))
        object.__setattr__(self,"index",index)

    def for_patch(self,snapshot):
        """Adapt only a GDTF submitted as a bare PATCHSET. MVR/M2 require full identity."""
        if not isinstance(snapshot,Snapshot):
            raise ValueError("Relevé de patch complet attendu.")
        if self.simple:
            entry = self.entries[0]
            device = snapshot.devices.get(entry.anchor)
            if device and not device.name and not entry.mode.matrix:
                row = Fixture(entry.anchor,entry.universe,entry.address,entry.mode.blocks[0].profile)
                bare = _device(entry.anchor,[row],{})
                if device==bare:
                    return Plan((replace(entry,signature=bare.signature),),True)
        return self

    def lookup(self,ident):
        item = self.index.get(_uint(ident))
        if not item:
            raise ValueError("Cet ID est absent du plan d’import.")
        return item._resolve(ident,None)


def prepare(inspection, first_id=1, universe=1, address=1, *, index=None, preserve_ids=False,
            breaks=None):
    if not isinstance(inspection,Inspection) or type(preserve_ids) is not bool:
        raise ValueError("Rapport d’inspection GDTF ou MVR attendu.")
    _uint(universe,32768)
    _uint(address,512)
    fixtures = inspection.fixtures(first_id,universe,address,index=index,preserve_ids=preserve_ids,
                                   breaks=breaks)
    reports = inspection.items if inspection.scene else (inspection.items[index],)
    if any(item.multi and not (item.common_template or item.repeated_heads or item.pixel_template) for item in reports):
        raise ValueError("Catalogue indisponible pour ces breaks multiples.")
    snapshot = Snapshot(0,fixtures)
    cached, entries = {}, []
    pos = 0
    for item in reports:
        device = snapshot.device(fixtures[pos].ident)
        template = item.pixel_template or item.common_template
        count = sum(map(bool, (item.common_template, item.repeated_heads, item.pixel_template)))
        if (not device or count != int(bool(device.origins))
                or count and not (item.multi and item.reference_breaks)):
            raise ValueError("Type de placement non pris en charge par le catalogue.")
        if item.pixel_layout == "M4Pixels" and item.pixel_spans != _widths(device.blocks):
            raise ValueError("Empreintes des départs M4 différentes de l’aperçu.")
        key = (id(item.channels), id(item.blocks), item.mode, item.profile,
               id(template), item.repeated_heads, item.pixel_layout)
        if key not in cached:
            blocks = item.blocks or (Block(item.profile,1),)
            if item.pixel_layout == "M3Pixels":
                if any(type(b) is not Block for b in blocks):
                    raise ValueError("Un bloc direct par référence M3 attendu.")
                blocks = tuple(PixelBlock(b.profile,b.offset,b.name,b.matrix_m,i)
                               for i,b in enumerate(blocks,1))
            cached[key] = Mode(item.mode,bool(item.blocks),blocks,template or item.channels,
                               repeated_heads=item.repeated_heads, pixel_layout=item.pixel_layout)
            if template:
                # Compare one channel at a time instead of cloning the entire preview.
                pairs = zip_longest(_expanded(cached[key]), item.channels, fillvalue=object())
                if any(actual != shown for actual, shown in pairs):
                    raise ValueError("Plages physiques différentes de la description des pixels.")
        mode = cached[key]
        if (item.error or device.name!=mode.name or device.matrix!=mode.matrix
                or device.blocks!=mode.blocks or mode.blocks[0].profile!=item.profile):
            raise ValueError("Le mode analysé ne correspond pas à son plan physique.")
        entries.append(Entry(device.anchor,device.universe,device.address,mode,device.signature,device.origins))
        pos += len(mode.blocks)
    return Plan(tuple(entries), not inspection.scene and not entries[0].mode.matrix)


@dataclass(frozen=True,slots=True)
class Catalog:
    entries: tuple = ()
    index: MappingProxyType = field(init=False,repr=False,compare=False)
    modes: MappingProxyType = field(init=False,repr=False,compare=False)

    def __post_init__(self):
        index,modes = _index(self.entries)
        ordered = sorted(self.entries,key=lambda e:e.anchor)
        object.__setattr__(self,"entries",tuple(index[e.anchor] for e in ordered))
        object.__setattr__(self,"index",index)
        object.__setattr__(self,"modes",modes)

    def associate(self,plan,snapshot,*,revision,confirmed=False):
        _agree(confirmed)
        _require(snapshot,revision)
        if not isinstance(plan,Plan) or any(not e.matches(snapshot.device(e.anchor)) for e in plan.entries):
            raise ValueError("Le patch confirmé ne correspond pas au plan d’import complet.")
        return Catalog(self.entries+plan.entries)

    def lookup(self,snapshot,ident,*,revision):
        _require(snapshot,revision)
        item = self.index.get(_uint(ident))
        if not item:
            raise ValueError("Aucun mode associé à cet ID.")
        if not item.matches(snapshot.device(item.anchor)):
            raise ValueError("Le patch de cet appareil a changé. Reprendre son association.")
        return item._resolve(ident,snapshot.revision)

    def invalid(self,snapshot,*,revision):
        _require(snapshot,revision)
        return tuple(e.anchor for e in self.entries if not e.matches(snapshot.device(e.anchor)))

    def remove(self,ident,*,confirmed=False):
        _agree(confirmed)
        item = self.index.get(_uint(ident))
        if not item:
            raise ValueError("Aucun appareil associé à cet ID.")
        return Catalog(tuple(e for e in self.entries if e is not item))


def _shape(data,keys):
    if type(data) is not dict or data.keys()!=set(keys):
        raise ValueError("Champs de catalogue inconnus ou absents.")


def _items(data,maximum):
    if type(data) is not list or len(data)>maximum:
        raise ValueError("Liste de catalogue invalide.")
    return data


def _mode(data, version):
    layout = data.get("layout") if type(data) is dict else None
    repeated = version >= 3 and layout in ("M4Heads", "M5Heads")
    pixels = layout if version >= 4 and layout in ("M3Pixels", "M4Pixels") else ""
    multiple = bool(pixels) or repeated or version >= 2 and layout == "M5"
    keys = ("name","matrix","blocks","channels")
    _shape(data,(*keys,"layout") if multiple else keys)
    blocks = []
    for row in _items(data["blocks"],512):
        if multiple:
            profile,offset,name,matrix,number = _items(row,5)
            kind = PixelBlock if pixels or blocks or layout == "M4Heads" else HeadBlock
            blocks.append(kind(profile,offset,name,_checked_matrix(matrix),number))
        else:
            profile,offset,name,matrix = _items(row,4)
            blocks.append(Block(profile,offset,name,_checked_matrix(matrix)))
    channels = []
    for row in _items(data["channels"],512):
        geometry,kind,offsets,attribute,target,initial,ranges,degrees = _items(row,8)
        if degrees is not None:
            degrees = tuple(_items(degrees,2))
        parts = _items(ranges,4096)
        if any(len(_items(i,10)) not in (9,10)
               or len(i)==10 and len(_items(i[9],4))!=4 for i in parts):
            raise ValueError("Plage de catalogue tronquée.")
        intervals = tuple(Interval(*i[:9], Condition(*i[9]) if len(i)==10 else None)
                          for i in parts)
        channels.append(ChannelReport(geometry,kind,tuple(_items(offsets,2)),attribute,target,
                                      initial,intervals,degrees))
    return Mode(data["name"],data["matrix"],tuple(blocks),tuple(channels),
                repeated_heads=repeated, pixel_layout=pixels)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj)!=len(pairs):
        raise ValueError("Clé JSON répétée.")
    return obj


def _bad_number(_):
    raise ValueError("Nombre JSON interdit.")


def _digits(text):
    return int(text) if len(text)<=20 else _bad_number(text)


def _payload(catalog,serial):
    devices = []
    version = 1
    for e in catalog.entries:
        row = [e.anchor,e.universe,e.address,e.mode.fingerprint,e.signature]
        if e.mode.multiple:
            version = max(version, e.mode.version)
            row.append(e.origins)
        devices.append(row)
    return {"version":version, "serial":_uint(serial,U64),
            "modes":{key:m.data() for key,m in catalog.modes.items()}, "devices":devices}


def encode(catalog,*,serial=1):
    if not isinstance(catalog,Catalog):
        raise ValueError("Catalogue attendu.")
    payload = _payload(catalog,serial)
    payload["digest"] = _fingerprint(payload)
    return _json(payload)


def _unpack(raw):
    if type(raw) is not bytes or len(raw)>MAX_BYTES:
        raise ValueError("Catalogue binaire incorrect ou supérieur à 16 Mio.")
    try:
        data = json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,parse_constant=_bad_number,
                          parse_int=_digits)
        _shape(data,("version","serial","modes","devices","digest"))
        version = _uint(data["version"],4)
        serial = _uint(data["serial"],U64)
        digest = _digest(data.pop("digest"))
        if digest!=_fingerprint(data):
            raise ValueError("Contenu de catalogue modifié.")
        if type(data["modes"]) is not dict or len(data["modes"])>MAX_MODES:
            raise ValueError("Trop de modes dans le catalogue.")
        modes = {}
        for key,row in data["modes"].items():
            _digest(key)
            mode = _mode(row, version)
            if mode.fingerprint!=key:
                raise ValueError("Empreinte de mode incohérente.")
            modes[key] = mode
        if version != max((mode.version for mode in modes.values()), default=1):
            raise ValueError("Version du catalogue incompatible avec ses modes.")
        entries = []
        for row in _items(data["devices"],MAX_IDS):
            ident,universe,address,key,signature,*extra = _items(row,6)
            mode = modes[_digest(key)]
            if len(extra) != int(mode.multiple):
                raise ValueError("Liste de départs incompatible avec le mode.")
            origins = tuple(tuple(_items(pair,2)) for pair in _items(extra[0],32)) if extra else ()
            entries.append(Entry(ident,universe,address,mode,signature,origins))
        catalog = Catalog(tuple(entries))
        if modes.keys()!=catalog.modes.keys():
            raise ValueError("Mode sans aucune association.")
        return serial,catalog
    except (KeyError,ValueError,TypeError,OverflowError,RecursionError) as exc:
        raise ValueError("Catalogue GDTF illisible, incohérent ou hors limites.") from exc


def decode(raw):
    return _unpack(raw)[1]


class Store:
    """Préférence facultative, publication atomique sous un verrou indépendant."""
    def __init__(self,directory):
        self.path = Path(directory)/FILENAME
        self._setting = LocalSetting(self.path, MAX_BYTES)
        self.reload()

    def reload(self):
        self.original = self.catalog = None
        self.error = ""
        self.serial = 0
        try:
            self.original = self._setting.read()
            if self.original is None:
                self.catalog = Catalog()
            else:
                self.serial,self.catalog = _unpack(self.original)
        except (OSError,ValueError):
            self.error = "Catalogue GDTF illisible. L’écriture est bloquée jusqu’à une relecture valide."
        return self.catalog

    def check(self):
        if self.error or self.catalog is None:
            raise ValueError(self.error or "Catalogue indisponible.")
        if self._setting.read()!=self.original:
            raise ValueError("Catalogue modifié ailleurs. Relire et réexaminer les associations.")

    def save(self,catalog,*,confirmed=False):
        _agree(confirmed)
        self.check()
        if not isinstance(catalog,Catalog):
            raise ValueError("Catalogue GDTF attendu.")
        if catalog==self.catalog:
            raise ValueError("Aucune modification du catalogue.")
        raw = encode(catalog,serial=self.serial+1)
        serial,verified = _unpack(raw)
        if verified!=catalog:
            raise ValueError("La relecture du catalogue diffère de la proposition.")
        self._setting.publish(raw, self.original)
        self.original,self.serial,self.catalog = raw,serial,verified
        return self.catalog
