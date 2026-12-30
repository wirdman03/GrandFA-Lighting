//! Compare the incremental launches to a second engine forced to use
//! the full evaluator, including the outgoing fade and signed contributions.
use super::*;

fn commands(engine: &mut Engine, lines: &str, at: u64) {
    for line in lines.split(';').map(str::trim).filter(|s| !s.is_empty()) {
        engine
            .apply(line, at)
            .unwrap_or_else(|e| panic!("{line} {e}"));
    }
}

fn rig() -> Engine {
    let mut e = Engine::default();
    commands(
        &mut e,
        "PATCH 1 1 509 DIM=4+1,PAN=2+3;PATCH 2 2 1 DIM=1+4,PAN=2+3;
             PATCH 3 2 512 DIM;SELECT 1 2;STOREGROUP 7;CLEAR;
             PRESET 1 DIM 31000;PRESET 2 REL DIM -5421;PRESET 3 PAN 25310;
             ROW 4:1 1 7 1 OFFSET 104;ROW 4:1 2 7 2 OFFSET -10;
             SELECT 2;SET DIM 42421;UPDATE 4:1;CLEAR;
             ROW 4:2.5 1 7 3 OFFSET 11;COOK 4:2.5 MERGE;
             SELECT 3;SET DIM 12000;ADJUST DIM 102;UPDATE 4:2.5;CLEAR;
             SELECT 1;SET PAN 61741;ADJUST DIM 0;STORE 4:3.5 503 111;CLEAR;
             SELECT 1 2;PHASER DIM 1000 30000 300 50 0 0 SMOOTH;
             STORE 4:4.125 407;CLEAR;
             SELECT 1;SET DIM 12121;STORE 9:1 0;CLEAR;
             MODE 9 HTP;MODE 4 LTP;PLAYGROUP 4 2;PLAYMASTER 2 54213;
             GO 9:1;GO 4:1",
        0,
    );
    e
}

fn check(e: &Engine, cue: &str, expected: bool) {
    let seq = &e.mixer.sequences[&4];
    let n: CueNumber = CueNumber::canonical(cue).unwrap();
    let enabled = e.layers.enabled;
    assert!(enabled);
    assert_eq!(
        seq.prefix(n, &e.groups, enabled).is_some(),
        expected,
        "{cue}"
    );
    let (a, r) = seq.launch_targets(n, &e.groups, enabled);
    assert_eq!(a, seq.tracked(n, &e.groups));
    assert_eq!(r, seq.tracked_changes(n, &e.groups));
}

#[test]
fn assignments_can_be_reused_only_for_the_same_history_and_groups() {
    let mut e = rig();
    for name in ["1", "2.5", "3.5", "4.125"] {
        check(&e, name, true);
    }
    commands(&mut e, "GO 4:3.5;MASTER 48000;FADER 4 50000", 10);
    check(&e, "2.5", false);
    check(&e, "3.5", true);
    check(&e, "4.125", true);
    assert!(e.mixer.sequences[&4]
        .prefix(CueNumber::canonical("4.125").unwrap(), &e.groups, false)
        .is_none());
    commands(&mut e, "SELECT 2;STOREGROUP 7;CLEAR", 11);
    check(&e, "4.125", false);
    commands(&mut e, "GO 4:1", 12);
    check(&e, "4.125", true);
    commands(&mut e, "SELECT 1;SET DIM 422;UPDATE 4:1;CLEAR", 13);
    check(&e, "4.125", false);
    commands(&mut e, "GO 4:1;TRACKING 4 OFF", 14);
    check(&e, "4.125", false);
    commands(&mut e, "GO 4:2.5;TRACKING 4 ON", 15);
    check(&e, "4.125", false);
    commands(&mut e, "GO 4:2.5", 16);
    check(&e, "4.125", true);
    for (_, cue) in &mut e.mixer.sequences.get_mut(&4).unwrap().cues {
        cue.adjustments.clear();
    }
    check(&e, "4.125", false);
    commands(&mut e, "GO 4:1;STOP 4 200", 17);
    check(&e, "4.125", false);
}

#[test]
fn replacing_the_book_with_equal_ids_does_not_reuse_the_outgoing_values() {
    let mut old = rig();
    let mut next = rig();
    commands(&mut next, "SELECT 1;SET DIM 123;UPDATE 4:1;CLEAR", 100);
    next.inherit_live(&mut old, 200);
    assert!(next.playing(4));
    check(&next, "3.5", false);
    commands(&mut next, "GO 4:2.5", 201);
    check(&next, "3.5", true);
    let key = (1, "DIM");
    assert_eq!(
        next.mixer.sequences[&4].live.as_ref().unwrap().tracks[&key].target,
        Value::Level(123)
    );
}

