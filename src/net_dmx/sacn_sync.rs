//! Voluntary E1.31-2018 unicast receive profile, §§ 6.2–6.3, 6.7 and 11.
//! The same local socket, peer, CID and synchronization address form one
//! domain. One worker publishes its marker once, even across multiple lines.
use super::*;
use protocol::{Packet, Sequence};
use std::fmt::Write;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Marker {
    cid: Cid,
    sequence: u8,
    address: u16,
}

impl Marker {
    pub(super) fn parse(p: &[u8]) -> Option<Self> {
        // Table 4-2. Exact root and framing lengths. Octets 47 and 48
        // are reserved and ignored by receivers under §6.3.4.
        if p.len() != 49
            || &p[..16] != b"\0\x10\0\0ASC-E1.17\0\0\0"
            || p[16..22] != [0x70, 0x21, 0, 0, 0, 8]
            || p[38..44] != [0x70, 0x0b, 0, 0, 0, 1]
        {
            return None;
        }
        let cid: Cid = p[22..38].try_into().ok()?;
        let address = u16::from_be_bytes([p[45], p[46]]);
        if cid == [0; 16] || !(1..=63999).contains(&address) {
            return None;
        }
        Some(Self {
            cid,
            sequence: p[44],
            address,
        })
    }

    pub(super) fn matches(self, lane: &Lane, group: &Group) -> bool {
        self.address == group.address
            && lane.cfg.source == Some(Source::Sacn(self.cid))
            && self.cid != wire::LAB_CID
            && lane.cid.is_some_and(|own| own != self.cid)
    }
}

fn elapsed(at: Instant, now: Instant, duration: Duration) -> bool {
    // Compare instants directly, including on platforms where subtracting
    // two close readings rounds away a one-tick clock regression.
    at.checked_add(duration)
        .is_some_and(|deadline| now >= deadline)
}

#[derive(Default, Clone, Copy)]
struct Report {
    last: Option<(Instant, u8)>,
    active: bool,
    syncs: u64,
    batches: u64,
    discarded: u64,
    timeouts: u64,
    rejected: u64,
    missed: u64,
}

struct Ready {
    frame: Frame,
    // None for unsynchronized data or stream termination.
    marker: Option<Instant>,
}

#[derive(Default)]
struct Universe {
    pending: Option<Frame>,
    ready: Option<Ready>,
}

struct Member {
    since: Instant,
    stats: Arc<Counts>,
    slots: Vec<Universe>,
    report: Report,
}

impl Member {
    fn new(lane: &Lane, since: Instant) -> Self {
        Self {
            since,
            stats: lane.stats.clone(),
            slots: (0..lane.cfg.span()).map(|_| Universe::default()).collect(),
            report: Report::default(),
        }
    }

    fn discard(&mut self, n: usize, stale: bool) {
        if n != 0 {
            self.report.discarded = self.report.discarded.saturating_add(n as u64);
            add(
                if stale {
                    &self.stats.stale
                } else {
                    &self.stats.dropped
                },
                n as u64,
            );
        }
    }

    fn expire(&mut self, now: Instant, lost: bool) {
        let mut n = 0;
        for slot in &mut self.slots {
            if slot
                .pending
                .as_ref()
                .is_some_and(|p| lost || elapsed(p.at, now, MAX_AGE))
            {
                slot.pending = None;
                n += 1;
            }
            // An end contains no levels. Preserve the first withdrawal
            // until a capture can see it, even if the renderer was busy.
            if slot.ready.as_ref().is_some_and(|r| {
                !r.frame.ended
                    && ((lost && r.marker.is_some()) || elapsed(r.frame.at, now, MAX_AGE))
            }) {
                slot.ready = None;
                n += 1;
            }
        }
        self.discard(n, true);
    }

    fn data(&mut self, index: usize, mut frame: Frame, address: u16, fallback: bool) {
        let slot = &mut self.slots[index];
        if slot.ready.as_ref().is_some_and(|r| r.frame.ended) {
            // Later levels and redundant ends cannot hide the first end.
            self.discard(1, false);
            return;
        }
        let lost = self.report.last.is_some() && !self.report.active;
        if frame.ended || address == 0 || (lost && fallback) {
            if frame.ended {
                frame.len = 0;
            }
            let mut discarded = usize::from(slot.pending.take().is_some());
            discarded += usize::from(
                slot.ready
                    .replace(Ready {
                        frame,
                        marker: None,
                    })
                    .is_some(),
            );
            self.discard(discarded, false);
        } else {
            let discarded = usize::from(slot.pending.replace(frame).is_some());
            self.discard(discarded, false);
        }
    }

