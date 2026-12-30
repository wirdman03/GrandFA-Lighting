//! A second, optional deadline witness. A very small, isolated Mach thread
//! samples the frame grid. It cannot render, replay a frame, alter the show,
//! perform I/O beyond waking the renderer, or change another thread's policy.
//! One extra notification at most per period, even after a suspension.
use super::{mach_absolute_time, mach_timebase_info, Scale, Wake};
use crate::cadence::{periods, Duration, Instant, PERIOD};
use std::{
    sync::{
        atomic::{AtomicBool, AtomicU64, Ordering::Relaxed},
        Arc,
    },
    thread::{self, JoinHandle},
};

const GRACE: Duration = Duration::from_micros(600);
const POLICY: i32 = 2;
const INVALID_CLOCK: u64 = 0x1_0000_0000;
const NO_WORKER: u64 = INVALID_CLOCK + 1;
const SIGNAL_ERROR: u64 = INVALID_CLOCK + 2;
const NO_PORT: u64 = INVALID_CLOCK + 3;

unsafe extern "C" {
    fn pthread_self() -> *mut std::ffi::c_void;
    fn pthread_mach_thread_np(thread: *mut std::ffi::c_void) -> u32;
    fn thread_policy_set(thread: u32, flavor: i32, data: *mut i32, count: u32) -> i32;
    fn mach_wait_until(ticks: u64) -> i32;
}

// Four 32-bit integers per mach/thread_policy.h. The computation is
// exactly half the constraint (XNU would round smaller requests up).
// XNU can ignore preemptible and can deny or revoke the policy.
fn policy(scale: Scale) -> Option<[i32; 4]> {
    let ticks = |span| {
        i32::try_from(scale.project(0, 0, span).0?)
            .ok()
            .filter(|&n| n > 0)
    };
    let period = ticks(PERIOD)?;
    let quantum = ticks(Duration::from_micros(500))?;
    let constraint = ticks(Duration::from_millis(1))?;
    (quantum < constraint && constraint < period).then_some([period, quantum, constraint, 1])
}

#[derive(Default)]
struct State {
    stop: AtomicBool,
    active: AtomicBool,
    error: AtomicU64,
    rendered: AtomicU64,
    samples: AtomicU64,
    late_periods: AtomicU64,
    worst: AtomicU64,
    notices: AtomicU64,
}

pub(super) struct Watch {
    state: Arc<State>,
    thread: Option<JoinHandle<()>>,
}

impl Watch {
    pub(super) fn new(start: Instant, queue: Wake) -> Self {
        let state = Arc::new(State::default());
        let worker = state.clone();
        let task = thread::Builder::new()
            .name("Lanterne cadence".into())
            .spawn(move || {
                if let Err(error) = run(start, &queue, &worker) {
                    worker.error.store(error, Relaxed);
                }
                worker.active.store(false, Relaxed);
                // No user work follows. The policy dies with this one thread.
            })
            .ok();
        if task.is_none() {
            state.error.store(NO_WORKER, Relaxed);
        }
        Self {
            state,
            thread: task,
        }
    }
    pub(super) fn acknowledge(&self, elapsed: Duration) {
        self.state.rendered.store(periods(elapsed), Relaxed);
    }
    pub(super) fn report(&self) -> [u64; 7] {
        let s = &self.state;
        [
            1,
            u64::from(s.active.load(Relaxed)),
            s.error.load(Relaxed),
            s.samples.load(Relaxed),
            s.late_periods.load(Relaxed),
            s.worst.load(Relaxed),
            s.notices.load(Relaxed),
        ]
    }
}

impl Drop for Watch {
    fn drop(&mut self) {
        self.state.stop.store(true, Relaxed);
        if let Some(handle) = self.thread.take() {
            let _ = handle.join();
        }
    }
}

fn target(index: u64) -> Option<Duration> {
    // 40 Hz, integral period in milliseconds. Use u64 to cover > 3 years.
    Some(Duration::from_millis(index.checked_mul(PERIOD.as_millis() as u64)?).saturating_add(GRACE))
}

fn observed(index: u64, elapsed: Duration) -> Option<(u64, u64, u64)> {
    let diff = elapsed.checked_sub(target(index)?)?;
    let skipped = periods(diff);
    let due = index.checked_add(skipped)?;
    let delay = diff.as_micros().min(u128::from(u64::MAX)) as u64;
    Some((due, skipped, delay))
}

