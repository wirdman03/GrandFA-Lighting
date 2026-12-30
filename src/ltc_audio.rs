//! Explicit local LTC line input. No default device, routing, or PCM storage.
//! Only list() and Stream::open may access a system audio API.
#![deny(unsafe_op_in_unsafe_fn)]

use std::{
    cell::Cell,
    io,
    sync::{
        atomic::{AtomicBool, AtomicU16, AtomicU64, Ordering},
        mpsc, Arc, OnceLock,
    },
    time::{Duration, Instant},
};

#[cfg(any(target_os = "macos", windows, test))]
mod notices;
#[cfg(target_os = "macos")]
#[path = "ltc_audio/macos.rs"]
mod platform;
#[cfg(any(windows, test))]
mod windows;
#[cfg(windows)]
use windows as platform;
#[cfg(any(target_os = "linux", test))]
mod linux;
#[cfg(target_os = "linux")]
use linux as platform;
#[cfg(not(any(target_os = "macos", target_os = "linux", windows)))]
mod platform;
mod worker;

#[cfg(any(target_os = "macos", target_os = "linux", windows, test))]
fn hex(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789ABCDEF";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &byte in bytes {
        out.push(HEX[usize::from(byte >> 4)] as char);
        out.push(HEX[usize::from(byte & 15)] as char);
    }
    out
}

pub const SAMPLE_RATE: u32 = 48_000;
pub const FRAMES: usize = 480;
pub const CAPACITY: usize = 16;
pub const MAX_DEVICES: usize = 128;
const MAX_AGE: Duration = Duration::from_millis(100);
const IDLE: Duration = Duration::from_millis(250);

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Device {
    pub id: String,
    pub name: String,
}

fn invalid(why: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, why)
}

fn valid_id(id: &str) -> bool {
    (1..=256).contains(&id.len()) && id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
}

fn inventory(mut devices: Vec<Device>) -> io::Result<Vec<Device>> {
    if devices.len() > MAX_DEVICES {
        return Err(invalid("trop d’entrées audio"));
    }
    devices.sort_by(|a, b| a.id.cmp(&b.id));
    if devices.windows(2).any(|p| p[0].id == p[1].id) {
        return Err(invalid("clés audio ambiguës"));
    }
    for device in &mut devices {
        if !valid_id(&device.id) {
            return Err(invalid("clé audio incorrecte"));
        }
        device.name = device
            .name
            .chars()
            .filter(|c| !c.is_control() && !matches!(c, '\u{2028}' | '\u{2029}'))
            .take(128)
            .collect();
        if device.name.trim().is_empty() {
            device.name = device.id.chars().take(128).collect();
        }
    }
    Ok(devices)
}

/// Explicit inventory only. No recording is started by this function.
pub fn list() -> io::Result<Vec<Device>> {
    worker::list(|| inventory(platform::list()?))
}

#[derive(Clone, Copy)]
struct Format {
    channels: u8,
    channel: u8,
}
impl Format {
    fn new(channels: u8, channel: u8) -> io::Result<Self> {
        if (1..=2).contains(&channels) && (1..=channels).contains(&channel) {
            Ok(Self { channels, channel })
        } else {
            Err(invalid("entrée mono ou stéréo et canal de 1 à 2 attendus"))
        }
    }
    fn stride(self) -> usize {
        usize::from(self.channels)
    }
}

/// Consecutive selected samples, already converted to the unsigned LTC
/// decoder format. The first block starts at sample zero.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Block {
    pub at: Instant,
    pub first: u64,
    samples: [u8; FRAMES],
    len: usize,
}
impl Block {
    pub fn as_bytes(&self) -> &[u8] {
        &self.samples[..self.len]
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub struct Stats {
    pub blocks: u64,
    pub samples: u64,
    pub dropped: u64,
    pub errors: u64,
    pub peak: u16,
}

fn add(counter: &AtomicU64, value: u64) {
    let _ = counter.fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
        Some(n.saturating_add(value))
    });
}

