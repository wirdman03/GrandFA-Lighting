//! One owner per parameter. Competition compares class, numeric rank, HTP
//! value (intensity only) and launch order. The two layers vote independently.
use super::*;
use mixer::{scale, Sequence};

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) enum Mode {
    #[default]
    Htp,
    Ltp,
    Swap,
    Super,
}
impl Mode {
    pub(super) fn parse(v: &str) -> Result<Self> {
        match v {
            "HTP" => Ok(Self::Htp),
            "LTP" => Ok(Self::Ltp),
            "SWAP" => Ok(Self::Swap),
            "SUPER" => Ok(Self::Super),
            _ => Err("mode HTP, LTP, SWAP ou SUPER attendu".into()),
        }
    }
    pub(super) fn label(self) -> &'static str {
        match self {
            Self::Htp => "HTP",
            Self::Ltp => "LTP",
            Self::Swap => "SWAP",
            Self::Super => "SUPER",
        }
    }
    fn class(self) -> u8 {
        match self {
            Self::Super => 2,
            Self::Swap => 1,
            _ => 0,
        }
    }
}
#[derive(Clone, Copy, Debug)]
pub(super) struct Candidate {
    pub value: i32,
    pub source: u16,
    // STOP discards Playback immediately. Keep its cue together with the
    // winning sequence in the existing envelope, outside the voting key.
    pub cue: Option<CueNumber>,
    pub mode: Mode,
    pub priority: u8,
    pub order: u64,
    pub weight: u16,
    pub releasing: bool,
}
impl Candidate {
    pub fn home(value: u16) -> Self {
        Self {
            value: i32::from(value),
            source: 0,
            cue: None,
            mode: Mode::Ltp,
            priority: 0,
            order: 0,
            weight: 65535,
            releasing: false,
        }
    }
    pub fn elevated(self) -> bool {
        self.mode == Mode::Super
    }
    fn rank(self) -> (u8, u8) {
        (self.mode.class(), self.priority)
    }
    fn backdrop(self, previous: Self, home: i32) -> i32 {
        if self.rank() == previous.rank() {
            previous.value
        } else {
            home
        }
    }
    fn key(self) -> ((u8, u8), bool, i32, u64) {
        let htp = self.mode == Mode::Htp;
        (
            self.rank(),
            htp,
            if htp { self.value } else { 0 },
            self.order,
        )
    }
    pub fn covers(self, other: Self) -> bool {
        (self.rank(), self.order) > (other.rank(), other.order)
    }
    // A fresh GO at equal rank always wins the order tie. It also
    // removes any previous release belonging to its own sequence.
    pub fn survives_go(self, sid: u16, seq: &Sequence, k: Key, signed: bool) -> bool {
        self.source != sid
            && self.rank()
                > (
                    seq.attribute_mode(k, signed).class(),
                    seq.priority.unwrap_or(100),
                )
    }
    pub fn owner(self) -> String {
        if self.source == 0 {
            "DEFAULT".into()
        } else {
            format!("SEQ:{}", self.source)
        }
    }
}

// A normal show uses a single accumulator with no heap allocation. Only
// partial Soft LTP weights require ordered composition over previous owners.
pub(super) struct Vote {
    winner: Candidate,
    partial: Vec<Candidate>,
    home: i32,
}
impl Vote {
    pub fn new(home: u16) -> Self {
        Self {
            winner: Candidate::home(home),
            partial: Vec::new(),
            home: i32::from(home),
        }
    }
    pub fn push(&mut self, c: Candidate) {
        if c.weight == 0 || c.key() <= self.winner.key() {
            return;
        }
        if c.weight == 65535 {
            self.winner = c
        } else {
            self.partial.push(c)
        }
    }
    pub fn finish(mut self) -> Candidate {
        self.partial.sort_unstable_by_key(|c| c.order);
        let mut best = self.winner;
        for c in self.partial {
            if c.key() <= best.key() {
                continue;
            }
            let previous = c.backdrop(best, self.home);
            best = Candidate {
                value: relative::lerp(previous, c.value, u64::from(c.weight), 65535),
                ..c
            };
        }
        best
    }
}
impl Sequence {
    pub(super) fn nominee(
        &self,
        sid: u16,
        order: u64,
        k: Key,
        signed: bool,
        weight: u16,
        value: i32,
    ) -> Candidate {
        Candidate {
            value,
            source: sid,
            cue: self.live.as_ref().map(|p| p.cue),
            mode: self.attribute_mode(k, signed),
            priority: self.priority.unwrap_or(100),
            order,
            weight,
            releasing: false,
        }
    }

