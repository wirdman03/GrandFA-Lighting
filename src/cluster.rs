//! Controlled three-process rehearsal. Workers receive only canonical snapshots
//! and timed playback instructions. Only this gateway can return a voted frame.
//! None of these commands authorizes network output or changes the live desk.
mod endpoints;
mod epoch;
mod link;
mod rally;
mod rate;
mod replay;
mod showcheck;
pub(crate) use endpoints::Remote;
use lanterne::{
    engine::Engine,
    journal_node,
    quorum::{Lease, Quorum, Snapshot, Status},
    session::{Journal, Session},
};
use link::{Exchange, Link};
use std::{
    fmt::Write,
    sync::Arc,
    time::{Duration, Instant},
};
type Result<T> = std::result::Result<T, String>;
const TRANSFER: Duration = Duration::from_secs(2);
const CONNECT: Duration = Duration::from_secs(6);
const PROBE: Duration = Duration::from_millis(40);
const LOG_LIMIT: usize = 64 * 1024 * 1024;
const ENTRY_COST: usize = 256;
fn fresh() -> Exchange {
    Exchange::exact(
        "STATUS".into(),
        "OK STATUS committed=- pending=- clock_ms=0".into(),
    )
}
fn require_empty_replicas(confirmed: &[(u8, u64)]) -> Result<()> {
    // Only report local slot numbers. Neither a failed receipt nor a silent
    // link tells us which part of the remote start (if any) succeeded.
    let missing: Vec<_> = (1u8..=3)
        .filter(|slot| !confirmed.iter().any(|(id, _)| id == slot))
        .map(|slot| slot.to_string())
        .collect();
    if missing.is_empty() {
        return Ok(());
    }
    let label = if missing.len() == 1 {
        "nœud"
    } else {
        "nœuds"
    };
    Err(format!(
        "trois nœuds TLS vides et authentifiés requis avant la copie. Sans confirmation dans les {} s — {label} {}.",
        CONNECT.as_secs(), missing.join(", ")
    ))
}
fn node(s: &str) -> Result<u8> {
    s.parse::<u8>()
        .ok()
        .filter(|n| (1..=3).contains(n))
        .ok_or("nœud attendu de 1 à 3".into())
}
fn number(s: &str) -> Result<u64> {
    s.parse()
        .map_err(|_| "entier positif ou nul attendu".into())
}
fn label(n: Option<u64>) -> String {
    n.map_or("-".into(), |n| n.to_string())
}
fn key(s: Snapshot) -> String {
    format!("{} {}", s.revision, s.id)
}

#[derive(Default)]
struct Votes {
    accepted: Vec<(u8, u64)>,
    rejected: [Option<link::Refusal>; 3],
    retire_time: Duration,
}

