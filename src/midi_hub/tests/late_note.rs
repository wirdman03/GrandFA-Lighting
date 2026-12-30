use super::*;

#[test]
fn late_release_cannot_follow_a_logical_port_or_a_reused_key() {
    let (mut c, _listener, ports, _) = fixture();
    command(&mut c, "MIDI OUTPUT 7 41");
    let down = "MIDI NOTE 7 1 41 913C58";
    let stale = "MIDI NOTE 7 1 41 813C00";
    let receipt = command(&mut c, down);
    assert_eq!(receipt, "MIDI NOTE 7 generation=1 press=41 data=913C58");
    assert_eq!(ports.pop("A"), Some(vec![0x91, 60, 88]));
    // The old ON receipt becomes available only after withdrawal and a
    // new press on a different output. The client releases the old press.
    command(&mut c, "MIDI OFF OUT 7 1");
    assert_eq!(ports.pop("A"), Some(vec![0x81, 60, 0]));
    command(&mut c, "MIDI OUTPUT 7 42");
    command(&mut c, "MIDI NOTE 7 2 41 913C59");
    assert_eq!(ports.pop("B"), Some(vec![0x91, 60, 89]));
    for old in [down, stale, "MIDI OFF OUT 7 1", "MIDI SEND 7 813C00"] {
        assert!(c.command(old).is_err(), "{old}");
    }
    assert_eq!(ports.pop("B"), None);
    let release = "MIDI NOTE 7 2 41 813C00";
    command(&mut c, release);
    command(&mut c, "MIDI NOTE 7 2 42 913C5A");
    assert!(c.command(release).is_err());
    assert!(c.command("MIDI NOTE 7 2 41 913C00").is_err());
    assert_eq!(ports.pop("B"), Some(vec![0x81, 60, 0]));
    assert_eq!(ports.pop("B"), Some(vec![0x91, 60, 90]));
    assert_eq!(ports.pop("B"), None);
    command(&mut c, "MIDI NOTE 7 2 42 913C00");
    assert_eq!(ports.pop("B"), Some(vec![0x91, 60, 0]));
    assert_eq!(
        row(&command(&mut c, "MIDI STATUS 77"), "outputs="),
        ["7", "42", "2", "ON", "4", "12", "0", "0", "-"]
    );
    command(&mut c, "MIDI OFF");
    assert_eq!(ports.pop("B"), None);
}

#[test]
fn manual_notes_can_be_released_in_any_order_and_old_cue_grants_are_inert() {
    let (mut c, _listener, ports, _) = fixture();
    command(&mut c, "MIDI OUTPUT 7 41");
    let old = c.lease(7, 1).unwrap();
    let press = "MIDI NOTE 7 1 5 9F7F40";
    assert!(c.command(press).is_err());
    c.revoke_cues(Some((7, 1)));
    command(&mut c, press);
    command(&mut c, "MIDI NOTE 7 1 6 907F45");
    command(&mut c, "MIDI SEND 7 907E36");
    assert!(c.command("MIDI NOTE 7 1 7 907E7F").is_err());
    assert!(c.lease(7, 1).is_err());
    assert!(c.clock_command("MCLOCK START 7 1 90000").is_err());
    assert!(!old.valid());
    old.revoke();
    command(&mut c, "MIDI NOTE 7 1 5 8F7F01");
    assert!(c.lease(7, 1).is_err());
    command(&mut c, "MIDI NOTE 7 1 6 907F00");
    command(&mut c, "MIDI SEND 7 807E00");
    let new = c.lease(7, 1).unwrap();
    old.revoke();
    assert!(new.valid());
    assert!(c.command("MIDI NOTE 7 1 5 8F7F01").is_err());
    for expected in [
        [0x9F, 127, 64],
        [0x90, 127, 69],
        [0x90, 126, 54],
        [0x8F, 127, 1],
        [0x90, 127, 0],
        [0x80, 126, 0],
    ] {
        assert_eq!(ports.pop("A"), Some(expected.to_vec()));
    }
    assert_eq!(ports.pop("A"), None);
}

#[test]
fn bad_guards_trailing_tokens_and_counter_exhaustion_never_admit_another_note() {
    let (mut c, _listener, ports, _) = fixture();
    command(&mut c, "MIDI OUTPUT 7 41");
    for fields in [
        "7 1 0 903C40",
        "7 01 1 903C40",
        "07 1 1 903C40",
        "7 1 01 903C40",
        "7 1 1 903C40 AGAIN",
        "7 1 1 B0017F",
        "7 1 1 F8",
        "7 1 1 803C00",
        "7 1 1 903C80",
        "7 1 1 90",
        "7 1 18446744073709551616 903C40",
    ] {
        assert!(
            c.command(&format!("MIDI NOTE {fields}")).is_err(),
            "{fields}"
        );
    }
    assert_eq!(ports.pop("A"), None);
    let n = u64::MAX;
    command(&mut c, &format!("MIDI NOTE 7 1 {n} 903C40"));
    for bytes in ["913C00", "803D00", "903C40"] {
        assert!(c.command(&format!("MIDI NOTE 7 1 {n} {bytes}")).is_err());
    }
    command(&mut c, &format!("MIDI NOTE 7 1 {n} 803C40"));
    assert!(c.command(&format!("MIDI NOTE 7 1 {n} 903C40")).is_err());
    assert!(c.command("MIDI NOTE 7 1 1 903C40").is_err());
    assert_eq!(ports.pop("A"), Some(vec![0x90, 60, 64]));
    assert_eq!(ports.pop("A"), Some(vec![0x80, 60, 64]));
    assert_eq!(ports.pop("A"), None);
}
