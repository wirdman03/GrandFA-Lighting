//! Local position calibration. Neither cue timestamps nor the wall/monotonic
//! clock are shifted. Keep the raw anchor so two labels clamped to the same
//! position still count as distinct samples for holdover.
use super::{Mode, Motion, Timeline, HOLDOVER_MS};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Input {
    Mtc,
    Ltc,
    Art,
    Sync,
}

impl Input {
    fn name(self) -> &'static str {
        match self {
            Self::Mtc => "MTC",
            Self::Ltc => "LTC",
            Self::Art => "ART",
            Self::Sync => "SYNC",
        }
    }

    fn parse(name: &str) -> Result<Self, String> {
        match name {
            "MTC" => Ok(Self::Mtc),
            "LTC" => Ok(Self::Ltc),
            "ART" => Ok(Self::Art),
            "SYNC" => Ok(Self::Sync),
            _ => Err("source MTC, LTC, ART ou SYNC attendue".into()),
        }
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Calibration {
    generation: u64,
    offsets: [i16; 4],
}

#[derive(Clone, Copy)]
pub(super) struct Reading {
    input: Input,
    motion: Motion,
    offset: i16,
}

impl Reading {
    pub(super) fn position(self, raw: u64, elapsed: u64) -> u64 {
        // Sum first, clamp once. A negative adjustment must not turn
        // into a fresh counter starting at zero on every received frame.
        let step = i64::from(self.offset) + elapsed.min(HOLDOVER_MS) as i64;
        match self.motion {
            Motion::Forward => raw.saturating_add_signed(step),
            Motion::Reverse => raw.saturating_add_signed(-step),
            Motion::Locate => raw,
        }
    }
}

fn decimal(text: &str) -> Result<u64, String> {
    if text.is_empty() || text.len() > 20 || !text.bytes().all(|b| b.is_ascii_digit()) {
        return Err("entier décimal non signé attendu".into());
    }
    text.parse().map_err(|_| "nombre hors limites".into())
}

fn milliseconds(text: &str) -> Result<i16, String> {
    let digits = text.strip_prefix(['-', '+']).unwrap_or(text);
    if !digits.is_empty() && digits.len() <= 4 && digits.bytes().all(|b| b.is_ascii_digit()) {
        if let Ok(ms @ -5000..=5000) = text.parse() {
            return Ok(ms);
        }
    }
    Err("compensation attendue de -5000 à 5000 ms".into())
}

impl Timeline {
    /// Only accepted, complete labels renew holdover. Corrections behind
    /// extrapolation must not replay markers. Compare projected anchors,
    /// not the wall-clock position at arrival, to detect a genuine seek.
    pub(crate) fn reference(&mut self, input: Input, raw: u64, motion: Motion, now: u64) {
        let t = &mut self.transport;
        let sample = Reading {
            input,
            motion,
            offset: self.calibration.offsets[input as usize],
        };
        let mode = match motion {
            Motion::Forward => Mode::External,
            Motion::Reverse => Mode::Reverse,
            Motion::Locate => Mode::Paused,
        };
        let same_source = t.reference.is_some_and(|r| r.input == input);
        if same_source && t.mode == mode && t.anchor == raw {
            return;
        }
        let previous = t.position(t.origin);
        let next = sample.position(raw, 0);
        if t.mode != mode
            || (mode == Mode::Paused && next != previous)
            || (mode == Mode::External && next < previous)
            || (mode == Mode::Reverse && next > previous)
        {
            t.chase = true;
        }
        t.tempo = Default::default();
        t.set(mode, raw, now);
        t.reference = Some(sample);
    }

    pub(super) fn latency(&mut self, words: &[&str], now: u64) -> Result<String, String> {
        let ["TC", "LATENCY", tag, args @ ..] = words else {
            return Err("numéro de requête attendu".into());
        };
        let tag = decimal(tag)?;
        let t = &self.transport;
        let c = &mut self.calibration;
        match args {
            [] => (),
            ["SET", expected, source, value] => {
                if decimal(expected)? != c.generation {
                    return Err("réglage périmé, relire la compensation".into());
                }
                if t.mode != Mode::Stopped {
                    return Err("arrêter le timecode avant de régler la compensation".into());
                }
                let input = Input::parse(source)?;
                let ms = milliseconds(value)?;
                if c.offsets[input as usize] == ms {
                    return Err("compensation déjà réglée".into());
                }
                c.generation = c.generation.checked_add(1).ok_or("générations épuisées")?;
                c.offsets[input as usize] = ms;
            }
            _ => return Err("lecture ou SET génération source décalage_ms attendu".into()),
        }
        let (active, motion, raw) = match t.reference {
            Some(sample) => (
                sample.input.name(),
                match sample.motion {
                    Motion::Forward => "FORWARD",
                    Motion::Reverse => "REVERSE",
                    Motion::Locate => "LOCATE",
                },
                t.anchor.to_string(),
            ),
            None => ("-", "-", "-".to_owned()),
        };
        use Input::*;
        Ok(format!(
            "TC LATENCY #{tag} generation={} mode={} active={active} motion={motion} raw_ms={raw} position_ms={} mtc_ms={} ltc_ms={} art_ms={} sync_ms={}",
            c.generation, t.status(now), t.position(now), c.offsets[Mtc as usize],
            c.offsets[Ltc as usize], c.offsets[Art as usize], c.offsets[Sync as usize],
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::Timeline;

    #[test]
    fn generation_exhaustion_cannot_reactivate_an_old_write() {
        let mut t = Timeline::default();
        t.calibration.generation = u64::MAX;
        let before = t.command(&["TC", "LATENCY", "9"], 0).unwrap();
        assert!(t
            .command(
                &[
                    "TC",
                    "LATENCY",
                    "1",
                    "SET",
                    "18446744073709551615",
                    "SYNC",
                    "100"
                ],
                0
            )
            .is_err());
        assert!(t
            .command(&["TC", "LATENCY", "1", "SET", "0", "SYNC", "100"], 0)
            .is_err());
        assert_eq!(before, t.command(&["TC", "LATENCY", "9"], 0).unwrap());
    }
}