pub struct Cluster {
    since: Instant,
    quorum: Quorum,
    links: [Option<Link>; 3],
    recovery: rally::Recovery,
    remote: Option<Remote>,
    reference: Option<Box<Engine>>,
    source: Option<u64>,
    clock: u64,
    history: Vec<Exchange>,
    automatic: replay::Automatic,
    recent: journal_node::orders::Orders,
    used: usize,
    review: rate::Review,
}
impl Default for Cluster {
    fn default() -> Self {
        Self {
            since: Instant::now(),
            quorum: Quorum::default(),
            links: Default::default(),
            recovery: Default::default(),
            remote: None,
            reference: None,
            source: None,
            clock: 0,
            history: vec![],
            automatic: replay::Automatic::default(),
            recent: Default::default(),
            used: 0,
            review: rate::Review::default(),
        }
    }
}
impl Cluster {
    pub(crate) fn configure(&mut self, remote: Option<Remote>) {
        // Startup only. A process restart must not reissue a TLS lease from
        // the same CLI arguments. STOP/START preserves the election counter.
        if let Some(config) = &remote {
            self.quorum = Quorum::recover(config.epoch.initial(), None, None);
        }
        self.remote = remote;
    }
    pub(crate) fn disconnect_remote(&mut self) {
        if self.remote.is_some() {
            let _ = self.stop();
        } else {
            // Withdraw operator authority before a best-effort local RELEASE.
            self.disarm();
        }
    }
    fn now(&self) -> u64 {
        self.since.elapsed().as_millis() as u64
    }
    fn status(&mut self) -> Result<Status> {
        for id in 1..=3 {
            if self.links[id - 1]
                .as_mut()
                .is_some_and(|l| !matches!(l.child.try_wait(), Ok(None)))
            {
                self.cut(id as u8)?;
            }
        }
        let status = self.quorum.status(self.now())?;
        if self.recovery.retire(status) {
            // Reaping a stopped child may take time. Never report the lease
            // measured before it was removed.
            return self.quorum.status(self.now());
        }
        Ok(status)
    }
    pub fn disarm(&mut self) {
        self.recovery.cancel();
        self.review.clear();
        if self.source.is_some() {
            if let Ok(Some(lease)) = self.quorum.status(self.now()).map(|s| s.lease) {
                let _ = self.quorum.resign(lease.node, lease.generation, self.now());
            }
        }
    }
    pub fn stop(&mut self) -> Result<()> {
        let mut s = self.quorum.status(self.now())?;
        // Starting a fresh rehearsal never recycles a previously issued token.
        s.committed = None;
        self.quorum = Quorum::restart(s);
        self.recovery.cancel();
        self.links = Default::default();
        self.source = None;
        self.reference = None;
        self.clock = 0;
        self.history.clear();
        self.automatic = replay::Automatic::default();
        self.recent = Default::default();
        self.review.clear();
        self.used = 0;
        Ok(())
    }
    fn cut(&mut self, id: u8) -> Result<()> {
        self.recovery.cancel();
        self.quorum.disconnect(id, self.now())?;
        self.links[usize::from(id - 1)] = None;
        Ok(())
    }
    fn join(&mut self, id: u8) -> Result<()> {
        if self.recovery.active() {
            return Err("ralliement déjà en cours".into());
        }
        let i = usize::from(id - 1);
        if self.links[i].is_some() {
            return Err("nœud déjà relié".into());
        }
        let inc = self.quorum.connect(id, self.now())?;
        let client = self.remote.as_ref().map(|remote| remote.client(i));
        let link = match Link::spawn(inc, client) {
            Ok(l) => l,
            Err(e) => {
                self.cut(id)?;
                return Err(format!("création de copie impossible ({e})"));
            }
        };
        if let Some(snapshot) = self.quorum.status(self.now())?.committed {
            // A cold journal alone cannot reproduce an interrupted fade. Replay
            // every accepted edit and timed instruction in the original order.
            if self.remote.is_some() && !link.send(vec![fresh()].into(), CONNECT) {
                self.cut(id)?;
                return Err("identité ou état initial du nœud non confirmé".into());
            }
            // EXEC receipts only echo the publication and timestamp. A held
            // fade could even reproduce all the same bytes at the wrong rate.
            // Require every active clock before allowing a vote. Reuse the
            // single transfer deadline, never a separate timeout per voice.
            let deadline = Instant::now() + TRANSFER;
            let (mut batch, final_page) =
                match self.automatic.prepare(&self.history, snapshot, self.clock) {
                    Ok(checks) => checks,
                    Err(reason) => {
                        self.cut(id)?;
                        return Err(format!("rattrapage incomplet, copie retirée. {reason}"));
                    }
                };
            let playing = match self.checks(snapshot, &mut batch, final_page) {
                Ok(count) => count,
                Err(reason) => {
                    self.cut(id)?;
                    return Err(format!("rattrapage incomplet, copie retirée. {reason}"));
                }
            };
            let batch = batch.into();
            let remaining = deadline.saturating_duration_since(Instant::now());
            let confirmed = !remaining.is_zero() && link.send(batch, remaining);
            // A receipt may already be queued when the waiting thread is
            // scheduled again. Never admit a late candidate on that basis.
            if !confirmed || Instant::now() >= deadline {
                self.cut(id)?;
                let extensions = if playing > journal_node::RATE_PAGE_MAX {
                    "PLAYMARK 1 et RATEPAGE 1"
                } else {
                    "PLAYMARK 1"
                };
                return Err(format!("rattrapage incomplet, copie retirée. Vérifier les lectures, le délai et la compatibilité EXECGROUP 1, ORDERPAGE 1, AUTOPAGE 1, SHOWCHECK 1, {extensions} des moteurs et relais"));
            }
            if let Err(e) = self.quorum.ack(id, inc, snapshot, self.now()) {
                self.cut(id)?;
                return Err(e);
            }
        }
        self.links[i] = Some(link);
        Ok(())
    }
    fn broadcast(&mut self, messages: Vec<Exchange>, timeout: Duration) -> Result<Vec<(u8, u64)>> {
        Ok(self.vote(messages, timeout)?.accepted)
    }

