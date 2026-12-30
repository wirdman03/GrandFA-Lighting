//! First changed DMX slot at the receiving socket, independent of command receipt.
use crate::sync_meter::Meter;
use std::{
    collections::{BTreeMap, BTreeSet},
    time::Instant,
};

#[derive(Clone, Default)]
pub struct Measurements {
    pub receipt: Meter,
    pub change: Meter,
}
impl Measurements {
    pub fn video(&self, id: u64, at: Instant) {
        self.receipt.video(id, at);
        self.change.video(id, at);
    }
    pub fn miss(&self, id: u64) {
        self.receipt.miss(id);
        self.change.miss(id);
    }
    pub fn reset(&self) {
        self.receipt.reset();
        self.change.reset();
    }
}

pub struct Probe {
    pub id: u64,
    pub universe: u16,
    pub slots: Vec<usize>,
    pub start: u64,
}
#[derive(Default)]
pub struct Tags {
    pub new: Vec<Probe>,
    pub active: BTreeSet<u64>,
}

#[derive(Default)]
pub struct Detector {
    last: BTreeMap<u16, (u8, [u8; 512])>,
    pending: Vec<Probe>,
}
impl Detector {
    pub fn begin(&mut self, ms: u64, tags: Tags, m: &Measurements) {
        self.pending.retain(|p| {
            let keep = tags.active.contains(&p.id) && ms.saturating_sub(p.start) < 10000;
            if !keep {
                m.change.miss(p.id);
            }
            keep
        });
        self.pending.extend(tags.new);
    }
    pub fn failed(&mut self, u: u16, ms: u64, m: &Measurements) {
        self.last.remove(&u);
        self.pending.retain(|p| {
            if p.universe != u {
                return true;
            }
            if p.start == ms {
                m.receipt.miss(p.id);
            }
            m.change.miss(p.id);
            false
        });
    }
    pub fn captured(
        &mut self,
        u: u16,
        seq: u8,
        ms: u64,
        bytes: [u8; 512],
        at: Instant,
        m: &Measurements,
    ) {
        let previous = self.last.insert(u, (seq, bytes));
        self.pending.retain(|p| {
            if p.universe != u {
                return true;
            }
            if p.start == ms {
                m.receipt.light(p.id, at);
            }
            let Some((_, old)) =
                previous
                    .as_ref()
                    .filter(|(s, _)| if *s == 255 { seq == 1 } else { *s + 1 == seq })
            else {
                m.change.miss(p.id);
                return false;
            };
            if p.slots.iter().any(|&i| old[i] != bytes[i]) {
                m.change.light(p.id, at);
                return false;
            }
            true
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use lanterne::session::Session;
    use std::time::Duration;

    const PIXEL: &str = "R=5+3,G=2,B=1";
    const ALL: &str = "SET R 4660 ; SET G 32768 ; SET B 65535 ; SET DIM 65535";

    fn play(profile: &str, levels: &str) -> Session {
        let mut s = Session::default();
        s.execute(&format!("PATCH 5 1 502 {profile}"), 0).unwrap();
        let setup = format!("BATCH SELECT 5 ; {levels} ; STORE 3:1 0 ; CLEAR");
        s.execute(&setup, 0).unwrap();
        s.execute("GO 3:1", 0).unwrap();
        s
    }

    #[test]
    fn virtual_dim_slots_preserve_first_encounter_across_both_layers() {
        for (levels, expected) in [
            ("SET DIM 30000", [505, 503, 502, 501]),
            ("SET R 5000 ; SET G 5000 ; SET B 5000", [501, 502, 505, 503]),
            // B precedes DIM in key order. The virtual track then covers
            // R (coarse + fine), G and the already visited B. PAN is unrelated.
            (ALL, [501, 505, 503, 502]),
            (
                "SET G 5000 ; ADJUST DIM -500 ; ADJUST R 123",
                [502, 505, 503, 501],
            ),
        ] {
            let s = play("R=5+3,G=2,B=1,PAN=10+9", levels);
            assert_eq!(s.engine.playback_slots(3, 1), expected, "{levels}");
        }
    }

    #[test]
    fn physical_dim_probe_uses_its_own_pair_only() {
        let physical = "R=5+3,G=2,B=1,DIM=8+4";
        let s = play(physical, "SET DIM 30000");
        assert_eq!(s.engine.playback_slots(3, 1), [508, 504]);
        let s = play(physical, ALL);
        assert_eq!(
            s.engine.playback_slots(3, 1),
            [501, 508, 504, 502, 505, 503]
        );
    }

    #[test]
    fn full_universe_visits_all_512_slots_once() {
        let mut s = Session::default();
        let patch = (0..128)
            .map(|n| format!("{}:1:{}:PIXELW", n + 1, n * 4 + 1))
            .collect::<Vec<_>>()
            .join(" ");
        s.execute(&format!("PATCHSET {patch}"), 0).unwrap();
        s.execute(
            &format!("BATCH SELECT ALL ; {ALL} ; SET W 1 ; STORE 3:1 0 ; CLEAR"),
            0,
        )
        .unwrap();
        s.execute("GO 3:1", 0).unwrap();
        let expected: Vec<_> = (0..512)
            .step_by(4)
            .flat_map(|i| [i + 2, i, i + 1, i + 3])
            .collect();
        let slots = s.engine.playback_slots(3, 1);
        assert_eq!(slots.len(), 512);
        assert_eq!(slots, expected);
    }

    #[test]
    fn first_change_after_repatch_detects_either_byte_and_ignores_the_gap() {
        let mut s = play(PIXEL, ALL);
        s.execute("REPATCH 5 11 508", 1).unwrap();
        assert!(s.engine.playback_slots(3, 1).is_empty());
        let slots = s.engine.playback_slots(3, 11);
        assert_eq!(slots, [507, 511, 509, 508]);
        s.execute("UNDO", 2).unwrap();
        assert_eq!(s.engine.playback_slots(3, 1), [501, 505, 503, 502]);
        s.execute("REDO", 3).unwrap();
        assert_eq!(s.engine.playback_slots(3, 11), slots);
        let frame = s.engine.frames(3)[&11];
        assert_eq!(&frame[507..], [255, 128, 0x34, 0, 0x12]);
        let now = Instant::now();
        for &slot in &slots {
            let mut d = Detector::default();
            let m = Measurements::default();
            let mut prior = frame;
            prior[slot] ^= 1;
            prior[510] = 1;
            d.captured(11, 254, 0, prior, now, &m);
            let probe = Probe {
                id: 1,
                universe: 11,
                slots: slots.clone(),
                start: 25,
            };
            d.begin(
                25,
                Tags {
                    new: vec![probe],
                    ..Tags::default()
                },
                &m,
            );
            m.video(1, now + Duration::from_millis(25));
            prior[510] = 0;
            d.captured(11, 255, 25, prior, now + Duration::from_millis(25), &m);
            assert!(m.receipt.stats().contains("matched=1"));
            assert!(m.change.stats().contains("pending=1"));
            d.captured(11, 1, 50, frame, now + Duration::from_millis(50), &m);
            d.captured(11, 2, 75, prior, now + Duration::from_millis(75), &m);
            let change = m.change.stats();
            assert!(change.contains("matched=1 pending=0 missed=0 duplicates=0"));
            assert!(change.contains("p50_us=-25000 "));
        }
        s.execute("STOP 3", 4).unwrap();
        assert!(s.engine.playback_slots(3, 11).is_empty());
    }

    #[test]
    fn delay_wrap_and_unrelated_changes() {
        let mut d = Detector::default();
        let m = Measurements::default();
        let now = Instant::now();
        let mut data = [0; 512];
        d.captured(1, 255, 0, data, now, &m);
        m.video(1, now);
        d.begin(
            25,
            Tags {
                new: vec![Probe {
                    id: 1,
                    universe: 1,
                    slots: vec![510, 511],
                    start: 25,
                }],
                ..Tags::default()
            },
            &m,
        );
        data[0] = 255;
        d.captured(1, 1, 25, data, now, &m);
        assert!(m.receipt.stats().contains("matched=1"));
        assert!(m.change.stats().contains("pending=1"));
        data[511] = 1;
        d.captured(
            1,
            2,
            50,
            data,
            now + std::time::Duration::from_millis(25),
            &m,
        );
        assert!(m.change.stats().contains("p50_us=-25000 "));
    }
    #[test]
    fn discontinuity_timeout_and_stop_never_report_zero_delay() {
        let mut d = Detector::default();
        let m = Measurements::default();
        let now = Instant::now();
        for id in 1..=3 {
            m.video(id, now);
            d.begin(
                id,
                Tags {
                    new: vec![Probe {
                        id,
                        universe: 1,
                        slots: vec![1],
                        start: id,
                    }],
                    ..Tags::default()
                },
                &m,
            );
            d.captured(1, id as u8, id, [0; 512], now, &m);
        }
        d.begin(
            10003,
            Tags {
                active: BTreeSet::from([3]),
                ..Tags::default()
            },
            &m,
        );
        assert!(m.change.stats().contains("matched=0 pending=0 missed=3"));
    }
}
