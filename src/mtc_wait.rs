//! Short, interruptible sleeps for the macOS MIDI experiments. No thread policy.
//! A signal is a hint only. The caller always rechecks its authoritative channel.
use std::{
    sync::{
        atomic::{AtomicBool, AtomicU64, Ordering},
        Arc,
    },
    time::{Duration, Instant},
};

#[repr(C)]
struct Span {
    secs: u32,
    ns: i32,
}
unsafe extern "C" {
    static mach_task_self_: u32;
    fn semaphore_create(task: u32, port: *mut u32, policy: i32, value: i32) -> i32;
    fn semaphore_destroy(task: u32, port: u32) -> i32;
    fn semaphore_signal(port: u32) -> i32;
    fn semaphore_timedwait(port: u32, timeout: Span) -> i32;
}

pub(crate) struct Gate {
    port: u32,
    pending: AtomicBool,
    signals: AtomicU64,
    hits: AtomicU64,
    timeouts: AtomicU64,
    interruptions: AtomicU64,
    errors: AtomicU64,
}
impl Gate {
    pub(crate) fn open() -> Option<Arc<Self>> {
        let mut port = 0;
        // SAFETY: private task, FIFO, initial count zero. The Arc is the sole owner.
        if unsafe { semaphore_create(mach_task_self_, &mut port, 0, 0) } != 0 || port == 0 {
            return None;
        }
        Some(Arc::new(Self {
            port,
            pending: AtomicBool::new(false),
            signals: AtomicU64::default(),
            hits: AtomicU64::default(),
            timeouts: AtomicU64::default(),
            interruptions: AtomicU64::default(),
            errors: AtomicU64::default(),
        }))
    }
    pub(crate) fn notify(&self) {
        if !self.pending.swap(true, Ordering::AcqRel) {
            self.signals.fetch_add(1, Ordering::Relaxed);
            // SAFETY: caller owns a reference for this entire nonblocking system call.
            if unsafe { semaphore_signal(self.port) } != 0 {
                self.errors.fetch_add(1, Ordering::Relaxed);
                self.pending.store(false, Ordering::Release);
            }
        }
    }
    pub(crate) fn wait_until(&self, at: Instant) -> Option<(Duration, Duration)> {
        const LIMIT: Duration = Duration::from_millis(11);
        if self.errors.load(Ordering::Acquire) != 0 {
            return None;
        }
        let delay = at.saturating_duration_since(Instant::now());
        if delay.is_zero() || delay > LIMIT {
            return None;
        }
        let span = Span {
            secs: 0,
            ns: delay.subsec_nanos() as i32,
        };
        // SAFETY: first and only waiter on a private semaphore that is live
        // throughout this call. At most 11 ms requested, no spinning.
        let rc = unsafe { semaphore_timedwait(self.port, span) };
        let late = Instant::now().saturating_duration_since(at);
        match rc {
            0 => {
                self.pending.store(false, Ordering::Release);
                self.hits.fetch_add(1, Ordering::Relaxed);
            }
            49 => {
                self.timeouts.fetch_add(1, Ordering::Relaxed);
            }
            14 => {
                self.interruptions.fetch_add(1, Ordering::Relaxed);
            }
            _ => {
                self.errors.fetch_add(1, Ordering::Relaxed);
                return None;
            }
        }
        Some((delay, late))
    }
    pub(crate) fn counts(&self) -> [u64; 5] {
        [
            &self.signals,
            &self.hits,
            &self.timeouts,
            &self.interruptions,
            &self.errors,
        ]
        .map(|v| v.load(Ordering::Relaxed))
    }
}
impl Drop for Gate {
    fn drop(&mut self) {
        // SAFETY: last owner, no pending calls or waiters.
        let rc = unsafe { semaphore_destroy(mach_task_self_, self.port) };
        eprintln!(
            "MTC SEM signals={} hits={} timeouts={} interrupted={} errors={} release={}",
            self.signals.load(Ordering::Relaxed),
            self.hits.load(Ordering::Relaxed),
            self.timeouts.load(Ordering::Relaxed),
            self.interruptions.load(Ordering::Relaxed),
            self.errors.load(Ordering::Relaxed),
            rc
        );
    }
}

#[test]
fn short_clock_signal_coalesces_and_does_not_hold_long_waits() {
    let gate = Gate::open().unwrap();
    for _ in 0..16 {
        gate.notify();
    }
    assert_eq!(gate.counts()[0], 1);
    assert!(gate
        .wait_until(Instant::now() + Duration::from_secs(1))
        .is_none());
    assert!(gate
        .wait_until(Instant::now() + Duration::from_millis(10))
        .is_some());
    assert_eq!(gate.counts(), [1, 1, 0, 0, 0]);
    assert!(gate.wait_until(Instant::now()).is_none());
    assert!(gate
        .wait_until(Instant::now() + Duration::from_millis(2))
        .is_some());
    let counts = gate.counts();
    assert_eq!(counts[2] + counts[3], 1);
    assert_eq!(counts[4], 0);
}
