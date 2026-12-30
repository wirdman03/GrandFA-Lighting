use super::*;

#[test]
fn no_native_inventory_or_hardware_is_needed_for_status() {
    let (mut control, mut listener) = start();
    assert_eq!(
        control.command("MIDI STATUS 41").unwrap(),
        "MIDI STATUS #41 master=- inputs=- outputs=-"
    );
    assert_eq!(listener.poll(Instant::now()).len(), 0);
    assert_eq!(control.command("MIDI OFF").unwrap(), "MIDI OFF");
}

use lanterne::midi_native::Feeder;
use std::sync::mpsc;

#[derive(Default)]
struct Rig {
    calls: Vec<String>,
    catalog: Vec<Endpoint>,
    inputs: BTreeMap<String, Feeder>,
    outputs: BTreeMap<String, mpsc::Receiver<Vec<u8>>>,
    fail_list: bool,
}

#[derive(Clone, Default)]
struct Ports(Arc<Mutex<Rig>>);
impl Ports {
    fn rig(&self) -> MutexGuard<'_, Rig> {
        self.0.lock().unwrap()
    }
    fn put(&self, id: &str, at: Instant, bytes: &[u8]) {
        self.rig().inputs[id].push(at, bytes).unwrap();
    }
    fn pop(&self, id: &str) -> Option<Vec<u8>> {
        self.rig().outputs[id].try_recv().ok()
    }
}

impl Provider for Ports {
    fn list(&mut self) -> io::Result<Vec<Endpoint>> {
        let mut rig = self.rig();
        rig.calls.push("LIST".into());
        if rig.fail_list {
            Err(io::Error::other("indisponible\nsur le banc"))
        } else {
            Ok(rig.catalog.clone())
        }
    }

    fn input(&mut self, id: &str) -> io::Result<Input> {
        let mut rig = self.rig();
        rig.calls.push(format!("IN {id}"));
        if id == "BAD" {
            return Err(io::Error::other("entrée inaccessible"));
        }
        let (port, producer) = Input::memory();
        rig.inputs.insert(id.into(), producer);
        Ok(port)
    }

    fn output(&mut self, id: &str) -> io::Result<Output> {
        let mut rig = self.rig();
        rig.calls.push(format!("OUT {id}"));
        if id == "BAD" {
            return Err(io::Error::other("sortie inaccessible"));
        }
        let (port, consumer) = Output::memory();
        rig.outputs.insert(id.into(), consumer);
        Ok(port)
    }
}

fn fixture() -> (Control, Listener, Ports, Instant) {
    let ports = Ports::default();
    let (control, listener) = pair(Box::new(ports.clone()));
    (control, listener, ports, Instant::now())
}

fn command(control: &mut Control, line: &str) -> String {
    control
        .command(line)
        .unwrap_or_else(|e| panic!("{line} -> {e}"))
}
fn read(listener: &mut Listener, now: Instant) -> Vec<Signal> {
    listener.poll(now).collect()
}
fn row<'a>(response: &'a str, field: &str) -> Vec<&'a str> {
    response
        .split_whitespace()
        .find_map(|s| s.strip_prefix(field))
        .unwrap()
        .split('@')
        .collect()
}
fn ms(t: Instant, value: u64) -> Instant {
    t + Duration::from_millis(value)
}

#[test]
fn discovery_is_an_explicit_bounded_snapshot_preserving_name_and_key() {
    let (mut control, mut listener, ports, now) = fixture();
    command(&mut control, "MIDI STATUS 1");
    assert!(read(&mut listener, now).is_empty());
    assert!(ports.rig().calls.is_empty());
    for n in 0..18 {
        ports.rig().catalog.push(Endpoint {
            id: format!("aX-{n}"),
            name: "É🎚".into(),
            input: n % 3 != 1,
            output: n % 3 != 0,
        });
    }
    let first = command(&mut control, "MIDI LIST 42");
    assert!(first.starts_with("MIDI LIST #42 start=0 next=8 total=18 ports=IN@61582D30@C389F09F8E9A,OUT@61582D31@C389F09F8E9A,IO@"));
    assert_eq!(first.matches(',').count(), 7);
    ports.rig().catalog.clear();
    assert!(control
        .command("MIDI LIST 43 8")
        .unwrap_err()
        .starts_with("MIDI LIST #43 "));
    let end = command(&mut control, "MIDI LIST 42 16");
    assert!(end.starts_with("MIDI LIST #42 start=16 next=- total=18 ports=OUT@"));
    assert_eq!(end.matches(',').count(), 1);
    assert!(control.command("MIDI LIST 42 19").is_err());
    assert_eq!(ports.rig().calls, ["LIST"]);
    assert_eq!(
        command(&mut control, "MIDI LIST 43 0"),
        "MIDI LIST #43 start=0 next=- total=0 ports=-"
    );
    assert!(control.command("MIDI LIST 42 8").is_err());
    ports.rig().fail_list = true;
    let error = control.command("MIDI LIST 0").unwrap_err();
    assert!(error.starts_with("MIDI LIST #0 "));
    assert!(!error.contains('\n'));
    assert!(control.inventory.is_none());
    command(&mut control, "MIDI INPUT 1 61582D30 REMOTE");
    assert_eq!(ports.rig().calls.last().unwrap(), "IN aX-0");
}

