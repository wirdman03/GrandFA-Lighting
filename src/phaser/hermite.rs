//! Exact integer Hermite interpolation for two directed level tangents.
//! The level is rounded only after shaping, before the two layers are mixed.
use super::Slope;

const FULL: i32 = u16::MAX as i32;
const BIAS: i32 = 2 * FULL;

pub(super) fn sample(from: u16, to: u16, accel: Slope, decel: Slope, t: u128, span: u128) -> u16 {
    debug_assert!(span < 1 << 103);
    Ramp::new([i32::from(from), i32::from(to)], [accel, decel], false).at(t, span) as u16
}

pub(crate) struct Ramp {
    from: i32,
    to: i32,
    accel: Slope,
    decel: Slope,
    relative: bool,
}

fn reduce(t: u128, d: u128) -> (u128, u128) {
    let (mut a, mut b) = (d, t);
    while b != 0 {
        (a, b) = (b, a % b);
    }
    (t / a, d / a)
}

impl Ramp {
    pub(crate) fn new([from, to]: [i32; 2], [accel, decel]: [Slope; 2], relative: bool) -> Self {
        Self {
            from,
            to,
            accel,
            decel,
            relative,
        }
    }

    fn coefficients(&self) -> [u64; 4] {
        // Shift signed levels by twice full scale. This keeps every
        // Bernstein control nonnegative even for a reversed Free tangent.
        // The interior coefficients include their factor 3, and the bias
        // includes a half-code. Negative ties are corrected in finish().
        let delta = self.to - self.from;
        let [a, b] = [self.from, self.to].map(|v| (v + BIAS) * 100 + 50);
        [
            a,
            3 * a + self.accel.tangent(delta),
            3 * b - self.decel.tangent(delta),
            b,
        ]
        .map(|n| {
            debug_assert!((0..1 << 27).contains(&n));
            n as u64
        })
    }

    fn finish(&self, q: u128, exact: bool) -> i32 {
        // Exact shifted integer up to BIAS = a negative half code.
        let mut value = q as i32 - BIAS;
        if value <= 0 && exact {
            value -= 1;
        }
        value.clamp(if self.relative { -FULL } else { 0 }, FULL)
    }

    pub(crate) fn at(&self, t: u128, span: u128) -> i32 {
        debug_assert!(t < span);
        if t == 0 || self.from == self.to {
            return self.from;
        }
        let (x, d) = if span > 1 << 32 {
            reduce(t, span)
        } else {
            (t, span)
        };
        let y = d - x;
        if d > 1 << 32 {
            return self.wide(Wide::new(x), Wide::new(y));
        }
        // Four unweighted monomials sum to <= d³. Even with both layers'
        // full signed range, the biased numerator fits in 27 + 3*32 bits.
        let [a, b, c, e] = self.coefficients().map(u128::from);
        let sum = (a * y + b * x) * y * y + (c * y + e * x) * x * x;
        let unit = 100 * d * d * d;
        self.finish(sum / unit, sum % unit == 0)
    }

    /// Width-edited steps stretch their own hold and fade. The ratio of
    /// the two remains exact even with unrelated tempo and measure grids.
    pub(crate) fn width_sample(&self, t: u128, d: u128, [width, hold, fade]: [u64; 3]) -> i32 {
        debug_assert!(
            t < d && d < 1 << 127 && hold + fade <= width && width <= u64::from(u32::MAX)
        );
        if fade == 0 || self.from == self.to {
            return if hold == 0 { self.to } else { self.from };
        }
        let (width, hold, fade) = (u128::from(width), u128::from(hold), u128::from(fade));
        let (t, d) = if d.checked_mul(width).is_some() {
            (t, d)
        } else {
            reduce(t, d)
        };
        if d.checked_mul(width).is_some() {
            let Some(x) = (t * width).checked_sub(d * hold) else {
                return self.from;
            };
            let span = d * fade;
            return if x >= span { self.to } else { self.at(x, span) };
        }
        // All operands are < 2^159. Do not quantize time to fit u128.
        let t = Wide::new(t).times(Wide::new(width));
        let d = Wide::new(d);
        let start = d.times(Wide::new(hold));
        if t.less(start) {
            return self.from;
        }
        let x = t.minus(start);
        let span = d.times(Wide::new(fade));
        if !x.less(span) {
            return self.to;
        }
        self.wide(x, span.minus(x))
    }

    #[cold]
    fn wide(&self, x: Wide, y: Wide) -> i32 {
        let [a, b, c, e] = self.coefficients().map(|v| Wide::new(u128::from(v)));
        let sum = a
            .times(y)
            .plus(b.times(x))
            .times(y)
            .times(y)
            .plus(c.times(y).plus(e.times(x)).times(x).times(x));
        let span = x.plus(y);
        let unit = Wide::new(100).times(span).times(span).times(span);
        // Truncate by matching words, keeping 24..88 bits of the divisor.
        // For a quotient below 2^21 this never underestimates and can only
        // overshoot by one. Verify the full product and test for a true tie.
        let high = unit.0.iter().rposition(|&n| n != 0).unwrap();
        debug_assert!((1..8).contains(&high));
        let i = high - usize::from(unit.0[high] < 1 << 24);
        let top =
            |n: Wide| (u128::from(n.0.get(i + 1).copied().unwrap_or(0)) << 64) | u128::from(n.0[i]);
        let mut q = top(sum) / top(unit);
        let mut threshold = unit.times(Wide::new(q));
        if sum.less(threshold) {
            q -= 1;
            threshold = threshold.minus(unit);
        }
        self.finish(q, sum == threshold)
    }
}

// 27 + 3*(127+32) = 504 bits worst case. Operands passed on the
// right of times() have at most three little-endian 64-bit words.
#[derive(Clone, Copy, PartialEq, Eq)]
struct Wide([u64; 8]);

