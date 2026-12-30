//! Phase and time are integer quantities at any transport speed. The
//! half-cosine uses fixed-point arithmetic so replicas agree across libms.
mod cycle_steps;
mod slopes;
mod tempo;
mod width_ratio;
mod widths;
use cycle_steps::Transitions;
use std::fmt::Write;
pub(crate) use tempo::{Bpm, Offset, Rhythm};
const UNIT: u64 = 360 * 100;
const ONE: u128 = 1 << 32;
const PI: u128 = 13493037705; // round(pi * 2^32)
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Master {
    Free,
    Timecode,
    Shared(u8),
}
impl Master {
    pub fn parse(raw: &str) -> Result<Self, String> {
        match raw {
            "FREE" => Ok(Self::Free),
            "TC" => Ok(Self::Timecode),
            s => s
                .strip_prefix("SYNC")
                .ok_or_else(|| "horloge FREE, TC ou SYNC1..16".to_string())
                .and_then(group)
                .map(|n| Self::Shared(n as u8)),
        }
    }
}
impl std::fmt::Display for Master {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Free => out.write_str("FREE"),
            Self::Timecode => out.write_str("TC"),
            Self::Shared(n) => write!(out, "SYNC{}", n + 1),
        }
    }
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Clock {
    pub master: Master,
    pub bpm: Bpm,
    pub transitions: Transitions,
    pub widths: widths::Widths,
    pub slopes: slopes::Slopes,
}

impl Clock {
    pub fn parse(raw: &str) -> Result<Self, String> {
        Ok(Self {
            master: Master::parse(raw)?,
            bpm: Bpm::default(),
            transitions: Transitions::default(),
            widths: widths::Widths::default(),
            slopes: slopes::Slopes::default(),
        })
    }
}

impl std::fmt::Display for Clock {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        self.master.fmt(out)
    }
}
pub(crate) fn group(raw: &str) -> Result<usize, String> {
    raw.parse::<usize>()
        .ok()
        .filter(|n| (1..=16).contains(n))
        .map(|n| n - 1)
        .ok_or("groupe de vitesse 1..16 attendu".into())
}
#[derive(Clone, Copy)]
struct Speed {
    rate: u16,
    phase: u128,
    since: u64,
}
impl Speed {
    fn new(rate: u16, now: u64) -> Self {
        Self {
            rate,
            phase: 0,
            since: now,
        }
    }
    fn ticks(self, now: u64) -> u128 {
        self.phase
            .saturating_add(u128::from(now.saturating_sub(self.since)) * u128::from(self.rate))
    }
    fn change(&mut self, rate: u16, now: u64) {
        *self = Self {
            phase: self.ticks(now),
            rate,
            since: now,
        };
    }
}
#[derive(Default)]
pub(crate) struct Speeds([Option<Speed>; 16]);
impl Speeds {
    pub fn rate(&self, n: usize) -> u16 {
        self.0[n].map_or(100, |g| g.rate)
    }
    pub fn set(&mut self, n: usize, rate: u16, now: u64) -> Result<(), String> {
        if rate > 1600 {
            return Err("vitesse comprise entre 0 et 1600 %".into());
        }
        self.0[n]
            .get_or_insert(Speed::new(rate, now))
            .change(rate, now);
        Ok(())
    }
    pub fn start(&mut self, clock: Master, now: u64) {
        if let Master::Shared(n) = clock {
            self.0[usize::from(n)].get_or_insert(Speed::new(100, now));
        }
    }
    pub fn ticks(&self, n: usize, now: u64) -> u128 {
        self.0[n].map_or(0, |g| g.ticks(now))
    }
    pub fn inherit(&mut self, old: &Self, now: u64) {
        for (current, previous) in self.0.iter_mut().zip(old.0) {
            match (current, previous) {
                (Some(g), prev) => {
                    g.phase = prev.map_or(0, |p| p.ticks(now));
                    g.since = now;
                }
                // A track launched before undo can outlive its CYCLE entry.
                (slot @ None, Some(mut p)) => {
                    p.change(100, now);
                    *slot = Some(p);
                }
                _ => (),
            }
        }
    }
}
#[derive(Clone, Copy, Eq, PartialEq)]
enum Curve {
    Linear,
    In,
    Out,
    Ease,
    Sine,
}
fn rounded(n: u128, d: u128) -> u128 {
    (n + d / 2) / d
}
impl Curve {
    fn parse(v: &str) -> Result<Self, String> {
        match v {
            "LIN" => Ok(Self::Linear),
            "IN" => Ok(Self::In),
            "OUT" => Ok(Self::Out),
            "EASE" => Ok(Self::Ease),
            "SINE" => Ok(Self::Sine),
            _ => Err("courbe LIN, IN, OUT, EASE ou SINE attendue".into()),
        }
    }
    fn suffix(self) -> &'static str {
        match self {
            Self::Linear => "",
            Self::In => ":IN",
            Self::Out => ":OUT",
            Self::Ease => ":EASE",
            Self::Sine => ":SINE",
        }
    }
    fn weight(self, x: u128) -> u128 {
        match self {
            Self::Linear => x,
            Self::In => rounded(x * x, ONE),
            Self::Out => ONE - rounded((ONE - x) * (ONE - x), ONE),
            Self::Ease => rounded(x * x * (3 * ONE - 2 * x), ONE * ONE),
            Self::Sine => {
                if x == ONE / 2 {
                    return ONE / 2;
                }
                // Mirror at 90 degrees. All intermediates fit in u128.
                let theta = rounded(x.min(ONE - x) * PI, ONE);
                let mut term = ONE;
                let mut cosine = ONE as i128;
                for n in 1..=9 {
                    term = rounded(term * theta * theta, (2 * n - 1) * (2 * n) * ONE * ONE);
                    if n % 2 == 1 {
                        cosine -= term as i128
                    } else {
                        cosine += term as i128
                    }
                }
                let low = rounded(ONE - cosine.clamp(0, ONE as i128) as u128, 2);
                if x < ONE / 2 {
                    low
                } else {
                    ONE - low
                }
            }
        }
    }
    fn interpolate(self, a: i32, b: i32, t: u128, d: u128) -> i32 {
        let (t, d) = if self == Self::Linear {
            (t, d)
        } else {
            (self.weight(rounded(t * ONE, d)), ONE)
        };
        // The longest linear fade at full scale exceeds i64. Round the
        // signed result (not its change) away from zero at half codes.
        let sum = i128::from(a) * (d - t) as i128 + i128::from(b) * t as i128;
        rounded(sum.unsigned_abs(), d) as i32 * sum.signum() as i32
    }
}
struct Step {
    level: i32,
    start: u64,
    ramp: u64,
    end: u64,
    curve: Curve,
}
pub(crate) struct Pattern {
    relative: bool,
    steps: Vec<Step>,
    period: u64,
}
/// Both axes of a freehand motion must traverse the very same steps. Parse
/// through the playback implementation to include its limits and defaults.
pub fn motion_point_period(pan: &[&str], tilt: &[&str]) -> Result<u32, String> {
    let a = Pattern::parse(pan)?;
    let b = Pattern::parse(tilt)?;
    if a.relative != b.relative
        || a.steps.len() != b.steps.len()
        || a.steps
            .iter()
            .zip(&b.steps)
            .any(|(x, y)| (x.ramp, x.end, x.curve) != (y.ramp, y.end, y.curve))
    {
        return Err(
            "couche, nombre de points, maintiens, fondus et courbes identiques requis".into(),
        );
    }
    // Pattern::parse rejects periods outside 1..=u32::MAX ms.
    Ok((a.period / 100) as u32)
}

