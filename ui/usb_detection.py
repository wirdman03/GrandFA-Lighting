"""Read-only troubleshooting on explicit request. Never identifies or opens a port."""

from dataclasses import dataclass
import queue
import re
import subprocess
import sys
import threading


MAC = sys.platform == "darwin"
# The IOUSB plane shows USB attachments independently of the serial driver.
# Read names for broad hints only. Do not request properties or serial numbers.
_REGISTRY = ("/usr/sbin/ioreg", "-p", "IOUSB", "-w", "0")
_DEVICE = re.compile(
    rb"^[ |]*\+-o (.{1,512})\s+<class (?:IOUSBHostDevice|IOUSBDevice), id (0x[0-9a-fA-F]{1,16}),"
)
_HINT = re.compile(rb"(?i)(?:enttec|(?:^|[^a-z])dmx|ftdi|ft23[0-9]|usb[\s_-]*serial)")


@dataclass(frozen=True)
class Bus:
    # Opaque local registry handles stay in memory while comparing two readings.
    nodes: frozenset
    lighting: bool
    serial: bool


def decode(raw):
    """Return an anonymous observation, or None if the tree is unrecognisable."""
    if len(raw) > 1024 * 1024 or not raw.startswith(b"+-o Root  <class IORegistryEntry,"):
        return None
    nodes = set()
    lighting = serial = False
    for row in raw.splitlines()[1:]:
        match = _DEVICE.match(row)
        if not match:
            if b"<class IOUSBHostDevice," in row or b"<class IOUSBDevice," in row:
                return None
            continue
        name, identity = match.groups()
        if identity in nodes or len(nodes) >= 512:
            return None
        nodes.add(identity)
        lower = name.lower()
        lighting |= b"enttec" in lower or bool(re.search(rb"(?:^|[^a-z])dmx", lower))
        serial |= bool(_HINT.search(name))
    return Bus(frozenset(nodes), lighting, serial)


def inspect_bus():
    if not MAC:
        return None
    try:
        process = subprocess.run(
            _REGISTRY, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=2, check=True, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
            cwd="/", close_fds=True,
        )
        return decode(process.stdout)
    except (OSError, subprocess.SubprocessError):
        return None


def _deliver(box):
    box.put(inspect_bus())


class Probe:
    """Poll a private mailbox from Tk. A retired reader cannot update a later request."""

    def __init__(self):
        self.last = None
        self.clear()

    def clear(self, *, history=False):
        self.box = None
        self.result = None
        if history:
            self.last = None

    def start(self):
        if not MAC or self.box is not None:
            return
        self.box = queue.SimpleQueue()
        try:
            threading.Thread(target=_deliver, args=(self.box,), daemon=True).start()
        except (OSError, RuntimeError):
            self.box.put(None)

    def update(self):
        if self.box is None:
            return False
        try:
            bus = self.box.get_nowait()
        except queue.Empty:
            return False
        self.box = None
        self.result = bus_message(self.last, bus)
        self.last = bus
        return True


def bus_message(previous, bus):
    if bus is None:
        return ("Lecture USB indisponible",
                "Sur le Mac, ouvre Informations système → USB.",
                "Vérifie si le boîtier apparaît quand tu le rebranches.",
                "Relance ensuite la recherche des ports.")
    if bus.lighting:
        return ("Nom DMX ou ENTTEC repéré",
                "Le Mac voit un nom lié à l’éclairage sur le bus USB.",
                "Ferme les autres logiciels DMX puis recherche les ports.",
                "Toujours vide ? Vérifie le port série virtuel du boîtier.")
    if bus.serial:
        return ("Indice de liaison série USB",
                "Un nom évoque une puce série. Vérifie le modèle.",
                "Ferme les autres logiciels DMX puis recherche les ports.",
                "Ce nom seul ne confirme pas la présence de ton boîtier.")
    if previous is not None:
        if bus.nodes - previous.nodes:
            return ("Nouvel appareil USB",
                    "Le branchement a changé. Modèle à vérifier.",
                    "Clique sur Rechercher les ports pour actualiser la liste.",
                    "Si elle reste vide, vérifie le port série virtuel.")
        if previous.nodes - bus.nodes:
            return ("Départ USB observé",
                    "Un appareil a disparu de l’inventaire du Mac.",
                    "Rebranche le boîtier puis vérifie l’USB à nouveau.",
                    "Clique ensuite sur Rechercher les ports.")
        return ("Aucun changement USB",
                "Aucun appareil ajouté depuis la dernière vérification.",
                "Essaie un autre câble de données ou un autre port USB.",
                "Vérifie à nouveau puis relance la recherche des ports.")
    return ("Aucun nom DMX reconnu",
            "Pour comparer, débranche uniquement le boîtier au repos.",
            "Vérifie l’USB, rebranche-le puis vérifie une seconde fois.",
            "Clique ensuite sur Rechercher les ports.")
