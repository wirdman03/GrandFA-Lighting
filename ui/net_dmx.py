"""Configuration locale Art-Net et sACN. Les vérifications Python restent hors réseau."""
from ipaddress import IPv4Address, IPv4Network
from itertools import count
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _caption,
                           _field, _label, _row, number, watch_write, desktop_metrics)
    from .routes import source_id
else:
    from gridview import (BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _caption,
                          _field, _label, _row, number, watch_write, desktop_metrics)
    from routes import source_id


DIRECTIONS = {"IN": "Entrée", "OUT": "Sortie"}
PROTOCOLS = {"ARTNET": "Art-Net", "SACN": "sACN", "SACNMC": "sACN multicast"}
SACN = {"SACN", "SACNMC"}
OLA_TARGET = ("127.0.0.1", 6454)
HOLD_NOTICE = "Après l’arrêt réseau, le dernier niveau peut persister. Noir non garanti."
GROUP_PORT = 5568
GROUP_PEER = "Par univers"
DISCOVERY_TARGET = "239.255.250.214:5568"
DISCOVERY_STATES = {"OFF": "Désactivées", "WAIT": "En attente", "LIVE": "Actives",
                    "LATE": "En retard", "FAULT": "En défaut"}
GROUP_STATES = {"READY": "Prêt", "WAIT": "Attente", "LIVE": "Actif",
                "LOST": "Perdu", "END": "Terminé", "FAULT": "Défaut"}
STATES = {"READY": "Prête", "ARMED": "Armée", "FAULT": "Défaut"}
FAULTS = {"IO": "Erreur d’entrée ou de sortie", "STALL": "Circulation interrompue"}
REPLACEMENTS = {"LOAD", "RESTORE", "RESUME", "RECOVER", "STANDBY"}
MAX = 2**64-1
TAGS = count(time.monotonic_ns())
POLL = .5
FORM = ("slot", "direction", "protocol", "local", "prefix", "local_port", "peer",
        "peer_port", "first", "last", "source", "priority")


def code(labels, raw):
    for key, label in labels.items():
        if label == raw:
            return key
    raise ValueError("Choisir le sens et le protocole dans les listes.")


def cid(raw):
    return source_id("SACN", raw)


def ipv4(raw, title):
    try:
        value = IPv4Address(raw)
    except ValueError:
        raise ValueError(f"{title} en IPv4 décimale, sans nom de machine.") from None
    if value.packed[0] == 0 or value.packed[0] >= 224:
        raise ValueError(f"{title} hors de la plage unicast.")
    return value


def group_address(universe):
    if not 1 <= universe <= 63999:
        raise ValueError("Univers sACN attendu entre 1 et 63 999.")
    return f"239.255.{universe//256}.{universe%256}"


class Spec(NamedTuple):
    slot: int
    direction: str
    protocol: str
    local: str
    prefix: int
    local_port: int
    peer: str
    peer_port: int
    first: int
    last: int
    source: str
    priority: str

    @property
    def local_socket(self):
        return f"{self.local}:{self.local_port}"

    @property
    def remote_socket(self):
        if self.multicast and self.direction == "OUT":
            return "GROUP"
        return f"{self.peer}:{self.peer_port}"

    @property
    def possible_ola(self):
        # Seule la destination est connue. Aucun service n’est sondé.
        return (self.direction == "OUT" and self.protocol == "ARTNET"
                and (self.peer, self.peer_port) == OLA_TARGET)

    @property
    def multicast(self):
        return self.protocol == "SACNMC"

    @property
    def sacn_out(self):
        return self.protocol in SACN and self.direction == "OUT"

    @property
    def groups(self):
        first = group_address(self.first)
        end = f" à {group_address(self.last)}" if self.last != self.first else ""
        return first+end+f":{GROUP_PORT}"

    @property
    def universes(self):
        return self.last-self.first+1

    @property
    def span(self):
        return f"U{self.first}" + (f"–{self.last}" if self.first != self.last else "")

    @property
    def path(self):
        start, end = self.local_socket, self.remote_socket
        if self.direction == "IN":
            start, end = end, start
        elif self.multicast:
            end = self.groups
        return f"{start}  →  {end}"

    @property
    def label(self):
        return f"{DIRECTIONS[self.direction]} {self.slot}   ·   {PROTOCOLS[self.protocol]}   ·   {self.span}"

    def wire(self):
        return (f"{self.slot} {self.direction} {self.protocol} {self.local}/{self.prefix}:{self.local_port} "
                f"{self.remote_socket} {self.first} {self.last} {self.source} {self.priority}")

    def as_form(self):
        values = dict(zip(FORM, map(str, self)))
        values["direction"] = DIRECTIONS[self.direction]
        values["protocol"] = PROTOCOLS[self.protocol]
        if self.multicast and self.direction == "OUT":
            values["peer"] = GROUP_PEER
        for key in ("source", "priority"):
            if values[key] == "-":
                values[key] = ""
        return values


def local_address(local, prefix, lport):
    address = ipv4(local, "Adresse locale")
    prefix = number(prefix, "Préfixe", 1, 30)
    lport = number(lport, "Port local", 1, 65535)
    subnet = IPv4Network((address, prefix), strict=False)
    if address in (subnet.network_address, subnet.broadcast_address):
        raise ValueError("Les adresses de réseau et de diffusion sont interdites.")
    return address, subnet, prefix, lport


def pair_addresses(local, prefix, lport, peer, pport):
    address, subnet, prefix, lport = local_address(local, prefix, lport)
    target = ipv4(peer, "Adresse distante")
    pport = number(pport, "Port distant", 1, 65535)
    if target not in subnet or address.is_loopback != target.is_loopback:
        raise ValueError("Les deux adresses doivent appartenir au même sous-réseau local.")
    if target in (subnet.network_address, subnet.broadcast_address):
        raise ValueError("Les adresses de réseau et de diffusion sont interdites.")
    if address == target and (not address.is_loopback or lport == pport):
        raise ValueError("Le pair distant doit être distinct du poste local.")
    return prefix, lport, pport


def checked_spec(values, identity):
    slot, direction, protocol, local, prefix, lport, peer, pport, first, last, source, priority = values
    slot = number(slot, "Ligne", 1, 16)
    if direction not in DIRECTIONS or protocol not in PROTOCOLS:
        raise ValueError("Sens ou protocole réseau absent.")
    if protocol == "SACNMC" and direction == "OUT":
        if peer != "GROUP" or pport not in ("", str(GROUP_PORT)):
            raise ValueError("Les destinations multicast sont calculées à partir des univers.")
        _, _, prefix, lport = local_address(local, prefix, lport)
        pport = GROUP_PORT
    else:
        prefix, lport, pport = pair_addresses(local, prefix, lport, peer, pport)
        if protocol == "SACNMC" and lport != GROUP_PORT:
            raise ValueError("Port local 5568 obligatoire pour une entrée sACN multicast.")
        if protocol == "SACNMC" and pport == GROUP_PORT and IPv4Address(peer).is_loopback:
            raise ValueError("Le port 5568 en boucle locale est réservé à la réception multicast.")
    limit = 63999 if direction == "IN" and protocol in SACN else 32768
    first = number(first, "Premier univers", 1, limit)
    last = number(last, "Dernier univers", first, min(first+15, limit))
    if protocol in SACN:
        if not identity:
            raise ValueError("Définir le CID local dans l’onglet Identité sACN.")
        identity = cid(identity)
    if direction == "IN":
        if protocol == "ARTNET":
            ident, delimiter, port = source.partition(":")
            host = number(ident, "Source Art-Net", 1, 65535)
            physical = number(port, "Port physique", 0, 255) if delimiter else 0
            source = f"{host}:{physical}"
        else:
            source = cid(source)
            if source == identity:
                raise ValueError("Le CID de l’émetteur ne peut pas être celui du poste.")
    elif source != "-":
        raise ValueError("Une sortie ne doit pas déclarer de source distante.")
    if protocol in SACN and direction == "OUT":
        priority = str(number(priority, "Priorité sACN", 0, 200))
    elif priority != "-":
        raise ValueError("La priorité est réservée aux sorties sACN.")
    return Spec(slot, direction, protocol, local, prefix, lport, peer, pport, first, last, source, priority)


def form_spec(form, identity):
    data = form.copy()
    data["direction"] = code(DIRECTIONS, data["direction"])
    data["protocol"] = code(PROTOCOLS, data["protocol"])
    if data["direction"] == "OUT":
        data["source"] = "-"
        if data["protocol"] == "SACNMC" and data["peer"] == GROUP_PEER:
            data["peer"] = "GROUP"
    if data["direction"] != "OUT" or data["protocol"] not in SACN:
        data["priority"] = "-"
    return checked_spec(tuple(data[key] for key in FORM), identity)


def conflicts(left, right):
    """Une ligne correspond à un chemin. Aucun paquet n’est nécessaire pour le comparer."""
    if left.local == right.local and left.prefix != right.prefix:
        return "préfixes différents sur la même adresse locale"
    same_local = left.local_socket == right.local_socket
    receive_left = left.multicast and left.direction == "IN"
    receive_right = right.multicast and right.direction == "IN"
    for receiver, other in ((receive_left, right), (receive_right, left)):
        if (receiver and other.peer != "GROUP" and other.peer_port == GROUP_PORT
                and IPv4Address(other.peer).is_loopback):
            return "le port 5568 en boucle locale est réservé à la réception multicast"
    if receive_left and right.local_port == GROUP_PORT or receive_right and left.local_port == GROUP_PORT:
        if not (same_local and receive_left and receive_right):
            return "port 5568 réservé à la réception multicast sur une seule interface"
    elif same_local and left.multicast != right.multicast:
        return "séparer les ports locaux multicast et unicast"
    if (left.local_socket == right.remote_socket or left.remote_socket == right.local_socket
            or left.local == right.peer and not IPv4Address(left.local).is_loopback
            or left.peer == right.local and not IPv4Address(left.peer).is_loopback):
        return "un point local est aussi utilisé comme pair distant"
    same_peer = left.remote_socket == right.remote_socket
    same_protocol = left.protocol == right.protocol or left.protocol in SACN and right.protocol in SACN
    if (same_local or same_peer) and not same_protocol:
        return "protocoles différents sur une même adresse et un même port"
    if left.first > right.last or right.first > left.last:
        return ""
    if left.direction != right.direction:
        return "recouvrement entre une entrée et une sortie"
    if left.direction == "OUT":
        if same_protocol and (left.multicast or right.multicast):
            return "univers sACN déjà émis avec une destination multicast"
        return "double envoi des mêmes univers vers ce pair" if same_peer else ""
    if not same_protocol:
        return ""
    if left.source.split(":")[0] == right.source.split(":")[0]:
        return "univers déjà affectés à cette source"
    if (left.protocol == "ARTNET" and same_local and same_peer
            and left.source.split(":")[-1] == right.source.split(":")[-1]):
        return "un même paquet pourrait alimenter deux entrées"
    return ""


def layout(specs):
    seen = {}
    total = 0
    for spec in specs:
        if spec.slot in seen:
            raise ValueError("Numéro de ligne réseau répété.")
        total += spec.universes
        if total > 128:
            raise ValueError("Limite de 128 univers cumulés, destinations multiples comprises.")
        for other in seen.values():
            reason = conflicts(spec, other)
            if reason:
                raise ValueError(f"Conflit des lignes {other.slot} et {spec.slot}. {reason.capitalize()}.")
        seen[spec.slot] = spec
    return total


