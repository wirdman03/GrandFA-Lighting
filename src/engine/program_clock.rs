//! Local programmer audition. Neither the journal nor playback owns a cursor.
use super::*;
use crate::pattern::{Bpm, Master, Offset, Rhythm};
use relative::Adjustment;

// A rebuilt BATCH is applied at zero and then reconciled with the live engine.
// The ordinal distinguishes a new application of an identical effect from a
// replay of an unchanged assignment, without allocating a second key table.
#[derive(Clone, Copy)]
struct Origin {
    at: u64,
    ordinal: u64,
    // Recalling the same E again is an explicit start, even if every M,
    // angle and parameter happens to coincide with the preceding recall.
    effect_recall: bool,
}

#[derive(Default)]
pub(super) struct Origins {
    starts: Map<Key, Origin>,
    // Only live rate changes need this transient fractional origin.
    offsets: Map<Key, Offset>,
    ordinal: u64,
}

impl Origins {
    pub(super) fn insert(&mut self, key: Key, at: u64) {
        self.offsets.remove(&key);
        self.ordinal = self.ordinal.saturating_add(1);
        self.starts.insert(
            key,
            Origin {
                at,
                ordinal: self.ordinal,
                effect_recall: false,
            },
        );
    }

    pub(super) fn mark_effect_recall(&mut self, key: Key) {
        if let Some(origin) = self.starts.get_mut(&key) {
            origin.effect_recall = true;
        }
    }

    /// Restore a previously coordinated axis without restarting the other
    /// one. Independent CYCLE assignments never supply a partner.
    pub(super) fn resume_free(&mut self, key: Key, default: u64, partner: Option<Key>) {
        let at = partner
            .and_then(|k| self.starts.get(&k))
            .map_or(default, |origin| origin.at);
        self.insert(key, at);
        if let Some(offset) = partner.and_then(|k| self.offsets.get(&k)).copied() {
            self.offsets.insert(key, offset);
        }
    }

    pub(super) fn remove(&mut self, key: &Key) {
        self.starts.remove(key);
        self.offsets.remove(key);
    }

    pub(super) fn clear(&mut self) {
        self.starts.clear();
        self.offsets.clear();
    }

    pub(super) fn restart(&mut self, now: u64) {
        self.offsets.clear();
        for start in self.starts.values_mut() {
            start.at = now;
        }
    }

    fn elapsed(&self, key: Key, now: u64) -> u64 {
        now.saturating_sub(self.starts.get(&key).map_or(0, |o| o.at))
    }

    pub(super) fn retime(&mut self, key: Key, now: u64, rhythm: Rhythm, old: Bpm, new: Bpm) {
        if old == new {
            return;
        }
        let elapsed = hold::ticks(self.elapsed(key, now));
        let previous = self.offsets.remove(&key);
        if let Some(adjusted) = rhythm.retime(elapsed, old, new, previous) {
            self.offsets.insert(key, adjusted);
        }
    }

    pub(super) fn inherit(
        &mut self,
        old: &Self,
        now: u64,
        sync: Option<u64>,
        unchanged: impl Fn(&Key, bool) -> bool,
    ) {
        self.offsets.clear();
        for (key, start) in &mut self.starts {
            start.at = match old.starts.get(key) {
                Some(o)
                    if ((sync.is_none() && !start.effect_recall)
                        || (o.ordinal == start.ordinal
                            && o.effect_recall == start.effect_recall))
                        && unchanged(key, o.ordinal == start.ordinal) =>
                {
                    if let Some(&offset) = old.offsets.get(key) {
                        self.offsets.insert(*key, offset);
                    }
                    o.at
                }
                _ => sync.unwrap_or(now),
            };
        }
    }

    pub(super) fn pair(&mut self, id: u16, at: u64) {
        let (a, b) = ((id, "PAN"), (id, "TILT"));
        if matches!((self.starts.get(&a),self.starts.get(&b)),(Some(x),Some(y)) if x.at != y.at) {
            self.offsets.remove(&a);
            self.offsets.remove(&b);
            self.starts.get_mut(&a).unwrap().at = at;
            self.starts.get_mut(&b).unwrap().at = at;
        }
    }
}

#[derive(Default)]
pub(super) struct Audition {
    steps: [u8; 2],
    // Common wall-clock origin of future FREE assignments in direct only.
    pub(super) sync: Option<u64>,
    generation: u64,
    // Successful CLEAR events, reconstructed from the ordinary journal.
    clears: [u64; 2],
}

impl Audition {
    pub(super) fn stepping(&self) -> bool {
        self.steps[0] != 0
    }

    fn reset(&mut self, blind: bool) {
        self.steps[usize::from(blind)] = 0;
        if !blind {
            self.sync = None;
        }
    }

    pub(super) fn clear(&mut self, blind: bool) {
        let n = usize::from(blind);
        self.clears[n] = self.clears[n].saturating_add(1);
        if self.steps[n] != 0 || (!blind && self.sync.is_some()) {
            self.generation = self.generation.saturating_add(1);
        }
        self.reset(blind);
    }

