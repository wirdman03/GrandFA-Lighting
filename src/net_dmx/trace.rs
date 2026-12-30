//! Opt-in diagnostics for unicast loopback tests. No desk protocol, payload,
//! endpoint address or filesystem path. Storage is reserved by the editor.
//! One writer for each ring. The render thread never waits for the consumer.
use super::*;
use std::io::Write;
use std::sync::atomic::Ordering::{Acquire, Relaxed, Release};

const ROWS: usize = 32;
const SLOW_US: u64 = 2_000; // Observation only, never a scheduling decision.
fn us(d: Duration) -> u64 {
    d.as_micros().min(u128::from(u64::MAX)) as u64
}
fn read(v: &AtomicU64) -> u64 {
    v.load(Relaxed)
}
fn inc(v: &AtomicU64) {
    // Single-writer counters. No CAS/retry loop on the render thread.
    v.store(read(v).saturating_add(1), Relaxed)
}
fn peak(v: &AtomicU64, n: u64) {
    if n > read(v) {
        v.store(n, Relaxed);
    }
}
fn delta(end: u64, start: u64) -> u64 {
    if start == 0 {
        0
    } else {
        end.saturating_sub(start)
    }
}

macro_rules! metrics {
    ($($name:ident),+ $(,)?) => {
        #[derive(Default)]
        struct Metrics { $($name: AtomicU64,)+ }
        impl Metrics {
            fn write(&self, w: &mut impl Write) -> io::Result<()> {
                $(
                    let n = read(&self.$name);
                    let metric = if stringify!($name).starts_with("min_") { n.saturating_sub(1) } else { n };
                    write!(w, concat!(" ", stringify!($name), "={}"), metric)?;
                )+
                Ok(())
            }
        }
    };
}
metrics!(
    max_render_us,
    max_publish_us,
    max_signal_us,
    max_unpark_us,
    min_frame_gap_us,
    max_frame_gap_us,
    max_frame_gap_job,
    max_frame_gap_end_us,
    min_ready_gap_us,
    max_ready_gap_us,
    max_replaced_age_us,
    max_replaced_wait_us,
    before_origin,
    not_newer,
    turns,
    max_turn_gap_us,
    max_sleep_us,
    max_oversleep_us,
    period_gates,
    rearm_gates,
    try_busy,
    future,
    expired,
    unordered,
    stalls,
    max_to_seen_us,
    max_wake_us,
    wake_samples,
    max_after_due_us,
    max_prepare_us,
    max_tx_us,
    max_write_us,
    max_work_us,
    would_block,
    interrupted,
    partial,
    send_error,
    slow,
);

macro_rules! labels {
    ($enum:ident, $($id:ident => $name:literal),+ $(,)?) => {
        #[derive(Clone, Copy)]
        pub(super) enum $enum { $($id,)+ }
        impl $enum {
            fn name(n: u64) -> &'static str {
                $(if n == Self::$id as u64 { return $name; })+
                "unknown"
            }
        }
    };
}
labels!(Kind, Replace=>"replace", Busy=>"busy", Origin=>"origin", Order=>"order",
        Stale=>"stale", Duplicate=>"duplicate", Stall=>"stall", Write=>"write",
        Fault=>"fault", After=>"after_replace", Slow=>"slow", Peak=>"peak");
labels!(Phase, Init=>"init", Park=>"park", Awake=>"awake", Output=>"output",
        Drain=>"drain", Discovery=>"discovery", Send=>"send", End=>"end", Moving=>"moving");

