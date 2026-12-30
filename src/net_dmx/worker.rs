//! One worker per explicitly selected local socket. A socket can serve
//! several peers. It is removed synchronously when the last slot retires.
use super::{
    protocol::{Output, Packet, Sequence},
    *,
};
use std::{sync::mpsc, thread};

const DRAIN: usize = 64;
const POLL: Duration = Duration::from_millis(1);
const IDLE: Duration = Duration::from_millis(8);
const MAX_DATAGRAM: usize = 638;
const ACK: Duration = Duration::from_secs(1);

struct Port {
    lane: Arc<Lane>,
    sequence: [Sequence; SPAN],
    streams: Vec<Output>,
    staged: Latest,
    submitted: Option<Instant>,
    dispatched: Option<Instant>,
    trace: Option<Box<trace::Visit>>,
}

impl Port {
    fn new(lane: Arc<Lane>) -> Self {
        let size = if lane.cfg.input() { 0 } else { lane.cfg.span() };
        Self {
            trace: lane.trace.as_ref().map(trace::Visit::new),
            lane,
            sequence: [Sequence::default(); SPAN],
            streams: (0..size).map(|_| Output::default()).collect(),
            staged: Latest::new(size),
            submitted: None,
            dispatched: None,
        }
    }

    fn non_data(&self, record: Option<(&[u8], Instant)>) {
        let lane = &self.lane;
        if let Mail::Sync(mail) = &lane.mail {
            match mail.lock() {
                Ok(mut input) => input.marker_or_invalid(lane, record),
                Err(_) => lane.stats.fail(IO),
            }
        } else {
            add(&lane.stats.invalid, 1);
        }
    }

    fn accept(&mut self, packet: &Packet<'_>, at: Instant) {
        let lane = &self.lane;
        let Some(source) = lane.cfg.source else {
            return;
        };
        let frame = packet.frame(source, at);
        let index = usize::from(frame.universe - lane.cfg.first);
        if let Mail::SacnSync(group) = &lane.mail {
            group.data(lane, packet, index, &mut self.sequence[index], frame);
            return;
        }
        if let Mail::Sync(mail) = &lane.mail {
            match mail.lock() {
                Ok(mut state) => state.receive(lane, index, &mut self.sequence[index], frame),
                Err(_) => lane.stats.fail(IO),
            }
            return;
        }
        let Mail::In(mail) = &lane.mail else { return };
        let Some(missing) = self.sequence[index].accept(&frame) else {
            add(&lane.stats.stale, 1);
            return;
        };
        add(&lane.stats.lost, missing);
        if frame.ended {
            add(&lane.stats.terminated, 1);
        }
        lane.record_group(
            frame.universe,
            at,
            frame.priority,
            frame.sequence,
            frame.ended,
            missing,
        );
        add(&lane.stats.received, 1);
        lane.stats.mark(lane.origin, at);
        // Only the I/O worker may wait briefly here. The renderer takes the
        // lock with try_lock, copies at most four spans and releases it before
        // invoking the engine.
        let Ok(mut queue) = mail.lock() else {
            lane.stats.fail(IO);
            return;
        };
        if queue.len() >= lane.cfg.span() * QUEUE_DEPTH {
            add(&lane.stats.dropped, 1);
            // Retain the first end marker of every universe. A flood of
            // levels must not hide an already received termination.
            if let Some(index) = queue.iter().position(|old| !old.ended) {
                queue.remove(index);
            } else if frame.ended {
                let mut seen = [false; SPAN];
                let duplicate = queue.iter().position(|f| {
                    let i = usize::from(f.universe - lane.cfg.first);
                    std::mem::replace(&mut seen[i], true)
                });
                // Queue capacity is four times the universe count. An
                // all-terminal queue necessarily contains a duplicate.
                let Some(index) = duplicate else { return };
                queue.remove(index);
            } else {
                return;
            }
        }
        queue.push_back(frame);
    }

    fn output(&mut self, socket: &dyn Datagram, now: Instant) {
        self.output_at(socket, now, Instant::now);
    }

