"""Échange transactionnel du patch et des placements avec le moteur Rust."""
from dataclasses import replace
from itertools import count
import math
import os
from pathlib import Path
import struct
from tkinter import filedialog
from uuid import UUID

if __package__:
    from .exchange import Fixture, Container, Cell, DmxBreak, PixelBreak, IDENTITY, _validate_patch
    from .exchange_out import mvr_bytes
else:
    from exchange import Fixture, Container, Cell, DmxBreak, PixelBreak, IDENTITY, _validate_patch
    from exchange_out import mvr_bytes

TAGS = count(1)
KINDS = {s.upper(): s for s in ("Layer", "GroupObject", "SceneObject", "Truss",
                                  "Support", "VideoScreen", "Projector")}


def _hex(text):
    return text.encode().hex().upper() or "-"


def _text(raw):
    return "" if raw == "-" else bytes.fromhex(raw).decode()


def _guid(text):
    return UUID(text).hex.upper() if text else "-"


def _uuid(raw):
    return str(UUID(hex=raw)) if raw != "-" else ""


def _bits(matrix):
    if matrix == IDENTITY:
        return "-"
    return struct.pack(">12d", *(v for row in matrix for v in row)).hex().upper()


def _matrix(bits):
    if bits == "-":
        return IDENTITY
    data = struct.unpack(">12d", bytes.fromhex(bits))
    return tuple(data[j:j+3] for j in range(0,12,3))


def entry(f):
    header = "M1"
    if b := f.dmx_break:
        if f.cell is not None or not isinstance(b, (DmxBreak, PixelBreak)):
            raise ValueError("Type de break GDTF invalide")
        b.check(f.ident)
        if isinstance(b, PixelBreak):
            version = "M5" if b.headed else "M4"
            header = (f"{version},{b.anchor},{b.index},{b.count},{b.number},{b.total},{b.offset},"
                      f"{_hex(b.name)},{_bits(b.matrix_m)}")
        else:
            header = f"M3,{b.anchor},{b.index},{b.count},{_hex(b.name)},{_bits(b.matrix_m)}"
    elif c := f.cell:
        header = f"M2,{c.anchor},{c.index},{c.count},{c.offset},{_hex(c.name)},{_bits(c.matrix_m)}"
    fields = [header, _guid(f.uuid), *map(_hex, (
        f.name, f.mode, f.source, f.original_id, f.original_numeric_id, f.unit_number)),
        _bits(f.matrix_m), _bits(f.matrix_source)]
    for parent in f.parents:
        fields.append(",".join((parent.kind.upper(), _guid(parent.uuid), _hex(parent.name),
                               _bits(parent.matrix_source))))
    metadata = "~".join(fields)
    if len(metadata) > 32768:
        raise ValueError(f"Description de placement trop longue pour le projecteur {f.ident}")
    return f"{f.ident}:{f.universe}:{f.address}:{f.profile}!{metadata}"


def _mount(fixture, raw):
    # A translation preserves the original basis. Editing the two angles creates
    # a new orthonormal basis with the beam along local -Z.
    x, y, z, azimuth, tilt = map(float, raw.split(","))
    u, v, w, _ = fixture.matrix_m
    yaw = math.degrees(math.atan2(-w[0], w[1])) if w[0] or w[1] else 0.
    incline = min(45., math.degrees(math.atan2(math.hypot(*w[:2]), w[2])))
    if not (math.isclose(yaw, azimuth, abs_tol=1e-7) and math.isclose(incline, tilt, abs_tol=1e-7)):
        a, t = math.radians(azimuth), math.radians(tilt)
        c, s = math.cos(a), math.sin(a)
        ca, sa = math.cos(t), math.sin(t)
        u, v, w = (c, s, 0.), (-s*ca, c*ca, -sa), (-s*sa, c*sa, ca)
    return replace(fixture, matrix_m=(u, v, w, (x, y, z)))


def library_text(raw, size=80):
    if not 2 <= len(raw) <= size*2 or len(raw) % 2 or any(c not in "0123456789ABCDEF" for c in raw):
        raise ValueError("Texte de bibliothèque invalide.")
    value = bytes.fromhex(raw).decode("utf-8")
    if value != value.strip() or any(ord(c) < 32 or 127 <= ord(c) <= 159 or
            0x2028 <= ord(c) <= 0x202e or 0x2066 <= ord(c) <= 0x2069 for c in value):
        raise ValueError("Libellé de bibliothèque illisible.")
    return value


def library_fields(raw):
    version, name, maker, model, mode = raw.split("~")
    if version != "L1":
        raise ValueError("Version de bibliothèque inconnue.")
    name = library_text(name)
    if maker == model == mode == "-":
        return name, "", "", ""
    return name, *[library_text(s, 192) for s in (maker, model, mode)]


