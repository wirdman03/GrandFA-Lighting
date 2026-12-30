//! The driver consumes synthetic datagrams. No network or system interfaces.
use super::*;
use crate::net_dmx::tests::{apply, config, parts, read, reject, Fake};

const SYNC: &[u8; 14] = b"Art-Net\0\0\x52\0\x0e\0\0";
const ROW: &str = "1 IN ARTNET 192.0.2.1/24:41000 192.0.2.2:41001 1 2 7:3 -";

fn dmx(universe: u16, seq: u8, value: u8) -> Vec<u8> {
    let mut bytes = wire::art_dmx(universe, seq.max(1), &[value; 512])[..20].to_vec();
    bytes[12] = seq;
    bytes[13] = 3;
    bytes[16..18].copy_from_slice(&2u16.to_be_bytes());
    bytes
}

struct Fixture {
    t: Instant,
    control: Control,
    view: Link,
    lane: Arc<Lane>,
    driver: Driver,
    monitor: Fake,
}

impl Fixture {
    fn new(span: u16) -> Self {
        let t = Instant::now();
        let (mut control, view) = pair(Box::new(|_| Ok(Box::new(Fake::default()))));
        let mut cfg = config(Protocol::Art, true);
        cfg.last = span;
        cfg.physical = 3;
        let lane = Arc::new(Lane::prepare(cfg, None, t, true));
        let monitor = Fake::default();
        let mut driver = Driver::new(Box::new(monitor.clone()), Protocol::Art);
        driver.attach(lane.clone()).unwrap();
        control.revision = 9;
        control.slots[0] = Some(Selection {
            cfg,
            generation: 7,
            origin: t,
            stats: lane.stats.clone(),
            armed: true,
        });
        lane.enabled.store(true, Ordering::Release);
        view.shared.lock().unwrap()[0] = Some(lane.clone());
        Self {
            t,
            control,
            view,
            lane,
            driver,
            monitor,
        }
    }

    fn at(&self, ms: u64) -> Instant {
        self.t + Duration::from_millis(ms)
    }

    fn packet(&mut self, ms: u64, bytes: &[u8]) {
        self.driver
            .receive(self.lane.cfg.peer.into(), bytes, self.at(ms));
    }

    fn levels(&mut self, ms: u64, u: u16, seq: u8, value: u8) {
        self.packet(ms, &dmx(u, seq, value));
    }

    fn marker(&mut self, ms: u64) {
        self.packet(ms, SYNC);
    }

    fn capture(&mut self, ms: u64) -> Vec<(u16, u8, u8, u64)> {
        let mut got = Vec::new();
        let capacity = self.view.incoming.capacity();
        self.view.capture(self.at(ms), |f| {
            assert_eq!(f.source, Source::ArtNet(7));
            assert!(f.ordered() && !f.ended);
            assert_eq!(f.values().len(), 2);
            got.push((
                f.universe,
                f.sequence,
                f.values()[0],
                f.at.duration_since(self.t).as_millis() as u64,
            ));
            1
        });
        assert_eq!(capacity, self.view.incoming.capacity());
        assert!(self.monitor.sent().is_empty());
        got
    }

    fn report(&self, ms: u64, expected: &str) {
        assert_eq!(
            self.control.artsync(16, self.at(ms)),
            format!("NET ARTSYNC #16 revision=9 inputs=1@7@{expected}")
        );
    }

    fn enter(&mut self) {
        self.levels(0, 1, 1, 10);
        assert_eq!(self.capture(0), [(1, 1, 10, 0)]);
        self.marker(1);
        self.report(1, "SYNC@0@0@1@0@0@0");
    }
}