class Counts(NamedTuple):
    received: int
    sent: int
    applied: int
    refused: int
    invalid: int
    foreign: int
    stale: int
    lost: int
    dropped: int
    errors: int
    terminated: int

    @property
    def alerts(self):
        return sum(self[3:10])


class Flow(NamedTuple):
    spec: Spec
    generation: int
    state: str
    age: int | None
    counts: Counts
    fault: str

    @property
    def identity(self):
        return self.spec, self.generation, self.state

    @property
    def packets(self):
        return self.counts.received if self.spec.direction == "IN" else self.counts.sent


class Snapshot(NamedTuple):
    revision: int
    cid: str
    slots: dict
    total: int

    def covering(self, universe):
        return tuple(f for f in self.slots.values() if f.spec.first <= universe <= f.spec.last)

    @property
    def outputs(self):
        return tuple(flow for _, flow in sorted(self.slots.items())
                     if flow.spec.sacn_out and flow.state != "READY")

    @property
    def context(self):
        return (self.revision, self.cid, tuple(flow.identity for _, flow in sorted(self.slots.items())))


def take(raw, name):
    if not raw.startswith(name+"="):
        raise ValueError(f"Champ {name} absent du relevé réseau.")
    return raw[len(name)+1:]


def parse_flow(raw, identity):
    values = raw.split("@")
    if len(values) != 24:
        raise ValueError("Ligne réseau incomplète.")
    slot, direction, protocol, local, peer, first, last, source, priority = values[:9]
    base, slash, port = local.partition("/")
    prefix, colon, lport = port.partition(":")
    target, separator, pport = peer.partition(":")
    multicast_target = protocol == "SACNMC" and direction == "OUT"
    if (not slash or not colon or (peer != "GROUP" if multicast_target else not separator)):
        raise ValueError("Adresse de liaison incomplète.")
    spec = checked_spec((slot, direction, protocol, base, prefix, lport, target, pport,
                         first, last, source, priority), identity)
    generation = number(values[9], "Génération", 0, MAX)
    state, age, fault = values[10], values[11], values[-1]
    if state not in STATES or (state != "READY" and not generation):
        raise ValueError("État ou génération incompatible.")
    if (fault not in FAULTS if state == "FAULT" else fault != "-"):
        raise ValueError("Défaut réseau incohérent.")
    counts = Counts(*(number(raw, "Compteur", 0, MAX) for raw in values[12:-1]))
    return Flow(spec, generation, state, None if age == "-" else number(age, "Âge", 0, MAX), counts, fault)


def parse_status(parts):
    if len(parts) != 3:
        raise ValueError("Relevé réseau incomplet.")
    revision = number(take(parts[0], "revision"), "Révision", 0, MAX)
    raw = take(parts[1], "cid")
    identity = "" if raw == "-" else cid(raw)
    rows = take(parts[2], "slots")
    records = [] if rows == "-" else rows.split(",")
    if len(records) > 16:
        raise ValueError("Limite de 16 lignes réseau dépassée.")
    flows = [parse_flow(row, identity) for row in records]
    if any(f.generation > revision for f in flows):
        raise ValueError("Génération plus récente que la révision.")
    total = layout(f.spec for f in flows)
    return Snapshot(revision, identity, {f.spec.slot: f for f in flows}, total)


class Group(NamedTuple):
    slot: int
    universe: int
    address: str
    generation: int
    state: str
    age: int | None
    priority: int | None
    sequence: int | None
    packets: int
    lost: int
    ended: int


def parse_groups(parts, view):
    """Exiger toutes les lignes de la même révision et de chaque activation."""
    if len(parts) != 2 or take(parts[0], "revision") != str(view.revision):
        raise ValueError("Révision des groupes différente de celle des lignes. Actualiser le réseau.")
    raw = take(parts[1], "groups")
    rows = [] if raw == "-" else raw.split(",")
    expected = [(flow, u) for _, flow in sorted(view.slots.items()) if flow.spec.multicast
                for u in range(flow.spec.first, flow.spec.last+1)]
    if len(rows) != len(expected) or len(rows) > 128:
        raise ValueError("Nombre de groupes incohérent.")
    result = []
    for data, (flow, universe) in zip(rows, expected):
        record = data.split("@")
        address = f"{group_address(universe)}:{GROUP_PORT}"
        slot = flow.spec.slot
        if (len(record) != 11 or record[:4] != [str(slot), str(universe), address, str(flow.generation)]):
            raise ValueError("Ligne, groupe, ordre ou génération multicast incohérents.")
        state, age, priority, sequence = record[4:8]
        packets, lost, ended = (number(s, "Compteur multicast", 0, MAX) for s in record[8:])
        if (state not in GROUP_STATES or (flow.state == "READY") != (state == "READY")
                or flow.state == "FAULT" and state != "FAULT"
                or ended > packets or flow.spec.direction == "OUT" and lost):
            raise ValueError("État ou compteurs de groupe incompatibles avec la ligne.")
        if packets:
            age = number(age, "Âge", 0, MAX)
            priority = number(priority, "Priorité sACN", 0, 200)
            sequence = number(sequence, "Numéro de paquet", 0, 255)
            if (not flow.generation or state == "WAIT" or state == "END" and not ended
                    or state == "LIVE" and age >= 2500 or state == "LOST" and age < 2500
                    or flow.spec.direction == "OUT" and str(priority) != flow.spec.priority):
                raise ValueError("Dernier paquet incompatible avec l’état du groupe.")
        else:
            if (lost or state not in ("READY", "WAIT", "FAULT")
                    or (age, priority, sequence) != ("-", "-", "-")):
                raise ValueError("Groupe sans paquet mais avec mesure.")
            age = priority = sequence = None
        result.append(Group(slot, universe, address, flow.generation, state, age, priority,
                            sequence, packets, lost, ended))
    return tuple(result)


class Discovery(NamedTuple):
    revision: int
    state: str
    local: str
    cid: str
    slots: tuple
    age: int | None
    sent: int
    dropped: int
    errors: int
    missed: int
    universes: tuple

    def follows(self, previous):
        # A generation cannot reset its counters or change the advertised
        # list without a successful send. At saturation the latter is unknown.
        if (self.slots != previous.slots or previous.state == "FAULT" and self.state != "FAULT"
                or self.sent < previous.sent or self.dropped < previous.dropped
                or self.errors < previous.errors or self.missed < previous.missed):
            return False
        if self.sent == previous.sent < MAX:
            return self.universes == previous.universes and (
                self.age is None or self.age >= previous.age)
        return True


def ordered_ids(raw, title, high, limit):
    if raw == "-":
        return ()
    fields = raw.split(",", limit)
    if len(fields) > limit:
        raise ValueError(f"{title} trop nombreux dans le relevé.")
    items = tuple(number(field, title, 1, high) for field in fields)
    if (any(a >= b for a, b in zip(items, items[1:]))
            or any(str(value) != field for value, field in zip(items, fields))):
        raise ValueError(f"{title} répétés, hors ordre ou mal écrits.")
    return items


def parse_discovery(parts, view):
    """Les lignes sont actuelles. La dernière annonce peut citer un univers retiré depuis."""
    names = Discovery._fields
    if len(parts) != len(names):
        raise ValueError("Relevé des annonces incomplet.")
    values = [take(raw, name) for raw, name in zip(parts, names)]
    rev, state, local, source, slots, age, sent, dropped, errors, missed, universes = values
    if rev != str(view.revision) or state not in DISCOVERY_STATES:
        raise ValueError("Révision ou état des annonces incohérent. Actualiser les lignes.")
    slots = ordered_ids(slots, "Numéros de ligne", 16, 16)
    universes = ordered_ids(universes, "Univers", 32768, 128)
    age = None if age == "-" else number(age, "Âge de l’annonce", 0, MAX)
    sent, dropped, errors, missed = (number(field, "Compteur d’annonces", 0, MAX)
                                      for field in (sent, dropped, errors, missed))
    if state == "OFF":
        if local != "-" or source != "-" or slots or universes or age is not None or any(
                (sent, dropped, errors, missed)):
            raise ValueError("Une découverte désactivée ne conserve aucun détail.")
    else:
        active = view.outputs
        if (not slots or slots != tuple(flow.spec.slot for flow in active)
                or any(not f.spec.multicast or f.spec.local_socket != local for f in active)
                or not view.cid or source != view.cid):
            raise ValueError("Lignes, CID ou point local différents du relevé des niveaux.")
        if ((age is not None) != bool(sent) or bool(universes) != bool(sent)
                or state == "LIVE" and not sent or state == "LATE" and not (sent or dropped)
                or state != "FAULT" and (errors or all(f.state == "FAULT" for f in active))):
            raise ValueError("État, dernière annonce ou compteurs incompatibles.")
    return Discovery(view.revision, state, local, source, slots, age, sent, dropped, errors,
                     missed, universes)


def rate(current, previous, elapsed):
    if (not previous or current.identity != previous.identity or current.state != "ARMED"
            or current.packets < previous.packets or elapsed < .05):
        return None
    return (current.packets - previous.packets)/elapsed


class Order(NamedTuple):
    verb: str
    line: str
    slot: int
    revision: int
    value: object
    expires: float
    generation: int = 0
    sacn_address: int | None = None

    @property
    def announces(self):
        return self.verb == "ARM" and self.line.endswith(" DISCOVERY")

    @property
    def grouped(self):
        return self.verb == "ARM" and self.line.endswith(" ARTSYNC")


class Pending(NamedTuple):
    verb: str
    tag: int | None
    deadline: float
    passive: bool


class DiscoveryRead(NamedTuple):
    tag: int
    context: tuple
    deadline: float
    purpose: str
    plan: Order | None


def enable(widget, active):
    widget.configure(state="normal" if active else "disabled")


def caption(row, text="", color=DIM, size=13, **kwargs):
    item = _label(row, text, color, size, anchor="w", justify="left", **kwargs)
    item.pack(side="left", padx=(0, 6))
    return item


