"""Contrôles de la sortie Sync sACN unicast. Aucun accès à une socket."""
from typing import NamedTuple

if __package__:
    from . import net_dmx as net
else:
    import net_dmx as net


COLUMNS = (("Ligne", 51), ("Adresse", 68), ("Univers", 101), ("Mode", 82), ("Âge ms", 69),
           ("Présents", 80), ("Repères", 76), ("Nº", 50), ("Abandons", 89), ("Sans repère", 95))
STATES = {"WAIT": "Attente", "LIVE": "Émission", "FAULT": "Défaut"}
WARNING = ("Émission réelle vers le pair. Un repère suit chaque lot.\n"
           "Force 0 impose d’attendre les repères après une perte.")


class Record(NamedTuple):
    slot: int
    generation: int
    address: int
    mode: str
    age: int | None
    present: int
    markers: int
    sequence: int | None
    aborted: int
    partial: int

    @property
    def identity(self):
        return self.slot, self.generation, self.address

    @property
    def counts(self):
        return self.markers, self.aborted


def eligible(spec):
    return spec.direction == "OUT" and spec.protocol == "SACN"


def check_group(spec, view, rows, retry):
    if not eligible(spec) or not view.cid:
        raise ValueError("Choisir une sortie sACN unicast avec CID local.")
    if retry:
        raise ValueError(f"Attendre {retry} ms puis relire et préparer la sortie.")
    if rows:
        raise ValueError(f"Couper d’abord la sortie synchronisée nº {rows[0].slot}.")
    for flow in view.outputs:
        other = flow.spec
        if other.slot != spec.slot and spec.first <= other.last and other.first <= spec.last:
            raise ValueError(f"Des univers sont déjà émis par la sortie sACN nº {other.slot}.")


def parse(fields, view):
    if len(fields) != 3 or fields[0] != f"revision={view.revision}":
        raise ValueError("Révision de sortie différente. Relire les lignes.")
    delay = net.take(fields[1], "retry_ms")
    retry = net.number(delay, "Délai de protection", 0, 2500)
    if delay != str(retry):
        raise ValueError("Délai de protection ambigu.")
    raw = net.take(fields[2], "output")
    if raw == "-":
        return retry, ()
    v = raw.split("@")
    if (not view.cid or retry or len(v) != 10 or "," in raw
            or any(f.startswith("0") and len(f) > 1 for f in v)):
        raise ValueError("Relevé de sortie Sync sACN incohérent.")
    slot = net.number(v[0], "Numéro de sortie", 1, 16)
    generation = net.number(v[1], "Génération", 1, view.revision)
    target = net.number(v[2], "Adresse de synchronisation", 1, 63999)
    flow = view.slots.get(slot)
    if (not flow or not eligible(flow.spec) or flow.generation != generation or flow.state == "READY"
            or v[3] not in STATES or (flow.state == "FAULT") != (v[3] == "FAULT")):
        raise ValueError("Sortie de synchronisation absente ou périmée.")
    check_group(flow.spec, view, (), 0)
    age = None if v[4] == "-" else net.number(v[4], "Âge", 0, net.MAX)
    width = flow.spec.universes
    present = net.number(v[5], "Masque de présence", 0, (1 << width)-1)
    markers = net.number(v[6], "Repères", 0, net.MAX)
    seq = None if v[7] == "-" else net.number(v[7], "Numéro de repère", 0, 255)
    aborted = net.number(v[8], "Abandons", 0, 1)
    partial = net.number(v[9], "Niveaux sans repère", 0, width)
    if ((age is None) != (markers == 0) or (seq is None) != (markers == 0)
            or (v[3] == "LIVE") != bool(present) or (present and not markers)
            or (aborted and v[3] != "FAULT") or (partial and not aborted)):
        raise ValueError("Compteurs de sortie Sync sACN incompatibles.")
    return 0, (Record(slot, generation, target, v[3], age, present, markers, seq, aborted, partial),)


def sequence(before, after):
    if before.markers and after.markers < net.MAX:
        expected = (before.sequence + after.markers - before.markers) % 256
        if expected != after.sequence:
            raise ValueError("Le numéro du repère ne suit pas le compteur d’émission.")
    if before.aborted and before.partial != after.partial:
        raise ValueError("Le lot interrompu a changé sans nouvel armement.")


def details(row, spec):
    universes = (str(spec.first+i) for i in range(spec.universes) if row.present & (1 << i))
    present = ", ".join(universes) or "aucun"
    age = "—" if row.age is None else f"{row.age} ms"
    return (f"Gén. {row.generation} · Âge {age} · Repères {row.markers} · Présents {present}"
            f" · Abandons {row.aborted} · Niveaux remis avant abandon {row.partial}")


def question(plan, cid):
    spec = plan.value
    target = plan.sacn_address or "à vérifier"
    return (f"Sortie nº {spec.slot} · {spec.span} · Sync sACN {target} · Émission réelle\n"
            f"Poste {spec.local}/{spec.prefix}:{spec.local_port}  CID {cid}\n"
            f"Vers {spec.remote_socket}  Priorité {spec.priority} · Force 0")
