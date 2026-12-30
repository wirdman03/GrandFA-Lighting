"""Assemble bounded, same-tick subsets of the local ArtDmx witness."""
from itertools import islice
import threading
import time


class Feed:
    """Single Monitor.read writer, up to four independent consumers.

    The engine is never queried. The lock protects only references and small
    fixed-size tuples. No callbacks, I/O or Tk work under this lock.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._taps = set()
        self._ended = False
        self._stamp = -1

    def follow(self, universes):
        try:
            ids = tuple(islice(universes, 9))
        except TypeError as exc:
            raise ValueError("Liste d’univers attendue.") from exc
        if (isinstance(universes, (bytes, bytearray)) or not 1 <= len(ids) <= 8 or any(type(u) is not int or not 1 <= u <= 32768 for u in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("Choisir 1 à 8 univers distincts entre 1 et 32 768.")
        tap = Tap(self, ids)
        with self._lock:
            if self._ended:
                raise RuntimeError("Liaison terminée.")
            if len(self._taps) >= 4:
                raise RuntimeError("Quatre vues DMX sont déjà abonnées.")
            self._taps.add(tap)
        return tap

    def record(self, stamp, universe, data, received=None):
        # Called after decode_frame. Capture time on the reader, before Tk
        # can touch a frame. Avoid any extra work when no panel is open.
        if not self._taps:
            return
        received = time.monotonic() if received is None else received
        with self._lock:
            if stamp < self._stamp:
                return
            self._stamp = stamp
            for tap in self._taps:
                tap._accept(stamp, universe, data, received)

    def end(self):
        with self._lock:
            self._ended = True
            for tap in self._taps:
                tap._clear()
            self._taps.clear()


class Tap:
    def __init__(self, feed, ids):
        self._feed = feed
        self._positions = dict(zip(ids, range(len(ids))))
        self._stamp = -1
        self._published = self._first = None
        self._pending = None

    def _accept(self, stamp, universe, data, received):
        i = self._positions.get(universe)
        if i is None:
            return
        if stamp > self._stamp:
            self._stamp = stamp
            self._first = received
            self._pending = [None]*len(self._positions)
        if self._pending is None:
            return  # already published or rejected, never freshen it
        if self._pending[i] is not None:
            self._pending = None  # ambiguous input within the set
            return
        self._pending[i] = data
        if None not in self._pending:
            # Oldest arrival governs freshness, including a stalled reader
            # that finally obtained the last universe in the same batch.
            self._published = self._first, stamp, tuple(self._pending)
            self._pending = None

    def read(self):
        with self._feed._lock:
            return self._published

    def _clear(self):
        self._published = self._pending = self._first = None

    def close(self):
        with self._feed._lock:
            self._feed._taps.discard(self)
            self._clear()
