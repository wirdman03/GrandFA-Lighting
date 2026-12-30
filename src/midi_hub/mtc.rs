//! Explicit MIDI Time Code output. Keep all device work on the editor
//! and MIDI worker. The renderer contributes at most one monotonic sample
//! per frame with a nonblocking lock. It never opens, waits on or writes MIDI.
use super::{timer::Worker, Control, Listener, Result};

#[cfg(all(test, feature = "mtc-lab"))]
#[path = "mtc_phase.rs"]
pub(super) mod phase;

#[path = "mtc_start.rs"]
mod startup;

#[cfg(test)]
#[path = "mtc_tests.rs"]
mod checks;
#[cfg(test)]
#[path = "mtc_lab.rs"]
mod lab;
#[cfg(test)]
#[path = "mtc_stop.rs"]
mod stop_checks;
use lanterne::{
    engine::Engine,
    midi_native::{MtcFence, MtcLease},
    mtc_out::{Clock, Fault, Mode, Quarter, Rate, Status, WATCHDOG_US},
    timecode::Reference,
};
use std::{
    sync::{
        atomic::{AtomicU64, AtomicUsize, Ordering},
        mpsc::{self, Receiver, SyncSender},
        Arc, Mutex, MutexGuard,
    },
    time::{Duration, Instant},
};

#[derive(Clone, Copy, Debug)]
pub(crate) struct Sample {
    source: Reference,
    position: u64,
    ms: u64,
}

impl Sample {
    pub(crate) fn read(engine: &Engine, ms: u64) -> Self {
        let (source, position) = engine.timeline.output_reference(ms);
        Self {
            source,
            position,
            ms,
        }
    }

    pub(crate) fn block(&mut self) {
        self.source = Reference::Blocked;
    }

    fn label(self) -> &'static str {
        match self.source {
            Reference::Play => "PLAY",
            Reference::Still => "STILL",
            Reference::Blocked => "BLOCKED",
        }
    }

    fn micros(self) -> u64 {
        self.ms.saturating_mul(1000)
    }
}

struct Route {
    port: u16,
    generation: u64,
    lease: Option<MtcLease>,
}

impl Drop for Route {
    fn drop(&mut self) {
        if let Some(lease) = self.lease.take() {
            lease.revoke();
        }
    }
}

/// Counters are local to one explicitly authorised segment. STATUS keeps
/// its existing cumulative semantics across a RESUME.
#[derive(Clone, Copy, Default)]
struct Timing {
    admitted: u64,
    near: u64,
    latest: Option<(u8, u64)>,
    peak_us: u64,
    handoff_us: u64,
    driver: Option<lanterne::midi_native::DriverIncident>,
    refused: bool,
    #[cfg(test)]
    refusal: Option<(&'static str, Option<Instant>)>,
}

// Port number, opening generation and MTC segment. Never infer the
// identity of a retiring write from the current MIDI slot.
type Address = (u16, u64, u64);

enum Fence {
    Port(MtcFence),
    #[cfg(test)]
    Scripted(Arc<std::sync::atomic::AtomicBool>),
}

impl Fence {
    fn pending(&self) -> bool {
        match self {
            Self::Port(fence) => fence.pending(),
            #[cfg(test)]
            Self::Scripted(flag) => flag.load(Ordering::Acquire),
        }
    }
}

#[derive(Clone, Copy)]
struct Snapshot {
    pending: Option<Address>,
    status: Status,
    route: Option<(u16, u64)>,
    timing: Timing,
}

// At the normal 40 Hz render rate the source watchdog spans ten
// samples. Keep two slots in reserve. This never holds MIDI bytes.
const SAMPLE_LIMIT: usize = 12;

struct Source {
    active: AtomicU64,
    broken: AtomicU64,
    pending: AtomicUsize,
    send: SyncSender<(u64, Sample)>,
    // Only replaced at explicit START/RESUME, before publishing active.
    // A ticket is a weak reference to the port. Retiring the route still
    // invalidates every copy, including this emergency stop handle.
    stop: Mutex<Option<(u64, MtcLease)>>,
}

impl Source {
    fn arm(&self, generation: u64, lease: &MtcLease) {
        *self.stop.lock().unwrap_or_else(|e| e.into_inner()) = Some((generation, lease.clone()));
        self.active.store(generation, Ordering::Release);
    }

