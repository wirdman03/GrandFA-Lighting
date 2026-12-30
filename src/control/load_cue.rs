//! The local operator may prepare one cue. Only an explicitly confirmed
//! GO goes through Engine::apply. Reviews never advance or sample clocks.
use super::{video, Editor, Engine, Reply, Request};
use lanterne::engine::CueNumber;
use std::hash::{BuildHasher, RandomState};

const MAX_LINE: usize = 96;

#[derive(Clone, Copy)]
struct Context {
    sid: u16,
    stamp: u64,
    revision: u64,
    cue: Option<CueNumber>,
    extended: bool,
}

pub(super) struct Preparation {
    serial: u64,
    context: Option<Context>,
}

impl Default for Preparation {
    fn default() -> Self {
        // Correlation only, never authorization. A fresh process should
        // not reissue the same small serials on replay of the same show.
        // Initialize once before the render loop. Reserve half the range.
        Self {
            serial: RandomState::new().hash_one("Lanterne LOADCUE") >> 1,
            context: None,
        }
    }
}

fn decimal(word: &str) -> Option<u64> {
    (word.len() <= 20
        && (word == "0" || !word.starts_with('0'))
        && word.bytes().all(|b| b.is_ascii_digit()))
    .then(|| word.parse().ok())
    .flatten()
}

fn id(word: &str) -> Option<u16> {
    decimal(word)
        .and_then(|v| u16::try_from(v).ok())
        .filter(|&v| v != 0)
}

fn tag(line: &str) -> u64 {
    line.get(..line.len().min(MAX_LINE))
        .unwrap_or_default()
        .split_ascii_whitespace()
        .nth(2)
        .and_then(decimal)
        .unwrap_or(0)
}

fn stale() -> String {
    "préparation périmée, relire LOADCUE VIEW".into()
}

impl Preparation {
    pub(super) fn invalidate(&mut self) {
        self.context = None;
    }

    pub(super) fn command(
        &mut self,
        engine: &mut Engine,
        revision: u64,
        line: &str,
        now: u64,
    ) -> Reply {
        let tag = tag(line);
        if tag == 0
            || line.len() > MAX_LINE
            || line.contains("  ")
            || !line.bytes().all(|c| c.is_ascii_graphic() || c == b' ')
        {
            return Err(format!("LOADCUE #{tag} requête invalide"));
        }
        self.execute(engine, revision, line, now, tag)
            .map_err(|e| format!("LOADCUE #{tag} {e}"))
    }

    fn execute(
        &mut self,
        engine: &mut Engine,
        revision: u64,
        line: &str,
        now: u64,
        tag: u64,
    ) -> Reply {
        let (line, mut extended) = lanterne::cue_number::read_version(line);
        let mut words = line.split(' ');
        let (Some("LOADCUE"), Some(op), Some(_)) = (words.next(), words.next(), words.next())
        else {
            return Err("syntaxe invalide".into());
        };
        if extended && op != "VIEW" {
            return Err("CUES3 réservé à LOADCUE VIEW".into());
        }
        // Every route into playback (including FOLLOW, timeline, executors
        // and physical controls) advances the same per-sequence stamp.
        // A return to the original cue or to IDLE cannot resurrect a call.
        if self
            .context
            .is_some_and(|c| c.revision != revision || engine.sheet_state_exact(c.sid).0 != c.stamp)
        {
            self.invalidate();
        }
        let sid = match (op, words.next(), words.next(), words.next(), words.next()) {
            ("VIEW", Some(raw), None, None, None) => {
                let sid = id(raw).ok_or("séquence 1..65535 attendue")?;
                if !extended
                    && (engine
                        .sheet_state_exact(sid)
                        .1
                        .is_some_and(|n| n.integer().is_none())
                        || self
                            .context
                            .and_then(|c| c.cue)
                            .is_some_and(|n| n.integer().is_none()))
                {
                    return Err("cue décimale, relire avec CUES3".into());
                }
                if self
                    .context
                    .is_some_and(|c| c.cue.is_none() && (c.sid != sid || c.extended != extended))
                {
                    self.invalidate();
                }
                sid
            }
            ("PREP" | "FIRE" | "CANCEL", Some(rev), Some(target), Some(token), None) => {
                let (sid, cue) = target
                    .split_once(':')
                    .and_then(|(s, n)| Some((id(s)?, CueNumber::canonical(n).ok()?)))
                    .ok_or("adresse séquence:cue attendue")?;
                let ctx = self.context.as_mut().ok_or_else(stale)?;
                if decimal(rev) != Some(revision)
                    || ctx.sid != sid
                    || (!ctx.extended && cue.integer().is_none())
                    || decimal(token) != Some(self.serial)
                {
                    return Err(stale());
                }
                if op == "PREP" {
                    if ctx.cue.is_some() {
                        return Err("une cue est déjà préparée".into());
                    }
                    if !engine.has_cue_exact(sid, cue) {
                        return Err("cue absente".into());
                    }
                    // Reserve a fresh guard for the FIRE/CANCEL receipt.
                    if self.serial == u64::MAX || ctx.stamp == u64::MAX {
                        return Err("compteur de préparation épuisé".into());
                    }
                    ctx.cue = Some(cue);
                } else {
                    if ctx.cue != Some(cue) {
                        return Err(stale());
                    }
                    // Keep the reader's capability on the replacement guard.
                    extended = ctx.extended;
                    // Consume before GO, even if playback itself fails.
                    // No other request can interleave validation and launch.
                    self.invalidate();
                    if op == "FIRE" {
                        engine.apply(&format!("GO {sid}:{cue}"), now)?;
                    }
                }
                sid
            }
            _ => return Err("VIEW, PREP, FIRE ou CANCEL et arguments attendus".into()),
        };
        let (stamp, current, state) = engine.sheet_state_exact(sid);
        if self.context.is_none() {
            self.serial = self
                .serial
                .checked_add(1)
                .ok_or("compteur de préparation épuisé")?;
            self.context = Some(Context {
                sid,
                stamp,
                revision,
                cue: None,
                extended,
            });
        }
        let live = current.map_or_else(|| "-".into(), |cue| cue.to_string());
        let mut target = "-".to_owned();
        let mut ticket = 0;
        if let Some(Context {
            sid: seq,
            cue: Some(cue),
            ..
        }) = self.context
        {
            target = format!("{seq}:{cue}");
            ticket = self.serial;
        }
        Ok(format!(
            "LOADCUE #{tag} {op} seq={sid} live={live} state={state} guard={} target={target} ticket={ticket} revision={revision}",
            self.serial
        ))
    }
}

impl Editor {
    pub(super) fn cue_call(&self, line: &str) -> Reply {
        // The renderer emits the regular MIDI, bridge and meter events.
        // Deliver the same simulator receipt as GO without appending its
        // extra diagnostic fields to the sequence sheet's fixed reply.
        let tag = tag(line);
        if line.len() > MAX_LINE {
            return Err(format!("LOADCUE #{tag} requête trop longue"));
        }
        let (answer, trigger) = self
            .request(Request::Line(line.to_owned()))
            .map_err(|e| format!("LOADCUE #{tag} {e}"))?;
        let answer = answer?;
        if let Some(target) = trigger {
            video(&self.mapper, &self.meter, target).map_err(|e| {
                let detail = e.strip_prefix("lecture appliquée, ").unwrap_or(&e);
                format!("LOADCUE #{tag} lecture appliquée, {detail}")
            })?;
        }
        Ok(answer)
    }
}

#[cfg(test)]
mod tests;
