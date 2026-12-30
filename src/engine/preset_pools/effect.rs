//! A stored effect is an instrument-independent recipe, not a list of FIDs
//! or a reference into the Python catalog. On a detached editor candidate,
//! materialize only the motifs needed by this selection. Playback and STORE
//! then see ordinary absolute or relative native cycles.
mod moment;
use super::{change::PoolTargets, *};
use crate::pattern::{Clock, Pattern};
pub use moment::Moment;
use std::sync::Arc;

pub(super) const MAX_CARDS: usize = 1024;
const MAX_WRITES: usize = 65535;
// Even if every M needs five digits the recall record fits in 4096 bytes.
const MAX_MOTIFS: usize = 512;
const EXTRA: [&str; 4] = ["W", "A", "LIME", "UV"];
type Attributes = &'static [&'static str];
const AXES: [(&str, Attributes); 8] = [
    ("DIM", &["DIM"]),
    ("RDIM", &["DIM"]),
    ("PAN", &["PAN"]),
    ("TILT", &["TILT"]),
    ("XY", &["PAN", "TILT"]),
    ("XYD", &["PAN", "TILT", "DIM"]),
    ("RGB", &["R", "G", "B"]),
    ("ZRGB", &["ZOOM", "R", "G", "B"]),
];

// Canonical Pattern::append text. A mirror column is a reflection of the
// control points before any interpolation or rounding, on PAN alone.
#[derive(Clone)]
enum Source {
    Steps { count: usize, axes: Arc<[Arc<str>]> },
    Chase { fade: bool },
}

#[derive(Clone)]
pub(in crate::engine) struct Effect {
    layout: &'static str,
    attrs: Attributes,
    mode: &'static str,
    groups: usize,
    reverse: bool,
    phase: u16,
    mirror: bool,
    period: u32,
    source: Source,
    label: Option<String>,
}

fn number<T: std::str::FromStr + ToString>(raw: &str) -> Result<T> {
    raw.parse::<T>()
        .ok()
        .filter(|n| n.to_string() == raw)
        .ok_or_else(|| "entier décimal canonique attendu".into())
}

fn pattern(text: &str) -> Result<Pattern> {
    let parts = text.split_ascii_whitespace().collect::<Vec<_>>();
    Pattern::parse(&parts)
}

fn step(column: &mut String, level: i32, hold: u32, fade: u32, curve: &str) {
    write!(column, " {level}:{hold}:{fade}").unwrap();
    if curve != "LIN" {
        column.push(':');
        column.push_str(curve);
    }
}

fn columns(
    rows: &[&str],
    width: usize,
    relative: bool,
    mirror: bool,
    period: u32,
) -> Result<Source> {
    if !(2..=64).contains(&rows.len()) {
        return Err("effet de 2 à 64 pas attendu".into());
    }
    let mut axes = vec![String::new(); width + usize::from(mirror)];
    if relative {
        axes[0].push_str(" REL");
    }
    let mut duration = 0u32;
    for row in rows {
        let mut fields = row.splitn(4, ':');
        let invalid = "pas maintien:fondu:courbe:niveaux attendu";
        let hold: u32 = number(fields.next().ok_or(invalid)?)?;
        let fade: u32 = number(fields.next().ok_or(invalid)?)?;
        let curve = fields.next().ok_or(invalid)?;
        let mut levels = fields.next().ok_or(invalid)?.split(',');
        if !matches!(curve, "LIN" | "SINE" | "IN" | "OUT" | "EASE") {
            return Err("courbe LIN, SINE, IN, OUT ou EASE attendue".into());
        }
        duration = duration
            .checked_add(hold)
            .and_then(|n| n.checked_add(fade))
            .ok_or("durée de l’effet trop longue")?;
        if hold == 0 && fade == 0 {
            return Err("pas sans durée".into());
        }
        let (primary, reflected) = axes.split_at_mut(width);
        let minimum = if relative { -65535 } else { 0 };
        for (i, axis) in primary.iter_mut().enumerate() {
            let level: i32 = number(levels.next().ok_or("axe manquant dans un pas")?)?;
            if !(minimum..=65535).contains(&level) {
                return Err("niveau de l’effet hors de sa couche".into());
            }
            step(axis, level, hold, fade, curve);
            if mirror && i == 0 {
                step(&mut reflected[0], 65535 - level, hold, fade, curve);
            }
        }
        if levels.next().is_some() {
            return Err("axe en trop dans un pas".into());
        }
    }
    if duration != period {
        return Err("durée des pas différente du tour annoncé".into());
    }
    // Validate through the same parser as a native assignment on admission,
    // also ensuring that a future change cannot silently drop a component.
    for axis in &axes {
        let mut canonical = String::new();
        pattern(axis)?.append(&mut canonical);
        if canonical != *axis {
            return Err("axe de l’effet non canonique".into());
        }
    }
    Ok(Source::Steps {
        count: rows.len(),
        axes: axes.into_iter().map(Arc::<str>::from).collect(),
    })
}

