//! Closed grammar for sequence metadata. Commands are generated from typed
//! values only. The projection never forwards raw engine or journal output.
use super::{decimal, number, Result};
use crate::{
    actions,
    cue_number::{CueField, CueNumber},
    session::{Journal, Session},
};
use std::{fmt::Write, iter::Peekable, str::SplitAsciiWhitespace};

pub(super) const MAX_STEPS: usize = 16;
pub(super) const MAX_BODY: usize = 2048;
const MAX_HISTORY: usize = 100_000;
const MAX_REPLAY: usize = 16 * 1024 * 1024;
const SHEET_PAGE: u64 = 64;
const FORMAT: &str = "projection de feuille indisponible";

pub(super) fn detached(journal: &Journal) -> Result<Session> {
    if journal.counts().0 > MAX_HISTORY {
        return Err("historique trop long pour la collaboration".into());
    }
    let snapshot = journal.encode();
    if snapshot.len() > MAX_REPLAY {
        return Err("spectacle trop grand pour la collaboration".into());
    }
    Session::decode(&snapshot).map_err(|_| "copie de travail indisponible".into())
}

fn label(value: &str) -> Result<&str> {
    if value == "-" {
        return Ok(value);
    }
    if value.is_empty()
        || value.len() > 160
        || value.len() % 2 != 0
        || !value.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err("nom UTF-8 hexadécimal de 1 à 80 octets attendu".into());
    }
    let bytes = (0..value.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&value[i..i + 2], 16).unwrap())
        .collect::<Vec<_>>();
    let text = std::str::from_utf8(&bytes).map_err(|_| "nom UTF-8 invalide")?;
    if text.trim() != text
        || text.contains("..")
        || !text.chars().all(|c| {
            c.is_alphanumeric()
                || matches!(
                    c,
                    ' ' | '-' | '_' | '.' | ',' | '\'' | '’' | '(' | ')' | '+' | '#'
                )
        })
    {
        return Err("nom hors du profil partagé".into());
    }
    Ok(value)
}

fn public_name(token: &str) -> &str {
    label(token).unwrap_or("HIDDEN")
}

fn cue_id(text: &str) -> Result<(u16, Option<CueNumber>)> {
    let (s, c) = text
        .split_once(':')
        .ok_or("adresse de cue explicite attendue")?;
    Ok((number(s)?, Some(CueNumber::parse_with(c, number)?)))
}
fn part_id(text: &str) -> Result<u16> {
    let id = number(text)?;
    if id > 32 {
        return Err("partie attendue entre 1 et 32".into());
    }
    Ok(id)
}

#[derive(Clone, Copy)]
enum Field {
    SequenceLabel,
    CueLabel,
    PartLabel,
    CueTime,
    PartTime,
    Follow,
    Tracking,
}

struct Step {
    field: Field,
    seq: u16,
    cue: Option<CueNumber>,
    part: u16,
    next: String,
}

impl Step {
    fn parse(text: &str) -> Result<Self> {
        use Field::*;
        let words: Vec<_> = text.split_ascii_whitespace().collect();
        let timing = |f: &str, d: &str| -> Result<String> {
            Ok(format!("{}:{}", decimal::<u32>(f)?, decimal::<u32>(d)?))
        };
        let (field, (seq, cue), part, next) = match words.as_slice() {
            ["LABEL", "SEQ", s, v] => (SequenceLabel, (number(s)?, None), 0, label(v)?.to_owned()),
            ["LABEL", "CUE", a, v] => (CueLabel, cue_id(a)?, 0, label(v)?.to_owned()),
            ["LABEL", "PART", a, p, v] => {
                (PartLabel, cue_id(a)?, part_id(p)?, label(v)?.to_owned())
            }
            ["CUE_TIME", a, f, d] => (CueTime, cue_id(a)?, 0, timing(f, d)?),
            ["PARTTIME", a, p, f, d] => (PartTime, cue_id(a)?, part_id(p)?, timing(f, d)?),
            ["FOLLOW", a, "OFF"] => (Follow, cue_id(a)?, 0, "OFF".to_owned()),
            ["FOLLOW", a, d] => (Follow, cue_id(a)?, 0, decimal::<u32>(d)?.to_string()),
            ["TRACKING", s, v @ ("ON" | "OFF")] => {
                (Tracking, (number(s)?, None), 0, (*v).to_owned())
            }
            _ => return Err("édition de feuille non admise".into()),
        };
        Ok(Self {
            field,
            seq,
            cue,
            part,
            next,
        })
    }

