//! End-to-end MTC qualification. The real sender and output driver run
//! together against an instrumented sink. A slow observer cannot move the
//! time at which the driver was actually called.
use super::*;
use lanterne::midi_native::mtc_probe::{self, Delivery};
use std::sync::mpsc::Receiver;

const KEY: &str = "6D6F636B2D6F75742D37";
struct OnePort(Option<Output>);

impl Provider for OnePort {
    fn list(&mut self) -> io::Result<Vec<Endpoint>> {
        panic!("no device enumeration");
    }
    fn input(&mut self, _: &str) -> io::Result<Input> {
        panic!("no input available");
    }
    fn output(&mut self, id: &str) -> io::Result<Output> {
        assert_eq!(id, "mock-out-7");
        Ok(self.0.take().expect("no automatic reopening"))
    }
}

#[test]
fn broken_output_propagates_from_the_worker_to_the_segment_and_both_diagnostic_formats() {
    use super::super::Route;
    use lanterne::midi_native::DriverIssue;
    let (port, rx) = mtc_probe::open().unwrap();
    drop(rx);
    let (mut control, listener) = pair(Box::new(OnePort(Some(port))));
    listener.mtc_epoch(Instant::now());
    control.command(&format!("MIDI OUTPUT 7 {KEY}")).unwrap();
    let lease = control.target(7, 1).unwrap().1.mtc_lease().unwrap();
    let sample = Sample {
        source: Reference::Play,
        position: 0,
        ms: 0,
    };
    {
        let mut s = control.mtc.lock();
        s.begin(
            Some(Rate::F24),
            sample,
            0,
            Route {
                port: 7,
                generation: 1,
                lease: Some(lease.clone()),
            },
        )
        .unwrap();
        s.poll_at(42, |t, q| {
            t.quarter(Instant::now(), Duration::from_micros(q.timeout_us), q.bytes)
                .unwrap();
            (true, 0)
        });
    }
    let start = Instant::now();
    while lease.valid() {
        assert!(start.elapsed() < Duration::from_secs(3));
        thread::sleep(Duration::from_millis(1));
    }
    let incident = lease
        .driver_incident()
        .expect("worker must retain the reason before withdrawing");
    assert_eq!(incident.part, 0);
    let age = incident.age_us.unwrap();
    // If the worker woke late it must decline the packet before seeing
    // the disconnected sink. Neither branch allows a missing witness.
    let code = if age >= 5209 {
        assert_eq!(incident.issue, DriverIssue::Expired);
        "EXPIRED"
    } else {
        assert_eq!(incident.issue, DriverIssue::Io);
        "IO"
    };
    control.mtc.lock().update();
    let basic = control.mtc_command("MTCOUT DIAG 12", 2, sample).unwrap();
    assert!(
        basic.contains("state=LOST generation=1 port=7 lease=1 rate=24"),
        "{basic}"
    );
    assert!(
        basic.ends_with(
            "admitted=1 near=0 part=0 age_us=42 peak_us=42 handoff_us=0 stage=LEASE fault=OUTPUT"
        ),
        "{basic}"
    );
    let more = control
        .mtc_command("MTCOUT DIAG 12 DRIVER", 2, sample)
        .unwrap();
    assert_eq!(
        more,
        format!("{basic} driver={code} driver_part=0 driver_age_us={age}")
    );
    control.stop_mtc();
    let stopped = control
        .mtc_command("MTCOUT DIAG 13 DRIVER", 2, sample)
        .unwrap();
    assert!(
        stopped.ends_with("driver=- driver_part=- driver_age_us=-"),
        "{stopped}"
    );
    assert!(control.mtc.worker.is_none());
}

// Only the in-memory test observer may shorten its wait. The default
// profile, engine frames, admission and delivery deadlines stay unchanged.
const SLICE_US: u64 = 2_000;

fn observer_wait(mode: Option<&str>, guarded: bool, paired: bool) -> Option<u64> {
    match mode {
        None => Some(u64::MAX),
        Some("sliced") if guarded && paired => Some(SLICE_US),
        _ => None,
    }
}

