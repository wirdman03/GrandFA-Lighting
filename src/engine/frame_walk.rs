//! Merge the immutable playback tracks with the patch in Key order.
//! All cursors and channel permutations expire at the end of the frame.
use super::*;
use crate::profiles::{Channel, Profile, ATTRIBUTES};
use mixer::{Sequence, Track};
use priority::{Candidate, Vote};
use std::{
    cmp::Reverse,
    collections::{btree_map::Iter, BinaryHeap},
};

const INLINE: usize = 8;

struct Voice<'a> {
    sid: u16,
    seq: &'a Sequence,
    local: u128,
    order: u64,
    dim_gain: u16,
    weight: u16,
    head: Option<(&'a Key, &'a Track)>,
    tail: Iter<'a, Key, Track>,
}

impl<'a> Voice<'a> {
    fn take(&mut self, k: Key) -> Option<&'a Track> {
        while let Some((&at, track)) = self.head {
            if at == k {
                self.head = self.tail.next();
                return Some(track);
            }
            if at > k {
                break;
            }
            self.head = self.tail.next();
        }
        None
    }
}

// On sparse shows most voices have no absolute track at all on a given
// fixture. Process just the voices at this ID, still in sequence order.
// Both buffers are reserved once for the whole frame.
struct Sparse {
    queue: BinaryHeap<Reverse<(u16, usize)>>,
    selected: Vec<usize>,
}

impl Sparse {
    fn build(voices: &[Option<Voice<'_>>]) -> Option<Self> {
        let mut queue = BinaryHeap::new();
        let mut selected = Vec::new();
        queue.try_reserve_exact(voices.len()).ok()?;
        selected.try_reserve_exact(voices.len()).ok()?;
        for (slot, cursor) in voices.iter().enumerate() {
            let (key, _) = cursor.as_ref()?.head?;
            queue.push(Reverse((key.0, slot)));
        }
        Some(Self { queue, selected })
    }

    fn select(&mut self, id: u16, voices: &mut [Option<Voice<'_>>]) {
        for slot in self.selected.drain(..) {
            if let Some((key, _)) = voices[slot].as_ref().unwrap().head {
                self.queue.push(Reverse((key.0, slot)));
            }
        }
        while let Some(&Reverse((next, slot))) = self.queue.peek() {
            if next > id {
                break;
            }
            self.queue.pop();
            if next == id {
                self.selected.push(slot);
                continue;
            }
            // An unpatched or virtual key need not have a physical visit.
            // Re-queue even an exact match to keep the original slot order.
            let v = voices[slot].as_mut().unwrap();
            while v.head.is_some_and(|(k, _)| k.0 < id) {
                v.head = v.tail.next();
            }
            if let Some((key, _)) = v.head {
                self.queue.push(Reverse((key.0, slot)));
            }
        }
    }
}

pub(super) enum Sample {
    Direct(u16),
    Mixed(Candidate),
}

pub(super) struct Walk<'a, 'b> {
    direct: bool,
    sparse: Option<Sparse>,
    // For a handful of tracks, a lower bound skips whole runs of idle IDs.
    next: Option<u16>,
    at_home: bool,
    winners: Option<&'b [usize]>,
    voices: &'b mut [Option<Voice<'a>>],
    // Consecutive fixtures with the same immutable profile have the same
    // permutation. Never reuse that permutation across a command or frame.
    profile: &'a str,
    sorted: [Channel; ATTRIBUTES.len()],
}

// Keep the first eight cursors on the stack. For larger shows reserve a
// single contiguous table, bounded by the number of u16 sequence IDs.
// If the reservation cannot be satisfied, use individual lookups.
pub(super) fn with_walk<'a, T>(
    engine: &'a Engine,
    now: u64,
    render: impl FnOnce(Option<Walk<'a, '_>>) -> T,
) -> T {
    let mut active = engine.mixer.sequences.iter().filter_map(|(&sid, seq)| {
        let p = seq.live.as_ref()?;
        let mut tail = p.tracks.iter();
        let head = Some(tail.next()?);
        Some(Voice {
            sid,
            seq,
            head,
            tail,
            local: p.clock.position(now),
            order: p.order,
            dim_gain: engine.dim_gain(sid, seq, now),
            weight: engine.sequence_weight(sid, seq, now),
        })
    });
    let mut small: [_; INLINE] = std::array::from_fn(|_| active.next());
    let mut ranks = [0; INLINE];
    let mut wide = Vec::new();
    let mut order = Vec::new();
    let direct = engine.playbacks_only(now);
    let mut sparse = None;
    let (voices, sort): (&mut [_], &mut [_]) = if let Some(next) = active.next() {
        let count = engine
            .mixer
            .sequences
            .values()
            .filter(|s| s.live.as_ref().is_some_and(|p| !p.tracks.is_empty()))
            .count();
        if wide.try_reserve_exact(count).is_err() {
            return render(None);
        }
        wide.extend(small);
        wide.push(Some(next));
        wide.extend(active.map(Some));
        let tracks = wide
            .iter()
            .flatten()
            .map(|v| 1 + v.tail.len() as u64)
            .sum::<u64>();
        if tracks * 4 <= count as u64 * engine.patch.len() as u64 {
            sparse = Sparse::build(&wide);
        }
        if direct && sparse.is_none() {
            if order.try_reserve_exact(count).is_err() {
                return render(None);
            }
            order.resize(count, 0);
        }
        (&mut wide, &mut order)
    } else {
        let count = small.iter().position(Option::is_none).unwrap_or(INLINE);
        (&mut small[..count], &mut ranks)
    };
    let winners = if direct && sparse.is_none() {
        non_dim_order(voices, sort)
    } else {
        None
    };
    let next = (!voices.is_empty()
        && voices.len() <= INLINE
        && voices
            .iter()
            .flatten()
            .map(|v| 1 + v.tail.len())
            .sum::<usize>()
            <= engine.patch.len() / 2)
        .then_some(0);
    render(Some(Walk {
        direct,
        next,
        at_home: voices.is_empty(),
        sparse,
        winners,
        voices,
        profile: "",
        sorted: [Channel {
            name: "",
            coarse: 0,
            fine: None,
        }; ATTRIBUTES.len()],
    }))
}

