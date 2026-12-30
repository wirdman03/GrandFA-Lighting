//! Fake monotonic time and synthetic shows only.
use crate::{
    control::{cue_outputs::Instruction, Live, Reply, Request},
    midi_hub,
};
use lanterne::{
    collaboration::Registry,
    journal_node,
    session::{persistent, Session},
};
use std::{sync::mpsc, time::Instant};

fn apply(live: &mut Live, at: u64, line: &str) -> Reply {
    live.apply(Request::Line(line.to_owned()), at)
}

fn run(live: &mut Live, at: u64, line: &str) -> String {
    apply(live, at, line).unwrap_or_else(|err| panic!("{line}: {err}"))
}

fn reject(live: &mut Live, at: u64, line: &str) {
    let message = apply(live, at, line).expect_err(line);
    assert!(message.starts_with("LOADCUE #"), "{line}: {message}");
}

fn fixture() -> Live {
    let mut l = Live::default();
    // Make exact receipts reproducible without depending on the session id.
    l.load_cue.serial = 100;
    for cmd in [
        "PATCH 1 1 1 DIM=1+2,PAN=3+4",
        "SELECT 1",
        "SET DIM 60000",
        "SET PAN 31000",
        "STORE 2:1 1000",
        "LINK 2:1 MM 91",
        "CLEAR",
        "SELECT 1",
        "SET DIM 10000",
        "STORE 2:2 500 200",
        "LINK 2:2 MM 92",
        "STORE 3:1 0",
        "CLEAR",
    ] {
        run(&mut l, 0, cmd);
    }
    l
}

fn view(l: &mut Live, at: u64, sid: u16) -> u64 {
    let s = run(l, at, &format!("LOADCUE VIEW 4 {sid}"));
    assert!(s.starts_with(&format!("LOADCUE #4 VIEW seq={sid} ")));
    assert!(s.ends_with(&format!(" revision={}", l.revision)));
    let guard = s
        .split_once(" guard=")
        .unwrap()
        .1
        .split(' ')
        .next()
        .unwrap()
        .parse()
        .unwrap();
    assert_ne!(guard, 0);
    guard
}

fn prepare(l: &mut Live, at: u64, cue: u16) -> String {
    let guard = view(l, at, 2);
    let body = format!("{} 2:{cue} {guard}", l.revision);
    let reply = run(l, at, &format!("LOADCUE PREP 5 {body}"));
    assert!(reply.contains(&format!(" guard={guard} target=2:{cue} ticket={guard} ")));
    body
}

fn silent(l: &mut Live) {
    assert_eq!(l.engine.take_launch(), None);
    assert_eq!(l.engine.take_mapper_cue(), None);
}

fn consume(l: &mut Live, sid: u16, mm: Option<u32>) {
    assert_eq!(l.engine.take_launch(), Some((sid, 1)));
    assert_eq!(l.engine.take_mapper_cue(), mm);
    silent(l);
}

#[test]
fn review_has_no_effect_even_between_launch_and_notification_and_cancel_is_targeted() {
    let mut l = fixture();
    assert_eq!(l.revision, 13);
    let before = l.engine.frames(0);
    assert_eq!(
        run(&mut l, 0, "LOADCUE VIEW 2 65535"),
        "LOADCUE #2 VIEW seq=65535 live=- state=IDLE guard=101 target=- ticket=0 revision=13"
    );
    reject(&mut l, 0, "LOADCUE PREP 1 13 65535:1 101");
    assert_eq!(view(&mut l, 0, 2), 102);
    reject(&mut l, 0, "LOADCUE PREP 1 13 2:2 101");
    reject(&mut l, 0, "LOADCUE PREP 1 13 2:99 102");
    assert_eq!(l.engine.frames(0), before);
    silent(&mut l);
    run(&mut l, 0, "GO 2:1");
    let partial = l.engine.frames(400);
    let ticket = prepare(&mut l, 400, 2);
    assert_eq!(ticket, "13 2:2 103");
    assert_eq!(
        run(&mut l, 400, "LOADCUE VIEW 2 3"),
        "LOADCUE #2 VIEW seq=3 live=- state=IDLE guard=103 target=2:2 ticket=103 revision=13"
    );
    for cmd in [
        "LOADCUE PREP 1 13 2:1 103",
        "LOADCUE CANCEL 2 12 2:2 103",
        "LOADCUE FIRE 2 13 2:1 103",
        "LOADCUE FIRE 3 13 2:2 102",
        "LOADCUE CANCEL 4 13 3:2 103",
    ] {
        reject(&mut l, 400, cmd);
    }
    assert_eq!(view(&mut l, 400, 2), 103);
    assert_eq!(
        run(&mut l, 400, "LOADCUE CANCEL 8 13 2:2 103"),
        "LOADCUE #8 CANCEL seq=2 live=1 state=RUNNING guard=104 target=- ticket=0 revision=13"
    );
    assert_eq!(l.engine.frames(400), partial);
    assert_eq!(l.engine.playback_marker(), (1, 1));
    consume(&mut l, 2, Some(91));
    for op in ["PREP", "FIRE", "CANCEL"] {
        reject(&mut l, 400, &format!("LOADCUE {op} 7 {ticket}"));
    }
    let next = prepare(&mut l, 400, 2);
    assert_ne!(ticket, next);
    reject(&mut l, 400, &format!("LOADCUE CANCEL 9 {ticket}"));
    assert_eq!(view(&mut l, 400, 2), 104);
    assert_eq!(l.revision, 13);
    silent(&mut l);
}

