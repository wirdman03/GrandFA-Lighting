//! Synthetic clock, fault injection and two independent packet decoders.
//! All addresses below are inert. Command tests replace the socket factory.
use super::*;
use crate::net_dmx::tests::{apply, config, parts, read, reject, until, Fake};

const OWN: Cid = [0xAA; 16];
const CID: &str = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
const DEST: &str = "192.0.2.1/24:41000 192.0.2.2:41001";
const SYNC: u16 = 7962;

#[derive(Clone, Copy)]
enum Fault {
    Block,
    Interrupted,
    Short,
    Hard,
}

#[derive(Default)]
struct Probe {
    calls: AtomicU64,
    failure: Option<(u64, Fault)>,
    cancel: Option<(u64, Arc<Lane>)>,
    packets: Mutex<Vec<Vec<u8>>>,
}

impl Datagram for Probe {
    fn send(&self, packet: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        assert_eq!(peer.to_string(), "192.0.2.2:41001");
        let i = self.calls.fetch_add(1, Ordering::Relaxed);
        if let Some((_, fault)) = self.failure.filter(|(n, _)| *n == i) {
            return match fault {
                Fault::Block => Err(io::ErrorKind::WouldBlock.into()),
                Fault::Interrupted => Err(io::ErrorKind::Interrupted.into()),
                Fault::Short => Ok(packet.len() - 1),
                Fault::Hard => Err(io::ErrorKind::PermissionDenied.into()),
            };
        }
        self.packets.lock().unwrap().push(packet.to_vec());
        if let Some((_, lane)) = self.cancel.as_ref().filter(|(n, _)| *n == i) {
            lane.enabled.store(false, Ordering::Release);
        }
        Ok(packet.len())
    }

    fn receive(&self, _: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        Err(io::ErrorKind::WouldBlock.into())
    }
}

#[derive(Debug, PartialEq, Eq)]
enum Seen {
    Level(u16, u8, u8),
    End(u16, u8),
    Mark(u8),
}
use Seen::*;

fn decode(p: &[u8], cid: Cid, address: u16) -> Seen {
    let word = |i: usize| u16::from_be_bytes([p[i], p[i + 1]]);
    assert_eq!(
        p[..16],
        [0, 16, 0, 0, 65, 83, 67, 45, 69, 49, 46, 49, 55, 0, 0, 0]
    );
    assert_eq!(p[22..38], cid);
    for offset in [16, 38] {
        assert_eq!(word(offset) as usize, 0x7000 + p.len() - offset);
    }
    match p.len() {
        49 => {
            assert_eq!(&p[18..22], &[0, 0, 0, 8]);
            assert_eq!(&p[40..44], &[0, 0, 0, 1]);
            assert_eq!(word(45), address);
            assert_eq!(word(47), 0);
            assert!(sacn_sync::Marker::parse(p).is_some());
            Mark(p[44])
        }
        638 => {
            assert_eq!(&p[18..22], &[0, 0, 0, 4]);
            assert_eq!(&p[40..52], b"\0\0\0\x02Lanterne");
            assert!(p[52..108].iter().all(|v| *v == 0));
            assert_eq!(p[108], 190);
            assert_eq!(word(115), 0x720b);
            assert_eq!(&p[117..126], &[2, 161, 0, 0, 0, 1, 2, 1, 0]);
            assert!(p[126..].iter().all(|v| *v == p[126]));
            let u = word(113);
            let parsed = Packet::sacn(p, true).expect("accepted by the receiving profile");
            assert_eq!(parsed.universe, u);
            if p[112] == 64 {
                assert_eq!((word(109), p[126]), (0, 0));
                End(u, p[111])
            } else {
                assert_eq!((p[112], word(109)), (0, address));
                assert!(Packet::sacn(p, false).is_none());
                Level(u, p[111], p[126])
            }
        }
        n => panic!("unexpected size {n}"),
    }
}

fn image(values: &[(u16, u8)]) -> Frames {
    values.iter().map(|&(u, value)| (u, [value; 512])).collect()
}

struct Rig {
    c: Control,
    view: Link,
    port: Port,
    probe: Probe,
    start: Instant,
    address: u16,
}

