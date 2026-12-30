//! The active subset controls capture only. Rendering, clock inheritance
//! and preset references continue to see all programmed values.
use super::*;
use std::borrow::Cow;

pub(super) struct Layer<T> {
    values: Map<Key, T>,
    // Sparse, journal-derived provenance of redirected direct links. It
    // travels with this layer through blind swaps and staged RGB recalls.
    migrated: Map<Key, preset_refs::Generation>,
    // None is the original and common case, with every key active. Clearing
    // activity only allocates a set as individual entries are touched again.
    active: Option<BTreeSet<Key>>,
}

impl<T> Default for Layer<T> {
    fn default() -> Self {
        Self {
            values: Map::new(),
            migrated: Map::new(),
            active: None,
        }
    }
}

impl<T> std::ops::Deref for Layer<T> {
    type Target = Map<Key, T>;

    fn deref(&self) -> &Self::Target {
        &self.values
    }
}

impl<T> Layer<T> {
    pub(super) fn insert(&mut self, key: Key, value: T)
    where
        T: Copy + PartialEq,
    {
        let previous = self.values.insert(key, value);
        if !self.migrated.is_empty() && previous != Some(value) {
            self.migrated.remove(&key);
        }
        if let Some(active) = &mut self.active {
            active.insert(key);
            if active.len() == self.values.len() {
                self.active = None;
            }
        }
    }

    pub(super) fn remove(&mut self, key: &Key) {
        self.values.remove(key);
        self.migrated.remove(key);
        if let Some(active) = &mut self.active {
            active.remove(key);
            if active.len() == self.values.len() {
                self.active = None;
            }
        }
    }

    pub(super) fn clear(&mut self) {
        self.values.clear();
        self.migrated.clear();
        self.active = None;
    }

    // Adjust the parameters of an existing assignment in place. Inactive
    // values must not be reactivated as they would be by insert().
    pub(super) fn assigned_mut(&mut self, key: &Key, active_only: bool) -> Option<&mut T> {
        if active_only && self.active.as_ref().is_some_and(|keys| !keys.contains(key)) {
            return None;
        }
        self.values.get_mut(key)
    }

    pub(super) fn direct_links(
        &mut self,
        mut visit: impl FnMut(u16, &mut T) -> Option<preset_refs::Generation>,
    ) {
        for (&key, value) in &mut self.values {
            if let Some(origin) = visit(key.0, value) {
                self.migrated.entry(key).or_insert(origin);
            }
        }
    }

    pub(super) fn migrated(&self, key: Key) -> Option<preset_refs::Generation> {
        self.migrated.get(&key).copied()
    }

    // A reference redirection replaces a preset ID without activating a key.
    pub(super) fn links(&mut self) -> &mut Map<Key, T> {
        &mut self.values
    }

    // A preset gesture on one fixture must not clone the entire active map.
    pub(super) fn active_for(&self, id: u16) -> impl Iterator<Item = (&'static str, &T)> {
        self.values
            .range((id, "")..)
            .take_while(move |(key, _)| key.0 == id)
            .filter(|(key, _)| self.active.as_ref().is_none_or(|keys| keys.contains(*key)))
            .map(|(key, value)| (key.1, value))
    }

    pub(super) fn marker(&self, key: &Key) -> u8 {
        if !self.values.contains_key(key) {
            0
        } else if self.active.as_ref().is_some_and(|set| !set.contains(key)) {
            2
        } else {
            1
        }
    }

    pub(super) fn active_count(&self) -> usize {
        self.active
            .as_ref()
            .map_or(self.values.len(), BTreeSet::len)
    }

    fn deactivate(&mut self) {
        self.active = (!self.values.is_empty()).then(BTreeSet::new);
    }
}

impl<T: Copy> Layer<T> {
    pub(super) fn capturable(&self) -> Cow<'_, Map<Key, T>> {
        match &self.active {
            None => Cow::Borrowed(&self.values),
            Some(keys) => Cow::Owned(keys.iter().map(|&key| (key, self.values[&key])).collect()),
        }
    }
}

