//! Read only fixed local files, on the editor thread. No command, including
//! STATUS, reaches the renderer before the operator confirms a reviewed file.
use super::{history, storage, Editor, Journal, Reply, Session};
use std::{
    fmt::Write,
    path::Path,
    time::{Duration, Instant},
};

const LIFETIME: Duration = Duration::from_secs(120);
const MAX_STEPS: usize = 100_000;
const MAX_LINE: usize = 65_536;
const MAX_SCENE: usize = 16 * 1024 * 1024;
const EXPIRED: &str = "confirmation absente ou périmée, vérifier de nouveau";

#[derive(Clone, Copy, PartialEq, Eq)]
struct Source {
    key: &'static str,
    file: &'static str,
}

const FILES: [Source; 6] = [
    Source {
        key: "SHOW",
        file: "show.journal",
    },
    Source {
        key: "SHOW_BAK",
        file: "show.journal.bak",
    },
    Source {
        key: "AUTO",
        file: "autosave.journal",
    },
    Source {
        key: "AUTO_BAK",
        file: "autosave.journal.bak",
    },
    Source {
        key: "STANDBY",
        file: crate::standby::FILE,
    },
    Source {
        key: "STANDBY_BAK",
        file: "standby.journal.bak",
    },
];

fn source(key: &str) -> Result<Source, String> {
    FILES
        .into_iter()
        .find(|s| s.key == key)
        .ok_or_else(|| "source inconnue".into())
}

fn decimal(raw: &str) -> Result<u64, String> {
    if !raw.is_empty() && raw.len() <= 20 && raw.bytes().all(|b| b.is_ascii_digit()) {
        if let Ok(value) = raw.parse() {
            return Ok(value);
        }
    }
    Err("entier décimal hors limites".into())
}

// Keep valid multipart scene imports. Bound individual lines and the work
// represented by compact BATCH entries before allocating any replay state.
fn within_limits(text: &str) -> bool {
    if text.len() > storage::MAX_BYTES {
        return false;
    }
    let mut lines = text.lines();
    if lines.next().is_some_and(|line| line.len() > MAX_LINE)
        || lines.next_back().is_some_and(|line| line.len() > MAX_LINE)
    {
        return false;
    }
    let mut remaining = MAX_STEPS;
    for line in lines {
        if line.len() > MAX_LINE {
            let Some(items) = line.strip_prefix("PATCHSET ") else {
                return false;
            };
            if line.len() > MAX_SCENE
                || items
                    .split_whitespace()
                    .enumerate()
                    .any(|(n, item)| n >= 1024 || item.len() > MAX_LINE)
            {
                return false;
            }
        }
        let steps = line
            .strip_prefix("BATCH ")
            .map_or(1, |body| 1 + body.matches(';').count());
        let Some(next) = remaining.checked_sub(steps) else {
            return false;
        };
        remaining = next;
    }
    true
}

struct Current {
    text: String,
    entries: usize,
    fixtures: usize,
    cues: usize,
}

impl Current {
    fn inspect(journal: &Journal) -> Result<Self, String> {
        let limit = "journal de travail hors des limites du diagnostic";
        let entries = journal.counts().0;
        if entries > MAX_STEPS {
            return Err(limit.into());
        }
        let text = journal.encode_for_disk()?;
        if !within_limits(&text) {
            return Err(limit.into());
        }
        let cold = Session::decode(&text).map_err(|_| "journal de travail invalide")?;
        let (fixtures, cues) = cold.engine.journal_counts();
        Ok(Self {
            text,
            entries,
            fixtures,
            cues,
        })
    }

    fn compare(&self, raw: &str, entries: usize) -> (&'static str, usize) {
        // Session::decode already checked every operation for canonical replay.
        // Ignore the disk envelope, the END record and the transient redo stack.
        let common = self
            .text
            .lines()
            .skip(1)
            .take(self.entries)
            .zip(raw.lines().skip(1).take(entries))
            .take_while(|(a, b)| a == b)
            .count();
        let relation = match (common == self.entries, common == entries) {
            (true, true) => "SAME",
            (true, false) => "LONGER",
            (false, true) => "SHORTER",
            (false, false) => "DIVERGED",
        };
        (relation, common)
    }
}

