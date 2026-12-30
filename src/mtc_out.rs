//! Forward MIDI Time Code on a caller-provided monotonic microsecond clock.
//! One quarter at most per poll. No I/O, implicit transport or heap-backed queue.
//! A successful callback means local admission only, never remote synchronisation.
use std::{fmt, str::FromStr};

/// Only active after the first explicit position sample of a segment.
pub const WATCHDOG_US: u64 = 250_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Rate {
    F24,
    F25,
    Drop2997,
    F30,
}

impl FromStr for Rate {
    type Err = Fault;

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        match value {
            "24" => Ok(Self::F24),
            "25" => Ok(Self::F25),
            "29.97" => Ok(Self::Drop2997),
            "30" => Ok(Self::F30),
            _ => Err(Fault::Rate),
        }
    }
}

impl Rate {
    pub fn name(self) -> &'static str {
        match self {
            Self::F24 => "24",
            Self::F25 => "25",
            Self::Drop2997 => "29.97",
            Self::F30 => "30",
        }
    }

    pub fn code(self) -> u8 {
        match self {
            Self::F24 => 0,
            Self::F25 => 1,
            Self::Drop2997 => 2,
            Self::F30 => 3,
        }
    }

    fn nominal(self) -> u64 {
        match self {
            Self::F24 => 24,
            Self::F25 => 25,
            Self::Drop2997 | Self::F30 => 30,
        }
    }

    // A frame lasts exactly scale_us / nominal microseconds.
    fn scale_us(self) -> u64 {
        if self == Self::Drop2997 {
            1_001_000
        } else {
            1_000_000
        }
    }

    pub fn frames_per_day(self) -> u64 {
        if self == Self::Drop2997 {
            144 * 17_982
        } else {
            86_400 * self.nominal()
        }
    }

    /// First inadmissible age, measured from a rounded-up quarter deadline.
    pub fn timeout_us(self) -> u64 {
        self.scale_us().div_ceil(8 * self.nominal())
    }

    // Numbering is applied only here, never to the scheduler. Each ten-minute
    // block consists of 1800 pictures followed by nine minutes of 1798 pictures.
    fn label(self, frame: u64) -> [u8; 4] {
        let mut label = frame % self.frames_per_day();
        if self == Self::Drop2997 {
            let block = label / 17_982;
            let within = label % 17_982;
            let minutes = if within < 1800 {
                0
            } else {
                1 + (within - 1800) / 1798
            };
            label += 18 * block + 2 * minutes;
        }
        let fps = self.nominal();
        let seconds = label / fps;
        [
            (self.code() << 5) | (seconds / 3600) as u8,
            (seconds / 60 % 60) as u8,
            (seconds % 60) as u8,
            (label % fps) as u8,
        ]
    }

    fn full(self, position_ms: u64) -> [u8; 10] {
        let frame = u128::from(position_ms) * 1000 * u128::from(self.nominal())
            / u128::from(self.scale_us());
        // Even at 30 fps this quotient is at most 3% of u64::MAX.
        let [hh, mm, ss, ff] = self.label(frame as u64);
        [0xf0, 0x7f, 0x7f, 1, 1, hh, mm, ss, ff, 0xf7]
    }

    fn quarter(self, index: u64) -> [u8; 2] {
        // All eight messages describe the image that started at part zero.
        // The forward receiver, not this sender, adds two images at part seven.
        let [hh, mm, ss, ff] = self.label((index / 8) * 2);
        let part = (index % 8) as u8;
        let byte = [ff, ss, mm, hh][usize::from(part / 2)];
        let nibble = (byte >> (4 * (part % 2))) & 15;
        [0xf1, (part << 4) | nibble]
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Mode {
    #[default]
    Off,
    Running,
    Lost,
}

impl Mode {
    pub fn name(self) -> &'static str {
        match self {
            Self::Off => "OFF",
            Self::Running => "RUNNING",
            Self::Lost => "LOST",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Fault {
    Rate,
    State,
    Stale,
    Regression,
    Late,
    Jump,
    Reference,
    Output,
    Overflow,
}

impl Fault {
    pub fn name(self) -> &'static str {
        match self {
            Self::Rate => "RATE",
            Self::State => "STATE",
            Self::Stale => "STALE",
            Self::Regression => "REGRESSION",
            Self::Late => "LATE",
            Self::Jump => "JUMP",
            Self::Reference => "REFERENCE",
            Self::Output => "OUTPUT",
            Self::Overflow => "OVERFLOW",
        }
    }
}

impl fmt::Display for Fault {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::Rate => "cadence MTC attendue 24, 25, 29.97 ou 30",
            Self::State => "état MTC incompatible",
            Self::Stale => "ancienne génération MTC",
            Self::Regression => "horloge monotone régressive",
            Self::Late => "retard d’au moins la moitié d’un quart d’image",
            Self::Jump => "position hors du segment MTC en lecture avant",
            Self::Reference => "position de la frise absente depuis 250 ms",
            Self::Output => "message MTC refusé ou sortie indisponible",
            Self::Overflow => "limite de l’horloge MTC atteinte",
        })
    }
}
impl std::error::Error for Fault {}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Quarter {
    pub generation: u64,
    pub rate: Rate,
    pub due_us: u64,
    pub at_us: u64,
    pub timeout_us: u64,
    pub part: u8,
    pub bytes: [u8; 2],
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Full {
    pub generation: u64,
    pub rate: Rate,
    pub position_ms: u64,
    pub at_us: u64,
    pub bytes: [u8; 10],
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Observation {
    pub position_ms: u64,
    pub at_us: u64,
    /// Signed difference against the start anchor, with millisecond quantisation.
    pub drift_us: i64,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Status {
    pub mode: Mode,
    pub generation: u64,
    pub rate: Option<Rate>,
    /// Next wakeup including the observation watchdog, if enabled.
    pub deadline_us: Option<u64>,
    pub latest: Option<Quarter>,
    pub observed: Option<Observation>,
    pub sent: u64,
    pub losses: u64,
    pub max_late_us: u64,
    pub fault: Option<Fault>,
}

#[derive(Clone, Copy)]
struct Segment {
    origin_us: u64,
    position_ms: u64,
    rate: Rate,
    index: u64,
    due_us: u64,
}

impl Segment {
    fn new(rate: Rate, position_ms: u64, origin_us: u64) -> Result<Self, Fault> {
        // Round to the first even frame boundary at or after the requested time.
        // Absolute frame parity alternates every second in the 25 fps label field.
        let pair = (u128::from(position_ms) * 1000 * u128::from(rate.nominal()))
            .div_ceil(2 * u128::from(rate.scale_us()));
        let index = u64::try_from(pair * 8).map_err(|_| Fault::Overflow)?;
        let mut segment = Self {
            origin_us,
            position_ms,
            rate,
            index,
            due_us: origin_us,
        };
        segment.due_us = segment.deadline(index)?;
        Ok(segment)
    }

    // Round the absolute rational boundary exactly once. Neither wakeup jitter
    // nor the fractional part of an individual quarter shifts later deadlines.
    fn deadline(self, index: u64) -> Result<u64, Fault> {
        let clock_us = (u128::from(index) * u128::from(self.rate.scale_us()))
            .div_ceil(4 * u128::from(self.rate.nominal()));
        if clock_us / 1000 > u128::from(u64::MAX) {
            return Err(Fault::Overflow);
        }
        let delta = clock_us - u128::from(self.position_ms) * 1000;
        u64::try_from(u128::from(self.origin_us) + delta).map_err(|_| Fault::Overflow)
    }

    fn next(self) -> Result<Self, Fault> {
        let index = self.index.checked_add(1).ok_or(Fault::Overflow)?;
        Ok(Self {
            index,
            due_us: self.deadline(index)?,
            ..self
        })
    }
}

/// A single forward master. Monotonic timestamps share one epoch for the
/// lifetime of this object, including across stop and explicit restart.
#[derive(Default)]
pub struct Clock {
    status: Status,
    segment: Option<Segment>,
    last_us: u64,
}

impl Clock {
    pub fn mode(&self) -> Mode {
        self.status.mode
    }

    pub fn generation(&self) -> u64 {
        self.status.generation
    }

    pub fn deadline_us(&self) -> Option<u64> {
        self.status.deadline_us
    }

    pub fn status(&self) -> Status {
        self.status
    }

    fn next_generation(&self, now_us: u64) -> Result<u64, Fault> {
        if now_us < self.last_us {
            return Err(Fault::Regression);
        }
        self.generation().checked_add(1).ok_or(Fault::Overflow)
    }

    fn refresh(&mut self, segment: Segment) {
        let expiry = self
            .status
            .observed
            .and_then(|o| o.at_us.checked_add(WATCHDOG_US));
        self.status.deadline_us = Some(expiry.map_or(segment.due_us, |t| t.min(segment.due_us)));
        self.segment = Some(segment);
    }

    fn begin(
        &mut self,
        rate: Rate,
        position_ms: u64,
        origin_us: u64,
        now_us: u64,
    ) -> Result<(), Fault> {
        let generation = self.next_generation(now_us)?;
        let segment = Segment::new(rate, position_ms, origin_us)?;
        let previous = if self.mode() == Mode::Lost {
            self.status
        } else {
            Status::default()
        };
        self.status = Status {
            generation,
            mode: Mode::Running,
            rate: Some(rate),
            sent: previous.sent,
            losses: previous.losses,
            max_late_us: previous.max_late_us,
            ..Status::default()
        };
        self.last_us = now_us;
        self.refresh(segment);
        Ok(())
    }

    /// Arm from an established position without sending a locate or a quarter.
    pub fn start(&mut self, rate: Rate, position_ms: u64, now_us: u64) -> Result<(), Fault> {
        if self.mode() != Mode::Off {
            return Err(Fault::State);
        }
        self.begin(rate, position_ms, now_us, now_us)
    }

    /// Discard the broken assembly and restart at a fresh, explicit position.
    pub fn resume(&mut self, position_ms: u64, now_us: u64) -> Result<(), Fault> {
        if self.mode() != Mode::Lost {
            return Err(Fault::State);
        }
        self.begin(
            self.status.rate.ok_or(Fault::State)?,
            position_ms,
            now_us,
            now_us,
        )
    }

    /// Start (Some) or recover (None) on the renderer's integer-ms grid.
    /// Validate the high-resolution admission timestamp independently of
    /// the position anchor. A previous poll can occupy the same millisecond.
    pub fn from_render_sample(
        &mut self,
        rate: Option<Rate>,
        position_ms: u64,
        sample_ms: u64,
        now_us: u64,
    ) -> Result<(), Fault> {
        let rate = match (rate, self.mode()) {
            (Some(rate), Mode::Off) => rate,
            (None, Mode::Lost) => self.status.rate.ok_or(Fault::State)?,
            _ => return Err(Fault::State),
        };
        let origin = sample_ms.checked_mul(1000).ok_or(Fault::Overflow)?;
        if sample_ms < self.last_us / 1000 || origin > now_us {
            return Err(Fault::Regression);
        }
        if now_us - origin >= WATCHDOG_US {
            return Err(Fault::Reference);
        }
        self.begin(rate, position_ms, origin, now_us)
    }

    /// Disarm without completing a partial group or sending any transport byte.
    pub fn stop(&mut self) {
        self.segment = None;
        self.status.mode = Mode::Off;
        self.status.deadline_us = None;
        self.status.observed = None;
        self.status.latest = None;
        self.status.fault = None;
    }

    /// One explicitly requested full-frame locate, addressed to all devices on
    /// the caller-selected output. Even a failed locate leaves playback off.
    pub fn locate(
        &mut self,
        rate: Rate,
        position_ms: u64,
        now_us: u64,
        send: impl FnOnce(Full) -> bool,
    ) -> Result<Full, Fault> {
        if self.mode() != Mode::Off {
            return Err(Fault::State);
        }
        let generation = self.next_generation(now_us)?;
        let full = Full {
            generation,
            rate,
            position_ms,
            at_us: now_us,
            bytes: rate.full(position_ms),
        };
        self.last_us = now_us;
        self.status = Status {
            generation,
            rate: Some(rate),
            ..Status::default()
        };
        if !send(full) {
            self.status.fault = Some(Fault::Output);
            return Err(Fault::Output);
        }
        Ok(full)
    }

    fn lose(&mut self, fault: Fault) -> Fault {
        self.segment = None;
        self.status.mode = Mode::Lost;
        self.status.deadline_us = None;
        self.status.fault = Some(fault);
        self.status.losses = self.status.losses.saturating_add(1);
        fault
    }

    /// A late driver refusal cannot poison the new segment or retry an old byte.
    pub fn fail(&mut self, generation: u64) -> bool {
        if generation != self.generation() || self.mode() != Mode::Running {
            return false;
        }
        self.lose(Fault::Output);
        true
    }

    /// A render sample explicitly ceased to be a usable transport. Fail
    /// the segment now, without waiting for the absence timer to run out.
    pub fn lose_reference(&mut self, generation: u64) -> bool {
        if generation != self.generation() || self.mode() != Mode::Running {
            return false;
        }
        self.lose(Fault::Reference);
        true
    }

    /// Optional lower-rate guard against a jump, hold or disappearance of the
    /// transport. Pass the time of measurement, not the time of dequeuing. A
    /// sample may trail the latest poll but never an earlier accepted sample.
    /// The caller must still stop immediately on an explicit pause or seek.
    pub fn observe(
        &mut self,
        generation: u64,
        position_ms: u64,
        at_us: u64,
    ) -> Result<Observation, Fault> {
        if generation != self.generation() {
            return Err(Fault::Stale);
        }
        let segment = self.segment.ok_or(Fault::State)?;
        let previous = self.status.observed.unwrap_or(Observation {
            position_ms: segment.position_ms,
            at_us: segment.origin_us,
            drift_us: 0,
        });
        if at_us < previous.at_us {
            return Err(self.lose(Fault::Regression));
        }
        self.last_us = self.last_us.max(at_us);
        if self.last_us - at_us >= WATCHDOG_US
            || self
                .status
                .observed
                .is_some_and(|o| self.last_us - o.at_us >= WATCHDOG_US)
        {
            return Err(self.lose(Fault::Reference));
        }
        let drift = (i128::from(position_ms) - i128::from(segment.position_ms)) * 1000
            - i128::from(at_us - segment.origin_us);
        if position_ms < previous.position_ms
            || (at_us == previous.at_us && position_ms != previous.position_ms)
            || drift.abs() > 1000
        {
            return Err(self.lose(Fault::Jump));
        }
        let sample = Observation {
            position_ms,
            at_us,
            drift_us: drift as i64,
        };
        self.status.observed = Some(sample);
        self.refresh(segment);
        Ok(sample)
    }

    /// Try to admit at most one fresh quarter on a dedicated clock worker.
    /// The callback must be nonblocking and preserve generation and deadline.
    pub fn poll(
        &mut self,
        now_us: u64,
        send: impl FnOnce(Quarter) -> bool,
    ) -> Result<Option<Quarter>, Fault> {
        let Some(segment) = self.segment else {
            return Ok(None);
        };
        if now_us < self.last_us {
            return Err(self.lose(Fault::Regression));
        }
        self.last_us = now_us;
        if self
            .status
            .observed
            .is_some_and(|o| now_us - o.at_us >= WATCHDOG_US)
        {
            return Err(self.lose(Fault::Reference));
        }
        if now_us < segment.due_us {
            return Ok(None);
        }
        let age = now_us - segment.due_us;
        self.status.max_late_us = self.status.max_late_us.max(age);
        if age >= segment.rate.timeout_us() {
            return Err(self.lose(Fault::Late));
        }

        // Validate all fallible state transitions before calling the driver.
        let next = segment.next().map_err(|e| self.lose(e))?;
        let Some(sent) = self.status.sent.checked_add(1) else {
            return Err(self.lose(Fault::Overflow));
        };
        let quarter = Quarter {
            generation: self.generation(),
            rate: segment.rate,
            due_us: segment.due_us,
            at_us: now_us,
            timeout_us: segment.rate.timeout_us(),
            part: (segment.index % 8) as u8,
            bytes: segment.rate.quarter(segment.index),
        };
        if !send(quarter) {
            return Err(self.lose(Fault::Output));
        }
        self.status.latest = Some(quarter);
        self.status.sent = sent;
        self.refresh(next);
        Ok(Some(quarter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn coarse_sample_keeps_the_grid_while_admission_time_never_regresses() {
        let mut c = Clock::default();
        c.start(Rate::F25, 0, 1_001).unwrap();
        c.poll(1_451, |_| true).unwrap();
        c.stop();
        assert_eq!(
            c.from_render_sample(Some(Rate::F25), 1, 1, 1_450),
            Err(Fault::Regression)
        );
        assert_eq!(
            c.from_render_sample(Some(Rate::F25), 1, 0, 1_900),
            Err(Fault::Regression)
        );
        assert_eq!(
            c.from_render_sample(Some(Rate::F25), 1, 2, 1_901),
            Err(Fault::Regression)
        );
        c.from_render_sample(Some(Rate::F25), 1, 1, 1_999).unwrap();
        let g = c.generation();
        c.observe(g, 1, 1_000).unwrap();
        assert_eq!(c.deadline_us(), Some(80_000));
        assert_eq!(c.observe(g, 28, 28_000).unwrap().drift_us, 0);
        assert!(!c.lose_reference(g - 1));
        assert!(c.lose_reference(g));
        assert_eq!(c.status().fault, Some(Fault::Reference));
        assert_eq!(
            c.from_render_sample(None, 28, 28, 278_000),
            Err(Fault::Reference)
        );
        c.from_render_sample(None, 28, 28, 28_572).unwrap();
        assert_eq!(c.deadline_us(), Some(80_000));
    }

    #[test]
    fn counters_never_reuse_authority_or_wrap() {
        let mut clock = Clock::default();
        clock.status.generation = u64::MAX;
        assert_eq!(clock.start(Rate::F25, 0, 0), Err(Fault::Overflow));
        assert_eq!(
            clock.locate(Rate::F25, 0, 0, |_| panic!()),
            Err(Fault::Overflow)
        );
        assert_eq!(clock.mode(), Mode::Off);
        let mut clock = Clock::default();
        clock.start(Rate::F25, 0, 0).unwrap();
        clock.status.sent = u64::MAX;
        clock.status.losses = u64::MAX;
        assert_eq!(clock.poll(0, |_| panic!()), Err(Fault::Overflow));
        assert_eq!(clock.status.losses, u64::MAX);
        assert_eq!(clock.status.sent, u64::MAX);
        assert_eq!(clock.mode(), Mode::Lost);
    }
}
