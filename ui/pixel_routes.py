"""Préparation des routes de pixels de la sélection directe. Aucun accès au réseau."""
from collections import Counter
from itertools import count
from math import ceil
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, watch_write
    from .live_save import observed_revision
    from .midi_ports import REPLACEMENTS, enable, visible
    from .preset_batch import row, label, button, entry, table
    from .preset_refs import MAX, integer
    from .routes import source_id
else:
    from gridview import BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, desktop_metrics, edited, watch_write
    from live_save import observed_revision
    from midi_ports import REPLACEMENTS, enable, visible
    from preset_batch import row, label, button, entry, table
    from preset_refs import MAX, integer
    from routes import source_id


PAGE, FIXTURES, TIMEOUT, REVIEW = 32, 1024, 6., 25.
SIGNAL_TTL = 10.
TAGS = count(time.monotonic_ns())
ACTIONS = {"Définir": "WRITE", "Retirer": "DROP"}
PROTOCOLS = {"Art-Net": "ARTNET", "sACN": "SACN"}
ORDERS = {"Sélection": "ORDER", "Sélection inversée": "REVERSE",
          "Lignes X": "X", "Colonnes Y": "Y", "Serpentin X": "SNAKE"}
ATTRIBUTES = ("DIM", "R", "G", "B", "W", "A", "LIME", "UV", "C", "M", "Y", "CTO", "CTB", "CCT")
FORMATS = ("R+G+B", "R+G+B+W", "G+R+B", "B+G+R", "DIM+R+G+B", "DIM+R+G+B+W", "DIM", "C+M+Y")
HEAD = ("start", "total", "fixtures", "new", "changed", "same", "removed", "spec")
COUNTS = HEAD[3:7]
LABELS = {"new": "Création", "changed": "Remplacement", "same": "Identique", "removed": "Retrait"}
PHASES = ("absent", "armed", "live", "hold", "returning", "timeout", "end", "clock")
SIGNAL_FIELDS = ("spec", "fixtures", "total", *PHASES, "ticket", "revision")
SIGNAL_VERBS = {"SIGNAL": "PIXELSIGNAL", "RESET": "PIXELRESET"}


def limit(proto):
    return 32768 if proto == "ARTNET" else 63999


def attributes(text):
    parts = tuple(text.upper().split("+", 8))
    if (not text.isascii() or not 1 <= len(parts) <= 8 or any(a not in ATTRIBUTES for a in parts)
            or len(set(parts)) != len(parts)):
        raise ValueError("Choisir de 1 à 8 attributs de couleur ou DIM distincts, séparés par +.")
    return parts


class Spec(NamedTuple):
    action: str
    proto: str
    source: str
    universe: int | None
    slot: int | None
    rank: int | None
    hold: int | None
    fade: int | None
    step: int | None
    order: str
    attrs: tuple

    def body(self):
        if (self.action not in ACTIONS.values() or self.proto not in PROTOCOLS.values()
                or self.order not in ORDERS.values() or not isinstance(self.source, str)
                or source_id(self.proto, self.source) != self.source):
            raise ValueError("Action, protocole, source ou ordre incorrect.")
        if not isinstance(self.attrs, tuple) or any(not isinstance(a, str) for a in self.attrs):
            raise ValueError("Attributs incorrects.")
        code = "+".join(self.attrs)
        if attributes(code) != self.attrs:
            raise ValueError("Attributs incorrects.")
        result = f"{self.action} {self.proto} {self.source}"
        if self.action == "WRITE":
            if any(type(value) is not int for value in self[3:9]):
                raise ValueError("Les six paramètres de routage doivent être entiers.")
            address = parse_address(":".join(map(str, self[3:8])), self.proto)
            if address is None:
                raise ValueError("Adresse d’entrée absente.")
            integer(str(self.step), "Pas", 0, 512)
            if self.step and self.step < len(self.attrs):
                raise ValueError("Pas trop petit pour placer un pixel entier.")
            if self.universe == limit(self.proto) and self.slot+max(self.step, len(self.attrs)) > 513:
                raise ValueError("Le premier pixel dépasse le dernier univers d’entrée.")
            result += " "+" ".join(map(str, self[3:9]))
        elif any(value is not None for value in self[3:9]):
            raise ValueError("Le retrait identifie la source sans nouvelle adresse.")
        return f"{result} {self.order} {code}"


def parse_spec(body):
    if not isinstance(body, str) or not body.isascii() or not body.isprintable() or len(body) > 200:
        raise ValueError("Demande de routage illisible.")
    words = body.split(" ")
    if len(words) == 11 and words[0] == "WRITE":
        values = tuple(integer(t, "Paramètre", 0, 65535) for t in words[3:9])
    elif len(words) == 5 and words[0] == "DROP":
        values = (None,)*6
    else:
        raise ValueError("Paramètres de routage incomplets ou en trop.")
    spec = Spec(*words[:3], *values, words[-2], attributes(words[-1]))
    if spec.body() != body:
        raise ValueError("Demande de routage non canonique.")
    return spec


class Address(NamedTuple):
    universe: int
    slot: int
    rank: int
    hold: int
    fade: int

    def location(self):
        return f"{self.universe} · {self.slot}"

    def text(self):
        return f"U{self.universe} / {self.slot}    ·    rang {self.rank}    ·    maintien {self.hold} ms    ·    retour {self.fade} ms"


def parse_address(raw, proto):
    if raw == "-":
        return None
    parts = raw.split(":")
    if len(parts) != 5:
        raise ValueError("Adresse d’entrée tronquée ou trop longue.")
    return Address(integer(parts[0], "Univers d’entrée", 1, limit(proto)), integer(parts[1], "Canal", 1, 512),
                   integer(parts[2], "Rang", 0, 255), integer(parts[3], "Maintien", 25, 10000),
                   integer(parts[4], "Retour", 0, 10000))


class Route(NamedTuple):
    fixture: int
    attr: str
    output: int
    width: int
    before: Address | None
    after: Address | None
    others: int

    @property
    def kind(self):
        if self.before == self.after:
            return "same"
        if self.before is None:
            return "new"
        return "removed" if self.after is None else "changed"


