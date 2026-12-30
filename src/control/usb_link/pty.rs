//! Dynamic selection through the real editor and renderer mailbox. The
//! only inventory is the private PTY held by this test's editor thread.
use super::*;
mod shehds;
mod widget;
use crate::{
    control::{Channel, Live, Ports},
    serial::link::devices::plug::{self, Pty},
};
use lanterne::session::Session;
use std::{
    collections::BTreeMap,
    sync::mpsc::{self, SyncSender},
    thread::{self, JoinHandle},
};

type Samples = BTreeMap<u16, [u8; 512]>;
type Tick = (u64, SyncSender<(u64, Samples)>);

struct Desk {
    editor: Editor,
    _inventory: plug::Inventory,
    ticks: SyncSender<Tick>,
    worker: Option<JoinHandle<()>>,
    tag: u64,
}

fn has(line: &str, fields: &str) {
    for field in fields.split_whitespace() {
        assert!(
            line.split_whitespace().any(|item| item == field),
            "missing {field} in {line}"
        );
    }
}

impl Desk {
    fn new() -> Self {
        Self::with_dark_ticks(0, || {})
    }

    fn with_dark_ticks(dark_ticks: u8, drain: impl Fn() + Send + 'static) -> Self {
        let inventory = plug::Inventory::acquire();
        let (send, requests): (Channel, _) = mpsc::sync_channel(8);
        let (ticks, render) = mpsc::sync_channel::<Tick>(1);
        let wake = crate::cadence::Pacer::new().wake();
        let (bridge, _outlet) = crate::bridge::start();
        let (midi, _listener) = crate::midi_hub::start();
        let (network, _ports) = crate::net_dmx::start();
        let (sockets, _channels) = crate::telemetry::start();
        let editor = Editor::new(
            send,
            wake,
            Default::default(),
            Default::default(),
            Ports {
                bridge,
                midi,
                network,
                sockets,
            },
        );
        let worker = thread::spawn(move || {
            let mut live = Live::default();
            let mut slot = Box::<Slot>::default();
            let mut now = 0;
            while let Ok((req, reply)) = requests.recv() {
                // A single render turn can be queued before a read-only
                // barrier. It never sleeps or polls any outside endpoint.
                if let Ok((ms, completed)) = render.try_recv() {
                    assert!(ms >= now);
                    now = ms;
                    slot.capture(&mut live.engine, ms);
                    live.engine
                        .drive_with(ms, |_, _, _, _| panic!("unexpected automatic cue"));
                    let frames = live.engine.frames(ms);
                    slot.submit(&frames, ms);
                    completed.send((live.revision, frames)).unwrap();
                }
                let send = move |answer| reply.send((answer, None)).unwrap();
                match req {
                    Request::UsbLink(action @ Action::Dark(_)) => {
                        let (tx, rx) = mpsc::sync_channel(1);
                        slot.change(&live.engine, action, move |answer| tx.send(answer).unwrap());
                        let answer = rx.recv().unwrap();
                        let prepared = answer.is_ok();
                        send(answer);
                        if prepared {
                            // The production renderer ticks independently of the editor.
                            for _ in 0..dark_ticks {
                                now += 25;
                                slot.submit(&live.engine.frames(now), now);
                                drain();
                            }
                        }
                    }
                    Request::UsbLink(action) => slot.change(&live.engine, action, send),
                    Request::Line(line) if line.split_whitespace().next() == Some("USB") => {
                        slot.dispatch(&live.engine, &line, send)
                    }
                    Request::Quit => {
                        send(Ok("QUIT".into()));
                        break;
                    }
                    other => {
                        let cold = matches!(other, Request::Replace { keep: false, .. });
                        let answer = live.apply(other, now);
                        if cold && answer.is_ok() {
                            slot.off();
                        }
                        let _ = live.engine.take_launch();
                        assert_eq!(live.engine.take_mapper_cue(), None);
                        send(answer);
                    }
                }
            }
        });
        Self {
            editor,
            _inventory: inventory,
            ticks,
            worker: Some(worker),
            tag: 0,
        }
    }

    fn ok(&mut self, line: &str) -> String {
        let reply = self.editor.line(line).unwrap();
        assert!(reply.starts_with("OK "), "{line}: {reply}");
        reply
    }

    fn setup(&mut self, commands: &str) {
        for line in commands.split(';') {
            self.ok(line.trim());
        }
    }

    fn link(&mut self, op: &str) -> String {
        if op == "SCAN" {
            assert!(plug::Inventory::active());
        }
        self.tag += 1;
        let line = format!("USBLINK {} {op}", self.tag);
        let reply = self.ok(&line);
        let prefix = format!(
            "OK USBLINK #{} generation={} revision={} ",
            self.tag,
            self.g(),
            self.editor.revision
        );
        assert!(reply.starts_with(&prefix), "{reply}");
        reply
    }

