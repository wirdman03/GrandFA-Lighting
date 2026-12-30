//! Bounded, revision-checked fixture sheet. No playback ownership changes,
//! replay, unbounded history scans or copies of the selected cue.
use super::*;
use crate::pattern::Master;
use relative::Adjustment;
use std::fmt::Write;
use tracking::{Source, Target, Target::*};

const DEPTH: usize = 64;
const MAX_ROWS: usize = 4096;
const MAX_MEMBERS: usize = 262144;
// Count every sequence, even stopped ones: vote() must visit them all.
// Bound both a single temporary sort and total work over the page.
const MAX_SEQUENCES: usize = 256;
const MAX_SOURCES: usize = 64;
const MAX_PROBES: usize = 8192;
const COLUMNS: usize = surface::ATTRS.len();

struct Request<'a> {
    revision: u64,
    universe: u16,
    start: usize,
    sequence: u16,
    cue: Option<CueNumber>,
    layer: &'a str,
    page: usize,
}

fn decimal(text: &str) -> Option<u64> {
    if text.len() > 20
        || (text != "0" && text.starts_with('0'))
        || !text.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    text.parse().ok()
}

fn request(line: &str) -> Option<Request<'_>> {
    let mut tokens = line.split(' ');
    if tokens.next()? != "SURFLAYER" {
        return None;
    }
    tokens.next()?; // The caller has already validated the tag.
    let revision = decimal(tokens.next()?)?;
    let mut number = |min, max| {
        let n = u16::try_from(decimal(tokens.next()?)?).ok()?;
        (min..=max).contains(&n).then_some(n)
    };
    let universe = number(1, 32768)?;
    let start = usize::from(number(0, u16::MAX)?);
    let sequence = number(1, u16::MAX)?;
    let cue = match tokens.next()? {
        "0" => None,
        s => Some(CueNumber::canonical(s).ok()?),
    };
    let layer = tokens.next()?;
    let is_cue = match layer {
        "CUEABS" | "CUEREL" | "FADE" | "DELAY" => true,
        "ABSOLUTE" | "RELATIVE" | "PFADE" | "PDELAY" | "GRIDPOS" | "PHASE" | "PHASEREL"
        | "SPEED" | "SPEEDREL" | "SPEEDINFO" | "SPEEDINFOREL" | "WIDTH" | "WIDTHINFO"
        | "WIDTHINFOREL" | "TRANSITION" | "TRANSITIONREL" | "ACCEL" | "DECEL" | "ACCELREL"
        | "DECELREL" | "LIVEABS" | "LIVEREL" | "DMX" => false,
        _ => return None,
    };
    let page = usize::try_from(decimal(tokens.next()?)?).ok()?;
    if tokens.next().is_some()
        || is_cue != cue.is_some()
        || page >= crate::profiles::ATTRIBUTES.len().div_ceil(COLUMNS)
    {
        return None;
    }
    Some(Request {
        revision,
        universe,
        start,
        sequence,
        cue,
        layer,
        page,
    })
}

struct Budget {
    rows: usize,
    members: usize,
    probes: usize,
}

impl Budget {
    fn new() -> Self {
        Self {
            rows: MAX_ROWS,
            members: MAX_MEMBERS,
            probes: MAX_PROBES,
        }
    }

    fn reserve(&mut self, engine: &Engine, lanes: usize, sources: usize) -> bool {
        let count = engine.mixer.sequences.len();
        if count > MAX_SEQUENCES || sources > MAX_SOURCES {
            return false;
        }
        let Some(remaining) = self.probes.checked_sub(1 + count * lanes + sources) else {
            return false;
        };
        self.probes = remaining;
        true
    }

    // output_voted() also reads the DIM of each parent. Account for those
    // votes and each input fan-in before the first sample is taken.
    fn output(&mut self, engine: &Engine, mut key: Key) -> bool {
        let lanes = 1 + usize::from(engine.layers.enabled);
        loop {
            if !self.reserve(engine, lanes, engine.bus.source_count(key)) {
                return false;
            }
            if key.1 != "DIM" {
                return true;
            }
            let Some(parent) = engine.parent(key.0) else {
                return true;
            };
            key.0 = parent;
        }
    }

