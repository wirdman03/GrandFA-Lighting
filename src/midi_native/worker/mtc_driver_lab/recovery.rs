//! Replay the recorded gate times through the real native FIFO and Playback.
//! No thread, timer, sleep, native endpoint or scheduling policy. Only the
//! worker heartbeat uses host time. It is refreshed on every simulated turn.
use super::*;
use crate::{
    midi_native::{Outbox, CAPACITY},
    mtc_out::Fault,
};

#[derive(Default)]
struct Wire(Option<[u8; 2]>);

impl Sender for Wire {
    fn write(&mut self, _: &[u8]) -> io::Result<()> {
        panic!("unexpected ordinary MIDI message")
    }
    fn write_quarter(&mut self, bytes: &[u8; 2]) -> io::Result<()> {
        assert!(self.0.replace(*bytes).is_none(), "duplicate driver write");
        Ok(())
    }
    fn close(self) -> io::Result<()> {
        assert!(self.0.is_none());
        Ok(())
    }
}

struct Chain {
    epoch: Instant,
    output: Output,
    worker: Playback<Wire>,
    progress: Arc<Progress>,
    stream: Stream,
    peer: TimeInputs,
}

impl Chain {
    fn new() -> Self {
        let (tx, rx) = mpsc::sync_channel(CAPACITY);
        let state = Arc::<State>::default();
        let progress = Arc::new(Progress::new());
        let wake = Pulse {
            thread: thread::current(),
            progress: progress.clone(),
        };
        Self {
            epoch: Instant::now(),
            output: Output::new(state.clone(), Outbox::Native(tx, wake), None),
            worker: Playback {
                port: Wire::default(),
                rx,
                state,
            },
            progress,
            stream: Stream::default(),
            peer: TimeInputs::default(),
        }
    }