#[test]
fn malformed_commands_never_reach_the_provider() {
    let (mut c, _, ports, _) = fixture();
    for line in [
        "",
        "MIDI",
        "MIDI LIST",
        "MIDI LIST #1",
        "MIDI LIST -1",
        "MIDI LIST 1 -3",
        "MIDI STATUS 18446744073709551616",
        "MIDI STATUS +1",
        "MIDI STATUS 1 EXTRA",
        "MIDI INPUT 0 41 REMOTE",
        "MIDI INPUT 65536 41 REMOTE",
        "MIDI INPUT -5 41 REMOTE",
        "MIDI INPUT 1 00 REMOTE",
        "MIDI INPUT 1 2F REMOTE",
        "MIDI INPUT 1 C3A9 REMOTE",
        "MIDI INPUT 1 4 REMOTE",
        "MIDI INPUT 1 GG REMOTE",
        "MIDI INPUT 1 41 REMOTE+MTC+CLOCK",
        "MIDI INPUT 1 41 REMOTE+CLOCK 2",
        "MIDI OUTPUT 5 41 EXTRA",
        "MIDI OUTPUT 5 41;GO",
        "MIDI SEND 1 90",
        "MIDI OFF IN",
        "MIDI OFF OUT 1 1 1",
        "MIDI OFF A 2",
        "MIDI OFF\r\nGO",
        "MIDI\tLIST 1",
        "MIDI INPUT 1 41 MTC+CLOCK",
        &format!("MIDI INPUT 1 {} REMOTE", "41".repeat(257)),
        &format!("MIDI LIST 1{}", " ".repeat(1024)),
    ] {
        let answer = c.command(line).unwrap_err();
        assert!(answer.starts_with("MIDI "), "{line} -> {answer}");
    }
    assert!(ports.rig().calls.is_empty());
    assert!(c
        .command("MIDI INPUT 1 424144 REMOTE")
        .unwrap_err()
        .starts_with("MIDI INPUT "));
    assert!(c
        .command("MIDI OUTPUT 1 424144")
        .unwrap_err()
        .starts_with("MIDI OUTPUT "));
    assert_eq!(c.generation, 0);
    c.generation = u64::MAX;
    assert!(c.command("MIDI INPUT 1 41 REMOTE").is_err());
    assert!(c.command("MIDI OUTPUT 1 41").is_err());
    assert_eq!(ports.rig().calls.len(), 2);
}

#[test]
fn explicit_output_allowlist_no_echo_and_latched_failure() {
    let (mut c, mut listener, ports, now) = fixture();
    assert_eq!(
        command(&mut c, "MIDI INPUT 65535 61 REMOTE"),
        "MIDI INPUT 65535 mode=REMOTE generation=1"
    );
    assert_eq!(
        command(&mut c, "MIDI OUTPUT 65535 61"),
        "MIDI OUTPUT 65535 generation=2"
    );
    assert_eq!(ports.pop("a"), None);
    ports.put("a", now, &[0x9f, 127, 1]);
    assert_eq!(
        read(&mut listener, now),
        [Signal::Remote(65535, [0x9f, 127, 1])]
    );
    assert_eq!(ports.pop("a"), None);
    for invalid in [
        "",
        "F0",
        "FA",
        "FF",
        "FE",
        "B0787F",
        "B07F01",
        "90FFFF",
        "908000",
        "907F80",
        "7F0102",
        "F800",
        "C000",
        "903C7F00",
        "B00120;QUIT",
        "F0FFFE",
        "AA0102",
        "E00000",
    ] {
        assert!(c.command(&format!("MIDI SEND 65535 {invalid}")).is_err());
        assert_eq!(ports.pop("a"), None);
    }
    for (text, data) in [
        ("F8", vec![0xf8]),
        ("9F7F7F", vec![0x9f, 127, 127]),
        ("800000", vec![128, 0, 0]),
        ("BF777F", vec![0xbf, 119, 127]),
    ] {
        assert_eq!(
            command(&mut c, &format!("MIDI SEND 65535 {text}")),
            format!("MIDI SEND 65535 bytes={}", data.len())
        );
        assert_eq!(ports.pop("a"), Some(data));
        assert!(read(&mut listener, now).is_empty());
    }
    assert_eq!(
        row(&command(&mut c, "MIDI STATUS 1"), "outputs="),
        ["65535", "61", "2", "ON", "4", "10", "0", "0", "-"]
    );
    ports.rig().outputs.remove("a");
    assert!(c.command("MIDI SEND 65535 F8").is_err());
    assert!(c.command("MIDI SEND 65535 F8").is_err());
    let failed = command(&mut c, "MIDI STATUS 2");
    let out = row(&failed, "outputs=");
    assert_eq!(
        &out[..8],
        &["65535", "61", "2", "FAULT", "4", "10", "1", "1"]
    );
    assert_ne!(out[8], "-");
    assert!(!out[8].is_empty());
    assert!(c.command("MIDI OFF OUT 65535 1").is_err());
    assert_eq!(
        command(&mut c, "MIDI OFF OUT 65535 2"),
        "MIDI OFF OUT 65535"
    );
    assert!(read(&mut listener, now).is_empty());
}

#[test]
fn eight_directions_each_are_independent_and_conflicts_do_not_open_ports() {
    let (mut c, mut listener, ports, now) = fixture();
    command(&mut c, "MIDI INPUT 1 41 REMOTE+CLOCK");
    for line in [
        "MIDI INPUT 1 42 REMOTE",
        "MIDI INPUT 2 41 REMOTE",
        "MIDI INPUT 2 42 CLOCK",
        "MIDI INPUT 2 42 REMOTE+MTC",
    ] {
        assert!(c.command(line).is_err());
    }
    assert_eq!(ports.rig().calls.len(), 1);
    for i in 1..=8 {
        let key = format!("{:02X}", 64 + i);
        if i > 1 {
            command(&mut c, &format!("MIDI INPUT {i} {key} REMOTE"));
        }
        command(&mut c, &format!("MIDI OUTPUT {i} {key}"));
    }
    assert_eq!(ports.rig().calls.len(), 16);
    for line in [
        "MIDI INPUT 9 49 REMOTE",
        "MIDI OUTPUT 9 49",
        "MIDI OUTPUT 1 49",
        "MIDI OUTPUT 9 41",
    ] {
        assert!(c.command(line).is_err());
    }
    assert_eq!(ports.rig().calls.len(), 16);
    assert!(read(&mut listener, now).is_empty());
    let before = command(&mut c, "MIDI STATUS 0");
    assert_eq!(before.matches(',').count(), 14);
    assert!(before.contains("master=CLOCK@1"));
    c.off();
    assert_eq!(
        command(&mut c, "MIDI STATUS 1"),
        "MIDI STATUS #1 master=- inputs=- outputs=-"
    );
    let released = read(&mut listener, ms(now, 1));
    assert_eq!(released.len(), 9);
    assert_eq!(released[0], Signal::Release(1));
    assert_eq!(released[1], Signal::ResetTime);
    assert!(read(&mut listener, now).is_empty());
    assert_eq!(
        command(&mut c, "MIDI INPUT 1 41 MTC"),
        "MIDI INPUT 1 mode=MTC generation=17"
    );
}

