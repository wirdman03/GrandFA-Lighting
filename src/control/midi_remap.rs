//! Review and one-shot commit. Never touch a device or launch a cue here.
use super::{mpsc, Editor, Live, Reply, Request, Session, SyncSender};
use lanterne::engine::midi_cues::Remap;

pub enum Operation {
    Inspect(u64, [u16; 2]),
    Install(u64, Remap, SyncSender<Remap>),
}

impl Live {
    pub(super) fn midi_remap(&mut self, op: Operation) -> Reply {
        match op {
            Operation::Inspect(revision, ports) => {
                if revision != self.revision {
                    return Err("révision périmée".into());
                }
                Ok(if self.midi_cues.blocks_remap(ports) {
                    "ARMED"
                } else {
                    "IDLE"
                }
                .into())
            }
            Operation::Install(revision, mut batch, retire) => {
                let result = if revision != self.revision {
                    Err("révision périmée".into())
                } else if self.midi_cues.blocks_remap(batch.ports()) {
                    Err("retirer le plan MIDI des sorties concernées".into())
                } else {
                    self.engine.install_midi_remap(&mut batch)
                };
                let _ = retire.try_send(batch);
                result?;
                self.changed();
                Ok(String::new())
            }
        }
    }
}

pub(super) struct Review {
    revision: u64,
    args: String,
    batch: Remap,
}

fn decimal(s: &str) -> Option<u64> {
    s.parse::<u64>().ok().filter(|n| n.to_string() == s)
}

impl Editor {
    pub(super) fn remap_cues(&mut self, cmd: &str) -> Reply {
        let reviewed = self.midi_review.take();
        let mut words = cmd.split_ascii_whitespace();
        let verb = words.next().unwrap_or("MCPLAN");
        let tag = words
            .next()
            .and_then(decimal)
            .filter(|n| *n != 0)
            .ok_or_else(|| format!("{verb} #0 numéro de requête incorrect"))?;
        let refuse = |e: String| format!("{verb} #{tag} {e}");
        if cmd.len() > 1024 || !cmd.is_ascii() || cmd.bytes().any(|b| b.is_ascii_control()) {
            return Err(refuse("requête incorrecte ou trop longue".into()));
        }
        let revision = self.revision;
        if verb == "MCPLAN" {
            let args = words.collect::<Vec<_>>();
            let snapshot = Session::decode(&self.journal.encode()).map_err(refuse)?;
            let plan = snapshot.engine.prepare_midi_remap(&args).map_err(refuse)?;
            let armed = self
                .ask(Request::MidiRemap(Operation::Inspect(revision, plan.ports)))
                .map_err(refuse)?
                != "IDLE";
            let report = plan.report(armed);
            if !armed {
                self.midi_review = plan.batch.map(|batch| Review {
                    revision,
                    args: args.join(" "),
                    batch,
                });
            }
            return Ok(format!("{verb} #{tag} revision={revision} {report}"));
        }
        if words.next().and_then(decimal) != Some(revision) {
            return Err(refuse("révision périmée, relire les cues".into()));
        }
        let args = words.collect::<Vec<_>>().join(" ");
        let review = reviewed
            .filter(|r| r.revision == revision && r.args == args)
            .ok_or_else(|| refuse("aperçu absent ou différent".into()))?;
        let count = review.batch.count();
        let mut candidate = Session::decode(&self.journal.encode()).map_err(refuse)?;
        candidate.journal.record(review.batch.record().to_owned());
        candidate.journal.encode_for_disk().map_err(refuse)?;
        let (retire, old) = mpsc::sync_channel(1);
        self.ask(Request::MidiRemap(Operation::Install(
            revision,
            review.batch,
            retire,
        )))
        .map_err(refuse)?;
        drop(old);
        self.journal = candidate.journal;
        self.revision += 1;
        let reply = format!("{verb} #{tag} revision={} changed={count}", self.revision);
        self.after_edit(cmd, revision, reply)
            .map_err(|e| super::edit_alarm(e, "MCCHANGE", tag))
    }
}
