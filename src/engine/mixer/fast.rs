//! Explicit single-sequence cuts. Do not put this verb on any durable,
//! macro, remote or replicated-order allowlist.
use super::*;

impl Engine {
    pub(in crate::engine) fn fast_command(&mut self, line: &str, now: u64) -> Result<String> {
        // Parse and resolve everything before touching playback or pending
        // callbacks. No default sequence, lossy ID conversion or fallback GO.
        let syntax = "FAST NEXT|BACK séquence ou FAST GO séquence:cue";
        if line.len() > "FAST GO 65535:9999.999".len() {
            return Err(syntax.into());
        }
        let command = line.to_ascii_uppercase();
        let mut words = command.split(' ');
        let (sid, cue) = match (words.next(), words.next(), words.next(), words.next()) {
            (Some("FAST"), Some(op @ ("NEXT" | "BACK")), Some(raw), None) => {
                let sid = raw
                    .parse::<u16>()
                    .ok()
                    .filter(|&n| n != 0 && n.to_string() == raw)
                    .ok_or("FAST séquence attendue de 1 à 65535")?;
                (sid, self.adjacent(sid, op == "NEXT")?)
            }
            (Some("FAST"), Some("GO"), Some(addr), None) => maps::location(addr)?,
            _ => return Err(syntax.into()),
        };
        self.start_cue(sid, cue, now, Start::Cut)?;
        self.overrides.tick(now);
        if self.launched.is_some() {
            self.timeline.manual(sid);
        }
        Ok(command)
    }
}
