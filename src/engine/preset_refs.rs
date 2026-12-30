//! Stored and currently running references to a global preset.
//! Deletion generations are reconstructed from the journal, never from GO.
mod batch;
use super::*;
use relative::Adjustment;
use std::fmt::Write;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Generation {
    id: u16,
    removed_before: usize,
}

/// A slot in a vector represents the life of one number until its removal.
/// None means deletion, Some is the destination alive at that particular edit.
#[derive(Default)]
pub(super) struct Removals {
    log: Map<u16, Vec<Option<Generation>>>,
    // Unlike RELINK to another object, MOVE creates a vacant destination
    // for the very same preset. A fresh GO there must also survive Undo.
    moved_from: Map<Generation, Generation>,
    pool_deletions: usize,
}

/// Only tracks that actually migrate need an origin. Positions and offsets
/// are left intact. A new GO gets an empty map, even when it tracks old cues.
#[derive(Default)]
pub(super) struct Origins(Map<(Key, bool), Generation>);

impl Removals {
    fn current(&self, id: u16) -> Generation {
        Generation {
            id,
            removed_before: self.log.get(&id).map_or(0, Vec::len),
        }
    }

    fn identity(&self, number: Generation) -> Generation {
        self.moved_from.get(&number).copied().unwrap_or(number)
    }

    fn origin(&self, origins: &Origins, key: (Key, bool), id: u16) -> Generation {
        self.identity(
            origins
                .0
                .get(&key)
                .copied()
                .unwrap_or_else(|| self.current(id)),
        )
    }

    fn record(&mut self, from: u16, to: Option<u16>) {
        let destination = to.map(|id| self.current(id));
        self.log.entry(from).or_default().push(destination);
    }

    /// Each edge points strictly forward in edit order, even if a number is
    /// reused. The log within one engine only grows. Undo constructs a separate
    /// engine, so compressing a chain here never changes an earlier edition.
    fn resolve(&mut self, start: Generation) -> Option<Generation> {
        let mut end = start;
        loop {
            let entries = self.log.get(&end.id).map_or(&[][..], Vec::as_slice);
            if entries.len() == end.removed_before {
                break;
            }
            // A newer incarnation than this restored show is also an orphan.
            end = (*entries.get(end.removed_before)?)?;
        }
        let mut cursor = start;
        while cursor != end {
            let edge = self
                .log
                .get_mut(&cursor.id)?
                .get_mut(cursor.removed_before)?;
            cursor = edge.replace(end)?;
        }
        Some(end)
    }

    /// Called only at engine replacement. No generation lookup is needed by
    /// the renderer, which continues to read the effective preset directly.
    pub(super) fn inherit(&mut self, old: &Self, play: &mut mixer::Playback) -> bool {
        if self.log.is_empty() && old.log.is_empty() {
            return true;
        }
        let mut migrate = |key, id: &mut u16| {
            let origin = old.origin(&play.origins, key, *id);
            let Some(destination) = self.resolve(origin) else {
                return false;
            };
            if destination != origin {
                play.origins.0.insert(key, origin);
            } else {
                play.origins.0.remove(&key);
            }
            *id = destination.id;
            true
        };
        play.tracks
            .iter_mut()
            .all(|(&key, track)| match &mut track.target {
                Value::Preset(id, _) => migrate((key, false), id),
                _ => true,
            })
            && play
                .changes
                .iter_mut()
                .all(|(&key, change)| match &mut change.target {
                    Adjustment::Preset(id, _) => migrate((key, true), id),
                    _ => true,
                })
    }
}

#[derive(Clone, Copy)]
enum Source {
    Direct,
    Blind,
    Palette,
    Manual(u16, CueNumber),
    Row(u16, CueNumber, u16),
    Cooked(u16, CueNumber),
    Live(u16, CueNumber),
}

impl Source {
    fn write(self, out: &mut String, item: u16, offset: i32) {
        match self {
            Self::Direct => write!(out, "DIRECT@-@{item}@{offset}"),
            Self::Blind => write!(out, "BLIND@-@{item}@{offset}"),
            Self::Palette => write!(out, "PALETTE@-@{item}@{offset}"),
            Self::Manual(s, c) => write!(out, "MANUAL@{s}:{c}@{item}@{offset}"),
            Self::Row(s, c, group) => write!(out, "ROW@{s}:{c}@{item}:{group}@{offset}"),
            Self::Cooked(s, c) => write!(out, "COOKED@{s}:{c}@{item}@{offset}"),
            Self::Live(s, c) => write!(out, "LIVE@{s}:{c}@{item}@{offset}"),
        }
        .unwrap();
    }
}