    // For every non-intensity parameter the winner is independent of
    // the emitted level. SWAP is LTP there, just as HTP is.
    fn non_dim_mode(&self) -> Mode {
        match self.mode {
            Mode::Htp | Mode::Swap => Mode::Ltp,
            m => m,
        }
    }

    pub(super) fn non_dim_rank(&self, order: u64) -> (u8, u8, u64) {
        (
            self.non_dim_mode().class(),
            self.priority.unwrap_or(100),
            order,
        )
    }

    pub fn attribute_mode(&self, k: Key, signed: bool) -> Mode {
        if k.1 != "DIM" {
            return self.non_dim_mode();
        }
        match self.mode {
            Mode::Htp if signed => Mode::Ltp,
            m => m,
        }
    }
}
impl Engine {
    pub(super) fn playback_master(&self, s: &Sequence) -> u16 {
        self.mixer.groups[usize::from(s.group)].unwrap_or(65535)
    }
    pub(super) fn playback_gain(&self, sid: u16, s: &Sequence, now: u64) -> u16 {
        scale(
            self.timeline.gain(sid, now, s.level()),
            self.playback_master(s),
        )
    }
    pub(super) fn sample_gain(&self, sid: u16, s: &Sequence, k: Key, now: u64) -> u16 {
        if k.1 != "DIM" {
            65535
        } else {
            self.dim_gain(sid, s, now)
        }
    }
    pub(super) fn dim_gain(&self, sid: u16, s: &Sequence, now: u64) -> u16 {
        if s.soft {
            self.playback_master(s)
        } else {
            self.playback_gain(sid, s, now)
        }
    }
    pub(super) fn sequence_weight(&self, sid: u16, s: &Sequence, now: u64) -> u16 {
        if s.soft {
            self.timeline.gain(sid, now, s.level())
        } else {
            65535
        }
    }
    /// A STOP envelope already includes any Soft LTP blend. On a takeover
    /// by the same sequence, recover its contribution before that blend.
    /// Reuse the lower vote already taken at the GO.
    pub(super) fn pickup_release(
        &self,
        s: &Sequence,
        k: Key,
        now: u64,
        signed: bool,
        held: Candidate,
        lower: Candidate,
    ) -> i32 {
        let weight = self.sequence_weight(held.source, s, now);
        if weight == 0 || weight == u16::MAX {
            return held.value;
        }
        let home = if signed { 0 } else { self.home(k) };
        let next = s.nominee(held.source, held.order, k, signed, weight, 0);
        let base = next.backdrop(lower, i32::from(home));
        let numerator = i64::from(held.value - base) * 65535;
        let weight = i64::from(weight);
        let delta = (numerator + numerator.signum() * (weight / 2)) / weight;
        // The lower level or fader may have moved during STOP. In that
        // case the original output can lie outside the available range.
        (i64::from(base) + delta).clamp(if signed { -65535 } else { 0 }, 65535) as i32
    }
    pub(super) fn candidate(
        &self,
        sid: u16,
        s: &Sequence,
        k: Key,
        now: u64,
        signed: bool,
    ) -> Option<Candidate> {
        let p = s.live.as_ref()?;
        let value = if signed {
            let t = p.changes.get(&k)?;
            self.change_sample(
                t,
                p.clock.position(now),
                now,
                self.sample_gain(sid, s, k, now),
            )?
        } else {
            let t = p.tracks.get(&k)?;
            i32::from(self.sample_track(
                t,
                p.clock.position(now),
                now,
                self.sample_gain(sid, s, k, now),
            )?)
        };
        Some(s.nominee(
            sid,
            p.order,
            k,
            signed,
            self.sequence_weight(sid, s, now),
            value,
        ))
    }
    pub(super) fn vote(&self, k: Key, now: u64, signed: bool) -> Candidate {
        let mut vote = Vote::new(if signed { 0 } else { self.home(k) });
        for (&sid, s) in &self.mixer.sequences {
            if let Some(c) = self.candidate(sid, s, k, now, signed) {
                vote.push(c)
            }
        }
        vote.finish()
    }
    /// An executor, including a mapped MIDI or OSC input, can take the
    /// sequence fader without editing the journal or advancing its revision.
    /// Compare the unscaled value seen in MIXVIEW, never a fading DMX result.
    pub fn set_observed_fader(
        &mut self,
        sid: u16,
        observed: u16,
        value: u16,
        now: u64,
    ) -> Result<String> {
        let current = self
            .mixer
            .sequences
            .get(&sid)
            .ok_or("séquence absente")?
            .level();
        if current != observed {
            return Err("fader repris, actualiser et vérifier son niveau".into());
        }
        self.apply(&format!("FADER {sid} {value}"), now)
    }

