"""Profils hors ligne, recherche et création d'un lot atomique. Aucune I/O matérielle."""
from dataclasses import dataclass, replace
from functools import lru_cache
import re
import unicodedata

if __package__:
    from . import patchbay, patch_bulk, profiles, sceneio
else:
    import patchbay, patch_bulk, profiles, sceneio


# Mode 16 bits de base et mode 16 bits étendu, tableau 1 du guide Martin.
# Fin de plage réservée sans canal synthétique. Aucun preset de commande.
VIPER = ("SHUTTER=1,DIM=2,C=3,M=4,Y=5,CTO=6,COLOR=7,GOBO=8,GOBOROT=9+10,"
         "GOBO2=11,GOBOROT2=12+13,AUX1=14,AUX2=15,FROST=16,PRISM=17,PRISMROT=18,"
         "IRIS=19,ZOOM=20,FOCUS=21,PAN=22+23,TILT=24+25,CONTROL=26")
EXTENDED = ("SHUTTER=1,DIM=2+3,C=4,M=5,Y=6,CTO=7,COLOR=8,GOBO=9,GOBOROT=10+11,"
            "GOBO2=12,GOBOROT2=13+14,AUX1=15,AUX2=16,FROST=17,PRISM=18,PRISMROT=19,"
            "IRIS=20,ZOOM=21+22,FOCUS=23+24,PAN=25+26,TILT=27+28,CONTROL=29,RESERVED=34")
VIPER_INFO = "Roue FX sur AUX1 et AUX2. CONTROL commande les réglages de la lyre. Laisser à zéro."
BASIC = (
    ("Dimmer", "8 bit", "DIM"),
    ("Dimmer", "16 bit", "DIM16"),
    ("LED", "RGB", "PIXEL"),
    ("LED", "Dimmer + RGB", "RGB"),
    ("LED", "RGBW", "PIXELW"),
    ("LED", "Dimmer + RGBW", "RGBW"),
    ("LED", "Dimmer + RGBAW", "RGBAW"),
    ("Moving Head", "Pan 16 bit", "PAN16"),
    ("Moving Head", "Wash", "WASH"),
    ("Moving Head", "Spot", "SPOT"),
)
FILTERS = ("Manuf.", "Name", "Mode", "Descr.")
MAX = 2**64 - 1


def normalized(value):
    text = unicodedata.normalize("NFKD", value.casefold())
    return "".join(c for c in text if c.isalnum())


@dataclass(frozen=True)
class Model:
    manufacturer: str
    model: str
    mode: str
    token: str
    note: str = ""
    unavailable: int = 0
    source: str = "Lanterne"
    cells: int = 1
    common: str = ""
    tail: str = ""
    partner: str = ""

    @property
    def span(self):
        common = profiles.span(self.common) if self.common else 0
        tail = profiles.span(self.tail) if self.tail else 0
        partner = profiles.span(self.partner) if self.partner else 0
        return common + (profiles.span(self.token)+partner)*self.cells + tail if self.token else self.unavailable

    @property
    def ids_per_unit(self):
        return self.cells*(1+bool(self.partner)) + bool(self.common) + bool(self.tail)

    @property
    def key(self):
        return (self.manufacturer, self.model)

    @property
    def fields(self):
        return self.manufacturer, self.model, self.mode

    @property
    def suggestion(self):
        if self.token in (VIPER, EXTENDED):
            return "Viper 1"
        # L'identité complète est conservée. Seul le nom court proposé au FID
        # est limité pour laisser de la place au numéro dans le champ de 80 octets.
        limit = 68 if self.cells > 1 else 75
        return self.model.encode()[:limit].decode("utf-8", "ignore").rstrip() + " 1"

    @property
    def channels(self):
        if not self.token:
            return ()
        result = ["—"] * profiles.span(self.token)
        for name, positions in profiles.parse(self.token).items():
            for i, number in enumerate(positions):
                result[number-1] = name + (" fine" if i else "")
        if self.ids_per_unit == 1:
            return tuple(result)
        def shared(token):
            return replace(self, token=token, common="", tail="", partner="", cells=1).channels if token else ()
        if self.partner:
            blocks = [("A", result), ("B", shared(self.partner))]
        else:
            blocks = [("", result)]
        pixels = tuple(f"{i+1}{tag}.{ch}" for i in range(self.cells)
                       for tag, section in blocks for ch in section)
        return shared(self.common) + pixels + shared(self.tail)

    def item(self, name, fid, universe, start):
        if self.ids_per_unit != 1:
            raise ValueError("Insère les cellules en un lot depuis le patch.")
        if not self.token:
            raise ValueError(self.note or "Mode indisponible.")
        return patchbay.Fixture(fid, universe, start, self.token, name)


