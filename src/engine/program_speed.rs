//! Local beat rate, measure and clock, independent of shared motif data.
use super::program_timing::{uint, Scope};
use super::relative::Adjustment;
use super::*;
use crate::pattern::{Bpm, Master};
use std::fmt::Write;
use std::num::NonZeroU8;

#[derive(Clone, Copy)]
enum Measure {
    Capture,
    Fixed(Option<NonZeroU8>),
}

impl Measure {
    fn parse(text: &str) -> Result<Self> {
        Ok(match text {
            "OFF" => Self::Fixed(None),
            "STEPS" => Self::Capture,
            n => Self::Fixed(Some(
                uint::<NonZeroU8>(n)
                    .filter(|n| n.get() <= 64)
                    .ok_or("mesure de 1 à 64 battements, STEPS ou OFF attendue")?,
            )),
        })
    }
}

enum Edit {
    Speed(Bpm, Bpm),
    Measure(Measure),
    Master(Master),
}

impl Engine {
    fn free_partner(&self, key: Key, relative: bool) -> Option<Key> {
        let peer = match key.1 {
            "PAN" => (key.0, "TILT"),
            "TILT" => (key.0, "PAN"),
            _ => return None,
        };
        if !self.paired_free.contains(&(key.0, relative)) {
            return None;
        }
        let clock = if relative {
            let Adjustment::Pattern(_, _, clock) = self.layers.programmer.get(&peer)? else {
                return None;
            };
            clock
        } else {
            let Value::Pattern(_, _, clock) = self.programmer.get(&peer)? else {
                return None;
            };
            clock
        };
        (clock.master == Master::Free).then_some(peer)
    }

    pub(super) fn edit_speed(&mut self, line: &str, now: u64) -> Result<String> {
        const INVALID: &str = "PSPEED ABS|REL attribut bpm|OFF [THRU bpm], \
            PMEASURE ABS|REL attribut 1..64|STEPS|OFF ou PSMASTER ABS|REL attribut FREE|TC|SYNC1..16, \
            puis [FEATURE|FILTER liste] [ACTIVE] [MULTI]";
        if line.len() > 512 {
            return Err(INVALID.into());
        }
        let words: Vec<_> = line.split(' ').collect();
        let [op, bank @ ("ABS" | "REL"), name, value, tail @ ..] = words.as_slice() else {
            return Err(INVALID.into());
        };
        let source = attr(name)?;
        let mut record = format!("{op} {bank} {source} ");
        let (edit, args) = match (*op, *value, tail) {
            ("PSPEED", "OFF", args) => {
                record.push_str("OFF");
                (Edit::Speed(Bpm::default(), Bpm::default()), args)
            }
            ("PSPEED", v, ["THRU", end, args @ ..]) => {
                let (a, b) = (Bpm::parse(v)?, Bpm::parse(end)?);
                write!(record, "{a} THRU {b}").unwrap();
                (Edit::Speed(a, b), args)
            }
            ("PSPEED", v, args) => {
                let a = Bpm::parse(v)?;
                write!(record, "{a}").unwrap();
                (Edit::Speed(a, a), args)
            }
            ("PMEASURE", v, args) => {
                let measure = Measure::parse(v)?;
                record.push_str(v);
                (Edit::Measure(measure), args)
            }
            ("PSMASTER", v, args) => {
                let m = Master::parse(v)?;
                if m.to_string() != v {
                    return Err(INVALID.into());
                }
                record.push_str(v);
                (Edit::Master(m), args)
            }
            _ => return Err(INVALID.into()),
        };
        let scope = Scope::parse(source, args)?;
        self.check_selection(source)?;
        for arg in args {
            record.push(' ');
            record.push_str(arg);
        }
        let active = scope.active_only || scope.multi_only;
        let mut any = false;
        let (ranks, span) = self.grid.iter_ranks(&self.selection);
        for (id, rank) in ranks {
            for &name in &scope.names {
                let key = (id, name);
                let partner = if !self.blind && matches!(edit, Edit::Master(Master::Free)) {
                    self.free_partner(key, *bank == "REL")
                } else {
                    None
                };
                let (origins, rhythm, rate, master) = if *bank == "REL" {
                    let Some(Adjustment::Pattern(n, _, clock)) =
                        self.layers.programmer.assigned_mut(&key, active)
                    else {
                        continue;
                    };
                    (
                        &mut self.layers.effect_start,
                        self.patterns[n].rhythm(),
                        &mut clock.bpm,
                        Some(&mut clock.master),
                    )
                } else {
                    match self.programmer.assigned_mut(&key, active) {
                        Some(Value::Pattern(n, _, clock)) => (
                            &mut self.effect_start,
                            self.patterns[n].rhythm(),
                            &mut clock.bpm,
                            Some(&mut clock.master),
                        ),
                        Some(Value::Effect(wave)) if !scope.multi_only => {
                            (&mut self.effect_start, wave.rhythm(), &mut wave.bpm, None)
                        }
                        _ => continue,
                    }
                };
                let next = match edit {
                    Edit::Speed(a, b) => rate.with_speed(a.between(b, rank, span)),
                    Edit::Measure(Measure::Capture) => {
                        rate.with_measure(NonZeroU8::new(rhythm.steps))
                    }
                    Edit::Measure(Measure::Fixed(n)) => rate.with_measure(n),
                    Edit::Master(next) => {
                        let Some(slot) = master else { continue };
                        if !self.blind && *slot != next {
                            if next == Master::Free {
                                origins.resume_free(
                                    key,
                                    self.audition.sync.unwrap_or(now),
                                    partner,
                                );
                            } else {
                                origins.remove(&key);
                            }
                        }
                        *slot = next;
                        any = true;
                        continue;
                    }
                };
                // TC and shared clocks have an absolute position. Only
                // live FREE audition carries its own fractional origin.
                if !self.blind && master.as_deref().is_none_or(|m| *m == Master::Free) {
                    origins.retime(key, now, rhythm, *rate, next);
                }
                *rate = next;
                any = true;
            }
        }
        if !any {
            return Err("aucun mouvement compatible avec cette couche et ce filtre".into());
        }
        if let Edit::Master(master) = edit {
            // Initialize an unused clock once. Never change its shared rate.
            self.speeds.start(master, now);
        }
        Ok(record)
    }