struct State {
    epoch: Instant,
    progress_us: AtomicU64,
    stopped: AtomicBool,
    failed: AtomicBool,
    reason: OnceLock<&'static str>,
    blocks: AtomicU64,
    samples: AtomicU64,
    dropped: AtomicU64,
    errors: AtomicU64,
    peak: AtomicU16,
}

impl State {
    fn new() -> Self {
        Self {
            epoch: Instant::now(),
            progress_us: AtomicU64::new(0),
            stopped: AtomicBool::new(false),
            failed: AtomicBool::new(false),
            reason: OnceLock::new(),
            blocks: AtomicU64::new(0),
            samples: AtomicU64::new(0),
            dropped: AtomicU64::new(0),
            errors: AtomicU64::new(0),
            peak: AtomicU16::new(0),
        }
    }
    fn elapsed(&self, now: Instant) -> u64 {
        now.saturating_duration_since(self.epoch)
            .as_micros()
            .min(u128::from(u64::MAX)) as u64
    }
    fn progress(&self, now: Instant) {
        self.progress_us
            .fetch_max(self.elapsed(now), Ordering::Release);
    }
    fn watchdog(&self, now: Instant) {
        if self.inactive() {
            return;
        }
        if self
            .elapsed(now)
            .saturating_sub(self.progress_us.load(Ordering::Acquire))
            >= IDLE.as_micros() as u64
        {
            self.fail("pilote audio sans échantillons");
        }
    }
    fn stop(&self) {
        self.stopped.store(true, Ordering::Release);
    }
    fn inactive(&self) -> bool {
        self.stopped.load(Ordering::Acquire) || self.failed.load(Ordering::Acquire)
    }
    fn fail(&self, why: &'static str) {
        if !self.failed.swap(true, Ordering::AcqRel) {
            add(&self.errors, 1);
            let _ = self.reason.set(why);
        }
    }
    fn loss(&self, why: &'static str) {
        add(&self.dropped, 1);
        self.fail(why);
    }
    fn check(&self) -> io::Result<()> {
        if self.inactive() {
            return Err(io::Error::new(
                io::ErrorKind::BrokenPipe,
                self.reason.get().copied().unwrap_or("entrée LTC fermée"),
            ));
        }
        Ok(())
    }
    fn stats(&self) -> Stats {
        Stats {
            blocks: self.blocks.load(Ordering::Relaxed),
            samples: self.samples.load(Ordering::Relaxed),
            dropped: self.dropped.load(Ordering::Relaxed),
            errors: self.errors.load(Ordering::Relaxed),
            peak: self.peak.load(Ordering::Relaxed),
        }
    }
}

/// A single producer, for the capture worker or an isolated memory test.
pub struct Feeder {
    format: Format,
    state: Arc<State>,
    tx: mpsc::SyncSender<Block>,
    last: Cell<Option<Instant>>,
    next: Cell<u64>,
}

impl Feeder {
    /// Input is interleaved signed 16-bit PCM. Timestamps are local receipt
    /// instants and may be synthetic on a memory stream.
    pub fn push(&self, at: Instant, interleaved: &[i16]) -> io::Result<()> {
        self.state.check()?;
        let stride = self.format.stride();
        if interleaved.is_empty()
            || interleaved.len() > FRAMES * stride
            || interleaved.len() % stride != 0
        {
            self.state.loss("bloc PCM incomplet ou trop long");
            return self.state.check();
        }
        if self
            .last
            .get()
            .is_some_and(|last| at < last || at.duration_since(last) >= MAX_AGE)
        {
            self.state.loss("discontinuité des dates PCM");
            return self.state.check();
        }
        let len = interleaved.len() / stride;
        let Some(next) = self.next.get().checked_add(len as u64) else {
            self.state.loss("compteur PCM épuisé");
            return self.state.check();
        };
        let mut block = Block {
            at,
            first: self.next.get(),
            samples: [128; FRAMES],
            len,
        };
        let mut peak = 0;
        let channel = usize::from(self.format.channel - 1);
        for (dest, frame) in block
            .samples
            .iter_mut()
            .zip(interleaved.chunks_exact(stride))
        {
            let value = frame[channel];
            peak = peak.max(value.unsigned_abs());
            *dest = value.to_le_bytes()[1] ^ 0x80;
        }
        match self.tx.try_send(block) {
            Ok(()) => {
                self.last.set(Some(at));
                self.next.set(next);
                self.state.progress(at);
                add(&self.state.blocks, 1);
                add(&self.state.samples, len as u64);
                self.state.peak.store(peak, Ordering::Relaxed);
            }
            Err(mpsc::TrySendError::Full(_)) => self.state.loss("file de capture LTC saturée"),
            Err(mpsc::TrySendError::Disconnected(_)) => self.state.loss("réception LTC fermée"),
        }
        self.state.check()
    }

