//! A guarded console gesture resolves to one existing journal command.
//! Static presets and DIM phaser templates share the same P namespace.
use super::*;
use std::fmt::Write;

struct Address {
    id: u16,
    family: Option<u8>,
}

impl Address {
    fn parse(text: &str) -> Result<Self> {
        let (family, number) = match text.split_once('.') {
            None => (None, text),
            Some((family @ ("1" | "2" | "3" | "4" | "5" | "6" | "7"), number)) => {
                (Some(family.as_bytes()[0] - b'0'), number)
            }
            _ => return Err("famille de preset de 1 à 7 attendue".into()),
        };
        if number.starts_with('0') || !number.bytes().all(|b| b.is_ascii_digit()) {
            return Err("numéro de preset de 1 à 65535 attendu".into());
        }
        Ok(Self {
            id: id(number)?,
            family,
        })
    }

    fn accepts(&self, attr: &str) -> bool {
        let Some(family) = self.family else {
            return true;
        };
        family
            == match attr {
                "DIM" => 1,
                "PAN" | "TILT" => 2,
                "GOBO" | "GOBOROT" | "GOBO2" | "GOBOROT2" => 3,
                "R" | "G" | "B" | "W" | "A" | "LIME" | "UV" | "C" | "M" | "Y" | "CTO" | "CTB"
                | "CCT" | "COLOR" | "COLOR2" => 4,
                "IRIS" | "FROST" | "PRISM" | "PRISMROT" | "STROBE" | "SHUTTER" => 5,
                "ZOOM" | "FOCUS" => 6,
                "CONTROL" => 7,
                _ => return false,
            }
    }
}

impl Engine {
    pub(super) fn named_preset(&self, address: &str) -> Result<u16> {
        let target = Address::parse(address)?;
        let attr = if self.dim_phasers.contains_key(&target.id) {
            "DIM"
        } else {
            self.preset_info(target.id)?.attr
        };
        if !target.accepts(attr) {
            return Err("mauvaise famille de preset".into());
        }
        Ok(target.id)
    }

    // A bare preset selects the compatible patch, even with a prior
    // selection. Preserve gaps and bound the resolved journal line.
    fn preset_selection(&self, attr: &str) -> Result<String> {
        Self::pool_selection(
            self.patch
                .iter()
                .filter(|(_, f)| f.profile.width(attr).is_some())
                .map(|(&i, _)| i),
        )
    }

    fn pool_selection(ids: impl Iterator<Item = u16>) -> Result<String> {
        let mut ids = ids.peekable();
        let mut command = String::from("SELECT");
        while let Some(first) = ids.next() {
            let mut last = first;
            while let Some(i) = ids.next_if(|&i| last.checked_add(1) == Some(i)) {
                last = i;
            }
            if last - first >= 3 {
                write!(command, " {first} THRU {last}").unwrap();
            } else {
                for i in first..=last {
                    write!(command, " {i}").unwrap();
                }
            }
            if command.len() > 4096 {
                return Err(
                    "sélection de preset trop longue, sélectionner les appareils avant At Preset"
                        .into(),
                );
            }
        }
        if command == "SELECT" {
            return Err("aucun projecteur compatible avec ce preset".into());
        }
        Ok(command)
    }

    /// Resolve a click on the journal owner's review copy. With no selection
    /// the first press selects the compatible patch. On mixed selections keep
    /// the current order and narrow the selection before any value is written.
    pub fn pool_gesture(&self, kind: &str, slot: u16) -> Result<String> {
        let one;
        let attrs: &[&str] = match kind {
            // Auto-filtering would alter every subsequent rank of a chase.
            "E" => return self.pool_effect_gesture(slot),
            "H" if self.groups.contains_key(&slot) => return Ok(format!("GROUP {slot}")),
            "P" if self.dim_phasers.contains_key(&slot) => {
                if self.blind {
                    return Err("rappel de Phaser réservé au direct".into());
                }
                &["DIM"]
            }
            "P" => {
                one = [self.preset_info(slot)?.attr];
                &one
            }
            "G" => self
                .pool_palette_attributes(slot)
                .ok_or("palette additive RGB absente")?,
            "C" if self.colors.contains_key(&slot) => &[],
            _ => return Err("objet de banque absent".into()),
        };
        let fits = |fid: &u16| {
            let profile = &self.patch[fid].profile;
            if kind == "C" {
                Self::can_mix(profile)
            } else {
                Self::pool_fits(profile, attrs)
            }
        };
        if self.selection.is_empty() {
            return Self::pool_selection(self.patch.keys().copied().filter(fits));
        }
        if !self.selection.iter().all(fits) {
            return Self::pool_selection(self.selection.iter().copied().filter(fits));
        }
        Ok(match kind {
            "P" if self.dim_phasers.contains_key(&slot) => format!("POOLCYCLE {slot}"),
            "P" => format!("PRESETKEY AT {slot}"),
            "G" => format!("APPLYPALETTE {slot}"),
            "C" => format!("COLORPRESET {slot} APPLY"),
            _ => unreachable!(),
        })
    }

