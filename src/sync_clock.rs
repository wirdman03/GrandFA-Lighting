//! Master for a shared musical tempo. One nonblocking admission per deadline.
//! All times belong to one caller-provided monotonic microsecond timebase.
//! No thread, I/O, wall clock, implicit transport command or catch-up burst.
use crate::midi_stream::{ClockMode, ClockState};
use std::fmt;

mod meter;
pub use meter::{Measurements, Observation, Reception, WINDOW};
use meter::{Samples, Witness};

pub const MIN_BPM_MILLI: u32 = 30_000;
pub const MAX_BPM_MILLI: u32 = 300_000;
pub const TIMING_CLOCK: u8 = 0xf8;
pub const PPQN: u64 = 24;

// One elapsed microsecond advances phase by bpm_milli units. Carry the
// remainder, including scheduler latency, across every edge and tempo change.
const PERIOD: u64 = 60_000_000_000 / PPQN;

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
    Tempo,
    State,
    Pending,
    Regression,
    Late,
    Output,
    Overflow,
}

impl Fault {
    pub fn name(self) -> &'static str {
        match self {
            Self::Tempo => "TEMPO",
            Self::State => "STATE",
            Self::Pending => "PENDING",
            Self::Regression => "REGRESSION",
            Self::Late => "LATE",
            Self::Output => "OUTPUT",
            Self::Overflow => "OVERFLOW",
        }
    }
}

impl fmt::Display for Fault {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::Tempo => "tempo attendu de 30 000 à 300 000 milli-BPM",
            Self::State => "état d’horloge incompatible",
            Self::Pending => "impulsion en attente avant changement de tempo",
            Self::Regression => "horloge monotone régressive",
            Self::Late => "échéance dépassée d’au moins une demi-période",
            Self::Output => "impulsion refusée ou sortie indisponible",
            Self::Overflow => "limite de l’horloge atteinte",
        })
    }
}
impl std::error::Error for Fault {}

/// First inadmissible age of a pulse, measured from its integer deadline.
pub fn timeout_us(bpm_milli: u32) -> Result<u64, Fault> {
    checked_tempo(bpm_milli)?;
    Ok((PERIOD / 2).div_ceil(u64::from(bpm_milli)))
}

fn checked_tempo(tempo: u32) -> Result<(), Fault> {
    if (MIN_BPM_MILLI..=MAX_BPM_MILLI).contains(&tempo) {
        Ok(())
    } else {
        Err(Fault::Tempo)
    }
}

fn due(origin_us: u64, phase: u64, tempo: u32) -> Result<u64, Fault> {
    debug_assert!(phase < PERIOD);
    origin_us
        .checked_add((PERIOD - phase).div_ceil(u64::from(tempo)))
        .ok_or(Fault::Overflow)
}

fn position(ticks: u64) -> u64 {
    (u128::from(ticks) * 500 / u128::from(PPQN)).min(u128::from(u64::MAX)) as u64
}

