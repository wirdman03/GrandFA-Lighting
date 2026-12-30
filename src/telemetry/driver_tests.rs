use super::*;
use crate::telemetry::tests::{config, Fake, ART, PRESS, UP};

const MS: Duration = Duration::from_millis(1);

fn setup(stream: Option<u8>, at: Instant) -> (Driver, Fake, Link) {
    let lane = Arc::new(Lane::new(config(stream), 1, at));
    lane.enabled.store(true, Ordering::Release);
    let socket = Fake::default();
    let driver = Driver::new(lane.clone(), Box::new(socket.clone()));
    let mut slots: [Option<Arc<Lane>>; SLOTS] = Default::default();
    slots[0] = Some(lane);
    let link = Link {
        shared: Arc::new(Mutex::new(slots)),
        seen: Default::default(),
        incoming: Vec::with_capacity(CAPACITY),
    };
    (driver, socket, link)
}

fn receive(driver: &mut Driver, bytes: &[u8], at: Instant) {
    driver.receive(driver.lane.cfg.peer.into(), bytes, at);
}

#[test]
fn duplicate_is_per_path_and_never_eats_a_double_click() {
    let now = Instant::now();
    let (mut driver, socket, mut link) = setup(None, now);
    let other = &b"/go\0,T\0\0"[..];
    for (bytes, n) in [
        (PRESS, 0),
        (other, 1),
        (PRESS, 2),
        (UP, 3),
        (UP, 4),
        (PRESS, 5),
        (PRESS, 14),
        (PRESS, 15),
    ] {
        receive(&mut driver, bytes, now + n * MS);
    }
    let mut got = Vec::new();
    link.capture(now + 15 * MS, |s| {
        let Signal::Osc(42, data) = s else {
            panic!("OSC expected")
        };
        got.push(data.to_vec());
        true
    });
    assert_eq!(got, [PRESS, other, UP, PRESS, PRESS]);
    assert_eq!(read(&driver.lane.stats.duplicate), 3);
    assert_eq!(read(&driver.lane.stats.received), 5);
    assert_eq!(read(&driver.lane.stats.applied), 5);
    assert_eq!(driver.incoming.len(), 2);
    assert!(socket.0.lock().unwrap().sent.is_empty());
}

#[test]
fn echo_guard_expires_and_intervening_release_rearms_the_same_path() {
    let now = Instant::now();
    let (mut driver, socket, mut link) = setup(None, now);
    let packet = Packet::osc(PRESS).unwrap();
    driver.send(packet, now, now).unwrap();
    receive(&mut driver, PRESS, now);
    receive(&mut driver, PRESS, now + ECHO - MS);
    receive(&mut driver, PRESS, now + ECHO);
    driver.send(packet, now + ECHO, now + ECHO).unwrap();
    receive(&mut driver, UP, now + ECHO + MS);
    receive(&mut driver, PRESS, now + ECHO + 2 * MS);
    let mut got = Vec::new();
    link.capture(now + ECHO + 2 * MS, |s| {
        let Signal::Osc(42, data) = s else {
            panic!("expected OSC")
        };
        got.push(data.to_vec());
        true
    });
    assert_eq!(got, [PRESS, UP, PRESS]);
    assert_eq!(read(&driver.lane.stats.echo), 2);
    assert_eq!(read(&driver.lane.stats.sent), 2);
    assert_eq!(socket.0.lock().unwrap().sent.len(), 2);
}

#[test]
fn history_and_payloads_have_fixed_limits_and_unsupported_packets_are_rejected() {
    let now = Instant::now();
    let (mut driver, _, mut link) = setup(None, now);
    let mut largest = [0; MAX_OSC];
    largest[..96].fill(b'x');
    largest[0] = b'/';
    largest[100..].copy_from_slice(b",i\0\0\0\0\xFF\xFF");
    assert_eq!(Packet::osc(&largest).unwrap().data(), largest);
    let mut oversize = largest;
    oversize[96] = b'X';
    assert!(Packet::osc(&oversize).is_none());
    let valid = [
        &b"/x\0\0,i\0\0\0\0\xFF\xFF"[..],
        b"/x\0\0,f\0\0\x3F\x80\0\0",
        PRESS,
        UP,
    ];
    for bytes in valid {
        assert!(Packet::osc(bytes).is_some());
        for n in 0..bytes.len() {
            assert!(Packet::osc(&bytes[..n]).is_none())
        }
    }
    let invalid = [
        &b"/x\0\0,i\0\0\0\x01\0\0"[..],
        b"/x\0\0,f\0\0\x7F\xC0\0\0",
        b"/x\0\0,i\0\0\xFF\xFF\xFF\xFF",
        b"/x\0\0,f\0\0\xBF\x80\0\0",
        b"/x\0X,F\0\0",
        b"/x\0\0,iT\0\0\0\0\0",
        b"/x\0\0,T\0\0\0\0\0\0",
        b"/x\0\0,I\0\0",
        b"#bundle\0",
        b"/*\0\0,T\0\0",
        b"//x\0,T\0\0",
        b"GO 1",
        b"/x\0\0,s\0\0GO 1\0\0\0\0",
        &[0; MAX_OSC + 1],
    ];
    for bytes in invalid {
        receive(&mut driver, bytes, now)
    }
    assert_eq!(read(&driver.lane.stats.invalid), invalid.len() as u64);
    assert_eq!(read(&driver.lane.stats.received), 0);
    for n in 0..=HISTORY {
        let data = format!("/{n:02}\0,T\0\0").into_bytes();
        receive(&mut driver, &data, now);
        link.capture(now, |_| true);
        driver.send(Packet::osc(&data).unwrap(), now, now).unwrap();
    }
    assert_eq!(driver.incoming.len(), HISTORY);
    assert_eq!(driver.feedback.len(), HISTORY);
    assert_eq!(driver.incoming.front().unwrap().packet.path(), b"/01");
}

