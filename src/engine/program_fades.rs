//! Volatile programmer envelopes. The layer and its preset links always
//! contain the requested target, including during a delay or a fade.
use super::*;
use relative::Adjustment;

#[derive(Clone, Copy, Default)]
struct Fade {
    start: u64,
    delay: u32,
    span: u32,
    from: i32,
}
impl Fade {
    fn end(self) -> u64 {
        self.start
            .saturating_add(u64::from(self.delay) + u64::from(self.span))
    }

    fn moving(self, now: u64) -> bool {
        now.saturating_sub(self.start) < u64::from(self.delay) + u64::from(self.span)
    }

    fn value(self, target: i32, now: u64) -> i32 {
        let elapsed = now.saturating_sub(self.start);
        let Some(local) = elapsed.checked_sub(u64::from(self.delay)) else {
            return self.from;
        };
        relative::lerp(self.from, target, local, u64::from(self.span))
    }
}

#[derive(Default)]
pub(super) struct Lane {
    ramps: Map<Key, Fade>,
    // An upper bound on expiry. A partial edit need not rescan unrelated
    // fixtures. A saturated end can still have an unfinished ramp at MAX.
    last: u64,
}

impl Lane {
    /// Reserved on the journal owner, never on the publisher. The complete
    /// resulting layer also has room for unrelated live fades to survive.
    pub(super) fn prepare(layer: &Look) -> Self {
        Self {
            ramps: layer.keys().map(|&k| (k, Fade::default())).collect(),
            last: 0,
        }
    }

    fn fill(&mut self, key: Key, fade: Option<Fade>) -> Result<()> {
        let slot = self
            .ramps
            .get_mut(&key)
            .ok_or("programmeur modifié, reprendre le rappel")?;
        *slot = fade.unwrap_or_default();
        if let Some(f) = fade {
            self.last = self.last.max(f.end());
        }
        Ok(())
    }

    fn set(&mut self, key: Key, fade: Option<Fade>) {
        if let Some(f) = fade {
            self.last = self.last.max(f.end());
            self.ramps.insert(key, f);
        } else if !self.ramps.is_empty() {
            self.ramps.remove(&key);
        }
    }

    fn quiet(&self, now: u64) -> bool {
        now > self.last || self.ramps.is_empty()
    }

    fn sample(&self, key: Key, now: u64, target: i32) -> i32 {
        if self.quiet(now) {
            return target;
        }
        self.ramps
            .get(&key)
            .map_or(target, |f| f.value(target, now))
    }
}

