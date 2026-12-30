//! Darwin kqueue. Commands and timers share a blocking wait. No permanent
//! conversion from Rust Instant to raw ticks and no wall-time dependence.
use super::{add, mach::Scale, DriverStats, Duration, Instant};
use std::{
    os::fd::{AsRawFd, FromRawFd, OwnedFd},
    sync::Arc,
};
#[path = "address.rs"]
mod address;
#[path = "watch.rs"]
mod watch;
const WATCH: u64 = 4;
const ABSOLUTE: u64 = 1;
const COMMAND: u64 = 2;
const RELATIVE: u64 = 3;
const NOTE_CRITICAL: u32 = 0x20;
const NOTE_MACHTIME: u32 = 0x100;
const NOTE_ABSOLUTE: u32 = 0x08;
const NOTE_NSECONDS: u32 = 0x04;
// Darwin sys/event.h: kevent64_s. Fixed-width layout on x86_64 and arm64.
#[derive(Default)]
#[repr(C)]
struct Event {
    ident: u64,
    filter: i16,
    flags: u16,
    fflags: u32,
    data: i64,
    udata: u64,
    ext: [u64; 2],
}
const _: () = {
    assert!(std::mem::size_of::<Event>() == 48);
    assert!(std::mem::offset_of!(Event, data) == 16);
    assert!(std::mem::size_of::<Timespec>() == 16);
    assert!(std::mem::size_of::<Scale>() == 8);
};
#[repr(C)]
struct Timespec {
    sec: i64,
    nsec: i64,
}
unsafe extern "C" {
    fn mach_timebase_info(out: *mut Scale) -> i32;
    fn mach_absolute_time() -> u64;
    fn kqueue() -> i32;
    fn kevent64(
        q: i32,
        changes: *const Event,
        n: i32,
        events: *mut Event,
        limit: i32,
        flags: u32,
        timeout: *const Timespec,
    ) -> i32;
    fn pthread_set_qos_class_self_np(qos: u32, relative_priority: i32) -> i32;
}
pub struct Clock {
    queue: Option<Arc<OwnedFd>>,
    scale: Scale,
    watch: Option<watch::Watch>,
    address: Option<Arc<address::Signal>>,
    expected: u64,
    origin: [u64; 2],
    pending: Option<(Instant, u64)>,
}
pub struct Wake(Option<Arc<OwnedFd>>, Option<Arc<address::Signal>>);
fn post(timer: &OwnedFd, flags: u16, fflags: u32) -> bool {
    post_ident(timer, COMMAND, flags, fflags)
}
fn post_ident(timer: &OwnedFd, ident: u64, flags: u16, fflags: u32) -> bool {
    let change = Event {
        ident,
        filter: -10,
        flags,
        fflags,
        ..Event::default()
    };
    // SAFETY: modifies a single user event without waiting. The
    // descriptor remains owned on both sides of the request queue.
    unsafe {
        kevent64(
            timer.as_raw_fd(),
            &change,
            1,
            std::ptr::null_mut(),
            0,
            0,
            std::ptr::null(),
        ) == 0
    }
}
impl Wake {
    fn notice(&self, register: bool) -> bool {
        if let Some(signal) = &self.1 {
            return register || signal.post(true);
        }
        let (flags, fflags) = if register {
            (0x01 | 0x20, 0)
        } else {
            (0, 0x0100_0000)
        };
        self.0
            .as_ref()
            .is_some_and(|queue| post_ident(queue, WATCH, flags, fflags))
    }
    pub fn notify(&self) {
        // Missing notification is bounded by the next frame deadline.
        // The data stays queued.
        let _ = self.post_checked();
    }
    pub(crate) fn post_checked(&self) -> bool {
        if let Some(signal) = &self.1 {
            signal.post(false)
        } else {
            // NOTE_TRIGGER
            self.0.as_deref().is_some_and(|q| post(q, 0, 0x0100_0000))
        }
    }
}
pub fn interactive() -> bool {
    // SAFETY: QoS applies only to the caller, after worker creation.
    unsafe { pthread_set_qos_class_self_np(0x21, 0) == 0 }
}
impl Clock {
    pub fn new() -> (Self, bool) {
        Self::with_address(
            std::env::var_os("LANTERNE_MACH_WAIT").as_deref()
                == Some(std::ffi::OsStr::new("address")),
        )
    }
    pub(super) fn with_address(use_address: bool) -> (Self, bool) {
        // SAFETY: kqueue returns either a new descriptor or -1.
        let fd = unsafe { kqueue() };
        let timer = (fd >= 0)
            .then(|| unsafe { OwnedFd::from_raw_fd(fd) })
            .filter(|q| post(q, 0x01 | 0x20, 0))
            .map(Arc::new); // EV_ADD | EV_CLEAR
        let mut scale = Scale::default();
        // SAFETY: mach_timebase_info_data_t is a pair of 32-bit
        // unsigned integers. A missing scale selects the relative timer.
        if unsafe { mach_timebase_info(&mut scale) } != 0 {
            scale = Scale::default();
        }
        let address = (use_address && scale.numer != 0 && scale.denom != 0)
            .then(address::Signal::new)
            .flatten();
        let available = address.is_some() || timer.is_some();
        (
            Self {
                address,
                expected: 0,
                origin: [0; 2],
                queue: timer,
                scale,
                watch: None,
                pending: None,
            },
            available,
        )
    }
    pub fn begin(&mut self, start: Instant) {
        // Bound the correspondence between relative engine times and a
        // monotonic reference shared by independent instances on this Mac.
        if self.scale.denom > 0 && self.scale.numer > 0 {
            let before = start.elapsed();
            // SAFETY: returns a monotonic sample; no input or pointers.
            let tick = unsafe { mach_absolute_time() };
            let after = start.elapsed();
            let raw_ns =
                u128::from(tick) * u128::from(self.scale.numer) / u128::from(self.scale.denom);
            self.origin = [
                (raw_ns.saturating_sub(after.as_nanos()) / 1000).min(u128::from(u64::MAX)) as u64,
                (after - before)
                    .as_nanos()
                    .div_ceil(1000)
                    .min(u128::from(u64::MAX)) as u64,
            ];
        }
        if std::env::var_os("LANTERNE_MACH_WATCH").as_deref() == Some(std::ffi::OsStr::new("1")) {
            self.watch = (self.address.is_some() || self.queue.is_some())
                .then(|| watch::Watch::new(start, self.wake()));
        }
    }
    pub fn frame(&self, elapsed: Duration) {
        if let Some(watch) = &self.watch {
            watch.acknowledge(elapsed);
        }
    }
    pub fn report(&self) -> [u64; 7] {
        self.watch.as_ref().map_or([0; 7], watch::Watch::report)
    }
    pub fn wake(&self) -> Wake {
        Wake(self.queue.clone(), self.address.clone())
    }
    pub fn snapshot(&mut self) {
        self.expected = self.address.as_ref().map_or(0, |signal| signal.sequence());
    }
    pub fn origin(&self) -> [u64; 2] {
        self.origin
    }
    pub fn address_report(&self) -> [u64; 2] {
        self.address
            .as_ref()
            .map_or([0, 0], |signal| [1, signal.errors()])
    }

