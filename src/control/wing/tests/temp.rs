//! Temp is a normal sequence run, guarded by the observed idle transport.
use super::*;

#[test]
fn release_arriving_before_its_press_cancels_that_contact_and_only_its_block() {
    for action in ["TEMP 5000 0 1:1 0", "FLASH 5000 1:1", "SOLO 5000 1:1"] {
        let mut live = fixture();
        let other = window_block(&mut live, 1) + 1;
        let tag = window_block(&mut live, 1) + 1;
        let rev = live.revision;
        let press = |id| format!("EXEC 1:1 {action} {rev} {id}");
        up(&mut live, 11, 1, tag);
        up(&mut live, 12, 1, tag);
        assert!(
            live.apply(Request::Line(press(tag)), 13).is_err(),
            "{action}"
        );
        no_launch(&mut live);
        assert_eq!(live.engine.frames(14)[&1][0], 0);
        line(&mut live, 15, &press(other));
        up(&mut live, 16, 1, tag);
        assert_eq!(live.engine.frames(17)[&1][0], 255);
        up(&mut live, 18, 1, other);
        assert_eq!(live.engine.frames(19)[&1][0], 0);
        line(&mut live, 20, &format!("EXEC 1:2 GO 2:1 {rev} {}", tag + 1));
        assert!(live.engine.playing(2));
    }
}

#[test]
fn temp_uses_the_same_priorities_and_every_sample_follows_the_live_lower_layer() {
    // Level and pan use opposite directions and are encoded in reverse byte order.
    // Higher HTP wins the first test while the most recent PAN is always LTP.
    for (base, temp, rank, start_dim, start_pan) in [
        ("HTP", "HTP", 100, 50000, 20000),
        ("HTP", "LTP", 100, 50000, 20000),
        ("LTP", "LTP", 100, 30000, 20000),
        ("LTP", "HTP", 99, 50000, 60000),
        ("HTP", "LTP", 101, 30000, 20000),
        ("HTP", "SWAP", 5, 30000, 60000),
        ("HTP", "SWAP", 100, 30000, 20000),
        ("HTP", "SUPER", 5, 30000, 20000),
    ] {
        let mut live = fixture();
        for command in [
            "PATCH 3 9 509 DIM=2+1,PAN=4+3",
            "SELECT 3",
            "SET DIM 50000",
            "SET PAN 60000",
            "STORE 9:1 0",
            "SET DIM 30000",
            "SET PAN 20000",
            "STORE 8:1 0",
            "CLEAR",
            "ASSIGN 1:25 8:1",
            &format!("MODE 9 {base}"),
            &format!("MODE 8 {temp}"),
            &format!("PRIORITY 8 {rank}"),
            "GO 9:1",
        ] {
            send(&mut live, command);
        }
        let tag = press(&mut live, 50, 25, "8:1", 5000, 100);
        let pair = |l: &Live, at| {
            let frames = l.engine.frames(at);
            let d = &frames[&9][508..512];
            (
                u16::from_le_bytes([d[0], d[1]]),
                u16::from_le_bytes([d[2], d[3]]),
            )
        };
        assert_eq!(
            pair(&live, 70),
            (start_dim, start_pan),
            "{base} {temp} {rank}"
        );
        up(&mut live, 100, 25, tag);
        for t in 0..=100u64 {
            if t == 25 {
                line(&mut live, 125, "FADER 9 0");
            }
            if t == 75 {
                line(&mut live, 175, "FADER 9 65535");
            }
            let lower = if (25..75).contains(&t) { 0 } else { 50000 };
            let fade =
                |from: u16, to: u64| ((u64::from(from) * (100 - t) + t * to + 50) / 100) as u16;
            let dim = if start_dim == 50000 {
                lower as u16
            } else {
                fade(start_dim, lower)
            };
            let pan = fade(start_pan, 60000);
            assert_eq!(pair(&live, 100 + t), (dim, pan), "{base} {temp} {rank} {t}");
        }
        assert!(live.engine.playing(9));
        assert!(!live.engine.playing(8));
    }
}

