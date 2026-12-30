use super::*;
use crate::midi_driver::Router;
use lanterne::session::Session;

struct Bench {
    desk: Session,
    control: Control,
    listener: Listener,
    ports: Ports,
    router: Router,
    at: Instant,
}
impl Bench {
    fn new() -> Self {
        let (mut control, listener, ports, at) = fixture();
        command(&mut control, "MIDI INPUT 3 41 REMOTE");
        Self {
            desk: configured(),
            control,
            listener,
            ports,
            router: Router::default(),
            at,
        }
    }
    fn send(&self, bytes: &[u8]) {
        self.ports.put("A", self.at, bytes);
    }
    fn apply(&mut self, line: &str) {
        self.desk.execute(line, 0).unwrap();
    }
    fn drain(&mut self) -> Vec<u32> {
        let mut video = Vec::new();
        self.router.poll(
            &mut self.listener,
            &mut self.desk.engine,
            self.at,
            0,
            |_, _, _, cue| video.push(cue.unwrap()),
        );
        video
    }
}
const CHANGE: &str = "REMOTE BIND 1 3 NOTE 1 60 GO 1:2";
const PRESS: &[u8] = &[0x90, 60, 127];
const UP: &[u8] = &[0x80, 60, 0];

#[test]
fn pending_press_cannot_launch_a_replacement_even_with_identical_timestamps() {
    let mut b = Bench::new();
    b.send(PRESS);
    b.apply(CHANGE);
    assert_eq!(b.drain(), []);
    assert!(b.router.stats().contains("midi_refused=1"));
    assert_eq!(b.desk.engine.frames(0)[&1], [0; 512]);
    b.send(PRESS);
    assert_eq!(b.drain(), []);
    b.send(UP);
    b.send(PRESS);
    b.send(PRESS);
    assert_eq!(b.drain(), [32]);
}
#[test]
fn no_crossing_fragment_or_running_message_through_rebind() {
    for split in 1..=2 {
        let mut b = Bench::new();
        b.send(&PRESS[..split]);
        assert_eq!(b.drain(), []);
        b.apply(CHANGE);
        b.send(&[0xf8]);
        b.send(&PRESS[split..]);
        assert_eq!(b.drain(), []);
        b.send(&[60, 0, 60, 127]);
        assert_eq!(b.drain(), [32]);
    }
    let mut b = Bench::new();
    b.send(&[0x90, 60, 0, 60]);
    assert_eq!(b.drain(), []);
    b.apply(CHANGE);
    b.send(&[0xfe, 127]);
    assert_eq!(b.drain(), []);
}
#[test]
fn replay_and_release_cannot_recycle_an_old_departure() {
    for line in [
        "UNDO",
        "REDO",
        "STOP ALL",
        "RELEASE",
        "REMOTE RELEASE 3",
        "REMOTE UP 1",
    ] {
        let mut b = Bench::new();
        b.apply(CHANGE);
        if line == "REDO" {
            b.apply("UNDO");
        }
        b.send(PRESS);
        b.apply(line);
        assert_eq!(b.drain(), [], "{line}");
        b.send(UP);
        b.send(PRESS);
        assert_eq!(b.drain(), [if line == "UNDO" { 31 } else { 32 }]);
    }
}
#[test]
fn generation_change_and_unrelated_sources_are_independent() {
    let mut b = Bench::new();
    command(&mut b.control, "MIDI INPUT 4 42 REMOTE");
    b.apply("REMOTE BIND 5 4 NOTE 1 60 GO 1:1");
    b.send(PRESS);
    b.ports.put("B", b.at, PRESS);
    b.apply(CHANGE);
    assert_eq!(b.drain(), [31]);
    command(&mut b.control, "MIDI OFF IN 3 1");
    command(&mut b.control, "MIDI INPUT 3 43 REMOTE");
    assert!(b.ports.rig().inputs["A"].push(b.at, PRESS).is_err());
    b.ports.put("C", b.at, PRESS);
    assert_eq!(b.drain(), [32]);
    assert!(b.control.command("MIDI OFF IN 3 1").is_err());
    b.ports.put("C", b.at, PRESS);
    assert_eq!(b.drain(), []);
}