    // Reverse the native tracking order for one key: latest explicit
    // assignment first, then a frozen proposal or the last matching row.
    fn assignment(
        &mut self,
        cue: &Cue,
        key: Key,
        layer: &str,
        groups: &Map<u16, Vec<u16>>,
    ) -> std::result::Result<Option<(Target, Source)>, ()> {
        let abs = layer != "CUEREL";
        let rel = layer != "CUEABS";
        if abs {
            if let Some(&value) = cue.values.get(&key) {
                return Ok(Some((Absolute(value), Source::Manual)));
            }
        }
        if rel {
            if let Some(&value) = cue.adjustments.get(&key) {
                return Ok(Some((Relative(value), Source::Manual)));
            }
        }
        if let Some(recipes::Cooked(stored)) = &cue.cooked {
            if abs {
                if let Some(&(p, d)) = stored.get(&(key, false)) {
                    return Ok(Some((Absolute(Value::Preset(p, d)), Source::Cooked)));
                }
            }
            if rel {
                if let Some(&(p, d)) = stored.get(&(key, true)) {
                    return Ok(Some((Relative(Adjustment::Preset(p, d)), Source::Cooked)));
                }
            }
        } else {
            for (&index, row) in cue.recipes.iter().rev() {
                self.rows = self.rows.checked_sub(1).ok_or(())?;
                if row.attr != key.1 || !(if row.relative { rel } else { abs }) {
                    continue;
                }
                let group = &groups[&row.group];
                self.members = self.members.checked_sub(group.len()).ok_or(())?;
                if group.contains(&key.0) {
                    let v = if row.relative {
                        Relative(Adjustment::Preset(row.preset, row.delta))
                    } else {
                        Absolute(Value::Preset(row.preset, row.delta))
                    };
                    return Ok(Some((v, Source::Row(index, row.group))));
                }
            }
        }
        Ok(None)
    }
}

impl Engine {
    fn write_target(&self, out: &mut String, target: Target, sample: Option<(Key, u64)>) {
        let value = match target {
            Absolute(Value::Level(n)) => {
                out.push('V');
                Some(i32::from(n))
            }
            Relative(Adjustment::Fixed(n)) => {
                out.push('V');
                Some(n)
            }
            Absolute(v @ Value::Preset(p, d)) => {
                write!(out, "P{p}/{d}").unwrap();
                Some(i32::from(self.resolve(v, 0, 0)))
            }
            Relative(v @ Adjustment::Preset(p, d)) => {
                write!(out, "P{p}/{d}").unwrap();
                Some(self.signed_value(v, 0, 0))
            }
            Absolute(v) => {
                if let Value::Pattern(n, ..) = v {
                    write!(out, "C{n}").unwrap()
                } else {
                    out.push('H')
                }
                sample.map(|(k, now)| i32::from(self.program_level(k, v, now, self.blind)))
            }
            Relative(v @ Adjustment::Pattern(n, ..)) => {
                write!(out, "C{n}").unwrap();
                sample.map(|(k, now)| self.program_delta(k, v, now, self.blind))
            }
        };
        if let Some(n) = value {
            write!(out, ":{n}").unwrap();
        } else {
            out.push_str(":-");
        }
    }

    fn cue_cell(
        &self,
        out: &mut String,
        key: Key,
        p: &Request<'_>,
        seq: &mixer::Sequence,
        budget: &mut Budget,
    ) {
        let number = p.cue.expect("explicit cue layer");
        let first = if seq.isolated { number } else { CueNumber::MIN };
        for (depth, (&origin, cue)) in seq.cues.range(first..=number).rev().enumerate() {
            if depth == DEPTH {
                out.push('?');
                return;
            }
            let (target, source) = match budget.assignment(cue, key, p.layer, &self.groups) {
                Ok(Some(hit)) => hit,
                Ok(None) => continue,
                Err(()) => {
                    out.push('?');
                    return;
                }
            };
            if matches!(p.layer, "FADE" | "DELAY") {
                // GO uses the destination cue's times even for a tracked value.
                let dest = &seq.cues[&number];
                let (fade, delay, kind) = dest.timing(key);
                let part = dest.parts_by_key.get(&key).copied().unwrap_or(0);
                let duration = if p.layer == "FADE" { fade } else { delay };
                write!(out, "{kind}:{part}:{duration}").unwrap();
            } else {
                let part = cue.parts_by_key.get(&key).copied().unwrap_or(0);
                write!(out, "{origin}:{part}:").unwrap();
                match source {
                    Source::Manual => out.push('M'),
                    Source::Cooked => out.push('K'),
                    Source::Row(index, group) => write!(out, "R{index}/{group}").unwrap(),
                }
                out.push(':');
                self.write_target(out, target, None);
            }
            return;
        }
        out.push('-');
    }

