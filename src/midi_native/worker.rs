//! Driver handles live and die on one worker. The engine never waits on a
//! driver, including when it abandons a connection. Explicit close reports a
//! timeout if a driver fails to return.
use super::{io, mpsc, mtc::Writing, Arc, Instant, State};
use std::{
    collections::BTreeMap,
    sync::{
        atomic::{AtomicU64, Ordering},
        Mutex,
    },
    thread,
    time::Duration,
};

const OPEN: Duration = Duration::from_secs(3);
const CLOSE: Duration = Duration::from_millis(500);
const CHECK: Duration = Duration::from_millis(250);
pub(super) const MAX_AGE: Duration = Duration::from_millis(100);
const MAX_CLOCK_AGE: Duration = Duration::from_millis(42);
const MAX_MTC_AGE: Duration = Duration::from_micros(5209);

pub(super) trait Driver {
    #[cfg(all(any(test, feature = "mtc-lab"), target_os = "macos"))]
    fn mtc_lab_idle(&mut self, _health: Instant) -> Option<Duration> {
        None
    }
    /// true if there may already be more work.
    fn step(&mut self) -> io::Result<bool>;
    fn health(&mut self) -> io::Result<()> {
        Ok(())
    }
    fn close(self) -> io::Result<()>;
    const DRAIN: bool = false;
}

pub(super) trait Sender {
    #[cfg(all(any(test, feature = "mtc-lab"), target_os = "macos"))]
    fn mtc_lab_idle(&mut self, _health: Instant) -> Option<Duration> {
        None
    }
    #[cfg(all(any(test, feature = "mtc-lab"), target_os = "macos"))]
    fn mtc_lab_step(&mut self) -> io::Result<()> {
        Ok(())
    }
    #[cfg(test)]
    fn mtc_log(&mut self) -> Option<&mut mtc_driver_lab::Log> {
        None
    }
    fn write(&mut self, bytes: &[u8]) -> io::Result<()>;
    /// Cue gestures and ordinary manual messages share this guarded path.
    /// A backend that retries after accepting zero bytes must call retry()
    /// before a new attempt. Ok(false) means no byte was accepted. Once a
    /// prefix has been written, only its remaining suffix may be attempted.
    fn write_cue(&mut self, bytes: &[u8], _retry: &mut dyn FnMut() -> bool) -> io::Result<bool> {
        self.write(bytes).map(|()| true)
    }
    /// One call only. Backends whose ordinary send retries after a
    /// transient refusal must use a single nonblocking attempt here.
    fn write_clock(&mut self) -> io::Result<()> {
        self.write(&[0xf8])
    }
    fn write_quarter(&mut self, bytes: &[u8; 2]) -> io::Result<()> {
        self.write(bytes)
    }
    // Time spent preparing a long message counts toward its last possible
    // submission time. A generic short-message driver cannot accept SysEx.
    fn write_locate(&mut self, _: &[u8; 10], _: Instant) -> io::Result<()> {
        Err(io::ErrorKind::Unsupported.into())
    }
    fn health(&mut self) -> io::Result<()> {
        Ok(())
    }
    fn close(self) -> io::Result<()>;
}

struct Location {
    bytes: [u8; 10],
    response: mpsc::SyncSender<Result<(), io::ErrorKind>>,
}

// The group itself owns this guard across try_send, FIFO, delivery, the
// ON/OFF pair and all error/abort paths. Even a disconnected channel drops
// its remaining guards. Arc bounds the count to fewer than usize::MAX.
struct CueGuard(Arc<State>);

impl Drop for CueGuard {
    fn drop(&mut self) {
        self.0.cue_groups.fetch_sub(1, Ordering::SeqCst);
    }
}

pub(super) struct Pending {
    pub(super) segment: Option<Arc<super::mtc::Segment>>,
    at: Instant,
    cue_guard: Option<CueGuard>,
    data: [[u8; 3]; super::MAX_CUE_MESSAGES],
    pub(super) len: usize,
    pub(super) ticket: u64,
    // A manual F8 still uses the ordinary 100 ms policy. Clock and MTC
    // streaming grants carry a shorter expiry interval.
    clock_age: Option<Duration>,
    // Allocated only for explicit editor-side ten-byte location requests.
    location: Option<Box<Location>>,
}

impl Pending {
    pub(super) fn single(at: Instant, bytes: &[u8]) -> Self {
        let mut message = [0; 3];
        message[..bytes.len()].copy_from_slice(bytes);
        Self::group(at, 0, &[message])
    }

    pub(super) fn group(at: Instant, ticket: u64, messages: &[[u8; 3]]) -> Self {
        let mut data = [[0; 3]; super::MAX_CUE_MESSAGES];
        data[..messages.len()].copy_from_slice(messages);
        Self {
            at,
            data,
            cue_guard: None,
            segment: None,
            len: messages.len(),
            ticket,
            clock_age: None,
            location: None,
        }
    }

    pub(super) fn protect_cue(&mut self, state: &Arc<State>) -> Result<(), &'static str> {
        debug_assert!(self.cue_guard.is_none() && self.ticket != 0);
        // Publish before the last ticket read. In the same total order, a
        // successor checks this count again after acquiring its own ticket.
        let scope = CueGuard(state.clone());
        state.cue_groups.fetch_add(1, Ordering::SeqCst);
        self.cue_guard = Some(scope);
        if state.lease.load(Ordering::SeqCst) != self.ticket {
            return Err("bail MIDI révoqué");
        }
        Ok(())
    }

    pub(super) fn clock(at: Instant, ticket: u64, allowed_age: Duration) -> Self {
        let mut order = Self::group(at, ticket, &[[0xf8, 0, 0]]);
        order.clock_age = Some(allowed_age);
        order
    }

    pub(super) fn quarter(at: Instant, ticket: u64, allowed_age: Duration, bytes: [u8; 2]) -> Self {
        let mut order = Self::group(at, ticket, &[[bytes[0], bytes[1], 0]]);
        order.clock_age = Some(allowed_age);
        order
    }

    pub(super) fn locate(
        at: Instant,
        ticket: u64,
        bytes: [u8; 10],
        response: mpsc::SyncSender<Result<(), io::ErrorKind>>,
    ) -> Self {
        let mut order = Self::group(at, ticket, &[[0; 3]]);
        order.location = Some(Box::new(Location { bytes, response }));
        order
    }

    pub(super) fn is_location(&self) -> bool {
        self.location.is_some()
    }

    pub(super) fn acknowledge(&self, result: Result<(), io::ErrorKind>) {
        if let Some(location) = &self.location {
            let _ = location.response.try_send(result);
        }
    }

    pub(super) fn is_clock(&self) -> bool {
        self.clock_age.is_some()
    }

    // Only Playback::deliver calls this. Recording before revocation lets
    // the first observer of a lost lease take the matching witness. An
    // earlier ticket cannot overwrite the next segment's evidence.
    fn record_incident(&self, issue: super::DriverIssue, at: Instant) {
        if let Some(segment) = &self.segment {
            let age_us = (at >= self.at).then(|| {
                at.duration_since(self.at)
                    .as_micros()
                    .min(u128::from(u64::MAX)) as u64
            });
            let _ = segment.incident.set(super::DriverIncident {
                issue,
                part: self.data[0][1] >> 4,
                age_us,
            });
        }
    }

    pub(super) fn check_clock(&self, state: &State, now: Instant) -> Result<(), &'static str> {
        if self.is_clock() && self.expired(now) {
            state.clock_loss(self.ticket);
            return Err("impulsion MIDI périmée, future ou délai incorrect");
        }
        Ok(())
    }

    pub(super) fn message(&self, index: usize) -> &[u8] {
        if let Some(location) = &self.location {
            return &location.bytes;
        }
        let data = &self.data[index];
        let len = super::short_len(data[0]).expect("validated short message");
        &data[..len]
    }

    pub(super) fn expired(&self, now: Instant) -> bool {
        let limit = match self.clock_age {
            None => MAX_AGE,
            Some(limit) if self.data[0][0] == 0xf1 && limit > MAX_MTC_AGE => return true,
            Some(limit) if !limit.is_zero() && limit <= MAX_CLOCK_AGE => limit,
            Some(_) => return true,
        };
        // Check order explicitly. Windows may report a zero duration for
        // a slightly negative difference between two clock readings.
        now < self.at || now.duration_since(self.at) >= limit
    }

    fn cancelled(&self, state: &State) -> bool {
        state.aborted()
            || state.failure.load(Ordering::Acquire)
            || (self.ticket != 0
                && (state.finishing() || state.lease.load(Ordering::Acquire) != self.ticket))
    }
}

pub(super) struct Playback<T> {
    pub(super) port: T,
    pub(super) rx: mpsc::Receiver<Pending>,
    pub(super) state: Arc<State>,
}