    fn output_at(&mut self, socket: &dyn Datagram, now: Instant, clock: impl FnMut() -> Instant) {
        let lane = &self.lane;
        let Mail::Out(mail) = &lane.mail else { return };
        if !lane.active() {
            self.stop(socket, now);
            return;
        }
        if let Some(t) = &mut self.trace {
            t.turn(
                now,
                Instant::now(),
                lane.output_waiting.load(Ordering::Acquire),
            );
        }
        if self
            .submitted
            .is_some_and(|at| now.saturating_duration_since(at) >= STALL)
        {
            if let Some(t) = &mut self.trace {
                t.failed(trace::Kind::Stall, now, self.submitted);
            }
            lane.stats.fail(STALLED);
            self.stop(socket, now);
            return;
        }
        if lane.sender.as_ref().is_some_and(|s| now < s.earliest) {
            if let Some(t) = &mut self.trace {
                if lane.output_waiting.load(Ordering::Acquire) {
                    t.gate(trace::Gate::Rearm, lane.sender.as_ref().map(|s| s.earliest));
                }
            }
            return;
        }
        if self
            .dispatched
            .is_some_and(|at| now.saturating_duration_since(at) < PERIOD)
        {
            if let Some(t) = &mut self.trace {
                if lane.output_waiting.load(Ordering::Acquire) {
                    t.gate(
                        trace::Gate::Period,
                        self.dispatched.and_then(|at| at.checked_add(PERIOD)),
                    );
                }
            }
            return;
        }
        // Polling an empty mailbox must not compete with a renderer trying
        // to fill it. The hint is only a negative fast path. On concurrent
        // publication we will try again on the next driver turn.
        if !lane.output_waiting.load(Ordering::Acquire) {
            return;
        }
        let Ok(mut pending) = mail.try_lock() else {
            if let Some(t) = &mut self.trace {
                t.gate(trace::Gate::Busy, None);
            }
            return;
        };
        let Some(at) = pending.at.filter(|at| *at <= now) else {
            if let Some(t) = &mut self.trace {
                t.gate(trace::Gate::Future, None);
            }
            return;
        };
        pending.at = None;
        lane.output_waiting.store(false, Ordering::Release);
        if at < lane.origin
            || self.submitted.is_some_and(|prior| at <= prior)
            || now.saturating_duration_since(at) >= MAX_AGE
        {
            if let Some(t) = &mut self.trace {
                let reason = if now.saturating_duration_since(at) >= MAX_AGE {
                    trace::Kind::Stale
                } else {
                    trace::Kind::Duplicate
                };
                t.take(at, now, Instant::now(), Some(reason));
            }
            add(&lane.stats.stale, 1);
            return;
        }
        if let Some(t) = &mut self.trace {
            t.take(at, now, Instant::now(), None);
        }
        std::mem::swap(&mut self.staged.frames, &mut pending.frames);
        drop(pending);
        self.submitted = Some(at);
        add(&lane.stats.taken, 1);
        // Accepted batches have already passed the 100 ms freshness check.
        lane.stats.max_age_us.fetch_max(
            now.saturating_duration_since(at).as_micros() as u64,
            Ordering::Relaxed,
        );
        if let Some(sender) = &lane.sender {
            self.staged.at = Some(at);
            self.dispatched =
                Some(sender.publish(socket, lane, &mut self.streams, &self.staged, now, clock));
        } else {
            // A suppressed sACN repeat refreshes the render watchdog, but
            // is not a datagram. Charging another PERIOD for a fully silent
            // batch would carry a late wake into the next mailbox visit.
            // Missing universes can terminate a stream. Keep the gate for
            // these, any attempted write (even failed) and mixed batches.
            let mut silent = true;
            for (index, (stream, values)) in
                self.streams.iter_mut().zip(&self.staged.frames).enumerate()
            {
                if !lane.active() {
                    break;
                }
                let result = stream.update(
                    socket,
                    lane,
                    lane.cfg.first + index as u16,
                    values.as_ref(),
                    now,
                );
                silent &= values.is_some() && matches!(result, protocol::Update::Idle);
            }
            if !silent {
                self.dispatched = Some(now);
            }
        }
        if let Some(t) = &mut self.trace {
            t.finish(self.dispatched.unwrap_or(now), Instant::now());
        }
        if !lane.active() {
            self.stop(socket, now);
        }
    }

    fn stop(&mut self, socket: &dyn Datagram, now: Instant) {
        for (index, stream) in self.streams.iter_mut().enumerate() {
            stream.stop(socket, &self.lane, self.lane.cfg.first + index as u16, now);
        }
    }
}

#[cfg(target_os = "macos")]
#[derive(Default)]
struct Trial {
    started: bool,
    running: Option<(crate::cadence::DmxTrial, Arc<trace::Probe>)>,
}

#[cfg(target_os = "macos")]
impl Trial {
    fn first(&mut self, lane: &Lane) {
        if self.started {
            return;
        }
        self.started = true;
        // Registry::prepare only traces explicitly enabled unicast outputs
        // with both addresses on loopback. Never promote a shared socket.
        if let Some(probe) = &lane.trace {
            if lane.cfg.span() == 1 {
                self.running = crate::cadence::DmxTrial::begin().map(|p| (p, probe.clone()));
            }
        }
    }

    fn finish(&mut self, interrupted: bool) -> bool {
        let Some((policy, probe)) = self.running.take() else {
            return true;
        };
        let mut stats = policy.finish();
        if interrupted && stats[2] == 0 {
            stats[2] = 1007;
        }
        let _ = probe.scheduler.set(stats);
        stats[3] == 0
    }
}

