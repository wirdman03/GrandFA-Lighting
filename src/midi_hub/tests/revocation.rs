use super::*;

#[test]
fn manual_note_releases_stay_with_the_original_opening_and_not_the_cue_plan() {
    for shutdown in ["MIDI OFF OUT 7 1", "MIDI OFF", "DROP"] {
        let (mut hub, _listener, ports, _) = fixture();
        command(&mut hub, "MIDI OUTPUT 7 41");
        let lease = hub.lease(7, 1).unwrap();
        command(&mut hub, "MIDI SEND 7 913C58");
        command(&mut hub, "MIDI SEND 7 913D58");
        command(&mut hub, "MIDI SEND 7 913D00");
        assert_eq!(ports.pop("A"), Some(vec![0x91, 60, 88]));
        assert_eq!(ports.pop("A"), Some(vec![0x91, 61, 88]));
        assert_eq!(ports.pop("A"), Some(vec![0x91, 61, 0]));
        hub.revoke_cues(Some((7, 1)));
        assert!(!lease.valid());
        assert_eq!(ports.pop("A"), None);
        let live = hub.lease(7, 1).unwrap();
        assert!(hub.command("MIDI OFF OUT 7 2").is_err());
        assert!(live.valid());
        assert_eq!(ports.pop("A"), None);
        if shutdown == "DROP" {
            drop(hub);
        } else {
            command(&mut hub, shutdown);
            command(&mut hub, "MIDI OUTPUT 7 42");
            let new = hub.lease(7, 2).unwrap();
            assert!(hub.command("MIDI OFF OUT 7 1").is_err());
            hub.revoke_cues(Some((7, 1)));
            live.revoke();
            assert!(new.valid());
            assert_eq!(ports.pop("B"), None);
            command(&mut hub, "MIDI SEND 7 B1012A");
            assert_eq!(ports.pop("B"), Some(vec![0xb1, 1, 42]));
            let status = command(&mut hub, "MIDI STATUS 22");
            assert_eq!(
                row(&status, "outputs="),
                ["7", "42", "2", "ON", "1", "3", "0", "0", "-"]
            );
            assert_eq!(ports.pop("B"), None);
        }
        assert!(!live.valid());
        assert!(live.send(Instant::now(), &[[0xc1, 12, 0]]).is_err());
        assert_eq!(ports.pop("A"), Some(vec![0x81, 60, 0]));
        assert_eq!(ports.pop("A"), None);
    }
}