pub(super) fn capture(
    abs: &Layer<Value>,
    rel: &Layer<relative::Adjustment>,
) -> Result<(Look, relative::Changes)> {
    if abs.is_empty() && rel.is_empty() {
        return Err("programmer vide".into());
    }
    if abs.active_count() + rel.active_count() == 0 {
        return Err("aucune valeur active dans le programmeur".into());
    }
    Ok((abs.capturable().into_owned(), rel.capturable().into_owned()))
}

enum Clear {
    Selection,
    Active,
    All,
    Empty,
}

impl Clear {
    fn label(self) -> &'static str {
        match self {
            Self::Selection => "SELECTION",
            Self::Active => "ACTIVE",
            Self::All => "ALL",
            Self::Empty => "EMPTY",
        }
    }
}

impl Engine {
    fn next_clear(&self) -> Clear {
        if !self.selection.is_empty() {
            Clear::Selection
        } else if self.programmer.active_count() + self.layers.programmer.active_count() != 0 {
            Clear::Active
        } else if !self.programmer.is_empty()
            || !self.layers.programmer.is_empty()
            || (!self.blind && !self.offsets.is_empty())
        {
            Clear::All
        } else {
            Clear::Empty
        }
    }

    pub(super) fn clear_label(&self) -> &'static str {
        self.next_clear().label()
    }

    pub(super) fn program_activity(&self) -> String {
        let absolute = self.programmer.active_count();
        let relative = self.layers.programmer.active_count();
        let inactive = self.programmer.len() + self.layers.programmer.len() - absolute - relative;
        format!(
            "PROGRAMMER ACTIVE blind={} selection={} absolute={absolute} relative={relative} inactive={inactive} next={}",
            u8::from(self.blind), self.selection.len(), self.next_clear().label()
        )
    }

    pub(super) fn clear_program(&mut self, op: Option<&str>) -> Result<()> {
        let action = match op {
            Some("STEP") => self.next_clear(),
            Some("ACTIVE") => Clear::Active,
            None => Clear::All,
            _ => return Err("CLEAR, CLEAR STEP ou CLEAR ACTIVE attendu".into()),
        };
        match action {
            Clear::Active => {
                if self.programmer.active_count() + self.layers.programmer.active_count() == 0 {
                    return Err("aucune valeur active dans le programmeur".into());
                }
                self.programmer.deactivate();
                self.layers.programmer.deactivate();
                return Ok(());
            }
            Clear::Empty => return Err("programmeur déjà vide".into()),
            Clear::All => {
                self.program_times[usize::from(self.blind)].clear();
                self.programmer.clear();
                self.layers.programmer.clear();
                if !self.blind {
                    self.cancel_moment();
                    self.program_moves.clear();
                    self.paired_free.clear();
                    self.effect_start.clear();
                    self.layers.effect_start.clear();
                    self.offsets.clear();
                }
            }
            Clear::Selection => {}
        }
        self.forget_individual();
        self.selection.clear();
        self.grid = grid::Grid::default();
        Ok(())
    }

    pub(super) fn add_dimmer(&mut self, raw: &str, now: u64) -> Result<()> {
        let delta = offset(raw)?;
        self.check_selection("DIM")?;
        // The command must replay identically without a live playback. Do
        // not silently replace a linked preset, a moving source or a blank.
        for &i in &self.selection {
            if !matches!(self.programmer.get(&(i, "DIM")), Some(Value::Level(_))) {
                return Err(format!("projecteur {i}, saisir d’abord un DIM absolu fixe"));
            }
        }
        for index in 0..self.selection.len() {
            let key = (self.selection[index], "DIM");
            if let Value::Level(level) = self.programmer[&key] {
                self.write_absolute(key, Value::Level(relative::add(level, delta)), now);
            }
        }
        Ok(())
    }
}
