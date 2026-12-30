//! Driver policy and latest-only mailbox at controlled monotone instants.
//! Compare observed and ordinary paths. No sleep or socket in this fixture.
use super::*;
use crate::net_dmx::tests::{config, read, Fake};

struct Rig {
    _editor: Control,
    link: Link,
    lane: Arc<Lane>,
    driver: Driver,
    fake: Fake,
    registry: trace::Registry,
    start: Instant,
}

impl Rig {
    fn new(trace: bool) -> Self {
        Self::for_protocol(Protocol::Art, trace)
    }
    fn for_protocol(protocol: Protocol, trace: bool) -> Self {
        let (editor, link) = pair(Box::new(|_| panic!("memory only")));
        let mut cfg = config(protocol, false);
        cfg.local = "127.0.0.1:38110".parse().unwrap();
        cfg.peer = "127.0.0.1:38111".parse().unwrap();
        let registry = trace::Registry::new();
        let start = Instant::now();
        let cid = (protocol == Protocol::Sacn).then_some([0x5a; 16]);
        let mut lane = Lane::new(cfg, cid, start);
        if trace {
            lane.trace = registry.prepare(&lane, 24);
            registry.register(&lane);
        }
        let lane = Arc::new(lane);
        lane.enabled.store(true, Ordering::Release);
        link.shared.lock().unwrap()[0] = Some(lane.clone());
        let fake = Fake::default();
        let mut driver = Driver::new(Box::new(fake.clone()), protocol);
        driver.attach(lane.clone()).unwrap();
        Self {
            _editor: editor,
            link,
            lane,
            driver,
            fake,
            registry,
            start,
        }
    }

    fn stamp(&self, t: u64) -> Instant {
        self.start + Duration::from_millis(t)
    }
    fn submit(&mut self, t: u64, value: u8) {
        self.link
            .submit(self.stamp(t), &Frames::from([(1, [value; 512])]));
    }
    fn step(&mut self, t: u64) {
        self.driver.step_at(self.stamp(t));
    }
    fn report(&self) -> String {
        let mut data = Vec::new();
        self.registry
            .report(&mut data, read(&self.link.skipped))
            .unwrap();
        String::from_utf8(data).unwrap()
    }
    fn sent(&self) -> Vec<u8> {
        self.fake.sent().iter().map(|(_, p)| p[18]).collect()
    }
}

#[test]
fn compressed_publication_after_a_late_take_has_no_legal_intermediate_send() {
    for observe in [false, true] {
        let mut rig = Rig::new(observe);
        rig.submit(0, 14);
        rig.step(21);
        rig.submit(25, 27);
        rig.step(25);
        assert_eq!(rig.driver.park_for(rig.stamp(25)), IDLE);
        rig.step(42);
        assert_eq!(rig.driver.park_for(rig.stamp(42)), Duration::from_millis(2));
        // A delayed dispatch at 21 means the next legal one is at 44.
        // An earlier publication at 43 has to retire frame 2.
        rig.submit(43, 39);
        rig.step(43);
        assert_eq!(rig.driver.park_for(rig.stamp(43)), POLL);
        rig.step(44);
        rig.step(44);
        rig.step(45);
        assert_eq!(rig.sent(), [14, 39]);
        assert_eq!(read(&rig.lane.stats.taken), 2);
        assert_eq!(read(&rig.lane.stats.replaced), 1);
        assert_eq!(read(&rig.lane.stats.max_age_us), 21000);
        let report = rig.report();
        if observe {
            assert!(report.contains("kind=replace"));
            assert!(report.contains("kind=after_replace"));
            assert!(report.contains("min_frame_gap_us=18000 max_frame_gap_us=25000"));
            assert!(report.contains("period_gates=3 "));
        } else {
            assert!(!report.contains("type=summary"));
        }
    }
}

