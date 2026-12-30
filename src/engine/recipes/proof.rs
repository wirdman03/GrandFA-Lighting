//! Read-only comparison on the editor's journal copy. No transport or clock.
use super::*;
use crate::pattern::Clock;
use relative::Adjustment;

// Even two signed preset links and a full phaser fit on a 64-row page.
// Step lists are fetched separately and only for a pattern on that page.
const PAGE: usize = 64;
const CONTEXT_PAGE: usize = 32;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Effects {
    Static,
    Inherited,
    All,
}

struct Scope<'a> {
    sequence: &'a mixer::Sequence,
    cue: &'a Cue,
    before: &'a Proposal,
    after: Proposal,
    keys: BTreeSet<(Key, bool)>,
}

const LIMIT: usize = 8192;
const EFFECT: &str = "effet ou motif temporel non comparable dans cette cue";

// Emit the canonical base64url tail without padding. Filling the unused
// low bits with zero matters for the 25-byte W form.
fn compact(mut prefix: String, bytes: &[u8]) -> String {
    const B64: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut bits = 0;
    let mut buffer = 0u16;
    for &byte in bytes {
        buffer = (buffer << 8) | u16::from(byte);
        bits += 8;
        while bits >= 6 {
            bits -= 6;
            prefix.push(B64[((buffer >> bits) & 63) as usize] as char);
        }
    }
    if bits != 0 {
        prefix.push(B64[((buffer << (6 - bits)) & 63) as usize] as char);
    }
    prefix
}

impl Engine {
    fn proof_preset(&self, attr: &str, rel: bool, id: u16, delta: i32) -> Result<String> {
        let preset = self.preset_info(id)?;
        if preset.attr != attr || preset.relative != rel {
            return Err("attribut ou couche du preset incorrect".into());
        }
        let value = if rel {
            self.signed_value(Adjustment::Preset(id, delta), 0, 0)
        } else {
            i32::from(self.resolve(Value::Preset(id, delta), 0, 0))
        };
        Ok(format!("P{id}:{delta}:{}:{value}", preset.value))
    }

