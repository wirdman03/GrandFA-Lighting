use crate::control::{test_editor, Live, Request};
use lanterne::session::Session;
use std::sync::mpsc;

#[test]
fn pool_change_receipts_are_correlated_unique_and_canonical() {
    test_editor::exercise(|desk, _| {
        assert!(desk.line("PRESET 1 DIM 42").unwrap().starts_with("OK "));
        let view = desk.line("POOLVIEW 4 1 3 NAMES");
        let before = desk.journal.encode();
        for bad in [
            "POOLCHANGE 9 0 P 1 COPY 2",
            "POOLCHANGE 9 2 P 1 COPY 2",
            "POOLCHANGE 9 01 P 1 COPY 2",
            "POOLCHANGE 9 +1 P 1 COPY 2",
            "POOLCHANGE 9 1 P 01 COPY 2",
            "POOLCHANGE 9 1 P 1 COPY 02",
            "POOLCHANGE 9 1 P 1 COPY 1",
            "POOLCHANGE 9 1 P 1 DELETE 2",
            "POOLCHANGE 9 1 P 2 DELETE",
            "POOLCHANGE 9 1 P 1 MOVE 2 ; GO 1",
            "POOLCHANGE 9 1 P 1 COPY 2\nCLEAR",
            "POOLCHANGE 9 1 P 1 COPY 2 ",
            " POOLCHANGE 9 1 P 1 COPY 2",
            "POOLCHANGE 9 1 P 1 copy 2",
            "POOLCHANGE 9 1 P 1  COPY 2",
            "POOLCHANGE 9 1 P 1\tCOPY 2",
            "POOLCHANGE 9 1 P 1 COPY 2\0",
        ] {
            let reply = desk.line(bad).unwrap();
            assert!(reply.starts_with("ERR POOLCHANGE #9 "), "{bad:?}: {reply}");
        }
        for tag in ["0", "01", "+1", "18446744073709551616"] {
            let cmd = format!("POOLCHANGE {tag} 1 P 1 MOVE 2");
            assert!(desk.line(&cmd).unwrap().starts_with("ERR POOLCHANGE #0 "));
        }
        for bypass in [
            "POOLCASE P 1 MOVE 2",
            "SURFEDIT 1 POOLCASE P 1 MOVE 2",
            "PROGEDIT 1 POOLCASE P 1 MOVE 2",
            "PALCHANGE 1 2 POOLCASE P 1 MOVE 2",
            "BATCH POOLCHANGE 9 1 P 1 MOVE 2",
            "MACRO 5 POOLCASE P 1 MOVE 2",
        ] {
            assert!(desk.line(bypass).unwrap().starts_with("ERR "), "{bypass}");
        }
        assert_eq!(desk.line("POOLVIEW 4 1 3 NAMES"), view);
        assert_eq!(desk.journal.encode(), before);
        assert_eq!(desk.revision, 1);
        let copy = "POOLCHANGE 18446744073709551615 1 P 1 COPY 2";
        assert_eq!(
            desk.line(copy).unwrap(),
            "OK POOLCHANGE #18446744073709551615 COPY revision=2"
        );
        assert!(desk.line(copy).unwrap().contains("révision périmée"));
        assert_eq!(
            desk.line("POOLCHANGE 9 2 P 1 MOVE 3").unwrap(),
            "OK POOLCHANGE #9 MOVE revision=3"
        );
        assert!(desk
            .line("POOLCHANGE 10 3 P 2 MOVE 3")
            .unwrap()
            .starts_with("ERR POOLCHANGE #10 "));
        assert_eq!(
            desk.line("POOLCHANGE 11 3 P 3 DELETE").unwrap(),
            "OK POOLCHANGE #11 DELETE revision=4"
        );
        let journal = desk.journal.encode();
        assert_eq!(desk.journal.counts(), (4, 0));
        assert!(journal
            .contains("POOLCASE P 1 COPY 2\nPOOLCASE P 1 MOVE 3\nPOOLCASE P 3 DELETE\nEND 4\n"));
        assert_eq!(desk.journal.steps(false, 0).unwrap()[0], ("POOLCASE", "3"));
        let page = desk.line("POOLVIEW 5 1 3").unwrap();
        assert_eq!(
            page,
            "OK POOLVIEW #5 first=1 count=3 selected=0 P@2@DIM@A@42@0@0 revision=4"
        );
        assert!(desk.line("UNDO").unwrap().starts_with("OK "));
        assert!(desk
            .line("POOLVIEW 5 1 3")
            .unwrap()
            .contains(" P@3@DIM@A@42@0@0 revision=5"));
        assert!(desk
            .line("POOLCHANGE 12 4 P 2 DELETE")
            .unwrap()
            .starts_with("ERR POOLCHANGE #12 "));
        assert_eq!(desk.journal.counts(), (3, 1));
        assert!(desk.line("REDO").unwrap().starts_with("OK "));
        assert_eq!(desk.journal.encode(), journal);
        assert_eq!(desk.revision, 6);
    });
}