class Plan(NamedTuple):
    start: int
    total: int
    fixtures: int
    new: int
    changed: int
    same: int
    removed: int
    spec: Spec
    rows: tuple
    revision: int

    @property
    def pages(self):
        return (self.total+PAGE-1)//PAGE

    @property
    def changes(self):
        return self.total-self.same

    @property
    def stamp(self):
        return self[1:8]+(self.revision,)


def parse_row(token, spec, index):
    parts = token.split("@")
    if len(parts) != 7 or parts[1] != spec.attrs[index % len(spec.attrs)]:
        raise ValueError("Attributs décalés ou ligne de pixel illisible.")
    result = Route(integer(parts[0], "Projecteur", 1, 65535), parts[1],
                   integer(parts[2], "Univers de sortie", 1, 32768), integer(parts[3], "Largeur", 1, 2),
                   parse_address(parts[4], spec.proto), parse_address(parts[5], spec.proto),
                   integer(parts[6], "Autres sources"))
    for addr in (result.before, result.after):
        if addr and (addr.universe == result.output or addr.slot+result.width > 513):
            raise ValueError("Boucle ou valeur à cheval sur deux univers.")
    if spec.action == "WRITE":
        if not result.after or result.after[2:] != (spec.rank, spec.hold, spec.fade):
            raise ValueError("Le rang ou les temps ne correspondent pas au projet.")
    elif result.after:
        raise ValueError("Une route est encore proposée après le retrait.")
    return result


