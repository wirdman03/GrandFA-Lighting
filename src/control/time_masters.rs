//! Only local editor requests, synthetic cues and in-memory DMX.
use super::*;

fn line(live: &mut Live, text: &str, now: u64) -> Reply {
    live.apply(Request::Line(text.to_owned()), now)
}

fn word(live: &Live, now: u64) -> u16 {
    let frame = live.engine.frames(now)[&1];
    u16::from_be_bytes([frame[0], frame[1]])
}

#[test]
fn execution_time_is_opt_in_and_never_retimes_a_running_launch() {
    let mut live = Live::default();
    for cmd in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "SET DIM 60000",
        "STORE 1 1500 75",
        "CLEAR",
        "GO 1",
    ] {
        line(&mut live, cmd, 0).unwrap();
    }
    assert_eq!(word(&live, 575), 20000);
    assert_eq!(line(&mut live,"TIMEVIEW 1 1",575).unwrap(),
        "TIMEVIEW #1 revision=5 generation=0 seq=1 exists=1 use=1 exec=0 exec_ms=0 prog=0 prog_ms=0 blind=0");
    line(&mut live, "TIMEEDIT 2 5 0 1 EXEC ON 500", 575).unwrap();
    assert_eq!(word(&live, 825), 30000);
    line(&mut live, "STOP 1", 900).unwrap();
    line(&mut live, "GO 1", 1000).unwrap();
    assert_eq!(word(&live, 1074), 0);
    assert_eq!(word(&live, 1325), 30000);
    assert_eq!(word(&live, 1575), 60000);
    assert_eq!(live.revision, 5);
}

