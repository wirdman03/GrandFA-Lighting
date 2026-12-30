//! Exercise the same tagged, revision-checked editor used by the surface.
//! The fixture is in memory and the output queue must remain untouched.
use super::{test_editor, Live, Request};

#[test]
fn only_one_reader_can_commit_the_same_measure_revision() {
    test_editor::exercise(|editor, wire| {
        for cmd in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PATTERN 7 1000:0:500 30000:0:500",
            "CYCLE DIM 7 90 0 FREE",
        ] {
            assert!(editor.line(cmd).unwrap().starts_with("OK "));
        }
        let original = editor.journal.encode();
        for tag in [2, 3] {
            assert_eq!(
                editor
                    .line(&format!("PMEASUREVIEW {tag} 4 1 1 ABS DIM"))
                    .unwrap(),
                format!("OK PMEASUREVIEW #{tag} 4 1 1 0 ABS DIM@1000@2@-@FREE@100@C7@1@-")
            );
        }
        for bad in [
            "PMEASURE ABS DIM 4",
            "PROGEDIT 04 PMEASURE ABS DIM 4",
            "PROGEDIT 4 PMEASUREVIEW 3 4 1 1 ABS DIM",
            "GRIDEDIT 4 PMEASURE ABS DIM 4",
            "PROGEDIT 4 PMEASURE ABS DIM 1 THRU 4",
        ] {
            assert!(editor.line(bad).unwrap().starts_with("ERR "), "{bad}");
        }
        assert_eq!(editor.journal.encode(), original);
        assert_eq!(
            editor.line("PROGEDIT 4 PMEASURE ABS DIM 5 MULTI").unwrap(),
            "OK PMEASURE ABS DIM 5 MULTI"
        );
        assert!(editor
            .line("PROGEDIT 4 PMEASURE ABS DIM OFF")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        assert!(editor
            .line("PMEASUREVIEW 12 4 1 1 ABS DIM")
            .unwrap()
            .starts_with("ERR PMEASUREVIEW #12 "));
        assert_eq!(
            editor.line("PMEASUREVIEW 13 5 1 1 ABS DIM").unwrap(),
            "OK PMEASUREVIEW #13 5 1 1 0 ABS DIM@1000@2@-@FREE@100@C7@1@5"
        );
        assert_eq!(
            editor.line("PSPEEDVIEW 14 5 1 1 ABS DIM").unwrap(),
            "OK PSPEEDVIEW #14 5 1 1 0 ABS DIM@1000@2@-@FREE@100@C7@1"
        );
        let after = editor.journal.encode();
        assert_eq!(after.matches("PMEASURE ABS DIM 5 MULTI").count(), 1);
        assert!(!after.contains("PMEASUREVIEW") && !after.contains("PROGEDIT"));
        assert_eq!(editor.journal.counts(), (5, 0));
        assert!(editor.line("UNDO").unwrap().starts_with("OK "));
        assert_eq!(editor.journal.encode(), original);
        assert!(editor.line("REDO").unwrap().starts_with("OK "));
        assert_eq!(editor.journal.encode(), after);
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn exhausted_revision_refuses_measure_reads_and_edits() {
    let mut live = Live::default();
    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "PHASER DIM 0 60000 1000 50 0 0 SMOOTH",
    ] {
        live.apply(Request::Line(line.into()), 0).unwrap();
    }
    live.revision = u64::MAX;
    for line in [
        "PROGEDIT 18446744073709551615 PMEASURE ABS DIM STEPS",
        "PMEASUREVIEW 1 18446744073709551615 1 1 ABS DIM",
    ] {
        live.apply(Request::Line(line.into()), 0).expect_err(line);
    }
}
