//! Sequence sheet and timed transitions. No cyclic or implicit wraparound.
use super::*;
use std::ops::Bound::{Excluded, Unbounded};
impl Engine {
    /// A transport stamp is meaningful only within one show revision.
    /// Reading it never ticks the transport or consumes a notification.
    pub fn sheet_state(&self, sid: u16) -> (u64, Option<u16>, &'static str) {
        let (stamp, cue, state) = self.sheet_state_exact(sid);
        match cue {
            Some(n) if n.integer().is_none() => (stamp, None, "DECIMAL"),
            _ => (stamp, cue.and_then(CueNumber::integer), state),
        }
    }

    pub fn sheet_state_exact(&self, sid: u16) -> (u64, Option<CueNumber>, &'static str) {
        let seq = self.mixer.sequences.get(&sid);
        let stamp = seq.map_or(0, |s| s.transport_stamp);
        match seq.and_then(|s| s.live.as_ref()) {
            Some(play) => (stamp, Some(play.cue), play.clock.state()),
            None => (stamp, None, "IDLE"),
        }
    }

    /// An absent sequence and a new, idle sequence both display stamp zero.
    /// Only the latter is an addressable target for a guarded transport key.
    pub fn transport_stamp(&self, sid: u16) -> Option<u64> {
        self.mixer
            .sequences
            .get(&sid)
            .map(|seq| seq.transport_stamp)
    }

    pub fn has_cue(&self, sid: u16, cue: u16) -> bool {
        CueNumber::try_from(cue).is_ok_and(|n| self.has_cue_exact(sid, n))
    }

    pub fn has_cue_exact(&self, sid: u16, cue: CueNumber) -> bool {
        self.mixer
            .sequences
            .get(&sid)
            .is_some_and(|s| s.cues.contains_key(&cue))
    }

    pub(super) fn sheet(&self, sid: u16) -> String {
        use std::fmt::Write;
        let seq = self.mixer.sequences.get(&sid);
        let tracking = if seq.is_some_and(|s| s.isolated) {
            "OFF"
        } else {
            "ON"
        };
        let live = seq
            .and_then(|s| s.live.as_ref())
            .map_or("-".into(), |p| p.cue.to_string());
        let mut msg = format!("SHEET seq={sid} tracking={tracking} live={live}");
        if let Some(seq) = seq {
            if !seq.name.is_empty() {
                write!(msg, " name={}", seq.name).unwrap();
            }
            for (n, c) in &seq.cues {
                let follow = c.follow.map_or("OFF".into(), |v| v.to_string());
                let video = c.mapper_cue.map_or("-".into(), |v| v.to_string());
                write!(
                    msg,
                    " {n}@{}@{}@{follow}@{}@{video}",
                    c.fade,
                    c.delay,
                    c.values.len()
                        + c.adjustments
                            .keys()
                            .filter(|k| !c.values.contains_key(k))
                            .count()
                )
                .unwrap();
                if !c.name.is_empty() {
                    write!(msg, "@{}", c.name).unwrap();
                }
            }
        }
        msg
    }
    pub(super) fn adjacent(&self, sid: u16, forward: bool) -> Result<CueNumber> {
        let seq = self.mixer.sequences.get(&sid).ok_or("séquence absente")?;
        let next = match (&seq.live, forward) {
            (Some(p), true) => seq.cues.range((Excluded(p.cue), Unbounded)).next(),
            (Some(p), false) => seq.cues.range(..p.cue).next_back(),
            (None, true) => seq.cues.first_key_value(),
            (None, false) => None,
        };
        next.map(|(&n, _)| n)
            .ok_or_else(|| "limite de séquence".into())
    }
    pub(super) fn automations(
        &self,
        now: u64,
        markers: &[CueAddress],
    ) -> Vec<(u16, CueNumber, u16)> {
        let mut due = vec![];
        for (&sid, seq) in &self.mixer.sequences {
            let Some(p) = &seq.live else { continue };
            let Some((at, carry)) = seq
                .follow_deadline(p)
                .and_then(|d| p.clock.wall_deadline(d))
            else {
                continue;
            };
            if at <= now && !markers.iter().any(|&(s, _)| s == sid) {
                if let Ok(next) = self.adjacent(sid, true) {
                    due.push((at, sid, next, carry));
                }
            }
        }
        due.sort_unstable();
        due.into_iter()
            .map(|(_, s, n, carry)| (s, n, carry))
            .collect()
    }
}
