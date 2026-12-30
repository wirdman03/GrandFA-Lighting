//! A single frozen manual save. Disk I/O never runs on the command or
//! render thread. Completion is consumed only by the owner of the journal.
use super::{desk_view::Receipts, history, save, sheet_tag, Editor, Reply};
use std::{
    path::Path,
    sync::mpsc::{self, Receiver, TryRecvError},
    thread,
};

pub(super) const BUSY: &str =
    "enregistrement en conduite en cours, vérifier le reçu avant de réessayer";
const INVALID: &str = "LIVESAVE #0 demande d’enregistrement incorrecte";
const STALE: &str = "spectacle ou reçu modifié, relire l’état avant de recommencer";

enum State {
    Idle,
    Writing(Receiver<bool>),
    Saved,
    Failed,
}

pub(super) struct Job {
    ticket: u64,
    revision: u64,
    state: State,
}

impl Default for Job {
    fn default() -> Self {
        Self {
            ticket: history::serial(),
            revision: 0,
            state: State::Idle,
        }
    }
}

impl Job {
    pub(super) fn writing(&self) -> bool {
        matches!(self.state, State::Writing(_))
    }

    pub(super) fn guard(&self, cmd: &str) -> Result<(), String> {
        if self.writing()
            && matches!(
                cmd,
                "SAVE"
                    | "LOAD"
                    | "RECOVER"
                    | "RESTORE"
                    | "RESUME"
                    | "STANDBY"
                    | "REPLICA PUSH"
                    | "AUTOSAVE ON"
            )
        {
            Err(BUSY.into())
        } else {
            Ok(())
        }
    }

    pub(super) fn poll(&mut self, receipts: &mut Receipts) {
        let State::Writing(rx) = &self.state else {
            return;
        };
        let success = match rx.try_recv() {
            Ok(done) => done,
            Err(TryRecvError::Empty) => return,
            Err(TryRecvError::Disconnected) => false,
        };
        self.state = if success { State::Saved } else { State::Failed };
        receipts.saved(self.revision, success);
    }

    fn report(&self, tag: &str, current: u64) -> String {
        let state = match self.state {
            State::Idle => "IDLE",
            State::Writing(_) => "WRITING",
            State::Saved => "SAVED",
            State::Failed => "FAILED",
        };
        format!(
            "LIVESAVE #{tag} ticket={} state={state} revision={} current={current}",
            self.ticket, self.revision
        )
    }

    fn start(
        &mut self,
        revision: u64,
        work: impl FnOnce() -> bool + Send + 'static,
    ) -> Result<(), &'static str> {
        if self.writing() {
            return Err(BUSY);
        }
        let ticket = history::serial();
        let (tx, rx) = mpsc::sync_channel(1);
        thread::Builder::new()
            .name("show-save".into())
            .spawn(move || {
                let result = work();
                let _ = tx.send(result);
            })
            .map_err(|_| "rédacteur de sauvegarde indisponible")?;
        *self = Self {
            ticket,
            revision,
            state: State::Writing(rx),
        };
        Ok(())
    }
}

impl Editor {
    pub(super) fn live_save_request(&mut self, line: &str) -> Reply {
        self.live_save_with(line, |data| save(Path::new("show.journal"), &data).is_ok())
    }

