//! Deterministic tests of bounded queues and the actual worker state machine.
use super::*;
use crate::net_dmx::tests::{config, enabled, read, sacn, Fake};

fn link(lane: &Arc<Lane>) -> Link {
    let mut slots: [Option<Arc<Lane>>; ENDPOINTS] = Default::default();
    slots[lane.cfg.slot] = Some(lane.clone());
    Link {
        trace: None,
        skipped: Arc::default(),
        shared: Arc::new(Mutex::new(slots)),
        incoming: Vec::with_capacity(SPAN * QUEUE_DEPTH),
    }
}

#[test]
fn udp_filter_matches_ip_port_cid_and_universe_then_counts_duplicates_and_losses() {
    let at = Instant::now();
    let socket = Fake::default();
    let mut driver = Driver::new(Box::new(socket.clone()), Protocol::Sacn);
    let mut cfg = config(Protocol::Sacn, true);
    cfg.last = 2;
    let lane = enabled(cfg, at);
    let mut view = link(&lane);
    driver.attach(lane.clone()).unwrap();
    let mut other = cfg;
    other.slot = 1;
    other.source = Some(Source::Sacn([0x61; 16]));
    let second = enabled(other, at);
    driver.attach(second.clone()).unwrap();
    let peer = SocketAddr::V4(cfg.peer);
    let count = &lane.stats;
    for unknown in ["192.0.2.2:41002", "192.0.2.3:41001", "[::1]:41001"] {
        driver.receive(unknown.parse().unwrap(), &sacn(1, 1, 512), at);
    }
    driver.receive(peer, &sacn(3, 1, 512), at);
    for foreign in [wire::LAB_CID, lane.cid.unwrap(), [0xFF; 16]] {
        let data = wire::sacn_data(1, 1, 100, foreign, &[0; 512]).unwrap();
        driver.receive(peer, &data, at);
    }
    driver.receive(peer, &[1; 18], at);
    driver.receive(peer, &sacn(1, 254, 2), at);
    driver.receive(peer, &sacn(1, 254, 2), at);
    driver.receive(peer, &sacn(1, 253, 2), at);
    driver.receive(peer, &sacn(2, 1, 4), at);
    driver.receive(peer, &sacn(1, 1, 6), at);
    driver.receive(
        peer,
        &wire::sacn_data(1, 1, 100, [0x61; 16], &[0; 512]).unwrap(),
        at,
    );
    assert_eq!(read(&count.foreign), 7);
    assert_eq!(read(&count.invalid), 1);
    assert_eq!(read(&count.received), 3);
    assert_eq!(read(&count.stale), 2);
    assert_eq!(read(&count.lost), 2);
    assert_eq!(read(&second.stats.received), 1);
    assert_eq!(read(&second.stats.foreign), 7);
    let mut got = Vec::new();
    view.capture(at, |f| {
        got.push((f.universe, f.sequence, f.values().len()));
        usize::from(f.universe == 1)
    });
    assert_eq!(got, [(1, 254, 2), (2, 1, 4), (1, 1, 6)]);
    assert_eq!(read(&count.refused), 1);
    view.capture(at, |_| panic!("already drained"));
    assert_eq!(read(&count.applied), 2);
    assert!(socket.sent().is_empty());
}

