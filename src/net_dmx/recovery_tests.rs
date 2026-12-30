//! Deterministic producer deadlines and the real, single-slot DMX handoff.
//! No socket, timer wait or thread scheduling assumption in these tests.
use super::*;
use crate::{
    cadence::{Meter, Pacer, Phase, PERIOD as GRID},
    net_dmx::tests::{config, read, Fake},
};

fn us(n: u64) -> Duration {
    Duration::from_micros(n)
}

#[test]
fn late_during_recovery_still_counts_the_original_missed_tick() {
    let clock = Pacer::new();
    let mut meter = Meter::default();
    assert_eq!(meter.next_frame(Duration::ZERO, &clock), GRID);
    let wait = meter.next_frame(us(49_793), &clock);
    assert_eq!(wait, us(72_793));
    // Only 2,208 us late relative to the paced wake, but 25,001 us late
    // relative to the original 50 ms target. The AV test must still fail.
    meter.last = Phase::Wait;
    assert_eq!(meter.next_frame(us(75_001), &clock), us(100_000));
    let stats = meter.stats(&clock);
    for item in [
        "missed=1",
        "ticks=3",
        "skipped_after_wait=1",
        "max_late_us=25001",
        "max_frame_gap_us=49793",
    ] {
        assert!(stats.split_whitespace().any(|field| field == item));
    }
}

#[test]
fn every_offset_recovers_the_same_grid_without_burst_or_drift() {
    let clock = Pacer::new();
    for missed in [0, 1, 8, 864_000] {
        for lag in [
            Duration::ZERO,
            us(1),
            us(2_000),
            us(2_001),
            us(17_000),
            us(24_793),
            GRID - Duration::from_nanos(1),
        ] {
            let mut meter = Meter::default();
            let first = meter.next_frame(Duration::ZERO, &clock);
            let mut now = first + GRID * missed + lag;
            for i in 2..=40 {
                let target = GRID * (missed + i);
                let due = meter.next_frame(now, &clock);
                assert_eq!(due, target.max(now + PERIOD));
                assert!(due - now >= PERIOD);
                if lag <= us(2_000) || i >= 14 {
                    assert_eq!(due, target);
                }
                now = due;
            }
            assert_eq!(now, GRID * missed + Duration::from_secs(1));
            assert!(meter
                .stats(&clock)
                .starts_with(&format!("missed={missed} ")));
        }
    }
}

#[test]
fn replay_27526_and_keep_changing_artnet_and_sacn_streams_in_order() {
    for protocol in [Protocol::Art, Protocol::Sacn] {
        for paced in [false, true] {
            let (_editor, mut link) = pair(Box::new(|_| panic!("memory only")));
            let start = Instant::now();
            let cid = (protocol == Protocol::Sacn).then_some([0x5a; 16]);
            let lane = Arc::new(Lane::new(config(protocol, false), cid, start));
            lane.enabled.store(true, Ordering::Release);
            link.shared.lock().unwrap()[0] = Some(lane.clone());
            let fake = Fake::default();
            let mut driver = Driver::new(Box::new(fake.clone()), protocol);
            driver.attach(lane.clone()).unwrap();
            let frames = |level| Frames::from([(1, [level; 512])]);
            let clock = Pacer::new();
            let mut meter = Meter::default();
            meter.next_frame(Duration::ZERO, &clock);
            link.submit(start, &frames(0));
            driver.step_at(start + us(27));

            // Relative to job 27525. The next frame started 49,793 us
            // later. The driver did not see it until another 12,217 us.
            let late = us(49_793);
            let visit = late + us(12_217);
            link.submit(start + late, &frames(1));
            let mut due = meter.next_frame(late, &clock);
            if !paced {
                link.submit(start + late + us(522), &frames(2));
                driver.step_at(start + visit);
                assert_eq!(read(&lane.stats.replaced), 1);
                assert_eq!(fake.sent().len(), 2);
                continue;
            }
            assert!(visit < due);
            driver.step_at(start + visit);
            // Synthetic continuation: keep the driver 12,217 us behind
            // even through catch-up. Exercise both sequence wrap rules.
            for i in 2..300 {
                link.submit(start + due, &frames(i as u8));
                driver.step_at(start + due);
                driver.step_at(start + due + us(12_217));
                due = meter.next_frame(due, &clock);
            }
            assert_eq!(due, GRID * 300);
            assert_eq!(read(&lane.stats.submitted), 300);
            assert_eq!(read(&lane.stats.taken), 300);
            assert_eq!(read(&lane.stats.replaced), 0);
            assert_eq!(read(&lane.stats.dropped), 0);
            let sent = fake.sent();
            assert_eq!(sent.len(), 300);
            for (i, (_, packet)) in sent.iter().enumerate() {
                let (slot, sequence) = match protocol {
                    Protocol::Art => (18, (12, (i % 255 + 1) as u8)),
                    Protocol::Sacn => (126, (111, (i + 1) as u8)),
                };
                assert_eq!(packet[sequence.0], sequence.1);
                assert_eq!(&packet[slot..], &[i as u8; 512]);
            }
        }
    }
}