    fn defer(&self, generation: u64, sample: Sample) {
        if sample.source == Reference::Play && self.send.try_send((generation, sample)).is_ok() {
            // A single renderer publishes only complete messages. The timer
            // need never probe an empty channel or a send still in progress.
            self.pending.fetch_add(1, Ordering::Release);
        } else {
            self.reject(generation);
        }
    }

    fn reject(&self, generation: u64) {
        self.broken.fetch_max(generation, Ordering::Release);
        // Exclude subsequent samples immediately, even when the timer is
        // in the middle of a handoff. A stale notice cannot unpublish a new run.
        let _ = self
            .active
            .compare_exchange(generation, 0, Ordering::AcqRel, Ordering::Relaxed);
        // Never wait in the renderer. While START is replacing an earlier
        // stop handle the preceding ticket is already withdrawn.
        if let Ok(stop) = self.stop.try_lock() {
            if let Some((g, ticket)) = stop.as_ref() {
                if *g == generation {
                    ticket.revoke();
                }
            }
        }
    }
}

struct References {
    source: Arc<Source>,
    queued: Receiver<(u64, Sample)>,
}

impl Default for References {
    fn default() -> Self {
        let (send, queued) = mpsc::sync_channel(SAMPLE_LIMIT);
        let source = Arc::new(Source {
            active: AtomicU64::new(0),
            broken: AtomicU64::new(0),
            pending: AtomicUsize::new(0),
            send,
            stop: Mutex::new(None),
        });
        Self { source, queued }
    }
}

impl References {
    // Consumption is serialized by the transport lock.
    fn take(&self) -> Option<(u64, Sample)> {
        if self.source.pending.load(Ordering::Acquire) == 0 {
            return None;
        }
        let measured = self.queued.try_recv().ok()?;
        self.source.pending.fetch_sub(1, Ordering::Relaxed);
        Some(measured)
    }
}

#[derive(Default)]
struct Transport {
    // One-shot handshake. No lease or render reference is published here.
    starting: Option<SyncSender<()>>,
    // Same instant as the renderer. Converting a position to this grid
    // preserves its integer-ms rounding, independent of command latency.
    epoch: Option<Instant>,
    route: Option<Route>,
    retiring: Option<(Address, Fence)>,
    // One validated opaque key, never a handle. This still identifies an
    // endpoint after the editor has deleted or reassigned its MIDI slot.
    destination: Option<Box<str>>,
    clock: Clock,
    timing: Timing,
    references: References,
    #[cfg(all(test, feature = "mtc-lab"))]
    phase: Option<Arc<phase::Trace>>,
}

impl Transport {
    fn unpublish(&self) {
        self.references.source.active.store(0, Ordering::Release);
    }

    fn retire(&mut self) {
        #[cfg(all(test, feature = "mtc-lab"))]
        let phase = self.phase.take();
        #[cfg(all(test, feature = "mtc-lab"))]
        if let Some(p) = &phase {
            p.retire(self.clock.status());
        }
        self.unpublish();
        #[cfg(all(test, feature = "mtc-lab"))]
        if let Some(p) = &phase {
            p.mark(phase::Edge::Hidden);
        }
        if let Some(route) = &mut self.route {
            if let Some(fence) = route.lease.take().and_then(|ticket| {
                #[cfg(all(test, feature = "mtc-lab"))]
                if let Some(p) = &phase {
                    p.mark(phase::Edge::Fence);
                }
                let fence = ticket.retire();
                #[cfg(all(test, feature = "mtc-lab"))]
                if let Some(p) = &phase {
                    p.fenced(fence.as_ref());
                }
                self.timing.driver = ticket.driver_incident();
                fence
            }) {
                let address = (route.port, route.generation, self.clock.generation());
                self.retiring = Some((address, Fence::Port(fence)));
            }
        }
        if self.retiring.is_none() {
            self.destination = None;
        }
        #[cfg(all(test, feature = "mtc-lab"))]
        if let Some(p) = phase {
            p.retired(self.timing.driver);
        }
    }

