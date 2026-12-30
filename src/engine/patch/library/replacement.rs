//! One explicit, fully named replacement at the existing address. The
//! journal owner does the reference walk. The live boundary checks only
//! volatile state, also when an undo or redo crosses this record.
use super::*;

fn decimal(word: &str) -> Result<u16> {
    word.parse::<u16>()
        .ok()
        .filter(|&v| v != 0 && word == v.to_string())
        .ok_or_else(|| "FID, univers et adresse décimaux sans zéro initial attendus".into())
}

impl Engine {
    /// A common attribute still names the same logical 16-bit value. An
    /// absent attribute cannot be dropped just because its current value is
    /// zero, inactive, in Blind, or hidden by another cue or recipe.
    fn unused_library_key(&self, key: Key) -> Result<()> {
        let (i, attr) = key;
        let used = |who: &str| format!("projecteur {i}, {attr} encore utilisé par {who}");
        if self.programmer.contains_key(&key)
            || self.other_programmer.contains_key(&key)
            || self.layers.programmer.contains_key(&key)
            || self.layers.other.contains_key(&key)
            || self
                .program_times
                .iter()
                .any(|times| times.contains_key(&key))
            || self.offsets.contains_key(&key)
        {
            return Err(used("le programmeur direct ou aveugle"));
        }
        if self.fixtures.calibrated(&key) {
            return Err(used("une calibration ou une valeur de repos"));
        }
        for (sid, seq) in &self.mixer.sequences {
            for (n, cue) in &seq.cues {
                if cue.values.contains_key(&key)
                    || cue.adjustments.contains_key(&key)
                    || cue.times.contains_key(&key)
                    || cue.parts_by_key.contains_key(&key)
                    // A frozen result and its editable rows can disagree.
                    // Check both, including groups edited since the last cook.
                    || cue.cooked.as_ref().is_some_and(|stored| {
                        stored.0.contains_key(&(key, false)) || stored.0.contains_key(&(key, true))
                    })
                    || cue.recipes.values().any(|row| {
                        row.attr == attr && self.groups.get(&row.group).is_some_and(|g| g.contains(&i))
                    })
                {
                    return Err(used(&format!("la cue ou recette {sid}:{n}")));
                }
            }
        }
        Ok(())
    }

    fn check_library_mapping(
        &self,
        i: u16,
        old: &Profile,
        new: &Profile,
        macros: bool,
    ) -> Result<()> {
        let converting = old.virtual_dim() != new.virtual_dim();
        if old.width("DIM").is_some() != new.width("DIM").is_some()
            || crate::profiles::ATTRIBUTES.iter().any(|&a| {
                crate::profiles::additive(a) && old.width(a).is_some() != new.width(a).is_some()
            })
        {
            return Err(format!(
                "projecteur {i}, conserver le gradateur logique et les mêmes émetteurs de couleur"
            ));
        }
        if converting && self.fixtures.cell_member(i) {
            return Err(format!(
                "projecteur {i}, dissocier les cellules avant de changer de gradateur"
            ));
        }
        for &attr in crate::profiles::ATTRIBUTES {
            let Some(width) = old.width(attr) else {
                continue;
            };
            let key = (i, attr);
            let next = new.width(attr);
            if (self.video.contains_key(&key) || self.bus.contains(&key))
                && (converting || next != Some(width))
            {
                return Err(format!(
                    "projecteur {i}, retirer l’entrée vidéo liée à {attr}"
                ));
            }
            if next.is_none() {
                self.unused_library_key(key)?;
                // A macro can choose its targets at execution time, even
                // indirectly via a group, a preset or the current selection.
                if macros {
                    return Err(format!(
                        "suppression de {attr} impossible avec des macros dans le spectacle"
                    ));
                }
            }
        }
        Ok(())
    }

    fn replace_library_mode(&mut self, row: &str, macros: bool) -> Result<()> {
        let (location, body) = row.split_once('!').ok_or("fiche L1 complète attendue")?;
        let mut fields = location.split(':');
        let (Some(fid), Some(universe), Some(start), Some(mode), None) = (
            fields.next(),
            fields.next(),
            fields.next(),
            fields.next(),
            fields.next(),
        ) else {
            return Err("une seule fiche FID:univers:adresse:profil attendue".into());
        };
        let i = decimal(fid)?;
        let old = self
            .patch
            .get(&i)
            .ok_or_else(|| format!("projecteur {i} absent"))?;
        if (decimal(universe)?, usize::from(decimal(start)?) - 1) != old.address() {
            return Err(format!(
                "adresse du projecteur {i} modifiée, relire le patch"
            ));
        }
        if self.scenery.items.contains_key(&i) {
            return Err(format!(
                "projecteur {i} lié à une description de scène importée"
            ));
        }
        let library = Library::parse(body)?;
        if old
            .library
            .as_ref()
            .is_some_and(|info| info.label() != library.label())
        {
            return Err(format!("conserver le nom du projecteur {i}"));
        }
        if old.profile.token() == mode && old.library_body() == Some(body) {
            return Err(format!("projecteur {i}, fiche et mode inchangés"));
        }
        let profile = Profile::parse(mode)?;
        self.check_library_mapping(i, &old.profile, &profile, macros)?;
        let fixture = Fixture {
            universe: old.universe,
            start: old.start,
            profile: Arc::new(profile),
            library: Some(library),
        };
        self.publish_patch(true, Map::from([(i, fixture)]), Map::new())
    }

    pub(crate) fn apply_fixture_record(
        &mut self,
        record: &str,
        macros: &Map<u16, String>,
    ) -> Result<()> {
        if self.blind {
            return Err("revenir en direct avant de modifier le patch".into());
        }
        if let Some(row) = record.strip_prefix("LIBMODE ") {
            self.replace_library_mode(row, !macros.is_empty())?;
        } else if let Some(fid) = record.strip_prefix("FIXDELETE ") {
            self.delete_fixture(decimal(fid)?, macros)?;
        } else {
            return Err("fiche ou projecteur à retirer attendu".into());
        }
        self.fixture_edits += 1;
        Ok(())
    }

    /// Hot edits are extensions or truncations of a single history. Cold
    /// loads reset the editor's baseline even when the counts coincide.
    pub fn fixture_edits(&self) -> usize {
        self.fixture_edits
    }

    pub fn check_fixture_transition(&self, live: &Self, now: u64) -> Result<()> {
        if self.fixture_edits == live.fixture_edits {
            return Ok(());
        }
        if live.blind || self.blind {
            return Err("revenir en direct avant de modifier le patch".into());
        }
        if !live.timeline.stopped() || live.mixer.sequences.values().any(|s| s.live.is_some()) {
            return Err("arrêter les séquences et le timecode avant de modifier le patch".into());
        }
        if live.releasing(now) || !live.program_moves.quiet(now) {
            return Err("attendre la fin des fondus avant de modifier le patch".into());
        }
        if live.desk.pulse_count(now) != 0
            || live.remote.pulse_count(now) != 0
            || live.overrides.active_at(now)
        {
            return Err(
                "relâcher Flash, Solo, Temp, maintiens et repérage avant de modifier le patch"
                    .into(),
            );
        }
        Ok(())
    }
}
