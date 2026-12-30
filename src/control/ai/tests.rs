//! Replay the gap between the desk's observation and its gesture on a
//! simulated clock. No scheduler, external ports or real-time sleeps.
use crate::control::{Channel, Editor, Live, Ports, Reply, Request, Trigger};
use lanterne::{collaboration::Registry, journal_node, session::Session};
use std::{sync::mpsc, time::Instant};

fn apply(live: &mut Live, now: u64, line: &str) -> Reply {
    live.apply(Request::Line(line.to_owned()), now)
}

fn send(live: &mut Live, now: u64, line: &str) -> String {
    apply(live, now, line).unwrap_or_else(|e| panic!("{line}: {e}"))
}

fn show() -> Live {
    let mut live = Live::default();
    for line in [
        "PATCH 1 1 511 DIM16",
        "SELECT 1",
        "SET DIM 12345",
        "STORE 65535:0.125 0",
        "LINK 65535:0.125 MM 91",
        "SET DIM 23456",
        "STORE 65535:2.5 0",
        "LINK 65535:2.5 MM 92",
        "SET DIM 34567",
        "STORE 65535:9 0",
        "LINK 65535:9 MM 93",
        "STORE 42:7 0",
        "CLEAR",
        "ASSIGN 1:1 65535:0.125",
    ] {
        send(&mut live, 0, line);
    }
    live
}

fn frame(live: &Live, now: u64, level: u16) {
    let mut expected = [0; 512];
    expected[510..].copy_from_slice(&level.to_be_bytes());
    assert_eq!(live.engine.frames(now)[&1], expected);
}

fn reject(live: &mut Live, now: u64, line: &str) -> String {
    let revision = live.revision;
    let clock = live.engine.sequence_clock_exact(65535, now);
    let stamp = live.engine.transport_stamp(65535);
    let marker = live.engine.playback_marker();
    let before = live.engine.frames(now);
    let error = apply(live, now, line).expect_err(line);
    assert_eq!(live.revision, revision, "{line}");
    assert_eq!(
        live.engine.sequence_clock_exact(65535, now),
        clock,
        "{line}"
    );
    assert_eq!(live.engine.transport_stamp(65535), stamp, "{line}");
    assert_eq!(live.engine.playback_marker(), marker, "{line}");
    assert_eq!(live.engine.frames(now), before, "{line}");
    assert_eq!(live.engine.take_launch(), None, "{line}");
    assert_eq!(live.engine.take_mapper_cue(), None, "{line}");
    error
}

#[test]
fn same_revision_manual_follow_timecode_and_return_to_the_same_cue() {
    for change in [
        "NEXT 65535",
        "EXEC 1:1 GO",
        "STOP 65535;GO 65535:0.125",
        "HOLDSEQ 65535 ON;HOLDSEQ 65535 OFF",
        "RATESEQ 65535 200 1:0",
        "STOP ALL",
        "FOLLOW",
        "TC",
    ] {
        let mut live = show();
        match change {
            "FOLLOW" => {
                send(&mut live, 0, "FOLLOW 65535:0.125 100");
            }
            "TC" => {
                send(&mut live, 0, "TC ADD 100 65535:2.5");
                send(&mut live, 0, "TC PLAY");
            }
            _ => {}
        }
        let rev = live.revision;
        send(&mut live, 0, "GO 65535:0.125");
        assert_eq!(live.engine.take_launch(), Some((65535, 1)));
        assert_eq!(live.engine.take_mapper_cue(), Some(91));
        let status = send(&mut live, 1, "DESKVIEW 7 65535 42 TRANSPORT CUES3");
        assert!(status.contains(" 65535@RUNNING@0.125@2.5@"));
        assert!(status.ends_with(" transport=1,0"));
        if matches!(change, "FOLLOW" | "TC") {
            assert_eq!(live.engine.drive(100), [(65535, 1, Some(92))]);
        } else {
            for cmd in change.split(';') {
                send(&mut live, 100, cmd);
            }
            live.engine.take_launch();
            live.engine.take_mapper_cue();
        }
        assert_eq!(live.revision, rev);
        let level = match change {
            "NEXT 65535" | "FOLLOW" | "TC" => 23456,
            "STOP ALL" => 0,
            _ => 12345,
        };
        frame(&live, 100, level);
        for op in ["GO", "PAUSE", "OFF"] {
            let cmd = format!("AICONTROL 8 {rev} PLAYBACK 65535 {op} 1");
            assert_eq!(
                reject(&mut live, 100, &cmd),
                "lecture modifiée, relire lanterne_status",
                "{change}: {op}"
            );
        }
        let other = format!("AICONTROL 9 {rev} PLAYBACK 42 GO 0");
        if change == "STOP ALL" {
            reject(&mut live, 101, &other);
        } else {
            send(&mut live, 101, &other);
            assert_eq!(live.engine.take_launch(), Some((42, 1)));
        }
    }
}

