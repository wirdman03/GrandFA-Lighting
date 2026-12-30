//! Render deadlines and observability, independent from the output protocols.
//! A missed period advances the clock once. Never emit a burst of stale frames.
use std::{
    sync::mpsc::{Receiver, RecvTimeoutError, TryRecvError},
    time::{Duration, Instant},
};

pub const PERIOD: Duration = Duration::from_millis(25);
// Recover at most 2 ms of phase per frame, leaving a full 23 ms between
// render starts. No extra delay when the previous tick was within 2 ms.
const MIN_SPACING: Duration = Duration::from_millis(23);
const GUARD: Duration = Duration::from_millis(6);
pub use native::Wake;

fn add(counter: &mut u64, value: u64) {
    *counter = counter.saturating_add(value);
}

#[cfg(any(windows, test))]
fn windows_due(duration: Duration) -> i64 {
    // A negative due time is relative. Rounding a short duration down to
    // zero would silently select the absolute Windows calendar instead.
    -(duration.as_nanos().div_ceil(100).clamp(1, i64::MAX as u128) as i64)
}

// On Windows the timer may open successfully and still wake several
// milliseconds late. Keep the true deadline and recheck it after each
// signalled wait. No active spin, no system timer resolution adjustment.
#[cfg(any(windows, test))]
fn windows_slice(remaining: Duration) -> Duration {
    let tail = Duration::from_millis(4);
    if remaining > tail * 3 {
        remaining / 2
    } else {
        remaining.min(tail)
    }
}

fn periods(delay: Duration) -> u64 {
    (delay.as_nanos() / PERIOD.as_nanos()).min(u128::from(u64::MAX)) as u64
}

// Bins 0, (0,100us], ... (24.9,25ms], and an overflow bin whose
// conservative upper bound is the actual maximum seen in the series.
struct Histogram([u64; 252]);
impl Default for Histogram {
    fn default() -> Self {
        Self([0; 252])
    }
}
impl Histogram {
    fn record(&mut self, delay: Duration) -> u128 {
        let index = delay.as_nanos().div_ceil(100_000).min(251) as usize;
        add(&mut self.0[index], 1);
        delay.as_nanos().div_ceil(1000)
    }
    fn p99(&self, count: u64, worst: u128) -> u128 {
        let threshold = (u128::from(count) * 99).div_ceil(100);
        let mut total = 0;
        for (index, &bin) in self.0.iter().enumerate() {
            total += u128::from(bin);
            if total >= threshold {
                return if index == 251 {
                    worst
                } else {
                    (index * 100) as u128
                };
            }
        }
        worst
    }
}

#[derive(Clone, Copy, Default)]
struct DriverStats {
    absolute: u64,
    relative: u64,
    reused: u64,
    interrupts: u64,
    inputs: u64,
    fired: u64,
    notices: u64,
    pair_ns: u64,
    segments: u64,
}

/// The last wait before the render-loop predicate is checked again.
/// No allocation or wall clock sampling on the render path.
#[derive(Default, Clone, Copy)]
struct LastWait {
    reason: u8,
    requested: u128,
    late: u128,
}
impl LastWait {
    fn event(before: DriverStats, now: &DriverStats) -> u8 {
        if before.fired != now.fired {
            1
        } else if before.inputs != now.inputs {
            2
        } else if before.notices != now.notices {
            3
        } else if before.interrupts != now.interrupts {
            4
        } else {
            5
        }
    }
}

#[derive(Default)]
struct WakeStats {
    samples: Histogram,
    due: u64,
    early: u64,
    channel: u64,
    skipped: u64,
    worst: u128,
}

impl WakeStats {
    fn observe(&mut self, deadline: Instant, ready: Instant) {
        // On Windows checked_duration_since tolerates a negative QPC tick.
        // The deadline predicate must match the render loop even then.
        if ready >= deadline {
            let late = ready.duration_since(deadline);
            add(&mut self.due, 1);
            add(&mut self.skipped, periods(late));
            self.worst = self.worst.max(self.samples.record(late));
        } else {
            // Most early returns are commands. Including them in the
            // histogram would let command traffic dilute the tail latency.
            add(&mut self.early, 1);
        }
    }
    fn p99(&self) -> u128 {
        self.samples.p99(self.due, self.worst)
    }
}

#[cfg(target_os = "macos")]
#[path = "cadence/round_robin.rs"]
mod round_robin;

#[cfg(all(test, target_os = "macos"))]
pub(crate) use round_robin::ReceiverProbe;
#[cfg(all(test, target_os = "macos"))]
#[path = "cadence/mach_lab.rs"]
pub(crate) mod mach_lab;

/// One optional measurement on a traced, single-universe loopback sender.
/// The worker, never its creator, requests and restores its own parameters.
#[cfg(target_os = "macos")]
pub(crate) struct DmxTrial(round_robin::Policy);

#[cfg(target_os = "macos")]
impl DmxTrial {
    pub(crate) fn begin() -> Option<Self> {
        if std::env::var("LANTERNE_LAB_DMX_RR37").as_deref() != Ok("1") {
            return None;
        }
        let mut policy = round_robin::Policy::default();
        policy.request("render");
        Some(Self(policy))
    }

