mod fast;
mod playing;
use super::*;
use priority::{Candidate, Mode};

#[derive(Default)]
pub(super) struct Sequence {
    pub cues: tracking::Table<CueNumber, Cue>,
    pub next_identity: u64,
    pub name: String,
    pub priority: Option<u8>,
    pub fader: Option<u16>,
    pub override_level: Option<u16>,
    pub mode: Mode,
    pub soft: bool,
    pub group: u16,
    pub isolated: bool,
    pub(super) ignore_exec_time: bool,
    pub live: Option<Playback>,
    // Volatile stamp for the sequence sheet. It must change on STOP even
    // if there is no live cue, and can never wrap back to an earlier state.
    pub(super) transport_stamp: u64,
    // Volatile, independent of GO/STOP and of the durable fader setting.
    // Two changes can return to the same 16-bit value between desk polls.
    pub(super) fader_stamp: u64,
}
pub(super) struct Playback {
    pub cue: CueNumber,
    pub(super) origins: preset_refs::Origins,
    pub(super) inputs: Option<tracking::Inputs>,
    pub(super) clock: hold::Clock,
    pub(super) transition: u64,
    pub(super) order: u64,
    pub(super) tracks: Map<Key, Track>,
    pub(super) changes: Map<Key, relative::Change>,
    // Sparse diagnostic, scoped to this launch and never used for rendering.
    limits: Map<Key, (u16, u16)>,
}
pub(super) struct Track {
    from: u16,
    pub(super) target: Value,
    delay: u64,
    fade: u64,
    pub(super) existing: bool,
    from_output: bool,
}

// A sub-millisecond remainder belongs only to a timed FOLLOW launch.
// A manual cut starts its local effects at zero, never at the end of a fade.
#[derive(Clone, Copy)]
enum Start {
    Timed,
    Follow(u16),
    Cut,
}

#[derive(Default)]
pub(super) struct Mixer {
    pub sequences: Map<u16, Sequence>,
    pub groups: [Option<u16>; 17],
    serial: u64,
    releases: releases::Releases,
}
pub(super) fn address(s: &str) -> Result<CueAddress> {
    let (seq, cue) = s.split_once(':').unwrap_or(("1", s));
    Ok((id(seq)?, CueNumber::parse_with(cue, id)?))
}
pub(super) fn position_address(s: &str) -> Result<(u16, u16)> {
    match s.split_once(':') {
        Some((seq, cue)) => Ok((id(seq)?, id(cue)?)),
        None => Ok((1, id(s)?)),
    }
}
fn blend(a: u16, b: u16, t: u64, d: u64) -> u16 {
    if t >= d {
        b
    } else {
        ((a as u64 * (d - t) + b as u64 * t + d / 2) / d) as u16
    }
}
// A clipped sum followed by a crossfade is monotone and changes by at
// most one code per input step. Keep the true base if possible. Usually
// a direct shift suffices; across a clipping boundary pick the nearest
// matching base with at most 16 bisections at GO, never in the frame loop.
fn pickup_level(base: u16, wanted: u16, project: impl Fn(u16) -> u16) -> u16 {
    let current = project(base);
    if current == wanted {
        return base;
    }
    let mut near = relative::add(base, i32::from(wanted) - i32::from(current));
    if project(near) == wanted {
        return near;
    }
    let higher = current < wanted;
    let mut far = if higher { u16::MAX } else { 0 };
    while near.abs_diff(far) > 1 {
        let mid = near.midpoint(far);
        let result = project(mid);
        if (higher && result < wanted) || (!higher && result > wanted) {
            near = mid;
        } else {
            far = mid;
        }
    }
    far
}
pub(super) fn scale(x: u16, y: u16) -> u16 {
    ((x as u32 * y as u32 + 32767) / 65535) as u16
}
impl Sequence {
    pub(super) fn transport_changed(&mut self) {
        self.transport_stamp = self.transport_stamp.saturating_add(1);
    }
    pub(super) fn fader_claimed(&mut self) {
        self.fader_stamp = self.fader_stamp.saturating_add(1);
    }
    pub fn level(&self) -> u16 {
        self.override_level.or(self.fader).unwrap_or(65535)
    }

