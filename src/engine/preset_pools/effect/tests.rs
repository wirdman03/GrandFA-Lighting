//! Neither catalog files nor timers are needed to recall or store these cards.
use super::*;

const DIM: &str = "FX1 LOOP DIM 0 FWD 0 N 1000 0:500:LIN:0 0:500:LIN:65535";
const RGB: &str = "FX1 LOOP RGB 0 FWD 0 N 2000 0:1000:SINE:65535,0,0 0:1000:SINE:0,0,65535";
const ZRGB: &str =
    "FX1 LOOP ZRGB 1 REV 0 N 1000 0:500:IN:257,514,771,1028 0:500:OUT:1285,1542,1799,2056";
const XYD: &str =
    "FX1 LOOP XYD 3 FWD 0 M 1200 0:600:LIN:10000,20000,30000 0:600:LIN:40000,50000,60000";

fn run(engine: &mut Engine, commands: &str) {
    for line in commands.split(';') {
        engine
            .apply(line.trim(), 0)
            .unwrap_or_else(|why| panic!("{line}: {why}"));
    }
}

fn save(engine: &mut Engine, id: u16, body: &str) {
    engine
        .store_pool_effect(&format!("POOLEFFECT {id} {body}"))
        .unwrap();
}

fn launch(engine: &mut Engine, id: u16) -> Result<String> {
    engine.recall_pool_effect(id, &Map::new(), &mut PoolTargets::default())
}

#[test]
fn reflected_time_axis_is_applied_before_phase_and_kept_in_playback() {
    let mut fwd = Engine::default();
    let mut alt = Engine::default();
    for (e, mode) in [(&mut fwd, "LOOP"), (&mut alt, "ALT")] {
        run(e, "PATCHSET 1:1:1:DIM16 2:1:3:DIM16 3:1:5:DIM16 4:1:7:DIM16 5:1:9:DIM16 6:1:11:DIM16 7:1:13:DIM16;SELECT 4 2 7 6 1 5 3");
        save(
            e,
            23,
            &format!(
                "FX1 {mode} DIM 0 REV 113 N 1750 50:500:EASE:7812 300:400:LIN:59032 500:0:LIN:0"
            ),
        );
        assert!(e
            .preset_pools("POOLVIEW 11 23 1 EFFECTS", 3)
            .unwrap()
            .contains(&format!("E@23@{mode}:DIM:")));
        launch(e, 23).unwrap();
    }
    for now in [
        0u64,
        1,
        225,
        920,
        1748,
        1749,
        1750,
        1751,
        2099,
        3355,
        3499,
        3500,
        6281,
        u64::MAX,
    ] {
        let pos = now % 3500;
        assert_eq!(alt.frames(now), fwd.frames(pos.min(3499 - pos)), "ms {now}");
    }
    assert_ne!(alt.frames(2030), fwd.frames(2030));
    run(&mut alt, "STORE 1:1 0;CLEAR");
    alt.apply("GO 1:1", 937).unwrap();
    for pos in [0, 1500, 1749, 1750, 2217, 3300, 3499] {
        assert_eq!(alt.frames(937 + pos), fwd.frames(pos.min(3499 - pos)));
    }
}

