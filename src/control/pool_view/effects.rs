//! Full desk protocol, detached journals, private channels and fake time.
use crate::control::test_editor;
use lanterne::session::Session;

const RGB: &str =
    "FX1 LOOP RGB 0 FWD 0 N 2000 0:1000:SINE:65535,0,0 0:1000:SINE:0,0,65535 ~5275626973";
const DIM: &str = "FX1 LOOP DIM 0 FWD 0 N 1000 500:0:LIN:5000 500:0:LIN:13000";
const RDIM: &str = "FX1 LOOP RDIM 0 FWD 0 N 1000 500:0:LIN:-3000 500:0:LIN:14000";

#[test]
fn effect_protocol_honors_reserved_records_strict_tags_and_choice_of_rank() {
    test_editor::exercise(|desk, wire| {
        let patch =
            "PATCHSET 3:1:10:R=1,G=2,B=3,W=4,A=5,UV=6 1:1:20:R=1,G=2,B=3,W=4,A=5,UV=6 2:1:40:DIM";
        assert!(desk.line(patch).unwrap().starts_with("OK "));
        let store = format!("POOLSTORE 21 1 E 4 {RGB}");
        let before = desk.journal.encode();
        for bad in [
            store.replace("21 1", "21 0"),
            store.replace("21 1", "21 01"),
            store.replace("E 4", "E 04"),
            store.replace("E 4", "E 0"),
            store.replace("E 4", "E 65536"),
            store.replace("FWD", "fwd"),
            store.replace("FX1", "FX2"),
            store.replace("FWD", "FWD "),
            format!("{store} "),
            format!("{store}\nCLEAR"),
            format!("{store} ; GO 1"),
            format!(" {store}"),
        ] {
            let answer = desk.line(&bad).unwrap();
            assert!(answer.starts_with("ERR POOLSTORE #21 "), "{bad}: {answer}");
        }
        for tag in ["0", "01", "+1", "18446744073709551616"] {
            let bad = store.replace("21 1", &format!("{tag} 1"));
            assert!(desk.line(&bad).unwrap().starts_with("ERR POOLSTORE #0 "));
        }
        for record in [
            format!("POOLEFFECT 4 {RGB}"),
            "POOLEFFRUN 4 65535,65534,65533".into(),
        ] {
            for prefix in ["", "PROGEDIT 1 ", "SURFEDIT 1 ", "BATCH ", "MACRO 1 "] {
                let command = format!("{prefix}{record}");
                assert!(
                    desk.line(&command).unwrap().starts_with("ERR "),
                    "{command}"
                );
            }
        }
        assert_eq!(desk.journal.encode(), before);
        assert_eq!(desk.line(&store).unwrap(), "OK POOLSTORE #21 E4 revision=2");
        assert_eq!(desk.line("POOLVIEW 22 3 3 EFFECTS").unwrap(),
            "OK POOLVIEW #22 first=3 count=3 selected=0 E@4@LOOP:RGB:0:FWD:0:N:2000:2@0~5275626973 revision=2");
        for suffix in ["", " NAMES", " MODES"] {
            assert_eq!(
                desk.line(&format!("POOLVIEW 22 3 3{suffix}")).unwrap(),
                "OK POOLVIEW #22 first=3 count=3 selected=0 revision=2"
            );
        }
        for bad in [
            "POOLVIEW 22 3 3 EFFECTS MODES",
            "POOLVIEW 22 3 3 effects",
            "POOLVIEW 22 3 49 EFFECTS",
            "POOLVIEW 22 65535 2 EFFECTS",
            "POOLVIEW 22 3 3 EFFECTS ",
            "POOLVIEW 22 3 3  EFFECTS",
        ] {
            assert!(
                desk.line(bad).unwrap().starts_with("ERR POOLVIEW #22 "),
                "{bad}"
            );
        }
        assert!(desk
            .line(&store.replace("21 1", "21 2"))
            .unwrap()
            .contains("déjà"));
        assert!(desk
            .line("POOLTOUCH 23 2 E 4 AT")
            .unwrap()
            .starts_with("ERR POOLTOUCH #23 "));
        assert!(desk.line("SELECT 3 2 1").unwrap().starts_with("OK "));
        let mixed = desk.journal.encode();
        assert!(desk
            .line("POOLTOUCH 23 3 E 4 AT")
            .unwrap()
            .contains("projecteur 2"));
        assert_eq!(desk.journal.encode(), mixed);
        assert_eq!(desk.revision, 3);
        assert!(desk.line("SELECT 3 1").unwrap().starts_with("OK "));
        let selected = desk.journal.encode();
        for bad in [
            "POOLTOUCH 23 3 E 4 AT",
            "POOLTOUCH 23 4 E 5 AT",
            "POOLTOUCH 23 4 E 4",
            "POOLTOUCH 23 4 E 4 EXTRACT",
            "POOLTOUCH 23 4 E 4 at",
            "POOLTOUCH 23 4 E 4 AT ",
            "POOLTOUCH 23 4 E 4 AT\nGO 1",
            "POOLTOUCH 23 4 E 4 AT AT",
        ] {
            assert!(
                desk.line(bad).unwrap().starts_with("ERR POOLTOUCH #23 "),
                "{bad}"
            );
        }
        assert_eq!(desk.journal.encode(), selected);
        assert_eq!(
            desk.line("POOLTOUCH 23 4 E 4 AT").unwrap(),
            "OK POOLTOUCH #23 APPLY revision=5"
        );
        let after = desk.journal.encode();
        assert!(after.ends_with("SELECT 3 1\nPOOLEFFRUN 4 65535,65534,65533\nEND 5\n"));
        assert!(after.contains(&format!("POOLEFFECT 4 {RGB}\n")));
        assert_eq!(
            desk.journal.steps(false, 0).unwrap()[0],
            ("POOLEFFRUN", "4")
        );
        assert_eq!(
            desk.journal.steps(false, 0).unwrap()[3],
            ("POOLEFFECT", "4")
        );
        assert!(desk.line("UNDO").unwrap().starts_with("OK "));
        assert_eq!(desk.journal.encode(), selected);
        assert_eq!(desk.journal.counts(), (4, 1));
        assert!(desk.line("REDO").unwrap().starts_with("OK "));
        assert_eq!(desk.journal.encode(), after);
        assert_eq!(desk.revision, 7);
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn timed_recall_is_live_only_even_after_undo_redo_and_reopen() {
    test_editor::exercise(|desk, wire| {
        for line in ["PATCH 3 1 10 DIM16", "SELECT 3", "SET DIM 257"] {
            assert!(desk.line(line).unwrap().starts_with("OK "));
        }
        let store = format!("POOLSTORE 21 3 E 4 {}", DIM.replace("LOOP", "ONE"));
        assert!(desk.line(&store).unwrap().starts_with("OK POOLSTORE #21"));
        let before = desk.journal.encode();
        let lens = desk.journal.counts();
        for rev in [4, 5] {
            assert_eq!(
                desk.line(&format!("POOLTOUCH 23 {rev} E 4 AT")).unwrap(),
                format!("OK POOLTOUCH #23 APPLY revision={}", rev + 1)
            );
            assert_eq!(desk.journal.encode(), before);
            assert_eq!(desk.journal.counts(), lens);
            assert!(desk
                .line(&format!("POOLTOUCH 23 {rev} E 4 AT"))
                .unwrap()
                .starts_with("ERR POOLTOUCH #23"));
        }
        let mut loaded = Session::decode(&before).unwrap();
        for t in [0u64, 500, 999, 1000, 65535] {
            assert_eq!(&loaded.engine.frames(t)[&1][9..11], &[1, 1]);
        }
        assert!(loaded.journal.stage_effect_run(4).is_err());
        assert!(loaded.execute("POOLMOMENT 4", 0).is_err());
        assert!(desk.line("UNDO").unwrap().starts_with("OK "));
        assert!(!desk.journal.encode().contains("POOLEFFECT"));
        assert!(desk.line("REDO").unwrap().starts_with("OK "));
        assert_eq!(desk.journal.encode(), before);
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn stale_moment_cannot_start_or_replace_a_running_effect() {
    use crate::control::{Live, Request};
    let s = show("PATCH 3 1 10 DIM16;SELECT 3;SET DIM 257");
    let s = s
        .journal
        .stage_pool_effect(4, &DIM.replace("LOOP", "ONE"))
        .unwrap();
    let mut live = Live {
        engine: Box::new(s.engine),
        revision: 5,
        ..Live::default()
    };
    let trigger = |live: &mut Live, revision, now| {
        let next = live.engine.prepare_moment(4).unwrap().unwrap();
        let (retire, old) = std::sync::mpsc::sync_channel(1);
        let ok = live
            .apply(
                Request::Moment {
                    revision,
                    next,
                    retire,
                },
                now,
            )
            .is_ok();
        (ok, old.try_recv().is_ok())
    };
    let dim =
        |live: &Live, t| u16::from_be_bytes(live.engine.frames(t)[&1][9..11].try_into().unwrap());
    assert_eq!(trigger(&mut live, 4, 999), (false, true));
    assert_eq!(dim(&live, 999), 257);
    assert_eq!(trigger(&mut live, 5, 1000), (true, false));
    assert_eq!(dim(&live, 1000), 5000);
    assert_eq!(trigger(&mut live, 5, 1499), (false, true));
    assert_eq!(dim(&live, 1500), 13000);
    assert_eq!(trigger(&mut live, 6, 1501), (true, true));
    assert_eq!(dim(&live, 1501), 5000);
    assert_eq!(dim(&live, 2501), 257);
    assert_eq!(live.revision, 7);
}

#[test]
fn effect_menu_edits_preserve_names_selection_and_existing_cues_through_replay() {
    test_editor::exercise(|desk, wire| {
        for cmd in ["PATCH 1 1 1 DIM16", "SELECT 1", "PRESET 4 DIM 8000"] {
            assert!(desk.line(cmd).unwrap().starts_with("OK "));
        }
        let store = format!("POOLSTORE 1 3 E 4 {DIM} ~537564");
        assert!(desk.line(&store).unwrap().starts_with("OK POOLSTORE"));
        assert_eq!(
            desk.line("POOLTOUCH 2 4 E 4 AT").unwrap(),
            "OK POOLTOUCH #2 APPLY revision=5"
        );
        assert!(desk.line("STORE 1:1 0").unwrap().starts_with("OK "));
        assert!(desk
            .line("PARTEDIT 6 LABEL EFFECT 4 C38974C3A9")
            .unwrap()
            .starts_with("OK LABEL"));
        let before = desk.journal.encode();
        for bad in [
            "POOLCHANGE 3 6 E 4 COPY 8",
            "POOLCHANGE 3 7 E 8 DELETE",
            "POOLCHANGE 3 7 E 4 COPY 4",
            "POOLCHANGE 3 7 E 4 MOVE 1 2",
            "PARTEDIT 7 LABEL EFFECT 44 41",
        ] {
            assert!(desk.line(bad).unwrap().starts_with("ERR "), "{bad}");
            assert_eq!(desk.journal.encode(), before);
        }
        assert_eq!(
            desk.line("POOLCHANGE 3 7 E 4 COPY 8").unwrap(),
            "OK POOLCHANGE #3 COPY revision=8"
        );
        assert!(desk
            .line("POOLCHANGE 4 8 E 4 MOVE 8")
            .unwrap()
            .starts_with("ERR "));
        assert_eq!(
            desk.line("POOLCHANGE 5 8 E 8 MOVE 6").unwrap(),
            "OK POOLCHANGE #5 MOVE revision=9"
        );
        let view = desk.line("POOLVIEW 6 1 8 EFFECTS").unwrap();
        assert!(view.contains("E@4@") && view.contains("E@6@") && !view.contains("E@8@"));
        assert_eq!(view.matches("~C38974C3A9").count(), 2);
        assert!(desk
            .line("PARTEDIT 9 LABEL EFFECT 6 -")
            .unwrap()
            .starts_with("OK LABEL"));
        assert_eq!(
            desk.line("POOLCHANGE 6 10 E 4 DELETE").unwrap(),
            "OK POOLCHANGE #6 DELETE revision=11"
        );
        let after = desk.journal.encode();
        assert!(desk.line("UNDO").unwrap().starts_with("OK "));
        assert_eq!(
            desk.line("POOLVIEW 6 1 8 EFFECTS")
                .unwrap()
                .matches("~C38974C3A9")
                .count(),
            1
        );
        assert!(desk.line("REDO").unwrap().starts_with("OK "));
        assert_eq!(desk.journal.encode(), after);
        assert!(desk
            .line("POOLVIEW 7 1 8")
            .unwrap()
            .contains("P@4@DIM@A@8000"));
        let mut restored = Session::decode(&after).unwrap();
        let slots = restored
            .engine
            .preset_pools("POOLVIEW 8 1 8 EFFECTS", 0)
            .unwrap();
        assert!(slots.contains("E@6@") && !slots.contains('~') && !slots.contains("E@4@"));
        restored.execute("CLEAR", 0).unwrap();
        restored.execute("GO 1:1", 1000).unwrap();
        for (now, expected) in [(1000, 5000u16), (1500, 13000)] {
            assert_eq!(
                &restored.engine.frames(now)[&1][..2],
                &expected.to_be_bytes()
            );
        }
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn a_case_edit_does_not_capture_stop_or_restart_a_one_shot() {
    let mut s = show("PATCH 3 1 10 DIM16;SELECT 3;SET DIM 257");
    let one = DIM.replace("LOOP", "ONE");
    s = s.journal.stage_pool_effect(4, &one).unwrap();
    let m = s.engine.prepare_moment(4).unwrap().unwrap();
    s.engine.start_moment(m, 1200);
    let n = s.journal.stage_pool_effect(6, RGB).unwrap();
    publish(&mut s, n, 1600);
    let n = s.journal.stage_pool_change("E 4 DELETE").unwrap().0;
    publish(&mut s, n, 1750);
    let dim =
        |s: &Session, t| u16::from_be_bytes(s.engine.frames(t)[&1][9..11].try_into().unwrap());
    assert_eq!(dim(&s, 1750), 13000);
    assert_eq!(dim(&s, 2200), 257);
    let restored = Session::decode(&s.journal.encode()).unwrap();
    assert_eq!(dim(&restored, 1750), 257);
}

fn show(lines: &str) -> Session {
    let mut s = Session::default();
    for line in lines.split(';') {
        s.execute(line.trim(), 0)
            .unwrap_or_else(|why| panic!("{line}: {why}"));
    }
    s
}

fn publish(s: &mut Session, mut next: Session, now: u64) {
    next.engine.check_pool_transition(&s.engine, now).unwrap();
    next.engine.inherit_live(&mut s.engine, now);
    *s = next;
}

fn touch(s: &mut Session, slot: u16, now: u64) {
    let next = s.journal.stage_effect_run(slot).unwrap();
    publish(s, next, now);
}

#[test]
fn reapplying_the_same_assignment_restarts_all_axes_on_one_edge_only() {
    // R and G coincide. Only B changes at the second touch. All three
    // must still start at the same instant, including the repeated card.
    let mut s = show("PATCH 3 1 10 R=1+2,G=3+4,B=5+6;SELECT 3");
    let card = "FX1 LOOP RGB 0 FWD 0 N 1000 500:0:LIN:1,2,3 500:0:LIN:4,5,6";
    s = s.journal.stage_pool_effect(1, card).unwrap();
    s = s
        .journal
        .stage_pool_effect(2, &card.replace("1,2,3", "1,2,7"))
        .unwrap();
    touch(&mut s, 1, 730);
    let row = |s: &Session, now: u64| -> Vec<u8> { s.engine.frames(now)[&1][9..15].to_vec() };
    assert_eq!(row(&s, 730), [0, 1, 0, 2, 0, 3]);
    assert_eq!(row(&s, 1230), [0, 4, 0, 5, 0, 6]);
    touch(&mut s, 2, 1330);
    assert_eq!(row(&s, 1330), [0, 1, 0, 2, 0, 7]);
    let no_write = s.journal.stage_pool_effect(3, DIM).unwrap();
    publish(&mut s, no_write, 1730);
    assert_eq!(row(&s, 1829), [0, 1, 0, 2, 0, 7]);
    assert_eq!(row(&s, 1830), [0, 4, 0, 5, 0, 6]);
    touch(&mut s, 2, 1899);
    assert_eq!(row(&s, 1899), [0, 1, 0, 2, 0, 7]);
    assert_eq!(row(&s, 2399), [0, 4, 0, 5, 0, 6]);
    // Sync is explicit operator intent and takes precedence over a local start.
    s.engine
        .program_clock("PROGCLOCK 1 3 0 LIVE SYNC ON", 3, 2500)
        .unwrap();
    touch(&mut s, 2, 3200);
    assert_eq!(row(&s, 3200), [0, 4, 0, 5, 0, 6]);
    assert_eq!(row(&s, 3500), [0, 1, 0, 2, 0, 7]);
}

#[test]
fn relative_live_motif_survives_undo_attempt_and_restarts_only_when_recalled() {
    let mut s = show("PATCH 3 1 10 DIM16;SELECT 3;SET DIM 11000");
    s = s.journal.stage_pool_effect(1, RDIM).unwrap();
    touch(&mut s, 1, 1730);
    let level = |s: &Session, now: u64| -> u16 {
        let image = s.engine.frames(now);
        u16::from_be_bytes([image[&1][9], image[&1][10]])
    };
    assert_eq!(level(&s, 1730), 8000);
    assert_eq!(level(&s, 2230), 25000);
    touch(&mut s, 1, 2330);
    assert_eq!(level(&s, 2330), 8000);
    assert_eq!(level(&s, 2829), 8000);
    assert_eq!(level(&s, 2830), 25000);
    for cmd in ["STORE 2:3.125 0", "CLEAR", "GO 2:3.125"] {
        s.execute(cmd, 2900).unwrap();
    }
    let saved = s.encode();
    let mut undo = s.journal.prepare_steps(false, 4).unwrap();
    let reason = undo
        .engine
        .check_pool_transition(&s.engine, 3000)
        .unwrap_err();
    assert!(
        reason.contains("M65535") && reason.contains("2:3.125"),
        "{reason}"
    );
    assert_eq!(s.encode(), saved);
    assert_eq!(level(&s, 3000), 8000);
    assert_eq!(level(&s, 3400), 25000);
    s.execute("STOP 2", 3500).unwrap();
    undo.engine.check_pool_transition(&s.engine, 3500).unwrap();
}

#[test]
fn replay_checks_the_complete_recipe_and_each_motif_before_publication() {
    let mut s = show(
        "PATCH 1 1 10 PIXEL;SELECT 1;PATTERN 65535 12:2:0 34:2:0;MACRO 1 CYCLE DIM 65534 0 0 FREE",
    );
    s = s.journal.stage_pool_effect(65535, RGB).unwrap();
    touch(&mut s, 65535, 0);
    let saved = s.encode();
    assert!(
        saved.ends_with("POOLEFFRUN 65535 65533,65532,65531\nEND 6\n"),
        "{saved}"
    );
    for changed in [
        saved.replace("65533,65532,65531", "65533,65531,65532"),
        saved.replace("65533,65532,65531", "65533,65532"),
        saved.replace("65533,65532,65531", "65535,65534,65533"),
        saved.replace("65533,65532,65531", "65533,65532,65531,65530"),
        saved.replace("POOLEFFRUN 65535", "POOLEFFRUN 065535"),
        saved.replace("FX1 LOOP RGB", "FX1 LOOP XY"),
        saved.replace("2000 0:1000", "2000 0:999"),
        saved.replace("~5275626973", "~FF"),
    ] {
        assert!(Session::decode(&changed).is_err(), "{changed}");
    }
    s.execute("STORE 2:0.005 0", 0).unwrap();
    s.execute("CLEAR", 0).unwrap();
    let frozen = s.encode();
    let mut copy = Session::decode(&frozen).unwrap();
    assert_eq!(copy.encode(), frozen);
    assert_eq!(copy.engine.frames(1111)[&1], [0; 512]);
    copy.execute("GO 2:0.005", 1111).unwrap();
    assert_eq!(copy.engine.frames(1111)[&1][9..12], [255, 0, 0]);
    assert_eq!(copy.engine.frames(2111)[&1][9..12], [0, 0, 255]);
    copy.execute("SELECT 1", 2222).unwrap();
    touch(&mut copy, 65535, 2222);
    assert_eq!(copy.engine.frames(2222)[&1][9..12], [255, 0, 0]);
}
