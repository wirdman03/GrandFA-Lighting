//! Overall phase is a parameter of an existing assignment. Neither the
//! referenced pattern, the activity mask nor the playback origin changes.
use super::motion::Phase;
use super::program_timing::{uint, Scope};
use super::relative::Adjustment;
use super::*;
use std::fmt::Write;

fn degrees(text: &str) -> Result<u16> {
    uint(text)
        .filter(|&n| n <= 360)
        .ok_or_else(|| "phase attendue de 0 à 360 degrés".into())
}

enum Ramp {
    // Retain the structured CYCLE assignment wherever an exact integral
    // stride exists, including negative directions and sparse grids.
    Regular(u16, u16),
    Rounded(u64, u64, u64),
}

impl Ramp {
    fn new(start: u16, end: u16, last: u64) -> Self {
        if last == 0 {
            return Self::Regular(start % 360, 0);
        }
        // Only a full revolution excludes its endpoint. Do not reduce the
        // literal 360 to zero until the direction and divisor are known.
        let distance = u64::from(end.abs_diff(start));
        let divisor = last + u64::from(distance == 360);
        if distance % divisor == 0 {
            let step = (distance / divisor) as u16;
            Self::Regular(start % 360, if end < start { 360 - step } else { step })
        } else {
            Self::Rounded(start.into(), end.into(), divisor)
        }
    }

    fn at(&self, rank: u64) -> Phase {
        match *self {
            Self::Regular(start, step) => Phase::new(start, step, rank),
            Self::Rounded(start, end, d) => {
                // Round each position independently. A single rounded
                // stride would drift and falsely advertise a common CYCLE.
                let angle = (start * (d - rank) + end * rank + d / 2) / d;
                Phase::new((angle % 360) as u16, 0, rank)
            }
        }
    }
}

impl Engine {
    pub(super) fn edit_phase(&mut self, line: &str) -> Result<String> {
        const INVALID: &str = "PPHASE ABS|REL attribut degrés [THRU degrés] [FEATURE|FILTER liste] [ACTIVE] [MULTI] attendu";
        if line.len() > 512 {
            return Err(INVALID.into());
        }
        let fields: Vec<_> = line.split(' ').collect();
        let ["PPHASE", bank @ ("ABS" | "REL"), name, value, tail @ ..] = fields.as_slice() else {
            return Err(INVALID.into());
        };
        let source = attr(name)?;
        let start = degrees(value)?;
        let (end, args) = match tail {
            ["THRU", end, rest @ ..] => (degrees(end)?, rest),
            _ => (start, tail),
        };
        let scope = Scope::parse(source, args)?;
        self.check_selection(source)?;
        let active = scope.active_only || scope.multi_only;
        let (rows, last) = self.grid.ranked_offsets(&self.selection);
        let ramp = Ramp::new(start, end, last);
        let mut any = false;
        // The grammar, selection and scope have been validated. No fallible
        // operation remains after a first match. Keep holes in the grid.
        for (id, rank) in rows {
            let phase = ramp.at(rank);
            for &a in &scope.names {
                let key = (id, a);
                if *bank == "REL" {
                    let Some(Adjustment::Pattern(_, slot, _)) =
                        self.layers.programmer.assigned_mut(&key, active)
                    else {
                        continue;
                    };
                    *slot = phase;
                } else {
                    match self.programmer.assigned_mut(&key, active) {
                        Some(Value::Pattern(_, slot, _)) => *slot = phase,
                        Some(Value::Effect(wave)) if !scope.multi_only => {
                            wave.set_phase(phase.angle)
                        }
                        _ => continue,
                    }
                }
                any = true;
            }
        }
        if !any {
            return Err("aucune phase programmable pour cette couche et ce filtre".into());
        }
        Ok(line.to_owned())
    }

    /// Read only stored parameters, without sampling time or consuming events.
    pub fn program_phase_view(&self, line: &str, revision: u64) -> Result<String> {
        self.motion_bank(line, revision, "PPHASEVIEW")
    }

