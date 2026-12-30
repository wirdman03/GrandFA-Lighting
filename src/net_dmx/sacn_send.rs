//! Voluntary E1.31-2018 unicast output. A marker can only follow complete
//! local UDP writes for the same accepted image, never a later retry.
//! The editor owns the history. Ordinary outputs may share a universe
//! across sockets. Only synchronized output requires an exclusive writer.
//! No timer, socket, lock or allocation is added to the render path.
use super::*;
use protocol::{Output, Update};
use std::fmt::Write;

const PRODUCERS: usize = 2;

// Table 4-2 and §6.3.4. Both reserved octets are zero.
fn marker(cid: Cid, address: u16, sequence: u8) -> [u8; 49] {
    let mut p = [0; 49];
    p[..16].copy_from_slice(b"\0\x10\0\0ASC-E1.17\0\0\0");
    p[16..18].copy_from_slice(&0x7021u16.to_be_bytes());
    p[18..22].copy_from_slice(&8u32.to_be_bytes());
    p[22..38].copy_from_slice(&cid);
    p[38..40].copy_from_slice(&0x700bu16.to_be_bytes());
    p[40..44].copy_from_slice(&1u32.to_be_bytes());
    p[44] = sequence;
    p[45..47].copy_from_slice(&address.to_be_bytes());
    p
}

// Only sequence bytes and a source identity survive clean OFF / ARM.
// Data universes are limited by NET CONFIG, sync addresses by NET ARM.
// Copying a port's old mailbox or levels into a new generation is impossible.
pub(super) struct Series {
    cid: Cid,
    data: Box<[AtomicU8]>,
    markers: Box<[AtomicU8]>,
}

impl Series {
    // One E1.31 data counter per source and universe, even for simultaneous
    // unicast destinations. An attempted write consumes a number. A failure
    // must never roll back a different worker's more recent reservation.
    pub(super) fn reserve(&self, universe: u16) -> u8 {
        self.data[usize::from(universe) - 1]
            .fetch_add(1, Ordering::Relaxed)
            .wrapping_add(1)
    }

    fn new(cid: Cid) -> Self {
        Self {
            cid,
            data: (0..32768).map(|_| AtomicU8::new(0)).collect(),
            markers: (0..63999).map(|_| AtomicU8::new(0)).collect(),
        }
    }
}

#[derive(Default)]
pub(super) struct Ledger {
    active: Option<Arc<Sender>>,
    // Both the armed source and the most recently retired source fit here.
    // CID cannot change while any sACN output is armed.
    banks: VecDeque<(Instant, Arc<Series>)>,
    uncertain: Option<Instant>,
}

impl Ledger {
    // Do not evict a recent source whose receiver can still reject a reset.
    // Compare the instants before subtracting (one QPC tick on Windows).
    fn retry_ms(&self, cid: Option<Cid>, now: Instant) -> u64 {
        self.wait_ms(cid, now, self.uncertain)
    }

    fn wait_ms(&self, cid: Option<Cid>, now: Instant, mut since: Option<Instant>) -> u64 {
        let full = self.banks.len() >= PRODUCERS
            && cid.is_some_and(|id| !self.banks.iter().any(|(_, s)| s.cid == id));
        if full {
            since = since.max(self.banks.front().map(|(at, _)| *at));
        }
        let Some(at) = since else { return 0 };
        let Some(until) = at.checked_add(multicast::LOSS) else {
            return wire::SACN_LOSS_MS;
        };
        if now >= until {
            return 0;
        }
        until
            .saturating_duration_since(now)
            .as_nanos()
            .div_ceil(1_000_000)
            .clamp(1, wire::SACN_LOSS_MS as u128) as u64
    }

    pub(super) fn ordinary(&self, cid: Option<Cid>, now: Instant) -> Result<Arc<Series>> {
        let cid = cid
            .filter(|id| *id != wire::LAB_CID && *id != [0; 16])
            .ok_or("CID de sortie absent ou réservé")?;
        // Uncertain marker retirement only guards future synchronized sets.
        let retry = self.wait_ms(Some(cid), now, None);
        if retry != 0 {
            return Err(format!("protection de reprise sACN, attendre {retry} ms"));
        }
        Ok(self
            .banks
            .iter()
            .find(|(_, s)| s.cid == cid)
            .map(|(_, s)| s.clone())
            .unwrap_or_else(|| Arc::new(Series::new(cid))))
    }

