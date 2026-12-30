//! The GO path and the inspector visit the same assignments in the same order.
//! Only the editor materializes provenance. Neither branch samples live clocks.
#[cfg(test)]
mod resume;

use super::*;
use crate::profiles::ATTRIBUTES;
use relative::Adjustment;
use std::fmt::Write;
use std::ops::{
    Bound::{Excluded, Included},
    Deref, DerefMut, RangeBounds,
};
use std::str::FromStr;
use std::sync::Arc;

const PAGE: usize = 64;
const MAX_BODY: usize = 8100; // room for OK, revision, and line framing in 8 KiB
const _: () = assert!(ATTRIBUTES.len() * 2 <= u128::BITS as usize);

#[derive(Clone, Copy, PartialEq)]
pub(super) enum Source {
    Manual,
    Row(u16, u16),
    Cooked,
}

pub(super) trait Layer: Copy {
    const RELATIVE: bool;
    fn explicit(cue: &Cue) -> &Map<Key, Self>;
    fn preset(p: u16, delta: i32) -> Self;
}
impl Layer for Value {
    const RELATIVE: bool = false;
    fn explicit(cue: &Cue) -> &Look {
        &cue.values
    }
    fn preset(p: u16, delta: i32) -> Self {
        Self::Preset(p, delta)
    }
}
impl Layer for Adjustment {
    const RELATIVE: bool = true;
    fn explicit(cue: &Cue) -> &relative::Changes {
        &cue.adjustments
    }
    fn preset(p: u16, delta: i32) -> Self {
        Self::Preset(p, delta)
    }
}

/// Issuing any mutable reference invalidates all snapshots of this table.
/// The token is shared only with live playbacks, never persisted. Using
/// allocation identity also detects replacement by an independently rebuilt
/// show even when the sequence, cue and revision numbers coincide.
pub(super) struct Table<K, V> {
    rows: Map<K, V>,
    token: Arc<()>,
}
impl<K, V> Default for Table<K, V> {
    fn default() -> Self {
        Self {
            rows: Map::new(),
            token: Arc::new(()),
        }
    }
}
impl<K, V> Deref for Table<K, V> {
    type Target = Map<K, V>;
    fn deref(&self) -> &Self::Target {
        &self.rows
    }
}
impl<K, V> DerefMut for Table<K, V> {
    fn deref_mut(&mut self) -> &mut Self::Target {
        Arc::make_mut(&mut self.token);
        &mut self.rows
    }
}
impl<'a, K, V> IntoIterator for &'a Table<K, V> {
    type Item = (&'a K, &'a V);
    type IntoIter = std::collections::btree_map::Iter<'a, K, V>;
    fn into_iter(self) -> Self::IntoIter {
        self.rows.iter()
    }
}
impl<'a, K, V> IntoIterator for &'a mut Table<K, V> {
    type Item = (&'a K, &'a mut V);
    type IntoIter = std::collections::btree_map::IterMut<'a, K, V>;
    fn into_iter(self) -> Self::IntoIter {
        self.deref_mut().iter_mut()
    }
}

pub(super) struct Inputs {
    cues: Arc<()>,
    groups: Arc<()>,
    relative: bool,
}

impl mixer::Sequence {
    pub(super) fn inputs(&self, groups: &Table<u16, Vec<u16>>, relative: bool) -> Option<Inputs> {
        (!self.isolated).then(|| Inputs {
            cues: self.cues.token.clone(),
            groups: groups.token.clone(),
            relative,
        })
    }

    // The tracked target of the last GO is the result of all assignments
    // up to that cue. Reuse only the symbolic values, never samples, times,
    // fades, preset resolutions, priorities, masters or programmer levels.
    fn prefix(
        &self,
        n: CueNumber,
        groups: &Table<u16, Vec<u16>>,
        relative: bool,
    ) -> Option<&mixer::Playback> {
        let live = self.live.as_ref()?;
        let mark = live.inputs.as_ref()?;
        (!self.isolated
            && live.cue <= n
            && relative == mark.relative
            && Arc::ptr_eq(&mark.cues, &self.cues.token)
            && Arc::ptr_eq(&mark.groups, &groups.token))
        .then_some(live)
    }