    fn kind(&self) -> &'static str {
        match self.field {
            Field::SequenceLabel => "LABEL_SEQ",
            Field::CueLabel => "LABEL_CUE",
            Field::PartLabel => "LABEL_PART",
            Field::CueTime => "CUE_TIME",
            Field::PartTime => "PARTTIME",
            Field::Follow => "FOLLOW",
            Field::Tracking => "TRACKING",
        }
    }

    fn target(&self) -> String {
        let mut target = self.seq.to_string();
        if let Some(cue) = self.cue {
            write!(target, ":{cue}").unwrap();
        }
        if self.part != 0 {
            write!(target, ":{}", self.part).unwrap();
        }
        target
    }

    fn command(&self) -> String {
        let name = self.kind().replace("LABEL_", "LABEL ");
        let target = if self.part == 0 {
            self.target()
        } else {
            format!("{}:{} {}", self.seq, CueField(self.cue), self.part)
        };
        format!("{name} {target} {}", self.next.replace(':', " "))
    }

    fn before(&self, copy: &mut Session) -> Result<String> {
        use Field::*;
        if matches!(self.field, PartLabel | PartTime) {
            let raw = copy
                .engine
                .apply(&format!("PARTS {}:{} 0 0", self.seq, CueField(self.cue)), 0)
                .map_err(|_| "cue absente")?;
            let parts = raw
                .split_ascii_whitespace()
                .find_map(|w| w.strip_prefix("parts="))
                .ok_or(FORMAT)?;
            for entry in parts.split(',').filter(|&v| v != "-") {
                let fields: Vec<_> = entry.split(':').collect();
                let [id, fade, delay, name] = fields.as_slice() else {
                    return Err(FORMAT.into());
                };
                if number(id)? == self.part {
                    return if matches!(self.field, PartLabel) {
                        Ok(public_name(name).to_owned())
                    } else {
                        Ok(format!("{fade}:{delay}"))
                    };
                }
            }
            return if matches!(self.field, PartTime) {
                Ok("-".into())
            } else {
                Err("partie absente".into())
            };
        }
        let raw = copy
            .engine
            .apply(&format!("SHEET {}", self.seq), 0)
            .map_err(|_| FORMAT)?;
        let mut sheet = Sheet::parse(&raw)?;
        if matches!(self.field, SequenceLabel) {
            return Ok(sheet.name.to_owned());
        }
        if matches!(self.field, Tracking) {
            return Ok(sheet.tracking.to_owned());
        }
        let prefix = format!("{}@", self.cue.ok_or(FORMAT)?);
        let raw_cue = sheet
            .rows
            .find(|row| row.starts_with(&prefix))
            .ok_or("cue absente")?;
        let cue = Cue::parse(raw_cue)?;
        Ok(match self.field {
            CueLabel => cue.name.to_owned(),
            CueTime => format!("{}:{}", cue.fade, cue.delay),
            Follow => cue.follow.to_owned(),
            _ => unreachable!(),
        })
    }
}

pub(super) struct Plan {
    pub body: String,
    steps: Vec<Step>,
}
impl Plan {
    pub fn parse(body: &str) -> Result<Self> {
        if body.is_empty() || body.len() > MAX_BODY {
            return Err("corps attendu de 1 à 2 048 octets".into());
        }
        let normalized = actions::normalize(body).map_err(|_| "liste d’actions non admise")?;
        if normalized.len() > MAX_BODY {
            return Err("lot normalisé au-delà de 2 048 octets".into());
        }
        let mut steps = Vec::new();
        for (i, line) in normalized.split(" ; ").enumerate() {
            if i >= MAX_STEPS {
                return Err("16 éditions au maximum".into());
            }
            let step = Step::parse(line).map_err(|e| format!("action {} refusée ({e})", i + 1))?;
            steps.push(step);
        }
        let body = steps
            .iter()
            .map(Step::command)
            .collect::<Vec<_>>()
            .join(" ; ");
        if body.len() > MAX_BODY || actions::normalize(&body)? != body {
            return Err("lot normalisé trop long ou invalide".into());
        }
        Ok(Self { body, steps })
    }