    fn pending(&mut self) -> Option<Address> {
        let (address, fence) = self.retiring.as_ref()?;
        if fence.pending() {
            return Some(*address);
        }
        self.retiring = None;
        self.destination = None;
        None
    }

    fn require_idle(&mut self) -> Result<()> {
        if let Some((port, lease, segment)) = self.pending() {
            return Err(format!(
                "écriture MTC encore engagée sur {port}:{lease}:{segment}"
            ));
        }
        Ok(())
    }

    fn stop(&mut self) {
        // A second OFF (including an emergency stop after port removal)
        // must leave a possibly irrevocable write visible.
        self.retire();
        self.route = None;
        self.clock.stop();
        self.timing = Timing::default();
    }

    fn begin(&mut self, rate: Option<Rate>, sample: Sample, now: u64, route: Route) -> Result<()> {
        self.require_idle()?;
        self.clock
            .from_render_sample(rate, sample.position, sample.ms, now)
            .map_err(|e| e.to_string())?;
        self.timing = Timing::default();
        self.route = Some(route);
        self.observe(sample); // arm watchdog before first quarter
        if let Some(ticket) = self.route.as_ref().and_then(|r| r.lease.as_ref()) {
            // A sample racing a previous stop may still arrive. Remove
            // residual traffic before publication and also filter on read.
            for _ in 0..SAMPLE_LIMIT {
                if self.references.take().is_none() {
                    break;
                }
            }
            if self.clock.mode() == Mode::Running {
                self.references.source.arm(self.clock.generation(), ticket);
            }
        }
        Ok(())
    }

    fn measurements(&mut self) {
        if self.clock.mode() != Mode::Running {
            return;
        }
        let generation = self.clock.generation();
        for _ in 0..SAMPLE_LIMIT {
            let Some((g, sample)) = self.references.take() else {
                break;
            };
            if g == generation {
                self.observe(sample);
            }
        }
        if self.references.source.broken.load(Ordering::Acquire) == generation {
            self.clock.lose_reference(generation);
            self.withdraw_on_loss();
        }
    }

    fn observe(&mut self, sample: Sample) {
        if self.clock.mode() != Mode::Running {
            return;
        }
        let g = self.clock.generation();
        if sample.source == Reference::Play {
            let _ = self.clock.observe(g, sample.position, sample.micros());
        } else {
            self.clock.lose_reference(g);
        }
        self.withdraw_on_loss();
    }

    fn withdraw_on_loss(&self) {
        if self.clock.mode() == Mode::Lost {
            #[cfg(all(test, feature = "mtc-lab"))]
            if let Some(p) = &self.phase {
                p.mark(phase::Edge::Lost);
            }
            self.unpublish();
            // A queued quarter may be pending at the port. Do not wait
            // for the next timer turn to withdraw its write authority.
            // The editor or timer, not the renderer, releases the route.
            if let Some(lease) = self.route.as_ref().and_then(|r| r.lease.as_ref()) {
                #[cfg(all(test, feature = "mtc-lab"))]
                if let Some(p) = &self.phase {
                    p.mark(phase::Edge::Revoke);
                }
                lease.revoke();
                #[cfg(all(test, feature = "mtc-lab"))]
                if let Some(p) = &self.phase {
                    p.mark(phase::Edge::Revoked);
                }
            }
        }
    }

    fn update(&mut self) {
        self.measurements();
        if self.clock.mode() == Mode::Running
            && !self
                .route
                .as_ref()
                .and_then(|r| r.lease.as_ref())
                .is_some_and(MtcLease::valid)
        {
            self.clock.fail(self.clock.generation());
        }
        if self.clock.mode() == Mode::Lost {
            self.retire();
        }
    }

    // The first pair can be almost 84 ms away. Some virtual timers coalesce
    // a long first sleep, before any adaptive protection can have learned
    // about the delay. Only advance the worker's wake, never Clock's due time.
    fn next_wake_us(&self, now: u64) -> Option<u64> {
        let due = self.clock.deadline_us()?;
        if self.clock.status().latest.is_some() {
            return Some(due);
        }
        // Leave 12 ms after a long sleep. In the tail, use short blocking
        // sleeps (< 6 ms) down to a final wait of at most 4 ms. At most five
        // waits before part 0 if each completes without an interruption.
        let left = due.saturating_sub(now);
        Some(match left {
            16_000.. => due - 12_000,
            4_001.. => now + left / 3,
            _ => due,
        })
    }

