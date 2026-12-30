//! The editor must revoke a validated OFF even when the render queue is gone.
use super::*;

#[test]
fn only_an_authorised_stop_withdraws_before_the_render_reply() {
    for cmd in ["MTCOUT OFF", "MTCOUT OFF 18446744073709551615 1"] {
        let (send, rx) = mpsc::sync_channel(1);
        drop(rx);
        let (mut midi, _listener) = crate::midi_hub::start();
        let (_, wire) = midi.memory_output(7).unwrap();
        let ticket = midi.scripted_stop_ticket();
        let (bridge, _outlet) = crate::bridge::start();
        let (network, _ports) = crate::net_dmx::start();
        let (sockets, _channels) = crate::telemetry::start();
        let mut e = Editor::new(
            send,
            crate::cadence::Pacer::new().wake(),
            Default::default(),
            Default::default(),
            Ports {
                bridge,
                midi,
                network,
                sockets,
            },
        );
        for invalid in [
            "MTCOUT OFF 0 1",
            "MTCOUT OFF 7 0",
            "MTCOUT OFF 7 2",
            "MTCOUT OFF 1",
            "MTCOUT OFF -2 1",
            "MTCOUT OFF 3 +1",
            "MTCOUT OFF 4 1 STATUS",
            "MTCOUT OFF 18446744073709551616 1",
            "MTCOUT OFF 5 18446744073709551616",
            "MTCOUT OFF 6 1\n",
            "MTCOUT OFF 7\t1",
            "MTCOUT OFF 8 １",
            "MTCOUT OFF\n",
            &format!("MTCOUT OFF {}1 1", " ".repeat(4096)),
        ] {
            assert!(e.process(invalid).is_err(), "{invalid:?}");
            assert!(ticket.valid() && e.midi.sending_mtc(), "{invalid:?}");
        }
        assert_eq!(e.process(cmd).unwrap_err(), "moteur arrêté");
        assert!(!ticket.valid() && !e.midi.sending_mtc());
        assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
        assert_eq!(e.revision, 0);
        assert_eq!(e.transport, 0);
    }
}
