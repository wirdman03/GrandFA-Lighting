use super::*;
use std::collections::BTreeMap;

fn show(lines: &str) -> Session {
    let mut session = Session::default();
    for line in lines.lines() {
        session
            .execute(line, 0)
            .unwrap_or_else(|e| panic!("{line}: {e}"));
    }
    session
}

fn result(session: &Session, args: &str) -> BTreeMap<String, String> {
    let line = compare(&session.journal, 47, 2, args).unwrap();
    assert!(line.starts_with("ACTIONDIFF #2 ") && line.len() <= 2304);
    let fields: BTreeMap<_, _> = line
        .split_whitespace()
        .skip(2)
        .map(|word| {
            let (k, v) = word.split_once('=').unwrap();
            (k.to_owned(), v.to_owned())
        })
        .collect();
    assert_eq!(fields.len(), 11);
    assert_eq!(fields["revision"], "47");
    for key in ["before", "after"] {
        let sample = &fields[key];
        assert!(
            sample == "-"
                || (sample.len() == 1024
                    && sample
                        .bytes()
                        .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_lowercase()))
        );
    }
    fields
}

#[test]
fn draft_and_macro_match_for_fine_slots_at_the_universe_boundary() {
    let s = show(
        "PATCHSET 1:1:511:DIM16 2:2:1:DIM16
SELECT 1 2
SET DIM 258
MACRO 7 SET DIM 259",
    );
    let before = s.encode();
    let macro_result = result(&s, "1 0 PROGRAMMER RUN 7");
    let draft = result(&s, "1 0 PROGRAMMER BATCH SET DIM 259");
    assert_eq!(macro_result["changed"], "1");
    assert_eq!(macro_result["id"], "7");
    assert_eq!(draft["id"], "0");
    assert_eq!(draft["before"], macro_result["before"]);
    assert_eq!(draft["after"], macro_result["after"]);
    assert!(draft["before"].ends_with("0102") && draft["after"].ends_with("0103"));
    assert!(result(&s, "2 0 PROGRAMMER RUN 7")["after"].starts_with("0103"));
    assert_eq!(s.encode(), before);
}

#[test]
fn cue_sample_uses_tracking_delays_and_fades_but_never_follows_or_uses_the_live_programmer() {
    let mut s = show(
        "PATCHSET 1:1:1:DIM16 2:1:3:DIM16
SELECT 1
SET DIM 30000
STORE 1:1 0
CLEAR
SELECT 2
SET DIM 50000
STORE 1:2 1000 500
SET DIM 1
STORE 1:3 0
FOLLOW 1:2 1
LINK 1:3 MM 123
GO 1:3",
    );
    let before = s.engine.frames(9999);
    let stamp = s.engine.sheet_state(1);
    for ms in [0, 499, 500, 1000, 1500, 10000, u32::MAX] {
        let report = result(&s, &format!("1 {ms} 1:2 BATCH SET DIM 2"));
        assert_eq!(report["changed"], "0");
        let mut candidate = Session::decode(&s.encode()).unwrap();
        let preview = actions::preview(&mut candidate, "1:2", u64::from(ms), 1).unwrap();
        assert!(preview.ends_with(&report["before"]));
        if ms >= 1500 {
            assert!(report["before"].starts_with("7530C350"));
        }
    }
    assert_eq!(s.engine.frames(9999), before);
    assert_eq!(s.engine.sheet_state(1), stamp);
    assert_eq!(stamp.1, Some(3));
    assert_eq!(s.engine.take_launch(), Some((1, 1))); // sequence and universe
    assert_eq!(s.engine.take_mapper_cue(), Some(123));
}

#[test]
fn blind_only_masks_the_workspace_and_direct_master_still_matters() {
    let mut s = show(
        "PATCH 1 1 1 DIM16
SELECT 1
SET DIM 65535
STORE 1:1 0
PRESET 1 DIM 33
BLIND ON
SELECT 1
SET DIM 100",
    );
    let original = s.encode();
    let info = s.execute("ACTIONSTATE", 0).unwrap();
    let blind = result(&s, "1 0 PROGRAMMER BATCH SET DIM 0");
    assert_eq!(blind["blind"], "1");
    assert_eq!(blind["changed"], "0");
    assert!(blind["after"].starts_with("FFFF"));
    assert!(result(&s, "1 0 PROGRAMMER BATCH MASTER 0")["after"].starts_with("0000"));
    assert!(result(&s, "1 0 1:1 BATCH SET DIM 258 ; UPDATE 1:1")["after"].starts_with("0102"));
    assert!(compare(&s.journal, 47, 2, "1 0 PROGRAMMER BATCH PRESET 1 DIM 2").is_err());
    assert_eq!(s.execute("ACTIONSTATE", 0).unwrap(), info);
    assert_eq!(s.encode(), original);
}

#[test]
fn single_missing_side_is_unknown_not_black_and_errors_do_not_echo_data() {
    let s = show(
        "PATCH 1 1 1 DIM
SELECT 1
SET DIM 0
STORE 2:7 0
MACRO 9 SET DIM 1 ; SET PRIVATE 300",
    );
    for (addr, missing, known) in [("2:7", "after", "before"), ("2:8", "before", "after")] {
        let row = result(&s, &format!("1 200 {addr} BATCH MOVECUE 2:7 2:8"));
        assert_eq!(row["changed"], "-");
        assert_eq!(row[missing], "-");
        assert_eq!(row[known], "0".repeat(1024));
    }
    for request in [
        "0 0 PROGRAMMER RUN 9",
        "1 0 PROGRAMMER RUN 9",
        "2 0 PROGRAMMER BATCH CLEAR",
        "1 0 2:3 BATCH CLEAR",
        "1 0 02:7 BATCH CLEAR",
        "1 0 2:7 RUN 09",
        "1 0 2:7 BATCH SET PRIVATE 1",
        "1 0 2:7 BATCH GO 1",
        "1 0 2:7 MACRO 1 CLEAR",
        "1 0 2:7 UNMACRO 9",
        "1 4294967296 2:7 RUN 9",
        "1 +1 2:7 RUN 9",
    ] {
        let error = compare(&s.journal, 47, 2, request).unwrap_err();
        assert!(!error.contains("PRIVATE") && error.len() < 150);
    }
}