#[test]
fn art_timecode_stream_filtration_all_rates_and_drop_frame_boundaries() {
    let now = Instant::now();
    let (mut driver, socket, mut link) = setup(Some(42), now);
    for n in 0..ART.len() {
        receive(&mut driver, &ART[..n], now)
    }
    for i in 0..=12 {
        let mut bytes = *ART;
        bytes[i] ^= 1;
        receive(&mut driver, &bytes, now);
    }
    for stream in 0..=255 {
        if stream != 42 {
            let mut bytes = *ART;
            bytes[13] = stream;
            receive(&mut driver, &bytes, now);
        }
    }
    for (i, value) in [(14, 24), (15, 60), (16, 60), (17, 24), (18, 4)] {
        let mut bytes = *ART;
        bytes[i] = value;
        receive(&mut driver, &bytes, now);
    }
    for n in 0..=1 {
        let mut skipped = *ART;
        skipped[14..].copy_from_slice(&[n, 0, 1, 0, 2]);
        receive(&mut driver, &skipped, now);
    }
    for false_sender in ["192.0.2.2:49999", "192.0.2.3:40002", "[::1]:40002"] {
        driver.receive(false_sender.parse().unwrap(), ART, now);
    }
    assert_eq!(read(&driver.lane.stats.invalid), 19 + 13 + 5 + 2);
    assert_eq!(read(&driver.lane.stats.foreign), 258);
    receive(&mut driver, ART, now);
    receive(&mut driver, ART, now + DUPLICATE - MS);
    receive(&mut driver, ART, now + DUPLICATE);
    for tail in [
        [1, 0, 0, 0, 1],
        [2, 0, 1, 0, 2],
        [15, 0, 0, 0, 3],
        [0, 0, 0, 0, 0],
    ] {
        let mut bytes = *ART;
        bytes[14..].copy_from_slice(&tail);
        receive(&mut driver, &bytes, now + DUPLICATE);
    }
    let mut positions = Vec::new();
    link.capture(now + DUPLICATE, |s| {
        let Signal::Art {
            source: 42,
            stream: 42,
            position_ms,
            at,
        } = s
        else {
            panic!("unexpected signal")
        };
        assert!(at == now || at == now + DUPLICATE);
        positions.push(position_ms);
        true
    });
    assert_eq!(positions, [500, 500, 40, 60060, 500, 0]);
    assert_eq!(read(&driver.lane.stats.duplicate), 1);
    assert_eq!(read(&driver.lane.stats.position), 1);
    assert!(driver.send(Packet::osc(PRESS).unwrap(), now, now).is_err());
    assert!(socket.0.lock().unwrap().sent.is_empty());
}

#[test]
fn osc_overflow_is_terminal_and_releases_a_refused_but_latched_action_once() {
    let now = Instant::now();
    let (mut driver, _, mut link) = setup(None, now);
    receive(&mut driver, PRESS, now);
    link.capture(now, |s| {
        assert_eq!(s, Signal::Osc(42, PRESS));
        false
    });
    assert_eq!(read(&driver.lane.stats.refused), 1);
    for i in 0..=CAPACITY {
        let bytes = if i % 2 == 0 { UP } else { PRESS };
        receive(&mut driver, bytes, now);
    }
    assert_eq!(driver.lane.stats.fault.load(Ordering::Acquire), OVERFLOW);
    assert!(driver.lane.queue.lock().unwrap().is_empty());
    assert_eq!(read(&driver.lane.stats.dropped), CAPACITY as u64 + 1);
    receive(&mut driver, PRESS, now + MAX_AGE);
    let mut resets = 0;
    link.capture(now + MAX_AGE, |s| {
        assert_eq!(s, Signal::Release(42));
        resets += 1;
        true
    });
    link.capture(now + MAX_AGE, |_| panic!("replayed input"));
    assert_eq!(resets, 1);
    assert_eq!(read(&driver.lane.stats.errors), 1);
    assert!(!driver.lane.active());
}