#[test]
fn firing_once_is_ordinary_go_with_tracking_relative_clocks_hold_and_other_sequences() {
    let mut a = fixture();
    let mut b = fixture();
    for live in [&mut a, &mut b] {
        for line in [
            "PATTERN 9 REL -10000:0:500 10000:0:500",
            "SELECT 1",
            "PHASER DIM 10000 50000 1000 50 0 0 SMOOTH",
            "CYCLE DIM 9 0 0 FREE REL",
            "STORE 2:3 600 50",
            "LINK 2:3 MM 93",
            "CLEAR",
            "GO 2:1",
        ] {
            run(live, 0, line);
        }
        consume(live, 2, Some(91));
        run(live, 300, "RATESEQ 2 125 1:0");
        run(live, 400, "HOLDSEQ 2 ON");
    }
    let proof = prepare(&mut a, 500, 3);
    assert!(run(&mut a, 500, "LOADCUE VIEW 22 2").contains(" live=1 state=HELD "));
    let revision = a.revision;
    let frozen = b.engine.frames(400);
    assert_eq!(a.engine.frames(900), frozen);
    for live in [&mut a, &mut b] {
        run(live, 1000, "GO 3:1");
        consume(live, 3, None);
    }
    let response = run(&mut a, 1500, &format!("LOADCUE FIRE 9 {proof}"));
    assert_eq!(response,format!("LOADCUE #9 FIRE seq=2 live=3 state=RUNNING guard=102 target=- ticket=0 revision={revision}"));
    run(&mut b, 1500, "GO 2:3");
    consume(&mut a, 2, Some(93));
    consume(&mut b, 2, Some(93));
    reject(&mut a, 1500, &format!("LOADCUE FIRE 9 {proof}"));
    silent(&mut a);
    assert_eq!(a.engine.playback_marker(), (3, 2));
    assert_eq!(a.revision, revision);
    for t in [1500, 1540, 1625, 2000, 2160, 2333, 2900, 5900] {
        assert_eq!(a.engine.frames(t), b.engine.frames(t), "{t}");
        assert_eq!(
            run(&mut a, t, "RATEVIEW 2 8"),
            run(&mut b, t, "RATEVIEW 2 8")
        );
    }
    assert!(run(&mut a, 5900, "RATEVIEW 2 8").contains("rate=125 "));
    let data = a.engine.frames(5900)[&1];
    assert_eq!(u16::from_be_bytes([data[2], data[3]]), 31000);
    assert_ne!(a.engine.frames(5900), a.engine.frames(6100));
}