    pub(super) fn launch_targets(
        &self,
        n: CueNumber,
        groups: &Table<u16, Vec<u16>>,
        relative: bool,
    ) -> (Look, relative::Changes) {
        let Some(live) = self.prefix(n, groups, relative) else {
            let offsets = if relative {
                self.tracked_changes(n, groups)
            } else {
                Map::new()
            };
            return (self.tracked(n, groups), offsets);
        };
        let mut values: Look = live.tracks.iter().map(|(&k, t)| (k, t.target)).collect();
        let mut offsets: relative::Changes =
            live.changes.iter().map(|(&k, t)| (k, t.target)).collect();
        for (&origin, cue) in self.cues.range((Excluded(live.cue), Included(n))) {
            apply::<Value>(origin, cue, groups, .., |_, k, v, _| {
                values.insert(k, v);
            });
            if relative {
                apply::<Adjustment>(origin, cue, groups, .., |_, k, v, _| {
                    offsets.insert(k, v);
                });
            }
        }
        (values, offsets)
    }

    // Monomorphized with the full range for playback. No extra map, expression
    // formatting or history scan when collecting targets for a GO or a BLOCK.
    pub(super) fn tracked_layer<L: Layer>(
        &self,
        n: CueNumber,
        groups: &Map<u16, Vec<u16>>,
    ) -> Map<Key, L> {
        let mut result = Map::new();
        self.visit_layer::<L>(n, groups, .., |_, k, v, _| {
            result.insert(k, v);
        });
        result
    }

    pub(super) fn visit_layer<L: Layer>(
        &self,
        n: CueNumber,
        groups: &Map<u16, Vec<u16>>,
        filter: impl RangeBounds<Key> + Clone,
        mut emit: impl FnMut(CueNumber, Key, L, Source),
    ) {
        let first = if self.isolated { n } else { CueNumber::MIN };
        for (&origin, cue) in self.cues.range(first..=n) {
            apply::<L>(origin, cue, groups, filter.clone(), &mut emit);
        }
    }
}

fn apply<L: Layer>(
    origin: CueNumber,
    cue: &Cue,
    groups: &Map<u16, Vec<u16>>,
    filter: impl RangeBounds<Key>,
    mut emit: impl FnMut(CueNumber, Key, L, Source),
) {
    cue.generated_layer(groups, L::RELATIVE, |k, p, d, source| {
        if filter.contains(&k) {
            emit(origin, k, L::preset(p, d), source);
        }
    });
    for (&k, &v) in L::explicit(cue).range(filter) {
        emit(origin, k, v, Source::Manual);
    }
}

#[derive(Clone, Copy, PartialEq)]
pub(super) enum Target {
    Absolute(Value),
    Relative(Adjustment),
}
impl Target {
    fn relative(self) -> bool {
        matches!(self, Self::Relative(_))
    }
    fn describe(self, engine: &Engine, out: &mut String) {
        // Dynamic targets must remain symbolic. Their phase can depend on
        // clocks and transport state that have no meaning in this report.
        match self {
            Self::Absolute(Value::Effect(_)) => out.push_str("PHASER@-"),
            Self::Absolute(Value::Pattern(n, ..)) | Self::Relative(Adjustment::Pattern(n, ..)) => {
                write!(out, "CYCLE{n}@-").unwrap();
            }
            Self::Absolute(Value::Level(v)) => write!(out, "{v}@{v}").unwrap(),
            Self::Relative(Adjustment::Fixed(v)) => write!(out, "{v}@{v}").unwrap(),
            Self::Absolute(v @ Value::Preset(p, d)) => {
                write!(out, "P{p}:{d}@{}", engine.resolve(v, 0, 0)).unwrap();
            }
            Self::Relative(v @ Adjustment::Preset(p, d)) => {
                write!(out, "P{p}:{d}@{}", engine.signed_value(v, 0, 0)).unwrap();
            }
        }
    }
}

#[derive(Clone, Copy)]
struct Entry {
    origin: CueNumber,
    source: Source,
    value: Target,
}