    pub fn tracked(&self, n: CueNumber, groups: &Map<u16, Vec<u16>>) -> Look {
        self.tracked_layer(n, groups)
    }
}
impl Engine {
    pub(super) fn sample_track(&self, t: &Track, local: u128, now: u64, gain: u16) -> Option<u16> {
        let delay = hold::ticks(t.delay);
        if local < delay {
            return t.existing.then_some(if t.from_output {
                t.from
            } else {
                scale(t.from, gain)
            });
        }
        let elapsed = local - delay;
        let target = self.resolve_ticks(t.target, elapsed, now);
        let (dt, fade) = hold::ramp(elapsed, t.fade);
        if t.from_output {
            Some(blend(t.from, scale(target, gain), dt, fade))
        } else {
            Some(scale(blend(t.from, target, dt, fade), gain))
        }
    }
    pub(super) fn releasing(&self, now: u64) -> bool {
        self.mixer.releases.pending(now) || self.layers.releasing(now)
    }
    pub(super) fn mix(&self, k: Key, now: u64) -> Candidate {
        self.mix_vote(k, now, self.vote(k, now, false))
    }
    fn mix_vote(&self, k: Key, now: u64, best: Candidate) -> Candidate {
        self.mixer.releases.mix(k, now, best)
    }
    pub(super) fn upper_release(
        &self,
        k: Key,
        now: u64,
        best: Candidate,
    ) -> Option<(Candidate, u64, u64)> {
        self.mixer.releases.upper(k, now, best)
    }
    pub(super) fn upper_owns(&self, k: Key, now: u64) -> bool {
        let base = self.mix(k, now);
        base.elevated() || self.upper_release(k, now, base).is_some()
    }
    // The SUPER correction has its own vote and envelope. Recover the exact
    // absolute base before addition. Clipping a 16-bit sum is irreversible.
    fn bare_absolute(&self, key: Key, now: u64, base: Candidate) -> u16 {
        let level = self.overlay(key, now, base, base.value as u16, false).0;
        if let Some((from, dt, d)) = self.upper_release(key, now, base) {
            blend(from.value as u16, level, dt, d)
        } else {
            level
        }
    }
    fn super_absolute_start(
        &self,
        key: Key,
        now: u64,
        base: Candidate,
        sid: u16,
        new_signed: bool,
        holding_base: bool,
    ) -> u16 {
        let signed = self.signed_mix(key, now);
        let held = self
            .upper_release(key, now, base)
            .filter(|(h, _, _)| h.survives_go(sid, &self.mixer.sequences[&sid], key, false));
        let correction = self.upper_adjust_release(key, now, signed);
        // Under a stronger release the new track replaces its destination.
        // Sampling the already crossfaded level would apply the fade twice.
        let own_signed = new_signed && signed.releasing && signed.source == sid;
        if correction.is_none() && !signed.elevated() && !own_signed {
            return if held.is_some() {
                self.pre_super(key, now, base, signed, false).0
            } else {
                self.composite(key, now, false, None).0
            };
        }
        let bare = if held.is_some() {
            self.overlay(key, now, base, base.value as u16, false).0
        } else {
            self.bare_absolute(key, now, base)
        };
        let Some((old, dt, d)) = correction else {
            return bare;
        };
        // If only this base is held through the delay, another owner's
        // signed release still fades towards the newly masked lower vote.
        // Pick up its visible share here, just as for a base-only launch.
        if (new_signed && !holding_base) || old.source == sid {
            return bare;
        }
        if held.is_some_and(|(h, t, l)| (h.source, t, l) == (old.source, dt, d)) {
            return if signed.elevated() {
                bare
            } else {
                self.pre_super(key, now, base, signed, false).0
            };
        }
        // A different signed owner continues its own fade. Ordinary
        // corrections disappear under this new SUPER base. Keep the visible
        // start before trim, override, grand master and calibration.
        let end = if signed.elevated() { signed.value } else { 0 };
        let visible = self.composite(key, now, false, None).0;
        pickup_level(bare, visible, |x| {
            let b = held.map_or(x, |(h, t, l)| blend(h.value as u16, x, t, l));
            blend(relative::add(b, old.value), relative::add(b, end), dt, d)
        })
    }
    pub(super) fn super_change_start(
        &self,
        key: Key,
        now: u64,
        signed: Candidate,
        new_absolute: Option<&Track>,
        sid: u16,
    ) -> i32 {
        if let Some((old, dt, d)) = self.upper_adjust_release(key, now, signed) {
            let stays = old.survives_go(sid, &self.mixer.sequences[&sid], key, true);
            if let Some(track) =
                new_absolute.filter(|t| t.existing && t.delay > 0 && old.source != sid)
            {
                // The held SUPER base has already absorbed the ordinary
                // correction. Only the remaining signed vote belongs here.
                let end = if signed.elevated() { signed.value } else { 0 };
                if stays {
                    return end;
                }
                let visible = self.composite(key, now, false, None).0;
                return i32::from(visible) - i32::from(track.from);
            }
            if stays {
                if signed.elevated() {
                    return signed.value;
                }
                let base = self.mix(key, now);
                let target = self.pre_super(key, now, base, signed, false).0;
                let bare = self.overlay(key, now, base, base.value as u16, false).0;
                // Two distinct owners fade independently. A pair uses one
                // crossfade of its already corrected destination.
                if let Some((h, t, l)) = self.upper_release(key, now, base) {
                    if (h.source, t, l) != (old.source, dt, d) {
                        let a = h.value as u16;
                        return i32::from(blend(a, target, t, l)) - i32::from(blend(a, bare, t, l));
                    }
                }
                return i32::from(target) - i32::from(bare);
            }
        } else {
            if signed.elevated() {
                return signed.value;
            }
            if new_absolute.is_some() && !(signed.releasing && signed.source == sid) {
                return 0;
            }
        }
        // A new correction taking over alone (or during a previous release)
        // bridges the visible difference from the independent absolute lane.
        // This is a signed offset, never a reconstruction of a clipped base.
        let base = self.mix(key, now);
        let visible = self.composite(key, now, false, None).0;
        let bare = self.bare_absolute(key, now, base);
        if signed.releasing && signed.source == sid && relative::add(bare, signed.value) == visible
        {
            return signed.value;
        }
        let offset = i32::from(visible) - i32::from(bare);
        // A returning correction now acts before any input crossfade
        // and before a different sequence's surviving SUPER fade.
        if self.mixer.sequences[&sid].mode == Mode::Super
            || base.elevated()
            || signed.elevated()
            || self.programmed_change(key, now).is_some()
        {
            return offset;
        }
        let held = self.upper_release(key, now, base);
        let (start_base, held) = match held {
            // Both lanes of a pair retire at this GO. Use the same
            // pre-input base as the new absolute track.
            Some((h, _, _)) if h.source == sid => (self.pickup_ordinary_base(key, now, bare), None),
            Some((_, 0, _)) => return offset,
            _ => (base.value as u16, held),
        };
        let project = |x| {
            let end = self.overlay(key, now, base, x, false).0;
            held.map_or(end, |(h, t, d)| blend(h.value as u16, end, t, d))
        };
        let goal = visible.clamp(project(0), project(u16::MAX));
        let start = relative::add(start_base, offset);
        if project(start) == goal {
            return offset;
        }
        i32::from(pickup_level(start, goal, project)) - i32::from(start_base)
    }
    fn pickup_ordinary_base(&self, key: Key, now: u64, bare: u16) -> u16 {
        let project = |x| self.overlay(key, now, Candidate::home(x), x, false).0;
        pickup_level(bare, bare.clamp(project(0), project(u16::MAX)), project)
    }
    // Changing MODE while stopped leaves the previous SUPER envelope in
    // its original class. Pick up only its own absolute lane. Any ordinary
    // adjustment newly exposed by the change must be applied exactly once.
    fn retired_super_base(
        &self,
        key: Key,
        now: u64,
        base: Candidate,
        sid: u16,
    ) -> (u16, Option<(u16, u16)>) {
        let bare = self.bare_absolute(key, now, base);
        let signed = self.signed_mix(key, now);
        let correction = self.upper_adjust_release(key, now, signed);
        if signed.elevated() || correction.is_some_and(|(a, _, _)| a.source == sid) {
            return (self.pickup_ordinary_base(key, now, bare), None);
        }
        let visible = self.composite(key, now, false, None).0;
        let unadjusted = |x| self.overlay(key, now, Candidate::home(x), x, false).0;
        let project = |x| {
            // An ordinary correction precedes video. A fading SUPER
            // correction still acts on the overlaid, unadjusted base.
            let end = self
                .pre_super(key, now, Candidate::home(x), signed, false)
                .0;
            correction.map_or(end, |(a, t, d)| {
                blend(relative::add(unadjusted(x), a.value), end, t, d)
            })
        };
        let goal = visible.clamp(project(0), project(u16::MAX));
        let level = pickup_level(bare, goal, project);
        let reachable = project(level);
        // The limit is attributable to an independent ordinary correction
        // only if it would otherwise be reachable through the inputs.
        let bound = (correction.is_none()
            && signed.source != sid
            && signed.value != 0
            && visible.abs_diff(reachable) > 1
            && self.programmed_change(key, now).is_none()
            && (unadjusted(0)..=unadjusted(u16::MAX)).contains(&visible))
        .then_some((visible, reachable));
        (level, bound)
    }
    pub(super) fn go(&mut self, sid: u16, n: CueNumber, now: u64) -> Result<()> {
        self.start_cue(sid, n, now, Start::Timed)
    }
    pub(super) fn follow_cue(
        &mut self,
        sid: u16,
        n: CueNumber,
        now: u64,
        carry: u16,
    ) -> Result<()> {
        self.start_cue(sid, n, now, Start::Follow(carry))
    }
    fn start_cue(&mut self, sid: u16, n: CueNumber, now: u64, start: Start) -> Result<()> {
        let s = self.mixer.sequences.get(&sid).ok_or("séquence absente")?;
        let cue = s.cues.get(&n).ok_or("cue absente")?;
        // A replacement GO samples the outgoing clock in place, even when
        // it was held. Global clocks and live gains still use wall time.
        let previous_clock = s.live.as_ref().map(|p| &p.clock);
        let previous_local = previous_clock.map_or(0, |clock| clock.position(now));
        let carry = match start {
            Start::Follow(carry) => carry,
            Start::Timed | Start::Cut => 0,
        };
        let clock = hold::Clock::launch(previous_clock, now, carry);
        let order = self
            .mixer
            .serial
            .checked_add(1)
            .ok_or("compteur de lectures épuisé")?;
        let (values, targets) = s.launch_targets(n, &self.groups, self.layers.enabled);
        let mut tracks = Map::new();
        let mut limits = Map::new();
        for (key, target) in values {
            if let Start::Cut = start {
                // No delay or ramp can observe a starting sample. Keep the
                // target itself so presets, patterns and gains remain live.
                tracks.insert(
                    key,
                    Track {
                        from: 0,
                        target,
                        delay: 0,
                        fade: 0,
                        existing: false,
                        from_output: false,
                    },
                );
                continue;
            }
            let (fade, delay) = self.launch_timing(s, cue, key);
            let track = s.live.as_ref().and_then(|p| p.tracks.get(&key));
            // A delayed cut (fade == 0) still holds its post-fader start
            // until delay expires. Scaling it again would cause a dip.
            let from_output = track.is_some_and(|t| {
                t.from_output && previous_local < hold::ticks(t.delay.saturating_add(t.fade))
            });
            let previous = track.and_then(|t| {
                self.sample_track(
                    t,
                    previous_local,
                    now,
                    if from_output && key.1 == "DIM" {
                        self.sample_gain(sid, s, key, now)
                    } else {
                        65535
                    },
                )
            });
            let mut post = from_output;
            let mut existing = previous.is_some();
            let from = previous.unwrap_or_else(|| {
                let lower = self.vote(key, now, false);
                let mut base = self.mix_vote(key, now, lower);
                if base.releasing && base.survives_go(sid, s, key, false) {
                    base = lower;
                }
                let own_super = self
                    .upper_release(key, now, base)
                    .filter(|(held, _, _)| held.source == sid);
                if s.mode == Mode::Super {
                    existing = own_super.is_some() || (base.releasing && base.source == sid);
                    post = key.1 == "DIM";
                    return self.super_absolute_start(
                        key,
                        now,
                        base,
                        sid,
                        targets.contains_key(&key),
                        existing && delay > 0,
                    );
                }
                if let Some((held, _, _)) = own_super {
                    let (start, limit) = self.retired_super_base(key, now, base, sid);
                    if s.mode == Mode::Ltp && !s.soft && !targets.contains_key(&key) {
                        if let Some(pair) = limit {
                            limits.insert(key, pair);
                        }
                    }
                    base = Candidate {
                        value: i32::from(start),
                        releasing: true,
                        ..held
                    };
                }
                // The new GO retires its own STOP envelope below. Keep the
                // captured layer present throughout its new local delay.
                if base.releasing && base.source == sid {
                    existing = true;
                    post = key.1 == "DIM";
                    return self.pickup_release(s, key, now, false, base, lower) as u16;
                }
                // A previous DIM vote already includes its playback master.
                // Soft LTP still applies the new fader later, in the vote.
                // With no source, preserve interpolation from the raw home.
                post = key.1 == "DIM"
                    && (!s.soft || base.source != 0)
                    && (s.mode != Mode::Htp
                        || base.releasing
                        || s.priority.unwrap_or(100) > base.priority
                        || base.mode != Mode::Htp);
                if key.1 == "DIM" && !post && !s.soft {
                    0
                } else {
                    base.value as u16
                }
            });
            tracks.insert(
                key,
                Track {
                    from,
                    target,
                    delay,
                    fade,
                    existing,
                    from_output: post,
                },
            );
        }
        let changes = match start {
            Start::Timed | Start::Follow(_) => {
                self.launch_changes(sid, n, previous_local, now, &tracks, targets)
            }
            Start::Cut => targets
                .into_iter()
                .map(|(k, target)| (k, relative::Change::cut(target)))
                .collect(),
        };
        self.launched = tracks
            .keys()
            .chain(changes.keys())
            .next()
            .map(|k| (sid, self.patch[&k.0].universe));
        // Only the sequence's own FOLLOW belongs to the existing contact.
        // A successful manual, timecode or external start takes ownership.
        if !matches!(start, Start::Follow(_)) {
            self.desk.forget_temporary(sid);
        }
        self.triggered = cue.mapper_cue;
        self.mixer.serial = order;
        self.layers.reset(sid, now);
        self.mixer
            .releases
            .retain(Some(now), |_, source| source != sid);
        let sequence = self.mixer.sequences.get_mut(&sid).unwrap();
        sequence.transport_changed();
        sequence.live = Some(Playback {
            cue: n,
            origins: preset_refs::Origins::default(),
            inputs: sequence.inputs(&self.groups, self.layers.enabled),
            clock,
            transition: tracks
                .values()
                .map(|t| t.delay.saturating_add(t.fade))
                .chain(changes.values().map(|t| t.delay.saturating_add(t.fade)))
                .max()
                .unwrap_or(0),
            order,
            tracks,
            changes,
            limits,
        });
        Ok(())
    }
    pub(super) fn stop(&mut self, sid: u16, fade: u64, now: u64) -> Result<()> {
        let Some(s) = self.mixer.sequences.get(&sid) else {
            return if sid == 1 {
                Ok(())
            } else {
                Err("séquence absente".into())
            };
        };
        if fade == 0 {
            self.mixer.releases.retain(None, |_, source| source != sid)
        } else if let Some(p) = &s.live {
            for &k in p.tracks.keys() {
                let out = self.mix(k, now);
                // SUPER fades live above the ordinary vote. Compare the
                // actual GO order before assigning a fresh release order.
                if out.source == sid && self.upper_release(k, now, out).is_none() {
                    self.mixer.releases.hold(
                        k,
                        Candidate {
                            order: self.mixer.serial.saturating_add(1),
                            ..out
                        },
                        now,
                        fade,
                    );
                }
            }
        }
        self.release_changes(sid, fade, now, self.mixer.serial.saturating_add(1));
        let sequence = self.mixer.sequences.get_mut(&sid).unwrap();
        sequence.transport_changed();
        sequence.live = None;
        self.desk.forget_temporary(sid);
        Ok(())
    }
    pub(super) fn stop_all(&mut self) {
        self.cancel_moment();
        self.time_masters.fence(true);
        for s in self.mixer.sequences.values_mut() {
            s.transport_changed();
            s.live = None;
        }
        self.mixer.releases.clear();
        self.layers.clear();
        self.desk.release();
        self.remote.release();
    }
    pub(super) fn output_programmer(&self, k: Key) -> Option<&Value> {
        if self.program_muted {
            return None;
        }
        self.live_programmer().get(&k)
    }
    fn output_trim(&self, k: Key) -> Option<i32> {
        if self.program_muted {
            return None;
        }
        self.offsets.get(&k).copied()
    }
    // Pulse, external input and the live programmer are recomputed even
    // during release. A changing lower source must never be snapshotted.
    fn overlay(&self, k: Key, now: u64, base: Candidate, v: u16, trace: bool) -> (u16, String) {
        self.overlay_with(k, now, base, v, trace, |_, _| {})
    }
    fn overlay_with(
        &self,
        k: Key,
        now: u64,
        base: Candidate,
        mut v: u16,
        trace: bool,
        inspect: impl FnOnce(u16, u16),
    ) -> (u16, String) {
        let mut owner = if trace { base.owner() } else { String::new() };
        if base.elevated() {
            return (v, owner);
        }
        if let Some((slot, value)) = self.pulse(k, now) {
            v = value;
            if trace {
                owner = format!("EXEC:{slot}")
            }
        }
        if let Some(level) = self.video.get(&k).and_then(|route| route.mix(now, v)) {
            v = level;
            if trace {
                owner = "VIDEO".into()
            }
        }
        let before = v;
        if let Some((value, source)) = self.bus.mix(k, now, v, trace) {
            v = value;
            owner = source;
        }
        inspect(before, v);
        if let Some(&val) = self.output_programmer(k) {
            v = self.direct_level(k, val, now);
            if trace {
                owner = "PROGRAMMER".into()
            }
        }
        (v, owner)
    }
    // Read the uncorrected signal just below the programmer. Never capture
    // master, inhibitive faders, overrides or an elevated SUPER vote twice.
    pub(super) fn under_programmer(
        &self,
        key: Key,
        now: u64,
        relative: bool,
        has_delta: bool,
    ) -> i32 {
        debug_assert!(!self.live_programmer().contains_key(&key));
        // A SUPER mask may be removed mid-fade. Recover the ordinary
        // ballots underneath it, including each lane's own release.
        let want_delta = self.layers.enabled && !has_delta;
        if relative && !want_delta {
            return 0;
        }
        let mut absolute = priority::Vote::new(self.home(key));
        let mut change = priority::Vote::new(0);
        let (mut upper_base, mut upper_delta) = (false, false);
        for (&sid, seq) in &self.mixer.sequences {
            if seq.live.is_none() {
                continue;
            }
            if seq.mode == Mode::Super {
                if want_delta && !relative && !upper_base {
                    upper_base = self.candidate(sid, seq, key, now, false).is_some();
                    if !upper_base && !upper_delta {
                        upper_delta = self.candidate(sid, seq, key, now, true).is_some();
                    }
                }
                continue;
            }
            if let Some(c) = self.candidate(sid, seq, key, now, false) {
                absolute.push(c);
            }
            if want_delta {
                if let Some(c) = self.candidate(sid, seq, key, now, true) {
                    change.push(c);
                }
            }
        }
        let base = self.mix_vote(key, now, absolute.finish());
        let bare = base.value as u16;
        let overlay = |v| self.overlay(key, now, base, v, false).0;
        // A lone SUPER correction still applies over SET. Exclude the
        // ordinary correction it masks, keeping the base even when clipped.
        // A full SUPER mask leaves the ordinary underlay independent.
        if !want_delta || (upper_delta && !upper_base) {
            return i32::from(overlay(bare));
        }
        let delta = self.layers.mix_vote(key, now, change.finish());
        let level = overlay(relative::add(bare, delta.value));
        if relative {
            return i32::from(level) - i32::from(overlay(bare));
        }
        if upper_base || delta.value == 0 {
            return i32::from(level);
        }
        let Some((from, t, d)) = self.upper_adjust_release(key, now, delta) else {
            return i32::from(level);
        };
        let held = self.upper_release(key, now, base);
        // A paired release has a single corrected destination.
        if held.is_some_and(|(h, a, b)| (h.source, a, b) == (from.source, t, d)) {
            return i32::from(level);
        }
        // A retiring signed SUPER mixes the corrected start with the ordinary
        // destination. SET changes both endpoints. Solve once at pickup,
        // before trim and masters, accounting for any independent base fade.
        let hold = |v| held.map_or(v, |(h, a, b)| blend(h.value as u16, v, a, b));
        let cross = |a, b| blend(relative::add(hold(a), from.value), hold(b), t, d);
        let start = overlay(bare);
        let target = cross(start, level);
        i32::from(pickup_level(start, target, |v| cross(v, v)))
    }
    // The destination of a SUPER release, before applying either
    // SUPER envelope. An elevated signed vote is added separately.
    fn pre_super(
        &self,
        k: Key,
        now: u64,
        base: Candidate,
        signed: Candidate,
        trace: bool,
    ) -> (u16, String, Candidate, bool) {
        self.pre_super_with(k, now, base, signed, trace, |_, _| {})
    }
    fn pre_super_with(
        &self,
        k: Key,
        now: u64,
        base: Candidate,
        mut signed: Candidate,
        trace: bool,
        inspect: impl FnOnce(u16, u16),
    ) -> (u16, String, Candidate, bool) {
        let programmed = if base.elevated() || signed.elevated() {
            None
        } else {
            self.programmed_change(k, now)
        };
        if base.elevated() && !signed.elevated() {
            signed = Candidate::home(0);
        }
        let programmed_owner = programmed.is_some();
        let level = base.value as u16;
        let lower = if programmed.is_some() || signed.elevated() {
            level
        } else {
            relative::add(level, signed.value)
        };
        let (mut v, owner) = self.overlay_with(k, now, base, lower, trace, inspect);
        if let Some(delta) = programmed {
            v = relative::add(v, delta);
            signed.value = delta;
            signed.releasing = false;
        }
        (v, owner, signed, programmed_owner)
    }
    fn composite(
        &self,
        k: Key,
        now: u64,
        trace: bool,
        voted: Option<Candidate>,
    ) -> (u16, String, Candidate, String) {
        self.composite_with(k, now, trace, voted, None, |_, _| {})
    }
    // The normal render path instantiates both callbacks with the empty
    // closure. Only a requested observation retains the two sample values.
    pub(super) fn bus_levels(&self, k: Key, now: u64) -> Option<(u16, u16)> {
        let mut result = None;
        self.composite_with(k, now, false, None, None, |input, output| {
            result = Some((input, output))
        });
        result
    }
    fn composite_with(
        &self,
        k: Key,
        now: u64,
        trace: bool,
        voted: Option<Candidate>,
        moment: Option<(u16, u16)>,
        inspect: impl FnOnce(u16, u16),
    ) -> (u16, String, Candidate, String) {
        let mut base = match voted {
            Some(best) => self.mix_vote(k, now, best),
            None => self.mix(k, now),
        };
        let signed = self.signed_mix(k, now);
        let held = self.upper_release(k, now, base);
        let correction = self.upper_adjust_release(k, now, signed);
        let (mut v, mut owner, mut signed, mut programmed_owner) =
            self.pre_super_with(k, now, base, signed, trace, inspect);
        // A single-pass card participates in final output only. Capturing it
        // in the source of a GO or release would replay a frozen sample after
        // its deadline. Keep relative trims, SUPER and overrides above it.
        if let Some((slot, level)) = moment.filter(|_| !base.elevated()) {
            v = if programmed_owner {
                relative::add(level, signed.value)
            } else {
                level
            };
            if trace {
                owner = format!("EFFECT:{slot}");
            }
        }
        let lower_candidate = base;
        let mut paired = false;
        if let Some((from, dt, d)) = held {
            let mut value = from.value as u16;
            if let Some((adjust, start, length)) = correction {
                if from.source == adjust.source && (dt, d) == (start, length) {
                    value = relative::add(value, adjust.value);
                    // One crossfade between two corrected levels. The lower
                    // signed track stays live, but only at the destination.
                    if signed.elevated() {
                        v = relative::add(v, signed.value);
                    }
                    paired = true;
                }
            }
            v = blend(value, v, dt, d);
            if trace {
                owner = from.owner()
            }
            base = Candidate {
                value: i32::from(v),
                releasing: true,
                ..from
            };
        }
        if !paired && signed.elevated() {
            v = relative::add(v, signed.value)
        }
        if let Some((from, dt, d)) = correction {
            if !paired {
                let unadjusted = self.bare_absolute(k, now, lower_candidate);
                v = blend(relative::add(unadjusted, from.value), v, dt, d);
            }
            signed = Candidate {
                value: relative::lerp(from.value, signed.value, dt, d),
                releasing: true,
                ..from
            };
            programmed_owner = false;
        }
        let details = if trace {
            let control = if programmed_owner {
                "PROGRAMMER".into()
            } else if signed.source != 0 {
                signed.owner()
            } else {
                "NONE".into()
            };
            format!(
                "adjust={} adjust_owner={control} adjust_release={} trim={}",
                signed.value,
                signed.releasing,
                self.output_trim(k).unwrap_or(0)
            )
        } else {
            String::new()
        };
        (v, owner, base, details)
    }
    fn raw(
        &self,
        k: Key,
        now: u64,
        trace: bool,
        voted: Option<Candidate>,
    ) -> (u16, String, Candidate, String) {
        let (mut v, mut owner, base, details) =
            self.composite_with(k, now, trace, voted, self.moment_level(k, now), |_, _| {});
        if let Some(delta) = self.output_trim(k) {
            v = (i32::from(v) + delta).clamp(0, 65535) as u16;
            if trace {
                owner.insert_str(owner.find(' ').unwrap_or(owner.len()), "+REL");
            }
        }
        if !self.overrides.inactive() {
            if let Some((level, source)) = self.overrides.value(k, now) {
                if trace {
                    let detail = format!(
                        "adjust=0 adjust_owner=NONE adjust_release=false trim=0 underlying={v} underlying_owner={owner}"
                    );
                    return (level, source.into(), base, detail);
                }
                return (level, owner, base, details);
            }
        }
        (v, owner, base, details)
    }
    pub(super) fn capture_override(&self, k: Key, now: u64) -> u16 {
        self.raw(k, now, false, None).0
    }
    pub(super) fn output(&self, k: Key, now: u64, trace: bool) -> (u16, String) {
        self.output_voted(k, now, trace, None)
    }
    // Computed once on the immutable frame snapshot. An idle mix has no
    // source between its absolute playback vote and the master stage.
    // A bound input, expired pulse or dormant release still takes the
    // full path. A timed effect ceases to cost this fast path on its
    // first expired frame, even before another request comes in.
    pub(super) fn playbacks_only(&self, now: u64) -> bool {
        self.mixer.releases.is_empty()
            && !self.layers.has_playback()
            && !self.has_pulses()
            && self.video.is_empty()
            && !self.bus.has_routes()
            && (self.program_muted
                || (self.direct_changes().is_empty()
                    && !self.has_moment(now)
                    && self.live_programmer().is_empty()
                    && self.offsets.is_empty()))
            && self.overrides.inactive()
    }
    pub(super) fn finish_output(&self, k: Key, now: u64, mut v: u16) -> u16 {
        if k.1 == "DIM" {
            let mut current = k.0;
            while let Some(parent) = self.parent(current) {
                v = scale(v, self.raw((parent, "DIM"), now, false, None).0);
                current = parent;
            }
            v = scale(v, self.master_for(k));
        }
        self.correct(k, v)
    }
    pub(super) fn output_voted(
        &self,
        k: Key,
        now: u64,
        trace: bool,
        voted: Option<Candidate>,
    ) -> (u16, String) {
        let (level, mut owner, base, details) = self.raw(k, now, trace, voted);
        let mut v = self.finish_output(k, now, level);
        if trace && crate::profiles::additive(k.1) && self.virtual_dims.contains(&k.0) {
            v = scale(v, self.output((k.0, "DIM"), now, false).0);
            owner.insert_str(owner.find(' ').unwrap_or(owner.len()), "+VDIM");
        }
        if trace {
            owner = format!(
                "TRACE {} {} owner={} value={} base={} priority={} mode={} release={} {}",
                k.0,
                k.1,
                owner,
                v,
                base.value,
                base.priority,
                base.mode.label(),
                base.releasing,
                details
            )
        }
        (v, owner)
    }
}