#[test]
fn overload_preserves_first_end_per_universe_and_caps_work_per_turn() {
    let at = Instant::now();
    let mut cfg = config(Protocol::Sacn, true);
    cfg.last = SPAN as u16;
    let lane = enabled(cfg, at);
    let mut port = Port::new(lane.clone());
    let mut view = link(&lane);
    for seq in 1..=30 {
        for u in 1..=cfg.last {
            let mut p = sacn(u, seq, 1);
            if (2..25).contains(&seq) {
                p[112] = 0x40;
            }
            port.accept(&Packet::parse(Protocol::Sacn, &p).unwrap(), at);
        }
    }
    let Mail::In(mail) = &lane.mail else { panic!() };
    let queue = mail.lock().unwrap();
    assert_eq!(queue.len(), 4 * SPAN);
    assert!(queue.iter().all(|f| f.ended));
    assert_eq!(read(&lane.stats.received), 30 * SPAN as u64);
    assert_eq!(read(&lane.stats.dropped), 26 * SPAN as u64);
    assert_eq!(read(&lane.stats.terminated), 23 * SPAN as u64);
    view.capture(at, |_| panic!("renderer must skip a held inbox"));
    drop(queue);
    let mut first = Vec::new();
    view.capture(at, |f| {
        first.push((f.universe, f.sequence));
        1
    });
    assert_eq!(first.len(), 4 * SPAN);
    assert_eq!(
        first[..SPAN],
        (1..=cfg.last).map(|u| (u, 2)).collect::<Vec<_>>()
    );
    assert!(mail.lock().unwrap().is_empty());
    for seq in 31..34 {
        for u in 1..=cfg.last {
            let p = sacn(u, seq, 1);
            port.accept(&Packet::parse(Protocol::Sacn, &p).unwrap(), at);
        }
    }
    view.capture(at + MAX_AGE, |_| panic!("expired input"));
    assert!(mail.lock().unwrap().is_empty());
    assert_eq!(read(&lane.stats.stale), 3 * SPAN as u64);
}

#[test]
fn stale_or_future_input_and_disabled_lanes_cannot_call_the_renderer() {
    let at = Instant::now() + Duration::from_millis(2);
    let lane = enabled(config(Protocol::Art, true), at);
    let mut port = Port::new(lane.clone());
    let mut view = link(&lane);
    for (n, time) in [
        (1, at - Duration::from_millis(1)),
        (2, at + PERIOD),
        (3, at + 2 * PERIOD),
    ] {
        port.accept(
            &Packet::parse(Protocol::Art, &wire::art_dmx(1, n, &[12; 512])).unwrap(),
            time,
        );
    }
    let shared = view.shared.clone();
    let busy = shared.lock().unwrap();
    view.capture(at + PERIOD, |_| panic!("renderer cannot wait for editor"));
    drop(busy);
    for _ in 0..2 {
        view.capture(at, |_| panic!("invalid timestamp"));
    }
    let mut got = 0;
    view.capture(at + PERIOD, |f| {
        assert_eq!(f.sequence, 2);
        got += 1;
        1
    });
    assert_eq!(got, 1);
    assert_eq!(read(&lane.stats.stale), 1);
    lane.enabled.store(false, Ordering::Release);
    view.capture(at + 2 * PERIOD, |_| panic!("disabled"));
    assert_eq!(read(&lane.stats.applied), 1);
}

#[test]
fn corrupted_or_saturated_udp_backlog_fails_attachment_safely() {
    let at = Instant::now();
    let socket = Fake::default();
    let mut driver = Driver::new(Box::new(socket.clone()), Protocol::Art);
    let cfg = config(Protocol::Art, true);
    let lane = enabled(cfg, at);
    for _ in 0..=DRAIN {
        socket.inject(cfg.peer, &wire::art_dmx(1, 1, &[20; 512]));
    }
    assert!(driver.attach(lane.clone()).is_err());
    assert!(driver.ports.is_empty());
    assert_eq!(socket.0.lock().unwrap().pending.len(), 1);
    driver.attach(lane.clone()).unwrap();
    assert_eq!(read(&lane.stats.received), 0);
    assert!(driver.attach(lane.clone()).is_err());
    socket.inject(cfg.peer, &[0; 4096]);
    socket.inject(cfg.peer, &wire::art_dmx(1, 1, &[20; 512]));
    {
        let mut rig = socket.0.lock().unwrap();
        rig.reads.push_back(io::ErrorKind::Interrupted.into());
        rig.reads.push_back(io::Error::from_raw_os_error(10040));
    }
    driver.step();
    assert_eq!(read(&lane.stats.invalid), 2);
    assert_eq!(read(&lane.stats.received), 1);
    assert!(lane.active());
    socket
        .0
        .lock()
        .unwrap()
        .reads
        .push_back(io::ErrorKind::ConnectionReset.into());
    driver.step();
    assert!(!lane.active());
    assert_eq!(lane.stats.fault.load(Ordering::Acquire), IO);
    assert_eq!(read(&lane.stats.errors), 1);
    let mut view = link(&lane);
    view.capture(Instant::now(), |_| panic!("faulted input"));
}