impl Effect {
    fn parse(body: &str) -> Result<Self> {
        let (body, label) = match body.rsplit_once(" ~") {
            None => (body, None),
            Some((body, label)) => {
                if label == "-" || label.bytes().any(|b| b.is_ascii_lowercase()) {
                    return Err("nom de l’effet en hexadécimal UTF-8 majuscule attendu".into());
                }
                (body, Some(parts::label(label)?))
            }
        };
        // Eight header tokens, 64 steps and an overflow sentinel.
        let fields = body.split(' ').take(73).collect::<Vec<_>>();
        let ["FX1", mode, layout, groups, direction, phase, symmetry, period, rows @ ..] =
            fields.as_slice()
        else {
            return Err("description FX1 incomplète".into());
        };
        let mode = match (*mode, *layout) {
            ("LOOP", _) => "LOOP",
            ("ALT", "DIM") => "ALT",
            ("ONE", "DIM") => "ONE",
            ("RELEASE", "RGB") => "RELEASE",
            _ => return Err("durée ou axes incompatibles".into()),
        };
        let (layout, attrs) = AXES
            .into_iter()
            .find(|(key, _)| key == layout)
            .ok_or("axes de l’effet inconnus")?;
        let groups = number::<usize>(groups)?;
        if !matches!(groups, 0 | 1 | 2 | 3 | 4 | 6 | 8 | 10 | 12 | 16) {
            return Err("nombre de groupes non pris en charge".into());
        }
        let reverse = match *direction {
            "FWD" => false,
            "REV" => true,
            _ => return Err("sens FWD ou REV attendu".into()),
        };
        let phase = number::<u16>(phase)?;
        if phase >= 360 {
            return Err("phase de 0 à 359 degrés attendue".into());
        }
        let mirror = match *symmetry {
            "N" => false,
            "M" if matches!(layout, "XY" | "XYD") => true,
            _ => return Err("N ou miroir M sur XY ou XYD attendu".into()),
        };
        let period = number::<u32>(period)?;
        if period < 2 {
            return Err("tour de deux millisecondes minimum".into());
        }
        let source = match rows {
            [kind @ ("CUT" | "FADE")] if layout == "DIM" && mode == "LOOP" => {
                let fade = *kind == "FADE";
                chase_length(groups.max(2), period, fade)?;
                Source::Chase { fade }
            }
            _ => columns(rows, attrs.len(), layout == "RDIM", mirror, period)?,
        };
        Ok(Self {
            mode,
            layout,
            attrs,
            groups,
            reverse,
            phase,
            mirror,
            period,
            source,
            label,
        })
    }

    fn summary(&self) -> String {
        let steps = match self.source {
            Source::Steps { count, .. } => count.to_string(),
            Source::Chase { fade: true } => "FADE".into(),
            Source::Chase { fade: false } => "CUT".into(),
        };
        let direction = if self.reverse { "REV" } else { "FWD" };
        let symmetry = if self.mirror { "M" } else { "N" };
        format!(
            "{}:{}:{}:{direction}:{}:{symmetry}:{}:{steps}",
            self.mode, self.layout, self.groups, self.phase, self.period
        )
    }

    fn rgb(&self) -> bool {
        matches!(self.layout, "RGB" | "ZRGB")
    }

    fn fits(&self, profile: &crate::profiles::Profile) -> bool {
        self.attrs.iter().all(|a| profile.width(a).is_some())
    }
}

fn gcd(mut x: usize, mut y: usize) -> usize {
    while y != 0 {
        (x, y) = (y, x % y);
    }
    x
}

