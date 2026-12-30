"""Feuille vidéo de la cue. Lectures du moteur local, sans catalogue ni envoi."""

from collections import deque
from dataclasses import dataclass
import re
import struct
from functools import lru_cache
import time

if __package__:
    from . import surface_cue_number as cue_ids, mapper_rehearsal as rehearsal
    from . import mapper_bindings as maps, mapper_cues as cues, mapper_link as osc, mapper_midi as midi
    from . import surface_data as data, surface_sheet as sheet
    from .surface_paint import BLACK, WHITE, SOFT, DIM, KEY, SELECT, GREEN, RED, ORANGE, YELLOW, BLUE, PURPLE
else:
    import surface_cue_number as cue_ids, mapper_rehearsal as rehearsal
    import mapper_bindings as maps, mapper_cues as cues, mapper_link as osc, mapper_midi as midi
    import surface_data as data, surface_sheet as sheet
    from surface_paint import BLACK, WHITE, SOFT, DIM, KEY, SELECT, GREEN, RED, ORANGE, YELLOW, BLUE, PURPLE


PREFIX = "mapper:"
PERIOD, TIMEOUT, CHECK_LIMIT, FRESH = 0.08, 3.0, 6.0, 15.0
BRIDGE, MAPPED, PORTS, PLANS = "BRIDGE STATUS", "BRIDGE MAPPED", "MIDI STATUS", "MCLIVE STATUS"
LIMITS = {
    "SURFACE": 8189,
    "MAPVIEW": 34000,
    "MCVIEW": 2048,
    BRIDGE: 512,
    MAPPED: 512,
    PORTS: 65536,
    PLANS: midi.LIMIT,
}
FILTERS = ("Tous", "Lien", "OSC", "MIDI")
TAG = r"([1-9][0-9]{0,19})"
ADDRESS = r"([1-9][0-9]{0,4}:[0-9.]{1,8})"
QUERY = re.compile(
    rf"(?:MAPVIEW {ADDRESS} (?:0|8|16|24)|MCVIEW {ADDRESS}|"
    rf"BRIDGE STATUS|MIDI STATUS|MCLIVE STATUS) {TAG}"
)
NUMBERED_QUERY = re.compile(rf"MCLIVE STATUS {TAG} PLANS")
MAPPED_QUERY = re.compile(rf"BRIDGE MAPPED {TAG} {ADDRESS}")
ANSWER = re.compile(
    rf"(OK|ERR) (SURFACE|MAPVIEW|MCVIEW|BRIDGE STATUS|BRIDGE MAPPED|"
    rf"MIDI STATUS|MCLIVE(?: STATUS)?) #{TAG}(?= |$)"
)
# Une autre fenêtre peut demander le ticket zéro pour un état MIDI.
# La feuille elle-même exige toujours un ticket privé strictement positif.
OBSERVED_ZERO = re.compile(r"(OK) (MCLIVE STATUS) #(0)(?= |$)")
EDIT = re.compile(
    r"OK (?:MAPSET|MAPDROP|MAPCHANGE|MCSET|MCDROP|MCCHANGE|LINK|UNLINK|"
    r"UNDO|REDO)(?: |$)"
)
SWITCH = re.compile(
    r"OK (?:BRIDGE (?:TARGET|ARM|OFF|LINK|MAP|UNMAP|REARM)|"
    r"MIDI (?:OUTPUT|OFF)|MCLIVE (?:ARM|OFF)|STOP ALL|RELEASE)(?: |$)"
)


def valid_query(text):
    """Extension de poll_display limitée à une seule adresse et aux états locaux."""
    if type(text) is not str:
        return False
    if m := QUERY.fullmatch(text):
        address, tag = m[1] or m[2], m[3]
    elif m := NUMBERED_QUERY.fullmatch(text):
        address, tag = None, m[1]
    elif m := MAPPED_QUERY.fullmatch(text):
        address, tag = m[2], m[1]
    else:
        return False
    if address:
        try:
            cue_ids.parse_address(address)
        except ValueError:
            return False
    return int(tag) <= maps.MAX64


@lru_cache(maxsize=512)
def _cached_compact(raw):
    """Shortest OSC binary32 round trip. Never use this display as a payload."""
    value = struct.unpack(">f", raw)[0]
    options = []
    for precision in range(1, 10):
        text = format(value, f".{precision}g")
        try:
            if struct.pack(">f", float(text)) == raw:
                options.append(text)
                # Small integral powers of ten read more naturally as plain digits.
                if "e" not in text or abs(value) > 1e8:
                    break
        except OverflowError:
            continue
    return min(options, key=len) if options else format(value, ".9g")


def _compact(value):
    return _cached_compact(struct.pack(">f", value))


def _label_value(row):
    if row.kind == "F":
        return _compact(row.value)
    if row.kind in maps.VECTORS:
        return ", ".join(_compact(x) for x in row.value)
    return cues._value(row)


