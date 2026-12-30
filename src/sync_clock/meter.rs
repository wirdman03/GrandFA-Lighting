//! Bounded diagnostics for the dedicated MIDI clock.
//! Arrival order controls the percentile window, deadline order the drift.
use super::Pulse;

pub const WINDOW: usize = 1024;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Measurements {
    pub count: u64,
    pub p50_us: Option<u64>,
    pub p95_us: Option<u64>,
    pub max_us: Option<u64>,
    pub drift_us: Option<i128>,
    pub ppm_milli: Option<i128>,
}

impl Measurements {
    pub(super) fn report(self, name: &str) -> String {
        fn fmt<T: ToString>(n: Option<T>) -> String {
            n.map_or_else(|| "-".into(), |v| v.to_string())
        }
        format!(
            "{name}_count={} {name}_p50_us={} {name}_p95_us={} {name}_max_us={} {name}_drift_us={} {name}_ppm_milli={}",
            self.count, fmt(self.p50_us), fmt(self.p95_us), fmt(self.max_us),
            fmt(self.drift_us), fmt(self.ppm_milli)
        )
    }
}

pub(super) struct Samples {
    ring: [u64; WINDOW],
    count: u64,
    peak: Option<u64>,
    first: Option<(u64, u64)>,
    last: Option<(u64, u64)>,
}

impl Default for Samples {
    fn default() -> Self {
        Self {
            ring: [0; WINDOW],
            count: 0,
            peak: None,
            first: None,
            last: None,
        }
    }
}

impl Samples {
    pub(super) fn new_segment(&mut self) {
        self.first = None;
        self.last = None;
    }

    pub(super) fn add(&mut self, due: u64, at: u64) {
        let value = at - due;
        self.ring[(self.count % WINDOW as u64) as usize] = value;
        self.count = self.count.saturating_add(1);
        self.peak = Some(value.max(self.peak.unwrap_or(0)));
        if self.first.is_none_or(|(d, _)| due < d) {
            self.first = Some((due, value));
        }
        if self.last.is_none_or(|(d, _)| due > d) {
            self.last = Some((due, value));
        }
    }

    pub(super) fn snapshot(&self) -> Measurements {
        if self.count == 0 {
            return Measurements::default();
        }
        let n = self.count.min(WINDOW as u64) as usize;
        let mut window = self.ring;
        window[..n].sort_unstable();
        let lo = window[(n - 1) / 2];
        let hi = window[n / 2];
        let mut result = Measurements {
            count: self.count,
            p50_us: Some(lo + (hi - lo) / 2),
            p95_us: Some(window[(95 * n).div_ceil(100) - 1]),
            max_us: self.peak,
            ..Measurements::default()
        };
        if let (Some((d0, v0)), Some((d1, v1))) = (self.first, self.last) {
            if d1 > d0 {
                let drift = i128::from(v1) - i128::from(v0);
                result.drift_us = Some(drift);
                result.ppm_milli = Some(drift * 1_000_000_000 / i128::from(d1 - d0));
            }
        }
        result
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Reception {
    pub measurements: Measurements,
    pub pending: u64,
    pub missing: u64,
    pub duplicates: u64,
    pub stale: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Observation {
    Disabled,
    Stale,
    Early,
    Duplicate,
}

#[derive(Clone, Copy)]
struct Slot {
    tick: u64,
    due: u64,
    at: u64,
    seen: bool,
}

pub(super) struct Witness {
    slots: [Option<Slot>; WINDOW],
    samples: Samples,
    counts: Reception,
}

impl Default for Witness {
    fn default() -> Self {
        Self {
            slots: [None; WINDOW],
            samples: Samples::default(),
            counts: Reception::default(),
        }
    }
}

fn index(tick: u64) -> usize {
    (tick % WINDOW as u64) as usize
}

impl Witness {
    pub(super) fn reset(&mut self) {
        self.slots.fill(None);
        self.samples = Samples::default();
        self.counts = Reception::default();
    }

    pub(super) fn close_segment(&mut self) {
        self.counts.missing = self.counts.missing.saturating_add(self.counts.pending);
        self.counts.pending = 0;
    }

    pub(super) fn new_segment(&mut self) {
        self.slots.fill(None);
        self.samples.new_segment();
    }

    pub(super) fn expect(&mut self, pulse: Pulse) {
        let slot = &mut self.slots[index(pulse.tick)];
        if slot.is_some_and(|s| !s.seen) {
            self.counts.missing = self.counts.missing.saturating_add(1);
        } else {
            self.counts.pending += 1;
        }
        *slot = Some(Slot {
            tick: pulse.tick,
            due: pulse.due_us,
            at: pulse.at_us,
            seen: false,
        });
    }

    pub(super) fn receive(
        &mut self,
        current: bool,
        tick: u64,
        at_us: u64,
    ) -> Result<u64, Observation> {
        let Some(s) = self.slots[index(tick)]
            .as_mut()
            .filter(|s| current && s.tick == tick)
        else {
            self.counts.stale = self.counts.stale.saturating_add(1);
            return Err(Observation::Stale);
        };
        if s.seen {
            self.counts.duplicates = self.counts.duplicates.saturating_add(1);
            return Err(Observation::Duplicate);
        }
        if at_us < s.at {
            self.counts.stale = self.counts.stale.saturating_add(1);
            return Err(Observation::Early);
        }
        s.seen = true;
        self.counts.pending -= 1;
        self.samples.add(s.due, at_us);
        Ok(at_us - s.due)
    }

    pub(super) fn snapshot(&self) -> Reception {
        Reception {
            measurements: self.samples.snapshot(),
            ..self.counts
        }
    }
}
