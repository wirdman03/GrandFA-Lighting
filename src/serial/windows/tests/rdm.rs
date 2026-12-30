//! COM -> worker -> widget -> RDM. This module can only address the test Rig.
use super::*;
use crate::serial::widget::{Query, Reading};

impl SurveyHandle {
    fn survey(&self, cancel: Arc<AtomicBool>) -> Result<crate::serial::rdm::Report, String> {
        let Reading::Rdm(report) = self.query(Query::Rdm, cancel)? else {
            panic!("expected RDM discovery")
        };
        Ok(report)
    }
}

fn flag() -> Arc<AtomicBool> {
    Arc::new(AtomicBool::new(false))
}

fn packets(mut b: &[u8]) -> (Vec<&[u8]>, &[u8]) {
    let mut result = Vec::new();
    while b.len() >= 4 {
        assert_eq!(b[0], 0x7e);
        let len = 5 + usize::from(u16::from_le_bytes([b[2], b[3]]));
        if b.len() < len {
            break;
        }
        assert_eq!(b[len - 1], 0xe7);
        result.push(&b[..len]);
        b = &b[len..];
    }
    (result, b)
}

fn respond(rig: &mut Rig, firmware: u8) {
    let (all, rest) = packets(&rig.tx);
    if !rest.is_empty() {
        return;
    }
    let last = all.last().unwrap();
    let data = match last[1] {
        3 => vec![0x7e, 3, 5, 0, 4, firmware, 1, 2, 3, 0xe7],
        10 => vec![0x7e, 10, 4, 0, 0x12, 0x34, 0x56, 0x78, 0xe7],
        7 | 11 => vec![0x7e, 12, 0, 0, 0xe7],
        other => panic!("unexpected widget command {other}"),
    };
    // Interleave fragments with successful empty reads, like MAXDWORD,0,0.
    for chunk in data.chunks(3) {
        rig.chunks.push_back(Vec::new());
        rig.chunks.push_back(chunk.to_vec());
    }
}

fn labels(mock: &Mock) -> Vec<u8> {
    let rig = mock.lock();
    let (all, rest) = packets(&rig.tx);
    assert!(rest.is_empty());
    for packet in all.iter().filter(|frame| matches!(frame[1], 7 | 11)) {
        let uid = &packet[13..19];
        assert_eq!(uid, &[0x45, 0x4e, 0x78, 0x56, 0x34, 0x12]);
        assert_eq!(&packet[25..27], &[0, if packet[1] == 7 { 3 } else { 1 }]);
    }
    all.iter().map(|packet| packet[1]).collect()
}

#[test]
fn widget_only_borrows_disarmed_worker_and_shares_cancellation_fence() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    let handle = port.survey_handle().unwrap();
    let before = port.status();
    let request = [0x7e, 3, 2, 0, 0, 0, 0xe7];
    {
        let mut rig = mock.lock();
        rig.fragment = 2;
        rig.probe = Some(Box::new(|rig| {
            if rig.tx.len() == 7 {
                rig.chunks.push_back(vec![0x7e, 3, 5, 0, 44]);
                rig.chunks.push_back(vec![1, 10, 2, 30, 0xe7]);
            }
        }));
    }
    assert_eq!(
        handle.query(Query::Widget, flag()).unwrap(),
        Reading::Widget {
            major: 1,
            minor: 44,
            break_time: 10,
            mab: 2,
            rate: 30
        }
    );
    assert_eq!(port.status(), before);
    let cancel = flag();
    let stop = cancel.clone();
    {
        let mut rig = mock.lock();
        assert_eq!(rig.tx, request);
        rig.tx.clear();
        rig.probe = Some(Box::new(move |_| stop.store(true, Ordering::Release)));
    }
    // A cancelled prefix must be completed, without sending a final UN_MUTE.
    assert!(handle.query(Query::Widget, cancel).is_err());
    assert_eq!(mock.lock().tx, request);
    assert_eq!(port.status(), before);
    call(&mut port, &show().engine, "USB ARM OUT 1").unwrap();
    assert!(handle.query(Query::Widget, flag()).is_err());
    assert_eq!(mock.lock().tx, request);
    drop(port);
    mock.verify_restored();
}

