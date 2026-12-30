//! Millisecond cue scheduler. The caller supplies monotonic clock samples.
//! No filesystem, sockets, threads or wall clock access.
use crate::{
    cue_number::{CueAddress, CueNumber},
    midi_stream::{ClockChange, ClockMode, ClockState},
    time_inputs::Motion,
};
use std::collections::BTreeMap;

mod latency;
mod points;
pub(crate) use latency::Input;
pub use points::Index;

const HOLDOVER_MS: u64 = 250;
// Keep sub-millisecond time during transport changes. Products including the
// largest elapsed u64 interval and maximum tempo fit comfortably in u128.
// A multiple of 100 and 120 preserves every integer RATE and BPM exactly.
const UNITS: u128 = 3_000_000_000;
const BEAT_MS: u64 = 500;
const MIN_PERIOD: u64 = 200;
const MAX_PERIOD: u64 = 2000;

#[derive(Clone, Copy, Debug, PartialEq)]
enum Source {
    Rate,
    Bpm,
    Tap,
    Beat,
    Midi(ClockMode),
}

#[derive(Clone, Copy)]
struct Tempo {
    source: Source,
    num: u64,
    den: u64,
    pulse: Option<u64>,
    period: Option<u64>,
}
impl Default for Tempo {
    fn default() -> Self {
        Self {
            source: Source::Rate,
            num: 1,
            den: 1,
            pulse: None,
            period: None,
        }
    }
}
impl Tempo {
    fn deadline(&self) -> Option<u64> {
        if self.source != Source::Beat {
            return None;
        }
        self.pulse
            .and_then(|at| at.checked_add(self.period.map_or(MAX_PERIOD + 1, |v| v * 2)))
    }
    fn lost(&self, now: u64) -> bool {
        self.deadline().is_some_and(|end| now >= end)
    }
    fn edge(&self, source: Source, now: u64) -> Result<Self, String> {
        let mut next = Self {
            source,
            pulse: Some(now),
            period: None,
            ..*self
        };
        if self.source == source {
            if let Some(prev) = self.pulse {
                let d = now.saturating_sub(prev);
                if d < MIN_PERIOD {
                    return Err("battement trop rapproché".into());
                }
                if d <= MAX_PERIOD && !self.lost(now) {
                    next.num = BEAT_MS;
                    next.den = d;
                    next.period = Some(d);
                }
            }
        }
        Ok(next)
    }
    fn report(&self, now: u64) -> String {
        let state = match self.source {
            Source::Midi(ClockMode::Stopped) => "OFF",
            Source::Midi(ClockMode::Wait) => "WAIT",
            Source::Midi(ClockMode::Lost) => "LOST",
            Source::Midi(ClockMode::Locked) => "LOCKED",
            Source::Rate | Source::Bpm => "OFF",
            Source::Beat if self.lost(now) => "LOST",
            Source::Tap if self.period.is_some() => "HOLD",
            _ if self.period.is_none() => "WAIT",
            _ => "LOCKED",
        };
        let rate = self.num as f64 / self.den as f64;
        let source = match self.source {
            Source::Rate => "RATE",
            Source::Bpm => "BPM",
            Source::Tap => "TAP",
            Source::Beat => "BEAT",
            Source::Midi(_) => "MIDI",
        };
        format!(
            "rate_pct={:.3} bpm={:.3} source={source} beat_state={state}",
            rate * 100.,
            rate * 120.
        )
    }
}
/// A timecode crossing. Exact cue numbers also compare directly with
/// historical (sequence, integer cue) pairs.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Crossing(pub u16, pub CueNumber);

impl PartialEq<(u16, u16)> for Crossing {
    fn eq(&self, legacy: &(u16, u16)) -> bool {
        self.0 == legacy.0 && self.1.integer() == Some(legacy.1)
    }
}

// A marker can still own a sequence several FOLLOWs after its GO. Keep the
// fired cue's identity independently of the current playback and its address.
#[derive(Clone, Copy)]
struct Event {
    at: u64,
    cue: Option<CueNumber>,
    // A standalone Timeline only knows the number. Engine cue identities
    // start at one and survive renumbering within their sequence.
    identity: u64,
}