// The final lane is closed by dropping its worker instead of sending a
// Detach order. Record the restoration here too, before the thread returns.
#[cfg(target_os = "macos")]
impl Drop for Trial {
    fn drop(&mut self) {
        self.finish(thread::panicking());
    }
}

struct Driver {
    socket: Box<dyn Datagram>,
    ports: BTreeMap<usize, Port>,
    protocol: Protocol,
    failed: bool,
    trace: Option<Arc<trace::Timeline>>,
    #[cfg(target_os = "macos")]
    trial: Trial,
    #[cfg(all(test, target_os = "macos"))]
    lab_deadline: std::cell::Cell<Option<Instant>>,
}

impl Driver {
    fn new(socket: Box<dyn Datagram>, protocol: Protocol) -> Self {
        Self {
            socket,
            ports: BTreeMap::new(),
            protocol,
            failed: false,
            trace: None,
            #[cfg(target_os = "macos")]
            trial: Trial::default(),
            #[cfg(all(test, target_os = "macos"))]
            lab_deadline: std::cell::Cell::new(None),
        }
    }

    #[cfg(test)]
    fn receive(&mut self, peer: SocketAddr, bytes: &[u8], at: Instant) {
        self.receive_packet(peer, bytes, None, at);
    }

    // Only reached for records outside the ordinary strict packet profile.
    // No marker can open a socket or cause a multicast subscription.
    fn extended_sacn(
        &mut self,
        peer: SocketAddr,
        bytes: &[u8],
        dest: Option<multicast::Destination>,
        at: Instant,
    ) -> bool {
        let eligible = |p: &Port| {
            p.lane.active()
                && matches!(p.lane.mail, Mail::SacnSync(_))
                && peer == SocketAddr::V4(p.lane.cfg.peer)
        };
        if !self.ports.values().any(eligible) {
            return false;
        }
        let unicast = dest.is_none() && self.socket.multicast_interface().is_none();
        if let Some(marker) = sacn_sync::Marker::parse(bytes) {
            for port in self.ports.values().filter(|p| eligible(p)) {
                let lane = &port.lane;
                let Mail::SacnSync(group) = &lane.mail else {
                    continue;
                };
                if unicast && marker.matches(lane, group) {
                    // Every matching line shares this group, including
                    // the marker sequence counter. Publish exactly once.
                    group.marker(lane, marker, at);
                    return true;
                }
            }
        } else if let Some(packet) = Packet::sacn(bytes, true) {
            for port in self.ports.values_mut().filter(|p| eligible(p)) {
                if unicast && packet.matches(&port.lane) {
                    port.accept(&packet, at);
                    return true;
                }
            }
        } else {
            return false;
        }
        for port in self.ports.values().filter(|p| eligible(p)) {
            add(&port.lane.stats.foreign, 1);
        }
        true
    }

    fn receive_packet(
        &mut self,
        peer: SocketAddr,
        bytes: &[u8],
        dest: Option<multicast::Destination>,
        at: Instant,
    ) {
        let listening = |port: &Port| port.lane.active() && port.lane.cfg.input();
        let matches = |port: &Port| listening(port) && peer == SocketAddr::V4(port.lane.cfg.peer);
        if !self.ports.values().any(matches) {
            for port in self.ports.values().filter(|port| listening(port)) {
                add(&port.lane.stats.foreign, 1);
            }
            return;
        }
        let Some(packet) = Packet::parse(self.protocol, bytes) else {
            if self.protocol == Protocol::Sacn && self.extended_sacn(peer, bytes, dest, at) {
                return;
            }
            for port in self.ports.values().filter(|port| matches(port)) {
                let lane = &port.lane;
                if matches!(lane.mail, Mail::Sync(_))
                    && (dest.is_some() || self.socket.multicast_interface().is_some())
                {
                    add(&lane.stats.foreign, 1);
                } else {
                    port.non_data(Some((bytes, at)));
                }
            }
            return;
        };
        let interface = self.socket.multicast_interface();
        for port in self.ports.values_mut().filter(|port| matches(port)) {
            let cfg = port.lane.cfg;
            let valid_destination = match (cfg.multicast, dest, interface) {
                (false, None, None) => true,
                (true, Some(info), Some((local, index))) => {
                    local == *cfg.local.ip()
                        && index != 0
                        && info.index == index
                        && info.address == *multicast::destination(packet.universe).ip()
                }
                _ => false,
            };
            if valid_destination && packet.matches(&port.lane) {
                port.accept(&packet, at);
                return;
            }
        }
        for port in self.ports.values().filter(|port| matches(port)) {
            add(&port.lane.stats.foreign, 1);
        }
    }

