//! One transient review per attached operator. Show revision and playback
//! identity are checked again on the rendering thread at publication time.
use super::{Live, Reply};

pub(super) struct Review {
    revision: u64,
    playback: (u64, usize),
    request: String,
    first_page: String,
}

fn operations(request: &str) -> impl Iterator<Item = &str> {
    request.split_ascii_whitespace().skip(3)
}

fn summary(answer: &str) -> Option<(&str, &str)> {
    let mut fields = answer.split_ascii_whitespace();
    let plan = fields.nth(6)?.strip_prefix("plan=")?;
    let counts = fields.next()?.strip_prefix("stats=")?;
    Some((plan, counts))
}

impl Live {
    pub(super) fn review_presets(&mut self, line: &str, now: u64) -> Reply {
        let previous = self.preset_review.take();
        if line.len() > 4096 || !line.bytes().all(|b| b.is_ascii_graphic() || b == b' ') {
            return Err("REFPLAN #0 requête trop longue ou multiligne".into());
        }
        let reply = self.engine.apply(line, now)?;
        let mut fields = reply.split_ascii_whitespace();
        let tag = fields.nth(1).ok_or("REFPLAN #0 identifiant absent")?;
        let start = fields.next().ok_or("REFPLAN #0 index absent")?;
        let playback = self.engine.playback_marker();
        if start == "start=0" {
            self.preset_review = Some(Box::new(Review {
                revision: self.revision,
                playback,
                request: line.to_owned(),
                first_page: reply.clone(),
            }));
        } else {
            let stale = || format!("REFPLAN {tag} contexte modifié, reprendre à zéro");
            let previous = previous.ok_or_else(stale)?;
            if self.revision != previous.revision
                || playback != previous.playback
                || !operations(line).eq(operations(&previous.request))
                || summary(&reply) != summary(&previous.first_page)
            {
                return Err(stale());
            }
            self.preset_review = Some(previous);
        }
        Ok(reply)
    }

    pub(super) fn commit_presets(&mut self, command: &str, now: u64) -> Reply {
        let stale = "lot périmé, relire la première page REFPLAN";
        let review = self.preset_review.take().ok_or(stale)?;
        let (plan, _) = summary(&review.first_page).ok_or(stale)?;
        if self.revision != review.revision
            || self.engine.playback_marker() != review.playback
            || command.strip_prefix("PRESETLOT ") != Some(plan)
        {
            return Err(stale.into());
        }
        // Validate captured literals even for a local programmer change that
        // did not advance the journal. No request can interleave these calls.
        if self.engine.apply(&review.request, now).as_ref() != Ok(&review.first_page) {
            return Err(stale.into());
        }
        self.engine.apply(command, now)
    }
}

#[cfg(test)]
mod tests {
    use super::{summary, Live, Reply};
    use crate::control::Request;

    fn send(live: &mut Live, line: &str) -> Reply {
        live.apply(Request::Line(line.into()), 0)
    }

    fn prepared() -> Live {
        let mut live = Live::default();
        for line in [
            "PATCHSET 1:1:1:DIM16 2:1:3:DIM16",
            "PRESET 1 DIM 10000",
            "PRESET 2 DIM 20000",
            "SELECT 1",
            "USE 1",
            "STORE 1 500",
            "CLEAR",
            "GO 1",
            "SELECT 2",
            "SET DIM 30000",
        ] {
            send(&mut live, line).unwrap();
        }
        live
    }

    const READ: &str = "REFPLAN 0 4 TAKE:1:2";
    const NEXT: &str = "REFPLAN 64 5 TAKE:1:2";

    fn proposal(live: &mut Live) -> String {
        let page = send(live, READ).unwrap();
        let (serial, count) = live.engine.playback_marker();
        assert!(page.ends_with(&format!(
            "playback={serial}:{count} revision={}",
            live.revision
        )));
        let (plan, _) = summary(&page).unwrap();
        format!(
            "REFEDIT {} {serial}:{count} PRESETLOT {plan}",
            live.revision
        )
    }

