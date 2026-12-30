//! Opt-in test probe. The running loop only updates fixed-size counters.
//! Timings are printed after the timer stops, never under the transport lock.
use crate::cadence::Pacer;
use std::time::Instant;

#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
struct Observation {
    index: u64,
    deadline_us: i64,
    signaled: bool,
    kind: u8,
    request_us: u128,
    native_late_us: u128,
    returned_us: i64,
    lock_us: i64,
    work_us: i64,
    active_rr: bool,
}
fn relative(later: Instant, earlier: Instant) -> i64 {
    let us = |v: std::time::Duration| v.as_micros().min(i64::MAX as u128) as i64;
    if later < earlier {
        -us(earlier.duration_since(later))
    } else {
        us(later.duration_since(earlier))
    }
}

#[derive(Default)]
struct Report {
    count: u64,
    over: [u64; 3],
    peak: [Observation; 3],
    last: Observation,
}
impl Observation {
    fn delays(&self) -> [i64; 3] {
        [self.returned_us, self.lock_us, self.work_us]
    }
}
impl Report {
    fn push(&mut self, mut observation: Observation) {
        self.count = self.count.saturating_add(1);
        observation.index = self.count;
        self.last = observation;
        for (i, delay) in observation.delays().into_iter().enumerate() {
            if self.count == 1 || self.peak[i].delays()[i] < delay {
                self.peak[i] = observation;
            }
            if delay >= 1000 {
                self.over[i] = self.over[i].saturating_add(1);
            }
        }
    }
}

#[derive(Clone, Copy)]
struct Stamp {
    deadline: Instant,
    returned: Instant,
    acquired: Instant,
    signaled: bool,
}
pub(super) struct Trace {
    origin: Option<Instant>,
    stamp: Option<Stamp>,
    report: Report,
}
impl Trace {
    pub(super) fn start(name: &str) -> Self {
        let enabled = name == "lanterne-mtc"
            && std::env::var_os("LANTERNE_MTC_TRACE").is_some_and(|v| v == "1");
        Self {
            origin: enabled.then(Instant::now),
            stamp: None,
            report: Report::default(),
        }
    }
    pub(super) fn returned(&mut self, deadline: Instant, signaled: bool) {
        if self.origin.is_some() {
            let returned = Instant::now();
            self.stamp = Some(Stamp {
                deadline,
                returned,
                acquired: returned,
                signaled,
            });
        }
    }
    pub(super) fn acquired(&mut self) {
        if let Some(s) = &mut self.stamp {
            s.acquired = Instant::now();
        }
    }
    pub(super) fn finish(&mut self, pacer: &Pacer) {
        if let (Some(origin), Some(s)) = (self.origin, self.stamp.take()) {
            let done = Instant::now();
            let (kind, request_us, native_late_us) = pacer.last_wake();
            self.report.push(Observation {
                deadline_us: relative(s.deadline, origin),
                signaled: s.signaled,
                kind,
                request_us,
                native_late_us,
                returned_us: relative(s.returned, s.deadline),
                lock_us: relative(s.acquired, s.returned),
                work_us: relative(done, s.acquired),
                active_rr: pacer.priority_stats()[1] == 1,
                ..Observation::default()
            });
        }
    }
    pub(super) fn print(&self) {
        if self.origin.is_none() {
            return;
        }
        eprintln!(
            "MTC TIMER waits={} over_1ms={:?}",
            self.report.count, self.report.over
        );
        if self.report.count == 0 {
            return;
        }
        // A failed quarter need not coincide with any single-phase peak.
        for (name, p) in [
            "TIMER phase=wait",
            "TIMER phase=lock",
            "TIMER phase=work",
            "TIMER_LAST",
        ]
        .into_iter()
        .zip(self.report.peak.iter().chain([&self.report.last]))
        {
            eprintln!(
                "MTC {name} index={} deadline_us={} signaled={} kind={} request_us={} native_late_us={} returned_us={} lock_us={} work_us={} rr={}",
                p.index,p.deadline_us,p.signaled,p.kind,p.request_us,p.native_late_us,p.returned_us,p.lock_us,p.work_us,p.active_rr
            );
        }
    }
}

#[test]
fn observations_keep_early_notifications_and_separate_phase_peaks() {
    use std::time::Duration;
    let origin = Instant::now();
    let late = origin + Duration::from_micros(3100);
    assert_eq!(relative(origin, late), -3100);
    assert_eq!(relative(late, origin), 3100);
    let mut r = Report::default();
    for (wake, lock, work) in [
        (-1400, 2500, 25),
        (999, 999, 1000),
        (4001, 2, 20),
        (4001, 5, 10),
    ] {
        r.push(Observation {
            returned_us: wake,
            lock_us: lock,
            work_us: work,
            ..Observation::default()
        });
    }
    assert_eq!(r.count, 4);
    assert_eq!(r.over, [2, 1, 1]);
    assert_eq!(r.peak.map(|p| p.index), [3, 1, 2]);
    assert_eq!(r.last.index, 4);
    assert_eq!(r.last.delays(), [4001, 5, 10]);
    assert_eq!(r.peak[0].lock_us, 2);
    assert_eq!(r.peak[1].returned_us, -1400);
}
