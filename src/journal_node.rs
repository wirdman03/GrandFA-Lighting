//! One passive replica, driven exclusively by the gateway over a pair of pipes.
//! No local clock, network or device. Optional local copies require explicit CLI arguments.
mod copies;
pub mod orders;
mod showcheck;
use crate::{
    engine::{Engine, SequenceClock},
    quorum::Snapshot,
    session::Session,
};
pub use copies::cli;
use std::io::{self, BufRead, Read, Write};

pub const HEADER_LIMIT: usize = 4096; // Includes LF.
const SNAPSHOT_LIMIT: usize = 32 * 1024 * 1024; // Same as the standby reader.
type Reply<T> = Result<T, &'static str>;

struct Version {
    key: Snapshot,
    session: Session,
}

#[derive(Default)]
struct Replica {
    committed: Option<Version>,
    pending: Option<Version>,
    highest_id: Option<u64>,
    clock_ms: u64,
    orders: orders::Orders,
    automatic: Vec<orders::Target>,
}

fn number(word: &str) -> Reply<u64> {
    if !word.bytes().all(|b| b.is_ascii_digit()) {
        return Err("entier non signé attendu");
    }
    word.parse().map_err(|_| "entier hors limites")
}

fn key(revision: &str, id: &str) -> Reply<Snapshot> {
    Ok(Snapshot {
        revision: number(revision)?,
        id: number(id)?,
    })
}

// This extension has its own version and canonical numbers. Keep accepting
// the historical argument spellings on the older, independent commands.
fn replay_number(word: &str) -> Reply<u64> {
    if word.len() > 20 || (word.len() > 1 && word.starts_with('0')) {
        return Err("entier de rattrapage non canonique");
    }
    number(word)
}

fn label(version: &Option<Version>) -> String {
    version.as_ref().map_or_else(
        || "-".to_owned(),
        |v| format!("{}:{}", v.key.revision, v.key.id),
    )
}

/// Check only the shape and token boundaries of an uppercase playback order.
/// The engine must still validate slot, duration, address and cue. Serialize
/// these tokens joined by single spaces, never forward the original text.
pub fn volatile(words: &[&str]) -> bool {
    if words.iter().map(|word| word.len()).sum::<usize>() + words.len().saturating_sub(1) > 400
        || words.iter().enumerate().any(|(index, word)| {
            // Only the native GO target and the guarded fader binding are
            // cue numbers. A dot must never reach a time, slot or token.
            if word.contains('.') {
                return !match (words, index) {
                    (["GO", _], 1) => {
                        crate::engine::maps::location(word).is_ok()
                            || crate::cue_number::CueNumber::canonical(word).is_ok()
                    }
                    (["EXEC", _, "MOVE", _, _, _, _], 4) => {
                        crate::engine::maps::location(word).is_ok()
                    }
                    _ => false,
                };
            }
            word.is_empty()
                || !word
                    .bytes()
                    .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit() || b == b':')
        })
    {
        return false;
    }
    matches!(
        words,
        ["GO" | "NEXT" | "BACK", _]
            | ["STOP" | "RELEASE"]
            | ["STOP" | "RELEASE", _]
            | ["STOP", _, _]
            | ["TC", "PLAY" | "PAUSE" | "STOP"]
            | ["TC", "SEEK", _]
            | ["HOLDSEQ", _, "ON" | "OFF"]
            | ["HOLDSEQ", _, "ON" | "OFF", _]
            | ["RATESEQ", _, _, _]
            | ["EXEC", _, "MOVE", _, _, _, _]
            | ["EXEC", _, "GO" | "STOP"]
            | ["EXEC", _, "STOP" | "MOVE" | "FLASH" | "SOLO", _]
    )
}

/// Canonical, bounded reply for comparison by the gateway. Never carry a
/// desk token or a user label. The low generation bit encodes pause.
pub fn rate_fields<N: Copy + std::fmt::Display>(clock: &SequenceClock<N>) -> String {
    if clock.order != 0 && clock.cue.is_none() {
        return "ERR cue décimale, lire sequence_clock_exact".into();
    }
    let follow = clock
        .follow_ms
        .map_or_else(|| "-".into(), |n| n.to_string());
    format!(
        "{} {} {} {} {} {} {} {follow}",
        clock.cue.map_or_else(|| "0".into(), |n| n.to_string()),
        clock.order,
        clock.generation,
        clock.rate,
        clock.elapsed_ms,
        clock.fraction,
        clock.transition_ms
    )
}

