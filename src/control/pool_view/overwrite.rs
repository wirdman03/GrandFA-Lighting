//! In-memory tests of the exact operator route. No device, output or file.
use crate::control::{test_editor, Editor};
use lanterne::session::Session;

fn ok(desk: &mut Editor, cmd: &str) -> String {
    let cmd = cmd.replace('$', &desk.revision.to_string());
    let reply = desk.line(&cmd).unwrap();
    assert!(reply.starts_with("OK "), "{cmd}: {reply}");
    reply
}

fn edits(desk: &mut Editor, lines: &str) {
    for line in lines.split(';') {
        ok(desk, line.trim());
    }
}

fn run(s: &mut Session, lines: &str) {
    for line in lines.split(';') {
        s.execute(line.trim(), 0)
            .unwrap_or_else(|e| panic!("{line}: {e}"));
    }
}

// The 512 bytes are derived independently from the original 8-bit levels.
// Cue 5 has a local amber value, cue 7 a UV offset, cue 8 a relative blue
// adjustment. Cue 11 is an unlinked Extract of the original palette.
fn check_show(image: &str, changed: bool) {
    let mut s = Session::decode(image).unwrap();
    assert_eq!(s.encode(), image);
    run(&mut s, "CLEAR");
    for n in 1..=11 {
        run(&mut s, &format!("GO 1:{n}"));
        let mut expected = [0u8; 512];
        expected[9..15].copy_from_slice(if changed && n != 11 {
            &[0, 10, 100, 0, 0, 0]
        } else {
            &[0, 10, 20, 30, 40, 50]
        });
        match n {
            5 => expected[13] = 80,
            7 => expected[14] += 1,
            8 => expected[11] += 1,
            _ => {}
        }
        assert_eq!(s.engine.frames(0)[&1], expected, "1:{n}, changed={changed}");
    }
}

