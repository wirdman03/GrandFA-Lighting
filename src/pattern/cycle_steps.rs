//! Fixed-cost transition settings on one assignment, never on the motif.
//! Big-endian bytes avoid imposing u64 alignment on every programmed value.
use super::{Pattern, UNIT};
use std::fmt::Write;

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(crate) struct Transitions([u8; 8]);

impl Transitions {
    // Zero = use the source ratio. An explicit 0..100% uses codes 1..101.
    // Bits 62..56 set ALL. Four 14-bit exceptions follow in step order.
    // An unused slot is all zeroes. Step numbers start at 1, so a native
    // exception under an explicit ALL still occupies a nonzero slot.
    pub(crate) fn empty(self) -> bool {
        self.0 == [0; 8]
    }

    pub(crate) fn bytes(self) -> [u8; 8] {
        self.0
    }

    fn exceptions(self) -> impl Iterator<Item = (u8, u8)> {
        let bits = u64::from_be_bytes(self.0);
        [42, 28, 14, 0]
            .into_iter()
            .map(move |shift| {
                let slot = bits >> shift;
                (((slot >> 7) & 127) as u8, (slot & 127) as u8)
            })
            .take_while(|&(step, _)| step != 0)
    }

    /// The editor checks the step against the current motif separately.
    /// Dormant slots count towards capacity, even during a temporary shrink.
    pub(crate) fn with(self, step: Option<u8>, percent: Option<u8>) -> Result<Self, &'static str> {
        debug_assert!(percent.is_none_or(|n| n <= 100));
        let code = percent.map_or(0, |n| n + 1);
        let Some(step) = step else {
            let mut value = Self::default();
            value.0[0] = code;
            return Ok(value);
        };
        debug_assert!((1..=64).contains(&step));
        let mut slots = [0u16; 4];
        let mut len = 0;
        let pack = |i: u8, v: u8| (u16::from(i) << 7) | u16::from(v);
        for (i, v) in self.exceptions() {
            if i != step {
                slots[len] = pack(i, v);
                len += 1;
            }
        }
        let all = self.0[0];
        if code != all {
            if len == slots.len() {
                return Err("quatre exceptions de transition déjà définies");
            }
            slots[len] = pack(step, code);
            slots[..=len].sort_unstable();
        }
        let bits = slots
            .into_iter()
            .fold(u64::from(all), |bits, slot| (bits << 14) | u64::from(slot));
        Ok(Self(bits.to_be_bytes()))
    }

    /// None means historical outgoing fades. Some(0) keeps the native
    /// fade duration, now into the current target. At most four probes.
    pub(super) fn incoming(self, count: u8, step: u8) -> Option<u8> {
        let mut code = self.0[0];
        let mut explicit = if code == 0 { 0 } else { count };
        for (i, v) in self.exceptions() {
            if i > count {
                break;
            }
            if i == step {
                code = v;
            }
            if v == 0 {
                explicit -= 1;
            } else if self.0[0] == 0 {
                explicit += 1;
            }
        }
        (explicit != 0).then_some(code)
    }

    pub(crate) fn append_layer(self, out: &mut String, pattern: &Pattern) {
        if self.empty() {
            out.push_str(pattern.transition());
        } else if self.incoming(pattern.rhythm().steps, 1).is_none() {
            out.push_str("OUTKEEP");
        } else if self.exceptions().next().is_some() {
            out.push_str("INMIX");
        } else {
            write!(out, "IN{}", self.0[0] - 1).unwrap();
        }
    }

    pub(crate) fn append_view(self, out: &mut String, pattern: &Pattern, step: u8) {
        let percent = |out: &mut String, code| match code {
            0 => out.push('-'),
            n => write!(out, "{}", n - 1).unwrap(),
        };
        if let Some(s) = pattern.steps.get(usize::from(step - 1)) {
            let curve = s.curve.suffix().strip_prefix(':').unwrap_or("LIN");
            write!(
                out,
                "{}@{}@{curve}@",
                (s.ramp - s.start) / UNIT,
                (s.end - s.ramp) / UNIT
            )
            .unwrap();
        } else {
            out.push_str("-@-@-@");
        }
        percent(out, self.0[0]);
        out.push('@');
        let mut first = true;
        for (i, v) in self.exceptions() {
            if !first {
                out.push(',');
            }
            first = false;
            write!(out, "{i}:").unwrap();
            percent(out, v);
        }
        if first {
            out.push('-');
        }
        out.push_str(if self.incoming(pattern.rhythm().steps, step).is_some() {
            "@IN"
        } else {
            "@OUT"
        });
    }
}

impl Pattern {
    // One binary search (in sample), even when the source duration, phase,
    // tempo and measure differ. No floating point or allocation here.
    pub(super) fn incoming_level(
        &self,
        index: usize,
        pos: u128,
        scale: u128,
        clock: super::Clock,
    ) -> Option<i32> {
        let code = clock
            .transitions
            .incoming(self.steps.len() as u8, index as u8 + 1)?;
        let step = &self.steps[index];
        let elapsed = pos - u128::from(step.start) * scale;
        let (t, d) = if code == 0 {
            (elapsed, u128::from(step.end - step.ramp) * scale)
        } else {
            let span = u128::from(step.end - step.start) * scale;
            (elapsed * 100, span * u128::from(code - 1))
        };
        if t >= d {
            return Some(step.level);
        }
        let previous = if index == 0 {
            self.steps.len() - 1
        } else {
            index - 1
        };
        if let Some(shape) = self.shaped(previous, clock.slopes) {
            return Some(shape.at(t, d));
        }
        // span < 2^83. With percentages and the curve's 2^32 normalization
        // every intermediate fits in u128. Relative levels remain signed.
        Some(
            step.curve
                .interpolate(self.steps[previous].level, step.level, t, d),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::Transitions;

    #[test]
    fn full_index_space_and_all_percentages_round_trip_without_aliasing() {
        assert_eq!(std::mem::size_of::<Transitions>(), 8);
        assert_eq!(std::mem::align_of::<Transitions>(), 1);
        for all in [None, Some(0), Some(35), Some(100)] {
            let common = Transitions::default().with(None, all).unwrap();
            for i in 1..=64 {
                for choice in std::iter::once(None).chain((0..=100).map(Some)) {
                    let t = common.with(Some(i), choice).unwrap();
                    assert_eq!(t == common, choice == all);
                    let oracle = |index| {
                        let value = if index == i { choice } else { all };
                        (all.is_some() || choice.is_some()).then_some(value.map_or(0, |n| n + 1))
                    };
                    assert_eq!(t.incoming(64, i), oracle(i));
                    let other = if i == 64 { 1 } else { i + 1 };
                    assert_eq!(t.incoming(64, other), oracle(other));
                    assert_eq!(t.with(Some(i), all).unwrap(), common);
                    assert_eq!(t.with(None, None).unwrap(), Transitions::default());
                }
            }
        }
    }

    #[test]
    fn all_subsets_of_native_overrides_use_current_step_count() {
        for mask in 0..16 {
            let mut t = Transitions::default().with(None, Some(35)).unwrap();
            for i in (1..=4).rev() {
                if mask & (1 << (i - 1)) != 0 {
                    t = t.with(Some(i), None).unwrap();
                }
            }
            for count in 2..=64 {
                for step in 1..=count {
                    let is_off = |i: u8| i <= 4 && mask & (1 << (i - 1)) != 0;
                    let any = (1..=count).any(|i| !is_off(i));
                    let expected = any.then_some(if is_off(step) { 0 } else { 36 });
                    assert_eq!(t.incoming(count, step), expected);
                }
            }
        }
    }
}