    fn marker(&mut self, at: Instant, seq: u8, missing: u64) {
        self.expire(at, false);
        let mut n = 0;
        for slot in &mut self.slots {
            if let Some(frame) = slot.pending.take() {
                // Unchanged universes need no refresh in this interval.
                // Only the most recent accepted update per universe wins.
                n += usize::from(
                    slot.ready
                        .replace(Ready {
                            frame,
                            marker: Some(at),
                        })
                        .is_some(),
                );
            }
        }
        self.discard(n, false);
        if self.report.last.is_some() {
            self.report.missed = self.report.missed.saturating_add(missing);
        }
        self.report.last = Some((at, seq));
        self.report.active = true;
        self.report.syncs = self.report.syncs.saturating_add(1);
    }

    fn take(&mut self, now: Instant, barrier: Option<Instant>, out: &mut Vec<Frame>) {
        self.expire(now, false);
        let mut synchronized = false;
        for slot in &mut self.slots {
            let Some(ready) = slot.ready.as_ref() else {
                continue;
            };
            if ready.frame.at > now || (ready.marker.is_some() && barrier.is_some_and(|t| t > now))
            {
                continue;
            }
            synchronized |= ready.marker.is_some();
            if let Some(ready) = slot.ready.take() {
                out.push(ready.frame);
            }
        }
        if synchronized {
            self.report.batches = self.report.batches.saturating_add(1);
        }
    }
}

#[derive(Default)]
struct Bank {
    members: [Option<Member>; ENDPOINTS],
    // Sequence history belongs to this address, independently from every
    // data universe. A late joining line must not make a duplicate valid.
    last: Option<(Instant, u8)>,
    watermark: Option<Instant>,
}

impl Bank {
    // A published image must not tear if one member expires before
    // capture. Withdraw that whole boundary and any still older releases.
    // Newer, independently closed images and direct traffic survive.
    fn valid_barrier(&mut self, now: Instant) -> Option<Instant> {
        let mut latest = None;
        let mut stale = None;
        for slot in self.members.iter().flatten().flat_map(|e| &e.slots) {
            let Some(Ready {
                frame,
                marker: Some(at),
            }) = &slot.ready
            else {
                continue;
            };
            latest = latest.max(Some(*at));
            if elapsed(frame.at, now, MAX_AGE) {
                stale = stale.max(Some(*at));
            }
        }
        if let Some(cut) = stale {
            for member in self.members.iter_mut().flatten() {
                let mut n = 0;
                for slot in &mut member.slots {
                    if slot
                        .ready
                        .as_ref()
                        .and_then(|r| r.marker)
                        .is_some_and(|m| m <= cut)
                    {
                        slot.ready = None;
                        n += 1;
                    }
                }
                member.discard(n, true);
            }
        }
        latest.filter(|at| Some(*at) > stale)
    }

    fn expire(&mut self, now: Instant) {
        let Some((last, _)) = self.last else { return };
        let Some(deadline) = last.checked_add(multicast::LOSS) else {
            return;
        };
        if now < deadline {
            return;
        }
        self.last = None;
        // The editor or renderer can win a lock race with an already
        // timestamped input. Do not let that input escape after timeout.
        self.watermark = self.watermark.max(Some(deadline));
        for entry in self.members.iter_mut().flatten() {
            if entry.report.active {
                entry.expire(now, true);
                entry.report.active = false;
                entry.report.timeouts = entry.report.timeouts.saturating_add(1);
            }
        }
    }

    fn event(&mut self, at: Instant) -> bool {
        if self.watermark.is_some_and(|prev| at < prev) {
            return false;
        }
        self.expire(at);
        self.watermark = Some(at);
        true
    }