#[test]
fn output_is_latest_only_nonblocking_rate_limited_and_does_not_replay_on_unpatch() {
    let at = Instant::now() + Duration::from_millis(1);
    let mut cfg = config(Protocol::Sacn, false);
    cfg.last = 2;
    let socket = Fake::default();
    let lane = enabled(cfg, at);
    let mut port = Port::new(lane.clone());
    let mut view = link(&lane);
    let mut levels = Frames::from([(1, [40; 512]), (2, [20; 512]), (3, [90; 512])]);
    let Mail::Out(mail) = &lane.mail else {
        panic!()
    };
    let busy = mail.lock().unwrap();
    view.submit(at, &levels);
    port.output(&socket, at);
    assert!(busy.at.is_none());
    drop(busy);
    let shared = view.shared.clone();
    let busy = shared.lock().unwrap();
    view.submit(at, &levels);
    drop(busy);
    port.output(&socket, at);
    assert!(socket.sent().is_empty());
    assert_eq!(read(&lane.stats.dropped), 1);
    assert!(!lane.output_waiting.load(Ordering::Acquire));
    assert_eq!(read(&view.skipped), 1);
    assert_eq!(read(&lane.stats.contention), 1);
    assert_eq!(read(&lane.stats.submitted), 0);
    let ms = Duration::from_millis(1);
    view.submit(at - ms, &levels);
    view.submit(at, &levels);
    levels.insert(1, [50; 512]);
    view.submit(at + ms, &levels);
    view.submit(at + ms, &levels);
    port.output(&socket, at);
    assert!(socket.sent().is_empty());
    assert!(lane.output_waiting.load(Ordering::Acquire));
    port.output(&socket, at + ms);
    assert!(!lane.output_waiting.load(Ordering::Acquire));
    assert_eq!(read(&lane.stats.stale), 2);
    assert_eq!(read(&lane.stats.dropped), 2);
    assert_eq!(read(&lane.stats.submitted), 2);
    assert_eq!(read(&lane.stats.taken), 1);
    assert_eq!(read(&lane.stats.replaced), 1);
    assert_eq!(read(&lane.stats.blocked), 0);
    let sent = socket.sent();
    assert_eq!(sent.len(), 2);
    assert_eq!(sent[0].1[126], 50);
    assert_eq!(sent[1].1[126], 20);
    levels.remove(&1);
    levels.insert(2, [30; 512]);
    view.submit(at + 2 * ms, &levels);
    port.output(&socket, at + PERIOD);
    assert_eq!(socket.sent().len(), 2);
    port.output(&socket, at + ms + PERIOD);
    assert_eq!(read(&lane.stats.sent), 3);
    assert_eq!(read(&lane.stats.terminated), 3);
    let sent = socket.sent();
    for (_, packet) in &sent[2..5] {
        assert_eq!(packet[112], 0x40);
        assert_eq!(packet[114], 1);
        assert_eq!(packet[126], 0);
    }
    assert_eq!(sent[5].1[126], 30);
    // Pending mailbox is now empty. Older submissions still cannot pass
    // the worker's independent monotonically increasing timestamp check.
    view.submit(at + ms, &levels);
    port.output(&socket, at + 3 * PERIOD);
    view.submit(at + 3 * ms, &levels);
    port.output(&socket, at + 3 * ms + MAX_AGE);
    assert_eq!(read(&lane.stats.stale), 4);
    assert!(!lane.output_waiting.load(Ordering::Acquire));
    assert_eq!(read(&lane.stats.taken), 2);
    assert_eq!(read(&lane.stats.max_age_us), 22_000);
    assert_eq!(socket.sent().len(), 6);
    port.output(&socket, at + ms + STALL);
    assert!(lane.active());
    port.output(&socket, at + 2 * ms + STALL);
    assert!(!lane.active());
    assert_eq!(lane.stats.fault.load(Ordering::Acquire), STALLED);
    assert_eq!(read(&lane.stats.errors), 1);
    assert_eq!(read(&lane.stats.terminated), 6);
    view.submit(at + 2 * STALL, &levels);
    port.output(&socket, at + 2 * STALL);
    assert_eq!(socket.sent().len(), 9);
}

