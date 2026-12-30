//! The ordinary worker uses park_timeout and its sticky token. A separate
//! clock may be compared on a single traced local output on macOS. On any
//! fault, keep processing mail with the ordinary worker and report the
//! comparison as failed. Do not re-enable a test if a socket was shared.
#[cfg(target_os = "macos")]
use super::{trace, Arc, AtomicBool, Ordering};
use super::{Duration, Instant, Lane};
use std::thread;

#[derive(Clone, Default)]
pub(super) struct Trigger {
    #[cfg(target_os = "macos")]
    native: Option<Arc<Alarm>>,
}

impl Trigger {
    pub(super) fn bind(self, thread: thread::Thread) -> Notifier {
        Notifier(thread, self)
    }
}

#[derive(Clone)]
pub(super) struct Notifier(thread::Thread, Trigger);

impl std::fmt::Debug for Notifier {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_tuple("Notifier").field(&self.0).finish()
    }
}

impl Notifier {
    pub(super) fn id(&self) -> thread::ThreadId {
        self.0.id()
    }
    pub(super) fn unpark(&self) {
        #[cfg(target_os = "macos")]
        if let Some(alarm) = &self.1.native {
            if alarm.enabled.load(Ordering::Acquire) {
                if alarm.signal.post_checked() {
                    // If the worker has handed off to ordinary parking while
                    // posting, also leave a token for its next iteration.
                    if alarm.enabled.load(Ordering::Acquire) {
                        return;
                    }
                } else {
                    alarm.fault.store(true, Ordering::Release);
                }
            }
        }
        #[cfg(not(target_os = "macos"))]
        let _ = &self.1;
        self.0.unpark()
    }
}

#[derive(Default)]
pub(super) struct Wait {
    #[cfg(target_os = "macos")]
    trial: Option<Trial>,
}

// The delay was budgeted at begin. A slow scan or a descheduled thread
// must not add an entire extra relative sleep on top of the time spent.
pub(super) fn remaining(begin: Instant, budget: Duration, now: Instant) -> Duration {
    budget.saturating_sub(now.saturating_duration_since(begin))
}

impl Wait {
    pub(super) fn new(lane: &Lane) -> (Self, Trigger) {
        #[cfg(target_os = "macos")]
        if let Some(request) = std::env::var_os("LANTERNE_LAB_DMX_CLOCK") {
            if let Some(trial) = Trial::new(lane, &request) {
                let native = Some(trial.alarm.clone());
                return (Self { trial: Some(trial) }, Trigger { native });
            }
        }
        #[cfg(not(target_os = "macos"))]
        let _ = lane;
        (Self::default(), Trigger::default())
    }

    pub(super) fn observe(&mut self) {
        #[cfg(target_os = "macos")]
        if let Some(t) = &mut self.trial {
            t.clock.observe();
            if t.alarm.fault.load(Ordering::Acquire) {
                self.trial = None;
            }
        }
    }

    pub(super) fn edit(&mut self) {
        #[cfg(target_os = "macos")]
        if let Some(t) = &mut self.trial {
            if t.attached {
                t.error = 3;
                self.trial = None;
            } else {
                t.attached = true;
            }
        }
    }

    pub(super) fn pause(&mut self, begin: Instant, delay: Duration) {
        #[cfg(target_os = "macos")]
        if let Some(t) = &mut self.trial {
            t.waits = t.waits.saturating_add(1);
            if t.clock.pause(begin + delay).is_err() {
                t.error = 4;
                self.trial = None;
                // The next loop must check stop, orders and mail again
                // before any ordinary park.
            }
            return;
        }
        let delay = remaining(begin, delay, Instant::now());
        if !delay.is_zero() {
            thread::park_timeout(delay);
        }
    }
}

#[cfg(target_os = "macos")]
struct Alarm {
    signal: crate::cadence::Wake,
    fault: AtomicBool,
    enabled: AtomicBool,
}

#[cfg(target_os = "macos")]
struct Trial {
    requested: u64,
    probe: Arc<trace::Probe>,
    alarm: Arc<Alarm>,
    clock: crate::cadence::DatagramClock,
    waits: u64,
    error: u64,
    attached: bool,
}