#[test]
fn a_finite_color_leaves_no_programmer_writes_and_zeroes_the_extras_only_during_its_turn() {
    let mut e = Engine::default();
    run(&mut e,"PATCH 3 1 10 R=1,G=2,B=3,W=4,A=5,UV=6;SELECT 3;SET DIM 65535;SET W 65535;SET A 32768;SET UV 257");
    let release = RGB.replace("LOOP", "RELEASE");
    save(&mut e, 12, &release);
    assert_eq!(e.pool_effect_gesture(12).unwrap(), "POOLMOMENT 12");
    assert!(launch(&mut e, 12).is_err());
    let before = e.frames(0);
    let start = e.prepare_moment(12).unwrap().unwrap();
    assert_eq!(e.frames(0), before);
    assert!(e.start_moment(start, 42).is_none());
    assert_eq!(e.frames(41), before);
    assert_eq!(&e.frames(42)[&1][9..15], &[255, 0, 0, 0, 0, 0]);
    assert_eq!(&e.frames(1042)[&1][9..15], &[0, 0, 255, 0, 0, 0]);
    assert_eq!(&e.frames(2041)[&1][12..15], &[0, 0, 0]);
    assert_eq!(e.frames(2042), before);
    assert_eq!(e.frames(u64::MAX), before);
    assert!(e.patterns.is_empty());
    let again = e.prepare_moment(12).unwrap().unwrap();
    assert!(e.start_moment(again, 3000).is_some());
    e.apply("SET DIM 0", 3150).unwrap();
    assert_eq!(&e.frames(3150)[&1][9..15], &[0; 6]);
    e.apply("SET DIM 65535", 3151).unwrap();
    assert!(e.has_moment(3151));
    e.apply("SET W 0", 3152).unwrap();
    assert!(!e.has_moment(3152));
    assert_eq!(&e.frames(3152)[&1][9..15], &[0, 0, 0, 0, 128, 1]);
}

#[test]
fn a_one_shot_yields_to_the_current_fade_and_never_holds_a_stale_sample() {
    let mut e = Engine::default();
    let mut lower = Engine::default();
    for desk in [&mut e, &mut lower] {
        run(desk,"PATCH 2 1 1 DIM16;SELECT 2;SET DIM 10000;STORE 1:1 0;SET DIM 50000;STORE 1:2 2000;CLEAR;GO 1:1;SELECT 2");
        save(
            desk,
            1,
            "FX1 ONE DIM 0 FWD 0 N 1000 500:0:LIN:3000 500:0:LIN:5000",
        );
    }
    let next = e.prepare_moment(1).unwrap().unwrap();
    e.start_moment(next, 200);
    let sample = |desk: &Engine, t| {
        let f = desk.frames(t);
        u16::from_be_bytes([f[&1][0], f[&1][1]])
    };
    assert_eq!(sample(&e, 200), 3000);
    for desk in [&mut e, &mut lower] {
        desk.apply("GO 1:2", 400).unwrap();
    }
    assert_eq!(sample(&e, 1199), 5000);
    assert_eq!(sample(&e, 1200), sample(&lower, 1200));
    assert!((10001..50000).contains(&sample(&lower, 1200)));
    assert_eq!(sample(&e, 2500), 50000);
    let again = e.prepare_moment(1).unwrap().unwrap();
    e.start_moment(again, 2700);
    assert_eq!(sample(&e, 2700), 3000);
    e.apply("STOP ALL", 2701).unwrap();
    assert_eq!(sample(&e, 2701), 0);
    assert!(!e.has_moment(2701));
    let next = e.prepare_moment(1).unwrap().unwrap();
    e.start_moment(next, 2800);
    e.apply("CLEAR", 2801).unwrap();
    assert_eq!(sample(&e, 2801), 0);
}

#[test]
fn single_pass_cards_require_their_original_kind_and_a_complete_selection() {
    let mut e = Engine::default();
    run(&mut e, "PATCHSET 1:1:1:PIXEL 2:1:5:DIM;SELECT 1 2");
    save(&mut e, 4, &RGB.replace("LOOP", "RELEASE"));
    save(&mut e, 5, DIM);
    assert!(e.prepare_moment(4).is_err());
    assert!(e.prepare_moment(5).unwrap().is_none());
    assert!(Effect::parse(&DIM.replace("LOOP", "RELEASE")).is_err());
    assert!(Effect::parse(&RGB.replace("LOOP", "ONE")).is_err());
    assert!(Effect::parse(&RGB.replace("LOOP", "ALT")).is_err());
    run(&mut e, "BLIND ON");
    assert!(e.prepare_moment(4).is_err());
}