    fn poll_at(&mut self, now: u64, submit: impl FnOnce(&MtcLease, Quarter) -> (bool, u64)) {
        let Some(lease) = self.route.as_ref().and_then(|r| r.lease.as_ref()) else {
            return;
        };
        let Some(due) = self.clock.deadline_us() else {
            return;
        };
        let result = self.clock.poll(now, |q| {
            let (ok, elapsed_us) = submit(lease, q);
            self.timing.handoff_us = self.timing.handoff_us.max(elapsed_us);
            self.timing.refused = !ok;
            ok
        });
        // Clock checks the watchdog first. Only these outcomes refer to
        // a quarter, never to an earlier reference deadline or a pre-wake.
        if matches!(result, Ok(Some(_)) | Err(Fault::Late | Fault::Output)) {
            let age = now.saturating_sub(due);
            let t = &mut self.timing;
            t.latest = Some(((t.admitted % 8) as u8, age));
            t.peak_us = t.peak_us.max(age);
            if let Ok(Some(q)) = result {
                t.admitted = t.admitted.saturating_add(1);
                if age >= q.timeout_us.div_ceil(2) {
                    t.near = t.near.saturating_add(1);
                }
            }
        }
        self.update();
    }

    fn poll(&mut self) -> Option<Instant> {
        if let Some(ready) = self.starting.take() {
            // First poll after the worker has initialized its waiting backend.
            // Late readiness after cancellation never authorizes a quarter.
            let _ = ready.try_send(());
            return None;
        }
        self.update();
        let epoch = self.epoch?;
        let micros = || epoch.elapsed().as_micros().min(u128::from(u64::MAX)) as u64;
        #[cfg(test)]
        let mut refusal = None;
        let now = micros();
        self.poll_at(now, |lease, q| {
            let ok = epoch
                .checked_add(Duration::from_micros(q.due_us))
                .is_some_and(|due| {
                    let limit = Duration::from_micros(q.timeout_us);
                    #[cfg(test)]
                    {
                        refusal = lease.quarter_observed(due, limit, q.bytes).err();
                        refusal.is_none()
                    }
                    #[cfg(not(test))]
                    lease.quarter(due, limit, q.bytes).is_ok()
                });
            (ok, micros().saturating_sub(now))
        });
        #[cfg(test)]
        if refusal.is_some() {
            self.timing.refusal = refusal;
        }
        let us = self.next_wake_us(now)?;
        let at = epoch.checked_add(Duration::from_micros(us));
        if at.is_none() {
            self.clock.fail(self.clock.generation());
            self.update();
        }
        at
    }

    fn now_us(&self) -> Result<u64> {
        let epoch = self.epoch.ok_or("origine temporelle absente")?;
        epoch
            .elapsed()
            .as_micros()
            .try_into()
            .map_err(|_| "horloge MTC hors limites".into())
    }

    fn check(&mut self, sample: Sample, generation: u64, expected: Mode) -> Result<()> {
        self.update();
        if self.clock.mode() != expected || self.clock.generation() != generation {
            return Err("état ou génération MTC périmés".into());
        }
        self.require_idle()?;
        let at = self
            .epoch
            .and_then(|t| t.checked_add(Duration::from_millis(sample.ms)))
            .ok_or("origine temporelle absente")?;
        if at.elapsed().as_micros() >= u128::from(WATCHDOG_US) {
            return Err("relevé de frise trop ancien".into());
        }
        Ok(())
    }

    fn snapshot(&mut self, sample: Sample) -> Snapshot {
        if self.clock.mode() == Mode::Running && sample.source != Reference::Play {
            self.clock.lose_reference(self.clock.generation());
        }
        self.update(); // revoke before capturing any LOST response
        Snapshot {
            pending: self.pending(),
            status: self.clock.status(),
            route: self.route.as_ref().map(|r| (r.port, r.generation)),
            timing: self.timing,
        }
    }
}

impl Snapshot {
    fn identity(self) -> (String, String) {
        self.route.map_or_else(
            || ("-".into(), "-".into()),
            |(port, generation)| (port.to_string(), generation.to_string()),
        )
    }

