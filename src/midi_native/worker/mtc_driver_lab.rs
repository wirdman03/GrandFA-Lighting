//! Test-only second MTC bench. A real queued Playback feeds a fake Sender.
//! No endpoint, active wait, retry, or inferred "latest" stamp.
//! Only the macOS tandem harness can request temporary thread policies.
#[cfg(all(test, target_os = "macos"))]
mod tandem;
use super::*;
use crate::{
    midi_native::{MtcLease, Output, Stats},
    midi_stream::{Event, Stream},
    mtc_out::{Clock, Mode, Quarter, Rate, Status},
    time_inputs::{Motion, TimeInputs},
};
use std::{cell::Cell, env, thread::ThreadId};

const LIMIT: Duration = Duration::from_secs(2);

#[derive(Clone, Copy, Debug)]
struct Attempt {
    at: Instant,
    bytes: [u8; 2],
    refused: bool,
}

#[derive(Clone, Copy, Debug)]
struct Delivery {
    ticket: u64,
    due: Instant,
    limit: Duration,
    checked: Option<Instant>,
    attempt: Option<Attempt>,
    done: Instant,
}

pub(in crate::midi_native) struct Log {
    id: ThreadId,
    opened: Instant,
    rows: Vec<Delivery>,
    attempt: Option<Attempt>,
    ack: Option<mpsc::SyncSender<()>>,
}

// Called only for the private sink. Capture the existing age read rather
// than polling the live state from a reader that might run a quarter late.
pub(super) fn deliver<T: Sender>(
    playback: &mut Playback<T>,
    order: Pending,
    now: impl Fn() -> Instant,
) -> io::Result<bool> {
    let (ticket, due, limit) = (order.ticket, order.at, order.clock_age.unwrap());
    let checked = Cell::new(None);
    let result = playback.deliver(order, || {
        let at = now();
        assert!(checked.replace(Some(at)).is_none());
        at
    });
    let done = Instant::now();
    let log = playback.port.mtc_log().unwrap();
    assert!(
        log.rows.len() < log.rows.capacity(),
        "driver trace overflow"
    );
    log.rows.push(Delivery {
        ticket,
        due,
        limit,
        checked: checked.get(),
        attempt: log.attempt.take(),
        done,
    });
    if let Some(tx) = &log.ack {
        tx.try_send(()).unwrap();
    }
    result.map(|_| true)
}

struct Sink {
    log: Log,
    finish: mpsc::SyncSender<Log>,
    refuse: bool,
    #[cfg(target_os = "macos")]
    driver: Option<tandem::Driver>,
}

impl Sender for Sink {
    #[cfg(target_os = "macos")]
    fn mtc_lab_idle(&mut self, health: Instant) -> Option<Duration> {
        self.driver.as_mut()?.idle(health + CHECK)
    }
    #[cfg(target_os = "macos")]
    fn mtc_lab_step(&mut self) -> io::Result<()> {
        if let Some(driver) = self.driver.as_mut() {
            driver.check()?;
        }
        Ok(())
    }
    fn mtc_log(&mut self) -> Option<&mut Log> {
        Some(&mut self.log)
    }
    fn write(&mut self, _: &[u8]) -> io::Result<()> {
        panic!("unexpected MIDI traffic")
    }
    fn write_quarter(&mut self, bytes: &[u8; 2]) -> io::Result<()> {
        let attempt = Attempt {
            at: Instant::now(),
            bytes: *bytes,
            refused: self.refuse,
        };
        assert!(self.log.attempt.replace(attempt).is_none());
        if self.refuse {
            Err(io::ErrorKind::WouldBlock.into())
        } else {
            Ok(())
        }
    }
    fn close(self) -> io::Result<()> {
        assert_eq!(thread::current().id(), self.log.id);
        assert!(self.log.attempt.is_none());
        self.finish.try_send(self.log).unwrap();
        Ok(())
    }
}

fn sink(capacity: usize, ack: Option<mpsc::SyncSender<()>>) -> (Sink, mpsc::Receiver<Log>) {
    let (finish, rx) = mpsc::sync_channel(1);
    let log = Log {
        id: thread::current().id(),
        opened: Instant::now(),
        rows: Vec::with_capacity(capacity),
        attempt: None,
        ack,
    };
    (
        Sink {
            log,
            finish,
            refuse: false,
            #[cfg(target_os = "macos")]
            driver: None,
        },
        rx,
    )
}