#[test]
fn named_card_is_independent_of_presets_selection_and_patterns() {
    let mut e = Engine::default();
    run(&mut e, "PRESET 4 DIM 8000");
    save(&mut e, 4, &format!("{RGB} ~5275626973"));
    assert_eq!(
        e.preset_pools("POOLVIEW 17 4 1 EFFECTS", 2).unwrap(),
        "POOLVIEW #17 first=4 count=1 selected=0 E@4@LOOP:RGB:0:FWD:0:N:2000:2@0~5275626973 revision=2"
    );
    assert_eq!(
        e.preset_pools("POOLVIEW 18 5 1 EFFECTS", 2).unwrap(),
        "POOLVIEW #18 first=5 count=1 selected=0 revision=2"
    );
    assert!(launch(&mut e, 4).is_err());
    assert!(e.store_pool_effect(&format!("POOLEFFECT 4 {DIM}")).is_err());
    assert!(e.patterns.is_empty() && e.programmer.is_empty());
    assert!(e
        .preset_pools("POOLVIEW 1 4 1", 2)
        .unwrap()
        .contains("P@4@DIM@A@8000@0@0"));
    run(
        &mut e,
        "PATCHSET 3:1:10:R=1,G=2,B=3,W=4,A=5,UV=6 1:1:20:R=1,G=2,B=3,W=4,A=5,UV=6;SELECT 3 1",
    );
    assert_eq!(
        e.preset_pools("POOLVIEW 19 1 48 EFFECTS", 4).unwrap(),
        "POOLVIEW #19 first=1 count=48 selected=2 E@4@LOOP:RGB:0:FWD:0:N:2000:2@2~5275626973 revision=4"
    );
    assert_eq!(e.pool_effect_gesture(4).unwrap(), "POOLEFFRUN 4");
    assert!(e.patterns.is_empty() && e.programmer.is_empty());
    let journal = launch(&mut e, 4).unwrap();
    assert_eq!(journal, "POOLEFFRUN 4 65535,65534,65533");
    assert_eq!(e.selection, [3, 1]);
    let mut first = [0u8; 512];
    first[9] = 255;
    first[21] = 255;
    let mut second = [0u8; 512];
    second[11] = 255;
    second[19] = 255;
    for fid in [3, 1] {
        for a in ["W", "A", "UV"] {
            assert_eq!(e.programmer.get(&(fid, a)), Some(&Value::Level(0)));
        }
    }
    assert_eq!(e.frames(0)[&1], first);
    assert_eq!(e.frames(1000)[&1], second);
    assert_eq!(e.frames(2000)[&1], first);
    assert_eq!(launch(&mut e, 4).unwrap(), journal);
    assert_eq!(e.patterns.len(), 3);
    run(&mut e, "STORE 1:1 0;CLEAR");
    assert_eq!(e.frames(0)[&1], [0; 512]);
    e.apply("GO 1:1", 4321).unwrap();
    assert_eq!(e.frames(4321)[&1], first);
    assert_eq!(e.frames(5321)[&1], second);
    assert_eq!(e.frames(6321)[&1], first);
}

#[test]
fn mirrored_selection_order_and_sparse_grid_survive_in_cue() {
    let mut e = Engine::default();
    run(
        &mut e,
        "PATCHSET 5:1:1:PAN=1+2,TILT=3+4,DIM=5+6 2:1:10:PAN=1+2,TILT=3+4,DIM=5+6 \
        9:1:19:PAN=1+2,TILT=3+4,DIM=5+6 6:1:28:PAN=1+2,TILT=3+4,DIM=5+6;\
        GRID MAP 5:90:0 2:4:0 9:1:0 6:8:0;DISTRIBUTE X",
    );
    assert_eq!(e.selection, [5, 2, 9, 6]);
    save(&mut e, 12, XYD);
    assert_eq!(
        launch(&mut e, 12).unwrap(),
        "POOLEFFRUN 12 65535,65534,65533,65532"
    );
    let values: [[u16; 3]; 4] = [
        [10000, 20000, 30000],
        [35535, 40000, 50000],
        [30000, 40000, 50000],
        [10000, 20000, 30000],
    ];
    let mut expected = [0; 512];
    for (i, row) in values.into_iter().enumerate() {
        for (j, value) in row.into_iter().enumerate() {
            let at = i * 9 + j * 2;
            expected[at..at + 2].copy_from_slice(&value.to_be_bytes());
        }
    }
    assert_eq!(e.frames(0)[&1], expected);
    assert_eq!(e.frames(1200)[&1], expected);
    let phases = [0u16, 240, 120, 0];
    for (&fid, angle) in e.selection.iter().zip(phases) {
        for axis in ["PAN", "TILT", "DIM"] {
            assert!(
                matches!(e.programmer[&(fid,axis)], Value::Pattern(_, phase, _) if phase.angle == angle)
            );
        }
    }
    run(&mut e, "STORE 1:0.125 0;CLEAR");
    e.apply("GO 1:0.125", 1234).unwrap();
    assert_eq!(e.frames(1234)[&1], expected);
    assert_eq!(e.frames(2434)[&1], expected);
}

