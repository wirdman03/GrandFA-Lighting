//! Local step timing on CYCLE assignments. A gesture never mutates
//! shared pattern definitions, phase spreads, clocks or capture activity.
use super::program_timing::{uint, Scope};
use super::relative::Adjustment;
use super::*;
use crate::pattern::Clock;
use crate::phaser::Slope;
use std::fmt::Write;

enum Target {
    Cycle(u16, Clock),
    Wave,
    Static,
    Empty,
}

#[derive(Clone, Copy)]
enum Edit {
    Width(Option<u16>),
    Transition(Option<u8>),
    Slope(bool, Slope),
}

impl Edit {
    fn apply(
        self,
        pattern: &crate::pattern::Pattern,
        mut clock: Clock,
        step: Option<u8>,
    ) -> std::result::Result<Clock, &'static str> {
        match self {
            Self::Width(value) => {
                clock.widths = clock.widths.with(pattern, clock.bpm, step, value)?
            }
            Self::Slope(decel, value) => {
                clock.slopes = clock
                    .slopes
                    .with(pattern.rhythm().steps, step, decel, value)?;
            }
            Self::Transition(value) => {
                if step.is_some_and(|i| i > pattern.rhythm().steps) {
                    return Err("pas absent du motif");
                }
                clock.transitions = clock.transitions.with(step, value)?;
            }
        }
        Ok(clock)
    }
}

impl Engine {
    fn cycle_target(&self, key: Key, relative: bool) -> (Target, u8) {
        if relative {
            let layer = &self.layers.programmer;
            let target = match layer.get(&key) {
                Some(&Adjustment::Pattern(n, _, clock)) => Target::Cycle(n, clock),
                Some(_) => Target::Static,
                None => Target::Empty,
            };
            (target, layer.marker(&key))
        } else {
            let layer = &self.programmer;
            let target = match layer.get(&key) {
                Some(&Value::Pattern(n, _, clock)) => Target::Cycle(n, clock),
                Some(Value::Effect(_)) => Target::Wave,
                Some(_) => Target::Static,
                None => Target::Empty,
            };
            (target, layer.marker(&key))
        }
    }

    pub(super) fn edit_cycle_steps(&mut self, line: &str) -> Result<String> {
        const INVALID: &str = "PCSTEP ABS|REL attribut 1..64|ALL WIDTH|TRANSITION|ACCEL|DECEL valeur|OFF [FEATURE|FILTER liste] [ACTIVE] [MULTI] attendu";
        if line.len() > 512 {
            return Err(INVALID.into());
        }
        let fields: Vec<_> = line.split(' ').collect();
        let ["PCSTEP", bank @ ("ABS" | "REL"), name, index, layer, raw, tail @ ..] =
            fields.as_slice()
        else {
            return Err(INVALID.into());
        };
        let source = attr(name)?;
        let step = match *index {
            "ALL" => None,
            n => Some(
                uint::<u8>(n)
                    .filter(|n| (1..=64).contains(n))
                    .ok_or(INVALID)?,
            ),
        };
        let edit = match (*layer, *raw) {
            ("ACCEL" | "DECEL", raw) => Edit::Slope(
                *layer == "DECEL",
                Slope::parse(raw).ok_or("pente attendue P ou F suivi de -100 à 200, ou OFF")?,
            ),
            ("TRANSITION", "OFF") => Edit::Transition(None),
            ("TRANSITION", n) => {
                Edit::Transition(Some(uint::<u8>(n).filter(|&n| n <= 100).ok_or(INVALID)?))
            }
            ("WIDTH", "OFF") => Edit::Width(None),
            ("WIDTH", n) if step.is_some() => {
                Edit::Width(Some(uint::<u16>(n).filter(|&n| n <= 6400).ok_or(INVALID)?))
            }
            _ => return Err(INVALID.into()),
        };
        let scope = Scope::parse(source, tail)?;
        let active = scope.active_only || scope.multi_only;
        let relative = *bank == "REL";
        self.check_selection(source)?;

        // Validate every target before touching any key. Never evict another
        // exception (even one on a step temporarily absent from the motif).
        let mut any = false;
        for &id in &self.selection {
            for &a in &scope.names {
                let (target, marker) = self.cycle_target((id, a), relative);
                if active && marker != 1 {
                    continue;
                }
                match target {
                    Target::Cycle(n, clock) => {
                        edit.apply(&self.patterns[&n], clock, step)
                            .map_err(|reason| format!("appareil {id} {a}, {reason} (motif {n})"))?;
                        any = true;
                    }
                    Target::Wave if !scope.multi_only => {
                        return Err(format!(
                            "appareil {id} {a}, utiliser PSTEP pour une onde PHASER"
                        ));
                    }
                    _ => (),
                }
            }
        }
        if !any {
            return Err("aucun CYCLE compatible avec cette couche et ce filtre".into());
        }
        // Both the selection and attribute mask contain distinct keys.
        // Repeat the bounded lookup to avoid copying a potentially large map.
        for &id in &self.selection {
            for &a in &scope.names {
                let key = (id, a);
                let (n, clock) = if relative {
                    let Some(Adjustment::Pattern(n, _, c)) =
                        self.layers.programmer.assigned_mut(&key, active)
                    else {
                        continue;
                    };
                    (*n, c)
                } else {
                    let Some(Value::Pattern(n, _, c)) = self.programmer.assigned_mut(&key, active)
                    else {
                        continue;
                    };
                    (*n, c)
                };
                *clock = edit
                    .apply(&self.patterns[&n], *clock, step)
                    .expect("validated selection");
            }
        }
        Ok(line.to_owned())
    }

