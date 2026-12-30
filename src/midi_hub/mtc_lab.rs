//! Opt-in wall-clock qualification of the MTC worker. No device, no retries.
//! See docs/mtc-banc.md for scope and interpretation of the measurements.
use super::{Control, Engine, Mode, Rate, Reference, Sample, Timing};
use crate::midi_hub::{pair, Provider};
use lanterne::{
    midi_native::{Endpoint, Input, Output, Stats},
    midi_stream::{Event, Stream},
    mtc_out::{Fault, Status},
    time_inputs::{Motion, TimeInputs},
};
use std::{
    env,
    fmt::Write as _,
    io,
    sync::mpsc::RecvTimeoutError,
    thread,
    time::{Duration, Instant},
};

#[cfg(feature = "mtc-lab")]
#[path = "mtc_stack.rs"]
mod stack;

struct NoHardware;

impl Provider for NoHardware {
    fn list(&mut self) -> io::Result<Vec<Endpoint>> {
        panic!("unexpected enumeration")
    }
    fn input(&mut self, _: &str) -> io::Result<Input> {
        panic!("unexpected MIDI input")
    }
    fn output(&mut self, _: &str) -> io::Result<Output> {
        panic!("unexpected MIDI output")
    }
}

const PERIOD: u64 = 25_000;
const REPORT: u64 = 10_000_000;
const START_MS: u64 = 1;

fn setting(name: &str, default: &str) -> String {
    match env::var(name) {
        Ok(value) => value,
        Err(env::VarError::NotPresent) => default.to_owned(),
        Err(e) => panic!("{name}: {e}"),
    }
}

fn duration(text: &str) -> Option<u64> {
    if text.len() > 4 || !text.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    text.parse::<u64>().ok().filter(|v| (10..=3600).contains(v))
}

fn rate() -> Rate {
    setting("LANTERNE_MTC_RATE", "25")
        .parse()
        .expect("LANTERNE_MTC_RATE=24|25|29.97|30")
}

// Independent grid in thirds of a microsecond. Starting at 1 ms puts
// quarter zero of the first complete pair on absolute quarter index 8.
#[derive(Clone, Copy)]
struct Grid {
    ticks: u64,
    code: u8,
}

impl Grid {
    fn new(rate: Rate) -> Self {
        let (ticks, code) = match rate {
            Rate::F24 => (31_250, 0),
            Rate::F25 => (30_000, 1),
            Rate::Drop2997 => (25_025, 2),
            Rate::F30 => (25_000, 3),
        };
        Self { ticks, code }
    }

    fn due(self, index: u64) -> u64 {
        ((index + 8) * self.ticks - START_MS * 3000).div_ceil(3)
    }

    fn cutoff(self) -> u64 {
        self.ticks.div_ceil(6)
    }

    // Only deadlines strictly before the configured measurement end.
    fn expected(self, end: u64) -> u64 {
        ((end.saturating_sub(1) * 3 + START_MS * 3000) / self.ticks).saturating_sub(7)
    }

    fn position(self, index: u64) -> u64 {
        // Only on part 7. The decoder advances by two frames. No day
        // wrap is possible in the one-hour window starting near zero.
        (index + 9) * self.ticks / 3000
    }
}

#[derive(Default)]
struct Series {
    n: u64,
    first: i64,
    last: i64,
    min: i64,
    max: i64,
    sum: i128,
}

impl Series {
    fn push(&mut self, value: i64) {
        if self.n == 0 {
            self.first = value;
            self.min = value;
            self.max = value;
        }
        self.last = value;
        self.min = self.min.min(value);
        self.max = self.max.max(value);
        self.sum += i128::from(value);
        self.n += 1;
    }

    fn report(&self, key: &str) {
        if self.n == 0 {
            eprintln!("MTC SERIES name={key} n=0");
        } else {
            eprintln!(
                "MTC SERIES name={key} n={} first_us={} last_us={} min_us={} max_us={} mean_us={} delta_us={}",
                self.n,self.first,self.last,self.min,self.max,self.sum/i128::from(self.n),self.last-self.first
            );
        }
    }
}

