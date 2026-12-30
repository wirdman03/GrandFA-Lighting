//! Manual control of the render queue and its send lock. All datagrams are
//! emitted to our own loopback receiver and no external service is contacted.
use super::*;
use std::sync::mpsc::{self, Receiver};

fn fixture() -> (Control, Outlet, UdpSocket, Receiver<Call>) {
    let rx = UdpSocket::bind("127.0.0.1:0").unwrap();
    rx.set_read_timeout(Some(Duration::from_secs(1))).unwrap();
    let (control, mut port) = start();
    // Hold the exact production queue at capacity without a scheduler race.
    let (tx, queued) = sync_channel(64);
    port.queue = tx;
    configure(&control, &rx, 0);
    (control, port, rx, queued)
}

fn configure(control: &Control, rx: &UdpSocket, generation: u64) {
    let n = rx.local_addr().unwrap().port();
    control
        .command(&format!("BRIDGE TARGET {generation} 127.0.0.1 {n}"))
        .unwrap();
    control
        .command(&format!("BRIDGE ARM {}", generation + 1))
        .unwrap();
}

fn mapped_engine(rx: &UdpSocket) -> (Engine, String) {
    let mut engine = Engine::default();
    let key = format!(
        "Q1:127.0.0.1:{}:{}",
        rx.local_addr().unwrap().port(),
        "A".repeat(64)
    );
    for line in [
        "PATCH 1 1 1 DIM",
        "SELECT 1",
        "SET DIM 30000",
        "STORE 1:1 0",
        "STORE 2:1 0",
        "STORE 1:2 0",
        "CLEAR",
        "LINK 1:1 MM 11",
        "LINK 2:1 MM 22",
    ] {
        engine.apply(line, 0).unwrap();
    }
    engine
        .apply(&format!("MAPSET 1:1 1 2F61 I 42 {key}"), 0)
        .unwrap();
    (engine, format!("1@{key}"))
}

fn expect(wire: &UdpSocket, bytes: &[u8]) {
    let mut buf = [0; 256];
    let (n, from) = wire.recv_from(&mut buf).unwrap();
    assert_eq!(from.ip(), std::net::Ipv4Addr::LOCALHOST);
    assert_eq!(&buf[..n], bytes);
}

fn quiet(wire: &UdpSocket) {
    wire.set_nonblocking(true).unwrap();
    let result = wire.recv(&mut [0; 256]);
    wire.set_nonblocking(false).unwrap();
    assert_eq!(result.unwrap_err().kind(), std::io::ErrorKind::WouldBlock);
}

#[test]
fn off_and_detach_revoke_before_the_send_lock_returns() {
    for detach in [false, true] {
        let (control, mut out, wire, queue) = fixture();
        control.command("BRIDGE LINK 2 ON").unwrap();
        out.launch(1, Some(11), None);
        let mut call = queue.try_recv().unwrap();
        let mut held = out.shared.state.lock().unwrap();
        let (signal, entered) = mpsc::sync_channel(0);
        thread::scope(|scope| {
            let actor = scope.spawn(|| {
                signal.send(()).unwrap();
                if detach {
                    control.off();
                } else {
                    assert_eq!(
                        control.command("BRIDGE OFF").unwrap(),
                        "BRIDGE OFF generation=4"
                    );
                }
            });
            entered.recv_timeout(Duration::from_secs(2)).unwrap();
            let until = Instant::now() + Duration::from_secs(1);
            while out.shared.epoch.load(Acquire) != 0 && Instant::now() < until {
                thread::sleep(Duration::from_millis(1));
            }
            // Force even a fresh timestamp, so expiry cannot hide a missing
            // revocation. The old generation and launch token stay identical.
            call.issued = Instant::now();
            out.shared.deliver_locked(&mut held, call, State::emit);
            let sent = held.sent;
            drop(held);
            actor.join().unwrap();
            assert_eq!(sent, 0, "packet handed off while OFF was waiting");
        });
        assert_eq!(control.command("BRIDGE STATUS 8").unwrap(),"BRIDGE STATUS #8 generation=4 state=OFF ip=- port=- sent=0 errors=0 dropped=1 linked=0 mapped=0");
        quiet(&wire);
    }
}

#[test]
fn disabled_numbers_cannot_starve_an_authorised_parameter() {
    let (control, mut out, wire, queue) = fixture();
    let (engine, token) = mapped_engine(&wire);
    let edition = engine.map_edition((1, 1)).unwrap();
    control
        .admit(2, edition.identity, edition.clone(), &[&token])
        .unwrap();
    for _ in 0..64 {
        out.launch(2, Some(22), None);
    }
    out.launch(1, Some(11), Some(edition));
    assert_eq!(
        out.shared.dropped.load(Relaxed),
        0,
        "authorised parameter lost"
    );
    out.shared.deliver(queue.try_recv().unwrap());
    assert!(queue.try_recv().is_err());
    expect(&wire, b"/a\0\0,i\0\0\0\0\0*");
    quiet(&wire);
}

