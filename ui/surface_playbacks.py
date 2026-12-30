"""Lectures de huit ou quinze exécuteurs et gestes protégés sur leurs cases."""

import base64

from dataclasses import dataclass
import re

if __package__:
    from . import surface_cue_number as cue_ids
else:
    import surface_cue_number as cue_ids

SLOTS = 8
WING_SLOTS = 15
MAX_WING = 65535 // WING_SLOTS
MAX = 2**64 - 1


@dataclass(frozen=True)
class Strip:
    slot: int
    sequence: int
    cue: cue_ids.CueId
    name: str
    active: cue_ids.CueId
    mode: str
    priority: int
    fader: int
    soft: bool
    state: str
    total: int
    left: int
    pulse: str
    pulse_left: int
    sample: int | None = None
    active_name: str = ""
    next_cue: cue_ids.CueId = 0
    next_name: str = ""
    previous_cue: cue_ids.CueId = 0
    transport_stamp: int | None = None

    @property
    def target(self):
        return f"{self.sequence}:{self.cue}"

    @property
    def live(self):
        return self.active == self.cue


@dataclass(frozen=True)
class Bank:
    revision: int
    page: int
    master: int
    blind: bool
    selected: int
    first: int
    strips: tuple[Strip | None, ...]
    wing: int | None = None

    @property
    def first_slot(self):
        return _span(self.wing)[0]


def _require(ok):
    if not ok:
        raise ValueError("Relevé ou geste des exécuteurs invalide")


def _int(value, low=0, high=65535):
    _require(type(value) is int and low <= value <= high)
    return value


def _span(wing):
    if wing is None:
        return 1, SLOTS
    end = _int(wing, 1, MAX_WING) * WING_SLOTS
    return end - WING_SLOTS + 1, end


def _request(verb, tag, wing):
    _int(tag, 1, MAX)
    _span(wing)
    # Append CUES3 after the optional WINGID pair once supported.
    return f"{verb} {tag}" + ("" if wing is None else f" WINGID {wing}")


def request(tag, wing=None):
    """Lire les voies sans réserver de gestes."""
    return _request("PLAYBACKS", tag, wing)


def ticket(tag, wing=None):
    """Demander un bloc pour les seules cases de cette fenêtre."""
    return _request("WING", tag, wing)


def _number(text, low=0, high=65535):
    _require(
        1 <= len(text) <= 20
        and text.isascii()
        and text.isdecimal()
        and (text == "0" or not text.startswith("0"))
    )
    return _int(int(text), low, high)


def _label(text):
    if text == "-":
        return ""
    _require(re.fullmatch(r"(?:[0-9A-F]{2}){1,80}", text))
    label = bytes.fromhex(text).decode("utf-8")
    _require(
        label == label.strip() and not re.search(r"[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]", label)
    )
    return label


def _compact_label(text):
    if text == "-":
        return ""
    _require(0 < len(text) <= 108)
    raw = base64.b64decode(text, validate=True)
    _require(base64.b64encode(raw).decode("ascii") == text)
    return _label(raw.hex().upper())


def _strip(word, wing):
    fields = word.split("@")
    active_name, next_cue, next_name = "", 0, ""
    previous_cue, transport_stamp = 0, None
    if wing is not None:
        _require(len(fields) == 21)
        active_name = _compact_label(fields[16])
        next_cue = cue_ids.parse_wire(fields[17], allow_zero=True)
        next_name = _compact_label(fields[18])
        previous_cue = cue_ids.parse_wire(fields[19], allow_zero=True)
        transport_stamp = _number(fields[20], 0, MAX)
        del fields[16:]
    (
        kind,
        slot,
        seq,
        cue,
        name,
        active,
        mode,
        priority,
        fader,
        soft,
        state,
        total,
        left,
        pulse,
        pulse_left,
        sample,
    ) = fields
    _require(kind == "S" and state in ("IDLE", "RUNNING", "HELD"))
    _require(mode in ("HTP", "LTP", "SWAP", "SUPER") and pulse in ("-", "FLASH", "SOLO", "TEMP"))
    s = Strip(
        _number(slot, *_span(wing)),
        _number(seq, 1),
        cue_ids.parse_wire(cue),
        _label(name),
        cue_ids.parse_wire(active, allow_zero=True),
        mode,
        _number(priority, 0, 255),
        _number(fader),
        bool(_number(soft, 0, 1)),
        state,
        _number(total, 0, 2 * (2**32 - 1)),
        _number(left, 0, 2 * (2**32 - 1)),
        "" if pulse == "-" else pulse,
        _number(pulse_left, 0, 5000),
        None if sample == "-" else _number(sample),
        active_name,
        next_cue,
        next_name,
        previous_cue,
        transport_stamp,
    )
    if wing is not None:
        if not s.active:
            _require(not active_name and next_cue == s.cue)
        _require(next_cue > s.active if next_cue else not next_name)
        _require(not previous_cue or previous_cue < s.active)
    _require((s.active == 0) == (s.state == "IDLE") and s.left <= s.total)
    _require(s.active or s.total == 0)
    _require(not s.soft or s.mode == "LTP")
    _require(bool(s.pulse) == bool(s.pulse_left))
    # Un Follow peut avoir dépassé la cue affectée, mais la séquence doit jouer.
    _require(s.pulse != "TEMP" or s.active)
    return s