#[test]
fn a_marker_requires_recent_identified_data_and_exactly_fourteen_bytes() {
    let mut f = Fixture::new(2);
    f.marker(0);
    f.report(0, "ASYNC@-@0@0@0@0@0");
    let mut foreign = dmx(1, 1, 66);
    foreign[13] = 2;
    f.packet(1, &foreign);
    f.levels(1, 3, 1, 77);
    f.levels(1, 1, 0, 88);
    f.marker(1);
    f.report(1, "ASYNC@-@0@0@0@0@0");
    assert_eq!(read(&f.lane.stats.received), 0);
    f.levels(2, 1, 2, 11);
    for peer in ["192.0.2.9:41001", "192.0.2.2:41002", "[::1]:41001"] {
        f.driver.receive(peer.parse().unwrap(), SYNC, f.at(3));
    }
    f.driver.receive_packet(
        f.lane.cfg.peer.into(),
        SYNC,
        Some(multicast::Destination {
            address: Ipv4Addr::new(239, 255, 0, 1),
            index: 1,
        }),
        f.at(3),
    );
    assert_eq!(read(&f.lane.stats.foreign), 6);
    for byte in 0..14 {
        for bit in 0..8 {
            let mut wrong = *SYNC;
            wrong[byte] ^= 1 << bit;
            f.packet(3, &wrong);
        }
    }
    for size in 0..14 {
        f.packet(4, &SYNC[..size]);
    }
    f.packet(5, &[SYNC.as_slice(), &[0]].concat());
    assert_eq!(read(&f.lane.stats.invalid), 1 + 14 * 8 + 14 + 1);
    f.report(5, "ASYNC@-@0@0@0@0@0");
    f.marker(102); // exactly 100 ms, previous evidence has expired
    assert!(f.capture(102).is_empty());
    f.report(102, "ASYNC@-@0@0@0@0@0");
    f.levels(103, 1, 3, 44);
    f.marker(202); // 99 ms, first delimiter discards unrendered direct data
    assert!(f.capture(202).is_empty());
    assert_eq!(read(&f.lane.stats.dropped), 1);
    f.report(202, "SYNC@0@0@1@0@0@0");
}

#[test]
fn full_group_is_atomic_at_the_marker_with_original_dates_and_no_replay() {
    let mut f = Fixture::new(2);
    f.enter();
    f.levels(2, 2, 255, 21);
    assert!(f.capture(2).is_empty());
    f.report(2, "SYNC@1@1@1@0@0@0");
    f.levels(3, 1, 2, 11);
    assert!(f.capture(3).is_empty());
    f.report(3, "SYNC@2@2@1@0@0@0");
    f.marker(5);
    assert!(f.capture(4).is_empty()); // both arrivals predate this render, not the marker
    f.marker(6); // empty duplicate does not reactivate a group
    assert_eq!(f.capture(6), [(1, 2, 11, 3), (2, 255, 21, 2)]);
    f.marker(6);
    assert!(f.capture(6).is_empty());
    f.levels(8, 1, 3, 12);
    f.levels(8, 2, 1, 22);
    f.marker(8);
    assert_eq!(f.capture(8), [(1, 3, 12, 8), (2, 1, 22, 8)]);
    f.report(10, "SYNC@2@0@5@2@0@0");
    assert_eq!(read(&f.lane.stats.lost), 0);
    assert_eq!(read(&f.lane.stats.received), 5);
    assert_eq!(read(&f.lane.stats.applied), 5);
}

#[test]
fn any_expired_member_discards_the_whole_group_at_collection_or_capture() {
    for close in [101, 102] {
        let mut f = Fixture::new(2);
        f.enter();
        f.levels(2, 1, 2, 10);
        f.levels(100, 2, 1, 20);
        f.marker(close);
        assert!(f.capture(102).is_empty());
        assert_eq!(read(&f.lane.stats.stale), 2);
        f.report(
            close.max(102),
            if close == 101 {
                "SYNC@1@0@2@0@1@0"
            } else {
                "SYNC@0@0@2@0@1@0"
            },
        );
        f.levels(103, 1, 3, 11);
        f.levels(104, 2, 2, 21);
        f.marker(105);
        assert_eq!(f.capture(202), [(1, 3, 11, 103), (2, 2, 21, 104)]);
    }
}