    fn report(self, sample: Sample, transport: u64) -> String {
        let s = self.status;
        let (port, generation) = self.identity();
        format!(
            "state={} generation={} port={port} lease={generation} rate={} source={} transport={transport} position_ms={} quarters={} losses={} max_late_us={} drift_us={} fault={}",
            s.mode.name(), s.generation, s.rate.map_or("-", Rate::name), sample.label(),
            sample.position, s.sent, s.losses, s.max_late_us,
            s.observed.map_or_else(|| "-".into(), |s|s.drift_us.to_string()),
            s.fault.map_or("-", |f|f.name())
        )
    }

    fn response(self, op: &str, tag: u64, sample: Sample, transport: u64) -> String {
        let mut report = if op == "DIAG" {
            self.diagnostic(transport)
        } else {
            self.report(sample, transport)
        };
        if matches!(op, "STATUS" | "OFF") {
            if let Some((port, lease, segment)) = self.pending {
                report.push_str(&format!(" pending={port}:{lease}:{segment}"));
            }
        }
        format!("MTCOUT {op} #{tag} {report}")
    }

    fn driver_fields(self) -> String {
        let timing = self.timing;
        if self.status.mode == Mode::Lost
            && self.status.fault == Some(Fault::Output)
            && timing.admitted > 0
            && !timing.refused
        {
            if let Some(d) = timing.driver {
                let age = d.age_us.map_or_else(|| "-".to_owned(), |v| v.to_string());
                return format!(
                    " driver={} driver_part={} driver_age_us={age}",
                    d.issue.name(),
                    d.part
                );
            }
        }
        " driver=- driver_part=- driver_age_us=-".to_owned()
    }

    fn diagnostic(self, transport: u64) -> String {
        let s = self.status;
        let t = self.timing;
        let (port, generation) = self.identity();
        let (part, age) = t.latest.map_or_else(
            || ("-".into(), "-".into()),
            |(part, age)| (part.to_string(), age.to_string()),
        );
        let stage = match s.fault {
            None => "-",
            Some(Fault::Late) => "CHECK",
            Some(Fault::Output) if s.mode == Mode::Off => "LOCATE",
            Some(Fault::Output) if t.refused => "SUBMIT",
            Some(Fault::Output) => "LEASE",
            Some(Fault::Reference | Fault::Jump) => "SOURCE",
            Some(_) => "CLOCK",
        };
        format!(
            "state={} generation={} port={port} lease={generation} rate={} transport={transport} limit_us={} admitted={} near={} part={part} age_us={age} peak_us={} handoff_us={} stage={stage} fault={}",
            s.mode.name(), s.generation, s.rate.map_or("-", Rate::name),
            s.rate.map_or(0, Rate::timeout_us), t.admitted, t.near, t.peak_us, t.handoff_us,
            s.fault.map_or("-", |f|f.name())
        )
    }
}

type Cell = Arc<Mutex<Transport>>;

enum Timer {
    Worker(Worker),
    #[cfg(test)]
    Scripted,
}

pub(super) struct Controller {
    shared: Cell,
    worker: Option<Timer>,
}

pub(super) struct Observer {
    cell: Cell,
    source: Arc<Source>,
}

pub(super) fn pair() -> (Controller, Observer) {
    let state = Transport::default();
    let source = state.references.source.clone();
    let cell = Arc::new(Mutex::new(state));
    (
        Controller {
            shared: cell.clone(),
            worker: None,
        },
        Observer { cell, source },
    )
}

impl Controller {
    fn lock(&self) -> MutexGuard<'_, Transport> {
        self.shared.lock().unwrap_or_else(|p| p.into_inner())
    }

    pub(super) fn port(&self) -> Option<u16> {
        self.lock().route.as_ref().map(|r| r.port)
    }

    // Editor only. None means a competing MIDI master, independent of
    // endpoint. Otherwise compare the exact physical ID, not a slot number.
    pub(super) fn retiring(&self, id: Option<&str>) -> bool {
        let mut state = self.lock();
        state.pending().is_some() && id.is_none_or(|key| state.destination.as_deref() == Some(key))
    }

    fn kick(&self) {
        if let Some(Timer::Worker(w)) = &self.worker {
            w.kick();
        }
    }