#[test]
fn flat_par_ten_linked_cues_names_local_exceptions_and_one_undo() {
    test_editor::exercise(|desk, wire| {
        edits(
            desk,
            "PATCH 3 1 10 R=1,G=2,B=3,W=4,A=5,UV=6; SELECT 3;
            SET R 0; SET G 2570; SET B 5140; SET W 7710; SET A 10280; SET UV 12850;
            POOLSTORE 1 $ G 4; PARTEDIT $ LABEL PALETTE 4 416D627265;
            PARTEDIT $ LABEL PRESET 4.65534 41; CLEAR",
        );
        for n in 1..=11 {
            ok(desk, "SELECT 3");
            ok(
                desk,
                if n == 11 {
                    "POOLTOUCH 2 $ G 4 EXTRACT"
                } else {
                    "POOLTOUCH 2 $ G 4 AT"
                },
            );
            match n {
                5 => {
                    ok(desk, "SET A 20560");
                }
                7 => {
                    ok(desk, "USE 65535 OFFSET 257");
                }
                8 => {
                    ok(desk, "ADJUST B 257");
                }
                9 => {
                    ok(desk, "ADJUST B 0");
                }
                _ => {}
            }
            edits(desk, &format!("STORE 1:{n} 0; CLEAR"));
        }
        edits(
            desk,
            "GO 1:7; SELECT 3; POOLTOUCH 3 $ G 4 AT; SET B 25700; SET W 0; SET A 0; SET UV 0",
        );
        let revision = desk.revision;
        let before = desk.journal.encode();
        let past = desk.journal.counts().0;
        let details = ok(desk, "PROGRAMMER 0 3");
        let report = ok(desk, "POOLPLAN 4 $ G 4 OVERWRITE");
        assert_eq!(report, format!(
            "OK POOLPLAN #4 G4 mode=RGBW+A+UV changes=4 links=39 cues=10 R@65530@0@0@11 G@65531@2570@2570@11 B@65532@5140@25700@10 W@65533@7710@0@10 A@65534@10280@0@9 UV@65535@12850@0@10 revision={revision}"));
        assert_eq!(desk.journal.encode(), before);
        assert_eq!(desk.revision, revision);
        check_show(&before, false);
        assert_eq!(
            ok(desk, "POOLSTORE 5 $ G 4 OVERWRITE"),
            format!("OK POOLSTORE #5 G4 revision={}", revision + 1)
        );
        assert_eq!(desk.journal.counts(), (past + 1, 0));
        let after = desk.journal.encode();
        let record = "PRESETLOT V:65532:ABS:B:5140:25700,V:65533:ABS:W:7710:0,V:65534:ABS:A:10280:0,V:65535:ABS:UV:12850:0";
        assert_eq!(after.lines().rev().nth(1), Some(record));
        assert!(!after.contains("POOLSTORE") && !after.contains("POOLPLAN"));
        assert!(Session::decode(&after.replace("UV:12850:0", "UV:12851:0")).is_err());
        assert!(ok(desk, "POOLVIEW 8 4 1 MODES")
            .contains("G@4@RGBW+A+UV@00000A0A6464000000000000@1~416D627265"));
        assert!(ok(desk, "POOLVIEW 9 65534 1 NAMES").contains("P@65534@A@A@0@1@0~41"));
        assert_eq!(
            ok(desk, "PROGRAMMER 0 3").split(" revision=").next(),
            details.split(" revision=").next()
        );
        check_show(&after, true);
        ok(desk, "UNDO");
        assert_eq!(desk.journal.encode(), before);
        assert_eq!(desk.journal.counts(), (past, 1));
        assert_eq!(
            ok(desk, "POOLPLAN 4 $ G 4 OVERWRITE"),
            report.replace(
                &format!("revision={revision}"),
                &format!("revision={}", revision + 2)
            )
        );
        assert_eq!(desk.journal.counts(), (past, 1));
        ok(desk, "REDO");
        assert_eq!(desk.journal.encode(), after);
        ok(desk, "CLEAR");
        // The playing cue was never restarted or recorded in the journal.
        let trace = ok(desk, "TRACE 3 UV");
        assert!(trace.contains("owner=SEQ:1+VDIM value=257"), "{trace}");
        assert!(wire.try_recv().is_err());
    });
}

#[test]
fn sharing_checks_changed_components_only_and_counts_all_stored_sources() {
    let mut s = Session::default();
    run(
        &mut s,
        "PATCHSET 3:1:10:RGB 4:1:20:RGB;
        PRESET 111 R 0; PRESET 12 B 5000; PRESET 15 G 100;
        PALETTE 4 P15 P111 P12; PALETTE 9 P111:5; PALETTE 10 G9;
        SELECT 3 4; STOREGROUP 7; ROW 8:0.125 1 7 12; COOK 8:0.125 MERGE;
        BLIND ON; SELECT 3; USE 12; BLIND OFF;
        SELECT 4; USE 12 OFFSET 1; SELECT 3; APPLYPALETTE 4; SET G 200; SET B 10000",
    );
    assert_eq!(
        s.engine.pool_overwrite_preview(4).unwrap(),
        "G4 mode=RGB changes=2 links=5 cues=1 R@111@0@0@1 G@15@100@200@0 B@12@5000@10000@5"
    );
    let updated = s.journal.stage_pool_color(4, true).unwrap();
    assert!(updated
        .encode()
        .contains("PRESETLOT V:12:ABS:B:5000:10000,V:15:ABS:G:100:200\n"));
    assert!(updated
        .engine
        .preset_pools("POOLVIEW 9 111 1", 8)
        .unwrap()
        .contains("P@111@R@A@0@1@1"));
    run(&mut s, "SET R 1");
    let error = s.engine.pool_overwrite_preview(4).unwrap_err();
    assert!(error.contains("P111") && error.contains("G9"), "{error}");
    let before = s.encode();
    assert!(s.journal.stage_pool_color(4, true).is_err());
    assert_eq!(s.encode(), before);
}

