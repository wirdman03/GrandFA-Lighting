// All clocks below are injected. No real-time test, policy request,
// semaphore, driver socket or task priority is exercised here.
use super::*;
use std::cell::Cell;

fn options(values: &[(&str, &str)]) -> Result<Plan> {
    Plan::read(|key| values.iter().find(|v| v.0 == key).map(|v| v.1.to_owned()))
}

#[test]
fn only_private_memory_and_an_explicit_mode_can_request_a_guard() {
    let mut values = vec![
        ("LANTERNE_DMX_LAB", "memory"),
        ("LANTERNE_DMX_LAB_PROTOCOL", "ARTNET"),
    ];
    assert!(options(&[]).is_err() && options(&values[1..]).is_err());
    let ordinary = options(&values).unwrap();
    assert!(!ordinary.driver && !ordinary.render && !ordinary.semaphore);
    for (mode, r, d) in [
        ("render", true, false),
        ("driver", false, true),
        ("paired", true, true),
    ] {
        values.push(("LANTERNE_DMX_LAB_MACH", mode));
        let p = options(&values).unwrap();
        assert_eq!((p.render, p.driver), (r, d));
        values.pop();
    }
    values.push(("LANTERNE_DMX_LAB_SEM", "render"));
    assert!(options(&values).unwrap().semaphore);
    for kv in [
        ("LANTERNE_DMX_LAB_MACH", "1"),
        ("LANTERNE_LAB_RR37", "render"),
        ("LANTERNE_MTC_MACH", "paired"),
        ("LANTERNE_MTC_DRIVER_IDLE_MS", "2"),
        ("LANTERNE_DMX_LAB_SECONDS", "9"),
        ("LANTERNE_DMX_LAB_SECONDS", "3601"),
        ("LANTERNE_DMX_LAB_SECONDS", "+10"),
        ("LANTERNE_LAB_DMX_CLOCK", "address"),
    ] {
        values.push(kv);
        assert!(options(&values).is_err());
        values.pop();
    }
    values[0].1 = "udp";
    assert!(options(&values).is_err());
}

struct Mock<'a>(&'a Cell<u8>, bool, bool);
impl Policy for Mock<'_> {
    fn check(&mut self) -> bool {
        self.1
    }
    fn restore(&mut self) -> Verdict {
        self.0.set(1);
        self.2.then_some(()).ok_or("restitution refusée")
    }
}
impl Drop for Mock<'_> {
    fn drop(&mut self) {
        self.0.set(self.0.get() + 2);
    }
}

