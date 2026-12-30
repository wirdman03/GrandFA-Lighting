//! Independent tickets, one persistent edit and no outside transport.
use super::{test_editor, Live, Request};

#[test]
fn two_readers_see_one_commit_and_a_failed_late_writer_leaves_no_record() {
    test_editor::exercise(|editor, wire| {
        for cmd in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PATTERN 9 0:0:500 60000:200:300:IN",
            "CYCLE DIM 9 0 0 FREE",
        ] {
            assert!(editor.line(cmd).unwrap().starts_with("OK "));
        }
        let before = editor.journal.encode();
        for (tag, bank, cell) in [
            (25, "ABS", "DIM@C9@1@2@2@1000@200@300@IN@-@-@OUT"),
            (26, "REL", "DIM@-@0"),
        ] {
            assert_eq!(
                editor
                    .line(&format!("PCSTEPVIEW {tag} 4 1 1 {bank} 2 DIM"))
                    .unwrap(),
                format!("OK PCSTEPVIEW #{tag} 4 1 1 0 {bank} 2 {cell}")
            );
        }
        for cmd in [
            "PCSTEP ABS DIM 2 TRANSITION 35",
            "PROGEDIT 04 PCSTEP ABS DIM 2 TRANSITION 35",
            "GRIDEDIT 4 PCSTEP ABS DIM 2 TRANSITION 35",
            "PROGEDIT 4 PCSTEPVIEW 1 4 1 1 ABS 2 DIM",
            "PROGEDIT 4 PCSTEP ABS DIM ALL TRANSITION 10 ; CLEAR",
            "PROGEDIT 4 PCSTEP ABS DIM 3 TRANSITION 100",
            "PROGEDIT 4 PCSTEP ABS DIM 2 TRANSITION 101",
            "PROGEDIT 4 PCSTEP REL DIM 2 TRANSITION 35",
        ] {
            assert!(editor.line(cmd).unwrap().starts_with("ERR "), "{cmd}");
        }
        assert_eq!(editor.journal.encode(), before);
        assert_eq!(
            editor
                .line("PROGEDIT 4 PCSTEP ABS DIM ALL TRANSITION 35")
                .unwrap(),
            "OK PCSTEP ABS DIM ALL TRANSITION 35"
        );
        assert!(editor
            .line("PROGEDIT 4 PCSTEP ABS DIM 2 TRANSITION OFF")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        assert!(editor
            .line("PCSTEPVIEW 27 4 1 1 ABS 2 DIM")
            .unwrap()
            .starts_with("ERR PCSTEPVIEW #27 "));
        assert_eq!(
            editor
                .line("PROGEDIT 5 PCSTEP ABS DIM 2 TRANSITION OFF ACTIVE MULTI")
                .unwrap(),
            "OK PCSTEP ABS DIM 2 TRANSITION OFF ACTIVE MULTI"
        );
        assert_eq!(
            editor.line("PCSTEPVIEW 28 6 1 1 ABS 2 DIM").unwrap(),
            "OK PCSTEPVIEW #28 6 1 1 0 ABS 2 DIM@C9@1@2@2@1000@200@300@IN@35@2:-@IN"
        );
        let after = editor.journal.encode();
        assert_eq!(editor.journal.counts(), (6, 0));
        assert_eq!(after.matches("PCSTEP ABS DIM ALL TRANSITION 35").count(), 1);
        assert_eq!(
            after
                .matches("PCSTEP ABS DIM 2 TRANSITION OFF ACTIVE MULTI")
                .count(),
            1
        );
        assert!(!after.contains("PCSTEPVIEW") && !after.contains("PROGEDIT"));
        for _ in 0..2 {
            assert!(editor.line("UNDO").unwrap().starts_with("OK "));
        }
        assert_eq!(editor.journal.encode(), before);
        for _ in 0..2 {
            assert!(editor.line("REDO").unwrap().starts_with("OK "));
        }
        assert_eq!(editor.journal.encode(), after);
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn audition_generation_and_motion_position_remain_independent_of_readers() {
    let mut live = Live::default();
    let ask = |live: &mut Live, line: &str| live.apply(Request::Line(line.into()), 0);
    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "PATTERN 9 0:0:500 60000:0:500",
        "CYCLE DIM 9 0 0 FREE",
    ] {
        ask(&mut live, line).unwrap();
    }
    let initial = ask(&mut live, "PROGCLOCK 3").unwrap();
    let step = ask(&mut live, "PROGCLOCK 4 4 0 LIVE STEP 64").unwrap();
    assert!(initial.contains("generation=0") && step.contains("generation=1"));
    for tag in [13, 14] {
        let line = format!("PCSTEPVIEW {tag} 4 1 1 ABS 64 DIM");
        assert!(ask(&mut live, &line).unwrap().ends_with("@-@-@-@-@-@OUT"));
    }
    assert_eq!(ask(&mut live, "PROGCLOCK 4").unwrap(), step);
    assert!(ask(&mut live, "PROGEDIT 4 PCSTEP ABS DIM 64 TRANSITION 35").is_err());
    assert_eq!(live.revision, 4);
    ask(&mut live, "PROGEDIT 4 PCSTEP ABS DIM 1 TRANSITION 35").unwrap();
    assert_eq!(
        ask(&mut live, "PROGCLOCK 4").unwrap(),
        step.replace("revision=4", "revision=5")
    );
    live.revision = u64::MAX;
    for line in [
        "PCSTEPVIEW 5 18446744073709551615 1 1 ABS 1 DIM",
        "PROGEDIT 18446744073709551615 PCSTEP ABS DIM ALL TRANSITION 0",
    ] {
        ask(&mut live, line).expect_err(line);
    }
}

#[test]
fn width_readers_do_not_consume_revision_and_stale_edits_cannot_cross_a_redefinition() {
    test_editor::exercise(|editor, wire| {
        for cmd in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PATTERN 9 0:0:100 5:300:0 8:200:0",
            "CYCLE DIM 9 0 0 FREE",
        ] {
            assert!(editor.line(cmd).unwrap().starts_with("OK "));
        }
        let old = editor.journal.encode();
        for tag in [13, 14] {
            assert_eq!(
                editor
                    .line(&format!("PCSTEPVIEW {tag} 4 1 1 ABS 1 DIM"))
                    .unwrap(),
                format!("OK PCSTEPVIEW #{tag} 4 1 1 0 ABS 1 DIM@C9@1@3@3@600@0@100@LIN@-@-@OUT")
            );
        }
        for bad in [
            "PCSTEP ABS DIM 1 WIDTH 75",
            "PROGEDIT 04 PCSTEP ABS DIM 1 WIDTH 75",
            "GRIDEDIT 4 PCSTEP ABS DIM 1 WIDTH 0",
            "PROGEDIT 4 PCSTEP ABS DIM ALL WIDTH 100",
            "PROGEDIT 4 PCSTEP ABS DIM 1 WIDTH 301",
            "PROGEDIT 4 PCSTEP ABS DIM 1 WIDTH 0 ; CLEAR",
        ] {
            assert!(editor.line(bad).unwrap().starts_with("ERR "), "{bad}");
        }
        assert_eq!(editor.journal.encode(), old);
        assert_eq!(
            editor.line("PROGEDIT 4 PCSTEP ABS DIM 1 WIDTH 75").unwrap(),
            "OK PCSTEP ABS DIM 1 WIDTH 75"
        );
        assert!(editor
            .line("PROGEDIT 4 PCSTEP ABS DIM 2 WIDTH 5")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        assert_eq!(editor.line("PCSTEPVIEW 15 5 1 1 ABS 2 DIM").unwrap(),
            "OK PCSTEPVIEW #15 5 1 1 0 ABS 2 DIM@C9@1@3@3@600@300@0@LIN@-@-@OUT@W1:75/3:100@ON@9/20");
        assert!(editor
            .line("PATTERN 9 0:0:100 5:300:0")
            .unwrap()
            .starts_with("OK "));
        assert!(editor
            .line("PCSTEPVIEW 16 5 1 1 ABS 2 DIM")
            .unwrap()
            .starts_with("ERR PCSTEPVIEW #16 "));
        assert!(editor
            .line("PROGEDIT 5 PCSTEP ABS DIM 1 WIDTH OFF")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        assert!(editor
            .line("PCSTEPVIEW 17 6 1 1 ABS 2 DIM")
            .unwrap()
            .ends_with("@W1:75/3:100@ON@3/4"));
        assert_eq!(
            editor
                .line("PROGEDIT 6 PCSTEP ABS DIM ALL WIDTH OFF")
                .unwrap(),
            "OK PCSTEP ABS DIM ALL WIDTH OFF"
        );
        let after = editor.journal.encode();
        assert_eq!(editor.journal.counts(), (7, 0));
        assert_eq!(after.matches("PCSTEP ABS DIM").count(), 2);
        assert!(!after.contains("PCSTEPVIEW") && !after.contains("PROGEDIT"));
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn two_cycle_slope_readers_cannot_commit_over_a_competing_edit_or_pattern_replacement() {
    test_editor::exercise(|editor, wire| {
        for line in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PATTERN 9 REL 100:0:500 -500:0:300:IN 0:100:100",
            "CYCLE DIM 9 0 0 FREE REL",
        ] {
            assert!(editor.line(line).unwrap().starts_with("OK "));
        }
        let old = editor.journal.encode();
        for line in [
            "PCSTEP REL DIM 2 ACCEL P0",
            "PROGEDIT 04 PCSTEP REL DIM 2 ACCEL F200",
            "PROGEDIT 4 PCSTEP REL DIM 2 ACCEL F-0",
            "GRIDEDIT 4 PCSTEP REL DIM 2 ACCEL F200",
            "PROGEDIT 4 PCSTEP REL DIM 2 ACCEL F0 ; CLEAR",
        ] {
            assert!(editor.line(line).unwrap().starts_with("ERR "), "{line}");
        }
        assert_eq!(editor.journal.encode(), old);
        assert_eq!(
            editor.line("PROGEDIT 4 PCSTEP REL DIM 3 DECEL P0").unwrap(),
            "OK PCSTEP REL DIM 3 DECEL P0"
        );
        for tag in [42, 43] {
            assert_eq!(editor.line(&format!("PCSTEPVIEW {tag} 5 1 1 REL 2 DIM")).unwrap(),
                format!("OK PCSTEPVIEW #{tag} 5 1 1 0 REL 2 DIM@C9@1@3@3@1000@0@300@IN@-@-@OUT@S@-@-@-@3:P0"));
        }
        let layer = editor
            .line("SURFLAYER 44 5 1 0 1 0 DECELREL 0 CUES3")
            .unwrap();
        assert!(layer.starts_with("OK SURFLAYER #44 ") && layer.contains("1:C9:3:-:3/P0"));
        assert!(editor
            .line("PROGEDIT 5 PCSTEP REL DIM 1 ACCEL F200 ACTIVE MULTI")
            .unwrap()
            .starts_with("OK "));
        let two = editor.journal.encode();
        for line in [
            "PROGEDIT 5 PCSTEP REL DIM 1 ACCEL OFF",
            "PCSTEPVIEW 46 5 1 1 REL 2 DIM",
            "SURFLAYER 47 5 1 0 1 0 DECELREL 0",
            "PROGEDIT 6 PCSTEP REL DIM 2 DECEL F0",
        ] {
            assert!(editor.line(line).unwrap().starts_with("ERR "), "{line}");
        }
        assert_eq!(editor.journal.encode(), two);
        assert!(editor
            .line("PATTERN 9 REL 0:0:100 100:0:100")
            .unwrap()
            .starts_with("OK "));
        assert!(editor
            .line("PROGEDIT 6 PCSTEP REL DIM 3 DECEL OFF")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        assert!(editor
            .line("PCSTEPVIEW 50 7 1 1 REL 3 DIM")
            .unwrap()
            .ends_with("@-@-@-@-@-@OUT@S@-@1:F200@-@3:P0"));
        assert!(editor
            .line("PROGEDIT 7 PCSTEP REL DIM 3 DECEL OFF")
            .unwrap()
            .starts_with("OK "));
        assert_eq!(editor.journal.counts(), (8, 0));
        let now = editor.journal.encode();
        assert_eq!(now.matches("PCSTEP REL DIM").count(), 3);
        assert!(
            !now.contains("PROGEDIT") && !now.contains("PCSTEPVIEW") && !now.contains("SURFLAYER")
        );
        for _ in 0..2 {
            assert!(editor.line("UNDO").unwrap().starts_with("OK "));
        }
        assert_eq!(editor.journal.encode(), two);
        for _ in 0..2 {
            assert!(editor.line("REDO").unwrap().starts_with("OK "));
        }
        assert_eq!(editor.journal.encode(), now);
        assert!(wire.try_recv().is_err());
    });
}
