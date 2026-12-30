//! Native datagram implementations are excluded from test builds. These
//! exercise the real worker against an in-memory interface and clock.
use super::*;

const OFF: &str =
    "state=OFF local=- cid=- slots=- age=- sent=0 dropped=0 errors=0 missed=0 universes=-";

fn arm(c: &mut Control, slot: usize) {
    let rev = c.revision;
    assert_eq!(
        apply(c, &format!("NET ARM {rev} {slot} DISCOVERY")),
        format!("NET ARM {slot} revision={}", rev + 1)
    );
}

fn validate(page: &(SocketAddrV4, Vec<u8>), ids: &[u16]) {
    let (dst, p) = page;
    assert_eq!(dst.to_string(), "239.255.250.214:5568");
    assert_eq!(p.len(), 120 + ids.len() * 2);
    assert_eq!(&p[..16], b"\0\x10\0\0ASC-E1.17\0\0\0");
    for (start, vector) in [(16, 8), (38, 2), (112, 1)] {
        let length = usize::from(u16::from_be_bytes([p[start], p[start + 1]]));
        assert_eq!(length, 0x7000 + p.len() - start);
        assert_eq!(p[start + 2..start + 6], [0, 0, 0, vector]);
    }
    assert_eq!(&p[22..38], &[0xAA; 16]);
    assert_eq!(&p[44..52], b"Lanterne");
    assert_eq!(&p[52..112], &[0; 60]);
    assert_eq!(p[118..120], [0, 0]);
    assert_eq!(
        &p[120..],
        &ids.iter().flat_map(|n| n.to_be_bytes()).collect::<Vec<_>>()
    );
    assert!(Packet::parse(Protocol::Sacn, p).is_none());
}

#[test]
fn discovery_needs_a_separate_choice_on_every_output_and_one_local_source() {
    let mem = Memory::default();
    let (mut c, mut link) = mem.pair();
    c.open = Box::new(|_| Ok(Box::new(Fake::default())));
    assert_eq!(
        apply(&mut c, "NET DISCOVERY 1"),
        format!("NET DISCOVERY #1 revision=0 {OFF}")
    );
    assert!(c
        .command("NET DISCOVERY 2 EXTRA")
        .unwrap_err()
        .starts_with("NET DISCOVERY #2 "));
    apply(&mut c, &format!("NET CID 0 {CID}"));
    for (i, text) in [
        INPUT,
        OUTPUT,
        "3 OUT SACNMC 192.0.2.1/24:5569 GROUP 1 2 - 190",
        "4 OUT SACNMC 192.0.2.1/24:5570 GROUP 3 4 - 150",
        "5 OUT SACN 192.0.2.1/24:5571 192.0.2.7:5568 5 6 - 150",
        "6 OUT ARTNET 192.0.2.1/24:5572 192.0.2.8:6454 7 8 - -",
    ]
    .iter()
    .enumerate()
    {
        apply(&mut c, &format!("NET CONFIG {} {text}", i + 1));
    }
    for cmd in [
        "NET DISCOVERY",
        "NET DISCOVERY +7",
        "NET DISCOVERY 18446744073709551616",
        "NET ARM 6 2 DISCOVERY",
        "NET ARM 7 2 DISCOVERY EXTRA",
        "NET ARM 7 2 ADVERTISE",
        "NET ARM 7 1 DISCOVERY",
        "NET ARM 7 5 DISCOVERY",
        "NET ARM 7 6 DISCOVERY",
        "NET OFF 7 2 DISCOVERY",
        "NET DROP 7 2 DISCOVERY",
    ] {
        reject(&mut c, cmd);
    }
    mem.with(|t| assert_eq!(t.opened, 0));
    apply(&mut c, "NET ARM 7 2");
    let frames = Frames::from([(511, [4; 512]), (2, [2; 512]), (6, [6; 512])]);
    link.submit(Instant::now(), &frames);
    until(|| mem.with(|t| !t.writes.is_empty()));
    reject(&mut c, "NET ARM 8 3 DISCOVERY");
    apply(&mut c, "NET OFF 8 2");
    apply(&mut c, "NET ARM 9 5");
    reject(&mut c, "NET ARM 10 3 DISCOVERY");
    apply(&mut c, "NET OFF 10 5");
    assert!(apply(&mut c, "NET DISCOVERY 9").ends_with(OFF));
    mem.with(|t| assert!(t.pages.is_empty()));
    arm(&mut c, 2);
    reject(&mut c, "NET ARM 12 3");
    reject(&mut c, "NET ARM 12 4 DISCOVERY");
    reject(&mut c, "NET ARM 12 5");
    arm(&mut c, 3);
    apply(&mut c, "NET ARM 13 1");
    apply(&mut c, "NET ARM 14 6");
    assert_eq!(
        apply(&mut c,"NET DISCOVERY 9"),
        format!("NET DISCOVERY #9 revision=15 state=WAIT local=192.0.2.1:5569 cid={CID} slots=2,3 age=- sent=0 dropped=0 errors=0 missed=0 universes=-")
    );
    link.submit(Instant::now(), &Frames::from([(511, [4; 512])]));
    until(|| {
        apply(&mut c, "NET DISCOVERY 10")
            .ends_with("sent=1 dropped=0 errors=0 missed=0 universes=511")
    });
    link.submit(Instant::now(), &frames);
    until(|| {
        apply(&mut c, "NET DISCOVERY 11")
            .ends_with("sent=2 dropped=0 errors=0 missed=0 universes=2,511")
    });
    apply(&mut c, "NET OFF 15 2");
    assert!(apply(&mut c, "NET DISCOVERY 11").contains(" slots=3 "));
    apply(&mut c, "NET OFF 16 3");
    assert!(apply(&mut c, "NET DISCOVERY 12").ends_with(OFF));
    let cooldown = c.quiet_until.unwrap();
    arm(&mut c, 3);
    link.submit(Instant::now(), &frames);
    until(|| parts(&mut c, 3)[13] == "1");
    assert!(apply(&mut c, "NET DISCOVERY 13").contains(" state=WAIT "));
    apply(&mut c, "NET OFF");
    assert_eq!(c.quiet_until, Some(cooldown));
    assert!(apply(&mut c, "NET DISCOVERY 14").ends_with(OFF));
    assert!(c.workers.is_empty() && c.discovery.is_none() && c.cid.is_none());
    link.submit(Instant::now(), &frames);
    mem.with(|t| {
        assert_eq!(t.opened, t.closed);
        assert_eq!(t.pages.len(), 2);
        validate(&t.pages[0], &[511]);
        validate(&t.pages[1], &[2, 511]);
    });
}

