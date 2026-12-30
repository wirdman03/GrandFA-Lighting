//! Explicit OSC output. No socket until ARM. Configuration is process-local
//! and cannot be supplied by playback, macros, the video simulator or a show.
use lanterne::{
    engine::{
        maps::{location, Edition},
        CueAddress, Engine,
    },
    osc_scalar, video,
};
struct Grant {
    edition: Edition,
    packets: Vec<Arc<[u8]>>,
    indices: String,
}
use std::{
    collections::BTreeMap,
    net::{SocketAddrV4, UdpSocket},
    sync::{
        atomic::{
            AtomicBool, AtomicU32, AtomicU64, AtomicUsize,
            Ordering::{AcqRel, Acquire, Relaxed, Release},
        },
        mpsc::{sync_channel, SyncSender, TrySendError},
        Arc, Mutex, OnceLock, Weak,
    },
    thread,
    time::{Duration, Instant},
};
type Reply = Result<String, String>;

#[path = "bridge/metrics.rs"]
mod metrics;
use metrics::{Cause, Metrics};
#[cfg(all(test, target_os = "macos"))]
#[path = "bridge/loop_lab.rs"]
pub(crate) mod loop_lab;
#[cfg(test)]
#[path = "bridge/rearm_tests.rs"]
mod rearm_tests;
#[cfg(test)]
#[path = "bridge/starts.rs"]
mod starts;

#[derive(Default)]
struct State {
    target: Option<SocketAddrV4>,
    socket: Option<UdpSocket>,
    generation: u64,
    linked: bool,
    maps: BTreeMap<(u16, u16), Arc<Grant>>,
    fractions: BTreeMap<CueAddress, Arc<Grant>>,
    sent: u64,
    errors: u64,
    fault: bool,
}
const MAX_MAPS: usize = 4096;

// A prefilter only. An inactive sequence must not fill the render queue
// with unapproved calls while another sequence has a valid mapping. The
// writer owns State and publishes a generation after its sorted addresses.
// The renderer reads the generation twice, with no retry on conflict.
// Neither a match here nor a queue entry confers permission to send.
struct Interests {
    linked: AtomicBool,
    used: AtomicUsize,
    addresses: Box<[AtomicU32]>,
}

impl Default for Interests {
    fn default() -> Self {
        Self {
            linked: AtomicBool::new(false),
            used: AtomicUsize::new(0),
            addresses: (0..MAX_MAPS).map(|_| AtomicU32::new(0)).collect(),
        }
    }
}

fn address_key((sequence, cue): (u16, u16)) -> u32 {
    (u32::from(sequence) << 16) | u32::from(cue)
}

impl Interests {
    fn publish(&self, state: &State) {
        self.linked.store(state.linked, Release);
        for (entry, &key) in self.addresses.iter().zip(state.maps.keys()) {
            entry.store(address_key(key), Release);
        }
        self.used.store(state.maps.len(), Release);
    }

    fn contains(&self, key: (u16, u16)) -> bool {
        self.addresses[..self.used.load(Acquire)]
            .binary_search_by_key(&address_key(key), |item| item.load(Acquire))
            .is_ok()
    }
}

// The 16 KiB integer index remains unchanged. Only the writer allocates
// the optional 32 KiB fractional index, on the first admitted fraction.
// Published under the same generation and the same combined MAX_MAPS.
struct Fractions {
    used: AtomicUsize,
    addresses: Box<[AtomicU64]>,
}
impl Fractions {
    fn new() -> Self {
        Self {
            used: AtomicUsize::new(0),
            addresses: (0..MAX_MAPS).map(|_| AtomicU64::new(0)).collect(),
        }
    }
    fn key((sid, n): CueAddress) -> u64 {
        (u64::from(sid) << 32) | u64::from(n.thousandths())
    }
    fn publish(&self, state: &State) {
        for (entry, &key) in self.addresses.iter().zip(state.fractions.keys()) {
            entry.store(Self::key(key), Release);
        }
        self.used.store(state.fractions.len(), Release);
    }
    fn contains(&self, key: CueAddress) -> bool {
        self.addresses[..self.used.load(Acquire)]
            .binary_search_by_key(&Self::key(key), |item| item.load(Acquire))
            .is_ok()
    }
}