#[test]
fn activation_verification_restoration_and_abandonment_are_fail_closed() {
    use std::panic::{catch_unwind, AssertUnwindSafe};
    let start = Instant::now();
    for variant in 0..9 {
        let (lane, _, _) = fixture(Protocol::Art, start);
        let calls = Cell::new(0);
        let until = if variant == 1 { start } else { start + GRID };
        let check = catch_unwind(AssertUnwindSafe(|| {
            scoped(
                &lane,
                until,
                || start,
                variant != 0,
                || {
                    if variant == 2 {
                        return Err("activation refusée");
                    }
                    if variant == 3 {
                        lane.enabled.store(false, Ordering::Release);
                    }
                    Ok(Mock(&calls, variant != 4, variant != 5))
                },
                |healthy| {
                    assert!(healthy());
                    match variant {
                        6 => Err("abandon"),
                        7 => panic!("simulated worker panic"),
                        _ => Ok(()),
                    }
                },
            )
        }));
        assert!(!lane.active());
        if variant == 7 {
            assert!(check.is_err());
        } else {
            assert_eq!(check.unwrap().is_ok(), matches!(variant, 0 | 8));
        }
        assert_eq!(
            calls.get(),
            match variant {
                0..=2 => 0,
                7 => 2,
                _ => 3,
            }
        );
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Case {
    Clean,
    Wake,
    Skip,
    Pending,
    Corrupt,
    Gate,
    NativeTail,
    StalledLead,
}

// Counterexample to "no wait exceeds the grid, so no frame can be lost".
// Timings are assumptions, not samples. A first wait overshoots by 3 ms,
// subsequent semaphore waits by 2.48 ms and native timers by 100 us.
fn injected_return(plan: Plan, now: Instant, due: Instant, stall: bool) -> Instant {
    let us = Duration::from_micros;
    let mut resumed = false;
    let mut at = now;
    while at < due {
        if let Some(cap) = plan.gate_cutoff(at, due, resumed) {
            let lag = if stall {
                49_000
            } else if resumed {
                2_480
            } else {
                3_000
            };
            at = cap.min(at + us(11_000)) + us(lag);
        } else {
            at = due + us(100);
        }
        resumed = true;
    }
    at
}

fn simulate(protocol: Protocol, case: Case) {
    let inject = matches!(case, Case::Gate | Case::NativeTail | Case::StalledLead);
    let plan = Plan {
        protocol,
        seconds: if inject { 30 } else { 10 },
        render: false,
        driver: false,
        semaphore: inject,
        split: inject && case != Case::Gate,
    };
    let epoch = Instant::now();
    let (lane, link, engine) = fixture(protocol, epoch);
    let mut source = Producer {
        engine,
        link,
        clock: Pacer::new(),
        meter: Meter::default(),
        epoch,
        end: epoch + Duration::from_secs(plan.seconds.into()),
        rows: Vec::new(),
    };
    let log = Arc::new(Mutex::new(Vec::with_capacity(plan.count() + 3)));
    let us = Duration::from_micros;
    let clock = Arc::new(AtomicU64::default());
    let feed = clock.clone();
    let mut driver = memory(&lane, log.clone(), move || {
        epoch + us(feed.load(Ordering::Relaxed))
    });
    let mut taken = Vec::new();
    let mut next = epoch;
    let mut previous = epoch;
    while next < source.end {
        let id = source.rows.len() as u32 + 1;
        let target = next;
        let start = if case == Case::Skip && id == 9 {
            next + GRID
        } else if inject && id > 1 {
            injected_return(
                plan,
                source.rows.last().unwrap().done,
                next,
                case == Case::StalledLead && id == 9,
            )
        } else {
            next
        };
        if start >= source.end {
            break;
        }
        let elapsed = start - epoch;
        source.meter.last = Phase::Wait;
        next = epoch + source.meter.next_frame(elapsed, &source.clock);
        let mut frames = mix(&mut source.engine, id, elapsed.as_millis() as u64);
        if case == Case::Corrupt && id == 256 {
            frames.get_mut(&1).unwrap()[420] = 1;
        }
        source.link.submit(start, &frames);
        source.rows.push(Render {
            target,
            start,
            wake: Some(start),
            mixed: start + us(4),
            done: start + us(8),
        });
        if case == Case::Wake && id == 3 || case == Case::Pending && id == 400 {
            continue;
        }
        let delay = if case == Case::Wake && id == 4 {
            us(33_568) - GRID
        } else {
            us(32)
        };
        let turn = (start + delay).max(previous + PERIOD);
        let turn = if id == 1 { start + us(32) } else { turn };
        clock.store((turn - epoch).as_micros() as u64 + 5, Ordering::Relaxed);
        driver.step_at(turn);
        let frame = driver.ports[&0].submitted.unwrap();
        taken.push(Take {
            frame,
            wake: Some(turn),
            turn,
            done: turn + us(8),
            gap: turn - previous,
            oversleep: delay,
            delayed: Some(turn),
            idle_work: Duration::ZERO,
        });
        previous = turn;
    }
    drop(Retire(&lane));
    clock.store(u64::from(plan.seconds) * 1_000_000 + 1, Ordering::Relaxed);
    drop(driver);
    let mut bytes = log.lock().unwrap();
    let verify = |rows: &[Delivery]| audit::verify(plan, &source, &lane, &taken, rows);
    assert_eq!(
        verify(&bytes),
        matches!(case, Case::Clean | Case::NativeTail)
    );
    assert_eq!(read(&lane.stats.replaced), u64::from(case == Case::Wake));
    assert_eq!(
        read(&lane.stats.taken),
        match case {
            Case::Clean | Case::Corrupt => 400,
            Case::Gate => 1_176,
            Case::NativeTail => 1_200,
            Case::StalledLead => 1_199,
            _ => 399,
        }
    );
    if inject {
        let missed = plan.count() - taken.len();
        let expected = format!("missed={missed} ");
        assert!(source.meter.stats(&source.clock).starts_with(&expected));
        assert!(bytes.iter().all(|p| p.valid));
        assert_eq!(read(&lane.stats.dropped), 0);
        assert_eq!(read(&lane.stats.sent), taken.len() as u64);
        assert!(source
            .rows
            .windows(2)
            .all(|w| w[1].start - w[0].start >= PERIOD));
        assert!(bytes
            .iter()
            .filter(|r| !r.end)
            .map(|r| r.at)
            .collect::<Vec<_>>()
            .windows(2)
            .all(|w| w[1] - w[0] >= PERIOD));
        eprintln!(
            "DMX INJECT {protocol:?} native_tail={} stalled={} missed={missed} delivered={}",
            plan.split,
            case == Case::StalledLead,
            taken.len()
        );
    }
    if case == Case::Clean {
        assert_eq!(
            read(&lane.stats.terminated),
            if protocol == Protocol::Sacn { 3 } else { 0 }
        );
        bytes.swap(12, 13);
        assert!(!verify(&bytes));
        bytes.swap(12, 13);
        bytes.pop();
        assert!(!verify(&bytes));
    }
}

#[test]
fn every_slot_both_wraps_strict_retirement_and_reordered_rows() {
    for protocol in [Protocol::Art, Protocol::Sacn] {
        simulate(protocol, Case::Clean);
        simulate(protocol, Case::Corrupt);
    }
}

#[test]
fn late_worker_missing_render_and_unconsumed_tail_are_distinct() {
    for protocol in [Protocol::Art, Protocol::Sacn] {
        for case in [Case::Wake, Case::Skip, Case::Pending] {
            simulate(protocol, case);
        }
    }
}

#[test]
fn a_fallback_or_unobserved_wait_cannot_validate_the_experiment() {
    let stats="ticks=400 missed=0 p99_late_upper_us=5000 timer_faults=0 wake_channel=0 native_timer=1 timer_absolute=395";
    assert!(audit::timing(stats, 400));
    assert!(!audit::timing(&stats.replace("5000", "5001"), 400));
    assert!(!audit::timing(&stats.replace("missed=0", "missed=1"), 400));
    assert!(audit::waited(stats, None));
    assert!(!audit::waited(&stats.replace("395", "0"), None));
    assert!(!audit::waited(
        &stats.replace("wake_channel=0", "wake_channel=1"),
        None
    ));
    assert!(!audit::waited(stats, Some([0; 5])));
    assert!(!audit::waited(stats, Some([0, 0, 1, 0, 1])));
    assert!(audit::waited(stats, Some([0, 0, 1, 0, 0])));
}

#[test]
fn the_native_tail_absorbs_only_early_jitter_and_never_moves_the_deadline() {
    for protocol in [Protocol::Art, Protocol::Sacn] {
        for case in [Case::Gate, Case::NativeTail, Case::StalledLead] {
            simulate(protocol, case);
        }
    }
}

#[test]
fn a_split_wait_requires_both_clocks_and_never_repeats_the_lead() {
    let mut values = vec![
        ("LANTERNE_DMX_LAB", "memory"),
        ("LANTERNE_DMX_LAB_PROTOCOL", "ARTNET"),
    ];
    let now = Instant::now();
    let due = now + GRID;
    let native = options(&values).unwrap();
    assert_eq!(native.gate_cutoff(now, due, false), None);
    values.push(("LANTERNE_DMX_LAB_SEM", "render"));
    assert_eq!(
        options(&values).unwrap().gate_cutoff(now, due, true),
        Some(due)
    );
    values.pop();
    values.push(("LANTERNE_DMX_LAB_SEM", "render-native"));
    let hybrid = options(&values).unwrap();
    let last = due - Duration::from_millis(10);
    assert_eq!(hybrid.gate_cutoff(now, due, false), Some(last));
    assert_eq!(hybrid.gate_cutoff(now, due, true), None);
    assert_eq!(hybrid.gate_cutoff(last, due, false), None);
    assert_eq!(hybrid.gate_cutoff(due, due, false), None);
    assert_eq!(
        injected_return(hybrid, now, due, false),
        due + Duration::from_micros(100)
    );

    let stats="native_timer=1 wake_channel=0 timer_faults=0 timer_absolute=319 timer_relative=0 timer_timeouts=0 timer_fired=319";
    let counts = Some([0, 0, 319, 0, 0]);
    assert!(audit::split_waited(stats, counts));
    for bad in [None, Some([0; 5]), Some([0, 0, 319, 0, 1])] {
        assert!(!audit::split_waited(stats, bad));
    }
    for part in stats.split_whitespace() {
        let (k, v) = part.split_once('=').unwrap();
        let altered = stats.replace(part, &format!("{k}={}", u8::from(v == "0")));
        assert!(!audit::split_waited(&altered, counts), "{part}");
        assert!(
            !audit::split_waited(&stats.replace(part, ""), counts),
            "{part}"
        );
    }
}

#[test]
fn a_split_refusal_still_retires_both_scopes() {
    let start = Instant::now();
    let (lane, _, _) = fixture(Protocol::Art, start);
    let a = Cell::new(0);
    let b = Cell::new(0);
    let run = scoped(
        &lane,
        start + GRID,
        || start,
        true,
        || Ok(Mock(&a, true, true)),
        |_| {
            scoped(
                &lane,
                start + GRID,
                || start,
                true,
                || Ok(Mock(&b, true, true)),
                |_| Err("sémaphore manquant"),
            )
        },
    );
    assert_eq!(run, Err("sémaphore manquant"));
    assert_eq!((a.get(), b.get()), (3, 3));
    assert!(!lane.active());
}
