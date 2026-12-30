//! One named PAR at 1.010. Only the editor thread's private PTY can be
//! selected. Compare all slots in the renderer and the actual label-6 packet.
use super::{has, hex, output, Desk, Pty, Session};

const PAR: &str = "18x12W RGBW Par";
const NAME: &str = "Face à jardin";
const FOUR: &str = "R=1,G=2,B=3,W=4";
const EIGHT: &str = "DIM=1,R=2,G=3,B=4,W=5,STROBE=6,AUX1=7,SPEED=8";

fn insert(desk: &mut Desk, slots: usize, profile: &str) {
    // These exact modes and library labels are available from Fixture Add.
    let mode = format!("{slots}-channel");
    let key = format!("('Shehds', '{PAR}', '{mode}', '{profile}',");
    assert!(include_str!("../../../../ui/fixture_ofl.py").contains(&key));
    let metadata = [NAME, "Shehds", PAR, &mode].map(hex).join("~");
    let item = format!("1:1:10:{profile}!L1~{metadata}");
    assert_eq!(
        desk.ok(&format!("PATCHEDIT 0 33 INSERT {item}")),
        "OK PATCHSET count=1 revision=1 #33"
    );
    assert_eq!(
        desk.ok("SCENEGET 34 0"),
        format!("OK SCENEGET #34 next=0 {item}!- revision=1")
    );
    assert_eq!(
        desk.ok("PATCHVIEW 1 35 REV"),
        format!("OK PATCHVIEW 1 #35 1@10@{profile}@{} revision=1", hex(NAME))
    );
    has(
        &desk.ok("PERSONALITY 1"),
        &format!(
            "universe=1 start=10 span={slots} virtual_dim={} profile={profile}",
            slots == 4
        ),
    );
}

// Addresses are one-based on the fixture display. Create the expected body
// directly from the observed DMX codes, not from the renderer's sample.
fn slots(ch10: u8, ch11: u8) -> [u8; 512] {
    let mut all = [0; 512];
    all[9] = ch10;
    all[10] = ch11;
    all
}

fn check(desk: &mut Desk, port: &Pty, at: u64, ch10: u8, ch11: u8) {
    let expected = slots(ch10, ch11);
    assert_eq!(desk.tick(at), expected, "render at t={at}");
    port.expect(&output(&expected));
    let status = desk.link("STATUS");
    has(&status, "mode=OUT armed=true universe=1 fault=-");
    let sent = status
        .split_ascii_whitespace()
        .find_map(|field| field.strip_prefix("sent="))
        .unwrap()
        .parse()
        .unwrap();
    desk.last(1, sent, &expected);
}

#[test]
fn eight_channel_open_before_insert_blind_and_direct() {
    let port = Pty::new();
    let mut desk = Desk::new();
    desk.open("OUT");
    insert(&mut desk, 8, EIGHT);
    has(&desk.link("STATUS"), "mode=OUT armed=false sent=0");
    assert_eq!(desk.tick(0), [0; 512]);
    port.quiet();
    desk.arm("OUT 1");
    check(&mut desk, &port, 25, 0, 0);

    // 6 168 = 24 * 257. The two distinct controls reach adjacent slots.
    desk.setup("SELECT 1;SET DIM 6168;SET R 6168");
    check(&mut desk, &port, 50, 24, 24);
    desk.setup("BLIND ON;SELECT 1;SET DIM 6554;SET R 65535");
    has(
        &desk.ok("PROGRAMMER 0 36"),
        "blind=1 selection=1 ids=1 1@DIM@6554@-@- 1@R@65535@-@-",
    );
    check(&mut desk, &port, 75, 24, 24);
    desk.ok("BLIND OFF");
    check(&mut desk, &port, 100, 24, 24);

    // 6 554 is 10% rounded to 16 bits, or 26 on a single coarse channel.
    desk.setup("SELECT 1;SET DIM 6554;SET R 65535");
    check(&mut desk, &port, 125, 26, 255);
    desk.ok("SET DIM 0");
    check(&mut desk, &port, 150, 0, 255);
    desk.ok("CLEAR");
    check(&mut desk, &port, 175, 0, 0);
    has(&desk.link("OFF"), "mode=OUT armed=false sent=7");
    assert_eq!(desk.tick(200), [0; 512]);
    port.quiet();
    desk.close();
    port.restored();
}