impl Rig {
    fn new(first: u16, last: u16, address: u16) -> Self {
        let (mut c, view) = pair(Box::new(|_| panic!("unexpected bind")));
        c.cid = Some(OWN);
        c.revision = 8;
        let mut cfg = config(Protocol::Sacn, false);
        cfg.first = first;
        cfg.last = last;
        let start = Instant::now();
        let port = Self::attach(&mut c, cfg, start, address);
        Self {
            c,
            view,
            port,
            probe: Probe::default(),
            start,
            address,
        }
    }

    fn pair() -> Self {
        Self::new(1, 2, SYNC)
    }

    fn attach(c: &mut Control, cfg: Config, at: Instant, address: u16) -> Port {
        let mut lane = Lane::new(cfg, c.cid, at);
        lane.sender = c.prepare_send(cfg, Some(address), at).unwrap();
        c.sending.activate(lane.sender.as_ref().unwrap().clone());
        let lane = Arc::new(lane);
        c.slots[cfg.slot] = Some(Selection {
            cfg,
            generation: c.revision,
            origin: at,
            stats: lane.stats.clone(),
            armed: true,
        });
        lane.enabled.store(true, Ordering::Release);
        c.shared.lock().unwrap()[cfg.slot] = Some(lane.clone());
        Port::new(lane)
    }

    fn off(&mut self, at: Instant) {
        self.port.lane.enabled.store(false, Ordering::Release);
        self.port.stop(&self.probe, at);
        self.c.slots[0].as_mut().unwrap().armed = false;
        self.c.shared.lock().unwrap()[0] = None;
        self.c.retire_send(Some(0), at);
        self.c.revision += 1;
    }

    fn rearm(&mut self, at: Instant, cid: Cid, address: u16) {
        self.c.revision += 1;
        self.c.cid = Some(cid);
        self.address = address;
        self.port = Self::attach(&mut self.c, self.port.lane.cfg, at, address);
    }

    fn now(&self, ms: u64) -> Instant {
        self.start + Duration::from_millis(ms)
    }

    fn render(&mut self, ms: u64, values: &[(u16, u8)]) {
        let now = self.now(ms);
        self.view.submit(now, &image(values));
        self.port.output_at(&self.probe, now, || now);
    }

    fn take(&self) -> Vec<Seen> {
        self.probe
            .packets
            .lock()
            .unwrap()
            .drain(..)
            .map(|p| decode(&p, self.c.cid.unwrap(), self.address))
            .collect()
    }
}

