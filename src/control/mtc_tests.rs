use super::test_editor::exercise;
use std::time::Duration;

fn start_line(generation: u64, revision: u64) -> String {
    format!("MTCOUT START 40 7 1 6D6F636B2D6F75742D37 25 {generation} {revision}")
}

#[test]
fn commands_that_interrupt_the_timeline_revoke_streaming_authority() {
    exercise(|e, _wire| {
        let mut generation = 0;
        let mut transport = 0;
        for interrupt in [
            "TC PAUSE",
            "TC PLAY",
            "TC SEEK 910",
            "TC STOP",
            "STOP ALL",
            "RELEASE",
        ] {
            e.process("TC PLAY").unwrap();
            transport += 1;
            assert_eq!(e.transport, transport);
            assert!(e.process(&start_line(generation, transport - 1)).is_err());
            assert!(e
                .process(&start_line(generation, transport))
                .unwrap()
                .contains("state=RUNNING"));
            generation += 1;
            for incompatible in [
                "TC SYNC 123",
                "TC RATE 90",
                "TC BPM 60",
                "MCLOCK START 7 1 120000",
                "MIDI INPUT 7 4142 MTC",
                "TC SEEK bad",
            ] {
                assert!(e.process(incompatible).is_err(), "{incompatible}");
            }
            assert!(e.midi.sending_mtc());
            assert_eq!(e.transport, transport);
            e.process(interrupt).unwrap();
            transport += 1;
            assert!(!e.midi.sending_mtc());
            assert!(e
                .process("MTCOUT STATUS 60")
                .unwrap()
                .contains(&format!("state=OFF generation={generation} ")));
            assert_eq!(e.transport, transport);
        }
        assert_eq!(e.revision, 0);
    })
}

#[test]
fn port_and_transport_must_match_the_preview_and_detaching_is_final() {
    exercise(|e, wire| {
        e.process("TC SEEK 3723160").unwrap();
        let locate = "MTCOUT LOCATE 13 7 1 6D6F636B2D6F75742D37 25 0 1 3723160";
        e.process("TC SEEK 3723160").unwrap();
        assert!(e.process(locate).is_err());
        e.process(&locate.replace(" 25 0 1 ", " 25 0 2 ")).unwrap();
        assert_eq!(
            wire.recv_timeout(Duration::from_secs(1)).unwrap(),
            vec![240, 127, 127, 1, 1, 33, 2, 3, 4, 247]
        );
        e.process("TC PLAY").unwrap();
        e.process(&start_line(1, 3)).unwrap();
        assert!(e.midi.sending_mtc());
        e.disconnect();
        assert!(!e.midi.sending_mtc());
        assert!(e.process("MIDI STATUS 1").unwrap().contains("outputs=-"));
        assert!(e
            .process("MTCOUT STATUS 2")
            .unwrap()
            .contains("state=OFF generation=2"));
        assert!(e.process(&start_line(2, 3)).is_err());
        assert!(e.process(&start_line(2, e.transport)).is_err());
    })
}
