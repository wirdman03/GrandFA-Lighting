//! The channel can carry only one hint. It must never carry a quarter,
//! a generation, or an old deadline. Always poll the current transport.
use super::*;
use crate::cadence::Pacer;

struct Rig {
    c: Control,
    wire: Receiver<Vec<u8>>,
    pacer: Pacer,
    hints: Receiver<()>,
}

fn start(rate: Rate, opening: u64, segment: u64) -> String {
    format!(
        "MTCOUT START 24 7 {opening} 6D6F636B2D6F75742D37 {} {segment} 2",
        rate.name()
    )
}

impl Rig {
    fn new(rate: Rate) -> Self {
        let (mut c, wire) = setup();
        let order = start(rate, 1, 0);
        let mut inbox = None;
        let ready = c
            .preflight(&order, 2, play(0, 0), |controller| {
                let shared = controller.shared.clone();
                let (worker, pacer, hints) = Worker::stepped(move || {
                    let mut state = shared.lock().unwrap();
                    assert!(state.starting.is_some() && state.route.is_none());
                    assert_eq!(state.poll(), None);
                    assert_eq!(state.clock.mode(), Mode::Off);
                });
                controller.worker = Some(Timer::Worker(worker));
                inbox = Some((pacer, hints));
                Ok(())
            })
            .unwrap();
        let (pacer, hints) = inbox.unwrap();
        assert!(!c.cold_mtc_start(&order));
        assert_eq!(hints.try_recv(), Err(mpsc::TryRecvError::Empty));
        let sample = ready.refresh(|_| Ok(play(6, 6))).unwrap();
        c.mtc_command(&order, 2, sample).unwrap();
        Self {
            c,
            wire,
            pacer,
            hints,
        }
    }

    fn ticket(&self) -> MtcLease {
        self.c
            .mtc
            .lock()
            .route
            .as_ref()
            .unwrap()
            .lease
            .clone()
            .unwrap()
    }

    fn one_hint(&mut self) {
        // A queued hint must take the channel fast path, without arming
        // the native wait. This deadline is only a guard on a broken test.
        assert_eq!(
            self.pacer
                .wait(&self.hints, Instant::now() + Duration::from_millis(25)),
            Ok(())
        );
        // 0 is the native fast path, 6 the channel-only fallback.
        assert!(matches!(self.pacer.last_wake().0, 0 | 6));
        self.empty();
    }

    fn empty(&self) {
        assert_eq!(self.hints.try_recv(), Err(mpsc::TryRecvError::Empty));
    }

    fn off(&self) {
        self.c.take_mtc_stop("MTCOUT OFF 9 1").unwrap().unwrap();
    }

    // Supply the admission timestamp to the actual transport so the pure
    // matrix cannot depend on how long the editor thread took to run.
    fn arm_at_cut(&self, rate: Rate) {
        self.c.mtc.lock().epoch = Some(Instant::now() - Duration::from_millis(131));
        let sample = play(131, 131);
        assert_eq!(
            self.c.check_mtc_start(sample, 7, 1, 1, Some(rate)).unwrap(),
            Mode::Off
        );
        let lease = self.c.target(7, 1).unwrap().1.mtc_lease().unwrap();
        self.c
            .mtc
            .lock()
            .begin(
                Some(rate),
                sample,
                131_000,
                Route {
                    port: 7,
                    generation: 1,
                    lease: Some(lease),
                },
            )
            .unwrap();
        self.c.mtc.capture("START", sample);
    }

    // Capture the proposal at the actual lease boundary without pretending
    // to have measured the wall-clock admission. The wire test below does that.
    fn step(&self, at: u64) -> (Option<Quarter>, Option<u64>) {
        let mut state = self.c.mtc.lock();
        state.update();
        let mut offered = None;
        state.poll_at(at, |ticket, q| {
            assert!(ticket.valid() && q.due_us <= at && at - q.due_us < q.timeout_us);
            assert!(offered.replace(q).is_none());
            (ticket.valid(), 0)
        });
        (offered, state.next_wake_us(at))
    }

    fn old_sleep(&mut self) -> u64 {
        self.one_hint();
        loop {
            let due = self.c.mtc.lock().clock.deadline_us().unwrap();
            if due >= 131_000 {
                return due;
            }
            assert_eq!(self.step(due).0.unwrap().generation, 1);
        }
    }
}