fn run(start: Instant, queue: &Wake, state: &State) -> Result<(), u64> {
    if !queue.notice(true) {
        return Err(SIGNAL_ERROR);
    }
    let mut scale = Scale::default();
    // SAFETY: the structure holds the two u32 fields of mach_timebase_info.
    if unsafe { mach_timebase_info(&mut scale) } != 0 {
        return Err(INVALID_CLOCK);
    }
    let mut params = policy(scale).ok_or(INVALID_CLOCK)?;
    // SAFETY: borrowed Mach port for this thread only. No port allocation,
    // no change to the parent or a driver. The parameter buffer lives
    // through this synchronous call, with four Mach integer_t words.
    let port = unsafe { pthread_mach_thread_np(pthread_self()) };
    if port == 0 {
        return Err(NO_PORT);
    }
    let result = unsafe { thread_policy_set(port, POLICY, params.as_mut_ptr(), 4) };
    if result != 0 {
        return Err(u64::from(result as u32));
    }
    state.active.store(true, Relaxed);
    let mut index = 1;
    let mut interruptions: u8 = 0;
    while !state.stop.load(Relaxed) {
        let goal = target(index).ok_or(INVALID_CLOCK)?;
        // SAFETY: independent monotonic samples, never convert an Instant
        // into an integer. On an invalid pair the primary remains in use.
        let before = unsafe { mach_absolute_time() };
        let elapsed = start.elapsed();
        let after = unsafe { mach_absolute_time() };
        if elapsed < goal {
            let (deadline, _) = scale.project(before, after, goal - elapsed);
            let Some(ticks) = deadline else {
                // A suspension during sampling does not disable the clock.
                interruptions = interruptions.saturating_add(1);
                if interruptions > 3 {
                    return Err(INVALID_CLOCK);
                }
                continue;
            };
            // SAFETY: one nonnegative absolute monotonic deadline less
            // than one period away, apart from the first grace interval.
            let result = unsafe { mach_wait_until(ticks as u64) };
            if result == 14 && interruptions < 3 {
                interruptions += 1; // KERN_ABORTED
                continue;
            }
            if result != 0 {
                return Err(u64::from(result as u32));
            }
        }
        if state.stop.load(Relaxed) {
            break;
        }
        let Some((due, skipped, delay)) = observed(index, start.elapsed()) else {
            interruptions = interruptions.saturating_add(1);
            if interruptions > 3 {
                return Err(INVALID_CLOCK);
            }
            continue;
        };
        interruptions = 0;
        state.worst.fetch_max(delay, Relaxed);
        state.samples.fetch_add(1, Relaxed);
        state.late_periods.fetch_add(skipped, Relaxed);
        if state.rendered.load(Relaxed) < due {
            // Wake the waiting consumer, which checks its own clock.
            if !queue.notice(false) {
                return Err(SIGNAL_ERROR);
            }
            state.notices.fetch_add(1, Relaxed);
        }
        index = due.checked_add(1).ok_or(INVALID_CLOCK)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn converts_the_budget_and_rejects_unrepresentable_policies() {
        assert_eq!(
            policy(Scale {
                numer: 125,
                denom: 3
            }),
            Some([600000, 12000, 24000, 1])
        );
        assert_eq!(
            policy(Scale { numer: 1, denom: 1 }),
            Some([25000000, 500000, 1000000, 1])
        );
        assert_eq!(policy(Scale::default()), None);
        assert_eq!(
            policy(Scale {
                numer: 1,
                denom: u32::MAX
            }),
            None
        );
        assert_eq!(
            policy(Scale {
                numer: u32::MAX,
                denom: 1
            }),
            None
        );
    }

    #[test]
    fn report_first_late_deadline_but_wake_once_for_current_grid() {
        let goal = target(1).unwrap();
        assert_eq!(goal, Duration::from_micros(25_600));
        assert_eq!(observed(1, goal - Duration::from_nanos(1)), None);
        assert_eq!(observed(1, goal), Some((1, 0, 0)));
        assert_eq!(observed(1, goal + PERIOD), Some((2, 1, 25_000)));
        assert_eq!(
            observed(1, goal + PERIOD * 10 + Duration::from_micros(31)),
            Some((11, 10, 250_031))
        );
        let day = 24 * 3600 * 40;
        assert_eq!(observed(day, target(day).unwrap()), Some((day, 0, 0)));
        assert_eq!(target(u64::MAX), None);
    }
}
