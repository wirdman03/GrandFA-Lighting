//! Isolated tests only. The memory probe never opens a socket. The
//! separate AV harness owns all four of its IPv4 loopback endpoints.
use super::*;
use crate::{
    cadence::{mach_lab::Trial as Guard, Meter, Pacer, Phase, PERIOD as GRID},
    mtc_wait::Gate,
    net_dmx::tests::{config, read},
};
use lanterne::engine::Engine;
use std::env;

#[path = "wake_lab/audit.rs"]
mod audit;
#[path = "wake_lab/av.rs"]
mod av;
#[path = "wake_lab/checks.rs"]
mod checks;
#[path = "wake_lab/relay.rs"]
mod relay;

const CID: Cid = [0x55; 16];
type Verdict = std::result::Result<(), &'static str>;

#[derive(Debug, Clone, Copy)]
struct Plan {
    protocol: Protocol,
    seconds: u32,
    render: bool,
    driver: bool,
    semaphore: bool,
    split: bool,
}

impl Plan {
    fn read(get: impl Fn(&str) -> Option<String>) -> Result<Self> {
        if get("LANTERNE_DMX_LAB").as_deref() != Some("memory") {
            return Err("banc réservé à LANTERNE_DMX_LAB=memory".into());
        }
        for key in [
            "LANTERNE_LAB_RR37",
            "LANTERNE_LAB_DMX_RR37",
            "LANTERNE_LAB_DMX_CLOCK",
            "LANTERNE_LAB_DMX_TRACE",
            "LANTERNE_MACH_WATCH",
            "LANTERNE_MACH_WAIT",
            "LANTERNE_MTC_MACH",
            "LANTERNE_MTC_DRIVER_MACH",
            "LANTERNE_MTC_DRIVER_IDLE_MS",
            "LANTERNE_MTC_SEM",
        ] {
            if get(key).is_some() {
                return Err(format!("réglage incompatible {key}"));
            }
        }
        let protocol = match get("LANTERNE_DMX_LAB_PROTOCOL").as_deref() {
            Some("ARTNET") => Protocol::Art,
            Some("SACN") => Protocol::Sacn,
            _ => return Err("choisir ARTNET ou SACN".into()),
        };
        let (render, driver) = match get("LANTERNE_DMX_LAB_MACH").as_deref() {
            None => (false, false),
            Some("render") => (true, false),
            Some("driver") => (false, true),
            Some("paired") => (true, true),
            _ => return Err("garde inconnue".into()),
        };
        let (semaphore, split) = match get("LANTERNE_DMX_LAB_SEM").as_deref() {
            None => (false, false),
            Some("render") => (true, false),
            Some("render-native") => (true, true),
            _ => return Err("sémaphore réservé au rendu".into()),
        };
        let raw = get("LANTERNE_DMX_LAB_SECONDS").unwrap_or_else(|| "30".into());
        let seconds = raw
            .parse::<u32>()
            .ok()
            .filter(|s| (10..=3600).contains(s) && raw == s.to_string())
            .ok_or("durée de 10 à 3600 secondes attendue")?;
        Ok(Self {
            protocol,
            seconds,
            render,
            driver,
            semaphore,
            split,
        })
    }

    // Native final segment after at most one early semaphore slice.
    // A late first return consumes part of the tail, never moves the target.
    fn gate_cutoff(self, now: Instant, deadline: Instant, resumed: bool) -> Option<Instant> {
        const TAIL: Duration = Duration::from_millis(10);
        if !self.semaphore {
            None
        } else if !self.split {
            Some(deadline)
        } else if !resumed && deadline.saturating_duration_since(now) > TAIL {
            Some(deadline - TAIL)
        } else {
            None
        }
    }

    fn count(self) -> usize {
        self.seconds as usize * 40
    }
}

trait Policy {
    fn check(&mut self) -> bool;
    fn restore(&mut self) -> Verdict;
}

impl Policy for Guard {
    fn check(&mut self) -> bool {
        Guard::check(self)
    }
    fn restore(&mut self) -> Verdict {
        self.restore_dmx()
    }
}

// Both sides retire on error or unwind. A thread never waits for the other
// to finish while retaining its own temporary policy.
struct Retire<'a>(&'a Lane);
impl Drop for Retire<'_> {
    fn drop(&mut self) {
        self.0.enabled.store(false, Ordering::Release);
        if let Some(wake) = self.0.wake.get() {
            wake.unpark();
        }
    }
}