    /// One byte beyond the largest supported datagram distinguishes an
    /// oversized datagram from a valid 638-byte packet on truncating hosts.
    fn drain(&mut self) -> io::Result<bool> {
        let mut bytes = [0; MAX_DATAGRAM + 1];
        for _ in 0..DRAIN {
            match self.socket.packet(&mut bytes) {
                Ok((n, peer, dest)) if n <= bytes.len() => {
                    self.receive_packet(peer, &bytes[..n], dest, Instant::now())
                }
                Ok(_) => return Err(io::Error::other("taille UDP incorrecte")),
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => return Ok(true),
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                // WSAEMSGSIZE may be returned instead of successful truncation.
                Err(e) if e.raw_os_error() == Some(10040) => {
                    for port in self
                        .ports
                        .values()
                        .filter(|p| p.lane.active() && p.lane.cfg.input())
                    {
                        // No sender or payload available. This can only
                        // invalidate an interval, never authorize a marker.
                        port.non_data(None);
                    }
                }
                Err(e) => return Err(e),
            }
        }
        Ok(false)
    }

    fn fail(&mut self) {
        self.failed = true;
        // An attachment has been acknowledged before the editor publishes
        // its enabled flag. A socket failure during that interval must also
        // retire the newly attached lane.
        for port in self.ports.values_mut() {
            if let Some(t) = &port.trace {
                t.failed(trace::Kind::Fault, Instant::now(), port.submitted);
            }
            port.lane.stats.fail(IO);
            port.stop(self.socket.as_ref(), Instant::now());
        }
    }

    // A group belongs to the socket, not to a source. Only the first peer
    // joins it; only the last departs. No heap allocation per received packet.
    fn subscribed(&self, universe: u16) -> bool {
        self.ports
            .values()
            .any(|p| p.lane.cfg.multicast_input() && p.lane.cfg.contains(universe))
    }

    fn release(&self, cfg: Config, before: u16) -> bool {
        let mut ok = true;
        if cfg.multicast_input() {
            for universe in cfg.first..before {
                if !self.subscribed(universe) {
                    ok &= self
                        .socket
                        .leave(*multicast::destination(universe).ip())
                        .is_ok();
                }
            }
        }
        ok
    }

    fn attach(&mut self, lane: Arc<Lane>) -> Result<()> {
        // Stop the optional trial before accepting any other address or
        // multicast membership. A failed restoration disqualifies the worker.
        #[cfg(target_os = "macos")]
        if !self.trial.finish(true) {
            self.fail();
            return Err("ordonnancement du banc DMX non rétabli".into());
        }
        let cfg = lane.cfg;
        if self.failed || self.ports.contains_key(&cfg.slot) || self.protocol != cfg.protocol {
            return Err("socket déjà affectée ou indisponible".into());
        }
        match (cfg.multicast, self.socket.multicast_interface()) {
            (false, None) => (),
            (true, Some((ip, index)))
                if cfg.protocol == Protocol::Sacn && ip == *cfg.local.ip() && index != 0 => {}
            _ => return Err("interface multicast non vérifiée".into()),
        }
        if cfg.multicast_input() {
            for universe in cfg.first..=cfg.last {
                if self.subscribed(universe) {
                    continue;
                }
                let group = *multicast::destination(universe).ip();
                if let Err(e) = self.socket.join(group) {
                    if !self.release(cfg, universe) {
                        self.fail();
                    }
                    return Err(format!("adhésion au groupe {group} impossible ({e})"));
                }
            }
        }
        // A reused socket can contain datagrams left over from a previous
        // mapping. Let live peers consume theirs; do not arm under a flood.
        // Drain only after successful membership, before exposing the lane.
        match self.drain() {
            Ok(true) => (),
            Ok(false) => {
                if !self.release(cfg, cfg.last + 1) {
                    self.fail();
                }
                return Err("file UDP saturée avant armement".into());
            }
            Err(_) => {
                self.release(cfg, cfg.last + 1);
                self.fail();
                return Err("lecture UDP impossible avant armement".into());
            }
        }
        if let Some(probe) = &lane.trace {
            let timeline = self
                .trace
                .get_or_insert_with(|| Arc::new(trace::Timeline::new(probe.origin)));
            let _ = probe.timeline.set(timeline.clone());
        }
        #[cfg(target_os = "macos")]
        self.trial.first(&lane);
        self.ports.insert(cfg.slot, Port::new(lane));
        Ok(())
    }

