//! Merge render and persistence snapshots at the single command owner.
//! Never read the filesystem or recreate the history for this display.
use super::{sheet_tag, Editor, Live, Reply, Request};

#[derive(Default)]
pub(super) struct Receipts {
    main: Option<(u64, &'static str)>,
    pub(super) auto_failed: bool,
}

impl Receipts {
    pub(super) fn saved(&mut self, revision: u64, ok: bool) {
        self.main = Some((revision, if ok { "SAVED" } else { "ERROR" }));
    }

    pub(super) fn loaded(&mut self, revision: u64) {
        self.main = Some((revision, "LOADED"));
    }

    fn primary(&self, revision: u64) -> &'static str {
        match self.main {
            Some((_, "ERROR")) => "ERROR",
            Some((r, event)) if r == revision => event,
            None if revision == 0 => "NEW",
            _ => "CHANGED",
        }
    }
}

impl Live {
    pub(super) fn desk_snapshot(&self, line: &str, now: u64) -> Reply {
        let (line, extended) = lanterne::cue_number::read_version(line);
        let invalid = "DESKVIEW #0 numéro de requête incorrect";
        if line.len() > 64 {
            return Err(invalid.into());
        }
        let mut fields = line.split(' ');
        if fields.next() != Some("DESKVIEW") {
            return Err(invalid.into());
        }
        let tag = fields.next().filter(|s| sheet_tag(s)).ok_or(invalid)?;
        let number = |s: &str| s.parse::<u16>().ok().filter(|v| v.to_string() == s);
        let (a, b, transport) = match (
            fields.next().and_then(number),
            fields.next().and_then(number),
            fields.next(),
        ) {
            (Some(a), Some(b), None) => (a, b, false),
            (Some(a), Some(b), Some("TRANSPORT")) if extended && fields.next().is_none() => {
                (a, b, true)
            }
            _ => return Err(format!("DESKVIEW #{tag} deux pistes attendues")),
        };
        let mut snapshot = format!(
            "DESKVIEW #{tag} revision={} {}",
            self.revision,
            self.engine.desk_view([a, b], now)
        );
        if transport {
            // The two stamps belong to these exact tracks, not to a later
            // render turn in which a manual GO or FOLLOW could have advanced.
            let [first, second] = [a, b].map(|sid| self.engine.transport_stamp(sid).unwrap_or(0));
            snapshot.push_str(&format!(" transport={first},{second}"));
        }
        lanterne::cue_number::numeric_view(extended, snapshot, "DESKVIEW", tag)
    }
}

impl Editor {
    pub(super) fn desk_report(&self, cmd: &str) -> Reply {
        let snapshot = self.ask(Request::Line(cmd.to_owned()))?;
        let (undo, redo) = self.journal.counts();
        let primary = self.receipts.primary(self.revision);
        let auto = if self.receipts.auto_failed {
            "ERROR"
        } else if self.autosave {
            "ON"
        } else {
            "OFF"
        };
        let (tracks, transport) =
            snapshot.split_at(snapshot.rfind(" transport=").unwrap_or(snapshot.len()));
        Ok(format!(
            "{tracks} undo={undo} redo={redo} main={primary} auto={auto}{transport}"
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn receipts_belong_to_one_revision_and_failed_writes_stay_visible() {
        let mut p = Receipts::default();
        assert_eq!(p.primary(0), "NEW");
        assert_eq!(p.primary(1), "CHANGED");
        p.saved(1, true);
        assert_eq!(p.primary(1), "SAVED");
        assert_eq!(p.primary(2), "CHANGED");
        p.saved(2, false);
        assert_eq!(p.primary(2), "ERROR");
        assert_eq!(p.primary(3), "ERROR");
        p.loaded(4);
        assert_eq!(p.primary(4), "LOADED");
        assert_eq!(p.primary(5), "CHANGED");
    }

    #[test]
    fn status_cannot_be_an_edit() {
        let mut live = Live::default();
        let mut run = |cmd: &str| live.apply(Request::Line(cmd.into()), 13);
        run("PATCH 2 1 1 DIM").unwrap();
        let check = "DESKVIEW 18446744073709551615 0 65535";
        assert!(!lanterne::session::persistent(check));
        let before = run(check).unwrap();
        assert!(before.starts_with("DESKVIEW #18446744073709551615 revision=1 patch=1"));
        for cmd in [
            "DESKVIEW",
            "DESKVIEW 0 1 2",
            "DESKVIEW 18446744073709551616 1 2",
            "DESKVIEW 1 1",
            "DESKVIEW 1 2 03",
            "DESKVIEW 1 2 65536",
            "DESKVIEW 1 1 -1",
            "DESKVIEW 11 1 2 ; STOP ALL",
            "DESKVIEW 1 1  2",
            "DESKVIEW 1 1 2 TRANSPORT",
            "DESKVIEW 1 1 2 CUES3 TRANSPORT",
            "DESKVIEW 1 1 2 TRANSPORT TRANSPORT CUES3",
            "DESKVIEW 1 1 2 TRANSPORT  CUES3",
            "DESKVIEW 1 1 2 TRANSPORT CUES3 CUES3",
            "DESKVIEW 1 1 2 TRANSPORT CUES3 ; STOP ALL",
        ] {
            assert!(run(cmd).unwrap_err().starts_with("DESKVIEW #"), "{cmd}");
        }
        assert_eq!(run(check).unwrap(), before);
    }

    #[test]
    fn transport_tracks_are_read_in_order_without_consuming_a_launch() {
        let mut live = Live::default();
        let mut send = |cmd: &str| live.apply(Request::Line(cmd.into()), 0).unwrap();
        for cmd in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 12345",
            "STORE 65535:0.125 0",
            "STORE 2:1 0",
            "CLEAR",
        ] {
            send(cmd);
        }
        assert!(send("DESKVIEW 1 65535 2 TRANSPORT CUES3").ends_with(" transport=0,0"));
        send("GO 2:1");
        send("HOLDSEQ 2 ON");
        send("GO 65535:0.125");
        let plain = send("DESKVIEW 2 65535 2 CUES3");
        assert!(plain.contains(" 65535@RUNNING@0.125@"));
        assert!(plain.contains(" 2@HELD@1@"));
        assert!(!plain.contains("transport="));
        assert_eq!(
            send("DESKVIEW 2 65535 2 TRANSPORT CUES3"),
            format!("{plain} transport=1,2")
        );
        assert!(send("DESKVIEW 3 2 65535 TRANSPORT CUES3").ends_with(" transport=2,1"));
        assert!(send("DESKVIEW 4 2 2 TRANSPORT CUES3").ends_with(" transport=2,2"));
        assert!(send("DESKVIEW 5 9 0 TRANSPORT CUES3").ends_with(" transport=0,0"));
        assert_eq!(live.revision, 6);
        assert_eq!(live.engine.take_launch(), Some((65535, 1)));
    }
}