#[test]
fn real_widget_uses_the_same_disarmed_worker_and_does_not_count_as_dmx() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    let handle = port.survey_handle().unwrap();
    {
        let mut m = mock.lock();
        m.fragment = 2;
        m.chunks.push_back(vec![0x7e, 3, 0, 0, 0xe7]);
        m.probe = Some(Box::new(|rig| respond(rig, 2)));
    }
    let before = port.status();
    let report = handle.survey(flag()).unwrap();
    assert!(report.devices.is_empty());
    assert!(!report.incomplete);
    assert_eq!(labels(&mock), [3, 10, 7, 11, 11, 11, 7]);
    assert_eq!(port.status(), before);
    {
        let mut m = mock.lock();
        assert_eq!((m.purge_tx, m.purge_rx), (0, 1));
        assert_eq!(m.calls.iter().filter(|op| **op == "set_state").count(), 1);
        assert_eq!(
            m.calls.iter().filter(|op| **op == "set_timeouts").count(),
            1
        );
        assert_eq!(m.state, original().binary().unwrap());
        assert_eq!(m.times, TIMEOUTS);
        m.fragment = usize::MAX;
        m.probe = None;
        m.tx.clear();
    }
    let mut show = show();
    let engine = &mut show.engine;
    let frames = engine.frames(0);
    assert!(call(&mut port, engine, "USB ARM OUT 1")
        .unwrap()
        .contains("armed=true"));
    port.submit(&frames, 0);
    until(|| port.status().contains("sent=1 "));
    assert_eq!(mock.lock().tx, encode(&frames[&1]));
    drop(port);
    mock.verify_restored();
    assert!(handle.survey(flag()).is_err());
}

#[test]
fn stale_handle_checks_pending_and_active_arms_input_and_pre_cancel() {
    assert!(Port::default().survey_handle().is_none());
    let input = Port::start(Mock::default(), true).unwrap();
    assert!(input.survey_handle().is_none());
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    let handle = port.survey_handle().unwrap();
    assert!(handle.survey(Arc::new(AtomicBool::new(true))).is_err());
    let show = show();
    let (entered, resume) = mock.gate();
    let (tx, rx) = mpsc::sync_channel(1);
    port.dispatch(&show.engine, "USB ARM OUT 1", move |reply| {
        tx.send(reply).unwrap()
    });
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    assert!(port.survey_handle().is_none());
    assert!(handle.survey(flag()).is_err());
    resume.send(()).unwrap();
    assert!(rx.recv_timeout(Duration::from_secs(2)).unwrap().is_ok());
    assert!(handle.survey(flag()).is_err());
    assert_eq!(mock.lock().purge_rx, 0);
    assert!(mock.lock().tx.is_empty());
    call(&mut port, &show.engine, "USB OFF").unwrap();
    // Incompatible firmware is not a COM fault. The retained handle can
    // perform a fresh review, but it does not implicitly arm the output.
    mock.lock().probe = Some(Box::new(|rig| respond(rig, 1)));
    assert!(handle.survey(flag()).unwrap_err().contains("Firmware"));
    assert_eq!(labels(&mock), [3]);
    assert!(port.survey_handle().is_some());
    assert!(port.status().contains("armed=false"));
    call(&mut port, &show.engine, "USB ARM OUT 1").unwrap();
    drop(port);
    mock.verify_restored();
}

#[test]
fn off_revokes_a_claim_before_the_first_write_and_never_queues_a_second_arm() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    let first = port.survey_handle().unwrap();
    let second = first.clone();
    let token = flag();
    let cancel = token.clone();
    let (entered, resume) = mock.gate();
    let survey = thread::spawn(move || first.survey(cancel));
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    let show = show();
    assert!(port.survey_handle().is_none());
    assert!(second.survey(flag()).is_err());
    assert!(call(&mut port, &show.engine, "USB ARM OUT 1").is_err());
    assert_eq!(port.generation, 0);
    let (tx, rx) = mpsc::sync_channel(1);
    port.dispatch(&show.engine, "USB OFF", move |reply| {
        tx.send(reply).unwrap()
    });
    until(|| token.load(Ordering::Acquire));
    assert!(call(&mut port, &show.engine, "USB ARM OUT 1").is_err());
    resume.send(()).unwrap();
    assert!(survey.join().unwrap().is_err());
    assert!(rx
        .recv_timeout(Duration::from_secs(2))
        .unwrap()
        .unwrap()
        .contains("armed=false"));
    assert!(mock.lock().tx.is_empty());
    assert_eq!(mock.lock().purge_tx, 0);
    call(&mut port, &show.engine, "USB ARM OUT 1").unwrap();
    assert_eq!(port.generation, 1);
}

#[test]
fn cancellation_mid_branch_finishes_only_that_packet_and_the_final_unmute() {
    let mock = Mock::default();
    let port = Port::start(mock.clone(), false).unwrap();
    let token = flag();
    let cancel = token.clone();
    mock.lock().fragment = 2;
    mock.lock().probe = Some(Box::new(move |rig| {
        if packets(&rig.tx).1 == [0x7e, 11] {
            cancel.store(true, Ordering::Release);
        }
        respond(rig, 2);
    }));
    assert!(port.survey_handle().unwrap().survey(token).is_err());
    assert_eq!(labels(&mock), [3, 10, 7, 11, 7]);
    assert!(port.status().contains("fault=-"));
    assert!(port.survey_handle().is_some());
}