#[test]
fn mismatched_revision_and_new_live_only_references_refuse_before_publication() {
    let mut s = Session::default();
    for command in [
        "PATCH 1 1 1 DIM16",
        "PRESET 1 DIM 40000",
        "SELECT 1",
        "USE 1",
        "STORE 1 0",
        "CLEAR",
    ] {
        s.execute(command, 0).unwrap();
    }
    let mut live = Live {
        engine: Box::new(Session::decode(&s.encode()).unwrap().engine),
        ..Live::default()
    };
    live.apply(Request::Line("GO 1".into()), 0).unwrap();
    for command in ["SELECT 1", "SET DIM 300", "UPDATE 1", "CLEAR"] {
        s.execute(command, 5).unwrap();
        live.apply(Request::Line(command.to_owned()), 5).unwrap();
    }
    let revision = live.revision;
    let frame = live.engine.frames(10);
    assert_eq!(&frame[&1][..2], &40000u16.to_be_bytes());
    for (provided, reason) in [(revision - 1, "révision"), (revision, "lecture")] {
        let (next, _) = s.journal.stage_pool_change("P 1 DELETE").unwrap();
        let (retire, retired) = mpsc::sync_channel(1);
        let request = Request::Replace {
            revision: provided,
            next: Box::new(next.engine),
            keep: true,
            retire,
        };
        assert!(live.apply(request, 10).unwrap_err().contains(reason));
        let _ = retired.try_recv().unwrap();
        assert_eq!(live.revision, revision);
        assert_eq!(live.engine.frames(10), frame);
        assert!(live
            .engine
            .apply("REFS 1 0 9", 10)
            .unwrap()
            .contains("total=1 live=1"));
    }
}

#[test]
fn dim_phaser_stores_the_named_draft_once_and_never_dispatches_a_free_cycle() {
    test_editor::exercise(|desk, _| {
        assert!(desk
            .line("PATCHSET 1:1:1:DIM 2:1:2:PAN=1 3:1:3:DIM16")
            .unwrap()
            .starts_with("OK "));
        let body = "DIM 0 90 FREE 0:0:500:SINE 65535:0:500:SINE ~53696E7573";
        let store = format!("POOLSTORE 44 1 P 7 {body}");
        let before = desk.journal.encode();
        for bad in [
            store.replace("44 1", "44 0"),
            store.replace("44 1", "44 01"),
            store.replace("P 7", "P 07"),
            store.replace("P 7", "P +7"),
            store.replace("P 7", "P 0"),
            store.replace("P 7", "P 65536"),
            store.replace("7 DIM", "7  DIM"),
            store.replace("SINE", "sine"),
            store.replace("6E", "6e"),
            store.replace("DIM", "PAN"),
            format!(" {store}"),
            format!("{store} "),
            format!("{store}\nCLEAR"),
            format!("{store} ; CLEAR"),
            format!("{store} ~41"),
        ] {
            let reply = desk.line(&bad).unwrap();
            assert!(reply.starts_with("ERR POOLSTORE #44 "), "{bad:?}: {reply}");
        }
        for bad in [
            store.replace("44 1", "00 1"),
            store.replace("44 1", "18446744073709551616 1"),
        ] {
            assert!(desk.line(&bad).unwrap().starts_with("ERR POOLSTORE #0 "));
        }
        for bypass in [
            "POOLPHASER 7 DIM 0 0 FREE 0:1:0 1:1:0",
            "POOLCYCLE 7 1",
            "MACRO 1 POOLCYCLE 7 1",
            "BATCH POOLCYCLE 7 1",
            "SURFEDIT 1 POOLCYCLE 7 1",
            "PROGEDIT 1 POOLCYCLE 7 1",
        ] {
            assert!(desk.line(bypass).unwrap().starts_with("ERR "), "{bypass}");
        }
        assert_eq!(desk.journal.encode(), before);
        assert_eq!(desk.revision, 1);
        assert_eq!(desk.line(&store).unwrap(), "OK POOLSTORE #44 P7 revision=2");
        assert_eq!(desk.line("POOLVIEW 3 7 1 NAMES").unwrap(),
            "OK POOLVIEW #3 first=7 count=1 selected=0 P@7@DIM@F@2:1000:0:90:FREE@0@0~53696E7573 revision=2");
        assert!(desk.line(&store).unwrap().contains("révision périmée"));
        assert!(desk
            .line(&store.replace("44 1", "44 2"))
            .unwrap()
            .contains("occupé"));
        assert!(desk
            .line("POOLTOUCH 5 2 P 7 AT")
            .unwrap()
            .starts_with("ERR POOLTOUCH #5 "));
        assert_eq!(
            desk.line("POOLTOUCH 6 2 P 7").unwrap(),
            "OK POOLTOUCH #6 SELECT revision=3"
        );
        assert!(desk.journal.encode().ends_with("SELECT 1 3\nEND 3\n"));
        assert!(desk.line("SELECT 3 2 1").unwrap().starts_with("OK "));
        assert!(desk
            .line("POOLTOUCH 7 3 P 7")
            .unwrap()
            .starts_with("ERR POOLTOUCH #7 "));
        assert!(desk
            .line("POOLTOUCH 8 4 P 7 AT")
            .unwrap()
            .starts_with("ERR POOLTOUCH #8 "));
        assert_eq!(
            desk.line("POOLTOUCH 9 4 P 7 EXTRACT").unwrap(),
            "OK POOLTOUCH #9 SELECT revision=5"
        );
        assert!(desk.journal.encode().ends_with("SELECT 3 1\nEND 5\n"));
        let touch = "POOLTOUCH 10 5 P 7 AT";
        assert_eq!(
            desk.line(touch).unwrap(),
            "OK POOLTOUCH #10 APPLY revision=6"
        );
        assert!(desk.line(touch).unwrap().contains("révision périmée"));
        assert_eq!(
            desk.line("POOLTOUCH 11 6 P 7 EXTRACT").unwrap(),
            "OK POOLTOUCH #11 EXTRACT revision=7"
        );
        let before = desk.journal.encode();
        assert!(before.ends_with("POOLCYCLE 7 65535\nPOOLCYCLE 7 65535\nEND 7\n"));
        assert!(desk.line("UNDO").unwrap().starts_with("OK "));
        assert!(desk
            .line("POOLTOUCH 12 7 P 7")
            .unwrap()
            .starts_with("ERR POOLTOUCH #12 "));
        assert_eq!(desk.journal.counts(), (6, 1));
        assert!(desk.line("REDO").unwrap().starts_with("OK "));
        assert_eq!(desk.journal.encode(), before);
    });
}

