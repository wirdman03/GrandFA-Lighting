//! Simulated render time, exact wire replies, no port or external device.
use crate::control::{Channel, Editor, Live, Ports, Reply, Request, Trigger};
use lanterne::{
    collaboration::Registry,
    journal_node,
    session::{persistent, Session},
};
use std::{sync::mpsc, time::Instant};

fn apply(l: &mut Live, at: u64, line: &str) -> Reply {
    l.apply(Request::Line(line.into()), at)
}

fn send(l: &mut Live, at: u64, line: &str) -> String {
    apply(l, at, line).unwrap_or_else(|e| panic!("{line}: {e}"))
}

fn show() -> Live {
    let mut l = Live::default();
    l.fast.serial = 100;
    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "SET DIM 1234",
        "STORE 2:0.001 500 250",
        "LINK 2:0.001 MM 90",
        "SET DIM 54321",
        "STORE 2:8.125 2000 400",
        "LINK 2:8.125 MM 91",
        "SET DIM 45678",
        "STORE 2:65535 999 200",
        "LINK 2:65535 MM 92",
        "STORE 3:7 0",
        "CLEAR",
        "ASSIGN 1:16 2:8.125",
        "ASSIGN 1:17 2:8.125",
        "ASSIGN 2:16 3:7",
        "ASSIGN 1:1 3:7",
    ] {
        send(&mut l, 0, line);
    }
    assert_eq!(l.revision, 17);
    l
}

// Compose the second request as a client, using only the returned fields.
fn proof(report: &str) -> String {
    let fields: Vec<_> = report.split(' ').collect();
    let ["FASTVIEW", tag, op, pos, assigned, path, stamp, rev, ticket] = fields.as_slice() else {
        panic!("{report}");
    };
    format!(
        "FASTEXEC {} {op} {pos} {assigned} {path} {} {} {}",
        tag.strip_prefix('#').unwrap(),
        stamp.strip_prefix("stamp=").unwrap(),
        rev.strip_prefix("revision=").unwrap(),
        ticket.strip_prefix("ticket=").unwrap()
    )
}

fn idle(l: &mut Live) {
    assert_eq!(l.engine.take_launch(), None);
    assert_eq!(l.engine.take_mapper_cue(), None);
}

fn frame(l: &Live, at: u64, value: u16) {
    let mut expected = [0; 512];
    expected[..2].copy_from_slice(&value.to_be_bytes());
    assert_eq!(l.engine.frames(at)[&1], expected);
}

fn receipt(l: &mut Live, at: u64, level: u16, video: u32) {
    assert_eq!(l.engine.take_launch(), Some((2, 1)));
    assert_eq!(l.engine.take_mapper_cue(), Some(video));
    idle(l);
    frame(l, at, level);
    assert_eq!(l.engine.sequence_clock_exact(2, at).transition_ms, 0);
}

fn reject(l: &mut Live, at: u64, line: &str) {
    let serial = l.engine.playback_marker();
    let rev = l.revision;
    let sample = l.engine.frames(at);
    apply(l, at, line).expect_err(line);
    assert_eq!(l.engine.playback_marker(), serial, "{line}");
    assert_eq!(l.engine.frames(at), sample, "{line}");
    assert_eq!(l.revision, rev, "{line}");
    idle(l);
}