    fn denied(&mut self, op: &str, reason: &str) {
        self.tag += 1;
        let reply = self
            .editor
            .line(&format!("USBLINK {} {op}", self.tag))
            .unwrap();
        assert!(
            reply.starts_with(&format!("ERR USBLINK #{} ", self.tag)) && reply.contains(reason),
            "{op}: {reply}"
        );
    }

    fn g(&self) -> u64 {
        self.editor.usb.generation
    }

    fn scan(&mut self) -> u64 {
        let g = self.g();
        let report = self.link("SCAN");
        assert_eq!(self.g(), g + 1);
        has(
            &report,
            &format!("device=- ports={} mode=NONE armed=false", hex(plug::NAME)),
        );
        self.g()
    }

    fn open(&mut self, direction: &str) {
        let g = self.scan();
        let report = self.link(&format!("OPEN {g} 1 {direction}"));
        assert_eq!(self.g(), g + 1);
        has(
            &report,
            &format!(
                "device={} ports=- mode={direction} armed=false fault=-",
                hex(plug::NAME)
            ),
        );
    }

    fn arm(&mut self, route: &str) {
        let g = self.g();
        let status = self.link(&format!("ARM {g} {} {route}", self.editor.revision));
        assert_eq!(self.g(), g + 1);
        has(&status, "armed=true fault=-");
    }

    fn last(&mut self, u: u16, sent: u64, frame: &[u8; 512]) {
        let g = self.g();
        let (rev, tag) = (self.editor.revision, self.tag + 1);
        let device = hex(plug::NAME);
        let mut packet = String::new();
        for byte in output(frame) {
            write!(packet, "{byte:02X}").unwrap();
        }
        assert_eq!(
            self.link(&format!("LAST {g}")),
            format!("OK USBLINK #{tag} generation={g} revision={rev} device={device} ports=- USB LAST universe={u} sent={sent} packet={packet}")
        );
        assert_eq!((self.g(), self.editor.revision), (g, rev));
    }

    fn close(&mut self) {
        let g = self.g();
        let status = self.link(&format!("CLOSE {g}"));
        assert_eq!(self.g(), g + 1);
        has(&status, "mode=NONE device=- ports=- armed=false");
    }

    fn tick(&mut self, at: u64) -> [u8; 512] {
        self.render(at, 1)
    }

    fn render(&mut self, at: u64, universe: u16) -> [u8; 512] {
        let (send, receive) = mpsc::sync_channel(1);
        self.ticks.send((at, send)).unwrap();
        self.link("STATUS");
        let (revision, frames) = receive.recv_timeout(Duration::from_secs(2)).unwrap();
        assert_eq!(self.editor.revision, revision);
        assert_eq!(frames.len(), 1);
        frames[&universe]
    }
}

impl Drop for Desk {
    fn drop(&mut self) {
        let quit = self.editor.line("QUIT");
        let joined = self.worker.take().unwrap().join();
        if !thread::panicking() {
            assert!(quit.is_none());
            joined.unwrap();
        }
    }
}

// Independent USB Pro packet, including the start code. Do not ask the
// writer under test to generate its own expected bytes.
fn output(frame: &[u8; 512]) -> Vec<u8> {
    let mut packet = vec![0x7e, 6, 1, 2, 0];
    packet.extend(frame);
    packet.push(0xe7);
    packet
}

// The original stop remains immediate. The new command must prove two
// complete sends from the same arm generation before acknowledging darkness.
#[test]
fn dark_cut_holds_motion_does_not_change_the_show_and_never_rearms() {
    let port = std::sync::Arc::new(Pty::new());
    let tap = port.clone();
    let mut desk = Desk::with_dark_ticks(3, move || tap.expect(&output(&look(0, 0x1234))));
    desk.setup(SHOW);
    desk.open("OUT");
    desk.denied(&format!("DARK {}", desk.g()), "armée");
    desk.arm("OUT 1");
    let g = desk.g();
    let journal = desk.editor.journal.encode_for_disk().unwrap();
    let old = desk.tick(0);
    port.expect(&output(&old));
    desk.denied(&format!("DARK {}", g - 1), "modifié");
    desk.denied(&format!("DARK 0{g}"), "modifié");
    desk.denied(&format!("DARK {g} NOW"), "invalide");
    desk.ok("GO 1:2");
    let revision = desk.editor.revision;
    has(
        &desk.link(&format!("DARK {g}")),
        "mode=OUT armed=false sent=4 dropped=0 fault=-",
    );
    assert_eq!(desk.editor.revision, revision);
    assert_eq!(desk.g(), g + 1);
    desk.denied(&format!("DARK {g}"), "modifié");
    assert_eq!(desk.tick(1000), look(53001, 41000));
    port.quiet();
    assert_eq!(desk.editor.journal.encode_for_disk().unwrap(), journal);
    desk.arm("OUT 1");
    let normal = desk.tick(1025);
    assert_eq!(normal, look(53001, 41000));
    port.expect(&output(&normal));
    desk.link("OFF");
    port.quiet();
}