#[cfg(target_os = "macos")]
impl Trial {
    fn new(lane: &Lane, request: &std::ffi::OsStr) -> Option<Self> {
        let requested = match request.to_str()? {
            "queue" => 1,
            "address" => 2,
            _ => return None,
        };
        if lane.cfg.span() != 1 {
            return None;
        }
        // A probe is only assigned to an explicitly traced unicast output
        // with both sender and destination on the loopback interface.
        let probe = lane.trace.as_ref()?.clone();
        let Some(clock) = crate::cadence::DatagramClock::new(requested == 2) else {
            let _ = probe.clock.set([requested, 0, 1, 0]);
            return None;
        };
        let alarm = Arc::new(Alarm {
            signal: clock.wake(),
            fault: AtomicBool::new(false),
            enabled: AtomicBool::new(true),
        });
        Some(Self {
            requested,
            probe,
            alarm,
            clock,
            waits: 0,
            error: 0,
            attached: false,
        })
    }
}

#[cfg(target_os = "macos")]
impl Drop for Trial {
    fn drop(&mut self) {
        self.alarm.enabled.store(false, Ordering::Release);
        let error = if self.alarm.fault.load(Ordering::Acquire) {
            2
        } else if !self.attached || thread::panicking() {
            5
        } else {
            self.error
        };
        let _ = self
            .probe
            .clock
            .set([self.requested, self.requested, error, self.waits]);
    }
}

#[cfg(all(test, target_os = "macos"))]
mod tests {
    use super::*;
    use crate::net_dmx::{tests::config, Protocol};

    fn local() -> Lane {
        let mut cfg = config(Protocol::Art, false);
        cfg.local = "127.0.0.1:41010".parse().unwrap();
        cfg.peer = "127.0.0.1:41011".parse().unwrap();
        cfg.last = cfg.first;
        let registry = trace::Registry::new();
        let mut lane = Lane::new(cfg, None, Instant::now());
        lane.trace = registry.prepare(&lane, 1);
        lane
    }

    #[test]
    fn native_posts_before_a_wait_are_delivered_without_changing_the_mail() {
        let lane = local();
        let first = Trial::new(&lane, "queue".as_ref()).unwrap();
        let alarm = first.alarm.clone();
        let mut w = Wait { trial: Some(first) };
        let target = Trigger {
            native: Some(alarm.clone()),
        }
        .bind(thread::current());
        w.edit();
        for _ in 0..16 {
            w.observe();
            target.unpark();
            let start = Instant::now();
            w.pause(start, Duration::from_secs(2));
            assert!(start.elapsed() < Duration::from_secs(1));
        }
        assert!(alarm.enabled.load(Ordering::Acquire));
        drop(w);
        assert!(!alarm.enabled.load(Ordering::Acquire));
        assert_eq!(lane.trace.unwrap().clock.get(), Some(&[1, 1, 0, 16]));
    }

    #[test]
    fn a_failed_post_is_reported_and_retires_before_the_next_order() {
        let lane = local();
        let t = Trial::new(&lane, "queue".as_ref()).unwrap();
        let alarm = t.alarm.clone();
        let mut w = Wait { trial: Some(t) };
        w.edit();
        alarm.fault.store(true, Ordering::Release);
        w.observe();
        assert!(w.trial.is_none());
        assert!(!alarm.enabled.load(Ordering::Acquire));
        assert_eq!(lane.trace.unwrap().clock.get(), Some(&[1, 1, 2, 0]));
        let fallback = Trigger {
            native: Some(alarm),
        }
        .bind(thread::current());
        fallback.unpark();
        let start = Instant::now();
        w.pause(start, Duration::from_secs(2));
        assert!(start.elapsed() < Duration::from_secs(1));
    }

    #[test]
    fn unavailable_or_unrequested_must_never_be_certified_as_native() {
        let mut lane = local();
        assert!(Trial::new(&lane, "auto".as_ref()).is_none());
        assert!(lane.trace.take().unwrap().clock.get().is_none());
        assert!(Trial::new(&lane, "queue".as_ref()).is_none());
    }
}