#[test]
fn implicit_swatch_checks_real_playback_and_never_reuses_the_phaser_slot() {
    test_editor::exercise(|desk, _| {
        for command in [
            "PATCHSET 1:1:10:R=1,G=2,B=3,W=4,A=5,UV=6 2:1:20:R=1,G=2,B=3,W=4,A=5,UV=6,LIME=7",
            "POOLSTORE 30 1 P 65535 DIM 0 0 FREE 0:0:500:SINE 65535:0:500:SINE",
            "SELECT 1",
            "SET UV 300",
            "STORE 1 0",
            "CLEAR",
            "GO 1",
            "SELECT 1",
            "SET R 65535",
        ] {
            let reply = desk.line(command).unwrap();
            assert!(reply.starts_with("OK "), "{command}: {reply}");
        }
        let before = desk.journal.encode();
        let revision = desk.revision;
        let cmd = format!("POOLSTORE 31 {revision} G 7");
        let refused = desk.line(&cmd).unwrap();
        assert!(
            refused.starts_with("ERR POOLSTORE #31 ") && refused.contains("UV"),
            "{refused}"
        );
        assert_eq!(desk.journal.encode(), before);
        assert_eq!(desk.revision, revision);
        assert!(desk.line("STOP 1").unwrap().starts_with("OK "));
        assert_eq!(
            desk.line(&format!("POOLSTORE 32 {revision} G 7")).unwrap(),
            format!("OK POOLSTORE #32 G7 revision={}", revision + 1)
        );
        let body = desk.journal.encode();
        assert!(
            body.contains("PALETTE 7 RGBW+A+UV 65529 65535 0 0 0 0 0\n"),
            "{body}"
        );
        assert!(desk
            .line("POOLVIEW 33 65535 1 MODES")
            .unwrap()
            .contains("P@65535@DIM@F@"));
        for gesture in ["PRESET G 7 2", "PRESET P 65535 1", "NEWDIMMER 65535 45"] {
            let reply = desk
                .line(&format!("AICONTROL 34 {} {gesture}", revision + 1))
                .unwrap();
            assert!(
                reply.starts_with("ERR AICONTROL #34 "),
                "{gesture}: {reply}"
            );
            assert_eq!(desk.journal.encode(), body);
        }
        assert_eq!(
            desk.line(&format!("AICONTROL 35 {} PRESET G 7 1", revision + 1))
                .unwrap(),
            format!("OK AICONTROL #35 revision={}", revision + 2)
        );
    });
}
