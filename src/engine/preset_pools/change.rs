//! Single pool edits on a detached show. Only the resolved POOLCASE record
//! enters the journal. The wire tag and current revision never do.
use super::*;

/// Local to one replay, never attached to an Engine, Journal or editor. For
/// each requested bank retain at most one script position per literal slot.
#[derive(Default)]
pub(crate) struct PoolTargets {
    slots: Map<Bank, Map<u16, (u16, usize)>>,
    patterns: Option<BTreeSet<u16>>,
    next_pattern: Option<u16>,
}

impl PoolTargets {
    pub(super) fn check_slot(
        &mut self,
        macros: &Map<u16, String>,
        bank: Bank,
        slot: u16,
    ) -> Result<()> {
        if macros.is_empty() {
            return Ok(());
        }
        let targets = self.slots.entry(bank).or_insert_with(|| {
            let mut targets = Map::new();
            for (&number, body) in macros {
                for (i, step) in body.split(" ; ").enumerate() {
                    if let Some(id) = macro_target(bank, step) {
                        targets.entry(id).or_insert((number, i + 1));
                    }
                }
            }
            targets
        });
        if let Some((number, action)) = targets.get(&slot) {
            return Err(format!(
                "case {slot} visée par la macro {number}, action {action}, modifier la macro d’abord"
            ));
        }
        Ok(())
    }

    // A replay only adds M slots. The cursor and literal macro references
    // are invalidated together on every MACRO and UNMACRO, before any use.
    pub(super) fn free_pattern(
        &mut self,
        macros: &Map<u16, String>,
        patterns: &Map<u16, crate::pattern::Pattern>,
    ) -> Result<u16> {
        let reserved = self.patterns.get_or_insert_with(|| {
            macros
                .values()
                .flat_map(|body| body.split(" ; "))
                .filter_map(|step| {
                    let mut words = step.split(' ');
                    match words.next()? {
                        "PATTERN" => words.next()?,
                        "CYCLE" => words.nth(1)?,
                        _ => return None,
                    }
                    .parse::<u16>()
                    .ok()
                })
                .collect()
        });
        let free = (1..=self.next_pattern.unwrap_or(u16::MAX))
            .rev()
            .find(|n| !patterns.contains_key(n) && !reserved.contains(n))
            .ok_or("aucun motif M libre pour le Phaser")?;
        self.next_pattern = Some(free - 1);
        Ok(free)
    }
}

struct Change {
    bank: Bank,
    source: u16,
    destination: Option<u16>,
    operation: &'static str,
}

impl Change {
    fn parse(line: &str) -> Option<Self> {
        if line.len() > 27 {
            return None;
        }
        let mut fields = line.strip_prefix("POOLCASE ")?.split(' ');
        let bank = match fields.next()? {
            "H" => Bank::Group,
            "P" => Bank::Preset,
            "C" => Bank::Color,
            "G" => Bank::Palette,
            "E" => Bank::Effect,
            _ => return None,
        };
        let source = positive(fields.next()?)?;
        let (operation, destination) = match fields.next()? {
            "COPY" => ("COPY", Some(positive(fields.next()?)?)),
            "MOVE" => ("MOVE", Some(positive(fields.next()?)?)),
            "DELETE" => ("DELETE", None),
            _ => return None,
        };
        if fields.next().is_some() || destination == Some(source) {
            return None;
        }
        Some(Self {
            bank,
            source,
            destination,
            operation,
        })
    }

    fn removes(&self) -> bool {
        self.operation != "COPY"
    }

    // Active macros contain literal addresses, not links. Neither silently
    // break a reference nor fill a previously empty target of a macro.
    fn check_macros(&self, macros: &Map<u16, String>, cache: &mut PoolTargets) -> Result<()> {
        for slot in [self.removes().then_some(self.source), self.destination]
            .into_iter()
            .flatten()
        {
            cache.check_slot(macros, self.bank, slot)?;
        }
        Ok(())
    }
}

// Operands of the existing BATCH allowlist. Macro numbers, playback groups,
// grid distribution counts, offsets, cue numbers and fixture IDs are unrelated.
fn macro_target(bank: Bank, step: &str) -> Option<u16> {
    let mut words = step.split(' ');
    let verb = words.next()?;
    let raw = match (bank, verb) {
        (Bank::Group, "GROUP" | "STOREGROUP" | "INHIBIT") | (Bank::Preset, "PRESET" | "USE") => {
            words.next()?
        }
        (Bank::Group, "RECIPE") => words.nth(1)?,
        (Bank::Preset, "RECIPE") | (Bank::Group, "ROW") => words.nth(2)?,
        (Bank::Preset, "ROW") => words.nth(3)?,
        (Bank::Group, "GRID") => step.rsplit_once(" ONLY GROUP ")?.1,
        (_, "LABEL") => match (bank, words.next()?) {
            (Bank::Group, "GROUP")
            | (Bank::Color, "COLORPRESET")
            | (Bank::Palette, "PALETTE")
            | (Bank::Effect, "EFFECT") => words.next()?,
            (Bank::Preset, "PRESET") => words.next()?.rsplit('.').next()?,
            _ => return None,
        },
        _ => return None,
    };
    // Historical scripts accept a '+' or leading zeroes for ordinary IDs.
    raw.parse().ok()
}

