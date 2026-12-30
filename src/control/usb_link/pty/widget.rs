//! A private PTY is the only candidate. Nothing addresses the host bus.
use super::*;
use std::io::Write;

const GET: &[u8] = &[0x7e, 3, 2, 0, 0, 0, 0xe7];
const ANSWER: &[u8] = &[0x7e, 3, 5, 0, 44, 1, 9, 1, 40, 0xe7];

fn start(desk: &mut Desk, wire: &Pty, job: u64) -> u64 {
    let (g, r) = (desk.g(), desk.editor.revision);
    let started = desk.ok(&format!("USBRDM {job} WIDGET {g} {r}"));
    let next = g + 1;
    assert_eq!(
        started,
        format!("OK USBRDM #{job} RUNNING job={job} generation={next} revision={r}")
    );
    assert_eq!((desk.g(), desk.editor.revision), (next, r));
    wire.expect(GET);
    next
}

fn finish(desk: &mut Desk, job: u64) -> String {
    let deadline = Instant::now() + Duration::from_secs(2);
    loop {
        let line = desk.editor.line(&format!("USBRDM 77 POLL {job}")).unwrap();
        if !line.starts_with("OK USBRDM #77 RUNNING ") {
            return line;
        }
        assert!(Instant::now() < deadline);
        thread::sleep(Duration::from_millis(2));
    }
}

#[test]
fn widget_only_reads_parameters_without_authorizing_patch_or_arming() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    desk.ok("PATCH 1 1 1 DIM");
    desk.open("OUT");
    let rev = desk.editor.revision;
    for (job, reply, expected) in [
        (53, ANSWER, "firmware=1.44 break=9 mab=1 rate=40"),
        (
            54,
            &[0x7e, 3, 5, 0, 4, 2, 127, 127, 0, 0xe7][..],
            "firmware=2.4 break=127 mab=127 rate=0",
        ),
    ] {
        let g = start(&mut desk, &wire, job);
        desk.denied(&format!("ARM {g} {rev} OUT 1"), "en cours");
        assert!(desk
            .editor
            .line(&format!("USBRDM 56 START {g} {rev}"))
            .unwrap()
            .contains("en cours"));
        assert_eq!(desk.tick(job), [0; 512]);
        wire.quiet();
        let mut answer = wire.widget();
        answer.write_all(&reply[..3]).unwrap();
        answer.write_all(&reply[3..]).unwrap();
        let done =
            format!("OK USBRDM #77 WIDGET job={job} generation={g} revision={rev} {expected}");
        assert_eq!(finish(&mut desk, job), done);
        assert_eq!(finish(&mut desk, job), done);
        let proof = format!(
            "PATCHEDIT {rev} 170 RDMINSERT {job} {g} 123401020304 2:1:100:PIXELW!L1~4142~4D~41~42"
        );
        assert!(desk
            .editor
            .line(&proof)
            .unwrap()
            .starts_with("ERR PATCHEDIT #170 "));
        assert_eq!((desk.g(), desk.editor.revision), (g, rev));
        has(&desk.link("STATUS"), "mode=OUT armed=false fault=- sent=0");
        wire.quiet();
        wire.binary();
    }
    desk.arm("OUT 1");
    assert!(finish(&mut desk, 54).starts_with("ERR USBRDM #77 "));
    assert!(desk
        .editor
        .line(&format!("USBRDM 55 WIDGET {} {rev}", desk.g()))
        .unwrap()
        .contains("désarmée"));
    wire.quiet();
    wire.expect(&output(&desk.tick(100)));
    desk.link("OFF");
    // A check after a live submission must not resend that image, send black,
    // or change the renderer counters. The adapter may retain its last image.
    start(&mut desk, &wire, 58);
    wire.widget().write_all(ANSWER).unwrap();
    assert!(finish(&mut desk, 58).contains(" WIDGET job=58 "));
    has(&desk.link("STATUS"), "mode=OUT armed=false fault=- sent=1");
    desk.tick(125);
    wire.quiet();
    desk.close();
    wire.restored();
}