#[test]
fn a_denied_lock_a_future_frame_a_duplicate_and_stale_cutoffs_are_distinct() {
    let mut rig = Rig::new(true);
    let lane = rig.lane.clone();
    let Mail::Out(mail) = &lane.mail else {
        panic!()
    };
    let data = Frames::from([(1, [31; 512])]);
    let slots = rig.link.shared.clone();
    let guard = slots.lock().unwrap();
    rig.submit(0, 9);
    drop(guard);
    rig.link.submit(rig.start - Duration::from_nanos(1), &data);
    rig.submit(0, 1);
    rig.submit(0, 2); // producer rejects a duplicate already waiting
    let held = mail.lock().unwrap();
    rig.step(0); // consumer try_lock
    assert_eq!(rig.driver.park_for(rig.start), POLL);
    rig.submit(1, 3); // renderer try_lock
    drop(held);
    rig.step(1);
    rig.submit(40, 4);
    rig.step(24); // future, after the period gate
    rig.step(40);
    rig.submit(40, 5);
    rig.step(63); // duplicate of an already taken stamp
    rig.submit(70, 6);
    rig.step(170); // 100 ms exactly
    rig.step(290); // stall at 250 ms since last accepted frame stamp
    rig.submit(291, 7);
    rig.step(291);
    assert_eq!(rig.sent(), [1, 4]);
    assert_eq!(lane.stats.fault.load(Ordering::Acquire), STALLED);
    let report = rig.report();
    for field in [
        "skipped=1 ",
        "contention=1 ",
        "before_origin=1 ",
        "not_newer=1 ",
        "try_busy=1 ",
        "future=1 ",
        "expired=1 ",
        "unordered=1 ",
        "stalls=1 ",
        "kind=busy ",
        "kind=duplicate ",
        "kind=stale ",
        "kind=stall ",
    ] {
        assert!(report.contains(field), "{field} missing: {report}");
    }
}

#[test]
fn udp_rejections_never_trigger_retries_or_fake_wake_samples() {
    for observe in [false, true] {
        let mut rig = Rig::new(observe);
        rig.fake.0.lock().unwrap().failures.extend([
            io::ErrorKind::WouldBlock,
            io::ErrorKind::Interrupted,
            io::ErrorKind::Other,
        ]);
        for t in [0, 23, 46, 69] {
            rig.submit(t, 19);
            rig.step(t);
        }
        assert!(rig.sent().is_empty());
        assert_eq!(read(&rig.lane.stats.taken), 3);
        assert_eq!(read(&rig.lane.stats.blocked), 2);
        assert_eq!(read(&rig.lane.stats.errors), 1);
        assert_eq!(rig.lane.stats.fault.load(Ordering::Acquire), IO);
        if observe {
            let report = rig.report();
            for field in [
                "would_block=1 ",
                "interrupted=1 ",
                "send_error=1 ",
                "wake_samples=0 ",
            ] {
                assert!(report.contains(field), "{field}");
            }
            assert_eq!(report.matches("kind=write ").count(), 2);
            assert_eq!(report.matches("kind=fault ").count(), 1);
        }
    }
}

#[test]
fn artnet_oversleep_alone_does_not_explain_a_stall_until_the_next_output_check() {
    // Replay the relative times of the failed 2 Hz campaign. The worker
    // woke before the deadline, but checked the lane after it. All times
    // below are offsets from the last accepted frame stamp in microseconds.
    for observe in [false, true] {
        for check in [246_892, 249_999, 250_000, 255_312] {
            let mut rig = Rig::new(observe);
            let start = rig.start;
            let at = |offset| start + Duration::from_micros(offset);
            rig.submit(0, 41);
            rig.driver.step_at(at(17));
            let wait = rig.driver.park_for(at(48));
            assert_eq!(wait, Duration::from_micros(8_000));
            if let Some(trace) = &rig.driver.trace {
                trace.park(wait, at(48));
                trace.wake(at(246_892));
            }
            rig.driver.step_at(at(check));
            let failed = check >= 250_000;
            assert_eq!(rig.lane.active(), !failed);
            // Subsequent good frames neither undo a fault nor count as
            // accepted or transmitted on a disarmed lane.
            let next = at(check) + Duration::from_nanos(500);
            rig.link.submit(next, &Frames::from([(1, [42; 512])]));
            rig.driver.step_at(next);
            let stats = &rig.lane.stats;
            assert_eq!(
                stats.fault.load(Ordering::Acquire),
                if failed { STALLED } else { 0 }
            );
            assert_eq!(read(&stats.errors), u64::from(failed));
            assert_eq!(read(&stats.submitted), if failed { 1 } else { 2 });
            assert_eq!(read(&stats.taken), read(&stats.submitted));
            assert_eq!(read(&stats.stale), 0);
            assert_eq!(read(&stats.replaced), 0);
            assert_eq!(rig.sent(), if failed { vec![41] } else { vec![41, 42] });
            let report = rig.report();
            let event = report.lines().find(|line| line.contains("kind=stall "));
            assert_eq!(event.is_some(), observe && failed);
            if let Some(event) = event {
                for field in [
                    format!("age_us={check}"),
                    format!("turn_gap_us={}", check - 17),
                    "oversleep_us=238844".to_owned(),
                    "request_us=8000".to_owned(),
                ] {
                    assert!(event.split_ascii_whitespace().any(|word| word == field));
                }
            }
        }
    }
}

