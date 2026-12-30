//! Preserve the entered CYCLE parameters in the assignment, including
//! when a single rank or a sparse selection cannot reveal its spread.
use super::{id, relative::Adjustment, Engine, Result, Value};
#[cfg(test)]
use crate::pattern::Clock;
use crate::pattern::Master;
use std::fmt::Write;

#[derive(Clone, Copy, Debug)]
pub(super) struct Phase {
    pub angle: u16,
    start: u16,
    spread: u16,
}

impl Phase {
    /// Capture the programmed spread too. Phase equality intentionally only
    /// considers the effective angle, which is enough to keep playback going.
    pub(super) fn assignment(self) -> (u16, u16) {
        (self.start, self.spread)
    }

    pub fn new(start: u16, spread: u16, rank: u64) -> Self {
        // Grid ranks are in 0..=65535. Older CYCLE commands permit any
        // u16 spread. Normalize it like the original playback formula.
        Self {
            angle: ((u64::from(start) + u64::from(spread) * rank) % 360) as u16,
            start,
            spread: spread % 360,
        }
    }
}

// Playing a value and transferring a FREE origin depend only on the
// resolved phase. A one-fixture spread edit must not restart playback.
impl PartialEq for Phase {
    fn eq(&self, other: &Self) -> bool {
        self.angle == other.angle
    }
}

impl Engine {
    fn motion_assignment(&self, n: u16, axis: &'static str, relative: bool) -> String {
        if self.selection.is_empty() {
            return "NONE".into();
        }
        let mut common = None;
        let mut count = 0;
        for (i, rank) in self.grid.iter_ranks(&self.selection).0 {
            let key = (i, axis);
            let (phase, clock) = if relative {
                match self.layers.programmer.get(&key) {
                    Some(&Adjustment::Pattern(p, phase, clock)) if p == n => (phase, clock),
                    _ => continue,
                }
            } else {
                match self.programmer.get(&key) {
                    Some(&Value::Pattern(p, phase, clock)) if p == n => (phase, clock),
                    _ => continue,
                }
            };
            // Do not infer a new spread from coincident angles. Require
            // replaying the original settings on these ranks to be exact.
            let assignment = (phase.start, phase.spread, clock);
            // A plain CYCLE pair cannot encode local timing or slopes,
            // even if the relevant step is absent from today's pattern.
            // Keep the original link, but never advertise a lossy recall.
            if !clock.bpm.unmodified()
                || !clock.transitions.empty()
                || !clock.widths.empty()
                || !clock.slopes.empty()
                || common.is_some_and(|a| a != assignment)
                || phase != Phase::new(phase.start, phase.spread, rank)
                || (!self.blind
                    && clock.master == Master::Free
                    && !self.paired_free.contains(&(i, relative)))
            {
                return "MIXED".into();
            }
            count += 1;
            common = Some(assignment);
        }
        match common {
            None => "NONE".into(),
            Some(_) if count != self.selection.len() => "MIXED".into(),
            Some((phase, spread, clock)) => format!("{phase}:{spread}:{clock}"),
        }
    }

    pub(super) fn pattern_view(&self, words: &[&str]) -> Result<String> {
        let ["PATTERNVIEW", n, tag, args @ ..] = words else {
            return Err("commande inconnue ou arguments invalides".into());
        };
        let tag = tag
            .parse::<u32>()
            .map_err(|_| "requête de motif invalide")?;
        let n = id(n).map_err(|e| format!("PATTERNVIEW #{tag} {e}"))?;
        let axis = match args {
            [] => None,
            ["MOTION", "PAN"] => Some("PAN"),
            ["MOTION", "TILT"] => Some("TILT"),
            _ => {
                return Err(format!(
                    "PATTERNVIEW #{tag} MOTION PAN ou MOTION TILT attendu"
                ))
            }
        };
        let p = self.patterns.get(&n);
        let speeds = (0..16)
            .map(|g| self.speeds.rate(g).to_string())
            .collect::<Vec<_>>()
            .join(",");
        let mut answer = format!(
            "PATTERNVIEW #{tag} id={n} exists={} selection={} speeds={speeds}",
            u8::from(p.is_some()),
            self.selection.len()
        );
        if let Some(pattern) = p {
            pattern.append(&mut answer);
        }
        if let Some(axis) = axis {
            let state = p.map_or_else(
                || "NONE".into(),
                |pattern| self.motion_assignment(n, axis, pattern.relative()),
            );
            write!(answer, " affectation={axis}:{state}").unwrap();
        }
        Ok(answer)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::mem::size_of;

    #[test]
    fn no_new_allocation_and_fixed_cost_per_assignment() {
        // Compare to the existing layout on this target, including padding.
        #[allow(dead_code)]
        enum AbsoluteBefore {
            Level(u16),
            Preset(u16, i32),
            Effect(crate::phaser::Phaser),
            Pattern(u16, u16, Clock),
        }
        #[allow(dead_code)]
        enum RelativeBefore {
            Fixed(i32),
            Preset(u16, i32),
            Pattern(u16, u16, Clock),
        }
        let before = (size_of::<AbsoluteBefore>(), size_of::<RelativeBefore>());
        let after = (size_of::<Value>(), size_of::<Adjustment>());
        println!("pattern bytes (absolute,relative) {before:?} -> {after:?}");
        assert_eq!(size_of::<Phase>(), 6);
        assert!(after.0 <= before.0 + 8 && after.1 <= before.1 + 8);
        assert_eq!(
            Phase::new(359, 65535, 65535).angle,
            ((359 + 65535u64 * 65535) % 360) as u16
        );
        assert_eq!(Phase::new(359, 0, 0), Phase::new(359, 65535, 0));
    }
}
