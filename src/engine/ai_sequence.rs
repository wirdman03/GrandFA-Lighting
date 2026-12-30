//! One immutable view of a live sequence or group page. Never evaluate or copy a look.
use super::{mixer::Sequence, CueNumber, Engine, Result};
use std::fmt::{self, Display, Write};

const ROWS: usize = 24;
// 12 rows of 64 five-digit FIDs and 160 hex digits of label fit in 8 KiB.
const GROUP_ROWS: usize = 12;

// Keep the wire marker distinct from the zero cursor, including fractional cues.
struct Field<T>(Option<T>);
impl<T: Display> Display for Field<T> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match &self.0 {
            Some(n) => n.fmt(f),
            None => f.write_str("-"),
        }
    }
}

fn name(hex: &str) -> &str {
    if hex.is_empty() {
        "-"
    } else {
        hex
    }
}

fn tracking(seq: &Sequence) -> &'static str {
    if seq.isolated {
        "OFF"
    } else {
        "ON"
    }
}

pub(super) fn positive<T: std::str::FromStr>(raw: &str) -> Option<T> {
    if raw.starts_with('0') || !raw.bytes().all(|c| c.is_ascii_digit()) {
        return None;
    }
    raw.parse().ok()
}

impl Engine {
    pub const AI_GROUP_MEMBERS: usize = 64;

    /// The native PRESET verb can replace an existing level. Never offer
    /// that destructive operation as a create request from the local client.
    pub fn ai_new_dimmer(&self, slot: u16, value: u16) -> Result<String> {
        if self.blind || slot == 0 || self.preset_occupied(slot) {
            return Err("création de dimmer en direct sur une case libre attendue".into());
        }
        Ok(format!("PRESET {slot} DIM {value}"))
    }

