//! Explicit unicast DMX ports and per-universe IPv4 sACN groups. No socket exists before NET ARM.
//! The editor owns configuration and workers. The render side uses bounded
//! mailboxes and wakes only the workers of published outputs. No socket
//! calls or waits for an editor or driver on the render side.
use lanterne::wire;
use std::{
    collections::{BTreeMap, VecDeque},
    io,
    net::{Ipv4Addr, SocketAddr, SocketAddrV4, UdpSocket},
    sync::{
        atomic::{AtomicBool, AtomicU64, AtomicU8, Ordering},
        Arc, Mutex, OnceLock,
    },
    time::{Duration, Instant},
};

#[cfg(any(
    test,
    all(
        target_endian = "little",
        target_pointer_width = "64",
        any(target_os = "linux", target_os = "macos", windows)
    )
))]
mod ancillary;
mod announce;
mod art_send;
mod artsync;
mod command;
pub(crate) use command::pair_addresses;
mod idle;
mod multicast;
#[cfg(all(
    not(test),
    target_endian = "little",
    target_pointer_width = "64",
    any(target_os = "linux", target_os = "macos", windows)
))]
mod native;
mod protocol;
use idle::Notifier;
mod sacn_send;
mod sacn_sync;
#[cfg(test)]
mod tests;
mod trace;
mod worker;

const ENDPOINTS: usize = 16;
const SPAN: usize = 16;
const QUEUE_DEPTH: usize = 4;
const UNIVERSES: usize = 128;
const MAX_AGE: Duration = Duration::from_millis(100);
const STALL: Duration = Duration::from_millis(250);
const PERIOD: Duration = Duration::from_millis(23);
const NO_FAULT: u8 = 0;
const IO: u8 = 1;
const STALLED: u8 = 2;