#[test]
fn inactive_parameters_cannot_starve_an_authorised_number() {
    let (control, mut out, wire, queue) = fixture();
    let (mut engine, _) = mapped_engine(&wire);
    engine.apply("UNLINK 1:1 MM", 0).unwrap();
    control.command("BRIDGE LINK 2 ON").unwrap();
    for _ in 0..64 {
        out.launch(1, None, engine.map_edition((1, 1)));
    }
    out.launch(2, Some(22), None);
    assert_eq!(
        out.shared.dropped.load(Relaxed),
        0,
        "authorised number lost"
    );
    out.shared.deliver(queue.try_recv().unwrap());
    assert!(queue.try_recv().is_err());
    expect(&wire, &video::osc("CUE", "22").unwrap());
    quiet(&wire);
}

#[test]
fn inactive_map_on_another_sequence_does_not_consume_the_selected_cue_capacity() {
    let (control, mut out, wire, queue) = fixture();
    let (mut engine, token) = mapped_engine(&wire);
    let selected = engine.map_edition((1, 1)).unwrap();
    engine
        .apply(
            &format!(
                "MAPSET 2:1 1 2F62 I 7 {}",
                token.strip_prefix("1@").unwrap()
            ),
            0,
        )
        .unwrap();
    control
        .admit(2, selected.identity, selected.clone(), &[&token])
        .unwrap();
    for _ in 0..64 {
        out.launch(2, Some(22), engine.map_edition((2, 1)));
    }
    out.launch(1, Some(11), Some(selected));
    assert_eq!(
        out.shared.dropped.load(Relaxed),
        0,
        "another inactive map exhausted the queue"
    );
    out.shared.deliver(queue.try_recv().unwrap());
    assert!(queue.try_recv().is_err());
    expect(&wire, b"/a\0\0,i\0\0\0\0\0*");
    quiet(&wire);
}

#[test]
fn invalid_and_delayed_withdrawals_leave_a_rearmed_selection_intact() {
    let (control, mut port, wire, queue) = fixture();
    let (engine, token) = mapped_engine(&wire);
    let edition = engine.map_edition((1, 1)).unwrap();
    control.command("BRIDGE LINK 2 ON").unwrap();
    control
        .admit(3, edition.identity, edition.clone(), &[&token])
        .unwrap();
    let before = control.command("BRIDGE STATUS 1").unwrap();
    for bad in [
        "BRIDGE OFF 4",
        "BRIDGE OFF junk",
        "BRIDGE OFF 4 1:1",
        "BRIDGE OFFLINE",
        "OTHER OFF",
        "BRIDGE LINK 3 OFF",
        "BRIDGE UNMAP 4 2:1",
        "BRIDGE UNMAP 4 1:1 EXTRA",
    ] {
        assert!(control.command(bad).is_err(), "{bad}");
        assert_eq!(control.command("BRIDGE STATUS 1").unwrap(), before);
        assert_eq!(port.shared.epoch.load(Acquire), 4);
    }
    assert!(control
        .command(&format!("BRIDGE OFF{}", " ".repeat(4200)))
        .is_err());
    port.launch(1, Some(11), Some(edition.clone()));
    let pending = queue.try_recv().unwrap();
    control.command("BRIDGE OFF").unwrap();
    configure(&control, &wire, 5);
    // Reopening a socket never restores LINK or an admitted edition.
    port.launch(2, Some(22), None);
    assert!(queue.try_recv().is_err());
    control.command("BRIDGE LINK 7 ON").unwrap();
    control
        .admit(8, edition.identity, edition.clone(), &[&token])
        .unwrap();
    let current = control.command("BRIDGE STATUS 2").unwrap();
    for stale in [0, 2, 4, 7, 8] {
        assert!(port.shared.close(stale, false).is_err());
        assert_eq!(port.shared.epoch.load(Acquire), 9);
        assert_eq!(control.command("BRIDGE STATUS 2").unwrap(), current);
    }
    // Neither the retained weak launch nor a stale close may cross the new generation.
    port.shared.deliver(pending);
    assert_eq!(port.shared.dropped.load(Relaxed), 1);
    quiet(&wire);
    port.launch(1, Some(11), Some(edition));
    port.shared.deliver(queue.try_recv().unwrap());
    expect(&wire, &video::osc("CUE", "11").unwrap());
    expect(&wire, b"/a\0\0,i\0\0\0\0\0*");
    quiet(&wire);
}