    fn proof_scope(&self, seq: u16, number: CueNumber, effects: Effects) -> Result<Scope<'_>> {
        let sequence = self.mixer.sequences.get(&seq).ok_or("cue absente")?;
        let cue = sequence.cues.get(&number).ok_or("cue absente")?;
        let before = &cue.cooked.as_ref().ok_or("recette non figée")?.0;
        if cue.recipes.is_empty()
            || cue.recipes.len() + before.len() > LIMIT
            || cue.recipes.len() + cue.values.len() + cue.adjustments.len() > LIMIT
        {
            return Err("page invalide ou plus de 8 192 règles et liens".into());
        }
        if effects != Effects::All
            && (cue
                .values
                .values()
                .any(|v| matches!(v, Value::Effect(_) | Value::Pattern(..)))
                || cue
                    .adjustments
                    .values()
                    .any(|v| matches!(v, Adjustment::Pattern(..))))
        {
            return Err(EFFECT.into());
        }
        let mut budget = 65_536usize;
        for row in cue.recipes.values() {
            let group = self.groups.get(&row.group).ok_or("groupe absent")?;
            budget = budget
                .checked_sub(group.len())
                .ok_or("plus de 65 536 cibles avant fusion")?;
        }
        let after = cue.generate(&self.groups);
        if *before == after {
            return Err("cue déjà à jour".into());
        }
        if after.len() + cue.recipes.len() > LIMIT {
            return Err("plus de 8 192 règles et liens".into());
        }
        let mut keys: BTreeSet<_> = before.keys().chain(after.keys()).copied().collect();
        keys.extend(cue.values.keys().map(|&k| (k, false)));
        keys.extend(cue.adjustments.keys().map(|&k| (k, true)));
        let total = cue.recipes.len() + keys.len();
        if total > LIMIT {
            return Err("plus de 8 192 règles et liens".into());
        }
        Ok(Scope {
            sequence,
            cue,
            before,
            after,
            keys,
        })
    }

    /// Canonical source rows, then union of old/new/manual keys, including
    /// entries hidden by a manual value. Page offsets address the combined list.
    pub fn recipe_proof(&self, seq: u16, number: u16, start: usize) -> Result<String> {
        self.recipe_proof_exact(seq, CueNumber::try_from(number)?, start)
    }

    pub fn recipe_proof_exact(&self, seq: u16, number: CueNumber, start: usize) -> Result<String> {
        self.value_page(seq, number, start, Effects::Static, None)
    }

    /// Opt in to the programs stored on the cue itself. A pattern must be
    /// assigned on this exact key page, even when it also exists elsewhere.
    pub fn recipe_local(
        &self,
        seq: u16,
        number: u16,
        start: usize,
        pattern: Option<u16>,
    ) -> Result<String> {
        self.recipe_local_exact(seq, CueNumber::try_from(number)?, start, pattern)
    }

    pub fn recipe_local_exact(
        &self,
        seq: u16,
        number: CueNumber,
        start: usize,
        pattern: Option<u16>,
    ) -> Result<String> {
        self.value_page(seq, number, start, Effects::All, pattern)
    }

    fn value_page(
        &self,
        seq: u16,
        number: CueNumber,
        start: usize,
        effects: Effects,
        pattern: Option<u16>,
    ) -> Result<String> {
        let Scope {
            cue,
            before,
            after,
            keys,
            ..
        } = self.proof_scope(seq, number, effects)?;
        let total = cue.recipes.len() + keys.len();
        if start % PAGE != 0 || start >= total {
            return Err("page hors limites ou plus de 8 192 règles et liens".into());
        }
        let mut out = format!("cue={seq}:{number} start={start} total={total}");
        let mut remaining = PAGE;
        for (&line, row) in cue.recipes.iter().skip(start).take(PAGE) {
            let value = self.proof_preset(row.attr, row.relative, row.preset, row.delta)?;
            write!(
                out,
                " R@{line}@{}@{}@{}@{value}",
                row.group,
                row.attr,
                kind(row.relative)
            )
            .unwrap();
            remaining -= 1;
        }
        let offset = start.saturating_sub(cue.recipes.len());
        let mut page = keys.into_iter().skip(offset).take(remaining);
        if let Some(id) = pattern {
            let assigned = page.any(|(key, rel)| {
                if rel {
                    matches!(cue.adjustments.get(&key), Some(Adjustment::Pattern(n, ..)) if *n == id)
                } else {
                    matches!(cue.values.get(&key), Some(Value::Pattern(n, ..)) if *n == id)
                }
            });
            if !assigned {
                return Err("motif non affecté sur cette page de valeurs".into());
            }
            return self.pattern_steps(seq, number, start, id);
        }
        for (key, rel) in page {
            let (id, attr) = key;
            let link = |map: &Proposal| match map.get(&(key, rel)) {
                Some(&(p, d)) => self.proof_preset(attr, rel, p, d),
                None => Ok("-".into()),
            };
            let manual = if rel {
                match cue.adjustments.get(&key) {
                    None => "-".into(),
                    Some(Adjustment::Fixed(v)) => format!("V{v}"),
                    Some(&Adjustment::Preset(p, d)) => self.proof_preset(attr, rel, p, d)?,
                    Some(&Adjustment::Pattern(id, phase, clock)) => {
                        self.pattern_assignment(id, phase, clock)
                    }
                }
            } else {
                match cue.values.get(&key) {
                    None => "-".into(),
                    Some(Value::Level(v)) => format!("V{v}"),
                    Some(&Value::Preset(p, d)) => self.proof_preset(attr, rel, p, d)?,
                    Some(&Value::Effect(phaser)) => phaser.program(),
                    Some(&Value::Pattern(id, phase, clock)) => {
                        self.pattern_assignment(id, phase, clock)
                    }
                }
            };
            write!(
                out,
                " K@{id}@{attr}@{}@{}@{}@{manual}",
                kind(rel),
                link(before)?,
                link(&after)?
            )
            .unwrap();
        }
        if out.len() > 8100 {
            return Err("page de comparaison trop longue".into());
        }
        Ok(out)
    }
}

fn inherited<L: tracking::Layer>(
    scope: &Scope<'_>,
    groups: &Map<u16, Vec<u16>>,
    number: CueNumber,
    page: &[Key],
) -> Map<Key, (CueNumber, tracking::Source, L)> {
    let mut values = Map::new();
    if !scope.sequence.isolated {
        let Some((&previous, _)) = scope.sequence.cues.range(..number).next_back() else {
            return values;
        };
        // The same traversal used by GO. Stop before the requested cue.
        scope.sequence.visit_layer::<L>(
            previous,
            groups,
            page[0]..=page[page.len() - 1],
            |origin, k, v, source| {
                if page.binary_search(&k).is_ok() {
                    values.insert(k, (origin, source, v));
                }
            },
        );
    }
    values
}

fn provenance(origin: CueNumber, source: tracking::Source, value: String) -> String {
    match source {
        tracking::Source::Manual => format!("{origin}/M/{value}"),
        tracking::Source::Cooked => format!("{origin}/C/{value}"),
        tracking::Source::Row(line, group) => format!("{origin}/R{line}:{group}/{value}"),
    }
}

impl Engine {
    /// Compare the two incoming layers on each affected attribute, including a
    /// layer that becomes visible only when COOK removes the current link.
    /// No live transport, elapsed time, effects or hardware are sampled.
    pub fn recipe_context(&self, seq: u16, number: u16, start: usize) -> Result<String> {
        self.recipe_context_exact(seq, CueNumber::try_from(number)?, start)
    }

