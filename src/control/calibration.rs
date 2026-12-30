use super::{mpsc, Editor, Reply, Request, Session};

pub(super) struct Review {
    revision: u64,
    args: String,
    body: String,
    changed: usize,
}

fn number(raw: &str) -> Option<u64> {
    raw.parse::<u64>().ok().filter(|n| n.to_string() == raw)
}

impl Editor {
    pub(super) fn calibration(&mut self, cmd: &str) -> Reply {
        let reviewed = self.calibration_review.take();
        let mut words = cmd.split_ascii_whitespace();
        let verb = words.next().unwrap_or("CALIBPLAN");
        let tag = words
            .next()
            .and_then(number)
            .filter(|n| *n != 0)
            .ok_or_else(|| format!("{verb} #0 identifiant de demande incorrect"))?;
        let refuse = |e: String| format!("{verb} #{tag} {e}");
        if cmd.len() > 512 || !cmd.is_ascii() || cmd.bytes().any(|b| b.is_ascii_control()) {
            return Err(refuse("requête incorrecte ou trop longue".into()));
        }
        let revision = self.revision;
        if verb == "CALIBPLAN" {
            let args: Vec<_> = words.collect();
            let snapshot = Session::decode(&self.journal.encode()).map_err(refuse)?;
            let (report, body, changed) =
                snapshot.engine.calibration_plan(&args).map_err(refuse)?;
            self.calibration_review = body.map(|body| Review {
                revision,
                args: args.join(" "),
                body,
                changed,
            });
            return Ok(format!("{verb} #{tag} revision={revision} {report}"));
        }
        if words.next().and_then(number) != Some(revision) {
            return Err(refuse("révision périmée, reprendre l’aperçu".into()));
        }
        let args = words.collect::<Vec<_>>().join(" ");
        let review = reviewed
            .filter(|r| r.revision == revision && r.args == args)
            .ok_or_else(|| refuse("aperçu absent ou différent".into()))?;
        let mut next = Session::decode(&self.journal.encode()).map_err(refuse)?;
        let record = lanterne::actions::batch(&mut next.engine, &review.body).map_err(refuse)?;
        next.journal.record(record);
        next.journal.encode_for_disk().map_err(refuse)?;
        let (retire, old) = mpsc::sync_channel(1);
        self.ask(Request::Calibration {
            revision,
            candidate: Box::new(next.engine),
            retire,
        })
        .map_err(refuse)?;
        drop(old);
        self.journal = next.journal;
        self.revision += 1;
        let answer = format!(
            "{verb} #{tag} revision={} changed={}",
            self.revision, review.changed
        );
        self.after_edit(cmd, revision, answer)
            .map_err(|e| super::edit_alarm(e, "CALIBCOPY", tag))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::control::Live;

    #[test]
    fn stale_calibration_at_render_boundary_keeps_both_tables() {
        let mut live = Live::default();
        for cmd in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 65535",
            "CALIBRATE 1 DIM 0 32768",
            "CURVE 1 DIM 0:0 65535:32768",
        ] {
            live.apply(Request::Line(cmd.into()), 0).unwrap();
        }
        let (retire, old) = mpsc::sync_channel(1);
        let error = live
            .apply(
                Request::Calibration {
                    revision: 4,
                    candidate: Box::default(),
                    retire,
                },
                0,
            )
            .unwrap_err();
        assert!(error.contains("révision périmée"));
        assert!(old.recv().unwrap().frames(0).is_empty());
        assert_eq!(live.revision, 5);
        assert_eq!(live.engine.frames(0)[&1][0], 64);
    }
}