#[test]
fn fractional_degrees_are_rounded_per_lane_with_effective_direction() {
    for (sense, angles) in [
        (
            "FWD",
            [
                0u16, 337, 315, 292, 270, 247, 225, 202, 180, 157, 135, 112, 90, 67, 45, 22,
            ],
        ),
        (
            "REV",
            [
                0, 23, 45, 68, 90, 113, 135, 158, 180, 203, 225, 248, 270, 293, 315, 338,
            ],
        ),
    ] {
        let card = Effect::parse(&DIM.replace("0 FWD", &format!("16 {sense}"))).unwrap();
        assert!(card.distribution(15).is_err());
        let d = card.distribution(37).unwrap();
        assert_eq!(d.programs.len(), 1);
        for i in 0..37 {
            assert_eq!(card.assignment(&d, i).1.angle, angles[i % 16]);
        }
    }
    let card = Effect::parse(&DIM.replace("FWD 0", "REV 359")).unwrap();
    let d = card.distribution(65535).unwrap();
    assert_eq!(card.assignment(&d, 65534).1.angle, 359);
    assert_eq!(card.assignment(&d, 32768).1.angle, 179);
    assert!(card.distribution(65536).is_err());
}

#[test]
fn relative_dim_is_a_signed_cycle_on_top_of_the_programmed_level() {
    let mut e = Engine::default();
    run(&mut e, "PATCH 3 1 10 DIM16;SELECT 3;SET DIM 20000");
    save(
        &mut e,
        1,
        "FX1 LOOP RDIM 0 FWD 0 N 2000 0:1000:SINE:-11000 0:1000:SINE:15600",
    );
    assert_eq!(launch(&mut e, 1).unwrap(), "POOLEFFRUN 1 65535");
    assert!(e.patterns[&65535].relative());
    assert_eq!(e.programmer[&(3, "DIM")], Value::Level(20000));
    let check = |e: &Engine, start: u64| {
        for (dt, level) in [(0, 9000u16), (500, 22300), (1000, 35600), (2000, 9000)] {
            assert_eq!(e.frames(start + dt)[&1][9..11], level.to_be_bytes());
        }
    };
    check(&e, 0);
    run(&mut e, "STORE 5:2 0;CLEAR");
    e.apply("GO 5:2", 3971).unwrap();
    check(&e, 3971);
}

