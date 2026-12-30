//! Direct file loads use the same replacement as the command line. The desk
//! first asks the single editor to validate the bytes it is about to approve.
//! Keep at most one review across history, recovery and all direct commands.
use super::{history, storage, Editor, Reply, Session};
use std::{
    path::Path,
    time::{Duration, Instant},
};

const LIFETIME: Duration = Duration::from_secs(120);
const EXPIRED: &str = "confirmation absente ou périmée, vérifier de nouveau";

// RESTORE takes the principal path. Storage resolves its .bak and preserves
// the reviewed destination even if it contains invalid binary data.
fn source(verb: &str) -> Result<&'static Path, String> {
    Ok(Path::new(match verb {
        "LOAD" | "RESTORE" => "show.journal",
        "RECOVER" => "show.journal.bak",
        "RESUME" => "autosave.journal",
        "STANDBY" => crate::standby::FILE,
        _ => return Err("chargement inconnu".into()),
    }))
}

fn number(value: &str) -> Result<u64, String> {
    if value.len() <= 20 && value.bytes().all(|c| c.is_ascii_digit()) {
        if let Ok(n) = value.parse() {
            return Ok(n);
        }
    }
    Err("nombre décimal attendu".into())
}

pub(super) struct Review {
    revision: u64,
    autosave: bool,
    started: Instant,
    verb: String,
    tag: u64,
    ticket: u64,
    files: storage::LoadReview,
}

impl Review {
    fn valid_at(&self, now: Instant) -> bool {
        now >= self.started && now.duration_since(self.started) < LIFETIME
    }
}

impl Editor {
    // Do not retain up to two large envelopes after a dismissed dialog.
    pub(super) fn expire_file_review(&mut self, now: Instant) {
        if matches!(&self.checkpoint, Some(history::Review::Direct(p)) if !p.valid_at(now)) {
            self.checkpoint = None;
        }
    }

    fn install_load(&mut self, verb: &str, next: Session) -> Reply {
        let result = self
            .cluster
            .stop()
            .and_then(|()| self.replace(next, false))
            .map_err(|error| {
                if verb == "RESTORE" {
                    format!("disque réparé, remplacement en mémoire non confirmé ({error})")
                } else {
                    error
                }
            })?;
        self.transfer.cancel();
        if matches!(verb, "LOAD" | "RESTORE") {
            self.receipts.loaded(self.revision);
        }
        Ok(format!("{verb} lecture arrêtée {result}"))
    }

    pub(super) fn immediate_load(&mut self, verb: &str) -> Reply {
        let path = source(verb)?;
        let next = if verb == "RESTORE" {
            storage::restore_session(path)?
        } else {
            Session::read(path)?
        };
        self.install_load(verb, next)
    }

    fn check_load(&mut self, verb: &str, tag: u64) -> Reply {
        let path = source(verb)?;
        self.live_save.guard(verb)?;
        if self.revision == u64::MAX {
            return Err("révisions épuisées".into());
        }
        self.checkpoint = None;
        let files = if verb == "RESTORE" {
            storage::LoadReview::repair(path)?
        } else {
            storage::LoadReview::read(path)?
        };
        let bytes = files.source_bytes();
        let ticket = history::serial();
        if ticket == 0 {
            return Err("numéro de confirmation indisponible".into());
        }
        self.checkpoint = Some(history::Review::Direct(Box::new(Review {
            revision: self.revision,
            autosave: self.autosave,
            started: Instant::now(),
            verb: verb.to_owned(),
            tag,
            ticket,
            files,
        })));
        Ok(format!(
            "FILECHECK #{tag} {verb} revision={} autosave={} ticket={ticket} bytes={bytes}",
            self.revision,
            if self.autosave { "on" } else { "off" }
        ))
    }

    fn apply_load(&mut self, verb: &str, rev: u64, ticket: u64, tag: u64) -> Reply {
        // A delayed reply must not consume a more recent confirmation.
        if !matches!(&self.checkpoint, Some(history::Review::Direct(p))
            if p.tag == tag && p.ticket == ticket)
        {
            return Err(EXPIRED.into());
        }
        let Some(history::Review::Direct(p)) = self.checkpoint.take() else {
            return Err(EXPIRED.into());
        };
        if p.verb != verb
            || p.revision != rev
            || rev != self.revision
            || p.autosave != self.autosave
            || !p.valid_at(Instant::now())
        {
            return Err(EXPIRED.into());
        }
        self.live_save.guard(verb)?;
        let deadline = p.started.checked_add(LIFETIME).ok_or(EXPIRED)?;
        let next = p.files.apply(deadline)?;
        let answer = self.install_load(verb, next)?;
        // Preserve RESUME's autosave exception and every normal load receipt.
        self.after_edit(verb, rev, answer)
    }

    pub(super) fn cancel_file_review(&mut self) {
        if matches!(self.checkpoint, Some(history::Review::Direct(_))) {
            self.checkpoint = None;
        }
    }

    pub(super) fn file_request(&mut self, op: &str, line: &str) -> Reply {
        if op == "FILECHECK" {
            self.cancel_file_review();
        }
        let invalid = || format!("{op} #0 demande de chargement mal formée");
        if line.len() > 128 || !line.bytes().all(|c| c == b' ' || c.is_ascii_graphic()) {
            return Err(invalid());
        }
        let mut fields = line.split_ascii_whitespace();
        fields.next();
        let tag = fields
            .next_back()
            .and_then(|value| number(value).ok())
            .filter(|v| *v != 0)
            .ok_or_else(invalid)?;
        let args: Vec<_> = fields.collect();
        let reply = match (op, args.as_slice()) {
            ("FILECHECK", [verb]) => self.check_load(verb, tag),
            ("FILEAPPLY", [verb, rev, ticket]) => number(rev).and_then(|rev| {
                number(ticket).and_then(|ticket| self.apply_load(verb, rev, ticket, tag))
            }),
            _ => Err("arguments de chargement incorrects".into()),
        };
        reply.map_err(|e| {
            if e.starts_with("commande appliquée ") {
                e
            } else {
                format!("{op} #{tag} {e}")
            }
        })
    }
}