@lru_cache(maxsize=1)
def original_catalog():
    """Référence des bibliothèques personnelles enregistrées avant la version 0.1.0."""
    if __package__:
        from .fixture_ofl import MODES, UNSUPPORTED
    else:
        from fixture_ofl import MODES, UNSUPPORTED
    base = tuple(Model("Generic", name, mode, token, "Vérifie l’ordre exact des canaux de la lampe.")
                 for name, mode, token in BASIC)
    values = [Model("Martin", "MAC Viper Profile", "16 bit", VIPER, VIPER_INFO, source="Martin"),
              Model("Martin", "MAC Viper Profile", "16 bit Extended", EXTENDED,
                    VIPER_INFO + " Réservés de 30 à 34.", source="Martin")]
    values.extend(Model(make, name, mode, token, note, source="OFL")
                  for make, name, mode, token, note in MODES)
    values.extend(Model(make, name, mode, "", note, span, "OFL")
                  for make, name, mode, span, note in UNSUPPORTED)
    values.sort(key=lambda m: (*map(str.casefold, m.key), not m.token, m.span, m.mode.casefold()))
    return (*base, *values)


@lru_cache(maxsize=1)
def builtins():
    """Tous les modes livrés, indépendants du spectacle et des préférences."""
    return _with_supplement(_manufacturer_editions(original_catalog()), (), supplement())


def _manufacturer_editions(catalog):
    """Ne corriger que les futures insertions des empreintes identifiées.

    Le jeton du spectacle reste associé à son implantation d'origine. Il n'y a
    ni réécriture du spectacle, ni remplacement d'une fiche personnelle.
    """
    if __package__:
        from .fixture_maker import CORRECTIONS
    else:
        from fixture_maker import CORRECTIONS
    out = []
    for m in catalog:
        if m.source == "OFL" and m.manufacturer == "Aputure":
            match = CORRECTIONS.get((m.model, m.mode, m.token))
            if match:
                token, note, ref = match
                m = replace(m, token=token, note=f"V1.0 · {ref} · {note}", source="Aputure")
        out.append(m)
    return tuple(out)


# Live catalogs are installed from the UI thread. The bundled collection
# stays a fixed reference for tutorials and personal-library validation.
_snapshot = None


def supplied(snapshot):
    """Project typed, validated public data. Never import a downloaded module."""
    accepted = [Model(*row, source="OFL") for row in snapshot.modes]
    pending = [Model(make, name, mode, "", note, span, "OFL")
               for make, name, mode, span, note in snapshot.unsupported]
    return tuple(accepted+pending)


def _identity(item):
    return tuple(map(normalized, item.fields))


def _upgrade(base, personal, modes):
    """A public, normalized name never wins against a personal or local fixture."""
    # Keep installed modes which disappeared or no longer import. Preserve
    # bundled shortcuts, and only substitute an unambiguous exact identity.
    protected = {_identity(row) for row in personal}
    known = {}
    for row in base:
        k = _identity(row)
        if row.source != "OFL" or k in known:
            protected.add(k)
        known[k] = row
    additions = {}
    for row in modes:
        k = _identity(row)
        if not all(k) or k in additions:
            protected.add(k)
        additions[k] = row
    merged = list(base)
    positions = {row.fields: i for i, row in enumerate(base)}
    for k, row in additions.items():
        if k in protected:
            continue
        old = known.get(k)
        if old is None:
            merged.append(row)
        elif old.fields == row.fields and (row.token or not old.token):
            merged[positions[row.fields]] = row
    tail = sorted(merged[len(BASIC):], key=lambda m: (*map(str.casefold, m.key),
                                                     not m.token, m.span, m.mode.casefold()))
    return (*base[:len(BASIC)], *tail)


def set_public(snapshot):
    global _snapshot
    previous = _snapshot
    _snapshot = snapshot
    try:
        return reload_library()
    except (ValueError, OSError):
        _snapshot = previous
        reload_library()
        raise


def public():
    return _snapshot


_indexes = []
_load_warning = ""