#[test]
fn zoom_rgb_keeps_other_channels_and_explicitly_clears_only_existing_extras() {
    let mut e = Engine::default();
    run(
        &mut e,
        "PATCHSET 3:1:10:R=1,G=2,B=3,W=4,A=5,UV=6,LIME=7,ZOOM=8,FOCUS=9 \
       4:1:30:R=1,G=2,B=3,ZOOM=4 5:1:45:PIXEL;\
       SELECT 3;SET W 10000;SET A 10000;SET UV 10000;SET LIME 10000;SET FOCUS 65535;SELECT 3 4 5",
    );
    save(&mut e, 2, ZRGB);
    assert_eq!(
        e.preset_pools("POOLVIEW 20 1 2 EFFECTS", 3).unwrap(),
        "POOLVIEW #20 first=1 count=2 selected=3 E@2@LOOP:ZRGB:1:REV:0:N:1000:2@2 revision=3"
    );
    let before = e.frames(0);
    let before_edits = e.pool_edits;
    assert!(launch(&mut e, 2).unwrap_err().contains("ZOOM"));
    assert_eq!(before, e.frames(0));
    assert_eq!(before_edits, e.pool_edits);
    assert!(e.patterns.is_empty() && e.pool_patterns.is_empty());
    run(&mut e, "SELECT 3 4");
    assert_eq!(
        launch(&mut e, 2).unwrap(),
        "POOLEFFRUN 2 65535,65534,65533,65532"
    );
    for a in EXTRA {
        assert_eq!(e.programmer.get(&(3, a)), Some(&Value::Level(0)));
        assert!(!e.programmer.contains_key(&(4, a)));
    }
    for fid in [3, 4] {
        assert!(!e.programmer.contains_key(&(fid, "DIM")));
    }
    let mut first = [0u8; 512];
    first[9..18].copy_from_slice(&[2, 3, 4, 0, 0, 0, 0, 1, 255]);
    first[29..33].copy_from_slice(&[2, 3, 4, 1]);
    let mut second = [0u8; 512];
    second[9..18].copy_from_slice(&[6, 7, 8, 0, 0, 0, 0, 5, 255]);
    second[29..33].copy_from_slice(&[6, 7, 8, 5]);
    assert_eq!(e.frames(0)[&1], first);
    assert_eq!(e.frames(500)[&1], second);
    run(&mut e, "STORE 1 0;CLEAR;GO 1");
    assert_eq!(e.frames(0)[&1], first);
    assert_eq!(e.frames(500)[&1], second);
}

#[test]
fn never_publish_partial_colors_when_an_auxiliary_zero_is_unattainable() {
    for conflict in [
        "ADJUST UV 2000",
        "REL A 1",
        "CALIBRATE 3 W 100 65535",
        "PRESET 1 REL W 0;USE 1",
    ] {
        let mut e = Engine::default();
        run(&mut e,"PATCHSET 2:1:1:PIXEL 3:1:10:R=1,G=2,B=3,W=4,A=5,UV=6;SELECT 3;SET W 50000;SET UV 65000");
        run(&mut e, conflict);
        run(&mut e, "SELECT 2 3");
        save(&mut e, 4, RGB);
        let before = e.frames(0);
        assert!(e.pool_effect_gesture(4).is_err(), "{conflict}");
        assert!(launch(&mut e, 4).is_err(), "{conflict}");
        assert!(e.patterns.is_empty() && e.pool_patterns.is_empty());
        assert!(!e.programmer.contains_key(&(2, "R")));
        assert_eq!(e.selection, [2, 3]);
        assert_eq!(before, e.frames(0));
    }
}

#[test]
fn reservations_distinguish_authored_motifs_shared_columns_and_later_edits() {
    let mut e = Engine::default();
    run(
        &mut e,
        "PATCH 3 1 10 PIXEL;SELECT 3;PATTERN 65535 0:0:500 65535:0:500",
    );
    save(
        &mut e,
        4,
        "FX1 LOOP RGB 0 FWD 0 N 1000 0:500:LIN:0,0,0 0:500:LIN:65535,65535,65535",
    );
    save(&mut e, 5, DIM);
    let macros = Map::from([(1, "CYCLE DIM 65534 0 0 FREE".to_owned())]);
    let mut cache = PoolTargets::default();
    let first = e.recall_pool_effect(4, &macros, &mut cache).unwrap();
    assert_eq!(first, "POOLEFFRUN 4 65533,65533,65533");
    assert_eq!(e.patterns.len(), 2);
    assert_eq!(
        e.recall_pool_effect(5, &macros, &mut cache).unwrap(),
        "POOLEFFRUN 5 65533"
    );
    assert_eq!(e.recall_pool_effect(4, &macros, &mut cache).unwrap(), first);
    assert_eq!(e.patterns.len(), 2);
    run(&mut e, "PATTERN 65533 5:0:500 7:0:500");
    assert_eq!(
        e.recall_pool_effect(5, &macros, &mut cache).unwrap(),
        "POOLEFFRUN 5 65532"
    );
    assert_eq!(
        e.patterns[&65533].describe(65533),
        "STEPS 65533 5:0:500 7:0:500"
    );
    assert_eq!(
        e.patterns[&65535].describe(65535),
        "STEPS 65535 0:0:500 65535:0:500"
    );
    assert!(!e.patterns.contains_key(&65534));
    assert_eq!(e.patterns.len(), 3);
}