impl Event {
    fn matches(self, other: Self) -> bool {
        self.at == other.at
            && if self.identity == 0 || other.identity == 0 {
                self.cue == other.cue
            } else {
                self.identity == other.identity
            }
    }
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Mode {
    #[default]
    Stopped,
    Playing,
    Paused,
    External,
    Reverse,
    Clock,
    ClockHold,
}

// Exact fraction of a single sub-millisecond unit. Splitting a 333 ms
// beat across PLAY/PAUSE otherwise leaves the next marker one unit late.
// Mixed radix avoids an unbounded common denominator. For example digits
// (3, 2), (2, 1) encode 2/3 + 1/6. Only transport commands edit the digits.
#[derive(Clone, Default)]
struct Residual(Vec<(u32, u32)>);

impl Residual {
    fn add(&mut self, mut n: u64, den: u64) {
        if n == 0 {
            return;
        }
        for (base, digit) in &mut self.0 {
            n *= u64::from(*base);
            *digit += (n / den) as u32;
            n %= den;
            if n == 0 {
                break;
            }
        }
        // An existing factor den in the radix product always leaves n=0.
        // Only TAP and BEAT periods 200..=2000 can leave a remainder:
        // UNITS is a multiple of all other denominators (100, 120, 120000).
        if n != 0 {
            self.0.push((den as u32, n as u32));
        }
        // Keep only the fraction. The whole unit was credited by precise().
        let mut carry = 0;
        for (base, digit) in self.0.iter_mut().rev() {
            *digit += carry;
            carry = u32::from(*digit >= *base);
            *digit -= carry * *base;
        }
        while self.0.last().is_some_and(|&(_, digit)| digit == 0) {
            self.0.pop();
        }
    }

    // floor(residual * den). For an integer numerator x this is sufficient
    // to evaluate floor((x + residual * den) / den) exactly at render time.
    fn credit(&self, den: u64) -> u64 {
        self.0.iter().rev().fold(0, |carry, &(base, digit)| {
            (den * u64::from(digit) + carry) / u64::from(base)
        })
    }
}

#[derive(Clone, Default)]
struct Transport {
    mode: Mode,
    reference: Option<latency::Reading>,
    anchor: u64,
    fraction: u128,
    residual: Residual,
    credit: u64,
    tempo: Tempo,
    origin: u64,
    // Last interval consumed by the render loop, independent of a late
    // sample correcting the position used by gains and TC patterns.
    cursor: Option<u64>,
    chase: bool,
    reverse_tail: bool,
    // Time is part of the identity: repeating the same cue at a later marker
    // is an intentional retrigger.
    active: BTreeMap<u16, Event>,
}

impl Transport {
    fn elapsed(&self, now: u64) -> u64 {
        now.saturating_sub(self.origin)
    }

    fn travelled(&self, now: u64) -> u128 {
        let end = self.tempo.deadline().map_or(now, |d| d.min(now));
        u128::from(self.elapsed(end)) * UNITS * u128::from(self.tempo.num)
    }

    fn precise(&self, now: u64) -> u128 {
        let delta = match self.mode {
            Mode::Playing => {
                (self.travelled(now) + u128::from(self.credit)) / u128::from(self.tempo.den)
            }
            Mode::External | Mode::Reverse => {
                let pos = self
                    .reference
                    .map_or(self.anchor, |r| r.position(self.anchor, self.elapsed(now)));
                return u128::from(pos) * UNITS;
            }
            _ => 0,
        };
        (u128::from(self.anchor) * UNITS + self.fraction + delta).min(u128::from(u64::MAX) * UNITS)
    }

    fn position(&self, now: u64) -> u64 {
        (self.precise(now) / UNITS) as u64
    }

    fn set(&mut self, mode: Mode, position: u64, now: u64) {
        self.mode = mode;
        self.reverse_tail = false;
        self.reference = None;
        self.anchor = position;
        self.origin = now;
        self.fraction = 0;
        self.residual.0.clear();
        self.credit = 0;
    }

    fn transition(&mut self, mode: Mode, tempo: Tempo, now: u64) {
        let current = self.precise(now);
        let pos = (current / UNITS) as u64;
        let mut reverse_tail = self.reverse_tail;
        if self.mode == Mode::Reverse && !self.chase {
            if let Some(last) = self.cursor {
                // PAUSE/PLAY can arrive between renders. A late correction
                // above last is not a forward crossing. Below last, evaluate
                // only the remaining reverse interval, never a global seek.
                self.cursor = Some(last.max(pos));
                reverse_tail = pos < last;
            }
        }
        let mut residual = std::mem::take(&mut self.residual);
        if self.mode == Mode::Playing {
            let den = self.tempo.den;
            residual.add((self.travelled(now) % u128::from(den)) as u64, den);
        }
        self.set(mode, pos, now);
        self.tempo = tempo;
        self.reverse_tail = reverse_tail;
        self.fraction = current % UNITS;
        if pos != u64::MAX {
            self.credit = residual.credit(tempo.den);
            self.residual = residual;
        }
    }

