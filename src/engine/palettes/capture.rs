//! A capture resolves live programmer literals once, on the editor's copy.
//! Replay installs only the explicit slots and levels in the journal.
mod overwrite;
use super::*;
use crate::profiles::additive;

// Indexed in ColorMode::attrs() order, independent of both fixture patch
// order and the order in which a palette's members were originally entered.
struct StoredColor {
    mode: ColorMode,
    slots: [u16; color::EMITTERS.len()],
    levels: Levels,
}

fn color_attribute(attr: &str) -> bool {
    additive(attr)
        || matches!(
            attr,
            "C" | "M" | "Y" | "CTO" | "CTB" | "CCT" | "COLOR" | "COLOR2"
        )
}

fn decimal(raw: &str) -> Result<u16> {
    raw.parse::<u16>()
        .ok()
        .filter(|n| n.to_string() == raw)
        .ok_or_else(|| "entier canonique de 0 à 65535 attendu".into())
}

impl Engine {
    fn vacant_color(&self, id: u16) -> Result<()> {
        if self.blind {
            return Err("capture de couleur réservée au direct".into());
        }
        if id == 0 {
            return Err("numéro de palette de 1 à 65535 attendu".into());
        }
        // A non-color palette is invisible in the color pool, but still owns G.
        if self.palettes.contains_key(&id) {
            return Err(format!("palette G{id} déjà occupée"));
        }
        if self.colors.contains_key(&id) || self.named_preset(&format!("4.{id}")).is_ok() {
            return Err(format!("case couleur {id} déjà occupée"));
        }
        if self.palettes.len() >= MAX_PALETTES {
            return Err("128 palettes au maximum".into());
        }
        Ok(())
    }

    fn free_component(&self, id: u16, slot: u16) -> bool {
        slot != id && !self.preset_occupied(slot)
    }

    fn component_block(&self, id: u16, width: usize) -> Result<u16> {
        let mut free = 0;
        for slot in (1..=u16::MAX).rev() {
            if self.free_component(id, slot) {
                free += 1;
                if free == width {
                    return Ok(slot);
                }
            } else {
                free = 0;
            }
        }
        Err(format!("aucun bloc libre de {width} presets consécutifs"))
    }

    fn active_color(
        &self,
        fid: u16,
        old: Option<&StoredColor>,
    ) -> Result<(ColorMode, Levels, bool)> {
        let profile = self.fixture_profile(fid).ok_or("projecteur absent")?;
        let mode = ColorMode::from_attrs(
            profile
                .channels()
                .iter()
                .map(|c| c.name)
                .filter(|a| additive(a)),
        )
        .ok_or_else(|| format!("projecteur {fid}, émetteurs R G B requis"))?;
        if let Some(source) = old.filter(|c| c.mode != mode) {
            return Err(format!(
                "projecteur {fid} en {}, mêmes émetteurs que la palette {} requis",
                mode.name(),
                source.mode.name()
            ));
        }
        let mut levels = Levels::default();
        let mut explicit = 0;
        for channel in profile.channels() {
            let attr = channel.name;
            if !color_attribute(attr) {
                continue;
            }
            let key = (fid, attr);
            if self.layers.programmer.contains_key(&key) || self.offsets.contains_key(&key) {
                return Err(format!("projecteur {fid}, correction relative sur {attr}"));
            }
            let value = self.programmer.get(&key);
            let Some(index) = mode.attrs().iter().position(|&name| name == attr) else {
                if value.is_some() {
                    return Err(format!(
                        "projecteur {fid}, couleur non additive programmée sur {attr}"
                    ));
                }
                continue;
            };
            match value {
                Some(Value::Level(level)) if self.programmer.marker(&key) == 1 => {
                    levels[index] = *level;
                    explicit += 1;
                }
                // A recalled swatch may have been edited one emitter at a
                // time. Keep its own active, unshifted links exactly as read.
                Some(Value::Preset(p, 0)) if old.is_some() && self.programmer.marker(&key) == 1 => {
                    let source = old
                        .filter(|c| c.slots[index] == *p)
                        .ok_or_else(|| format!("projecteur {fid}, lien vers P{p} sur {attr}"))?;
                    levels[index] = source.levels[index];
                    explicit += 1;
                }
                Some(Value::Level(_)) => {
                    return Err(format!("projecteur {fid}, niveau inactif sur {attr}"))
                }
                Some(_) => return Err(format!("projecteur {fid}, lien ou effet sur {attr}")),
                None => {
                    // Never infer zero from a dimmed or calibrated frame. A
                    // bound input could change while the editor stages the G.
                    if old.is_some_and(|c| c.levels[index] != 0)
                        || self.home(key) != 0
                        || self.correct(key, 0) != 0
                        || self.video.contains_key(&key)
                        || self.bus.contains(&key)
                    {
                        return Err(format!("projecteur {fid}, programmer explicitement {attr}"));
                    }
                }
            }
        }
        if explicit == 0 {
            return Err(format!(
                "projecteur {fid}, au moins un émetteur actif requis"
            ));
        }
        Ok((mode, levels, explicit < mode.attrs().len()))
    }

