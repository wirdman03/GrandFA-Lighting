"""Adaptation hors ligne des matrices OFL épinglées pour l’insertion de groupes.

La table des modes simples et le cache des utilisateurs restent indépendants.
Chaque ligne émise décrit un seul appareil physique dans l’ordre DMX du fichier.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from ui import fixture_ofl as source, fixture_ofl_projection as rules, profiles

REVISION = source.SOURCE.rsplit("/", 1)[-1]
BASE = "https://github.com/OpenLightingProject/open-fixture-library/blob/" + REVISION + "/fixtures/"
CREDIT = dict(source.CREDITS)
PENDING = {(make, model, mode): n for make, model, mode, n, reason in source.UNSUPPORTED
           if reason in ("Matrice à programmer par cellules distinctes", "Plusieurs zones d’intensité ou de couleur")}
CELL_TYPES = {"Intensity", "ColorIntensity", "ColorTemperature", "ColorPreset", "NoFunction",
              "StrobeSpeed", "ShutterStrobe", "StrobeDuration"}


def documents(src):
    """Seule l’archive originale authentifiée par l’empreinte du projet est lue."""
    prefix = "open-fixture-library-" + REVISION + "/fixtures/"
    with Path(src).open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(32768), b""):
            digest.update(chunk)
        if digest.hexdigest() != source.SHA256:
            raise ValueError("Révision OFL non conforme")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r|gz") as tar:
            for member in tar:
                if not member.isfile() or not member.name.startswith(prefix):
                    continue
                name = member.name[len(prefix):]
                if name == "manufacturers.json" or name.endswith(".json") and name[:-5] in CREDIT:
                    if member.size > 256*1024 or not re.fullmatch(r"[\w./-]+", name):
                        raise ValueError("Définition inattendue")
                    yield name[:-5], json.loads(tar.extractfile(member).read())


def matrix_size(fixture, group):
    if (group.get("insert") != "matrixChannels" or group.get("channelOrder") != "perPixel"
            or not group.get("templateChannels")):
        raise rules.Unsupported("Ordre des cellules inconnu")
    repeat = group["repeatFor"]
    if isinstance(repeat, list) and any(not isinstance(x, str) for x in repeat):
        raise rules.Unsupported("Cellule sans identité")
    if isinstance(repeat, list) and len(set(repeat)) != len(repeat):
        raise rules.Unsupported("Cellule en double")
    n = rules.width(fixture, {"channels": [group]}) // len(group["templateChannels"])
    if not 2 <= n <= 512:
        raise rules.Unsupported("Un seul bloc ou plus de 512 cellules")
    return n


def auxiliaries(fixture, keys):
    """Une commande partagée de strobe n'est jamais un gradateur de cellule."""
    result, note = {}, []
    for pos, fine, name, variants, switched in sorted(rules.channels(fixture, {"channels": keys})):
        if (switched or fine is not None or len(variants) != 1 or variants[0].get("constant")
                or variants[0].get("defaultValue", 0) not in (0, "0%")):
            raise rules.Unsupported("Commande commune ambiguë")
        caps = rules.capabilities(variants[0])
        kinds = {c["type"] for c in caps} - {"NoFunction"}
        if (not kinds or not kinds <= {"ShutterStrobe", "StrobeSpeed", "StrobeDuration"}
                or any(c.get("helpWanted") or c.get("switchChannels") for c in caps)
                or caps[0].get("dmxRange", [0])[0] != 0 or
                (caps[0]["type"] == "ShutterStrobe" and
                 caps[0].get("shutterEffect") not in ("Closed", "Open"))):
            raise rules.Unsupported("Repos ou portée de la commande commune à confirmer")
        attr = rules.attribute(fixture, name, caps, {})
        if not attr or attr in result or attr not in ("SHUTTER", "STROBE"):
            raise rules.Unsupported("Commande commune hors périmètre")
        result[attr] = pos
        note.append(f"{attr}={name}")
    if len(result) != len(keys):
        raise rules.Unsupported("Commande commune incomplète")
    return ",".join(f"{k}={v}" for k, v in result.items()), ", ".join(note)


