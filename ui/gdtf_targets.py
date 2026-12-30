"""Préparer les valeurs absolues d’une seule composante interblocs, sans envoi."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping

if __package__:
    from . import gdtf_links as links
    from .gdtf_catalog import Channel, Snapshot, U64
    from .gdtf_program import Choice, ids_text
    from .gdtf_ranges import ChannelReport, Condition, Interval
    from .profiles import ATTRIBUTES, parse
else:
    import gdtf_links as links
    from gdtf_catalog import Channel, Snapshot, U64
    from gdtf_program import Choice, ids_text
    from gdtf_ranges import ChannelReport, Condition, Interval
    from profiles import ATTRIBUTES, parse


MAX_WRITES = 128
MAX_BYTES = 4096


def _graph(mode, link):
    if (not isinstance(mode, links.Mode) or mode.warning or mode.kind not in ("M2", "M3", "M4", "M5")
            or type(mode.blocks) is not tuple or not 2 <= len(mode.blocks) <= 512
            or type(mode.links) is not tuple or not 1 <= len(mode.links) <= 511
            or not isinstance(link, links.Link) or not any(edge is link for edge in mode.links)):
        raise ValueError("Choisir un lien de ce mode entre deux blocs vérifiés.")
    places, parents, children = {}, {}, defaultdict(list)

    def register(p):
        if (not isinstance(p, links.Place) or type(p.block) is not int or not 1 <= p.block <= len(mode.blocks)
                or not isinstance(p.channel, ChannelReport) or type(p.channel.target) is not str
                or p.channel.target not in ATTRIBUTES
                or type(p.channel.offsets) is not tuple or p.channel.bits not in (8, 16)
                or type(p.number) is not int or not 1 <= p.number <= 32
                or type(p.offsets) is not tuple or len(p.offsets) != len(p.channel.offsets)
                or any(type(n) is not int or not 1 <= n <= 512 for n in p.offsets)
                or type(p.channel.ranges) is not tuple or not p.channel.ranges
                or not isinstance(p.channel.ranges[0], Interval)):
            raise ValueError("Bloc ou canal lié incomplet.")
        # _expand partage la même occurrence physique entre les frères. Le nom
        # XML seul ne distingue ni deux pixels, ni deux têtes du même modèle.
        if places.setdefault((p.block, p.channel.target), p) is not p:
            raise ValueError("Plusieurs occurrences pour le même bloc et attribut.")

    for edge in mode.links:
        if not isinstance(edge, links.Link) or type(edge.masters) is not tuple or len(edge.masters) != 1:
            raise ValueError("Maître absent ou ambigu entre plusieurs blocs.")
        child, master = edge.target, edge.masters[0]
        register(child)
        register(master)
        condition = child.channel.condition
        if (not isinstance(condition, Condition) or type(condition.reference) is not str
                or condition.channel != master.channel.node or condition.bits != master.channel.bits
                or id(child) in parents):
            raise ValueError("Dépendance absente, répétée ou incompatible avec le maître.")
        parents[id(child)] = master
        children[id(master)].append(child)

    if link.target.block == link.masters[0].block:
        raise ValueError("Choisir un lien entre deux blocs distincts.")
    # Un seul parent par canal. Toute occurrence inaccessible depuis une racine
    # appartient à un cycle ou en dépend. Le parcours reste borné et non récursif.
    ordered, visited = (), 0
    for root in places.values():
        if id(root) in parents:
            continue
        if root.channel.condition is not None:
            raise ValueError("Maître intermédiaire sans sa propre dépendance.")
        family = [root]
        for parent in family:
            family.extend(children.get(id(parent), ()))
        visited += len(family)
        if any(p is link.target for p in family):
            ordered = tuple(family)
    if visited != len(places) or visited > 512:
        raise ValueError("Cycle ou dépassement de la couverture physique du mode.")
    if not 2 <= len(ordered) <= MAX_WRITES:
        raise ValueError(f"Préparer ensemble 2 à {MAX_WRITES} canaux liés, sans fractionnement.")
    return ordered, parents


def component(mode: links.Mode, link: links.Link) -> tuple[links.Place, ...]:
    """2 à 128 canaux. Racine puis niveaux successifs, frères dans l’ordre de mode.links."""
    return _graph(mode, link)[0]


def _resolve(ordered, parents, codes):
    if type(codes) is not tuple or len(codes) != len(ordered):
        raise ValueError("Fournir un tuple complet de codes DMX dans l’ordre des canaux liés.")
    values, result = {}, []
    for p, code in zip(ordered, codes):
        ch = p.channel
        master = parents.get(id(p))
        raw = values[id(master)] if master is not None else None
        try:
            part = ch.ranges[ch.locate_index(code, raw)]
            c = part.condition
            if (not part.first <= code <= part.last
                    or (c is None) != (master is None)
                    or (c is not None and (c.reference != ch.condition.reference
                                           or c.bits != ch.condition.bits or not c.first <= raw <= c.last))):
                raise ValueError("La plage ne couvre pas les codes proposés.")
        except (AttributeError, IndexError, TypeError):
            raise ValueError("Plage ou condition GDTF incomplète.") from None
        except ValueError as exc:
            raise ValueError(f"Bloc {p.block} · {ch.target} · {exc}") from None
        values[id(p)] = code
        result.append(part)
    return tuple(result)


def resolve(mode: links.Mode, link: links.Link, codes: tuple[int, ...]) -> tuple[Interval, ...]:
    """Une plage par cible de component, d’après le code brut du maître immédiat."""
    return _resolve(*_graph(mode, link), codes)


def choice(book, mode, link, scene, grid, anchor, codes: tuple[int, ...]) -> Choice:
    """Préparer 2 à 128 triplets en 4 096 octets maximum, garde et révision comprises.

    Le tuple des codes suit component. La question cite les ID à leur
    première apparition, la confirmation conserve aussi l’ordre de la grille.
    """
    if __package__:
        from .gdtf_projection import verify
    else:
        from gdtf_projection import verify

    if (not isinstance(book, links.Book) or type(book.modes) is not tuple
            or not 1 <= len(book.modes) <= 256 or not any(m is mode for m in book.modes)
            or not isinstance(scene, Snapshot) or type(anchor) is not int or not 1 <= anchor <= 65535):
        raise ValueError("Relire le fichier, le mode et l’ancre dans le patch.")
    rev = getattr(grid, "revision", None)
    if type(rev) is not int or rev != scene.revision:
        raise ValueError("Révisions différentes ou absentes. Relire le patch et la sélection.")
    if not 0 <= rev < U64:
        raise ValueError("Aucune révision suivante disponible pour cette édition.")
    ordered, parents = _graph(mode, link)
    if anchor + len(mode.blocks) - 1 > 65535:
        raise ValueError("Les ID du montage dépassent 65535 pour cette ancre.")
    _resolve(ordered, parents, codes)
    ids = tuple(dict.fromkeys(anchor + p.block - 1 for p in ordered))
    points, blind = getattr(grid, "points", None), getattr(grid, "blind", None)
    group = getattr(grid, "group", 0)
    if type(blind) is not bool or type(group) is not int or group != 0:
        raise ValueError("Relire la sélection courante et le mode Direct ou Aveugle.")
    selected = tuple(points) if isinstance(points, Mapping) and len(points) == len(ids) else ()
    if (not 2 <= len(ids) == len(selected) or any(type(i) is not int for i in selected)
            or set(selected) != set(ids)):
        raise ValueError(f"Sélectionner exactement les {len(ids)} ID concernés · {ids_text(ids)}.")

    rows = verify(book, mode, scene, anchor)
    if (len(rows) != len(mode.blocks)
            or any(f.ident != anchor + i for i, f in enumerate(rows))):
        raise ValueError("Projection incomplète ou ordre des blocs incohérent.")
    words = ["SETCELLS"]
    for p, code in zip(ordered, codes):
        row = rows[p.block - 1]
        attr = p.channel.target
        offsets = parse(row.profile).get(attr)
        if not offsets or len(offsets) != len(p.channel.offsets):
            raise ValueError(f"ID {row.ident} · {attr} absent ou de résolution différente.")
        addresses = tuple(row.address + offset - 1 for offset in offsets)
        level = Channel(p.channel, offsets, addresses).level(code)
        words.extend((str(row.ident), attr, str(level)))
    body = " ".join(words)
    if len(f"PROGEDIT {rev} {body}".encode("ascii")) > MAX_BYTES:
        raise ValueError(f"Commande de plus de {MAX_BYTES} octets. Aucun envoi partiel.")
    context = "Aveugle" if blind else "Direct"
    question = (f"{context} · Ancre {anchor} · ID {ids_text(ids)}. "
                f"Remplacer {len(ordered)} valeurs absolues avant corrections et mélange ?")
    rank = next(i for i, edge in enumerate(mode.links) if edge is link)
    binding = (book.sha256, mode.name, rank, rows, selected, blind, codes)
    return Choice("BLOCKS", anchor, rev, question, body, "PROGEDIT", binding)