type Result<T> = std::result::Result<T, String>;
type Cid = [u8; 16];
type Frames = BTreeMap<u16, [u8; 512]>;
type Shared = Arc<Mutex<[Option<Arc<Lane>>; ENDPOINTS]>>;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Source {
    ArtNet(u16),
    Sacn(Cid),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Frame {
    pub source: Source,
    pub at: Instant,
    pub universe: u16,
    pub sequence: u8,
    pub priority: u8,
    pub ended: bool,
    data: [u8; 512],
    len: usize,
}

impl Frame {
    pub fn values(&self) -> &[u8] {
        &self.data[..self.len]
    }

    /// Sequence zero is a normal sACN sequence. ArtDmx uses it to opt out
    /// of ordering, which needs a distinct policy in the engine.
    pub fn ordered(&self) -> bool {
        self.sequence != 0 || matches!(self.source, Source::Sacn(_))
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Protocol {
    Art,
    Sacn,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Config {
    slot: usize, // zero-based internally
    protocol: Protocol,
    multicast: bool,
    local: SocketAddrV4,
    prefix: u8,
    peer: SocketAddrV4,
    first: u16,
    last: u16,
    source: Option<Source>, // None for output
    physical: u8,
    priority: u8,
}

impl Config {
    fn span(self) -> usize {
        usize::from(self.last - self.first) + 1
    }
    fn input(self) -> bool {
        self.source.is_some()
    }
    fn multicast_input(self) -> bool {
        self.multicast && self.input()
    }
    fn sacn_output(self) -> bool {
        self.protocol == Protocol::Sacn && !self.input()
    }
    fn destination(self, universe: u16) -> SocketAddrV4 {
        if self.multicast {
            multicast::destination(universe)
        } else {
            self.peer
        }
    }
    fn contains(self, u: u16) -> bool {
        (self.first..=self.last).contains(&u)
    }
}

fn add(counter: &AtomicU64, count: u64) {
    let _ = counter.fetch_update(Ordering::Relaxed, Ordering::Relaxed, |v| {
        Some(v.saturating_add(count))
    });
}

#[derive(Default)]
struct Counts {
    groups: Vec<Mutex<multicast::Group>>,
    received: AtomicU64,
    sent: AtomicU64,
    applied: AtomicU64,
    refused: AtomicU64,
    invalid: AtomicU64,
    foreign: AtomicU64,
    stale: AtomicU64,
    lost: AtomicU64,
    dropped: AtomicU64,
    submitted: AtomicU64,
    taken: AtomicU64,
    contention: AtomicU64,
    replaced: AtomicU64,
    blocked: AtomicU64,
    max_age_us: AtomicU64,
    errors: AtomicU64,
    terminated: AtomicU64,
    last: AtomicU64,
    fault: AtomicU8,
}

impl Counts {
    fn new(cfg: Config) -> Self {
        Self {
            groups: if cfg.multicast {
                (0..cfg.span()).map(|_| Mutex::default()).collect()
            } else {
                Vec::new()
            },
            ..Self::default()
        }
    }

    fn delivery(&self, updated: usize) {
        add(
            if updated == 0 {
                &self.refused
            } else {
                &self.applied
            },
            1,
        );
    }

    fn mark(&self, origin: Instant, now: Instant) {
        let ms = now
            .saturating_duration_since(origin)
            .as_millis()
            .min((u64::MAX - 1) as u128) as u64;
        self.last.store(ms + 1, Ordering::Relaxed);
    }

    fn fail(&self, why: u8) {
        if self
            .fault
            .compare_exchange(NO_FAULT, why, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
        {
            add(&self.errors, 1);
        }
    }
}

struct Latest {
    at: Option<Instant>,
    frames: Vec<Option<[u8; 512]>>,
}

impl Latest {
    fn new(span: usize) -> Self {
        Self {
            at: None,
            frames: vec![None; span],
        }
    }
}

enum Mail {
    In(Mutex<VecDeque<Frame>>),
    Sync(Box<Mutex<artsync::Input>>),
    SacnSync(Arc<sacn_sync::Group>),
    Out(Mutex<Latest>),
}

struct Lane {
    cfg: Config,
    cid: Option<Cid>,
    discovery: Option<Arc<announce::Publisher>>,
    sender: Option<Arc<sacn_send::Sender>>,
    ordinary: Option<Arc<sacn_send::Series>>,
    art: Option<art_send::Series>,
    origin: Instant,
    stats: Arc<Counts>,
    enabled: AtomicBool,
    output_waiting: AtomicBool,
    // Installed once by the editor before publishing this output generation.
    // A thread handle carries no socket, lane or permission to send.
    trace: Option<Arc<trace::Probe>>,
    wake: OnceLock<Notifier>,
    mail: Mail,
}

impl Lane {
    #[cfg(test)]
    fn new(cfg: Config, cid: Option<Cid>, origin: Instant) -> Self {
        Self::prepare(cfg, cid, origin, false)
    }

    #[cfg(test)]
    fn prepare(cfg: Config, cid: Option<Cid>, origin: Instant, sync: bool) -> Self {
        Self::configured(cfg, cid, origin, sync, None)
    }

    fn configured(
        cfg: Config,
        cid: Option<Cid>,
        origin: Instant,
        sync: bool,
        group: Option<Arc<sacn_sync::Group>>,
    ) -> Self {
        let mail = if let Some(group) = group {
            Mail::SacnSync(group)
        } else if sync {
            Mail::Sync(Box::new(Mutex::new(artsync::Input::new(cfg.span()))))
        } else if cfg.input() {
            Mail::In(Mutex::new(VecDeque::with_capacity(
                cfg.span() * QUEUE_DEPTH,
            )))
        } else {
            Mail::Out(Mutex::new(Latest::new(cfg.span())))
        };
        Self {
            cfg,
            cid,
            discovery: None,
            sender: None,
            ordinary: None,
            art: None,
            origin,
            stats: Arc::new(Counts::new(cfg)),
            enabled: AtomicBool::new(false),
            output_waiting: AtomicBool::new(false),
            trace: None,
            wake: OnceLock::new(),
            mail,
        }
    }

    fn active(&self) -> bool {
        self.enabled.load(Ordering::Acquire) && self.stats.fault.load(Ordering::Acquire) == NO_FAULT
    }
}

struct Selection {
    cfg: Config,
    generation: u64,
    origin: Instant,
    stats: Arc<Counts>,
    armed: bool,
}

pub struct Control {
    revision: u64,
    cid: Option<Cid>,
    discovery: Option<Arc<announce::Publisher>>,
    quiet_until: Option<Instant>,
    sending: sacn_send::Ledger,
    art: art_send::Ledger,
    slots: [Option<Selection>; ENDPOINTS],
    workers: BTreeMap<SocketAddrV4, worker::Worker>,
    open: Open,
    multi_open: OpenMulticast,
    shared: Shared,
    trace: Option<Arc<trace::Registry>>,
    skipped: Arc<AtomicU64>,
}

pub struct Link {
    shared: Shared,
    trace: Option<Arc<trace::Registry>>,
    skipped: Arc<AtomicU64>,
    incoming: Vec<Frame>,
}

trait Datagram: Send {
    fn send(&self, bytes: &[u8], peer: SocketAddrV4) -> io::Result<usize>;
    fn receive(&self, bytes: &mut [u8]) -> io::Result<(usize, SocketAddr)>;

    // A normal UDP endpoint never gets a multicast destination by default.
    fn announce(&self, _page: &announce::Page) -> io::Result<usize> {
        Err(io::ErrorKind::Unsupported.into())
    }

    fn packet(
        &self,
        bytes: &mut [u8],
    ) -> io::Result<(usize, SocketAddr, Option<multicast::Destination>)> {
        self.receive(bytes).map(|(n, peer)| (n, peer, None))
    }
    fn multicast_interface(&self) -> Option<(Ipv4Addr, u32)> {
        None
    }
    fn join(&self, _group: Ipv4Addr) -> io::Result<()> {
        Err(io::ErrorKind::Unsupported.into())
    }
    fn leave(&self, _group: Ipv4Addr) -> io::Result<()> {
        Err(io::ErrorKind::Unsupported.into())
    }
}

impl Datagram for UdpSocket {
    fn send(&self, bytes: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        self.send_to(bytes, peer)
    }
    fn receive(&self, bytes: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        self.recv_from(bytes)
    }
}

type OpenMulticast = Box<dyn FnMut(Config) -> io::Result<Box<dyn Datagram>> + Send>;
type Open = Box<dyn FnMut(SocketAddrV4) -> io::Result<Box<dyn Datagram>> + Send>;

#[cfg(not(test))]
fn udp(local: SocketAddrV4) -> io::Result<Box<dyn Datagram>> {
    let socket = UdpSocket::bind(local)?;
    socket.set_broadcast(false)?;
    socket.set_nonblocking(true)?;
    if socket.local_addr()? != SocketAddr::V4(local) || socket.broadcast()? {
        return Err(io::Error::other("interface UDP indisponible"));
    }
    Ok(Box::new(socket))
}

// Unit tests provide in-memory sockets or already-owned ephemeral loopback
// sockets. Never let a test command bind a real configured address.
#[cfg(test)]
fn udp(_: SocketAddrV4) -> io::Result<Box<dyn Datagram>> {
    Err(io::Error::other(
        "ouverture native désactivée pendant les tests",
    ))
}

pub fn start() -> (Control, Link) {
    let (mut control, mut link) = pair(Box::new(udp));
    if std::env::var_os("LANTERNE_LAB_DMX_TRACE").as_deref() == Some(std::ffi::OsStr::new("1")) {
        let trace = Arc::new(trace::Registry::new());
        control.trace = Some(trace.clone());
        link.trace = Some(trace);
    }
    (control, link)
}

fn pair(open: Open) -> (Control, Link) {
    let shared = Arc::<Mutex<[Option<Arc<Lane>>; ENDPOINTS]>>::default();
    let skipped = Arc::<AtomicU64>::default();
    (
        Control {
            trace: None,
            skipped: skipped.clone(),
            revision: 0,
            cid: None,
            discovery: None,
            quiet_until: None,
            sending: Default::default(),
            art: Default::default(),
            slots: Default::default(),
            workers: BTreeMap::new(),
            open,
            multi_open: Box::new(multicast::open),
            shared: shared.clone(),
        },
        Link {
            trace: None,
            skipped,
            shared,
            // One sACN marker may cover several lines on the same socket.
            incoming: Vec::with_capacity(UNIVERSES.max(SPAN * QUEUE_DEPTH)),
        },
    )
}

impl Link {
    /// Apply inline. The guard orders OFF after all the callbacks in this
    /// turn. Return the number of routes updated by this individual frame.
    pub fn capture(&mut self, now: Instant, mut apply: impl FnMut(&Frame) -> usize) {
        let Ok(slots) = self.shared.try_lock() else {
            return;
        };
        let mut visited = [false; ENDPOINTS];
        for lane in slots.iter().flatten().filter(|lane| lane.active()) {
            if let Mail::SacnSync(group) = &lane.mail {
                if !visited[lane.cfg.slot] {
                    group.capture(now, &slots, &mut visited, &mut self.incoming, &mut apply);
                }
                continue;
            }
            if let Mail::Sync(mail) = &lane.mail {
                let Ok(mut bank) = mail.try_lock() else {
                    continue;
                };
                if !lane.active() {
                    continue;
                }
                // Commit the complete batch under a single gate. OFF is
                // serialized by slots. A driver fault after this handoff
                // takes effect at the next gate, never midway through a batch.
                bank.take(now, &lane.stats, &mut self.incoming);
                drop(bank);
                for frame in self.incoming.drain(..) {
                    lane.stats.delivery(apply(&frame));
                }
                continue;
            }
            let Mail::In(mail) = &lane.mail else { continue };
            let Ok(mut queue) = mail.try_lock() else {
                continue;
            };
            // A 44 Hz transmitter occasionally delivers two complete sets
            // between 40 Hz renders. Drain all due frames in timestamp order,
            // including short payloads and all consecutive end markers.
            for _ in 0..lane.cfg.span() * QUEUE_DEPTH {
                if queue.front().is_none_or(|frame| frame.at > now) {
                    break;
                }
                let Some(frame) = queue.pop_front() else {
                    break;
                };
                if frame.at < lane.origin || now.saturating_duration_since(frame.at) >= MAX_AGE {
                    add(&lane.stats.stale, 1);
                } else {
                    self.incoming.push(frame);
                }
            }
            drop(queue);
            for frame in self.incoming.drain(..) {
                if !lane.active() {
                    break;
                }
                lane.stats.delivery(apply(&frame));
            }
        }
    }

    /// One current image per output. A missing universe ends its stream.
    pub fn submit(&mut self, now: Instant, frames: &Frames) {
        // Both the slot table and all mailboxes are unlocked before waking
        // anyone. Notifier::clone retains existing handles. Each worker
        // snapshots its wake sequence before checking the mailboxes.
        if let Some(registry) = &self.trace {
            let mut masks = [0u16; ENDPOINTS];
            let workers = self.post(now, frames, |worker, index| masks[worker] |= 1 << index);
            for (i, worker) in workers.iter().flatten().enumerate() {
                if masks[i] == 0 {
                    worker.unpark();
                    continue;
                }
                registry.signal(masks[i], Instant::now(), false);
                worker.unpark();
                registry.signal(masks[i], Instant::now(), true);
            }
        } else {
            for worker in self.publish(now, frames).iter().flatten() {
                worker.unpark();
            }
        }
    }

    fn publish(&self, now: Instant, frames: &Frames) -> [Option<Notifier>; ENDPOINTS] {
        self.post(now, frames, |_, _| {})
    }

    fn post(
        &self,
        now: Instant,
        frames: &Frames,
        mut published: impl FnMut(usize, usize),
    ) -> [Option<Notifier>; ENDPOINTS] {
        let mut notify: [Option<Notifier>; ENDPOINTS] = Default::default();
        let mut count = 0;
        let Ok(slots) = self.shared.try_lock() else {
            add(&self.skipped, 1);
            return notify;
        };
        for lane in slots.iter().flatten().filter(|lane| lane.active()) {
            let Mail::Out(mail) = &lane.mail else {
                continue;
            };
            if now < lane.origin {
                if let Some(t) = &lane.trace {
                    t.reject(trace::Kind::Origin, now, Instant::now());
                }
                add(&lane.stats.stale, 1);
                continue;
            }
            let enter = lane.trace.as_ref().map(|_| Instant::now());
            let Ok(mut job) = mail.try_lock() else {
                if let Some(t) = &lane.trace {
                    t.reject(trace::Kind::Busy, now, Instant::now());
                }
                add(&lane.stats.contention, 1);
                add(&lane.stats.dropped, 1);
                continue;
            };
            if job.at.is_some_and(|last| now <= last) {
                if let Some(t) = &lane.trace {
                    t.reject(trace::Kind::Order, now, Instant::now());
                }
                add(&lane.stats.stale, 1);
                continue;
            }
            let victim = if job.at.is_some() {
                lane.trace.as_ref().map(|p| p.victim(Instant::now()))
            } else {
                None
            };
            add(&lane.stats.submitted, 1);
            if job.at.replace(now).is_some() {
                add(&lane.stats.replaced, 1);
                add(&lane.stats.dropped, 1);
            }
            for (u, target) in (lane.cfg.first..=lane.cfg.last).zip(job.frames.iter_mut()) {
                *target = frames.get(&u).copied();
            }
            // Publish only after the whole span is present. Both writers of
            // this hint also hold the mailbox. A future date stays pending.
            if let (Some(t), Some(enter)) = (&lane.trace, enter) {
                t.publish(now, enter, Instant::now(), victim);
            }
            lane.output_waiting.store(true, Ordering::Release);
            drop(job);
            // Multiple peers can share one worker. At most one handle per
            // published lane, hence at most ENDPOINTS, with no heap queue.
            if let Some(target) = lane.wake.get() {
                let worker = notify[..count]
                    .iter()
                    .flatten()
                    .position(|t| t.id() == target.id())
                    .unwrap_or_else(|| {
                        notify[count] = Some(target.clone());
                        count += 1;
                        count - 1
                    });
                if let Some(probe) = &lane.trace {
                    published(worker, probe.index);
                }
            }
        }
        notify
    }
}

impl Drop for Control {
    fn drop(&mut self) {
        self.off();
    }
}
