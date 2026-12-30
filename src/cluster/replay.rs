//! Playback receipts are checked during replay, before a page can roll over.
//! The candidate is still outside the voting set. No vote, lease, tick,
//! broadcast or gateway state transition is implied by these exchanges.
use super::*;
use journal_node::orders::{self, Orders, Outcome, Target};

// Extra space for targets emitted by the driver, independently of the 64 MiB
// journal. Reaching the ceiling fences JOIN, never an ongoing presentation.
const MAX_TARGETS: usize = 1 << 22;
const GROUP: usize = orders::ORDER_PAGE_MAX as usize;

// Combine precisely the eight EXEC receipts and their intermediate
// ORDERPAGE. No crossing a tick, a publication or an incomplete page.
// Preserve even the final full page as individual exchanges so its mandatory
// read-back still follows PLAYMARK, including on a legacy short history.
fn packet(pending: &[Exchange], orders: &mut Orders) -> Result<Option<Exchange>> {
    if pending.len() <= GROUP || orders.count() % orders::ORDER_PAGE_MAX != 0 {
        return Ok(None);
    }
    let Some((_, snapshot, _, _)) = pending[0].playback() else {
        return Ok(None);
    };
    let prefix = format!("EXECGROUP 1 {} {}", key(snapshot), orders.count());
    let mut line = prefix.clone();
    let mut rows = Vec::with_capacity(GROUP);
    let mut previous = 0;
    for request in &pending[..GROUP] {
        let Some((raw, snap, stamp, outcome)) = request.playback() else {
            return Ok(None);
        };
        if snap != snapshot || matches!(outcome, Outcome::Tick(_)) {
            return Ok(None);
        }
        let cmd = raw
            .strip_prefix(&format!("EXEC {} {stamp} ", key(snap)))
            .filter(|_| stamp >= previous)
            .ok_or("ordre de rattrapage incohérent")?;
        write!(line, " {stamp}@{}", cmd.replace(' ', "@")).unwrap();
        rows.push((raw, outcome));
        previous = stamp;
    }
    for (raw, outcome) in rows {
        orders.record(raw, outcome);
    }
    let expected = orders.reply(&prefix);
    if line.len().max(expected.len()) >= journal_node::HEADER_LIMIT {
        return Err("paquet de rattrapage trop long".into());
    }
    Ok(Some(Exchange::exact(line, expected)))
}

/// The committed history and automatic targets are append-only between
/// publications. Each continued transfer starts with the last verified
/// page, including any partial group of accepted playback orders.
#[derive(Default)]
pub(super) struct Cursor {
    exchanges: usize,
    automatic: usize,
    orders: Orders,
}

impl Cursor {
    pub(super) fn caught_up(&self, history: &[Exchange]) -> bool {
        self.exchanges == history.len()
    }
}

#[derive(Default)]
pub(super) struct Automatic {
    targets: Vec<Target>,
    exhausted: bool,
}

impl Automatic {
    pub fn tick(&mut self, engine: &mut Engine, now: u64) -> Outcome {
        let mut current = Vec::new();
        let outcome = orders::drive(engine, now, &mut current);
        if !self.exhausted {
            self.append(&current);
        }
        outcome
    }

    fn append(&mut self, current: &[Target]) {
        let size = self.targets.len() + current.len();
        if size > MAX_TARGETS {
            self.exhausted = true;
            self.targets = Vec::new();
            return;
        }
        if size > self.targets.capacity() {
            self.targets
                .reserve_exact(size.next_power_of_two() - self.targets.len());
        }
        self.targets.extend_from_slice(current);
    }

    pub fn prepare(
        &self,
        history: &[Exchange],
        snapshot: Snapshot,
        clock: u64,
    ) -> Result<(Vec<Exchange>, Exchange)> {
        self.resume(history, snapshot, clock, &mut Cursor::default())
    }

    pub(super) fn resume(
        &self,
        history: &[Exchange],
        snapshot: Snapshot,
        clock: u64,
        cursor: &mut Cursor,
    ) -> Result<(Vec<Exchange>, Exchange)> {
        if self.exhausted {
            return Err("historique des départs automatiques trop grand pour la relève".into());
        }
        let mut automatic = self
            .targets
            .get(cursor.automatic..)
            .ok_or("départs automatiques retirés")?;
        let mut pending = history
            .get(cursor.exchanges..)
            .ok_or("historique de relève retiré")?;
        let mut batch = Vec::with_capacity(pending.len());
        let orders = &mut cursor.orders;
        while let Some((request, rest)) = pending.split_first() {
            if let Some(group) = packet(pending, orders)? {
                batch.push(group);
                pending = &pending[GROUP..];
                continue;
            }
            pending = rest;
            batch.push(request.clone());
            let Some((line, snap, at, outcome)) = request.playback() else {
                continue;
            };
            orders.record(line, outcome);
            if let Outcome::Tick(count) = outcome {
                let (slice, rest) = automatic
                    .split_at_checked(count)
                    .ok_or("départs automatiques incomplets")?;
                automatic = rest;
                // Check these now, even if a later STOP erases all live cues.
                for start in (0..count).step_by(orders::AUTO_PAGE_MAX) {
                    let query = format!("AUTOPAGE 1 {} {at} {start}", key(snap));
                    let expected = orders.automatic(&query, slice, start)?;
                    batch.push(Exchange::exact(query, expected));
                }
            }
            if orders.full() && !pending.is_empty() {
                batch.push(check(orders, &format!("{} {at}", key(snap))));
            }
        }
        if !automatic.is_empty() {
            return Err("départs automatiques en excès".into());
        }
        // Require ORDERPAGE even on an empty playback history. The last
        // publication may be newer than the last EXEC/TICK.
        let last = check(orders, &format!("{} {clock}", key(snapshot)));
        cursor.exchanges = history.len();
        cursor.automatic = self.targets.len();
        Ok((batch, last))
    }
}