fn open(capacity: usize, ack: Option<mpsc::SyncSender<()>>) -> (Output, mpsc::Receiver<Log>) {
    open_driver(
        capacity,
        ack,
        #[cfg(target_os = "macos")]
        None,
    )
}

fn open_driver(
    capacity: usize,
    ack: Option<mpsc::SyncSender<()>>,
    #[cfg(target_os = "macos")] permit: Option<tandem::Permit>,
) -> (Output, mpsc::Receiver<Log>) {
    // Only move the preallocated log and the unarmed permission. A live
    // guard is neither Send nor Sync and belongs to this worker exclusively.
    let (port, rx) = sink(capacity, ack);
    let (mut log, finish, refuse) = (port.log, port.finish, port.refuse);
    let output = Output::with_driver(move || {
        log.id = thread::current().id();
        log.opened = Instant::now();
        Ok(Sink {
            log,
            finish,
            refuse,
            #[cfg(target_os = "macos")]
            driver: permit.map(tandem::Driver::open).transpose()?,
        })
    })
    .unwrap_or_else(|e| panic!("MTC DRIVER END role=driver ok=false error={e}"));
    (output, rx)
}

// Independent absolute grid, in thirds of a microsecond. The reference
// plays at 1x, offset 1 ms for the long test or zero for the switch.
#[derive(Clone, Copy, Debug)]
struct Plan {
    rate: Rate,
    start_ms: u64,
    offset_ms: u64,
    end_us: u64,
}

impl Plan {
    fn ticks(self) -> u64 {
        match self.rate {
            Rate::F24 => 31_250,
            Rate::F25 => 30_000,
            Rate::Drop2997 => 25_025,
            Rate::F30 => 25_000,
        }
    }
    fn first(self) -> u64 {
        ((self.start_ms + self.offset_ms) * 3000).div_ceil(8 * self.ticks()) * 8
    }
    fn due(self, index: u64) -> u64 {
        ((self.first() + index) * self.ticks()).div_ceil(3) - self.offset_ms * 1000
    }
    fn target(self) -> u64 {
        (self.end_us - 1 + self.offset_ms * 1000) * 3 / self.ticks() + 1 - self.first()
    }
    fn cutoff(self) -> u64 {
        self.ticks().div_ceil(6)
    }
    fn stop(self) -> u64 {
        self.end_us.max(self.due(self.target() - 1) + self.cutoff())
    }
}

#[derive(Clone, Copy, Debug)]
struct Admission {
    quarter: Quarter,
    checked: Option<Instant>,
    error: Option<&'static str>,
}

struct Segment {
    plan: Plan,
    ticket: u64,
    admissions: Vec<Admission>,
    status: Status,
    off: Instant,
    pending: bool,
    skipped: u64,
}

fn elapsed(epoch: Instant) -> u64 {
    epoch.elapsed().as_micros() as u64
}

fn submit(lease: &MtcLease, epoch: Instant, q: Quarter, rows: &mut Vec<Admission>) -> bool {
    let mut checked = None;
    let error = lease
        .admit(
            epoch + Duration::from_micros(q.due_us),
            Duration::from_micros(q.timeout_us),
            q.bytes,
            || {
                let now = Instant::now();
                checked = Some(now);
                now
            },
        )
        .err();
    assert!(rows.len() < rows.capacity(), "source trace overflow");
    rows.push(Admission {
        quarter: q,
        checked,
        error,
    });
    error.is_none()
}

