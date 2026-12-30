//! Explicit MIDI 1.0 input and output ports. No enumeration on startup or
//! automatic routing. Use one midi_stream::Stream per input and invalidate
//! its held controls and partial messages on any receive error.
#![deny(unsafe_op_in_unsafe_fn)]

use std::{
    io,
    sync::{
        atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering},
        mpsc, Arc, OnceLock,
    },
    time::{Duration, Instant},
};
use worker::{Pending, Playback, Worker};

#[cfg(any(windows, target_os = "macos", test))]
mod callback;
#[cfg(any(target_os = "linux", all(test, unix)))]
mod linux;
#[cfg(all(target_os = "macos", any(test, feature = "mtc-lab")))]
#[path = "cadence/mach.rs"]
mod mach;
#[cfg(target_os = "macos")]
mod macos;
mod mtc;
#[cfg(feature = "mtc-lab")]
pub mod mtc_probe;
#[cfg(all(target_os = "macos", any(test, feature = "mtc-lab")))]
#[path = "cadence/mach_trial.rs"]
mod trial;
#[cfg(any(windows, test))]
mod windows;
mod worker;
pub use mtc::{DriverIncident, DriverIssue, MtcFence, MtcLease};

#[cfg(target_os = "linux")]
use linux as platform;
#[cfg(target_os = "macos")]
use macos as platform;
#[cfg(windows)]
use windows as platform;
#[cfg(not(any(windows, target_os = "linux", target_os = "macos")))]
mod platform {
    use super::*;
    pub(super) fn list() -> io::Result<Vec<Endpoint>> {
        Err(unavailable())
    }
    fn unavailable() -> io::Error {
        io::Error::new(
            io::ErrorKind::Unsupported,
            "MIDI indisponible sur ce système",
        )
    }
    pub(super) struct Capture;
    pub(super) struct OutputPort;
    impl Capture {
        pub(super) fn open(_: &str, _: Feeder) -> io::Result<Self> {
            Err(unavailable())
        }
    }
    impl worker::Driver for Capture {
        fn step(&mut self) -> io::Result<bool> {
            Err(unavailable())
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }
    impl OutputPort {
        pub(super) fn open(_: &str) -> io::Result<Self> {
            Err(unavailable())
        }
    }
    impl worker::Sender for OutputPort {
        fn write(&mut self, _: &[u8]) -> io::Result<()> {
            Err(unavailable())
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }
}

pub const CAPACITY: usize = 256;
pub const MAX_PACKET: usize = 256;
pub const MAX_ENDPOINTS: usize = 256;
const CUE_DRAINING: &str = "retrait de cue MIDI en cours, attendre puis réessayer";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Endpoint {
    pub id: String,
    pub name: String,
    pub input: bool,
    pub output: bool,
}

fn invalid() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidInput,
        "port ou message MIDI incorrect",
    )
}

fn identifier(id: &str) -> io::Result<String> {
    if !(1..=256).contains(&id.len()) || !id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
    {
        return Err(invalid());
    }
    Ok(id.to_owned())
}

fn name(s: &str) -> String {
    s.chars()
        .filter(|c| !c.is_control() && !matches!(c, '\u{2028}' | '\u{2029}'))
        .take(256)
        .collect()
}

/// Explicit discovery only. A name is for display, never a selection key.
pub fn list() -> io::Result<Vec<Endpoint>> {
    checked_list(platform::list()?)
}

fn checked_list(mut endpoints: Vec<Endpoint>) -> io::Result<Vec<Endpoint>> {
    if endpoints.len() > MAX_ENDPOINTS {
        return Err(io::Error::other("trop de ports MIDI"));
    }
    endpoints.sort_by(|a, b| a.id.cmp(&b.id));
    if endpoints.windows(2).any(|p| p[0].id == p[1].id) {
        return Err(io::Error::other("identifiants MIDI ambigus"));
    }
    for endpoint in &mut endpoints {
        if !(endpoint.input || endpoint.output) {
            return Err(invalid());
        }
        identifier(&endpoint.id)?;
        endpoint.name = name(&endpoint.name);
        if endpoint.name.trim().is_empty() {
            endpoint.name.clone_from(&endpoint.id);
        }
    }
    Ok(endpoints)
}

// A packet and a binding can share the same coarse driver timestamp.
// Snapshot the order at the first local capture, before any deferred queue.
// Replaying another show can advance the counter but never a live binding's floor.
static REMOTE_FENCE: AtomicU64 = AtomicU64::new(0);