    /// Only name a published, previously unnamed object. Slot numbers are
    /// independent across banks. A G outside the palette view is not a target.
    pub fn ai_name_slot(&self, bank: &str, slot: u16, hex: &str) -> Result<String> {
        use super::preset_pools::Bank;
        let (key, verb) = match bank {
            "H" if self.groups.contains_key(&slot) => (Bank::Group, "GROUP"),
            "P" if self.preset_occupied(slot) => (Bank::Preset, "PRESET"),
            "C" if self.colors.contains_key(&slot) => (Bank::Color, "COLORPRESET"),
            "G" if self.pool_palette_attributes(slot).is_some() => (Bank::Palette, "PALETTE"),
            _ => return Err("case absente de la banque".into()),
        };
        if self.blind || self.pool_names.contains_key(&(key, slot)) {
            return Err("case sans nom attendue en direct".into());
        }
        // Never accept the '-' token for deletion. Native LABEL validates
        // the decoded text, including UTF-8, whitespace and control codes.
        if hex.is_empty()
            || hex.len() > 160
            || hex.len() % 2 != 0
            || !hex.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Err("libellé hexadécimal invalide".into());
        }
        Ok(format!("LABEL {verb} {slot} {}", hex.to_ascii_uppercase()))
    }

    /// Check the reviewed list against this exact candidate, preserving grid order.
    pub fn ai_group_matches(&self, id: u16, members: &[u16]) -> bool {
        (1..=Self::AI_GROUP_MEMBERS).contains(&members.len())
            && self.groups.get(&id).map(Vec::as_slice) == Some(members)
    }

    fn ai_groups(&self, out: &mut String, tag: u64, first: u16, limit: usize) {
        let rows = self.groups.range(first..);
        let next = Field(rows.clone().nth(limit).map(|(&n, _)| n));
        write!(out, "AIGROUPS #{tag} first={first} next={next}").unwrap();
        for (&number, ids) in rows.take(limit) {
            let key = (super::preset_pools::Bank::Group, number);
            let title = self.pool_names.get(&key).map_or("-", String::as_str);
            write!(out, " {number}@{}@{title}@", ids.len()).unwrap();
            if ids.len() > Self::AI_GROUP_MEMBERS {
                // A prefix could be mistaken for the entire group.
                out.push('-');
            } else {
                for (index, fid) in ids.iter().enumerate() {
                    if index != 0 {
                        out.push(',');
                    }
                    write!(out, "{fid}").unwrap();
                }
            }
        }
    }

    /// Only the local editor feeds this reader. Tags are correlation identifiers,
    /// not permissions. No CUES3 suffix: these new views always use exact keys.
    pub fn ai_sequence_page(&self, line: &str, revision: u64) -> Result<String> {
        let mut words = line.split_whitespace();
        let verb = match words.next() {
            Some(v @ ("AISEQ" | "AICUES" | "AIGROUPS")) => v,
            _ => return Err("lecture de séquence inconnue".into()),
        };
        let tag = words
            .next()
            .filter(|s| s.len() <= 20)
            .and_then(positive::<u64>)
            .ok_or_else(|| format!("{verb} #0 numéro de requête invalide"))?;
        let maximum = if verb == "AIGROUPS" { GROUP_ROWS } else { ROWS };
        let invalid =
            || format!("{verb} #{tag} syntaxe, début ou limite de 1 à {maximum} incorrects");
        if line.len() > 45 {
            return Err(invalid());
        }
        let id = words.next().and_then(positive::<u16>).ok_or_else(invalid)?;
        let first = if verb == "AICUES" {
            Some(words.next().ok_or_else(invalid)?)
        } else {
            None
        };
        let limit = words
            .next()
            .and_then(positive::<usize>)
            .filter(|&n| n <= maximum)
            .ok_or_else(invalid)?;
        if words.next().is_some() {
            return Err(invalid());
        }

        let sequences = &self.mixer.sequences;
        let mut out = String::with_capacity(384 + 256 * limit);
        if verb == "AIGROUPS" {
            if line != format!("AIGROUPS {tag} {id} {limit}") {
                return Err(invalid());
            }
            self.ai_groups(&mut out, tag, id, limit);
        } else if let Some(first) = first {
            let start = if first == "0" {
                CueNumber::MIN
            } else {
                CueNumber::canonical(first).map_err(|_| invalid())?
            };
            if line != format!("AICUES {tag} {id} {first} {limit}") {
                return Err(invalid());
            }
            let seq = sequences
                .get(&id)
                .ok_or_else(|| format!("AICUES #{tag} séquence absente"))?;
            let rows = seq.cues.range(start..);
            let next = Field(rows.clone().nth(limit).map(|(&n, _)| n));
            let (stamp, live, state) = self.sheet_state_exact(id);
            write!(out, "AICUES #{tag} seq={id} first={first} next={next} live={} stamp={stamp} state={state} tracking={} name={}",
                   Field(live), tracking(seq), name(&seq.name)).unwrap();
            for (&n, cue) in rows.take(limit) {
                // A key can occur in BOTH explicit layers. Do not scan the
                // attributes to count their union as the full SHEET does.
                write!(out, " {n}@{}@{}@", cue.fade, cue.delay).unwrap();
                match cue.follow {
                    Some(ms) => write!(out, "{ms}").unwrap(),
                    None => out.push_str("OFF"),
                }
                write!(
                    out,
                    "@{}@{}@{}@{}",
                    cue.values.len(),
                    cue.adjustments.len(),
                    Field(cue.mapper_cue),
                    name(&cue.name)
                )
                .unwrap();
            }
        } else {
            if line != format!("AISEQ {tag} {id} {limit}") {
                return Err(invalid());
            }
            let rows = sequences.range(id..);
            let next = Field(rows.clone().nth(limit).map(|(&sid, _)| sid));
            write!(out, "AISEQ #{tag} first={id} next={next}").unwrap();
            for (&sid, seq) in rows.take(limit) {
                let (stamp, live, state) = self.sheet_state_exact(sid);
                write!(
                    out,
                    " {sid}@{}@{}@{}@{stamp}@{state}@{}",
                    seq.cues.len(),
                    name(&seq.name),
                    Field(live),
                    tracking(seq)
                )
                .unwrap();
            }
        }
        write!(out, " revision={revision}").unwrap();
        // Reserve "OK ", CR and LF even on the smallest desktop transport.
        if out.len() + 5 > 8192 {
            return Err(format!("{verb} #{tag} réponse trop longue"));
        }
        Ok(out)
    }
}
