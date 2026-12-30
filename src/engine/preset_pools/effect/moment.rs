//! A bounded overlay for one pass. The detached editor does all parsing,
//! allocation, ordered selection and profile checks. On the frame boundary
//! there is just a time stamp and a box exchange. It neither records a start
//! time in the show nor restores an obsolete snapshot at the end.
use super::*;

struct Lane {
    column: Option<usize>,
    angle: u16,
}

pub struct Moment {
    slot: u16,
    duration: u64,
    since: Option<u64>,
    clock: Clock,
    axes: Vec<Pattern>,
    lanes: Map<Key, Lane>,
}

impl Moment {
    fn elapsed(&self, now: u64) -> Option<u64> {
        now.checked_sub(self.since?).filter(|&t| t < self.duration)
    }
}

impl Engine {
    /// Returns None for persistent cycles, whose recall goes through the
    /// ordinary, replayable programming journal.
    pub fn prepare_moment(&self, slot: u16) -> Result<Option<Box<Moment>>> {
        if !self.pool_effects.get(&slot).is_some_and(Effect::finite) {
            return Ok(None);
        }
        let Run {
            card,
            distribution,
            targets,
        } = self.selected_effect(slot)?;
        if self.program_muted {
            return Err("quitter Blind avant de lancer un effet temporaire".into());
        }
        let axes = distribution
            .programs
            .iter()
            .map(|text| pattern(text))
            .collect::<Result<Vec<_>>>()?;
        let mut lanes = Map::new();
        for (rank, (fid, extras)) in targets.into_iter().enumerate() {
            let (_, phase) = card.assignment(&distribution, rank);
            for (i, &axis) in card.attrs.iter().enumerate() {
                lanes.insert(
                    (fid, axis),
                    Lane {
                        column: Some(i),
                        angle: phase.angle,
                    },
                );
            }
            for (bit, axis) in EXTRA.into_iter().enumerate() {
                if extras & (1 << bit) != 0 {
                    lanes.insert(
                        (fid, axis),
                        Lane {
                            column: None,
                            angle: 0,
                        },
                    );
                }
            }
        }
        Ok(Some(Box::new(Moment {
            slot,
            duration: u64::from(card.period),
            since: None,
            clock: Clock::parse("FREE")?,
            axes,
            lanes,
        })))
    }

    /// The request carries the revision of the exact snapshot that produced
    /// next. Return the previous allocation to the editor for destruction.
    pub fn start_moment(&mut self, mut next: Box<Moment>, now: u64) -> Option<Box<Moment>> {
        next.since = Some(now);
        self.moment.replace(next)
    }

    pub(crate) fn stage_moment_transfer(&mut self) {
        self.keep_moment = true;
    }

    pub(in crate::engine) fn inherit_moment(&mut self, old: &mut Engine, now: u64) {
        // An adjacent catalogue edit can change or remove the E slot. The
        // active copy owns its axes and must still end at its original time.
        // Cold loads, undo, redo and a new recall never acquire this flag.
        if std::mem::take(&mut self.keep_moment) && old.has_moment(now) {
            std::mem::swap(&mut self.moment, &mut old.moment);
        }
    }

    pub(in crate::engine) fn cancel_moment(&mut self) {
        if let Some(item) = &mut self.moment {
            item.since = None;
        }
    }

    pub(in crate::engine) fn cancel_moment_on(&mut self, key: Key) {
        if let Some(item) = &mut self.moment {
            if item.since.is_some() && item.lanes.contains_key(&key) {
                item.since = None;
            }
        }
    }

    pub(in crate::engine) fn has_moment(&self, now: u64) -> bool {
        !self.program_muted && self.moment.as_ref().and_then(|m| m.elapsed(now)).is_some()
    }

    pub(in crate::engine) fn moment_level(&self, key: Key, now: u64) -> Option<(u16, u16)> {
        let item = self.moment.as_ref()?;
        let elapsed = item.elapsed(now)?;
        if self.program_muted {
            return None;
        }
        let lane = item.lanes.get(&key)?;
        let value = lane.column.map_or(0, |column| {
            item.axes[column].sample(hold::ticks(elapsed), lane.angle, item.clock, None)
        });
        Some((item.slot, value.clamp(0, 65535) as u16))
    }
}