#[test]
fn a_silent_sacn_image_does_not_postpone_the_next_mailbox_visit() {
    // Replay the gate from the 2 Hz bench. Times are in us relative to
    // 1_100_200_000. The previous dispatch at 178_328 follows from the
    // reported eligibility at 201_328 minus PERIOD. Its publication time
    // and payload were not retained. Exercise both a change and a repeat.
    for protocol in [Protocol::Art, Protocol::Sacn] {
        for change in [true, false] {
            for observe in [false, true] {
                let mut rig = Rig::for_protocol(protocol, observe);
                let start = rig.start;
                let at = |us| start + Duration::from_micros(us);
                for t in [0, 25, 50, 75] {
                    rig.submit(t, 41);
                    rig.step(t);
                }
                assert_eq!(rig.fake.sent().len(), 4);
                let frame = |value| Frames::from([(1, [value; 512])]);
                let levels = frame(if change { 42 } else { 41 });
                rig.link.submit(at(125_274), &frame(41));
                rig.driver.step_at(at(150_349));
                rig.link.submit(at(154_300), &levels);
                rig.driver.step_at(at(178_328));
                let expected_gate = protocol == Protocol::Art || change;
                let stats = &rig.lane.stats;
                assert_eq!(read(&stats.taken), 6);
                let sent = rig.fake.sent().len();
                assert_eq!(
                    sent,
                    if protocol == Protocol::Art {
                        6
                    } else if change {
                        5
                    } else {
                        4
                    }
                );

                // Image 44005 was seen before the next render. A real UDP
                // dispatch must still impose the minimum interval.
                rig.link.submit(at(178_800), &levels);
                rig.driver.step_at(at(180_893));
                rig.driver.step_at(at(194_397));
                let wait = rig.driver.park_for(at(194_409));
                rig.link.submit(at(201_655), &levels);
                rig.driver.step_at(at(202_978));
                let drops = u64::from(expected_gate);
                assert_eq!(read(&stats.submitted), 8);
                assert_eq!(
                    read(&stats.replaced),
                    drops,
                    "{protocol:?}, change={change}, trace={observe}, wait={wait:?}"
                );
                assert_eq!(read(&stats.dropped), drops);
                assert_eq!(read(&stats.taken), 8 - drops);
                assert_eq!(read(&stats.max_age_us), 25_075);
                assert_eq!(read(&stats.stale), 0);
                assert_eq!(
                    wait,
                    if expected_gate {
                        Duration::from_micros(6919)
                    } else {
                        IDLE
                    }
                );
                assert_eq!(rig.fake.sent().len(), sent + usize::from(expected_gate));
                if observe {
                    let report = rig.report();
                    assert_eq!(report.contains("kind=replace "), expected_gate);
                    assert_eq!(report.contains("kind=after_replace "), expected_gate);
                }
            }
        }
    }
}

#[test]
fn a_silent_take_preserves_real_replacements_and_does_not_delay_a_change() {
    for observe in [false, true] {
        let mut rig = Rig::for_protocol(Protocol::Sacn, observe);
        for t in [0, 25, 50, 75] {
            rig.submit(t, 41);
            rig.step(t);
        }
        rig.submit(100, 41);
        rig.submit(125, 41); // No visit. Even an identical pending image is lost.
        rig.step(126);
        assert_eq!(read(&rig.lane.stats.replaced), 1);
        rig.submit(127, 52);
        rig.step(127); // 52 ms since the last send, only 1 ms since the take.
        assert_eq!(rig.fake.sent()[4].1[126], 52);
        rig.submit(128, 53);
        rig.step(128);
        rig.submit(149, 54); // Real minimum-spacing gate after the change.
        rig.step(149);
        assert_eq!(rig.fake.sent().len(), 5);
        rig.step(150);
        let sent = rig.fake.sent();
        assert_eq!(sent.len(), 6);
        assert_eq!(sent[5].1[126], 54);
        for (i, (_, packet)) in sent.iter().enumerate() {
            assert_eq!(packet[111], (i + 1) as u8);
        }
        let stats = &rig.lane.stats;
        assert_eq!(read(&stats.submitted), 9);
        assert_eq!(read(&stats.taken), 7);
        assert_eq!(read(&stats.replaced), 2);
        assert_eq!(read(&stats.dropped), 2);
        if observe {
            let report = rig.report();
            assert_eq!(report.matches("kind=replace ").count(), 2);
            assert_eq!(report.matches("kind=after_replace ").count(), 2);
        }
    }
}

