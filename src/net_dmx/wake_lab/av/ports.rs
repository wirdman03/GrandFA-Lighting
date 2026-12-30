//! Four sockets opened here, bound to kernel-selected ports on the exact
//! IPv4 loopback address. Retain both receiver handles until both outputs
//! have shut down. No arbitrary source, IP, target port or interface.
use super::*;

pub(super) struct Pair {
    pub sender: UdpSocket,
    pub reader: UdpSocket,
    pub source: SocketAddrV4,
}

fn local(addr: SocketAddr) -> Result<SocketAddrV4> {
    match addr {
        SocketAddr::V4(a) if *a.ip() == Ipv4Addr::LOCALHOST && a.port() != 0 => Ok(a),
        _ => Err("adresse hors boucle".into()),
    }
}

impl Pair {
    pub(super) fn new() -> Result<Self> {
        let create = || -> io::Result<_> {
            let socket = UdpSocket::bind(SocketAddrV4::new(Ipv4Addr::LOCALHOST, 0))?;
            socket.set_broadcast(false)?;
            Ok(socket)
        };
        let open = || -> io::Result<_> {
            let sender = create()?;
            let reader = create()?;
            sender.set_nonblocking(true)?;
            reader.set_read_timeout(Some(Duration::from_millis(25)))?;
            Ok((sender, reader))
        };
        let (sender, reader) = open().map_err(|_| "paire locale indisponible")?;
        let source = local(sender.local_addr().map_err(|_| "source absente")?)?;
        let target = local(reader.local_addr().map_err(|_| "cible absente")?)?;
        if source == target || sender.connect(target).is_err() || reader.connect(source).is_err() {
            return Err("paire locale non établie".into());
        }
        Ok(Self {
            sender,
            reader,
            source,
        })
    }
}

#[derive(Clone, Copy)]
pub(super) struct Write {
    pub call: Instant,
    pub done: Instant,
    pub seq: u8,
    pub end: bool,
    pub level: u16,
}

type Ledger = Arc<Mutex<Vec<Write>>>;
struct Sink {
    socket: UdpSocket,
    peer: SocketAddrV4,
    protocol: Protocol,
    ledger: Ledger,
}
impl Datagram for Sink {
    fn receive(&self, bytes: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        match self.socket.recv_from(bytes) {
            Ok(_) => Err(io::Error::other("retour inattendu")),
            Err(e) => Err(e),
        }
    }
    fn send(&self, bytes: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        let mut rows = self
            .ledger
            .try_lock()
            .map_err(|_| io::Error::other("accès concurrent"))?;
        if peer != self.peer || rows.len() >= rows.capacity() {
            return Err(io::Error::other("sortie hors contrat"));
        }
        let (seq, end, offset) = match (self.protocol, bytes.len()) {
            (Protocol::Art, 530) => (bytes[12], false, 18),
            (Protocol::Sacn, 638) => (bytes[111], bytes[112] == 0x40, 126),
            _ => return Err(io::Error::other("taille UDP invalide")),
        };
        let level = u16::from_be_bytes([bytes[offset], bytes[offset + 1]]);
        let call = Instant::now();
        let result = self.socket.send(bytes);
        rows.push(Write {
            call,
            done: Instant::now(),
            seq,
            end,
            level,
        });
        result
    }
}

pub(super) fn output(
    show: Show,
    socket: UdpSocket,
    reader: &UdpSocket,
    ledger: Ledger,
) -> Result<(Arc<Lane>, Link, Driver)> {
    let peer = local(socket.peer_addr().map_err(|_| "cible absente")?)?;
    let local = local(socket.local_addr().map_err(|_| "source absente")?)?;
    if reader.local_addr().ok() != Some(peer.into())
        || reader.peer_addr().ok() != Some(local.into())
        || socket.broadcast().unwrap_or(true)
    {
        return Err("liaison privée requise".into());
    }
    let protocol = show.plan.protocol;
    let cfg = Config {
        slot: 0,
        protocol,
        multicast: false,
        local,
        peer,
        prefix: 24,
        first: 1,
        last: 1,
        source: None,
        physical: 0,
        priority: 100,
    };
    let trace = Arc::new(trace::Registry::new());
    let mut lane = Lane::new(
        cfg,
        (protocol == Protocol::Sacn).then_some(CID_AV),
        Instant::now(),
    );
    lane.trace = Some(trace.prepare(&lane, 3).ok_or("trace locale indisponible")?);
    trace.register(&lane);
    let lane = Arc::new(lane);
    let link = Link {
        shared: Arc::default(),
        trace: Some(trace),
        skipped: Arc::default(),
        incoming: Vec::new(),
    };
    link.shared.lock().unwrap()[0] = Some(lane.clone());
    let mut driver = Driver::new(
        Box::new(Sink {
            socket,
            peer,
            protocol,
            ledger,
        }),
        protocol,
    );
    driver.attach(lane.clone())?;
    lane.enabled.store(true, Ordering::Release);
    Ok((lane, link, driver))
}

