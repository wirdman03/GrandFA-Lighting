//! Exclusive streaming capability for MIDI Time Code. Full-frame location
//! uses a separate, temporary ticket on the editor side of an idle output.
use super::{
    add, invalid, io, mpsc, worker, Arc, Duration, Instant, Lease, Ordering, Output, Pending, State,
};
use std::sync::{atomic::AtomicU8, OnceLock};

/// Where the MIDI worker refused a quarter. No driver field purports to
/// confirm delivery at a receiver or to explain the operating system delay.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DriverIssue {
    Future,
    Expired,
    Busy,
    Interrupted,
    Io,
}

impl DriverIssue {
    pub fn name(self) -> &'static str {
        match self {
            Self::Future => "FUTURE",
            Self::Expired => "EXPIRED",
            Self::Busy => "BUSY",
            Self::Interrupted => "INTERRUPTED",
            Self::Io => "IO",
        }
    }
}

/// Age at the driver's existing pre-write deadline check. This can be
/// shorter than the duration at return from the actual driver call.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DriverIncident {
    pub issue: DriverIssue,
    pub part: u8,
    pub age_us: Option<u64>,
}

// Allocated at arm time in place of the previous part counter. Pending
// orders share the ticket's tracker, never the authority to send. The only
// writer of the incident is the single driver thread for that output.
#[derive(Default)]
pub(super) struct Segment {
    next: AtomicU8,
    pub(super) incident: OnceLock<DriverIncident>,
}

/// Read-only witness. The queue, the driver and its OS handles are not
/// retained. Observe after revocation, including after removal of the port.
#[derive(Clone)]
pub struct MtcFence {
    state: Arc<State>,
    ticket: u64,
}

impl MtcFence {
    /// Conservative snapshot, from the final ticket check to driver return.
    /// This is not a receipt from a device.
    pub fn pending(&self) -> bool {
        self.state.mtc_writing.load(Ordering::SeqCst) == self.ticket
    }
}

// Exactly one worker writes a native output. Mark the possibly irrevocable
// interval before the last ticket read. Sequential consistency forbids both
// sides missing one another: withdraw clears lease before observing writing.
// Neither side waits for the other and no queued order owns this marker.
pub(super) struct Writing<'a>(&'a State);

impl<'a> Writing<'a> {
    pub(super) fn enter(state: &'a State, ticket: u64) -> Result<Self, &'static str> {
        if ticket == 0 || state.lease.load(Ordering::SeqCst) != ticket {
            state.discard();
            return Err("bail MTC révoqué");
        }
        if state
            .mtc_writing
            .compare_exchange(0, ticket, Ordering::SeqCst, Ordering::SeqCst)
            .is_err()
        {
            state.clock_loss(ticket);
            return Err("écriture MTC déjà engagée");
        }
        let writing = Self(state);
        if state.lease.load(Ordering::SeqCst) != ticket || state.stopping() {
            state.discard();
            return Err("bail MTC révoqué");
        }
        Ok(writing)
    }
}

impl Drop for Writing<'_> {
    fn drop(&mut self) {
        self.0.mtc_writing.store(0, Ordering::SeqCst);
    }
}

/// One ticket and one part sequence, even across concurrent clones.
#[derive(Clone)]
pub struct MtcLease {
    lease: Lease,
    fence: MtcFence,
    segment: Arc<Segment>,
}

impl MtcLease {
    /// First driver refusal for this specific authorization. The read is
    /// nonblocking and remains possible after revocation.
    pub fn driver_incident(&self) -> Option<DriverIncident> {
        self.segment.incident.get().copied()
    }

    pub fn valid(&self) -> bool {
        self.lease.valid()
    }

    pub fn revoke(&self) {
        self.fence.state.revoke(self.fence.ticket);
    }

    /// Withdraw before taking the snapshot. All clones lose write authority
    /// immediately, even if the Output has already been dropped.
    pub fn retire(&self) -> Option<MtcFence> {
        self.revoke();
        self.fence.pending().then(|| self.fence.clone())
    }

