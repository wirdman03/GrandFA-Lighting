//! Datagram validation is deliberately independent of the wire encoders.
//! Keep the actual length so a short frame cannot clear absent attributes.
use super::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Origin {
    Physical(u8),
    Cid(Cid),
}

pub(super) struct Packet<'a> {
    origin: Origin,
    pub(super) universe: u16,
    pub(super) sync_address: u16,
    pub(super) loss_fallback: bool,
    sequence: u8,
    priority: u8,
    ended: bool,
    levels: &'a [u8],
}

impl<'a> Packet<'a> {
    pub(super) fn parse(protocol: Protocol, bytes: &'a [u8]) -> Option<Self> {
        match protocol {
            Protocol::Art => Self::art(bytes),
            Protocol::Sacn => Self::sacn(bytes, false),
        }
    }

    fn art(p: &'a [u8]) -> Option<Self> {
        if !(20..=530).contains(&p.len()) || &p[..12] != b"Art-Net\0\x00\x50\x00\x0e" {
            return None;
        }
        let address = u16::from_le_bytes([p[14], p[15]]);
        let len = u16::from_be_bytes([p[16], p[17]]) as usize;
        if address >= 32768 || len != p.len() - 18 || len % 2 != 0 {
            return None;
        }
        Some(Self {
            origin: Origin::Physical(p[13]),
            universe: address + 1,
            sync_address: 0,
            loss_fallback: false,
            sequence: p[12],
            priority: 100,
            ended: false,
            levels: &p[18..],
        })
    }

    // Keep the old parser strict on all ordinary and multicast lanes.
    pub(super) fn sacn(p: &'a [u8], allow_sync: bool) -> Option<Self> {
        if !(126..=638).contains(&p.len())
            || &p[..16] != b"\0\x10\0\0ASC-E1.17\0\0\0"
            || p[18..22] != [0, 0, 0, 4]
            || p[40..44] != [0, 0, 0, 2]
            || p[117..123] != [2, 0xa1, 0, 0, 0, 1]
            || p[125] != 0
            || p[108] > 200
            || p[112] & 0x80 != 0
        {
            return None;
        }
        let sync_address = u16::from_be_bytes([p[109], p[110]]);
        if sync_address > 63999
            || (!allow_sync && (sync_address != 0 || !matches!(p[112], 0 | 0x40)))
        {
            return None;
        }
        for offset in [16, 38, 115] {
            let field = u16::from_be_bytes([p[offset], p[offset + 1]]);
            if field != 0x7000 | ((p.len() - offset) as u16) {
                return None;
            }
        }
        let cid: Cid = p[22..38].try_into().ok()?;
        let universe = u16::from_be_bytes([p[113], p[114]]);
        let count = u16::from_be_bytes([p[123], p[124]]) as usize;
        if cid == [0; 16] || !(1..=63999).contains(&universe) || count != p.len() - 125 {
            return None;
        }
        let end = p[44..108].iter().position(|&b| b == 0)?;
        std::str::from_utf8(&p[44..44 + end]).ok()?;
        Some(Self {
            origin: Origin::Cid(cid),
            universe,
            sequence: p[111],
            priority: p[108],
            sync_address,
            // E1.31-2018 §6.2.6. Ignore the five reserved low bits
            // on this optional profile only. The high preview bit was refused.
            loss_fallback: p[112] & 0x20 != 0,
            ended: p[112] & 0x40 != 0,
            levels: &p[126..],
        })
    }

    pub(super) fn matches(&self, lane: &Lane) -> bool {
        let cfg = lane.cfg;
        cfg.contains(self.universe)
            && match (cfg.source, self.origin) {
                (Some(Source::ArtNet(_)), Origin::Physical(port)) => port == cfg.physical,
                (Some(Source::Sacn(expected)), Origin::Cid(cid)) => {
                    cid == expected && cid != wire::LAB_CID && Some(cid) != lane.cid
                }
                _ => false,
            }
    }

    pub(super) fn frame(&self, source: Source, at: Instant) -> Frame {
        let mut data = [0; 512];
        data[..self.levels.len()].copy_from_slice(self.levels);
        Frame {
            source,
            at,
            universe: self.universe,
            sequence: self.sequence,
            priority: self.priority,
            ended: self.ended,
            data,
            len: self.levels.len(),
        }
    }
}

#[cfg_attr(test, derive(Debug, PartialEq, Eq))]
#[derive(Default, Clone, Copy)]
pub(super) struct Sequence {
    last: Option<(Instant, u8)>,
}

impl Sequence {
    /// A forward gap is an estimate. Never count skipped Art-Net zero
    /// or infer a gap across an idle timeout or a disabled sequence.
    pub(super) fn accept(&mut self, frame: &Frame) -> Option<u64> {
        let mut missed = 0;
        if let Some((at, seq)) = self.last {
            // Windows may round a negative QPC tick to zero when taking
            // a duration. Reject backwards timestamps before subtraction,
            // including unordered ArtDmx and sequence wrap-around.
            if frame.at < at {
                return None;
            }
            let elapsed = frame.at.duration_since(at);
            match frame.source {
                Source::Sacn(_) if elapsed < multicast::LOSS => {
                    // End markers are ordered exactly like other data packets.
                    missed = wire::sacn_gap(seq, frame.sequence)?;
                }
                Source::ArtNet(_) if elapsed < Duration::from_millis(wire::ARTNET_IDLE_MS) => {
                    missed = wire::artnet_gap(seq, frame.sequence)?;
                }
                _ => {}
            }
        }
        self.last = Some((frame.at, frame.sequence));
        Some(missed)
    }
}