fn play(
    output: &Output,
    clock: &mut Clock,
    epoch: Instant,
    plan: Plan,
    last: bool,
    mut rows: Vec<Admission>,
    #[cfg(target_os = "macos")] pair: &mut Option<tandem::Pair>,
) -> Segment {
    #[cfg(target_os = "macos")]
    let gate = pair.as_ref().map(|p| p.gate.clone()).or_else(|| {
        (env::var("LANTERNE_MTC_SEM").as_deref() == Ok("driver"))
            .then(|| crate::mtc_wait::Gate::open().expect("sémaphore de mesure indisponible"))
    });
    let lease = output.mtc_lease().unwrap();
    let ticket = output.queue.state.lease.load(Ordering::SeqCst);
    clock
        .from_render_sample(
            Some(plan.rate),
            plan.start_ms + plan.offset_ms,
            plan.start_ms,
            elapsed(epoch),
        )
        .unwrap();
    let generation = clock.generation();
    let stop = if last { plan.stop() } else { plan.end_us };
    let mut next = plan.start_ms * 1000;
    let mut samples = 0;
    loop {
        #[cfg(target_os = "macos")]
        if pair.as_mut().is_some_and(|p| !p.check()) {
            break;
        }
        let now = elapsed(epoch);
        if !lease.valid() {
            clock.fail(generation);
            break;
        }
        if now >= stop {
            break;
        }
        if now >= next {
            let missed = (now - next) / 25_000;
            samples += 1;
            next += (1 + missed) * 25_000;
            let ms = now / 1000;
            if clock
                .observe(generation, plan.offset_ms + ms, ms * 1000)
                .is_err()
            {
                break;
            }
        }
        if clock
            .poll(elapsed(epoch), |q| submit(&lease, epoch, q, &mut rows))
            .is_err()
        {
            break;
        }
        let wake = clock.deadline_us().unwrap().min(next).min(stop);
        let at = epoch + Duration::from_micros(wake);
        #[cfg(target_os = "macos")]
        if gate.as_ref().is_some_and(|g| g.wait_until(at).is_some()) {
            continue;
        }
        let delay = at.saturating_duration_since(Instant::now());
        if !delay.is_zero() {
            thread::sleep(delay);
        }
    }
    let status = clock.status();
    let pending = lease.retire().is_some();
    let off = Instant::now();
    clock.stop();
    assert!(!lease.valid() && !clock.fail(generation));
    let skipped = (stop - plan.start_ms * 1000).div_ceil(25_000) - samples;
    Segment {
        plan,
        ticket,
        admissions: rows,
        status,
        off,
        pending,
        skipped,
    }
}