struct Row {
    summary: String,
    reviewed: Option<String>,
}

impl Row {
    fn problem(file: Source, state: &str, version: &str, crc: &str, bytes: &str) -> Self {
        Self {
            summary: format!("{}@{state}@{version}@{crc}@{bytes}@-@-@-@-@-", file.key),
            reviewed: None,
        }
    }

    fn read(file: Source, current: &Current) -> Self {
        match storage::read(Path::new(file.file)) {
            Ok(raw) => Self::inspect(file, raw, current),
            Err(error) => {
                // Never include paths, file contents or a platform error in a row.
                let state = match error.as_str() {
                    "journal absent" => "MISSING",
                    "journal non UTF-8" => "UTF8",
                    "journal local supérieur à 128 Mio" => "LIMIT",
                    _ => "UNREADABLE",
                };
                Self::problem(file, state, "-", "-", "-")
            }
        }
    }

    fn inspect(file: Source, raw: String, current: &Current) -> Self {
        let bytes = raw.len().to_string();
        let problem = |state, version, crc| Self::problem(file, state, version, crc, &bytes);
        let mut header = raw
            .lines()
            .next()
            .unwrap_or_default()
            .split_ascii_whitespace();
        let (version, untested) = match (header.next(), header.next()) {
            (Some("LANTERNE"), Some("1")) => ("1", "NONE"),
            (Some("LANTERNE"), Some("2")) => ("2", "-"),
            (Some("LANTERNE"), Some(v)) if v.bytes().all(|b| b.is_ascii_digit()) => {
                return problem("UNSUPPORTED", "-", "-")
            }
            _ => return problem("INVALID", "-", "-"),
        };
        if !within_limits(&raw) {
            return problem("LIMIT", version, untested);
        }
        if version == "2" && !raw.starts_with("LANTERNE 2 CRC32 ") {
            return problem("INVALID", version, "-");
        }
        let crc = if version == "1" { "NONE" } else { "PASS" };
        let Ok(decoded) = Session::decode(&raw) else {
            // Recheck only a failed v2 replay to separate integrity errors from
            // an intact envelope around invalid or nonpersistent instructions.
            return if version == "2" && storage::unpack(&raw).is_err() {
                problem("CHECKSUM", version, "BAD")
            } else {
                problem("INVALID", version, crc)
            };
        };
        let entries = decoded.journal.counts().0;
        let (fixtures, cues) = decoded.engine.journal_counts();
        let (relation, common) = current.compare(&raw, entries);
        Self {
            summary: format!(
                "{}@OK@{version}@{crc}@{bytes}@{entries}@{fixtures}@{cues}@{relation}@{common}",
                file.key
            ),
            reviewed: Some(raw),
        }
    }
}

pub(super) struct Review {
    source: Source,
    revision: u64,
    autosave: bool,
    created: Instant,
    ticket: u64,
    data: String,
}

impl Review {
    fn check(
        &self,
        file: Source,
        revision: u64,
        autosave: bool,
        now: Instant,
    ) -> Result<(), String> {
        if self.source != file
            || self.revision != revision
            || self.autosave != autosave
            // Check the order first. On Windows a negative tick can
            // produce a duration of zero and would renew this ticket.
            || now < self.created
            || now.duration_since(self.created) >= LIFETIME
        {
            return Err(EXPIRED.into());
        }
        Ok(())
    }
}