    // No failed bind or rejected arm may change the counter history.
    pub(super) fn remember(&mut self, at: Instant, series: Arc<Series>) {
        self.banks.retain(|(_, s)| s.cid != series.cid);
        if self.banks.len() >= PRODUCERS {
            self.banks.pop_front();
        }
        self.banks.push_back((at, series));
    }

    pub(super) fn activate(&mut self, sender: Arc<Sender>) {
        self.remember(sender.earliest, sender.series.clone());
        self.active = Some(sender);
    }
}

#[derive(Clone, Copy, Default)]
struct Report {
    last: Option<(Instant, u8)>,
    sent: u64,
    present: u16,
    aborted: u64,
    partial: u8,
}

pub(super) struct Sender {
    slot: usize,
    pub(super) address: u16,
    pub(super) earliest: Instant,
    series: Arc<Series>,
    report: Mutex<Report>,
}

impl Sender {
    pub(super) fn next_data(&self, universe: u16) -> u8 {
        self.series.data[usize::from(universe) - 1]
            .load(Ordering::Relaxed)
            .wrapping_add(1)
    }

    pub(super) fn record_data(&self, universe: u16, sequence: u8) {
        self.series.data[usize::from(universe) - 1].store(sequence, Ordering::Relaxed);
    }

    fn abort(&self, lane: &Lane, reason: u8, partial: u8) {
        if lane.enabled.load(Ordering::Acquire) {
            if reason == STALLED {
                add(&lane.stats.stale, 1);
            }
            lane.stats.fail(reason);
        }
        let mut report = self.report.lock().unwrap_or_else(|e| e.into_inner());
        report.present = 0;
        report.aborted = report.aborted.saturating_add(1);
        report.partial = partial;
    }

    fn send_marker(&self, socket: &dyn Datagram, lane: &Lane) -> Option<u8> {
        let counter = &self.series.markers[usize::from(self.address) - 1];
        let sequence = counter.load(Ordering::Relaxed).wrapping_add(1);
        let packet = marker(self.series.cid, self.address, sequence);
        if !lane.active() {
            return None;
        }
        match lane.write_udp(socket, &packet, lane.cfg.peer) {
            Ok(n) if n == packet.len() => {
                counter.store(sequence, Ordering::Relaxed);
                Some(sequence)
            }
            Err(e)
                if matches!(
                    e.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                ) =>
            {
                add(&lane.stats.blocked, 1);
                add(&lane.stats.dropped, 1);
                None
            }
            _ => None,
        }
    }

    // All driver operations here are non-blocking. Resample the monotonic
    // clock after prior ports, header processing and every data handoff.
    // Failure is terminal, since a future marker could publish a partial set.
    pub(super) fn publish(
        &self,
        socket: &dyn Datagram,
        lane: &Lane,
        streams: &mut [Output],
        image: &Latest,
        mut now: Instant,
        mut clock: impl FnMut() -> Instant,
    ) -> Instant {
        let deadline = image.at.and_then(|at| at.checked_add(MAX_AGE));
        let fresh = |last, at| at >= last && deadline.is_some_and(|limit| at < limit);
        let mut sent = 0u8;
        let mut present = 0u16;
        for (i, (stream, values)) in streams.iter_mut().zip(&image.frames).enumerate() {
            if !lane.active() {
                return now;
            }
            let at = clock();
            if !fresh(now, at) {
                self.abort(lane, STALLED, sent);
                return now;
            }
            now = at;
            let universe = lane.cfg.first + i as u16;
            if values.is_some() {
                present |= 1 << i;
            }
            match stream.update(socket, lane, universe, values.as_ref(), now) {
                Update::Idle => (),
                Update::Sent => sent += 1,
                Update::Failed => {
                    self.abort(lane, IO, sent);
                    return now;
                }
            }
        }
        let marker = if sent != 0 {
            let at = clock();
            if !fresh(now, at) {
                self.abort(lane, STALLED, sent);
                return now;
            }
            now = at;
            let Some(sequence) = self.send_marker(socket, lane) else {
                self.abort(lane, IO, sent);
                return now;
            };
            Some(sequence)
        } else {
            None
        };
        let mut report = self.report.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(sequence) = marker {
            report.sent = report.sent.saturating_add(1);
            report.last = Some((now, sequence));
        }
        report.present = present;
        now
    }
}