// Check clocks and identity independently of the driver counters. A rejected
// admission never consumes a receipt. A missing or stale receipt fails closed.
fn audit(s: &Segment, epoch: Instant, port: &[Delivery], dump: bool) -> bool {
    let p = s.plan;
    let target = p.target();
    let state = s.status;
    let mut peaks = [0; 6];
    let mut stream = Stream::default();
    let mut peer = TimeInputs::default();
    let mut groups = 0;
    let mut invalid = 0;
    let mut admissions_ok = true;
    let mut calls = 0;
    for (i, row) in s.admissions.iter().enumerate() {
        let q = row.quarter;
        let due = epoch + Duration::from_micros(p.due(i as u64));
        let limit = Duration::from_micros(p.cutoff());
        let poll = epoch + Duration::from_micros(q.at_us);
        let entry = port.get(i);
        let attempt = entry.and_then(|d| d.attempt);
        let gate = entry.and_then(|d| d.checked);
        let call = attempt.map(|a| a.at);
        let done = entry.map(|d| d.done);
        let offsets = [Some(poll), row.checked, gate, call, done].map(|v| {
            v.map(|at| {
                if at < due {
                    -(due.duration_since(at).as_nanos() as i128)
                } else {
                    at.duration_since(due).as_nanos() as i128
                }
            })
        });
        for (peak, value) in peaks.iter_mut().zip(offsets) {
            *peak = (*peak).max(value.unwrap_or(0) / 1000);
        }
        let accepted = q.generation == state.generation
            && q.rate == p.rate
            && q.part == (i % 8) as u8
            && q.due_us == p.due(i as u64)
            && q.timeout_us == p.cutoff()
            && row.error.is_none()
            && due <= poll
            && row.checked.is_some_and(|at| at >= poll && at < due + limit);
        admissions_ok &= accepted;
        let mut valid = accepted
            && entry.is_some_and(|d| d.ticket == s.ticket && d.due == due && d.limit == limit);
        if let (Some(queue), Some(check), Some(a), Some(end)) = (row.checked, gate, attempt, done) {
            calls += 1;
            let handoff = check.saturating_duration_since(queue).as_micros() as i128;
            peaks[5] = peaks[5].max(handoff);
            valid &= queue <= check
                && check <= a.at
                && a.at <= end
                && end < due + limit
                && a.at <= s.off
                && !a.refused
                && a.bytes == q.bytes
                && a.bytes[0] == 0xf1
                && a.bytes[1] >> 4 == q.part;
            valid &= stream.push(a.bytes[0]).is_none();
            let position = match stream.push(a.bytes[1]) {
                Some(Event::Quarter(bytes)) => peer.mtc(
                    &bytes,
                    a.at.saturating_duration_since(epoch).as_millis() as u64,
                ),
                _ => Err("invalid quarter".into()),
            };
            if q.part == 7 {
                let expected = (p.first() + i as u64 + 1) * p.ticks() / 3000;
                valid &= position == Ok(Some(expected)) && peer.motion() == Motion::Forward;
                groups += u64::from(valid);
            } else {
                valid &= position == Ok(None);
            }
        } else {
            valid = false;
        }
        if dump || (!valid && invalid < 5) {
            eprintln!("MTC DRIVER ROW generation={} ticket={} index={i} due_us={} offsets_ns={offsets:?} bytes={:02x?} refusal={:?} valid={valid}",
                state.generation, s.ticket, q.due_us, q.bytes, row.error);
        }
        invalid += u64::from(!valid && row.error.is_none());
    }
    let source_ok = admissions_ok
        && state.mode == Mode::Running
        && state.fault.is_none()
        && state.losses == 0
        && state.rate == Some(p.rate)
        && state.observed.is_some_and(|o| o.drift_us == 0)
        && state.max_late_us < p.cutoff()
        && state.sent >= target
        && state.sent == s.admissions.len() as u64
        && s.skipped == 0;
    let driver_ok = state.sent > 0
        && state.sent == port.len() as u64
        && groups == state.sent / 8
        && calls == state.sent
        && invalid == 0
        && !s.pending;
    let ok = source_ok && driver_ok;
    eprintln!("MTC DRIVER SEGMENT rate={} generation={} ticket={} target={target} admitted={} missing={} tail={} dequeued={} calls={calls} groups={groups} invalid={invalid} missing_samples={} state={:?} fault={:?} poll_us={} queue_us={} check_us={} call_us={} done_us={} queue_to_check_us={} end_us={} off_us={} next_us={:?} pending={} source_ok={source_ok} driver_ok={driver_ok} ok={ok}",
        p.rate.name(),state.generation, s.ticket, state.sent, target.saturating_sub(state.sent),
        state.sent.saturating_sub(target), port.len(), s.skipped, state.mode, state.fault,
        state.max_late_us, peaks[1], peaks[2], peaks[3], peaks[4], peaks[5],
        p.end_us, s.off.duration_since(epoch).as_micros(), state.deadline_us, s.pending);
    ok
}

