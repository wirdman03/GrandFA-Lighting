//! Local playback time. One clock per launch, regardless of track count.
//! HOLD and RATE share a guard. Neither changes the priority nor launches a cue.
use super::*;

// One wall millisecond at n % plays n hundredths of a millisecond. Even the
// longest possible interval times 400 fits in 73 bits. Only displays saturate.
pub(super) const fn ticks(ms: u64) -> u128 {
    ms as u128 * 100
}

// Fade times are parsed as u32 milliseconds. Clamp only the envelope,
// never the phase of the target (its period can be shorter than the ramp).
pub(super) fn ramp(elapsed: u128, fade_ms: u64) -> (u64, u64) {
    let end = fade_ms * 100;
    (elapsed.min(u128::from(end)) as u64, end)
}

enum Control {
    Hold(bool),
    Toggle,
    Rate(u16),
}

pub(super) struct Clock {
    since: u64,
    accrued: u128,
    generation: u64,
    rate: u16,
    // Part of the last wall millisecond played beyond the FOLLOW boundary.
    carry: u16,
    // A rate change made after an existing FOLLOW fell due cannot reorder
    // that launch against other late events. One entry, never a history.
    reached: Option<(u64, u64, u16)>,
}

impl Clock {
    pub(super) fn launch(previous: Option<&Self>, now: u64, carry: u16) -> Self {
        Self {
            since: now,
            accrued: u128::from(carry),
            generation: 0,
            rate: previous.map_or(100, |clock| clock.rate),
            carry,
            reached: None,
        }
    }

    pub(super) fn rate(&self) -> u16 {
        self.rate
    }

    pub(super) fn held(&self) -> bool {
        self.generation % 2 == 1
    }

    pub(super) fn position(&self, now: u64) -> u128 {
        if self.held() {
            self.accrued
        } else {
            self.accrued + u128::from(now.saturating_sub(self.since)) * u128::from(self.rate)
        }
    }

    pub(super) fn elapsed(&self, now: u64) -> u64 {
        (self.position(now) / 100).min(u128::from(u64::MAX)) as u64
    }

    /// Project onto the first wall millisecond at or beyond the deadline.
    /// The hold may defer a shortened wait until resume. Overflow means
    /// unreachable, never a premature launch at the end of the clock.
    pub(super) fn wall_deadline(&self, local: u64) -> Option<(u64, u16)> {
        if self.held() {
            return None;
        }
        if let Some((deadline, at, carry)) = self.reached {
            if local == deadline {
                return Some((at, carry));
            }
        }
        let target = ticks(local);
        if target <= self.accrued {
            // Preserve a sub-frame remainder even through a very short cue.
            let carry = u128::from(self.carry).saturating_sub(target);
            return Some((self.since, carry as u16));
        }
        let left = target - self.accrued;
        let speed = u128::from(self.rate);
        let delta = left.div_ceil(speed);
        let at = self.since.checked_add(u64::try_from(delta).ok()?)?;
        // 0 <= delta * speed - left < speed <= 400
        Some((at, (delta * speed - left) as u16))
    }

    fn change(&mut self, op: Control, now: u64, follow: Option<u64>) -> Result<()> {
        if now < self.since {
            return Err("horloge antérieure au dernier départ ou changement".into());
        }
        // The low bit remains the pause state, including for HOLDVIEW.
        let (increment, rate) = match op {
            // TOGGLE samples this launch at execution, without an earlier
            // read from the desk. The low bit changes exactly once.
            Control::Toggle => (1, self.rate),
            Control::Hold(held) if self.held() != held => (1, self.rate),
            Control::Rate(rate) if self.rate != rate => (2, rate),
            _ => return Ok(()),
        };
        let next = self
            .generation
            .checked_add(increment)
            .ok_or("relancer la cue")?;
        self.reached = if self.held() {
            // A due event becomes eligible at resume, with the fraction
            // captured on entry to the pause. Held time adds no debt.
            self.reached
                .map(|(deadline, _, carry)| (deadline, now, carry))
        } else {
            follow.and_then(|deadline| {
                let (at, carry) = self.wall_deadline(deadline)?;
                (at <= now).then_some((deadline, at, carry))
            })
        };
        self.accrued = self.position(now);
        self.since = now;
        self.generation = next;
        self.rate = rate;
        self.carry = 0;
        Ok(())
    }

    pub(super) fn state(&self) -> &'static str {
        if self.held() {
            "HELD"
        } else {
            "RUNNING"
        }
    }
}