#[test]
fn page_and_slot_transitions_do_not_redirect_deferred_executor_go() {
    for edit in ["PAGE 2", "ASSIGN 1:1 1:2"] {
        let mut b = Bench::new();
        b.apply("ASSIGN 2:1 1:2");
        b.apply("REMOTE BIND 1 3 NOTE 1 60 EXEC 1 GO");
        b.send(PRESS);
        b.apply(edit);
        assert_eq!(b.drain(), []);
        b.send(UP);
        b.send(PRESS);
        assert_eq!(b.drain(), [32]);
    }
}

#[test]
fn discarded_cc_never_moves_or_picks_up_the_replacement_fader() {
    let mut b = Bench::new();
    b.apply("GO 1:1");
    b.send(&[0xb0, 7, 127]);
    b.apply("REMOTE BIND 4 3 CC 1 7 EXEC 1 MOVE");
    assert_eq!(b.drain(), []);
    b.send(&[0xb0, 7, 64]);
    assert_eq!(b.drain(), []);
    assert_eq!(b.desk.engine.frames(0)[&1][0], 255);
    b.send(&[0xb0, 7, 127, 7, 64]);
    assert_eq!(b.drain(), []);
    assert_eq!(b.desk.engine.frames(0)[&1][0], 129);
}

#[test]
fn unrelated_shadow_replay_is_not_a_revocation_but_actual_installation_is() {
    let mut b = Bench::new();
    let saved = b.desk.encode();
    b.send(PRESS);
    let mut preview = Session::decode(&saved).unwrap();
    assert_eq!(preview.encode(), saved);
    assert_eq!(b.drain(), [31]);
    b.send(UP);
    assert_eq!(b.drain(), []);
    b.send(PRESS);
    preview.engine.inherit_live(&mut b.desk.engine, 0);
    b.desk = preview;
    assert_eq!(b.drain(), []);
    assert_eq!(b.desk.encode(), saved);
    b.send(UP);
    b.send(PRESS);
    assert_eq!(b.drain(), [31]);
}

#[test]
fn packet_tail_left_by_the_signal_quota_keeps_its_original_stamp() {
    let mut b = Bench::new();
    let mut data = UP.repeat(MAX_SIGNALS);
    data.extend_from_slice(PRESS);
    b.send(&data);
    assert_eq!(b.drain(), []);
    b.apply(CHANGE);
    assert_eq!(b.drain(), []);
    assert!(b.router.stats().contains("midi_refused=1"));
    b.send(UP);
    b.send(PRESS);
    assert_eq!(b.drain(), [32]);
}

#[test]
fn a_duplicate_arriving_after_undo_of_an_unbind_is_not_a_new_press() {
    let mut b = Bench::new();
    b.send(PRESS);
    b.apply("REMOTE UNBIND 1");
    assert_eq!(b.drain(), []);
    b.apply("UNDO");
    b.send(PRESS);
    assert_eq!(b.drain(), []);
    b.send(UP);
    b.send(PRESS);
    assert_eq!(b.drain(), [31]);
}

#[test]
fn unmapped_flood_consumes_no_active_keys_and_no_other_port() {
    let mut b = Bench::new();
    for channel in 0..=15 {
        for key in (0u8..=127).step_by(8) {
            let mut packets = vec![0x90 + channel];
            for n in key..=key + 7 {
                packets.extend([n, 127]);
            }
            if channel == 0 && key == 56 {
                continue;
            }
            b.send(&packets);
            assert_eq!(b.drain(), []);
        }
    }
    b.send(PRESS);
    assert_eq!(b.drain(), [31]);
    b.apply("REMOTE BIND 6 3 NOTE 16 127 GO 1:2");
    b.send(&[0x9f, 127, 127]);
    assert_eq!(b.drain(), []);
    b.apply("REMOTE UP 6");
    b.send(&[0x9f, 127, 127]);
    assert_eq!(b.drain(), [32]);
    command(&mut b.control, "MIDI INPUT 4 42 REMOTE");
    b.apply("REMOTE BIND 7 4 NOTE 16 127 GO 1:1");
    b.ports.put("B", b.at, &[0x9f, 127, 127]);
    assert_eq!(b.drain(), [31]);
}
