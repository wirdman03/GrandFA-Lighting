//! Replies and one-use gestures belonging to the operator's current display.
//! All checks and the operation run on the live render worker, in one turn.
use super::{sheet_tag, Engine, Reply};
use lanterne::engine::{PlaybackTicket, PlaybackWindow};
use std::{
    collections::VecDeque,
    hash::{BuildHasher, RandomState},
};

const BLOCK: u64 = 1 << 16;
const WINDOWS: usize = 32;

pub(super) struct Readings {
    first: u64,
    next: u64,
    cursors: VecDeque<(u64, PlaybackTicket)>,
}

impl Default for Readings {
    fn default() -> Self {
        // Even a restarted UI attached to the same engine gets fresh blocks.
        // The high bit separates gestures from old-style touch move receipts.
        // Randomize the initial block for a new process (not authorization).
        let seed = RandomState::new().hash_one("Lanterne WING") >> 18;
        let first = (1 << 63) | (seed * BLOCK);
        Self {
            first,
            next: first,
            cursors: VecDeque::with_capacity(WINDOWS),
        }
    }
}

pub(super) fn guarded_exec(line: &str) -> bool {
    let mut words = line.split_whitespace();
    let action = words.nth(2);
    let tail = words.count();
    // EXEC pos MOVE value target level tag is the original two-finger API.
    matches!(
        action,
        Some("UP" | "TEMP" | "NEXT" | "BACK" | "HOLD" | "RESUME")
    ) || (tail >= 2 && !(action == Some("MOVE") && tail == 4))
}

fn tag(raw: Option<&str>) -> u64 {
    raw.filter(|t| sheet_tag(t))
        .and_then(|s| s.parse().ok())
        .unwrap_or(0)
}

fn window(line: &str, verb: &str, id: u64) -> Option<PlaybackWindow> {
    if id == 0 || line.len() > 56 {
        return None;
    }
    let request = format!("{verb} {id}");
    let suffix = line.strip_prefix(&request)?;
    if suffix.is_empty() {
        return Some(PlaybackWindow::STANDARD);
    }
    let raw = suffix.strip_prefix(" WINGID ")?;
    if !sheet_tag(raw) {
        return None;
    }
    PlaybackWindow::numbered(raw.parse().ok()?)
}

// Passive polling must not reserve or evict any WING gesture block.
pub(super) fn playbacks(engine: &Engine, line: &str, revision: u64, now: u64) -> Reply {
    let (line, extended) = lanterne::cue_number::read_version(line);
    let id = tag(line.split_whitespace().nth(1));
    let window =
        window(line, "PLAYBACKS", id).ok_or_else(|| format!("PLAYBACKS #{id} requête invalide"))?;
    let answer = format!(
        "PLAYBACKS #{id} revision={revision} {}",
        engine.playback_window(window, now)
    );
    let limit = if window == PlaybackWindow::STANDARD {
        4096
    } else {
        8192
    };
    if answer.len() + 3 >= limit {
        return Err(format!("PLAYBACKS #{id} réponse trop longue"));
    }
    lanterne::cue_number::numeric_view(extended, answer, "PLAYBACKS", id)
}

fn valid(line: &str) -> bool {
    line.len() <= 144
        && line.bytes().all(|c| c.is_ascii_graphic() || c == b' ')
        && !line.contains("  ")
}

impl Readings {
    // A protected MOVE with a missing revision must not become a legacy
    // touch sample. Reserve only actual blocks of this engine, even after
    // revocation. All other old-style receipts, including u64::MAX, stand.
    pub(super) fn guards(&self, line: &str) -> bool {
        if guarded_exec(line) {
            return true;
        }
        let mut words = line.split_whitespace();
        words.nth(2) == Some("MOVE")
            && words
                .nth(3)
                .and_then(|raw| raw.parse::<u64>().ok())
                .is_some_and(|id| (self.first..self.next).contains(&id))
    }

    pub(super) fn invalidate(&mut self) {
        self.cursors.clear();
    }

    pub(super) fn view(
        &mut self,
        engine: &mut Engine,
        line: &str,
        revision: u64,
        _now: u64,
    ) -> Reply {
        let (line, extended) = lanterne::cue_number::read_version(line);
        let id = tag(line.split_whitespace().nth(1));
        let window = window(line, "WING", id)
            .ok_or_else(|| format!("WING #{id} numéro de requête invalide"))?;
        let base = self.next;
        let next = base
            .checked_add(BLOCK)
            .ok_or_else(|| format!("WING #{id} compteur épuisé"))?;
        let (mut view, ticket) = engine.wing_ticket(window);
        view.insert_str("WING ".len(), &format!("#{id} "));
        let answer = format!("{view} base={base} revision={revision}");
        let limit = if window == PlaybackWindow::STANDARD {
            512
        } else {
            1024
        };
        if answer.len() + "OK ".len() >= limit {
            return Err(format!("WING #{id} réponse trop longue"));
        }
        let answer = lanterne::cue_number::numeric_view(extended, answer, "WING", id)?;
        self.next = next;
        if self.cursors.len() == WINDOWS {
            self.cursors.pop_front();
        }
        self.cursors.push_back((base, ticket));
        Ok(answer)
    }

