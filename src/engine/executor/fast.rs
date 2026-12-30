//! Read exactly one absolute strip, including those outside the visible wing.
//! Resolving a target never touches a fader, an armed contact or a clock.
use super::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct FastTarget {
    pub action: &'static str,
    pub page: u16,
    pub slot: u16,
    pub assigned: CueAddress,
    pub current: Option<CueNumber>,
    pub destination: CueNumber,
    pub stamp: u64,
}

impl Engine {
    pub fn fast_target(&self, action: &str, position: &str) -> Result<FastTarget> {
        let (page, slot) = if decimal(position) {
            (self.desk.page(), id(position)?)
        } else {
            strip_address(position)?
        };
        if page != self.desk.page() {
            return Err("page exécuteur périmée".into());
        }
        let (sid, assigned) = self.desk.binding(slot).ok_or("exécuteur libre")?;
        if !self.has_cue_exact(sid, assigned) {
            return Err("cue affectée absente".into());
        }
        let (stamp, current, _) = self.sheet_state_exact(sid);
        if stamp == u64::MAX {
            return Err("compteur de lecture épuisé".into());
        }
        // The absolute Goto button always restarts its assignment. NEXT uses
        // that same entry point only at rest, then follows the actual cue.
        let (action, destination) = match action {
            "GO" => ("GO", assigned),
            "NEXT" if current.is_none() => ("NEXT", assigned),
            "NEXT" => ("NEXT", self.adjacent(sid, true)?),
            "BACK" => ("BACK", self.adjacent(sid, false)?),
            _ => return Err("NEXT, BACK ou GO attendu".into()),
        };
        Ok(FastTarget {
            action,
            page,
            slot,
            assigned: (sid, assigned),
            current,
            destination,
            stamp,
        })
    }
}