    pub(super) fn speed_cell(&self, out: &mut String, key: Key, relative: bool, measure: bool) {
        let (pattern, wave, marker) = if relative {
            let pattern = match self.layers.programmer.get(&key) {
                Some(&Adjustment::Pattern(n, _, clock)) => Some((n, clock)),
                _ => None,
            };
            (pattern, None, self.layers.programmer.marker(&key))
        } else {
            let (pattern, wave) = match self.programmer.get(&key) {
                Some(&Value::Pattern(n, _, clock)) => (Some((n, clock)), None),
                Some(&Value::Effect(wave)) => (None, Some(wave)),
                _ => (None, None),
            };
            (pattern, wave, self.programmer.marker(&key))
        };
        let beats = if let Some((n, clock)) = pattern {
            let r = self.patterns[&n].rhythm();
            write!(out, "{}@{}@{}@{clock}@", r.period_ms, r.steps, clock.bpm).unwrap();
            match clock.master {
                Master::Timecode => out.push('-'),
                Master::Free => out.push_str("100"),
                Master::Shared(g) => write!(out, "{}", self.speeds.rate(usize::from(g))).unwrap(),
            }
            write!(out, "@C{n}@{marker}").unwrap();
            clock.bpm.measure()
        } else if let Some(wave) = wave {
            write!(
                out,
                "{}@2@{}@FREE@100@H@{marker}",
                wave.rhythm().period_ms,
                wave.bpm
            )
            .unwrap();
            wave.bpm.measure()
        } else {
            write!(
                out,
                "-@-@-@-@-@{}@{marker}",
                if marker == 0 { "-" } else { "S" }
            )
            .unwrap();
            None
        };
        if measure {
            if let Some(n) = beats {
                write!(out, "@{n}").unwrap();
            } else {
                out.push_str("@-");
            }
        }
    }
}