#[test]
fn timeout_includes_the_exact_four_second_boundary_and_drops_pre_timeout_arrivals() {
    let mut f = Fixture::new(2);
    f.enter();
    f.levels(4000, 1, 2, 12);
    f.report(4000, "SYNC@3999@1@1@0@0@0");
    f.report(4001, "ASYNC@4000@0@1@0@1@1");
    // A read stamped before the timeout can lose a lock race against a
    // capture/diagnostic. It must never reappear as an asynchronous packet.
    f.levels(4000, 2, 1, 22);
    assert!(f.capture(4001).is_empty());
    f.marker(4001);
    f.report(4001, "ASYNC@4000@0@1@0@1@1");
    f.levels(4001, 2, 2, 23);
    assert_eq!(f.capture(4001), [(2, 2, 23, 4001)]);
    f.marker(4002);
    f.report(4002, "SYNC@0@0@2@0@1@1");
    f.marker(8001); // the latest valid marker, not the first, is the reference
    f.report(8002, "SYNC@1@0@3@0@1@1");
    f.levels(12001, 1, 3, 13); // exact timeout, ordinary immediate operation
    assert_eq!(f.capture(12001), [(1, 3, 13, 12001)]);
    f.report(12001, "ASYNC@4000@0@3@0@1@2");
}

#[test]
fn a_gap_repeated_universe_disorder_or_bad_marker_never_bridges_an_interval() {
    for fault in 0..7 {
        let mut f = Fixture::new(2);
        f.enter();
        f.levels(2, 1, 2, 11);
        let mut next = 3;
        match fault {
            0 => f.levels(3, 1, 2, 22), // duplicate
            1 => f.levels(3, 1, 1, 22), // older
            2 => f.levels(3, 1, 0, 22), // numbering disabled
            3 => {
                f.levels(3, 1, 3, 22);
                next = 4;
            } // missing boundary
            4 => {
                f.levels(3, 1, 4, 22);
                next = 5;
            } // missing sequence
            5 => f.packet(3, &SYNC[..13]),
            6 => f.packet(3, &SYNC[..7]),
            _ => unreachable!(),
        }
        f.levels(4, 2, 4, 31);
        f.marker(5);
        assert!(f.capture(5).is_empty(), "fault {fault}");
        f.report(5, "SYNC@0@0@2@0@1@0");
        assert_eq!(read(&f.lane.stats.lost), u64::from(fault == 4));
        f.levels(6, 2, 5, 32);
        f.levels(7, 1, next, 12);
        f.marker(8);
        assert_eq!(f.capture(8), [(1, next, 12, 7), (2, 5, 32, 6)]);
    }
}

#[test]
fn incomplete_intervals_and_a_replaced_group_never_reach_the_renderer() {
    let mut f = Fixture::new(2);
    f.enter();
    f.levels(2, 1, 2, 10);
    f.marker(3);
    f.levels(4, 2, 10, 20);
    f.marker(5);
    assert!(f.capture(5).is_empty());
    f.report(5, "SYNC@0@0@3@0@2@0");
    f.levels(6, 1, 3, 11);
    f.levels(6, 2, 11, 21);
    f.marker(6);
    f.levels(7, 1, 4, 12);
    f.levels(7, 2, 12, 22);
    f.marker(8);
    assert_eq!(f.capture(9), [(1, 4, 12, 7), (2, 12, 22, 7)]);
    f.report(9, "SYNC@1@0@5@1@3@0");
    assert_eq!(read(&f.lane.stats.dropped), 4);
    // A damaged newer group also invalidates an outstanding older group.
    f.levels(10, 1, 5, 13);
    f.levels(10, 2, 13, 23);
    f.marker(11);
    f.levels(12, 1, 6, 14);
    f.marker(12);
    assert!(f.capture(12).is_empty());
    f.report(12, "SYNC@0@0@7@1@5@0");
}

