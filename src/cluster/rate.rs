//! Read and guard one sequence in the rehearsal. Neither a local desk token
//! nor a client-supplied launch number reaches a replica.
use super::*;
use lanterne::{
    engine::{CueNumber, SequenceClock},
    quorum::MAX_FRAME_AGE_MS,
};

fn decimal(word: &str) -> Option<u64> {
    (word.len() <= 20 && word.bytes().all(|b| b.is_ascii_digit())).then(|| word.parse().ok())?
}

fn sequence(word: &str) -> Result<u16> {
    decimal(word)
        .and_then(|n| u16::try_from(n).ok())
        .filter(|&n| n != 0)
        .ok_or_else(|| "séquence 1..65535 attendue".into())
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct Scope {
    owner: u8,
    election: u64,
    snapshot: Snapshot,
    sid: u16,
    cue: u32,
    order: u64,
    generation: u64,
    rate: u16,
}

impl Scope {
    fn of<N: TryInto<CueNumber>>(
        lease: Lease,
        snapshot: Snapshot,
        clock: SequenceClock<N>,
    ) -> Option<Self> {
        Some(Self {
            owner: lease.node,
            election: lease.generation,
            snapshot,
            sid: clock.sequence,
            cue: clock.cue?.try_into().ok()?.thousandths(),
            order: clock.order,
            generation: clock.generation,
            rate: clock.rate,
        })
    }
}

#[derive(Default)]
pub(super) struct Review {
    // One outstanding gesture regardless of the number of sequences. Preserve
    // the high-water mark across expiry, STOP, START and new elections.
    last: u64,
    current: Option<Scope>,
}

impl Review {
    pub(super) fn clear(&mut self) {
        self.current = None;
    }

    pub(super) fn consume(&mut self, cmd: &str) {
        let mut words = cmd.split_ascii_whitespace();
        if matches!(words.next(), Some("RATESEQ" | "HOLDSEQ"))
            && self
                .current
                .is_some_and(|s| words.next().and_then(decimal) == Some(u64::from(s.sid)))
        {
            self.clear();
        }
    }

    // Fetch the process prefix before sampling. A slow entropy source must
    // never extend the measured interval between the vote and the reply.
    fn initialize(&mut self) -> Result<()> {
        if self.last == 0 {
            self.last = epoch::Epoch::fresh()
                .map_err(|_| "identifiant de répétition indisponible")?
                .initial();
        }
        Ok(())
    }

    fn issue(&mut self, scope: Option<Scope>) -> Result<String> {
        if self.current != scope {
            self.clear();
            if let Some(scope) = scope {
                self.last = self
                    .last
                    .checked_add(1)
                    .ok_or("jetons de répétition épuisés")?;
                self.current = Some(scope);
            }
        }
        Ok(if self.current.is_some() {
            format!("R{}", self.last)
        } else {
            "-".into()
        })
    }

    fn matches(&self, scope: Scope, token: &str) -> bool {
        self.current == Some(scope) && token == format!("R{}", self.last)
    }
}

// Count current incarnations only, once each. A read certifies neither the
// next FRAME nor any previously rejected order. It consumes no frame serial.
pub(super) fn confirmations(
    status: Status,
    lease: Lease,
    snapshot: Snapshot,
    read_at: Option<u64>,
    passed: &[(u8, u64)],
) -> Result<usize> {
    if status.lease != Some(lease)
        || status.committed != Some(snapshot)
        || status.clock_ms >= lease.expires_ms
        || read_at.is_some_and(|at| {
            status
                .clock_ms
                .checked_sub(at)
                .is_none_or(|age| age >= MAX_FRAME_AGE_MS)
        })
    {
        return Err("bail expiré ou lecture périmée".into());
    }
    let mut copies = 0;
    let mut holder = false;
    for (idx, node) in status.nodes.iter().enumerate() {
        let id = idx as u8 + 1;
        if node.online && node.applied == Some(snapshot) && passed.contains(&(id, node.incarnation))
        {
            copies += 1;
            holder |= id == lease.node;
        }
    }
    if copies < 2 || !holder {
        return Err("horloge sans majorité ou sans titulaire".into());
    }
    Ok(copies)
}

// Public, bounded explanation after the decision. Never echo replica data,
// individual process details or a command. An absent receipt does not tell
// us whether an operation reached a replica.
fn refusal(votes: &Votes, lease: Lease, now: Status, at: u64) -> String {
    let reason = if now.clock_ms >= lease.expires_ms {
        "Bail expiré"
    } else if now.lease != Some(lease) {
        "Bail retiré"
    } else if now
        .clock_ms
        .checked_sub(at)
        .is_none_or(|age| age >= MAX_FRAME_AGE_MS)
    {
        "Lecture périmée"
    } else {
        "Accord insuffisant"
    };
    let age = now.clock_ms.saturating_sub(at);
    let mut text = format!("{reason}, relevé {age} ms");
    for (slot, refusal) in votes.rejected.iter().enumerate() {
        if let Some(cause) = refusal {
            let _ = write!(text, ", nœud {} {}", slot + 1, cause.label());
        }
    }
    if votes.retire_time.as_millis() > 0 {
        let _ = write!(text, ", retrait {} ms", votes.retire_time.as_millis());
    }
    text
}

fn probe(snapshot: Snapshot, at: u64, clock: &SequenceClock<CueNumber>) -> Exchange {
    let line = format!("RATEVIEW {} {at} {}", key(snapshot), clock.sequence);
    let expected = format!("OK {line} {}", journal_node::rate_fields(clock));
    Exchange::exact(line, expected)
}

// Inspect at the replay cursor, never at the wall time a link happened
// to reconnect. No TICK, new review, or renewal is implied by these reads.
fn playing_sequences(engine: &Engine, active: usize) -> impl Iterator<Item = u16> + '_ {
    (1..=u16::MAX)
        .filter(move |&sid| engine.playing(sid))
        .take(active)
}

