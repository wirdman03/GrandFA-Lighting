use super::*;

#[test]
fn starts_offline_and_forgets_configuration_on_emergency_stop() {
    let (mut c, mut link) = start();
    assert_eq!(
        c.command("SOCKET STATUS 42").unwrap(),
        "SOCKET STATUS #42 revision=0 slots=-"
    );
    assert_eq!(
        c.command("SOCKET CONFIG 0 1 OSC 42 192.0.2.1/24:40001 192.0.2.2:40002")
            .unwrap(),
        "SOCKET CONFIG 1 revision=1"
    );
    assert!(c.command("SOCKET ARM 1 1").is_err());
    assert!(c.master().is_none());
    assert_eq!(c.command("SOCKET OFF").unwrap(), "SOCKET OFF revision=2");
    link.capture(Instant::now(), |_| panic!("no input"));
}

use std::thread;

pub(super) const PRESS: &[u8] = b"/Go\0,T\0\0";
pub(super) const UP: &[u8] = b"/Go\0,F\0\0";
pub(super) const PRESS_HEX: &str = "2F476F002C540000";
pub(super) const ART: &[u8; 19] = b"Art-Net\0\x00\x97\0\x0e\x00\x2a\x0c\0\0\0\0";

#[derive(Default)]
pub(super) struct Rig {
    pub(super) pending: VecDeque<(SocketAddr, Vec<u8>)>,
    pub(super) sent: Vec<(SocketAddrV4, Vec<u8>)>,
    pub(super) writes: VecDeque<io::ErrorKind>,
    pub(super) reads: VecDeque<io::Error>,
    pub(super) short: bool,
    binds: Vec<SocketAddrV4>,
}

#[derive(Clone, Default)]
pub(super) struct Fake(pub(super) Arc<Mutex<Rig>>);

impl Datagram for Fake {
    fn send(&self, data: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        let mut state = self.0.lock().unwrap();
        if let Some(kind) = state.writes.pop_front() {
            return Err(kind.into());
        }
        if std::mem::take(&mut state.short) {
            return Ok(data.len() - 1);
        }
        state.sent.push((peer, data.to_vec()));
        Ok(data.len())
    }
    fn receive(&self, data: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        let mut state = self.0.lock().unwrap();
        if let Some(error) = state.reads.pop_front() {
            return Err(error);
        }
        let Some((peer, bytes)) = state.pending.pop_front() else {
            return Err(io::ErrorKind::WouldBlock.into());
        };
        let n = bytes.len().min(data.len());
        data[..n].copy_from_slice(&bytes[..n]);
        Ok((n, peer))
    }
}

impl Fake {
    pub(super) fn inject(&self, bytes: &[u8]) {
        self.0
            .lock()
            .unwrap()
            .pending
            .push_back((config(None).peer.into(), bytes.to_vec()));
    }
}

pub(super) fn config(stream: Option<u8>) -> Config {
    Config {
        slot: 0,
        source: 42,
        local: "192.0.2.1:40001".parse().unwrap(),
        peer: "192.0.2.2:40002".parse().unwrap(),
        prefix: 24,
        stream,
    }
}

fn fake(socket: Fake) -> (Control, Link) {
    pair(Box::new(move |addr| {
        socket.0.lock().unwrap().binds.push(addr);
        Ok(Box::new(socket.clone()))
    }))
}

fn apply(c: &mut Control, line: &str) -> String {
    c.command(line).unwrap_or_else(|e| panic!("{line}: {e}"))
}

fn reject(c: &mut Control, line: &str) {
    let rev = c.revision;
    assert!(!c.arming_master(line));
    let error = c.command(line).expect_err(line);
    assert!(error.starts_with("SOCKET "), "{line} {error}");
    assert_eq!(c.revision, rev);
}