    // The timer may have less than half a quarter left. Never hold
    // its mutex or delay a wake throughout formatting and allocation.
    fn capture(&self, op: &str, sample: Sample) -> Snapshot {
        let snapshot = self.lock().snapshot(sample);
        if !matches!(op, "STATUS" | "DIAG") {
            self.kick();
        }
        snapshot
    }
}

impl Drop for Controller {
    fn drop(&mut self) {
        self.lock().stop();
        if let Some(Timer::Worker(w)) = self.worker.take() {
            w.finish();
        }
    }
}

impl Listener {
    pub fn mtc_epoch(&self, epoch: Instant) {
        // Set once before entering the render loop.
        self.mtc.cell.lock().unwrap().epoch.get_or_insert(epoch);
    }

    pub fn observe_mtc(&self, engine: &Engine, ms: u64) {
        let Observer { cell, source } = &self.mtc;
        let generation = source.active.load(Ordering::Acquire);
        if generation == 0 {
            return;
        }
        let sample = Sample::read(engine, ms);
        #[cfg(all(test, feature = "mtc-lab"))]
        phase::mark(phase::Edge::Observe);
        if let Ok(mut state) = cell.try_lock() {
            #[cfg(all(test, feature = "mtc-lab"))]
            phase::mark(phase::Edge::Direct);
            if state.clock.generation() == generation {
                state.measurements();
                state.observe(sample);
            }
        } else if source.active.load(Ordering::Acquire) == generation {
            #[cfg(all(test, feature = "mtc-lab"))]
            phase::mark(phase::Edge::Deferred);
            source.defer(generation, sample);
        }
        #[cfg(all(test, feature = "mtc-lab"))]
        phase::mark(phase::Edge::Observed);
    }
}

fn number(raw: &str) -> Result<u64> {
    if raw.len() > 20 || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err("entier MTC invalide".into());
    }
    raw.parse().map_err(|_| "entier MTC invalide".into())
}

fn check_line(cmd: &str) -> Result<()> {
    if !cmd.is_ascii() || cmd.len() > 4096 || cmd.bytes().any(|b| b.is_ascii_control()) {
        return Err("MTCOUT ligne invalide".into());
    }
    Ok(())
}

fn request_tag(raw: &str) -> Result<u64> {
    number(raw)
        .ok()
        .filter(|&n| n > 0)
        .ok_or_else(|| "MTCOUT identifiant attendu".into())
}

// Only an acknowledgement remains after revocation. No route, key or lease
// survives here. An old reply cannot stop or sample a replacement segment.
pub(crate) struct Stopped {
    tag: u64,
    generation: u64,
}

impl Stopped {
    pub(crate) fn report(
        self,
        control: &Control,
        transport: u64,
        sample: Sample,
    ) -> Result<String> {
        let snapshot = {
            let mut state = control.mtc.lock();
            if state.clock.generation() != self.generation || state.clock.mode() != Mode::Off {
                return Err(format!("MTCOUT OFF #{} génération MTC périmée", self.tag));
            }
            state.snapshot(sample)
        };
        Ok(snapshot.response("OFF", self.tag, sample, transport))
    }
}

fn expect_transport(raw: &str, transport: u64) -> Result<()> {
    if number(raw)? != transport || transport == u64::MAX {
        return Err("frise modifiée, relire la position".into());
    }
    Ok(())
}

impl Control {
    pub fn sending_mtc(&self) -> bool {
        self.mtc.port().is_some()
    }

    pub fn stop_mtc(&self) {
        self.mtc.lock().stop();
        self.mtc.kick();
    }

