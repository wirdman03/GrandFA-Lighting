"""Projeter explicitement un GDTF à liens entre blocs, hors import ordinaire."""
if __package__:
    from . import exchange as ex, gdtf_catalog as cat, sceneio
    from .gdtf_cells import _check_basis, check_blocks
    from .gdtf_links import Book, Link, Mode, Place
    from .gdtf_ranges import _bind_local
else:
    import exchange as ex
    import gdtf_catalog as cat
    import sceneio
    from gdtf_cells import _check_basis, check_blocks
    from gdtf_links import Book, Link, Mode, Place
    from gdtf_ranges import _bind_local


def _layout(mode):
    """Une origine par départ, même quand son premier bloc commence plus loin."""
    blocks = mode.blocks
    if type(blocks) is not tuple or not 2 <= len(blocks) <= 512:
        raise ValueError("Deux à 512 blocs physiques sont nécessaires.")
    layouts = []
    numbers = []
    for i, block in enumerate(blocks, 1):
        kind = ex.Block
        if mode.kind in ("M4", "M5"):
            kind = ex.HeadBlock if i == 1 and mode.kind == "M5" else ex.PixelBlock
        if type(block) is not kind:
            raise ValueError("Nature du bloc incompatible avec le mode GDTF.")
        checked = cat._block(block)
        _check_basis(checked.matrix_m, "bloc GDTF")
        if mode.kind == "M3" and block.offset != 1:
            raise ValueError("Le décalage M3 doit être intégré au profil.")
        layouts.append(ex.parse(block.profile))
        number = i if mode.kind == "M3" else 1
        numbers.append(block.number if kind is not ex.Block else number)
    if sum(map(len, layouts)) > 512:
        raise ValueError("Plus de 512 canaux physiques.")
    if mode.kind == "M2":
        cat._check_layout(blocks, True)
    else:
        if (not 2 <= numbers[-1] <= 32 or sorted(numbers) != numbers
                or set(numbers) != set(range(1, numbers[-1] + 1))
                or len({b.name for b in blocks if b.name}) != len(blocks)):
            raise ValueError("Série de départs incomplète ou noms de blocs ambigus.")
        if mode.kind in ("M4", "M5"):
            head = int(mode.kind == "M5")
            if (len(blocks) <= numbers[-1] or numbers[head] != 1
                    or head and (blocks[0].offset != 1 or not any(1 in pair for pair in layouts[0].values()))
                    or any(not (ex.ADDITIVE | {"DIM"}).intersection(row) for row in layouts[head:])):
                raise ValueError("Départs de pixels ou tête commune incompatibles.")
        for number in range(1, numbers[-1] + 1):
            check_blocks(b for b, n in zip(blocks, numbers) if n == number)
    return layouts, numbers


def _location(mode, p, layouts, numbers):
    i = cat._uint(p.block, len(mode.blocks)) - 1
    b, ch = mode.blocks[i], p.channel
    if (cat._uint(p.number, 32) != numbers[i] or p.name != (b.name or ch.geometry)
            or ch.target not in layouts[i] or type(p.offsets) is not tuple
            or p.offsets != tuple(b.offset+k-1 for k in layouts[i][ch.target])
            or any(type(k) is not int for k in p.offsets)):
        raise ValueError("Adresse physique ou attribut du lien incohérent.")
    # Une section commune peut être réduite à son intervalle utile et les
    # deux octets d’un canal doivent avoir subi exactement la même translation.
    direct = mode.kind == "M3" or not b.name or type(b) is ex.HeadBlock
    if direct:
        if ch.dmx_break != str(p.number) or ch.offsets != p.offsets:
            raise ValueError("Départ ou offsets directs incompatibles.")
    elif ch.dmx_break != "Overwrite":
        raise ValueError("Départ Overwrite requis pour une référence.")
    delta = p.offsets[0] - ch.offsets[0]
    if (not 0 <= delta < b.offset or p.offsets != tuple(k + delta for k in ch.offsets)):
        raise ValueError("Translation du canal GDTF incohérente.")
    return delta


def _repetitions(mode, points):
    # Le lecteur limite M2 à un modèle par étage et M5 compact à un
    # modèle de pixel. Une tête répétée M4/M5 peut utiliser plusieurs
    # modèles de même profil, son seul libellé ne suffit pas à les relier.
    if mode.kind != "M2" and (mode.kind != "M5" or any(" / " in b.name for b in mode.blocks)):
        return
    declared = [set() for _ in mode.blocks]
    for p in points.values():
        declared[p.block-1].add(p.channel.node)
    roles = {}
    for b, nodes in zip(mode.blocks, declared):
        if not b.name or type(b) is ex.HeadBlock:
            continue
        model = (b.profile, nodes)
        if roles.setdefault(b.name.count(" / "), model) != model:
            raise ValueError("Conditions ou profils incomplets entre occurrences du même modèle.")