fn row(c: &mut Control, slot: usize) -> Vec<String> {
    let line = apply(c, "SOCKET STATUS 54");
    assert!(line.starts_with("SOCKET STATUS #54 revision="));
    let (_, slots) = line.split_once(" slots=").unwrap();
    let fields: Vec<_> = slots
        .split(',')
        .find(|entry| entry.starts_with(&format!("{slot}@")))
        .unwrap()
        .split('@')
        .map(str::to_owned)
        .collect();
    assert_eq!(fields.len(), 22);
    fields
}

fn until(mut check: impl FnMut() -> bool) {
    let deadline = Instant::now() + Duration::from_secs(2);
    while !check() {
        assert!(Instant::now() < deadline, "worker deadline exceeded");
        thread::yield_now();
    }
}

#[test]
fn malformed_requests_arbitrary_packets_and_unsafe_addresses_are_rejected_before_bind() {
    let (mut c, _) = pair(Box::new(|_| panic!("unexpected bind")));
    for line in [
        "",
        "SOCKET",
        "SOCKET STATUS",
        "SOCKET STATUS 0 0",
        "SOCKET STATUS +1",
        "SOCKET STATUS 18446744073709551616",
        "SOCKET STATUS 1\nSOCKET OFF",
        "SOCKET OFF\t",
        "SOCKET CID 0 A",
        "SOCKET ARM 0 0",
        "SOCKET ARM 0 1",
        "SOCKET ARM 0 9",
        "SOCKET DROP 0 1",
        "SOCKET OFF 0 1",
        "SOCKET SEND 0 42 2F476F002C540000",
        "SOCKET SEND 0 1",
        "SOCKET CONFIG 0",
        "SOCKET CONFIG 0 1 OSC",
        "SOCKET CONFIG 0 1 OSC 1 192.0.2.1/24:40000 192.0.2.2:40001 42",
        "SOCKET CONFIG 0 1 ART 1 192.0.2.1/24:40000 192.0.2.2:40001",
        "SOCKET CONFIG 0 1 ART 1 192.0.2.1/24:40000 192.0.2.2:40001 256",
        "SOCKET CONFIG 0 1 ART 1 192.0.2.1/24:40000 192.0.2.2:40001 42 X",
        "SOCKET CONFIG 0 1 MIDI 1 192.0.2.1/24:40000 192.0.2.2:40001",
        "SOCKET CONFIG 0 9 OSC 1 192.0.2.1/24:40000 192.0.2.2:40001",
        "SOCKET CONFIG 0 1 OSC 0 192.0.2.1/24:40000 192.0.2.2:40001",
        "SOCKET CONFIG 0 1 OSC 65536 192.0.2.1/24:40000 192.0.2.2:40001",
    ] {
        reject(&mut c, line)
    }
    reject(&mut c, &"SOCKET OFF ".repeat(55));
    assert!(c
        .command("SOCKET STATUS 7 4")
        .unwrap_err()
        .starts_with("SOCKET STATUS #7 "));
    for addresses in [
        "0.0.0.0/24:40000 0.0.0.2:40001",
        "192.0.2.1/24:40000 192.0.2.255:40001",
        "192.0.2.1/24:40000 192.0.3.2:40001",
        "192.0.2.1/24:40000 192.0.2.1:40001",
        "192.0.2.1/24:40000 239.255.0.2:40001",
        "192.0.2.1/24:40000 DNS:40001",
        "127.0.0.1/8:40000 127.0.0.1:40000",
        "192.0.2.1/24:0 192.0.2.2:40000",
        "192.0.2.1:40000 192.0.2.2:40000",
        "192.0.2.1/0:40000 192.0.2.2:40000",
    ] {
        reject(&mut c, &format!("SOCKET CONFIG 0 1 OSC 1 {addresses}"));
    }
    assert!(c.feedback(0, 1, PRESS_HEX).is_err());
    assert!(c.slots.iter().all(Option::is_none));
}

