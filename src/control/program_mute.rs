//! One direct programmer behind a gate. No port, clocks or files required.
use super::*;
use lanterne::engine::UniversalEdit;
use std::fmt::Write;

fn line(live: &mut Live, command: &str, at: u64) -> Reply {
    live.apply(Request::Line(command.to_owned()), at)
}

fn run(live: &mut Live, commands: &str, at: u64) {
    for cmd in commands.split(';') {
        line(live, cmd, at).unwrap_or_else(|e| panic!("{cmd} at {at}: {e}"));
    }
}

fn mute(live: &mut Live, state: &str, at: u64) {
    let revision = live.revision;
    let record = format!("PROGMUTE {state}");
    let cmd = format!("PROGEDIT {revision} {record}");
    assert_eq!(line(live, &cmd, at).unwrap(), record);
    assert_eq!(live.revision, revision + 1);
}

fn frame(live: &Live, at: u64, start: usize, levels: &[u8]) {
    let mut expected = [0; 512];
    expected[start - 1..start - 1 + levels.len()].copy_from_slice(levels);
    assert_eq!(live.engine.frames(at)[&1], expected, "t={at}");
}

fn dim(live: &Live, at: u64, word: u16) {
    frame(live, at, 1, &word.to_be_bytes());
}

#[test]
fn flat_par_masks_amber_and_uv_without_swapping_selection_or_losing_edits() {
    let mut live = Live::default();
    run(
        &mut live,
        "PATCH 1 1 10 R=1,G=2,B=3,W=4,A=5,UV=6;SELECT 1;SET A 10000;SET UV 10000",
        0,
    );
    frame(&live, 0, 14, &[39, 39]);
    mute(&mut live, "ON", 1);
    frame(&live, 1, 14, &[0, 0]);
    let page = line(&mut live, "SURFACE 6 1 0 1 1 0 EMITTERS CUES3", 1).unwrap();
    assert!(page.contains("emitters=1 muted=1 activity=2,0,0,"));
    assert!(page.contains("blind=0 selected=1 first=1"));
    let field = |n: &str| page.split_once(n).unwrap().1.split(' ').next().unwrap();
    assert_eq!(&field("programmer=")[24..], "CcQ---CcQ");
    assert_eq!(&field("F@1@10@CUSTOM@1@")[24..], "AAA---AAA");
    let old = line(&mut live, "SURFACE 7 1 0 1 1 0 RGBW", 1).unwrap();
    assert!(old.contains(" rgbw=1 activity=") && !old.contains("muted="));
    assert!(line(&mut live, "PROGEDIT 5 BLIND ON", 1).is_err());
    assert!(line(&mut live, "BLIND ON", 1).is_err());
    run(
        &mut live,
        "PROGEDIT 5 SET A 20000;PROGEDIT 6 SET UV 30000",
        2,
    );
    let memory = line(&mut live, "PROGRAMMER 0 2", 2).unwrap();
    assert!(memory.contains("ids=1 1@A@20000@-@- 1@UV@30000@-@-"));
    frame(&live, 2, 14, &[0, 0]);
    mute(&mut live, "OFF", 3);
    frame(&live, 3, 14, &[78, 117]);
    run(&mut live, "BLIND ON;SELECT 1;SET A 42", 4);
    assert!(line(&mut live, "PROGEDIT 11 PROGMUTE ON", 4).is_err());
    assert_eq!(live.revision, 11);
    frame(&live, 4, 14, &[78, 117]);
    run(&mut live, "BLIND OFF;SET DIM 32768", 5);
    frame(&live, 5, 14, &[39, 58]);
    mute(&mut live, "ON", 6);
    run(&mut live, "CLEAR", 7);
    mute(&mut live, "OFF", 7);
    frame(&live, 7, 14, &[0, 0]);
    run(&mut live, "BLIND ON", 8);
    assert!(line(&mut live, "PROGRAMMER 0 3", 8)
        .unwrap()
        .contains("1@A@42@-@-"));
}