#[test]
fn absolute_column_idle_entry_actual_neighbors_and_goto_assignment_are_distinct() {
    let mut l = show();
    reject(&mut l, 0, "FASTVIEW 9 BACK 16");
    let report = send(&mut l, 1, "FASTVIEW 9 NEXT 16");
    assert_eq!(
        report,
        "FASTVIEW #9 NEXT 1:16 2:8.125 0:8.125 stamp=0 revision=17 ticket=101"
    );
    let start = proof(&report);
    assert_eq!(start, "FASTEXEC 9 NEXT 1:16 2:8.125 0:8.125 0 17 101");
    idle(&mut l);
    frame(&l, 1, 0);
    assert_eq!(send(&mut l, 2, &start), "FASTEXEC #9 NEXT 1:16 2:8.125");
    receipt(&mut l, 2, 54321, 91);
    reject(&mut l, 2, &start);
    let next = proof(&send(&mut l, 3, "FASTVIEW 10 NEXT 1:16"));
    assert_eq!(next, "FASTEXEC 10 NEXT 1:16 2:8.125 8.125:65535 1 17 102");
    send(&mut l, 3, &next);
    receipt(&mut l, 3, 45678, 92);
    reject(&mut l, 3, "FASTVIEW 11 NEXT 16");
    let go = proof(&send(&mut l, 4, "FASTVIEW 12 GO 16"));
    assert!(go.contains(" 65535:8.125 "));
    send(&mut l, 5, &go);
    receipt(&mut l, 5, 54321, 91);
    send(&mut l, 10, "HOLDSEQ 2 ON");
    let back = proof(&send(&mut l, 11, "FASTVIEW 13 BACK 16"));
    assert!(back.contains(" 8.125:0.001 "));
    send(&mut l, 12, &back);
    receipt(&mut l, 12, 1234, 90);
    assert_eq!(l.engine.sheet_state_exact(2).2, "RUNNING");
    reject(&mut l, 12, "FASTVIEW 14 BACK 16");
    assert_eq!(l.revision, 17);
    send(&mut l, 13, "EXEC 1:16 GO");
    assert_eq!(l.engine.sequence_clock_exact(2, 13).transition_ms, 2400);
    frame(&l, 13, 1234);
}

#[test]
fn every_field_including_position_and_fraction_is_bound_to_the_ticket() {
    let mut l = show();
    for (from, to) in [
        (" NEXT ", " GO "),
        (" 1:16 ", " 1:17 "),
        (" 1:16 ", " 16 "),
        (" 1:16 ", " 2:16 "),
        (" 2:8.125 ", " 2:8.12 "),
        (" 0:8.125 ", " 0:65535 "),
        (" 0:8.125 ", " 8.125:8.125 "),
        (" 0 17 ", " 1 17 "),
        (" 0 17 ", " 0 18 "),
        (" 0 17 ", " 0 017 "),
        (" NEXT ", "  NEXT "),
        (" NEXT ", " NEXT\t"),
    ] {
        let key = proof(&send(&mut l, 2, "FASTVIEW 9 NEXT 16"));
        let bad = key.replace(from, to);
        assert_ne!(bad, key);
        reject(&mut l, 3, &bad);
        reject(&mut l, 3, &key);
    }
    let key = proof(&send(&mut l, 4, "FASTVIEW 5 GO 1:16"));
    let other = proof(&send(&mut l, 4, "FASTVIEW 6 GO 1:17"));
    reject(&mut l, 4, &key.replace(" 5 GO", " 6 GO"));
    send(&mut l, 4, &key);
    receipt(&mut l, 4, 54321, 91);
    reject(&mut l, 4, &other);
    reject(&mut l, 4, &key);
}

#[test]
fn latest_per_tag_age_capacity_and_exhaustion_are_strict() {
    let mut l = show();
    let old = proof(&send(&mut l, 10, "FASTVIEW 7 NEXT 16"));
    let current = proof(&send(&mut l, 11, "FASTVIEW 7 GO 16"));
    reject(&mut l, 12, &old);
    reject(&mut l, 3011, &current);
    let backwards = proof(&send(&mut l, 3012, "FASTVIEW 8 GO 16"));
    reject(&mut l, 3011, &backwards);
    reject(&mut l, 3013, &backwards);
    let keys: Vec<_> = (1..=17)
        .map(|tag| proof(&send(&mut l, 3014, &format!("FASTVIEW {tag} NEXT 16"))))
        .collect();
    assert_eq!(l.fast.open.len(), 16);
    reject(&mut l, 3014, &keys[0]);
    send(&mut l, 6013, &keys[1]);
    receipt(&mut l, 6013, 54321, 91);
    // At exhaustion never reuse an old value, even after invalidation.
    l.fast.serial = u64::MAX - 1;
    let last = proof(&send(&mut l, u64::MAX - 1, "FASTVIEW 55 GO 16"));
    assert!(last.ends_with(" 18446744073709551615"));
    reject(&mut l, u64::MAX, "FASTVIEW 56 GO 16");
    send(&mut l, u64::MAX, &last);
    receipt(&mut l, u64::MAX, 54321, 91);
    reject(&mut l, u64::MAX, &last);
}