#[test]
fn io_failure_stops_all_started_universes_and_still_attempts_all_end_markers() {
    let at = Instant::now();
    let mut cfg = config(Protocol::Sacn, false);
    cfg.last = 2;
    let socket = Fake::default();
    let lane = enabled(cfg, at);
    let mut port = Port::new(lane.clone());
    let mut view = link(&lane);
    let levels = Frames::from([(1, [55; 512]), (2, [66; 512])]);
    view.submit(at, &levels);
    port.output(&socket, at);
    socket.0.lock().unwrap().failures.extend([
        io::ErrorKind::WouldBlock,
        io::ErrorKind::Interrupted,
        io::ErrorKind::ConnectionRefused,
        io::ErrorKind::ConnectionReset,
    ]);
    view.submit(at + PERIOD, &levels);
    port.output(&socket, at + PERIOD);
    assert_eq!(read(&lane.stats.dropped), 2);
    assert_eq!(read(&lane.stats.blocked), 2);
    assert_eq!(read(&lane.stats.contention), 0);
    assert_eq!(read(&lane.stats.replaced), 0);
    assert!(lane.active());
    view.submit(at + 2 * PERIOD, &levels);
    port.output(&socket, at + 2 * PERIOD);
    assert_eq!(lane.stats.fault.load(Ordering::Acquire), IO);
    assert_eq!(read(&lane.stats.errors), 2);
    assert_eq!(read(&lane.stats.terminated), 5);
    assert_eq!(read(&lane.stats.sent), 2);
    let packets = socket.sent();
    assert_eq!(packets.len(), 7);
    assert!(packets[2..]
        .iter()
        .all(|(_, p)| p[112] == 0x40 && p[126..].iter().all(|b| *b == 0)));
    port.stop(&socket, at + 3 * PERIOD);
    assert_eq!(socket.sent().len(), 7);
}

#[test]
fn short_write_stops_only_its_endpoint_and_fault_is_visible_even_before_off() {
    let at = Instant::now();
    let socket = Fake::default();
    let lane = enabled(config(Protocol::Art, false), at);
    let mut port = Port::new(lane.clone());
    let mut view = link(&lane);
    socket.0.lock().unwrap().short_write = true;
    view.submit(at, &Frames::from([(1, [120; 512])]));
    port.output(&socket, at);
    assert_eq!(read(&lane.stats.sent), 0);
    assert_eq!(read(&lane.stats.errors), 1);
    assert_eq!(lane.stats.fault.load(Ordering::Acquire), IO);
    assert!(socket.sent().is_empty());
    let lane = enabled(config(Protocol::Art, false), at);
    let mut next = Port::new(lane.clone());
    let mut view = link(&lane);
    view.submit(at, &Frames::from([(1, [30; 512])]));
    next.output(&socket, at);
    assert!(lane.active());
    assert_eq!(socket.sent().len(), 1);
    assert_eq!(socket.sent()[0].1[18], 30);
}

#[test]
fn old_mailbox_is_retired_even_after_unexpected_driver_exit() {
    let at = Instant::now();
    let socket = Fake::default();
    let lane = enabled(config(Protocol::Sacn, false), at);
    let mut view = link(&lane);
    let mut driver = Driver::new(Box::new(socket.clone()), Protocol::Sacn);
    driver.attach(lane.clone()).unwrap();
    view.submit(at, &Frames::from([(1, [25; 512])]));
    driver.step();
    let later = at + PERIOD;
    view.submit(later, &Frames::from([(1, [30; 512])]));
    drop(driver);
    assert_eq!(read(&lane.stats.errors), 1);
    assert_eq!(read(&lane.stats.terminated), 3);
    assert_eq!(socket.sent().len(), 4);
    let mut next = Driver::new(Box::new(socket.clone()), Protocol::Sacn);
    let fresh = enabled(lane.cfg, later);
    next.attach(fresh.clone()).unwrap();
    view.submit(later + PERIOD, &Frames::from([(1, [40; 512])]));
    next.step();
    assert!(fresh.active());
    assert_eq!(read(&fresh.stats.sent), 0);
    assert_eq!(socket.sent().len(), 4);
    next.detach(0).unwrap();
    assert!(next.detach(0).is_err());
    assert_eq!(socket.sent().len(), 4);
}