/// Keep even a full page of maximum-width counters below one 4096-byte header.
pub const RATE_PAGE_MAX: usize = 16;

pub fn append_rate_row<N: Copy + std::fmt::Display>(output: &mut String, clock: &SequenceClock<N>) {
    use std::fmt::Write;
    write!(
        output,
        " {}@{}",
        clock.sequence,
        rate_fields(clock).replace(' ', "@")
    )
    .unwrap();
}

impl Replica {
    fn install(&mut self, sync: bool, key: Snapshot, body: &[u8]) -> Reply<()> {
        if let Some(pending) = &self.pending {
            if pending.key != key || pending.session.encode().as_bytes() != body {
                return Err("autre préparation en cours");
            }
            // Repeated PREPARE is idempotent. An exact SYNC of the prepared
            // version installs its already validated cold session.
            if sync {
                self.committed = self.pending.take();
                self.automatic.clear();
                self.orders = orders::Orders::default();
            }
            return Ok(());
        }

        let mut repeat_sync = false;
        if let Some(active) = &self.committed {
            if sync && key == active.key {
                if active.session.encode().as_bytes() != body {
                    return Err("contenu différent pour la même révision");
                }
                repeat_sync = true;
            } else if sync {
                if key.revision <= active.key.revision {
                    return Err("rattrapage périmé");
                }
            } else if active.key.revision.checked_add(1) != Some(key.revision) {
                return Err("révision non contiguë");
            }
        }
        if !repeat_sync && self.highest_id.is_some_and(|id| key.id <= id) {
            return Err("identifiant de tentative périmé");
        }

        let text = std::str::from_utf8(body).map_err(|_| "journal UTF-8 invalide")?;
        let session = Session::decode(text).map_err(|_| "journal invalide")?;
        if session.encode().as_bytes() != body {
            return Err("journal non canonique");
        }
        if !repeat_sync {
            self.highest_id = Some(key.id);
        }
        let version = Some(Version { key, session });
        if sync {
            self.committed = version;
            self.automatic.clear();
            self.orders = orders::Orders::default();
        } else {
            self.pending = version;
        }
        Ok(())
    }

    fn resolve(&mut self, commit: bool, key: Snapshot) -> Reply<()> {
        if commit && self.pending.is_none() && self.committed.as_ref().is_some_and(|v| v.key == key)
        {
            return Ok(());
        }
        if self.pending.as_ref().map(|v| v.key) != Some(key) {
            return Err("préparation absente ou différente");
        }
        if commit {
            if let (Some(next), Some(prev)) = (&mut self.pending, &mut self.committed) {
                next.session
                    .engine
                    .inherit_live(&mut prev.session.engine, self.clock_ms);
            }
            self.committed = self.pending.take();
            self.automatic.clear();
        } else {
            self.pending = None;
        }
        Ok(())
    }

