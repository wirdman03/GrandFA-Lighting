"""Contrôle local de la distribution Lanterne. Aucun produit n’est lancé ou installé."""
import argparse
import ast
import gzip
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import re
import stat
import struct
import subprocess
import sys
import tarfile
import time
import tomllib
import unicodedata
import zipfile
import zlib
from xml.parsers.expat import ExpatError


MIB = 1024 * 1024
DOC = "share/doc/lanterne/"
LIB = "lib/lanterne/"
MAC = "Lanterne.app/Contents/"
ARCHES = ("amd64", "arm64")
# Keep the trusted digests independent of the source archive being reviewed.
ARTWORK = {
    "ui/grandfa.png": "a5c6ed3cb179aff463f196ebbcf6502bc003fe65f201c73953e044b48a4a5b81",
    "ui/grandfa-icon.png": "b2683befb12f943fab24d1f420e0ca90e36362d0097b4c5924152edb7d618bbf",
    "ui/grandfa-start.png": "240bdda1ccd2de574dc5d5202b80679a5b88f226ec65668f1a8727b26775f59e",
    "ui/grandfa-start-1184.png": "ca854000f5cfe739751cba8a542f361de6dd710e339741e184b279f1f1d3c9d2",
    "ui/grandfa-start-864.png": "611df2bd0e53e8c366d1733d6146b8543eed3d253bbca75deb6eb57d26e58508",
}
LOGOS = {"ui/grandfa.png", "ui/grandfa-icon.png"}
# Captures de la 0.1.0 destinées au README. Elles ne sont pas des ressources
# nécessaires au lancement et ne sont jamais copiées dans les paquets.
ILLUSTRATIONS = {
    "docs/apercus/scene.png": "937ad3c0fb845bc69ad00ac358b46a7bc3cc308cc207f00f60dda59ba24d1242",
    "docs/apercus/presets.png": "86bb3a53b3b479b56533293d05293862204660e39e4617d5f4efb06943a93e59",
}
GDTF_SAMPLE = "examples/atelier-blocs.gdtf"
GDTF_SHA256 = "e54fca92cf8e849d5fc0c3f7bf171a8e88309700104d499982050b3c2e071fae"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest(files, skip=None, *, legacy=False):
    def checksum(value):
        return hashlib.md5(value, usedforsecurity=False).hexdigest() if legacy else digest(value)
    return "".join(f"{checksum(files[k])}  {k}\n" for k in sorted(files) if k != skip).encode()


def folder(path):
    path = Path(path).absolute()
    require(".." not in path.parts and not path.anchor.startswith(("//","\\\\")), "Dossier local requis")
    require(all(p.casefold() != ".git" for p in path.parts),"Dossier Git interne interdit")
    for parent in (*reversed(path.parents), path):
        st = parent.lstat()
        require(stat.S_ISDIR(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 1024,
                "Dossier sans lien requis")
    return path


def stamp(path):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not getattr(st,"st_file_attributes",0) & 1024,
            "Fichier ordinaire sans lien requis")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def read(path, marks, limit=128*MIB):
    before = stamp(path)
    require(0 < before[2] <= limit, "Taille de fichier hors limites")
    flags = os.O_RDONLY | getattr(os,"O_NOFOLLOW",0) | getattr(os,"O_BINARY",0) | getattr(os,"O_NONBLOCK",0)
    with os.fdopen(os.open(path,flags),"rb") as stream:
        st = os.fstat(stream.fileno())
        require((st.st_dev,st.st_ino,st.st_size) == before[:3], "Fichier remplacé à l’ouverture")
        data = stream.read(limit+1)
    require(len(data) == before[2] and stamp(path) == before, "Fichier modifié pendant la lecture")
    marks[path] = before
    return data


def safe(name, seen):
    parts = name.split("/")
    require(len(name) <= 512 and name.isprintable() and not re.search(r"[\\:]",name)
            and all(p not in ("",".","..",".git",".tmp",".DS_Store") and not p.startswith("._")
                    and not p.endswith((" ",".")) for p in parts), "Chemin d’archive invalide")
    key = unicodedata.normalize("NFC",name).casefold()
    require(key not in seen, "Chemin dupliqué ou ambigu")
    seen.add(key)