    fn change_tempo(&mut self, tempo: Tempo, now: u64) -> Result<(), String> {
        if matches!(self.mode, Mode::External | Mode::Reverse) {
            return Err("référence externe active, quitter par TC PAUSE ou TC PLAY".into());
        }
        self.transition(self.mode, tempo, now);
        Ok(())
    }

    fn status(&self, now: u64) -> &'static str {
        match self.mode {
            Mode::Stopped => "STOPPED",
            Mode::Playing if self.tempo.lost(now) => "LOST",
            Mode::Playing => "PLAYING",
            Mode::Paused => "PAUSED",
            Mode::External | Mode::Reverse if self.elapsed(now) >= HOLDOVER_MS => "LOST",
            Mode::Reverse => "REVERSE",
            Mode::External | Mode::Clock => "SYNC",
            Mode::ClockHold if self.tempo.source == Source::Midi(ClockMode::Lost) => "LOST",
            Mode::ClockHold => "PAUSED",
        }
    }
}

/// An output may track only a linear, locally timed transport at real speed.
/// A stopped or paused cursor may provide a single stationary location.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Reference {
    Still,
    Play,
    Blocked,
}

#[derive(Default)]
pub struct Timeline {
    levels: BTreeMap<u16, BTreeMap<u64, u16>>,
    tracks: BTreeMap<u16, BTreeMap<u64, CueNumber>>,
    transport: Transport,
    calibration: latency::Calibration,
    releases: Vec<u16>,
}

fn milliseconds(word: &str) -> Result<u64, String> {
    word.parse()
        .map_err(|_| "position en millisecondes invalide".into())
}

fn cue(word: &str) -> Result<CueAddress, String> {
    let (s, c) = word
        .split_once(':')
        .ok_or("adresse séquence:cue attendue")?;
    let id = |v: &str| {
        v.parse::<u16>()
            .ok()
            .filter(|n| *n > 0)
            .ok_or("identifiant 1..65535 attendu")
    };
    Ok((
        id(s)?,
        CueNumber::parse_with(c, |v| id(v).map_err(str::to_string))?,
    ))
}

impl Timeline {
    pub(crate) fn stopped(&self) -> bool {
        self.transport.mode == Mode::Stopped
    }

    /// One F8 advances the musical timeline by exactly 1/24 of a beat.
    /// Positions use the show convention of 500 ms per quarter at 120 BPM.
    /// No interpolation, unobserved pulse, or launch at Start/Continue/Seek.
    pub fn midi_clock(&mut self, state: ClockState, change: ClockChange, now: u64) {
        let t = &mut self.transport;
        let step = change == ClockChange::Tick;
        if change == ClockChange::Start {
            t.cursor = None;
            t.chase = true;
        }
        if change == ClockChange::Seek || (step && state.position_ms < t.anchor) {
            t.chase = true;
        }
        t.tempo = Tempo {
            source: Source::Midi(state.mode),
            num: state.bpm_milli.map_or(0, u64::from),
            den: 120_000,
            ..Tempo::default()
        };
        t.set(
            if step { Mode::Clock } else { Mode::ClockHold },
            state.position_ms,
            now,
        );
    }
    /// Freeze a retired physical time source. Do not chase pending locates
    /// or turn lost transport into a self-running internal clock.
    pub(crate) fn release_external(&mut self, now: u64) {
        let t = &mut self.transport;
        // A partial MTC group may reserve a port without ever taking
        // control. In particular, do not consume a pending zero marker.
        if t.reference.is_none() && !matches!(t.mode, Mode::Clock | Mode::ClockHold) {
            return;
        }
        // Discard any unrendered edge, but preserve the last forward
        // crossing if a late correction is still catching up.
        let floor = if t.mode == Mode::External && !t.chase {
            t.cursor.unwrap_or(0)
        } else {
            0
        };
        t.transition(Mode::Paused, Tempo::default(), now);
        t.chase = false;
        t.reverse_tail = false;
        t.cursor = Some(t.anchor.max(floor));
    }

    /// Pair the reference and cursor from one monotonic sample. Never
    /// advance a cue, consume an event or release a pending manual level.
    pub fn output_reference(&self, now: u64) -> (Reference, u64) {
        let t = &self.transport;
        let source = match t.mode {
            Mode::Paused | Mode::Stopped => Reference::Still,
            Mode::Playing
                if matches!(t.tempo.source, Source::Rate | Source::Bpm)
                    && t.tempo.num == t.tempo.den =>
            {
                Reference::Play
            }
            _ => Reference::Blocked,
        };
        (source, t.position(now))
    }

