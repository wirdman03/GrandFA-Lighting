use super::{mpsc, Editor, Reply, Request, Session};
use lanterne::engine::{CueNumber, RecipeMerge};

mod render;

pub(super) struct Review {
    revision: u64,
    ticket: u64,
    seq: u16,
    numbers: Vec<CueNumber>,
    batch: RecipeMerge,
}

fn decimal(s: &str) -> Option<u64> {
    s.parse::<u64>().ok().filter(|n| n.to_string() == s)
}

fn id(raw: &str) -> Result<u16, String> {
    decimal(raw)
        .and_then(|n| n.try_into().ok())
        .filter(|&n| n > 0)
        .ok_or("numéro de 1 à 65 535 attendu".into())
}

impl Editor {
    // A read, even a malformed one, must never consume a pending merge ticket.
    pub(super) fn cook_proof(&mut self, line: &str) -> Reply {
        let (line, extended) = lanterne::cue_number::read_version(line);
        let mut words = line.split_ascii_whitespace().skip(1);
        let raw = words.next().unwrap_or("");
        let tag = decimal(raw)
            .filter(|n| *n > 0)
            .ok_or("COOKPROOF #0 requête incorrecte")?;
        let refuse = |e: String| format!("COOKPROOF #{tag} {e}");
        if line.len() > 128 || !line.is_ascii() || line.bytes().any(|b| b.is_ascii_control()) {
            return Err(refuse("demande incorrecte ou trop longue".into()));
        }
        let revision = self.revision;
        if words.next().and_then(decimal) != Some(revision) {
            return Err(refuse("révision périmée".into()));
        }
        let seq = id(words.next().unwrap_or("")).map_err(refuse)?;
        let cue = CueNumber::canonical(words.next().unwrap_or("")).map_err(refuse)?;
        let start = words
            .next()
            .and_then(decimal)
            .and_then(|n| usize::try_from(n).ok())
            .ok_or_else(|| refuse("page incorrecte".into()))?;
        let page = match words.collect::<Vec<_>>().as_slice() {
            [] => self
                .review_copy("COOKPROOF", raw)?
                .recipe_proof_exact(seq, cue, start),
            ["RENDER", ticket, universe, source, hold, step] if start == 0 && extended => {
                let sample = render::Sample::parse(seq, cue, ticket, universe, source, hold, step)
                    .map_err(refuse)?;
                if line != format!("COOKPROOF {tag} {revision} {}", sample.query()) {
                    return Err(refuse("demande de simulation non canonique".into()));
                }
                let review = self
                    .recipe_review
                    .as_ref()
                    .filter(|r| r.revision == revision)
                    .ok_or_else(|| refuse("aperçu absent ou périmé".into()))?;
                sample.compare(&self.journal, review)
            }
            ["CONTEXT"] => self
                .review_copy("COOKPROOF", raw)?
                .recipe_context_exact(seq, cue, start),
            ["CONTEXTFX"] => self
                .review_copy("COOKPROOF", raw)?
                .recipe_effects_exact(seq, cue, start, None),
            ["STEPS", n] => {
                let n = id(n).map_err(refuse)?;
                self.review_copy("COOKPROOF", raw)?
                    .recipe_effects_exact(seq, cue, start, Some(n))
            }
            [mode @ ("LOCAL" | "INCOMING"), rest @ ..] => {
                let pattern = match rest {
                    [] => None,
                    ["STEPS", n] => Some(id(n).map_err(refuse)?),
                    _ => return Err(refuse("page incorrecte".into())),
                };
                let engine = self.review_copy("COOKPROOF", raw)?;
                if *mode == "LOCAL" {
                    engine.recipe_local_exact(seq, cue, start, pattern)
                } else {
                    engine.recipe_incoming_exact(seq, cue, start, pattern)
                }
            }
            _ => return Err(refuse("page incorrecte".into())),
        }
        .map_err(refuse)?;
        lanterne::cue_number::numeric_view(
            extended,
            format!("COOKPROOF #{tag} revision={revision} {page}"),
            "COOKPROOF",
            tag,
        )
    }

