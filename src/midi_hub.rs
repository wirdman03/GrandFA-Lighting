//! MIDI port control belongs to the editor. The render loop only consumes
//! bounded, already received data. Keep the returned batch alive until the
//! final signal has been applied, so OFF cannot interleave with delivery.
use lanterne::{
    midi_native::{self, Endpoint, Input, Output, Packet, Stats},
    midi_stream::{Clock, ClockMode, ClockState, Event, Stream, CLOCK_TIMEOUT_US},
};
use std::{
    collections::BTreeMap,
    io,
    sync::{Arc, Mutex, MutexGuard, OnceLock, TryLockError},
    time::{Duration, Instant},
};

mod command;
mod mtc;
mod receive;
pub(crate) use mtc::Sample;
mod tempo;
#[cfg(test)]
mod tests;
mod timer;

const LIMIT: usize = 8;
const MAX_PACKETS: usize = 16;
const MAX_BYTES: usize = 256;
const MAX_SIGNALS: usize = 8;
// An old generation may release and reset a master before any port is read.
// A single event can also cause a paired reset or a clock loss and restart.
const BATCH: usize = LIMIT * (2 + MAX_SIGNALS + 4);

#[derive(Default)]
struct Slots {
    inputs: [Option<Source>; LIMIT],
    // Origin and route transitions share the input generation barrier.
    // The pulse worker never acquires this lock.
    tempo: Option<tempo::Origin>,
}
impl std::ops::Deref for Slots {
    type Target = [Option<Source>; LIMIT];
    fn deref(&self) -> &Self::Target {
        &self.inputs
    }
}
impl std::ops::DerefMut for Slots {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.inputs
    }
}
type Shared = Arc<Mutex<Slots>>;
type Result<T> = std::result::Result<T, String>;

pub use lanterne::{midi_native::Lease, midi_stream::ClockChange};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MtcBytes {
    Quarter([u8; 2]),
    Full([u8; 10]),
}

impl AsRef<[u8]> for MtcBytes {
    fn as_ref(&self) -> &[u8] {
        match self {
            Self::Quarter(bytes) => bytes,
            Self::Full(bytes) => bytes,
        }
    }
}

