mod fast;
mod playbacks;
mod temp;
pub use fast::FastTarget;

use super::*;

/// The original eight strips or a complete, one-based window of fifteen.
/// Keep the ranges here, shared by passive reads, tickets and commands.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PlaybackWindow(u16);

impl PlaybackWindow {
    pub const STANDARD: Self = Self(0);
    pub const WIDTH: u16 = 15;

    pub fn numbered(wing: u16) -> Option<Self> {
        (1..=u16::MAX / Self::WIDTH)
            .contains(&wing)
            .then_some(Self(wing))
    }

    fn bounds(self) -> (u16, u16) {
        if self == Self::STANDARD {
            return (1, 8);
        }
        let last = self.0 * Self::WIDTH;
        (last - (Self::WIDTH - 1), last)
    }

    pub fn checked_position(self, position: &str) -> Result<(u16, u16)> {
        let pos = strip_address(position)?;
        let (first, last) = self.bounds();
        if !(first..=last).contains(&pos.1) {
            return Err("case hors de la fenêtre exécuteur".into());
        }
        Ok(pos)
    }
}

/// Bind navigation to the actual transports observed at ticket issue.
/// A client cannot refresh a stale ticket by substituting a newer stamp.
pub struct PlaybackTicket {
    window: PlaybackWindow,
    stamps: [u64; PlaybackWindow::WIDTH as usize],
    faders: [u64; PlaybackWindow::WIDTH as usize],
}

impl PlaybackTicket {
    pub const STANDARD: Self = Self {
        window: PlaybackWindow::STANDARD,
        stamps: [u64::MAX; PlaybackWindow::WIDTH as usize],
        faders: [u64::MAX; PlaybackWindow::WIDTH as usize],
    };

    pub fn window(&self) -> PlaybackWindow {
        self.window
    }
}

#[derive(Default)]
pub(super) struct Desk {
    page: Option<u16>,
    bindings: Map<(u16, u16), CueAddress>,
    pulses: Map<(u16, u16), Pulse>,
    temporary: Map<u16, temp::Temporary>,
    // The last physical point is visible in PLAYBACKS, but only points
    // from the same reading may form a crossing. None = original CLI.
    samples: Map<u16, (u16, Option<u64>)>,
}
pub(super) struct Pulse {
    pub(super) slot: u16,
    // None for historical CLI and remote pulses. Only a matching gesture
    // owns the scoped UP, even if an earlier press failed at this position.
    gesture: Option<u64>,
    solo: bool,
    target: Look,
    changes: relative::Changes,
    pub(super) start: u64,
    pub(super) length: u64,
}
impl Desk {
    pub(super) fn uses_cue(&self, sid: u16, n: CueNumber) -> bool {
        self.bindings.values().any(|&v| v == (sid, n))
    }
    pub(super) fn rename_cue(&mut self, sid: u16, n: CueNumber, target: CueNumber) {
        self.remap_cues(sid, |old| if old == n { target } else { old });
    }
    pub(super) fn remap_cues(&mut self, sid: u16, target: impl Fn(CueNumber) -> CueNumber) {
        for (seq, number) in self.bindings.values_mut() {
            if *seq == sid {
                *number = target(*number);
            }
        }
    }
    pub(super) fn assignment_count(&self) -> usize {
        self.bindings.len()
    }
    // Only the durable table moves. Preserve local pulses, gesture ownership,
    // the active page and pickup samples, including an outstanding UP.
    pub(super) fn swap_assignments(&mut self, other: &mut Self) {
        std::mem::swap(&mut self.bindings, &mut other.bindings);
    }
    pub fn page(&self) -> u16 {
        self.page.unwrap_or(1)
    }
    pub fn release(&mut self) {
        self.pulses.clear();
        self.temporary.clear();
        self.reset_pickup()
    }
    pub(super) fn binding(&self, slot: u16) -> Option<CueAddress> {
        self.bindings.get(&(self.page(), slot)).copied()
    }
    pub(super) fn pulse_count(&self, now: u64) -> usize {
        self.pulses
            .values()
            .filter(|p| {
                now.checked_sub(p.start)
                    .is_some_and(|elapsed| elapsed < p.length)
            })
            .count()
            + self.temporary.len()
    }
    pub(super) fn reset_sequence(&mut self, sid: u16) {
        let page = self.page();
        self.samples
            .retain(|&slot, _| self.bindings.get(&(page, slot)).is_none_or(|b| b.0 != sid));
    }
    pub fn reset_pickup(&mut self) {
        self.samples.clear()
    }
}
impl Engine {
    pub fn check_strip(&self, position: &str, expected: &str) -> Result<()> {
        self.check_window(PlaybackWindow::STANDARD, position, expected)
    }