#[test]
fn a_held_contact_excludes_flash_or_solo_in_either_direction() {
    for kind in ["FLASH", "SOLO"] {
        for remote in [false, true] {
            let mut live = fixture();
            let action = if remote {
                send(
                    &mut live,
                    &format!("REMOTE BIND 1 42 NOTE 1 60 EXEC 1 DOWN {kind}"),
                );
                "REMOTE IN 42 MIDI 903C7F".to_owned()
            } else {
                format!("EXEC 1 {kind} 5000")
            };
            let tag = press(&mut live, 100, 1, "1:1", 5000, 0);
            assert!(
                live.apply(Request::Line(action.clone()), 101).is_err(),
                "{action}"
            );
            assert!(line(&mut live, 102, "PLAYBACKS 3 WINGID 1").contains("@TEMP@4998@"));
            up(&mut live, 103, 1, tag);
            assert!(!live.engine.playing(1));
            if remote {
                line(&mut live, 104, "REMOTE IN 42 MIDI 803C00");
            }
            line(&mut live, 105, &action);
            let (_, again) = down(&mut live, 106, 1, "1:1", 1000, 0);
            assert!(live.apply(Request::Line(again), 107).is_err());
            assert!(!live.engine.playing(1));
        }
    }
}

#[test]
fn budget_is_shared_by_temporary_local_and_remote_contacts() {
    let mut live = fixture();
    for i in 3..=32 {
        send(&mut live, &format!("ASSIGN 1:{i} 1:1"));
    }
    send(&mut live, "REMOTE BIND 1 42 NOTE 1 61 EXEC 3 DOWN FLASH");
    send(&mut live, "REMOTE BIND 2 42 NOTE 1 62 EXEC 3 DOWN SOLO");
    for i in 3..=32 {
        line(&mut live, 100, &format!("EXEC {i} FLASH 5000"));
    }
    line(&mut live, 104, "REMOTE IN 42 MIDI 903D7F");
    line(&mut live, 105, "REMOTE IN 42 MIDI 903E7F");
    let (_, blocked) = down(&mut live, 106, 1, "1:1", 1000, 0);
    assert!(live
        .apply(Request::Line(blocked), 106)
        .unwrap_err()
        .contains("32 impulsions"));
    assert!(!live.engine.playing(1));
    no_launch(&mut live);
    line(&mut live, 108, "RELEASE 1:6");
    let tag = press(&mut live, 109, 1, "1:1", 1000, 0);
    let (_, blocked) = down(&mut live, 110, 2, "2:1", 1000, 0);
    assert!(live
        .apply(Request::Line(blocked), 110)
        .unwrap_err()
        .contains("32 impulsions"));
    assert!(live
        .apply(Request::Line("EXEC 6 FLASH 5000".into()), 111)
        .is_err());
    assert!(!live.engine.playing(2));
    up(&mut live, 112, 1, tag);
    let tag = press(&mut live, 113, 2, "2:1", 1000, 0);
    up(&mut live, 114, 2, tag);
    assert!(!live.engine.playing(1) && !live.engine.playing(2));
}

fn line(live: &mut Live, now: u64, cmd: &str) -> String {
    live.apply(Request::Line(cmd.to_owned()), now)
        .unwrap_or_else(|e| panic!("{cmd}: {e}"))
}

fn down(live: &mut Live, now: u64, slot: u16, target: &str, ms: u64, off: u64) -> (u64, String) {
    let wing = 1 + (slot - 1) / 15;
    let page = 1;
    let window = line(live, now, &format!("WING 11 WINGID {wing}"));
    let prefix = format!("{slot}@{target}@");
    let stamp = window
        .split_whitespace()
        .find(|s| s.starts_with(&prefix))
        .unwrap()
        .rsplit('@')
        .next()
        .unwrap();
    let tag = window
        .split_once(" base=")
        .unwrap()
        .1
        .split(' ')
        .next()
        .unwrap()
        .parse::<u64>()
        .unwrap()
        + 1;
    (
        tag,
        format!(
            "EXEC {page}:{slot} TEMP {ms} {off} {target} {stamp} {} {tag}",
            live.revision
        ),
    )
}

fn press(live: &mut Live, now: u64, slot: u16, target: &str, ms: u64, off: u64) -> u64 {
    let (tag, cmd) = down(live, now, slot, target, ms, off);
    assert_eq!(line(live, now, &cmd), cmd);
    tag
}

fn up(live: &mut Live, now: u64, slot: u16, tag: u64) {
    let cmd = format!("EXEC 1:{slot} UP {tag}");
    assert_eq!(line(live, now, &cmd), cmd);
}