#[test]
fn widget_replaces_a_real_discovery_claim_even_when_the_ticket_is_reused() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    desk.ok("PATCH 1 1 1 DIM");
    desk.open("OUT");
    let rev = desk.editor.revision;
    let responder = wire.widget();
    let server = thread::spawn(move || crate::serial::widget::tests::respond_pty(responder));
    desk.ok(&format!("USBRDM 46 START {} {rev}", desk.g()));
    let old = desk.g();
    assert!(finish(&mut desk, 46).contains(" 123401020304@100@4@"));
    server.join().unwrap();
    let proof = |g| format!("46 {g} 123401020304 2:1:100:PIXELW!L1~4142~4D~41~42");
    assert!(desk.editor.rdm_insertion(&proof(old)).is_ok());
    let current = start(&mut desk, &wire, 46);
    wire.widget().write_all(ANSWER).unwrap();
    assert!(finish(&mut desk, 46).contains(" WIDGET job=46 "));
    for g in [old, current] {
        let patch = format!("PATCHEDIT {rev} 170 RDMINSERT {}", proof(g));
        assert!(desk
            .editor
            .line(&patch)
            .unwrap()
            .starts_with("ERR PATCHEDIT #170 "));
    }
    assert_eq!(desk.editor.revision, rev);
    wire.quiet();
    desk.close();
    wire.restored();
}

#[test]
fn widget_refuses_stale_or_wrong_port_and_does_not_trust_late_answers() {
    let wire = Pty::new();
    let mut desk = Desk::new();
    let denied = |desk: &mut Desk, args: &str| {
        let g = desk.g();
        let response = desk
            .editor
            .line(&format!("USBRDM 51 WIDGET {args}"))
            .unwrap();
        assert!(response.starts_with("ERR USBRDM #51 "), "{response}");
        assert_eq!(desk.g(), g);
    };
    denied(&mut desk, "0 0");
    desk.link("LAB 0");
    let g = desk.g();
    denied(&mut desk, &format!("{g} 0"));
    desk.close();
    desk.open("IN");
    let g = desk.g();
    denied(&mut desk, &format!("{g} 0"));
    desk.close();
    desk.open("OUT");
    let g = desk.g();
    for args in [
        "0 0".to_string(),
        format!("0{g} 0"),
        format!("{g} 1"),
        format!("{g} 00"),
        format!("{g} 0 extra"),
    ] {
        denied(&mut desk, &args);
    }
    wire.quiet();
    for (n, cancel) in [
        "USBRDM 52 CANCEL 51",
        "USBLINK 52 OFF",
        "STOP ALL",
        "PATCH 1 1 1 DIM",
    ]
    .iter()
    .enumerate()
    {
        start(&mut desk, &wire, 51);
        desk.ok(cancel);
        assert!(finish(&mut desk, 51).starts_with("ERR USBRDM #77 "));
        let deadline = Instant::now() + Duration::from_secs(1);
        while desk.editor.usb.ensure_idle().is_err() {
            assert!(Instant::now() < deadline, "case {n}");
            thread::sleep(Duration::from_millis(1));
        }
        // A complete but late reply must be drained before the next query.
        wire.widget().write_all(ANSWER).unwrap();
        has(&desk.link("STATUS"), "mode=OUT armed=false sent=0 fault=-");
        wire.quiet();
    }
    start(&mut desk, &wire, 59);
    wire.widget()
        .write_all(&[0x7e, 10, 4, 0, 1, 2, 3, 4, 0xe7])
        .unwrap();
    assert!(finish(&mut desk, 59).starts_with("ERR USBRDM #77 "));
    wire.quiet();
    start(&mut desk, &wire, 60);
    wire.widget().write_all(ANSWER).unwrap();
    assert!(finish(&mut desk, 60).contains(" WIDGET job=60 "));
    desk.close();
    assert!(finish(&mut desk, 60).starts_with("ERR USBRDM #77 "));
    wire.quiet();
    wire.restored();
}
