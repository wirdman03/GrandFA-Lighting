"""Conversion hors ligne d'un instantané OFL en empreintes DMX de Lanterne."""

import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from ui.fixture_ofl_import import MAX_ARCHIVE, read_snapshot
# The verification tools also use the individual projection functions.
from ui.fixture_ofl_projection import (ATTRS, AT_ZERO, COLORS, EXCLUDED, EXTRA_LIGHTS, HAZARD,
                                       LIGHTS, PROGRAM, ROTATIONS, Unsupported, attribute,
                                       capabilities, channels, convert, light, profile, profiles,
                                       slots, wheel, width)


REVISION = "f121988824781e02558f40157708415aef7c4cce"
DIGEST = "e07b37be6753d89efcc8f0bae6bd8a09c5c961baeca7a17aed9b282309b0eb4d"
PREFIX = f"open-fixture-library-{REVISION}/"
OUTPUT = ROOT / "ui" / "fixture_ofl.py"
SOURCE = "https://github.com/OpenLightingProject/open-fixture-library/tree/" + REVISION

def load(archive):
    """Keep the pinned generator independent of any downloaded library update."""
    with Path(archive).open("rb") as source:
        blob = source.read(MAX_ARCHIVE + 1)
    if hashlib.sha256(blob).hexdigest() != DIGEST:
        raise ValueError("Archive OFL inattendue, vérifier le SHA-256")
    license_text, brands, rows = read_snapshot(blob, REVISION)
    return license_text, brands, dict(rows)


def render(license_text, modes, skipped, credits):
    output = [
        '"""Open Fixture Library · profils DMX générés par tools/build_fixture_ofl.py."""',
        "", f"SOURCE = {SOURCE!r}", f"SHA256 = {DIGEST!r}", "LICENSE = (",
        *(f"    {line!r}" for line in license_text.splitlines(keepends=True)), ")",
    ]
    for name, entries in (("CREDITS", credits), ("MODES", modes), ("UNSUPPORTED", skipped)):
        output.extend(["", f"{name} = (", *(f"    {entry!r}," for entry in entries), ")"])
    return ("\n".join(output) + "\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--check", action="store_true", help="vérifier sans écrire")
    args = parser.parse_args()
    license_text, brands, fixtures = load(args.archive)
    modes, skipped, credits = convert(brands, fixtures)
    output = render(license_text, modes, skipped, credits)
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_bytes() != output:
            parser.error("La bibliothèque intégrée diffère de l’archive")
    else:
        OUTPUT.write_bytes(output)
    print(f"{len(modes)} modes de {len({m[:2] for m in modes})} modèles, "
          f"{len(skipped)} indisponibles, {len(output)} octets")
    for name in sorted({m[0] for m in modes + skipped}):
        if name.lower().startswith(("arri", "martin", "chauvet", "cameo", "stairville", "shehds")):
            rows = [m for m in modes if m[0] == name]
            print(name, len({m[1] for m in rows}), len(rows), sum(m[0] == name for m in skipped))


if __name__ == "__main__":
    main()
