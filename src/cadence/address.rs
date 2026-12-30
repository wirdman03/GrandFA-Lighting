//! Optional comparison of Apple's public atomic compare-and-wait against
//! the kqueue timer. The executable still starts on systems before 14.4.
use super::{add, mach_absolute_time, DriverStats, Instant, Scale};
use std::{
    ffi::{c_char, c_void},
    io,
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc,
    },
};

const MACH_ABSOLUTE: u32 = 32; // os/clock.h
const SIZE: usize = std::mem::size_of::<u64>();
const _: () = assert!(std::mem::align_of::<AtomicU64>() >= SIZE);

type Wait = unsafe extern "C" fn(*mut c_void, u64, usize, u32, u32, u64) -> i32;
type Notify = unsafe extern "C" fn(*mut c_void, usize, u32) -> i32;
unsafe extern "C" {
    fn dlsym(handle: *mut c_void, name: *const c_char) -> *mut c_void;
}

pub(super) struct Signal {
    value: AtomicU64,
    errors: AtomicU64,
    wait: Wait,
    notify: Notify,
}

impl Signal {
    pub(super) fn new() -> Option<Arc<Self>> {
        // RTLD_DEFAULT as defined by Darwin dlfcn.h. Resolve once before
        // publishing the wake handle. Both functions belong to libSystem.
        let handle = (-2isize) as *mut c_void;
        // SAFETY: NUL-terminated constant names, public C signatures from
        // os/os_sync_wait_on_address.h, no symbol kept across dlclose.
        unsafe {
            let wait = dlsym(handle, c"os_sync_wait_on_address_with_deadline".as_ptr());
            let notify = dlsym(handle, c"os_sync_wake_by_address_any".as_ptr());
            if wait.is_null() || notify.is_null() {
                return None;
            }
            Some(Arc::new(Self {
                value: AtomicU64::new(0),
                errors: AtomicU64::new(0),
                wait: std::mem::transmute::<*mut c_void, Wait>(wait),
                notify: std::mem::transmute::<*mut c_void, Notify>(notify),
            }))
        }
    }

    pub(super) fn sequence(&self) -> u64 {
        self.value.load(Ordering::Acquire)
    }

    pub(super) fn errors(&self) -> u64 {
        self.errors.load(Ordering::Relaxed)
    }

    pub(super) fn post(&self, notice: bool) -> bool {
        // The low part tracks control input, the high part the optional
        // witness. Only inequality of the entire word governs the wait.
        self.value
            .fetch_add(if notice { 1 << 32 } else { 1 }, Ordering::Release);
        // SAFETY: a stable, aligned atomic inside an Arc outliving this
        // call. Process-private operation on one eight-byte word throughout.
        let result = unsafe { (self.notify)(self.value.as_ptr().cast(), SIZE, 0) };
        if result == 0 || io::Error::last_os_error().kind() == io::ErrorKind::NotFound {
            // ENOENT is normal if the render thread has not gone to sleep.
            return true;
        }
        self.errors.fetch_add(1, Ordering::Relaxed);
        false
    }

    pub(super) fn pause(
        &self,
        expected: u64,
        scale: Scale,
        deadline: Instant,
        stats: &mut DriverStats,
    ) -> Result<bool, u32> {
        // SAFETY: both Mach samples are monotonic ticks of this host.
        let before = unsafe { mach_absolute_time() };
        let now = Instant::now();
        let after = unsafe { mach_absolute_time() };
        if now >= deadline {
            return Ok(true);
        }
        let (ticks, span) = scale.project(before, after, deadline - now);
        stats.pair_ns = stats.pair_ns.max(span);
        // A preemption between samples invalidates the conversion. Re-read
        // the deadline and the command channel before sampling again.
        let Some(ticks) = ticks else {
            add(&mut stats.interrupts, 1);
            return Ok(true);
        };
        add(&mut stats.absolute, 1);
        // SAFETY: same allocation, width and private flags as in post().
        // A changed sequence causes the kernel comparison to return at
        // once, including an enqueue between try_recv and this call.
        let result = unsafe {
            (self.wait)(
                self.value.as_ptr().cast(),
                expected,
                SIZE,
                0,
                MACH_ABSOLUTE,
                ticks as u64,
            )
        };
        if result < 0 {
            let error = io::Error::last_os_error();
            match error.kind() {
                io::ErrorKind::TimedOut => add(&mut stats.fired, 1),
                io::ErrorKind::Interrupted => add(&mut stats.interrupts, 1),
                _ => return Err(error.raw_os_error().unwrap_or_default() as u32),
            }
        } else {
            let delta = self.sequence().wrapping_sub(expected);
            if delta as u32 != 0 {
                add(&mut stats.inputs, 1);
            }
            if delta >> 32 != 0 {
                add(&mut stats.notices, 1);
            }
            if delta == 0 {
                add(&mut stats.interrupts, 1);
            }
        }
        Ok(true)
    }
}
