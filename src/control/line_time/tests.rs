use super::*;
use ltc_audio::Feeder;

#[test]
fn adjacent_midnight_labels_at_integer_and_fractional_rates_in_both_directions() {
    for (period, span) in [
        (86_400_000, 40),
        (86_486_400, 42),
        (86_486_400, 34),
        (86_399_914, 34),
    ] {
        let (mut live, _writer, _) = make();
        let m = live.audio.as_mut().unwrap();
        for (direction, first, second) in [
            (Motion::Forward, period - span, 0),
            (Motion::Reverse, 0, period - span),
        ] {
            m.position(Reading {
                position: first,
                period,
                direction,
                at: 20,
            });
            m.position(Reading {
                position: second,
                period,
                direction,
                at: 20 + span,
            });
            assert!(m.ready(20 + span));
            assert!(live.engine.audio_reference(second, direction, 20 + span));
            m.position(Reading {
                position: u64::MAX,
                period,
                direction,
                at: 80,
            });
            assert!(!m.ready(80));
        }
        m.position(Reading {
            position: 0,
            period,
            direction: Motion::Forward,
            at: 100,
        });
        m.position(Reading {
            position: 40,
            period: period - 1,
            direction: Motion::Forward,
            at: 140,
        });
        assert!(!m.ready(141));
        assert!(!live
            .engine
            .audio_reference(86_486_400, Motion::Forward, 200));
    }
}

fn input() -> Device {
    Device {
        id: "lc-A9".into(),
        name: "Ligne test".into(),
    }
}
fn make() -> (Live, Feeder, Instant) {
    let mut live = Live::default();
    for line in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "SET DIM 4660",
        "STORE 1 0",
        "SET DIM 65535",
        "STORE 2 0",
        "CLEAR",
        "LINK 1 MM 10",
        "LINK 2 MM 11",
        "TC ADD 20 1:1",
        "TC ADD 200 1:2",
    ] {
        live.apply(Request::Line(line.into()), 0).unwrap();
    }
    let (stream, writer) = Stream::memory(2, 2).unwrap();
    let settings = Selection {
        device: input(),
        channels: 2,
        channel: 2,
        fps: "25",
    };
    let reply = live
        .audio_command(
            Instruction::Start(Box::new(Monitor::new(9, settings, stream))),
            0,
        )
        .unwrap();
    assert!(reply.starts_with(
        "state=MONITOR generation=9 revision=11 fps=25 channels=2 channel=2 key=6C632D4139"
    ));
    (live, writer, Instant::now())
}
// Generate continuous biphase code, including the leading and trailing
// transition. The other channel deliberately carries silence.
fn stream() -> Vec<i16> {
    let mut mono = vec![-20000];
    let mut level = -20000;
    for frame in 0u8..24 {
        let word = [frame % 10, frame / 10, 0, 0, 0, 0, 0, 0, 0xfc, 0xbf];
        for byte in word {
            for bit in 0..8 {
                level = -level;
                mono.extend([level; 12]);
                if (byte >> bit) & 1 == 1 {
                    level = -level;
                }
                mono.extend([level; 12]);
            }
        }
    }
    mono.push(-level);
    mono.into_iter().flat_map(|s| [0, s]).collect()
}
fn push(live: &mut Live, writer: &Feeder, data: &[i16], start: Instant, a: usize, b: usize) {
    for tick in a..=b {
        let time = start + Duration::from_millis(10 * tick as u64);
        writer
            .push(time, &data[(tick - 1) * 960..tick * 960])
            .unwrap();
        live.poll_line(start, time);
    }
}

