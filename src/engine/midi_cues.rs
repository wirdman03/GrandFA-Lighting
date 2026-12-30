//! Programmed MIDI gestures. Device handles, destinations and permission
//! to emit never enter a fixture, cue, journal, standby or undo snapshot.
use super::{maps::location, CueAddress, CueNumber, Engine, Map, Result};
use crate::midi_native::{valid_cue_group, MAX_CUE_MESSAGES};
use std::fmt::Write;

mod remap;
pub use remap::{Plan, Remap};

#[derive(Clone, Copy, PartialEq, Eq)]
struct Row {
    output: u16,
    message: [u8; 3],
}

#[derive(Default, Clone)]
pub(super) struct Bindings(Map<u8, Row>);

pub struct Group {
    messages: [[u8; 3]; MAX_CUE_MESSAGES],
    used: usize,
}

impl Group {
    pub fn messages(&self) -> &[[u8; 3]] {
        &self.messages[..self.used]
    }
    fn add(&mut self, message: [u8; 3]) -> Result<()> {
        let slot = self
            .messages
            .get_mut(self.used)
            .ok_or("seize messages par sortie et cue, une note compte pour deux")?;
        *slot = message;
        self.used += 1;
        Ok(())
    }
    // Fixed-width, unambiguous triplets, including the zero program padding.
    pub fn token(&self) -> String {
        let mut result = String::with_capacity(self.used * 6);
        for byte in self.messages().iter().flatten() {
            write!(result, "{byte:02X}").unwrap();
        }
        result
    }
}

fn number(s: &str, first: u16, last: u16) -> Result<u16> {
    s.parse::<u16>()
        .ok()
        .filter(|n| (first..=last).contains(n) && s == n.to_string())
        .ok_or_else(|| format!("nombre attendu de {first} à {last}"))
}

impl Row {
    fn parse(words: &[&str]) -> Result<Self> {
        let [port, kind, channel, target, extra @ ..] = words else {
            return Err("sortie, message, canal et numéro attendus".into());
        };
        let output = number(port, 1, 65535)?;
        let channel = number(channel, 1, 16)? as u8 - 1;
        let target = number(target, 0, 127)? as u8;
        let message = match (*kind, extra) {
            ("NOTE", [speed]) => [0x90 | channel, target, number(speed, 1, 127)? as u8],
            ("CC", [value]) if target <= 119 => [0xB0 | channel, target, number(value, 0, 127)? as u8],
            ("PC", []) => [0xC0 | channel, target, 0],
            _ => return Err("attendu NOTE canal note vélocité, CC canal contrôle 0..119 valeur ou PC canal programme".into()),
        };
        Ok(Self { output, message })
    }
    fn write(self, result: &mut String, slot: u8) {
        let [status, key, value] = self.message;
        let channel = (status & 15) + 1;
        let op = match status >> 4 {
            9 => "NOTE",
            11 => "CC",
            _ => "PC",
        };
        write!(
            result,
            " {slot}@{}@{op}@{channel}@{key}@{value}",
            self.output
        )
        .unwrap();
    }
}

impl Bindings {
    fn group(&self, output: u16) -> Result<Group> {
        let mut group = Group {
            messages: [[0; 3]; MAX_CUE_MESSAGES],
            used: 0,
        };
        for row in self.0.values().filter(|r| r.output == output) {
            let [status, key, _] = row.message;
            group.add(row.message)?;
            if status >> 4 == 9 {
                group.add([status - 16, key, 0])?;
            }
        }
        if !valid_cue_group(group.messages()) {
            return Err("sortie sans groupe de messages valide".into());
        }
        Ok(group)
    }
}

impl Engine {
    pub fn midi_group(&self, key: (u16, u16), identity: u64, output: u16) -> Result<Group> {
        self.midi_group_exact((key.0, CueNumber::try_from(key.1)?), identity, output)
    }
    pub fn midi_group_exact(&self, key: CueAddress, identity: u64, output: u16) -> Result<Group> {
        let cue = self
            .mixer
            .sequences
            .get(&key.0)
            .and_then(|seq| seq.cues.get(&key.1))
            .filter(|cue| cue.identity == identity)
            .ok_or("cue MIDI absente ou remplacée")?;
        cue.midi.group(output)
    }

    /// Historical API exposes only active integer cues. Never dispatch a
    /// fractional target through that API. Use active_midi_cue_exact to play.
    pub fn active_midi_cue(&self, seq: u16) -> Option<(u16, u64)> {
        let (n, identity) = self.active_midi_cue_exact(seq)?;
        Some((n.integer()?, identity))
    }
    pub fn active_midi_cue_exact(&self, seq: u16) -> Option<(CueNumber, u64)> {
        let s = self.mixer.sequences.get(&seq)?;
        let n = s.live.as_ref()?.cue;
        let cue = s.cues.get(&n)?;
        (!cue.midi.0.is_empty()).then_some((n, cue.identity))
    }

    pub(super) fn midi_cue_command(&mut self, words: &[&str]) -> Result<String> {
        if let ["MCVIEW", raw, tag] = words {
            let tag = tag
                .parse::<u64>()
                .map_err(|_| "MCVIEW numéro de requête incorrect")?;
            let (seq, n) = location(raw).map_err(|e| format!("MCVIEW #{tag} {e}"))?;
            let cue = self.mixer.sequences.get(&seq).and_then(|s| s.cues.get(&n));
            let mut result = format!(
                "MCVIEW #{tag} cue={raw} exists={} identity={} total={}",
                u8::from(cue.is_some()),
                cue.map_or(0, |c| c.identity),
                cue.map_or(0, |c| c.midi.0.len())
            );
            if let Some(cue) = cue {
                for (&slot, row) in &cue.midi.0 {
                    row.write(&mut result, slot);
                }
            }
            return Ok(result);
        }
        let [op, raw, slot, fields @ ..] = words else {
            return Err("cue et rang MIDI attendus".into());
        };
        let (seq, n) = location(raw)?;
        let slot = number(slot, 1, 16)? as u8;
        let bindings = &mut self
            .mixer
            .sequences
            .get_mut(&seq)
            .and_then(|s| s.cues.get_mut(&n))
            .ok_or("cue MIDI absente")?
            .midi;
        match (*op, fields) {
            ("MCSET", _) => {
                let row = Row::parse(fields)?;
                let mut next = bindings.clone();
                next.0.insert(slot, row);
                next.group(row.output)?;
                *bindings = next;
            }
            ("MCDROP", []) => {
                bindings
                    .0
                    .remove(&slot)
                    .ok_or("message de cue MIDI absent")?;
            }
            _ => return Err("commande de cue MIDI incorrecte".into()),
        }
        Ok(words.join(" "))
    }
}