    fn programmer_cell(&self, out: &mut String, key: Key, layer: &str, now: u64) {
        // One individual time for both components. No cue fallback: an unset
        // component and a programmed zero must remain distinguishable.
        if matches!(layer, "PFADE" | "PDELAY") {
            let times = &self.program_times[usize::from(self.blind)];
            let value = times.get(&key).and_then(|entry| {
                if layer == "PFADE" {
                    entry.fade
                } else {
                    entry.delay
                }
            });
            if let Some(ms) = value {
                write!(out, "{}:T:{ms}", self.time_marker(&key)).unwrap();
            } else {
                out.push('-');
            }
            return;
        }
        let rel = layer == "RELATIVE" || layer.ends_with("REL");
        let (target, active) = if rel {
            (
                self.layers.programmer.get(&key).copied().map(Relative),
                self.layers.programmer.marker(&key),
            )
        } else {
            (
                self.programmer.get(&key).copied().map(Absolute),
                self.programmer.marker(&key),
            )
        };
        let Some(target) = target else {
            out.push('-');
            return;
        };
        if matches!(layer, "ACCEL" | "DECEL" | "ACCELREL" | "DECELREL") {
            let decel = layer.starts_with("DECEL");
            match target {
                Absolute(Value::Effect(wave)) => {
                    let [a, b] = wave.slopes(decel);
                    write!(out, "{active}:H:{a}/{b}").unwrap();
                }
                Absolute(Value::Pattern(n, _, clock))
                | Relative(Adjustment::Pattern(n, _, clock)) => {
                    write!(out, "{active}:C{n}:").unwrap();
                    clock
                        .slopes
                        .append_layer(out, self.patterns[&n].rhythm().steps, decel);
                }
                _ => out.push('-'),
            }
            return;
        }
        if matches!(layer, "ABSOLUTE" | "RELATIVE") {
            write!(out, "{active}:").unwrap();
            self.write_target(out, target, Some((key, now)));
            return;
        }
        let (phase, period, clock, rhythm, bpm) = match target {
            Absolute(Value::Effect(e)) => {
                let (phase, period, width, mode) = e.layer_parameters();
                write!(out, "{active}:H:").unwrap();
                if matches!(layer, "WIDTH" | "WIDTHINFO") {
                    if let Some((n, beats)) = e.split() {
                        write!(out, "W{n}/{beats}:{}", e.beats()).unwrap();
                    } else if layer == "WIDTHINFO" {
                        write!(out, "W{width}/1:{}", e.beats()).unwrap();
                    } else {
                        write!(out, "{width}").unwrap();
                    }
                    return;
                }
                if layer == "TRANSITION" {
                    if let Some([a, b]) = e.incoming() {
                        write!(out, "IN{a}/{b}").unwrap();
                    } else {
                        out.push_str(mode);
                    }
                    return;
                }
                (phase, period, Master::Free, e.rhythm(), e.bpm)
            }
            Absolute(Value::Pattern(n, phase, clock))
            | Relative(Adjustment::Pattern(n, phase, clock))
                if layer != "WIDTH" =>
            {
                let pattern = &self.patterns[&n];
                if layer.starts_with("WIDTHINFO") {
                    if clock.widths.empty() {
                        out.push('-');
                    } else {
                        write!(out, "{active}:C{n}:").unwrap();
                        clock.widths.append_layer(out, pattern, clock.bpm);
                    }
                    return;
                }
                write!(out, "{active}:C{n}:").unwrap();
                if layer.starts_with("TRANSITION") {
                    clock.transitions.append_layer(out, pattern);
                    return;
                }
                (
                    phase.angle,
                    pattern.rhythm().display_period(clock.bpm),
                    clock.master,
                    pattern.rhythm(),
                    clock.bpm,
                )
            }
            _ => {
                out.push('-');
                return;
            }
        };
        if layer.starts_with("PHASE") {
            write!(out, "{phase}").unwrap();
        } else {
            // Preserve the original SPEED wire format. The richer view carries the
            // exact local tempo, even when a rounded period would be misleading.
            let period = if layer.starts_with("SPEEDINFO") {
                // Numeric views reserve the decimal point for cue numbers.
                write!(out, "{}:{}:", rhythm.steps, bpm.hundredths()).unwrap();
                if let Some(beats) = bpm.measure() {
                    write!(out, "M{beats}:").unwrap();
                }
                u64::from(rhythm.period_ms)
            } else {
                period
            };
            match clock {
                Master::Free => write!(out, "{period}:100:FREE").unwrap(),
                Master::Shared(n) => {
                    write!(out, "{period}:{}:{clock}", self.speeds.rate(usize::from(n))).unwrap()
                }
                Master::Timecode => write!(out, "{period}:-:TC").unwrap(),
            }
        }
    }