fn scoped<P: Policy>(
    lane: &Lane,
    until: Instant,
    now: impl Fn() -> Instant,
    request: bool,
    open: impl FnOnce() -> std::result::Result<P, &'static str>,
    run: impl FnOnce(&mut dyn FnMut() -> bool) -> Verdict,
) -> Verdict {
    let _retire = Retire(lane);
    if !lane.active() || now() >= until {
        return Err("banc retiré avant activation");
    }
    let mut policy = if request { Some(open()?) } else { None };
    let mut healthy = || now() < until && policy.as_mut().is_none_or(Policy::check);
    let result = if lane.active() && healthy() {
        run(&mut healthy)
    } else {
        Err("ouverture annulée")
    };
    let valid = healthy();
    if let Some(mut p) = policy {
        p.restore()?;
    }
    if !valid {
        return Err("garde interrompue ou délai dépassé");
    }
    result
}

fn fixture(protocol: Protocol, now: Instant) -> (Arc<Lane>, Link, Engine) {
    let mut engine = Engine::default();
    for cmd in [
        "PATCH 1 1 1 DIM16",
        "PATCH 2 1 3 DIM16",
        "PATCH 3 1 512 DIM",
        "ROUTE 1 DIM ARTNET 17 2 1 100",
        "ROUTE 2 DIM ARTNET 17 2 3 100",
        "ROUTE 3 DIM ARTNET 17 2 5 100",
    ] {
        engine.apply(cmd, 0).unwrap();
    }
    let cfg = config(protocol, false);
    let lane = Arc::new(Lane::new(
        cfg,
        (protocol == Protocol::Sacn).then_some(CID),
        now,
    ));
    let link = Link {
        shared: Arc::default(),
        trace: None,
        skipped: Arc::default(),
        incoming: Vec::new(),
    };
    link.shared.lock().unwrap()[0] = Some(lane.clone());
    lane.enabled.store(true, Ordering::Release);
    (lane, link, engine)
}

// Only a validated payload in memory enters the real mixer. The independent
// reference expects two big-endian words and a marker in the last slot.
fn mix(engine: &mut Engine, frame: u32, ms: u64) -> Frames {
    let [a, b, c, d] = frame.to_be_bytes();
    assert_eq!(
        engine.receive_artnet(17, 2, 0, &[a, b, c, d, 0xa5, 0], ms),
        3
    );
    engine.drive_with(ms, |_, _, _, _| unreachable!());
    engine.frames(ms)
}

#[derive(Debug, Clone, Copy)]
struct Delivery {
    at: Instant,
    id: u32,
    end: bool,
    valid: bool,
}

type Log = Arc<Mutex<Vec<Delivery>>>;

struct Memory<F> {
    cfg: Config,
    log: Log,
    clock: F,
}

impl<F: Fn() -> Instant + Send> Datagram for Memory<F> {
    fn receive(&self, _: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        Err(io::ErrorKind::WouldBlock.into())
    }

    fn send(&self, bytes: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        let at = (self.clock)();
        let mut log = self.log.lock().unwrap();
        if log.len() == log.capacity() || peer != self.cfg.peer {
            return Err(io::Error::other("sortie hors contrat"));
        }
        let packet = Packet::parse(self.cfg.protocol, bytes)
            .ok_or_else(|| io::Error::other("trame invalide"))?;
        let frame = packet.frame(
            match self.cfg.protocol {
                Protocol::Art => Source::ArtNet(17),
                Protocol::Sacn => Source::Sacn(CID),
            },
            at,
        );
        let id = u32::from_be_bytes(frame.data[..4].try_into().unwrap());
        let mut expected = [0; 512];
        if !frame.ended {
            expected[..4].copy_from_slice(&id.to_be_bytes());
            expected[511] = 0xa5;
        }
        let seq = match self.cfg.protocol {
            Protocol::Art => frame.sequence as usize == log.len() % 255 + 1,
            Protocol::Sacn => {
                frame.sequence == (log.len() + 1) as u8
                    && frame.priority == self.cfg.priority
                    && bytes[22..38] == CID
            }
        };
        let valid = seq && frame.universe == 1 && frame.values() == expected;
        log.push(Delivery {
            at,
            id,
            end: frame.ended,
            valid,
        });
        Ok(bytes.len())
    }
}

fn memory(lane: &Arc<Lane>, log: Log, clock: impl Fn() -> Instant + Send + 'static) -> Driver {
    let sink = Memory {
        cfg: lane.cfg,
        log,
        clock,
    };
    let mut driver = Driver::new(Box::new(sink), lane.cfg.protocol);
    driver.attach(lane.clone()).unwrap();
    driver
}