impl Control {
    pub(super) fn prepare_send(
        &self,
        cfg: Config,
        address: Option<u16>,
        now: Instant,
    ) -> Result<Option<Arc<Sender>>> {
        let overlaps = |other: Config| cfg.first <= other.last && other.first <= cfg.last;
        let Some(address) = address else {
            if cfg.sacn_output()
                && self
                    .sending
                    .active
                    .as_ref()
                    .and_then(|s| self.slots[s.slot].as_ref())
                    .is_some_and(|active| overlaps(active.cfg))
            {
                return Err("univers réservé par la sortie SACNSEND".into());
            }
            return Ok(None);
        };
        if !cfg.sacn_output() || cfg.multicast || !(1..=63999).contains(&address) {
            return Err(
                "SACNSEND exige une sortie SACN unicast et une adresse entre 1 et 63999".into(),
            );
        }
        let cid = self
            .cid
            .filter(|id| *id != wire::LAB_CID && *id != [0; 16])
            .ok_or("CID de sortie absent ou réservé")?;
        if self.sending.active.is_some() {
            return Err("couper la sortie SACNSEND précédente".into());
        }
        if self
            .slots
            .iter()
            .flatten()
            .any(|s| s.armed && s.cfg.sacn_output() && overlaps(s.cfg))
        {
            return Err("univers déjà émis par une autre sortie sACN".into());
        }
        let retry = self.sending.retry_ms(Some(cid), now);
        if retry != 0 {
            return Err(format!(
                "protection de reprise SACNSEND, attendre {retry} ms"
            ));
        }
        let (earliest, series) = self
            .sending
            .banks
            .iter()
            .find(|(_, s)| s.cid == cid)
            .map(|(end, s)| (end.checked_add(PERIOD).unwrap_or(*end).max(now), s.clone()))
            .unwrap_or_else(|| (now, Arc::new(Series::new(cid))));
        Ok(Some(Arc::new(Sender {
            slot: cfg.slot,
            address,
            earliest,
            series,
            report: Mutex::default(),
        })))
    }

    /// Called after the last possible UDP operation for this generation.
    /// Keep only counters. No endpoint, transmission rights or levels remain.
    pub(super) fn retire_send(&mut self, slot: Option<usize>, now: Instant) {
        // Retire only after detach/join. This also timestamps a general OFF
        // before the editor forgets the live configuration and CID.
        let ordinary = self.slots.iter().enumerate().any(|(i, selected)| {
            selected
                .as_ref()
                .is_some_and(|s| s.cfg.sacn_output() && slot.map_or(s.armed, |n| n == i))
        });
        if ordinary {
            if let Some((at, _)) = self
                .sending
                .banks
                .iter_mut()
                .find(|(_, s)| Some(s.cid) == self.cid)
            {
                *at = now;
            }
        }
        let Some(source) = self
            .sending
            .active
            .take_if(|s| slot.is_none_or(|n| s.slot == n))
        else {
            return;
        };
        let uncertain = self.slots[source.slot].as_ref().is_none_or(|s| {
            s.stats.fault.load(Ordering::Acquire) != NO_FAULT
                || s.stats.errors.load(Ordering::Relaxed) != 0
                || s.stats.blocked.load(Ordering::Relaxed) != 0
        });
        if uncertain {
            self.sending.uncertain = Some(now);
        }
        self.sending.remember(now, source.series.clone());
    }

    pub(super) fn send_status(&self, tag: u64, now: Instant) -> String {
        let mut text = format!(
            "NET SACNSEND #{tag} revision={} retry_ms={} output=",
            self.revision,
            self.sending.retry_ms(self.cid, now)
        );
        let Some((source, slot)) = self
            .sending
            .active
            .as_ref()
            .and_then(|s| self.slots[s.slot].as_ref().map(|slot| (s, slot)))
        else {
            text.push('-');
            return text;
        };
        let r = *source.report.lock().unwrap_or_else(|e| e.into_inner());
        let (mode, present) = if slot.stats.fault.load(Ordering::Acquire) != NO_FAULT {
            ("FAULT", 0)
        } else if r.present == 0 {
            ("WAIT", 0)
        } else {
            ("LIVE", r.present)
        };
        let _ = write!(
            text,
            "{}@{}@{}@{mode}@",
            source.slot + 1,
            slot.generation,
            source.address
        );
        if let Some((at, seq)) = r.last {
            let age = now
                .saturating_duration_since(at)
                .as_millis()
                .min(u64::MAX as u128);
            let _ = write!(text, "{age}@{present}@{}@{seq}", r.sent);
        } else {
            let _ = write!(text, "-@{present}@0@-");
        }
        let _ = write!(text, "@{}@{}", r.aborted, r.partial);
        text
    }
}