pub(super) struct PacketRead {
    pub at: Instant,
    pub len: usize,
    pub data: [u8; 639],
}

type Rows = Vec<PacketRead>;
type LinkReader = thread::JoinHandle<Result<Rows>>;
pub(super) struct Listeners {
    done: Arc<AtomicBool>,
    data: LinkReader,
    video: LinkReader,
}

fn capture(
    socket: UdpSocket,
    done: Arc<AtomicBool>,
    mut rows: Rows,
    until: Instant,
    announced: mpsc::SyncSender<()>,
) -> Result<Rows> {
    let peer = socket.peer_addr().map_err(|_| "pair absent")?;
    local(peer)?;
    announced.try_send(()).map_err(|_| "démarrage retiré")?;
    while Instant::now() < until {
        let mut data = [0; 639];
        match socket.recv_from(&mut data) {
            Ok((n, source)) => {
                let at = Instant::now();
                if source != peer || n >= data.len() || rows.len() >= rows.capacity() {
                    return Err("paquet étranger ou excédentaire".into());
                }
                rows.push(PacketRead { at, len: n, data });
            }
            Err(e)
                if matches!(
                    e.kind(),
                    io::ErrorKind::TimedOut | io::ErrorKind::WouldBlock
                ) =>
            {
                if done.load(Ordering::Acquire) {
                    return Ok(rows);
                }
            }
            Err(e) if e.kind() == io::ErrorKind::Interrupted => (),
            Err(_) => return Err("capture locale interrompue".into()),
        }
    }
    Err("récepteur hors délai".into())
}

impl Listeners {
    pub(super) fn start(
        lane: &Arc<Lane>,
        show: Show,
        data: &UdpSocket,
        video: &UdpSocket,
        cancel: bridge::loop_lab::Cancel,
    ) -> Result<Self> {
        let done = Arc::<AtomicBool>::default();
        let (ready, rx) = mpsc::sync_channel(2);
        let until = Instant::now() + show.duration() + Duration::from_secs(5);
        let listen = |peer: &UdpSocket, limit| -> Result<_> {
            let socket = peer.try_clone().map_err(|_| "récepteur absent")?;
            let stop = done.clone();
            let signal = ready.clone();
            let target = lane.clone();
            let fence = cancel.clone();
            let log = Vec::with_capacity(limit);
            Ok(thread::spawn(move || {
                let result = capture(socket, stop, log, until, signal);
                if result.is_err() {
                    fence.withdraw();
                    drop(Retire(&target));
                }
                result
            }))
        };
        let data = listen(data, show.count + 3)?;
        let video = listen(video, show.cues as usize)?;
        for _ in 0..2 {
            rx.recv_timeout(ACK).map_err(|_| "récepteur indisponible")?;
        }
        let weak = Arc::downgrade(lane);
        // No control channel. A byte or EOF is a permanent withdrawal.
        thread::spawn(move || {
            let _ = std::io::stdin().read(&mut [0u8; 1]);
            cancel.withdraw();
            if let Some(lane) = weak.upgrade() {
                drop(Retire(&lane));
            }
        });
        Ok(Self { done, data, video })
    }
    pub(super) fn finish(self) -> Result<[Rows; 2]> {
        self.done.store(true, Ordering::Release);
        let data = self.data.join().map_err(|_| "capture DMX")?;
        let video = self.video.join().map_err(|_| "capture OSC")?;
        Ok([data?, video?])
    }
}

#[test]
fn only_exact_local_ipv4_and_nonzero_ports() {
    for addr in [
        "0.0.0.0:1",
        "127.0.0.2:50000",
        "127.0.0.1:0",
        "[::1]:51000",
        "192.0.2.1:51000",
    ] {
        assert!(local(addr.parse().unwrap()).is_err());
    }
    assert_eq!(
        local("127.0.0.1:51000".parse().unwrap()).unwrap().port(),
        51000
    );
}