#[test]
fn concurrent_manual_or_remote_launch_stop_and_even_aba_transitions_consume_the_guard() {
    for intervention in [
        "GO 2:1",
        "GO 2:2",
        "NEXT 2",
        "EXEC 1 GO",
        "MM GO 2:2 97",
        "REMOTE IN 7 MIDI 903C7F",
        "STOP 2 100",
        "STOP ALL",
        "HOLDSEQ 2 ON;HOLDSEQ 2 OFF",
        "RATESEQ 2 120 1:0;RATESEQ 2 100 1:2",
        "RELEASE",
        "RELEASE   ",
        "LABEL CUE 2:2 41",
    ] {
        let mut l = fixture();
        run(&mut l, 0, "ASSIGN 1:1 2:2");
        run(&mut l, 0, "REMOTE BIND 1 7 NOTE 1 60 GO 2:2");
        run(&mut l, 0, "GO 2:1");
        consume(&mut l, 2, Some(91));
        let old = prepare(&mut l, 30, 2);
        for cmd in intervention.split(';') {
            run(&mut l, 50, cmd);
        }
        let sample = l.engine.frames(70);
        let marker = l.engine.playback_marker();
        reject(&mut l, 70, &format!("LOADCUE FIRE 8 {old}"));
        let report = run(&mut l, 70, "LOADCUE VIEW 4 2");
        assert!(
            report.contains("guard=102 target=- ticket=0"),
            "{intervention}: {report}"
        );
        assert_eq!(l.engine.frames(70), sample);
        assert_eq!(l.engine.playback_marker(), marker);
    }
    for operation in ["STOP 2", "GO 2:1;STOP 2", "STOP ALL", "RELEASE"] {
        let mut l = fixture();
        let old = view(&mut l, 0, 2);
        for cmd in operation.split(';') {
            run(&mut l, 1, cmd);
        }
        reject(&mut l, 1, &format!("LOADCUE PREP 1 13 2:1 {old}"));
        assert!(!l.engine.playing(2));
        assert_ne!(view(&mut l, 2, 2), old);
    }
}

#[test]
fn follow_and_timecode_advance_independently_without_consuming_a_prepared_launch() {
    for automatic in [false, true] {
        let mut l = fixture();
        if automatic {
            run(&mut l, 0, "TC ADD 1200 2:2");
            run(&mut l, 0, "TC PLAY");
        } else {
            run(&mut l, 0, "FOLLOW 2:1 200");
            run(&mut l, 0, "GO 2:1");
            consume(&mut l, 2, Some(91));
        }
        let old = prepare(&mut l, 100, 1);
        assert!(l.engine.drive(1199).is_empty());
        assert_eq!(view(&mut l, 1199, 2), 101);
        assert_eq!(l.engine.drive(1200), [(2, 1, Some(92))]);
        reject(&mut l, 1200, &format!("LOADCUE FIRE 8 {old}"));
        assert_eq!(l.engine.sheet_state(2).1, Some(2));
        assert_eq!(view(&mut l, 1200, 2), 102);
        assert!(l.engine.drive(1201).is_empty());
        silent(&mut l);
    }
}

#[test]
fn no_admission_from_macros_replicas_collaborators_or_controls() {
    let mut show = Session::default();
    let mut registry = Registry::default();
    for op in ["OPEN", "GRANT 1 7 EDIT 120000"] {
        registry
            .master(&format!("COLLAB {op}"), &show.journal, 0, 0)
            .unwrap();
    }
    let original = show.encode();
    for action in [
        "VIEW 1 2",
        "PREP 2 0 2:1 7",
        "FIRE 3 0 2:1 7",
        "CANCEL 4 0 2:1 7",
    ] {
        let cmd = format!("LOADCUE {action}");
        assert!(!persistent(&cmd));
        let terms = cmd.split_ascii_whitespace().collect::<Vec<_>>();
        assert!(!journal_node::volatile(&terms));
        for line in [
            cmd.clone(),
            format!("MACRO 1 {cmd}"),
            format!("BATCH {cmd}"),
            format!("REMOTE BIND 1 7 NOTE 1 62 {cmd}"),
        ] {
            assert!(show.execute(&line, 0).is_err(), "{line}");
        }
        assert!(Session::decode(&format!("LANTERNE 1\n{cmd}\nEND 1\n")).is_err());
        for attempt in [cmd.clone(), format!("SUBMIT 1 0 {cmd}")] {
            assert!(registry
                .peer(&format!("COLLAB PEER 1 7 1 {attempt}"), &show.journal, 0, 0)
                .is_err());
        }
    }
    assert_eq!(show.encode(), original);
    assert_eq!(show.engine.playback_marker(), (0, 0));
}