class PortsDialog:
    """Gestes de confirmation et de reprise communs aux ports UDP du pupitre."""

    def tab(self, title):
        frame = tk.Frame(self.book, bg=PANEL, padx=9, pady=3)
        self.book.add(frame, text=title)
        return frame

    def say(self, message, color=DIM):
        self.notice.configure(text=message, fg=color)

    def values(self):
        return {k: v.get() for k, v in self.form.items()}

    def dirty(self):
        return self.values() != self.initial

    def current(self):
        return self.view.slots.get(self.selected)

    def select(self, _=None):
        if self.closed or self.loading:
            return
        sel = self.table.selection()
        if not sel or int(sel[0]) == self.selected:
            return
        if self.dirty() or self.sending or self.expected:
            if self.current():
                self.table.selection_set(str(self.selected))
            else:
                self.table.selection_remove(*sel)
            self.say("Terminer l’édition de la ligne ou annuler la saisie avant de changer de sélection.", GOLD)
            return
        self.load(int(sel[0]))

    def new(self):
        if self.dirty():
            self.say("Enregistrer la ligne ou annuler la saisie avant de créer une autre ligne.", GOLD)
            return
        self.load(None)
        self.book.select(self.setup)

    def changed(self, *_):
        if self.closed or self.loading:
            return
        if self.stage:
            self.stage = None
            self.say("Confirmation annulée après modification de la sélection ou de la saisie.", GOLD)
        self.controls()

    def prepare(self, verb):
        if (not self.connected() or not self.ready or self.sending or self.expected
                or self.stage and verb != "OFF" or self.pending and not self.pending.passive):
            return
        try:
            plan = self.order(verb, time.monotonic()+10)
        except ValueError as exc:
            self.say(str(exc), ERROR)
            return
        if verb == "OFF" or verb == "CONFIG" and plan.slot not in self.view.slots:
            self.submit(plan)
        else:
            self.stage = plan
            self.checked = False
            self.say("Vérifier les détails ci-dessous avant de confirmer. Échap annule.", GOLD)
            self.query(passive=True)

    def commit(self):
        plan = self.stage
        if not plan or not self.connected() or not self.ready or not self.checked:
            return
        try:
            now = time.monotonic()
            if now >= plan.expires or now-self.last > 2:
                raise ValueError("Confirmation expirée. Relire la ligne et recommencer.")
            if plan != self.order(plan.verb, plan.expires):
                raise ValueError("Le relevé ou la sélection a changé. Aucune demande envoyée.")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), GOLD)
            return
        self.submit(plan)

    def cancel(self, _=None):
        if self.stage:
            self.stage = None
            self.checked = False
            self.controls()
            self.say("Confirmation annulée. Aucun ordre envoyé.")
        return "break"

    def unmap(self, event):
        if event.widget is self.win and not self.closed:
            self.cancel()

    def send(self, verb, line, tag, passive):
        self.pending = Pending(verb, tag, time.monotonic()+4, passive)
        self.controls()
        self.desk.dispatch(line)

    def read(self):
        if self.connected() and not self.sending and not self.expected:
            self.cancel()
            self.query()

    def live_process(self):
        # The monitor can report a lost connection while the engine lives on.
        if getattr(self.desk, "lost", False):
            return None
        process = self.desk.proc
        return process if process is not None and process.poll() is None else None

    def connected(self):
        if self.closed or self.desk.closing:
            return False
        process = self.live_process()
        if process is self.process:
            return process is not None
        self.process = process
        self.reset()
        if process is None:
            self.say("Liaison au moteur perdue. L’arrêt des flux ne peut pas être confirmé.", ERROR)
        else:
            self.say("Consultation du moteur uniquement. Aucune recherche d’appareil ni activation automatique.")
            self.query()
        return False

    def tick(self):
        self.timer = None
        if self.closed or self.desk.closing:
            return
        if self.connected():
            now = time.monotonic()
            if self.stage:
                if now >= self.stage.expires:
                    self.cancel()
                    self.say("Confirmation expirée. Aucun ordre envoyé.", GOLD)
                else:
                    self.display_action()
            if self.pending and now >= self.pending.deadline:
                self.fail("Réponse absente. Vérifier les flux puis actualiser. Aucun ordre ne sera répété.")
            elif (not self.pending and self.ready and now >= self.next_poll and
                  (self.stage or any(f.state != "READY" for f in self.view.slots.values()))):
                self.query(passive=True)
        if not self.closed:
            self.timer = self.win.after(125, self.tick)

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)


def _review_font(widget, text, width):
    """Measure the actual platform font before showing three unwrapped lines."""
    lines = text.splitlines()
    if len(lines) > 3:
        return None
    fixed = widget.tk.call("font", "actual", "TkFixedFont", "-family")
    for size in (-13, -12, -11):
        for family in (fixed, "Courier", "Helvetica"):
            font = (family, size, "bold")
            if all(int(widget.tk.call("font", "measure", font, row)) <= width for row in lines):
                return font
    return None


