"""Assemble un .app universel sur Mac sans installer le paquet CPython."""
import gzip
import os
from pathlib import Path
import plistlib
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop_build as build

run, write = build.run, build.write
SKIP = ("_test", "_ctypes_test", "_xxtest", "xx", "readline.", "_curses", "_sqlite3.",
        "_remote_debugging", "_dbm.", "_scproxy.")
LIBS = {"Python": "libpython3.14.dylib", "lib/libcrypto.3.dylib": "libcrypto.3.dylib",
        "lib/libssl.3.dylib": "libssl.3.dylib", "lib/libzstd.1.6.0.dylib": "libzstd.1.dylib"}


def payload(archive, work):
    pkg = "Python_Framework.pkg/Payload"
    run("xar", "-xf", archive.resolve(), "-C", work, pkg)
    # PSF 3.14.11 uses old ASCII cpio without inter-record alignment.
    # Only selected regular files are written to a fresh staging area.
    with gzip.open(work/pkg) as stream:
        while True:
            h = stream.read(76)
            if h[:6] != b"070707" or len(h) != 76:
                raise ValueError("Format de paquet Python inconnu")
            size = int(h[65:76], 8)
            name = stream.read(int(h[59:65], 8)).removesuffix(b"\0").decode("utf-8")
            if name == "TRAILER!!!":
                return
            if size > 100*build.MIB:
                raise ValueError("Entrée cpio trop longue")
            data = stream.read(size)
            if len(data) != size:
                raise ValueError("Archive tronquée")
            if stat.S_ISREG(int(h[18:24], 8)) and name.startswith("./Versions/3.14/"):
                name = name.removeprefix("./Versions/3.14/")
                if Path(name).name.startswith("._"):
                    continue
                build.safe_name(name)
                yield name, data


def dependencies(file, arch):
    listing = run("otool", "-arch", arch, "-L", file).decode("utf-8")
    return {line.strip().split(" (compatibility version")[0] for line in listing.splitlines()[1:]}


def sign(file):
    run("codesign", "--force", "--sign", "-", "--timestamp=none", file)


def rebase(file, libraries):
    run("lipo", file, "-verify_arch", "arm64", "x86_64")
    deps = set().union(*(dependencies(file, arch) for arch in ("arm64", "x86_64")))
    args = []
    for dep in sorted(deps):
        if dep.startswith(("/usr/lib/", "/System/Library/")):
            continue
        name = Path(dep).name
        name = {"Python": "libpython3.14.dylib", "libzstd.1.6.0.dylib": "libzstd.1.dylib"}.get(name, name)
        if name not in libraries:
            raise ValueError(f"Bibliothèque requise · {dep}")
        if name == file.name:
            args.extend(("-id", "@rpath/" + name))
        else:
            args.extend(("-change", dep, "@loader_path/" + name))
    if args:
        run("install_name_tool", *args, file)
    sign(file)


def extract(args, work, resources, libs):
    python = {}
    includes = work/"headers"
    runtime = resources/"runtime"
    for item, data in payload(args.runtime, work):
        if item in LIBS:
            write(libs/LIBS[item], data, True)
        elif item.startswith("include/python3.14/") and item.endswith(".h"):
            write(includes/item.removeprefix("include/python3.14/"), data)
        elif item.startswith("lib/python3.14/"):
            name = item.removeprefix("lib/python3.14/")
            if name.startswith("lib-dynload/") and name.endswith(".so"):
                filename = Path(name).name
                if not filename.startswith(SKIP):
                    write(libs/filename, data, True)
            elif build.is_library(name):
                python[name] = data
            elif name == "LICENSE.txt":
                write(resources/"Python-LICENSE.txt", data)
        elif item.startswith("Frameworks/"):
            for lib in ("Tcl", "Tk"):
                prefix = f"Frameworks/{lib}.framework/Versions/9.0/"
                if item == prefix + lib:
                    write(libs/lib, data, True)
                elif item == prefix + "Resources/license.terms":
                    write(resources/(lib + "-license.terms"), data)
                elif item.startswith(prefix + "Resources/Scripts/"):
                    rel = item.removeprefix(prefix + "Resources/Scripts/")
                    if not rel.startswith(("demos/", "cookiejar", "http")) and not rel.endswith((".c", ".d")):
                        write(runtime/lib.lower()/rel, data)
    build.standard_library(runtime/"python314.zip", python, args.epoch, args.bytecode)
    for item in (runtime/"tcl/init.tcl", runtime/"tk/tk.tcl", includes/"Python.h", libs/"Tcl",
                 libs/"Tk", libs/"libpython3.14.dylib", libs/"_tkinter.cpython-314-darwin.so"):
        if not item.is_file():
            raise ValueError(f"Élément du bureau manquant · {item.name}")
    libraries = build.inventory(libs)
    for name in libraries:
        rebase(libs/name, libraries)
    return includes