#[test]
fn page_assignment_revision_emergency_or_engine_replacement_retire_old_readings() {
    for change in [
        "PAGE 2",
        "PAGE 2;PAGE 1",
        "PAGE 1",
        "ASSIGN 1:16 2:8.125",
        "ASSIGN 1:16 3:7;ASSIGN 1:16 2:8.125",
        "UNASSIGN 1:16;ASSIGN 1:16 2:8.125",
        "MOVECUE 2:8.125 2:1;MOVECUE 2:1 2:8.125",
        "SELECT 1",
        "RELEASE",
        "STOP ALL",
        "STOP 2",
    ] {
        let mut l = show();
        let key = proof(&send(&mut l, 1, "FASTVIEW 2 NEXT 16"));
        for line in change.split(';') {
            send(&mut l, 2, line);
        }
        reject(&mut l, 3, &key);
        frame(&l, 3, 0);
    }
    for keep in [true, false] {
        let mut l = show();
        let key = proof(&send(&mut l, 1, "FASTVIEW 2 NEXT 16"));
        let (retire, rx) = mpsc::sync_channel(1);
        l.apply(
            Request::Replace {
                next: show().engine,
                revision: l.revision,
                keep,
                retire,
            },
            2,
        )
        .unwrap();
        drop(rx.try_recv().unwrap());
        reject(&mut l, 3, &key);
    }
}

#[test]
fn same_cue_relaunch_rate_hold_follow_and_timecode_invalidate_only_their_transport() {
    for change in [
        "FAST GO 2:8.125",
        "STOP 2;GO 2:8.125",
        "HOLDSEQ 2 ON;HOLDSEQ 2 OFF",
        "RATESEQ 2 200 1:0",
        "FOLLOW",
        "TC",
    ] {
        let mut l = show();
        match change {
            "FOLLOW" => {
                send(&mut l, 0, "FOLLOW 2:8.125 100");
            }
            "TC" => {
                send(&mut l, 0, "TC ADD 100 2:8.125");
                send(&mut l, 0, "TC PLAY");
            }
            _ => {}
        }
        send(&mut l, 0, "FAST GO 2:8.125");
        receipt(&mut l, 0, 54321, 91);
        let key = proof(&send(&mut l, 1, "FASTVIEW 14 GO 16"));
        let unrelated = proof(&send(&mut l, 1, "FASTVIEW 15 NEXT 1"));
        if matches!(change, "FOLLOW" | "TC") {
            assert_eq!(l.engine.drive(110).len(), 1);
        } else {
            for line in change.split(';') {
                send(&mut l, 110, line);
            }
        }
        l.engine.take_launch();
        l.engine.take_mapper_cue();
        reject(&mut l, 111, &key);
        assert_eq!(send(&mut l, 111, &unrelated), "FASTEXEC #15 NEXT 1:1 3:7");
    }
}

