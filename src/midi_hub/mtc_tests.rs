use super::*;
use crate::midi_hub::{pair, Provider};
use lanterne::midi_native::{Endpoint, Input, Output};
use std::{io, sync::mpsc, thread};

struct Isolated;
impl Provider for Isolated {
    fn list(&mut self) -> io::Result<Vec<Endpoint>> {
        panic!("unexpected MIDI enumeration")
    }
    fn input(&mut self, _: &str) -> io::Result<Input> {
        panic!("unexpected MIDI input")
    }
    fn output(&mut self, _: &str) -> io::Result<Output> {
        panic!("unexpected MIDI output")
    }
}

const START: &str = "MTCOUT START 23 7 1 6D6F636B2D6F75742D37 25 0 2";
const LOCATE: &str = "MTCOUT LOCATE 23 7 1 6D6F636B2D6F75742D37 25 0 2 3723160";

fn play(position: u64) -> Sample {
    Sample {
        source: Reference::Play,
        position,
        ms: 0,
    }
}

fn still() -> Sample {
    Sample {
        source: Reference::Still,
        ..play(3723160)
    }
}

fn setup() -> (Control, Listener, mpsc::Receiver<Vec<u8>>) {
    let (mut c, l) = pair(Box::new(Isolated));
    let (n, wire) = c.memory_output(7).unwrap();
    assert_eq!(n, 1);
    l.mtc_epoch(Instant::now());
    (c, l, wire)
}

#[test]
fn optional_grid_uses_the_observed_tick_and_does_not_arm_midi() {
    let (mut c, _listener, wire) = setup();
    let epoch = c.mtc.lock().epoch.unwrap();
    let tag = "MTCOUT STATUS 42 GRID";
    let status = c.mtc_command("MTCOUT STATUS 42", 2, still()).unwrap();
    let report = c.mtc_command_at(tag, 2, still(), Some(epoch)).unwrap();
    let prefix = format!("{status} grid_age_ns=");
    let (age, span) = report
        .strip_prefix(&prefix)
        .unwrap()
        .split_once(" probe_ns=")
        .unwrap();
    assert_eq!(age.parse::<u64>().unwrap(), span.parse::<u64>().unwrap());
    assert!(c.mtc_command_at(tag, 2, still(), None).is_err());
    let future = Sample {
        ms: u64::MAX,
        ..still()
    };
    assert!(c.mtc_command_at(tag, 2, future, Some(epoch)).is_err());
    assert!(c
        .mtc_command_at(
            tag,
            2,
            still(),
            Some(Instant::now() + Duration::from_secs(300))
        )
        .is_err());
    for cmd in [
        "MTCOUT DIAG 2 GRID",
        "MTCOUT STATUS 2 GRID GRID",
        "MTCOUT STATUS 2 GRID DRIVER",
        "MTCOUT STOP 2 GRID",
        "MTCOUT STATUS 2 grid",
    ] {
        assert!(
            c.mtc_command_at(cmd, 2, still(), Some(epoch)).is_err(),
            "{cmd}"
        );
    }
    assert_eq!(
        status,
        c.mtc_command("MTCOUT STATUS 42", 2, still()).unwrap()
    );
    assert!(wire.try_recv().is_err());
}