#[test]
fn interleaved_jumps_and_edits_preserve_the_entire_output_and_the_owners() {
    let (mut candidate, mut reference) = (rig(), rig());
    let mut reused = 0;
    for i in 0..180u64 {
        let now = 41 * i;
        let edit = match i % 37 {
            1 => "SELECT 2;STOREGROUP 7;CLEAR",
            5 => "PRESET 1 DIM 12241",
            9 => "SELECT 2;SET PAN 1279;UPDATE 4:1;CLEAR",
            13 => "FADER 4 32001;MASTER 50001",
            14 => "TRACKING 4 OFF",
            16 => "TRACKING 4 ON",
            20 => "STOP 4 730",
            21 => "MODE 9 LTP;PRIORITY 9 121",
            29 => "SELECT 1 2;STOREGROUP 7;CLEAR",
            32 => "PRIORITY 9 75;MODE 9 HTP",
            _ => "",
        };
        let name = ["1", "2.5", "4.125", "2.5", "3.5", "3.5", "4.125"][i as usize % 7];
        for e in [&mut candidate, &mut reference] {
            commands(e, edit, now);
        }
        let n: CueNumber = CueNumber::canonical(name).unwrap();
        let seq = &candidate.mixer.sequences[&4];
        reused += usize::from(seq.prefix(n, &candidate.groups, true).is_some());
        if let Some(p) = reference.mixer.sequences.get_mut(&4).unwrap().live.as_mut() {
            p.inputs = None;
        }
        for e in [&mut candidate, &mut reference] {
            commands(e, &format!("GO 4:{name}"), now);
        }
        assert_eq!(candidate.take_launch(), reference.take_launch());
        for t in [now, now + 1, now + 20, now + 40] {
            assert_eq!(candidate.frames(t), reference.frames(t), "{i} / {t}");
            for command in ["TRACE 1 DIM", "TRACE 2 PAN", "TRACE 3 DIM"] {
                let expected = reference.apply(command, t).unwrap();
                assert_eq!(candidate.apply(command, t).unwrap(), expected);
            }
        }
    }
    assert!(
        reused > 80,
        "only {reused} launches reused previous targets"
    );
}

#[test]
#[ignore = "compare both evaluators in an optimized build with a simulated clock"]
fn measure_full_and_incremental_history() {
    use std::time::Instant;
    let mut outputs = Vec::new();
    for incremental in [false, true] {
        let mut e = Engine::default();
        commands(&mut e, "PATCH 1 1 1 DIM16;SELECT 1", 0);
        for n in 1..=3601u64 {
            let now = 300 + (n - 1) * 500;
            commands(
                &mut e,
                &format!(
                    "SET DIM {};STORE 1:{n} 0;LINK 1:{n} MM {n};TC ADD {now} 1:{n}",
                    32768 + n
                ),
                0,
            );
        }
        commands(&mut e, "CLEAR;TC PLAY", 0);
        let mut data = Vec::with_capacity(3601 * 512);
        let mut by_quarter = [const { Vec::<u128>::new() }; 4];
        let mut eligible = 0;
        for n in 1..=3601u64 {
            let now = 300 + (n - 1) * 500;
            let seq = e.mixer.sequences.get_mut(&1).unwrap();
            if !incremental {
                if let Some(live) = &mut seq.live {
                    live.inputs = None;
                }
            }
            eligible += usize::from(
                seq.prefix(CueNumber::try_from(n as u16).unwrap(), &e.groups, false)
                    .is_some(),
            );
            let before = Instant::now();
            let mut video = None;
            e.drive_with(now, |_, s, u, v| {
                assert_eq!((s, u), (1, 1));
                assert!(video.replace(v).is_none());
            });
            let frame = e.frames(now);
            let cost = before.elapsed().as_nanos();
            let level = (32768 + n) as u16;
            let buffer = &frame[&1];
            assert_eq!(&buffer[..2], &level.to_be_bytes());
            assert!(buffer[2..].iter().all(|&v| v == 0));
            assert_eq!(video, Some(Some(n as u32)));
            assert_eq!(e.sheet_state(1).1, Some(n as u16));
            data.extend_from_slice(buffer);
            by_quarter[((n as usize) / 900).min(3)].push(cost);
        }
        assert_eq!(eligible, if incremental { 3600 } else { 0 });
        for (i, samples) in by_quarter.iter_mut().enumerate() {
            samples.sort_unstable();
            let n = samples.len();
            eprintln!(
                "incremental={incremental} quarter={i} count={n} median_ns={} p95_ns={} max_ns={}",
                samples[n / 2],
                samples[n * 95 / 100],
                samples[n - 1]
            );
        }
        outputs.push(data);
    }
    assert!(outputs[0] == outputs[1]);
}
