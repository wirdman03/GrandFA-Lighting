//! Strict volatile configuration. Only ARM reaches the socket factory.
use super::*;
use std::fmt::Write;

fn number(text: &str) -> Result<u64> {
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_digit()) {
        return Err("nombre réseau incorrect".into());
    }
    text.parse()
        .map_err(|_| "nombre réseau hors limites".into())
}

fn bounded(text: &str, low: u16, high: u16) -> Result<u16> {
    u16::try_from(number(text)?)
        .ok()
        .filter(|n| (low..=high).contains(n))
        .ok_or_else(|| format!("nombre attendu entre {low} et {high}"))
}

fn slot(text: &str) -> Result<usize> {
    Ok(usize::from(bounded(text, 1, ENDPOINTS as u16)?) - 1)
}

fn cid(text: &str) -> Result<Cid> {
    if text.len() != 32 || !text.bytes().all(|c| c.is_ascii_hexdigit()) {
        return Err("CID de 32 chiffres hexadécimaux attendu".into());
    }
    let mut id = [0; 16];
    for (i, b) in id.iter_mut().enumerate() {
        *b = u8::from_str_radix(&text[i * 2..i * 2 + 2], 16).map_err(|_| "CID invalide")?;
    }
    if id == [0; 16] || id == wire::LAB_CID {
        return Err("CID nul ou réservé au banc".into());
    }
    Ok(id)
}

fn hex(id: Cid) -> String {
    let mut s = String::with_capacity(32);
    for b in id {
        let _ = write!(s, "{b:02X}");
    }
    s
}

fn address(text: &str) -> Result<Ipv4Addr> {
    let ip = text
        .parse::<Ipv4Addr>()
        .map_err(|_| "IPv4 explicite attendue")?;
    if !(1..224).contains(&ip.octets()[0]) {
        return Err("IPv4 unicast obligatoire".into());
    }
    Ok(ip)
}

fn local_address(local: &str) -> Result<(SocketAddrV4, u8)> {
    let (interface, local_port) = local
        .split_once(':')
        .ok_or("adresse locale et port attendus")?;
    let (interface, prefix) = interface.split_once('/').ok_or("préfixe IPv4 attendu")?;
    let prefix = bounded(prefix, 1, 30)? as u8;
    let local = SocketAddrV4::new(address(interface)?, bounded(local_port, 1, 65535)?);
    let mask = u32::MAX << (32 - prefix);
    let host = u32::from(*local.ip()) & !mask;
    if host == 0 || host == !mask {
        return Err("adresse de réseau ou de diffusion refusée".into());
    }
    Ok((local, prefix))
}

pub(crate) fn pair_addresses(local: &str, peer: &str) -> Result<(SocketAddrV4, u8, SocketAddrV4)> {
    let (local, prefix) = local_address(local)?;
    let (peer, port) = peer.split_once(':').ok_or("pair IPv4 et port attendus")?;
    let peer = SocketAddrV4::new(address(peer)?, bounded(port, 1, 65535)?);
    let mask = u32::MAX << (32 - prefix);
    let a = u32::from(*local.ip());
    let b = u32::from(*peer.ip());
    if a & mask != b & mask || local.ip().is_loopback() != peer.ip().is_loopback() {
        return Err("pair hors du préfixe local".into());
    }
    if b & !mask == 0 || b & !mask == !mask {
        return Err("adresse de réseau ou de diffusion refusée".into());
    }
    if local == peer || (a == b && !local.ip().is_loopback()) {
        return Err("retour vers l’interface locale refusé".into());
    }
    Ok((local, prefix, peer))
}

