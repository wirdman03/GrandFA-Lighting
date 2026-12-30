//! Read-only lists are derived off the rendering thread. Only the live
//! clock is sampled in the loop. The index is discarded after any edit.
use super::{Editor, Reply, Request, Session};
use lanterne::timecode::Index;

fn decimal<T: std::str::FromStr>(raw: &str) -> Result<T, String> {
    if raw.len() > 20 || !raw.bytes().all(|b| b.is_ascii_digit()) || raw.is_empty() {
        return Err("nombre décimal attendu".into());
    }
    raw.parse().map_err(|_| "nombre hors limites".into())
}

impl Editor {
    fn timeline_page(&mut self, fields: &[&str]) -> Reply {
        let ["TCVIEW", seq, from, offset, _] = fields else {
            return Err("séquence, début, position et identifiant attendus".into());
        };
        let (seq, from, offset) = (decimal(seq)?, decimal(from)?, decimal(offset)?);
        if self.points.as_ref().map(|p| p.0) != Some(self.revision) {
            self.points = None;
            let show = Session::decode(&self.journal.encode())?;
            self.points = Some((self.revision, Index::from(&show.engine.timeline)));
        }
        let index = &self.points.as_ref().unwrap().1;
        let (total, points) = index.page(seq, from, offset)?;
        let status = self.ask(Request::Line("TC STATUS".into()))?;
        let ["TC", "STATUS", mode, position, _] =
            *status.split_ascii_whitespace().collect::<Vec<_>>()
        else {
            return Err("état du lecteur absent".into());
        };
        Ok(format!("seq={seq} from={from} offset={offset} total={total} {mode} {position} points={points} revision={}", self.revision))
    }

    fn timeline_commit(&mut self, fields: &[&str]) -> Reply {
        let ["TCEDIT", expected, _, body @ ..] = fields else {
            return Err("révision et édition attendues".into());
        };
        if decimal::<u64>(expected)? != self.revision || self.revision == u64::MAX {
            return Err("révision périmée, relire la frise".into());
        }
        let record = format!("TCSET {}", body.join(" "));
        // This is one bounded, checked overlay. The editor is the sole
        // revision writer. TCSET contains no playback or external verbs.
        self.process(&record)?;
        Ok(format!("revision={}", self.revision))
    }

    pub(super) fn timeline_request(&mut self, cmd: &str) -> Reply {
        let read = cmd.split_whitespace().next() == Some("TCVIEW");
        let verb = if read { "TCVIEW" } else { "TCEDIT" };
        if cmd.len() >= 4000 || !cmd.bytes().all(|b| b.is_ascii_graphic() || b == b' ') {
            return Err(format!("{verb} #0 requête trop longue ou multiligne"));
        }
        let (cmd, extended) = if read {
            lanterne::cue_number::read_version(cmd)
        } else {
            (cmd, false)
        };
        let fields: Vec<_> = cmd.split_ascii_whitespace().collect();
        let tag = fields
            .get(if read { 4 } else { 2 })
            .and_then(|t| decimal::<u64>(t).ok())
            .ok_or_else(|| format!("{verb} #0 identifiant invalide"))?;
        let reply = if read {
            self.timeline_page(&fields)
        } else {
            self.timeline_commit(&fields)
        };
        let answer = reply
            .map(|r| format!("{verb} #{tag} {r}"))
            .map_err(|e| format!("{verb} #{tag} {e}"))?;
        lanterne::cue_number::numeric_view(extended, answer, verb, tag)
    }
}