    #[test]
    fn preset_batch_editor_rejects_unreviewed_changed_or_consumed_plans() {
        let mut live = prepared();
        let initial = live.revision;
        let body = "PRESETLOT V:1:ABS:DIM:10000:30000";
        let cmd = format!("REFEDIT {initial} 1:1 {body}");
        for invalid in [
            body.to_owned(),
            body.replace(' ', "\t"),
            cmd.clone(),
            format!("PROGEDIT {initial} {body}"),
        ] {
            assert!(send(&mut live, &invalid).is_err(), "{invalid}");
        }
        assert!(send(&mut live, NEXT).is_err());
        assert_eq!(proposal(&mut live), cmd);
        let stale = cmd.replace(":30000", ":45000");
        assert!(send(&mut live, &stale).is_err());
        assert!(send(&mut live, &cmd).is_err());
        assert_eq!(live.revision, initial);
        assert_eq!(proposal(&mut live), cmd);
        let next = send(&mut live, NEXT).unwrap();
        assert!(next.starts_with("REFPLAN #5 start=64 total=2 live=1 count=1 "));
        assert_eq!(send(&mut live, &cmd).unwrap(), body);
        assert_eq!(live.revision, initial + 1);
        assert!(send(&mut live, &cmd).is_err());
        assert_eq!(live.revision, initial + 1);
        assert!(send(&mut live, "PRESETS")
            .unwrap()
            .contains("1@ABS@DIM@30000"));
    }

    #[test]
    fn preset_batch_pages_never_cross_an_edit_a_playback_or_unjournaled_capture() {
        for request in [
            "GO 1",
            "STOP 1",
            "STOP ALL",
            "RELEASE",
            "SET DIM 40000",
            "BLIND ON",
        ] {
            let mut live = prepared();
            let pending = proposal(&mut live);
            send(&mut live, request).unwrap();
            let after = live.revision;
            assert!(send(&mut live, NEXT).is_err(), "{request}");
            assert!(send(&mut live, &pending).is_err());
            assert_eq!(live.revision, after);
            assert!(send(&mut live, "PRESETS")
                .unwrap()
                .contains("1@ABS@DIM@10000"));
        }
        for read_next in [true, false] {
            for change in ["SELECT 1", "SET DIM 20000", "CLEAR", "USE 2", "BLIND ON"] {
                let mut live = prepared();
                let pending = proposal(&mut live);
                let revision = live.revision;
                let marker = live.engine.playback_marker();
                // Simulate a local change bypassing the operator's journal.
                live.engine.apply(change, 0).unwrap();
                assert_eq!(live.engine.playback_marker(), marker);
                if read_next {
                    assert!(send(&mut live, NEXT).is_err(), "{change}");
                }
                assert!(send(&mut live, &pending).is_err(), "{change}");
                assert_eq!(live.revision, revision);
                assert!(send(&mut live, "PRESETS")
                    .unwrap()
                    .contains("1@ABS@DIM@10000"));
            }
        }
    }

    #[test]
    fn preset_batch_paging_requires_the_original_request_and_marker() {
        let mut live = prepared();
        let pending = proposal(&mut live);
        // An explicit SET to the same captured value is not the same draft.
        assert!(send(&mut live, "REFPLAN 64 6 SET:1:30000").is_err());
        assert!(send(&mut live, &pending).is_err());
        for change in ["GO 1", "STOP 1"] {
            let pending = proposal(&mut live);
            send(&mut live, change).unwrap();
            assert!(send(&mut live, &pending).is_err());
            let (serial, count) = live.engine.playback_marker();
            let forged = format!(
                "REFEDIT {} {serial}:{count} PRESETLOT V:1:ABS:DIM:10000:30000",
                live.revision
            );
            assert!(send(&mut live, &forged).is_err());
        }
        let pending = proposal(&mut live);
        assert!(send(
            &mut live,
            &format!("REFPLAN 0 99 {}TAKE:1:2", " ".repeat(4096))
        )
        .is_err());
        assert!(send(&mut live, &pending).is_err());
        assert!(send(&mut live, "REFPLAN 0 7 TAKE:1:2\nGO 3").is_err());
    }
}
