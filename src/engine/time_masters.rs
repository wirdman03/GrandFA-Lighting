//! Two volatile controls owned by the running engine, outside the show
//! journal. Only a local, revision-checked request can change their state.
use super::program_timing::uint;
use super::*;

#[derive(Clone, Copy, Default)]
pub(super) struct Masters {
    generation: u64,
    exec: Master,
    prog: Master,
}

#[derive(Clone, Copy, Default)]
struct Master {
    enabled: bool,
    ms: u16,
}

impl Masters {
    pub(super) fn program_ms(&self) -> Option<u16> {
        self.prog.enabled.then_some(self.prog.ms)
    }
    // A detached desk must reread the state. Playback, including subsequent
    // FOLLOWs, remains live. A global stop additionally disarms the master.
    pub(super) fn fence(&mut self, stop: bool) {
        self.generation = self.generation.saturating_add(1);
        if stop {
            self.exec.enabled = false;
            self.prog.enabled = false;
        }
    }
}

fn sequence(word: &str) -> Option<u16> {
    uint(word).filter(|&n| n != 0)
}

impl Engine {
    /// A physical wheel is an input mode, not part of the resulting
    /// show. Return the ordinary replayable inner command to the editor.
    pub(super) fn wheel(&mut self, line: &str, now: u64) -> Result<String> {
        let command = line
            .strip_prefix("DIRECT ")
            .ok_or("saisie directe invalide")?;
        if line.len() > 4096
            || command.contains("  ")
            || command.ends_with(' ')
            || !command.bytes().all(|b| b.is_ascii_graphic() || b == b' ')
            || !matches!(
                command.split(' ').next(),
                Some(
                    "SET" | "SETPAIR" | "SETLINKED" | "SETCELLS" | "ADJUST" | "LINKVALUE" | "ALIGN"
                )
            )
        {
            return Err(
                "roue attendue SET, ADJUST, SETPAIR, SETLINKED, SETCELLS, LINKVALUE ou ALIGN"
                    .into(),
            );
        }
        let enabled = self.time_masters.prog.enabled;
        self.time_masters.prog.enabled = false;
        // A value gesture never produces or acknowledges a cue or video
        // launch. Don't advance the override clock for rejected gestures.
        let launch = self.launched.take();
        let video = self.triggered.take();
        let result = self.apply_inner(command, now);
        self.launched = launch;
        self.triggered = video;
        self.time_masters.prog.enabled = enabled;
        if let Ok(answer) = &result {
            self.overrides.tick(now);
            if !self.overrides.inactive() {
                self.overrides.after(answer, &self.selection, self.blind);
            }
        }
        result
    }

    /// Resolve each ordinary fade once, at GO. PART and KEY supply their
    /// whole timing pair, even when one of the two fields is inherited.
    pub(super) fn launch_timing(&self, seq: &mixer::Sequence, cue: &Cue, key: Key) -> (u64, u64) {
        let (fade, delay, source) = cue.timing(key);
        let exec = self.time_masters.exec;
        if exec.enabled && !seq.ignore_exec_time && source == "CUE" {
            (u64::from(exec.ms), delay)
        } else {
            (fade, delay)
        }
    }

    /// One local request and one coherent readback. Neither a read nor a
    /// rejected edit may tick automation or consume pending launch receipts.
    pub fn time_master(&mut self, line: &str, revision: u64) -> Result<String> {
        let verb = match line.split_ascii_whitespace().next() {
            Some(v @ ("TIMEVIEW" | "TIMEEDIT")) => v,
            _ => return Err("TIMEVIEW #0 commande inconnue".into()),
        };
        if line.len() > 96 {
            return Err(format!("{verb} #0 requête trop longue"));
        }
        let mut words = line.split(' ');
        if words.next() != Some(verb) {
            return Err(format!("{verb} #0 syntaxe invalide"));
        }
        let tag = words
            .next()
            .and_then(uint::<u64>)
            .filter(|&t| t != 0)
            .ok_or_else(|| format!("{verb} #0 repère invalide"))?;
        let error = |cause: &str| format!("{verb} #{tag} {cause}");
        let state = &mut self.time_masters;
        let edit = verb == "TIMEEDIT";
        if edit {
            if revision == u64::MAX || words.next().and_then(uint::<u64>) != Some(revision) {
                return Err(error("révision périmée"));
            }
            if words.next().and_then(uint::<u64>) != Some(state.generation) {
                return Err(error("temps modifiés, relire TIMEVIEW"));
            }
        }
        let sid = words
            .next()
            .and_then(sequence)
            .ok_or_else(|| error("séquence 1..65535 attendue"))?;
        let seq = self.mixer.sequences.get_mut(&sid);
        let exists = seq.is_some();
        let mut use_exec = !seq.as_deref().is_some_and(|s| s.ignore_exec_time);
        if edit {
            let next = state
                .generation
                .checked_add(1)
                .ok_or_else(|| error("génération épuisée"))?;
            let target = words.next();
            let enabled = match words.next() {
                Some("ON") => true,
                Some("OFF") => false,
                _ => return Err(error("ON ou OFF attendu")),
            };
            match (target, words.next(), words.next()) {
                (Some(key @ ("EXEC" | "PROG")), Some(raw), None) => {
                    let ms = uint::<u16>(raw)
                        .filter(|&n| n <= 10000)
                        .ok_or_else(|| error("temps attendu de 0 à 10000 ms"))?;
                    let item = if key == "EXEC" {
                        &mut state.exec
                    } else {
                        &mut state.prog
                    };
                    *item = Master { enabled, ms };
                }
                (Some("USE"), None, None) => {
                    let seq = seq.ok_or_else(|| error("séquence absente"))?;
                    seq.ignore_exec_time = !enabled;
                    use_exec = enabled;
                }
                _ => return Err(error("EXEC|PROG ON|OFF ms ou USE ON|OFF attendu")),
            }
            state.generation = next;
        } else if words.next().is_some() {
            return Err(error("argument inattendu"));
        }
        Ok(format!(
            "{verb} #{tag} revision={revision} generation={} seq={sid} exists={} use={} exec={} exec_ms={} prog={} prog_ms={} blind={}",
            state.generation, u8::from(exists), u8::from(use_exec), u8::from(state.exec.enabled), state.exec.ms, u8::from(state.prog.enabled), state.prog.ms, u8::from(self.blind)
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exhaustion_cannot_rearm_an_earlier_generation_or_block_stop() {
        let mut engine = Engine::default();
        engine.time_masters.generation = u64::MAX - 1;
        engine
            .time_master(&format!("TIMEEDIT 1 0 {} 1 EXEC ON 10000", u64::MAX - 1), 0)
            .unwrap();
        assert!(engine
            .time_master(&format!("TIMEEDIT 2 0 {} 1 EXEC OFF 0", u64::MAX), 0)
            .is_err());
        assert!(engine.time_masters.exec.enabled);
        engine.apply("STOP ALL", 0).unwrap();
        engine.apply("RELEASE", 0).unwrap();
        assert_eq!(engine.time_masters.generation, u64::MAX);
        assert!(!engine.time_masters.exec.enabled);
        assert!(engine.time_master("TIMEEDIT 3 0 0 1 EXEC ON 1", 0).is_err());
        assert!(engine
            .time_master("TIMEVIEW 4 1", u64::MAX)
            .unwrap()
            .contains("exec=0 exec_ms=10000"));
        assert!(Engine::default()
            .time_master(&format!("TIMEEDIT 5 {} 0 1 EXEC ON 1", u64::MAX), u64::MAX)
            .is_err());
    }
}