    pub(super) fn cycle_step_cell(&self, out: &mut String, key: Key, relative: bool, step: u8) {
        let (target, active) = self.cycle_target(key, relative);
        match target {
            Target::Cycle(id, clock) => {
                let pattern = &self.patterns[&id];
                let r = pattern.rhythm();
                write!(
                    out,
                    "C{id}@{active}@{}@{}@{}@",
                    r.steps,
                    r.beats(clock.bpm),
                    r.period_ms
                )
                .unwrap();
                clock.transitions.append_view(out, pattern, step);
                clock.widths.append_view(out, pattern, step);
                clock.slopes.append_view(out);
            }
            Target::Wave => self.step_cell(out, key),
            Target::Static => write!(out, "S@{active}").unwrap(),
            Target::Empty => out.push_str("-@0"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::pattern::Master;
    use std::mem::{align_of, needs_drop, size_of};

    #[test]
    fn settings_remain_inline_even_on_an_abi_with_u64_alignment() {
        #[allow(dead_code)]
        struct PreviousClock {
            master: Master,
            bpm: (u32, Option<std::num::NonZeroU8>),
            transitions: [u8; 8],
        }
        #[allow(dead_code)]
        enum PreviousValue {
            Level(u16),
            Preset(u16, i32),
            Effect(Phaser),
            Pattern(u16, motion::Phase, PreviousClock),
        }
        #[allow(dead_code)]
        enum PreviousChange {
            Fixed(i32),
            Preset(u16, i32),
            Pattern(u16, motion::Phase, PreviousClock),
        }
        let old = [
            size_of::<PreviousClock>(),
            size_of::<PreviousValue>(),
            size_of::<PreviousChange>(),
        ];
        let new = [
            size_of::<Clock>(),
            size_of::<Value>(),
            size_of::<Adjustment>(),
        ];
        println!("Clock, Value, Adjustment bytes {old:?} -> {new:?}");
        assert_eq!(align_of::<PreviousClock>(), align_of::<Clock>());
        assert!(new[0] <= old[0] + 8);
        assert!(!needs_drop::<Clock>());
        assert!(new[1] <= old[1] + 8 && new[2] <= old[2] + 8);
    }
}