    pub(crate) fn position(&self, now: u64) -> u64 {
        self.transport.position(now)
    }
    pub(crate) fn uses_cue(&self, sid: u16, n: CueNumber) -> bool {
        self.tracks
            .get(&sid)
            .is_some_and(|t| t.values().any(|v| *v == n))
    }
    pub(crate) fn rename_cue(&mut self, sid: u16, n: CueNumber, target: CueNumber) {
        self.remap_cues(sid, |old| if old == n { target } else { old });
    }
    pub(crate) fn remap_cues(&mut self, sid: u16, target: impl Fn(CueNumber) -> CueNumber) {
        if let Some(track) = self.tracks.get_mut(&sid) {
            for cue in track.values_mut() {
                *cue = target(*cue);
            }
        }
        self.remap_active(sid, target);
    }
    fn remap_active(&mut self, sid: u16, target: impl Fn(CueNumber) -> CueNumber) {
        if let Some(event) = self.transport.active.get_mut(&sid) {
            event.cue = event.cue.map(target);
        }
    }
    pub(crate) fn marker_count(&self, sid: u16) -> Option<usize> {
        self.tracks.get(&sid).map(BTreeMap::len)
    }
    // On the live path swap only a prepared cue track. The transport,
    // marker identity, position and independent level track stay in place.
    pub(crate) fn swap_markers(
        &mut self,
        sid: u16,
        other: &mut Self,
        target: impl Fn(CueNumber) -> CueNumber,
    ) {
        if let (Some(current), Some(ready)) =
            (self.tracks.get_mut(&sid), other.tracks.get_mut(&sid))
        {
            std::mem::swap(current, ready);
        }
        self.remap_active(sid, target);
    }
    /// Preserve playback during an adjacent journal edit. Do not import the old tracks.
    pub fn inherit(&mut self, old: &Self) {
        self.transport = old.transport.clone();
        self.calibration = old.calibration;
        self.releases.clear();
    }

    /// Undo can cross the creation of the marker's cue while a previously
    /// created successor is still playing. A new branch could then reuse
    /// both its address and its identity. Retire only the duplicate guard,
    /// keeping ownership for a rewind before the first marker.
    pub(crate) fn inherit_playback(&mut self, old: &Self, highest: impl Fn(u16) -> u64) {
        self.inherit(old);
        for (&sid, event) in &mut self.transport.active {
            if event.identity > highest(sid) {
                event.identity = 0;
                event.cue = None;
            }
        }
    }

    /// A second gain stage preserves the manual fader. Evaluate at the requested
    /// instant including paused, lost and seek states. Wide products allow u64 times.
    pub fn gain(&self, sid: u16, now: u64, manual: u16) -> u16 {
        if self.transport.mode == Mode::Stopped {
            return manual;
        }
        let Some(track) = self.levels.get(&sid) else {
            return manual;
        };
        let pos = self.transport.position(now);
        let Some((&t0, &a)) = track.range(..=pos).next_back() else {
            return manual;
        };
        let level = match track.range(pos..).next() {
            Some((&t1, &b)) if t1 > t0 => {
                let span = u128::from(t1 - t0);
                ((u128::from(a) * u128::from(t1 - pos)
                    + u128::from(b) * u128::from(pos - t0)
                    + span / 2)
                    / span) as u16
            }
            _ => a,
        };
        ((u32::from(level) * u32::from(manual) + 32767) / 65535) as u16
    }

    /// An old timeline reader can mistake a fractional marker for the cue
    /// before the point. Reject the entire immutable list before publication.
    pub fn cue_list(&self, extended: bool) -> Result<String, String> {
        use std::fmt::Write;
        let mut events = Vec::new();
        for (&seq, track) in &self.tracks {
            for (&at, &n) in track {
                if !extended && n.integer().is_none() {
                    return Err("TC LIST cue décimale, relire avec CUES3".into());
                }
                events.push((at, seq, n));
            }
        }
        events.sort_unstable();
        let mut list = String::from("TC LIST");
        for (at, seq, n) in events {
            write!(list, " {at}@{seq}:{n}").unwrap();
        }
        Ok(list)
    }

