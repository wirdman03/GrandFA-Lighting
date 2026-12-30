//! Single input, eight owned buffers. Callbacks only publish integers. In
//! particular WinMM callbacks make no driver calls or system time queries.
//! A retired generation cannot touch a new queue, even if handles are reused.
use super::invalid;
use std::{
    io,
    sync::atomic::{AtomicU64, AtomicUsize, Ordering::*},
};

pub(super) const COUNT: usize = 8;
static NEXT: AtomicUsize = AtomicUsize::new(2);
pub(super) static NOTICES: Ring = Ring::new();
#[cfg(test)]
pub(super) static TEST_CALLBACKS: std::sync::Mutex<()> = std::sync::Mutex::new(());

struct Slot {
    handle: AtomicUsize,
    header: AtomicUsize,
    sample: AtomicU64,
}

pub(super) struct Ring {
    // 0 = idle. Even tokens = live. The low bit serializes callbacks.
    active: AtomicUsize,
    failed: AtomicUsize,
    read: AtomicUsize,
    write: AtomicUsize,
    slots: [Slot; COUNT],
}

impl Ring {
    const fn new() -> Self {
        Self {
            active: AtomicUsize::new(0),
            failed: AtomicUsize::new(0),
            read: AtomicUsize::new(0),
            write: AtomicUsize::new(0),
            slots: [const {
                Slot {
                    handle: AtomicUsize::new(0),
                    header: AtomicUsize::new(0),
                    sample: AtomicU64::new(0),
                }
            }; COUNT],
        }
    }

    pub(super) fn register(&self) -> io::Result<Registration<'_>> {
        let token = NEXT
            .fetch_update(Relaxed, Relaxed, |n| n.checked_add(2))
            .map_err(|_| invalid("générations audio épuisées"))?;
        self.active
            .compare_exchange(0, token | 1, Acquire, Relaxed)
            .map_err(|_| invalid("rappel audio déjà actif"))?;
        self.read.store(0, Relaxed);
        self.write.store(0, Relaxed);
        self.active.store(token, Release);
        Ok(Registration { ring: self, token })
    }

    /// 'header' is an opaque identity. Only the worker dereferences its own
    /// matching, dequeued buffer. Zero denotes a driver interruption.
    pub(super) fn publish(&self, token: usize, handle: usize, header: usize, sample: f64) {
        if token == 0 || token & 1 != 0 {
            return;
        }
        if let Err(active) = self
            .active
            .compare_exchange(token, token | 1, Acquire, Relaxed)
        {
            if active == token | 1 {
                self.failed.fetch_max(token, Release);
            }
            return;
        }
        let write = self.write.load(Relaxed);
        let next = (write + 1) % COUNT;
        // If all buffers return before the first has been requeued, exact
        // continuity is no longer assured. Leave one slot unused.
        if header == 0 || next == self.read.load(Acquire) {
            self.failed.fetch_max(token, Release);
        } else {
            let slot = &self.slots[write];
            slot.handle.store(handle, Relaxed);
            slot.header.store(header, Relaxed);
            slot.sample.store(sample.to_bits(), Relaxed);
            self.write.store(next, Release);
        }
        self.active.store(token, Release);
    }
}

pub(super) struct Registration<'a> {
    ring: &'a Ring,
    pub token: usize,
}

impl Registration<'_> {
    /// The worker consumes a notice only after successfully returning
    /// the corresponding buffer to the native queue.
    pub(super) fn next(&self, handle: usize, header: usize) -> io::Result<Option<f64>> {
        self.check()?;
        let read = self.ring.read.load(Relaxed);
        if self.ring.write.load(Acquire) == read {
            return Ok(None);
        }
        let slot = &self.ring.slots[read];
        if handle != slot.handle.load(Relaxed) || header != slot.header.load(Relaxed) {
            return Err(invalid("mémoire audio retournée hors ordre"));
        }
        Ok(Some(f64::from_bits(slot.sample.load(Relaxed))))
    }

    pub(super) fn returned(&self) -> io::Result<()> {
        let read = self.ring.read.load(Relaxed);
        self.ring.read.store((read + 1) % COUNT, Release);
        self.check()
    }

    fn check(&self) -> io::Result<()> {
        if self.ring.failed.load(Acquire) >= self.token {
            return Err(invalid("retour audio perdu"));
        }
        Ok(())
    }
}

impl Drop for Registration<'_> {
    fn drop(&mut self) {
        // Only the capture worker can wait, and only for a callback already
        // executing the fixed number of atomic operations in publish().
        while self
            .ring
            .active
            .compare_exchange(self.token, 0, AcqRel, Acquire)
            == Err(self.token | 1)
        {
            std::thread::yield_now();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn racing_old_callbacks_cannot_reach_a_rearmed_slot() {
        let ring = Ring::new();
        let reg = ring.register().unwrap();
        let old = reg.token;
        drop(reg);
        let fresh = ring.register().unwrap();
        std::thread::scope(|scope| {
            scope.spawn(|| {
                for _ in 0..20_000 {
                    ring.publish(old, 1, 0, 0.);
                    ring.publish(old, 1, 5, 1.);
                }
            });
            for n in 0..2000 {
                ring.publish(fresh.token, 1, 5, f64::from(n));
                assert_eq!(fresh.next(1, 5).unwrap(), Some(f64::from(n)));
                fresh.returned().unwrap();
            }
        });
        assert!(fresh.next(1, 5).unwrap().is_none());
    }

    #[test]
    fn fifo_loss_late_callbacks_and_reused_handles() {
        let ring = Ring::new();
        let reg = ring.register().unwrap();
        let old = reg.token;
        assert!(ring.register().is_err());
        for n in 0..COUNT * 5 {
            let header = n % COUNT + 1;
            assert!(reg.next(3, header).unwrap().is_none());
            ring.publish(old, 3, header, n as f64 * 480.);
            assert!(reg.next(1, header).is_err());
            assert!(reg.next(3, header + 1).is_err());
            assert_eq!(reg.next(3, header).unwrap(), Some(n as f64 * 480.));
            reg.returned().unwrap();
        }
        for _ in 0..COUNT {
            ring.publish(old, 3, 1, 0.);
        }
        assert!(reg.next(3, 1).is_err());
        drop(reg);
        ring.publish(old, 3, 1, 0.);
        let reg = ring.register().unwrap();
        ring.publish(old, 3, 1, 0.);
        ring.publish(0, 3, 1, 0.);
        assert!(reg.next(3, 1).unwrap().is_none());
        ring.publish(reg.token, 3, 0, 0.);
        assert!(reg.next(3, 1).is_err());
    }
}