#[derive(Default)]
struct Interval {
    from_us: u64,
    arrival: Series,
    admission: Series,
    sampled: Series,
    late: u64,
    previous_sent: u64,
}

#[derive(Default)]
struct Readings {
    log: String,
    max_report_us: u64,
    interval: Interval,
    wire: Stream,
    decoder: TimeInputs,
    count: u64,
    positions: u64,
    invalid: u64,
    sender_errors: u64,
    max_snapshot_us: u64,
    unpaired: u64,
    receiver_late: u64,
    skipped_frames: u64,
    frames: u64,
    loss: Option<(u64, u64)>,
    anchor: Option<(u64, u64)>,
    arrival: Series,
    admission: Series,
    dispatch: Series,
    decoded: Series,
    resampled: Series,
}

impl Readings {
    // Printing from the reader can block on a slow pipe or filesystem for
    // longer than a quarter. A run is capped at one hour. Reserve space for
    // every ten-second report, the tail, one loss and two sets of five errors.
    fn new(window: u64) -> Self {
        assert!(window <= 3_600_000_000);
        Self {
            log: String::with_capacity((window.div_ceil(REPORT) as usize + 12) * 1024),
            ..Self::default()
        }
    }
    fn snapshot(&mut self, control: &Control, epoch: Instant) -> Status {
        let begin = elapsed(epoch);
        let status = control.mtc.lock().clock.status();
        self.max_snapshot_us = self.max_snapshot_us.max(elapsed(epoch) - begin);
        status
    }

    fn error(&mut self, at: u64, kind: &str) {
        if self.invalid < 5 {
            writeln!(
                self.log,
                "MTC ERROR at_us={at} rx={} kind={kind}",
                self.count
            )
            .unwrap();
        }
        self.invalid += 1;
    }

    fn sender_error(&mut self, at: u64, kind: &str) {
        self.sender_errors += 1;
        self.error(at, kind);
    }

    fn step(&mut self, at: u64, status: Status) {
        let begin = Instant::now();
        let slice = std::mem::take(&mut self.interval);
        let rx = &slice.arrival;
        let drift = status.observed.map(|s| s.drift_us);
        writeln!(self.log,
            "MTC STEP from_us={} at_us={at} state={:?} fault={:?} drift_us={drift:?} losses={} sent={} rx={} groups={} \
             invalid={} unpaired={} rx_late={} max_late_us={} samples={} missed_samples={} \
             interval_sent={} interval_rx={} interval_rx_late={} interval_rx_max_us={:?} \
             interval_rx_delta_us={:?} interval_admission_max_us={:?} interval_resampled_last_us={:?}",
            slice.from_us,status.mode,status.fault,status.losses,status.sent,self.count,self.positions,
            self.invalid,self.unpaired,self.receiver_late,status.max_late_us,self.frames,self.skipped_frames,
            status.sent.saturating_sub(slice.previous_sent),rx.n,slice.late,
            (rx.n>0).then_some(rx.max),(rx.n>1).then_some(rx.last-rx.first),
            (slice.admission.n>0).then_some(slice.admission.max),
            (slice.sampled.n>0).then_some(slice.sampled.last)
        ).unwrap();
        self.max_report_us = self.max_report_us.max(elapsed(begin));
        self.interval.from_us = at;
        self.interval.previous_sent = status.sent;
    }

    fn inspect(&mut self, at: u64, status: Status) {
        if status.generation != 1 || status.mode == Mode::Off {
            self.sender_error(at, "unexpected_generation_or_stop");
        }
        if let Some((_, sent)) = self.loss {
            if status.mode != Mode::Lost || status.sent != sent || self.count > sent {
                self.sender_error(at, "traffic_or_restart_after_loss");
            }
        } else if status.mode == Mode::Lost {
            self.anchor = None;
            self.loss = Some((at, status.sent));
            writeln!(
                self.log,
                "MTC LOSS observed_us={at} sent={} rx={} losses={} max_late_us={} fault={:?}",
                status.sent, self.count, status.losses, status.max_late_us, status.fault
            )
            .unwrap();
        }
    }

