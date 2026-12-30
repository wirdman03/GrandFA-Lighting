//! A requested undo may involve replaying the entire show. Keep that work
//! away from both live queues. Publication remains an explicit editor action.
use super::{history::serial, Editor, Reply, Session};
use std::{
    sync::{mpsc, Arc, Mutex},
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

const LIFETIME: Duration = Duration::from_secs(120);
const STALE: &str = "préparation absente, périmée ou spectacle modifié";
const WAIT: &str = "attendre la fin de la préparation et relire le résultat";
const BAD: &str = "préparation d’historique mal formée";
const FAILED: &str = "reconstruction de l’historique impossible";

#[derive(Default)]
pub(super) struct Stage(Option<Job>);

#[derive(Clone, Copy)]
struct Target {
    revision: u64,
    redo: bool,
    count: u32,
}

impl Target {
    fn op(self) -> &'static str {
        if self.redo {
            "REDO"
        } else {
            "UNDO"
        }
    }
}

struct Job {
    ticket: u64,
    target: Target,
    until: Instant,
    reviewed: bool,
    // The worker owns the expensive destruction of an unused candidate.
    // Dropping the sole sender cancels in-flight replay or wakes a ready worker.
    hold: Option<mpsc::Sender<()>>,
    candidate: Arc<Mutex<Option<Box<Session>>>>,
    handle: JoinHandle<()>,
}

impl Job {
    fn report(&self, tag: u64) -> String {
        let target = self.target;
        let state = if self.reviewed { "READY" } else { "BUILDING" };
        format!(
            "HISTORY #{tag} PLAN ticket={} state={state} op={} revision={} count={}",
            self.ticket,
            target.op(),
            target.revision,
            target.count
        )
    }
}

impl Stage {
    pub(super) fn invalidate(&mut self, revision: u64) {
        if let Some(job) = &mut self.0 {
            if job.target.revision != revision || Instant::now() >= job.until {
                job.hold.take();
            }
            if job.hold.is_none() && job.handle.is_finished() {
                self.0 = None;
            }
        }
    }

    fn available(&self) -> Result<(), String> {
        if self.0.is_some() {
            Err("une préparation existe ou se termine, attendre ou l’abandonner".into())
        } else {
            Ok(())
        }
    }

    fn start(
        &mut self,
        target: Target,
        tag: u64,
        lifetime: Duration,
        build: impl FnOnce(&dyn Fn() -> bool) -> Result<Session, String> + Send + 'static,
    ) -> Reply {
        self.available()?;
        let ticket = serial();
        let until = Instant::now() + lifetime;
        let (hold, cancel) = mpsc::channel();
        let candidate = Arc::new(Mutex::new(None));
        let slot = Arc::clone(&candidate);
        let handle = thread::Builder::new()
            .name("history-replay".into())
            .spawn(move || {
                let live = || {
                    Instant::now() < until
                        && matches!(cancel.try_recv(), Err(mpsc::TryRecvError::Empty))
                };
                let Ok(session) = build(&live) else { return };
                if !live() {
                    return;
                }
                let ready = Box::new(session);
                if let Ok(mut guard) = slot.lock() {
                    *guard = Some(ready);
                } else {
                    return;
                }
                // Even when no more commands arrive, an unclaimed show expires.
                let _ = cancel.recv_timeout(until.saturating_duration_since(Instant::now()));
                let unused = slot.lock().ok().and_then(|mut value| value.take());
                drop(unused);
            })
            .map_err(|_| FAILED)?;
        let job = Job {
            ticket,
            target,
            until,
            reviewed: false,
            hold: Some(hold),
            candidate,
            handle,
        };
        let response = job.report(tag);
        self.0 = Some(job);
        Ok(response)
    }

    fn find(&mut self, revision: u64, ticket: u64) -> Result<&mut Job, String> {
        self.invalidate(revision);
        self.0
            .as_mut()
            .filter(|job| job.ticket == ticket && job.hold.is_some())
            .ok_or_else(|| STALE.into())
    }