impl Config {
    fn parse(words: &[&str], own: Option<Cid>) -> Result<Self> {
        let [index, dir, protocol, local, peer, first, last, identity, priority] = words else {
            return Err(
                "emplacement, sens, protocole, adresses, plage, source et priorité attendus".into(),
            );
        };
        let slot = slot(index)?;
        let multicast = *protocol == "SACNMC";
        let protocol = match *protocol {
            "ARTNET" => Protocol::Art,
            "SACN" | "SACNMC" if own.is_some() => Protocol::Sacn,
            "SACN" | "SACNMC" => return Err("définir le CID local avant sACN".into()),
            _ => return Err("protocole ARTNET, SACN ou SACNMC attendu".into()),
        };
        let input = match *dir {
            "IN" => true,
            "OUT" => false,
            _ => return Err("direction IN ou OUT attendue".into()),
        };
        let maximum = if input && protocol == Protocol::Sacn {
            63999
        } else {
            32768
        };
        let first = bounded(first, 1, maximum)?;
        let last = bounded(last, first, maximum)?;
        if usize::from(last - first) >= SPAN {
            return Err("16 univers par liaison maximum".into());
        }
        let (local, prefix, peer) = if multicast && !input {
            if *peer != "GROUP" {
                return Err("sortie SACNMC vers GROUP obligatoire".into());
            }
            let (local, prefix) = local_address(local)?;
            (local, prefix, multicast::destination(first))
        } else {
            let pair = super::pair_addresses(local, peer)?;
            if multicast && pair.0.port() != multicast::PORT {
                return Err("port local 5568 obligatoire en entrée SACNMC".into());
            }
            if multicast && Self::loopback_receiver(pair.2) {
                return Err("port 5568 réservé à la réception SACNMC sur la boucle locale".into());
            }
            pair
        };
        let (source, physical) = match (input, protocol) {
            (true, Protocol::Art) => {
                let (label, port) = identity.split_once(':').unwrap_or((identity, "0"));
                (
                    Some(Source::ArtNet(bounded(label, 1, 65535)?)),
                    bounded(port, 0, 255)? as u8,
                )
            }
            (true, Protocol::Sacn) => {
                let id = cid(identity)?;
                if Some(id) == own {
                    return Err("CID local refusé en entrée".into());
                }
                (Some(Source::Sacn(id)), 0)
            }
            (false, _) if *identity == "-" => (None, 0),
            _ => return Err("source de sortie attendue sous la forme -".into()),
        };
        let priority = if !input && protocol == Protocol::Sacn {
            bounded(priority, 0, 200)? as u8
        } else if *priority == "-" {
            100
        } else {
            return Err("priorité des sorties sACN uniquement".into());
        };
        Ok(Self {
            slot,
            protocol,
            multicast,
            local,
            prefix,
            peer,
            first,
            last,
            source,
            physical,
            priority,
        })
    }

    fn returns_to(self, local: SocketAddrV4, peer: SocketAddrV4) -> bool {
        self.local == peer
            || self.peer == local
            || (!self.local.ip().is_loopback() && self.local.ip() == peer.ip())
            || (!self.peer.ip().is_loopback() && self.peer.ip() == local.ip())
    }

    fn loopback_receiver(address: SocketAddrV4) -> bool {
        address.ip().is_loopback() && address.port() == multicast::PORT
    }

    // A wildcard receiver also intercepts packets sent to loopback aliases,
    // even if the operator selected a non-loopback interface.
    fn catches_loopback(self, peer: SocketAddrV4) -> bool {
        self.multicast_input() && Self::loopback_receiver(peer)
    }

    fn reserves_port(self, local: SocketAddrV4) -> bool {
        self.multicast_input() && local.port() == multicast::PORT
    }

    fn compatible(self, other: Self) -> Result<()> {
        // A wildcard UDP bind is required to obtain group destinations on
        // all three platforms. Never let it absorb a second local service.
        if self.reserves_port(other.local) || other.reserves_port(self.local) {
            if !(self.multicast_input() && other.multicast_input() && self.local == other.local) {
                return Err("port 5568 réservé à une seule interface de réception SACNMC".into());
            }
        } else if self.local == other.local && self.multicast != other.multicast {
            return Err("séparer les ports multicast et unicast".into());
        }
        if self.returns_to(other.local, other.peer)
            || self.catches_loopback(other.peer)
            || other.catches_loopback(self.peer)
        {
            return Err("retour vers une autre interface locale".into());
        }
        if self.local.ip() == other.local.ip() && self.prefix != other.prefix {
            return Err("préfixes locaux contradictoires".into());
        }
        if (self.local == other.local || self.peer == other.peer) && self.protocol != other.protocol
        {
            return Err("une même socket exige le même protocole".into());
        }
        if self.first > other.last || other.first > self.last {
            return Ok(());
        }
        if self.input() != other.input() {
            return Err("univers commun entre entrée et sortie".into());
        }
        if !self.input() {
            if (self.multicast || other.multicast) && self.protocol == other.protocol {
                return Err("univers déjà émis en sACN".into());
            }
            if self.peer == other.peer {
                return Err("sortie déjà dirigée vers ce pair".into());
            }
            return Ok(());
        }
        if self.source == other.source {
            return Err("source et univers déjà reçus".into());
        }
        if self.protocol == Protocol::Art
            && self.local == other.local
            && self.peer == other.peer
            && self.physical == other.physical
        {
            return Err("même port physique ArtDmx pour deux entrées".into());
        }
        Ok(())
    }
}