#[test]
fn master_cue_clock_partial_return_and_video_receipt_are_from_one_launch() {
    let mut live = fixture();
    for cmd in [
        "PATCH 3 1 509 DIM=4+1",
        "SELECT 3",
        "SET DIM 60000",
        "STORE 7:1 150",
        "CLEAR",
        "LINK 7:1 MM 92",
        "ASSIGN 1:16 7:1",
        "FADER 7 32768",
    ] {
        send(&mut live, cmd);
    }
    let revision = live.revision;
    let tag = press(&mut live, 100, 16, "7:1", 3500, 100);
    assert_eq!(live.engine.take_launch(), Some((7, 1)));
    assert_eq!(live.engine.take_mapper_cue(), Some(92));
    let level = |l: &Live, at| {
        let arr = l.engine.frames(at);
        u16::from_be_bytes([arr[&1][511], arr[&1][508]])
    };
    for t in [0, 1, 25, 49, 50, 75, 99, 100] {
        // Cue is still rising when the operator lets go.
        assert_eq!(level(&live, 100 + t), 200 * t as u16);
    }
    let bank = line(&mut live, 200, "PLAYBACKS 55 WINGID 2");
    assert!(bank.contains("@RUNNING@150@50@TEMP@3400@"), "{bank}");
    up(&mut live, 200, 16, tag);
    no_launch(&mut live);
    assert!(!live.engine.playing(7));
    for t in 0..=100 {
        assert_eq!(level(&live, 200 + t), 200 * (100 - t) as u16, "release {t}");
    }
    assert_eq!(live.revision, revision);
    assert!(!line(&mut live, 301, "PLAYBACKS 56 WINGID 2").contains("@TEMP@"));
}

#[test]
fn a_manual_or_timecode_launch_or_stop_revokes_only_the_old_release() {
    for replacement in ["GO 1:2", "GO 1:1", "STOP 1", "STOP ALL", "EXEC 1 GO", "TC"] {
        let mut l = fixture();
        if replacement == "TC" {
            send(&mut l, "TC ADD 50 1:2");
        }
        let tag = press(&mut l, 100, 1, "1:1", 200, 0);
        l.engine.take_launch();
        l.engine.take_mapper_cue();
        if replacement == "TC" {
            line(&mut l, 120, "TC PLAY");
            assert_eq!(l.engine.drive(170), [(1, 1, None)]);
        } else {
            line(&mut l, 170, replacement);
        }
        let before = l.engine.sheet_state(1);
        assert!(!line(&mut l, 171, "PLAYBACKS 1").contains("@TEMP@"));
        up(&mut l, 180, 1, tag);
        assert!(l.engine.drive(310).is_empty());
        assert_eq!(l.engine.sheet_state(1), before, "{replacement}");
        assert_eq!(l.engine.playing(1), !replacement.starts_with("STOP"));
    }
}

#[test]
fn automatic_follow_belongs_to_the_hold_but_cannot_fire_at_expiration() {
    for (wait, next, limit) in [
        (299, true, 301),
        (300, true, 301),
        (300, false, 300),
        (301, false, 300),
    ] {
        let mut l = fixture();
        send(&mut l, &format!("FOLLOW 1:1 {wait}"));
        let tag = press(&mut l, 100, 1, "1:1", limit, 0);
        assert!(l.engine.drive(398).is_empty());
        if next {
            assert_eq!(l.engine.drive(400), [(1, 1, None)]);
            let view = line(&mut l, 400, "PLAYBACKS 9 WINGID 1");
            assert!(
                view.contains("@2@HTP@") && view.contains("@TEMP@1@"),
                "{view}"
            );
            up(&mut l, 400, 1, tag);
        } else {
            assert!(l.engine.drive(400).is_empty());
        }
        assert!(!l.engine.playing(1));
        assert!(l.engine.drive(500).is_empty());
    }
}