    pub fn recipe_context_exact(
        &self,
        seq: u16,
        number: CueNumber,
        start: usize,
    ) -> Result<String> {
        self.context_page(seq, number, start, Effects::Static, None)
    }

    /// Opt-in for incoming temporal assignments only. A step request must
    /// refer to a motif inherited on this exact context page.
    pub fn recipe_effects(
        &self,
        seq: u16,
        number: u16,
        start: usize,
        pattern: Option<u16>,
    ) -> Result<String> {
        self.recipe_effects_exact(seq, CueNumber::try_from(number)?, start, pattern)
    }

    pub fn recipe_effects_exact(
        &self,
        seq: u16,
        number: CueNumber,
        start: usize,
        pattern: Option<u16>,
    ) -> Result<String> {
        self.context_page(seq, number, start, Effects::Inherited, pattern)
    }

    /// Incoming layers for readers that also check local programs. They
    /// remain separate: the previous write and the local one may coexist.
    pub fn recipe_incoming(
        &self,
        seq: u16,
        number: u16,
        start: usize,
        pattern: Option<u16>,
    ) -> Result<String> {
        self.recipe_incoming_exact(seq, CueNumber::try_from(number)?, start, pattern)
    }

    pub fn recipe_incoming_exact(
        &self,
        seq: u16,
        number: CueNumber,
        start: usize,
        pattern: Option<u16>,
    ) -> Result<String> {
        self.context_page(seq, number, start, Effects::All, pattern)
    }

    fn pattern_steps(&self, seq: u16, number: CueNumber, start: usize, id: u16) -> Result<String> {
        let mut steps = String::new();
        self.patterns
            .get(&id)
            .ok_or("motif absent")?
            .append(&mut steps);
        let fields = steps.split_ascii_whitespace().count();
        let text = format!("cue={seq}:{number} start={start} pattern={id} fields={fields}{steps}");
        if text.len() > 8100 {
            return Err("motif trop long".into());
        }
        Ok(text)
    }

    fn pattern_assignment(&self, id: u16, phase: motion::Phase, clock: Clock) -> String {
        let mut proof = self.pattern_assignment_data(id, phase, clock);
        if clock.bpm.alternating() {
            proof.insert(1, 'A');
        }
        proof
    }

    fn pattern_assignment_data(&self, id: u16, phase: motion::Phase, clock: Clock) -> String {
        let (base, spread) = phase.assignment();
        if !clock.transitions.empty() || !clock.widths.empty() || !clock.slopes.empty() {
            use crate::pattern::Master;
            let (master, rate) = match clock.master {
                Master::Free => (0, 0),
                Master::Timecode => (1, 0),
                Master::Shared(i) => (i + 2, self.speeds.rate(usize::from(i))),
            };
            let bpm = clock.bpm.hundredths();
            let beats = clock.bpm.measure().unwrap_or(0);
            let angles =
                (u32::from(phase.angle) << 18) | (u32::from(base) << 9) | u32::from(spread);
            if !clock.slopes.empty() {
                // At most 46 characters per signed assignment. Packing the
                // motif ID preserves all 64 rows, including two preset links.
                let axes = (u32::from(master) << 27) | angles;
                let timing = (u64::from(rate) << 29) | u64::from(bpm * 65 + u32::from(beats));
                let mut bytes = [0; 33];
                bytes[..2].copy_from_slice(&id.to_be_bytes());
                bytes[2..6].copy_from_slice(&axes.to_be_bytes());
                bytes[6..11].copy_from_slice(&timing.to_be_bytes()[3..]);
                bytes[11..19].copy_from_slice(&clock.transitions.bytes());
                bytes[19..26].copy_from_slice(&clock.widths.bytes());
                bytes[26..].copy_from_slice(&clock.slopes.bytes());
                return compact("XS".into(), &bytes);
            }
            if !clock.widths.empty() {
                // Pack the phase triplet too. X65535:W plus 34 characters
                // still fits a 64-row page with two signed preset links.
                let sync = (u16::from(master) << 11) | rate;
                let tempo = (bpm << 7) | u32::from(beats);
                let mut bytes = [0; 25];
                bytes[..4].copy_from_slice(&angles.to_be_bytes());
                bytes[4..6].copy_from_slice(&sync.to_be_bytes());
                bytes[6..10].copy_from_slice(&tempo.to_be_bytes());
                bytes[10..18].copy_from_slice(&clock.transitions.bytes());
                bytes[18..].copy_from_slice(&clock.widths.bytes());
                return compact(format!("X{id}:W"), &bytes);
            }
            let mut bytes = [0; 15];
            bytes[0] = master;
            bytes[1..3].copy_from_slice(&rate.to_be_bytes());
            bytes[3..6].copy_from_slice(&bpm.to_be_bytes()[1..]);
            bytes[6] = beats;
            bytes[7..].copy_from_slice(&clock.transitions.bytes());
            return compact(format!("X{id}:{}:{base}:{spread}:Q", phase.angle), &bytes);
        }
        let speed = match clock.master {
            crate::pattern::Master::Shared(index) => {
                self.speeds.rate(usize::from(index)).to_string()
            }
            _ => "-".into(),
        };
        format!(
            "X{id}:{}:{base}:{spread}:{clock}:{speed}{}",
            phase.angle,
            clock.bpm.proof()
        )
    }

