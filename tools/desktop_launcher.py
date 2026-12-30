"""Private entry point of the self-contained macOS and Windows desktops."""
import argparse
from pathlib import Path
import sys


def main():
    if not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode:
        raise SystemExit("L’environnement isolé de GrandFA est requis.")
    root = Path(__file__).resolve().parents[1]
    system = sys.platform
    if system == "darwin":
        sys._lanterne_bundle = True
        engine = root.parent/"MacOS"/"lanterne-engine"
    elif system == "win32":
        engine = root/"bin"/"lanterne.exe"
    else:
        raise SystemExit("Utiliser le lanceur de la plateforme.")
    # Only the packaged code, the protected Python library and the selected
    # native modules take part in imports. Never prepend a show or the CWD.
    sys.path[:0] = [str(root/"tools"), str(root/"ui")]
    if sys.argv[1:] == ["--mcp"]:
        import mcp_server
        return mcp_server.main()
    if sys.argv[1:2] == ["--nodes"]:
        import nodes
        return nodes.main(engine, sys.argv[2:])
    if sys.argv[1:2] == ["--certificats"]:
        import team_certificates
        sys.argv = ["GrandFA --certificats", *sys.argv[2:]]
        return team_certificates.main()
    parser = argparse.ArgumentParser(prog="GrandFA", description="GrandFA · console lumière",
                                     epilog="Accès d’équipe et répliques avec --certificats --help et --nodes --help.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--diagnostic", action="store_true")
    group.add_argument("--repetition", action="store_true", help="vérifier la conduite sur un spectacle temporaire")
    group.add_argument("--diagnostic-child", action="store_true", help=argparse.SUPPRESS)
    group.add_argument("--guest", action="store_true")
    group.add_argument("--version", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("directory", nargs="?")
    args = parser.parse_args()
    if args.directory is not None and (args.diagnostic or args.repetition or args.guest or args.version or args.diagnostic_child):
        parser.error("Le dossier s’utilise uniquement à l’ouverture du pupitre.")
    if args.json and not (args.diagnostic or args.repetition):
        parser.error("Option --json réservée au diagnostic ou à la répétition.")
    if args.repetition:
        import check_rehearsal
        return check_rehearsal.main(engine, ["--json" if args.json else "--window"])
    if args.diagnostic_child:
        import check_desktop
        check_desktop.tk_child()
        return 0
    if args.version:
        print((root/"version.json").read_text(encoding="utf-8").strip())
        return 0
    if args.diagnostic:
        import check_desktop
        return check_desktop.packaged_main(engine, ["--json" if args.json else "--window"])
    if args.guest:
        import invite
        invite.main()
        return 0
    import console
    sys.argv = ["GrandFA", "--engine", str(engine)]
    if args.directory:
        sys.argv.extend(("--", str(Path(args.directory).absolute())))
    console.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