#[test]
fn endpoint_conflicts_capacity_and_replacing_disarmed_config() {
    let (mut c, _) = pair(Box::new(|_| panic!("unexpected bind")));
    apply(
        &mut c,
        "SOCKET CONFIG 0 1 OSC 1 192.0.2.1/24:40001 192.0.2.2:41001",
    );
    for clash in [
        "OSC 1 192.0.2.1/24:40002 192.0.2.4:41001",
        "OSC 2 192.0.2.1/24:40001 192.0.2.4:41001",
        "OSC 2 192.0.2.1/25:40002 192.0.2.4:41001",
        "OSC 2 192.0.2.2/24:41001 192.0.2.4:41001",
        "OSC 2 192.0.2.2/24:41002 192.0.2.4:41001",
        "OSC 2 192.0.2.4/24:40001 192.0.2.1:40001",
        "ART 2 192.0.2.4/24:40001 192.0.2.1:40002 0",
    ] {
        reject(&mut c, &format!("SOCKET CONFIG 1 2 {clash}"))
    }
    for n in 2..=SLOTS {
        apply(
            &mut c,
            &format!(
                "SOCKET CONFIG {} {n} OSC {n} 192.0.2.1/24:{} 192.0.2.2:41001",
                n - 1,
                40000 + n
            ),
        );
    }
    assert_eq!(c.slots.iter().flatten().count(), 8);
    apply(
        &mut c,
        "SOCKET CONFIG 8 8 ART 65535 192.0.2.1/24:40008 192.0.2.2:41001 255",
    );
    let fields = row(&mut c, 8);
    assert_eq!(
        &fields[..10],
        &[
            "8",
            "ART",
            "65535",
            "192.0.2.1/24:40008",
            "192.0.2.2:41001",
            "255",
            "0",
            "READY",
            "-",
            "-"
        ]
    );
    assert!(fields[10..21].iter().all(|v| v == "0"));
    assert_eq!(fields[21], "-");
    reject(&mut c, "SOCKET DROP 8 8");
    apply(&mut c, "SOCKET DROP 9 8");
    assert_eq!(c.slots.iter().flatten().count(), 7);
}

#[test]
fn editor_can_guard_exact_art_arm_and_only_one_master_survives_until_stop() {
    let socket = Fake::default();
    let (mut c, mut link) = fake(socket.clone());
    apply(
        &mut c,
        "SOCKET CONFIG 0 8 ART 42 192.0.2.1/24:40001 192.0.2.2:40002 42",
    );
    apply(
        &mut c,
        "SOCKET CONFIG 1 2 ART 99 192.0.2.1/24:40003 192.0.2.2:40002 0",
    );
    apply(
        &mut c,
        "SOCKET CONFIG 2 1 OSC 1 192.0.2.1/24:40004 192.0.2.2:40002",
    );
    for bad in [
        "SOCKET ARM 2 8",
        "SOCKET ARM 3 1",
        "SOCKET ARM 3 3",
        "SOCKET ARM 3 2 extra",
        "SOCKET ARM 3 8\n",
        "SOCKET OFF 3 8",
    ] {
        assert!(!c.arming_master(bad));
    }
    assert!(c.arming_master("SOCKET ARM 003 08"));
    assert_eq!(c.master(), None);
    assert_eq!(apply(&mut c, "SOCKET ARM 3 8"), "SOCKET ARM 8 revision=4");
    assert_eq!(c.master(), Some((8, 42)));
    reject(&mut c, "SOCKET ARM 4 2");
    reject(&mut c, "SOCKET ARM 4 8");
    reject(&mut c, "SOCKET DROP 4 8");
    reject(
        &mut c,
        "SOCKET CONFIG 4 8 OSC 2 192.0.2.1/24:40001 192.0.2.2:40002",
    );
    assert!(c.feedback(4, 42, PRESS_HEX).is_err());
    socket.inject(ART);
    let mut received = 0;
    until(|| {
        let now = Instant::now();
        link.capture(now, |signal| {
            let Signal::Art {
                source,
                stream,
                position_ms,
                at,
            } = signal
            else {
                panic!("expected timecode")
            };
            assert!(at <= now);
            assert_eq!((source, stream, position_ms), (42, 42, 500));
            received += 1;
            true
        });
        received == 1
    });
    let fields = row(&mut c, 8);
    assert_eq!(&fields[6..8], &["4", "ARMED"]);
    assert!(fields[8].parse::<u64>().is_ok());
    assert_eq!(&fields[9..14], &["500", "1", "0", "1", "0"]);
    socket
        .0
        .lock()
        .unwrap()
        .reads
        .push_back(io::ErrorKind::ConnectionReset.into());
    let stats = c.slots[7].as_ref().unwrap().stats.clone();
    until(|| read(&stats.errors) == 1);
    assert_eq!(c.master(), Some((8, 42)));
    assert_eq!(row(&mut c, 8)[21], "IO");
    reject(&mut c, "SOCKET ARM 4 2");
    c.stop_master().unwrap();
    c.stop_master().unwrap();
    assert_eq!(c.master(), None);
    assert_eq!(c.revision, 5);
    assert!(c.arming_master("SOCKET ARM 5 2"));
    apply(&mut c, "SOCKET ARM 5 2");
    let mut data = *ART;
    data[13] = 0;
    socket.inject(&data);
    let stats = c.slots[1].as_ref().unwrap().stats.clone();
    until(|| read(&stats.received) == 1);
    let mut signals = Vec::new();
    until(|| {
        link.capture(Instant::now(), |s| {
            match s {
                Signal::ResetTime(id) => signals.push((id, false)),
                Signal::Art { source, .. } => signals.push((source, true)),
                _ => panic!("unexpected signal"),
            }
            true
        });
        signals.len() == 2
    });
    assert_eq!(signals, [(42, false), (99, true)]);
    c.off();
    link.capture(Instant::now(), |s| {
        assert_eq!(s, Signal::ResetTime(99));
        signals.push((99, false));
        true
    });
    assert_eq!(signals.len(), 3);
    link.capture(Instant::now(), |_| panic!("reset repeated"));
    assert!(socket.0.lock().unwrap().sent.is_empty());
}