#[test]
fn historical_preset_lot_keeps_running_cues_and_both_programmers_over_undo() {
    let mut s = Session::default();
    run(
        &mut s,
        "PATCHSET 3:1:10:DIM16 4:1:12:DIM16;
        PRESET 14 DIM 1000; PRESET 15 REL DIM -100; PRESET 16 REL DIM 200;
        SELECT 3; USE 14; USE 15; STORE 2:1 0; CLEAR; GO 2:1;
        SELECT 4; USE 14 OFFSET 500; USE 15; BLIND ON; SELECT 3; USE 15; BLIND OFF",
    );
    let old = s.encode();
    let cue = s.engine.playback_marker();
    run(
        &mut s,
        "PRESETLOT V:14:ABS:DIM:1000:3000,R:15:REL:DIM:-100:16:200",
    );
    let new = s.encode();
    let visible = |s: &Session| {
        let frame = s.engine.frames(0)[&1];
        [9, 11].map(|i| u16::from_be_bytes([frame[i], frame[i + 1]]))
    };
    assert_eq!(visible(&s), [3200, 3700]);
    run(&mut s, "UNDO");
    assert_eq!(s.encode(), old);
    assert_eq!(visible(&s), [900, 1400]);
    run(&mut s, "REDO");
    assert_eq!(s.encode(), new);
    assert_eq!(visible(&s), [3200, 3700]);
    assert_eq!(s.engine.playback_marker(), cue);
    let mut restored = Session::decode(&new).unwrap();
    assert_eq!(visible(&restored), [0, 3700]);
    run(&mut restored, "BLIND ON");
    assert!(restored
        .execute("PROGRAMMER", 0)
        .unwrap()
        .contains("3@DIM@-@P16:0@-"));
}

#[test]
fn masks_offsets_parents_external_links_and_ambiguous_values_are_refused() {
    let mut initial = Session::default();
    run(
        &mut initial,
        "PATCHSET 3:1:10:RGBW 4:1:20:R=1,G=2,B=3,A=4 5:1:30:RGBW;
        PALETTE 4 RGBW 111 11 0 0 0; SELECT 3; APPLYPALETTE 4; SET R 22",
    );
    for script in [
        "PALETTE 8 G4",
        "PALETTE 8 P111:-20",
        "PALETTE 8 P111; PALETTE 4 G8 P112 P113 P114",
        "PALETTE 4 P111:1 P112 P113 P114",
        "PALETTE 4 P111 P112 P113",
        "PALETTE 4 P111 P112",
        "PRESET 5 REL B 12; PALETTE 4 P111 P112 P5 P114",
        "SELECT 4; SET R 22",
        "SELECT 5; SET R 33; SELECT 3 5",
        "PRESET 45 B 0; USE 45",
        "USE 113 OFFSET 1",
        "REL B 7",
        "ADJUST G 0",
        "CLEAR ACTIVE; SET R 22",
        "CLEAR; SELECT 3; SET W 1",
        "CLEAR",
        "APPLYPALETTE 4",
        "BLIND ON; SELECT 3; SET R 22",
    ] {
        let mut s = Session::decode(&initial.encode()).unwrap();
        run(&mut s, script);
        let before = (s.encode(), s.engine.frames(0));
        let err = s.engine.pool_overwrite_preview(4).expect_err(script);
        assert_eq!(
            s.journal.stage_pool_color(4, true).err(),
            Some(err),
            "{script}"
        );
        assert_eq!((s.encode(), s.engine.frames(0)), before, "{script}");
    }
    run(&mut initial, "SELECT 5; SET R 22; SELECT 5 3");
    let updated = initial.journal.stage_pool_color(4, true).unwrap();
    assert!(updated.encode().contains("PRESETLOT V:111:ABS:R:11:22\n"));
}