class Unique(dict):
    def __setitem__(self, key, val):
        require(key not in self,"Clé de manifeste dupliquée")
        super().__setitem__(key,val)


def unique(pairs):
    result = Unique()
    for key,val in pairs:
        result[key] = val
    return result


def metadata(data):
    require(len(data) < 16384,"Métadonnées trop longues")
    result = json.loads(data.decode("utf-8"),object_pairs_hook=unique)
    require(isinstance(result,dict),"Objet de métadonnées attendu")
    return result


def trial_number(info):
    if "trial" not in info:
        return None
    value = info["trial"]
    require(type(value) is int and 1 <= value <= 999, "Numéro d’essai invalide")
    return value


def tar_members(data, *, git=False):
    if not git:
        with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
            data = stream.read(128*MIB+1)
        require(len(data) <= 128*MIB and len(data)%512 == 0, "TAR hors limites")
    files, seen = {}, set()
    with tarfile.open(fileobj=BytesIO(data),mode="r:") as archive:
        for entry in archive:
            name = entry.name if git else entry.name.removeprefix("./")
            safe(name,seen)
            require(len(seen)<=8192 and not entry.sparse and (git or not entry.pax_headers),
                    "TAR hors format")
            if entry.isdir() and not entry.size:
                continue
            require(entry.type in (tarfile.REGTYPE,tarfile.AREGTYPE) and 0 <= entry.size <= 48*MIB,
                    "Membre TAR non ordinaire ou hors limite")
            if not git:
                require(entry.mode == (0o755 if PurePosixPath(name).parent.name == "bin" else 0o644),
                        "Permissions TAR incompatibles")
            files[name] = data[entry.offset_data:entry.offset_data+entry.size]
            require(len(files[name])==entry.size, "TAR tronqué")
        require(len(data)-archive.offset >= 1024 and not any(data[archive.offset:]),"Fin TAR inattendue")
    return files


def zip_members(data, prefix, epoch):
    files, seen = {}, set()
    with zipfile.ZipFile(BytesIO(data)) as archive:
        require(len(archive.infolist())<=8192 and sum(i.file_size for i in archive.infolist())<=256*MIB,
                "ZIP hors limites")
        for item in archive.infolist():
            safe(item.filename,seen)
            require(item.filename == item.orig_filename and item.filename.startswith(prefix)
                    and item.external_attr>>16 in (0o100644,0o100755) and not item.flag_bits & 1
                    and item.compress_type in (0,8) and item.file_size <= 64*MIB, "Entrée ZIP inattendue")
            require(item.date_time == time.gmtime(epoch-epoch%2)[:6],"Date ZIP différente de la révision")
            files[item.filename[len(prefix):]] = archive.read(item)
    return files