    fn detach(&mut self, slot: usize) -> Result<()> {
        let mut port = self.ports.remove(&slot).ok_or("liaison réseau absente")?;
        port.stop(self.socket.as_ref(), Instant::now());
        #[cfg(target_os = "macos")]
        if !self.trial.finish(false) {
            self.fail();
            return Err("ordonnancement du banc DMX non rétabli".into());
        }
        if self.trace.is_some() && !self.ports.values().any(|p| p.trace.is_some()) {
            self.trace = None;
        }
        let cfg = port.lane.cfg;
        if !self.release(cfg, cfg.last + 1) {
            add(&port.lane.stats.errors, 1);
            self.fail();
            return Err("fermeture des groupes impossible".into());
        }
        Ok(())
    }

    #[cfg(test)]
    fn park_for(&self, now: Instant) -> Duration {
        self.park_after(now, now)
    }

    // An output publication or an editor order interrupts this wait. Keep
    // the original polling bound on any socket with a reader or discovery.
    // On output-only sockets retain a finite housekeeping timeout, shortened
    // at the stall deadline and the next permitted dispatch. A missed lock
    // or a future timestamp must never turn into a busy loop.
    fn park_after(&self, turn: Instant, now: Instant) -> Duration {
        let mut delay = IDLE;
        let mut dispatch = Duration::MAX;
        for port in self.ports.values() {
            let lane = &port.lane;
            if lane.cfg.input() || lane.discovery.is_some() {
                delay = delay.min(POLL);
            }
            if lane.cfg.input() || !lane.active() {
                continue;
            }
            if let Some(at) = port.submitted {
                let left = STALL.saturating_sub(now.saturating_duration_since(at));
                delay = delay.min(if left.is_zero() { POLL } else { left });
            }
            if lane.output_waiting.load(Ordering::Acquire) {
                let mut left = port.dispatched.map_or(Duration::ZERO, |at| {
                    PERIOD.saturating_sub(now.saturating_duration_since(at))
                });
                if let Some(sender) = &lane.sender {
                    left = left.max(sender.earliest.saturating_duration_since(now));
                }
                if left.is_zero()
                    && (port
                        .dispatched
                        .is_some_and(|at| turn.saturating_duration_since(at) < PERIOD)
                        || lane.sender.as_ref().is_some_and(|s| turn < s.earliest))
                {
                    // This visit was too early, but the gate opened while
                    // handling other work. Recheck the actual mailbox once
                    // on a fresh turn. A failed try_lock or future image on
                    // that next turn still goes through the bounded POLL.
                    return Duration::ZERO;
                }
                dispatch = dispatch.min(if left.is_zero() { POLL } else { left });
            }
        }
        // Resolve competing deadlines before adjusting an intermediate
        // wait. With just over one IDLE left, a full wait leaves almost
        // no room for a late wake. Reserve the nominal render/DMX gap for
        // the last wait, at most half an IDLE. No extra scheduled wake,
        // no change to the actual dispatch gate in Port::output_at.
        let tail = crate::cadence::PERIOD.saturating_sub(PERIOD).min(IDLE / 2);
        if delay == IDLE && dispatch > IDLE && dispatch < IDLE + tail {
            dispatch - tail
        } else {
            delay.min(dispatch)
        }
    }

    fn park(&self, wait: &mut idle::Wait, turn: Instant) {
        let begin = Instant::now();
        let budget = self.park_after(turn, begin);
        let ready = Instant::now();
        let delay = idle::remaining(begin, budget, ready);
        if delay.is_zero() {
            return;
        }
        if let Some(t) = &self.trace {
            t.park(delay, ready);
        }
        #[cfg(all(test, target_os = "macos"))]
        self.lab_deadline.set(Some(ready + delay));
        wait.pause(ready, delay);
        if let Some(t) = &self.trace {
            t.wake(Instant::now());
        }
    }

    fn step(&mut self) -> Instant {
        let turn = Instant::now();
        self.step_at(turn);
        turn
    }

    fn step_at(&mut self, now: Instant) {
        for port in self.ports.values_mut() {
            if let Some(t) = &self.trace {
                t.mark(trace::Phase::Output, port.lane.cfg.slot + 1, Instant::now());
            }
            port.output(self.socket.as_ref(), now);
        }
        if let Some(t) = &self.trace {
            t.mark(trace::Phase::Drain, 0, Instant::now());
        }
        if self.drain().is_err() {
            self.fail();
            return;
        }
        // Only multicast outputs under a single consenting source can
        // share the publisher. No announcement work enters the renderer.
        if let Some(source) = self
            .ports
            .values()
            .find_map(|p| p.lane.discovery.as_deref())
        {
            if let Some(t) = &self.trace {
                t.mark(trace::Phase::Discovery, 0, Instant::now());
            }
            source.tick(
                now,
                self.socket.as_ref(),
                self.ports
                    .values()
                    .map(|p| (p.lane.as_ref(), p.streams.as_slice())),
            );
        }
    }
}