def cached_catalog(fn):
    """All local views, RDM candidates and MCP model keys share this lifetime."""
    getter = lru_cache(maxsize=1)(fn)
    _indexes.append(getter)
    return getter


def reload_library():
    keys.cache_clear()
    for getter in _indexes:
        getter.cache_clear()
    return library()


def warning():
    library()
    return _load_warning


@lru_cache(maxsize=1)
def supplement():
    """Données livrées avec le pupitre. Aucune lecture de profil externe."""
    if __package__:
        from .fixture_supplement import MODES
    else:
        from fixture_supplement import MODES
    return tuple(Model(make, name, mode, token, note, source=source)
                 for make, name, mode, token, note, source, _ in MODES)


def _with_supplement(base, personal, additions):
    """Préserver les noms déjà enregistrés, y compris ceux des anciennes versions."""
    occupied = {_identity(row) for row in (*base, *personal)}
    added = []
    for row in additions:
        key = _identity(row)
        if key not in occupied:
            added.append(row)
            occupied.add(key)
    if not added:
        return base
    tail = sorted((*base[len(BASIC):], *added),
                  key=lambda m: (*map(str.casefold, m.key), not m.token, m.span,
                                 m.mode.casefold()))
    return (*base[:len(BASIC)], *tail)


@cached_catalog
def library():
    global _load_warning
    if __package__:
        from . import user_fixtures
    else:
        import user_fixtures
    base = builtins()
    try:
        extra = user_fixtures.models(base)
    except (OSError, ValueError) as exc:
        _load_warning = str(exc)
        return base
    _load_warning = ""
    if _snapshot is None and not extra:
        return base
    base = original_catalog()
    if _snapshot is not None:
        base = _upgrade(base, extra, _snapshot.modes)
    base = _with_supplement(_manufacturer_editions(base), extra, supplement())
    if not extra:
        return base
    # Keep the bundled Generic shortcuts first. Keep each model's modes
    # together, including personal variants of a built-in model.
    extra = sorted(extra, key=lambda m: (*map(str.casefold, m.key), m.span, m.mode.casefold()))
    return group_models((*base, *extra))


@lru_cache(maxsize=1)
def strips():
    """Modes à cellules autonomes réservés à l'insertion d'un lot complet."""
    if __package__:
        from .fixture_supplement import STRIPS
    else:
        from fixture_supplement import STRIPS
    return tuple(Model(make, model, mode, token, note, source=source, cells=count,
                       common=common, tail=tail, partner=partner)
                 for make, model, mode, token, note, source, _, count, common, tail, partner in STRIPS)


def with_cells(base):
    """Ajouter les blocs multi-FID à un catalogue, sans lire les préférences."""
    modes = _with_supplement(base, (), strips())
    resolved = {(*m.key, m.mode.rsplit(" · ", 1)[0], m.span)
                for m in modes if m.cells > 1 and m.source in ("OFL", "Infinity")}
    return tuple(m for m in modes if m.token or m.source != "OFL" or
                 (*m.fields, m.span) not in resolved)


@cached_catalog
def insertion_catalog():
    # Les sélecteurs RDM et de changement d'un FID restent en mode simple.
    return with_cells(library())


@cached_catalog
def variants():
    groups = {}
    for model in library():
        if model.token:
            groups.setdefault(model.key, []).append(model)
    return {k: tuple(modes) for k, modes in groups.items()}


def group_models(models):
    """Keep the first occurrence per manufacturer and model in a show."""
    brands = {}
    for entry in models:
        brands.setdefault(entry.manufacturer, {}).setdefault(entry.model, []).append(entry)
    return tuple(m for group in brands.values() for modes in group.values() for m in modes)


@lru_cache(maxsize=8192)
def keys(m):
    tags = " ".join(profiles.parse(m.token)) if m.token else ""
    for section in (m.common, m.partner, m.tail):
        if section:
            tags += " " + " ".join(profiles.parse(section))
    model = m.model + " " + MODEL_ALIASES.get(m.key, "")
    if m.token and {"PAN", "TILT"}.issubset(tags.split()):
        tags += " lyre"
    return tuple(map(normalized, (m.manufacturer, model, m.mode, f"{m.span}ch {tags} {m.source}")))


