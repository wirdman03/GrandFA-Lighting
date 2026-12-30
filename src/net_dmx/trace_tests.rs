use super::*;
use crate::net_dmx::tests::{apply, config, until, Fake};
use std::mem::size_of;

fn local(protocol: Protocol) -> Config {
    let mut cfg = config(protocol, false);
    cfg.local = "127.0.0.1:40110".parse().unwrap();
    cfg.peer = "127.0.0.1:40111".parse().unwrap();
    cfg
}

fn fixture() -> (Registry, Arc<Probe>, Arc<Timeline>) {
    let registry = Registry::new();
    let mut lane = Lane::new(local(Protocol::Art), None, registry.origin);
    lane.trace = registry.prepare(&lane, 37);
    registry.register(&lane);
    let probe = lane.trace.take().unwrap();
    let timeline = Arc::new(Timeline::new(registry.origin));
    assert!(probe.timeline.set(timeline.clone()).is_ok());
    (registry, probe, timeline)
}

fn report(registry: &Registry) -> String {
    let mut bytes = vec![];
    registry.report(&mut bytes, 0).unwrap();
    String::from_utf8(bytes).unwrap()
}

#[test]
fn replacement_after_cadence_gate_reveals_sleep_signal_and_full_transfer_times() {
    let (r, p, t) = fixture();
    let mut v = Visit::new(&p);
    let time = |n| r.origin + Duration::from_micros(n);
    t.park(Duration::from_millis(8), time(500));
    p.publish(time(1000), time(1014), time(1020), None);
    p.signal(time(1022), false);
    p.signal(time(1024), true);
    t.wake(time(1522));
    t.mark(Phase::Output, 1, time(1550));
    v.turn(time(1550), time(1551), true);
    v.take(time(1000), time(1550), time(1555), None);
    p.note_send(time(1600), time(1710), &Ok(20), 20);
    v.finish(time(1550), time(1740));
    let m = &p.metrics;
    assert_eq!(read(&m.max_wake_us), 500);
    assert_eq!(read(&m.max_prepare_us), 45);
    assert_eq!(read(&m.max_tx_us), 110);
    assert_eq!(read(&m.max_work_us), 185);
    assert_eq!(read(&p.eligible), 24551);
    t.park(Duration::from_millis(8), time(18000));
    p.publish(time(20300), time(20320), time(20323), None);
    p.signal(time(20330), false);
    p.signal(time(20331), true);
    t.wake(time(20400));
    v.turn(time(20420), time(20421), true);
    v.gate(Gate::Period, Some(time(24550)));
    t.park(Duration::from_micros(4100), time(20450));
    p.publish(
        time(45000),
        time(45006),
        time(45009),
        Some(p.victim(time(45007))),
    );
    let n = &p.producer.entries[0];
    assert_eq!(read(&n.phase), Phase::Park as u64);
    let e = n.data.load();
    assert_eq!((e.job, e.replaced, e.victim_frame_us), (3, 2, 20301));
    assert_eq!(
        (e.victim_ready_us, e.victim_signal_us, e.victim_signalled_us),
        (20324, 20331, 20332)
    );
    assert_eq!(
        (e.victim_seen_us, e.victim_age_us, e.victim_wait_us),
        (20422, 24707, 24684)
    );
    assert_eq!((e.gate_reason, e.gate_us), (1, 20422));
    assert_eq!(
        (e.park_us, e.request_us, e.eligible_us),
        (20451, 4100, 24551)
    );
    p.signal(time(45030), false);
    p.signal(time(45031), true);
    t.wake(time(46930));
    t.mark(Phase::Output, 1, time(47010));
    v.turn(time(47010), time(47012), true);
    v.take(time(45000), time(47010), time(47015), None);
    v.finish(time(47010), time(47020));
    let after = &p.consumer.entries[0];
    assert_eq!(read(&after.kind), Kind::After as u64);
    let e = after.data.load();
    assert_eq!((e.job, e.replaced, e.period), (3, 2, 0));
    assert_eq!(
        (e.age_us, e.after_due_us, e.oversleep_us),
        (2010, 2001, 22380)
    );
    assert_eq!(read(&m.max_wake_us), 1900);
    assert_eq!(read(&m.turns), 3);
    assert_eq!(read(&m.period_gates), 1);
    assert_eq!(read(&m.max_turn_gap_us), 26590);
    assert_eq!(read(&m.max_unpark_us), 2);
    assert_eq!(read(&m.wake_samples), 2);
    assert_eq!(read(&p.worst.data.job), 3);
    let text = report(&r);
    assert!(text.contains("kind=replace phase=park"));
    assert!(text.contains("kind=after_replace phase=output"));
    assert!(text.contains("min_ready_gap_us=19303 max_ready_gap_us=24686"));
    assert!(text.ends_with("type=end summaries=1 events=4 evicted=0\n"));
}

