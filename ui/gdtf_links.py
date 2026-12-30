"""Inspection des ModeMaster. La programmation utilise une autre fenêtre."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, ttk

if __package__:
    from . import exchange as ex
    from .gdtf_compat import stamps, work
    from .gdtf_ranges import _bind_local
    from .gridview import BG, FIELD, DIM, ERROR, GOLD, INK, number, watch_write
    from .local_files import LocalSetting
    from .patchbay import table
    from .tempo import row, label, button
else:
    import exchange as ex
    from gdtf_compat import stamps, work
    from gdtf_ranges import _bind_local
    from gridview import BG, FIELD, DIM, ERROR, GOLD, INK, number, watch_write
    from local_files import LocalSetting
    from patchbay import table
    from tempo import row, label, button


ATELIER = "e54fca92cf8e849d5fc0c3f7bf171a8e88309700104d499982050b3c2e071fae"


@dataclass(frozen=True, slots=True)
class Place:
    block: int
    name: str
    number: int
    offsets: tuple[int, ...]
    channel: ex.ChannelReport

    @property
    def address(self):
        return f"B{self.number} · " + "+".join(map(str, self.offsets))

    def describe(self):
        return (f"Bloc {self.block} · {self.name} · {self.channel.node} · "
                f"{self.channel.bits} bits · {self.address}")


@dataclass(frozen=True, slots=True)
class Link:
    target: Place
    masters: tuple[Place, ...]

    @property
    def scope(self):
        if len(self.masters) != 1:
            return "Ambigu"
        return "Local" if self.target.block == self.masters[0].block else "Entre blocs"

    def locate(self, master, code):
        if len(self.masters) != 1:
            raise ValueError("Plusieurs occurrences possibles du maître.")
        ch = self.target.channel
        return ch.ranges[ch.locate_index(code, master)]

    def details(self):
        ch = self.target.channel
        lines = [f"Dépendant · {self.target.describe()}", f"ModeMaster · {ch.condition.reference}"]
        if len(self.masters) != 1:
            lines.append("Maître répété · aucun choix automatique entre ces occurrences.")
        elif self.masters[0].block != self.target.block:
            lines.append("Un autre bloc porte le maître. La simulation reste locale.")
        lines.extend(p.describe() for p in self.masters)
        if self.masters[0].channel.condition:
            lines.append("Cascade · le code brut du maître ne détermine pas sa propre fonction.")
        previous = None
        for part in ch.ranges:
            if part.function != previous:
                c = part.condition
                lines.append(f"Maître {c.first}–{c.last} inclus → {part.function}")
                previous = part.function
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class Mode:
    name: str
    kind: str
    refusal: str
    warning: str
    links: tuple[Link, ...]
    blocks: tuple[ex.Block, ...] = ()


@dataclass(frozen=True, slots=True)
class Book:
    name: str
    digest: str
    modes: tuple[Mode, ...]
    sha256: str = ""


def _models(g, root, multi):
    # Noms des modèles, jamais les noms d’instances. La profondeur du
    # chemin ne donne le modèle que si chaque étage en référence un seul.
    models = [root]
    while refs := g.references[models[-1]]:
        if (len(models) >= (2 if multi else 3) or len({r.target for r in refs}) != 1
                or any(not r.explicit or " / " in r.name or len(r.bindings) != 1
                       or (not multi and r.number != 1) for r in refs)):
            raise ValueError("Un modèle par étage et des départs explicites sont requis.")
        models.append(refs[0].target)
        g._root(models[-1])
    if set(models) & g.non_panel_roots:
        raise ValueError("Modèle géométrique non vérifié.")
    return models


def _layout(g, root, channels, reports, reader):
    """Associe chaque bloc vérifié à ses indices XML, avant tout renommage."""
    def repeated(kind, blocks, groups):
        # Les modèles ont été comptés par _channels. Facturer seulement
        # les occurrences supplémentaires même si leurs plages sont partagées.
        copies = sum(len(reports[i].ranges) for group in groups for i in group)
        reader.reserve_ranges(max(0, copies - sum(len(r.ranges) for r in reports)))
        return kind, blocks, groups

    g._root(root)
    reserve = reader.reserve_blocks
    numbered = any(k not in ("1", "Overwrite") for _, k, _, _ in channels)
    if not g.references[root]:
        if numbered:
            blocks = g.direct_breaks(root, channels, ex._canonical, reserve)
            return "M3", blocks, [tuple(i for i, r in enumerate(reports) if r.dmx_break == str(n))
                                  for n in range(1, len(blocks)+1)]
        if any(g.owners.get(r.geometry) != root for r in reports):
            raise ValueError("Géométrie hors du mode.")
        reserve(1)
        return "Simple", (ex.Block(ex._profile(channels), 1, root),), (range(len(reports)),)
    if numbered:
        raise ValueError("Départs fixes mélangés aux références.")
    multi = g.multiple_reference_breaks(root)
    if multi and g.has_head_breaks(root, reports):
        blocks, groups = g.head_breaks(root, reports, ex._canonical, reserve)
        kind = "M5" if isinstance(blocks[0], ex.HeadBlock) else "M4"
        return repeated(kind, blocks, groups)

    models = _models(g, root, multi)
    sources = defaultdict(list)
    for i, r in enumerate(reports):
        owner = g.owners.get(r.geometry) if multi else r.geometry
        if owner not in models or r.dmx_break != ("1" if owner == root else "Overwrite"):
            raise ValueError("Canal hors du modèle ou départ incompatible.")
        sources[owner].append(i)
    if multi:
        # Les canaux matérialisés pour le catalogue présument un lien local.
        # Seuls les blocs physiques servent ici, les liens restent ceux du XML.
        blocks, _ = g.reference_breaks(root, reports, ex._canonical, reserve, reader.reserve_ranges)
        kind = "M5" if isinstance(blocks[0], ex.HeadBlock) else (
            "M4" if isinstance(blocks[0], ex.PixelBlock) else "M3")
        groups = [sources[root if isinstance(b, ex.HeadBlock) else models[1]] for b in blocks]
        return kind, blocks, groups
    blocks = g.blocks(root, channels, ex._canonical, reserve)
    groups = [sources[models[1+b.name.count(" / ")] if b.name else root] for b in blocks]
    return repeated("M2", blocks, groups)


def _expand(kind, blocks, groups, reports, root):
    if (not blocks or len(blocks) != len(groups) or sum(map(len, groups)) > 512
            or {i for indices in groups for i in indices} != set(range(len(reports)))):
        raise ValueError("Couverture physique incomplète ou plus de 512 canaux.")
    places = []
    for n, (block, indices) in enumerate(zip(blocks, groups), 1):
        layout = ex.parse(block.profile)
        if len(indices) != len(layout) or {reports[i].target for i in indices} != set(layout):
            raise ValueError("Canaux et profil du bloc incompatibles.")
        number = block.number if isinstance(block, ex.PixelBlock) else (n if kind == "M3" else 1)
        for i in indices:
            r = reports[i]
            offsets = tuple(block.offset + k - 1 for k in layout[r.target])
            places.append(Place(n, block.name or root, number, offsets, r))

    by_node = defaultdict(list)
    local = {}
    for p in places:
        by_node[p.channel.node].append(p)
        local[p.block, p.channel.node] = p
    choices = {k: tuple(v) for k, v in by_node.items()}
    links = []
    for p in places:
        if condition := p.channel.condition:
            exact = local.get((p.block, condition.channel))
            links.append(Link(p, (exact,) if exact else choices[condition.channel]))
    return tuple(links)


def _diagnosis(error, reports):
    # Expliquer un rejet sans corriger le nom fourni ni choisir un alias.
    known = {r.node: r for r in reports}
    lines = [str(error)]
    for ch in reports:
        if not ch.condition:
            continue
        ref = ch.condition.reference
        master = known.get(ch.condition.channel)
        note = ""
        if master is None:
            note = " · maître non déclaré dans ce mode"
        elif ref not in (master.node, f"{master.node}.{master.attribute}.{master.initial}"):
            note = " · le nom ne désigne ni le canal ni sa fonction initiale"
        if len(ref) > 800 or not ref.isprintable():
            ref = "Référence trop longue ou illisible"
        lines.append(f"{ch.node} ← {ref}{note}")
    return "\n".join(lines)


def _inspect(data):
    if not isinstance(data, bytes) or len(data) > 64*ex.MB:
        raise ValueError("Archive GDTF de 64 Mio maximum attendue.")
    reader = ex._Reader()
    with ex._archive(data) as archive:
        if "GeneralSceneDescription.xml" in archive.NameToInfo:
            raise ValueError("Sélectionner un GDTF seul, hors MVR.")
        root = reader.xml(archive, "description.xml")
        if root.tag != "GDTF" or root.get("DataVersion") != "1.2":
            raise ValueError("L’inspection des liens demande un GDTF 1.2.")
        # Garder le verdict du lecteur de patch séparé du diagnostic.
        refusals = {k: v.error for k, v in ex._modes(ex._Reader(), archive).items()}
        fixture = ex._one(root, "FixtureType")
        wheels = ex.Wheels(fixture, archive.NameToInfo)
        angles = ex.declared_angles(fixture)
    try:
        geometry = ex.Geometries(fixture)
    except ValueError as exc:
        return tuple(Mode(k, "", v, str(exc), ()) for k, v in refusals.items())
    modes = []
    for mode in ex._one(fixture, "DMXModes").findall("DMXMode"):
        name = ex._name(mode.get("Name"))
        kind = warning = ""
        reports = links = blocks = ()
        try:
            channels, reports = ex._channels(mode, wheels, reader.reserve_ranges, angles)
            if any(ch.condition for ch in reports):
                body = mode.get("Geometry")
                kind, blocks, groups = _layout(geometry, body, channels, reports, reader)
                # Le graphe XML porte ici sur l’ensemble du mode. Il ne sert
                # ni à produire un profil ni à valider une commande.
                bound = _bind_local(reports, ex._one(mode, "DMXChannels"),
                                    simple=kind == "Simple", cascade=True)
                links = _expand(kind, blocks, groups, bound, body)
                # The M2 common interval has no relative transform of its own.
                # Keep its addresses inspectable, but do not invent a neutral pose.
                if (kind == "M2" and not blocks[0].name and geometry.placements[body] != ex.IDENTITY):
                    blocks = ()
        except ValueError as exc:
            warning = _diagnosis(exc, reports)
        modes.append(Mode(name, kind, refusals[name], warning, links, tuple(blocks) if links else ()))
    return tuple(modes)


def inspect_links(data):
    try:
        return _inspect(data)
    except (ex.ET.ParseError, ex.zipfile.BadZipFile, ex.zlib.error, EOFError, RuntimeError,
            LookupError, ex.struct.error, OSError) as exc:
        raise ValueError("Archive ou XML GDTF illisible.") from exc


def read_file(path):
    path = Path(path)
    if path.suffix.lower() != ".gdtf":
        raise ValueError("Sélectionner un fichier .gdtf.")
    initial = stamps((path,))
    raw = LocalSetting(path, 64*ex.MB).read()
    modes = inspect_links(raw)
    if stamps((path,)) != initial:
        raise ValueError("Fichier modifié pendant la lecture. Rouvrir le GDTF.")
    fingerprint = sha256(raw).hexdigest()
    return Book(path.name, fingerprint[:12], modes, fingerprint)


class Inspector:
    """Une fenêtre par lecteur, une file par ouverture et aucune écriture."""
    def __init__(self, parent, owner=None):
        self.owner, self.editor, self.path = owner, None, None
        self.win = w = tk.Toplevel(parent, bg=BG, padx=10, pady=6)
        w.title("GrandFA   /   Liens GDTF   /   Lecture seule")
        w.geometry("944x560")
        w.minsize(860, 500)
        w.bind("<Escape>", lambda event: w.destroy())
        w.bind("<Destroy>", self.destroyed, add="+")
        self.busy = self.closed = False
        self.timer = self.book = self.mode = self.chosen = None

        top = row(w)
        label(top, "Liens GDTF", INK, 20)
        label(top, "Lecture seule · aucune sortie", GOLD)
        button(top, "Fermer", w.destroy, "right")
        self.open_button = button(top, "Ouvrir un GDTF…", self.open, "right")
        self.atelier_button = button(top, "Atelier Trio", self.atelier, "right")
        self.example = False
        self.source = label(row(w), "Choisir un fichier GDTF 1.2 indépendant du patch.", width=1)
        line = row(w)
        label(line, "Mode")
        self.combo = ttk.Combobox(line, state="disabled", width=28, font=("Helvetica", -14))
        self.combo.pack(side="left", padx=4, ipady=3)
        self.combo.bind("<<ComboboxSelected>>", self.choose_mode)
        self.blocks_button = button(line, "Préparer les blocs…", self.open_blocks, "right")
        self.verdict = label(line, width=1)
        label(row(w), "B = départ du fichier · octets relatifs à partir de 1 · poids fort puis fin", size=13)

        self.result = label(row(w, "bottom"), color=GOLD, width=1, height=2, wraplength=812)
        line = row(w, "bottom")
        label(line, "Codes DMX", INK)
        self.test_button = button(line, "Simuler", self.simulate, "right")
        self.master, self.code = tk.StringVar(w), tk.StringVar(w)
        self.slots = []
        for title, var in (("Maître", self.master), ("Dépendant", self.code)):
            caption = label(line, title)
            entry = ttk.Entry(line, width=7, textvariable=var, font=("Helvetica", -15))
            entry.pack(side="left", padx=5, ipady=4)
            entry.bind("<Return>", self.simulate)
            watch_write(w, var, self.clear_result)
            self.slots.append((title, caption, entry))
        self.master_entry = self.slots[0][2]
        note = row(w, "bottom")
        self.details = tk.Listbox(note, bg=FIELD, fg=INK, font=("Helvetica", -14),
                                  width=1, height=6, relief="flat", exportselection=False)
        vertical = ttk.Scrollbar(note, command=self.details.yview)
        horizontal = ttk.Scrollbar(note, command=self.details.xview, orient="horizontal")
        vertical.pack(side="right", fill="y")
        horizontal.pack(side="bottom", fill="x")
        self.details.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.details.pack(fill="both", expand=True)
        frame = tk.Frame(w, bg=BG)
        frame.pack(fill="both", expand=True, pady=3)
        self.table = table(frame, (("scope", "Portée", 103), ("target", "Dépendant", 183),
                                   ("to", "Octets", 114), ("master", "Maître", 193),
                                   ("from", "Octets", 114)),
                           selectmode="browse", height=3, style="Gdtf.Treeview")
        self.table.bind("<<TreeviewSelect>>", self.pick)
        self.reset()

    def open(self):
        if not self.busy and not self.closed:
            path = filedialog.askopenfilename(parent=self.win, title="Lire les liens d’un GDTF",
                                              filetypes=(("GDTF", "*.gdtf"),))
            if path:
                self.load(path)

    def atelier(self):
        docs = getattr(getattr(self.owner, "desk", None), "docs", None)
        root = Path(docs).parent if docs else Path(__file__).resolve().parents[1]
        self.load(root / "examples" / "atelier-blocs.gdtf", example=True)

    def load(self, path, *, example=False):
        if self.busy or self.closed:
            return
        self.busy = True
        self.path = Path(path)
        self.example = example
        self.atelier_button.state(["disabled"])
        self.reset()
        self.open_button.state(["disabled"])
        self.source.configure(text="Lecture du GDTF…", fg=DIM)
        out = SimpleQueue()
        try:
            Thread(target=work, args=(out, read_file, (path,)), daemon=True).start()
        except RuntimeError:
            out.put((None, "Impossible de lancer la lecture du fichier."))
        self.poll(out)

    def poll(self, out):
        if self.closed:
            return
        try:
            book, error = out.get_nowait()
        except Empty:
            self.timer = self.win.after(40, self.poll, out)
            return
        self.timer = None
        self.open_button.state(["!disabled"])
        self.atelier_button.state(["!disabled"])
        self.busy = False
        if self.example and (error or not book or book.sha256 != ATELIER):
            error = "Exemple Atelier Trio absent ou modifié. Vérifier le dossier examples à côté de docs."
        if error:
            self.source.configure(text="Lecture impossible", fg=ERROR)
            self.explain(error)
            return
        self.book = book
        self.source.configure(text=f"Copie figée · {book.digest} · {book.name}", fg=INK)
        self.combo.configure(state="readonly", values=tuple(m.name for m in book.modes))
        self.combo.current(0)
        self.choose_mode()
        if self.example:
            self.table.selection_set("1")
            self.table.focus("1")
            self.pick()
            self.master.set("32767")
            self.code.set("128")
            self.simulate()

    def destroyed(self, event):
        if event.widget is self.win:
            self.closed = True
            if self.timer is not None:
                self.win.after_cancel(self.timer)
                self.timer = None

    def reset(self):
        self.book = None
        self.combo.configure(state="disabled", values=())
        self.combo.set("")
        self.choose_mode()

    def current(self):
        index = self.combo.current()
        if self.book and 0 <= index < len(self.book.modes):
            return self.book.modes[index]

    def choose_mode(self, event=None):
        self.mode = doc = self.current()
        self.table.delete(*self.table.get_children())
        self.verdict.configure(text="")
        if doc:
            result = "Import direct refusé" if doc.refusal else "Import direct possible"
            self.verdict.configure(text=f"{doc.kind or 'GDTF'} · {result}",
                                   fg=GOLD if doc.refusal else INK)
            for i, link in enumerate(doc.links):
                item, master = link.target, link.masters[0]
                target = f"{item.channel.target} · {item.name}"
                source = (f"{master.channel.target} · {master.name}" if len(link.masters) == 1
                          else f"{len(link.masters)} occurrences")
                self.table.insert("", "end", iid=str(i), values=(link.scope, target, item.address, source,
                                  master.address if len(link.masters) == 1 else "—"))
            if doc.links:
                self.table.selection_set("0")
                self.table.focus("0")
                self.table.see("0")
        self.pick()

    def selected(self):
        selected = self.table.selection()
        if self.mode and self.mode is self.current() and len(selected) == 1:
            return self.mode.links[int(selected[0])]

    def explain(self, text):
        self.details.delete(0, "end")
        if text:
            self.details.insert("end", *text.splitlines())
            self.details.xview_moveto(0)
            self.details.yview_moveto(0)

    def pick(self, event=None):
        link = self.selected()
        if event and link is self.chosen:
            return
        self.chosen = link
        if self.editor and not self.editor.same_source():
            self.editor.window.destroy()
        editable = (self.owner and link and link.scope == "Entre blocs"
                    and self.mode.blocks and not self.mode.warning)
        self.blocks_button.state(["!disabled" if editable else "disabled"])
        self.master.set("")
        self.code.set("")
        doc = self.mode
        text = ""
        if doc:
            if link:
                text = link.details()
            elif doc.warning:
                text = f"Diagnostic interrompu · {doc.warning}"
            else:
                text = "Choisir un lien." if doc.links else "Aucun ModeMaster dans ce mode."
            if doc.refusal:
                text += f"\nLecteur du patch · {doc.refusal}"
        self.explain(text)
        active = link and len(link.masters) == 1
        self.test_button.state(["!disabled" if active else "disabled"])
        for i, (title, caption, entry) in enumerate(self.slots):
            if active:
                bits = (link.masters[0] if i == 0 else link.target).channel.bits
                title += f" 0–{(1 << bits)-1}"
            caption.configure(text=title)
            entry.state(["!disabled" if active else "disabled"])

    def open_blocks(self):
        if (self.busy or self.closed or not self.owner or not self.chosen
                or self.chosen is not self.selected() or self.chosen.scope != "Entre blocs"
                or not self.mode.blocks or self.mode.warning):
            return
        if self.editor and not self.editor.same_source():
            self.editor.window.destroy()
        if self.editor:
            self.editor.window.lift()
            return
        if __package__:
            from .gdtf_blocks import Blocks
        else:
            from gdtf_blocks import Blocks
        try:
            self.editor = Blocks(self.owner, self)
        except ValueError as exc:
            self.result.configure(text=str(exc), fg=ERROR)

    def clear_result(self, *_):
        self.result.configure(text="")

    def simulate(self, event=None):
        link = self.selected()
        self.clear_result()
        if link is not self.chosen or not link or len(link.masters) != 1:
            return
        try:
            master = number(self.master.get().strip(), "Maître", 0, (1 << link.masters[0].channel.bits) - 1)
            code = number(self.code.get().strip(), "Dépendant", 0, (1 << link.target.channel.bits) - 1)
            part = link.locate(master, code)
        except ValueError as exc:
            self.result.configure(text=str(exc), fg=ERROR)
            return
        slot = f" · {part.wheel} {part.slot or '—'} {part.slot_name}" if part.wheel else ""
        self.result.configure(text=f"Simulation · {part.function} · {part.first}–{part.last} "
                              f"· {part.label or '—'}{slot}", fg=GOLD)