impl Engine {
    /// Used only for undo/redo of adjacent revisions, never for loading another show.
    pub fn inherit_live(&mut self, old: &mut Self, now: u64) {
        self.inherit_moment(old, now);
        self.program_moves = program_fades::Moves::inherit(old, self, now);
        self.timeline.inherit_playback(&old.timeline, |sid| {
            self.mixer
                .sequences
                .get(&sid)
                .map_or(0, |s| s.next_identity)
        });
        self.speeds.inherit(&old.speeds, now);
        self.audition.inherit(&old.audition);
        self.time_masters = old.time_masters;
        self.inherit_change_clocks(old, now);
        self.time_inputs.inherit(&old.time_inputs);
        self.midi_time = old.midi_time;
        self.art_time = old.art_time;
        self.mixer.serial = old.mixer.serial;
        for (id, seq) in &mut self.mixer.sequences {
            let Some(prev) = old.mixer.sequences.get_mut(id) else {
                continue;
            };
            seq.ignore_exec_time = prev.ignore_exec_time;
            seq.fader_stamp = prev.fader_stamp;
            if prev.fader == seq.fader {
                seq.override_level = prev.override_level;
            }
            if let Some(play) = &mut prev.live {
                let Some(next_number) = seq.locate(&prev.cues[&play.cue], play.cue) else {
                    continue;
                };
                if !self.layers.removals.inherit(&old.layers.removals, play) {
                    continue;
                }
                if patch::accepts(&self.patch, &play.changes, |key, t| match t.target {
                    relative::Adjustment::Fixed(_) => true,
                    relative::Adjustment::Pattern(p, _, _) => {
                        self.patterns.get(&p).is_some_and(|v| v.relative())
                    }
                    relative::Adjustment::Preset(p, _) => {
                        self.layers.presets.get(&p).is_some_and(|v| v.0 == key.1)
                    }
                }) && patch::accepts(&self.patch, &play.tracks, |key, t| match t.target {
                    Value::Preset(p, _) => self.presets.get(&p).is_some_and(|v| v.0 == key.1),
                    Value::Pattern(p, _, _) => self.patterns.get(&p).is_some_and(|v| !v.relative()),
                    _ => true,
                }) {
                    seq.live = prev.live.take();
                    seq.live.as_mut().unwrap().cue = next_number;
                }
            }
        }
        self.layers
            .inherit(&mut old.layers, now, &self.patch, &self.mixer);
        self.mixer.releases = std::mem::take(&mut old.mixer.releases);
        self.mixer.releases.retain(Some(now), |k, source| {
            patch::has_attribute(&self.patch, k) && self.mixer.sequences.contains_key(&source)
        });
        let live = if self.blind {
            &self.other_programmer
        } else {
            &self.programmer
        };
        self.effect_start.inherit(
            &old.effect_start,
            now,
            self.audition.sync,
            |k, same_origin| {
                // Local step edits leave the time axis unchanged.
                // Only ignore it for a replay of the very same assignment.
                match (old.live_programmer().get(k), live.get(k)) {
                    (Some(Value::Effect(a)), Some(Value::Effect(b))) if same_origin => {
                        a.same_source(*b)
                    }
                    (Some(Value::Pattern(a, p, x)), Some(Value::Pattern(b, q, y)))
                        if same_origin =>
                    {
                        (a, p, x.master, x.bpm) == (b, q, y.master, y.bpm)
                    }
                    (before, after) => before == after,
                }
            },
        );
        // Compare only explicitly linked axes. Aiming the two parts of a
        // free path at different time origins would deform its trajectory.
        // Keep the old time when both axes were already in phase.
        for &(id, relative) in &self.paired_free {
            let origins = if relative {
                &mut self.layers.effect_start
            } else {
                &mut self.effect_start
            };
            origins.pair(id, self.audition.sync.unwrap_or(now));
        }
        self.desk.carry_page(&old.desk);
        self.remote.carry(&old.remote);
        self.bus.carry(&old.bus);
        for (k, route) in &mut self.video {
            if let Some(previous) = old.video.get(k) {
                if route.same_input(previous) {
                    route.sample = previous.sample
                }
            }
        }
        self.inherit_temporary(old, now);
    }
}

