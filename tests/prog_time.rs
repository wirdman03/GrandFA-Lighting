//! Programmer transition checks. Synthetic show and simulated milliseconds.
use lanterne::session::Session;

fn run(s: &mut Session, at: u64, lines: &str) {
    for cmd in lines.split(';') {
        s.execute(cmd, at)
            .unwrap_or_else(|e| panic!("{cmd} at {at}: {e}"));
    }
}
fn show(lines: &str) -> Session {
    let mut s = Session::default();
    run(&mut s, 0, lines);
    s
}
fn edit(s: &mut Session, generation: u64, args: &str) {
    let cmd = format!("TIMEEDIT 1 42 {generation} 1 PROG {args}");
    let reply = s.engine.time_master(&cmd, 42).unwrap();
    assert!(reply.starts_with(&format!(
        "TIMEEDIT #1 revision=42 generation={} ",
        generation + 1
    )));
}
fn frame<const N: usize>(s: &Session, time: u64) -> [u16; N] {
    let f = s.engine.frames(time)[&1];
    std::array::from_fn(|i| u16::from_be_bytes([f[2 * i], f[2 * i + 1]]))
}
#[test]
fn a_new_entry_picks_up_the_current_level_but_the_target_is_immediately_storable() {
    let mut s = show("PATCH 1 1 1 DIM16;SELECT 1;SET DIM 10000");
    edit(&mut s, 0, "ON 500");
    run(&mut s, 100, "SET DIM 60000");
    assert_eq!(frame(&s, 100), [10000]);
    assert_eq!(frame(&s, 350), [35000]);
    run(&mut s, 350, "STORE 1:1 1000;SET DIM 15000");
    assert_eq!(frame(&s, 350), [35000]);
    assert_eq!(frame(&s, 600), [25000]);
    assert_eq!(frame(&s, 850), [15000]);
    run(&mut s, 900, "CLEAR;GO 1:1");
    assert_eq!(frame(&s, 1400), [30000]);
    assert_eq!(frame(&s, 1900), [60000]);
}
#[test]
fn a_relative_preset_fades_from_zero_and_retargets_from_the_instantaneous_delta() {
    let mut s = show("PATCH 1 1 1 DIM16;SELECT 1;SET DIM 30000;PRESET 1 REL DIM -24000");
    edit(&mut s, 0, "ON 1000");
    run(&mut s, 50, "USE 1");
    assert_eq!(frame(&s, 50), [30000]);
    assert_eq!(frame(&s, 550), [18000]);
    run(&mut s, 550, "ADJUST DIM 12000");
    assert_eq!(frame(&s, 550), [18000]);
    assert_eq!(frame(&s, 1050), [30000]);
    assert_eq!(frame(&s, 1550), [42000]);
}

