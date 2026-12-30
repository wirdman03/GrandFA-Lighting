//! Hold the writer on both sides of the real save, without waiting for a
//! physical disk fault. Exercise the editor's actual disconnect procedure.
use super::*;
use crate::control::test_editor::exercise_observed;
use lanterne::session::Session;
use std::{
    fs,
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

fn ok(editor: &mut Editor, command: &str) -> String {
    let result = editor.line(command).unwrap();
    assert!(result.starts_with("OK "), "{command}: {result}");
    result
}

#[test]
fn two_disconnects_and_a_redo_cannot_move_a_frozen_save_or_duplicate_a_go() {
    let last = Arc::new(Mutex::new(None));
    let latest = last.clone();
    exercise_observed(
        |editor, _| {
            let timeout = Duration::from_secs(10);
            let directory = std::env::temp_dir().join(format!(
                "lanterne-stalled-{}-{}",
                std::process::id(),
                history::serial()
            ));
            fs::create_dir(&directory).unwrap();
            let main = directory.join("show.journal");
            let previous = directory.join("show.journal.bak");
            let baseline = "LANTERNE 1\nEND 0\n";
            save(&main, baseline).unwrap();
            let initial = fs::read(&main).unwrap();
            for command in [
                "PATCH 1 1 511 DIM16",
                "SELECT 1",
                "SET DIM 40000",
                "STORE 1 0",
                "CLEAR",
                "GO 1",
            ] {
                ok(editor, command);
            }
            let identity = ok(editor, "LOCALID");
            let frozen = editor.journal.encode_for_disk().unwrap();
            assert_eq!(editor.revision, 5);
            let (signal, point) = mpsc::sync_channel(0);
            let (resume, gate) = mpsc::sync_channel(0);
            let destination = main.clone();
            let start = format!("LIVESAVE 1 START 1 {} 5", editor.live_save.ticket);
            // Simulate a lost START acknowledgement. Recover via STATUS only.
            editor
                .live_save_with(&start, move |data| {
                    signal.send(1).unwrap();
                    gate.recv_timeout(timeout).unwrap();
                    save(&destination, &data).unwrap();
                    signal.send(2).unwrap();
                    gate.recv_timeout(timeout).unwrap();
                    true
                })
                .unwrap();
            assert_eq!(point.recv_timeout(timeout).unwrap(), 1);
            let ticket = editor.live_save.ticket;
            let check = |level: u16| {
                let mut expected = [0; 512];
                expected[510..].copy_from_slice(&level.to_be_bytes());
                let (marker, actual) = last.lock().unwrap().unwrap();
                assert_eq!(marker, (1, 1));
                assert_eq!(actual, expected);
            };
            editor.disconnect();
            assert_eq!(ok(editor, "LOCALID"), identity);
            assert_eq!(
                ok(editor, "LIVESAVE 1 STATUS 2"),
                format!("OK LIVESAVE #2 ticket={ticket} state=WRITING revision=5 current=5")
            );
            check(40000);
            ok(editor, "FADER 1 32768");
            check(20000);
            ok(editor, "UNDO");
            check(40000);
            assert_eq!(fs::read(&main).unwrap(), initial);
            assert!(!previous.exists());
            resume.send(()).unwrap();
            assert_eq!(point.recv_timeout(timeout).unwrap(), 2);
            editor.disconnect();
            assert_eq!(ok(editor, "LOCALID"), identity);
            assert_eq!(Session::read(&main).unwrap().encode(), frozen);
            assert_eq!(fs::read(&previous).unwrap(), initial);
            assert_eq!(
                ok(editor, "LIVESAVE 1 STATUS 3"),
                format!("OK LIVESAVE #3 ticket={ticket} state=WRITING revision=5 current=7")
            );
            assert!(editor.line(&start).unwrap().ends_with(BUSY));
            ok(editor, "REDO");
            check(20000);
            assert!(ok(editor, "DESKVIEW 4 1 0").contains(" main=CHANGED "));
            resume.send(()).unwrap();
            let until = Instant::now() + timeout;
            loop {
                let line = ok(editor, "LIVESAVE 1 STATUS 5");
                if !line.contains("state=WRITING") {
                    assert_eq!(
                        line,
                        format!("OK LIVESAVE #5 ticket={ticket} state=SAVED revision=5 current=8")
                    );
                    break;
                }
                assert!(Instant::now() < until);
                thread::yield_now();
            }
            assert!(editor.line(&start).unwrap().ends_with(STALE));
            assert!(ok(editor, "DESKVIEW 6 1 0").contains(" main=CHANGED "));
            check(20000);
            assert_eq!(Session::read(&main).unwrap().encode(), frozen);
            assert_eq!(fs::read(&previous).unwrap(), initial);
            assert_eq!(
                editor
                    .journal
                    .encode_for_disk()
                    .unwrap()
                    .matches("FADER 1 32768")
                    .count(),
                1
            );
            fs::remove_dir_all(&directory).unwrap();
        },
        move |live, now| {
            *latest.lock().unwrap() = live
                .engine
                .frames(now)
                .get(&1)
                .map(|frame| (live.engine.playback_marker(), *frame));
        },
    );
}