fn fixture() -> Live {
    let mut live = Live::default();
    for cmd in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "SET DIM 60000",
        "STORE 2:1 1500",
        "LINK 2:1 MM 81",
        "CLEAR",
    ] {
        line(&mut live, cmd, 0).unwrap();
    }
    live
}
fn prepare(live: &mut Live) -> String {
    let state = line(live, "LOADCUE VIEW 17 2 CUES3", 0).unwrap();
    let guard = state
        .split_once(" guard=")
        .unwrap()
        .1
        .split(' ')
        .next()
        .unwrap();
    let check = format!("{} 2:1 {guard}", live.revision);
    line(live, &format!("LOADCUE PREP 18 {check}"), 0).unwrap();
    format!("LOADCUE FIRE 19 {check}")
}
#[test]
fn a_pending_cue_is_fenced_only_after_an_accepted_master_edit_not_a_read_or_rejection() {
    let mut live = fixture();
    let old = prepare(&mut live);
    line(&mut live, "TIMEEDIT 3 6 0 2 EXEC ON 400", 0).unwrap();
    line(&mut live, "TIMEEDIT 4 6 1 2 EXEC OFF 0", 0).unwrap();
    line(&mut live, &old, 0).unwrap_err();
    let old = prepare(&mut live);
    line(&mut live, "TIMEEDIT 5 6 2 2 USE OFF", 0).unwrap();
    line(&mut live, &old, 0).unwrap_err();
    assert_eq!(live.engine.take_launch(), None);
    assert_eq!(live.engine.take_mapper_cue(), None);
    line(&mut live, "TIMEEDIT 6 6 3 2 USE ON", 0).unwrap();
    line(&mut live, "TIMEEDIT 7 6 4 2 EXEC ON 500", 0).unwrap();
    let fire = prepare(&mut live);
    line(&mut live, "TIMEVIEW 8 2", 0).unwrap();
    line(&mut live, "TIMEEDIT 9 6 5 2 EXEC OFF 10001", 0).unwrap_err();
    line(&mut live, &fire, 100).unwrap();
    assert_eq!(word(&live, 350), 30000);
    line(&mut live, "TIMEVIEW 10 2", 200).unwrap();
    line(&mut live, "TIMEEDIT 11 6 5 2 USE OFF", 200).unwrap();
    assert_eq!(live.engine.take_launch(), Some((2, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(81));
    assert_eq!(live.revision, 6);
}
#[test]
fn release_and_actual_show_replacement_cannot_resurrect_a_stale_master_command() {
    let mut live = fixture();
    line(&mut live, "TIMEEDIT 12 6 0 2 EXEC ON 700", 0).unwrap();
    line(&mut live, "TIMEEDIT 13 6 1 2 USE OFF", 0).unwrap();
    line(&mut live, "RELEASE", 0).unwrap();
    line(&mut live, "TIMEEDIT 12 6 2 2 EXEC OFF 0", 0).unwrap_err();
    assert_eq!(line(&mut live,"TIMEVIEW 14 2",0).unwrap(),"TIMEVIEW #14 revision=6 generation=3 seq=2 exists=1 use=0 exec=1 exec_ms=700 prog=0 prog_ms=0 blind=0");
    for (rev, keep) in [(6, true), (7, false)] {
        let (tx, rx) = mpsc::sync_channel(1);
        live.apply(
            Request::Replace {
                revision: rev,
                next: fixture().engine,
                keep,
                retire: tx,
            },
            0,
        )
        .unwrap();
        drop(rx.try_recv().unwrap());
        let status = line(&mut live, "TIMEVIEW 15 2", 0).unwrap();
        if keep {
            assert!(
                status.contains("revision=7 generation=3 seq=2 exists=1 use=0 exec=1 exec_ms=700")
            );
        } else {
            assert!(
                status.contains("revision=8 generation=0 seq=2 exists=1 use=1 exec=0 exec_ms=0")
            );
        }
        line(&mut live, &format!("TIMEEDIT 16 {rev} 0 2 EXEC ON 500"), 0).unwrap_err();
    }
}

#[test]
fn local_desk_accepts_the_two_readers_without_creating_history_or_autosave() {
    test_editor::exercise(|desk, wire| {
        for cmd in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "SET DIM 60000",
            "STORE 2:1 1500",
            "CLEAR",
        ] {
            assert!(desk.line(cmd).unwrap().starts_with("OK "));
        }
        let before = desk.journal.encode();
        for tag in [1, 2] {
            assert_eq!(desk.line(&format!("TIMEVIEW {tag} 2")).unwrap(),format!("OK TIMEVIEW #{tag} revision=5 generation=0 seq=2 exists=1 use=1 exec=0 exec_ms=0 prog=0 prog_ms=0 blind=0"));
        }
        assert_eq!(desk.line("TIMEEDIT 3 5 0 2 EXEC ON 750").unwrap(),"OK TIMEEDIT #3 revision=5 generation=1 seq=2 exists=1 use=1 exec=1 exec_ms=750 prog=0 prog_ms=0 blind=0");
        assert!(desk
            .line("TIMEEDIT 4 5 0 2 USE OFF")
            .unwrap()
            .starts_with("ERR TIMEEDIT #4 "));
        for bad in [
            "PROGEDIT 5 TIMEEDIT 5 5 1 2 EXEC OFF 0",
            "SURFEDIT 5 TIMEEDIT 5 5 1 2 USE OFF",
            "BATCH TIMEEDIT 5 5 1 2 USE OFF",
            "MACRO 1 TIMEEDIT 5 5 1 2 USE OFF",
        ] {
            assert!(desk.line(bad).unwrap().starts_with("ERR "), "{bad}");
        }
        assert_eq!(desk.revision, 5);
        assert_eq!(desk.journal.encode(), before);
        desk.disconnect();
        assert_eq!(desk.line("TIMEVIEW 6 2").unwrap(),"OK TIMEVIEW #6 revision=5 generation=2 seq=2 exists=1 use=1 exec=1 exec_ms=750 prog=0 prog_ms=0 blind=0");
        assert!(desk.line("STOP  ALL").unwrap().starts_with("OK STOP ALL"));
        assert_eq!(desk.line("TIMEVIEW 7 2").unwrap(),"OK TIMEVIEW #7 revision=5 generation=3 seq=2 exists=1 use=1 exec=0 exec_ms=750 prog=0 prog_ms=0 blind=0");
        assert_eq!(desk.journal.encode(), before);
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn program_time_cannot_invalidate_a_prepared_execution_and_needs_its_own_guard() {
    let mut live = fixture();
    let fire = prepare(&mut live);
    for suffix in [
        "1 06 0 2 PROG ON 500",
        "2 6 0 2 PROG ON +500",
        "3 6 0 2 PROG ON 00500",
        "4 6 0 2 PROG ON 10001",
        "5 6 0 2 PROG TOGGLE 500",
        "6 6 0 2 PROG ON 500 extra",
        "7 6 0 2 PROG ON",
        "8 6 0 2 PROG ON 500 ; GO 2:1",
    ] {
        line(&mut live, &format!("TIMEEDIT {suffix}"), 0).unwrap_err();
    }
    line(&mut live, "TIMEEDIT 1 6 0 2 PROG ON 500", 0).unwrap();
    line(&mut live, "TIMEEDIT 2 6 1 2 PROG OFF 0", 0).unwrap();
    line(&mut live, "TIMEEDIT 3 6 2 2 PROG ON 500", 0).unwrap();
    line(&mut live, "TIMEEDIT 4 6 1 2 PROG OFF 0", 0).unwrap_err();
    line(&mut live, "TIMEEDIT 5 6 1 2 EXEC ON 1", 0).unwrap_err();
    assert_eq!(line(&mut live,"TIMEVIEW 6 2",0).unwrap(),
        "TIMEVIEW #6 revision=6 generation=3 seq=2 exists=1 use=1 exec=0 exec_ms=0 prog=1 prog_ms=500 blind=0");
    line(&mut live, &fire, 100).unwrap();
    assert_eq!(word(&live, 600), 20000);
    assert_eq!(live.engine.take_launch(), Some((2, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(81));
}

#[test]
fn stale_wheel_cannot_interfere_with_a_programmer_fade() {
    let mut live = Live::default();
    for command in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "SET DIM 10000",
        "TIMEEDIT 1 3 0 1 PROG ON 500",
    ] {
        line(&mut live, command, 0).unwrap();
    }
    line(&mut live, "PROGEDIT 3 SET DIM 60000", 100).unwrap();
    for cmd in [
        "PROGEDIT 3 DIRECT SET DIM 1",
        "PROGEDIT 04 DIRECT SET DIM 1",
        "PROGEDIT 4 DIRECT SET DIM CHANGES",
        "PROGEDIT 4 DIRECT SET DIM BY -65536",
        "PROGEDIT 4 DIRECT SET DIM 1 ; GO 1",
        "PROGEDIT 4 DIRECT PRESET 1 DIM 0",
        "PROGEDIT 4 DIRECT CLEAR",
        "PROGEDIT 4 DIRECT BLIND ON",
        "PROGEDIT 4 DIRECT DIRECT SET DIM 1",
        "PROGEDIT 4 DIRECT GO 1",
        "SURFEDIT 4 DIRECT SET DIM 18000",
        "DIRECT SET DIM 0",
    ] {
        line(&mut live, cmd, 200).unwrap_err();
        assert_eq!(live.revision, 4, "{cmd}");
        assert_eq!(word(&live, 200), 20000, "{cmd}");
    }
    assert_eq!(
        line(&mut live, "PROGEDIT 4 DIRECT SET DIM BY -500", 350).unwrap(),
        "SET DIM BY -500"
    );
    assert_eq!(word(&live, 350), 59500);
    assert_eq!(live.revision, 5);
    line(&mut live, "TIMEEDIT 2 4 1 1 PROG OFF 0", 350).unwrap_err();
    line(&mut live, "PROGEDIT 5 SET DIM 9500", 400).unwrap();
    assert_eq!(word(&live, 650), 34500);
    live.revision = u64::MAX;
    line(
        &mut live,
        "PROGEDIT 18446744073709551615 DIRECT SET DIM 1",
        650,
    )
    .unwrap_err();
    assert_eq!(word(&live, 650), 34500);
}

#[test]
fn direct_is_local_and_the_ordinary_value_replays_once_without_temporal_state() {
    test_editor::exercise(|desk, wire| {
        for command in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "SET DIM 10000",
            "TIMEEDIT 1 3 0 1 PROG ON 750",
        ] {
            assert!(desk.line(command).unwrap().starts_with("OK "));
        }
        let before = desk.journal.encode();
        for cmd in [
            "BATCH DIRECT SET DIM 0",
            "MACRO 2 DIRECT SET DIM 0",
            "PROGEDIT 3 DIRECT USE 1",
            "PROGEDIT 3 DIRECT SET DIM BY 100 ; SET DIM 65535",
        ] {
            assert!(desk.line(cmd).unwrap().starts_with("ERR "), "{cmd}");
        }
        assert_eq!(desk.journal.encode(), before);
        assert_eq!(
            desk.line("PROGEDIT 3 DIRECT SET DIM BY 400").unwrap(),
            "OK SET DIM BY 400"
        );
        assert_eq!(desk.revision, 4);
        let history = desk.journal.encode();
        assert!(!history.contains("DIRECT"));
        assert!(!history.contains("TIMEEDIT"));
        assert_eq!(history.matches("SET DIM BY 400").count(), 1);
        let mut cold = Session::decode(&history).unwrap();
        assert_eq!(cold.engine.frames(0)[&1][..2], 10400u16.to_be_bytes());
        assert!(cold
            .engine
            .time_master("TIMEVIEW 1 1", 4)
            .unwrap()
            .contains("prog=0 prog_ms=0"));
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn large_rgb_recall_samples_at_publication_without_touching_other_fades() {
    use lanterne::engine::UniversalEdit;
    use std::fmt::Write;
    let mut s = Session::default();
    let mut patch = "PATCHSET 514:5:1:DIM16".to_owned();
    for i in 0..513 {
        write!(
            patch,
            " {}:{}:{}:PIXEL",
            i + 1,
            1 + i / 170,
            1 + 3 * (i % 170)
        )
        .unwrap();
    }
    for cmd in [
        &patch[..],
        "SELECT 1 THRU 513",
        "SET DIM 65535",
        "SET R 0",
        "COLORPRESET 10 STORE 51400 30840 10280",
        "SELECT 514",
        "SET DIM 1000",
    ] {
        s.execute(cmd, 0).unwrap();
    }
    let mut active = Session::decode(&s.encode()).unwrap();
    active
        .engine
        .time_master("TIMEEDIT 1 7 0 1 PROG ON 1000", 7)
        .unwrap();
    for cmd in ["SET DIM 11000", "SELECT 1 THRU 513", "SET R 20560"] {
        s.execute(cmd, 0).unwrap();
        active.execute(cmd, 100).unwrap();
    }
    let mut live = Live {
        engine: Box::new(active.engine),
        revision: 10,
        ..Live::default()
    };
    let rgb = UniversalEdit::parse("COLORPRESET 10 APPLY").unwrap();
    assert_eq!(
        live.publish_universal_at(10, rgb, None, 200).unwrap(),
        "STAGE RGB TIME"
    );
    // A cold proposal prepared without space, or under an obsolete revision,
    // must not replace a single value or envelope.
    for (rev, timed) in [(10, false), (9, true), (10, true)] {
        let staged = Session::decode(&s.encode())
            .unwrap()
            .engine
            .prepare_color_for(rgb, timed)
            .unwrap();
        let (tx, rx) = mpsc::sync_channel(1);
        let reply = live.publish_universal_at(rev, rgb, Some((Box::new(staged), tx)), 600);
        assert!(rx.try_recv().is_ok());
        let ok = timed && rev == 10;
        assert_eq!(reply.is_ok(), ok);
        assert_eq!(live.revision, if ok { 11 } else { 10 });
        let frame = live.engine.frames(600);
        assert_eq!(frame[&1][..3], [40, 0, 0]);
        assert_eq!(frame[&4][6..9], [40, 0, 0]);
        assert_eq!(frame[&5][..2], 6000u16.to_be_bytes());
    }
    let half = live.engine.frames(1100);
    assert_eq!(half[&1][..3], [120, 60, 20]);
    assert_eq!(half[&4][6..9], [120, 60, 20]);
    assert_eq!(half[&5][..2], 11000u16.to_be_bytes());
    assert_eq!(live.engine.frames(1600)[&4][6..9], [200, 120, 40]);
}

#[test]
fn cells_fade_and_reject_the_whole_stale_gesture() {
    let mut live = Live::default();
    for cmd in [
        "PATCH 1 1 1 DIM16",
        "PATCH 2 1 3 PAN=2+1",
        "SELECT 2 1",
        "TIMEEDIT 1 3 0 1 PROG ON 500",
    ] {
        line(&mut live, cmd, 0).unwrap();
    }
    let edit = "SETCELLS 1 DIM 60000 2 PAN 40000";
    for bad in [
        "PROGEDIT 2 SETCELLS 1 DIM 60000 2 PAN 40000",
        "PROGEDIT 03 SETCELLS 1 DIM 60000 2 PAN 40000",
        "PROGEDIT 3 SETCELLS 1 DIM 60000 2 DIM 40000",
        "GRIDEDIT 3 SETCELLS 1 DIM 60000 2 PAN 40000",
        "PROGEDIT 3 SETCELLS 1 DIM 60000 2 PAN 40000 ; CLEAR",
    ] {
        line(&mut live, bad, 99).unwrap_err();
        assert_eq!(live.revision, 3);
    }
    assert_eq!(
        line(&mut live, &format!("PROGEDIT 3 {edit}"), 100).unwrap(),
        edit
    );
    assert_eq!(live.revision, 4);
    line(&mut live, "PROGEDIT 3 DIRECT SETCELLS 1 DIM 0 2 PAN 0", 300).unwrap_err();
    for (ms, dim, pan) in [(100, 0, 0), (350, 30000, 20000), (600, 60000, 40000)] {
        let frame = live.engine.frames(ms)[&1];
        assert_eq!(word(&live, ms), dim);
        assert_eq!(u16::from_be_bytes([frame[3], frame[2]]), pan);
    }
    let wheel = "SETCELLS 2 PAN 50000 1 DIM 1";
    assert_eq!(
        line(&mut live, &format!("PROGEDIT 4 DIRECT {wheel}"), 601).unwrap(),
        wheel
    );
    assert_eq!(word(&live, 601), 1);
    assert_eq!(live.revision, 5);
    line(&mut live, "PROGEDIT 5 SETCELLS 1 DIM 50001 2 PAN 0", 700).unwrap();
    assert_eq!(word(&live, 950), 25001);
}