#[derive(Default)]
struct Shared {
    state: Mutex<State>,
    interests: Interests,
    fractions: OnceLock<Fractions>,
    // Generation also identifies inactive selections. A zero epoch avoids
    // all render allocation when no automatic routes are active.
    generation: AtomicU64,
    epoch: AtomicU64,
    dropped: Metrics,
}
pub struct Control(Arc<Shared>);
pub struct Outlet {
    shared: Arc<Shared>,
    queue: SyncSender<Call>,
    active: BTreeMap<u16, Arc<()>>,
}
struct Call {
    epoch: u64,
    cue: Option<u32>,
    edition: Option<Edition>,
    issued: Instant,
    live: Weak<()>,
}

pub fn start() -> (Control, Outlet) {
    let shared = Arc::<Shared>::default();
    let (queue, events) = sync_channel::<Call>(64);
    let worker = shared.clone();
    thread::spawn(move || {
        for call in events {
            worker.deliver(call);
        }
    });
    (
        Control(shared.clone()),
        Outlet {
            shared,
            queue,
            active: BTreeMap::new(),
        },
    )
}

impl Outlet {
    /// Called for every accepted launch. A later launch without a video
    /// link must also cancel the previous launch of this sequence.
    pub fn launch(&mut self, sid: u16, cue: Option<u32>, edition: Option<Edition>) {
        self.active.remove(&sid);
        let epoch = self.shared.epoch.load(Acquire);
        if epoch == 0 || (cue.is_none() && edition.is_none()) {
            return;
        }
        let issued = Instant::now();
        if !self.shared.interested(epoch, cue, edition.as_ref()) {
            return;
        }
        let life = Arc::new(());
        let call = Call {
            epoch,
            cue,
            edition,
            issued,
            live: Arc::downgrade(&life),
        };
        match self.queue.try_send(call) {
            Ok(()) => {
                self.active.insert(sid, life);
            }
            Err(TrySendError::Full(_)) => self.shared.dropped.record(Cause::Full),
            Err(TrySendError::Disconnected(_)) => self.shared.dropped.record(Cause::Closed),
        }
    }
    pub fn retire(&mut self, engine: &Engine) {
        self.active.retain(|&sid, _| engine.playing(sid));
    }
}
impl Shared {
    fn interested(&self, epoch: u64, cue: Option<u32>, edition: Option<&Edition>) -> bool {
        let numbered = cue.is_some() && self.interests.linked.load(Acquire);
        let mapped = edition.is_some_and(|e| match e.address.1.integer() {
            Some(n) => self.interests.contains((e.address.0, n)),
            None => self.fractions.get().is_some_and(|f| f.contains(e.address)),
        });
        // Reading even one entry of a later publication also observes its
        // preceding invalidation. A mixed lookup cannot pass this final read.
        (numbered || mapped) && epoch != 0 && self.epoch.load(Acquire) == epoch
    }

    // Withdraw authority before waiting for a sender already inside the
    // state mutex. Only an exactly parsed OFF (or an owned shutdown) calls
    // this. A delayed withdrawal must never cancel a different generation.
    fn withdraw(&self, generation: u64) {
        let _ = self.epoch.compare_exchange(generation, 0, AcqRel, Acquire);
    }

