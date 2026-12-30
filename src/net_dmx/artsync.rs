//! Optional, receive-only ArtSync gate on an existing unicast Art-Net input.
//! No transmitting, probing or implicit change of the UDP binding. ArtSync
//! has no universe, physical port, sequence, or frame ID of its own.
use super::*;
use protocol::Sequence;
use std::fmt::Write;

const TIMEOUT: Duration = Duration::from_secs(4);
const MARKER: &[u8; 14] = b"Art-Net\0\x00\x52\x00\x0e\0\0";

#[derive(Default, Clone, Copy)]
struct Report {
    last_sync: Option<Instant>,
    syncs: u64,
    batches: u64,
    discarded: u64,
    timeouts: u64,
}

pub(super) struct Input {
    last_event: Option<Instant>,
    evidence: Option<Instant>,
    synchronous: bool,
    poisoned: bool,
    // One candidate per interval. A second accepted packet for a universe
    // might be the next image after a missing marker. Never mix the two.
    pending: Vec<Option<Frame>>,
    first: Option<Instant>,
    count: usize,
    // ASYNC: ordinary, bounded FIFO. SYNC: at most one complete group,
    // with its closing marker as a lower bound on the render time.
    ready: VecDeque<Frame>,
    closed: Option<(Instant, Instant)>, // oldest arrival, closing marker
    report: Report,
}

impl Input {
    pub(super) fn new(span: usize) -> Self {
        Self {
            last_event: None,
            evidence: None,
            synchronous: false,
            poisoned: false,
            pending: vec![None; span],
            first: None,
            count: 0,
            ready: VecDeque::with_capacity(span * QUEUE_DEPTH),
            closed: None,
            report: Report::default(),
        }
    }

    fn discard(&mut self) {
        self.report.discarded = self.report.discarded.saturating_add(1);
    }

    fn clear_ready(&mut self, counter: &AtomicU64) {
        if self.closed.take().is_some() {
            self.discard();
        }
        if !self.ready.is_empty() {
            add(counter, self.ready.len() as u64);
            self.ready.clear();
        }
    }

    fn spoil(&mut self, counter: &AtomicU64) {
        if !self.synchronous || self.poisoned {
            return;
        }
        self.clear_ready(counter);
        self.discard();
        self.poisoned = true;
        if self.count > 0 {
            add(counter, self.count as u64);
            self.pending.fill(None);
            self.count = 0;
            self.first = None;
        }
    }

    // Time boundaries are checked at receipt, NET ARTSYNC and capture.
    // No periodic wakeup or queue scan is needed for ordinary inputs.
    fn expire(&mut self, now: Instant, stats: &Counts) {
        if !self.synchronous {
            return;
        }
        if self
            .closed
            .is_some_and(|(oldest, _)| now.saturating_duration_since(oldest) >= MAX_AGE)
        {
            self.clear_ready(&stats.stale);
        }
        if self
            .first
            .is_some_and(|at| now.saturating_duration_since(at) >= MAX_AGE)
        {
            self.spoil(&stats.stale);
        }
        if let Some(deadline) = self
            .report
            .last_sync
            .and_then(|at| at.checked_add(TIMEOUT))
            .filter(|deadline| *deadline <= now)
        {
            // A worker may already have timestamped a packet before the
            // renderer or an editor query acquired this mailbox. Keep that
            // older packet out of the new, asynchronous interval.
            self.last_event = self.last_event.max(Some(deadline));
            self.clear_ready(&stats.stale);
            if self.count > 0 {
                self.spoil(&stats.stale);
            }
            self.synchronous = false;
            self.poisoned = false;
            self.evidence = None;
            self.report.timeouts = self.report.timeouts.saturating_add(1);
        }
    }

    fn event(&mut self, lane: &Lane, now: Instant) -> bool {
        if now < lane.origin || self.last_event.is_some_and(|at| now < at) {
            add(&lane.stats.stale, 1);
            self.spoil(&lane.stats.dropped);
            return false;
        }
        self.last_event = Some(now);
        self.expire(now, &lane.stats);
        true
    }

    pub(super) fn receive(
        &mut self,
        lane: &Lane,
        index: usize,
        order: &mut Sequence,
        frame: Frame,
    ) {
        let stats = &lane.stats;
        if !self.event(lane, frame.at) {
            return;
        }
        // Explicit profile requires the ability to detect retransmissions.
        if !frame.ordered() {
            add(&stats.invalid, 1);
            self.spoil(&stats.dropped);
            return;
        }
        let Some(missing) = order.accept(&frame) else {
            add(&stats.stale, 1);
            self.spoil(&stats.dropped);
            return;
        };
        add(&stats.received, 1);
        add(&stats.lost, missing);
        stats.mark(lane.origin, frame.at);
        if !self.synchronous {
            self.evidence = Some(frame.at);
            if self.ready.len() == self.pending.len() * QUEUE_DEPTH {
                self.ready.pop_front();
                add(&stats.dropped, 1);
            }
            self.ready.push_back(frame);
            return;
        }
        if missing > 0 || self.pending[index].is_some() {
            self.spoil(&stats.dropped);
        }
        if self.poisoned {
            add(&stats.dropped, 1);
            return;
        }
        self.first.get_or_insert(frame.at);
        self.pending[index] = Some(frame);
        self.count += 1;
    }

