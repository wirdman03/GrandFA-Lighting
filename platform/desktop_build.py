"""Fonctions de fabrication hors ligne des bureaux macOS et Windows."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import stat
import py_compile
import sys
import tempfile
import subprocess
import time
import tomllib
import zipfile

MAC_SHA = "ce89b7aaf6567e80fb08ff2e99626c5779ebf40cba81bcae477060a4b7eefbf9"
WIN_SHA = "3cc72b5a42e613a1927f9fcf8c595760164fb488ec86db37bda4d6c6f0e75d6e"
MIB = 1024 * 1024
SKIP = frozenset(("__pycache__", "test", "tests", "ensurepip", "venv", "site-packages",
                  "idlelib", "turtledemo", "pydoc_data", "tkinter.test", "config-3.14-darwin"))


def run(*args):
    return subprocess.check_output(list(map(str, args)), env={**os.environ, "COPYFILE_DISABLE": "1"})


def arguments(system):
    parser = argparse.ArgumentParser(description=f"Assembler le pupitre GrandFA · {system}")
    for name in ("source", "notices", "runtime", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--trial", type=int, help="numéro de l’essai local")
    parser.add_argument("--bytecode", action="store_true",
                        help="précompiler les modules avec CPython 3.14.11")
    parser.add_argument("--epoch", type=int, required=True)
    return parser


def regular(path, limit=16*MIB):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        raise ValueError(f"Fichier inattendu · {path.name}")
    data = path.read_bytes()
    if len(data) != info.st_size:
        raise ValueError("Taille variable")
    return data


def validate(args, expected_sha):
    if getattr(args, "bytecode", False) and (sys.implementation.name != "cpython" or
                                           sys.version_info[:3] != (3, 14, 11) or sys.flags.optimize):
        raise ValueError("La précompilation nécessite CPython 3.14.11 standard")
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError("Choisir un nouveau dossier de sortie")
    if not re.fullmatch("[0-9a-f]{40}", args.revision) or not 315532800 <= args.epoch < 4102444800:
        raise ValueError("Vérifier la révision et sa date")
    if hashlib.sha256(regular(args.runtime, 100*MIB)).hexdigest() != expected_sha:
        raise ValueError("Archive CPython différente du fichier de référence")
    if args.source.is_symlink() or not args.source.is_dir():
        raise ValueError("Copie figée requise")
    meta = tomllib.loads(regular(args.source/"Cargo.toml").decode("utf-8"))["package"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", meta["version"]) or meta["name"] != "lanterne":
        raise ValueError("Version de Lanterne absente")
    return meta["version"]


def write(path, data, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(data)
    path.chmod(0o755 if executable else 0o644)


def audited(data):
    if re.search(rb"/(Users|Volumes|home)/|[A-Za-z]:\\Users\\|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----",
                 data):
        raise ValueError("Chemin de poste ou secret dans le lot")
    return data


def desktop(args, target, version, system):
    source = args.source
    explicit = ("README.md", "LICENSE", "tools/desktop_launcher.py", "tools/check_desktop.py",
                "tools/check_rehearsal.py",
                "tools/nodes.py", "tools/node_transport.py", "tools/team_certificates.py", "examples/aurore.txt", "examples/horizon.txt",
                "examples/prisme.txt", "examples/v1.journal")
    # The packaging tool owns the list. Never import from an untrusted export
    # or sweep up untracked local modules, settings, shows or credentials.
    shared = runpy.run_path(str(Path(__file__).resolve().parent/"linux/package.py"))
    trial = shared["trial_metadata"](getattr(args, "trial", None))
    names = set(explicit) | shared["ARTWORK"].keys()
    names.update("examples/"+key for key in shared["GDTF_EXAMPLES"])
    modules = set(shared["UI"]) | {"startup", "supervisor_windows"}
    guides = set(shared["GUIDES"]) | {
        "accueil", "couverture", "endurance", "latence", "reprise", "suivi", "usb-windows", "validation", "paquets-bureau",
    }
    names.update("ui/"+module+".py" for module in modules)
    names.update("docs/"+guide+".md" for guide in guides)
    for name in sorted(names):
        path = source/name
        if path.parent.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
            raise ValueError("Ressource hors du dossier de fabrication")
        if name in shared["ARTWORK"]:
            write(target/name, shared["source_file"](source, name))
            continue
        data = audited(regular(path))
        if name.endswith(".gdtf"):
            if hashlib.sha256(data).hexdigest() != shared["GDTF_EXAMPLES"].get(path.name):
                raise ValueError("Exemple GDTF modifié")
        else:
            data.decode("utf-8")
        if name.endswith(".py"):
            shared["check_module"](name, data)
        write(target/name, data)
        if getattr(args, "bytecode", False) and name.endswith(".py"):
            py_compile.compile(str(target/name), dfile=name, doraise=True,
                               invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    notices = audited(regular(args.notices))
    if not notices.startswith(("Lanterne · "+system+"\n").encode()) or len(notices) < 100_000:
        raise ValueError("Notices absentes ou incompatibles")
    write(target/"NOTICES.txt", notices)
    meta = {"version": version, "revision": args.revision, "platform": system,
            "python": "3.14.11", "precompiled": getattr(args, "bytecode", False), "epoch": args.epoch, "qualification": "interne", **trial}
    write(target/"version.json", (json.dumps(meta, sort_keys=True)+"\n").encode())


def safe_name(name):
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or path.as_posix() != name or
            any(part in ("", ".", "..") or part.startswith("._") for part in path.parts)
            or re.search(r"[\\:\x00-\x1f]", name)):
        raise ValueError("Nom interdit dans l’archive")
    return path.parts


def is_library(name):
    return name.endswith(".py") and not SKIP.intersection(safe_name(name))


def store_zip(path, entries, epoch, *, compress=False, executables=()):
    method = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    with zipfile.ZipFile(path, "x") as archive:
        for name in sorted(entries):
            safe_name(name)
            info = zipfile.ZipInfo(name, time.gmtime(epoch)[:6])
            info.create_system = 3
            info.external_attr = (0o100755 if name in executables else 0o100644) << 16
            archive.writestr(info, entries[name], compress_type=method)
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != set(entries):
            raise ValueError("Échec de relecture ZIP")


def inventory(root):
    paths = {}
    for path in sorted(root.rglob("*")):
        if path.name.startswith("._") or path.name == ".DS_Store":
            continue
        if path.is_symlink():
            raise ValueError("Lien non autorisé dans le lot")
        if path.is_file():
            name = path.relative_to(root).as_posix()
            safe_name(name)
            paths[name] = path.read_bytes()
    return paths


def manifest(files):
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                   for name, data in sorted(files.items())).encode("utf-8")


def standard_library(path, entries, epoch, bytecode=False):
    if not {"encodings/__init__.py", "tkinter/__init__.py", "os.py", "ssl.py",
            "ctypes/__init__.py", "zipfile/__init__.py"}.issubset(entries):
        raise ValueError("Bibliothèque Python incomplète")
    path.parent.mkdir(parents=True, exist_ok=True)
    if bytecode:
        # zipimport looks for a sibling .pyc within the archive. Retain the
        # exact sources, and use checked hashes so timestamps do not matter.
        entries = dict(entries)
        with tempfile.TemporaryDirectory() as area:
            source, output = Path(area)/"module.py", Path(area)/"module.pyc"
            for name in sorted(entries):
                source.write_bytes(entries[name])
                py_compile.compile(str(source), cfile=str(output), dfile="python314.zip/"+name,
                                   doraise=True, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
                entries[name+"c"] = output.read_bytes()
    store_zip(path, entries, epoch)