    fn vote(&mut self, messages: Vec<Exchange>, timeout: Duration) -> Result<Votes> {
        let batch: Arc<[Exchange]> = messages.into();
        let mut votes = Votes::default();
        // A stopped peer should not spend the other peers' deadlines.
        // Issue one ordered batch to every link before awaiting any reply.
        let end = Instant::now() + timeout;
        let pending = self
            .links
            .iter()
            .enumerate()
            .filter_map(|(i, slot)| {
                let l = slot.as_ref()?;
                Some((i as u8 + 1, l.incarnation, l.begin(batch.clone(), end)))
            })
            .collect::<Vec<_>>();
        for (id, inc, reply) in pending {
            let verdict = reply
                .ok_or(link::Refusal::NotQueued)
                .and_then(link::Pending::outcome);
            match verdict {
                Ok(_) => votes.accepted.push((id, inc)),
                Err(reason) => {
                    votes.rejected[usize::from(id - 1)] = Some(reason);
                    let before = Instant::now();
                    self.cut(id)?;
                    votes.retire_time += before.elapsed();
                }
            }
        }
        Ok(votes)
    }
    fn capacity(&self, size: usize) -> Result<()> {
        if self.used.saturating_add(size) > LOG_LIMIT {
            return Err("historique de répétition plein, arrêter avant de repartir".into());
        }
        Ok(())
    }
    fn publish(&mut self, journal: &Journal, rev: u64) -> Result<()> {
        let status = self.status()?;
        if status.nodes.iter().filter(|n| n.online).count() < 2 {
            return Err("majorité indisponible".into());
        }
        if self.source == Some(rev) {
            return Ok(());
        }
        let text = journal.encode();
        if text.len() > 32 * 1024 * 1024 {
            return Err("copie limitée à 32 Mio".into());
        }
        let size = text.len() + 2 * ENTRY_COST;
        self.capacity(size)?;
        let mut next = Box::new(Session::decode(&text)?.engine);
        let snapshot = Snapshot {
            revision: match status.committed {
                Some(prev) => prev.revision.checked_add(1).ok_or("révisions épuisées")?,
                None => 1,
            },
            id: status
                .highest_id
                .unwrap_or(0)
                .checked_add(1)
                .ok_or("identifiants épuisés")?,
        };
        self.quorum.propose(snapshot, self.now())?;
        let prepare = Exchange::snapshot(format!("PREPARE {}", key(snapshot)), text.into());
        let mut ready = self.broadcast(vec![prepare.clone()], TRANSFER)?;
        if ready.len() < 2 {
            self.quorum.cancel(snapshot, self.now())?;
            self.broadcast(
                vec![Exchange::receipt(format!("ABORT {}", key(snapshot)))],
                TRANSFER,
            )?;
            return Err("publication sans majorité, proposition annulée".into());
        }
        if let Some(lease) = status.lease {
            ready.sort_by_key(|v| v.0 != lease.node);
        }
        for &(node, inc) in ready.iter().take(2) {
            self.quorum.ack(node, inc, snapshot, self.now())?;
        }
        // The majority is irrevocable. An interrupted COMMIT retires the
        // affected link instead of rolling back the accepted publication.
        let commit = Exchange::receipt(format!("COMMIT {}", key(snapshot)));
        let confirmed = self.broadcast(vec![commit.clone()], TRANSFER)?;
        for &(node, inc) in &confirmed {
            self.quorum.ack(node, inc, snapshot, self.now())?;
        }
        if let Some(previous) = &mut self.reference {
            next.inherit_live(previous, self.clock);
        }
        self.reference = Some(next);
        self.source = Some(rev);
        self.review.clear();
        self.history.extend([prepare, commit]);
        self.used += size;
        Ok(())
    }
    fn start(&mut self, journal: &Journal, rev: u64) -> Result<()> {
        if self.source.is_some() {
            return Err("répétition déjà démarrée".into());
        }
        let result = (|| {
            for id in 1..=3 {
                self.join(id)?;
            }
            if self.remote.is_some() {
                require_empty_replicas(&self.broadcast(vec![fresh()], CONNECT)?)?;
            }
            self.publish(journal, rev)
        })();
        if result.is_err() {
            self.stop()?
        }
        result
    }
    fn authorized(&mut self, owner: &str, generation: &str) -> Result<(Lease, Snapshot)> {
        let id = node(owner)?;
        let g = number(generation)?;
        let s = self.status()?;
        let lease = s
            .lease
            .filter(|l| l.node == id && l.generation == g)
            .ok_or("bail expiré ou génération périmée")?;
        let snap = s.committed.ok_or("copie absente")?;
        Ok((lease, snap))
    }
    fn execute(&mut self, owner: &str, generation: &str, args: &[&str]) -> Result<()> {
        let (lease, snap) = self.authorized(owner, generation)?;
        if !journal_node::volatile(args) {
            return Err("ordre de lecture de répétition invalide".into());
        }
        let adjusting = matches!(args[0], "RATESEQ" | "HOLDSEQ");
        let cmd = if adjusting {
            self.clock_order(args, lease, snap, self.now())?
        } else {
            args.join(" ")
        };
        let request = self.record_order(lease, snap, &cmd, self.now())?;
        let confirmation = self
            .broadcast(self.delivery(snap, request, None), PROBE)
            .and_then(|passed| rate::confirmations(self.status()?, lease, snap, None, &passed));
        if confirmation.is_err() {
            self.disarm();
            return Err("lecture consignée, bail perdu pendant la confirmation".into());
        }
        Ok(())
    }