#[test]
fn one_free_motif_is_not_enough_for_three_distinct_axes() {
    let mut e = Engine::default();
    run(&mut e, "PATCH 1 1 1 PIXEL;SELECT 1;SET B 40000");
    save(&mut e, 1, RGB);
    let before = e.frames(0);
    let edits = e.pool_edits;
    let mut cache = PoolTargets::default();
    let macros = Map::new();
    // Reserve down to the final M without materializing 65,534 Patterns.
    for n in (2..=u16::MAX).rev() {
        assert_eq!(cache.free_pattern(&macros, &e.patterns).unwrap(), n);
    }
    assert!(e.recall_pool_effect(1, &macros, &mut cache).is_err());
    assert!(e.patterns.is_empty() && e.pool_patterns.is_empty());
    assert_eq!(e.pool_edits, edits);
    assert_eq!(before, e.frames(0));
    assert_eq!(launch(&mut e, 1).unwrap(), "POOLEFFRUN 1 65535,65534,65533");
}

#[test]
fn one_chase_pulse_per_slot_and_correctly_reversed_selection() {
    let mut e = Engine::default();
    run(
        &mut e,
        "PATCHSET 1:1:1:DIM 2:1:2:DIM 3:1:3:DIM 4:1:4:DIM 5:1:5:DIM 6:1:6:DIM 7:1:7:DIM 8:1:8:DIM;\
                SELECT 3 7 2 8 4 6 1 5",
    );
    for (slot, direction, indexes) in [
        (1, "FWD", [2usize, 6, 1, 7, 3, 5, 0, 4]),
        (2, "REV", [2, 4, 0, 5, 3, 7, 1, 6]),
    ] {
        save(
            &mut e,
            slot,
            &format!("FX1 LOOP DIM 0 {direction} 0 N 2000 CUT"),
        );
        assert_eq!(
            launch(&mut e, slot).unwrap(),
            format!("POOLEFFRUN {slot} 65535")
        );
        for (pulse, index) in indexes.into_iter().enumerate() {
            let mut expected = [0u8; 512];
            expected[index] = 255;
            for now in [pulse as u64 * 250, pulse as u64 * 250 + 249] {
                assert_eq!(e.frames(now)[&1], expected);
            }
        }
        assert_eq!(e.patterns.len(), 1);
    }
}

// Independent piecewise pulse model. It has no phase factoring, Step table,
// or per-fixture motif. Time and rounded boundaries share 1/360 ms units.
fn pulse(slots: u64, lane: u64, period: u64, position: u64, fade: bool) -> i32 {
    let n = slots.max(2);
    let edge = |index: u64| ((index * period + n / 2) / n) * 360;
    let (peak, end) = (edge(lane), edge(lane + 1));
    let ramp = |part: u64, total: u64| ((65535 * part + total / 2) / total) as i32;
    if (peak..end).contains(&position) {
        return if fade {
            ramp(end - position, end - peak)
        } else {
            65535
        };
    }
    let prev = if lane == 0 { n - 1 } else { lane - 1 };
    let (from, to) = (edge(prev), edge(prev + 1));
    if fade && (from..to).contains(&position) {
        return ramp(position - from, to - from);
    }
    0
}

