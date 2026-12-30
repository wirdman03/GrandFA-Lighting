//! Three passive journal copies behind ONE local output gateway.
//!
//! The gateway serializes these calls, supplies monotonic milliseconds and
//! compares the actual journal bytes before acknowledging a snapshot. Neither
//! a lease nor a Status value lets a worker bypass the gateway's frame check.

type Result<T> = std::result::Result<T, String>;

pub const LEASE_MS: u64 = 500;
pub const MAX_FRAME_AGE_MS: u64 = 100;
const MAJORITY: usize = 2;

/// A revision numbers committed edits. The gateway assigns a separate, always
/// increasing identifier to each publication attempt, including cancelled ones.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Snapshot {
    pub revision: u64,
    pub id: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Lease {
    pub node: u8,
    pub generation: u64,
    pub expires_ms: u64,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Node {
    pub incarnation: u64,
    pub online: bool,
    pub applied: Option<Snapshot>,
    /// Acknowledgement of the one pending snapshot, held alongside applied.
    pub voted: bool,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Status {
    /// Index 0 corresponds to node 1.
    pub nodes: [Node; 3],
    pub committed: Option<Snapshot>,
    pub pending: Option<Snapshot>,
    pub highest_id: Option<u64>,
    pub generation: u64,
    pub lease: Option<Lease>,
    pub last_serial: Option<u64>,
    pub last_frame_ms: Option<u64>,
    pub clock_ms: u64,
}

fn index(node: u8) -> Result<usize> {
    match node {
        1..=3 => Ok(usize::from(node - 1)),
        _ => Err("nœud attendu de 1 à 3".into()),
    }
}

impl Status {
    fn current(&self, node: &Node) -> bool {
        self.committed.is_some() && node.online && node.applied == self.committed
    }

    pub fn ready(&self) -> usize {
        self.nodes.iter().filter(|n| self.current(n)).count()
    }

    pub fn votes(&self) -> usize {
        self.nodes.iter().filter(|n| n.online && n.voted).count()
    }

    /// Eligibility at the instant of this observation. Only elect grants a lease.
    pub fn eligible(&self, node: u8) -> bool {
        index(node).is_ok_and(|i| self.current(&self.nodes[i])) && self.ready() >= MAJORITY
    }
}

/// Owned exclusively by the gateway. The three workers have no output path.
#[derive(Default)]
pub struct Quorum {
    state: Status,
    // Reject batches prepared before the current generation or revision.
    output_since: u64,
}

impl Quorum {
    /// Bootstrap from a trusted committed checkpoint with fresh IPC channels.
    /// Use restart when prior proposal or connection counters exist.
    pub fn recover(generation: u64, committed: Option<Snapshot>, last_serial: Option<u64>) -> Self {
        Self {
            state: Status {
                committed,
                highest_id: committed.map(|s| s.id),
                generation,
                last_serial,
                ..Status::default()
            },
            output_since: 0,
        }
    }

    /// Preserve the gateway's high-water marks, never its authority or votes.
    /// Call with the latest trusted status on the same clock timebase.
    pub fn restart(previous: Status) -> Self {
        let mut gateway = Self::recover(
            previous.generation,
            previous.committed,
            previous.last_serial,
        );
        gateway.state.highest_id = previous.highest_id;
        gateway.state.clock_ms = previous.clock_ms;
        gateway.state.last_frame_ms = previous.last_frame_ms;
        for (node, old) in gateway.state.nodes.iter_mut().zip(previous.nodes) {
            node.incarnation = old.incarnation;
        }
        gateway
    }

    fn fence(&mut self) {
        if self.state.lease.is_some_and(|lease| {
            self.state.clock_ms >= lease.expires_ms || !self.state.eligible(lease.node)
        }) {
            self.state.lease = None;
        }
    }

    // Account for time even on a rejected request. In particular observing an
    // expiry can never be undone by submitting a smaller timestamp afterwards.
    fn advance(&mut self, now: u64) -> Result<()> {
        if now < self.state.clock_ms {
            self.state.lease = None;
            return Err("horloge de passerelle régressive, bail retiré".into());
        }
        self.state.clock_ms = now;
        self.fence();
        Ok(())
    }

    pub fn status(&mut self, now: u64) -> Result<Status> {
        self.advance(now)?;
        Ok(self.state)
    }

    /// A new connection always needs a fresh verification, even for a known
    /// process ID. Replies must carry the incarnation issued by this call.
    pub fn connect(&mut self, node: u8, now: u64) -> Result<u64> {
        self.disconnect(node, now)?;
        let peer = &mut self.state.nodes[index(node)?];
        peer.incarnation = peer
            .incarnation
            .checked_add(1)
            .ok_or("incarnations épuisées")?;
        peer.online = true;
        Ok(peer.incarnation)
    }

    pub fn disconnect(&mut self, node: u8, now: u64) -> Result<()> {
        self.advance(now)?;
        let peer = &mut self.state.nodes[index(node)?];
        peer.online = false;
        peer.applied = None;
        peer.voted = false;
        self.fence();
        Ok(())
    }

    /// The first publication may start at an existing show revision. Every
    /// subsequent one must be the exact successor of the committed revision.
    pub fn propose(&mut self, snapshot: Snapshot, now: u64) -> Result<()> {
        self.advance(now)?;
        if let Some(pending) = self.state.pending {
            return if pending == snapshot {
                Ok(()) // retry without losing a vote
            } else {
                Err("une autre publication est en attente".into())
            };
        }
        if self
            .state
            .committed
            .is_some_and(|s| s.revision.checked_add(1) != Some(snapshot.revision))
        {
            return Err("révision non contiguë".into());
        }
        if self.state.highest_id.is_some_and(|id| snapshot.id <= id) {
            return Err("identifiant d'instantané périmé ou réutilisé".into());
        }
        self.state.pending = Some(snapshot);
        self.state.highest_id = Some(snapshot.id);
        Ok(())
    }

    pub fn cancel(&mut self, snapshot: Snapshot, now: u64) -> Result<()> {
        self.advance(now)?;
        if self.state.pending != Some(snapshot) {
            return Err("publication à annuler absente ou différente".into());
        }
        self.state.pending = None;
        for peer in &mut self.state.nodes {
            peer.voted = false;
        }
        Ok(())
    }

    /// An exact committed snapshot can catch up a lagging peer in one transfer.
    /// A prepared successor can only be acknowledged by an up-to-date peer.
    /// Returns true exactly once, when the second distinct vote commits it.
    pub fn ack(
        &mut self,
        node: u8,
        incarnation: u64,
        snapshot: Snapshot,
        now: u64,
    ) -> Result<bool> {
        self.advance(now)?;
        let peer = &mut self.state.nodes[index(node)?];
        if !peer.online || peer.incarnation != incarnation {
            return Err("liaison absente ou incarnation périmée".into());
        }
        if self.state.committed == Some(snapshot) {
            peer.applied = Some(snapshot);
            return Ok(false);
        }
        if self.state.pending != Some(snapshot) {
            return Err("instantané non attendu ou divergent".into());
        }
        if peer.applied != self.state.committed {
            return Err("rattrapage requis avant le vote".into());
        }
        peer.voted = true;
        if self.state.votes() < MAJORITY {
            return Ok(false);
        }

        self.state.committed = Some(snapshot);
        self.state.pending = None;
        self.output_since = now;
        for peer in &mut self.state.nodes {
            if peer.voted {
                peer.applied = Some(snapshot);
                peer.voted = false;
            }
        }
        // An incumbent outside the winning pair is immediately fenced.
        self.fence();
        Ok(true)
    }

    fn holder(&self, node: u8, generation: u64) -> Result<Lease> {
        self.state
            .lease
            .filter(|l| l.node == node && l.generation == generation)
            .ok_or_else(|| "bail absent ou génération périmée".into())
    }

    pub fn elect(&mut self, node: u8, now: u64) -> Result<Lease> {
        self.advance(now)?;
        if self.state.lease.is_some() {
            return Err("un bail est déjà actif".into());
        }
        if !self.state.eligible(node) {
            return Err("candidat en retrait ou majorité absente".into());
        }
        let lease = Lease {
            node,
            generation: self
                .state
                .generation
                .checked_add(1)
                .ok_or("générations épuisées")?,
            expires_ms: now.checked_add(LEASE_MS).ok_or("échéance hors plage")?,
        };
        self.state.generation = lease.generation;
        self.state.lease = Some(lease);
        self.output_since = now;
        Ok(lease)
    }

    pub fn renew(&mut self, node: u8, generation: u64, now: u64) -> Result<Lease> {
        self.advance(now)?;
        let mut lease = self.holder(node, generation)?;
        lease.expires_ms = now.checked_add(LEASE_MS).ok_or("échéance hors plage")?;
        self.state.lease = Some(lease);
        Ok(lease)
    }

    pub fn resign(&mut self, node: u8, generation: u64, now: u64) -> Result<()> {
        self.advance(now)?;
        self.holder(node, generation)?;
        self.state.lease = None;
        Ok(())
    }

    /// Check and consume one output slot immediately before forwarding the
    /// complete batch of universes. A failed send must not replay this serial.
    pub fn frame(
        &mut self,
        node: u8,
        generation: u64,
        snapshot: Snapshot,
        serial: u64,
        created_ms: u64,
        now: u64,
    ) -> Result<()> {
        self.advance(now)?;
        self.holder(node, generation)?;
        if self.state.committed != Some(snapshot) {
            return Err("révision ou instantané de sortie périmé".into());
        }
        if created_ms < self.output_since
            || created_ms > now
            || now - created_ms >= MAX_FRAME_AGE_MS
            || self
                .state
                .last_frame_ms
                .is_some_and(|last| created_ms < last)
        {
            return Err("trame hors fenêtre temporelle".into());
        }
        if self.state.last_serial.is_some_and(|last| serial <= last) {
            return Err("trame dupliquée ou hors ordre".into());
        }
        self.state.last_serial = Some(serial);
        self.state.last_frame_ms = Some(created_ms);
        Ok(())
    }
}