#[test]
fn only_consensual_unicast_can_open_and_status_stays_compatible() {
    let (mut c, _) = pair(Box::new(|_| panic!("unexpected bind")));
    c.multi_open = Box::new(|_| panic!("no multicast"));
    assert_eq!(
        apply(&mut c, "NET SACNSEND 0"),
        "NET SACNSEND #0 revision=0 retry_ms=0 output=-"
    );
    assert!(c
        .command("NET SACNSEND 14 extra")
        .unwrap_err()
        .starts_with("NET SACNSEND #14 "));
    reject(&mut c, "NET SACNSEND 18446744073709551616");
    reject(&mut c, &format!("NET CONFIG 0 1 OUT SACN {DEST} 1 2 - 190"));
    apply(&mut c, &format!("NET CID 0 {CID}"));
    for (i, slot) in [
        format!("1 OUT SACN {DEST} 1 2 - 190"),
        format!("2 IN SACN {DEST} 3 4 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB -"),
        "3 OUT SACNMC 192.0.2.1/24:42000 GROUP 5 5 - 190".into(),
        "4 OUT ARTNET 192.0.2.1/24:43000 192.0.2.2:43001 6 6 - -".into(),
        format!("5 OUT SACN {DEST} 7 7 - 180"),
        "6 OUT SACN 192.0.2.1/24:44000 192.0.2.3:44001 1 2 - 190".into(),
    ]
    .into_iter()
    .enumerate()
    {
        apply(&mut c, &format!("NET CONFIG {} {slot}", i + 1));
    }
    let baseline = apply(&mut c, "NET STATUS 1");
    for cmd in [
        "NET ARM 6 1 SACNSEND 1",
        "NET ARM 7 1 SACNSEND",
        "NET ARM 7 1 SACNSEND +1",
        "NET ARM 7 1 SACNSEND 0",
        "NET ARM 7 1 SACNSEND 64000",
        "NET ARM 7 1 SACNSEND 1 DISCOVERY",
        "NET ARM 7 1 SACNSEND 1 ARTSYNC",
        "NET ARM 7 1 SACNSEND 1 SACNSYNC 9",
        "NET ARM 7 2 SACNSEND 1",
        "NET ARM 7 3 SACNSEND 1",
        "NET ARM 7 4 SACNSEND 1",
    ] {
        reject(&mut c, cmd);
    }
    assert_eq!(baseline, apply(&mut c, "NET STATUS 1"));
    let socket = Fake::default();
    let worker = socket.clone();
    c.open = Box::new(move |_| Ok(Box::new(worker.clone())));
    apply(&mut c, "NET ARM 7 1 SACNSEND 63999");
    assert_eq!(
        apply(&mut c, "NET SACNSEND 9"),
        "NET SACNSEND #9 revision=8 retry_ms=0 output=1@8@63999@WAIT@-@0@0@-@0@0"
    );
    assert_eq!(parts(&mut c, 1).len(), 24);
    assert_eq!(
        apply(&mut c, "NET SACNSYNC 1"),
        "NET SACNSYNC #1 revision=8 inputs=-"
    );
    for cmd in [
        "NET ARM 8 5 SACNSEND 63999",
        "NET ARM 8 5 SACNSEND 1",
        "NET ARM 8 6",
        "NET OFF 7 1",
        "NET ARM 8 3 DISCOVERY",
    ] {
        reject(&mut c, cmd);
    }
    apply(&mut c, "NET ARM 8 5");
    apply(&mut c, "NET OFF 9 5");
    assert!(apply(&mut c, "NET SACNSEND 7").contains("output=1@8@63999@WAIT"));
    apply(&mut c, "NET OFF 10 1");
    apply(&mut c, "NET ARM 11 6");
    reject(&mut c, "NET ARM 12 1 SACNSEND 9");
    assert!(socket.sent().is_empty());
    apply(&mut c, "NET OFF");
    assert_eq!(
        apply(&mut c, "NET SACNSEND 0"),
        "NET SACNSEND #0 revision=13 retry_ms=0 output=-"
    );
    assert!(c.workers.is_empty());
}

#[test]
fn send_covers_entire_rendered_span_with_distinct_sequences_even_on_same_universe() {
    let mut rig = Rig::new(1, 2, 2);
    for i in 1..=260u64 {
        let n = i as u8;
        let mut values = vec![(1, n)];
        let mut expected = vec![Level(1, n, n)];
        if i >= 255 {
            values.push((2, n));
            expected.push(Level(2, n.wrapping_sub(254), n));
        }
        rig.render(25 * (i - 1), &values);
        expected.push(Mark(n));
        assert_eq!(rig.take(), expected);
    }
    assert_eq!(read(&rig.port.lane.stats.sent), 266);
    assert_eq!(
        rig.c.send_status(17, rig.now(6500)),
        "NET SACNSEND #17 revision=8 retry_ms=0 output=1@8@2@LIVE@25@3@260@4@0@0"
    );

    let mut wall = Rig::new(32753, 32768, 63999);
    let values: Vec<_> = (32753..=32768).rev().map(|u| (u, u as u8)).collect();
    wall.render(0, &values);
    let mut expected: Vec<_> = values.iter().rev().map(|&(u, v)| Level(u, 1, v)).collect();
    expected.push(Mark(1));
    assert_eq!(wall.take(), expected);
    assert!(wall
        .c
        .send_status(1, wall.start)
        .ends_with("@LIVE@0@65535@1@1@0@0"));
}

