//! One native wait per running MIDI transport. No polling while disarmed.
//! The notification is a hint to reread state and may be coalesced.
#[cfg(test)]
#[path = "timer_lab.rs"]
mod lab;
use super::Result;
use crate::cadence::{Pacer, Wake};
use std::{
    sync::{mpsc, Arc, Mutex},
    thread,
    time::Instant,
};

pub(super) struct Worker {
    sender: mpsc::SyncSender<()>,
    wake: Wake,
    #[cfg(all(test, target_os = "macos"))]
    gate: Option<Arc<crate::cadence::mach_lab::Gate>>,
    join: thread::JoinHandle<()>,
}

impl Worker {
    pub(super) fn spawn<T: Send + 'static>(
        name: &'static str,
        shared: Arc<Mutex<T>>,
        poll: fn(&mut T) -> Option<Instant>,
    ) -> Result<Self> {
        let (sender, receiver) = mpsc::sync_channel(1);
        let mut pacer = Pacer::new();
        let wake = pacer.wake();
        #[cfg(all(test, target_os = "macos"))]
        let mut offers = crate::cadence::mach_lab::take(name);
        #[cfg(all(test, target_os = "macos"))]
        let gate = crate::cadence::mach_lab::Gate::for_memory(offers.period);
        #[cfg(all(test, target_os = "macos"))]
        let sleeper = gate.clone();
        let join = thread::Builder::new()
            .name(name.into())
            .spawn(move || {
                pacer.activate();
                #[cfg(test)]
                let mut trace = lab::Trace::start(name);
                #[cfg(all(test, target_os = "macos"))]
                let mut trial: Option<crate::cadence::mach_lab::Trial> = None;
                #[cfg(all(test, target_os = "macos"))]
                let mut reports = crate::cadence::mach_lab::Reports::default();
                loop {
                    let next = {
                        let Ok(mut transport) = shared.lock() else {
                            return;
                        };
                        #[cfg(test)]
                        trace.acquired();
                        poll(&mut transport)
                    };
                    #[cfg(test)]
                    trace.finish(&pacer);
                    #[cfg(all(test, target_os = "macos"))]
                    if trial.as_mut().is_some_and(|g| !g.check()) {
                        offers = Default::default();
                    }
                    match next {
                        None => {
                            #[cfg(all(test, target_os = "macos"))]
                            if trial.take().is_some_and(|g| !reports.retire(g)) {
                                offers = Default::default();
                            }
                            if receiver.recv().is_err() {
                                break;
                            }
                        }
                        Some(at) => {
                            #[cfg(all(test, target_os = "macos"))]
                            let result = {
                                if trial.is_none() {
                                    trial = crate::cadence::mach_lab::Trial::request(
                                        "sender",
                                        offers.next(),
                                    );
                                }
                                if let Some(ref g) = sleeper {
                                    g.wait(&mut pacer, &receiver, at)
                                } else {
                                    pacer.wait(&receiver, at)
                                }
                            };
                            #[cfg(not(all(test, target_os = "macos")))]
                            let result = pacer.wait(&receiver, at);
                            #[cfg(test)]
                            trace.returned(at, result.is_ok());
                            if let Err(mpsc::RecvTimeoutError::Disconnected) = result {
                                break;
                            }
                        }
                    }
                }
                #[cfg(all(test, target_os = "macos"))]
                drop(trial);
                #[cfg(test)]
                trace.print();
                #[cfg(all(test, target_os = "macos"))]
                if pacer.priority_stats()[0] != 0 {
                    eprintln!("MIDI timer {name} RR {:?}", pacer.priority_stats());
                }
            })
            .map_err(|_| "horloge MIDI indisponible")?;
        Ok(Self {
            sender,
            wake,
            join,
            #[cfg(all(test, target_os = "macos"))]
            gate,
        })
    }

    pub(super) fn kick(&self) {
        #[cfg(all(test, feature = "mtc-lab"))]
        use super::mtc::phase::{mark, Edge};
        #[cfg(all(test, feature = "mtc-lab"))]
        mark(Edge::Try);
        let _ = self.sender.try_send(());
        #[cfg(all(test, feature = "mtc-lab"))]
        mark(Edge::Tried);
        #[cfg(all(test, target_os = "macos"))]
        if let Some(ref g) = self.gate {
            #[cfg(all(test, feature = "mtc-lab"))]
            mark(Edge::Gate);
            g.notify();
            #[cfg(all(test, feature = "mtc-lab"))]
            mark(Edge::Gated);
        }
        #[cfg(all(test, feature = "mtc-lab"))]
        mark(Edge::Wake);
        self.wake.notify();
        #[cfg(all(test, feature = "mtc-lab"))]
        mark(Edge::Woke);
    }

    pub(super) fn finish(self) {
        drop(self.sender);
        #[cfg(all(test, target_os = "macos"))]
        if let Some(ref g) = self.gate {
            g.notify();
        }
        self.wake.notify();
        let _ = self.join.join();
    }
}

// Run only the actual first-poll handshake. The test owns all subsequent
// reads, so it can place several kicks before the same wake deterministically.
// No activation, priority request or background sleep.
#[cfg(test)]
impl Worker {
    pub(super) fn stepped(
        first: impl FnOnce() + Send + 'static,
    ) -> (Self, Pacer, mpsc::Receiver<()>) {
        let (sender, receiver) = mpsc::sync_channel(1);
        let pacer = Pacer::new();
        let worker = Self {
            sender,
            wake: pacer.wake(),
            #[cfg(target_os = "macos")]
            gate: None,
            join: thread::spawn(first),
        };
        (worker, pacer, receiver)
    }
}