    fn receive(&mut self, grid: Grid, at: u64, bytes: &[u8], status: Status) {
        let i = self.count;
        self.count += 1;
        self.inspect(at, status);
        let due = grid.due(i);
        let lag = at as i64 - due as i64;
        self.arrival.push(lag);
        self.interval.arrival.push(lag);
        if at < due {
            self.error(at, "early_reception");
        }
        if at >= due + grid.cutoff() {
            if self.receiver_late < 5 {
                let admitted = status
                    .latest
                    .filter(|_| status.sent == self.count)
                    .map(|q| q.at_us);
                writeln!(self.log,
                    "MTC RX_LATE at_us={at} due_us={due} lag_us={lag} index={i} sent={} admitted_us={admitted:?}",
                    status.sent
                ).unwrap();
            }
            self.receiver_late += 1;
            self.interval.late += 1;
        }
        // A snapshot only retains the latest admission. Never assign it
        // to an earlier packet if this reader drained a backlog.
        if let Some(q) = status.latest.filter(|_| status.sent == self.count) {
            if q.due_us != due
                || q.bytes != bytes
                || q.part != (i % 8) as u8
                || q.generation != 1
                || q.at_us < due
                || q.at_us >= due + grid.cutoff()
                || q.timeout_us != grid.cutoff()
                || q.at_us > at
            {
                self.sender_error(at, "wrong_admission");
            }
            let admitted = q.at_us as i64 - due as i64;
            self.admission.push(admitted);
            self.interval.admission.push(admitted);
            self.dispatch.push(at as i64 - q.at_us as i64);
        } else {
            self.unpaired += 1;
        }

        let [0xf1, data] = bytes else {
            self.error(at, "not_quarter");
            return;
        };
        let part = i % 8;
        if u64::from(data >> 4) != part
            || (i == 0 && *data != 2)
            || (part == 7 && *data != 0x70 + 2 * grid.code)
        {
            self.error(at, "part_order_or_rate");
        }
        if self.wire.push(0xf1).is_some() {
            self.error(at, "unexpected_event");
        }
        let Some(Event::Quarter(q)) = self.wire.push(*data) else {
            self.error(at, "parser");
            return;
        };
        match self.decoder.mtc(&q, at / 1000) {
            Ok(None) if part != 7 => {}
            Ok(Some(ms))
                if part == 7
                    && self.decoder.motion() == Motion::Forward
                    && ms == grid.position(i) =>
            {
                self.positions += 1;
                self.decoded
                    .push((ms * 1000) as i64 - (at + START_MS * 1000) as i64);
                if self.loss.is_none() {
                    self.anchor = Some((at, ms));
                }
            }
            _ => self.error(at, "position_or_partial_pair"),
        }
    }

    fn frame(&mut self, at: u64, sample: Sample, status: Status) {
        self.frames += 1;
        self.inspect(at, status);
        if sample.source != Reference::Play || sample.position != START_MS + at / 1000 {
            self.sender_error(at, "reference");
        }
        if status.mode == Mode::Running {
            if let Some((received, position_ms)) = self.anchor {
                let age = at - received;
                if age >= 250_000 {
                    self.error(at, "expired_position");
                    self.anchor = None;
                } else {
                    // A simple forward video peer projects the last complete
                    // reading to this frame at 1x, with no offset correction.
                    // Preserve the reference's precise sub-ms fraction here.
                    let projected = position_ms * 1000 + age;
                    let timeline = sample.position * 1000 + at % 1000;
                    let offset = projected as i64 - timeline as i64;
                    self.resampled.push(offset);
                    self.interval.sampled.push(offset);
                }
            }
        }
    }
}

struct Run {
    observations: Readings,
    status: Status,
    output: Stats,
    target: u64,
    retired: bool,
    quiet: bool,
    elapsed_us: u64,
}

impl Run {
    fn source_ok(&self, grid: Grid) -> bool {
        self.status.mode == Mode::Running
            && self.status.generation == 1
            && self.status.fault.is_none()
            && self.status.losses == 0
            && self.status.observed.is_some_and(|s| s.drift_us == 0)
            && self.status.sent >= self.target
            && self.observations.loss.is_none()
            && self.observations.sender_errors == 0
            && self.status.max_late_us < grid.cutoff()
            && self.output.errors == 0
            && self.output.dropped == 0
            && self.output.packets == self.status.sent
            && self.output.bytes == self.status.sent * 2
    }