impl Pattern {
    pub(crate) fn step_level(&self, step: u8) -> i32 {
        self.steps[(usize::from(step) - 1) % self.steps.len()].level
    }

    pub(crate) fn rhythm(&self) -> Rhythm {
        Rhythm {
            period_ms: (self.period / 100) as u32,
            steps: self.steps.len() as u8,
        }
    }

    // A single code is meaningful only when all steps agree. An abrupt
    // cut has no interpolation, regardless of any curve stored on the step.
    pub(crate) fn transition(&self) -> &'static str {
        let mut modes = self.steps.iter().map(|step| {
            if step.ramp == step.end {
                "CUT"
            } else {
                step.curve.suffix().strip_prefix(':').unwrap_or("LIN")
            }
        });
        let first = modes.next().expect("validated pattern");
        if modes.all(|mode| mode == first) {
            first
        } else {
            "MIXED"
        }
    }

    pub fn relative(&self) -> bool {
        self.relative
    }

    pub fn parse(words: &[&str]) -> Result<Self, String> {
        let (relative, words) = match words {
            ["REL", rest @ ..] => (true, rest),
            _ => (false, words),
        };
        if !(2..=64).contains(&words.len()) {
            return Err("2 à 64 pas attendus".into());
        }
        let mut steps = Vec::with_capacity(words.len());
        let mut start = 0;
        for raw in words {
            let mut fields = raw.split(':');
            let raw_level = fields.next().unwrap();
            let level = if relative {
                raw_level
                    .parse::<i32>()
                    .ok()
                    .filter(|v| (-65535..=65535).contains(v))
                    .ok_or("décalage de pas hors plage")?
            } else {
                i32::from(raw_level.parse::<u16>().map_err(|_| "niveau hors plage")?)
            };
            let hold = fields
                .next()
                .unwrap_or("")
                .parse::<u32>()
                .map_err(|_| "maintien invalide")?;
            let fade = fields
                .next()
                .unwrap_or("")
                .parse::<u32>()
                .map_err(|_| "fondu invalide")?;
            let curve = Curve::parse(fields.next().unwrap_or("LIN"))?;
            if fields.next().is_some() {
                return Err("pas niveau:maintien:fondu[:courbe] attendu".into());
            }
            let ramp = start + u64::from(hold);
            let end = ramp + u64::from(fade);
            if end == start || end > u64::from(u32::MAX) {
                return Err("durée nulle ou cycle trop long".into());
            }
            steps.push(Step {
                level,
                start: start * UNIT,
                ramp: ramp * UNIT,
                end: end * UNIT,
                curve,
            });
            start = end;
        }
        Ok(Self {
            relative,
            steps,
            period: start * 100,
        })
    }
    pub fn append(&self, line: &mut String) {
        if self.relative {
            line.push_str(" REL");
        }
        for s in &self.steps {
            write!(
                line,
                " {}:{}:{}{}",
                s.level,
                (s.ramp - s.start) / UNIT,
                (s.end - s.ramp) / UNIT,
                s.curve.suffix()
            )
            .unwrap()
        }
    }
    pub fn describe(&self, id: u16) -> String {
        let mut line = format!("STEPS {id}");
        self.append(&mut line);
        line
    }
    pub fn sample(&self, ticks: u128, phase: u16, clock: Clock, offset: Option<Offset>) -> i32 {
        let (ticks, clock, offset) = if clock.bpm.alternating() {
            let local = self.rhythm().reflected_ticks(ticks, clock.bpm, offset);
            (
                local,
                Clock {
                    bpm: Bpm::default(),
                    ..clock
                },
                None,
            )
        } else {
            (ticks, clock, offset)
        };
        if !clock.widths.empty() {
            if let Some(level) = self.width_level(ticks, phase, clock, offset) {
                return level;
            }
        }
        let rate = clock.bpm;
        let (i, pos, scale) = if rate.unmodified() && offset.is_none() {
            let elapsed = (ticks % u128::from(self.period)) as u64;
            let pos = (elapsed * 360 + self.period * u64::from(phase)) % (self.period * 360);
            (
                self.steps.partition_point(|s| s.end <= pos),
                u128::from(pos),
                1,
            )
        } else {
            let (t, turn) = self.rhythm().fraction(ticks, rate, offset);
            let pos = (t * 360 + turn * u128::from(phase)) % (turn * 360);
            let scale = turn / u128::from(self.period);
            (
                self.steps
                    .partition_point(|s| u128::from(s.end) * scale <= pos),
                pos,
                scale,
            )
        };
        if !clock.transitions.empty() {
            if let Some(level) = self.incoming_level(i, pos, scale, clock) {
                return level;
            }
        }
        let s = &self.steps[i];
        let ramp = u128::from(s.ramp) * scale;
        if pos < ramp {
            return s.level;
        }
        if let Some(shape) = self.shaped(i, clock.slopes) {
            return shape.at(pos - ramp, u128::from(s.end - s.ramp) * scale);
        }
        let next = &self.steps[(i + 1) % self.steps.len()];
        // 64 steps at u32::MAX ms give a span < 2^83 even after scaling.
        // The subsequent curve normalization by 2^32 fits in u128.
        s.curve.interpolate(
            s.level,
            next.level,
            pos - ramp,
            u128::from(s.end - s.ramp) * scale,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn deterministic_curves_agree_with_reference_and_are_monotone() {
        for kind in [
            Curve::Linear,
            Curve::In,
            Curve::Out,
            Curve::Ease,
            Curve::Sine,
        ] {
            let mut previous = 0;
            for t in 0..=65536 {
                let x = t as f64 / 65536.;
                let exact = match kind {
                    Curve::Linear => x,
                    Curve::In => x * x,
                    Curve::Out => x * (2. - x),
                    Curve::Ease => x * x * (3. - 2. * x),
                    Curve::Sine => (1. - (x * std::f64::consts::PI).cos()) / 2.,
                };
                let v = kind.interpolate(0, 65535, t, 65536);
                assert!(v.abs_diff((65535. * exact).round() as i32) <= 1);
                assert!(v >= previous);
                // Signed cycles share the exact same angular and time grid.
                // Negating both ends must negate the rounded sample.
                let signed = kind.interpolate(-65535, 65535, t, 65536);
                assert_eq!(kind.interpolate(65535, -65535, t, 65536), -signed);
                assert!(signed.abs_diff(((2. * exact - 1.) * 65535.).round() as i32) <= 1);
                previous = v;
            }
            assert_eq!(previous, 65535)
        }
    }
}
