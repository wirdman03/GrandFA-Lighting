mod temp;
use crate::control::{Live, Reply, Request};

fn apply(live: &mut Live, cmd: &str) -> Reply {
    live.apply(Request::Line(cmd.into()), 10)
}

fn send(live: &mut Live, cmd: &str) -> String {
    apply(live, cmd).unwrap_or_else(|err| panic!("{cmd}: {err}"))
}

fn fixture() -> Live {
    let mut live = Live::default();
    for cmd in [
        "PATCH 1 1 1 DIM",
        "PATCH 2 1 2 DIM",
        "SELECT 1",
        "SET DIM 65535",
        "STORE 1:1 0",
        "LINK 1:1 MM 37",
        "SET DIM 38550",
        "STORE 1:2 0",
        "CLEAR",
        "SELECT 2",
        "SET DIM 65535",
        "STORE 2:1 0",
        "LINK 2:1 MM 83",
        "CLEAR",
        "ASSIGN 1:1 1:1",
        "ASSIGN 1:2 2:1",
        "ASSIGN 2:1 2:1",
        "FADER 2 32896",
    ] {
        send(&mut live, cmd);
    }
    live
}

fn block(live: &mut Live) -> u64 {
    let view = send(live, "WING 42");
    assert!(view.starts_with("WING #42 page="));
    assert!(view.ends_with(&format!(" revision={}", live.revision)));
    let base = view
        .split_once(" base=")
        .unwrap()
        .1
        .split(' ')
        .next()
        .unwrap()
        .parse::<u64>()
        .unwrap();
    assert_eq!(base & 65535, 0);
    assert!(base >= 1 << 63);
    base
}

fn no_launch(live: &mut Live) {
    assert_eq!(live.engine.take_launch(), None);
    assert_eq!(live.engine.take_mapper_cue(), None);
}

fn frame(live: &mut Live) -> [u8; 2] {
    live.engine.frames(10)[&1][..2].try_into().unwrap()
}

