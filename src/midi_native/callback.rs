//! The opaque context passed to the OS is a non-recycled integer. It is never
//! dereferenced. A late callback cannot access freed state or a reopened port.
use super::{io, mpsc, Arc, Instant, Packet, State, CAPACITY};
use std::sync::{
    atomic::{AtomicBool, AtomicUsize, Ordering},
    RwLock,
};

const SLOTS: usize = 32;
static REGISTRY: [RwLock<Option<Registration>>; SLOTS] = [const { RwLock::new(None) }; SLOTS];
static CLAIMED: [AtomicBool; SLOTS] = [const { AtomicBool::new(false) }; SLOTS];
static SERIAL: AtomicUsize = AtomicUsize::new(1);

pub(super) struct Notice {
    pub(super) packet: Packet,
    // On Windows only, an opaque return address. The worker checks it
    // against its own pool before it reads a returned system-exclusive buffer.
    #[cfg(any(windows, test))]
    pub(super) header: usize,
}

pub(super) struct Registration {
    token: usize,
    state: Arc<State>,
    tx: mpsc::SyncSender<Notice>,
}

impl Registration {
    pub(super) fn reject(&self) {
        self.state.loss("données MIDI du pilote incorrectes");
    }

    pub(super) fn data(&self, at: Instant, bytes: &[u8]) -> bool {
        let Some(packet) = Packet::new(at, bytes) else {
            self.reject();
            return false;
        };
        self.enqueue(Notice {
            packet,
            #[cfg(any(windows, test))]
            header: 0,
        })
    }

    #[cfg(any(windows, test))]
    pub(super) fn returned(&self, at: Instant, address: usize) {
        if address == 0 {
            self.reject();
        } else {
            self.enqueue(Notice {
                packet: Packet::empty(at),
                header: address,
            });
        }
    }

    fn enqueue(&self, notice: Notice) -> bool {
        if self.state.stopping() {
            return false;
        }
        if self.tx.try_send(notice).is_err() {
            // A lost byte invalidates running status. The public input will
            // reject all pending messages rather than splice two streams.
            self.state.loss("file du pilote MIDI saturée");
            return false;
        }
        true
    }
}

pub(super) struct Lease {
    pub(super) token: usize,
    pub(super) rx: mpsc::Receiver<Notice>,
}

impl Lease {
    pub(super) fn reserve(state: Arc<State>) -> io::Result<Self> {
        // Only registration and retirement need the write lock. Never lock
        // an occupied slot for writing while another port is being opened.
        let (tx, rx) = mpsc::sync_channel(CAPACITY);
        let serial = SERIAL
            .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
                (n <= usize::MAX / SLOTS).then_some(n + 1)
            })
            .map_err(|_| io::Error::other("numéros de ports MIDI épuisés"))?;
        for (index, cell) in REGISTRY.iter().enumerate() {
            if CLAIMED[index]
                .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
                .is_err()
            {
                continue;
            }
            let mut cell = cell.write().unwrap_or_else(|e| e.into_inner());
            let token = serial * SLOTS + index;
            *cell = Some(Registration { token, state, tx });
            return Ok(Self { token, rx });
        }
        Err(io::Error::other("aucune place pour un rappel MIDI"))
    }
}

impl Drop for Lease {
    fn drop(&mut self) {
        let mut cell = REGISTRY[self.token % SLOTS]
            .write()
            .unwrap_or_else(|e| e.into_inner());
        if matches!(cell.as_ref(), Some(slot) if slot.token == self.token) {
            *cell = None;
            CLAIMED[self.token % SLOTS].store(false, Ordering::Release);
        }
    }
}

/// A read guard protects the registration for just the callback. No waiting,
/// no allocation, no calls back into the MIDI API or lighting engine.
pub(super) fn dispatch(token: usize, visit: impl FnOnce(&Registration)) {
    if let Ok(cell) = REGISTRY[token % SLOTS].try_read() {
        if let Some(slot) = cell.as_ref() {
            if slot.token == token && !slot.state.stopping() {
                visit(slot);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn retired_tokens_never_deliver_to_another_port() {
        let old = Lease::reserve(Arc::default()).unwrap();
        let retired = old.token;
        drop(old);
        let next = Lease::reserve(Arc::default()).unwrap();
        assert_ne!(next.token, retired);
        for token in [retired, 0, usize::MAX] {
            dispatch(token, |slot| slot.reject());
        }
        dispatch(next.token, |slot| {
            assert!(slot.data(Instant::now(), &[0xf8]))
        });
        assert_eq!(next.rx.try_recv().unwrap().packet.as_bytes(), [0xf8]);
        assert!(next.rx.try_recv().is_err());
    }

    #[test]
    fn a_full_callback_fifo_latches_the_loss() {
        let state = Arc::<State>::default();
        let lease = Lease::reserve(state.clone()).unwrap();
        let at = Instant::now();
        for _ in 0..CAPACITY {
            dispatch(lease.token, |slot| assert!(slot.data(at, &[1])));
        }
        dispatch(lease.token, |slot| assert!(!slot.data(at, &[2])));
        assert!(state.check().is_err());
        assert_eq!(state.stats().dropped, 1);
        assert_eq!(lease.rx.try_iter().count(), CAPACITY);
    }

    #[test]
    fn concurrently_reopened_slots_reject_all_previous_callbacks() {
        std::thread::scope(|scope| {
            for lane in 0..4u8 {
                scope.spawn(move || {
                    let mut retired = [0; 8];
                    for n in 0..256usize {
                        let state = Arc::<State>::default();
                        let lease = Lease::reserve(state.clone()).unwrap();
                        for token in retired {
                            dispatch(token, |_| panic!("retired MIDI callback delivered"));
                        }
                        let value = [lane, n as u8];
                        dispatch(lease.token, |slot| {
                            assert!(slot.data(Instant::now(), &value));
                        });
                        assert_eq!(lease.rx.try_recv().unwrap().packet.as_bytes(), value);
                        state.check().unwrap();
                        retired[n % 8] = lease.token;
                        drop(lease);
                    }
                });
            }
        });
    }
}
