//! Opt-in fake-port comparison only. No PID, system MIDI identifier or
//! foreign thread handle is accepted. A Permit can cross threads, a Trial cannot.
use super::{Output, Plan, Pulse, CLOSE};
use crate::{mtc_out::WATCHDOG_US, mtc_wait::Gate};
use std::{
    env,
    ffi::OsStr,
    io,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc,
    },
    time::{Duration, Instant},
};

use crate::midi_native::trial::Trial;

type Verdict = Result<(), &'static str>;

fn selection(
    plans: &[Plan],
    mode: Option<&OsStr>,
    semaphore: Option<&OsStr>,
    conflict: bool,
) -> Result<Option<Duration>, &'static str> {
    let Some(mode) = mode else { return Ok(None) };
    if mode != "paired" || semaphore != Some(OsStr::new("driver")) {
        return Err("attendu LANTERNE_MTC_DRIVER_MACH=paired et LANTERNE_MTC_SEM=driver");
    }
    if conflict {
        return Err("retirer LANTERNE_MTC_MACH et LANTERNE_LAB_RR37 du banc du pilote");
    }
    let [plan] = plans else {
        return Err("une seule cadence par essai apparié");
    };
    if plan.start_ms != 0
        || plan.offset_ms != 1
        || !(10_000_000..=3_600_000_000).contains(&plan.end_us)
    {
        return Err("essai temps réel de 10 à 3 600 secondes requis");
    }
    Ok(Some(Duration::from_nanos(
        (plan.ticks() * 1000).div_ceil(3),
    )))
}

fn idle_period(value: Option<&OsStr>, paired: bool) -> Result<Option<Duration>, &'static str> {
    let Some(value) = value else { return Ok(None) };
    if !paired {
        return Err("LANTERNE_MTC_DRIVER_IDLE_MS exige le banc apparié du pilote");
    }
    match value.to_str() {
        Some("1") => Ok(Some(Duration::from_millis(1))),
        Some("2") => Ok(Some(Duration::from_millis(2))),
        _ => Err("LANTERNE_MTC_DRIVER_IDLE_MS attend 1 ou 2"),
    }
}

// The deadline is absolute, including time spent in the last empty turn.
fn bounded(requested: Duration, until: Instant, now: Instant) -> Duration {
    requested.min(until.saturating_duration_since(now))
}

fn allowed(stop: &AtomicBool, expires: Instant, now: Instant) -> Verdict {
    if stop.load(Ordering::Acquire) {
        return Err("autorisation retirée");
    }
    if now >= expires {
        return Err("autorisation expirée");
    }
    Ok(())
}

fn arm(
    role: &'static str,
    period: Duration,
    stop: &AtomicBool,
    expires: Instant,
) -> Result<Trial, &'static str> {
    // Opening may race a cancelled or timed-out worker handshake.
    allowed(stop, expires, Instant::now())?;
    let mut trial = Trial::begin(role, period)?;
    if !trial.check() {
        trial.release()?;
        return Err("activation absente");
    }
    if let Err(e) = allowed(stop, expires, Instant::now()) {
        trial.release()?;
        return Err(e);
    }
    Ok(trial)
}

pub(super) struct Permit {
    idle: Option<Duration>,
    period: Duration,
    expires: Instant,
    stop: Arc<AtomicBool>,
    report: mpsc::SyncSender<Verdict>,
}

impl Permit {
    fn delay(&self, requested: Duration, health: Instant, now: Instant) -> Duration {
        if self.stop.load(Ordering::Acquire) {
            return Duration::ZERO;
        }
        bounded(requested, health.min(self.expires), now)
    }
}

pub(super) struct Driver {
    turns: u64,
    empty: u64,
    permit: Permit,
    trial: Option<Trial>,
}

impl Driver {
    pub(super) fn open(permit: Permit) -> io::Result<Self> {
        let trial =
            arm("driver", permit.period, &permit.stop, permit.expires).map_err(io::Error::other)?;
        Ok(Self {
            permit,
            trial: Some(trial),
            turns: 0,
            empty: 0,
        })
    }

    // Check each Playback turn, including idle turns with no MIDI packet.
    pub(super) fn check(&mut self) -> io::Result<()> {
        let Some(trial) = self.trial.as_mut() else {
            return Ok(());
        };
        if self.permit.idle.is_some() {
            self.turns += 1;
        }
        let result = if !trial.check() {
            Err("garde du pilote interrompue")
        } else if Instant::now() >= self.permit.expires {
            Err("garde du pilote expirée")
        } else if self.permit.stop.load(Ordering::Acquire) {
            Ok(())
        } else {
            return Ok(());
        };
        self.finish(result).map_err(io::Error::other)
    }

    // Only after try_recv returned empty. Admission, shutdown and withdrawal
    // all unpark this same worker. A wake never replaces the next full check.
    pub(super) fn idle(&mut self, health: Instant) -> Option<Duration> {
        self.trial.as_ref()?;
        let requested = self.permit.idle?;
        self.empty += 1;
        Some(self.permit.delay(requested, health, Instant::now()))
    }

