//! An assignment may prescribe a beat rate and a measure. Native timing, including
//! unequal step durations and the shape of each fade, remains in its source.
use std::fmt::{self, Write};
use std::num::NonZeroU8;

// Up to 6,000,000 centi-BPM fit in 23 bits. The low seven bits hold
// 0 (follow step count) or 1..64 beats, as in the compact W proof.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) struct Bpm(u32);

impl Bpm {
    // The high bit belongs to the time axis of this assignment, not to
    // the shared step list. A rate or measure edit must preserve it.
    const RETURN: u32 = 1 << 31;

    pub(crate) fn alternating(self) -> bool {
        self.0 & Self::RETURN != 0
    }

    pub(crate) fn with_return(self) -> Self {
        Self(self.0 | Self::RETURN)
    }

    fn inherit_axis(self, other: Self) -> Self {
        Self(self.0 | (other.0 & Self::RETURN))
    }

    fn new(speed: u32, beats: Option<u8>) -> Self {
        debug_assert!(speed <= 6_000_000 && beats.is_none_or(|n| (1..=64).contains(&n)));
        Self((speed << 7) | u32::from(beats.unwrap_or(0)))
    }

    pub fn parse(text: &str) -> Result<Self, String> {
        const INVALID: &str = "vitesse de 0.01 à 60000 BPM, deux décimales au maximum";
        let (whole, decimal) = match text.split_once('.') {
            None => (text, 0),
            Some((s, part))
                if (1..=2).contains(&part.len()) && part.bytes().all(|b| b.is_ascii_digit()) =>
            {
                (
                    s,
                    part.parse::<u32>().map_err(|_| INVALID)?
                        * if part.len() == 1 { 10 } else { 1 },
                )
            }
            _ => return Err(INVALID.into()),
        };
        if !(1..=5).contains(&whole.len())
            || (whole.len() > 1 && whole.starts_with('0'))
            || !whole.bytes().all(|b| b.is_ascii_digit())
        {
            return Err(INVALID.into());
        }
        let n = whole.parse::<u32>().map_err(|_| INVALID)? * 100 + decimal;
        if (1..=6_000_000).contains(&n) {
            Ok(Self::new(n, None))
        } else {
            Err(INVALID.into())
        }
    }

    pub fn between(self, end: Self, rank: u64, span: u64) -> Self {
        Self::new(
            ((u64::from(self.hundredths()) * (span - rank)
                + u64::from(end.hundredths()) * rank
                + span / 2)
                / span) as u32,
            None,
        )
    }

    pub fn hundredths(self) -> u32 {
        (self.0 & !Self::RETURN) >> 7
    }

    /// The source supplies the rate, even if the measure was changed.
    pub fn native(self) -> bool {
        self.hundredths() == 0
    }

    pub fn measure(self) -> Option<u8> {
        NonZeroU8::new((self.0 & 127) as u8).map(NonZeroU8::get)
    }

    /// Safe to use the historical sampling and plain CYCLE recall paths.
    pub fn unmodified(self) -> bool {
        self.0 == 0
    }

    pub fn with_speed(self, speed: Self) -> Self {
        Self::new(speed.hundredths(), self.measure()).inherit_axis(self)
    }

    pub fn with_measure(self, beats: Option<NonZeroU8>) -> Self {
        Self::new(self.hundredths(), beats.map(NonZeroU8::get)).inherit_axis(self)
    }

    pub fn proof(self) -> String {
        let mut out = String::new();
        if !self.native() {
            write!(out, ":B{}", self.hundredths()).unwrap();
        }
        if let Some(n) = self.measure() {
            write!(out, ":M{n}").unwrap();
        }
        out
    }
}