#[test]
fn every_width_is_bounded_and_a_held_mailbox_never_splits_a_commit() {
    for span in 1..=SPAN as u16 {
        let mut f = Fixture::new(span);
        f.enter();
        let lane = f.lane.clone();
        let Mail::Sync(mail) = &lane.mail else {
            panic!()
        };
        for n in 0..48u8 {
            let ms = u64::from(n) + 2;
            for u in (1..=span).rev() {
                f.levels(ms, u, n + 2, n);
            }
            f.marker(ms);
            let held = mail.lock().unwrap();
            assert!(f.capture(ms).is_empty());
            drop(held);
        }
        let mut calls = 0;
        f.view.capture(f.at(50), |frame| {
            // Mail is not retained across callbacks. OFF is serialized
            // until all callbacks have completed, including on a driver fault.
            assert!(mail.try_lock().is_ok());
            assert!(f.control.shared.try_lock().is_err());
            assert_eq!(frame.values(), &[47, 47]);
            calls += 1;
            if calls == 1 {
                f.driver.fail();
            }
            usize::from(frame.universe % 2 != 0)
        });
        assert_eq!(calls, span);
        assert_eq!(read(&lane.stats.dropped), 47 * u64::from(span));
        assert_eq!(read(&lane.stats.applied), 1 + u64::from(span.div_ceil(2)));
        assert_eq!(read(&lane.stats.refused), u64::from(span / 2));
        f.report(50, "FAULT@1@0@49@1@47@0");
        assert!(f.capture(51).is_empty());
    }
}

#[test]
fn arm_contract_is_opt_in_tagged_and_exclusive_in_either_order() {
    let binds = Arc::new(AtomicU64::new(0));
    let called = binds.clone();
    let (mut c, _link) = pair(Box::new(move |_| {
        add(&called, 1);
        Ok(Box::new(Fake::default()))
    }));
    assert_eq!(
        apply(&mut c, "NET ARTSYNC 42"),
        "NET ARTSYNC #42 revision=0 inputs=-"
    );
    assert!(c
        .command("NET ARTSYNC 9 EXTRA")
        .unwrap_err()
        .starts_with("NET ARTSYNC #9 "));
    assert!(c
        .command("NET ARTSYNC BAD")
        .unwrap_err()
        .starts_with("NET ARTSYNC "));
    apply(&mut c, &format!("NET CONFIG 0 {ROW}"));
    for line in [
        "NET ARM 0 1 ARTSYNC",
        "NET ARM 1 2 ARTSYNC",
        "NET ARM 1 1 DISCOVERY",
        "NET ARM 1 1 ARTSYNC EXTRA",
        "NET OFF 1 1 ARTSYNC",
        "NET DROP 1 1 ARTSYNC",
    ] {
        reject(&mut c, line);
    }
    for (i, row) in [
        "2 IN ARTNET 192.0.2.1/24:41000 192.0.2.3:41001 3 4 8:4 -",
        "3 IN ARTNET 192.0.2.1/24:41002 192.0.2.3:41001 2 4 9:1 -",
        "4 OUT ARTNET 192.0.2.1/24:41003 192.0.2.2:41001 8 8 - -",
        "5 IN ARTNET 192.0.2.1/24:41004 192.0.2.2:41001 6 7 7:3 -",
    ]
    .into_iter()
    .enumerate()
    {
        apply(&mut c, &format!("NET CONFIG {} {row}", i + 1));
    }
    reject(&mut c, "NET ARM 5 4 ARTSYNC");
    assert_eq!(read(&binds), 0);
    assert_eq!(apply(&mut c, "NET ARM 5 1 ARTSYNC"), "NET ARM 1 revision=6");
    let standard = parts(&mut c, 1);
    assert_eq!(standard[2], "ARTNET");
    assert_eq!(standard[10], "ARMED");
    assert_eq!(standard.len(), 24);
    for i in [2, 3] {
        reject(&mut c, &format!("NET ARM 6 {i}"));
        reject(&mut c, &format!("NET ARM 6 {i} ARTSYNC"));
    }
    assert_eq!(read(&binds), 1);
    apply(&mut c, "NET ARM 6 5 ARTSYNC");
    assert_eq!(
        apply(&mut c, "NET ARTSYNC 9"),
        "NET ARTSYNC #9 revision=7 inputs=1@6@ASYNC@-@0@0@0@0@0,5@7@ASYNC@-@0@0@0@0@0"
    );
    apply(&mut c, "NET OFF 7 1");
    apply(&mut c, "NET ARM 8 2");
    reject(&mut c, "NET ARM 9 1 ARTSYNC");
    apply(&mut c, "NET ARM 9 1"); // ordinary inputs retain their existing sharing rules
    apply(&mut c, "NET OFF 10 2");
    apply(&mut c, "NET ARM 11 3");
    apply(&mut c, "NET OFF 12 1");
    reject(&mut c, "NET ARM 13 1 ARTSYNC");
    apply(&mut c, "NET OFF");
    assert_eq!(
        apply(&mut c, "NET ARTSYNC 9"),
        "NET ARTSYNC #9 revision=14 inputs=-"
    );
    apply(&mut c, "NET CID 14 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA");
    apply(&mut c, "NET CONFIG 15 1 IN SACN 192.0.2.1/24:41001 192.0.2.2:41002 1 1 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB -");
    reject(&mut c, "NET ARM 16 1 ARTSYNC");
    assert!(c.workers.is_empty());
}