#[test]
fn cues_continue_with_signed_changes_and_no_hidden_trim_or_owner() {
    let mut live = Live::default();
    run(
        &mut live,
        "PATCH 1 1 1 DIM16;SELECT 1;SET DIM 30000;ADJUST DIM -3000;STORE 1:1 0;\
         SET DIM 49000;ADJUST DIM 5000;STORE 1:2 1000;CLEAR;GO 1:1;\
         SELECT 1;SET DIM 12000;ADJUST DIM 2000;REL DIM -1000",
        0,
    );
    dim(&live, 0, 13000);
    mute(&mut live, "ON", 10);
    dim(&live, 10, 27000);
    run(&mut live, "NEXT 1", 100);
    dim(&live, 600, 40500);
    let trace = line(&mut live, "TRACE 1 DIM", 600).unwrap();
    assert!(trace.contains("owner=SEQ:1 value=40500"), "{trace}");
    assert!(trace.contains("adjust=1000 adjust_owner=SEQ:1"), "{trace}");
    assert!(trace.ends_with("trim=0"), "{trace}");
    assert!(line(&mut live, "PROGRAMMER 0 5", 600)
        .unwrap()
        .contains("1@DIM@12000@2000@-1000"));
    mute(&mut live, "OFF", 600);
    dim(&live, 600, 13000);
    mute(&mut live, "ON", 700);
    dim(&live, 1100, 54000);
    run(&mut live, "CLEAR;SELECT 1;ADJUST DIM 0", 1100);
    // Even an explicit programmer zero would otherwise replace the signed cue.
    dim(&live, 1100, 54000);
    mute(&mut live, "OFF", 1100);
    dim(&live, 1100, 49000);
}

#[test]
fn prog_time_retargets_the_hidden_ramp_and_does_not_restart_it_on_return() {
    let mut live = Live::default();
    run(
        &mut live,
        "PATCH 1 1 1 DIM16;SELECT 1;SET DIM 10000;ADJUST DIM 2000;\
         TIMEEDIT 1 4 0 1 PROG ON 1000;SET DIM 50000;ADJUST DIM 10000",
        0,
    );
    dim(&live, 250, 24000);
    mute(&mut live, "ON", 250);
    dim(&live, 250, 0);
    // At 500 ms the hidden correction is +6000. Ramp from there to -2000.
    run(&mut live, "ADJUST DIM -2000", 500);
    dim(&live, 749, 0);
    mute(&mut live, "OFF", 750);
    dim(&live, 750, 44000);
    dim(&live, 1000, 52000);
    dim(&live, 1500, 48000);
    mute(&mut live, "ON", 1600);
    run(&mut live, "SET DIM 62000;CLEAR", 1601);
    mute(&mut live, "OFF", 1602);
    dim(&live, 1602, 0);
    dim(&live, 3000, 0);
}

#[test]
fn input_and_park_remain_independent_of_the_direct_programmer() {
    let mut live = Live::default();
    run(
        &mut live,
        "PATCH 1 1 1 DIM16;SELECT 1;SET DIM 40000;ADJUST DIM -500;REL DIM 37;\
         ROUTE 1 DIM ARTNET 7 2 1 80 HOLD 5000 FADE 100",
        0,
    );
    assert_eq!(live.engine.receive_artnet(7, 2, 1, &[1, 2], 0), 1);
    dim(&live, 0, 39537);
    mute(&mut live, "ON", 1);
    dim(&live, 1, 0x0102);
    assert_eq!(live.engine.receive_artnet(7, 2, 2, &[0x23, 0x45], 3), 1);
    dim(&live, 3, 0x2345);
    let route = live.engine.route_mix("1", "DIM", 3).unwrap();
    assert!(
        route.contains("@LIVE@1@") && route.contains("owner=VIDEO:ARTNET:7 "),
        "{route}"
    );
    run(&mut live, "OVERRIDE 9 7 0 PARK DIM HOLD", 4);
    assert_eq!(live.engine.receive_artnet(7, 2, 3, &[3, 4], 5), 1);
    dim(&live, 5, 0x2345);
    mute(&mut live, "OFF", 5);
    dim(&live, 5, 0x2345);
    run(&mut live, "OVERRIDE 10 8 1 REMOVE 1 DIM", 6);
    dim(&live, 6, 39537);
    for (at, expected) in [(6, "@LIVE@0@"), (30, "@HOLD@0@")] {
        let route = live.engine.route_mix("1", "DIM", at).unwrap();
        assert!(route.contains(expected), "{route}");
    }
    mute(&mut live, "ON", 31);
    dim(&live, 31, 0x0304);
    dim(&live, 5055, 0x0182);
    dim(&live, 5105, 0);
    mute(&mut live, "OFF", 5105);
    dim(&live, 5105, 39537);
}

