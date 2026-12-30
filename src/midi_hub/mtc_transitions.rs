// Capture at the transport handoff. The test supplies the time of every
// wakeup, including a wakeup left over from the previous generation.
use super::*;
use switching::arm;

#[derive(Clone, Copy)]
struct Grid {
    rate: Rate,
    fps: u64,
    scale: u64,
    tag: u8,
    old_wake: u64,
}

const GRIDS: [Grid; 4] = [
    Grid {
        rate: Rate::F24,
        fps: 24,
        scale: 1_000_000,
        tag: 0,
        old_wake: 135_417,
    },
    Grid {
        rate: Rate::F25,
        fps: 25,
        scale: 1_000_000,
        tag: 1,
        old_wake: 140_000,
    },
    Grid {
        rate: Rate::Drop2997,
        fps: 30,
        scale: 1_001_000,
        tag: 2,
        old_wake: 133_467,
    },
    Grid {
        rate: Rate::F30,
        fps: 30,
        scale: 1_000_000,
        tag: 3,
        old_wake: 133_334,
    },
];

fn wake(t: &mut Transport, now: u64) -> Option<Quarter> {
    let mut message = None;
    t.update();
    t.poll_at(now, |lease, q| {
        assert!(lease.valid());
        assert_eq!(q.at_us, now);
        assert!(message.replace(q).is_none());
        (true, 0)
    });
    message
}

fn until_cut(c: &Control, old: Grid) -> MtcLease {
    let ticket = simulated_running(c, old.rate);
    let mut t = c.mtc.lock();
    while let Some(due) = t.clock.deadline_us().filter(|d| *d < 131_000) {
        assert_eq!(wake(&mut t, due).unwrap().generation, 1);
    }
    assert_eq!(t.clock.deadline_us(), Some(old.old_wake));
    ticket
}

enum Entry {
    Switch { old_wake: u64 },
    Jump,
    Resume,
}

// Compare with known first pictures for these three fixed timelines.
// At 60.060 s drop rate picture 1800 bears the label 00:01:00:02.
fn two_groups(t: &mut Transport, grid: Grid, entry: Entry) {
    let mut remaining = None;
    let (generation, origin, position, frame, minute, label) = match entry {
        Entry::Switch { old_wake } => {
            remaining = Some(old_wake);
            (2, 131_000, 131_000, 4, 0, 4)
        }
        Entry::Jump => {
            let first = if grid.rate == Rate::Drop2997 {
                1800
            } else {
                60 * grid.fps + 2
            };
            (3, 143_000, 60_060_000, first, 1, 2)
        }
        Entry::Resume => (3, 141_000, 141_000, 6, 0, 6),
    };
    for n in 0..16 {
        let due = origin + ((frame * 4 + n) * grid.scale).div_ceil(grid.fps * 4) - position;
        assert_eq!(t.clock.deadline_us(), Some(due));
        if let Some(at) = remaining.filter(|at| *at < due) {
            assert_eq!(wake(t, at), None);
            remaining = None;
        }
        if due > origin {
            assert_eq!(wake(t, due - 1), None);
        }
        let q = wake(t, due).unwrap();
        let part = (n % 8) as u8;
        let picture = label + 2 * (n / 8) as u8;
        let data = [
            picture,
            0x10,
            0x20,
            0x30,
            0x40 | minute,
            0x50,
            0x60,
            0x70 | (grid.tag << 1),
        ];
        assert_eq!(
            (q.rate, q.generation, q.due_us, q.part),
            (grid.rate, generation, due, part)
        );
        assert_eq!(q.bytes, [0xf1, data[part as usize]]);
        if remaining == Some(due) {
            assert_eq!(wake(t, due), None);
            remaining = None;
        }
    }
    assert!(remaining.is_none());
    assert_eq!(t.clock.mode(), Mode::Running);
    assert_eq!(t.timing.admitted, 16);
    assert_eq!(
        t.clock.status().losses,
        u64::from(matches!(entry, Entry::Resume))
    );
}