    // Consume the tag before looking up the target. A retry, out-of-order
    // gesture or pre-STOP display must not start a cue or prime a fader.
    fn claim(&mut self, id: u64, raw: &str, revision: u64) -> Result<&mut PlaybackTicket, String> {
        let (cursor, ticket) = self
            .cursors
            .iter_mut()
            .find(|(c, _)| *c / BLOCK == id / BLOCK && *c < id)
            .ok_or("geste périmé, relire les exécuteurs")?;
        *cursor = id;
        if raw != revision.to_string() {
            return Err("révision périmée, relire les exécuteurs".into());
        }
        Ok(ticket)
    }

    pub(super) fn assignment(
        &mut self,
        engine: &mut Engine,
        line: &str,
        revision: u64,
        now: u64,
    ) -> Reply {
        if !valid(line) || revision == u64::MAX {
            return Err("affectation ou révision invalide".into());
        }
        let args = line.split_whitespace().collect::<Vec<_>>();
        let ["WINGEDIT", rev, key, position, before, after] = args.as_slice() else {
            return Err("affectation incomplète".into());
        };
        if before == after {
            return Err("affectation identique ou invalide".into());
        }
        let window = self.claim(tag(Some(key)), rev, revision)?.window();
        engine.check_window(window, position, before)?;
        // Only this canonical statement reaches the journal.
        if *after == "-" {
            engine.apply(&format!("UNASSIGN {position}"), now)
        } else if lanterne::engine::maps::location(after).is_ok() {
            engine.apply(&format!("ASSIGN {position} {after}"), now)
        } else {
            Err("adresse séquence:cue attendue".into())
        }
    }

    pub(super) fn execute(
        &mut self,
        engine: &mut Engine,
        line: &str,
        revision: u64,
        now: u64,
    ) -> Reply {
        let key = line.split_whitespace().next_back();
        let id = tag(key);
        if !valid(line) || id == 0 {
            return Err(format!("EXEC #{id} geste invalide"));
        }
        let words = line.split(' ').collect::<Vec<_>>();
        let mut send = || -> Reply {
            match words.as_slice() {
                ["EXEC", pos, "UP", _] => {
                    // After invalidation only the original owner of an
                    // outstanding pulse can still release that exact key.
                    if let Some((cursor, ticket)) = self
                        .cursors
                        .iter_mut()
                        .find(|(c, _)| *c / BLOCK == id / BLOCK)
                    {
                        ticket.window().checked_position(pos)?;
                        // A release can beat a delayed DOWN. Consume its
                        // number within that window to avoid a stuck key.
                        *cursor = (*cursor).max(id);
                    }
                    engine.strip_up_at(pos, id, now)?;
                }
                ["EXEC", pos, op @ ("NEXT" | "BACK" | "HOLD" | "RESUME"), expected, path, seen, rev, _] =>
                {
                    let ticket = self.claim(id, rev, revision)?;
                    engine.navigate_strip(ticket, pos, op, expected, (path, seen), now)?;
                }
                ["EXEC", pos, op @ ("GO" | "STOP"), expected, rev, _] => {
                    let window = self.claim(id, rev, revision)?.window();
                    engine.check_window(window, pos, expected)?;
                    engine.apply(&format!("EXEC {pos} {op}"), now)?;
                }
                ["EXEC", pos, "TEMP", ms, off, expected, seen, rev, _] => {
                    let ticket = self.claim(id, rev, revision)?;
                    engine.strip_temp(ticket, pos, (expected, seen), (ms, off), id, now)?;
                }
                ["EXEC", pos, op @ ("FLASH" | "SOLO"), ms, expected, rev, _] => {
                    let window = self.claim(id, rev, revision)?.window();
                    engine.strip_press(window, pos, (op, ms), expected, id, now)?;
                }
                ["EXEC", pos, "MOVE", value, expected, level, rev, _] => {
                    let ticket = self.claim(id, rev, revision)?;
                    let captured = engine.strip_move(
                        ticket,
                        (pos, expected),
                        (value, level),
                        id / BLOCK,
                        now,
                    )?;
                    if captured {
                        // Polling on other surfaces must not evict a moving
                        // hand. Keep the existing cursor, never mint a new
                        // ticket for the contact or revive a failed claim.
                        if let Some(entry) = self
                            .cursors
                            .iter()
                            .position(|(n, _)| *n == id)
                            .and_then(|i| self.cursors.remove(i))
                        {
                            self.cursors.push_back(entry);
                        }
                    }
                    return Ok(format!("{line} captured={captured}"));
                }
                _ => return Err("geste exécuteur incomplet".into()),
            }
            Ok(line.to_owned())
        };
        send().map_err(|e| format!("EXEC #{id} {e}"))
    }
}

#[cfg(test)]
mod tests;
