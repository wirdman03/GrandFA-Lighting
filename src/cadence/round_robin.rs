//! Experimental, disabled by default. Darwin SCHED_RR is a fixed user
//! priority, distinct from Mach's time-constraint policy. Only the caller
//! is affected. No task policy, timer resolution or device is changed.
use std::{
    ffi::{c_void, OsStr},
    time::{Duration, Instant},
};
const OTHER: i32 = 1;
const RR: i32 = 2;
const PRIORITY: i32 = 37;
const THREAD_EXTENDED_INFO: u32 = 5;
const CPU: i32 = 16;
const PERIOD: Duration = Duration::from_millis(250);
const BUDGET_NS: u64 = 50_000_000;
const CHECK: Duration = Duration::from_millis(10);

#[derive(Default)]
#[repr(C)]
struct Param {
    priority: i32,
    opaque: [u8; 4],
}

#[repr(C)]
#[derive(Default)]
struct Info {
    user: u64,
    system: u64,
    cpu: i32,
    policy: i32,
    state: i32,
    flags: i32,
    sleep: i32,
    current: i32,
    base: i32,
    maximum: i32,
    name: [[u8; 32]; 2],
}

const _: () = {
    assert!(std::mem::size_of::<Info>() == 112);
    assert!(std::mem::offset_of!(Info, base) == 40);
    assert!(std::mem::size_of::<Param>() == 8);
};

unsafe extern "C" {
    fn pthread_self() -> *mut c_void;
    fn pthread_mach_thread_np(thread: *mut c_void) -> u32;
    fn pthread_getschedparam(thread: *mut c_void, policy: *mut i32, value: *mut Param) -> i32;
    fn pthread_setschedparam(thread: *mut c_void, policy: i32, value: *const Param) -> i32;
    fn thread_info(thread: u32, flavor: u32, data: *mut i32, count: *mut u32) -> i32;
    fn clock_gettime_nsec_np(clock: i32) -> u64;
}

fn read() -> Option<Info> {
    let mut info = Info::default();
    let size = (std::mem::size_of::<Info>() / 4) as u32;
    let mut count = size;
    // SAFETY: the port is borrowed for the caller, the aligned storage
    // spans exactly count integer_t words and lives through the call.
    let result = unsafe {
        let port = pthread_mach_thread_np(pthread_self());
        thread_info(
            port,
            THREAD_EXTENDED_INFO,
            (&mut info as *mut Info).cast(),
            &mut count,
        )
    };
    (result == 0 && count == size).then_some(info)
}
pub(super) fn cpu() -> u64 {
    // SAFETY: CLOCK_THREAD_CPUTIME_ID, in ns on this thread only.
    unsafe { clock_gettime_nsec_np(CPU) }
}

#[derive(Default)]
struct Window {
    first: u64,
    peak: u64,
}
impl Window {
    fn measure(&mut self, now: u64, elapsed: Duration) -> bool {
        let Some(delta) = now.checked_sub(self.first) else {
            return false;
        };
        self.peak = self.peak.max(delta);
        if elapsed >= PERIOD {
            self.first = now;
        }
        delta <= BUDGET_NS
    }
}

