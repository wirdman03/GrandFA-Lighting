//! Exact comparison at a shared simulated timestamp. No sockets or device calls.
use super::*;
use crate::session::Session;
use std::{hint::black_box, time::Instant};

fn run(s: &mut Session, at: u64, script: &str) {
    for line in script.split(';') {
        s.execute(line, at)
            .unwrap_or_else(|e| panic!("{line} at {at}: {e}"));
    }
}

fn check(s: &Session, at: u64, fast: bool) {
    let e = &s.engine;
    with_walk(e, at, |w| {
        let walk = w.expect("test shows fit the cursor table");
        assert_eq!(!walk.voices.is_empty(), fast);
    });
    let reference = e.render(at, None);
    let actual = e.frames(at);
    assert_eq!(
        actual.keys().collect::<Vec<_>>(),
        reference.keys().collect::<Vec<_>>()
    );
    for (u, bytes) in reference {
        let slot = actual[&u].iter().zip(bytes).position(|(&a, b)| a != b);
        if let Some(i) = slot {
            panic!(
                "at {at}, {u}.{}: {} instead of {}",
                i + 1,
                actual[&u][i],
                bytes[i]
            );
        }
    }
}

fn standalone() -> Session {
    let mut s = Session::default();
    run(
        &mut s,
        0,
        "PATCH 1 1 1 DIM=1+5,R=6+3,G=2,B=8;SELECT 1;SET DIM 21000;SET R 26000;\
         STORE 1:1 0;SET DIM 61000;SET R 512;STORE 2:1 0;CLEAR;ASSIGN 1:1 2:1;GO 1:1",
    );
    s
}

#[test]
fn each_overlay_independently_requires_the_general_mix() {
    for command in [
        "EXEC 1 FLASH 400",
        "SELECT 1;SET R 511",
        "SELECT 1;SET R 511;BLIND ON",
        "SELECT 1;ADJUST R -300",
        "SELECT 1;ADJUST R 256;STORE 3:1 0;CLEAR;GO 3:1",
        "SELECT 1;REL R 4100",
        "VIDEO 1 R 7 1",
        "ROUTE 1 R USB 8 11 1 200",
        "GO 2:1;STOP 2 500",
        "SELECT 1;PARK",
    ] {
        let mut s = standalone();
        assert!(with_walk(&s.engine, 0, |w| w.unwrap().direct));
        if command.ends_with(";PARK") {
            run(&mut s, 10, "SELECT 1");
            s.engine
                .override_command("OVERRIDE 1 0 0 PARK DIM 9999", 0, 11)
                .unwrap();
        } else {
            run(&mut s, 10, command);
        }
        assert!(
            !with_walk(&s.engine, 11, |w| w.unwrap().direct),
            "{command}"
        );
        for t in [11, 19, 222, 409, 410, 511] {
            check(&s, t, true);
        }
    }
}

#[test]
fn direct_mix_keeps_exact_codes_with_parent_virtual_dimmer_and_calibration() {
    let mut s = Session::default();
    run(
        &mut s,
        0,
        "PATCHSET 1:1:512:DIM 3:1:1:B=4+3,R=2+6,G=1+5 9:2:1:DIM=1+2,PAN=5+4;\
         CELL 1 9;CELL 9 3;SELECT 3 9;STOREGROUP 1;INHIBIT 1 51110;MASTER 55201;\
         CURVE 9 DIM 0:0 18000:50000 65535:65535;CALIBRATE 9 PAN 64000 3000;HOME 9 PAN 12345;\
         SELECT 1 3 9;SET DIM 30000 THRU 58000;SELECT 3;SET B 512;SET R 65279;SET G 32001;\
         STORE 1:1 870;CLEAR;GO 1;BLIND ON;SELECT 3;SET R 7",
    );
    for step in 0..=101 {
        assert!(with_walk(&s.engine, step * 10, |w| w.unwrap().direct));
        check(&s, step * 10, true);
    }
}

