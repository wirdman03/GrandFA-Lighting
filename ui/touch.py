"""Deux contacts sur huit faders. Ni Tk, ni pilote, ni envoi depuis ce module."""
from dataclasses import dataclass
from itertools import count
import re
import time
from typing import NamedTuple

if __package__:
    from . import surface_cue_number as cues3
else:
    import surface_cue_number as cues3


# L'identifiant doit survivre à la fermeture puis réouverture de la vue.
_TAGS = count(time.monotonic_ns())
MAX_AGE = .150                 # échantillon trop ancien pour être appliqué
MAX_GAP = .250                 # boucle d'interface interrompue
MAX_ACK = .500                 # ne jamais réessayer un MOVE
MAX_IDLE = 2.0                 # doigt immobile ou état WING périmé
INTERVAL = 1 / 30
MAX_QUEUE = 64


class Rail(NamedTuple):
    target: str
    level: int
    live: bool

    @property
    def sequence(self):
        return self.target.split(":")[0]


def snapshot(msg):
    """Refuser le tableau entier s'il manque un champ ou si une case se répète."""
    fields = msg.split()
    if not (3 <= len(fields) <= 11 and fields[:2] == ["OK", "WING"]
            and re.fullmatch(r"page=[1-9][0-9]{0,4}", fields[2])):
        raise ValueError("Page illisible")
    page = int(fields[2][5:])
    if page > 65535:
        raise ValueError("Page hors plage")
    rails = {}
    levels = {}
    for field in fields[3:]:
        m = re.fullmatch(r"([1-8])@([1-9][0-9]{0,4}):([0-9.]{1,8})@([0-9]{1,5})@([01])", field)
        if not m or int(m[1]) in rails or max(int(m[2]), int(m[4])) > 65535:
            raise ValueError("Exécuteur illisible")
        cues3.parse_wire(m[3])
        level = int(m[4])
        if levels.setdefault(m[2], level) != level:
            raise ValueError("Niveaux incompatibles pour une même séquence")
        rails[int(m[1])] = Rail(f"{m[2]}:{m[3]}", level, m[5] == "1")
    return page, rails