#[test]
fn forty_four_hz_senders_never_outgrow_forty_hz_renders_including_three_ends() {
    let origin = Instant::now();
    for width in [1, SPAN as u16] {
        for protocol in [Protocol::Art, Protocol::Sacn] {
            let mut cfg = config(protocol, true);
            cfg.last = width;
            let lane = enabled(cfg, origin);
            let mut port = Port::new(lane.clone());
            let mut view = link(&lane);
            let initial_capacity = view.incoming.capacity();
            let Mail::In(mail) = &lane.mail else { panic!() };
            let arrival = |n: u64| origin + Duration::from_nanos(n * 1_000_000_000 / 44);
            let mut count = 0u64;
            let mut next = 1u64;
            for tick in 1..=240 {
                let now = origin + Duration::from_millis(25 * tick);
                while arrival(next) <= now {
                    for u in 1..=width {
                        let data = match protocol {
                            Protocol::Art => {
                                wire::art_dmx(u, ((next - 1) % 255 + 1) as u8, &[next as u8; 512])
                                    .to_vec()
                            }
                            Protocol::Sacn => {
                                sacn(u, next as u8, if next % 2 == 0 { 1 } else { 512 })
                            }
                        };
                        port.accept(&Packet::parse(protocol, &data).unwrap(), arrival(next));
                    }
                    next += 1;
                }
                view.capture(now, |f| {
                    let expected = count / u64::from(width) + 1;
                    assert_eq!(f.at, arrival(expected));
                    assert!(now - f.at < Duration::from_millis(25));
                    assert_eq!(f.universe, (count % u64::from(width) + 1) as u16);
                    assert!(!f.ended);
                    count += 1;
                    1
                });
                assert!(mail.lock().unwrap().is_empty());
            }
            assert_eq!(count, 264 * u64::from(width));
            assert_eq!(read(&lane.stats.applied), count);
            if protocol == Protocol::Sacn {
                let last = origin + Duration::from_millis(6001);
                for seq in next..next + 3 {
                    for u in 1..=width {
                        let mut bytes = sacn(u, seq as u8, 0);
                        bytes[112] = 0x40;
                        port.accept(&Packet::parse(protocol, &bytes).unwrap(), last);
                    }
                }
                let mut ends = 0u64;
                view.capture(origin + Duration::from_millis(6025), |f| {
                    assert!(f.ended);
                    assert_eq!(f.at, last);
                    assert_eq!(f.sequence, (next + ends / u64::from(width)) as u8);
                    ends += 1;
                    1
                });
                assert_eq!(ends, 3 * u64::from(width));
                assert_eq!(read(&lane.stats.terminated), ends);
            }
            assert_eq!(read(&lane.stats.stale), 0);
            assert_eq!(read(&lane.stats.lost), 0);
            assert_eq!(read(&lane.stats.dropped), 0);
            assert_eq!(view.incoming.capacity(), initial_capacity);
        }
    }
}

