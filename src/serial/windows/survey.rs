//! The COM worker lends the disarmed Pro output to the widget for one survey.
//! No second open, kernel handle transfer, DMX writer, or wait on the renderer.
use super::super::widget::{Query, Reading};
use super::{Api, Driver, Shared, SurveyHandle, DRIVER, HEALTHY, INTERRUPTED, READ, WRITE};
use std::{
    io::{self, Read, Write},
    sync::{
        atomic::{
            AtomicBool, AtomicU8,
            Ordering::{AcqRel, Acquire, Release},
        },
        mpsc, Arc,
    },
    time::{Duration, Instant},
};

type Outcome = Result<Reading, String>;
const IDLE: u8 = 0;
const ARMING: u8 = 1;
const SCANNING: u8 = 2;
const REVOKED: u8 = 3;
// The widget gets 150 ms to finish a started packet and unmute. Allow the
// bounded COM write and scheduling margin before giving up on an unwell driver.
pub(super) const STOP_LIMIT: Duration = Duration::from_millis(300);
const CANCELLED: &str = "recherche RDM annulée ou expirée";
const BUSY: &str = "recherche RDM réservée à une sortie USB Pro disponible et désarmée";

#[derive(Default)]
pub(super) struct Gate(AtomicU8);

impl Gate {
    pub(super) fn idle(&self) -> bool {
        self.0.load(Acquire) == IDLE
    }

    pub(super) fn revoke(&self) {
        let _ = self.0.compare_exchange(SCANNING, REVOKED, AcqRel, Acquire);
    }

    fn enter(&self, phase: u8) -> bool {
        self.0
            .compare_exchange(IDLE, phase, AcqRel, Acquire)
            .is_ok()
    }
}

impl Shared {
    pub(super) fn can_survey(&self) -> bool {
        !self.input
            && self.ready()
            && self.desired.load(Acquire) == 0
            && self.active.load(Acquire) == 0
    }

    // The short ARMING phase serializes publication of desired with the
    // survey's disarmed check. The renderer never waits for a mutex or for I/O.
    pub(super) fn claim_arm(&self, epoch: u64) -> bool {
        if !self.survey.enter(ARMING) {
            return false;
        }
        self.desired.store(epoch, Release);
        self.survey.0.store(IDLE, Release);
        true
    }
}

// Both ends retain the reservation. A timeout at the editor therefore cannot
// let ARM overtake a stuck write or the final UN_MUTE on the COM worker.
struct Lease {
    query: Query,
    shared: Arc<Shared>,
    cancel: Arc<AtomicBool>,
    started: Instant,
    abandoned: AtomicBool,
}

impl Drop for Lease {
    fn drop(&mut self) {
        self.shared.survey.0.store(IDLE, Release);
    }
}

impl Lease {
    fn cancelled(&self) -> bool {
        let limit = match self.query {
            Query::Rdm => Duration::from_secs(120),
            // One control exchange (250 + 80 + 500 ms), with COM scheduling margin.
            Query::Widget => Duration::from_secs(2),
        };
        if self.shared.survey.0.load(Acquire) == REVOKED
            || self.shared.stop.load(Acquire)
            || self.started.elapsed() >= limit
        {
            self.cancel.store(true, Release);
        }
        self.cancel.load(Acquire)
    }
}

pub(super) struct Request {
    lease: Arc<Lease>,
    done: mpsc::SyncSender<Outcome>,
}

pub(super) fn request(handle: &SurveyHandle, query: Query, cancel: Arc<AtomicBool>) -> Outcome {
    if cancel.load(Acquire) {
        return Err(CANCELLED.into());
    }
    if !handle.shared.survey.enter(SCANNING) {
        return Err(BUSY.into());
    }
    let lease = Arc::new(Lease {
        query,
        shared: handle.shared.clone(),
        cancel,
        started: Instant::now(),
        abandoned: AtomicBool::new(false),
    });
    if !handle.shared.can_survey() || lease.cancelled() {
        return Err(BUSY.into());
    }
    let (done, answer) = mpsc::sync_channel(1);
    handle
        .tx
        .try_send(Request {
            lease: lease.clone(),
            done,
        })
        .map_err(|_| "pilote USB indisponible pour la recherche RDM")?;
    handle.wake.unpark();
    let mut stopping = None;
    loop {
        if lease.cancelled() && stopping.get_or_insert_with(Instant::now).elapsed() >= STOP_LIMIT {
            lease.abandoned.store(true, Release);
            return Err("arrêt de la recherche RDM non confirmé".into());
        }
        match answer.recv_timeout(Duration::from_millis(5)) {
            Ok(_) if lease.cancelled() => return Err(CANCELLED.into()),
            Ok(result) => return result,
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                return Err("pilote USB arrêté pendant la recherche RDM".into())
            }
            Err(mpsc::RecvTimeoutError::Timeout) => (),
        }
    }
}

impl Request {
    pub(super) fn execute<A: Api>(self, driver: &mut Driver<A>) {
        let Self { lease, done } = self;
        let result = run(driver, &lease);
        drop(lease);
        let _ = done.try_send(result);
    }
}