// Recording is pure scalar storage. Workers and the renderer never format
// text, allocate, block, or share a ring writer. The report is read at exit.
macro_rules! fields {
    ($($name:ident),+ $(,)?) => {
        #[derive(Default,Clone,Copy)]
        pub(super) struct Event { $($name: u64,)+ }
        #[derive(Default)]
        struct Saved { $($name: AtomicU64,)+ }
        impl Saved {
            fn store(&self, event: Event) {
                $(self.$name.store(event.$name, Relaxed);)+
            }
            fn load(&self) -> Event {
                Event { $($name: read(&self.$name),)+ }
            }
            fn write(&self, w: &mut impl Write) -> io::Result<()> {
                $(write!(w, concat!(" ", stringify!($name), "={}"), read(&self.$name))?;)+
                Ok(())
            }
        }
    };
}
fields!(
    job,
    frame_us,
    ready_us,
    signal_us,
    signalled_us,
    render_us,
    publish_us,
    frame_gap_us,
    ready_gap_us,
    replaced,
    decision_us,
    victim_frame_us,
    victim_ready_us,
    victim_signal_us,
    victim_signalled_us,
    victim_seen_us,
    victim_age_us,
    victim_wait_us,
    phase_us,
    phase_slot,
    gate_us,
    gate_reason,
    eligible_us,
    turn_us,
    turn_gap_us,
    visit_us,
    seen_us,
    seen_wake_us,
    seen_park_us,
    period,
    rearm,
    busy,
    future,
    park_us,
    request_us,
    wake_us,
    oversleep_us,
    age_us,
    after_due_us,
    take_us,
    first_send_us,
    tx_us,
    writes,
    done_us,
);

#[derive(Default)]
struct Entry {
    kind: AtomicU64,
    phase: AtomicU64,
    data: Saved,
}
impl Entry {
    fn store(&self, kind: Kind, phase: u64, event: Event) {
        self.kind.store(kind as u64, Relaxed);
        self.phase.store(phase, Relaxed);
        self.data.store(event);
    }
    fn write(&self, w: &mut impl Write, key: &str) -> io::Result<()> {
        write!(
            w,
            "DMXTRACE v=1 type=event {key} kind={} phase={}",
            Kind::name(read(&self.kind)),
            Phase::name(read(&self.phase))
        )?;
        self.data.write(w)?;
        writeln!(w)
    }
}

struct Ring {
    total: AtomicU64,
    entries: Box<[Entry]>,
}
impl Default for Ring {
    fn default() -> Self {
        Self {
            total: AtomicU64::new(0),
            entries: (0..ROWS).map(|_| Entry::default()).collect(),
        }
    }
}
impl Ring {
    fn record(&self, kind: Kind, phase: u64, event: Event) {
        let n = read(&self.total);
        if n != u64::MAX {
            self.entries[(n % ROWS as u64) as usize].store(kind, phase, event);
            self.total.store(n + 1, Relaxed);
        }
    }
    fn write(&self, w: &mut impl Write, key: &str) -> io::Result<u64> {
        let n = read(&self.total);
        let start = n.saturating_sub(ROWS as u64);
        for i in start..n {
            self.entries[(i % ROWS as u64) as usize].write(w, key)?;
        }
        Ok(n - start)
    }
}

// One cursor per socket, including time spent on a different output. Pack
// phase, slot and timestamp in ONE atomic observation at replacement.
pub(super) struct Timeline {
    origin: Instant,
    phase: AtomicU64,
    parked: AtomicU64,
    requested: AtomicU64,
    awake: AtomicU64,
}
impl Timeline {
    pub(super) fn new(origin: Instant) -> Self {
        Self {
            origin,
            phase: AtomicU64::new(0),
            parked: AtomicU64::new(0),
            requested: AtomicU64::new(0),
            awake: AtomicU64::new(0),
        }
    }
    fn stamp(&self, at: Instant) -> u64 {
        us(at.saturating_duration_since(self.origin)).saturating_add(1)
    }
    pub(super) fn mark(&self, phase: Phase, slot: usize, at: Instant) {
        // 55 bits of microseconds exceed a millennium.
        let t = self.stamp(at).min(u64::MAX >> 9);
        self.phase
            .store((t << 9) | ((slot as u64) << 4) | phase as u64, Release);
    }
    fn transitioning(&self) {
        self.phase.store(Phase::Moving as u64, Relaxed);
        std::sync::atomic::fence(Release);
    }
    pub(super) fn park(&self, delay: Duration, at: Instant) {
        self.transitioning();
        self.parked.store(self.stamp(at), Relaxed);
        self.requested.store(us(delay), Relaxed);
        self.mark(Phase::Park, 0, at);
    }
    pub(super) fn wake(&self, at: Instant) {
        self.transitioning();
        self.awake.store(self.stamp(at), Relaxed);
        self.mark(Phase::Awake, 0, at);
    }
    fn snapshot(&self, event: &mut Event) -> u64 {
        let state = self.phase.load(Acquire);
        event.phase_us = state >> 9;
        event.phase_slot = (state >> 4) & 31;
        event.park_us = read(&self.parked);
        event.request_us = read(&self.requested);
        event.wake_us = read(&self.awake);
        // Never spin on a producer racing a phase transition. Signal a torn
        // context and suppress its three auxiliary times instead.
        std::sync::atomic::fence(Acquire);
        if state == Phase::Moving as u64 || self.phase.load(Relaxed) != state {
            event.park_us = 0;
            event.request_us = 0;
            event.wake_us = 0;
            event.oversleep_us = 0;
            return Phase::Moving as u64;
        }
        event.oversleep_us = delta(event.wake_us, event.park_us).saturating_sub(event.request_us);
        state & 15
    }
}