    fn finish(&mut self, reason: Verdict) -> Verdict {
        let Some(mut trial) = self.trial.take() else {
            return Ok(());
        };
        let result = trial.release().and(reason);
        let _ = self.permit.report.try_send(result);
        if let Some(period) = self.permit.idle {
            eprintln!(
                "MTC DRIVER IDLE ms={} turns={} empty={}",
                period.as_millis(),
                self.turns,
                self.empty
            );
        }
        result
    }
}

impl Drop for Driver {
    fn drop(&mut self) {
        let _ = self.finish(Err("fil du pilote arrêté avant le retrait"));
    }
}

pub(super) struct Pair {
    measure_idle: bool,
    wake: Option<Pulse>,
    pub(super) gate: Arc<Gate>,
    period: Duration,
    expires: Instant,
    stop: Arc<AtomicBool>,
    report: mpsc::Receiver<Verdict>,
    sender: Option<Trial>,
}

impl Pair {
    pub(super) fn prepare(plans: &[Plan]) -> Result<(Option<Self>, Option<Permit>), &'static str> {
        let period = selection(
            plans,
            env::var_os("LANTERNE_MTC_DRIVER_MACH").as_deref(),
            env::var_os("LANTERNE_MTC_SEM").as_deref(),
            env::var_os("LANTERNE_MTC_MACH").is_some()
                || env::var_os("LANTERNE_LAB_RR37").is_some(),
        )?;
        let idle = idle_period(
            env::var_os("LANTERNE_MTC_DRIVER_IDLE_MS").as_deref(),
            period.is_some(),
        )?;
        let Some(period) = period else {
            return Ok((None, None));
        };
        let gate = Gate::open().ok_or("sémaphore indisponible")?;
        let (tx, report) = mpsc::sync_channel(1);
        let stop = Arc::new(AtomicBool::new(false));
        // This outer bound is for the scopes only. No quarter, driver or
        // reference deadline is calculated from it.
        let expires = Instant::now() + Duration::from_micros(plans[0].stop() + WATCHDOG_US);
        let permit = Permit {
            idle,
            period,
            expires,
            stop: stop.clone(),
            report: tx,
        };
        let pair = Self {
            measure_idle: idle.is_some(),
            wake: None,
            gate,
            period,
            expires,
            stop,
            report,
            sender: None,
        };
        Ok((Some(pair), Some(permit)))
    }

    pub(super) fn start(&mut self, output: &Output) -> Verdict {
        if self.sender.is_some() {
            return Err("garde émetteur déjà active");
        }
        if self.measure_idle {
            let worker = output.worker.as_ref().ok_or("pilote simulé absent")?;
            self.wake = Some(worker.pulse());
        }
        self.sender = Some(arm("sender", self.period, &self.stop, self.expires)?);
        Ok(())
    }

    pub(super) fn check(&mut self) -> bool {
        self.sender.as_mut().is_some_and(Trial::check)
            && Instant::now() < self.expires
            && self.gate.counts()[4] == 0
    }

    fn withdraw(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(pulse) = self.wake.take() {
            pulse.wake();
        }
    }

    // No policy is retained while waiting for the other thread's receipt.
    // This is strictly after withdrawal and before the 40 ms silence check.
    pub(super) fn finish(&mut self) -> bool {
        self.withdraw();
        let sender = self
            .sender
            .take()
            .map_or(Err("garde émetteur absente"), |mut t| {
                t.check();
                t.release()
            });
        let limit = if self.measure_idle {
            bounded(CLOSE, self.expires, Instant::now())
        } else {
            CLOSE
        };
        let worker = receipt(&self.report, limit);
        let counts = self.gate.counts();
        let result = verify(sender, worker, counts, Instant::now() < self.expires);
        eprintln!("MTC DRIVER TANDEM period_ns={} sender={sender:?} driver={worker:?} semaphore={counts:?} result={result:?} ok={}", self.period.as_nanos(), result.is_ok());
        result.is_ok()
    }
}

impl Drop for Pair {
    fn drop(&mut self) {
        self.withdraw();
    }
}

fn receipt(report: &mpsc::Receiver<Verdict>, limit: Duration) -> Verdict {
    match report.recv_timeout(limit) {
        Ok(verdict) => verdict,
        Err(mpsc::RecvTimeoutError::Disconnected) => Err("restitution du pilote non reçue"),
        Err(mpsc::RecvTimeoutError::Timeout) => Err("délai de restitution du pilote dépassé"),
    }
}

fn verify(sender: Verdict, worker: Verdict, counts: [u64; 5], timely: bool) -> Verdict {
    sender?;
    worker?;
    if !timely {
        return Err("durée de garde dépassée");
    }
    if counts[4] != 0 || counts[2] == 0 {
        return Err("attente au sémaphore en erreur ou jamais observée");
    }
    Ok(())
}