    pub fn command(&mut self, words: &[&str], now: u64) -> Result<String, String> {
        let t = &mut self.transport;
        match words {
            ["TC", action @ ("ADD" | "DELETE"), time, address] => {
                let at = milliseconds(time)?;
                let (seq, n) = cue(address)?;
                if *action == "ADD" {
                    let track = self.tracks.entry(seq).or_default();
                    if track.contains_key(&at) {
                        return Err("séquence déjà affectée à cet instant".into());
                    }
                    track.insert(at, n);
                } else {
                    let track = self.tracks.get_mut(&seq).ok_or("piste absente")?;
                    if track.get(&at) != Some(&n) {
                        return Err("événement absent".into());
                    }
                    track.remove(&at);
                    if track.is_empty() {
                        self.tracks.remove(&seq);
                    }
                }
            }
            ["TC", "LEVEL", time, sid, value] => {
                let at = milliseconds(time)?;
                let sid = sid
                    .parse::<u16>()
                    .ok()
                    .filter(|s| *s != 0)
                    .ok_or("séquence invalide")?;
                if *value == "OFF" {
                    let track = self.levels.get_mut(&sid).ok_or("piste de niveau absente")?;
                    track.remove(&at).ok_or("point absent")?;
                    if track.is_empty() {
                        self.levels.remove(&sid);
                    }
                } else {
                    let level = value.parse::<u16>().map_err(|_| "niveau 0..65535 ou OFF")?;
                    self.levels.entry(sid).or_default().insert(at, level);
                }
            }
            ["TC", "LEVELS"] => {
                use std::fmt::Write;
                let mut list = String::from("TC LEVELS");
                for (s, track) in &self.levels {
                    for (at, v) in track {
                        write!(list, " {at}@{s}={v}").unwrap();
                    }
                }
                return Ok(list);
            }
            ["TC", "LIST"] => return self.cue_list(true),
            ["TC", "LATENCY", ..] => return self.latency(words, now),
            ["TC", "STATUS"] => {
                let count: usize = self.tracks.values().map(BTreeMap::len).sum();
                return Ok(format!(
                    "TC STATUS mode={} position_ms={} events={count}",
                    t.status(now),
                    t.position(now)
                ));
            }
            ["TC", "TEMPO"] => return Ok(format!("TC TEMPO {}", t.tempo.report(now))),
            ["TC", op @ ("RATE" | "BPM"), v] => {
                let n = v
                    .parse::<u64>()
                    .map_err(|_| "entier de vitesse ou tempo attendu")?;
                let (source, den) = match *op {
                    "RATE" if (1..=400).contains(&n) => (Source::Rate, 100),
                    "BPM" if (30..=300).contains(&n) => (Source::Bpm, 120),
                    _ => return Err("RATE 1..400 % ou BPM 30..300".into()),
                };
                t.change_tempo(
                    Tempo {
                        source,
                        num: n,
                        den,
                        ..Tempo::default()
                    },
                    now,
                )?;
                return Ok(format!("TC {op} {n} {}", t.tempo.report(now)));
            }
            ["TC", op @ ("TAP" | "BEAT")] => {
                let source = if *op == "TAP" {
                    Source::Tap
                } else {
                    Source::Beat
                };
                t.change_tempo(t.tempo.edge(source, now)?, now)?;
                return Ok(format!("TC {op} {}", t.tempo.report(now)));
            }
            ["TC", "PLAY"] => t.transition(Mode::Playing, t.tempo, now),
            ["TC", "PAUSE"] => {
                if t.mode != Mode::Stopped {
                    t.transition(Mode::Paused, t.tempo, now);
                }
            }
            ["TC", "STOP"] => {
                *t = Transport::default();
                self.releases.clear();
            }
            ["TC", "SEEK", ms] => {
                let pos = milliseconds(ms)?;
                let mode = if t.mode == Mode::Playing {
                    Mode::Playing
                } else {
                    Mode::Paused
                };
                t.set(mode, pos, now);
                t.chase = true;
            }
            ["TC", "SYNC", ms] => {
                self.reference(Input::Sync, milliseconds(ms)?, Motion::Forward, now);
            }
            _ => return Err("commande TC invalide".into()),
        }
        Ok(words.join(" "))
    }

    /// A jump costs one ordered lookup per sequence, independent of the number
    /// of markers skipped. Identical timestamps are ordered by sequence ID.
    pub fn tick(&mut self, now: u64) -> Vec<Crossing> {
        self.tick_with(now, |_, _| 0)
            .into_iter()
            .map(|(s, n)| Crossing(s, n))
            .collect()
    }

