//! Real controller and memory queue only.
use super::{test_editor, Live, Request};

#[test]
fn tagged_step_readers_share_one_revision_and_the_commit_is_replayed_once() {
    test_editor::exercise(|editor, wire| {
        for cmd in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PHASER DIM 0 60000 1000 25 0 0 SMOOTH",
        ] {
            assert!(editor.line(cmd).unwrap().starts_with("OK "));
        }
        let before = editor.journal.encode();
        for tag in [13, 14] {
            assert_eq!(
                editor
                    .line(&format!("PSTEPVIEW {tag} 3 1 1 ABS DIM"))
                    .unwrap(),
                format!("OK PSTEPVIEW #{tag} 3 1 1 0 ABS DIM@H@1@25@SMOOTH@2@-@-@-@-")
            );
        }
        for bad in [
            "PSTEP ABS DIM 1 WIDTH 125",
            "PROGEDIT 03 PSTEP ABS DIM 1 WIDTH 125",
            "GRIDEDIT 3 PSTEP ABS DIM 1 WIDTH 125",
            "PROGEDIT 3 PSTEPVIEW 1 3 1 1 ABS DIM",
            "PROGEDIT 3 PSTEP ABS DIM ALL TRANSITION 0 ; CLEAR",
            "PROGEDIT 3 PSTEP ABS DIM 2 WIDTH 201",
        ] {
            assert!(editor.line(bad).unwrap().starts_with("ERR "), "{bad}");
        }
        assert_eq!(editor.journal.encode(), before);
        assert_eq!(
            editor.line("PROGEDIT 3 PSTEP ABS DIM 1 WIDTH 125").unwrap(),
            "OK PSTEP ABS DIM 1 WIDTH 125"
        );
        assert!(editor
            .line("PROGEDIT 3 PSTEP ABS DIM 2 TRANSITION 100")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        assert!(editor
            .line("PSTEPVIEW 15 3 1 1 ABS DIM")
            .unwrap()
            .starts_with("ERR PSTEPVIEW #15 "));
        assert_eq!(
            editor
                .line("PROGEDIT 4 PSTEP ABS DIM 2 TRANSITION 10 ACTIVE")
                .unwrap(),
            "OK PSTEP ABS DIM 2 TRANSITION 10 ACTIVE"
        );
        assert_eq!(
            editor.line("PSTEPVIEW 16 5 1 1 ABS DIM").unwrap(),
            "OK PSTEPVIEW #16 5 1 1 0 ABS DIM@H@1@25@SMOOTH@2@125@2@-@10"
        );
        let after = editor.journal.encode();
        assert_eq!(after.matches("PSTEP ABS DIM 1 WIDTH 125").count(), 1);
        assert_eq!(
            after
                .matches("PSTEP ABS DIM 2 TRANSITION 10 ACTIVE")
                .count(),
            1
        );
        assert!(!after.contains("PSTEPVIEW") && !after.contains("PROGEDIT"));
        assert_eq!(editor.journal.counts(), (5, 0));
        for op in ["UNDO", "UNDO"] {
            assert!(editor.line(op).unwrap().starts_with("OK "));
        }
        assert_eq!(editor.journal.encode(), before);
        for op in ["REDO", "REDO"] {
            assert!(editor.line(op).unwrap().starts_with("OK "));
        }
        assert_eq!(editor.journal.encode(), after);
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn exhausted_revision_refuses_step_reads_and_edits() {
    let mut live = Live::default();
    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "PHASER DIM 0 60000 1000 25 0 0 SMOOTH",
    ] {
        live.apply(Request::Line(line.into()), 0).unwrap();
    }
    live.revision = u64::MAX;
    for line in [
        "PSTEPVIEW 3 18446744073709551615 1 1 ABS DIM",
        "PROGEDIT 18446744073709551615 PSTEP ABS DIM ALL TRANSITION 0",
    ] {
        live.apply(Request::Line(line.into()), 0).expect_err(line);
    }
}

#[test]
fn slope_uses_one_guarded_commit_two_readers_and_a_replayable_journal() {
    test_editor::exercise(|editor, wire| {
        for line in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PHASER DIM 0 60000 1000 25 0 0 SMOOTH",
        ] {
            assert!(editor.line(line).unwrap().starts_with("OK "));
        }
        let old = editor.journal.encode();
        for bad in [
            "PSTEP ABS DIM 1 ACCEL P0",
            "PROGEDIT 03 PSTEP ABS DIM 1 ACCEL P0",
            "PROGEDIT 3 PSTEP REL DIM 1 DECEL F200",
            "PROGEDIT 3 PSTEP ABS DIM ALL ACCEL P+200",
            "PROGEDIT 3 PSTEP ABS DIM ALL ACCEL F0 ; CLEAR",
            "GRIDEDIT 3 PSTEP ABS DIM ALL DECEL F0",
        ] {
            assert!(editor.line(bad).unwrap().starts_with("ERR "), "{bad}");
        }
        assert_eq!(editor.journal.encode(), old);
        assert_eq!(
            editor
                .line("PROGEDIT 3 PSTEP ABS DIM ALL ACCEL F0 ACTIVE")
                .unwrap(),
            "OK PSTEP ABS DIM ALL ACCEL F0 ACTIVE"
        );
        assert!(editor
            .line("PROGEDIT 3 PSTEP ABS DIM 1 DECEL P200")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        for tag in [21, 22] {
            assert_eq!(
                editor
                    .line(&format!("PSTEPVIEW {tag} 4 1 1 ABS DIM"))
                    .unwrap(),
                format!("OK PSTEPVIEW #{tag} 4 1 1 0 ABS DIM@H@1@25@SMOOTH@2@-@-@-@-@F0@F0@-@-")
            );
            assert_eq!(
                editor
                    .line(&format!("PCSTEPVIEW {tag} 4 1 1 ABS 2 DIM"))
                    .unwrap(),
                format!("OK PCSTEPVIEW #{tag} 4 1 1 0 ABS 2 DIM@H@1@25@SMOOTH@2@-@-@-@-@F0@F0@-@-")
            );
        }
        let sheet = editor.line("SURFLAYER 23 4 1 0 1 0 ACCEL 0 CUES3").unwrap();
        assert!(
            sheet.starts_with("OK SURFLAYER #23 ") && sheet.contains("1:H:F0/F0"),
            "{sheet}"
        );
        for old in [
            "PSTEPVIEW 24 3 1 1 ABS DIM",
            "PCSTEPVIEW 25 3 1 1 ABS 1 DIM",
            "SURFLAYER 26 3 1 0 1 0 ACCEL 0",
        ] {
            assert!(editor.line(old).unwrap().starts_with("ERR "));
        }
        let new = editor.journal.encode();
        assert_eq!(editor.journal.counts(), (4, 0));
        assert_eq!(new.matches("PSTEP ABS DIM ALL ACCEL F0 ACTIVE").count(), 1);
        assert!(!new.contains("PROGEDIT") && !new.contains("VIEW") && !new.contains("SURFLAYER"));
        assert!(editor.line("UNDO").unwrap().starts_with("OK "));
        assert_eq!(editor.journal.encode(), old);
        assert!(editor.line("REDO").unwrap().starts_with("OK "));
        assert_eq!(editor.journal.encode(), new);
        assert!(wire.try_recv().is_err());
    });
}