#[test]
fn individual_times_are_independent_explicit_and_latched_at_entry() {
    let mut s=show("PATCHSET 1:1:1:DIM16 2:1:3:DIM16 3:1:5:DIM16;SELECT ALL;SET DIM 10000;SELECT 1;PTIME FADE DIM 0;SELECT 2;PTIME FADE DIM 1000;PTIME DELAY DIM 250;SELECT ALL");
    edit(&mut s, 0, "ON 500");
    run(&mut s, 100, "SET DIM 50000");
    assert_eq!(frame(&s, 100), [50000, 10000, 10000]);
    run(&mut s, 120, "PTIME FADE DIM 0;PTIME DELAY DIM 0");
    edit(&mut s, 1, "OFF 2000");
    assert_eq!(frame(&s, 350), [50000, 10000, 30000]);
    assert_eq!(frame(&s, 600), [50000, 20000, 50000]);
    assert_eq!(frame(&s, 1350), [50000; 3]);
    run(&mut s, 1400, "PTIME FADE DIM 900;SET DIM 17000");
    assert_eq!(frame(&s, 1400), [17000; 3]);
    edit(&mut s, 2, "ON 0");
    run(&mut s, 1500, "SET DIM 8000");
    assert_eq!(frame(&s, 1800), [14000; 3]);
    run(
        &mut s,
        1900,
        "PTIME FADE DIM OFF;PTIME DELAY DIM 100;SET DIM 48000",
    );
    assert_eq!(frame(&s, 1999), [13000; 3]);
    assert_eq!(frame(&s, 2000), [48000; 3]);
}
#[test]
fn both_layers_can_pick_up_a_signed_playback_without_a_jump() {
    for (op, mid) in [
        ("SET DIM 40000", 30000),
        ("ADJUST DIM 10000", 30000),
        ("BATCH SET DIM 40000 ; ADJUST DIM 10000", 35000),
    ] {
        let mut s=show("PATCH 1 1 1 DIM16;SELECT 1;SET DIM 30000;ADJUST DIM -10000;STORE 1 0;CLEAR;GO 1;SELECT 1");
        assert_eq!(frame(&s, 10), [20000]);
        edit(&mut s, 0, "ON 1000");
        s.execute(op, 100).unwrap();
        assert_eq!(frame(&s, 100), [20000], "{op}");
        assert_eq!(frame(&s, 600), [mid], "{op}");
        assert_eq!(frame(&s, 1100), [2 * (mid - 10000)], "{op}");
    }
}
#[test]
fn batch_undo_redo_retain_only_adjacent_envelopes_and_reload_is_cold() {
    let mut s = show("PATCHSET 1:1:1:DIM16 2:1:3:DIM16;SELECT ALL;SET DIM 10000");
    edit(&mut s, 0, "ON 800");
    s.execute("BATCH SELECT 1 THRU 2 ; SET DIM 60000 THRU 30000", 100)
        .unwrap();
    let before = s.encode();
    assert!(s
        .execute("BATCH SELECT 1 ; SET DIM 0 ; SET UNKNOWN 1", 200)
        .is_err());
    assert_eq!(before, s.encode());
    assert_eq!(frame(&s, 500), [35000, 20000]);
    run(&mut s, 500, "UNDO");
    assert_eq!(frame(&s, 500), [35000, 20000]);
    assert_eq!(frame(&s, 900), [22500, 15000]);
    run(&mut s, 900, "REDO");
    assert_eq!(frame(&s, 900), [22500, 15000]);
    assert_eq!(frame(&s, 1300), [41250, 22500]);
    assert_eq!(frame(&s, 1700), [60000, 30000]);
    assert_eq!(s.encode(), before);
    assert!(!before.contains("TIMEEDIT"));
    let mut cold = Session::decode(&before).unwrap();
    assert_eq!(frame(&cold, 0), [60000, 30000]);
    assert!(cold
        .engine
        .time_master("TIMEVIEW 1 1", 0)
        .unwrap()
        .contains("prog=0 prog_ms=0"));
}
#[test]
fn blind_edits_do_not_move_physical_ramps_and_editors_show_the_target() {
    let mut s = show("PATCH 1 1 1 DIM16;SELECT 1");
    edit(&mut s, 0, "ON 600");
    run(&mut s, 100, "SET DIM 60000");
    let encoder = |s: &Session| {
        s.engine
            .encoder_view("ENCVIEW 6 42 1 1 DIM", 42, 300)
            .unwrap()
    };
    assert_eq!(encoder(&s), "ENCVIEW #6 42 1 1 0 DIM@20000@60000@1@-@0");
    let dmx = s
        .engine
        .surface_layer("SURFLAYER 7 42 1 0 1 0 DMX 0", 42, 300)
        .unwrap();
    assert!(dmx.contains("1:78:2:32"), "{dmx}");
    run(&mut s, 200, "BLIND ON;SELECT 1;SET DIM 12345");
    assert_eq!(encoder(&s), "ENCVIEW #6 42 1 1 1 DIM@20000@12345@1@-@0");
    run(&mut s, 250, "CLEAR;BLIND OFF");
    assert_eq!(frame(&s, 400), [30000]);
    assert_eq!(frame(&s, 700), [60000]);
}
#[test]
fn direct_wheel_cuts_only_its_channel_and_honors_target_based_deltas() {
    let mut s =
        show("PATCHSET 1:1:1:DIM16 2:1:3:DIM16;SELECT ALL;SET DIM 10000;PTIME FADE DIM 600");
    edit(&mut s, 0, "ON 900");
    run(&mut s, 100, "SET DIM 40000;SELECT 1");
    assert_eq!(frame(&s, 300), [20000, 20000]);
    assert_eq!(
        s.engine.program_edit("DIRECT SET DIM BY 100", 300).unwrap(),
        "SET DIM BY 100"
    );
    assert_eq!(frame(&s, 300), [40100, 20000]);
    s.engine
        .program_edit("DIRECT ADJUST DIM -1000", 300)
        .unwrap();
    assert_eq!(frame(&s, 400), [39100, 25000]);
    s.engine.program_edit("ADJUST DIM 5000", 400).unwrap();
    assert_eq!(frame(&s, 700), [42100, 40000]);
    s.engine.program_edit("DIRECT ADJUST DIM OFF", 700).unwrap();
    assert_eq!(frame(&s, 700), [40100, 40000]);
}
#[test]
fn phaser_targets_keep_running_while_single_step_previews_the_exact_step() {
    let mut s = show("PATCH 1 1 1 DIM16;SELECT 1");
    edit(&mut s, 0, "ON 500");
    run(&mut s, 0, "PHASER DIM 0 60000 1000 50 0 0 SMOOTH");
    assert_eq!(frame(&s, 250), [15000]);
    s.engine
        .program_clock("PROGCLOCK 1 42 0 LIVE STEP 2", 42, 250)
        .unwrap();
    assert_eq!(frame(&s, 250), [60000]);
    s.engine
        .program_clock("PROGCLOCK 2 42 1 LIVE STEP OFF", 42, 250)
        .unwrap();
    assert_eq!(frame(&s, 250), [15000]);
    assert_eq!(frame(&s, 500), [60000]);
    assert_eq!(frame(&s, 750), [30000]);
}

