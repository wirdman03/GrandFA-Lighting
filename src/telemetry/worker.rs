//! A nonblocking dedicated worker per local endpoint. The only outbound
//! order is one engine-produced feedback packet with a short deadline.
use super::*;
use std::{sync::mpsc, thread};

const READ_LIMIT: usize = 32;
const HISTORY: usize = 64;
const ECHO: Duration = Duration::from_millis(250);
const DUPLICATE: Duration = Duration::from_millis(10);
const ACK: Duration = Duration::from_secs(1);

#[derive(Clone, Copy)]
struct Sample {
    packet: Packet,
    at: Instant,
}

struct Driver {
    lane: Arc<Lane>,
    socket: Box<dyn Datagram>,
    last_time: Option<([u8; 19], Instant)>,
    incoming: VecDeque<Sample>,
    feedback: VecDeque<Sample>,
}

impl Driver {
    fn new(lane: Arc<Lane>, socket: Box<dyn Datagram>) -> Self {
        Self {
            lane,
            socket,
            last_time: None,
            incoming: VecDeque::with_capacity(HISTORY),
            feedback: VecDeque::with_capacity(HISTORY),
        }
    }

    fn record(history: &mut VecDeque<Sample>, sample: Sample) {
        if history.len() >= HISTORY {
            history.pop_front();
        }
        history.push_back(sample);
    }

    fn osc(&mut self, data: &[u8], now: Instant) -> Option<Body> {
        let stats = &self.lane.stats;
        let Some(packet) = Packet::osc(data) else {
            add(&stats.invalid, 1);
            return None;
        };
        let same_path = |entry: &Sample| entry.packet.path() == packet.path();
        // Preserve multiple recently sent values on one path. UDP can
        // deliver two reflected state changes in the opposite order.
        self.feedback
            .retain(|entry| now.saturating_duration_since(entry.at) < ECHO);
        if self.feedback.iter().any(|entry| entry.packet == packet) {
            add(&stats.echo, 1);
            return None;
        }
        // A genuinely different input on this path ends suppression. Even
        // a second press following a very short release must still pass.
        self.feedback.retain(|entry| !same_path(entry));
        if let Some(i) = self.incoming.iter().position(same_path) {
            let recent = self.incoming[i];
            if recent.packet == packet && now.saturating_duration_since(recent.at) < DUPLICATE {
                add(&stats.duplicate, 1);
                return None;
            }
            self.incoming.remove(i);
        }
        Self::record(&mut self.incoming, Sample { packet, at: now });
        Some(Body::Osc(packet))
    }

    fn art(&mut self, data: &[u8], stream: u8, now: Instant) -> Option<Body> {
        let stats = &self.lane.stats;
        let Ok(bytes) = <&[u8; 19]>::try_from(data) else {
            add(&stats.invalid, 1);
            return None;
        };
        let Ok(position_ms) = lanterne::art_time::decode_bytes(data, bytes[13]) else {
            add(&stats.invalid, 1);
            return None;
        };
        if bytes[12] != 0 {
            add(&stats.invalid, 1);
            return None;
        }
        if stream != bytes[13] {
            add(&stats.foreign, 1);
            return None;
        }
        if self.last_time.is_some_and(|(last, at)| {
            last == *bytes && now.saturating_duration_since(at) < DUPLICATE
        }) {
            add(&stats.duplicate, 1);
            return None;
        }
        self.last_time = Some((*bytes, now));
        Some(Body::Art {
            stream,
            position_ms,
        })
    }

    fn receive(&mut self, peer: SocketAddr, data: &[u8], now: Instant) {
        if !self.lane.active() {
            return;
        }
        if peer != SocketAddr::V4(self.lane.cfg.peer) {
            add(&self.lane.stats.foreign, 1);
            return;
        }
        if now < self.lane.origin {
            add(&self.lane.stats.stale, 1);
            return;
        }
        let Some(body) = (match self.lane.cfg.stream {
            Some(stream) => self.art(data, stream, now),
            None => self.osc(data, now),
        }) else {
            return;
        };
        let lane = &self.lane;
        let stats = &lane.stats;
        let Ok(mut queue) = lane.queue.lock() else {
            stats.fail(IO);
            return;
        };
        if !lane.active() {
            return;
        }
        if queue.len() >= CAPACITY {
            if lane.cfg.stream.is_none() {
                // A discarded UP could leave an unrelated old action held.
                add(&stats.dropped, queue.len() as u64 + 1);
                queue.clear();
                stats.fail(OVERFLOW);
                return;
            }
            queue.pop_front();
            add(&stats.dropped, 1);
        }
        queue.push_back(Message { at: now, body });
        add(&stats.received, 1);
        if let Body::Art { position_ms, .. } = body {
            stats
                .position
                .store(position_ms.saturating_add(1), Ordering::Relaxed);
        }
        let elapsed = now
            .duration_since(lane.origin)
            .as_millis()
            .min((u64::MAX - 1) as u128) as u64;
        stats.last.store(elapsed + 1, Ordering::Relaxed);
    }

