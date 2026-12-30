//! Isolated, read-only journal follower. No socket, witness or playback authority.
use lanterne::{
    engine::Engine,
    session::{Journal, Session},
};

const MAX_PROBES: usize = 16;

struct Snapshot {
    revision: u64,
    text: String,
    checked: usize,
}

#[derive(Default)]
pub struct Replica {
    offline: bool,
    accepted: Option<Snapshot>,
}

impl Replica {
    pub fn command(
        &mut self,
        cmd: &str,
        journal: &Journal,
        revision: u64,
    ) -> Result<String, String> {
        let words: Vec<_> = cmd.split_whitespace().collect();
        match words.as_slice() {
            ["REPLICA", "STATUS"] => {}
            ["REPLICA", "OFFLINE"] => self.offline = true,
            ["REPLICA", "SYNC" | "ONLINE"] => {
                if self.offline && words[1] == "SYNC" {
                    return Err("réplique isolée".into());
                }
                // The receiver gets an owned copy. The editor retains the authority
                // used to verify the exact bytes, including valid-looking corruption.
                self.receive(journal, revision, journal.encode())?;
                self.offline = false;
            }
            _ => return Err("REPLICA attend STATUS, SYNC, OFFLINE ou ONLINE".into()),
        }
        let mut cursor = "-".to_owned();
        let mut lag = "-".to_owned();
        let mut synced = false;
        let mut checked = 0;
        if let Some(s) = &self.accepted {
            cursor = s.revision.to_string();
            if let Some(gap) = revision.checked_sub(s.revision) {
                lag = gap.to_string();
                synced = gap == 0 && s.text == journal.encode();
            }
            checked = s.checked;
        }
        Ok(format!(
            "REPLICA {} connected={} primary={revision} replica={cursor} lag={lag} synced={synced} cues_checked={checked} emitter=false",
            words[1], !self.offline
        ))
    }

    fn receive(&mut self, journal: &Journal, revision: u64, text: String) -> Result<(), String> {
        if let Some(previous) = &self.accepted {
            if revision < previous.revision {
                return Err("révision de réplique périmée".into());
            }
            if revision == previous.revision && previous.text != text {
                return Err("contenus divergents pour la même révision".into());
            }
        }
        let source = journal.encode();
        if source != text {
            return Err("instantané différent du journal de référence".into());
        }
        let mut receiver = Session::decode(&text)?;
        if receiver.encode() != source {
            return Err("journal de réplique non canonique".into());
        }
        let checked = verify_frames(&source, &mut receiver.engine)?;
        // Commit only after all replay and output checks, discarding temporary engines.
        self.accepted = Some(Snapshot {
            revision,
            text,
            checked,
        });
        Ok(())
    }
}

fn verify_frames(source: &str, receiver: &mut Engine) -> Result<usize, String> {
    let mut reference = Session::decode(source)?.engine;
    let cues = reference.cue_addresses(MAX_PROBES);
    if reference.frames(0) != receiver.frames(0) {
        return Err("écart de sortie à froid".into());
    }
    for &(seq, cue) in &cues {
        for engine in [&mut reference, &mut *receiver] {
            engine.apply("STOP ALL", 0)?;
            engine.apply("BLIND OFF", 0)?;
            engine.apply("CLEAR", 0)?;
            engine.apply(&format!("GO {seq}:{cue}"), 0)?;
            // Never relay a linked cue to the video peer.
            engine.take_launch();
            engine.take_mapper_cue();
        }
        for ms in [0, 500, 2 * u64::from(u32::MAX)] {
            if reference.frames(ms) != receiver.frames(ms) {
                return Err(format!("écart de sortie {seq}:{cue} à {ms} ms"));
            }
        }
    }
    Ok(cues.len())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn show() -> Session {
        let mut show = Session::default();
        for cmd in [
            "PATCH 1 1 510 PAN16",
            "SELECT 1",
            "SET DIM 65535",
            "PRESET 1 PAN 4660",
            "USE 1",
            "STORE 1 1000",
            "LINK 1 MM 12",
            "STOREGROUP 1",
            "RECIPE 2:1 1 1",
            "CLEAR",
            "GO 1",
        ] {
            show.execute(cmd, 0).unwrap();
        }
        show
    }

    #[test]
    fn partition_catches_up_without_touching_primary() {
        let mut s = show();
        let mut r = Replica::default();
        let frame = s.engine.frames(500);
        let ok = r.command("REPLICA SYNC", &s.journal, 10).unwrap();
        assert!(ok.contains("synced=true cues_checked=2 emitter=false"));
        assert_eq!(frame, s.engine.frames(500));
        assert_eq!(s.engine.take_mapper_cue(), Some(12));
        r.command("REPLICA OFFLINE", &s.journal, 10).unwrap();
        s.execute("MASTER 1234", 501).unwrap();
        s.execute("MASTER 40000", 502).unwrap();
        assert!(r.command("REPLICA SYNC", &s.journal, 12).is_err());
        let lag = r.command("REPLICA STATUS", &s.journal, 12).unwrap();
        assert!(lag.contains("connected=false primary=12 replica=10 lag=2 synced=false"));
        let resumed = r.command("REPLICA ONLINE", &s.journal, 12).unwrap();
        assert!(resumed.contains("connected=true primary=12 replica=12 lag=0 synced=true"));
        assert_eq!(r.accepted.as_ref().unwrap().text, s.encode());
        assert!(r.command("REPLICA PROMOTE", &s.journal, 12).is_err());
    }

    #[test]
    fn corrupted_stale_conflicting_or_invalid_data_preserves_snapshot() {
        let mut s = show();
        let mut r = Replica::default();
        let old = s.encode();
        r.command("REPLICA SYNC", &s.journal, 10).unwrap();
        r.command("REPLICA SYNC", &s.journal, 10).unwrap();
        s.execute("MASTER 40000", 10).unwrap();
        assert!(r.command("REPLICA SYNC", &s.journal, 9).is_err());
        assert!(r.command("REPLICA SYNC", &s.journal, 10).is_err());
        let changed = s.encode().replace("40000", "40001");
        assert!(Session::decode(&changed).is_ok());
        assert!(r.receive(&s.journal, 11, changed).is_err());
        s.journal.record("GO 2:1".into());
        assert!(r.command("REPLICA SYNC", &s.journal, 11).is_err());
        let snapshot = r.accepted.unwrap();
        assert_eq!(snapshot.revision, 10);
        assert_eq!(snapshot.text, old);
    }

    #[test]
    fn rollback_uses_increasing_revision_even_for_shorter_content() {
        let mut s = show();
        let mut r = Replica::default();
        r.command("REPLICA SYNC", &s.journal, 10).unwrap();
        s.execute("UNDO", 0).unwrap();
        r.command("REPLICA SYNC", &s.journal, 11).unwrap();
        assert_eq!(r.accepted.unwrap().text, s.encode());
    }

    #[test]
    fn detects_receiver_divergence() {
        let s = show();
        let mut receiver = Session::decode(&s.encode()).unwrap();
        // Both render black before the first cue, only GO exposes the difference.
        receiver.execute("PRESET 1 PAN 99", 0).unwrap();
        assert!(verify_frames(&s.encode(), &mut receiver.engine).is_err());
    }
}