#[test]
fn no_redundant_release_and_keepalive_is_independent_per_present_universe() {
    let mut r = Rig::pair();
    for n in 0..4 {
        r.render(n * 23, &[(1, 42), (2, 18)]);
        let seq = n as u8 + 1;
        assert_eq!(r.take(), [Level(1, seq, 42), Level(2, seq, 18), Mark(seq)]);
    }
    for ms in [92, 255, 450, 650, 800, 946] {
        r.render(ms, &[(1, 42), (2, 18)]);
        assert!(r.take().is_empty());
    }
    // 900 ms after the third repeat. A 23 ms period still applies.
    r.render(968, &[(1, 42), (2, 18)]);
    assert!(r.take().is_empty());
    r.render(969, &[(1, 42), (2, 18)]);
    assert_eq!(r.take(), [Level(1, 5, 42), Level(2, 5, 18), Mark(5)]);
    r.render(992, &[(1, 67), (2, 18)]);
    assert_eq!(r.take(), [Level(1, 6, 67), Mark(6)]);
    assert!(r
        .c
        .send_status(1, r.now(995))
        .ends_with("@LIVE@3@3@6@6@0@0"));
    r.render(1015, &[(1, 68)]);
    assert_eq!(
        r.take(),
        [Level(1, 7, 68), End(2, 6), End(2, 7), End(2, 8), Mark(7)]
    );
    r.render(1038, &[]);
    assert_eq!(r.take(), [End(1, 8), End(1, 9), End(1, 10)]);
    assert!(r
        .c
        .send_status(1, r.now(1040))
        .ends_with("@WAIT@25@0@7@7@0@0"));
    r.render(1061, &[]);
    assert!(r.take().is_empty());
    r.render(1084, &[(2, 18)]);
    assert_eq!(r.take(), [Level(2, 9, 18), Mark(8)]);
}

#[test]
fn skipped_images_are_atomic_and_stalled_output_never_releases_again() {
    let mut r = Rig::pair();
    for i in 1..=4 {
        r.view
            .submit(r.now(i), &image(&[(1, i as u8), (2, i as u8)]));
    }
    let count = r.port.lane.stats.clone();
    assert_eq!(read(&count.replaced), 3);
    r.port
        .output_at(&r.probe, r.now(3), || panic!("future image"));
    assert!(r.take().is_empty());
    r.port
        .output_at(&r.probe, r.now(4), || r.start + Duration::from_millis(4));
    assert_eq!(r.take(), [Level(1, 1, 4), Level(2, 1, 4), Mark(1)]);
    r.view.submit(r.now(10), &image(&[(1, 70)]));
    r.port.output_at(&r.probe, r.now(110), || panic!("too old"));
    assert!(r.take().is_empty());
    assert_eq!(read(&count.stale), 1);
    r.port
        .output_at(&r.probe, r.now(253), || panic!("no image"));
    r.render(254, &[(1, 100)]);
    assert_eq!(
        r.take(),
        [
            End(1, 2),
            End(1, 3),
            End(1, 4),
            End(2, 2),
            End(2, 3),
            End(2, 4)
        ]
    );
    assert_eq!(count.fault.load(Ordering::Acquire), STALLED);
    r.render(300, &[(2, 80)]);
    assert!(r.take().is_empty());
    assert!(r
        .c
        .send_status(1, r.now(300))
        .contains("@FAULT@296@0@1@1@0@0"));
}

#[test]
fn first_second_or_marker_failure_is_terminal_no_later_image_can_escape() {
    for fault in [Fault::Block, Fault::Interrupted, Fault::Short, Fault::Hard] {
        for position in 0..=2 {
            let mut r = Rig::pair();
            r.probe.failure = Some((position, fault));
            r.render(0, &[(1, 7), (2, 99)]);
            let count = r.port.lane.stats.clone();
            assert_eq!(count.fault.load(Ordering::Acquire), IO);
            assert_eq!(read(&count.sent), position);
            assert_eq!(read(&count.terminated), position * 3);
            assert_eq!(read(&count.errors), 1);
            let transient = u64::from(matches!(fault, Fault::Block | Fault::Interrupted));
            assert_eq!(read(&count.blocked), transient);
            assert_eq!(read(&count.dropped), transient);
            let packets = r.take();
            assert_eq!(packets.len() as u64, position * 4);
            assert!(!packets.iter().any(|p| matches!(p, Mark(_))));
            assert!(r
                .c
                .send_status(1, r.now(1))
                .ends_with(&format!("@FAULT@-@0@0@-@1@{position}")));
            r.render(25, &[(1, 70), (2, 100)]);
            assert!(r.take().is_empty());
            r.off(r.now(30));
            assert!(r
                .c
                .send_status(2, r.now(30))
                .contains("retry_ms=2500 output=-"));
            let last = r.now(2530) - Duration::from_nanos(100);
            assert!(r.c.prepare_send(r.port.lane.cfg, Some(SYNC), last).is_err());
            assert!(r.c.send_status(2, last).contains("retry_ms=1 output=-"));
            assert!(r.take().is_empty());
            r.rearm(r.now(2530), OWN, SYNC);
            r.render(2530, &[(1, 9), (2, 30)]);
            let first = if position == 0 { 1 } else { 5 };
            let second = if position == 2 { 5 } else { 1 };
            assert_eq!(
                r.take(),
                [Level(1, first, 9), Level(2, second, 30), Mark(1)]
            );
        }
    }
}