#[test]
fn feedback_requires_current_revision_confirmed_source_and_valid_engine_packet() {
    let socket = Fake::default();
    let (mut c, mut link) = fake(socket.clone());
    apply(
        &mut c,
        "SOCKET CONFIG 0 1 OSC 42 192.0.2.1/24:40001 192.0.2.2:40002",
    );
    assert!(c.feedback(1, 42, PRESS_HEX).is_err());
    socket.inject(PRESS);
    apply(&mut c, "SOCKET ARM 1 1");
    assert_eq!(socket.0.lock().unwrap().binds.len(), 1);
    assert_eq!(row(&mut c, 1)[10], "0");
    assert!(c.feedback(1, 42, PRESS_HEX).is_err());
    assert!(c.feedback(2, 41, PRESS_HEX).is_err());
    for malformed in [
        "",
        "AB",
        "A",
        "ZZZZZZZZ",
        "/GO",
        "2F476F002C54000000",
        "00000000",
        &"11".repeat(109),
    ] {
        assert!(c
            .feedback(2, 42, malformed)
            .unwrap_err()
            .starts_with("SOCKET SEND "));
    }
    assert!(socket.0.lock().unwrap().sent.is_empty());
    assert_eq!(
        c.feedback(2, 42, PRESS_HEX).unwrap(),
        "SOCKET SEND 42 revision=2"
    );
    assert_eq!(
        socket.0.lock().unwrap().sent,
        [(config(None).peer, PRESS.to_vec())]
    );
    socket.inject(PRESS);
    socket.inject(UP);
    let mut count = 0;
    until(|| {
        link.capture(Instant::now(), |s| {
            assert_eq!(s, Signal::Osc(42, UP));
            count += 1;
            false
        });
        count == 1
    });
    let fields = row(&mut c, 1);
    assert_eq!(&fields[10..14], &["1", "1", "0", "1"]);
    assert_eq!(fields[17], "1");
    assert_eq!(socket.0.lock().unwrap().sent.len(), 1);
    apply(&mut c, "SOCKET OFF 2 1");
    assert_eq!(&row(&mut c, 1)[6..8], &["2", "READY"]);
    assert!(!c.arming_master("SOCKET ARM 3 1"));
    apply(&mut c, "SOCKET ARM 3 1");
    assert_eq!(row(&mut c, 1)[10], "0");
    socket.inject(PRESS);
    let stats = c.slots[0].as_ref().unwrap().stats.clone();
    until(|| read(&stats.received) == 1);
    let mut events = Vec::new();
    until(|| {
        link.capture(Instant::now(), |s| {
            match s {
                Signal::Release(42) => events.push("release"),
                Signal::Osc(42, bytes) if bytes == PRESS => events.push("press"),
                _ => panic!("unexpected signal"),
            }
            true
        });
        events.len() == 2
    });
    assert_eq!(events, ["release", "press"]);
    c.revision = u64::MAX;
    reject(&mut c, &format!("SOCKET OFF {} 1", u64::MAX));
    apply(&mut c, "SOCKET OFF");
    assert_eq!(c.revision, u64::MAX);
    assert!(c.slots.iter().all(Option::is_none));
    assert!(c.feedback(u64::MAX, 42, PRESS_HEX).is_err());
    link.capture(Instant::now(), |s| {
        assert_eq!(s, Signal::Release(42));
        events.push("release");
        true
    });
    assert_eq!(events.len(), 3);
    assert_eq!(socket.0.lock().unwrap().sent.len(), 1);
}

