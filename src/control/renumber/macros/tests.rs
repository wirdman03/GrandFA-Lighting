use super::*;
use crate::control::test_editor;
use lanterne::{engine::Engine, session::Session};
use std::time::Instant;

const SHOW: [&str; 6] = [
    "PATCH 1 1 1 DIM",
    "SELECT 1",
    "SET DIM 5000",
    "STORE 1:1 0",
    "STORE 1:2 0",
    "STORE 1:3.125 0",
];
const ARGS: &str = "1 1 1 2 0.001";

fn plan() -> RenumberPlan {
    let mut engine = Engine::default();
    for cmd in SHOW {
        engine.apply(cmd, 0).unwrap();
    }
    engine
        .renumber_plan(&ARGS.split(' ').collect::<Vec<_>>())
        .unwrap()
}

#[test]
fn only_cue_operands_of_active_macros_are_reported() {
    let mut s = Session::default();
    for cmd in [
        "MACRO 8 LINK 1 MM 42",
        "MACRO 8 LINK 2:1 MM 1",
        "MACRO 7 LINK 1 MM 7",
        "UNMACRO 7",
        "MACRO 65535 LINK +0001:00001 MM 5 ; ASSIGN 1:1 1:2.001 ; LINK 1:3.125 MM 1",
        "MACRO 15 COPYCUE 00002 2.001 BLOCK ; MOVECUE 1:2 1:1 ; LABEL CUE 2 4142",
        "MACRO 16 LABEL PART 1:1.000 1 4344 ; UNLINK +1 MM",
        "MACRO 17 LABEL SEQ 1 4141 ; UNASSIGN 1:1 ; ASSIGN 1:1 2:1 ; FADER 1 2 ; SELECT 1",
        "MACRO 18 TRACKING 1 ON ; SET DIM 2 ; GROUP 1 ; USE 2 ; LINK 4 MM 1",
    ] {
        s.execute(cmd, 0).unwrap();
    }
    let before = s.encode();
    let mut message = String::new();
    assert_eq!(
        append(&mut message, &plan(), s.journal.macros(), Cursor::FIRST),
        None
    );
    assert_eq!(
        message,
        concat!(
            " macros=6 from=1@1 next=- refs=9",
            " 15@1@COPYCUE@1@2 15@1@COPYCUE@2@2.001",
            " 15@2@MOVECUE@1@2 15@2@MOVECUE@2@1 15@3@LABEL@1@2",
            " 16@1@LABEL@1@1 16@2@UNLINK@1@1",
            " 65535@1@LINK@1@1 65535@2@ASSIGN@1@2.001"
        )
    );
    assert_eq!(s.encode(), before);
}

#[test]
fn every_direct_macro_operand_uses_the_same_address_grammar() {
    let verbs = [
        "STORE", "BLOCK", "UPDATE", "ONLY", "TIME", "UNTIME", "PARTTIME", "PARTSET", "PARTDROP",
        "ROW", "UNROW", "FOLLOW", "CUE_TIME", "RECIPE", "COOK", "LINK", "UNLINK",
    ];
    let p = plan();
    for op in verbs {
        let step = format!("{op} 01:2.000 47");
        let (name, [raw, second]) = targets(&step).unwrap();
        assert_eq!(name, op);
        assert!(second.is_empty());
        assert_eq!(p.affected_literal(raw).unwrap().to_string(), "2");
    }
    for raw in ["1:0", "2:1", "2.01", "1:3.125", "1:1.0000", "1:1:1"] {
        assert_eq!(p.affected_literal(raw), None);
    }
    let mut engine = Engine::default();
    for cmd in SHOW {
        engine.apply(cmd, 0).unwrap();
    }
    let partly = engine
        .renumber_plan(&["1", "1", "2", "1", "0.125"])
        .unwrap();
    assert_eq!(partly.affected_literal("1"), None);
    assert!(partly.affected_literal("2").is_some());
    assert!(partly.affected_literal("1.125").is_some());
}

