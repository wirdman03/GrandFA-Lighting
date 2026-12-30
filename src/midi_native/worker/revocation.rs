//! Native consumer, memory driver, fixed clocks. No MIDI API or endpoint.
use super::*;
use crate::midi_native::{Outbox, Output, Stats, CAPACITY};

const NOTE: [u8; 3] = [0x91, 60, 88];
const OFF: [u8; 3] = [0x81, 60, 0];
const CUE: [[u8; 3]; 3] = [[0x91, 43, 90], [0x81, 43, 0], [0xc1, 20, 0]];

#[derive(Default)]
struct Wire {
    messages: Vec<Vec<u8>>,
    closes: usize,
}

type Log = Arc<Mutex<Wire>>;

struct Port {
    key: &'static str,
    handle: Option<Output>,
    log: Log,
    cut_at: usize,
    fail_at: usize,
}

impl Sender for Port {
    fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
        let mut wire = self.log.lock().unwrap();
        wire.messages.push(bytes.to_vec());
        if wire.messages.len() == self.cut_at {
            self.handle.take();
        }
        if self.handle.is_none() {
            assert!(Destination::reserve(self.key.into(), &Arc::default()).is_err());
        }
        if self.fail_at == wire.messages.len() {
            return Err(io::ErrorKind::NotConnected.into());
        }
        Ok(())
    }

    fn close(self) -> io::Result<()> {
        self.log.lock().unwrap().closes += 1;
        Ok(())
    }
}

fn open(key: &'static str) -> (Destination, Playback<Port>, Log) {
    let state = Arc::<State>::default();
    let reservation = Destination::reserve(key.into(), &state).unwrap();
    let (tx, rx) = mpsc::sync_channel(CAPACITY);
    let pulse = Pulse {
        thread: thread::current(),
        progress: Arc::new(Progress::new()),
    };
    let log = Log::default();
    let port = Port {
        key,
        handle: Some(Output::new(state.clone(), Outbox::Native(tx, pulse), None)),
        log: log.clone(),
        cut_at: 0,
        fail_at: 0,
    };
    (reservation, Playback { port, rx, state }, log)
}

fn queue(play: &Playback<Port>, at: Instant, bytes: &[u8]) {
    let output = play.port.handle.as_ref().unwrap();
    output
        .queue
        .admit_at(Pending::single(at, bytes), || at)
        .unwrap();
}

fn consume(play: &mut Playback<Port>, at: Instant) -> io::Result<()> {
    let next = play.rx.try_recv().unwrap();
    play.deliver(next, || at)
}

#[test]
fn switch_during_manual_on_releases_only_the_old_key_not_its_cancelled_backlog() {
    let key = "revoke-manual-cut";
    let (old_key, mut old, log) = open(key);
    let at = Instant::now();
    old.port.cut_at = 1;
    let lease = old.port.handle.as_ref().unwrap().lease().unwrap();
    queue(&old, at, &NOTE);
    queue(&old, at, &OFF);
    queue(&old, at, &[0x92, 21, 77]);
    let q = lease.0.queue.upgrade().unwrap();
    q.admit_at(Pending::group(at, lease.0.ticket, &CUE), || at)
        .unwrap();
    consume(&mut old, at).unwrap();
    assert!(!lease.valid());
    assert!(lease.send(at, &CUE).is_err());
    let (_other_key, mut other, fresh) = open("revoke-next");
    let next = other.port.handle.as_ref().unwrap().lease().unwrap();
    queue(&other, at, &[0xb1, 60, 11]);
    consume(&mut other, at).unwrap();
    old.close().unwrap();
    assert_eq!(log.lock().unwrap().messages, [NOTE, OFF]);
    assert_eq!(log.lock().unwrap().closes, 1);
    assert_eq!(fresh.lock().unwrap().messages, [[0xb1, 60, 11]]);
    assert_eq!(
        q.state.stats(),
        Stats {
            packets: 2,
            bytes: 6,
            dropped: 5,
            errors: 0
        }
    );
    drop(old_key);
    let (_again, mut reopened, back) = open(key);
    lease.revoke();
    assert!(next.valid());
    assert!(back.lock().unwrap().messages.is_empty());
    queue(&reopened, at, &[0xf8]);
    consume(&mut reopened, at).unwrap();
    reopened.close().unwrap();
    other.close().unwrap();
    assert_eq!(back.lock().unwrap().messages, [[0xf8]]);
}