    fn live_save_with(
        &mut self,
        line: &str,
        write: impl FnOnce(String) -> bool + Send + 'static,
    ) -> Reply {
        if line.len() > 100 || !line.bytes().all(|b| b == b' ' || b.is_ascii_graphic()) {
            return Err(INVALID.into());
        }
        let fields: Vec<_> = line.split(' ').collect();
        let tag = fields.get(3).filter(|s| sheet_tag(s)).ok_or(INVALID)?;
        let err = |reason: &str| format!("LIVESAVE #{tag} {reason}");
        match fields.as_slice() {
            ["LIVESAVE", "1", "STATUS", _] => (),
            ["LIVESAVE", "1", "START", _, ticket, revision] => {
                if self.live_save.writing() {
                    return Err(err(BUSY));
                }
                if self.autosave {
                    return Err(err(
                        "suspendre la sauvegarde automatique avant d’enregistrer en conduite",
                    ));
                }
                if *ticket != self.live_save.ticket.to_string()
                    || *revision != self.revision.to_string()
                {
                    return Err(err(STALE));
                }
                let data = self
                    .journal
                    .encode_for_disk()
                    .map_err(|_| err("copie du journal impossible"))?;
                self.live_save
                    .start(self.revision, move || write(data))
                    .map_err(err)?;
                // A pending recovery review might refer to the old primary.
                self.checkpoint = None;
            }
            _ => return Err(err("version ou champs incorrects")),
        }
        // Always WRITING on acceptance, even if the worker already finished.
        Ok(self.live_save.report(tag, self.revision))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::control::test_editor::exercise;
    use lanterne::session::Session;
    use std::time::{Duration, Instant};

    fn wait(editor: &mut Editor) -> String {
        let until = Instant::now() + Duration::from_secs(5);
        loop {
            let line = editor.line("LIVESAVE 1 STATUS 609").unwrap();
            if !line.contains(" state=WRITING ") {
                assert!(line.starts_with("OK LIVESAVE #609 "), "{line}");
                return line;
            }
            assert!(Instant::now() < until, "{line}");
            thread::yield_now();
        }
    }

    fn ok(editor: &mut Editor, cmd: &str) -> String {
        let result = editor.line(cmd).unwrap();
        assert!(result.starts_with("OK "), "{cmd} => {result}");
        result
    }

    #[test]
    fn stalled_writer_never_owns_the_journal_or_the_playback_queue() {
        exercise(|editor, _| {
            for cmd in [
                "PATCH 1 1 1 DIM",
                "SELECT 1",
                "SET DIM 32000",
                "STORE 1 0",
                "CLEAR",
            ] {
                ok(editor, cmd);
            }
            let revision = editor.revision;
            let ticket = editor.live_save.ticket;
            let frozen = editor.journal.encode_for_disk().unwrap();
            let (entered, started) = mpsc::sync_channel(1);
            let (unlock, gate) = mpsc::sync_channel(1);
            let request = format!("LIVESAVE 1 START 15 {ticket} {revision}");
            let reply = editor
                .live_save_with(&request, move |data| {
                    entered.send(data).unwrap();
                    gate.recv_timeout(Duration::from_secs(8)).is_ok()
                })
                .unwrap();
            assert_ne!(ticket, editor.live_save.ticket);
            assert_eq!(reply, editor.live_save.report("15", revision));
            let data = started.recv_timeout(Duration::from_secs(3)).unwrap();
            assert_eq!(data, frozen);
            assert!(Session::decode(&data).is_ok());

            for cmd in [
                "SAVE",
                "LOAD",
                "RECOVER",
                "RESTORE",
                "RESUME",
                "STANDBY",
                "REPLICA PUSH",
                "AUTOSAVE ON",
            ] {
                assert_eq!(editor.live_save.guard(cmd), Err(BUSY.into()));
            }
            assert!(editor
                .live_save_with(&request, |_| false)
                .unwrap_err()
                .ends_with(BUSY));
            for cmd in [
                "HISTORY POINTS 0 800",
                "RECOVERY SCAN 29",
                "HISTORY CHECK 4142 310",
            ] {
                let rejection = editor.line(cmd).unwrap();
                assert!(
                    rejection.starts_with("ERR ") && rejection.ends_with(BUSY),
                    "{cmd} => {rejection}"
                );
            }
            assert!(ok(editor, "DESKVIEW 107 1 0").contains(" main=CHANGED "));
            for cmd in [
                "GO 1",
                "PRIORITY 1 101",
                "UNDO",
                "REDO",
                "HISTORY PAST 0 3",
                "STOP ALL",
                "GO 1",
            ] {
                ok(editor, cmd);
            }
            assert!(ok(editor, "TRACE 1 DIM").contains("owner=SEQ:1 value=32000"));
            assert_ne!(editor.journal.encode_for_disk().unwrap(), frozen);
            assert!(ok(editor, "LIVESAVE 1 STATUS 16").contains(" state=WRITING "));
            assert!(editor.revision > revision);
            unlock.send(()).unwrap();
            let status = wait(editor);
            assert!(status.ends_with(&format!(
                " state=SAVED revision={revision} current={}",
                editor.revision
            )));
            assert!(ok(editor, "DESKVIEW 108 1 0").contains(" main=CHANGED "));
            assert!(editor
                .live_save_with(&request, |_| false)
                .unwrap_err()
                .ends_with(STALE));
            assert_eq!(editor.live_save.revision, revision);
        });
    }

    #[test]
    fn invalid_or_repeated_start_cannot_replace_the_disk_receipt() {
        assert!(!lanterne::session::persistent("LIVESAVE 1 START 3 7 2"));
        exercise(|editor, _| {
            let ticket = editor.live_save.ticket;
            for bad in [
                "",
                "0",
                "00",
                "01",
                "+1",
                "18446744073709551616",
                "1 2",
                "1\t2",
                "1\n2",
            ] {
                let query = format!("LIVESAVE 1 STATUS {bad}");
                assert!(
                    editor.line(&query).unwrap().starts_with("ERR LIVESAVE #"),
                    "{bad}"
                );
            }
            for bad in [
                "LIVESAVE 2 STATUS 1".to_string(),
                format!("LIVESAVE 1 START 1 {ticket} 01"),
                format!("LIVESAVE 1 START 1 0{ticket} 0"),
                format!("LIVESAVE 1 START 1 {ticket} 1"),
                format!("LIVESAVE 1 START 1 {ticket} 0 /tmp/x"),
            ] {
                assert!(
                    editor
                        .live_save_with(&bad, |_| false)
                        .unwrap_err()
                        .starts_with("LIVESAVE #"),
                    "{bad}"
                );
            }
            let request = format!("LIVESAVE 1 START 1 {ticket} 0");
            ok(editor, "AUTOSAVE ON");
            assert!(editor
                .live_save_with(&request, |_| false)
                .unwrap_err()
                .starts_with("LIVESAVE #1 "));
            ok(editor, "AUTOSAVE OFF");
            assert_eq!(ticket, editor.live_save.ticket);
            assert!(editor
                .live_save_with(&request, |_| false)
                .unwrap()
                .contains(" state=WRITING "));
            assert!(wait(editor).contains(" state=FAILED "));
            assert!(ok(editor, "DESKVIEW 811 1 0").contains(" main=ERROR "));
            assert!(editor
                .live_save_with(&request, |_| false)
                .unwrap_err()
                .ends_with(STALE));
            let retry = format!("LIVESAVE 1 START 19 {} 0", editor.live_save.ticket);
            editor.live_save_with(&retry, |_| true).unwrap();
            assert!(wait(editor).contains(" state=SAVED "));
            assert!(ok(editor, "DESKVIEW 812 1 0").contains(" main=SAVED "));
        });
    }

    #[test]
    fn lost_receipt_and_concurrent_undo_keep_real_disk_revision_separate() {
        exercise(|editor, _| {
            let directory = std::env::temp_dir().join(format!("live-save-{}", history::serial()));
            std::fs::create_dir(&directory).unwrap();
            let path = directory.join("show.journal");
            ok(editor, "PATCH 1 1 1 DIM");
            let capture = editor.journal.encode_for_disk().unwrap();
            let original = editor.live_save.ticket;
            let cmd = format!("LIVESAVE 1 START 101 {original} 1");
            let (done, committed) = mpsc::sync_channel(1);
            let (release, gate) = mpsc::sync_channel(1);
            let dest = path.clone();
            editor
                .live_save_with(&cmd, move |data| {
                    save(&dest, &data).unwrap();
                    done.send(()).unwrap();
                    gate.recv_timeout(Duration::from_secs(10)).unwrap();
                    false // publication succeeded, confirmation did not return
                })
                .unwrap();
            committed.recv_timeout(Duration::from_secs(10)).unwrap();
            assert_eq!(Session::read(&path).unwrap().encode(), capture);
            for c in ["SELECT 1", "SET DIM 1234", "UNDO", "REDO", "UNDO"] {
                ok(editor, c);
            }
            assert!(
                ok(editor, "LIVESAVE 1 STATUS 102").ends_with("state=WRITING revision=1 current=6")
            );
            assert!(ok(editor, "DESKVIEW 101 1 0").contains(" main=CHANGED "));
            assert!(editor
                .live_save_with(&cmd, |_| true)
                .unwrap_err()
                .ends_with(BUSY));
            release.send(()).unwrap();
            assert!(wait(editor).ends_with("state=FAILED revision=1 current=6"));
            assert!(ok(editor, "DESKVIEW 102 1 0").contains(" main=ERROR "));
            assert!(editor
                .live_save_with(&cmd, |_| true)
                .unwrap_err()
                .ends_with(STALE));
            let retry = format!("LIVESAVE 1 START 103 {} 6", editor.live_save.ticket);
            let dest = path.clone();
            editor
                .live_save_with(&retry, move |data| save(&dest, &data).is_ok())
                .unwrap();
            assert!(wait(editor).ends_with("state=SAVED revision=6 current=6"));
            assert!(ok(editor, "DESKVIEW 103 1 0").contains(" main=SAVED "));
            assert_eq!(
                Session::read(&path).unwrap().encode(),
                editor.journal.encode_for_disk().unwrap()
            );
            assert_eq!(
                Session::read(&directory.join("show.journal.bak"))
                    .unwrap()
                    .encode(),
                capture
            );
            std::fs::remove_dir_all(directory).unwrap();
        });
    }

    #[test]
    fn no_result_is_an_error_even_if_the_channel_was_released() {
        let mut job = Job::default();
        let mut receipts = Receipts::default();
        let (tx, rx) = mpsc::sync_channel(1);
        job.state = State::Writing(rx);
        job.poll(&mut receipts);
        assert!(job.writing());
        drop(tx);
        job.poll(&mut receipts);
        assert!(matches!(job.state, State::Failed));
    }
}

#[cfg(test)]
#[path = "live_save_stall.rs"]
mod stall;