#[test]
fn continuation_never_splits_a_step_or_copies_script_text() {
    let p = plan();
    let single = vec!["LABEL CUE 1 534543524554"; 63].join(" ; ");
    let double = vec!["COPYCUE 1 2"; 64].join(" ; ");
    let macros = BTreeMap::from([(42, single), (u16::MAX, double)]);
    let mut cursor = Cursor::FIRST;
    for (count, following) in [(63, "65535@1"), (64, "65535@33"), (64, "-")] {
        let mut message = String::new();
        let next = append(&mut message, &p, &macros, cursor);
        assert!(
            message.starts_with(&format!(
                " macros=2 from={cursor} next={following} refs={count} "
            )),
            "{message}"
        );
        assert_eq!(message.split_whitespace().count(), 4 + count);
        assert!(!message.contains("534543524554"));
        if let Some(n) = next {
            assert_eq!(n.to_string(), following);
            cursor = n;
        } else {
            assert_eq!(following, "-");
            assert!(message.ends_with(" 65535@64@COPYCUE@2@2"));
        }
    }
}

#[test]
fn work_limits_resume_even_when_no_previous_matches_exist() {
    let p = plan();
    for (n, body) in [
        (MAX_MACROS, "CLEAR".into()),
        (
            MAX_BYTES / 4096,
            format!("LABEL SEQ 1 {}", "A".repeat(4084)),
        ),
    ] {
        let mut macros = (1..=u16::try_from(n + 1).unwrap())
            .map(|i| (i, body.clone()))
            .collect::<BTreeMap<_, _>>();
        macros.insert(u16::MAX, "LINK 1 MM 42".into());
        let mut message = String::new();
        let next = append(&mut message, &p, &macros, Cursor::FIRST).unwrap();
        assert_eq!(usize::from(next.id), n + 1);
        assert!(message.ends_with(" refs=0"));
        assert_eq!(append(&mut message, &p, &macros, next), None);
        assert!(message.ends_with(" refs=1 65535@1@LINK@1@1"));
    }
}

#[test]
fn expired_incomplete_or_mismatched_ticket_never_edits_the_show() {
    test_editor::exercise(|editor, _| {
        for cmd in SHOW {
            assert!(editor.line(cmd).unwrap().starts_with("OK "));
        }
        let body = vec!["MOVECUE 1 2"; 64].join(" ; ");
        assert!(editor
            .line(&format!("MACRO 41 {body}"))
            .unwrap()
            .starts_with("OK "));
        let before = editor.journal.encode();
        for fault in [
            "incomplete",
            "wrong cursor",
            "wrong ticket",
            "wrong revision",
            "expired",
            "duplicate",
        ] {
            let reply = editor
                .line(&format!("RENUMPLAN 1 7 MACROS {ARGS}"))
                .unwrap();
            assert!(reply.contains(" macros=1 from=1@1 next=41@33 refs=64 "));
            let review = editor.renumber.current.as_mut().unwrap();
            let ticket = review.ticket;
            let edit = format!("RENUMEDIT 8 7 {ticket} {ARGS}");
            let page = format!("RENUMPLAN 2 7 MACROPAGE {ticket} 41@33");
            let invalid = match fault {
                "incomplete" => edit.clone(),
                "wrong cursor" => page.replace("@33", "@34"),
                "wrong ticket" => format!("RENUMPLAN 2 7 MACROPAGE {} 41@33", ticket - 1),
                "wrong revision" => page.replace("2 7 ", "2 6 "),
                "expired" => {
                    review.expires = Instant::now();
                    page
                }
                _ => {
                    let response = editor.line(&page).unwrap();
                    assert!(response.contains(" from=41@33 next=- refs=64 "));
                    page
                }
            };
            assert!(editor.line(&invalid).unwrap().starts_with("ERR RENUM"));
            assert!(editor.line(&edit).unwrap().starts_with("ERR RENUMEDIT #8 "));
            assert_eq!(editor.journal.encode(), before);
            assert_eq!(editor.revision, 7);
        }
    });
}