#[test]
fn malformed_edits_and_failed_controls_do_not_destroy_or_replace_a_valid_ticket() {
    let mut l = fixture();
    let old = prepare(&mut l, 10, 2);
    for bad in [
        "LOADCUE",
        "LOADCUE FIRE",
        "LOADCUE VIEW 0 2",
        "LOADCUE VIEW 1 0",
        "LOADCUE VIEW 001 2",
        "LOADCUE VIEW  2",
        "LOADCUE VIEW 3 65536",
        "LOADCUE VIEW 18446744073709551616 2",
        "LOADCUE VIEW 7 2 X",
        "LOADCUE  FIRE 1 13 2:2 101",
        "LOADCUE FIRE  13 2:2 101",
        "LOADCUE FIRE 1 013 2:2 101",
        "LOADCUE FIRE 1 13 02:2 101",
        "LOADCUE FIRE 1 13 2:0 101",
        "LOADCUE FIRE 1 13 2 101",
        "LOADCUE FIRE 1 13 2:2 101 X",
        "LOADCUE FIRE 1 13 2:2 101\nGO 2:1",
        "LOADCUE FIRE 1 13 2:2 +101",
        "LOADCUE FIRE 1 13 2:2 0101",
        "LOADCUE CANCEL 1 13 2:2 0",
        "LOADCUE FIRE 1 13 2:2 18446744073709551616",
        "LOADCUE VIEW 7\t2",
    ] {
        reject(&mut l, 12, bad);
    }
    reject(
        &mut l,
        12,
        &format!("LOADCUE FIRE 5 13 2:2 101{}", "X".repeat(96)),
    );
    for cmd in [
        "GO 2:65535",
        "HOLDSEQ 2 ON",
        "PARTEDIT 12 1 TRACKING 2 OFF",
        "RATESEQ 2 10 0:0",
    ] {
        assert!(apply(&mut l, 12, cmd).is_err());
    }
    assert_eq!(view(&mut l, 12, 2), 101);
    silent(&mut l);
    run(&mut l, 20, &format!("LOADCUE FIRE 8 {old}"));
    consume(&mut l, 2, Some(92));
}

#[test]
fn render_boundary_replacement_keeps_live_only_when_requested_and_never_keeps_a_call() {
    for keep in [false, true] {
        let mut l = fixture();
        run(&mut l, 0, "GO 2:1");
        consume(&mut l, 2, Some(91));
        let old = prepare(&mut l, 20, 2);
        let (retire, rx) = mpsc::sync_channel(1);
        l.apply(
            Request::Replace {
                revision: l.revision,
                next: fixture().engine,
                keep,
                retire,
            },
            21,
        )
        .unwrap();
        drop(rx.try_recv().unwrap());
        assert_eq!(l.revision, 14);
        assert_eq!(l.engine.playing(2), keep);
        reject(&mut l, 30, &format!("LOADCUE FIRE 9 {old}"));
        reject(&mut l, 30, "LOADCUE FIRE 9 14 2:2 101");
        assert_eq!(view(&mut l, 30, 2), 102);
        silent(&mut l);
    }
}

#[test]
fn a_prepared_midi_cue_is_silent_until_fire_and_requires_an_independent_output_lease() {
    let mut l = fixture();
    run(&mut l, 0, "MCSET 2:2 1 7 CC 16 119 127");
    let (mut hub, _listener) = midi_hub::start();
    let (generation, rx) = hub.memory_output(7).unwrap();
    let first = prepare(&mut l, 0, 2);
    silent(&mut l);
    run(&mut l, 1, &format!("LOADCUE FIRE 10 {first}"));
    consume(&mut l, 2, Some(92));
    l.midi_cues.launch(&l.engine, 2, Instant::now());
    assert!(rx.try_recv().is_err());
    let (_, identity) = l.engine.active_midi_cue(2).unwrap();
    let arm = Instruction::Arm {
        revision: l.revision,
        port: 7,
        generation,
        lease: hub.lease(7, generation).unwrap(),
        selected: [((2, 2), (identity, "BF777F".into()))].into(),
    };
    l.apply(Request::MidiCue(arm), 2).unwrap();
    let second = prepare(&mut l, 3, 2);
    run(&mut l, 4, &format!("LOADCUE CANCEL 8 {second}"));
    silent(&mut l);
    assert!(rx.try_recv().is_err());
    let ticket = prepare(&mut l, 5, 2);
    assert!(rx.try_recv().is_err());
    run(&mut l, 6, &format!("LOADCUE FIRE 10 {ticket}"));
    consume(&mut l, 2, Some(92));
    l.midi_cues.launch(&l.engine, 2, Instant::now());
    assert_eq!(rx.try_recv().unwrap(), [0xBF, 119, 127]);
    reject(&mut l, 7, &format!("LOADCUE FIRE 10 {ticket}"));
    silent(&mut l);
    assert!(rx.try_recv().is_err());
}