    fn poll(&mut self, revision: u64, ticket: u64, tag: u64) -> Reply {
        let job = self.find(revision, ticket)?;
        if job.handle.is_finished() {
            self.0 = None;
            return Err(FAILED.into());
        }
        job.reviewed = job.candidate.lock().map_err(|_| FAILED)?.is_some();
        if Instant::now() >= job.until {
            job.hold.take();
            return Err(STALE.into());
        }
        Ok(job.report(tag))
    }

    fn claim(&mut self, revision: u64, ticket: u64) -> Result<(Target, Box<Session>), String> {
        let job = self.find(revision, ticket)?;
        if !job.reviewed {
            return Err(WAIT.into());
        }
        let mut guard = job.candidate.lock().map_err(|_| FAILED)?;
        if Instant::now() >= job.until {
            return Err(STALE.into());
        }
        let next = guard.take().ok_or(STALE)?;
        let target = job.target;
        drop(guard);
        // A failed swap must not leave a candidate that can be silently retried.
        self.0 = None;
        Ok((target, next))
    }
}

fn number(text: &str) -> Result<u64, &'static str> {
    if text.len() > 20
        || !text.bytes().all(|c| c.is_ascii_digit())
        || (text.len() > 1 && text.starts_with('0'))
    {
        return Err(BAD);
    }
    text.parse().map_err(|_| BAD)
}