#[derive(Clone, Copy)]
pub(super) struct Preset {
    pub(super) relative: bool,
    pub(super) attr: &'static str,
    pub(super) value: i32,
}

/// One traversal defines exactly the same references for inspection and
/// editing, including masked rows and independently cooked declarations.
struct References {
    source: Generation,
    relative: bool,
    replace: Option<u16>,
    total: u64,
    live: u64,
    start: Option<u64>,
    page: String,
}

struct Redirect {
    source: Generation,
    target: u16,
}

impl Visitor for References {
    fn wants(&self, relative: bool) -> bool {
        relative == self.relative
    }

    fn inspect(&mut self, at: Source, item: u16, id: u16, offset: i32) -> Option<Redirect> {
        if id != self.source.id {
            return None;
        }
        if self
            .start
            .is_some_and(|i| self.total >= i && self.total - i < 64)
        {
            self.page.push(' ');
            at.write(&mut self.page, item, offset);
        }
        self.total += 1;
        self.live += u64::from(matches!(at, Source::Live(..)));
        self.replace.map(|target| Redirect {
            source: self.source,
            target,
        })
    }
}

/// Every reader and writer visits the same links. A request can inspect any
/// number of IDs in one walk. Only a prevalidated writer returns redirects.
trait Visitor {
    fn wants(&self, relative: bool) -> bool;
    fn inspect(&mut self, at: Source, item: u16, id: u16, offset: i32) -> Option<Redirect>;

    fn visit(
        &mut self,
        source: Source,
        item: u16,
        id: &mut u16,
        offset: i32,
    ) -> Option<Generation> {
        let r = self.inspect(source, item, *id, offset)?;
        *id = r.target;
        Some(r.source)
    }

    fn manual(&mut self, source: Source, abs: &mut Look, rel: &mut relative::Changes) {
        if self.wants(false) {
            for (&(item, _), value) in abs {
                if let Value::Preset(id, offset) = value {
                    self.visit(source, item, id, *offset);
                }
            }
        }
        if self.wants(true) {
            for (&(item, _), value) in rel {
                if let Adjustment::Preset(id, offset) = value {
                    self.visit(source, item, id, *offset);
                }
            }
        }
    }

    fn playback(&mut self, source: Source, play: &mut mixer::Playback) {
        let (absolute, relative) = (self.wants(false), self.wants(true));
        let mut track = |key: Key, id: &mut u16, offset, rel| {
            if let Some(r) = self.inspect(source, key.0, *id, offset) {
                play.origins.0.entry((key, rel)).or_insert(r.source);
                *id = r.target;
            }
        };
        if absolute {
            for (&key, value) in &mut play.tracks {
                if let Value::Preset(id, offset) = &mut value.target {
                    track(key, id, *offset, false);
                }
            }
        }
        if relative {
            for (&key, change) in &mut play.changes {
                if let Adjustment::Preset(id, offset) = &mut change.target {
                    track(key, id, *offset, true);
                }
            }
        }
    }

    fn walk(&mut self, engine: &mut Engine) {
        let (direct, blind, rel, other) = if engine.blind {
            (
                &mut engine.other_programmer,
                &mut engine.programmer,
                &mut engine.layers.other,
                &mut engine.layers.programmer,
            )
        } else {
            (
                &mut engine.programmer,
                &mut engine.other_programmer,
                &mut engine.layers.programmer,
                &mut engine.layers.other,
            )
        };
        if self.wants(false) {
            direct.direct_links(|item, value| match value {
                Value::Preset(id, d) => self.visit(Source::Direct, item, id, *d),
                _ => None,
            });
        }
        if self.wants(true) {
            rel.direct_links(|item, value| match value {
                Adjustment::Preset(id, d) => self.visit(Source::Direct, item, id, *d),
                _ => None,
            });
        }
        self.manual(Source::Blind, blind.links(), other.links());
        // A nested palette refers to another palette, never a duplicate of
        // its direct links. Only physical preset references are edited here.
        for (&palette, members) in &mut engine.palettes {
            let mut links = members
                .iter_mut()
                .filter_map(|member| match member {
                    palettes::Member::Preset(id, delta) => Some((id, *delta)),
                    palettes::Member::Nested(_) => None,
                })
                .collect::<Vec<_>>();
            links.sort_unstable_by_key(|(id, _)| **id);
            for (id, delta) in links {
                if self.wants(engine.layers.presets.contains_key(id)) {
                    self.visit(Source::Palette, palette, id, delta);
                }
            }
        }
        for (&sid, seq) in &mut engine.mixer.sequences {
            for (&cid, cue) in &mut seq.cues {
                self.manual(
                    Source::Manual(sid, cid),
                    &mut cue.values,
                    &mut cue.adjustments,
                );
                for (&line, row) in &mut cue.recipes {
                    if self.wants(row.relative) {
                        self.visit(
                            Source::Row(sid, cid, row.group),
                            line,
                            &mut row.preset,
                            row.delta,
                        );
                    }
                }
                if let Some(cooked) = &mut cue.cooked {
                    for (&((item, _), rel), (p, delta)) in &mut cooked.0 {
                        if self.wants(rel) {
                            self.visit(Source::Cooked(sid, cid), item, p, *delta);
                        }
                    }
                }
            }
        }
        for (&sid, seq) in &mut engine.mixer.sequences {
            if let Some(play) = &mut seq.live {
                self.playback(Source::Live(sid, play.cue), play);
            }
        }
    }
}

