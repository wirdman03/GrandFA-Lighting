//! Revision-bound single-key inspections for the parts and video editors.
use super::{sheet_tag, Live, Reply};

impl Live {
    pub(super) fn attribute_snapshot(&self, verb: &str, line: &str, now: u64) -> Reply {
        let tag = line
            .split_whitespace()
            .nth(1)
            .filter(|s| sheet_tag(s))
            .ok_or_else(|| format!("{verb} #0 numéro de requête invalide"))?;
        let prefix = format!("{verb} #{tag}");
        if line.len() > 128 || !line.is_ascii() {
            return Err(format!("{prefix} requête invalide"));
        }
        let fields: Vec<_> = line.split(' ').collect();
        let [command, number, revision, args @ ..] = fields.as_slice() else {
            return Err(format!("{prefix} requête, révision et cible attendues"));
        };
        if *command != verb || *number != tag || line.bytes().any(|c| c.is_ascii_control()) {
            return Err(format!("{prefix} requête invalide"));
        }
        if *revision != self.revision.to_string() || self.revision == u64::MAX {
            return Err(format!("{prefix} révision différente, actualiser la vue"));
        }
        match (verb, args) {
            ("PLAYTRACK", [cue, fixture, attribute]) => {
                self.engine.playing_track(cue, fixture, attribute, now)
            }
            ("ROUTEMIX", [fixture, attribute]) => self.engine.route_mix(fixture, attribute, now),
            _ => Err("cible invalide".into()),
        }
        .map(|body| format!("{prefix} {body} revision={revision}"))
        .map_err(|e| format!("{prefix} {e}"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::control::Request;
    use lanterne::session::persistent;

    fn send(desk: &mut Live, line: &str) -> Reply {
        desk.apply(Request::Line(line.into()), 100)
    }

    fn rig() -> Live {
        let mut desk = Live::default();
        for line in [
            "PATCH 7 1 1 DIM16",
            "SELECT 7",
            "SET DIM 30500",
            "STORE 2:5 500 100",
            "CLEAR",
            "LINK 2:5 MM 19",
            "GO 2:5",
        ] {
            send(&mut desk, line).unwrap();
        }
        desk
    }

    #[test]
    fn read_neither_consumes_an_event_nor_claims_a_new_revision() {
        let mut desk = rig();
        let rev = desk.revision;
        let req = format!("PLAYTRACK 784 {rev} 2:5 7 DIM");
        assert!(!persistent(&req));
        let expected = format!("PLAYTRACK #784 cue=2:5 key=7@DIM order=1 ticks=0 rate=100 held=0 gain=65535 a=500:100:LEVEL:0:0:30500:- r=- revision={rev}");
        assert_eq!(send(&mut desk, &req).unwrap(), expected);
        assert_eq!(send(&mut desk, &req).unwrap(), expected);
        assert_eq!(desk.revision, rev);
        // The launch receipt names the sequence and first DMX universe.
        assert_eq!(desk.engine.take_launch(), Some((2, 1)));
        assert_eq!(desk.engine.take_mapper_cue(), Some(19));
        send(&mut desk, "GO 2:5").unwrap();
        assert!(send(&mut desk, &req).unwrap().contains(" order=2 "));
        send(&mut desk, "PARTTIME 2:5 4 6000 2000").unwrap();
        assert!(send(&mut desk, &req)
            .unwrap_err()
            .starts_with("PLAYTRACK #784 révision"));
        assert_eq!(desk.revision, rev + 1);
    }

    #[test]
    fn route_mix_is_a_private_read_of_the_requested_revision() {
        let mut desk = rig();
        send(&mut desk, "ROUTE 7 DIM ARTNET 7 11 2 80 HOLD 100 FADE 300").unwrap();
        // The route edit predates the launch under observation.
        send(&mut desk, "GO 2:5").unwrap();
        let rev = desk.revision;
        let req = format!("ROUTEMIX 91 {rev} 7 DIM");
        assert!(!persistent(&req));
        let first = send(&mut desk, &req).unwrap();
        assert!(
            first.starts_with("ROUTEMIX #91 now=100 bus=0:0 dmx=1:1:0:2:0 count=1 "),
            "{first}"
        );
        assert!(first.ends_with(&format!(" revision={rev}")));
        assert_eq!(send(&mut desk, &req).unwrap(), first);
        for target in [
            "7", "07 DIM", "7 DIM X", "7  DIM", "7 PAN", "9 DIM", "7\tDIM", "7 dim", "7 DIM\n",
        ] {
            let bad = format!("ROUTEMIX 91 {rev} {target}");
            assert!(
                send(&mut desk, &bad)
                    .unwrap_err()
                    .starts_with("ROUTEMIX #91 "),
                "{bad:?}"
            );
        }
        assert!(send(&mut desk, &format!("ROUTEMIX 01 {rev} 7 DIM"))
            .unwrap_err()
            .starts_with("ROUTEMIX #0 "));
        assert_eq!(desk.revision, rev);
        assert_eq!(desk.engine.take_launch(), Some((2, 1)));
        assert_eq!(desk.engine.take_mapper_cue(), Some(19));
        send(&mut desk, "PARTTIME 2:5 4 6000 2000").unwrap();
        assert!(send(&mut desk, &req)
            .unwrap_err()
            .starts_with("ROUTEMIX #91 révision"));
    }

    #[test]
    fn rejects_bad_tokens_missing_targets_and_other_cues_with_a_receipt() {
        let mut desk = rig();
        let rev = desk.revision;
        for fields in [
            "1:5 7 DIM",
            "2:4 7 DIM",
            "2:5 8 DIM",
            "2:5 7 PAN",
            "2:5 7 MISSING",
            "02:5 7 DIM",
            "2:5 07 DIM",
            "2:5 7",
            "2:5 7 DIM MORE",
            "2:5 7\tDIM",
            "2:5 7 DIM\0",
            "2:5  7 DIM",
            "2:5 7 É",
        ] {
            let reply = send(&mut desk, &format!("PLAYTRACK 1 {rev} {fields}")).unwrap_err();
            assert!(reply.starts_with("PLAYTRACK #1 "), "{reply}");
        }
        for tag in ["0", "01", "+1", "18446744073709551616", "xyz"] {
            let reply = send(&mut desk, &format!("PLAYTRACK {tag} {rev} 2:5 7 DIM")).unwrap_err();
            assert!(reply.starts_with("PLAYTRACK #0 "), "{reply}");
        }
        assert_eq!(desk.revision, rev);
        assert_eq!(desk.engine.take_launch(), Some((2, 1)));
        assert_eq!(desk.engine.take_mapper_cue(), Some(19));
        desk.revision = u64::MAX;
        assert!(send(&mut desk, &format!("PLAYTRACK 1 {} 2:5 7 DIM", u64::MAX)).is_err());
    }
}