    pub fn pause(&mut self, deadline: Instant, stats: &mut DriverStats) -> Result<bool, u32> {
        if let Some(signal) = &self.address {
            return signal.pause(self.expected, self.scale, deadline, stats);
        }
        let Some(timer) = &self.queue else {
            return Err(0);
        };
        let mut projection = None;
        let mut count = 0;
        let ident = if let Some((_, ident)) = self.pending.filter(|&(time, _)| time == deadline) {
            // An EVFILT_USER delivery leaves the one-shot armed. A new
            // EV_ADD here would cancel and restart it in XNU.
            ident
        } else {
            // SAFETY: raw monotonic ticks, excluding time spent asleep.
            // No cast of Instant, no persisted correlation, no spin retry.
            let before = unsafe { mach_absolute_time() };
            let instant = Instant::now();
            let after = unsafe { mach_absolute_time() };
            let remaining = deadline.saturating_duration_since(instant);
            if remaining.is_zero() {
                self.pending = None;
                return Ok(true);
            }
            let (target, span) = self.scale.project(before, after, remaining);
            stats.pair_ns = stats.pair_ns.max(span);
            projection = target;
            count = 1;
            if target.is_some() {
                ABSOLUTE
            } else {
                RELATIVE
            }
        };
        let left = deadline.saturating_duration_since(Instant::now());
        if left.is_zero() {
            self.pending = None;
            return Ok(true);
        }
        let timeout = guard(left);
        let mut event = Event::default();
        let change;
        let changes = if count == 0 {
            add(&mut stats.reused, 1);
            std::ptr::null()
        } else {
            // Recompute a relative delay after a slow/invalid pair. Never
            // add time lost while sampling back to the remaining wait.
            change = timer_change(projection, left);
            if projection.is_some() {
                add(&mut stats.absolute, 1);
            } else {
                add(&mut stats.relative, 1);
            }
            &change
        };
        // SAFETY: owned descriptor, at most one initialized change,
        // a disjoint result event and one bounded synchronous timeout.
        let n = unsafe {
            kevent64(
                timer.as_raw_fd(),
                changes,
                count,
                &mut event,
                1,
                0,
                &timeout,
            )
        };
        let pending = Some((deadline, ident));
        self.pending = None;
        match n {
            0 => Ok(false),
            1 if event.flags & 0x4000 != 0 => {
                let code = event.data as u32;
                if code == 22 && ident == ABSOLUTE {
                    self.scale = Scale::default();
                }
                Err(code)
            }
            1 if event.ident == WATCH && event.filter == -10 => {
                self.pending = pending;
                add(&mut stats.notices, 1);
                Ok(true)
            }
            1 if event.ident == COMMAND && event.filter == -10 => {
                self.pending = pending;
                add(&mut stats.inputs, 1);
                Ok(true)
            }
            1 if matches!(event.ident, ABSOLUTE | RELATIVE) && event.filter == -7 => {
                // A previous one-shot in the other units may be pending.
                // It cannot consume the current timer. The caller always
                // compares the actual Instant to the render deadline.
                if event.ident != ident {
                    self.pending = pending;
                }
                add(&mut stats.fired, 1);
                Ok(true)
            }
            -1 => {
                let error = std::io::Error::last_os_error();
                if error.kind() == std::io::ErrorKind::Interrupted {
                    add(&mut stats.interrupts, 1);
                    Ok(true)
                } else {
                    let code = error.raw_os_error().unwrap_or_default() as u32;
                    if code == 22 && ident == ABSOLUTE {
                        self.scale = Scale::default();
                    }
                    Err(code)
                }
            }
            _ => Err(0),
        }
    }
}