impl Editor {
    fn recovery_list(&mut self, tag: u64, selected: Option<Source>) -> Reply {
        let action = if selected.is_some() { "CHECK" } else { "SCAN" };
        let current = Current::inspect(&self.journal)?;
        let mut reply = format!(
            "RECOVERY #{tag} {action} revision={} autosave={} entries={} fixtures={} cues={}",
            self.revision,
            if self.autosave { "on" } else { "off" },
            current.entries,
            current.fixtures,
            current.cues,
        );
        if let Some(file) = selected {
            let row = Row::read(file, &current);
            let data = row
                .reviewed
                .ok_or_else(|| format!("source non vérifiée {}", row.summary))?;
            let ticket = history::serial();
            self.checkpoint = Some(history::Review::Recovery(Review {
                source: file,
                revision: self.revision,
                autosave: self.autosave,
                ticket,
                created: Instant::now(),
                data,
            }));
            write!(reply, " ticket={ticket} {}", row.summary).unwrap();
        } else {
            // Never cache all six files. Each engine and body can be dropped
            // before reading the next source.
            for file in FILES {
                write!(reply, " {}", Row::read(file, &current).summary).unwrap();
            }
        }
        Ok(reply)
    }

    fn recovery_apply(&mut self, tag: u64, file: Source, ticket: u64) -> Reply {
        if !matches!(&self.checkpoint, Some(history::Review::Recovery(p)) if p.ticket == ticket) {
            return Err(EXPIRED.into());
        }
        let Some(history::Review::Recovery(p)) = self.checkpoint.take() else {
            return Err(EXPIRED.into());
        };
        let previous = self.revision;
        p.check(file, previous, self.autosave, Instant::now())?;
        if storage::read(Path::new(file.file))
            .map_err(|_| "source indisponible, relire les sauvegardes")?
            != p.data
        {
            return Err("source modifiée, relire les sauvegardes".into());
        }
        // Always use the reviewed bytes. A later replacement by another
        // program cannot substitute an unreviewed journal for this candidate.
        let next = Session::decode(&p.data).map_err(|_| "reconstitution de la source refusée")?;
        let working = self.journal.encode_for_disk()?;
        p.check(file, previous, self.autosave, Instant::now())?;
        drop(p);
        let back = history::return_point(&working)?;
        drop(working);
        // Never remove a confirmed return point even if the renderer dies.
        let swap = self
            .cluster
            .stop()
            .and_then(|()| self.replace(next, false))
            .map_err(|err| format!("{err} back={back}"))?;
        self.transfer.cancel();
        if file.key == "SHOW" {
            self.receipts.loaded(self.revision);
        }
        self.receipts.auto_failed = false;
        self.autosave = false;
        let answer = format!(
            "LOAD RECOVERY #{tag} source={} back={back} autosave=off {swap}",
            file.key
        );
        self.after_edit("RECOVERY", previous, answer)
    }

    fn recovery_operation(&mut self, tag: u64, args: &[&str]) -> Reply {
        if args == ["SCAN"] {
            return self.recovery_list(tag, None);
        }
        if args.first() == Some(&"CHECK") {
            self.checkpoint = None;
        }
        let [op @ ("CHECK" | "APPLY"), rev, key, rest @ ..] = args else {
            return Err("SCAN, CHECK ou APPLY attendu".into());
        };
        if decimal(rev)? != self.revision || self.revision == u64::MAX {
            return Err("révision périmée, relire les sauvegardes".into());
        }
        let file = source(key)?;
        match (*op, rest) {
            ("CHECK", []) => self.recovery_list(tag, Some(file)),
            ("APPLY", [ticket]) => self.recovery_apply(tag, file, decimal(ticket)?),
            _ => Err("arguments de reprise incorrects".into()),
        }
    }

