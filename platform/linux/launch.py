"""Entrées Linux communes au paquet et au dossier déplaçable."""
import argparse
import os
from pathlib import Path
import sys


def main():
    if sys.version_info < (3, 11):
        raise SystemExit("GrandFA demande Python 3.11 ou plus récent.")
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise SystemExit("Utiliser les lanceurs du dossier bin de GrandFA.")
    home = Path(__file__).resolve().parent
    engine = home.parents[1] / "bin" / "lanterne"
    mode, *args = sys.argv[1:]
    sys.argv = ["lanterne-" + mode, *args]
    # Restrict search to our own modules and the isolated standard library.
    # An absolute path to the active show is independent of Python imports.
    if mode == "pupitre" and args == ["--mcp"]:
        sys.path.insert(0, str(home / "ui"))
        import mcp_server
        return mcp_server.main()
    if mode == "diagnostic":
        sys.path.insert(0, str(home / "tools"))
        if args[:1] == ["--repetition"]:
            import check_rehearsal
            return check_rehearsal.main(engine, args[1:])
        from check_desktop import packaged_main
        return packaged_main(engine, args)
    if mode == "noeuds":
        sys.path.insert(0, str(home / "tools"))
        import nodes
        return nodes.main(engine, args, home.parents[1] / "share" / "doc" / "lanterne" / "docs")
    if mode == "certificats":
        sys.path.insert(0, str(home / "tools"))
        from team_certificates import main as provision
        return provision()
    if mode not in ("pupitre", "invite"):
        raise SystemExit("Lanceur GrandFA inconnu.")
    parser = argparse.ArgumentParser(
        description="Pupitre lumière GrandFA" if mode == "pupitre" else "Poste invité GrandFA")
    if mode == "pupitre":
        parser.add_argument("dossier", nargs="?", help="dossier de spectacle existant")
    parsed = parser.parse_args(args)
    sys.path.insert(0, str(home / "ui"))
    try:
        import tkinter as tk
    except (ImportError, OSError):
        raise SystemExit("Installer Python avec Tk, paquet Debian python3-tk.") from None
    try:
        if mode == "invite":
            from invite import main as guest
            return guest()
        if not engine.is_file() or not os.access(engine, os.X_OK):
            raise SystemExit("Moteur GrandFA absent ou non exécutable.")
        from console import main as console
        sys.argv = [sys.argv[0], "--engine", str(engine)]
        if (home / "ui" / "startup.py").is_file():
            docs = home.parents[1] / "share" / "doc" / "lanterne" / "docs"
            sys.argv.extend(("--docs", str(docs)))
        if parsed.dossier is not None:
            sys.argv.extend(("--", parsed.dossier))
        return console()
    except tk.TclError:
        raise SystemExit("Interface Tk indisponible. Vérifier la session graphique et lancer lanterne-diagnostic.") from None


if __name__ == "__main__":
    raise SystemExit(main())
