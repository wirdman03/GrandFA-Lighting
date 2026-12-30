//! Three long runs on a single virtual output. Keep the receiver, timer,
//! timeline and time origin alive across stops, stale commands and a jump.
use super::*;
use crate::midi_hub::mtc::phase::{self, Edge, Trace};
use crate::midi_hub::Listener;

#[cfg(all(test, feature = "mtc-lab", target_os = "macos"))]
#[path = "mtc_task.rs"]
mod task;

const HIGH: u64 = 3_599_701; // cross one hour
const LOW: u64 = 59_701; // cross a drop-frame minute
const GAP: u64 = 175_000;

fn leg_seconds(raw: &str) -> Option<u64> {
    let total = duration(raw)?;
    (total >= 30 && total % 3 == 0).then_some(total / 3)
}

#[derive(Clone, Copy)]
struct Leg {
    grid: Grid,
    position: u64,
    origin: u64,
    first: u64,
    target: u64,
}

impl Leg {
    // Count in thirds of a microsecond, independently of the sender.
    // End a partial pair after parts 2 and 6, then a complete pair. Each
    // interval must cover at least the requested time, including rounding.
    fn new(grid: Grid, position: u64, ms: u64, seconds: u64, remainder: u64) -> Self {
        let first = (position * 3000).div_ceil(8 * grid.ticks) * 8;
        let bound = ((position + seconds * 1000) * 3000).div_ceil(grid.ticks);
        let target = (bound + 1 - first - remainder).div_ceil(8) * 8 + remainder;
        Self {
            grid,
            position,
            origin: ms * 1000,
            first,
            target,
        }
    }

    fn due(self, i: u64) -> u64 {
        self.origin + ((self.first + i) * self.grid.ticks - self.position * 3000).div_ceil(3)
    }

    fn stop(self) -> u64 {
        self.due(self.target - 1) + self.grid.cutoff()
    }

    // The admitted counter is local to this run, including after RESUME.
    // Reconstruct the failed part from the independent grid of this leg.
    fn failure(self, epoch: Instant, fault: Fault, timing: Timing) -> String {
        guard_at(
            epoch,
            self.due(timing.admitted),
            self.grid.cutoff(),
            fault,
            timing,
        )
    }

    fn decoded(self, i: u64) -> Option<u64> {
        (i % 8 == 7).then_some((self.first + i + 1) * self.grid.ticks / 3000)
    }
}

// Mechanical clock for the byte oracle. Advance one label at a time,
// skipping 00 and 01 every drop-frame minute except each tenth one.
#[derive(Default)]
struct Dial([u8; 4]);

impl Dial {
    fn advance(&mut self, code: u8) {
        let [h, m, s, f] = &mut self.0;
        *f += 1;
        if *f == [24, 25, 30, 30][usize::from(code)] {
            *f = 0;
            *s += 1;
            if *s == 60 {
                *s = 0;
                *m += 1;
                if *m == 60 {
                    *m = 0;
                    *h = (*h + 1) % 24;
                }
                if code == 2 && *m % 10 != 0 {
                    *f = 2;
                }
            }
        }
    }

    fn from_leg(leg: Leg) -> Self {
        let mut dial = Self::default();
        for _ in 0..leg.first / 4 {
            dial.advance(leg.grid.code);
        }
        dial
    }

    fn next(&mut self, code: u8, part: u8) -> [u8; 2] {
        let [h, m, s, f] = self.0;
        let field = [f, s, m, h + code * 32][usize::from(part / 2)];
        let data = (part << 4) | ((field >> (4 * (part % 2))) & 15);
        if part == 7 {
            self.advance(code);
            self.advance(code);
        }
        [0xf1, data]
    }
}