// Times in us from the Art-Net trace of 28 December. Infer dispatch 432
// one PERIOD before eligibility. Its publication time and all values are
// synthetic. Reusing the excess pause assumes an additive scheduler delay.
#[test]
fn delayed_penultimate_wait_can_still_serve_433_before_the_replacement() {
    for protocol in [Protocol::Art, Protocol::Sacn] {
        for observe in [false, true] {
            for (policy, lost) in [("stock", true), ("split", false), ("suspended", true)] {
                let mut rig = Rig::for_protocol(protocol, observe);
                let origin = rig.start;
                let at = |us| origin + Duration::from_micros(us);
                let frames = |n| Frames::from([(1, [n; 512])]);
                let prior = at(11_072_499) - PERIOD;
                rig.link.submit(prior, &frames(32));
                rig.driver.step_at(prior);
                rig.link.submit(at(11_050_920), &frames(33));
                rig.driver.step_at(at(11_051_961));
                rig.driver.step_at(at(11_063_881));
                let park = at(11_063_893);
                let request = if policy == "stock" {
                    IDLE
                } else {
                    rig.driver.park_for(park)
                };
                let wake = if policy == "suspended" {
                    // The host might instead resume at the same absolute
                    // instant regardless of the requested sleep length.
                    at(11_077_223)
                } else {
                    park + request + Duration::from_micros(5_330)
                };
                let turn = wake + Duration::from_micros(1);
                if turn < at(11_077_044) {
                    rig.driver.step_at(turn);
                }
                rig.link.submit(at(11_077_028), &frames(34));
                rig.driver.step_at(at(11_077_224));
                assert_eq!(read(&rig.lane.stats.replaced), u64::from(lost));
                assert_eq!(read(&rig.lane.stats.dropped), u64::from(lost));
                if lost {
                    assert_eq!(wake, at(11_077_223));
                } else {
                    assert_eq!(request, Duration::from_micros(6_606));
                    assert_eq!(turn, at(11_075_830));
                    let next = turn + PERIOD;
                    rig.driver.step_at(next - Duration::from_micros(1));
                    assert_eq!(read(&rig.lane.stats.taken), 2);
                    rig.driver.step_at(next);
                }
                let offset = if protocol == Protocol::Art { 18 } else { 126 };
                let bytes: Vec<_> = rig.fake.sent().iter().map(|(_, p)| p[offset]).collect();
                assert_eq!(bytes, if lost { vec![32, 34] } else { vec![32, 33, 34] });
                assert_eq!(read(&rig.lane.stats.taken), 3 - u64::from(lost));
                assert_eq!(read(&rig.lane.stats.stale), 0);
                assert_eq!(read(&rig.lane.stats.errors), 0);
                if observe {
                    assert_eq!(rig.report().contains("kind=replace "), lost);
                }
            }
        }
    }
}

#[test]
fn every_nominal_microsecond_of_a_gate_keeps_the_same_wake_budget() {
    let mut rig = Rig::new(false);
    rig.submit(0, 1);
    rig.step(1);
    rig.submit(1, 2);
    let due = rig.stamp(24);
    for us in 1_u64..=23_000 {
        let mut remaining = us;
        let mut waits = 0;
        while remaining > 0 {
            let left = Duration::from_micros(remaining);
            let request = rig.driver.park_for(due - left);
            let expected = match remaining {
                1..=8_000 => remaining,
                8_001..=9_999 => remaining - 2_000,
                _ => 8_000,
            };
            assert_eq!(request, Duration::from_micros(expected));
            remaining -= expected;
            waits += 1;
        }
        assert_eq!(waits, us.div_ceil(8_000));
    }
    rig.driver.step_at(due - Duration::from_nanos(1));
    assert_eq!(rig.sent(), [1]);
    rig.driver.step_at(due);
    assert_eq!(rig.sent(), [1, 2]);
    assert_eq!(rig.driver.park_for(due), IDLE);
}