    pub(super) fn recovery_request(&mut self, line: &str) -> Reply {
        let invalid = "RECOVERY #0 demande de reprise mal formée";
        if line.len() > 128 || !line.bytes().all(|b| b == b' ' || b.is_ascii_graphic()) {
            return Err(invalid.into());
        }
        let mut words = line.split_ascii_whitespace();
        if words.next() != Some("RECOVERY") {
            return Err(invalid.into());
        }
        let tag = decimal(words.next_back().ok_or(invalid)?).map_err(|_| invalid)?;
        if self.live_save.writing() {
            return Err(format!("RECOVERY #{tag} {}", super::live_save::BUSY));
        }
        self.recovery_operation(tag, &words.collect::<Vec<_>>())
            .map_err(|message| format!("RECOVERY #{tag} {message}"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn guards_use_the_confirmed_source_and_the_same_operator_context() {
        let created = Instant::now();
        let review = Review {
            revision: 9,
            source: FILES[0],
            autosave: true,
            ticket: 8,
            created,
            data: String::new(),
        };
        assert!(review.check(FILES[0], 9, true, created).is_ok());
        assert!(review
            .check(
                FILES[0],
                9,
                true,
                created + LIFETIME - Duration::from_nanos(1)
            )
            .is_ok());
        assert!(review.check(FILES[0], 9, true, created + LIFETIME).is_err());
        assert!(review.check(FILES[0], 9, false, created).is_err());
        assert!(review.check(FILES[0], 8, true, created).is_err());
        for other in FILES.into_iter().skip(1) {
            assert!(review.check(other, 9, true, created).is_err());
        }
        for delta in [1, 10, 100, 1000, 1_000_000] {
            if let Some(before) = created.checked_sub(Duration::from_nanos(delta)) {
                assert!(before < created);
                assert!(review.check(FILES[0], 9, true, before).is_err());
            }
        }
    }

    #[test]
    fn envelope_integrity_and_valid_reconstruction_are_separate_questions() {
        let current = Current::inspect(&Journal::default()).unwrap();
        let check = |text: String| Row::inspect(FILES[0], text, &current);
        let zero = current.text.clone();
        assert_eq!(
            check(zero.clone()).summary,
            format!("SHOW@OK@1@NONE@{}@0@0@0@SAME@0", zero.len())
        );
        let v2 = storage::pack(&zero).unwrap();
        assert_eq!(check(v2.clone()).reviewed, Some(v2.clone()));
        let changed = v2.replace("END 0", "END 1");
        assert!(check(changed).summary.starts_with("SHOW@CHECKSUM@2@BAD@"));
        for command in [
            "STATUS",
            "GO 1",
            "RELEASE",
            "TC SEEK 42",
            "MIDI OFF",
            "RECOVERY SCAN 5",
        ] {
            let text = format!("LANTERNE 1\n{command}\nEND 1\n");
            assert!(check(text.clone()).reviewed.is_none());
            let result = check(storage::pack(&text).unwrap());
            assert!(result.reviewed.is_none());
            assert!(result.summary.starts_with("SHOW@INVALID@2@PASS@"));
        }
    }

    #[test]
    fn guard_rejects_huge_ordinary_lines_and_oversized_batch_replays() {
        assert!(within_limits("LANTERNE 1\nEND 0\n"));
        let bounded = |line: &str| within_limits(&format!("LANTERNE 1\n{line}\nEND 1\n"));
        assert!(bounded(&"A".repeat(MAX_LINE)));
        assert!(!bounded(&"A".repeat(MAX_LINE + 1)));
        assert!(!bounded(&format!("PATCHSET {}", "A".repeat(MAX_LINE + 1))));
        assert!(bounded(&format!(
            "PATCHSET {}",
            ("A".repeat(90) + " ").repeat(1024)
        )));
        assert!(!bounded(&format!(
            "PATCHSET {}",
            ("A".repeat(90) + " ").repeat(1025)
        )));
        let line = "BATCH CLEAR ; CLEAR\n";
        let prefix = format!("LANTERNE 1\n{}", line.repeat(MAX_STEPS / 2));
        assert!(within_limits(&format!("{prefix}END 50000\n")));
        assert!(!within_limits(&format!("{prefix}CLEAR\nEND 50001\n")));
    }

    #[test]
    fn fixed_keys_never_turn_user_input_into_paths() {
        for file in FILES {
            assert_eq!(source(file.key).unwrap().file, file.file);
        }
        for invalid in [
            "",
            "SHOW.JOURNAL",
            "AUTO/BAK",
            "../SHOW",
            "STANDBY_BAK.",
            "POINT-80",
        ] {
            assert!(source(invalid).is_err());
        }
    }
}
