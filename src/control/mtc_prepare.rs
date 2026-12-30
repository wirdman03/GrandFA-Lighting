//! Only a passive render read. No MIDI worker is started.
use super::*;
use std::time::{Duration, Instant};

#[test]
fn the_second_read_neither_waits_on_a_full_queue_nor_sends_after_expiry() {
    let (send, rx) = mpsc::sync_channel(1);
    let (midi, _listener) = crate::midi_hub::start();
    let (bridge, _outlet) = crate::bridge::start();
    let (network, _ports) = crate::net_dmx::start();
    let (sockets, _channels) = crate::telemetry::start();
    let e = Editor::new(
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
    let before = || Instant::now() + Duration::from_micros(lanterne::mtc_out::WATCHDOG_US);
    assert!(e.refresh_mtc_position(Instant::now()).is_err());
    assert!(matches!(rx.try_recv(), Err(mpsc::TryRecvError::Empty)));

    let (receipt, _drop) = mpsc::sync_channel(1);
    e.sender.try_send((Request::Quit, receipt)).unwrap();
    assert_eq!(
        e.refresh_mtc_position(before()).unwrap_err(),
        "relecture de frise indisponible"
    );
    assert!(matches!(rx.try_recv(), Ok((Request::Quit, _))));

    // A scripted renderer confirms a fixed timeline reading on the first
    // query. Then simulate a missing sample and a missing acknowledgement.
    let service = std::thread::spawn(move || {
        let mut live = Live::default();
        for attempt in 0..3 {
            let (read, reply) = rx.recv().unwrap();
            assert!(matches!(read, Request::MtcPosition(_)));
            if attempt == 0 {
                let answer = live.apply(read, 6);
                reply.try_send((answer, None)).unwrap();
            } else if attempt == 1 {
                reply.try_send((Ok(String::new()), None)).unwrap();
            }
        }
    });
    e.refresh_mtc_position(before()).unwrap();
    assert_eq!(
        e.refresh_mtc_position(before()).unwrap_err(),
        "position de frise absente"
    );
    assert_eq!(
        e.refresh_mtc_position(before()).unwrap_err(),
        "réponse de frise absente"
    );
    service.join().unwrap();
    assert!(!e.midi.sending_mtc());
    assert_eq!((e.revision, e.transport), (0, 0));
}