class Tracks(NamedTuple):
    width: int
    height: int

    @property
    def ready(self):
        return self.width >= 8*76 and self.height >= 260

    @property
    def top(self):
        return 94

    @property
    def bottom(self):
        return self.height-60

    def band(self, slot):
        return (slot-1)*self.width//8+5, slot*self.width//8-5

    def locate(self, x, y):
        if not self.ready or not 0 <= x < self.width or not self.top-20 <= y <= self.bottom+20:
            return None
        slot = x*8//self.width+1
        left, right = self.band(slot)
        return slot if left <= x < right else None

    def y(self, value):
        return self.bottom-((self.bottom-self.top)*value+32767)//65535

    def value(self, y):
        span = self.bottom-self.top
        return min(65535, max(0, ((self.bottom-y)*65535+span//2)//span))


class Event(NamedTuple):
    kind: str
    pointer: int
    x: int
    y: int
    at: float


class Queue:
    """Un tampon borné local à la vue, vidé par Tk. Le pilote n'appelle jamais Tk."""
    def __init__(self):
        self.items = []
        self.lost = False

    def put(self, event):
        if self.lost:
            return
        if event.kind == "abort" or len(self.items) >= MAX_QUEUE:
            self.items.clear()
            self.lost = True
            return
        # Une fin de contact invalide aussi les points en file de ce doigt.
        if event.kind in ("up", "cancel"):
            self.items = [p for p in self.items if p.pointer != event.pointer]
        self.items.append(event)

    def drain(self):
        items, self.items = self.items, []
        if self.lost:
            self.lost = False
            return [Event("abort", 0, 0, 0, 0)]
        return items


@dataclass
class Grip:
    slot: int
    start: int
    y: int
    seen: float
    reached: bool
    moved: bool = False
    captured: bool = False
    pending: int = 0
    block: object | None = None


class Sent(NamedTuple):
    command: str
    grip: Grip
    at: float


class Contacts:
    """Liaison stricte doigt → piste → séquence, un aller-retour à la fois."""
    def __init__(self):
        self.page = None
        self.rails = {}
        self.tracks = Tracks(0, 0)
        self.stamp = self.last_tick = self.armed_at = 0
        self.active = {}
        self.sent = {}
        self.last_send = {}
        self.enabled = False
        self.note = "Vérifier la page puis activer les rails."

    def update(self, page, rails, now):
        if self.enabled:
            if page != self.page or {i: v.target for i, v in rails.items()} != {
                    i: v.target for i, v in self.rails.items()}:
                self.stop("Page ou affectation modifiée.")
            else:
                slots = {g.slot for g in self.active.values()} | {s.grip.slot for s in self.sent.values()}
                for slot in slots:
                    # Une autre surface a déplacé cette séquence. Ne jamais
                    # reprendre en utilisant le doigt encore posé.
                    if self.rails[slot].level != rails[slot].level:
                        self.stop("Niveau modifié ailleurs.")
                        break
        self.page, self.rails, self.stamp = page, dict(rails), now

    def start(self, tracks, now):
        if not tracks.ready:
            self.stop("Agrandir la fenêtre pour dégager les rails.")
        elif not self.page or not self.rails or not 0 <= now-self.stamp < MAX_IDLE:
            self.stop("En attente d’une page récente et affectée.")
        else:
            self.tracks = tracks
            self.last_tick = self.armed_at = now
            self.enabled = True
            self.note = ""
        return self.enabled

    def stop(self, reason):
        self.enabled = False
        self.note = reason
        self.active.clear()
        self.sent.clear()

    def _watch(self, now):
        if not self.enabled:
            return False
        if not 0 <= now-self.last_tick < MAX_GAP:
            self.stop("Interface retardée. Relâcher les commandes.")
        elif not 0 <= now-self.stamp < MAX_IDLE:
            self.stop("État de la page expiré.")
        elif any(not 0 <= now-p.at < MAX_ACK for p in self.sent.values()):
            self.stop("Moteur sans réponse. Vérifier les niveaux.")
        else:
            for pointer, grip in tuple(self.active.items()):
                if now-grip.seen >= MAX_IDLE:
                    del self.active[pointer]
                    self.note = "Contact expiré. Reprendre le niveau."
        return self.enabled

    def _event(self, event, now, block=None):
        kind, pointer, x, y, at = event
        if kind == "abort":
            self.stop("Contacts interrompus. Relâcher les commandes.")
            return
        if (kind not in ("down", "move") or at < self.armed_at or not 0 <= now-at < MAX_AGE
                or type(pointer) is not int or not 1 <= pointer <= 65535
                or type(x) is not int or type(y) is not int):
            self.active.pop(pointer, None)
            return
        grip = self.active.get(pointer)
        slot = self.tracks.locate(x, y)
        if kind == "down":
            if grip:
                del self.active[pointer]  # identifiant dupliqué, attendre un nouvel appui
                return
            if slot not in self.rails or len(self.active) >= 2:
                return
            rail = self.rails[slot]
            if any(self.rails[g.slot].sequence == rail.sequence for g in self.active.values()) or any(
                    self.rails[s.grip.slot].sequence == rail.sequence for s in self.sent.values()):
                self.note = "Un seul contact par séquence."
                return
            self.note = ""
            self.active[pointer] = Grip(slot, y, y, at, abs(y-self.tracks.y(rail.level)) <= 3,
                                        block=block)
        elif grip:
            if slot != grip.slot or at < grip.seen:
                del self.active[pointer]
                self.note = "Contact hors piste ou retardé."
                return
            target = self.tracks.y(self.rails[slot].level)
            if min(grip.y, y) <= target <= max(grip.y, y):
                grip.reached = True
            grip.y, grip.seen = y, at
            grip.moved |= abs(grip.start-y) >= 5

    def tick(self, events, now, block=None):
        """Seule méthode qui produit des commandes. Aucun envoi à la remontée."""
        if not self._watch(now):
            return []
        self.last_tick = now
        for event in events:
            self._event(event, now, block)
            if not self.enabled:
                return []
        lines = []
        for g in self.active.values():
            # Never switch an already pressed finger to the ticket of a
            # later read. A remote capture may be invisible in the level.
            if ((g.block is None) != (block is None)
                    or g.block is not None and g.block.revision != block.revision):
                self.stop("Révision ou protection modifiée. Reprendre les rails.")
                return []
            rail = self.rails[g.slot]
            if (not g.reached or not g.moved or g.pending or now-g.seen >= MAX_AGE
                    or now-self.last_send.get(g.slot, -1) < INTERVAL):
                continue
            # Semer l'historique moteur à la valeur exacte affichée avant
            # tout déplacement. La valeur native 16 bits peut être entre pixels.
            value = self.tracks.value(g.y) if g.captured else rail.level
            if g.captured and (value == rail.level or
                               (0 < value < 65535 and g.y == self.tracks.y(rail.level))):
                continue
            tag = g.block.take() if g.block else next(_TAGS) % (2**63-1)+1
            if tag is None:
                self.stop("Relire les niveaux avant de reprendre.")
                return []
            revision = f" {g.block.revision}" if g.block else ""
            line = f"EXEC {self.page}:{g.slot} MOVE {value} {rail.target} {rail.level}{revision} {tag}"
            g.pending = tag
            self.sent[tag] = Sent(line, g, now)
            self.last_send[g.slot] = now
            lines.append(line)
        return lines

    def reply(self, msg, now):
        """Ignorer les accusés d'un geste précédent, même sur la même piste."""
        fields = msg.split()
        if fields[:2] == ["ERR", "EXEC"] and len(fields) > 2 and fields[2].startswith("#"):
            raw = fields[2][1:]
        elif fields[:2] == ["OK", "EXEC"] and len(fields) >= 8 and fields[3] == "MOVE":
            # La longueur de l’accusé ne suffit pas pour départager les deux
            # formes. Un champ supplémentaire reste un refus du geste connu.
            raw = next((text for i, text in enumerate(fields[7:9], 7)
                        if re.fullmatch(r"[1-9][0-9]{0,19}", text)
                        and int(text) in self.sent
                        and len(self.sent[int(text)].command.split()) == i), "")
        else:
            return False
        if not re.fullmatch(r"[1-9][0-9]{0,19}", raw):
            return False
        tag = int(raw)
        if tag not in self.sent or not self._watch(now):
            return False
        request = self.sent.pop(tag)
        if msg != f"OK {request.command} captured=true":
            self.stop("Prise refusée. Relire les niveaux.")
            return True
        grip = request.grip
        grip.captured, grip.pending = True, 0
        level = int(fields[4])
        for i, rail in tuple(self.rails.items()):
            if rail.sequence == self.rails[grip.slot].sequence:
                self.rails[i] = rail._replace(level=level)
        return True
