"""Répliques passives de répétition. Aucun déploiement ni envoi implicite."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import os
from pathlib import Path
import subprocess
import sys
from typing import NamedTuple


HOME = Path(__file__).resolve().parents[1]
if __package__:
    from . import node_transport as transport
else:
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Utiliser python3 -I -B -S tools/nodes.py")
    sys.path.insert(0, str(HOME / "tools"))
    import node_transport as transport


def _pin(association):
    # Public fields only. No key material, file contents or filenames are
    # passed to the show. Re-check every credential on a fresh connection.
    config = association
    data = ("lanterne-journal/1", str(config.slot), config.host, str(config.port),
            config.role, config.identity, config.authority, config.fingerprint)
    return hashlib.sha256("\0".join(data).encode("ascii")).hexdigest().upper()


class Gateway(NamedTuple):
    group: str
    destinations: tuple[str, ...]
    options: tuple[str, ...]


def gateway(paths):
    configs = transport.validate_set(paths)
    pins = [_pin(config) for config in configs]
    group = hashlib.sha256("".join(pins).encode("ascii")).hexdigest().upper()
    destinations = tuple(f"{c.slot} · {c.host}:{c.port}" for c in configs)
    # On Windows launch the interpreter itself. Terminating an intermediate
    # launcher alone could leave a process holding an authenticated socket.
    bundled = sys.platform == "darwin" and getattr(sys, "_lanterne_bundle", False)
    module = "BUNDLE" if bundled else str(Path(__file__).resolve(strict=True))
    program = str(Path(sys.executable).absolute())
    options = ["--journal-links", program, module, group]
    for config, pin in zip(configs, pins):
        options.extend((str(config.path.absolute()), pin))
    return Gateway(group, destinations, tuple(options))


def _client(args):
    # Only our parent gateway writes the binary protocol to standard input.
    if len(args) != 3 or args[0] not in {"1", "2", "3"} or not Path(args[1]).is_absolute():
        return 2
    cfg = transport.load(Path(args[1]), "passerelle", int(args[0]))
    if not hmac.compare_digest(_pin(cfg), args[2]):
        return 2
    return transport.client(cfg)


def _server(engine, path, keep=None, peer=None):
    instance = transport.Server(engine, path, keep=keep, peer=peer)
    if instance.copy is not None:
        print(f"Conservation explicite des engagements · {instance.copy}", flush=True)
    try:
        instance.start()
        print(f"Nœud {instance.config.slot} en écoute sur "
              f"{instance.config.host}:{instance.config.port} · Ctrl+C pour arrêter", flush=True)
        instance.stopped.wait()
        return int(instance.failed.is_set())
    except KeyboardInterrupt:
        return 0
    finally:
        instance.close()


def _inspect(engine, path):
    result = subprocess.run([engine, "--journal-node", "--inspect", path],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True)
    text = result.stdout
    if not text.startswith(b"LANTERNE 1\n") or len(text) > transport.MAX_SNAPSHOT:
        raise ValueError("Réponse du moteur invalide.")
    digest = hashlib.sha256(text).hexdigest()
    print(f"{path} · {len(text)} octets · {text.count(bytes([10]))-2} ordres · SHA256 {digest}")
    return text, digest


def _main(engine, args, docs):
    parser = argparse.ArgumentParser(prog="Lanterne --nodes", description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(required=True, dest="action")
    create = commands.add_parser("creer", help="créer deux identités pour une liaison, hors ligne")
    create.add_argument("dossier", type=Path, help="nouveau dossier sur support privé")
    create.add_argument("numero", type=int, choices=range(1, 4))
    create.add_argument("ip", help="IPv4 privée fixe du nœud ou 127.0.0.1")
    create.add_argument("port", type=int)
    create.add_argument("--jours", type=int, default=7)
    listen = commands.add_parser("ecouter", help="ouvrir une seule écoute de réplique")
    listen.add_argument("liaison", type=Path, help="fichier noeud/liaison.json")
    listen.add_argument("--conserver", type=Path, help="dossier privé des engagements locaux")
    listen.add_argument("--pair", help="SHA256 de la passerelle prévue, en minuscules")
    peer = commands.add_parser("pair", help="lire hors ligne le pair prévu par le récepteur")
    peer.add_argument("liaison", type=Path)
    verify = commands.add_parser("examiner", help="valider et comparer hors ligne les copies v2")
    verify.add_argument("copies", type=Path, nargs="+")
    restore = commands.add_parser("restaurer", help="nouveau spectacle à l’arrêt depuis une copie vérifiée")
    restore.add_argument("copie", type=Path)
    restore.add_argument("sha256", help="empreinte du contenu renvoyée par examiner")
    restore.add_argument("nouveau", type=Path)
    for mode, help_text in (
            ("verifier", "vérifier les trois associations hors ligne"),
            ("terminal", "préparer le moteur dans ce terminal"),
            ("pupitre", "préparer le pupitre local")):
        p = commands.add_parser(mode, help=help_text)
        if mode != "verifier":
            p.add_argument("dossier", type=Path, help="dossier de spectacle existant")
        p.add_argument("liaisons", nargs=3, type=Path, help="trois fichiers passerelle/liaison.json")
    opts = parser.parse_args(args)
    if opts.action == "creer":
        transport.create(opts.dossier, opts.ip, opts.port, opts.numero, days=opts.jours)
        print(f"Liaison {opts.numero} créée. Garder les dossiers noeud et passerelle séparés.")
        return 0
    if opts.action == "ecouter":
        return _server(engine, opts.liaison, opts.conserver, opts.pair)
    if opts.action == "pair":
        print(transport.load(opts.liaison, "noeud").fingerprint)
        return 0
    if opts.action == "examiner":
        reference, _ = _inspect(engine, opts.copies[0])
        equal = True
        for path in opts.copies[1:]:
            payload, _ = _inspect(engine, path)
            same = reference == payload
            print("Identique au premier." if same else "Différent du premier.")
            equal &= same
        return 0 if equal else 3
    if opts.action == "restaurer":
        payload, digest = _inspect(engine, opts.copie)
        if digest != opts.sha256:
            raise ValueError("Empreinte de contenu différente de la sélection.")
        subprocess.run([engine, "--journal-node", "--restore-copy", opts.copie, opts.nouveau],
                       input=payload, check=True)
        print("Spectacle vérifié à l’arrêt.", opts.nouveau)
        return 0
    group = gateway(opts.liaisons)
    if opts.action == "verifier":
        print(*group.destinations, "Groupe " + group.group, sep="\n", flush=True)
        return 0
    directory = opts.dossier.resolve(strict=True)
    if not directory.is_dir() or not engine.is_file():
        raise ValueError("Vérifier le dossier et le moteur locaux.")
    if opts.action == "terminal":
        print(*group.destinations, f"CLUSTER START TLS {group.group}", sep="\n", file=sys.stderr, flush=True)
        return subprocess.run([engine, "--exit-on-eof", *group.options], cwd=directory).returncode
    sys.path.insert(0, str(HOME / "ui"))
    import console
    sys.argv = ["Lanterne", "--engine", str(engine), "--docs", str(docs), "--", str(directory)]
    console.main(nodes=group)
    return 0


def main(engine=None, args=None, docs=None):
    args = list(sys.argv[1:] if args is None else args)
    if engine is None:
        engine = HOME / "target" / "release" / ("lanterne.exe" if os.name == "nt" else "lanterne")
    private = args[:1] == ["private-client"]
    try:
        if private:
            return _client(args[1:])
        return _main(Path(engine).absolute(), args, docs or HOME / "docs")
    except (ValueError, OSError, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        if not private:
            print("Liaisons indisponibles.", str(exc) if isinstance(exc, (ValueError, RuntimeError))
                  else type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
