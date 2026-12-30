//! Test the real editor, render requests and MTC worker without a native port.
use super::*;
use std::{
    thread,
    time::{Duration, Instant},
};

pub(super) fn exercise(check: impl FnMut(&mut Editor, &mpsc::Receiver<Vec<u8>>)) {
    exercise_observed(check, |_, _| {});
}

pub(super) fn exercise_observed(
    mut check: impl FnMut(&mut Editor, &mpsc::Receiver<Vec<u8>>),
    observe: impl Fn(&Live, u64) + Send + 'static,
) {
    let (send, requests): (Channel, _) = mpsc::sync_channel(8);
    let clock = crate::cadence::Pacer::new();
    let (bridge, _outlet) = crate::bridge::start();
    let (mut midi, listener) = crate::midi_hub::start();
    let (_, wire) = midi.memory_output(7).unwrap();
    let (network, _ports) = crate::net_dmx::start();
    let (sockets, _channels) = crate::telemetry::start();
    let mut e = Editor::new(
        send,
        clock.wake(),
        Default::default(),
        Default::default(),
        Ports {
            bridge,
            midi,
            network,
            sockets,
        },
    );
    let epoch = Instant::now();
    listener.mtc_epoch(epoch);
    let handle = thread::spawn(move || {
        let mut live = Live::default();
        loop {
            match requests.recv_timeout(Duration::from_millis(10)) {
                Ok((req, respond)) => {
                    let end = matches!(req, Request::Quit);
                    let now = epoch.elapsed().as_millis() as u64;
                    let result = live.apply(req, now);
                    observe(&live, now);
                    respond.send((result, None)).unwrap();
                    if end {
                        break;
                    }
                }
                Err(mpsc::RecvTimeoutError::Disconnected) => break,
                Err(mpsc::RecvTimeoutError::Timeout) => (),
            }
            listener.observe_mtc(&live.engine, epoch.elapsed().as_millis() as u64);
        }
    });
    check(&mut e, &wire);
    assert!(e.line("QUIT").is_none());
    drop(e);
    handle.join().unwrap();
}