    /// Nonblocking, just like ClockLease. Send a fresh 0..7 series on each
    /// ticket. Any discontinuity invalidates the whole series. The generator
    /// supplies the half-quarter interval of its selected frame rate.
    pub fn quarter(
        &self,
        due: Instant,
        allowed_age: Duration,
        bytes: [u8; 2],
    ) -> Result<(), &'static str> {
        self.admit(due, allowed_age, bytes, Instant::now)
    }

    /// Memory-bench witness. The optional instant in an error is the queue's
    /// existing age check, never a new clock read or a driver receipt. None
    /// means admission failed before that check. No caller-supplied clock.
    #[doc(hidden)]
    pub fn quarter_observed(
        &self,
        due: Instant,
        allowed_age: Duration,
        bytes: [u8; 2],
    ) -> Result<(), (&'static str, Option<Instant>)> {
        let mut gate = None;
        self.admit(due, allowed_age, bytes, || {
            let now = Instant::now();
            gate = Some(now);
            now
        })
        .map_err(|why| (why, gate))
    }

    pub(super) fn admit(
        &self,
        due: Instant,
        allowed_age: Duration,
        bytes: [u8; 2],
        now: impl FnOnce() -> Instant,
    ) -> Result<(), &'static str> {
        let grant = &self.lease.0;
        let queue = grant.queue.upgrade().ok_or("sortie MIDI fermée")?;
        if !queue.active(grant.ticket) {
            return Err("bail MIDI révoqué");
        }
        let part = bytes[1] >> 4;
        let limit = match part {
            1 => 1,
            3 | 5 => 3,
            7 => 7,
            _ => 15,
        };
        // 8 is busy. A clone may not queue part n+1 ahead of part n.
        if bytes[0] != 0xf1
            || part > 7
            || bytes[1] & 15 > limit
            || self
                .segment
                .next
                .compare_exchange(part, 8, Ordering::AcqRel, Ordering::Acquire)
                .is_err()
        {
            queue.state.clock_loss(grant.ticket);
            return Err("quart MTC invalide ou hors séquence");
        }
        let mut pending = Pending::quarter(due, grant.ticket, allowed_age, bytes);
        pending.segment = Some(self.segment.clone());
        queue.admit_at(pending, now)?;
        self.segment.next.store((part + 1) % 8, Ordering::Release);
        Ok(())
    }
}