    fn live(&mut self, verb: &str, key: Snapshot, now: u64, args: &[&str]) -> Reply<String> {
        if matches!(verb, "EXEC" | "TICK") && self.orders.count() == u64::MAX {
            return Err("nombre d’ordres épuisé");
        }
        let active = self
            .committed
            .as_mut()
            .filter(|v| v.key == key)
            .ok_or("révision inactive")?;
        if now < self.clock_ms {
            return Err("horloge régressive");
        }
        let engine = &mut active.session.engine;
        let header = format!("{verb} {} {} {now}", key.revision, key.id);
        let mut answer = format!("OK {header}");
        match (verb, args) {
            ("EXEC", words) if volatile(words) => {
                let cmd = words.join(" ");
                let outcome = orders::execute(engine, &cmd, now)
                    .map_err(|_| "commande de lecture invalide")?;
                self.automatic.clear();
                self.orders.record(&format!("{header} {cmd}"), outcome);
            }
            ("TICK", []) => {
                // The gateway alone handles any MadMapper launches.
                self.automatic.clear();
                let outcome = orders::drive(engine, now, &mut self.automatic);
                self.orders.record(&header, outcome);
            }
            ("RATEVIEW", [sequence]) => {
                let sid = u16::try_from(number(sequence)?)
                    .ok()
                    .filter(|n| *n != 0)
                    .ok_or("séquence hors limites")?;
                let fields = rate_fields(&engine.sequence_clock_exact(sid, now));
                // Never change the replay cursor or consume notifications.
                return Ok(format!("{answer} {sid} {fields}"));
            }
            ("FRAME", [universe]) => {
                let universe = number(universe)?;
                if !(1..=32768).contains(&universe) {
                    return Err("univers hors limites");
                }
                let frames = engine.frames(now);
                let frame = frames.get(&(universe as u16)).ok_or("univers absent")?;
                self.automatic.clear();
                answer.push_str(&format!(" {universe} "));
                const HEX: &[u8] = b"0123456789ABCDEF";
                answer.reserve(1024);
                for &byte in frame {
                    answer.push(HEX[(byte >> 4) as usize] as char);
                    answer.push(HEX[(byte & 15) as usize] as char);
                }
            }
            _ => return Err("ordre de lecture interdit"),
        }
        let _ = engine.take_launch();
        let _ = engine.take_mapper_cue();
        self.clock_ms = now;
        Ok(answer)
    }

    fn replay_cursor(&self, revision: &str, id: &str, stamp: &str) -> Reply<&Engine> {
        Ok(&self.replay_session(revision, id, stamp)?.engine)
    }

    fn replay_session(&self, revision: &str, id: &str, stamp: &str) -> Reply<&Session> {
        let snapshot = Snapshot {
            revision: replay_number(revision)?,
            id: replay_number(id)?,
        };
        let at = replay_number(stamp)?;
        let version = self
            .committed
            .as_ref()
            .filter(|v| v.key == snapshot)
            .ok_or("publication de rattrapage inactive")?;
        // Certify the exact end of the replay, never a projected future.
        if self.pending.is_some() || self.clock_ms != at {
            return Err("préparation en cours ou curseur de rattrapage différent");
        }
        Ok(&version.session)
    }

    fn marker(&self, words: &[&str]) -> Reply<String> {
        let ["PLAYMARK", "1", revision, id, stamp] = words else {
            return Err("PLAYMARK 1 révision tentative date attendu");
        };
        let (launches, playing) = self.replay_cursor(revision, id, stamp)?.playback_marker();
        Ok(format!(
            "OK PLAYMARK 1 {revision} {id} {stamp} {launches} {playing}"
        ))
    }

    fn rate_page(&self, words: &[&str]) -> Reply<String> {
        let ["RATEPAGE", "1", revision, id, stamp, ids @ ..] = words else {
            return Err("RATEPAGE 1 révision tentative date séquences attendu");
        };
        if !(1..=RATE_PAGE_MAX).contains(&ids.len()) {
            return Err("RATEPAGE requiert 1 à 16 séquences");
        }
        let engine = self.replay_cursor(revision, id, stamp)?;
        let mut reply = format!("OK RATEPAGE 1 {revision} {id} {stamp}");
        let mut last = 0;
        for raw in ids {
            let sid = u16::try_from(replay_number(raw)?).map_err(|_| "séquence hors limites")?;
            if sid <= last {
                return Err("séquences positives en ordre strictement croissant attendues");
            }
            append_rate_row(&mut reply, &engine.sequence_clock_exact(sid, self.clock_ms));
            last = sid;
        }
        Ok(reply)
    }

    fn command(&mut self, words: &[&str]) -> Reply<String> {
        match words {
            ["ORDERPAGE" | "AUTOPAGE", ..] => self.order_page(words),
            ["PLAYMARK", ..] => self.marker(words),
            ["RATEPAGE", ..] => self.rate_page(words),
            ["STATUS"] => Ok(format!(
                "OK STATUS committed={} pending={} clock_ms={}",
                label(&self.committed),
                label(&self.pending),
                self.clock_ms
            )),
            [verb @ ("COMMIT" | "ABORT"), rev, id] => {
                let key = key(rev, id)?;
                self.resolve(*verb == "COMMIT", key)?;
                Ok(format!("OK {verb} {} {}", key.revision, key.id))
            }
            [verb @ ("EXEC" | "TICK" | "FRAME" | "RATEVIEW"), rev, id, now, args @ ..] => {
                self.live(verb, key(rev, id)?, number(now)?, args)
            }
            _ => Err("ordre inconnu ou incomplet"),
        }
    }
}

