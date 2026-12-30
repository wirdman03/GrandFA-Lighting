//! Correlated group edits. Only the canonical CREATEGROUPS statement
//! reaches the journal. The editor attaches the receipt after autosave.
use super::*;

impl Live {
    pub(super) fn create_groups(&mut self, line: &str, now: u64) -> Reply {
        if self.revision == u64::MAX || line.len() > 4096 {
            return Err("révision épuisée ou création trop longue".into());
        }
        let statement = if let Some(payload) = line.strip_prefix("GROUPEDIT ") {
            let mut fields = payload.splitn(3, ' ');
            if fields.next() != Some(self.revision.to_string().as_str()) {
                return Err("révision périmée, actualiser les groupes".into());
            }
            if !fields.next().is_some_and(sheet_tag) {
                return Err("numéro de requête invalide".into());
            }
            fields.next().ok_or("CREATEGROUPS attendu")?
        } else {
            line
        };
        if !statement.starts_with("CREATEGROUPS ") {
            return Err("CREATEGROUPS attendu".into());
        }
        self.engine.apply(statement, now)
    }
}

pub(super) fn receipt(cmd: &str, reply: Reply, revision: u64) -> String {
    let tag = cmd
        .split_whitespace()
        .nth(2)
        .filter(|s| sheet_tag(s))
        .unwrap_or("0");
    match reply {
        Err(e) if e.starts_with("commande appliquée ") => format!("ERR {e} #{tag}"),
        Err(e) => format!("ERR GROUPEDIT #{tag} {e}"),
        Ok(record) => {
            let fields = record.splitn(4, ' ').collect::<Vec<_>>();
            let ["CREATEGROUPS", first, mode, ids] = fields.as_slice() else {
                return format!(
                    "ERR commande appliquée revision={revision} mais reçu incomplet #{tag}"
                );
            };
            let count = match *mode {
                "ALL" => 1,
                "ODDEVEN" => 2,
                _ => ids.split(' ').count(),
            };
            format!("OK CREATEGROUPS #{tag} {first} {mode} count={count} revision={revision}")
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exhausted_revision_leaves_all_three_paths_closed_and_pages_available() {
        let mut live = Live::default();
        live.apply(Request::Line("PATCH 1 1 1 DIM".into()), 0)
            .unwrap();
        live.revision = u64::MAX;
        let mut send = |cmd: &str| live.apply(Request::Line(cmd.into()), 0);
        let edit = "CREATEGROUPS 1 ALL 1";
        assert!(send(edit).is_err());
        assert!(send(&format!("GRIDEDIT {} {edit}", u64::MAX)).is_err());
        assert!(send(&format!("GROUPEDIT {} 7 {edit}", u64::MAX)).is_err());
        assert_eq!(
            send("GROUPPAGE 1 7").unwrap(),
            format!("GROUPPAGE 1 #7 revision={}", u64::MAX)
        );
        assert_eq!(live.revision, u64::MAX);
    }

    #[test]
    fn tickets_identify_replies_but_never_authorize_a_different_edit_or_a_stale_revision() {
        let mut live = Live::default();
        let mut send = |cmd: &str| live.apply(Request::Line(cmd.into()), 0);
        send("PATCH 1 1 1 DIM").unwrap();
        for bad in [
            "GROUPEDIT 1 7 GROUP 1",
            "GROUPEDIT 1 7 STOREGROUP 1",
            "GROUPEDIT 1 7 GO 1",
            "GROUPEDIT 1 7 GRIDEDIT 1 CREATEGROUPS 1 ALL 1",
            "GROUPEDIT 1 7 CREATEGROUPS 1 ALL 1;STOP ALL",
            "GROUPEDIT 1 7 CREATEGROUPS 1 ALL 1\n2",
            "GROUPEDIT 1 7 CREATEGROUPS 1 ALL 1 1",
            "GROUPEDIT 1 7 CREATEGROUPS 1 ALL",
            "GROUPEDIT +1 7 CREATEGROUPS 1 ALL 1",
            "GROUPEDIT 01 7 CREATEGROUPS 1 ALL 1",
            "GROUPEDIT 1 0 CREATEGROUPS 1 ALL 1",
            "GROUPEDIT 1 07 CREATEGROUPS 1 ALL 1",
            "GROUPEDIT 1 18446744073709551616 CREATEGROUPS 1 ALL 1",
            "GRIDEDIT 1 GROUPEDIT 1 7 CREATEGROUPS 1 ALL 1",
            "GRIDEDIT 1 GROUPPAGE 1 7",
            "PROGEDIT 1 CREATEGROUPS 1 ALL 1",
        ] {
            assert!(send(bad).is_err(), "{bad}");
            assert_eq!(send("GROUPPAGE 1 7").unwrap(), "GROUPPAGE 1 #7 revision=1");
        }
        let cmd = "GROUPEDIT 1 7 CREATEGROUPS 1 ALL 1";
        assert_eq!(send(cmd).unwrap(), "CREATEGROUPS 1 ALL 1");
        assert!(send(cmd).is_err());
        assert!(send("GRIDEDIT 1 CREATEGROUPS 2 ALL 1").is_err());
        assert_eq!(
            send("GROUPPAGE 1 7").unwrap(),
            "GROUPPAGE 1 #7 1@1 revision=2"
        );
    }
}
