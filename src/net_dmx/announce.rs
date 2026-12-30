//! Voluntary E1.31-2018 Universe Discovery, IPv4 only. A single source
//! advertises all its transmitted universes, or none. No network scan.
use super::*;
use protocol::Output;
use std::fmt::Write;

const INTERVAL: Duration = Duration::from_secs(10);
const GROUP: u16 = 64214;
const _: () = assert!(UNIVERSES <= 512); // One complete page by construction.
const _: () = assert!(ENDPOINTS <= u16::BITS as usize);

#[derive(Clone, Copy, PartialEq, Eq)]
struct List {
    ids: [u16; UNIVERSES],
    len: usize,
}

impl Default for List {
    fn default() -> Self {
        Self {
            ids: [0; UNIVERSES],
            len: 0,
        }
    }
}

impl List {
    fn values(&self) -> &[u16] {
        &self.ids[..self.len]
    }

    fn insert(&mut self, universe: u16) -> bool {
        if self.len >= UNIVERSES || !(1..=32768).contains(&universe) {
            return false;
        }
        self.ids[self.len] = universe;
        self.len += 1;
        true
    }

    fn sort(&mut self) {
        self.ids[..self.len].sort_unstable();
    }
}

/// The native socket only accepts this privately constructed one-page
/// type, and never an arbitrary destination or raw discovery datagram.
pub(super) struct Page {
    buffer: [u8; 120 + 2 * UNIVERSES],
    len: usize,
}

impl Page {
    fn encode(cid: Cid, list: &List) -> Option<Self> {
        if cid == [0; 16] || cid == wire::LAB_CID || list.len == 0 || list.len > UNIVERSES {
            return None;
        }
        let ids = list.values();
        if ids[0] == 0 || ids[list.len - 1] > 32768 || ids.windows(2).any(|v| v[0] >= v[1]) {
            return None;
        }
        let mut p = Self {
            buffer: [0; 120 + 2 * UNIVERSES],
            len: 120 + 2 * list.len,
        };
        crate::discovery::encode_sacn_page(&mut p.buffer[..p.len], cid, 0, 0, ids);
        Some(p)
    }

    pub(super) fn bytes(&self) -> &[u8] {
        &self.buffer[..self.len]
    }

    pub(super) fn destination(&self) -> SocketAddrV4 {
        multicast::destination(GROUP)
    }
}

#[derive(Default, Copy, Clone)]
struct Report {
    active: bool,
    blocked: bool,
    congested: bool,
    next: Option<Instant>,
    last: Option<Instant>,
    sent: u64,
    dropped: u64,
    errors: u64,
    missed: u64,
    advertised: List,
}

impl Report {
    fn state(&self, now: Instant, no_lane: bool) -> &'static str {
        if self.blocked || no_lane {
            "FAULT"
        } else if !self.active {
            "WAIT"
        } else if self.congested || (self.last.is_some() && self.next.is_some_and(|t| now >= t)) {
            "LATE"
        } else if self.last.is_none() {
            "WAIT"
        } else {
            "LIVE"
        }
    }

    fn fail(&mut self) {
        if !self.blocked {
            self.errors = self.errors.saturating_add(1);
        }
        self.blocked = true;
    }

    fn record(&mut self, now: Instant, ids: List, write: io::Result<usize>, len: usize) {
        match write {
            Ok(n) if n == len => {
                self.last = Some(now);
                self.advertised = ids;
                self.sent = self.sent.saturating_add(1);
                self.congested = false;
            }
            Err(error)
                if matches!(
                    error.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                ) =>
            {
                self.dropped = self.dropped.saturating_add(1);
                self.congested = true;
            }
            _ => self.fail(),
        }
    }
}

#[derive(Default)]
struct Schedule {
    report: Report,
    last_attempt: Option<Instant>,
    tried: List,
    extra: Option<Instant>,
}

impl Schedule {
    /// The regular and extra update clocks are independent. Neither can
    /// burst across an interval boundary, even after a long scheduling gap.
    /// A failed attempt also consumes its allowance.
    fn due(&mut self, now: Instant, ids: List) -> bool {
        let r = &mut self.report;
        let was_active = r.active;
        r.active = ids.len != 0;
        if !r.active || r.blocked || self.last_attempt.is_some_and(|t| now < t) {
            return false;
        }
        if let Some(next) = r.next.filter(|next| now > *next) {
            if was_active && self.last_attempt.is_some() {
                r.missed = r
                    .missed
                    .saturating_add(now.duration_since(next).as_secs() / INTERVAL.as_secs());
            }
        }
        if r.next.is_none_or(|next| now >= next) {
            r.next = Some(now + INTERVAL);
        } else if self.last_attempt.is_some()
            && !r.congested
            && self.tried != ids
            && self.extra.is_none_or(|next| now >= next)
        {
            self.extra = Some(now + INTERVAL);
        } else {
            return false;
        }
        self.tried = ids;
        self.last_attempt = Some(now);
        true
    }
}

pub(super) struct Publisher {
    local: SocketAddrV4,
    cid: Cid,
    schedule: Mutex<Schedule>,
}