#[test]
fn four_channel_red_green_and_virtual_intensity() {
    let port = Pty::new();
    let mut desk = Desk::new();
    insert(&mut desk, 4, FOUR);
    desk.setup("SELECT 1;SET R 6168;SET G 6168");
    desk.open("OUT");
    assert_eq!(desk.tick(0), slots(24, 24));
    port.quiet();
    desk.arm("OUT 1");
    check(&mut desk, &port, 25, 24, 24);
    // Same DIM/R controls as the 8-channel trial. There is no physical
    // dimmer. Red is scaled once in the engine and green is now zero.
    desk.setup("SET G 0;SET DIM 6168");
    check(&mut desk, &port, 50, 2, 0);
    desk.setup("SET R 65535;SET DIM 6554");
    check(&mut desk, &port, 75, 26, 0);
    desk.ok("SET DIM 0");
    check(&mut desk, &port, 100, 0, 0);
    desk.ok("CLEAR");
    check(&mut desk, &port, 125, 0, 0);
    has(&desk.link("OFF"), "mode=OUT armed=false sent=5");
    port.quiet();
    desk.close();
    port.restored();
}

#[test]
fn four_seconds_at_a010_count_49_black_then_160_lit_frames() {
    // Synthetic timing witness, not a reconstruction of the physical trial.
    // The 209 submissions include the black prelude. The explicit return to
    // black is a separate packet at t=5225 ms, exactly 4 s after t=1225 ms.
    const STEP: u64 = 25;
    const FIRST: u64 = 49;
    const END: u64 = FIRST + 160;
    let black = [0; 512];
    for (span, profile, dim, red, held) in [
        (8, EIGHT, 6168, 6168, slots(24, 24)),
        (8, EIGHT, 6554, 65535, slots(26, 255)),
        (4, FOUR, 6554, 65535, slots(26, 0)),
    ] {
        let port = Pty::new();
        let mut desk = Desk::new();
        insert(&mut desk, span, profile);
        desk.open("OUT");
        desk.arm("OUT 1");
        let generation = desk.g();
        let mut revision = desk.editor.revision;
        for i in 0..=END {
            if i == FIRST {
                desk.ok(&format!(
                    "SURFEDIT {revision} BATCH SELECT 1 ; SET R {red} ; SET DIM {dim}"
                ));
                revision += 1;
            } else if i == END {
                desk.ok("CLEAR");
                revision += 1;
            }
            let expected = if (FIRST..END).contains(&i) {
                &held
            } else {
                &black
            };
            let at = i * STEP;
            assert_eq!(&desk.tick(at), expected, "{span}ch DIM={dim} at {at} ms");
            port.expect(&output(expected));
            desk.last(1, i + 1, expected);
            assert_eq!((desk.g(), desk.editor.revision), (generation, revision));
            if [FIRST, END, END + 1].contains(&(i + 1)) {
                has(
                    &desk.link("STATUS"),
                    &format!(
                        "mode=OUT armed=true universe=1 fault=- sent={} dropped=0 blocked=0",
                        i + 1
                    ),
                );
            }
        }
        has(
            &desk.link("OFF"),
            "mode=OUT armed=false universe=0 fault=- sent=210",
        );
        assert_eq!(desk.g(), generation + 1);
        desk.denied(&format!("LAST {generation}"), "modifié");
        desk.denied(&format!("LAST {}", desk.g()), "armée");
        assert_eq!(desk.tick((END + 1) * STEP), black);
        port.quiet();
        desk.close();
        port.restored();
    }
}

#[test]
fn each_rgbw_control_has_its_own_slot_on_the_armed_output() {
    let port = Pty::new();
    for (span, profile, first, value) in [(4, FOUR, 10, 26), (8, EIGHT, 11, 255)] {
        let mut desk = Desk::new();
        desk.open("OUT");
        insert(&mut desk, span, profile);
        desk.arm("OUT 1");
        for (offset, color) in ["R", "G", "B", "W"].iter().enumerate() {
            desk.ok("CLEAR");
            let revision = desk.editor.revision;
            desk.ok(&format!(
                "SURFEDIT {revision} BATCH SELECT 1 ; SET {color} 65535 ; SET DIM 6554"
            ));
            let mut frame = [0u8; 512];
            if span == 8 {
                frame[9] = 26;
            }
            frame[first - 1 + offset] = value;
            assert_eq!(desk.tick(25 * offset as u64), frame, "{span}ch {color}");
            port.expect(&output(&frame));
        }
        desk.ok("CLEAR");
        check(&mut desk, &port, 100, 0, 0);
        has(&desk.link("OFF"), "armed=false sent=5");
        desk.close();
        port.quiet();
        port.restored();
    }
}

