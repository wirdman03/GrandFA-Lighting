//! The read and edit share the renderer queue, not mutable client state.
use super::{test_editor, Live, Request};

#[test]
fn program_phase_rejects_a_competing_edit_even_if_first_and_count_match() {
    let mut live = Live::default();
    let send = |live: &mut Live, line: &str| live.apply(Request::Line(line.into()), 0);
    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "PHASER DIM 100 1100 1000 50 30 0 SMOOTH",
        "STORE 1 0",
        "LINK 1 MM 245",
        "GO 1",
    ] {
        send(&mut live, line).unwrap();
    }
    for tag in [21, 22] {
        assert_eq!(
            send(&mut live, &format!("PPHASEVIEW {tag} 5 1 1 ABS DIM")).unwrap(),
            format!("PPHASEVIEW #{tag} 5 1 1 0 ABS DIM@30@H@1")
        );
    }
    for line in [
        "PPHASE ABS DIM 7",
        "PROGEDIT 05 PPHASE ABS DIM 7",
        "PROGEDIT 5 PPHASE ABS DIM 7 ; CLEAR",
        "GRIDEDIT 5 PPHASE ABS DIM 7",
        "PROGEDIT 5 PPHASEVIEW 3 5 1 1 ABS DIM",
        "PROGEDIT 5 PPHASE ABS DIM 7 MULTI",
    ] {
        send(&mut live, line).expect_err(line);
    }
    assert_eq!(live.revision, 5);
    assert_eq!(live.engine.take_mapper_cue(), Some(245));
    assert_eq!(live.engine.take_launch(), Some((1, 1)));
    assert_eq!(
        send(&mut live, "PROGEDIT 5 PPHASE ABS DIM 180").unwrap(),
        "PPHASE ABS DIM 180"
    );
    send(&mut live, "PROGEDIT 5 PPHASE ABS DIM 7").unwrap_err();
    let reason = send(&mut live, "PPHASEVIEW 23 5 1 1 ABS DIM").unwrap_err();
    assert!(reason.starts_with("PPHASEVIEW #23 "));
    assert_eq!(
        send(&mut live, "PPHASEVIEW 24 6 1 1 ABS DIM").unwrap(),
        "PPHASEVIEW #24 6 1 1 0 ABS DIM@180@H@1"
    );
    assert_eq!(live.revision, 6);
    live.revision = u64::MAX;
    send(&mut live, "PROGEDIT 18446744073709551615 PPHASE ABS DIM 0").unwrap_err();
}

#[test]
fn program_phase_editor_journals_one_canonical_edit_and_restores_it() {
    test_editor::exercise(|editor, wire| {
        for line in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PATTERN 65535 1000:0:500 3000:0:500",
            "CYCLE DIM 65535 20 0 SYNC1",
        ] {
            assert!(editor.line(line).unwrap().starts_with("OK "));
        }
        let before = editor.journal.encode();
        assert_eq!(
            editor.line("PPHASEVIEW 1 4 1 1 ABS DIM").unwrap(),
            "OK PPHASEVIEW #1 4 1 1 0 ABS DIM@20@C65535@1"
        );
        assert_eq!(
            editor.line("PPHASEVIEW 2 4 1 1 REL DIM").unwrap(),
            "OK PPHASEVIEW #2 4 1 1 0 REL DIM@-@-@0"
        );
        assert_eq!(
            editor.line("PTIMEVIEW 3 4 1 1 DIM").unwrap(),
            "OK PTIMEVIEW #3 4 1 1 0 DIM@-@-@1"
        );
        assert_eq!(editor.journal.encode(), before);
        let command = "PPHASE ABS DIM 45 FILTER DIM ACTIVE MULTI";
        assert_eq!(
            editor.line(&format!("PROGEDIT 4 {command}")).unwrap(),
            format!("OK {command}")
        );
        let after = editor.journal.encode();
        assert_eq!(after.matches(command).count(), 1);
        assert!(!after.contains("PROGEDIT"));
        assert!(!after.contains("PPHASEVIEW"));
        assert_eq!(editor.journal.counts(), (5, 0));
        assert!(editor
            .line("PROGEDIT 4 PPHASE ABS DIM 47")
            .unwrap()
            .starts_with("ERR PROGEDIT "));
        assert!(editor
            .line("PPHASEVIEW 4 4 1 1 ABS DIM")
            .unwrap()
            .starts_with("ERR PPHASEVIEW #4 "));
        assert_eq!(editor.journal.encode(), after);
        assert!(editor.line("UNDO").unwrap().starts_with("OK UNDO "));
        assert_eq!(editor.journal.encode(), before);
        assert_eq!(
            editor.line("PPHASEVIEW 5 6 1 1 ABS DIM").unwrap(),
            "OK PPHASEVIEW #5 6 1 1 0 ABS DIM@20@C65535@1"
        );
        assert!(editor.line("REDO").unwrap().starts_with("OK REDO "));
        assert_eq!(editor.journal.encode(), after);
        assert_eq!(
            editor.line("PPHASEVIEW 6 7 1 1 ABS DIM").unwrap(),
            "OK PPHASEVIEW #6 7 1 1 0 ABS DIM@45@C65535@1"
        );
        assert!(wire.try_recv().is_err());
    });
}
