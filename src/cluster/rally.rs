//! Let a cold replacement catch up without borrowing the holder's lease.
//! Only the gateway owns this link. Until the last receipt it is absent from
//! both quorum and broadcast. An explicit poll never acts as a renewal.
use super::*;
use link::Pending;

type Poll = (u8, u8, u64, u64);

#[derive(Default)]
pub(super) struct Recovery {
    candidate: Option<Candidate>,
    retired: Option<Poll>,
    issued: u64,
}

impl Recovery {
    pub(super) fn active(&self) -> bool {
        self.candidate.is_some()
    }

    pub(super) fn cancel(&mut self) {
        self.candidate = None;
        self.retired = None;
    }

    pub(super) fn retire(&mut self, status: Status) -> bool {
        if let Some(c) = &self.candidate {
            if !c.valid(status) {
                // The operator may have renewed while a candidate timed
                // out. Keep one terminal receipt for that exact poll only.
                self.retired = Some(c.identity());
                self.candidate = None;
                return true;
            }
        }
        false
    }
}

struct Candidate {
    slot: u8,
    holder: u8,
    generation: u64,
    snapshot: Snapshot,
    ticket: u64,
    deadline: Instant,
    link: Link,
    reply: Pending,
    replay: Option<replay::Cursor>,
}

impl Candidate {
    fn identity(&self) -> Poll {
        (self.slot, self.holder, self.generation, self.ticket)
    }

    fn valid(&self, status: Status) -> bool {
        status.committed == Some(self.snapshot)
            && status.pending.is_none()
            && !status.nodes[usize::from(self.slot - 1)].online
            && status
                .lease
                .is_some_and(|s| s.node == self.holder && s.generation == self.generation)
            && Instant::now() < self.deadline
    }

    fn progress(&self) -> &'static str {
        if self.replay.is_some() {
            "REPLAY"
        } else {
            "CONNECT"
        }
    }
}

impl Cluster {
    // Each response spends one ticket. A delayed poll cannot finish a
    // replacement opened after a cut, an expired attempt or a STOP/START.
    fn rally_ticket(&mut self) -> Result<u64> {
        self.recovery.issued = self
            .recovery
            .issued
            .checked_add(1)
            .ok_or("identifiants de ralliement épuisés")?;
        Ok(self.recovery.issued)
    }

    pub(super) fn rally(
        &mut self,
        id: &str,
        holder: &str,
        generation: &str,
        ticket: &str,
        revision: u64,
    ) -> Result<String> {
        let slot = node(id)?;
        let index = usize::from(slot - 1);
        let ticket = number(ticket)?;
        let (lease, snapshot) = self.authorized(holder, generation)?;
        if self.links[index].is_some() {
            return Err("nœud déjà relié".into());
        }
        let poll = (slot, lease.node, lease.generation, ticket);
        let (next, phase) = if ticket == 0 {
            if self.recovery.active() {
                return Err("ralliement déjà en cours".into());
            }
            let next = self.rally_ticket()?;
            let deadline = Instant::now() + CONNECT;
            let client = self.remote.as_ref().map(|remote| remote.client(index));
            // Incarnation zero has no voting rights. Even a child which
            // reports a successful startup must prove its empty state.
            let link = Link::spawn(0, client)
                .map_err(|e| format!("création de copie impossible ({e})"))?;
            let reply = link
                .begin(vec![fresh()].into(), deadline)
                .ok_or("connexion de la copie impossible")?;
            self.recovery.retired = None;
            self.recovery.candidate = Some(Candidate {
                slot,
                holder: lease.node,
                generation: lease.generation,
                snapshot,
                ticket: next,
                deadline,
                link,
                reply,
                replay: None,
            });
            (next, "CONNECT")
        } else if self.recovery.retired == Some(poll) {
            self.recovery.retired = None;
            (0, "FAILED")
        } else {
            if !self
                .recovery
                .candidate
                .as_ref()
                .is_some_and(|c| c.identity() == poll && c.snapshot == snapshot)
            {
                return Err("ralliement absent ou périmé".into());
            }
            let mut c = self
                .recovery
                .candidate
                .take()
                .expect("ralliement identifié");
            match c.reply.poll() {
                Some(true) if c.valid(self.status()?) => {
                    if c.replay
                        .as_ref()
                        .is_some_and(|cursor| cursor.caught_up(&self.history))
                    {
                        self.admit(c)?;
                        (0, "READY")
                    } else {
                        self.replay_candidate(&mut c)?;
                        self.hold(c)?
                    }
                }
                None if c.valid(self.status()?) => self.hold(c)?,
                // Do not relinquish a healthy pair on a failed probe.
                _ => (0, "FAILED"),
            }
        };
        let verb = format!("RALLY {slot} {ticket} {next} {phase}");
        self.describe(&verb, revision)
    }

    fn hold(&mut self, mut c: Candidate) -> Result<(u64, &'static str)> {
        let next = self.rally_ticket()?;
        c.ticket = next;
        let phase = c.progress();
        self.recovery.candidate = Some(c);
        Ok((next, phase))
    }

    fn replay_candidate(&self, c: &mut Candidate) -> Result<()> {
        // One deadline for the whole catch-up, including all tails, local
        // preparation, read-back and the poll which admits the candidate.
        if c.replay.is_none() {
            c.deadline = Instant::now() + TRANSFER;
        }
        let cursor = c.replay.get_or_insert_default();
        let (mut batch, last) =
            self.automatic
                .resume(&self.history, c.snapshot, self.clock, cursor)?;
        self.checks(c.snapshot, &mut batch, last)?;
        c.reply = c
            .link
            .begin(batch.into(), c.deadline)
            .ok_or("envoi du rattrapage impossible")?;
        Ok(())
    }

    fn admit(&mut self, mut c: Candidate) -> Result<()> {
        let index = usize::from(c.slot - 1);
        if !matches!(c.link.child.try_wait(), Ok(None))
            || !c.valid(self.status()?)
            || self.links[index].is_some()
        {
            return Err("ralliement périmé avant le vote".into());
        }
        let now = self.now();
        if !c.valid(self.quorum.status(now)?) {
            return Err("ralliement hors délai".into());
        }
        let incarnation = self.quorum.connect(c.slot, now)?;
        if let Err(reason) = self.quorum.ack(c.slot, incarnation, c.snapshot, now) {
            self.cut(c.slot)?;
            return Err(reason);
        }
        c.link.incarnation = incarnation;
        self.links[index] = Some(c.link);
        Ok(())
    }
}