pub(crate) fn remote_fence() -> u64 {
    REMOTE_FENCE
        .fetch_update(Ordering::AcqRel, Ordering::Acquire, |n| n.checked_add(1))
        .map_or(u64::MAX, |n| n + 1)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Packet {
    remote: u64,
    pub at: Instant,
    data: [u8; MAX_PACKET],
    len: usize,
}

impl Packet {
    fn empty(at: Instant) -> Self {
        Self {
            at,
            remote: REMOTE_FENCE.load(Ordering::Acquire),
            data: [0; MAX_PACKET],
            len: 0,
        }
    }
    fn new(at: Instant, bytes: &[u8]) -> Option<Self> {
        if !(1..=MAX_PACKET).contains(&bytes.len()) {
            return None;
        }
        let mut packet = Self::empty(at);
        packet.len = bytes.len();
        packet.data[..bytes.len()].copy_from_slice(bytes);
        Some(packet)
    }
    pub fn remote_stamp(&self) -> u64 {
        self.remote
    }
    pub fn as_bytes(&self) -> &[u8] {
        &self.data[..self.len]
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Stats {
    pub packets: u64,
    pub bytes: u64,
    pub dropped: u64,
    pub errors: u64,
}

#[derive(Default)]
struct State {
    packets: AtomicU64,
    bytes: AtomicU64,
    dropped: AtomicU64,
    errors: AtomicU64,
    failure: AtomicBool,
    failed: OnceLock<&'static str>,
    detail: OnceLock<String>,
    finish: AtomicBool,
    abort: AtomicBool,
    lease: AtomicU64,
    // One reference per ordinary cue group, including a possible paired
    // OFF and any still-queued suffix. No worker/driver handle is retained.
    cue_groups: AtomicUsize,
    mtc_writing: AtomicU64,
    // The sole consumer records manual keys. A cue always pays for its
    // own ON separately. Never transfer these bits to another opening.
    manual: [AtomicU64; 32],
    manual_port: AtomicBool,
}

fn add(counter: &AtomicU64, amount: u64) {
    let _ = counter.fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
        Some(n.saturating_add(amount))
    });
}

impl State {
    fn manual_attempt(&self, bytes: &[u8]) {
        let &[status @ 0x80..=0x9f, note, velocity] = bytes else {
            return;
        };
        let index = usize::from(status & 15) * 128 + usize::from(note);
        let word = &self.manual[index / 64];
        let mask = 1 << (index % 64);
        if status >= 0x90 && velocity != 0 {
            word.fetch_or(mask, Ordering::Relaxed);
        } else {
            // Includes NOTE ON with velocity zero. Do not replay an OFF
            // already attempted, even if its completion was uncertain.
            word.fetch_and(!mask, Ordering::Relaxed);
        }
    }

    fn release_manual(&self, mut write: impl FnMut(&[u8; 3]) -> io::Result<()>) -> io::Result<()> {
        let mut result = Ok(());
        for (index, word) in self.manual.iter().enumerate() {
            let mut held = word.swap(0, Ordering::Relaxed);
            while held != 0 {
                let channel = (index / 2) as u8;
                let key = ((index % 2) * 64) as u8 + held.trailing_zeros() as u8;
                held &= held - 1;
                let sent = write(&[0x80 | channel, key, 0]);
                if let Err(error) = &sent {
                    self.discard();
                    self.driver_failure(error);
                } else {
                    self.count(3);
                }
                // Keep the first failure, still attempt the other keys.
                result = result.and(sent);
            }
        }
        result
    }

    fn count(&self, len: usize) {
        add(&self.bytes, len as u64);
        add(&self.packets, 1);
    }

    fn stats(&self) -> Stats {
        Stats {
            packets: self.packets.load(Ordering::Relaxed),
            bytes: self.bytes.load(Ordering::Relaxed),
            dropped: self.dropped.load(Ordering::Relaxed),
            errors: self.errors.load(Ordering::Relaxed),
        }
    }

    fn discard(&self) {
        self.discard_many(1);
    }

    fn discard_many(&self, n: usize) {
        add(&self.dropped, n as u64);
    }

    // Paired with the final check in mtc::Writing::enter. The withdrawer
    // must not see idle while the writer still sees a live ticket.
    fn revoke(&self, ticket: u64) -> bool {
        self.lease
            .compare_exchange(ticket, 0, Ordering::SeqCst, Ordering::SeqCst)
            .is_ok()
    }

    fn has_cues(&self) -> bool {
        self.cue_groups.load(Ordering::SeqCst) != 0
    }

    fn retiring_cues(&self) -> bool {
        (self.lease.load(Ordering::SeqCst) == 0 || self.stopping()) && self.has_cues()
    }

    fn clock_loss(&self, ticket: u64) {
        self.discard();
        // Only an active clock can report a loss. A revoked order that
        // lingered in the queue must never poison a replacement ticket.
        if ticket != 0 && self.revoke(ticket) {
            add(&self.errors, 1);
        }
    }

    fn fail(&self, why: &'static str) {
        // Only the first producer initializes the detail. A concurrent
        // callback need not wait for a OnceLock initializer.
        if !self.failure.swap(true, Ordering::AcqRel) {
            let _ = self.failed.set(why);
            add(&self.errors, 1);
        }
    }

    fn loss(&self, why: &'static str) {
        self.discard();
        self.fail(why);
    }

    fn driver_failure(&self, err: &io::Error) {
        if !self.failure.load(Ordering::Acquire) {
            let _ = self.detail.set(err.to_string());
            self.fail("erreur du pilote MIDI");
        }
    }

    fn check(&self) -> io::Result<()> {
        if self.failure.load(Ordering::Acquire) {
            let why = self.failed.get().copied().unwrap_or("erreur MIDI");
            return Err(io::Error::new(
                io::ErrorKind::BrokenPipe,
                self.detail.get().cloned().unwrap_or_else(|| why.to_owned()),
            ));
        }
        Ok(())
    }

    fn abort(&self) {
        self.abort.store(true, Ordering::Release);
    }
    fn finish(&self) {
        self.finish.store(true, Ordering::Release);
    }
    fn aborted(&self) -> bool {
        self.abort.load(Ordering::Acquire)
    }
    fn finishing(&self) -> bool {
        self.finish.load(Ordering::Acquire)
    }
    fn stopping(&self) -> bool {
        self.aborted() || self.finishing() || self.failure.load(Ordering::Acquire)
    }
}

/// Producer for an isolated input. Dropping this end simulates disconnection.
pub struct Feeder {
    tx: mpsc::SyncSender<Packet>,
    state: Arc<State>,
}

impl Feeder {
    pub fn push(&self, at: Instant, bytes: &[u8]) -> io::Result<()> {
        let Some(packet) = Packet::new(at, bytes) else {
            self.state.loss("taille du paquet MIDI incorrecte");
            return Err(invalid());
        };
        self.forward(packet)
    }

    fn forward(&self, packet: Packet) -> io::Result<()> {
        self.state.check()?;
        let len = packet.len;
        match self.tx.try_send(packet) {
            Ok(()) => self.state.count(len),
            Err(mpsc::TrySendError::Full(_)) => self.state.loss("file d’entrée MIDI saturée"),
            Err(mpsc::TrySendError::Disconnected(_)) => self.state.loss("entrée MIDI fermée"),
        }
        self.state.check()
    }
}

pub struct Input {
    worker: Option<Worker>,
    state: Arc<State>,
    rx: mpsc::Receiver<Packet>,
    last: Option<Instant>,
}

impl Input {
    pub fn memory() -> (Self, Feeder) {
        let (tx, rx) = mpsc::sync_channel(CAPACITY);
        let state = Arc::default();
        let producer = Feeder {
            tx,
            state: Arc::clone(&state),
        };
        (
            Self {
                worker: None,
                state,
                rx,
                last: None,
            },
            producer,
        )
    }

    pub fn open(id: &str) -> io::Result<Self> {
        let id = identifier(id)?;
        worker::check_input_key(&id)?;
        let (mut input, producer) = Self::memory();
        input.worker = Some(Worker::open(input.state.clone(), move || {
            platform::Capture::open(&id, producer)
        })?);
        Ok(input)
    }

    /// A loss is terminal for this handle. Do not reuse a decoder after
    /// reconnecting. A read boundary by itself has no MIDI meaning.
    pub fn try_recv(&mut self) -> io::Result<Option<Packet>> {
        if let Some(worker) = &self.worker {
            worker.check()?;
        }
        self.state.check()?;
        match self.rx.try_recv() {
            Ok(packet) => {
                if self.worker.is_some()
                    && packet.at.elapsed() >= std::time::Duration::from_millis(250)
                {
                    self.state.loss("paquet MIDI périmé");
                } else if self.last.is_some_and(|last| packet.at < last) {
                    self.state.loss("date d’entrée MIDI régressive");
                }
                self.state.check()?;
                self.last = Some(packet.at);
                Ok(Some(packet))
            }
            Err(mpsc::TryRecvError::Empty) => Ok(None),
            Err(mpsc::TryRecvError::Disconnected) => {
                self.state.fail("entrée MIDI déconnectée");
                self.state.check().map(|()| None)
            }
        }
    }

    pub fn stats(&self) -> Stats {
        self.state.stats()
    }

    pub fn close(mut self) -> io::Result<()> {
        if let Some(worker) = self.worker.take() {
            worker.close()?;
        }
        self.state.check()
    }
}

fn short_len(status: u8) -> Option<usize> {
    match status {
        0x80..=0xbf | 0xe0..=0xef | 0xf2 => Some(3),
        0xc0..=0xdf | 0xf1 | 0xf3 => Some(2),
        0xf6 | 0xf8 | 0xfa..=0xfc | 0xfe | 0xff => Some(1),
        _ => None,
    }
}

fn valid_short(bytes: &[u8]) -> bool {
    matches!(bytes, [status, data @ ..] if short_len(*status) == Some(bytes.len()) && data.iter().all(|b| *b < 128))
}

/// A cue occupies one place in the same bounded queue as a manual send.
pub const MAX_CUE_MESSAGES: usize = 16;

/// The third byte of a Program Change must be zero padding. A note trigger
/// occupies two *adjacent* entries so no unpaired note can enter the queue.
pub fn valid_cue_group(mut messages: &[[u8; 3]]) -> bool {
    if !(1..=MAX_CUE_MESSAGES).contains(&messages.len()) {
        return false;
    }
    while let Some((first, rest)) = messages.split_first() {
        messages = match *first {
            [0xb0..=0xbf, 0..=119, 0..=127] | [0xc0..=0xcf, 0..=127, 0] => rest,
            [on @ 0x90..=0x9f, note @ 0..=127, 1..=127]
                if rest.first() == Some(&[on - 0x10, note, 0]) =>
            {
                &rest[1..]
            }
            _ => return false,
        };
    }
    true
}

enum Outbox {
    Memory(mpsc::SyncSender<Vec<u8>>),
    Native(mpsc::SyncSender<Pending>, worker::Pulse),
}

struct Queue {
    destination: Outbox,
    state: Arc<State>,
}

impl Queue {
    fn ready(&self) -> bool {
        if let Outbox::Native(_, pulse) = &self.destination {
            pulse.check(&self.state);
        }
        !self.state.stopping()
    }

    fn active(&self, ticket: u64) -> bool {
        self.state.lease.load(Ordering::Acquire) == ticket && self.ready()
    }

    fn admit(&self, order: Pending) -> Result<(), &'static str> {
        self.admit_at(order, Instant::now)
    }

    fn admit_at(
        &self,
        mut order: Pending,
        now: impl FnOnce() -> Instant,
    ) -> Result<(), &'static str> {
        let count = order.len;
        let ticket = order.ticket;
        let clock = order.is_clock();
        if ticket != 0 && !self.active(ticket) {
            return Err("bail MIDI révoqué");
        }
        if ticket != 0 && !clock && !order.is_location() {
            order.protect_cue(&self.state)?;
        }
        // If a nonblocking enqueue fails, retain the order until the port
        // verdict has been committed, including the last cancellation check.
        let rejected;
        let draining = ticket == 0 && self.state.retiring_cues();
        let full = match &self.destination {
            Outbox::Memory(tx) => {
                // The isolated wire observes one atomic group as a byte stream.
                // Only this in-memory adapter constructs a Vec.
                let mut wire = Vec::with_capacity(count * 3);
                for i in 0..count {
                    wire.extend_from_slice(order.message(i));
                }
                if clock {
                    order.check_clock(&self.state, now())?;
                } else if order.is_location() && order.expired(now()) {
                    self.state.clock_loss(ticket);
                    order.acknowledge(Err(io::ErrorKind::TimedOut));
                    return Ok(());
                }
                if ticket != 0 && !self.active(ticket) {
                    return Err("bail MIDI révoqué");
                }
                let _writing = if order.is_location() || (clock && wire[0] == 0xf1) {
                    Some(mtc::Writing::enter(&self.state, ticket)?)
                } else {
                    None
                };
                match tx.try_send(wire) {
                    Ok(()) => {
                        if ticket == 0 {
                            self.state.manual_attempt(order.message(0));
                        }
                        for i in 0..count {
                            self.state.count(order.message(i).len());
                        }
                        order.acknowledge(Ok(()));
                        return Ok(());
                    }
                    Err(e) => matches!(e, mpsc::TrySendError::Full(_)),
                }
            }
            Outbox::Native(tx, pulse) => {
                if clock {
                    order.check_clock(&self.state, now())?;
                }
                if ticket != 0 && !self.active(ticket) {
                    return Err("bail MIDI révoqué");
                }
                if ticket == 0 && matches!(order.message(0), [0x90..=0x9f, _, 1..=127]) {
                    // Set before publication. A closing worker can still
                    // be finishing a note even after its editor is gone.
                    self.state.manual_port.store(true, Ordering::Release);
                }
                match tx.try_send(order) {
                    Ok(()) => {
                        pulse.wake();
                        return Ok(());
                    }
                    Err(error) => {
                        rejected = error;
                        matches!(rejected, mpsc::TrySendError::Full(_))
                    }
                }
            }
        };
        if full && clock {
            self.state.clock_loss(ticket);
            return Err("file d’horloge MIDI saturée");
        }
        self.state.discard_many(count);
        if full && ticket == 0 && (draining || self.state.retiring_cues()) {
            return Err(CUE_DRAINING);
        }
        if ticket != 0 && !self.active(ticket) {
            return Err("bail MIDI révoqué");
        }
        let reason = if full {
            "file de sortie MIDI saturée"
        } else {
            "sortie MIDI déconnectée"
        };
        self.state.fail(reason);
        Err(reason)
    }
}

