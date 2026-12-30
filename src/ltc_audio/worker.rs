//! Device APIs and shutdown remain on the capture thread. A stuck driver
//! retains the exclusive permit until it really exits.
use super::{Device, Feeder, State, FRAMES, MAX_AGE};
use std::{
    io,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc,
    },
    thread,
    time::{Duration, Instant},
};

const OPEN: Duration = Duration::from_secs(3);
const CLOSE: Duration = Duration::from_millis(500);

pub(super) struct Chunk {
    pub at: Instant,
    pub frames: usize,
}

pub(super) trait Driver {
    fn read(&mut self, samples: &mut [i16]) -> io::Result<Option<Chunk>>;
    fn health(&mut self) -> io::Result<()>;
    fn close(self) -> io::Result<()>;
}

pub(super) struct Permit(&'static AtomicBool);
impl Permit {
    fn take(gate: &'static AtomicBool) -> io::Result<Self> {
        gate.compare_exchange(false, true, Ordering::Acquire, Ordering::Relaxed)
            .map(|_| Self(gate))
            .map_err(|_| io::Error::new(io::ErrorKind::WouldBlock, "entrée audio déjà occupée"))
    }
}
impl Drop for Permit {
    fn drop(&mut self) {
        self.0.store(false, Ordering::Release);
    }
}

static QUARANTINED: AtomicBool = AtomicBool::new(false);

#[cfg(any(windows, target_os = "macos", target_os = "linux"))]
pub(super) fn quarantine() {
    QUARANTINED.store(true, Ordering::Release);
}
pub(super) fn reserve() -> io::Result<Permit> {
    static INPUT: AtomicBool = AtomicBool::new(false);
    let permit = Permit::take(&INPUT)?;
    if QUARANTINED.load(Ordering::Acquire) {
        return Err(io::Error::other(
            "libération audio incomplète, redémarrage requis",
        ));
    }
    Ok(permit)
}

fn wait<T>(rx: &mpsc::Receiver<io::Result<T>>, deadline: Duration) -> io::Result<T> {
    rx.recv_timeout(deadline).map_err(|error| match error {
        mpsc::RecvTimeoutError::Timeout => {
            io::Error::new(io::ErrorKind::TimedOut, "pilote audio sans réponse")
        }
        mpsc::RecvTimeoutError::Disconnected => io::Error::other("fil de capture interrompu"),
    })?
}

pub(super) fn list(
    query: impl FnOnce() -> io::Result<Vec<Device>> + Send + 'static,
) -> io::Result<Vec<Device>> {
    static LISTING: AtomicBool = AtomicBool::new(false);
    let permit = Permit::take(&LISTING)?;
    let (tx, rx) = mpsc::sync_channel(1);
    thread::Builder::new()
        .name("ltc-inventaire".into())
        .spawn(move || {
            let result = query();
            drop(permit);
            let _ = tx.send(result);
        })?;
    wait(&rx, OPEN)
}

pub(super) struct Worker {
    state: Arc<State>,
    thread: thread::JoinHandle<()>,
    done: mpsc::Receiver<io::Result<()>>,
}

impl Worker {
    pub(super) fn open<D: Driver>(
        feeder: Feeder,
        permit: Permit,
        create: impl FnOnce(Arc<State>) -> io::Result<D> + Send + 'static,
    ) -> io::Result<Self> {
        Self::launch(feeder, permit, create, OPEN)
    }

    fn launch<D: Driver>(
        feeder: Feeder,
        permit: Permit,
        create: impl FnOnce(Arc<State>) -> io::Result<D> + Send + 'static,
        deadline: Duration,
    ) -> io::Result<Self> {
        let state = feeder.state.clone();
        let (tx, rx) = mpsc::sync_channel(1);
        let (exit, done) = mpsc::sync_channel(1);
        let thread = thread::Builder::new()
            .name("ltc-capture".into())
            .spawn(move || {
                let mut driver = match create(feeder.state.clone()) {
                    Ok(driver) => driver,
                    Err(error) => {
                        drop(permit);
                        let _ = tx.send(Err(error));
                        return;
                    }
                };
                feeder.state.progress(Instant::now());
                if tx.send(feeder.state.check()).is_ok() {
                    capture(&mut driver, &feeder);
                }
                let result = driver.close();
                drop(permit);
                let _ = exit.send(result);
            })?;
        let worker = Self {
            state,
            thread,
            done,
        };
        wait(&rx, deadline)?;
        Ok(worker)
    }
    pub(super) fn close(self) -> io::Result<()> {
        self.cancel();
        wait(&self.done, CLOSE)
    }
    fn cancel(&self) {
        self.state.stop();
        self.thread.thread().unpark();
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        self.cancel();
    }
}

fn capture(driver: &mut impl Driver, feeder: &Feeder) {
    let state = &feeder.state;
    let mut samples = [0i16; FRAMES * 2];
    let mut checked = Instant::now();
    let mut polled = checked;
    while !state.inactive() {
        let now = Instant::now();
        state.watchdog(now);
        if state.inactive() {
            break;
        }
        if now.duration_since(checked) >= Duration::from_millis(250) {
            if driver.health().is_err() {
                state.fail("entrée audio disparue ou modifiée");
                break;
            }
            checked = now;
        }
        let data = &mut samples[..FRAMES * feeder.format.stride()];
        let result = driver.read(data);
        if state.inactive() {
            break;
        }
        // The callback timestamp is the worker receipt time on WinMM.
        // Never accept buffered data after the polling thread stalled.
        let received = Instant::now();
        if received.duration_since(polled) >= MAX_AGE {
            state.loss("fil de capture retardé");
            break;
        }
        polled = received;
        match result {
            Ok(Some(chunk)) => {
                if !(1..=FRAMES).contains(&chunk.frames)
                    || received < chunk.at
                    || received.duration_since(chunk.at) >= MAX_AGE
                {
                    state.loss("bloc du pilote audio incorrect ou périmé");
                    break;
                }
                if feeder
                    .push(chunk.at, &data[..chunk.frames * feeder.format.stride()])
                    .is_err()
                {
                    break;
                }
            }
            Ok(None) => thread::park_timeout(Duration::from_millis(1)),
            Err(_) => {
                state.loss("perte du flux audio");
                break;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::super::{inventory, valid_id, Stream, CAPACITY, IDLE};
    use super::*;

    #[test]
    fn explicit_inventory_is_bounded_and_uses_its_own_thread() {
        let parent = thread::current().id();
        let devices = list(move || {
            assert_ne!(thread::current().id(), parent);
            assert!(list(|| Ok(Vec::new())).is_err());
            inventory(vec![
                Device {
                    id: "Z-1".into(),
                    name: "\n".into(),
                },
                Device {
                    id: "A-2".into(),
                    name: "Grève\u{2028}\r\n🐱".into(),
                },
            ])
        })
        .unwrap();
        assert_eq!(
            (devices[0].name.as_str(), devices[1].name.as_str()),
            ("Grève🐱", "Z-1")
        );
        assert!(inventory(vec![devices[0].clone(); 2]).is_err());
        assert!(inventory(vec![devices[0].clone(); super::super::MAX_DEVICES + 1]).is_err());
        for key in ["", "bad/key", "dev:1", "test ", "entrée", "A_B", "a\0b"] {
            assert!(!valid_id(key));
        }
        assert!(valid_id(&"A".repeat(256)));
        assert!(!valid_id(&"A".repeat(257)));
        let devices = inventory(vec![Device {
            id: "long".into(),
            name: "🐱".repeat(256),
        }])
        .unwrap();
        assert_eq!(devices[0].name.len(), 512);
        assert_eq!(
            list(|| Err(io::ErrorKind::PermissionDenied.into()))
                .unwrap_err()
                .kind(),
            io::ErrorKind::PermissionDenied
        );
    }

    #[test]
    fn age_and_counter_boundaries_and_missing_sequences() {
        let state = State::new();
        let first = state.epoch + Duration::from_millis(100);
        state.progress(first);
        state.progress(state.epoch);
        state.watchdog(first + IDLE - Duration::from_micros(1));
        state.check().unwrap();
        state.watchdog(first + IDLE);
        assert!(state.check().is_err());
        state.watchdog(first + IDLE + IDLE);
        assert_eq!(state.stats().errors, 1);

        let (mut stream, tx) = Stream::memory(1, 1).unwrap();
        tx.next.set(1);
        tx.push(first, &[0]).unwrap();
        assert!(stream.try_recv().is_err());
        assert_eq!(stream.stats().dropped, 1);
        let (stream, tx) = Stream::memory(1, 1).unwrap();
        tx.next.set(u64::MAX);
        assert!(tx.push(first, &[0]).is_err());
        assert_eq!(stream.stats().dropped, 1);
        let (stream, tx) = Stream::memory(1, 1).unwrap();
        stream.state.blocks.store(u64::MAX, Ordering::Relaxed);
        tx.push(first, &[0]).unwrap();
        assert_eq!(stream.stats().blocks, u64::MAX);
        stream.cancel();
        stream.state.watchdog(first + IDLE);
        assert_eq!(stream.stats().errors, 0);
    }

    enum Mode {
        Output,
        Old,
        Future,
        Large,
        Empty,
        Overload,
        Error,
        CloseError,
    }
    struct Fake {
        mode: Mode,
        count: usize,
        done: mpsc::SyncSender<usize>,
    }
    impl Driver for Fake {
        fn read(&mut self, out: &mut [i16]) -> io::Result<Option<Chunk>> {
            assert_eq!(out.len(), FRAMES * 2);
            out[0] = i16::MIN;
            out[1] = i16::MAX;
            self.count += 1;
            let now = Instant::now();
            let (at, frames) = match self.mode {
                Mode::Output if self.count == 1 => (now, 1),
                Mode::Old => (now - MAX_AGE, 1),
                Mode::Future => (now + Duration::from_secs(2), 1),
                Mode::Large => (now, FRAMES + 1),
                Mode::Empty => (now, 0),
                Mode::Overload => (now, FRAMES),
                Mode::Error => return Err(io::Error::other("simulé")),
                _ => return Ok(None),
            };
            Ok(Some(Chunk { at, frames }))
        }
        fn health(&mut self) -> io::Result<()> {
            Ok(())
        }
        fn close(self) -> io::Result<()> {
            self.done.send(self.count).unwrap();
            if matches!(self.mode, Mode::CloseError) {
                return Err(io::Error::other("échec de fermeture simulé"));
            }
            Ok(())
        }
    }

    #[test]
    fn driver_io_is_isolated_and_faults_are_terminal() {
        static GATE: AtomicBool = AtomicBool::new(false);
        let main = thread::current().id();
        for mode in [
            Mode::Old,
            Mode::Future,
            Mode::Large,
            Mode::Empty,
            Mode::Overload,
            Mode::Error,
            Mode::Output,
            Mode::CloseError,
        ] {
            let output = matches!(mode, Mode::Output);
            let close_error = matches!(mode, Mode::CloseError);
            let flood = matches!(mode, Mode::Overload);
            let (mut stream, feeder) = Stream::memory(2, 2).unwrap();
            let (done, received) = mpsc::sync_channel(1);
            stream.worker = Some(
                Worker::open(feeder, Permit::take(&GATE).unwrap(), move |_| {
                    assert_ne!(thread::current().id(), main);
                    Ok(Fake {
                        mode,
                        count: 0,
                        done,
                    })
                })
                .unwrap(),
            );
            if output {
                let start = Instant::now();
                let block = loop {
                    assert!(start.elapsed() < Duration::from_secs(2));
                    if let Some(block) = stream.try_recv().unwrap() {
                        break block;
                    }
                    thread::yield_now();
                };
                assert_eq!(block.as_bytes(), &[255]);
                assert!(Permit::take(&GATE).is_err());
                stream.cancel();
                assert!(stream.try_recv().is_err());
                stream.close().unwrap();
                received.recv_timeout(OPEN).unwrap();
            } else if close_error {
                assert_eq!(
                    stream.close().unwrap_err().to_string(),
                    "échec de fermeture simulé"
                );
                received.recv_timeout(OPEN).unwrap();
            } else {
                let reads = received.recv_timeout(OPEN).unwrap();
                assert_eq!(reads, if flood { CAPACITY + 1 } else { 1 });
                assert!(stream.try_recv().is_err());
                assert_eq!(stream.stats().errors, 1);
                assert_eq!(stream.stats().dropped, 1);
                assert!(stream.close().is_err());
            }
            assert!(!GATE.load(Ordering::Acquire));
        }
    }

    struct Stalled {
        entered: mpsc::SyncSender<()>,
        resume: mpsc::Receiver<()>,
        closed: mpsc::SyncSender<()>,
    }
    impl Driver for Stalled {
        fn read(&mut self, _: &mut [i16]) -> io::Result<Option<Chunk>> {
            self.entered.send(()).unwrap();
            self.resume.recv_timeout(OPEN).unwrap();
            Ok(Some(Chunk {
                at: Instant::now(),
                frames: 1,
            }))
        }
        fn health(&mut self) -> io::Result<()> {
            Ok(())
        }
        fn close(self) -> io::Result<()> {
            self.closed.send(()).unwrap();
            Ok(())
        }
    }

    fn wait_release(gate: &AtomicBool) {
        let start = Instant::now();
        while gate.load(Ordering::Acquire) {
            assert!(start.elapsed() < OPEN);
            thread::yield_now();
        }
    }

    #[test]
    fn close_or_drop_during_a_stuck_read_does_not_release_an_active_device() {
        static GATE: AtomicBool = AtomicBool::new(false);
        for explicit in [true, false] {
            let (mut stream, feeder) = Stream::memory(1, 1).unwrap();
            let state = stream.state.clone();
            let (entered, busy) = mpsc::sync_channel(1);
            let (release, resume) = mpsc::sync_channel(1);
            let (closed, done) = mpsc::sync_channel(1);
            stream.worker = Some(
                Worker::open(feeder, Permit::take(&GATE).unwrap(), move |_| {
                    Ok(Stalled {
                        entered,
                        resume,
                        closed,
                    })
                })
                .unwrap(),
            );
            busy.recv_timeout(OPEN).unwrap();
            assert!(stream.try_recv().unwrap().is_none());
            if explicit {
                assert_eq!(stream.close().unwrap_err().kind(), io::ErrorKind::TimedOut);
            } else {
                drop(stream);
            }
            assert!(state.inactive());
            assert!(Permit::take(&GATE).is_err());
            release.send(()).unwrap();
            done.recv_timeout(OPEN).unwrap();
            wait_release(&GATE);
            assert_eq!(state.stats().samples, 0);
            assert_eq!(state.stats().errors, 0);
        }
    }

    #[test]
    fn lost_open_ack_cancels_late_creation_and_releases_permit_last() {
        static GATE: AtomicBool = AtomicBool::new(false);
        let (_stream, feeder) = Stream::memory(2, 1).unwrap();
        let (release, late) = mpsc::sync_channel(1);
        let (done, closed) = mpsc::sync_channel(1);
        let result = Worker::launch(
            feeder,
            Permit::take(&GATE).unwrap(),
            move |state| {
                late.recv_timeout(OPEN).unwrap();
                assert!(state.inactive());
                Ok(Fake {
                    mode: Mode::Output,
                    count: 0,
                    done,
                })
            },
            Duration::from_millis(10),
        );
        assert_eq!(result.err().unwrap().kind(), io::ErrorKind::TimedOut);
        assert!(Permit::take(&GATE).is_err());
        release.send(()).unwrap();
        assert_eq!(closed.recv_timeout(OPEN).unwrap(), 0);
        wait_release(&GATE);

        let (_stream, feeder) = Stream::memory(1, 1).unwrap();
        let result = Worker::open(feeder, Permit::take(&GATE).unwrap(), |_| {
            Err::<Fake, _>(io::ErrorKind::PermissionDenied.into())
        });
        assert_eq!(
            result.err().unwrap().kind(),
            io::ErrorKind::PermissionDenied
        );
        assert!(!GATE.load(Ordering::Acquire));
    }
}
