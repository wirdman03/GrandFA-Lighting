//! Two-step modulation, sampled from elapsed show time without an accumulator.
mod hermite;
mod slope;
mod steps;
use crate::pattern::{Bpm, Offset, Rhythm};
pub(crate) use hermite::Ramp;
pub(crate) use slope::Slope;
use std::fmt::Write;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Phaser {
    low: u16,
    high: u16,
    period: u32,
    phase: u16,
    width: u16,
    smooth: bool,
    pub(crate) bpm: Bpm,
    steps: steps::Steps,
}

impl Phaser {
    pub fn new(
        low: u16,
        high: u16,
        period: u32,
        phase: u16,
        width: u16,
        smooth: bool,
    ) -> Result<Self, String> {
        if period < 2 {
            return Err("période minimale de 2 ms".into());
        }
        if phase >= 360 {
            return Err("phase attendue entre 0 et 359 degrés".into());
        }
        if !(1..=99).contains(&width) {
            return Err("largeur attendue entre 1 et 99 %".into());
        }
        Ok(Self {
            low,
            high,
            period,
            phase,
            width,
            smooth,
            bpm: Bpm::default(),
            steps: steps::Steps::default(),
        })
    }

    pub(crate) fn set_phase(&mut self, phase: u16) {
        debug_assert!(phase < 360);
        self.phase = phase;
    }

    pub(crate) fn step_level(self, step: u8) -> u16 {
        if step % 2 == 1 {
            self.low
        } else {
            self.high
        }
    }

    /// On replay of the same assignment, only its local envelope may differ.
    /// Source levels, period, phase, native width/mode and tempo must agree.
    pub(crate) fn same_source(self, other: Self) -> bool {
        Self {
            steps: other.steps,
            ..self
        } == other
    }

    pub(crate) fn rhythm(self) -> Rhythm {
        Rhythm {
            period_ms: self.period,
            steps: 2,
        }
    }

    pub(crate) fn layer_parameters(self) -> (u16, u64, u16, &'static str) {
        (
            self.phase,
            self.rhythm().display_period(self.bpm),
            self.width,
            if self.smooth { "SMOOTH" } else { "CHASE" },
        )
    }

    /// Canonical two-step program with the phase resolved for this fixture.
    pub(crate) fn program(self) -> String {
        let mut out = format!(
            "H{}:{}:{}:{}:",
            self.low, self.high, self.period, self.phase
        );
        if self.edited() {
            self.append_steps(&mut out);
        } else {
            let mode = if self.smooth { "SMOOTH" } else { "CHASE" };
            write!(out, "{}:{mode}", self.width).unwrap();
        }
        if !self.has_slopes() {
            out.push_str(&self.bpm.proof());
        }
        out
    }

    /// Positive phase advances the cycle. Each step includes its left boundary.
    pub fn sample(&self, elapsed_ms: u64) -> u16 {
        self.sample_ticks(u128::from(elapsed_ms) * 100)
    }

    pub(crate) fn sample_ticks(&self, ticks: u128) -> u16 {
        self.sample_offset(ticks, None)
    }

    pub(crate) fn sample_offset(&self, ticks: u128, offset: Option<Offset>) -> u16 {
        if self.edited() {
            return self.sample_steps(ticks, offset);
        }
        if !self.bpm.unmodified() || offset.is_some() {
            let (elapsed, turn) = self.rhythm().fraction(ticks, self.bpm, offset);
            let cycle = turn * 1800;
            let pos = (elapsed * 1800 + u128::from(self.phase) * (cycle / 360)) % cycle;
            let split = u128::from(self.width) * (cycle / 100);
            let (start, end, t, span) = if pos < split {
                (self.low, self.high, pos, split)
            } else {
                (self.high, self.low, pos - split, cycle - split)
            };
            if !self.smooth {
                return start;
            }
            return ((u128::from(start) * (span - t) + u128::from(end) * t + span / 2) / span)
                as u16;
        }
        // lcm(360, 100) represents degree offsets, percentages and hundredths
        // of a millisecond. Reduce before scaling, including across u64::MAX.
        const SCALE: u64 = 1800;
        let period = u64::from(self.period);
        let cycle = period * SCALE;
        let offset = u64::from(self.phase) * (cycle / 360);
        let elapsed = (ticks % u128::from(period * 100)) as u64;
        let pos = (elapsed * (SCALE / 100) + offset) % cycle;
        let split = u64::from(self.width) * (cycle / 100);
        let (start, end, t, span) = if pos < split {
            (self.low, self.high, pos, split)
        } else {
            (self.high, self.low, pos - split, cycle - split)
        };
        if !self.smooth {
            return start;
        }
        // Both spans are positive. Weighted sum <= 65535 * u32::MAX * SCALE.
        ((u64::from(start) * (span - t) + u64::from(end) * t + span / 2) / span) as u16
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validated_ranges() {
        for (period, phase, width) in [(0, 0, 50), (1, 0, 50), (2, 360, 50), (2, 0, 0), (2, 0, 100)]
        {
            assert!(Phaser::new(0, 65535, period, phase, width, true).is_err());
        }
        let min = Phaser::new(0, 65535, 2, 0, 50, false).unwrap();
        assert_eq!([0, 1, 2].map(|t| min.sample(t)), [0, 65535, 0]);
    }

    #[test]
    fn quarter_width_chase_with_phase_spread() {
        let chase = |phase| Phaser::new(12, 500, 1000, phase, 25, false).unwrap();
        assert_eq!(
            [0, 249, 250, 999, 1000].map(|t| chase(0).sample(t)),
            [12, 12, 500, 500, 12]
        );
        assert_eq!(
            [0, 90, 180, 270].map(|p| chase(p).sample(250)),
            [500, 500, 500, 12]
        );
        let odd = Phaser::new(0, 1, 7, 0, 50, false).unwrap();
        assert_eq!([3, 4].map(|t| odd.sample(t)), [0, 1]);
    }

    #[test]
    fn linear_interpolation_and_rounding() {
        let p = Phaser::new(0, 65535, 1000, 0, 25, true).unwrap();
        assert_eq!(
            [0, 125, 250, 625, 1000].map(|t| p.sample(t)),
            [0, 32768, 65535, 32768, 0]
        );
        let inverted = Phaser::new(1200, 0, 7, 90, 25, true).unwrap();
        assert_eq!(inverted.sample(0), 0);
        assert_eq!(inverted.sample(1), 229);
    }

    #[test]
    fn seeks_and_extreme_inputs() {
        for period in [2, 101, 1000, u32::MAX] {
            for width in [1, 99] {
                let p = Phaser::new(65535, 65534, period, 359, width, true).unwrap();
                for t in [u64::MAX, 600_000, 0, 17, 4_294_967_294] {
                    let value = p.sample(t);
                    assert_eq!(value, p.sample(t % u64::from(period)));
                    assert!(value >= 65534);
                }
            }
        }
    }
}