    /// The caller holds the live engine for the entire operation.
    pub fn check_window(
        &self,
        window: PlaybackWindow,
        position: &str,
        expected: &str,
    ) -> Result<()> {
        let pos = window.checked_position(position)?;
        if pos.0 != self.desk.page() {
            return Err("page ou case exécuteur périmée".into());
        }
        let binding = (expected != "-")
            .then(|| maps::location(expected))
            .transpose()?;
        if self.desk.binding(pos.1) != binding {
            return Err("affectation exécuteur périmée".into());
        }
        Ok(())
    }

    /// The live control worker checks the revision and issues one-use tags.
    /// A guarded hold still uses the normal snapshot, capacity and duration.
    pub fn strip_down(
        &mut self,
        position: &str,
        action: &str,
        ms: &str,
        expected: &str,
        tag: u64,
        now: u64,
    ) -> Result<()> {
        self.strip_press(
            PlaybackWindow::STANDARD,
            position,
            (action, ms),
            expected,
            tag,
            now,
        )
    }

    pub fn strip_press(
        &mut self,
        window: PlaybackWindow,
        position: &str,
        (action, ms): (&str, &str),
        expected: &str,
        tag: u64,
        now: u64,
    ) -> Result<()> {
        self.check_window(window, position, expected)?;
        if !matches!(action, "FLASH" | "SOLO") || !decimal(ms) || tag == 0 {
            return Err("impulsion exécuteur invalide".into());
        }
        let key = strip_address(position)?;
        self.apply(&format!("EXEC {position} {action} {ms}"), now)?;
        if let Some(pulse) = self.desk.pulses.get_mut(&key) {
            pulse.gesture = Some(tag);
        }
        Ok(())
    }

    /// Do not require the current page or a valid review to release. Never
    /// clear another pad, MIDI/OSC hold, or soft-takeover sample on failure.
    pub fn strip_up(&mut self, position: &str, tag: u64) -> Result<()> {
        let pos = strip_address(position)?;
        if self
            .desk
            .pulses
            .get(&pos)
            .is_some_and(|p| p.gesture == Some(tag))
        {
            self.desk.pulses.remove(&pos);
        }
        Ok(())
    }

    /// A desk may send the page it saw. Reject a stale press before lookup
    /// or changing pickup history. RELEASE explicitly uses the original page.
    pub(super) fn active_slot(&self, position: &str) -> Result<u16> {
        if !position.contains(':') {
            return id(position);
        }
        let (page, slot) = mixer::position_address(position)?;
        if self.desk.page() != page {
            return Err("page exécuteur périmée".into());
        }
        Ok(slot)
    }
    pub(super) fn wing(&self) -> String {
        self.wing_window(PlaybackWindow::STANDARD)
    }

    pub fn wing_window(&self, window: PlaybackWindow) -> String {
        self.wing_ticket(window).0
    }

    pub fn wing_ticket(&self, window: PlaybackWindow) -> (String, PlaybackTicket) {
        use std::fmt::Write;
        let mut ticket = PlaybackTicket {
            window,
            ..PlaybackTicket::STANDARD
        };
        let page = self.desk.page();
        let (first, last) = window.bounds();
        let mut state = String::with_capacity(1024);
        state.push_str("WING ");
        if window != PlaybackWindow::STANDARD {
            write!(state, "wing={} ", window.0).unwrap();
        }
        write!(state, "page={page}").unwrap();
        for (&(_, slot), &(sid, n)) in self.desk.bindings.range((page, first)..=(page, last)) {
            let seq = &self.mixer.sequences[&sid];
            let active = seq.live.as_ref().map(|p| p.cue);
            let live = u8::from(active == Some(n));
            ticket.faders[usize::from(slot - first)] = seq.fader_stamp;
            write!(state, " {slot}@{sid}:{n}@{}@{live}", seq.level()).unwrap();
            if window != PlaybackWindow::STANDARD {
                let held = u8::from(seq.live.as_ref().is_some_and(|p| p.clock.held()));
                ticket.stamps[usize::from(slot - first)] = seq.transport_stamp;
                write!(
                    state,
                    "@{}@{held}@{}",
                    CueField(active),
                    seq.transport_stamp
                )
                .unwrap();
            }
        }
        (state, ticket)
    }