#[test]
fn temporary_release_wins_even_when_the_guard_is_the_first_request_at_expiry() {
    let mut live = show();
    let rev = live.revision;
    let wing = send(&mut live, 0, "WING 11 WINGID 1 CUES3");
    let base: u64 = wing
        .split_once(" base=")
        .unwrap()
        .1
        .split_whitespace()
        .next()
        .unwrap()
        .parse()
        .unwrap();
    let down = format!("EXEC 1:1 TEMP 500 0 65535:0.125 0 {rev} {}", base + 1);
    send(&mut live, 0, &down);
    assert_eq!(live.engine.take_launch(), Some((65535, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(91));
    assert!(send(&mut live, 499, "DESKVIEW 7 65535 0 TRANSPORT CUES3").ends_with(" transport=1,0"));
    frame(&live, 499, 12345);
    let old = format!("AICONTROL 8 {rev} PLAYBACK 65535 GO 1");
    assert_eq!(
        apply(&mut live, 500, &old).unwrap_err(),
        "lecture modifiée, relire lanterne_status"
    );
    assert_eq!(live.engine.sheet_state_exact(65535), (2, None, "IDLE"));
    assert_eq!(live.engine.take_launch(), None);
    assert_eq!(live.engine.take_mapper_cue(), None);
    frame(&live, 500, 0);
    let fresh = format!("AICONTROL 9 {rev} PLAYBACK 65535 GO 2");
    send(&mut live, 501, &fresh);
    assert_eq!(live.engine.take_launch(), Some((65535, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(91));
    frame(&live, 501, 12345);
}

#[test]
fn strict_live_envelope_and_no_fallback_to_other_write_paths() {
    let mut live = show();
    let rev = live.revision;
    for op in [
        "PLAYBACK 65535 GO",
        "PLAYBACK 65535 GO -0",
        "PLAYBACK 65535 GO 00",
        "PLAYBACK 65535 GO 18446744073709551615",
        "PLAYBACK 65535 GO 18446744073709551616",
        "PLAYBACK 65535 GO 0 ; STOP ALL",
        "PLAYBACK 65535  GO 0",
        "PLAYBACK 65535 GO 0 CUES3",
        "PLAYBACK 65535 STOP 0",
        "PLAYBACK 65535 PAUSE 0",
        "PLAYBACK 1 OFF 0",
        "PLAYBACK 0 OFF 0",
        "PLAYBACK 65535:9 GO 0",
        "CLEAR",
    ] {
        reject(&mut live, 0, &format!("AICONTROL 9 {rev} {op}"));
    }
    let key = format!("AICONTROL 9 {rev} PLAYBACK 65535 GO 0");
    let mut session = Session::default();
    let before = session.encode();
    let mut registry = Registry::default();
    for op in ["OPEN", "GRANT 1 7 EDIT 120000"] {
        registry
            .master(&format!("COLLAB {op}"), &session.journal, 0, 0)
            .unwrap();
    }
    assert!(!journal_node::volatile(&key.split(' ').collect::<Vec<_>>()));
    assert!(Session::decode(&format!("LANTERNE 1\n{key}\nEND 1\n")).is_err());
    for cmd in [
        key.clone(),
        format!("MACRO 1 {key}"),
        format!("BATCH {key}"),
        format!("REMOTE BIND 1 7 NOTE 1 62 {key}"),
        format!("TC ADD 0 {key}"),
    ] {
        assert!(session.execute(&cmd, 0).is_err(), "{cmd}");
    }
    assert!(registry
        .peer(
            &format!("COLLAB PEER 1 7 1 SUBMIT 1 0 {key}"),
            &session.journal,
            0,
            0
        )
        .is_err());
    assert_eq!(session.encode(), before);
    send(&mut live, 1, "SELECT 1");
    assert!(reject(&mut live, 1, &key).contains("révision périmée"));
}

#[test]
fn video_failure_is_not_a_refusal_and_the_same_go_cannot_fire_twice() {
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
    let worker = std::thread::spawn(move || {
        let mut live = Live::default();
        let mut launches = Vec::new();
        while let Ok((request, response)) = requests.recv() {
            let quit = matches!(request, Request::Quit);
            let result = live.apply(request, 0);
            let event = live.engine.take_launch().and_then(|(sid, u)| {
                let video = live.engine.take_mapper_cue();
                launches.push((sid, u, video));
                // An expired receipt fails before any video output is attempted.
                video.map(|cue| Trigger {
                    id: 1,
                    cue,
                    issued: Instant::now(),
                    live: Default::default(),
                })
            });
            response.send((result, event)).unwrap();
            if quit {
                break;
            }
        }
        launches
    });
    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "SET DIM 1234",
        "STORE 2:0.001 0",
        "LINK 2:0.001 MM 91",
        "STORE 2:9 0",
        "CLEAR",
    ] {
        assert!(desk.line(line).unwrap().starts_with("OK "), "{line}");
    }
    let before = desk.journal.encode();
    let view = desk.line("DESKVIEW 5 2 0 CUES3").unwrap();
    assert_eq!(
        desk.line("DESKVIEW 5 2 0 TRANSPORT CUES3").unwrap(),
        format!("{view} transport=0,0")
    );
    let key = "AICONTROL 6 7 PLAYBACK 2 GO 0";
    assert_eq!(
        desk.line(key).unwrap(),
        "ERR AICONTROL #6 départ effectué, confirmation vidéo impossible"
    );
    assert_eq!(
        desk.line(key).unwrap(),
        "ERR AICONTROL #6 lecture modifiée, relire lanterne_status"
    );
    let active = desk.line("DESKVIEW 7 2 0 TRANSPORT CUES3").unwrap();
    assert!(active.contains(" 2@RUNNING@0.001@9@"));
    assert!(active.ends_with(" transport=1,0"));
    assert_eq!(
        desk.line("AICONTROL 8 7 PLAYBACK 2 GO 1").unwrap(),
        "OK AICONTROL #8 revision=7"
    );
    assert_eq!(desk.journal.encode(), before);
    assert!(desk.line("QUIT").is_none());
    assert_eq!(worker.join().unwrap(), [(2, 1, Some(91)), (2, 1, None)]);
}
