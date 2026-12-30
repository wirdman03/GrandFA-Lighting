//! Point editing never evaluates the transport. Validate an overlay of at
//! most 128 touched keys, including collisions with points outside the view.
use super::{CueNumber, Timeline};
use std::{collections::BTreeMap, fmt::Write};

type Result<T> = std::result::Result<T, String>;
type Track<T> = BTreeMap<u16, BTreeMap<u64, T>>;
const PAGE: usize = 256;
const MAX_STEPS: usize = 128;

#[derive(Clone, Copy, Eq, Ord, PartialEq, PartialOrd)]
struct Key {
    at: u64,
    seq: u16,
    level: bool,
}
#[derive(Clone, Copy, Eq, Ord, PartialEq, PartialOrd)]
enum Point {
    Cue(CueNumber),
    Level(u16),
}

impl std::fmt::Display for Point {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Cue(n) => std::fmt::Display::fmt(n, f),
            Self::Level(n) => std::fmt::Display::fmt(n, f),
        }
    }
}

#[derive(Clone, Copy)]
enum Change {
    Insert(Point),
    Remove(Option<Point>),
}

fn decimal<T: std::str::FromStr>(raw: &str) -> Result<T> {
    if raw.is_empty() || raw.len() > 20 || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err("nombre décimal attendu".into());
    }
    raw.parse().map_err(|_| "nombre hors limites".into())
}

fn number(raw: &str) -> Result<u16> {
    match decimal(raw)? {
        0 => Err("identifiant nul".into()),
        v => Ok(v),
    }
}

fn parse(raw: &str) -> Result<(Key, Change)> {
    let parts: Vec<_> = raw.split_ascii_whitespace().collect();
    match parts.as_slice() {
        [verb @ ("ADD" | "DELETE"), ms, address] => {
            let (seq, cue) = address.split_once(':').ok_or("séquence:cue attendue")?;
            let key = Key {
                at: decimal(ms)?,
                seq: number(seq)?,
                level: false,
            };
            let cue = Point::Cue(CueNumber::parse_with(cue, number)?);
            Ok((
                key,
                if *verb == "ADD" {
                    Change::Insert(cue)
                } else {
                    Change::Remove(Some(cue))
                },
            ))
        }
        ["LEVEL", ms, seq, value] => {
            let key = Key {
                at: decimal(ms)?,
                seq: number(seq)?,
                level: true,
            };
            Ok((
                key,
                if *value == "OFF" {
                    Change::Remove(None)
                } else {
                    Change::Insert(Point::Level(decimal(value)?))
                },
            ))
        }
        _ => Err("opération temporelle invalide".into()),
    }
}

impl Key {
    fn current(self, timeline: &Timeline) -> Option<Point> {
        if self.level {
            timeline
                .levels
                .get(&self.seq)?
                .get(&self.at)
                .copied()
                .map(Point::Level)
        } else {
            timeline
                .tracks
                .get(&self.seq)?
                .get(&self.at)
                .copied()
                .map(Point::Cue)
        }
    }

    fn publish<T>(self, track: &mut Track<T>, value: Option<T>) {
        if let Some(value) = value {
            track.entry(self.seq).or_default().insert(self.at, value);
        } else if let Some(points) = track.get_mut(&self.seq) {
            points.remove(&self.at);
            if points.is_empty() {
                track.remove(&self.seq);
            }
        }
    }

    fn write(self, change: Change, out: &mut String) {
        let Self { at, seq, .. } = self;
        match change {
            Change::Insert(v) if self.level => write!(out, "LEVEL {at} {seq} {v}"),
            Change::Insert(v) => write!(out, "ADD {at} {seq}:{v}"),
            Change::Remove(Some(v)) => write!(out, "DELETE {at} {seq}:{v}"),
            Change::Remove(None) => write!(out, "LEVEL {at} {seq} OFF"),
        }
        .unwrap();
    }
}