    pub(crate) fn check(&mut self) {
        self.0.check(Instant::now());
    }

    pub(crate) fn finish(mut self) -> [u64; 6] {
        self.0.finish()
    }
}

pub struct Pacer {
    #[cfg(target_os = "macos")]
    policy: round_robin::Policy,
    waits: WakeStats,
    last_wait: LastWait,
    driver: DriverStats,
    native: native::Clock,
    pub precise: bool,
    pub interactive: bool,
    timer_timeouts: u64,
    timer_faults: u64,
    last_fault: u32,
    retry: Option<Instant>,
}

impl Pacer {
    pub fn new() -> Self {
        let (native, precise) = native::Clock::new();
        Self {
            native,
            #[cfg(target_os = "macos")]
            policy: round_robin::Policy::default(),
            waits: WakeStats::default(),
            last_wait: LastWait::default(),
            driver: DriverStats::default(),
            precise,
            interactive: false,
            timer_timeouts: 0,
            timer_faults: 0,
            last_fault: 0,
            retry: None,
        }
    }
    pub fn wake(&self) -> Wake {
        self.native.wake()
    }
    pub fn activate(&mut self) {
        #[cfg(all(test, target_os = "macos"))]
        {
            self.policy.request("midi");
            self.policy.request("paired");
        }
        self.set_interactive();
    }
    fn set_interactive(&mut self) {
        #[cfg(target_os = "macos")]
        if self.policy.active() {
            self.interactive = false;
            return;
        }
        self.interactive = native::interactive();
    }
    pub fn activate_render(&mut self) -> Instant {
        #[cfg(target_os = "macos")]
        self.policy.request("render");
        self.set_interactive();
        let start = Instant::now();
        #[cfg(target_os = "macos")]
        self.native.begin(start);
        start
    }
    #[cfg(target_os = "macos")]
    pub fn frame(&mut self, elapsed: Duration) {
        self.native.frame(elapsed);
        if self.policy.active() {
            self.check_priority(Instant::now());
        }
    }
    #[cfg(target_os = "macos")]
    fn check_priority(&mut self, now: Instant) {
        if self.policy.check(now) {
            self.set_interactive();
        }
    }
    #[cfg(test)]
    pub(crate) fn last_wake(&self) -> (u8, u128, u128) {
        (
            self.last_wait.reason,
            self.last_wait.requested,
            self.last_wait.late,
        )
    }
    pub fn priority_stats(&self) -> [u64; 6] {
        #[cfg(target_os = "macos")]
        {
            self.policy.stats()
        }
        #[cfg(not(target_os = "macos"))]
        {
            [0; 6]
        }
    }
    fn ready(&mut self, now: Instant) -> bool {
        if self.retry.is_some_and(|at| now >= at) {
            self.retry = None;
            self.precise = true;
        }
        self.precise
    }
    // An expired guard is a late wake, not a failed timer. A real OS
    // error falls back immediately and allows a retry after one second.
    fn woke(&mut self, result: Result<bool, u32>, now: Instant) -> bool {
        match result {
            Ok(event) => {
                add(&mut self.timer_timeouts, u64::from(!event));
                true
            }
            Err(code) => {
                add(&mut self.timer_faults, 1);
                self.last_fault = code;
                self.precise = false;
                self.retry = now.checked_add(Duration::from_secs(1));
                false
            }
        }
    }
    pub fn wait<T>(
        &mut self,
        input: &Receiver<T>,
        deadline: Instant,
    ) -> Result<T, RecvTimeoutError> {
        self.last_wait = LastWait::default();
        let now = Instant::now();
        #[cfg(target_os = "macos")]
        self.check_priority(now);
        let remaining = deadline.saturating_duration_since(now);
        if remaining.is_zero() {
            return Err(RecvTimeoutError::Timeout);
        }
        // Check the data before sleeping. A wake posted in the small race
        // between try_recv and the native wait stays pending in the OS.
        if self.ready(now) {
            // The generation must precede the empty-channel observation.
            // Recording it later could consume a wake without its command.
            #[cfg(target_os = "macos")]
            self.native.snapshot();
            match input.try_recv() {
                Ok(x) => return Ok(x),
                Err(TryRecvError::Disconnected) => return Err(RecvTimeoutError::Disconnected),
                Err(TryRecvError::Empty) => {}
            }
            let slice = deadline.saturating_duration_since(Instant::now());
            if slice.is_zero() {
                return Err(RecvTimeoutError::Timeout);
            }
            #[cfg(windows)]
            let slice = windows_slice(slice);
            let prior = self.driver;
            #[cfg(target_os = "macos")]
            let result = self.native.pause(deadline, &mut self.driver);
            #[cfg(not(target_os = "macos"))]
            let result = self.native.pause(slice, &mut self.driver);
            let returned = Instant::now();
            if self.woke(result, returned) || returned >= deadline {
                self.last_wait = LastWait {
                    reason: LastWait::event(prior, &self.driver),
                    requested: slice.as_micros(),
                    late: returned.saturating_duration_since(deadline).as_micros(),
                };
                self.waits.observe(deadline, returned);
                return Err(RecvTimeoutError::Timeout);
            }
        }
        let time = deadline.saturating_duration_since(Instant::now());
        if time.is_zero() {
            return Err(RecvTimeoutError::Timeout);
        }
        add(&mut self.waits.channel, 1);
        let pause = if time > GUARD + Duration::from_millis(1) {
            time - GUARD
        } else {
            time
        };
        #[cfg(windows)]
        let pause = windows_slice(pause);
        let result = input.recv_timeout(pause);
        let returned = Instant::now();
        self.last_wait = LastWait {
            reason: 6,
            requested: time.as_micros(),
            late: returned.saturating_duration_since(deadline).as_micros(),
        };
        self.waits.observe(deadline, returned);
        result
    }
}