    fn selected_color(&self, old: Option<&StoredColor>) -> Result<(ColorMode, Levels, bool)> {
        let (&head, rest) = self.selection.split_first().ok_or("sélection vide")?;
        let (mode, levels, mut implicit) = self.active_color(head, old)?;
        let width = mode.attrs().len();
        if self.selection.len() > MAX_WRITES / width {
            return Err("sélection trop grande pour rappeler cette palette".into());
        }
        for &fid in rest {
            let (other, values, absent) = self.active_color(fid, old)?;
            if mode != other || values != levels {
                return Err(format!(
                    "projecteur {fid}, mêmes émetteurs et mêmes niveaux additifs requis"
                ));
            }
            implicit |= absent;
        }
        Ok((mode, levels, implicit))
    }

    /// Stage the literal values on the journal owner. Volatile drivers are
    /// checked separately against the live engine at publication, not replay.
    pub fn capture_plan(&self, id: u16) -> Result<(String, bool)> {
        self.vacant_color(id)?;
        let (mode, levels, implicit) = self.selected_color(None)?;
        Ok((
            self.color_record(id, mode, &levels[..mode.attrs().len()])?,
            implicit,
        ))
    }

    pub fn capture_color(&self, id: u16) -> Result<String> {
        let (record, implicit) = self.capture_plan(id)?;
        if implicit {
            self.check_color_rest(0)?;
        }
        Ok(record)
    }

    pub fn stage_implicit_color(&mut self, implicit: bool) {
        self.capture_implicit = implicit;
    }

    pub(in crate::engine) fn check_implicit_color(&mut self, live: &Self, now: u64) -> Result<()> {
        if self.capture_implicit {
            live.check_color_rest(now)?;
            self.capture_implicit = false;
        }
        Ok(())
    }

    fn check_color_rest(&self, now: u64) -> Result<()> {
        // No sampling: a delayed cue owns its channel even if its output
        // happens to be zero now. Bound searches on the publisher.
        if self.releasing(now) {
            return Err("retrait en cours, programmer tous les émetteurs ou attendre".into());
        }
        let mut budget = 4096usize;
        let mut check = |play: Option<&mixer::Playback>| -> Result<()> {
            for &fid in &self.selection {
                if budget < color::EMITTERS.len() {
                    return Err("trop de sources à vérifier, programmer tous les émetteurs".into());
                }
                budget -= color::EMITTERS.len();
                let profile = &self.patch[&fid].profile;
                for attr in color::EMITTERS {
                    let key = (fid, attr);
                    let driven = match play {
                        Some(p) => p.tracks.contains_key(&key) || p.changes.contains_key(&key),
                        None => self.overrides.value(key, now).is_some(),
                    };
                    if driven
                        && profile.width(attr).is_some()
                        && !self.programmer.contains_key(&key)
                    {
                        return Err(format!(
                            "projecteur {fid}, {attr} piloté, programmer sa valeur explicitement"
                        ));
                    }
                }
            }
            Ok(())
        };
        if self.overrides.active_at(now) {
            check(None)?;
        }
        for play in self
            .mixer
            .sequences
            .values()
            .filter_map(|s| s.live.as_ref())
        {
            check(Some(play))?;
        }
        Ok(())
    }

    /// Allocate one new G and its P slots without reading from the programmer.
    /// Three levels leave W alone on recall. A fourth level, even zero, sets W.
    pub fn plan_color(&self, id: u16, levels: &[u16]) -> Result<String> {
        self.vacant_color(id)?;
        let name = match levels.len() {
            3 => "RGB",
            4 => "RGBW",
            _ => return Err("trois niveaux RGB ou quatre niveaux RGBW attendus".into()),
        };
        self.color_record(id, ColorMode::parse(name).unwrap(), levels)
    }

    fn color_record(&self, id: u16, mode: ColorMode, levels: &[u16]) -> Result<String> {
        let first = self.component_block(id, levels.len())?;
        let mut line = format!("PALETTE {id} {} {first}", mode.name());
        for level in levels {
            write!(line, " {level}").unwrap();
        }
        Ok(line)
    }

    pub(super) fn install_color(
        &mut self,
        raw_id: &str,
        mode: &str,
        raw_first: &str,
        levels: &[&str],
    ) -> Result<()> {
        let id = decimal(raw_id)?;
        self.vacant_color(id)?;
        let first = decimal(raw_first)?;
        let attrs = ColorMode::parse(mode)
            .ok_or("mode additif RGB[W][+A][+LIME][+UV] attendu")?
            .attrs();
        let width = attrs.len();
        if first == 0 || levels.len() != width || first.checked_add(width as u16 - 1).is_none() {
            return Err(format!("bloc de {width} presets et niveaux {mode} attendu"));
        }
        let mut members = Vec::with_capacity(width);
        let mut definitions = Vec::with_capacity(width);
        for (i, &word) in levels.iter().enumerate() {
            let slot = first + i as u16;
            if !self.free_component(id, slot) {
                return Err(format!("numéro P{slot} occupé ou réservé à la palette"));
            }
            definitions.push((slot, (attrs[i], decimal(word)?)));
            members.push(Member::Preset(slot, 0));
        }
        // New G has no parent (dangling references cannot exist). Direct,
        // distinct additive leaves always fit the native depth and member limits.
        // All fallible checks precede publication of either bank.
        self.presets.extend(definitions);
        self.palettes.insert(id, members);
        Ok(())
    }
}