#[test]
fn invalid_arguments_and_other_ticket_families_never_redirect_a_cut() {
    let mut l = show();
    for line in [
        "FASTVIEW 0 NEXT 16",
        "FASTVIEW 01 NEXT 16",
        "FASTVIEW 18446744073709551616 NEXT 16",
        "FASTVIEW 1 NEXT 1:0",
        "FASTVIEW 1 NEXT +16",
        "FASTVIEW 1 NEXT 01:16",
        "FASTVIEW 1 NEXT 1:016",
        "FASTVIEW 1 NEXT 1:65536",
        "FASTVIEW 1 NEXT 2:16",
        "FASTVIEW 1 NEXT 16.0",
        "FASTVIEW 1 NEXT  16",
        "FASTVIEW 1 NEXT 16 CUES3",
        "FASTVIEW 1 NEXT 16 17",
        "FASTVIEW 1 NEXT 1:16;STOP ALL",
        "FASTVIEW 1\tNEXT 16",
        "FASTVIEW 1 NEXT 16\nGO 3:7",
        "FASTVIEW 1 PAGE 1",
        "FASTVIEW 1 GO 16 8.125",
        "FASTVIEW 1 GO 101",
        "FASTVIEW 1 GO 201",
        "FASTVIEW 1 GO 301",
        "FASTVIEW 1 GO 401",
        "FASTEXEC 1 GO 1:16 2:8.125 0:8.125 0 17 101",
        "EXEC 1:16 FASTNEXT",
        "EXEC 1:16 FASTGO 2:8.125 17 101",
        "PROGEDIT 17 FASTVIEW 1 NEXT 16",
    ] {
        reject(&mut l, 1, line);
    }
    reject(&mut l, 1, &format!("FASTVIEW 1 NEXT 16{}", "0".repeat(150)));
    assert_eq!(l.fast.serial, 100);
    // Column 101 is addressable by its own assignment only.
    send(&mut l, 1, "ASSIGN 1:101 2:0.001");
    let report = send(&mut l, 2, "FASTVIEW 81 GO 101");
    assert_eq!(
        report,
        "FASTVIEW #81 GO 1:101 2:0.001 0:0.001 stamp=0 revision=18 ticket=101"
    );
    let key = proof(&report);
    let wing = send(&mut l, 3, "WING 90 WINGID 2 CUES3");
    assert!(wing.contains(" 16@2:8.125@"));
    let base: u64 = wing
        .split_once(" base=")
        .unwrap()
        .1
        .split_once(' ')
        .unwrap()
        .0
        .parse()
        .unwrap();
    reject(&mut l, 4, &key.replace(" 101", &format!(" {}", base + 1)));
    let page = send(&mut l, 4, "PLAYBACKS 91 WINGID 2 CUES3");
    assert!(page.contains(" S@16@2@8.125@"));
    send(&mut l, 5, &key);
    // Views neither fire nor absorb the pending launch.
    let pending = proof(&send(&mut l, 5, "FASTVIEW 82 NEXT 101"));
    assert!(pending.contains(" 0.001:8.125 "));
    receipt(&mut l, 5, 1234, 90);
    reject(
        &mut l,
        6,
        &format!("EXEC 1:16 NEXT 2:8.125 0:8.125 0 18 {}", base + 2),
    );
    send(&mut l, 7, &pending);
    receipt(&mut l, 7, 54321, 91);
}

#[test]
fn maximum_address_and_fractional_readings_fit_in_the_fixed_budget() {
    let mut l = show();
    for line in [
        "SELECT 1",
        "SET DIM 65300",
        "STORE 65535:9999.998 0",
        "STORE 65535:9999.999 9999",
        "CLEAR",
        "ASSIGN 65535:65535 65535:9999.999",
        "PAGE 65535",
        "GO 65535:9999.998",
    ] {
        send(&mut l, 0, line);
    }
    assert_eq!(l.engine.take_launch(), Some((65535, 1)));
    l.revision = u64::MAX;
    l.fast.serial = u64::MAX - 1;
    let report = send(&mut l, 1, "FASTVIEW 18446744073709551615 NEXT 65535:65535");
    let worst = report.replace("stamp=1 ", "stamp=18446744073709551614 ");
    assert_eq!(worst.len() + "OK ".len(), 168);
    assert_eq!(proof(&worst).len(), 142);
    assert_eq!(
        send(&mut l, 2, &proof(&report)),
        "FASTEXEC #18446744073709551615 NEXT 65535:65535 65535:9999.999"
    );
    assert_eq!(l.engine.take_launch(), Some((65535, 1)));
    frame(&l, 2, 65300);
    assert_eq!(l.engine.sequence_clock_exact(65535, 2).transition_ms, 0);
}

#[test]
fn local_ticket_is_not_a_durable_remote_or_peer_command() {
    let mut l = show();
    let view = "FASTVIEW 42 GO 16";
    let key = proof(&send(&mut l, 1, view));
    let mut s = Session::default();
    let mut registry = Registry::default();
    for op in ["OPEN", "GRANT 1 7 EDIT 120000"] {
        registry
            .master(&format!("COLLAB {op}"), &s.journal, 0, 0)
            .unwrap();
    }
    let old = s.encode();
    for cmd in [view, key.as_str()] {
        assert!(!persistent(cmd));
        assert!(!journal_node::volatile(
            &cmd.split_whitespace().collect::<Vec<_>>()
        ));
        assert!(Session::decode(&format!("LANTERNE 1\n{cmd}\nEND 1\n")).is_err());
        for line in [
            cmd.to_owned(),
            format!("MACRO 1 {cmd}"),
            format!("BATCH {cmd}"),
            format!("REMOTE BIND 1 7 NOTE 1 62 {cmd}"),
            format!("TC ADD 0 {cmd}"),
        ] {
            assert!(s.execute(&line, 0).is_err(), "{line}");
        }
        for op in [cmd.to_owned(), format!("SUBMIT 1 0 {cmd}")] {
            assert!(registry
                .peer(&format!("COLLAB PEER 1 7 1 {op}"), &s.journal, 0, 0)
                .is_err());
        }
    }
    assert_eq!(s.encode(), old);
    idle(&mut l);
}