impl Wide {
    fn new(n: u128) -> Self {
        Self([n as u64, (n >> 64) as u64, 0, 0, 0, 0, 0, 0])
    }

    fn less(&self, other: Self) -> bool {
        self.0.iter().rev().lt(other.0.iter().rev())
    }

    fn times(self, n: Self) -> Self {
        let mut out = [0; 8];
        debug_assert!(n.0[3..].iter().all(|&v| v == 0));
        for (shift, &word) in n.0[..3].iter().enumerate() {
            if word == 0 {
                continue;
            }
            let mut carry = 0;
            for (slot, limb) in out[shift..].iter_mut().zip(self.0) {
                // (2^64-1)^2 + 2*(2^64-1) = 2^128-1.
                let v = u128::from(limb) * u128::from(word) + u128::from(*slot) + carry;
                *slot = v as u64;
                carry = v >> 64;
            }
            debug_assert_eq!(carry, 0);
            debug_assert!(self.0[8 - shift..].iter().all(|&v| v == 0));
        }
        Self(out)
    }

    fn plus(mut self, other: Self) -> Self {
        let mut carry = 0;
        for (slot, limb) in self.0.iter_mut().zip(other.0) {
            let v = u128::from(*slot) + u128::from(limb) + carry;
            *slot = v as u64;
            carry = v >> 64;
        }
        debug_assert_eq!(carry, 0);
        self
    }

    fn minus(mut self, other: Self) -> Self {
        let mut borrow = 0;
        for (slot, limb) in self.0.iter_mut().zip(other.0) {
            let v = (1u128 << 64) + u128::from(*slot) - u128::from(limb) - borrow;
            *slot = v as u64;
            borrow = 1 - (v >> 64);
        }
        debug_assert_eq!(borrow, 0);
        self
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn monotone_proportional_extremes_and_changed_direction() {
        let settings = ["P-100", "P-99", "P-50", "P0", "P20", "P100", "P199", "P200"]
            .map(|s| Slope::parse(s).unwrap());
        for a in settings {
            for b in settings {
                let mut last = (0, u16::MAX);
                for t in 0..512 {
                    let next = (
                        sample(20, 62000, a, b, t, 512),
                        sample(62000, 20, a, b, t, 512),
                    );
                    assert!((20..=62000).contains(&next.0) && (20..=62000).contains(&next.1));
                    assert!(next.0 >= last.0 && next.1 <= last.1);
                    last = next;
                }
            }
        }
    }

    #[test]
    fn wide_fraction_and_stationary_half_code_are_exact_to_the_adjacent_tick() {
        // With both endpoint slopes at 3, the cubic crosses y=1/2 with
        // zero derivative. At t = d/2 ± 1 it differs by only 4 / d³.
        let p = Slope::parse("P200").unwrap();
        for shift in 32..=103 {
            let d = (1u128 << shift) - 2;
            for (from, to, expected) in [
                (0, 1, [0, 1, 1]),
                (1, 0, [1, 1, 0]),
                (65534, 65535, [65534, 65535, 65535]),
                (65535, 65534, [65535, 65535, 65534]),
            ] {
                assert_eq!(
                    [d / 2 - 1, d / 2, d / 2 + 1].map(|t| sample(from, to, p, p, t, d)),
                    expected,
                    "{shift}"
                );
            }
        }
    }
}

#[cfg(test)]
mod signed_tests {
    use super::*;

    #[test]
    fn scaled_159_bit_inputs_keep_holds_and_true_signed_ties() {
        let ends = [Slope::parse("P200").unwrap(); 2];
        let w = u64::from(u32::MAX);
        let d = (1u128 << 127) - 2;
        for (levels, expected) in [
            ([-1, 0], [-1, -1, 0]),
            ([0, -1], [0, -1, -1]),
            ([0, 1], [0, 1, 1]),
            ([1, 0], [1, 1, 0]),
            ([-65535, -65534], [-65535, -65535, -65534]),
            ([65534, 65535], [65534, 65535, 65535]),
        ] {
            let shape = Ramp::new(levels, ends, true);
            // At x=1/2±1/d the curve differs from the half code by 4/d³.
            assert_eq!(
                [d / 2 - 1, d / 2, d / 2 + 1].map(|t| shape.width_sample(t, d, [w, 0, w])),
                expected
            );
            // A one-unit ramp between a long hold and a long trailing hold.
            let narrow = [w, w / 2, 1];
            assert_eq!(
                [d / 2 - 1, d / 2, d / 2 + 1].map(|t| shape.width_sample(t, d, narrow)),
                expected
            );
            assert_eq!(shape.width_sample(d / 4, d, narrow), levels[0]);
            assert_eq!(shape.width_sample(3 * (d / 4), d, narrow), levels[1]);
            assert_eq!(shape.width_sample(1, d, [w, w, 0]), levels[0]);
            assert_eq!(shape.width_sample(1, d, [w, 0, 0]), levels[1]);
        }
    }

    #[test]
    fn signed_reflection_is_exact_across_all_size_boundaries() {
        let ends = [Slope::parse("F200").unwrap(), Slope::parse("P-99").unwrap()];
        let a = Ramp::new([-65535, 65535], ends, true);
        let b = Ramp::new([65535, -65535], ends, true);
        let width = [u64::from(u32::MAX), 1, u64::from(u32::MAX) - 1];
        for shift in 2..128 {
            let d = (1u128 << shift) - 1;
            for t in [0, 1, d / 7, d / 2, d / 2 + 1, d - 1] {
                assert_eq!(a.width_sample(t, d, width), -b.width_sample(t, d, width));
            }
        }
    }
}