pub(super) struct Probe {
    pub(super) origin: Instant,
    pub(super) index: usize,
    slot: usize,
    generation: u64,
    armed_us: u64,
    stats: Arc<Counts>,
    pub(super) timeline: OnceLock<Arc<Timeline>>,
    #[cfg(target_os = "macos")]
    pub(super) scheduler: OnceLock<[u64; 6]>,
    #[cfg(target_os = "macos")]
    pub(super) clock: OnceLock<[u64; 4]>,
    metrics: Metrics,
    // The publication is copied by the worker under the existing mailbox
    // lock. Only its two signal times can race, since unpark follows unlock.
    latest: Saved,
    eligible: AtomicU64,
    last_gate: AtomicU64,
    seen: AtomicU64,
    first_send: AtomicU64,
    writes: AtomicU64,
    tx: AtomicU64,
    producer: Ring,
    consumer: Ring,
    delays: Ring,
    worst: Entry,
}

fn min_gap(min: &AtomicU64, end: u64, start: u64) -> u64 {
    let gap = delta(end, start);
    if start > 0 {
        let previous = read(min);
        // Offset the minimum by one so a true zero remains representable.
        let sample = gap.saturating_add(1);
        if previous == 0 || sample < previous {
            min.store(sample, Relaxed)
        }
    }
    gap
}

pub(super) struct Victim {
    phase: u64,
    observation: Event,
}

impl Probe {
    fn stamp(&self, at: Instant) -> u64 {
        us(at.saturating_duration_since(self.origin)).saturating_add(1)
    }

    fn context(&self, event: &mut Event) -> u64 {
        event.eligible_us = self.eligible.load(Acquire);
        let gate = self.last_gate.load(Acquire);
        event.gate_us = gate >> 3;
        event.gate_reason = gate & 7;
        self.timeline.get().map_or(0, |t| t.snapshot(event))
    }

    pub(super) fn reject(&self, kind: Kind, frame: Instant, at: Instant) {
        match kind {
            Kind::Origin => inc(&self.metrics.before_origin),
            Kind::Order => inc(&self.metrics.not_newer),
            _ => (),
        }
        let mut event = Event {
            frame_us: self.stamp(frame),
            done_us: self.stamp(at),
            ..Event::default()
        };
        let phase = self.context(&mut event);
        self.producer.record(kind, phase, event);
    }

    // Observe the displaced job immediately after admission, *before* the
    // new image is copied. Its waiting time must not include the new copy.
    pub(super) fn victim(&self, decision: Instant) -> Victim {
        let old_frame = read(&self.latest.frame_us);
        let old_ready = read(&self.latest.ready_us);
        let at = self.stamp(decision);
        let seen = self.seen.load(Acquire);
        let mut observation = Event {
            replaced: read(&self.latest.job),
            decision_us: at,
            victim_frame_us: old_frame,
            victim_ready_us: old_ready,
            victim_signal_us: read(&self.latest.signal_us),
            victim_signalled_us: read(&self.latest.signalled_us),
            victim_seen_us: if (old_ready..=at).contains(&seen) {
                seen
            } else {
                0
            },
            victim_age_us: delta(at, old_frame),
            victim_wait_us: delta(at, old_ready),
            ..Event::default()
        };
        let phase = self.context(&mut observation);
        Victim { phase, observation }
    }