#[test]
fn compare_native_chases_to_shared_pulse_edges_through_fractional_angles_and_wrap() {
    let clock = Clock::parse("FREE").unwrap();
    for (slots, period) in [
        (1u64, 9u64),
        (2, 5),
        (3, 11),
        (7, 89),
        (8, 80),
        (16, 2000),
        (17, 3059),
        (30, 421),
        (64, 4000),
        (512, 1537),
        (1024, 2048),
        (7, u64::from(u32::MAX)),
    ] {
        for direction in ["FWD", "REV"] {
            for shape in ["FADE", "CUT"] {
                let body = format!("FX1 LOOP DIM 0 {direction} 79 N {period} {shape}");
                let card = Effect::parse(&body).unwrap();
                let d = card.distribution(slots as usize).unwrap();
                let patterns = d
                    .programs
                    .iter()
                    .map(|s| pattern(s).unwrap())
                    .collect::<Vec<_>>();
                if slots == 1024 {
                    assert_eq!(patterns.len(), 128);
                }
                for i in 0..slots {
                    let (index, phase) = card.assignment(&d, i as usize);
                    let lane = if direction == "REV" {
                        (slots - i) % slots
                    } else {
                        i
                    };
                    let start = ((lane * period + slots.max(2) / 2) / slots.max(2) + period
                        - 79 * period / 360)
                        % period;
                    for ms in [
                        0,
                        1,
                        period / 2,
                        period - 1,
                        period,
                        3 * period + 17,
                        start,
                        (start + period - 1) % period,
                    ] {
                        let pos = (ms * 360 + period * 79) % (period * 360);
                        let expected = pulse(slots, lane, period, pos, shape == "FADE");
                        let actual =
                            patterns[index].sample(u128::from(ms) * 100, phase.angle, clock, None);
                        assert_eq!(actual, expected, "{body}, {i} of {slots} at {ms} ms");
                    }
                }
            }
        }
    }
}

#[test]
fn source_is_strict_and_never_substitutes_another_mode_or_axis() {
    let mut e = Engine::default();
    for body in [
        "FX1 LOOP DIM 0 FWD 0 N 2 CUT",
        "FX1 LOOP DIM 0 FWD 0 N 4 FADE",
        "FX1 LOOP PAN 1 FWD 359 N 2 1:0:LIN:0 1:0:LIN:65535",
        "FX1 LOOP TILT 0 FWD 0 N 2 0:1:EASE:0 1:0:LIN:65535",
        "FX1 LOOP XY 2 REV 0 M 2 0:1:OUT:0,65535 1:0:IN:65535,0",
        "FX1 LOOP RDIM 0 FWD 0 N 4294967295 0:1:IN:-65535 4294967294:0:LIN:65535",
    ] {
        assert!(Effect::parse(body).is_ok(), "{body}");
    }
    for body in [
        "FX1 LOOP DIM 0 FWD 0 N 1 CUT",
        "FX1 LOOP DIM 4 FWD 0 N 7 FADE",
        "FX1 LOOP DIM 0 FWD 0 N 20 FADE 1:0:IN:6",
        "FX1 LOOP RGB 0 FWD 0 N 20 CUT",
        "FX1 LOOP DIM 5 REV 2 N 20 CUT",
        "FX1 LOOP DIM 0 REV 360 N 20 CUT",
        "FX1 LOOP DIM 0 FWD 0 M 10 CUT",
        "FX1 LOOP RDIM 0 FWD 0 N 10 CUT",
        "FX1 LOOP DIM 0 FWD 0 N 10 10:0:LIN:0",
        "FX1 LOOP DIM 0 FWD 0 N 10 0:0:LIN:0 10:0:LIN:1",
        "FX1 LOOP DIM 0 FWD 0 N 9 0:5:LIN:0 5:0:LIN:1",
        "FX1 LOOP DIM 0 FWD 0 N 10 0:5:LIN:-1 5:0:LIN:1",
        "FX1 LOOP RDIM 0 FWD 0 N 10 0:5:LIN:-65536 5:0:LIN:1",
        "FX1 LOOP DIM 0 FWD 0 N 10 0:5:LIN:65536 5:0:LIN:1",
        "FX1 LOOP RGB 0 FWD 0 N 10 0:5:LIN:1,2 5:0:LIN:1,2,3",
        "FX1 LOOP RGB 0 FWD 0 N 10 0:5:LIN:1,2,3 5:0:LIN:1,2,3,4",
        "FX1 LOOP DIM 0 FWD 0 N 4294967295 0:1:LIN:0 4294967295:0:LIN:1",
        "FX1 LOOP DIM 0 FWD 0 N 10 0:5:FAST:0 5:0:LIN:1",
        "FX1 ONE DIM 0 FWD 0 N 10 CUT",
        "FX1 ALT DIM 0 FWD 0 N 10 CUT",
        "FX1 RELEASE DIM 0 FWD 0 N 10 CUT",
        "FX2 LOOP DIM 0 FWD 0 N 10 CUT",
        "FX1 LOOP DIM 0 REVERSE 0 N 10 CUT",
        "FX1 LOOP DIM 00 REV 0 N 10 CUT",
        "FX1  LOOP DIM 0 REV 0 N 10 CUT",
        "FX1 LOOP DIM 0 REV 0 N 10 CUT ",
        "FX1 LOOP DIM 0 REV 0 N 10 CUT;CLEAR",
    ] {
        assert!(
            e.store_pool_effect(&format!("POOLEFFECT 1 {body}"))
                .is_err(),
            "{body}"
        );
    }
    for id in ["0", "01", "+1", "65536"] {
        assert!(e
            .store_pool_effect(&format!("POOLEFFECT {id} {DIM}"))
            .is_err());
    }
    for name in ["", "-", "FF", "c389", "09", "2042", "420A", "4F ~5431"] {
        assert!(
            e.store_pool_effect(&format!("POOLEFFECT 1 {DIM} ~{name}"))
                .is_err(),
            "{name}"
        );
    }
    assert!(e
        .store_pool_effect(&format!("POOLEFFECT 1 {DIM} ~{}", "41".repeat(81)))
        .is_err());
    assert!(e
        .store_pool_effect(&format!("POOLEFFECT 1 {DIM} ~{}", "41".repeat(2048)))
        .is_err());
    assert!(e.pool_effects.is_empty() && e.patterns.is_empty());
    assert_eq!(e.pool_edits, 0);
    let body = |n| format!("FX1 LOOP DIM 0 FWD 0 N {n}{}", " 0:1:LIN:2000".repeat(n));
    assert!(Effect::parse(&body(65)).is_err());
    save(&mut e, 65535, &format!("{} ~{}", body(64), "41".repeat(80)));
    assert_eq!(e.pool_effects.len(), 1);
}

