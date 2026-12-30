//! A bounded read-back of accepted playback, independent of the journal.
//! No raw engine reply, show data, mapper target or user label goes on the wire.
use super::*;

pub const ORDER_PAGE_MAX: u64 = 8;
pub const AUTO_PAGE_MAX: usize = 256;
// Compact automatic receipt (sequence, exact thousandths). Its public
// text is always the canonical cue number, never the underlying integer.
pub type Target = (u16, u32);

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
    Applied,
    Started(crate::engine::CueAddress),
    Pickup(bool),
    Tick(usize),
}

// take_launch() yields (sequence, universe), not (sequence, cue). Resolve
// the actual cue now, before STOP, NEXT or a second driver step can hide it.
fn target(engine: &Engine, sid: u16) -> Option<crate::engine::CueAddress> {
    Some((sid, engine.sheet_state_exact(sid).1?))
}

pub fn execute(engine: &mut Engine, order: &str, now: u64) -> Result<Outcome, String> {
    let result = engine.apply(order, now)?;
    let launched = engine.take_launch();
    let _ = engine.take_mapper_cue();
    Ok(if let Some((sid, _)) = launched {
        Outcome::Started(target(engine, sid).ok_or("départ sans cue active")?)
    } else if result.ends_with(" captured=true") {
        Outcome::Pickup(true)
    } else if result.ends_with(" captured=false") {
        Outcome::Pickup(false)
    } else {
        Outcome::Applied
    })
}

pub fn drive(engine: &mut Engine, now: u64, targets: &mut Vec<Target>) -> Outcome {
    let start = targets.len();
    engine.drive_with(now, |engine, sid, _, _| {
        // Zero is invalid and prevents a broken receipt from qualifying a
        // rejoin. A successful launch always owns a live cue here.
        let number = target(engine, sid).map_or(0, |(_, n)| n.thousandths());
        targets.push((sid, number));
    });
    Outcome::Tick(targets.len() - start)
}

#[derive(Default)]
pub struct Orders {
    count: u64,
    rows: String,
}

impl Orders {
    pub fn full(&self) -> bool {
        self.count != 0 && self.count % ORDER_PAGE_MAX == 0
    }

    pub fn count(&self) -> u64 {
        self.count
    }

    // Both caller paths supply exactly the tokens sent to the engine, in
    // single-space ASCII. '@' cannot occur in a permitted playback word.
    pub fn record(&mut self, line: &str, outcome: Outcome) {
        use std::fmt::Write;
        if self.full() {
            self.rows.clear();
        }
        self.count += 1;
        self.rows.push(' ');
        self.rows.push_str(&line.replace(' ', "@"));
        self.rows.push('@');
        match outcome {
            Outcome::Applied => self.rows.push('-'),
            Outcome::Pickup(false) => self.rows.push_str("C0"),
            Outcome::Pickup(true) => self.rows.push_str("C1"),
            Outcome::Started((s, c)) => write!(self.rows, "{s}:{c}").unwrap(),
            Outcome::Tick(n) => write!(self.rows, "{n}").unwrap(),
        }
    }

    pub fn reply(&self, query: &str) -> String {
        format!("OK {query} {}{}", self.count, self.rows)
    }

    pub fn automatic(&self, query: &str, targets: &[Target], start: usize) -> Reply<String> {
        use std::fmt::Write;
        if start >= targets.len() || start % AUTO_PAGE_MAX != 0 {
            return Err("page de départs automatiques hors limites");
        }
        let mut out = format!("OK {query} {} {}", self.count, targets.len());
        for &(s, c) in targets[start..].iter().take(AUTO_PAGE_MAX) {
            let n = crate::engine::CueNumber::from_thousandths(c)
                .map_err(|_| "numéro de cue automatique invalide")?;
            write!(out, " {s}:{n}").unwrap();
        }
        if out.len() >= HEADER_LIMIT {
            return Err("page de départs automatiques trop longue");
        }
        Ok(out)
    }
}

impl Replica {
    // One versioned packet, exactly one page of playback. Validate the
    // entire envelope before the first action. The caller closes the stream
    // on every failure, including a semantic error in the last slot.
    pub(super) fn exec_group(&mut self, line: &str, words: &[&str]) -> Reply<String> {
        let ["EXECGROUP", "1", revision, id, before, rows @ ..] = words else {
            return Err("groupe de lecture attendu");
        };
        let base = replay_number(before)?;
        let after = base.checked_add(ORDER_PAGE_MAX).ok_or("compteur épuisé")?;
        if rows.len() != ORDER_PAGE_MAX as usize
            || line != words.join(" ")
            || base % ORDER_PAGE_MAX != 0
            || base != self.orders.count()
        {
            return Err("page de lecture périmée ou incomplète");
        }
        self.replay_cursor(revision, id, &self.clock_ms.to_string())?;
        let snapshot = key(revision, id)?;
        let mut previous = self.clock_ms;
        let mut commands = Vec::with_capacity(rows.len());
        for row in rows {
            let mut fields = row.split('@');
            let at = replay_number(fields.next().ok_or("date attendue")?)?;
            let args: Vec<_> = fields.collect();
            if at < previous || !volatile(&args) {
                return Err("ordre ou date invalide");
            }
            commands.push((at, args));
            previous = at;
        }
        for (at, args) in commands {
            let reply = self.live("EXEC", snapshot, at, &args)?;
            if reply != format!("OK EXEC {revision} {id} {at}") {
                return Err("accusé de lecture inattendu");
            }
        }
        if self.orders.count() != after {
            return Err("nombre de lectures inattendu");
        }
        let prefix = format!("EXECGROUP 1 {revision} {id} {before}");
        let response = self.orders.reply(&prefix);
        if response.len() >= HEADER_LIMIT {
            return Err("page de lecture trop longue");
        }
        Ok(response)
    }

    pub(super) fn order_page(&self, words: &[&str]) -> Reply<String> {
        match words {
            ["ORDERPAGE", "1", revision, id, stamp] => {
                self.replay_cursor(revision, id, stamp)?;
                Ok(self.orders.reply(&words.join(" ")))
            }
            ["AUTOPAGE", "1", revision, id, stamp, start] => {
                self.replay_cursor(revision, id, stamp)?;
                let start =
                    usize::try_from(replay_number(start)?).map_err(|_| "début hors limites")?;
                self.orders
                    .automatic(&words.join(" "), &self.automatic, start)
            }
            _ => Err("ordre de rattrapage ou version incompatible"),
        }
    }
}