#[test]
fn restart_named_show_requires_manual_rearming_and_black_is_explicit() {
    let port = Pty::new();
    for (span, profile, red) in [(4, FOUR, 0), (8, EIGHT, 255)] {
        let image = {
            let mut desk = Desk::new();
            insert(&mut desk, span, profile);
            desk.setup("SELECT 1;SET R 65535;SET DIM 6554");
            desk.open("OUT");
            desk.arm("OUT 1");
            check(&mut desk, &port, 0, 26, red);
            let image = desk.editor.journal.encode_for_disk().unwrap();
            // OFF disables writing. It does not send a substitute blackout.
            has(&desk.link("OFF"), "armed=false sent=1");
            assert_eq!(desk.tick(25), slots(26, red));
            port.quiet();
            desk.close();
            image
        };
        port.restored();
        let mut fresh = Desk::new();
        fresh
            .editor
            .replace(Session::decode(&image).unwrap(), false)
            .unwrap();
        assert_eq!(fresh.editor.journal.encode_for_disk().unwrap(), image);
        has(
            &fresh.ok("PATCHVIEW 1 42 REV"),
            &format!("1@10@{profile}@{}", hex(NAME)),
        );
        has(&fresh.link("STATUS"), "mode=NONE armed=false");
        fresh.open("OUT");
        assert_eq!(fresh.tick(0), slots(26, red));
        port.quiet();
        fresh.arm("OUT 1");
        check(&mut fresh, &port, 25, 26, red);
        fresh.ok("CLEAR");
        check(&mut fresh, &port, 50, 0, 0);
        fresh.link("OFF");
        fresh.close();
        port.quiet();
        port.restored();
    }
}