#[test]
fn palette_presets_color_and_feature_links_pick_up_real_levels() {
    let mut s=show("PATCH 1 1 1 R=1+2,G=3+4,B=5+6;SELECT 1;LINKVALUE ABS R 0;PRESET 1 R 60000;PRESET 2 G 40000;PRESET 3 B 20000;PALETTE 7 P1 P2 P3;COLORPRESET 8 STORE 10000 20000 30000");
    edit(&mut s, 0, "ON 400");
    run(&mut s, 100, "APPLYPALETTE 7");
    assert_eq!(frame(&s, 300), [30000, 20000, 10000]);
    run(&mut s, 300, "COLORPRESET 8 APPLY");
    assert_eq!(frame(&s, 300), [30000, 20000, 10000]);
    assert_eq!(frame(&s, 500), [20000; 3]);
    run(&mut s, 500, "LINKVALUE ABS R 60000");
    assert_eq!(frame(&s, 700), [40000; 3]);
    s.engine
        .program_edit("DIRECT SETPAIR G 5000 B 18000", 700)
        .unwrap();
    assert_eq!(frame(&s, 800), [50000, 5000, 18000]);
    s.engine
        .program_edit("DIRECT LINKVALUE ABS G 12000", 800)
        .unwrap();
    assert_eq!(frame(&s, 800), [12000; 3]);
    run(&mut s, 900, "USE 1");
    assert_eq!(frame(&s, 1000), [24000, 12000, 12000]);
    run(&mut s, 1000, "LINKVALUE ABS G OFF");
    assert_eq!(frame(&s, 1050), [0; 3]);
}

#[test]
fn align_and_clear_distinguish_inactive_markers_from_removed_values() {
    let mut s = show("PATCHSET 1:1:1:DIM16 2:1:3:DIM16 3:1:5:DIM16;SELECT ALL;SET DIM 30000");
    edit(&mut s, 0, "ON 1000");
    run(&mut s, 100, "ALIGN DIM 2 30000 42000;CLEAR ACTIVE");
    assert_eq!(frame(&s, 600), [30000, 33000, 36000]);
    s.engine
        .program_edit("DIRECT ALIGN DIM 2 30000 18000", 600)
        .unwrap();
    assert_eq!(frame(&s, 600), [30000; 3]);
    run(&mut s, 600, "SET DIM 50000");
    assert_eq!(frame(&s, 850), [35000; 3]);
    run(&mut s, 850, "SELECT 2;RESET DIM");
    assert_eq!(frame(&s, 1100), [40000, 0, 40000]);
    run(&mut s, 1100, "CLEAR");
    assert_eq!(frame(&s, 1100), [0; 3]);
    run(&mut s, 1100, "SELECT 3;SET DIM 10000");
    assert_eq!(frame(&s, 1600), [0, 0, 5000]);
}