#[path = "loopback_tests.rs"]
mod loopback;

#[test]
fn arm_failure_preserves_revision_and_a_different_generation_does_not_consume_old_mail() {
    let socket = Fake::default();
    let (mut c, mut link) = fake(socket.clone());
    apply(
        &mut c,
        "SOCKET CONFIG 0 1 OSC 42 192.0.2.1/24:40001 192.0.2.2:40002",
    );
    for _ in 0..33 {
        socket.inject(PRESS);
    }
    reject(&mut c, "SOCKET ARM 1 1");
    assert_eq!(row(&mut c, 1)[7], "READY");
    assert_eq!(socket.0.lock().unwrap().pending.len(), 1);
    socket
        .0
        .lock()
        .unwrap()
        .reads
        .push_back(io::ErrorKind::ConnectionReset.into());
    reject(&mut c, "SOCKET ARM 1 1");
    assert_eq!(row(&mut c, 1)[6], "0");
    apply(&mut c, "SOCKET ARM 1 1");
    socket.inject(PRESS);
    let stats = c.slots[0].as_ref().unwrap().stats.clone();
    until(|| read(&stats.received) == 1);
    apply(&mut c, "SOCKET OFF 2 1");
    apply(&mut c, "SOCKET ARM 3 1");
    assert!(c.feedback(2, 42, PRESS_HEX).is_err());
    link.capture(Instant::now(), |_| panic!("old pending packet"));
    socket.inject(UP);
    let mut got = 0;
    until(|| {
        link.capture(Instant::now(), |s| {
            assert_eq!(s, Signal::Osc(42, UP));
            got += 1;
            true
        });
        got == 1
    });
    drop(c);
    link.capture(Instant::now(), |s| {
        assert_eq!(s, Signal::Release(42));
        got += 1;
        true
    });
    assert_eq!(got, 2);
    assert!(socket.0.lock().unwrap().sent.is_empty());
}

#[test]
fn documented_commands_configure_two_directions_offline_without_sending() {
    let (mut c, _) = pair(Box::new(|_| panic!("example attempted to bind")));
    let guide = include_str!("../../docs/osc-live.md");
    let block = guide
        .split("```text\n")
        .nth(1)
        .unwrap()
        .split("```")
        .next()
        .unwrap();
    let replies = block
        .lines()
        .map(|line| apply(&mut c, line))
        .collect::<Vec<_>>();
    assert_eq!(replies.len(), 7);
    assert_eq!(replies[0], "SOCKET STATUS #41 revision=0 slots=-");
    assert!(replies[3].starts_with("SOCKET STATUS #42 revision=2 slots=1@OSC@42@"));
    assert!(replies[3].contains(",2@ART@43@"));
    assert_eq!(replies[3].matches("@0@READY@-@-@").count(), 2);
    assert_eq!(replies[6], "SOCKET STATUS #43 revision=4 slots=-");
}