#[test]
fn ordinary_input_does_not_opt_in_and_keeps_sequence_zero() {
    let mut f = Fixture::new(1);
    let cfg = f.lane.cfg;
    let ordinary = Arc::new(Lane::prepare(cfg, None, f.t, false));
    ordinary.enabled.store(true, Ordering::Release);
    f.driver.detach(0).unwrap();
    f.driver.attach(ordinary.clone()).unwrap();
    f.view.shared.lock().unwrap()[0] = Some(ordinary.clone());
    f.levels(0, 1, 0, 1);
    f.marker(0);
    f.levels(0, 1, 0, 2);
    let mut levels = Vec::new();
    f.view.capture(f.t, |frame| {
        assert!(!frame.ordered());
        levels.push(frame.values()[0]);
        1
    });
    assert_eq!(levels, [1, 2]);
    assert_eq!(read(&ordinary.stats.invalid), 1);
    assert_eq!(read(&ordinary.stats.applied), 2);
    assert_eq!(
        f.control.artsync(1, f.t),
        "NET ARTSYNC #1 revision=9 inputs=-"
    );
}

#[test]
fn off_and_new_generations_cannot_drain_either_half_of_an_old_bank() {
    for emergency in [false, true] {
        let mut f = Fixture::new(2);
        f.enter();
        f.levels(2, 1, 2, 10);
        f.levels(2, 2, 2, 20);
        f.marker(2);
        f.levels(3, 1, 3, 30);
        if emergency {
            apply(&mut f.control, "NET OFF");
            apply(&mut f.control, &format!("NET CONFIG 10 {ROW}"));
        } else {
            apply(&mut f.control, "NET OFF 9 1");
        }
        assert!(!f.lane.active());
        assert!(f.capture(3).is_empty());
        let revision = f.control.revision;
        apply(&mut f.control, &format!("NET ARM {revision} 1 ARTSYNC"));
        reject(&mut f.control, &format!("NET OFF {revision} 1"));
        f.marker(4);
        f.levels(5, 2, 3, 40);
        f.marker(5);
        assert!(f.capture(6).is_empty());
        let generation = revision + 1;
        assert_eq!(
            apply(&mut f.control, "NET ARTSYNC 1"),
            format!("NET ARTSYNC #1 revision={generation} inputs=1@{generation}@ASYNC@-@0@0@0@0@0")
        );
    }
}