    fn transport_at(
        &self,
        ticket: &PlaybackTicket,
        position: &str,
        expected: &str,
        seen: &str,
    ) -> Result<(u16, CueAddress, Option<CueNumber>, &'static str)> {
        let window = ticket.window;
        if window == PlaybackWindow::STANDARD {
            return Err("navigation réservée aux fenêtres WINGID".into());
        }
        self.check_window(window, position, expected)?;
        let (_, slot) = window.checked_position(position)?;
        let target = self.desk.binding(slot).ok_or("exécuteur libre")?;
        let stamp = ticket.stamps[usize::from(slot - window.bounds().0)];
        let (actual, current, state) = self.sheet_state_exact(target.0);
        if stamp == u64::MAX || stamp != actual || seen != stamp.to_string() {
            return Err("lecture modifiée, relire les exécuteurs".into());
        }
        Ok((slot, target, current, state))
    }

    /// Validate the binding and relative destination before dispatch. HOLD
    /// and RESUME are explicit. No retry, wrap or fallback at a boundary.
    pub fn navigate_strip(
        &mut self,
        ticket: &PlaybackTicket,
        position: &str,
        action: &str,
        expected: &str,
        (path, seen): (&str, &str),
        now: u64,
    ) -> Result<()> {
        let (_, (sid, assigned), current, state) =
            self.transport_at(ticket, position, expected, seen)?;
        let (destination, command) = match (action, current, state) {
            ("NEXT", None, "IDLE") => (assigned, format!("EXEC {position} GO")),
            ("NEXT" | "BACK", Some(_), "RUNNING" | "HELD") => {
                let cue = self.adjacent(sid, action == "NEXT")?;
                (cue, format!("GO {sid}:{cue}"))
            }
            ("HOLD", Some(cue), "RUNNING") => (cue, format!("HOLDSEQ {sid} ON")),
            ("RESUME", Some(cue), "HELD") => (cue, format!("HOLDSEQ {sid} OFF")),
            _ => return Err("état incompatible avec ce geste de lecture".into()),
        };
        if path != format!("{}:{destination}", CueField(current)) {
            return Err("départ ou destination de cue incompatible".into());
        }
        self.apply(&command, now)?;
        Ok(())
    }

    /// Compare all parts of the strip the operator touched before recording
    /// a sample. A rejected contact must never prime soft takeover.
    pub(super) fn touch_move(&mut self, words: &[&str]) -> Result<String> {
        let ["EXEC", position, "MOVE", value, target, expected, tag] = words else {
            return Err("EXEC #0 déplacement incomplet".into());
        };
        let tag = tag
            .parse::<u64>()
            .ok()
            .filter(|n| *n > 0 && tag.len() <= 20 && tag.bytes().all(|c| c.is_ascii_digit()))
            .ok_or("EXEC #0 identifiant de contact invalide")?;
        let attempt = self
            .check_move(position, value, target, expected)
            .and_then(|(slot, _, value)| self.move_fader(slot, value));
        let captured = attempt.map_err(|e| format!("EXEC #{tag} {e}"))?;
        Ok(format!("{} captured={captured}", words.join(" ")))
    }

    fn check_move(
        &self,
        position: &str,
        value: &str,
        target: &str,
        expected: &str,
    ) -> Result<(u16, u16, u16)> {
        if !position.contains(':')
            || !target.split_once(':').is_some_and(|(_, n)| {
                (n.len() <= 5 && n.bytes().all(|b| b.is_ascii_digit()))
                    || CueNumber::canonical(n).is_ok()
            })
            || position
                .split(':')
                .chain(target.split(':').take(1))
                .chain([value, expected])
                .any(|v| v.is_empty() || v.len() > 5 || !v.bytes().all(|c| c.is_ascii_digit()))
        {
            return Err("page:case, séquence:cue et niveaux décimaux attendus".into());
        }
        let slot = self.active_slot(position)?;
        let binding = address(target)?;
        if self.desk.binding(slot) != Some(binding) {
            return Err("affectation exécuteur périmée".into());
        }
        if self.mixer.sequences.get(&binding.0).map(|s| s.level()) != Some(number(expected)?) {
            return Err("niveau exécuteur périmé".into());
        }
        Ok((slot, binding.0, number(value)?))
    }

