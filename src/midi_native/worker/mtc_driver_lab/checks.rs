use super::*;
use crate::mtc_out::Fault;

const RATES: [Rate; 4] = [Rate::F24, Rate::F25, Rate::Drop2997, Rate::F30];

// The real worker checks its own clock. Only the enqueue timestamp is
// simulated, so even an immediate wake must reject this expired packet.
#[test]
fn real_worker_rejects_expired_packet_then_rearms() {
    let (ack, done) = mpsc::sync_channel(1);
    let (output, rx) = open(RATES.len(), Some(ack));
    let mut clock = Clock::default();
    for (i, rate) in RATES.into_iter().enumerate() {
        let t = i as u64 * 1_000_000;
        let lease = output.mtc_lease().unwrap();
        clock.start(rate, 0, t).unwrap();
        let due = Instant::now() - Duration::from_millis(15);
        let q = clock
            .poll(t, |q| {
                lease
                    .admit(due, Duration::from_micros(q.timeout_us), q.bytes, || due)
                    .is_ok()
            })
            .unwrap()
            .unwrap();
        done.recv_timeout(LIMIT).unwrap();
        assert_eq!(q.generation, i as u64 + 1);
        assert!(!lease.valid() && lease.retire().is_none());
        assert!(clock.fail(q.generation));
        assert_eq!(clock.status().fault, Some(Fault::Output));
        assert_eq!(clock.poll(t + 80_000, |_| panic!()), Ok(None));
        clock.stop();
        assert!(output.check().is_ok());
    }
    let expected = RATES.len() as u64;
    assert_eq!(
        output.stats(),
        Stats {
            packets: 0,
            bytes: 0,
            dropped: expected,
            errors: expected
        }
    );
    output.close().unwrap();
    let log = rx.recv_timeout(LIMIT).unwrap();
    assert_ne!(log.id, thread::current().id());
    assert_eq!(log.rows.len(), RATES.len());
    for (i, d) in log.rows.iter().enumerate() {
        assert_eq!(d.ticket, i as u64 + 1);
        assert!(d.checked.unwrap() >= d.due + d.limit);
        assert!(d.attempt.is_none());
    }
}

// Inject only Playback's existing age read. No wall-time bound in this test.
#[test]
fn exact_driver_boundary_refusal_and_stale_ticket_are_distinct() {
    let ns = Duration::from_nanos(1);
    for rate in RATES {
        let limit = Duration::from_micros(rate.timeout_us());
        for (age, refuse, called, valid) in [
            (limit - ns, false, true, true),
            (limit, false, false, false),
            (ns, true, true, false),
        ] {
            let (output, _wire) = Output::memory();
            let (port, _rx) = sink(2, None);
            let state = output.queue.state.clone();
            let mut playback = Playback {
                port,
                state,
                rx: mpsc::channel().1,
            };
            playback.port.refuse = refuse;
            let lease = output.mtc_lease().unwrap();
            let ticket = playback.state.lease.load(Ordering::SeqCst);
            let due = Instant::now();
            let packet = || Pending::quarter(due, ticket, limit, [0xf1, 0]);
            deliver(&mut playback, packet(), || due + age).unwrap();
            let record = playback.port.log.rows[0];
            assert_eq!(record.checked, Some(due + age));
            assert_eq!(record.attempt.map(|a| a.refused), called.then_some(refuse));
            assert_eq!(lease.valid(), valid);
            assert_eq!(output.stats().errors, u64::from(!valid));
            assert!(lease.retire().is_none());
            let replacement = output.mtc_lease().unwrap();
            deliver(&mut playback, packet(), || panic!("old order reached gate")).unwrap();
            let old = playback.port.log.rows[1];
            assert!(old.checked.is_none() && old.attempt.is_none());
            assert!(replacement.valid());
            assert_eq!(output.stats().errors, u64::from(!valid));
            assert_eq!(output.stats().packets, u64::from(valid));
        }
    }
}