impl Selection {
    fn row(&self, now: Instant) -> String {
        let c = self.cfg;
        let n = c.slot + 1;
        let dir = if c.input() { "IN" } else { "OUT" };
        let proto = match c.protocol {
            Protocol::Art => "ARTNET",
            Protocol::Sacn if c.multicast => "SACNMC",
            Protocol::Sacn => "SACN",
        };
        let peer = if c.multicast && !c.input() {
            "GROUP".to_owned()
        } else {
            c.peer.to_string()
        };
        let source = match c.source {
            Some(Source::ArtNet(id)) => format!("{id}:{}", c.physical),
            Some(Source::Sacn(cid)) => hex(cid),
            None => "-".to_owned(),
        };
        let priority = if c.protocol == Protocol::Sacn && !c.input() {
            c.priority.to_string()
        } else {
            "-".into()
        };
        let read = |counter: &AtomicU64| counter.load(Ordering::Relaxed);
        let stats = &self.stats;
        let last = read(&stats.last);
        let age = if last == 0 {
            "-".to_owned()
        } else {
            now.saturating_duration_since(self.origin)
                .as_millis()
                .saturating_sub(u128::from(last - 1))
                .to_string()
        };
        let (state, fault) = if self.armed {
            match stats.fault.load(Ordering::Acquire) {
                NO_FAULT => ("ARMED", "-"),
                STALLED => ("FAULT", "STALL"),
                _ => ("FAULT", "IO"),
            }
        } else {
            ("READY", "-")
        };
        let mut row = format!(
            "{n}@{dir}@{proto}@{}/{}:{}@{}@{}@{}@{source}@{priority}@{}@{state}@{age}",
            c.local.ip(),
            c.prefix,
            c.local.port(),
            peer,
            c.first,
            c.last,
            self.generation
        );
        for counter in [
            &stats.received,
            &stats.sent,
            &stats.applied,
            &stats.refused,
            &stats.invalid,
            &stats.foreign,
            &stats.stale,
            &stats.lost,
            &stats.dropped,
            &stats.errors,
            &stats.terminated,
        ] {
            let _ = write!(row, "@{}", read(counter));
        }
        let _ = write!(row, "@{fault}");
        row
    }
}

impl Control {
    // A faulted but still authorized lane also requires an explicit OFF.
    pub(crate) fn outputs_armed(&self) -> bool {
        self.slots
            .iter()
            .flatten()
            .any(|slot| slot.armed && !slot.cfg.input())
    }

    // A reviewed ARM carries the NET revision, not the show revision.
    // Reject late confirmations for the previous physical slot layout
    // without stopping or changing the generation of any existing input.
    pub(crate) fn invalidate_output_review(&mut self) {
        if self.slots.iter().flatten().any(|slot| !slot.cfg.input()) {
            self.revision = self.revision.saturating_add(1);
        }
    }

    /// Editor-only preflight. For NET CONFIG pass all existing SOCKET
    /// pairs. For SOCKET CONFIG pass None and only the proposed SOCKET pair.
    /// The editor serializes preflight with the matching configuration write.
    pub fn check_external(
        &self,
        net_request: Option<&str>,
        pairs: &[(SocketAddrV4, SocketAddrV4)],
    ) -> Result<()> {
        let conflict = |cfg: Config| {
            pairs.iter().any(|&(local, peer)| {
                cfg.local == local
                    || cfg.peer == peer
                    || cfg.reserves_port(local)
                    || cfg.catches_loopback(peer)
                    || cfg.returns_to(local, peer)
            })
        };
        if let Some(line) = net_request {
            if line.len() > 1024 || !line.bytes().all(|b| b == b' ' || b.is_ascii_graphic()) {
                return Err("NET CONFIG ligne incorrecte ou trop longue".into());
            }
            let words = line.split_ascii_whitespace().take(13).collect::<Vec<_>>();
            let ["NET", "CONFIG", revision, args @ ..] = words.as_slice() else {
                return Err("NET CONFIG ligne incorrecte".into());
            };
            if number(revision).ok() != Some(self.revision) {
                return Err("NET CONFIG révision réseau périmée".into());
            }
            if conflict(Config::parse(args, self.cid).map_err(|e| format!("NET CONFIG {e}"))?) {
                return Err("NET CONFIG conflit avec une liaison SOCKET".into());
            }
        } else if self.slots.iter().flatten().any(|s| conflict(s.cfg)) {
            return Err("SOCKET CONFIG conflit avec une liaison NET".into());
        }
        Ok(())
    }

