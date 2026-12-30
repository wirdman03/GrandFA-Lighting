"""Read-only render history. Times refer to the current engine process."""
from dataclasses import dataclass, replace
import re


FIELDS = ("version at_us ticks missed wait command frame gate_skipped p99_us peak_us "
          "episodes recent packets queue_lost udp_lost ui_drops").split()
PHASES = ("Attente", "Commande", "Image")
PERIOD = 25_000
LIMIT = 8
CAPACITY = 256
MAX = 2**64 - 1
PRIVATE = re.compile(r"^(OK|ERR) CADENCE (?:STATUS|PAGE) #(74[0-9]{17})(?: |$)")
# Each incident needs a tick and a missed period. A 64-bit µs clock
# cannot contain a 16-digit ordinal at 40 Hz.
COMMAND = re.compile(r"CADENCE (?:STATUS 74[0-9]{17}|PAGE 74[0-9]{17} [1-9][0-9]{0,14})")


def need(valid):
    if not valid:
        raise ValueError("Relevé de cadence incohérent.")


def integer(word):
    need(re.fullmatch(r"0|[1-9][0-9]{0,19}", word))
    value = int(word)
    need(value <= MAX)
    return value


@dataclass(frozen=True)
class Incident:
    at: int
    late: int
    spacing: int
    overdue: int
    phase: int

    @property
    def skipped(self):
        return self.late // PERIOD


def incident(value):
    row = value.split("@")
    need(len(row) == 5)
    event = Incident(*(integer(x) for x in row))
    need(event.phase < len(PHASES) and event.spacing < 23_000)
    need(PERIOD <= event.late <= event.at)
    need(event.late - event.spacing - event.overdue in (0, 1))
    # at and late are truncated with the same integer multiple of the period.
    need((event.at - event.late) % PERIOD == 0)
    return event


@dataclass(frozen=True)
class Reading:
    version: int
    at_us: int
    ticks: int
    missed: int
    wait: int
    command: int
    frame: int
    gate_skipped: int
    p99_us: int
    peak_us: int
    episodes: int
    recent: tuple
    packets: int
    queue_lost: int
    udp_lost: int
    ui_drops: int

    @property
    def phases(self):
        return self.wait, self.command, self.frame

    @property
    def lost(self):
        return self.queue_lost + self.udp_lost

    def validate(self, previous=None):
        need(self.version == 1 and self.missed == sum(self.phases))
        need(self.gate_skipped <= self.missed and self.episodes <= min(self.ticks, self.missed))
        need(self.p99_us <= self.peak_us + 99 and self.peak_us <= self.at_us + 1)
        if self.ticks:
            need(self.at_us // PERIOD + 1 == self.ticks + self.missed)
        else:
            need(self.at_us == self.missed == self.peak_us == self.p99_us == 0)
        need(len(self.recent) == min(self.episodes, LIMIT))
        self.validate_events(self.recent)
        if previous is None:
            return
        for key in ("ticks", "peak_us", "episodes", "at_us", "packets", "queue_lost", "udp_lost", "ui_drops"):
            need(getattr(self, key) >= getattr(previous, key))
        new = self.episodes - previous.episodes
        need(new <= self.ticks - previous.ticks)
        if self.ticks == previous.ticks:
            need((self.at_us, self.peak_us, self.p99_us) ==
                 (previous.at_us, previous.peak_us, previous.p99_us))
        else:
            need(self.at_us >= previous.at_us + (23_000 if previous.ticks else 0))
        tail = self.recent[new:]
        need(tail == previous.recent[:len(tail)])
        fresh = self.recent[:new]
        need(all(event.at - event.late > previous.at_us for event in fresh) or not previous.ticks)
        self._balance(tuple(v - p for v, p in zip(self.phases, previous.phases)),
                      self.gate_skipped - previous.gate_skipped, new, fresh)

    def validate_events(self, events):
        end = self.at_us
        for event in events:
            need(event.at <= end and event.late <= self.peak_us)
            end = event.at - event.late - 1
        self._balance(self.phases, self.gate_skipped, self.episodes, events)

    @staticmethod
    def _balance(phases, gates, episodes, events):
        measured = 0
        rest = list(phases)
        for event in events:
            rest[event.phase] -= event.skipped
            measured += event.overdue // PERIOD
        hidden = episodes - len(events)
        need(min(rest) >= 0 and sum(rest) >= hidden and (hidden or not sum(rest)))
        need(measured + sum(rest) - hidden <= gates <= measured + sum(rest))


def _fields(message, tag, kind, fields):
    need(len(message) <= 1024 and message.isascii())
    words = message.split(" ")
    need(words[:4] == ["OK", "CADENCE", kind, "#" + str(tag)] and len(words) == 4 + len(fields))
    result = {}
    for key, field in zip(fields, words[4:]):
        name, marker, value = field.partition("=")
        need(marker and name == key)
        if key == "recent":
            result[key] = () if value == "-" else tuple(incident(raw) for raw in value.split(","))
        else:
            result[key] = integer(value)
    return result


def parse(message, tag, previous=None):
    reading = Reading(**_fields(message, tag, "STATUS", FIELDS))
    reading.validate(previous)
    return reading


@dataclass(frozen=True)
class History:
    """A contiguous suffix of one STATUS, newest first. Never more than CAPACITY rows."""
    snapshot: Reading
    end: int
    total: int
    events: tuple

    @classmethod
    def initial(cls, reading):
        return cls(reading, reading.episodes, reading.episodes, reading.recent)

    def first(self):
        return replace(self, end=self.snapshot.episodes)

    @property
    def recent(self):
        offset = self.snapshot.episodes - self.end
        return self.events[offset:offset + LIMIT]

    @property
    def older(self):
        end = self.end - LIMIT
        if end > 0 and self.total - max(1, end - LIMIT + 1) < CAPACITY:
            return end

    @property
    def newer(self):
        if self.end < self.snapshot.episodes:
            return self.end + LIMIT


def parse_page(message, tag, end, history):
    """Check the whole known tail, including boundaries and any page revisited."""
    need(type(end) is int and end in (history.older, history.newer))
    data = _fields(message, tag, "PAGE", ("version", "end", "total", "recent"))
    rows, total = data["recent"], data["total"]
    need(data["version"] == 1 and data["end"] == end and total >= history.total)
    need(len(rows) == min(end, LIMIT) and total - end + len(rows) <= CAPACITY)
    s = history.snapshot
    offset = s.episodes - end
    known = history.events
    if offset < len(known):
        need(known[offset:offset + len(rows)] == rows)
    else:
        need(offset == len(known))
        known += rows
        s.validate_events(known)
        # Before the oldest known incident there was at least one tick per
        # hidden incident and exactly the remaining number of missed periods.
        remaining = s.missed - sum(row.skipped for row in known)
        before = (known[-1].at - known[-1].late) // PERIOD - remaining
        need(s.episodes - len(known) <= before <= s.ticks - len(known))
    return History(s, end, total, known)