#[test]
fn render_skips_busy_mailbox_defers_future_and_releases_on_exact_osc_expiry() {
    let now = Instant::now() + MS;
    let (mut driver, _, mut link) = setup(None, now);
    receive(&mut driver, PRESS, now - MS);
    receive(&mut driver, PRESS, now + MS);
    let shared = link.shared.clone();
    let guard = shared.lock().unwrap();
    link.capture(now + MS, |_| panic!("editor lock must not block render"));
    drop(guard);
    let guard = driver.lane.queue.lock().unwrap();
    link.capture(now + MS, |_| panic!("worker lock must not block render"));
    drop(guard);
    link.capture(now, |_| panic!("future input"));
    link.capture(now + MAX_AGE, |s| {
        assert_eq!(s, Signal::Osc(42, PRESS));
        true
    });
    assert_eq!(read(&driver.lane.stats.applied), 1);
    receive(&mut driver, UP, now + MAX_AGE);
    receive(&mut driver, PRESS, now + MAX_AGE + MS);
    let mut resets = 0;
    link.capture(now + 2 * MAX_AGE, |s| {
        assert_eq!(s, Signal::Release(42));
        resets += 1;
        true
    });
    assert_eq!(resets, 1);
    assert_eq!(driver.lane.stats.fault.load(Ordering::Acquire), STALE);
    assert_eq!(read(&driver.lane.stats.stale), 2);
    assert_eq!(read(&driver.lane.stats.dropped), 1);
    assert!(driver.lane.queue.lock().unwrap().is_empty());
    link.capture(now + 2 * MAX_AGE + MS, |_| panic!("stale tail"));
}

#[test]
fn art_overflow_keeps_the_latest_positions_and_discards_expired_without_rearming() {
    let now = Instant::now();
    let (mut driver, _, mut link) = setup(Some(42), now);
    let cap = link.incoming.capacity();
    for n in 0..100u8 {
        let mut data = *ART;
        data[14] = n % 24;
        data[15] = n / 24;
        receive(&mut driver, &data, now);
    }
    assert_eq!(driver.lane.queue.lock().unwrap().len(), CAPACITY);
    assert_eq!(read(&driver.lane.stats.dropped), 100 - CAPACITY as u64);
    let mut positions = Vec::new();
    link.capture(now, |s| {
        let Signal::Art { position_ms, .. } = s else {
            panic!("expected time")
        };
        positions.push(position_ms);
        true
    });
    assert_eq!(positions.len(), CAPACITY);
    assert_eq!(positions[0], 3500);
    assert_eq!(positions[15], 4125);
    assert_eq!(link.incoming.capacity(), cap);
    receive(&mut driver, ART, now + MS);
    receive(&mut driver, ART, now + MAX_AGE);
    link.capture(now + MAX_AGE + MS, |s| {
        let Signal::Art {
            position_ms: 500, ..
        } = s
        else {
            panic!("expected fresh time")
        };
        true
    });
    assert_eq!(read(&driver.lane.stats.stale), 1);
    assert_eq!(read(&driver.lane.stats.applied), CAPACITY as u64 + 1);
    assert!(driver.lane.active());
}

#[test]
fn io_errors_transient_sends_retired_feedback_and_old_generations() {
    let now = Instant::now() + MS;
    let (mut driver, socket, mut link) = setup(None, now);
    let packet = Packet::osc(PRESS).unwrap();
    for (issued, observed) in [(now - MS, now), (now + MS, now), (now, now + MAX_AGE)] {
        assert!(driver.send(packet, issued, observed).is_err());
    }
    assert_eq!(read(&driver.lane.stats.stale), 3);
    socket
        .0
        .lock()
        .unwrap()
        .writes
        .extend([io::ErrorKind::Interrupted, io::ErrorKind::WouldBlock]);
    for _ in 0..2 {
        assert!(driver.send(packet, now, now).is_err())
    }
    assert!(driver.lane.active());
    assert_eq!(read(&driver.lane.stats.dropped), 2);
    receive(&mut driver, PRESS, now);
    link.capture(now, |_| true);
    assert_eq!(read(&driver.lane.stats.echo), 0);
    socket.0.lock().unwrap().short = true;
    assert!(driver.send(packet, now, now).is_err());
    assert_eq!(driver.lane.stats.fault.load(Ordering::Acquire), IO);
    assert_eq!(read(&driver.lane.stats.sent), 0);
    assert!(driver.send(packet, now, now).is_err());
    assert!(socket.0.lock().unwrap().sent.is_empty());
    let mut released = false;
    link.capture(now, |s| {
        assert_eq!(s, Signal::Release(42));
        released = true;
        true
    });
    assert!(released);
    let (mut next, socket, _) = setup(None, now);
    next.lane.enabled.store(false, Ordering::Release);
    assert!(next.send(packet, now, now).is_err());
    assert!(socket.0.lock().unwrap().sent.is_empty());
}