    pub(crate) fn take_mtc_stop(&self, cmd: &str) -> Result<Option<Stopped>> {
        #[cfg(all(test, feature = "mtc-lab"))]
        phase::mark(phase::Edge::Parse);
        let mut fields = cmd.split_ascii_whitespace();
        if fields.next() != Some("MTCOUT") || fields.next() != Some("OFF") {
            return Ok(None);
        }
        check_line(cmd)?;
        let (tag, expected) = match fields.next() {
            None => (0, None),
            Some(raw) => {
                let tag = request_tag(raw)?;
                let (Some(value), None) = (fields.next(), fields.next()) else {
                    return Err(format!("MTCOUT OFF #{tag} arguments MTC incorrects"));
                };
                let expected = number(value).map_err(|e| format!("MTCOUT OFF #{tag} {e}"))?;
                (tag, Some(expected))
            }
        };
        #[cfg(all(test, feature = "mtc-lab"))]
        phase::mark(phase::Edge::Parsed);
        let generation = {
            #[cfg(all(test, feature = "mtc-lab"))]
            phase::mark(phase::Edge::Lock);
            let mut state = self.mtc.lock();
            #[cfg(all(test, feature = "mtc-lab"))]
            phase::mark(phase::Edge::Locked);
            let generation = state.clock.generation();
            if expected.is_some_and(|n| n != generation) {
                return Err(format!("MTCOUT OFF #{tag} génération MTC périmée"));
            }
            #[cfg(all(test, feature = "mtc-lab"))]
            phase::mark(phase::Edge::Stop);
            state.stop();
            #[cfg(all(test, feature = "mtc-lab"))]
            phase::mark(phase::Edge::Stopped);
            #[cfg(all(test, feature = "mtc-lab"))]
            phase::mark(phase::Edge::Unlock);
            generation
        };
        #[cfg(all(test, feature = "mtc-lab"))]
        phase::mark(phase::Edge::Unlocked);
        self.mtc.kick();
        Ok(Some(Stopped { tag, generation }))
    }

    fn check_mtc_target(&self, port: u16, lease: u64) -> Result<()> {
        if self.master().is_some() || self.conducting() {
            return Err("autre maître MIDI actif".into());
        }
        let (key, _) = self.reservable(port, lease)?;
        if self
            .locked()
            .iter()
            .flatten()
            .any(|s| s.device.is_some() && s.id.as_ref() == key)
        {
            return Err("sortie MTC identique à une entrée active".into());
        }
        Ok(())
    }

    fn check_mtc_start(
        &self,
        sample: Sample,
        port: u16,
        output: u64,
        generation: u64,
        rate: Option<Rate>,
    ) -> Result<Mode> {
        if sample.source != Reference::Play {
            return Err("lecture interne à vitesse réelle requise".into());
        }
        self.check_mtc_target(port, output)?;
        let expected = if rate.is_some() {
            Mode::Off
        } else {
            Mode::Lost
        };
        let mut state = self.mtc.lock();
        if state.starting.is_some() {
            return Err("horloge MTC en préparation".into());
        }
        state.check(sample, generation, expected)?;
        Ok(expected)
    }

    fn start_mtc(
        &mut self,
        sample: Sample,
        port: u16,
        output: u64,
        generation: u64,
        rate: Option<Rate>,
    ) -> Result<()> {
        let expected = self.check_mtc_start(sample, port, output, generation, rate)?;
        let (key, device) = self.target(port, output)?;
        let destination = Box::<str>::from(key);
        let route = Route {
            port,
            generation: output,
            lease: Some(device.mtc_lease()?),
        };
        // Direct unit/bench callers already supply their own clock anchor.
        // Every production activation goes through the editor's handshake.
        #[cfg(test)]
        if self.mtc.worker.is_none() {
            self.mtc.spawn_timer()?;
        }
        let mut state = self.mtc.lock();
        if self.mtc.worker.is_none() || state.starting.is_some() {
            return Err("horloge MTC non prête".into());
        }
        state.check(sample, generation, expected)?;
        let now = state.now_us()?;
        state.begin(rate, sample, now, route)?;
        state.destination = Some(destination);
        Ok(())
    }