#[test]
fn dark_cut_reports_missing_first_frame_or_timeout_and_still_disarms() {
    let port = Pty::new();
    let mut desk = Desk::with_dark_ticks(1, || {});
    desk.setup(SHOW);
    desk.open("OUT");
    desk.arm("OUT 1");
    desk.denied(
        &format!("DARK {}", desk.g()),
        "USB désarmé, noir non confirmé",
    );
    has(&desk.link("STATUS"), "armed=false sent=0");
    port.quiet();
    desk.arm("OUT 1");
    let lit = desk.tick(0);
    port.expect(&output(&lit));
    desk.denied(
        &format!("DARK {}", desk.g()),
        "USB désarmé, noir non confirmé",
    );
    has(&desk.link("STATUS"), "armed=false sent=2");
    port.expect(&output(&look(0, 0x1234)));
    assert_eq!(desk.tick(100), lit);
    port.quiet();
}

#[test]
fn flat_ten_red_green_blue_white_and_virtual_six_channels_go_dark() {
    for (profile, lit) in [
        (
            "DIM=1,R=2,G=3,B=4,W=5,A=6,UV=7,STROBE=8,AUX1=9,SPEED=10",
            vec![255, 255, 51, 255, 255, 126, 231, 0, 0, 0],
        ),
        (
            "R=1,G=2,B=3,W=4,A=5,UV=6",
            vec![255, 51, 255, 255, 126, 231],
        ),
    ] {
        let port = std::sync::Arc::new(Pty::new());
        let tap = port.clone();
        let mut desk = Desk::with_dark_ticks(3, move || tap.expect(&output(&[0; 512])));
        desk.ok(&format!("PATCH 1 1 10 {profile}"));
        desk.setup("SELECT 1;SET DIM 65535;SET R 65535;SET G 13107;SET B 65535;SET W 65535;SET A 32382;SET UV 59367");
        desk.open("OUT");
        desk.arm("OUT 1");
        let mut expected = [0; 512];
        expected[9..9 + lit.len()].copy_from_slice(&lit);
        assert_eq!(desk.tick(0), expected);
        port.expect(&output(&expected));
        has(
            &desk.link(&format!("DARK {}", desk.g())),
            "armed=false sent=4 fault=-",
        );
        assert_eq!(desk.tick(200), expected);
        port.quiet();
    }
}

fn look(dim: u16, pan: u16) -> [u8; 512] {
    let mut frame = [0; 512];
    [frame[0], frame[511]] = dim.to_be_bytes();
    [frame[510], frame[1]] = pan.to_be_bytes();
    frame
}

const SHOW: &str = "PATCH 1 1 1 DIM=1+512,PAN=511+2;SELECT 1;
    SET DIM 32487;SET PAN 4660;STORE 1:1 0;
    SET DIM 53001;SET PAN 41000;STORE 1:2 1000;CLEAR;GO 1:1";

#[test]
fn last_is_passive_follows_completed_writes_and_expires_with_each_arm() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    desk.setup(SHOW);
    desk.open("OUT");
    desk.denied(&format!("LAST {}", desk.g()), "armée");
    desk.arm("OUT 1");
    let g = desk.g();
    for bad in [
        "LAST",
        "LAST 0",
        "LAST 01",
        "LAST +3",
        "LAST 3 EXTRA",
        "LAST 3 AGE OFF",
        "LAST 3 AGE AGE",
        "SAMPLE 3 AGE",
        "SAMPLE 3",
    ] {
        desk.denied(bad, "");
    }
    desk.denied(&format!("LAST {g}"), "aucune trame USB Pro disponible");
    wire.quiet();
    let first = look(0x7ee7, 0x1234);
    assert_eq!(desk.tick(0), first);
    wire.expect(&output(&first));
    desk.last(1, 1, &first);
    let read_age = |desk: &mut Desk| {
        let answer = desk.link(&format!("LAST {g} AGE"));
        assert!(answer.contains(" USB LAST universe=1 sent=1 age_ms="));
        let (ms, packet) = answer
            .split_once("age_ms=")
            .unwrap()
            .1
            .split_once(" packet=")
            .unwrap();
        let mut expected = String::new();
        for b in output(&first) {
            write!(expected, "{b:02X}").unwrap();
        }
        assert_eq!(packet, expected);
        ms.parse::<u64>().unwrap()
    };
    let age = read_age(&mut desk);
    let begin = Instant::now();
    desk.setup("SELECT 1;SET DIM 0");
    // The show revision advanced, but no new frame has been submitted.
    desk.last(1, 1, &first);
    wire.quiet();
    let waited = begin.elapsed().as_millis() as u64;
    assert!(read_age(&mut desk) >= age + waited);
    let second = look(0, 0x1234);
    assert_eq!(desk.tick(25), second);
    wire.expect(&output(&second));
    desk.last(1, 2, &second);
    desk.link("OFF");
    desk.denied(&format!("LAST {g}"), "modifié");
    desk.denied(&format!("LAST {g} AGE"), "modifié");
    desk.denied(&format!("LAST {}", desk.g()), "armée");
    desk.arm("OUT 1");
    desk.denied(
        &format!("LAST {}", desk.g()),
        "aucune trame USB Pro disponible",
    );
    desk.tick(50);
    wire.expect(&output(&second));
    desk.last(1, 3, &second);
    desk.close();
    wire.restored();
    let other = Pty::new();
    desk.open("OUT");
    desk.arm("OUT 1");
    desk.denied(&format!("LAST {g}"), "modifié");
    desk.denied(
        &format!("LAST {}", desk.g()),
        "aucune trame USB Pro disponible",
    );
    desk.tick(75);
    other.expect(&output(&second));
    desk.last(1, 1, &second);
    wire.quiet();
    desk.close();
    other.restored();
}