    // Keep the two votes separate. A SUPER STOP acts above the ordinary
    // release, so read its envelope against the *current* lower lane. No
    // programmer, input, override, trim or final calibration enters this view.
    fn live_cell(&self, out: &mut String, key: Key, now: u64, relative: bool, budget: &mut Budget) {
        if relative && !self.layers.enabled {
            out.push('-');
            return;
        }
        if !budget.reserve(self, 1 + usize::from(relative), 0) {
            out.push('?');
            return;
        }
        let base = self.mix(key, now);
        let (mut winner, upper) = if relative {
            let mut signed = self.signed_mix(key, now);
            let correction = self.upper_adjust_release(key, now, signed);
            // Same masking rule as pre_super_with(), before the programmer.
            if base.elevated() && !signed.elevated() {
                signed = priority::Candidate::home(0);
            }
            (signed, correction)
        } else {
            (base, self.upper_release(key, now, base))
        };
        if let Some((from, elapsed, fade)) = upper {
            winner = priority::Candidate {
                value: relative::lerp(from.value, winner.value, elapsed, fade),
                releasing: true,
                ..from
            };
        }
        if winner.source == 0 {
            out.push('-');
        } else {
            write!(
                out,
                "{}:{}:{}:{}:{}:{}",
                winner.source,
                CueField(winner.cue),
                winner.mode.label(),
                winner.priority,
                u8::from(winner.releasing),
                winner.value
            )
            .unwrap();
        }
    }

    // A fixture read is all-or-nothing, unlike separate SURFLAYER cells.
    // Account for the virtual DIM used by render_fixture and the explicit
    // virtual level for the report. Neither occupies a physical channel.
    pub(super) fn fixture_read_fits(&self, fid: u16) -> bool {
        let fixture = &self.patch[&fid];
        let mut budget = Budget::new();
        (!fixture.profile.virtual_dim() || (0..2).all(|_| budget.output(self, (fid, "DIM"))))
            && fixture
                .profile
                .channels()
                .iter()
                .all(|c| budget.output(self, (fid, c.name)))
    }

    fn dmx_cell(
        &self,
        out: &mut String,
        key: Key,
        now: u64,
        virtual_dim: Option<u16>,
        budget: &mut Budget,
    ) {
        let fixture = &self.patch[&key.0];
        let Some(&channel) = fixture.profile.channels().iter().find(|c| c.name == key.1) else {
            // A virtual DIM has no physical slot.
            out.push('-');
            return;
        };
        if (fixture.profile.virtual_dim()
            && crate::profiles::additive(key.1)
            && virtual_dim.is_none())
            || !budget.output(self, key)
        {
            out.push('?');
            return;
        }
        let (hi, fine) = self.channel_bytes(key.0, channel, now, virtual_dim, None);
        write!(out, "{}:{hi}", fixture.start + channel.coarse + 1).unwrap();
        if let Some((offset, lo)) = fine {
            write!(out, ":{}:{lo}", fixture.start + offset + 1).unwrap();
        }
    }

