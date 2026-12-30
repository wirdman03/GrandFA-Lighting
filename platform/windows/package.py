"""Préparer le dossier portable x64 à partir de CPython et de trois exécutables."""
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop_build as build


ROOT = {"python.exe", "python314.dll", "python3.dll", "LICENSE.txt"}
DLL = {"tcl90", "tcl9tk90", "libtommath", "zlib1", "libffi-8", "libssl-3", "libcrypto-3"}
PYD = {
    "pyexpat", "select", "unicodedata", "_asyncio", "_bz2", "_ctypes", "_decimal",
    "_elementtree", "_hashlib", "_lzma", "_multiprocessing", "_overlapped", "_queue",
    "_socket", "_ssl", "_tkinter", "_uuid", "_wmi", "_zoneinfo", "_zstd"
}


def pe(data, kind=None):
    offset = int.from_bytes(data[60:64], "little")
    if (len(data) < 512 or data[:2] != b"MZ" or not 64 <= offset <= len(data)-264 or
            data[offset:offset+6] != b"PE\0\0d\x86" or data[offset+24:offset+26] != b"\x0b\x02"):
        raise ValueError("Image PE32+ x64 attendue")
    if kind is not None and int.from_bytes(data[offset+92:offset+94], "little") != kind:
        raise ValueError("Sous-système Windows inattendu")
    return data


def runtime(args, root):
    files = ROOT | {f"DLLs/{name}.dll" for name in DLL} | {f"DLLs/{name}.pyd" for name in PYD}
    library = {}
    with zipfile.ZipFile(args.runtime) as archive:
        for name in sorted(files):
            data = archive.read(name)
            if name != "LICENSE.txt":
                pe(data)
            build.write(root/name, data, name.endswith(".exe"))
        for name in archive.namelist():
            if name.startswith("Lib/") and build.is_library(name[4:]):
                library[name[4:]] = archive.read(name)
    build.standard_library(root/"python314.zip", library, args.epoch, args.bytecode)
    build.write(root/"python314._pth", b"python314.zip\r\n.\r\nDLLs\r\n")


def finish(args, target, version):
    build.write(target/"LIRE-MOI.txt", (
        f"GrandFA {version} · préversion Windows x64\r\n\r\n"
        "Décompresser le dossier complet sur un disque local. Conserver le dossier runtime "
        "à côté de GrandFA.exe. Prévoir le redistribuable Microsoft Visual C++ x64 récent.\r\n"
        "Démarrage graphique · GrandFA.exe\r\n"
        "Contrôle du poste · GrandFA-CLI.exe --diagnostic --json\r\n"
        "Répétition locale · GrandFA-CLI.exe --repetition --json\r\n"
        "Aucun périphérique externe n’est requis pour le contrôle.\r\n"
        "Licence · LICENSE et NOTICES.txt. Guide local · docs/accueil.md.\r\n").encode("utf-8-sig"))
    entries = build.inventory(target)
    build.write(target/"SHA256SUMS", build.manifest(entries))
    entries["SHA256SUMS"] = (target/"SHA256SUMS").read_bytes()
    archive = args.output/f"lanterne-{version}-{args.revision[:10]}-windows-x64.zip"
    build.store_zip(archive, {"GrandFA/"+name: value for name, value in entries.items()},
                    args.epoch, compress=True)
    build.write(args.output/"SHA256SUMS", build.manifest({archive.name: archive.read_bytes()}))
    return archive


def assemble(args):
    version = build.validate(args, build.WIN_SHA)
    args.output.mkdir(parents=True)
    target = args.output/"GrandFA"
    build.desktop(args, target, version, "windows")
    runtime(args, target/"runtime")
    for path, name, kind in ((args.launcher, "GrandFA.exe", 2), (args.cli, "GrandFA-CLI.exe", 3),
                             # Diagnostic imprimé par le lanceur historique de la 11.
                             (args.cli, "Lanterne-CLI.exe", 3),
                             (args.engine, "bin/lanterne.exe", 3)):
        build.write(target/name, pe(build.audited(build.regular(path)), kind), True)
    return finish(args, target, version)


if __name__ == "__main__":
    parser = build.arguments("windows")
    for key in ("launcher", "cli", "engine"):
        parser.add_argument("--" + key, type=Path, required=True)
    print(assemble(parser.parse_args()))