#[test]
fn stream_withdrawal_failure_aborts_group_even_after_a_successful_frame() {
    let mut r = Rig::pair();
    r.render(0, &[(1, 10), (2, 40)]);
    assert_eq!(r.take(), [Level(1, 1, 10), Level(2, 1, 40), Mark(1)]);
    r.probe.failure = Some((4, Fault::Block));
    r.render(25, &[(1, 11)]);
    assert_eq!(
        r.take(),
        [
            Level(1, 2, 11),
            End(2, 2),
            End(2, 3),
            End(1, 3),
            End(1, 4),
            End(1, 5)
        ]
    );
    assert!(r
        .c
        .send_status(2, r.now(26))
        .ends_with("@FAULT@26@0@1@1@1@1"));
    assert_eq!(read(&r.port.lane.stats.blocked), 1);
    r.off(r.now(26));
    assert!(!r.port.lane.active());
    assert!(r.take().is_empty());
}

#[test]
fn disable_at_either_data_handoff_suppresses_the_marker_and_ends_once() {
    for call in [0, 1] {
        let mut r = Rig::pair();
        r.probe.cancel = Some((call, r.port.lane.clone()));
        r.render(0, &[(1, 178), (2, 42)]);
        let packets = r.take();
        assert!(!packets.iter().any(|p| matches!(p, Mark(_))));
        assert_eq!(packets.len() as u64, (call + 1) * 4);
        assert_eq!(read(&r.port.lane.stats.errors), 0);
        r.off(r.now(1));
        assert!(r.take().is_empty());
        assert!(r
            .c
            .send_status(1, r.now(1))
            .ends_with("retry_ms=0 output=-"));
    }
}

#[test]
fn clock_rechecked_before_all_levels_and_release_with_no_extra_grace_period() {
    for stamps in [
        [10, 100, 100],
        [10, 20, 100],
        [20, 19, 22],
        [20, 25, 24],
        [20, 25, 99],
    ] {
        let mut r = Rig::pair();
        r.view.submit(r.start, &image(&[(1, 4), (2, 7)]));
        let mut clock = stamps.map(|ms| r.now(ms)).into_iter();
        r.port
            .output_at(&r.probe, r.start, || clock.next().unwrap());
        let packets = r.take();
        if stamps[2] == 99 {
            assert_eq!(packets, [Level(1, 1, 4), Level(2, 1, 7), Mark(1)]);
            continue;
        }
        assert!(!packets.iter().any(|p| matches!(p, Mark(_))));
        assert_eq!(read(&r.port.lane.stats.stale), 1);
        assert_eq!(r.port.lane.stats.fault.load(Ordering::Acquire), STALLED);
        assert_eq!(
            read(&r.port.lane.stats.terminated),
            if stamps[1] == 100 || stamps[1] < stamps[0] {
                3
            } else {
                6
            }
        );
    }
}