fn check(orders: &Orders, cursor: &str) -> Exchange {
    let query = format!("ORDERPAGE 1 {cursor}");
    let expected = orders.reply(&query);
    Exchange::exact(query, expected)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lost_or_excess_targets_never_qualify_a_tick() {
        let key = Snapshot { revision: 1, id: 2 };
        let tick = Exchange::accepted(key, 70, None, Outcome::Tick(1));
        let mut receipt = Automatic::default();
        assert!(receipt
            .prepare(std::slice::from_ref(&tick), key, 70)
            .is_err());
        receipt.append(&[(1, 4)]);
        assert!(receipt
            .prepare(std::slice::from_ref(&tick), key, 70)
            .is_ok());
        receipt.append(&[(1, 5)]);
        assert!(receipt.prepare(&[tick], key, 70).is_err());
    }

    #[test]
    fn tail_replay_resumes_the_partial_page_and_only_the_new_follow_targets() {
        let snap = Snapshot { revision: 4, id: 5 };
        let mut suite = Automatic::default();
        let mut cursor = Cursor::default();
        let mut history: Vec<_> = (1..=6)
            .map(|at| Exchange::accepted(snap, at, Some("STOP 2"), Outcome::Applied))
            .collect();
        suite.append(&[(2, 3000)]);
        history.push(Exchange::accepted(snap, 7, None, Outcome::Tick(1)));
        let (opening, _) = suite.resume(&history, snap, 7, &mut cursor).unwrap();
        assert_eq!(opening.len(), 8);
        assert_eq!(opening.last().unwrap().test_wire().0, "AUTOPAGE 1 4 5 7 0");
        assert!(cursor.caught_up(&history));
        suite.append(&[(3, 8000), (7, 9000)]);
        history.push(Exchange::accepted(snap, 8, None, Outcome::Tick(2)));
        history.extend(
            (9..=32).map(|at| Exchange::accepted(snap, at, Some("STOP 2"), Outcome::Applied)),
        );
        assert!(!cursor.caught_up(&history));
        let (tail, last) = suite.resume(&history, snap, 32, &mut cursor).unwrap();
        assert!(cursor.caught_up(&history));
        assert_eq!(tail[0].test_wire().0, "TICK 4 5 8");
        assert_eq!(tail[1].test_wire().0, "AUTOPAGE 1 4 5 8 0");
        assert_eq!(tail[2].test_wire().0, "ORDERPAGE 1 4 5 8");
        let (continuous, full_last) = suite.prepare(&history, snap, 32).unwrap();
        let from = continuous
            .iter()
            .position(|x| x.test_wire().0 == "TICK 4 5 8")
            .unwrap();
        assert!(tail
            .iter()
            .map(Exchange::test_wire)
            .eq(continuous[from..].iter().map(Exchange::test_wire)));
        assert_eq!(last.test_wire(), full_last.test_wire());
        assert!(suite.resume(&history[..31], snap, 31, &mut cursor).is_err());
        suite.targets.pop();
        assert!(suite.resume(&history, snap, 32, &mut cursor).is_err());
    }

    #[test]
    fn over_budget_still_runs_follow_and_fences_join_until_stop() {
        let mut live = Cluster::default();
        let mark = Snapshot { revision: 1, id: 2 };
        let mut show = Session::default();
        for cmd in [
            "PATCH 1 17 1 DIM",
            "SELECT 1",
            "SET DIM 15000",
            "STORE 1 0",
            "FOLLOW 1 1",
            "SET DIM 60000",
            "STORE 2 0",
            "FOLLOW 2 1",
            "STORE 3 0",
            "CLEAR",
            "GO 1",
        ] {
            show.execute(cmd, 0).unwrap();
        }
        let mut engine = show.engine;
        live.automatic.targets.resize(MAX_TARGETS - 1, (1, 1));
        assert!(matches!(
            live.automatic.tick(&mut engine, 1),
            Outcome::Tick(1)
        ));
        assert_eq!(live.automatic.targets.len(), MAX_TARGETS);
        assert!(!live.automatic.exhausted);
        assert!(matches!(
            live.automatic.tick(&mut engine, 2),
            Outcome::Tick(1)
        ));
        assert_eq!(engine.sequence_clock(1, 2).cue, Some(3));
        assert!(live.automatic.exhausted);
        assert_eq!(live.automatic.targets.capacity(), 0);
        assert!(live.automatic.prepare(&[], mark, 2).is_err());
        live.stop().unwrap();
        assert!(live.automatic.prepare(&[], mark, 0).is_ok());
    }
}