    pub fn program_speed_view(&self, line: &str, revision: u64) -> Result<String> {
        self.motion_bank(line, revision, "PSPEEDVIEW")
    }

    pub fn program_measure_view(&self, line: &str, revision: u64) -> Result<String> {
        self.motion_bank(line, revision, "PMEASUREVIEW")
    }

    pub fn program_step_view(&self, line: &str, revision: u64) -> Result<String> {
        self.motion_bank(line, revision, "PSTEPVIEW")
    }

    pub fn program_cycle_step_view(&self, line: &str, revision: u64) -> Result<String> {
        self.motion_bank(line, revision, "PCSTEPVIEW")
    }

    fn motion_bank(&self, line: &str, revision: u64, verb: &str) -> Result<String> {
        if line.len() > 128 {
            return Err(format!("{verb} #0 requête trop longue"));
        }
        let mut fields = line.split(' ');
        if fields.next() != Some(verb) {
            return Err(format!("{verb} #0 requête invalide"));
        }
        let tag = fields
            .next()
            .and_then(uint::<u64>)
            .filter(|&v| v > 0)
            .ok_or_else(|| format!("{verb} #0 repère invalide"))?;
        let bad = || format!("{verb} #{tag} sélection ou révision invalide");
        let first = *self.selection.first().ok_or_else(bad)?;
        if revision == u64::MAX
            || fields.next().and_then(uint) != Some(revision)
            || fields.next().and_then(uint) != Some(first)
            || fields.next().and_then(uint) != Some(self.selection.len())
        {
            return Err(bad());
        }
        let Some(bank @ ("ABS" | "REL")) = fields.next() else {
            return Err(bad());
        };
        if verb == "PSTEPVIEW" && bank != "ABS" {
            return Err(bad());
        }
        let mut out = format!(
            "{verb} #{tag} {revision} {first} {} {} {bank}",
            self.selection.len(),
            u8::from(self.blind)
        );
        let cycle_step = if verb == "PCSTEPVIEW" {
            let step = fields
                .next()
                .and_then(uint::<u8>)
                .filter(|n| (1..=64).contains(n))
                .ok_or_else(bad)?;
            write!(out, " {step}").unwrap();
            Some(step)
        } else {
            None
        };
        let mut attributes = [""; 5];
        let mut count = 0;
        for text in fields {
            if count == attributes.len() || attributes[..count].contains(&text) {
                return Err(bad());
            }
            let a = attr(text).map_err(|_| bad())?;
            attributes[count] = a;
            count += 1;
            write!(out, " {a}@").unwrap();
            if self.patch[&first].profile.width(a).is_none() {
                out.push('-');
                continue;
            }
            let key = (first, a);
            if let Some(step) = cycle_step {
                self.cycle_step_cell(&mut out, key, bank == "REL", step);
                continue;
            }
            if verb == "PSTEPVIEW" {
                self.step_cell(&mut out, key);
                continue;
            }
            if matches!(verb, "PSPEEDVIEW" | "PMEASUREVIEW") {
                self.speed_cell(&mut out, key, bank == "REL", verb == "PMEASUREVIEW");
                continue;
            }
            let marker = if bank == "REL" {
                match self.layers.programmer.get(&key) {
                    Some(Adjustment::Pattern(n, phase, _)) => {
                        write!(out, "{}@C{n}", phase.angle).unwrap()
                    }
                    Some(_) => out.push_str("-@S"),
                    None => out.push_str("-@-"),
                }
                self.layers.programmer.marker(&key)
            } else {
                match self.programmer.get(&key) {
                    Some(Value::Pattern(n, phase, _)) => {
                        write!(out, "{}@C{n}", phase.angle).unwrap()
                    }
                    Some(Value::Effect(wave)) => {
                        write!(out, "{}@H", wave.layer_parameters().0).unwrap()
                    }
                    Some(_) => out.push_str("-@S"),
                    None => out.push_str("-@-"),
                }
                self.programmer.marker(&key)
            };
            write!(out, "@{marker}").unwrap();
        }
        if count == 0 {
            return Err(bad());
        }
        Ok(out)
    }
}