    pub(super) fn publish(
        &self,
        frame: Instant,
        enter: Instant,
        ready: Instant,
        victim: Option<Victim>,
    ) {
        let (phase, prior) = victim.map_or((0, Event::default()), |v| (v.phase, v.observation));
        let mut event = Event {
            job: read(&self.latest.job).saturating_add(1),
            frame_us: self.stamp(frame),
            ready_us: self.stamp(ready),
            render_us: us(enter.saturating_duration_since(frame)),
            publish_us: us(ready.saturating_duration_since(enter)),
            ..prior
        };
        let m = &self.metrics;
        let old_frame = read(&self.latest.frame_us);
        let old_ready = read(&self.latest.ready_us);
        event.frame_gap_us = min_gap(&m.min_frame_gap_us, event.frame_us, old_frame);
        // The renderer alone updates these counters. Preserve the first
        // strictly largest gap even after the bounded event ring wraps.
        if event.frame_gap_us > read(&m.max_frame_gap_us) {
            m.max_frame_gap_us.store(event.frame_gap_us, Relaxed);
            m.max_frame_gap_job.store(event.job, Relaxed);
            m.max_frame_gap_end_us.store(event.frame_us, Relaxed);
        }
        event.ready_gap_us = min_gap(&m.min_ready_gap_us, event.ready_us, old_ready);
        peak(&m.max_ready_gap_us, event.ready_gap_us);
        peak(&m.max_render_us, event.render_us);
        peak(&m.max_publish_us, event.publish_us);
        if event.replaced != 0 {
            peak(&m.max_replaced_age_us, event.victim_age_us);
            peak(&m.max_replaced_wait_us, event.victim_wait_us);
            self.producer.record(Kind::Replace, phase, event);
        }
        self.latest.store(event);
    }

    pub(super) fn signal(&self, at: Instant, done: bool) {
        let stamp = self.stamp(at);
        if done {
            self.latest.signalled_us.store(stamp, Release);
            peak(
                &self.metrics.max_unpark_us,
                delta(stamp, read(&self.latest.signal_us)),
            );
        } else {
            self.latest.signal_us.store(stamp, Release);
            peak(
                &self.metrics.max_signal_us,
                delta(stamp, read(&self.latest.ready_us)),
            );
        }
    }
}

#[derive(Clone, Copy)]
pub(super) enum Gate {
    Period,
    Rearm,
    Busy,
    Future,
}

pub(super) struct Visit {
    probe: Arc<Probe>,
    event: Event,
    previous_turn: u64,
    initial_blocked: u64,
}

impl Visit {
    pub(super) fn new(probe: &Arc<Probe>) -> Box<Self> {
        Box::new(Self {
            probe: probe.clone(),
            event: Event::default(),
            previous_turn: 0,
            initial_blocked: 0,
        })
    }

    pub(super) fn turn(&mut self, at: Instant, visit: Instant, pending: bool) {
        let t = &self.probe;
        let m = &t.metrics;
        let turn = t.stamp(at);
        let gap = delta(turn, self.previous_turn);
        inc(&m.turns);
        peak(&m.max_turn_gap_us, gap);
        self.previous_turn = turn;
        self.event.turn_us = turn;
        self.event.visit_us = t.stamp(visit);
        self.event.turn_gap_us = gap;
        t.context(&mut self.event);
        peak(
            &m.max_sleep_us,
            delta(self.event.wake_us, self.event.park_us),
        );
        peak(&m.max_oversleep_us, self.event.oversleep_us);
        if pending {
            self.observe();
        }
    }

    fn observe(&mut self) {
        let job = self.probe.latest.job.load(Acquire);
        let e = &mut self.event;
        if e.job != job {
            e.job = job;
            self.probe.seen.store(e.visit_us, Release);
            e.seen_us = e.visit_us;
            e.seen_park_us = e.park_us;
            e.seen_wake_us = e.wake_us;
            e.period = 0;
            e.rearm = 0;
            e.busy = 0;
            e.future = 0;
        }
    }