    fn receiver_ok(&self) -> bool {
        let r = &self.observations;
        r.invalid == 0
            && r.count == self.status.sent
            && r.positions == r.count / 8
            && r.resampled.n > 0
            && r.unpaired == 0
            && r.receiver_late == 0
    }

    fn report(&self, grid: Grid) {
        let r = &self.observations;
        eprint!("{}", r.log);
        eprintln!(
            "MTC REPORT bytes={} peak_us={}",
            r.log.len(),
            r.max_report_us
        );
        let sender_errors = r.sender_errors;
        let max_snapshot_us = r.max_snapshot_us;
        let drift = self.status.observed.map(|s| s.drift_us);
        eprintln!(
            "MTC END elapsed_us={} state={:?} generation={} fault={:?} drift_us={drift:?} losses={} first_loss_us={:?} \
             target={} sent={} rx={} missing={} tail={} groups={} invalid={} sender_errors={sender_errors} unpaired={} \
             rx_late={} max_late_us={} max_snapshot_us={max_snapshot_us} output_packets={} output_bytes={} output_errors={} \
             output_dropped={} samples={} missed_samples={} source_ok={} receiver_ok={} retired={} quiet={}",
            self.elapsed_us,self.status.mode,self.status.generation,self.status.fault,self.status.losses,
            r.loss.map(|p|p.0),self.target,self.status.sent,r.count,
            self.target.saturating_sub(r.count),r.count.saturating_sub(self.target),r.positions,
            r.invalid,r.unpaired,r.receiver_late,self.status.max_late_us,self.output.packets,
            self.output.bytes,self.output.errors,self.output.dropped,r.frames,r.skipped_frames,
            self.source_ok(grid),self.receiver_ok(),self.retired,self.quiet
        );
        r.admission.report("admission");
        r.dispatch.report("dispatch");
        r.arrival.report("arrival");
        r.decoded.report("decoded");
        r.resampled.report("resampled");
    }
}

// One segment, started at 1 ms, without resume. Build the diagnostic from
// the independent grid after stop. The first reader sighting is not a gate.
fn guard(epoch: Instant, grid: Grid, fault: Fault, t: Timing) -> String {
    guard_at(epoch, grid.due(t.admitted), grid.cutoff(), fault, t)
}

fn guard_at(epoch: Instant, due: u64, limit: u64, fault: Fault, t: Timing) -> String {
    let stage = match fault {
        Fault::Late => "CHECK",
        Fault::Output if t.refused => "SUBMIT",
        Fault::Output => "LEASE",
        Fault::Reference | Fault::Jump => "SOURCE",
        _ => "CLOCK",
    };
    let mut line = format!("MTC GUARD stage={stage} admitted={}", t.admitted);
    if !matches!(stage, "CHECK" | "SUBMIT") {
        return line; // latest may refer to an earlier, successful quarter
    }
    if let Some((part, age)) = t.latest {
        let cutoff = due + limit;
        let check = due + age;
        write!(
            line,
            " part={part} due_us={due} check_us={check} cutoff_us={cutoff}"
        )
        .unwrap();
        if let Some((reason, gate)) = t.refusal {
            let gate_ns = gate
                .and_then(|g| g.checked_duration_since(epoch))
                .map(|d| d.as_nanos());
            let margin_ns = gate_ns.map(|ns| i128::from(cutoff) * 1000 - ns as i128);
            write!(
                line,
                " gate_ns={gate_ns:?} margin_ns={margin_ns:?} reason={reason:?}"
            )
            .unwrap();
        }
    }
    line
}

fn elapsed(epoch: Instant) -> u64 {
    epoch.elapsed().as_micros() as u64
}

