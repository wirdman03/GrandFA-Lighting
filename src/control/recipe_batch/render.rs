//! One operator-selected transition, two private projections of a reviewed lot.
//! Never call Editor::ask, advance FOLLOW or share a clock with the renderer.
use super::{decimal, id, CueNumber, Reply, Review};
use lanterne::{actions, session::Journal};
use std::{
    fmt::Write,
    time::{Duration, Instant},
};

const MAX_MS: u64 = 3_600_000;
const MAX_RECORDS: usize = 65_536;
const BUDGET: Duration = Duration::from_secs(2);

pub(super) struct Sample {
    sequence: u16,
    cue: CueNumber,
    ticket: u64,
    universe: u16,
    source: Option<CueNumber>,
    hold: u64,
    step: u64,
}

impl Sample {
    pub(super) fn parse(
        sequence: u16,
        cue: CueNumber,
        ticket: &str,
        universe: &str,
        source: &str,
        hold: &str,
        step: &str,
    ) -> Result<Self, String> {
        let ticket = decimal(ticket)
            .filter(|&v| v > 0)
            .ok_or("ticket de lot invalide")?;
        let universe = id(universe)?;
        if universe > 32768 {
            return Err("univers hors plage".into());
        }
        let source = (source != "-")
            .then(|| CueNumber::canonical(source))
            .transpose()?;
        let hold = decimal(hold)
            .filter(|&v| v <= MAX_MS)
            .ok_or("durée de départ incorrecte")?;
        let step = decimal(step)
            .filter(|v| (1..=MAX_MS).contains(v))
            .ok_or("intervalle de simulation incorrect")?;
        if source == Some(cue) || source.is_none() && hold != 0 {
            return Err("départ de simulation incompatible".into());
        }
        Ok(Self {
            sequence,
            cue,
            ticket,
            universe,
            source,
            hold,
            step,
        })
    }

    fn origin(&self) -> String {
        self.source.map_or_else(|| "-".into(), |n| n.to_string())
    }

    pub(super) fn query(&self) -> String {
        format!(
            "{} {} 0 RENDER {} {} {} {} {}",
            self.sequence,
            self.cue,
            self.ticket,
            self.universe,
            self.origin(),
            self.hold,
            self.step
        )
    }

    pub(super) fn compare(&self, journal: &Journal, review: &Review) -> Reply {
        let start = Instant::now();
        self.project(journal, review, || start.elapsed() < BUDGET)
    }

    fn project(&self, journal: &Journal, review: &Review, keep: impl Fn() -> bool) -> Reply {
        if review.ticket != self.ticket
            || review.seq != self.sequence
            || !review.numbers.contains(&self.cue)
        {
            return Err("ticket ou cible de simulation différent du lot".into());
        }
        if journal.counts().0 > MAX_RECORDS {
            return Err("simulation limitée à 65 536 entrées du journal".into());
        }
        let body = review.batch.body();
        let record = format!("BATCH {body}");
        let check = || keep().then_some(()).ok_or("délai de simulation dépassé");
        // Drop each private engine before reconstructing the other. Both
        // projections use the same canonical journal and have fresh clocks.
        let frames = |merge: bool| -> Reply {
            check()?;
            let mut engine = journal.project_before_append(&record, &keep).map_err(|e| {
                if keep() {
                    e
                } else {
                    "délai de simulation dépassé".into()
                }
            })?;
            check()?;
            if !engine.has_universe(self.universe) {
                return Err("univers absent du patch".into());
            }
            if merge {
                actions::batch(&mut engine, &body)?;
                check()?;
            }
            // As for PREVIEW, drop the programmer on the copy only. A
            // replacement GO samples its predecessor at the requested age.
            engine.apply("BLIND OFF", 0)?;
            engine.apply("CLEAR", 0)?;
            let go = |n| format!("GO {}:{n}", self.sequence);
            if let Some(source) = self.source {
                engine
                    .apply(&go(source), 0)
                    .map_err(|_| "cue de départ indisponible")?;
                check()?;
            }
            engine.apply(&go(self.cue), self.hold)?;
            let mut data = String::with_capacity(3074);
            for i in 0..3 {
                check()?;
                let all = engine.frames(self.hold + i * self.step);
                let bytes = all.get(&self.universe).ok_or("trame indisponible")?;
                if i > 0 {
                    data.push(',');
                }
                for byte in bytes {
                    write!(data, "{byte:02X}").unwrap();
                }
            }
            check()?;
            Ok(data)
        };
        let before = frames(false)?;
        let after = frames(true)?;
        check()?;
        Ok(format!("cue={}:{} start=0 render=1 ticket={} universe={} source={} hold={} step={} before={before} after={after}",
            self.sequence, self.cue, self.ticket, self.universe, self.origin(), self.hold, self.step))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use lanterne::session::Session;
    use std::cell::Cell;

    #[test]
    fn cancellation_in_either_projection_keeps_the_plan_and_the_original_show() {
        let mut session = Session::default();
        for command in [
            "PATCHSET 1:1:1:DIM 2:1:512:DIM",
            "SELECT 1",
            "STOREGROUP 1",
            "PRESET 1 DIM 65535",
            "ROW 1:2 1 1 1",
            "COOK 1:2 MERGE",
            "SELECT 2",
            "STOREGROUP 1",
            "CLEAR",
        ] {
            session.execute(command, 0).unwrap();
        }
        let old = session.encode();
        let cue = CueNumber::canonical("2").unwrap();
        let batch = session
            .engine
            .recipe_plan_exact(1, &[cue])
            .unwrap()
            .2
            .unwrap();
        let mut review = Review {
            revision: 9,
            ticket: 1,
            seq: 1,
            numbers: vec![cue],
            batch,
        };
        let sample = Sample::parse(1, cue, "1", "1", "-", "0", "1").unwrap();
        let ticks = Cell::new(0);
        let report = sample
            .project(&session.journal, &review, || {
                ticks.set(ticks.get() + 1);
                true
            })
            .unwrap();
        assert!(report.contains(" before=FF") && report.ends_with("00FF"));
        for stop in 1..=ticks.get() {
            let calls = Cell::new(0);
            let result = sample.project(&session.journal, &review, || {
                calls.set(calls.get() + 1);
                calls.get() < stop
            });
            assert!(matches!(result, Err(e) if e.contains("délai")));
            assert_eq!(session.encode(), old);
        }
        let mut large = Journal::default();
        for _ in 0..MAX_RECORDS {
            large.record("CLEAR".into());
        }
        assert!(sample
            .project(&large, &review, || false)
            .unwrap_err()
            .contains("délai"));
        large.record("CLEAR".into());
        assert!(sample
            .project(&large, &review, || panic!("oversized history was replayed"))
            .unwrap_err()
            .contains("65 536"));
        session
            .engine
            .install_recipe_merge(&mut review.batch)
            .unwrap();
        session.engine.apply("GO 1:2", 0).unwrap();
        assert_eq!(session.engine.frames(0)[&1][511], 255);
    }
}