impl Engine {
    /// The canonical paired batch is also how the journal and replicas
    /// reconstruct the association. Individual CYCLE commands unpair it.
    pub(crate) fn remember_paired_clocks(&mut self, body: &str) {
        if self.blind || !body.starts_with("PATTERN ") {
            return;
        }
        let mut list = body.split(" ; ");
        let (Some(x), Some(y), Some(a), Some(b), None) = (
            list.next(),
            list.next(),
            list.next(),
            list.next(),
            list.next(),
        ) else {
            return;
        };
        let axis = |definition: &str, assignment: &str, axis: &str| -> Option<bool> {
            let mut fields = definition.split_ascii_whitespace();
            if fields.next()? != "PATTERN" {
                return None;
            }
            let id = fields.next()?.parse::<u16>().ok()?;
            let parts = assignment.split_ascii_whitespace().collect::<Vec<_>>();
            match parts.as_slice() {
                ["CYCLE", key, n, _, _, "FREE", rest @ ..]
                    if *key == axis && n.parse::<u16>().ok() == Some(id) =>
                {
                    match rest {
                        [] => Some(false),
                        ["REL"] => Some(true),
                        _ => None,
                    }
                }
                _ => None,
            }
        };
        let Some(relative) = axis(x, a, "PAN") else {
            return;
        };
        if axis(y, b, "TILT") == Some(relative) {
            self.paired_free
                .extend(self.selection.iter().map(|&id| (id, relative)));
        }
    }