    pub(super) fn mix_view(&self, raw: &[&str], now: u64) -> Result<String> {
        use std::fmt::Write;
        let ["MIXVIEW", fixture, attribute, start, tag] = raw else {
            return Err("MIXVIEW projecteur attribut début requête".into());
        };
        let prefix = format!(
            "MIXVIEW #{}",
            tag.parse::<u32>().map_err(|_| "requête invalide")?
        );
        let parse = || -> Result<_> {
            let i = number(fixture)?;
            let a = attr(attribute)?;
            if i == 0 && a != "DIM" {
                return Err("utiliser 0 DIM sans sonde".into());
            }
            if i != 0
                && self
                    .patch
                    .get(&i)
                    .is_none_or(|f| f.profile.width(a).is_none())
            {
                return Err("attribut absent".into());
            }
            Ok((
                i,
                a,
                start
                    .parse::<usize>()
                    .map_err(|_| "début de page invalide")?,
            ))
        };
        let (i, a, start) = parse().map_err(|e| format!("{prefix} {e}"))?;
        let k = (i, a);
        let trace = if i == 0 {
            String::new()
        } else {
            self.output(k, now, true).1
        };
        let field = |prefix: &str| {
            trace
                .split_whitespace()
                .find_map(|t| t.strip_prefix(prefix))
                .unwrap_or("-")
        };
        let groups = (1..=16)
            .map(|g| format!("{g}:{}", self.mixer.groups[g].unwrap_or(65535)))
            .collect::<Vec<_>>()
            .join(",");
        let mut reply=format!("{prefix} id={i} attr={a} owner={} value={} adjust={} adjust_owner={} master={} groups={groups} start={start} total={}",
            field("owner="),field("value="),field("adjust="),field("adjust_owner="),self.master.unwrap_or(65535),self.mixer.sequences.len());
        for (&sid, s) in self.mixer.sequences.iter().skip(start).take(32) {
            let cue = s.live.as_ref().map_or("-".into(), |p| p.cue.to_string());
            let name = if s.name.is_empty() { "-" } else { &s.name };
            let order = s.live.as_ref().map_or(0, |p| p.order);
            let candidate = |signed| {
                self.candidate(sid, s, k, now, signed)
                    .map_or("-".into(), |c| c.value.to_string())
            };
            write!(
                reply,
                " {sid}@{name}@{cue}@{}@{}@{}@{}@{}@{}@{}@{}@{order}",
                s.mode.label(),
                s.priority.unwrap_or(100),
                u8::from(s.soft),
                s.level(),
                self.playback_gain(sid, s, now),
                s.group,
                candidate(false),
                candidate(true)
            )
            .unwrap()
        }
        Ok(reply)
    }
}