    /// Resolve the identity only for a crossing or a chase, after filtering
    /// unchanged cursor positions. A FOLLOW never replaces this marker.
    pub(crate) fn tick_with(
        &mut self,
        now: u64,
        identity: impl Fn(u16, CueNumber) -> u64,
    ) -> Vec<CueAddress> {
        let t = &mut self.transport;
        let pos = t.position(now);
        // Resolve at most one interval per frame, even if internal PLAY
        // has already overtaken the last reverse position.
        let tail = std::mem::take(&mut t.reverse_tail);
        let reverse = t.mode == Mode::Reverse || (tail && t.cursor.is_some_and(|p| pos < p));
        let no_progress = t
            .cursor
            .is_some_and(|p| if reverse { pos >= p } else { pos <= p });
        if matches!(t.mode, Mode::Stopped | Mode::ClockHold) || (!t.chase && no_progress) {
            return Vec::new();
        }
        if t.chase || reverse {
            t.active.retain(|&seq, _| {
                // Crossing the first marker backwards releases ownership.
                // Merely removing it or moving it past both endpoints of
                // this interval must not black out a running sequence.
                let first = self.tracks.get(&seq).and_then(BTreeMap::first_key_value);
                let release = match first {
                    Some((&at, _)) => pos < at && (t.chase || t.cursor.is_some_and(|p| at <= p)),
                    None => t.chase,
                };
                if release {
                    self.releases.push(seq);
                }
                !release
            });
        }
        let mut due = Vec::new();
        for (&seq, track) in &self.tracks {
            let Some((&at, &n)) = track.range(..=pos).next_back() else {
                continue;
            };
            if !t.chase
                && t.cursor.is_some_and(|p| {
                    if reverse {
                        // Keep a manual takeover until a marker is crossed.
                        track
                            .range(..=p)
                            .next_back()
                            .is_some_and(|(&last, _)| last == at)
                    } else {
                        at <= p
                    }
                })
            {
                continue;
            }
            let event = Event {
                at,
                cue: Some(n),
                identity: identity(seq, n),
            };
            if !t.active.get(&seq).is_some_and(|old| old.matches(event))
                || (t.mode == Mode::Clock && t.cursor.is_none())
            {
                due.push((at, seq, n));
                t.active.insert(seq, event);
            }
        }
        t.cursor = Some(pos);
        t.chase = false;
        due.sort_unstable();
        due.into_iter().map(|(_, seq, n)| (seq, n)).collect()
    }

    pub fn manual(&mut self, sid: u16) {
        self.transport.active.remove(&sid);
    }