// XNU rejects a change to NOTE_ABSOLUTE on an existing timer knote. Use a
// separate identifier for the rare relative fallback. Both are one-shots.
fn timer_change(target: Option<i64>, remaining: Duration) -> Event {
    let (ident, units, data) = match target {
        Some(ticks) => (ABSOLUTE, NOTE_MACHTIME | NOTE_ABSOLUTE, ticks),
        None => (
            RELATIVE,
            NOTE_NSECONDS,
            remaining.as_nanos().min(i64::MAX as u128) as i64,
        ),
    };
    Event {
        ident,
        filter: -7,
        flags: 0x01 | 0x10, // EVFILT_TIMER, EV_ADD | EV_ONESHOT
        fflags: units | NOTE_CRITICAL,
        data,
        ..Event::default()
    }
}

fn guard(remaining: Duration) -> Timespec {
    let delta = remaining.saturating_add(Duration::from_millis(10));
    Timespec {
        sec: delta.as_secs().min(i64::MAX as u64) as i64,
        nsec: i64::from(delta.subsec_nanos()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn absolute_and_relative_never_share_a_knote_or_calendar_epoch() {
        let left = Duration::from_millis(7);
        let absolute = timer_change(Some(12_345), left);
        let relative = timer_change(None, left);
        assert_ne!(absolute.ident, relative.ident);
        assert_ne!(absolute.ident, COMMAND);
        assert_ne!(relative.ident, COMMAND);
        assert_eq!((absolute.data, absolute.fflags), (12_345, 0x128));
        assert_eq!((relative.data, relative.fflags), (7_000_000, 0x24));
        assert_eq!(timer_change(None, Duration::MAX).data, i64::MAX);
        let guard = guard(Duration::from_millis(996));
        assert_eq!((guard.sec, guard.nsec), (1, 6_000_000));
    }

    #[test]
    fn address_receives_a_command_posted_after_the_queue_check_without_waiting() {
        let (mut clock, available) = Clock::with_address(true);
        assert!(available);
        if clock.address.is_none() {
            assert_eq!(clock.address_report(), [0, 0]);
            return; // Both symbols are optional on older macOS versions.
        }
        let mut stats = DriverStats::default();
        let notifier = clock.wake();
        assert!(notifier.notice(true));
        // No waiter yet. The atomic sequence is the sole wake memory.
        for n in 0..64 {
            clock.snapshot();
            if n % 2 == 0 {
                notifier.notify();
            } else {
                assert!(notifier.notice(false));
            }
            clock
                .pause(Instant::now() + Duration::from_secs(1), &mut stats)
                .unwrap();
            assert_eq!(stats.fired, 0);
            assert_eq!(stats.inputs + stats.notices, n + 1);
        }
        assert_eq!((stats.inputs, stats.notices), (32, 32));
        assert_eq!(clock.address_report(), [1, 0]);
        // A later sleeping thread must consume neither previous generation.
        let deadline = Instant::now() + Duration::from_millis(5);
        clock.snapshot();
        while Instant::now() < deadline {
            clock.pause(deadline, &mut stats).unwrap();
        }
        assert_eq!((stats.inputs, stats.notices), (32, 32));
        drop(clock);
        notifier.notify();
    }

    #[test]
    fn queued_user_wakes_leave_the_timer_armed_for_the_same_deadline_only() {
        let (mut clock, available) = Clock::with_address(false);
        assert!(available);
        let mut stats = DriverStats::default();
        let wake = clock.wake();
        let deadline = Instant::now() + Duration::from_secs(1);
        for _ in 0..2 {
            wake.notify();
            assert_eq!(clock.pause(deadline, &mut stats), Ok(true));
            assert_eq!(clock.pending.map(|v| v.0), Some(deadline));
        }
        assert_eq!((stats.inputs, stats.reused), (2, 1));
        assert_eq!(stats.absolute + stats.relative, 1);
        // Force the relative fallback while the original one-shot is still live.
        clock.scale = Scale::default();
        wake.notify();
        assert_eq!(
            clock.pause(deadline + Duration::from_millis(1), &mut stats),
            Ok(true)
        );
        assert_eq!(clock.pending.map(|v| v.1), Some(RELATIVE));
        assert_eq!(stats.absolute + stats.relative, 2);
        assert_eq!(stats.reused, 1);
        drop(clock);
        wake.notify();
    }
}