#[test]
fn priority_order_does_not_hide_delays_holes_or_soft_ltp() {
    let mut s = standalone();
    run(
        &mut s,
        1,
        "PATCH 120 2 1 RGB;PATCH 5 1 12 RGB;SELECT 120 1;\
        SET R 2000 THRU 4000;SET B 5000;STORE 3:1 110 300;CLEAR;\
        SELECT 1 5 120;SET G 3000 THRU 51111;SET R 65535;STORE 4:1 50;CLEAR;\
        GO 4:1;GO 2:1;GO 3:1",
    );
    for left in ["HTP", "LTP", "SWAP", "SUPER"] {
        for right in ["HTP", "LTP", "SWAP", "SUPER"] {
            for (a, b) in [(0, 0), (1, 0), (100, 100), (0, 255), (255, 255)] {
                run(
                    &mut s,
                    1,
                    &format!("MODE 3 {left};MODE 4 {right};PRIORITY 3 {a};PRIORITY 4 {b}"),
                );
                for t in [1, 4, 150, 300, 301, 302, 409, 411, 2000] {
                    assert!(with_walk(&s.engine, t, |w| w.unwrap().winners.is_some()));
                    check(&s, t, true);
                }
            }
        }
    }
    run(&mut s, 2001, "MODE 3 LTP;SOFT 3 ON");
    for weight in [0, 1, 49999, 65534, 65535, 0] {
        run(&mut s, 2100, &format!("FADER 3 {weight}"));
        assert_eq!(
            with_walk(&s.engine, 2100, |w| w.unwrap().winners.is_some()),
            weight == 0 || weight == 65535
        );
        check(&s, 2100, true);
    }
}

#[test]
fn dense_and_sparse_journal_validation_matches_independent_lookups() {
    let mut s = Session::default();
    for i in 1..=96 {
        let kind = if i % 3 == 0 {
            "PIXEL"
        } else {
            "DIM=1+2,TILT=4,PAN=3"
        };
        run(&mut s, 0, &format!("PATCH {} 1 {} {kind}", i * 3, i * 5));
    }
    let p = &s.engine.patch;
    for count in [0, 1, 11, 12, 13, 33, 95, 96] {
        let mut tracks = Map::new();
        for i in 1..=count {
            let attr = if i % 3 == 0 { "B" } else { "PAN" };
            tracks.insert((i * 3, attr), true);
            if count > 13 {
                tracks.insert((i * 3, "DIM"), true);
            }
        }
        assert!(patch::accepts(p, &tracks, |_, v| *v));
        for (k, v) in [
            ((0, "DIM"), true),
            ((4, "DIM"), true),
            ((291, "DIM"), true),
            ((3, "DIM"), false),
            ((9, "DIM"), true),
            ((9, "PAN"), true),
            ((6, "TILT"), false),
        ] {
            let mut changed = tracks.clone();
            changed.insert(k, v);
            let expected = changed
                .iter()
                .all(|(&key, &ok)| patch::has_attribute(p, key) && ok);
            assert_eq!(
                patch::accepts(p, &changed, |_, ok| *ok),
                expected,
                "{k:?} in {count}"
            );
        }
    }
}

fn rig() -> Session {
    let mut s = Session::default();
    for i in 0..1024 {
        run(
            &mut s,
            0,
            &format!("PATCH {} {} {} RGB", i + 1, i / 128 + 1, 4 * (i % 128) + 1),
        );
    }
    run(
        &mut s,
        0,
        "SELECT 1 THRU 1024;SET DIM 0 THRU 65535;SET R 0 THRU 65535;\
        SET G 0 THRU 65535;SET B 0 THRU 65535;STORE 1 1000;\
        PHASER DIM 0 65535 1600 45 0 15 SMOOTH;SET R 65535 THRU 0;STORE 2:1 250;\
        PHASER B 0 65535 800 25 0 30 CHASE;STORE 3:1 500;CLEAR;ASSIGN 1:1 2:1;\
        GO 1;GO 2:1;GO 3:1;EXEC 1 MOVE 65535",
    );
    s
}

#[test]
fn dense_show_edits_preserve_every_slot() {
    let mut s = rig();
    assert_eq!(s.engine.frames(25).len(), 8);
    for now in [
        0, 1, 24, 25, 50, 249, 250, 251, 499, 500, 501, 799, 800, 999, 1000, 1600, 10_000,
    ] {
        check(&s, now, true);
    }
    for (i, command) in [
        "EXEC 1 MOVE 12000",
        "PRIORITY 3 101",
        "UNDO",
        "REDO",
        "UNDO",
        "HOLDSEQ 2 ON",
        "GO 3:1",
        "FADER 2 12345",
        "HOLDSEQ 2 OFF",
        "STOP 1 100",
        "STOP 2 200",
    ]
    .iter()
    .enumerate()
    {
        let now = 11_000 + i as u64 * 200;
        run(&mut s, now, command);
        check(&s, now, true);
        check(&s, now + 51, true);
    }
    run(&mut s, 15_000, "STOP 3 200");
    check(&s, 15_050, false);
}