#[test]
fn sacn_order_and_receipts_are_per_cid_and_universe_from_port_to_pixels() {
    let at = Instant::now();
    let socket = Fake::default();
    let mut driver = Driver::new(Box::new(socket.clone()), Protocol::Sacn);
    let mut cfg = config(Protocol::Sacn, true);
    cfg.first = 3;
    cfg.last = 4;
    let first = enabled(cfg, at);
    let mut view = link(&first);
    driver.attach(first.clone()).unwrap();
    let mut other = cfg;
    other.slot = 1;
    other.source = Some(Source::Sacn([0x61; 16]));
    let second = enabled(other, at);
    driver.attach(second.clone()).unwrap();
    view.shared.lock().unwrap()[1] = Some(second.clone());
    let mut engine = lanterne::engine::Engine::default();
    for cmd in ["PATCH 1 1 1 PIXEL", "PATCH 2 1 4 DIM", "PATCH 3 1 5 DIM"] {
        engine.apply(cmd, 0).unwrap();
    }
    for (id, attr, cid, universe, slot) in [
        (1, "R", "BB", 3, 1),
        (1, "G", "BB", 3, 2),
        (1, "B", "BB", 3, 3),
        (2, "DIM", "BB", 4, 1),
        (3, "DIM", "61", 3, 1),
    ] {
        let cmd = format!(
            "ROUTE {id} {attr} SACN {} {universe} {slot} 100 HOLD 2500 FADE 0",
            cid.repeat(16)
        );
        engine.apply(&cmd, 0).unwrap();
    }
    // None is refused by the socket. Some(0) reaches the engine but
    // cannot take a terminated route. Any positive count is one "applied".
    for (tick, (cid, universe, seq, end, values, expected)) in [
        (0xbb, 3, 0, false, &[11, 12, 13][..], Some(3)),
        (0xbb, 4, 237, false, &[41], Some(1)),
        (0x61, 3, 237, false, &[51], Some(1)),
        (0xbb, 3, 0, false, &[0, 0, 0], None),
        (0xbb, 3, 200, false, &[21], Some(1)),
        (0xbb, 3, 181, true, &[0], None),
        (0xbb, 3, 237, false, &[31, 32, 33], Some(3)),
        (0xbb, 3, 218, false, &[0, 0, 0], None),
        (0xbb, 3, 217, true, &[255, 255, 255], Some(3)),
        (0xbb, 3, 217, true, &[], None),
        (0xbb, 3, 215, true, &[], None),
        (0xbb, 3, 218, false, &[91, 92, 93], Some(0)),
        (0xbb, 3, 219, true, &[], Some(3)),
        (0xbb, 4, 238, false, &[42], Some(1)),
        (0x61, 3, 218, true, &[], None),
        (0x61, 3, 217, false, &[52], Some(1)),
    ]
    .into_iter()
    .enumerate()
    {
        let now = tick as u64;
        let time = at + Duration::from_millis(now);
        let mut packet = sacn(universe, seq, values.len());
        packet[22..38].fill(cid);
        packet[112] = if end { 0x40 } else { 0 };
        packet[126..].copy_from_slice(values);
        driver.receive(SocketAddr::V4(cfg.peer), &packet, time);
        let mut count = None;
        view.capture(time, |frame| {
            assert_eq!(frame.source, Source::Sacn([cid; 16]));
            assert_eq!(
                (frame.universe, frame.sequence, frame.ended),
                (universe, seq, end)
            );
            let n = engine.receive_sacn(
                [cid; 16],
                frame.universe,
                frame.sequence,
                frame.priority,
                (!frame.ended).then(|| frame.values()),
                now,
            );
            assert!(count.replace(n).is_none());
            n
        });
        assert_eq!(count, expected, "packet {tick}");
        match tick {
            5 => assert_eq!(&engine.frames(now)[&1][..5], &[21, 12, 13, 41, 51]),
            7 => assert_eq!(&engine.frames(now)[&1][..5], &[31, 32, 33, 41, 51]),
            15 => assert_eq!(&engine.frames(now)[&1][..5], &[0, 0, 0, 42, 52]),
            _ => {}
        }
    }
    let counters = |s: &Counts| {
        [
            read(&s.received),
            read(&s.applied),
            read(&s.refused),
            read(&s.stale),
            read(&s.lost),
            read(&s.terminated),
        ]
    };
    assert_eq!(counters(&first.stats), [8, 7, 1, 5, 36, 2]);
    assert_eq!(counters(&second.stats), [2, 2, 0, 1, 0, 0]);
    assert!(socket.sent().is_empty());
}

