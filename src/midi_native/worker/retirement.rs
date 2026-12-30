//! Real queue and Playback, no thread, device, wait or wall-clock deadline.
use super::*;
use crate::midi_native::{Lease, Outbox, Output, Stats, CAPACITY, CUE_DRAINING};

const GROUP: [[u8; 3]; 3] = [[0x91, 42, 100], [0x81, 42, 0], [0xc1, 12, 0]];

#[derive(Copy, Clone, PartialEq, Eq)]
enum Cut {
    None,
    Revoke,
    Off,
    DeviceLost,
    OnFailure,
    OffFailure,
}

struct Probe {
    port: Option<Output>,
    key: &'static str,
    cut: Cut,
    wire: Vec<Vec<u8>>,
}

impl Sender for Probe {
    fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.wire.push(bytes.to_vec());
        let call = self.wire.len();
        if self.cut != Cut::None {
            if call == 1 {
                if self.cut == Cut::DeviceLost {
                    // No operator action. Loss during ON must preserve the
                    // physical fence until the compensating OFF returns.
                    return Err(io::ErrorKind::NotConnected.into());
                }
                if self.cut == Cut::Off {
                    self.port.take();
                } else {
                    self.port.as_mut().unwrap().revoke_cues();
                }
            }
            // Re-enter the editor at both ends of the pair. Even after a
            // hard OFF or an uncertain ON the worker still owes the OFF.
            if let Some(port) = &self.port {
                assert!(port.leased());
                assert_eq!(port.check_cue_retirement(), Err(CUE_DRAINING));
                assert!(port.lease().is_err());
            }
            assert_eq!(
                check_input_key(self.key).unwrap_err().kind(),
                io::ErrorKind::WouldBlock
            );
            assert!(check_input_key(&self.key.to_ascii_uppercase()).is_ok());
            assert_eq!(
                Destination::reserve(self.key.to_owned(), &Arc::default())
                    .err()
                    .unwrap()
                    .to_string(),
                CUE_DRAINING
            );
            if (call == 1 && self.cut == Cut::OnFailure)
                || (call == 2 && self.cut == Cut::OffFailure)
            {
                return Err(io::ErrorKind::BrokenPipe.into());
            }
        }
        Ok(())
    }

    fn close(self) -> io::Result<()> {
        Ok(())
    }
}

fn script(key: &'static str, cut: Cut) -> (Destination, Playback<Probe>) {
    let state = Arc::<State>::default();
    let key_guard = Destination::reserve(key.into(), &state).unwrap();
    let (tx, rx) = mpsc::sync_channel(CAPACITY);
    let pulse = Pulse {
        thread: thread::current(),
        progress: Arc::new(Progress::new()),
    };
    let port = Output::new(state.clone(), Outbox::Native(tx, pulse), None);
    let playback = Playback {
        port: Probe {
            port: Some(port),
            key,
            cut,
            wire: Vec::new(),
        },
        state,
        rx,
    };
    (key_guard, playback)
}

fn enqueue(lease: &Lease, at: Instant, group: &[[u8; 3]]) {
    lease
        .0
        .queue
        .upgrade()
        .unwrap()
        .admit_at(Pending::group(at, lease.0.ticket, group), || at)
        .unwrap();
}

fn deliver(play: &mut Playback<Probe>, at: Instant) -> io::Result<()> {
    let order = play.rx.try_recv().unwrap();
    play.deliver(order, || at)
}