    fn enqueue(&self, lease: &MtcLease, q: Quarter, age_ns: u64) -> Result<(), &'static str> {
        let due = self.epoch + Duration::from_micros(q.due_us);
        self.progress.mark();
        lease.admit(due, Duration::from_micros(q.timeout_us), q.bytes, || {
            due + Duration::from_nanos(age_ns)
        })
    }

    fn quiet(&self) {
        assert!(self.worker.port.0.is_none());
        assert!(matches!(
            self.worker.rx.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
        assert!(self.output.mtc_pending().is_none());
    }

    fn deliver(&mut self, q: Quarter, ns: u64, position: Option<u64>) {
        let due = self.epoch + Duration::from_micros(q.due_us);
        let queued = self.worker.rx.try_recv().unwrap();
        assert_eq!(queued.at, due);
        assert_eq!(queued.clock_age, Some(Duration::from_micros(q.timeout_us)));
        self.worker
            .deliver(queued, || due + Duration::from_nanos(ns))
            .unwrap();
        let bytes = self.worker.port.0.take().expect("quarter missing");
        assert_eq!(bytes, q.bytes);
        assert_eq!(self.stream.push(bytes[0]), None);
        let Some(Event::Quarter(data)) = self.stream.push(bytes[1]) else {
            panic!("invalid MIDI quarter");
        };
        let at_ms = (q.due_us * 1_000 + ns) / 1_000_000;
        assert_eq!(self.peer.mtc(&data, at_ms).unwrap(), position);
        if position.is_some() {
            assert_eq!(self.peer.motion(), Motion::Forward);
        }
        self.quiet();
    }
}

fn silent(_: Quarter) -> bool {
    panic!("an expired segment submitted a quarter")
}

#[test]
fn film_24_gate_loss_at_1552_seconds_and_explicit_resume() {
    let mut chain = Chain::new();
    let mut clock = Clock::default();
    let lease = chain.output.mtc_lease().unwrap();
    clock.from_render_sample(Some(Rate::F24), 1, 0, 0).unwrap();
    let mut render = 0;
    let mut groups = 0;
    // At 24 fps one quarter is exactly 31 250 thirds of a microsecond.
    // Position starts at 1 ms. Absolute part 8 is the first available zero.
    for i in 0..=149_049 {
        let due = ((i + 8) * 31_250_u64).div_ceil(3) - 1_000;
        let last = i == 149_049;
        let poll = due + if last { 3_422 } else { 0 };
        while render <= poll {
            let sample = clock.observe(1, 1 + render / 1_000, render).unwrap();
            assert_eq!(sample.drift_us, 0);
            render += 25_000;
        }
        assert_eq!(clock.deadline_us(), Some(due));
        let result = clock.poll(poll, |q| {
            assert_eq!((q.due_us, q.at_us, q.timeout_us), (due, poll, 5_209));
            assert_eq!((q.generation, u64::from(q.part)), (1, i % 8));
            if last {
                assert_eq!((due, q.bytes), (1_552_676_084, [0xf1, 0x11]));
                assert_eq!(
                    chain.enqueue(&lease, q, 5_613_625),
                    Err("impulsion MIDI périmée, future ou délai incorrect")
                );
                false
            } else {
                chain.enqueue(&lease, q, 0).unwrap();
                true
            }
        });
        if last {
            assert_eq!(result, Err(Fault::Output));
        } else {
            let position = (i % 8 == 7).then_some((i + 9) * 31_250 / 3_000);
            groups += u64::from(position.is_some());
            chain.deliver(result.unwrap().unwrap(), 0, position);
        }
    }
    chain.quiet();
    let s = clock.status();
    assert_eq!(
        (s.mode, s.fault, s.deadline_us),
        (Mode::Lost, Some(Fault::Output), None)
    );
    assert_eq!(
        (s.sent, s.losses, s.max_late_us, groups),
        (149_049, 1, 3_422, 18_631)
    );
    assert_eq!(s.latest.unwrap().bytes, [0xf1, 0]);
    assert_eq!(
        chain.output.stats(),
        Stats {
            packets: 149_049,
            bytes: 298_098,
            errors: 1,
            dropped: 1
        }
    );
    assert!(!lease.valid() && lease.retire().is_none());
    assert_eq!(clock.poll(1_552_681_698, silent), Ok(None));
    assert_eq!(clock.status(), s);

    // Continue on the same cable, without resetting the partial receiver.
    // The old deadline for part 2 cannot trigger the newly armed part 0.
    let next = chain.output.mtc_lease().unwrap();
    clock
        .from_render_sample(None, 1_552_683, 1_552_682, 1_552_682_000)
        .unwrap();
    clock.observe(2, 1_552_683, 1_552_682_000).unwrap();
    assert_eq!(clock.deadline_us(), Some(1_552_749_000));
    assert_eq!(clock.poll(1_552_686_500, silent), Ok(None));
    assert!(!clock.fail(1) && !clock.lose_reference(1));
    lease.revoke();
    assert!(next.valid());
    for i in 0..16 {
        let n = 149_064 + i;
        let due = (n * 31_250_u64).div_ceil(3) - 1_000;
        let q = clock
            .poll(due, |q| chain.enqueue(&next, q, 0).is_ok())
            .unwrap()
            .unwrap();
        assert_eq!((q.generation, q.due_us, u64::from(q.part)), (2, due, i % 8));
        if i == 0 {
            assert_eq!(q.bytes, [0xf1, 2]);
        }
        chain.deliver(q, 0, (i % 8 == 7).then_some((n + 1) * 31_250 / 3_000));
    }
    assert_eq!((clock.status().sent, clock.status().losses), (149_065, 1));
    assert_eq!(
        chain.output.stats(),
        Stats {
            packets: 149_065,
            bytes: 298_130,
            errors: 1,
            dropped: 1
        }
    );
    assert!(next.retire().is_none());
    clock.stop();
    assert_eq!(clock.poll(1_553_000_000, silent), Ok(None));
    chain.quiet();
}

#[test]
fn jump_and_driver_expiry_never_splice_or_replay_a_withdrawn_quarter() {
    // Exact thirds of a microsecond, first forbidden age in us, first
    // absolute quarter at/after 60.060 s and the high-hour/rate nibble.
    for (rate, ticks, limit, first, code) in [
        (Rate::F24, 31_250_u64, 5_209, 5_768, 0x70),
        (Rate::F25, 30_000, 5_000, 6_008, 0x72),
        (Rate::Drop2997, 25_025, 4_171, 7_200, 0x74),
        (Rate::F30, 25_000, 4_167, 7_208, 0x76),
    ] {
        let grid = |n: u64| (n * ticks).div_ceil(3);
        let edge = limit * 1_000 - 1;
        for cut in 0..8 {
            let mut chain = Chain::new();
            let mut clock = Clock::default();
            let old = chain.output.mtc_lease().unwrap();
            clock.start(rate, 0, 0).unwrap();
            clock.observe(1, 0, 0).unwrap();
            for i in 0..=cut {
                let q = clock
                    .poll(grid(i), |q| chain.enqueue(&old, q, 0).is_ok())
                    .unwrap()
                    .unwrap();
                assert_eq!((q.generation, q.due_us, q.timeout_us), (1, grid(i), limit));
                if i < cut {
                    chain.deliver(q, 0, None);
                }
            }
            // Part 'cut' has been admitted, but is still in the native FIFO.
            let jump_ms = grid(cut).div_ceil(1_000) + 1;
            assert_eq!(clock.observe(1, 60_060, jump_ms * 1_000), Err(Fault::Jump));
            assert!(old.retire().is_none());
            let resume = jump_ms + 1;
            assert_eq!(clock.poll(resume * 1_000, silent), Ok(None));
            assert_eq!(clock.start(rate, 0, resume * 1_000), Err(Fault::State));

            let segment = chain.output.mtc_lease().unwrap();
            clock
                .from_render_sample(None, 60_060, resume, resume * 1_000)
                .unwrap();
            clock.observe(2, 60_060, resume * 1_000).unwrap();
            let start = |i: u64| resume * 1_000 + grid(first + i) - 60_060_000;
            // The same label 00:01:00:02 at all rates, even drop frame.
            let label = [2, 0x10, 0x20, 0x30, 0x41, 0x50, 0x60, code];
            for i in 0..8 {
                let q = clock
                    .poll(start(i), |q| chain.enqueue(&segment, q, 0).is_ok())
                    .unwrap()
                    .unwrap();
                assert_eq!(
                    (q.generation, q.due_us, q.bytes),
                    (2, start(i), [0xf1, label[i as usize]])
                );
                if i == 0 {
                    // The stale and fresh orders coexist. Cancellation wins
                    // before the age check, including a still-fresh old order.
                    let stale = chain.worker.rx.try_recv().unwrap();
                    assert_eq!(stale.at, chain.epoch + Duration::from_micros(grid(cut)));
                    chain
                        .worker
                        .deliver(stale, || panic!("retired order reached age check"))
                        .unwrap();
                    assert!(chain.worker.port.0.is_none());
                    assert_eq!(chain.output.stats().errors, 0);
                    assert_eq!(chain.output.stats().dropped, 1);
                    assert!(!clock.fail(1) && !clock.lose_reference(1));
                    assert_eq!(clock.observe(1, 0, 0), Err(Fault::Stale));
                    assert!(!old.valid() && segment.valid());
                }
                chain.deliver(q, 0, (i == 7).then_some((first + 8) * ticks / 3_000));
            }

            // Admitted one nanosecond before the limit. The driver must
            // nevertheless refuse the very same packet on the exact edge.
            let q = clock
                .poll(start(8), |q| chain.enqueue(&segment, q, edge).is_ok())
                .unwrap()
                .unwrap();
            assert_eq!((q.part, q.timeout_us, q.due_us), (0, limit, start(8)));
            let pending = chain.worker.rx.try_recv().unwrap();
            let expiry = chain.epoch + Duration::from_micros(start(8) + limit);
            chain.worker.deliver(pending, || expiry).unwrap();
            chain.quiet();
            assert!(!segment.valid() && segment.retire().is_none());
            assert!(clock.fail(2));
            assert_eq!(clock.status().fault, Some(Fault::Output));
            assert_eq!(clock.poll(start(9), silent), Ok(None));

            // An explicit fresh anchor at zero. No automatic recovery, no
            // implicit locate and no decoder reset at either boundary.
            let last = chain.output.mtc_lease().unwrap();
            let at = start(9).div_ceil(1_000);
            clock.from_render_sample(None, 0, at, at * 1_000).unwrap();
            clock.observe(3, 0, at * 1_000).unwrap();
            old.revoke();
            segment.revoke();
            assert!(!clock.fail(2) && last.valid());
            for i in 0..8 {
                let due = at * 1_000 + grid(i);
                let q = clock
                    .poll(due, |q| chain.enqueue(&last, q, edge).is_ok())
                    .unwrap()
                    .unwrap();
                assert_eq!((q.generation, q.due_us, u64::from(q.part)), (3, due, i));
                chain.deliver(q, edge, (i == 7).then_some(8 * ticks / 3_000));
            }
            // Two locally admitted quarters were never sent to the driver.
            let status = clock.status();
            assert_eq!(
                (status.mode, status.losses, status.sent),
                (Mode::Running, 2, cut + 18)
            );
            assert_eq!(
                chain.output.stats(),
                Stats {
                    packets: cut + 16,
                    bytes: (cut + 16) * 2,
                    errors: 1,
                    dropped: 2
                }
            );
            assert!(last.retire().is_none());
            clock.stop();
            chain.quiet();
        }
    }
}