    fn send(&mut self, packet: Packet, issued: Instant, now: Instant) -> Result<()> {
        let lane = &self.lane;
        if !lane.active() || lane.cfg.stream.is_some() {
            return Err("liaison OSC inactive".into());
        }
        if issued < lane.origin || now < issued || now.duration_since(issued) >= MAX_AGE {
            add(&lane.stats.stale, 1);
            return Err("retour périmé".into());
        }
        match self.socket.send(packet.data(), lane.cfg.peer) {
            Ok(n) if n == packet.data().len() => {
                self.feedback.retain(|entry| {
                    entry.packet != packet && now.saturating_duration_since(entry.at) < ECHO
                });
                Self::record(&mut self.feedback, Sample { at: now, packet });
                add(&lane.stats.sent, 1);
                Ok(())
            }
            Err(e)
                if matches!(
                    e.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                ) =>
            {
                add(&lane.stats.dropped, 1);
                Err("envoi temporairement indisponible".into())
            }
            _ => {
                lane.stats.fail(IO);
                Err("envoi UDP impossible".into())
            }
        }
    }

    fn drain(&mut self) {
        // Check one octet beyond the limit to detect a truncated UDP packet.
        let mut bytes = [0; MAX_OSC + 1];
        for _ in 0..READ_LIMIT {
            if !self.lane.active() {
                break;
            }
            match self.socket.receive(&mut bytes) {
                Ok((n, peer)) if n <= bytes.len() => {
                    self.receive(peer, &bytes[..n], Instant::now())
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                // WinSock reports WSAEMSGSIZE instead of truncation.
                Err(e) if e.raw_os_error() == Some(10040) => add(&self.lane.stats.invalid, 1),
                _ => {
                    self.lane.stats.fail(IO);
                    break;
                }
            }
        }
    }
}

impl Drop for Driver {
    fn drop(&mut self) {
        if self.lane.active() {
            self.lane.stats.fail(IO)
        }
    }
}

struct Order {
    packet: Packet,
    issued: Instant,
    reply: mpsc::SyncSender<Result<()>>,
}

pub(super) struct Worker {
    orders: mpsc::SyncSender<Order>,
    handle: Option<thread::JoinHandle<()>>,
    stop: Arc<AtomicBool>,
    lane: Arc<Lane>,
}

impl Worker {
    pub(super) fn start(socket: Box<dyn Datagram>, lane: Arc<Lane>) -> Result<Self> {
        // Discard any traffic pending before the explicit arm. Require the
        // queue to be empty at least once; fail closed under a sustained flood.
        let mut buf = [0; MAX_OSC + 1];
        let mut clear = false;
        for _ in 0..READ_LIMIT {
            match socket.receive(&mut buf) {
                Ok(_) => (),
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {
                    clear = true;
                    break;
                }
                Err(e)
                    if e.kind() == io::ErrorKind::Interrupted
                        || e.raw_os_error() == Some(10040) =>
                {
                    continue;
                }
                Err(_) => return Err("lecture UDP impossible avant armement".into()),
            }
        }
        if !clear {
            return Err("file UDP saturée avant armement".into());
        }
        let (orders, rx) = mpsc::sync_channel::<Order>(1);
        let stop = Arc::new(AtomicBool::new(false));
        let cancel = stop.clone();
        let mut driver = Driver::new(lane.clone(), socket);
        let handle = thread::Builder::new()
            .name("OSC ArtTimeCode".into())
            .spawn(move || {
                while !cancel.load(Ordering::Acquire)
                    && driver.lane.stats.fault.load(Ordering::Acquire) == GOOD
                {
                    match rx.try_recv() {
                        Ok(order) => {
                            let ack = driver.send(order.packet, order.issued, Instant::now());
                            let _ = order.reply.send(ack);
                        }
                        Err(mpsc::TryRecvError::Disconnected) => break,
                        Err(mpsc::TryRecvError::Empty) => (),
                    }
                    driver.drain();
                    thread::park_timeout(Duration::from_millis(1));
                }
            })
            .map_err(|_| "fil UDP indisponible")?;
        Ok(Self {
            orders,
            handle: Some(handle),
            stop,
            lane,
        })
    }

    pub(super) fn feedback(&self, packet: Packet) -> Result<()> {
        if !self.lane.active() {
            return Err("source OSC en défaut".into());
        }
        let (reply, rx) = mpsc::sync_channel(1);
        let order = Order {
            packet,
            issued: Instant::now(),
            reply,
        };
        if self.orders.try_send(order).is_err() {
            self.lane.stats.fail(IO);
            return Err("commande d’envoi indisponible".into());
        }
        if let Some(handle) = &self.handle {
            handle.thread().unpark()
        }
        rx.recv_timeout(ACK).map_err(|_| {
            self.lane.stats.fail(IO);
            "fil UDP sans réponse"
        })?
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        self.lane.enabled.store(false, Ordering::Release);
        self.stop.store(true, Ordering::Release);
        if let Some(handle) = self.handle.take() {
            handle.thread().unpark();
            let _ = handle.join();
        }
    }
}

#[cfg(test)]
#[path = "driver_tests.rs"]
mod tests;