#[test]
fn stale_page_or_binding_never_redirects_a_gesture_even_if_new_sequence_is_live() {
    let mut live = fixture();
    let rev = live.revision;
    let old = block(&mut live);
    send(&mut live, "ASSIGN 1:1 2:1");
    send(&mut live, "GO 2:1");
    assert_eq!(live.engine.take_launch(), Some((2, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(83));
    let current = block(&mut live);
    let updated = live.revision;
    assert!(current > old);
    let mut offset = 0;
    for (base, revision, target, pos) in [
        (old, rev, "1:1", "1:1"),
        (current, updated, "1:1", "1:1"),
        (current, updated, "2:1", "2:1"),
        (current, rev, "2:1", "1:1"),
        (current, updated, "2:1", "1:3"),
    ] {
        for action in ["GO", "STOP", "FLASH 999", "SOLO 999", "MOVE 0"] {
            let extra = if action.starts_with("MOVE") {
                " 32896"
            } else {
                ""
            };
            offset += 1;
            let id = base + offset;
            let cmd = format!("EXEC {pos} {action} {target}{extra} {revision} {id}");
            let err = apply(&mut live, &cmd).unwrap_err();
            assert!(err.starts_with(&format!("EXEC #{id} ")), "{cmd} / {err}");
            no_launch(&mut live);
            assert_eq!(frame(&mut live), [0, 128]);
        }
    }
    // None of the rejected movements put a first sample below the target.
    let id = current + offset + 1;
    let cmd = format!("EXEC 1:1 MOVE 65535 2:1 32896 {updated} {id}");
    assert_eq!(send(&mut live, &cmd), format!("{cmd} captured=false"));
    assert_eq!(frame(&mut live), [0, 128]);
    let movement = format!("EXEC 1:1 MOVE 123 2:1 123 {updated} {}", id + 1);
    assert!(apply(&mut live, &movement).unwrap_err().contains("niveau"));
    let cmd = format!("EXEC 1:1 MOVE 16448 2:1 32896 {updated} {}", id + 2);
    assert_eq!(send(&mut live, &cmd), format!("{cmd} captured=true"));
    assert_eq!(frame(&mut live), [0, 64]);
    assert_eq!(updated, live.revision);
}

#[test]
fn only_successful_go_emits_one_video_request_and_stop_targets_the_sequence() {
    let mut live = fixture();
    let a = block(&mut live);
    let b = block(&mut live);
    let rev = live.revision;
    let go = format!("EXEC 1:1 GO 1:1 {rev} {}", a + 2);
    let another = format!("EXEC 1:2 GO 2:1 {rev} {}", b + 1);
    assert_eq!(send(&mut live, &go), go);
    assert_eq!(live.engine.take_launch(), Some((1, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(37));
    assert!(apply(&mut live, &go).is_err());
    assert!(apply(&mut live, &format!("EXEC 1:1 GO 1:1 {rev} {}", a + 1)).is_err());
    no_launch(&mut live);
    assert_eq!(send(&mut live, &another), another);
    assert_eq!(live.engine.take_launch(), Some((2, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(83));
    assert_eq!(frame(&mut live), [255, 128]);
    send(&mut live, "GO 1:2");
    assert_eq!(live.engine.take_launch(), Some((1, 1))); // séquence et univers
    assert!(send(&mut live, "SHEET 1").contains("live=2"));
    assert_eq!(frame(&mut live), [150, 128]);
    send(&mut live, &format!("EXEC 1:1 STOP 1:1 {rev} {}", a + 3));
    no_launch(&mut live);
    assert_eq!(frame(&mut live), [0, 128]);
    assert_eq!(rev, live.revision);
}

#[test]
fn release_is_owned_by_the_press_even_after_page_change_or_competing_ui() {
    let mut live = fixture();
    let a = block(&mut live) + 1;
    let b = block(&mut live) + 1;
    let rev = live.revision;
    send(&mut live, "EXEC 2 GO");
    live.engine.take_launch();
    live.engine.take_mapper_cue();
    send(&mut live, &format!("EXEC 1:1 FLASH 5000 1:1 {rev} {a}"));
    assert_eq!(frame(&mut live), [255, 128]);
    assert!(apply(&mut live, &format!("EXEC 1:1 SOLO 3000 2:1 {rev} {b}")).is_err());
    send(&mut live, &format!("EXEC 1:1 UP {b}"));
    assert_eq!(frame(&mut live), [255, 128]);
    send(
        &mut live,
        &format!("EXEC 1:1 SOLO 3000 1:1 {rev} {}", b + 1),
    );
    send(&mut live, &format!("EXEC 1:1 UP {a}"));
    assert_eq!(frame(&mut live), [255, 0]);
    send(&mut live, "PAGE 2");
    send(&mut live, &format!("EXEC 1:1 UP {}", b + 1));
    assert_eq!(frame(&mut live), [0, 128]);
    send(&mut live, "PAGE 1");
    send(&mut live, "EXEC 1 FLASH 4000");
    send(&mut live, &format!("EXEC 1:1 UP {}", b + 1));
    assert_eq!(frame(&mut live), [255, 128]);
    send(&mut live, "RELEASE");
    assert_eq!(frame(&mut live), [0, 128]);
    no_launch(&mut live);
}

#[test]
fn compare_and_assign_or_unassign_only_returns_the_canonical_statement() {
    let mut live = fixture();
    let a = block(&mut live);
    let b = block(&mut live);
    let rev = live.revision;
    for (i, op) in [
        "1:1 - 2:1",
        "1:1 1:1 1:1",
        "1:3 - 1:9",
        "1:3 - 2",
        "1:9 - 1:1",
        "2:1 2:1 -",
        "1:2 2:1 - GO 1",
        "1:1 1:1 - ; GO 2",
    ]
    .iter()
    .enumerate()
    {
        assert!(apply(
            &mut live,
            &format!("WINGEDIT {rev} {} {op}", a + i as u64 + 1)
        )
        .is_err());
        assert_eq!(live.revision, rev);
        no_launch(&mut live);
    }
    let cmd = format!("WINGEDIT {rev} {} 1:1 1:1 2:1", a + 20);
    assert_eq!(send(&mut live, &cmd), "ASSIGN 1:1 2:1");
    assert_eq!(live.revision, rev + 1);
    let stale = format!("WINGEDIT {rev} {} 1:1 1:1 -", b + 1);
    assert!(apply(&mut live, &stale).is_err());
    let c = block(&mut live);
    let wrong = format!("WINGEDIT {} {} 1:1 1:1 -", rev + 1, c + 1);
    assert!(apply(&mut live, &wrong).is_err());
    let clear = format!("WINGEDIT {} {} 1:1 2:1 -", rev + 1, c + 2);
    assert_eq!(send(&mut live, &clear), "UNASSIGN 1:1");
    let d = block(&mut live);
    let add = format!("WINGEDIT {} {} 1:1 - 1:1", rev + 2, d + 1);
    assert_eq!(send(&mut live, &add), "ASSIGN 1:1 1:1");
    assert_eq!(live.revision, rev + 3);
    no_launch(&mut live);
}

#[test]
fn aba_emergency_release_and_retired_blocks_cannot_rearm_old_buttons() {
    for intervening in [
        "ASSIGN 1:1 1:1",
        "ASSIGN 1:1 2:1;ASSIGN 1:1 1:1",
        "PAGE 2;PAGE 1",
        "STOP ALL",
        "RELEASE",
        "MOVECUE 1:1 1:3;MOVECUE 1:3 1:1",
    ] {
        let mut live = fixture();
        let rev = live.revision;
        let id = block(&mut live) + 1;
        for c in intervening.split(';') {
            send(&mut live, c);
        }
        assert!(apply(&mut live, &format!("EXEC 1:1 GO 1:1 {rev} {id}")).is_err());
        no_launch(&mut live);
        assert_eq!(frame(&mut live), [0, 0]);
        assert!(block(&mut live) > id);
    }
    let mut live = fixture();
    let rev = live.revision;
    let id = block(&mut live) + 1;
    for _ in 0..32 {
        block(&mut live);
    }
    assert!(apply(&mut live, &format!("EXEC 1:1 GO 1:1 {rev} {id}")).is_err());
    no_launch(&mut live);
    for bad in [
        "WING 00",
        "WING 0",
        "WING 1 1",
        "WING +1",
        "WING 18446744073709551616",
    ] {
        assert!(apply(&mut live, bad).is_err());
    }
    let a = block(&mut live);
    for (i, bad) in [
        "EXEC 1 GO 1:1",
        "EXEC 1:1 GO 1",
        "EXEC 01:01 GO 1:1",
        "EXEC 1:1 FLASH 5001 1:1",
        "EXEC 1:1 SOLO 0 1:1",
        "EXEC 1:1 STOP 200 1:1",
        "EXEC 1:1 GO  1:1",
        "EXEC 1:1 GO 1:1 ; GO 1",
    ]
    .iter()
    .enumerate()
    {
        assert!(apply(&mut live, &format!("{bad} {rev} {}", a + i as u64 + 1)).is_err());
        no_launch(&mut live);
    }
    send(&mut live, "EXEC 1:1 MOVE 65535 1:1 65535 500");
    assert_eq!(
        send(&mut live, "WING"),
        "WING page=1 1@1:1@65535@0 2@2:1@32896@0"
    );
}

fn window_block(live: &mut Live, wing: u16) -> u64 {
    let reply = send(live, &format!("WING 42 WINGID {wing}"));
    assert!(reply.starts_with(&format!("WING #42 wing={wing} page=")));
    reply
        .split_once(" base=")
        .unwrap()
        .1
        .split_once(' ')
        .unwrap()
        .0
        .parse()
        .unwrap()
}

#[test]
fn matching_page_target_and_revision_cannot_cross_the_ticket_window() {
    let mut live = fixture();
    for slot in [9, 15, 16, 30, 31, 65535] {
        send(&mut live, &format!("ASSIGN 1:{slot} 2:1"));
    }
    let rev = live.revision;
    let small = block(&mut live);
    let first = window_block(&mut live, 1);
    let second = window_block(&mut live, 2);
    let last = window_block(&mut live, 4369);
    for (i, (base, outside, inside)) in [
        (small, 9, 2),
        (first, 16, 15),
        (second, 15, 16),
        (second, 31, 30),
        (last, 30, 65535),
    ]
    .into_iter()
    .enumerate()
    {
        let base = base + i as u64 * 10;
        for (offset, op) in [
            "GO 2:1",
            "STOP 2:1",
            "SOLO 5000 2:1",
            "FLASH 5000 2:1",
            "MOVE 0 2:1 32896",
        ]
        .iter()
        .enumerate()
        {
            let id = base + offset as u64 + 1;
            let bad = format!("EXEC 1:{outside} {op} {rev} {id}");
            assert!(apply(&mut live, &bad)
                .unwrap_err()
                .contains("hors de la fenêtre"));
            let retry = format!("EXEC 1:{inside} {op} {rev} {id}");
            assert!(apply(&mut live, &retry).unwrap_err().contains("périmé"));
        }
        assert!(apply(&mut live, &format!("EXEC 1:{outside} UP {}", base + 6)).is_err());
        assert!(apply(
            &mut live,
            &format!("WINGEDIT {rev} {} 1:{outside} 2:1 -", base + 7)
        )
        .is_err());
        assert!(apply(
            &mut live,
            &format!("WINGEDIT {rev} {} 1:{inside} 2:1 -", base + 7)
        )
        .is_err());
        assert_eq!(rev, live.revision);
        assert_eq!(frame(&mut live), [0, 0]);
        no_launch(&mut live);
    }
    assert!(apply(
        &mut live,
        &format!("WINGEDIT {rev} {} 1:32 - 2:1", second + 90)
    )
    .is_err());
    // Rejected movements at the adjacent boundary never prime the fader.
    let cmd = format!("EXEC 1:16 MOVE 65535 2:1 32896 {rev} {}", second + 91);
    assert!(send(&mut live, &cmd).ends_with(" captured=false"));
    send(
        &mut live,
        &format!("EXEC 1:65535 GO 2:1 {rev} {}", last + 92),
    );
    assert_eq!(frame(&mut live), [0, 128]);
}

#[test]
fn passive_and_malformed_requests_do_not_steal_blocks_or_rearm_old_receipts() {
    let mut live = fixture();
    let first = window_block(&mut live, 2);
    let rev = live.revision;
    for n in 1..=40 {
        send(&mut live, &format!("PLAYBACKS {n} WINGID {n}"));
    }
    for suffix in [
        "0",
        "01",
        "4369 ",
        "4370",
        "65536",
        "+2",
        "2 GO",
        "2 WINGID 3",
    ] {
        for verb in ["PLAYBACKS", "WING"] {
            assert!(apply(&mut live, &format!("{verb} 7 WINGID {suffix}")).is_err());
        }
    }
    assert_eq!(block(&mut live), first + super::BLOCK);
    let shortened = format!("EXEC 1:2 MOVE 0 2:1 32896 {}", first + 1);
    assert!(apply(&mut live, &shortened).is_err());
    for _ in 0..30 {
        window_block(&mut live, 4369);
    }
    let result = format!("WINGEDIT {rev} {} 1:16 - 2:1", first + 2);
    assert_eq!(send(&mut live, &result), "ASSIGN 1:16 2:1");
    assert!(apply(&mut live, &shortened).is_err());
    assert!(send(
        &mut live,
        "EXEC 1:2 MOVE 65535 2:1 32896 18446744073709551615"
    )
    .ends_with(" captured=false"));
}

#[test]
fn retired_windows_can_only_release_their_original_still_owned_hold() {
    let mut live = fixture();
    send(&mut live, "ASSIGN 1:16 1:1");
    send(&mut live, "ASSIGN 2:16 2:1");
    let rev = live.revision;
    let a = window_block(&mut live, 2);
    send(
        &mut live,
        &format!("EXEC 1:16 FLASH 5000 1:1 {rev} {}", a + 1),
    );
    for index in 0..32 {
        if index % 2 == 0 {
            block(&mut live);
        } else {
            window_block(&mut live, 3);
        }
    }
    assert!(apply(&mut live, &format!("EXEC 1:16 GO 1:1 {rev} {}", a + 2)).is_err());
    send(&mut live, "PAGE 2");
    let b = window_block(&mut live, 2);
    send(
        &mut live,
        &format!("EXEC 2:16 FLASH 5000 2:1 {rev} {}", b + 1),
    );
    assert_eq!(frame(&mut live), [255, 255]);
    send(&mut live, &format!("EXEC 2:16 UP {}", a + 1));
    assert_eq!(frame(&mut live), [255, 255]);
    send(&mut live, &format!("EXEC 1:16 UP {}", a + 1));
    assert_eq!(frame(&mut live), [0, 255]);
    send(
        &mut live,
        &format!("EXEC 2:16 SOLO 5000 2:1 {rev} {}", b + 2),
    );
    send(&mut live, &format!("EXEC 2:16 UP {}", b + 1));
    assert_eq!(frame(&mut live), [0, 255]);
    send(&mut live, &format!("EXEC 2:16 UP {}", b + 2));
    assert_eq!(frame(&mut live), [0, 0]);
    no_launch(&mut live);
}

fn navigation() -> Live {
    let mut live = fixture();
    for cmd in [
        "ASSIGN 1:16 1:2",
        "ASSIGN 1:17 1:1",
        "ASSIGN 1:18 2:1",
        "ASSIGN 1:31 1:2",
    ] {
        send(&mut live, cmd);
    }
    live
}

#[test]
fn relative_navigation_is_scoped_to_the_observed_transport_and_destination() {
    let mut live = navigation();
    let rev = live.revision;
    let old = block(&mut live);
    let id = window_block(&mut live, 2);
    let outside = format!("EXEC 1:1 NEXT 1:1 0:1 0 {rev} {}", old + 1);
    assert!(apply(&mut live, &outside).is_err());
    for (index, bad) in [
        "1:31 NEXT 1:2 0:2 0",
        "1:16 NEXT 1:1 0:1 0",
        "1:16 NEXT 1:2 0:1 0",
        "1:16 NEXT 1:2 0:2 00",
        "1:16 NEXT 1:2 00:2 0",
        "1:16 BACK 1:2 0:1 0",
        "1:16 HOLD 1:2 0:0 0",
        "1:16 RESUME 1:2 0:0 0",
        "1:19 NEXT - 0:1 0",
    ]
    .iter()
    .enumerate()
    {
        let key = id + 1 + index as u64;
        assert!(apply(&mut live, &format!("EXEC {bad} {rev} {key}")).is_err());
        assert!(apply(&mut live, &format!("EXEC 1:16 NEXT 1:2 0:2 0 {rev} {key}")).is_err());
        no_launch(&mut live);
    }
    for command in [
        "EXEC 1:16 NEXT",
        "EXEC 1:16 BACK",
        "EXEC 1:16 HOLD",
        "EXEC 1:16 RESUME",
    ] {
        assert!(apply(&mut live, command).is_err());
    }
    assert_eq!(frame(&mut live), [0, 0]);
    let start = format!("EXEC 1:16 NEXT 1:2 0:2 0 {rev} {}", id + 10);
    assert_eq!(send(&mut live, &start), start);
    assert!(!lanterne::session::persistent(&start));
    assert!(apply(&mut live, &start).is_err());
    // Same sequence on another assignment, with an updated stamp but an old ticket.
    assert!(apply(
        &mut live,
        &format!("EXEC 1:17 BACK 1:1 2:1 1 {rev} {}", id + 11)
    )
    .is_err());
    assert_eq!(live.engine.take_launch(), Some((1, 1)));
    assert_eq!(live.engine.take_mapper_cue(), None);
    // Different sequence and a different ticket type, still independently usable.
    let review = send(&mut live, "LOADCUE VIEW 4 2");
    let guard = review
        .split_once(" guard=")
        .unwrap()
        .1
        .split_whitespace()
        .next()
        .unwrap();
    send(&mut live, &format!("LOADCUE PREP 5 {rev} 2:1 {guard}"));
    send(
        &mut live,
        &format!("EXEC 1:18 NEXT 2:1 0:1 0 {rev} {}", id + 12),
    );
    assert_eq!(live.engine.take_launch(), Some((2, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(83));
    assert!(apply(&mut live, &format!("LOADCUE FIRE 6 {rev} 2:1 {guard}")).is_err());
    let last = window_block(&mut live, 2);
    assert!(apply(
        &mut live,
        &format!("EXEC 1:16 NEXT 1:2 2:1 1 {rev} {}", last + 1)
    )
    .is_err());
    send(
        &mut live,
        &format!("EXEC 1:16 BACK 1:2 2:1 1 {rev} {}", last + 2),
    );
    assert_eq!(frame(&mut live), [255, 128]);
    assert_eq!(live.engine.take_launch(), Some((1, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(37));
    let first = window_block(&mut live, 2);
    assert!(apply(
        &mut live,
        &format!("EXEC 1:16 BACK 1:2 1:2 2 {rev} {}", first + 1)
    )
    .is_err());
    no_launch(&mut live);
    assert_eq!(rev, live.revision);
}

#[test]
fn explicit_hold_and_resume_cut_the_actual_fade_without_restarting_the_clock() {
    let mut live = navigation();
    send(&mut live, "CUE_TIME 1:1 1000 0");
    send(&mut live, "GO 1:1");
    live.engine.take_launch();
    live.engine.take_mapper_cue();
    let rev = live.revision;
    let id = window_block(&mut live, 2);
    let hold = format!("EXEC 1:16 HOLD 1:2 1:1 1 {rev} {}", id + 1);
    live.apply(Request::Line(hold.clone()), 260).unwrap();
    assert_eq!(live.engine.frames(1260)[&1][0], 64);
    assert_eq!(live.engine.sequence_clock(1, 1260).elapsed_ms, 250);
    assert!(live.apply(Request::Line(hold), 1260).is_err());
    let ready = window_block(&mut live, 2);
    for (i, invalid) in ["HOLD 1:2 1:1 2", "RESUME 1:2 1:2 2", "RESUME 1:2 1:1 1"]
        .iter()
        .enumerate()
    {
        let bad = format!("EXEC 1:16 {invalid} {rev} {}", ready + 1 + i as u64);
        assert!(live.apply(Request::Line(bad), 1260).is_err());
    }
    let resume = format!("EXEC 1:16 RESUME 1:2 1:1 2 {rev} {}", ready + 4);
    live.apply(Request::Line(resume), 1260).unwrap();
    assert_eq!(live.engine.frames(1510)[&1][0], 128);
    assert_eq!(live.engine.sequence_clock(1, 1510).elapsed_ms, 500);
    assert_eq!(live.engine.sequence_clock(1, 1510).order, 1);
    no_launch(&mut live);
}

#[test]
fn same_cue_aba_rate_follow_and_timecode_retire_only_stale_navigation() {
    for change in [
        "GO 1:1",
        "STOP 1;GO 1:1",
        "HOLDSEQ 1 ON;HOLDSEQ 1 OFF",
        "RATESEQ 1 150 1:0",
        "FOLLOW",
        "TC",
        "RELEASE",
        "PAGE 2;PAGE 1",
    ] {
        let mut live = navigation();
        if change == "FOLLOW" {
            send(&mut live, "FOLLOW 1:1 100");
        } else if change == "TC" {
            send(&mut live, "TC ADD 100 1:1");
            send(&mut live, "TC PLAY");
        }
        send(&mut live, "GO 1:1");
        let old = window_block(&mut live, 2);
        let rev = live.revision;
        if matches!(change, "FOLLOW" | "TC") {
            assert_eq!(live.engine.drive(120).len(), 1, "{change}");
        } else {
            for cmd in change.split(';') {
                send(&mut live, cmd);
            }
        }
        live.engine.take_launch();
        live.engine.take_mapper_cue();
        let now = live.engine.sheet_state(1);
        for (offset, stamp) in [1, now.0].into_iter().enumerate() {
            let active = now.1.unwrap();
            let cmd = format!(
                "EXEC 1:16 HOLD 1:2 {active}:{active} {stamp} {rev} {}",
                old + offset as u64 + 1
            );
            assert!(live.apply(Request::Line(cmd), 120).is_err(), "{change}");
            assert_eq!(live.engine.sheet_state(1), now);
            no_launch(&mut live);
        }
    }
}

#[test]
fn fader_round_trip_retires_the_old_strip_even_before_its_first_move() {
    for numbered in [false, true] {
        for primed in [false, true] {
            let mut live = fixture();
            for cmd in [
                "FADER 2 33026",
                "GO 2:1",
                "REMOTE BIND 2 42 CC 1 7 EXEC 2 MOVE",
            ] {
                send(&mut live, cmd);
            }
            let rev = live.revision;
            let base = if numbered {
                window_block(&mut live, 1)
            } else {
                block(&mut live)
            };
            let mut start = 0;
            let mut movement = |value, level| {
                start += 1;
                format!("EXEC 1:2 MOVE {value} 2:1 {level} {rev} {}", base + start)
            };
            if primed {
                assert!(send(&mut live, &movement(33026, 33026)).ends_with("captured=true"));
            }
            for data in ["B00700", "B0077F"] {
                send(&mut live, &format!("REMOTE IN 42 MIDI {data}"));
            }
            assert_eq!(frame(&mut live), [0, 255]);
            // Supplying the current value cannot revive the obsolete ticket.
            assert!(apply(&mut live, &movement(65535, 65535)).is_err());
            send(&mut live, "REMOTE IN 42 MIDI B00740");
            assert_eq!(frame(&mut live), [0, 129]);
            for value in [33026, 55000] {
                let err = apply(&mut live, &movement(value, 33026)).unwrap_err();
                assert!(err.ends_with("niveau exécuteur périmé"), "{err}");
                assert_eq!(frame(&mut live), [0, 129]);
            }
            assert_eq!(rev, live.revision);
            let next = block(&mut live);
            for (n, value) in [33026, 55000].into_iter().enumerate() {
                let cmd = format!(
                    "EXEC 1:2 MOVE {value} 2:1 33026 {rev} {}",
                    next + n as u64 + 1
                );
                assert!(send(&mut live, &cmd).ends_with("captured=true"));
            }
            assert_eq!(frame(&mut live), [0, 214]);
        }
    }
}

#[test]
fn pickup_samples_never_cross_ticket_or_legacy_boundaries() {
    let mut live = fixture();
    send(&mut live, "GO 2:1");
    let rev = live.revision;
    let first = block(&mut live);
    let other = window_block(&mut live, 1);
    let movement = |tag, value| format!("EXEC 1:2 MOVE {value} 2:1 32896 {rev} {tag}");
    for cmd in [
        movement(first + 1, 0),
        movement(other + 1, 65535),
        "EXEC 1:2 MOVE 0".to_owned(),
        movement(first + 2, 65535),
        "EXEC 1:2 MOVE 0 2:1 32896 77".to_owned(),
        movement(other + 2, 65535),
    ] {
        assert!(send(&mut live, &cmd).ends_with("captured=false"), "{cmd}");
        assert_eq!(frame(&mut live), [0, 128]);
    }
    assert!(send(&mut live, &movement(other + 3, 1000)).ends_with("captured=true"));
    assert_eq!(frame(&mut live), [0, 4]);
    assert!(apply(
        &mut live,
        &format!("EXEC 1:2 MOVE 1000 2:1 1000 {rev} {}", first + 3)
    )
    .is_err());
    // Same reading, different sequence. A global invalidation would be incorrect.
    let independent = format!("EXEC 1:1 MOVE 65535 1:1 65535 {rev} {}", first + 4);
    assert!(send(&mut live, &independent).ends_with("captured=true"));
}

#[test]
fn continuous_contact_survives_many_reads_but_stops_when_unused() {
    let mut live = fixture();
    send(&mut live, "GO 2:1");
    let rev = live.revision;
    let base = block(&mut live);
    let mut level = 32896;
    for n in 1..=80 {
        let _ = block(&mut live);
        let next = 32895 + n;
        let movement = format!("EXEC 1:2 MOVE {next} 2:1 {level} {rev} {}", base + n);
        assert!(send(&mut live, &movement).ends_with("captured=true"));
        level = next;
    }
    for _ in 0..32 {
        let _ = block(&mut live);
    }
    let movement = format!("EXEC 1:2 MOVE 65535 2:1 {level} {rev} {}", base + 81);
    assert!(apply(&mut live, &movement).is_err());
}

#[test]
fn same_level_contact_on_another_strip_retires_the_former_holder_only() {
    let mut live = fixture();
    send(&mut live, "ASSIGN 1:3 2:1");
    send(&mut live, "GO 2:1");
    let rev = live.revision;
    let base = block(&mut live);
    for (n, slot) in [2, 3].into_iter().enumerate() {
        let cmd = format!(
            "EXEC 1:{slot} MOVE 32896 2:1 32896 {rev} {}",
            base + n as u64 + 1
        );
        if n == 0 {
            assert!(send(&mut live, &cmd).ends_with("captured=true"));
        } else {
            assert!(apply(&mut live, &cmd)
                .unwrap_err()
                .ends_with("niveau exécuteur périmé"));
        }
    }
    let again = block(&mut live);
    assert!(send(
        &mut live,
        &format!("EXEC 1:3 MOVE 32896 2:1 32896 {rev} {}", again + 1)
    )
    .ends_with("captured=true"));
    assert!(apply(
        &mut live,
        &format!("EXEC 1:2 MOVE 55000 2:1 32896 {rev} {}", base + 3)
    )
    .is_err());
    assert_eq!(frame(&mut live), [0, 128]);
    let next = format!("EXEC 1:3 MOVE 55000 2:1 32896 {rev} {}", again + 2);
    assert!(send(&mut live, &next).ends_with("captured=true"));
    assert_eq!(frame(&mut live), [0, 214]);
}

#[test]
fn exact_remote_pickup_fences_prior_tickets_without_starving_new_ones() {
    let mut live = fixture();
    send(&mut live, "FADER 2 33026");
    send(&mut live, "GO 2:1");
    send(&mut live, "REMOTE BIND 2 42 CC 1 7 EXEC 2 MOVE");
    let rev = live.revision;
    let touch = |tag| format!("EXEC 1:2 MOVE 33026 2:1 33026 {rev} {tag}");
    let old = block(&mut live);
    send(&mut live, &touch(old + 1));
    send(&mut live, "REMOTE IN 42 MIDI B00740");
    assert!(apply(&mut live, &touch(old + 2)).is_err());
    let fresh = window_block(&mut live, 1);
    // The same device reporting an unchanged position is not a new takeover.
    for _ in 0..8 {
        send(&mut live, "REMOTE IN 42 MIDI B00740");
    }
    assert!(send(&mut live, &touch(fresh + 1)).ends_with("captured=true"));
    let move_now = format!("EXEC 1:2 MOVE 55000 2:1 33026 {rev} {}", fresh + 2);
    assert!(send(&mut live, &move_now).ends_with("captured=true"));
    send(&mut live, "REMOTE IN 42 MIDI B00700");
    assert_eq!(frame(&mut live), [0, 214]);
    // A source that has not picked up must not orphan the current local gesture.
    let next = format!("EXEC 1:2 MOVE 56000 2:1 55000 {rev} {}", fresh + 3);
    assert!(send(&mut live, &next).ends_with("captured=true"));
    assert_eq!(frame(&mut live), [0, 218]);
    assert_eq!(live.revision, rev);
}
