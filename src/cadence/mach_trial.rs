//! Caller-only scope shared by the macOS memory and fake-driver tests.
//! Each harness owns the separate, explicit permission to enter its scope.
use super::mach::Scale;
use std::{
    marker::PhantomData,
    rc::Rc,
    time::{Duration, Instant},
};
const EXTENDED: i32 = 1;
const CONSTRAINT: i32 = 2;
const CPU: i32 = 16;
const SLICE: Duration = Duration::from_millis(100);
const CAP_NS: u64 = 2_000_000;

unsafe extern "C" {
    fn mach_timebase_info(scale: *mut Scale) -> i32;
    fn pthread_self() -> *mut std::ffi::c_void;
    fn pthread_mach_thread_np(thread: *mut std::ffi::c_void) -> u32;
    fn thread_policy_set(thread: u32, flavor: i32, data: *mut i32, count: u32) -> i32;
    fn thread_policy_get(
        thread: u32,
        flavor: i32,
        data: *mut i32,
        count: *mut u32,
        default: *mut i32,
    ) -> i32;
    fn clock_gettime_nsec_np(clock: i32) -> u64;
}

fn ticks(scale: Scale, period: Duration) -> Option<[i32; 4]> {
    if !(Duration::from_micros(8300)..=Duration::from_micros(10420)).contains(&period) {
        return None;
    }
    parameters(scale, period)
}

fn parameters(scale: Scale, period: Duration) -> Option<[i32; 4]> {
    let n = |span| {
        i32::try_from(scale.project(0, 0, span).0?)
            .ok()
            .filter(|&v| v > 0)
    };
    let p = n(period)?;
    let q = n(Duration::from_micros(500))?;
    let c = q.checked_mul(2)?;
    (c < p).then_some([p, q, c, 1])
}

fn current(port: u32, flavor: i32, words: &mut [i32]) -> Option<bool> {
    let mut default = 0;
    let mut count = words.len() as u32;
    // SAFETY: port belongs to this caller, with enough aligned storage.
    let rc =
        unsafe { thread_policy_get(port, flavor, words.as_mut_ptr(), &mut count, &mut default) };
    (rc == 0 && count as usize == words.len()).then_some(default == 0)
}
pub(super) fn cpu() -> u64 {
    // SAFETY: CLOCK_THREAD_CPUTIME_ID, thread-local counter in ns.
    unsafe { clock_gettime_nsec_np(CPU) }
}

pub(crate) struct Trial {
    port: u32,
    which: &'static str,
    params: [i32; 4],
    begin: Instant,
    start: u64,
    peak: u64,
    checks: u64,
    running: bool,
    error: u32,
    restored: bool,
    _caller: PhantomData<Rc<()>>,
}