/// A revocable capability for a single output opening. Clones share one
/// ticket. Neither the worker, its driver, nor the channel is kept alive.
#[derive(Clone)]
pub struct Lease(Arc<Grant>);

struct Grant {
    queue: std::sync::Weak<Queue>,
    ticket: u64,
}

impl Grant {
    fn revoke(&self) {
        if let Some(queue) = self.queue.upgrade() {
            queue.state.revoke(self.ticket);
        }
    }
}

impl Drop for Grant {
    fn drop(&mut self) {
        self.revoke();
    }
}

impl Lease {
    /// Distinguishes successive grants on this output opening, even when
    /// a cue plan is recreated byte for byte. Pair it with the generation.
    /// The sequence number alone grants no ability to send messages.
    pub fn serial(&self) -> u64 {
        self.0.ticket
    }

    /// This is a snapshot. Admission and playback recheck the same ticket.
    pub fn valid(&self) -> bool {
        self.0
            .queue
            .upgrade()
            .is_some_and(|q| q.active(self.0.ticket))
    }

    /// Invalidate every clone and cancel outstanding groups. Idempotent.
    pub fn revoke(&self) {
        self.0.revoke();
    }

    /// Immediate admission only. No I/O or waiting for queue space. Use
    /// the instant the cue fired, never a future scheduling deadline.
    pub fn send(&self, at: Instant, messages: &[[u8; 3]]) -> Result<(), &'static str> {
        let queue = self.0.queue.upgrade().ok_or("sortie MIDI fermée")?;
        if !queue.active(self.0.ticket) {
            return Err("bail MIDI révoqué");
        }
        if !valid_cue_group(messages) {
            add(&queue.state.errors, 1);
            return Err("groupe MIDI de cue incorrect");
        }
        let order = Pending::group(at, self.0.ticket, messages);
        if order.expired(Instant::now()) {
            queue.state.discard_many(messages.len());
            return Err("date de cue MIDI périmée ou future");
        }
        queue.admit(order)
    }
}

