//! Script the worker's first poll and every deadline. No timer is launched.
use super::*;

const START: &str = "MTCOUT START 23 7 1 6D6F636B2D6F75742D37 25 0 2";

fn play(ms: u64, position: u64) -> Sample {
    Sample {
        source: Reference::Play,
        ms,
        position,
    }
}

fn setup() -> (Control, Receiver<Vec<u8>>) {
    let (mut c, listener) = crate::midi_hub::start();
    let (_, wire) = c.memory_output(7).unwrap();
    listener.mtc_epoch(Instant::now() - Duration::from_millis(6));
    (c, wire)
}

fn wake(c: &mut Controller) -> Result<()> {
    c.worker = Some(Timer::Scripted);
    let mut t = c.lock();
    assert!(t.starting.is_some());
    assert!(t.route.is_none());
    assert_eq!(t.references.source.active.load(Ordering::Acquire), 0);
    assert_eq!(t.poll(), None);
    assert!(t.starting.is_none());
    assert_eq!(t.clock.generation(), 0);
    assert_eq!(t.clock.mode(), Mode::Off);
    Ok(())
}

#[test]
fn cold_start_validates_the_actual_proposal_before_creating_a_worker() {
    let (mut c, wire) = setup();
    let never = |_: &mut Controller| -> Result<()> { panic!("invalid proposal started a worker") };
    assert!(c.cold_mtc_start(START));
    for cmd in [
        "MTCOUT STATUS 1",
        "MTCOUT DIAG 2",
        "MTCOUT OFF",
        "MTCOUT RESUME 3 7 2",
        "MTCOUT LOCATE 1 7 1 00 25 0 2 0",
    ] {
        assert!(!c.cold_mtc_start(cmd));
    }
    for raw in [
        START.replace("23 7", "0 7"),
        START.replace("23 7", "18446744073709551616 7"),
        START.replace("23 7", "23 65536"),
        START.replace("7 1", "7 2"),
        START.replace("37 25", "38 25"),
        START.replace(" 25 ", " 29.970 "),
        START.replace(" 0 2", " 1 2"),
        START.replace(" 0 2", " 0 1"),
        format!("{START} 1"),
        format!("{START}\n"),
        format!("{START}{}", " ".repeat(4096)),
        format!("{START}２"),
    ] {
        assert!(c.preflight(&raw, 2, play(0, 0), never).is_err(), "{raw}");
    }
    for source in [Reference::Blocked, Reference::Still] {
        assert!(c
            .preflight(
                START,
                2,
                Sample {
                    source,
                    ..play(0, 0)
                },
                never
            )
            .is_err());
    }
    assert!(c.preflight(START, 2, play(1_000_000, 0), never).is_err());
    let ticket = c.lease(7, 1).unwrap();
    assert!(c.preflight(START, 2, play(0, 0), never).is_err());
    assert!(ticket.valid());
    drop(ticket);
    c.mtc.lock().epoch = Some(Instant::now() - Duration::from_micros(WATCHDOG_US));
    assert!(c.preflight(START, 2, play(0, 0), never).is_err());
    assert!(c.mtc.worker.is_none());
    assert!(!c.sending_mtc());
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn only_the_second_sample_anchors_part_zero_and_all_rates_retain_their_cutoff() {
    for (name, due, limit) in [
        ("24", 83_334, 5_209),
        ("25", 80_000, 5_000),
        ("29.97", 66_734, 4_171),
        ("30", 66_667, 4_167),
    ] {
        for at_limit in [false, true] {
            let (mut c, wire) = setup();
            let start = START.replace(" 25 ", &format!(" {name} "));
            // A cold launch taking 6 ms would miss part zero at position 0.
            // No output is armed until the worker is ready at position 6.
            let ready = c.preflight(&start, 2, play(0, 0), wake).unwrap();
            assert!(!c.cold_mtc_start(&start));
            assert!(!c.sending_mtc() && !c.target(7, 1).unwrap().1.leased());
            let fresh = ready.refresh(|_| Ok(play(6, 6))).unwrap();
            let ans = c.mtc_command(&start, 2, fresh).unwrap();
            assert!(ans.contains("state=RUNNING generation=1"));
            assert!(ans.contains("position_ms=6 quarters=0"));
            let mut state = c.mtc.lock();
            assert_eq!(state.clock.deadline_us(), Some(due));
            state.poll_at(due - 1, |_, _| panic!("early"));
            let mut seen = None;
            state.poll_at(due + limit - u64::from(!at_limit), |lease, q| {
                assert!(lease.valid());
                assert_eq!(q.due_us, due);
                assert_eq!(q.timeout_us, limit);
                assert_eq!(q.bytes, [0xf1, 2]);
                assert!(seen.replace(q).is_none());
                (true, 0)
            });
            assert_eq!(seen.is_some(), !at_limit);
            if at_limit {
                assert_eq!(state.clock.status().fault, Some(Fault::Late));
                assert!(state.route.as_ref().unwrap().lease.is_none());
            } else {
                assert_eq!(state.clock.status().sent, 1);
                state.poll_at(due + limit, |_, _| panic!("duplicate"));
            }
            drop(state);
            c.mtc_command("MTCOUT OFF 19 1", 2, fresh).unwrap();
            assert!(!c.sending_mtc() && !c.target(7, 1).unwrap().1.leased());
            assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        }
    }
}

#[test]
fn an_interruption_during_initialisation_never_rearms_the_output() {
    let now = Instant::now();
    let trial = || Ready {
        tag: 34,
        first: play(100, 300),
        expires: now + Duration::from_micros(WATCHDOG_US),
    };
    for sample in [
        Sample {
            source: Reference::Blocked,
            ..play(101, 301)
        },
        Sample {
            source: Reference::Still,
            ..play(101, 301)
        },
        play(99, 299),
        play(100, 301),
        play(101, 299),
        play(102, 304),
        play(350, 550),
    ] {
        assert!(trial().at(sample, now).unwrap_err().contains("#34"));
    }
    let limit = trial().expires;
    assert!(trial()
        .at(play(349, 549), limit - Duration::from_micros(1))
        .is_ok());
    assert!(trial().at(play(349, 549), limit).is_err());
    assert!(trial().at(play(100, 300), now).is_ok());
    assert!(trial().at(play(105, 304), now).is_ok());
    assert!(trial().at(play(105, 306), now).is_ok());
}

#[test]
fn a_late_worker_after_timeout_has_no_ticket_and_requires_another_order() {
    let (mut c, wire) = setup();
    let never = || panic!("expiry must not arm");
    assert!(c
        .mtc
        .prepare(Instant::now(), |c| {
            c.worker = Some(Timer::Scripted);
            Ok(())
        })
        .is_err());
    assert!(c.cold_mtc_start(START));
    assert!(c.mtc_command(START, 2, play(6, 6)).is_err());
    assert!(!c.target(7, 1).unwrap().1.leased());
    {
        let mut state = c.mtc.lock();
        assert_eq!(state.poll(), None);
        assert_eq!(state.poll(), None);
        state.poll_at(80_000, |_, _| never());
        assert_eq!(state.clock.generation(), 0);
    }
    assert!(!c.cold_mtc_start(START));
    assert!(!c.sending_mtc());
    c.mtc_command(START, 2, play(6, 6)).unwrap();
    assert!(c.sending_mtc());
    c.stop_mtc();
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn a_failed_worker_or_an_abandoned_confirmation_cannot_install_a_route() {
    let (mut c, wire) = setup();
    assert!(c
        .preflight(START, 2, play(0, 0), |_| Err("no timer".into()))
        .is_err());
    assert!(c.mtc.worker.is_none() && c.mtc.lock().starting.is_none());
    let ready = c.preflight(START, 2, play(0, 0), wake).unwrap();
    let sample = ready.refresh(|_| Ok(play(6, 6))).unwrap();
    assert!(c.mtc_command(START, 3, sample).is_err());
    let cue = c.lease(7, 1).unwrap();
    assert!(c.mtc_command(START, 2, sample).is_err());
    assert!(cue.valid());
    drop(cue);
    c.command("MIDI OFF OUT 7 1").unwrap();
    c.memory_output(7).unwrap();
    assert!(c.mtc_command(START, 2, sample).is_err());
    assert!(!c.sending_mtc() && !c.target(7, 2).unwrap().1.leased());
    assert_eq!(c.mtc.lock().clock.generation(), 0);
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
}

#[test]
fn a_missing_second_measurement_does_not_publish_an_output_lease() {
    let (mut c, wire) = setup();
    let epoch = c.mtc.lock().epoch.unwrap();
    let ready = c.preflight(START, 2, play(0, 0), wake).unwrap();
    let error = ready
        .refresh(|expires| {
            assert_eq!(expires, epoch + Duration::from_micros(WATCHDOG_US));
            Err("position indisponible".into())
        })
        .unwrap_err();
    assert_eq!(error, "MTCOUT START #23 position indisponible");
    assert!(!c.sending_mtc() && !c.target(7, 1).unwrap().1.leased());
    assert_eq!(c.mtc.lock().clock.generation(), 0);
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn a_warm_resume_and_an_explicit_rate_change_reuse_only_the_worker() {
    let (mut c, wire) = setup();
    let sample = c
        .preflight(START, 2, play(0, 0), wake)
        .unwrap()
        .refresh(|_| Ok(play(6, 6)))
        .unwrap();
    c.mtc_command(START, 2, sample).unwrap();
    let old = {
        let mut t = c.mtc.lock();
        let lease = t.route.as_ref().unwrap().lease.clone().unwrap();
        t.observe(Sample {
            source: Reference::Still,
            ..sample
        });
        t.update();
        assert_eq!(t.clock.mode(), Mode::Lost);
        lease
    };
    assert!(!old.valid());
    assert!(c.mtc_command("MTCOUT RESUME 5 0 2", 2, sample).is_err());
    let epoch = c.mtc.lock().epoch.unwrap();
    let current = || {
        let ms = epoch.elapsed().as_millis() as u64;
        play(ms, ms)
    };
    let resumed = c.mtc_command("MTCOUT RESUME 6 1 2", 2, current()).unwrap();
    assert!(resumed.contains("state=RUNNING generation=2"));
    assert!(c.mtc_command("MTCOUT OFF 7 1", 2, sample).is_err());
    c.mtc_command("MTCOUT OFF 8 2", 2, sample).unwrap();
    let next = START.replace("25 0 2", "30 2 2");
    assert!(!c.cold_mtc_start(&next));
    let latest = current();
    let armed = c.mtc_command(&next, 2, latest).unwrap();
    assert!(armed.contains("state=RUNNING generation=3"));
    let mut state = c.mtc.lock();
    assert!(state.starting.is_none());
    let pair = (latest.position * 30).div_ceil(2_000);
    let due = (pair * 2_000_000).div_ceil(30);
    assert_eq!(state.clock.deadline_us(), Some(due));
    state.poll_at(due + 4_166, |lease, q| {
        assert!(!old.valid() && lease.valid());
        assert_eq!(q.generation, 3);
        assert_eq!(q.part, 0);
        assert_eq!(q.timeout_us, 4_167);
        (true, 0)
    });
    assert_eq!(state.clock.status().sent, 1);
    drop(state);
    c.stop_mtc();
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[path = "mtc_rearm.rs"]
mod rearm;