#[test]
fn last_does_not_read_a_simulation_or_expose_a_raw_usb_command() {
    let mut desk = Desk::new();
    desk.setup(SHOW);
    desk.denied("LAST 0", "choisir");
    desk.link("LAB 0");
    desk.arm("OUT 1");
    desk.tick(0);
    let g = desk.g();
    desk.denied(&format!("LAST {g}"), "armée");
    let before = desk.link(&format!("SAMPLE {g}"));
    assert!(before.contains("USB SAMPLE universe=1 sent=1 packet=7E06010200"));
    let timed = desk.link(&format!("SAMPLE {g} AGE"));
    assert!(timed.contains("USB SAMPLE universe=1 sent=1 age_ms="));
    assert_eq!(
        timed.split_once("packet=").unwrap().1,
        before.split_once("packet=").unwrap().1
    );
    assert!(desk.editor.line("USB LAST").unwrap().starts_with("ERR "));
    assert_eq!(desk.g(), g);
    desk.close();
    desk.link(&format!("LAB {} RAW", desk.g()));
    desk.arm("RAW 1");
    desk.denied(&format!("LAST {}", desk.g()), "armée");
    desk.close();
}

#[test]
fn a_changed_terminal_requires_a_fresh_arm_without_retaining_the_old_mapping() {
    let port = Pty::new();
    let mut desk = Desk::new();
    desk.setup(SHOW);
    desk.open("OUT");
    let rev = desk.editor.revision;
    let first = desk.g();
    port.output_translation(true);
    desk.denied(&format!("ARM {first} {rev} OUT 1"), "mode binaire requis");
    has(&desk.link("STATUS"), "mode=OUT armed=false");
    port.output_translation(false);
    desk.denied(&format!("ARM {first} {rev} OUT 1"), "modifié");
    desk.arm("OUT 1");
    let frame = desk.tick(0);
    port.expect(&output(&frame));
    port.output_translation(true);
    desk.denied(
        &format!("ARM {} {rev} OUT 1", desk.g()),
        "mode binaire requis",
    );
    has(&desk.link("STATUS"), "mode=OUT armed=false");
    assert_eq!(desk.tick(25), frame);
    port.quiet();
    desk.close();
    port.restored();
}

#[test]
fn output_follows_the_show_across_a_deliberate_cut_reopen_and_disconnect() {
    let first = Pty::new();
    let mut desk = Desk::new();
    desk.setup(SHOW);
    let journal = desk.editor.journal.encode_for_disk().unwrap();
    let idle = desk.link("STATUS");
    has(&idle, "mode=NONE device=- armed=false");
    desk.open("OUT");
    first.binary();
    let start = look(0x7ee7, 0x1234);
    assert_eq!(desk.tick(0), start);
    first.quiet();
    assert!(desk
        .editor
        .line("USB ARM OUT 1")
        .unwrap()
        .starts_with("ERR "));
    let rev = desk.editor.revision;
    desk.denied(&format!("ARM {} {rev} IN 4 8", desk.g()), "direction");
    desk.denied(&format!("ARM {} {rev} OUT 3", desk.g()), "univers");
    let armed = desk.g();
    desk.arm("OUT 1");
    desk.denied(&format!("ARM {armed} {rev} OUT 1"), "modifié");
    for at in [16, 41, 66, 91] {
        assert_eq!(desk.tick(at), start);
        first.expect(&output(&start));
    }
    has(&desk.link("STATUS"), "sent=4 armed=true universe=1");
    desk.ok("GO 1:2");
    let generation = desk.g();
    has(&desk.link("OFF"), "mode=OUT armed=false");
    desk.denied(&format!("ARM {generation} {rev} OUT 1"), "modifié");
    assert_eq!(desk.tick(341), look(37616, 13745));
    first.quiet();
    desk.close();
    first.restored();
    let second = Pty::new();
    desk.open("OUT");
    second.binary();
    let midpoint = look(42744, 22830);
    assert_eq!(desk.tick(591), midpoint);
    second.quiet();
    desk.arm("OUT 1");
    assert_eq!(desk.tick(591), midpoint);
    second.expect(&output(&midpoint));
    first.quiet();
    assert_eq!(desk.tick(1091), look(53001, 41000));
    second.expect(&output(&look(53001, 41000)));
    assert_eq!(desk.editor.journal.encode_for_disk().unwrap(), journal);
    desk.editor.disconnect();
    has(&desk.link("STATUS"), "device=- mode=NONE armed=false");
    second.restored();
    desk.tick(1116);
    second.quiet();
}