#[test]
fn reader_slice_requires_both_opt_ins_and_does_not_extend_a_frame() {
    for guarded in [true, false] {
        for paired in [true, false] {
            assert_eq!(observer_wait(None, guarded, paired), Some(u64::MAX));
            assert_eq!(
                observer_wait(Some("sliced"), guarded, paired),
                (guarded && paired).then_some(SLICE_US)
            );
            for bad in ["", "SLICED", "1", "2000", "sliced "] {
                assert_eq!(observer_wait(Some(bad), guarded, paired), None);
            }
        }
    }
    for (next, stop, now, expected) in [(12, 20, 5, 7), (22, 9, 5, 4), (25_000, 26_000, 1, 2_000)] {
        assert_eq!(
            reader_timeout(next, stop, now, SLICE_US),
            Duration::from_micros(expected)
        );
        assert_eq!(
            reader_timeout(next, stop, now, u64::MAX),
            Duration::from_micros(next.min(stop) - now)
        );
    }
}

fn reader_timeout(next: u64, stop: u64, now: u64, cap: u64) -> Duration {
    Duration::from_micros((next.min(stop) - now).min(cap))
}

#[derive(Default)]
struct ReaderTiming {
    start: u64,
    requested: u64,
    waits: u64,
    timeouts: u64,
    max_overrun: u64,
    worst: Option<(u64, u64, u64, u64, u64)>,
}

impl ReaderTiming {
    fn delivered(&mut self, index: u64, at: u64, seen: u64) {
        if self
            .worst
            .is_none_or(|(_, _, _, old_at, old_seen)| seen - at > old_seen - old_at)
        {
            self.worst = Some((index, self.start, self.requested, at, seen));
        }
    }
}

struct Capture {
    rx: Receiver<Delivery>,
    epoch: Instant,
    grid: Grid,
    reader: Series,
    late: u64,
    readings: Readings,
    cap: u64,
    timing: ReaderTiming,
}

impl Capture {
    fn receive(&mut self, delivery: Delivery, status: Status, seen: u64) {
        let at = delivery
            .at
            .checked_duration_since(self.epoch)
            .unwrap()
            .as_micros() as u64;
        assert!(at <= seen);
        self.timing.delivered(self.readings.count, at, seen);
        self.reader.push((seen - at) as i64);
        self.late += u64::from(seen >= self.grid.due(self.readings.count) + self.grid.cutoff());
        self.readings
            .receive(self.grid, at, &delivery.bytes, status);
    }

    fn listen(
        &mut self,
        control: &Control,
        listener: &crate::midi_hub::Listener,
        engine: &mut Engine,
        window: u64,
        stop: u64,
        #[cfg(target_os = "macos")] observer: &mut Option<crate::cadence::mach_lab::Trial>,
    ) {
        let mut next = PERIOD;
        let mut report = REPORT;
        loop {
            #[cfg(target_os = "macos")]
            if observer.as_mut().is_some_and(|g| !g.check()) {
                self.readings.error(elapsed(self.epoch), "observer_budget");
                break;
            }
            let now = elapsed(self.epoch);
            if now >= stop || self.readings.loss.is_some() {
                break;
            }
            if now >= next {
                let skipped = (now - next) / PERIOD;
                self.readings.skipped_frames += skipped;
                next += (skipped + 1) * PERIOD;
                let ms = now / 1000;
                engine.drive_with(ms, |_, _, _, _| unreachable!("no cues"));
                listener.observe_mtc(engine, ms);
                let status = self.readings.snapshot(control, self.epoch);
                self.readings.frame(now, Sample::read(engine, ms), status);
                if now >= report && report < window {
                    self.readings.step(now, status);
                    report = (now / REPORT + 1) * REPORT;
                }
                continue;
            }
            let wait = reader_timeout(next, stop, now, self.cap);
            self.timing.start = now;
            self.timing.requested = wait.as_micros() as u64;
            self.timing.waits += 1;
            match self.rx.recv_timeout(wait) {
                Ok(delivery) => {
                    let seen = elapsed(self.epoch);
                    let status = self.readings.snapshot(control, self.epoch);
                    self.receive(delivery, status, seen);
                }
                Err(RecvTimeoutError::Timeout) => {
                    self.timing.timeouts += 1;
                    let late = elapsed(self.epoch).saturating_sub(now + self.timing.requested);
                    self.timing.max_overrun = self.timing.max_overrun.max(late);
                }
                Err(RecvTimeoutError::Disconnected) => {
                    self.readings.error(elapsed(self.epoch), "closed_output");
                    break;
                }
            }
        }
    }
}