#[test]
fn super_fade_uses_the_unmasked_cue_without_consuming_the_launch_receipt() {
    let mut live = Live::default();
    run(
        &mut live,
        "PATCH 1 1 1 DIM16;SELECT 1;SET DIM 12000;STORE 1:1 0;SET DIM 44000;\
         STORE 2:1 1000;MODE 2 SUPER;LINK 2:1 MM 81;CLEAR;GO 1:1;SELECT 1;SET DIM 60000",
        0,
    );
    dim(&live, 0, 60000);
    mute(&mut live, "ON", 0);
    run(&mut live, "GO 2:1", 50);
    dim(&live, 50, 12000);
    dim(&live, 550, 28000);
    mute(&mut live, "OFF", 550);
    assert_eq!(live.engine.take_launch(), Some((2, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(81));
    assert_eq!(live.engine.take_launch(), None);
    dim(&live, 550, 28000);
    dim(&live, 1050, 44000);
    mute(&mut live, "ON", 1050);
    run(&mut live, "STOP 2 1000", 1050);
    dim(&live, 1550, 28000);
    dim(&live, 2050, 12000);
    mute(&mut live, "OFF", 2050);
    dim(&live, 2050, 60000);
}

#[test]
fn editor_records_only_the_guarded_inner_switch_and_keeps_preset_links() {
    test_editor::exercise(|desk, wire| {
        for cmd in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PRESET 7 DIM 42000",
            "PRESET 8 REL DIM -1900",
        ] {
            assert!(desk.line(cmd).unwrap().starts_with("OK "));
        }
        let before = desk.journal.encode();
        for cmd in [
            "PROGMUTE ON",
            "PROGEDIT 3 PROGMUTE ON",
            "PROGEDIT 04 PROGMUTE ON",
            "PROGEDIT 4 PROGMUTE",
            "PROGEDIT 4 PROGMUTE 1",
            "PROGEDIT 4 PROGMUTE ON ; CLEAR",
            "PROGEDIT 4 DIRECT PROGMUTE ON",
            "SURFEDIT 4 PROGMUTE ON",
            "MIXEDIT 4 PROGMUTE ON",
            "BATCH PROGMUTE ON",
            "MACRO 1 PROGMUTE ON",
            "MACRO 1 PROGEDIT 4 PROGMUTE ON",
        ] {
            assert!(desk.line(cmd).unwrap().starts_with("ERR "), "{cmd}");
            assert_eq!(desk.revision, 4, "{cmd}");
            assert_eq!(desk.journal.encode(), before);
        }
        assert_eq!(
            desk.line("PROGEDIT 4 PROGMUTE ON").unwrap(),
            "OK PROGMUTE ON"
        );
        for cmd in ["PROGEDIT 5 USE 7", "PROGEDIT 6 USE 8", "STORE 1 0"] {
            assert!(desk.line(cmd).unwrap().starts_with("OK "));
        }
        assert!(desk
            .line("DETAILS 1")
            .unwrap()
            .contains("1@DIM@P7:0@P8:0@-"));
        let image = desk.journal.encode();
        assert!(image.contains("\nPROGMUTE ON\nUSE 7\nUSE 8\nSTORE 1 0\n"));
        assert!(!image.contains("PROGEDIT"));
        let mut replay = Session::decode(&image).unwrap();
        assert_eq!(replay.encode(), image);
        assert!(replay.execute("PROGMUTE OFF", 0).is_err());
        assert_eq!(replay.encode(), image);
        assert_eq!(replay.engine.frames(0)[&1], [0; 512]);
        replay.execute("GO 1", 0).unwrap();
        assert_eq!(&replay.engine.frames(0)[&1][..2], &40100u16.to_be_bytes());
        desk.disconnect();
        assert!(desk
            .line("SURFACE 1 1 0 1 1 0 EMITTERS")
            .unwrap()
            .contains("muted=1 "));
        assert_eq!(
            desk.line("PROGEDIT 8 PROGMUTE OFF").unwrap(),
            "OK PROGMUTE OFF"
        );
        assert!(desk.line("TRACE 1 DIM").unwrap().contains(" value=40100 "));
        for (cmd, value) in [("UNDO", 0), ("REDO", 40100)] {
            assert!(desk.line(cmd).unwrap().starts_with("OK "));
            let trace = desk.line("TRACE 1 DIM").unwrap();
            assert!(
                trace.contains(&format!(" value={value} ")),
                "{cmd} / {trace}"
            );
        }
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn mute_keeps_effect_origins_across_undo_and_resume() {
    let mut session = Session::default();
    for cmd in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "PATTERN 1 20000:0:500 40000:0:500",
        "PATTERN 2 REL -10000:0:500 10000:0:500",
        "CYCLE DIM 1 0 0 FREE",
        "CYCLE DIM 2 0 0 FREE REL",
    ] {
        session.execute(cmd, 100).unwrap();
    }
    let set = |s: &mut Session, cmd: &str, at| {
        let record = s.engine.program_edit(cmd, at).unwrap();
        s.journal.record(record);
    };
    let word = |s: &Session, t| {
        let frame = s.engine.frames(t)[&1];
        u16::from_be_bytes([frame[0], frame[1]])
    };
    assert_eq!(word(&session, 225), 20000);
    set(&mut session, "PROGMUTE ON", 225);
    assert_eq!(word(&session, 350), 0);
    session.execute("UNDO", 350).unwrap();
    assert_eq!(word(&session, 350), 30000);
    session.execute("REDO", 450).unwrap();
    assert_eq!(word(&session, 450), 0);
    set(&mut session, "PROGMUTE OFF", 600);
    assert_eq!(word(&session, 600), 50000);
    assert_eq!(word(&session, 1100), 10000);
}

#[test]
fn staged_universal_recall_is_bound_to_the_same_programmer_state() {
    let mut rig = String::from("PATCHSET");
    for i in 0..513 {
        write!(
            rig,
            " {}:{}:{}:PIXEL",
            i + 1,
            1 + i / 170,
            1 + 3 * (i % 170)
        )
        .unwrap();
    }
    let mut s = Session::default();
    for cmd in [&rig, "SELECT 1 THRU 513", "COLORPRESET 1 STORE 65535 0 0"] {
        s.execute(cmd, 0).unwrap();
    }
    let edit = UniversalEdit::parse("COLORPRESET 1 APPLY").unwrap();
    let stage = |s: &Session| {
        Session::decode(&s.encode())
            .unwrap()
            .engine
            .prepare_color_for(edit, true)
            .unwrap()
    };
    let mut stale = stage(&s);
    let on = s.engine.program_edit("PROGMUTE ON", 10).unwrap();
    s.journal.record(on);
    s.engine
        .time_master("TIMEEDIT 1 4 0 1 PROG ON 1000", 4)
        .unwrap();
    assert!(s
        .engine
        .install_universal_at(edit, Some(&mut stale), 20)
        .is_err());
    let mut current = stage(&s);
    s.engine
        .install_universal_at(edit, Some(&mut current), 20)
        .unwrap();
    assert!(s
        .engine
        .frames(520)
        .values()
        .all(|slots| *slots == [0; 512]));
    s.engine.program_edit("PROGMUTE OFF", 520).unwrap();
    for (at, red) in [(520, 128), (1020, 255)] {
        let frames = s.engine.frames(at);
        assert_eq!(&frames[&1][..3], &[red, 0, 0]);
        assert_eq!(&frames[&4][6..9], &[red, 0, 0]);
    }
}

#[test]
fn cannot_mix_the_two_blind_models_or_change_a_saturated_revision() {
    let mut live = Live::default();
    run(&mut live, "PATCH 1 1 1 DIM16;SELECT 1;SET DIM 12345", 0);
    live.revision = u64::MAX;
    let cmd = format!("PROGEDIT {} PROGMUTE ON", live.revision);
    assert!(line(&mut live, &cmd, 0).is_err());
    dim(&live, 0, 12345);
    for body in [
        "BLIND ON\nPROGMUTE ON",
        "PROGMUTE ON\nBLIND ON",
        "PROGMUTE  ON\nCLEAR",
        "PROGMUTE ON\nPROGEDIT 1 PROGMUTE OFF",
    ] {
        assert!(Session::decode(&format!("LANTERNE 1\n{body}\nEND 2\n")).is_err());
    }
}