#[test]
fn silent_sacn_admissions_refresh_the_watchdog_but_not_the_keepalive_or_dispatch_clock() {
    let start = Instant::now();
    let at = |us| start + Duration::from_micros(us);
    let lane = enabled(config(Protocol::Sacn, false), start);
    let socket = Fake::default();
    let mut port = Port::new(lane.clone());
    let mut view = link(&lane);
    let levels = Frames::from([(1, [41; 512])]);
    for time in (0..=950_000).step_by(25_000).chain([974_999]) {
        view.submit(at(time), &levels);
        port.output(&socket, at(time));
    }
    assert_eq!(read(&lane.stats.taken), 40);
    assert_eq!(read(&lane.stats.sent), 4);
    assert_eq!(port.submitted, Some(at(974_999)));
    assert_eq!(port.dispatched, Some(at(75_000)));

    // Last actual transmission plus 900 ms, just 1 us after a silent take.
    view.submit(at(975_000), &levels);
    port.output(&socket, at(975_000));
    assert_eq!(read(&lane.stats.sent), 5);
    assert_eq!(port.dispatched, Some(at(975_000)));
    let changed = Frames::from([(1, [42; 512])]);
    view.submit(at(975_001), &changed);
    port.output(&socket, at(997_999));
    assert_eq!(read(&lane.stats.sent), 5);
    assert!(lane.output_waiting.load(Ordering::Acquire));
    port.output(&socket, at(998_000));
    assert_eq!(read(&lane.stats.sent), 6);
    assert_eq!(socket.sent()[5].1[126], 42);
    assert_eq!(read(&lane.stats.dropped), 0);
    assert_eq!(read(&lane.stats.stale), 0);
    port.output(&socket, at(975_001) + STALL);
    assert_eq!(lane.stats.fault.load(Ordering::Acquire), STALLED);
    assert_eq!(read(&lane.stats.terminated), 3);
}

#[test]
fn mixed_sacn_attempts_and_withdrawals_hold_the_period_and_never_delay_stop() {
    // The first universe changes, is blocked or is removed. The last one
    // is always an idle sACN repeat and cannot override the first result.
    for (withdraw, block) in [(false, false), (false, true), (true, false)] {
        let start = Instant::now();
        let at = |ms| start + Duration::from_millis(ms);
        let mut cfg = config(Protocol::Sacn, false);
        cfg.last = 2;
        let lane = enabled(cfg, start);
        let socket = Fake::default();
        let mut port = Port::new(lane.clone());
        let mut view = link(&lane);
        let mut levels = Frames::from([(1, [11; 512]), (2, [22; 512])]);
        for ms in [0, 25, 50, 75] {
            view.submit(at(ms), &levels);
            port.output(&socket, at(ms));
        }
        if withdraw {
            levels.remove(&1);
        } else {
            levels.insert(1, [33; 512]);
        }
        if block {
            socket
                .0
                .lock()
                .unwrap()
                .failures
                .push_back(io::ErrorKind::WouldBlock);
        }
        view.submit(at(100), &levels);
        port.output(&socket, at(100));
        assert_eq!(port.dispatched, Some(at(100)));
        assert_eq!(read(&lane.stats.blocked), u64::from(block));
        assert_eq!(read(&lane.stats.dropped), u64::from(block));
        assert_eq!(read(&lane.stats.terminated), if withdraw { 3 } else { 0 });
        let sent = read(&lane.stats.sent);
        assert_eq!(sent, 8 + u64::from(!block && !withdraw));

        levels.insert(2, [44; 512]);
        view.submit(at(101), &levels);
        port.output(&socket, at(101));
        assert_eq!(read(&lane.stats.taken), 5);
        assert_eq!(read(&lane.stats.sent), sent);
        lane.enabled.store(false, Ordering::Release);
        port.output(&socket, at(102));
        assert_eq!(read(&lane.stats.terminated), 6);
        assert_eq!(socket.sent().len() as u64, sent + 6);
    }
}