#[cfg(any(target_os = "macos", test))]
#[path = "cadence/mach.rs"]
mod mach;
#[cfg(target_os = "macos")]
#[path = "cadence/darwin.rs"]
mod native;

/// A separate, unprivileged clock for one measured local datagram worker.
/// No separate watch thread, change to QoS or scheduling policy.
#[cfg(target_os = "macos")]
pub(crate) struct DatagramClock(native::Clock, DriverStats);

#[cfg(target_os = "macos")]
impl DatagramClock {
    pub(crate) fn new(address: bool) -> Option<Self> {
        let (clock, available) = native::Clock::with_address(address);
        if !available || address && clock.address_report()[0] == 0 {
            return None;
        }
        Some(Self(clock, DriverStats::default()))
    }

    pub(crate) fn wake(&self) -> Wake {
        self.0.wake()
    }

    pub(crate) fn observe(&mut self) {
        self.0.snapshot()
    }

    pub(crate) fn pause(&mut self, deadline: Instant) -> Result<(), u32> {
        self.0.pause(deadline, &mut self.1).map(|_| ())
    }
}

#[cfg(windows)]
mod native {
    use super::{add, DriverStats, Duration};
    use std::ffi::c_void;
    use std::ptr::null;
    type Handle = *mut c_void;
    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn CreateWaitableTimerExW(
            attributes: *const c_void,
            name: *const u16,
            flags: u32,
            access: u32,
        ) -> Handle;
        fn SetWaitableTimer(
            timer: Handle,
            due: *const i64,
            period: i32,
            callback: *const c_void,
            arg: *const c_void,
            resume: i32,
        ) -> i32;
        fn CreateEventW(
            attributes: *const c_void,
            manual: i32,
            initial: i32,
            name: *const u16,
        ) -> Handle;
        fn SetEvent(event: Handle) -> i32;
        fn WaitForMultipleObjects(
            count: u32,
            handles: *const Handle,
            all: i32,
            timeout_ms: u32,
        ) -> u32;
    }
    use std::{
        os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
        sync::Arc,
    };
    pub struct Clock(Option<(OwnedHandle, Arc<OwnedHandle>)>);
    pub struct Wake(Option<Arc<OwnedHandle>>);
    pub fn interactive() -> bool {
        false
    }
    impl Wake {
        pub fn notify(&self) {
            if let Some(event) = &self.0 {
                // SAFETY: retaining the Arc keeps this event open.
                unsafe {
                    SetEvent(event.as_raw_handle());
                }
            }
        }
    }
    impl Clock {
        pub fn new() -> (Self, bool) {
            // SAFETY: anonymous local auto-reset handles. No inheritance,
            // SYNCHRONIZE | TIMER_MODIFY_STATE. No system timer changes.
            let timer = unsafe { CreateWaitableTimerExW(null(), null(), 2, 0x0010_0002) };
            let event = unsafe { CreateEventW(null(), 0, 0, null()) };
            let owner =
                |h: Handle| (!h.is_null()).then(|| unsafe { OwnedHandle::from_raw_handle(h) });
            let handles = owner(timer).zip(owner(event).map(Arc::new));
            let available = handles.is_some();
            (Self(handles), available)
        }
        pub fn wake(&self) -> Wake {
            Wake(self.0.as_ref().map(|(_, h)| h.clone()))
        }
        pub fn pause(&self, duration: Duration, stats: &mut DriverStats) -> Result<bool, u32> {
            let Some((timer, event)) = &self.0 else {
                return Err(0);
            };
            let handles = [timer.as_raw_handle(), event.as_raw_handle()];
            let relative = super::windows_due(duration);
            add(&mut stats.relative, 1);
            // SAFETY: one relative due time in units of 100 ns. Both
            // handles remain live during this synchronous wait.
            unsafe {
                if SetWaitableTimer(handles[0], &relative, 0, null(), null(), 0) == 0 {
                    return Err(std::io::Error::last_os_error()
                        .raw_os_error()
                        .unwrap_or_default() as u32);
                }
                match WaitForMultipleObjects(2, handles.as_ptr(), 0, 40) {
                    0 => {
                        add(&mut stats.fired, 1);
                        Ok(true)
                    }
                    1 => {
                        add(&mut stats.inputs, 1);
                        Ok(true)
                    }
                    258 => Ok(false), // WAIT_TIMEOUT
                    _ => Err(std::io::Error::last_os_error()
                        .raw_os_error()
                        .unwrap_or_default() as u32),
                }
            }
        }
    }
}

