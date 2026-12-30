//! Per-assignment step timing on historical two-level PHASER values.
//! Linked CYCLE timing lives in a different model. Never rewrite a motif
//! or silently drop a linked target as a side effect of a group gesture.
use super::program_timing::{uint, Scope};
use super::*;
use crate::phaser::Slope;
use std::fmt::Write;

#[derive(Clone, Copy)]
enum Edit {
    Width(bool, Option<u16>),
    Transition([bool; 2], Option<u8>),
    Slope([bool; 2], bool, Slope),
}

impl Edit {
    fn parse(step: &str, layer: &str, raw: &str) -> Result<Self> {
        match (layer, step) {
            ("WIDTH", "1" | "2") => {
                let value = match raw {
                    "OFF" => None,
                    _ => Some(
                        uint::<u16>(raw)
                            .filter(|&n| n <= 6400)
                            .ok_or("largeur en pourcentage de battement ou OFF attendue")?,
                    ),
                };
                Ok(Self::Width(step == "2", value))
            }
            ("TRANSITION", "1" | "2" | "ALL") => {
                let value = match raw {
                    "OFF" => None,
                    _ => Some(
                        uint::<u8>(raw)
                            .filter(|&n| n <= 100)
                            .ok_or("transition de 0 à 100 % ou OFF attendue")?,
                    ),
                };
                Ok(Self::Transition([step != "2", step != "1"], value))
            }
            ("ACCEL" | "DECEL", "1" | "2" | "ALL") => {
                let slope =
                    Slope::parse(raw).ok_or("pente attendue P ou F suivi de -100 à 200, ou OFF")?;
                Ok(Self::Slope(
                    [step != "2", step != "1"],
                    layer == "DECEL",
                    slope,
                ))
            }
            _ => Err("pas 1 ou 2 attendu, ALL sauf pour WIDTH".into()),
        }
    }

    fn validate(self, wave: &Phaser) -> Result<()> {
        if let Self::Width(_, Some(n)) = self {
            let limit = u16::from(wave.beats()) * 100;
            if n > limit {
                return Err(format!(
                    "largeur supérieure à la mesure de la cible ({limit} %)"
                ));
            }
        }
        Ok(())
    }

    fn install(self, wave: &mut Phaser) {
        match self {
            Self::Width(second, n) => wave.set_step_width(second, n),
            Self::Transition(mask, n) => wave.set_step_transition(mask, n),
            Self::Slope(mask, decel, slope) => wave.set_slope(mask, decel, slope),
        }
    }
}

impl Engine {
    pub(super) fn edit_steps(&mut self, line: &str) -> Result<String> {
        const INVALID: &str = "PSTEP ABS attribut pas WIDTH|TRANSITION|ACCEL|DECEL valeur|OFF [FEATURE|FILTER liste] [ACTIVE] attendu";
        if line.len() > 512 {
            return Err(INVALID.into());
        }
        let fields: Vec<_> = line.split(' ').collect();
        let ["PSTEP", "ABS", name, step, layer, raw, tail @ ..] = fields.as_slice() else {
            return Err(INVALID.into());
        };
        let source = attr(name)?;
        let edit = Edit::parse(step, layer, raw)?;
        let scope = Scope::parse(source, tail)?;
        if scope.multi_only {
            return Err("utiliser PCSTEP pour les transitions de CYCLE".into());
        }
        self.check_selection(source)?;
        // First check every affected value, including other fixture pages.
        // A second bounded pass commits without any further validation.
        let mut any = false;
        for &id in &self.selection {
            for &name in &scope.names {
                let key = (id, name);
                if scope.active_only && self.programmer.marker(&key) != 1 {
                    continue;
                }
                match self.programmer.get(&key) {
                    Some(Value::Pattern(..)) => {
                        return Err(format!(
                            "appareil {id} {name}, utiliser PCSTEP pour les transitions de CYCLE"
                        ))
                    }
                    Some(Value::Effect(wave)) => {
                        edit.validate(wave)
                            .map_err(|reason| format!("appareil {id} {name}, {reason}"))?;
                        any = true;
                    }
                    _ => (),
                }
            }
        }
        if !any {
            return Err("aucun PHASER absolu compatible dans la sélection".into());
        }
        for &id in &self.selection {
            for &name in &scope.names {
                if let Some(Value::Effect(wave)) =
                    self.programmer.assigned_mut(&(id, name), scope.active_only)
                {
                    edit.install(wave);
                }
            }
        }
        Ok(line.to_owned())
    }

    pub(super) fn step_cell(&self, out: &mut String, key: Key) {
        let active = self.programmer.marker(&key);
        match self.programmer.get(&key) {
            Some(Value::Effect(wave)) => {
                let (_, _, width, mode) = wave.layer_parameters();
                write!(out, "H@{active}@{width}@{mode}@{}@", wave.beats()).unwrap();
                if let Some((n, beats)) = wave.split() {
                    write!(out, "{n}@{beats}").unwrap();
                } else {
                    out.push_str("-@-");
                }
                for t in wave.transitions() {
                    if let Some(t) = t {
                        write!(out, "@{t}").unwrap();
                    } else {
                        out.push_str("@-");
                    }
                }
                if wave.has_slopes() {
                    for decel in [false, true] {
                        let [a, b] = wave.slopes(decel);
                        write!(out, "@{a}@{b}").unwrap();
                    }
                }
            }
            Some(Value::Pattern(id, ..)) => write!(out, "C{id}@{active}").unwrap(),
            Some(_) => write!(out, "S@{active}").unwrap(),
            None => out.push_str("-@0"),
        }
    }
}