fn clock_signals(signals: &[Signal]) -> Vec<(ClockChange, ClockMode, u64)> {
    signals
        .iter()
        .map(|signal| match *signal {
            Signal::Clock(1, state, kind) => (kind, state.mode, state.ticks),
            other => panic!("signal temporel inattendu {other:?}"),
        })
        .collect()
}

#[test]
fn clock_arm_lock_seek_stop_continue_duplicate_and_exact_expiration() {
    use ClockChange::*;
    use ClockMode::{Locked, Stopped, Wait};
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 1 41 CLOCK");
    ports.put("A", t, &[0x90, 1, 1, 0xf1, 0, 0xf8, 0xfa, 0xfa, 0xfb]);
    assert_eq!(clock_signals(&read(&mut listener, t)), [(Start, Wait, 0)]);
    for k in 1..=4 {
        ports.put("A", ms(t, 20 * k), &[0xf8]);
    }
    let events = read(&mut listener, ms(t, 81));
    assert_eq!(
        clock_signals(&events),
        [
            (Tick, Wait, 1),
            (Tick, Wait, 2),
            (Tick, Wait, 3),
            (Tick, Locked, 4)
        ]
    );
    let report = command(&mut c, "MIDI STATUS 9");
    let fields = row(&report, "inputs=");
    assert_eq!(fields.len(), 20);
    assert_eq!(&fields[14..], &["LOCKED", "4", "83", "125000", "0", "-"]);
    // Same stamp as the last pulse and a second stamp just 1 ms later.
    // Both remain invalid even if read by a later render pass.
    ports.put("A", ms(t, 80), &[0xf8]);
    ports.put("A", ms(t, 81), &[0xf8]);
    assert!(read(&mut listener, ms(t, 90)).is_empty());
    assert_eq!(row(&command(&mut c, "MIDI STATUS 1"), "inputs=")[11], "2");
    assert!(read(&mut listener, ms(t, 330) - Duration::from_micros(1)).is_empty());
    assert_eq!(
        clock_signals(&read(&mut listener, ms(t, 330))),
        [(Lost, ClockMode::Lost, 4)]
    );
    ports.put("A", ms(t, 331), &[0xf8, 0xf8]);
    assert!(read(&mut listener, ms(t, 332)).is_empty());
    ports.put(
        "A",
        ms(t, 350),
        &[0xfb, 0xf8, 0xfc, 0xfc, 0xf8, 0xf2, 4, 0, 0xfb, 0xf8],
    );
    assert_eq!(
        clock_signals(&read(&mut listener, ms(t, 350))),
        [
            (Continue, Wait, 4),
            (Tick, Wait, 5),
            (Stop, Stopped, 5),
            (Seek, Stopped, 24),
            (Continue, Wait, 24),
            (Tick, Wait, 25),
        ]
    );
    ports.put("A", ms(t, 600), &[0xfa, 0xf8]);
    assert_eq!(
        clock_signals(&read(&mut listener, ms(t, 601))),
        [
            (Lost, ClockMode::Lost, 25),
            (Start, Wait, 0),
            (Tick, Wait, 1)
        ]
    );
}

#[test]
fn sub_microsecond_samples_keep_loss_and_resume_on_the_same_grid() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 1 41 CLOCK");
    ports.put("A", t, &[0xfa]);
    ports.put("A", t + Duration::from_nanos(2_000_999), &[0xf8]);
    assert_eq!(read(&mut listener, ms(t, 3)).len(), 2);
    ports.put("A", ms(t, 252), &[0xf8, 0xfb]);
    assert_eq!(
        clock_signals(&read(&mut listener, ms(t, 252))),
        [
            (ClockChange::Lost, ClockMode::Lost, 1),
            (ClockChange::Continue, ClockMode::Wait, 1),
        ]
    );
}

#[test]
fn active_sense_uses_any_traffic_and_discards_partial_running_status_on_loss() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 7 41 REMOTE+MTC");
    ports.put("A", t, &[0xfe, 0x90, 60, 127, 61]);
    assert_eq!(read(&mut listener, t), [Signal::Remote(7, [0x90, 60, 127])]);
    ports.put("A", ms(t, 299), &[0xf8]);
    assert!(read(&mut listener, ms(t, 300)).is_empty());
    assert!(read(&mut listener, ms(t, 598)).is_empty());
    assert_eq!(row(&command(&mut c, "MIDI STATUS 1"), "inputs=")[6], "1");
    assert_eq!(
        read(&mut listener, ms(t, 599)),
        [Signal::Release(7), Signal::ResetTime]
    );
    let status = command(&mut c, "MIDI STATUS 1");
    let state = row(&status, "inputs=");
    assert_eq!((state[4], state[6], state[18]), ("ON", "0", "1"));
    ports.put("A", ms(t, 600), &[1, 0xf1, 0x10, 0xff, 0x90, 62, 1]);
    assert_eq!(
        read(&mut listener, ms(t, 600)),
        [
            Signal::Mtc(7, MtcBytes::Quarter([0xf1, 0x10])),
            Signal::Release(7),
            Signal::ResetTime,
            Signal::Remote(7, [0x90, 62, 1]),
        ]
    );
    assert!(read(&mut listener, ms(t, 60_000)).is_empty());
    let status = command(&mut c, "MIDI STATUS 1");
    let state = row(&status, "inputs=");
    assert_eq!((state[11], state[18]), ("1", "2"));
}

#[test]
fn sense_gap_before_a_new_packet_releases_before_new_commands() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 7 41 REMOTE+CLOCK");
    ports.put("A", t, &[0xfe, 0xfa, 0xf8]);
    assert_eq!(read(&mut listener, t).len(), 2);
    ports.put("A", ms(t, 310), &[0x90, 60, 127]);
    let events = read(&mut listener, ms(t, 311));
    assert!(matches!(
        events[0],
        Signal::Clock(
            7,
            ClockState {
                mode: ClockMode::Lost,
                ..
            },
            ClockChange::Lost
        )
    ));
    assert_eq!(
        events[1..],
        [
            Signal::Release(7),
            Signal::ResetTime,
            Signal::Remote(7, [0x90, 60, 127])
        ]
    );
    assert!(read(&mut listener, ms(t, 312)).is_empty());
}