def _ticket(kind):
    # Compteurs des éditeurs qui peuvent être ouverts simultanément.
    if kind == "SURFACE":
        if __package__:
            from .surface import TAGS
        else:
            from surface import TAGS
        return next(TAGS)
    if kind in ("MAPVIEW", MAPPED):
        return next(cues.REQUESTS)
    if kind == BRIDGE:
        return next(osc.REQUESTS)
    return next(midi.TAGS) & maps.MAX64


@dataclass(frozen=True, slots=True)
class _Read:
    kind: str
    tag: int
    serial: int
    sent: float
    start: int


@dataclass(frozen=True, slots=True)
class _Row:
    family: str
    number: str
    target: str
    kind: str
    value: str
    state: str
    detail: str


def _status(kind, parts, revision, *, identified=True):
    # Les compteurs de trafic sont globaux. Leur variation ne change aucune
    # admission et ils ne donnent aucune preuve de l'envoi de la cue.
    if kind == BRIDGE:
        return osc.status(parts)._replace(sent=0, errors=0, dropped=0)
    if kind == PORTS:
        return {
            link.source: link._replace(packets=0, size=0, dropped=0, errors=0)
            for link in midi.parse_status(parts).links.values()
            if link.direction == "OUT"
        }
    live = midi.parse_live(parts, identified=identified)
    if live.revision != revision:
        raise ValueError
    return {port: plan._replace(queued=0, rejected=0) for port, plan in live.plans.items()}


class _Check:
    """Encadrer le contrôle par deux relevés concordants, sans interroger les appareils."""

    def __init__(self, snapshot, mc, linked, now):
        self.snapshot, self.mc = snapshot, mc
        self.started = now
        self.observed = {}
        self.indices = None
        checks = []
        if snapshot.rows or linked:
            checks.append(BRIDGE)
        if mc.rows:
            checks.extend((PORTS, PLANS))
        self.queue = deque((*checks, "MCVIEW", *reversed(checks)))

    def _admitted(self, line, tag):
        bridge = self.observed[BRIDGE]
        indices = maps.admitted(line, self.snapshot, bridge.generation, tag)
        if any(
            maps._endpoint(row.token) != (bridge.ip, bridge.port)
            for row in self.snapshot.rows
            if row.index in indices
        ):
            raise ValueError
        return indices

    def accept(self, kind, line, tag, parts, ok):
        if self.queue.popleft() != kind:
            raise ValueError
        if kind == "MCVIEW":
            if not ok or midi.parse_cue(parts, self.mc.address) != self.mc:
                raise ValueError
            return
        if kind == MAPPED:
            self.indices = self._admitted(line, tag) if ok else None
            return
        state = _status(kind, parts, self.mc.revision) if ok else None
        if kind in self.observed:
            if self.observed[kind] != state:
                raise ValueError
            return
        self.observed[kind] = state
        if kind == BRIDGE and state is not None:
            if state.mapped and any(row.token != "-" for row in self.snapshot.rows):
                self.queue.appendleft(MAPPED)
            elif state.mapped is not None:
                self.indices = frozenset()

    def consistent(self):
        plans, ports = self.observed.get(PLANS), self.observed.get(PORTS)
        if plans is None or ports is None:
            return True
        for n, plan in plans.items():
            if not plan.valid:
                continue
            if n not in ports or ports[n].generation != plan.generation or ports[n].state != "ON":
                return False
            if self.mc.address in plan.addresses and not any(row.port == n for row in self.mc.rows):
                return False
        return True

    def changed(self, line, hit):
        """Observer les écarts des autres lecteurs sans consommer leurs réponses."""
        if SWITCH.match(line):
            return True
        if not hit or hit[1] != "OK":
            return False
        kind = hit[2]
        if kind not in self.observed and kind != MAPPED:
            return False
        if len(line) > LIMITS[kind]:
            return True
        try:
            if kind == MAPPED:
                if self.indices is None or f" cue={self.snapshot.cue} " not in line:
                    return False
                return self.indices != self._admitted(line, int(hit[3]))
            parts = line[hit.end() + 1 :].split(" ")
            expected = self.observed[kind]
            if kind == PLANS and parts[2:3] != ["plans=1"]:
                # Les lecteurs historiques ignorent le numéro d'armement.
                # Comparer les seuls champs communs sans toucher à la preuve.
                state = _status(kind, parts, self.mc.revision, identified=False)
                return expected is None or state != {
                    port: plan._replace(serial=None) for port, plan in expected.items()
                }
            return expected != _status(kind, parts, self.mc.revision)
        except ValueError:
            return True

    def midi_state(self, row):
        outputs, plans = self.observed.get(PORTS), self.observed.get(PLANS)
        if outputs is None or plans is None:
            return "Inconnue"
        out, plan = outputs.get(row.port), plans.get(row.port)
        if not out:
            return "Sortie absente"
        if out.state != "ON":
            return "Défaut"
        if not plan:
            return "Non armée"
        if not plan.valid:
            return "Plan périmé"
        return "Admise" if self.mc.address in plan.addresses else "Non admise"