impl Editor {
    pub(super) fn stage_request(&mut self, words: &[&str], tag: u64) -> Reply {
        let revision = self.revision;
        match words {
            ["PREPARE", op @ ("UNDO" | "REDO"), rev, count] => {
                if number(rev)? != revision {
                    return Err(STALE.into());
                }
                self.history_stage.available()?;
                let count = u32::try_from(number(count)?).map_err(|_| BAD)?;
                let target = Target {
                    revision,
                    redo: *op == "REDO",
                    count,
                };
                let replay = self.journal.replay_plan(target.redo, count as usize)?;
                self.history_stage
                    .start(target, tag, LIFETIME, move |keep| replay.build(keep))
            }
            ["POLL", rev, ticket] if number(rev)? == revision => {
                self.history_stage.poll(revision, number(ticket)?, tag)
            }
            ["COMMIT", rev, ticket] if number(rev)? == revision => {
                let (target, next) = self.history_stage.claim(revision, number(ticket)?)?;
                let result = self.replace(*next, true)?;
                Ok(format!(
                    "{} HISTORY #{tag} count={} {result}",
                    target.op(),
                    target.count
                ))
            }
            ["POLL" | "COMMIT", _, _] => Err(STALE.into()),
            ["CANCEL", ticket] => {
                let ticket = number(ticket)?;
                self.history_stage.find(revision, ticket)?.hold.take();
                Ok(format!("HISTORY #{tag} CANCEL ticket={ticket}"))
            }
            _ => Err(BAD.into()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::control::test_editor::exercise;
    use std::sync::mpsc::sync_channel;

    fn ok(e: &mut Editor, line: &str) -> String {
        let value = e.line(line).unwrap();
        assert!(value.starts_with("OK "), "{line}: {value}");
        value
    }

    fn refuse(e: &mut Editor, line: &str) {
        let before = e.revision;
        let value = e.line(line).unwrap();
        assert!(value.starts_with("ERR HISTORY #"), "{line}: {value}");
        assert_eq!(before, e.revision);
    }

    fn show(e: &mut Editor) {
        for line in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 32000",
            "STORE 1 0",
            "CLEAR",
            "SELECT 1",
        ] {
            ok(e, line);
        }
    }

    fn until(mut ready: impl FnMut() -> bool) {
        let limit = Instant::now() + Duration::from_secs(4);
        while !ready() {
            assert!(Instant::now() < limit, "attente de la relecture");
            thread::yield_now();
        }
    }

    fn request(e: &mut Editor, redo: bool) -> (u64, u64) {
        let op = if redo { "REDO" } else { "UNDO" };
        let rev = e.revision;
        let line = ok(e, &format!("HISTORY PREPARE {op} {rev} 1 1"));
        let ticket = e.history_stage.0.as_ref().unwrap().ticket;
        assert_eq!(
            line,
            format!(
                "OK HISTORY #1 PLAN ticket={ticket} state=BUILDING op={op} revision={rev} count=1"
            )
        );
        (rev, ticket)
    }

    fn review(e: &mut Editor, rev: u64, ticket: u64) {
        let read = format!("HISTORY POLL {rev} {ticket} 3");
        until(|| ok(e, &read).contains(" state=READY "));
    }

    #[test]
    fn playback_works_with_worker_stopped_and_commit_needs_a_ready_read() {
        exercise(|e, _| {
            show(e);
            let rev = e.revision;
            let frozen = e.journal.replay_plan(false, 1).unwrap();
            let expected = e.journal.prepare(false).unwrap().encode();
            let (entered, inside) = sync_channel(0);
            let (free, blocked) = sync_channel(0);
            let target = Target {
                revision: rev,
                redo: false,
                count: 1,
            };
            e.history_stage
                .start(target, 13, LIFETIME, move |keep| {
                    entered.send(()).unwrap();
                    blocked.recv_timeout(Duration::from_secs(5)).unwrap();
                    frozen.build(keep)
                })
                .unwrap();
            inside.recv_timeout(Duration::from_secs(4)).unwrap();
            let ticket = e.history_stage.0.as_ref().unwrap().ticket;
            let commit = format!("HISTORY COMMIT {rev} {ticket} 5");
            refuse(e, &commit);
            refuse(e, &format!("HISTORY PREPARE UNDO {rev} 1 11"));
            assert!(ok(e, &format!("HISTORY POLL {rev} {ticket} 2")).contains("state=BUILDING"));
            for cmd in ["GO 1", "STOP ALL", "GO 1", "STATUS", "HISTORY PAST 0 13"] {
                ok(e, cmd);
            }
            assert_eq!(e.revision, rev);
            free.send(()).unwrap();
            until(|| {
                e.history_stage
                    .0
                    .as_ref()
                    .unwrap()
                    .candidate
                    .lock()
                    .unwrap()
                    .is_some()
            });
            // The worker has finished, but the desk has not seen READY.
            refuse(e, &commit);
            review(e, rev, ticket);
            refuse(e, &format!("HISTORY COMMIT {rev} {} 5", ticket + 1));
            refuse(e, &format!("HISTORY COMMIT {} {ticket} 6", rev - 1));
            assert!(ok(e, &commit).starts_with("OK UNDO HISTORY #5 count=1 "));
            assert_eq!(e.journal.encode(), expected);
            assert_eq!(e.revision, rev + 1);
            refuse(e, &commit);
            let (r, t) = request(e, true);
            review(e, r, t);
            assert!(ok(e, &format!("HISTORY COMMIT {r} {t} 8"))
                .starts_with("OK REDO HISTORY #8 count=1 "));
            assert_eq!(e.journal.counts(), (6, 0));
        });
    }

    #[test]
    fn a_new_revision_retires_the_old_ticket_even_if_undo_returns_to_the_same_content() {
        exercise(|e, _| {
            show(e);
            let old = e.journal.encode();
            let (r, t) = request(e, false);
            review(e, r, t);
            ok(e, "SET DIM 1000");
            ok(e, "UNDO");
            assert_eq!(e.journal.encode(), old);
            for cmd in [
                format!("HISTORY POLL {r} {t} 6"),
                format!("HISTORY COMMIT {r} {t} 7"),
                format!("HISTORY COMMIT {} {t} 8", e.revision),
                format!("HISTORY CANCEL {t} 9"),
            ] {
                refuse(e, &cmd);
            }
            assert_eq!(e.journal.counts(), (6, 1));
        });
    }

    #[test]
    fn cancel_signals_the_replay_and_a_second_worker_cannot_overlap_it() {
        exercise(|e, _| {
            show(e);
            let revision = e.revision;
            let target = Target {
                revision,
                redo: false,
                count: 1,
            };
            let (started, inside) = sync_channel(0);
            let (resume, blocked) = sync_channel(0);
            let (report, stopped) = sync_channel(1);
            e.history_stage
                .start(target, 17, LIFETIME, move |keep| {
                    started.send(()).unwrap();
                    blocked.recv_timeout(Duration::from_secs(4)).unwrap();
                    report.send(!keep()).unwrap();
                    Err("arrêt volontaire".into())
                })
                .unwrap();
            inside.recv_timeout(Duration::from_secs(4)).unwrap();
            let ticket = e.history_stage.0.as_ref().unwrap().ticket;
            refuse(e, &format!("HISTORY CANCEL {} 17", ticket + 1));
            let cancel = format!("HISTORY CANCEL {ticket} 19");
            assert_eq!(
                ok(e, &cancel),
                format!("OK HISTORY #19 CANCEL ticket={ticket}")
            );
            refuse(e, &cancel);
            refuse(e, &format!("HISTORY PREPARE UNDO {revision} 1 2"));
            resume.send(()).unwrap();
            assert!(stopped.recv_timeout(Duration::from_secs(4)).unwrap());
            until(|| {
                e.history_stage.invalidate(revision);
                e.history_stage.0.is_none()
            });
            let (r, t) = request(e, false);
            review(e, r, t);
            ok(e, &format!("HISTORY CANCEL {t} 21"));
            refuse(e, &format!("HISTORY COMMIT {r} {t} 23"));
        });
    }

    #[test]
    fn abandoned_or_failed_candidates_never_publish() {
        exercise(|e, _| {
            show(e);
            let revision = e.revision;
            let target = Target {
                revision,
                redo: false,
                count: 1,
            };
            for fail in [false, true] {
                let lifetime = if fail {
                    LIFETIME
                } else {
                    Duration::from_millis(80)
                };
                e.history_stage
                    .start(target, 1, lifetime, move |_| {
                        if fail {
                            Err("problème".into())
                        } else {
                            Ok(Session::default())
                        }
                    })
                    .unwrap();
                let job = e.history_stage.0.as_ref().unwrap();
                let ticket = job.ticket;
                // No polling by the editor. The worker must release on its own.
                until(|| job.handle.is_finished());
                assert!(job.candidate.lock().unwrap().is_none());
                refuse(e, &format!("HISTORY POLL {revision} {ticket} 88"));
                refuse(e, &format!("HISTORY COMMIT {revision} {ticket} 98"));
                assert_eq!(e.journal.counts(), (6, 0));
            }
        });
    }

    #[test]
    fn malformed_preparation_does_not_reserve_a_slot() {
        exercise(|e, _| {
            show(e);
            for raw in [
                "PREPARE UNDO 6 0 1",
                "PREPARE UNDO 6 7 1",
                "PREPARE REDO 6 1 1",
                "PREPARE UNDO 5 1 1",
                "PREPARE UNDO 06 1 1",
                "PREPARE UNDO 6 +1 1",
                "PREPARE UNDO 6 1 0",
                "PREPARE UNDO 6 1 01",
                "PREPARE UNDO 6 4294967296 2",
                "PREPARE UNDO 6 1 X 1",
                "PREPARE SAVE 6 1 1",
                "CANCEL +1 9",
                "COMMIT 6 1 9",
            ] {
                refuse(e, &format!("HISTORY {raw}"));
                assert!(e.history_stage.0.is_none());
            }
        });
    }
}