def icon(artwork, work, resources):
    icons = work/"Lanterne.iconset"
    icons.mkdir()
    for size in (16, 32, 128, 256, 512):
        for scale, suffix in ((1, ""), (2, "@2x")):
            file = icons/f"icon_{size}x{size}{suffix}.png"
            run("sips", "-s", "format", "png", "-z", size*scale, size*scale, artwork, "--out", file)
    run("iconutil", "-c", "icns", icons, "-o", resources/"Lanterne.icns")


def bundle_info(template, contents, version):
    info = plistlib.loads(build.regular(template/"Engine.plist"))
    info.update(CFBundleExecutable="Lanterne", CFBundleDisplayName="GrandFA",
                CFBundlePackageType="APPL", CFBundleName="GrandFA",
                CFBundleIdentifier="org.lanterne.lighting", CFBundleVersion=version,
                CFBundleShortVersionString=version, CFBundleIconFile="Lanterne.icns",
                LSMinimumSystemVersion="11.0", NSHighResolutionCapable=True,
                NSLocalNetworkUsageDescription="Les liaisons de conduite utilisent les interfaces choisies par l’opérateur.")
    info["NSMicrophoneUsageDescription"] = info["NSMicrophoneUsageDescription"].replace("Lanterne", "GrandFA")
    write(contents/"Info.plist", plistlib.dumps(info))


def finish(args, folder, version):
    sign(folder)
    run("codesign", "--verify", "--deep", "--strict", folder)
    archive = args.output/f"lanterne-{version}-{args.revision[:10]}-macos-universal.zip"
    entries = {"GrandFA.app/"+name: data for name, data in build.inventory(folder).items()}
    binaries = [name for name in entries if name.startswith(
        ("GrandFA.app/Contents/Frameworks/", "GrandFA.app/Contents/MacOS/"))]
    build.store_zip(archive, entries, args.epoch, compress=True, executables=binaries)
    write(args.output/"SHA256SUMS", build.manifest({archive.name: archive.read_bytes()}))
    return archive


def assemble(args):
    version = build.validate(args, build.MAC_SHA)
    args.output.mkdir(parents=True)
    folder = args.output/"GrandFA.app"
    contents = folder/"Contents"
    libs, resources, mac = (contents/name for name in ("Frameworks", "Resources", "MacOS"))
    mac.mkdir(parents=True)
    build.desktop(args, resources, version, "macos")
    template = args.source/"platform/macos"
    bundle_info(template, contents, version)
    with tempfile.TemporaryDirectory(dir=args.output) as scratch:
        work = Path(scratch)
        includes = extract(args, work, resources, libs)
        icon(resources/"ui/grandfa-icon.png", work, resources)
        run("xcrun", "clang", "-arch", "arm64", "-arch", "x86_64", "-mmacosx-version-min=11.0",
            "-Wall", "-Wextra", "-Werror", "-I", includes, template/"launcher.c", "-L", libs,
            "-lpython3.14", "-Wl,-rpath,@executable_path/../Frameworks", "-o", mac/"Lanterne")
    engine = mac/"lanterne-engine"
    for arch, path in (("arm64", args.arm64), ("x86_64", args.intel)):
        build.audited(build.regular(path))
        run("lipo", path, "-verify_arch", arch)
    run("lipo", "-create", args.arm64, args.intel, "-output", engine)
    sign(engine)
    return finish(args, folder, version)


if __name__ == "__main__":
    parser = build.arguments("macos")
    parser.add_argument("--arm64", type=Path, required=True)
    parser.add_argument("--intel", type=Path, required=True)
    print(assemble(parser.parse_args()))