#[test]
fn closure_can_forget_its_own_driver_fault_but_never_a_new_endpoint() {
    let (control, port, wire, _) = fixture();
    control.command("BRIDGE LINK 2 ON").unwrap();
    port.shared.withdraw(3);
    port.shared.state.lock().unwrap().fail(&port.shared);
    assert_eq!(port.shared.close(3, false), Ok(5));
    let report = control.command("BRIDGE STATUS 1").unwrap();
    assert!(report.contains("generation=5 state=OFF ip=- port=- sent=0 errors=1"));
    configure(&control, &wire, 5);
    assert!(port.shared.close(3, true).is_err());
    let report = control.command("BRIDGE STATUS 1").unwrap();
    assert!(report.contains("generation=7 state=ARMED"));
    assert!(report.ends_with("linked=0 mapped=0"));
    quiet(&wire);
}

#[test]
fn a_lookup_interrupted_by_publication_never_creates_an_authorisation() {
    let (control, mut port, wire, queue) = fixture();
    let (engine, token) = mapped_engine(&wire);
    let edition = engine.map_edition((1, 1)).unwrap();
    control
        .admit(2, edition.identity, edition.clone(), &[&token])
        .unwrap();
    let before = port.shared.epoch.load(Acquire);
    assert!(port.shared.interested(before, None, Some(&edition)));
    {
        let mut state = control.0.state.lock().unwrap();
        // The writer has announced an edit. Readers see either a mixed
        // table or the completed replacement, never permission to try again.
        port.shared.epoch.store(0, Release);
        port.shared.interests.linked.store(true, Release);
        assert!(!port.shared.interested(before, Some(11), Some(&edition)));
        port.launch(1, Some(11), Some(edition.clone()));
        state.linked = true;
        state.maps.clear();
        state.changed(&port.shared);
    }
    assert!(!port.shared.interested(before, Some(11), Some(&edition)));
    assert!(!port.shared.interested(before + 1, None, Some(&edition)));
    assert!(port.shared.interested(before + 1, Some(11), None));
    assert!(queue.try_recv().is_err());
    port.launch(1, Some(11), Some(edition));
    port.shared.deliver(queue.try_recv().unwrap());
    expect(&wire, &video::osc("CUE", "11").unwrap());
    quiet(&wire);
}

#[test]
fn the_index_is_heap_backed_and_bounded_even_at_the_maximum_address() {
    use std::mem::size_of;
    let index_bytes = thread::Builder::new()
        .stack_size(64 * 1024)
        .spawn(|| {
            let shared = Arc::<Shared>::default();
            std::mem::size_of_val(&*shared.interests.addresses)
        })
        .unwrap()
        .join()
        .unwrap();
    eprintln!(
        "BRIDGE size index={index_bytes} interests={} shared={} control={} outlet={} call={}",
        size_of::<Interests>(),
        size_of::<Shared>(),
        size_of::<Control>(),
        size_of::<Outlet>(),
        size_of::<Call>()
    );
    assert_eq!(index_bytes, 16_384);
    assert!(size_of::<Interests>() <= 4 * size_of::<usize>());
    assert!(size_of::<Shared>() <= 512);
    assert!(size_of::<Call>() <= 128);
    let (control, port, wire, _) = fixture();
    let (engine, token) = mapped_engine(&wire);
    let edition = engine.map_edition((1, 1)).unwrap();
    {
        let mut state = port.shared.state.lock().unwrap();
        // Only the address keys are exercised here. No packet is sent.
        let grant = Arc::new(Grant {
            edition: edition.clone(),
            packets: Vec::new(),
            indices: "1".into(),
        });
        for cue in 2..=MAX_MAPS as u16 {
            state.maps.insert((1, cue), grant.clone());
        }
        state.maps.insert((u16::MAX, u16::MAX), grant);
        assert_eq!(state.maps.len(), MAX_MAPS);
        state.changed(&port.shared);
    }
    let list = &port.shared.interests;
    assert!(!list.contains((1, 1)));
    assert!(list.contains((1, 2)));
    assert!(list.contains((1, 4096)));
    assert!(!list.contains((2, 1)));
    assert!(list.contains((u16::MAX, u16::MAX)));
    assert!(control
        .admit(3, edition.identity, edition, &[&token])
        .is_err());
    assert_eq!(port.shared.epoch.load(Acquire), 3);
    control.command("BRIDGE UNMAP 3").unwrap();
    assert!(!list.contains((u16::MAX, u16::MAX)));
    assert_eq!(list.used.load(Acquire), 0);
    quiet(&wire);
}