    fn marker(&mut self, marker: Marker, at: Instant) {
        let gap = if !self.event(at) {
            None
        } else {
            self.last.map_or(Some(0), |(_, previous)| {
                wire::sacn_gap(previous, marker.sequence)
            })
        };
        if let Some(missing) = gap {
            self.valid_barrier(at);
            let mut any = false;
            for entry in self.members.iter_mut().flatten().filter(|e| at >= e.since) {
                entry.marker(at, marker.sequence, missing);
                any = true;
            }
            if any {
                self.last = Some((at, marker.sequence));
            }
        } else {
            for entry in self.members.iter_mut().flatten().filter(|e| at >= e.since) {
                entry.report.rejected = entry.report.rejected.saturating_add(1);
            }
        }
    }
}

pub(super) struct Group {
    address: u16,
    bank: Mutex<Bank>,
}

impl Group {
    #[cfg(test)]
    pub(super) fn while_locked(&self, f: impl FnOnce()) {
        let _lock = self.bank.try_lock().unwrap();
        f();
    }

    fn new(address: u16) -> Self {
        Self {
            address,
            bank: Mutex::default(),
        }
    }

    pub(super) fn join(&self, lane: &Lane, since: Instant) {
        let entry = Member::new(lane, since);
        let mut bank = self.bank.lock().unwrap_or_else(|e| e.into_inner());
        bank.members[lane.cfg.slot] = Some(entry);
    }

    pub(super) fn leave(&self, lane: &Lane) {
        let mut bank = self.bank.lock().unwrap_or_else(|e| e.into_inner());
        let entry = &mut bank.members[lane.cfg.slot];
        if entry
            .as_ref()
            .is_some_and(|m| Arc::ptr_eq(&m.stats, &lane.stats))
        {
            *entry = None;
        }
    }

    pub(super) fn marker(&self, lane: &Lane, marker: Marker, at: Instant) {
        let Ok(mut bank) = self.bank.lock() else {
            lane.stats.fail(IO);
            return;
        };
        if lane.active() && marker.matches(lane, self) {
            bank.marker(marker, at);
        }
    }

    pub(super) fn data(
        &self,
        lane: &Lane,
        packet: &Packet<'_>,
        index: usize,
        order: &mut Sequence,
        frame: Frame,
    ) {
        let stats = &lane.stats;
        let address = packet.sync_address;
        if address != 0 && address != self.address {
            add(&stats.foreign, 1);
            return;
        }
        let Ok(mut bank) = self.bank.lock() else {
            stats.fail(IO);
            return;
        };
        if !lane.active() || !bank.event(frame.at) {
            add(&stats.stale, 1);
            return;
        }
        let Some(entry) = &mut bank.members[lane.cfg.slot] else {
            return;
        };
        if !Arc::ptr_eq(stats, &entry.stats) || frame.at < entry.since {
            add(&stats.stale, 1);
            return;
        }
        let Some(missing) = order.accept(&frame) else {
            add(&stats.stale, 1);
            return;
        };
        add(&stats.lost, missing);
        if frame.ended {
            add(&stats.terminated, 1);
        }
        add(&stats.received, 1);
        stats.mark(lane.origin, frame.at);
        entry.data(index, frame, address, packet.loss_fallback);
    }
}

impl Group {
    // The render gate is already held. Take one snapshot of *all* lines
    // belonging to the marker. No OS operation, allocation, waiting, or
    // engine callback while holding the worker's mailbox.
    pub(super) fn capture(
        &self,
        now: Instant,
        slots: &[Option<Arc<Lane>>; ENDPOINTS],
        visited: &mut [bool; ENDPOINTS],
        incoming: &mut Vec<Frame>,
        apply: &mut impl FnMut(&Frame) -> usize,
    ) {
        let Ok(mut bank) = self.bank.try_lock() else {
            return;
        };
        let mut sizes = [0; ENDPOINTS];
        for (i, entry) in bank.members.iter().enumerate() {
            let Some(entry) = entry else { continue };
            if slots[i]
                .as_ref()
                .is_none_or(|lane| !lane.active() || !Arc::ptr_eq(&entry.stats, &lane.stats))
            {
                return;
            }
        }
        bank.expire(now);
        // Empty markers (or a retired member) must not push back a
        // previously released image. Use the latest *retained* boundary.
        let barrier = bank.valid_barrier(now);
        for (i, member) in bank.members.iter_mut().enumerate() {
            let Some(member) = member else { continue };
            visited[i] = true;
            let start = incoming.len();
            member.take(now, barrier, incoming);
            sizes[i] = incoming.len() - start;
        }
        drop(bank);

        let mut frames = incoming.drain(..);
        for (slot, n) in slots.iter().zip(sizes) {
            if let Some(lane) = slot {
                for frame in frames.by_ref().take(n) {
                    lane.stats.delivery(apply(&frame));
                }
            }
        }
    }
}