fn chase_length(n: usize, period: u32, fade: bool) -> Result<()> {
    if u64::from(period) < n as u64 * if fade { 2 } else { 1 } {
        return Err("tour trop court pour le nombre de rangs du chenillard".into());
    }
    Ok(())
}

// Round shared boundaries, never the width of each individual pulse.
fn chase(lane: usize, slots: usize, period: u32, fade: bool) -> Arc<str> {
    let n = slots.max(2);
    let edge = |i: usize| ((i as u64 * u64::from(period) + n as u64 / 2) / n as u64) as u32;
    let (a, b) = (edge(lane), edge(lane + 1));
    let mut text = String::new();
    if !fade {
        if a != 0 {
            step(&mut text, 0, a, 0, "LIN");
        }
        step(&mut text, 65535, b - a, 0, "LIN");
    } else if lane == 0 {
        let last = edge(n - 1);
        step(&mut text, 65535, 0, b, "LIN");
        step(&mut text, 0, last - b, period - last, "LIN");
        return text.into();
    } else {
        let start = edge(lane - 1);
        step(&mut text, 0, start, a - start, "LIN");
        step(&mut text, 65535, 0, b - a, "LIN");
    }
    if b < period {
        step(&mut text, 0, period - b, 0, "LIN");
    }
    text.into()
}

struct Distribution {
    slots: usize,
    // One column per axis, plus reflected PAN if needed. For a chase, one
    // column per different pulse that cannot be replaced by an exact phase.
    programs: Vec<Arc<str>>,
}

impl Effect {
    fn finite(&self) -> bool {
        matches!(self.mode, "ONE" | "RELEASE")
    }

    fn distribution(&self, count: usize) -> Result<Distribution> {
        if !(1..=usize::from(u16::MAX)).contains(&count) {
            return Err("sélection de 1 à 65 535 appareils attendue".into());
        }
        if count < self.groups {
            return Err(format!("au moins {} appareils pour cet effet", self.groups));
        }
        let slots = if self.groups == 0 { count } else { self.groups };
        let programs = match &self.source {
            Source::Steps { axes, .. } => {
                let width = self.attrs.len() + usize::from(self.mirror && slots > 1);
                axes[..width].to_vec()
            }
            Source::Chase { fade } => {
                chase_length(slots.max(2), self.period, *fade)?;
                // A rotation by slots/g positions translates every rounded
                // boundary by exactly T/g ms, with phase exactly 360/g.
                let g = gcd(gcd(360, slots), self.period as usize);
                let distinct = slots / g;
                if distinct > MAX_MOTIFS {
                    return Err(format!(
                        "chenillard de {distinct} motifs, maximum {MAX_MOTIFS}"
                    ));
                }
                (0..distinct)
                    .map(|i| chase(i, slots, self.period, *fade))
                    .collect()
            }
        };
        Ok(Distribution { slots, programs })
    }

    fn assignment(&self, d: &Distribution, rank: usize) -> (usize, motion::Phase) {
        let n = d.slots;
        let lane = rank % n;
        let chase = matches!(self.source, Source::Chase { .. });
        if 360 % n == 0 && (!self.mirror || n == 1) && (!chase || d.programs.len() == 1) {
            let spacing = 360 / n;
            let spread = if self.reverse { spacing } else { 360 - spacing };
            return (
                0,
                motion::Phase::new(self.phase, (spread % 360) as u16, rank as u64),
            );
        }
        let (column, delta) = if chase {
            let index = if self.reverse { (n - lane) % n } else { lane };
            let width = d.programs.len();
            (index % width, 360 - (index / width) * (360 / (n / width)))
        } else {
            let shift = (360 * lane + n / 2) / n;
            (0, if self.reverse { shift } else { 360 - shift })
        };
        let angle = (usize::from(self.phase) + delta) % 360;
        (column, motion::Phase::new(angle as u16, 0, 0))
    }

