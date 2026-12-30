//! A passive, exact read-back at the committed playback cursor. The requester
//! supplies dimensions, never a journal or a candidate set of output bytes.
use super::*;
use std::collections::BTreeMap;

pub(super) struct View {
    journal: String,
    frames: BTreeMap<u16, [u8; 512]>,
}

impl Replica {
    pub(super) fn showcheck(&self, line: &str, words: &[&str]) -> Reply<View> {
        let ["SHOWCHECK", "1", revision, id, stamp, length, count] = words else {
            return Err("SHOWCHECK 1 révision tentative date octets univers attendu");
        };
        let bytes = replay_number(length)?;
        let universes = replay_number(count)?;
        if words.join(" ") != line
            || !(17..=SNAPSHOT_LIMIT as u64).contains(&bytes)
            || universes > 32768
        {
            return Err("bornes ou format SHOWCHECK invalides");
        }
        let session = self.replay_session(revision, id, stamp)?;
        // Only a validated journal <= SNAPSHOT_LIMIT can become committed.
        // Volatile orders operate directly on its Engine, never its Journal.
        let journal = session.encode();
        if journal.len() as u64 != bytes {
            return Err("taille de journal différente");
        }
        let frames = session.engine.frames(self.clock_ms);
        if frames.len() as u64 != universes {
            return Err("nombre d'univers différent");
        }
        Ok(View { journal, frames })
    }
}

impl View {
    pub(super) fn send(self, line: &str, writer: &mut impl Write) -> io::Result<()> {
        let mut out = io::BufWriter::new(writer);
        writeln!(out, "OK {line}")?;
        out.write_all(self.journal.as_bytes())?;
        for (universe, data) in self.frames {
            out.write_all(&universe.to_be_bytes())?;
            out.write_all(&data)?;
        }
        out.flush()
    }
}