def block(fixture, keys, *, cell=False):
    if not keys:
        return "", ""
    mode = {"name": "Bloc", "channels": keys}
    if cell:
        if any(k is not None and "$pixelKey" not in k for k in keys):
            raise rules.Unsupported("Affectation variable par cellule")
        fixture = dict(fixture, availableChannels=fixture.get("templateChannels", {}), matrix={})
    for _, _, name, variants, _ in rules.channels(fixture, mode):
        for v in variants:
            for cap in rules.capabilities(v):
                kind = cap["type"]
                hsi = kind == "Generic" and name in ("Hue $pixelKey", "Saturation $pixelKey")
                if cell and ((kind not in CELL_TYPES and not hsi) or cap.get("switchChannels")):
                    raise rules.Unsupported("Cellule mécanique, commutée ou de service")
                if kind in ("ShutterStrobe", "StrobeSpeed", "Maintenance") and cap.get("helpWanted"):
                    raise rules.Unsupported("Repos à confirmer dans la notice")
                if kind == "Maintenance" and cap.get("dmxRange", [0])[0] == 0:
                    raise rules.Unsupported("Fonction de service à zéro")
    try:
        token, note = rules.profile(fixture, mode)
    except rules.Unsupported as error:
        if cell or str(error) != "Aucune intensité compatible avec le master":
            raise
        return auxiliaries(fixture, keys)
    if cell and not set(profiles.parse(token)).intersection(profiles.ADDITIVE | {"DIM"}):
        raise rules.Unsupported("Cellule sans niveau")
    return token, note.replace("$pixelKey", "cellule")


def twin_plan(fixture, mode, footprint):
    """Vérifier deux blancs contigus ou deux sections DIM/CCT identiques.

    Les positions viennent du mode explicite. Aucun blanc n'est envoyé en AUX
    lorsque le gradateur virtuel doit contrôler les deux sources.
    """
    keys = mode["channels"]
    unknown = rules.Unsupported("Sections différentes ou non contiguës")
    if (any(not isinstance(q, str) for q in keys) or len(keys) != footprint or
            not 2 <= footprint <= 512 or len(set(keys)) != len(keys) or
            any(int(n) != footprint for label in (mode["name"], mode.get("shortName", ""))
                for n in re.findall(r"\b(\d+)[ -]?ch(?:annels?)?\b", label, re.I))):
        raise unknown
    parts = sorted(rules.channels(fixture, mode))
    if any(switch or len(vs) != 1 for _,_,_,vs,switch in parts):
        raise unknown
    if len(parts) == 4 and [a[2] for a in parts] == [
            "Dimmer", "Color Temperature", "Dimmer 2", "Color Temperature 2"]:
        a, b = 0, footprint
        note = "Deux zones avec gradateur et température du blanc."
    else:
        whites = []
        for pos, fine, name, vs, _ in parts:
            caps = rules.capabilities(vs[0])
            if len(caps) != 1 or caps[0]["type"] != "ColorIntensity":
                raise unknown
            tone = caps[0]["color"]
            if tone in ("Cold White", "Warm White"):
                whites.append((pos-1, fine or pos, "froid" if tone == "Cold White" else "chaud"))
        if (len(whites) != 2 or whites[0][2] == whites[1][2] or whites[0][1] != whites[1][0]):
            raise unknown
        a, b = whites[0][0], whites[1][1]
        note = "Blanc " + whites[0][2] + " puis blanc " + whites[1][2] + "."
    if (b-a) % 2:
        raise unknown
    mid = (a+b)//2
    left = block(fixture, keys[a:mid])[0]
    right = block(fixture, keys[mid:b])[0]
    if (left != right or set(profiles.parse(left)) not in ({"DIM","CCT"}, {"W"})
            or profiles.span(left) != mid-a):
        raise unknown
    before, front = block(fixture, keys[:a])
    after, back = block(fixture, keys[b:])
    if any(value and not set(profiles.parse(value)) <= profiles.ADDITIVE for value in (before, after)):
        raise unknown
    if sum(profiles.span(t) for t in (before, left, right, after) if t) != footprint:
        raise unknown
    return left, 2, before, after, " · ".join(t for t in ("OFL", note, front, back) if t)