    fn locate_mtc(
        &mut self,
        sample: Sample,
        port: u16,
        lease: u64,
        generation: u64,
        rate: Rate,
        wanted: u64,
    ) -> Result<()> {
        if sample.source != Reference::Still || sample.position != wanted {
            return Err("repérage réservé à la position immobile confirmée".into());
        }
        self.check_mtc_target(port, lease)?;
        let mut state = self.mtc.lock();
        state.check(sample, generation, Mode::Off)?;
        let target = self.targets.get_mut(&port).ok_or("sortie MTC absente")?;
        let output = target.device.as_mut().ok_or("sortie MTC absente")?;
        let mut fault = None;
        let admitted = state.now_us()?;
        let result = state.clock.locate(rate, wanted, admitted, |full| {
            fault = output.mtc_locate(full.bytes).err();
            fault.is_none()
        });
        if let Some(error) = fault {
            if let Some(fence) = output.mtc_pending() {
                let address = (port, lease, state.clock.generation());
                state.destination = Some(Box::from(target.id.as_str()));
                state.retiring = Some((address, Fence::Port(fence)));
            }
            return Err(match error.kind() {
                std::io::ErrorKind::Unsupported => "repérage SysEx non disponible avec ce pilote",
                std::io::ErrorKind::WouldBlock => "sortie déjà réservée",
                _ => "remise du repérage MTC non confirmée",
            }
            .into());
        }
        result.map(|_| ()).map_err(|e| e.to_string())
    }

    fn apply_mtc(&mut self, op: &str, args: &[&str], transport: u64, sample: Sample) -> Result<()> {
        match (op, args) {
            ("STATUS" | "DIAG", []) | ("DIAG", ["DRIVER"]) | ("STATUS", ["GRID"]) => Ok(()),
            ("RESUME", [generation, stamp]) => {
                expect_transport(stamp, transport)?;
                let generation = number(generation)?;
                let (port, lease) = {
                    let state = self.mtc.lock();
                    let route = state.route.as_ref().ok_or("aucune sortie à reprendre")?;
                    (route.port, route.generation)
                };
                self.start_mtc(sample, port, lease, generation, None)
            }
            ("START" | "LOCATE", [_, _, _, _, _, _, extra @ ..]) => {
                let (port, lease, generation, rate) = self.mtc_opening(&args[..6], transport)?;
                match (op, extra) {
                    ("START", []) => self.start_mtc(sample, port, lease, generation, Some(rate)),
                    ("LOCATE", [wanted]) => {
                        self.locate_mtc(sample, port, lease, generation, rate, number(wanted)?)
                    }
                    _ => Err("arguments MTC incorrects".into()),
                }
            }
            _ => Err("arguments MTC incorrects".into()),
        }
    }

    #[cfg(test)]
    pub fn mtc_command(&mut self, cmd: &str, transport: u64, sample: Sample) -> Result<String> {
        self.mtc_command_at(cmd, transport, sample, None)
    }

    pub fn mtc_command_at(
        &mut self,
        cmd: &str,
        transport: u64,
        sample: Sample,
        probe: Option<Instant>,
    ) -> Result<String> {
        if let Some(stopped) = self.take_mtc_stop(cmd)? {
            return stopped.report(self, transport, sample);
        }
        check_line(cmd)?;
        let words = cmd.split_ascii_whitespace().collect::<Vec<_>>();
        let ["MTCOUT", op @ ("STATUS" | "DIAG" | "START" | "RESUME" | "LOCATE"), raw, args @ ..] =
            words.as_slice()
        else {
            return Err("MTCOUT commande ou identifiant invalide".into());
        };
        let tag = request_tag(raw)?;
        self.apply_mtc(op, args, transport, sample)
            .map_err(|e| format!("MTCOUT {op} #{tag} {e}"))?;
        let snapshot = self.mtc.capture(op, sample);
        let mut answer = snapshot.response(op, tag, sample, transport);
        if *op == "DIAG" && args == ["DRIVER"] {
            answer.push_str(&snapshot.driver_fields());
        } else if *op == "STATUS" && args == ["GRID"] {
            // Never transfer a machine timestamp or infer an exact time
            // from the round trip. Both durations have the same right edge.
            let epoch = self.mtc.lock().epoch;
            let end = Instant::now();
            let timing = probe.and_then(|begin| {
                let tick = epoch?.checked_add(Duration::from_millis(sample.ms))?;
                let age = end.checked_duration_since(tick)?.as_nanos();
                let span = end.checked_duration_since(begin)?.as_nanos();
                if age >= span + 1_000_000 || span.max(age) > u128::from(u64::MAX) {
                    return None;
                }
                Some((age, span))
            });
            let (age, span) = timing
                .ok_or_else(|| format!("MTCOUT STATUS #{tag} mesure de grille indisponible"))?;
            answer.push_str(&format!(" grid_age_ns={age} probe_ns={span}"));
        }
        Ok(answer)
    }
}
