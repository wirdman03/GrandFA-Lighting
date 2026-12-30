//! A G recall expands to P numbers. Change those definitions in place so
//! links, local offsets and detached copies keep their original meaning.
use super::*;

struct Replacement {
    old: StoredColor,
    new: Levels,
    implicit: bool,
}

impl Replacement {
    fn changed(&self, i: usize) -> bool {
        self.old.levels[i] != self.new[i]
    }

    fn index(&self, slot: u16) -> Option<usize> {
        self.old.slots[..self.old.mode.attrs().len()]
            .iter()
            .position(|&p| p == slot)
    }

    fn check_sharing(&self, catalog: &Catalog, id: u16) -> Result<()> {
        for (&other, members) in catalog {
            if other == id {
                continue;
            }
            // Any indirect use must have a direct incoming edge to G or
            // one of the changed P. An unchanged component may be shared.
            for &member in members {
                match member {
                    Member::Nested(g) if g == id => {
                        return Err(format!("G{id} est aussi utilisée par la palette G{other}"));
                    }
                    Member::Preset(p, _) if self.index(p).is_some_and(|i| self.changed(i)) => {
                        return Err(format!("P{p} partagé avec la palette G{other}"));
                    }
                    _ => {}
                }
            }
        }
        Ok(())
    }

    fn record(&self) -> String {
        // Historical PRESETLOT verifies the previous definition as well as
        // the new level. Canonical order is by P even for hand-built G.
        let mut items = Map::new();
        for (i, attr) in self.old.mode.attrs().iter().enumerate() {
            if self.changed(i) {
                let slot = self.old.slots[i];
                let (old, new) = (self.old.levels[i], self.new[i]);
                items.insert(slot, format!("V:{slot}:ABS:{attr}:{old}:{new}"));
            }
        }
        format!(
            "PRESETLOT {}",
            items.into_values().collect::<Vec<_>>().join(",")
        )
    }

    fn summary(&self, engine: &Engine, id: u16) -> String {
        // Count stored references. Recipe rows and their cooked values are
        // independent declarations. Multiple rows and emitters in one cue
        // still contribute only one to the count of distinct cues.
        let mut links = [0u64; color::EMITTERS.len()];
        let mut cues = 0u64;
        let mut visit = |slot| {
            let Some(i) = self.index(slot) else {
                return false;
            };
            links[i] += 1;
            self.changed(i)
        };
        for value in engine
            .programmer
            .values()
            .chain(engine.other_programmer.values())
        {
            if let Value::Preset(p, _) = value {
                visit(*p);
            }
        }
        for seq in engine.mixer.sequences.values() {
            for cue in seq.cues.values() {
                let mut affected = false;
                for value in cue.values.values() {
                    if let Value::Preset(p, _) = value {
                        affected |= visit(*p);
                    }
                }
                for row in cue.recipes.values().filter(|r| !r.relative) {
                    affected |= visit(row.preset);
                }
                if let Some(cooked) = &cue.cooked {
                    for (&(_, relative), &(p, _)) in &cooked.0 {
                        if !relative {
                            affected |= visit(p);
                        }
                    }
                }
                cues += u64::from(affected);
            }
        }
        let mut details = String::new();
        let mut changes = 0;
        let mut total = 0;
        for (i, attr) in self.old.mode.attrs().iter().enumerate() {
            if self.changed(i) {
                changes += 1;
                total += links[i];
            }
            write!(
                details,
                " {attr}@{}@{}@{}@{}",
                self.old.slots[i], self.old.levels[i], self.new[i], links[i]
            )
            .unwrap();
        }
        format!(
            "G{id} mode={} changes={changes} links={total} cues={cues}{details}",
            self.old.mode.name()
        )
    }
}

impl Engine {
    fn replacement(&self, id: u16) -> Result<Replacement> {
        if self.blind || self.program_muted {
            return Err(
                "quitter Blind, le remplacement modifierait les cues liées en direct".into(),
            );
        }
        if !self.palettes.contains_key(&id) {
            return Err(format!("palette G{id} absente"));
        }
        let (expansion, mode) = self
            .pool_expansion(id)
            .ok_or_else(|| format!("palette G{id} additive RGB absolue requise"))?;
        if expansion.depth != 1 || expansion.leaves.iter().any(|l| l.delta != 0) {
            return Err(format!(
                "G{id} doit contenir des presets directs sans décalage"
            ));
        }
        let mut old = StoredColor {
            mode,
            slots: [0; color::EMITTERS.len()],
            levels: Levels::default(),
        };
        // pool_expansion proved exact, distinct absolute emitter identities.
        for leaf in expansion.leaves {
            let index = mode
                .attrs()
                .iter()
                .position(|&a| a == leaf.definition.attr)
                .unwrap();
            old.slots[index] = leaf.id;
            old.levels[index] = leaf.definition.value as u16;
        }
        let (_, new, implicit) = self.selected_color(Some(&old))?;
        if new == old.levels {
            return Err(format!("palette G{id} inchangée"));
        }
        let plan = Replacement { old, new, implicit };
        plan.check_sharing(&self.palettes, id)?;
        Ok(plan)
    }

    /// Inspect the detached journal only. No GO or volatile sampling enters
    /// either the summary shown to the operator or the recorded transaction.
    pub fn pool_overwrite_preview(&self, id: u16) -> Result<String> {
        Ok(self.replacement(id)?.summary(self, id))
    }

    pub(crate) fn pool_overwrite_record(&self, id: u16) -> Result<(String, bool)> {
        let plan = self.replacement(id)?;
        Ok((plan.record(), plan.implicit))
    }
}