fn run<A: Api>(driver: &mut Driver<A>, lease: &Lease) -> Outcome {
    let shared = &driver.shared;
    if !Arc::ptr_eq(&lease.shared, shared)
        || !shared.can_survey()
        || driver.epoch != 0
        || driver.writer.pending() != 0
        || driver.device.transferred != 0
        || driver.device.input
    {
        return Err(BUSY.into());
    }
    if lease.cancelled() {
        return Err(CANCELLED.into());
    }
    let device = &mut driver.device;
    let expected = device
        .saved
        .binary()
        .map_err(|_| "réglages USB invalides")?;
    // Discard only stale replies. A preceding unmute may still be in TX.
    if device
        .confirm(expected)
        .and_then(|_| device.api.check())
        .and_then(|_| device.api.purge(true))
        .is_err()
    {
        shared.fail(DRIVER);
        return Err("liaison ou réglages USB indisponibles pour RDM".into());
    }
    if lease.cancelled() {
        return Err(CANCELLED.into());
    }
    let mut raw = Raw {
        api: &mut device.api,
        lease,
        pending: 0,
        bus_started: false,
        fault: HEALTHY,
    };
    let result = lease.query.execute(&mut raw, &lease.cancel);
    if raw.fault != HEALTHY || raw.pending != 0 {
        shared.fail(if raw.pending == 0 {
            raw.fault
        } else {
            INTERRUPTED
        });
        return Err("transmission RDM interrompue, rouvrir le port USB".into());
    }
    if device
        .confirm(expected)
        .and_then(|_| device.api.check())
        .is_err()
    {
        shared.fail(DRIVER);
        return Err("liaison ou réglages USB modifiés pendant la recherche RDM".into());
    }
    if lease.cancelled() {
        return Err(CANCELLED.into());
    }
    result
}

// Device normally restricts reads to RX and counts writes as 518-byte DMX
// packets. Only this scoped borrow may read replies on the Pro OUT handle.
struct Raw<'a, A: Api> {
    api: &'a mut A,
    lease: &'a Lease,
    pending: usize,
    bus_started: bool,
    fault: u8,
}

impl<A: Api> Raw<'_, A> {
    fn check(&self) -> io::Result<()> {
        if self.fault == HEALTHY {
            Ok(())
        } else {
            Err(io::Error::other("port USB en défaut"))
        }
    }

    fn transfer(
        &mut self,
        kind: u8,
        size: usize,
        op: impl FnOnce(&mut A) -> io::Result<usize>,
    ) -> io::Result<usize> {
        let result = op(self.api);
        if let Err(e) = self.api.check() {
            self.fault = kind;
            return Err(e);
        }
        match result {
            Ok(n) if n <= size => Ok(n),
            Ok(_) => {
                self.fault = kind;
                Err(io::ErrorKind::InvalidData.into())
            }
            Err(e) => {
                if !matches!(
                    e.kind(),
                    io::ErrorKind::WouldBlock
                        | io::ErrorKind::TimedOut
                        | io::ErrorKind::Interrupted
                ) {
                    self.fault = kind;
                }
                Err(e)
            }
        }
    }
}

impl<A: Api> Read for Raw<'_, A> {
    fn read(&mut self, bytes: &mut [u8]) -> io::Result<usize> {
        self.check()?;
        self.lease.cancelled();
        if bytes.is_empty() {
            return Ok(0);
        }
        self.transfer(READ, bytes.len(), |api| api.read(bytes))
    }
}

impl<A: Api> Write for Raw<'_, A> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.check()?;
        if bytes.is_empty() {
            return Ok(0);
        }
        if (self.pending != 0 && bytes.len() != self.pending) || self.api.verify().is_err() {
            self.fault = DRIVER;
            return Err(io::Error::other("écriture RDM ou identité COM invalide"));
        }
        // OFF can arrive while QueryDosDeviceW is in progress. Recheck here,
        // after the kernel call, before starting another packet. Only an
        // existing prefix and the final broadcast DISC_UN_MUTE can continue.
        if self.lease.abandoned.load(Acquire)
            || (self.lease.cancelled() && self.pending == 0 && !(self.bus_started && unmute(bytes)))
        {
            return Err(io::ErrorKind::ConnectionAborted.into());
        }
        let n = self.transfer(WRITE, bytes.len(), |api| api.write(bytes))?;
        if n != 0 {
            // The widget writes a whole frame then precisely its remaining
            // suffix. An initial zero never leaves a prefix.
            if self.pending == 0 && matches!(bytes.get(1), Some(7 | 11)) {
                self.bus_started = true;
            }
            self.pending = bytes.len() - n;
        }
        Ok(n)
    }

    fn flush(&mut self) -> io::Result<()> {
        // Never call FlushFileBuffers on a synchronous COM port.
        self.check()
    }
}

// Label 7, 26-byte RDM request, broadcast address, root device, discovery
// command class, DISC_UN_MUTE, no parameters. Only the widget creates frames.
fn unmute(bytes: &[u8]) -> bool {
    bytes.len() == 31
        && bytes[..7] == [0x7e, 7, 26, 0, 0xcc, 1, 24]
        && bytes[7..13] == [0xff; 6]
        && bytes[20..28] == [1, 0, 0, 0, 0x10, 0, 3, 0]
        && bytes[30] == 0xe7
}