impl Trial {
    pub(super) fn begin(which: &'static str, period: Duration) -> Result<Self, &'static str> {
        // Even the shared test helper refuses a DMX request on the wrong
        // thread role, at another period or without both explicit opt-ins.
        let av = which.strip_prefix("av-");
        if let Some(role) = av {
            if !matches!(role, "driver" | "render")
                || period != Duration::from_millis(25)
                || std::env::var("LANTERNE_AV_LAB").as_deref() != Ok("loopback")
                || std::env::var("LANTERNE_AV_LAB_MACH").as_deref() != Ok("paired")
            {
                return Err("mesure AV sans autorisation");
            }
        }
        let dmx = which.strip_prefix("dmx-");
        if let Some(role) = dmx {
            let mode = std::env::var("LANTERNE_DMX_LAB_MACH");
            if !matches!(role, "driver" | "render")
                || period != Duration::from_millis(25)
                || std::env::var("LANTERNE_DMX_LAB").as_deref() != Ok("memory")
                || !matches!(mode.as_deref(), Ok(m) if m == role || m == "paired")
            {
                return Err("mesure DMX sans autorisation");
            }
        }
        let mut scale = Scale::default();
        // SAFETY: Mach timebase is two initialized u32 fields. Borrow the
        // thread's own port. No right to any external thread is acquired.
        let port = unsafe { pthread_mach_thread_np(pthread_self()) };
        if port == 0 || unsafe { mach_timebase_info(&mut scale) } != 0 {
            return Err("horloge Mach indisponible");
        }
        let mut params = if dmx.is_some() || av.is_some() {
            parameters(scale, period).ok_or("horloge DMX incompatible")?
        } else {
            ticks(scale, period).ok_or("période MTC invalide")?
        };
        let mut standard = [0];
        if current(port, EXTENDED, &mut standard).is_none()
            || standard[0] == 0
            || current(port, CONSTRAINT, &mut [0; 4]) != Some(false)
        {
            return Err("politique initiale incompatible ou illisible");
        }
        // SAFETY: four synchronous integer_t words, caller only. This
        // guard cannot be transferred or shared across threads.
        let rc = unsafe { thread_policy_set(port, CONSTRAINT, params.as_mut_ptr(), 4) };
        if rc != 0 {
            return Err("contrainte temporaire refusée");
        }
        let mut probe = Self {
            port,
            which,
            params,
            begin: Instant::now(),
            start: cpu(),
            peak: 0,
            checks: 0,
            running: true,
            error: 0,
            restored: false,
            _caller: PhantomData,
        };
        if !probe.verify() || probe.start == 0 {
            probe.finish(1);
        }
        Ok(probe)
    }
    fn verify(&mut self) -> bool {
        self.checks += 1;
        let mut actual = [0; 4];
        current(self.port, CONSTRAINT, &mut actual) == Some(true) && actual[..3] == self.params[..3]
    }
    pub(crate) fn check(&mut self) -> bool {
        if !self.running {
            return false;
        }
        let now = Instant::now();
        let value = cpu();
        let used = value.checked_sub(self.start).unwrap_or(u64::MAX);
        self.peak = self.peak.max(used);
        if used > CAP_NS || value == 0 {
            self.finish(2);
            return false;
        }
        if now.saturating_duration_since(self.begin) >= SLICE {
            if !self.verify() {
                self.finish(3);
                return false;
            }
            self.begin = now;
            self.start = value;
        }
        true
    }

    pub(super) fn release(&mut self) -> Result<(), &'static str> {
        self.finish(0);
        verdict(self.error, self.restored)
    }
    pub(super) fn report(&self) -> (u64, u64, u32, bool) {
        (self.checks, self.peak, self.error, self.restored)
    }
    fn finish(&mut self, reason: u32) {
        if !self.running {
            return;
        }
        let mut standard = [1];
        // SAFETY: restore the original timeshare policy on this thread.
        let rc = unsafe { thread_policy_set(self.port, EXTENDED, standard.as_mut_ptr(), 1) };
        self.restored = rc == 0
            && current(self.port, CONSTRAINT, &mut [0; 4]) == Some(false)
            && current(self.port, EXTENDED, &mut standard).is_some()
            && standard[0] != 0;
        self.running = false;
        self.error = reason;
    }
}
impl Drop for Trial {
    fn drop(&mut self) {
        let _ = self.release();
        // The AV harness collects both reports after joining its workers.
        if self.which.starts_with("av-") {
            return;
        }
        let (checks, peak, error, restored) = self.report();
        eprintln!(
            "{} MACH role={} checks={} peak_ns={} error={} restored={}",
            if self.which.starts_with("dmx-") {
                "DMX"
            } else {
                "MTC"
            },
            self.which,
            checks,
            peak,
            error,
            restored
        );
    }
}

fn verdict(error: u32, restored: bool) -> Result<(), &'static str> {
    if !restored {
        return Err("restauration non confirmée");
    }
    match error {
        0 => Ok(()),
        1 => Err("activation non confirmée"),
        2 => Err("budget CPU dépassé ou mesure indisponible"),
        _ => Err("politique modifiée ou illisible"),
    }
}

#[test]
fn a_trial_requires_activation_and_restoration() {
    assert_eq!(verdict(0, true), Ok(()));
    for error in 0..=3 {
        assert_eq!(verdict(error, false), Err("restauration non confirmée"));
        if error != 0 {
            assert!(verdict(error, true).is_err());
        }
    }
    let scale = Scale {
        numer: 125,
        denom: 3,
    };
    assert_eq!(
        ticks(scale, Duration::from_nanos(8_341_667)),
        Some([200_201, 12_000, 24_000, 1])
    );
    let dmx = Duration::from_millis(25);
    assert_eq!(parameters(scale, dmx), Some([600_000, 12_000, 24_000, 1]));
    assert_eq!(ticks(scale, dmx), None);
    assert_eq!(ticks(scale, Duration::from_millis(11)), None);
    assert_eq!(ticks(scale, Duration::from_millis(8)), None);
}
