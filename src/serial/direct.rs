//! Host-timed 250 kbit/s DMX output. No USB Pro envelope, receive path,
//! discovery, replay or watchdog retransmission. The renderer only posts a
//! snapshot. All driver calls and timing waits belong to the serial worker.
use super::Ack;
use lanterne::engine::Engine;
use std::{
    collections::BTreeMap,
    sync::{
        atomic::{
            AtomicBool, AtomicU64, AtomicU8,
            Ordering::{Acquire, Relaxed, Release},
        },
        mpsc, Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};

use std::io::{self, Write};

// Calls run on the dedicated driver, never on the renderer.
pub(super) trait Line: Write + Send + 'static {
    fn verify(&mut self) -> io::Result<()>;
    fn queued(&mut self) -> io::Result<u32>;
    fn set_break(&mut self, active: bool) -> io::Result<()>;
    fn discard(&mut self) -> io::Result<()>;
    fn restore(&mut self) -> io::Result<()>;
}

// 513 slots x 11 bits at 250 kbit/s = 22.572 ms. Leave a separate
// guard even on drivers whose "empty" only describes the OS queue.
const ON_WIRE: Duration = Duration::from_millis(25);
const PERIOD: Duration = Duration::from_millis(33);
const BREAK: Duration = Duration::from_micros(180);
const MARK: Duration = Duration::from_micros(24);
const LIMIT: Duration = Duration::from_millis(100);
const RETRY: Duration = Duration::from_micros(500);
const DRIVER: u8 = 1;
const WRITE: u8 = 2;
const STALL: u8 = 3;

type Reply = Result<String, String>;

trait Clock {
    fn now(&self) -> Instant;
    fn sleep(&self, delay: Duration);
}

struct Wall;
impl Clock for Wall {
    fn now(&self) -> Instant {
        Instant::now()
    }
    fn sleep(&self, delay: Duration) {
        thread::sleep(delay);
    }
}

struct Frame {
    epoch: u64,
    at: Instant,
    slots: [u8; 512],
}

struct Sample {
    epoch: u64,
    completed_at: Instant,
    serial: u64,
    data: [u8; 513],
}

#[derive(Default)]
struct Shared {
    shutdown: AtomicBool,
    desired: AtomicU64,
    active: AtomicU64,
    fault: AtomicU8,
    latest: Mutex<Option<Frame>>,
    simulation: Option<Mutex<Option<Sample>>>,
    sent: AtomicU64,
    dropped: AtomicU64,
    blocked: AtomicU64,
}

impl Shared {
    fn enabled(&self, epoch: u64) -> bool {
        epoch > 0
            && self.active.load(Acquire) == epoch
            && self.desired.load(Acquire) == epoch
            && self.fault.load(Acquire) == 0
            && !self.shutdown.load(Acquire)
    }
    fn fail(&self, code: u8) {
        let _ = self.fault.compare_exchange(0, code, Release, Relaxed);
        self.desired.store(0, Release);
        self.active.store(0, Release);
    }
    fn skip(&self) {
        self.dropped.fetch_add(1, Relaxed);
    }
    fn flush(&self) {
        self.active.store(0, Release);
        if self.latest.lock().unwrap().take().is_some() {
            self.skip();
        }
        if let Some(sample) = &self.simulation {
            *sample.lock().unwrap() = None;
        }
    }
    fn status(&self, epoch: u64, universe: u16) -> String {
        let mode = if self.simulation.is_some() {
            "LABRAW"
        } else {
            "RAW"
        };
        let armed = self.enabled(epoch);
        let fault = match self.fault.load(Acquire) {
            0 => "-",
            STALL => "STALL",
            WRITE => "WRITE",
            _ => "DRIVER",
        };
        let armed = armed && fault == "-";
        let u = if armed { universe } else { 0 };
        format!("USB STATUS mode={mode} armed={armed} source=0 universe={u} fault={fault} sent={} dropped={} blocked={} received=0 applied=0 ignored=0 invalid=0",
            self.sent.load(Relaxed), self.dropped.load(Relaxed), self.blocked.load(Relaxed))
    }
    fn sample(&self, epoch: u64, universe: u16, timed: bool) -> Reply {
        let lock = self
            .simulation
            .as_ref()
            .ok_or("simulation requise")?
            .try_lock()
            .map_err(|_| "échantillon en cours, relire")?;
        let frame = lock
            .as_ref()
            .filter(|s| s.epoch == epoch && self.enabled(epoch))
            .ok_or("aucune trame simulée disponible")?;
        Ok(super::sample_line(
            "SAMPLE",
            universe,
            frame.serial,
            &frame.data,
            frame.completed_at,
            timed,
        ))
    }
}