#[test]
fn permissions_and_periods_are_specific_to_the_named_bench() {
    use crate::mtc_out::Rate;
    let mode = Some(OsStr::new("paired"));
    let gate = Some(OsStr::new("driver"));
    for (rate, ns) in [
        (Rate::F24, 10_416_667),
        (Rate::F25, 10_000_000),
        (Rate::Drop2997, 8_341_667),
        (Rate::F30, 8_333_334),
    ] {
        let plans = [Plan {
            rate,
            start_ms: 0,
            offset_ms: 1,
            end_us: 10_000_000,
        }];
        assert_eq!(selection(&plans, None, None, false), Ok(None));
        assert_eq!(selection(&plans, None, gate, false), Ok(None));
        assert_eq!(
            selection(&plans, mode, gate, false),
            Ok(Some(Duration::from_nanos(ns)))
        );
        assert!(selection(&plans, mode, gate, true).is_err());
        assert!(selection(&plans, mode, None, false).is_err());
        assert!(selection(&plans, mode, Some(OsStr::new("memory")), false).is_err());
        assert!(selection(&plans, Some(OsStr::new("sender")), gate, false).is_err());
    }
    assert!(selection(&super::SWITCH, mode, gate, false).is_err());
}

#[test]
fn either_missing_or_failed_guard_invalidates_the_result() {
    let valid = [0, 0, 1, 0, 0];
    let failed = Err("restauration non confirmée");
    assert!(verify(Ok(()), Ok(()), valid, true).is_ok());
    assert!(verify(Ok(()), failed, valid, true).is_err());
    assert!(verify(failed, Ok(()), valid, true).is_err());
    assert!(verify(Ok(()), Ok(()), [0; 5], true).is_err());
    assert!(verify(Ok(()), Ok(()), [0, 0, 1, 0, 1], true).is_err());
    assert!(verify(Ok(()), Ok(()), valid, false).is_err());
}

#[test]
fn a_late_opener_cannot_use_a_withdrawn_or_expired_permit() {
    let now = Instant::now();
    let expires = now + Duration::from_nanos(1);
    let stop = AtomicBool::new(false);
    assert_eq!(allowed(&stop, expires, now), Ok(()));
    assert_eq!(
        allowed(&stop, expires, expires),
        Err("autorisation expirée")
    );
    stop.store(true, Ordering::Release);
    assert_eq!(allowed(&stop, expires, now), Err("autorisation retirée"));
}

#[test]
fn a_notice_is_required_from_the_driver_itself() {
    let (sender, receiver) = mpsc::sync_channel(1);
    let read = || receipt(&receiver, Duration::ZERO);
    assert_eq!(read(), Err("délai de restitution du pilote dépassé"));
    sender.try_send(Err("budget CPU dépassé")).unwrap();
    assert_eq!(read(), Err("budget CPU dépassé"));
    sender.try_send(Ok(())).unwrap();
    assert_eq!(read(), Ok(()));
    drop(sender);
    assert_eq!(read(), Err("restitution du pilote non reçue"));
}

#[test]
fn idle_mode_is_exclusive_to_the_paired_driver() {
    assert_eq!(idle_period(None, false), Ok(None));
    assert_eq!(idle_period(None, true), Ok(None));
    for ms in [1, 2] {
        let value = ms.to_string();
        let option = Some(OsStr::new(&value));
        assert!(idle_period(option, false).is_err());
        assert_eq!(
            idle_period(option, true),
            Ok(Some(Duration::from_millis(ms)))
        );
    }
    for value in ["", "0", "01", "3", "1 ", "+1", "memory", "driver"] {
        assert!(idle_period(Some(OsStr::new(value)), true).is_err());
    }
}

#[test]
fn idle_turn_and_receipt_never_request_time_past_their_deadlines() {
    let now = Instant::now();
    let ns = Duration::from_nanos(1);
    let requested = Duration::from_millis(2);
    let expires = now + CLOSE + ns;
    let permit = Permit {
        idle: Some(requested),
        period: Duration::from_nanos(10_416_667),
        expires,
        stop: Arc::new(AtomicBool::new(false)),
        report: mpsc::sync_channel(1).0,
    };
    let delay = |health, at| permit.delay(requested, health, at);
    assert_eq!(delay(expires, now), requested);
    assert_eq!(delay(now + ns, now), ns);
    assert_eq!(delay(now, now), Duration::ZERO);
    assert_eq!(delay(expires + ns, expires - ns), ns);
    assert_eq!(delay(expires + ns, expires), Duration::ZERO);
    assert_eq!(bounded(CLOSE, expires, now), CLOSE);
    assert_eq!(bounded(CLOSE, expires, expires - ns), ns);
    assert_eq!(bounded(CLOSE, expires, expires + ns), Duration::ZERO);
    permit.stop.store(true, Ordering::Release);
    assert_eq!(delay(expires, now), Duration::ZERO);
}
