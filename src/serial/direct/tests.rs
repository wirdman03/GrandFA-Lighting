//! Deterministic serial timing and failures. No system port is enumerated.
use super::*;
use lanterne::session::Session;
use std::collections::VecDeque;

#[derive(Default)]
struct Rig {
    elapsed: Duration,
    breaks: Vec<(bool, Duration)>,
    writes: Vec<Duration>,
    bytes: Vec<u8>,
    block: usize,
    fragment: usize,
    revoke: Option<&'static str>,
    fault: Option<&'static str>,
    stuck: bool,
    restored: usize,
    discarded: usize,
    waits: VecDeque<u32>,
    pause: Option<(mpsc::SyncSender<()>, mpsc::Receiver<()>)>,
}

#[derive(Clone)]
struct Fake {
    start: Instant,
    rig: Arc<Mutex<Rig>>,
    bus: Arc<Shared>,
}

impl Fake {
    fn cancel(&self, point: &str, rig: &Rig) {
        if rig.revoke == Some(point) {
            self.bus.desired.store(0, Release);
        }
    }
}

impl Clock for Fake {
    fn now(&self) -> Instant {
        self.start + self.rig.lock().unwrap().elapsed
    }
    fn sleep(&self, delay: Duration) {
        // Sleep may return early.
        let delta = if delay > Duration::from_micros(10) {
            delay * 3 / 4
        } else {
            delay
        };
        self.rig.lock().unwrap().elapsed += delta;
    }
}

impl Write for Fake {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        let mut r = self.rig.lock().unwrap();
        if let Some((tx, rx)) = r.pause.take() {
            tx.send(()).unwrap();
            rx.recv_timeout(Duration::from_secs(4)).unwrap();
        }
        let elapsed = r.elapsed;
        r.writes.push(elapsed);
        if r.block > 0 {
            r.block -= 1;
            self.cancel("retry", &r);
            return Err(io::ErrorKind::WouldBlock.into());
        }
        match r.fault {
            Some("zero") => return Ok(0),
            Some("disconnect") if !r.bytes.is_empty() => {
                return Err(io::ErrorKind::BrokenPipe.into())
            }
            Some("overrun") => return Ok(bytes.len() + 1),
            _ => {}
        }
        let n = if r.fragment > 0 {
            bytes.len().min(r.fragment)
        } else {
            bytes.len()
        };
        r.bytes.extend_from_slice(&bytes[..n]);
        self.cancel("prefix", &r);
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        panic!("no blocking drain")
    }
}

impl Line for Fake {
    fn verify(&mut self) -> io::Result<()> {
        let r = self.rig.lock().unwrap();
        self.cancel("verify", &r);
        if r.fault == Some("mode") {
            return Err(io::ErrorKind::InvalidData.into());
        }
        Ok(())
    }
    fn queued(&mut self) -> io::Result<u32> {
        let mut r = self.rig.lock().unwrap();
        if r.fault == Some("queue") {
            return Err(io::ErrorKind::NotConnected.into());
        }
        if r.stuck && !r.bytes.is_empty() {
            return Ok(42);
        }
        Ok(r.waits.pop_front().unwrap_or(0))
    }
    fn set_break(&mut self, active: bool) -> io::Result<()> {
        let mut r = self.rig.lock().unwrap();
        let label = if active { "break" } else { "mark" };
        let elapsed = r.elapsed;
        r.breaks.push((active, elapsed));
        self.cancel(label, &r);
        if r.fault == Some(label) {
            return Err(io::ErrorKind::NotConnected.into());
        }
        Ok(())
    }
    fn discard(&mut self) -> io::Result<()> {
        self.rig.lock().unwrap().discarded += 1;
        Ok(())
    }
    fn restore(&mut self) -> io::Result<()> {
        let mut r = self.rig.lock().unwrap();
        r.restored += 1;
        if r.fault == Some("restore") {
            return Err(io::ErrorKind::NotConnected.into());
        }
        Ok(())
    }
}

fn frame(now: Instant, epoch: u64) -> Frame {
    Frame {
        at: now,
        epoch,
        slots: std::array::from_fn(|i| (i % 256) as u8),
    }
}

fn trial(rig: Rig) -> (Driver<Fake>, Fake, Frame) {
    let bus = Arc::new(Shared::default());
    bus.desired.store(7, Release);
    bus.active.store(7, Release);
    let fake = Fake {
        start: Instant::now(),
        rig: Arc::new(Mutex::new(rig)),
        bus: bus.clone(),
    };
    let worker = Driver::new(bus, Box::new(fake.clone()), fake.clone());
    let packet = frame(fake.start, 7);
    (worker, fake, packet)
}