fn run(rate: Rate, window: u64, stall: bool) -> Run {
    assert!(
        env::var_os("LANTERNE_MTC_DRIVER_IDLE_MS").is_none(),
        "LANTERNE_MTC_DRIVER_IDLE_MS exige le banc apparié du pilote"
    );
    let grid = Grid::new(rate);
    let target = grid.expected(window);
    // Give the final in-window deadline its full age allowance. If a late
    // test wake crosses the next deadline, count the additional packets too.
    let stop = window.max(grid.due(target - 1) + grid.cutoff());
    let mut observations = Readings::new(window);
    let (mut control, listener) = pair(Box::new(NoHardware));
    let (lease, wire) = control.memory_output(7).unwrap();
    let mut engine = Engine::default();
    engine.timeline.command(&["TC", "SEEK", "1"], 0).unwrap();
    engine.timeline.command(&["TC", "PLAY"], 0).unwrap();
    let cmd = format!(
        "MTCOUT START 1 7 {lease} 6D6F636B2D6F75742D37 {} 0 2",
        rate.name()
    );
    eprintln!("MTC BEGIN rate={} window_us={window} stall={stall} first_due_us={} cutoff_us={} target={target}",
        rate.name(),grid.due(0),grid.cutoff());
    #[cfg(target_os = "macos")]
    let mut reader = crate::cadence::ReceiverProbe::arm();
    #[cfg(target_os = "macos")]
    let mut trial = {
        let quarter = Duration::from_nanos((grid.ticks * 1000).div_ceil(3));
        crate::cadence::mach_lab::enable(quarter);
        crate::cadence::mach_lab::Trial::request("receiver", Some(quarter))
    };
    let epoch = Instant::now();
    listener.mtc_epoch(epoch);
    if let Err(reason) = control.mtc_command(&cmd, 2, Sample::read(&engine, 0)) {
        observations.sender_error(elapsed(epoch), "start_failed");
        eprintln!("MTC ARM_ERROR {reason}");
    }
    #[cfg(target_os = "macos")]
    crate::cadence::mach_lab::clear();
    if stall {
        // Emulate a real lock holder, never adjust a deadline or the epoch.
        // Drop the lock before the watchdog can expire on an ordinary host.
        let state = control.mtc.lock();
        let release = grid.due(0) + grid.cutoff() + 1000;
        thread::sleep(Duration::from_micros(
            release.saturating_sub(elapsed(epoch)),
        ));
        drop(state);
    }
    let mut next_frame = PERIOD;
    let mut next_report = REPORT;
    let mut connected = true;
    loop {
        #[cfg(target_os = "macos")]
        reader.check();
        #[cfg(target_os = "macos")]
        if let Some(ref mut check) = trial {
            check.check();
        }
        let now = elapsed(epoch);
        if now >= stop {
            break;
        }
        if now >= next_frame {
            let skip = (now - next_frame) / PERIOD;
            observations.skipped_frames += skip;
            next_frame += (skip + 1) * PERIOD;
            let ms = now / 1000;
            engine.drive_with(ms, |_, _, _, _| unreachable!("empty timeline"));
            listener.observe_mtc(&engine, ms);
            let status = observations.snapshot(&control, epoch);
            observations.frame(now, Sample::read(&engine, ms), status);
            if now >= next_report && next_report < window {
                observations.step(now, status);
                next_report = (now / REPORT + 1) * REPORT;
            }
            continue;
        }
        let remaining = Duration::from_micros(next_frame.min(stop) - now);
        if !connected {
            thread::sleep(remaining);
            continue;
        }
        match wire.recv_timeout(remaining) {
            Ok(bytes) => {
                // Date the receive before acquiring the independent snapshot.
                let at = elapsed(epoch);
                let status = observations.snapshot(&control, epoch);
                observations.receive(grid, at, &bytes, status);
            }
            Err(RecvTimeoutError::Timeout) => {}
            Err(RecvTimeoutError::Disconnected) => {
                observations.error(elapsed(epoch), "wire_disconnected");
                connected = false;
            }
        }
    }

    #[cfg(target_os = "macos")]
    drop(trial);
    // Stop and take the final accounting snapshot under the same barrier.
    let (elapsed_us, status, timing, retired) = {
        let mut state = control.mtc.lock();
        let elapsed_us = elapsed(epoch);
        let status = state.clock.status();
        let timing = state.timing;
        let retired =
            status.mode != Mode::Lost || state.route.as_ref().is_some_and(|r| r.lease.is_none());
        state.stop();
        (elapsed_us, status, timing, retired)
    };
    control.mtc.kick();
    observations.inspect(elapsed_us, status);
    for bytes in wire.try_iter() {
        observations.receive(grid, elapsed(epoch), &bytes, status);
    }
    observations.step(elapsed(epoch), status);
    let quiet = matches!(
        wire.recv_timeout(Duration::from_millis(40)),
        Err(RecvTimeoutError::Timeout)
    ) && !control.sending_mtc()
        && control.mtc.lock().clock.mode() == Mode::Off;
    let device = control.targets[&7]
        .device
        .as_ref()
        .expect("memory port retained");
    let quiet = quiet && !device.mtc_leased();
    let output = device.stats();
    let result = Run {
        observations,
        status,
        output,
        target,
        retired,
        quiet,
        elapsed_us,
    };
    if let Some(fault) = status.fault {
        eprintln!("{}", guard(epoch, grid, fault, timing));
    }
    result.report(grid);
    result
}