    pub(super) fn inherit(&mut self, old: &Self) {
        // Carry only *current* controls. Undoing CLEAR cannot resurrect them.
        self.steps = old.steps;
        self.sync = old.sync;
        self.generation = old.generation;
        for blind in [false, true] {
            let i = usize::from(blind);
            if self.clears[i] != old.clears[i] {
                self.reset(blind);
            }
        }
        if self.steps != old.steps || self.sync != old.sync {
            self.generation = self.generation.saturating_add(1);
        }
    }
}

fn decimal(word: &str) -> Option<u64> {
    if word.len() > 20
        || (word != "0" && word.starts_with('0'))
        || !word.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    word.parse().ok()
}

enum Edit {
    Step(u8),
    Sync(bool),
    Off,
}

impl Engine {
    // This is deliberately NOT a branch of apply(). Only local desk requests
    // may change audition. Macros, remote bindings and peers cannot arm it.
    pub fn program_clock(&mut self, line: &str, revision: u64, now: u64) -> Result<String> {
        if line.len() > 112 || !line.is_ascii() {
            return Err("PROGCLOCK #0 requête incorrecte".into());
        }
        let mut words = line.split(' ');
        if words.next() != Some("PROGCLOCK") {
            return Err("PROGCLOCK #0 commande attendue".into());
        }
        let tag = words
            .next()
            .and_then(decimal)
            .filter(|&n| n != 0)
            .ok_or("PROGCLOCK #0 numéro invalide")?;
        let error = |reason: &str| format!("PROGCLOCK #{tag} {reason}");
        let blind = self.blind;
        let index = usize::from(blind);
        let state = &mut self.audition;
        if let Some(rev) = words.next() {
            if revision == u64::MAX || decimal(rev) != Some(revision) {
                return Err(error("révision périmée"));
            }
            if words.next().and_then(decimal) != Some(state.generation) {
                return Err(error("commande périmée"));
            }
            if words.next() != Some(if blind { "BLIND" } else { "LIVE" }) {
                return Err(error("espace du programmeur modifié"));
            }
            let edit = match (words.next(), words.next(), words.next()) {
                (Some("STEP"), Some("OFF"), None) => Edit::Step(0),
                (Some("STEP"), Some(number), None) => {
                    let n = decimal(number)
                        .filter(|n| (1..=64).contains(n))
                        .ok_or_else(|| error("pas de 1 à 64 ou OFF attendu"))?;
                    Edit::Step(n as u8)
                }
                (Some("SYNC"), Some(action @ ("ON" | "OFF")), None) => {
                    if blind {
                        return Err(error("Sync réservé au direct"));
                    }
                    Edit::Sync(action == "ON")
                }
                (Some("OFF"), None, None) => Edit::Off,
                _ => return Err(error("STEP, SYNC ou OFF attendu")),
            };
            let next = state
                .generation
                .checked_add(1)
                .ok_or_else(|| error("génération épuisée"))?;
            match edit {
                Edit::Step(n) => state.steps[index] = n,
                Edit::Sync(true) => {
                    state.sync.get_or_insert(now);
                }
                Edit::Sync(false) => state.sync = None,
                Edit::Off => state.reset(blind),
            }
            state.generation = next;
        }
        Ok(format!(
            "PROGCLOCK #{tag} revision={revision} generation={} blind={} step={} sync={} live_step={} live_sync={}",
            state.generation,u8::from(blind),state.steps[index],u8::from(!blind && state.sync.is_some()),
            state.steps[0],u8::from(state.sync.is_some())))
    }

    // Only programmer reads pass here. Playback, executor pulses, recipe
    // targets and the TC/shared speed clocks retain their native time axis.
    pub(super) fn program_level(&self, key: Key, value: Value, now: u64, blind: bool) -> u16 {
        let step = self.audition.steps[usize::from(blind)];
        if step != 0 {
            match value {
                Value::Effect(effect) => return effect.step_level(step),
                Value::Pattern(id, ..) => return self.patterns[&id].step_level(step) as u16,
                _ => {}
            }
        }
        let elapsed = if blind {
            0
        } else {
            self.effect_start.elapsed(key, now)
        };
        if !blind && matches!(value, Value::Effect(_) | Value::Pattern(..)) {
            if let Some(&offset) = self.effect_start.offsets.get(&key) {
                let ticks = hold::ticks(elapsed);
                match value {
                    Value::Effect(wave) => return wave.sample_offset(ticks, Some(offset)),
                    Value::Pattern(n, phase, clock) if clock.master == Master::Free => {
                        return self.pattern_level(n, phase.angle, clock, ticks, now, Some(offset))
                            as u16
                    }
                    _ => (),
                }
            }
        }
        self.resolve(value, elapsed, now)
    }

    pub(super) fn program_delta(&self, key: Key, value: Adjustment, now: u64, blind: bool) -> i32 {
        let mut elapsed = 0;
        if let Adjustment::Pattern(id, phase, clock) = value {
            let step = self.audition.steps[usize::from(blind)];
            if step != 0 {
                return self.patterns[&id].step_level(step);
            }
            if !blind && clock.master == Master::Free {
                elapsed = self.layers.effect_start.elapsed(key, now);
                if let Some(&offset) = self.layers.effect_start.offsets.get(&key) {
                    return self.pattern_level(
                        id,
                        phase.angle,
                        clock,
                        hold::ticks(elapsed),
                        now,
                        Some(offset),
                    );
                }
            }
        }
        self.signed_value(value, elapsed, now)
    }
}