#[test]
#[ignore = "short comparative measurement, use cargo test --release --lib -- --ignored"]
fn measure_alternating() {
    const STEPS: u64 = 24;
    // Both paths see identical synthetic timestamps in each pair.
    let s = rig();
    let e = &s.engine;
    for n in 0..STEPS {
        check(&s, n * 25, true);
    }
    let mut results = [Vec::new(), Vec::new()];
    let order = [false, true, true, false, true, false, false, true];
    for n in 0..3 {
        for (i, walk) in order.iter().copied().enumerate() {
            let offset = 25 * STEPS * (n * 4 + (i / 2) as u64);
            let begin = Instant::now();
            for j in 0..STEPS {
                let t = black_box(offset + 25 * j);
                black_box(if walk { e.frames(t) } else { e.render(t, None) });
            }
            results[usize::from(walk)]
                .push(begin.elapsed().as_nanos() as f64 / 1000. / STEPS as f64);
        }
    }
    let paired: Vec<_> = results[0]
        .iter()
        .zip(&results[1])
        .map(|(a, b)| 100. * (1. - b / a))
        .collect();
    for (label, mut values) in [
        ("lookup_us", results[0].clone()),
        ("merge_us", results[1].clone()),
        ("paired_gain_pct", paired),
    ] {
        println!("{label} batches={values:.3?}");
        values.sort_by(f64::total_cmp);
        let middle = values.len() / 2;
        println!(
            "{label} median={:.3}",
            (values[middle] + values[middle - 1]) / 2.
        );
    }
}

#[test]
fn sparse_keys_cells_video_limits_and_real_and_virtual_dimmers() {
    let mut s = Session::default();
    run(
        &mut s,
        0,
        "PATCHSET 90:2:499:TILT=4+5,DIM=1+2,PAN=8+3,ZOOM=7 \
        7:1:512:DIM 65000:1:1:PIXEL 4:2:300:B=4+3,R=2+6,G=1+5 110:3:511:DIM16;\
        CELL 7 90;CELL 90 4;CELL 7 65000;MASTER 48113;EXEMPT 65000 ON;\
        CALIBRATE 90 PAN 64211 357;CURVE 90 DIM 0:0 7000:12990 65535:65535;\
        HOME 90 TILT 32767;HOME 90 ZOOM 5000;SELECT 90 65000;STOREGROUP 4;INHIBIT 4 45732;\
        PRESET 21 PAN 42001;SELECT 90;USE 21;SET DIM 51000;ADJUST DIM -301;SET TILT 50000;\
        SELECT 65000 4;SET DIM 10731 THRU 65535;SET B 60001 THRU 700;SELECT 7;SET DIM 65535;\
        STORE 9:1 207 31;CLEAR;SELECT 4;SET G 59000;SELECT 110;SET DIM 24785;\
        SELECT 65000;SET R 65535;STORE 1:1 200 37;CLEAR;SELECT 90;ADJUST TILT -13000;\
        STORE 5:1 257;CLEAR;GO 9:1;GO 1:1;GO 5:1;VIDEO 90 PAN 10 511;ROUTE 4 G USB 8 11 6 110",
    );
    use std::fmt::Write;
    let mut dmx = [0; 512];
    dmx[510..].copy_from_slice(&[0x89, 0x67]);
    let mut cmd = String::from("INPUT ");
    for byte in crate::wire::art_dmx(10, 1, &dmx) {
        write!(cmd, "{byte:02X}").unwrap();
    }
    run(&mut s, 0, &cmd);
    assert_eq!(
        s.engine.receive_usb(8, 11, &[0, 0, 0, 0, 0, 0x34, 0x56], 0),
        1
    );
    for now in [
        0, 1, 29, 30, 31, 36, 37, 38, 199, 200, 231, 237, 238, 249, 250, 251, 500, 749, 750, 751,
    ] {
        check(&s, now, true);
    }
    for command in [
        "PRESET 21 PAN 8100",
        "SELECT 90;REL PAN -10;SET TILT 531;ADJUST DIM 1300",
        "CALIBRATE 90 PAN 5000 60000",
        "EXEMPT 4 ON",
        "CELL OFF 4",
        "UNDO",
        "REDO",
        "BLIND ON;SELECT 4;SET G 0",
        "BLIND OFF",
        "CLEAR",
        "STOP 1 150",
        "STOP 9 100",
    ] {
        run(&mut s, 800, command);
        check(&s, 830, !command.starts_with("STOP 9"));
    }
    check(&s, 1000, false); // only a signed playback remains
}