#[test]
fn all_fragment_lengths_preserve_every_slot_and_delays() {
    for fragment in 1..=513 {
        let (mut driver, fake, packet) = trial(Rig {
            fragment,
            block: 2,
            waits: VecDeque::from([0, 511, 256, 0]),
            ..Rig::default()
        });
        let expected = [&[0][..], &packet.slots[..]].concat();
        driver.transmit(packet).unwrap();
        assert_eq!(driver.next, fake.start + PERIOD);
        let r = fake.rig.lock().unwrap();
        assert_eq!(r.breaks, [(true, Duration::ZERO), (false, BREAK)]);
        assert_eq!(r.bytes, expected);
        assert_eq!(r.writes[0], BREAK + MARK);
        assert_eq!(r.elapsed, BREAK + MARK + RETRY * 4 + ON_WIRE);
        assert_eq!(fake.bus.sent.load(Relaxed), 1);
        assert_eq!(fake.bus.blocked.load(Relaxed), 2);
        assert_eq!(fake.bus.dropped.load(Relaxed), 0);
    }
}

#[test]
fn never_replay_an_old_snapshot_or_make_up_a_missed_deadline() {
    let (mut driver, fake, packet) = trial(Rig::default());
    let mut stale = frame(fake.start, 6);
    driver.transmit(stale).unwrap();
    fake.sleep(LIMIT * 2);
    driver.transmit(packet).unwrap();
    assert_eq!(fake.bus.dropped.load(Relaxed), 2);
    assert!(fake.rig.lock().unwrap().breaks.is_empty());
    let t = fake.now();
    stale = frame(t, 7);
    driver.transmit(stale).unwrap();
    assert_eq!(driver.next, t + PERIOD);
    assert_eq!(fake.bus.sent.load(Relaxed), 1);
}

#[test]
fn off_at_each_boundary_cancels_before_payload_or_finishes_the_in_flight_image() {
    for revoke in ["verify", "break", "mark", "retry", "prefix"] {
        let (mut driver, fake, packet) = trial(Rig {
            fragment: 5,
            block: 1,
            revoke: Some(revoke),
            ..Rig::default()
        });
        driver.transmit(packet).unwrap();
        let r = fake.rig.lock().unwrap();
        assert_eq!(r.breaks.len(), if revoke == "verify" { 0 } else { 2 });
        assert_eq!(r.bytes.len(), if revoke == "prefix" { 513 } else { 0 });
        assert_eq!(fake.bus.sent.load(Relaxed), u64::from(revoke == "prefix"));
        assert_eq!(
            fake.bus.dropped.load(Relaxed),
            u64::from(revoke != "prefix")
        );
    }
}

#[test]
fn invalid_profile_break_and_queue_errors_do_not_start_an_image() {
    for fault in ["mode", "break", "mark", "queue"] {
        let (mut driver, fake, packet) = trial(Rig {
            fault: Some(fault),
            ..Rig::default()
        });
        assert_eq!(driver.transmit(packet), Err(DRIVER));
        let r = fake.rig.lock().unwrap();
        assert!(r.writes.is_empty());
        if matches!(fault, "break" | "mark") {
            assert!(!r.breaks.last().unwrap().0);
        }
    }
    let (mut driver, fake, packet) = trial(Rig {
        waits: VecDeque::from([9]),
        ..Rig::default()
    });
    assert_eq!(driver.transmit(packet), Err(STALL));
    assert!(fake.rig.lock().unwrap().breaks.is_empty());
}

#[test]
fn bounded_write_and_drain_errors_have_separate_counts() {
    for fault in ["zero", "disconnect", "overrun", "stalled", "drain"] {
        let (mut driver, fake, packet) = trial(Rig {
            fragment: 4,
            block: if fault == "stalled" { 2000 } else { 0 },
            stuck: fault == "drain",
            fault: Some(fault),
            ..Rig::default()
        });
        let limit = matches!(fault, "stalled" | "drain");
        assert_eq!(
            driver.transmit(packet),
            Err(if limit { STALL } else { WRITE })
        );
        assert_eq!(fake.bus.sent.load(Relaxed), u64::from(fault == "drain"));
        assert!(fake.rig.lock().unwrap().elapsed < LIMIT + RETRY);
    }
}

fn detached(rig: Rig) -> Fake {
    Fake {
        start: Instant::now(),
        rig: Arc::new(Mutex::new(rig)),
        bus: Arc::default(),
    }
}

fn show() -> Session {
    let mut show = Session::default();
    show.execute("PATCH 1 1 1 DIM16", 0).unwrap();
    show
}