class NetDmx(PortsDialog):
    def __init__(self, desk):
        self.desk = desk
        desktop_metrics(desk.root)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=4)
        self.win.title("GrandFA   /   DMX réseau")
        self.win.geometry(f"{max(920, min(1010, self.win.winfo_screenwidth()-40))}x"
                          f"{max(602, min(676, self.win.winfo_screenheight()-92))}")
        self.win.minsize(920, 602)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Unmap>", self.unmap)
        self.closed = self.ready = self.loading = self.checked = False
        self.process = self.pending = self.timer = None
        self.stage = self.sending = self.expected = None
        self.contact = None
        self.selected = self.original = None
        self.view = Snapshot(0, "", {}, 0)
        self.rates = {}
        self.last = self.next_poll = 0
        self.form = {key: tk.StringVar(self.win) for key in FORM}
        self.identity = tk.StringVar(self.win)
        self.universe = tk.StringVar(self.win)
        self.follow_groups = tk.BooleanVar(self.win)
        self.group_pending = None
        self.group_next = 0
        self.groups = ()
        self.announce = tk.BooleanVar(self.win, value=False)
        self.discovery = self.discovery_pending = self.approval = None
        self.form_mode = (False, False)
        self.ola = None
        self.initial = {}
        self.build()
        self.load(None)
        for variable in (*self.form.values(), self.identity):
            watch_write(self.win, variable, self.changed)
        watch_write(self.win, self.universe, self.analyze)
        self.tick()

    def build(self):
        head = _row(self.win, 1)
        caption(head, "DMX RÉSEAU", LIVE, 16)
        self.status = caption(head, "État en attente", GOLD)
        self.halt = tk.Label(head, text="TOUT COUPER", bg=ERROR, fg=BG, font=("Helvetica", 13, "bold"),
                             padx=12, pady=5, cursor="hand2", takefocus=True, highlightthickness=2,
                             highlightbackground=ERROR, highlightcolor=INK)
        self.halt.pack(side="right", padx=3)
        for sequence in ("<Button-1>", "<Return>", "<space>"):
            self.halt.bind(sequence, self.emergency)
        self.refresh = _button(head, "Actualiser", self.read)
        self.refresh.pack_configure(side="right", padx=6)
        if callable(getattr(self.desk, "open_usb_link", None)):
            _button(head, "USB DMX", self.desk.open_usb_link).pack_configure(side="right", padx=2)
        self.tally = caption(head, "", INK, 12)
        caption(_row(self.win, 0), "Tout couper arrête les flux réseau et retire les lignes et le CID."
                " Fermer laisse les flux actifs. Noir non garanti.", GOLD, -13)

        foot = tk.Frame(self.win, bg=PANEL, padx=8, pady=2)
        foot.pack(fill="x", side="bottom", pady=(2, 0))
        actions = tk.Frame(foot, bg=PANEL)
        actions.pack(side="right")
        self.confirm = _button(actions, "Confirmer", self.commit)
        self.abort = _button(actions, "Annuler", self.cancel)
        self.question = caption(foot, "", INK, 12, height=3, wraplength=615)
        self.question_font = self.question.cget("font")
        notice = tk.Frame(self.win, bg=BG)
        notice.pack(side="bottom", fill="x")
        self.announcement = ttk.Checkbutton(notice, text="Annoncer les univers",
                                            variable=self.announce, command=self.choose_announcement)
        self.notice = _label(notice, "", DIM, 12, width=1, height=2, anchor="w", justify="left", wraplength=880)
        self.notice.pack(side="left", fill="x", expand=True)

        holder = tk.Frame(self.win, bg=PANEL)
        holder.pack(fill="both", expand=True, pady=(5, 0))
        columns = (("Nº", 45), ("Sens", 72), ("Protocole", 132), ("Univers", 115), ("État", 79),
                   ("Âge ms", 75), ("Reçus", 86), ("Émis", 86), ("Appliqués", 88), ("Alertes", 70))
        ttk.Style(self.win).configure("NetDmx.Treeview", rowheight=22, font=("Helvetica", 12))
        self.table = ttk.Treeview(holder, columns=[name for name, _ in columns], height=5, show="headings",
                                  selectmode="browse", style="NetDmx.Treeview")
        for name, width in columns:
            self.table.heading(name, text=name)
            self.table.column(name, anchor="center", minwidth=36, width=width)
        self.table.tag_configure("alarm", foreground="#ffacac", background="#4e272c")
        self.table.tag_configure("warning", foreground="#ffce85", background="#42311d")
        scroll = ttk.Scrollbar(holder, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(expand=True, fill="both")
        self.table.bind("<<TreeviewSelect>>", self.select)

        edit = _row(self.win)
        self.new_button = _button(edit, "Nouvelle ligne", self.new)
        self.undo_button = _button(edit, "Annuler la saisie", self.discard)
        self.arm = _button(edit, "Préparer l’armement…", lambda: self.prepare("ARM"))
        self.off = _button(edit, "Couper la ligne", lambda: self.prepare("OFF"))
        for button in (self.confirm, self.off):
            button.bind("<ButtonPress-1>", self.press)
            button.bind("<ButtonRelease-1>", self.release)
            for key in ("<<Invoke>>", "<space>", "<Return>", "<KP_Enter>"):
                if button.bind_class("TButton", key):
                    button.bind(key, self.activate)
        self.drop = _button(edit, "Supprimer…", lambda: self.prepare("DROP"))
        self.dirty_label = caption(edit, "", GOLD, 12)
        self.book = ttk.Notebook(self.win)
        self.book.pack(fill="x", pady=3)
        self.setup = self.tab("Configuration")
        self.diagnostics = self.tab("Flux et univers")
        self.multicast = self.tab("Groupes multicast")
        self.announcements = self.tab("Annonces sACN")
        self.profile = self.tab("Identité sACN")
        self.cadence = self.tab("Cadence")
        self.build_form()
        self.build_diagnostics()
        self.build_groups()
        self.build_announcements()
        self.build_cid()
        if __package__:
            from .net_timing import Timing
        else:
            from net_timing import Timing
        self.timing = Timing(self, self.cadence)
        if __package__:
            from .net_sync import Panel
            from .net_sacn_sync import Panel as SacnPanel
        else:
            from net_sync import Panel
            from net_sacn_sync import Panel as SacnPanel
        self.sync = Panel(self, self.tab("ArtSync"), notice)
        self.sacn_sync = SacnPanel(self, self.tab("Sync sACN"), notice)
        self.submitted_sync = None
        self.book.bind("<<NotebookTabChanged>>", self.tab_changed)

    def open_ola(self, universe=None):
        if self.closed:
            return
        if __package__:
            from .net_ola import Ola
        else:
            from net_ola import Ola
        if self.ola is None:
            self.ola = Ola(self, self.form["first"].get() if universe is None else universe)
        else:
            if universe is not None:
                self.ola.choose(universe)
            self.ola.win.deiconify()
            self.ola.win.lift()
            self.ola.canvas.focus_set()

    def draft_ola(self, candidate):
        """Only populate a new, editable form. Normal review and confirmation still apply."""
        self.draft_network(candidate.as_form(),
                           "Brouillon local. Vérifier les deux côtés avant d’enregistrer. Aucun armement.")

    def draft_network(self, values, message):
        if self.dirty() or self.identity.get() or self.stage or self.sending or self.expected:
            raise ValueError("Termine la saisie en cours avant de préparer une sortie.")
        if set(values) != set(FORM) or values["slot"] not in {
                str(i) for i in range(1, 17) if i not in self.view.slots}:
            raise ValueError("Aucune ligne libre pour cette préparation.")
        self.new()
        self.loading = True
        try:
            for key, value in values.items():
                self.form[key].set(value)
        finally:
            self.loading = False
        self.changed()
        self.say(message, GOLD)

    def build_form(self):
        self.widgets = {}

        def field(parent, key, title, width, values=()):
            _caption(parent, title)
            self.widgets[key] = _field(parent, self.form[key], width, values=values, edit=False)

        first = _row(self.setup, 2)
        field(first, "slot", "Nº", 3)
        field(first, "direction", "Sens", 9, tuple(DIRECTIONS.values()))
        field(first, "protocol", "Protocole", 15, tuple(PROTOCOLS.values()))
        field(first, "first", "Univers de", 6)
        field(first, "last", "à", 6)
        self.ola_button = _button(first, "Vers OLA…", self.open_ola)
        second = _row(self.setup, 2)
        field(second, "local", "IPv4 locale", 16)
        field(second, "prefix", "/", 3)
        field(second, "local_port", "Port", 6)
        field(second, "peer", "IPv4 distante", 16)
        field(second, "peer_port", "Port", 6)
        third = _row(self.setup, 2)
        field(third, "source", "Source ou CID", 34)
        field(third, "priority", "Priorité", 4)
        self.save = _button(third, "Enregistrer la ligne", lambda: self.prepare("CONFIG"))
        self.check = caption(_row(self.setup, 1), "", INK, 12, height=2, wraplength=850)

    def build_diagnostics(self):
        self.metrics = tk.Canvas(self.diagnostics, height=105, width=800, highlightthickness=0, bg=FIELD)
        self.metrics.pack(fill="x")
        self.metrics.bind("<Configure>", self.draw)
        probe = _row(self.diagnostics, 2)
        _caption(probe, "Univers à vérifier")
        _field(probe, self.universe, width=6)
        self.analysis = caption(probe, "", INK, 12, wraplength=605, height=2)

    def build_groups(self):
        actions = _row(self.multicast, 1)
        self.group_read = _button(actions, "Lire les groupes", self.request_groups)
        self.group_watch = ttk.Checkbutton(actions, text="Suivre", variable=self.follow_groups,
                                           command=self.toggle_groups)
        self.group_watch.pack(side="left", padx=(4, 12), ipady=3)
        self.group_tally = caption(actions, "", INK, 12)
        columns = (("Ligne", 63), ("Univers", 74), ("Groupe et port", 162), ("État", 83), ("Âge ms", 79),
                   ("Prio.", 59), ("Séq.", 56), ("Paquets", 94), ("Perdus", 78), ("Fins", 61))
        row = _row(self.multicast, 1)
        self.group_table = ttk.Treeview(row, columns=[name for name, _ in columns], height=3,
                                        show="headings", selectmode="browse", style="NetDmx.Treeview")
        for name, width in columns:
            self.group_table.heading(name, text=name)
            self.group_table.column(name, anchor="center", minwidth=34, width=width)
        self.group_table.tag_configure("alarm", foreground="#ffacac", background="#4e272c")
        self.group_table.tag_configure("warning", foreground="#ffce85", background="#42311d")
        scroll = ttk.Scrollbar(row, command=self.group_table.yview)
        scroll.pack(side="right", fill="y")
        self.group_table.configure(yscrollcommand=scroll.set)
        self.group_table.pack(expand=True, fill="both")
        self.group_table.bind("<<TreeviewSelect>>", self.group_info)
        self.group_text = caption(_row(self.multicast, 1), "Lecture sur demande, sans nouvel abonnement réseau.",
                                  DIM, 12, height=2, wraplength=850)

    def build_announcements(self):
        row = _row(self.announcements, 1)
        self.discovery_read = _button(row, "Lire les annonces", self.request_discovery)
        self.discovery_state = caption(row, "", INK, 12, height=2, wraplength=650)
        panel = _row(self.announcements, 1)
        # Keep wrapping independent from requested geometry in hidden tabs.
        box = self.discovery_text = tk.Canvas(panel, height=102, width=795, bg=FIELD, takefocus=True,
                                              highlightthickness=0, yscrollincrement=18)
        scroll = ttk.Scrollbar(panel, command=box.yview)
        scroll.pack(side="right", fill="y")
        box.configure(yscrollcommand=scroll.set)
        box.pack(fill="both", expand=True)
        box.bind("<MouseWheel>", lambda e: box.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        for event, step in (("<Button-4>", -1), ("<Button-5>", 1), ("<Up>", -1), ("<Down>", 1),
                            ("<Prior>", -4), ("<Next>", 4)):
            box.bind(event, lambda e, n=step: box.yview_scroll(n, "units"))
        self.clear_discovery()

    def build_cid(self):
        self.cid_read = caption(_row(self.profile), "", LIVE)
        entry = _row(self.profile)
        _caption(entry, "CID local")
        self.cid_entry = _field(entry, self.identity, 35)
        self.set_cid = _button(entry, "Définir ce CID…", lambda: self.prepare("CID"))
        self.cid_check = caption(_row(self.profile), "", GOLD, 12, height=2, wraplength=840)
        caption(_row(self.profile), "Utiliser les 32 chiffres hexadécimaux propres à cet émetteur. "
                "Un même CID local s’applique à toutes ses sorties sACN.", DIM, 12, wraplength=835)

    def load(self, slot):
        self.loading = True
        try:
            self.selected = slot if slot in self.view.slots else None
            flow = self.current()
            if flow:
                self.original = flow.spec
                values = flow.spec.as_form()
                self.table.selection_set(str(slot))
                self.table.focus(str(slot))
                self.table.see(str(slot))
            else:
                self.original = None
                values = dict.fromkeys(FORM, "")
                values.update(slot=next((str(n) for n in range(1, 17) if n not in self.view.slots), ""),
                              direction=DIRECTIONS["IN"], protocol=PROTOCOLS["ARTNET"])
                self.table.selection_remove(*self.table.selection())
            for key, value in values.items():
                self.form[key].set(value)
            self.initial = values
        finally:
            self.loading = False
        self.changed()
        self.draw()

    def discard(self):
        self.identity.set("")
        self.load(self.selected)
        self.say("Saisie locale annulée. Aucun ordre réseau envoyé.")

    def changed(self, *args):
        if self.closed or self.loading:
            return
        mc = self.form["protocol"].get() == PROTOCOLS["SACNMC"]
        incoming = self.form["direction"].get() == DIRECTIONS["IN"]
        mode = mc and incoming, mc and not incoming
        old_in, old_out = self.form_mode
        if args and mode != self.form_mode:
            self.loading = True
            try:
                if old_in or mode[0]:
                    self.form["local_port"].set(str(GROUP_PORT) if mode[0] else "")
                if old_out or mode[1]:
                    self.form["peer"].set(GROUP_PEER if mode[1] else "")
                    self.form["peer_port"].set(str(GROUP_PORT) if mode[1] else "")
            finally:
                self.loading = False
        self.form_mode = mode
        super().changed(*args)

    def proposal(self):
        candidate = form_spec(self.values(), self.view.cid)
        if candidate.protocol in SACN and self.identity.get():
            raise ValueError("Terminer la définition du CID avant d’enregistrer la ligne sACN.")
        active = self.view.slots.get(candidate.slot)
        if active is not None and active.spec.slot != self.selected:
            raise ValueError("Numéro déjà utilisé. Sélectionner la ligne pour la modifier.")
        if active is not None and active.spec != self.original or self.selected is not None and active is None:
            raise ValueError("Ligne modifiée ailleurs. Annuler la saisie pour reprendre le nouveau relevé.")
        if active is not None and active.state != "READY":
            raise ValueError("Couper la ligne avant toute modification.")
        others = [f.spec for f in self.view.slots.values() if f.spec.slot != candidate.slot]
        return candidate, layout(others + [candidate])

    def proposed_cid(self):
        value = cid(self.identity.get())
        if value == self.view.cid:
            raise ValueError("Ce CID est déjà en place.")
        if any(f.spec.protocol in SACN and f.spec.source == value for f in self.view.slots.values()):
            raise ValueError("Ce CID appartient déjà à une source distante.")
        if any(f.spec.protocol in SACN and f.state != "READY" for f in self.view.slots.values()):
            raise ValueError("Couper les lignes sACN actives ou en défaut avant de remplacer le CID.")
        return value

    def off_target(self):
        # Une autre ligne peut changer la révision. Un défaut peut remplacer
        # ARMED sans changer la génération que l’on veut couper.
        flow = self.current()
        if (self.ready and not self.sending and not self.expected and flow
                and flow.state in ("ARMED", "FAULT") and self.process is not None
                and self.table.selection() == (str(self.selected),)):
            return flow.spec, flow.generation, self.view.cid if flow.spec.sacn_out else None
        return None

    def press(self, event):
        self.contact = None
        button = event.widget
        if button.instate(["!disabled"]) and self.process is self.desk.proc:
            target = self.stage if button is self.confirm else self.off_target()
            if target is not None:
                self.contact = button, target

    def check_contact(self):
        if self.contact:
            button, target = self.contact
            # Deux revues, même à valeurs identiques, sont deux autorisations.
            changed = target is not self.stage if button is self.confirm else target != self.off_target()
            if changed or self.process is not self.desk.proc:
                self.contact = None

    def release(self, event):
        self.check_contact()
        held, self.contact = self.contact, None
        if held and held[0] is event.widget:
            return  # ttk conserve ses règles de sortie du bouton et d’annulation.
        if event.widget.instate(["pressed", "!disabled"]) and self.notice.cget("fg") != ERROR:
            self.say("Cible modifiée. Vérifier la ligne avant un nouvel appui.", GOLD)
        event.widget.state(["!pressed"])
        return "break"

    def activate(self, event):
        # L’activation clavier native de ttk peut exécuter des tâches différées
        # entre la frappe et invoke, et ainsi substituer une autre confirmation.
        event.widget.invoke()
        return "break"

    def controls(self):
        if self.closed:
            return
        self.check_contact()
        flow = self.current()
        read_only = bool(self.sending or self.expected)
        busy = read_only or self.pending and not self.pending.passive
        available = self.ready and not busy and self.process is not None
        active = available and not (self.discovery_pending and self.discovery_pending.purpose == "verify")
        active = active and not (self.sync.request and self.sync.request.verify)
        active = active and not self.sacn_sync.verifying
        clean = not self.dirty()
        line_ready = bool(flow and flow.state == "READY" and self.original == flow.spec)
        enable(self.refresh, self.process is not None and not read_only)
        enable(self.new_button, active and clean and len(self.view.slots) < 16)
        enable(self.undo_button, not read_only and (not clean or self.identity.get()))
        enable(self.off, self.off_target() is not None)
        enable(self.arm, active and clean and line_ready and not self.stage)
        enable(self.drop, active and clean and line_ready and not self.stage)
        can_read = active and not self.stage
        enable(self.group_read, can_read and not self.group_pending)
        enable(self.group_watch, can_read or self.follow_groups.get())
        enable(self.discovery_read, can_read and not self.discovery_pending)
        self.timing.controls()
        self.sync.controls(can_read)
        self.sacn_sync.controls(can_read)
        self.dirty_label.configure(text="Saisie locale" if not clean else "")
        self.cid_read.configure(text=f"CID local   ·   {self.view.cid or 'Non défini'}")
        enable(self.cid_entry, not read_only)
        allowed = None
        try:
            allowed = self.proposed_cid()
            self.cid_check.configure(text="CID valide. Vérifier son unicité sur le réseau avant de confirmer.", fg=LIVE)
        except ValueError as exc:
            self.cid_check.configure(text=str(exc) if self.identity.get() else
                                     "Le CID local doit être défini avant de configurer sACN.", fg=DIM)
        enable(self.set_cid, active and allowed and not self.stage)
        incoming = self.form["direction"].get() == DIRECTIONS["IN"]
        sacn = self.form["protocol"].get() in (PROTOCOLS["SACN"], PROTOCOLS["SACNMC"])
        mc_in, mc_out = self.form_mode
        blocked = read_only or bool(flow and flow.state != "READY")
        for name, widget in self.widgets.items():
            disabled = (blocked or name == "slot" and self.selected is not None or name == "source" and not incoming
                        or name == "priority" and (incoming or not sacn) or mc_in and name == "local_port"
                        or mc_out and name in ("peer", "peer_port"))
            state = "readonly" if name in ("direction", "protocol") else "normal"
            widget.configure(state="disabled" if disabled else state)
        candidate = None
        try:
            candidate, total = self.proposal()
        except ValueError as exc:
            enable(self.save, False)
            hint = ("Source Art-Net au format numéro:port physique, port facultatif."
                    if incoming and not sacn else "Source sACN sur 32 chiffres hexadécimaux." if incoming else "")
            if mc_in:
                hint = "Port 5568 réservé. Indiquer l’IPv4, le port et le CID de l’émetteur."
            elif mc_out:
                hint = "Un groupe par univers. L’armement peut diffuser sur le réseau local."
            self.check.configure(text=f"{exc} {hint}", fg=GOLD if not clean else DIM)
        else:
            enable(self.save, active and self.original != candidate and not self.stage)
            if __package__:
                from .net_ola import hint
            else:
                from net_ola import hint
            detail = (f"Groupes {candidate.groups}" if mc_in else
                      "Diffusion locale possible à l’armement, TTL 1" if mc_out else hint(candidate))
            self.check.configure(text=f"{candidate.label}   ·   {candidate.path}\n{detail}   ·   "
                                 f"{total}/128 univers   ·   Enregistrement sans armement.", fg=LIVE)
        self.status.configure(text=("Liaison perdue" if self.process is None else "Opération en cours…" if read_only
                                   else "Lecture…" if busy else f"Révision {self.view.revision}" if self.ready
                                   else "État à relire"),
                              fg=LIVE if self.ready and not read_only else GOLD)
        self.display_action(candidate)

    @staticmethod
    def _ola_review(spec, operation, *, arming=False, active=False):
        title = f"Sortie {spec.slot} · Art-Net {spec.span} · {spec.path}"
        if operation:
            title = f"{operation} · {title}"
        if arming:
            effect = "Émission réelle. Si OLA écoute ici, une sortie physique peut réagir."
        elif active:
            effect = "Présence d’OLA non vérifiée. Une sortie physique peut être active."
        else:
            effect = "Présence d’OLA non vérifiée. Armer peut piloter une sortie physique."
        return f"{title}\n{effect}\n{HOLD_NOTICE}"

    def _review_buttons(self, stacked):
        side = "top" if stacked else "left"
        for button in (self.confirm, self.abort):
            if button.pack_info()["side"] != side:
                button.pack_configure(side=side, fill="x" if stacked else "none")

    def _fit_ola(self, text):
        # 920 px au minimum, dont 60 pour les marges et bordures. Conserver
        # la colonne de boutons pendant le décompte pour ne pas déplacer
        # une touche en cours d'appui au passage de 10 s à 9 s.
        sizes = (self.confirm.winfo_reqwidth(), self.abort.winfo_reqwidth())
        stack = sum(sizes) > 860 - 615 or self.confirm.pack_info()["side"] == "top"
        self._review_buttons(stack)
        width = max(1, min(615, 860 - (max(sizes) if stack else sum(sizes))))
        font = ("Helvetica", -13, "bold")
        if any(int(self.question.tk.call("font", "measure", font, line)) > width for line in text.splitlines()):
            font = _review_font(self.question, text, width)
        self.review_legible = font is not None
        if not self.review_legible and self.stage:
            self.say("Confirmation désactivée. La destination et le risque de maintien doivent rester lisibles.", ERROR)
        self.question.configure(font=font or ("Helvetica", -11, "bold"), wraplength=width)

    def display_action(self, candidate=None):
        plan, flow = self.stage, self.current()
        offer = plan and plan.verb == "ARM" and plan.value.multicast and plan.value.sacn_out
        if offer:
            if not self.announcement.winfo_manager():
                self.announcement.pack(side="right", before=self.notice, padx=(4, 8), ipady=3)
            self.notice.configure(wraplength=625)
        else:
            if self.announcement.winfo_manager():
                self.announcement.pack_forget()
                self.notice.configure(wraplength=880)
            self.reset_choice()
        enable(self.announcement, offer and self.ready)
        self.sync.offer(plan)
        self.sacn_sync.offer(plan)
        self.review_legible = True
        self.question.configure(font=self.question_font)
        ola = False
        if plan:
            seconds = max(0, int(plan.expires-time.monotonic()+.999))
            if plan.verb == "CID":
                text = f"Définir ce CID pour le poste ?\n{plan.value}"
                title = "Confirmer le CID"
            else:
                spec = plan.value
                operation = {"ARM": "Armer", "DROP": "Supprimer", "CONFIG": "Remplacer"}[plan.verb]
                effect = ""
                if plan.verb == "ARM":
                    effect = ("Émission réelle vers le pair distant." if spec.direction == "OUT"
                              else f"Réception réelle de la source {spec.source}. Les niveaux peuvent changer.")
                    if spec.priority != "-":
                        effect += f" Priorité sACN {spec.priority}."
                text = f"{operation}   ·   {spec.label}   ·   {spec.path}\n{effect}"
                if spec.possible_ola:
                    ola = True
                    text = self._ola_review(spec, operation, arming=plan.verb == "ARM")
                if spec.multicast and plan.verb == "ARM":
                    text = f"Armer   ·   {spec.label}   ·   {spec.local_socket}\n"
                    if spec.direction == "OUT":
                        if plan.announces:
                            text = (f"Sortie {spec.slot}   ·   {spec.span}   ·   {spec.local_socket}   ·   "
                                    f"Priorité {spec.priority}   ·   TTL 1\n"
                                    f"{spec.groups}   ·   Annonce {DISCOVERY_TARGET}\n"
                                    f"CID {self.view.cid}   ·   Émission réelle locale.")
                        else:
                            text += (f"{spec.groups}   ·   Priorité {spec.priority}   ·   TTL 1\n"
                                     "Émission réelle sur le réseau local, sans annonce.")
                    else:
                        text += (f"Source {spec.remote_socket}   ·   CID {spec.source}\n"
                                 "Abonnement multicast sur le réseau local. Les niveaux peuvent changer.")
                title = f"Armer et annoncer nº {spec.slot}" if plan.announces else f"{operation} nº {spec.slot}"
                if plan.grouped:
                    text = (f"Entrée Art-Net nº {spec.slot} · {spec.span} · Source {spec.source}\n"
                            f"{spec.path}\nArtSync unicast. Niveaux réels, retour direct après 4 s sans repère.")
                    title = f"Armer ArtSync nº {spec.slot}"
                if self.sacn_sync.option.get():
                    text, action = self.sacn_sync.question(plan)
                    title = f"{action} Sync nº {spec.slot}" if plan.sacn_address else "Adresse à vérifier"
            extra = plan.announces or plan.grouped or self.sacn_sync.option.get()
            width = 565 if extra else 615
            if self.sacn_sync.option.get():
                font = _review_font(self.question, text, width)
                if font is None:
                    self.review_legible = False
                    text = "Confirmation désactivée. Les adresses et CID ne tiennent pas dans la zone de vérification."
                else:
                    self.question.configure(font=font)
            self.question.configure(text=text, fg=GOLD, wraplength=width)
            self.confirm.configure(text=f"{title} ({seconds} s)")
        else:
            text = f"{flow.spec.label}   ·   {flow.spec.path}" if flow else (
                "Aucun armement automatique. Configurer puis sélectionner une ligne à la fois.")
            # Une coupure immédiate concerne la ligne active, même en cours de saisie.
            editing = self.dirty() and (not flow or flow.state == "READY")
            target = candidate if editing else flow.spec if flow else None
            if target and target.possible_ola:
                ola = True
                text = self._ola_review(target, "Brouillon" if editing else "",
                                        active=flow and flow.state != "READY")
                self.question.configure(fg=GOLD)
            else:
                if editing and flow and flow.spec.possible_ola:
                    text = "Vérifier la nouvelle destination dans la configuration avant d’enregistrer."
                self.question.configure(fg=INK)
            self.question.configure(text=text, wraplength=615)
            self.confirm.configure(text="Confirmer")
        if ola:
            self._fit_ola(text)
        else:
            self._review_buttons(False)
        conflict = self.announcement_conflict(plan) if plan and self.checked else ""
        if conflict:
            self.say(conflict, GOLD)
        reviewed = plan and (not (plan.sacn_address or self.sacn_sync.option.get())
                             or self.sacn_sync.approved(plan))
        enable(self.confirm, reviewed and self.checked and self.ready and not conflict and self.review_legible)
        enable(self.abort, plan)

    def draw(self, _=None):
        if self.closed:
            return
        self.metrics.delete("all")
        flow = self.current()
        if not flow:
            self.metrics.create_text(12, 44, text="Sélectionner une ligne pour consulter ses compteurs.",
                                     fill=DIM, anchor="w")
            return
        width = max(790, self.metrics.winfo_width())
        speed = self.rates.get(flow.spec.slot)
        pace = "Débit en attente" if speed is None else f"{speed:.1f} paquets/s".replace(".", ",")
        title = f"{flow.spec.label}   ·   {flow.spec.path}   ·   {pace}"
        self.metrics.create_text(10, 12, text=title, fill=INK, anchor="w", font=("Helvetica", 12, "bold"))
        names = ("Reçus", "Émis", "Appliqués", "Refusés", "Invalides", "Étrangers",
                 "Périmés", "Perdus", "Écartés", "Erreurs", "Fins de flux")
        for index, (name, value) in enumerate(zip(names, flow.counts)):
            col, line = index % 6, index // 6
            value = str(value) if value < 100000000 else f"{value:.3g}"
            self.metrics.create_text(10+col*(width-16)/6, 37+line*22, anchor="w", text=f"{name} {value}",
                                     fill=GOLD if 3 <= index < 10 and value != "0" else DIM,
                                     font=("Helvetica", 12))
        if not self.ready:
            text, color = "Relevé non confirmé. Actualiser pour vérifier les flux.", GOLD
        elif flow.fault != "-":
            text, color = FAULTS[flow.fault] + ". Couper la ligne puis vérifier les paramètres.", ERROR
        elif flow.state == "ARMED" and flow.age is None:
            text, color = "Aucun paquet mesuré depuis l’armement.", GOLD
        elif flow.state == "ARMED":
            text, color = f"Dernier paquet il y a {flow.age} ms. Génération {flow.generation}.", LIVE
        else:
            text, color = "Ligne désarmée. Les compteurs peuvent provenir de la dernière activation.", DIM
        self.metrics.create_text(10, 86, text=text, fill=color, anchor="w", font=("Helvetica", 12, "bold"))

    def analyze(self, *_):
        raw = self.universe.get()
        if not raw:
            self.analysis.configure(text="Indiquer un univers de 1 à 63 999. Lecture locale des lignes enregistrées.",
                                    fg=DIM)
            return
        try:
            universe = number(raw, "Univers", 1, 63999)
        except ValueError as exc:
            self.analysis.configure(text=str(exc), fg=GOLD)
            return
        rows = self.view.covering(universe)
        labels = [f"{'E' if f.spec.direction == 'IN' else 'S'}{f.spec.slot}" for f in rows]
        running = sum(f.state == "ARMED" for f in rows)
        info = f"{running}/{len(rows)} en service   ·   " + ", ".join(labels) if rows else "Aucune ligne déclarée."
        self.analysis.configure(text=info if self.ready else "Actualiser le relevé pour vérifier cet univers.",
                                fg=LIVE if rows and self.ready else DIM)

    def tab_changed(self, _=None):
        super().cancel()
        if not self.closed and self.book.select() != str(self.multicast):
            self.stop_groups()
        if not self.closed and not self.timing.visible():
            self.timing.stop()
        if not self.closed and not self.sync.visible():
            self.sync.stop()
        if not self.closed and not self.sacn_sync.visible():
            self.sacn_sync.stop()

    def cancel(self, event=None):
        if not self.closed:
            self.timing.stop()
            self.sync.stop()
            self.sacn_sync.stop()
        return super().cancel(event)

    def unmap(self, event):
        super().unmap(event)
        if event.widget is self.win and not self.closed:
            self.contact = None
            self.stop_groups()

    def stop_groups(self, clear=False, reason=""):
        self.follow_groups.set(False)
        self.group_pending = None
        if clear:
            self.groups = ()
            self.group_table.delete(*self.group_table.get_children())
            self.group_tally.configure(text="")
            self.group_text.configure(text=reason or "Lecture sur demande, sans nouvel abonnement réseau.",
                                      fg=GOLD if reason else DIM)
        elif self.groups:
            self.group_tally.configure(text=f"Instantané   ·   {len(self.groups)} groupes")
        else:
            self.group_tally.configure(text="")
        self.controls()

    def toggle_groups(self):
        if not self.follow_groups.get():
            self.stop_groups()
        elif not self.group_pending:
            self.request_groups()

    def request_groups(self):
        if (not self.connected() or not self.ready or self.sending or self.expected or self.stage
                or self.pending and not self.pending.passive or self.group_pending):
            return
        tag = next(TAGS) & MAX
        self.group_pending = (tag, self.view.revision, time.monotonic()+4)
        self.group_tally.configure(text="Relevé des groupes…", fg=DIM)
        self.controls()
        self.desk.dispatch(f"NET GROUPS {tag}")

    def group_info(self, _=None):
        if self.closed or not self.groups:
            return
        selected = self.group_table.selection()
        item = next((g for g in self.groups if selected == (f"{g.slot}:{g.universe}",)), None)
        if not item:
            self.group_text.configure(text="Sélectionner un groupe pour lire les compteurs complets. "
                                     "E indique une entrée, S une sortie. Âge mesuré au dernier relevé.", fg=DIM)
            return
        name = GROUP_STATES[item.state]
        packets = (f"{item.packets} paquets   ·   {item.lost} perdus   ·   {item.ended} fins"
                   if item.packets else "Aucun paquet depuis l’armement.")
        age = f"   ·   âge {item.age} ms" if item.age is not None else ""
        self.group_text.configure(text=f"{name}   ·   {item.address}   ·   génération {item.generation}"
                                  f"{age}\n{packets}", fg=ERROR if item.state in ("FAULT", "LOST") else INK)

    def show_groups(self, groups):
        def compact(value):
            return "—" if value is None else value if value < 10_000_000 else f"{value:.3g}"

        self.groups = groups
        ids = {f"{g.slot}:{g.universe}" for g in groups}
        for row in self.group_table.get_children():
            if row not in ids:
                self.group_table.delete(row)
        for n, group in enumerate(groups):
            key = f"{group.slot}:{group.universe}"
            direction = "E" if self.view.slots[group.slot].spec.direction == "IN" else "S"
            values = (f"{direction}{group.slot}", group.universe, group.address, GROUP_STATES[group.state],
                      *map(compact, group[5:]))
            tags = (("alarm",) if group.state in ("FAULT", "LOST") else
                    ("warning",) if group.state == "END" or group.lost else ())
            if self.group_table.exists(key):
                self.group_table.item(key, values=values, tags=tags)
            else:
                self.group_table.insert("", n, iid=key, values=values, tags=tags)
        failures = sum(g.state in ("FAULT", "LOST") for g in groups)
        running = sum(g.state == "LIVE" for g in groups)
        mode = "Suivi" if self.follow_groups.get() else "Instantané"
        self.group_tally.configure(text=f"{mode}   ·   Actifs {running}/{len(groups)}   ·   Pertes ou défauts {failures}",
                                   fg=ERROR if failures else INK)
        if groups:
            self.group_info()
        else:
            self.group_text.configure(text="Aucune ligne sACN multicast configurée.", fg=DIM)
        self.controls()

    def receive_groups(self, parts, length):
        if not self.group_pending:
            return
        tag, revision, deadline = self.group_pending
        try:
            if len(parts) < 4 or not re.fullmatch("#[0-9]{1,20}", parts[3]):
                raise ValueError("Identifiant du relevé de groupes incorrect.")
            if parts[3] != f"#{tag}":
                return
            if length > 32768 or time.monotonic() >= deadline or revision != self.view.revision:
                raise ValueError("Relevé de groupes hors délai ou périmé.")
            if parts[0] == "ERR":
                raise ValueError("Relevé des groupes refusé. "+" ".join(parts[4:])[:110])
            groups = parse_groups(parts[4:], self.view)
        except ValueError as exc:
            self.stop_groups(True, str(exc))
            return
        self.group_pending = None
        self.group_next = time.monotonic()+POLL
        self.show_groups(groups)

    def discovery_lines(self, *lines):
        box = self.discovery_text
        box.delete("all")
        colors = {"title": LIVE, "alarm": ERROR, "warning": GOLD, "": INK}
        y = 4
        for message, tag in lines:
            item = box.create_text(9, y, text=message, anchor="nw", width=820, fill=colors[tag],
                                   font=("Helvetica", 12, "bold" if tag else "normal"))
            y = box.bbox(item)[3]+3
        box.configure(scrollregion=(0, 0, 840, y+5))
        box.yview_moveto(0)

    def clear_discovery(self, reason=""):
        self.discovery_pending = self.discovery = self.approval = None
        self.discovery_state.configure(text=reason or "Lecture ponctuelle du moteur, sans émission réseau.",
                                       fg=GOLD if reason else DIM)
        self.discovery_lines(
            ("Préparer une sortie sACN multicast pour choisir « Annoncer les univers ».", "title"),
            (f"Annonce des univers émis vers {DISCOVERY_TARGET}   ·   Période de 10 s   ·   TTL 1", ""),
            ("Une seule adresse locale, un même port source et un même CID pour toutes les sorties sACN.", ""),
            ("Chaque ligne demande un choix explicite. Fermer cette vue ne coupe aucun flux.", "warning"))

    def show_discovery(self, report):
        self.discovery = report
        title = f"Annonces {DISCOVERY_STATES[report.state].lower()}   ·   Révision {report.revision}"
        if report.state == "OFF":
            self.discovery_state.configure(text=title+"   ·   Aucune annonce autorisée.", fg=DIM)
            hint = ("Pour annoncer, couper ces sorties puis préparer chaque armement avec l’option."
                    if self.view.outputs else "Cocher « Annoncer les univers » lors de la revue d’une sortie multicast.")
            self.discovery_lines(
                ("Les sorties de niveaux peuvent fonctionner sans annonce.", "title"),
                (f"Sorties sACN armées ou en défaut pour les niveaux seuls   ·   {len(self.view.outputs)}", ""),
                (hint, "warning"))
            return
        color = LIVE if report.state == "LIVE" else ERROR if report.state == "FAULT" else GOLD
        age = "Aucun envoi réussi" if report.age is None else f"Âge au relevé {report.age} ms"
        self.discovery_state.configure(text=f"{title}   ·   {age}", fg=color)
        if report.errors:
            hint = "Défaut d’annonce. Les niveaux sont indépendants. Couper les lignes concernées avant reprise."
        else:
            hint = {
                "FAULT": "Défaut des sorties de niveaux. Actualiser les lignes et contrôler les flux.",
                "WAIT": "En attente de flux ou de la première annonce. Un réarmement peut demander 10 s.",
                "LATE": "Échéance atteinte ou envoi écarté. Relire les annonces à la prochaine période.",
                "LIVE": "Dernière remise au système. La réception distante reste à vérifier.",
            }[report.state]
        lines = [(hint, "alarm" if report.state == "FAULT" else "title" if report.state == "LIVE" else "warning"),
                 (f"{report.local}  →  {DISCOVERY_TARGET}   ·   CID {report.cid}", ""),
                 (f"Envoyées {report.sent}   ·   Écartées {report.dropped}   ·   "
                  f"Erreurs {report.errors}   ·   Périodes manquées {report.missed}", ""),
                 ("Lignes autorisées   ·   "+", ".join(map(str, report.slots)), ""),
                 ("Dernière liste envoyée   ·   "+(", ".join(map(str, report.universes)) or "—"), "")]
        old = [str(u) for u in report.universes
               if not any(f.spec.first <= u <= f.spec.last for f in self.view.outputs)]
        if old:
            lines.append(("Historique hors des plages encore armées   ·   "+", ".join(old), "warning"))
        for n in report.slots:
            flow = self.view.slots[n]
            detail = FAULTS.get(flow.fault, "Niveaux armés")
            lines.append((f"Ligne {n}   ·   {flow.spec.span}   ·   Génération {flow.generation}   ·   {detail}",
                          "alarm" if flow.fault != "-" else ""))
        self.discovery_lines(*lines)

    def request_discovery(self, purpose="read", plan=None):
        if (not self.connected() or not self.ready or self.sending or self.expected
                or self.pending and not self.pending.passive or self.discovery_pending
                or self.stage and purpose != "review"):
            return
        tag = next(TAGS) & MAX
        self.discovery_pending = DiscoveryRead(tag, self.view.context, time.monotonic()+4, purpose, plan)
        self.discovery_state.configure(text="Lecture des annonces…", fg=DIM)
        self.controls()
        self.desk.dispatch(f"NET DISCOVERY {tag}")

    def discovery_error(self, reason):
        purpose = self.discovery_pending.purpose
        self.clear_discovery(reason)
        if purpose == "review":
            self.cancel()
            self.say("Armement annulé. "+reason, ERROR)
        elif purpose == "verify":
            self.say("Niveaux potentiellement actifs, annonce non confirmée. Relire les annonces.", ERROR)
        self.controls()

    def receive_discovery(self, parts, length):
        pending = self.discovery_pending
        if not pending:
            return
        try:
            if len(parts) < 4 or not re.fullmatch("#[0-9]{1,20}", parts[3]):
                raise ValueError("Numéro de relevé des annonces manquant.")
            if parts[3] != f"#{pending.tag}":
                return
            if (length > 2048 or pending.context != self.view.context or not self.ready
                    or time.monotonic() >= pending.deadline):
                raise ValueError("Relevé des annonces hors délai ou périmé. Actualiser les lignes.")
            if parts[0] == "ERR":
                raise ValueError("Lecture des annonces refusée. Actualiser les lignes.")
            data = parse_discovery(parts[4:], self.view)
            old = self.discovery
            if old and not data.follows(old):
                raise ValueError("Historique d’annonces incohérent. Actualiser les lignes.")
        except ValueError as exc:
            self.discovery_error(str(exc))
            return
        self.discovery_pending = None
        self.show_discovery(data)
        plan = pending.plan
        if pending.purpose == "review" and plan == self.stage and plan and plan.announces:
            if time.monotonic() >= plan.expires or data.state == "FAULT" or (
                    data.state == "OFF" and self.view.outputs):
                self.cancel()
                self.say("Délai dépassé. Recommencer la revue." if time.monotonic() >= plan.expires else
                         "Couper les sorties sACN en défaut ou sans annonce avant de recommencer.", ERROR)
            else:
                self.approval = plan, pending.context
                self.checked = True
                shared = ", ".join(map(str, sorted((*data.slots, plan.slot))))
                self.say(f"Annonce des univers actifs toutes les 10 s. Lignes concernées   ·   {shared}.", GOLD)
        elif pending.purpose == "verify":
            if plan.slot not in data.slots or data.state == "FAULT":
                self.say("Niveaux potentiellement actifs. Vérifier le défaut ou l’absence d’annonce.", ERROR)
            else:
                self.say(f"Ligne {plan.slot} armée avec annonce. État au relevé   ·   "
                         f"{DISCOVERY_STATES[data.state]}.", LIVE if data.state == "LIVE" else GOLD)
        self.controls()

    def tick(self):
        super().tick()
        if self.closed or self.desk.closing:
            return
        now = time.monotonic()
        self.timing.tick(now)
        self.sync.tick(now)
        self.sacn_sync.tick(now)
        if self.discovery_pending and now >= self.discovery_pending.deadline:
            self.discovery_error("Délai dépassé. Relire les annonces.")
        if self.group_pending and now >= self.group_pending[2]:
            self.stop_groups(True, "Délai dépassé. Relire les groupes pour vérifier leur état.")
        elif self.follow_groups.get() and not self.group_pending and now >= self.group_next:
            self.request_groups()

    def prepare(self, verb):
        self.timing.stop()
        if verb != "OFF" and self.sync.request and self.sync.request.verify:
            self.say("Vérification ArtSync en cours. La coupure reste disponible.", GOLD)
            return
        self.sync.stop()
        if verb != "OFF" and self.sacn_sync.verifying:
            self.say("Vérification Sync sACN en cours. La coupure reste disponible.", GOLD)
            return
        self.sacn_sync.stop()
        if verb != "OFF" and self.discovery_pending and self.discovery_pending.purpose == "verify":
            self.say("Vérification de l’annonce en cours. La coupure reste disponible.", GOLD)
            return
        if self.follow_groups.get() or self.group_pending:
            self.stop_groups()
        if not self.stage:
            self.sync.option.set(False)
            self.reset_choice()
            if self.discovery_pending:
                self.clear_discovery()
        if verb == "OFF" and self.pending and self.pending.verb == "STATUS" and self.off_target():
            # Une lecture manuelle ne retarde pas la coupure révisionnée.
            # Son ancien ticket ne peut valider la relecture après l’accusé.
            self.pending = None
        super().prepare(verb)

    def reset_choice(self):
        self.approval = None
        if self.discovery_pending and self.discovery_pending.purpose == "review":
            self.discovery_pending = None
            if self.discovery:
                self.show_discovery(self.discovery)
            else:
                self.clear_discovery()
        if self.announce.get():
            self.announce.set(False)

    def choose_announcement(self):
        plan = self.stage
        if (not self.connected() or not self.ready or not plan or plan.verb != "ARM"
                or not plan.value.sacn_out or not plan.value.multicast):
            self.reset_choice()
            return
        try:
            if time.monotonic() >= plan.expires:
                raise ValueError("Confirmation expirée. Recommencer la revue.")
            updated = self.order("ARM", plan.expires)
            if updated._replace(line=plan.line) != plan:
                raise ValueError("La ligne a changé. Relire la configuration.")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)
            return
        if self.discovery_pending:
            self.clear_discovery()
        self.stage = updated
        self.approval = None
        self.checked = False
        self.say("Vérification de la source et des lignes avant annonce…" if updated.announces
                 else "Niveaux seuls. Relire la sortie avant de confirmer.", GOLD)
        self.query(passive=True)

    def announcement_conflict(self, plan):
        if (plan.verb != "ARM" or not plan.value.sacn_out or plan.announces
                or not self.discovery or self.discovery.state == "OFF"):
            return ""
        if (self.discovery.state == "FAULT" or not plan.value.multicast
                or self.discovery.local != plan.value.local_socket):
            return "Couper les sorties sACN avec annonce avant cet armement."
        return "Annonces déjà actives. Cocher « Annoncer les univers » ou couper les lignes concernées."

    def commit(self):
        plan = self.stage
        if plan and self.checked:
            if not self.review_legible:
                self.cancel()
                self.say("Vérification des adresses impossible. Aucun ordre envoyé.", ERROR)
                return
            if (plan.sacn_address or self.sacn_sync.option.get()) and not self.sacn_sync.approved(plan):
                self.cancel()
                self.say("Vérification Sync sACN périmée. Recommencer la préparation.", ERROR)
                return
            if plan.announces and self.approval != (plan, self.view.context):
                self.cancel()
                self.say("Relevé d’annonce périmé. Recommencer la revue.", ERROR)
                return
            conflict = self.announcement_conflict(plan)
            if conflict:
                self.say(conflict, GOLD)
                return
        super().commit()

    def order(self, verb, expires):
        rev = self.view.revision
        if verb == "CID":
            value = self.proposed_cid()
            return Order(verb, f"NET CID {rev} {value}", 0, rev, value, expires)
        if verb == "CONFIG":
            spec, _ = self.proposal()
            if spec == self.original:
                raise ValueError("Cette ligne est déjà enregistrée.")
            previous = self.view.slots.get(spec.slot)
            return Order(verb, f"NET CONFIG {rev} {spec.wire()}", spec.slot, rev, spec, expires,
                         previous.generation if previous else 0)
        flow = self.current()
        if (not flow or verb not in ("ARM", "DROP", "OFF")
                or self.table.selection() != (str(self.selected),)):
            raise ValueError("Sélectionner une ligne du relevé.")
        if verb == "OFF":
            if flow.state == "READY":
                raise ValueError("Ligne déjà coupée.")
        elif self.dirty() or flow.spec != self.original or flow.state != "READY":
            raise ValueError("Sélectionner une ligne prête et sans modification en attente.")
        if verb == "ARM" and flow.spec.protocol in SACN and self.identity.get():
            raise ValueError("Terminer la saisie du CID avant d’armer une ligne sACN.")
        n = flow.spec.slot
        line = f"NET {verb} {rev} {n}"
        target = None
        if verb == "ARM" and self.stage and self.sacn_sync.option.get():
            target = self.sacn_sync.choice(flow.spec)
            option = "SACNSEND" if flow.spec.direction == "OUT" else "SACNSYNC"
            line += f" {option} {target}"
        if verb == "ARM" and self.stage and self.sync.option.get():
            if __package__:
                from .net_sync import check_peers
            else:
                from net_sync import check_peers
            check_peers(flow.spec, self.view)
            line += " ARTSYNC"
        if verb == "ARM" and self.stage and self.announce.get():
            if not flow.spec.sacn_out or not flow.spec.multicast:
                raise ValueError("Seule une sortie sACN multicast peut annoncer les univers.")
            if any(not f.spec.multicast or f.spec.local_socket != flow.spec.local_socket
                   for f in self.view.outputs):
                raise ValueError("L’annonce exige la même IPv4 et le même port sur toutes les sorties sACN "
                                 "multicast. Couper d’abord les sorties incompatibles.")
            line += " DISCOVERY"
        return Order(verb, line, n, rev, flow.spec, expires, flow.generation, target)

    def emergency(self, _=None):
        if self.closed or self.desk.closing:
            return "break"
        process = self.live_process()
        if process is None:
            self.connected()
            self.say("Coupure impossible, moteur déconnecté. Vérifier les équipements avant toute reprise.", ERROR)
            return "break"
        if self.process is not process:
            self.process = process
            self.reset()
        # L’ordre général ignore la révision et passe devant toute attente locale.
        self.submit(Order("OFF", "NET OFF", 0, self.view.revision, None, 0))
        self.say("Coupure générale demandée. Vérifier le retour du moteur.\n" + HOLD_NOTICE, GOLD)
        return "break"

    def submit(self, order):
        self.submitted_sync = self.sacn_sync.after_arm(order) if order.sacn_address else None
        self.stage = self.expected = None
        self.checked = False
        self.sync.reset()
        self.sacn_sync.reset()
        self.timing.reset("Opération réseau en cours. Relire les compteurs après vérification.",
                          preserve=bool(order.slot))
        self.clear_discovery()
        self.stop_groups(True)
        self.sending = order
        self.submitted_generation = self.current().generation if self.current() else 0
        self.submitted_cid = self.view.cid
        self.sent_values = self.values(), self.identity.get()
        self.send(order.verb, order.line, None, False)
        if self.sending is order and order.verb == "OFF" and order.slot and order.value.possible_ola:
            self.say(f"Coupure réseau demandée pour la ligne {order.slot}. Vérifier le retour du moteur.", GOLD)

    def query(self, passive=False):
        tag = next(TAGS) & MAX
        self.send("STATUS", f"NET STATUS {tag}", tag, passive)

    def fail(self, message):
        self.ready = self.checked = False
        self.pending = self.stage = self.expected = self.sending = None
        self.submitted_sync = None
        self.sync.reset()
        self.sacn_sync.reset()
        self.timing.reset("État des liaisons incertain. Actualiser avant une nouvelle lecture.", error=True)
        self.clear_discovery()
        self.stop_groups(True)
        self.controls()
        self.draw()
        self.analyze()
        self.say(message, ERROR)

    def reset(self):
        self.contact = None
        self.view = Snapshot(0, "", {}, 0)
        self.ready = self.checked = False
        self.pending = self.stage = self.expected = self.sending = None
        self.submitted_sync = None
        self.timing.reset()
        self.sync.reset()
        self.sacn_sync.reset()
        self.clear_discovery()
        self.stop_groups(True)
        self.rates = {}
        self.table.delete(*self.table.get_children())
        self.identity.set("")
        self.universe.set("")
        self.tally.configure(text="")
        self.load(None)

    def show_table(self):
        for item in self.table.get_children():
            if int(item) not in self.view.slots:
                self.table.delete(item)
        active = faults = 0
        for index, (n, flow) in enumerate(sorted(self.view.slots.items())):
            spec, counters = flow.spec, flow.counts
            active += flow.state == "ARMED"
            faults += flow.state == "FAULT"
            values = (n, DIRECTIONS[spec.direction], PROTOCOLS[spec.protocol], spec.span,
                      STATES[flow.state], "—" if flow.age is None else flow.age,
                      counters.received, counters.sent, counters.applied, counters.alerts)
            tags = ("alarm",) if flow.state == "FAULT" else ("warning",) if counters.alerts else ()
            item = str(n)
            if self.table.exists(item):
                self.table.item(item, values=values, tags=tags)
                self.table.move(item, "", index)
            else:
                self.table.insert("", index, iid=item, values=values, tags=tags)
        self.tally.configure(text=f"Armées {active}   ·   Défauts {faults}\nUnivers {self.view.total}/128",
                             fg=ERROR if faults else INK)

    def verify(self):
        plan = self.expected
        self.expected = None
        flow = self.view.slots.get(plan.slot)
        confirmed = self.view.revision == self.ack_revision
        if plan.verb == "OFF" and not plan.slot:
            if not confirmed or self.view.cid or self.view.slots:
                raise ValueError("Coupure générale non confirmée. Vérifier les flux immédiatement.")
            self.identity.set("")
            self.load(None)
            self.say("Coupure réseau confirmée. Lignes et CID retirés.\n" + HOLD_NOTICE, GOLD)
            return
        if plan.verb == "CID":
            confirmed = confirmed and self.view.cid == plan.value
        elif plan.verb == "DROP":
            confirmed = confirmed and not flow
        else:
            generation = {"ARM": self.ack_revision, "CONFIG": 0, "OFF": self.submitted_generation}[plan.verb]
            confirmed = confirmed and flow and flow.spec == plan.value and flow.generation == generation
            if plan.announces or plan.sacn_address:
                confirmed = confirmed and self.view.cid == self.submitted_cid
            if confirmed and plan.verb == "ARM" and flow.state == "FAULT":
                self.say("Défaut à l’armement. Inspecter les compteurs et couper la ligne.", ERROR)
                return
            confirmed = confirmed and flow.state == ("ARMED" if plan.verb == "ARM" else "READY")
        if not confirmed:
            raise ValueError("Le nouveau relevé ne confirme pas la demande. Vérifier les lignes.")
        if plan.verb == "CID":
            if self.identity.get() == self.sent_values[1]:
                self.identity.set("")
            self.say("Identité sACN enregistrée pour ce moteur.", LIVE)
        else:
            if self.sent_values[0] == self.values():
                self.load(plan.slot)
            if plan.sacn_address:
                self.say(f"Ligne {plan.slot} armée. Vérification Sync sACN…", GOLD)
                if not self.sacn_sync.ask("verify", plan):
                    effect = "Émission" if plan.value.direction == "OUT" else "Réception"
                    self.say(f"{effect} possible, Sync sACN non confirmé. Relire les lignes.", ERROR)
                return
            if plan.grouped:
                self.say(f"Ligne {plan.slot} armée. Vérification ArtSync…", GOLD)
                if not self.sync.ask(verify=plan.slot):
                    self.say("Réception possible, ArtSync non confirmé. Relire les lignes.", ERROR)
                return
            if plan.announces:
                self.say(f"Ligne {plan.slot} armée. Vérification de l’annonce…", GOLD)
                self.request_discovery("verify", plan)
                return
            if plan.verb == "OFF" and plan.value.possible_ola:
                self.say(f"Ligne {plan.slot} coupée côté réseau. Vérifier la sortie physique.", GOLD)
                return
            operation = {"DROP": "supprimée", "CONFIG": "enregistrée sans armement",
                         "ARM": "armée", "OFF": "coupée"}[plan.verb]
            self.say(f"Ligne {plan.slot} {operation}.", LIVE)

    def present(self, view):
        if view.revision < self.view.revision:
            raise ValueError("Relevé réseau périmé. Actualiser les lignes.")
        if self.ready and view.revision == self.view.revision:
            if view.cid != self.view.cid or view.slots.keys() != self.view.slots.keys():
                raise ValueError("Configuration modifiée sans nouvelle révision.")
            for n, flow in view.slots.items():
                old = self.view.slots[n]
                if (old.spec != flow.spec or old.generation != flow.generation
                        or old.state != flow.state and (old.state, flow.state) != ("ARMED", "FAULT")):
                    raise ValueError("État réseau incompatible avec la révision.")
        if view.context != self.view.context:
            self.timing.transition(self.view, view)
            if self.sync.request and self.sync.request.verify:
                self.say("Relevé changé. Réception possible, ArtSync non confirmé.", ERROR)
            self.sync.reset()
            if self.sacn_sync.verifying:
                effect = "Émission" if self.sacn_sync.output else "Réception"
                self.say(f"Relevé changé. {effect} possible, Sync sACN non confirmé.", ERROR)
            self.sacn_sync.reset()
            if self.stage and (self.stage.sacn_address or self.sacn_sync.option.get()):
                self.stage = None
                self.checked = False
                self.say("Relevé changé. Armement Sync sACN annulé.", GOLD)
            elif self.stage and self.stage.grouped:
                self.stage = None
                self.checked = False
                self.say("Relevé changé. Armement ArtSync annulé.", GOLD)
            elif self.stage and self.stage.announces:
                self.stage = None
                self.checked = False
                self.say("Relevé changé. Armement avec annonce annulé.", GOLD)
            elif self.discovery_pending and self.discovery_pending.purpose == "verify":
                self.say("Relevé changé. Niveaux potentiellement actifs, annonce à vérifier.", ERROR)
            self.clear_discovery()
            self.stop_groups(True)
        now = time.monotonic()
        self.rates = {n: rate(flow, self.view.slots.get(n), now-self.last) for n, flow in view.slots.items()}
        self.last, self.next_poll = now, now+POLL
        self.ready, self.view = True, view
        self.show_table()
        if self.stage and self.sacn_sync.editing:
            self.checked = False
        elif self.stage:
            try:
                self.checked = self.stage == self.order(self.stage.verb, self.stage.expires)
            except ValueError:
                self.checked = False
            if not self.checked:
                self.stage = None
                self.say("Relevé changé. La confirmation est annulée.", GOLD)
            elif self.stage.sacn_address:
                self.checked = self.sacn_sync.approved(self.stage)
                if not self.checked and not self.sacn_sync.request:
                    if not self.sacn_sync.ask("review", self.stage):
                        self.cancel()
                        self.say("Vérification Sync sACN indisponible. Relire les lignes.", ERROR)
            elif self.stage.announces:
                self.checked = self.approval == (self.stage, view.context)
                if not self.checked and not self.discovery_pending:
                    self.request_discovery("review", self.stage)
        if self.expected:
            self.verify()
        elif not self.dirty() and (self.original != (self.current().spec if self.current() else None)
                                   or not self.selected and self.form["slot"].get() in self.table.get_children()):
            self.load(self.selected)
        self.controls()
        self.draw()
        self.analyze()

    def acknowledge(self, parts):
        plan = self.sending
        tail = parts[3:]
        if plan.slot:
            if tail[:1] != [str(plan.slot)]:
                raise ValueError("L’accusé concerne une autre ligne.")
            tail = tail[1:]
        if plan.verb == "CID":
            if tail[1:] != ["cid="+plan.value]:
                raise ValueError("Le CID retourné diffère de la demande.")
            tail = tail[:1]
        if len(tail) != 1:
            raise ValueError("Accusé réseau incomplet.")
        rev = number(take(tail[0], "revision"), "Révision", 0, MAX)
        if plan.verb == "OFF" and not plan.slot:
            if rev < min(MAX, plan.revision+1):
                raise ValueError("Révision de coupure périmée.")
        elif rev != plan.revision+1:
            raise ValueError("Révision de réponse inattendue.")
        self.ack_revision = rev
        self.sending = None
        self.expected = plan
        self.query()

    def receive(self, message):
        parts = message.split()
        if len(parts) < 2 or parts[0] not in ("OK", "ERR"):
            return False
        if self.closed or self.desk.closing:
            return parts[1] == "NET"
        if parts[0] == "OK" and parts[1] in REPLACEMENTS:
            if self.connected():
                self.reset()
                self.say("Spectacle remplacé. Vérifier l’état des liaisons réseau.", GOLD)
                self.query()
            return False
        if parts[1] != "NET":
            return False
        if not self.connected():
            return True
        pending = self.pending
        verb = parts[2] if len(parts) > 2 else ""
        if verb in ("SACNSYNC", "SACNSEND"):
            self.sacn_sync.receive(message, parts)
            return True
        if verb == "ARTSYNC":
            self.sync.receive(message, parts)
            return True
        if verb == "TIMING":
            self.timing.receive(message, parts)
            return True
        if verb == "GROUPS":
            self.receive_groups(parts, len(message))
            return True
        if verb == "DISCOVERY":
            self.receive_discovery(parts, len(message))
            return True
        if verb == "STATUS":
            if not pending or pending.verb != "STATUS":
                return True
            if len(parts) < 4 or not re.fullmatch("#[0-9]{1,20}", parts[3]):
                self.fail("Numéro de relevé réseau manquant. Actualiser les lignes.")
                return True
            if parts[3] != f"#{pending.tag}":
                return True
        elif self.sending:
            # La coupure générale peut croiser l’accusé d’une action précédente.
            if self.sending.line == "NET OFF" and (verb != "OFF" or
                    parts[0] == "OK" and len(parts) > 3 and parts[3].isdecimal()):
                return True
            if verb != self.sending.verb:
                self.fail("Résultat d’opération inattendu. Vérifier les lignes puis actualiser.")
                return True
        elif verb in ("ARM", "OFF", "CONFIG", "CID", "DROP") and parts[0] == "OK":
            if not self.expected:
                self.stage = None
                self.sync.reset()
                self.sacn_sync.reset()
                self.timing.reset("Configuration réseau modifiée. Relire les compteurs.", preserve=True)
                self.clear_discovery()
                self.say("Configuration réseau modifiée. Vérifier les lignes avant toute action.", GOLD)
                self.query()
            return True
        else:
            return True
        try:
            if time.monotonic() >= pending.deadline:
                raise ValueError("Réponse périmée. Actualiser et vérifier les lignes.")
            if len(message) > 32768:
                raise ValueError("Réponse réseau trop longue.")
            if parts[0] == "ERR":
                detail = " ".join(parts[4:] if verb == "STATUS" else parts[3:])[:180]
                raise ValueError(f"Opération refusée. {detail} Actualiser avant la prochaine action.")
            self.pending = None
            if verb == "STATUS":
                self.present(parse_status(parts[4:]))
            else:
                self.acknowledge(parts)
        except ValueError as exc:
            self.fail(str(exc))
        return True

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.pending = self.stage = self.expected = self.sending = self.process = None
        self.contact = None
        if self.ola is not None:
            self.ola.close()
        self.timing.close()
        self.submitted_sync = None
        self.sacn_sync.close()
        self.sync.request = self.sync.sample = None
        self.sync.until = 0
        self.group_pending = None
        self.discovery_pending = self.discovery = self.approval = None
        self.groups = ()
        self.view = Snapshot(0, "", {}, 0)
        if self.desk.net_dmx is self:
            self.desk.net_dmx = None
        if destroy:
            self.win.destroy()