#[test]
fn all_additive_masks_accept_explicit_black_and_preserve_patch_order() {
    for mask in 0u8..16 {
        let mut attrs = vec!["R", "G", "B"];
        for (i, attr) in ["W", "A", "LIME", "UV"].into_iter().enumerate() {
            if mask & (1 << i) != 0 {
                attrs.push(attr);
            }
        }
        let mut s = Session::default();
        let profile = attrs
            .iter()
            .rev()
            .enumerate()
            .map(|(i, a)| format!("{a}={}", i + 1))
            .collect::<Vec<_>>()
            .join(",");
        run(&mut s, &format!("PATCH 3 1 10 {profile}; SELECT 3"));
        for attr in &attrs {
            run(&mut s, &format!("SET {attr} 65535"));
        }
        let mut s = s.journal.stage_pool_color(65535, false).unwrap();
        for (i, attr) in attrs.iter().enumerate() {
            run(&mut s, &format!("SET {attr} {}", i * 257));
        }
        let plan = s.engine.pool_overwrite_preview(65535).unwrap();
        assert!(
            plan.contains(&format!("changes={} links=0 cues=0 ", attrs.len())),
            "{plan}"
        );
        let updated = s.journal.stage_pool_color(65535, true).unwrap();
        let mut restored = Session::decode(&updated.encode()).unwrap();
        run(&mut restored, "CLEAR; SELECT 3; APPLYPALETTE 65535");
        let mut expected = [0u8; 512];
        for i in 0..attrs.len() {
            expected[9 + i] = (attrs.len() - i - 1) as u8;
        }
        assert_eq!(restored.engine.frames(0)[&1], expected, "{profile}");
    }
}

#[test]
fn exact_requests_do_not_bypass_revision_or_hidden_programmer_guards() {
    test_editor::exercise(|desk, _| {
        edits(
            desk,
            "PATCH 3 1 10 RGB; SELECT 3; SET R 20; POOLSTORE 10 $ G 4; SET R 25",
        );
        let rev = desk.revision;
        let before = desk.journal.encode();
        assert_eq!(rev, 5);
        for verb in ["POOLPLAN", "POOLSTORE"] {
            for body in [
                "6 5 G 04 OVERWRITE",
                "6 5 G 0 OVERWRITE",
                "6 5 G 65536 OVERWRITE",
                "6 05 G 4 OVERWRITE",
                "6 5 G 9 OVERWRITE",
                "6 5 C 4 OVERWRITE",
                "6 5 P 4 OVERWRITE",
                "6 5 G 4 overwrite",
                "6 5 G 4 OVERWRITE ",
                "6 5 G 4 OVERWRITE ; CLEAR",
                "6 5 G 4 OVERWRITE\nCLEAR",
                "6 5 G 4  OVERWRITE",
                "6 5 G 4\tOVERWRITE",
                "6 5 G 4 OVERWRITE\0",
                "6 4 G 4 OVERWRITE",
                "6 6 G 4 OVERWRITE",
                "6 5 G 4",
                "6 5 G 4 COPY",
            ] {
                let command = format!("{verb} {body}");
                let reply = desk.line(&command).unwrap();
                assert!(
                    reply.starts_with(&format!("ERR {verb} #6 ")),
                    "{command:?}: {reply}"
                );
            }
            for tag in ["+1", "0", "01", "18446744073709551616"] {
                let reply = desk.line(&format!("{verb} {tag} 5 G 4 OVERWRITE")).unwrap();
                assert!(reply.starts_with(&format!("ERR {verb} #0 ")), "{reply}");
            }
        }
        assert_eq!(desk.revision, rev);
        assert_eq!(desk.journal.encode(), before);
        ok(desk, "POOLPLAN 18446744073709551615 $ G 4 OVERWRITE");
        ok(desk, "PROGEDIT $ PROGMUTE ON");
        let muted = desk.journal.encode();
        for verb in ["POOLPLAN", "POOLSTORE"] {
            let now = desk.revision;
            let stale = desk.line(&format!("{verb} 6 {rev} G 4 OVERWRITE")).unwrap();
            assert!(stale.contains("révision périmée"), "{stale}");
            let denied = desk.line(&format!("{verb} 6 {now} G 4 OVERWRITE")).unwrap();
            assert!(denied.contains("Blind"), "{denied}");
            assert_eq!(desk.journal.encode(), muted);
        }
        ok(desk, "POOLSTORE 7 $ G 12");
        ok(desk, "PROGEDIT $ PROGMUTE OFF");
        ok(desk, "POOLSTORE 18446744073709551615 $ G 4 OVERWRITE");
        assert!(desk
            .journal
            .encode()
            .contains("PRESETLOT V:65533:ABS:R:20:25"));
    });
}