    fn close(&self, generation: u64, explicit: bool) -> Result<u64, &'static str> {
        self.close_if(generation, explicit, false)
    }

    fn close_if(&self, generation: u64, explicit: bool, strict: bool) -> Result<u64, &'static str> {
        // Never fence a future generation supplied by a caller. An old
        // generation cannot be reused (publication is monotonic).
        if strict && (generation == u64::MAX || self.generation.load(Acquire) != generation) {
            return Err("génération périmée");
        }
        self.withdraw(generation);
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        // An in-flight datagram may have failed during withdrawal. The
        // failed target must also be forgotten, but never a new selection.
        if state.generation != generation
            && (strict || !(state.fault && state.generation == generation.saturating_add(1)))
        {
            return Err("génération périmée");
        }
        if explicit || state.target.is_some() || state.socket.is_some() {
            state.forget(self);
        }
        Ok(state.generation)
    }

    // Account for the first failed check only, in the original fence order.
    fn current(&self, call: &Call, now: &impl Fn() -> Instant) -> bool {
        let cause = if call.epoch == 0 {
            Cause::Stale
        } else if call.live.upgrade().is_none() {
            Cause::Replaced
        } else if now().saturating_duration_since(call.issued) > Duration::from_millis(100) {
            Cause::Expired
        } else if self.epoch.load(Acquire) != call.epoch {
            Cause::Stale
        } else {
            return true;
        };
        self.dropped.record(cause);
        false
    }

    fn deliver(&self, call: Call) {
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        self.deliver_locked(&mut state, call, State::emit);
    }

    fn deliver_locked(
        &self,
        state: &mut State,
        call: Call,
        emit: impl FnMut(&mut State, &[u8], &Shared) -> Result<(), String>,
    ) {
        self.deliver_with_clock(state, call, emit, Instant::now);
    }

    fn deliver_with_clock(
        &self,
        state: &mut State,
        call: Call,
        mut emit: impl FnMut(&mut State, &[u8], &Shared) -> Result<(), String>,
        now: impl Fn() -> Instant,
    ) {
        // One presentation per call, even on rejection. The safety checks
        // still read a fresh time before each possible send.
        self.dropped
            .present(now().saturating_duration_since(call.issued));
        if state.generation != call.epoch {
            return self.dropped.record(Cause::Stale);
        }
        if !self.current(&call, &now) {
            return;
        }
        // Remember only the last literal video number within this launch.
        // A later GO, impulse or change of number must still be transmitted.
        let mut linked_packet = None;
        if let Some(n) = call.cue.filter(|_| state.linked) {
            match video::osc("CUE", &n.to_string()) {
                Ok(data) => {
                    if !self.current(&call, &now) {
                        return;
                    }
                    if emit(state, &data, self).is_err() {
                        return;
                    }
                    linked_packet = Some(data);
                }
                Err(_) => self.dropped.record(Cause::Invalid),
            }
        }
        let Some(edition) = &call.edition else {
            return;
        };
        let Some(grant) = state.grant(edition.address).cloned() else {
            return;
        };
        let mut last_start = linked_packet.as_deref();
        for message in &grant.packets {
            if !grant.edition.same(edition) {
                return self.dropped.record(Cause::Stale);
            }
            if !self.current(&call, &now) {
                return;
            }
            let packet = message.as_ref();
            if last_start == Some(packet) {
                continue;
            }
            // The OSC encoder enforces one integer on this exact address.
            // Include the terminator to leave longer, similar paths alone.
            if matches!(
                packet.strip_prefix(osc_scalar::CUE.as_bytes()),
                Some([0, ..])
            ) {
                last_start = Some(packet);
            }
            if emit(state, message, self).is_err() {
                return;
            }
        }
    }
}
impl State {
    fn grant(&self, key: CueAddress) -> Option<&Arc<Grant>> {
        match key.1.integer() {
            Some(n) => self.maps.get(&(key.0, n)),
            None => self.fractions.get(&key),
        }
    }
    fn insert_grant(&mut self, grant: Arc<Grant>) {
        let key = grant.edition.address;
        if let Some(n) = key.1.integer() {
            self.maps.insert((key.0, n), grant);
        } else {
            self.fractions.insert(key, grant);
        }
    }
    fn revoke(&mut self, key: CueAddress) -> Option<Arc<Grant>> {
        match key.1.integer() {
            Some(n) => self.maps.remove(&(key.0, n)),
            None => self.fractions.remove(&key),
        }
    }
    fn total(&self) -> usize {
        self.maps.len() + self.fractions.len()
    }
    fn status(&self, shared: &Shared, tag: u64) -> String {
        let (ip, port) = self.target.map_or_else(
            || ("-".into(), "-".into()),
            |a| (a.ip().to_string(), a.port().to_string()),
        );
        let state = if self.fault {
            "FAULT"
        } else if self.socket.is_some() {
            "ARMED"
        } else if self.target.is_some() {
            "READY"
        } else {
            "OFF"
        };
        format!("BRIDGE STATUS #{tag} generation={} state={state} ip={ip} port={port} sent={} errors={} dropped={} linked={} mapped={}",
            self.generation,self.sent,self.errors,shared.dropped.load(Relaxed),u8::from(self.linked),self.total())
    }
    fn changed(&mut self, shared: &Shared) {
        self.generation = self.generation.saturating_add(1);
        // Zero fences this edit. An active generation is never reused.
        shared.epoch.store(0, Release);
        shared.interests.publish(self);
        if !self.fractions.is_empty() {
            shared.fractions.get_or_init(Fractions::new).publish(self);
        } else if let Some(index) = shared.fractions.get() {
            index.used.store(0, Release);
        }
        shared.epoch.store(
            if self.linked || self.total() != 0 {
                self.generation
            } else {
                0
            },
            Release,
        );
        shared.generation.store(self.generation, Release);
    }
    fn forget(&mut self, shared: &Shared) {
        self.socket = None;
        self.target = None;
        self.maps.clear();
        self.fractions.clear();
        self.linked = false;
        self.fault = false;
        self.changed(shared);
    }
    fn fail(&mut self, shared: &Shared) -> String {
        self.socket = None;
        self.fault = true;
        self.maps.clear();
        self.fractions.clear();
        self.errors = self.errors.saturating_add(1);
        self.linked = false;
        self.changed(shared);
        "sortie UDP en défaut, vérifier la destination et réarmer".into()
    }
    fn emit(&mut self, data: &[u8], shared: &Shared) -> Result<(), String> {
        let socket = self.socket.as_ref().ok_or("sortie désarmée")?;
        if socket.send(data).ok() != Some(data.len()) {
            return Err(self.fail(shared));
        }
        self.sent = self.sent.saturating_add(1);
        Ok(())
    }
    fn apply(&mut self, verb: &str, args: &[&str], shared: &Shared) -> Reply {
        if verb == "MAPPED" {
            let [tag, raw] = args else {
                return Err("requête et cue attendues".into());
            };
            let tag = tag
                .parse::<u64>()
                .map_err(|_| "numéro de requête invalide")?;
            let key = location(raw).map_err(|e| format!("#{tag} {e}"))?;
            let (identity, indices) = self
                .grant(key)
                .filter(|g| !g.edition.expired())
                .map_or((0, "-"), |g| (g.edition.identity, g.indices.as_str()));
            return Ok(format!("BRIDGE MAPPED #{tag} generation={} cue={raw} identity={identity} indices={indices}",self.generation));
        }
        if verb == "STATUS" {
            let [tag] = args else {
                return Err("numéro de requête attendu".into());
            };
            let tag = tag
                .parse::<u64>()
                .map_err(|_| "numéro de requête invalide")?;
            return Ok(self.status(shared, tag));
        }
        let Some((raw, tail)) = args.split_first() else {
            return Err("génération attendue".into());
        };
        if raw.parse::<u64>().ok() != Some(self.generation) || self.generation == u64::MAX {
            return Err("génération périmée".into());
        }
        match (verb, tail) {
            ("TARGET", [ip, port]) => {
                if self.socket.is_some() {
                    return Err("couper la sortie avant de changer de cible".into());
                }
                self.target = Some(osc_scalar::address(ip, port)?);
                self.fault = false;
            }
            ("ARM", []) => {
                if self.socket.is_some() {
                    return Err("sortie déjà armée".into());
                }
                let dst = self.target.ok_or("aucune cible définie")?;
                let setup = || {
                    let socket = UdpSocket::bind(("0.0.0.0", 0))?;
                    socket.set_broadcast(false)?;
                    socket.set_nonblocking(true)?;
                    socket.connect(dst)?;
                    std::io::Result::Ok(socket)
                };
                self.socket = Some(setup().map_err(|_| self.fail(shared))?);
                self.fault = false;
                self.linked = false;
            }
            ("LINK", [value @ ("ON" | "OFF")]) => {
                if self.socket.is_none() {
                    return Err("sortie désarmée".into());
                }
                self.linked = *value == "ON";
            }
            ("UNMAP", []) => {
                self.maps.clear();
                self.fractions.clear();
            }
            ("UNMAP", [raw]) => {
                if self.revoke(location(raw)?).is_none() {
                    return Err("activation absente".into());
                }
            }
            ("SEND", [path, kind, payload]) => {
                let data = osc_scalar::packet(path, kind, payload)?;
                self.emit(&data, shared)?;
                return Ok(format!(
                    "BRIDGE SEND generation={} bytes={}",
                    self.generation,
                    data.len()
                ));
            }
            _ => return Err("commande de liaison invalide".into()),
        }
        self.changed(shared);
        Ok(format!("BRIDGE {verb} generation={}", self.generation))
    }
}
#[path = "bridge/guard.rs"]
mod guard;

