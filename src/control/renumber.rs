//! One review per operator connection. No durable ticket, no macro verb,
//! and no direct mutation on an unreviewed RENUMBER journal record.
mod macros;
use super::{history, live_save, mpsc, Editor, Live, Reply, Request};
use lanterne::engine::{RenumberPlan, RenumberStage};
use std::{
    hash::{BuildHasher, RandomState},
    time::{Duration, Instant},
};

const MAX_LINE: usize = 144;
const REPLY_LIMIT: usize = 8192;
const LIFETIME: Duration = Duration::from_secs(60);
const STALE: &str = "aperçu expiré ou différent, relire RENUMPLAN";

struct Review {
    revision: u64,
    ticket: u64,
    expires: Instant,
    plan: RenumberPlan,
    next: Option<macros::Cursor>,
}

pub(super) struct Reviews {
    last: u64,
    current: Option<Review>,
}

impl Default for Reviews {
    fn default() -> Self {
        Self {
            last: RandomState::new().hash_one("Lanterne RENUMPLAN") >> 1,
            current: None,
        }
    }
}

impl Reviews {
    pub(super) fn clear(&mut self) {
        self.current = None;
    }
}

fn number(raw: &str) -> Option<u64> {
    (raw.len() <= 20
        && raw.bytes().all(|b| b.is_ascii_digit())
        && (raw == "0" || !raw.starts_with('0')))
    .then(|| raw.parse().ok())
    .flatten()
}

fn positive(raw: &str) -> Option<u64> {
    number(raw).filter(|n| *n > 0)
}

impl Live {
    pub(super) fn publish_renumber(
        &mut self,
        revision: u64,
        expires: Instant,
        mut stage: Box<RenumberStage>,
        retire: mpsc::SyncSender<Box<RenumberStage>>,
    ) -> Reply {
        let result = if revision != self.revision || revision == u64::MAX {
            Err("révision périmée".into())
        } else {
            self.engine
                .install_renumber(&mut stage, || Instant::now() < expires)
        };
        let _ = retire.try_send(stage);
        result?;
        self.changed();
        Ok(String::new())
    }
}

