"""Direct programmer audition controls. No Tk, clock, transport or mutable state."""
from dataclasses import dataclass
import re

_MAX = 2**64 - 1
_UINT = r"(0|[1-9][0-9]{0,19})"
_REPLY = re.compile(
    rf"OK PROGCLOCK #{_UINT} revision={_UINT} generation={_UINT} blind=([01]) "
    rf"step={_UINT} sync=([01]) live_step={_UINT} live_sync=([01])"
)


@dataclass(frozen=True)
class State:
    tag: int
    revision: int
    generation: int
    blind: bool
    step: int
    sync: bool
    live_step: int
    live_sync: bool


def _require(ok):
    if not ok:
        raise ValueError("Contrôle des pas du programmeur incorrect ou périmé.")


def _num(value, high=_MAX, low=0):
    _require(type(value) is int and low <= value <= high)
    return value


def _checked(state):
    _require(isinstance(state, State))
    _num(state.tag, low=1)
    _num(state.revision)
    _num(state.generation)
    _num(state.step, 64)
    _num(state.live_step, 64)
    _require(all(type(b) is bool for b in (state.blind, state.sync, state.live_sync)))
    if state.blind:
        _require(not state.sync)
    else:
        _require((state.step, state.sync) == (state.live_step, state.live_sync))
    return state


def _edit(tag, state, action, value):
    _checked(state)
    _require(state.revision < _MAX and state.generation < _MAX)
    step, sync = state.step, state.sync
    if action == "STEP":
        step = _num(value, 64)
        body = f"STEP {step}" if step else "STEP OFF"
    elif action == "SYNC":
        _require(type(value) is bool)
        if state.blind:
            raise ValueError("Sync est réservé au programmeur en direct.")
        sync = value
        body = "SYNC ON" if sync else "SYNC OFF"
    elif action == "OFF" and value is None:
        body, step, sync = "OFF", 0, False
    else:
        raise ValueError("Choisir STEP, SYNC ou OFF.")
    workspace = "BLIND" if state.blind else "LIVE"
    after = State(tag, state.revision, state.generation + 1, state.blind, step, sync,
                  state.live_step if state.blind else step, state.live_sync if state.blind else sync)
    return f"{state.revision} {state.generation} {workspace} {body}", after


def request(tag, state=None, action=None, value=None):
    """Read with just tag. STEP uses 1..64 or 0 for automatic, SYNC a bool."""
    prefix = f"PROGCLOCK {_num(tag, low=1)}"
    if state is None:
        _require(action is None and value is None)
        return prefix
    return f"{prefix} {_edit(tag, state, action, value)[0]}"


def parse(message, tag, state=None, action=None, value=None):
    """For a write pass the same arguments as request() to verify its exact effect."""
    _num(tag, low=1)
    _require(isinstance(message, str) and len(message) <= 192)
    match = _REPLY.fullmatch(message)
    _require(match)
    number, rev, generation, blind, step, sync, live_step, live_sync = map(int, match.groups())
    _require(number == tag)
    actual = _checked(State(tag, rev, generation, bool(blind), step, bool(sync), live_step, bool(live_sync)))
    if state is None:
        _require(action is None and value is None)
    else:
        _require(actual == _edit(tag, state, action, value)[1])
    return actual