#[test]
fn mtc_is_filtered_by_source_fragment_safe_and_direction_preserving() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 5 41 MTC");
    command(&mut c, "MIDI INPUT 8 42 REMOTE");
    let full = [0xf0, 0x7f, 0x7f, 1, 1, 0x20, 0, 0, 10, 0xf7];
    for key in ["A", "B"] {
        ports.put(key, t, &[0x90, 60, 127, 0xfa, 0xf8, 0xf1, 0x72]);
        ports.put(key, t, &full[..5]);
        ports.put(key, ms(t, 1), &full[5..]);
    }
    let initial = read(&mut listener, t);
    assert_eq!(
        initial,
        [
            Signal::Mtc(5, MtcBytes::Quarter([0xf1, 0x72])),
            Signal::Remote(8, [0x90, 60, 127])
        ]
    );
    assert!(read(&mut listener, t).is_empty());
    assert_eq!(
        read(&mut listener, ms(t, 1)),
        [Signal::Mtc(5, MtcBytes::Full(full))]
    );
    assert!(read(&mut listener, ms(t, 600)).is_empty());
    command(&mut c, "MIDI OFF IN 5");
    assert_eq!(read(&mut listener, ms(t, 601)), [Signal::ResetTime]);
    drop(c);
    assert_eq!(read(&mut listener, ms(t, 602)), [Signal::Release(8)]);
}

#[test]
fn generation_changes_release_before_new_activities_even_when_slots_move() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 2 42 REMOTE");
    command(&mut c, "MIDI INPUT 1 41 REMOTE+MTC");
    ports.put("A", t, &[0x90, 60, 127, 0xf1]);
    assert_eq!(read(&mut listener, t), [Signal::Remote(1, [0x90, 60, 127])]);
    ports.put("A", t, &[0x11, 0x90, 61, 127]);
    let old = ports.rig().inputs.remove("A").unwrap();
    command(&mut c, "MIDI OFF IN 2 1");
    command(&mut c, "MIDI OFF IN 1 2");
    assert!(old.push(t, &[0xf8]).is_err());
    command(&mut c, "MIDI INPUT 1 41 REMOTE+CLOCK");
    assert!(c
        .command("MIDI OFF IN 1 2")
        .unwrap_err()
        .starts_with("MIDI OFF "));
    ports.put("A", t, &[0x11, 0x90, 62, 127, 0xfa]);
    let events = read(&mut listener, t);
    assert_eq!(
        &events[..4],
        &[
            Signal::Release(2),
            Signal::Release(1),
            Signal::ResetTime,
            Signal::Remote(1, [0x90, 62, 127])
        ]
    );
    assert_eq!(
        clock_signals(&events[4..]),
        [(ClockChange::Start, ClockMode::Wait, 0)]
    );
    assert_eq!(row(&command(&mut c, "MIDI STATUS 7"), "inputs=")[3], "3");
    command(&mut c, "MIDI OFF IN 1 3");
    assert_eq!(
        read(&mut listener, t),
        [Signal::Release(1), Signal::ResetTime]
    );
    assert!(read(&mut listener, t).is_empty());
}

#[test]
fn disconnect_suppresses_stale_commands_and_other_inputs_keep_running() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 1 41 REMOTE+MTC");
    command(&mut c, "MIDI INPUT 2 42 REMOTE");
    ports.put("A", t, &[0x90, 60, 1]);
    ports.put("B", t, &[0x90, 61, 1]);
    ports.rig().inputs.remove("A");
    assert_eq!(
        read(&mut listener, t),
        [
            Signal::Release(1),
            Signal::ResetTime,
            Signal::Remote(2, [0x90, 61, 1]),
        ]
    );
    let report = command(&mut c, "MIDI STATUS 55");
    assert!(report.starts_with("MIDI STATUS #55 master=- inputs=1@41@REMOTE+MTC@1@FAULT@"));
    let first = row(report.split(',').next().unwrap(), "inputs=");
    assert_eq!((first[10], first[18]), ("1", "1"));
    assert_ne!(first[19], "-");
    assert!(read(&mut listener, t).is_empty());
    command(&mut c, "MIDI INPUT 3 43 CLOCK");
    assert!(c.command("MIDI INPUT 1 44 REMOTE").is_err());
    command(&mut c, "MIDI OFF IN 1");
    assert!(read(&mut listener, t).is_empty());
    ports.put("B", t, &[61, 0]);
    assert_eq!(read(&mut listener, t), [Signal::Remote(2, [0x90, 61, 0])]);
}

#[test]
fn poll_quotas_are_per_port_and_preserve_the_remaining_bytes() {
    let (mut c, mut listener, ports, t) = fixture();
    for index in 0..LIMIT {
        let key = (b'A' + index as u8) as char;
        command(
            &mut c,
            &format!("MIDI INPUT {} {:02X} REMOTE", index + 1, key as u8),
        );
        let mut bytes = vec![0x90];
        for value in 0..100u8 {
            bytes.extend([index as u8, value]);
        }
        ports.put(&key.to_string(), t, &bytes);
    }
    let mut counts = [0; LIMIT];
    for cycle in 0..13 {
        let mut seen = [0; LIMIT];
        for signal in listener.poll(ms(t, cycle * 5)) {
            let Signal::Remote(source, [0x90, key, value]) = signal else {
                panic!("unexpected {signal:?}")
            };
            let index = usize::from(source - 1);
            assert_eq!(index, key as usize);
            assert_eq!(counts[index], value);
            seen[index] += 1;
            counts[index] += 1;
        }
        assert_eq!(seen, [if cycle == 12 { 4 } else { MAX_SIGNALS }; LIMIT]);
        assert_eq!(listener.signals.capacity(), BATCH);
    }
    assert_eq!(counts, [100; LIMIT]);
    assert!(read(&mut listener, ms(t, 70)).is_empty());
}

#[test]
fn a_failed_native_queue_invalidates_the_hub_fragment_too() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 5 41 REMOTE");
    let bytes = [0x90, 60, 1].repeat(40);
    ports.put("A", t, &bytes);
    assert_eq!(read(&mut listener, t).len(), MAX_SIGNALS);
    for _ in 0..midi_native::CAPACITY {
        ports.put("A", t, &[1]);
    }
    assert!(ports.rig().inputs["A"].push(t, &[0]).is_err());
    assert_eq!(read(&mut listener, ms(t, 1)), [Signal::Release(5)]);
    assert!(read(&mut listener, ms(t, 2)).is_empty());
    let report = command(&mut c, "MIDI STATUS 8");
    let state = row(&report, "inputs=");
    assert_eq!((state[4], state[9], state[10]), ("FAULT", "1", "1"));
}

