//! Macro editing stays on the command worker. Inspection and dry runs must
//! not replace the live engine, invalidate feedback or publish a new revision.
mod diff;
use super::{Editor, Journal, Reply, Request, Session};
use lanterne::actions::{definition, normalize};
use std::fmt::Write;

fn hex(body: Option<&str>) -> String {
    let Some(body) = body else {
        return "-".to_owned();
    };
    let mut out = String::with_capacity(body.len() * 2);
    for c in body.bytes() {
        write!(out, "{c:02X}").unwrap();
    }
    out
}

fn number<T: std::str::FromStr>(s: &str) -> Result<T, String> {
    if s.is_empty() || !s.bytes().all(|c| c.is_ascii_digit()) {
        return Err("nombre décimal attendu".into());
    }
    s.parse().map_err(|_| "nombre hors limites".into())
}

struct Plan<'a> {
    op: &'a str,
    id: u16,
    exists: bool,
    body: String,
}
impl<'a> Plan<'a> {
    fn parse(journal: &Journal, action: &'a str) -> Result<Self, String> {
        let (op, payload) = action.split_once(' ').ok_or("opération incomplète")?;
        let (id, body) = match op {
            "BATCH" => (0, normalize(payload)?),
            "MACRO" => definition(action)?,
            "RUN" | "UNMACRO" => {
                let n = number::<u16>(payload.trim())?;
                let body = journal.macros().get(&n).ok_or("macro absente")?;
                (n, body.clone())
            }
            _ => {
                return Err(
                    "seules les opérations MACRO, UNMACRO, RUN et BATCH sont admises".into(),
                )
            }
        };
        Ok(Self {
            op,
            id,
            body,
            exists: journal.macros().contains_key(&id),
        })
    }
    fn check(&self, journal: &Journal, tag: u64, revision: u64) -> Reply {
        if matches!(self.op, "BATCH" | "RUN") {
            let mut detached = Session::decode(&journal.encode())?;
            lanterne::actions::batch(&mut detached.engine, &self.body)?;
        }
        Ok(format!(
            "ACTIONCHECK #{tag} op={} id={} exists={} steps={} body={} revision={revision}",
            self.op,
            self.id,
            u8::from(self.exists),
            self.body.split(';').count(),
            hex(Some(&self.body))
        ))
    }
}

impl Editor {
    fn action_page(&self, id: u16, start: u16, tag: u64) -> Reply {
        let state = self.ask(Request::Line("ACTIONSTATE".into()))?;
        let rows = self.journal.macros();
        let mut response = format!(
            "ACTIONVIEW #{tag} id={id} start={start} total={} {state} body={}",
            rows.len(),
            hex(rows.get(&id).map(String::as_str))
        );
        for (n, body) in rows.iter().skip(usize::from(start)).take(64) {
            write!(response, " {n}@{}@{}", body.split(';').count(), body.len()).unwrap();
        }
        write!(response, " revision={}", self.revision).unwrap();
        Ok(response)
    }

    pub(super) fn actions(&mut self, line: &str) -> Reply {
        let mut fields = line.splitn(4, ' ');
        let kind = fields.next().unwrap();
        // Dispatch uses split_whitespace. A different separator here must
        // never turn a malformed read into an ACTIONEDIT or echo its payload.
        if !matches!(
            kind,
            "ACTIONVIEW" | "ACTIONCHECK" | "ACTIONDIFF" | "ACTIONEDIT"
        ) {
            let op = line.split_whitespace().next().unwrap_or("ACTIONDIFF");
            return Err(format!("{op} #0 séparateur incorrect"));
        }
        let a = fields.next().unwrap_or_default();
        let b = fields.next().unwrap_or_default();
        let c = fields.next().unwrap_or_default();
        let tag = number::<u64>(if kind == "ACTIONVIEW" { c } else { b })
            .map_err(|_| format!("{kind} #0 numéro de requête incorrect"))?;
        let reply = (|| {
            if line.len() > 4200 || line.contains(['\n', '\r']) {
                return Err("opération trop longue ou multiligne".into());
            }
            if kind == "ACTIONVIEW" {
                return self.action_page(number(a)?, number(b)?, tag);
            }
            if number::<u64>(a)? != self.revision {
                return Err("révision périmée, relire les macros".into());
            }
            if kind == "ACTIONDIFF" {
                if a != self.revision.to_string() || tag == 0 || b != tag.to_string() {
                    return Err("révision ou numéro de requête incorrect".into());
                }
                return diff::compare(&self.journal, self.revision, tag, c);
            }
            let plan = Plan::parse(&self.journal, c)?;
            if kind == "ACTIONCHECK" {
                return plan.check(&self.journal, tag, self.revision);
            }
            // One writer owns the journal. Its normal replacement path
            // compares the revision again, journals the edit and autosaves.
            self.process(c)?;
            Ok(format!(
                "{} ACTIONEDIT #{tag} id={} revision={}",
                plan.op, plan.id, self.revision
            ))
        })();
        reply.map_err(|e| format!("{kind} #{tag} {e}"))
    }
}