fn input(values: &[u8], status: u8) -> Vec<u8> {
    let mut packet = vec![0x7e, 5];
    packet.extend(u16::try_from(values.len() + 2).unwrap().to_le_bytes());
    packet.extend([status, 0]);
    packet.extend(values);
    packet.push(0xe7);
    packet
}

fn received(desk: &mut Desk, at: u64, expected: u16) {
    let mut frame = [0; 512];
    frame[..2].copy_from_slice(&expected.to_be_bytes());
    assert_eq!(desk.tick(at), frame, "t={at}");
}

const RX: &str = "PATCH 1 1 1 DIM16;SELECT 1;SET DIM 10000;
    STORE 1 0;CLEAR;GO 1;ROUTE 1 DIM USB 4 8 511 130 HOLD 250";

#[test]
fn fragmented_input_expires_and_only_an_explicit_route_rearm_restores_it() {
    let mut wire = Pty::new();
    let mut desk = Desk::new();
    desk.setup(RX);
    desk.open("IN");
    wire.binary();
    let rev = desk.editor.revision;
    desk.denied(&format!("ARM {} {rev} OUT 1", desk.g()), "direction");
    desk.denied(&format!("ARM {} {rev} IN 4 9", desk.g()), "route");
    let mut values = [0; 512];
    values[510..].copy_from_slice(&[0x7e, 0xe7]);
    let packet = input(&values, 0);
    wire.write(&packet);
    desk.arm("IN 4 8");
    desk.denied(&format!("LAST {}", desk.g()), "armée");
    received(&mut desk, 0, 10000);
    has(
        &desk.link("STATUS"),
        "received=0 ignored=0 invalid=0 applied=0",
    );
    // Two back-to-back packets would exceed a 1 KiB private PTY queue.
    wire.write(&input(&values[..511], 0));
    received(&mut desk, 15, 10000);
    has(
        &desk.link("STATUS"),
        "received=1 ignored=1 invalid=0 applied=0",
    );
    wire.write(&input(&values, 1));
    received(&mut desk, 25, 10000);
    has(
        &desk.link("STATUS"),
        "received=1 ignored=1 invalid=1 applied=0",
    );
    for (ms, part) in [
        (50, &packet[..1]),
        (65, &packet[1..11]),
        (80, &packet[11..300]),
    ] {
        wire.write(part);
        received(&mut desk, ms, 10000);
    }
    wire.write(&packet[300..]);
    received(&mut desk, 100, 32487);
    has(
        &desk.link("STATUS"),
        "received=2 ignored=1 invalid=1 applied=1",
    );
    has(
        &desk.ok("TRACE 1 DIM"),
        "owner=VIDEO:USB:4 value=32487 returning=false",
    );
    for t in [349_u64, 350, 351, 599, 600, 601, 849, 850] {
        let dt = u32::try_from(t.saturating_sub(350)).unwrap();
        let expected = (32487 * (500 - dt) + 10000 * dt + 250) / 500;
        received(&mut desk, t, expected as u16);
        if t == 600 {
            has(&desk.ok("TRACE 1 DIM"), "returning=true value=21244");
        }
    }
    wire.write(&packet);
    received(&mut desk, 875, 10000);
    has(&desk.link("STATUS"), "ignored=2 applied=1");
    desk.ok("REARM 1 DIM USB 4");
    wire.write(&packet);
    received(&mut desk, 900, 32487);
    has(&desk.link("STATUS"), "ignored=2 applied=2");
    desk.ok("UNROUTE 1 DIM USB 4");
    received(&mut desk, 925, 10000);
    has(&desk.link("STATUS"), "armed=false fault=-");
    desk.close();
    wire.restored();
}

