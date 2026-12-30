//! Keep two exact fractions of one turn inline on each assignment.
use super::{Bpm, Clock, Offset, Pattern, Step, UNIT};
use std::fmt::Write;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) struct Widths([u8; 7]);

#[derive(Clone, Copy, Default)]
struct Anchor {
    index: u8,
    beats: u8,
    amount: u16,
}

impl Anchor {
    fn unpack(word: u64) -> Self {
        Self {
            index: ((word >> 20) & 127) as u8,
            beats: ((word >> 13) & 127) as u8,
            amount: (word & 8191) as u16,
        }
    }

    fn packed(self) -> u64 {
        (u64::from(self.index) << 20) | (u64::from(self.beats) << 13) | u64::from(self.amount)
    }

    fn step(self, pattern: &Pattern) -> Option<&Step> {
        pattern.steps.get(usize::from(self.index.checked_sub(1)?))
    }
}

fn duration(s: &Step) -> u64 {
    (s.end - s.start) / UNIT
}

// Common denominator 100*m1*m2. Empty or dormant slots use zero weight.
// Inputs are validated when stored, so total and each part fit in 19 bits.
fn parts([a, b]: [Anchor; 2]) -> (u64, [u64; 2]) {
    let ma = u64::from(a.beats.max(1));
    let mb = u64::from(b.beats.max(1));
    (
        100 * ma * mb,
        [u64::from(a.amount) * mb, u64::from(b.amount) * ma],
    )
}

impl Widths {
    pub(crate) fn empty(self) -> bool {
        self.0 == [0; 7]
    }

    pub(crate) fn bytes(self) -> [u8; 7] {
        self.0
    }

    fn anchors(self) -> [Anchor; 2] {
        let mut bytes = [0; 8];
        bytes[1..].copy_from_slice(&self.0);
        let word = u64::from_be_bytes(bytes);
        [Anchor::unpack(word >> 27), Anchor::unpack(word)]
    }

    pub(crate) fn with(
        self,
        pattern: &Pattern,
        rate: Bpm,
        index: Option<u8>,
        value: Option<u16>,
    ) -> Result<Self, &'static str> {
        let Some(index) = index else {
            return if value.is_none() {
                Ok(Self::default())
            } else {
                Err("ALL WIDTH exige OFF")
            };
        };
        debug_assert!((1..=64).contains(&index));
        let rhythm = pattern.rhythm();
        let mut slots = self.anchors();
        let existing = slots.iter().position(|a| a.index == index);
        if index > rhythm.steps && (value.is_some() || existing.is_none()) {
            return Err("pas absent du motif");
        }
        if let Some(n) = value {
            let beats = rhythm.beats(rate);
            if n > u16::from(beats) * 100 {
                return Err("largeur supérieure au nombre de battements");
            }
            let slot = existing
                .or_else(|| slots.iter().position(|a| a.index == 0))
                .ok_or("deux largeurs déjà imposées")?;
            slots[slot] = Anchor {
                index,
                beats,
                amount: n,
            };
        } else if let Some(i) = existing {
            slots[i] = Anchor::default();
        }
        // Validate all stored fractions, including currently absent steps.
        // A later extension of the source cannot overcommit the turn.
        let (total, [a, b]) = parts(slots);
        if a + b > total {
            return Err("somme des largeurs supérieure au tour");
        }
        if rhythm.steps == 2 && slots.iter().all(|s| matches!(s.index, 1 | 2)) && a + b < total {
            return Err("deux pas imposés doivent couvrir tout le tour");
        }
        if slots[1].index != 0 && (slots[0].index == 0 || slots[0].index > slots[1].index) {
            slots.swap(0, 1);
        }
        let word = (slots[0].packed() << 27) | slots[1].packed();
        let mut out = Self::default();
        out.0.copy_from_slice(&word.to_be_bytes()[1..]);
        Ok(out)
    }

    pub(crate) fn append_view(self, out: &mut String, pattern: &Pattern, step: u8) {
        if self.empty() {
            return;
        }
        out.push_str("@W");
        let slots = self.anchors();
        for (j, a) in slots.iter().enumerate().filter(|(_, a)| a.index != 0) {
            if j != 0 {
                out.push(',');
            }
            write!(out, "{}:{}/{}:", a.index, a.amount, a.beats).unwrap();
            if let Some(s) = a.step(pattern) {
                write!(out, "{}", duration(s)).unwrap();
            } else {
                out.push('-');
            }
        }
        let layout = Layout::new(pattern, slots);
        write!(out, "@{}@", layout.state.label()).unwrap();
        if let Some(s) = pattern.steps.get(usize::from(step - 1)) {
            let n = layout.boundary(s.end) - layout.boundary(s.start);
            let (mut a, mut b) = (layout.total, n);
            while b != 0 {
                (a, b) = (b, a % b);
            }
            write!(out, "{}/{}", n / a, layout.total / a).unwrap();
        } else {
            out.push('-');
        }
    }

    pub(crate) fn append_layer(self, out: &mut String, pattern: &Pattern, rate: Bpm) {
        let slots = self.anchors();
        out.push('W');
        for (j, a) in slots.iter().enumerate().filter(|(_, a)| a.index != 0) {
            if j != 0 {
                out.push('+');
            }
            write!(out, "{}/{}/{}", a.index, a.amount, a.beats).unwrap();
        }
        let r = pattern.rhythm();
        write!(
            out,
            ":{}:{}:{}",
            r.steps,
            r.beats(rate),
            Layout::new(pattern, slots).state.label()
        )
        .unwrap();
    }
}