// The normal controls keep both threads ordinary. The binary's own timer
// is not involved and the sole output is always the private fake Sink.
fn run(plans: &[Plan], dump: bool) {
    #[cfg(not(target_os = "macos"))]
    assert!(
        env::var_os("LANTERNE_MTC_DRIVER_MACH").is_none()
            && env::var_os("LANTERNE_MTC_DRIVER_IDLE_MS").is_none(),
        "macOS requis"
    );
    let capacity = |p: &Plan| p.target() as usize + 2;
    let mut segments = Vec::with_capacity(plans.len());
    let buffers: Vec<_> = plans
        .iter()
        .map(|p| Vec::with_capacity(capacity(p)))
        .collect();
    #[cfg(target_os = "macos")]
    let (mut pair, permit) = tandem::Pair::prepare(plans)
        .unwrap_or_else(|e| panic!("MTC DRIVER END ok=false error={e}"));
    let open_start = Instant::now();
    let (output, rx) = open_driver(
        plans.iter().map(capacity).sum(),
        None,
        #[cfg(target_os = "macos")]
        permit,
    );
    let opened = Instant::now();
    #[cfg(target_os = "macos")]
    if let Some(p) = pair.as_mut() {
        if let Err(e) = p.start(&output) {
            p.finish();
            let _ = output.close();
            panic!("MTC DRIVER END role=sender ok=false error={e}");
        }
    }
    let state = output.queue.state.clone();
    let mut clock = Clock::default();
    let epoch = Instant::now();
    for (&plan, rows) in plans.iter().zip(buffers) {
        let s = play(
            &output,
            &mut clock,
            epoch,
            plan,
            segments.len() + 1 == plans.len(),
            rows,
            #[cfg(target_os = "macos")]
            &mut pair,
        );
        let stopped = s.status.mode != Mode::Running || s.pending || output.mtc_leased();
        segments.push(s);
        if stopped {
            break;
        }
    }
    let retired = !output.leased() && !output.mtc_leased();
    let before = output.stats();
    let mut ok = segments.len() == plans.len();
    #[cfg(target_os = "macos")]
    if let Some(mut p) = pair {
        ok &= p.finish();
    }
    thread::sleep(Duration::from_millis(40));
    let closed = output.close();
    let log = rx.recv_timeout(LIMIT).unwrap();
    let stats = state.stats();
    let quiet = retired && stats == before && closed.is_ok();
    let mut sent = 0;
    let mut left = log.rows.as_slice();
    let mut prior = 0;
    for (i, s) in segments.iter().enumerate() {
        let n = left.iter().take_while(|row| row.ticket == s.ticket).count();
        let (rows, rest) = left.split_at(n);
        left = rest;
        ok &= audit(s, epoch, rows, dump);
        ok &= s.ticket > prior && s.status.generation == (i + 1) as u64;
        sent += s.status.sent;
        prior = s.ticket;
    }
    ok &= quiet
        && left.is_empty()
        && log.id != thread::current().id()
        && stats
            == Stats {
                packets: sent,
                bytes: sent * 2,
                dropped: 0,
                errors: 0,
            };
    eprintln!("MTC DRIVER END spawn_us={} ready_us={} rows={} unmatched={} stats={stats:?} retired={retired} quiet={quiet} close={closed:?} ok={ok}",
        log.opened.duration_since(open_start).as_micros(), opened.duration_since(open_start).as_micros(),
        log.rows.len(), left.len());
    assert!(ok, "MTC driver verification failed");
}

const SWITCH: [Plan; 2] = [
    Plan {
        rate: Rate::F25,
        start_ms: 0,
        offset_ms: 0,
        end_us: 131_000,
    },
    Plan {
        rate: Rate::F30,
        start_ms: 131,
        offset_ms: 0,
        end_us: 265_000,
    },
];

#[test]
#[ignore = "short wall-clock MTC 25 -> OFF -> 30 with a queued fake port"]
fn switch() {
    run(&SWITCH, true);
}

#[test]
#[ignore = "wall-clock MTC with a queued fake port, 10 to 3600 seconds"]
fn realtime() {
    let value = |key, default: &str| match env::var(key) {
        Ok(v) => v,
        Err(env::VarError::NotPresent) => default.to_owned(),
        Err(e) => panic!("{key}: {e}"),
    };
    let rate = value("LANTERNE_MTC_RATE", "25").parse::<Rate>().unwrap();
    let raw = value("LANTERNE_MTC_SECONDS", "30");
    assert!(raw.len() <= 4 && raw.bytes().all(|b| b.is_ascii_digit()));
    let seconds = raw.parse::<u64>().unwrap();
    assert!((10..=3600).contains(&seconds));
    let dump = match value("LANTERNE_MTC_DRIVER_LOG", "0").as_str() {
        "0" => false,
        "1" => true,
        _ => panic!("LANTERNE_MTC_DRIVER_LOG=0|1"),
    };
    let plan = Plan {
        rate,
        start_ms: 0,
        offset_ms: 1,
        end_us: seconds * 1_000_000,
    };
    eprintln!(
        "MTC DRIVER BEGIN rate={} seconds={seconds} target={} cutoff_us={}",
        rate.name(),
        plan.target(),
        plan.cutoff()
    );
    run(&[plan], dump);
}

mod checks;
mod recovery;