    // The local reference makes the decision once. Before it, an error must
    // spend neither time nor history. After it, failures can only fence the
    // lease. Rejoining copies need the original order even in that case.
    fn record_order(
        &mut self,
        lease: Lease,
        snap: Snapshot,
        cmd: &str,
        now: u64,
    ) -> Result<Exchange> {
        let size = ENTRY_COST + cmd.len();
        self.capacity(size)?;
        let status = self.quorum.status(now)?;
        if status.lease != Some(lease) || status.committed != Some(snap) {
            return Err("bail expiré avant lecture".into());
        }
        let engine = self.reference.as_mut().ok_or("répétition inactive")?;
        let outcome = journal_node::orders::execute(engine, cmd, now)?;
        self.review.consume(cmd);
        let request = Exchange::accepted(snap, now, Some(cmd), outcome);
        self.clock = now;
        self.used += size;
        self.remember(&request);
        Ok(request)
    }

    fn frame(
        &mut self,
        owner: &str,
        generation: &str,
        serial: &str,
        universe: &str,
    ) -> Result<String> {
        let (lease, snap) = self.authorized(owner, generation)?;
        let serial = number(serial)?;
        if self
            .quorum
            .status(self.now())?
            .last_serial
            .is_some_and(|s| serial <= s)
        {
            return Err("numéro de lot déjà utilisé".into());
        }
        let u = universe.parse::<u16>().map_err(|_| "univers incorrect")?;
        self.capacity(ENTRY_COST)?;
        let now = self.now();
        let engine = self.reference.as_mut().ok_or("répétition inactive")?;
        if !engine.has_universe(u) {
            return Err("univers absent".into());
        }
        let outcome = self.automatic.tick(engine, now);
        let frames = engine.frames(now);
        let mut hex = String::with_capacity(1024);
        for byte in &frames[&u] {
            write!(hex, "{byte:02X}").unwrap()
        }
        let tick = Exchange::accepted(snap, now, None, outcome);
        let probe = format!("FRAME {} {now} {u}", key(snap));
        let check = Exchange::exact(probe.clone(), format!("OK {probe} {hex}"));
        self.remember(&tick);
        self.used += ENTRY_COST;
        self.clock = now;
        self.broadcast(self.delivery(snap, tick, Some(check)), PROBE)?;
        // Every remaining node (including the holder) has returned precisely
        // the same 512 bytes. Re-evaluate authority immediately before release.
        let status = self.status()?;
        self.quorum
            .frame(lease.node, lease.generation, snap, serial, now, self.now())?;
        Ok(format!("CLUSTER FRAME node={} generation={} serial={serial} commit={} time_ms={now} universe={u} copies={} {hex}",
            lease.node, lease.generation, snap.revision,status.ready()))
    }
    fn describe(&mut self, action: &str, rev: u64) -> Result<String> {
        let status = self.status()?;
        let peers = self
            .links
            .iter()
            .map(|l| l.as_ref().map_or("-".into(), |p| p.child.id().to_string()))
            .collect::<Vec<_>>()
            .join(",");
        let owner = label(status.lease.map(|l| u64::from(l.node)));
        let left = status
            .lease
            .map_or(0, |l| l.expires_ms.saturating_sub(status.clock_ms));
        let transport = self
            .remote
            .as_ref()
            .map_or_else(String::new, |s| format!(" transport=TLS group={}", s.group));
        Ok(format!("CLUSTER {action} active={} primary={rev} source={} current={} commit={} ready={} peers={peers} owner={owner} generation={} remaining_ms={left} serial={} history={} bytes={} output=INTERNAL{transport}",
            self.source.is_some(),label(self.source),self.source==Some(rev),label(status.committed.map(|s|s.revision)),status.ready(),status.generation,
            label(status.last_serial),self.history.len(),self.used))
    }
    pub fn command(&mut self, line: &str, journal: &Journal, revision: u64) -> Result<String> {
        let words: Vec<_> = line.split_whitespace().skip(1).collect();
        if words.first() == Some(&"RATEVIEW") {
            return self.rate_view(&words, revision);
        }
        let status = self.status()?;
        match words.as_slice() {
            ["START"] if self.remote.is_none() => self.start(journal, revision)?,
            ["START", "TLS", group] if self.remote.as_ref().is_some_and(|r| r.group == *group) => {
                self.start(journal, revision)?
            }
            ["START", ..] => return Err("mode ou groupe de répétition non confirmé".into()),
            ["STOP"] => self.stop()?,
            ["STATUS"] => (),
            _ if self.source.is_none() => return Err("répétition non démarrée".into()),
            ["CUT", id] => self.cut(node(id)?)?,
            ["JOIN", id] => self.join(node(id)?)?,
            ["SYNC"] => self.publish(journal, revision)?,
            ["RESIGN", id, g] => self.quorum.resign(node(id)?, number(g)?, self.now())?,
            _ if self.source != Some(revision) => {
                return Err("spectacle modifié, synchroniser les copies".into())
            }
            ["RALLY", id, holder, g, ticket] => return self.rally(id, holder, g, ticket, revision),
            ["ELECT", id] => self.elect(node(id)?, status)?,
            ["RENEW", id, g] => {
                self.quorum.renew(node(id)?, number(g)?, self.now())?;
            }
            ["EXEC", id, g, args @ ..] => self.execute(id, g, args)?,
            ["FRAME", id, g, serial, universe] => return self.frame(id, g, serial, universe),
            _ => return Err("action de répétition inconnue".into()),
        }
        self.describe(words[0], revision)
    }
}

#[cfg(test)]
mod startup_tests {
    use super::*;

    #[test]
    fn identify_missing_slots_without_exposing_incarnations_or_paths() {
        let replies = [(3, 1843), (2, 106), (1, 1897)];
        for (set, label) in [
            (0b000, "nœuds 1, 2, 3"),
            (0b001, "nœuds 2, 3"),
            (0b010, "nœuds 1, 3"),
            (0b011, "nœud 3"),
            (0b100, "nœuds 1, 2"),
            (0b101, "nœud 2"),
            (0b110, "nœud 1"),
        ] {
            let confirmed: Vec<_> = replies
                .iter()
                .copied()
                .filter(|(id, _)| set & (1 << (id - 1)) != 0)
                .collect();
            assert_eq!(require_empty_replicas(&confirmed),
                Err(format!("trois nœuds TLS vides et authentifiés requis avant la copie. Sans confirmation dans les 6 s — {label}.")));
        }
        assert_eq!(require_empty_replicas(&replies), Ok(()));
        assert!(require_empty_replicas(&[replies[0]; 3]).is_err());
    }
}