    fn context_page(
        &self,
        seq: u16,
        number: CueNumber,
        start: usize,
        effects: Effects,
        pattern: Option<u16>,
    ) -> Result<String> {
        let scope = self.proof_scope(seq, number, effects)?;
        let effects = effects != Effects::Static;
        let mut keys: Vec<_> = scope.keys.iter().map(|&(key, _)| key).collect();
        keys.dedup();
        let total = keys.len();
        if start % CONTEXT_PAGE != 0 || start >= total {
            return Err("page de contexte hors limites".into());
        }
        if !scope.sequence.isolated {
            // Apply a bound before traversing any expanded dynamic recipe.
            let mut remaining = 262_144usize;
            for cue in scope.sequence.cues.range(..number).map(|(_, c)| c) {
                let mut count = cue.values.len() + cue.adjustments.len();
                if let Some(frozen) = &cue.cooked {
                    count += frozen.0.len();
                } else {
                    for row in cue.recipes.values() {
                        count = count.saturating_add(
                            self.groups.get(&row.group).ok_or("groupe absent")?.len(),
                        );
                    }
                }
                remaining = remaining
                    .checked_sub(count)
                    .ok_or("plus de 262 144 contributions précédentes")?;
            }
        }
        let page = &keys[start..(start + CONTEXT_PAGE).min(total)];
        let levels = inherited::<Value>(&scope, &self.groups, number, page);
        let adjustments = inherited::<Adjustment>(&scope, &self.groups, number, page);
        if let Some(id) = pattern {
            let p = self.patterns.get(&id).ok_or("motif absent")?;
            let active = if p.relative() {
                adjustments
                    .values()
                    .any(|(_, _, v)| matches!(v, Adjustment::Pattern(n,..) if *n == id))
            } else {
                levels
                    .values()
                    .any(|(_, _, v)| matches!(v, Value::Pattern(n,..) if *n == id))
            };
            if !active {
                return Err("motif non hérité sur cette page".into());
            }
            return self.pattern_steps(seq, number, start, id);
        }
        let cue = scope.cue;
        let tracking = u8::from(!scope.sequence.isolated);
        let follow = cue.follow.map_or_else(|| "-".into(), |t| t.to_string());
        let mut out = format!("cue={seq}:{number} start={start} targets={total} tracking={tracking} fade={} delay={} follow={follow}",cue.fade,cue.delay);
        for &key @ (id, attr) in page {
            let level = match levels.get(&key).copied() {
                None => "-".into(),
                Some((n, s, Value::Level(v))) => provenance(n, s, format!("V{v}")),
                Some((n, s, Value::Preset(p, d))) => {
                    provenance(n, s, self.proof_preset(attr, false, p, d)?)
                }
                Some((n, s, Value::Effect(phaser))) if effects => {
                    provenance(n, s, phaser.program())
                }
                Some((n, s, Value::Pattern(id, phase, clock))) if effects => {
                    provenance(n, s, self.pattern_assignment(id, phase, clock))
                }
                _ => return Err("effet hérité non comparable".into()),
            };
            let change = match adjustments.get(&key).copied() {
                None => "-".into(),
                Some((n, s, Adjustment::Fixed(v))) => provenance(n, s, format!("V{v}")),
                Some((n, s, Adjustment::Preset(p, d))) => {
                    provenance(n, s, self.proof_preset(attr, true, p, d)?)
                }
                Some((n, s, Adjustment::Pattern(id, phase, clock))) if effects => {
                    provenance(n, s, self.pattern_assignment(id, phase, clock))
                }
                _ => return Err("motif relatif hérité non comparable".into()),
            };
            let (fade, delay, source) = cue.timing(key);
            let part = cue.parts_by_key.get(&key).copied().unwrap_or_default();
            write!(
                out,
                " T@{id}@{attr}@{source}@{part}@{fade}@{delay}@{level}@{change}"
            )
            .unwrap();
        }
        if out.len() > 8100 {
            return Err("page de contexte trop longue".into());
        }
        Ok(out)
    }
}