impl Drop for Driver {
    fn drop(&mut self) {
        if let Some(t) = &self.trace {
            t.mark(trace::Phase::End, 0, Instant::now());
        }
        while let Some((_, mut port)) = self.ports.pop_first() {
            if port.lane.active() {
                port.lane.stats.fail(IO);
            }
            port.stop(self.socket.as_ref(), Instant::now());
            let cfg = port.lane.cfg;
            if !self.release(cfg, cfg.last + 1) {
                add(&port.lane.stats.errors, 1);
            }
        }
    }
}

enum Edit {
    Attach(Arc<Lane>),
    Detach(usize),
}
type Order = (Edit, mpsc::SyncSender<Result<()>>);

pub(super) struct Worker {
    orders: mpsc::SyncSender<Order>,
    stop: Arc<AtomicBool>,
    signal: Notifier,
    handle: Option<thread::JoinHandle<()>>,
}

impl Worker {
    pub(super) fn start(socket: Box<dyn Datagram>, lane: &Lane) -> Result<Self> {
        let protocol = lane.cfg.protocol;
        let (mut wait, trigger) = idle::Wait::new(lane);
        let (orders, rx) = mpsc::sync_channel::<Order>(1);
        let stop = Arc::new(AtomicBool::new(false));
        let cancel = stop.clone();
        let handle = thread::Builder::new()
            .name("DMX UDP".into())
            .spawn(move || {
                let mut driver = Driver::new(socket, protocol);
                loop {
                    wait.observe();
                    if cancel.load(Ordering::Acquire) {
                        break;
                    }
                    match rx.try_recv() {
                        Ok((edit, answer)) => {
                            wait.edit();
                            let result = match edit {
                                Edit::Attach(lane) => driver.attach(lane),
                                Edit::Detach(slot) => driver.detach(slot),
                            };
                            if driver.failed {
                                cancel.store(true, Ordering::Release);
                            }
                            let _ = answer.send(result);
                            if driver.failed {
                                break;
                            }
                        }
                        Err(mpsc::TryRecvError::Empty) => (),
                        Err(mpsc::TryRecvError::Disconnected) => break,
                    }
                    #[cfg(target_os = "macos")]
                    if let Some((policy, _)) = &mut driver.trial.running {
                        policy.check();
                    }
                    let turn = driver.step();
                    if driver.failed {
                        cancel.store(true, Ordering::Release);
                        break;
                    }
                    driver.park(&mut wait, turn);
                }
            })
            .map_err(|_| "fil réseau indisponible")?;
        Ok(Self {
            orders,
            stop,
            signal: trigger.bind(handle.thread().clone()),
            handle: Some(handle),
        })
    }

    fn edit(&self, edit: Edit) -> Result<()> {
        let (tx, rx) = mpsc::sync_channel(1);
        self.orders.try_send((edit, tx)).map_err(|_| {
            self.stop.store(true, Ordering::Release);
            "commande réseau indisponible"
        })?;
        self.signal.unpark();
        rx.recv_timeout(ACK).map_err(|_| {
            self.stop.store(true, Ordering::Release);
            "fil réseau sans réponse"
        })?
    }

    pub(super) fn stopping(&self) -> bool {
        self.stop.load(Ordering::Acquire)
    }

    pub(super) fn attach(&self, lane: Arc<Lane>) -> Result<()> {
        if !lane.cfg.input() {
            self.handle.as_ref().ok_or("fil réseau indisponible")?;
            lane.wake
                .set(self.signal.clone())
                .map_err(|_| "destination de réveil déjà affectée")?;
        }
        self.edit(Edit::Attach(lane))
    }
    pub(super) fn detach(&self, slot: usize) -> Result<()> {
        self.edit(Edit::Detach(slot))
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(handle) = self.handle.take() {
            self.signal.unpark();
            let _ = handle.join();
        }
    }
}

#[cfg(test)]
#[path = "driver_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "multicast_tests.rs"]
mod multicast_tests;

#[cfg(test)]
#[path = "artsync_tests.rs"]
mod artsync_tests;

#[cfg(test)]
#[path = "sacn_sync_tests.rs"]
mod sacn_sync_tests;

#[cfg(test)]
#[path = "sacn_send_tests.rs"]
mod sacn_send_tests;

#[cfg(all(test, target_os = "macos"))]
#[path = "wake_lab.rs"]
mod wake_lab;

#[cfg(test)]
mod wake_tests {
    use super::*;
    use crate::net_dmx::tests::{apply, config, enabled, read, until, Fake};