/// Exclusive authority for one-byte MIDI Timing Clock messages only.
/// Cloning preserves the shared, revocable ticket and never owns a driver.
#[derive(Clone)]
pub struct ClockLease {
    lease: Lease,
}

impl ClockLease {
    pub fn valid(&self) -> bool {
        self.lease.valid()
    }

    pub fn revoke(&self) {
        self.lease.revoke();
    }

    /// Admit one F8 immediately. The caller supplies its due instant and
    /// half-period, at most 42 ms. The deadline is exclusive. A future or
    /// late pulse invalidates this ticket instead of queuing a catch-up.
    pub fn pulse(&self, due: Instant, allowed_age: Duration) -> Result<(), &'static str> {
        let grant = &self.lease.0;
        let queue = grant.queue.upgrade().ok_or("sortie MIDI fermée")?;
        queue.admit(Pending::clock(due, grant.ticket, allowed_age))
    }
}

pub struct Output {
    queue: Arc<Queue>,
    worker: Option<Worker>,
    next_lease: AtomicU64,
    // Compared with the active ticket. Never cleared by an old clone.
    clock_ticket: AtomicU64,
    mtc_ticket: AtomicU64,
}

impl Output {
    fn new(state: Arc<State>, destination: Outbox, worker: Option<Worker>) -> Self {
        Self {
            queue: Arc::new(Queue { destination, state }),
            worker,
            next_lease: AtomicU64::new(0),
            clock_ticket: AtomicU64::new(0),
            mtc_ticket: AtomicU64::new(0),
        }
    }

