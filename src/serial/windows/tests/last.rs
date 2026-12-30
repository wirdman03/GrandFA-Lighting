//! No Windows API here. Drive the real COM worker and its simulated device.
use super::*;
use crate::serial::{FAULT, NO_FRAME, NO_OUTPUT};

#[test]
fn only_a_checked_message_is_visible_even_when_the_next_has_started() {
    let mock = Mock::default();
    // Four short writes fill the 518 bytes. The end check is a fifth pump.
    mock.lock().fragment = 130;
    let mut driver = active_driver(mock.clone());
    let now = Instant::now() + Duration::from_secs(1);
    let shared = driver.shared.clone();
    post(&driver, now, 1, 0x7e);
    driver.output(now);
    assert_eq!(mock.lock().tx, encode(&[0x7e; 512]));
    assert_eq!(shared.last(1, 1).err(), Some(NO_FRAME));
    post(&driver, now, 1, 0xe7);
    // A second write could block inside the OS call. The first message
    // must already be available when that write starts.
    let watch = shared.clone();
    let (tx, rx) = mpsc::sync_channel(1);
    mock.lock().probe = Some(Box::new(move |_| {
        let _ = tx.try_send(watch.last(1, 1));
    }));
    driver.output(now);
    mock.lock().probe = None;
    assert_eq!(mock.lock().tx.len(), PACKET_BYTES + 390);
    let first = rx.try_recv().unwrap().unwrap();
    assert_eq!(first.sent, 1);
    assert_eq!(first.packet, mock.lock().tx[..PACKET_BYTES]);
    post(&driver, now, 1, 0x32);
    driver.output(now);
    let second = shared.last(1, 1).unwrap();
    assert_eq!(second.sent, 2);
    assert_eq!(
        second.packet,
        mock.lock().tx[PACKET_BYTES..2 * PACKET_BYTES]
    );
    assert_eq!(mock.lock().tx.len(), 2 * PACKET_BYTES + 260);
    mock.lock().unplugged = true;
    driver.output(now);
    assert_eq!(shared.last(1, 1).err(), Some(FAULT));
    assert!(driver.writer.completed().is_none());
}

#[test]
fn a_failed_end_check_must_not_publish_or_keep_the_previous_image() {
    let mock = Mock::default();
    let mut driver = active_driver(mock.clone());
    let now = Instant::now() + Duration::from_secs(1);
    post(&driver, now, 1, 7);
    driver.output(now);
    assert_eq!(driver.shared.last(1, 1).unwrap().sent, 1);
    mock.lock().fragment = 130;
    post(&driver, now, 1, 8);
    driver.output(now);
    assert_eq!(mock.lock().tx.len(), 2 * PACKET_BYTES);
    assert_eq!(driver.shared.last(1, 1).unwrap().packet, encode(&[7; 512]));
    mock.lock().corrupted = true;
    driver.output(now);
    assert_eq!(driver.shared.last(1, 1).err(), Some(FAULT));
    assert_eq!(read_count(&driver.shared.sent), 1);
    assert!(driver.writer.completed().is_none());
}

#[test]
fn a_contended_copy_retries_without_blocking_or_retransmitting() {
    let mock = Mock::default();
    let mut driver = active_driver(mock.clone());
    let shared = driver.shared.clone();
    let now = Instant::now() + Duration::from_secs(1);
    post(&driver, now, 1, 31);
    driver.output(now);
    assert_eq!(shared.last(1, 1).unwrap().sent, 1);
    let lock = shared.completed.lock().unwrap();
    assert_eq!(shared.last(1, 1).err(), Some(NO_FRAME));
    post(&driver, now, 1, 32);
    driver.output(now);
    assert_eq!(read_count(&shared.sent), 2);
    let completed = driver.writer.completed_with_time().unwrap().0;
    drop(lock);
    assert_eq!(shared.last(1, 1).err(), Some(NO_FRAME));
    driver.output(now);
    let image = shared.last(1, 1).unwrap();
    assert_eq!(image.sent, 2);
    assert_eq!(image.completed_at, completed);
    assert_eq!(image.packet, encode(&[32; 512]));
    assert_eq!(mock.lock().writes, 2);
    shared.desired.store(0, Ordering::Release);
    assert_eq!(shared.last(1, 1).err(), Some(NO_OUTPUT));
    driver.retire();
    assert!(driver.writer.completed().is_none());
}

#[test]
fn worker_observation_cannot_wait_for_driver_io_or_cross_rearming() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    let shared = port.worker.as_ref().unwrap().shared.clone();
    let session = show();
    let engine = &session.engine;
    let first = BTreeMap::from([(1, std::array::from_fn(|i| i as u8))]);
    assert_eq!(port.last().err(), Some(NO_OUTPUT));
    call(&mut port, engine, "USB ARM OUT 1").unwrap();
    assert_eq!(port.last().err(), Some(NO_FRAME));
    // The real render submission intentionally skips when the mailbox is busy.
    until(|| {
        let before = read_count(&shared.skipped);
        port.submit(&first, 0);
        read_count(&shared.skipped) == before
    });
    until(|| read_count(&shared.sent) == 1);
    let (sent, blocked) = mpsc::sync_channel(1);
    let (release, gate) = mpsc::sync_channel(1);
    mock.lock().probe = Some(Box::new(move |_| {
        sent.send(()).unwrap();
        gate.recv_timeout(Duration::from_secs(2)).unwrap();
    }));
    until(|| {
        let before = read_count(&shared.skipped);
        port.submit(&BTreeMap::from([(1, [92; 512])]), 25);
        read_count(&shared.skipped) == before
    });
    blocked.recv_timeout(Duration::from_secs(2)).unwrap();
    // I/O is deliberately stuck while LAST is read and the port revoked.
    let old = port.last().unwrap();
    assert_eq!((old.universe, old.sent), (1, 1));
    assert_eq!(old.packet, encode(&first[&1]));
    port.off();
    assert_eq!(port.last().err(), Some(NO_OUTPUT));
    release.send(()).unwrap();
    call(&mut port, engine, "USB OFF").unwrap();
    mock.lock().probe = None;
    call(&mut port, engine, "USB ARM OUT 1").unwrap();
    assert_eq!(port.last().err(), Some(NO_FRAME));
    until(|| {
        let before = read_count(&shared.skipped);
        port.submit(&BTreeMap::from([(1, [0; 512])]), 50);
        read_count(&shared.skipped) == before
    });
    until(|| read_count(&shared.sent) == 3);
    let new = port.last().unwrap();
    assert_eq!((new.universe, new.sent), (1, 3));
    assert_eq!(new.packet, encode(&[0; 512]));
    assert_eq!(mock.lock().writes, 3);
    drop(port);
    mock.verify_restored();
}