#[derive(Default)]
pub(super) struct Policy {
    prior: Param,
    owner: usize,
    requested: bool,
    active: bool,
    error: u32,
    restore_error: u32,
    checks: u64,
    window: Window,
    last: Option<(Instant, Instant)>,
}
impl Policy {
    pub(super) fn request(&mut self, mode: &str) {
        if self.requested
            || std::env::var_os("LANTERNE_LAB_RR37").as_deref() != Some(OsStr::new(mode))
        {
            return;
        }
        self.requested = true;
        self.start();
    }
    fn start(&mut self) {
        let mut kind = 0;
        // SAFETY: both calls affect only the caller and the parameter
        // records use the Darwin pthread/sched.h layout for both ABIs.
        let thread = unsafe { pthread_self() };
        if unsafe { pthread_getschedparam(thread, &mut kind, &mut self.prior) } != 0
            || kind != OTHER
            || !read().is_some_and(|i| i.policy == OTHER && i.maximum >= PRIORITY)
        {
            self.error = 1001;
            return;
        }
        let target = Param {
            priority: PRIORITY,
            ..Param::default()
        };
        let rc = unsafe { pthread_setschedparam(thread, RR, &target) };
        if rc != 0 {
            self.error = rc as u32;
            return;
        }
        // Record which caller actually opted in. A Pacer can move to the
        // timer thread during startup, before requesting any policy.
        self.owner = thread as usize;
        self.active = true;
        if !self.verify() {
            self.revert(1002);
            return;
        }
        let now = Instant::now();
        self.last = Some((now, now));
        self.window.first = cpu();
        if self.window.first == 0 {
            self.revert(1006);
        }
    }
    fn verify(&mut self) -> bool {
        self.checks = self.checks.saturating_add(1);
        read().is_some_and(|i| i.policy == RR && i.base == PRIORITY)
    }
    pub(super) fn finish(&mut self) -> [u64; 6] {
        // Preserve evidence of the state *before* the restore, but publish
        // the result of that restore. An earlier failure stays a failure.
        let mut stats = self.stats();
        if self.active {
            self.revert(0);
        }
        stats[3] = self.restore_error.into();
        stats
    }
    fn revert(&mut self, reason: u32) {
        self.last = None;
        self.error = reason;
        // SAFETY: only the caller that saved its own standard scheduling
        // parameters may restore them. Never apply them to a new thread.
        let thread = unsafe { pthread_self() };
        if thread as usize != self.owner {
            self.restore_error = 1005;
            self.active = false;
            return;
        }
        // SAFETY: prior is a valid, initialized Darwin sched_param.
        let rc = unsafe { pthread_setschedparam(thread, OTHER, &self.prior) };
        self.restore_error = if rc != 0 {
            rc as u32
        } else if read().is_none_or(|i| i.policy != OTHER) {
            1003
        } else {
            0
        };
        self.active = false;
    }
    pub(super) fn check(&mut self, now: Instant) -> bool {
        let Some((begin, recent)) = self.last else {
            return false;
        };
        if now.saturating_duration_since(recent) < CHECK {
            return false;
        }
        let elapsed = now.saturating_duration_since(begin);
        if !self.window.measure(cpu(), elapsed) {
            self.revert(1004);
            return self.restore_error == 0;
        }
        let start = if elapsed >= PERIOD {
            if !self.verify() {
                self.revert(1002);
                return self.restore_error == 0;
            }
            now
        } else {
            begin
        };
        self.last = Some((start, now));
        false
    }
    pub(super) fn active(&self) -> bool {
        self.active
    }
    pub(super) fn stats(&self) -> [u64; 6] {
        [
            self.requested.into(),
            self.active.into(),
            self.error.into(),
            self.restore_error.into(),
            self.checks,
            self.window.peak.div_ceil(1000),
        ]
    }
}
impl Drop for Policy {
    fn drop(&mut self) {
        if self.active {
            self.revert(0);
        }
    }
}

#[cfg(test)]
#[derive(Default)]
pub(crate) struct ReceiverProbe(Policy);

#[cfg(test)]
impl ReceiverProbe {
    pub(crate) fn arm() -> Self {
        let mut state = Self::default();
        state.0.request("receiver");
        state.0.request("paired");
        state
    }
    pub(crate) fn check(&mut self) {
        if self.0.active() {
            self.0.check(Instant::now());
        }
    }
}

#[cfg(test)]
impl Drop for ReceiverProbe {
    fn drop(&mut self) {
        if !self.0.requested {
            return;
        }
        let final_stats = self.0.stats();
        if self.0.active() {
            self.0.revert(0);
        }
        eprintln!(
            "MTC reader RR {final_stats:?} restore={}",
            self.0.restore_error
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn the_limit_also_applies_to_the_last_slice_and_cpu_regression() {
        let mut window = Window::default();
        assert!(window.measure(BUDGET_NS / 2, CHECK));
        assert!(window.measure(BUDGET_NS, PERIOD));
        assert!(!window.measure(2 * BUDGET_NS + 1, PERIOD));
        assert_eq!(window.peak, BUDGET_NS + 1);
        assert!(!window.measure(0, PERIOD));
    }
    #[test]
    fn a_disabled_observer_never_adjusts_the_scheduler() {
        let mut state = Policy::default();
        assert!(!state.check(Instant::now()));
        assert_eq!(state.stats(), [0; 6]);
        assert!(read().is_some());
    }
    #[test]
    #[ignore = "opt-in scheduling probe on a disposable thread only"]
    fn local_round_trip() {
        std::thread::spawn(|| {
            let mut state = Policy::default();
            state.start();
            assert!(state.active, "{:?}", state.stats());
            assert!(state.verify());
            state.revert(1004);
            assert!(!state.active);
            assert_eq!(state.restore_error, 0);
            assert_eq!(state.error, 1004);
            assert!(!state.check(Instant::now()));
            assert_eq!(read().unwrap().policy, OTHER);
            {
                let mut next = Policy::default();
                next.start();
                assert!(next.active);
            }
            assert_eq!(read().unwrap().policy, OTHER);
        })
        .join()
        .unwrap();
    }
}