    // Only a record from the exact peer on the authorized socket can be
    // a marker. None means the OS reported truncation without a sender.
    pub(super) fn marker_or_invalid(&mut self, lane: &Lane, record: Option<(&[u8], Instant)>) {
        let stats = &lane.stats;
        let Some((_, at)) = record.filter(|(bytes, _)| *bytes == MARKER) else {
            add(&stats.invalid, 1);
            // On this exclusive socket even a truncated opcode could be
            // a damaged delimiter. Reacquire at a complete marker.
            self.spoil(&stats.dropped);
            return;
        };
        if !self.event(lane, at) {
            return;
        }
        if !self.synchronous {
            if self
                .evidence
                .is_none_or(|data| at.saturating_duration_since(data) >= MAX_AGE)
            {
                add(&stats.stale, 1);
                return;
            }
            // An unrendered asynchronous packet must never leak across
            // the first delimiter or become a member of the next group.
            self.clear_ready(&stats.dropped);
            self.synchronous = true;
        } else if self.count == self.pending.len() {
            self.clear_ready(&stats.dropped);
            for value in &mut self.pending {
                self.ready
                    .push_back(value.take().expect("complete ArtSync interval"));
            }
            self.closed = Some((self.first.take().expect("first member"), at));
            self.count = 0;
        } else if self.count > 0 {
            self.spoil(&stats.dropped);
        }
        // A repeated empty marker can neither release nor replay a packet.
        self.poisoned = false;
        self.report.syncs = self.report.syncs.saturating_add(1);
        self.report.last_sync = Some(at);
    }

    pub(super) fn take(&mut self, now: Instant, stats: &Counts, out: &mut Vec<Frame>) {
        self.expire(now, stats);
        if self.synchronous {
            if self.closed.is_some_and(|(_, marker)| marker <= now) {
                self.closed = None;
                self.report.batches = self.report.batches.saturating_add(1);
                out.extend(self.ready.drain(..));
            }
        } else {
            while self.ready.front().is_some_and(|f| f.at <= now) {
                let frame = self.ready.pop_front().expect("front checked");
                if now.duration_since(frame.at) >= MAX_AGE {
                    add(&stats.stale, 1);
                } else {
                    out.push(frame);
                }
            }
        }
    }
}

impl Control {
    pub(super) fn check_artsync(&self, cfg: Config, sync: bool) -> Result<()> {
        if cfg.protocol != Protocol::Art || !cfg.input() {
            if sync {
                return Err("ARTSYNC exige une entrée ARTNET".into());
            }
            return Ok(());
        }
        // A marker cannot identify a physical port. Exclude simultaneous
        // sources on a socket or universe, in either order of authorization.
        let shared = self.shared.lock().unwrap_or_else(|p| p.into_inner());
        let conflict = shared.iter().flatten().any(|lane| {
            let other = lane.cfg;
            other.input()
                && other.protocol == Protocol::Art
                && (sync || matches!(lane.mail, Mail::Sync(_)))
                && (cfg.local == other.local
                    || (cfg.first <= other.last && other.first <= cfg.last))
        });
        drop(shared);
        if conflict {
            Err("ARTSYNC exige une socket d’entrée et des univers Art-Net exclusifs".into())
        } else {
            Ok(())
        }
    }

    pub(super) fn artsync(&self, tag: u64, now: Instant) -> String {
        // Do not hold the render gate while reading mail or formatting.
        let lanes = self
            .shared
            .lock()
            .unwrap_or_else(|p| p.into_inner())
            .clone();
        let mut out = format!("NET ARTSYNC #{tag} revision={} inputs=", self.revision);
        let mut separator = "";
        for lane in lanes.iter().flatten() {
            let Mail::Sync(mail) = &lane.mail else {
                continue;
            };
            let index = lane.cfg.slot;
            let Some(selected) = &self.slots[index] else {
                continue;
            };
            let (report, state, count) = {
                let mut input = mail.lock().unwrap_or_else(|p| p.into_inner());
                if !lane.active() || mail.is_poisoned() {
                    (input.report, "FAULT", 0)
                } else {
                    input.expire(now, &lane.stats);
                    if input.synchronous {
                        (input.report, "SYNC", input.count)
                    } else {
                        (input.report, "ASYNC", 0)
                    }
                }
            };
            let _ = write!(
                out,
                "{separator}{}@{}@{state}@",
                index + 1,
                selected.generation
            );
            if let Some(at) = report.last_sync {
                let ms = now
                    .saturating_duration_since(at)
                    .as_millis()
                    .min(u128::from(u64::MAX));
                let _ = write!(out, "{ms}");
            } else {
                out.push('-');
            }
            let _ = write!(
                out,
                "@{count}@{}@{}@{}@{}",
                report.syncs, report.batches, report.discarded, report.timeouts
            );
            separator = ",";
        }
        if separator.is_empty() {
            out.push('-');
        }
        out
    }
}