impl<T: Sender> Playback<T> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
        let result = self.port.write(bytes);
        self.account(bytes.len(), result)
    }

    fn account(&self, len: usize, result: io::Result<()>) -> io::Result<()> {
        if let Err(error) = &result {
            self.state.discard();
            self.state.driver_failure(error);
        } else {
            self.state.count(len);
        }
        result
    }

    fn deliver(&mut self, order: Pending, now: impl Fn() -> Instant) -> io::Result<()> {
        if let Some(location) = &order.location {
            if order.expired(now()) || order.cancelled(&self.state) {
                self.state.discard();
                order.acknowledge(Err(io::ErrorKind::TimedOut));
                return Ok(());
            }
            let Ok(writing) = Writing::enter(&self.state, order.ticket) else {
                order.acknowledge(Err(io::ErrorKind::TimedOut));
                return Ok(());
            };
            let result = self.port.write_locate(&location.bytes, order.at + MAX_AGE);
            if let Err(error) = &result {
                if matches!(
                    error.kind(),
                    io::ErrorKind::Unsupported
                        | io::ErrorKind::WouldBlock
                        | io::ErrorKind::Interrupted
                ) {
                    self.state.clock_loss(order.ticket);
                    drop(writing);
                    order.acknowledge(Err(error.kind()));
                    return Ok(());
                }
            }
            let result = self.account(location.bytes.len(), result);
            drop(writing);
            order.acknowledge(result.as_ref().map(|_| ()).map_err(io::Error::kind));
            return result;
        }
        if order.is_clock() {
            // One scheduling pulse, no retries or catch-up. Revocation and
            // expiry are local to this clock ticket. The shared output is
            // still usable after a late pulse if its driver remains healthy.
            if order.cancelled(&self.state) {
                self.state.discard();
                return Ok(());
            }
            let checked = now();
            if order.expired(checked) {
                order.record_incident(
                    if checked < order.at {
                        super::DriverIssue::Future
                    } else {
                        super::DriverIssue::Expired
                    },
                    checked,
                );
                self.state.clock_loss(order.ticket);
                return Ok(());
            }
            if order.cancelled(&self.state) {
                self.state.discard();
                return Ok(());
            }
            let [status, data, _] = order.data[0];
            let _writing = if status == 0xf1 {
                let Ok(writing) = Writing::enter(&self.state, order.ticket) else {
                    return Ok(());
                };
                Some(writing)
            } else {
                None
            };
            let result = if status == 0xf1 {
                self.port.write_quarter(&[status, data])
            } else {
                self.port.write_clock()
            };
            if let Err(err) = &result {
                use super::DriverIssue;
                let issue = match err.kind() {
                    io::ErrorKind::WouldBlock => DriverIssue::Busy,
                    io::ErrorKind::Interrupted => DriverIssue::Interrupted,
                    _ => DriverIssue::Io,
                };
                order.record_incident(issue, checked);
                if issue != DriverIssue::Io {
                    self.state.clock_loss(order.ticket);
                    return Ok(());
                }
            }
            return self.account(order.message(0).len(), result);
        }
        let mut i = 0;
        while i < order.len {
            // Cancellation takes precedence over age. An old ticket must never
            // invalidate a newer one after waiting behind a slow driver.
            let expired = order.expired(now());
            if order.cancelled(&self.state) {
                self.state.discard_many(order.len - i);
                return Ok(());
            }
            if expired {
                self.state.discard_many(order.len - i);
                self.state.fail("ordre MIDI périmé");
                return self.state.check();
            }
            let message = order.message(i);
            let mut skipped = false;
            let mut result = {
                let state = &self.state;
                let written = self.port.write_cue(message, &mut || {
                    let expired = order.expired(now());
                    if order.cancelled(state) {
                        return false;
                    }
                    if expired {
                        state.fail("ordre MIDI périmé");
                        return false;
                    }
                    true
                });
                match written {
                    Ok(false) => {
                        skipped = true;
                        state.discard();
                        state.check()
                    }
                    other => {
                        // A failure after accepting a prefix is uncertain.
                        // Ok(false), in contrast, accepted no byte at all.
                        if order.ticket == 0 {
                            state.manual_attempt(message);
                        }
                        self.account(message.len(), other.map(|_| ()))
                    }
                }
            };
            i += 1;
            if order.ticket != 0 && matches!(message[0], 0x90..=0x9f) {
                // An admitted ON always carries its OFF. No cancellation,
                // timeout, health probe, manual message or new note between
                // them. Also try the OFF after an uncertain partial write.
                let release = self.write(order.message(i));
                i += 1;
                result = result.and(release);
            }
            if skipped || result.is_err() {
                self.state.discard_many(order.len - i);
                return result;
            }
        }
        Ok(())
    }
}

impl<T: Sender> Driver for Playback<T> {
    const DRAIN: bool = true;

    #[cfg(all(any(test, feature = "mtc-lab"), target_os = "macos"))]
    fn mtc_lab_idle(&mut self, health: Instant) -> Option<Duration> {
        self.port.mtc_lab_idle(health)
    }

    fn step(&mut self) -> io::Result<bool> {
        #[cfg(all(any(test, feature = "mtc-lab"), target_os = "macos"))]
        self.port.mtc_lab_step()?;
        let pending = match self.rx.try_recv() {
            Ok(pending) => pending,
            Err(mpsc::TryRecvError::Empty) => return Ok(false),
            Err(mpsc::TryRecvError::Disconnected) if self.state.stopping() => return Ok(false),
            Err(_) => return Err(io::Error::other("file de sortie MIDI fermée")),
        };
        #[cfg(test)]
        if pending.is_clock() && pending.data[0][0] == 0xf1 && self.port.mtc_log().is_some() {
            return mtc_driver_lab::deliver(self, pending, Instant::now);
        }
        self.deliver(pending, Instant::now)?;
        Ok(true)
    }

    fn health(&mut self) -> io::Result<()> {
        self.port.health()
    }

    fn close(mut self) -> io::Result<()> {
        for order in self.rx.try_iter() {
            self.state.discard_many(order.len);
        }
        // Directly on the original driver, before its key can be reused.
        // Do not enqueue into a closed, saturated or superseded queue.
        let release = self.state.release_manual(|off| self.port.write(off));
        release.and(self.port.close())
    }
}

// A connected but silent device is normal. A driver call that stops the
// worker itself from advancing is an observable failure, even without data.
struct Progress {
    epoch: Instant,
    last: AtomicU64,
}
impl Progress {
    fn new() -> Self {
        Self {
            epoch: Instant::now(),
            last: AtomicU64::new(0),
        }
    }
    fn elapsed(&self) -> u64 {
        self.epoch.elapsed().as_millis().min(u64::MAX as u128) as u64
    }
    fn mark(&self) {
        self.last.store(self.elapsed(), Ordering::Release);
    }
    fn stalled(&self) -> bool {
        self.elapsed()
            .saturating_sub(self.last.load(Ordering::Acquire))
            >= 1_000
    }
}

/// Only the channel owner holds this wake-up handle. It grants no access to
/// the driver, closing handshake, or join handle.
pub(super) struct Pulse {
    progress: Arc<Progress>,
    thread: thread::Thread,
}
impl Pulse {
    pub(super) fn wake(&self) {
        self.thread.unpark();
    }
    pub(super) fn check(&self, state: &State) {
        if self.progress.stalled() {
            state.fail("pilote MIDI bloqué");
            state.abort();
            self.wake();
        }
    }
}

struct Running<'a>(&'a State);
impl Drop for Running<'_> {
    fn drop(&mut self) {
        if thread::panicking() {
            self.0.fail("pilote MIDI interrompu");
            self.0.abort();
        }
    }
}

// An abandoned worker may still owe an OFF after a blocked ON. The
// editor can forget its slot immediately, but no other worker in this
// process may write to that endpoint until the old driver has closed.
// This mutex is never used by the renderer or held across a driver call.
static OUTPUTS: Mutex<BTreeMap<String, Arc<State>>> = Mutex::new(BTreeMap::new());

// The editor can forget a failed/closed output before its worker returns.
// A delayed note on that key must not reach a newly selected input.
pub(super) fn check_input_key(id: &str) -> io::Result<()> {
    let outputs = OUTPUTS.lock().unwrap_or_else(|p| p.into_inner());
    if outputs.get(id).is_some_and(|s| s.has_cues()) {
        return Err(io::Error::new(
            io::ErrorKind::WouldBlock,
            super::CUE_DRAINING,
        ));
    }
    if outputs
        .get(id)
        .is_some_and(|s| s.stopping() && s.manual_port.load(Ordering::Acquire))
    {
        return Err(io::Error::new(
            io::ErrorKind::WouldBlock,
            "fermeture de sortie MIDI en cours, attendre puis réessayer",
        ));
    }
    Ok(())
}

struct Destination(String);