#[test]
fn priorities_gains_clock_changes_and_releases() {
    let mut s = Session::default();
    run(
        &mut s,
        0,
        "PATCHSET 317:2:1:DIM=1+2,PAN=4+3 1:5:511:DIM16;\
        SELECT 317;SET PAN 37000;SET DIM 60000;STORE 9:1 0;SET PAN 45000;SET DIM 4000;\
        STORE 2:1 137;SET DIM 20000;SET PAN 50001;ADJUST DIM -2500;STORE 7:1 200;CLEAR;\
        MODE 9 LTP;MODE 2 LTP;MODE 7 LTP;SOFT 2 ON;SOFT 7 ON;FADER 2 33000;FADER 7 17000;\
        PLAYGROUP 7 1;PLAYMASTER 1 21845;MASTER 65123;TC LEVEL 0 2 0;TC LEVEL 1000 2 65535;\
        TC PLAY;GO 9:1;GO 2:1;GO 7:1",
    );
    for (n, cmd) in [
        "FADER 9 11573",
        "GO 2:1",
        "MODE 9 HTP",
        "PRIORITY 2 255",
        "PRIORITY 2 0",
        "MODE 2 SWAP",
        "MODE 7 SUPER",
        "SELECT 317;SET PAN 100;ADJUST DIM 19",
        "STOP 7 123",
        "HOLDSEQ 2 ON",
        "HOLDSEQ 2 OFF",
        "GO 7:1",
        "STOP 2 999",
        "CLEAR",
        "STOP 7 1300",
        "GO 2:1",
        "MODE 2 LTP;SOFT 2 ON;FADER 2 1",
        "PLAYMASTER 1 0",
    ]
    .iter()
    .enumerate()
    {
        let start = n as u64 * 141;
        run(&mut s, start, cmd);
        for dt in [0, 1, 17, 67, 122, 123, 124, 137, 140] {
            s.engine.drive(start + dt);
            check(&s, start + dt, true);
        }
    }
}

#[test]
fn patch_exchange_removal_and_retry_do_not_reuse_an_old_order() {
    let mut s = Session::default();
    run(
        &mut s,
        0,
        "PATCHSET 9:4:1:PAN16 2:3:1:DIM;SELECT 9;PRESET 1 PAN 32767;USE 1;\
        SET DIM 41003;STORE 1 1000;CLEAR;SELECT 2;SET DIM 4321;STORE 2:1 400;CLEAR;\
        GO 1;GO 2:1",
    );
    for (n, cmd) in [
        "PATCH 1 11 497 RGB",
        "UNDO",
        "REDO",
        "REPATCH 1 2 1",
        "UNDO",
        "REDO",
        "PROFILESET 2:1:1:DIM16 9:1:3:TILT=6+5,DIM=3,PAN=4+1",
        "UNDO",
        "REDO",
        "PROFILESET 9:1:3:PAN=5+6,DIM=2+3,TILT=4+1",
        "PRESET 1 PAN 43981",
        "UNDO",
        "REDO",
        "MOVESET 1:23:11 9:4:1",
        "UNDO",
        "REDO",
    ]
    .iter()
    .enumerate()
    {
        let at = n as u64 * 100;
        run(&mut s, at, cmd);
        check(&s, at, true);
        if n == 1 {
            assert!(!s.engine.frames(at).contains_key(&11));
        }
        if n == 2 {
            assert!(s.engine.frames(at).contains_key(&11));
        }
    }
    let journal = s.encode();
    let mut copy = Session::decode(&journal).unwrap();
    check(&copy, 0, false);
    run(&mut copy, 0, "GO 1;GO 2:1");
    check(&copy, 2000, true);
    assert_eq!(s.engine.frames(2000), copy.engine.frames(2000));
}