fn stop(writer: &mut impl Write, message: &str) -> io::Result<()> {
    writeln!(writer, "ERR {message}")?;
    writer.flush()
}

/// Serve one gateway connection from an empty, disarmed state. Each reply is
/// flushed before fetching another header. On ambiguous framing close the
/// connection instead of interpreting trailing payload bytes as commands.
pub fn serve(reader: impl BufRead, writer: impl Write) -> io::Result<()> {
    run(reader, writer, None)
}

fn run(
    mut reader: impl BufRead,
    mut writer: impl Write,
    copy: Option<&std::path::Path>,
) -> io::Result<()> {
    let mut replica = Replica::default();
    let mut header = Vec::new();
    loop {
        header.clear();
        let read = reader
            .by_ref()
            .take(HEADER_LIMIT as u64 + 1)
            .read_until(b'\n', &mut header)?;
        if read == 0 {
            return Ok(());
        }
        if read > HEADER_LIMIT
            || header.pop() != Some(b'\n')
            || !header.iter().all(|b| b.is_ascii_graphic() || *b == b' ')
        {
            return stop(&mut writer, "en-tête invalide");
        }
        let line = std::str::from_utf8(&header).expect("printable ASCII");
        let words: Vec<_> = line.split_ascii_whitespace().collect();
        match words.as_slice() {
            ["SHOWCHECK", ..] => match replica.showcheck(line, &words) {
                Ok(view) => view.send(line, &mut writer)?,
                Err(e) => writeln!(writer, "ERR {e}")?,
            },
            ["EXECGROUP", ..] => {
                // This process is a disposable replica. A domain error may
                // follow a valid prefix. Never continue on partial playback,
                // return a prefix receipt, or expose the failed command.
                let Ok(answer) = replica.exec_group(line, &words) else {
                    return stop(&mut writer, "EXECGROUP 1 refusé, copie retirée");
                };
                writeln!(writer, "{answer}")?;
            }
            ["QUIT"] => {
                writeln!(writer, "OK QUIT")?;
                return writer.flush();
            }
            [verb @ ("PREPARE" | "SYNC"), rev, id, len] => {
                let (Ok(key), Ok(size)) = (key(rev, id), number(len)) else {
                    return stop(&mut writer, "en-tête de transfert invalide");
                };
                if size > SNAPSHOT_LIMIT as u64 {
                    return stop(&mut writer, "instantané supérieur à 32 Mio");
                }
                let mut body = vec![0; size as usize];
                if let Err(e) = reader.read_exact(&mut body) {
                    if e.kind() == io::ErrorKind::UnexpectedEof {
                        return stop(&mut writer, "instantané tronqué");
                    }
                    return Err(e);
                }
                match replica.install(*verb == "SYNC", key, &body) {
                    Ok(()) => {
                        writeln!(writer, "OK {verb} {} {} {size}", key.revision, key.id)?;
                        writer.write_all(&body)?;
                    }
                    Err(e) => writeln!(writer, "ERR {e}")?,
                }
            }
            [verb, ..]
                if verb.eq_ignore_ascii_case("PREPARE") || verb.eq_ignore_ascii_case("SYNC") =>
            {
                return stop(&mut writer, "en-tête de transfert invalide");
            }
            other => {
                // An echoed PREPARE, a catch-up SYNC or a duplicate COMMIT does
                // not attest that a fresh pending revision was just committed.
                let persist =
                    copy.filter(|_| matches!(other, ["COMMIT", _, _]) && replica.pending.is_some());
                match replica.command(other) {
                    Ok(reply) => {
                        if let Some(path) = persist {
                            let active = replica.committed.as_ref().expect("accepted COMMIT");
                            if crate::storage::save(path, &active.session.encode()).is_err() {
                                // Never continue with an in-memory decision whose
                                // local durability could not be confirmed.
                                return stop(&mut writer, "copie locale incertaine");
                            }
                        }
                        writeln!(writer, "{reply}")?
                    }
                    Err(e) => writeln!(writer, "ERR {e}")?,
                }
            }
        }
        writer.flush()?;
    }
}