def fixed_origin(spec, pixel):
    """Le remplissage final du pas occupe lui aussi la fin de l’univers."""
    available = (513-spec.slot)//spec.step
    if pixel < available:
        return spec.universe, spec.slot+pixel*spec.step
    block, offset = divmod(pixel-available, 512//spec.step)
    return spec.universe+1+block, 1+offset*spec.step


def advance(pos, width):
    """Premier canal libre, en numérotation linéaire à partir de zéro."""
    room = 512-pos % 512
    return pos+width+(room if width > room else 0)


def check_addresses(spec, pixels):
    """Les pages peuvent couper un pixel. Considérer les largeurs 1/2 encore inconnues."""
    size = len(spec.attrs)
    previous, tail = -1, 0
    cursor = spec.universe, spec.slot
    for index, items in sorted(pixels.items()):
        first, last = min(items), max(items)
        head = items[first].after
        unit, start = head.universe, head.slot
        length = sum(row.width for row in items.values())
        missing = first+size-1-last
        lo, hi = length+missing, length+missing*2
        if last-first+1 != len(items):
            raise ValueError("Pixel incomplet entre deux pages.")
        channel = start
        for k in range(first, last+1):
            row = items[k]
            if row.after[:2] != (unit, channel):
                raise ValueError("Les canaux d’un même pixel doivent être consécutifs.")
            channel += row.width
        if spec.step:
            u, slot = fixed_origin(spec, index)
            prefix = start-slot
            if (unit != u or not first <= prefix <= 2*first
                    or prefix+length+(size-1-last) > spec.step):
                raise ValueError("Le projet ne respecte pas le pas fixe ou la largeur du pixel.")
        elif index == previous+1:
            # Si la page coupe la fin d’un pixel, seules les largeurs connues
            # peuvent imposer un passage certain à l’univers suivant.
            u, slot = cursor
            same = (unit, start) == cursor and slot+lo <= 513
            across = (unit, start) == (u+1, 1) and slot+hi > 513
            if first or not (same or across):
                raise ValueError("Le projet compact saute ou découpe un pixel.")
        else:
            # Une page consultée directement ne connaît pas la largeur des
            # pixels qui la précèdent. Vérifier les bornes qu’elle impose.
            u, slot = cursor
            low = high = (u-1)*512+slot-1
            low += tail
            high += min(2*tail, 513-slot)
            for _ in range(index-previous-1):
                low, high = advance(low, size), advance(high, 2*size)
            low = advance(low, lo)-lo+first
            high = advance(high, hi)-hi+2*first
            if (not low <= (unit-1)*512+start-1 <= high or start <= first
                    or start+length+size-1-last > 513):
                raise ValueError("Les adresses de pixels se recouvrent ou sont décalées.")
        cursor = unit, channel
        tail = size-1-last
        previous = index


def check_pages(pages):
    """Vérifications transversales sans exiger de lire les 256 pages possibles."""
    plan = pages[0]
    spec = plan.spec
    pixels, ids, outputs, inputs = {}, {}, {}, set()
    counts = Counter()
    for page in pages:
        if plan.stamp != page.stamp:
            raise ValueError("Le projet, la sélection ou la révision a changé entre deux pages.")
        for i, route in enumerate(page.rows, page.start):
            pixel, pos = divmod(i, len(spec.attrs))
            if (ids.setdefault(pixel, route.fixture) != route.fixture
                    or outputs.setdefault(route.fixture, route.output) != route.output):
                raise ValueError("Le numéro ou l’univers de sortie d’un pixel a changé.")
            items = pixels.setdefault(pixel, {})
            if pos in items:
                raise ValueError("Ligne de pixel répétée.")
            items[pos] = route
            counts[route.kind] += 1
            for address in (route.before, route.after):
                if address:
                    inputs.add(address.universe)
    if len(ids) != len(outputs) or inputs.intersection(outputs.values()):
        raise ValueError("Projecteur répété ou univers d’entrée déjà en sortie.")
    if any(counts[name] > getattr(plan, name) for name in COUNTS):
        raise ValueError("Les compteurs et les lignes ne correspondent pas.")
    if spec.action == "WRITE":
        check_addresses(spec, pixels)


def parse_plan(fields, spec, start=0):
    if not len(HEAD)+2 <= len(fields) <= len(HEAD)+1+PAGE:
        raise ValueError("Aperçu de pixels tronqué ou trop long.")
    head = {}
    for name, token in zip((*HEAD, "revision"), [*fields[:len(HEAD)], fields[-1]]):
        key, sep, value = token.partition("=")
        if key != name or not sep or not value:
            raise ValueError(f"Champ {name} du projet absent.")
        head[name] = value
    if head["spec"] != spec.body().replace(" ", ","):
        raise ValueError("La proposition reçue ne correspond pas aux réglages.")
    total = integer(head["total"], "Routes", 1, 8*FIXTURES)
    fixtures = integer(head["fixtures"], "Projecteurs", 1, FIXTURES)
    counts = tuple(integer(head[k], "Compteur", 0, total) for k in COUNTS)
    if (not 0 <= start < total or start % PAGE or head["start"] != str(start)
            or total != len(spec.attrs)*fixtures or sum(counts) != total
            or (spec.action == "WRITE" and counts[3]) or (spec.action == "DROP" and any(counts[:2]))
            or len(fields)-len(HEAD)-1 != min(PAGE, total-start)):
        raise ValueError("Étendue du projet ou totaux incohérents.")
    if spec.step and fixed_origin(spec, fixtures-1)[0] > limit(spec.proto):
        raise ValueError("Le dernier pixel dépasse le dernier univers disponible.")
    if spec.step == 0 and (limit(spec.proto)-spec.universe)*512+513-spec.slot < total:
        raise ValueError("Le nombre de canaux excède les univers disponibles.")
    rows = tuple(parse_row(token, spec, i) for i, token in enumerate(fields[len(HEAD):-1], start))
    plan = Plan(start, total, fixtures, *counts, spec, rows, integer(head["revision"], "Révision"))
    check_pages([plan])
    return plan


class SignalSpec(NamedTuple):
    """La consultation d'une source ne dépend ni de son adresse ni de l'ordre de grille."""
    proto: str
    source: str
    attrs: tuple

    def body(self):
        if (self.proto not in PROTOCOLS.values() or not isinstance(self.source, str)
                or source_id(self.proto, self.source) != self.source or not isinstance(self.attrs, tuple)
                or any(not isinstance(a, str) for a in self.attrs)):
            raise ValueError("Protocole, source ou attributs du signal incorrects.")
        code = "+".join(self.attrs)
        if attributes(code) != self.attrs:
            raise ValueError("Attributs du signal incorrects.")
        return f"{self.proto} {self.source} {code}"


class Signal(NamedTuple):
    spec: SignalSpec
    fixtures: int
    total: int
    absent: int
    armed: int
    live: int
    hold: int
    returning: int
    timeout: int
    end: int
    clock: int
    ticket: int
    revision: int

    @property
    def lost(self):
        return self.timeout + self.end


def parse_signal(fields, spec):
    if len(fields) != len(SIGNAL_FIELDS):
        raise ValueError("Bilan du signal tronqué ou trop long.")
    values = {}
    for name, field in zip(SIGNAL_FIELDS, fields):
        key, sep, value = field.partition("=")
        if not sep or key != name or not value:
            raise ValueError(f"Champ {name} du signal absent.")
        values[name] = value
    if values["spec"] != spec.body().replace(" ", ","):
        raise ValueError("La source ou les attributs ne correspondent plus.")
    fixtures = integer(values["fixtures"], "Projecteurs", 1, FIXTURES)
    total = integer(values["total"], "Emplacements", 1, 8*FIXTURES)
    counts = tuple(integer(values[name], "Compteur", 0, total) for name in PHASES)
    status = Signal(spec, fixtures, total, *counts, integer(values["ticket"], "Ticket"),
                    integer(values["revision"], "Révision"))
    if (total != len(spec.attrs)*fixtures or sum(counts) != total
            or spec.proto == "ARTNET" and status.end
            or bool(status.ticket) != bool(status.lost and not status.clock)):
        raise ValueError("États, totaux ou autorisation de réarmement incohérents.")
    return status


class Request(NamedTuple):
    kind: str
    tag: int
    deadline: float
    spec: Spec | SignalSpec
    start: int


class Review(NamedTuple):
    first: Plan
    page: Plan
    deadline: float
    checking: bool = False


class ResetReview(NamedTuple):
    status: Signal
    deadline: float


def message_text(text):
    return re.sub(r"[0-9A-Fa-f]{32}", "[CID]", visible(text))[:220]


def plural(n, label):
    return f"{n} {label}"+("s" if n > 1 else "")


def caption(spec):
    return f"Art-Net {spec.source}" if spec.proto == "ARTNET" else f"sACN …{spec.source[-6:]}"


def confirm_text(plan):
    changes = plural(plan.changes, "route")
    if plan.removed:
        return (f"{caption(plan.spec)}   ·   Retirer {changes} sur toute la sélection ? "
                "Les autres sources restent en place. Une route active peut être libérée immédiatement.")
    return (f"{caption(plan.spec)}   ·   Appliquer {changes} sur toute la sélection, "
            f"dont {plural(plan.changed, 'remplacement')} ? Les niveaux en direct peuvent changer.")


def check_applied(original, result):
    if (result.revision != original.revision+1 or result.start or result.spec != original.spec
            or result.total != original.total or result.changes):
        raise ValueError("Le routage a encore changé après l’opération.")
    for old, new in zip(original.rows, result.rows, strict=True):
        if new != old._replace(before=old.after):
            raise ValueError("La sélection ou les adresses relues diffèrent de la proposition.")


def combo(parent, variable, choices, width, edit=False):
    result = ttk.Combobox(parent, textvariable=variable, values=tuple(choices), width=width,
                          state="normal" if edit else "readonly", font=("Helvetica", -14), height=14)
    result.pack(side="left", padx=(0, 8), ipady=4)
    return result


class PixelRoutes:
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=6)
        self.win.title("GrandFA   /   Entrées de pixels")
        self.win.geometry(f"{max(958, min(1024, self.win.winfo_screenwidth()-42))}x"
                          f"{max(618, min(700, self.win.winfo_screenheight()-92))}")
        self.win.minsize(958, 618)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Unmap>", self.hidden, add="+")
        self.win.bind("<Deactivate>", self.hidden, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.closed = self.filling = False
        self.process = self.timer = self.pending = self.latest = self.review = None
        self.status = self.signal_deadline = None
        self.first = self.page = None
        self.cache = {}
        self.fields = [tk.StringVar(self.win, value) for value in
                       ("Définir", "Art-Net", "", "", "1", "80", "250", "500", "0", "Sélection", "R+G+B")]
        (self.action, self.proto, self.source, self.universe, self.slot, self.rank,
         self.hold, self.fade, self.step, self.order, self.attrs) = self.fields
        self.protocol = self.proto.get()
        self.extra = tk.StringVar(self.win, "W")
        self.page_num = tk.StringVar(self.win, "1")
        self.layout()
        for field in self.fields:
            watch_write(self.win, field, self.changed)
        watch_write(self.win, self.page_num, self.paging)
        self.reset()
        self.tick()

    def layout(self):
        style = ttk.Style(self.win)
        style.configure("PresetBatch.TButton", font=("Helvetica", -14), padding=(3, 3))
        style.configure("PresetBatch.Treeview", rowheight=30, font=("Helvetica", -14))
        style.configure("PresetBatch.Treeview.Heading", font=("Helvetica", -13, "bold"))
        head = row(self.win)
        label(head, "Entrées de pixels", INK, 19)
        self.signal_button = button(head, "Signal…", self.signal, "right")
        self.read_button = button(head, "Aperçu", self.read, "right")
        self.badge = label(head, "Sélection directe  ·  Aucun port ouvert par cette vue", GOLD, 14, width=1)
        form = tk.Frame(self.win, bg=PANEL, padx=7, pady=3)
        form.pack(fill="x")
        line = row(form)
        self.action_box = combo(line, self.action, ACTIONS, 8)
        self.protocol_box = combo(line, self.proto, PROTOCOLS, 8)
        self.source_label = label(line, "Source", INK)
        self.source_field = entry(line, self.source, 33)
        self.source_field.configure(font=("Menlo", -14))
        self.source_field.bind("<Return>", self.read)
        label(line, "Ordre", INK)
        self.order_box = combo(line, self.order, ORDERS, 17)
        line = row(form)
        self.numbers = []
        for title, variable, width in (("Entrée U", self.universe, 6), ("Canal", self.slot, 4),
                                       ("Pas", self.step, 4), ("Rang", self.rank, 4),
                                       ("Maintien ms", self.hold, 6), ("Retour ms", self.fade, 6)):
            label(line, title)
            field = entry(line, variable, width)
            field.bind("<Return>", self.read)
            self.numbers.append(field)
        line = row(form)
        label(line, "Attributs", INK)
        self.format_box = combo(line, self.attrs, FORMATS, 30, True)
        self.format_box.bind("<Return>", self.read)
        self.attr_box = combo(line, self.extra, ATTRIBUTES, 7)
        self.add_button = button(line, "Ajouter", self.add)
        self.back_button = button(line, "Ôter le dernier", self.back)
        self.empty_button = button(line, "Vider", lambda: self.set_attrs(""))
        self.hint = label(row(form), width=1, size=13)
        self.summary = label(row(self.win), width=1, color=INK, size=15)
        footer = row(self.win)
        footer.pack_configure(side="bottom")
        self.confirm_button = button(footer, "Confirmer", self.confirm, "right")
        self.cancel_button = button(footer, "Annuler", self.cancel, "right")
        self.info = label(footer, width=1, height=3, wraplength=665)
        self.plan_panel = tk.Frame(self.win, bg=BG)
        self.plan_panel.pack(fill="both", expand=True)
        nav = row(self.plan_panel)
        nav.pack_configure(side="bottom")
        self.first_button = button(nav, "«", lambda: self.jump(1))
        self.prev_button = button(nav, "‹", lambda: self.turn(-1))
        self.page_entry = entry(nav, self.page_num, 4)
        self.page_entry.bind("<Return>", self.go)
        self.pages = label(nav, "/ —", INK)
        self.go_button = button(nav, "Voir", self.go)
        self.next_button = button(nav, "›", lambda: self.turn(1))
        self.last_button = button(nav, "»", lambda: self.jump(self.first.pages) if self.first else None)
        self.prepare_button = button(nav, "Appliquer…", self.prepare, "right")
        self.notice = label(nav, width=1, size=13)
        detail = tk.Frame(self.plan_panel, bg=PANEL, padx=6)
        detail.pack(side="bottom", fill="x")
        self.before = label(row(detail), width=1)
        self.after = label(row(detail), width=1, color=LIVE)
        self.rows = table(self.plan_panel, (("Pixel", 58), ("ID", 66), ("Attr.", 86), ("Bits", 47),
                                    ("Sortie U", 77), ("Avant U · C", 112), ("Après U · C", 112),
                                    ("Action", 136), ("Autres", 75)), 5)
        self.rows.tag_configure("removed", foreground="#652324", background="#ffe0dc")
        self.rows.bind("<<TreeviewSelect>>", self.describe)
        self.signal_layout()

    def signal_layout(self):
        self.signal_panel = tk.Frame(self.win, bg=BG)
        actions = row(self.signal_panel)
        actions.pack_configure(side="bottom")
        self.reset_button = button(actions, "Réarmer les pertes…", self.prepare_reset, "right")
        self.countdown = label(actions, width=1, size=15)
        self.counts = {}
        for side, title, entries in (
                ("left", "État des routes", (
                    ("armed", "Armées", "Premier paquet attendu", DIM),
                    ("live", "Reçues", "Niveau de moins de 25 ms", LIVE),
                    ("hold", "En maintien", "Dernier niveau conservé", INK),
                    ("returning", "En retour", "Fondu vers la conduite", GOLD))),
                ("right", "Pertes et exclusions", (
                    ("timeout", "Perdues", "Silence prolongé", GOLD),
                    ("end", "Perdues", "Fin de flux sACN", GOLD),
                    ("clock", "Horloge", "Horodatage incohérent", ERROR),
                    ("absent", "Absentes", "Aucune route déclarée", DIM)))):
            group = tk.Frame(self.signal_panel, bg=PANEL, padx=9, pady=4)
            group.pack(side=side, fill="both", expand=True, padx=2, pady=3)
            group.columnconfigure(2, weight=1)
            tk.Label(group, bg=PANEL, fg=INK, anchor="w", text=title,
                     font=("Helvetica", -15, "bold")).grid(row=0, column=0, columnspan=3, sticky="ew", pady=3)
            for i, (key, name, note, color) in enumerate(entries, 1):
                group.rowconfigure(i, weight=1)
                value = tk.Label(group, bg=PANEL, fg=color, anchor="e", width=5,
                                 font=("Menlo", -22, "bold"))
                value.grid(row=i, column=0, sticky="ew", padx=(0, 10))
                self.counts[key] = value
                tk.Label(group, text=name, bg=PANEL, fg=INK, anchor="w",
                         font=("Helvetica", -15, "bold")).grid(row=i, column=1, sticky="ew", padx=(0, 10))
                tk.Label(group, text=note, bg=PANEL, fg=DIM, anchor="w",
                         font=("Helvetica", -14)).grid(row=i, column=2, sticky="ew")

    def spec(self):
        action, proto = ACTIONS.get(self.action.get()), PROTOCOLS.get(self.proto.get())
        order = ORDERS.get(self.order.get())
        if not action or not proto or not order:
            raise ValueError("Choisir une action, un protocole et un ordre dans les listes.")
        source = source_id(proto, self.source.get())
        attrs = attributes(self.attrs.get())
        if action == "WRITE":
            params = (integer(self.universe.get(), "Univers d’entrée", 1, limit(proto)),
                      integer(self.slot.get(), "Canal", 1, 512), integer(self.rank.get(), "Rang", 0, 255),
                      integer(self.hold.get(), "Maintien", 25, 10000), integer(self.fade.get(), "Retour", 0, 10000),
                      integer(self.step.get(), "Pas", 0, 512))
        else:
            params = (None,)*6
        spec = Spec(action, proto, source, *params, order, attrs)
        spec.body()
        return spec

    def signal_spec(self):
        proto = PROTOCOLS.get(self.proto.get())
        return SignalSpec(proto, source_id(proto, self.source.get()), attributes(self.attrs.get()))

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def idle(self):
        return self.connected() and not self.pending and not self.review

    def minimum_revision(self):
        return max(self.latest or 0, observed_revision(self.desk, self.process))

    def invalidate_old(self):
        # Le bandeau peut avoir reçu DESKVIEW sans que cette fenêtre voie
        # l'édition. Conserver les accusés attendus, même si notre propre
        # écriture a déjà fait avancer la révision dans le bandeau.
        if self.pending and self.pending.kind in ("WRITE", "RESET"):
            return False
        if (self.first or self.status) and self.latest < self.minimum_revision():
            self.fail("Le spectacle a changé.")
            return True
        return False

    def on_page(self):
        return self.page and self.page_num.get() == str(self.page.start//PAGE+1)

    def controls(self):
        if self.closed:
            return
        idle = self.idle()
        unlocked = not self.review and not self.pending
        write = self.action.get() == "Définir"
        signal = self.status is not None
        sacn = self.proto.get() == "sACN"
        self.source_label.configure(text="CID" if sacn else "Source")
        for selector in (self.protocol_box, self.attr_box):
            selector.configure(state="readonly" if unlocked else "disabled")
        for selector in (self.action_box, self.order_box):
            selector.configure(state="readonly" if unlocked and not signal else "disabled")
        for field in (self.source_field, self.format_box, self.add_button, self.back_button, self.empty_button):
            enable(field, unlocked)
        for field in self.numbers:
            enable(field, unlocked and write and not signal)
        identity = "CID de 32 chiffres hexadécimaux" if sacn else "Source locale de 1 à 65 535"
        mode = ("Pas de 0 pour compacter les pixels. Un pas fixe réserve aussi le remplissage." if write else
                "Retrait limité à cette source et à ces attributs de la sélection directe.")
        if signal:
            mode = "Mesure ponctuelle de cette source. L’adresse, le pas et l’ordre sont ignorés."
        self.hint.configure(text=f"{identity}     ·     {mode}")
        enable(self.read_button, idle)
        enable(self.signal_button, idle)
        self.signal_button.configure(text="Relire le signal" if signal else "Signal…")
        enable(self.reset_button, idle and self.can_reset())
        page = idle and self.page
        enable(self.page_entry, page)
        enable(self.go_button, page)
        for item in (self.first_button, self.prev_button):
            enable(item, page and self.page.start)
        for item in (self.next_button, self.last_button):
            enable(item, page and self.page.start+PAGE < self.page.total)
        enable(self.prepare_button, page and self.on_page() and self.page.changes)
        enable(self.confirm_button, self.connected() and self.review and not self.pending)
        self.cancel_button.configure(text="Fermer le signal" if signal and not self.review else "Annuler")
        enable(self.cancel_button, self.review or signal and not self.pending
               or self.pending and self.pending.kind in ("READ", "PAGE", "SIGNAL"))

    def say(self, text, color=DIM):
        self.info.configure(text=message_text(text), fg=color)

    def put(self, var, text):
        self.filling = True
        try:
            var.set(str(text))
        finally:
            self.filling = False

    def reset(self, forget=False):
        self.pending = self.review = self.first = self.page = None
        self.status = self.signal_deadline = None
        if self.signal_panel.winfo_manager():
            self.signal_panel.pack_forget()
            self.plan_panel.pack(fill="both", expand=True)
        self.countdown.configure(text="")
        for field in self.counts.values():
            field.configure(text="—")
        self.cache.clear()
        if forget:
            self.latest = None
            self.put(self.source, "")
        self.put(self.page_num, 1)
        self.rows.delete(*self.rows.get_children())
        self.badge.configure(text="Sélection directe  ·  Aucun port ouvert par cette vue", fg=GOLD)
        self.summary.configure(text="Aperçu des adresses d’entrée  ·  1 à 1 024 projecteurs")
        self.before.configure(text="Avant   —")
        self.after.configure(text="Après   —")
        self.pages.configure(text="/ —")
        self.notice.configure(text="")
        self.controls()

    def changed(self, *_):
        if self.closed or self.filling:
            return
        if self.protocol != self.proto.get():
            self.protocol = self.proto.get()
            self.put(self.source, "")
        if self.pending and self.pending.kind in ("WRITE", "AFTER", "RESET"):
            return
        if self.status or self.pending and self.pending.kind == "SIGNAL":
            self.reset()
            self.say("Réglages modifiés. Relire le signal avant de réarmer.", GOLD)
        elif self.first or self.pending:
            self.reset()
            self.say("Réglages modifiés. Relire l’aperçu avant toute application.", GOLD)
        else:
            self.controls()

    def paging(self, *_):
        if self.closed or self.filling:
            return
        if self.review:
            self.cancel()
        if self.page and not self.on_page():
            self.say("Appuyer sur Voir pour charger la page demandée.", GOLD)
        self.controls()

    def set_attrs(self, text):
        if not self.closed and not self.pending and not self.review:
            self.attrs.set(text)

    def add(self):
        try:
            current = attributes(self.attrs.get()) if self.attrs.get() else ()
            self.set_attrs("+".join(attributes("+".join((*current, self.extra.get())))))
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def back(self):
        self.set_attrs(self.attrs.get().rpartition("+")[0])

    def display(self, page):
        self.page = page
        self.latest = page.revision
        self.put(self.page_num, page.start//PAGE+1)
        self.pages.configure(text=f"/ {page.pages}")
        self.badge.configure(text=f"Sélection directe     ·     {caption(page.spec)}     ·     Révision {page.revision}", fg=LIVE)
        self.summary.configure(text=(f"{plural(page.fixtures, 'projecteur')}     ·     {plural(page.total, 'route')}"
                                     f"     /     + {page.new} à créer     ·     {page.changed} à modifier"
                                     f"     ·     {page.same} sans effet     ·     {page.removed} à retirer"))
        self.rows.delete(*self.rows.get_children())
        for index, route in enumerate(page.rows):
            pixel = (page.start+index)//len(page.spec.attrs)+1
            status = "Absente" if not route.after and not route.before else LABELS[route.kind]
            cells = (pixel, route.fixture, route.attr, 8*route.width, route.output,
                     route.before.location() if route.before else "—", route.after.location() if route.after else "—",
                     status, route.others if route.others < 100000 else "99 999+")
            tags = ("removed",) if route.kind == "removed" else ("clip",) if route.others else ()
            self.rows.insert("", "end", iid=str(index), values=cells, tags=tags)
        n = sum(bool(route.others) for route in page.rows)
        self.notice.configure(text=f"Autres sources sur {n} / {len(page.rows)} lignes de cette page.",
                              fg=GOLD if n else DIM)
        self.rows.selection_set("0")
        self.describe()
        if not page.changes:
            self.say("Aucune modification à appliquer. Les absences comptent comme inchangées lors d’un retrait.")
        else:
            self.say("Vérifier les adresses et les autres sources. L’application couvre toutes les pages.", GOLD)
        self.controls()

    def describe(self, _=None):
        if self.closed or not self.page or not self.rows.selection():
            return
        route = self.page.rows[int(self.rows.selection()[0])]
        other = f"{route.others} "+("autre source" if route.others <= 1 else "autres sources")
        self.before.configure(text="Avant    "+(route.before.text() if route.before else "Aucune route"))
        self.after.configure(text="Après    "+(route.after.text() if route.after else "Aucune route")+f"    ·    {other}")

    def signal(self):
        if not self.idle():
            return
        self.reset()
        try:
            self.request("SIGNAL", self.signal_spec())
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def display_signal(self, status):
        self.pending = None
        self.status = status
        self.latest = status.revision
        self.plan_panel.pack_forget()
        self.signal_panel.pack(fill="both", expand=True)
        self.badge.configure(text=f"Mesure ponctuelle    ·    Révision {status.revision}", fg=GOLD)
        self.summary.configure(text=(f"{caption(status.spec)}    ·    Sélection directe    ·    "
                                    f"{plural(status.fixtures, 'projecteur')}    ·    {'+'.join(status.spec.attrs)}"
                                    f"    ·    {plural(status.total, 'emplacement')}"))
        for name, field in self.counts.items():
            field.configure(text=str(getattr(status, name)))
        if status.clock:
            self.say("Horodatage incohérent. Vérifier l’horloge et relire le signal avant toute intervention.", ERROR)
        elif status.ticket:
            self.say("Seules les routes perdues peuvent être réarmées. Un nouveau paquet pourra modifier le direct.", GOLD)
        else:
            self.say("Aucune route perdue à réarmer. Les absences sont ignorées.", LIVE)
        self.signal_clock()
        self.controls()

    def can_reset(self):
        return (self.status and self.status.ticket and self.signal_deadline is not None
                and time.monotonic() < self.signal_deadline and self.latest == self.status.revision)

    def signal_clock(self):
        if not self.status or self.signal_deadline is None or self.pending:
            return
        left = ceil(self.signal_deadline - time.monotonic())
        if left <= 0:
            self.review = self.signal_deadline = None
            self.countdown.configure(text="Mesure expirée   ·   Relire le signal pour actualiser les compteurs.", fg=GOLD)
            self.say("Mesure conservée à titre indicatif. Aucun réarmement envoyé.", GOLD)
            self.controls()
            return
        if self.status.clock:
            text, color = "Réarmement bloqué   ·   Vérifier l’horloge", ERROR
        elif self.status.lost:
            text = "1 route perdue" if self.status.lost == 1 else f"{self.status.lost} routes perdues"
            text += f"   ·   Confirmer sous {left} s" if self.review else f"   ·   Mesure valable encore {left} s"
            color = GOLD
        else:
            text, color = "Aucune perte   ·   Lecture à la demande", LIVE
        if self.countdown["text"] != text:
            self.countdown.configure(text=text, fg=color)

    def prepare_reset(self):
        if not self.idle() or not self.status or self.invalidate_old():
            return
        self.signal_clock()
        if not self.can_reset():
            return
        status = self.status
        try:
            if self.signal_spec() != status.spec:
                raise ValueError("Source ou attributs modifiés.")
        except ValueError as exc:
            self.fail(str(exc))
            return
        self.review = ResetReview(status, self.signal_deadline)
        self.signal_clock()
        if self.review is None:
            return
        self.say(f"{caption(status.spec)}   ·   Sélection directe de {plural(status.fixtures, 'projecteur')}   ·   "
                 f"{'+'.join(status.spec.attrs)}. Réarmer {plural(status.lost, 'route')} après perte ? "
                 "Le prochain paquet pourra modifier la sortie.", GOLD)
        self.controls()

    def request(self, kind, spec, start=0):
        tag = next(TAGS)
        body = spec.body()
        if not self.connected():
            self.fail("Moteur déconnecté.")
            return
        if self.invalidate_old():
            return
        now = time.monotonic()
        if kind == "SIGNAL":
            self.signal_deadline = now + SIGNAL_TTL
        elif kind == "RESET":
            if (self.pending or not isinstance(self.review, ResetReview) or not self.can_reset()
                    or now >= self.review.deadline or self.review.status != self.status
                    or self.review.deadline != self.signal_deadline or spec != self.status.spec
                    or self.signal_spec() != spec):
                self.cancel()
                return
            self.review = None
        request = self.pending = Request(kind, tag, now+TIMEOUT, spec, start)
        self.controls()
        if kind == "SIGNAL":
            self.say("Comptage des états pour la source et les attributs choisis…", GOLD)
            command = f"PIXELSIGNAL {tag} {body}"
        elif kind == "RESET":
            self.countdown.configure(text="Réarmement demandé   ·   En attente de l’accusé", fg=GOLD)
            self.say("Ordre envoyé. Attendre le résultat sans le renvoyer.", GOLD)
            command = f"PIXELRESET {self.status.revision} {self.status.ticket} {tag} {body}"
        elif kind == "WRITE":
            self.say("Édition envoyée. Attendre le résultat sans renvoyer l’ordre.", GOLD)
            command = f"PIXELEDIT {self.first.revision} {tag} {body}"
        else:
            note = {"VERIFY": "Validation de la sélection et des adresses…",
                    "AFTER": "Édition confirmée. Vérification du résultat…"}
            self.say(note.get(kind, "Lecture des routes de la sélection directe…"), GOLD)
            command = f"PIXELPLAN {start} {tag} {body}"

        if self.desk.dispatch(command) is False and self.pending is request:
            self.fail("Transmission interrompue.")

    def read(self, _=None):
        if not self.idle():
            return
        self.reset()
        try:
            self.request("READ", self.spec())
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def go(self, _=None):
        if not self.idle() or not self.page:
            return
        try:
            self.jump(integer(self.page_num.get(), "Page", 1, self.page.pages))
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def turn(self, step):
        if self.page:
            self.jump(self.page.start//PAGE+1+step)

    def jump(self, number):
        if self.idle() and self.first and type(number) is int and 1 <= number <= self.first.pages:
            self.request("PAGE", self.first.spec, (number-1)*PAGE)

    def prepare(self):
        if not self.idle() or not self.first or not self.on_page() or not self.first.changes:
            return
        if self.invalidate_old():
            return
        if self.first.revision == MAX:
            self.fail("Révision hors limites.")
            return
        self.review = Review(self.first, self.page, time.monotonic()+REVIEW)
        self.say(confirm_text(self.first), GOLD)
        self.controls()

    def valid_review(self):
        return (self.review and self.connected() and time.monotonic() < self.review.deadline
                and self.review.first == self.first and self.review.page == self.page
                and self.latest == self.first.revision and self.on_page() and self.spec() == self.first.spec)

    def confirm(self):
        if self.closed or not self.review or self.pending:
            return
        try:
            if isinstance(self.review, ResetReview):
                self.request("RESET", self.review.status.spec)
                return
            if not self.valid_review():
                self.cancel()
                return
            self.review = self.review._replace(checking=True)
            self.request("VERIFY", self.first.spec)
        except ValueError as exc:
            self.fail(str(exc))

    def cancel(self, _=None):
        if self.closed:
            return
        if (self.status and not self.pending) or (self.pending and self.pending.kind == "SIGNAL"):
            self.reset()
            self.say("Mesure du signal fermée. Aucun réarmement envoyé.", GOLD)
            return
        if not self.review and not (self.pending and self.pending.kind in ("READ", "PAGE")):
            return
        self.review = self.pending = None
        self.put(self.page_num, self.page.start//PAGE+1 if self.page else 1)
        self.say("Opération annulée. Aucune route modifiée.", GOLD)
        self.controls()

    def fail(self, reason):
        if self.pending and self.pending.kind == "RESET":
            reason = "Réarmement incertain. "+reason+" Relire le signal sans renvoyer l’ordre."
        elif self.status or self.pending and self.pending.kind == "SIGNAL":
            reason += " Relire le signal."
        elif self.pending and self.pending.kind == "WRITE":
            reason = "Résultat incertain. "+reason+" Vérifier sans renvoyer l’ordre."
        elif self.pending and self.pending.kind == "AFTER":
            reason = "Édition confirmée. "+reason+" Relire sans renvoyer l’ordre."
        else:
            reason += " Refaire l’aperçu."
        self.reset()
        self.say(reason, ERROR)

    def accept(self, req, fields):
        if req.kind == "SIGNAL":
            status = parse_signal(fields, req.spec)
            if (self.signal_spec() != status.spec or status.revision < self.minimum_revision()
                    or self.signal_deadline is None or time.monotonic() >= self.signal_deadline):
                raise ValueError("Réglages ou mesure du signal périmés.")
            self.display_signal(status)
            return
        if req.kind == "RESET":
            status = self.status
            if (not status or status.spec != req.spec
                    or fields != [f"count={status.lost}", f"revision={status.revision}"]):
                raise ValueError("Accusé de réarmement incohérent.")
            self.reset()
            self.say(f"{caption(status.spec)}   ·   Réarmement confirmé pour {plural(status.lost, 'route')}. "
                     "Relire le signal pour connaître l’état actuel.", LIVE)
            return
        if req.kind == "WRITE":
            revision = self.first.revision+1
            if fields != [f"revision={revision}"]:
                raise ValueError("Accusé de réception incohérent.")
            self.latest = revision
            self.request("AFTER", req.spec)
            return
        page = parse_plan(fields, req.spec, req.start)
        if self.spec() != page.spec or page.revision < self.minimum_revision():
            raise ValueError("Réglages ou révision périmés.")
        if req.kind == "VERIFY":
            if (not self.valid_review() or not self.review.checking
                    or self.cache.get(page.start) != page):
                raise ValueError("Sélection, adresses ou état du projet modifiés.")
            if not page.start and self.page.start:
                self.request("VERIFY", page.spec, self.page.start)
            else:
                self.review = None
                self.request("WRITE", page.spec)
            return
        if req.kind == "PAGE":
            if page.start in self.cache:
                if self.cache[page.start] != page:
                    raise ValueError("La page a changé depuis sa première lecture.")
            else:
                check_pages([*self.cache.values(), page])
        elif req.kind == "AFTER":
            check_applied(self.first, page)
            self.cache.clear()
        if page.start == 0:
            self.first = page
        self.cache[page.start] = page
        self.pending = None
        self.display(page)
        if req.kind == "AFTER":
            self.say("Routage confirmé et relu. Utiliser Signal… pour contrôler les arrivées.", LIVE)

    def external(self, message, verb):
        if verb in REPLACEMENTS:
            self.reset(True)
            self.say("Spectacle remplacé. Vérifier la sélection et saisir à nouveau la source.", GOLD)
            return
        if self.pending and self.pending.kind == "WRITE":
            return
        if verb.startswith("page=") or verb == "PIXELEDIT":
            revision = re.search(r"\brevision=([0-9]{1,20})\b", message)
            if revision and self.latest is not None and int(revision[1]) <= self.latest:
                return
            if revision:
                self.latest = int(revision[1])
            elif verb != "PIXELEDIT":
                return
        elif verb in ("REARM", "ROUTEREARM") and (self.status or self.pending and self.pending.kind == "SIGNAL"):
            self.fail("Réarmement dans une autre vue.")
            return
        elif not edited(message.split()):
            return
        initial_read = self.pending and self.pending.kind in ("READ", "SIGNAL") and verb.startswith("page=")
        if self.first or self.status or self.pending and not initial_read:
            self.fail("Le spectacle a changé.")

    def receive(self, message):
        head = message.split(" ", 3)
        if len(head) < 2 or head[0] not in ("OK", "ERR"):
            return False
        ok, verb = head[0] == "OK", head[1]
        if self.closed:
            return verb in SIGNAL_VERBS.values()
        own = verb == "PIXELPLAN" or verb in SIGNAL_VERBS.values()
        if not self.connected():
            return own
        req = self.pending
        try:
            if own or verb == "PIXELEDIT":
                if (not req or head[2:3] != [f"#{req.tag}"]
                        or verb != SIGNAL_VERBS.get(req.kind, "PIXELEDIT" if req.kind == "WRITE" else "PIXELPLAN")):
                    if ok and not own:
                        self.external(message, verb)
                    # Le moteur consomme son ticket avant de valider le nouvel ordre,
                    # y compris si cette autre inspection ou tentative est refusée.
                    elif verb in SIGNAL_VERBS.values() and self.status and not req:
                        self.fail("Une autre opération sur le signal a été reçue.")
                    return own
                if len(message) > 8192 or time.monotonic() >= req.deadline:
                    raise ValueError("Réponse trop longue ou tardive.")
                if not ok:
                    reason = message_text(head[3])[:130] if len(head) == 4 else "Commande refusée."
                    if req.kind in ("WRITE", "RESET") and "commande appliquée" not in reason:
                        self.pending = None
                        reason = "Refus du moteur. "+reason
                    raise ValueError(reason)
                if not message.isascii() or not message.isprintable() or len(head) != 4:
                    raise ValueError("Réponse du moteur illisible.")
                self.accept(req, head[3].split(" "))
            elif not ok and "commande appliquée" in message:
                self.fail("Commande appliquée mais sauvegarde automatique suspendue.")
            elif ok:
                self.external(message, verb)
        except ValueError as exc:
            self.fail(str(exc))
        return own

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        proc = self.desk.proc
        if proc is not None and proc.poll() is not None:
            proc = None
        if proc is not self.process:
            uncertain = self.pending and self.pending.kind in ("WRITE", "RESET")
            self.process = proc
            self.reset(True)
            if proc is not None and uncertain:
                self.say("Moteur remplacé. Résultat incertain. Relire les routes sans renvoyer l’ordre.", ERROR)
            elif proc is not None:
                self.say("Choisir la source et les attributs. L’aperçu utilise la sélection du programmeur direct.")
        if not proc:
            self.say("Moteur déconnecté. Après reconnexion, vérifier les routes sans renvoyer l’ordre.", ERROR)
        elif self.pending and time.monotonic() >= self.pending.deadline:
            self.fail("Réponse non reçue.")
        elif not self.invalidate_old():
            if self.status:
                self.signal_clock()
            elif self.review and time.monotonic() >= self.review.deadline:
                self.cancel()
        if not self.closed:
            self.timer = self.win.after(175, self.tick)

    def hidden(self, event):
        if event.widget == self.win:
            self.cancel()

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.pending = self.first = self.page = self.review = self.process = None
        self.status = self.signal_deadline = None
        self.cache.clear()
        self.source.set("")
        if getattr(self.desk, "pixel_routes", None) is self:
            self.desk.pixel_routes = None
        if destroy:
            self.win.destroy()