    /// A synchronous in-memory wire. Each Vec contains either one manual
    /// message or one admitted cue group, without Program Change padding.
    pub fn memory() -> (Self, mpsc::Receiver<Vec<u8>>) {
        let (tx, rx) = mpsc::sync_channel(CAPACITY);
        (Self::new(Arc::default(), Outbox::Memory(tx), None), rx)
    }

    pub fn open(id: &str) -> io::Result<Self> {
        let id = identifier(id)?;
        Self::with_id(Some(id.clone()), move || platform::OutputPort::open(&id))
    }

    #[cfg(test)]
    fn with_driver<T: worker::Sender>(
        open: impl FnOnce() -> io::Result<T> + Send + 'static,
    ) -> io::Result<Self> {
        Self::with_id(None, open)
    }

    fn with_id<T: worker::Sender>(
        id: Option<String>,
        open: impl FnOnce() -> io::Result<T> + Send + 'static,
    ) -> io::Result<Self> {
        let (tx, rx) = mpsc::sync_channel(CAPACITY);
        let state = Arc::<State>::default();
        let local = state.clone();
        let worker = Worker::open_with_id(state.clone(), id, move || {
            Ok(Playback {
                port: open()?,
                rx,
                state: local,
            })
        })?;
        Ok(Self::new(
            state,
            Outbox::Native(tx, worker.pulse()),
            Some(worker),
        ))
    }