#[test]
fn no_false_wake_latency_and_one_shared_socket_can_explain_a_busy_neighbour() {
    let (r, p, t) = fixture();
    let mut v = Visit::new(&p);
    let at = |n| r.origin + Duration::from_micros(n);
    t.park(Duration::from_millis(8), at(0));
    t.wake(at(9400));
    t.mark(Phase::Output, 1, at(9504));
    p.publish(at(9500), at(9501), at(9502), None);
    // A worker already running can take a job before unpark.
    v.turn(at(9504), at(9504), true);
    v.take(at(9500), at(9504), at(9505), None);
    p.signal(at(9510), false);
    p.signal(at(9511), true);
    v.finish(at(9504), at(9512));
    assert_eq!(read(&p.metrics.wake_samples), 0);
    assert_eq!(read(&p.metrics.max_oversleep_us), 1400);
    assert_eq!(read(&p.worst.data.signal_us), 0);
    p.publish(at(34500), at(34501), at(34502), None);
    t.mark(Phase::Send, 16, at(34800));
    p.publish(at(59500), at(59501), at(59502), Some(p.victim(at(59501))));
    let entry = &p.producer.entries[0];
    assert_eq!(read(&entry.phase), Phase::Send as u64);
    assert_eq!(read(&entry.data.phase_slot), 16);
    assert_eq!(read(&entry.data.phase_us), 34801);
    assert_eq!(read(&entry.data.victim_seen_us), 0);
    t.transitioning();
    p.publish(at(84500), at(84501), at(84502), Some(p.victim(at(84501))));
    let row = &p.producer.entries[1];
    assert_eq!(read(&row.phase), Phase::Moving as u64);
    assert_eq!(read(&row.data.park_us), 0);
    assert_eq!(read(&row.data.wake_us), 0);
}

#[test]
fn storage_is_bounded_and_records_only_accepted_loopback_output_generations() {
    let r = Registry::new();
    let mut non_local = local(Protocol::Art);
    non_local.peer = "192.0.2.2:41000".parse().unwrap();
    let mut multi = local(Protocol::Sacn);
    multi.multicast = true;
    let mut input = local(Protocol::Art);
    input.source = Some(Source::ArtNet(1));
    for cfg in [non_local, multi, input, config(Protocol::Art, false)] {
        let lane = Lane::new(cfg, None, r.origin);
        assert!(r.prepare(&lane, 1).is_none());
        r.register(&lane);
    }
    let mut lane = Lane::new(local(Protocol::Art), None, r.origin);
    drop(r.prepare(&lane, 1)); // rejected before successful arm
    for i in 1..=ENDPOINTS {
        lane.trace = r.prepare(&lane, i as u64);
        assert_eq!(lane.trace.as_ref().unwrap().index, i - 1);
        r.register(&lane);
    }
    lane.trace = r.prepare(&lane, 17);
    assert!(lane.trace.is_none());
    r.register(&lane);
    let p = r.records[0].get().unwrap();
    for i in 0..102_u64 {
        let now = r.origin + Duration::from_millis(i * 25);
        p.publish(now, now, now, (i != 0).then(|| p.victim(now)));
    }
    let text = report(&r);
    assert!(text.contains("omitted=1\n"));
    assert!(text.contains("type=end summaries=16 events=32 evicted=69\n"));
    let events = text
        .lines()
        .filter(|s| s.contains("type=event"))
        .collect::<Vec<_>>();
    assert_eq!(events.len(), ROWS);
    assert!(events[0].contains(" job=71 "));
    assert!(events[ROWS - 1].contains(" job=102 "));
    assert!(text.is_ascii() && !text.contains("127.0.") && !text.contains("192.0."));
    let storage = size_of::<Registry>()
        + ENDPOINTS
            * (size_of::<Probe>()
                + size_of::<Visit>()
                + size_of::<Timeline>()
                + size_of::<Counts>()
                + 3 * ROWS * size_of::<Entry>());
    assert!(storage < 640 * 1024);
    eprintln!(
        "DMX trace 16 generations, storage excluding Arc/allocator metadata = {storage} bytes"
    );
    let exhausted = AtomicU64::new(u64::MAX);
    inc(&exhausted);
    assert_eq!(read(&exhausted), u64::MAX);
    let mut bad = io::Cursor::new([0u8; 1]);
    assert!(r.report(&mut bad, 0).is_err());
}