    #[test]
    fn wakes_only_for_complete_new_jobs_after_releasing_the_mailboxes() {
        let (_control, link) = start();
        let at = Instant::now();
        let mut cfg = config(Protocol::Art, false);
        cfg.last = SPAN as u16;
        let lane = enabled(cfg, at);
        lane.wake
            .set(idle::Trigger::default().bind(thread::current()))
            .unwrap();
        link.shared.lock().unwrap()[0] = Some(lane.clone());
        let Mail::Out(mail) = &lane.mail else {
            panic!()
        };
        let image = Frames::from([(1, [19; 512]), (cfg.last, [27; 512])]);
        let targets = |at| {
            link.publish(at, &image)
                .into_iter()
                .flatten()
                .collect::<Vec<_>>()
        };
        let held = link.shared.lock().unwrap();
        assert!(targets(at).is_empty());
        drop(held);
        let held = mail.lock().unwrap();
        assert!(targets(at).is_empty());
        drop(held);
        assert!(targets(at - POLL).is_empty());
        let jobs = targets(at);
        assert_eq!(jobs.len(), 1);
        assert_eq!(jobs[0].id(), thread::current().id());
        let slots = link.shared.try_lock().unwrap();
        let pending = mail.try_lock().unwrap();
        assert_eq!(pending.at, Some(at));
        assert_eq!(pending.frames[0], Some([19; 512]));
        assert!(pending.frames[1..SPAN - 1].iter().all(Option::is_none));
        assert_eq!(pending.frames[SPAN - 1], Some([27; 512]));
        drop(pending);
        drop(slots);
        assert!(targets(at).is_empty());
        assert_eq!(targets(at + POLL).len(), 1);
        lane.enabled.store(false, Ordering::Release);
        assert!(targets(at + PERIOD).is_empty());
        assert_eq!(read(&link.skipped), 1);
        assert_eq!(read(&lane.stats.contention), 1);
        assert_eq!(read(&lane.stats.stale), 2);
        assert_eq!(read(&lane.stats.submitted), 2);
        assert_eq!(read(&lane.stats.replaced), 1);
    }

    #[test]
    fn shared_socket_deduplicates_and_late_wakes_cannot_restore_revoked_generations() {
        let fake = Fake::default();
        let open = fake.clone();
        let (mut control, mut link) = pair(Box::new(move |_| Ok(Box::new(open.clone()))));
        for cmd in [
            "NET CID 0 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            "NET CONFIG 1 1 OUT ARTNET 192.0.2.1/24:42000 192.0.2.2:42001 1 1 - -",
            "NET CONFIG 2 2 OUT ARTNET 192.0.2.1/24:42000 192.0.2.3:42002 2 2 - -",
            "NET CONFIG 3 3 IN ARTNET 192.0.2.1/24:42000 192.0.2.4:42003 3 3 8 -",
            "NET CONFIG 4 4 OUT SACN 192.0.2.1/24:42010 192.0.2.5:42011 4 4 - 100",
            "NET ARM 5 1",
            "NET ARM 6 2",
            "NET ARM 7 3",
            "NET ARM 8 4",
        ] {
            apply(&mut control, cmd);
        }
        let ids = |i: usize| {
            link.shared.lock().unwrap()[i]
                .as_ref()
                .unwrap()
                .wake
                .get()
                .map(Notifier::id)
        };
        assert_eq!(ids(0), ids(1));
        assert!(ids(2).is_none());
        assert_ne!(ids(0), ids(3));
        let old_sacn = ids(3).unwrap();
        // A future stamp keeps all three jobs pending even if a worker is
        // already running. Hold back the wake handles across OFF and ARM.
        let future = Instant::now() + Duration::from_secs(60);
        let old = Frames::from([(1, [9; 512]), (2, [9; 512]), (4, [9; 512])]);
        let targets = link.publish(future, &old);
        let workers = targets
            .iter()
            .flatten()
            .map(Notifier::id)
            .collect::<Vec<_>>();
        assert_eq!(workers, [ids(0).unwrap(), old_sacn]);
        for cmd in [
            "NET OFF 9 1",
            "NET OFF 10 2",
            "NET OFF 11 4",
            "NET ARM 12 1",
            "NET ARM 13 4",
        ] {
            apply(&mut control, cmd);
        }
        // The Art-Net thread survived for the input. The sACN thread was
        // joined, so an old signal must not reach its replacement.
        assert_eq!(ids(0), Some(workers[0]));
        assert_ne!(ids(3), Some(old_sacn));
        for t in targets.iter().flatten() {
            t.unpark();
        }
        link.submit(
            Instant::now(),
            &Frames::from([(1, [51; 512]), (4, [64; 512])]),
        );
        until(|| fake.sent().len() >= 2);
        control.off();
        let sent = fake.sent();
        assert_eq!(sent.len(), 5);
        assert_eq!(
            sent.iter()
                .filter(|(p, b)| p.port() == 42001 && b[18] == 51)
                .count(),
            1
        );
        assert_eq!(
            sent.iter()
                .filter(|(p, b)| p.port() == 42011 && b[126] == 64)
                .count(),
            1
        );
        assert_eq!(
            sent.iter()
                .filter(|(p, b)| p.port() == 42011 && b[112] == 0x40)
                .count(),
            3
        );
        assert!(link.publish(future, &old).iter().all(Option::is_none));
    }