impl Destination {
    fn reserve(id: String, state: &Arc<State>) -> io::Result<Self> {
        let mut outputs = OUTPUTS.lock().unwrap_or_else(|p| p.into_inner());
        if outputs.get(&id).is_some_and(|s| s.retiring_cues()) {
            return Err(io::Error::new(
                io::ErrorKind::WouldBlock,
                super::CUE_DRAINING,
            ));
        }
        if outputs.contains_key(&id) || outputs.len() >= super::MAX_ENDPOINTS {
            return Err(io::Error::new(
                io::ErrorKind::WouldBlock,
                "sortie MIDI occupée ou en cours de fermeture",
            ));
        }
        outputs.insert(id.clone(), state.clone());
        Ok(Self(id))
    }
}

impl Drop for Destination {
    fn drop(&mut self) {
        OUTPUTS
            .lock()
            .unwrap_or_else(|p| p.into_inner())
            .remove(&self.0);
    }
}

pub(super) struct Worker {
    progress: Arc<Progress>,
    thread: thread::JoinHandle<()>,
    state: Arc<State>,
    done: mpsc::Receiver<io::Result<()>>,
}

fn timeout(e: mpsc::RecvTimeoutError) -> io::Error {
    match e {
        mpsc::RecvTimeoutError::Timeout => {
            io::Error::new(io::ErrorKind::TimedOut, "pilote MIDI sans réponse")
        }
        mpsc::RecvTimeoutError::Disconnected => io::Error::other("arrêt inattendu du pilote MIDI"),
    }
}

impl Worker {
    pub(super) fn open<D: Driver>(
        state: Arc<State>,
        opener: impl FnOnce() -> io::Result<D> + Send + 'static,
    ) -> io::Result<Self> {
        Self::open_with_id(state, None, opener)
    }

    pub(super) fn open_with_id<D: Driver>(
        state: Arc<State>,
        output_id: Option<String>,
        opener: impl FnOnce() -> io::Result<D> + Send + 'static,
    ) -> io::Result<Self> {
        let reserved = output_id
            .map(|id| Destination::reserve(id, &state))
            .transpose()?;
        let (started, ready) = mpsc::sync_channel(1);
        let (finished, done) = mpsc::sync_channel(1);
        let local = state.clone();
        let progress = Arc::new(Progress::new());
        let marker = progress.clone();
        let thread = thread::Builder::new().name("MIDI".into()).spawn(move || {
            // Keep the key inside the thread, including on an open or close
            // timeout, and until the driver's destructor has run on unwind.
            let destination = reserved;
            let _running = Running(&local);
            let mut port = match opener() {
                Ok(port) => port,
                Err(e) => {
                    drop(destination);
                    let _ = started.send(Err(e));
                    return;
                }
            };
            marker.mark();
            if started.send(Ok(())).is_err() {
                let _ = port.close();
                return;
            }
            let result = run(&mut port, &local, &marker);
            if let Err(e) = &result {
                local.driver_failure(e);
            }
            let cleanup = port.close();
            drop(destination);
            if let Err(e) = &cleanup {
                local.driver_failure(e);
            }
            let _ = finished.send(result.and(cleanup));
        })?;
        let worker = Self {
            progress,
            thread,
            done,
            state,
        };
        ready.recv_timeout(OPEN).map_err(timeout)??;
        Ok(worker)
    }

    pub(super) fn pulse(&self) -> Pulse {
        Pulse {
            progress: self.progress.clone(),
            thread: self.thread.thread().clone(),
        }
    }

    pub(super) fn wake(&self) {
        self.thread.thread().unpark();
    }

    pub(super) fn check(&self) -> io::Result<()> {
        self.state.check()?;
        if self.progress.stalled() {
            self.state.fail("pilote MIDI bloqué");
            self.state.abort();
            self.wake();
            return self.state.check();
        }
        if self.thread.is_finished() {
            self.state.fail("pilote MIDI interrompu");
            return self.state.check();
        }
        Ok(())
    }

    pub(super) fn close(self) -> io::Result<()> {
        self.state.finish();
        self.wake();
        self.done.recv_timeout(CLOSE).map_err(timeout)??;
        self.state.check()
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        self.state.abort();
        self.wake();
    }
}

fn run<D: Driver>(driver: &mut D, state: &State, progress: &Progress) -> io::Result<()> {
    let mut health = Instant::now();
    while !state.aborted() {
        state.check()?;
        let finishing = state.finishing();
        if finishing && !D::DRAIN {
            return Ok(());
        }
        if health.elapsed() >= CHECK {
            driver.health()?;
            health = Instant::now();
        }
        if progress.stalled() {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "pilote MIDI bloqué",
            ));
        }
        progress.mark();
        if state.aborted() {
            break;
        }
        state.check()?;
        if !driver.step()? {
            if finishing {
                return Ok(());
            }
            #[cfg(all(any(test, feature = "mtc-lab"), target_os = "macos"))]
            if let Some(delay) = driver.mtc_lab_idle(health) {
                if !delay.is_zero() {
                    thread::park_timeout(delay);
                }
                continue;
            }
            thread::park_timeout(Duration::from_millis(1));
        }
    }
    Ok(())
}