fn decimal<T: std::str::FromStr>(word: &str) -> Result<T> {
    if word.is_empty() || !word.bytes().all(|b| b.is_ascii_digit()) {
        return Err("entier décimal attendu".into());
    }
    word.parse().map_err(|_| "entier hors limites".into())
}

fn preset_id(s: &str) -> Result<u16> {
    match decimal(s)? {
        0 => Err("numéro de preset nul".into()),
        n => Ok(n),
    }
}

impl Engine {
    fn direct_origin(&self, key: Key, relative: bool) -> Option<Generation> {
        match (relative, self.blind) {
            (false, false) => self.programmer.migrated(key),
            (false, true) => self.other_programmer.migrated(key),
            (true, false) => self.layers.programmer.migrated(key),
            (true, true) => self.layers.other.migrated(key),
        }
    }

    // Same slot: a definition update retargets the existing envelope.
    // Different slots: only an actual redirection to the same effective
    // level can carry it. A fresh USE is a different operation even if a
    // grouped Undo crosses the removal and recreation of the same number.
    pub(super) fn keeps_link(
        &self,
        old: &Self,
        key: Key,
        relative: bool,
        from: u16,
        to: u16,
        delta: i32,
    ) -> bool {
        let before = old.layers.removals.current(from);
        let after = self.layers.removals.current(to);
        if before == after {
            return true;
        }
        if old
            .layers
            .removals
            .identity(old.direct_origin(key, relative).unwrap_or(before))
            != self
                .layers
                .removals
                .identity(self.direct_origin(key, relative).unwrap_or(after))
        {
            return false;
        }
        if relative {
            self.signed_value(Adjustment::Preset(to, delta), 0, 0)
                == old.signed_value(Adjustment::Preset(from, delta), 0, 0)
        } else {
            self.resolve(Value::Preset(to, delta), 0, 0)
                == old.resolve(Value::Preset(from, delta), 0, 0)
        }
    }

    pub(super) fn preset_info(&self, id: u16) -> Result<Preset> {
        if let Some(&(attr, value)) = self.presets.get(&id) {
            return Ok(Preset {
                relative: false,
                attr,
                value: value.into(),
            });
        }
        self.require_static_slot(id)?;
        let &(attr, value) = self.layers.presets.get(&id).ok_or("preset absent")?;
        Ok(Preset {
            relative: true,
            attr,
            value,
        })
    }

    fn references(
        &mut self,
        id: u16,
        relative: bool,
        start: Option<u64>,
        replace: Option<u16>,
    ) -> References {
        let mut refs = References {
            source: self.layers.removals.current(id),
            relative,
            replace,
            total: 0,
            live: 0,
            start,
            page: String::new(),
        };
        refs.walk(self);
        refs
    }

    fn reference_page(&mut self, tag: u64, raw: &str, start: &str) -> Result<String> {
        let id = preset_id(raw)?;
        let preset = self.preset_info(id)?;
        let start = decimal(start)?;
        let refs = self.references(id, preset.relative, Some(start), None);
        let kind = if preset.relative { "REL" } else { "ABS" };
        Ok(format!(
            "REFS #{tag} id={id} kind={kind} attr={} value={} blind={} start={start} total={} live={}{}",
            preset.attr, preset.value, u8::from(self.blind), refs.total, refs.live, refs.page
        ))
    }

    pub(super) fn change_pool_preset(
        &mut self,
        id: u16,
        destination: Option<u16>,
        remove: bool,
    ) -> Result<()> {
        let Some(dest) = destination else {
            self.remove_preset(id, None)?;
            self.layers.removals.pool_deletions += 1;
            return Ok(());
        };
        if let Some(&entry) = self.presets.get(&id) {
            self.presets.insert(dest, entry);
        } else {
            self.layers.presets.insert(dest, self.layers.presets[&id]);
        }
        if remove {
            let removals = &self.layers.removals;
            let origin = removals.identity(removals.current(id));
            self.remove_preset(id, Some(dest))?;
            let removals = &mut self.layers.removals;
            let new = removals.current(dest);
            removals.moved_from.insert(new, origin);
        }
        Ok(())
    }