#[test]
fn new_playback_on_an_implied_emitter_cannot_slip_between_review_and_store() {
    test_editor::exercise(|desk, _| {
        edits(
            desk,
            "PATCH 3 1 10 RGB; SELECT 3; SET G 5000; STORE 2:1 0;
            CLEAR; SELECT 3; SET R 20; POOLSTORE 1 $ G 4; SET R 25",
        );
        let rev = desk.revision;
        let before = desk.journal.encode();
        let plan = ok(desk, "POOLPLAN 2 $ G 4 OVERWRITE");
        ok(desk, "GO 2:1");
        assert_eq!(desk.revision, rev);
        assert_eq!(ok(desk, "POOLPLAN 2 $ G 4 OVERWRITE"), plan);
        let err = desk
            .line(&format!("POOLSTORE 3 {rev} G 4 OVERWRITE"))
            .unwrap();
        assert!(
            err.starts_with("ERR POOLSTORE #3 ") && err.contains("G piloté"),
            "{err}"
        );
        assert_eq!(desk.journal.encode(), before);
        assert_eq!(desk.revision, rev);
        assert!(ok(desk, "TRACE 3 G").contains("owner=SEQ:2 value=5000"));
        ok(desk, "STOP 2");
        ok(desk, "POOLSTORE 4 $ G 4 OVERWRITE");
    });
}

#[test]
fn an_active_contact_survives_refused_store_undo_and_redo() {
    let mut s = Session::default();
    run(
        &mut s,
        "PATCH 3 1 10 RGB; PALETTE 4 RGB 100 10 0 0; SELECT 3;
        APPLYPALETTE 4; SET DIM 65535; STORE 2:1 0; ASSIGN 1:1 2:1; SET R 20; EXEC 1 FLASH 500",
    );
    let mut candidate = s.journal.stage_pool_color(4, true).unwrap();
    let before = s.encode();
    let after = candidate.encode();
    assert!(candidate
        .engine
        .check_pool_transition(&s.engine, 499)
        .unwrap_err()
        .contains("Flash"));
    assert_eq!(s.encode(), before);
    candidate
        .engine
        .check_pool_transition(&s.engine, 500)
        .unwrap();
    candidate.engine.inherit_live(&mut s.engine, 500);
    let mut s = candidate;
    s.engine
        .override_command("OVERRIDE 9 30 0 PARK R 32000", 30, 515)
        .unwrap();
    assert!(s.execute("UNDO", 520).unwrap_err().contains("maintiens"));
    assert_eq!(s.engine.frames(520)[&1][10], 125);
    assert_eq!(s.encode(), after);
    s.engine
        .override_command("OVERRIDE 10 30 1 CLEAR", 30, 525)
        .unwrap();
    s.execute("UNDO", 530).unwrap();
    assert_eq!(s.encode(), before);
    s.execute("EXEC 1 FLASH 500", 540).unwrap();
    assert!(s.execute("REDO", 1039).unwrap_err().contains("Flash"));
    assert_eq!(s.encode(), before);
    s.execute("REDO", 1040).unwrap();
    assert_eq!(s.encode(), after);
}