#[test]
fn expiration_of_an_off_cannot_strand_the_note() {
    let (_key, mut play, log) = open("revoke-manual-late");
    let at = Instant::now();
    queue(&play, at, &NOTE);
    queue(&play, at, &OFF);
    consume(&mut play, at).unwrap();
    assert!(consume(&mut play, at + MAX_AGE).is_err());
    let state = play.state.clone();
    play.close().unwrap();
    assert_eq!(log.lock().unwrap().messages, [NOTE, OFF]);
    assert_eq!(
        state.stats(),
        Stats {
            packets: 2,
            bytes: 6,
            dropped: 1,
            errors: 1
        }
    );
}

#[cfg(unix)]
#[test]
fn raw_manual_retry_stops_after_abort_unless_a_prefix_was_accepted() {
    use crate::midi_native::linux::transmit_while;
    use std::io::Write;

    struct Raw {
        state: Arc<State>,
        prefix: bool,
        wire: Vec<u8>,
    }
    impl Write for Raw {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            if !self.state.aborted() {
                self.state.abort();
                if !self.prefix {
                    return Err(io::ErrorKind::WouldBlock.into());
                }
                self.wire.push(bytes[0]);
                return Ok(1);
            }
            self.wire.extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            unreachable!()
        }
    }
    impl Sender for Raw {
        fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
            transmit_while(self, bytes, || true, || {}).map(|_| ())
        }
        fn write_cue(&mut self, bytes: &[u8], retry: &mut dyn FnMut() -> bool) -> io::Result<bool> {
            transmit_while(self, bytes, retry, || {})
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }
    let at = Instant::now();
    for prefix in [false, true] {
        let state = Arc::<State>::default();
        let port = Raw {
            state: state.clone(),
            prefix,
            wire: vec![],
        };
        let (_, rx) = mpsc::channel();
        let mut play = Playback { state, port, rx };
        play.deliver(Pending::single(at, &NOTE), || at).unwrap();
        assert_eq!(play.port.wire, if prefix { NOTE.to_vec() } else { vec![] });
        assert_eq!(play.state.stats().dropped, u64::from(!prefix));
    }
}

#[test]
fn manual_keys_are_independent_of_pulses_and_ordinary_revocation() {
    let (_key, mut play, log) = open("revoke-pulses");
    let at = Instant::now();
    let out = play.port.handle.as_ref().unwrap();
    let old = out.lease().unwrap();
    let pair = [NOTE, OFF];
    // Same key as the cue, and a different key on the same channel.
    let manual = [NOTE, NOTE, [0x91, 70, 99], [0x92, 60, 1]];
    for bytes in manual {
        queue(&play, at, &bytes);
    }
    let q = old.0.queue.upgrade().unwrap();
    q.admit_at(Pending::group(at, old.0.ticket, &pair), || at)
        .unwrap();
    q.admit_at(Pending::group(at, old.0.ticket, &CUE), || at)
        .unwrap();
    for _ in 0..manual.len() + 1 {
        consume(&mut play, at).unwrap();
    }
    old.revoke();
    consume(&mut play, at).unwrap();
    let mut expected = manual.to_vec();
    expected.extend(pair);
    assert_eq!(log.lock().unwrap().messages, expected);
    let done = [[0x92, 60, 0], [0x91, 31, 61], [0x81, 31, 78]];
    for bytes in done {
        queue(&play, at, &bytes);
        consume(&mut play, at).unwrap();
    }
    expected.extend(done);
    play.close().unwrap();
    expected.extend([OFF, [0x81, 70, 0]]);
    assert_eq!(log.lock().unwrap().messages, expected);
    assert_eq!(q.state.stats().dropped, CUE.len() as u64);
    assert_eq!(q.state.stats().packets, expected.len() as u64);
}