// No real renderer or socket. A deliberately dead video receipt makes
// failure after the cut independent of wall time and scheduling.
#[test]
fn editor_correlates_wire_errors_disconnect_and_a_single_post_launch_failure() {
    let (tx, requests): (Channel, _) = mpsc::sync_channel(8);
    let clock = crate::cadence::Pacer::new();
    let (bridge, _outlet) = crate::bridge::start();
    let (midi, _listener) = crate::midi_hub::start();
    let (network, _link) = crate::net_dmx::start();
    let (sockets, _signals) = crate::telemetry::start();
    let mut desk = Editor::new(
        tx,
        clock.wake(),
        Default::default(),
        Default::default(),
        Ports {
            bridge,
            midi,
            network,
            sockets,
        },
    );
    let render = std::thread::spawn(move || {
        let mut live = Live::default();
        live.fast.serial = 100;
        let mut launches = Vec::new();
        while let Ok((request, response)) = requests.recv() {
            let quit = matches!(request, Request::Quit);
            let answer = live.apply(request, 10);
            let event = live.engine.take_launch().and_then(|(sequence, universe)| {
                let video = live.engine.take_mapper_cue();
                launches.push((sequence, universe, video));
                video.map(|cue| Trigger {
                    id: 1,
                    cue,
                    issued: Instant::now(),
                    live: Default::default(),
                })
            });
            response.send((answer, event)).unwrap();
            if quit {
                break;
            }
        }
        launches
    });

    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "SET DIM 11223",
        "STORE 2:8.125 2000",
        "LINK 2:8.125 MM 91",
        "STORE 2:9 2000",
        "CLEAR",
        "ASSIGN 1:16 2:8.125",
    ] {
        assert!(desk.line(line).unwrap().starts_with("OK "), "{line}");
    }
    let original = desk.journal.encode();
    assert!(desk
        .line("FASTVIEW 0 GO 16")
        .unwrap()
        .starts_with("ERR FASTVIEW #0 "));
    assert!(desk
        .line("FASTVIEW 56 GO 2:16")
        .unwrap()
        .starts_with("ERR FASTVIEW #56 "));
    let report = desk.line("fastview 57 next 16").unwrap();
    assert_eq!(
        report,
        "OK FASTVIEW #57 NEXT 1:16 2:8.125 0:8.125 stamp=0 revision=8 ticket=101"
    );
    let old = proof(report.strip_prefix("OK ").unwrap());
    desk.disconnect();
    assert!(desk.line(&old).unwrap().starts_with("ERR FASTEXEC #57 "));
    let cmd = proof(
        desk.line("FASTVIEW 58 GO 16")
            .unwrap()
            .strip_prefix("OK ")
            .unwrap(),
    );
    let error = desk.line(&cmd).unwrap();
    assert!(
        error.starts_with("ERR FASTEXEC #58 lecture appliquée, "),
        "{error}"
    );
    let retry = desk.line(&cmd).unwrap();
    assert!(retry.starts_with("ERR FASTEXEC #58 ") && !retry.contains("lecture appliquée"));
    let next = proof(
        desk.line("FASTVIEW 59 NEXT 1:16")
            .unwrap()
            .strip_prefix("OK ")
            .unwrap(),
    );
    assert!(next.contains(" 8.125:9 "));
    assert_eq!(desk.line(&next).unwrap(), "OK FASTEXEC #59 NEXT 1:16 2:9");
    assert_eq!(desk.journal.encode(), original);
    assert_eq!(desk.revision, 8);
    assert!(desk.line("QUIT").is_none());
    assert_eq!(render.join().unwrap(), [(2, 1, Some(91)), (2, 1, None)]);
}