    /// The counts refer to a single authorization, retained after OFF. A
    /// change to the list of armed lanes can also skip a whole render pass
    /// before we know which lanes it would concern. Keep that count separate.
    fn timing(&self, tag: u64) -> String {
        let read = |counter: &AtomicU64| counter.load(Ordering::Relaxed);
        let mut out = format!(
            "NET TIMING #{tag} revision={} skipped={} outputs=",
            self.revision,
            read(&self.skipped)
        );
        let mut sep = "";
        for slot in self.slots.iter().flatten().filter(|s| !s.cfg.input()) {
            let stats = &slot.stats;
            let _ = write!(out, "{sep}{}@{}", slot.cfg.slot + 1, slot.generation);
            for counter in [
                &stats.submitted,
                &stats.taken,
                &stats.contention,
                &stats.replaced,
                &stats.blocked,
                &stats.stale,
                &stats.max_age_us,
            ] {
                let _ = write!(out, "@{}", read(counter));
            }
            sep = ",";
        }
        if sep.is_empty() {
            out.push('-');
        }
        out
    }

    fn status(&self, tag: u64) -> String {
        let now = Instant::now();
        let cid = self.cid.map_or_else(|| "-".into(), hex);
        let slots = self
            .slots
            .iter()
            .flatten()
            .map(|s| s.row(now))
            .collect::<Vec<_>>();
        let rows = if slots.is_empty() {
            "-".to_owned()
        } else {
            slots.join(",")
        };
        format!(
            "NET STATUS #{tag} revision={} cid={cid} slots={rows}",
            self.revision
        )
    }

    fn configure(&mut self, cfg: Config) -> Result<()> {
        let mut total = cfg.span();
        for current in self.slots.iter().flatten() {
            if current.cfg.slot == cfg.slot {
                if current.armed {
                    return Err("couper cette liaison avant modification".into());
                }
                continue;
            }
            cfg.compatible(current.cfg)?;
            total += current.cfg.span();
        }
        if total > UNIVERSES {
            return Err("128 univers cumulés maximum".into());
        }
        self.slots[cfg.slot] = Some(Selection {
            cfg,
            generation: 0,
            origin: Instant::now(),
            stats: Arc::new(Counts::new(cfg)),
            armed: false,
        });
        Ok(())
    }

    fn set_cid(&mut self, id: Cid) -> Result<()> {
        for record in self.slots.iter().flatten() {
            if record.cfg.protocol == Protocol::Sacn && record.armed {
                return Err("couper les liaisons sACN avant de changer le CID".into());
            }
            if record.cfg.source == Some(Source::Sacn(id)) {
                return Err("CID déjà attribué à une entrée".into());
            }
        }
        self.cid = Some(id);
        Ok(())
    }

