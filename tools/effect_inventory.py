"""Compare catalog metadata without running either desk or importing any show.

Only top-level names, node types and presence of a direct recipe/preset child
are read. Names are not an oracle for trajectory, phase, speed or output.
"""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
import re
import sys
from xml.parsers import expat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ui import effect_catalog as fx  # noqa: E402


GROUPS = (0, 1, 2, 3, 4, 6, 8, 10, 12, 16)
BANKS = (
    ("shape", "lib_shapes/default_shapes.xml", fx.SHAPES, 22),
    ("preset", "lib_presets/predefined_phaser.xml", fx.PRESETS, 107),
    ("recipe", "lib_presets/predefined_phaser_recipes.xml", fx.RECIPES, 42),
    ("xgroup", "lib_presets/predefined_phaser_recipes_XGroup.xml", fx.XGROUPS, 280),
)
# General motion terms, not vendor steps or presets. Each stem must resolve
# to one and only one item of the expected dimensionality.
STEMS = {
    "Circle": "orbit", "Circle Inverted": "orbit_back", "Circle Symmetric": "orbit_mirror",
    "Eight": "eight", "Eight Inverted": "eight_back", "Eight Symmetric": "eight_mirror",
    "Pan Sin": "pan", "Tilt Sin": "tilt", "Pan Sine": "pan", "Tilt Sine": "tilt",
    "Flyout": "east", "Flyout Inverted": "west",
    "Flyout Symmetric": "east_mirror", "Flyout Inverted Symmetric": "west_mirror",
}
MOTION_COUNTS = {"shape": (4, 2), "preset": (6, 2), "recipe": (8, 4), "xgroup": (80, 20)}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def labels(path, bank):
    """SAX filtering also excludes nested reference objects and table headers."""
    entry = ("GMA3", "Shapes", "Shape") if bank == "shape" else ("GMA3", "Preset")
    child = "PresetData" if bank == "preset" else "PhaserRecipe"
    found, stack = [], []
    current = None
    keep = False

    def start(tag, attrs):
        nonlocal current, keep
        stack.append(tag)
        if tuple(stack) == entry:
            current, keep = " ".join(attrs.get("Name", "").split()), bank == "shape"
        elif tuple(stack) == entry+(child,):
            keep = True

    def end(tag):
        if tuple(stack) == entry and keep:
            check(bool(current), f"{bank} · nom manquant")
            found.append(current)
        stack.pop()

    def reject(*args):
        raise ValueError("Déclaration DTD non admise dans cet inventaire.")

    parser = expat.ParserCreate()
    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.StartDoctypeDeclHandler = reject
    with path.open("rb") as xml:
        parser.ParseFile(xml)
    return found


def group_name(title):
    stem, suffix, n = title.rpartition(" XGroup ")
    if not suffix:
        return title, 0
    check(re.fullmatch("[1-9][0-9]?", n) and int(n) in GROUPS, f"Répartition inconnue · {title}")
    return stem, int(n)


def motion_keys(bank, names):
    wanted = {}
    for name in names:
        stem, group = group_name(name) if bank == "xgroup" else (name, 0)
        if stem not in STEMS:
            continue
        slug = STEMS[stem]
        key = f"{bank}.{slug}" + (f".{group}" if bank == "xgroup" else "")
        check(key not in wanted, f"{key} · doublon dans la référence")
        attrs = {"pan": ("PAN",), "tilt": ("TILT",)}.get(slug, ("PAN", "TILT"))
        if stem.startswith("Flyout"):
            attrs += ("DIM",)
        wanted[key] = attrs
    return wanted


def compare_motions(bank, names, items):
    wanted = motion_keys(bank, names)
    actual = {m.key: m.attrs for m in items if "PAN" in m.attrs or "TILT" in m.attrs}
    check(actual == wanted, f"{bank} · différence de mouvement ou d’axe "
          + str(sorted(actual.items() ^ wanted.items())[:5]))
    check(all((m.family == "position") == ("DIM" not in m.attrs)
              for m in items if m.key in actual), f"{bank} · rubrique de mouvement incorrecte")
    lifts = sum("DIM" in axes for axes in actual.values())
    counts = len(actual)-lifts, lifts
    check(counts == MOTION_COUNTS[bank], f"{bank} · décompte Position ou Multi inattendu")
    return counts


def check_pairs(names):
    # Two observed misspellings are treated as aliases for counting only.
    tones = [s[8:] for s in names if s.startswith("Release ")]
    check(len(set(tones)) == len(tones) == 13, "Teintes de relâchement différentes")
    spell = {"FrenGreen": "FernGreen", "Mageneta": "Magenta"}
    pairs = Counter()
    for title in names:
        words = [spell.get(s, s) for s in title.split()]
        if len(words) == 2 and all(s in tones for s in words):
            pairs[frozenset(words)] += 1
    check(pairs == Counter(map(frozenset, combinations(tones, 2))), "Paires de teintes différentes")
    check(names.count("Rainbow") == 1, "Arc-en-ciel manquant ou répété")


def compare(root):
    rows = []
    seen = {}
    for bank, file, items, count in BANKS:
        names = labels(root / file, bank)
        check(len(names) == len(set(names)) == len(items) == len({m.key for m in items}) == count,
              f"{bank} · effectif ou unicité à revoir")
        seen[bank] = set(names)
        if bank == "preset":
            check_pairs(names)
        if bank == "xgroup":
            grouped = Counter(group_name(name) for name in names)
            bases = {stem for stem, _ in grouped}
            check(len(bases) == 28 and bases <= seen["recipe"], "Bases XGroup différentes")
            check(grouped == Counter((stem, g) for stem in bases for g in GROUPS),
                  "Répartitions manquantes ou dupliquées")
            local_bases = {m.base for m in items}
            check(len(local_bases) == 28 and local_bases <= {m.key for m in fx.RECIPES}
                  and Counter((m.base, m.groups) for m in items) ==
                  Counter((k, g) for k in local_bases for g in GROUPS),
                  "Répartitions Lanterne différentes")
        position, lifts = compare_motions(bank, names, items)
        rows.append((bank, count, position, lifts))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resource", type=Path, help="Répertoire shared/resource déjà installé.")
    args = parser.parse_args()
    try:
        rows = compare(args.resource)
    except (OSError, expat.ExpatError, ValueError) as exc:
        parser.error(str(exc))
    for bank, total, pos, lifts in rows:
        print(f"{bank:8} {total:3} entrées · {pos:2} Position · {lifts:2} mouvement + dimmer")
    print("Intitulés de mouvement et catégories uniquement. Rendu des deux consoles non comparé.")


if __name__ == "__main__":
    main()