    pub fn check(&self) -> io::Result<()> {
        if let Some(worker) = &self.worker {
            worker.check()?;
        }
        self.queue.state.check()
    }

    /// Only the editor grants a ticket. Reissuing after revocation never
    /// reuses the old number, even if old clones survive indefinitely.
    pub fn lease(&self) -> Result<Lease, &'static str> {
        if !self.queue.ready() {
            return Err("sortie MIDI en défaut");
        }
        if self.queue.state.mtc_writing.load(Ordering::SeqCst) != 0 {
            return Err("écriture MTC encore engagée");
        }
        self.check_cue_retirement()?;
        let old = self
            .next_lease
            .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |v| v.checked_add(1))
            .map_err(|_| "baux MIDI épuisés")?;
        let ticket = old + 1;
        self.queue
            .state
            .lease
            .compare_exchange(0, ticket, Ordering::SeqCst, Ordering::SeqCst)
            .map_err(|_| "sortie MIDI déjà réservée")?;
        let lease = Lease(Arc::new(Grant {
            queue: Arc::downgrade(&self.queue),
            ticket,
        }));
        // A writer may have committed just before the old lease was
        // withdrawn, between the first check and the exchange above.
        if self.queue.state.mtc_writing.load(Ordering::SeqCst) != 0 {
            return Err("écriture MTC encore engagée");
        }
        // An old producer may have published its group between our first
        // check and the ticket exchange. The temporary grant drops on error.
        if self.queue.state.has_cues() {
            return Err(CUE_DRAINING);
        }
        if !lease.valid() {
            return Err("sortie MIDI en défaut");
        }
        Ok(lease)
    }

    /// Uses the same exclusive grant as a cue plan. The editor owns this
    /// Output, so a mutable manual send cannot overlap ticket creation.
    pub fn clock_lease(&self) -> Result<ClockLease, &'static str> {
        let lease = self.lease()?;
        self.clock_ticket.store(lease.0.ticket, Ordering::Release);
        Ok(ClockLease { lease })
    }

    pub fn clock_leased(&self) -> bool {
        let ticket = self.queue.state.lease.load(Ordering::Acquire);
        ticket != 0 && ticket == self.clock_ticket.load(Ordering::Acquire) && self.queue.ready()
    }

    pub fn leased(&self) -> bool {
        // Read the lease first. A writer could otherwise commit and be
        // revoked between the two reads, making a busy port look idle.
        (self.queue.state.lease.load(Ordering::SeqCst) != 0 && self.queue.ready())
            || self.queue.state.mtc_writing.load(Ordering::SeqCst) != 0
            || self.queue.state.has_cues()
    }

    /// A revoked plan has no authority, but the worker may still owe an OFF
    /// or be discarding a backlog. An idle port is reusable without a reset.
    pub fn check_cue_retirement(&self) -> Result<(), &'static str> {
        if self.queue.state.retiring_cues() {
            return Err(CUE_DRAINING);
        }
        Ok(())
    }

    /// Immediately withdraw the current cue plan before an operator stop
    /// waits for the renderer. Keep this port open and leave dedicated time
    /// transports to their own stop handshake. Only the owner issues tickets.
    pub fn revoke_cues(&mut self) {
        let ticket = self.queue.state.lease.load(Ordering::Acquire);
        self.revoke_cue_plan(ticket);
    }

    /// Revoke only the selected cue grant. State::revoke performs the
    /// compare-and-exchange. A later grant can never match this serial.
    pub fn revoke_cue_plan(&mut self, ticket: u64) {
        if ticket != 0
            && ticket != self.clock_ticket.load(Ordering::Acquire)
            && ticket != self.mtc_ticket.load(Ordering::Acquire)
        {
            self.queue.state.revoke(ticket);
        }
    }

    /// Queues exactly one complete short MIDI 1.0 message. The caller checks
    /// asynchronous failures separately. No output is generated on open.
    pub fn send(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.check()?;
        if self.clock_leased() || self.mtc_leased() {
            return Err(io::Error::new(
                io::ErrorKind::WouldBlock,
                "sortie réservée à l’horloge MIDI",
            ));
        }
        if !valid_short(bytes) {
            add(&self.queue.state.errors, 1);
            return Err(invalid());
        }
        if let Err(reason) = self.queue.admit(Pending::single(Instant::now(), bytes)) {
            self.queue.state.check()?;
            return Err(io::Error::new(io::ErrorKind::WouldBlock, reason));
        }
        Ok(())
    }

    pub fn stats(&self) -> Stats {
        self.queue.state.stats()
    }

    fn release_memory(&self) -> io::Result<()> {
        if let Outbox::Memory(tx) = &self.queue.destination {
            self.queue.state.release_manual(|off| {
                tx.try_send(off.to_vec()).map_err(|err| match err {
                    mpsc::TrySendError::Full(_) => io::ErrorKind::WouldBlock.into(),
                    mpsc::TrySendError::Disconnected(_) => io::ErrorKind::BrokenPipe.into(),
                })
            })?;
        }
        Ok(())
    }

    /// Flush unleased messages for at most 500 ms. Revoke every cue first.
    /// Dropping the output instead cancels all queued orders immediately.
    pub fn close(mut self) -> io::Result<()> {
        self.queue.state.lease.store(0, Ordering::SeqCst);
        if let Some(worker) = self.worker.take() {
            worker.close()?;
        }
        self.release_memory()?;
        self.queue.state.check()
    }
}

