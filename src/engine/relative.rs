//! Signed cue layer. Absolute ownership is independent from the most recent
//! relative owner at the highest priority. A written zero masks a tracked change.
use super::*;
use priority::Candidate;
use std::fmt::Write;

#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) enum Adjustment {
    Fixed(i32),
    Preset(u16, i32),
    Pattern(u16, motion::Phase, crate::pattern::Clock),
}
pub(super) type Changes = Map<Key, Adjustment>;
#[derive(Default)]
pub(super) struct Layers {
    pub programmer: programmer::Layer<Adjustment>,
    pub other: programmer::Layer<Adjustment>,
    // Only the direct programmer owns a FREE origin. It is independent of
    // the absolute layer, even when both apply to the same attribute.
    pub effect_start: program_clock::Origins,
    pub removals: preset_refs::Removals,
    pub presets: Map<u16, (&'static str, i32)>,
    // Empty in old shows. Avoid a second sequence lookup per channel there.
    pub enabled: bool,
    releases: releases::Releases,
}
pub(super) struct Change {
    from: i32,
    pub target: Adjustment,
    pub delay: u64,
    pub fade: u64,
    existing: bool,
    from_output: bool,
}
impl Change {
    pub(super) fn cut(target: Adjustment) -> Self {
        Self {
            from: 0,
            target,
            delay: 0,
            fade: 0,
            existing: false,
            from_output: false,
        }
    }
}
impl Layers {
    pub(super) fn releasing(&self, now: u64) -> bool {
        self.releases.pending(now)
    }
    pub(super) fn has_playback(&self) -> bool {
        self.enabled || !self.releases.is_empty()
    }
    pub(super) fn mix_vote(&self, key: Key, now: u64, lower: Candidate) -> Candidate {
        self.releases.mix(key, now, lower)
    }
    pub fn reset(&mut self, sid: u16, now: u64) {
        self.releases.retain(Some(now), |_, source| source != sid);
    }
    pub fn clear(&mut self) {
        self.releases.clear()
    }
    pub fn inherit(&mut self, old: &mut Self, now: u64, patch: &Map<u16, Fixture>, mixer: &Mixer) {
        self.releases = std::mem::take(&mut old.releases);
        self.releases.retain(Some(now), |k, source| {
            patch::has_attribute(patch, k) && mixer.sequences.contains_key(&source)
        });
        self.enabled |= !self.releases.is_empty()
            || mixer
                .sequences
                .values()
                .any(|s| s.live.as_ref().is_some_and(|p| !p.changes.is_empty()));
    }
    fn preset_value(&self, id: u16, delta: i32) -> i32 {
        (self.presets[&id].1 + delta).clamp(-65535, 65535)
    }

    pub fn put(&mut self, key: Key, value: Adjustment, direct_at: Option<u64>) {
        self.enabled = true;
        self.programmer.insert(key, value);
        if let Some(now) = direct_at {
            if matches!(
                value,
                Adjustment::Pattern(_, _, clock) if clock.master == crate::pattern::Master::Free
            ) {
                self.effect_start.insert(key, now);
            } else {
                self.effect_start.remove(&key);
            }
        }
    }
}
impl mixer::Sequence {
    pub(super) fn tracked_changes(&self, n: CueNumber, groups: &Map<u16, Vec<u16>>) -> Changes {
        self.tracked_layer(n, groups)
    }
}
// Durations are u32. Round half codes away from zero, including negative ramps.
pub(super) fn lerp(a: i32, b: i32, t: u64, d: u64) -> i32 {
    if t >= d {
        return b;
    }
    let n = i64::from(a) * (d - t) as i64 + i64::from(b) * t as i64;
    ((n + n.signum() * (d / 2) as i64) / d as i64) as i32
}
fn scale(v: i32, gain: u16) -> i32 {
    i32::from(mixer::scale(v.unsigned_abs() as u16, gain)) * v.signum()
}
pub(super) fn add(base: u16, delta: i32) -> u16 {
    (i32::from(base) + delta).clamp(0, 65535) as u16
}
impl Engine {
    pub(super) fn signed_value(&self, a: Adjustment, elapsed: u64, now: u64) -> i32 {
        self.signed_ticks(a, hold::ticks(elapsed), now)
    }

