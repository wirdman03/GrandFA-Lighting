//! Advance a fake clock across a release while the UDP worker is finishing a
//! turn. Only the real one-slot handoff and a memory socket are used here.
use super::*;
use crate::net_dmx::tests::{config, read, Fake};

fn us(n: u64) -> Duration {
    Duration::from_micros(n)
}

fn setup(protocol: Protocol, traced: bool) -> (Control, Link, Arc<Lane>, Fake, Driver) {
    let (editor, link) = pair(Box::new(|_| panic!("memory only")));
    let mut cfg = config(protocol, false);
    cfg.local = "127.0.0.1:38110".parse().unwrap();
    cfg.peer = "127.0.0.1:38111".parse().unwrap();
    let cid = (protocol == Protocol::Sacn).then_some([0x5a; 16]);
    let mut lane = Lane::new(cfg, cid, Instant::now());
    if traced {
        let registry = trace::Registry::new();
        lane.trace = registry.prepare(&lane, 42);
        registry.register(&lane);
    }
    let lane = Arc::new(lane);
    lane.enabled.store(true, Ordering::Release);
    link.shared.lock().unwrap()[0] = Some(lane.clone());
    let fake = Fake::default();
    let mut driver = Driver::new(Box::new(fake.clone()), protocol);
    driver.attach(lane.clone()).unwrap();
    (editor, link, lane, fake, driver)
}

fn image(n: u8) -> Frames {
    Frames::from([(1, [n; 512])])
}

#[test]
fn subtract_only_time_already_spent() {
    let origin = Instant::now();
    for budget in [us(1), POLL, IDLE, PERIOD] {
        for spent in [
            Duration::ZERO,
            us(1),
            us(99),
            budget,
            budget + us(1),
            Duration::from_secs(20),
        ] {
            let left = idle::remaining(origin, budget, origin + spent);
            assert_eq!(left, budget.saturating_sub(spent));
            assert_eq!(idle::remaining(origin + spent, budget, origin), budget);
            if spent < budget {
                assert_eq!(spent + left, budget);
            } else {
                assert!(left.is_zero());
            }
        }
    }
}

#[test]
fn no_unnecessary_poll_when_the_gate_opens_during_a_turn() {
    for protocol in [Protocol::Art, Protocol::Sacn] {
        for traced in [false, true] {
            for interval in [us(25_000), PERIOD] {
                for old in [true, false] {
                    let (_editor, mut link, lane, socket, mut driver) = setup(protocol, traced);
                    let start = lane.origin;
                    let first = start + interval - us(300);
                    let release = first + PERIOD;
                    let next = start + interval * 2;
                    link.submit(start, &image(1));
                    driver.step_at(first);
                    link.submit(start + interval, &image(2));
                    let turn = release - us(4);
                    driver.step_at(turn);
                    let ready = next - us(300);
                    assert_eq!(driver.park_after(turn, turn), us(4));
                    let wait = if old {
                        driver.park_for(ready)
                    } else {
                        driver.park_after(turn, ready)
                    };
                    assert_eq!(wait, if old { POLL } else { Duration::ZERO });
                    let take = ready + wait;
                    if take < next {
                        driver.step_at(take);
                        assert!(take.duration_since(first) >= PERIOD);
                        link.submit(next, &image(3));
                        // Neither a prompt recheck nor a new notification may
                        // bypass the minimum spacing between actual sends.
                        driver.step_at(next);
                        driver.step_at(take + PERIOD - us(1));
                        assert_eq!(socket.sent().len(), 2);
                        driver.step_at(take + PERIOD);
                    } else {
                        link.submit(next, &image(3));
                        driver.step_at(take);
                    }
                    let offset = match protocol {
                        Protocol::Art => 18,
                        Protocol::Sacn => 126,
                    };
                    let levels: Vec<_> = socket.sent().iter().map(|(_, p)| p[offset]).collect();
                    if old {
                        assert_eq!(levels, [1, 3]);
                    } else {
                        assert_eq!(levels, [1, 2, 3]);
                    }
                    assert_eq!(read(&lane.stats.submitted), 3);
                    assert_eq!(read(&lane.stats.taken), 3 - u64::from(old));
                    assert_eq!(read(&lane.stats.replaced), u64::from(old));
                    assert_eq!(read(&lane.stats.dropped), u64::from(old));
                    assert_eq!(read(&lane.stats.stale), 0);
                }
            }
        }
    }
}