    // Validate all FIDs before reserving M or mutating the active layer.
    // Preserve the SURFACE selection order, not the display order, FIDs or
    // the possibly sparse and grouped ranks used by a manual CYCLE gesture.
    fn targets(&self, engine: &Engine) -> Result<Vec<(u16, u8)>> {
        let mut writes = 0;
        let mut targets = Vec::with_capacity(engine.selection.len());
        for &fid in &engine.selection {
            let profile = engine.fixture_profile(fid).ok_or("projecteur absent")?;
            for &axis in self.attrs {
                if profile.width(axis).is_none() {
                    return Err(format!("projecteur {fid}, attribut {axis} absent"));
                }
            }
            let mut extras = 0;
            writes += self.attrs.len();
            if self.rgb() {
                for (bit, axis) in EXTRA.into_iter().enumerate() {
                    if profile.width(axis).is_none() {
                        continue;
                    }
                    let key = (fid, axis);
                    if !matches!(
                        engine.layers.programmer.get(&key),
                        None | Some(relative::Adjustment::Fixed(0))
                    ) || engine.offsets.contains_key(&key)
                        || engine.correct(key, 0) != 0
                    {
                        return Err(format!(
                            "projecteur {fid}, correction sur {axis}, zéro non garanti"
                        ));
                    }
                    writes += 1;
                    extras |= 1 << bit;
                }
            }
            if writes > MAX_WRITES {
                return Err("plus de 65 535 valeurs, réduire la sélection".into());
            }
            targets.push((fid, extras));
        }
        Ok(targets)
    }
}

struct Motifs {
    numbers: Vec<u16>,
    fresh: Map<Arc<str>, (u16, Pattern)>,
}

impl Motifs {
    fn prepare(
        engine: &Engine,
        d: &Distribution,
        macros: &Map<u16, String>,
        cache: &mut PoolTargets,
    ) -> Result<Self> {
        let mut fresh = Map::new();
        let mut numbers = Vec::with_capacity(d.programs.len());
        for text in &d.programs {
            // Reuse only a pool-created M whose complete current definition
            // still matches. A user-edited M and a coincidental user M are
            // never reclaimed. Identical columns in a single run may share.
            let existing = engine.pool_patterns.get(text).copied().filter(|n| {
                engine.patterns.get(n).is_some_and(|p| {
                    let mut actual = String::new();
                    p.append(&mut actual);
                    actual == text.as_ref()
                })
            });
            let n = if let Some(n) = existing {
                n
            } else if let Some(&(n, _)) = fresh.get(text) {
                n
            } else {
                let native = pattern(text)?;
                let n = cache.free_pattern(macros, &engine.patterns)?;
                fresh.insert(text.clone(), (n, native));
                n
            };
            numbers.push(n);
        }
        Ok(Self { numbers, fresh })
    }

    fn record(&self, slot: u16) -> String {
        let mut line = format!("POOLEFFRUN {slot}");
        for (i, n) in self.numbers.iter().enumerate() {
            write!(line, "{}{n}", if i == 0 { ' ' } else { ',' }).unwrap();
        }
        line
    }
}

struct Run {
    card: Effect,
    distribution: Distribution,
    targets: Vec<(u16, u8)>,
}

impl Engine {
    /// For a reserved, canonical journal entry only. E and P have separate
    /// number spaces. A card owns no M until its first successful recall.
    pub(crate) fn store_pool_effect(&mut self, line: &str) -> Result<()> {
        if self.blind {
            return Err("enregistrement d’effet réservé au direct".into());
        }
        if line.len() > 4096 || !line.is_ascii() {
            return Err("description d’effet incorrecte ou trop longue".into());
        }
        let (raw, body) = line
            .strip_prefix("POOLEFFECT ")
            .and_then(|s| s.split_once(' '))
            .ok_or("case E et description FX1 attendues")?;
        let slot = positive::<u16>(raw).ok_or("numéro d’effet de 1 à 65535 attendu")?;
        if self.pool_effects.contains_key(&slot) {
            return Err(format!("effet E{slot} déjà enregistré"));
        }
        if self.pool_effects.len() >= MAX_CARDS {
            return Err(format!("{MAX_CARDS} effets enregistrés au maximum"));
        }
        let mut card = Effect::parse(body)?;
        if let Some(label) = card.label.take() {
            self.pool_names.insert((Bank::Effect, slot), label);
        }
        self.pool_effects.insert(slot, card);
        self.pool_edits += 1;
        Ok(())
    }