#[cfg(test)]
mod mtc_driver_lab;
#[cfg(test)]
mod retirement;
#[cfg(test)]
mod revocation;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::midi_native::Output;
    use std::sync::atomic::{AtomicBool, Ordering};

    struct Mock {
        events: mpsc::Sender<Vec<u8>>,
        gate: Option<mpsc::Receiver<()>>,
        fail: bool,
    }

    impl Sender for Mock {
        fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
            self.events.send(bytes.to_vec()).unwrap();
            if let Some(gate) = self.gate.take() {
                gate.recv_timeout(Duration::from_secs(3)).unwrap();
            }
            if self.fail {
                return Err(io::Error::other("échec simulé"));
            }
            Ok(())
        }
        fn write_locate(&mut self, bytes: &[u8; 10], _: Instant) -> io::Result<()> {
            self.write(bytes)
        }
        fn close(self) -> io::Result<()> {
            self.events.send(Vec::new()).unwrap();
            Ok(())
        }
    }

    #[test]
    fn close_drains_an_ordered_output_and_releases_once() {
        let (events, rx) = mpsc::channel();
        let mut output = Output::with_driver(move || {
            Ok(Mock {
                events,
                gate: None,
                fail: false,
            })
        })
        .unwrap();
        assert!(rx.try_recv().is_err());
        for index in 0..128 {
            output.send(&[0xb0, 7, index]).unwrap();
        }
        output.close().unwrap();
        for index in 0..128 {
            assert_eq!(rx.try_recv().unwrap(), [0xb0, 7, index]);
        }
        assert!(rx.try_recv().unwrap().is_empty());
        assert!(rx.try_recv().is_err());
    }

    #[test]
    fn dropping_an_output_does_not_wait_or_replay_pending_messages() {
        let (events, rx) = mpsc::channel();
        let (unblock, gate) = mpsc::channel();
        let mut output = Output::with_driver(move || {
            Ok(Mock {
                events,
                gate: Some(gate),
                fail: false,
            })
        })
        .unwrap();
        output.send(&[0xf8]).unwrap();
        assert_eq!(rx.recv_timeout(OPEN).unwrap(), [0xf8]);
        output.send(&[0xfa]).unwrap();
        drop(output);
        unblock.send(()).unwrap();
        assert_eq!(rx.recv_timeout(OPEN).unwrap(), Vec::<u8>::new());
        assert!(rx.try_recv().is_err());
    }

    #[test]
    fn explicit_timeout_cancels_the_remaining_queue_and_releases_on_driver_return() {
        let (events, rx) = mpsc::channel();
        let (unblock, gate) = mpsc::channel();
        let mut output = Output::with_driver(move || {
            Ok(Mock {
                events,
                gate: Some(gate),
                fail: false,
            })
        })
        .unwrap();
        output.send(&[0xf8]).unwrap();
        assert_eq!(rx.recv_timeout(OPEN).unwrap(), [0xf8]);
        output.send(&[0xfa]).unwrap();
        assert_eq!(output.close().unwrap_err().kind(), io::ErrorKind::TimedOut);
        unblock.send(()).unwrap();
        assert!(rx.recv_timeout(OPEN).unwrap().is_empty());
    }

    #[test]
    fn open_and_asynchronous_write_errors_propagate() {
        let failed = Output::with_driver(|| Err::<Mock, _>(io::ErrorKind::PermissionDenied.into()));
        assert_eq!(
            failed.err().unwrap().kind(),
            io::ErrorKind::PermissionDenied
        );
        let (events, rx) = mpsc::channel();
        let mut output = Output::with_driver(move || {
            Ok(Mock {
                events,
                gate: None,
                fail: true,
            })
        })
        .unwrap();
        output.send(&[0xf8]).unwrap();
        assert_eq!(rx.recv_timeout(OPEN).unwrap(), [0xf8]);
        assert!(rx.recv_timeout(OPEN).unwrap().is_empty());
        assert_eq!(output.check().unwrap_err().to_string(), "échec simulé");
        assert!(output.send(&[0xf8]).is_err());
        assert_eq!(output.stats().errors, 1);
        assert_eq!(output.stats().dropped, 1);
        assert_eq!(output.stats().packets, 0);
        assert!(output.close().is_err());
    }

    #[test]
    fn expired_orders_are_not_sent_even_if_the_driver_recovers() {
        let (events, check) = mpsc::channel();
        let (tx, rx) = mpsc::sync_channel(1);
        let state = Arc::<State>::default();
        let mut playback = Playback {
            port: Mock {
                events,
                gate: None,
                fail: false,
            },
            state: state.clone(),
            rx,
        };
        tx.send(Pending::single(Instant::now() - MAX_AGE, &[0xf8]))
            .unwrap();
        assert!(playback.step().is_err());
        assert!(check.try_recv().is_err());
        assert_eq!(state.stats().dropped, 1);
        playback.close().unwrap();
        assert!(check.try_recv().unwrap().is_empty());
    }

    #[test]
    fn a_stuck_driver_cannot_hide_behind_a_healthy_queue() {
        let (events, rx) = mpsc::channel();
        let (unblock, gate) = mpsc::channel();
        let mut output = Output::with_driver(move || {
            Ok(Mock {
                events,
                gate: Some(gate),
                fail: false,
            })
        })
        .unwrap();
        output.send(&[0xf8]).unwrap();
        assert_eq!(rx.recv_timeout(OPEN).unwrap(), [0xf8]);
        output.send(&[0xfa]).unwrap();
        // Simulate the watchdog reading a stale heartbeat, without pausing the OS.
        if let Some(worker) = &mut output.worker {
            worker.progress = Arc::new(Progress {
                epoch: Instant::now() - Duration::from_secs(1),
                last: AtomicU64::new(0),
            });
        }
        assert!(output.check().is_err());
        assert_eq!(output.stats().errors, 1);
        unblock.send(()).unwrap();
        assert!(rx.recv_timeout(OPEN).unwrap().is_empty());
        assert!(output.close().is_err());
    }

    const CUE: [[u8; 3]; 7] = [
        [0x9f, 127, 127],
        [0x8f, 127, 0],
        [0xb0, 119, 0],
        [0xcf, 7, 0],
        [0x90, 0, 1],
        [0x80, 0, 0],
        [0xb0, 1, 64],
    ];

    fn expected_wire() -> Vec<Vec<u8>> {
        vec![
            vec![0x9f, 127, 127],
            vec![0x8f, 127, 0],
            vec![0xb0, 119, 0],
            vec![0xcf, 7],
            vec![0x90, 0, 1],
            vec![0x80, 0, 0],
            vec![0xb0, 1, 64],
        ]
    }

    fn blocked() -> (Output, mpsc::Receiver<Vec<u8>>, mpsc::Sender<()>) {
        let (events, wire) = mpsc::channel();
        let (unblock, gate) = mpsc::channel();
        let output = Output::with_driver(move || {
            Ok(Mock {
                events,
                gate: Some(gate),
                fail: false,
            })
        })
        .unwrap();
        (output, wire, unblock)
    }

    #[test]
    fn off_during_the_first_note_then_driver_return_only_attempts_its_release() {
        let (output, wire, unblock) = blocked();
        let lease = output.lease().unwrap();
        lease.send(Instant::now(), &CUE).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), CUE[0]);
        lease.send(Instant::now(), &CUE).unwrap();
        let state = output.queue.state.clone();
        drop(output);
        assert!(!lease.valid());
        assert!(lease.send(Instant::now(), &CUE).is_err());
        unblock.send(()).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), CUE[1]);
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), Vec::<u8>::new());
        assert_eq!(state.stats().packets, 2);
        assert_eq!(state.stats().dropped, 12);
        assert_eq!(state.stats().errors, 0);
    }

    #[test]
    fn closing_note_cannot_overlap_a_new_opening_for_the_same_destination() {
        let key = "mock-one-shared-destination";
        let (events, wire) = mpsc::channel();
        let (unblock, gate) = mpsc::channel();
        let attach = |id: &str, gate| {
            let events = events.clone();
            Output::with_id(Some(id.to_owned()), move || {
                Ok(Mock {
                    events,
                    gate,
                    fail: false,
                })
            })
        };
        let mut old = attach(key, Some(gate)).unwrap();
        let lease = old.lease().unwrap();
        let pair = [[0x91, 22, 64], [0x81, 22, 0]];
        lease.send(Instant::now(), &pair).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), pair[0]);
        // An unconsumed repeat must disappear with this generation.
        lease.send(Instant::now(), &pair).unwrap();
        // Keep the completion receiver only to join deterministically. Dropping
        // the output cancels its queue even when the first write is blocked.
        let worker = old.worker.take().unwrap();
        drop(old);
        assert!(!lease.valid());
        let observed = match attach(key, None) {
            Err(e) => Err(e.kind()),
            Ok(second) => {
                let next = second.lease().unwrap();
                next.send(Instant::now(), &[[0x91, 22, 99], pair[1]])
                    .unwrap();
                let on = wire.recv_timeout(OPEN).unwrap();
                let off = wire.recv_timeout(OPEN).unwrap();
                second.close().unwrap();
                assert!(wire.recv_timeout(OPEN).unwrap().is_empty());
                Ok((on, off))
            }
        };
        unblock.send(()).unwrap();
        worker.close().unwrap();
        let release = wire.recv_timeout(OPEN).unwrap();
        assert_eq!(release, pair[1]);
        assert!(wire.recv_timeout(OPEN).unwrap().is_empty());
        assert_eq!(
            observed,
            Err(io::ErrorKind::WouldBlock),
            "old ON {:?}, newer generation {:?}, old OFF {:?}",
            pair[0],
            observed,
            release
        );
        assert!(wire.try_recv().is_err());
        let new = attach(key, None).unwrap();
        let current = new.lease().unwrap();
        lease.revoke();
        assert!(current.valid());
        current.send(Instant::now(), &pair).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), pair[0]);
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), pair[1]);
        new.close().unwrap();
        assert!(wire.recv_timeout(OPEN).unwrap().is_empty());
        assert!(wire.try_recv().is_err());
    }

    #[test]
    fn uncertain_write_and_blocked_close_reserve_only_the_failed_destination() {
        struct Broken(mpsc::Sender<Vec<u8>>, mpsc::Receiver<()>);
        impl Sender for Broken {
            fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
                self.0.send(bytes.to_vec()).unwrap();
                if bytes[0] == 0x90 {
                    return Err(io::Error::other("uncertain note"));
                }
                Ok(())
            }
            fn close(self) -> io::Result<()> {
                self.0.send(Vec::new()).unwrap();
                self.1.recv_timeout(OPEN).unwrap();
                Err(io::Error::other("failed teardown"))
            }
        }
        const KEY: &str = "mock-close-reuse";
        const PAIR: [[u8; 3]; 2] = [[0x90, 42, 31], [0x80, 42, 0]];
        let (events, rx) = mpsc::channel();
        let (unblock, gate) = mpsc::channel();
        let mut output =
            Output::with_id(Some(KEY.into()), move || Ok(Broken(events, gate))).unwrap();
        let lease = output.lease().unwrap();
        lease.send(Instant::now(), &PAIR).unwrap();
        assert_eq!(rx.recv_timeout(OPEN).unwrap(), PAIR[0]);
        assert_eq!(rx.recv_timeout(OPEN).unwrap(), PAIR[1]);
        assert!(rx.recv_timeout(OPEN).unwrap().is_empty());
        assert!(!lease.valid());
        assert!(output.check().is_err());
        let worker = output.worker.take().unwrap();
        drop(output);
        let (events, wire) = mpsc::channel();
        let attach = |id: &str| {
            let events = events.clone();
            Output::with_id(Some(id.to_owned()), move || {
                Ok(Mock {
                    events,
                    gate: None,
                    fail: false,
                })
            })
        };
        let other = attach("mock-still-available").unwrap();
        let independent = other.lease().unwrap();
        let attempted = Arc::new(AtomicBool::new(false));
        let hit = attempted.clone();
        let denied = Output::with_id(Some(KEY.into()), move || {
            hit.store(true, Ordering::Release);
            Err::<Mock, _>(io::ErrorKind::PermissionDenied.into())
        });
        assert_eq!(denied.err().unwrap().kind(), io::ErrorKind::WouldBlock);
        assert!(!attempted.load(Ordering::Acquire));
        independent.send(Instant::now(), &[[0xc2, 57, 0]]).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), [0xc2, 57]);
        unblock.send(()).unwrap();
        assert!(worker.close().is_err());
        assert!(rx.try_recv().is_err());
        // The acknowledged error is terminal for that worker. A real
        // subsequent open failure must also release the per-key reservation.
        let refused = Output::with_id(Some(KEY.into()), || {
            Err::<Mock, _>(io::ErrorKind::PermissionDenied.into())
        });
        assert_eq!(
            refused.err().unwrap().kind(),
            io::ErrorKind::PermissionDenied
        );
        let fresh = attach(KEY).unwrap();
        assert!(independent.valid());
        assert!(!lease.valid());
        assert!(wire.try_recv().is_err());
        fresh.close().unwrap();
        other.close().unwrap();
        assert!(wire.try_iter().eq([Vec::<u8>::new(), Vec::new()]));
    }

    #[test]
    fn emergency_cue_stop_preserves_manual_and_time_transports() {
        let (mut output, wire) = Output::memory();
        let old = output.lease().unwrap();
        let clone = old.clone();
        output.revoke_cues();
        assert!(!old.valid() && !clone.valid());
        let clock = output.clock_lease().unwrap();
        output.revoke_cues();
        assert!(clock.valid());
        clock.revoke();
        let mtc = output.mtc_lease().unwrap();
        output.revoke_cues();
        assert!(mtc.valid());
        mtc.revoke();
        let fresh = output.lease().unwrap();
        old.revoke();
        assert!(fresh.valid());
        output.revoke_cues();
        assert!(!fresh.valid());
        output.send(&[0xb1, 11, 45]).unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xb1, 11, 45]);
        assert!(wire.try_recv().is_err());
        assert_eq!(output.stats().errors, 0);
    }

    #[test]
    fn revocation_mid_note_skips_old_groups_and_allows_a_new_plan_on_the_same_port() {
        for explicit in [false, true] {
            let (mut output, wire, unblock) = blocked();
            let lease = output.lease().unwrap();
            lease.send(Instant::now(), &CUE).unwrap();
            assert_eq!(wire.recv_timeout(OPEN).unwrap(), CUE[0]);
            lease.send(Instant::now(), &CUE).unwrap();
            if explicit {
                lease.revoke();
            }
            drop(lease);
            assert_eq!(output.lease().err(), Some(crate::midi_native::CUE_DRAINING));
            // The manual marker stays in FIFO order, after the compensating
            // OFF and discarded groups. Its receipt proves the drain ended.
            output.send(&[0xf8]).unwrap();
            unblock.send(()).unwrap();
            assert_eq!(wire.recv_timeout(OPEN).unwrap(), CUE[1]);
            assert_eq!(wire.recv_timeout(OPEN).unwrap(), [0xf8]);
            let replacement = output.lease().unwrap();
            replacement.send(Instant::now(), &CUE).unwrap();
            output.send(&[0xf8]).unwrap();
            for packet in expected_wire() {
                assert_eq!(wire.recv_timeout(OPEN).unwrap(), packet);
            }
            assert_eq!(wire.recv_timeout(OPEN).unwrap(), [0xf8]);
            let state = output.queue.state.clone();
            output.close().unwrap();
            assert!(!replacement.valid());
            assert_eq!(wire.recv_timeout(OPEN).unwrap(), Vec::<u8>::new());
            assert_eq!(state.stats().packets, 11);
            assert_eq!(state.stats().bytes, 28);
            assert_eq!(state.stats().dropped, 12);
            assert_eq!(state.stats().errors, 0);
        }
    }

    #[test]
    fn queue_saturation_cannot_strand_an_inflight_note_or_replay_the_backlog() {
        let (output, wire, unblock) = blocked();
        let lease = output.lease().unwrap();
        lease.send(Instant::now(), &CUE).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), CUE[0]);
        for _ in 0..crate::midi_native::CAPACITY {
            lease.send(Instant::now(), &CUE).unwrap();
        }
        assert!(lease.send(Instant::now(), &CUE).is_err());
        assert!(!lease.valid());
        assert!(output.check().is_err());
        unblock.send(()).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), CUE[1]);
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), Vec::<u8>::new());
        assert_eq!(output.stats().packets, 2);
        assert_eq!(output.stats().errors, 1);
        assert_eq!(
            output.stats().dropped,
            5 + (crate::midi_native::CAPACITY as u64 + 1) * 7
        );
    }

    #[derive(Clone, Copy, Debug)]
    enum Interruption {
        Revoke,
        Expire,
        Error,
    }

    struct Script<'a> {
        state: Arc<State>,
        wire: Vec<Vec<u8>>,
        after: usize,
        event: Interruption,
        expired: &'a std::cell::Cell<bool>,
    }

    impl Script<'_> {
        fn interrupt(&self) -> io::Result<()> {
            if self.wire.len() == self.after {
                match self.event {
                    Interruption::Revoke => self.state.lease.store(2, Ordering::Release),
                    Interruption::Expire => self.expired.set(true),
                    Interruption::Error => return Err(io::Error::other("écriture incertaine")),
                }
            }
            Ok(())
        }
    }

    impl Sender for Script<'_> {
        fn write(&mut self, packet: &[u8]) -> io::Result<()> {
            self.wire.push(packet.to_vec());
            self.interrupt()
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn every_cut_at_a_message_boundary_preserves_pairing_and_never_restarts() {
        let now = Instant::now();
        let expected = expected_wire();
        for after in 0..=CUE.len() {
            for event in [
                Interruption::Revoke,
                Interruption::Expire,
                Interruption::Error,
            ] {
                if after == 0 && matches!(event, Interruption::Error) {
                    continue;
                }
                let state = Arc::<State>::default();
                state.lease.store(1, Ordering::Release);
                let expired = std::cell::Cell::new(false);
                let mut playback = Playback {
                    port: Script {
                        state: state.clone(),
                        wire: Vec::new(),
                        after,
                        event,
                        expired: &expired,
                    },
                    state: state.clone(),
                    rx: mpsc::channel().1,
                };
                playback.port.interrupt().unwrap();
                let result = playback.deliver(Pending::group(now, 1, &CUE), || {
                    if expired.get() {
                        now + MAX_AGE
                    } else {
                        now + MAX_AGE - Duration::from_micros(1)
                    }
                });
                let attempted = if matches!(after, 1 | 5) {
                    after + 1
                } else {
                    after
                };
                assert_eq!(
                    playback.port.wire,
                    expected[..attempted],
                    "{after} {event:?}"
                );
                let failed = matches!(event, Interruption::Error);
                let success = attempted - usize::from(failed);
                let terminal =
                    failed || (matches!(event, Interruption::Expire) && attempted < CUE.len());
                assert_eq!(result.is_err(), terminal, "{after} {event:?}");
                assert_eq!(state.stats().packets, success as u64);
                assert_eq!(state.stats().dropped, (CUE.len() - success) as u64);
                assert_eq!(state.stats().errors, u64::from(terminal));
                assert_eq!(state.check().is_err(), terminal);
            }
        }
    }

    #[test]
    fn expired_revoked_groups_never_break_later_tickets_and_manual_close_drains_only_manual() {
        let (events, wire) = mpsc::channel();
        let state = Arc::<State>::default();
        state.lease.store(2, Ordering::Release);
        let mut playback = Playback {
            port: Mock {
                events,
                gate: None,
                fail: false,
            },
            state: state.clone(),
            rx: mpsc::channel().1,
        };
        let at = Instant::now();
        playback
            .deliver(Pending::group(at, 1, &CUE), || at + MAX_AGE)
            .unwrap();
        assert_eq!(state.stats().dropped, 7);
        assert!(wire.try_recv().is_err());
        playback
            .deliver(Pending::group(at, 2, &CUE), || at)
            .unwrap();
        assert_eq!(wire.try_iter().collect::<Vec<_>>(), expected_wire());
        state.finish();
        playback
            .deliver(Pending::group(at, 2, &CUE), || at)
            .unwrap();
        playback
            .deliver(Pending::single(at, &[0xf8]), || at)
            .unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf8]);
        assert!(wire.try_recv().is_err());
        assert_eq!(state.stats().dropped, 14);
        assert_eq!(state.stats().errors, 0);
    }

    #[test]
    fn a_stalled_driver_is_detected_by_a_lease_even_without_editor_status() {
        let (mut output, wire, unblock) = blocked();
        output.send(&[0xf8]).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), [0xf8]);
        // Mutate the fake watchdog before granting the lease. The caller
        // observes a stall without running an artificial wall-clock pause.
        let queue = Arc::get_mut(&mut output.queue).unwrap();
        let super::super::Outbox::Native(_, pulse) = &mut queue.destination else {
            unreachable!()
        };
        pulse.progress = Arc::new(Progress {
            epoch: Instant::now() - Duration::from_secs(5),
            last: AtomicU64::new(5000),
        });
        let heartbeat = pulse.progress.clone();
        let lease = output.lease().unwrap();
        heartbeat.last.store(0, Ordering::Release);
        assert!(!lease.valid());
        assert!(lease.send(Instant::now(), &CUE).is_err());
        assert!(output.lease().is_err());
        unblock.send(()).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), Vec::<u8>::new());
        assert_eq!(output.stats().errors, 1);
    }

    fn scripted_output(output: &Output) -> (Playback<Mock>, mpsc::Receiver<Vec<u8>>) {
        let (events, wire) = mpsc::channel();
        (
            Playback {
                port: Mock {
                    events,
                    gate: None,
                    fail: false,
                },
                rx: mpsc::channel().1,
                state: output.queue.state.clone(),
            },
            wire,
        )
    }

    #[test]
    fn retirement_at_the_final_age_read_cannot_break_a_replacement_or_send_its_predecessor() {
        for delay in [Duration::ZERO, MAX_AGE] {
            let (output, _) = Output::memory();
            let first = output.lease().unwrap();
            let copy = first.clone();
            let (mut script, wire) = scripted_output(&output);
            let at = Instant::now();
            let next = std::cell::OnceCell::new();
            let old = first.0.ticket;
            script
                .deliver(Pending::group(at, old, &CUE), || {
                    copy.revoke();
                    next.get_or_init(|| output.lease().unwrap());
                    at + delay
                })
                .unwrap();
            let current = next.into_inner().unwrap();
            assert!(!first.valid());
            first.revoke();
            script
                .deliver(Pending::group(at, old, &CUE), || at + MAX_AGE)
                .unwrap();
            assert!(current.valid());
            assert_eq!(output.stats().dropped, 2 * CUE.len() as u64);
            assert!(wire.try_recv().is_err());
            script
                .deliver(Pending::group(at, current.0.ticket, &CUE), || {
                    at + MAX_AGE - Duration::from_micros(1)
                })
                .unwrap();
            assert_eq!(wire.try_iter().collect::<Vec<_>>(), expected_wire());
            assert_eq!(output.stats().errors, 0);
        }
    }

    const MTC_FULL: [u8; 10] = [0xf0, 0x7f, 0x7f, 1, 1, 0x20, 0, 0, 10, 0xf7];
    const MTC_FIRST: [u8; 2] = [0xf1, 10];

    #[test]
    fn mtc_withdrawal_does_not_reassign_an_engaged_output() {
        let (mut output, wire) = Output::memory();
        let active = output.mtc_lease().unwrap();
        let ticket = output.queue.state.lease.load(Ordering::Acquire);
        let (mut worker, entered) = scripted_output(&output);
        let (finish, gate) = mpsc::channel();
        worker.port.gate = Some(gate);
        let due = Instant::now();
        let call = thread::spawn(move || {
            worker.deliver(
                Pending::quarter(due, ticket, MAX_MTC_AGE, MTC_FIRST),
                || due,
            )
        });
        assert_eq!(entered.recv_timeout(OPEN).unwrap(), MTC_FIRST);
        active.revoke();
        let busy = !active.valid() && output.mtc_leased() && output.leased();
        let fenced = output.mtc_lease().is_err()
            && output.clock_lease().is_err()
            && output.lease().is_err()
            && output.send(&[0xf8]).is_err()
            && output.mtc_locate(MTC_FULL).is_err();
        finish.send(()).unwrap();
        call.join().unwrap().unwrap();
        assert!(busy && fenced, "un quart engagé autorise un second départ");
        assert!(wire.try_recv().is_err());
        assert!(!output.leased() && !output.mtc_leased());
        output.mtc_locate(MTC_FULL).unwrap();
        assert_eq!(wire.try_recv().unwrap(), MTC_FULL);
        let next = output.mtc_lease().unwrap();
        active.revoke();
        assert!(next.valid());
    }

    #[test]
    fn mtc_retirement_observes_a_blocked_driver_even_after_port_removal_or_loss() {
        let due = Instant::now();
        for remove in [false, true] {
            for failure in [false, true] {
                let (output, memory) = Output::memory();
                let old = output.mtc_lease().unwrap();
                let ticket = output.queue.state.lease.load(Ordering::Acquire);
                let weak = Arc::downgrade(&output.queue);
                let (mut worker, entered) = scripted_output(&output);
                let (release, gate) = mpsc::channel();
                worker.port.gate = Some(gate);
                worker.port.fail = failure;
                let engaged = thread::spawn(move || {
                    let result = worker.deliver(
                        Pending::quarter(due, ticket, MAX_MTC_AGE, MTC_FIRST),
                        || due,
                    );
                    (result, worker)
                });
                assert_eq!(entered.recv_timeout(OPEN).unwrap(), MTC_FIRST);
                let output = if remove {
                    drop(output);
                    assert!(weak.upgrade().is_none());
                    None
                } else {
                    // Loss may already have withdrawn this grant elsewhere.
                    output.queue.state.clock_loss(ticket);
                    Some(output)
                };
                assert!(!old.valid());
                let fence = old.retire().expect("the native call is inside the barrier");
                assert!(fence.pending() && old.retire().is_some());
                assert!(old.admit(due, MAX_MTC_AGE, [0xf1, 0x10], || due).is_err());
                assert!(entered.try_recv().is_err() && memory.try_recv().is_err());
                release.send(()).unwrap();
                let (result, mut worker) = engaged.join().unwrap();
                assert_eq!(result.is_err(), failure);
                assert!(!fence.pending() && old.retire().is_none());
                assert!(!old.valid());
                if let Some(mut output) = output {
                    if failure {
                        assert!(output.check().is_err() && output.mtc_lease().is_err());
                    } else {
                        output.mtc_locate(MTC_FULL).unwrap();
                        assert_eq!(memory.try_recv().unwrap(), MTC_FULL);
                        let next = output.mtc_lease().unwrap();
                        // Previously queued work wakes after a new location.
                        worker
                            .deliver(
                                Pending::quarter(due, ticket, MAX_MTC_AGE, [0xf1, 0x10]),
                                || due,
                            )
                            .unwrap();
                        assert!(next.valid() && old.retire().is_none());
                        assert!(entered.try_recv().is_err() && memory.try_recv().is_err());
                    }
                }
            }
        }
    }

    #[test]
    fn mtc_timed_out_location_keeps_its_own_witness_until_native_return() {
        let due = Instant::now();
        let (output, _) = Output::memory();
        let grant = output.lease().unwrap();
        let (answer, ack) = mpsc::sync_channel(1);
        let pending = Pending::locate(due, grant.0.ticket, MTC_FULL, answer);
        let (mut worker, entered) = scripted_output(&output);
        let (release, gate) = mpsc::channel();
        worker.port.gate = Some(gate);
        let call = thread::spawn(move || worker.deliver(pending, || due));
        assert_eq!(entered.recv_timeout(OPEN).unwrap(), MTC_FULL);
        assert!(ack.try_recv().is_err());
        // Script the 100 ms timeout while the native callback is suspended.
        drop(ack);
        grant.revoke();
        output.queue.state.fail("localisation sans confirmation");
        output.queue.state.abort();
        let witness = output.mtc_pending().unwrap();
        assert!(output.mtc_lease().is_err());
        drop(output);
        assert!(witness.pending());
        release.send(()).unwrap();
        call.join().unwrap().unwrap();
        assert!(!witness.pending());
        assert!(entered.try_recv().is_err());
    }

    #[test]
    fn mtc_in_flight_loss_cancels_only_its_own_generation() {
        let due = Instant::now();
        let ns = Duration::from_nanos(1);
        for age in [4167, 4171, 5000, 5209] {
            let limit = Duration::from_micros(age);
            for (at, accepted) in [
                (due - ns, false),
                (due, true),
                (due + limit - ns, true),
                (due + limit, false),
            ] {
                let (output, _) = Output::memory();
                let timed = output.mtc_lease().unwrap();
                let ticket = output.queue.state.lease.load(Ordering::Acquire);
                let (mut worker, wire) = scripted_output(&output);
                worker
                    .deliver(Pending::quarter(due, ticket, limit, MTC_FIRST), || at)
                    .unwrap();
                assert_eq!(timed.valid(), accepted);
                assert_eq!(wire.try_recv().ok(), accepted.then_some(MTC_FIRST.to_vec()));
                assert_eq!(output.stats().bytes, 2 * u64::from(accepted));
                assert_eq!(output.stats().dropped, u64::from(!accepted));
                timed.revoke();
                let next = output.mtc_lease().unwrap();
                worker
                    .deliver(Pending::quarter(due, ticket, limit, MTC_FIRST), || {
                        due + limit
                    })
                    .unwrap();
                assert!(next.valid() && wire.try_recv().is_err());
                assert_eq!(output.stats().errors, u64::from(!accepted));
            }
        }
    }

    #[test]
    fn mtc_deliver_rechecks_the_ticket_after_the_clock_read() {
        let (output, _) = Output::memory();
        let timed = output.mtc_lease().unwrap();
        let ticket = output.queue.state.lease.load(Ordering::Acquire);
        let (mut worker, wire) = scripted_output(&output);
        let due = Instant::now();
        let next = std::cell::RefCell::new(None);
        worker
            .deliver(
                Pending::quarter(due, ticket, MAX_MTC_AGE, MTC_FIRST),
                || {
                    timed.revoke();
                    next.replace(Some(output.mtc_lease().unwrap()));
                    due
                },
            )
            .unwrap();
        assert!(wire.try_recv().is_err());
        assert_eq!(output.stats().dropped, 1);
        assert!(next.into_inner().unwrap().valid());
    }

    #[test]
    fn mtc_locate_has_an_explicit_local_receipt_and_no_tardy_retry() {
        let instant = Instant::now();
        let (output, _) = Output::memory();
        let grant = output.lease().unwrap();
        let (mut script, wire) = scripted_output(&output);
        for expired in [false, true] {
            let (tx, rx) = mpsc::sync_channel(1);
            let order = Pending::locate(instant, grant.0.ticket, MTC_FULL, tx);
            script
                .deliver(order, || if expired { instant + MAX_AGE } else { instant })
                .unwrap();
            assert_eq!(
                rx.try_recv(),
                Ok(if expired {
                    Err(io::ErrorKind::TimedOut)
                } else {
                    Ok(())
                })
            );
            assert!(rx.try_recv().is_err());
            assert_eq!(
                wire.try_recv().ok(),
                (!expired).then_some(MTC_FULL.to_vec())
            );
        }
        assert_eq!(output.stats().bytes, 10);
        assert_eq!(output.stats().packets, 1);
        assert_eq!(output.stats().dropped, 1);

        let (mut delayed, wire, unblock) = blocked();
        delayed.send(&[0xf8]).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), [0xf8]);
        let err = delayed.mtc_locate(MTC_FULL).unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::TimedOut);
        assert!(delayed.check().is_err() && delayed.mtc_lease().is_err());
        unblock.send(()).unwrap();
        assert!(wire.recv_timeout(OPEN).unwrap().is_empty());
        assert_eq!(delayed.stats().dropped, 1);
        assert_eq!(delayed.stats().bytes, 1);
    }

    #[test]
    fn mtc_location_waits_for_the_real_worker_and_releases_its_ticket() {
        let (events, wire) = mpsc::channel();
        let mut output = Output::with_driver(move || {
            Ok(Mock {
                events,
                gate: None,
                fail: false,
            })
        })
        .unwrap();
        output.mtc_locate(MTC_FULL).unwrap();
        // Receipt follows the call to the fake sender, never just the enqueue.
        assert_eq!(wire.try_recv().unwrap(), MTC_FULL);
        assert_eq!(output.stats().packets, 1);
        assert_eq!(output.stats().bytes, 10);
        assert!(!output.leased());
        let lease = output.mtc_lease().unwrap();
        output.close().unwrap();
        assert!(!lease.valid() && wire.try_recv().unwrap().is_empty());
    }

    #[test]
    fn mtc_local_admission_is_not_a_driver_success() {
        struct Refusal(io::ErrorKind, usize);
        impl Sender for Refusal {
            fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
                assert_eq!(bytes, MTC_FIRST);
                self.1 += 1;
                Err(self.0.into())
            }
            fn close(self) -> io::Result<()> {
                Ok(())
            }
        }
        for failure in [
            io::ErrorKind::WouldBlock,
            io::ErrorKind::Interrupted,
            io::ErrorKind::InvalidData,
        ] {
            // Keep real queue admission and playback separate, with an
            // injected instant so OS scheduling cannot affect the test.
            let (tx, rx) = mpsc::sync_channel(2);
            let pulse = Pulse {
                progress: Arc::new(Progress::new()),
                thread: thread::current(),
            };
            let state = Arc::<State>::default();
            let output = Output::new(state.clone(), super::super::Outbox::Native(tx, pulse), None);
            let lease = output.mtc_lease().unwrap();
            let ticket = state.lease.load(Ordering::Acquire);
            let mut worker = Playback {
                port: Refusal(failure, 0),
                rx,
                state,
            };
            let at = Instant::now();
            let mut master = crate::mtc_out::Clock::default();
            master.start(crate::mtc_out::Rate::F25, 400, 0).unwrap();
            let accepted = master
                .poll(0, |q| {
                    lease
                        .admit(at, Duration::from_micros(q.timeout_us), q.bytes, || at)
                        .is_ok()
                })
                .unwrap()
                .unwrap();
            assert!(lease.valid());
            assert_eq!(accepted.bytes, MTC_FIRST);
            assert_eq!(output.stats().packets, 0);
            let first = worker.rx.try_recv().unwrap();
            let terminal = failure == io::ErrorKind::InvalidData;
            use super::super::{DriverIncident, DriverIssue};
            let copy = lease.clone();
            assert_eq!(copy.driver_incident(), None);
            let checked = at + Duration::from_nanos(4_999_999);
            assert_eq!(worker.deliver(first, || checked).is_err(), terminal);
            let issue = match failure {
                io::ErrorKind::WouldBlock => DriverIssue::Busy,
                io::ErrorKind::Interrupted => DriverIssue::Interrupted,
                _ => DriverIssue::Io,
            };
            assert_eq!(
                copy.driver_incident(),
                Some(DriverIncident {
                    issue,
                    part: 0,
                    age_us: Some(4999)
                })
            );
            assert!(!lease.valid());
            assert_eq!(output.check().is_err(), terminal);
            if !lease.valid() {
                assert!(master.fail(accepted.generation));
            }
            assert_eq!(master.poll(10_000, |_| panic!()), Ok(None));
            assert_eq!(master.status().sent, 1);
            assert_eq!(master.status().losses, 1);
            let stale = Pending::quarter(at, ticket, MAX_MTC_AGE, [0xf1, 0x10]);
            worker.deliver(stale, || at).unwrap();
            assert_eq!(worker.port.1, 1);
            assert_eq!(output.stats().dropped, 2);
            assert_eq!(output.stats().errors, 1);
            assert_eq!(output.mtc_lease().is_err(), terminal);
        }

        // A default short-only sender explicitly rejects SysEx without
        // misrouting ten bytes to its short-message path.
        let mut output =
            Output::with_driver(|| Ok(Refusal(io::ErrorKind::Unsupported, 0))).unwrap();
        assert_eq!(
            output.mtc_locate(MTC_FULL).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );
        assert!(output.check().is_ok() && !output.leased());
        output.close().unwrap();
    }

    #[test]
    fn mtc_worker_rejection_is_bound_to_the_queued_quarter_and_old_segment() {
        use super::super::{DriverIncident, DriverIssue, Outbox};
        let at = Instant::now() + Duration::from_millis(100);
        for limit in [4167, 4171, 5000, 5209].map(Duration::from_micros) {
            for elapsed in [None, Some(limit - Duration::from_nanos(1)), Some(limit)] {
                let (tx, rx) = mpsc::sync_channel(4);
                let state = Arc::<State>::default();
                let pulse = Pulse {
                    progress: Arc::new(Progress::new()),
                    thread: thread::current(),
                };
                let output = Output::new(state.clone(), Outbox::Native(tx, pulse), None);
                let lease = output.mtc_lease().unwrap();
                let (mut worker, wire) = scripted_output(&output);
                worker.rx = rx;
                let last = at + Duration::from_millis(20);
                for (due, data) in [
                    (at, 2),
                    (last, 0x10),
                    (last + Duration::from_millis(10), 0x20),
                ] {
                    lease.admit(due, limit, [0xf1, data], || due).unwrap();
                }
                assert_eq!(lease.driver_incident(), None);
                worker
                    .deliver(worker.rx.try_recv().unwrap(), || at)
                    .unwrap();
                assert_eq!(wire.try_recv().unwrap(), [0xf1, 2]);
                let mark = elapsed.map_or(last - Duration::from_nanos(1), |d| last + d);
                worker
                    .deliver(worker.rx.try_recv().unwrap(), || mark)
                    .unwrap();
                let expected = match elapsed {
                    None => Some(DriverIncident {
                        part: 1,
                        age_us: None,
                        issue: DriverIssue::Future,
                    }),
                    Some(v) if v >= limit => Some(DriverIncident {
                        part: 1,
                        age_us: Some(limit.as_micros() as u64),
                        issue: DriverIssue::Expired,
                    }),
                    _ => None,
                };
                assert_eq!(
                    wire.try_recv().ok(),
                    expected.is_none().then(|| vec![0xf1, 0x10])
                );
                assert_eq!(lease.valid(), expected.is_none());
                assert_eq!(lease.driver_incident(), expected);
                lease.revoke();
                let fresh = output.mtc_lease().unwrap();
                worker
                    .deliver(worker.rx.try_recv().unwrap(), || {
                        last + Duration::from_secs(1)
                    })
                    .unwrap();
                assert!(wire.try_recv().is_err() && fresh.valid());
                assert_eq!(lease.driver_incident(), expected);
                assert_eq!(fresh.driver_incident(), None);
                assert_eq!(output.stats().errors, u64::from(expected.is_some()));
            }
        }
    }

    #[test]
    fn clock_driver_checks_the_exact_exclusive_age_limit_at_playback() {
        let due = Instant::now();
        let ns = Duration::from_nanos(1);
        for limit in [
            ns,
            Duration::from_nanos(4_166_667),
            Duration::from_micros(20_001),
            MAX_CLOCK_AGE,
        ] {
            for (now, deliver) in [
                (due - ns, false),
                (due, true),
                (due + limit - ns, true),
                (due + limit, false),
                (due + limit + ns, false),
            ] {
                let (output, _) = Output::memory();
                let lease = output.clock_lease().unwrap();
                let ticket = lease.lease.0.ticket;
                let (mut script, wire) = scripted_output(&output);
                script
                    .deliver(Pending::clock(due, ticket, limit), || now)
                    .unwrap();
                assert_eq!(lease.valid(), deliver);
                assert_eq!(output.stats().packets, u64::from(deliver));
                assert_eq!(output.stats().bytes, u64::from(deliver));
                assert_eq!(output.stats().dropped, u64::from(!deliver));
                assert_eq!(output.stats().errors, u64::from(!deliver));
                assert_eq!(wire.try_recv().ok(), deliver.then_some(vec![0xf8]));
                assert!(output.check().is_ok());
                if !deliver {
                    // A second already-admitted order may have a fresh
                    // timestamp. Its old ticket is still irrevocably dead.
                    script
                        .deliver(Pending::clock(now, ticket, limit), || now)
                        .unwrap();
                    assert!(wire.try_recv().is_err());
                    assert_eq!(output.stats().dropped, 2);
                    assert_eq!(output.stats().errors, 1);
                    let next = output.clock_lease().unwrap();
                    script
                        .deliver(Pending::clock(now, next.lease.0.ticket, limit), || now)
                        .unwrap();
                    assert_eq!(wire.try_recv().unwrap(), [0xf8]);
                }
            }
        }
    }

    #[test]
    fn retiring_the_clock_during_the_last_age_check_preserves_its_replacement() {
        let due = Instant::now();
        let limit = Duration::from_millis(4);
        for expired in [false, true] {
            let (output, _) = Output::memory();
            let first = output.clock_lease().unwrap();
            let ticket = first.lease.0.ticket;
            let (mut script, wire) = scripted_output(&output);
            let replacement = std::cell::RefCell::new(None);
            script
                .deliver(Pending::clock(due, ticket, limit), || {
                    first.revoke();
                    replacement.replace(Some(output.clock_lease().unwrap()));
                    if expired {
                        due + limit
                    } else {
                        due
                    }
                })
                .unwrap();
            let next = replacement.into_inner().unwrap();
            assert!(next.valid());
            assert_eq!(output.stats().dropped, 1);
            assert_eq!(output.stats().errors, 0);
            assert!(wire.try_recv().is_err());
            script
                .deliver(Pending::clock(due, ticket, limit), || due + limit)
                .unwrap();
            assert!(next.valid());
            script
                .deliver(Pending::clock(due, next.lease.0.ticket, limit), || due)
                .unwrap();
            assert_eq!(wire.try_recv().unwrap(), [0xf8]);
            assert_eq!(output.stats().packets, 1);
            assert_eq!(output.stats().dropped, 2);
            assert_eq!(output.stats().errors, 0);
        }
    }

    #[test]
    fn rejected_clock_write_is_not_retried_and_preserves_a_healthy_port() {
        struct ScriptedClock(io::ErrorKind, usize);
        impl Sender for ScriptedClock {
            fn write(&mut self, _: &[u8]) -> io::Result<()> {
                panic!("ordinary retry path must not be used")
            }
            fn write_clock(&mut self) -> io::Result<()> {
                self.1 += 1;
                Err(self.0.into())
            }
            fn close(self) -> io::Result<()> {
                Ok(())
            }
        }

        let t = Instant::now();
        for (failure, terminal) in [
            (io::ErrorKind::WouldBlock, false),
            (io::ErrorKind::Interrupted, false),
            (io::ErrorKind::WriteZero, true),
            (io::ErrorKind::BrokenPipe, true),
        ] {
            let (output, _) = Output::memory();
            let lease = output.clock_lease().unwrap();
            let mut script = Playback {
                port: ScriptedClock(failure, 0),
                state: output.queue.state.clone(),
                rx: mpsc::channel().1,
            };
            let result =
                script.deliver(Pending::clock(t, lease.lease.0.ticket, MAX_CLOCK_AGE), || t);
            assert_eq!(result.is_err(), terminal);
            assert!(!lease.valid());
            assert_eq!(script.port.1, 1);
            assert_eq!(output.stats().packets, 0);
            assert_eq!(output.stats().dropped, 1);
            assert_eq!(output.stats().errors, 1);
            assert_eq!(output.check().is_err(), terminal);
            assert_eq!(output.clock_lease().is_err(), terminal);
        }
    }

    #[test]
    fn outstanding_pulses_are_cancelled_while_an_earlier_driver_call_is_blocked() {
        let (mut output, wire, unblock) = blocked();
        output.send(&[0xb0, 7, 12]).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), [0xb0, 7, 12]);
        let lease = output.clock_lease().unwrap();
        lease.pulse(Instant::now(), MAX_CLOCK_AGE).unwrap();
        lease.revoke();
        let next = output.lease().unwrap();
        next.send(Instant::now(), &[[0xc0, 3, 0]]).unwrap();
        unblock.send(()).unwrap();
        assert_eq!(wire.recv_timeout(OPEN).unwrap(), [0xc0, 3]);
        assert!(next.valid());
        let state = output.queue.state.clone();
        output.close().unwrap();
        assert_eq!(state.stats().packets, 2);
        assert_eq!(state.stats().dropped, 1);
        assert_eq!(state.stats().errors, 0);
        assert!(wire.recv_timeout(OPEN).unwrap().is_empty());
    }

    #[test]
    fn clock_queue_load_fails_fast_and_cannot_replay_into_a_new_ticket() {
        // A simulated native channel deliberately has no worker consuming
        // it. Inspect every order deterministically without waiting for a
        // real driver or for any wall-clock deadline to expire.
        let (tx, rx) = mpsc::sync_channel(super::super::CAPACITY);
        let progress = Arc::new(Progress::new());
        let state = Arc::<State>::default();
        let wake = Pulse {
            progress,
            thread: thread::current(),
        };
        let output = Output::new(state.clone(), super::super::Outbox::Native(tx, wake), None);
        let current = output.clock_lease().unwrap();
        let due = Instant::now();
        let admit = |ticket| {
            output
                .queue
                .admit_at(Pending::clock(due, ticket, MAX_CLOCK_AGE), || due)
        };
        for _ in 0..super::super::CAPACITY {
            admit(current.lease.0.ticket).unwrap();
        }
        assert_eq!(
            admit(current.lease.0.ticket),
            Err("file d’horloge MIDI saturée")
        );
        assert!(!current.valid());
        let replacement = output.clock_lease().unwrap();
        let (mut worker, wire) = scripted_output(&output);
        for pending in rx.try_iter() {
            assert!(pending.is_clock());
            assert_eq!(pending.message(0), [0xf8]);
            let now = pending.at;
            worker.deliver(pending, || now).unwrap();
        }
        assert_eq!(state.stats().dropped, super::super::CAPACITY as u64 + 1);
        assert_eq!(state.stats().errors, 1);
        assert!(wire.try_recv().is_err());
        assert!(replacement.valid());
        admit(replacement.lease.0.ticket).unwrap();
        let fresh = rx.try_recv().unwrap();
        let now = fresh.at;
        worker.deliver(fresh, || now).unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf8]);
    }

    #[test]
    fn close_of_a_silent_input_is_observable() {
        struct Idle(Arc<AtomicBool>);
        impl Driver for Idle {
            fn step(&mut self) -> io::Result<bool> {
                Ok(false)
            }
            fn close(self) -> io::Result<()> {
                self.0.store(true, Ordering::Release);
                Ok(())
            }
        }
        let released = Arc::new(AtomicBool::new(false));
        let done = released.clone();
        let worker = Worker::open(Arc::default(), move || Ok(Idle(done))).unwrap();
        worker.close().unwrap();
        assert!(released.load(Ordering::Acquire));
    }
}
