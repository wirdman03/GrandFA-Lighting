//! macOS memory-port and isolated AV loopback tests only. MTC quarters and a separate 25 ms DMX probe.
//! No changes to the driver, MIDI deadlines, the renderer or any other task.
use super::mach;
use std::{
    cell::Cell,
    time::{Duration, Instant},
};
#[path = "mach_trial.rs"]
mod trial;
pub(crate) use trial::Trial;

// This grant is consumed by one worker only. Every idle interval
// releases its guard. A new activation needs its own remaining grant.
#[derive(Clone, Copy, Default)]
pub(crate) struct Offers {
    pub(crate) period: Option<Duration>,
    remaining: u8,
}

impl Offers {
    pub(crate) fn next(&mut self) -> Option<Duration> {
        self.remaining = self.remaining.checked_sub(1)?;
        self.period
    }
}

thread_local! {
    static ALLOW: Cell<Option<Offers>> = const { Cell::new(None) };
}
pub(crate) fn take(name: &str) -> Offers {
    if name == "lanterne-mtc" {
        ALLOW.take().unwrap_or_default()
    } else {
        Offers::default()
    }
}
pub(crate) fn enable(period: Duration) {
    ALLOW.set(Some(Offers {
        period: Some(period),
        remaining: 1,
    }));
}

#[cfg(feature = "mtc-lab")]
pub(crate) fn allow_two_rearms() {
    let mut offer = ALLOW.take().expect("paired memory trial only");
    assert_eq!(offer.remaining, 1);
    offer.remaining = 3;
    ALLOW.set(Some(offer));
}

pub(crate) fn clear() {
    ALLOW.set(None);
}

#[test]
fn one_worker_can_never_reuse_a_spent_grant() {
    let period = Duration::from_millis(10);
    enable(period);
    assert_eq!(take("lanterne-mclock").next(), None);
    let mut one = take("lanterne-mtc");
    assert_eq!(one.next(), Some(period));
    assert_eq!(one.next(), None);
    assert_eq!(take("lanterne-mtc").period, None);
    #[cfg(feature = "mtc-lab")]
    {
        enable(period);
        allow_two_rearms();
        let mut three = take("lanterne-mtc");
        assert_eq!(take("lanterne-mtc").period, None);
        for _ in 0..3 {
            assert_eq!(three.next(), Some(period));
        }
        assert_eq!(three.next(), None);
    }
    enable(period);
    clear();
    assert_eq!(take("lanterne-mtc").next(), None);
}

// Trial logs its result on drop. Restore the standard policy immediately
// on idle but keep the records until the sender has left its event loop.
// Backpressure on stderr must never suspend the next active interval.
#[derive(Default)]
pub(crate) struct Reports([Option<Trial>; 3]);
impl Reports {
    pub(crate) fn retire(&mut self, mut guard: Trial) -> bool {
        let restored = guard.release().is_ok();
        let slot = self
            .0
            .iter_mut()
            .find(|r| r.is_none())
            .expect("one report per grant");
        *slot = Some(guard);
        restored
    }
}

// Only the opt-in loopback observer reads the native wake classification.
// Keep Pacer, its histogram and its per-event counters untouched.
pub(crate) fn relay_event(clock: &super::Pacer) -> (u8, u64, u64) {
    (
        clock.last_wait.reason,
        clock.timer_timeouts,
        clock.driver.inputs,
    )
}

pub(crate) fn thread_cpu_ns() -> u64 {
    trial::cpu()
}

impl Trial {
    pub(crate) fn loopback_av(driver: bool) -> Result<Self, &'static str> {
        Self::begin(
            if driver { "av-driver" } else { "av-render" },
            super::PERIOD,
        )
    }
    pub(crate) fn av_report(&self) -> (u64, u64, u32, bool) {
        self.report()
    }
    pub(crate) fn memory_dmx(driver: bool) -> Result<Self, &'static str> {
        Self::begin(
            if driver { "dmx-driver" } else { "dmx-render" },
            super::PERIOD,
        )
    }

    pub(crate) fn restore_dmx(&mut self) -> Result<(), &'static str> {
        self.release()
    }

    pub(crate) fn request(which: &'static str, period: Option<Duration>) -> Option<Self> {
        let period = period?;
        let mode = std::env::var("LANTERNE_MTC_MACH").ok()?;
        if (mode != "paired" && mode != which) || std::env::var_os("LANTERNE_LAB_RR37").is_some() {
            return None;
        }
        Some(Self::begin(which, period).expect("MTC memory policy unavailable"))
    }
}

