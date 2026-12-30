//! Short-lived, one-use confirmations for the local command area. The
//! displayed wing's independent gesture leases are never spent here.
use super::{sheet_tag, Editor, Engine, Reply, Request};
use lanterne::engine::{CueField, FastTarget};
use std::{
    collections::VecDeque,
    hash::{BuildHasher, RandomState},
};

const MAX_LINE: usize = 144;
const CAPACITY: usize = 16;
const TTL_MS: u64 = 3000;

struct Permit {
    tag: u64,
    ticket: u64,
    issued: u64,
    revision: u64,
    target: FastTarget,
}

impl Permit {
    fn fresh(&self, now: u64) -> bool {
        now.checked_sub(self.issued).is_some_and(|n| n < TTL_MS)
    }

    fn fields(&self) -> String {
        let t = self.target;
        let (sid, assigned) = t.assigned;
        format!(
            "{} {}:{} {sid}:{assigned} {}:{}",
            t.action,
            t.page,
            t.slot,
            CueField(t.current),
            t.destination
        )
    }

    fn proof(&self) -> String {
        format!(
            "FASTEXEC {} {} {} {} {}",
            self.tag,
            self.fields(),
            self.target.stamp,
            self.revision,
            self.ticket
        )
    }
}

pub(super) struct Readings {
    serial: u64,
    open: VecDeque<Permit>,
}

impl Default for Readings {
    fn default() -> Self {
        Self {
            // Process-local correlation, never an authorization mechanism.
            serial: RandomState::new().hash_one("Lanterne FASTEXEC") >> 1,
            open: VecDeque::with_capacity(CAPACITY),
        }
    }
}

fn decimal(raw: Option<&str>) -> u64 {
    raw.filter(|s| sheet_tag(s))
        .and_then(|s| s.parse().ok())
        .unwrap_or(0)
}

fn tag(line: &str) -> u64 {
    let prefix = line.get(..line.len().min(MAX_LINE)).unwrap_or_default();
    decimal(prefix.split_ascii_whitespace().nth(1))
}

impl Readings {
    pub(super) fn invalidate(&mut self) {
        self.open.clear();
    }

    pub(super) fn command(
        &mut self,
        engine: &mut Engine,
        line: &str,
        revision: u64,
        now: u64,
    ) -> Reply {
        let tag = tag(line);
        if tag == 0 || line.len() > MAX_LINE {
            return Err("requête invalide".into());
        }
        if line.starts_with("FASTEXEC ") {
            return self.execute(engine, line, tag, revision, now);
        }
        let (action, position) = line
            .strip_prefix(&format!("FASTVIEW {tag} "))
            .and_then(|args| args.split_once(' '))
            .ok_or("NEXT, BACK ou GO suivi de la case attendus")?;
        let target = engine.fast_target(action, position)?;
        let ticket = self
            .serial
            .checked_add(1)
            .ok_or("compteur de tickets épuisé")?;
        let permit = Permit {
            tag,
            ticket,
            issued: now,
            revision,
            target,
        };
        let result = format!(
            "FASTVIEW #{tag} {} stamp={} revision={revision} ticket={ticket}",
            permit.fields(),
            target.stamp
        );
        self.serial = ticket;
        self.open.retain(|p| p.tag != tag && p.fresh(now));
        if self.open.len() == CAPACITY {
            self.open.pop_front();
        }
        self.open.push_back(permit);
        Ok(result)
    }

    fn execute(
        &mut self,
        engine: &mut Engine,
        line: &str,
        tag: u64,
        revision: u64,
        now: u64,
    ) -> Reply {
        let ticket = decimal(line.split_ascii_whitespace().nth(8));
        let index = self
            .open
            .iter()
            .position(|p| p.tag == tag && p.ticket == ticket)
            .ok_or("ticket absent ou périmé, relire FASTVIEW")?;
        // Spend this confirmation before validating the echoed fields or
        // dispatching. Neither a refusal nor a video failure can be retried.
        let permit = self.open.remove(index).unwrap();
        if !permit.fresh(now) || permit.revision != revision || line != permit.proof() {
            return Err("confirmation modifiée ou périmée, relire FASTVIEW".into());
        }
        let t = permit.target;
        let position = format!("{}:{}", t.page, t.slot);
        if engine.fast_target(t.action, &position)? != t {
            return Err("lecture ou affectation modifiée, relire FASTVIEW".into());
        }
        // All checks and the cut run in the same Live turn. Never walk a
        // second time from an implicitly current cue or default sequence.
        let target = format!("{}:{}", t.assigned.0, t.destination);
        engine.apply(&format!("FAST GO {target}"), now)?;
        Ok(format!("FASTEXEC #{tag} {} {position} {target}", t.action))
    }
}

impl Editor {
    pub(super) fn fast_call(&mut self, verb: &str, line: &str) -> Reply {
        let result = if line.len() > MAX_LINE {
            Err("requête trop longue".into())
        } else if verb == "FASTVIEW" {
            self.ask(Request::Line(line.to_owned()))
        } else {
            self.run(line)
        };
        result.map_err(|e| format!("{verb} #{} {e}", tag(line)))
    }
}

#[cfg(test)]
mod tests;