#[test]
fn scan_replacement_lock_and_stale_generation_never_open_or_arm_a_wrong_port() {
    let old = Pty::new();
    let mut desk = Desk::new();
    desk.setup(SHOW);
    let initial = desk.scan();
    let g = desk.scan();
    desk.denied(&format!("OPEN {initial} 1 OUT"), "modifié");
    assert_eq!(g, desk.g());
    // Same display name, different live terminal. The original descriptor
    // remains open to preclude kernel re-use of the first device number.
    let wire = Pty::new();
    desk.denied(&format!("OPEN {g} 1 OUT"), "remplacé");
    old.restored();
    wire.restored();
    has(&desk.link("STATUS"), "ports=- mode=NONE device=-");
    let g = desk.scan();
    wire.exclusive(true);
    desk.denied(&format!("OPEN {g} 1 OUT"), "port occupé");
    wire.exclusive(false);
    wire.restored();
    has(&desk.link("STATUS"), "mode=NONE armed=false");
    desk.denied(&format!("OPEN {g} 1 OUT"), "modifié");
    desk.open("OUT");
    let g = desk.g();
    let rev = desk.editor.revision;
    desk.ok("PRIORITY 1 75");
    desk.denied(&format!("ARM {g} {rev} OUT 1"), "spectacle modifié");
    assert_eq!(g, desk.g());
    desk.tick(0);
    wire.quiet();
    desk.arm("OUT 1");
    desk.denied(&format!("CLOSE {g}"), "modifié");
    let frame = look(32487, 4660);
    assert_eq!(desk.tick(25), frame);
    wire.expect(&output(&frame));
    old.quiet();
    // An adjacent history restore keeps the endpoint. A cold replacement
    // uses the same Editor branch as LOAD, without reading a user journal.
    desk.ok("UNDO");
    assert_eq!(desk.tick(50), frame);
    wire.expect(&output(&frame));
    let image = desk.editor.journal.encode_for_disk().unwrap();
    assert!(!image.contains("USBLINK") && !image.contains(plug::NAME));
    desk.editor
        .replace(Session::decode(&image).unwrap(), false)
        .unwrap();
    has(&desk.link("STATUS"), "mode=NONE device=- armed=false");
    wire.restored();
    desk.tick(75);
    wire.quiet();
    assert_eq!(desk.editor.journal.encode_for_disk().unwrap(), image);
    assert!(desk.g() > g + 1);
}

#[test]
fn dimmer_assistant_is_one_undoable_edit_on_a_fresh_idle_output_only() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    assert!(desk
        .editor
        .line("PATCHEDIT 0 1 USBDIM 0 1")
        .unwrap()
        .starts_with("ERR PATCHEDIT #1 "));
    desk.open("IN");
    let g = desk.g();
    assert!(desk
        .editor
        .line(&format!("PATCHEDIT 0 2 USBDIM {g} 1"))
        .unwrap()
        .starts_with("ERR PATCHEDIT #2 "));
    desk.close();
    desk.open("OUT");
    let live = desk.g();
    for fields in [
        format!("{g} 1"),
        format!("{live} 0"),
        format!("{live} 32769"),
        format!("{live} 01"),
        format!("{live} 1 2"),
        format!("{live} 1;GO 1:1"),
    ] {
        assert!(desk
            .editor
            .line(&format!("PATCHEDIT 0 3 USBDIM {fields}"))
            .unwrap()
            .starts_with("ERR PATCHEDIT #3 "));
    }
    assert_eq!(desk.editor.revision, 0);
    let edit = format!("PATCHEDIT 0 133 USBDIM {live} 32768");
    assert_eq!(desk.ok(&edit), "OK PATCHSET count=1 revision=1 #133");
    has(&desk.link("STATUS"), "mode=OUT armed=false sent=0");
    assert_eq!(desk.render(0, 32768), [0; 512]);
    wire.quiet();
    for line in [edit, format!("PATCHEDIT 1 133 USBDIM {live} 2")] {
        assert!(desk
            .editor
            .line(&line)
            .unwrap()
            .starts_with("ERR PATCHEDIT #133 "));
    }
    desk.arm("OUT 32768");
    assert_eq!(desk.render(25, 32768), [0; 512]);
    wire.expect(&output(&[0; 512]));
    desk.link("OFF");
    desk.ok("UNDO");
    assert!(desk.ok("STATUS").contains("patch=0 "));
    desk.ok("REDO");
    assert_eq!(desk.render(50, 32768), [0; 512]);
    has(&desk.link("STATUS"), "mode=OUT armed=false");
    wire.quiet();
    desk.close();
    wire.restored();
}

#[test]
fn empty_universe_refuses_arm_but_keeps_the_port_open_for_a_manual_retry() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    desk.open("OUT");
    let first = desk.g();
    desk.denied(&format!("ARM {first} 0 OUT 1"), "univers sans appareil");
    has(&desk.link("STATUS"), "mode=OUT armed=false sent=0");
    wire.quiet();
    desk.ok("PATCH 1 1 1 DIM");
    has(&desk.link("STATUS"), "mode=OUT armed=false sent=0");
    assert_eq!(desk.tick(0), [0; 512]);
    wire.quiet();
    desk.denied(&format!("ARM {first} 0 OUT 1"), "modifié");
    let g = desk.g();
    let rev = desk.editor.revision;
    desk.denied(&format!("ARM {g} {rev} OUT 2"), "univers sans appareil");
    wire.quiet();
    desk.arm("OUT 1");
    assert_eq!(desk.tick(25), [0; 512]);
    wire.expect(&output(&[0; 512]));
    has(&desk.link("OFF"), "mode=OUT armed=false");
    desk.tick(50);
    wire.quiet();
    desk.close();
    wire.restored();
}

