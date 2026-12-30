//! Individual times belong to one fixture/attribute, shared by its absolute
//! and relative values. An absent component continues to inherit dynamically.
use super::*;
use std::fmt::Write;

#[derive(Clone, Copy, Default)]
pub(super) struct Individual {
    pub(super) fade: Option<u32>,
    pub(super) delay: Option<u32>,
}

pub(super) type Times = Map<Key, Individual>;

impl Individual {
    fn merge(&mut self, edit: Self) {
        self.fade = edit.fade.or(self.fade);
        self.delay = edit.delay.or(self.delay);
    }

    pub(super) fn resolve(self, fade: u64, delay: u64) -> (u64, u64, &'static str) {
        (
            self.fade.map_or(fade, u64::from),
            self.delay.map_or(delay, u64::from),
            "KEY",
        )
    }
}

pub(super) fn capture(
    from: &Times,
    into: &mut Times,
    values: &Look,
    adjustments: &relative::Changes,
) {
    if from.is_empty() {
        return;
    }
    // A non-selected key can still be active. An inactive key never supplies
    // a time by itself. A key present in both maps gets the same edit twice.
    for key in values.keys().chain(adjustments.keys()) {
        if let Some(&edit) = from.get(key) {
            into.entry(*key).or_default().merge(edit);
        }
    }
}

pub(super) fn uint<T: std::str::FromStr>(text: &str) -> Option<T> {
    if text.len() > 20
        || (text.len() > 1 && text.starts_with('0'))
        || !text.bytes().all(|c| c.is_ascii_digit())
    {
        return None;
    }
    text.parse().ok()
}

fn ms(text: &str) -> Result<u32> {
    uint(text).ok_or_else(|| "temps attendu de 0 à 4294967295 ms".into())
}

fn display(value: Option<u32>) -> String {
    value.map_or_else(|| "-".into(), |v| v.to_string())
}

// The spelling of each attribute goes into the journal. Never encode a filter
// by a transient column index, feature page, or profile-dependent bit number.
#[derive(Clone, Debug)]
pub(super) struct Scope {
    pub(super) names: Vec<&'static str>,
    pub(super) active_only: bool,
    pub(super) multi_only: bool,
}
impl Scope {
    pub(super) fn parse(source: &'static str, args: &[&str]) -> Result<Self> {
        let multi_only = args.last() == Some(&"MULTI");
        let args = args.strip_suffix(&["MULTI"]).unwrap_or(args);
        let active_only = args.last() == Some(&"ACTIVE");
        let args = args.strip_suffix(&["ACTIVE"]).unwrap_or(args);
        let names = match args {
            [] => vec![source],
            ["FEATURE"] => super::encoders::linked_attributes(source)
                .ok_or("attribut sans liaison de valeurs")?
                .to_vec(),
            ["FILTER", mask] => {
                let mut names = Vec::new();
                for raw in mask.split(',') {
                    let a = attr(raw)?;
                    if names.last().is_some_and(|last| *last >= a) || raw != a {
                        return Err(
                            "filtre du programmeur attendu en ordre alphabétique sans doublon"
                                .into(),
                        );
                    }
                    names.push(a);
                }
                names
            }
            _ => return Err("liaison du programmeur invalide".into()),
        };
        Ok(Self {
            names,
            active_only,
            multi_only,
        })
    }

    fn includes(&self, engine: &Engine, k: Key) -> bool {
        if engine.patch[&k.0].profile.width(k.1).is_none() {
            return false;
        }
        if self.multi_only {
            // Each stored pattern contains 2..64 steps. A waveform has no steps.
            return (engine.programmer.marker(&k) == 1
                && matches!(engine.programmer.get(&k), Some(Value::Pattern(..))))
                || (engine.layers.programmer.marker(&k) == 1
                    && matches!(
                        engine.layers.programmer.get(&k),
                        Some(relative::Adjustment::Pattern(..))
                    ));
        }
        !self.active_only || engine.time_marker(&k) == 1
    }
}

impl Engine {
    pub(super) fn time_marker(&self, key: &Key) -> u8 {
        match (
            self.programmer.marker(key),
            self.layers.programmer.marker(key),
        ) {
            (0, 0) => 0,
            (1, _) | (_, 1) => 1,
            _ => 2,
        }
    }

    pub(super) fn clear_unused_timing(&mut self, key: Key) {
        let times = &mut self.program_times[usize::from(self.blind)];
        if !times.is_empty()
            && !self.programmer.contains_key(&key)
            && !self.layers.programmer.contains_key(&key)
        {
            times.remove(&key);
        }
    }