#[test]
#[ignore = "real-time MTC worker, memory output, 10 to 3600 seconds"]
fn realtime() {
    let rate = rate();
    let window = duration(&setting("LANTERNE_MTC_SECONDS", "30"))
        .expect("LANTERNE_MTC_SECONDS=10..3600")
        * 1_000_000;
    let result = run(rate, window, false);
    assert!(
        result.elapsed_us >= window && result.retired && result.quiet,
        "MTC stop failed"
    );
    assert!(
        result.source_ok(Grid::new(rate)),
        "MTC source failed, see MTC END"
    );
    assert!(result.receiver_ok(), "MTC receiver failed, see MTC END");
}

#[test]
#[ignore = "force the MTC worker to miss its first deadline, memory only"]
fn late_cutoff() {
    let rate = rate();
    let window = 500_000;
    let result = run(rate, window, true);
    assert!(result.elapsed_us >= window && result.retired && result.quiet);
    assert_eq!(result.status.mode, Mode::Lost);
    assert_eq!(result.status.fault, Some(Fault::Late));
    assert_eq!(result.status.losses, 1);
    assert!(result.status.max_late_us >= Grid::new(rate).cutoff());
    assert_eq!(result.status.sent, 0);
    assert_eq!(result.output, Stats::default());
    assert_eq!(result.observations.invalid, 0);
    assert_eq!(result.observations.count, 0);
    assert!(result
        .observations
        .loss
        .is_some_and(|(at, sent)| at < window && sent == 0));
}

#[test]
fn reports_never_block_the_memory_receiver_on_standard_error() {
    let length = 3_600_000_000;
    let mut r = Readings::new(length);
    let capacity = r.log.capacity();
    let status = Status {
        mode: Mode::Running,
        generation: 1,
        sent: u64::MAX,
        losses: u64::MAX,
        max_late_us: u64::MAX,
        ..Status::default()
    };
    for step in 1..=length / REPORT {
        r.interval.arrival.push(i64::MAX);
        r.interval.admission.push(i64::MAX);
        r.interval.sampled.push(i64::MAX);
        r.step(step * REPORT, status);
    }
    for _ in 0..12 {
        r.error(length, "unexpected_generation_or_stop");
    }
    r.inspect(
        length,
        Status {
            mode: Mode::Lost,
            ..status
        },
    );
    assert_eq!(r.log.capacity(), capacity);
    assert_eq!(r.log.matches("MTC STEP ").count(), 360);
    assert_eq!(r.log.matches("MTC ERROR ").count(), 5);
    assert_eq!(r.log.matches("MTC LOSS ").count(), 1);
    assert!(r
        .log
        .contains("MTC STEP from_us=3590000000 at_us=3600000000 "));
    assert_eq!(r.invalid, 12);
}