#[test]
fn revoked_note_pair_holds_only_its_key_even_after_port_removal_or_driver_failure() {
    let key = "retire-pair";
    for cut in [
        Cut::Revoke,
        Cut::Off,
        Cut::DeviceLost,
        Cut::OnFailure,
        Cut::OffFailure,
    ] {
        let (dest, mut play) = script(key, cut);
        let state = play.state.clone();
        let old = play.port.port.as_ref().unwrap().lease().unwrap();
        let at = Instant::now();
        for _ in 0..2 {
            enqueue(&old, at, &GROUP);
        }
        let error = matches!(cut, Cut::DeviceLost | Cut::OnFailure | Cut::OffFailure);
        assert_eq!(deliver(&mut play, at).is_err(), error);
        assert_eq!(play.port.wire, GROUP[..2]);
        assert!(!old.valid());
        assert!(check_input_key(key).is_err());
        // Shutdown drains, but must not play, the second group.
        play.close().unwrap();
        assert_eq!(
            state.stats(),
            Stats {
                packets: if error { 1 } else { 2 },
                bytes: if error { 3 } else { 6 },
                dropped: if error { 5 } else { 4 },
                errors: u64::from(error),
            }
        );
        assert!(!state.has_cues());
        check_input_key(key).unwrap();
        drop(dest);
        let (_next_key, mut next) = script(key, Cut::None);
        let lease = next.port.port.as_ref().unwrap().lease().unwrap();
        old.revoke();
        assert!(lease.valid());
        assert!(next.port.wire.is_empty() && next.rx.try_recv().is_err());
        enqueue(&lease, at, &[[0xc2, 10, 0]]);
        deliver(&mut next, at).unwrap();
        assert_eq!(next.port.wire, [[0xc2, 10]]);
    }
}

#[test]
fn revoked_full_fifo_cannot_poison_or_replay_into_a_new_plan() {
    let key = "retire-full";
    let (_dest, mut play) = script(key, Cut::None);
    let at = Instant::now();
    let old = play.port.port.as_ref().unwrap().lease().unwrap();
    for _ in 0..CAPACITY {
        enqueue(&old, at, &GROUP);
    }
    old.revoke();
    let port = play.port.port.as_mut().unwrap();
    assert_eq!(port.lease().err(), Some(CUE_DRAINING));
    let manual = port.send(&[0xf8]).unwrap_err();
    assert_eq!(manual.kind(), io::ErrorKind::WouldBlock);
    assert_eq!(manual.to_string(), CUE_DRAINING);
    port.check().unwrap();
    let later = at + MAX_AGE;
    for _ in 1..CAPACITY {
        deliver(&mut play, later).unwrap();
    }
    let port = play.port.port.as_ref().unwrap();
    assert_eq!(port.lease().err(), Some(CUE_DRAINING));
    assert!(port.leased() && check_input_key(key).is_err());
    deliver(&mut play, later).unwrap();
    assert!(play.port.wire.is_empty());
    let port = play.port.port.as_ref().unwrap();
    assert!(!port.leased());
    check_input_key(key).unwrap();
    let next = port.lease().unwrap();
    old.revoke();
    enqueue(&next, later, &[[0xb0, 60, 127]]);
    deliver(&mut play, later).unwrap();
    assert_eq!(play.port.wire, [[0xb0, 60, 127]]);
    assert_eq!(
        play.state.stats(),
        Stats {
            packets: 1,
            bytes: 3,
            dropped: (CAPACITY * GROUP.len() + 1) as u64,
            errors: 0,
        }
    );
    assert!(next.valid());
}

#[test]
fn manual_fifo_markers_neither_clear_the_old_debt_nor_extend_it() {
    let (_dest, mut play) = script("retire-manual", Cut::None);
    let port = play.port.port.as_ref().unwrap();
    let at = Instant::now();
    let lease = port.lease().unwrap();
    for value in [0x10, 0x20] {
        enqueue(&lease, at, &GROUP);
        port.queue
            .admit_at(Pending::single(at, &[0xb1, 7, value]), || at)
            .unwrap();
    }
    drop(lease);
    deliver(&mut play, at).unwrap();
    deliver(&mut play, at).unwrap();
    assert!(play.port.port.as_ref().unwrap().lease().is_err());
    deliver(&mut play, at).unwrap();
    let new = play.port.port.as_ref().unwrap().lease().unwrap();
    enqueue(&new, at, &[[0xc0, 90, 0]]);
    deliver(&mut play, at).unwrap();
    deliver(&mut play, at).unwrap();
    assert_eq!(
        play.port.wire,
        [vec![0xb1, 7, 0x10], vec![0xb1, 7, 0x20], vec![0xc0, 90]]
    );
    assert_eq!(play.state.stats().dropped, 6);
    assert_eq!(play.state.stats().errors, 0);
    assert!(!play.state.has_cues());
}