impl Control {
    pub(super) fn sync_group(&self, cfg: Config, address: u16) -> Result<Arc<Group>> {
        if cfg.multicast || !matches!(cfg.source, Some(Source::Sacn(_))) {
            return Err("SACNSYNC exige une entrée SACN unicast".into());
        }
        let slots = self.shared.lock().unwrap_or_else(|p| p.into_inner());
        for lane in slots.iter().flatten() {
            let Mail::SacnSync(group) = &lane.mail else {
                continue;
            };
            if lane.cfg.local == cfg.local && group.address == address {
                if lane.cfg.peer != cfg.peer || lane.cfg.source != cfg.source {
                    return Err(
                        "un seul pair et CID par adresse de synchronisation sur cette socket"
                            .into(),
                    );
                }
                if !lane.active() || group.bank.is_poisoned() {
                    return Err("couper les entrées en défaut de ce groupe".into());
                }
                return Ok(group.clone());
            }
        }
        drop(slots);
        Ok(Arc::new(Group::new(address)))
    }

    pub(super) fn sacn_sync(&self, tag: u64, now: Instant) -> String {
        let slots = self
            .shared
            .lock()
            .unwrap_or_else(|p| p.into_inner())
            .clone();
        let mut snapshot = [None; ENDPOINTS];
        for lane in slots.iter().flatten() {
            let Mail::SacnSync(group) = &lane.mail else {
                continue;
            };
            if snapshot[lane.cfg.slot].is_some() {
                continue;
            }
            let mut bank = group.bank.lock().unwrap_or_else(|p| p.into_inner());
            bank.expire(now);
            bank.valid_barrier(now);
            for (i, member) in bank.members.iter_mut().enumerate() {
                let Some(member) = member else { continue };
                let Some(lane) = &slots[i] else { continue };
                if !Arc::ptr_eq(&lane.stats, &member.stats) {
                    continue;
                }
                let (state, pending) = if !lane.active() || group.bank.is_poisoned() {
                    ("FAULT", 0)
                } else {
                    member.expire(now, false);
                    let state = if member.report.active {
                        "SYNC"
                    } else if member.report.last.is_some() {
                        "LOST"
                    } else {
                        "WAIT"
                    };
                    (
                        state,
                        member.slots.iter().filter(|s| s.pending.is_some()).count(),
                    )
                };
                snapshot[i] = Some((group.address, state, pending, member.report));
            }
        }
        let mut out = format!("NET SACNSYNC #{tag} revision={} inputs=", self.revision);
        let mut sep = "";
        for (i, row) in snapshot.into_iter().enumerate() {
            let Some((address, state, pending, report)) = row else {
                continue;
            };
            let Some(selection) = &self.slots[i] else {
                continue;
            };
            let _ = write!(
                out,
                "{sep}{}@{}@{address}@{state}@",
                i + 1,
                selection.generation
            );
            if let Some((at, _)) = report.last {
                let age = now
                    .saturating_duration_since(at)
                    .as_millis()
                    .min(u128::from(u64::MAX));
                let _ = write!(out, "{age}");
            } else {
                out.push('-');
            }
            let _ = write!(
                out,
                "@{pending}@{}@{}@{}@{}@",
                report.syncs, report.batches, report.discarded, report.timeouts
            );
            if let Some((_, seq)) = report.last {
                let _ = write!(out, "{seq}");
            } else {
                out.push('-');
            }
            let _ = write!(out, "@{}@{}", report.rejected, report.missed);
            sep = ",";
        }
        if sep.is_empty() {
            out.push('-');
        }
        out
    }
}
