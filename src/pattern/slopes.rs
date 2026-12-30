//! Per-assignment slope settings. A common value on each layer and two
//! shared exceptions fit in seven bytes, including the explicit Off code.
use super::Pattern;
use crate::phaser::{Ramp, Slope};
use std::fmt::Write;

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(crate) struct Slopes([u8; 7]);

impl Slopes {
    pub(crate) fn empty(self) -> bool {
        self.0 == [0; 7]
    }
    pub(crate) fn bytes(self) -> [u8; 7] {
        self.0
    }

    fn bits(self) -> u64 {
        let mut bytes = [0; 8];
        bytes[1..].copy_from_slice(&self.0);
        u64::from_be_bytes(bytes)
    }

    fn common(self, decel: bool) -> Slope {
        let shift = if decel { 36 } else { 46 };
        Slope::from_code(((self.bits() >> shift) & 1023) as u16)
    }

    // Slots are sorted by (layer, 1-based index), then padded with zeroes.
    fn slots(self) -> impl Iterator<Item = (bool, u8, Slope)> {
        let bits = self.bits();
        [18, 0]
            .into_iter()
            .map(move |shift| {
                let v = bits >> shift;
                (
                    v & (1 << 17) != 0,
                    ((v >> 10) & 127) as u8,
                    Slope::from_code((v & 1023) as u16),
                )
            })
            .take_while(|&(_, i, _)| i != 0)
    }

    pub(crate) fn with(
        self,
        count: u8,
        step: Option<u8>,
        decel: bool,
        value: Slope,
    ) -> Result<Self, &'static str> {
        let mut common = [self.common(false), self.common(true)];
        let mut slots = [0u32; 2];
        let mut len = 0;
        let mut removed = false;
        let pack = |d: bool, i: u8, v: Slope| {
            (u32::from(d) << 17) | (u32::from(i) << 10) | u32::from(v.code())
        };
        for (d, i, v) in self.slots() {
            if d == decel && step.is_none_or(|s| s == i) {
                removed = true;
            } else {
                slots[len] = pack(d, i, v);
                len += 1;
            }
        }
        let shared = &mut common[usize::from(decel)];
        if let Some(i) = step {
            // An absent index may only release its own dormant exception.
            if i > count && !(removed && value == *shared) {
                return Err("pas absent du motif");
            }
            if value != *shared {
                if len == 2 {
                    return Err(
                        "deux exceptions déjà définies, limite partagée par Accel et Decel",
                    );
                }
                slots[len] = pack(decel, i, value);
                slots[..=len].sort_unstable();
            }
        } else {
            *shared = value;
        }
        let bits = (u64::from(common[0].code()) << 46)
            | (u64::from(common[1].code()) << 36)
            | (u64::from(slots[0]) << 18)
            | u64::from(slots[1]);
        let mut out = Self::default();
        out.0.copy_from_slice(&bits.to_be_bytes()[1..]);
        Ok(out)
    }

    fn directed(self, source: u8, target: u8) -> [Slope; 2] {
        let mut pair = [self.common(false), self.common(true)];
        for (d, i, v) in self.slots() {
            if i == if d { target } else { source } {
                pair[usize::from(d)] = v;
            }
        }
        pair
    }

    fn append_exceptions(self, out: &mut String, decel: bool, link: char, separator: char) {
        let mut any = false;
        for (d, i, v) in self.slots() {
            if d == decel {
                if any {
                    out.push(separator);
                }
                write!(out, "{i}{link}{v}").unwrap();
                any = true;
            }
        }
        if !any {
            out.push('-');
        }
    }

    pub(crate) fn append_view(self, out: &mut String) {
        if self.empty() {
            return;
        }
        out.push_str("@S");
        for d in [false, true] {
            write!(out, "@{}@", self.common(d)).unwrap();
            self.append_exceptions(out, d, ':', ',');
        }
    }

    pub(crate) fn append_layer(self, out: &mut String, count: u8, decel: bool) {
        write!(out, "{count}:{}:", self.common(decel)).unwrap();
        self.append_exceptions(out, decel, '/', '+');
    }
}

impl Pattern {
    /// A slope changes only a directed segment's curve. With both ends Off,
    /// retain the original curve and its original rounding implementation.
    pub(super) fn shaped(&self, source: usize, slopes: Slopes) -> Option<Ramp> {
        if slopes.empty() {
            return None;
        }
        let target = if source + 1 == self.steps.len() {
            0
        } else {
            source + 1
        };
        let pair = slopes.directed(source as u8 + 1, target as u8 + 1);
        if pair == [Slope::OFF; 2] {
            return None;
        }
        Some(Ramp::new(
            [self.steps[source].level, self.steps[target].level],
            pair,
            self.relative,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn full_slot_domain_and_canonical_order_preserve_explicit_off_under_all() {
        assert_eq!(std::mem::size_of::<Slopes>(), 7);
        assert_eq!(std::mem::align_of::<Slopes>(), 1);
        for side in [false, true] {
            let common = Slope::parse(if side { "F200" } else { "P0" }).unwrap();
            let base = Slopes::default().with(64, None, side, common).unwrap();
            for i in 1..=64 {
                let previous = if i == 1 { 64 } else { i - 1 };
                let next = if i == 64 { 1 } else { i + 1 };
                for code in 0..=602 {
                    let v = Slope::from_code(code);
                    let one = base.with(64, Some(i), side, v).unwrap();
                    assert_eq!(one == base, v == common);
                    let mate = Slope::parse("F0").unwrap();
                    let other = if side { previous } else { next };
                    let two = one.with(64, Some(other), !side, mate).unwrap();
                    let reverse = base
                        .with(64, Some(other), !side, mate)
                        .unwrap()
                        .with(64, Some(i), side, v)
                        .unwrap();
                    assert_eq!(two, reverse);
                    if side {
                        assert_eq!(two.directed(previous, i), [mate, v]);
                        assert_eq!(two.directed(i, next), [Slope::OFF, common]);
                    } else {
                        assert_eq!(two.directed(i, next), [v, mate]);
                        assert_eq!(two.directed(previous, i), [common, Slope::OFF]);
                    }
                    assert_eq!(two.with(64, None, !side, Slope::OFF).unwrap(), one);
                    assert_eq!(one.with(64, Some(i), side, common).unwrap(), base);
                }
            }
        }
    }
}