#[test]
fn clean_rearm_keeps_sequence_namespaces_but_never_replays_previous_staging() {
    let mut r = Rig::pair();
    r.render(0, &[(1, 10), (2, 17)]);
    assert_eq!(r.take(), [Level(1, 1, 10), Level(2, 1, 17), Mark(1)]);
    r.view.submit(r.now(1), &image(&[(1, 189), (2, 237)]));
    r.off(r.now(2));
    assert_eq!(
        r.take(),
        [
            End(1, 2),
            End(1, 3),
            End(1, 4),
            End(2, 2),
            End(2, 3),
            End(2, 4)
        ]
    );
    r.rearm(r.now(2), OWN, SYNC);
    r.port
        .output_at(&r.probe, r.now(25), || panic!("stale mailbox"));
    assert!(r.take().is_empty());
    r.render(26, &[(1, 18)]);
    assert_eq!(r.take(), [Level(1, 5, 18), Mark(2)]);
    r.off(r.now(27));
    assert_eq!(r.take(), [End(1, 6), End(1, 7), End(1, 8)]);
    r.rearm(r.now(27), OWN, 1);
    r.render(48, &[(1, 80)]);
    assert!(r.take().is_empty());
    r.render(50, &[(1, 70), (2, 40)]);
    assert_eq!(r.take(), [Level(1, 9, 70), Level(2, 5, 40), Mark(1)]);
    r.off(r.now(51));
    r.take();
    r.rearm(r.now(51), OWN, SYNC);
    r.render(74, &[(1, 71), (2, 41)]);
    assert_eq!(r.take(), [Level(1, 13, 71), Level(2, 9, 41), Mark(3)]);
}

#[test]
fn source_identity_never_shares_sequences_and_a_third_source_must_wait_for_retirement() {
    let mut r = Rig::pair();
    r.render(0, &[(1, 1)]);
    assert_eq!(r.take(), [Level(1, 1, 1), Mark(1)]);
    r.off(r.now(1));
    r.take();
    r.rearm(r.now(2), [0xbb; 16], SYNC);
    r.render(3, &[(1, 20)]);
    assert_eq!(r.take(), [Level(1, 1, 20), Mark(1)]);
    r.off(r.now(4));
    r.take();
    r.rearm(r.now(5), OWN, SYNC);
    r.render(30, &[(1, 3)]);
    assert_eq!(r.take(), [Level(1, 5, 3), Mark(2)]);
    r.off(r.now(31));
    r.take();
    r.c.cid = Some([0xcc; 16]);
    assert!(r
        .c
        .send_status(1, r.now(31))
        .contains("retry_ms=2473 output=-"));
    let last = r.now(2504) - Duration::from_nanos(100);
    assert!(r.c.prepare_send(r.port.lane.cfg, Some(SYNC), last).is_err());
    assert!(r.c.send_status(1, last).contains("retry_ms=1 output=-"));
    assert!(r
        .c
        .send_status(2, r.now(2504))
        .contains("retry_ms=0 output=-"));
    r.rearm(r.now(2504), [0xcc; 16], SYNC);
    r.render(2505, &[(1, 238)]);
    assert_eq!(r.take(), [Level(1, 1, 238), Mark(1)]);
    r.off(r.now(2506));
    r.take();
    r.rearm(r.now(2507), OWN, SYNC);
    r.render(2508, &[(1, 31)]);
    assert_eq!(r.take(), [Level(1, 9, 31), Mark(3)]);
}

#[test]
fn uncertain_termination_blocks_immediate_rearm_but_does_not_affect_an_ordinary_line() {
    let mut r = Rig::pair();
    r.render(0, &[(1, 13)]);
    r.take();
    r.probe.failure = Some((2, Fault::Hard));
    r.off(r.now(1));
    assert_eq!(r.take(), [End(1, 2), End(1, 3)]);
    assert_eq!(read(&r.port.lane.stats.errors), 1);
    assert!(r
        .c
        .send_status(1, r.now(1))
        .ends_with("retry_ms=2500 output=-"));
    assert!(r
        .c
        .prepare_send(r.port.lane.cfg, None, r.now(2))
        .unwrap()
        .is_none());
    assert!(r
        .c
        .prepare_send(r.port.lane.cfg, Some(SYNC), r.now(2))
        .is_err());
    r.rearm(r.now(2501), OWN, SYNC);
    r.render(2501, &[(1, 14)]);
    assert_eq!(r.take(), [Level(1, 4, 14), Mark(2)]);
}