impl Publisher {
    fn new(local: SocketAddrV4, cid: Cid, quiet_until: Option<Instant>) -> Self {
        let mut schedule = Schedule::default();
        schedule.report.next = quiet_until;
        Self {
            local,
            cid,
            schedule: Mutex::new(schedule),
        }
    }

    fn schedule(&self) -> std::sync::MutexGuard<'_, Schedule> {
        self.schedule.lock().unwrap_or_else(|e| e.into_inner())
    }

    pub(super) fn tick<'a>(
        &self,
        now: Instant,
        socket: &dyn Datagram,
        ports: impl Iterator<Item = (&'a Lane, &'a [Output])> + Clone,
    ) {
        let mut ids = List::default();
        let mut active = 0_u16;
        for (lane, streams) in ports.clone() {
            let c = lane.cfg;
            if !c.sacn_output()
                || !c.multicast
                || c.local != self.local
                || lane.cid != Some(self.cid)
                || !lane
                    .discovery
                    .as_deref()
                    .is_some_and(|p| std::ptr::eq(p, self))
                || streams.len() != c.span()
                || c.slot >= ENDPOINTS
            {
                self.schedule().report.fail();
                return;
            }
            if lane.active() {
                active |= 1 << c.slot;
                for (u, stream) in (c.first..=c.last).zip(streams) {
                    if stream.transmitting(now) && !ids.insert(u) {
                        self.schedule().report.fail();
                        return;
                    }
                }
            }
        }
        ids.sort();
        if !self.schedule().due(now, ids) {
            return;
        }
        let Some(page) = Page::encode(self.cid, &ids) else {
            self.schedule().report.fail();
            return;
        };
        // Do not hold a diagnostic lock during I/O. If the editor has
        // withdrawn any lane during assembly, discard the entire update.
        // OFF itself waits for the worker to acknowledge or exit.
        if ports
            .into_iter()
            .any(|(lane, _)| lane.active() != (active & (1 << lane.cfg.slot) != 0))
        {
            let mut state = self.schedule();
            state.report.dropped = state.report.dropped.saturating_add(1);
            state.report.congested = true;
            return;
        }
        let write = socket.announce(&page);
        self.schedule()
            .report
            .record(now, ids, write, page.bytes().len());
    }
}

impl Control {
    fn sacn_armed(&self) -> impl Iterator<Item = &Selection> {
        self.slots
            .iter()
            .flatten()
            .filter(|s| s.cfg.sacn_output() && s.armed)
    }

    /// One CID per engine. Never issue a partial list, expose unicast
    /// addresses, or choose another interface to cover unconsented outputs.
    pub(super) fn publisher(&self, cfg: Config, publish: bool) -> Result<Option<Arc<Publisher>>> {
        if !publish {
            if cfg.sacn_output() && self.discovery.is_some() {
                return Err("découverte active, sortie SACNMC avec DISCOVERY requise".into());
            }
            return Ok(None);
        }
        if !cfg.sacn_output() || !cfg.multicast {
            return Err("DISCOVERY exige une sortie SACNMC".into());
        }
        let cid = self
            .cid
            .filter(|id| *id != wire::LAB_CID && *id != [0; 16])
            .ok_or("CID de découverte absent ou réservé")?;
        if let Some(p) = &self.discovery {
            if p.cid != cid || p.local != cfg.local {
                return Err(
                    "DISCOVERY exige le même CID, la même IPv4 et le même port source".into(),
                );
            }
            if p.schedule().report.blocked
                || self
                    .sacn_armed()
                    .all(|s| s.stats.fault.load(Ordering::Acquire) != NO_FAULT)
            {
                return Err("découverte en défaut, couper ses sorties avant réarmement".into());
            }
            return Ok(Some(p.clone()));
        }
        if self.sacn_armed().next().is_some() {
            return Err("couper les autres sorties sACN avant DISCOVERY".into());
        }
        Ok(Some(Arc::new(Publisher::new(
            cfg.local,
            cid,
            self.quiet_until,
        ))))
    }

    pub(super) fn retire_discovery(&mut self) {
        if self.sacn_armed().next().is_some() {
            return;
        }
        if let Some(p) = self.discovery.take() {
            // Retain only a monotonic deadline across rapid OFF / ARM.
            if let Some(last) = p.schedule().last_attempt {
                self.quiet_until = Some(last + INTERVAL);
            }
        }
    }