#[test]
fn library_switch_and_fixture_delete_guard_each_hot_swap_including_undo() {
    // No inventory, terminal or real USB device. Exercise both the local
    // authorization and the current revision through the real LAB slot.
    let mut desk = Desk::new();
    insert(&mut desk, 8, EIGHT);
    let metadata = [NAME, "Shehds", PAR, "4-channel"].map(hex).join("~");
    let item = format!("1:1:10:{FOUR}!L1~{metadata}");
    let change = format!("PATCHEDIT 1 41 LIBMODE {item}");
    let initial = desk.editor.journal.encode();
    // Only a configuration, without ARM. The test socket factory also
    // disables all native opens.
    desk.ok("NET CONFIG 0 1 OUT ARTNET 192.0.2.1/24:42000 192.0.2.2:42001 1 1 - -");
    desk.link("LAB 0");
    desk.arm("OUT 1");
    let armed = desk.g();
    for line in [change.as_str(), "PATCHEDIT 1 42 FIXDELETE 1"] {
        let reply = desk.editor.line(line).unwrap();
        assert!(
            reply.starts_with("ERR PATCHEDIT #4") && reply.contains("USB"),
            "{reply}"
        );
        assert_eq!(desk.g(), armed);
        assert_eq!(desk.editor.journal.encode(), initial);
        assert_eq!(desk.editor.revision, 1);
    }
    has(&desk.link("STATUS"), "armed=true");
    has(&desk.ok("NET STATUS 301"), "revision=1");
    desk.link("OFF");
    let off = desk.g();
    assert_eq!(desk.ok(&change), "OK LIBMODE count=1 revision=2 #41");
    assert_eq!(desk.g(), off + 1);
    has(&desk.ok("NET STATUS 302"), "revision=2");
    assert_eq!(
        desk.ok("SCENEGET 8 0"),
        format!("OK SCENEGET #8 next=0 {item}!- revision=2")
    );
    assert_eq!(desk.tick(10), [0; 512]);
    desk.denied(&format!("ARM {off} 2 OUT 1"), "modifié");
    let late = desk.editor.line(&change).unwrap();
    assert!(
        late.starts_with("ERR PATCHEDIT #41 ") && late.contains("révision périmée"),
        "{late}"
    );
    assert_eq!(desk.editor.revision, 2);
    let converted = desk.editor.journal.encode();
    assert_eq!(desk.editor.journal.counts(), (2, 0));
    desk.arm("OUT 1");
    assert!(desk.editor.line("UNDO").unwrap().starts_with("ERR "));
    assert_eq!(desk.editor.journal.encode(), converted);
    desk.link("OFF");
    assert_eq!(desk.ok("UNDO"), "OK UNDO revision=3");
    assert_eq!(desk.editor.journal.encode(), initial);
    desk.arm("OUT 1");
    assert!(desk.editor.line("REDO").unwrap().starts_with("ERR "));
    assert_eq!(desk.editor.journal.counts(), (1, 1));
    desk.link("OFF");
    assert_eq!(desk.ok("REDO"), "OK REDO revision=4");
    has(&desk.ok("NET STATUS 303"), "revision=4");
    assert_eq!(desk.editor.journal.encode(), converted);
    let g = desk.g();
    assert_eq!(
        desk.ok("PATCHEDIT 4 43 FIXDELETE 1"),
        "OK FIXDELETE count=1 revision=5 #43"
    );
    has(&desk.ok("NET STATUS 304"), "revision=5");
    assert_eq!(desk.g(), g + 1);
    assert_eq!(
        desk.editor.journal.steps(false, 0).unwrap()[0],
        ("FIXDELETE", "1")
    );
    assert!(desk
        .editor
        .line("PERSONALITY 1")
        .unwrap()
        .starts_with("ERR "));
    assert_eq!(desk.ok("UNDO"), "OK UNDO revision=6");
    assert_eq!(desk.editor.journal.encode(), converted);
    desk.arm("OUT 1");
    assert!(desk.editor.line("REDO").unwrap().starts_with("ERR "));
    assert_eq!(desk.editor.journal.counts(), (2, 1));
    desk.link("OFF");
    desk.ok("REDO");
    assert!(desk
        .editor
        .journal
        .encode()
        .ends_with("FIXDELETE 1\nEND 3\n"));
    has(&desk.link("STATUS"), "mode=LAB armed=false");
}

#[test]
fn destructive_patch_gestures_reject_unguarded_or_noncanonical_input() {
    let mut desk = Desk::new();
    insert(&mut desk, 8, EIGHT);
    let original = desk.editor.journal.encode();
    let metadata = [NAME, "Shehds", PAR, "4-channel"].map(hex).join("~");
    let row = format!("1:1:10:{FOUR}!L1~{metadata}");
    for body in [format!("LIBMODE {row}"), "FIXDELETE 1".into()] {
        for invalid in [
            format!("PATCHEDIT 0 52 {body}"),
            format!("PATCHEDIT 01 52 {body}"),
            format!("PATCHEDIT 1 052 {body}"),
            format!("PATCHEDIT 1 0 {body}"),
            format!("PATCHEDIT 1 18446744073709551616 {body}"),
            format!("PATCHEDIT 1 52  {body}"),
            format!("PATCHEDIT 1 52 {body} "),
            format!("PATCHEDIT 1 52 {body}").to_ascii_lowercase(),
            format!("PATCHEDIT 1 52 {body}; CLEAR"),
            format!("PATCHEDIT 1 52 {body} {body}"),
        ] {
            let answer = desk.editor.line(&invalid).unwrap();
            assert!(answer.starts_with("ERR PATCHEDIT #"), "{invalid}: {answer}");
        }
        for invalid in [
            body.clone(),
            format!("MACRO 1 {body}"),
            format!("BATCH {body}"),
            format!("SURFEDIT 1 {body}"),
            format!("PATCHCHECK 75 {body}"),
        ] {
            assert!(
                desk.editor.line(&invalid).unwrap().starts_with("ERR "),
                "{invalid}"
            );
        }
        assert_eq!(desk.editor.revision, 1);
        assert_eq!(desk.editor.journal.encode(), original);
        assert_eq!(desk.g(), 0);
    }
    assert_eq!(
        desk.ok(&format!("PATCHEDIT 1 18446744073709551615 LIBMODE {row}")),
        "OK LIBMODE count=1 revision=2 #18446744073709551615"
    );
}