    /// GO advances the serial even on a retrigger. Without GO, stopping
    /// any active playback decreases the count. Pair with the show revision
    /// to detect edits or replacements between pages of a live inspection.
    pub fn playback_marker(&self) -> (u64, usize) {
        (
            self.mixer.serial,
            self.mixer
                .sequences
                .values()
                .filter(|seq| seq.live.is_some())
                .count(),
        )
    }

    /// Physical DMX indices on this universe, in first-encounter order.
    /// A virtual DIM and explicit additive tracks can name the same bytes.
    pub fn playback_slots(&self, sid: u16, universe: u16) -> Vec<usize> {
        let Some(p) = self.mixer.sequences.get(&sid).and_then(|s| s.live.as_ref()) else {
            return vec![];
        };
        let mut slots = Vec::new();
        let mut seen = [0u64; 8];
        let mut visit = |index: usize| {
            // The patch validates every coarse and fine index in 0..512.
            let mask = 1u64 << (index % 64);
            let word = &mut seen[index / 64];
            if *word & mask == 0 {
                *word |= mask;
                slots.push(index);
            }
        };
        for &(id, attribute) in p
            .tracks
            .keys()
            .chain(p.changes.keys().filter(|k| !p.tracks.contains_key(k)))
        {
            let f = &self.patch[&id];
            if f.universe != universe {
                continue;
            }
            for c in f.profile.channels() {
                if c.name == attribute
                    || (attribute == "DIM"
                        && f.profile.virtual_dim()
                        && crate::profiles::additive(c.name))
                {
                    visit(f.start + c.coarse);
                    if let Some(fine) = c.fine {
                        visit(f.start + fine);
                    }
                }
            }
        }
        slots
    }
}