    fn arm(&mut self, index: usize, generation: u64, options: &[&str]) -> Result<()> {
        let selection = self.slots[index].as_ref().ok_or("liaison absente")?;
        if selection.armed {
            return Err("liaison déjà armée, utiliser OFF".into());
        }
        let cfg = selection.cfg;
        let sync = options == ["ARTSYNC"];
        self.check_artsync(cfg, sync)?;
        let group = match options {
            ["SACNSYNC", address] => Some(self.sync_group(cfg, bounded(address, 1, 63999)?)?),
            _ => None,
        };
        let mut lane = Lane::configured(cfg, self.cid, Instant::now(), sync, group);
        lane.discovery = self.publisher(cfg, options == ["DISCOVERY"])?;
        let address = match options {
            ["SACNSEND", raw] => Some(bounded(raw, 1, 63999)?),
            _ => None,
        };
        lane.sender = self.prepare_send(cfg, address, lane.origin)?;
        if cfg.sacn_output() && address.is_none() {
            lane.ordinary = Some(self.sending.ordinary(self.cid, lane.origin)?);
        } else if cfg.protocol == Protocol::Art && !cfg.input() {
            lane.art = Some(self.art.prepare(cfg, lane.origin)?);
        }
        if let Some(registry) = &self.trace {
            lane.trace = registry.prepare(&lane, generation);
        }
        let lane = Arc::new(lane);
        if let Some(worker) = self.workers.get(&cfg.local) {
            if let Err(error) = worker.attach(lane.clone()) {
                // A timed-out attachment can still be in flight. Join the
                // worker and retire its socket before accepting another ARM.
                if worker.stopping() {
                    self.workers.remove(&cfg.local);
                }
                return Err(error);
            }
        } else {
            if self
                .slots
                .iter()
                .flatten()
                .any(|s| s.armed && s.cfg.local == cfg.local)
            {
                return Err("couper les liaisons en défaut de cette socket".into());
            }
            let socket = if cfg.multicast {
                (self.multi_open)(cfg).map_err(|e| format!("ouverture SACNMC impossible ({e})"))?
            } else {
                (self.open)(cfg.local)
                    .map_err(|e| format!("ouverture UDP impossible ({})", e.kind()))?
            };
            let worker = worker::Worker::start(socket, &lane)?;
            worker.attach(lane.clone())?;
            self.workers.insert(cfg.local, worker);
        }
        let selection = self.slots[index].as_mut().ok_or("liaison absente")?;
        if let Some(registry) = &self.trace {
            registry.register(&lane);
        }
        selection.armed = true;
        selection.stats = lane.stats.clone();
        selection.origin = lane.origin;
        selection.generation = generation;
        if let Some(source) = &lane.discovery {
            self.discovery = Some(source.clone());
        }
        if let Some(sender) = &lane.sender {
            self.sending.activate(sender.clone());
        } else if let Some(series) = &lane.ordinary {
            self.sending.remember(lane.origin, series.clone());
        } else if let Some(series) = &lane.art {
            self.art.activate(cfg, series, lane.origin);
        }
        let mut shared = self.shared.lock().unwrap_or_else(|p| p.into_inner());
        if let Mail::SacnSync(group) = &lane.mail {
            group.join(&lane, Instant::now());
        }
        lane.enabled.store(true, Ordering::Release);
        shared[index] = Some(lane);
        Ok(())
    }

    fn detach(&mut self, index: usize) -> Result<()> {
        let selected = self.slots[index].as_mut().ok_or("liaison absente")?;
        if !selected.armed {
            return Err("liaison déjà coupée".into());
        }
        let cfg = selected.cfg;
        let local = cfg.local;
        selected.armed = false;
        let removed = {
            let mut shared = self.shared.lock().unwrap_or_else(|p| p.into_inner());
            let lane = shared[index].take();
            if let Some(port) = &lane {
                port.enabled.store(false, Ordering::Release);
                if let Mail::SacnSync(group) = &port.mail {
                    group.leave(port);
                }
            }
            lane
        };
        drop(removed);
        let keep = self
            .slots
            .iter()
            .flatten()
            .any(|s| s.armed && s.cfg.local == local);
        if keep {
            if let Some(worker) = self.workers.get(&local) {
                if worker.detach(index).is_err() {
                    // The old socket must not survive an ambiguous handoff.
                    // Other armed slots on it visibly enter FAULT.
                    self.workers.remove(&local);
                }
            }
        } else {
            self.workers.remove(&local);
        }
        let now = Instant::now();
        self.art.retire(cfg, now);
        self.retire_send(Some(index), now);
        self.retire_discovery();
        Ok(())
    }

    /// Emergency OFF deliberately bypasses revision checks. Withdraw all
    /// generations first, then wait for termination and socket closure on
    /// the editor side. A future session has to select the endpoints again.
    pub fn off(&mut self) {
        let old = {
            let mut slots = self.shared.lock().unwrap_or_else(|p| p.into_inner());
            for lane in slots.iter().flatten() {
                lane.enabled.store(false, Ordering::Release);
            }
            std::mem::take(&mut *slots)
        };
        self.workers.clear();
        let now = Instant::now();
        for lane in old.iter().flatten() {
            self.art.retire(lane.cfg, now);
        }
        self.retire_send(None, now);
        drop(old);
        self.slots = Default::default();
        self.retire_discovery();
        self.cid = None;
        self.revision = self.revision.saturating_add(1);
    }