// The wall-clock test has a strict verdict. Exercise its verifier under
// deterministic timings too, including a late call after a valid last check.
#[test]
fn absolute_switch_and_replay_proof_do_not_depend_on_latest() {
    let epoch = Instant::now();
    let mut clock = Clock::default();
    let us = Duration::from_micros;
    for (i, plan) in SWITCH.into_iter().enumerate() {
        let g = i as u64 + 1;
        let now = plan.start_ms * 1000;
        clock
            .from_render_sample(Some(plan.rate), plan.start_ms, plan.start_ms, now)
            .unwrap();
        clock.observe(g, plan.start_ms, now).unwrap();
        let mut admissions = Vec::new();
        let mut rows = Vec::new();
        for index in 0..plan.target() {
            let t = plan.due(index);
            let due = epoch + us(t);
            let q = clock.poll(t, |_| true).unwrap().unwrap();
            admissions.push(Admission {
                quarter: q,
                checked: Some(due + us(2)),
                error: None,
            });
            rows.push(Delivery {
                ticket: g,
                due,
                limit: us(plan.cutoff()),
                checked: Some(due + us(3)),
                attempt: Some(Attempt {
                    at: due + us(4),
                    bytes: q.bytes,
                    refused: false,
                }),
                done: due + us(5),
            });
        }
        let s = Segment {
            plan,
            ticket: g,
            admissions,
            status: clock.status(),
            off: epoch + us(plan.end_us),
            pending: false,
            skipped: 0,
        };
        if i == 0 {
            assert_eq!(clock.deadline_us(), Some(140_000));
        } else {
            assert_eq!(plan.due(0), 133_334);
            assert_eq!(s.admissions[0].quarter.bytes, [0xf1, 4]);
        }
        assert!(audit(&s, epoch, &rows, false));
        let first = rows[0];
        rows[0].ticket += 1;
        assert!(!audit(&s, epoch, &rows, false));
        rows[0] = first;
        rows[0].attempt.as_mut().unwrap().at = first.due + first.limit;
        rows[0].done = first.due + first.limit;
        assert!(!audit(&s, epoch, &rows, false));
        rows[0] = first;
        rows[0].attempt.as_mut().unwrap().bytes[1] ^= 1;
        assert!(!audit(&s, epoch, &rows, false));
        rows.remove(0);
        assert!(!audit(&s, epoch, &rows, false));
        clock.stop();
    }
}

#[test]
fn independent_grid_matches_the_four_rates_across_a_minute_boundary() {
    for (rate, start, half, count) in [
        (Rate::F24, 82_334, 5_209, 172_793),
        (Rate::F25, 79_000, 5_000, 179_993),
        (Rate::Drop2997, 65_734, 4_171, 215_777),
        (Rate::F30, 65_667, 4_167, 215_993),
    ] {
        let mut p = Plan {
            rate,
            start_ms: 0,
            offset_ms: 1,
            end_us: 1_800_000_000,
        };
        assert_eq!((p.due(0), p.cutoff(), p.target()), (start, half, count));
        p.start_ms = 59_900;
        p.end_us = 60_210_000;
        let mut clock = Clock::default();
        let mut peer = TimeInputs::default();
        clock
            .start(rate, p.start_ms + 1, p.start_ms * 1000)
            .unwrap();
        for i in 0..p.target() {
            let due = p.due(i);
            let q = clock.poll(due, |_| true).unwrap().unwrap();
            assert_eq!(q.due_us, due);
            let position = peer.mtc(&q.bytes, due / 1000).unwrap();
            let expected = (p.first() + i + 1) * p.ticks() / 3000;
            assert_eq!(position, (i % 8 == 7).then_some(expected));
        }
        assert!(clock.deadline_us().unwrap() >= p.end_us);
    }
}

// Exercise both test hooks on a real Playback with an empty live queue.
// The simulated stop occurs at the wait boundary. No sleep or policy.
#[cfg(target_os = "macos")]
#[test]
fn idle_wake_rechecks_failure_and_drains_a_silent_close() {
    struct Silent {
        state: Arc<State>,
        fail: bool,
        checks: usize,
    }
    impl Sender for Silent {
        fn mtc_lab_step(&mut self) -> io::Result<()> {
            self.checks += 1;
            assert!(self.checks <= 2);
            Ok(())
        }
        fn mtc_lab_idle(&mut self, _: Instant) -> Option<Duration> {
            assert_eq!(self.checks, 1);
            self.state.finish();
            if self.fail {
                self.state.fail("arrêt du pilote simulé");
            }
            Some(Duration::ZERO)
        }
        fn write(&mut self, _: &[u8]) -> io::Result<()> {
            panic!("unexpected packet")
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }
    for fail in [false, true] {
        let state = Arc::<State>::default();
        let (_tx, rx) = mpsc::channel();
        let mut driver = Playback {
            port: Silent {
                state: state.clone(),
                fail,
                checks: 0,
            },
            rx,
            state: state.clone(),
        };
        let result = super::super::run(&mut driver, &state, &Progress::new());
        assert!(state.finishing());
        assert_eq!(result.is_err(), fail);
        assert_eq!(driver.port.checks, if fail { 1 } else { 2 });
    }
}