#[test]
fn stale_packets_and_a_regressive_render_clock_cannot_arm_actions() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 9 41 REMOTE");
    ports.put("A", t, &[0x90, 60, 1]);
    assert_eq!(read(&mut listener, ms(t, 250)), [Signal::Release(9)]);
    assert!(command(&mut c, "MIDI STATUS 1").contains("@FAULT@"));
    c.off();
    command(&mut c, "MIDI INPUT 7 41 REMOTE+MTC");
    ports.put("A", ms(t, 240), &[0x90, 60, 1]);
    assert_eq!(
        read(&mut listener, ms(t, 240)),
        [Signal::Release(7), Signal::ResetTime]
    );
    assert!(read(&mut listener, ms(t, 251)).is_empty());
}

#[test]
fn opening_a_blocked_driver_does_not_prevent_rendering_existing_input() {
    struct Pause {
        ports: Ports,
        reached: mpsc::Sender<()>,
        resume: mpsc::Receiver<()>,
    }
    impl Provider for Pause {
        fn input(&mut self, id: &str) -> io::Result<Input> {
            if id == "B" {
                self.reached.send(()).unwrap();
                self.resume.recv_timeout(Duration::from_secs(2)).unwrap();
            }
            self.ports.input(id)
        }
        fn list(&mut self) -> io::Result<Vec<Endpoint>> {
            panic!("automatic enumeration")
        }
        fn output(&mut self, _: &str) -> io::Result<Output> {
            panic!("unrequested output")
        }
    }
    let ports = Ports::default();
    let (reached, wait) = mpsc::channel();
    let (release, resume) = mpsc::channel();
    let (mut control, mut listener) = pair(Box::new(Pause {
        ports: ports.clone(),
        reached,
        resume,
    }));
    command(&mut control, "MIDI INPUT 1 41 REMOTE");
    std::thread::scope(|scope| {
        let opening = scope.spawn(|| command(&mut control, "MIDI INPUT 2 42 REMOTE"));
        wait.recv_timeout(Duration::from_secs(2)).unwrap();
        let now = Instant::now();
        ports.put("A", now, &[0x90, 1, 127]);
        let delivered = read(&mut listener, now);
        release.send(()).unwrap();
        assert_eq!(delivered, [Signal::Remote(1, [0x90, 1, 127])]);
        assert_eq!(
            opening.join().unwrap(),
            "MIDI INPUT 2 mode=REMOTE generation=2"
        );
    });
}

#[test]
fn a_busy_editor_yields_an_empty_batch_without_waiting_or_losing_work() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 1 41 REMOTE");
    ports.put("A", t, &[0x90, 2, 42]);
    let (sent, received) = mpsc::channel();
    std::thread::scope(|scope| {
        let guard = c.shared.lock().unwrap();
        let blocked = scope.spawn(|| sent.send(read(&mut listener, t)).unwrap());
        let first = received.recv_timeout(Duration::from_secs(2));
        drop(guard);
        blocked.join().unwrap();
        assert!(first.unwrap().is_empty());
    });
    assert_eq!(read(&mut listener, t), [Signal::Remote(1, [0x90, 2, 42])]);
}

#[test]
fn off_is_an_ordering_barrier_until_the_last_signal_has_been_applied() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 1 41 REMOTE");
    ports.put("A", t, &[0x90, 2, 42, 3, 42]);
    let mut signals = listener.poll(t);
    assert_eq!(signals.len(), 2);
    assert_eq!(signals.next(), Some(Signal::Remote(1, [0x90, 2, 42])));
    let shared = c.shared.clone();
    let (reached, wait) = mpsc::channel();
    let (returned, done) = mpsc::channel();
    std::thread::scope(|scope| {
        let stop = scope.spawn(|| {
            reached.send(()).unwrap();
            c.off();
            returned.send(()).unwrap();
        });
        wait.recv_timeout(Duration::from_secs(2)).unwrap();
        assert!(matches!(shared.try_lock(), Err(TryLockError::WouldBlock)));
        assert!(done.try_recv().is_err());
        assert_eq!(signals.next(), Some(Signal::Remote(1, [0x90, 3, 42])));
        drop(signals);
        done.recv_timeout(Duration::from_secs(2)).unwrap();
        stop.join().unwrap();
    });
    assert!(ports.rig().inputs["A"].push(t, &[0x90, 60, 1]).is_err());
    assert_eq!(read(&mut listener, t), [Signal::Release(1)]);
}

#[test]
fn status_and_list_stay_under_a_single_line_even_at_their_maxima() {
    let (mut c, _, ports, _) = fixture();
    for i in 0..midi_native::MAX_ENDPOINTS {
        let id = format!("{}{:03}", "x".repeat(253), i);
        ports.rig().catalog.push(Endpoint {
            id,
            name: "🎛".repeat(256),
            input: true,
            output: true,
        });
    }
    for page in (0..midi_native::MAX_ENDPOINTS).step_by(8) {
        let response = command(&mut c, &format!("MIDI LIST {} {page}", u64::MAX));
        assert!(response.len() < 32768 && response.is_ascii());
        assert_eq!(response.matches(',').count(), 7);
    }
    assert_eq!(ports.rig().calls.len(), 1);
    for i in 1..=LIMIT {
        let key = format!("{}{:02X}", "78".repeat(255), 64 + i);
        command(&mut c, &format!("MIDI INPUT {i} {key} REMOTE"));
        command(&mut c, &format!("MIDI OUTPUT {i} {key}"));
    }
    assert!(command(&mut c, &format!("MIDI STATUS {}", u64::MAX)).len() < 32768);
    ports.rig().catalog.push(Endpoint {
        id: "too-many".into(),
        name: "x".into(),
        input: true,
        output: true,
    });
    assert!(c.command("MIDI LIST 8").is_err());
    assert!(c.inventory.is_none());
}