#[test]
fn upper_layers_mask_without_becoming_the_source_a_second_time() {
    let mut s=show("PATCH 1 1 1 DIM16;SELECT 1;SET DIM 20000;STORE 1 0;CLEAR;GO 1;SELECT 1;REL DIM 2000;MASTER 32768");
    edit(&mut s, 0, "ON 1000");
    assert_eq!(frame(&s, 0), [11000]);
    s.engine
        .override_command("OVERRIDE 1 42 0 PARK DIM 60000", 42, 10)
        .unwrap();
    let parked = frame::<1>(&s, 10);
    run(&mut s, 100, "SET DIM 40000");
    assert_eq!(frame(&s, 450), parked);
    s.engine
        .override_command("OVERRIDE 2 42 1 UNPARK DIM", 42, 600)
        .unwrap();
    assert_eq!(frame(&s, 600), [16000]);
    assert_eq!(frame(&s, 1100), [21000]);
}

#[test]
fn changing_temporary_buttons_and_stopping_cues_do_not_retime_values_already_in_flight() {
    let mut s = show("PATCH 1 1 1 DIM16;SELECT 1");
    edit(&mut s, 0, "ON 1000");
    run(&mut s, 100, "SET DIM 60000;STOP ALL");
    assert_eq!(frame(&s, 600), [30000]);
    assert!(s
        .engine
        .time_master("TIMEVIEW 8 1", 42)
        .unwrap()
        .contains("prog=0 prog_ms=1000"));
    run(&mut s, 600, "SET DIM 50000");
    assert_eq!(frame(&s, 600), [50000]);
    edit(&mut s, 2, "ON 10000");
    run(&mut s, 1000, "SET DIM 10000");
    run(&mut s, 1400, "SET DIM 10000");
    assert_eq!(frame(&s, 6000), [30000]);
    assert_eq!(frame(&s, 11000), [10000]);
}

#[test]
fn signed_half_ties_and_maximum_timestamps_are_safe() {
    let mut s = show("PATCHSET 1:1:1:DIM16 2:1:3:DIM16;SELECT ALL;SET DIM 30000");
    edit(&mut s, 0, "ON 2");
    run(
        &mut s,
        u64::MAX - 1,
        "SELECT 1;ADJUST DIM -1;SELECT 2;ADJUST DIM 1",
    );
    assert_eq!(frame(&s, u64::MAX), [29999, 30001]);
    run(&mut s, u64::MAX, "SELECT ALL;ADJUST DIM 65535");
    assert_eq!(frame(&s, u64::MAX), [29999, 30001]);
}

#[test]
fn direct_input_never_consumes_a_pending_launch_even_on_a_rejected_value() {
    let mut s=show("PATCH 1 1 1 DIM16;SELECT 1;SET DIM 50000;STORE 2:1 500;LINK 2:1 MM 42;CLEAR;SELECT 1;GO 2:1");
    edit(&mut s, 0, "ON 1000");
    for line in [
        "DIRECT SET DIM 65536",
        "DIRECT GO 2:1",
        "DIRECT SET DIM 1 ; CLEAR",
        "DIRECT SET DIM  1",
        "DIRECT SET DIM 1\t",
        "DIRECT SET DIM 1 ",
        "DIRECT SET DIM 1\n",
    ] {
        assert!(s.engine.program_edit(line, 100).is_err(), "{line:?}");
    }
    assert!(s.execute("DIRECT SET DIM 1", 100).is_err());
    assert_eq!(frame(&s, 100), [10000]);
    s.engine.program_edit("DIRECT SET DIM 50", 200).unwrap();
    assert_eq!(s.engine.take_mapper_cue(), Some(42));
    assert_eq!(s.engine.take_launch(), Some((2, 1)));
    run(&mut s, 300, "SET DIM 150");
    assert_eq!(frame(&s, 800), [100]);
}