impl fmt::Display for Bpm {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.native() {
            return out.write_str("-");
        }
        write!(out, "{}", self.hundredths() / 100)?;
        match self.hundredths() % 100 {
            0 => Ok(()),
            n if n % 10 == 0 => write!(out, ".{}", n / 10),
            n => write!(out, ".{n:02}"),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Rhythm {
    pub period_ms: u32,
    pub steps: u8,
}

// Live FREE audition only. A changed pattern definition with a different
// duration or number of steps must not reinterpret this origin.
#[derive(Clone, Copy)]
pub(crate) struct Offset {
    rhythm: Rhythm,
    beats: u8,
    position: u128,
}

impl Rhythm {
    pub fn beats(self, rate: Bpm) -> u8 {
        rate.measure().unwrap_or(self.steps)
    }

    // Display only. The native speed is computed from the original number
    // of steps. For 64 beats on a two-step source, even u32 is too small.
    pub fn display_period(self, rate: Bpm) -> u64 {
        let beats = u64::from(self.beats(rate));
        let (num, den) = if rate.native() {
            (u64::from(self.period_ms) * beats, u64::from(self.steps))
        } else {
            (6_000_000 * beats, u64::from(rate.hundredths()))
        };
        (num + den / 2) / den
    }

    // One local tick = 1/100 ms. Keep the same integer turn length at
    // native and explicit speeds for a fixed number of beats. One minute
    // is 6,000,000 such ticks, with another factor of 100 for centi-BPM.
    const MINUTE: u128 = 600_000_000;
    fn period(self) -> u128 {
        u128::from(self.period_ms) * 100
    }
    fn turn(self, rate: Bpm) -> u128 {
        self.period() * Self::MINUTE * u128::from(self.beats(rate))
    }

    fn span(self, rate: Bpm) -> u128 {
        self.turn(rate) * if rate.alternating() { 2 } else { 1 }
    }

    // Reflect the time before applying the per-lamp phase. At integer times
    // each end sample occurs twice, just as in the discrete catalogue preview.
    // A full forward and return pair must survive a live BPM change.
    pub(super) fn reflected_ticks(self, ticks: u128, rate: Bpm, offset: Option<Offset>) -> u128 {
        debug_assert!(rate.alternating());
        let period = self.period();
        let position = self.position(ticks, rate, offset) * period / self.turn(rate);
        let back = (2 * period - 100).saturating_sub(position);
        position.min(period - 100).min(back)
    }

    fn position(self, ticks: u128, rate: Bpm, offset: Option<Offset>) -> u128 {
        let period = self.period();
        let beats = self.beats(rate);
        let multiplier = if rate.alternating() { 2 } else { 1 };
        let base = if rate.native() {
            // Native beat = source duration / step count. Reduce before
            // multiplying so even long elapsed times keep every fraction.
            let cycle = period * u128::from(beats) * multiplier;
            (ticks % cycle * u128::from(self.steps) % cycle) * Self::MINUTE
        } else {
            let scale = Self::MINUTE * u128::from(beats) * multiplier;
            (ticks % scale * u128::from(rate.hundredths()) % scale) * period
        };
        if let Some(adj) = offset.filter(|o| o.rhythm == self && o.beats == beats) {
            (base + adj.position) % self.span(rate)
        } else {
            base
        }
    }

    // At most 64 beats and u32::MAX ms keep this denominator below 2^74.
    pub fn fraction(self, ticks: u128, rate: Bpm, offset: Option<Offset>) -> (u128, u128) {
        (self.position(ticks, rate, offset), self.turn(rate))
    }

    /// Divide both sides by a known common factor before taking the
    /// product with width fractions. Even mixed-rate live offsets are
    /// multiples of 100, because both native and explicit positions are.
    pub(super) fn width_fraction(
        self,
        ticks: u128,
        rate: Bpm,
        offset: Option<Offset>,
    ) -> (u128, u128) {
        if rate.unmodified() && offset.is_none() {
            return (ticks % self.period(), self.period());
        }
        let (pos, turn) = self.fraction(ticks, rate, offset);
        let factor = if offset.is_some() {
            100
        } else if rate.native() {
            Self::MINUTE
        } else {
            self.period()
        };
        debug_assert_eq!((pos % factor, turn % factor), (0, 0));
        (pos / factor, turn / factor)
    }

    pub fn retime(self, ticks: u128, old: Bpm, new: Bpm, offset: Option<Offset>) -> Option<Offset> {
        let beats = self.beats(new);
        if self.beats(old) != beats {
            // A new cycle length rejoins the source time axis. An old
            // fractional origin belongs only to its previous measure.
            return None;
        }
        if old.alternating() != new.alternating() {
            return None;
        }
        let turn = self.span(new);
        let position =
            (turn + self.position(ticks, old, offset) - self.position(ticks, new, None)) % turn;
        (position != 0).then_some(Offset {
            rhythm: self,
            beats,
            position,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reflected_rate_preserves_the_return_leg_and_all_origin_bits() {
        let r = Rhythm {
            period_ms: 1000,
            steps: 2,
        };
        let a = Bpm::default().with_return();
        assert!(!a.unmodified() && a.native() && a.alternating());
        let b = a.with_speed(Bpm::parse("60").unwrap());
        assert_eq!(b.hundredths(), 6000);
        assert!(b.alternating());
        assert_eq!(a.with_measure(NonZeroU8::new(64)).measure(), Some(64));
        assert!(b.with_measure(NonZeroU8::new(64)).alternating());
        let adj = r.retime(125000, a, b, None);
        for (t, expected) in [
            (125000, 74900),
            (145000, 64900),
            (234800, 20000),
            (274800, 0),
            (275000, 0),
            (295000, 10000),
        ] {
            assert_eq!(r.reflected_ticks(t, b, adj), expected, "tick {t}");
        }
        let off = r.retime(145000, b, a, adj);
        assert_eq!(r.reflected_ticks(145000, a, off), 64900);
        assert_eq!(r.reflected_ticks(165000, a, off), 44900);
        assert_eq!(
            r.reflected_ticks(u128::MAX, a, None),
            r.reflected_ticks(u128::MAX % 200000, a, None)
        );
        let max = Rhythm {
            period_ms: u32::MAX,
            steps: 64,
        };
        let high = b
            .with_speed(Bpm::parse("60000").unwrap())
            .with_measure(NonZeroU8::new(64));
        assert!(max.reflected_ticks(u128::MAX, high, None) < u128::from(u32::MAX) * 100);
    }

    #[test]
    fn packing_preserves_explicit_measure_and_exact_legacy_speed_strings() {
        assert_eq!(std::mem::size_of::<Bpm>(), 4);
        for beats in 0..=64 {
            let measure = NonZeroU8::new(beats);
            let native = Bpm::default().with_measure(measure);
            let suffix = if beats == 0 {
                String::new()
            } else {
                format!(":M{beats}")
            };
            assert_eq!(native.proof(), suffix);
            assert_eq!(native.unmodified(), beats == 0);
            for (text, speed, display) in [
                ("0.01", 1, "0.01"),
                ("0.1", 10, "0.1"),
                ("1.27", 127, "1.27"),
                ("1.28", 128, "1.28"),
                ("120.50", 12050, "120.5"),
                ("16384", 1638400, "16384"),
                ("41943.04", 4194304, "41943.04"),
                ("59999.99", 5999999, "59999.99"),
                ("60000.00", 6000000, "60000"),
            ] {
                let base = Bpm::parse(text).unwrap();
                let edited = native.with_speed(base);
                assert_eq!(edited, base.with_measure(measure));
                assert_eq!(edited.hundredths(), speed);
                assert_eq!(edited.measure(), measure.map(NonZeroU8::get));
                assert_eq!(edited.to_string(), display);
                assert_eq!(edited.proof(), format!(":B{speed}{suffix}"));
                assert_eq!(edited.with_speed(Bpm::default()), native);
                assert_eq!(edited.with_measure(None), base);
                assert_eq!(
                    edited.between(Bpm::default(), 1, 2).hundredths(),
                    speed.div_ceil(2)
                );
            }
        }
    }
}