    pub(super) fn discovery_status(&self, tag: u64, now: Instant) -> String {
        let mut text = format!("NET DISCOVERY #{tag} revision={} ", self.revision);
        let Some(p) = &self.discovery else {
            text.push_str("state=OFF local=- cid=- slots=- age=- sent=0 dropped=0 errors=0 missed=0 universes=-");
            return text;
        };
        let report = p.schedule().report;
        let mut enabled = false;
        let mut slots = String::new();
        for s in self.sacn_armed() {
            if !slots.is_empty() {
                slots.push(',');
            }
            let _ = write!(slots, "{}", s.cfg.slot + 1);
            enabled |= s.stats.fault.load(Ordering::Acquire) == NO_FAULT;
        }
        let state = report.state(now, !enabled);
        let cid = u128::from_be_bytes(p.cid);
        let _ = write!(
            text,
            "state={state} local={} cid={cid:032X} slots={slots} age=",
            p.local
        );
        match report.last {
            None => text.push('-'),
            Some(at) => {
                let ms = now
                    .saturating_duration_since(at)
                    .as_millis()
                    .min(u128::from(u64::MAX));
                let _ = write!(text, "{ms}");
            }
        }
        let _ = write!(
            text,
            " sent={} dropped={} errors={} missed={} universes=",
            report.sent, report.dropped, report.errors, report.missed
        );
        if report.advertised.len == 0 {
            text.push('-');
        }
        for (i, u) in report.advertised.values().iter().enumerate() {
            if i != 0 {
                text.push(',');
            }
            let _ = write!(text, "{u}");
        }
        text
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn list(ids: &[u16]) -> List {
        let mut values = List::default();
        for &id in ids {
            assert!(values.insert(id));
        }
        values
    }

    #[test]
    fn packet_constructor_excludes_private_identities_invalid_ranges_and_duplicates() {
        let cid = [0xa5; 16];
        for invalid in [[0; 16], wire::LAB_CID] {
            assert!(Page::encode(invalid, &list(&[1])).is_none());
        }
        for ids in [
            list(&[]),
            list(&[2, 2]),
            list(&[2, 1]),
            List {
                len: UNIVERSES + 1,
                ..List::default()
            },
        ] {
            assert!(Page::encode(cid, &ids).is_none());
        }
        let mut ids = List::default();
        for bad in [0, 32769, 63999, GROUP, u16::MAX] {
            assert!(!ids.insert(bad));
        }
        for id in 1..=UNIVERSES as u16 {
            assert!(ids.insert(id));
        }
        assert!(!ids.insert(129));
        let page = Page::encode(cid, &ids).unwrap();
        assert_eq!(&page.bytes()[22..38], &cid);
        assert_eq!(page.bytes().len(), 376);
        assert_eq!(page.destination().to_string(), "239.255.250.214:5568");
    }

    #[test]
    fn periodic_and_extra_updates_are_independently_rate_limited_without_catch_up() {
        let mut schedule = Schedule::default();
        let t = Instant::now();
        let sec = Duration::from_secs(1);
        let a = list(&[1]);
        let b = list(&[1, 2]);
        assert!(!schedule.due(t, List::default()));
        assert!(schedule.due(t, a));
        assert!(!schedule.due(t + sec, a));
        assert!(schedule.due(t + 9 * sec, b));
        assert!(schedule.due(t + 10 * sec, b));
        assert!(!schedule.due(t + 11 * sec, a)); // Prevent bursts across interval boundaries.
        assert!(!schedule.due(t + 8 * sec, a));
        assert!(schedule.due(t + 19 * sec, a));
        assert!(!schedule.due(t + 19 * sec, b));
        assert!(schedule.due(t + 45 * sec, b));
        assert_eq!(schedule.report.missed, 2);
        assert!(!schedule.due(t + 45 * sec, b));
        assert!(!schedule.due(t + 46 * sec, List::default()));
        assert!(schedule.due(t + 90 * sec, b));
        assert_eq!(schedule.report.missed, 2); // Inactivity consumes no deadlines.
        assert!(!schedule.due(t + 91 * sec, b));
    }

    #[test]
    fn cooldown_hides_the_previous_session_and_failed_updates_do_not_replace_success() {
        let t = Instant::now();
        let quiet = t + INTERVAL;
        let p = Publisher::new("192.0.2.1:51001".parse().unwrap(), [0x44; 16], Some(quiet));
        let mut s = p.schedule();
        let a = list(&[100]);
        let b = list(&[101]);
        assert!(!s.due(t, a));
        assert!(!s.due(quiet - Duration::from_millis(1), b));
        assert_eq!(s.report.state(t, false), "WAIT");
        assert!(s.due(quiet, a));
        s.report.record(quiet, a, Ok(122), 122);
        let now = quiet + Duration::from_secs(1);
        assert!(s.due(now, b));
        s.report
            .record(now, b, Err(io::ErrorKind::Interrupted.into()), 122);
        assert_eq!(s.report.advertised.values(), &[100]);
        assert_eq!(s.report.last, Some(quiet));
        assert_eq!(s.report.state(now, false), "LATE");
        assert_eq!(
            (s.report.sent, s.report.dropped, s.report.errors),
            (1, 1, 0)
        );
        s.report.missed = u64::MAX;
        s.report.errors = u64::MAX;
        assert!(s.due(now + INTERVAL * 10, b));
        s.report.record(now + INTERVAL * 10, b, Ok(121), 122);
        assert!(s.report.blocked);
        assert_eq!(s.report.missed, u64::MAX);
        assert_eq!(s.report.errors, u64::MAX);
        assert_eq!(s.report.advertised.values(), &[100]);
        assert!(!s.due(now + INTERVAL * 20, b));
    }
}