impl<'a> Walk<'a, '_> {
    pub(super) fn order(&mut self, id: u16, profile: &'a Profile) {
        if let Some(s) = &mut self.sparse {
            s.select(id, self.voices);
            self.at_home = s.selected.is_empty();
        } else if let Some(next) = &mut self.next {
            if *next < id {
                *next = self
                    .voices
                    .iter()
                    .flatten()
                    .filter_map(|v| v.head.map(|(key, _)| key.0))
                    .min()
                    .unwrap_or(u16::MAX);
            }
            self.at_home = id < *next;
        }
        if self.profile != profile.token() {
            self.profile = profile.token();
            // Profile::parse accepts each member of ATTRIBUTES at most once.
            let row = &mut self.sorted[..profile.channels().len()];
            row.copy_from_slice(profile.channels());
            row.sort_unstable_by_key(|c| c.name);
        }
    }

    pub(super) fn sample(
        &mut self,
        engine: &Engine,
        id: u16,
        idx: usize,
        now: u64,
    ) -> (Channel, Sample) {
        let channel = self.sorted[idx];
        let k = (id, channel.name);
        if self.at_home {
            let home = engine.home(k);
            let sample = if self.direct {
                Sample::Direct(home)
            } else {
                Sample::Mixed(Candidate::home(home))
            };
            return (channel, sample);
        }
        if let Some(order) = self.winners {
            if k.1 != "DIM" {
                for &slot in order {
                    let voice = self.voices[slot].as_mut().unwrap();
                    let Some(track) = voice.take(k) else { continue };
                    if let Some(level) = engine.sample_track(track, voice.local, now, u16::MAX) {
                        return (channel, Sample::Direct(level));
                    }
                }
                return (channel, Sample::Direct(engine.home(k)));
            }
        }
        let mut vote = Vote::new(engine.home(k));
        let mut push = |v: &mut Voice<'_>| {
            let Some(track) = v.take(k) else {
                return;
            };
            let gain = if k.1 == "DIM" { v.dim_gain } else { 65535 };
            if let Some(value) = engine.sample_track(track, v.local, now, gain) {
                vote.push(
                    v.seq
                        .nominee(v.sid, v.order, k, false, v.weight, i32::from(value)),
                );
            }
        };
        if let Some(s) = &self.sparse {
            for &slot in &s.selected {
                push(self.voices[slot].as_mut().unwrap());
            }
        } else {
            for slot in self.voices.iter_mut() {
                let Some(v) = slot else { break };
                push(v);
            }
        }
        let total = vote.finish();
        let sample = if self.direct {
            Sample::Direct(total.value as u16)
        } else {
            Sample::Mixed(total)
        };
        (channel, sample)
    }
}

// Walk strongest first for full LTP weights. A missing or delayed track
// lets the next voice through. A skipped voice catches up in Voice::take.
// Partial Soft LTP still needs the complete vote in launch order.
fn non_dim_order<'t>(voices: &[Option<Voice<'_>>], order: &'t mut [usize]) -> Option<&'t [usize]> {
    let mut count = 0;
    for (slot, voice) in voices.iter().enumerate() {
        let Some(v) = voice else { break };
        if v.weight == 0 || v.seq.non_dim_rank(v.order) == (0, 0, 0) {
            continue;
        }
        if v.weight != u16::MAX {
            return None;
        }
        order[count] = slot;
        count += 1;
    }
    order[..count].sort_unstable_by_key(|&slot| {
        let v = voices[slot].as_ref().unwrap();
        (Reverse(v.seq.non_dim_rank(v.order)), slot)
    });
    Some(&order[..count])
}

#[cfg(test)]
mod tests;