// OFF is an ordered barrier. A reply on this command means the previous
// work has quiesced, even if a normal render turn has already revoked it.
enum Order {
    Start(u64, u16, Ack),
    Stop(Ack),
}

struct Driver<C> {
    shared: Arc<Shared>,
    line: Box<dyn Line>,
    clock: C,
    next: Instant,
    cleanup: bool,
    writing: bool,
}

impl<C: Clock> Driver<C> {
    fn new(shared: Arc<Shared>, line: Box<dyn Line>, clock: C) -> Self {
        Self {
            next: clock.now(),
            shared,
            line,
            clock,
            cleanup: true,
            writing: false,
        }
    }

    // Guard the minimum intervals even if an interrupted system sleep
    // returns early. All deadlines are monotonic and local to this driver.
    fn hold(&self, delay: Duration) {
        let until = self.clock.now() + delay;
        while let Some(left) = until.checked_duration_since(self.clock.now()) {
            if left.is_zero() {
                break;
            }
            self.clock.sleep(left);
        }
    }

    fn prepare(&mut self) -> bool {
        if self.line.verify().is_err() || self.line.queued().ok() != Some(0) {
            self.shared.fail(DRIVER);
            return false;
        }
        true
    }

    fn order(&mut self, order: Order) {
        let p = self.shared.clone();
        p.flush();
        match order {
            Order::Stop(reply) => reply.finish(Ok(p.status(0, 0))),
            Order::Start(epoch, universe, reply) => {
                if p.fault.load(Acquire) != 0
                    || p.desired.load(Acquire) != epoch
                    || p.shutdown.load(Acquire)
                    || !self.prepare()
                {
                    reply.finish(Err("armement direct refusé ou annulé".into()));
                    return;
                }
                p.active.store(epoch, Release);
                if p.enabled(epoch) {
                    reply.finish(Ok(p.status(epoch, universe)));
                } else {
                    p.flush();
                    reply.finish(Err("armement direct interrompu".into()));
                }
            }
        }
    }

    fn write_frame(
        &mut self,
        frame: &Frame,
        data: &[u8; 513],
        started: Instant,
    ) -> Result<bool, u8> {
        let mut offset = 0;
        while offset < data.len() {
            let now = self.clock.now();
            if now.saturating_duration_since(started) >= LIMIT {
                return Err(STALL);
            }
            // Once a prefix has been accepted, finish this image only.
            // The next command cannot be acknowledged until this returns.
            if offset == 0
                && (!self.shared.enabled(frame.epoch)
                    || now.saturating_duration_since(frame.at) >= LIMIT)
            {
                return Ok(false);
            }
            match self.line.write(&data[offset..]) {
                Ok(n) if n > 0 && n <= data.len() - offset => offset += n,
                Err(e)
                    if matches!(
                        e.kind(),
                        io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                    ) =>
                {
                    self.shared.blocked.fetch_add(1, Relaxed);
                    self.hold(RETRY);
                }
                _ => return Err(WRITE),
            }
        }
        Ok(true)
    }

