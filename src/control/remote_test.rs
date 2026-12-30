//! A simulated MIDI or OSC gesture must still designate what the desk showed.
use super::{sheet_tag, Live, Reply};

fn ticket(cmd: &str) -> &str {
    cmd.split_whitespace()
        .nth(2)
        .filter(|id| sheet_tag(id))
        .unwrap_or("0")
}

// Do not publish a success before the editor has stored the canonical
// statement and attempted autosave. Neither paths nor packet data are echoed.
pub(super) fn receipt(cmd: &str, reply: Reply, revision: u64) -> String {
    let tag = ticket(cmd);
    match reply {
        Err(e) if e.starts_with("commande appliquée ") => format!("ERR {e} #{tag}"),
        Err(e) => format!("ERR REMOTE EDIT #{tag} {e}"),
        Ok(record) => {
            let mut fields = record.split_ascii_whitespace();
            match (fields.next(), fields.next(), fields.next()) {
                (Some("REMOTE"), Some(kind @ ("BIND" | "UNBIND")), Some(id)) => {
                    format!("OK REMOTE EDIT #{tag} {kind} {id} revision={revision}")
                }
                _ => {
                    format!("ERR commande appliquée revision={revision} mais reçu incomplet #{tag}")
                }
            }
        }
    }
}