#[path = "mtc_segments.rs"]
mod segments;

fn reader_limit() -> u64 {
    for k in [
        "LANTERNE_MTC_DRIVER_IDLE_MS",
        "LANTERNE_MTC_DRIVER_MACH",
        #[cfg(not(target_os = "macos"))]
        "LANTERNE_MTC_STACK",
        "LANTERNE_LAB_RR37",
        #[cfg(not(target_os = "macos"))]
        "LANTERNE_MTC_MACH",
        #[cfg(not(target_os = "macos"))]
        "LANTERNE_MTC_SEM",
    ] {
        assert!(env::var_os(k).is_none(), "remove unused option {k}");
    }
    let reader = env::var_os("LANTERNE_MTC_READER");
    observer_wait(
        reader
            .as_ref()
            .map(|mode| mode.to_str().expect("invalid reader option")),
        env::var("LANTERNE_MTC_STACK").as_deref() == Ok("guarded"),
        env::var("LANTERNE_MTC_MACH").as_deref() == Ok("paired"),
    )
    .expect("sliced observer needs a paired guarded memory trial")
}

#[cfg(target_os = "macos")]
fn quarter_period(grid: Grid) -> Duration {
    Duration::from_nanos((grid.ticks * 1000).div_ceil(3))
}

#[cfg(target_os = "macos")]
fn open_probe(grid: Grid, window: u64) -> (Output, Receiver<Delivery>) {
    match env::var_os("LANTERNE_MTC_STACK") {
        None => mtc_probe::open(),
        Some(s) if s == "guarded" => {
            mtc_probe::open_trial(quarter_period(grid), Duration::from_micros(window))
        }
        _ => panic!("invalid virtual driver option"),
    }
    .unwrap()
}

#[cfg(not(target_os = "macos"))]
fn open_probe(_grid: Grid, _window: u64) -> (Output, Receiver<Delivery>) {
    mtc_probe::open().unwrap()
}

#[cfg(target_os = "macos")]
fn observer_trial(grid: Grid) -> Option<crate::cadence::mach_lab::Trial> {
    let quarter = quarter_period(grid);
    match (
        env::var_os("LANTERNE_MTC_SEM"),
        env::var_os("LANTERNE_MTC_MACH"),
    ) {
        (None, None) => (),
        (Some(s), mode)
            if s == "memory" && mode.as_ref().is_none_or(|m| m == "sender" || m == "paired") =>
        {
            crate::cadence::mach_lab::enable(quarter);
        }
        _ => panic!("expected a standard wake or SEM=memory with optional MACH=sender or paired"),
    }
    crate::cadence::mach_lab::Trial::request("receiver", Some(quarter))
}