impl mixer::Sequence {
    /// The wait can be edited live. The transition span was captured at GO.
    /// Resolve the successor only on demand or when the event is due.
    pub(super) fn follow_deadline(&self, play: &mixer::Playback) -> Option<u64> {
        let wait = self.cues[&play.cue].follow?;
        Some(play.transition.saturating_add(wait))
    }
}

fn decimal(word: &str) -> Option<u64> {
    if word.is_empty() || word.len() > 20 || !word.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    word.parse().ok()
}

fn sequence(word: &str) -> Result<u16> {
    decimal(word)
        .and_then(|n| u16::try_from(n).ok())
        .filter(|&n| n != 0)
        .ok_or_else(|| "séquence 1..65535 attendue".into())
}

fn token(raw: &str) -> Result<(u64, u64)> {
    raw.split_once(':')
        .and_then(|(order, generation)| Some((decimal(order)?, decimal(generation)?)))
        .ok_or_else(|| "jeton ordre:génération attendu".into())
}

fn describe(sid: u16, play: &mixer::Playback) -> String {
    format!(
        "seq={sid} cue={} state={} token={}:{}",
        play.cue,
        play.clock.state(),
        play.order,
        play.clock.generation
    )
}

/// Projection without running the driver. A FOLLOW countdown of zero
/// does not imply that its successor has launched.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SequenceClock<N = u16> {
    pub sequence: u16,
    pub cue: Option<N>,
    pub order: u64,
    pub generation: u64,
    pub rate: u16,
    pub elapsed_ms: u64,
    pub fraction: u8,
    pub transition_ms: u64,
    pub follow_ms: Option<u64>,
}

impl<N: Copy + std::fmt::Display> SequenceClock<N> {
    fn render(&self, token: &str, rate: bool) -> String {
        if self.order != 0 && self.cue.is_none() {
            return "ERR cue décimale, lire sequence_clock_exact".into();
        }
        let state = match self.cue {
            None => "IDLE",
            Some(_) if self.generation % 2 == 1 => "HELD",
            Some(_) => "RUNNING",
        };
        let cue = self.cue.map_or_else(|| "-".into(), |n| n.to_string());
        let follow = self.follow_ms.map_or_else(|| "-".into(), |n| n.to_string());
        let position = if rate {
            format!(
                "rate={} elapsed_ms={} fraction={}",
                self.rate, self.elapsed_ms, self.fraction
            )
        } else {
            format!("elapsed_ms={}", self.elapsed_ms)
        };
        format!(
            "seq={} cue={cue} state={state} token={token} {position} transition_ms={} follow_ms={follow}",
            self.sequence, self.transition_ms
        )
    }

    /// The enclosing authority supplies its own token.
    pub fn rate_view(&self, token: &str) -> String {
        self.render(token, true)
    }
}

impl Engine {
    /// Pure read at a caller-supplied instant. No tick or consumption of events.
    /// Integer API. order > 0 with no integer cue means that the current
    /// number cannot be represented. Never use this projection to dispatch.
    pub fn sequence_clock(&self, sid: u16, now: u64) -> SequenceClock {
        self.clock_projection(sid, now, CueNumber::integer)
    }

    pub fn sequence_clock_exact(&self, sid: u16, now: u64) -> SequenceClock<CueNumber> {
        self.clock_projection(sid, now, Some)
    }

    fn clock_projection<N>(
        &self,
        sid: u16,
        now: u64,
        number: impl FnOnce(CueNumber) -> Option<N>,
    ) -> SequenceClock<N> {
        let Some((seq, play)) = self
            .mixer
            .sequences
            .get(&sid)
            .and_then(|s| Some((s, s.live.as_ref()?)))
        else {
            return SequenceClock {
                sequence: sid,
                cue: None,
                order: 0,
                generation: 0,
                rate: 100,
                elapsed_ms: 0,
                fraction: 0,
                transition_ms: 0,
                follow_ms: None,
            };
        };
        let value = play.clock.position(now).min(ticks(u64::MAX) + 99);
        let elapsed_ms = (value / 100) as u64;
        let follow_ms = seq
            .follow_deadline(play)
            .filter(|_| {
                seq.cues
                    .last_key_value()
                    .is_some_and(|(&n, _)| n > play.cue)
            })
            .map(|due| due.saturating_sub(elapsed_ms));
        SequenceClock {
            sequence: sid,
            cue: number(play.cue),
            order: play.order,
            generation: play.clock.generation,
            rate: play.clock.rate,
            elapsed_ms,
            fraction: (value % 100) as u8,
            transition_ms: play.transition.saturating_sub(elapsed_ms),
            follow_ms,
        }
    }