    pub fn preview(&self, journal: &Journal) -> Result<String> {
        let mut copy = detached(journal)?;
        let mut effects = String::new();
        for (i, step) in self.steps.iter().enumerate() {
            let before = step
                .before(&mut copy)
                .map_err(|e| format!("action {} refusée ({e})", i + 1))?;
            copy.engine
                .apply(&step.command(), 0)
                .map_err(|_| format!("action {} refusée par le moteur", i + 1))?;
            write!(
                effects,
                " {}@{}@{}@{}",
                step.kind(),
                step.target(),
                before,
                step.next
            )
            .unwrap();
        }
        Ok(effects)
    }
}

struct Sheet<'a> {
    name: &'a str,
    tracking: &'a str,
    rows: Peekable<SplitAsciiWhitespace<'a>>,
}
impl<'a> Sheet<'a> {
    fn parse(raw: &'a str) -> Result<Self> {
        let mut rows = raw.split_ascii_whitespace().peekable();
        if rows.next() != Some("SHEET") || !rows.next().is_some_and(|w| w.starts_with("seq=")) {
            return Err(FORMAT.into());
        }
        let tracking = match rows.next() {
            Some("tracking=ON") => "ON",
            Some("tracking=OFF") => "OFF",
            _ => return Err(FORMAT.into()),
        };
        if !rows.next().is_some_and(|w| w.starts_with("live=")) {
            return Err(FORMAT.into());
        }
        let name = rows
            .next_if(|w| w.starts_with("name="))
            .map_or("-", |w| public_name(&w[5..]));
        Ok(Self {
            name,
            tracking,
            rows,
        })
    }
}

/// Explicit allowlist. In particular, neither the raw values count nor the
/// video cue number from the internal sheet is part of the shared row.
struct Cue<'a> {
    number: CueNumber,
    fade: u32,
    delay: u32,
    follow: &'a str,
    name: &'a str,
}
impl<'a> Cue<'a> {
    fn parse(raw: &'a str) -> Result<Self> {
        let mut fields = raw.split('@');
        let number = CueNumber::canonical(fields.next().ok_or(FORMAT)?)?;
        let fade = decimal(fields.next().ok_or(FORMAT)?)?;
        let delay = decimal(fields.next().ok_or(FORMAT)?)?;
        let follow = fields.next().ok_or(FORMAT)?;
        if follow != "OFF" {
            decimal::<u32>(follow)?;
        }
        let _size = fields.next().ok_or(FORMAT)?;
        let _video = fields.next().ok_or(FORMAT)?;
        let name = public_name(fields.next().unwrap_or("-"));
        if fields.next().is_some() {
            return Err(FORMAT.into());
        }
        Ok(Self {
            number,
            fade,
            delay,
            follow,
            name,
        })
    }
}

pub(super) fn sheet(
    journal: &Journal,
    session: u64,
    seq: u16,
    start: u64,
    tag: u64,
    revision: u64,
) -> Result<String> {
    let mut copy = detached(journal)?;
    let raw = copy
        .engine
        .apply(&format!("SHEET {seq}"), 0)
        .map_err(|_| FORMAT)?;
    let sheet = Sheet::parse(&raw)?;
    let mut page = String::new();
    let mut total = 0u64;
    for token in sheet.rows {
        if total >= start && total - start < SHEET_PAGE {
            let row = Cue::parse(token)?;
            write!(
                page,
                " {}@{}@{}@{}@{}",
                row.number, row.fade, row.delay, row.follow, row.name
            )
            .unwrap();
        }
        total += 1;
    }
    let end = start.saturating_add(SHEET_PAGE);
    let next = if end < total {
        end.to_string()
    } else {
        "-".to_owned()
    };
    Ok(format!("COLLAB SHEET #{tag} session={session} seq={seq} name={} tracking={} start={start} total={total} next={next}{page} revision={revision}",sheet.name,sheet.tracking))
}
