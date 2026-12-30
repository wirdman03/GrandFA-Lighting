//! Script the transport explicitly. No clock worker, I/O or scheduled wait.
use super::*;
use std::sync::atomic::AtomicBool;

fn play() -> Sample {
    Sample {
        source: Reference::Play,
        position: 0,
        ms: 0,
    }
}

impl Control {
    pub(crate) fn scripted_stop_ticket(&self) -> MtcLease {
        assert!(self.mtc.worker.is_none());
        let (name, output) = self.target(7, 1).unwrap();
        assert_eq!(name, "mock-out-7");
        let ticket = output.mtc_lease().unwrap();
        self.mtc
            .lock()
            .begin(
                Some(Rate::F25),
                play(),
                0,
                Route {
                    port: 7,
                    generation: 1,
                    lease: Some(ticket.clone()),
                },
            )
            .unwrap();
        ticket
    }
}

#[test]
fn an_old_receipt_cannot_stop_or_sample_a_new_generation() {
    let (mut c, _listener) = crate::midi_hub::start();
    let (_, wire) = c.memory_output(7).unwrap();
    let first = c.scripted_stop_ticket();
    let receipt = c.take_mtc_stop("MTCOUT OFF 42 1").unwrap().unwrap();
    assert!(!first.valid());
    let active = c.scripted_stop_ticket();
    let mut blocked = play();
    blocked.block();
    assert!(receipt.report(&c, 9, blocked).unwrap_err().contains("#42"));
    assert!(c.take_mtc_stop("MTCOUT OFF 43 1").is_err());
    assert_eq!(c.mtc.lock().clock.mode(), Mode::Running);
    assert_eq!(c.mtc.lock().clock.generation(), 2);
    assert!(active.valid());
    assert!(first
        .quarter(Instant::now(), Duration::from_millis(5), [0xf1, 0])
        .is_err());
    assert!(active.valid());
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}

#[test]
fn a_stop_receipt_reports_only_the_write_still_in_flight() {
    let (mut c, _listener) = crate::midi_hub::start();
    let (_, wire) = c.memory_output(7).unwrap();
    let first = c.scripted_stop_ticket();
    let pending = Arc::new(AtomicBool::new(true));
    c.mtc.lock().retiring = Some(((7, 1, 1), Fence::Scripted(pending.clone())));
    let receipt = c.take_mtc_stop("MTCOUT OFF 0003 0001").unwrap().unwrap();
    assert!(!first.valid());
    assert!(receipt
        .report(&c, 2, play())
        .unwrap()
        .ends_with(" pending=7:1:1"));
    let next = c.take_mtc_stop("MTCOUT OFF").unwrap().unwrap();
    assert!(c.mtc.lock().require_idle().is_err());
    pending.store(false, Ordering::Release);
    let report = next.report(&c, 2, play()).unwrap();
    assert!(report.starts_with("MTCOUT OFF #0 state=OFF generation=1 "));
    assert!(!report.contains(" pending="));
    assert!(c.mtc.lock().require_idle().is_ok());
    assert_eq!(wire.try_recv(), Err(mpsc::TryRecvError::Empty));
}