#[test]
fn invalid_proposals_do_not_start_a_timer_or_open_a_port() {
    let (mut c, _listener, wire) = setup();
    let status = c.mtc_command("MTCOUT STATUS 42", 2, still()).unwrap();
    assert_eq!(status,"MTCOUT STATUS #42 state=OFF generation=0 port=- lease=- rate=- source=STILL transport=2 position_ms=3723160 quarters=0 losses=0 max_late_us=0 drift_us=- fault=-");
    for raw in [
        "MTCOUT OFF 1 3",
        "MTCOUT OFF 1",
        "MTCOUT OFF 0 0",
        "MTCOUT START 2 7 1 6D6F636B2D6F75742D38 25 0 2",
        "MTCOUT START 3 7 2 6D6F636B2D6F75742D37 25 0 2",
        "MTCOUT START 4 7 1 6D6F636B2D6F75742D37 25 0 3",
        "MTCOUT START 5 7 1 6D6F636B2D6F75742D37 25 1 2",
        "MTCOUT START 6 7 1 6D6F636B2D6F75742D37 25 0 2 1",
        "MTCOUT START 7 7 1 6D6F636B2D6F75742D37 29.970 0 2",
        "MTCOUT START 8 65536 1 00 25 0 2",
        "MTCOUT STATUS -1",
        "MTCOUT STATUS 1 SAVE",
        "MTCOUT STATUS 18446744073709551616",
        "MTCOUT STATUS 2\n",
        "MTCOUT STATUS ２",
        "MTCOUT RESUME 9 0 2",
    ] {
        assert!(c.mtc_command(raw, 2, play(10)).is_err(), "{raw}");
    }
    let mut blocked = play(0);
    blocked.block();
    for (raw, s) in [
        (START, still()),
        (START, blocked),
        (LOCATE, play(3723160)),
        (
            LOCATE,
            Sample {
                position: 0,
                ..still()
            },
        ),
    ] {
        assert!(c.mtc_command(raw, 2, s).is_err());
    }
    let cue = c.lease(7, 1).unwrap();
    assert!(c.mtc_command(START, 2, play(10)).is_err());
    assert!(cue.valid());
    assert_eq!(
        status,
        c.mtc_command("MTCOUT STATUS 42", 2, still()).unwrap()
    );
    assert!(!c.has_master() && c.mtc.worker.is_none());
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn confirmed_stationary_locate_is_one_full_frame_even_if_the_order_is_replayed() {
    let (mut c, _l, wire) = setup();
    let answer = c.mtc_command(LOCATE, 2, still()).unwrap();
    assert!(answer.contains("state=OFF generation=1 port=- lease=- rate=25 source=STILL"));
    assert_eq!(
        wire.recv_timeout(Duration::from_secs(1)).unwrap(),
        vec![0xf0, 0x7f, 0x7f, 1, 1, 33, 2, 3, 4, 0xf7]
    );
    assert!(c.mtc_command(LOCATE, 2, still()).is_err());
    assert!(c.mtc_command(START, 2, play(0)).is_err());
    assert!(!c.has_master() && c.mtc.worker.is_none());
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn late_reference_is_not_an_authority() {
    let (mut c, _l, wire) = setup();
    c.mtc.lock().epoch = Some(Instant::now() - Duration::from_millis(251));
    for (cmd, source) in [(LOCATE, still()), (START, play(25))] {
        let answer = c.mtc_command(cmd, 2, source).unwrap_err();
        assert!(answer.contains("trop ancien"), "{answer}");
    }
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

fn read_quarter(c: &mut Control, wire: &mpsc::Receiver<Vec<u8>>) -> Vec<u8> {
    wire.recv_timeout(Duration::from_secs(1))
        .unwrap_or_else(|reason| {
            let state = c.mtc_command("MTCOUT STATUS 1", 2, play(301)).unwrap();
            panic!("{reason:?}: {state}")
        })
}

#[test]
fn eight_quarters_and_a_stop_use_only_the_selected_memory_output() {
    let (mut c, _l, wire) = setup();
    let (_, other) = c.memory_output(8).unwrap();
    let answer = c.mtc_command(START, 2, play(1)).unwrap();
    assert!(answer.contains("state=RUNNING generation=1 port=7 lease=1 rate=25 source=PLAY"));
    assert!(c.has_master() && c.sending_mtc());
    for raw in [
        "MIDI SEND 7 F8",
        "MIDI SEND 7 903C7F",
        "MIDI OFF OUT 7 9",
        "MIDI INPUT 12 6D6F636B2D6F75742D37 REMOTE",
        "MIDI INPUT 7 4142 MTC",
    ] {
        assert!(c.command(raw).is_err(), "{raw}");
    }
    assert!(c.lease(7, 1).is_err());
    assert!(c.clock_command("MCLOCK START 8 2 120000").is_err());
    assert!(c.mtc_command("MTCOUT OFF 45 0", 2, play(2)).is_err());
    for data in [2, 0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x72] {
        assert_eq!(read_quarter(&mut c, &wire), vec![0xf1, data]);
    }
    let ans = c.mtc_command("MTCOUT OFF 44 1", 2, play(158)).unwrap();
    assert!(ans.contains("#44 state=OFF generation=1 port=- lease=- rate=25"));
    assert!(!c.has_master());
    assert!(c.lease(7, 1).is_ok());
    assert_eq!(other.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn a_lost_reference_requires_an_explicit_new_segment_and_drops_the_partial_group() {
    let (mut c, _l, wire) = setup();
    let epoch = c.mtc.lock().epoch.unwrap();
    c.mtc_command(START, 2, play(1)).unwrap();
    let mut state = c.mtc.lock();
    state.observe(still());
    state.update();
    assert_eq!(state.clock.mode(), Mode::Lost);
    assert!(state.route.as_ref().unwrap().lease.is_none());
    drop(state);
    assert!(c.has_master() && c.lease(7, 1).is_err());
    thread::sleep(Duration::from_millis(95));
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    let now = Sample {
        ms: epoch.elapsed().as_millis() as u64,
        ..play(161)
    };
    for raw in ["MTCOUT RESUME 4 0 2", "MTCOUT RESUME 5 1 1", START] {
        assert!(c.mtc_command(raw, 2, now).is_err(), "{raw}");
    }
    let resumed = c.mtc_command("MTCOUT RESUME 6 1 2", 2, now).unwrap();
    assert!(resumed.contains("RUNNING generation=2"));
    assert!(resumed.contains("losses=1"));
    assert_eq!(read_quarter(&mut c, &wire), vec![0xf1, 6]);
    c.command("MIDI OFF OUT 7 1").unwrap();
    assert!(!c.has_master());
    let (g, new_wire) = c.memory_output(7).unwrap();
    assert_ne!(g, 1);
    assert!(c.mtc_command("MTCOUT RESUME 7 2 2", 2, now).is_err());
    assert!(c
        .mtc_command("MTCOUT START 8 7 1 6D6F636B2D6F75742D37 25 2 2", 2, now)
        .is_err());
    assert_eq!(new_wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn loss_of_all_render_samples_expires_with_no_automatic_restart() {
    let (mut c, _l, wire) = setup();
    c.mtc_command(START, 2, play(1)).unwrap();
    let until = Instant::now() + Duration::from_secs(2);
    while c.mtc.lock().clock.mode() == Mode::Running && Instant::now() < until {
        thread::sleep(Duration::from_millis(5));
    }
    let status = c.mtc_command("MTCOUT STATUS 17", 2, play(301)).unwrap();
    assert!(
        status.contains("state=LOST") && status.contains("losses=1"),
        "{status}"
    );
    assert!(wire.try_iter().count() <= 18);
    let ans = c.mtc_command("MTCOUT OFF", 2, play(301)).unwrap();
    assert!(ans.contains("OFF #0 state=OFF"));
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

fn start_segment(rate: Rate, position: u64) -> Transport {
    let mut state = Transport::default();
    state
        .clock
        .from_render_sample(Some(rate), position, 0, 0)
        .unwrap();
    state.observe(play(position));
    state
}

#[test]
fn a_delayed_initial_wait_does_not_move_the_first_pair_or_relax_the_cutoff() {
    use lanterne::mtc_out::Fault;

    // Debian ARM64 reported 8332 us late on a first 79 ms wait at 25 fps.
    // Model this delay on the first blocking wait, not after every wake.
    const OVERSLEEP: u64 = 8_332;
    for (rate, due, cutoff) in [
        (Rate::F24, 82_334, 5_209),
        (Rate::F25, 79_000, 5_000),
        (Rate::Drop2997, 65_734, 4_171),
        (Rate::F30, 65_667, 4_167),
    ] {
        let mut missed = start_segment(rate, 1);
        assert_eq!(missed.clock.deadline_us(), Some(due));
        assert_eq!(
            missed
                .clock
                .poll(due + OVERSLEEP, |_| panic!("stale admission")),
            Err(Fault::Late)
        );
        assert_eq!(missed.clock.status().sent, 0);
        assert_eq!(missed.clock.status().max_late_us, OVERSLEEP);
        assert_eq!(missed.next_wake_us(due + OVERSLEEP), None);

        let mut state = start_segment(rate, 1);
        let wake = state.next_wake_us(0).unwrap();
        let returned = wake + OVERSLEEP;
        assert!(returned < due);
        assert_eq!(
            state.clock.poll(returned, |_| panic!("early admission")),
            Ok(None)
        );
        assert_eq!(state.next_wake_us(returned), Some(due));
        let q = state.clock.poll(due, |_| true).unwrap().unwrap();
        assert_eq!(
            (q.part, q.bytes, q.due_us, q.at_us, q.timeout_us),
            (0, [0xf1, 2], due, due, cutoff)
        );
        let next = state.clock.deadline_us().unwrap();
        assert_eq!(state.next_wake_us(due), Some(next));
        assert_eq!(state.clock.status().max_late_us, 0);
        assert_eq!(
            state
                .clock
                .poll(next + cutoff, |_| panic!("late admission")),
            Err(Fault::Late)
        );
        assert_eq!(state.next_wake_us(next + cutoff), None);

        // RESUME retains admission counters but needs its own first-pair wait.
        state
            .clock
            .from_render_sample(None, 1, 110, 110_237)
            .unwrap();
        state.observe(Sample { ms: 110, ..play(1) });
        assert_eq!(state.clock.status().sent, 1);
        assert_eq!(state.next_wake_us(110_237), Some(110_000 + wake));
        let at = 110_000 + due;
        let first = state.clock.poll(at, |_| true).unwrap().unwrap();
        assert_eq!(
            (first.generation, first.bytes, first.due_us),
            (2, [0xf1, 2], at)
        );
        state.stop();
        assert_eq!(state.next_wake_us(at), None);
    }
}

#[test]
fn startup_has_bounded_blocking_waits_and_no_adjustment_to_the_clock() {
    // Walk every possible remaining whole microsecond of a long first wait.
    let state = start_segment(Rate::F24, 1);
    let snapshot = state.clock.status();
    let due = snapshot.deadline_us.unwrap();
    for start in 0..due {
        let mut now = start;
        let mut count = 0;
        while now < due {
            let wake = state.next_wake_us(now).unwrap();
            assert!(wake > now && wake <= due);
            if wake - now >= 6000 {
                assert!(due - wake >= 12_000);
            }
            if wake == due {
                assert!(wake - now <= 4000);
            } else {
                assert!(wake - now >= 1333);
            }
            count += 1;
            assert!(count <= 5);
            now = wake;
        }
    }
    assert_eq!(state.clock.status(), snapshot);
    let mut aligned = start_segment(Rate::F25, 0);
    assert_eq!(aligned.next_wake_us(0), Some(0));
    let first = aligned.clock.poll(0, |_| true).unwrap().unwrap();
    assert_eq!((first.bytes, first.due_us), ([0xf1, 0], 0));
    assert_eq!(aligned.next_wake_us(0), Some(10_000));
}

#[test]
fn first_long_sleep_can_absorb_the_observed_jitter_but_never_replay_a_late_quarter() {
    use lanterne::mtc_out::Fault;

    // Include the 5277..10396 us range observed in isolated Debian ARM64
    // runs, the entire startup reserve and the strict age boundary on F25.
    for delay in [5_277, 8_332, 10_083, 10_396, 12_000, 16_999, 17_000] {
        let mut state = start_segment(Rate::F25, 1);
        let first_wait = state.next_wake_us(0).unwrap();
        assert_eq!(first_wait, 67_000);
        let mut now = first_wait + delay;
        while now < 79_000 {
            assert_eq!(
                state.clock.poll(now, |_| panic!("early admission")),
                Ok(None)
            );
            let wake = state.next_wake_us(now).unwrap();
            assert!(wake > now && wake <= 79_000);
            now = wake;
        }
        let mut calls = 0;
        let result = state.clock.poll(now, |_| {
            calls += 1;
            true
        });
        if now < 84_000 {
            let q = result.unwrap().unwrap();
            assert_eq!(
                (calls, q.bytes, q.due_us, q.at_us),
                (1, [0xf1, 2], 79_000, now)
            );
            assert_eq!(state.next_wake_us(now), Some(89_000));
        } else {
            assert_eq!(result, Err(Fault::Late));
            assert_eq!(calls, 0);
            assert_eq!(state.next_wake_us(now), None);
        }
    }
}

fn simulated_running(control: &Control, rate: Rate) -> MtcLease {
    let lease = control.target(7, 1).unwrap().1.mtc_lease().unwrap();
    let mut state = control.mtc.lock();
    state
        .begin(
            Some(rate),
            play(0),
            0,
            Route {
                port: 7,
                generation: 1,
                lease: Some(lease.clone()),
            },
        )
        .unwrap();
    lease
}

#[test]
fn a_bad_reference_revokes_the_ticket_in_the_render_turn() {
    use lanterne::mtc_out::Fault;
    for (sample, expected) in [
        (still(), Fault::Reference),
        (
            Sample {
                source: Reference::Blocked,
                ..play(0)
            },
            Fault::Reference,
        ),
        (Sample { ms: 10, ..play(15) }, Fault::Jump),
        (
            Sample {
                ms: 250,
                ..play(250)
            },
            Fault::Reference,
        ),
    ] {
        let (mut c, _, wire) = setup();
        let lease = simulated_running(&c, Rate::F25);
        assert!(lease.valid());
        {
            let mut state = c.mtc.lock();
            state.observe(sample);
            assert_eq!(state.clock.status().fault, Some(expected));
            // No timer poll or status command has run yet. A pending
            // driver operation must already see the revoked ticket.
            assert!(!lease.valid(), "ticket still live after {expected:?}");
            assert!(lease
                .quarter(Instant::now(), Duration::from_micros(5000), [0xf1, 0])
                .is_err());
            assert!(state.route.is_some());
            state.observe(play(0));
            assert_eq!(state.clock.status().losses, 1);
        }
        assert!(c.has_master());
        assert!(c.lease(7, 1).is_err());
        let report = c.mtc_command("MTCOUT STATUS 7", 2, play(0)).unwrap();
        assert!(report.contains("state=LOST generation=1 port=7 lease=1"));
        assert!(!lease.valid());
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        assert!(c.mtc.worker.is_none());
    }
}

fn inspect(c: &mut Control) -> String {
    c.mtc_command("MTCOUT DIAG 71", 2, play(0)).unwrap()
}

#[test]
fn diagnostic_is_opt_in_and_does_not_accept_extra_fields() {
    let (mut c, _, wire) = setup();
    let before = c.mtc_command("MTCOUT STATUS 7", 2, still()).unwrap();
    let off = "MTCOUT DIAG #71 state=OFF generation=0 port=- lease=- rate=- transport=2 limit_us=0 admitted=0 near=0 part=- age_us=- peak_us=0 handoff_us=0 stage=- fault=-";
    assert_eq!(inspect(&mut c), off);
    for raw in [
        "MTCOUT DIAG",
        "MTCOUT DIAG 0",
        "MTCOUT DIAG -1",
        "MTCOUT DIAG 1 OFF",
        "MTCOUT DIAG 1 DRIVER EXTRA",
        "MTCOUT DIAG 1 DRIVER DRIVER",
        "MTCOUT DIAG 1 driver",
        "MTCOUT STATUS 1 DRIVER",
        "MTCOUT DIAG 18446744073709551616",
        "MTCOUT DIAG 1\n",
        "MTCOUT DIAG ２",
    ] {
        assert!(c.mtc_command(raw, 2, play(0)).is_err(), "{raw}");
    }
    assert!(c
        .mtc_command("MTCOUT DIAG 6 OFF", 2, play(0))
        .unwrap_err()
        .starts_with("MTCOUT DIAG #6 "));
    assert_eq!(
        c.mtc_command("MTCOUT STATUS 7", 2, still()).unwrap(),
        before
    );
    assert_eq!(inspect(&mut c), off);
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    assert!(c.mtc.worker.is_none());
}

#[test]
fn diagnostic_reports_disjoint_sources_and_removes_the_ticket_before_reply() {
    for (source, disturb, ending) in [
        (play(0), true, "stage=LEASE fault=OUTPUT"),
        (still(), false, "stage=SOURCE fault=REFERENCE"),
    ] {
        let (mut c, _, wire) = setup();
        let lease = simulated_running(&c, Rate::F25);
        assert_eq!(inspect(&mut c), "MTCOUT DIAG #71 state=RUNNING generation=1 port=7 lease=1 rate=25 transport=2 limit_us=5000 admitted=0 near=0 part=- age_us=- peak_us=0 handoff_us=0 stage=- fault=-");
        assert!(c.mtc_command("MTCOUT DIAG 6 OFF", 2, still()).is_err());
        assert!(lease.valid());
        if disturb {
            lease.revoke();
        }
        let answer = c.mtc_command("MTCOUT DIAG 3", 2, source).unwrap();
        assert!(answer.contains("state=LOST generation=1"), "{answer}");
        assert!(answer.ends_with(ending), "{answer}");
        assert!(!lease.valid());
        let state = c.mtc.lock();
        assert!(state.route.as_ref().unwrap().lease.is_none());
        assert_eq!(state.clock.status().losses, 1);
        drop(state);
        assert_eq!(c.mtc_command("MTCOUT DIAG 3", 2, source).unwrap(), answer);
        assert!(c.mtc_command("MTCOUT RESUME 4 0 2", 2, play(0)).is_err());
        assert!(c.mtc.worker.is_none());
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    }
}

#[test]
fn diagnostic_keeps_the_absolute_grid_and_stops_on_the_exact_boundary() {
    for (rate, scale, fps, limit) in [
        (Rate::F24, 1_000_000, 24, 5_209_u64),
        (Rate::F25, 1_000_000, 25, 5_000),
        (Rate::Drop2997, 1_001_000, 30, 4_171),
        (Rate::F30, 1_000_000, 30, 4_167),
    ] {
        let (mut c, _, wire) = setup();
        let lease = simulated_running(&c, rate);
        // Preserve a response across a simulated slow formatting step.
        // Its entire value is copied by the time the timer needs the lock.
        let saved = c.mtc.capture("STATUS", play(0));
        let mut submitted = 0;
        let mut due = 0;
        {
            let mut state = c
                .mtc
                .shared
                .try_lock()
                .expect("response retained timer lock");
            for index in 0..=100_u64 {
                due = (index * scale).div_ceil(4 * fps);
                let ms = due / 1000;
                assert_eq!(state.clock.deadline_us(), Some(due));
                if index > 0 {
                    state.poll_at(due - 1, |_, _| panic!("early submission"));
                }
                // On a whole-ms boundary the observation must not precede
                // a wake at due - 1 us in this simulated monotonic timeline.
                state.observe(Sample { ms, ..play(ms) });
                let elapsed = [0, 47, limit.div_ceil(2) - 1, limit.div_ceil(2), limit - 1];
                let lag = if index < 100 {
                    elapsed[(index % 5) as usize]
                } else {
                    limit
                };
                state.poll_at(due + lag, |_, q| {
                    assert!(index < 100, "late submission");
                    assert_eq!(
                        (q.part, q.due_us, q.at_us),
                        ((index % 8) as u8, due, due + lag)
                    );
                    assert_eq!(q.bytes[1] >> 4, q.part);
                    submitted += 1;
                    (true, if lag < 100 { 31 } else { 0 })
                });
            }
            assert_eq!(submitted, 100);
            assert_eq!(state.clock.mode(), Mode::Lost);
            assert_eq!(state.clock.status().losses, 1);
            assert!(!lease.valid());
            assert!(state.route.as_ref().unwrap().lease.is_none());
            state.poll_at(due + 2 * limit, |_, _| panic!("replay after loss"));
        }
        assert!(saved
            .report(play(0), 2)
            .contains("quarters=0 losses=0 max_late_us=0"));
        assert!(saved
            .diagnostic(2)
            .ends_with("admitted=0 near=0 part=- age_us=- peak_us=0 handoff_us=0 stage=- fault=-"));
        let lost = inspect(&mut c);
        assert!(lost.contains("state=LOST generation=1"), "{lost}");
        let ending = format!("limit_us={limit} admitted=100 near=40 part=4 age_us={limit} peak_us={limit} handoff_us=31 stage=CHECK fault=LATE");
        assert!(lost.ends_with(&ending), "{lost}");
        assert_eq!(inspect(&mut c), lost);
        // Explicit resume with a fresh grant. STATUS retains historical
        // totals but the segment diagnostics must start cleanly.
        let ms = (due + 2 * limit) / 1000 + 1;
        let next = c.target(7, 1).unwrap().1.mtc_lease().unwrap();
        let route = Route {
            port: 7,
            generation: 1,
            lease: Some(next.clone()),
        };
        c.mtc
            .lock()
            .begin(None, Sample { ms, ..play(ms) }, ms * 1000, route)
            .unwrap();
        lease.revoke();
        assert!(next.valid());
        let renewed = inspect(&mut c);
        assert!(renewed.contains("state=RUNNING generation=2"));
        assert!(renewed
            .ends_with("admitted=0 near=0 part=- age_us=- peak_us=0 handoff_us=0 stage=- fault=-"));
        let normal = c.mtc_command("MTCOUT STATUS 19", 2, play(ms)).unwrap();
        assert!(normal.contains("quarters=100 losses=1"));
        assert!(c.mtc_command("MTCOUT OFF 20 1", 2, play(ms)).is_err());
        assert_eq!(inspect(&mut c), renewed);
        c.mtc_command("MTCOUT OFF 21 2", 2, play(ms)).unwrap();
        assert!(!next.valid());
        assert!(inspect(&mut c).contains("state=OFF generation=2 port=- lease=-"));
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        assert!(c.mtc.worker.is_none());
    }
}

#[test]
fn diagnostic_counts_the_quarter_check_not_the_watchdog_or_driver_completion() {
    let cases = [
        (4_999, "admitted=0 near=0 part=0 age_us=4999 peak_us=4999 handoff_us=8 stage=SUBMIT fault=OUTPUT"),
        (250_000, "admitted=0 near=0 part=- age_us=- peak_us=0 handoff_us=0 stage=SOURCE fault=REFERENCE"),
    ];
    for (at, ending) in cases {
        let (mut c, _, wire) = setup();
        let lease = simulated_running(&c, Rate::F25);
        c.mtc.lock().poll_at(at, |ticket, q| {
            assert_eq!(at, 4_999);
            // Simulate dispatch consuming the final microsecond of slack.
            // The actual port capability must reject this expired grant.
            let limit = Duration::from_micros(q.timeout_us);
            let expired = Instant::now() - limit;
            let accepted = ticket.quarter(expired, limit, q.bytes).is_ok();
            assert!(!accepted);
            (accepted, 8)
        });
        assert!(!lease.valid());
        let answer = inspect(&mut c);
        assert!(answer.ends_with(ending), "{answer}");
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    }
}

#[test]
fn diagnostic_replays_the_documented_467_quarters_and_one_deadline_miss() {
    // The bench logged counts, maximum age and a final miss. Healthy ages
    // and handoff duration are synthetic, not claimed as recorded samples.
    let (mut c, _, wire) = setup();
    let lease = c.target(7, 1).unwrap().1.mtc_lease().unwrap();
    {
        let mut state = c.mtc.lock();
        let route = Route {
            port: 7,
            generation: 1,
            lease: Some(lease.clone()),
        };
        state.begin(Some(Rate::F25), play(1), 0, route).unwrap();
        let mut next_render = 25;
        let mut submitted = 0;
        for index in 0..=467 {
            let due = 79_000 + index * 10_000;
            let delay = match index {
                467 => 5733,
                466 => 530,
                _ => 100,
            };
            let now = due + delay;
            while next_render * 1000 <= now {
                state.observe(Sample {
                    ms: next_render,
                    ..play(next_render + 1)
                });
                next_render += 25;
            }
            assert_eq!(state.clock.deadline_us(), Some(due));
            state.poll_at(now, |_, q| {
                assert_eq!(q.due_us, due);
                assert_eq!(q.part, (index % 8) as u8);
                submitted += 1;
                (true, 10)
            });
        }
        assert_eq!(submitted, 467);
        assert!(!lease.valid());
        state.observe(Sample {
            ms: 4775,
            ..play(4776)
        });
        state.poll_at(4_779_000, |_, _| panic!("no restart after a late wake"));
        assert_eq!(state.clock.status().losses, 1);
    }
    assert_eq!(inspect(&mut c), "MTCOUT DIAG #71 state=LOST generation=1 port=7 lease=1 rate=25 transport=2 limit_us=5000 admitted=467 near=0 part=3 age_us=5733 peak_us=5733 handoff_us=10 stage=CHECK fault=LATE");
    let ordinary = c.mtc_command("MTCOUT STATUS 8", 2, play(4800)).unwrap();
    assert_eq!(ordinary, "MTCOUT STATUS #8 state=LOST generation=1 port=7 lease=1 rate=25 source=PLAY transport=2 position_ms=4800 quarters=467 losses=1 max_late_us=5733 drift_us=0 fault=LATE");
    assert!(c.mtc.worker.is_none());
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn driver_diagnostic_is_an_explicit_nonmutating_extension_and_resets_with_the_segment() {
    use lanterne::midi_native::{DriverIncident, DriverIssue};
    let (mut c, _, wire) = setup();
    let detailed = |control: &mut Control| {
        control
            .mtc_command("MTCOUT DIAG 71 DRIVER", 2, play(0))
            .unwrap()
    };
    let empty = " driver=- driver_part=- driver_age_us=-";
    let old = inspect(&mut c);
    assert_eq!(detailed(&mut c), format!("{old}{empty}"));
    let lease = simulated_running(&c, Rate::F25);
    c.mtc.lock().poll_at(100, |_, _| (true, 5));
    let running = inspect(&mut c);
    assert_eq!(detailed(&mut c), format!("{running}{empty}"));
    lease.revoke();
    let lost = inspect(&mut c);
    assert!(lost.ends_with("stage=LEASE fault=OUTPUT"));
    assert_eq!(detailed(&mut c), format!("{lost}{empty}"));
    for (issue, code, age) in [
        (DriverIssue::Future, "FUTURE", None),
        (DriverIssue::Expired, "EXPIRED", Some(5001)),
        (DriverIssue::Busy, "BUSY", Some(1)),
        (DriverIssue::Interrupted, "INTERRUPTED", Some(100)),
        (DriverIssue::Io, "IO", Some(4999)),
    ] {
        c.mtc.lock().timing.driver = Some(DriverIncident {
            issue,
            part: 0,
            age_us: age,
        });
        let us = age.map_or_else(|| "-".to_owned(), |v| v.to_string());
        let text = format!("{lost} driver={code} driver_part=0 driver_age_us={us}");
        for _ in 0..2 {
            assert_eq!(inspect(&mut c), lost);
            assert_eq!(detailed(&mut c), text);
        }
    }
    c.stop_mtc();
    let off = inspect(&mut c);
    assert_eq!(detailed(&mut c), format!("{off}{empty}"));
    assert!(c.mtc.lock().timing.driver.is_none());
    let new = c.target(7, 1).unwrap().1.mtc_lease().unwrap();
    c.mtc
        .lock()
        .begin(
            Some(Rate::F30),
            Sample { ms: 20, ..play(20) },
            20_000,
            Route {
                port: 7,
                generation: 1,
                lease: Some(new),
            },
        )
        .unwrap();
    assert_eq!(detailed(&mut c), format!("{}{empty}", inspect(&mut c)));
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn diagnostic_separates_revocation_after_admission_from_a_failed_locate() {
    let (mut c, _, wire) = setup();
    let lease = simulated_running(&c, Rate::F30);
    c.mtc.lock().poll_at(42, |ticket, _| {
        // The queue admitted a byte but lost its ticket by the time the
        // transport next checks the port. There is no proof of delivery.
        ticket.revoke();
        (true, 3)
    });
    assert!(!lease.valid());
    let lost = inspect(&mut c);
    assert!(
        lost.ends_with(
            "admitted=1 near=0 part=0 age_us=42 peak_us=42 handoff_us=3 stage=LEASE fault=OUTPUT"
        ),
        "{lost}"
    );
    c.stop_mtc();
    assert!(inspect(&mut c)
        .ends_with("admitted=0 near=0 part=- age_us=- peak_us=0 handoff_us=0 stage=- fault=-"));
    c.mtc
        .lock()
        .clock
        .locate(Rate::F24, 0, 50, |_| false)
        .unwrap_err();
    let off = inspect(&mut c);
    assert!(off.contains("state=OFF generation=2 port=- lease=- rate=24"));
    assert!(off.ends_with("stage=LOCATE fault=OUTPUT"));
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn diagnostic_regression_and_invalid_reference_release_without_a_timer() {
    let (mut c, listener, wire) = setup();
    let ticket = simulated_running(&c, Rate::F25);
    listener.observe_mtc(&Engine::default(), 0);
    assert!(!ticket.valid());
    assert!(inspect(&mut c).ends_with("stage=SOURCE fault=REFERENCE"));
    c.stop_mtc();
    let ticket = simulated_running(&c, Rate::F25);
    {
        let mut t = c.mtc.lock();
        t.observe(Sample { ms: 1, ..play(1) });
        t.poll_at(999, |_, _| panic!("regressive sample"));
    }
    assert!(!ticket.valid());
    assert!(inspect(&mut c).ends_with("stage=CLOCK fault=REGRESSION"));
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    assert!(c.mtc.worker.is_none());
}

fn playing() -> Engine {
    let mut engine = Engine::default();
    engine.apply("TC PLAY", 0).unwrap();
    engine
}

#[test]
fn collision_keeps_the_measured_timeline_and_absolute_quarter_grid() {
    let engine = playing();
    for (rate, scale, fps) in [
        (Rate::F24, 1_000_000_u64, 24_u64),
        (Rate::F25, 1_000_000, 25),
        (Rate::Drop2997, 1_001_000, 30),
        (Rate::F30, 1_000_000, 30),
    ] {
        let (control, listener, wire) = setup();
        let ticket = simulated_running(&control, rate);
        let mut render = 25_u64;
        let timeout = rate.timeout_us();
        let count = fps * 4 * 10;
        let mut peer = lanterne::time_inputs::TimeInputs::default();
        for i in 0..count {
            let due = (i * scale).div_ceil(4 * fps);
            let lag = [0, 70, timeout / 2, timeout - 1][i as usize % 4];
            let now = due + lag;
            let mut state = control.mtc.lock();
            while render * 1000 <= now {
                // Every observation collides with the transport lock.
                listener.observe_mtc(&engine, render);
                render += 25;
            }
            state.update();
            state.poll_at(now, |lease, q| {
                assert!(lease.valid());
                assert_eq!(q.due_us, due);
                assert_eq!(q.part, (i % 8) as u8);
                assert_eq!(q.timeout_us, timeout);
                // The final part announces the next even frame. Jitter
                // changes arrival time, never the transmitted position.
                let next = (i + 1) * scale / (4 * fps * 1000);
                assert_eq!(
                    peer.mtc(&q.bytes, now / 1000).unwrap(),
                    (q.part == 7).then_some(next)
                );
                (true, 0)
            });
            assert_eq!(
                state.clock.mode(),
                Mode::Running,
                "{rate:?} at {now} us, {:?}",
                state.clock.status().fault
            );
            assert_eq!(state.timing.admitted, i + 1);
        }
        assert_eq!(control.mtc.lock().timing.peak_us, timeout - 1);
        assert!(ticket.valid());
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    }
}

#[test]
fn collision_a_transient_stop_or_jump_cannot_hide_behind_a_good_sample() {
    let good = playing();
    let mut offset = Engine::default();
    offset.apply("TC SEEK 200", 0).unwrap();
    offset.apply("TC PLAY", 0).unwrap();
    for (bad, expected) in [(Engine::default(), Fault::Reference), (offset, Fault::Jump)] {
        let (control, listener, wire) = setup();
        let lease = simulated_running(&control, Rate::F25);
        let held = control.mtc.lock();
        listener.observe_mtc(&bad, 25);
        drop(held);
        listener.observe_mtc(&good, 50);
        let mut state = control.mtc.lock();
        state.update();
        assert_eq!(state.clock.status().fault, Some(expected));
        assert!(!lease.valid());
        state.poll_at(50_000, |_, _| panic!("stale output"));
        assert_eq!(state.clock.status().losses, 1);
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    }
}

#[test]
fn collision_uses_the_original_sample_time_including_the_exact_watchdog_limit() {
    let engine = playing();
    for ms in [249_u64, 250] {
        let (mut c, listener, wire) = setup();
        let ticket = simulated_running(&c, Rate::Drop2997);
        {
            let mut state = c.mtc.lock();
            listener.observe_mtc(&engine, ms);
            state.update();
            if ms == 249 {
                assert_eq!(state.clock.mode(), Mode::Running);
                assert_eq!(state.clock.status().observed.unwrap().at_us, 249_000);
                assert!(ticket.valid());
                // No subsequent sample. The reference, not a late quarter,
                // must be the reason for loss at this exact instant.
                state.poll_at(499_000, |_, _| panic!("expired source"));
            }
            assert_eq!(state.clock.status().fault, Some(Fault::Reference));
            assert_eq!(state.clock.status().losses, 1);
            assert_eq!(state.timing.admitted, 0);
            assert!(!ticket.valid());
        }
        listener.observe_mtc(&engine, 500);
        assert!(inspect(&mut c).ends_with("stage=SOURCE fault=REFERENCE"));
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    }
}

#[test]
fn collision_a_brief_reference_interruption_or_saturation_immediately_retires_the_ticket() {
    let engine = playing();
    for saturated in [false, true] {
        let (mut c, listener, wire) = setup();
        let ticket = simulated_running(&c, Rate::F25);
        {
            let held = c.mtc.lock();
            for ms in 1..=SAMPLE_LIMIT as u64 {
                listener.observe_mtc(&engine, ms);
                assert!(ticket.valid());
            }
            if saturated {
                listener.observe_mtc(&engine, SAMPLE_LIMIT as u64 + 1);
            } else {
                listener.observe_mtc(&Engine::default(), 13);
            }
            // The timer is still busy. A pending driver write must see
            // the stop before the controller can report it.
            assert!(!ticket.valid());
            assert!(ticket
                .quarter(Instant::now(), Duration::from_micros(5000), [0xf1, 0])
                .is_err());
            drop(held);
        }
        let answer = inspect(&mut c);
        assert!(answer.contains("state=LOST generation=1"));
        assert!(answer.ends_with("stage=SOURCE fault=REFERENCE"));
        assert_eq!(c.mtc.lock().clock.status().losses, 1);
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    }
}

#[test]
fn collision_filters_delayed_samples_and_withdrawals_across_a_stop_or_resume() {
    let engine = playing();
    for rate in [Rate::F24, Rate::F25, Rate::Drop2997, Rate::F30] {
        for resume in [true, false] {
            let (mut c, listener, wire) = setup();
            let first = simulated_running(&c, rate);
            {
                let mut held = c.mtc.lock();
                listener.observe_mtc(&engine, 25);
                if resume {
                    listener.observe_mtc(&Engine::default(), 50);
                    held.update();
                    assert_eq!(held.clock.mode(), Mode::Lost);
                } else {
                    held.stop();
                    assert_eq!(held.clock.mode(), Mode::Off);
                }
                assert!(!first.valid());
            }
            listener.observe_mtc(&engine, 75);
            let new_ticket = c.target(7, 1).unwrap().1.mtc_lease().unwrap();
            {
                let mut state = c.mtc.lock();
                let route = Route {
                    port: 7,
                    generation: 1,
                    lease: Some(new_ticket.clone()),
                };
                let sample = Sample::read(&engine, 100);
                state
                    .begin((!resume).then_some(rate), sample, 100_000, route)
                    .unwrap();
                assert_eq!(state.clock.generation(), 2);
                // Delayed publication and cancellation from segment 1.
                listener.mtc.source.defer(1, play(999));
                listener.mtc.source.reject(1);
                listener.observe_mtc(&engine, 125);
                state.update();
                assert!(new_ticket.valid());
                assert_eq!(state.clock.status().observed.unwrap().at_us, 125_000);
                let due = state.clock.deadline_us().unwrap();
                state.poll_at(due, |_, q| {
                    assert_eq!((q.generation, q.part), (2, 0));
                    (true, 0)
                });
                assert_eq!(state.timing.admitted, 1);
                assert_eq!(state.clock.status().losses, u64::from(resume));
            }
            assert!(c.mtc_command("MTCOUT OFF 4 1", 2, play(130)).is_err());
            assert!(new_ticket.valid());
            c.stop_mtc();
            assert!(!new_ticket.valid());
            assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        }
    }
}

#[test]
fn collision_never_buys_time_for_a_late_quarter_or_an_unavailable_driver() {
    for rate in [Rate::F24, Rate::F25, Rate::Drop2997, Rate::F30] {
        for fault in [Fault::Late, Fault::Output] {
            let (mut control, listener, wire) = setup();
            let lease = simulated_running(&control, rate);
            {
                let mut state = control.mtc.lock();
                listener.observe_mtc(&playing(), 1);
                if fault == Fault::Output {
                    lease.revoke();
                }
                state.update();
                state.poll_at(rate.timeout_us(), |_, _| panic!("ineligible quarter"));
                assert_eq!(state.clock.status().fault, Some(fault));
                assert_eq!(state.clock.status().losses, 1);
                assert_eq!(state.timing.admitted, 0);
                assert!(!lease.valid());
            }
            let diag = inspect(&mut control);
            assert!(
                diag.ends_with(if fault == Fault::Late {
                    "stage=CHECK fault=LATE"
                } else {
                    "stage=LEASE fault=OUTPUT"
                }),
                "{diag}"
            );
            assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        }
    }
}

#[test]
fn collision_during_a_handoff_closes_the_next_gate_across_threads() {
    let (mut control, listener, wire) = setup();
    let ticket = simulated_running(&control, Rate::F25);
    let (release, start) = mpsc::sync_channel(1);
    let (done, finish) = mpsc::sync_channel(1);
    let renderer = thread::spawn(move || {
        let stopped = Engine::default();
        start.recv_timeout(Duration::from_secs(2)).unwrap();
        listener.observe_mtc(&stopped, 1);
        done.send(()).unwrap();
    });
    {
        let mut state = control.mtc.lock();
        state.poll_at(0, |lease, _| {
            assert!(lease.valid());
            // The simulated port has just accepted a first quarter. Before
            // the call returns, the renderer reports a stop from another thread.
            release.send(()).unwrap();
            finish.recv_timeout(Duration::from_secs(2)).unwrap();
            assert!(!lease.valid());
            (true, 1000)
        });
        assert_eq!(state.clock.status().fault, Some(Fault::Reference));
        assert_eq!(state.timing.admitted, 1);
        state.poll_at(10_000, |_, _| panic!("second quarter after stop"));
    }
    renderer.join().unwrap();
    assert!(!ticket.valid());
    assert!(inspect(&mut control).ends_with("stage=SOURCE fault=REFERENCE"));
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

// Script the return of a sleeping worker with no native timer or driver.
// Transport::poll = update + sample epoch + poll_at. Supply the observed
// instant of return instead, leaving the actual clock and lease unchanged.
mod switching {
    use super::*;

    const RATES: [Rate; 4] = [Rate::F24, Rate::F25, Rate::Drop2997, Rate::F30];

    fn at(state: &mut Transport, us: u64) -> Option<(u64, u8, u64)> {
        let mut observed = None;
        state.update();
        state.poll_at(us, |ticket, q| {
            assert!(ticket.valid());
            assert!(q.due_us <= us && us - q.due_us < q.timeout_us);
            assert!(observed.replace((q.generation, q.part, q.due_us)).is_none());
            (true, 0)
        });
        observed
    }

    pub(super) fn arm(
        c: &Control,
        output: u64,
        rate: Option<Rate>,
        position: u64,
        ms: u64,
    ) -> MtcLease {
        let lease = c.target(7, output).unwrap().1.mtc_lease().unwrap();
        let route = Route {
            port: 7,
            generation: output,
            lease: Some(lease.clone()),
        };
        let sample = Sample {
            ms,
            ..play(position)
        };
        c.mtc.lock().begin(rate, sample, ms * 1000, route).unwrap();
        lease
    }

    #[test]
    fn a_switch_rechecks_the_new_pair_instead_of_replaying_the_old_deadline() {
        // Each row gives a feasible switch on one monotone timeline, independently
        // calculated from ceil(n * scale / (4 * nominal)) in microseconds.
        for (old, new, ms, old_due, new_due) in [
            (Rate::F25, Rate::F24, 82, 90_000, 83_334),
            (Rate::F24, Rate::F25, 157, 166_667, 160_000),
            (Rate::F25, Rate::Drop2997, 131, 140_000, 133_467),
            (Rate::F25, Rate::F30, 131, 140_000, 133_334),
        ] {
            for interrupted in [true, false] {
                let (c, l, wire) = setup();
                let first = simulated_running(&c, old);
                {
                    let mut t = c.mtc.lock();
                    while let Some(due) = t.clock.deadline_us().filter(|d| *d < ms * 1000) {
                        assert!(at(&mut t, due).is_some());
                    }
                    let last = t.clock.status().latest.unwrap().at_us;
                    assert_eq!(t.next_wake_us(last), Some(old_due));
                    assert!(last < ms * 1000 && ms * 1000 < new_due && old_due - last <= 11_000);
                }
                c.stop_mtc();
                assert!(!first.valid());
                let fresh = arm(&c, 1, Some(new), ms, ms);
                l.mtc.source.reject(1); // an old error never spoils the new lease
                let mut t = c.mtc.lock();
                assert_eq!(t.clock.deadline_us(), Some(new_due));
                assert!(fresh.valid());
                assert!(!t.clock.fail(1));
                if interrupted {
                    assert_eq!(at(&mut t, ms * 1000), None);
                    assert_eq!(at(&mut t, new_due), Some((2, 0, new_due)));
                    assert_eq!(t.clock.mode(), Mode::Running);
                    assert!(fresh.valid());
                } else {
                    assert_eq!(at(&mut t, old_due), None);
                    assert_eq!(t.clock.status().fault, Some(Fault::Late));
                    assert_eq!(t.clock.status().max_late_us, old_due - new_due);
                    assert_eq!(t.clock.status().losses, 1);
                    assert_eq!(t.timing.admitted, 0);
                    assert!(!fresh.valid());
                    assert_eq!(at(&mut t, old_due + 100_000), None);
                }
                assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
            }
        }
    }

    #[test]
    fn an_old_sleep_after_a_loss_cannot_change_a_resume_deadline_or_its_cutoff() {
        for rate in RATES {
            // Editor latency and the remaining wait use a single allowance.
            // The first pair is already due at the time of the sample.
            let tail = 500;
            for command_age in [999, rate.timeout_us() - tail - 1, rate.timeout_us() - tail] {
                let mut clock = Clock::default();
                clock
                    .from_render_sample(Some(rate), 0, 0, command_age)
                    .unwrap();
                clock.observe(1, 0, 0).unwrap();
                assert_eq!(clock.deadline_us(), Some(0));
                let outcome = clock.poll(command_age + tail, |_| true);
                if command_age + tail < rate.timeout_us() {
                    assert_eq!(outcome.unwrap().unwrap().part, 0);
                } else {
                    assert_eq!(outcome, Err(Fault::Late));
                }
            }
            for late in [0, rate.timeout_us() - 1, rate.timeout_us(), 11_000] {
                let (c, l, wire) = setup();
                let retired = simulated_running(&c, rate);
                assert_eq!(at(&mut c.mtc.lock(), 0), Some((1, 0, 0)));
                l.observe_mtc(&Engine::default(), 1);
                assert!(!retired.valid());
                {
                    let mut t = c.mtc.lock();
                    t.update();
                    assert_eq!(t.clock.status().fault, Some(Fault::Reference));
                }
                let current = arm(&c, 1, None, 0, 2);
                l.mtc.source.reject(1);
                let mut t = c.mtc.lock();
                let result = at(&mut t, 2_000 + late);
                if late < rate.timeout_us() {
                    assert_eq!(result, Some((2, 0, 2_000)));
                    assert!(current.valid());
                } else {
                    assert_eq!(result, None);
                    assert_eq!(t.clock.status().fault, Some(Fault::Late));
                    assert_eq!(t.clock.status().losses, 2);
                    assert!(!current.valid());
                }
                assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
            }
        }
    }

    #[test]
    fn an_expired_wakeup_cannot_dispatch_after_withdrawal_or_close() {
        for rate in RATES {
            for path in 0..5 {
                let (mut c, l, wire) = setup();
                let old = simulated_running(&c, rate);
                assert_eq!(at(&mut c.mtc.lock(), 0), Some((1, 0, 0)));
                let due = c.mtc.lock().clock.deadline_us().unwrap();
                match path {
                    0 => c.stop_mtc(),
                    1 => {
                        c.command("MIDI OFF OUT 7 1").unwrap();
                    }
                    2 => c.off(),
                    3 => l.observe_mtc(&Engine::default(), 1),
                    _ => old.revoke(),
                }
                assert!(!old.valid());
                let mut t = c.mtc.lock();
                for when in [due, due + 11_000, due + WATCHDOG_US] {
                    assert_eq!(at(&mut t, when), None);
                }
                assert_eq!(
                    t.clock.mode(),
                    if path < 3 { Mode::Off } else { Mode::Lost }
                );
                assert_eq!(t.clock.deadline_us(), None);
                assert!(wire.try_recv().is_err());
            }
        }
    }

    #[test]
    fn early_regressive_and_stalled_wakes_never_authorize_a_quarter() {
        for rate in RATES {
            for (wake, expected) in [(0, Fault::Regression), (WATCHDOG_US, Fault::Reference)] {
                let (c, _, wire) = setup();
                let current = simulated_running(&c, rate);
                let mut t = c.mtc.lock();
                assert_eq!(at(&mut t, 0), Some((1, 0, 0)));
                let due = t.clock.deadline_us().unwrap();
                for _ in 0..64 {
                    assert_eq!(at(&mut t, due - 1), None);
                    assert_eq!(t.clock.deadline_us(), Some(due));
                }
                assert_eq!(at(&mut t, wake), None);
                assert_eq!(t.clock.status().fault, Some(expected));
                assert_eq!(t.clock.status().losses, 1);
                assert!(!current.valid());
                assert_eq!(at(&mut t, WATCHDOG_US + 1), None);
                assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
            }
        }
    }

    #[test]
    fn reusing_a_port_number_rejects_stale_wakes_closures_and_failures() {
        for rate in RATES {
            let (mut c, l, old_wire) = setup();
            let old = simulated_running(&c, rate);
            assert_eq!(at(&mut c.mtc.lock(), 0), Some((1, 0, 0)));
            let stale_deadline = c.mtc.lock().clock.deadline_us().unwrap();
            c.command("MIDI OFF OUT 7 1").unwrap();
            assert!(!old.valid());
            let (generation, wire) = c.memory_output(7).unwrap();
            assert_eq!(generation, 2);
            assert!(!c.sending_mtc());
            assert_eq!(at(&mut c.mtc.lock(), 1_000), None);
            let current = arm(&c, generation, Some(rate), 2, 2);
            assert!(c.command("MIDI OFF OUT 7 1").is_err());
            assert!(c.mtc_command("MTCOUT OFF 4 1", 2, play(2)).is_err());
            l.mtc.source.reject(1);
            old.revoke();
            let mut t = c.mtc.lock();
            assert!(!t.clock.fail(1));
            let due = t.clock.deadline_us().unwrap();
            assert!(stale_deadline < due);
            assert_eq!(at(&mut t, stale_deadline), None);
            assert_eq!(at(&mut t, due), Some((2, 0, due)));
            assert_eq!(t.clock.status().losses, 0);
            assert!(current.valid());
            assert_eq!(old_wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
            assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        }
    }
}

// The native tests put a barrier inside write_quarter and write_locate.
// Here script the lifetime of the retained witness, without starting the
// clock thread, sleeping, using a driver or relying on scheduling luck.
mod withdrawal {
    use super::*;
    use std::sync::atomic::AtomicBool;

    pub(super) fn scripted(control: &Control) -> Arc<AtomicBool> {
        let flag = Arc::new(AtomicBool::new(true));
        let mut state = control.mtc.lock();
        state.destination = Some(Box::from(control.target(7, 1).unwrap().0));
        state.retiring = Some(((7, 1, 1), Fence::Scripted(flag.clone())));
        flag
    }

    #[test]
    fn repeated_stop_and_removal_keep_the_exact_address_until_return() {
        let (mut c, l, old_wire) = setup();
        c.targets.get_mut(&7).unwrap().id = "old".into();
        let active = simulated_running(&c, Rate::F25);
        let flag = scripted(&c);
        for cmd in ["MTCOUT OFF 7 1", "MTCOUT OFF", "MTCOUT STATUS 12"] {
            let reply = c.mtc_command(cmd, 2, still()).unwrap();
            assert!(reply.contains("state=OFF generation=1 port=- lease=- rate=25"));
            assert!(reply.ends_with(" fault=- pending=7:1:1"), "{reply}");
            assert!(!active.valid());
        }
        let diag = c.mtc_command("MTCOUT DIAG 8", 2, still()).unwrap();
        assert!(!diag.contains("pending="));
        assert!(c.mtc_command("MTCOUT OFF 12 0", 2, still()).is_err());
        c.off();
        assert_eq!(old_wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
        for command in [
            "MIDI INPUT 70 6F6C64 REMOTE",
            "MIDI INPUT 71 4142 MTC",
            "MIDI INPUT 72 4142 REMOTE+CLOCK",
            "MIDI OUTPUT 73 6F6C64",
        ] {
            assert!(
                c.command(command).unwrap_err().contains("retrait MTC"),
                "{command}"
            );
        }
        let (g, current) = c.memory_output(7).unwrap();
        assert_eq!(g, 2);
        let (_, other) = c.memory_output(8).unwrap();
        assert!(c
            .clock_command("MCLOCK START 8 3 120000")
            .unwrap_err()
            .contains("retrait MTC"));
        assert!(c
            .clock_command("MCLOCK RESUME 1")
            .unwrap_err()
            .contains("retrait MTC"));
        let independent = c.lease(8, 3).unwrap();
        assert!(independent.valid());
        let locate = "MTCOUT LOCATE 12 7 2 6D6F636B2D6F75742D37 25 1 2 3723160";
        let start = "MTCOUT START 9 8 3 6D6F636B2D6F75742D38 30 1 2";
        for (cmd, sample) in [(locate, still()), (start, play(0))] {
            let reply = c.mtc_command(cmd, 2, sample).unwrap_err();
            assert!(reply.contains("engagée sur 7:1:1"), "{reply}");
            assert!(c.mtc.worker.is_none());
        }
        assert!(c
            .mtc_command("MTCOUT OFF", 2, still())
            .unwrap()
            .ends_with(" pending=7:1:1"));
        assert!(current.try_recv().is_err() && other.try_recv().is_err());
        assert!(independent.valid());
        flag.store(false, Ordering::Release);
        let ready = c.mtc_command("MTCOUT STATUS 8", 2, still()).unwrap();
        assert!(c.mtc.lock().destination.is_none());
        assert!(independent.valid());
        assert!(!ready.contains("pending="));
        assert!(ready.contains("state=OFF generation=1"));
        assert!(current.try_recv().is_err() && other.try_recv().is_err());
        c.mtc.lock().epoch = Some(Instant::now());
        let located = c.mtc_command(locate, 2, still()).unwrap();
        assert!(located.contains("state=OFF generation=2"));
        assert_eq!(
            current.try_recv().unwrap(),
            [0xf0, 0x7f, 0x7f, 1, 1, 33, 2, 3, 4, 0xf7]
        );
        l.mtc.source.reject(1);
        assert!(c.mtc_command(locate, 2, still()).is_err());
        assert!(c.mtc_command("MTCOUT OFF 24 1", 2, still()).is_err());
        assert!(other.try_recv().is_err() && current.try_recv().is_err());
    }

    #[test]
    fn loss_needs_an_explicit_rearm_even_when_the_pending_write_returns() {
        let (mut c, l, wire) = setup();
        let first = simulated_running(&c, Rate::F24);
        let pending = scripted(&c);
        l.mtc.source.reject(1);
        assert!(!first.valid());
        let lost = c.mtc_command("MTCOUT STATUS 8", 2, play(10)).unwrap();
        assert!(lost.contains("state=LOST generation=1 port=7 lease=1 rate=24"));
        assert!(lost.ends_with(" pending=7:1:1"));
        let error = c
            .mtc_command("MTCOUT RESUME 9 1 2", 2, play(10))
            .unwrap_err();
        assert!(error.contains("engagée sur 7:1:1"));
        assert!(c.mtc.worker.is_none());
        pending.store(false, Ordering::Release);
        let ready = c.mtc_command("MTCOUT STATUS 9", 2, play(10)).unwrap();
        assert!(ready.contains("state=LOST generation=1"));
        assert!(!ready.contains("pending="));
        assert!(wire.try_recv().is_err());
        let lease = c.target(7, 1).unwrap().1.mtc_lease().unwrap();
        let route = Route {
            port: 7,
            generation: 1,
            lease: Some(lease.clone()),
        };
        let mut state = c.mtc.lock();
        state.epoch = Some(Instant::now());
        state.check(play(10), 1, Mode::Lost).unwrap();
        state.begin(None, play(10), 0, route).unwrap();
        drop(state);
        l.mtc.source.reject(1);
        first.revoke();
        assert!(c.mtc_command("MTCOUT OFF 3 1", 2, still()).is_err());
        assert!(lease.valid());
        assert!(c
            .mtc_command("MTCOUT STATUS 7", 2, play(10))
            .unwrap()
            .contains("state=RUNNING generation=2"));
        assert!(c.mtc.worker.is_none() && wire.try_recv().is_err());
    }

    #[test]
    fn retirement_protects_the_physical_key_but_keeps_other_remote_ports_available() {
        struct Memory;
        impl Provider for Memory {
            fn list(&mut self) -> io::Result<Vec<Endpoint>> {
                panic!("unexpected enumeration")
            }
            fn input(&mut self, id: &str) -> io::Result<Input> {
                assert_eq!(id, "other");
                Ok(Input::memory().0)
            }
            fn output(&mut self, _: &str) -> io::Result<Output> {
                panic!("unexpected opening")
            }
        }

        let (mut c, _, _) = setup();
        c.provider = Box::new(Memory);
        let active = simulated_running(&c, Rate::Drop2997);
        let flag = scripted(&c);
        c.off();
        assert!(!active.valid());
        assert!(c.memory_output(7).is_err());
        assert!(c.command("MIDI INPUT 12 6F74686572 REMOTE").is_ok());
        assert!(c.mtc.retiring(Some("mock-out-7")));
        assert!(!c.mtc.retiring(Some("Mock-out-7")));
        flag.store(false, Ordering::Release);
        let (generation, wire) = c.memory_output(7).unwrap();
        assert_eq!(generation, 3);
        assert!(!c.mtc.retiring(None));
        assert!(!c.conducting() && !c.sending_mtc() && c.mtc.worker.is_none());
        assert!(wire.try_recv().is_err());
    }

    #[test]
    fn occupied_port_refuses_manual_send_without_a_spurious_fault() {
        let (mut c, _listener, wire) = setup();
        let busy = c.target(7, 1).unwrap().1.mtc_lease().unwrap();
        assert!(c.command("MIDI SEND 7 F8").is_err());
        assert!(busy.valid() && c.target(7, 1).is_ok() && wire.try_recv().is_err());
        busy.revoke();
        c.command("MIDI SEND 7 F8").unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf8]);
        assert!(wire.try_recv().is_err());
    }
}

#[path = "mtc_transitions.rs"]
mod transitions;

#[test]
fn guarded_note_keeps_its_release_path_across_location_and_clock_requests() {
    let (mut c, _listener, wire) = setup();
    c.command("MIDI NOTE 7 1 10 913C58").unwrap();
    for (command, sample) in [(LOCATE, still()), (START, play(0))] {
        let error = c.mtc_command(command, 2, sample).unwrap_err();
        assert!(
            error.contains("relâcher les notes MIDI protégées"),
            "{error}"
        );
    }
    assert!(!c.sending_mtc());
    c.command("MIDI NOTE 7 1 10 813C00").unwrap();
    assert_eq!(wire.try_recv().unwrap(), [0x91, 60, 88]);
    assert_eq!(wire.try_recv().unwrap(), [0x81, 60, 0]);
    assert!(wire.try_recv().is_err());
    c.mtc_command(LOCATE, 2, still()).unwrap();
    assert_eq!(wire.try_recv().unwrap().len(), 10);
}

#[test]
fn ports_read_does_not_feed_the_mtc_reference_or_pulse_the_driver() {
    let (mut c, _listener, wire) = setup();
    let lease = simulated_running(&c, Rate::F25);
    let mut simulated = 0;
    for ms in 0..=250 {
        let before = c.mtc.lock().clock.status();
        let read = c
            .mtc_command(
                "MTCOUT STATUS 7300000000000000012",
                4,
                Sample { ms, ..play(ms) },
            )
            .unwrap();
        assert!(read.starts_with(
            "MTCOUT STATUS #7300000000000000012 state=RUNNING generation=1 port=7 lease=1 "
        ));
        assert_eq!(before, c.mtc.lock().clock.status());
        assert!(c
            .command("MIDI STATUS 7300000000000000013")
            .unwrap()
            .contains("@1@ON@0@0@"));
        assert!(lease.valid());
        // Only this simulated timer advances the MTC stream. No render
        // reference has arrived since the sample at zero.
        c.mtc.lock().poll_at(ms * 1000, |_, quarter| {
            assert_eq!(quarter.at_us, simulated * 10_000);
            simulated += 1;
            (true, 0)
        });
    }
    assert_eq!(simulated, 25);
    assert!(!lease.valid());
    for _ in 0..3 {
        let lost = c
            .mtc_command("MTCOUT STATUS 7300000000000000014", 4, play(251))
            .unwrap();
        assert!(
            lost.contains(" state=LOST ") && lost.contains(" fault=REFERENCE"),
            "{lost}"
        );
    }
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
    assert!(c.mtc.worker.is_none());
}