# Pistes de recherche uniquement. L'identité du mode, sa provenance et le
# rapprochement automatique de fiches n'utilisent jamais ces variantes.
MODEL_ALIASES = {
    ("Shehds", "LED Flat Par 18x18W"): "Aluminum Alloy Aluminium",
    ("cameo", "ZENIT W300"): "CLZW300",
}
MAKE_ALIASES = {
    "adj": "americandj", "americandj": "adj", "shehds": "sheds",
    "sheds": "shehds", "nexuslights": "nexuslight", "luxibel": "lexibell",
    "litecraft": "leadcraft", "expolite": "explolite",
}
WIDTH_QUERY = re.compile(r"(?<!\w)(\d{1,3})[ \t-]*(?:ch(?:annels?)?|canal|canaux)\b", re.I)


def search(pool, query, fields=FILTERS, *, available=False):
    text = query[:120].replace("×", "x")
    width = None
    if "Descr." in fields or "Mode" in fields:
        widths = {int(n) for n in WIDTH_QUERY.findall(text)}
        if len(widths) > 1:
            return ()
        if widths:
            width = widths.pop()
            text = WIDTH_QUERY.sub(" ", text)
    words = tuple(filter(None, map(normalized, text.split())))
    columns = tuple(i for i,f in enumerate(FILTERS) if f in fields)

    def matches(m):
        if available and not m.token or width is not None and m.span != width:
            return False
        if not words:
            return True
        parts = keys(m)
        for word in words:
            if any(word in parts[i] for i in columns):
                continue
            if 0 in columns and MAKE_ALIASES.get(word) == parts[0]:
                continue
            if (1 in columns and parts[0] == "cameo" and word.startswith("zenith")
                    and "zenit"+word[6:] in parts[1]):
                continue
            return False
        return True

    return tuple(m for m in pool if matches(m))


def point(value, universe):
    raw = value.strip()
    hit = re.fullmatch(r"(?:(\d{1,5})\.)?[aAdD]?(\d{1,3})", raw, re.ASCII)
    if not hit:
        raise ValueError("Patch 1 attend une adresse comme 1.001 ou A001.")
    u = int(hit[1]) if hit[1] else universe
    start = int(hit[2])
    if not 1 <= u <= 32768 or not 1 <= start <= 512:
        raise ValueError("Univers de 1 à 32768 et adresse de 1 à 512.")
    return u, start


def names(first, count):
    name = first.strip()
    if not name or len(name) > 80 or not 1 <= count <= 1024:
        raise ValueError("Donne un nom de 1 à 80 octets.")
    found = re.search(r"[0-9]+$", name)
    if found and len(found[0]) <= 10:
        prefix, number, width = name[:found.start()], int(found[0]), len(found[0])
        return tuple(prefix + str(number+i).zfill(width) for i in range(count))
    return (name,) if count == 1 else tuple(f"{name} {i+1}" for i in range(count))


def suggested_id(fixtures, count=1):
    if not 1 <= count <= 1024:
        raise ValueError("Quantité de 1 à 1024 attendue.")
    first = 1
    for used in sorted(fixtures):
        if used >= first + count:
            break
        first = used + 1
    if first + count > 65536:
        raise ValueError("Aucune série de FID disponible.")
    return first


def free(fixtures, universe, span, count=1):
    if not 1 <= universe <= 32768 or not 1 <= span <= 512 or not 1 <= count <= 1024:
        raise ValueError("Vérifie l’univers, l’empreinte et la quantité.")
    start = 1
    size = span * count
    if size > 512:
        raise ValueError("Pour cette quantité, indique le départ sur plusieurs univers.")
    for row in sorted((r for r in fixtures.values() if r.universe == universe), key=lambda f: f.start):
        if row.start >= start + size:
            break
        start = max(start, row.end + 1)
    if start + size > 513:
        raise ValueError("Espace insuffisant dans cet univers.")
    return f"{universe}.{start:03d}"


@dataclass(frozen=True)
class Plan:
    revision: int
    rows: tuple
    items: str
    discovery: tuple = ()

    def message(self, tag):
        if not 0 < tag <= MAX:
            raise ValueError("Numéro de demande invalide.")
        if self.discovery:
            source, generation, uids = self.discovery
            return (f"PATCHEDIT {self.revision} {tag} RDMINSERT {source} {generation} "
                    + ",".join(uids) + " " + self.items)
        return f"PATCHEDIT {self.revision} {tag} INSERT {self.items}"


def _packet(row, mode):
    try:
        fields = [s.encode("utf-8").hex().upper() for s in (row.name, *mode.fields)]
        meta = "L1~" + "~".join(fields)
        sceneio.library_fields(meta)
    except (ValueError, UnicodeError):
        raise ValueError("Vérifie le nom (80 octets) et le modèle (192 octets par champ).") from None
    return ":".join(row.parts(False)) + "!" + meta