impl std::ops::Deref for MtcBytes {
    type Target = [u8];
    fn deref(&self) -> &[u8] {
        self.as_ref()
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Signal {
    Remote(u16, [u8; 3]),
    Mtc(u16, MtcBytes),
    Clock(u16, ClockState, ClockChange),
    Release(u16),
    ResetTime,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Master {
    Mtc,
    Clock,
}

impl Master {
    fn name(self) -> &'static str {
        match self {
            Self::Mtc => "MTC",
            Self::Clock => "CLOCK",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Mode {
    remote: bool,
    master: Option<Master>,
}

impl Mode {
    fn parse(text: &str) -> Result<Self> {
        let (remote, master) = match text {
            "REMOTE" => (true, None),
            "MTC" => (false, Some(Master::Mtc)),
            "CLOCK" => (false, Some(Master::Clock)),
            "REMOTE+MTC" => (true, Some(Master::Mtc)),
            "REMOTE+CLOCK" => (true, Some(Master::Clock)),
            _ => return Err("mode d’entrée MIDI incorrect".into()),
        };
        Ok(Self { remote, master })
    }

    fn name(self) -> &'static str {
        match (self.remote, self.master) {
            (_, None) => "REMOTE",
            (false, Some(Master::Mtc)) => "MTC",
            (false, Some(Master::Clock)) => "CLOCK",
            (true, Some(Master::Mtc)) => "REMOTE+MTC",
            (true, Some(Master::Clock)) => "REMOTE+CLOCK",
        }
    }
}

#[derive(Clone, Copy)]
struct Identity {
    source: u16,
    generation: u64,
    mode: Mode,
}

impl Identity {
    fn release(self, batch: &mut Vec<Signal>) {
        if self.mode.remote {
            batch.push(Signal::Release(self.source));
        }
        if self.mode.master.is_some() {
            batch.push(Signal::ResetTime);
        }
    }
}

struct Source {
    identity: Identity,
    id: Arc<str>,
    device: Option<Input>,
    closed: Stats,
    fault: Option<&'static str>,
    detail: Arc<OnceLock<io::Error>>,
    pending: Option<(Packet, usize)>,
    stream: Stream,
    recent: [(bool, u64); 2],
    last: Option<Instant>,
    sense: bool,
    resets: u64,
    invalid: u64,
    clock: Clock,
    clock_state: ClockState,
    epoch: Option<Instant>,
    clock_deadline: Option<Instant>,
    clock_floor: u64,
}

impl Source {
    fn new(identity: Identity, id: Arc<str>, device: Input) -> Self {
        Self {
            identity,
            id,
            device: Some(device),
            closed: Stats::default(),
            fault: None,
            detail: Arc::default(),
            pending: None,
            stream: Stream::default(),
            recent: [(false, 0); 2],
            last: None,
            sense: false,
            resets: 0,
            invalid: 0,
            clock: Clock::default(),
            clock_state: ClockState::default(),
            epoch: None,
            clock_deadline: None,
            clock_floor: 0,
        }
    }
}

struct Target {
    id: String,
    generation: u64,
    device: Option<Output>,
    // Editor-only admissions for this opening. Zero denotes a legacy SEND.
    // The worker separately tracks actual attempts for cleanup on close.
    notes: BTreeMap<(u8, u8), u64>,
    last_press: u64,
    closed: Stats,
    fault: Option<String>,
}

trait Provider: Send {
    fn list(&mut self) -> io::Result<Vec<Endpoint>>;
    fn input(&mut self, id: &str) -> io::Result<Input>;
    fn output(&mut self, id: &str) -> io::Result<Output>;
}

struct Native;
impl Provider for Native {
    fn list(&mut self) -> io::Result<Vec<Endpoint>> {
        midi_native::list()
    }
    fn input(&mut self, id: &str) -> io::Result<Input> {
        Input::open(id)
    }
    fn output(&mut self, id: &str) -> io::Result<Output> {
        Output::open(id)
    }
}

pub struct Control {
    music: tempo::ControlClock,
    mtc: mtc::Controller,
    shared: Shared,
    targets: BTreeMap<u16, Target>,
    generation: u64,
    provider: Box<dyn Provider>,
    inventory: Option<(u64, Vec<Endpoint>)>,
}

pub struct Listener {
    music: tempo::Reader,
    mtc: mtc::Observer,
    shared: Shared,
    previous: [Option<Identity>; LIMIT],
    signals: Vec<Signal>,
    stamps: [u64; BATCH],
    retired: Vec<Input>,
    last_poll: Option<Instant>,
}

/// Consuming the iterator inline makes OFF an ordering barrier. Empty when
/// the editor is exchanging slots. No rendering wait on editor work.
pub struct Batch<'a> {
    // Dropped before retired inputs, including on an early exit.
    _guard: Option<MutexGuard<'a, Slots>>,
    signals: std::vec::Drain<'a, Signal>,
    stamps: std::slice::Iter<'a, u64>,
    _retired: std::vec::Drain<'a, Input>,
}

impl Batch<'_> {
    pub fn next_stamped(&mut self) -> Option<(Signal, u64)> {
        let signal = self.signals.next()?;
        Some((signal, *self.stamps.next().expect("one slot per signal")))
    }
}
impl Iterator for Batch<'_> {
    type Item = Signal;
    fn next(&mut self) -> Option<Signal> {
        self.next_stamped().map(|(signal, _)| signal)
    }
    fn size_hint(&self) -> (usize, Option<usize>) {
        self.signals.size_hint()
    }
}
impl ExactSizeIterator for Batch<'_> {}

pub fn start() -> (Control, Listener) {
    pair(Box::new(Native))
}

fn pair(provider: Box<dyn Provider>) -> (Control, Listener) {
    let shared = Arc::<Mutex<Slots>>::default();
    let (music, reader) = tempo::pair();
    let (mtc, observer) = mtc::pair();
    (
        Control {
            music,
            mtc,
            shared: shared.clone(),
            targets: BTreeMap::new(),
            generation: 0,
            provider,
            inventory: None,
        },
        Listener {
            music: reader,
            mtc: observer,
            shared,
            previous: [None; LIMIT],
            signals: Vec::with_capacity(BATCH),
            stamps: [0; BATCH],
            retired: Vec::with_capacity(LIMIT),
            last_poll: None,
        },
    )
}

impl Drop for Control {
    fn drop(&mut self) {
        self.off();
    }
}