impl Engine {
    fn pool_slot_present(&self, bank: Bank, slot: u16) -> bool {
        match bank {
            Bank::Group => self.groups.contains_key(&slot),
            Bank::Preset => self.preset_occupied(slot),
            Bank::Color => self.colors.contains_key(&slot),
            Bank::Palette => self.palettes.contains_key(&slot),
            Bank::Effect => self.pool_effects.contains_key(&slot),
        }
    }

    fn check_pool_slots(&self, change: &Change) -> Result<()> {
        if self.blind {
            return Err("édition de case réservée au direct".into());
        }
        let bank = change.bank;
        let source = change.source;
        if !self.pool_slot_present(bank, source)
            || (bank == Bank::Palette && self.pool_palette_attributes(source).is_none())
        {
            return Err("case source absente de cette banque".into());
        }
        let Some(dest) = change.destination else {
            return Ok(());
        };
        let color = |id| self.named_preset(&format!("4.{id}")).is_ok();
        let in_colors =
            matches!(bank, Bank::Color | Bank::Palette) || (bank == Bank::Preset && color(source));
        if self.pool_slot_present(bank, dest)
            || (in_colors
                && (color(dest)
                    || self.colors.contains_key(&dest)
                    || self.palettes.contains_key(&dest)))
        {
            return Err(format!("case de destination {dest} occupée"));
        }
        Ok(())
    }

    fn change_group(&mut self, change: &Change) -> Result<()> {
        let source = change.source;
        if change.removes() {
            self.transfer_inhibitor(source, change.destination)?;
            for (&sid, sequence) in &mut self.mixer.sequences {
                for (&cue, item) in &mut sequence.cues {
                    for (&index, row) in &mut item.recipes {
                        if row.group == source {
                            row.group = change.destination.ok_or_else(|| {
                                format!("groupe utilisé par la recette {sid}:{cue}, ligne {index}")
                            })?;
                        }
                    }
                }
            }
        }
        if let Some(dest) = change.destination {
            let ids = self.groups[&source].clone();
            self.groups.insert(dest, ids);
            self.grids.insert(dest, self.grids[&source].clone());
        }
        if change.removes() {
            self.grids.remove(&source);
            self.groups.remove(&source);
        }
        Ok(())
    }

    pub(crate) fn pool_operation(line: &str) -> Result<&'static str> {
        Change::parse(line)
            .map(|change| change.operation)
            .ok_or("banque, source et opération de case incorrectes".into())
    }

    /// Only a detached journal candidate or replay may enter here. On error
    /// the candidate is discarded, never merged into the live engine.
    pub(crate) fn apply_pool_record(
        &mut self,
        line: &str,
        macros: &Map<u16, String>,
        cache: &mut PoolTargets,
    ) -> Result<()> {
        let change =
            Change::parse(line).ok_or("banque, source et opération de case incorrectes")?;
        self.check_pool_slots(&change)?;
        change.check_macros(macros, cache)?;
        let bank = change.bank;
        let source = change.source;
        let name = self.pool_names.get(&(bank, source)).cloned();
        match bank {
            Bank::Group => self.change_group(&change)?,
            Bank::Effect => {
                // A recalled E card has already materialized independent M
                // patterns. Neither the programmer nor cues refer to the E slot.
                if let Some(dest) = change.destination {
                    if !change.removes() && self.pool_effects.len() >= super::effect::MAX_CARDS {
                        return Err("banque d’effets pleine".into());
                    }
                    self.pool_effects
                        .insert(dest, self.pool_effects[&source].clone());
                }
                if change.removes() {
                    self.pool_effects.remove(&source);
                }
            }
            Bank::Preset if self.dim_phasers.contains_key(&source) => {
                if let Some(dest) = change.destination {
                    self.dim_phasers
                        .insert(dest, self.dim_phasers[&source].clone());
                }
                if change.removes() {
                    self.dim_phasers.remove(&source);
                }
            }
            Bank::Preset => {
                self.change_pool_preset(source, change.destination, change.removes())?
            }
            Bank::Color => {
                if let Some(dest) = change.destination {
                    self.colors.insert(dest, self.colors[&source]);
                }
                if change.removes() {
                    self.colors.remove(&source);
                }
            }
            Bank::Palette => {
                self.change_pool_palette(source, change.destination, change.removes())?
            }
        }
        if let Some(dest) = change.destination {
            // A deleted or historically relinked entry must never name its successor.
            self.pool_names.remove(&(bank, dest));
            if let Some(name) = name {
                self.pool_names.insert((bank, dest), name);
            }
        }
        if change.removes() {
            self.pool_names.remove(&(bank, source));
        }
        self.pool_edits += 1;
        Ok(())
    }

    /// Ordinary engine replacement intentionally retires transient contacts
    /// and overrides. A case edit (including Undo or Redo) must not release
    /// an operator's active control. Inspect only at the publication boundary.
    pub fn check_pool_transition(&mut self, live: &Self, now: u64) -> Result<()> {
        self.check_implicit_color(live, now)?;
        let case_edit = self.pool_edits != live.pool_edits;
        if !case_edit && self.preset_batches == live.preset_batches {
            return Ok(());
        }
        if live.desk.pulse_count(now) != 0 || live.remote.pulse_count(now) != 0 {
            return Err("relâcher Flash, Solo ou Temp avant l’édition de case".into());
        }
        if live.overrides.active_at(now) {
            return Err("retirer les maintiens ou le repérage avant l’édition de case".into());
        }
        if case_edit {
            self.check_pool_deletions(live)?;
        }
        Ok(())
    }
}
