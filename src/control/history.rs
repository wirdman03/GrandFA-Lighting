//! Versioned history pages and named, create-only checkpoints. The single
//! journal owner handles disk and replay. The renderer sees one replacement.
use super::{storage, Editor, Reply, Session};
use std::{
    fmt::Write,
    fs,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const CAPACITY: usize = 1024;
const LIFETIME: Duration = Duration::from_secs(120);

// One outstanding confirmation per editor. A new check replaces any earlier
// ticket, including one for a different class of file.
pub(super) enum Review {
    Point(Point),
    Recovery(super::recovery::Review),
    Direct(Box<super::direct_load::Review>),
}

pub(super) struct Point {
    revision: u64,
    ticket: u64,
    created: Instant,
    name: Name,
    data: String,
}

struct Name(String);
impl Name {
    // User input is never appended directly to a path. The only variable
    // component of an on-disk filename is canonical, uppercase ASCII hex.
    fn parse(raw: &str) -> Result<Self, String> {
        let invalid = "nom imprimable de 1 à 64 octets UTF-8, encodé en hexadécimal attendu";
        if !(2..=128).contains(&raw.len())
            || raw.len() % 2 != 0
            || !raw
                .bytes()
                .all(|b| b.is_ascii_digit() || matches!(b, b'A'..=b'F'))
        {
            return Err(invalid.into());
        }
        let text = (0..raw.len())
            .step_by(2)
            .map(|i| u8::from_str_radix(&raw[i..i + 2], 16).map_err(|_| invalid))
            .collect::<Result<Vec<_>, _>>()?;
        let text = std::str::from_utf8(&text).map_err(|_| invalid)?;
        if text.trim() != text
            || text.chars().any(|c| {
                c.is_control()
                    || (c != '\\'
                        && c != '\''
                        && c != '"'
                        && c.escape_debug().count() > 1
                        && !matches!(c, '\u{0300}'..='\u{036F}'))
            })
        {
            return Err(invalid.into());
        }
        Ok(Self(raw.to_owned()))
    }
    fn recovery() -> Self {
        let mut raw = String::new();
        for byte in format!("Retour {}", serial()).bytes() {
            write!(raw, "{byte:02X}").unwrap();
        }
        Self(raw)
    }
    fn path(&self) -> PathBuf {
        PathBuf::from(format!("point-{}.journal", self.0))
    }
}

pub(super) fn serial() -> u64 {
    // Correlation within the lifetime of the command worker, never a password.
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_micros() as u64;
    NEXT.fetch_max(now, Ordering::Relaxed);
    NEXT.fetch_add(1, Ordering::Relaxed)
}
fn decimal<T: std::str::FromStr>(text: &str) -> Result<T, String> {
    if text.is_empty() || text.len() > 20 || !text.bytes().all(|c| c.is_ascii_digit()) {
        return Err("nombre décimal attendu".into());
    }
    text.parse().map_err(|_| "valeur hors limites".into())
}
fn scan() -> Result<Vec<(String, u64)>, String> {
    let mut points = Vec::new();
    let io = |_: std::io::Error| "lecture du dossier de spectacle impossible";
    for entry in fs::read_dir(".").map_err(io)? {
        let entry = entry.map_err(io)?;
        let name = entry.file_name();
        let Some(code) = name
            .to_str()
            .and_then(|s| s.strip_prefix("point-"))
            .and_then(|s| s.strip_suffix(".journal"))
        else {
            continue;
        };
        if Name::parse(code).is_err() || !entry.file_type().map_err(io)?.is_file() {
            continue;
        }
        let info = entry.metadata().map_err(io)?;
        if !info.is_file() {
            continue;
        }
        if points.len() == CAPACITY {
            return Err("trop de points, archiver des fichiers hors de ce dossier".into());
        }
        points.push((code.to_owned(), info.len()));
    }
    points.sort_unstable();
    Ok(points)
}

fn create_point(name: &Name, data: &str, recovery: bool) -> Result<(), String> {
    if scan()?.len() >= CAPACITY - usize::from(!recovery) {
        return Err("limite de points atteinte, archiver des fichiers hors de ce dossier".into());
    }
    storage::save_new(&name.path(), data)
}

pub(super) fn return_point(data: &str) -> Result<String, String> {
    let back = Name::recovery();
    create_point(&back, data, true)?;
    Ok(back.0)
}

impl Editor {
    fn check_revision(&self, raw: &str) -> Result<(), String> {
        if decimal::<u64>(raw)? != self.revision {
            return Err("révision périmée, relire l’historique".into());
        }
        Ok(())
    }

    fn read_point(&mut self, raw: &str, tag: u64) -> Reply {
        self.checkpoint = None;
        let name = Name::parse(raw)?;
        let data = storage::read(&name.path())?;
        let entries = Session::decode(&data)?.journal.counts().0;
        let ticket = serial();
        let result = format!(
            "HISTORY #{tag} CHECK name={raw} entries={entries} ticket={ticket} revision={}",
            self.revision
        );
        self.checkpoint = Some(Review::Point(Point {
            revision: self.revision,
            ticket,
            created: Instant::now(),
            name,
            data,
        }));
        Ok(result)
    }
    fn apply_point(&mut self, ticket: u64, tag: u64) -> Reply {
        let expired = "point non vérifié ou confirmation périmée";
        if !matches!(&self.checkpoint, Some(Review::Point(p)) if p.ticket == ticket) {
            return Err(expired.into());
        }
        let Some(Review::Point(p)) = self.checkpoint.take() else {
            return Err(expired.into());
        };
        if p.revision != self.revision || p.created.elapsed() >= LIFETIME {
            return Err(expired.into());
        }
        if storage::read(&p.name.path())? != p.data {
            return Err("le point vérifié a changé".into());
        }
        // Replay the exact reviewed bytes, even if the file is then replaced.
        let next = Session::decode(&p.data)?;
        let back = return_point(&self.journal.encode_for_disk()?)?;
        self.cluster.stop()?;
        let result = self.replace(next, false)?;
        Ok(format!(
            "LOAD HISTORY #{tag} name={} back={} {result}",
            p.name.0, back
        ))
    }
    fn history_operation(&mut self, words: &[&str], tag: u64) -> Reply {
        let revision = self.revision;
        match words {
            [op @ ("PAST" | "FUTURE"), offset] => {
                let start = decimal::<u32>(offset)? as usize;
                let (past, future) = self.journal.counts();
                let mut reply=format!("HISTORY #{tag} {op} start={start} past={past} future={future} revision={revision}");
                for (i, (verb, target)) in self
                    .journal
                    .steps(*op == "FUTURE", start)?
                    .iter()
                    .enumerate()
                {
                    write!(reply, " {}@{verb}@{target}", start + i + 1).unwrap();
                }
                Ok(reply)
            }
            ["PREPARE" | "POLL" | "COMMIT" | "CANCEL", ..] => self.stage_request(words, tag),
            [op @ ("UNDO" | "REDO"), rev, steps] => {
                self.check_revision(rev)?;
                let count = decimal::<u32>(steps)? as usize;
                let next = self.journal.prepare_steps(*op == "REDO", count)?;
                let result = self.replace(next, true)?;
                Ok(format!("{op} HISTORY #{tag} count={count} {result}"))
            }
            ["POINTS" | "SAVE" | "CHECK" | "APPLY", ..] if self.live_save.writing() => {
                Err(super::live_save::BUSY.into())
            }
            ["POINTS", offset] => {
                let start = decimal::<u32>(offset)? as usize;
                let points = scan()?;
                if start > points.len() {
                    return Err("début de page hors liste".into());
                }
                let mut reply = format!(
                    "HISTORY #{tag} POINTS start={start} total={} revision={revision}",
                    points.len()
                );
                for (code, size) in points.iter().skip(start).take(64) {
                    write!(reply, " {code}@{size}").unwrap();
                }
                Ok(reply)
            }
            ["SAVE", rev, raw] => {
                self.check_revision(rev)?;
                create_point(&Name::parse(raw)?, &self.journal.encode_for_disk()?, false)?;
                Ok(format!(
                    "HISTORY #{tag} SAVE name={raw} revision={revision}"
                ))
            }
            ["CHECK", raw] => self.read_point(raw, tag),
            ["APPLY", rev, token] => {
                self.check_revision(rev)?;
                self.apply_point(decimal(token)?, tag)
            }
            _ => Err("opération d’historique invalide".into()),
        }
    }

    pub(super) fn history_request(&mut self, line: &str) -> Reply {
        let err = "HISTORY #0 consultation mal formée";
        if line.len() > 256 || line.contains(['\r', '\n']) {
            return Err(err.into());
        }
        let (line, extended) = lanterne::cue_number::read_version(line);
        let mut parts = line.split_ascii_whitespace();
        if parts.next() != Some("HISTORY") {
            return Err(err.into());
        }
        let raw_tag = parts.next_back().ok_or(err)?;
        let tag = decimal::<u64>(raw_tag).map_err(|_| err)?;
        let parts = parts.collect::<Vec<_>>();
        if matches!(
            parts.first(),
            Some(&("PREPARE" | "POLL" | "COMMIT" | "CANCEL"))
        ) && (tag == 0 || tag.to_string() != raw_tag)
        {
            return Err(err.into());
        }
        let page = matches!(parts.first(), Some(&("PAST" | "FUTURE")));
        if extended && !page {
            return Err(format!("HISTORY #{tag} CUES3 réservé à PAST et FUTURE"));
        }
        let previous = self.revision;
        self.history_operation(&parts, tag)
            .and_then(|answer| {
                if page && !extended && answer.contains('.') {
                    return Err("cue décimale, relire avec CUES3".into());
                }
                let back = answer
                    .split_ascii_whitespace()
                    .find(|f| f.starts_with("back="))
                    .map(str::to_owned);
                self.after_edit("HISTORY", previous, answer)
                    .map_err(|message| {
                        if let Some(name) = back {
                            format!("{message} {name}")
                        } else {
                            message
                        }
                    })
            })
            .map_err(|e| format!("HISTORY #{tag} {e}"))
    }
}