struct Scenario {
    d: Driver,
    mem: Memory,
    status: Control,
    link: Link,
    origin: Instant,
}

impl Scenario {
    fn new(spans: &[(u16, u16)]) -> Self {
        let mem = Memory::default();
        let mut d = Driver::new(Box::new(mem.open()), Protocol::Sacn);
        let (mut status, link) = mem.pair();
        let origin = Instant::now();
        status.cid = Some([0xaa; 16]);
        for (i, &(first, last)) in spans.iter().enumerate() {
            let cfg = cfg(false, i, first, last);
            let mut lane = Lane::new(cfg, status.cid, origin);
            lane.discovery = status.publisher(cfg, true).unwrap();
            status.discovery = lane.discovery.clone();
            let lane = Arc::new(lane);
            d.attach(lane.clone()).unwrap();
            lane.enabled.store(true, Ordering::Release);
            status.slots[i] = Some(Selection {
                cfg,
                generation: 1,
                origin,
                stats: lane.stats.clone(),
                armed: true,
            });
            status.shared.lock().unwrap()[i] = Some(lane);
        }
        Self {
            d,
            mem,
            status,
            link,
            origin,
        }
    }

    fn step(&mut self, ms: u64, frames: &Frames) {
        let now = self.origin + Duration::from_millis(ms);
        self.link.submit(now, frames);
        self.d.step_at(now);
    }

    fn hold(&mut self, from: u64, until: u64, frames: &Frames) {
        for ms in (from..=until).step_by(25) {
            self.step(ms, frames);
        }
    }

    fn report(&self, ms: u64) -> String {
        self.status
            .discovery_status(1, self.origin + Duration::from_millis(ms))
    }
}

