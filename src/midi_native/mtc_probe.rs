//! In-memory quarter-frame target. Only the optional MTC test build links
//! this module. The regular FIFO, worker, lease and age checks are unchanged.
//! There is no endpoint string, enumeration or platform device in this path.
use super::{worker::Sender, Output, CAPACITY};
use std::{
    io,
    sync::mpsc::{sync_channel, Receiver, SyncSender, TrySendError},
    time::Instant,
};

#[derive(Debug, Clone, Copy)]
pub struct Delivery {
    pub at: Instant,
    pub bytes: [u8; 2],
}

#[cfg(target_os = "macos")]
use super::trial;
#[cfg(target_os = "macos")]
use std::time::Duration;

struct Probe {
    tx: SyncSender<Delivery>,
    #[cfg(target_os = "macos")]
    guard: Option<(trial::Trial, Instant)>,
}
impl Probe {
    fn ordinary(tx: SyncSender<Delivery>) -> Self {
        Self {
            tx,
            #[cfg(target_os = "macos")]
            guard: None,
        }
    }
}

impl Sender for Probe {
    #[cfg(target_os = "macos")]
    fn mtc_lab_step(&mut self) -> io::Result<()> {
        if let Some((guard, until)) = &mut self.guard {
            if Instant::now() >= *until || !guard.check() {
                guard.release().map_err(io::Error::other)?;
                return Err(io::ErrorKind::TimedOut.into());
            }
        }
        Ok(())
    }

    #[cfg(target_os = "macos")]
    fn mtc_lab_idle(&mut self, health: Instant) -> Option<Duration> {
        let (_, end) = self.guard.as_ref()?;
        let limit = (*end).min(health + Duration::from_millis(250));
        Some(Duration::from_millis(2).min(limit.saturating_duration_since(Instant::now())))
    }
    fn write_quarter(&mut self, bytes: &[u8; 2]) -> io::Result<()> {
        let at = Instant::now();
        self.tx
            .try_send(Delivery { at, bytes: *bytes })
            .map_err(|e| {
                io::Error::from(match e {
                    TrySendError::Full(_) => io::ErrorKind::WouldBlock,
                    TrySendError::Disconnected(_) => io::ErrorKind::BrokenPipe,
                })
            })
    }
    fn write(&mut self, _: &[u8]) -> io::Result<()> {
        Err(io::ErrorKind::Unsupported.into())
    }
    fn close(self) -> io::Result<()> {
        #[cfg(target_os = "macos")]
        if let Some((mut trial, _)) = self.guard {
            return trial.release().map_err(io::Error::other);
        }
        Ok(())
    }
}

pub fn open() -> io::Result<(Output, Receiver<Delivery>)> {
    let (tx, rx) = sync_channel(CAPACITY);
    let port = Output::with_id(None, move || Ok(Probe::ordinary(tx)))?;
    Ok((port, rx))
}

#[cfg(target_os = "macos")]
fn trial_allowed(
    stack: Option<&str>,
    semaphore: Option<&str>,
    mode: Option<&str>,
    other_policy: bool,
    period: Duration,
    window: Duration,
) -> bool {
    stack == Some("guarded")
        && semaphore == Some("memory")
        && matches!(mode, Some("sender" | "paired"))
        && !other_policy
        && (Duration::from_secs(10)..=Duration::from_secs(3600)).contains(&window)
        && matches!(
            period.as_nanos(),
            10_416_667 | 10_000_000 | 8_341_667 | 8_333_334
        )
}

/// Activate only on the virtual port's own worker, never on the caller,
/// an existing output, or the physical MIDI backends. The local guard
/// must report restoration even when the worker exits through an error.
#[cfg(target_os = "macos")]
pub fn open_trial(period: Duration, window: Duration) -> io::Result<(Output, Receiver<Delivery>)> {
    use std::env;
    if !trial_allowed(
        env::var("LANTERNE_MTC_STACK").ok().as_deref(),
        env::var("LANTERNE_MTC_SEM").ok().as_deref(),
        env::var("LANTERNE_MTC_MACH").ok().as_deref(),
        env::var_os("LANTERNE_LAB_RR37").is_some(),
        period,
        window,
    ) {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let begin = Instant::now();
    let until = begin + window + Duration::from_secs(4);
    let (tx, rx) = sync_channel(CAPACITY);
    let port = Output::with_id(None, move || {
        if begin.elapsed() >= Duration::from_secs(3) {
            return Err(io::ErrorKind::TimedOut.into());
        }
        let mut guard = trial::Trial::begin("driver", period).map_err(io::Error::other)?;
        if !guard.check() {
            guard.release().map_err(io::Error::other)?;
            return Err(io::Error::other("essai MIDI indisponible"));
        }
        Ok(Probe {
            tx,
            guard: Some((guard, until)),
        })
    })?;
    Ok((port, rx))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    #[cfg(target_os = "macos")]
    fn trial_requires_all_opt_ins_and_a_supported_rate_and_window() {
        let stack = Some("guarded");
        let sem = Some("memory");
        let pair = Some("paired");
        let p = Duration::from_nanos(8_341_667);
        let w = Duration::from_secs(10);
        for ns in [10_416_667, 10_000_000, 8_341_667, 8_333_334] {
            for duration in [w, Duration::from_secs(3600)] {
                for m in [pair, Some("sender")] {
                    assert!(trial_allowed(
                        stack,
                        sem,
                        m,
                        false,
                        Duration::from_nanos(ns),
                        duration
                    ));
                }
            }
            assert!(!trial_allowed(
                stack,
                sem,
                pair,
                false,
                Duration::from_nanos(ns - 1),
                w
            ));
        }
        for bad in [None, Some(""), Some("other")] {
            assert!(!trial_allowed(bad, sem, pair, false, p, w));
            assert!(!trial_allowed(stack, bad, pair, false, p, w));
            assert!(!trial_allowed(stack, sem, bad, false, p, w));
        }
        assert!(!trial_allowed(stack, sem, pair, true, p, w));
        for len in [
            w - Duration::from_nanos(1),
            Duration::from_secs(3600) + Duration::from_nanos(1),
        ] {
            assert!(!trial_allowed(stack, sem, pair, false, p, len));
        }
    }

    #[test]
    fn no_device_fallback_or_overwrite_on_full_or_closed_sink() {
        let (tx, rx) = sync_channel(1);
        let mut probe = Probe::ordinary(tx);
        let bytes = [0xf1, 2];
        let first = Instant::now();
        probe.write_quarter(&bytes).unwrap();
        assert_eq!(
            probe.write_quarter(&[0xf1, 16]).unwrap_err().kind(),
            io::ErrorKind::WouldBlock
        );
        let seen = rx.try_recv().unwrap();
        assert!((first..=Instant::now()).contains(&seen.at));
        assert_eq!(seen.bytes, bytes);
        assert_eq!(
            probe.write_clock().unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );
        drop(rx);
        assert_eq!(
            probe.write_quarter(&bytes).unwrap_err().kind(),
            io::ErrorKind::BrokenPipe
        );
        probe.close().unwrap();
    }
}