#[test]
fn input_flood_cannot_exceed_the_batch_or_packet_limits() {
    let (mut c, mut listener, ports, t) = fixture();
    command(&mut c, "MIDI INPUT 1 41 REMOTE+CLOCK");
    for i in 2..=LIMIT {
        command(&mut c, &format!("MIDI INPUT {i} {:02X} REMOTE", 64 + i));
    }
    for i in 1..=LIMIT {
        let key = char::from(64 + i as u8).to_string();
        for _ in 0..MAX_PACKETS {
            ports.put(&key, t, &[0xf9]);
        }
        ports.put(&key, t, &[0xff; 256]);
    }
    assert!(read(&mut listener, t).is_empty());
    let events = read(&mut listener, t);
    assert_eq!(events.len(), MAX_SIGNALS * LIMIT);
    assert!(events.len() <= BATCH);
    assert!(matches!(events[0], Signal::Release(1)));
    assert!(matches!(events[1], Signal::ResetTime));
    assert_eq!(listener.signals.capacity(), BATCH);
    c.off();
    assert_eq!(read(&mut listener, t).len(), 9);
}

#[test]
fn editor_observes_exactly_one_master_until_terminal_loss_or_off() {
    let (mut control, mut listener, ports, t) = fixture();
    assert_eq!(control.master(), None);
    command(&mut control, "MIDI INPUT 4 41 REMOTE");
    assert_eq!(control.master(), None);
    command(&mut control, "MIDI INPUT 5 42 REMOTE+CLOCK");
    assert_eq!(control.master(), Some((5, "CLOCK")));
    ports.put("B", t, &[0xfa]);
    assert_eq!(read(&mut listener, t).len(), 1);
    assert_eq!(read(&mut listener, ms(t, 250)).len(), 1);
    assert_eq!(control.master(), Some((5, "CLOCK")));
    ports.rig().inputs.remove("B");
    assert_eq!(
        read(&mut listener, ms(t, 251)),
        [Signal::Release(5), Signal::ResetTime]
    );
    assert_eq!(control.master(), None);
    command(&mut control, "MIDI INPUT 6 43 MTC");
    assert_eq!(control.master(), Some((6, "MTC")));
    control.off();
    assert_eq!(control.master(), None);
}

#[test]
fn poll_load_on_eight_ports() {
    let (mut c, mut listener, ports, t) = fixture();
    let keys = (0..8)
        .map(|i| char::from(b'A' + i).to_string())
        .collect::<Vec<_>>();
    for i in 0..8 {
        command(
            &mut c,
            &format!("MIDI INPUT {} {:02X} REMOTE", i + 1, 65 + i),
        );
    }
    let heavy = [0xf9; 256];
    let action = [0x90, 60, 1].repeat(8);
    let samples = if cfg!(debug_assertions) { 32 } else { 10_000 };
    let mut tick = 0u64;
    for payload in [&heavy[..], &action[..]] {
        let mut timings = Vec::with_capacity(samples);
        for _ in 0..samples {
            let at = ms(t, 5 * tick);
            tick += 1;
            for key in &keys {
                ports.put(key, at, payload);
            }
            let start = Instant::now();
            let mut count = 0;
            for event in listener.poll(at) {
                std::hint::black_box(event);
                count += 1;
            }
            timings.push(start.elapsed().as_nanos());
            assert_eq!(count, if payload.len() == 256 { 0 } else { 64 });
        }
        timings.sort_unstable();
        println!(
            "MIDI samples={samples} ports=8 bytes_per_port={} p50_ns={} p99_ns={} max_ns={}",
            payload.len(),
            timings[samples / 2],
            timings[samples * 99 / 100],
            timings[samples - 1]
        );
    }
}

#[test]
fn documented_transcript_matches_the_wire_format() {
    let (mut c, _listener, ports, _) = fixture();
    for (id, name, input) in [("a", "A", true), ("b", "B", false)] {
        ports.rig().catalog.push(Endpoint {
            id: id.into(),
            name: name.into(),
            input,
            output: !input,
        });
    }
    let requests = [
        "MIDI LIST 42",
        "MIDI STATUS 43",
        "MIDI INPUT 7 61 REMOTE+CLOCK",
        "MIDI OUTPUT 7 62",
        "MIDI STATUS 44",
        "MIDI OFF IN 7 1",
        "MIDI OFF OUT 7 1",
    ];
    let lines: Vec<_> = include_str!("../../docs/midi-hub.md")
        .lines()
        .filter(|line| line.starts_with("OK MIDI ") || line.starts_with("ERR MIDI "))
        .collect();
    assert_eq!(requests.len(), lines.len());
    for (request, expected) in requests.into_iter().zip(lines) {
        let response = match c.command(request) {
            Ok(body) => format!("OK {body}"),
            Err(error) => format!("ERR {error}"),
        };
        assert_eq!(response, expected);
    }
}

// Complete path through the same router used by the render loop. No device
// enumeration or platform I/O, even when these tests run on a host with MIDI.
fn configured() -> lanterne::session::Session {
    let mut s = lanterne::session::Session::default();
    for line in [
        "PATCH 1 1 1 DIM",
        "SELECT 1",
        "SET DIM 65535",
        "STORE 1 0",
        "SET DIM 32896",
        "STORE 2 0",
        "CLEAR",
        "LINK 1 MM 31",
        "LINK 2 MM 32",
        "ASSIGN 1:1 1",
        "TC ADD 0 1:1",
        "TC ADD 100 1:2",
        "REMOTE BIND 1 3 NOTE 1 60 GO 1:1",
        "REMOTE BIND 2 3 NOTE 1 62 EXEC 1 DOWN FLASH",
        "REMOTE BIND 3 3 OSC 2F61 I EXEC 1 DOWN SOLO",
    ] {
        s.execute(line, 0).unwrap();
    }
    s
}