#[cfg(all(
    target_os = "linux",
    target_pointer_width = "64",
    any(target_arch = "aarch64", target_arch = "x86_64")
))]
#[path = "cadence_linux.rs"]
mod native;

#[cfg(not(any(
    target_os = "macos",
    windows,
    all(
        target_os = "linux",
        target_pointer_width = "64",
        any(target_arch = "aarch64", target_arch = "x86_64")
    )
)))]
mod native {
    pub struct Clock;
    pub struct Wake;
    pub fn interactive() -> bool {
        false
    }
    impl Wake {
        pub fn notify(&self) {}
    }
    impl Clock {
        pub fn new() -> (Self, bool) {
            (Self, false)
        }
        pub fn wake(&self) -> Wake {
            Wake
        }
        pub fn pause(
            &self,
            _duration: super::Duration,
            _stats: &mut super::DriverStats,
        ) -> Result<bool, u32> {
            Err(0)
        }
    }
}

#[derive(Clone, Copy, Default, PartialEq, Eq)]
#[repr(u8)]
pub enum Phase {
    #[default]
    Wait,
    Command,
    Frame,
}

mod archive;
mod history;
mod work;

#[derive(Clone, Copy, Default)]
struct GateDelay {
    spacing: Duration,
    late: Duration,
}

impl GateDelay {
    fn measure(delay: Duration, spacing: Duration) -> Self {
        Self {
            spacing: spacing.min(delay),
            late: delay.saturating_sub(spacing),
        }
    }
}

pub struct Meter {
    history: history::History,
    // Difference between the deadline actually returned to the wait loop
    // and the unchanged 25 ms grid. Never used to discount a missed frame.
    spacing: Duration,
    gate_skipped: u64,
    max_gate: Duration,
    record_gate: GateDelay,
    nominal: Duration,
    pub(crate) work: work::Work,
    samples: Histogram,
    worst_phase: Phase,
    phase_late: [u128; 3],
    ticks: u64,
    missed: [u64; 3],
    worst: u128,
    worst_at: u64,
    worst_at_us: u128,
    record_wait: LastWait,
    recent: [u128; 2],
    preceding: [u128; 2],
    following: Option<u128>,
    gap: u128,
    previous: Option<Duration>,
    pub last: Phase,
    pub frame: u128,
    pub command: u128,
    pub replace: u128,
}
impl Default for Meter {
    fn default() -> Self {
        Self {
            history: history::History::default(),
            spacing: Duration::ZERO,
            gate_skipped: 0,
            max_gate: Duration::ZERO,
            record_gate: GateDelay::default(),
            nominal: Duration::ZERO,
            work: work::Work::default(),
            samples: Histogram::default(),
            worst_phase: Phase::Wait,
            phase_late: [0; 3],
            ticks: 0,
            missed: [0; 3],
            worst: 0,
            worst_at: 0,
            worst_at_us: 0,
            record_wait: LastWait::default(),
            recent: [0; 2],
            preceding: [0; 2],
            following: None,
            gap: 0,
            previous: None,
            last: Phase::Wait,
            frame: 0,
            command: 0,
            replace: 0,
        }
    }
}

