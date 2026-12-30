"""Construit le plateau de répétition dans un dossier neuf, sorties fermées."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from ui.plateau_example import FOLDER, JOURNAL, build, lib, par_example
finally:
    del sys.path[0]

ENGINE = ROOT / "target" / "release" / ("lanterne.exe" if os.name == "nt" else "lanterne")


def generate(destination, engine=None, *, effects=False):
    engine = Path(ENGINE if engine is None else engine).resolve(strict=True)
    root = Path(destination)
    if root.is_symlink() or any(os.path.lexists(root / name)
                                for name in (JOURNAL, "show.journal.bak", "autosave.journal")):
        raise ValueError("Choisis un dossier parent distinct d’un spectacle ou d’un lien.")
    root.mkdir(parents=True, exist_ok=True)
    target = root / FOLDER
    if os.path.lexists(target):
        raise FileExistsError(f"Dossier déjà présent, aucun écrasement · {target}")
    with tempfile.TemporaryDirectory(dir=root, prefix=".plateau-") as tmp:
        data = build(engine, Path(tmp), effects=effects)
    target.mkdir(mode=0o700)
    path = target / JOURNAL
    with path.open("xb") as stream:
        stream.write(data)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="dossier parent du spectacle")
    parser.add_argument("--engine", type=Path, default=ENGINE, help="moteur local de Lanterne")
    parser.add_argument("--effects", action="store_true", help="ajouter les cinq cases de la banque Effets")
    args = parser.parse_args()
    try:
        path = generate(args.destination, args.engine, effects=args.effects)
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Création du plateau interrompue · {exc}\n")


if __name__ == "__main__":
    main()