#[derive(Debug, Clone, Copy)]
struct Render {
    target: Instant,
    wake: Option<Instant>,
    start: Instant,
    mixed: Instant,
    done: Instant,
}

#[derive(Debug, Clone, Copy)]
struct Take {
    frame: Instant,
    wake: Option<Instant>,
    turn: Instant,
    done: Instant,
    oversleep: Duration,
    delayed: Option<Instant>,
    idle_work: Duration,
    gap: Duration,
}

fn consume(
    lane: &Arc<Lane>,
    plan: Plan,
    until: Instant,
    log: Log,
    rows: &mut Vec<Take>,
    ready: mpsc::SyncSender<()>,
) -> Verdict {
    let mut driver = memory(lane, log, Instant::now);
    let signal = idle::Trigger::default().bind(thread::current());
    lane.wake.set(signal).unwrap();
    scoped(
        lane,
        until,
        Instant::now,
        plan.driver,
        || Guard::memory_dmx(true),
        |healthy| observe(&mut driver, lane, rows, plan.count(), ready, healthy, None),
    )
}

// The isolated memory and loopback fixtures prepare distinct transports.
// Share only the measured control flow and the same ceiling on samples.
fn observe(
    driver: &mut Driver,
    lane: &Lane,
    rows: &mut Vec<Take>,
    count: usize,
    ready: mpsc::SyncSender<()>,
    healthy: &mut dyn FnMut() -> bool,
    mut relay: Option<relay::Observer<'_>>,
) -> Verdict {
    let mut wait = idle::Wait::default();
    ready.try_send(()).map_err(|_| "rendu retiré")?;
    let mut previous = Instant::now();
    let mut wake = None;
    let mut gap = Duration::ZERO;
    let mut oversleep = Duration::ZERO;
    let mut delayed = None;
    let mut idle_work = Duration::ZERO;
    while lane.active() {
        if !healthy() {
            return Err("garde pilote perdue");
        }
        let turn = driver.step();
        let done = Instant::now();
        gap = gap.max(turn.saturating_duration_since(previous));
        previous = turn;
        if let Some(frame) = driver.ports[&0]
            .submitted
            .filter(|&at| rows.last().is_none_or(|t| t.frame != at))
        {
            if rows.len() >= count {
                return Err("trop de prises");
            }
            rows.push(Take {
                frame,
                wake,
                turn,
                done,
                oversleep,
                delayed,
                idle_work,
                gap,
            });
            gap = Duration::ZERO;
            oversleep = Duration::ZERO;
            delayed = None;
            idle_work = Duration::ZERO;
        } else {
            idle_work = idle_work.max(done.saturating_duration_since(turn));
        }
        if driver.failed {
            return Err("pilote interrompu");
        }
        if let Some(relay) = &mut relay {
            if lane.active() {
                relay.poll()?;
            }
        }
        driver.park(&mut wait, turn);
        let back = Instant::now();
        wake = driver.lab_deadline.take().map(|target| {
            let over = back.saturating_duration_since(target);
            if over > oversleep {
                oversleep = over;
                delayed = Some(back);
            }
            back
        });
    }
    Ok(())
}

struct Producer {
    clock: Pacer,
    meter: Meter,
    engine: Engine,
    link: Link,
    epoch: Instant,
    end: Instant,
    rows: Vec<Render>,
}

struct Window<'a> {
    count: usize,
    gate: Option<&'a Gate>,
    input: &'a mpsc::Receiver<()>,
    relay: Option<relay::Publisher<'a>>,
}

impl Producer {
    fn run(
        &mut self,
        lane: &Lane,
        plan: Plan,
        gate: Option<&Gate>,
        healthy: &mut dyn FnMut() -> bool,
    ) -> Verdict {
        let (_open, input) = mpsc::sync_channel::<()>(1);
        let window = Window {
            count: plan.count(),
            relay: None,
            gate,
            input: &input,
        };
        self.play(lane, plan, window, healthy, |e, id, ms| Ok(mix(e, id, ms)))
    }