impl Editor {
    pub(super) fn renumber_request(&mut self, verb: &str, line: &str) -> Reply {
        // Consume before handling any replacement review or commit attempt.
        let previous = self.renumber.current.take();
        let tag = line
            .get(..line.len().min(MAX_LINE))
            .unwrap_or_default()
            .split_ascii_whitespace()
            .nth(1)
            .and_then(positive)
            .ok_or_else(|| format!("{verb} #0 numéro de requête invalide"))?;
        let fail = |e: &str| format!("{verb} #{tag} {e}");
        if line.len() > MAX_LINE
            || line.contains("  ")
            || !line.bytes().all(|b| b.is_ascii_graphic() || b == b' ')
        {
            return Err(fail("requête invalide ou trop longue"));
        }
        let mut words = line.split(' ').skip(2);
        let revision = self.revision;
        if revision == u64::MAX || words.next().and_then(number) != Some(revision) {
            return Err(fail("révision périmée, actualiser la séquence"));
        }
        if verb == "RENUMPLAN" {
            let fields = words.collect::<Vec<_>>();
            if let ["MACROPAGE", ticket, from] = fields.as_slice() {
                let mut review = previous
                    .filter(|r| {
                        positive(ticket) == Some(r.ticket)
                            && r.revision == revision
                            && Instant::now() < r.expires
                    })
                    .ok_or_else(|| fail(STALE))?;
                let cursor = review
                    .next
                    .filter(|p| p.to_string() == *from)
                    .ok_or_else(|| fail(STALE))?;
                let mut reply = format!(
                    "RENUMPLAN #{tag} revision={revision} ticket={} seq={}",
                    review.ticket,
                    review.plan.sequence()
                );
                review.next =
                    macros::append(&mut reply, &review.plan, self.journal.macros(), cursor);
                if reply.len() + "OK \r\n".len() >= REPLY_LIMIT || Instant::now() >= review.expires
                {
                    return Err(fail(STALE));
                }
                self.renumber.current = Some(review);
                return Ok(reply);
            }
            let enhanced = fields.first() == Some(&"MACROS");
            let plan = self
                .review_copy(verb, &tag.to_string())?
                .renumber_plan(&fields[usize::from(enhanced)..])
                .map_err(|e| fail(&e))?;
            let ticket = self
                .renumber
                .last
                .checked_add(1)
                .ok_or_else(|| fail("compteur de confirmations épuisé"))?;
            let mut reply = format!(
                "RENUMPLAN #{tag} revision={revision} ticket={ticket} {}",
                plan.report()
            );
            let next = if enhanced {
                macros::append(
                    &mut reply,
                    &plan,
                    self.journal.macros(),
                    macros::Cursor::FIRST,
                )
            } else {
                None
            };
            if reply.len() + "OK \r\n".len() >= REPLY_LIMIT {
                return Err(fail("aperçu trop long"));
            }
            let expires = Instant::now()
                .checked_add(LIFETIME)
                .ok_or_else(|| fail("délai indisponible"))?;
            self.renumber.last = ticket;
            self.renumber.current = Some(Review {
                revision,
                ticket,
                expires,
                plan,
                next,
            });
            return Ok(reply);
        }
        let ticket = words
            .next()
            .and_then(positive)
            .ok_or_else(|| fail("ticket de renumérotation invalide"))?;
        let review = previous
            .filter(|r| {
                r.ticket == ticket
                    && r.revision == revision
                    && Instant::now() < r.expires
                    && words.eq(r.plan.arguments().split(' '))
            })
            .ok_or_else(|| fail(STALE))?;
        if review.next.is_some() {
            return Err(fail("revue des macros incomplète, relire RENUMPLAN"));
        }
        if self.live_save.writing() {
            return Err(fail(live_save::BUSY));
        }
        let count = review.plan.count();
        let shifted = review.plan.shifted();
        let sid = review.plan.sequence();
        // Validate both sides of the edit against the disk budget before
        // creating even the return point. Failure preserves the redo stack.
        let record = review.plan.record();
        let before = self
            .journal
            .before_append_for_disk(&record)
            .map_err(|e| fail(&e))?;
        // Consume the read-only copy of this revision. Do not reconstruct
        // a third complete engine or duplicate the journal and its undo stack.
        let (_, cold) = self
            .tracking
            .take()
            .filter(|(r, _)| *r == revision)
            .ok_or_else(|| fail(STALE))?;
        let stage = Box::new(cold.prepare_renumber(review.plan).map_err(|e| fail(&e))?);
        if Instant::now() >= review.expires {
            return Err(fail(STALE));
        }
        let back = history::return_point(&before).map_err(|e| fail(&e))?;
        drop(before);
        let with_point = |e: String| format!("{} back={back}", fail(&e));
        let (retire, old) = mpsc::sync_channel(1);
        self.ask(Request::Renumber {
            revision,
            expires: review.expires,
            stage,
            retire,
        })
        .map_err(with_point)?;
        drop(old);
        self.journal.record(record);
        self.revision += 1;
        let reply = format!(
            "RENUMEDIT #{tag} revision={} ticket={ticket} seq={sid} count={count} shifted={shifted} back={back}",
            self.revision
        );
        self.after_edit(line, revision, reply).map_err(with_point)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::control::test_editor;
    use lanterne::session::Session;

    const ARGS: &str = "1 1 1 1.001 0.001";
    const SHOW: [&str; 4] = ["PATCH 1 1 1 DIM", "SELECT 1", "SET DIM 257", "STORE 1:1 0"];

    #[test]
    fn expired_or_exhausted_review_and_revision_refuse_before_point() {
        test_editor::exercise(|editor, _| {
            for cmd in SHOW {
                assert!(editor.line(cmd).unwrap().starts_with("OK "));
            }
            editor.renumber.last = u64::MAX - 1;
            let max = u64::MAX;
            let read = format!("RENUMPLAN {max} 4 {ARGS}");
            let output = editor.line(&read).unwrap();
            assert!(output.starts_with(&format!("OK RENUMPLAN #{max} revision=4 ticket={max} ")));
            editor.renumber.current.as_mut().unwrap().expires = Instant::now();
            let edit = format!("RENUMEDIT 4 4 {max} {ARGS}");
            for _ in 0..2 {
                assert_eq!(
                    editor.line(&edit).unwrap(),
                    format!("ERR RENUMEDIT #4 {STALE}")
                );
            }
            assert!(editor.line(&read).unwrap().contains("épuisé"));
            assert!(editor.renumber.current.is_none());
            editor.revision = u64::MAX;
            assert!(editor
                .line(&format!("RENUMPLAN 5 {max} {ARGS}"))
                .unwrap()
                .contains("révision périmée"));
            assert_eq!(editor.journal.counts(), (4, 0));
        });
    }

    #[test]
    fn renderer_rechecks_revision_and_deadline_then_returns_the_stage() {
        let mut live = Live::default();
        let mut cold = Session::default();
        for line in SHOW {
            live.apply(Request::Line(line.into()), 0).unwrap();
            cold.execute(line, 0).unwrap();
        }
        for (revision, expires) in [
            (3, Instant::now() + LIFETIME),
            (4, Instant::now()),
            (u64::MAX, Instant::now() + LIFETIME),
        ] {
            let plan = cold
                .engine
                .renumber_plan(&ARGS.split(' ').collect::<Vec<_>>())
                .unwrap();
            let stage = Session::decode(&cold.encode())
                .unwrap()
                .engine
                .prepare_renumber(plan)
                .unwrap();
            let (retire, old) = mpsc::sync_channel(1);
            let result = live.apply(
                Request::Renumber {
                    revision,
                    expires,
                    stage: Box::new(stage),
                    retire,
                },
                0,
            );
            assert!(result.is_err());
            assert!(old.try_recv().is_ok());
            assert!(live.engine.has_cue(1, 1));
            assert_eq!(live.revision, 4);
            assert_eq!(live.engine.take_launch(), None);
        }
    }
}