def parse(message, tag, wing=None):
    """Une seule page ordonnée, avec None pour chacune des cases libres."""
    _int(tag, 1, MAX)
    start, end = _span(wing)
    width = end - start + 1
    limit = 4096 if wing is None else 8192
    _require(isinstance(message, str) and 0 < len(message) < limit
             and message.isascii() and message.isprintable())
    parts = message.split(" ")
    if wing is not None:
        _require(len(parts) >= 11 and parts[4] == f"wing={wing}")
        del parts[4]
    _require(parts[:3] == ["OK", "PLAYBACKS", f"#{tag}"] and 10 <= len(parts) <= 10 + width)
    fields = {}
    for field, word in zip(
        ("revision", "page", "master", "blind", "selected", "first", "assigned"), parts[3:10]
    ):
        key, sep, value = word.partition("=")
        _require(sep and key == field)
        fields[key] = value
    _require(_number(fields["assigned"], 0, width) == len(parts) - 10)
    selected, first = _number(fields["selected"]), _number(fields["first"])
    _require(bool(selected) == bool(first))
    strips = [None] * width
    previous = 0
    sequences, names = {}, {}
    for word in parts[10:]:
        s = _strip(word, wing)
        _require(s.slot > previous)
        previous = s.slot
        # Two slots may have different targets, yet share one sequence clock.
        status = (s.active, s.mode, s.priority, s.fader, s.soft, s.state, s.total, s.left)
        status += (s.transport_stamp, s.previous_cue, s.next_cue if s.active else 0)
        _require(sequences.setdefault(s.sequence, status) == status)
        labels = [(s.cue, s.name)]
        if wing is not None:
            labels.extend(((s.active, s.active_name), (s.next_cue, s.next_name)))
        for cue, label in labels:
            if cue:
                _require(names.setdefault((s.sequence, cue), label) == label)
        strips[s.slot - start] = s
    if wing is not None:
        # An adjacent cue cannot skip another visible cue on this sequence.
        for seq, cue in names:
            active, *_, predecessor, successor = sequences[seq]
            if cue < active:
                _require(cue <= predecessor < active)
            if active and cue > active:
                _require(0 < successor <= cue)
    return Bank(
        _number(fields["revision"], 0, MAX),
        _number(fields["page"], 1),
        _number(fields["master"]),
        bool(_number(fields["blind"], 0, 1)),
        selected,
        first,
        tuple(strips),
        wing,
    )


