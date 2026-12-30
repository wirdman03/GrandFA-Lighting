//! Master commands run on the editor thread. The only possible write is a
//! checked, ordinary BATCH and the transport path cannot enter this branch.
use super::{Editor, Reply, Request, Session};
use lanterne::collaboration::{Reply as Decision, Ticket};

impl Editor {
    fn publish_collaboration(&mut self, ticket: &Ticket) -> Reply {
        let command = ticket.command();
        // Same BATCH candidate and post-edit housekeeping as Editor::process.
        // Check the permission *after* reconstruction, immediately before
        // asking the single live writer for a revision-guarded replacement.
        let previous = self.revision;
        let (next, response) = Session::decode(&self.journal.encode())?.stage_action(command)?;
        if ticket.blind_only() {
            let state = self.ask(Request::Line("ACTIONSTATE".into()))?;
            let grid = self.ask(Request::Line("GRIDVIEW SIGNED".into()))?;
            ticket.verify_blind(
                &state,
                &grid,
                self.revision,
                self.editing_origin.elapsed().as_millis() as u64,
            )?;
        } else {
            ticket.verify_publication(
                self.revision,
                self.editing_origin.elapsed().as_millis() as u64,
            )?;
        }
        let result = self.replace(next, true)?;
        self.after_edit(command, previous, format!("{response} {result}"))
    }

    // The guest's text never enters this grammar. Retrieve only the
    // canonical body of the master's existing, unexpired review.
    fn proposal_diff(&mut self, cmd: &str, now: u64) -> Reply {
        let invalid = "COLLAB DIFF #0 commande incorrecte";
        if cmd.len() > 160 || !cmd.bytes().all(|c| c.is_ascii_graphic() || c == b' ') {
            return Err(invalid.into());
        }
        let fields: Vec<_> = cmd.split(' ').collect();
        let ["COLLAB", "DIFF", session, id, base, tag, u, ms, target] = fields.as_slice() else {
            return Err(invalid.into());
        };
        let numeric = |s: &str| {
            s.parse::<u64>()
                .ok()
                .filter(|n| n.to_string() == s)
                .ok_or(invalid)
        };
        let (session, id, base, tag) = (
            numeric(session)?,
            numeric(id)?,
            numeric(base)?,
            numeric(tag)?,
        );
        if tag == 0 {
            return Err(invalid.into());
        }
        let prefix = format!("COLLAB DIFF #{tag}");
        let (until, body) = self
            .editing
            .projection(session, id, base, &self.journal, self.revision, now)
            .map_err(|e| format!("{prefix} REVIEW {e}"))?;
        let result = self
            .actions(&format!("ACTIONDIFF {base} {tag} {u} {ms} {target} {body}"))
            .map_err(|e| e.replacen("ACTIONDIFF", "COLLAB DIFF", 1))?;
        if self.editing_origin.elapsed().as_millis() >= u128::from(until) {
            return Err(format!("{prefix} REVIEW aperçu du maître expiré"));
        }
        let data = result
            .strip_prefix(&format!("ACTIONDIFF #{tag} "))
            .ok_or(invalid)?;
        Ok(format!(
            "{prefix} session={session} proposal={id} until={until} {data}"
        ))
    }

    fn peer_request(&mut self, cmd: &str, now: u64) -> Reply {
        // A transport adds the correlation number and the three assigned
        // identifiers. Parse no nested commands, even from local clients.
        let invalid = "COLLAB REQUEST #0 requête de poste incorrecte";
        if cmd.len() > 2350 || !cmd.bytes().all(|b| b.is_ascii_graphic() || b == b' ') {
            return Err(invalid.into());
        }
        let (tag, body) = cmd
            .strip_prefix("COLLAB REQUEST ")
            .and_then(|s| s.split_once(' '))
            .ok_or(invalid)?;
        if tag.len() > 20 || !tag.bytes().all(|b| b.is_ascii_digit()) {
            return Err(invalid.into());
        }
        let tag: u64 = tag.parse().map_err(|_| invalid)?;
        if tag == 0 {
            return Err(invalid.into());
        }
        let line = format!("COLLAB PEER {body}");
        let prefix = format!("COLLAB REQUEST #{tag}");
        self.editing
            .peer(&line, &self.journal, self.revision, now)
            .map(|s| format!("{prefix} {s}"))
            .map_err(|e| format!("{prefix} {e}"))
    }

    pub(super) fn collaborate(&mut self, cmd: &str) -> Reply {
        let now = self.editing_origin.elapsed().as_millis() as u64;
        let verb = cmd.split_ascii_whitespace().nth(1).unwrap_or("");
        match verb {
            "DIFF" => return self.proposal_diff(cmd, now),
            "REQUEST" => return self.peer_request(cmd, now),
            "PEER" => {
                return self
                    .editing
                    .peer(cmd, &self.journal, self.revision, now)
                    .map_err(|e| format!("COLLAB PEER {e}"))
            }
            "OPEN" | "STATUS" | "CHECK" | "SCOPE" | "CLOSE" | "GRANT" | "REVOKE" | "PREVIEW"
            | "LIST" | "ACCEPT" | "REJECT" => (),
            _ => return Err("COLLAB UNKNOWN commande du maître inconnue".into()),
        }
        match self
            .editing
            .master(cmd, &self.journal, self.revision, now)
            .map_err(|e| format!("COLLAB {verb} {e}"))?
        {
            Decision::Text(text) => Ok(text),
            Decision::Apply(ticket) => {
                // Do not propagate errors until the actual resulting revision
                // has been observed. A failed autosave cannot undo a commit.
                let result = self.publish_collaboration(&ticket);
                let receipt = self
                    .editing
                    .finish(ticket, self.revision)
                    .map_err(|e| format!("COLLAB ACCEPT {e}"))?;
                match result {
                    Ok(_) => Ok(receipt),
                    Err(e) => Err(format!("COLLAB ACCEPT {e}")),
                }
            }
        }
    }
}