    pub(super) fn gate(&mut self, reason: Gate, until: Option<Instant>) {
        self.observe();
        let p = &self.probe;
        let e = &mut self.event;
        let (visits, total) = match reason {
            Gate::Period => (&mut e.period, &p.metrics.period_gates),
            Gate::Rearm => (&mut e.rearm, &p.metrics.rearm_gates),
            Gate::Busy => (&mut e.busy, &p.metrics.try_busy),
            Gate::Future => (&mut e.future, &p.metrics.future),
        };
        inc(total);
        *visits = visits.saturating_add(1);
        if let Some(deadline) = until {
            p.eligible.store(p.stamp(deadline), Release);
        }
        let mark = (e.visit_us.min(u64::MAX >> 3) << 3) | (reason as u64 + 1);
        p.last_gate.store(mark, Release);
    }

    pub(super) fn failed(&self, kind: Kind, at: Instant, last: Option<Instant>) {
        if matches!(kind, Kind::Stall) {
            inc(&self.probe.metrics.stalls);
        }
        let mut event = Event {
            frame_us: last.map_or(0, |t| self.probe.stamp(t)),
            age_us: last.map_or(0, |t| us(at.saturating_duration_since(t))),
            turn_us: self.event.turn_us,
            turn_gap_us: self.event.turn_gap_us,
            done_us: self.probe.stamp(at),
            ..Event::default()
        };
        let phase = self.probe.context(&mut event);
        self.probe.consumer.record(kind, phase, event);
    }

    // The mailbox still belongs to the consumer here. Preserve all times
    // needed after the producer is allowed to start a subsequent publication.
    pub(super) fn take(
        &mut self,
        frame: Instant,
        turn: Instant,
        stamp: Instant,
        rejected: Option<Kind>,
    ) {
        self.observe();
        let p = &self.probe;
        let sample = self.event;
        let e = &mut self.event;
        *e = Event {
            turn_us: sample.turn_us,
            turn_gap_us: sample.turn_gap_us,
            visit_us: sample.visit_us,
            seen_us: sample.seen_us,
            seen_wake_us: sample.seen_wake_us,
            seen_park_us: sample.seen_park_us,
            period: sample.period,
            rearm: sample.rearm,
            busy: sample.busy,
            future: sample.future,
            take_us: p.stamp(stamp),
            ..p.latest.load()
        };
        // Producer signal stamps can follow an early take. Never invent a
        // notification or attribute the subsequent frame's unpark to it.
        e.signalled_us = p.latest.signalled_us.load(Acquire);
        e.signal_us = p.latest.signal_us.load(Acquire);
        let phase = p.context(e);
        e.age_us = us(turn.saturating_duration_since(frame));
        e.after_due_us = delta(e.turn_us, e.eligible_us.max(e.ready_us));
        if let Some(kind) = rejected {
            if matches!(kind, Kind::Stale) {
                inc(&p.metrics.expired);
            } else {
                inc(&p.metrics.unordered);
            }
            p.consumer.record(kind, phase, *e);
            return;
        }
        p.eligible
            .store(e.turn_us.saturating_add(us(PERIOD)), Release);
        p.first_send.store(0, Relaxed);
        p.writes.store(0, Relaxed);
        p.tx.store(0, Relaxed);
        self.initial_blocked = read(&p.stats.blocked);
    }