#[derive(Default)]
struct History {
    previous: Option<Entry>,
    current: Option<Entry>,
}

type Page = Map<(Key, bool), History>;

struct View<'a> {
    engine: &'a Engine,
    sequence: &'a mixer::Sequence,
    number: CueNumber,
    previous: Option<CueNumber>,
}

impl View<'_> {
    fn visit(&self, first: u16, last: u16, mut emit: impl FnMut(Key, Entry)) {
        let bounds = (first, "")..=(last, "\u{10ffff}");
        let mut resolve = |n| {
            self.sequence.visit_layer::<Value>(
                n,
                &self.engine.groups,
                bounds.clone(),
                |origin, k, v, source| {
                    emit(
                        k,
                        Entry {
                            origin,
                            source,
                            value: Target::Absolute(v),
                        },
                    );
                },
            );
            self.sequence.visit_layer::<Adjustment>(
                n,
                &self.engine.groups,
                bounds.clone(),
                |origin, k, v, source| {
                    emit(
                        k,
                        Entry {
                            origin,
                            source,
                            value: Target::Relative(v),
                        },
                    );
                },
            );
        };
        // With tracking on, the preceding cue is already included. With
        // tracking off, exactly one previous cue can contribute DROP rows.
        if let Some(previous) = self.previous.filter(|_| self.sequence.isolated) {
            resolve(previous);
        }
        resolve(self.number);
    }

    fn page(&self, first: u16, last: u16, start: usize) -> Result<(usize, Page)> {
        // All recorded values and recipe groups have passed patch validation.
        // A wide query over a small patch need not reserve the full ID space.
        let mut fixtures = self.engine.patch.range(first..=last);
        let Some((&first, _)) = fixtures.next() else {
            return Ok((0, Page::new()));
        };
        let last = fixtures.next_back().map_or(first, |(&id, _)| id);
        // Count unique keys first. One u128 per requested fixture covers both
        // layers of every catalog attribute (at most 1 MiB for the whole rig).
        // The resolver only overwrites assignments, never erases a key.
        let mut attributes = [""; ATTRIBUTES.len()];
        attributes.copy_from_slice(ATTRIBUTES);
        attributes.sort_unstable();
        let mut masks = vec![0u128; usize::from(last - first) + 1];
        let mut unknown = false;
        self.visit(first, last, |(id, attr), entry| {
            let Ok(position) = attributes.binary_search(&attr) else {
                unknown = true;
                return;
            };
            let bit = position * 2 + usize::from(entry.value.relative());
            masks[usize::from(id - first)] |= 1u128 << bit;
        });
        if unknown {
            return Err("attribut de suivi inconnu".into());
        }
        let mut page = Page::new();
        let mut total = 0;
        for (id, mut mask) in (first..=last).zip(masks) {
            let mut skip = start.saturating_sub(total);
            let count = mask.count_ones() as usize;
            total += count;
            if count <= skip || page.len() == PAGE {
                continue;
            }
            while mask != 0 && page.len() < PAGE {
                let bit = mask.trailing_zeros() as usize;
                mask &= mask - 1;
                if skip == 0 {
                    page.insert(
                        ((id, attributes[bit / 2]), bit % 2 != 0),
                        History::default(),
                    );
                } else {
                    skip -= 1;
                }
            }
        }
        // Resolve only the requested page. Remember the two winners separately
        // so replacing an earlier row in this cue cannot create a false block.
        if let (Some(&((lo, _), _)), Some(&((hi, _), _))) =
            (page.keys().next(), page.keys().next_back())
        {
            self.visit(lo, hi, |k, entry| {
                if let Some(history) = page.get_mut(&(k, entry.value.relative())) {
                    if entry.origin == self.number {
                        history.current = Some(entry);
                    } else {
                        history.previous = Some(entry);
                    }
                }
            });
        }
        Ok((total, page))
    }

    fn write_row(&self, out: &mut String, key: Key, history: History) -> Result<()> {
        let (winner, status) = match (history.previous, history.current) {
            (Some(p), Some(c))
                if !self.sequence.isolated && c.source == Source::Manual && p.value == c.value =>
            {
                (c, "BLOCK")
            }
            (_, Some(c)) => (c, "LOCAL"),
            (Some(p), None) if self.sequence.isolated => (p, "DROP"),
            (Some(p), None) => (p, "TRACK"),
            (None, None) => return Err("origine de tracking introuvable".into()),
        };
        let layer = if winner.value.relative() {
            "REL"
        } else {
            "ABS"
        };
        write!(
            out,
            " {}@{}@{layer}@{status}@{}@",
            key.0, key.1, winner.origin
        )
        .unwrap();
        match winner.source {
            Source::Manual => out.push_str("MANUAL@-@-@"),
            Source::Row(row, group) => write!(out, "ROW@{row}@{group}@").unwrap(),
            Source::Cooked => out.push_str("COOKED@-@-@"),
        }
        winner.value.describe(self.engine, out);
        if history.current.is_none() && self.sequence.isolated {
            out.push_str("@0@-@-@-");
        } else {
            let cue = &self.sequence.cues[&self.number];
            let part = cue.parts_by_key.get(&key).copied().unwrap_or(0);
            let (fade, delay, source) = cue.timing(key);
            write!(out, "@{part}@{fade}@{delay}@{source}").unwrap();
        }
        Ok(())
    }
}