// First write to one attribute/layer in a staged command reserves 8 KiB.
// A bit is cheaper than duplicating the whole programmer or its Key list.
// Kept only between validation on the editor and publication on the engine.
#[derive(Default)]
struct Written(Map<(&'static str, bool), Vec<u64>>);

impl Written {
    fn note(&mut self, (id, attr): Key, relative: bool) {
        let bits = self
            .0
            .entry((attr, relative))
            .or_insert_with(|| vec![0; 1024]);
        bits[usize::from(id / 64)] |= 1 << (id % 64);
    }

    fn contains(&self, (id, attr): Key, relative: bool) -> bool {
        self.0
            .get(&(attr, relative))
            .is_some_and(|bits| bits[usize::from(id / 64)] & (1 << (id % 64)) != 0)
    }
}

#[derive(Default)]
pub(super) struct Moves {
    absolute: Lane,
    relative: Lane,
    writes: Option<Box<Written>>,
}

impl Moves {
    pub(super) fn clear(&mut self) {
        // A staged CLEAR may itself be followed by SELECT and SET.
        self.absolute = Lane::default();
        self.relative = Lane::default();
    }

    pub(super) fn quiet(&self, now: u64) -> bool {
        self.absolute.quiet(now) && self.relative.quiet(now)
    }

    pub(super) fn absolute_empty(&self) -> bool {
        self.absolute.ramps.is_empty()
    }

    pub(super) fn clear_key(&mut self, key: Key, relative: bool) {
        if relative {
            self.relative.set(key, None);
        } else {
            self.absolute.set(key, None);
        }
    }

    // An atomic BATCH, palette publication, undo or redo swaps a fully
    // validated show. Compare the two direct layers before moving transport
    // or effects out of the old engine. Never start a fade on a cold load.
    pub(super) fn inherit(old: &mut Engine, next: &mut Engine, now: u64) -> Self {
        // Retire the temporary write set with the old engine on the editor.
        // Nothing is attached to the published engine or replayed from disk.
        old.program_moves.writes = next.program_moves.writes.take();
        let mut out = Self::default();
        let master = old.time_masters.program_ms();
        let past = &old.program_moves;
        if master.is_none() && past.absolute.quiet(now) && past.relative.quiet(now) {
            return out;
        }
        // OFF leaves earlier envelopes running until an explicit entry.
        // An operator may repeat the same target to cut its current ramp.
        let cut = |key, relative| {
            master.is_none()
                && past
                    .writes
                    .as_ref()
                    .is_some_and(|w| w.contains(key, relative))
        };
        let abs = next.live_programmer();
        let rel = next.direct_changes();
        let old_abs = old.live_programmer();
        let old_rel = old.direct_changes();
        for (&key, value) in abs {
            if cut(key, false) {
                continue;
            }
            let keep = match (old_abs.get(&key), value) {
                (Some(&Value::Preset(a, d)), &Value::Preset(b, e)) if d == e => {
                    next.keeps_link(old, key, false, a, b, d)
                }
                (previous, _) => previous == Some(value),
            };
            let moving = if keep {
                past.absolute
                    .ramps
                    .get(&key)
                    .copied()
                    .filter(|f| f.moving(now))
            } else {
                master.and_then(|ms| {
                    next.new_fade(key, now, ms, || {
                        if patch::has_attribute(&old.patch, key) {
                            old.origin(key, false, false, now)
                        } else {
                            i32::from(next.home(key))
                        }
                    })
                })
            };
            if moving.is_some() {
                out.absolute.set(key, moving);
            }
        }
        for (&key, value) in rel {
            if cut(key, true) {
                continue;
            }
            let keep = match (old_rel.get(&key), value) {
                (Some(&Adjustment::Preset(a, d)), &Adjustment::Preset(b, e)) if d == e => {
                    next.keeps_link(old, key, true, a, b, d)
                }
                (previous, _) => previous == Some(value),
            };
            let moving = if keep {
                past.relative
                    .ramps
                    .get(&key)
                    .copied()
                    .filter(|f| f.moving(now))
            } else {
                master.and_then(|ms| {
                    next.new_fade(key, now, ms, || {
                        if patch::has_attribute(&old.patch, key) {
                            old.origin(key, true, abs.contains_key(&key), now)
                        } else {
                            0
                        }
                    })
                })
            };
            if moving.is_some() {
                out.relative.set(key, moving);
            }
        }
        out
    }
}

impl Engine {
    pub(crate) fn stage_program_writes(&mut self) {
        if !self.blind {
            self.program_moves.writes = Some(Box::default());
        }
    }

    fn new_fade(&self, key: Key, now: u64, ms: u16, from: impl FnOnce() -> i32) -> Option<Fade> {
        let timing = self.program_times[0].get(&key).copied().unwrap_or_default();
        let span = timing.fade.unwrap_or(u32::from(ms));
        let delay = timing.delay.unwrap_or(0);
        (span != 0 || delay != 0).then(|| Fade {
            start: now,
            delay,
            span,
            from: from(),
        })
    }

    fn origin(&self, key: Key, relative: bool, acquiring_abs: bool, now: u64) -> i32 {
        let absolute = self.live_programmer().get(&key);
        if relative {
            // Retarget a hidden ramp from its current sample, not the cue
            // below it. Muting is only a gate at the output of these lanes.
            if let Some(&change) = self.direct_changes().get(&key) {
                return self.direct_delta(key, change, now);
            }
            if acquiring_abs || absolute.is_some() {
                return 0;
            }
        } else if let Some(&value) = absolute {
            return i32::from(self.direct_level(key, value, now));
        }
        self.under_programmer(key, now, relative, self.direct_changes().contains_key(&key))
    }

    pub(super) fn direct_level(&self, key: Key, value: Value, now: u64) -> u16 {
        let target = self.program_level(key, value, now, false);
        if self.audition.stepping() && matches!(value, Value::Effect(_) | Value::Pattern(..)) {
            return target;
        }
        self.program_moves
            .absolute
            .sample(key, now, i32::from(target)) as u16
    }

    pub(super) fn direct_delta(&self, key: Key, value: Adjustment, now: u64) -> i32 {
        let target = self.program_delta(key, value, now, false);
        if self.audition.stepping() && matches!(value, Adjustment::Pattern(..)) {
            return target;
        }
        self.program_moves.relative.sample(key, now, target)
    }

    fn absolute_fade(&self, key: Key, value: Value, now: u64) -> Option<Fade> {
        let ms = self.time_masters.program_ms()?;
        if matches!(value, Value::Level(_) | Value::Preset(..))
            && self.programmer.get(&key) == Some(&value)
        {
            return self
                .program_moves
                .absolute
                .ramps
                .get(&key)
                .copied()
                .filter(|f| f.moving(now));
        }
        self.new_fade(key, now, ms, || self.origin(key, false, false, now))
    }

    /// Fill preallocated slots from the live signal at the instant the
    /// recall is accepted, then retire the old lane with the old programmer.
    pub(super) fn install_color_fades(
        &mut self,
        lane: &mut Lane,
        keys: impl Iterator<Item = (Key, Value)>,
        now: u64,
    ) -> Result<()> {
        let active = &self.program_moves.absolute;
        if !active.quiet(now) {
            for (&key, &fade) in &active.ramps {
                if fade.moving(now) {
                    lane.fill(key, Some(fade))?;
                }
            }
        }
        for (key, value) in keys {
            lane.fill(key, self.absolute_fade(key, value, now))?;
        }
        std::mem::swap(&mut self.program_moves.absolute, lane);
        Ok(())
    }

    pub(super) fn write_absolute(&mut self, key: Key, value: Value, now: u64) {
        if !self.blind {
            self.cancel_moment_on(key);
            if let Some(written) = &mut self.program_moves.writes {
                written.note(key, false);
            }
            let slide = self.absolute_fade(key, value, now);
            self.program_moves.absolute.set(key, slide);
        }
        self.programmer.insert(key, value);
    }

    pub(super) fn write_relative(&mut self, key: Key, value: Adjustment, now: u64, origin: u64) {
        if !self.blind {
            if let Some(written) = &mut self.program_moves.writes {
                written.note(key, true);
            }
            let master = self.time_masters.program_ms();
            let duplicate = master.is_some()
                && !matches!(value, Adjustment::Pattern(..))
                && self.layers.programmer.get(&key) == Some(&value);
            if !duplicate {
                let slide = master.and_then(|ms| {
                    self.new_fade(key, now, ms, || self.origin(key, true, false, now))
                });
                self.program_moves.relative.set(key, slide);
            }
        }
        self.layers.put(key, value, (!self.blind).then_some(origin));
    }
}