#[test]
fn ordinary_rearm_survives_loss_of_all_three_terminations() {
    // Reproduce the OLA 0.10.9 loss witness. The receiver kept packet 8.
    let socket = Fake::default();
    let sender = socket.clone();
    let (mut c, mut view) = pair(Box::new(move |_| Ok(Box::new(sender.clone()))));
    apply(&mut c, &format!("NET CID 0 {CID}"));
    apply(&mut c, &format!("NET CONFIG 1 1 OUT SACN {DEST} 1 1 - 190"));
    apply(&mut c, "NET ARM 2 1");
    for i in 1..=8 {
        view.submit(
            Instant::now(),
            &image(&[(1, if i <= 4 { 17 } else { 243 })]),
        );
        until(|| socket.sent().len() >= i);
    }
    apply(&mut c, "NET OFF 3 1");
    let frames = socket.sent();
    assert_eq!(frames.len(), 11);
    for (i, (_, p)) in frames.iter().enumerate() {
        assert_eq!(
            (p[111], p[112]),
            (i as u8 + 1, if i < 8 { 0 } else { 0x40 })
        );
    }
    view.submit(Instant::now(), &image(&[(1, 171)]));
    apply(&mut c, "NET ARM 4 1");
    assert_eq!(socket.sent().len(), 11);
    view.submit(Instant::now(), &image(&[(1, 0)]));
    until(|| socket.sent().len() >= 12);
    apply(&mut c, "NET OFF");
    let packets = socket.sent();
    let first = &packets[11].1;
    assert!(first[126..].iter().all(|&v| v == 0));
    assert_eq!(&first[108..113], &[190, 0, 0, 12, 0]);
    assert_eq!(wire::sacn_gap(frames[7].1[111], first[111]), Some(3));
    assert_eq!(packets.len(), 15);
}

#[test]
fn ordinary_and_synchronized_share_only_data_counters_across_off() {
    let socket = Fake::default();
    let sender = socket.clone();
    let (mut c, mut view) = pair(Box::new(move |_| Ok(Box::new(sender.clone()))));
    let mut n = 0;
    for (i, (cid, option, seq)) in [
        (CID, "", 1),
        ("BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB", "", 1),
        (CID, " SACNSEND 7962", 5),
        (CID, "", 9),
    ]
    .into_iter()
    .enumerate()
    {
        let rev = 4 * i;
        apply(&mut c, &format!("NET CID {rev} {cid}"));
        apply(
            &mut c,
            &format!("NET CONFIG {} 3 OUT SACN {DEST} 1 1 - 190", rev + 1),
        );
        apply(&mut c, &format!("NET ARM {} 3{option}", rev + 2));
        view.submit(Instant::now(), &image(&[(1, 20 + i as u8)]));
        until(|| socket.sent().len() >= n + 1 + usize::from(!option.is_empty()));
        apply(&mut c, "NET OFF");
        let out = socket.sent();
        assert_eq!(out[n].1[111], seq);
        assert_eq!(out[n].1[126], 20 + i as u8);
        if !option.is_empty() {
            assert_eq!(out[n + 1].1.len(), 49);
            assert_eq!(out[n + 1].1[44], 1);
        }
        n += 4 + usize::from(!option.is_empty());
        assert_eq!(out.len(), n);
        assert!(c.workers.is_empty());
    }
}

#[test]
fn ordinary_fanout_reserves_each_number_only_once_including_retirement() {
    for same_socket in [true, false] {
        let socket = Fake::default();
        let sender = socket.clone();
        let (mut c, mut view) = pair(Box::new(move |_| Ok(Box::new(sender.clone()))));
        apply(&mut c, &format!("NET CID 0 {CID}"));
        apply(&mut c, &format!("NET CONFIG 1 1 OUT SACN {DEST} 1 2 - 190"));
        let local = if same_socket { 41000 } else { 42000 };
        apply(
            &mut c,
            &format!("NET CONFIG 2 2 OUT SACN 192.0.2.1/24:{local} 192.0.2.3:41001 1 1 - 190"),
        );
        apply(&mut c, "NET ARM 3 1");
        apply(&mut c, "NET ARM 4 2");
        reject(&mut c, "NET CID 5 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB");
        assert_eq!(c.workers.len(), if same_socket { 1 } else { 2 });
        view.submit(Instant::now(), &image(&[(1, 15), (2, 22)]));
        until(|| socket.sent().len() == 3);
        apply(&mut c, "NET OFF 5 2");
        assert_eq!(socket.sent().len(), 6);
        view.submit(Instant::now(), &image(&[(1, 113), (2, 27)]));
        until(|| socket.sent().len() == 8);
        apply(&mut c, "NET OFF");
        let sent = socket.sent();
        assert_eq!(sent.len(), 14);
        for (u, n) in [(1, 9), (2, 5)] {
            let mut numbers = sent
                .iter()
                .filter_map(|(_, p)| (p[114] == u).then_some(p[111]))
                .collect::<Vec<_>>();
            numbers.sort_unstable();
            assert_eq!(numbers, (1..=n).collect::<Vec<_>>());
        }
        // No discovery or synchronization marker is introduced by the sequence bank.
        assert!(sent
            .iter()
            .all(|(_, p)| p.len() == 638 && p[109..111] == [0, 0]));
    }
}