    fn clock_view(&self, words: &[&str], now: u64) -> Result<String> {
        let view = words[0];
        let show_rate = view == "RATEVIEW";
        let tag = words
            .get(2)
            .and_then(|s| decimal(s))
            .ok_or_else(|| format!("{view} #0 identifiant de requête invalide"))?;
        let [_, sid, _] = words else {
            return Err(format!("{view} #{tag} séquence et requête attendues"));
        };
        let sid = sequence(sid).map_err(|e| format!("{view} #{tag} {e}"))?;
        let clock = self.sequence_clock_exact(sid, now);
        let guard = format!("{}:{}", clock.order, clock.generation);
        Ok(format!("{view} #{tag} {}", clock.render(&guard, show_rate)))
    }

    fn clock_edit(&mut self, words: &[&str], now: u64) -> Result<String> {
        let (sid, op, expected) = match words {
            // Only the local console accepts this unguarded operation.
            // Replicated playback orders keep explicit ON and OFF states.
            ["HOLDSEQ", sid, "TOGGLE"] => (sequence(sid)?, Control::Toggle, None),
            ["HOLDSEQ", sid, state @ ("ON" | "OFF")] => {
                (sequence(sid)?, Control::Hold(*state == "ON"), None)
            }
            ["HOLDSEQ", sid, state @ ("ON" | "OFF"), raw] => (
                sequence(sid)?,
                Control::Hold(*state == "ON"),
                Some(token(raw)?),
            ),
            ["RATESEQ", sid, raw, guard] => {
                let rate = decimal(raw)
                    .filter(|v| (1..=400).contains(v))
                    .ok_or("vitesse 1..400 attendue")?;
                let expected = token(guard)?;
                if guard
                    .split(':')
                    .any(|part| part.len() > 1 && part.starts_with('0'))
                {
                    return Err("reprendre le jeton affiché par RATEVIEW".into());
                }
                (sequence(sid)?, Control::Rate(rate as u16), Some(expected))
            }
            ["RATESEQ", ..] => return Err("séquence vitesse ordre:génération attendus".into()),
            _ => return Err("séquence TOGGLE ou ON|OFF [ordre:génération] attendus".into()),
        };
        let seq = self
            .mixer
            .sequences
            .get_mut(&sid)
            .ok_or("aucune cue en lecture")?;
        let follow = seq.live.as_ref().and_then(|p| seq.follow_deadline(p));
        let play = seq.live.as_mut().ok_or("aucune cue en lecture")?;
        if expected.is_some_and(|v| v != (play.order, play.clock.generation)) {
            let view = if words[0] == "RATESEQ" {
                "RATEVIEW"
            } else {
                "HOLDVIEW"
            };
            return Err(format!("lecture modifiée, relire {view}"));
        }
        let before = play.clock.generation;
        play.clock.change(op, now, follow)?;
        let state = describe(sid, play);
        let rate = play.clock.rate;
        if play.clock.generation != before {
            seq.transport_changed();
        }
        if words[0] == "RATESEQ" {
            Ok(format!("RATESEQ {state} rate={rate}"))
        } else {
            Ok(format!("HOLDSEQ {state}"))
        }
    }

    pub(super) fn clock_command(&mut self, words: &[&str], now: u64) -> Result<String> {
        match words[0] {
            "HOLDVIEW" | "RATEVIEW" => self.clock_view(words, now),
            verb => self
                .clock_edit(words, now)
                .map_err(|e| format!("{verb} {e}")),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exhausted_generations_never_wrap_or_partially_reanchor() {
        let mut clock = Clock::launch(None, 0, 0);
        clock.generation = u64::MAX - 1;
        assert!(clock.change(Control::Rate(150), 5, Some(1)).is_err());
        assert_eq!((clock.rate, clock.since, clock.accrued), (100, 0, 0));
        assert_eq!(clock.position(5), 500);
        assert!(clock.reached.is_none());
        clock.change(Control::Hold(true), 6, Some(1)).unwrap();
        assert_eq!(clock.generation, u64::MAX);
        assert!(clock.change(Control::Hold(false), 7, Some(1)).is_err());
        assert!(clock.change(Control::Toggle, 7, Some(1)).is_err());
        assert!(clock.change(Control::Rate(200), 7, Some(1)).is_err());
        clock.change(Control::Rate(100), 8, Some(1)).unwrap();
        assert_eq!(clock.position(20), 600);
        assert_eq!(clock.wall_deadline(1), None);
    }
}