    pub(super) fn edit_timing(&mut self, line: &str) -> Result<String> {
        const INVALID: &str = "PTIME FADE|DELAY attribut ms|OFF [THRU ms] [FEATURE|FILTER liste] [ACTIVE] [MULTI] attendu";
        if line.len() > 512 {
            return Err(INVALID.into());
        }
        let fields: Vec<_> = line.split(' ').collect();
        let ["PTIME", layer @ ("FADE" | "DELAY"), a, value, tail @ ..] = fields.as_slice() else {
            return Err(INVALID.into());
        };
        let source = attr(a)?;
        let (range, rest) = match (*value, tail) {
            ("OFF", tail) => (None, tail),
            (n, ["THRU", end, rest @ ..]) => (Some((ms(n)?, ms(end)?)), rest),
            (n, tail) => {
                let start = ms(n)?;
                (Some((start, start)), tail)
            }
        };
        let scope = Scope::parse(source, rest)?;
        self.check_selection(source)?;
        let mut any = false;
        for &id in &self.selection {
            for &a in &scope.names {
                let key = (id, a);
                if scope.includes(self, key) {
                    any = true;
                    if range.is_some() && self.time_marker(&key) != 1 {
                        return Err(format!("valeur active requise pour {id} {a}"));
                    }
                }
            }
        }
        if !any {
            return Err("aucun attribut ne correspond à cette liaison de temps".into());
        }
        let bank = usize::from(self.blind);
        let (rows, span) = self.grid.iter_ranks(&self.selection);
        for (id, rank) in rows {
            // u32 milliseconds * a grid span of at most 65535 fits in u64.
            let duration = range.map(|(start, end)| {
                ((u64::from(start) * (span - rank) + u64::from(end) * rank + span / 2) / span)
                    as u32
            });
            for &a in &scope.names {
                let key = (id, a);
                if !scope.includes(self, key) {
                    continue;
                }
                let times = &mut self.program_times[bank];
                let mut item = times.get(&key).copied().unwrap_or_default();
                if *layer == "FADE" {
                    item.fade = duration;
                } else {
                    item.delay = duration;
                }
                if item.fade.is_none() && item.delay.is_none() {
                    times.remove(&key);
                } else {
                    times.insert(key, item);
                }
            }
        }
        Ok(line.to_owned())
    }

    /// Passive, without ticking an effect or consuming a pending event.
    pub fn program_time_view(&self, line: &str, revision: u64) -> Result<String> {
        if line.len() > 128 {
            return Err("PTIMEVIEW #0 requête trop longue".into());
        }
        let mut fields = line.split(' ');
        if fields.next() != Some("PTIMEVIEW") {
            return Err("PTIMEVIEW #0 requête invalide".into());
        }
        let tag = fields
            .next()
            .and_then(uint::<u64>)
            .filter(|&v| v > 0)
            .ok_or("PTIMEVIEW #0 repère invalide")?;
        let bad = || format!("PTIMEVIEW #{tag} sélection ou révision invalide");
        let first = *self.selection.first().ok_or_else(bad)?;
        if revision == u64::MAX
            || fields.next().and_then(uint) != Some(revision)
            || fields.next().and_then(uint) != Some(first)
            || fields.next().and_then(uint) != Some(self.selection.len())
        {
            return Err(bad());
        }
        let mut attributes = [""; 5];
        let mut count = 0;
        for text in fields {
            if count == attributes.len() || attributes[..count].contains(&text) {
                return Err(bad());
            }
            attributes[count] = attr(text).map_err(|_| bad())?;
            count += 1;
        }
        if count == 0 {
            return Err(bad());
        }
        let mut out = format!(
            "PTIMEVIEW #{tag} {revision} {first} {} {}",
            self.selection.len(),
            u8::from(self.blind)
        );
        let times = &self.program_times[usize::from(self.blind)];
        for &a in &attributes[..count] {
            if self.patch[&first].profile.width(a).is_none() {
                write!(out, " {a}@-").unwrap();
                continue;
            }
            let key = (first, a);
            let entry = times.get(&key).copied().unwrap_or_default();
            write!(
                out,
                " {a}@{}@{}@{}",
                display(entry.fade),
                display(entry.delay),
                self.time_marker(&key)
            )
            .unwrap();
        }
        Ok(out)
    }
}