    pub fn surface_layer(&self, line: &str, revision: u64, now: u64) -> Result<String> {
        let (line, extended) = crate::cue_number::read_version(line);
        if line.len() > 96 {
            return Err("SURFLAYER #0 requête trop longue".into());
        }
        let tag = line
            .split(' ')
            .nth(1)
            .and_then(decimal)
            .filter(|&n| n > 0)
            .ok_or("SURFLAYER #0 numéro de requête invalide")?;
        let signed = line.strip_suffix(" SIGNED");
        let p = request(signed.unwrap_or(line))
            .filter(|p| signed.is_none() || p.layer == "GRIDPOS")
            .ok_or_else(|| format!("SURFLAYER #{tag} page invalide"))?;
        if p.revision != revision {
            return Err(format!("SURFLAYER #{tag} révision périmée, relire SURFACE"));
        }
        let seq = if let Some(number) = p.cue {
            Some(
                self.mixer
                    .sequences
                    .get(&p.sequence)
                    .filter(|s| s.cues.contains_key(&number))
                    .ok_or_else(|| format!("SURFLAYER #{tag} cue absente"))?,
            )
        } else {
            None
        };
        let attrs: Vec<_> = surface::ATTRS
            .into_iter()
            .chain(
                crate::profiles::ATTRIBUTES
                    .iter()
                    .copied()
                    .filter(|a| !surface::ATTRS.contains(a)),
            )
            .skip(p.page * COLUMNS)
            .take(COLUMNS)
            .collect();
        let addresses = self.addresses.range((p.universe, 0)..=(p.universe, 511));
        let total = addresses.clone().count();
        let mut budget = Budget::new();
        let mut out = String::with_capacity(4096);
        write!(out,"SURFLAYER #{tag} revision={revision} universe={} start={} total={total} sequence={} cue={} layer={} page={} blind={} attrs={}",
            p.universe,p.start,p.sequence,CueField(p.cue),p.layer,p.page,u8::from(self.blind),attrs.join(",")).unwrap();
        for (&(_, address), &id) in addresses.skip(p.start).take(surface::FIXTURES) {
            write!(out, " F@{id}@{}@", address + 1).unwrap();
            if p.layer == "GRIDPOS" {
                if let Some([x, y, z]) = self.grid.layer_position(&self.selection, id) {
                    if signed.is_none() && x.min(y).min(z) < 0 {
                        return Err(format!(
                            "SURFLAYER #{tag} coordonnées négatives, relire avec SIGNED"
                        ));
                    }
                    write!(out, "{x}:{y}:{z}@-").unwrap();
                } else {
                    out.push_str("-@-");
                }
                continue;
            }
            out.push_str("-@");
            let fixture = &self.patch[&id];
            let virtual_dim = (p.layer == "DMX"
                && fixture.profile.virtual_dim()
                && attrs
                    .iter()
                    .any(|a| crate::profiles::additive(a) && fixture.profile.width(a).is_some())
                && budget.output(self, (id, "DIM")))
            .then(|| self.output((id, "DIM"), now, false).0);
            for (i, &attr) in attrs.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                let key = (id, attr);
                if fixture.profile.width(attr).is_none() {
                    out.push('-');
                } else if let Some(seq) = seq {
                    self.cue_cell(&mut out, key, &p, seq, &mut budget);
                } else {
                    match p.layer {
                        "LIVEABS" | "LIVEREL" => {
                            self.live_cell(&mut out, key, now, p.layer == "LIVEREL", &mut budget)
                        }
                        "DMX" => self.dmx_cell(&mut out, key, now, virtual_dim, &mut budget),
                        _ => self.programmer_cell(&mut out, key, p.layer, now),
                    }
                }
            }
        }
        if out.len() + 3 >= 8192 {
            return Err(format!("SURFLAYER #{tag} réponse trop longue"));
        }
        crate::cue_number::numeric_view(extended, out, "SURFLAYER", tag)
    }
}