#[test]
fn rdm_discovery_is_local_exclusive_disarmed_and_does_not_stop_rendering() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    desk.ok("PATCH 1 1 1 DIM");
    desk.open("OUT");
    let g = desk.g();
    assert!(desk
        .editor
        .line("USBRDM 44 START 0 1")
        .unwrap()
        .starts_with("ERR USBRDM #44 "));
    assert!(desk
        .editor
        .line(&format!("USBRDM 45 START {g} 0"))
        .unwrap()
        .starts_with("ERR USBRDM #45 "));
    wire.quiet();
    let responder = wire.widget();
    let server = thread::spawn(move || crate::serial::widget::tests::respond_pty(responder));
    let rev = desk.editor.revision;
    let started = desk.ok(&format!("USBRDM 46 START {g} {rev}"));
    let gen = desk.g();
    assert_eq!(gen, g + 1);
    assert_eq!(
        started,
        format!("OK USBRDM #46 RUNNING job=46 generation={gen} revision={rev}")
    );
    desk.denied(&format!("ARM {gen} {rev} OUT 1"), "RDM");
    desk.denied(&format!("LAST {gen}"), "RDM");
    desk.denied(&format!("CLOSE {gen}"), "RDM");
    assert!(desk
        .editor
        .line("USBRDM 47 CANCEL 1")
        .unwrap()
        .contains("inconnue"));
    assert_eq!(desk.tick(50), [0; 512]);
    let deadline = Instant::now() + Duration::from_secs(3);
    let done = loop {
        let line = desk.ok("USBRDM 48 POLL 46");
        if line.contains(" DONE ") {
            break line;
        }
        assert!(Instant::now() < deadline);
        thread::sleep(Duration::from_millis(3));
    };
    server.join().unwrap();
    assert_eq!(done,format!("OK USBRDM #48 DONE job=46 generation={gen} revision={rev} fw=2.4 partial=0 123401020304@100@4@1@2@32487@258@4174656C696572@41756265@466163657E6A617264696E@436F757274"));
    assert_eq!(desk.g(), gen);
    has(&desk.link("STATUS"), "armed=false fault=- sent=0");
    assert_eq!(desk.editor.revision, rev);
    wire.quiet();
    let proof = format!(
        "PATCHEDIT {rev} 170 RDMINSERT 46 {gen} 123401020304 2:1:100:PIXELW!L1~4142~4D~41~42"
    );
    for stale in [
        proof.replace("PIXELW", "PIXEL"),
        proof.replace(":100:", ":101:"),
        proof.replace("123401020304", "123401020305"),
        proof.replace("46 ", "47 "),
    ] {
        assert!(desk
            .editor
            .line(&stale)
            .unwrap()
            .starts_with("ERR PATCHEDIT #170 "));
    }
    assert!(desk.ok(&proof).starts_with("OK PATCHSET count=1 "));
    assert!(desk
        .editor
        .line(&proof)
        .unwrap()
        .starts_with("ERR PATCHEDIT #170 "));
    let rev = desk.editor.revision;
    desk.arm("OUT 1");
    assert!(desk
        .editor
        .line(&format!("USBRDM 49 START {} {rev}", desk.g()))
        .unwrap()
        .contains("désarmée"));
    let frame = desk.tick(150);
    wire.expect(&output(&frame));
    desk.link("OFF");
    desk.close();
    wire.restored();
}

#[test]
fn rdm_cancellation_fences_late_results_and_releases_the_port() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    desk.open("IN");
    let start = |d: &mut Desk| {
        d.editor
            .line(&format!("USBRDM 64 START {} 0", d.g()))
            .unwrap()
    };
    assert!(start(&mut desk).starts_with("ERR USBRDM #64 "));
    desk.close();
    desk.open("OUT");
    for cancel in [
        "USBRDM 66 CANCEL 64",
        "USB OFF",
        "USBLINK 70 OFF",
        "STOP ALL",
    ] {
        let rev = desk.editor.revision;
        let line = desk.ok(&format!("USBRDM 64 START {} {rev}", desk.g()));
        assert!(line.contains("RUNNING"));
        let z = desk.g();
        assert!(desk
            .editor
            .line(&format!("USBRDM 65 START {z} {rev}"))
            .unwrap()
            .contains("en cours"));
        desk.ok(cancel);
        assert!(desk
            .editor
            .line("USBRDM 67 POLL 64")
            .unwrap()
            .starts_with("ERR USBRDM #67 "));
        let deadline = Instant::now() + Duration::from_secs(1);
        while desk.editor.usb.ensure_idle().is_err() {
            assert!(Instant::now() < deadline);
            thread::yield_now();
        }
        has(&desk.link("STATUS"), "armed=false fault=-");
    }
    desk.close();
    wire.restored();
}

