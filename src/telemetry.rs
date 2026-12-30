//! Explicitly armed unicast OSC controls and ArtTimeCode. The editor owns
//! sockets and threads. Capture has no I/O, blocking waits or heap growth.
use crate::net_dmx::pair_addresses;
use std::{
    collections::VecDeque,
    io,
    net::{SocketAddr, SocketAddrV4, UdpSocket},
    sync::{
        atomic::{AtomicBool, AtomicU64, AtomicU8, Ordering},
        Arc, Mutex,
    },
    time::{Duration, Instant},
};

mod command;
#[cfg(test)]
mod tests;
mod worker;

const SLOTS: usize = 8;
const CAPACITY: usize = 16;
const MAX_OSC: usize = 108;
const MAX_AGE: Duration = Duration::from_millis(100);
const GOOD: u8 = 0;
const IO: u8 = 1;
const OVERFLOW: u8 = 2;
const STALE: u8 = 3;
type Result<T> = std::result::Result<T, String>;
type Shared = Arc<Mutex<[Option<Arc<Lane>>; SLOTS]>>;
type Open = Box<dyn FnMut(SocketAddrV4) -> io::Result<Box<dyn Datagram>> + Send>;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Signal<'a> {
    Osc(u16, &'a [u8]),
    Art {
        source: u16,
        stream: u8,
        position_ms: u64,
        at: Instant,
    },
    Release(u16),
    ResetTime(u16),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Config {
    slot: usize,
    source: u16,
    local: SocketAddrV4,
    prefix: u8,
    peer: SocketAddrV4,
    stream: Option<u8>, // None = OSC
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Stamp {
    source: u16,
    generation: u64,
    stream: Option<u8>,
}

impl Stamp {
    fn reset(self) -> Signal<'static> {
        if self.stream.is_some() {
            Signal::ResetTime(self.source)
        } else {
            Signal::Release(self.source)
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
struct Packet {
    bytes: [u8; MAX_OSC],
    len: u8,
}

impl Packet {
    fn osc(data: &[u8]) -> Option<Self> {
        if data.len() > MAX_OSC || !lanterne::engine::valid_remote_osc(data) {
            return None;
        }
        let mut bytes = [0; MAX_OSC];
        bytes[..data.len()].copy_from_slice(data);
        Some(Self {
            bytes,
            len: data.len() as u8,
        })
    }
    fn data(&self) -> &[u8] {
        &self.bytes[..self.len as usize]
    }
    fn path(&self) -> &[u8] {
        self.data().split(|b| *b == 0).next().unwrap_or_default()
    }
}

#[derive(Clone, Copy)]
enum Body {
    Osc(Packet),
    Art { stream: u8, position_ms: u64 },
}

#[derive(Clone, Copy)]
struct Message {
    at: Instant,
    body: Body,
}

impl Message {
    fn signal(&self, source: u16) -> Signal<'_> {
        match &self.body {
            Body::Osc(packet) => Signal::Osc(source, packet.data()),
            Body::Art {
                stream,
                position_ms,
            } => Signal::Art {
                source,
                stream: *stream,
                position_ms: *position_ms,
                at: self.at,
            },
        }
    }
}

fn add(counter: &AtomicU64, n: u64) {
    let _ = counter.fetch_update(Ordering::Relaxed, Ordering::Relaxed, |v| {
        Some(v.saturating_add(n))
    });
}
fn read(counter: &AtomicU64) -> u64 {
    counter.load(Ordering::Relaxed)
}

#[derive(Default)]
struct Counts {
    last: AtomicU64,     // elapsed milliseconds + 1
    position: AtomicU64, // timecode milliseconds + 1
    received: AtomicU64,
    sent: AtomicU64,
    applied: AtomicU64,
    refused: AtomicU64,
    invalid: AtomicU64,
    foreign: AtomicU64,
    duplicate: AtomicU64,
    echo: AtomicU64,
    stale: AtomicU64,
    dropped: AtomicU64,
    errors: AtomicU64,
    fault: AtomicU8,
}

impl Counts {
    fn fail(&self, reason: u8) {
        if self
            .fault
            .compare_exchange(GOOD, reason, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
        {
            add(&self.errors, 1);
        }
    }
}

struct Lane {
    cfg: Config,
    stamp: Stamp,
    origin: Instant,
    stats: Arc<Counts>,
    enabled: AtomicBool,
    queue: Mutex<VecDeque<Message>>,
}

impl Lane {
    fn new(cfg: Config, generation: u64, origin: Instant) -> Self {
        Self {
            cfg,
            stamp: Stamp {
                source: cfg.source,
                generation,
                stream: cfg.stream,
            },
            origin,
            stats: Arc::default(),
            enabled: AtomicBool::new(false),
            queue: Mutex::new(VecDeque::with_capacity(CAPACITY)),
        }
    }
    fn active(&self) -> bool {
        self.enabled.load(Ordering::Acquire) && self.stats.fault.load(Ordering::Acquire) == GOOD
    }
}

struct Selection {
    cfg: Config,
    generation: u64,
    origin: Instant,
    stats: Arc<Counts>,
    worker: Option<worker::Worker>,
}

pub struct Control {
    revision: u64,
    slots: [Option<Selection>; SLOTS],
    shared: Shared,
    open: Open,
}

pub struct Link {
    shared: Shared,
    seen: [Option<Stamp>; SLOTS],
    incoming: Vec<Message>,
}

trait Datagram: Send {
    fn send(&self, data: &[u8], peer: SocketAddrV4) -> io::Result<usize>;
    fn receive(&self, data: &mut [u8]) -> io::Result<(usize, SocketAddr)>;
}

impl Datagram for UdpSocket {
    fn send(&self, data: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        self.send_to(data, peer)
    }
    fn receive(&self, data: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        self.recv_from(data)
    }
}

#[cfg(not(test))]
fn udp(local: SocketAddrV4) -> io::Result<Box<dyn Datagram>> {
    let socket = UdpSocket::bind(local)?;
    socket.set_broadcast(false)?;
    socket.set_nonblocking(true)?;
    if socket.local_addr()? != SocketAddr::V4(local) || socket.broadcast()? {
        return Err(io::Error::other("interface locale indisponible"));
    }
    Ok(Box::new(socket))
}

#[cfg(test)]
fn udp(_: SocketAddrV4) -> io::Result<Box<dyn Datagram>> {
    Err(io::Error::other(
        "ouverture native désactivée pendant les tests",
    ))
}

pub fn start() -> (Control, Link) {
    pair(Box::new(udp))
}

fn pair(open: Open) -> (Control, Link) {
    let shared: Shared = Arc::default();
    (
        Control {
            revision: 0,
            slots: Default::default(),
            shared: shared.clone(),
            open,
        },
        Link {
            shared,
            seen: Default::default(),
            incoming: Vec::with_capacity(CAPACITY),
        },
    )
}

impl Link {
    /// Invoke the engine inline, without reentering Control. The guard
    /// prevents an OFF acknowledgment racing with an old callback.
    /// Return true if the engine accepted the message.
    pub fn capture(&mut self, now: Instant, mut apply: impl FnMut(Signal<'_>) -> bool) {
        let Ok(slots) = self.shared.try_lock() else {
            return;
        };
        // Retire *all* old owners before delivering any new one. A source
        // can move from slot 8 to 1 between consecutive render polls.
        for (seen, current) in self.seen.iter_mut().zip(slots.iter()) {
            let active = current
                .as_ref()
                .filter(|lane| lane.active())
                .map(|lane| lane.stamp);
            if *seen != active {
                if let Some(stamp) = seen.take() {
                    apply(stamp.reset());
                }
            }
        }
        for lane in slots.iter().flatten().filter(|lane| lane.active()) {
            let stats = &lane.stats;
            let Ok(mut queue) = lane.queue.try_lock() else {
                continue;
            };
            for _ in 0..CAPACITY {
                if queue.front().is_none_or(|msg| msg.at > now) {
                    break;
                }
                let Some(msg) = queue.pop_front() else { break };
                if msg.at < lane.origin || now.saturating_duration_since(msg.at) >= MAX_AGE {
                    add(&stats.stale, 1);
                    if lane.cfg.stream.is_none() {
                        // Dropping a button release can leave a held key.
                        // Retire the generation instead of replaying a tail.
                        stats.fail(STALE);
                        add(&stats.dropped, (queue.len() + self.incoming.len()) as u64);
                        queue.clear();
                        self.incoming.clear();
                        break;
                    }
                } else {
                    self.incoming.push(msg);
                }
            }
            drop(queue);
            let seen = &mut self.seen[lane.cfg.slot];
            for message in self.incoming.drain(..) {
                if !lane.active() {
                    break;
                }
                // A refused action on a valid binding may still latch the
                // physical key. It needs a release on retirement as well.
                *seen = Some(lane.stamp);
                let counter = if apply(message.signal(lane.cfg.source)) {
                    &stats.applied
                } else {
                    &stats.refused
                };
                add(counter, 1);
            }
            if !lane.active() {
                if let Some(stamp) = seen.take() {
                    apply(stamp.reset());
                }
            }
        }
    }
}

impl Drop for Control {
    fn drop(&mut self) {
        self.off();
    }
}