/// The operator's request carries both the show revision and the local
/// calibration generation. The editor serializes show changes and ownership
/// of physical ports. The live timeline checks generation and transport in
/// the same turn as the actual update.
fn latency(cmd: &str, revision: u64, master: bool, send: impl FnOnce(String) -> Reply) -> Reply {
    let invalid = "TC LATENCY #0 requête incorrecte";
    if cmd.len() > 128 || !cmd.bytes().all(|b| b.is_ascii_graphic() || b == b' ') {
        return Err(invalid.into());
    }
    let fields = cmd.split_ascii_whitespace().collect::<Vec<_>>();
    let ["TC", "LATENCY", tag, args @ ..] = fields.as_slice() else {
        return Err(invalid.into());
    };
    let tag = decimal::<u64>(tag).map_err(|_| invalid)?;
    let prefix = format!("TC LATENCY #{tag}");
    let line = match args {
        [] => format!("TC LATENCY {tag}"),
        ["SET", show, generation, source, value] => {
            if decimal::<u64>(show) != Ok(revision) {
                return Err(format!("{prefix} révision périmée, relire les réglages"));
            }
            if master {
                return Err(format!(
                    "{prefix} retirer le maître de temps avant le réglage"
                ));
            }
            format!("TC LATENCY {tag} SET {generation} {source} {value}")
        }
        _ => {
            return Err(format!(
                "{prefix} lecture ou SET révision génération source décalage_ms attendu"
            ))
        }
    };
    let reply = send(line).map_err(|e| format!("{prefix} {e}"))?;
    let stopped = reply.split_ascii_whitespace().any(|f| f == "mode=STOPPED");
    Ok(format!(
        "{reply} revision={revision} editable={}",
        u8::from(stopped && !master)
    ))
}

impl Editor {
    pub(super) fn latency_request(&self, cmd: &str) -> Reply {
        let master =
            self.audio.master() || self.midi.has_master() || self.sockets.master().is_some();
        latency(cmd, self.revision, master, |line| {
            self.ask(Request::Line(line))
        })
    }
}

#[cfg(test)]
mod tests {
    use super::{latency, Request};
    use crate::control::Live;

    #[test]
    fn latency_operator_requires_local_authority_and_both_revisions() {
        for (master, line) in [
            (true, "TC LATENCY 5 SET 10 0 ART +35"),
            (false, "TC LATENCY 5 SET 9 0 ART +35"),
            (false, "TC LATENCY 5 SET 0 ART +35"),
            (false, "TC LATENCY 5 SET 10 0 ART +35 GO 1"),
            (false, "TC LATENCY 5 SET 10 0 ART +35\nGO 1"),
            (false, "TC LATENCY ,"),
            (false, "TC LATENCY 18446744073709551616"),
            (false, "TC LATENCY"),
        ] {
            assert!(latency(line, 10, master, |_| panic!(
                "unexpected live call for {line}"
            ))
            .is_err());
        }
        let mut live = Live {
            revision: 10,
            ..Live::default()
        };
        let mut ask =
            |line: &str, busy| latency(line, 10, busy, |cmd| live.apply(Request::Line(cmd), 50));
        let initial="TC LATENCY #1 generation=0 mode=STOPPED active=- motion=- raw_ms=- position_ms=0 mtc_ms=0 ltc_ms=0 art_ms=0 sync_ms=0 revision=10 editable=";
        assert_eq!(ask("TC LATENCY 1", true).unwrap(), format!("{initial}0"));
        assert_eq!(ask("TC LATENCY 1", false).unwrap(), format!("{initial}1"));
        assert_eq!(ask("TC LATENCY 2 SET 10 0 ART +35",false).unwrap(),
            "TC LATENCY #2 generation=1 mode=STOPPED active=- motion=- raw_ms=- position_ms=0 mtc_ms=0 ltc_ms=0 art_ms=35 sync_ms=0 revision=10 editable=1");
        assert!(ask("TC LATENCY 3 SET 10 0 ART -20", false)
            .unwrap_err()
            .starts_with("TC LATENCY #3 réglage périmé"));
        assert_eq!(live.revision, 10);
        live.apply(Request::Line("TC SYNC 500".into()), 50).unwrap();
        let result = latency("TC LATENCY 4", 10, false, |cmd| {
            live.apply(Request::Line(cmd), 100)
        })
        .unwrap();
        assert!(result.contains("active=SYNC motion=FORWARD raw_ms=500 position_ms=550"));
        assert!(result.ends_with(" revision=10 editable=0"));
        assert!(
            latency("TC LATENCY 5 SET 10 1 SYNC 250", 10, false, |cmd| live
                .apply(Request::Line(cmd), 100))
            .unwrap_err()
            .starts_with("TC LATENCY #5 arrêter le timecode")
        );
        assert_eq!(live.revision, 10);
    }
}