#[test]
fn uncertain_on_and_failed_off_are_not_replayed_or_acknowledged() {
    let key = "revoke-uncertain";
    let at = Instant::now();
    for fail_at in [1, 2, 3] {
        let (_key, mut play, log) = open(key);
        let state = play.state.clone();
        play.port.fail_at = fail_at;
        queue(&play, at, &NOTE);
        assert_eq!(consume(&mut play, at).is_err(), fail_at == 1);
        if fail_at == 2 {
            queue(&play, at, &OFF);
            assert!(consume(&mut play, at).is_err());
        }
        if fail_at == 3 {
            queue(&play, at, &[0x9f, 127, 1]);
            consume(&mut play, at).unwrap();
        }
        let result = play.close();
        assert_eq!(result.is_err(), fail_at == 3);
        let wire = log.lock().unwrap();
        if fail_at == 3 {
            assert_eq!(wire.messages, [NOTE, [0x9f, 127, 1], OFF, [0x8f, 127, 0]]);
        } else {
            assert_eq!(wire.messages, [NOTE, OFF]);
        }
        assert_eq!(wire.closes, 1);
        assert_eq!(state.stats().dropped, 1);
        assert_eq!(state.stats().errors, 1);
        assert_eq!(state.stats().packets, wire.messages.len() as u64 - 1);
        assert!(state.check().is_err());
    }
}

#[test]
fn every_key_is_released_at_most_once_even_after_repeated_manual_on() {
    let (_key, mut play, log) = open("revoke-all");
    let at = Instant::now();
    for channel in 0..16 {
        for key in 0..128 {
            for velocity in [1, 127] {
                queue(&play, at, &[0x90 | channel, key, velocity]);
                consume(&mut play, at).unwrap();
            }
        }
    }
    play.close().unwrap();
    let wire = log.lock().unwrap();
    assert_eq!(wire.messages.len(), 3 * 2048);
    for (n, packet) in wire.messages[2 * 2048..].iter().enumerate() {
        assert_eq!(*packet, [0x80 | (n / 128) as u8, (n % 128) as u8, 0]);
    }
}

#[test]
fn memory_cannot_report_a_successful_release_on_a_lost_or_full_wire() {
    for full in [true, false] {
        let (mut output, receiver) = Output::memory();
        let state = output.queue.state.clone();
        output.send(&NOTE).unwrap();
        if full {
            for _ in 1..CAPACITY {
                output.send(&[0xf8]).unwrap();
            }
        } else {
            drop(receiver);
        }
        let err = output.close().unwrap_err();
        assert_eq!(
            err.kind(),
            if full {
                io::ErrorKind::WouldBlock
            } else {
                io::ErrorKind::BrokenPipe
            }
        );
        assert_eq!(state.stats().errors, 1);
        assert_eq!(state.stats().dropped, 1);
        assert_eq!(
            state.stats().packets,
            if full { CAPACITY as u64 } else { 1 }
        );
    }
}

#[test]
fn timeout_keeps_the_original_key_pinned_through_a_blocked_release() {
    struct Gate(mpsc::Sender<Vec<u8>>, mpsc::Receiver<()>);
    impl Sender for Gate {
        fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
            self.0.send(bytes.to_vec()).unwrap();
            if bytes == OFF {
                self.1.recv_timeout(OPEN).unwrap();
            }
            Ok(())
        }
        fn close(self) -> io::Result<()> {
            self.0.send(vec![]).unwrap();
            Ok(())
        }
    }
    let key = "revoke-timeout";
    let (tx, wire) = mpsc::channel();
    let (resume, gate) = mpsc::channel();
    let mut old = Output::with_id(Some(key.into()), move || Ok(Gate(tx, gate))).unwrap();
    old.send(&NOTE).unwrap();
    assert_eq!(wire.recv_timeout(OPEN).unwrap(), NOTE);
    assert_eq!(old.close().unwrap_err().kind(), io::ErrorKind::TimedOut);
    assert_eq!(wire.recv_timeout(OPEN).unwrap(), OFF);
    assert!(Destination::reserve(key.into(), &Arc::default()).is_err());
    assert_eq!(
        check_input_key(key).unwrap_err().kind(),
        io::ErrorKind::WouldBlock
    );
    let (_dest, mut fresh, log) = open("revoke-independent");
    let at = Instant::now();
    queue(&fresh, at, &[0xb1, 12, 120]);
    consume(&mut fresh, at).unwrap();
    resume.send(()).unwrap();
    assert!(wire.recv_timeout(OPEN).unwrap().is_empty());
    assert_eq!(
        wire.recv_timeout(OPEN),
        Err(mpsc::RecvTimeoutError::Disconnected)
    );
    assert_eq!(log.lock().unwrap().messages, [[0xb1, 12, 120]]);
    fresh.close().unwrap();
}