    fn transmit(&mut self, frame: Frame) -> Result<(), u8> {
        let p = self.shared.clone();
        let mut data = [0; 513];
        data[1..].copy_from_slice(&frame.slots);
        let started = self.clock.now();
        if !p.enabled(frame.epoch) || started.saturating_duration_since(frame.at) >= LIMIT {
            p.skip();
            return Ok(());
        }
        self.line.verify().map_err(|_| DRIVER)?;
        if self.line.queued().map_err(|_| DRIVER)? != 0 {
            return Err(STALL);
        }
        let now = self.clock.now();
        if now.saturating_duration_since(started) >= LIMIT {
            return Err(STALL);
        }
        if !p.enabled(frame.epoch) || now.saturating_duration_since(frame.at) >= LIMIT {
            p.skip();
            return Ok(());
        }
        // Never replay deadlines missed during work or sleep.
        let asserted = self.line.set_break(true);
        self.next = self.clock.now() + PERIOD;
        self.hold(BREAK);
        let released = self.line.set_break(false);
        if released.is_err() {
            // Retry only a release that failed. A profile read failure must
            // never touch the line or purge an unrelated queued write.
            let _ = self.line.set_break(false);
        }
        asserted.and(released).map_err(|_| DRIVER)?;
        self.hold(MARK);
        self.writing = true;
        if !self.write_frame(&frame, &data, started)? {
            self.writing = false;
            p.skip();
            return Ok(());
        }
        let serial = p.sent.load(Relaxed).saturating_add(1);
        if let Some(s) = &p.simulation {
            *s.lock().unwrap() = Some(Sample {
                epoch: frame.epoch,
                completed_at: Instant::now(),
                serial,
                data,
            });
        }
        p.sent.store(serial, Release);
        loop {
            if self.clock.now().saturating_duration_since(started) >= LIMIT {
                return Err(STALL);
            }
            if self.line.queued().map_err(|_| DRIVER)? == 0 {
                break;
            }
            self.hold(RETRY);
        }
        self.hold(ON_WIRE);
        self.writing = false;
        Ok(())
    }

    fn run(&mut self, rx: mpsc::Receiver<Order>) -> io::Result<()> {
        let p = self.shared.clone();
        while !p.shutdown.load(Acquire) {
            match rx.try_recv() {
                Ok(order) => {
                    self.order(order);
                    continue;
                }
                Err(mpsc::TryRecvError::Disconnected) => break,
                Err(mpsc::TryRecvError::Empty) => {}
            }
            let epoch = p.active.load(Acquire);
            if !p.enabled(epoch) {
                if epoch > 0 {
                    p.flush();
                }
                thread::park();
                continue;
            }
            let now = self.clock.now();
            if self.next > now {
                thread::park_timeout(self.next - now);
                continue;
            }
            let frame = p.latest.lock().unwrap().take();
            if let Some(frame) = frame {
                if let Err(code) = self.transmit(frame) {
                    p.fail(code);
                    p.flush();
                    if self.writing {
                        let _ = self.line.discard();
                        self.writing = false;
                    }
                }
            } else {
                thread::park();
            }
        }
        p.flush();
        self.cleanup = false;
        self.line.restore()
    }
}

impl<C> Drop for Driver<C> {
    fn drop(&mut self) {
        if self.cleanup {
            self.shared.fail(DRIVER);
            if self.writing {
                let _ = self.line.discard();
            }
            let _ = self.line.restore();
        }
    }
}

pub(super) struct Output {
    shared: Arc<Shared>,
    worker: Option<thread::JoinHandle<io::Result<()>>>,
    tx: mpsc::SyncSender<Order>,
    epoch: u64,
    universe: Option<u16>,
}

impl Output {
    pub(super) fn start(line: Box<dyn Line>, simulated: bool) -> io::Result<Self> {
        let shared = Arc::new(Shared {
            simulation: simulated.then(Mutex::default),
            ..Shared::default()
        });
        let (tx, rx) = mpsc::sync_channel(2);
        let mut driver = Driver::new(shared.clone(), line, Wall);
        let worker = thread::Builder::new()
            .name("DMX direct".into())
            .spawn(move || driver.run(rx))?;
        Ok(Self {
            shared,
            worker: Some(worker),
            tx,
            epoch: 0,
            universe: None,
        })
    }

    fn wake(&self) {
        if let Some(worker) = &self.worker {
            worker.thread().unpark();
        }
    }