impl Output {
    pub fn mtc_lease(&self) -> Result<MtcLease, &'static str> {
        let lease = self.lease()?;
        self.mtc_ticket.store(lease.0.ticket, Ordering::Release);
        Ok(MtcLease {
            fence: MtcFence {
                state: self.queue.state.clone(),
                ticket: lease.0.ticket,
            },
            lease,
            segment: Arc::default(),
        })
    }

    pub fn mtc_leased(&self) -> bool {
        let ticket = self.queue.state.lease.load(Ordering::SeqCst);
        (ticket != 0 && ticket == self.mtc_ticket.load(Ordering::Acquire) && self.queue.ready())
            || self.queue.state.mtc_writing.load(Ordering::SeqCst) != 0
    }

    /// After a failed explicit locate, retain a witness to a possibly
    /// outstanding write even when the failed output is removed.
    pub fn mtc_pending(&self) -> Option<MtcFence> {
        let ticket = self.queue.state.mtc_writing.load(Ordering::SeqCst);
        (ticket != 0).then(|| MtcFence {
            state: self.queue.state.clone(),
            ticket,
        })
    }

    /// Editor call only. Require one validated, all-devices MTC locate, no
    /// competing lease, and an explicit local driver result within 100 ms.
    /// A timeout invalidates the port. A driver already inside an OS write
    /// cannot be recalled, so never claim success or resubmit that location.
    pub fn mtc_locate(&mut self, bytes: [u8; 10]) -> io::Result<()> {
        self.check()?;
        if !matches!(bytes, [0xf0, 0x7f, 0x7f, 1, 1, h, m, s, f, 0xf7]
            if crate::time_inputs::position(h >> 5, h & 31, m, s, f).is_ok())
        {
            add(&self.queue.state.errors, 1);
            return Err(invalid());
        }
        let lease = self
            .lease()
            .map_err(|why| io::Error::new(io::ErrorKind::WouldBlock, why))?;
        let (reply, rx) = mpsc::sync_channel(1);
        let at = Instant::now();
        let order = Pending::locate(at, lease.0.ticket, bytes, reply);
        self.queue.admit(order).map_err(io::Error::other)?;
        let remaining = worker::MAX_AGE.saturating_sub(at.elapsed());
        let outcome = rx.recv_timeout(remaining);
        if let Ok(result) = outcome {
            if at.elapsed() < worker::MAX_AGE {
                return result.map_err(io::Error::from);
            }
        }
        lease.revoke();
        self.queue
            .state
            .fail("localisation MTC sans confirmation du pilote");
        self.queue.state.abort();
        match outcome {
            Err(mpsc::RecvTimeoutError::Disconnected) => self.check(),
            _ => Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "localisation MTC sans réponse à temps",
            )),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        midi_native::CAPACITY,
        mtc_out::{Clock, Rate},
        time_inputs::TimeInputs,
    };

    #[test]
    fn clock_to_memory_wire_and_receiver_preserve_each_quarter() {
        let origin = Instant::now();
        for rate in [Rate::F24, Rate::F25, Rate::Drop2997, Rate::F30] {
            let (output, rx) = Output::memory();
            let mut clock = Clock::default();
            let mut decode = TimeInputs::default();
            let ticket = output.mtc_lease().unwrap();
            let clone = ticket.clone();
            clock.start(rate, 60_000, 0).unwrap();
            let mut positions = 0;
            for i in 0..128 {
                let at = clock.deadline_us().unwrap();
                let grant = if i % 2 == 0 { &ticket } else { &clone };
                let q = clock
                    .poll(at, |q| {
                        let due = origin + Duration::from_micros(q.due_us);
                        grant
                            .admit(due, Duration::from_micros(q.timeout_us), q.bytes, || due)
                            .is_ok()
                    })
                    .unwrap()
                    .unwrap();
                let bytes = rx.try_recv().unwrap();
                assert_eq!(bytes, q.bytes);
                if decode.mtc(&bytes, at / 1000).unwrap().is_some() {
                    positions += 1;
                }
            }
            assert_eq!(positions, 16);
            assert_eq!(output.stats().packets, 128);
            assert_eq!(output.stats().bytes, 256);
            assert_eq!(output.stats().errors, 0);
        }
    }

    #[test]
    fn every_quarter_bit_pattern_and_shared_order_are_checked() {
        let due = Instant::now();
        let age = Duration::from_millis(5);
        for data in 0..=u8::MAX {
            let (output, rx) = Output::memory();
            let lease = output.mtc_lease().unwrap();
            for p in 0..(data >> 4).min(8) {
                lease.admit(due, age, [0xf1, p << 4], || due).unwrap();
                rx.try_recv().unwrap();
            }
            let valid = matches!(data,
                0x00..=0x11 | 0x20..=0x33 | 0x40..=0x53 | 0x60..=0x77);
            let result = lease.clone().admit(due, age, [0xf1, data], || due);
            assert_eq!(result.is_ok(), valid);
            assert_eq!(lease.valid(), valid);
            assert_eq!(rx.try_recv().ok(), valid.then_some(vec![0xf1, data]));
        }

        for bytes in [[0xf8, 0], [0xf0, 0], [0x90, 0], [0xf1, 0x10], [0xf1, 0x76]] {
            let (output, rx) = Output::memory();
            let grant = output.mtc_lease().unwrap();
            assert!(grant.admit(due, age, bytes, || due).is_err());
            assert!(!grant.valid());
            assert!(rx.try_recv().is_err());
        }
    }

    #[test]
    fn age_is_exclusive_at_admission_and_bounded_by_the_slowest_half_quarter() {
        let due = Instant::now();
        let ns = Duration::from_nanos(1);
        let max = Duration::from_micros(5209);
        for (age, now, ok) in [
            (max, due, true),
            (max, due - ns, false),
            (max, due + max - ns, true),
            (max, due + max, false),
            (max + ns, due, false),
            (Duration::ZERO, due, false),
            (
                Duration::from_micros(4167),
                due + Duration::from_micros(4167),
                false,
            ),
        ] {
            let (output, rx) = Output::memory();
            let grant = output.mtc_lease().unwrap();
            let result = grant.admit(due, age, [0xf1, 0], || now);
            assert_eq!(result.is_ok(), ok);
            assert_eq!(grant.valid(), ok);
            assert_eq!(rx.try_recv().is_ok(), ok);
            assert_eq!(output.stats().errors, u64::from(!ok));
            assert_eq!(output.stats().dropped, u64::from(!ok));
        }
    }

    #[test]
    fn retiring_a_series_during_admission_prevents_memory_wire_replay() {
        let (output, wire) = Output::memory();
        let active = output.mtc_lease().unwrap();
        let due = Instant::now();
        let mut replacement = None;
        let result = active.admit(due, Duration::from_millis(5), [0xf1, 0], || {
            active.revoke();
            replacement = Some(output.mtc_lease().unwrap());
            due
        });
        assert!(result.is_err() && wire.try_recv().is_err());
        let next = replacement.unwrap();
        assert!(next.valid());
        next.admit(due, Duration::from_millis(5), [0xf1, 5], || due)
            .unwrap();
        assert_eq!(wire.try_recv().unwrap(), [0xf1, 5]);
        assert_eq!(output.stats().errors, 0);
    }

    #[test]
    fn full_queue_revokes_only_the_active_series_and_never_retries() {
        let (output, rx) = Output::memory();
        let grant = output.mtc_lease().unwrap();
        let due = Instant::now();
        let age = Duration::from_micros(5000);
        for n in 0..CAPACITY {
            let part = ((n % 8) as u8) << 4;
            grant.admit(due, age, [0xf1, part], || due).unwrap();
        }
        assert!(grant.admit(due, age, [0xf1, 0], || due).is_err());
        assert!(!grant.valid());
        assert!(output.check().is_ok());
        let next = output.mtc_lease().unwrap();
        assert!(grant.admit(due, age, [0xf1, 0], || due).is_err());
        assert_eq!(rx.try_iter().count(), CAPACITY);
        next.admit(due, age, [0xf1, 9], || due).unwrap();
        assert_eq!(rx.try_recv().unwrap(), [0xf1, 9]);
        assert!(rx.try_recv().is_err());
        assert_eq!(output.stats().errors, 1);
        assert_eq!(output.stats().dropped, 1);
    }

    #[test]
    fn witness_separates_precheck_refusal_from_gate_refusal() {
        let (output, wire) = Output::memory();
        let due = Instant::now();
        let limit = Duration::from_micros(4_171);
        let first = output.mtc_lease().unwrap();
        assert_eq!(
            first.quarter_observed(due, limit, [0xf1, 0x10]),
            Err(("quart MTC invalide ou hors séquence", None))
        );
        assert!(!first.valid());
        let second = output.mtc_lease().unwrap();
        let before = Instant::now();
        // An invalid timeout takes the same guard, without a wall-clock sleep.
        let (why, gate) = second
            .quarter_observed(due, Duration::ZERO, [0xf1, 0])
            .unwrap_err();
        assert_eq!(why, "impulsion MIDI périmée, future ou délai incorrect");
        assert!((before..=Instant::now()).contains(&gate.unwrap()));
        assert!(!second.valid());
        assert!(wire.try_recv().is_err());
        assert_eq!(output.stats().errors, 2);
        assert_eq!(output.stats().dropped, 2);
    }

    #[test]
    fn drop_2997_memory_rechecks_the_half_quarter_after_the_clock_poll() {
        // The 30-minute memory run reported 77_652 admissions, then Output
        // at age 3_684 us, below the 4_171 us rejection boundary. The queue
        // guard's actual time was not recorded. Exercise both sides of it.
        use crate::mtc_out::{Fault, Mode};
        for gate_us in [4_170, 4_171] {
            let origin = Instant::now();
            let mut clock = Clock::default();
            clock.start(Rate::Drop2997, 1, 0).unwrap();
            let (output, wire) = Output::memory();
            let lease = output.mtc_lease().unwrap();
            let mut render = 0_u64;
            let mut submit = Ok(());
            for index in 0..=77_652 {
                // Independent times in thirds of a microsecond, first
                // transmitted part 0 at absolute quarter 8, starting at 1 ms.
                let due = ((8 + index) * 25_025_u64).div_ceil(3) - 1_000;
                let failed_run = index == 77_652;
                let check = due + if failed_run { 3_684 } else { 0 };
                while render <= check {
                    let seen = clock.observe(1, 1 + render / 1_000, render).unwrap();
                    assert_eq!(seen.drift_us, 0);
                    render += 25_000;
                }
                assert_eq!(clock.deadline_us(), Some(due));
                let verdict = clock.poll(check, |q| {
                    assert_eq!(q.part as u64, index % 8);
                    assert_eq!(q.timeout_us, 4_171);
                    let deadline = origin + Duration::from_micros(q.due_us);
                    let elapsed = if failed_run { gate_us } else { 0 };
                    submit = lease.admit(
                        deadline,
                        Duration::from_micros(q.timeout_us),
                        q.bytes,
                        || deadline + Duration::from_micros(elapsed),
                    );
                    submit.is_ok()
                });
                if failed_run {
                    assert_eq!(due, 647_812_834);
                    assert_eq!(check, 647_816_518);
                    assert_eq!(clock.status().max_late_us, 3_684);
                    if gate_us == 4_171 {
                        assert_eq!(
                            submit,
                            Err("impulsion MIDI périmée, future ou délai incorrect")
                        );
                        assert_eq!(verdict, Err(Fault::Output));
                        assert_eq!(clock.mode(), Mode::Lost);
                        assert_eq!(clock.status().losses, 1);
                        assert_eq!(clock.status().sent, 77_652);
                        assert_eq!(output.stats().errors, 1);
                        assert_eq!(output.stats().dropped, 1);
                        assert!(!lease.valid());
                        assert_eq!(clock.poll(647_825_022, |_| panic!("no catch-up")), Ok(None));
                        assert_eq!(clock.status().losses, 1);
                        break;
                    }
                }
                let accepted = verdict.unwrap().unwrap();
                assert_eq!(wire.try_recv().unwrap(), accepted.bytes);
            }
            let admitted = if gate_us == 4_171 { 77_652 } else { 77_653 };
            assert_eq!(output.stats().packets, admitted);
            assert_eq!(output.stats().bytes, 2 * admitted);
            assert_eq!(clock.status().sent, admitted);
            assert!(wire.try_recv().is_err());
        }
    }
}