impl Drop for Output {
    fn drop(&mut self) {
        // An overlapping nonblocking send may transiently hold a Queue.
        // Invalidate it before dropping any channel or worker handles.
        self.queue.state.lease.store(0, Ordering::SeqCst);
        self.queue.state.abort();
        let _ = self.release_memory();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    fn endpoint(id: &str, label: &str) -> Endpoint {
        Endpoint {
            id: id.to_owned(),
            name: label.to_owned(),
            input: true,
            output: false,
        }
    }

    #[test]
    fn discovery_allows_unicode_but_requires_unique_bounded_keys() {
        let item = endpoint("a-1", "Entrée\n\tà gauche 🎚");
        let list = checked_list(vec![endpoint("b-2", "\r\n"), item.clone()]).unwrap();
        assert_eq!(list[0].name, "Entréeà gauche 🎚");
        assert_eq!(list[1].name, "b-2");
        assert!(checked_list(vec![item.clone(), item]).is_err());
        for id in ["", "/", "dev/midi", "core-in-１", "abc d", &"a".repeat(257)] {
            assert!(checked_list(vec![endpoint(id, "x")]).is_err());
        }
        let too_many = (0..=MAX_ENDPOINTS)
            .map(|n| endpoint(&format!("k-{n}"), ""))
            .collect();
        assert!(checked_list(too_many).is_err());
        let mut missing = endpoint("a", "a");
        missing.input = false;
        assert!(checked_list(vec![missing]).is_err());
    }

    #[test]
    fn delayed_native_input_is_discarded_before_it_can_fire_a_cue() {
        struct Idle;
        impl worker::Driver for Idle {
            fn step(&mut self) -> io::Result<bool> {
                Ok(false)
            }
            fn close(self) -> io::Result<()> {
                Ok(())
            }
        }
        let (mut input, producer) = Input::memory();
        input.worker = Some(Worker::open(input.state.clone(), || Ok(Idle)).unwrap());
        producer
            .push(
                Instant::now() - Duration::from_millis(250),
                &[0x90, 60, 127],
            )
            .unwrap();
        assert!(input.try_recv().is_err());
        assert_eq!(input.stats().dropped, 1);
        assert!(input.close().is_err());
    }

    #[test]
    fn exhausted_tickets_never_wrap_or_alias_a_previous_owner() {
        let (mut output, wire) = Output::memory();
        output.next_lease.store(u64::MAX - 1, Ordering::Relaxed);
        let lease = output.lease().unwrap();
        assert_eq!(lease.0.ticket, u64::MAX);
        lease.revoke();
        assert!(output.lease().is_err());
        assert!(!lease.valid());
        assert!(!output.leased());
        output.send(&[0xf8]).unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf8]);
    }

    #[test]
    fn clock_tickets_are_exclusive_without_changing_manual_or_cue_messages() {
        fn transferable<T: Clone + Send + Sync>() {}
        transferable::<ClockLease>();
        let (mut output, wire) = Output::memory();
        let cue = output.lease().unwrap();
        assert!(output.clock_lease().is_err());
        assert!(!output.clock_leased());
        output.send(&[0xf8]).unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf8]);
        assert!(!valid_cue_group(&[[0xf8, 0, 0]]));
        cue.revoke();
        let clock = output.clock_lease().unwrap();
        assert!(output.clock_leased() && output.leased());
        assert!(output.lease().is_err() && output.clock_lease().is_err());
        let copy = clock.clone();
        drop(clock);
        for command in [&[0xf8][..], &[0xb0, 1, 2], &[0xc0, 1], &[0xfc]] {
            assert_eq!(
                output.send(command).unwrap_err().kind(),
                io::ErrorKind::WouldBlock
            );
        }
        assert!(copy.valid() && output.clock_leased());
        assert!(wire.try_recv().is_err());
        copy.pulse(Instant::now(), Duration::from_millis(42))
            .unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf8]);
        assert_eq!(
            output.stats(),
            Stats {
                packets: 2,
                bytes: 2,
                ..Stats::default()
            }
        );
        copy.revoke();
        assert!(!copy.valid() && !output.leased() && !output.clock_leased());
        let new = output.lease().unwrap();
        copy.revoke();
        assert!(copy.pulse(Instant::now(), Duration::ZERO).is_err());
        assert!(new.valid() && !output.clock_leased());
        output.send(&[0xf8]).unwrap();
        new.send(Instant::now(), &[[0xc0, 5, 0]]).unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf8]);
        assert_eq!(wire.try_recv().unwrap(), [0xc0, 5]);
        drop(new);
        let last = output.clock_lease().unwrap();
        drop(last);
        assert!(!output.leased());
    }

    #[test]
    fn clock_admission_uses_the_supplied_deadline_not_the_manual_message_timeout() {
        let due = Instant::now();
        let ns = Duration::from_nanos(1);
        let maximum = Duration::from_millis(42);
        let limit = Duration::from_nanos(4_166_667);
        for (age, now, expected) in [
            (limit, due, true),
            (limit, due + limit - ns, true),
            (limit, due + limit, false),
            (limit, due + limit + ns, false),
            (limit, due - ns, false),
            (maximum, due + maximum - ns, true),
            (maximum, due + maximum, false),
            (maximum + ns, due, false),
            (Duration::ZERO, due, false),
        ] {
            let (output, wire) = Output::memory();
            let lease = output.clock_lease().unwrap();
            let pending = Pending::clock(due, lease.lease.0.ticket, age);
            assert_eq!(output.queue.admit_at(pending, || now).is_ok(), expected);
            assert_eq!(wire.try_recv().ok(), expected.then_some(vec![0xf8]));
            assert_eq!(lease.valid(), expected);
            assert!(output.check().is_ok());
        }
    }

    #[test]
    fn invalid_clock_deadlines_revoke_only_the_corresponding_ticket() {
        let (output, wire) = Output::memory();
        let t = Instant::now();
        let max = Duration::from_millis(42);
        for (i, (due, limit)) in [
            (t - max, max),
            (t + Duration::from_secs(60), max),
            (t, Duration::ZERO),
            (t, max + Duration::from_nanos(1)),
            (t, Duration::MAX),
        ]
        .into_iter()
        .enumerate()
        {
            let clock = output.clock_lease().unwrap();
            let copy = clock.clone();
            assert!(clock.pulse(due, limit).is_err());
            assert!(!clock.valid() && !copy.valid() && !output.leased());
            assert_eq!(output.stats().errors, i as u64 + 1);
            assert_eq!(output.stats().dropped, i as u64 + 1);
            assert!(output.check().is_ok());
            assert!(wire.try_recv().is_err());
            let next = output.clock_lease().unwrap();
            assert!(copy.pulse(due, limit).is_err());
            copy.revoke();
            assert!(next.valid());
            drop(next);
        }
        let last = output.clock_lease().unwrap();
        output.close().unwrap();
        assert!(!last.valid());
        assert!(last.pulse(Instant::now(), max).is_err());
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
    }

    #[test]
    fn clock_saturation_is_recoverable_but_disconnection_is_terminal() {
        let (mut output, wire) = Output::memory();
        for _ in 0..CAPACITY {
            output.send(&[0xb0, 7, 64]).unwrap();
        }
        let limit = Duration::from_millis(42);
        let first = output.clock_lease().unwrap();
        assert!(first.pulse(Instant::now(), limit).is_err());
        assert!(!first.valid());
        assert!(output.check().is_ok());
        assert_eq!(output.stats().dropped, 1);
        assert_eq!(output.stats().errors, 1);
        assert_eq!(wire.try_iter().count(), CAPACITY);
        let second = output.clock_lease().unwrap();
        second.pulse(Instant::now(), limit).unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf8]);
        first.revoke();
        assert!(second.valid());
        drop(wire);
        assert!(second.pulse(Instant::now(), limit).is_err());
        assert!(!second.valid() && output.check().is_err());
        assert!(output.clock_lease().is_err() && output.lease().is_err());
        assert_eq!(output.stats().errors, 2);
        assert_eq!(output.stats().dropped, 2);
    }

    #[test]
    fn concurrent_fault_diagnostics_are_saturating() {
        let state = Arc::<State>::default();
        state.bytes.store(u64::MAX - 1, Ordering::Release);
        state.packets.store(u64::MAX, Ordering::Release);
        state.count(MAX_PACKET);
        std::thread::scope(|scope| {
            for _ in 0..8 {
                let state = &state;
                scope.spawn(move || state.loss("faute concurrente"));
            }
        });
        assert_eq!(state.check().unwrap_err().to_string(), "faute concurrente");
        assert_eq!(
            state.stats(),
            Stats {
                packets: u64::MAX,
                bytes: u64::MAX,
                errors: 1,
                dropped: 8
            }
        );
    }
}