    pub fn command(&mut self, line: &str) -> Result<String> {
        if line.len() > 1024 || !line.bytes().all(|b| b == b' ' || b.is_ascii_graphic()) {
            return Err("NET ligne incorrecte ou trop longue".into());
        }
        let words = line.split_ascii_whitespace().take(13).collect::<Vec<_>>();
        self.execute(&words).map_err(|e| {
            let verb = match words.get(1).copied() {
                Some(
                    v @ ("STATUS" | "TIMING" | "GROUPS" | "DISCOVERY" | "ARTSYNC" | "SACNSYNC"
                    | "SACNSEND" | "CID" | "CONFIG" | "ARM" | "OFF" | "DROP"),
                ) => v,
                _ => return format!("NET {e}"),
            };
            if matches!(
                verb,
                "STATUS" | "TIMING" | "GROUPS" | "DISCOVERY" | "ARTSYNC" | "SACNSYNC" | "SACNSEND"
            ) {
                if let Some(tag) = words.get(2).and_then(|s| number(s).ok()) {
                    return format!("NET {verb} #{tag} {e}");
                }
            }
            format!("NET {verb} {e}")
        })
    }

    fn execute(&mut self, words: &[&str]) -> Result<String> {
        let (verb, rev, args) = match words {
            ["NET", "STATUS", tag] => return Ok(self.status(number(tag)?)),
            ["NET", "TIMING", tag] => return Ok(self.timing(number(tag)?)),
            ["NET", "SACNSEND", tag] => return Ok(self.send_status(number(tag)?, Instant::now())),
            ["NET", "SACNSYNC", tag] => return Ok(self.sacn_sync(number(tag)?, Instant::now())),
            ["NET", "ARTSYNC", tag] => return Ok(self.artsync(number(tag)?, Instant::now())),
            ["NET", "GROUPS", tag] => return Ok(self.groups(number(tag)?, Instant::now())),
            ["NET", "DISCOVERY", tag] => {
                return Ok(self.discovery_status(number(tag)?, Instant::now()))
            }
            ["NET", "OFF"] => {
                self.off();
                return Ok(format!("NET OFF revision={}", self.revision));
            }
            ["NET", verb, rev, args @ ..] => (*verb, number(rev)?, args),
            _ => return Err("commande réseau incorrecte".into()),
        };
        if rev != self.revision {
            return Err("révision réseau périmée".into());
        }
        let next = rev.checked_add(1).ok_or("révision réseau épuisée")?;
        let response = match (verb, args) {
            ("CID", [id]) => {
                let id = cid(id)?;
                self.set_cid(id)?;
                format!("NET CID revision={next} cid={}", hex(id))
            }
            ("CONFIG", _) => {
                let cfg = Config::parse(args, self.cid)?;
                self.configure(cfg)?;
                format!("NET CONFIG {} revision={next}", cfg.slot + 1)
            }
            ("ARM" | "OFF" | "DROP", [index])
            | ("ARM", [index, "DISCOVERY" | "ARTSYNC"])
            | ("ARM", [index, "SACNSYNC" | "SACNSEND", _]) => {
                let index = slot(index)?;
                match verb {
                    "ARM" => self.arm(index, next, &args[1..])?,
                    "OFF" => self.detach(index)?,
                    _ => {
                        let selection = self.slots[index].as_ref().ok_or("liaison absente")?;
                        if selection.armed {
                            return Err("couper cette liaison avant suppression".into());
                        }
                        self.slots[index] = None;
                    }
                }
                format!("NET {verb} {} revision={next}", index + 1)
            }
            _ => return Err("commande réseau incorrecte".into()),
        };
        self.revision = next;
        Ok(response)
    }
}

#[test]
fn fixture_edit_guard_checks_authorization_even_after_a_driver_fault() {
    // CONFIG has no I/O. Model a granted lane directly without calling ARM.
    let (mut control, _link) = super::start();
    control
        .command("NET CONFIG 0 1 OUT ARTNET 192.0.2.1/24:42000 192.0.2.2:42001 1 1 - -")
        .unwrap();
    assert!(!control.outputs_armed());
    control.slots[0].as_mut().unwrap().armed = true;
    assert!(control.outputs_armed());
    control.slots[0]
        .as_ref()
        .unwrap()
        .stats
        .fault
        .store(STALLED, Ordering::Release);
    assert!(control.outputs_armed());
    control.slots[0].as_mut().unwrap().armed = false;
    assert!(!control.outputs_armed());
    control.invalidate_output_review();
    assert_eq!(control.revision, 2);
    assert_eq!(control.slots[0].as_ref().unwrap().generation, 0);
    // The stale revision is rejected before the socket factory.
    assert!(control
        .command("NET ARM 1 1")
        .unwrap_err()
        .contains("révision réseau périmée"));
}