pub(super) enum Update {
    Idle,
    Sent,
    Failed,
}

#[derive(Default)]
pub(super) struct Output {
    sequence: u8,
    active: bool,
    last: Option<Instant>,
    repeats: u8,
    levels: Option<[u8; 512]>,
}

impl Output {
    /// Discovery follows complete UDP writes, not configured ranges or
    /// attempted writes. A termination withdraws the stream immediately.
    pub(super) fn transmitting(&self, now: Instant) -> bool {
        self.active
            && self
                .last
                .is_some_and(|at| now >= at && now.duration_since(at) < multicast::LOSS)
    }

    fn advance(&mut self, lane: &Lane, universe: u16) -> u8 {
        self.sequence = match (&lane.sender, &lane.ordinary) {
            (Some(sender), _) => sender.next_data(universe),
            (None, Some(series)) => series.reserve(universe),
            (None, None) => match &lane.art {
                Some(series) => series.reserve(universe),
                None => self.sequence.wrapping_add(1),
            },
        };
        if lane.cfg.protocol == Protocol::Art && self.sequence == 0 {
            self.sequence = 1;
        }
        self.sequence
    }

    fn transfer(
        &self,
        socket: &dyn Datagram,
        lane: &Lane,
        universe: u16,
        bytes: &[u8],
        end: bool,
        now: Instant,
    ) -> bool {
        // The control side also waits for this worker to complete retirement
        // before acknowledging OFF. Termination is the only post-disable send.
        if !end && !lane.active() {
            return false;
        }
        match lane.write_udp(socket, bytes, lane.cfg.destination(universe)) {
            Ok(size) if size == bytes.len() => {
                if let Some(sender) = &lane.sender {
                    sender.record_data(universe, self.sequence);
                }
                if end {
                    add(&lane.stats.terminated, 1);
                } else {
                    add(&lane.stats.sent, 1);
                }
                lane.record_group(universe, now, lane.cfg.priority, self.sequence, end, 0);
                lane.stats.mark(lane.origin, now);
                true
            }
            Err(e)
                if matches!(
                    e.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                ) =>
            {
                add(&lane.stats.blocked, 1);
                add(&lane.stats.dropped, 1);
                false
            }
            _ => {
                if end {
                    add(&lane.stats.errors, 1);
                } else {
                    lane.stats.fail(IO);
                }
                false
            }
        }
    }

    pub(super) fn update(
        &mut self,
        socket: &dyn Datagram,
        lane: &Lane,
        universe: u16,
        values: Option<&[u8; 512]>,
        now: Instant,
    ) -> Update {
        let Some(values) = values else {
            return if self.stop(socket, lane, universe, now) {
                Update::Idle
            } else {
                Update::Failed
            };
        };
        let changed = self.levels.as_ref() != Some(values);
        if !changed
            && lane.cfg.protocol == Protocol::Sacn
            && self.repeats >= 3
            && self
                .last
                .is_some_and(|at| now.saturating_duration_since(at) < Duration::from_millis(900))
        {
            return Update::Idle;
        }
        let seq = self.advance(lane, universe);
        let sent = match lane.cfg.protocol {
            Protocol::Art => self.transfer(
                socket,
                lane,
                universe,
                &wire::art_dmx(universe, seq, values),
                false,
                now,
            ),
            Protocol::Sacn => {
                let Some(cid) = lane.cid else {
                    lane.stats.fail(IO);
                    return Update::Failed;
                };
                let Ok(mut p) = wire::sacn_data(universe, seq, lane.cfg.priority, cid, values)
                else {
                    lane.stats.fail(IO);
                    return Update::Failed;
                };
                if let Some(sender) = &lane.sender {
                    p[109..111].copy_from_slice(&sender.address.to_be_bytes());
                }
                self.transfer(socket, lane, universe, &p, false, now)
            }
        };
        if sent {
            self.active = true;
            self.last = Some(now);
            self.repeats = if changed {
                0
            } else {
                self.repeats.saturating_add(1)
            };
            self.levels = Some(*values);
            Update::Sent
        } else {
            Update::Failed
        }
    }

    pub(super) fn stop(
        &mut self,
        socket: &dyn Datagram,
        lane: &Lane,
        universe: u16,
        now: Instant,
    ) -> bool {
        // Clear the last levels even if the receiver ignores Stream_Terminated.
        self.levels = None;
        if !std::mem::take(&mut self.active) || lane.cfg.protocol != Protocol::Sacn {
            return true;
        }
        let Some(cid) = lane.cid else { return false };
        let mut complete = true;
        for _ in 0..3 {
            let seq = self.advance(lane, universe);
            if let Ok(mut end) = wire::sacn_data(universe, seq, lane.cfg.priority, cid, &[0; 512]) {
                end[112] = 0x40;
                complete &= self.transfer(socket, lane, universe, &end, true, now);
            } else {
                complete = false;
            }
        }
        complete
    }
}