def _graph(mode, layouts, numbers):
    """Rattacher chaque extrémité aux octets du profil physique correspondant."""
    points, reports, targets = {}, {}, set()
    wheels, slots, shifts, occurrences = {}, {}, {}, {}
    between = False
    cost = 0
    if type(mode.links) is not tuple or not 1 <= len(mode.links) <= 512:
        raise ValueError("Aucun graphe de conditions exploitable.")
    for link in mode.links:
        if type(link) is not Link or type(link.masters) is not tuple or len(link.masters) != 1:
            raise ValueError("Le maître de chaque condition doit être unique.")
        master = link.masters[0]
        for p in (master, link.target):
            if type(p) is not Place or type(p.channel) is not ex.ChannelReport:
                raise ValueError("Extrémité de liaison invalide.")
            ch = p.channel
            if ch.node not in reports:
                cat._check_channel(ch, wheels, slots, physical=ch.dmx_break != "Overwrite")
                reports[ch.node] = ch
            elif reports[ch.node] is not ch:
                raise ValueError("Plusieurs déclarations pour le même canal.")
            delta = _location(mode, p, layouts, numbers)
            if shifts.setdefault(p.block, delta) != delta:
                raise ValueError("Décalages de canaux contradictoires dans un bloc.")
            occurrences.setdefault(ch.node, set()).add(p.block)
            address = (p.block, ch.target)
            if address not in points:
                points[address] = p
                cost += len(ch.ranges)
                if cost > cat.MAX_RANGES:
                    raise ValueError("Plus de 65 536 plages physiques de canaux.")
            elif points[address] != p:
                raise ValueError("Occurrence de canal contradictoire.")
        target = (link.target.block, link.target.channel.target)
        c = link.target.channel.condition
        if not c or not isinstance(c.reference, str) or c.channel != master.channel.node or target in targets:
            raise ValueError("Maître incorrect ou dépendant en double.")
        targets.add(target)
        between |= master.block != link.target.block
    if not between:
        raise ValueError("Liens entre blocs requis. Utiliser le patch ordinaire pour les liens locaux.")
    if any(p.channel.condition and key not in targets for key, p in points.items()):
        raise ValueError("Un maître intermédiaire est privé de sa propre condition.")
    if any(link.scope == "Entre blocs" and len(occurrences[link.masters[0].channel.node]) != 1
           for link in mode.links):
        raise ValueError("Le maître interblocs possède plusieurs occurrences.")
    _repetitions(mode, points)
    _bind_local(tuple(reports.values()), None, cascade=True)


def origins_count(book: Book, mode: Mode) -> int:
    """Valider la provenance, le graphe et la disposition avant saisie des adresses."""
    if (type(book) is not Book or type(mode) is not Mode or type(book.modes) is not tuple
            or not 1 <= len(book.modes) <= 256 or not any(m is mode for m in book.modes)
            or any(type(m) is not Mode for m in book.modes)
            or sum(m.name == mode.name for m in book.modes) != 1):
        raise ValueError("Choisir un mode unique dans la lecture courante du fichier.")
    if cat._digest(book.sha256)[:12] != book.digest:
        raise ValueError("Empreinte du fichier GDTF incohérente.")
    if mode.warning or mode.kind not in ("M2", "M3", "M4", "M5"):
        raise ValueError("Diagnostic incomplet ou géométrie de blocs non vérifiée.")
    ex.gdtf_name(mode.name)
    layouts, numbers = _layout(mode)
    _graph(mode, layouts, numbers)
    return numbers[-1]


def _build(book, mode, anchor, origins):
    count = origins_count(book, mode)
    cat._uint(anchor, 65536 - len(mode.blocks))
    if (type(origins) is not tuple or len(origins) != count
            or any(type(o) is not tuple or len(o) != 2
                   or type(o[0]) is not int or not 1 <= o[0] <= 32768
                   or type(o[1]) is not int or not 1 <= o[1] <= 512 for o in origins)):
        raise ValueError(f"Indiquer {count} origine(s) dans l’ordre des départs GDTF.")
    top = ex.Fixture(anchor, *origins[0], mode.blocks[0].profile, mode=mode.name,
                     source=f"Lanterne-GDTF-{book.sha256}.gdtf")
    rows = tuple(ex._expand(top, mode.blocks, () if count == 1 else origins))
    ex._validate_patch(rows)
    sceneio.pages(rows)
    expected = cat.Snapshot(0, rows).device(anchor)
    if not expected or not expected.matrix or len(expected.blocks) != len(rows):
        raise ValueError("La projection ne décrit pas un appareil complet.")
    return rows, expected


def project(book: Book, mode: Mode, anchor: int, origins: tuple) -> tuple[ex.Fixture, ...]:
    """Proposition sans effet sur le moteur. Le premier ID porte la source et le mode."""
    return _build(book, mode, anchor, origins)[0]


def verify(book: Book, mode: Mode, scene: cat.Snapshot, anchor: int) -> tuple[ex.Fixture, ...]:
    """Recalculer les intervalles aux adresses actuelles, hors poses utilisateur."""
    if type(scene) is not cat.Snapshot:
        raise ValueError("Lecture complète du patch requise.")
    current = scene.device(cat._uint(anchor))
    if not current or not current.matrix:
        raise ValueError("Sélectionner l’ancre de l’appareil projeté.")
    origins = current.origins or ((current.universe, current.address),)
    rows, expected = _build(book, mode, anchor, origins)
    # Les deux instantanés normalisent de la même manière les blocs M3,
    # les matrices locales et les identités portées par le seul premier ID.
    if current != expected:
        raise ValueError("Source, mode, profils ou disposition du patch différents. Relire le fichier et le patch.")
    return rows
