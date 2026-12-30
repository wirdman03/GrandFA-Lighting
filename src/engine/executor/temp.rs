//! One temporary playback per idle sequence. A temporary playback uses the
//! ordinary cue mixer. It owns the run, never the fader or a snapshot of DIM.
use super::*;

#[derive(Clone, Copy)]
pub(super) struct Temporary {
    position: (u16, u16),
    gesture: u64,
    until: u64,
    off: u64,
}

impl Desk {
    pub(in crate::engine) fn forget_temporary(&mut self, sid: u16) {
        self.temporary.remove(&sid);
    }

    pub(super) fn temp_left(&self, pos: (u16, u16), sid: u16, now: u64) -> u64 {
        self.temporary
            .get(&sid)
            .filter(|hold| hold.position == pos)
            .map_or(0, |hold| hold.until.saturating_sub(now))
    }
}

impl Engine {
    /// Activation is guarded by the wing, the binding and the *observed*
    /// transport stamp, even if another operator has since returned to idle.
    pub fn strip_temp(
        &mut self,
        ticket: &PlaybackTicket,
        position: &str,
        (expected, seen): (&str, &str),
        (limit, off): (&str, &str),
        tag: u64,
        now: u64,
    ) -> Result<()> {
        if tag == 0 || !decimal(limit) || (off != "0" && !decimal(off)) {
            return Err("maintien Temp invalide".into());
        }
        let (limit, off) = (duration(limit)?, duration(off)?);
        if limit > 5000 || off > 60_000 {
            return Err("Temp 1..5000 ms, retrait 0..60000 ms".into());
        }
        let until = now.checked_add(limit).ok_or("échéance Temp hors plage")?;
        let (slot, (sid, _), current, state) =
            self.transport_at(ticket, position, expected, seen)?;
        if current.is_some() || state != "IDLE" {
            return Err("Temp nécessite une séquence au repos".into());
        }
        let pos = (self.desk.page(), slot);
        if self
            .desk
            .pulses
            .get(&pos)
            .into_iter()
            .chain(self.remote.page_pulses(pos.0).filter(|p| p.slot == slot))
            .any(|p| now.saturating_sub(p.start) < p.length)
        {
            return Err("contact déjà occupé".into());
        }
        if self.desk.pulse_count(now) + self.remote.pulse_count(now) >= 32 {
            return Err("32 impulsions simultanées maximum".into());
        }
        self.apply(&format!("EXEC {position} GO"), now)?;
        self.desk.temporary.insert(
            sid,
            Temporary {
                position: pos,
                gesture: tag,
                until,
                off,
            },
        );
        Ok(())
    }

    /// A guard can outlive its ticket, view and page. Only its own UP can
    /// release the contact. All other launches revoke it in start_cue().
    pub fn strip_up_at(&mut self, position: &str, tag: u64, now: u64) -> Result<()> {
        self.strip_up(position, tag)?;
        self.end_temp_at(strip_address(position)?, Some(tag), now);
        Ok(())
    }

    fn end_temp(&mut self, sid: u16, now: u64) {
        if let Some(hold) = self.desk.temporary.remove(&sid) {
            // If the worker was late, advance the release from the original
            // deadline. The automatic cue after that deadline must not run.
            let _ = self.stop(sid, hold.off, now.min(hold.until));
        }
    }

    pub(super) fn end_temp_at(&mut self, pos: (u16, u16), tag: Option<u64>, now: u64) {
        let id = self.desk.temporary.iter().find_map(|(&sid, hold)| {
            (hold.position == pos && tag.is_none_or(|t| hold.gesture == t)).then_some(sid)
        });
        if let Some(sid) = id {
            self.end_temp(sid, now);
        }
    }

    pub(super) fn end_all_temp(&mut self, now: u64) {
        while let Some(&sid) = self.desk.temporary.keys().next() {
            self.end_temp(sid, now);
        }
    }

    /// No work list is allocated while driving the frame. There are at most
    /// 32 contacts including local and remote pulses.
    pub fn expire_temporary(&mut self, now: u64) {
        while let Some(sid) = self
            .desk
            .temporary
            .iter()
            .filter(|(_, hold)| hold.until <= now)
            .min_by_key(|(_, hold)| hold.until)
            .map(|(&sid, _)| sid)
        {
            self.end_temp(sid, now);
        }
    }

    // An assignment follows the identity of its starting cue on renumber.
    // The current cue may already be different after a FOLLOW.
    fn temp_binding(&self, position: (u16, u16)) -> Option<(u16, u64)> {
        let &(sid, number) = self.desk.bindings.get(&position)?;
        let cue = self.mixer.sequences.get(&sid)?.cues.get(&number)?;
        Some((sid, cue.identity))
    }

    // An ordinary replacement may carry the same run. Reuse the absolute
    // deadline and original gesture only for the same binding. A cold load
    // starts empty.
    pub(in crate::engine) fn inherit_temporary(&mut self, old: &mut Self, now: u64) {
        let prior = std::mem::take(&mut old.desk.temporary);
        for (sid, hold) in prior {
            if !self.playing(sid) {
                continue;
            }
            self.desk.temporary.insert(sid, hold);
            let previous = old.temp_binding(hold.position);
            if previous.is_none() || self.temp_binding(hold.position) != previous {
                self.end_temp(sid, now);
            }
        }
        self.expire_temporary(now);
    }
}