#[test]
fn maximum_canonical_fields_and_exhaustion_never_reuse_a_guard() {
    let mut l = fixture();
    run(&mut l, 0, "SELECT 1");
    run(&mut l, 0, "SET DIM 1100");
    run(&mut l, 0, "STORE 65535:65535 0");
    run(&mut l, 0, "CLEAR");
    l.revision = u64::MAX;
    l.load_cue.serial = u64::MAX - 2;
    let max = u64::MAX;
    let guard = view(&mut l, 1, 65535);
    assert_eq!(guard, max - 1);
    let tail = format!("{max} {max} 65535:65535 {guard}");
    let answer = run(&mut l, 2, &format!("LOADCUE PREP {tail}"));
    assert!(answer.len() < 192);
    assert!(answer.contains(&format!("target=65535:65535 ticket={guard}")));
    run(&mut l, 3, &format!("LOADCUE CANCEL {tail}"));
    assert_eq!(view(&mut l, 4, 65535), max);
    reject(
        &mut l,
        5,
        &format!("LOADCUE PREP 1 {max} 65535:65535 {max}"),
    );
    run(&mut l, 5, "RELEASE");
    reject(&mut l, 6, "LOADCUE VIEW 1 65535");
    assert_eq!(l.load_cue.serial, max);
    assert_eq!(l.engine.playback_marker(), (0, 0));
}

#[test]
fn disconnect_and_reattach_through_the_actual_editor_forget_the_previous_operator() {
    use crate::control::{Channel, Editor, Ports};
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
        live.load_cue.serial = 300;
        while let Ok((request, response)) = requests.recv() {
            let quit = matches!(request, Request::Quit);
            let result = live.apply(request, 100);
            silent(&mut live);
            response.send((result, None)).unwrap();
            if quit {
                break;
            }
        }
        live.engine.playback_marker()
    });
    for line in [
        "PATCH 1 1 1 DIM",
        "SELECT 1",
        "SET DIM 4444",
        "STORE 2:1 0",
        "CLEAR",
    ] {
        desk.process(line).unwrap();
    }
    let original = desk.journal.encode();
    assert!(desk
        .process("LOADCUE VIEW 1 2")
        .unwrap()
        .contains("guard=301 target=-"));
    desk.process("LOADCUE PREP 2 5 2:1 301").unwrap();
    desk.disconnect();
    assert!(desk.process("LOADCUE FIRE 3 5 2:1 301").is_err());
    assert!(desk.process("LOADCUE PREP 4 5 2:1 301").is_err());
    assert_eq!(
        desk.process("LOADCUE VIEW 5 2").unwrap(),
        "LOADCUE #5 VIEW seq=2 live=- state=IDLE guard=302 target=- ticket=0 revision=5"
    );
    desk.process("LOADCUE PREP 6 5 2:1 302").unwrap();
    assert!(desk.process("LOADCUE CANCEL 7 5 2:1 301").is_err());
    desk.process("LOADCUE CANCEL 8 5 2:1 302").unwrap();
    assert_eq!(desk.journal.encode(), original);
    assert_eq!(desk.revision, 5);
    assert!(desk.line("QUIT").is_none());
    assert_eq!(render.join().unwrap(), (0, 0));
}

#[test]
fn fast_cut_uses_no_preparation_and_invalidates_only_the_moved_transport() {
    let mut live = fixture();
    let revision = live.revision;
    let old = prepare(&mut live, 0, 2);
    for invalid in [
        "FAST GO 2:1.1",
        "FAST BACK 2",
        "FAST GO 1",
        "PROGEDIT 13 FAST NEXT 2",
    ] {
        assert!(apply(&mut live, 5, invalid).is_err(), "{invalid}");
        silent(&mut live);
    }
    run(&mut live, 10, "FAST NEXT 3");
    consume(&mut live, 3, None);
    assert!(run(&mut live, 10, "LOADCUE VIEW 7 2").contains("target=2:2 ticket=101"));
    run(&mut live, 11, "STOP 3");
    assert_eq!(run(&mut live, 12, "FAST NEXT 2"), "FAST NEXT 2");
    consume(&mut live, 2, Some(91));
    assert_eq!(live.revision, revision);
    assert_eq!(live.engine.sequence_clock(2, 12).transition_ms, 0);
    let frame = live.engine.frames(12);
    assert_eq!(frame[&1][..4], [0xea, 0x60, 0x79, 0x18]);
    reject(&mut live, 13, &format!("LOADCUE FIRE 11 {old}"));
    assert_eq!(live.engine.frames(13), frame);
    silent(&mut live);
    let next = prepare(&mut live, 14, 2);
    run(&mut live, 15, "FAST GO 2:1");
    consume(&mut live, 2, Some(91));
    reject(&mut live, 16, &format!("LOADCUE FIRE 12 {next}"));
    assert_eq!(live.revision, revision);
    silent(&mut live);
}