#[test]
fn an_exhausted_generation_cannot_be_reassigned_or_replayed() {
    let (control, mut port, wire, queue) = fixture();
    {
        let mut state = port.shared.state.lock().unwrap();
        state.generation = u64::MAX - 2;
        state.changed(&port.shared);
    }
    control
        .command(&format!("BRIDGE LINK {} ON", u64::MAX - 1))
        .unwrap();
    port.launch(1, Some(11), None);
    let stale = queue.try_recv().unwrap();
    control.command("BRIDGE OFF").unwrap();
    port.shared.deliver(stale);
    assert_eq!(port.shared.dropped.load(Relaxed), 1);
    assert!(control
        .command(&format!(
            "BRIDGE TARGET {} 127.0.0.1 {}",
            u64::MAX,
            wire.local_addr().unwrap().port()
        ))
        .is_err());
    assert_eq!(port.shared.epoch.load(Acquire), 0);
    quiet(&wire);
}

#[test]
fn interruption_between_any_two_packets_stops_the_remainder_of_a_full_selection() {
    let (control, mut port, wire, queue) = fixture();
    let (mut engine, token) = mapped_engine(&wire);
    let key = token.strip_prefix("1@").unwrap();
    for i in 2..=32 {
        engine
            .apply(&format!("MAPSET 1:1 {i} 2F61 I {i} {key}"), 0)
            .unwrap();
    }
    let params = (1..=32).map(|i| format!("{i}@{key}")).collect::<Vec<_>>();
    let rows = params.iter().map(String::as_str).collect::<Vec<_>>();
    let edition = engine.map_edition((1, 1)).unwrap();
    control
        .admit(2, edition.identity, edition.clone(), &rows)
        .unwrap();
    for limit in 1..=32 {
        control
            .command(&format!("BRIDGE LINK {} ON", 2 + limit))
            .unwrap();
        port.launch(1, Some(11), Some(edition.clone()));
        let call = queue.try_recv().unwrap();
        let generation = call.epoch;
        let mut count = 0;
        let mut state = control.0.state.lock().unwrap();
        port.shared
            .deliver_locked(&mut state, call, |_, data, shared| {
                count += 1;
                if count == 1 {
                    assert_eq!(data, video::osc("CUE", "11").unwrap());
                }
                if count == limit {
                    shared.withdraw(generation);
                }
                Ok(())
            });
        assert_eq!(count, limit);
        assert_eq!(port.shared.dropped.load(Relaxed), limit);
        assert_eq!(port.shared.epoch.load(Acquire), 0);
    }
    control.off();
    quiet(&wire);
}

fn step(engine: &mut Engine, out: &mut Outlet, line: &str) {
    engine.apply(line, 0).unwrap();
    if let Some((sid, _)) = engine.take_launch() {
        let cue = engine.take_mapper_cue();
        out.launch(sid, cue, engine.active_edition(sid));
    }
    out.retire(engine);
}

#[test]
fn superseding_a_sequence_and_stopping_it_do_not_cancel_its_neighbour() {
    let (control, mut out, wire, queue) = fixture();
    let (mut engine, _) = mapped_engine(&wire);
    control.command("BRIDGE LINK 2 ON").unwrap();
    for line in ["GO 1:1", "GO 2:1", "GO 1:2", "RELEASE"] {
        step(&mut engine, &mut out, line);
    }
    assert!(engine.playing(1) && engine.playing(2));
    while let Ok(call) = queue.try_recv() {
        out.shared.deliver(call);
    }
    expect(&wire, &video::osc("CUE", "22").unwrap());
    quiet(&wire);
    for line in ["GO 1:1", "GO 2:1", "STOP 2 300"] {
        step(&mut engine, &mut out, line);
    }
    assert!(engine.playing(1) && !engine.playing(2));
    while let Ok(call) = queue.try_recv() {
        out.shared.deliver(call);
    }
    expect(&wire, &video::osc("CUE", "11").unwrap());
    quiet(&wire);
    for line in ["GO 1:1", "GO 2:1", "STOP ALL"] {
        step(&mut engine, &mut out, line);
    }
    assert!(!engine.playing(1) && !engine.playing(2));
    while let Ok(call) = queue.try_recv() {
        out.shared.deliver(call);
    }
    assert_eq!(out.shared.dropped.load(Relaxed), 4);
    quiet(&wire);
    assert_eq!(out.shared.epoch.load(Acquire), 3);
    step(&mut engine, &mut out, "GO 2:1");
    out.shared.deliver(queue.try_recv().unwrap());
    expect(&wire, &video::osc("CUE", "22").unwrap());
    quiet(&wire);
}