#[test]
fn routed_clock_ticks_hold_through_undo_loss_and_continue() {
    let (mut c, mut listener, ports, t) = fixture();
    let mut s = configured();
    let mut router = crate::midi_driver::Router::default();
    command(&mut c, "MIDI INPUT 2 41 CLOCK");
    let mut pump = |session: &mut lanterne::session::Session, now: u64| {
        router.poll(
            &mut listener,
            &mut session.engine,
            ms(t, now),
            now,
            |_, _, _, _| panic!("unexpected direct trigger"),
        );
        session.engine.drive(now)
    };
    ports.put("A", t, &[0xfa]);
    assert!(pump(&mut s, 0).is_empty());
    assert!(pump(&mut s, 10).is_empty());
    for n in 1..=4 {
        ports.put("A", ms(t, n * 20), &[0xf8]);
    }
    assert_eq!(pump(&mut s, 85), [(1, 1, Some(31))]);
    assert_eq!(s.engine.frames(85)[&1][0], 255);
    assert!(s
        .execute("TC TEMPO", 85)
        .unwrap()
        .contains("bpm=125.000 source=MIDI beat_state=LOCKED"));
    s.execute("MASTER 60000", 86).unwrap();
    s.execute("UNDO", 90).unwrap();
    assert!(pump(&mut s, 329).is_empty());
    assert!(s
        .execute("TC STATUS", 329)
        .unwrap()
        .contains("mode=SYNC position_ms=83"));
    assert!(pump(&mut s, 330).is_empty());
    assert!(s
        .execute("TC STATUS", 330)
        .unwrap()
        .contains("mode=LOST position_ms=83"));
    ports.put("A", ms(t, 400), &[0xf8]);
    assert!(pump(&mut s, 400).is_empty());
    ports.put("A", ms(t, 430), &[0xfb, 0xf8]);
    assert_eq!(pump(&mut s, 435), [(1, 1, Some(32))]);
    assert_eq!(s.engine.frames(435)[&1][0], 128);
    ports.put("A", ms(t, 440), &[0xfc, 0xf2, 0, 0, 0xfb]);
    assert!(pump(&mut s, 450).is_empty());
    ports.put("A", ms(t, 461), &[0xf8]);
    assert_eq!(pump(&mut s, 470), [(1, 1, Some(31))]);
    ports.put("A", ms(t, 490), &[0xfc, 0xfa]);
    assert!(pump(&mut s, 495).is_empty());
    ports.put("A", ms(t, 510), &[0xf8]);
    assert_eq!(pump(&mut s, 520), [(1, 1, Some(31))]);
    command(&mut c, "MIDI OFF");
    assert!(pump(&mut s, 530).is_empty());
    assert!(s
        .execute("TC STATUS", 9999)
        .unwrap()
        .contains("mode=PAUSED position_ms=20"));
}

#[test]
fn routed_mtc_location_and_remotes_preserve_unrelated_osc_holds() {
    let (mut c, mut listener, ports, t) = fixture();
    let mut s = configured();
    let mut router = crate::midi_driver::Router::default();
    command(&mut c, "MIDI INPUT 3 41 REMOTE+MTC");
    let journal = s.encode();
    let mut pump = |engine: &mut lanterne::engine::Engine, now: u64| {
        let mut launches = vec![];
        router.poll(&mut listener, engine, ms(t, now), now, |_, sid, u, mm| {
            launches.push((sid, u, mm))
        });
        launches
    };
    ports.put("A", t, &[0xfe, 0x90, 60, 127, 60, 64, 62, 127]);
    assert_eq!(pump(&mut s.engine, 2), [(1, 1, Some(31))]);
    assert!(s.execute("REMOTE STATE 2", 3).unwrap().contains("held=1"));
    s.execute("REMOTE IN 3 OSC 2F6100002C6900000000FFFF", 5)
        .unwrap();
    ports.put(
        "A",
        ms(t, 8),
        &[0xf0, 0x7f, 0x7f, 1, 1, 0x20, 0, 0, 10, 0xf7],
    );
    assert!(pump(&mut s.engine, 10).is_empty());
    assert_eq!(s.engine.drive(10), [(1, 1, Some(32))]);
    assert!(s
        .execute("TC STATUS", 11)
        .unwrap()
        .contains("mode=PAUSED position_ms=400"));
    assert!(pump(&mut s.engine, 308).is_empty());
    assert!(s.execute("REMOTE STATE 2", 308).unwrap().contains("held=0"));
    assert!(s.execute("REMOTE STATE 3", 308).unwrap().contains("held=1"));
    assert_eq!(s.encode(), journal);
    ports.put("A", ms(t, 310), &[0x90, 60, 127]);
    command(&mut c, "MIDI OFF IN 3");
    assert!(pump(&mut s.engine, 320).is_empty());
    assert!(router.stats().contains("midi_applied=3 midi_refused=0"));
}

#[test]
fn cue_memory_fixture_has_a_status_key_and_never_invokes_the_provider() {
    let (mut control, _, ports, _) = fixture();
    assert!(control.memory_output(0).is_err());
    let (generation, wire) = control.memory_output(7).unwrap();
    assert_eq!(generation, 1);
    assert!(control.memory_output(7).is_err());
    let key = "6D6F636B2D6F75742D37"; // mock-out-7
    let status = command(&mut control, "MIDI STATUS 42");
    assert!(status.ends_with(&format!("outputs=7@{key}@1@ON@0@0@0@0@-")));
    assert!(control.output_matches(7, generation, key));
    assert!(control.output_matches(7, generation, &key.to_ascii_lowercase()));
    assert!(!control.output_matches(7, 0, key));
    assert!(!control.output_matches(8, generation, key));
    for bad in [
        "",
        "GG",
        "A",
        "00",
        "4D6F636B2D6F75742D37",
        "6D6F636B2D6F75742D38",
        &"AA".repeat(257),
    ] {
        assert!(!control.output_matches(7, generation, bad));
    }
    assert!(control.lease(8, generation).is_err());
    assert!(control.lease(7, 2).is_err());
    let lease = control.lease(7, generation).unwrap();
    assert!(control.lease(7, generation).is_err());
    assert!(wire.try_recv().is_err());
    lease
        .send(Instant::now(), &[[0xc0, 2, 0], [0xb0, 7, 1]])
        .unwrap();
    assert_eq!(wire.try_recv().unwrap(), [0xc0, 2, 0xb0, 7, 1]);
    assert!(command(&mut control, "MIDI STATUS 43")
        .ends_with(&format!("outputs=7@{key}@1@ON@2@5@0@0@-")));
    assert!(ports.rig().calls.is_empty());
}