    /// Drain after tick and before executing the new GO list.
    pub fn take_releases(&mut self) -> Vec<u16> {
        std::mem::take(&mut self.releases)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn send(t: &mut Timeline, now: u64, s: &str) -> String {
        t.command(&s.split_whitespace().collect::<Vec<_>>(), now)
            .unwrap()
    }
    fn show() -> Timeline {
        let mut t = Timeline::default();
        for cmd in [
            "TC ADD 0 2:1",
            "TC ADD 100 1:2",
            "TC ADD 200 1:3",
            "TC ADD 200 2:4",
            "TC ADD 300 1:3",
        ] {
            assert_eq!(send(&mut t, 0, cmd), cmd);
        }
        t
    }
    #[test]
    fn edits_are_atomic_and_sorted() {
        let mut t = show();
        let before = send(&mut t, 0, "TC LIST");
        assert_eq!(before, "TC LIST 0@2:1 100@1:2 200@1:3 200@2:4 300@1:3");
        for cmd in [
            "TC ADD 100 1:4",
            "TC DELETE 200 1:2",
            "TC ADD 50 0:2",
            "TC ADD -1 1:3",
            "TC ADD 1 1:65536",
            "TC DELETE 100 1",
            "TC SYNC X",
            "TC SEEK 30x",
        ] {
            assert!(
                t.command(&cmd.split_whitespace().collect::<Vec<_>>(), 1)
                    .is_err(),
                "{cmd}"
            );
            assert_eq!(send(&mut t, 1, "TC LIST"), before);
        }
        send(&mut t, 10, "TC DELETE 100 1:2");
        assert_eq!(
            send(&mut t, 10, "TC STATUS"),
            "TC STATUS mode=STOPPED position_ms=0 events=4"
        );
        assert!(t.tick(500).is_empty());
    }
    #[test]
    fn pause_starts_at_exact_zero_and_keeps_last_due_edge() {
        let mut t = show();
        send(&mut t, 50, "TC PAUSE");
        assert!(t.tick(50).is_empty());
        send(&mut t, 60, "TC PLAY");
        assert_eq!(t.tick(60), [(2, 1)]);
        assert!(t.tick(61).is_empty());
        send(&mut t, 160, "TC PAUSE");
        assert_eq!(t.tick(161), [(1, 2)]);
        assert!(t.tick(8000).is_empty());
        send(&mut t, 8000, "TC PLAY");
        assert!(t.tick(8099).is_empty());
        assert_eq!(t.tick(8100), [(1, 3), (2, 4)]);
        assert_eq!(t.tick(8200), [(1, 3)]);
        assert!(t.tick(8200).is_empty());
        send(&mut t, 8300, "TC STOP");
        assert!(t.tick(8400).is_empty());
        send(&mut t, 8500, "TC PLAY");
        assert_eq!(t.tick(8500), [(2, 1)]);
    }
    #[test]
    fn jump_chases_latest_per_sequence_and_rearms_on_rewind() {
        let mut t = show();
        send(&mut t, 0, "TC SEEK 350");
        assert_eq!(t.tick(100), [(2, 4), (1, 3)]);
        assert!(t.tick(200).is_empty());
        send(&mut t, 200, "TC SEEK 350");
        assert!(t.tick(200).is_empty());
        send(&mut t, 200, "TC SEEK 150");
        assert_eq!(t.tick(201), [(2, 1), (1, 2)]);
        send(&mut t, 300, "TC SEEK 50");
        assert!(t.tick(300).is_empty());
        assert_eq!(t.take_releases(), [1]);
        assert!(t.take_releases().is_empty());
        send(&mut t, 400, "TC PLAY");
        assert_eq!(t.tick(450), [(1, 2)]);
        assert_eq!(t.tick(u64::MAX), [(2, 4), (1, 3)]);
        assert!(t.tick(u64::MAX).is_empty());
    }
    #[test]
    fn external_loss_duplicate_and_late_recovery() {
        let mut t = show();
        send(&mut t, 5, "TC SYNC 0");
        assert_eq!(t.tick(5), [(2, 1)]);
        send(&mut t, 100, "TC SYNC 0");
        assert_eq!(t.tick(105), [(1, 2)]);
        assert_eq!(t.tick(254), [(1, 3), (2, 4)]);
        assert!(send(&mut t, 254, "TC STATUS").contains("mode=SYNC position_ms=249"));
        assert!(send(&mut t, 255, "TC STATUS").contains("mode=LOST position_ms=250"));
        assert!(t.tick(3000).is_empty());
        send(&mut t, 3000, "TC SYNC 150");
        assert!(t.tick(3000).is_empty());
        assert!(t.tick(3100).is_empty());
        assert_eq!(t.tick(3150), [(1, 3)]);
        send(&mut t, 3300, "TC SYNC 50");
        assert_eq!(t.tick(3300), [(2, 1)]);
        assert_eq!(t.take_releases(), [1]);
    }
    #[test]
    fn inheriting_keeps_transport_and_new_schedule() {
        let mut old = show();
        send(&mut old, 0, "TC PLAY");
        assert_eq!(old.tick(100), [(2, 1), (1, 2)]);
        let mut next = show();
        send(&mut next, 0, "TC DELETE 200 1:3");
        send(&mut next, 0, "TC ADD 175 1:9");
        next.inherit(&old);
        assert!(next.tick(100).is_empty());
        assert_eq!(next.tick(175), [(1, 9)]);
        assert_eq!(next.tick(200), [(2, 4)]);
    }
    #[test]
    fn extreme_external_clock_saturates() {
        let mut t = show();
        send(&mut t, 0, "TC SYNC 18446744073709551614");
        assert_eq!(t.tick(1), [(2, 4), (1, 3)]);
        assert_eq!(
            send(&mut t, u64::MAX, "TC STATUS"),
            "TC STATUS mode=LOST position_ms=18446744073709551615 events=5"
        );
    }

    #[test]
    fn rates_keep_fractional_time_through_pause_and_seek() {
        let mut t = show();
        send(&mut t, 0, "TC RATE 50");
        send(&mut t, 0, "TC PLAY");
        assert_eq!(t.tick(199), [(2, 1)]);
        send(&mut t, 199, "TC PAUSE");
        assert_eq!(t.transport.position(250), 99);
        send(&mut t, 250, "TC PLAY");
        assert_eq!(t.tick(251), [(1, 2)]);
        send(&mut t, 251, "TC RATE 200");
        assert_eq!(t.transport.position(251), 100);
        assert!(t.tick(300).is_empty());
        assert_eq!(t.tick(301), [(1, 3), (2, 4)]);
        send(&mut t, 302, "TC SEEK 0");
        assert_eq!(t.tick(302), [(2, 1)]);
        assert_eq!(t.tick(352), [(1, 2)]);
        send(&mut t, 352, "TC STOP");
        assert_eq!(
            send(&mut t, 352, "TC TEMPO"),
            "TC TEMPO rate_pct=100.000 bpm=120.000 source=RATE beat_state=OFF"
        );
    }
    #[test]
    fn tempo_survives_adjacent_edits_and_controls_level_envelopes() {
        let mut t = Timeline::default();
        send(&mut t, 0, "TC LEVEL 0 1 0");
        send(&mut t, 0, "TC LEVEL 1000 1 60000");
        send(&mut t, 0, "TC PLAY");
        send(&mut t, 250, "TC BPM 60");
        assert_eq!(t.gain(1, 250, 65535), 15000);
        assert_eq!(t.gain(1, 750, 65535), 30000);
        send(&mut t, 750, "TC BPM 240");
        assert_eq!(t.gain(1, 750, 65535), 30000);
        assert_eq!(t.gain(1, 1000, 65535), 60000);
        let mut new = show();
        new.inherit(&t);
        assert_eq!(new.transport.position(1100), 1200);
    }
    #[test]
    fn tapped_speed_keeps_running_rejects_bounce_and_restarts_acquisition() {
        let mut t = Timeline::default();
        send(&mut t, 0, "TC PLAY");
        assert!(send(&mut t, 100, "TC TAP").contains("beat_state=WAIT"));
        assert!(t.command(&["TC", "TAP"], 299).is_err());
        assert!(send(&mut t, 300, "TC TAP").contains("bpm=300.000 source=TAP beat_state=HOLD"));
        assert_eq!(t.transport.position(10300), 25300);
        assert!(send(&mut t, 10300, "TC TAP").contains("beat_state=WAIT"));
        assert!(send(&mut t, 12300, "TC TAP").contains("bpm=30.000"));
        assert_eq!(t.transport.position(14300), 30800);
    }
    #[test]
    fn beat_stream_loses_and_reacquires_without_jump_or_retrigger() {
        let mut t = Timeline::default();
        send(&mut t, 0, "TC ADD 1400 1:1");
        send(&mut t, 0, "TC ADD 1401 1:2");
        send(&mut t, 0, "TC PLAY");
        send(&mut t, 0, "TC BEAT");
        assert!(send(&mut t, 400, "TC BEAT").contains("bpm=150.000 source=BEAT beat_state=LOCKED"));
        assert!(t.tick(1199).is_empty());
        assert_eq!(t.tick(1200), [(1, 1)]);
        assert!(send(&mut t, 1200, "TC STATUS").contains("mode=LOST position_ms=1400"));
        assert!(t.tick(3000).is_empty());
        assert!(send(&mut t, 3000, "TC BEAT").contains("beat_state=WAIT"));
        assert_eq!(t.transport.position(3000), 1400);
        assert!(t.tick(3000).is_empty());
        assert_eq!(t.tick(3001), [(1, 2)]);
        assert!(send(&mut t, 5000, "TC BEAT").contains("bpm=30.000"));
        send(&mut t, 5000, "TC PAUSE");
        send(&mut t, 5500, "TC BEAT");
        assert_eq!(t.transport.position(6000), 3900);
        send(&mut t, 6000, "TC PLAY");
        assert_eq!(t.transport.position(6300), 4200);
        assert_eq!(t.transport.position(6900), 4400);
        send(&mut t, 6900, "TC RATE 100");
        assert_eq!(t.transport.position(7000), 4500);
    }
    #[test]
    fn bad_rates_are_atomic_and_external_clock_has_priority() {
        let mut t = Timeline::default();
        send(&mut t, 0, "TC RATE 400");
        send(&mut t, 0, "TC PLAY");
        for bad in [
            "TC RATE 0",
            "TC RATE -1",
            "TC RATE 401",
            "TC BPM 29",
            "TC BPM 301",
            "TC BPM NAN",
            "TC TAP 1",
        ] {
            assert!(t
                .command(&bad.split_whitespace().collect::<Vec<_>>(), 30)
                .is_err());
        }
        assert_eq!(t.transport.position(100), 400);
        send(&mut t, 100, "TC SYNC 1000");
        assert!(t.command(&["TC", "BEAT"], 200).is_err());
        assert!(t.command(&["TC", "BPM", "80"], 200).is_err());
        assert_eq!(t.transport.position(350), 1250);
        send(&mut t, 351, "TC PLAY");
        assert_eq!(t.transport.position(451), 1350);
        send(&mut t, 451, "TC RATE 400");
        assert_eq!(t.transport.position(u64::MAX), u64::MAX);
        send(&mut t, u64::MAX, "TC BEAT");
        assert!(!t.transport.tempo.lost(u64::MAX));
    }
    #[test]
    fn integer_bpm_changes_and_long_running_taps_do_not_drag() {
        let mut t = Timeline::default();
        send(&mut t, 0, "TC PLAY");
        for now in 0..600 {
            send(&mut t, now, "TC BPM 100");
        }
        assert_eq!(t.transport.position(600), 500);
        send(&mut t, 600, "TC TAP");
        send(&mut t, 933, "TC TAP");
        let start = t.transport.precise(933);
        assert_eq!(
            t.transport.precise(933 + 333 * 100000),
            start + 500 * 100000 * UNITS
        );
    }
}