#[test]
fn reads_are_budgeted_and_truncated_or_corrupted_packets_never_escape() {
    let now = Instant::now();
    let (mut driver, socket, mut link) = setup(None, now);
    {
        let mut rig = socket.0.lock().unwrap();
        rig.reads.push_back(io::ErrorKind::Interrupted.into());
        rig.reads.push_back(io::Error::from_raw_os_error(10040));
    }
    for _ in 0..READ_LIMIT {
        socket.inject(&[0; 1024]);
    }
    socket.inject(PRESS);
    driver.drain();
    assert_eq!(socket.0.lock().unwrap().pending.len(), 3);
    driver.drain();
    assert_eq!(read(&driver.lane.stats.invalid), READ_LIMIT as u64 + 1);
    assert_eq!(read(&driver.lane.stats.received), 1);
    socket
        .0
        .lock()
        .unwrap()
        .reads
        .push_back(io::ErrorKind::ConnectionReset.into());
    driver.drain();
    link.capture(Instant::now(), |_| {
        panic!("unconsumed packets on dead lane")
    });
    assert_eq!(driver.lane.stats.fault.load(Ordering::Acquire), IO);
    assert_eq!(read(&driver.lane.stats.errors), 1);
}

#[test]
fn capacity_is_bounded_across_all_eight_input_slots_without_render_allocations() {
    let at = Instant::now();
    let mut slots: [Option<Arc<Lane>>; SLOTS] = Default::default();
    let mut drivers = Vec::new();
    for (i, slot) in slots.iter_mut().enumerate() {
        let mut cfg = config(None);
        cfg.slot = i;
        cfg.source = i as u16 + 1;
        cfg.local.set_port(40001 + i as u16);
        let lane = Arc::new(Lane::new(cfg, i as u64 + 1, at));
        lane.enabled.store(true, Ordering::Release);
        let mut driver = Driver::new(lane.clone(), Box::new(Fake::default()));
        for n in 0..CAPACITY {
            receive(&mut driver, if n % 2 == 0 { PRESS } else { UP }, at)
        }
        *slot = Some(lane);
        drivers.push(driver);
    }
    let mut link = Link {
        shared: Arc::new(Mutex::new(slots)),
        seen: Default::default(),
        incoming: Vec::with_capacity(CAPACITY),
    };
    let capacity = link.incoming.capacity();
    let mut n = 0;
    link.capture(at, |s| {
        let Signal::Osc(source, bytes) = s else {
            panic!("expected OSC")
        };
        assert_eq!(source as usize, n / CAPACITY + 1);
        assert_eq!(bytes, if n % 2 == 0 { PRESS } else { UP });
        n += 1;
        true
    });
    assert_eq!(n, SLOTS * CAPACITY);
    assert_eq!(link.incoming.capacity(), capacity);
    drop(drivers);
    let mut released = [false; SLOTS];
    link.capture(at, |s| {
        let Signal::Release(id) = s else {
            panic!("expected release")
        };
        released[id as usize - 1] = true;
        true
    });
    assert_eq!(released, [true; SLOTS]);
    link.capture(at, |_| panic!("duplicate releases"));
}

#[test]
fn reversed_echo_of_multiple_sent_states_cannot_trigger_an_action() {
    let now = Instant::now();
    let (mut driver, _, mut link) = setup(None, now);
    for (n, bytes) in [(0, PRESS), (1, UP), (2, UP)] {
        driver
            .send(Packet::osc(bytes).unwrap(), now + n * MS, now + n * MS)
            .unwrap();
    }
    assert_eq!(driver.feedback.len(), 2);
    receive(&mut driver, UP, now + 3 * MS);
    receive(&mut driver, PRESS, now + 4 * MS);
    receive(&mut driver, PRESS, now + 5 * MS);
    link.capture(now + 5 * MS, |_| panic!("reflected command"));
    assert_eq!(read(&driver.lane.stats.echo), 3);
    assert_eq!(read(&driver.lane.stats.received), 0);
    receive(&mut driver, PRESS, now + ECHO);
    assert_eq!(read(&driver.lane.stats.received), 1);
    assert!(driver.feedback.is_empty());
}