#[test]
fn osc_retirement_cannot_release_a_midi_key_with_the_same_source_number() {
    let mut s = lanterne::session::Session::default();
    for line in [
        "PATCH 1 1 1 DIM",
        "SELECT 1",
        "SET DIM 65535",
        "STORE 1 0",
        "CLEAR",
        "REMOTE BIND 1 42 OSC 2F476F B GO 1:1",
        "REMOTE BIND 2 42 NOTE 1 60 GO 1:1",
    ] {
        s.execute(line, 0).unwrap();
    }
    let saved = s.encode();
    let socket = Fake::default();
    let (mut c, mut link) = fake(socket.clone());
    apply(
        &mut c,
        "SOCKET CONFIG 0 1 OSC 42 192.0.2.1/24:40001 192.0.2.2:40002",
    );
    apply(&mut c, "SOCKET ARM 1 1");
    s.engine.midi_input(42, &[0x90, 60, 127], 1).unwrap();
    socket.inject(PRESS);
    let mut count = 0;
    until(|| {
        link.capture(Instant::now(), |signal| {
            let Signal::Osc(source, bytes) = signal else {
                panic!("OSC expected")
            };
            s.engine.osc_input(source, bytes, 2).unwrap();
            count += 1;
            true
        });
        count == 1
    });
    for n in 1..=2 {
        assert!(s
            .execute(&format!("REMOTE STATE {n}"), 3)
            .unwrap()
            .contains("held=1"));
    }
    c.off();
    link.capture(Instant::now(), |signal| {
        let Signal::Release(source) = signal else {
            panic!("release expected")
        };
        s.engine.osc_release(source);
        true
    });
    assert!(s.execute("REMOTE STATE 1", 4).unwrap().contains("held=0"));
    assert!(s.execute("REMOTE STATE 2", 4).unwrap().contains("held=1"));
    assert_eq!(s.encode(), saved);
}

#[test]
fn off_acknowledgment_excludes_outstanding_callbacks_and_queued_actions() {
    let socket = Fake::default();
    let (mut c, mut link) = fake(socket.clone());
    apply(
        &mut c,
        "SOCKET CONFIG 0 1 OSC 42 192.0.2.1/24:40001 192.0.2.2:40002",
    );
    apply(&mut c, "SOCKET ARM 1 1");
    let stats = c.slots[0].as_ref().unwrap().stats.clone();
    socket.inject(PRESS);
    until(|| read(&stats.received) == 1);
    let shared = c.shared.clone();
    thread::scope(|scope| {
        let (start, stopping) = std::sync::mpsc::sync_channel(1);
        let (complete, ack) = std::sync::mpsc::sync_channel(1);
        let control = scope.spawn(move || {
            stopping.recv_timeout(Duration::from_secs(2)).unwrap();
            c.off();
            complete.send(()).unwrap();
        });
        let mut issued = false;
        until(|| {
            link.capture(Instant::now(), |signal| {
                assert_eq!(signal, Signal::Osc(42, PRESS));
                assert!(shared.try_lock().is_err());
                socket.inject(UP);
                socket.inject(PRESS);
                until(|| read(&stats.received) == 3);
                start.send(()).unwrap();
                assert!(ack.try_recv().is_err());
                issued = true;
                true
            });
            issued
        });
        ack.recv_timeout(Duration::from_secs(2)).unwrap();
        control.join().unwrap();
    });
    let mut releases = 0;
    link.capture(Instant::now(), |s| {
        assert_eq!(s, Signal::Release(42));
        releases += 1;
        true
    });
    assert_eq!(releases, 1);
    assert_eq!(read(&stats.applied), 1);
    link.capture(Instant::now(), |_| panic!("late packet"));
}