    pub(super) fn signed_ticks(&self, a: Adjustment, local_ticks: u128, now: u64) -> i32 {
        match a {
            Adjustment::Fixed(n) => n,
            Adjustment::Preset(p, d) => self.layers.preset_value(p, d),
            Adjustment::Pattern(id, phase, clock) => {
                self.pattern_level(id, phase.angle, clock, local_ticks, now, None)
            }
        }
    }

    pub(super) fn change_sample(
        &self,
        t: &Change,
        local: u128,
        now: u64,
        gain: u16,
    ) -> Option<i32> {
        let delay = hold::ticks(t.delay);
        if local < delay {
            return t.existing.then_some(if t.from_output {
                t.from
            } else {
                scale(t.from, gain)
            });
        }
        let elapsed = local - delay;
        let target = self.signed_ticks(t.target, elapsed, now);
        let (dt, fade) = hold::ramp(elapsed, t.fade);
        Some(if t.from_output {
            lerp(t.from, scale(target, gain), dt, fade)
        } else {
            scale(lerp(t.from, target, dt, fade), gain)
        })
    }
    pub(super) fn signed_mix(&self, k: Key, now: u64) -> Candidate {
        if !self.layers.enabled {
            return Candidate::home(0);
        }
        self.signed_levels(k, now).1
    }
    fn signed_levels(&self, k: Key, now: u64) -> (Candidate, Candidate) {
        let lower = self.vote(k, now, true);
        (lower, self.layers.mix_vote(k, now, lower))
    }
    pub(super) fn upper_adjust_release(
        &self,
        k: Key,
        now: u64,
        best: Candidate,
    ) -> Option<(Candidate, u64, u64)> {
        self.layers.releases.upper(k, now, best)
    }
    pub(super) fn launch_changes(
        &self,
        sid: u16,
        n: CueNumber,
        previous_local: u128,
        now: u64,
        tracks: &Map<Key, mixer::Track>,
        targets: Changes,
    ) -> Map<Key, Change> {
        let seq = &self.mixer.sequences[&sid];
        let cue = &seq.cues[&n];
        targets
            .into_iter()
            .map(|(k, target)| {
                let track = seq.live.as_ref().and_then(|p| p.changes.get(&k));
                let mut from_output = track.is_some_and(|t| {
                    t.from_output && previous_local < hold::ticks(t.delay.saturating_add(t.fade))
                });
                let prev = track.and_then(|t| {
                    self.change_sample(
                        t,
                        previous_local,
                        now,
                        if from_output && k.1 == "DIM" {
                            self.sample_gain(sid, seq, k, now)
                        } else {
                            65535
                        },
                    )
                });
                let mut existing = prev.is_some();
                let from = prev.unwrap_or_else(|| {
                    let (lower, mut sampled) = self.signed_levels(k, now);
                    if sampled.releasing && sampled.survives_go(sid, seq, k, true) {
                        sampled = lower;
                    }
                    let own_super = self
                        .upper_adjust_release(k, now, sampled)
                        .filter(|(held, _, _)| held.source == sid);
                    if seq.mode == priority::Mode::Super {
                        existing =
                            own_super.is_some() || (sampled.releasing && sampled.source == sid);
                        from_output = k.1 == "DIM";
                        // Even a held release was picked up from the visible
                        // mix if the previous playback had already stopped.
                        let new_absolute =
                            tracks.get(&k).filter(|t| seq.live.is_none() || !t.existing);
                        self.super_change_start(k, now, sampled, new_absolute, sid)
                    } else if let Some((mut held, _, _)) = own_super {
                        // Same release, new class. Preserve the visible
                        // signed offset before applying the new fader.
                        existing = true;
                        from_output = k.1 == "DIM";
                        held.value = self.super_change_start(k, now, sampled, None, sid);
                        self.pickup_release(seq, k, now, true, held, lower)
                    } else if sampled.releasing && sampled.source == sid {
                        existing = true;
                        from_output = k.1 == "DIM";
                        self.pickup_release(seq, k, now, true, sampled, lower)
                    } else {
                        // The signed vote also carries its previous master,
                        // independently of the owner of the absolute layer.
                        from_output = sampled.source != 0 && k.1 == "DIM";
                        sampled.value
                    }
                });
                let (fade, delay) = self.launch_timing(seq, cue, k);
                (
                    k,
                    Change {
                        from,
                        target,
                        delay,
                        fade,
                        existing,
                        from_output,
                    },
                )
            })
            .collect()
    }
    pub(super) fn release_changes(&mut self, sid: u16, fade: u64, now: u64, order: u64) {
        if fade == 0 {
            self.layers.reset(sid, now);
            return;
        }
        if let Some(p) = &self.mixer.sequences[&sid].live {
            for &k in p.changes.keys() {
                let mut held = self.signed_mix(k, now);
                // The signed lane can have a different SUPER owner. A
                // masked STOP cannot replace its running envelope.
                if held.source == sid && self.upper_adjust_release(k, now, held).is_none() {
                    held.order = order;
                    self.layers.releases.hold(k, held, now, fade);
                }
            }
        }
    }
    pub(super) fn direct_changes(&self) -> &Changes {
        if self.blind {
            &self.layers.other
        } else {
            &self.layers.programmer
        }
    }