#[test]
fn discovery_follows_successful_streams_pages_and_periodic_deadlines() {
    let mut s = Scenario::new(&[(32768, 32768), (1, 2), (255, 256)]);
    let mut frames = Frames::from([
        (32768, [10; 512]),
        (256, [40; 512]),
        (1, [7; 512]),
        (500, [30; 512]),
    ]);
    s.step(0, &frames);
    assert!(s
        .report(0)
        .ends_with("age=0 sent=1 dropped=0 errors=0 missed=0 universes=1,256,32768"));
    frames.remove(&32768);
    s.step(25, &frames);
    assert!(s
        .report(25)
        .ends_with("age=0 sent=2 dropped=0 errors=0 missed=0 universes=1,256"));
    s.step(50, &Frames::new());
    assert!(s.report(50).contains(" state=WAIT "));
    frames.insert(2, [17; 512]);
    s.hold(75, 9975, &frames);
    assert!(s
        .report(9999)
        .ends_with("age=9974 sent=2 dropped=0 errors=0 missed=0 universes=1,256"));
    assert!(s.report(10000).contains(" state=LATE "));
    s.step(10000, &frames);
    assert!(s
        .report(10000)
        .ends_with("age=0 sent=3 dropped=0 errors=0 missed=0 universes=1,2,256"));
    s.hold(10025, 20000, &frames);
    s.mem.with(|t| {
        assert_eq!(t.pages.len(), 4);
        validate(&t.pages[0], &[1, 256, 32768]);
        validate(&t.pages[1], &[1, 256]);
        validate(&t.pages[2], &[1, 2, 256]);
        assert_eq!(t.pages[2], t.pages[3]);
        assert!(t.joins.is_empty());
        assert!(t
            .writes
            .iter()
            .all(|(_, p)| p.len() == 638 && p[22..38] == [0xaa; 16]));
    });
    s.d.step_at(s.origin + Duration::from_millis(20250));
    assert!(s.report(20250).contains(" state=FAULT "));
    s.mem.with(|t| assert_eq!(t.pages.len(), 4));
}

#[test]
fn discovery_full_page_uses_all_eight_ranges_without_duplicates() {
    let ranges: Vec<_> = (0..8).rev().map(|n| (1 + n * 16, 16 + n * 16)).collect();
    let mut s = Scenario::new(&ranges);
    let ids: Vec<u16> = (1..=128).collect();
    let frames = ids.iter().map(|&u| (u, [1; 512])).collect();
    s.step(0, &frames);
    s.mem.with(|t| {
        assert_eq!(t.pages.len(), 1);
        assert_eq!(t.pages[0].1.len(), 376);
        validate(&t.pages[0], &ids);
        assert_eq!(t.writes.len(), 128);
    });
    let status = s.report(1);
    assert!(status.contains("slots=1,2,3,4,5,6,7,8 age=1 sent=1 "));
    assert!(status.ends_with(",127,128"));
    assert!(status.len() < 1024);
}

#[test]
fn failed_data_writes_are_not_advertised_and_idle_streams_expire_at_2500_ms() {
    let mut s = Scenario::new(&[(1, 2)]);
    let frames = Frames::from([(1, [1; 512]), (2, [2; 512])]);
    s.mem.with(|t| t.blocked_universe = Some(1));
    s.step(0, &Frames::from([(1, [1; 512])]));
    assert!(s.report(0).contains("state=WAIT"));
    s.mem.with(|t| t.blocked_universe = None);
    s.step(25, &frames);
    s.mem.with(|t| t.blocked_universe = Some(1));
    s.hold(50, 2500, &frames);
    assert!(s.report(2524).ends_with("universes=1,2"));
    s.step(2525, &frames);
    assert!(s
        .report(2525)
        .ends_with("sent=2 dropped=0 errors=0 missed=0 universes=2"));
    s.mem.with(|t| {
        assert_eq!(t.pages.len(), 2);
        validate(&t.pages[0], &[1, 2]);
        validate(&t.pages[1], &[2]);
    });
}