#[test]
fn shared_worker_resolves_earliest_gate_before_shortening_a_wait() {
    use crate::net_dmx::tests::enabled;
    let mut rig = Rig::new(false);
    let mut cfg = rig.lane.cfg;
    cfg.slot = 1;
    cfg.first = 2;
    cfg.last = 2;
    cfg.peer.set_port(38112);
    let peer = enabled(cfg, rig.start);
    rig.driver.attach(peer.clone()).unwrap();
    rig.link.shared.lock().unwrap()[1] = Some(peer.clone());
    let images = |level| Frames::from([(1, [level; 512]), (2, [level + 10; 512])]);
    rig.link.submit(rig.start, &images(1));
    let a = rig.stamp(5);
    let b = a - Duration::from_micros(1_606);
    rig.driver.ports.get_mut(&1).unwrap().output(&rig.fake, b);
    rig.driver.step_at(a);
    let now = a + Duration::from_micros(14_394);
    rig.link.submit(now, &images(2));
    rig.driver.step_at(now);
    // 7 ms on B takes precedence. A alone would have asked for 6.606 ms.
    assert_eq!(rig.driver.park_for(now), Duration::from_millis(7));
    let mut input = config(Protocol::Art, true);
    input.slot = 2;
    rig.driver.attach(enabled(input, rig.start)).unwrap();
    assert_eq!(rig.driver.park_for(now), POLL);
    rig.driver.detach(2).unwrap();
    rig.driver.step_at(b + PERIOD);
    assert_eq!(rig.sent(), [11, 1, 12]);
    assert_eq!(rig.driver.park_for(b + PERIOD), a - b);
    rig.lane.enabled.store(false, Ordering::Release);
    rig.driver.step_at(a + PERIOD);
    assert_eq!(rig.sent(), [11, 1, 12]); // stop wins even at a legal deadline
    assert_eq!(read(&rig.lane.stats.taken), 1);
    assert_eq!(read(&peer.stats.taken), 2);
}

// A short, opt-in comparison of ordinary interruptible waits. Only the
// last 8.606 ms of the gate are timed. The start offset and the competing
// publication are simulated. No sender thread, real endpoint or priority.
#[test]
#[ignore = "wall-clock memory probe, about 5 s"]
fn compare_433_waits_in_memory() {
    const PAIRS: usize = 128;
    let mut failures = 0;
    for protocol in [Protocol::Art, Protocol::Sacn] {
        let mut samples = [Vec::new(), Vec::new()];
        let mut waits = [0, 0];
        let mut losses = [0, 0];
        for round in 0..PAIRS {
            for i in [round % 2, (round + 1) % 2] {
                let mut rig = Rig::for_protocol(protocol, false);
                rig.submit(0, 32);
                rig.step(0);
                rig.submit(1, 33);
                let due = rig.start + PERIOD;
                let base = due - Duration::from_micros(8_606);
                let replace = due + Duration::from_micros(4_545);
                rig.driver.step_at(base);
                let mut wait = idle::Wait::default();
                let origin = Instant::now();
                let mut now = base;
                while now < due {
                    let request = if i == 0 {
                        IDLE.min(due - now)
                    } else {
                        rig.driver.park_for(now)
                    };
                    assert!(!request.is_zero());
                    waits[i] += 1;
                    wait.pause(Instant::now(), request);
                    now = base + origin.elapsed();
                    if now >= replace {
                        rig.link.submit(replace, &Frames::from([(1, [34; 512])]));
                    }
                    rig.driver.step_at(now);
                }
                samples[i].push((now - due).as_micros());
                losses[i] += read(&rig.lane.stats.replaced);
                assert_eq!(read(&rig.lane.stats.taken), 2);
                assert_eq!(read(&rig.lane.stats.dropped), u64::from(now >= replace));
            }
        }
        for (i, xs) in samples.iter_mut().enumerate() {
            xs.sort_unstable();
            eprintln!(
                "DMX MEMORY protocol={protocol:?} tail={i} n={PAIRS} waits={} p95_us={} max_us={} replaced={}",
                waits[i], xs[(PAIRS * 95).div_ceil(100) - 1], xs[PAIRS - 1], losses[i]
            );
            failures += losses[i];
        }
    }
    assert_eq!(failures, 0, "at least one simulated replacement");
}