// Keep the integer compatibility projection covered by the original tests.
#[cfg(test)]
fn playing(engine: &Engine, at: u64, active: usize) -> impl Iterator<Item = SequenceClock> + '_ {
    playing_sequences(engine, active).map(move |sid| engine.sequence_clock(sid, at))
}

pub(super) fn rejoin_probes(
    engine: &Engine,
    snapshot: Snapshot,
    at: u64,
    active: usize,
) -> impl Iterator<Item = Exchange> + '_ {
    let mut clocks =
        playing_sequences(engine, active).map(move |sid| engine.sequence_clock_exact(sid, at));
    std::iter::from_fn(move || {
        let first = clocks.next()?;
        if active <= journal_node::RATE_PAGE_MAX {
            return Some(probe(snapshot, at, &first));
        }
        // Preserve the original order all the way through the final short
        // page. Compare each complete row rather than a digest or summary.
        let mut line = format!("RATEPAGE 1 {} {at}", key(snapshot));
        let mut expected = format!("OK {line}");
        for clock in
            std::iter::once(first).chain(clocks.by_ref().take(journal_node::RATE_PAGE_MAX - 1))
        {
            write!(line, " {}", clock.sequence).unwrap();
            journal_node::append_rate_row(&mut expected, &clock);
        }
        Some(Exchange::exact(line, expected))
    })
}

impl Cluster {
    pub(super) fn rate_view(&mut self, words: &[&str], revision: u64) -> Result<String> {
        let tag = words
            .get(4)
            .and_then(|s| decimal(s))
            .ok_or("RATEVIEW #0 identifiant de requête invalide")?;
        self.read_clock(words, revision, tag)
            .map_err(|e| format!("RATEVIEW #{tag} {e}"))
    }

    fn read_clock(&mut self, words: &[&str], revision: u64, tag: u64) -> Result<String> {
        let (words, extended) = match words {
            [head @ .., "CUES3"] => (head, true),
            _ => (words, false),
        };
        let ["RATEVIEW", owner, generation, sid, _] = words else {
            return Err("titulaire, génération, séquence et requête attendus".into());
        };
        if self.source != Some(revision) {
            return Err("répétition inactive ou spectacle modifié".into());
        }
        let sid = sequence(sid)?;
        if decimal(owner).is_none() || decimal(generation).is_none() {
            return Err("titulaire ou génération invalide".into());
        }
        let (lease, snapshot) = self.authorized(owner, generation)?;
        self.review.initialize()?;
        let at = self.now();
        if at >= lease.expires_ms {
            return Err("bail expiré avant relevé".into());
        }
        let clock = self
            .reference
            .as_ref()
            .ok_or("copie absente")?
            .sequence_clock_exact(sid, at);
        if !extended && clock.cue.is_some_and(|n| n.integer().is_none()) {
            return Err("cue décimale, relire avec CUES3".into());
        }
        let votes = self.vote(vec![probe(snapshot, at, &clock)], PROBE)?;
        let now = self.status()?;
        let copies = confirmations(now, lease, snapshot, Some(at), &votes.accepted)
            .map_err(|_| refusal(&votes, lease, now, at))?;
        let token = self.review.issue(Scope::of(lease, snapshot, clock))?;
        Ok(format!(
            "CLUSTER RATEVIEW #{tag} owner={} generation={} commit={} time_ms={at} copies={copies} {} output=INTERNAL",
            lease.node, lease.generation, snapshot.revision, clock.rate_view(&token)
        ))
    }

