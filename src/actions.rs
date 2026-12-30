//! Bounded command macros. No script evaluation or playback side effects.
pub use crate::pattern::motion_point_period;
use crate::{engine::Engine, session::Session};
type Result<T> = std::result::Result<T, String>;
fn allowed(verb: &str) -> bool {
    matches!(
        verb,
        "SELECT"
            | "SET"
            | "ADJUST"
            | "RESET"
            | "CLEAR"
            | "GROUP"
            | "GRID"
            | "DISTRIBUTE"
            | "STOREGROUP"
            | "USE"
            | "PRESET"
            | "PATTERN"
            | "SPEED"
            | "CYCLE"
            | "PHASER"
            | "STORE"
            | "BLOCK"
            | "UPDATE"
            | "ONLY"
            | "TIME"
            | "UNTIME"
            | "PARTTIME"
            | "PARTSET"
            | "PARTDROP"
            | "LABEL"
            | "COPYCUE"
            | "MOVECUE"
            | "UNASSIGN"
            | "ROW"
            | "UNROW"
            | "FOLLOW"
            | "CUE_TIME"
            | "TRACKING"
            | "RECIPE"
            | "COOK"
            | "FADER"
            | "MODE"
            | "SOFT"
            | "PLAYGROUP"
            | "PLAYMASTER"
            | "PRIORITY"
            | "MASTER"
            | "EXEMPT"
            | "INHIBIT"
            | "CALIBRATE"
            | "CURVE"
            | "HOME"
            | "CELL"
            | "ASSIGN"
            | "LINK"
            | "UNLINK"
    )
}
pub fn normalize(body: &str) -> Result<String> {
    if body.len() > 4096 || body.contains(['\n', '\r']) {
        return Err("macro trop longue ou multiligne".into());
    }
    let mut steps = vec![];
    for step in body.split(';') {
        let fields: Vec<_> = step.split_whitespace().collect();
        if steps.len() >= 64 || !fields.first().is_some_and(|v| allowed(v)) {
            return Err("64 éditions maximum, sans commande vide, récursive ou externe".into());
        }
        steps.push(fields.join(" "));
    }
    let result = steps.join(" ; ");
    if result.len() > 4096 {
        return Err("macro normalisée au-delà de 4 096 octets".into());
    }
    Ok(result)
}
pub fn definition(cmd: &str) -> Result<(u16, String)> {
    let rest = cmd
        .strip_prefix("MACRO ")
        .ok_or("MACRO numéro commandes")?
        .trim();
    let (id, body) = rest.split_once(' ').ok_or("corps de macro absent")?;
    let id = id
        .parse::<u16>()
        .ok()
        .filter(|v| *v > 0)
        .ok_or("numéro de macro invalide")?;
    Ok((id, normalize(body)?))
}
/// Apply to an unpublished candidate only. On any failure, discard the candidate.
pub fn batch(engine: &mut Engine, body: &str) -> Result<String> {
    apply_steps(engine, body, false)
}

// Older journals recorded global preset edits even in the blind workspace.
// Only replaying an already committed entry may bypass the operator guard.
pub(crate) fn replay_batch(engine: &mut Engine, body: &str) -> Result<String> {
    // Only committed MIDI transfers may use this spelling. Leave the
    // interactive BATCH/MACRO and collaboration allowlists unchanged.
    if body.starts_with("MCSET ") {
        return engine.replay_midi_remap(body);
    }
    apply_steps(engine, body, true)
}
fn apply_steps(engine: &mut Engine, body: &str, replay: bool) -> Result<String> {
    let body = normalize(body)?;
    for (j, step) in body.split(" ; ").enumerate() {
        let result = if !replay && step.starts_with("PRESET ") {
            engine.program_edit(step, 0)
        } else {
            engine.apply(step, 0)
        };
        result.map_err(|e| format!("action {} refusée ({e})", j + 1))?;
    }
    engine.remember_paired_clocks(&body);
    Ok(format!("BATCH {body}"))
}
pub fn preview(s: &mut Session, address: &str, ms: u64, u: u16) -> Result<String> {
    use std::fmt::Write;
    s.engine.apply("BLIND OFF", 0)?;
    s.engine.apply("CLEAR", 0)?;
    s.engine.apply(&format!("GO {address}"), 0)?;
    let cue = s.engine.take_mapper_cue().unwrap_or(0);
    let frames = s.engine.frames(ms);
    let data = frames.get(&u).ok_or("univers absent")?;
    let mut msg = format!("PREVIEW {u} {cue} ");
    for b in data {
        write!(msg, "{b:02X}").unwrap();
    }
    Ok(msg)
}