fn ask(port: &mut Output, show: &Session, command: &str) -> mpsc::Receiver<Reply> {
    let (tx, rx) = mpsc::sync_channel(1);
    port.dispatch(&show.engine, command, move |r| tx.send(r).unwrap());
    rx
}
fn result(rx: mpsc::Receiver<Reply>) -> Reply {
    rx.recv_timeout(Duration::from_secs(4)).unwrap()
}

#[test]
fn delayed_writes_never_hold_render_and_off_is_a_real_barrier() {
    let show = show();
    let (inside, wait_write) = mpsc::sync_channel(1);
    let (finish, resume) = mpsc::sync_channel(1);
    let line = detached(Rig {
        pause: Some((inside, resume)),
        ..Rig::default()
    });
    let mut port = Output::start(Box::new(line.clone()), false).unwrap();
    assert!(result(ask(&mut port, &show, "USB ARM RAW 1"))
        .unwrap()
        .contains("armed=true"));
    port.submit(&BTreeMap::from([(1, [1; 512])]));
    wait_write.recv_timeout(Duration::from_secs(4)).unwrap();
    for slot in 2..=255 {
        port.submit(&BTreeMap::from([(1, [slot; 512])]));
    }
    let stopped = ask(&mut port, &show, "USB OFF");
    assert!(matches!(stopped.try_recv(), Err(mpsc::TryRecvError::Empty)));
    assert!(result(ask(&mut port, &show, "USB STATUS"))
        .unwrap()
        .contains("armed=false"));
    finish.send(()).unwrap();
    let status = result(stopped).unwrap();
    assert!(status.contains("fault=- sent=1 dropped=254 "), "{status}");
    assert!(result(ask(&mut port, &show, "USB SAMPLE")).is_err());
    port.close().unwrap();
    let r = line.rig.lock().unwrap();
    assert_eq!(r.restored, 1);
    assert_eq!(r.discarded, 0);
    assert_eq!(r.bytes, [&[0][..], &[1; 512][..]].concat());
}

#[test]
fn failure_during_output_requires_a_new_port_and_never_replays_a_prefix() {
    let show = show();
    let line = detached(Rig {
        fragment: 16,
        fault: Some("disconnect"),
        ..Rig::default()
    });
    let mut port = Output::start(Box::new(line.clone()), false).unwrap();
    result(ask(&mut port, &show, "USB ARM RAW 1")).unwrap();
    port.submit(&BTreeMap::from([(1, [211; 512])]));
    let deadline = Instant::now() + Duration::from_secs(3);
    while port.shared.fault.load(Acquire) == 0 {
        assert!(Instant::now() < deadline);
        thread::sleep(RETRY);
    }
    let status = result(ask(&mut port, &show, "USB OFF")).unwrap();
    assert!(status.contains("armed=false source=0 universe=0 fault=WRITE sent=0"));
    assert!(result(ask(&mut port, &show, "USB ARM RAW 1")).is_err());
    port.submit(&BTreeMap::from([(1, [88; 512])]));
    port.close().unwrap();
    let r = line.rig.lock().unwrap();
    assert_eq!(r.discarded, 1);
    assert_eq!(r.bytes.len(), 16);
    assert_eq!(r.restored, 1);
}

#[test]
fn explicit_close_reports_failed_restoration_once() {
    let line = detached(Rig {
        fault: Some("restore"),
        ..Rig::default()
    });
    let mut port = Output::start(Box::new(line.clone()), false).unwrap();
    assert!(port.close().is_err());
    drop(port);
    assert_eq!(line.rig.lock().unwrap().restored, 1);
}

#[test]
fn a_busy_inbox_cannot_block_render_or_keep_a_snapshot_after_route_loss() {
    let show = show();
    let mut port = Output::start(Box::<Loop>::default(), true).unwrap();
    for invalid in [
        "USB ARM OUT 1",
        "USB ARM RAW 2",
        "USB ARM RAW 0",
        "USB ARM IN 7 1",
        "USB ARM RAW 1 2",
        "USB ARM RAW 65535",
        "USB SAMPLE",
    ] {
        assert!(result(ask(&mut port, &show, invalid)).is_err(), "{invalid}");
    }
    result(ask(&mut port, &show, "USB ARM RAW 1")).unwrap();
    let shared = port.shared.clone();
    let busy = shared.latest.lock().unwrap();
    port.submit(&BTreeMap::from([(1, [33; 512])]));
    assert_eq!(shared.dropped.load(Relaxed), 1);
    port.submit(&BTreeMap::new());
    assert!(!shared.enabled(1));
    drop(busy);
    let status = result(ask(&mut port, &show, "USB OFF")).unwrap();
    assert!(status.contains("sent=0 dropped=1"));
    assert!(result(ask(&mut port, &show, "USB SAMPLE")).is_err());
}