    /// A WING gesture can only advance the strip it saw. Check and apply
    /// on the render worker without any intervening command or reread.
    pub fn strip_move(
        &mut self,
        ticket: &mut PlaybackTicket,
        strip: (&str, &str),
        levels: (&str, &str),
        block: u64,
        now: u64,
    ) -> Result<bool> {
        let (position, target) = strip;
        let (value, expected) = levels;
        self.check_window(ticket.window, position, target)?;
        let (slot, sid, value) = self.check_move(position, value, target, expected)?;
        let index = usize::from(slot - ticket.window.bounds().0);
        let stamp = ticket.faders[index];
        if stamp == u64::MAX || self.mixer.sequences[&sid].fader_stamp != stamp {
            return Err("niveau exécuteur périmé".into());
        }
        self.overrides.tick(now);
        self.triggered = None;
        self.launched = None;
        let captured = self.move_from(slot, value, Some(block))?;
        if captured {
            ticket.faders[index] = self.mixer.sequences[&sid].fader_stamp;
        }
        if !self.overrides.inactive() {
            self.overrides.after("EXEC", &self.selection, self.blind);
        }
        Ok(captured)
    }

    pub(super) fn move_fader(&mut self, slot: u16, value: u16) -> Result<bool> {
        self.move_from(slot, value, None)
    }

    fn move_from(&mut self, slot: u16, value: u16, owner: Option<u64>) -> Result<bool> {
        let &(sid, _) = self
            .desk
            .bindings
            .get(&(self.desk.page(), slot))
            .ok_or("exécuteur libre")?;
        let seq = self
            .mixer
            .sequences
            .get_mut(&sid)
            .ok_or("séquence absente")?;
        let target = seq.level();
        let last = self
            .desk
            .samples
            .insert(slot, (value, owner))
            .and_then(|(v, source)| (source == owner).then_some(v));
        let captured = value == target
            || last.is_some_and(|v| (v.min(value)..=v.max(value)).contains(&target));
        if captured {
            seq.override_level = Some(value);
            seq.fader_claimed();
            self.remote.reset_sequence(sid);
            // A second surface driving the same sequence must catch up again.
            let page = self.desk.page();
            self.desk.samples.retain(|&k, _| {
                k == slot
                    || self
                        .desk
                        .bindings
                        .get(&(page, k))
                        .is_none_or(|b| b.0 != sid)
            });
        }
        Ok(captured)
    }
    /// A held pulse is a transient cue snapshot, outside the reference
    /// graph traversed by REFS and PRESETLOT. Resolve preset links, including
    /// offsets, while the cue is still current. A removed or reused number
    /// must never be looked up during rendering. Time-based effects keep
    /// running. Patterns have immutable types and cannot be removed in place.
    pub(super) fn capture_pulse(
        &self,
        (sid, cue): CueAddress,
        slot: u16,
        solo: bool,
        start: u64,
        length: u64,
    ) -> Result<Pulse> {
        if self.desk.temp_left((self.desk.page(), slot), sid, start) != 0 {
            return Err("contact déjà occupé par Temp".into());
        }
        let sequence = self
            .mixer
            .sequences
            .get(&sid)
            .filter(|s| s.cues.contains_key(&cue))
            .ok_or("cue absente")?;
        let mut target = sequence.tracked(cue, &self.groups);
        target.retain(|k, value| {
            if k.1 != "DIM" {
                return false;
            }
            if matches!(value, Value::Preset(..)) {
                *value = Value::Level(self.resolve(*value, 0, start));
            }
            true
        });
        if target.is_empty() {
            return Err("aucune intensité dans la cue".into());
        }
        let mut changes = sequence.tracked_changes(cue, &self.groups);
        changes.retain(|k, value| {
            if k.1 != "DIM" || !target.contains_key(k) {
                return false;
            }
            if matches!(value, relative::Adjustment::Preset(..)) {
                *value = relative::Adjustment::Fixed(self.signed_value(*value, 0, start));
            }
            true
        });
        Ok(Pulse {
            slot,
            gesture: None,
            solo,
            target,
            changes,
            start,
            length,
        })
    }