    pub(super) fn inherit_change_clocks(&mut self, old: &Self, now: u64) {
        let previous = old.direct_changes();
        let direct = if self.blind {
            &self.layers.other
        } else {
            &self.layers.programmer
        };
        self.layers.effect_start.inherit(
            &old.layers.effect_start,
            now,
            self.audition.sync,
            |k, same_origin| {
                // Keep the relative FREE offset on a transition-only undo.
                match (previous.get(k), direct.get(k)) {
                    (Some(Adjustment::Pattern(a, p, x)), Some(Adjustment::Pattern(b, q, y)))
                        if same_origin =>
                    {
                        (a, p, x.master, x.bpm) == (b, q, y.master, y.bpm)
                    }
                    (before, after) => before == after,
                }
            },
        );
    }

    pub(super) fn programmed_change(&self, k: Key, now: u64) -> Option<i32> {
        if self.program_muted {
            return None;
        }
        let &value = self.direct_changes().get(&k)?;
        Some(self.direct_delta(k, value, now))
    }
    /// A single programmer edit for a connected group of physical channels.
    /// Check every attribute against every fixture before the first write.
    /// Only absolute values are journalled. No external catalog is needed on replay.
    pub(super) fn set_linked(&mut self, fields: &[&str], now: u64) -> Result<()> {
        let count = fields.len() / 2;
        if fields.len() % 2 != 0 || !(3..=crate::profiles::ATTRIBUTES.len()).contains(&count) {
            return Err("au moins trois couples attribut et niveau attendus".into());
        }
        // Bound a gesture to the same number of writes as 4096 pairs.
        if self.selection.len() > 8192 / count {
            return Err("plus de 8192 valeurs liées dans une édition".into());
        }
        let mut levels = Vec::with_capacity(count);
        for pair in fields.chunks_exact(2) {
            let key = super::attr(pair[0])?;
            let value = super::number(pair[1])?;
            if levels.iter().any(|&(a, _)| a == key) {
                return Err("attribut répété dans les valeurs liées".into());
            }
            self.check_selection(key)?;
            levels.push((key, value));
        }
        for index in 0..self.selection.len() {
            let id = self.selection[index];
            for &(key, value) in &levels {
                self.write_absolute((id, key), super::Value::Level(value), now);
            }
        }
        Ok(())
    }