    /// Count only physical attribute compatibility, once per set of axes.
    /// Entry limits, conflicts and M availability are checked on recall.
    pub(super) fn pool_effect_page(
        &self,
        tag: u64,
        first: u16,
        last: u16,
        revision: u64,
    ) -> String {
        let mut out = format!(
            "POOLVIEW #{tag} first={first} count={} selected={}",
            last - first + 1,
            self.selection.len()
        );
        let mut counts = Map::new();
        for (&slot, card) in self.pool_effects.range(first..=last) {
            let compatible = counts.entry(card.attrs).or_insert_with(|| {
                self.selection
                    .iter()
                    .filter(|&&fid| card.fits(&self.patch[&fid].profile))
                    .count()
            });
            write!(out, " E@{slot}@{}@{compatible}", card.summary()).unwrap();
            self.append_pool_name(true, Bank::Effect, slot, &mut out);
        }
        write!(out, " revision={revision}").unwrap();
        out
    }

    fn selected_effect(&self, slot: u16) -> Result<Run> {
        if self.blind {
            return Err("rappel d’effet réservé au direct".into());
        }
        let card = self.pool_effects.get(&slot).ok_or("case d’effet absente")?;
        let distribution = card.distribution(self.selection.len())?;
        let targets = card.targets(self)?;
        Ok(Run {
            card: card.clone(),
            distribution,
            targets,
        })
    }

    /// Never silently filter the selection. Losing one fixture changes the
    /// phases of every subsequent rank and the width of every chase pulse.
    pub fn pool_effect_gesture(&self, slot: u16) -> Result<String> {
        let kind = if self.selected_effect(slot)?.card.finite() {
            "POOLMOMENT"
        } else {
            "POOLEFFRUN"
        };
        Ok(format!("{kind} {slot}"))
    }

    /// Called only on an unpublished journal candidate. The caller checks
    /// the exact returned record on replay, discarding the candidate and its
    /// transient allocator together on failure. The publisher supplies the
    /// common FREE start time and carries live fades across the replacement.
    pub(crate) fn recall_pool_effect(
        &mut self,
        slot: u16,
        macros: &Map<u16, String>,
        cache: &mut PoolTargets,
    ) -> Result<String> {
        let Run {
            card,
            distribution,
            targets,
        } = self.selected_effect(slot)?;
        if card.finite() {
            return Err("un départ temporaire ne se rejoue pas dans un spectacle".into());
        }
        let mut clock = Clock::parse("FREE")?;
        if card.mode == "ALT" {
            clock.bpm = clock.bpm.with_return();
        }
        let motifs = Motifs::prepare(self, &distribution, macros, cache)?;
        let record = motifs.record(slot);
        let origin = self.audition.sync.unwrap_or(0);
        // Everything fallible is complete. No command dispatch, yield or
        // partial publication between axes, auxiliary zeros or fixtures.
        for (text, (n, pattern)) in motifs.fresh {
            self.patterns.insert(n, pattern);
            self.pool_patterns.insert(text, n);
        }
        for (rank, (fid, extras)) in targets.into_iter().enumerate() {
            let (column, phase) = card.assignment(&distribution, rank);
            let mirrored = card.mirror && (rank % distribution.slots) % 2 == 1;
            for (i, &axis) in card.attrs.iter().enumerate() {
                let index = if mirrored && axis == "PAN" {
                    card.attrs.len()
                } else {
                    column + i
                };
                let n = motifs.numbers[index];
                let key = (fid, axis);
                if card.layout == "RDIM" {
                    self.write_relative(
                        key,
                        relative::Adjustment::Pattern(n, phase, clock),
                        0,
                        origin,
                    );
                    self.layers.effect_start.mark_effect_recall(key);
                } else {
                    self.write_absolute(key, Value::Pattern(n, phase, clock), 0);
                    self.effect_start.insert(key, origin);
                    self.effect_start.mark_effect_recall(key);
                }
            }
            match card.layout {
                "XY" | "XYD" => {
                    self.paired_free.insert((fid, false));
                }
                "PAN" | "TILT" => {
                    self.paired_free.remove(&(fid, false));
                }
                _ => {}
            }
            for (bit, axis) in EXTRA.into_iter().enumerate() {
                if extras & (1 << bit) != 0 {
                    let key = (fid, axis);
                    self.write_absolute(key, Value::Level(0), 0);
                    self.effect_start.remove(&key);
                }
            }
        }
        self.pool_edits += 1;
        Ok(record)
    }
}

#[cfg(test)]
mod tests;