def decode_entry(item):
    patch, metadata, override = item.split("!")
    i, u, start, token = patch.split(":")
    f = Fixture(int(i), int(u), int(start), token)
    if metadata.startswith("L1~"):
        name, _, _, mode = library_fields(metadata)
        f = replace(f, name=name, mode=mode)
    elif metadata != "-":
        version, uid, name, mode, source, orig, numeric, unit, world, local, *path = metadata.split("~")
        if version.startswith("M2,"):
            _, anchor, index, count, offset, label, relative = version.split(",")
            f = replace(f, cell=Cell(int(anchor), int(index), int(count), int(offset),
                                     _text(label), _matrix(relative)))
        elif version.startswith(("M3,", "M4,", "M5,")):
            kind, *numbers, label, relative = version.split(",")
            if (len(numbers) != (3 if kind == "M3" else 6)
                    or any(not s.isascii() or not s.isdecimal() or s.startswith("0") or len(s) > 5
                           for s in numbers) or not 2 <= len(label) <= 2048
                    or (relative != "-" and len(relative) != 192)
                    or any(ch not in "0123456789abcdefABCDEF" for ch in label
                           + (relative if relative != "-" else ""))):
                raise ValueError("En-tête de break GDTF incorrect")
            fields = (*map(int, numbers), _text(label), _matrix(relative))
            b = DmxBreak(*fields) if kind == "M3" else PixelBreak(*fields, headed=kind == "M5")
            b.check(f.ident)
            f = replace(f, dmx_break=b)
        elif version != "M1":
            raise ValueError("Version de placement inconnue")
        parents = []
        for p in path:
            kind, key, label, transform = p.split(",")
            parents.append(Container(KINDS[kind], _text(label), _uuid(key), _matrix(transform)))
        f = replace(f, name=_text(name), uuid=_uuid(uid), mode=_text(mode), source=_text(source),
                    original_id=_text(orig), original_numeric_id=_text(numeric), unit_number=_text(unit),
                    parents=tuple(parents), layer=parents[0].name if parents else "",
                    groups=tuple(p.name for p in parents if p.kind == "GroupObject"),
                    matrix_m=_matrix(world), matrix_source=_matrix(local))
    return f if override == "-" else _mount(f, override)


def pages(fixtures):
    if any(f.dmx_break is not None for f in fixtures):
        _validate_patch(fixtures)
    parts, items = [], []
    size = 0
    for f in fixtures:
        token = entry(f)
        if size + len(token) + 1 > 59000:
            parts.append(" ".join(items))
            items, size = [], 0
        items.append(token)
        size += len(token) + 1
    if items:
        parts.append(" ".join(items))
    if not parts or len(fixtures) > 1024 or sum(len(s)+1 for s in parts)+8 > 16*1024*1024:
        raise ValueError("Une scène doit contenir de 1 à 1 024 appareils et tenir dans 16 Mio.")
    return parts


def save_new(path, fixtures):
    """Construire l’archive avant de créer une destination exclusivement neuve."""
    blob = mvr_bytes(fixtures)
    with Path(path).open("xb") as stream:
        if stream.write(blob) != len(blob):
            raise OSError("Écriture MVR incomplète")
        stream.flush()
        os.fsync(stream.fileno())