    /// Revision has already been checked by the command worker. Protect a blind
    /// operator from changing a global reference. Raw PRESET stays compatible
    /// with version 1 files in which presets are global in both workspaces.
    pub fn program_edit(&mut self, command: &str, now: u64) -> Result<String> {
        let mut tokens = command.split_whitespace();
        match tokens.next() {
            Some("PROGMUTE") => {
                if self.blind {
                    return Err("quitter la mémoire séparée avant de masquer le programmeur".into());
                }
                self.program_muted = match command {
                    "PROGMUTE ON" => {
                        self.cancel_moment();
                        true
                    }
                    "PROGMUTE OFF" => false,
                    _ => return Err("PROGMUTE ON ou OFF attendu".into()),
                };
                return Ok(command.into());
            }
            Some("DIRECT") => return self.wheel(command, now),
            Some("PTIME") => return self.edit_timing(command),
            Some("PPHASE") => return self.edit_phase(command),
            Some("PSTEP") => return self.edit_steps(command),
            Some("PCSTEP") => return self.edit_cycle_steps(command),
            Some("PSPEED" | "PSMASTER" | "PMEASURE") => return self.edit_speed(command, now),
            Some("PRESETKEY") => return self.preset_key(command, now),
            Some("ALIGN") => return self.apply(command, now),
            Some("PRESET") if self.blind => {
                let p = id(tokens.next().ok_or("numéro de preset absent")?)?;
                if self.preset_occupied(p) {
                    return Err("preset global, remplacement réservé au direct".into());
                }
            }
            Some(
                "SET" | "SETPAIR" | "SETLINKED" | "SETCELLS" | "LINKVALUE" | "RESET" | "ADJUST"
                | "REL" | "PRESET" | "USE" | "CLEAR" | "BLIND",
            ) => (),
            _ => return Err("édition du programmeur attendue".into()),
        }
        self.apply(command, now)
    }
    /// USE and palette recall share the exact same write path. The caller
    /// validates the full selection and all dependencies before writing.
    pub(super) fn program_preset(
        &mut self,
        id: u16,
        preset: preset_refs::Preset,
        delta: i32,
        copy: bool,
        now: u64,
    ) {
        if preset.relative {
            let value = if copy {
                Adjustment::Fixed(self.layers.preset_value(id, delta))
            } else {
                Adjustment::Preset(id, delta)
            };
            for index in 0..self.selection.len() {
                self.write_relative((self.selection[index], preset.attr), value, now, now);
            }
        } else {
            let value = if copy {
                Value::Level(add(preset.value as u16, delta))
            } else {
                Value::Preset(id, delta)
            };
            for index in 0..self.selection.len() {
                self.write_absolute((self.selection[index], preset.attr), value, now);
            }
        }
    }