#[test]
fn distinct_anchors_and_unfinished_pairs_for_all_rates() {
    for raw in ["29", "31", "3601", "03.0", "30 ", ""] {
        assert!(leg_seconds(raw).is_none());
    }
    assert_eq!(leg_seconds("30"), Some(10));
    assert_eq!(leg_seconds("1800"), Some(600));
    assert_eq!(leg_seconds("3600"), Some(1200));
    for rate in [Rate::F24, Rate::F25, Rate::Drop2997, Rate::F30] {
        let grid = Grid::new(rate);
        for (start, left) in [(1, 3), (HIGH, 7), (LOW, 0)] {
            for duration in [10, 600, 1200] {
                let leg = Leg::new(grid, start, 523, duration, left);
                assert_eq!(leg.first % 8, 0);
                assert_eq!(leg.target % 8, left);
                assert!(leg.due(0) >= leg.origin);
                assert!(leg.first == 0 || (leg.first - 8) * grid.ticks < start * 3000);
                let end = leg.origin + duration * 1_000_000;
                assert!((end..end + 84_000).contains(&leg.due(leg.target - 1)));
                assert!(leg.due(leg.target - 1) < leg.stop() && leg.stop() < leg.due(leg.target));
                for i in 0..8 {
                    assert_eq!(leg.decoded(i).is_some(), i == 7);
                    if start == 1 {
                        assert_eq!(leg.due(i), leg.origin + grid.due(i));
                        if i == 7 {
                            assert_eq!(leg.decoded(i), Some(grid.position(i)));
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn oracle_checks_the_whole_drop_minute_and_whole_hour_on_the_wire() {
    let mut dial = Dial([0, 0, 59, 28]);
    let mut group = || (0..8).map(|i| dial.next(2, i)[1]).collect::<Vec<_>>();
    assert_eq!(group(), [12, 17, 0x2b, 0x33, 0x40, 0x50, 0x60, 0x74]);
    assert_eq!(group(), [2, 16, 0x20, 0x30, 0x41, 0x50, 0x60, 0x74]);
    let mut dial = Dial([0, 59, 59, 28]);
    for i in 0..8 {
        dial.next(2, i);
    }
    assert_eq!(dial.0, [1, 0, 0, 0]);
}

struct Rig {
    control: Control,
    listener: Listener,
    engine: Engine,
    rx: Receiver<Delivery>,
    wire: Stream,
    decoder: TimeInputs,
    epoch: Instant,
    rate: Rate,
    cap: u64,
    #[cfg(target_os = "macos")]
    observer: Option<crate::cadence::mach_lab::Trial>,
}

// No printing, scheduling changes or spare quarter in the cut window.
// The observer records the time it actually entered each phase, even if
// another process prevented it from running at the requested instant.
#[derive(Default, Debug)]
struct Cut {
    target_us: u64,
    deadline_us: u64,
    begin_us: u64,
    command_us: u64,
    end_us: u64,
    #[cfg(target_os = "macos")]
    cpu_ns: u64,
}

#[derive(Default, Debug)]
struct Witness {
    cut: Cut,
    generation: u64,
    previous: u64,
    read: u64,
    groups: u64,
    samples: u64,
    admission_us: u64,
    arrival_us: u64,
    seen_us: u64,
    start_ms: u64,
    stop_us: u64,
    quiet_us: u64,
    #[cfg(target_os = "macos")]
    task: Option<task::Window>,
}

impl Witness {
    fn report_phase(&self, phase: &Trace) -> bool {
        let c = &self.cut;
        phase.report(format_args!(
            " target_us={} deadline_us={} wake_us={} begin_us={} command_us={} end_us={}",
            c.target_us, c.deadline_us, self.stop_us, c.begin_us, c.command_us, c.end_us
        ));
        #[cfg(target_os = "macos")]
        if let Some(probe) = &self.task {
            let stage = if self.stop_us >= c.deadline_us {
                "wake"
            } else if c.end_us >= c.deadline_us {
                "late"
            } else {
                "verified"
            };
            return probe.report(
                self.generation,
                c.target_us,
                c.end_us.max(self.stop_us),
                stage,
            );
        }
        true
    }

    fn check(&self, status: Status, rate: Rate) {
        assert_eq!(status.mode, Mode::Running, "{status:?} {self:?}");
        assert_eq!(status.generation, self.generation);
        assert_eq!(status.rate, Some(rate));
        assert_eq!(status.fault, None);
        assert_eq!(status.losses, u64::from(self.generation == 3));
        assert_eq!(status.observed.unwrap().drift_us, 0);
    }
}

impl Rig {
    fn now(&self) -> u64 {
        elapsed(self.epoch)
    }

    fn check(&mut self) {
        #[cfg(target_os = "macos")]
        if self.observer.as_mut().is_some_and(|guard| !guard.check()) {
            self.control.stop_mtc();
            panic!("observer budget expired");
        }
    }

    fn status(&self) -> Status {
        self.control.mtc.lock().clock.status()
    }

    fn frame(&mut self, now: u64) -> Sample {
        let ms = now / 1000;
        self.engine
            .drive_with(ms, |_, _, _, _| unreachable!("no cues"));
        self.listener.observe_mtc(&self.engine, ms);
        Sample::read(&self.engine, ms)
    }

    fn check_output(&self, total: u64) {
        let device = self.control.targets[&7].device.as_ref().unwrap();
        assert!(!device.mtc_leased());
        assert_eq!(
            device.stats(),
            Stats {
                packets: total,
                bytes: total * 2,
                dropped: 0,
                errors: 0
            }
        );
    }

    fn check_active(&self, leg: Leg, hit: &Witness, status: Status) {
        if let Some(fault) = status.fault {
            if status.generation == hit.generation {
                // Only on failure. Read after poll() has stored the submission
                // result, which is later than retire(). Never format under lock.
                let t = self.control.mtc.lock().timing;
                eprintln!(
                    "REARM generation={} {}",
                    hit.generation,
                    leg.failure(self.epoch, fault, t)
                );
            }
        }
        hit.check(status, self.rate);
    }

    fn message(&mut self, leg: Leg, dial: &mut Dial, hit: &mut Witness, delivery: Delivery) {
        let seen = self.now();
        let at = delivery
            .at
            .checked_duration_since(self.epoch)
            .unwrap()
            .as_micros() as u64;
        let status = self.status();
        self.check_active(leg, hit, status);
        let i = hit.read;
        assert!(i < leg.target, "extra delivery {i}");
        assert_eq!(
            status.sent,
            hit.previous + i + 1,
            "one admission per delivery at {i}"
        );
        let q = status.latest.unwrap();
        let part = (i % 8) as u8;
        let due = leg.due(i);
        let cutoff = leg.grid.cutoff();
        assert_eq!(q.generation, hit.generation);
        assert_eq!(q.due_us, due);
        assert_eq!(q.timeout_us, cutoff);
        assert_eq!(q.part, part);
        assert_eq!(q.bytes, delivery.bytes);
        assert_eq!(delivery.bytes, dial.next(leg.grid.code, part));
        assert!(
            due <= q.at_us && q.at_us <= at && at <= seen && seen < due + cutoff,
            "deadline {i} due={due} admission={} arrival={at} seen={seen} cutoff={cutoff}",
            q.at_us
        );
        hit.admission_us = hit.admission_us.max(q.at_us - due);
        hit.arrival_us = hit.arrival_us.max(at - due);
        hit.seen_us = hit.seen_us.max(seen - due);
        assert_eq!(self.wire.push(delivery.bytes[0]), None);
        let Some(Event::Quarter(data)) = self.wire.push(delivery.bytes[1]) else {
            panic!("malformed wire data");
        };
        let decoded = self.decoder.mtc(&data, at / 1000).unwrap();
        assert_eq!(decoded, leg.decoded(i), "position on wire at {i}");
        if decoded.is_some() {
            assert_eq!(self.decoder.motion(), Motion::Forward);
            hit.groups += 1;
        }
        hit.read += 1;
        // This is the last expected quarter. The absolute cut time is
        // unchanged, so any observer cost still counts against its lead.
        #[cfg(target_os = "macos")]
        if hit.read == leg.target {
            if let Some(probe) = &mut hit.task {
                probe.before(self.epoch);
            }
        }
    }

    // One reader for the entire performance. In particular, do not reset the
    // partial assembly after OFF or after the discontinuity.
    fn listen(&mut self, leg: Leg, hit: &mut Witness, phase: &Trace) {
        let mut dial = Dial::from_leg(leg);
        let mut next = leg.origin + PERIOD;
        let stop = leg.stop();
        loop {
            self.check();
            let now = self.now();
            if now >= next && next < stop {
                assert!(now < next + PERIOD, "skipped a reference at {next}");
                next += PERIOD;
                let sample = self.frame(now);
                assert_eq!(sample.source, Reference::Play);
                assert_eq!(sample.position, leg.position + (now - leg.origin) / 1000);
                self.check_active(leg, hit, self.status());
                hit.samples += 1;
                continue;
            }
            if now >= stop {
                break;
            }
            match self
                .rx
                .recv_timeout(reader_timeout(next, stop, now, self.cap))
            {
                Ok(d) => self.message(leg, &mut dial, hit, d),
                Err(RecvTimeoutError::Timeout) => (),
                Err(RecvTimeoutError::Disconnected) => panic!("output closed during playback"),
            }
        }
        hit.stop_us = self.now();
        hit.cut.target_us = stop;
        hit.cut.deadline_us = leg.due(leg.target);
        #[cfg(target_os = "macos")]
        {
            hit.cut.cpu_ns = crate::cadence::mach_lab::thread_cpu_ns();
        }
        if hit.stop_us >= hit.cut.deadline_us {
            #[cfg(target_os = "macos")]
            if let Some(probe) = &mut hit.task {
                probe.after(self.epoch);
            }
            hit.report_phase(phase);
        }
        assert!(
            hit.stop_us < hit.cut.deadline_us,
            "missed the cut at {} us: {:?}",
            hit.stop_us,
            hit.cut
        );
        phase.mark(Edge::CheckLock);
        let status = {
            let state = self.control.mtc.lock();
            phase.mark(Edge::CheckIn);
            state.clock.status()
        };
        phase.mark(Edge::CheckOut);
        self.check_active(leg, hit, status);
        assert_eq!(status.sent, hit.previous + leg.target);
        assert_eq!(hit.read, leg.target);
        assert_eq!(hit.groups, leg.target / 8);
        assert!(status.max_late_us < leg.grid.cutoff());
        assert!(hit.samples > 0 && next >= stop);
    }
}

impl Rig {
    fn seek(&mut self, position: u64) -> (Sample, u64) {
        let ms = self.now() / 1000;
        self.engine
            .timeline
            .command(&["TC", "SEEK", &position.to_string()], ms)
            .unwrap();
        let command_us = self.now();
        phase::mark(Edge::Sought);
        let sample = self.frame(ms * 1000);
        assert_eq!(sample.source, Reference::Play);
        assert_eq!(sample.position, position);
        (sample, command_us)
    }

    fn arm(&mut self, generation: u64, seconds: u64) -> (Leg, Witness) {
        let sample = match generation {
            1 => Sample::read(&self.engine, 0),
            2 => self.seek(HIGH).0,
            3 => Sample::read(&self.engine, self.now() / 1000),
            _ => unreachable!(),
        };
        let transport = generation + 1;
        let previous = if generation == 3 {
            let stale = self
                .control
                .mtc_command("MTCOUT RESUME 31 2 3", transport, sample)
                .unwrap_err();
            assert!(stale.contains("frise modifiée"), "{stale}");
            let lost = self.status();
            assert_eq!(lost.mode, Mode::Lost);
            assert_eq!(lost.generation, 2);
            lost.sent
        } else {
            0
        };
        let command = if generation == 3 {
            "MTCOUT RESUME 32 2 4".to_string()
        } else {
            format!(
                "MTCOUT START {generation} 7 1 {KEY} {} {} {transport}",
                self.rate.name(),
                generation - 1
            )
        };
        let leg = Leg::new(
            Grid::new(self.rate),
            sample.position,
            sample.ms,
            seconds,
            match generation {
                1 => 3,
                2 => 7,
                _ => 0,
            },
        );
        assert!(leg.due(0) > self.now() + 10_000, "insufficient lead time");
        self.control
            .mtc_command(&command, transport, sample)
            .unwrap();
        #[cfg(target_os = "macos")]
        if generation == 1 {
            crate::cadence::mach_lab::clear();
        }
        let stale = format!("MTCOUT OFF 90 {}", generation - 1);
        assert!(self.control.take_mtc_stop(&stale).is_err());
        let hit = Witness {
            generation,
            previous,
            start_ms: sample.position,
            ..Witness::default()
        };
        let status = self.status();
        self.check_active(leg, &hit, status);
        assert_eq!(status.sent, previous);
        assert!(status.latest.is_none());
        assert!(self.control.targets[&7]
            .device
            .as_ref()
            .unwrap()
            .mtc_leased());
        (leg, hit)
    }

    fn cut(&mut self, leg: Leg, hit: &mut Witness, total: u64, phase: &std::sync::Arc<Trace>) {
        let scope = phase.enter();
        hit.cut.begin_us = self.now();
        let jump = hit.generation == 2;
        if jump {
            // Change the playing reference, never the sender's private
            // state. A queued observation may be consumed by the timer.
            phase.mark(Edge::Seek);
            hit.cut.command_us = self.seek(LOW).1;
            phase.returned();
        } else {
            let cmd = format!("MTCOUT OFF 91 {}", hit.generation);
            let result = self.control.take_mtc_stop(&cmd);
            phase.returned();
            assert!(result.unwrap().is_some());
        }
        let cut = self.now();
        hit.cut.end_us = cut;
        if !jump {
            hit.cut.command_us = cut;
        }
        #[cfg(target_os = "macos")]
        {
            hit.cut.cpu_ns =
                crate::cadence::mach_lab::thread_cpu_ns().saturating_sub(hit.cut.cpu_ns);
        }
        drop(scope);
        if cut >= leg.due(leg.target) {
            #[cfg(target_os = "macos")]
            if let Some(probe) = &mut hit.task {
                probe.after(self.epoch);
            }
            hit.report_phase(phase);
        }
        assert!(
            cut < leg.due(leg.target),
            "cut too late on generation {}, wake_us={}: {:?}",
            hit.generation,
            hit.stop_us,
            hit.cut
        );
        let mode = if jump { Mode::Lost } else { Mode::Off };
        phase.mark(Edge::Verify);
        let status = {
            let mut state = self.control.mtc.lock();
            phase.mark(Edge::VerifyIn);
            state.update();
            phase.verified(
                state
                    .retiring
                    .as_ref()
                    .is_some_and(|(_, fence)| fence.pending()),
            );
            assert!(state.route.as_ref().is_none_or(|r| r.lease.is_none()));
            state.clock.status()
        };
        assert_eq!(status.mode, mode, "{status:?}");
        assert_eq!(status.fault, jump.then_some(Fault::Jump));
        assert_eq!(status.generation, hit.generation);
        assert_eq!(status.sent, hit.previous + hit.read);
        assert_eq!(status.losses, u64::from(hit.generation >= 2));
        assert!(status.deadline_us.is_none());
        self.check_output(total);
        // Never insert task_info between OFF and its state/port checks.
        #[cfg(target_os = "macos")]
        if let Some(probe) = &mut hit.task {
            probe.after(self.epoch);
        }

        // Continue to play and supply samples. No part from the interrupted
        // pair may be posted, including before the next explicit activation.
        let end = cut + GAP;
        let mut next = cut + PERIOD;
        loop {
            self.check();
            let now = self.now();
            if now >= end {
                break;
            }
            if now >= next {
                assert!(now < next + PERIOD, "reference stalled during silence");
                let sample = self.frame(now);
                assert_eq!(sample.source, Reference::Play);
                assert_eq!(self.status(), status);
                next += PERIOD;
                continue;
            }
            let wait = reader_timeout(next, end, now, self.cap);
            assert!(
                matches!(self.rx.recv_timeout(wait), Err(RecvTimeoutError::Timeout)),
                "unexpected delivery or disconnection after {mode:?}"
            );
        }
        hit.quiet_us = self.now() - cut;
        assert_eq!(self.status(), status);
        self.check_output(total);
    }
}

#[test]
#[ignore = "three live intervals with one open memory port and no real hardware"]
fn rearm_on_one_port() {
    #[cfg(target_os = "macos")]
    let observe_task = task::requested();
    #[cfg(not(target_os = "macos"))]
    assert!(
        env::var_os("LANTERNE_MTC_TASK").is_none(),
        "macOS task probe only"
    );
    let cap = reader_limit();
    let rate = rate();
    let seconds = leg_seconds(&setting("LANTERNE_MTC_SECONDS", "30"))
        .expect("total 30..3600 seconds divisible by three");
    let grid = Grid::new(rate);
    let (port, rx) = open_probe(grid, seconds * 3_000_000);
    let (mut control, listener) = pair(Box::new(OnePort(Some(port))));
    assert_eq!(
        control.command(&format!("MIDI OUTPUT 7 {KEY}")).unwrap(),
        "MIDI OUTPUT 7 generation=1"
    );
    let mut engine = Engine::default();
    engine.timeline.command(&["TC", "SEEK", "1"], 0).unwrap();
    engine.timeline.command(&["TC", "PLAY"], 0).unwrap();
    let mut records = Vec::with_capacity(3);
    let mut total = 0;
    eprintln!(
        "REARM BEGIN rate={} seconds_each={seconds} gap_us={GAP} cutoff_us={}",
        rate.name(),
        grid.cutoff()
    );
    #[cfg(target_os = "macos")]
    let observer = observer_trial(grid);
    #[cfg(target_os = "macos")]
    if env::var("LANTERNE_MTC_STACK").as_deref() == Ok("guarded") {
        crate::cadence::mach_lab::allow_two_rearms();
    }
    let epoch = Instant::now();
    let phases = [1, 2, 3].map(|generation| Trace::new(epoch, generation));
    listener.mtc_epoch(epoch);
    let mut rig = Rig {
        control,
        listener,
        engine,
        rx,
        wire: Stream::default(),
        decoder: TimeInputs::default(),
        epoch,
        rate,
        cap,
        #[cfg(target_os = "macos")]
        observer,
    };
    for (generation, phase) in (1..=3).zip(&phases) {
        let (leg, mut hit) = rig.arm(generation, seconds);
        #[cfg(target_os = "macos")]
        if observe_task {
            hit.task = Some(task::Window::default());
        }
        let _failure = phase::OnFailure(phase);
        rig.control.mtc.lock().phase = Some(phase.clone());
        rig.listen(leg, &mut hit, phase);
        total += hit.read;
        rig.cut(leg, &mut hit, total, phase);
        records.push(hit);
    }
    assert!(!rig.control.sending_mtc());
    assert_eq!(rig.status().mode, Mode::Off);
    #[cfg(target_os = "macos")]
    drop(rig.observer.take());
    rig.control.command("MIDI OFF OUT 7 1").unwrap();
    assert!(matches!(
        rig.rx.recv_timeout(Duration::from_millis(800)),
        Err(RecvTimeoutError::Disconnected)
    ));
    drop(rig);
    let mut observations_valid = true;
    for (hit, phase) in records.into_iter().zip(phases) {
        observations_valid &= hit.report_phase(&phase);
        let c = &hit.cut;
        #[cfg(target_os = "macos")]
        let cpu = c.cpu_ns.to_string();
        #[cfg(not(target_os = "macos"))]
        let cpu = "unavailable";
        eprintln!(
            "REARM CUT generation={} target_us={} deadline_us={} wake_late_us={} checks_us={} command_us={} observe_us={} margin_us={} cpu_ns={cpu}",
            hit.generation, c.target_us, c.deadline_us, hit.stop_us - c.target_us,
            c.begin_us - hit.stop_us, c.command_us - c.begin_us, c.end_us - c.command_us,
            c.deadline_us - c.end_us
        );
        eprintln!("REARM LEG generation={} start_ms={} previous={} rx={} groups={} samples={} stop_us={} quiet_us={} admission_us={} driver_us={} seen_us={}",
            hit.generation,hit.start_ms,hit.previous,hit.read,hit.groups,hit.samples,hit.stop_us,hit.quiet_us,hit.admission_us,hit.arrival_us,hit.seen_us);
    }
    assert!(observations_valid, "invalid MTC process observation");
    eprintln!(
        "REARM END rate={} driver_calls={total} jump=1 restarts=2 extra=0 closed=true ok=true",
        rate.name()
    );
}

#[cfg(test)]
mod phase_tests {
    use super::*;
    use crate::midi_hub::mtc::{Timer, Worker};

    #[test]
    fn resumed_refusal_uses_this_leg_even_across_the_hour_boundary() {
        let epoch = Instant::now();
        let leg = Leg::new(Grid::new(Rate::F25), HIGH, 202_408, 10, 6);
        // First pair starts at 3 599 760 ms. Part 6 follows 60 ms later.
        let gate = epoch + Duration::from_micros(202_532_001);
        let t = Timing {
            admitted: 6,
            latest: Some((6, 3_251)),
            refused: true,
            refusal: Some(("age", Some(gate))),
            ..Timing::default()
        };
        assert_eq!(
            leg.failure(epoch, Fault::Output, t),
            r#"MTC GUARD stage=SUBMIT admitted=6 part=6 due_us=202527000 check_us=202530251 cutoff_us=202532000 gate_ns=Some(202532001000) margin_ns=Some(-1000) reason="age""#
        );
        assert_eq!(
            leg.failure(epoch, Fault::Reference, t),
            "MTC GUARD stage=SOURCE admitted=6"
        );
        let lost = Timing {
            refused: false,
            refusal: None,
            ..t
        };
        assert_eq!(
            leg.failure(epoch, Fault::Output, lost),
            "MTC GUARD stage=LEASE admitted=6"
        );
    }

    fn ordered(line: &str, labels: &str) {
        let mut prev = 0;
        for key in labels.split_whitespace() {
            let raw = line
                .split_whitespace()
                .find_map(|word| word.strip_prefix(key).and_then(|s| s.strip_prefix("_ns=")))
                .unwrap_or_else(|| panic!("{key}: {line}"));
            let ns = raw.parse::<u64>().unwrap();
            assert!(ns >= prev, "{key}: {line}");
            prev = ns;
        }
    }

    #[test]
    fn off_with_a_stepped_timer_records_the_admission_before_clock_reset() {
        let (mut control, _) = pair(Box::new(NoHardware));
        let (_, _wire) = control.memory_output(7).unwrap();
        let ticket = control.scripted_stop_ticket();
        let phase = Trace::new(Instant::now(), 1);
        {
            let mut state = control.mtc.lock();
            state.poll_at(0, |_, _| (true, 0)); // one scripted admission
            state.phase = Some(phase.clone());
        }
        let (worker, _pacer, hints) = Worker::stepped(|| ());
        control.mtc.worker = Some(Timer::Worker(worker));
        assert!(control.take_mtc_stop("MTCOUT OFF 90 0").is_err());
        assert!(ticket.valid());
        assert_eq!(phase.to_string(), "REARM PHASE generation=1");
        {
            let _scope = phase.enter();
            control.take_mtc_stop("MTCOUT OFF 91 1").unwrap().unwrap();
            phase.returned();
        }
        assert!(!ticket.valid());
        hints.try_recv().unwrap();
        assert!(control.mtc.lock().clock.status().latest.is_none());
        let line = phase.to_string();
        ordered(&line, "parse parsed lock locked stop retire hidden fence fenced retired stopped unlock unlocked try_send try_done wake_notify notified returned");
        assert!(
            line.ends_with("clock_generation=1 sent=1 latest=0 due_us=0 at_us=0 in_flight=0"),
            "{line}"
        );
        assert!(!line.contains(" gate_ns="));
        control.take_mtc_stop("MTCOUT OFF").unwrap().unwrap();
        assert_eq!(line, phase.to_string());
    }

    #[test]
    fn immediate_and_deferred_seeks_keep_the_revoke_before_the_retire() {
        for deferred in [false, true] {
            let (mut control, listener) = pair(Box::new(NoHardware));
            let (_, _wire) = control.memory_output(7).unwrap();
            let ticket = control.scripted_stop_ticket();
            let mut engine = Engine::default();
            engine.apply("TC SEEK 200", 0).unwrap();
            engine.apply("TC PLAY", 0).unwrap();
            let phase = Trace::new(Instant::now(), 1);
            control.mtc.lock().phase = Some(phase.clone());
            {
                let _scope = phase.enter();
                let held = deferred.then(|| control.mtc.lock());
                listener.observe_mtc(&engine, 25);
                drop(held);
                phase.returned();
            }
            assert_eq!(ticket.valid(), deferred);
            let state = control.mtc.shared.clone();
            thread::spawn(move || state.lock().unwrap().update())
                .join()
                .unwrap();
            assert!(!ticket.valid());
            assert_eq!(control.mtc.lock().clock.status().fault, Some(Fault::Jump));
            let line = phase.to_string();
            let steps = if deferred {
                "observe defer observed returned lost revoke revoked retire hidden fence fenced retired"
            } else {
                "observe direct lost revoke revoked observed returned retire hidden fence fenced retired"
            };
            ordered(&line, steps);
            assert!(line.contains(" mode=LOST clock_generation=1 sent=0 fault=JUMP "));
            assert!(!line.contains(" try_send_ns="));
        }
    }

    #[test]
    #[should_panic(expected = "cut too late on generation 1")]
    fn late_cut_keeps_the_original_rejection() {
        let (mut control, listener) = pair(Box::new(NoHardware));
        let (_, _wire) = control.memory_output(7).unwrap();
        let _ticket = control.scripted_stop_ticket();
        let epoch = Instant::now() - Duration::from_secs(2);
        let phase = Trace::new(epoch, 1);
        let _failure = phase::OnFailure(&phase);
        control.mtc.lock().phase = Some(phase.clone());
        let (_, rx) = std::sync::mpsc::channel();
        let mut rig = Rig {
            control,
            listener,
            engine: Engine::default(),
            rx,
            wire: Stream::default(),
            decoder: TimeInputs::default(),
            epoch,
            rate: Rate::F25,
            cap: 0,
            #[cfg(target_os = "macos")]
            observer: None,
        };
        let leg = Leg::new(Grid::new(rig.rate), 1, 0, 1, 3);
        let mut hit = Witness {
            generation: 1,
            stop_us: leg.stop(),
            cut: Cut {
                target_us: leg.stop(),
                deadline_us: leg.due(leg.target),
                ..Cut::default()
            },
            ..Witness::default()
        };
        rig.cut(leg, &mut hit, 0, &phase);
    }
}