impl Live {
    // Read the descriptors and their revision in one turn, including an
    // empty list. A later STATE response cannot provide this guarantee.
    pub(super) fn remote_list(&mut self, line: &str, now: u64) -> Reply {
        let tag = ticket(line);
        let header = format!("REMOTE LIST #{tag}");
        if tag == "0" || line != format!("REMOTE LIST {tag} CUES3") {
            return Err(format!("{header} numéro de requête et CUES3 attendus"));
        }
        let report = self.engine.apply("REMOTE LIST", now)?;
        let rows = report
            .strip_prefix("REMOTE LIST")
            .ok_or("liste de liaisons illisible")?;
        let count = rows.split_ascii_whitespace().count();
        Ok(format!(
            "{header} revision={} count={count}{rows}",
            self.revision
        ))
    }
    pub(super) fn remote_edit(&mut self, line: &str, now: u64) -> Reply {
        let tag = ticket(line);
        if tag == "0"
            || line.len() > 512
            || !line.is_ascii()
            || line.bytes().any(|c| c.is_ascii_control() || c == b';')
            || line.split(' ').any(str::is_empty)
        {
            return Err("requête de liaison invalide".into());
        }
        if self.revision == u64::MAX {
            return Err("révisions épuisées".into());
        }
        let body = line
            .strip_prefix(&format!("REMOTE EDIT {tag} {} ", self.revision))
            .ok_or("révision périmée, relire les liaisons")?;
        let mut parts = body.split(' ');
        if !matches!(parts.next(), Some("BIND" | "UNBIND")) || !parts.next().is_some_and(sheet_tag)
        {
            return Err("affectation ou retrait numéroté attendu".into());
        }
        // Only the ordinary command is returned for journal replay. The
        // request number and comparison disappear before recording.
        self.engine.apply(&format!("REMOTE {body}"), now)
    }
    pub(super) fn remote_simulation(&mut self, line: &str, now: u64) -> Option<Reply> {
        let mut fields = line.split_whitespace();
        let (_, verb) = (fields.next()?, fields.next()?);
        let id = match verb {
            "STATE" => Some(fields.next()?),
            "TEST" => None,
            _ => return None,
        };
        // REMOTE STATE id without a request number stays a legacy query.
        let tag = fields.next()?;
        if !sheet_tag(tag) {
            return Some(Err(format!("REMOTE {verb} #0 numéro de requête invalide")));
        }
        let header = format!("REMOTE {verb} #{tag}");
        if line.len() > 384
            || !line.is_ascii()
            || line.split(' ').any(str::is_empty)
            || line.bytes().any(|c| c.is_ascii_control())
        {
            return Some(Err(format!("{header} requête invalide")));
        }
        let result = if let Some(id) = id {
            match (fields.next(), fields.next()) {
                (None, None) => self
                    .engine
                    .remote_review(id, now)
                    .map(|data| format!("{data} revision={}", self.revision)),
                (Some("FEEDBACK"), None) => {
                    self.engine.remote_snapshot(id, now).map(|(data, packet)| {
                        format!("{data} revision={} feedback={packet}", self.revision)
                    })
                }
                _ => Err("liaison, numéro de requête et éventuellement FEEDBACK attendus".into()),
            }
        } else if self.revision == u64::MAX
            || fields.next() != Some(self.revision.to_string().as_str())
        {
            Err("révision périmée, relire la liaison".into())
        } else {
            let args: Vec<_> = fields.take(7).collect();
            self.engine.remote_test(&args, now)
        };
        Some(match result {
            Ok(data) => Ok(format!("{header} {data}")),
            Err(message) => Err(format!("{header} {message}")),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::control::Request;

    fn send(live: &mut Live, line: &str) -> Reply {
        live.apply(Request::Line(line.into()), 100)
    }

    fn rig() -> Live {
        let mut live = Live::default();
        for line in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 65535",
            "STORE 1 0",
            "SET DIM 32896",
            "STORE 2 0",
            "CLEAR",
            "LINK 1 MM 18",
            "ASSIGN 1:1 1:1",
            "ASSIGN 2:1 1:2",
            "REMOTE BIND 1 42 NOTE 1 60 EXEC 1 DOWN SOLO",
            "REMOTE BIND 2 43 OSC 2F476F B GO 1:1",
        ] {
            send(&mut live, line).unwrap();
        }
        live
    }

    #[test]
    fn edit_targets_the_complete_snapshot_and_returns_a_replayable_statement() {
        let mut live = rig();
        let rev = live.revision;
        let before = send(&mut live, "REMOTE LIST 8 CUES3").unwrap();
        assert!(before.starts_with(&format!("REMOTE LIST #8 revision={rev} count=2 1@42@")));
        let edit = format!("REMOTE EDIT 105 {rev} UNBIND 2");
        assert!(lanterne::session::persistent(&edit));
        assert!(!lanterne::session::persistent("REMOTE LIST 8 CUES3"));
        let record = send(&mut live, &edit).unwrap();
        assert_eq!(record, "REMOTE UNBIND 2");
        assert_eq!(live.revision, rev + 1);
        assert_eq!(
            receipt(&edit, Ok(record), live.revision),
            format!("OK REMOTE EDIT #105 UNBIND 2 revision={}", rev + 1)
        );
        let after = send(&mut live, "REMOTE LIST 8 CUES3").unwrap();
        assert!(!after.contains(" 2@"));
        assert!(send(&mut live, &edit).is_err());
        assert_eq!(after, send(&mut live, "REMOTE LIST 8 CUES3").unwrap());
        assert_eq!(
            receipt(
                &edit,
                Err("commande appliquée revision=13 mais AUTOSAVE suspendu".into()),
                13
            ),
            "ERR commande appliquée revision=13 mais AUTOSAVE suspendu #105"
        );
        live.revision = u64::MAX;
        assert!(send(&mut live, "REMOTE EDIT 4 18446744073709551615 UNBIND 1").is_err());
        assert!(send(&mut live, "REMOTE LIST 5 CUES3")
            .unwrap()
            .contains("1@42@"));
    }
    #[test]
    fn a_review_does_not_consume_a_video_event_and_keeps_the_old_wire_protocol() {
        let mut live = rig();
        let rev = live.revision;
        let legacy = send(&mut live, "REMOTE STATE 1").unwrap();
        assert_eq!(
            legacy,
            "REMOTE STATE id=1 source=42 held=0 available=1 active=0 level=0"
        );
        assert_eq!(send(&mut live,"REMOTE STATE 1 17").unwrap(),
            format!("REMOTE STATE #17 id=1 source=42 held=0 available=1 active=0 level=0 route=1@42@NOTE:1:60@EXEC:1:DOWN:SOLO page=1 target=1:1 revision={rev}"));
        let go = format!("REMOTE TEST 18 {rev} 2 - - 43 OSC 2F476F002C540000");
        assert_eq!(
            send(&mut live, &go).unwrap(),
            "REMOTE TEST #18 id=2 edge=DOWN"
        );
        assert!(send(&mut live, "REMOTE STATE 2 19")
            .unwrap()
            .contains("route=2@43@OSC:2F476F:B@GO:1:1 page=- target=-"));
        assert_eq!(live.engine.take_launch(), Some((1, 1)));
        assert_eq!(live.engine.take_mapper_cue(), Some(18));
        assert_eq!(
            send(&mut live, &go).unwrap(),
            "REMOTE TEST #18 id=2 edge=HOLD"
        );
        assert_eq!(live.engine.take_launch(), None);
        assert_eq!(live.revision, rev);
    }

    #[test]
    fn ticketed_feedback_uses_one_level_and_never_consumes_a_launch() {
        let mut live = rig();
        let rev = live.revision;
        let view = send(&mut live, "REMOTE STATE 1 72").unwrap();
        assert_eq!(
            send(&mut live, "REMOTE STATE 1 72 FEEDBACK").unwrap(),
            format!("{view} feedback=MIDI 803C00")
        );
        assert_eq!(
            send(&mut live, "REMOTE FEEDBACK 1").unwrap(),
            "REMOTE RETURN 42 MIDI 803C00"
        );
        for line in [
            "REMOTE STATE 1 73 FEEDBACK EXTRA",
            "REMOTE STATE 1 73 FEED",
            "REMOTE STATE 1 73  FEEDBACK",
            "REMOTE STATE 1 73 FEEDBACK FEEDBACK",
            "REMOTE STATE 1 73 FEEDBACK;GO",
        ] {
            assert!(send(&mut live, line)
                .unwrap_err()
                .starts_with("REMOTE STATE #73 "));
        }
        let go = format!("REMOTE TEST 74 {rev} 2 - - 43 OSC 2F476F002C540000");
        send(&mut live, &go).unwrap();
        let snapshot = send(&mut live, "REMOTE STATE 2 75 FEEDBACK").unwrap();
        assert!(snapshot.contains("held=1 available=1 active=1 level=65535"));
        assert!(snapshot.ends_with(&format!("revision={rev} feedback=OSC 2F476F002C540000")));
        assert_eq!(live.engine.take_launch(), Some((1, 1)));
        assert_eq!(live.engine.take_mapper_cue(), Some(18));
        assert_eq!(live.revision, rev);
    }

    #[test]
    fn invalid_messages_do_not_take_an_edge_or_fire_a_different_binding() {
        let mut live = rig();
        let rev = live.revision;
        for tail in [
            "1 2 1:1 42 MIDI 903C7F",
            "1 1 1:2 42 MIDI 903C7F",
            "1 - - 42 MIDI 903C7F",
            "1 1 1:1 43 OSC 2F476F002C540000",
            "1 1 1:1 42 MIDI 903D7F",
            "1 1 1:1 42 MIDI 903C7F ; GO 1",
            "2 - - 43 OSC 2F476F002C69000000000001",
            "2 - - 43 OSC FF",
            "2 - - 43 MIDI 903C7F",
            "2 - - 42 OSC 2F476F002C540000",
            "2 - - 43 OSC 2F476F002C540000 EXTRA",
            "0 1 1:1 42 MIDI 903C7F",
        ] {
            let error = send(&mut live, &format!("REMOTE TEST 71 {rev} {tail}")).unwrap_err();
            assert!(error.starts_with("REMOTE TEST #71 "), "{error}");
            assert_eq!(live.engine.take_launch(), None);
            for id in [1, 2] {
                assert!(send(&mut live, &format!("REMOTE STATE {id}"))
                    .unwrap()
                    .contains("held=0"));
            }
        }
        for bad in [
            "REMOTE STATE 2 0",
            "REMOTE TEST 01 1",
            "REMOTE STATE 2 +3",
            "REMOTE STATE 2 4 GO",
            "REMOTE TEST 18446744073709551616 0",
        ] {
            assert!(send(&mut live, bad).is_err(), "{bad}");
        }
        assert_eq!(live.revision, rev);
        assert_eq!(
            send(
                &mut live,
                &format!("REMOTE TEST 71 {rev} 1 1 1:1 42 MIDI 903C7F")
            )
            .unwrap(),
            "REMOTE TEST #71 id=1 edge=DOWN"
        );
        assert_eq!(live.engine.frames(100)[&1][0], 255);
        send(&mut live, "REMOTE UP 42 NOTE 1 60").unwrap();
        assert_eq!(live.engine.frames(100)[&1][0], 0);
    }
}