#[test]
fn stops_and_restarts_switch_between_inline_and_expanded_tables() {
    let mut s = Session::default();
    run(&mut s, 0, "PATCH 1 1 512 DIM;SELECT 1");
    check(&s, 0, false);
    for n in 1..=INLINE + 2 {
        run(
            &mut s,
            0,
            &format!("SET DIM {};STORE {n}:1 0;GO {n}:1", n * 5000),
        );
    }
    run(&mut s, 1, "CLEAR");
    let verify = |s: &Session, at, count: usize| {
        with_walk(&s.engine, at, |w| {
            let walk = w.unwrap();
            assert_eq!(walk.voices.len(), count);
            assert_eq!(walk.voices.iter().flatten().count(), count);
        });
        check(s, at, true);
    };
    verify(&s, 10, INLINE + 2);
    run(&mut s, 20, "STOP 2 333");
    verify(&s, 30, INLINE + 1);
    run(&mut s, 40, "STOP 3 111");
    verify(&s, 45, INLINE);
    run(&mut s, 50, "GO 2:1");
    verify(&s, 60, INLINE + 1);
    run(&mut s, 80, "STOP ALL");
    check(&s, 90, false);
}

#[test]
fn changing_profile_order_with_every_attribute_and_declared_fine_offset() {
    // Include non-numeric lexical order (AUX10 before AUX2), a reverse patch,
    // sparse playback layers, and repeated profiles parsed independently.
    let mut s = Session::default();
    let n = ATTRIBUTES.len();
    for i in 0..6 {
        let profile = (0..n)
            .map(|j| {
                let idx = match i {
                    0 | 1 | 3 => j,
                    2 => n - j - 1,
                    _ => (j + 17) % n,
                };
                format!("{}={}+{}", ATTRIBUTES[idx], 2 * n - j, j + 1)
            })
            .collect::<Vec<_>>()
            .join(",");
        run(
            &mut s,
            0,
            &format!("PATCH {} {} 1 {profile}", 55001 + i, i + 1),
        );
    }
    for sid in [8, 1, 3, 7] {
        run(&mut s, 0, "SELECT 55001 THRU 55006");
        for (j, a) in ATTRIBUTES.iter().enumerate() {
            if sid != 8 && j % (sid + 1) == 0 {
                continue;
            }
            run(
                &mut s,
                0,
                &format!(
                    "SET {a} {} THRU {}",
                    (j * 619 + sid * 173) % 65536,
                    65535 - j * 431
                ),
            );
        }
        run(
            &mut s,
            0,
            &format!("STORE {sid}:1 {} {};CLEAR;GO {sid}:1", 31 * sid, 100 * sid),
        );
    }
    for t in (0..1250).step_by(25) {
        check(&s, t, true);
    }
}

#[test]
fn changing_many_voices_match_all_slots_across_sparse_and_dense_shows() {
    for sparse in [false, true] {
        let mut s = Session::default();
        // Alternating physical and virtual DIM, non-contiguous fine bytes and IDs.
        for i in 0..72 {
            let mode = if i % 2 == 0 {
                "B=4+3,R=2+6,G=1+5"
            } else {
                "DIM=1+7,R=3+2,B=4,G=6,PAN=5+8"
            };
            run(
                &mut s,
                0,
                &format!("PATCH {} {} {} {mode}", i * 5 + 2, i % 4 + 1, i / 4 * 9 + 1),
            );
        }
        run(
            &mut s,
            0,
            "PATCH 65535 5 511 DIM16;HOME 7 PAN 43981;CELL 65535 7;\
            SELECT 65535;SET DIM 49000;STORE 500:1 0;CLEAR;\
            SELECT 7;ADJUST R -300;STORE 400:1 0;CLEAR",
        );
        let limit = if sparse { 257 } else { 16 };
        for n in 1..=limit {
            let target = 12 + 5 * (n * 11 % 70);
            let select = if sparse {
                format!("SELECT 7 {target}")
            } else {
                format!(
                    "SELECT {}",
                    (0..72)
                        .map(|i| (5 * i + 2).to_string())
                        .collect::<Vec<_>>()
                        .join(" ")
                )
            };
            let extra = if n % 3 == 0 {
                "SELECT 2;SET DIM 41234;"
            } else {
                ""
            };
            run(
                &mut s,
                0,
                &format!(
                    "{select};SET R {} THRU {};SET DIM {} THRU 51115;\
                SET B 999 THRU 50000;{extra}STORE {n}:1 {} {};CLEAR;PRIORITY {n} {};GO {n}:1",
                    n * 147,
                    65535 - n * 7,
                    n * 39,
                    101 * (n % 3),
                    17 * (n % 4),
                    98 + n % 7
                ),
            );
            if matches!(n, 8 | 9 | 16 | 64 | 128 | 256 | 257) {
                with_walk(&s.engine, 51, |w| {
                    let walk = w.unwrap();
                    assert_eq!(walk.sparse.is_some(), sparse && n > INLINE);
                    assert_eq!(walk.voices.iter().flatten().count(), n);
                });
                for t in [0, 17, 51, 130, 253, 510] {
                    check(&s, t, true);
                }
            }
        }
        assert_eq!(s.engine.frames(740).len(), 5);
        assert!(s.engine.frames(740)[&1].iter().any(|&v| v != 0));
        for (i, name) in [
            "GO 500:1;MODE 6 SUPER;MODE 9 SWAP;PRIORITY 1 255",
            "MODE 7 LTP;SOFT 7 ON;FADER 7 33000;MODE 6 HTP;GO 7:1",
            "GO 400:1;SELECT 7;SET B 12839;ADJUST R -166",
            "CLEAR;STOP 7 300;STOP 9 70",
            "HOLDSEQ 6 ON;SELECT 7;SET G 46000;STORE 5:2 70 12;CLEAR;GO 5:2",
            "GO 7:1;STOP 400;HOLDSEQ 6 OFF",
            "MODE 4 SUPER;FADER 4 1;PRIORITY 4 0;FADER 1 0",
            "UNDO",
            "REDO",
            "STOP 4 70;STOP 6 500",
            "GO 6:1",
        ]
        .iter()
        .enumerate()
        {
            let at = 1000 + 420 * i as u64;
            run(&mut s, at, name);
            for dt in [0, 1, 12, 69, 70, 71, 301, 410] {
                s.engine.drive(at + dt);
                check(&s, at + dt, true);
            }
        }
        run(&mut s, 6000, "STOP ALL");
        check(&s, 6001, false);
    }
}