class MapperSheet:
    """Un seul lecteur pour les panneaux visibles. Le bouton Éditer ouvre une autre vue."""

    def __init__(self, v):
        self.v = v
        self.serial = self.repeat_id = 0
        self.reset()

    def reset(self):
        self.process, self.seq = self.v.process, self.v.sequence
        self.key = self.window = self.cue = None
        self.manual = self.fallback = self.cue_start = self.after = 0
        self.filter = FILTERS[0]
        self._clear()

    def _clear(self):
        self.serial += 1
        self.pages = []
        self.pending = self.snapshot = self.mc = self.control = self.probe = None
        self.error = self.notice = ""
        self.age = self.row = 0
        self.focus = None
        self._refresh_repeats()

    def _repeat_view(self, page=None):
        # Une pression ne peut jamais basculer vers un autre relevé.
        self.repeat_id += 1
        self.repeat_page = page

    def _refresh_repeats(self):
        self._repeat_view()
        self.repeat_layout = None
        self.repeats = ()
        if self.mc:
            control = self.control
            observed = control.observed if control else {}
            self.repeats = rehearsal.repetitions(
                self.mc.address, self.cue.video if self._linked() else None, self.snapshot, self.mc,
                bridge=observed.get(BRIDGE), outputs=observed.get(PORTS), plans=observed.get(PLANS),
                indices=control.indices if control else None,
            )

    def _visible(self):
        v = self.v
        modal = getattr(v, "modal", None)
        return (
            v.active
            and not v.keys
            and not v.guard.active
            and (modal == "mapper" or not modal and v.screen.uses("mapper"))
            and v.live
            and v.data is not None
            and v.process is not None
            and v.process is v.desk.proc
            and v.process.poll() is None
            and v.sequence == v.data.sequence
        )

    def _sync(self):
        v = self.v
        if self.process is not v.process or self.seq != v.sequence:
            self.reset()
        key = None
        if self._visible():
            d = v.data
            if self.key is None:
                self.cue_start = d.cue_start if d.cues else 0
            if not self.key or self.key[:2] != (d.revision, d.cue_total):
                self.window = self.cue = None
                self.fallback = d.cues[0].id if d.cues else 0
                if self.cue_start >= d.cue_total:
                    self.cue_start = 0
                if not d.cue_total:
                    self.manual = 0
            if self.window is None and d.cue_start == self.cue_start:
                self.window = d.cues
            target = self.manual or d.active or self.fallback
            key = d.revision, d.cue_total, target
            if not self.cue or self.cue.id != target:
                self.cue = next((c for c in (*d.cues, *(self.window or ())) if c.id == target), None)
                if key == self.key and self.cue is not None:
                    self.row, self.focus = 0, None
                    if self._linked() and (self.control or self.probe):
                        self._expire("Liaison relue · Vérifier")
                    elif self.mc:
                        self._refresh_repeats()
        if key != self.key:
            self._clear()
            self.key = key
            if not key:
                self.cue = self.window = None
            self.v.request()
        if key and not self.error and not self._matches_editor():
            self._fail()
        return key

    def _matches_editor(self):
        """La relecture acceptée par le volet peut précéder celle de la surface."""
        bridge = getattr(self.v.desk, "mapper_link", None)
        if not bridge or not bridge.current_session():
            return True
        if self.key[0] < bridge.last_revision:
            return False
        current = bridge.cues and bridge.cues.snapshot
        if (current and self.snapshot and current.cue == self.snapshot.cue
                and current.revision == self.snapshot.revision):
            return current == self.snapshot
        return True

    def _fail(self):
        self._clear()
        self.error = "Lecture non confirmée · Relire"
        self.v.request()

    def _expire(self, message):
        if self.probe:
            self.pending = None
        if not self.pending:
            self.serial += 1
        self.control = self.probe = None
        self.notice = message
        self._refresh_repeats()
        self.v.request()

    def _fresh(self, now):
        if self.probe and not 0 <= now - self.probe.started < CHECK_LIMIT:
            self._expire("Contrôle interrompu")
        elif self.control:
            age = now - self.control.started
            if not 0 <= age < FRESH:
                self._expire("Contrôle expiré")
            elif self.age != int(age):
                self.age = int(age)
                self.v.request()

    def _ready(self):
        return bool(
            self.key
            and self.mc
            and not self.error
            and self.window is not None
            and not self.pending
            and not self.probe
        )

    def _linked(self):
        return self.cue is not None and self.cue.video is not None

    def _can_check(self):
        return self._ready() and bool(self.snapshot.rows or self.mc.rows or self._linked())

    def _can_edit(self):
        return self._ready() and callable(getattr(self.v, "open_mapper", None))

    def tick(self, now):
        key = self._sync()
        if not key or not key[1]:
            return
        self._fresh(now)
        if self.pending:
            if not 0 <= now - self.pending.sent < TIMEOUT:
                self._fail()
            return
        if self.error or now < self.after:
            return
        if self.window is None:
            kind, start = "SURFACE", self.cue_start
        elif not key[2]:
            return
        elif self.probe:
            kind, start = self.probe.queue[0], 0
        elif not self.mc:
            start = len(self.pages) * maps.PAGE
            kind = "MAPVIEW" if not self.pages or start < self.pages[0].total else "MCVIEW"
        else:
            return
        cue, tag = f"{self.seq}:{key[2]}", _ticket(kind)
        if kind == "SURFACE":
            # SURFACE CUES3 must match the main page when enabled.
            query = f"SURFACE {tag} 1 65535 65535 {self.seq} {start}"
        elif kind == "MAPVIEW":
            query = maps.mapview(cue, start, tag)
        elif kind == MAPPED:
            query = maps.mapped(cue, tag)
        elif kind == "MCVIEW":
            query = f"MCVIEW {cue} {tag}"
        elif kind == PLANS:
            query = f"{PLANS} {tag} PLANS"
        else:
            query = f"{kind} {tag}"
        self.pending = _Read(kind, tag, self.serial, now, start)
        self.after = now + PERIOD
        try:
            if (kind != "SURFACE" and not valid_query(query)) or not self.v.desk.poll_display(query):
                self._fail()
        except (OSError, ValueError):
            self._fail()

    def _cues(self, line, q):
        page = data.parse(line, q.tag, 1, 65535, 65535, self.seq, q.start)
        if (page.revision, page.cue_total) != self.key[:2] or not page.cues:
            raise ValueError
        d = self.v.data
        positions = dict(enumerate(d.cues, d.cue_start))
        for i, cue in enumerate(page.cues, q.start):
            if positions.setdefault(i, cue) != cue:
                raise ValueError
        last = -1, 0
        for i, cue in sorted(positions.items()):
            if cue_ids.ordinal(cue.id) - cue_ids.ordinal(last[1]) < i - last[0]:
                raise ValueError
            last = i, cue.id
        self.window = page.cues
        if not self.fallback:
            self.fallback = page.cues[0].id

    def _program(self, line, q, parts):
        address = f"{self.seq}:{self.key[2]}"
        if q.kind == "MAPVIEW":
            page = maps.read_page(line, address, q.start, q.tag)
            if not page.identity or page.revision != self.key[0]:
                raise ValueError
            if self.pages and (page.total, page.identity) != (self.pages[0].total, self.pages[0].identity):
                raise ValueError
            self.pages.append(page)
            return
        mc = midi.parse_cue(parts, address)
        snapshot = maps.assemble(self.pages)
        if (mc.revision, mc.identity) != (snapshot.revision, snapshot.identity):
            raise ValueError
        self.snapshot, self.mc = snapshot, mc
        self._refresh_repeats()
        self.pages.clear()

    def receive(self, line):
        if type(line) is not str:
            return False
        hit = ANSWER.match(line) or OBSERVED_ZERO.match(line)
        q = self.pending
        if (
            not q
            or not hit
            or hit[3] != str(q.tag)
            or not (hit[2] == q.kind or (hit[1] == "ERR" and hit[2] == "MCLIVE" and q.kind == PLANS))
        ):
            if self.key and (
                osc.COLD_LOAD.match(line) or EDIT.match(line) or line.startswith("ERR commande appliquée")
            ):
                # Comme le volet, ignorer uniquement les accusés d’édition
                # OSC antérieurs. Un chargement ou un défaut reste prioritaire.
                revision = maps.notified_revision(line) if EDIT.match(line) else None
                if revision is None or revision >= self.key[0]:
                    self._fail()
            elif (probe := self.control or self.probe) and probe.changed(line, hit):
                self._expire("Admissions modifiées · Vérifier")
            return False
        self.pending = None
        if not self._sync() or self.serial != q.serial:
            return True
        now = time.monotonic()
        try:
            if (
                not 0 <= now - q.sent < TIMEOUT
                or len(line) > LIMITS[q.kind]
                or len(line) <= hit.end() + 1
                or "  " in line
                or not line.isprintable()
            ):
                raise ValueError
            ok = hit[1] == "OK"
            if ok and not line.isascii():
                raise ValueError
            parts = line[hit.end() + 1 :].split(" ")
            if self.probe:
                check = self.probe
                if not 0 <= now - check.started < CHECK_LIMIT:
                    raise ValueError
                check.accept(q.kind, line, q.tag, parts, ok)
                if not check.queue:
                    if not check.consistent():
                        raise ValueError
                    self.control, self.probe = check, None
                    self._refresh_repeats()
                    self.age = int(now - check.started)
            elif not ok:
                raise ValueError
            elif q.kind == "SURFACE":
                self._cues(line, q)
            else:
                self._program(line, q, parts)
        except ValueError:
            self._fail()
        else:
            self.serial += 1
            self._sync()
            self.v.request()
        return True

    def _rows(self):
        if not self.mc:
            return ()
        control = self.control
        observed = control.observed if control else {}
        bridge = observed.get(BRIDGE)
        rows = []
        if self._linked():
            state = "Inconnue" if bridge is None else "Admise" if bridge.linked else "Non admise"
            rows.append(
                _Row(
                    "Lien",
                    "MM",
                    "Cue vidéo",
                    "Entier",
                    str(self.cue.video),
                    state,
                    f"LINK MM {self.cue.video}   ·   Admission OSC {state.lower()}",
                )
            )
        for row in self.snapshot.rows:
            if row.token == "-":
                state = "Sans contrat"
            elif not control or control.indices is None:
                state = "Inconnue"
            else:
                state = "Admise" if row.index in control.indices else "Non admise"
            value, kind = _label_value(row), cues.LABELS[row.kind]
            detail = f"OSC {row.index}   ·   {kind}   {value}   ·   {state}   ·   {row.path}"
            rows.append(_Row("OSC", f"OSC {row.index}", row.path, kind, value, state, detail))
        for row in self.mc.rows:
            state = control.midi_state(row) if control else "Inconnue"
            target = f"Sortie {row.port}   ·   Ch {row.channel}"
            kind = f"{row.kind} {row.target}"
            value = "—" if row.kind == "PC" else str(row.value)
            link = (observed.get(PORTS) or {}).get(row.port)
            generation = f"   ·   g{link.generation}" if link else ""
            detail = f"MIDI {row.slot}   ·   {target}{generation}   ·   {row.wire}   ·   {state}"
            rows.append(_Row("MIDI", f"MIDI {row.slot}", target, kind, value, state, detail))
        return tuple(row for row in rows if self.filter in ("Tous", row.family))

    def action(self, key):
        if type(key) is not str or not key.startswith(PREFIX):
            return False
        if not self._sync():
            return True
        now = time.monotonic()
        self._fresh(now)
        op = key[len(PREFIX) :]
        if op.startswith("repeat:"):
            m = re.fullmatch(r"repeat:([0-9]+):(back|0|[1-9][0-9]{0,2})", op)
            if m and self.repeats and m[1] == str(self.repeat_id):
                if m[2] == "back":
                    self._repeat_view()
                elif m[2] == "0" or self.repeat_page is not None:
                    self._repeat_view(int(m[2]))
        elif op == "read":
            self.window = self.cue = None
            self._clear()
        elif op == "follow":
            self.manual = 0 if self.manual else self.key[2]
        elif op == "filter":
            self._repeat_view()
            self.filter = FILTERS[(FILTERS.index(self.filter) + 1) % len(FILTERS)]
            self.row, self.focus = 0, None
        elif op == "check" and self._can_check():
            self.serial += 1
            self.control, self.notice = None, ""
            self.probe = _Check(self.snapshot, self.mc, self._linked(), now)
            self._refresh_repeats()
        elif op == f"edit:{self.serial}" and self._can_edit():
            self.v.open_mapper(self.seq, self.key[2])
        elif op.startswith("cue:"):
            for row in self.window or ():
                if op == f"cue:{row.id}":
                    self.manual = row.id
                    break
        elif m := re.fullmatch(r"(list|row|focus):(0|[1-9][0-9]{0,4})", op):
            kind, index = m[1], int(m[2])
            if (
                kind == "list"
                and self.window
                and not self.pending
                and not self.probe
                and not self.error
                and index < self.key[1]
                and 0 < abs(index - self.cue_start) <= data.CUES
            ):
                self.serial += 1
                self._repeat_view()
                self.cue_start, self.window = index, None
            elif kind == "focus" and index < len(self._rows()):
                self.focus = None if self.focus == index else index
            elif kind == "row" and index < len(self._rows()):
                self.row, self.focus = index, None
        self._sync()
        self.v.request()
        return True

    def _header(self, p, box):
        a, y, r, b = box
        s, h = p.scale, b - y
        p.box(*box, sheet.CAP)
        tools = (
            (
                "follow",
                "Manuel" if self.manual else "Suivi",
                self.manual,
                self.key and self.key[2],
                "Suivre la cue active ou maintenir la cue consultée",
            ),
            (
                "filter",
                self.filter,
                self.filter != "Tous",
                self.mc,
                "Afficher toutes les affectations ou seulement le lien, l’OSC ou le MIDI",
            ),
            (
                "check",
                "Vérifier",
                self.control,
                self._can_check(),
                "Relire les admissions locales sans envoyer de commande à MadMapper",
            ),
            (f"edit:{self.serial}", "Éditer", False, self._can_edit(), "Ouvrir l’éditeur de cette cue"),
        )
        step = min(92 * s, (r - a - (118 if r - a < 300 else 106) * s) / len(tools))
        for op, label, active, enabled, tip in reversed(tools):
            width = step + (4 if op == "check" else -4 if op == "filter" else 0) * s
            p.button(
                (r - width, y, r, b),
                PREFIX + op if enabled else "",
                label,
                bool(active),
                fg=None if enabled else DIM,
                size=13 if step > 80 * s else 11,
                tip=tip,
                edge=YELLOW if active else "",
            )
            r -= width
        x = a + 6 * s
        if r - a > 240 * s:
            p.icon("grid", x + 10 * s, y + h * 0.5, 20 * s, BLACK)
            x += 25 * s
        title, address = "MadMapper", "Hors ligne"
        if self.key:
            cue = self.key[2] or "–"
            address = f"Seq {self.seq}   Cue {cue}" if r - x > 157 * s else f"{self.seq}:{cue}"
            if self.cue and self.cue.name:
                address += "   ·   " + self.cue.name
            if self.v.data.blind:
                title += "   Blind"
        p.txt(x, y + h * 0.29, title, BLACK, 14, "w", True, width=r - x - 4)
        p.txt(x, y + h * 0.74, address, BLACK, 12, "w", width=r - x - 4)
        p.region(PREFIX + "read", (a, y, r, b), "Relire les affectations de la cue")

    def _ribbon(self, p, box):
        a, y, r, b = box
        s, mid = p.scale, (y + b) / 2
        total = self.key[1] if self.key else 0
        nav = 30 * s
        widest = max(
            (p.face(12, True).measure(str(c.id)) for c in self.window or ()
             if isinstance(c.id, cue_ids.CueNumber)), default=0,
        )
        pitch = max(84 * s, widest + 10 * s)
        n = min(data.CUES, max(1, int((r - a - 2 * nav) / pitch)))
        p.box(*box, sheet.RULER)
        for x, text, start, enabled in (
            (a, "‹", max(0, self.cue_start - n), self.cue_start > 0),
            (r - nav, "›", self.cue_start + n, self.cue_start + n < total),
        ):
            enabled = enabled and self.window and not self.pending and not self.probe and not self.error
            p.button(
                (x, y, x + nav, b),
                PREFIX + f"list:{start}" if enabled else "",
                text,
                fg=WHITE if enabled else DIM,
                size=18,
                tip="Parcourir les cues sans les lancer",
            )
        if not self.window:
            p.txt((a + r) / 2, mid, "Cues" if not total else "Lecture des cues…", SOFT, 12)
            return
        step = (r - a - 2 * nav) / n
        for i, cue in enumerate(self.window[:n]):
            x = a + nav + i * step
            active, chosen = cue.id == self.v.data.active, cue.id == self.key[2]
            p.box(x + 1, y + 2, x + step - 1, b - 2, "#284869" if chosen else KEY, GREEN if active else "", 2)
            label = str(cue.id)
            if cue.video is not None:
                linked = f"{label}   MM {cue.video}"
                if not isinstance(cue.id, cue_ids.CueNumber) or (
                    p.face(12, chosen).measure(linked) <= step - 9 * s
                ):
                    label = linked
            elif cue.name and step > 108 * s:
                if not isinstance(cue.id, cue_ids.CueNumber) or (
                    p.face(12, chosen).measure(label + "   …") <= step - 9 * s
                ):
                    label += "   " + cue.name
            p.txt(
                x + step / 2,
                mid,
                label,
                GREEN if active else YELLOW if chosen else WHITE,
                12,
                bold=chosen,
                width=step - 9 * s,
            )
            p.region(
                PREFIX + f"cue:{cue.id}",
                (x, y, x + step, b),
                f"Cue {cue.id}   {cue.name}   ·   Vidéo {cue.video if cue.video is not None else '—'}",
            )

    def _status(self):
        if not self.key:
            return "Lecture suspendue", DIM
        if not self.key[1]:
            return "Aucune cue", SOFT
        if self.error:
            return self.error, RED
        if not self.mc:
            return "Lecture des affectations…", SOFT
        if self.probe:
            return "Vérification locale…", YELLOW
        if self.notice:
            return self.notice, ORANGE
        if self.control:
            unavailable = any(value is None for value in self.control.observed.values())
            if any(r.token != "-" for r in self.snapshot.rows) and self.control.indices is None:
                unavailable = True
            title = "Partiel" if unavailable else "Contrôle"
            return f"{title}   ·   {self.age} / {int(FRESH)} s", ORANGE if unavailable else SOFT
        return ("Non vérifié" if self._can_check() else "—"), DIM

    def _details(self, default="Sélectionner une ligne pour le détail"):
        if not self.mc:
            return ""
        targets = sum(row.path == maps.CUE for row in self.snapshot.rows) + int(self._linked())
        text = []
        if targets > 1:
            text.append("Départs OSC multiples")
        if self.mc.rows and (targets or self.snapshot.rows):
            text.append("Vérifier les cibles OSC et MIDI")
        if self.control:
            bridge = self.control.observed.get(BRIDGE)
            if bridge:
                target = f"   {bridge.ip}:{bridge.port}" if bridge.ip else ""
                text.append(f"OSC   {osc.STATES[bridge.state]}   g{bridge.generation}{target}")
            elif BRIDGE in self.control.observed:
                text.append("Passerelle inconnue")
        return "   ·   ".join(text) or default

    def _position(self, p, box, position, revision=False):
        a, y, r, b = box
        s = p.scale
        if self.repeats:
            label = rehearsal.repetition_label(len(self.repeats))
            if self.repeat_page is None:
                tip = label + " dans la cue, tous filtres confondus. Afficher les causes et les rangs."
                op = "0"
            else:
                op, label, tip = "back", "Retour", "Revenir aux affectations de la cue"
            width = min(r - a, max(80 * s, p.face(12, True).measure(label) + 14))
            p.button((r - width, y, r, b), f"mapper:repeat:{self.repeat_id}:{op}", label,
                     fg=ORANGE, edge=ORANGE, size=12, bold=True, tip=tip)
            r -= width
        if position:
            if revision:
                full = f"{position}   ·   Révision {self.mc.revision}"
                if p.face(12).measure(full) <= r - a - 5 * s:
                    position = full
            p.txt((a + r) / 2, (y + b) / 2, position, WHITE, 12, width=r - a - 5 * s)

    def _repeat_lines(self, p, width, face):
        # Les rangs doivent tous être lisibles sans survol, même sur le petit panneau.
        key = str(face), int(width)
        if self.repeat_layout and self.repeat_layout[0] == key:
            return self.repeat_layout[1]
        lines = []
        for index, (different, text) in enumerate(self.repeats, 1):
            if face.measure(text) > width:
                text = text.replace("   ·   ", " · ")
            while text:
                fitted = p.fit(text, width, face)
                if fitted == text:
                    end = len(text)
                else:
                    end = max(1, len(fitted) - 1)
                    # Préférer une séparation entre champs ou deux rangs.
                    cut = max(text.rfind(" · ", 0, end + 1) + 2, text.rfind(", ", 0, end + 1) + 1)
                    space = text.rfind(" ", 0, end + 1)
                    if cut > 1 and cut * 2 >= end:
                        end = cut
                    elif space > 0:
                        end = space
                lines.append((index, different, text[:end].rstrip()))
                text = text[end:].lstrip()
        self.repeat_layout = key, lines
        return lines

    def _repeat_body(self, p, box):
        a, y, r, b = box
        s, nav = p.scale, 36 * p.scale
        bottom = b - 28 * s
        size = 13 if r - a > 550 * s else 12
        face = p.face(size)
        pitch = max(face.metrics("linespace") + 2, 23 * s)
        if bottom - y >= 4 * pitch:
            p.box(a, y, r, y + pitch, sheet.RULER)
            title = "Toute la cue   ·   MAP = rang OSC   ·   Ordre et réception inconnus"
            warning = self._details(default="")
            available = r - a - 12 * s
            if p.face(12, True).measure(title) > available:
                title = "Toute la cue   ·   MAP = rang OSC"
            p.txt(a + 6 * s, y + pitch / 2, title, ORANGE, 12, "w", True, width=available)
            y += pitch
            if warning and bottom - y >= 5 * pitch and p.face(12).measure(warning) <= available:
                p.txt(a + 6 * s, y + pitch / 2, warning, SOFT, 12, "w", width=available)
                y += pitch
        left = max(28 * s, p.face(12, True).measure("24") + 8)
        lines = self._repeat_lines(p, r - a - left - 7 * s, face)
        n = max(1, int((bottom - y) / pitch))
        pages = (len(lines) + n - 1) // n
        page = min(self.repeat_page, pages - 1)
        previous = None
        for i, different, text in lines[page * n:(page + 1) * n]:
            p.box(a, y, r, y + pitch, KEY if i % 2 else sheet.SELECTED)
            if i != previous:
                p.txt(a + left / 2, y + pitch / 2, i, ORANGE if different else YELLOW, 12, bold=True)
            p.txt(a + left, y + pitch / 2, text, WHITE, size, "w", width=r - a - left - 7 * s)
            previous = i
            y += pitch
        for x, title, target in ((a, "‹", page - 1), (r - nav, "›", page + 1)):
            enabled = 0 <= target < pages
            p.button((x, bottom, x + nav, b), f"mapper:repeat:{self.repeat_id}:{target}" if enabled else "",
                     title, fg=WHITE if enabled else DIM, size=17, tip="Parcourir les cibles répétées")
        info = rehearsal.repetition_label(len(self.repeats))
        if pages > 1:
            position = f"Page {page + 1}/{pages}"
            full = f"{info}   ·   {position}"
            info = full if p.face(12).measure(full) < r - a - 2 * nav - 100 * s else position
        self._position(p, (a + nav, bottom, r - nav, b), info)

    def _body(self, p, box):
        a, y, r, b = box
        s, w = p.scale, (r - a) / p.scale
        p.box(*box, sheet.VALUE)
        label, ink = self._status()
        if self.mc:
            video = "hors page" if not self.cue else str(self.cue.video) if self._linked() else "—"
            summary = f"MM {video}   ·   OSC {len(self.snapshot.rows)}   ·   MIDI {len(self.mc.rows)}"
            if r - a < 320:
                summary = summary.replace("   ·   ", " · ")
                label = label.replace("   ·   ", " · ")
            limit = min((r - a) * 0.62, max((r - a) * 0.51, p.face(12, True).measure(summary) + 12 * s))
            p.txt(a + 6 * s, y + 12 * s, summary, WHITE, 12, "w", True, width=limit - 8 * s)
            p.txt(r - 6 * s, y + 12 * s, label, ink, 12, "e", width=r - a - limit - 8 * s)
        else:
            p.txt(a + 6 * s, y + 12 * s, label, ink, 12, "w", width=r - a - 12 * s)
        y += 24 * s
        p.box(a, b - 21 * s, r, b, sheet.RULER)
        note = (
            "Envoi de la cue non confirmé   ·   Réception inconnue   ·   Simulateur non consulté"
            if w > 600
            else "Envoi non confirmé   ·   Simulateur non lu"
        )
        p.txt((a + r) / 2, b - 10 * s, note, SOFT, 11, width=r - a - 8 * s)
        b -= 21 * s
        if self.repeat_page is not None:
            self._repeat_body(p, (a, y, r, b))
            return
        rows = self._rows()
        if not rows:
            if self.error:
                p.button(
                    ((a + r) / 2 - 48 * s, y + 3 * s, (a + r) / 2 + 48 * s, y + 32 * s),
                    PREFIX + "read",
                    "Relire",
                )
            elif self.mc:
                if self.repeats:
                    self._position(p, (a, b - 28 * s, r, b), "")
                    b -= 28 * s
                text = "Aucune affectation" if self.filter == "Tous" else "Aucune ligne dans ce filtre"
                if not self.cue and self.filter in ("Tous", "Lien"):
                    text = "Liaison vidéo hors de la page de cues"
                p.txt((a + r) / 2, (y + b) / 2, text, SOFT, 13, width=r - a - 10 * s)
            return
        widths = (13, 33, 15, 17, 22) if w > 575 else (15, 25, 18, 17, 25)
        columns = (
            ("Rang", "Cible enregistrée", "Format", "Valeur", "Admission locale")
            if w > 575
            else ("Rang", "Cible", "Type", "Valeur", "Admission")
        )
        xs = [a + (r - a) * sum(widths[:i]) / 100 for i in range(len(widths) + 1)]
        for i, title in enumerate(columns):
            x, end = xs[i : i + 2]
            p.box(x + 1, y, end, y + 21 * s, sheet.RULER)
            p.txt((x + end) / 2, y + 10 * s, title, SOFT, 12, width=end - x - 4)
        y += 22 * s
        nav = 36 * s
        bottom = b - 28 * s
        detail = self._details()
        show_detail = bottom - y >= 80 * s
        if show_detail:
            bottom -= 24 * s
        n = min(49, max(1, int((bottom - y) / (26 * s))))
        step = min(34 * s, (bottom - y) / n)
        first = min(self.row, len(rows) - 1) // n * n
        visible = rows[first : first + n]
        for j, row in enumerate(visible):
            index = first + j
            selected = self.focus == index
            if selected:
                detail = row.detail
            t = y + j * step
            fields = (row.number, row.target, row.kind, row.value, row.state)
            state = (
                GREEN
                if row.state == "Admise"
                else RED if row.state == "Défaut" else (SOFT if row.state == "Inconnue" else ORANGE)
            )
            colors = ({"Lien": YELLOW, "OSC": BLUE, "MIDI": PURPLE}[row.family], WHITE, SOFT, WHITE, state)
            for i, text in enumerate(fields):
                x, end = xs[i : i + 2]
                bg = sheet.SELECTED if j % 2 else KEY
                p.box(x + 1, t, end, t + step - 1, SELECT if selected else bg)
                p.txt(
                    x + 5 * s if i == 1 else (x + end) / 2,
                    t + step / 2,
                    text,
                    colors[i],
                    13 if w >= 500 else 12,
                    "w" if i == 1 else "center",
                    bold=i == 0,
                    width=end - x - (10 if i == 1 else 6) * s,
                )
            p.region(PREFIX + f"focus:{index}", (a, t, r, t + step), row.detail)
        if show_detail:
            p.box(a, bottom, r, bottom + 24 * s, sheet.RULER)
            p.txt(a + 7 * s, bottom + 12 * s, detail, SOFT, 12, "w", width=r - a - 14 * s)
        for x, text, target in ((a, "‹", first - 1), (r - nav, "›", first + n)):
            enabled = 0 <= target < len(rows)
            p.button(
                (x, b - 28 * s, x + nav, b),
                PREFIX + f"row:{target}" if enabled else "",
                text,
                size=17,
                fg=WHITE if enabled else DIM,
                tip="Parcourir les affectations",
            )
        position = f"{first+1}–{first+len(visible)} / {len(rows)}"
        self._position(p, (a + nav, b - 28 * s, r - nav, b), position, w > 520)

    def draw(self, p, box):
        a, y, r, b = box
        if min(r - a, b - y) < 32:
            return
        if self._sync():
            self._fresh(time.monotonic())
        old = p.scale
        try:
            s = p.scale = min(max(0.94, old), (r - a) / 361, (b - y) / 192)
            self._header(p, (a, y, r, y + 36 * s))
            self._ribbon(p, (a, y + 36 * s, r, y + 68 * s))
            self._body(p, (a, y + 68 * s, r, b))
        finally:
            p.scale = old
