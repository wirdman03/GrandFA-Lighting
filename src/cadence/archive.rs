//! One-based ordinals for browsing a bounded set of incidents. The cursor
//! never shifts an older request to a newer record after the buffer wraps.
pub(super) const DEPTH: usize = 256;
pub(super) const LIMIT: usize = 8;

pub(super) struct Archive<T> {
    rows: Box<[T]>,
    next: usize,
    pub(super) count: u64,
}

impl<T: Default + Clone> Default for Archive<T> {
    fn default() -> Self {
        Self {
            rows: vec![T::default(); DEPTH].into_boxed_slice(),
            next: 0,
            count: 0,
        }
    }
}

impl<T> Archive<T> {
    pub(super) fn push(&mut self, row: T) {
        self.rows[self.next] = row;
        self.next = (self.next + 1) % DEPTH;
        self.count = self.count.saturating_add(1);
    }

    /// The regular snapshot can be empty, even before the first frame.
    pub(super) fn latest(&self) -> impl DoubleEndedIterator<Item = &T> + ExactSizeIterator {
        self.records(0, self.count.min(LIMIT as u64) as usize)
    }

    /// Oldest first. A partial overwrite must be explicitly distinguished
    /// from a short first page. Saturated ordinals no longer identify a page.
    pub(super) fn page(
        &self,
        end: u64,
    ) -> Result<Option<impl DoubleEndedIterator<Item = &T> + ExactSizeIterator>, String> {
        if end == 0 || end > self.count || self.count == u64::MAX {
            return Err("Rang de mesure indisponible".into());
        }
        let len = end.min(LIMIT as u64) as usize;
        let back = self.count - end;
        if back > (DEPTH - len) as u64 {
            return Ok(None);
        }
        Ok(Some(self.records(back as usize, len)))
    }

    fn records(
        &self,
        back: usize,
        len: usize,
    ) -> impl DoubleEndedIterator<Item = &T> + ExactSizeIterator {
        let start = self.next + DEPTH - back - len;
        (0..len).map(move |i| &self.rows[(start + i) % DEPTH])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_duplicate_or_shift_even_across_a_wrap_while_reading() {
        let mut h = Archive::<u64>::default();
        assert!(h.page(0).is_err());
        assert!(h.page(1).is_err());
        for n in 1..=300 {
            h.push(n);
        }
        let high = h.count;
        let newest: Vec<_> = h.latest().copied().collect();
        assert_eq!(newest, (293..=300).collect::<Vec<_>>());
        assert_eq!(h.page(52).unwrap().unwrap().next(), Some(&45));
        assert!(h.page(51).unwrap().is_none());
        assert!(h.page(301).is_err());
        for n in 301..=312 {
            h.push(n);
            let older = h.page(high - 8).unwrap().unwrap().copied();
            assert!(older.eq(285..=292));
            assert!(h.page(52).unwrap().is_none());
        }
        h.count = u64::MAX;
        assert!(h.page(u64::MAX).is_err());
        assert_eq!(h.latest().next_back(), Some(&312));
    }

    #[test]
    fn pages_match_every_retained_prefix_for_several_turns() {
        let mut h = Archive::<usize>::default();
        for n in 1..=DEPTH * 3 {
            h.push(n);
            for end in 1..=n {
                let low = end.saturating_sub(LIMIT - 1).max(1);
                match h.page(end as u64).unwrap() {
                    Some(page) => {
                        assert!(n - low < DEPTH);
                        assert!(page.copied().eq(low..=end));
                    }
                    None => assert!(n - low >= DEPTH),
                }
            }
        }
    }
}
