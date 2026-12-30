//! Fixed records for the three-segment memory trial. Only the editor and
//! observer run in the local scope. A deferred seek can instead be retired
//! by the timer, which uses the trace attached to that exact transport.
use super::{Arc, AtomicU64, Instant, MtcFence, Status};
use lanterne::midi_native::DriverIncident;
use std::{
    cell::RefCell,
    fmt,
    sync::{
        atomic::{AtomicBool, Ordering::Relaxed},
        OnceLock,
    },
};

macro_rules! edges {
    ($($(#[$attr:meta])* $name:ident => $field:literal),+ $(,)?) => {
        #[derive(Clone, Copy)]
        pub(in crate::midi_hub) enum Edge { $($(#[$attr])* $name),+ }
        const FIELDS: &[&str] = &[$($(#[$attr])* $field),+];
    };
}

edges! {
    CheckLock => "check_lock", CheckIn => "check_in", CheckOut => "check_out",
    Parse => "parse", Parsed => "parsed", Lock => "lock", Locked => "locked",
    Stop => "stop", Seek => "seek", Sought => "sought",
    Observe => "observe", Direct => "direct", Deferred => "defer", Observed => "observed",
    Lost => "lost", Revoke => "revoke", Revoked => "revoked",
    Retire => "retire", Hidden => "hidden", Fence => "fence", Fenced => "fenced",
    Retired => "retired", Stopped => "stopped", Unlock => "unlock", Unlocked => "unlocked",
    Try => "try_send", Tried => "try_done",
    #[cfg(target_os = "macos")] Gate => "gate",
    #[cfg(target_os = "macos")] Gated => "gated",
    Wake => "wake_notify", Woke => "notified", Returned => "returned", Rechecked => "rechecked",
    Verify => "verify", VerifyIn => "verify_in", Verified => "verified",
}

pub(super) struct Trace {
    epoch: Instant,
    generation: u64,
    times: [AtomicU64; FIELDS.len()],
    status: OnceLock<Status>,
    in_flight: OnceLock<Option<MtcFence>>,
    driver: OnceLock<DriverIncident>,
    at_return: OnceLock<bool>,
    pending: OnceLock<bool>,
    printed: AtomicBool,
}

// Recording a cut never takes a second mutex, formats output or allocates.
// There is a single writer per field. Only post-trial reporting formats it.
impl Trace {
    pub(super) fn new(epoch: Instant, generation: u64) -> Arc<Self> {
        Arc::new(Self {
            epoch,
            generation,
            times: std::array::from_fn(|_| AtomicU64::new(u64::MAX)),
            status: OnceLock::new(),
            in_flight: OnceLock::new(),
            driver: OnceLock::new(),
            at_return: OnceLock::new(),
            pending: OnceLock::new(),
            printed: AtomicBool::new(false),
        })
    }

    pub(super) fn mark(&self, edge: Edge) {
        self.times[edge as usize].store(self.epoch.elapsed().as_nanos() as u64, Relaxed);
    }

    pub(super) fn retire(&self, status: Status) {
        self.mark(Edge::Retire);
        let _ = self.status.set(status);
    }

    pub(super) fn fenced(&self, in_flight: Option<&MtcFence>) {
        self.mark(Edge::Fenced);
        // The fence holds no port handle, ticket authority or queue.
        let _ = self.in_flight.set(in_flight.cloned());
    }

    pub(super) fn retired(&self, incident: Option<DriverIncident>) {
        self.mark(Edge::Retired);
        if let Some(issue) = incident {
            let _ = self.driver.set(issue);
        }
    }

    pub(super) fn returned(&self) {
        self.mark(Edge::Returned);
        if let Some(Some(fence)) = self.in_flight.get() {
            let pending = fence.pending();
            self.mark(Edge::Rechecked);
            let _ = self.at_return.set(pending);
        }
    }

    pub(super) fn verified(&self, pending: bool) {
        self.mark(Edge::Verified);
        let _ = self.pending.set(pending);
    }

    pub(super) fn report(&self, extra: fmt::Arguments<'_>) {
        if !self.printed.swap(true, Relaxed) {
            eprintln!("{self}{extra}");
        }
    }

    pub(super) fn enter(self: &Arc<Self>) -> Scope {
        ACTIVE.with(|slot| *slot.borrow_mut() = Some(self.clone()));
        Scope
    }
}

// Outside every transport guard. A failure before the scheduled cut may
// have already invalidated the segment. Keep its partial record, once.
pub(super) struct OnFailure<'a>(pub(super) &'a Trace);
impl Drop for OnFailure<'_> {
    fn drop(&mut self) {
        if std::thread::panicking() {
            self.0.report(format_args!(""));
        }
    }
}

thread_local! {
    static ACTIVE: RefCell<Option<Arc<Trace>>> = const {RefCell::new(None)};
}

pub(super) struct Scope;

impl Drop for Scope {
    fn drop(&mut self) {
        ACTIVE.with(|slot| *slot.borrow_mut() = None);
    }
}

pub(in crate::midi_hub) fn mark(edge: Edge) {
    ACTIVE.with(|slot| {
        if let Some(trace) = slot.borrow().as_ref() {
            trace.mark(edge);
        }
    });
}

impl fmt::Display for Trace {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // Omit phases not reached. In particular, a seek is not an OFF
        // and no absent observation means zero elapsed time.
        write!(f, "REARM PHASE generation={}", self.generation)?;
        for (key, time) in FIELDS.iter().zip(&self.times) {
            let ns = time.load(Relaxed);
            if ns != u64::MAX {
                write!(f, " {key}_ns={ns}")?;
            }
        }
        if let Some(s) = self.status.get() {
            write!(
                f,
                " mode={} clock_generation={} sent={}",
                s.mode.name(),
                s.generation,
                s.sent
            )?;
            if let Some(fault) = s.fault {
                write!(f, " fault={}", fault.name())?;
            }
            if let Some(q) = s.latest {
                write!(
                    f,
                    " latest={} due_us={} at_us={}",
                    q.part, q.due_us, q.at_us
                )?;
            }
        }
        if let Some(incident) = self.driver.get() {
            write!(
                f,
                " driver_issue={} driver_part={}",
                incident.issue.name(),
                incident.part
            )?;
            if let Some(age) = incident.age_us {
                write!(f, " driver_age_us={age}")?;
            }
        }
        if let Some(value) = self.in_flight.get() {
            write!(f, " in_flight={}", u8::from(value.is_some()))?;
        }
        if let Some(&value) = self.at_return.get() {
            write!(f, " at_return={}", u8::from(value))?;
        }
        if let Some(&value) = self.pending.get() {
            write!(f, " pending={}", u8::from(value))?;
        }
        Ok(())
    }
}