#[test]
fn driver_errors_are_propagated_once_and_do_not_taint_a_new_generation() {
    let socket = Fake::default();
    let fake = socket.clone();
    let (mut control, mut link) = pair(Box::new(move |_| Ok(Box::new(fake.clone()))));
    let registry = Arc::new(Registry::new());
    control.trace = Some(registry.clone());
    link.trace = Some(registry.clone());
    apply(
        &mut control,
        "NET CONFIG 0 1 OUT ARTNET 127.0.0.1/8:40110 127.0.0.1:40111 1 1 - -",
    );
    apply(&mut control, "NET ARM 1 1");
    let p = registry.records[0].get().unwrap();
    let frames = Frames::from([(1, [0xA7; 512])]);
    socket.0.lock().unwrap().short_write = true;
    link.submit(Instant::now(), &frames);
    until(|| p.stats.fault.load(Acquire) == IO);
    apply(&mut control, "NET OFF 2 1");
    assert_eq!(read(&p.metrics.partial), 1);
    assert_eq!(read(&p.stats.errors), 1);
    assert!(socket.sent().is_empty());
    apply(&mut control, "NET ARM 3 1");
    let next = registry.records[1].get().unwrap();
    link.submit(Instant::now(), &frames);
    until(|| !socket.sent().is_empty());
    control.off();
    assert_eq!(read(&next.metrics.partial), 0);
    assert_eq!(read(&next.stats.errors), 0);
    assert_eq!(read(&next.stats.taken), 1);
    assert_eq!(socket.sent().len(), 1);
    let text = report(&registry);
    assert!(text.contains("type=summary slot=1 generation=2"));
    assert!(text.contains("kind=fault"));
    assert!(text.contains("type=summary slot=1 generation=4"));
    assert!(!text.contains("127.0.") && !text.contains("A7A7"));
    link.trace = None;
}

#[test]
fn largest_publication_gap_keeps_the_first_matching_job_after_ring_eviction() {
    let (r, p, _) = fixture();
    let at = |us| r.origin + Duration::from_micros(us);
    p.publish(at(100), at(105), at(115), None);
    assert!(report(&r).contains("max_frame_gap_job=0 max_frame_gap_end_us=0"));
    for (index, stamp) in (0..64).map(|i| 57_370 + i * 57_270).enumerate() {
        // The initial record and all ties have the same frame gap. The
        // ready times vary and the first replacement will be evicted.
        let enter = at(stamp + 10);
        let decision = at(stamp + 11);
        let ready = at(stamp + 30 + index as u64);
        p.publish(at(stamp), enter, ready, Some(p.victim(decision)));
    }
    let text = report(&r);
    assert!(text.contains("max_frame_gap_us=57270 max_frame_gap_job=2 max_frame_gap_end_us=57371"));
    assert!(text.ends_with("events=32 evicted=32\n"));
    let frame = at(63 * 57_270 + 57_370 + 60_000);
    p.publish(frame, frame, frame, None);
    assert!(report(&r).contains(&format!(
        "max_frame_gap_us=60000 max_frame_gap_job=66 max_frame_gap_end_us={}",
        p.stamp(frame)
    )));
}