def prepare(scan, entries):
    """A single, revision-bound write also supports heterogeneous RDM selections."""
    if not scan.scene_done or scan.revision is None or not 0 <= scan.revision < MAX:
        raise ValueError("Relis d’abord le patch.")
    if not 1 <= len(entries) <= 1024:
        raise ValueError("Choisis de 1 à 1024 projecteurs.")
    taken = {}
    for f in scan.fixtures.values():
        taken.setdefault(f.universe, []).append((f.start, f.end, f.ident))
    rows, items, ids = [], [], set()
    for mode, name, fid, u, start in entries:
        if fid in scan.fixtures or fid in ids:
            raise ValueError(f"FID {fid} déjà utilisé. Choisis un autre numéro.")
        if not 1 <= fid <= 65535 or not 1 <= u <= 32768 or not 1 <= start <= 513-mode.span:
            raise ValueError("Vérifie le FID, l’univers et la dernière adresse DMX.")
        row = mode.item(name, fid, u, start)
        for a, b, ident in taken.setdefault(u, []):
            if start <= b and a <= row.end:
                raise ValueError(f"{u}.{max(a,start):03d} déjà prise par le FID {ident}. Vérifie l’adresse sur la lampe.")
        ids.add(fid)
        taken[u].append((start, row.end, fid))
        rows.append(row)
        items.append(_packet(row, mode))
    body = " ".join(items)
    if len(body) > 59991:
        raise ValueError("Lot trop long. Réduis la quantité.")
    return Plan(scan.revision, tuple(rows), body)


def _cells_proposal(scan, mode, label, count, fid, u, channel):
    """Un seul PATCHEDIT, sans scinder un appareil entre deux univers."""
    units = mode.cells
    if not isinstance(units, int) or not 2 <= units <= 512 or mode.span > 512:
        raise ValueError("Découpage de cellules invalide.")
    if count * mode.ids_per_unit > 1024 or fid + count * mode.ids_per_unit > 65536:
        raise ValueError(f"Prévoir {mode.ids_per_unit} FID par appareil, dans la limite de 1 024 par lot.")
    if channel + mode.span > 513:
        raise ValueError(f"Il faut {mode.span} adresses libres dans le même univers.")
    registered = mode in strips()
    if not registered and not set(profiles.parse(mode.token)) <= profiles.ADDITIVE | {"DIM"}:
        raise ValueError("Canal commun ou mécanique interdit dans un bloc de pixels.")
    single = replace(mode, cells=1, common="", tail="", partner="")
    if mode.common:
        keys = set(profiles.parse(mode.common))
        simple = {"DIM", "SHUTTER", "STROBE", "CONTROL", "AUX1", "COLOR"}
        if not registered and ("DIM" not in keys or not keys <= simple):
            raise ValueError("Plan de canaux communs invalide.")
        master = replace(single, mode=mode.mode+" · commun", token=mode.common)
    if mode.tail:
        if not registered:
            raise ValueError("Bloc de fin non référencé pour ce modèle.")
        last = replace(single, mode=mode.mode+" · fin", token=mode.tail)
    if mode.partner:
        if not registered or not set(profiles.parse(mode.partner)) <= profiles.ADDITIVE | {"DIM"}:
            raise ValueError("Second bloc de cellule inconnu.")
        pieces = (("A", replace(single, mode=mode.mode+" · cellule A")),
                  ("B", replace(single, mode=mode.mode+" · cellule B", token=mode.partner)))
    else:
        pieces = (("", replace(single, mode=mode.mode+" · cellule")),)
    entries = []
    for name in names(label, count):
        if channel + mode.span > 513:
            u, channel = u+1, 1
        if mode.common:
            entries.append((master, f"{name} / M", fid, u, channel))
            fid += 1
            channel += master.span
        for n in range(units):
            for suffix, pixel in pieces:
                entries.append((pixel, f"{name} / {n+1:02d}{suffix}", fid, u, channel))
                fid += 1
                channel += pixel.span
        if mode.tail:
            entries.append((last, f"{name} / F", fid, u, channel))
            fid += 1
            channel += last.span
    return prepare(scan, entries)