    fn order(&self, order: Order) {
        if let Err(rejected) = self.tx.try_send(order) {
            self.shared.fail(DRIVER);
            drop(rejected);
        }
        self.wake();
    }

    pub(super) fn off(&mut self) {
        self.universe = None;
        self.shared.desired.store(0, Release);
        self.wake();
    }

    pub(super) fn close(&mut self) -> io::Result<()> {
        self.off();
        self.shared.shutdown.store(true, Release);
        if let Some(handle) = self.worker.take() {
            handle.thread().unpark();
            handle
                .join()
                .map_err(|_| io::Error::other("pilote direct interrompu"))??;
        }
        Ok(())
    }

    fn arm(&mut self, engine: &Engine, u: &str) -> Result<u16, String> {
        if self.universe.is_some() {
            return Err("désarmer le port avec USB OFF".into());
        }
        if self.shared.fault.load(Acquire) != 0 {
            return Err("fermer le port direct en défaut".into());
        }
        let u = super::number(u, 32768)?;
        if !engine.has_universe(u) {
            return Err("univers sans appareil".into());
        }
        self.epoch = self
            .epoch
            .checked_add(1)
            .ok_or("générations USB épuisées")?;
        self.universe = Some(u);
        self.shared.desired.store(self.epoch, Release);
        Ok(u)
    }

    pub(super) fn dispatch(
        &mut self,
        engine: &Engine,
        line: &str,
        done: impl FnOnce(Reply) + Send + 'static,
    ) {
        match line
            .split_whitespace()
            .take(5)
            .collect::<Vec<_>>()
            .as_slice()
        {
            ["USB"] | ["USB", "STATUS"] => done(Ok(self
                .shared
                .status(self.epoch, self.universe.unwrap_or(0)))),
            req @ (["USB", "SAMPLE"] | ["USB", "SAMPLE", "AGE"]) => done(self.shared.sample(
                self.epoch,
                self.universe.unwrap_or(0),
                req.len() == 3,
            )),
            ["USB", "OFF"] => {
                self.off();
                self.order(Order::Stop(Ack(Some(Box::new(done)))));
            }
            ["USB", "ARM", "RAW", u] => match self.arm(engine, u) {
                Ok(universe) => self.order(Order::Start(
                    self.epoch,
                    universe,
                    Ack(Some(Box::new(done))),
                )),
                Err(e) => done(Err(e)),
            },
            _ => done(Err("sortie DMX directe attendue".into())),
        }
    }

    pub(super) fn submit(&mut self, frames: &BTreeMap<u16, [u8; 512]>) {
        let Some(u) = self.universe else { return };
        let Some(slots) = frames.get(&u) else {
            self.off();
            return;
        };
        let p = &self.shared;
        if !p.enabled(self.epoch) {
            return;
        }
        let Ok(mut latest) = p.latest.try_lock() else {
            p.skip();
            return;
        };
        let frame = Frame {
            epoch: self.epoch,
            at: Instant::now(),
            slots: *slots,
        };
        if latest.replace(frame).is_some() {
            p.skip();
        }
        drop(latest);
        self.wake();
    }
}

impl Drop for Output {
    fn drop(&mut self) {
        let _ = self.close();
    }
}

// The local test path exercises the same worker and pulses. It has
// neither access to an external handle nor a path to open one.
#[derive(Default)]
pub(super) struct Loop {
    pulse: bool,
    marked: bool,
}

impl Write for Loop {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        if self.pulse || !std::mem::take(&mut self.marked) || data.len() != 513 || data[0] != 0 {
            return Err(io::Error::other("trame directe invalide"));
        }
        Ok(data.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
impl Line for Loop {
    fn verify(&mut self) -> io::Result<()> {
        Ok(())
    }
    fn queued(&mut self) -> io::Result<u32> {
        Ok(0)
    }
    fn set_break(&mut self, active: bool) -> io::Result<()> {
        self.marked = !active && self.pulse;
        self.pulse = active;
        Ok(())
    }
    fn discard(&mut self) -> io::Result<()> {
        Ok(())
    }
    fn restore(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[cfg(test)]
mod tests;