#[test]
fn monitoring_and_arming_require_fresh_motion_and_never_replay_a_stored_label() {
    let (mut live, writer, start) = make();
    let data = stream();
    assert!(live.audio_command(Instruction::Arm(9, 11), 0).is_err());
    push(&mut live, &writer, &data, start, 1, 5);
    assert!(live.audio_command(Instruction::Arm(9, 11), 50).is_err());
    push(&mut live, &writer, &data, start, 6, 13);
    let status = live.audio_command(Instruction::Status, 130).unwrap();
    assert!(
        status.contains("peak=20000") && status.contains("position=80 direction=FWD age=0 ready=1"),
        "{status}"
    );
    assert!(live.engine.drive(130).is_empty());
    assert!(live.audio_command(Instruction::Arm(8, 11), 130).is_err());
    assert!(live.audio_command(Instruction::Arm(9, 10), 130).is_err());
    assert!(live
        .audio_command(Instruction::Arm(9, 11), 130)
        .unwrap()
        .starts_with("state=ARMED "));
    assert!(live.engine.drive(130).is_empty());
    assert!(live.audio_command(Instruction::Arm(9, 11), 130).is_err());
    push(&mut live, &writer, &data, start, 14, 17);
    assert_eq!(live.engine.drive(170), [(1, 1, Some(10))]);
    assert_eq!(&live.engine.frames(170)[&1][..2], &[0x12, 0x34]);
    push(&mut live, &writer, &data, start, 18, 25);
    assert_eq!(live.engine.drive(250), [(1, 1, Some(11))]);
    assert_eq!(&live.engine.frames(250)[&1][..2], &[255, 255]);
    assert!(live.engine.drive(251).is_empty());
    let (tx, _) = mpsc::sync_channel(1);
    assert!(live
        .audio_command(Instruction::Off(Some(10), tx), 252)
        .is_err());
    let (tx, rx) = mpsc::sync_channel(1);
    assert!(live
        .audio_command(Instruction::Off(Some(9), tx), 252)
        .unwrap()
        .starts_with("state=CLOSED generation=0 "));
    drop(rx.recv().unwrap());
    assert!(writer
        .push(start + Duration::from_millis(260), &data[..960])
        .is_err());
    assert!(live
        .engine
        .apply("TC STATUS", 500)
        .unwrap()
        .contains("mode=PAUSED"));
    assert!(live.engine.drive(500).is_empty());
}

#[test]
fn interrupted_pcm_stale_blocks_and_holdover_expire_without_reconnecting() {
    let data = stream();
    for cause in 0..3 {
        let (mut live, writer, start) = make();
        push(&mut live, &writer, &data, start, 1, 13);
        live.audio_command(Instruction::Arm(9, 11), 130).unwrap();
        push(&mut live, &writer, &data, start, 14, 17);
        assert_eq!(live.engine.drive(170).len(), 1);
        let ms = match cause {
            0 => {
                writer.interrupt();
                175
            }
            1 => {
                writer
                    .push(
                        start + Duration::from_millis(180),
                        &data[17 * 960..18 * 960],
                    )
                    .unwrap();
                280
            }
            _ => 420,
        };
        live.poll_line(start, start + Duration::from_millis(ms));
        let status = live.audio_command(Instruction::Status, ms).unwrap();
        assert!(
            status.starts_with("state=FAULT ") && status.ends_with("ready=0"),
            "{status}"
        );
        assert!(live.audio_command(Instruction::Arm(9, 11), ms).is_err());
        assert!(live.engine.drive(ms + 500).is_empty());
        assert!(live
            .engine
            .apply("TC STATUS", ms + 500)
            .unwrap()
            .contains("mode=PAUSED"));
    }
}

#[test]
fn no_takeover_from_a_running_transport_or_an_expired_monitor() {
    let (mut live, writer, start) = make();
    push(&mut live, &writer, &stream(), start, 1, 13);
    live.engine.apply("TC PLAY", 130).unwrap();
    assert!(live.audio_command(Instruction::Arm(9, 11), 130).is_err());
    live.engine.apply("TC STOP", 131).unwrap();
    assert!(live.audio_command(Instruction::Arm(9, 11), 230).is_err());
    assert!(live.engine.drive(500).is_empty());
}
#[test]
fn matching_keys_and_generations_are_mandatory_before_any_driver_call() {
    let mut cat = Catalogue {
        inventory: 7,
        devices: vec![input()],
        ..Default::default()
    };
    assert!(cat.page(0, 7).unwrap().contains(" 1@6C632D4139@"));
    let good = ["7", "1", "6C632D4139", "2", "2", "29.97"];
    assert_eq!(cat.selection(&good).unwrap().device, input());
    for (i, v) in [
        (0, "8"),
        (1, "0"),
        (1, "2"),
        (2, "6C632D6139"),
        (3, "1"),
        (4, "0"),
        (5, "25.00"),
    ] {
        let mut row = good;
        row[i] = v;
        assert!(cat.selection(&row).is_err(), "{row:?}");
    }
    cat.invalidate();
    assert!(cat.selection(&good).is_err());
}