#[test]
#[ignore = "MTC timer and MIDI output worker together, only an instrumented virtual target"]
fn through_driver() {
    let cap = reader_limit();
    let rate = rate();
    let window =
        duration(&setting("LANTERNE_MTC_SECONDS", "30")).expect("10..3600 seconds") * 1_000_000;
    let grid = Grid::new(rate);
    let target = grid.expected(window);
    let stop = window.max(grid.due(target - 1) + grid.cutoff());
    let (port, rx) = open_probe(grid, window);
    let (mut control, listener) = pair(Box::new(OnePort(Some(port))));
    assert_eq!(
        control.command(&format!("MIDI OUTPUT 7 {KEY}")).unwrap(),
        "MIDI OUTPUT 7 generation=1"
    );
    let mut engine = Engine::default();
    engine.timeline.command(&["TC", "SEEK", "1"], 0).unwrap();
    engine.timeline.command(&["TC", "PLAY"], 0).unwrap();
    let cmd = format!("MTCOUT START 1 7 1 {KEY} {} 0 2", rate.name());
    let readings = Readings::new(window);
    eprintln!(
        "STACK BEGIN rate={} target={target} window_us={window} cutoff_us={}",
        rate.name(),
        grid.cutoff()
    );
    #[cfg(target_os = "macos")]
    let mut observer = observer_trial(grid);
    let epoch = Instant::now();
    listener.mtc_epoch(epoch);
    control
        .mtc_command(&cmd, 2, Sample::read(&engine, 0))
        .unwrap();
    #[cfg(target_os = "macos")]
    crate::cadence::mach_lab::clear();
    let mut c = Capture {
        rx,
        epoch,
        grid,
        reader: Series::default(),
        cap,
        timing: ReaderTiming::default(),
        late: 0,
        readings,
    };
    c.listen(
        &control,
        &listener,
        &mut engine,
        window,
        stop,
        #[cfg(target_os = "macos")]
        &mut observer,
    );
    // Trial::drop reports to stderr, which can block. Withdraw the sender and
    // read the final deliveries before writing even the first diagnostic.
    let listen_end = elapsed(epoch);
    let (elapsed_us, status, timing, retired) = {
        let mut state = control.mtc.lock();
        let now = elapsed(epoch);
        let status = state.clock.status();
        let retired =
            status.mode != Mode::Lost || state.route.as_ref().is_some_and(|r| r.lease.is_none());
        let timing = state.timing;
        state.stop();
        (now, status, timing, retired)
    };
    control.mtc.kick();
    c.readings.inspect(elapsed_us, status);
    c.timing.start = elapsed_us;
    c.timing.requested = 0;
    while let Ok(delivery) = c.rx.try_recv() {
        c.receive(delivery, status, elapsed(epoch));
    }
    let drain_end = elapsed(epoch);
    #[cfg(target_os = "macos")]
    drop(observer);
    let device = control.targets[&7].device.as_ref().unwrap();
    let output = device.stats();
    let quiet = matches!(
        c.rx.recv_timeout(Duration::from_millis(40)),
        Err(RecvTimeoutError::Timeout)
    ) && !control.sending_mtc()
        && control.mtc.lock().clock.mode() == Mode::Off
        && !device.mtc_leased()
        && device.stats() == output;
    let close = control.command("MIDI OFF OUT 7 1");
    let closed = matches!(
        c.rx.recv_timeout(Duration::from_millis(800)),
        Err(RecvTimeoutError::Disconnected)
    );
    c.readings.step(elapsed(epoch), status);
    let result = Run {
        observations: c.readings,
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
    if let Some(incident) = timing.driver {
        eprintln!(
            "STACK LOSS driver={} part={} check_us={:?}",
            incident.issue.name(),
            incident.part,
            incident.age_us
        );
    }
    eprintln!("STACK STOP exit_us={listen_end} lock_us={elapsed_us} drained_us={drain_end}");
    result.report(grid);
    if let Some((index, start, requested, at, seen)) = c.timing.worst {
        eprintln!("STACK READER cap_us={} waits={} timeouts={} max_overrun_us={} worst_index={index} begin_us={start} request_us={requested} driver_us={at} seen_us={seen}", if c.cap==u64::MAX {0} else {c.cap},c.timing.waits,c.timing.timeouts,c.timing.max_overrun);
    }
    let ok = result.source_ok(grid)
        && result.receiver_ok()
        && quiet
        && retired
        && closed
        && close.is_ok()
        && elapsed_us >= window
        && result.observations.skipped_frames == 0
        && c.late == 0
        && c.reader.n == target;
    eprintln!("STACK END driver_calls={} driver_max_us={} observer_max_us={} observer_late={} skipped_frames={} output={output:?} retired={retired} quiet={quiet} closed={closed} close={close:?} ok={ok}",c.reader.n,result.observations.arrival.max,c.reader.max,c.late,result.observations.skipped_frames);
    assert!(ok, "MTC end-to-end deadlines, delivery or closure");
}