def git(repo,*args):
    env = {k:os.environ[k] for k in ("PATH","SystemRoot","TMPDIR","TEMP","TMP") if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_LAZY_FETCH="1",
               GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    call = subprocess.run(["git","--no-optional-locks","--no-replace-objects","-C",str(repo),*args],
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env,timeout=60)
    require(not call.returncode, "Révision ou dépôt Git local indisponible")
    return call.stdout


def source_text_and_sample(files):
    # No suffix exemption. Even a second copy under another path is refused.
    for name, body in files.items():
        if name in ARTWORK:
            require(hashlib.sha256(body).hexdigest()==ARTWORK[name], "Illustration GrandFA modifiée")
            continue
        if name in ILLUSTRATIONS:
            require(hashlib.sha256(body).hexdigest()==ILLUSTRATIONS[name], "Capture GrandFA modifiée")
            continue
        if name == GDTF_SAMPLE:
            require(hashlib.sha256(body).hexdigest()==GDTF_SHA256, "Exemple GDTF modifié")
            continue
        require(b"\0" not in body and not re.search(rb"(?m)^-----BEGIN [A-Z0-9 ]*(PRIVATE KEY|CERTIFICATE)-----", body),
                "Contenu binaire ou confidentiel dans les sources")


def snapshot(repo, revision, *, head=False, frozen=False):
    require(re.fullmatch("[a-f0-9]{40}",revision), "Révision Git complète attendue")
    repo = folder(repo)
    require(git(repo,"rev-parse","--is-inside-work-tree","--show-prefix").splitlines()==[b"true",b""],
            "Choisir la racine du dépôt Git de travail")
    require(git(repo,"cat-file","-t",revision)==b"commit\n","Commit requis")
    if head:
        initial = git(repo,"rev-parse","HEAD").decode().strip()
        if frozen:
            require(git(repo,"merge-base",initial,revision).decode().strip()==revision,
                    "Jalon absent de l’historique de HEAD")
        else:
            require(initial==revision,"HEAD différent de la révision")
    epoch = int(git(repo,"show","-s","--format=%ct",revision))
    sizes, seen, modes, ids = {},set(),{},{}
    for row in git(repo,"ls-tree","-r","-l","-z",revision).split(b"\0")[:-1]:
        fields,raw = row.split(b"\t",1)
        mode,kind,oid,size = fields.split()
        name = raw.decode()
        safe(name,seen)
        require(kind==b"blob" and mode in (b"100644",b"100755"),"Lien ou sous-module dans les sources")
        parts = name.split("/")
        require((name==".gitignore" or all(not p.startswith(".") for p in parts))
                and not {"target","__pycache__","node_modules"}.intersection(parts)
                and (name=="examples/v1.journal" or not re.search(
                    r"(?i)\.(?:journal.*|key|pem|p12|pfx|crt|cer|env|pyc|zip|tgz|gz|deb|exe|dylib|dll|so)$",name)),
                "Fichier privé, temporaire ou produit dans les sources")
        ids[name] = oid.decode()
        sizes[name] = int(size)
        modes[name] = int(mode,8)&0o777
    require(len(sizes)<=4096 and sum(sizes.values())<=64*MIB,"Sources trop volumineuses")
    files = tar_members(git(repo,"archive","--format=tar",revision),git=True)
    require({k:len(v) for k,v in files.items()} == sizes, "Export Git incomplet ou transformé")
    for name,data in files.items():
        blob = f"blob {len(data)}".encode() + bytes(1) + data
        require(hashlib.sha1(blob,usedforsecurity=False).hexdigest()==ids[name],"Contenu Git transformé")
    source_text_and_sample(files)
    version = tomllib.loads(files["Cargo.toml"].decode())["package"]["version"]
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",version),"Version Cargo incorrecte")
    if head:
        require(git(repo,"rev-parse","HEAD").decode().strip()==initial,"HEAD a changé pendant la lecture")
    return Source(revision,epoch,version,files,modes)


class Source:
    def __init__(self, revision, epoch, version, files, modes):
        self.revision,self.epoch,self.version,self.files,self.modes = revision,epoch,version,files,modes
        self.artwork = ARTWORK.keys() & files.keys()
        self.grandfa = bool(self.artwork)
        # Les versions antérieures au nouvel écran livraient seulement les deux logos.
        expected = ARTWORK.keys() if self.artwork - LOGOS or "ui/desk_welcome.py" in files else (
            LOGOS if self.grandfa else set()
        )
        require(self.artwork == expected, "Illustrations GrandFA incomplètes")
        self.base = f"lanterne-{version}-{revision[:10]}"
        # Read the version rule of this revision without importing its build
        # script. Old frozen lots keep their original names and checksums.
        prefixes = [ast.literal_eval(node.value)
                    for node in ast.parse(files["platform/linux/package.py"]).body
                    if isinstance(node, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "SNAPSHOT_PREFIX" for t in node.targets)]
        require(prefixes in ([], ["snapshot"]), "Format de version Linux inconnu")
        self.dated = bool(prefixes)
        prefix = f"snapshot{epoch}." if self.dated else ""
        self.linux = f"{version}+{prefix}git{revision[:12]}"

    def archive(self):
        name = f"lanterne-{self.version}-{self.revision}-source"
        out = BytesIO()
        with gzip.GzipFile(fileobj=out,mode="wb",filename="",mtime=0,compresslevel=9) as gz:
            with tarfile.open(fileobj=gz,mode="w",format=tarfile.PAX_FORMAT) as archive:
                for path,body in sorted(self.files.items()):
                    item = tarfile.TarInfo(name+"/"+path)
                    item.mode,item.mtime,item.size = self.modes[path],self.epoch,len(body)
                    archive.addfile(item,BytesIO(body))
        return name+".tar.gz",out.getvalue()

    def listed(self):
        # Lire des constantes littérales, sans importer le code de la révision.
        tree = ast.parse(self.files["platform/linux/package.py"])
        values = {}
        for node in tree.body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                key = node.targets[0].id
                if key in ("UI","GUIDES"):
                    fn = node.value
                    require(isinstance(fn,ast.Call) and isinstance(fn.func,ast.Attribute)
                            and fn.func.attr=="split" and not fn.args and not fn.keywords,"Liste non reconnue")
                    values[key] = ast.literal_eval(fn.func.value).split()
                elif key in ("TOOLS","EXAMPLES"):
                    values[key] = ast.literal_eval(node.value)
        return ({"ui/"+x+".py" for x in values["UI"]} | {"tools/"+x+".py" for x in values["TOOLS"]}
                | {"docs/"+x+".md" for x in values["GUIDES"]} | {"examples/"+x+".txt" for x in values["EXAMPLES"]}
                | self.artwork
                | ({GDTF_SAMPLE} if GDTF_SAMPLE in self.files else set())
                | {"LICENSE","ui/startup.py","docs/accueil.md"})

    def check_files(self, files, desktop):
        names = self.listed()
        if desktop:
            names |= {"README.md","tools/desktop_launcher.py","examples/v1.journal","ui/supervisor_windows.py"}
            names |= {"docs/"+n+".md" for n in ("couverture","endurance","latence","reprise","suivi",
                                                "usb-windows","validation","paquets-bureau")}
        paths = {}
        for name in names:
            key = name if desktop else (LIB if name.startswith(("ui/","tools/")) else DOC)+name
            paths[key] = name
        if not desktop:
            if self.grandfa:
                paths["share/pixmaps/grandfa.png"] = "ui/grandfa-icon.png"
            paths[LIB+"launch.py"] = "platform/linux/launch.py"
            paths["share/icons/hicolor/scalable/apps/lanterne.svg"] = "platform/linux/lanterne.svg"
        for key,name in paths.items():
            require(files.get(key)==self.files[name], "Fichier absent ou différent du commit · "+name)
        roots = ("ui/","tools/","docs/","examples/") if desktop else (LIB,DOC+"docs/",DOC+"examples/")
        require(all(k in paths or (desktop and "/__pycache__/" in k and k.endswith(".pyc"))
                    for k in files if k.startswith(roots)), "Ressource supplémentaire hors inventaire")
        return len(paths)


def pe64(data):
    require(data[:2]==b"MZ" and len(data)>=64,"En-tête Windows absent")
    offset = struct.unpack_from("<I",data,60)[0]
    require(data[offset:offset+6]==b"PE\0\0\x64\x86" and data[offset+24:offset+26]==b"\x0b\x02",
            "Exécutable Windows x64 attendu")


def universal(data):
    require(data[:8]==bytes.fromhex("cafebabe00000002"),"Binaire Mac universel attendu")
    cpus = set()
    end = 48
    segments = []
    for pos in (8,28):
        cpu,_,offset,size,_ = struct.unpack_from(">IIIII",data,pos)
        segments.append((offset,size,cpu))
        cpus.add(cpu)
    require(cpus=={0x01000007,0x0100000c},"Architectures Mac incomplètes")
    for offset,size,cpu in sorted(segments):
        end2 = offset+size
        require(offset>=end and size>=32 and end2<=len(data)
                and data[offset:offset+8]==struct.pack("<II",0xfeedfacf,cpu),"Tranche Mac incorrecte")
        end=end2


def mac_resources(files, version):
    info = plistlib.loads(files["Info.plist"],dict_type=Unique)
    require(info.get("CFBundleIdentifier")=="org.lanterne.lighting"
            and info.get("CFBundleExecutable")=="Lanterne"
            and info.get("CFBundleVersion")==info.get("CFBundleShortVersionString")==version,
            "Info.plist différent du lot")
    key = "_CodeSignature/CodeResources"
    records = plistlib.loads(files[key],dict_type=Unique)["files2"]
    require(set(records)==set(files)-{key,"Info.plist","MacOS/Lanterne"}, "Inventaire Mac incomplet")
    for name,record in records.items():
        if name.startswith("Resources/"):
            require(record.get("hash2")==hashlib.sha256(files[name]).digest(),"Ressource Mac modifiée")
        else:
            require(name.startswith(("Frameworks/","MacOS/")) and len(record.get("cdhash",b""))==20,
                    "Référence de code Mac absente")
    universal(files["MacOS/Lanterne"])
    universal(files["MacOS/lanterne-engine"])
    require(files["Frameworks/libpython3.14.dylib"] and files["Resources/runtime/python314.zip"],
            "Environnement Mac absent")
    return {k[len("Resources/"):]:v for k,v in files.items() if k.startswith("Resources/")}


def desktop(data, source, system):
    windows = system=="windows"
    name = "GrandFA" if source.grandfa else "Lanterne"
    files = zip_members(data,name+("/" if windows else ".app/Contents/"),source.epoch)
    if windows:
        require(files["SHA256SUMS"]==manifest(files,"SHA256SUMS"),"Inventaire interne Windows différent")
        if source.grandfa:
            require(files["Lanterne-CLI.exe"]==files["GrandFA-CLI.exe"], "Alias de diagnostic incohérent")
        for key in (name+".exe",name+"-CLI.exe","bin/lanterne.exe"):
            pe64(files[key])
        require(files["runtime/python314.dll"] and files["runtime/python314.zip"],"Environnement Windows absent")
        resources = files
        engine = files["bin/lanterne.exe"]
    else:
        if source.grandfa:
            plist = plistlib.loads(files["Info.plist"],dict_type=Unique)
            require(plist.get("CFBundleName")==plist.get("CFBundleDisplayName")==name
                    and files.get("Resources/"+plist.get("CFBundleIconFile",""), b"").startswith(b"icns"),
                    "Nom ou icône GrandFA absent")
        resources = mac_resources(files,source.version)
        engine = files["MacOS/lanterne-engine"]
    info = metadata(resources["version.json"])
    require(info.get("revision")==source.revision and info.get("version")==source.version
            and info.get("epoch")==source.epoch and info.get("platform")==system
            and info.get("qualification")=="interne" and info.get("python")=="3.14.11"
            and type(info.get("precompiled")) is bool, "version.json incompatible avec le commit")
    require(resources["NOTICES.txt"].startswith(("Lanterne · "+system+"\n").encode()),"Notices incompatibles")
    count = source.check_files(resources,True)
    expected = {f"{p}/__pycache__/{n[:-3]}.cpython-314.pyc" for k in resources
                if k.startswith(("ui/","tools/")) and k.endswith(".py") for p,n in [k.rsplit("/",1)]}
    actual = {k for k in resources if k.startswith(("ui/","tools/")) and k.endswith(".pyc")}
    require(actual==(expected if info["precompiled"] else set()),"Liste de modules précompilés différente")
    return count,digest(engine),info["precompiled"],trial_number(info)


def debian(data, source, arch):
    require(data.startswith(b"!<arch>\n"),"Archive Debian attendue")
    pos = 8
    sections = []
    for name in ("debian-binary","control.tar.gz","data.tar.gz"):
        header = data[pos:pos+60]
        require(header[:16].rstrip()==name.encode() and header[-2:]==b"`\n"
                and header[48:58].rstrip().isdigit() and int(header[16:28])==source.epoch,
                "En-tête Debian inattendu")
        size=int(header[48:58])
        pos+=60
        sections.append(data[pos:pos+size])
        pos+=size
        if size%2:
            require(data[pos:pos+1]==b"\n","Alignement Debian incorrect")
            pos+=1
    require(pos==len(data) and sections[0]==b"2.0\n","Version ou longueur Debian incorrecte")
    control=tar_members(sections[1])
    require(set(control)=={"control","md5sums"},"Contrôle Debian inattendu")
    fields=unique(line.split(": ",1) for line in control["control"].decode().splitlines()
                  if not line.startswith(" "))
    require(fields.get("Package")=="lanterne" and fields.get("Version")==source.linux
            and fields.get("Architecture")==arch,"Métadonnées Debian incompatibles")
    files=tar_members(sections[2])
    require(control["md5sums"]==manifest(files,legacy=True),"Sommes dpkg différentes")
    return files


def linux(data, source, arch, stem, deb):
    files = debian(data,source,arch) if deb else tar_members(data)
    prefix = "usr/" if deb else stem+"/"
    require(all(k.startswith(prefix) for k in files),"Racine Linux inattendue")
    files = {k[len(prefix):]:v for k,v in files.items()}
    key=DOC+"SHA256SUMS"
    require(files.pop(key)==manifest(files),"Inventaire interne Linux différent")
    info = metadata(files[DOC+"build.json"])
    engine = files["bin/lanterne"]
    require(engine[:6]==b"\x7fELF\x02\x01" and engine[18:20]==struct.pack("<H",62 if arch=="amd64" else 183),
            "Moteur ELF 64 bits incompatible")
    require(info.get("architecture")==arch and info.get("revision")==source.revision
            and info.get("version")==source.linux and info.get("source_date_epoch")==source.epoch
            and info.get("engine_sha256")==digest(engine),"build.json ou moteur Linux différent du lot")
    count = source.check_files(files,False)
    require(files[DOC+"NOTICES.txt"] and all(files["bin/lanterne-"+n] for n in
            ("certificats","diagnostic","invite","noeuds","pupitre")), "Éléments Linux absents")
    for name,action in (("lanterne","pupitre"),("lanterne-invite","invite"),("lanterne-diagnostic","diagnostic")):
        key = f"share/applications/{name}.desktop"
        cmd = ("/usr/bin/" if deb else "") + "lanterne-"+action
        suffix = " --window" if action=="diagnostic" else ""
        lines = files[key].decode().splitlines()
        if source.grandfa:
            require("Icon=grandfa" in lines and any(l.startswith("Name=") and "GrandFA" in l for l in lines),
                    "Libellé ou icône Linux incohérent")
        require([l for l in lines if l.startswith(("Exec=","TryExec="))]==["TryExec="+cmd,"Exec="+cmd+suffix],
                "Raccourci Linux incohérent")
        if deb:
            files[key] = files[key].replace(b"Exec=/usr/bin/",b"Exec=")
    return count,digest(engine),{k:digest(v) for k,v in files.items()},trial_number(info)


def listing(path, expected):
    names = {f.name for f in path.iterdir() if not f.name.startswith("._")
             and f.name.lower().endswith((".zip",".tar.gz",".tgz",".deb",".sha256","sha256sums"))}
    require(names==expected, "Produits ou relevés absents ou supplémentaires dans un dossier de lot")


def check(source, windows, mac, linux_dir, source_dir=None):
    marks, products, listings = {},[],{}
    def group(directory,control,names):
        directory=folder(directory)
        listings.setdefault(directory,set()).update([*names,control])
        sums = read(directory/control,marks,4096)
        files = {name:read(directory/name,marks) for name in names}
        require(sums==manifest(files),"SHA-256 externe différent · "+control)
        return files

    def record(name,data,count,engine):
        products.append(dict(name=name,bytes=len(data),sha256=digest(data),engine_sha256=engine,matched_sources=count))

    options=[]
    trials=set()
    for system,path,suffix in (("windows",windows,"windows-x64"),("macos",mac,"macos-universal")):
        name=f"{source.base}-{suffix}.zip"
        data=group(path,"SHA256SUMS",[name])[name]
        count,engine,bytecode,trial=desktop(data,source,system)
        trials.add(trial)
        record(name,data,count,engine)
        options.append(bytecode)
    require(options[0]==options[1],"Options de précompilation différentes")
    references=[]
    for arch in ARCHES:
        stem=f"lanterne_{source.linux}_{arch}"
        names=[stem+".deb",stem+".tar.gz"]
        pair=group(linux_dir,stem+".sha256",names)
        results=[]
        for name,data in pair.items():
            count,engine,files,trial=linux(data,source,arch,stem,name.endswith(".deb"))
            trials.add(trial)
            record(name,data,count,engine)
            results.append(files)
        require(results[0]==results[1],"Contenus DEB et portable différents · "+arch)
        references.append({k:v for k,v in results[0].items()
                           if k not in ("bin/lanterne",DOC+"build.json",DOC+"README.md")})
    require(references[0]==references[1],"Ressources Linux différentes entre architectures")
    report=dict(schema=1,revision=source.revision,epoch=source.epoch,version=source.version,
                precompiled=options[0],products=products)
    require(len(trials)==1,"Numéros d’essai différents entre les produits")
    trial=trials.pop()
    if trial is not None:
        report["trial"]=trial
    if source_dir is not None:
        name,expected=source.archive()
        data=group(source_dir,name+".sha256",[name])[name]
        require(data==expected,"Archive source différente du commit")
        report["source"]=dict(name=name,sha256=digest(data),bytes=len(data))
    for path,expected in listings.items():
        listing(path,expected)
    require(all(stamp(path)==mark for path,mark in marks.items()),"Lot modifié pendant le contrôle")
    return report


def create(source, directory):
    directory = folder(directory)
    name,data = source.archive()
    path=directory/name
    checksum=directory/(name+".sha256")
    require(not os.path.lexists(path) and not os.path.lexists(checksum),"Sortie déjà présente")
    listing(directory,set())
    with path.open("xb") as out:
        out.write(data)
    with checksum.open("xb") as out:
        out.write(manifest({name:data}))
    return dict(schema=1,revision=source.revision,version=source.version,epoch=source.epoch,
                source=dict(name=name,bytes=len(data),sha256=digest(data)))


def require_upgrade(repo, previous, current):
    """Only the two known development formats with numeric Cargo versions."""
    require(previous.revision != current.revision
            and git(repo, "merge-base", current.revision, previous.revision).decode().strip()
            == previous.revision, "Jalon précédent absent de l’historique ou identique")
    old, new = (tuple(map(int, s.version.split("."))) for s in (previous, current))
    require(current.dated and (new > old or (new == old and
            (not previous.dated or current.epoch > previous.epoch))),
            "Impossible de garantir l’ordre de mise à jour Debian entre ces deux jalons")


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    for name in ("source","check"):
        sub=commands.add_parser(name)
        sub.add_argument("--repo",required=True,type=Path)
        sub.add_argument("--revision",required=True)
        sub.add_argument("--json",action="store_true")
        if name=="source":
            sub.add_argument("--output",required=True,type=Path)
            sub.add_argument("--frozen",action="store_true",help="Accepter aussi un jalon antérieur de cette branche.")
        else:
            sub.add_argument("--reference",type=Path)
            sub.add_argument("--previous-revision",help="Vérifier l’ordre Debian depuis cet ancêtre Git complet.")
            for arg in ("windows","mac","linux","source"):
                sub.add_argument("--"+arg,type=Path,required=arg!="source")
    a=parser.parse_args(argv)
    try:
        source=snapshot(a.repo,a.revision,head=a.command=="source",frozen=getattr(a,"frozen",False))
        if a.command == "check" and a.previous_revision is not None:
            require_upgrade(a.repo, snapshot(a.repo, a.previous_revision), source)
        report=(create(source,a.output) if a.command=="source" else
                check(source,a.windows,a.mac,a.linux,a.source))
        encoded=(json.dumps(report,sort_keys=True,ensure_ascii=False,indent=2)+"\n").encode()
        if a.command=="check" and a.reference:
            folder(a.reference.parent)
            require(read(a.reference,{},65536)==encoded,"Lot différent du rapport de référence")
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError,
            struct.error,EOFError,SyntaxError,tarfile.TarError,zipfile.BadZipFile,subprocess.SubprocessError,
            plistlib.InvalidFileException,RuntimeError,zlib.error,ExpatError) as exc:
        message=str(exc) if type(exc) is ValueError else "Fichier absent, inaccessible ou format invalide"
        print("Contrôle impossible · "+message,file=sys.stderr)
        return 1
    if a.json:
        sys.stdout.buffer.write(encoded)
    else:
        print(f"Lanterne {source.version} · {source.revision}")
        for item in report.get("products",[])+([report["source"]] if "source" in report else []):
            print(item["sha256"],item["name"])
        print("Lot cohérent. Origine des binaires et signatures à vérifier séparément."
              if a.command=="check" else "Archive des sources créée avec son relevé SHA-256.")
    return 0


if __name__=="__main__":
    sys.exit(main())
