//! Read-only assignment menu. Inclusive ID cursors keep sparse catalogs cheap.
use super::*;
use std::fmt::Write;

const SIZE: usize = 32;

fn name(hex: &str) -> &str {
    if hex.is_empty() {
        "-"
    } else {
        hex
    }
}

struct Query {
    tag: u64,
    revision: u64,
    sequence: u16,
    start: CueNumber,
}

impl Query {
    fn parse(line: &str, revision: u64) -> Result<Self> {
        let mut words = line.split_whitespace();
        let verb = words.next();
        let tag = words
            .next()
            .filter(|s| {
                s.len() <= 20 && !s.starts_with('0') && s.bytes().all(|c| c.is_ascii_digit())
            })
            .and_then(|s| s.parse::<u64>().ok())
            .ok_or("ASSIGNLIST #0 numéro de requête invalide")?;
        let invalid = || format!("ASSIGNLIST #{tag} séquence et début de page attendus");
        if line.len() > 48 || verb != Some("ASSIGNLIST") {
            return Err(invalid());
        }
        let sequence = words
            .next()
            .and_then(|s| s.parse::<u16>().ok())
            .ok_or_else(invalid)?;
        let start = words
            .next()
            .and_then(|s| CueNumber::canonical(s).ok())
            .ok_or_else(invalid)?;
        if (sequence == 0 && start.integer().is_none())
            || line != format!("ASSIGNLIST {tag} {sequence} {start}")
        {
            return Err(invalid());
        }
        Ok(Self {
            tag,
            revision,
            sequence,
            start,
        })
    }

    fn render<K: Copy + Ord + std::fmt::Display, T>(
        &self,
        map: &Map<K, T>,
        start: K,
        label: &str,
        active: Option<CueNumber>,
        row: impl Fn(&mut String, K, &T),
    ) -> Result<String> {
        let Self {
            tag,
            revision,
            sequence,
            ..
        } = *self;
        let active = CueField(active);
        let previous = map
            .range(..start)
            .rev()
            .take(SIZE)
            .last()
            .map_or_else(|| "0".to_string(), |(&id, _)| id.to_string());
        let entries = map.range(start..);
        // Count and peek on a cheap copy of the range, never the show.
        let mut peek = entries.clone();
        let rows = peek.by_ref().take(SIZE).count();
        let next = peek
            .next()
            .map_or_else(|| "0".to_string(), |(&id, _)| id.to_string());
        let mut out = String::with_capacity(384 + rows * 192);
        write!(out,
            "ASSIGNLIST #{tag} revision={revision} sequence={sequence} start={start} total={} previous={previous} next={next} name={} active={active} rows={rows}",
            map.len(), name(label)
        ).unwrap();
        for (&id, entry) in entries.take(rows) {
            row(&mut out, id, entry);
        }
        if out.len() + 3 >= 8192 {
            return Err(format!("ASSIGNLIST #{tag} réponse trop longue"));
        }
        Ok(out)
    }
}

impl Engine {
    /// Zero selects sequences. A positive sequence selects only its cues.
    /// No clock advancement, trigger consumption, selection or edit.
    pub fn assign_catalog(&self, line: &str, revision: u64) -> Result<String> {
        let (line, extended) = crate::cue_number::read_version(line);
        let q = Query::parse(line, revision)?;
        let sequences = &self.mixer.sequences;
        let out = if q.sequence == 0 {
            q.render(
                sequences,
                q.start.integer().ok_or("numéro de séquence attendu")?,
                "",
                None,
                |out, id, seq| {
                    let first = CueField(seq.cues.first_key_value().map(|(&id, _)| id));
                    let active = CueField(seq.live.as_ref().map(|p| p.cue));
                    write!(
                        out,
                        " S@{id}@{}@{}@{first}@{active}",
                        name(&seq.name),
                        seq.cues.len()
                    )
                    .unwrap();
                },
            )
        } else {
            let seq = sequences
                .get(&q.sequence)
                .ok_or_else(|| format!("ASSIGNLIST #{} séquence absente", q.tag))?;
            let active = seq.live.as_ref().map(|p| p.cue);
            q.render(&seq.cues, q.start, &seq.name, active, |out, id, cue| {
                write!(out, " C@{id}@{}", name(&cue.name)).unwrap();
            })
        }?;
        crate::cue_number::numeric_view(extended, out, "ASSIGNLIST", q.tag)
    }
}
