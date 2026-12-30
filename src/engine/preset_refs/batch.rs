//! One bounded, typed change set over existing presets. A preview can
//! capture programmer literals. Only checked, explicit values are journaled.
use super::*;

const MAX_EDITS: usize = 32;
const MAX_BYTES: usize = 4096;
const PAGE: u64 = 64;

#[derive(Default)]
struct Counts {
    places: [u64; 7],
    changed: u64,
    clipped: u64,
}

struct Change {
    source: Generation,
    preset: Preset,
    target: Option<u16>,
    after: i32,
    counts: Counts,
}

#[derive(Default)]
struct Plan {
    items: Map<u16, Change>,
    layers: [bool; 2],
    moves: [bool; 2],
}

struct Preview<'a> {
    plan: &'a mut Plan,
    start: u64,
    total: u64,
    live: u64,
    links: String,
}

fn number_in_layer(word: &str, relative: bool) -> Result<i32> {
    let digits = word.strip_prefix(['+', '-']).unwrap_or(word);
    if digits.is_empty() || digits.len() > 5 || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err("valeur entière de preset attendue".into());
    }
    let value = offset(word)?;
    if !relative && value < 0 {
        return Err("valeur absolue attendue entre 0 et 65535".into());
    }
    Ok(value)
}

impl Preset {
    fn programmed(self, engine: &Engine, fixture: u16) -> Result<i32> {
        let key = (fixture, self.attr);
        let value = if self.relative {
            match engine.layers.programmer.get(&key) {
                Some(Adjustment::Fixed(value)) => Some(*value),
                _ => None,
            }
        } else {
            match engine.programmer.get(&key) {
                Some(Value::Level(value)) => Some(i32::from(*value)),
                _ => None,
            }
        };
        value.ok_or_else(|| {
            format!(
                "valeur fixe {} {} absente sur le projecteur {fixture}",
                self.kind(),
                self.attr
            )
        })
    }

    fn kind(self) -> &'static str {
        if self.relative {
            "REL"
        } else {
            "ABS"
        }
    }
}

#[derive(Default)]
struct Captures {
    all: Map<(bool, &'static str), i32>,
    reads: usize,
}

impl Captures {
    fn take(&mut self, engine: &Engine, preset: Preset, source: &str) -> Result<i32> {
        if source != "ALL" {
            let fixture = preset_id(source)?;
            if !engine.selection.contains(&fixture) {
                return Err(format!("projecteur {fixture} hors sélection"));
            }
            return preset.programmed(engine, fixture);
        }
        let key = (preset.relative, preset.attr);
        if let Some(value) = self.all.get(&key) {
            return Ok(*value);
        }
        let (&first, rest) = engine.selection.split_first().ok_or("sélection vide")?;
        // Bound full-selection reads across different attributes. Identical
        // requests share one result, even for a complete 65,535-ID patch.
        self.reads += engine.selection.len();
        if self.reads > 2 * usize::from(u16::MAX) {
            return Err("plus de 131070 valeurs à comparer, choisir un ID".into());
        }
        let value = preset.programmed(engine, first)?;
        for &fixture in rest {
            if preset.programmed(engine, fixture)? != value {
                return Err(format!(
                    "valeurs différentes sur les projecteurs {first} et {fixture}"
                ));
            }
        }
        self.all.insert(key, value);
        Ok(value)
    }
}

impl Plan {
    fn build(engine: &Engine, ops: &[&str], record: bool) -> Result<Self> {
        if engine.blind {
            return Err("lot de presets réservé au direct".into());
        }
        if !(1..=MAX_EDITS).contains(&ops.len()) {
            return Err("lot de 1 à 32 presets attendu".into());
        }
        let mut plan = Self::default();
        let mut captures = Captures::default();
        for token in ops {
            if token.len() > 96 || !token.is_ascii() {
                return Err("opération de preset incorrecte".into());
            }
            let fields = token.split(':').collect::<Vec<_>>();
            let id = preset_id(fields.get(1).ok_or("numéro de preset attendu")?)?;
            if plan.items.contains_key(&id) {
                return Err(format!("preset {id} répété"));
            }
            let preset = engine
                .preset_info(id)
                .map_err(|_| format!("preset {id} absent"))?;
            let (target, after) = match (record, fields.as_slice()) {
                (false, ["SET", _, raw]) | (true, ["V", _, _, _, _, raw]) => {
                    (None, number_in_layer(raw, preset.relative)?)
                }
                (false, ["TAKE", _, fixture]) => (None, captures.take(engine, preset, fixture)?),
                (false, ["RELINK", _, dest]) | (true, ["R", _, _, _, _, dest, _]) => {
                    let next_id = preset_id(dest)?;
                    let next = engine
                        .preset_info(next_id)
                        .map_err(|_| format!("remplaçant {next_id} absent"))?;
                    if next.relative != preset.relative || next.attr != preset.attr {
                        return Err(format!(
                            "types ou attributs incompatibles pour {id} et {next_id}"
                        ));
                    }
                    (Some(next_id), next.value)
                }
                _ => return Err("opération de lot de presets incorrecte".into()),
            };
            if target.is_none() && after == preset.value {
                return Err(format!("valeur du preset {id} inchangée"));
            }
            plan.layers[preset.relative as usize] = true;
            plan.moves[preset.relative as usize] |= target.is_some();
            plan.items.insert(
                id,
                Change {
                    source: engine.layers.removals.current(id),
                    preset,
                    target,
                    after,
                    counts: Counts::default(),
                },
            );
        }
        for item in plan.items.values() {
            if let Some(target) = item.target {
                if plan.items.contains_key(&target) {
                    return Err(format!(
                        "le remplaçant {target} ne peut pas être modifié dans le même lot"
                    ));
                }
            }
        }
        Ok(plan)
    }