    pub(super) fn finish(&mut self, dispatch: Instant, done: Instant) {
        let e = &mut self.event;
        let p = &self.probe;
        let m = &p.metrics;
        p.eligible
            .store(p.stamp(dispatch).saturating_add(us(PERIOD)), Release);
        e.done_us = p.stamp(done);
        e.first_send_us = read(&p.first_send);
        e.tx_us = read(&p.tx);
        e.writes = read(&p.writes);
        let work = delta(e.done_us, e.take_us);
        peak(&m.max_to_seen_us, delta(e.seen_us, e.ready_us));
        peak(&m.max_after_due_us, e.after_due_us);
        peak(&m.max_work_us, work);
        peak(&m.max_tx_us, e.tx_us);
        if e.first_send_us != 0 {
            peak(&m.max_prepare_us, delta(e.first_send_us, e.take_us));
        }
        // Only count a wake latency if the unpark call began *inside* the
        // park interval immediately preceding the first observed pending hint.
        if e.seen_park_us > 0 && e.signal_us >= e.seen_park_us && e.signal_us <= e.seen_wake_us {
            inc(&m.wake_samples);
            peak(&m.max_wake_us, e.seen_wake_us - e.signal_us);
        }
        let phase = Phase::Output as u64;
        let kind = if p.stats.fault.load(Acquire) != NO_FAULT {
            Some(Kind::Fault)
        } else if self.initial_blocked != read(&p.stats.blocked) {
            Some(Kind::Write)
        } else if e.replaced > 0 {
            Some(Kind::After)
        } else {
            None
        };
        if let Some(kind) = kind {
            p.consumer.record(kind, phase, *e);
        }
        if e.age_us >= SLOW_US || work >= SLOW_US {
            inc(&m.slow);
            p.delays.record(Kind::Slow, phase, *e);
        }
        if read(&p.worst.data.job) == 0 || e.age_us > read(&p.worst.data.age_us) {
            p.worst.store(Kind::Peak, phase, *e);
        }
    }
}

impl Probe {
    fn note_send(&self, start: Instant, end: Instant, result: &io::Result<usize>, len: usize) {
        let elapsed = us(end.saturating_duration_since(start));
        if read(&self.writes) == 0 {
            self.first_send.store(self.stamp(start), Relaxed);
        }
        inc(&self.writes);
        self.tx
            .store(read(&self.tx).saturating_add(elapsed), Relaxed);
        peak(&self.metrics.max_write_us, elapsed);
        match result {
            Ok(n) if *n == len => (),
            Ok(_) => inc(&self.metrics.partial),
            Err(err) if err.kind() == io::ErrorKind::WouldBlock => inc(&self.metrics.would_block),
            Err(err) if err.kind() == io::ErrorKind::Interrupted => inc(&self.metrics.interrupted),
            Err(_) => inc(&self.metrics.send_error),
        }
    }
}

impl Lane {
    // Keep exactly one call and propagate the original result unchanged,
    // including Interrupted, WouldBlock, short writes and termination errors.
    pub(super) fn write_udp(
        &self,
        socket: &dyn Datagram,
        bytes: &[u8],
        to: SocketAddrV4,
    ) -> io::Result<usize> {
        let Some(p) = &self.trace else {
            return socket.send(bytes, to);
        };
        let t = p.timeline.get();
        if let Some(t) = t {
            t.mark(Phase::Send, p.slot, Instant::now());
        }
        let begin = Instant::now();
        let result = socket.send(bytes, to);
        let end = Instant::now();
        if let Some(t) = t {
            t.mark(Phase::Output, p.slot, end);
        }
        p.note_send(begin, end, &result, bytes.len());
        result
    }
}

// Each successful eligible ARM retains one bounded record across OFF. A failed
// ARM never consumes a slot. The report owns counters, never a lane or socket.
pub(super) struct Registry {
    origin: Instant,
    records: [OnceLock<Arc<Probe>>; ENDPOINTS],
    omitted: AtomicU64,
}
fn eligible(cfg: Config) -> bool {
    !cfg.input() && !cfg.multicast && cfg.local.ip().is_loopback() && cfg.peer.ip().is_loopback()
}
impl Registry {
    pub(super) fn new() -> Self {
        Self {
            origin: Instant::now(),
            records: Default::default(),
            omitted: AtomicU64::default(),
        }
    }

