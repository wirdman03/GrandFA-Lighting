//! Exact local interpolation, including a ratio whose direct product would
//! exceed u128. The large-input path uses no heap storage or floating point.
use super::{Curve, ONE};

fn gcd(mut a: u128, mut b: u128) -> u128 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

// floor(t * k / d), plus whether the result was exact. t < d < 2^127,
// k < 2^65. Keep the fast path to a single division and its remainder.
fn scaled(t: u128, k: u128, d: u128) -> (u128, bool) {
    debug_assert!(t < d && d < 1 << 127 && k < 1 << 65);
    if let Some(product) = t.checked_mul(k) {
        return (product / d, product % d == 0);
    }
    wide(t, k, d)
}

#[cold]
fn wide(t: u128, k: u128, d: u128) -> (u128, bool) {
    let g = gcd(d, t);
    let (t, d) = (t / g, d / g);
    let g = gcd(d, k);
    let (k, d) = (k / g, d / g);
    if let Some(product) = t.checked_mul(k) {
        return (product / d, product % d == 0);
    }
    // Prefix recurrence: append one bit of k, doubling the existing
    // quotient and remainder. Reduce before adding t, so the largest
    // intermediate is strictly below twice the original denominator.
    // k may have been divided by g, so t also needs splitting here.
    let (whole, part) = (t / d, t % d);
    let (mut quotient, mut remainder) = (0u128, 0u128);
    for bit in (0..u128::BITS - k.leading_zeros()).rev() {
        quotient *= 2;
        remainder *= 2;
        if remainder >= d {
            remainder -= d;
            quotient += 1;
        }
        if k & (1 << bit) != 0 {
            quotient += whole;
            remainder += part;
            if remainder >= d {
                remainder -= d;
                quotient += 1;
            }
        }
    }
    (quotient, remainder == 0)
}

impl Curve {
    /// Time within the step maps to hold, fade, then hold. A native
    /// outgoing step has no trailing hold. An incoming one starts fading
    /// immediately. The curve remains the one on the source step.
    pub(super) fn width_sample(
        self,
        a: i32,
        b: i32,
        t: u128,
        d: u128,
        [width, hold, fade]: [u64; 3],
    ) -> i32 {
        if fade == 0 || a == b {
            return if hold == 0 { b } else { a };
        }
        let scale = if self == Self::Linear {
            u128::from(a.abs_diff(b))
        } else {
            ONE
        };
        // Work in half codes (or halves of the original Q32 curve grid).
        // floor(floor(n/d)/fade) = floor(n/(d*fade)), even on the last tick.
        let (position, exact) = scaled(t, u128::from(width) * 2 * scale, d);
        let Some(ramp) = position.checked_sub(u128::from(hold) * 2 * scale) else {
            return a;
        };
        let fade = u128::from(fade);
        let half = ramp / fade;
        if half >= 2 * scale {
            return b;
        }
        if self != Self::Linear {
            return self.interpolate(a, b, half.div_ceil(2), ONE);
        }
        // Round the signed final level away from zero on a true tie.
        let direction = (b - a).signum();
        let value = a + direction * (half / 2) as i32;
        if half % 2 == 1 && (!exact || ramp % fade != 0 || value * direction >= 0) {
            value + direction
        } else {
            value
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extreme_quotients_and_remainders_match_arbitrary_precision_integers() {
        let d = 1u128 << 127;
        let k = u128::from(u32::MAX) << 33;
        for (t, m, n, expected, exact) in [
            (d - 29, k, d - 1, k - 1, false),
            (d / 2 + 17, k - 5, d - 57, 18_446_744_069_414_584_317, false),
            (d / 3, k, d - 89, 12_297_829_379_609_722_880, false),
            (d / 2, 1 << 64, d / 2 + 5, u128::from(u64::MAX), false),
            (d / 2 - 3, k, d - 6, 18_446_744_069_414_584_320, true),
            (d / 8, k, d - 1, 4_611_686_017_353_646_080, false),
        ] {
            assert!(t.checked_mul(m).is_none());
            assert_eq!(scaled(t, m, n), (expected, exact));
        }
    }

    #[test]
    fn exact_half_codes_and_adjacent_ticks_round_in_the_direction_of_the_level() {
        let d = (1u128 << 126) - 2;
        for (a, b, values) in [
            (1, -2, [0, -1, -1]),
            (-2, 1, [-1, -1, 0]),
            (-1, 2, [0, 1, 1]),
            (2, -1, [1, 1, 0]),
        ] {
            let width = u64::from(u32::MAX);
            assert_eq!(
                [d / 2 - 1, d / 2, d / 2 + 1].map(|t| Curve::Linear.width_sample(
                    a,
                    b,
                    t,
                    d,
                    [width, 0, width]
                )),
                values
            );
        }
    }
}