#[test]
fn bounded_catalog_selection_and_journal_even_when_every_pattern_is_distinct() {
    let mut e = Engine::default();
    run(&mut e, "PATCH 1 1 1 DIM;SELECT 1");
    save(&mut e, 1, DIM);
    run(&mut e, "BLIND ON;SELECT 1");
    assert!(launch(&mut e, 1).is_err());
    assert!(e.store_pool_effect(&format!("POOLEFFECT 2 {DIM}")).is_err());
    run(&mut e, "BLIND OFF");
    for id in 2..=MAX_CARDS {
        save(&mut e, id as u16, "FX1 LOOP DIM 0 FWD 0 N 1537 FADE");
    }
    assert!(e
        .store_pool_effect(&format!("POOLEFFECT 65535 {DIM}"))
        .is_err());
    let mut targets = PoolTargets::default();
    let before = e.pool_edits;
    assert!(e
        .apply_pool_record("POOLCASE E 2 COPY 65535", &Map::new(), &mut targets)
        .is_err());
    assert_eq!(e.pool_edits, before);
    e.apply_pool_record("POOLCASE E 2 MOVE 65535", &Map::new(), &mut targets)
        .unwrap();
    assert_eq!(e.pool_effects.len(), MAX_CARDS);
    e.apply_pool_record("POOLCASE E 65535 MOVE 2", &Map::new(), &mut targets)
        .unwrap();
    let card = &e.pool_effects[&2];
    assert!(card.distribution(0).is_err());
    assert!(card.distribution(769).is_err());
    assert!(card.distribution(521).is_err());
    let wide = card.distribution(512).unwrap();
    let mut cache = PoolTargets::default();
    let m = Motifs::prepare(&e, &wide, &Map::new(), &mut cache).unwrap();
    assert_eq!(m.fresh.len(), 512);
    assert!(m.record(65535).len() <= 4096);
    assert!(e.patterns.is_empty() && e.pool_patterns.is_empty());
}
