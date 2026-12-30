//! One monotonic one-shot and one wake counter. Both descriptors belong
//! to this process and are closed on exec. No change to scheduler policy.
use super::{add, DriverStats};
use std::{
    fs::File,
    io::{self, Read, Write},
    os::fd::{AsRawFd, FromRawFd},
    sync::Arc,
    time::{Duration, Instant},
};

// Linux UAPI x86_64 and aarch64 (LP64). No use on 32-bit time ABIs.
const FLAGS: i32 = (1 << 19) | (1 << 11); // O_CLOEXEC | O_NONBLOCK
const MONOTONIC: i32 = 1;
const READABLE: i16 = 1;
#[repr(C)]
struct Timespec {
    seconds: i64,
    nanos: i64,
}
#[repr(C)]
struct Timer {
    repeat: Timespec,
    delay: Timespec,
}
#[repr(C)]
struct Poll {
    fd: i32,
    events: i16,
    ready: i16,
}
unsafe extern "C" {
    fn timerfd_create(clock: i32, flags: i32) -> i32;
    fn timerfd_settime(fd: i32, flags: i32, new: *const Timer, old: *mut Timer) -> i32;
    fn eventfd(initial: u32, flags: i32) -> i32;
    fn poll(fds: *mut Poll, count: usize, timeout: i32) -> i32;
}

// Some virtual timers coalesce a long wait by several milliseconds even
// with a high-resolution clock. Adapt only after a late timer expiration.
// Each shortened wait is blocking and the caller checks the original
// Instant after every wake. At 40 Hz the longest path is 25 -> 8.34 ->
// 2.78 ms remaining, so at most three timer waits without interruptions.
#[derive(Default)]
struct Guard {
    remaining: u16,
}
impl Guard {
    fn slice(&self, left: Duration) -> Duration {
        if self.remaining != 0 && left > Duration::from_millis(3) {
            left - left / 3
        } else {
            left
        }
    }
    fn expired(&mut self, armed: Duration, elapsed: Duration) {
        if armed >= Duration::from_millis(6) {
            if elapsed.saturating_sub(armed) >= Duration::from_millis(2) {
                self.remaining = 240;
            } else {
                self.remaining = self.remaining.saturating_sub(1);
            }
        }
    }
}

pub struct Clock {
    descriptors: Option<(File, Arc<File>)>,
    guard: Guard,
}
pub struct Wake(Option<Arc<File>>);

fn error(e: io::Error) -> u32 {
    e.raw_os_error().unwrap_or_default() as u32
}

pub fn interactive() -> bool {
    false
}

impl Wake {
    pub fn notify(&self) {
        if let Some(mut event) = self.0.as_deref() {
            // Notification only. A saturated counter is already readable,
            // and even a failed write leaves the actual command in the queue.
            let _ = event.write_all(&1_u64.to_ne_bytes());
        }
    }
}
impl Clock {
    pub fn new() -> (Self, bool) {
        // SAFETY: these calls produce fresh descriptors or -1. Each File
        // owns exactly one descriptor, even if creating its partner failed.
        let pair = unsafe {
            let timer = timerfd_create(MONOTONIC, FLAGS);
            let event = eventfd(0, FLAGS);
            (timer >= 0)
                .then(|| File::from_raw_fd(timer))
                .zip((event >= 0).then(|| Arc::new(File::from_raw_fd(event))))
        };
        let present = pair.is_some();
        (
            Self {
                descriptors: pair,
                guard: Guard::default(),
            },
            present,
        )
    }

    pub fn wake(&self) -> Wake {
        Wake(self.descriptors.as_ref().map(|(_, event)| event.clone()))
    }