#[test]
fn routed_input_pickup_uses_the_untrimmed_winning_signal_once() {
    let mut s=show("PATCH 1 1 1 DIM16;SELECT 1;SET DIM 8000;STORE 1 0;CLEAR;GO 1;SELECT 1;ROUTE 1 DIM ARTNET 17 9 511 80 HOLD 350 FADE 550");
    let mut slots = [0u8; 512];
    slots[510..].copy_from_slice(&21000u16.to_be_bytes());
    assert_eq!(s.engine.receive_artnet(17, 9, 1, &slots, 100), 1);
    assert_eq!(frame(&s, 100), [21000]);
    edit(&mut s, 0, "ON 1000");
    run(&mut s, 100, "SET DIM 41000");
    assert_eq!(frame(&s, 100), [21000]);
    slots[510..].copy_from_slice(&56000u16.to_be_bytes());
    assert_eq!(s.engine.receive_artnet(17, 9, 2, &slots, 200), 1);
    assert_eq!(frame(&s, 600), [31000]);
    assert_eq!(frame(&s, 1100), [41000]);
}

#[test]
fn zero_and_full_individual_ranges_do_not_wrap_or_shorten_delays() {
    let mut s = show(
        "PATCH 1 1 1 DIM16;SELECT 1;SET DIM 1;PTIME FADE DIM 4294967295;PTIME DELAY DIM 4294967295",
    );
    edit(&mut s, 0, "ON 1");
    run(&mut s, 100, "SET DIM 65535");
    let d = u64::from(u32::MAX);
    assert_eq!(frame(&s, 100 + d), [1]);
    assert_eq!(frame(&s, 100 + d + d / 2), [32768]);
    assert_eq!(frame(&s, 100 + 2 * d), [65535]);
    s.engine
        .program_edit("DIRECT SET DIM 123", 100 + 2 * d)
        .unwrap();
    assert_eq!(frame(&s, 100 + 2 * d), [123]);
}
#[test]
fn a_relative_pattern_keeps_its_sign_and_phase_and_cuts_on_single_step() {
    let mut s =
        show("PATCH 1 1 1 DIM16;SELECT 1;SET DIM 30000;PATTERN 8 REL -20000:500:0 20000:500:0");
    edit(&mut s, 0, "ON 1000");
    run(&mut s, 0, "CYCLE DIM 8 0 0 FREE REL");
    assert_eq!(frame(&s, 250), [25000]);
    s.engine
        .program_clock("PROGCLOCK 1 42 0 LIVE STEP 2", 42, 250)
        .unwrap();
    assert_eq!(frame(&s, 250), [50000]);
    s.engine
        .program_clock("PROGCLOCK 2 42 1 LIVE STEP OFF", 42, 250)
        .unwrap();
    assert_eq!(frame(&s, 750), [45000]);
    assert_eq!(frame(&s, 1250), [10000]);
}

#[test]
fn a_super_mask_neither_seeds_a_fade_nor_erases_its_ordinary_underlay() {
    for (command, half, end) in [
        ("SET DIM 45000", 35000, 45000),
        ("ADJUST DIM 5000", 30000, 35000),
    ] {
        let mut s=show("PATCH 1 1 1 DIM16;SELECT 1;SET DIM 30000;ADJUST DIM -5000;STORE 1:1 0;SET DIM 60000;ADJUST DIM -2000;STORE 2:1 0;CLEAR;MODE 2 SUPER;GO 1:1;GO 2:1;SELECT 1");
        edit(&mut s, 0, "ON 1000");
        assert_eq!(frame(&s, 0), [58000]);
        run(&mut s, 100, command);
        assert_eq!(frame(&s, 599), [58000]);
        run(&mut s, 600, "STOP 2");
        assert_eq!(frame(&s, 600), [half], "{command}");
        assert_eq!(frame(&s, 1100), [end], "{command}");
    }
}
