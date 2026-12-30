//! Exercise the real editor and its in-memory render queue.
use super::{test_editor, Live, Request};

#[test]
fn tagged_speed_readers_share_one_revision_and_only_one_gesture_commits() {
    test_editor::exercise(|editor, wire| {
        for command in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PATTERN 7 1000:0:500 30000:0:500",
            "CYCLE DIM 7 90 0 FREE",
        ] {
            assert!(editor.line(command).unwrap().starts_with("OK "));
        }
        let saved = editor.journal.encode();
        for tag in [2, 3] {
            assert_eq!(
                editor
                    .line(&format!("PSPEEDVIEW {tag} 4 1 1 ABS DIM"))
                    .unwrap(),
                format!("OK PSPEEDVIEW #{tag} 4 1 1 0 ABS DIM@1000@2@-@FREE@100@C7@1")
            );
        }
        for invalid in [
            "PSPEED ABS DIM 1",
            "PSMASTER ABS DIM SYNC1",
            "PROGEDIT 04 PSPEED ABS DIM 12",
            "PROGEDIT 04 PSMASTER ABS DIM TC",
            "PROGEDIT 4 PSPEEDVIEW 9 4 1 1 ABS DIM",
            "GRIDEDIT 4 PSPEED ABS DIM 10",
        ] {
            assert!(
                editor.line(invalid).unwrap().starts_with("ERR "),
                "{invalid}"
            );
        }
        assert_eq!(editor.journal.encode(), saved);
        assert_eq!(
            editor
                .line("PROGEDIT 4 PSPEED ABS DIM 120.00 THRU 180.50 ACTIVE")
                .unwrap(),
            "OK PSPEED ABS DIM 120 THRU 180.5 ACTIVE"
        );
        assert!(editor
            .line("PROGEDIT 4 PSMASTER ABS DIM TC")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        assert!(editor
            .line("PSPEEDVIEW 9 4 1 1 ABS DIM")
            .unwrap()
            .starts_with("ERR PSPEEDVIEW #9 "));
        assert_eq!(
            editor.line("PROGEDIT 5 PSMASTER ABS DIM SYNC16").unwrap(),
            "OK PSMASTER ABS DIM SYNC16"
        );
        let after = editor.journal.encode();
        assert_eq!(
            after
                .matches("PSPEED ABS DIM 120 THRU 180.5 ACTIVE")
                .count(),
            1
        );
        assert_eq!(after.matches("PSMASTER ABS DIM SYNC16").count(), 1);
        assert!(!after.contains("PSPEEDVIEW") && !after.contains("PROGEDIT"));
        assert_eq!(editor.journal.counts(), (6, 0));
        assert_eq!(
            editor.line("PSPEEDVIEW 5 6 1 1 ABS DIM").unwrap(),
            "OK PSPEEDVIEW #5 6 1 1 0 ABS DIM@1000@2@120@SYNC16@100@C7@1"
        );
        assert_eq!(
            editor.line("PPHASEVIEW 7 6 1 1 ABS DIM").unwrap(),
            "OK PPHASEVIEW #7 6 1 1 0 ABS DIM@90@C7@1"
        );
        for op in ["UNDO", "UNDO"] {
            assert!(editor.line(op).unwrap().starts_with("OK "));
        }
        assert_eq!(editor.journal.encode(), saved);
        for op in ["REDO", "REDO"] {
            assert!(editor.line(op).unwrap().starts_with("OK "));
        }
        assert_eq!(editor.journal.encode(), after);
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn exhausted_revision_rejects_both_edits_and_readers() {
    let mut live = Live::default();
    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "PATTERN 7 0:100:0 1000:100:0",
        "CYCLE DIM 7 0 0 FREE",
    ] {
        live.apply(Request::Line(line.into()), 0).unwrap();
    }
    live.revision = u64::MAX;
    for cmd in [
        "PROGEDIT 18446744073709551615 PSPEED ABS DIM 5",
        "PROGEDIT 18446744073709551615 PSMASTER ABS DIM TC",
        "PSPEEDVIEW 7 18446744073709551615 1 1 ABS DIM",
    ] {
        live.apply(Request::Line(cmd.into()), 0).expect_err(cmd);
    }
}