    pub fn pause(&mut self, duration: Duration, stats: &mut DriverStats) -> Result<bool, u32> {
        let Some((timer, event)) = &self.descriptors else {
            return Err(0);
        };
        if duration.is_zero() {
            return Ok(true);
        }
        let start = Instant::now();
        let slice = self.guard.slice(duration);
        add(&mut stats.relative, 1);
        add(&mut stats.segments, u64::from(slice < duration));
        let spec = Timer {
            repeat: Timespec {
                seconds: 0,
                nanos: 0,
            },
            delay: Timespec {
                seconds: slice.as_secs() as i64,
                nanos: slice.subsec_nanos() as i64,
            },
        };
        // SAFETY: valid borrowed descriptor, initialized 64-bit timer
        // specification and no request to write the previous expiration.
        if unsafe { timerfd_settime(timer.as_raw_fd(), 0, &spec, std::ptr::null_mut()) } != 0 {
            return Err(error(io::Error::last_os_error()));
        }
        let files = [timer, event.as_ref()];
        let mut fds = files.map(|f| Poll {
            fd: f.as_raw_fd(),
            events: READABLE,
            ready: 0,
        });
        let guard = (slice.as_nanos().div_ceil(1_000_000) + 10).min(i32::MAX as u128) as i32;
        // SAFETY: the two files and the writable array stay alive for
        // the call. The timeout bounds a missed notification from the OS.
        let count = unsafe { poll(fds.as_mut_ptr(), fds.len(), guard) };
        if count < 0 {
            let e = io::Error::last_os_error();
            return if e.kind() == io::ErrorKind::Interrupted {
                add(&mut stats.interrupts, 1);
                Ok(true)
            } else {
                Err(error(e))
            };
        }
        let waited = start.elapsed();
        for (index, (fd, mut file)) in fds.iter().zip(files).enumerate() {
            if fd.ready & !READABLE != 0 {
                return Err(0);
            }
            if fd.ready & READABLE != 0 {
                // One read consumes the accumulated expiration or wake count.
                // There is only one reader and both reads are nonblocking.
                file.read_exact(&mut [0; 8]).map_err(error)?;
                if index == 0 {
                    self.guard.expired(slice, waited);
                    add(&mut stats.fired, 1);
                } else {
                    add(&mut stats.inputs, 1);
                }
            }
        }
        Ok(count > 0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn split_only_after_long_late_wakes_then_return_to_normal_sleep() {
        let mut guard = Guard::default();
        let frame = Duration::from_millis(25);
        guard.expired(frame, frame + Duration::from_micros(1999));
        assert_eq!(guard.slice(frame), frame);
        guard.expired(frame, frame + Duration::from_millis(2));
        for us in 1..=25_000 {
            let mut left = Duration::from_micros(us);
            for _ in 0..3 {
                let wait = guard.slice(left);
                assert!(wait <= left);
                assert!(wait >= Duration::from_millis(2) || wait == left);
                left -= wait;
            }
            assert!(left.is_zero());
        }
        for _ in 0..239 {
            guard.expired(frame, frame);
            guard.expired(Duration::from_millis(2), Duration::from_millis(2));
        }
        assert!(guard.slice(frame) < frame);
        guard.expired(frame, frame);
        assert_eq!(guard.slice(frame), frame);
    }

    #[test]
    fn pending_wakes_coalesce_and_do_not_disarm_the_next_tick() {
        let (mut clock, active) = Clock::new();
        let mut stats = DriverStats::default();
        assert!(active);
        let wake = clock.wake();
        for _ in 0..128 {
            wake.notify();
        }
        assert_eq!(clock.pause(Duration::from_millis(50), &mut stats), Ok(true));
        let start = std::time::Instant::now();
        assert_eq!(clock.pause(Duration::from_millis(2), &mut stats), Ok(true));
        assert!(start.elapsed() >= Duration::from_millis(2));
        assert_eq!(stats.relative, 2);
        assert_eq!(stats.inputs, 1);
        assert!(stats.fired >= 1);
        drop(clock);
        wake.notify(); // the event owns a reference until the last sender exits
    }
}
