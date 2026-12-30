//! Explicit IPv4 E1.31 memberships. One group per universe, independently
//! monitored for each configured source. No peer-provided group addresses.
use super::*;
use std::fmt::Write;

pub(super) const PORT: u16 = 5568;
pub(super) const LOSS: Duration = Duration::from_millis(wire::SACN_LOSS_MS);

pub(super) fn destination(universe: u16) -> SocketAddrV4 {
    let [hi, lo] = universe.to_be_bytes();
    SocketAddrV4::new(Ipv4Addr::new(239, 255, hi, lo), PORT)
}

/// Obtained from the kernel on the received datagram, never inferred from
/// the sACN universe, source IP, membership list or wildcard bind address.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Destination {
    pub address: Ipv4Addr,
    pub index: u32,
}

#[derive(Default, Clone, Copy)]
pub(super) struct Group {
    at: Option<Instant>,
    priority: u8,
    sequence: u8,
    ended: bool,
    count: u64,
    gaps: u64,
    ends: u64,
}

impl Lane {
    pub(super) fn record_group(
        &self,
        universe: u16,
        at: Instant,
        priority: u8,
        sequence: u8,
        ended: bool,
        gaps: u64,
    ) {
        if !self.cfg.multicast {
            return;
        }
        let index = usize::from(universe - self.cfg.first);
        // Only worker and editor use this lock. The editor copies the data
        // before any formatting and neither side holds a mailbox lock.
        let mut g = self.stats.groups[index]
            .lock()
            .unwrap_or_else(|p| p.into_inner());
        g.count = g.count.saturating_add(1);
        g.ends = g.ends.saturating_add(u64::from(ended));
        g.gaps = g.gaps.saturating_add(gaps);
        g.at = Some(at);
        g.priority = priority;
        g.sequence = sequence;
        g.ended = ended;
    }
}

impl Control {
    pub(super) fn groups(&self, tag: u64, now: Instant) -> String {
        let mut out = format!("NET GROUPS #{tag} revision={} groups=", self.revision);
        let mut empty = true;
        for s in self.slots.iter().flatten().filter(|s| s.cfg.multicast) {
            for (u, lock) in (s.cfg.first..=s.cfg.last).zip(&s.stats.groups) {
                let g = *lock.lock().unwrap_or_else(|p| p.into_inner());
                let age = g.at.map(|at| now.saturating_duration_since(at));
                let state = if !s.armed {
                    "READY"
                } else if s.stats.fault.load(Ordering::Acquire) != NO_FAULT {
                    "FAULT"
                } else if g.ended {
                    "END"
                } else {
                    match age {
                        None => "WAIT",
                        Some(t) if t >= LOSS => "LOST",
                        Some(_) => "LIVE",
                    }
                };
                if !empty {
                    out.push(',');
                }
                empty = false;
                let _ = write!(
                    out,
                    "{}@{u}@{}@{}@{state}@",
                    s.cfg.slot + 1,
                    destination(u),
                    s.generation
                );
                if let Some(age) = age {
                    let _ = write!(
                        out,
                        "{}@{}@{}",
                        age.as_millis().min(u128::from(u64::MAX)),
                        g.priority,
                        g.sequence
                    );
                } else {
                    out.push_str("-@-@-");
                }
                let _ = write!(out, "@{}@{}@{}", g.count, g.gaps, g.ends);
            }
        }
        if empty {
            out.push('-');
        }
        out
    }
}

// Tests can only inject simulated multicast transports. No native calls.
#[cfg(test)]
pub(super) fn open(_: Config) -> io::Result<Box<dyn Datagram>> {
    Err(io::ErrorKind::Unsupported.into())
}

#[cfg(all(
    not(test),
    target_endian = "little",
    target_pointer_width = "64",
    any(target_os = "linux", target_os = "macos", windows)
))]
pub(super) use super::native::open;

#[cfg(all(
    not(test),
    not(all(
        target_endian = "little",
        target_pointer_width = "64",
        any(target_os = "linux", target_os = "macos", windows)
    ))
))]
pub(super) fn open(_: Config) -> io::Result<Box<dyn Datagram>> {
    Err(io::Error::new(
        io::ErrorKind::Unsupported,
        "interface et destination SACNMC non vérifiables sur cette plateforme",
    ))
}

#[test]
fn saturated_maximal_group_page_stays_below_the_reply_limit() {
    let (mut c, _) = start();
    c.command("NET CID 0 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
        .unwrap();
    for n in 1..=ENDPOINTS {
        c.command(&format!(
            "NET CONFIG {n} {n} IN SACNMC 192.0.2.1/24:5568 192.0.2.2:5568 63992 63999 {n:032X} -"
        ))
        .unwrap();
        let s = c.slots[n - 1].as_mut().unwrap();
        s.generation = u64::MAX;
        s.armed = true;
        let mut lane = Lane::new(s.cfg, c.cid, s.origin);
        lane.stats = s.stats.clone();
        for (universe, lock) in (s.cfg.first..=s.cfg.last).zip(&s.stats.groups) {
            *lock.lock().unwrap() = Group {
                count: u64::MAX,
                gaps: u64::MAX,
                ends: u64::MAX,
                ..Group::default()
            };
            lane.record_group(universe, s.origin, 200, 255, true, 42);
        }
    }
    c.revision = u64::MAX;
    let reply = c.groups(u64::MAX, Instant::now());
    let suffix = format!("@200@255@{0}@{0}@{0}", u64::MAX);
    assert_eq!(reply.matches(&suffix).count(), UNIVERSES);
    // Even reserving twenty decimal digits for each individual age.
    assert!(reply.len() + 4 + 20 * UNIVERSES <= 32768);
}