    pub fn interrupt(&self) {
        if !self.state.inactive() {
            self.state.loss("capture LTC interrompue");
        }
    }
}
impl Drop for Feeder {
    fn drop(&mut self) {
        if !self.state.inactive() {
            self.state.fail("entrée LTC déconnectée");
        }
    }
}

pub struct Stream {
    state: Arc<State>,
    rx: mpsc::Receiver<Block>,
    worker: Option<worker::Worker>,
    next: u64,
}

impl Stream {
    pub fn memory(channels: u8, channel: u8) -> io::Result<(Stream, Feeder)> {
        let format = Format::new(channels, channel)?;
        let state = Arc::new(State::new());
        let (tx, rx) = mpsc::sync_channel(CAPACITY);
        let sender = Feeder {
            format,
            state: state.clone(),
            tx,
            last: Cell::new(None),
            next: Cell::new(0),
        };
        Ok((
            Self {
                state,
                rx,
                worker: None,
                next: 0,
            },
            sender,
        ))
    }

    /// Only the editor calls this, for an ID selected in its latest inventory.
    pub fn open(id: &str, channels: u8, channel: u8) -> io::Result<Self> {
        if !valid_id(id) {
            return Err(invalid("clé audio incorrecte"));
        }
        let (mut stream, feeder) = Self::memory(channels, channel)?;
        let permit = worker::reserve()?;
        let key = id.to_owned();
        stream.worker = Some(worker::Worker::open(feeder, permit, move |state| {
            if !inventory(platform::list()?)?.iter().any(|d| d.id == key) {
                return Err(invalid("entrée audio absente ou périmée"));
            }
            state.check()?;
            platform::open(&key, channels, state)
        })?);
        Ok(stream)
    }

    pub fn check(&self) -> io::Result<()> {
        if self.worker.is_some() {
            self.state.watchdog(Instant::now());
        }
        self.state.check()
    }

    pub fn try_recv(&mut self) -> io::Result<Option<Block>> {
        self.check()?;
        let block = match self.rx.try_recv() {
            Ok(block) => block,
            Err(mpsc::TryRecvError::Empty) => return Ok(None),
            Err(mpsc::TryRecvError::Disconnected) => {
                self.state.fail("entrée LTC déconnectée");
                return self.state.check().map(|_| None);
            }
        };
        if block.first != self.next {
            self.state.loss("bloc PCM manquant");
        } else if self.worker.is_some() && block.at.elapsed() >= MAX_AGE {
            self.state.loss("bloc LTC périmé");
        }
        self.state.check()?;
        self.next += block.len as u64;
        Ok(Some(block))
    }

    pub fn stats(&self) -> Stats {
        self.state.stats()
    }

    /// Invalidate pending blocks immediately. No driver call or wait.
    /// Stats and the explicit worker close remain available to the editor.
    pub fn cancel(&self) {
        self.state.stop();
    }

    /// Closing is an editor operation. Drop requests stop without waiting.
    pub fn close(mut self) -> io::Result<()> {
        let status = if self.state.failed.load(Ordering::Acquire) {
            self.state.check()
        } else {
            Ok(())
        };
        self.cancel();
        if let Some(worker) = self.worker.take() {
            worker.close()?;
        }
        status
    }
}
impl Drop for Stream {
    fn drop(&mut self) {
        self.state.stop();
    }
}