#[test]
fn a_single_channel_hint_replaces_the_old_wait_on_every_rate_pair() {
    let grids = [
        (Rate::F24, 135_417, 166_667),
        (Rate::F25, 140_000, 160_000),
        (Rate::Drop2997, 133_467, 133_467),
        (Rate::F30, 133_334, 133_334),
    ];
    for (old, previous, _) in grids {
        for (new, _, first) in grids {
            let mut rig = Rig::new(old);
            let retired = rig.ticket();
            assert_eq!(rig.old_sleep(), previous);
            rig.off();
            rig.arm_at_cut(new);
            let active = rig.ticket();
            assert!(!retired.valid() && active.valid());
            rig.one_hint(); // both OFF and START were published
            let mut at = 131_000;
            let mut stale = Some(previous);
            let mut wakes = 0;
            loop {
                wakes += 1;
                assert!(
                    wakes <= 7,
                    "at most 5 initial waits plus kick and stale wake"
                );
                let (quarter, wait) = rig.step(at);
                if let Some(q) = quarter {
                    assert_eq!(
                        (at, q.due_us, q.generation, q.part, q.rate),
                        (first, first, 2, 0, new)
                    );
                    assert_eq!(q.bytes, [0xf1, 4]);
                    break;
                }
                let planned = wait.unwrap();
                assert!(at < planned && planned <= first);
                if old == Rate::F25 && matches!(new, Rate::Drop2997 | Rate::F30) {
                    assert_eq!(planned, first);
                    assert!(planned < previous);
                }
                at = if stale.is_some_and(|d| d < planned) {
                    stale.take().unwrap()
                } else {
                    planned
                };
            }
            if let Some(at) = stale {
                assert!(rig.step(at).0.is_none());
            }
            assert!(active.valid());
            assert_eq!(rig.c.mtc.lock().clock.status().sent, 1);
            assert_eq!(rig.wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        }
    }
}

#[test]
fn off_before_the_first_pickup_and_port_replacement_leave_no_authority() {
    let mut rig = Rig::new(Rate::F25);
    let retired = rig.ticket();
    rig.off(); // START has not been picked up
    rig.c.stop_mtc();
    rig.one_hint();
    assert_eq!(rig.step(80_000), (None, None));
    assert!(!retired.valid());
    assert!(retired
        .quarter(Instant::now(), Duration::from_millis(5), [0xf1, 0])
        .is_err());
    rig.c.command("MIDI OFF OUT 7 1").unwrap();
    assert_eq!(rig.wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
    let (opening, wire) = rig.c.memory_output(7).unwrap();
    assert_eq!(opening, 2);
    let sample = play(131, 131);
    rig.c.mtc.lock().epoch = Some(Instant::now() - Duration::from_millis(131));
    assert!(rig
        .c
        .mtc_command(&start(Rate::F30, 1, 1), 2, sample)
        .is_err());
    assert!(rig.c.mtc_command("MTCOUT RESUME 2 1 2", 2, sample).is_err());
    rig.empty();
    rig.c
        .mtc_command(&start(Rate::F30, 2, 1), 2, sample)
        .unwrap();
    rig.one_hint();
    retired.revoke();
    assert!(rig.ticket().valid());
    assert!(rig.c.take_mtc_stop("MTCOUT OFF 10 1").is_err());
    assert_eq!(rig.c.mtc.lock().clock.deadline_us(), Some(133_334));
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn a_lost_port_needs_an_explicit_resume_and_a_fresh_hint() {
    let mut rig = Rig::new(Rate::F25);
    let lost = rig.ticket();
    lost.revoke();
    rig.one_hint();
    assert_eq!(rig.step(80_000), (None, None));
    assert_eq!(rig.c.mtc.lock().clock.status().fault, Some(Fault::Output));
    let sample = play(141, 141);
    rig.c.mtc.lock().epoch = Some(Instant::now() - Duration::from_millis(141));
    for cmd in ["MTCOUT STATUS 1", "MTCOUT DIAG 2"] {
        assert!(rig
            .c
            .mtc_command(cmd, 2, sample)
            .unwrap()
            .contains("state=LOST"));
    }
    assert!(rig.c.mtc_command("MTCOUT RESUME 3 0 2", 2, sample).is_err());
    rig.empty();
    rig.c.mtc_command("MTCOUT RESUME 4 1 2", 2, sample).unwrap();
    rig.one_hint();
    assert!(!lost.valid() && rig.ticket().valid());
    let state = rig.c.mtc.lock();
    assert_eq!(state.clock.generation(), 2);
    assert_eq!(state.clock.deadline_us(), Some(160_000));
    assert_eq!(state.clock.status().losses, 1);
    assert_eq!(rig.wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn a_dequeued_stop_racing_a_restart_cannot_defer_or_duplicate_part_zero() {
    for (rate, first, limit) in [(Rate::Drop2997, 133_467, 4171), (Rate::F30, 133_334, 4167)] {
        for late in [false, true] {
            let mut rig = Rig::new(Rate::F25);
            assert_eq!(rig.old_sleep(), 140_000);
            rig.off();
            rig.one_hint(); // OFF consumed, but the worker has not taken the lock yet
            rig.arm_at_cut(rate);
            let current = rig.ticket();
            // A stale timeout before pickup must leave the restart hint queued.
            assert_eq!(
                rig.pacer.wait(&rig.hints, Instant::now()),
                Err(mpsc::RecvTimeoutError::Timeout)
            );
            assert_eq!(rig.step(131_000), (None, Some(first)));
            rig.one_hint(); // the restart still has its own notification
            assert_eq!(rig.step(131_000), (None, Some(first)));
            let at = first + limit - u64::from(!late);
            let (offered, next) = rig.step(at);
            if late {
                assert_eq!((offered, next), (None, None));
                assert_eq!(rig.c.mtc.lock().clock.status().fault, Some(Fault::Late));
                assert!(!current.valid());
            } else {
                let q = offered.unwrap();
                assert_eq!(
                    (q.generation, q.part, q.due_us, q.timeout_us),
                    (2, 0, first, limit)
                );
                assert!(next.unwrap() > 140_000 && current.valid());
            }
            assert!(rig.step(140_000).0.is_none());
            assert_eq!(rig.c.mtc.lock().clock.status().sent, u64::from(!late));
        }
    }
}

// Only advance the observed instant of the worker turn. Transport::poll,
// queue admission and the second age check all use the real Instant clock.
// This optional test can fail if preempted for a half-quarter.
fn wire_poll(rig: &Rig, us: u64) -> Option<u64> {
    let mut t = rig.c.mtc.lock();
    let epoch = Instant::now() - Duration::from_micros(us);
    t.epoch = Some(epoch);
    t.poll()
        .map(|time| time.duration_since(epoch).as_micros() as u64)
}

#[test]
#[ignore = "real memory-port age checks on scripted MTC worker turns"]
fn controller_to_memory_wire_uses_only_the_rearmed_clock() {
    for (rate, first, next, third, resumed) in [
        (Rate::Drop2997, 133_467, 141_809, 150_150, 200_200),
        (Rate::F30, 133_334, 141_667, 150_000, 200_000),
    ] {
        let mut rig = Rig::new(Rate::F25);
        let old = rig.ticket();
        rig.one_hint();
        for (i, data) in [2, 0x10, 0x20, 0x30, 0x40, 0x50].into_iter().enumerate() {
            let at = 80_000 + i as u64 * 10_000;
            assert_eq!(wire_poll(&rig, at), Some(at + 10_000));
            assert_eq!(rig.wire.try_recv().unwrap(), [0xf1, data]);
        }
        rig.off();
        assert!(!old.valid());
        let epoch = Instant::now() - Duration::from_millis(131);
        rig.c.mtc.lock().epoch = Some(epoch);
        rig.c
            .mtc_command(&start(rate, 1, 1), 2, play(131, 131))
            .unwrap();
        rig.one_hint();
        assert_eq!(
            rig.c.mtc.lock().poll(),
            Some(epoch + Duration::from_micros(first))
        );
        let second = rig.ticket();
        assert_eq!(rig.wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        assert_eq!(wire_poll(&rig, first), Some(next));
        assert_eq!(rig.wire.try_recv().unwrap(), [0xf1, 4]);
        assert_eq!(wire_poll(&rig, 140_000), Some(next));
        assert_eq!(rig.wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        assert_eq!(wire_poll(&rig, next), Some(third));
        assert_eq!(rig.wire.try_recv().unwrap(), [0xf1, 0x10]);
        assert_eq!(wire_poll(&rig, third + rate.timeout_us()), None);
        let lost = rig.c.mtc.lock().clock.status();
        assert_eq!((lost.generation, lost.rate, lost.sent), (2, Some(rate), 2));
        assert_eq!(lost.fault, Some(Fault::Late));
        assert!(lost.max_late_us >= rate.timeout_us());
        assert!(!second.valid());
        assert_eq!(rig.wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        rig.c.mtc.lock().epoch = Some(Instant::now() - Duration::from_millis(156));
        rig.c
            .mtc_command("MTCOUT RESUME 33 2 2", 2, play(156, 156))
            .unwrap();
        rig.one_hint();
        second.revoke();
        assert!(wire_poll(&rig, resumed).is_some());
        assert_eq!(rig.wire.try_recv().unwrap(), [0xf1, 6]);
        assert_eq!(rig.c.mtc.lock().clock.generation(), 3);
        rig.c.take_mtc_stop("MTCOUT OFF 34 3").unwrap().unwrap();
        rig.one_hint();
        assert_eq!(wire_poll(&rig, 250_000), None);
        assert_eq!(rig.wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        let stats = rig.c.target(7, 1).unwrap().1.stats();
        assert_eq!(
            (stats.packets, stats.bytes, stats.errors, stats.dropped),
            (9, 18, 0, 0)
        );
        eprintln!(
            "MTC REARM rate={} old=140000 first={first} next={next} cutoff={} late_us={} resumed={resumed} packets={} bytes={}",
            rate.name(), rate.timeout_us(), lost.max_late_us, stats.packets, stats.bytes
        );
    }
}