    pub(super) fn recipe_batch(&mut self, line: &str) -> Reply {
        let (line, extended) = if line.starts_with("COOKPAGE ") {
            lanterne::cue_number::read_version(line)
        } else {
            (line, false)
        };
        let previous = self.recipe_review.take();
        let mut words = line.split_ascii_whitespace();
        let verb = words.next().unwrap_or("COOKPAGE");
        let raw = words.next().unwrap_or("");
        let tag = decimal(raw)
            .filter(|n| *n > 0)
            .ok_or_else(|| format!("{verb} #0 requête incorrecte"))?;
        let refuse = |e: String| format!("{verb} #{tag} {e}");
        if line.len() > 512 || !line.is_ascii() || line.bytes().any(|b| b.is_ascii_control()) {
            return Err(refuse("demande incorrecte ou trop longue".into()));
        }
        let revision = self.revision;
        let header = format!("{verb} #{tag} revision={revision}");
        if verb == "COOKPAGE" {
            let seq = id(words.next().unwrap_or("")).map_err(refuse)?;
            let start = words
                .next()
                .and_then(decimal)
                .and_then(|x| usize::try_from(x).ok())
                .filter(|_| words.next().is_none())
                .ok_or_else(|| refuse("page incorrecte".into()))?;
            let page = self
                .review_copy(verb, raw)?
                .recipe_page(seq, start)
                .map_err(refuse)?;
            return lanterne::cue_number::numeric_view(
                extended,
                format!("{header} {page}"),
                verb,
                tag,
            );
        }
        if words.next().and_then(decimal) != Some(revision) || revision == u64::MAX {
            return Err(refuse("révision périmée, reprendre la revue".into()));
        }
        let ticket = if verb == "COOKMERGE" {
            words.next().and_then(decimal)
        } else {
            None
        };
        let seq = id(words.next().unwrap_or("")).map_err(refuse)?;
        let numbers = words
            .map(CueNumber::canonical)
            .collect::<Result<Vec<_>, _>>()
            .map_err(refuse)?;
        if verb == "COOKPLAN" {
            let (rows, changed, batch) = self
                .review_copy(verb, raw)?
                .recipe_plan_exact(seq, &numbers)
                .map_err(refuse)?;
            let (ticket, state) = if let Some(batch) = batch {
                self.recipe_serial = self
                    .recipe_serial
                    .checked_add(1)
                    .ok_or_else(|| refuse("confirmations épuisées".into()))?;
                let ticket = self.recipe_serial;
                self.recipe_review = Some(Review {
                    revision,
                    ticket,
                    seq,
                    numbers,
                    batch,
                });
                (ticket, "READY")
            } else {
                (0, "INVALID")
            };
            return Ok(format!(
                "{header} seq={seq} ticket={ticket} state={state} changed={changed}{rows}"
            ));
        }
        let review = previous
            .filter(|r| {
                r.revision == revision
                    && Some(r.ticket) == ticket
                    && r.seq == seq
                    && r.numbers == numbers
            })
            .ok_or_else(|| refuse("aperçu absent, périmé ou différent".into()))?;
        let mut next = Session::decode(&self.journal.encode()).map_err(refuse)?;
        let record =
            lanterne::actions::batch(&mut next.engine, &review.batch.body()).map_err(refuse)?;
        next.journal.record(record);
        next.journal.encode_for_disk().map_err(refuse)?;
        let (retire, old) = mpsc::sync_channel(1);
        self.ask(Request::RecipeMerge {
            revision,
            batch: review.batch,
            retire,
        })
        .map_err(refuse)?;
        drop(old);
        self.journal = next.journal;
        self.revision += 1;
        let reply = format!(
            "{verb} #{tag} revision={} seq={seq} changed={}",
            self.revision,
            numbers.len()
        );
        self.after_edit(line, revision, reply)
            .map_err(|e| super::edit_alarm(e, "COOKMERGE", tag))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::control::Live;

    #[test]
    fn a_group_edit_between_review_and_render_rejects_the_entire_merge() {
        let mut live = Live::default();
        for cmd in [
            "PATCHSET 1:1:1:DIM 2:1:2:DIM",
            "SELECT 1",
            "STOREGROUP 1",
            "PRESET 1 DIM 1234",
            "ROW 1:1 1 1 1",
            "COOK 1:1 MERGE",
            "COPYCUE 1:1 1:2",
            "SELECT 2",
            "STOREGROUP 1",
        ] {
            live.apply(Request::Line(cmd.into()), 0).unwrap();
        }
        let batch = live.engine.recipe_plan(1, &[1, 2]).unwrap().2.unwrap();
        let revision = live.revision;
        live.apply(Request::Line("SELECT 1 2".into()), 0).unwrap();
        live.apply(Request::Line("STOREGROUP 1".into()), 0).unwrap();
        let expected = live.engine.recipe_page(1, 0).unwrap();
        let (retire, old) = mpsc::sync_channel(1);
        assert!(live
            .apply(
                Request::RecipeMerge {
                    revision,
                    batch,
                    retire
                },
                0
            )
            .is_err());
        assert!(old.try_recv().is_ok());
        assert_eq!(live.engine.recipe_page(1, 0).unwrap(), expected);
        assert_eq!(live.revision, revision + 2);
        assert!(live.engine.take_launch().is_none());
    }
}