#[test]
fn wrong_parameters_or_lost_identity_retire_the_handle_before_sending() {
    for case in 0..4 {
        let mock = Mock::default();
        let mut port = Port::start(mock.clone(), false).unwrap();
        let stale = port.survey_handle().unwrap();
        match case {
            0 => mock.lock().state.width = 7,
            1 => mock.lock().times.read_interval = 1,
            2 => mock.lock().replaced = true,
            _ => mock.lock().corrupted = true,
        }
        assert!(stale.survey(flag()).is_err());
        assert!(port.survey_handle().is_none());
        assert!(stale.survey(flag()).is_err());
        assert!(port.status().contains("fault=DRIVER"));
        assert!(call(&mut port, &show().engine, "USB ARM OUT 1").is_err());
        assert!(mock.lock().tx.is_empty());
        drop(port);
        mock.verify_restored();
    }
}

#[test]
fn prefix_of_a_torn_widget_packet_can_never_be_joined_to_a_dmx_frame() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    mock.lock().fragment = 1;
    mock.lock().probe = Some(Box::new(|rig| rig.replaced = true));
    assert!(port.survey_handle().unwrap().survey(flag()).is_err());
    assert!(port.status().contains("fault=INTERRUPTED"));
    assert!(call(&mut port, &show().engine, "USB ARM OUT 1").is_err());
    assert_eq!(mock.lock().tx, [0x7e]);
    drop(port);
    mock.verify_restored();
}

#[test]
fn stalled_kernel_call_never_delays_shutdown_indefinitely_or_reopens_the_device() {
    let mock = Mock::default();
    let port = Port::start(mock.clone(), false).unwrap();
    let handle = port.survey_handle().unwrap();
    let stale = handle.clone();
    let token = flag();
    let cancel = token.clone();
    let (entered, resume) = mock.gate();
    let survey = thread::spawn(move || handle.survey(cancel));
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    let (done, signal) = mpsc::sync_channel(1);
    let close = thread::spawn(move || {
        drop(port);
        done.send(()).unwrap()
    });
    signal.recv_timeout(Duration::from_secs(2)).unwrap();
    assert!(token.load(Ordering::Acquire));
    assert!(stale.survey(flag()).is_err());
    assert!(survey.join().unwrap().is_err());
    resume.send(()).unwrap();
    close.join().unwrap();
    until(|| mock.lock().calls.last() == Some(&"set_state"));
    mock.verify_restored();
    assert!(mock.lock().tx.is_empty());
}

#[test]
fn off_during_identity_check_does_not_allow_a_new_command() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    let handle = port.survey_handle().unwrap();
    let (entered, resume) = mock.gate();
    {
        let mut rig = mock.lock();
        rig.verify_gate = rig.gate.take();
    }
    let scan = thread::spawn(move || handle.survey(flag()));
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    port.off();
    resume.send(()).unwrap();
    assert!(scan.join().unwrap().is_err());
    assert_eq!(labels(&mock), Vec::<u8>::new());
    assert!(port.survey_handle().is_some());
}

#[test]
fn off_before_first_branch_allows_only_the_final_unmute() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    let handle = port.survey_handle().unwrap();
    let (entered, resume) = mock.gate();
    let mut gate = mock.lock().gate.take();
    mock.lock().probe = Some(Box::new(move |rig| {
        respond(rig, 2);
        if packets(&rig.tx).0.len() == 3 {
            rig.verify_gate = gate.take();
        }
    }));
    let scan = thread::spawn(move || handle.survey(flag()));
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    port.off();
    resume.send(()).unwrap();
    assert!(scan.join().unwrap().is_err());
    assert_eq!(labels(&mock), [3, 10, 7, 7]);
    assert!(port.survey_handle().is_some());
}

#[test]
fn settings_changed_before_completion_invalidate_the_report_and_arming() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    mock.lock().probe = Some(Box::new(|rig| {
        respond(rig, 2);
        if packets(&rig.tx).0.len() == 7 {
            rig.times.write_constant += 1;
        }
    }));
    let result = port.survey_handle().unwrap().survey(flag());
    assert!(result.is_err());
    assert_eq!(labels(&mock), [3, 10, 7, 11, 11, 11, 7]);
    assert!(port.status().contains("fault=DRIVER"));
    assert!(call(&mut port, &show().engine, "USB ARM OUT 1").is_err());
    drop(port);
    mock.verify_restored();
}

#[test]
fn caller_timeout_alone_does_not_release_the_worker_lease() {
    let mock = Mock::default();
    let mut port = Port::start(mock.clone(), false).unwrap();
    let handle = port.survey_handle().unwrap();
    let stale = handle.clone();
    let (entered, resume) = mock.gate();
    let scan = thread::spawn(move || handle.survey(flag()));
    entered.recv_timeout(Duration::from_secs(2)).unwrap();
    port.off();
    assert!(scan.join().unwrap().unwrap_err().contains("non confirmé"));
    let show = show();
    assert!(port.survey_handle().is_none());
    assert!(stale.survey(flag()).is_err());
    assert!(call(&mut port, &show.engine, "USB ARM OUT 1").is_err());
    resume.send(()).unwrap();
    until(|| port.survey_handle().is_some());
    assert!(mock.lock().tx.is_empty());
    assert!(call(&mut port, &show.engine, "USB ARM OUT 1").is_ok());
}