impl Meter {
    pub(crate) fn new() -> Self {
        Self {
            work: work::Work::configured(),
            ..Self::default()
        }
    }
    /// Return an absolute offset from the render epoch. Only the wait is
    /// paced. Keep measuring all lateness and missed ticks on the original
    /// grid, including when another stall occurs during recovery.
    pub fn next_frame(&mut self, elapsed: Duration, clock: &Pacer) -> Duration {
        let delay = elapsed.saturating_sub(self.nominal);
        let advance = self.start_frame(elapsed, delay, clock);
        self.nominal = self.nominal.saturating_add(advance);
        let target = self.nominal.max(elapsed.saturating_add(MIN_SPACING));
        self.spacing = target.saturating_sub(self.nominal);
        target
    }
    fn start_frame(&mut self, elapsed: Duration, delay: Duration, clock: &Pacer) -> Duration {
        let wait = if self.last == Phase::Wait {
            clock.last_wait
        } else {
            LastWait::default()
        };
        let gate = GateDelay::measure(delay, self.spacing);
        self.max_gate = self.max_gate.max(gate.late);
        if delay >= PERIOD {
            add(&mut self.gate_skipped, periods(gate.late));
            self.history.record(elapsed, delay, gate.spacing, self.last);
            self.work.overrun(self.last, elapsed, delay, wait, gate);
        }
        let previous = self.worst;
        let next = self.observe(elapsed, delay);
        if previous < self.worst {
            self.record_wait = wait;
            self.record_gate = gate;
            self.work.peak(self.worst_phase, self.worst_at_us);
        }
        next
    }
    fn observe(&mut self, elapsed: Duration, delay: Duration) -> Duration {
        add(&mut self.ticks, 1);
        let upper_us = self.samples.record(delay);
        let phase = self.last as usize;
        self.phase_late[phase] = self.phase_late[phase].max(upper_us);
        if upper_us > self.worst {
            self.worst = upper_us;
            self.worst_at = elapsed.as_millis().min(u128::from(u64::MAX)) as u64;
            self.worst_phase = self.last;
            self.worst_at_us = elapsed.as_micros();
            self.preceding = self.recent;
            self.following = None;
        } else if self.worst > 0 && self.following.is_none() {
            self.following = Some(upper_us);
        }
        self.recent = [self.recent[1], upper_us];
        if let Some(prev) = self.previous.replace(elapsed) {
            self.gap = self.gap.max(elapsed.saturating_sub(prev).as_micros());
        }
        add(&mut self.missed[phase], periods(delay));
        self.last = Phase::Frame;
        // Advance by whole periods from the original grid. The returned
        // duration always exceeds the delay unless Duration itself saturates.
        let remainder = Duration::from_nanos((delay.as_nanos() % PERIOD.as_nanos()) as u64);
        delay.saturating_add(PERIOD - remainder)
    }
    fn p99(&self) -> u128 {
        self.samples.p99(self.ticks, self.worst)
    }
    pub fn stats(&self, clock: &Pacer) -> String {
        let [requested, active_rr, rr_error, reset, checks, cpu] = clock.priority_stats();
        let [wait, command, frame] = self.missed;
        let [wait_us, command_us, frame_us] = self.phase_late;
        let wakes = &clock.waits;
        let driver = &clock.driver;
        #[cfg(target_os = "macos")]
        let watch = clock.native.report();
        #[cfg(not(target_os = "macos"))]
        let watch = [0_u64; 7];
        let [enabled, active, error, samples, skips, worst, posted] = watch;
        #[cfg(target_os = "macos")]
        let [origin, uncertainty] = clock.native.origin();
        #[cfg(not(target_os = "macos"))]
        let [origin, uncertainty] = [0_u64; 2];
        #[cfg(target_os = "macos")]
        let [address, faults] = clock.native.address_report();
        #[cfg(not(target_os = "macos"))]
        let [address, faults] = [0_u64; 2];
        format!(concat!(
            "missed={} max_late_us={} p99_late_upper_us={} ticks={} worst_at_ms={} max_frame_gap_us={} ",
            "max_frame_us={} max_command_us={} max_replace_us={} ",
            "skipped_after_wait={} skipped_after_command={} skipped_after_frame={} ",
            "worst_phase={} max_late_after_wait_us={} max_late_after_command_us={} max_late_after_frame_us={} ",
            "wake_due={} wake_early={} wake_channel={} wake_skipped={} max_wake_late_us={} p99_wake_late_upper_us={} ",
            "timer_absolute={} timer_relative={} timer_reused={} timer_interrupts={} timer_inputs={} timer_fired={} timer_pair_max_ns={} timer_segments={} ",
            "watch_enabled={} watch_active={} watch_error={} watch_samples={} watch_skips={} watch_max_us={} watch_posted={} watch_received={} ",
            "address_wait={} address_faults={} mach_origin_us={} mach_span_us={} ",
            "worst_at_us={} prev2_late_us={} prev_late_us={} next_late_us={} next_known={} ",
            "worst_spacing_us={} worst_gate_late_us={} max_gate_late_us={} gate_skipped={} ",
            "worst_wait_kind={} worst_wait_budget_us={} worst_wait_late_us={} ",
            "rr_requested={} rr_active={} rr_error={} rr_restore={} rr_checks={} rr_cpu_us={} ",
            "native_timer={} interactive_qos={} timer_timeouts={} timer_faults={} timer_last_error={}{}"
        ), wait.saturating_add(command).saturating_add(frame), self.worst, self.p99(), self.ticks, self.worst_at, self.gap,
            self.frame,self.command,self.replace,wait,command,frame,
            self.worst_phase as u8,wait_us,command_us,frame_us,
            wakes.due,wakes.early,wakes.channel,wakes.skipped,wakes.worst,wakes.p99(),
            driver.absolute,driver.relative,driver.reused,driver.interrupts,driver.inputs,driver.fired,driver.pair_ns,driver.segments,
            enabled,active,error,samples,skips,worst,posted,driver.notices,
            address, faults, origin, uncertainty, self.worst_at_us, self.preceding[0],
            self.preceding[1], self.following.unwrap_or_default(), u8::from(self.following.is_some()),
            self.record_gate.spacing.as_micros(), self.record_gate.late.as_nanos().div_ceil(1000),
            self.max_gate.as_nanos().div_ceil(1000), self.gate_skipped,
            self.record_wait.reason,self.record_wait.requested,self.record_wait.late, requested, active_rr, rr_error, reset, checks, cpu, u8::from(clock.precise), u8::from(clock.interactive), clock.timer_timeouts, clock.timer_faults, clock.last_fault, self.work.suffix())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn wake_histogram_excludes_early_returns_and_buckets_the_exact_deadline() {
        let deadline = Instant::now() + Duration::from_secs(1);
        let mut w = WakeStats::default();
        for _ in 0..10_000 {
            w.observe(deadline, deadline - Duration::from_nanos(1));
        }
        assert_eq!((w.early, w.due, w.skipped, w.p99()), (10_000, 0, 0, 0));
        w.observe(deadline, deadline);
        for _ in 0..98 {
            w.observe(deadline, deadline + Duration::from_micros(112));
        }
        w.observe(deadline, deadline + PERIOD);
        assert_eq!(
            (w.early, w.due, w.skipped, w.worst, w.p99()),
            (10_000, 100, 1, 25_000, 200)
        );
        w.observe(deadline, deadline + 2 * PERIOD + Duration::from_nanos(1));
        assert_eq!(
            (w.due, w.skipped, w.worst, w.p99()),
            (101, 3, 50_001, 25_000)
        );
        w.observe(deadline, deadline + 2 * PERIOD);
        assert_eq!((w.skipped, w.p99()), (5, 50_001));
    }

    #[test]
    fn exact_period_edges_and_worst_phase_have_independent_maxima() {
        let mut m = Meter::default();
        for (phase, late, advance) in [
            (Phase::Wait, PERIOD - Duration::from_nanos(1), PERIOD),
            (Phase::Command, PERIOD, 2 * PERIOD),
            (Phase::Frame, PERIOD + Duration::from_nanos(1), 2 * PERIOD),
            (Phase::Command, 2 * PERIOD, 3 * PERIOD),
            (Phase::Wait, 2 * PERIOD, 3 * PERIOD),
        ] {
            m.last = phase;
            assert_eq!(m.observe(Duration::from_secs(m.ticks), late), advance);
        }
        assert_eq!(m.missed, [2, 3, 1]);
        assert_eq!(m.phase_late, [50_000, 50_000, 25_001]);
        assert!(m.worst_phase == Phase::Command);
        assert_eq!(m.worst_at, 3000);
        let mut keys = std::collections::HashMap::new();
        let stats = m.stats(&Pacer::new());
        for field in stats.split_ascii_whitespace() {
            let (key, value) = field.split_once('=').unwrap();
            assert!(keys.insert(key, value.parse::<u128>().unwrap()).is_none());
        }
        for (key, value) in [
            ("missed", 6),
            ("ticks", 5),
            ("worst_phase", 1),
            ("max_late_after_wait_us", 50_000),
            ("max_late_after_command_us", 50_000),
            ("max_late_after_frame_us", 25_001),
            ("wake_due", 0),
            ("wake_early", 0),
            ("wake_channel", 0),
            ("wake_skipped", 0),
            ("max_wake_late_us", 0),
            ("p99_wake_late_upper_us", 0),
            ("timer_absolute", 0),
            ("timer_relative", 0),
            ("timer_reused", 0),
            ("timer_interrupts", 0),
            ("timer_inputs", 0),
            ("timer_fired", 0),
            ("timer_pair_max_ns", 0),
            ("timer_segments", 0),
        ] {
            assert_eq!(keys.get(key), Some(&value), "{key}");
        }
    }

    #[test]
    fn a_late_wake_during_recovery_keeps_both_deadlines_and_every_miss() {
        let mut meter = Meter::default();
        let mut clock = Pacer::new();
        let micros = Duration::from_micros;
        for (at, next) in [(0, 25_000), (36_353, 59_353), (70_243, 93_243)] {
            assert_eq!(meter.next_frame(micros(at), &clock), micros(next));
        }
        meter.last = Phase::Wait;
        clock.last_wait = LastWait {
            reason: 1,
            requested: 22_000,
            late: 12_012,
        };
        assert_eq!(meter.next_frame(micros(105_256), &clock), micros(128_256));
        assert_eq!(meter.missed, [1, 0, 0]);
        let line = meter.stats(&clock);
        assert!(line.starts_with("missed=1 max_late_us=30256 "));
        assert!(line.contains("worst_spacing_us=18243 worst_gate_late_us=12013 max_gate_late_us=12013 gate_skipped=0 "));
        assert!(line.contains("worst_wait_late_us=12012 "));
        // A later, smaller grid delay can still be worse against the paced
        // deadline. It must not change the first record or its wait reason.
        meter.last = Phase::Command;
        meter.next_frame(micros(154_000), &clock);
        let next = meter.stats(&clock);
        assert!(next.contains("worst_spacing_us=18243 worst_gate_late_us=12013 max_gate_late_us=25744 gate_skipped=1 "));
        assert_eq!(meter.missed, [1, 1, 0]);
    }

    #[test]
    fn gate_periods_are_counted_before_rounding_and_recovery_is_bounded() {
        let clock = Pacer::new();
        let ns = Duration::from_nanos;
        for (extra, total, paced) in [
            (0, 0, 0),
            (2_000_000, 0, 0),
            (2_000_001, 1, 0),
            (24_999_999, 1, 0),
            (25_000_000, 1, 1),
            (27_000_001, 2, 1),
        ] {
            let mut m = Meter::default();
            m.next_frame(Duration::ZERO, &clock);
            let due = m.next_frame(ns(49_999_999), &clock);
            assert_eq!(due, ns(72_999_999));
            assert_eq!(m.spacing, ns(22_999_999));
            let at = due + ns(extra);
            let next = m.next_frame(at, &clock);
            assert!(next >= at + MIN_SPACING && next <= at + PERIOD);
            assert_eq!(m.missed, [0, 0, total]);
            assert_eq!(m.gate_skipped, paced);
        }
    }

    #[test]
    fn worst_render_keeps_its_neighbors_and_ignores_a_wait_before_a_command() {
        let mut meter = Meter::default();
        let mut clock = Pacer::new();
        clock.last_wait = LastWait {
            reason: 2,
            requested: 17_280,
            late: 318,
        };
        for (n, late) in [5, 7, 400, 19, 15].into_iter().enumerate() {
            meter.last = Phase::Wait;
            let delay = Duration::from_micros(late);
            meter.start_frame(PERIOD * (n as u32) + delay, delay, &clock);
        }
        assert_eq!(meter.worst_at_us, 50_400);
        assert_eq!(meter.preceding, [5, 7]);
        assert_eq!(meter.following, Some(19));
        assert_eq!(
            (
                meter.record_wait.reason,
                meter.record_wait.requested,
                meter.record_wait.late
            ),
            (2, 17_280, 318)
        );
        meter.last = Phase::Command;
        meter.start_frame(PERIOD * 6, PERIOD, &clock);
        assert_eq!(meter.record_wait.reason, 0);
        assert_eq!(meter.preceding, [19, 15]);
        assert_eq!(meter.following, None);
        meter.start_frame(PERIOD * 7, Duration::ZERO, &clock);
        assert_eq!(meter.following, Some(0));
    }

    #[test]
    fn counters_quantiles_and_stalls_saturate_instead_of_wrapping() {
        let mut meter = Meter {
            ticks: u64::MAX,
            missed: [u64::MAX; 3],
            ..Meter::default()
        };
        meter.samples.0[251] = u64::MAX;
        assert_eq!(meter.observe(Duration::MAX, Duration::MAX), Duration::MAX);
        assert_eq!(meter.ticks, u64::MAX);
        assert_eq!(meter.samples.0[251], u64::MAX);
        assert_eq!(meter.worst_at, u64::MAX);
        assert_eq!(meter.missed, [u64::MAX; 3]);
        assert_eq!(meter.p99(), Duration::MAX.as_nanos().div_ceil(1000));
        let mut clock = Pacer::new();
        let now = Instant::now();
        clock.timer_timeouts = u64::MAX;
        clock.timer_faults = u64::MAX;
        assert!(clock.woke(Ok(false), now));
        assert!(!clock.woke(Err(99), now));
        assert_eq!(
            (clock.timer_timeouts, clock.timer_faults),
            (u64::MAX, u64::MAX)
        );
        assert!(meter
            .stats(&clock)
            .starts_with(&format!("missed={} ", u64::MAX)));
    }

    #[test]
    fn system_sleep_never_produces_a_burst_on_resume() {
        // QPC includes suspend time. Uptime clocks do not. In either case
        // there is exactly one due frame and a strictly future next deadline.
        let start = Instant::now();
        for (gap, skipped, left) in [
            (Duration::ZERO, 0, PERIOD),
            (Duration::from_secs(6 * 3600), 864_000, PERIOD),
            (
                Duration::from_millis(21_600_017),
                864_000,
                Duration::from_millis(8),
            ),
        ] {
            let mut meter = Meter::default();
            let mut wakes = WakeStats::default();
            let deadline = start + meter.observe(Duration::ZERO, Duration::ZERO);
            let resumed = deadline + gap;
            wakes.observe(deadline, resumed);
            meter.last = Phase::Wait;
            let next = deadline + meter.observe(resumed - start, resumed - deadline);
            assert_eq!(next.checked_duration_since(resumed), Some(left));
            assert_eq!(meter.missed, [skipped, 0, 0]);
            assert_eq!((meter.ticks, wakes.due, wakes.skipped), (2, 1, skipped));
            assert_eq!(meter.observe(next - start, Duration::ZERO), PERIOD);
            assert_eq!(meter.missed, [skipped, 0, 0]);
        }
    }

    #[test]
    fn windows_wait_units_are_strictly_negative_and_rounded_up() {
        for (ns, ticks) in [
            (0, -1),
            (1, -1),
            (99, -1),
            (100, -1),
            (101, -2),
            (25_000_000, -250_000),
        ] {
            assert_eq!(windows_due(Duration::from_nanos(ns)), ticks);
        }
        assert_eq!(windows_due(Duration::MAX), -i64::MAX);
    }

    #[test]
    fn already_queued_commands_and_past_deadlines_do_not_look_like_sleeps() {
        let mut clock = Pacer::new();
        let (tx, rx) = std::sync::mpsc::channel();
        tx.send(1).unwrap();
        assert_eq!(
            clock.wait(&rx, Instant::now()),
            Err(RecvTimeoutError::Timeout)
        );
        if clock.precise {
            assert_eq!(
                clock.wait(&rx, Instant::now() + Duration::from_secs(1)),
                Ok(1)
            );
            assert_eq!(
                (clock.waits.early, clock.waits.due, clock.waits.channel),
                (0, 0, 0)
            );
        } else {
            assert_eq!(rx.try_recv(), Ok(1));
        }
        clock.precise = false;
        tx.send(2).unwrap();
        assert_eq!(
            clock.wait(&rx, Instant::now() + Duration::from_secs(1)),
            Ok(2)
        );
        assert_eq!(
            (clock.waits.early, clock.waits.due, clock.waits.channel),
            (1, 0, 1)
        );
    }

    #[test]
    fn long_stalls_skip_without_catchup_or_drift() {
        let mut meter = Meter::default();
        for n in 0..99 {
            assert_eq!(
                meter.observe(PERIOD * n, Duration::from_micros(400)),
                PERIOD
            );
        }
        meter.last = Phase::Wait;
        let late = Duration::from_micros(56_777);
        assert_eq!(meter.observe(PERIOD * 99 + late, late), PERIOD * 3);
        assert_eq!(
            (meter.worst, meter.worst_at, meter.gap),
            (56_777, 2531, 81_777)
        );
        assert_eq!(meter.missed, [2, 0, 0]);
        assert_eq!(meter.p99(), 400);
        meter.last = Phase::Command;
        assert_eq!(meter.observe(PERIOD * 103, PERIOD), PERIOD * 2);
        assert_eq!(meter.p99(), 25_000);
        assert_eq!(meter.observe(PERIOD * 106, PERIOD * 2), PERIOD * 3);
        assert_eq!(meter.missed, [2, 1, 2]);
        assert_eq!(meter.p99(), 56_777);
    }
    #[test]
    fn quantiles_round_up_submicrosecond_jitter() {
        let mut m = Meter::default();
        assert_eq!(m.p99(), 0);
        m.observe(Duration::ZERO, Duration::from_nanos(1));
        assert_eq!(m.p99(), 100);
        m.observe(PERIOD, Duration::from_nanos(100_001));
        assert_eq!(m.p99(), 200);
    }
    #[test]
    fn timeout_and_error_have_different_recovery_paths() {
        let now = Instant::now();
        let mut c = Pacer::new();
        c.precise = true;
        assert!(c.woke(Ok(false), now));
        assert!(c.ready(now));
        assert_eq!((c.timer_timeouts, c.timer_faults), (1, 0));
        assert!(!c.woke(Err(22), now));
        assert!(!c.ready(now + Duration::from_millis(999)));
        assert!(c.ready(now + Duration::from_secs(1)));
        assert!(c.woke(Ok(true), now + Duration::from_secs(1)));
        assert_eq!((c.timer_timeouts, c.timer_faults, c.last_fault), (1, 1, 22));
        assert!(Meter::default().stats(&c).contains(
            "watch_enabled=0 watch_active=0 watch_error=0 watch_samples=0 watch_skips=0 watch_max_us=0 watch_posted=0 watch_received=0 "
        ));
        assert!(Meter::default()
            .stats(&c)
            .ends_with("timer_timeouts=1 timer_faults=1 timer_last_error=22"));
    }
    #[test]
    fn command_interrupts_a_pending_wait_without_losing_input() {
        let mut clock = Pacer::new();
        let (tx, rx) = std::sync::mpsc::sync_channel(8);
        let notify = clock.wake();
        let worker = std::thread::spawn(move || {
            for value in 0..80 {
                if value % 8 == 0 {
                    std::thread::sleep(Duration::from_millis(1));
                }
                tx.send(value).unwrap();
                notify.notify();
            }
        });
        let deadline = Instant::now() + Duration::from_secs(2);
        for value in 0..80 {
            loop {
                assert!(Instant::now() < deadline);
                match clock.wait(&rx, deadline) {
                    Ok(n) => {
                        assert_eq!(n, value);
                        break;
                    }
                    Err(RecvTimeoutError::Timeout) => continue,
                    Err(RecvTimeoutError::Disconnected) => panic!("canal fermé"),
                }
            }
        }
        worker.join().unwrap();
    }
    #[test]
    fn windows_waits_keep_a_short_final_slice_and_never_extend_a_deadline() {
        for us in [
            0, 1, 250, 3_999, 4_000, 4_001, 8_333, 10_000, 12_000, 12_001, 25_000, 80_000, 250_000,
        ] {
            let mut left = Duration::from_micros(us);
            let mut count = 0;
            while !left.is_zero() {
                let part = windows_slice(left);
                assert!(!part.is_zero() && part <= left);
                if left <= Duration::from_millis(12) {
                    assert!(part <= Duration::from_millis(4));
                }
                left -= part;
                count += 1;
                assert!(count <= 8);
            }
        }
        assert_eq!(windows_slice(Duration::ZERO), Duration::ZERO);
        assert!(windows_slice(Duration::MAX) < Duration::MAX);
    }

    #[test]
    fn waits_preserve_input_and_terminate_on_disconnect() {
        let mut clock = Pacer::new();
        let (tx, rx) = std::sync::mpsc::channel();
        tx.send(1).unwrap();
        let deadline = Instant::now() + Duration::from_secs(1);
        assert_eq!(clock.wait(&rx, deadline), Ok(1));
        drop(tx);
        assert_eq!(
            clock.wait(&rx, deadline),
            Err(RecvTimeoutError::Disconnected)
        );
        assert_eq!(
            clock.wait(&rx, Instant::now()),
            Err(RecvTimeoutError::Timeout)
        );
    }
}
