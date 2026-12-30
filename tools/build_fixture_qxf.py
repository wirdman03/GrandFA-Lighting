"""Génère le complément de patch QLC+ à partir de l'inventaire verrouillé.

Aucune requête et aucune extraction. Les entrées passées au convertisseur sont
vérifiées contre les identifiants du dépôt et leurs empreintes de réception.
L'application n'importe ni ce générateur ni les archives.
"""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from ui import fixture_qxf as qxf, profiles

REVISION = "b31d589dc2315e2f403fb70417a170fe4d214310"
LOCK = "1240b972fd8e55e69478061b141e377fcc462b08228504bf8a2ab5c8f78f6199"
LICENSE_SHA = "0cec06e0e55fbc3dc5cee4fca9b607f66cb8f4e4dbcf3b3c013594dd156732e9"
SOURCE = "https://github.com/mcallegari/qlcplus/blob/" + REVISION + "/resources/fixtures/"
# Alias d'affichage propres à cette révision, après comparaison des empreintes.
ALIAS = {
    ("shehds", "ledflatpar18x18wrgbwauv"): "LED Flat Par 18x18W",
    ("shehds", "ledflatpar7x18wrgbwauv"): "LED Flat Par 7x18W RGBWA+UV Light",
}
MAKES = {"shehds": "Shehds", "cameo": "cameo", "fun-generation": "Fun Generation",
         "adj": "American DJ", "american dj": "American DJ", "eliminator": "Eliminator Lighting"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def expected_rows(raw):
    if sha(raw) != LOCK:
        raise ValueError("Inventaire inattendu")
    doc = json.loads(raw)
    if doc["rev"] != REVISION:
        raise ValueError("Révision inattendue")
    return {path: (size, digest) for path, size, digest in doc["keep"]}


def verified_content(data, record):
    size, digest = record
    git = hashlib.sha1(b"blob " + str(size).encode() + b"\x00" + data).hexdigest()
    if not 0 < len(data) == size <= 350_000 or git != digest:
        raise ValueError("Révision du profil différente")
    return data


def public_tree(directory):
    """Alternative reproductible depuis les fichiers publics QLC+ au commit REVISION."""
    base = Path(directory).resolve(strict=True)
    source = base/"resources"/"fixtures"
    rows = expected_rows((ROOT/"tools"/"fixture_qxf_inventory.json").read_bytes())
    for key in sorted(rows):
        path = source / key
        if (path.resolve(strict=True) != path or not path.is_file()
                or path.stat().st_size != rows[key][0]):
            raise ValueError(f"Chemin absent ou taille différente pour {key}")
        yield key, verified_content(path.read_bytes(), rows[key])


def load(directory, *, complete=True):
    """Lire uniquement les segments pour lesquels la relecture a réussi."""
    folder = Path(directory)
    expected = expected_rows((folder / "choix.json").read_bytes())
    done, recorded = [], {}
    with (folder / "reception.jsonl").open(encoding="utf-8") as log:
        for line in log:
            if not line.endswith("\n") and not complete:
                break
            row = json.loads(line)
            if isinstance(row, dict):
                if row.get("version") != REVISION:
                    raise ValueError("En-tête inattendu")
            elif row[1] == "vérifié":
                if row[2] in done or not re.fullmatch(r"sources-[0-9]{2}\.zip", row[2]):
                    raise ValueError("Nom de segment inattendu")
                done.append(row[2])
            else:
                if row[1] in recorded or (row[2], row[3]) != expected[row[1]]:
                    raise ValueError("Fichier absent du périmètre ou reçu deux fois")
                recorded[row[1]] = row
    keep = sorted(n for n, row in recorded.items() if row[-1] in done)
    if not keep or complete and keep != sorted(expected):
        raise ValueError("Les archives ne couvrent pas toute la sélection")
    # La priorité en cas de doublon ne dépend jamais de l'ordre de collecte.
    from contextlib import ExitStack
    with ExitStack() as stack:
        manifest = {}
        if len(done) > 40:
            raise ValueError("Trop de segments")
        for name in sorted(done):
            archive = folder / name
            if archive.is_symlink() or archive.stat().st_size > 15_000_000:
                raise ValueError("Archive inattendue")
            z = stack.enter_context(ZipFile(archive))
            for entry in z.infolist():
                key = entry.filename
                if key not in recorded or recorded[key][-1] != name or key in manifest:
                    raise ValueError("Archive et reçu différents")
                if not 0 < entry.file_size == expected[key][0] <= 350_000:
                    raise ValueError("Longueur inattendue")
                manifest[key] = z, entry
        if set(manifest) != set(keep):
            raise ValueError("Segment incomplet")
        for key in keep:
            archive, entry = manifest[key]
            data = verified_content(archive.read(entry), expected[key])
            if sha(data) != recorded[key][4]:
                raise ValueError("Échec de la vérification du contenu")
            yield key, data


def identity(make, model):
    return qxf.identity(make), qxf.identity(model)


def signature(token):
    return profiles.span(token), tuple(sorted(profiles.parse(token).items()))


def initial():
    # La vérification des fichiers bruts ne charge pas le catalogue de référence.
    from ui import fixture_ofl
    for make, name, mode, token, _ in fixture_ofl.MODES:
        yield make, name, mode, token
    for make, name, mode, _, _ in fixture_ofl.UNSUPPORTED:
        yield make, name, mode, ""


def project(inputs, *, base=None, cells=None):
    installed, registered, blocked = {}, defaultdict(set), defaultdict(set)
    for make, model, mode, token in initial() if base is None else base:
        key = identity(make, model)
        installed[key] = (make, model)
        blocked[key].add(qxf.identity(mode))
        if token:
            registered[key].add(signature(token))
    prior = {k: {n for n, _ in v} for k, v in registered.items()}
    additions, credits, issues = [], {}, []
    for path, raw in inputs:
        try:
            definition = qxf.read(raw)
        except ValueError as error:
            issues.append((path, "", "fichier", str(error)))
            continue
        make = MAKES.get(definition.make.casefold(), definition.make)
        model = ALIAS.get(identity(make, definition.model), definition.model)
        if make.casefold() == "chauvet":
            matches = [m for m in ("Chauvet DJ", "Chauvet Professional")
                       if identity(m, model) in installed]
            if len(matches) == 1:
                make = matches[0]
        key = identity(make, model)
        make, model = installed.setdefault(key, (make, model))
        for label, reason in definition.skipped:
            issues.append((path, label, "mode", reason))
        credit = "QXF-" + sha(raw)[:16]
        for item in definition.modes + definition.strips:
            signature_ = signature(item.token)
            if item.cells > 1:
                signature_ = ("pixels", item.cells, item.common, item.tail, signature_)
                if cells is None or len((item.name + " · cellule").encode()) > 192:
                    issues.append((path, item.name, "cellules", "Insertion multiple requise"))
                    continue
            name = item.name
            if signature_ in registered[key]:
                issues.append((path, name, "doublon", "Même implantation DMX"))
                continue
            if item.width in prior.get(key, set()):
                issues.append((path, name, "conflit", "Une autre implantation est livrée pour cette largeur"))
                continue
            if qxf.identity(name) in blocked[key]:
                name = name + " · QXF"
            if qxf.identity(name) in blocked[key] or len(name.encode()) > 192:
                issues.append((path, item.name, "conflit", "Intitulé ambigu ou trop long"))
                continue
            if " ".join((definition.make, definition.model)).casefold().startswith("martin mac viper profile"):
                issues.append((path, name, "conflit", "Fiche Martin livrée avec GrandFA"))
                continue
            if credit in credits and credits[credit][0] != path:
                raise ValueError("Deux sources distinctes pour une référence")
            credits[credit] = (path, definition.author, sha(raw))
            registered[key].add(signature_)
            blocked[key].add(qxf.identity(name))
            row = (make, model, name, item.token, item.detail, "QLC+", credit)
            if item.cells == 1:
                additions.append(row)
            else:
                cells.append((*row, item.cells, item.common, item.tail))
    return tuple(sorted(additions)), tuple(sorted(credits.items())), tuple(issues)


def render(modes, credits, license_text, cells=()):
    if sha(license_text.encode()) != LICENSE_SHA:
        raise ValueError("Licence QLC+ absente ou modifiée")
    lines = [
        '"""Plans de canaux adaptés de QLC+ par tools/build_fixture_qxf.py.',
        "Attributs, noms des modes et canaux auxiliaires convertis pour GrandFA.",
        'Les valeurs de repos, effets, commandes et médias QLC+ ne sont pas importés."""',
        "", "REVISION = " + repr(REVISION), "LICENSE = " + repr(license_text), "", "CREDITS = ("]
    lines.extend("    "+repr(record)+"," for record in credits)
    lines.extend([")", "", "MODES = ("])
    lines.extend("    "+repr(row)+"," for row in modes)
    lines.extend([")", "", "STRIPS = ("])
    lines.extend("    "+repr(row)+"," for row in sorted(cells))
    lines.extend([")", "", "REFERENCES = {"])
    for key, (path, _, _) in credits:
        lines.append("    "+repr(key)+": "+repr(SOURCE+quote(path))+",")
    lines.append("}")
    return ("\n".join(lines)+"\n").encode("utf-8")


def compile_catalog(directory, *, complete=True, public=False):
    cells = []
    files = public_tree(directory) if public else load(directory, complete=complete)
    additions, credits, issues = project(files, cells=cells)
    notice = "COPYING" if public else "COPYING-QLC.txt"
    license_text = (Path(directory)/notice).read_text(encoding="utf-8")
    return render(additions, credits, license_text, cells), additions, issues


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--public-tree", action="store_true", help="Racine des sources QLC+ déjà présentes")
    parser.add_argument("--output", type=Path, default=ROOT/"ui"/"fixture_qxf_data.py")
    args = parser.parse_args()
    data, entries, issues = compile_catalog(args.directory, public=args.public_tree)
    if args.check:
        if data != args.output.read_bytes():
            parser.error("Le fichier installé diffère de la collecte.")
    else:
        with args.output.open("xb") as f:
            f.write(data)
    print(len(entries), "modes simples,", len({e[:2] for e in entries}), "modèles hors cellules.")
    print(dict(Counter(e[2] for e in issues)))


if __name__ == "__main__":
    main()
