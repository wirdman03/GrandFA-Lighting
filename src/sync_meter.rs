//! Pair timestamps recorded at the two local receivers, independently of reply order.
use std::{
    collections::BTreeMap,
    sync::{Arc, Mutex, MutexGuard},
    time::Instant,
};

const WINDOW: usize = 4096;

#[derive(Clone, Default)]
pub struct Meter(Arc<Mutex<State>>);

#[derive(Default)]
struct State {
    by_id: BTreeMap<u64, Observation>,
    retired: Option<u64>,
    counts: Counts,
}

#[derive(Default, Clone, Copy)]
struct Counts {
    matched: u64,
    missed: u64,
    duplicates: u64,
    stale: u64,
    evicted: u64,
}

#[derive(Clone, Copy)]
enum Observation {
    Light(Instant),
    Video(Instant),
    Pair(i128),
    Miss,
}

fn difference(video: Instant, light: Instant) -> i128 {
    if video >= light {
        video.duration_since(light).as_micros() as i128
    } else {
        -(light.duration_since(video).as_micros() as i128)
    }
}

impl Meter {
    fn state(&self) -> MutexGuard<'_, State> {
        self.0.lock().unwrap_or_else(|e| e.into_inner())
    }

    pub fn light(&self, id: u64, at: Instant) {
        self.record(id, Observation::Light(at));
    }

    pub fn video(&self, id: u64, at: Instant) {
        self.record(id, Observation::Video(at));
    }

    pub fn miss(&self, id: u64) {
        self.record(id, Observation::Miss);
    }

    fn record(&self, id: u64, incoming: Observation) {
        use Observation::*;
        let mut s = self.state();
        if s.retired.is_some_and(|limit| id <= limit) {
            s.counts.stale += 1;
            return;
        }
        let next = match (s.by_id.get(&id).copied(), incoming) {
            (Some(Miss | Pair(_)), _) => None,
            (_, Miss) => {
                s.counts.missed += 1;
                Some(Miss)
            }
            (None, first) => Some(first),
            (Some(Light(l)), Video(v)) | (Some(Video(v)), Light(l)) => {
                s.counts.matched += 1;
                Some(Pair(difference(v, l)))
            }
            _ => None,
        };
        let Some(value) = next else {
            s.counts.duplicates += 1;
            return;
        };
        s.by_id.insert(id, value);
        if s.by_id.len() > WINDOW {
            if let Some((key, old)) = s.by_id.pop_first() {
                s.retired = Some(key);
                if matches!(old, Light(_) | Video(_)) {
                    s.counts.evicted += 1;
                }
            }
        }
    }

    pub fn reset(&self) {
        let mut s = self.state();
        let retired = s.by_id.last_key_value().map(|(&id, _)| id).or(s.retired);
        let old = std::mem::replace(
            &mut *s,
            State {
                retired,
                ..State::default()
            },
        );
        drop(s);
        drop(old);
    }

    pub fn stats(&self) -> String {
        let mut samples = Vec::with_capacity(WINDOW);
        let mut pending = 0;
        let counts = {
            let s = self.state();
            for value in s.by_id.values() {
                match value {
                    Observation::Pair(delta) => samples.push(*delta),
                    Observation::Miss => (),
                    _ => pending += 1,
                }
            }
            s.counts
        };
        // BTreeMap iteration follows trigger order. Sort only the private copy.
        let n = samples.len();
        let drift = match samples.as_slice() {
            [first, .., last] => last - first,
            _ => 0,
        };
        let summary = |values: &mut [i128]| {
            if values.is_empty() {
                return (0, 0, 0, 0);
            }
            values.sort_unstable();
            let mid = (values[(n - 1) / 2] + values[n / 2]) / 2;
            let p95 = values[(95 * n).div_ceil(100) - 1];
            (values[0], mid, p95, values[n - 1])
        };
        let (min, p50, p95, max) = summary(&mut samples);
        for x in &mut samples {
            *x = x.abs();
        }
        let (_, abs50, abs95, abs_max) = summary(&mut samples);
        let Counts {
            matched,
            missed,
            duplicates,
            stale,
            evicted,
        } = counts;
        format!(
            "samples={n} p50_us={p50} p95_us={p95} max_us={max} drift_us={drift} \
             min_us={min} abs_p50_us={abs50} abs_p95_us={abs95} abs_max_us={abs_max} \
             matched={matched} pending={pending} missed={missed} duplicates={duplicates} \
             stale={stale} evicted={evicted}"
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{thread, time::Duration};

    fn expect(m: &Meter, tokens: &str) {
        let stats = m.stats();
        assert_eq!(stats.lines().count(), 1);
        for token in tokens.split_whitespace() {
            assert!(
                stats.split_whitespace().any(|v| v == token),
                "{token} in {stats}"
            );
        }
    }

    #[test]
    fn signed_offsets_and_trigger_order() {
        let m = Meter::default();
        let t = Instant::now();
        expect(&m, "samples=0 matched=0 pending=0");
        m.video(3, t + Duration::from_micros(10));
        m.light(3, t);
        m.light(1, t + Duration::from_micros(30));
        m.video(1, t);
        expect(&m, "samples=2 p50_us=-10 drift_us=40 abs_p50_us=20");
        m.video(2, t);
        m.light(2, t);
        expect(
            &m,
            "samples=3 min_us=-30 p50_us=0 max_us=10 abs_max_us=30 drift_us=40",
        );
    }

    #[test]
    fn first_observation_wins_and_misses_are_terminal() {
        let m = Meter::default();
        let t = Instant::now();
        m.video(1, t);
        m.video(1, t + Duration::from_secs(1));
        m.light(1, t + Duration::from_micros(5));
        m.miss(1);
        m.video(2, t);
        m.miss(2);
        m.light(2, t);
        m.miss(3);
        m.miss(3);
        m.light(4, t);
        expect(
            &m,
            "samples=1 max_us=-5 abs_max_us=5 pending=1 missed=2 duplicates=4",
        );
        m.reset();
        m.reset();
        m.video(4, t);
        m.light(5, t);
        m.video(5, t);
        expect(
            &m,
            "samples=1 missed=0 pending=0 p50_us=0 stale=1 duplicates=0",
        );
    }

    #[test]
    fn independent_threads_and_nearest_rank() {
        let m = Meter::default();
        let t = Instant::now();
        thread::scope(|scope| {
            let peer = m.clone();
            scope.spawn(move || {
                for id in (1..=100).rev() {
                    peer.video(id, t + Duration::from_micros(id));
                }
            });
            for id in 1..=100 {
                m.light(id, t);
            }
        });
        expect(
            &m,
            "samples=100 matched=100 p50_us=50 p95_us=95 max_us=100 drift_us=99 pending=0",
        );
    }

    #[test]
    fn bounded_window_rejects_late_duplicates() {
        let m = Meter::default();
        let t = Instant::now();
        m.video(0, t);
        for id in 1..=(WINDOW + 1) as u64 {
            m.video(id, t);
            m.light(id, t);
        }
        m.light(0, t);
        m.video(1, t);
        expect(&m, "samples=4096 matched=4097 evicted=1 stale=2 pending=0");
    }
}