#[test]
fn recheck_once_then_bound_lock_contention_staleness_and_future_images() {
    for protocol in [Protocol::Art, Protocol::Sacn] {
        for future in [false, true] {
            let (_editor, mut link, lane, socket, mut driver) = setup(protocol, false);
            let start = lane.origin;
            let due = start + PERIOD;
            link.submit(start, &image(1));
            driver.step_at(start);
            let stamp = if future { due + POLL } else { due - us(100) };
            link.submit(stamp, &image(2));
            let turn = due - us(1);
            driver.step_at(turn);
            assert_eq!(driver.park_after(turn, due), Duration::ZERO);
            let Mail::Out(mail) = &lane.mail else {
                unreachable!()
            };
            let held = (!future).then(|| mail.lock().unwrap());
            driver.step_at(due);
            assert_eq!(driver.park_after(due, due + us(1)), POLL);
            assert_eq!(driver.park_after(due, due + POLL), POLL);
            drop(held);
            driver.step_at(stamp + MAX_AGE);
            assert_eq!(read(&lane.stats.stale), 1);
            assert_eq!(read(&lane.stats.taken), 1);
            assert_eq!(socket.sent().len(), 1);
            driver.step_at(start + STALL);
            assert_eq!(lane.stats.fault.load(Ordering::Acquire), STALLED);
        }
    }
}

#[test]
fn synchronized_sender_still_requires_both_guards_and_an_active_lane() {
    let (mut control, mut link) = pair(Box::new(|_| panic!("memory only")));
    control.cid = Some([0x43; 16]);
    let at = Instant::now();
    let cfg = config(Protocol::Sacn, false);
    let mut lane = Lane::new(cfg, control.cid, at);
    // Model an output with a future arm and an independent dispatch gate.
    let arm = at + PERIOD;
    lane.sender = control.prepare_send(cfg, Some(11), arm).unwrap();
    let lane = Arc::new(lane);
    lane.enabled.store(true, Ordering::Release);
    link.shared.lock().unwrap()[cfg.slot] = Some(lane.clone());
    let socket = Fake::default();
    let mut driver = Driver::new(Box::new(socket.clone()), Protocol::Sacn);
    driver.attach(lane.clone()).unwrap();
    link.submit(at, &image(55));
    let visit = arm - us(40);
    driver.step_at(visit);
    assert!(socket.sent().is_empty());
    assert_eq!(driver.park_after(visit, arm - us(1)), us(1));
    assert_eq!(driver.park_after(visit, arm), Duration::ZERO);
    for offset in [1, 9, 111, 1_000] {
        driver.ports.get_mut(&cfg.slot).unwrap().dispatched = Some(at + us(offset));
        assert_eq!(driver.park_after(visit, arm), us(offset));
        assert_eq!(driver.park_after(visit, arm + us(offset)), Duration::ZERO);
    }
    lane.enabled.store(false, Ordering::Release);
    assert_eq!(driver.park_after(visit, arm + POLL), IDLE);
    driver.step_at(arm + POLL);
    assert!(socket.sent().is_empty());
    assert_eq!(read(&lane.stats.taken), 0);
}

#[test]
fn a_pause_during_the_scan_does_not_restart_the_original_sleep_budget() {
    for protocol in [Protocol::Art, Protocol::Sacn] {
        for previous in [true, false] {
            let (_editor, mut link, lane, socket, mut driver) = setup(protocol, false);
            let at = lane.origin;
            link.submit(at, &image(1));
            driver.step_at(at + us(20_000));
            link.submit(at + us(25_000), &image(2));
            let begin = at + us(38_000);
            driver.step_at(begin);
            let budget = driver.park_after(begin, begin);
            assert_eq!(budget, us(5_000));
            // A pause during the calculation of the idle budget or the
            // handoff to park_timeout consumes all five milliseconds.
            let ready = at + us(46_000);
            let extra = if previous {
                budget
            } else {
                idle::remaining(begin, budget, ready)
            };
            let take = ready + extra;
            let next = at + us(50_000);
            if take < next {
                driver.step_at(take);
                link.submit(next, &image(3));
                driver.step_at(take + PERIOD);
            } else {
                link.submit(next, &image(3));
                driver.step_at(take);
            }
            assert_eq!(read(&lane.stats.replaced), u64::from(previous));
            assert_eq!(read(&lane.stats.dropped), u64::from(previous));
            assert_eq!(read(&lane.stats.taken), 3 - u64::from(previous));
            assert_eq!(socket.sent().len(), 3 - usize::from(previous));
        }
    }
}
