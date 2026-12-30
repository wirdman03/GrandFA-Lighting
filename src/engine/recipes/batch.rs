//! Count generated links independently of manual overrides. Only a fully
//! reviewed set of stale frozen recipes can reach the renderer.
use super::{Cooked, Cue, CueNumber, Engine, Map, Result};
use std::{collections::BTreeSet, fmt::Write};

const PAGE: usize = 32;

struct Update {
    number: CueNumber,
    identity: u64,
    next: Cooked,
}

/// Prepared on the editor snapshot. Never mix transport state into the batch.
pub struct RecipeMerge {
    seq: u16,
    updates: Vec<Update>,
    used: bool,
}

impl RecipeMerge {
    pub fn body(&self) -> String {
        self.updates
            .iter()
            .map(|u| format!("COOK {}:{} MERGE", self.seq, u.number))
            .collect::<Vec<_>>()
            .join(" ; ")
    }
}

impl Cue {
    fn recipe_impact(
        &self,
        groups: &Map<u16, Vec<u16>>,
        n: CueNumber,
        out: &mut String,
    ) -> Option<Update> {
        let next = self.generate(groups);
        let previous = self.cooked.as_ref().map_or(&next, |c| &c.0);
        let (mut added, mut updated, mut collisions) = (0usize, 0usize, 0usize);
        for (&(key, rel), value) in &next {
            match previous.get(&(key, rel)) {
                None => added += 1,
                Some(old) if old != value => updated += 1,
                _ => {}
            }
            let explicit = if rel {
                self.adjustments.contains_key(&key)
            } else {
                self.values.contains_key(&key)
            };
            collisions += usize::from(explicit);
        }
        let dropped = previous.len() - (next.len() - added);
        let stale = added + updated + dropped != 0;
        let state = match (self.cooked.is_some(), self.recipes.is_empty(), stale) {
            (false, true, _) => "EMPTY",
            (false, false, _) => "AUTO",
            (true, true, _) => "ORPHAN",
            (true, false, false) => "FRESH",
            (true, false, true) => "STALE",
        };
        let manual = self.values.len() + self.adjustments.len();
        write!(
            out,
            " {n}@{}@{state}@{}@{}@{}@{added}@{updated}@{dropped}@{manual}@{collisions}",
            self.identity,
            self.recipes.len(),
            previous.len(),
            next.len()
        )
        .unwrap();
        (state == "STALE").then_some(Update {
            number: n,
            identity: self.identity,
            next: Cooked(next),
        })
    }
}

impl Engine {
    pub fn recipe_page(&self, seq: u16, start: usize) -> Result<String> {
        let cues = self.mixer.sequences.get(&seq).map(|s| &s.cues);
        let total = cues.map_or(0, |items| items.len());
        if seq == 0 || start % PAGE != 0 || (start != 0 && start >= total) {
            return Err("début de page incorrect ou hors séquence".into());
        }
        let mut out = format!("seq={seq} start={start} total={total}");
        if let Some(cues) = cues {
            for (&n, cue) in cues.iter().skip(start).take(PAGE) {
                cue.recipe_impact(&self.groups, n, &mut out);
            }
        }
        Ok(out)
    }

    pub fn recipe_plan(
        &self,
        seq: u16,
        numbers: &[u16],
    ) -> Result<(String, usize, Option<RecipeMerge>)> {
        if numbers.len() > PAGE {
            return Err("séquence et 1 à 32 cues attendues".into());
        }
        let numbers = numbers
            .iter()
            .copied()
            .map(CueNumber::try_from)
            .collect::<Result<Vec<_>>>()?;
        self.recipe_plan_exact(seq, &numbers)
    }

    pub fn recipe_plan_exact(
        &self,
        seq: u16,
        numbers: &[CueNumber],
    ) -> Result<(String, usize, Option<RecipeMerge>)> {
        if seq == 0 || !(1..=PAGE).contains(&numbers.len()) {
            return Err("séquence et 1 à 32 cues attendues".into());
        }
        let mut seen = BTreeSet::new();
        let mut rows = String::new();
        let mut updates = Vec::new();
        for &n in numbers {
            if !seen.insert(n) {
                return Err("cue nulle ou en double".into());
            }
            let Some(cue) = self.mixer.sequences.get(&seq).and_then(|s| s.cues.get(&n)) else {
                write!(rows, " {n}@0@MISSING@0@0@0@0@0@0@0@0").unwrap();
                continue;
            };
            if let Some(update) = cue.recipe_impact(&self.groups, n, &mut rows) {
                updates.push(update);
            }
        }
        let changed = updates.len();
        let batch = (changed == numbers.len()).then_some(RecipeMerge {
            seq,
            updates,
            used: false,
        });
        Ok((rows, changed, batch))
    }

    /// Caller checks the journal revision in this same render turn. Check
    /// every identity first, then swap only generated links. Retire old maps
    /// off the render thread. Running tracks and manual layers stay intact.
    pub fn install_recipe_merge(&mut self, batch: &mut RecipeMerge) -> Result<()> {
        if std::mem::replace(&mut batch.used, true) {
            return Err("fusion déjà présentée".into());
        }
        let seq = self
            .mixer
            .sequences
            .get_mut(&batch.seq)
            .ok_or("séquence absente")?;
        for update in &batch.updates {
            let cue = seq.cues.get(&update.number).ok_or("cue absente")?;
            if cue.identity != update.identity || cue.cooked.is_none() || cue.recipes.is_empty() {
                return Err("cue modifiée, reprendre la revue".into());
            }
        }
        for update in &mut batch.updates {
            let cue = seq.cues.get_mut(&update.number).unwrap();
            std::mem::swap(cue.cooked.as_mut().unwrap(), &mut update.next);
        }
        Ok(())
    }
}