    pub(super) fn adjust_command(&mut self, words: &[&str], now: u64) -> Result<String> {
        match words {
            ["ADJUST", a, "OFF"] | ["RESET", a] => {
                let a = attr(a)?;
                self.check_selection(a)?;
                for index in 0..self.selection.len() {
                    let i = self.selection[index];
                    if words[0] == "RESET" {
                        self.programmer.remove(&(i, a));
                        if !self.blind {
                            self.effect_start.remove(&(i, a));
                        }
                    } else {
                        self.layers.programmer.remove(&(i, a));
                        if !self.blind {
                            self.layers.effect_start.remove(&(i, a));
                        }
                    }
                    if !self.blind {
                        self.program_moves.clear_key((i, a), words[0] == "ADJUST");
                    }
                    self.clear_unused_timing((i, a));
                }
            }
            ["ADJUST", a, start] | ["ADJUST", a, start, "THRU", _] => {
                let a = attr(a)?;
                self.check_selection(a)?;
                let start = offset(start)?;
                let end = if words.len() == 5 {
                    offset(words[4])?
                } else {
                    start
                };
                let (ranks, span) = self.grid.ranks(&self.selection);
                for (i, j) in ranks {
                    self.write_relative(
                        (i, a),
                        Adjustment::Fixed(lerp(start, end, j, span)),
                        now,
                        now,
                    );
                }
            }
            ["PRESET", p, "REL", a, v] => {
                let (p, a, n) = (id(p)?, attr(a)?, offset(v)?);
                self.require_static_slot(p)?;
                if self.presets.contains_key(&p)
                    || self.layers.presets.get(&p).is_some_and(|v| v.0 != a)
                {
                    return Err("type et attribut du preset immuables".into());
                }
                self.layers.presets.insert(p, (a, n));
            }
            ["USE", p, rest @ ..] => {
                let (copy, d) = match rest {
                    [] => (false, 0),
                    ["COPY"] => (true, 0),
                    ["OFFSET", n] => (false, offset(n)?),
                    ["COPY", "OFFSET", n] => (true, offset(n)?),
                    _ => return Err("USE numéro [COPY] [OFFSET décalage]".into()),
                };
                let p = id(p)?;
                let definition = self.preset_info(p)?;
                self.check_selection(definition.attr)?;
                self.program_preset(p, definition, d, copy, now);
            }
            ["PROGRAMMER", "ACTIVE"] => return Ok(self.program_activity()),
            ["PROGRAMMER", "CAPTURE"] | ["PROGRAMMER", "CAPTURE", _, _] => {
                let (start, tag) = page_fields(&words[2..])?;
                return Ok(rows(
                    "PROGRAMMER CAPTURE",
                    &tag,
                    start,
                    &self.programmer.capturable(),
                    &self.layers.programmer.capturable(),
                    None,
                    &format!(" blind={}", u8::from(self.blind)),
                ));
            }
            ["PRESETS" | "PROGRAMMER"]
            | ["PRESETS" | "PROGRAMMER", _, _]
            | ["DETAILS", _]
            | ["DETAILS", _, _, _] => {
                let detail = words[0] == "DETAILS";
                let (start, tag) = page_fields(&words[1 + usize::from(detail)..])?;
                if words[0] == "PRESETS" {
                    let mut presets: Map<_, _> = self
                        .presets
                        .iter()
                        .map(|(&p, &(a, v))| (p, ("ABS", a, i32::from(v))))
                        .collect();
                    presets.extend(
                        self.layers
                            .presets
                            .iter()
                            .map(|(&p, &(a, v))| (p, ("REL", a, v))),
                    );
                    let mut out = format!("PRESETS{tag} start={start} total={}", presets.len());
                    for (p, (kind, a, v)) in presets.into_iter().skip(start).take(128) {
                        write!(out, " {p}@{kind}@{a}@{v}").unwrap();
                    }
                    return Ok(out);
                }
                if detail {
                    let (sid, n) = address(words[1])?;
                    let s = self
                        .mixer
                        .sequences
                        .get(&sid)
                        .filter(|s| s.cues.contains_key(&n))
                        .ok_or_else(|| format!("DETAILS{tag} cue absente"))?;
                    return Ok(rows(
                        "DETAILS",
                        &tag,
                        start,
                        &s.tracked(n, &self.groups),
                        &s.tracked_changes(n, &self.groups),
                        None,
                        &format!(" cue={sid}:{n}"),
                    ));
                }
                let ids = if self.selection.is_empty() {
                    "-".to_string()
                } else {
                    self.selection
                        .iter()
                        .take(12)
                        .map(u16::to_string)
                        .collect::<Vec<_>>()
                        .join(",")
                };
                return Ok(rows(
                    "PROGRAMMER",
                    &tag,
                    start,
                    &self.programmer,
                    &self.layers.programmer,
                    (!self.blind).then_some(&self.offsets),
                    &format!(
                        " blind={} selection={} ids={ids}",
                        u8::from(self.blind),
                        self.selection.len()
                    ),
                ));
            }
            _ => return Err("commande du programmeur invalide".into()),
        }
        Ok(words.join(" "))
    }
}
fn page_fields(fields: &[&str]) -> Result<(usize, String)> {
    match fields {
        [] => Ok((0, String::new())),
        [start, tag] => Ok((
            start.parse::<usize>().map_err(|_| "début invalide")?,
            format!(" #{}", tag.parse::<u32>().map_err(|_| "requête invalide")?),
        )),
        _ => Err("début et requête attendus".into()),
    }
}

fn rows(
    kind: &str,
    tag: &str,
    start: usize,
    values: &Look,
    changes: &Changes,
    trim: Option<&Map<Key, i32>>,
    extra: &str,
) -> String {
    let mut keys: BTreeSet<_> = values.keys().chain(changes.keys()).copied().collect();
    if let Some(d) = trim {
        keys.extend(d.keys().copied());
    }
    let mut out = format!("{kind}{tag} start={start} total={}{extra}", keys.len());
    for k in keys.into_iter().skip(start).take(128) {
        let v = match values.get(&k) {
            Some(Value::Level(n)) => n.to_string(),
            Some(Value::Preset(p, d)) => format!("P{p}:{d}"),
            Some(Value::Effect(_)) => "PHASER".into(),
            Some(Value::Pattern(p, _, _)) => format!("CYCLE{p}"),
            None => "-".into(),
        };
        let d = match changes.get(&k) {
            Some(Adjustment::Fixed(n)) => n.to_string(),
            Some(Adjustment::Preset(p, v)) => format!("P{p}:{v}"),
            Some(Adjustment::Pattern(p, phase, clock)) => {
                format!("CYCLE{p}:{}:{clock}", phase.angle)
            }
            None => "-".into(),
        };
        let t = trim
            .and_then(|t| t.get(&k))
            .map_or("-".to_string(), i32::to_string);
        write!(out, " {}@{}@{v}@{d}@{t}", k.0, k.1).unwrap();
    }
    out
}