    fn encode(&self) -> String {
        let mut encoded = String::new();
        for (&id, item) in &self.items {
            let p = item.preset;
            if !encoded.is_empty() {
                encoded.push(',');
            }
            let op = if item.target.is_some() { 'R' } else { 'V' };
            write!(encoded, "{op}:{id}:{}:{}:{}:", p.kind(), p.attr, p.value).unwrap();
            if let Some(dest) = item.target {
                write!(encoded, "{dest}:").unwrap();
            }
            write!(encoded, "{}", item.after).unwrap();
        }
        encoded
    }

    fn stats(&self) -> String {
        let mut summary = String::new();
        // Retain the original wire format when the lot touches no palette.
        let include_palettes = self.items.values().any(|item| item.counts.places[2] != 0);
        for (&id, item) in &self.items {
            if !summary.is_empty() {
                summary.push(',');
            }
            write!(summary, "{id}").unwrap();
            for (index, n) in item.counts.places.iter().enumerate() {
                if index == 2 && !include_palettes {
                    continue;
                }
                write!(summary, "@{n}").unwrap();
            }
            write!(summary, "@{}@{}", item.counts.changed, item.counts.clipped).unwrap();
        }
        summary
    }

    fn apply(mut self, engine: &mut Engine) {
        // All checks, including old definitions and destinations, have
        // completed. No fallible parsing after a link has been changed.
        if self.moves.contains(&true) {
            self.walk(engine);
        }
        for (id, item) in self.items {
            let p = item.preset;
            if let Some(dest) = item.target {
                engine.layers.removals.record(id, Some(dest));
                if p.relative {
                    engine.layers.presets.remove(&id);
                } else {
                    engine.presets.remove(&id);
                }
            } else if p.relative {
                engine.layers.presets.insert(id, (p.attr, item.after));
            } else {
                engine.presets.insert(id, (p.attr, item.after as u16));
            }
        }
    }
}

impl Visitor for Plan {
    fn wants(&self, relative: bool) -> bool {
        self.moves[relative as usize]
    }
    fn inspect(&mut self, _: Source, _: u16, id: u16, _: i32) -> Option<Redirect> {
        let change = self.items.get(&id)?;
        Some(Redirect {
            source: change.source,
            target: change.target?,
        })
    }
}

impl Visitor for Preview<'_> {
    fn wants(&self, relative: bool) -> bool {
        self.plan.layers[relative as usize]
    }

    fn inspect(&mut self, at: Source, item: u16, id: u16, delta: i32) -> Option<Redirect> {
        let change = self.plan.items.get_mut(&id)?;
        let idx = match at {
            Source::Direct => 0,
            Source::Blind => 1,
            Source::Palette => 2,
            Source::Manual(..) => 3,
            Source::Row(..) => 4,
            Source::Cooked(..) => 5,
            Source::Live(..) => {
                self.live += 1;
                6
            }
        };
        let min = if change.preset.relative { -65535 } else { 0 };
        let before = (change.preset.value + delta).clamp(min, 65535);
        let after = (change.after + delta).clamp(min, 65535);
        change.counts.places[idx] += 1;
        change.counts.changed += u64::from(before != after);
        change.counts.clipped += u64::from(after != change.after + delta);
        if self.total >= self.start && self.total - self.start < PAGE {
            write!(self.links, " {id}@").unwrap();
            at.write(&mut self.links, item, delta);
            write!(self.links, "@{before}@{after}").unwrap();
        }
        self.total += 1;
        None
    }
}

impl Engine {
    fn preset_preview(&mut self, start: &str, tag: u64, ops: &[&str]) -> Result<String> {
        let start = decimal(start)?;
        let mut plan = Plan::build(self, ops, false)?;
        let mut preview = Preview {
            plan: &mut plan,
            start,
            total: 0,
            live: 0,
            links: String::new(),
        };
        preview.walk(self);
        let Preview {
            total, live, links, ..
        } = preview;
        Ok(format!(
            "REFPLAN #{tag} start={start} total={total} live={live} \
             count={} plan={} stats={}{links}",
            plan.items.len(),
            plan.encode(),
            plan.stats()
        ))
    }

    pub(in crate::engine) fn preset_batch(&mut self, words: &[&str]) -> Result<String> {
        let length = words
            .iter()
            .map(|w| w.len() + 1)
            .sum::<usize>()
            .saturating_sub(1);
        match words {
            ["REFPLAN", start, tag, ops @ ..] => {
                let tag =
                    decimal::<u64>(tag).map_err(|_| "REFPLAN #0 numéro de requête incorrect")?;
                if length > MAX_BYTES {
                    return Err(format!("REFPLAN #{tag} demande trop longue"));
                }
                self.preset_preview(start, tag, ops)
                    .map_err(|e| format!("REFPLAN #{tag} {e}"))
            }
            ["REFPLAN", ..] => Err("REFPLAN #0 début, requête et opérations attendus".into()),
            ["PRESETLOT", body] if length <= MAX_BYTES => {
                let ops = body.split(',').take(MAX_EDITS + 1).collect::<Vec<_>>();
                let plan = Plan::build(self, &ops, true)?;
                // Exact canonical equality also verifies kind, attribute, old
                // values, replacement values and ascending order of source IDs.
                if plan.encode() != *body {
                    return Err("plan de presets périmé ou non canonique".into());
                }
                let record = format!("PRESETLOT {body}");
                plan.apply(self);
                Ok(record)
            }
            _ => Err("PRESETLOT suivi du plan attendu".into()),
        }
    }
}
