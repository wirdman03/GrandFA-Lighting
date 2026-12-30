//! One directed tangent. Zero code means source, including in a proof.
//! P0 is an explicit assignment. It preserves a wave's linear interpolation
//! but can replace a native non-linear cycle segment with a linear one.
use std::fmt;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) struct Slope(u16);

impl Slope {
    pub(crate) const OFF: Self = Self(0);
    const P: i16 = 101;
    const F: i16 = 402;

    pub(crate) fn parse(text: &str) -> Option<Self> {
        if text == "OFF" {
            return Some(Self::OFF);
        }
        let base = match text.as_bytes().first()? {
            b'P' => Self::P,
            b'F' => Self::F,
            _ => return None,
        };
        let raw = &text[1..];
        let digits = raw.strip_prefix('-').unwrap_or(raw);
        if !(1..=3).contains(&digits.len())
            || (raw != "0" && digits.starts_with('0'))
            || !digits.bytes().all(|b| b.is_ascii_digit())
        {
            return None;
        }
        let n = raw.parse::<i16>().ok()?;
        (-100..=200).contains(&n).then(|| Self((base + n) as u16))
    }

    // Only read the private packed representation produced by this engine.
    pub(crate) fn from_code(code: u16) -> Self {
        debug_assert!(code <= 602);
        Self(code)
    }

    pub(crate) fn code(self) -> u16 {
        self.0
    }

    /// Derivative with respect to normalized ramp time, scaled by 100.
    /// The direction always comes from the source/target level pair.
    pub(super) fn tangent(self, delta: i32) -> i32 {
        match i32::from(self.0) {
            0 => 100 * delta,
            n @ 1..=301 => (n - 1) * delta,
            n => (n - 302) * delta.signum() * i32::from(u16::MAX),
        }
    }
}

impl fmt::Display for Slope {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self.0 as i16 {
            0 => f.write_str("-"),
            n @ 1..=301 => write!(f, "P{}", n - Self::P),
            n => write!(f, "F{}", n - Self::F),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_wire_code_round_trips_independently_of_the_light_output() {
        let mut codes = [false; 603];
        let off = Slope::parse("OFF").unwrap();
        assert_eq!(off.to_string(), "-");
        assert_eq!(off.code(), 0);
        codes[0] = true;
        for mode in ['P', 'F'] {
            for n in -100..=200 {
                let raw = format!("{mode}{n}");
                let slope = Slope::parse(&raw).unwrap();
                assert_eq!(slope.to_string(), raw);
                assert!(!codes[slope.code() as usize]);
                codes[slope.code() as usize] = true;
                for delta in [-65535i32, -1000, -1, 0, 1, 1000, 65535] {
                    let basis = if mode == 'P' {
                        delta
                    } else {
                        65535 * delta.signum()
                    };
                    assert_eq!(slope.tangent(delta), basis * (100 + n));
                }
            }
        }
        assert!(codes.into_iter().all(|v| v));
    }
}