    pub(super) fn executor(&mut self, args: &[&str], now: u64) -> Result<()> {
        match args {
            ["PAGE", n] => {
                let page = id(n)?;
                if page != self.desk.page() {
                    self.end_all_temp(now);
                    self.desk.reset_pickup();
                    self.remote.reset_pickup();
                }
                self.desk.page = Some(page);
            }
            ["UNASSIGN", position] => {
                let pos = mixer::position_address(position)?;
                self.desk.bindings.remove(&pos).ok_or("exécuteur libre")?;
                self.end_temp_at(pos, None, now);
                self.desk.pulses.remove(&pos);
                self.remote.release_position(pos);
                if pos.0 == self.desk.page() {
                    self.desk.samples.remove(&pos.1);
                }
            }
            ["ASSIGN", position, target] => {
                let pos = mixer::position_address(position)?;
                let (sid, n) = address(target)?;
                if !self
                    .mixer
                    .sequences
                    .get(&sid)
                    .is_some_and(|s| s.cues.contains_key(&n))
                {
                    return Err("cue absente".into());
                }
                self.end_temp_at(pos, None, now);
                self.desk.bindings.insert(pos, (sid, n));
                self.desk.pulses.remove(&pos);
                self.remote.release_position(pos);
                if pos.0 == self.desk.page() {
                    self.desk.samples.remove(&pos.1);
                }
            }
            ["EXEC", slot, action] | ["EXEC", slot, action, _] => {
                let slot = self.active_slot(slot)?;
                let &(sid, n) = self
                    .desk
                    .bindings
                    .get(&(self.desk.page(), slot))
                    .ok_or("exécuteur libre")?;
                match (*action, args.get(3)) {
                    ("GO", None) => {
                        self.go(sid, n, now)?;
                        self.timeline.manual(sid)
                    }
                    ("STOP", f) => self.stop(sid, f.map_or(Ok(0), |s| duration(s))?, now)?,
                    ("SOLO" | "FLASH", Some(ms)) => {
                        let length = duration(ms)?;
                        if !(1..=5000).contains(&length) {
                            return Err("impulsion 1..5000 ms".into());
                        }
                        self.desk
                            .pulses
                            .retain(|_, p| now.saturating_sub(p.start) < p.length);
                        let key = (self.desk.page(), slot);
                        if self.desk.pulse_count(now) + self.remote.pulse_count(now) >= 32
                            && !self.desk.pulses.contains_key(&key)
                        {
                            return Err("32 impulsions simultanées maximum".into());
                        }
                        let pulse =
                            self.capture_pulse((sid, n), slot, *action == "SOLO", now, length)?;
                        self.desk.pulses.insert(key, pulse);
                    }
                    _ => return Err("action attendue GO, STOP, FLASH ou SOLO".into()),
                }
            }
            ["RELEASE", pos] => {
                let pos = mixer::position_address(pos)?;
                self.end_temp_at(pos, None, now);
                self.desk.pulses.remove(&pos);
                self.remote.release_position(pos);
            }
            ["RELEASE"] => {
                self.end_all_temp(now);
                self.time_masters.fence(false);
                self.desk.release();
                self.remote.release();
            }
            _ => return Err("commande exécuteur invalide".into()),
        }
        Ok(())
    }
    pub(super) fn has_pulses(&self) -> bool {
        !self.desk.pulses.is_empty() || self.remote.pulses().next().is_some()
    }
    pub(super) fn pulse(&self, k: Key, now: u64) -> Option<(u16, u16)> {
        if k.1 != "DIM" {
            return None;
        }
        let mut hit = None;
        let mut solo = None;
        for p in self.desk.pulses.values().chain(self.remote.pulses()) {
            let Some(elapsed) = now.checked_sub(p.start).filter(|&v| v < p.length) else {
                continue;
            };
            if p.solo {
                solo = Some((p.slot, 0));
            }
            if let Some(&v) = p.target.get(&k) {
                let base = self.resolve(v, elapsed, now);
                let level = p.changes.get(&k).map_or(base, |change| {
                    relative::add(base, self.signed_value(*change, elapsed, now))
                });
                if hit.is_none_or(|(_, prev)| level > prev) {
                    hit = Some((p.slot, level))
                }
            }
        }
        hit.or(solo)
    }
}
impl Desk {
    pub(super) fn carry_page(&mut self, previous: &Self) {
        self.page = previous.page;
    }
}

fn decimal(s: &str) -> bool {
    !s.is_empty() && s.len() <= 5 && !s.starts_with('0') && s.bytes().all(|b| b.is_ascii_digit())
}

fn strip_address(text: &str) -> Result<(u16, u16)> {
    if !text
        .split_once(':')
        .is_some_and(|(a, b)| decimal(a) && decimal(b))
    {
        return Err("adresse explicite attendue".into());
    }
    mixer::position_address(text)
}