#[test]
fn late_deadline_starts_off_at_the_lease_boundary_even_on_a_held_clock() {
    let mut l = fixture();
    press(&mut l, 100, 1, "1:1", 100, 100);
    line(&mut l, 130, "HOLDSEQ 1 ON");
    assert_eq!(l.engine.sheet_state(1).2, "HELD");
    l.engine.drive(225);
    assert!(!l.engine.playing(1));
    for t in [225, 240, 260, 275, 299, 300, 301] {
        let level = l.engine.frames(t)[&1][0];
        let want = (255 * (300u64.saturating_sub(t)) + 50) / 100;
        assert!(
            u64::from(level).abs_diff(want) <= 1,
            "{t}: {level} vs {want}"
        );
    }
}

#[test]
fn expired_or_stale_controls_do_not_restart_clock_or_release_a_replacement() {
    let mut l = fixture();
    let old = down(&mut l, 100, 1, "1:1", 5000, 200).1;
    line(&mut l, 101, "GO 1:2");
    line(&mut l, 102, "STOP 1");
    assert!(l.apply(Request::Line(old), 103).is_err());
    let (tag, cmd) = down(&mut l, 110, 1, "1:1", 10, 0);
    assert_eq!(line(&mut l, 110, &cmd), cmd);
    let ack = l.apply(Request::Line(cmd), 111);
    assert!(ack.is_err());
    let second = press(&mut l, 120, 1, "1:1", 5000, 0);
    up(&mut l, 121, 1, tag);
    assert!(l.engine.playing(1));
    for _ in 0..36 {
        line(&mut l, 130, "WING 1 WINGID 2");
    }
    up(&mut l, 140, 1, second);
    up(&mut l, 141, 1, second);
    assert_eq!(l.engine.sheet_state(1).1, None);
}

#[test]
fn different_positions_hold_independently_until_page_change_release_or_reassignment() {
    for (cmd, other) in [
        ("PAGE 2", false),
        ("RELEASE", false),
        ("RELEASE 1:1", true),
        ("UNASSIGN 1:1", true),
        ("ASSIGN 1:1 2:1", true),
    ] {
        let mut l = fixture();
        let main = press(&mut l, 100, 1, "1:1", 5000, 0);
        let alt = press(&mut l, 110, 2, "2:1", 5000, 0);
        assert!(l.engine.playing(1) && l.engine.playing(2));
        line(&mut l, 121, cmd);
        up(&mut l, 123, 1, main);
        assert!(
            !l.engine.playing(1) && l.engine.playing(2) == other,
            "{cmd}"
        );
        up(&mut l, 130, 2, alt);
        assert!(!l.engine.playing(2));
    }
}

#[test]
fn malformed_stale_or_occupied_press_cannot_go_or_leak_a_trigger() {
    let mut l = fixture();
    let rev = l.revision;
    for bad in [
        "0 40",
        "5001 0",
        "5000 60001",
        "01 0",
        "5000 00",
        "-1 1",
        "100 +0",
        "5.5 0",
    ] {
        let id = window_block(&mut l, 1) + 1;
        let cmd = format!("EXEC 1:1 TEMP {bad} 1:1 0 {rev} {id}");
        assert!(apply(&mut l, &cmd)
            .unwrap_err()
            .starts_with(&format!("EXEC #{id} ")));
        no_launch(&mut l);
    }
    for (id, pos, target, seen) in [
        (block(&mut l) + 1, "1:1", "1:1", 0),
        (window_block(&mut l, 1) + 1, "1:16", "1:1", 0),
        (window_block(&mut l, 1) + 1, "1:1", "1:2", 0),
        (window_block(&mut l, 1) + 1, "1:1", "1:1", 1),
    ] {
        let cmd = format!("EXEC {pos} TEMP 100 0 {target} {seen} {rev} {id}");
        assert!(apply(&mut l, &cmd).is_err());
        no_launch(&mut l);
    }
    assert!(!l.engine.playing(1));
    send(&mut l, "EXEC 1 FLASH 50");
    let (_, command) = down(&mut l, 10, 1, "1:1", 50, 0);
    assert!(apply(&mut l, &command).is_err());
    assert!(!l.engine.playing(1));
    assert_eq!(frame(&mut l), [255, 0]);
    no_launch(&mut l);
    let tag = press(&mut l, 60, 1, "1:1", 5000, 60000);
    let (_, duplicate) = down(&mut l, 70, 1, "1:1", 10, 0);
    assert!(l.apply(Request::Line(duplicate), 70).is_err());
    up(&mut l, 71, 1, tag);
    assert!(!l.engine.playing(1));
}