    fn play(
        &mut self,
        lane: &Lane,
        plan: Plan,
        mut window: Window<'_>,
        healthy: &mut dyn FnMut() -> bool,
        mut render: impl FnMut(&mut Engine, u32, u64) -> std::result::Result<Frames, &'static str>,
    ) -> Verdict {
        self.epoch = Instant::now();
        let stop = self.epoch + GRID * (window.count as u32);
        let mut next = self.epoch;
        let mut wake = None;
        loop {
            if !healthy() || !lane.active() {
                return Err("rendu interrompu");
            }
            let start = Instant::now();
            let deadline = next.min(stop);
            if start < deadline {
                self.meter.last = Phase::Wait;
                if let Some(relay) = &mut window.relay {
                    wake = Some(relay.wait(&mut self.clock, window.input, deadline)?);
                    continue;
                }
                if let Some(cap) = plan.gate_cutoff(start, deadline, wake.is_some()) {
                    window.gate.ok_or("sémaphore manquant")?.wait_dmx_slice(
                        &mut self.clock,
                        deadline,
                        cap,
                    )?;
                } else if self.clock.wait(window.input, deadline)
                    != Err(mpsc::RecvTimeoutError::Timeout)
                {
                    return Err("interruption inattendue");
                }
                wake = Some(Instant::now());
                continue;
            }
            if start >= stop {
                self.end = start;
                return Ok(());
            }
            let elapsed = start - self.epoch;
            let target = next;
            next = self.epoch + self.meter.next_frame(elapsed, &self.clock);
            if self.rows.len() >= window.count {
                return Err("rendu excédentaire");
            }
            let id = self.rows.len() as u32 + 1;
            let frames = render(&mut self.engine, id, elapsed.as_millis() as u64)?;
            let mixed = Instant::now();
            self.link.submit(start, &frames);
            let done = Instant::now();
            self.meter.frame = self.meter.frame.max((done - start).as_micros());
            self.rows.push(Render {
                target,
                wake: wake.take(),
                start,
                mixed,
                done,
            });
        }
    }
}

fn measure(plan: Plan) -> Result<()> {
    let now = Instant::now();
    let (lane, link, engine) = fixture(plan.protocol, now);
    let mut source = Producer {
        engine,
        link,
        clock: Pacer::new(),
        meter: Meter::default(),
        epoch: now,
        end: now,
        rows: Vec::with_capacity(plan.count()),
    };
    let mut taken = Vec::with_capacity(plan.count());
    let log = Arc::new(Mutex::new(Vec::with_capacity(plan.count() + 3)));
    let gate = if plan.semaphore {
        Some(Gate::open().ok_or("sémaphore indisponible")?)
    } else {
        None
    };
    let (ready, rx) = mpsc::sync_channel(1);
    let until = Instant::now() + Duration::from_secs(plan.seconds.into()) + ACK + STALL;
    let (render, worker) = thread::scope(|scope| {
        let handle = scope.spawn(|| consume(&lane, plan, until, log.clone(), &mut taken, ready));
        let render = {
            let _retire = Retire(&lane);
            rx.recv_timeout(ACK)
                .map_err(|_| "pilote indisponible")
                .and_then(|()| {
                    scoped(
                        &lane,
                        until,
                        Instant::now,
                        plan.render,
                        || Guard::memory_dmx(false),
                        |check| source.run(&lane, plan, gate.as_deref(), check),
                    )
                })
        };
        (render, handle.join().unwrap_or(Err("pilote interrompu")))
    });
    let counts = gate.as_ref().map(|g| g.counts());
    let stats = source.meter.stats(&source.clock);
    let waited = if plan.split {
        audit::split_waited(&stats, counts)
    } else {
        audit::waited(&stats, counts)
    };
    drop(gate);
    let data = log.lock().map_err(|_| "capture indisponible")?;
    let verified = audit::verify(plan, &source, &lane, &taken, &data);
    let ok = render.is_ok() && worker.is_ok() && waited && verified;
    eprintln!("DMX LAB END render={render:?} driver={worker:?} semaphore={counts:?} waited={waited} verified={verified} ok={ok}");
    assert!(ok, "mesure DMX non validée");
    Ok(())
}

#[test]
#[ignore = "opt-in, macOS, synthetic in-memory DMX only"]
fn realtime() {
    let plan = Plan::read(|key| env::var_os(key).map(|s| s.to_string_lossy().into_owned()))
        .unwrap_or_else(|e| panic!("DMX LAB END ok=false error={e}"));
    eprintln!(
        "DMX LAB BEGIN {plan:?} frames={} grid_us={} floor_us={}",
        plan.count(),
        GRID.as_micros(),
        PERIOD.as_micros()
    );
    measure(plan).unwrap_or_else(|e| panic!("DMX LAB END ok=false error={e}"));
}
