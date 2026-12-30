use super::*;
use crate::midi_hub::{pair, Listener, Provider};
use lanterne::midi_native::{Endpoint, Input, Output};
use std::{io, sync::mpsc, thread};

struct NoDevices;
impl Provider for NoDevices {
    fn list(&mut self) -> io::Result<Vec<Endpoint>> {
        panic!("no enumeration")
    }
    fn input(&mut self, _: &str) -> io::Result<Input> {
        panic!("no physical input")
    }
    fn output(&mut self, _: &str) -> io::Result<Output> {
        panic!("no physical output")
    }
}
fn start() -> (Control, Listener) {
    pair(Box::new(NoDevices))
}
use lanterne::session::Session;

#[test]
fn status_and_invalid_requests_never_open_a_driver_or_create_a_thread() {
    let (mut control, mut listener) = start();
    let initial = control.clock_command("MCLOCK STATUS 77").unwrap();
    assert!(initial.starts_with(
        "MCLOCK STATUS #77 port=- lease=- generation=0 state=OFF bpm_milli=0 ticks=0 "
    ));
    let (generation, wire) = control.memory_output(6).unwrap();
    assert_eq!(generation, 1);
    for line in [
        "MCLOCK START 7 1 120000",
        "MCLOCK START 6 1 29999",
        "MCLOCK START 6 1 300001",
        "MCLOCK START 6 2 120000",
        "MCLOCK START 6 1 120000 SAVE",
        "MCLOCK STATUS 0",
        "MCLOCK STATUS +1",
        "MCLOCK STATUS 5 GO",
        "MCLOCK STATUS 18446744073709551616",
        "MCLOCK TEMPO 0 100000",
        "MCLOCK RESUME 1",
        "MCLOCK STOP",
        "MCLOCK OFF -2",
        "MCLOCK OFF 8",
        "MCLOCK START 6 1 120000\n",
        "MCLOCK START ６ 1 120000",
        "MCLOCK START 6 1 12.5",
    ] {
        assert!(control.clock_command(line).is_err(), "{line}");
    }
    let cue = control.lease(6, generation).unwrap();
    assert!(control.clock_command("MCLOCK START 6 1 120000").is_err());
    assert!(cue.valid());
    assert_eq!(initial, control.clock_command("MCLOCK STATUS 77").unwrap());
    assert!(!control.has_master() && control.music.worker.is_none());
    assert_eq!(listener.poll(Instant::now()).count(), 0);
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn dedicated_timer_drives_only_f8_and_stops_before_releasing_output() {
    let (mut control, mut listener) = start();
    let (_, wire) = control.memory_output(7).unwrap();
    let (_, other) = control.memory_output(8).unwrap();
    let first = control.clock_command("MCLOCK START 7 1 30000").unwrap();
    assert!(first.contains("port=7 lease=1 generation=1 state=RUNNING"));
    assert!(control.conducting() && control.has_master());
    for line in [
        "MIDI SEND 7 F8",
        "MIDI SEND 7 903C7F",
        "MIDI OFF OUT 7 2",
        "MIDI INPUT 12 6D6F636B2D6F75742D37 REMOTE",
        "MIDI INPUT 7 4142 MTC",
    ] {
        assert!(control.command(line).is_err(), "{line}");
    }
    control.command("MIDI SEND 8 B00103").unwrap();
    assert_eq!(
        other.recv_timeout(Duration::from_secs(1)).unwrap(),
        vec![0xb0, 1, 3]
    );
    assert!(control.lease(7, 1).is_err());
    assert!(control.clock_command("MCLOCK START 8 2 120000").is_err());
    assert!(control.clock_command("MCLOCK OFF 2").is_err());
    assert!(control.clock_command("MCLOCK RESUME 1").is_err());
    assert!(control.clock_command("MCLOCK TEMPO 2 120000").is_err());
    assert!(control.command("MIDI STATUS 1").unwrap().contains("@1@ON@"));
    for _ in 0..3 {
        assert_eq!(
            wire.recv_timeout(Duration::from_secs(2)).unwrap(),
            vec![0xf8]
        );
    }
    // The driver can deliver the third pulse while the clock still
    // holds its lock. Reproduce this interleaving: Start is immediate,
    // Tick is coalesced and delivered on the next available render.
    let mut signals = {
        let _pulse = control.music.lock();
        listener.poll(Instant::now()).collect::<Vec<_>>()
    };
    assert_eq!(signals.len(), 1);
    let until = Instant::now() + Duration::from_secs(1);
    while signals.len() < 2 && Instant::now() < until {
        signals.extend(listener.poll(Instant::now()));
        thread::yield_now();
    }
    assert!(
        matches!(
            signals.as_slice(),
            [
                Signal::Clock(
                    7,
                    ClockState {
                        mode: ClockMode::Wait,
                        ..
                    },
                    ClockChange::Start
                ),
                Signal::Clock(7, ClockState { ticks: 3.., .. }, ClockChange::Tick)
            ]
        ),
        "{signals:?}"
    );
    let result = control.clock_command("MCLOCK TEMPO 1 60000").unwrap();
    assert!(result.contains("generation=1 state=RUNNING bpm_milli=60000"));
    assert_eq!(
        wire.recv_timeout(Duration::from_secs(2)).unwrap(),
        vec![0xf8]
    );
    let result = control.clock_command("MCLOCK OFF 1").unwrap();
    assert!(result.contains("port=- lease=- generation=1 state=OFF"));
    assert!(!control.conducting());
    assert_eq!(
        listener.poll(Instant::now()).collect::<Vec<_>>(),
        vec![Signal::ResetTime]
    );
    assert_eq!(listener.poll(Instant::now()).len(), 0);
    assert!(control.lease(7, 1).is_ok());
    assert!(wire.try_iter().all(|packet| packet == [0xf8]));
    assert_eq!(
        wire.recv_timeout(Duration::from_millis(60)),
        Err(mpsc::RecvTimeoutError::Timeout)
    );
    control.command("MIDI SEND 7 903C7F").unwrap();
    assert_eq!(
        wire.recv_timeout(Duration::from_secs(1)).unwrap(),
        [0x90, 60, 127]
    );
    let result = control.clock_command("MCLOCK START 7 1 80000").unwrap();
    assert!(result.contains("generation=2 state=RUNNING"));
    assert!(control.clock_command("MCLOCK OFF 1").is_err());
    control.command("MIDI OFF OUT 7 1").unwrap();
    assert!(!control.conducting());
    assert!(control.clock_command("MCLOCK START 7 1 80000").is_err());
    // The manual ON predates the clock. Closing the port owes precisely
    // its targeted OFF and must never emit another timing pulse.
    assert_eq!(
        wire.recv_timeout(Duration::from_secs(1)).unwrap(),
        [0x80, 60, 0]
    );
    assert_eq!(
        wire.recv_timeout(Duration::from_secs(1)),
        Err(mpsc::RecvTimeoutError::Disconnected)
    );
}

#[test]
fn revoke_is_loss_and_recovery_requires_a_new_ticket_and_a_new_segment() {
    let (mut control, mut listener) = start();
    let (_, wire) = control.memory_output(2).unwrap();
    control.clock_command("MCLOCK START 2 1 30000").unwrap();
    assert_eq!(wire.recv_timeout(Duration::from_secs(2)).unwrap(), [0xf8]);
    let revoked = {
        let mut t = control.music.lock();
        let revoked = t.route.as_ref().unwrap().lease.clone();
        revoked.revoke();
        let now = t.now();
        t.poll(now);
        revoked
    };
    assert!(control
        .clock_command("MCLOCK STATUS 3")
        .unwrap()
        .contains("fault=OUTPUT"));
    assert!(control.command("MIDI SEND 2 F8").is_err());
    assert!(control.lease(2, 1).is_err());
    let pending: Vec<_> = listener.poll(Instant::now()).collect();
    assert!(matches!(
        pending.last(),
        Some(Signal::Clock(2, _, ClockChange::Tick))
    ));
    assert!(matches!(
        listener.poll(Instant::now()).next(),
        Some(Signal::Clock(2, _, ClockChange::Lost))
    ));
    let resumed = control.clock_command("MCLOCK RESUME 1").unwrap();
    assert!(resumed.contains("generation=2 state=RUNNING") && resumed.contains("losses=1"));
    assert!(!revoked.valid());
    assert!(control.clock_command("MCLOCK TEMPO 1 50000").is_err());
    assert!(matches!(
        listener.poll(Instant::now()).next(),
        Some(Signal::Clock(2, _, ClockChange::Continue))
    ));
    assert_eq!(wire.recv_timeout(Duration::from_secs(2)).unwrap(), [0xf8]);
    control.command("MIDI OFF").unwrap();
    assert_eq!(control.music.port(), None);
    assert_eq!(
        listener.poll(Instant::now()).next(),
        Some(Signal::ResetTime)
    );
}

#[test]
fn first_poll_sees_start_resume_and_off_even_when_the_worker_holds_the_pulse_lock() {
    let (mut control, mut listener) = start();
    let (_, _wire) = control.memory_output(2).unwrap();
    control.clock_command("MCLOCK START 2 1 30000").unwrap();
    {
        let mut t = control.music.lock();
        assert!(matches!(
            listener.poll(Instant::now()).next(),
            Some(Signal::Clock(2, _, ClockChange::Start))
        ));
        assert_eq!(listener.poll(Instant::now()).len(), 0);
        t.clock.fail();
    }
    control.clock_command("MCLOCK RESUME 1").unwrap();
    {
        let _pulse = control.music.lock();
        assert!(matches!(
            listener.poll(Instant::now()).next(),
            Some(Signal::Clock(2, _, ClockChange::Continue))
        ));
        assert_eq!(listener.poll(Instant::now()).len(), 0);
    }
    control.command("MIDI OFF").unwrap();
    let _pulse = control.music.lock();
    assert_eq!(
        listener.poll(Instant::now()).collect::<Vec<_>>(),
        [Signal::ResetTime]
    );
    assert_eq!(listener.poll(Instant::now()).len(), 0);
}

#[test]
fn sampling_on_render_boundaries_keeps_intermediate_cues_and_holds_at_loss() {
    let (control, mut listener) = start();
    let (output, _wire) = lanterne::midi_native::Output::memory();
    let mut s = Session::default();
    for command in [
        "PATCH 1 1 1 DIM16",
        "SELECT 1",
        "SET DIM 32123",
        "STORE 1:1 0",
        "SET DIM 9876",
        "STORE 1:2 0",
        "CLEAR",
        "LINK 1:1 MM 44",
        "LINK 1:2 MM 45",
        "TC ADD 0 1:1",
        "TC ADD 500 1:2",
        "TC ADD 1000 1:1",
    ] {
        s.execute(command, 0).unwrap();
    }
    let mut router = crate::midi_driver::Router::default();
    let mut triggers = Vec::new();
    let start = Instant::now();
    {
        let mut slots = control.locked();
        let mut t = control.music.lock();
        t.route = Some(Route {
            port: 6,
            generation: 1,
            lease: output.clock_lease().unwrap(),
        });
        t.clock.start(300000, 0).unwrap();
        t.start_generation = 1;
        slots.tempo = t.origin();
    }
    for frame in 0..=19 {
        let ms = frame * 25;
        {
            let mut slots = control.locked();
            let mut t = control.music.lock();
            if frame == 12 {
                t.clock.resume(ms * 1000).unwrap();
                slots.tempo = t.origin();
            }
            if (1..=8).contains(&frame) || frame > 12 {
                for _ in 0..3 {
                    let due = t.clock.deadline_us().unwrap();
                    t.clock.poll(due, |byte| byte == 0xf8).unwrap().unwrap();
                }
            }
            if frame == 8 {
                t.clock.fail();
            }
        }
        router.poll(
            &mut listener,
            &mut s.engine,
            start + Duration::from_millis(ms),
            ms,
            |_, _, _, _| panic!(),
        );
        triggers.extend(s.engine.drive(ms).into_iter().map(|event| event.2.unwrap()));
        if (8..=12).contains(&frame) {
            assert_eq!(&s.engine.frames(ms)[&1][..2], &9876u16.to_be_bytes());
            assert_eq!(triggers, [44, 45]);
        }
    }
    assert_eq!(triggers, [44, 45]);
    {
        let mut t = control.music.lock();
        for _ in 0..3 {
            let due = t.clock.deadline_us().unwrap();
            t.clock.poll(due, |byte| byte == 0xf8).unwrap();
        }
    }
    router.poll(
        &mut listener,
        &mut s.engine,
        start + Duration::from_millis(500),
        500,
        |_, _, _, _| panic!(),
    );
    assert_eq!(s.engine.drive(500)[0].2, Some(44));
    assert!(s.engine.drive(600).is_empty());
    control.stop_clock();
}

#[test]
fn global_off_invalidates_cue_and_tempo_before_the_input_guard_returns() {
    let (mut control, mut listener) = start();
    let (g, cue_wire) = control.memory_output(7).unwrap();
    let cue = control.lease(7, g).unwrap();
    let (g, clock_wire) = control.memory_output(8).unwrap();
    let route = control.issue_clock(8, g).unwrap();
    let clock = route.lease.clone();
    {
        let mut slots = control.locked();
        let mut t = control.music.lock();
        t.route = Some(route);
        t.clock.start(120000, 0).unwrap();
        t.start_generation = 1;
        slots.tempo = t.origin();
    }
    assert!(control.music.worker.is_none());
    let mut held = listener.poll(Instant::now());
    assert!(matches!(
        held.next(),
        Some(Signal::Clock(8, _, ClockChange::Start))
    ));
    let (done, wait) = mpsc::channel();
    let editor = thread::spawn(move || {
        let result = control.command("MIDI OFF");
        done.send(result).unwrap();
        control
    });
    // Keep delivery in progress. Neither output may admit a last group
    // while the editor is waiting for this generation of inputs to finish.
    let closed = cue_wire.recv_timeout(Duration::from_secs(2));
    let sent = cue.send(Instant::now(), &[[0x90, 22, 64], [0x80, 22, 0]]);
    let old = cue_wire.try_recv();
    let tempo = clock_wire.recv_timeout(Duration::from_secs(2));
    let pending = wait.try_recv();
    drop(held);
    let control = editor.join().unwrap();
    assert!(
        sent.is_err(),
        "MIDI OFF admitted a cue while awaiting the input guard: {old:?}"
    );
    assert_eq!(closed, Err(mpsc::RecvTimeoutError::Disconnected));
    assert_eq!(old, Err(mpsc::TryRecvError::Disconnected));
    assert_eq!(tempo, Err(mpsc::RecvTimeoutError::Disconnected));
    assert_eq!(pending, Err(mpsc::TryRecvError::Empty));
    assert_eq!(wait.try_recv().unwrap().unwrap(), "MIDI OFF");
    assert!(!cue.valid() && !clock.valid() && !control.conducting());
    assert_eq!(
        listener.poll(Instant::now()).collect::<Vec<_>>(),
        [Signal::ResetTime]
    );
    assert_eq!(listener.poll(Instant::now()).count(), 0);
}

#[test]
fn targeted_off_withdraws_the_output_before_waiting_for_an_input_batch() {
    let (mut control, _) = start();
    let (_, wire) = control.memory_output(7).unwrap();
    control.command("MIDI SEND 7 903C7F").unwrap();
    assert_eq!(wire.try_recv().unwrap(), [0x90, 60, 127]);
    // Reserve a clock without starting a timer. The input lock mimics a
    // render batch being applied while the editor removes just this port.
    let route = control.issue_clock(7, 1).unwrap();
    control.music.lock().route = Some(route);
    let shared = control.shared.clone();
    let held = shared.lock().unwrap();
    let editor = thread::spawn(move || control.command("MIDI OFF OUT 7 1"));
    let off = wire.recv_timeout(Duration::from_secs(2));
    let waiting = !editor.is_finished();
    drop(held);
    assert_eq!(editor.join().unwrap().unwrap(), "MIDI OFF OUT 7");
    assert!(waiting);
    assert_eq!(off.unwrap(), [0x80, 60, 0]);
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
}