#[test]
fn virtual_tracks_left_behind_rejoin_in_sequence_order_at_the_last_id() {
    let mut s = Session::default();
    run(
        &mut s,
        0,
        "PATCHSET 1:1:1:B=1 101:1:2:DIM 102:1:3:DIM 103:1:4:DIM \
      104:1:5:DIM 105:1:6:DIM 106:1:7:DIM 65535:5:511:DIM16",
    );
    for n in 1..=9 {
        if n % 2 == 0 {
            run(&mut s, 0, "SELECT 1;SET DIM 40000");
        }
        run(
            &mut s,
            0,
            &format!(
                "SELECT 65535;SET DIM {};STORE {n}:1 50;CLEAR;GO {n}:1",
                n * 5163
            ),
        );
    }
    let e = &s.engine;
    with_walk(e, 120, |w| {
        let mut walk = w.unwrap();
        // B precedes DIM. This fixture has no physical DIM visit. A jump
        // to 65535 must also handle a run of keys absent from the patch.
        walk.order(1, &e.patch[&1].profile);
        walk.sample(e, 1, 0, 120);
        walk.order(u16::MAX, &e.patch[&u16::MAX].profile);
        let q = walk.sparse.as_ref().unwrap();
        assert_eq!(q.selected, (0..9).collect::<Vec<_>>());
        assert!(q.queue.is_empty());
    });
    for now in [0, 1, 50, 120] {
        check(&s, now, true);
    }
    assert_eq!(&e.frames(120)[&5][510..], &(5163_u16 * 9).to_be_bytes());
}

#[test]
fn empty_absolute_vote_keeps_live_overlays_signed_sequences_and_releases() {
    let mut s = standalone();
    run(
        &mut s,
        20,
        "STOP 1 100;SELECT 1;ADJUST DIM 1500;STORE 12:1 30;CLEAR;GO 12:1",
    );
    for (i, op) in [
        "SELECT 1;SET R 255",
        "CLEAR",
        "SELECT 1;ADJUST R -1",
        "BLIND ON",
        "BLIND OFF;CLEAR;STOP 12 70",
        "STOP ALL",
        "SELECT 1;SET R 257;SET DIM 31111",
    ]
    .iter()
    .enumerate()
    {
        let at = 25 + i as u64 * 25;
        run(&mut s, at, op);
        for dt in [0, 1, 24] {
            with_walk(&s.engine, at + dt, |w| {
                assert!(w.unwrap().voices.is_empty())
            });
            check(&s, at + dt, false);
        }
    }
    let journal = s.encode();
    let copy = Session::decode(&journal).unwrap();
    check(&copy, 0, false);
    assert_eq!(copy.engine.frames(0), s.engine.frames(1000));
}