#[test]
fn grid_and_missing_counts_use_the_entire_window() {
    assert_eq!(duration("10"), Some(10));
    assert_eq!(duration("3600"), Some(3600));
    for invalid in [
        "",
        "9",
        "3601",
        "-5",
        "+10",
        "1e2",
        " 10",
        "００１０",
        "10000",
    ] {
        assert_eq!(duration(invalid), None);
    }
    for rate in [Rate::F24, Rate::F25, Rate::Drop2997, Rate::F30] {
        let grid = Grid::new(rate);
        for n in [0, 1, 7, 8, 9, 100, 216_000, 432_000] {
            let edge = grid.due(n);
            assert_eq!(grid.expected(edge), n);
            assert_eq!(grid.expected(edge + 1), n + 1);
        }
        let mut peer = Readings::default();
        let status = Status {
            mode: Mode::Lost,
            generation: 1,
            losses: 1,
            ..Status::default()
        };
        peer.inspect(100_000, status);
        peer.inspect(500_000, status);
        assert_eq!(peer.loss, Some((100_000, 0)));
        assert_eq!(peer.invalid, 0);
        peer.inspect(
            500_001,
            Status {
                mode: Mode::Running,
                ..status
            },
        );
        assert_eq!(peer.invalid, 1);
    }
}

#[test]
fn transport_loss_and_receiver_jitter_have_distinct_verdicts() {
    let grid = Grid::new(Rate::F25);
    let mut clock = super::Clock::default();
    clock.start(Rate::F25, START_MS, 0).unwrap();
    clock.observe(clock.generation(), START_MS, 0).unwrap();
    let mut observations = Readings::default();
    for i in 0..8 {
        let due = grid.due(i);
        let q = clock.poll(due, |_| true).unwrap().unwrap();
        observations.receive(grid, due + 10, &q.bytes, clock.status());
    }
    observations.frame(
        150_000,
        Sample {
            source: Reference::Play,
            position: 151,
            ms: 150,
        },
        clock.status(),
    );
    let mut run = Run {
        observations,
        status: clock.status(),
        output: Stats {
            packets: 8,
            bytes: 16,
            ..Stats::default()
        },
        target: 8,
        retired: true,
        quiet: true,
        elapsed_us: 150_000,
    };
    assert!(run.source_ok(grid) && run.receiver_ok());
    run.observations.receiver_late = 1;
    assert!(run.source_ok(grid) && !run.receiver_ok());
    run.observations.receiver_late = 0;
    clock.lose_reference(clock.generation());
    run.status = clock.status();
    run.target = 10;
    assert!(!run.source_ok(grid) && run.receiver_ok());
}

#[test]
fn guard_reports_the_refused_quarter_not_the_previous_peak_or_reader_sample() {
    let epoch = Instant::now();
    let grid = Grid::new(Rate::Drop2997);
    let mut t = Timing {
        admitted: 77_652,
        latest: Some((4, 3_684)),
        peak_us: 3_900,
        refused: true,
        ..Timing::default()
    };
    let gate = epoch + Duration::from_micros(647_817_005);
    t.refusal = Some(("age", Some(gate)));
    assert_eq!(
        guard(epoch, grid, Fault::Output, t),
        r#"MTC GUARD stage=SUBMIT admitted=77652 part=4 due_us=647812834 check_us=647816518 cutoff_us=647817005 gate_ns=Some(647817005000) margin_ns=Some(0) reason="age""#
    );
    t.refusal = Some(("age", Some(gate + Duration::from_micros(500))));
    assert!(guard(epoch, grid, Fault::Output, t).contains("margin_ns=Some(-500000)"));
    t.refusal = Some(("sequence", None));
    assert!(guard(epoch, grid, Fault::Output, t)
        .ends_with(r#"gate_ns=None margin_ns=None reason="sequence""#));
    t.refusal = None;
    t.refused = false;
    assert_eq!(
        guard(epoch, grid, Fault::Output, t),
        "MTC GUARD stage=LEASE admitted=77652"
    );
    assert_eq!(
        guard(epoch, grid, Fault::Reference, t),
        "MTC GUARD stage=SOURCE admitted=77652"
    );
    t.latest = Some((4, 4_171));
    assert_eq!(guard(epoch, grid, Fault::Late, t),
        "MTC GUARD stage=CHECK admitted=77652 part=4 due_us=647812834 check_us=647817005 cutoff_us=647817005");
}
