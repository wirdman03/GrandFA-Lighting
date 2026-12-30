//! Release envelopes for both absolute and signed tracks.
//!
//! After the last fade, the render loop can skip every lookup in this table.
//! Keep the entries until a normal edit prunes them. A read at an earlier
//! simulated time must still yield the same value, independent of read order.
use super::{priority::Candidate, relative::lerp, Key, Map};

struct Release {
    held: Candidate,
    start: u64,
    fade: u64,
}
impl Release {
    fn last(&self) -> u64 {
        self.start.saturating_add(self.fade - 1)
    }
}

#[derive(Default)]
pub(super) struct Releases {
    rows: Map<Key, Release>,
    // Inclusive upper bound. Replacing a row can only make it conservative.
    last: u64,
}

impl Releases {
    pub fn hold(&mut self, k: Key, held: Candidate, start: u64, fade: u64) {
        debug_assert_ne!(fade, 0);
        let row = Release { held, start, fade };
        self.last = self.last.max(row.last());
        self.rows.insert(k, row);
    }
    pub fn retain(&mut self, now: Option<u64>, mut keep: impl FnMut(Key, u16) -> bool) {
        self.last = 0;
        self.rows.retain(|k, r| {
            let valid =
                now.is_none_or(|t| t.saturating_sub(r.start) < r.fade) && keep(*k, r.held.source);
            if valid {
                self.last = self.last.max(r.last());
            }
            valid
        });
    }
    pub fn clear(&mut self) {
        self.rows.clear();
        self.last = 0;
    }
    // Conservative until the stored last tick. Do not prune dormant
    // releases or walk all channels to guard a replacement on the renderer.
    pub fn pending(&self, now: u64) -> bool {
        now <= self.last && !self.is_empty()
    }
    pub fn is_empty(&self) -> bool {
        self.rows.is_empty()
    }
    fn active(
        &self,
        k: Key,
        now: u64,
        best: Candidate,
        above: bool,
    ) -> Option<(Candidate, u64, u64)> {
        if now > self.last {
            return None;
        }
        let r = self.rows.get(&k)?;
        let dt = now.saturating_sub(r.start);
        (dt < r.fade && r.held.elevated() == above && r.held.covers(best))
            .then_some((r.held, dt, r.fade))
    }
    pub fn mix(&self, k: Key, now: u64, best: Candidate) -> Candidate {
        match self.active(k, now, best, false) {
            Some((held, dt, fade)) => Candidate {
                value: lerp(held.value, best.value, dt, fade),
                releasing: true,
                ..held
            },
            None => best,
        }
    }
    pub fn upper(&self, k: Key, now: u64, best: Candidate) -> Option<(Candidate, u64, u64)> {
        self.active(k, now, best, true)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::engine::priority::Mode;

    #[test]
    fn late_samples_do_not_destroy_fades_or_overflow_at_clock_limit() {
        let mut fades = Releases::default();
        let k = (1, "DIM");
        let base = Candidate::home(20);
        let held = Candidate {
            source: 2,
            priority: 90,
            value: -20,
            ..base
        };
        fades.hold(k, held, 3, 4);
        assert_eq!(fades.last, 6);
        assert_eq!(fades.mix(k, 7, base).value, 20);
        assert_eq!(fades.mix(k, 6, base).value, 10);
        assert_eq!(fades.mix(k, 5, base).value, 0);
        assert_eq!(fades.mix(k, 1, base).value, -20);
        fades.hold(k, held, u64::MAX - 1, 4);
        assert_eq!(fades.mix(k, u64::MAX, base).value, -10);
        fades.retain(Some(u64::MAX), |_, _| true);
        assert_eq!(fades.last, u64::MAX);
        assert!(fades.mix(k, u64::MAX, base).releasing);
    }

    #[test]
    fn replacement_and_inheritance_keep_remaining_upper_and_lower_layers() {
        let mut fades = Releases::default();
        let k = (1, "DIM");
        let p = (2, "PAN");
        let base = Candidate::home(0);
        let held = Candidate {
            source: 1,
            priority: 1,
            value: 100,
            ..base
        };
        let high = Candidate {
            source: 2,
            mode: Mode::Super,
            ..held
        };
        fades.hold(k, held, 0, 900);
        fades.hold(k, held, 0, 100);
        fades.hold(p, high, 10, 200);
        assert!(!fades.mix(p, 55, base).releasing);
        assert!(fades.upper(p, 209, base).is_some());
        assert!(fades.upper(p, 210, base).is_none());
        assert_eq!(fades.mix(k, 55, base).value, 45);
        fades.retain(Some(100), |_, _| true);
        assert_eq!(fades.last, 209);
        assert!(!fades.mix(k, 55, base).releasing);
        fades.retain(None, |_, source| source != 2);
        assert!(fades.is_empty());
        fades.hold(k, held, 0, 1);
        assert!(fades.mix(k, 0, base).releasing);
        fades.clear();
        assert!(!fades.mix(k, 0, base).releasing);
    }
}
