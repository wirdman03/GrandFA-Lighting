"""Identification locale de l’exemplaire en cours. Aucune lecture du spectacle."""
import json
from pathlib import Path
import re
import stat


def identity(base):
    """Le paquet prime sur le nom du dossier, conservé pour les anciens essais."""
    try:
        if base.name == "lanterne" and base.parent.name == "lib":
            metadata = base.parent.parent / "share/doc/lanterne/build.json"
        else:
            metadata = base / "version.json"
        info = metadata.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
            return ""
        data = json.loads(metadata.read_bytes())
        revision = data.get("revision") if isinstance(data, dict) else None
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{7,64}", revision):
            return ""
        short = revision[:7]
        if "trial" in data:
            number = data["trial"]
            if type(number) is not int or not 1 <= number <= 999:
                return short
            if metadata.name == "build.json":
                name = "Linux"
            else:
                name = {"macos": "Mac", "windows": "Windows"}.get(data.get("platform"))
            return f"Essai {name} {number:02d}   ·   {short}" if name else short
        if (data.get("platform") == "macos" and base.name == "Resources"
                and base.parent.name == "Contents" and base.parent.parent.suffix == ".app"):
            trial = re.fullmatch(r"(?:GrandFA|Lanterne) - (Essai Mac [0-9]{2,3})", base.parent.parent.parent.name)
            if trial:
                return trial.group(1) + "   ·   " + short
        return short
    except (OSError, TypeError, ValueError, RecursionError):
        return ""


# La lecture est faite une seule fois, sans accès disque pendant le rendu.
BUILD = identity(Path(__file__).resolve().parent.parent)
NAME = "GrandFA"
RELEASE = "0.1.0"
VERSION = NAME + " " + RELEASE + " bêta" + ("   ·   " + BUILD if BUILD else "")
PRODUCT = NAME + "   ·   " + BUILD if BUILD.startswith("Essai ") else VERSION