#[test]
fn socket_truncation_without_a_peer_cannot_release_a_pending_image() {
    let mut f = Fixture::new(2);
    f.enter();
    f.levels(2, 1, 2, 11);
    // Windows can signal WSAEMSGSIZE instead of returning a prefix and sender.
    f.monitor
        .0
        .lock()
        .unwrap()
        .reads
        .push_back(io::Error::from_raw_os_error(10040));
    assert!(f.driver.drain().unwrap());
    f.levels(3, 2, 1, 21);
    f.marker(4);
    assert!(f.capture(4).is_empty());
    f.report(4, "SYNC@0@0@2@0@1@0");
    assert_eq!(read(&f.lane.stats.invalid), 1);
    f.levels(5, 1, 3, 12);
    f.levels(5, 2, 2, 22);
    f.marker(6);
    assert_eq!(f.capture(6), [(1, 3, 12, 5), (2, 2, 22, 5)]);
}

#[test]
fn direct_backpressure_and_a_regressing_delimiter_never_replay_old_data() {
    let mut f = Fixture::new(2);
    for seq in 1..=64 {
        f.levels(u64::from(seq), 1, seq, seq);
    }
    assert_eq!(read(&f.lane.stats.dropped), 56);
    assert_eq!(
        f.capture(60),
        (57u8..=60)
            .map(|n| (1, n, n, u64::from(n)))
            .collect::<Vec<_>>()
    );
    f.marker(65);
    assert_eq!(read(&f.lane.stats.dropped), 60);
    assert!(f.capture(65).is_empty());
    f.levels(66, 1, 65, 33);
    f.levels(67, 2, 1, 44);
    f.marker(66);
    f.marker(68);
    assert!(f.capture(68).is_empty());
    f.report(68, "SYNC@0@0@2@0@1@0");
    assert_eq!(read(&f.lane.stats.stale), 1);
}

#[test]
fn one_render_receives_both_universes_without_extending_route_authority() {
    use lanterne::session::Session;
    fn render(f: &mut Fixture, show: &mut Session, now: u64) -> [u8; 2] {
        let start = f.t;
        f.view.capture(f.at(now), |frame| {
            let Source::ArtNet(id) = frame.source else {
                panic!()
            };
            show.engine.receive_artnet(
                id,
                frame.universe,
                frame.sequence,
                frame.values(),
                frame.at.duration_since(start).as_millis() as u64,
            )
        });
        show.engine.frames(now)[&3][..2].try_into().unwrap()
    }

    let mut show = Session::default();
    for i in [1, 2] {
        show.execute(&format!("PATCH {i} 3 {i} DIM"), 0).unwrap();
        show.execute(
            &format!("ROUTE {i} DIM ARTNET 7 {i} 1 80 HOLD 25 FADE 0"),
            0,
        )
        .unwrap();
    }
    let original = show.encode();
    let mut f = Fixture::new(2);
    f.levels(0, 1, 1, 50);
    f.marker(1);
    f.levels(2, 1, 2, 11);
    assert_eq!(render(&mut f, &mut show, 10), [0, 0]);
    f.levels(12, 2, 1, 21);
    assert_eq!(render(&mut f, &mut show, 19), [0, 0]);
    f.marker(20);
    assert_eq!(render(&mut f, &mut show, 20), [11, 21]);
    assert_eq!(render(&mut f, &mut show, 26), [11, 21]);
    // The input timestamps determine HOLD, not the delivery boundary.
    assert_eq!(render(&mut f, &mut show, 27), [0, 21]);
    assert_eq!(render(&mut f, &mut show, 37), [0, 0]);
    f.levels(38, 1, 3, 12);
    f.levels(38, 2, 2, 22);
    f.marker(39);
    assert_eq!(render(&mut f, &mut show, 39), [0, 0]);
    show.execute("REARM 2 DIM ARTNET 7", 40).unwrap();
    assert_eq!(render(&mut f, &mut show, 40), [0, 0]);
    f.levels(41, 1, 4, 13);
    f.levels(41, 2, 3, 23);
    f.marker(42);
    assert_eq!(render(&mut f, &mut show, 42), [0, 23]);
    f.report(42, "SYNC@0@0@4@3@0@0");
    assert_eq!(read(&f.lane.stats.applied), 3);
    assert_eq!(read(&f.lane.stats.refused), 3);
    assert_eq!(show.encode(), original);
}