def proposal(scan, mode, label, qty, first, address, universe):
    if not mode or not mode.token:
        raise ValueError("Choisis un mode DMX puis Select.")
    count = patchbay.number(qty, "Quantity", 1024)
    fid = patchbay.number(first, "FID", 65535)
    u, channel = point(address, universe)
    if mode.ids_per_unit != 1 or mode.common or mode.tail:
        return _cells_proposal(scan, mode, label, count, fid, u, channel)
    rows = patchbay.additions(fid, u, channel, mode.token, count, mode.span)
    return prepare(scan, [(mode, name, row.ident, row.universe, row.start)
                          for name, row in zip(names(label, count), rows)])


@cached_catalog
def catalog_index():
    return {(m.fields, m.token): m for m in library() if m.token}


class Book:
    """Paginated inspection, including the fixture identities of this show."""
    def __init__(self):
        self.scan = patch_bulk.Scan()
        self.modes = {}
        self.identities = {}
        self.cursor = 0

    def accept(self, words):
        self.cursor = self.scan.scene(words, self.cursor)
        for item in words[1:-1]:
            location, info, _ = item.split("!")
            ident = int(location.partition(":")[0])
            row = self.scan.fixtures[ident]
            if ident in self.scan.cells or ident in self.scan.sections:
                continue
            if info.startswith("L1~"):
                _, manufacturer, model, mode = sceneio.library_fields(info)
                if manufacturer:
                    previous = catalog_index().get(((manufacturer, model, mode), row.token))
                    entry = previous or Model(manufacturer, model, mode, row.token, source="Show")
                    self.modes[entry.fields, row.token] = entry
                    self.identities[ident] = entry
                    continue
            if info != "-" and not info.startswith("L1~"):
                f = sceneio.decode_entry(item)
                entry = Model("Show", f.name or f"Fixture {ident}", f.mode or row.mode,
                              row.token, "Mode simple du spectacle. Les plages du GDTF restent dans l’import.", source="GDTF")
            else:
                entry = next((m for m in builtins()[:len(BASIC)] if m.token == row.token),
                             Model("Show", f"Fixture {ident}", "Custom", row.token, source="Show"))
            self.modes[entry.fields, row.token] = entry
            self.identities[ident] = entry
        return self.cursor


_PLAN_ONLY = "Copie du plan DMX uniquement."
_PLAN_LIMIT = "Sans plages, roues, médias ni 3D."
GDTF_PLAN_HINT = _PLAN_ONLY + "\n" + _PLAN_LIMIT


def gdtf_draft(report, index):
    """Build one editable draft from the immutable GDTF preview, never a patch."""
    if report.scene or type(index) is not int or not 0 <= index < len(report.items):
        raise ValueError("Choisir un seul mode GDTF.")
    item = report.items[index]
    if item.error or not item.mode or not item.profile or not item.channels:
        raise ValueError("Plan DMX indisponible.")
    # For a composite mode, profile denotes only the first block.
    if (item.blocks or item.multi or item.reference_breaks or item.pixel_spans
            or item.common_template or item.repeated_heads or item.pixel_template
            or item.fixture or item.addresses or item.projection):
        raise ValueError("Blocs ou départs liés.\nGarder le GDTF complet.")
    if any(not ch.ranges or any(r.condition for r in ch.ranges) for ch in item.channels):
        raise ValueError("Canaux conditionnels.\nGarder le GDTF complet.")
    layout = {ch.target: ch.offsets for ch in item.channels}
    if (any(ch.dmx_break != "1" for ch in item.channels) or len(layout) != len(item.channels)
            or layout != profiles.parse(item.profile)
            or profiles.span(item.profile) != max(n for pair in layout.values() for n in pair)):
        raise ValueError("Plan DMX incomplet ou ambigu.")
    # Missing names are left blank for the editor, never derived from a path.
    maker = "" if report.manufacturer.isspace() else report.manufacturer
    model = "" if report.model.isspace() else report.model
    for title, text in (("Fabricant", maker), ("Modèle", model), ("Mode", item.mode)):
        if not text:
            continue
        try:
            if len(text) > 192 or not text.isprintable() or not normalized(text):
                raise ValueError
            sceneio.library_text(text.encode("utf-8").hex().upper(), 192)
        except ValueError:
            raise ValueError(f"{title} non compatible.\nTexte lisible, 192 octets max.") from None
    return Model(maker, model, item.mode, item.profile,
                     note=f"GDTF · {_PLAN_ONLY} {_PLAN_LIMIT}", source="GDTF")