#[test]
fn disconnect_closes_the_bridge_before_release_and_never_restores_approvals() {
    use crate::control::{Channel, Editor, Ports, Request};
    let (bridge, mut port, wire, queue) = fixture();
    let (engine, token) = mapped_engine(&wire);
    let edition = engine.map_edition((1, 1)).unwrap();
    bridge
        .admit(2, edition.identity, edition.clone(), &[&token])
        .unwrap();
    bridge.command("BRIDGE LINK 3 ON").unwrap();
    port.launch(1, Some(11), Some(edition.clone()));
    let pending = queue.try_recv().unwrap();
    let (sender, requests): (Channel, _) = mpsc::sync_channel(1);
    let clock = crate::cadence::Pacer::new();
    let (midi, _listener) = crate::midi_hub::start();
    let (network, _inputs) = crate::net_dmx::start();
    let (sockets, _peers) = crate::telemetry::start();
    let mut editor = Editor::new(
        sender,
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
    let handle = thread::spawn(move || {
        editor.disconnect();
        editor
    });
    let (request, reply) = requests.recv_timeout(Duration::from_secs(2)).unwrap();
    assert!(matches!(request, Request::Line(ref line) if line=="RELEASE"));
    assert_eq!(port.shared.epoch.load(Acquire), 0);
    {
        let state = port.shared.state.lock().unwrap();
        assert!(
            state.socket.is_none()
                && state.target.is_none()
                && !state.linked
                && state.maps.is_empty()
        );
        assert_eq!(state.generation, 5);
    }
    port.shared.deliver(pending);
    port.launch(1, Some(11), Some(edition.clone()));
    assert!(queue.try_recv().is_err());
    reply.send((Ok("RELEASE".into()), None)).unwrap();
    let mut editor = handle.join().unwrap();
    assert_eq!(editor.line("BRIDGE STATUS 4").unwrap(),"OK BRIDGE STATUS #4 generation=5 state=OFF ip=- port=- sent=0 errors=0 dropped=1 linked=0 mapped=0");
    let target = format!(
        "BRIDGE TARGET 5 127.0.0.1 {}",
        wire.local_addr().unwrap().port()
    );
    assert_eq!(
        editor.line(&target).unwrap(),
        "OK BRIDGE TARGET generation=6"
    );
    assert_eq!(
        editor.line("BRIDGE ARM 6").unwrap(),
        "OK BRIDGE ARM generation=7"
    );
    port.launch(1, Some(11), Some(edition));
    assert!(queue.try_recv().is_err());
    quiet(&wire);
}

#[test]
fn catalog_stop_is_strict_before_any_withdrawal_and_never_replays_queued_departures() {
    let (control, mut port, wire, queue) = fixture();
    let (engine, token) = mapped_engine(&wire);
    let edition = engine.map_edition((1, 1)).unwrap();
    control.command("BRIDGE LINK 2 ON").unwrap();
    control
        .admit(3, edition.identity, edition.clone(), &[&token])
        .unwrap();
    let before = control.command("BRIDGE STATUS 1").unwrap();
    for bad in ["", "3", "5", "04", "+4", "4 EXTRA", "18446744073709551616"] {
        assert!(control.command(&format!("BRIDGE OFF IF {bad}")).is_err());
        assert_eq!(port.shared.epoch.load(Acquire), 4);
        assert_eq!(control.command("BRIDGE STATUS 1").unwrap(), before);
    }
    port.launch(1, Some(11), Some(edition));
    let pending = queue.try_recv().unwrap();
    assert_eq!(
        control.command("BRIDGE OFF IF 4").unwrap(),
        "BRIDGE OFF generation=5"
    );
    let off = control.command("BRIDGE STATUS 2").unwrap();
    assert!(off.contains("generation=5 state=OFF ip=- port=-"));
    assert!(off.ends_with("linked=0 mapped=0"));
    configure(&control, &wire, 5);
    control.command("BRIDGE LINK 7 ON").unwrap();
    assert!(control.command("BRIDGE OFF IF 4").is_err());
    assert_eq!(port.shared.epoch.load(Acquire), 8);
    port.shared.deliver(pending);
    quiet(&wire);
    let mut lock = port.shared.state.lock().unwrap();
    lock.fail(&port.shared);
    drop(lock);
    assert!(control.command("BRIDGE OFF IF 8").is_err());
    assert!(control
        .command("BRIDGE STATUS 3")
        .unwrap()
        .contains("generation=9 state=FAULT"));
}