    /// An already launched cue may still play a removed preset after UPDATE.
    /// Grouped Undo can also remove a copy that has since been played. Resolve
    /// the actual launch origins exactly like inherit(), before touching Live.
    pub(super) fn check_pool_deletions(&mut self, live: &Self) -> Result<()> {
        let from = &live.layers.removals;
        let next = &mut self.layers.removals;
        if self.pool_edits >= live.pool_edits && next.pool_deletions <= from.pool_deletions {
            return Ok(());
        }
        for (&sid, sequence) in &live.mixer.sequences {
            let Some(play) = &sequence.live else { continue };
            // Grouped Undo may cross the first materialization of an M.
            // Losing it would silently retire the entire running sequence.
            if !live.pool_patterns.is_empty() && self.patterns.len() < live.patterns.len() {
                let absolute = play.tracks.values().find_map(|t| match t.target {
                    Value::Pattern(id, _, _) if !self.patterns.contains_key(&id) => Some(id),
                    _ => None,
                });
                if let Some(id) = absolute.or_else(|| {
                    play.changes.values().find_map(|t| match t.target {
                        Adjustment::Pattern(id, _, _) if !self.patterns.contains_key(&id) => {
                            Some(id)
                        }
                        _ => None,
                    })
                }) {
                    return Err(format!(
                        "motif M{id} encore utilisé en lecture par {sid}:{}",
                        play.cue
                    ));
                }
            }
            let abs = play.tracks.iter().filter_map(|(&key, t)| match t.target {
                Value::Preset(id, _) => Some((key, false, id)),
                _ => None,
            });
            let rel = play.changes.iter().filter_map(|(&key, t)| match t.target {
                Adjustment::Preset(id, _) => Some((key, true, id)),
                _ => None,
            });
            for (key, relative, id) in abs.chain(rel) {
                let origin = from.origin(&play.origins, (key, relative), id);
                let valid = next.resolve(origin).is_some_and(|dst| {
                    if relative {
                        self.layers
                            .presets
                            .get(&dst.id)
                            .is_some_and(|p| p.0 == key.1)
                    } else {
                        self.presets.get(&dst.id).is_some_and(|p| p.0 == key.1)
                    }
                });
                if !valid {
                    return Err(format!(
                        "preset {id} encore utilisé en lecture par {sid}:{}",
                        play.cue
                    ));
                }
            }
        }
        Ok(())
    }

    fn remove_preset(&mut self, id: u16, replacement: Option<u16>) -> Result<String> {
        if self.blind {
            return Err("suppression de preset réservée au direct".into());
        }
        let preset = self.preset_info(id)?;
        let action = if let Some(other) = replacement {
            if id == other {
                return Err("le remplaçant doit être distinct".into());
            }
            let next = self
                .preset_info(other)
                .map_err(|_| "preset remplaçant absent")?;
            if preset.relative != next.relative || preset.attr != next.attr {
                return Err("le remplaçant doit avoir le même type et le même attribut".into());
            }
            format!("UNPRESET {id} RELINK {other}")
        } else {
            format!("UNPRESET {id}")
        };
        // A plain deletion scans without mutation. With RELINK all fallible
        // validation has already completed before the first link is changed.
        let refs = self.references(id, preset.relative, None, replacement);
        if replacement.is_none() && refs.total != 0 {
            return Err(format!(
                "preset utilisé par {} {} dont {} en lecture, choisir RELINK",
                refs.total,
                if refs.total == 1 { "lien" } else { "liens" },
                refs.live
            ));
        }
        self.pool_names.remove(&(preset_pools::Bank::Preset, id));
        self.layers.removals.record(id, replacement);
        if preset.relative {
            self.layers.presets.remove(&id);
        } else {
            self.presets.remove(&id);
        }
        Ok(action)
    }

    pub(super) fn preset_refs(&mut self, words: &[&str]) -> Result<String> {
        match words {
            ["REFS", raw, start, tag] => {
                let n = decimal::<u64>(tag).map_err(|_| "REFS #0 numéro de requête incorrect")?;
                self.reference_page(n, raw, start)
                    .map_err(|e| format!("REFS #{n} {e}"))
            }
            ["UNPRESET", raw] => self.remove_preset(preset_id(raw)?, None),
            ["UNPRESET", raw, "RELINK", to] => {
                self.remove_preset(preset_id(raw)?, Some(preset_id(to)?))
            }
            ["REFS", ..] => Err("REFS #0 numéro début requête".into()),
            _ => Err("UNPRESET numéro [RELINK remplaçant]".into()),
        }
    }
}