    pub(super) fn prepare(&self, lane: &Lane, generation: u64) -> Option<Arc<Probe>> {
        if !eligible(lane.cfg) {
            return None;
        }
        let index = self.records.iter().position(|x| x.get().is_none())?;
        Some(Arc::new(Probe {
            origin: self.origin,
            index,
            slot: lane.cfg.slot + 1,
            generation,
            armed_us: us(lane.origin.saturating_duration_since(self.origin)).saturating_add(1),
            stats: lane.stats.clone(),
            timeline: OnceLock::new(),
            #[cfg(target_os = "macos")]
            scheduler: OnceLock::new(),
            #[cfg(target_os = "macos")]
            clock: OnceLock::new(),
            metrics: Metrics::default(),
            latest: Saved::default(),
            eligible: AtomicU64::new(0),
            last_gate: AtomicU64::new(0),
            seen: AtomicU64::new(0),
            first_send: AtomicU64::new(0),
            writes: AtomicU64::new(0),
            tx: AtomicU64::new(0),
            producer: Ring::default(),
            consumer: Ring::default(),
            delays: Ring::default(),
            worst: Entry::default(),
        }))
    }

    pub(super) fn register(&self, lane: &Lane) {
        if let Some(p) = &lane.trace {
            if self.records[p.index].set(p.clone()).is_ok() {
                return;
            }
        }
        if eligible(lane.cfg) {
            inc(&self.omitted);
        }
    }

    pub(super) fn signal(&self, mut mask: u16, at: Instant, done: bool) {
        while mask != 0 {
            let index = mask.trailing_zeros() as usize;
            mask &= mask - 1;
            if let Some(probe) = self.records[index].get() {
                probe.signal(at, done);
            }
        }
    }

    pub(super) fn report(&self, w: &mut impl Write, skipped: u64) -> io::Result<()> {
        writeln!(w, "DMXTRACE v=1 type=begin capacity={ENDPOINTS} ring={ROWS} slow_us={SLOW_US} skipped={skipped} omitted={}", read(&self.omitted))?;
        let mut summaries = 0;
        let mut events = 0;
        let mut evicted = 0u64;
        for p in self.records.iter().filter_map(OnceLock::get) {
            let key = format!("slot={} generation={}", p.slot, p.generation);
            let s = &p.stats;
            let m = &p.metrics;
            let rings = [&p.producer, &p.consumer, &p.delays];
            let lost = rings.iter().fold(0u64, |n, r| {
                n.saturating_add(read(&r.total).saturating_sub(ROWS as u64))
            });
            write!(w, "DMXTRACE v=1 type=summary {key} armed_us={} submitted={} taken={} replaced={} contention={} blocked={} stale={} max_age_us={} dropped={} errors={} fault={} evicted={lost}",
                p.armed_us, read(&s.submitted), read(&s.taken), read(&s.replaced), read(&s.contention),
                read(&s.blocked), read(&s.stale), read(&s.max_age_us), read(&s.dropped), read(&s.errors), s.fault.load(Acquire))?;
            #[cfg(target_os = "macos")]
            if let Some([asked, active, error, restore, checks, cpu]) = p.scheduler.get() {
                write!(w, " udp_rr_requested={asked} udp_rr_active={active} udp_rr_error={error} udp_rr_restore={restore} udp_rr_checks={checks} udp_rr_cpu_us={cpu}")?;
            }
            #[cfg(target_os = "macos")]
            if let Some([asked, active, error, waits]) = p.clock.get() {
                write!(w, " udp_clock_requested={asked} udp_clock_active={active} udp_clock_error={error} udp_clock_waits={waits}")?;
            }
            m.write(w)?;
            writeln!(w)?;
            summaries += 1;
            evicted = evicted.saturating_add(lost);
            for ring in rings {
                events += ring.write(w, &key)?;
            }
            if read(&p.worst.data.job) != 0 {
                p.worst.write(w, &key)?;
                events += 1;
            }
        }
        writeln!(
            w,
            "DMXTRACE v=1 type=end summaries={summaries} events={events} evicted={evicted}"
        )?;
        w.flush()
    }
}

impl Drop for Link {
    fn drop(&mut self) {
        // The owned CLI closes its ports before QUIT/disconnection. This runs
        // on main after rendering, never in a submit or in an editor request.
        if let Some(trace) = self.trace.take() {
            let mut w = io::BufWriter::new(io::stderr().lock());
            let _ = trace.report(&mut w, read(&self.skipped));
        }
    }
}

#[cfg(test)]
#[path = "trace_tests.rs"]
mod tests;