#[test]
fn ordinary_failed_open_keeps_previous_counters_and_does_not_reserve_a_third_identity() {
    let mut c = pair(Box::new(|_| Err(io::ErrorKind::AddrInUse.into()))).0;
    let at = Instant::now();
    let ids = [OWN, [0xbb; 16], [0xcc; 16]];
    for (i, cid) in ids[..2].iter().copied().enumerate() {
        let data = c.sending.ordinary(Some(cid), at).unwrap();
        for j in 1..=255 {
            assert_eq!(data.reserve(32768), j);
        }
        assert_eq!(data.reserve(1), 1);
        c.sending
            .remember(at + Duration::from_millis(i as u64), data);
    }
    let wait = at + Duration::from_millis(2500);
    assert!(c
        .sending
        .ordinary(Some(ids[2]), wait - Duration::from_nanos(1))
        .is_err());
    assert!(c.sending.ordinary(Some(ids[2]), wait).is_ok());
    assert!(c.sending.ordinary(None, at).is_err());
    assert!(c.sending.ordinary(Some([0; 16]), at).is_err());
    assert!(c.sending.ordinary(Some(wire::LAB_CID), at).is_err());
    apply(&mut c, &format!("NET CID 0 {CID}"));
    apply(
        &mut c,
        &format!("NET CONFIG 1 1 OUT SACN {DEST} 32768 32768 - 190"),
    );
    reject(&mut c, "NET ARM 2 1");
    assert!(c.workers.is_empty());
    for id in &ids[..2] {
        let data = c.sending.ordinary(Some(*id), wait).unwrap();
        assert_eq!(data.reserve(32768), 0);
        assert_eq!(data.reserve(32768), 1);
        assert_eq!(data.reserve(1), 2);
    }
}

#[test]
fn actual_worker_general_off_retains_only_sequences_not_endpoints_rights_or_images() {
    let socket = Fake::default();
    let sender = socket.clone();
    let (mut c, mut view) = pair(Box::new(move |_| Ok(Box::new(sender.clone()))));
    for turn in 0..2 {
        let rev = 4 * turn;
        apply(&mut c, &format!("NET CID {rev} {CID}"));
        apply(
            &mut c,
            &format!("NET CONFIG {} 1 OUT SACN {DEST} 1 1 - 190", rev + 1),
        );
        apply(&mut c, &format!("NET ARM {} 1 SACNSEND {SYNC}", rev + 2));
        assert!(apply(&mut c, "NET SACNSEND 0").ends_with("@WAIT@-@0@0@-@0@0"));
        view.submit(Instant::now(), &image(&[(1, 127)]));
        until(|| socket.sent().len() >= turn * 5 + 2);
        apply(&mut c, "NET OFF");
        assert!(c.workers.is_empty());
        assert!(c.slots.iter().all(Option::is_none));
        assert!(apply(&mut c, "NET STATUS 0").ends_with("cid=- slots=-"));
        assert!(apply(&mut c, "NET SACNSEND 0").ends_with("retry_ms=0 output=-"));
        view.submit(Instant::now(), &image(&[(1, 219)]));
        assert_eq!(socket.sent().len(), turn * 5 + 5);
    }
    let packets = socket
        .sent()
        .into_iter()
        .map(|(_, p)| decode(&p, OWN, SYNC))
        .collect::<Vec<_>>();
    assert_eq!(
        packets,
        [
            Level(1, 1, 127),
            Mark(1),
            End(1, 2),
            End(1, 3),
            End(1, 4),
            Level(1, 5, 127),
            Mark(2),
            End(1, 6),
            End(1, 7),
            End(1, 8),
        ]
    );
}