#[test]
fn output_transports_every_slot_and_every_byte_value_before_a_legacy_off() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    let devices = (1..=256)
        .map(|id| format!("{id}:1:{}:DIM16", 2 * id - 1))
        .collect::<Vec<_>>()
        .join(" ");
    desk.ok(&format!("PATCHSET {devices}"));
    desk.setup("SELECT 1 THRU 128;SET DIM 1 THRU 65279;SELECT 129 THRU 256;SET DIM 1 THRU 65279");
    desk.open("OUT");
    desk.arm("OUT 1");
    let all = std::array::from_fn(|i| i as u8);
    assert_eq!(desk.tick(0), all);
    wire.expect(&output(&all));
    desk.last(1, 1, &all);
    let g = desk.g();
    has(&desk.ok("USB OFF"), "mode=OUT armed=false");
    assert_eq!(desk.g(), g + 1);
    desk.denied(
        &format!("ARM {g} {} OUT 1", desk.editor.revision),
        "modifié",
    );
    desk.tick(25);
    wire.quiet();
    desk.close();
    wire.restored();
}

#[test]
fn unplug_drops_a_partial_input_and_requires_fresh_selection_and_arming() {
    let mut old = Pty::new();
    let mut desk = Desk::new();
    desk.setup(RX);
    desk.open("IN");
    desk.arm("IN 4 8");
    let before = desk.g();
    let mut values = [0; 512];
    values[510..].copy_from_slice(&[0xfe, 0xdc]);
    let packet = input(&values, 0);
    old.write(&packet[..300]);
    received(&mut desk, 0, 10000);
    drop(old);
    received(&mut desk, 25, 10000);
    has(
        &desk.link("STATUS"),
        "fault=READ mode=IN armed=false invalid=1 received=0 applied=0",
    );
    desk.denied(
        &format!("ARM {before} {} IN 4 8", desk.editor.revision),
        "hors service",
    );
    desk.close();
    has(&desk.link("SCAN"), "mode=NONE ports=- device=-");
    let empty = desk.g();
    let mut fresh = Pty::new();
    desk.denied(&format!("OPEN {empty} 1 IN"), "absent");
    desk.open("IN");
    desk.denied(
        &format!("ARM {before} {} IN 4 8", desk.editor.revision),
        "modifié",
    );
    has(
        &desk.link("STATUS"),
        "fault=- armed=false applied=0 invalid=0",
    );
    fresh.write(&packet);
    received(&mut desk, 50, 10000);
    desk.arm("IN 4 8");
    fresh.write(&packet[300..]);
    received(&mut desk, 75, 10000);
    has(&desk.link("STATUS"), "received=0 applied=0");
    values[510..].copy_from_slice(&[0x12, 0x34]);
    fresh.write(&input(&values, 0));
    received(&mut desk, 100, 0x1234);
    has(&desk.link("STATUS"), "applied=1 received=1");
    desk.editor.disconnect();
    fresh.restored();
}

#[test]
fn saturated_output_retires_the_old_queue_and_unpatching_cuts_the_new_endpoint() {
    let blocked = Pty::new();
    let mut desk = Desk::new();
    desk.setup(SHOW);
    desk.open("OUT");
    desk.arm("OUT 1");
    // Deliberately withhold reads. No assumption about the OS queue size
    // or scheduler. Stop once this endpoint reports its own stall.
    let mut last = 0;
    for i in 1..=256 {
        last = i * 25;
        assert_eq!(desk.tick(last), look(32487, 4660));
        let report = desk.link("STATUS");
        if report.contains("fault=STALL") {
            break;
        }
        has(&report, "fault=- armed=true");
    }
    let report = desk.link("STATUS");
    has(&report, "fault=STALL armed=false");
    desk.denied(&format!("LAST {}", desk.g()), "hors service");
    assert!(!report.split_ascii_whitespace().any(|s| s == "blocked=0"));
    desk.denied(
        &format!("ARM {} {} OUT 1", desk.g(), desk.editor.revision),
        "hors service",
    );
    desk.ok("GO 1:2");
    desk.close();
    blocked.restored();
    let fresh = Pty::new();
    desk.open("OUT");
    let end = look(53001, 41000);
    assert_eq!(desk.tick(last + 1000), end);
    fresh.quiet();
    desk.arm("OUT 1");
    assert_eq!(desk.tick(last + 1025), end);
    fresh.expect(&output(&end));
    desk.ok("REPATCH 1 3 1");
    assert_eq!(desk.render(last + 1050, 3), end);
    fresh.quiet();
    desk.denied(&format!("LAST {}", desk.g()), "armée");
    has(&desk.link("STATUS"), "mode=OUT armed=false fault=-");
    desk.arm("OUT 3");
    desk.denied(
        &format!("LAST {}", desk.g()),
        "aucune trame USB Pro disponible",
    );
    assert_eq!(desk.render(last + 1075, 3), end);
    fresh.expect(&output(&end));
    desk.last(3, 2, &end);
    desk.close();
    fresh.restored();
}