impl Timeline {
    pub(crate) fn edit_points(
        &mut self,
        raw: &str,
        known: impl Fn(u16, Option<CueNumber>) -> bool,
    ) -> Result<String> {
        if raw.len() > 4096 || !raw.bytes().all(|b| b.is_ascii_graphic() || b == b' ') {
            return Err("lot temporel trop long ou multiligne".into());
        }
        let mut changes = BTreeMap::new();
        let mut canonical = String::from("TCSET ");
        for (i, step) in raw.split(';').enumerate() {
            if i >= MAX_STEPS {
                return Err("128 opérations au maximum".into());
            }
            let (key, change) = parse(step).map_err(|e| format!("opération {} · {e}", i + 1))?;
            let value = changes.entry(key).or_insert_with(|| key.current(self));
            match change {
                Change::Insert(v) => {
                    if value.is_some() {
                        return Err(format!(
                            "collision à {} ms sur la séquence {}",
                            key.at, key.seq
                        ));
                    }
                    if !known(
                        key.seq,
                        match v {
                            Point::Cue(n) => Some(n),
                            Point::Level(_) => None,
                        },
                    ) {
                        return Err("séquence ou cue absente".into());
                    }
                    *value = Some(v);
                }
                Change::Remove(expected) => {
                    if value.is_none() || (expected.is_some() && expected != *value) {
                        return Err(format!("repère absent ou modifié à {} ms", key.at));
                    }
                    *value = None;
                }
            }
            if i > 0 {
                canonical.push_str(" ; ");
            }
            key.write(change, &mut canonical);
        }
        if canonical.len() > 4096 {
            return Err("lot temporel normalisé trop long".into());
        }
        if changes.iter().all(|(k, v)| k.current(self) == *v) {
            return Err("aucun point modifié".into());
        }
        for (key, value) in changes {
            match value {
                Some(Point::Cue(n)) => key.publish(&mut self.tracks, Some(n)),
                Some(Point::Level(v)) => key.publish(&mut self.levels, Some(v)),
                None if key.level => key.publish(&mut self.levels, None),
                None => key.publish(&mut self.tracks, None),
            }
        }
        Ok(canonical)
    }
}

/// An immutable sorted index, prepared on the editor thread for one
/// revision, reused for other pages and filters of the same timeline.
pub struct Index(Vec<(Key, Point)>);
impl From<&Timeline> for Index {
    fn from(timeline: &Timeline) -> Self {
        let mut points = Vec::new();
        for (&seq, track) in &timeline.tracks {
            for (&at, &n) in track {
                points.push((
                    Key {
                        at,
                        seq,
                        level: false,
                    },
                    Point::Cue(n),
                ));
            }
        }
        for (&seq, track) in &timeline.levels {
            for (&at, &v) in track {
                points.push((
                    Key {
                        at,
                        seq,
                        level: true,
                    },
                    Point::Level(v),
                ));
            }
        }
        points.sort_unstable();
        Self(points)
    }
}
impl Index {
    pub fn page(&self, seq: u16, from: u64, offset: u64) -> Result<(usize, String)> {
        let offset = usize::try_from(offset).map_err(|_| "page hors limites")?;
        let start = self.0.partition_point(|(k, _)| k.at < from);
        let slice = &self.0[start..];
        let matches = |(k, _): &&(Key, Point)| seq == 0 || k.seq == seq;
        let total = if seq == 0 {
            slice.len()
        } else {
            slice.iter().filter(matches).count()
        };
        if offset % PAGE != 0 || (offset > 0 && offset >= total) {
            return Err("page de repères inexistante".into());
        }
        let mut out = String::new();
        for (key, value) in slice.iter().filter(matches).skip(offset).take(PAGE) {
            if !out.is_empty() {
                out.push(',');
            }
            let sep = if key.level { '=' } else { ':' };
            write!(out, "{}@{}{sep}{value}", key.at, key.seq).unwrap();
        }
        if out.is_empty() {
            out.push('-');
        }
        Ok((total, out))
    }
}
