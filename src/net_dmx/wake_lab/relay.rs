//! Test-only, opt-in witness on the existing loopback driver's turns.
//! A post is an EVFILT_USER hint only. It never changes a deadline,
//! schedules a new turn, sends a frame or suppresses a missed tick.
use super::{Duration, Instant, Pacer, Verdict};
use crate::cadence::{mach_lab::relay_event, Wake};
use std::{
    io::{self, Write},
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc,
    },
};

const GRACE: u64 = 600_000;

// Do not include the probe in the measured Pacer's counters. Both clocks
// are local; the laboratory rejects address waits and input senders.
pub(super) fn tested_clock() -> Result<(Pacer, u64), &'static str> {
    let mut probe = Pacer::new();
    let (_keep, input) = mpsc::sync_channel::<()>(1);
    if !probe.precise
        || !probe.wake().post_checked()
        || probe.wait(&input, Instant::now() + Duration::from_millis(50))
            != Err(mpsc::RecvTimeoutError::Timeout)
        || relay_event(&probe) != (2, 0, 1)
    {
        return Err("notification EVFILT_USER indisponible");
    }
    let clock = Pacer::new();
    clock
        .precise
        .then_some((clock, relay_event(&probe).2))
        .ok_or("minuteur natif absent")
}

struct Link {
    epoch: Instant,
    due: AtomicU64,
}

impl Link {
    fn at(&self, stamp: Instant) -> u64 {
        // Test duration is bounded to 30 minutes, same monotonic epoch.
        stamp.saturating_duration_since(self.epoch).as_nanos() as u64
    }

    fn arm(&self, due: u64) {
        self.due.store(due, Ordering::Release);
    }

    fn claim(&self, observed: u64, now: u64) -> bool {
        observed != 0
            && now.saturating_sub(observed) >= GRACE
            && self
                .due
                .compare_exchange(observed, 0, Ordering::AcqRel, Ordering::Acquire)
                .is_ok()
    }
}

struct Wait {
    due: u64,
    back: u64,
    reason: u8,
    timeout: bool,
}

struct Post {
    due: u64,
    begin: u64,
    end: u64,
    sent: bool,
}

#[derive(Default)]
struct Log {
    polls: u64,
    armed: u64,
    quiet_ns: u64,
    peak_ns: u64,
    posts: Vec<Post>,
}

impl Log {
    fn attempt(
        &mut self,
        link: &Link,
        begin: u64,
        post: impl FnOnce() -> bool,
        end: impl FnOnce() -> u64,
    ) -> Verdict {
        self.polls += 1;
        let due = link.due.load(Ordering::Acquire);
        self.armed += u64::from(due != 0);
        // Returning early (including after a stale EVFILT_USER) can re-arm
        // the same target. Never send a second hint for that target.
        if self.posts.last().is_some_and(|p| due <= p.due) || !link.claim(due, begin) {
            let elapsed = end().saturating_sub(begin);
            self.quiet_ns = self.quiet_ns.saturating_add(elapsed);
            self.peak_ns = self.peak_ns.max(elapsed);
            return Ok(());
        }
        if self.posts.len() == self.posts.capacity() {
            return Err("trop de notifications de secours");
        }
        let sent = post();
        self.posts.push(Post {
            due,
            begin,
            end: end(),
            sent,
        });
        if !sent {
            return Err("notification EVFILT_USER refusée");
        }
        Ok(())
    }
}

pub(super) struct Trial {
    link: Link,
    wake: Wake,
    probe: u64,
    log: Log,
    waits: Vec<Wait>,
}

impl Trial {
    pub(super) fn new(wake: Wake, probe: u64, epoch: Instant, count: usize) -> Self {
        Self {
            link: Link {
                epoch,
                due: AtomicU64::new(0),
            },
            wake,
            probe,
            log: Log {
                posts: Vec::with_capacity(count),
                ..Log::default()
            },
            waits: Vec::with_capacity(count * 2 + 32),
        }
    }

    pub(super) fn split(&mut self) -> (Publisher<'_>, Observer<'_>) {
        (
            Publisher {
                link: &self.link,
                waits: &mut self.waits,
            },
            Observer {
                link: &self.link,
                wake: &self.wake,
                log: &mut self.log,
            },
        )
    }

    pub(super) fn dump(&self, out: &mut impl Write) -> io::Result<bool> {
        let log = &self.log;
        writeln!(
            out,
            "AV97 RELAY {GRACE} {} {} {} {} {} {} {}",
            self.probe,
            log.polls,
            log.armed,
            log.quiet_ns,
            log.peak_ns,
            self.waits.len(),
            log.posts.len()
        )?;
        for w in &self.waits {
            writeln!(
                out,
                "AV97 WAIT {} {} {} {}",
                w.due,
                w.back,
                w.reason,
                u8::from(w.timeout)
            )?;
        }
        for p in &log.posts {
            writeln!(
                out,
                "AV97 POST {} {} {} {}",
                p.due,
                p.begin,
                p.end,
                u8::from(p.sent)
            )?;
        }
        Ok(self.probe == 1
            && log.armed > 0
            && log.polls > log.posts.len() as u64
            && log.peak_ns > 0
            && log.quiet_ns >= log.peak_ns
            && !self.waits.is_empty()
            && !self.waits.iter().any(|w| w.timeout)
            && log.posts.iter().all(|p| p.sent)
            && self.link.due.load(Ordering::Acquire) == 0)
    }
}

pub(super) struct Publisher<'a> {
    link: &'a Link,
    waits: &'a mut Vec<Wait>,
}

impl Publisher<'_> {
    pub(super) fn wait(
        &mut self,
        clock: &mut Pacer,
        input: &mpsc::Receiver<()>,
        deadline: Instant,
    ) -> Result<Instant, &'static str> {
        if self.waits.len() == self.waits.capacity() {
            return Err("trop de retours du minuteur");
        }
        let due = self.link.at(deadline);
        let before = relay_event(clock).1;
        self.link.arm(due);
        let answer = clock.wait(input, deadline);
        let back = Instant::now();
        self.link.arm(0);
        let (reason, timeouts, _) = relay_event(clock);
        self.waits.push(Wait {
            due,
            back: self.link.at(back),
            reason,
            timeout: timeouts != before,
        });
        if answer != Err(mpsc::RecvTimeoutError::Timeout) {
            return Err("interruption inattendue");
        }
        Ok(back)
    }
}

pub(super) struct Observer<'a> {
    link: &'a Link,
    wake: &'a Wake,
    log: &'a mut Log,
}

impl Observer<'_> {
    pub(super) fn poll(&mut self) -> Verdict {
        let now = || self.link.at(Instant::now());
        self.log
            .attempt(self.link, now(), || self.wake.post_checked(), now)
    }
}

#[cfg(test)]
#[path = "relay/checks.rs"]
mod checks;