// Private memory-output pilot. Only the sender waits. The semaphore is a
// coalesced wake hint. The channel and transport lease remain authoritative.
pub(crate) use crate::mtc_wait::Gate;
use std::sync::mpsc::{Receiver, RecvTimeoutError as Fail, TryRecvError as Try};
use std::sync::Arc;

impl Gate {
    // Use the existing 11 ms gate limit and re-read the absolute frame
    // deadline after each slice. This test has no command sender.
    pub(crate) fn wait_dmx_slice(
        &self,
        pacer: &mut super::Pacer,
        deadline: Instant,
        cutoff: Instant,
    ) -> Result<(), &'static str> {
        let now = Instant::now();
        // Keep the original deadline for statistics even when the last
        // segment has been reserved for the absolute timer.
        let until = deadline.min(cutoff).min(now + Duration::from_millis(11));
        let slept = self.wait_until(until);
        let back = Instant::now();
        if self.counts()[4] != 0 || (slept.is_none() && back < until) {
            return Err("échec du sémaphore de rendu");
        }
        pacer.last_wait = super::LastWait {
            reason: 8,
            requested: until.saturating_duration_since(now).as_micros(),
            late: back.saturating_duration_since(deadline).as_micros(),
        };
        pacer.waits.observe(deadline, back);
        Ok(())
    }

    pub(crate) fn for_memory(permit: Option<Duration>) -> Option<Arc<Self>> {
        if permit.is_none() || std::env::var("LANTERNE_MTC_SEM").as_deref() != Ok("memory") {
            return None;
        }
        Some(Self::open().expect("sémaphore privé indisponible"))
    }
    pub(crate) fn wait(
        &self,
        pacer: &mut super::Pacer,
        input: &Receiver<()>,
        at: Instant,
    ) -> Result<(), Fail> {
        match input.try_recv() {
            Ok(x) => return Ok(x),
            Err(Try::Disconnected) => return Err(Fail::Disconnected),
            Err(Try::Empty) => (),
        }
        let Some((delay, late)) = self.wait_until(at) else {
            return pacer.wait(input, at);
        };
        pacer.last_wait = super::LastWait {
            reason: 8,
            requested: delay.as_micros(),
            late: late.as_micros(),
        };
        match input.try_recv() {
            Ok(()) => Ok(()),
            Err(Try::Disconnected) => Err(Fail::Disconnected),
            Err(Try::Empty) => Err(Fail::Timeout),
        }
    }
}
#[test]
fn gate_does_not_deliver_a_second_signal_and_rechecks_input() {
    let g = Gate::open().unwrap();
    let mut p = super::Pacer::new();
    let (tx, rx) = std::sync::mpsc::sync_channel(1);
    for _ in 0..128 {
        g.notify();
    }
    assert_eq!(g.counts()[0], 1);
    assert_eq!(
        g.wait(&mut p, &rx, Instant::now() + Duration::from_millis(10)),
        Err(Fail::Timeout)
    );
    assert_eq!(g.counts()[1], 1);
    tx.send(()).unwrap();
    g.notify();
    g.wait(&mut p, &rx, Instant::now() + Duration::from_millis(10))
        .unwrap();
    assert_eq!(
        g.wait(&mut p, &rx, Instant::now() + Duration::from_millis(10)),
        Err(Fail::Timeout)
    );
    assert_eq!(g.counts()[1], 2);
    assert_eq!(
        g.wait(&mut p, &rx, Instant::now() + Duration::from_millis(2)),
        Err(Fail::Timeout)
    );
    assert_eq!(g.counts()[2], 1);
    assert_eq!(g.counts()[4], 0);
    drop(tx);
    assert_eq!(
        g.wait(&mut p, &rx, Instant::now() + Duration::from_millis(10)),
        Err(Fail::Disconnected)
    );
}
