//! One bounded conversion for each new deadline. Instant is opaque. The
//! sample between two Mach reads supplies the local origin, so no offset
//! survives a suspension, clock mismatch, or interrupted render.
use std::time::Duration;

const MAX_PAIR_NS: u64 = 50_000;

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct Scale {
    pub numer: u32,
    pub denom: u32,
}

impl Scale {
    /// The timebase converts Mach units to ns by multiplying by numer/denom.
    /// Use the *later* sample and ceil the inverse conversion. A valid pair
    /// cannot schedule early merely because its two clocks have different
    /// origins or because 1 ns is smaller than a hardware tick.
    pub fn project(self, before: u64, after: u64, remaining: Duration) -> (Option<i64>, u64) {
        if self.numer == 0 || self.denom == 0 || before > after {
            return (None, 0);
        }
        let numer = u128::from(self.numer);
        let denom = u128::from(self.denom);
        let span = (u128::from(after - before) * numer)
            .div_ceil(denom)
            .min(u128::from(u64::MAX)) as u64;
        if span > MAX_PAIR_NS || remaining.is_zero() {
            return (None, span);
        }
        let target = remaining
            .as_nanos()
            .checked_mul(denom)
            .map(|ns| ns.div_ceil(numer))
            .and_then(|ticks| ticks.checked_add(u128::from(after)))
            .and_then(|raw| i64::try_from(raw).ok());
        (target, span)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scaled_mach_clock_uses_the_later_read_and_never_truncates_a_fraction() {
        let scale = Scale {
            numer: 125,
            denom: 3,
        };
        let due = Duration::from_millis(25);
        assert_eq!(scale.project(12_000, 12_001, due), (Some(612_001), 42));
        assert_eq!(
            scale.project(12_000, 12_000, Duration::from_nanos(1)),
            (Some(12_001), 0)
        );
        for ns in 1..=100_000 {
            let (value, _) = scale.project(10, 10, Duration::from_nanos(ns));
            let ticks = value.unwrap() as u64 - 10;
            assert!(ticks * 125 >= ns * 3 && (ticks - 1) * 125 < ns * 3);
        }
    }

    #[test]
    fn clocks_with_distinct_epochs_suspend_and_resume_without_carrying_an_offset() {
        let scale = Scale { numer: 1, denom: 1 };
        let remaining = Duration::from_micros(50);
        for origin in [0, 90_000, 90_000, 90_000, 65_000_000_000_000, 7] {
            let (target, span) = scale.project(origin, origin + 3, remaining);
            assert_eq!(span, 3);
            assert_eq!(target, Some((origin + 50_003) as i64));
        }
        assert_eq!(
            scale.project(0, MAX_PAIR_NS, remaining),
            (Some(100_000), MAX_PAIR_NS)
        );
        assert_eq!(
            scale.project(0, MAX_PAIR_NS + 1, remaining),
            (None, MAX_PAIR_NS + 1)
        );
        assert_eq!(scale.project(7, 6, remaining), (None, 0));
    }

    #[test]
    fn invalid_scales_and_extreme_deadlines_never_wrap_or_arm_zero() {
        let remaining = Duration::from_millis(25);
        for scale in [
            Scale::default(),
            Scale { numer: 1, denom: 0 },
            Scale { numer: 0, denom: 1 },
        ] {
            assert_eq!(scale.project(0, 0, remaining), (None, 0));
        }
        let scale = Scale {
            numer: 1,
            denom: u32::MAX,
        };
        assert!(scale.project(0, 0, Duration::MAX).0.is_none());
        assert!(scale.project(0, 0, Duration::ZERO).0.is_none());
        assert!(scale
            .project(i64::MAX as u64, i64::MAX as u64, remaining)
            .0
            .is_none());
        assert_eq!(
            Scale {
                numer: u32::MAX,
                denom: 1
            }
            .project(0, u64::MAX, remaining),
            (None, u64::MAX)
        );
    }
}