def plan(fixture, mode, footprint):
    keys = mode["channels"]
    indexes = [i for i, ch in enumerate(keys) if isinstance(ch, dict)]
    if not indexes:
        return twin_plan(fixture, mode, footprint)
    if len(indexes) != 1:
        raise rules.Unsupported("Blocs de cellules hétérogènes")
    index = indexes[0]
    matrix = keys[index]
    count = matrix_size(fixture, matrix)
    if (not 1 <= footprint <= 512 or rules.width(fixture, mode) != footprint
            or any(int(n) != footprint for label in (mode["name"], mode.get("shortName", ""))
                   for n in re.findall(r"\b(\d+)[ -]?ch(?:annels?)?\b", label, re.I))):
        raise rules.Unsupported("Empreinte source divergente")
    if any(key in set(keys[:index]) for key in keys[index+1:] if key is not None):
        raise rules.Unsupported("Canal commun répété")
    cell, info = block(fixture, matrix["templateChannels"], cell=True)
    before, front = block(fixture, keys[:index])
    after, back = block(fixture, keys[index+1:])
    width = profiles.span(cell) * count + sum(profiles.span(v) for v in (before, after) if v)
    if width != footprint:
        raise rules.Unsupported("Somme des blocs différente de la largeur")
    note = " · ".join(k for k in [
        f"OFL · {count} cellules de {profiles.span(cell)} canaux",
        "Début " + front if front else "", "Cellules " + info if info else "",
        "Fin " + back if back else ""] if k)
    if not note.isprintable() or len(note.encode()) > 1024:
        raise rules.Unsupported("Note trop longue")
    return cell, count, before, after, note


def compile_rows(archive):
    brands, lookup = {}, {}
    for key, doc in documents(archive):
        if key == "manufacturers":
            brands = {k: v["name"].strip() for k, v in doc.items() if k != "$schema"}
        elif "modes" in doc and rules.light(key, doc):
            lookup[key] = doc["name"].strip()
    if not brands or set(lookup) != set(CREDIT):
        raise ValueError("Fabricants ou références différents de la révision OFL")
    targets = {k: (brands[k.split("/")[0]], v) for k,v in lookup.items()}
    issues, rows, refs, seen = [], [], {}, set()
    for key, doc in documents(archive):
        if key not in targets:
            continue
        for m in doc["modes"]:
            identity = (*targets[key], m["name"].strip())
            if identity not in PENDING:
                continue
            if identity in seen:
                raise ValueError("Mode répété")
            seen.add(identity)
            make, model, name = identity
            try:
                cell, count, before, after, note = plan(doc, m, PENDING[identity])
                label = f"{name} · {count} cellules"
                if len((label+" · cellule").encode()) > 192:
                    raise rules.Unsupported("Identité de cellule trop longue")
            except rules.Unsupported as err:
                issues.append((*identity, str(err)))
                continue
            ref = "OFL-" + key
            refs[ref] = BASE + key + ".json"
            rows.append((make, model, label, cell, note, "OFL", ref, count, before, after))
    if seen != set(PENDING):
        raise ValueError("Matrice absente de la révision")
    return tuple(sorted(rows)), dict(sorted(refs.items())), tuple(sorted(issues))


def render(rows, refs):
    out = ['"""Matrices par cellules · sources, licence MIT et crédits dans fixture_ofl.py.',
           'Génération hors ligne par tools/build_fixture_pixels.py."""', "", "STRIPS = ("]
    out.extend("    "+repr(row)+"," for row in rows)
    out.extend([")", "", "REFERENCES = {"])
    out.extend("    "+repr(k)+": "+repr(v)+"," for k,v in refs.items())
    return ("\n".join(out+["}"])+"\n").encode()


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT/"ui"/"fixture_pixels.py")
    args = parser.parse_args()
    rows, refs, errors = compile_rows(args.archive)
    data = render(rows, refs)
    if args.check:
        if args.output.read_bytes() != data:
            parser.error("Résultat différent de la source annoncée")
    else:
        with args.output.open("xb") as dest:
            dest.write(data)
    print(len(rows), "modes et", len(refs), "références.")
    print(dict(Counter(e[-1] for e in errors)))


if __name__ == "__main__":
    main()