    fn fixed_preset(&self, target: &Address) -> Result<(&'static str, bool, i32)> {
        let mut common = None;
        for &i in &self.selection {
            let levels = self.programmer.active_for(i).map(|(a, v)| {
                (
                    a,
                    false,
                    match v {
                        Value::Level(n) => Some(i32::from(*n)),
                        _ => None,
                    },
                )
            });
            let adjustments = self.layers.programmer.active_for(i).map(|(a, v)| {
                (
                    a,
                    true,
                    match v {
                        relative::Adjustment::Fixed(n) => Some(*n),
                        _ => None,
                    },
                )
            });
            let mut items = levels
                .chain(adjustments)
                .filter(|(a, ..)| target.accepts(a));
            let (attr, relative, value) = items
                .next()
                .ok_or_else(|| format!("projecteur {i}, aucune valeur active pour ce preset"))?;
            if items.next().is_some() {
                return Err(format!(
                    "projecteur {i}, plusieurs couches actives pour ce preset"
                ));
            }
            let value = value.ok_or_else(|| {
                format!("projecteur {i}, valeur fixe requise, lien ou effet présent")
            })?;
            let item = (attr, relative, value);
            if common.is_some_and(|previous| previous != item) {
                return Err(format!(
                    "projecteur {i}, même attribut, couche et valeur requis sur toute la sélection"
                ));
            }
            common = Some(item);
        }
        common.ok_or_else(|| "sélection vide".into())
    }

    // Only program_edit, after the caller has checked the view revision.
    // Never accept PRESETKEY in Engine::apply, replay or a macro.
    pub(super) fn preset_key(&mut self, command: &str, now: u64) -> Result<String> {
        let mut tokens = command.split(' ');
        let (Some("PRESETKEY"), Some(action), Some(raw), None) =
            (tokens.next(), tokens.next(), tokens.next(), tokens.next())
        else {
            return Err("PRESETKEY exige une action et une adresse de preset".into());
        };
        let target = Address::parse(raw)?;
        let p = target.id;
        if matches!(action, "STORE" | "OVERWRITE") {
            self.require_static_slot(p)?;
            let old = self.preset_info(p).ok();
            match (action, old) {
                ("STORE", Some(_)) => {
                    return Err("preset existant, remplacement explicite requis".into())
                }
                ("OVERWRITE", None) => return Err("preset absent, utiliser Store Preset".into()),
                ("OVERWRITE", _) if self.blind => {
                    return Err("preset global, remplacement réservé au direct".into())
                }
                _ => {}
            }
            let (attr, relative, value) = self.fixed_preset(&target)?;
            if old.is_some_and(|old| old.attr != attr || old.relative != relative) {
                return Err("type et attribut du preset immuables".into());
            }
            let layer = if relative { "REL " } else { "" };
            return self.apply(&format!("PRESET {p} {layer}{attr} {value}"), now);
        }

        let select = match action {
            "SELECT" => true,
            "AT" => false,
            "TOUCH" => self.selection.is_empty(),
            _ => return Err("geste de preset inconnu".into()),
        };
        let attr = self.preset_info(p)?.attr;
        if !target.accepts(attr) {
            return Err(format!("preset {p} de type {attr}, famille incompatible"));
        }
        let line = if select {
            self.preset_selection(attr)?
        } else {
            self.check_selection(attr)?;
            format!("USE {p}")
        };
        self.apply(&line, now)
    }
}
