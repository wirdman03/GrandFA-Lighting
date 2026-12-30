"""Rassembler hors ligne les notices des exécutables. Aucun téléchargement."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tarfile
import zipfile

PYTHON = "3.14.11"
SOURCES = {
    "Python-3.14.11.tar.xz": "700b6544c39dab58dcde2d9358e77a3408995aa1bf9fa6eb51105432fe4e6335",
    "python-3.14.11-amd64.zip": "3cc72b5a42e613a1927f9fcf8c595760164fb488ec86db37bda4d6c6f0e75d6e",
    "COPYING.RUNTIME": "9d6b43ce4d8de0c878bf16b54d8e7a10d9bd42b75178153e3af6a815bdc90f74",
    "COPYING3": "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
}


def verified(path, digest):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Source de notice absente ou indirecte · {path.name}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Notice ou archive incorrecte · {path.name}")
    return path


def collect(platform, sources, mingw, rust_docs):
    rust = subprocess.check_output(["rustc", "--version"], text=True).strip()
    if not rust.startswith("rustc 1.85.0 "):
        raise ValueError("Vérifier les notices pour cette nouvelle version de Rust")
    yield "Lanterne · " + platform, (
        "La licence MIT de Lanterne figure dans LICENSE. Les textes suivants concernent les "
        "composants tiers, qui conservent leurs propres conditions.\n"
        f"Bibliothèque standard Rust · {rust} · https://www.rust-lang.org/policies/licenses/\n"
        "Les listes amont peuvent mentionner des composants absents de cet ensemble. "
        "Les bibliothèques et pilotes du système restent sous la responsabilité de leurs fournisseurs.")
    for name in ("COPYRIGHT", "LICENSE-MIT", "LICENSE-APACHE"):
        yield "Rust · " + name, (rust_docs / name).read_text(encoding="utf-8")
    if platform == "linux":
        yield "Pupitre Linux", "Utilise le Python et le Tk du système. Aucun interpréteur inclus."
        return

    def path(name):
        return verified(sources / name, SOURCES[name])

    yield "Interpréteur et extensions", (
        f"CPython {PYTHON} · https://www.python.org/downloads/release/python-31411/\n"
        "Distribution partielle de la bibliothèque standard, modules Python regroupés sans "
        "réécriture dans python314.zip. Emplacement des bibliothèques adapté à Lanterne. "
        "Tcl/Tk 9.0.5 et OpenSSL proviennent de la distribution Python. Le lanceur isolé "
        "et le code du pupitre sont propres à Lanterne. Les mentions de composants propres à "
        "Windows s’appliquent seulement à ceux qui sont inclus. Aucun redistribuable Visual C++ fourni.")
    with tarfile.open(path(f"Python-{PYTHON}.tar.xz"), "r:xz") as archive:
        for name in ("LICENSE", "Doc/license.rst"):
            yield "CPython · " + name, archive.extractfile(
                f"Python-{PYTHON}/" + name).read().decode("utf-8")
    with zipfile.ZipFile(path(f"python-{PYTHON}-amd64.zip")) as archive:
        yield "CPython · annexes de la distribution PSF", archive.read("LICENSE.txt").decode("utf-8")
    if platform == "windows":
        if not mingw:
            raise ValueError("Notices MinGW-w64 requises")
        yield "MinGW-w64", verified(
            mingw, "50e5bb66d222c7d4692c2d13670ddcd3664779358e389a026b69a0e0e18e7be5"
        ).read_text(encoding="utf-8")
        for name in ("COPYING.RUNTIME", "COPYING3"):
            yield "GCC 14 · " + name, path(name).read_text(encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=("macos", "linux", "windows"), required=True)
    parser.add_argument("--sources", type=Path, default=Path("."))
    parser.add_argument("--mingw", type=Path)
    parser.add_argument("--rust-docs", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.rust_docs or (Path(subprocess.check_output(
        ["rustc", "--print", "sysroot"], text=True).strip()) / "share/doc/rust")
    sections = list(collect(args.platform, args.sources, args.mingw, root))
    text = "\n\n".join(title + "\n" + "="*len(title) + "\n\n" + body
                       for title, body in sections)
    with args.output.open("x", encoding="utf-8", newline="\n") as dest:
        dest.write(text.replace("\r\n", "\n") + "\n")


if __name__ == "__main__":
    main()