#[test]
fn transient_and_permanent_discovery_errors_do_not_disable_data() {
    for result in [Ok(1usize), Err(io::ErrorKind::BrokenPipe.into())] {
        let mut s = Scenario::new(&[(1, 2)]);
        s.mem.with(|t| {
            t.page_result
                .push_back(Err(io::ErrorKind::WouldBlock.into()))
        });
        let mut frames = Frames::from([(1, [1; 512])]);
        s.step(0, &frames);
        assert!(s.report(0).contains(" state=LATE "));
        frames.insert(2, [7; 512]);
        s.hold(25, 9975, &frames);
        assert!(s
            .report(9975)
            .ends_with("age=- sent=0 dropped=1 errors=0 missed=0 universes=-"));
        s.step(10000, &frames);
        assert!(s.report(10000).contains(" state=LIVE "));
        s.mem.with(|t| t.page_result.push_back(result));
        frames.remove(&2);
        s.step(10025, &frames);
        assert!(s.report(10025).contains(" state=FAULT "));
        assert!(s
            .report(10025)
            .ends_with("age=25 sent=1 dropped=1 errors=1 missed=0 universes=1,2"));
        let lane = &s.d.ports[&0].lane.clone();
        let sent = read(&lane.stats.sent);
        s.hold(10050, 30000, &frames);
        assert!(read(&lane.stats.sent) > sent);
        assert!(lane.active());
        assert_eq!(read(&lane.stats.errors), 0);
        assert_eq!(read(&lane.stats.dropped), 0);
        assert_eq!(read(&lane.stats.terminated), 3);
        assert!(s.status.publisher(cfg(false, 2, 4, 5), true).is_err());
        s.mem.with(|t| assert_eq!(t.pages.len(), 3));
    }
}

#[test]
fn changed_authorization_during_assembly_cancels_the_whole_page() {
    let mut s = Scenario::new(&[(1, 2)]);
    s.link.submit(s.origin, &Frames::from([(1, [10; 512])]));
    let port = s.d.ports.get_mut(&0).unwrap();
    port.output(s.d.socket.as_ref(), s.origin);
    let seen = std::cell::Cell::new(false);
    let iter =
        std::iter::once((port.lane.as_ref(), port.streams.as_slice())).inspect(|(lane, _)| {
            if seen.replace(true) {
                lane.enabled.store(false, Ordering::Release);
            }
        });
    let source = s.status.discovery.as_ref().unwrap();
    source.tick(s.origin, s.d.socket.as_ref(), iter);
    assert!(s
        .report(0)
        .ends_with("age=- sent=0 dropped=1 errors=0 missed=0 universes=-"));
    s.mem.with(|t| assert!(t.pages.is_empty()));
}

#[test]
fn a_failed_arm_never_installs_or_replays_an_announcement() {
    let mem = Memory::default();
    let (mut c, mut link) = mem.pair();
    apply(&mut c, &format!("NET CID 0 {CID}"));
    apply(&mut c, &format!("NET CONFIG 1 {OUTPUT}"));
    mem.with(|t| t.reject_read = true);
    reject(&mut c, "NET ARM 2 2 DISCOVERY");
    assert!(apply(&mut c, "NET DISCOVERY 99").ends_with(OFF));
    assert!(c.workers.is_empty() && c.quiet_until.is_none());
    mem.with(|t| t.reject_read = false);
    link.submit(Instant::now(), &Frames::from([(511, [42; 512])]));
    arm(&mut c, 2);
    assert!(apply(&mut c, "NET DISCOVERY 100").contains("state=WAIT"));
    apply(&mut c, "NET OFF");
    mem.with(|t| {
        assert!(t.writes.is_empty() && t.pages.is_empty());
        assert_eq!(t.opened, t.closed);
    });
}

#[test]
fn discovery_guide_configures_without_consent_or_opening_any_transport() {
    let doc = include_str!("../../docs/sacn-decouverte.md");
    let mut blocks = doc.split("~~~text\n").skip(1);
    let example = blocks.next().unwrap().split_once("\n~~~").unwrap().0;
    let expected = blocks.next().unwrap().split_once("\n~~~").unwrap().0;
    let mem = Memory::default();
    let (mut control, _) = mem.pair();
    let mut result = String::new();
    for line in example.lines() {
        assert!(!line.contains(" ARM "));
        result = apply(&mut control, line);
    }
    assert_eq!(format!("OK {result}"), expected);
    assert!(control.workers.is_empty() && control.discovery.is_none());
    mem.with(|t| assert_eq!(t.opened, 0));
}