#[test]
fn a_preempted_producer_and_a_failed_enqueue_release_their_counts() {
    let (_dest, play) = script("retire-dead", Cut::None);
    let port = play.port.port.as_ref().unwrap();
    let old = port.lease().unwrap();
    let at = Instant::now();
    let mut delayed = Pending::group(at, old.0.ticket, &GROUP);
    old.revoke();
    let new = port.lease().unwrap();
    assert!(delayed.protect_cue(&play.state).is_err());
    drop(delayed);
    assert!(!play.state.has_cues());
    assert!(new.valid());
    drop(play.rx);
    let result = port
        .queue
        .admit_at(Pending::group(at, new.0.ticket, &GROUP), || at);
    assert!(result.is_err() && !new.valid());
    assert!(!play.state.has_cues());
    assert_eq!(play.state.stats().errors, 1);
    assert_eq!(play.state.stats().dropped, GROUP.len() as u64);
}

#[test]
fn abort_or_receiver_abandonment_cannot_retain_an_unwritten_group() {
    let key = "retire-discard";
    for abort in [true, false] {
        let (dest, mut play) = script(key, Cut::None);
        let state = play.state.clone();
        let old = play.port.port.as_ref().unwrap().lease().unwrap();
        let at = Instant::now();
        for _ in 0..3 {
            enqueue(&old, at, &GROUP);
        }
        if abort {
            state.abort();
            deliver(&mut play, at).unwrap();
            assert!(play.port.wire.is_empty() && state.has_cues());
            play.close().unwrap();
            assert_eq!(state.stats().dropped, 9);
        } else {
            // An abandoned driver drops the receiver before its physical
            // reservation, even when close() cannot run (e.g. unwinding).
            drop(play.rx);
            assert!(play.port.wire.is_empty());
        }
        assert!(!state.has_cues());
        check_input_key(key).unwrap();
        assert!(Destination::reserve(key.into(), &Arc::default()).is_err());
        drop(dest);
        assert!(Destination::reserve(key.into(), &Arc::default()).is_ok());
        assert_eq!(state.stats().packets, 0);
    }
}

#[cfg(unix)]
#[test]
fn raw_midi_does_not_restart_a_cancelled_or_late_cue_but_completes_an_accepted_prefix() {
    use crate::midi_native::linux::transmit_while;
    use std::sync::atomic::AtomicBool;

    struct Refuse {
        lease: Lease,
        cut: bool,
        advanced: Arc<AtomicBool>,
        partial: bool,
        kind: io::ErrorKind,
        wire: Vec<u8>,
    }
    impl io::Write for Refuse {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            if !self.advanced.swap(true, Ordering::Relaxed) {
                if self.cut {
                    self.lease.revoke();
                }
                if self.partial {
                    self.wire.push(bytes[0]);
                    return Ok(1);
                }
                return Err(self.kind.into());
            }
            self.wire.extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            panic!("the driver must never flush")
        }
    }
    impl Sender for Refuse {
        // Compensating OFF, even if the initial ON was inconclusive.
        fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
            assert_eq!(bytes, GROUP[1]);
            self.wire.extend_from_slice(bytes);
            Ok(())
        }
        fn write_cue(&mut self, bytes: &[u8], retry: &mut dyn FnMut() -> bool) -> io::Result<bool> {
            transmit_while(self, bytes, retry, || {})
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }

    let at = Instant::now();
    for kind in [io::ErrorKind::Interrupted, io::ErrorKind::WouldBlock] {
        for partial in [false, true] {
            for cut in [false, true] {
                let (_dest, pass) = script("retire-raw", Cut::None);
                let lease = pass.port.port.as_ref().unwrap().lease().unwrap();
                enqueue(&lease, at, &GROUP);
                let advanced = Arc::<AtomicBool>::default();
                let mut play = Playback {
                    port: Refuse {
                        lease,
                        cut,
                        advanced: advanced.clone(),
                        partial,
                        kind,
                        wire: vec![],
                    },
                    state: pass.state,
                    rx: pass.rx,
                };
                let order = play.rx.try_recv().unwrap();
                let result = play.deliver(order, || {
                    if advanced.load(Ordering::Relaxed) {
                        at + MAX_AGE
                    } else {
                        at
                    }
                });
                assert_eq!(result.is_ok(), cut);
                let expected = if partial {
                    GROUP[..2].concat()
                } else {
                    GROUP[1].to_vec()
                };
                assert_eq!(play.port.wire, expected);
                assert_eq!(play.state.stats().dropped, if partial { 1 } else { 2 });
                assert_eq!(play.state.stats().errors, u64::from(!cut));
                assert_eq!(play.state.stats().bytes, expected.len() as u64);
                assert!(!play.state.has_cues());
            }
        }
    }
}

