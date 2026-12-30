//! Static scan of active, normalized macros on the command worker only.
//! Never execute an action, reconstruct the journal, or echo a script body.
use super::RenumberPlan;
use std::{
    collections::BTreeMap,
    fmt::{self, Write},
};

const MAX_REFS: usize = 64;
const MAX_BYTES: usize = 512 * 1024;
const MAX_MACROS: usize = 2048;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct Cursor {
    id: u16,
    step: usize,
}

impl Cursor {
    pub(super) const FIRST: Self = Self { id: 1, step: 1 };
}

impl fmt::Display for Cursor {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}@{}", self.id, self.step)
    }
}

// Only the literal cue operands of the macro allowlist. For example the
// position of ASSIGN, the identifier of LABEL SEQ and the video number
// of LINK are not cue operands. Both sides of a move or copy matter.
fn targets(step: &str) -> Option<(&str, [&str; 2])> {
    let mut fields = step.split(' ');
    let op = fields.next()?;
    let first = fields.next()?;
    let operands = match op {
        "STORE" | "BLOCK" | "UPDATE" | "ONLY" | "TIME" | "UNTIME" | "PARTTIME" | "PARTSET"
        | "PARTDROP" | "ROW" | "UNROW" | "FOLLOW" | "CUE_TIME" | "RECIPE" | "COOK" | "LINK"
        | "UNLINK" => [first, ""],
        "COPYCUE" | "MOVECUE" => [first, fields.next()?],
        "ASSIGN" => [fields.next()?, ""],
        "LABEL" if matches!(first, "CUE" | "PART") => [fields.next()?, ""],
        _ => return None,
    };
    Some((op, operands))
}

pub(super) fn append(
    reply: &mut String,
    plan: &RenumberPlan,
    macros: &BTreeMap<u16, String>,
    from: Cursor,
) -> Option<Cursor> {
    let mut body = String::new();
    let mut refs = 0;
    let mut bytes = 0;
    let mut next = None;
    'scan: for (index, (&id, script)) in macros.range(from.id..).enumerate() {
        bytes += script.len();
        if index >= MAX_MACROS || bytes > MAX_BYTES {
            next = Some(Cursor { id, step: 1 });
            break;
        }
        let skip = if id == from.id { from.step - 1 } else { 0 };
        for (i, step) in script.split(" ; ").enumerate().skip(skip) {
            let Some((op, targets)) = targets(step) else {
                continue;
            };
            let hits = targets.map(|raw| {
                if raw.is_empty() {
                    None
                } else {
                    plan.affected_literal(raw)
                }
            });
            let count = hits.iter().flatten().count();
            // Do not split the two operands of one step across pages.
            if refs + count > MAX_REFS {
                next = Some(Cursor { id, step: i + 1 });
                break 'scan;
            }
            refs += count;
            for (position, number) in hits.into_iter().enumerate() {
                if let Some(number) = number {
                    write!(body, " {id}@{}@{op}@{}@{number}", i + 1, position + 1).unwrap();
                }
            }
        }
    }
    write!(
        reply,
        " macros={} from={from} next={} refs={refs}{body}",
        macros.len(),
        next.map_or_else(|| "-".into(), |cursor| cursor.to_string())
    )
    .unwrap();
    next
}

#[cfg(test)]
mod tests;