fn clock_state(mode: ClockMode, ticks: u64, tempo: u32, last_us: Option<u64>) -> ClockState {
    let locked = mode == ClockMode::Locked && tempo != 0;
    ClockState {
        mode,
        ticks,
        position_ms: position(ticks),
        bpm_milli: locked.then_some(tempo),
        period_us: locked.then(|| (PERIOD + u64::from(tempo) / 2) / u64::from(tempo)),
        last_us,
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Pulse {
    pub generation: u64,
    pub tick: u64,
    pub due_us: u64,
    pub at_us: u64,
    pub bpm_milli: u32,
}

impl Pulse {
    pub fn state(self) -> ClockState {
        clock_state(
            ClockMode::Locked,
            self.tick,
            self.bpm_milli,
            Some(self.at_us),
        )
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Status {
    pub generation: u64,
    pub mode: Mode,
    pub bpm_milli: u32,
    pub ticks: u64,
    pub position_ms: u64,
    pub last_us: Option<u64>,
    pub deadline_us: Option<u64>,
    pub losses: u64,
    pub fault: Option<Fault>,
    pub send: Measurements,
    pub witness: Option<Reception>,
}

fn optional(n: Option<u64>) -> String {
    n.map_or_else(|| "-".into(), |v| v.to_string())
}

impl Status {
    pub fn report(&self) -> String {
        let recv = self.witness.unwrap_or_default();
        format!(
            concat!(
                "generation={} state={} bpm_milli={} ticks={} position_ms={} last_us={} deadline_us={} ",
                "losses={} fault={} {} witness={} {} recv_pending={} recv_missing={} recv_duplicates={} recv_stale={}"
            ),
            self.generation, self.mode.name(), self.bpm_milli, self.ticks, self.position_ms,
            optional(self.last_us), optional(self.deadline_us), self.losses,
            self.fault.map_or("-", Fault::name), self.send.report("send"),
            u8::from(self.witness.is_some()), recv.measurements.report("recv"), recv.pending,
            recv.missing, recv.duplicates, recv.stale
        )
    }
}

#[derive(Default)]
pub struct Clock {
    generation: u64,
    mode: Mode,
    bpm_milli: u32,
    ticks: u64,
    last_poll_us: u64,
    origin_us: u64,
    phase: u64,
    deadline: Option<u64>,
    latest: Option<Pulse>,
    losses: u64,
    fault: Option<Fault>,
    send: Samples,
    witness: Option<Box<Witness>>,
}

impl Clock {
    pub fn mode(&self) -> Mode {
        self.mode
    }

    pub fn generation(&self) -> u64 {
        self.generation
    }

    pub fn deadline_us(&self) -> Option<u64> {
        self.deadline
    }

    pub fn bpm_milli(&self) -> u32 {
        self.bpm_milli
    }

    /// The render consumer may coalesce several accepted edges into one Tick.
    /// Check the generation and the last delivered tick before dispatching it.
    pub fn latest(&self) -> Option<Pulse> {
        self.latest.filter(|_| self.mode == Mode::Running)
    }

    pub fn state(&self) -> ClockState {
        let mode = match self.mode {
            Mode::Off => ClockMode::Stopped,
            Mode::Running if self.latest.is_none() => ClockMode::Wait,
            Mode::Running => ClockMode::Locked,
            Mode::Lost => ClockMode::Lost,
        };
        clock_state(
            mode,
            self.ticks,
            self.bpm_milli,
            self.latest.map(|p| p.at_us),
        )
    }

    /// Bounded percentile calculation. Request on the control side only.
    pub fn status(&self) -> Status {
        Status {
            mode: self.mode,
            generation: self.generation,
            bpm_milli: self.bpm_milli,
            ticks: self.ticks,
            position_ms: position(self.ticks),
            last_us: self.latest.map(|p| p.at_us),
            deadline_us: self.deadline,
            losses: self.losses,
            fault: self.fault,
            send: self.send.snapshot(),
            witness: self.witness.as_deref().map(Witness::snapshot),
        }
    }

    /// Only use a witness that independently identifies a pulse and shares
    /// the monotonic timebase. A bare received F8 carries no such identity.
    pub fn set_witness(&mut self, enabled: bool) -> Result<(), Fault> {
        if self.mode != Mode::Off {
            return Err(Fault::State);
        }
        self.witness = enabled.then(Box::default);
        Ok(())
    }

    pub fn observe(&mut self, generation: u64, tick: u64, at_us: u64) -> Result<u64, Observation> {
        let witness = self.witness.as_deref_mut().ok_or(Observation::Disabled)?;
        witness.receive(
            self.mode == Mode::Running && self.generation == generation,
            tick,
            at_us,
        )
    }

    pub fn start(&mut self, bpm_milli: u32, now_us: u64) -> Result<(), Fault> {
        if self.mode != Mode::Off {
            return Err(Fault::State);
        }
        self.begin(bpm_milli, now_us)?;
        self.ticks = 0;
        self.losses = 0;
        self.send = Samples::default();
        if let Some(w) = self.witness.as_deref_mut() {
            w.reset();
        }
        Ok(())
    }

    fn begin(&mut self, bpm_milli: u32, now_us: u64) -> Result<(), Fault> {
        checked_tempo(bpm_milli)?;
        let deadline = due(now_us, 0, bpm_milli)?;
        self.generation = self.generation.checked_add(1).ok_or(Fault::Overflow)?;
        self.origin_us = now_us;
        self.last_poll_us = now_us;
        self.phase = 0;
        self.deadline = Some(deadline);
        self.bpm_milli = bpm_milli;
        self.mode = Mode::Running;
        self.fault = None;
        self.latest = None;
        Ok(())
    }

    pub fn resume(&mut self, now_us: u64) -> Result<(), Fault> {
        if self.mode != Mode::Lost {
            return Err(Fault::State);
        }
        if now_us < self.last_poll_us {
            return Err(Fault::Regression);
        }
        self.begin(self.bpm_milli, now_us)?;
        self.send.new_segment();
        if let Some(w) = self.witness.as_deref_mut() {
            w.new_segment();
        }
        Ok(())
    }

    pub fn stop(&mut self) {
        self.mode = Mode::Off;
        self.deadline = None;
        self.fault = None;
        if let Some(w) = self.witness.as_deref_mut() {
            w.close_segment();
        }
    }

    /// An asynchronous failure reported by the output driver.
    pub fn fail(&mut self) {
        if self.mode == Mode::Running {
            self.lose(Fault::Output);
        }
    }

    fn lose(&mut self, fault: Fault) -> Fault {
        self.mode = Mode::Lost;
        self.deadline = None;
        self.fault = Some(fault);
        self.losses = self.losses.saturating_add(1);
        if let Some(w) = self.witness.as_deref_mut() {
            w.close_segment();
        }
        fault
    }

    fn check_time(&mut self, now_us: u64) -> Result<u64, Fault> {
        let deadline = self.deadline.ok_or(Fault::State)?;
        if now_us < self.last_poll_us {
            return Err(self.lose(Fault::Regression));
        }
        self.last_poll_us = now_us;
        if now_us.saturating_sub(deadline) >= timeout_us(self.bpm_milli)? {
            return Err(self.lose(Fault::Late));
        }
        Ok(deadline)
    }

    fn progress(&self, now_us: u64) -> u64 {
        // check_time bounds this interval by 1.5 periods plus rounding.
        self.phase + (now_us - self.origin_us) * u64::from(self.bpm_milli)
    }

    /// Changing tempo preserves fractional phase. Poll an already due pulse
    /// first, so an operator adjustment never swallows or invents a clock.
    pub fn tempo(&mut self, bpm_milli: u32, now_us: u64) -> Result<(), Fault> {
        checked_tempo(bpm_milli)?;
        if now_us >= self.check_time(now_us)? {
            return Err(Fault::Pending);
        }
        let phase = self.progress(now_us);
        let deadline = due(now_us, phase, bpm_milli)?;
        self.phase = phase;
        self.origin_us = now_us;
        self.deadline = Some(deadline);
        self.bpm_milli = bpm_milli;
        Ok(())
    }

    /// Call at the dedicated clock deadline. The closure admits a single F8
    /// without blocking and reports whether the local output took ownership.
    pub fn poll(
        &mut self,
        now_us: u64,
        send: impl FnOnce(u8) -> bool,
    ) -> Result<Option<Pulse>, Fault> {
        if self.mode != Mode::Running {
            return Ok(None);
        }
        let due_us = self.check_time(now_us)?;
        if now_us < due_us {
            return Ok(None);
        }
        let phase = self.progress(now_us) - PERIOD;
        let Some(tick) = self.ticks.checked_add(1) else {
            return Err(self.lose(Fault::Overflow));
        };
        let next = due(now_us, phase, self.bpm_milli).map_err(|e| self.lose(e))?;
        let pulse = Pulse {
            generation: self.generation,
            tick,
            due_us,
            at_us: now_us,
            bpm_milli: self.bpm_milli,
        };
        if !send(TIMING_CLOCK) {
            return Err(self.lose(Fault::Output));
        }
        self.phase = phase;
        self.origin_us = now_us;
        self.deadline = Some(next);
        self.ticks = tick;
        self.latest = Some(pulse);
        self.send.add(due_us, now_us);
        if let Some(w) = self.witness.as_deref_mut() {
            w.expect(pulse);
        }
        Ok(Some(pulse))
    }
}