    // Keep the historical unguarded HOLDSEQ syntax for the CLI. Even for
    // this form, replay the exact launch and clock generation we targeted.
    pub(super) fn clock_order(
        &self,
        args: &[&str],
        lease: Lease,
        snapshot: Snapshot,
        now: u64,
    ) -> Result<String> {
        let (verb, sid, value, token) = match args {
            ["HOLDSEQ", sid, value @ ("ON" | "OFF")] => ("HOLDSEQ", sid, value, None),
            ["HOLDSEQ", sid, value @ ("ON" | "OFF"), token] => {
                ("HOLDSEQ", sid, value, Some(*token))
            }
            ["RATESEQ", sid, rate, token] => {
                if !decimal(rate).is_some_and(|r| (1..=400).contains(&r)) {
                    return Err("vitesse 1..400 attendue".into());
                }
                ("RATESEQ", sid, rate, Some(*token))
            }
            _ => return Err("ordre d’horloge invalide".into()),
        };
        let sid = sequence(sid)?;
        let clock = self
            .reference
            .as_ref()
            .ok_or("copie absente")?
            .sequence_clock_exact(sid, now);
        let scope = Scope::of(lease, snapshot, clock).ok_or("aucune cue en répétition")?;
        if token.is_some_and(|t| !self.review.matches(scope, t)) {
            return Err("lecture modifiée, relire CLUSTER RATEVIEW".into());
        }
        Ok(format!(
            "{verb} {sid} {value} {}:{}",
            scope.order, scope.generation
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use lanterne::session::Session;

    fn fixture() -> (Cluster, Lease, Snapshot) {
        let mut show = Session::default();
        for order in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "SET DIM 60000",
            "STORE 1 100",
            "FOLLOW 1 20",
            "STORE 2 0",
            "STORE 2:1 0",
            "CLEAR",
            "GO 1",
        ] {
            show.execute(order, 0).unwrap();
        }
        let snap = Snapshot { revision: 3, id: 9 };
        let mut quorum = Quorum::recover(16, Some(snap), None);
        for id in 1..=3 {
            let channel = quorum.connect(id, 0).unwrap();
            quorum.ack(id, channel, snap, 0).unwrap();
        }
        let lease = quorum.elect(1, 0).unwrap();
        let cluster = Cluster {
            reference: Some(Box::new(show.engine)),
            source: Some(5),
            quorum,
            review: Review {
                last: 100,
                current: None,
            },
            ..Cluster::default()
        };
        (cluster, lease, snap)
    }

    fn position(cluster: &Cluster, at: u64) -> SequenceClock {
        cluster.reference.as_ref().unwrap().sequence_clock(1, at)
    }

    #[test]
    fn catch_up_checks_every_active_clock_without_advancing_the_rehearsal() {
        let mut show = Session::default();
        for line in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "SET DIM 64000",
            "STORE 1 0",
            "FOLLOW 1 1",
            "STORE 2 0",
            "STORE 32768:1 0",
            "STORE 65535:1 1000",
            "FOLLOW 65535:1 123",
            "STORE 65535:2 0",
            "CLEAR",
        ] {
            show.execute(line, 0).unwrap();
        }
        assert_eq!(
            playing(&show.engine, 0, show.engine.playback_marker().1).count(),
            0
        );
        for (time, line) in [
            (100, "GO 65535:1"),
            (100, "GO 32768:1"),
            (101, "RATESEQ 65535 157 1:0"),
            (104, "HOLDSEQ 65535 ON 1:2"),
            (109, "STOP 32768"),
            (110, "GO 1"),
        ] {
            show.execute(line, time).unwrap();
        }
        let clocks: Vec<_> = playing(&show.engine, 200, show.engine.playback_marker().1).collect();
        assert_eq!(clocks.len(), 2);
        let first = clocks[0];
        assert_eq!((first.sequence, first.order, first.cue), (1, 3, Some(1)));
        assert_eq!((first.elapsed_ms, first.follow_ms), (90, Some(0)));
        assert_eq!(
            journal_node::rate_fields(&clocks[1]),
            "1 1 3 157 5 71 995 1118"
        );
        assert_eq!(show.engine.playback_marker(), (3, 2));
        assert_eq!(show.engine.sequence_clock(1, 110).elapsed_ms, 0);
        assert_eq!(show.engine.drive(200).len(), 1);
        assert!(show.engine.drive(200).is_empty());
        assert_eq!(show.engine.playback_marker(), (4, 2));
        assert_eq!(show.engine.sequence_clock(65535, 2000), clocks[1]);
    }

    #[test]
    fn a_missing_holder_is_distinct_from_expiry_and_an_old_read() {
        use link::Refusal;
        let (mut cluster, lease, snapshot) = fixture();
        let mut votes = Votes {
            accepted: vec![(2, 1), (3, 1)],
            ..Votes::default()
        };
        let q = &mut cluster.quorum;
        let current = q.status(99).unwrap();
        assert!(confirmations(current, lease, snapshot, Some(0), &votes.accepted).is_err());
        assert_eq!(
            refusal(&votes, lease, current, 0),
            "Accord insuffisant, relevé 99 ms"
        );
        assert_eq!(
            refusal(&votes, lease, q.status(100).unwrap(), 0),
            "Lecture périmée, relevé 100 ms"
        );
        q.disconnect(1, 121).unwrap();
        votes.rejected[0] = Some(Refusal::NoReceipt);
        votes.retire_time = Duration::from_millis(179);
        let status = q.status(300).unwrap();
        assert!(confirmations(status, lease, snapshot, Some(80), &votes.accepted).is_err());
        assert_eq!(
            refusal(&votes, lease, status, 80),
            "Bail retiré, relevé 220 ms, nœud 1 sans réponse, retrait 179 ms"
        );
        votes.rejected[1] = Some(Refusal::Mismatch);
        votes.rejected[2] = Some(Refusal::LateReceipt);
        let message = refusal(&votes, lease, q.status(lease.expires_ms).unwrap(), 80);
        assert_eq!(message, "Bail expiré, relevé 420 ms, nœud 1 sans réponse, nœud 2 écart, nœud 3 réponse tardive, retrait 179 ms");
        assert!(message.chars().count() <= 126);
    }

    #[test]
    fn only_current_distinct_receipts_including_holder_before_deadlines() {
        let (mut cluster, lease, snap) = fixture();
        let votes = [(1, 1), (2, 1), (3, 1)];
        let q = &mut cluster.quorum;
        let s = q.status(99).unwrap();
        assert_eq!(confirmations(s, lease, snap, Some(0), &votes), Ok(3));
        assert_eq!(confirmations(s, lease, snap, Some(99), &votes[..2]), Ok(2));
        assert!(confirmations(s, lease, snap, Some(99), &votes[1..]).is_err());
        assert!(confirmations(s, lease, snap, Some(99), &[(1, 1); 3]).is_err());
        assert!(confirmations(s, lease, snap, Some(100), &votes).is_err());
        assert!(confirmations(q.status(100).unwrap(), lease, snap, Some(0), &votes).is_err());
        // Restarting a peer cannot make a stale receipt current.
        let inc = q.connect(2, 200).unwrap();
        q.ack(2, inc, snap, 201).unwrap();
        let s = q.status(201).unwrap();
        assert!(confirmations(s, lease, snap, Some(200), &votes[..2]).is_err());
        assert_eq!(
            confirmations(s, lease, snap, Some(200), &[(1, 1), (2, inc)]),
            Ok(2)
        );
        let s = q.status(lease.expires_ms - 1).unwrap();
        assert_eq!(confirmations(s, lease, snap, Some(499), &votes), Ok(2));
        let s = q.status(lease.expires_ms).unwrap();
        assert!(confirmations(s, lease, snap, Some(499), &votes).is_err());
        assert!(confirmations(s, lease, snap, None, &votes).is_err());
    }

    #[test]
    fn every_gesture_is_bound_to_cluster_election_commit_and_launch() {
        let (mut c, lease, snap) = fixture();
        let scope = Scope::of(lease, snap, position(&c, 10)).unwrap();
        assert_eq!(c.review.issue(Some(scope)).unwrap(), "R101");
        let renewed = c.quorum.renew(lease.node, lease.generation, 30).unwrap();
        assert_eq!(
            c.review
                .issue(Scope::of(renewed, snap, position(&c, 95)))
                .unwrap(),
            "R101"
        );
        for raw in [
            "101",
            "R0",
            "R0101",
            "R102",
            "R100",
            "1:0",
            "R101:0",
            "R18446744073709551616",
        ] {
            assert!(c
                .clock_order(&["HOLDSEQ", "1", "ON", raw], renewed, snap, 100)
                .is_err());
        }
        for different in [
            Scope { owner: 2, ..scope },
            Scope {
                election: 18,
                ..scope
            },
            Scope {
                snapshot: Snapshot { id: 10, ..snap },
                ..scope
            },
            Scope {
                snapshot: Snapshot {
                    revision: 4,
                    ..snap
                },
                ..scope
            },
            Scope { sid: 2, ..scope },
            Scope { cue: 2, ..scope },
            Scope { order: 2, ..scope },
            Scope {
                generation: 1,
                ..scope
            },
            Scope { rate: 125, ..scope },
        ] {
            assert!(!c.review.matches(different, "R101"));
        }
        let gesture = ["RATESEQ", "1", "400", "R101"];
        assert_eq!(
            c.clock_order(&gesture, renewed, snap, 125).unwrap(),
            "RATESEQ 1 400 1:0"
        );
        // Only a driver step advances FOLLOW. The same gesture is now stale.
        let _ = c.reference.as_mut().unwrap().drive(125);
        assert_eq!(position(&c, 125).cue, Some(2));
        assert!(c.clock_order(&gesture, renewed, snap, 125).is_err());
        assert!(c
            .clock_order(&["HOLDSEQ", "1", "ON", "R101"], renewed, snap, 125)
            .is_err());
        assert_eq!(
            c.clock_order(&["HOLDSEQ", "1", "ON"], renewed, snap, 125)
                .unwrap(),
            "HOLDSEQ 1 ON 2:0"
        );
    }

    #[test]
    fn refuses_before_record_and_never_rewinds_a_lost_confirmation() {
        let (mut c, lease, snap) = fixture();
        let scope = Scope::of(lease, snap, position(&c, 0));
        let token = c.review.issue(scope).unwrap();
        let ask = ["RATESEQ", "1", "125", &token];
        let command = c.clock_order(&ask, lease, snap, 10).unwrap();
        let cost = ENTRY_COST + command.len();
        c.used = LOG_LIMIT - cost + 1;
        assert!(c.record_order(lease, snap, &command, 10).is_err());
        assert_eq!(c.used, LOG_LIMIT - cost + 1);
        c.used = LOG_LIMIT - cost;
        assert!(c.record_order(lease, snap, "GO 999", 11).is_err());
        assert_eq!((c.used, c.history.len(), c.clock), (LOG_LIMIT - cost, 0, 0));
        assert_eq!(c.review.issue(scope).unwrap(), token);
        assert_eq!(position(&c, 11).rate, 100);
        c.record_order(lease, snap, &command, 12).unwrap();
        assert_eq!((c.used, c.history.len(), c.clock), (LOG_LIMIT, 1, 12));
        assert!(c.clock_order(&ask, lease, snap, 13).is_err());
        c.quorum.disconnect(2, 13).unwrap();
        c.quorum.disconnect(3, 14).unwrap();
        let status = c.quorum.status(15).unwrap();
        assert!(confirmations(status, lease, snap, None, &[(1, 1)]).is_err());
        assert!(status.lease.is_none());
        assert_eq!(
            (c.history.len(), c.clock, position(&c, 15).rate),
            (1, 12, 125)
        );
        assert_eq!(position(&c, 15).fraction, 75);
        let (mut c, lease, snap) = fixture();
        assert!(c
            .record_order(lease, snap, &command, lease.expires_ms)
            .is_err());
        assert_eq!((c.used, c.history.len(), c.clock), (0, 0, 0));
        assert_eq!(position(&c, lease.expires_ms).rate, 100);
    }

    #[test]
    fn no_token_recycling_on_idle_new_scope_or_overflow() {
        let (mut c, lease, snap) = fixture();
        let scope = Scope::of(lease, snap, position(&c, 0)).unwrap();
        c.review.last = u64::MAX - 2;
        let first = c.review.issue(Some(scope)).unwrap();
        assert_eq!(c.review.issue(None).unwrap(), "-");
        assert!(!c.review.matches(scope, &first));
        let last = c.review.issue(Some(scope)).unwrap();
        assert_eq!(last, format!("R{}", u64::MAX));
        assert_eq!(c.review.issue(Some(scope)).unwrap(), last);
        c.review.consume("HOLDSEQ 2 ON 2:0");
        assert!(c.review.matches(scope, &last));
        c.review.consume("RATESEQ 1 100 1:0");
        assert!(!c.review.matches(scope, &last));
        assert!(c.review.issue(Some(scope)).is_err());
        assert!(!c.review.matches(scope, &last));
    }
}