#[test]
fn all_switches_keep_complete_new_groups_despite_a_leftover_wake() {
    for old in GRIDS {
        for new in GRIDS {
            let (c, listener, wire) = setup();
            let previous = until_cut(&c, old);
            c.stop_mtc();
            let fresh = arm(&c, 1, Some(new.rate), 131, 131);
            listener.mtc.source.reject(1);
            assert!(!previous.valid());
            assert!(previous
                .quarter(Instant::now(), Duration::from_millis(4), [0xf1, 0])
                .is_err());
            let mut t = c.mtc.lock();
            assert!(!t.clock.fail(1));
            two_groups(
                &mut t,
                new,
                Entry::Switch {
                    old_wake: old.old_wake,
                },
            );
            assert!(fresh.valid());
            assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        }
    }
}

#[test]
fn all_jumps_wait_for_withdrawal_then_locate_once_and_start_a_new_group() {
    for old in GRIDS {
        for new in GRIDS {
            let (mut c, _listener, wire) = setup();
            let previous = until_cut(&c, old);
            let pending = withdrawal::scripted(&c);
            {
                let mut t = c.mtc.lock();
                t.observe(Sample {
                    ms: 131,
                    ..play(60_060)
                });
                assert_eq!(t.clock.status().fault, Some(Fault::Jump));
                assert!(!previous.valid());
                assert_eq!(wake(&mut t, old.old_wake), None);
            }
            c.stop_mtc();
            let mut t = c.mtc.lock();
            assert!(t
                .begin(
                    Some(new.rate),
                    Sample {
                        ms: 141,
                        ..play(60_060)
                    },
                    141_000,
                    Route {
                        port: 7,
                        generation: 1,
                        lease: None
                    }
                )
                .unwrap_err()
                .contains("7:1:1"));
            assert_eq!(t.clock.generation(), 1);
            pending.store(false, Ordering::Release);
            assert_eq!(wake(&mut t, 142_000), None);
            assert_eq!(t.clock.mode(), Mode::Off);
            t.require_idle().unwrap();
            let output = c.targets.get_mut(&7).unwrap().device.as_mut().unwrap();
            let full = t
                .clock
                .locate(new.rate, 60_060, 142_000, |f| {
                    output.mtc_locate(f.bytes).is_ok()
                })
                .unwrap();
            assert_eq!(full.generation, 2);
            let ff = if new.rate == Rate::Drop2997 { 2 } else { 1 };
            assert_eq!(
                wire.try_recv().unwrap(),
                [0xf0, 0x7f, 0x7f, 1, 1, new.tag << 5, 1, 0, ff, 0xf7]
            );
            assert_eq!(wake(&mut t, 142_999), None);
            assert_eq!(t.clock.mode(), Mode::Off);
            drop(t);
            let fresh = arm(&c, 1, Some(new.rate), 60_060, 143);
            two_groups(&mut c.mtc.lock(), new, Entry::Jump);
            assert!(fresh.valid());
            assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        }
    }
}

#[test]
fn missing_the_first_deadline_requires_a_new_pair_after_explicit_resume() {
    let old = GRIDS[1]; // 25 fps
    for new in [GRIDS[2], GRIDS[3]] {
        let (c, listener, wire) = setup();
        let previous = until_cut(&c, old);
        c.stop_mtc();
        assert!(!previous.valid());
        let late = arm(&c, 1, Some(new.rate), 131, 131);
        {
            let mut t = c.mtc.lock();
            assert_eq!(wake(&mut t, 140_000), None);
            assert_eq!(t.clock.status().fault, Some(Fault::Late));
            assert!(!late.valid());
            assert_eq!(wake(&mut t, 140_999), None);
        }
        let resumed = arm(&c, 1, None, 141, 141);
        listener.mtc.source.reject(2);
        two_groups(&mut c.mtc.lock(), new, Entry::Resume);
        assert!(resumed.valid());
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    }
}