fn decimal<T: FromStr>(text: &str, error: &str) -> Result<T> {
    if text.is_empty() || text.len() > 20 || !text.bytes().all(|b| b.is_ascii_digit()) {
        return Err(error.to_string());
    }
    text.parse().map_err(|_| error.to_string())
}
fn positive(text: &str) -> Result<u16> {
    let error = "identifiant 1..65535 attendu";
    let value = decimal(text, error)?;
    if value == 0 {
        return Err(error.into());
    }
    Ok(value)
}
fn name(raw: &str) -> &str {
    if raw.is_empty() {
        "-"
    } else {
        raw
    }
}

impl Engine {
    /// Inspect stable editorial data only. Tokens include the uppercase verb.
    pub fn tracking_view(&self, words: &[&str]) -> Result<String> {
        let tag = words
            .get(5)
            .ok_or("TRACKVIEW séquence:cue premier dernier début requête")?;
        let tag: u64 = decimal(tag, "TRACKVIEW numéro de requête invalide")?;
        let prefix = format!("TRACKVIEW #{tag}");
        self.describe_tracking(words, &prefix)
            .map_err(|err| format!("{prefix} {err}"))
    }

    fn describe_tracking(&self, words: &[&str], prefix: &str) -> Result<String> {
        let ["TRACKVIEW", addr, first, last, start, _] = words else {
            return Err("syntaxe de suivi invalide".into());
        };
        let (sid, n) = addr
            .split_once(':')
            .ok_or("adresse séquence:cue attendue")?;
        let (sid, number) = (positive(sid)?, CueNumber::parse_with(n, positive)?);
        let (first, last) = (positive(first)?, positive(last)?);
        if last < first {
            return Err("plage d’appareils inversée".into());
        }
        let start: u32 = decimal(start, "début de page invalide")?;
        let sequence = self.mixer.sequences.get(&sid).ok_or("séquence absente")?;
        let cue = sequence.cues.get(&number).ok_or("cue absente")?;
        let previous = sequence.cues.range(..number).next_back().map(|(&n, _)| n);
        let view = View {
            engine: self,
            sequence,
            number,
            previous,
        };
        let (total, entries) = view.page(first, last, start as usize)?;
        let tracking = if sequence.isolated { "OFF" } else { "ON" };
        let prior = previous.map_or_else(|| "-".into(), |n| n.to_string());
        let mut out = format!(
            "{prefix} cue={sid}:{number} first={first} last={last} tracking={tracking} previous={prior} seqname={} cuename={} fade={} delay={} start={start} total={total}",
            name(&sequence.name), name(&cue.name), cue.fade, cue.delay,
        );
        for ((key, _), history) in entries {
            view.write_row(&mut out, key, history)?;
        }
        if out.len() > MAX_BODY {
            return Err("page de suivi trop longue".into());
        }
        Ok(out)
    }
}