impl Control {
    /// Only the editor can configure an inactive target. Never keep this lock
    /// while preparing a transaction or waiting on the renderer.
    pub fn idle_target(&self, generation: u64) -> Result<SocketAddrV4, String> {
        let state = self.0.state.lock().unwrap_or_else(|e| e.into_inner());
        if generation != state.generation || generation == u64::MAX {
            return Err("génération périmée".into());
        }
        state
            .target
            .filter(|_| {
                state.socket.is_none() && !state.fault && !state.linked && state.total() == 0
            })
            .ok_or("cible prête et désarmée, sans admission attendue".into())
    }
    pub fn command(&self, cmd: &str) -> Reply {
        let mut words = cmd.split_whitespace();
        if words.next() != Some("BRIDGE") {
            return Err("BRIDGE commande inconnue".into());
        }
        let verb = words
            .next()
            .filter(|s| {
                matches!(
                    *s,
                    "STATUS"
                        | "ARM"
                        | "TARGET"
                        | "LINK"
                        | "SEND"
                        | "OFF"
                        | "UNMAP"
                        | "MAPPED"
                        | "METRICS"
                )
            })
            .ok_or("BRIDGE commande inconnue")?;
        if cmd.len() > 4200 {
            return Err(format!("BRIDGE {verb} requête trop longue"));
        }
        if verb == "METRICS" {
            return self.0.metrics(cmd);
        }
        let args = words.collect::<Vec<_>>();
        if let ("OFF", ["IF", raw]) = (verb, args.as_slice()) {
            let generation = raw
                .parse::<u64>()
                .ok()
                .filter(|g| g.to_string() == *raw)
                .ok_or("BRIDGE OFF génération invalide")?;
            return self
                .0
                .close_if(generation, true, true)
                .map(|n| format!("BRIDGE OFF generation={n}"))
                .map_err(|e| format!("BRIDGE OFF {e}"));
        }
        if verb == "OFF" && args.is_empty() {
            return self
                .0
                .close(self.0.generation.load(Acquire), true)
                .map(|n| format!("BRIDGE OFF generation={n}"))
                .map_err(|e| format!("BRIDGE OFF {e}"));
        }
        let mut state = self.0.state.lock().unwrap_or_else(|e| e.into_inner());
        state
            .apply(verb, &args, &self.0)
            .map_err(|e| format!("BRIDGE {verb} {e}"))
    }
    pub fn admit(
        &self,
        generation: u64,
        identity: u64,
        edition: Edition,
        parameters: &[&str],
    ) -> Reply {
        let mut state = self.0.state.lock().unwrap_or_else(|e| e.into_inner());
        if generation != state.generation || generation == u64::MAX {
            return Err("génération périmée".into());
        }
        let addr = state
            .target
            .filter(|_| state.socket.is_some())
            .ok_or("sortie désarmée")?;
        let packets = edition.admit(identity, addr, parameters)?;
        let key = edition.address;
        if state.total() >= MAX_MAPS && state.grant(key).is_none() {
            return Err("4096 cues actives au maximum".into());
        }
        // admit has checked the canonical, strictly increasing row numbers.
        let indices = parameters
            .iter()
            .map(|row| row.split_once('@').unwrap().0)
            .collect::<Vec<_>>()
            .join(",");
        state.insert_grant(Arc::new(Grant {
            edition,
            packets,
            indices,
        }));
        state.changed(&self.0);
        Ok(format!("BRIDGE MAP generation={}", state.generation))
    }
    pub fn retire(&self) {
        if self.0.epoch.load(Acquire) == 0 {
            return;
        }
        let mut state = self.0.state.lock().unwrap_or_else(|e| e.into_inner());
        let count = state.total();
        state.maps.retain(|_, admitted| !admitted.edition.expired());
        state
            .fractions
            .retain(|_, admitted| !admitted.edition.expired());
        if count != state.total() {
            state.changed(&self.0);
        }
    }
    pub fn off(&self) {
        let _ = self.0.close(self.0.generation.load(Acquire), false);
    }
}
impl Drop for Control {
    fn drop(&mut self) {
        self.off();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn armed() -> (Control, Outlet, UdpSocket) {
        let udp = UdpSocket::bind("127.0.0.1:0").unwrap();
        udp.set_read_timeout(Some(Duration::from_millis(40)))
            .unwrap();
        let (c, o) = start();
        c.command(&format!(
            "BRIDGE TARGET 0 {}",
            udp.local_addr().unwrap().to_string().replace(':', " ")
        ))
        .unwrap();
        c.command("BRIDGE ARM 1").unwrap();
        c.command("BRIDGE LINK 2 ON").unwrap();
        (c, o, udp)
    }
    #[test]
    fn stale_events_and_old_generations_are_never_replayed() {
        let (ctrl, out, udp) = armed();
        let live = Arc::new(());
        let next = || Call {
            epoch: 3,
            cue: Some(5),
            edition: None,
            issued: Instant::now(),
            live: Arc::downgrade(&live),
        };
        out.shared.deliver(Call {
            live: Weak::new(),
            ..next()
        });
        out.shared.deliver(Call {
            issued: Instant::now() - Duration::from_millis(101),
            ..next()
        });
        ctrl.command("BRIDGE LINK 3 OFF").unwrap();
        ctrl.command("BRIDGE LINK 4 ON").unwrap();
        out.shared.deliver(next());
        assert!(ctrl
            .command("BRIDGE STATUS 1")
            .unwrap()
            .contains("sent=0 errors=0 dropped=3 linked=1"));
        assert!(udp.recv(&mut [0; 64]).is_err());
    }
    #[test]
    fn full_queue_never_blocks_and_fault_revokes_both_routes() {
        let (ctrl, mut out, _udp) = armed();
        let (tx, _rx) = sync_channel(1);
        out.queue = tx;
        out.launch(1, Some(1), None);
        out.launch(1, Some(4), None);
        assert!(out.active.is_empty());
        ctrl.0.state.lock().unwrap().fail(&ctrl.0);
        assert!(ctrl.command("BRIDGE LINK 3 ON").is_err());
        assert!(ctrl
            .command("BRIDGE STATUS 1")
            .unwrap()
            .contains("state=FAULT"));
        assert_eq!(out.shared.epoch.load(Acquire), 0);
        ctrl.off();
        assert!(ctrl
            .command("BRIDGE STATUS 1")
            .unwrap()
            .contains("state=OFF ip=- port=-"));
    }
}

#[test]
fn exact_fractional_prefilter_and_revocation_without_socket() {
    let mut engine = Engine::default();
    for cmd in [
        "PATCH 1 1 1 DIM",
        "SELECT 1",
        "SET DIM 1",
        "STORE 1:1 0",
        "STORE 1:1.001 0",
        "STORE 1:1.01 0",
        "MAPSET 1:1 1 2F61 T -",
        "MAPSET 1:1.001 1 2F62 T -",
        "MAPSET 1:1.01 1 2F63 T -",
    ] {
        engine.apply(cmd, 0).unwrap();
    }
    let edition = |text| engine.map_edition_exact(location(text).unwrap()).unwrap();
    let a = edition("1:1");
    let b = edition("1:1.001");
    let c = edition("1:1.01");
    let shared = Shared::default();
    let mut state = State::default();
    let insert = |s: &mut State, edition| {
        s.insert_grant(Arc::new(Grant {
            edition,
            packets: vec![],
            indices: "1".into(),
        }));
        s.changed(&shared);
    };
    insert(&mut state, edition("1:1"));
    assert!(shared.fractions.get().is_none());
    assert!(shared.interested(1, None, Some(&a)));
    assert!(!shared.interested(1, None, Some(&b)));
    insert(&mut state, edition("1:1.001"));
    assert_eq!(state.total(), 2);
    assert!(state.grant(b.address).unwrap().edition.same(&b));
    assert!(state.grant(c.address).is_none());
    assert!(!shared.interested(1, None, Some(&a)));
    assert!(shared.interested(2, None, Some(&a)));
    assert!(shared.interested(2, None, Some(&b)));
    assert!(!shared.interested(2, None, Some(&c)));
    state.revoke(b.address).unwrap();
    state.changed(&shared);
    assert!(shared.interested(3, None, Some(&a)));
    assert!(!shared.interested(3, None, Some(&b)));
    assert!(!shared.interested(2, None, Some(&b)));
    insert(&mut state, edition("1:1.01"));
    assert!(shared.interested(4, None, Some(&c)));
    state.forget(&shared);
    assert_eq!(state.total(), 0);
    assert_eq!(shared.epoch.load(Acquire), 0);
    assert!(!shared.interested(4, None, Some(&c)));
}