    #[test]
    fn waits_respect_input_poll_release_gate_freshness_and_stall() {
        let step = Duration::from_micros(100);
        for protocol in [Protocol::Art, Protocol::Sacn] {
            let at = Instant::now();
            let socket = Fake::default();
            let mut driver = Driver::new(Box::new(socket.clone()), protocol);
            let lane = enabled(config(protocol, false), at);
            driver.attach(lane.clone()).unwrap();
            let (_control, mut link) = start();
            link.shared.lock().unwrap()[0] = Some(lane.clone());
            assert_eq!(driver.park_for(at), IDLE);
            link.submit(at, &Frames::from([(1, [23; 512])]));
            driver.step_at(at);
            let early = at + PERIOD - POLL * 2;
            link.submit(early, &Frames::from([(1, [52; 512])]));
            driver.step_at(early);
            assert_eq!(driver.park_for(early), POLL * 2);
            let mut input = config(protocol, true);
            input.slot = 1;
            input.first = 2;
            input.last = 2;
            driver.attach(enabled(input, at)).unwrap();
            assert_eq!(driver.park_for(early), POLL);
            driver.step_at(at + PERIOD - step);
            assert_eq!(driver.park_for(at + PERIOD - step), step);
            assert_eq!(socket.sent().len(), 1);
            driver.detach(1).unwrap();
            driver.step_at(at + PERIOD);
            assert_eq!(socket.sent().len(), 2);
            assert_eq!(driver.park_for(at + PERIOD), IDLE);
            // The next wake cannot force an old job past the age limit, a
            // held mailbox, or translate one delayed dispatch into a burst.
            let next = at + 2 * PERIOD;
            link.submit(next, &Frames::from([(1, [88; 512])]));
            let Mail::Out(mail) = &lane.mail else {
                panic!()
            };
            let held = mail.lock().unwrap();
            driver.step_at(next);
            assert_eq!(driver.park_for(next), POLL);
            drop(held);
            driver.step_at(next + MAX_AGE);
            assert_eq!(socket.sent().len(), 2);
            assert_eq!(read(&lane.stats.stale), 1);
            assert_eq!(read(&lane.stats.taken), 2);
            assert_eq!(driver.park_for(early + STALL - step), step);
            driver.step_at(early + STALL);
            assert_eq!(lane.stats.fault.load(Ordering::Acquire), STALLED);
            assert_eq!(driver.park_for(early + STALL), IDLE);
        }
    }

    #[test]
    fn synchronised_rearm_keeps_its_own_deadline_even_on_a_wake() {
        let (mut control, mut link) = start();
        control.cid = Some([0xAA; 16]);
        let at = Instant::now();
        let cfg = config(Protocol::Sacn, false);
        let sender = control.prepare_send(cfg, Some(10), at).unwrap().unwrap();
        control.sending.activate(sender);
        control.slots[cfg.slot] = Some(Selection {
            cfg,
            generation: 1,
            origin: at,
            stats: Arc::new(Counts::new(cfg)),
            armed: false,
        });
        control.retire_send(Some(cfg.slot), at);
        let mut lane = Lane::new(cfg, control.cid, at);
        lane.sender = control.prepare_send(cfg, Some(10), at).unwrap();
        let lane = Arc::new(lane);
        lane.enabled.store(true, Ordering::Release);
        link.shared.lock().unwrap()[0] = Some(lane.clone());
        let memory = Fake::default();
        let mut driver = Driver::new(Box::new(memory.clone()), Protocol::Sacn);
        driver.attach(lane).unwrap();
        link.submit(at, &Frames::from([(1, [39; 512])]));
        assert_eq!(driver.park_for(at), IDLE);
        let early = at + PERIOD - POLL * 3;
        driver.step_at(early);
        assert_eq!(driver.park_for(early), POLL * 3);
        assert!(memory.sent().is_empty());
        let due = at + PERIOD;
        driver
            .ports
            .get_mut(&0)
            .unwrap()
            .output_at(&memory, due, || due);
        let sent = memory.sent();
        assert_eq!(sent.len(), 2);
        assert_eq!(sent[0].1[126], 39);
        assert_eq!(sent[1].1.len(), 49);
    }
}

#[cfg(test)]
#[path = "trace_worker_tests.rs"]
mod trace_worker_tests;

#[cfg(test)]
#[path = "recovery_tests.rs"]
mod recovery_tests;

#[cfg(test)]
#[path = "deadline_tests.rs"]
mod deadline_tests;