#[test]
fn cue_leases_refuse_the_same_key_in_both_directions_before_open_or_delivery() {
    let (mut control, _, ports, _) = fixture();
    command(&mut control, "MIDI INPUT 11 41 REMOTE");
    command(&mut control, "MIDI OUTPUT 22 41");
    assert!(control.output_matches(22, 2, "41"));
    assert!(control.lease(22, 2).is_err());
    assert!(ports.pop("A").is_none());
    command(&mut control, "MIDI OFF IN 11 1");
    let lease = control.lease(22, 2).unwrap();
    for mode in ["REMOTE", "CLOCK", "MTC", "REMOTE+MTC", "REMOTE+CLOCK"] {
        assert!(control
            .command(&format!("MIDI INPUT 11 41 {mode}"))
            .is_err());
    }
    assert_eq!(ports.rig().calls, ["IN A", "OUT A"]);
    // Same logical number, different physical key is permitted. Key case
    // and direction matter, display names never participate in matching.
    command(&mut control, "MIDI INPUT 22 61 REMOTE");
    assert_eq!(ports.rig().calls, ["IN A", "OUT A", "IN a"]);
    assert!(lease.valid());
    let copy = lease.clone();
    drop(lease);
    assert!(control.command("MIDI INPUT 11 41 REMOTE").is_err());
    copy.revoke();
    command(&mut control, "MIDI INPUT 11 41 REMOTE");
    assert!(control.lease(22, 2).is_err());
    assert!(copy.send(Instant::now(), &[[0xc0, 1, 0]]).is_err());
    assert!(ports.pop("A").is_none());
}

#[test]
fn cue_generation_is_scoped_to_one_selection_and_survives_no_off_or_drop() {
    let (mut control, _) = start();
    let (one, wire) = control.memory_output(7).unwrap();
    let old = control.lease(7, one).unwrap();
    let (second, other_wire) = control.memory_output(9).unwrap();
    let other = control.lease(9, second).unwrap();
    assert!(control.command("MIDI OFF OUT 7 2").is_err());
    assert!(old.valid());
    command(&mut control, "MIDI OFF OUT 7 1");
    assert!(!old.valid());
    assert!(other.valid());
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
    let (next, fresh_wire) = control.memory_output(7).unwrap();
    assert_eq!(next, 3);
    assert!(control.lease(7, one).is_err());
    let fresh = control.lease(7, next).unwrap();
    assert!(old.send(Instant::now(), &[[0xc0, 1, 0]]).is_err());
    old.revoke();
    assert!(fresh_wire.try_recv().is_err());
    fresh.send(Instant::now(), &[[0xc0, 2, 0]]).unwrap();
    assert_eq!(fresh_wire.try_recv().unwrap(), [0xc0, 2]);
    assert!(other_wire.try_recv().is_err());
    command(&mut control, "MIDI OFF");
    assert!(!other.valid());
    assert!(!fresh.valid());
    assert_eq!(fresh_wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
    assert_eq!(other_wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
    let (last, wire) = control.memory_output(7).unwrap();
    let current = control.lease(7, last).unwrap();
    drop(control);
    assert!(!current.valid());
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Disconnected));
}

#[test]
fn cue_port_fault_is_visible_before_status_and_cannot_impersonate_a_restart() {
    let (mut control, _, ports, _) = fixture();
    command(&mut control, "MIDI OUTPUT 1 41");
    let stale = control.lease(1, 1).unwrap();
    ports.rig().outputs.clear();
    assert!(stale.send(Instant::now(), &[[0xc7, 1, 0]]).is_err());
    assert!(!stale.valid());
    assert!(!control.output_matches(1, 1, "41"));
    assert!(control.lease(1, 1).is_err());
    assert!(command(&mut control, "MIDI STATUS 2").contains("outputs=1@41@1@FAULT@0@0@1@1@"));
    assert!(control.lease(1, 1).is_err());
    drop(control);
    let (mut fresh, _, _, _) = fixture();
    command(&mut fresh, "MIDI OUTPUT 1 42");
    assert!(!fresh.output_matches(1, 1, "41"));
    assert!(fresh.output_matches(1, 1, "42"));
}

#[test]
fn cue_send_does_not_lock_the_rendered_input_batch() {
    let (mut control, mut listener, ports, at) = fixture();
    command(&mut control, "MIDI INPUT 1 41 REMOTE");
    let (generation, wire) = control.memory_output(1).unwrap();
    let lease = control.lease(1, generation).unwrap();
    ports.put("A", at, &[0x90, 1, 2]);
    let mut held = listener.poll(at);
    assert_eq!(held.next(), Some(Signal::Remote(1, [0x90, 1, 2])));
    assert!(control.shared.try_lock().is_err());
    let (done, wait) = mpsc::channel();
    let render = std::thread::spawn(move || {
        let _ = done.send(lease.send(Instant::now(), &[[0xc1, 42, 0]]));
    });
    let admitted = wait.recv_timeout(Duration::from_secs(1));
    drop(held);
    render.join().unwrap();
    admitted.unwrap().unwrap();
    assert_eq!(wire.try_recv().unwrap(), [0xc1, 42]);
}

#[test]
fn cue_global_off_revokes_output_before_the_inflight_input_batch_finishes() {
    let (mut control, mut listener, ports, at) = fixture();
    command(&mut control, "MIDI INPUT 1 41 REMOTE");
    let (generation, wire) = control.memory_output(7).unwrap();
    let lease = control.lease(7, generation).unwrap();
    ports.put("A", at, &[0x90, 5, 127]);
    let mut held = listener.poll(at);
    assert_eq!(held.next(), Some(Signal::Remote(1, [0x90, 5, 127])));
    let (done, wait) = mpsc::channel();
    let editor = std::thread::spawn(move || {
        control.off();
        let _ = done.send(());
    });
    // The old output channel must close while the renderer is still
    // holding the input guard. No sleep, independent of scheduling order.
    let closed = wire.recv_timeout(Duration::from_secs(2));
    let valid = lease.valid();
    let waiting = wait.try_recv();
    drop(held);
    editor.join().unwrap();
    assert_eq!(closed, Err(mpsc::RecvTimeoutError::Disconnected));
    assert!(!valid);
    assert_eq!(waiting, Err(mpsc::TryRecvError::Empty));
    assert_eq!(read(&mut listener, at), [Signal::Release(1)]);
}

mod late_note;
mod revocation;
mod withdrawal;