class Controls:
    """Un bloc WING consommé localement dans l’ordre des gestes, sans envoi."""

    def __init__(self, bank, block):
        self.bank = bank
        self.base = block.base
        self._block = block
        self._navigated = set()

    def _at(self, slot):
        start, end = _span(self.bank.wing)
        return self.bank.strips[_int(slot, start, end) - start]

    def _strip(self, slot):
        item = self._at(slot)
        _require(item is not None)
        return item

    def _take(self):
        tag = self._block.take()
        _require(tag is not None)
        return tag

    def _action(self, slot, action):
        target = self._strip(slot).target
        return f"EXEC {self.bank.page}:{slot} {action} {target} {self.bank.revision} {self._take()}"

    def go(self, slot):
        return self._action(slot, "GO")

    def stop(self, slot):
        return self._action(slot, "STOP")

    def _transport_tag(self, strip):
        if self.bank.wing is None or strip.transport_stamp is None:
            raise ValueError("Ce geste nécessite un relevé WINGID.")
        if strip.sequence in self._navigated or strip.transport_stamp == MAX:
            raise ValueError("Relire la séquence avant un autre geste.")
        tag = self._take()
        self._navigated.add(strip.sequence)
        return tag

    def temp(self, slot, off_ms=0):
        """Un départ au repos et un retrait par le même jeton, même après Follow."""
        strip = self._strip(slot)
        _int(off_ms, 0, 60_000)
        _require(strip.state == "IDLE" and not strip.active and not strip.pulse)
        tag = self._transport_tag(strip)
        address = f"{self.bank.page}:{slot}"
        down = (
            f"EXEC {address} TEMP 5000 {off_ms} {strip.target} "
            f"{strip.transport_stamp} {self.bank.revision} {tag}"
        )
        return down, f"EXEC {address} UP {tag}"

    def _navigate(self, strip, action, destination):
        if not destination:
            raise ValueError("Aucune cue disponible dans ce sens.")
        tag = self._transport_tag(strip)
        return (
            f"EXEC {self.bank.page}:{strip.slot} {action} {strip.target} "
            f"{strip.active}:{destination} {strip.transport_stamp} {self.bank.revision} {tag}"
        )

    def next(self, slot):
        """Au repos, démarrer sur la cue affectée. En lecture, avancer d'une cue."""
        strip = self._strip(slot)
        return self._navigate(strip, "NEXT", strip.next_cue)

    def previous(self, slot):
        strip = self._strip(slot)
        return self._navigate(strip, "BACK", strip.previous_cue)

    def pause(self, slot):
        """Un seul sens explicite par ticket, selon la pause affichée."""
        strip = self._strip(slot)
        if not strip.active:
            raise ValueError("Aucune cue en lecture sur cet exécuteur.")
        return self._navigate(strip, "RESUME" if strip.state == "HELD" else "HOLD", strip.active)

    def move(self, slot, value, expected=None):
        """Le niveau attendu vient du relevé ou du dernier MOVE confirmé."""
        strip = self._strip(slot)
        level = strip.fader if expected is None else _int(expected)
        return (
            f"EXEC {self.bank.page}:{slot} MOVE {_int(value)} {strip.target} "
            f"{level} {self.bank.revision} {self._take()}"
        )

    def press(self, slot, action="FLASH", ms=5000):
        """Conserver UP dès le pressage, même si son reçu tarde."""
        _require(action in ("FLASH", "SOLO") and not self._strip(slot).pulse)
        down = self._action(slot, f"{action} {_int(ms, 1, 5000)}")
        return down, f"EXEC {self.bank.page}:{slot} UP {down.rsplit(' ', 1)[1]}"

    def assign(self, slot, target):
        strip = self._at(slot)
        before = strip.target if strip else "-"
        if target is None:
            target = "-"
        else:
            cue_ids.parse_address(target)
        _require(target != before and self.bank.revision < MAX)
        return f"WINGEDIT {self.bank.revision} {self._take()} " f"{self.bank.page}:{slot} {before} {target}"


def authorize(bank, message, tag, last=0):
    """Vérifier le numéro de fenêtre et toutes ses voies avant le premier geste."""
    if __package__:
        from .wing_guard import BLOCK, LOW, Block, reading
    else:
        from wing_guard import BLOCK, LOW, Block, reading

    _int(tag, 1, MAX)
    _int(last, 0, MAX)
    _require(isinstance(message, str) and isinstance(bank, Bank))
    start, end = _span(bank.wing)
    _require(len(bank.strips) == end - start + 1)
    rows = ""
    for slot, s in enumerate(bank.strips, start):
        if s is not None:
            _require(isinstance(s, Strip) and s.slot == slot)
            _int(s.sequence, 1)
            _require(cue_ids.valid(s.cue) and cue_ids.valid(s.active, allow_zero=True))
            _require(cue_ids.valid(s.next_cue, allow_zero=True)
                     and cue_ids.valid(s.previous_cue, allow_zero=True))
            rows += f" {slot}@{s.target}@{s.fader}@{int(s.live)}"
            if bank.wing is not None:
                _int(s.transport_stamp, 0, MAX)
                rows += f"@{s.active}@{int(s.state == 'HELD')}@{s.transport_stamp}"
    marker = ""
    if bank.wing is None:
        _require(len(message) <= 512)
        page, _, block = reading(message, tag, last)
        _require(bank.page == page and bank.revision == block.revision)
    else:
        _require(0 < len(message) < 1024 and message.isascii() and message.isprintable())
        _, raw, revision = message.rsplit(" ", 2)
        base = _number(raw.removeprefix("base="), LOW, MAX)
        _require(base % BLOCK == 0 and base > last)
        _require(_number(revision.removeprefix("revision="), 0, MAX) == bank.revision)
        block = Block(base, bank.revision)
        marker = f"wing={bank.wing} "
    expected = f"OK WING #{tag} {marker}page={bank.page}{rows} base={block.base} revision={bank.revision}"
    _require(message == expected)
    return Controls(bank, block)
