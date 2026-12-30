//! One uniquely identified gesture per cue. All preparation and journal
//! validation happen away from the render loop.
use super::{location, number, Bindings, Engine, Map, Result, Row};
use std::{collections::BTreeSet, fmt::Write};

struct Update {
    identity: u64,
    previous: Bindings,
    slot: u8,
    next: Row,
}

pub struct Remap {
    ports: [u16; 2],
    updates: Map<super::CueAddress, Update>,
    record: String,
    used: bool,
}

impl Remap {
    pub fn ports(&self) -> [u16; 2] {
        self.ports
    }
    pub fn record(&self) -> &str {
        &self.record
    }
    pub fn count(&self) -> usize {
        self.updates.len()
    }
}

pub struct Plan {
    pub ports: [u16; 2],
    pub batch: Option<Remap>,
    header: String,
    rows: String,
    changed: usize,
}

impl Plan {
    pub fn report(&self, armed: bool) -> String {
        let state = if armed {
            "ARMED"
        } else if self.batch.is_none() {
            "INVALID"
        } else {
            "READY"
        };
        format!(
            "{} state={state} changed={}{}",
            self.header, self.changed, self.rows
        )
    }
}

impl Row {
    fn route(port: &str, kind: &str, channel: &str, key: &str) -> Result<Self> {
        // Validate all routing fields with the same grammar as MCSET.
        if kind == "PC" {
            Self::parse(&[port, kind, channel, key])
        } else {
            Self::parse(&[port, kind, channel, key, "1"])
        }
    }

    fn same_route(self, other: Self) -> bool {
        self.output == other.output && self.message[..2] == other.message[..2]
    }
}

impl Engine {
    pub fn prepare_midi_remap(&self, args: &[&str]) -> Result<Plan> {
        let [port, kind, ch, key, dest, channel, target, cues @ ..] = args else {
            return Err("source, destination et cues attendues".into());
        };
        if !(1..=64).contains(&cues.len()) {
            return Err("1 à 64 cues attendues".into());
        }
        let source = Row::route(port, kind, ch, key)?;
        let to = Row::route(dest, kind, channel, target)?;
        if source.same_route(to) {
            return Err("liaisons identiques".into());
        }
        let ports = [source.output, to.output];
        let mut updates = Map::new();
        let mut steps = vec![];
        let mut rows = String::new();
        let mut seen = BTreeSet::new();
        for raw in cues {
            let addr = location(raw)?;
            if !seen.insert(addr) {
                return Err("cue en double".into());
            }
            let Some(cue) = self
                .mixer
                .sequences
                .get(&addr.0)
                .and_then(|s| s.cues.get(&addr.1))
            else {
                write!(rows, " {raw}@MISSING@0@0").unwrap();
                continue;
            };
            let bindings = &cue.midi;
            let mut matches = bindings.0.iter().filter(|(_, r)| r.same_route(source));
            let Some((&slot, row)) = matches.next() else {
                write!(rows, " {raw}@ABSENT@0@0").unwrap();
                continue;
            };
            if matches.next().is_some() {
                write!(rows, " {raw}@MULTIPLE@0@0").unwrap();
                continue;
            }
            let value = row.message[2];
            let mut next = to;
            next.message[2] = value;
            let mut candidate = bindings.clone();
            candidate.0.insert(slot, next);
            let status = if bindings.0.values().any(|r| r.same_route(to)) {
                "COLLISION"
            } else if candidate.group(next.output).is_err() {
                "LIMIT"
            } else {
                let mut line = format!("MCSET {raw} {slot} {dest} {kind} {channel} {target}");
                if *kind != "PC" {
                    write!(line, " {value}").unwrap();
                }
                steps.push(line);
                updates.insert(
                    addr,
                    Update {
                        identity: cue.identity,
                        previous: bindings.clone(),
                        slot,
                        next,
                    },
                );
                "CHANGE"
            };
            write!(rows, " {raw}@{status}@{slot}@{value}").unwrap();
        }
        let changed = updates.len();
        let body = steps.join(" ; ");
        if body.len() > 4096 {
            return Err("lot MIDI trop long".into());
        }
        let batch = (changed == cues.len()).then(|| Remap {
            ports,
            updates,
            record: format!("BATCH {body}"),
            used: false,
        });
        Ok(Plan {
            ports,
            batch,
            header: format!("kind={kind} from={port}:{ch}:{key} to={dest}:{channel}:{target}"),
            rows,
            changed,
        })
    }

    pub fn install_midi_remap(&mut self, batch: &mut Remap) -> Result<()> {
        if std::mem::replace(&mut batch.used, true) {
            return Err("lot MIDI déjà présenté".into());
        }
        // Compare every row before writing the first one, including the
        // other ranks which determined capacity and collision checks.
        for (&(s, n), update) in &batch.updates {
            let cue = self
                .mixer
                .sequences
                .get(&s)
                .and_then(|seq| seq.cues.get(&n))
                .ok_or("cue MIDI absente")?;
            if cue.identity != update.identity || cue.midi.0 != update.previous.0 {
                return Err("cue MIDI modifiée".into());
            }
        }
        for (&(s, n), update) in &batch.updates {
            let seq = self.mixer.sequences.get_mut(&s).unwrap();
            let cue = seq.cues.get_mut(&n).unwrap();
            *cue.midi.0.get_mut(&update.slot).unwrap() = update.next;
        }
        Ok(())
    }

    // Derive a single proposed route from the first existing rank. Require
    // exact regeneration of the entire record, including all original values.
    pub(crate) fn replay_midi_remap(&mut self, body: &str) -> Result<String> {
        if body.len() > 4096 {
            return Err("lot MIDI trop long".into());
        }
        let steps = body.split(" ; ").take(65).collect::<Vec<_>>();
        if steps.len() > 64 {
            return Err("plus de 64 cues MIDI".into());
        }
        let first = steps[0].split_ascii_whitespace().collect::<Vec<_>>();
        let ["MCSET", raw, rank, dest, kind, channel, target, ..] = first.as_slice() else {
            return Err("lot MIDI incomplet".into());
        };
        let (s, n) = location(raw)?;
        let rank = number(rank, 1, 16)? as u8;
        let row = self
            .mixer
            .sequences
            .get(&s)
            .and_then(|seq| seq.cues.get(&n))
            .and_then(|cue| cue.midi.0.get(&rank))
            .ok_or("rang MIDI absent")?;
        let port = row.output.to_string();
        let ch = ((row.message[0] & 15) + 1).to_string();
        let key = row.message[1].to_string();
        let mut args = vec![port.as_str(), *kind, &ch, &key, *dest, *channel, *target];
        for step in steps {
            args.push(
                step.split_ascii_whitespace()
                    .nth(1)
                    .ok_or("cue MIDI absente")?,
            );
        }
        let mut batch = self
            .prepare_midi_remap(&args)?
            .batch
            .ok_or("lot MIDI incompatible")?;
        if batch.record.strip_prefix("BATCH ") != Some(body) {
            return Err("lot MIDI non canonique".into());
        }
        self.install_midi_remap(&mut batch)?;
        Ok(batch.record)
    }
}
