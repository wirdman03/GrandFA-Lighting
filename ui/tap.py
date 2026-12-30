"""Tempo de cycle sur frappes horodatées. Uniquement des calculs locaux."""
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType


NS_PER_MS = 1_000_000
BOUNCE = 100 * NS_PER_MS
MIN_GAP = 200 * NS_PER_MS
MAX_GAP = 2_000 * NS_PER_MS
MAX_AGE = 10_000 * NS_PER_MS
MIN_TAPS, MAX_TAPS = 4, 9
TOLERANCE = 10  # écart maximal à la moyenne en pour cent
DEFAULT = "1 temps"
DIVISIONS = MappingProxyType({
    "1/4 de temps": Fraction(1, 4),
    "1/3 de temps": Fraction(1, 3),
    "1/2 temps": Fraction(1, 2),
    "2/3 de temps": Fraction(2, 3),
    "3/4 de temps": Fraction(3, 4),
    DEFAULT: Fraction(1),
    "1,5 temps": Fraction(3, 2),
    **{f"{n} temps": Fraction(n) for n in (2, 3, 4, 6, 8, 12, 16, 24, 32)},
})


def rounded(value):
    """Arrondi à l’entier le plus proche, demi vers le haut pour une vitesse positive."""
    return (2*value.numerator + value.denominator) // (2*value.denominator)


@dataclass(frozen=True, slots=True)
class Proposal:
    count: int
    interval_ms: Fraction
    deviation_ms: Fraction
    target_ms: Fraction
    period_ms: int

    @property
    def bpm(self):
        return 60_000 / self.interval_ms

    @property
    def deviation(self):
        return 100 * self.deviation_ms / self.interval_ms

    @property
    def stable(self):
        return self.count >= MIN_TAPS and self.deviation <= TOLERANCE

    @property
    def exact(self):
        return self.period_ms * 100 / self.target_ms

    @property
    def speed(self):
        # 0 gèle tous les cycles. Ne jamais le proposer ni plafonner au maximum.
        return rounded(self.exact) if 1 <= self.exact <= 1600 else None

    @property
    def effective_ms(self):
        speed = self.speed
        return None if speed is None else Fraction(self.period_ms*100, speed)

    @property
    def drift_ms(self):
        """Durée moteur moins durée souhaitée. Un signe positif indique un retard."""
        effective = self.effective_ms
        return None if effective is None else effective - self.target_ms

    @property
    def ready(self):
        return self.stable and self.speed is not None


class Meter:
    """Fenêtre bornée de frappes en nanosecondes sur une même horloge monotone."""

    def __init__(self):
        self._times = deque(maxlen=MAX_TAPS)
        self.reset()

    def reset(self):
        self._times.clear()
        self._checked = None
        self.notice = ""

    @property
    def count(self):
        return len(self._times)

    @property
    def last(self):
        return self._times[-1] if self._times else None

    def _check(self, now_ns):
        if (type(now_ns) is not int or not 0 <= now_ns < 2**64
                or self._checked is not None and now_ns < self._checked):
            self.reset()
            raise ValueError("Horloge incohérente. Recommencer les frappes.")
        self._checked = now_ns

    def strike(self, now_ns):
        """Un rebond ne déplace ni la dernière frappe retenue ni l’expiration."""
        self._check(now_ns)
        self.notice = ""
        if self.last is not None:
            gap = now_ns - self.last
            if gap < BOUNCE:
                self.notice = "BOUNCE"
                return False
            if not MIN_GAP <= gap <= MAX_GAP:
                self._times.clear()
                self.notice = "FAST" if gap < MIN_GAP else "SLOW"
        self._times.append(now_ns)
        return True

    def measure(self, period_ms, division, now_ns):
        """Renvoie une proposition ou None avant deux frappes et après expiration."""
        self._check(now_ns)
        if self.last is not None and now_ns - self.last >= MAX_AGE:
            self._times.clear()
            self.notice = "EXPIRED"
        if type(period_ms) is not int or not 2 <= period_ms <= 2**32-1:
            raise ValueError("Durée de motif invalide.")
        if type(division) is not str or division not in DIVISIONS:
            raise ValueError("Choisir le nombre de temps par tour.")
        if self.count < 2:
            return None
        gaps = self.count-1
        span = self.last - self._times[0]
        mean = Fraction(span, gaps*NS_PER_MS)
        peak = max(abs((b-a)*gaps-span) for a, b in zip(self._times, tuple(self._times)[1:]))
        return Proposal(self.count, mean, Fraction(peak, gaps*NS_PER_MS),
                        mean*DIVISIONS[division], period_ms)