#[test]
fn delayed_off_completion_and_old_callbacks_cannot_cut_the_next_same_key_pair() {
    // The callback re-enters the editor at the last instant before the
    // driver returns, at either side of the old ON/OFF pair.
    struct Late {
        output: Output,
        old: Lease,
        fresh: Option<Lease>,
        cut_at: usize,
        wire: Vec<Vec<u8>>,
    }
    impl Sender for Late {
        fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
            self.wire.push(bytes.to_vec());
            let n = self.wire.len();
            if n == self.cut_at {
                self.output.revoke_cues();
            }
            if (self.cut_at..=2).contains(&n) {
                assert!(!self.old.valid());
                assert_eq!(self.output.lease().err(), Some(CUE_DRAINING));
            }
            if n > 2 {
                self.old.revoke();
                assert!(self.fresh.as_ref().unwrap().valid());
            }
            Ok(())
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }

    let at = Instant::now();
    for cut_at in [1, 2] {
        let (_key, mut first) = script("same-key-late", Cut::None);
        let output = first.port.port.take().unwrap();
        let old = output.lease().unwrap();
        for _ in 0..2 {
            enqueue(&old, at, &GROUP);
        }
        let mut play = Playback {
            port: Late {
                output,
                old,
                fresh: None,
                cut_at,
                wire: vec![],
            },
            rx: first.rx,
            state: first.state,
        };
        let next = play.rx.try_recv().unwrap();
        play.deliver(next, || at).unwrap();
        assert_eq!(play.port.wire, GROUP[..2]);
        assert_eq!(play.port.output.lease().err(), Some(CUE_DRAINING));
        let later = at + MAX_AGE;
        let stale = play.rx.try_recv().unwrap();
        play.deliver(stale, || later).unwrap();
        let fresh = play.port.output.lease().unwrap();
        let new = [[0x91, 42, 61], [0x81, 42, 0], [0xc1, 88, 0]];
        enqueue(&fresh, later, &new);
        play.port.fresh = Some(fresh);
        let pending = play.rx.try_recv().unwrap();
        play.deliver(pending, || later).unwrap();
        assert_eq!(
            play.port.wire,
            [
                GROUP[0].to_vec(),
                GROUP[1].to_vec(),
                new[0].to_vec(),
                new[1].to_vec(),
                vec![0xc1, 88]
            ]
        );
        assert_eq!(
            play.state.stats(),
            Stats {
                packets: 5,
                bytes: 14,
                dropped: 4,
                errors: 0
            }
        );
        assert!(play.rx.try_recv().is_err());
        play.close().unwrap();
    }
}