class SceneIO:
    def __init__(self, desk):
        self.desk = desk
        self.timer = self.completed = None
        self.tag = None
        self.upload = []
        self.received = []

    def _start(self):
        if self.tag is not None:
            raise ValueError("Échange de scène déjà en cours")
        if self.desk.proc is None or self.desk.proc.poll() is not None:
            raise ValueError("Liaison au moteur interrompue")
        self.process = self.desk.proc
        self.directory = getattr(self.desk, "directory", None)
        self.tag = next(TAGS)
        self.revision = None
        self.cursor = 0
        self.upload = []
        self.received = []
        self.completed = None

    def _connected(self):
        return (self.process is self.desk.proc and self.directory == getattr(self.desk, "directory", None)
                and self.process.poll() is None)

    def _finish(self, message="", *, accepted=False):
        if self.timer:
            self.desk.root.after_cancel(self.timer)
        done, self.completed = self.completed, None
        self.timer = self.tag = self.process = self.directory = None
        self.upload.clear()
        self.received.clear()
        if message:
            self.desk.note(message)
        if done:
            done(accepted, message)

    def _send(self):
        if not self._connected():
            self._finish("ERR Liaison modifiée pendant l’échange. Relire le patch.")
            return
        if self.timer:
            self.desk.root.after_cancel(self.timer)
        tag, cursor = self.tag, self.cursor
        def expired():
            if (tag, cursor) == (self.tag, self.cursor):
                self.timeout()
        self.timer = self.desk.root.after(15000, expired)
        if self.upload:
            guard = f"IFREV={self.revision} " if self.revision is not None else ""
            self.desk.dispatch(f"SCENEPART {tag} {cursor+1} {len(self.upload)} {guard}{self.upload[cursor]}")
        else:
            self.desk.dispatch(f"SCENEGET {tag} {cursor}")

    def _cancel(self):
        if self.upload and self._connected():
            self.desk.dispatch(f"SCENECANCEL {self.tag}" if self.revision is not None else "SCENECANCEL")

    def timeout(self):
        if self.tag is not None:
            self._cancel()
            self._finish("ERR Réponse de scène absente. Vérifier le patch courant avant de réessayer.")

    def import_scene(self, fixtures, *, revision=None, completed=None):
        if revision is not None and (type(revision) is not int or not 0 <= revision < (1 << 64)-1):
            raise ValueError("Révision de scène invalide")
        if completed is not None and (not callable(completed) or revision is None):
            raise ValueError("Une confirmation de transfert exige une révision")
        chunks = pages(fixtures)
        self._start()
        self.revision = revision
        self.completed = completed
        self.count = len(fixtures)
        self.upload = chunks
        self.desk.note(f"Import de scène   /   {len(fixtures)} lignes de patch")
        self._send()

    def export_scene(self, path=None):
        if path is None:
            path = filedialog.asksaveasfilename(parent=self.desk.root,
                title="Exporter la scène dans un nouveau MVR", defaultextension=".mvr",
                filetypes=[("Scène MVR", "*.mvr")], initialfile="Scène GrandFA.mvr")
        if not path:
            return
        target = Path(path)
        try:
            if target.suffix.lower() != ".mvr" or target.exists() or target.is_symlink():
                raise ValueError("Choisir un nouveau nom de fichier .mvr.")
            self._start()
            self.path = target
            self._send()
        except (OSError, ValueError) as exc:
            self.desk.note(f"ERR Export MVR   /   {exc}")

    def receive(self, msg):
        if self.tag is None:
            return False
        if not self._connected():
            self._finish("ERR Liaison modifiée pendant l’échange. Relire le patch.")
            return False
        marker = f"SCENEPART #{self.tag} "
        if self.upload:
            if msg.startswith("OK PATCHSET ") and marker in msg:
                if self.revision is not None:
                    n = len(self.upload)
                    expected = (f"OK PATCHSET count={self.count} revision={self.revision+1} "
                                f"{marker}part={n} total={n}")
                    if self.cursor+1 != n or msg != expected:
                        self._finish("ERR Ajout non confirmé. Vérifier le patch avant tout nouvel envoi.")
                        return False
                self._finish(accepted=True)
                return False
            if self.revision is not None:
                if msg.startswith(("ERR SCENEPART #", "ERR commande appliquée ")):
                    if not (msg.startswith("ERR " + marker) or msg.endswith(f"[SCENEPART #{self.tag}]")):
                        return False
                if msg == f"OK SCENECANCEL #{self.tag}":
                    self._finish("ERR Transfert de scène annulé.")
                    return False
            if (msg.startswith(("ERR SCENEPART", "ERR lot refusé", "ERR commande appliquée"))
                    or msg in ("OK SCENECANCEL", "OK STOP ALL", "OK RELEASE")):
                self._finish("ERR Transfert non confirmé. Relire le patch." if self.completed else "")
                return False
            if not msg.startswith("OK " + marker):
                return False
            if msg != f"OK {marker}part={self.cursor+1} total={len(self.upload)}" or self.cursor+1>=len(self.upload):
                self._cancel()
                self._finish("ERR Accusé de réception de scène incorrect")
                return True
            self.cursor += 1
            self._send()
            return True
        if not msg.startswith(f"OK SCENEGET #{self.tag} "):
            return False
        try:
            _, _, _, next_field, *items, end = msg.split()
            revision = int(end.removeprefix("revision="))
            if self.revision is not None and revision != self.revision:
                raise ValueError("Le spectacle a été modifié pendant la lecture. Relancer l’export.")
            self.revision = revision
            for item in items:
                f = decode_entry(item)
                if self.received and self.received[-1].ident >= f.ident:
                    raise ValueError("Réponse de scène désordonnée")
                self.received.append(f)
            if len(self.received) > 1024:
                raise ValueError("La scène dépasse 1 024 appareils")
            position = int(next_field.removeprefix("next="))
            if position:
                if not items or position <= self.cursor or position != self.received[-1].ident:
                    raise ValueError("Page de scène invalide")
                self.cursor = position
                self._send()
            else:
                save_new(self.path, self.received)
                self._finish(f"OK Export MVR   /   {len(self.received)} appareils   /   {self.path.name}"
                             "   ·   Patch et poses, sans objets vidéo, visées ni modèles 3D.")
        except (OSError, ValueError, KeyError, struct.error, OverflowError) as exc:
            self._finish(f"ERR Export MVR   /   {exc}")
        return True
