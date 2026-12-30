//! Private, connected, IPv4 loopback sink. No wildcard bind, address
//! argument, bridge editor or scheduling request on this worker.
use super::*;
use std::net::{Ipv4Addr, SocketAddr};

pub(crate) struct Write {
    pub cue: u32,
    pub issued: Instant,
    pub call: Instant,
    pub done: Instant,
}

pub(crate) struct Video {
    control: Control,
    worker: thread::JoinHandle<Vec<Write>>,
}

#[derive(Clone)]
pub(crate) struct Cancel(Weak<Shared>);
impl Cancel {
    pub(crate) fn withdraw(&self) {
        if let Some(shared) = self.0.upgrade() {
            shared.withdraw(3);
        }
    }
}

impl Video {
    pub(crate) fn cancel(&self) -> Cancel {
        Cancel(Arc::downgrade(&self.control.0))
    }

    pub(crate) fn start(
        socket: UdpSocket,
        receiver: &UdpSocket,
        count: usize,
    ) -> Result<(Self, Outlet), String> {
        let peer = match socket.peer_addr().ok() {
            Some(SocketAddr::V4(addr)) if *addr.ip() == Ipv4Addr::LOCALHOST => addr,
            _ => return Err("destination vidéo hors boucle".into()),
        };
        if receiver.local_addr().ok() != Some(peer.into())
            || !matches!(socket.local_addr(), Ok(SocketAddr::V4(a)) if *a.ip()==Ipv4Addr::LOCALHOST)
            || socket.local_addr().ok() != receiver.peer_addr().ok()
            || !(2..=3601).contains(&count)
        {
            return Err("paire vidéo privée requise".into());
        }
        let shared = Arc::<Shared>::default();
        let control = Control(shared.clone());
        control.command(&format!("BRIDGE TARGET 0 127.0.0.1 {}", peer.port()))?;
        {
            // Ordinary ARM binds a wildcard. Substitute only the opening of
            // the already pinned pair. Keep generation, LINK and revocation.
            let mut state = shared.state.lock().map_err(|_| "état vidéo")?;
            state.socket = Some(socket);
            state.changed(&shared);
        }
        control.command("BRIDGE LINK 2 ON")?;
        let (queue, calls) = sync_channel::<Call>(64);
        let link = shared.clone();
        let mut writes = Vec::with_capacity(count);
        let worker = thread::spawn(move || {
            for call in calls {
                let cue = call.cue.unwrap_or(0);
                let issued = call.issued;
                let mut state = link.state.lock().unwrap();
                link.deliver_locked(&mut state, call, |s, bytes, shared| {
                    if writes.len() >= count {
                        return Err(s.fail(shared));
                    }
                    let call = Instant::now();
                    let result = s.emit(bytes, shared);
                    writes.push(Write {
                        cue,
                        issued,
                        call,
                        done: Instant::now(),
                    });
                    result
                });
            }
            writes
        });
        let outlet = Outlet {
            shared,
            queue,
            active: BTreeMap::new(),
        };
        Ok((Self { control, worker }, outlet))
    }

    pub(crate) fn finish(self) -> Result<(Vec<Write>, String), String> {
        // Caller has dropped the sole Outlet and both scheduling scopes.
        let writes = self.worker.join().map_err(|_| "travailleur vidéo")?;
        let state = self.control.command("BRIDGE STATUS 42")?;
        // Save the causal trace only once delivery has stopped. The file
        // on stderr is separate from the timing stream consumed by AV97.
        let metrics = self.control.command("BRIDGE METRICS 42")?;
        eprintln!("AV {metrics}");
        self.control.command("BRIDGE OFF")?;
        Ok((writes, state))
    }
}