// Every prefix starts with the same linear scaling. Each anchor removes
// one source duration and inserts a fixed part at its original index.
#[derive(Clone, Copy, Default)]
struct Shift {
    end: u64,
    remove: u64,
    add: u64,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum State {
    Active,
    Dormant,
    Suspended,
}

impl State {
    fn label(self) -> &'static str {
        match self {
            Self::Active => "ON",
            Self::Dormant => "KEEP",
            Self::Suspended => "HOLD",
        }
    }
}

struct Layout {
    state: State,
    total: u64,
    free: u64,
    shifts: [Shift; 2],
}

impl Layout {
    fn new(pattern: &Pattern, mut slots: [Anchor; 2]) -> Self {
        let period = pattern.period / 100;
        let native = |state| Self {
            state,
            total: period,
            free: 1,
            shifts: [Shift::default(); 2],
        };
        let count = pattern.steps.len();
        if usize::from(slots[0].index) > count {
            return native(State::Dormant);
        }
        if usize::from(slots[1].index) > count {
            slots[1] = Anchor::default();
        }
        let (den, weights) = parts(slots);
        let free = den - weights[0] - weights[1];
        let steps = slots.map(|a| a.step(pattern));
        let remaining = period - steps.iter().flatten().map(|s| duration(s)).sum::<u64>();
        if remaining == 0 && free != 0 {
            // A previously longer motif shrank to exactly two pinned steps
            // with no source position left to absorb the residual fraction.
            return native(State::Suspended);
        }
        let factor = remaining.max(1);
        let shifts = std::array::from_fn(|i| {
            steps[i].map_or(Shift::default(), |s| Shift {
                end: s.end,
                remove: duration(s) * free,
                add: weights[i] * factor,
            })
        });
        Self {
            state: State::Active,
            total: den * factor,
            free,
            shifts,
        }
    }

    fn boundary(&self, end: u64) -> u64 {
        let mut value = end / UNIT * self.free;
        for shift in self.shifts {
            if shift.end <= end {
                value = value - shift.remove + shift.add;
            }
        }
        value
    }
}

impl Pattern {
    pub(super) fn width_level(
        &self,
        ticks: u128,
        phase: u16,
        clock: Clock,
        offset: Option<Offset>,
    ) -> Option<i32> {
        let layout = Layout::new(self, clock.widths.anchors());
        if layout.state != State::Active {
            return None;
        }
        let (elapsed, turn) = self.rhythm().width_fraction(ticks, clock.bpm, offset);
        let cycle = turn * 360;
        // cycle <= u32::MAX * 600_000_000 * 64 * 360. The largest width
        // denominator is 100*64*64*u32::MAX. Their product is below 2^127.
        let pos = ((elapsed * 360 + turn * u128::from(phase)) % cycle) * u128::from(layout.total);
        let edge = |x| cycle * u128::from(layout.boundary(x));
        let i = self.steps.partition_point(|s| edge(s.end) <= pos);
        let s = &self.steps[i];
        let start = edge(s.start);
        let span = edge(s.end) - start;
        let count = self.steps.len();
        let incoming = clock.transitions.incoming(count as u8, i as u8 + 1);
        let raw_fade = (s.end - s.ramp) / UNIT;
        // Width zero skips the interval, never the symbolic level at the
        // immediately adjacent boundary (including the loop seam).
        let (origin, timing) = match incoming {
            None => (i, [duration(s), (s.ramp - s.start) / UNIT, raw_fade]),
            Some(code) => {
                let prev = if i == 0 { count - 1 } else { i - 1 };
                let (width, fade) = if code == 0 {
                    (duration(s), raw_fade)
                } else {
                    (100, u64::from(code - 1))
                };
                (prev, [width, 0, fade])
            }
        };
        if let Some(shape) = self.shaped(origin, clock.slopes) {
            return Some(shape.width_sample(pos - start, span, timing));
        }
        let from = self.steps[origin].level;
        let to = self.steps[(origin + 1) % count].level;
        Some(s.curve.width_sample(from, to, pos - start, span, timing))
    }
}
