//! Local typed gestures. The desk owns operator approval. A tag correlates a
//! receipt, it never grants permission or substitutes for the show revision.
use super::{edit_alarm, sheet_tag, Editor, Live, Reply};
use lanterne::{engine::Engine, profiles::additive, session::Session};

#[cfg(test)]
mod tests;

enum Gesture {
    Command(String),
    Playback(String),
    Look(Selection, Levels),
}

enum Selection {
    Fixture(u16),
    Group(u16, Vec<u16>),
}

enum Levels {
    Dim(u32),
    Color([u32; 5]),
}

fn level(percent: &str) -> Result<u32, &'static str> {
    percent
        .parse::<u32>()
        .ok()
        .filter(|n| *n <= 100 && n.to_string() == percent)
        .map(|n| (n * 65535 + 50) / 100)
        .ok_or("pourcentage entier attendu de 0 à 100")
}

fn target(raw: &str) -> Result<u16, &'static str> {
    raw.parse::<u16>()
        .ok()
        .filter(|n| *n != 0 && n.to_string() == raw)
        .ok_or("cible attendue de 1 à 65535")
}

fn parse_members(ids: &str) -> Result<Vec<u16>, &'static str> {
    let mut members = Vec::new();
    for text in ids.split(',') {
        let fid = target(text)?;
        if members.len() >= Engine::AI_GROUP_MEMBERS || members.contains(&fid) {
            return Err("liste de projecteurs invalide");
        }
        members.push(fid);
    }
    Ok(members)
}

fn group(number: &str, ids: &str) -> Result<Selection, &'static str> {
    Ok(Selection::Group(target(number)?, parse_members(ids)?))
}

fn stamp(raw: &str) -> Result<u64, &'static str> {
    raw.parse::<u64>()
        .ok()
        .filter(|n| *n != u64::MAX && n.to_string() == raw)
        .ok_or("compteur de lecture invalide")
}

// Only explicit selections reach BATCH. In particular, POOLTOUCH's
// implicit selection and partial compatibility are never used here.
fn preset(
    editor: &mut Editor,
    tag: u64,
    bank: &str,
    slot: u16,
    selection: Selection,
) -> Result<String, &'static str> {
    let unavailable = "copie de travail indisponible";
    let (select, ids): (String, &[u16]) = match &selection {
        Selection::Fixture(fid) => (format!("SELECT {fid}"), std::slice::from_ref(fid)),
        Selection::Group(id, members) => {
            let engine = editor
                .review_copy("AICONTROL", &tag.to_string())
                .map_err(|_| unavailable)?;
            if !engine.ai_group_matches(*id, members) {
                return Err("groupe absent ou modifié");
            }
            (format!("GROUP {id}"), members)
        }
    };
    let steps = if bank == "P" {
        format!("USE {slot}")
    } else {
        editor
            .review_copy("AICONTROL", &tag.to_string())
            .map_err(|_| unavailable)?
            .pool_color_steps_for(bank, slot, ids)
            .ok_or(if bank == "C" {
                "couleur absente"
            } else {
                "palette additive absente ou émetteurs incompatibles"
            })?
    };
    Ok(format!("BATCH {select} ; {steps}"))
}

// Never forward any of the submitted text, even inside a batch. The native
// commands keep their existing programmer, transport and undo semantics.
fn native(editor: &mut Editor, line: &str, tag: u64) -> Result<Gesture, &'static str> {
    let revision = editor.revision;
    let invalid = "geste local invalide";
    if line.len() > 480 || !line.is_ascii() {
        return Err(invalid);
    }
    let (expected, gesture) = line
        .strip_prefix(&format!("AICONTROL {tag} "))
        .and_then(|s| s.split_once(' '))
        .ok_or(invalid)?;
    if revision.to_string() != expected {
        return Err("révision périmée, actualiser le pupitre");
    }
    if line.len() > 96
        && ![
            "GCOLOR ",
            "GINTENSITY ",
            "NEWGROUP ",
            "GPRESET ",
            "NAMESLOT ",
        ]
        .iter()
        .any(|prefix| gesture.starts_with(prefix))
    {
        return Err(invalid);
    }
    let parts: Vec<_> = gesture.split(' ').collect();
    let command = match parts.as_slice() {
        ["NEWPALETTE", slot, values @ ..]
            if revision != u64::MAX && matches!(values.len(), 3 | 4) =>
        {
            let id = target(slot)?;
            let levels = values
                .iter()
                .map(|s| level(s).map(|n| n as u16))
                .collect::<Result<Vec<_>, _>>()?;
            editor
                .review_copy("AICONTROL", &tag.to_string())
                .map_err(|_| "copie de travail indisponible")?
                .plan_color(id, &levels)
                .map_err(|_| "création de palette impossible, vérifier le direct et la case")
        }
        ["NEWDIMMER", raw, percent] if revision != u64::MAX => {
            let (slot, value) = (target(raw)?, level(percent)? as u16);
            editor
                .review_copy("AICONTROL", &tag.to_string())
                .map_err(|_| "copie de travail indisponible")?
                .ai_new_dimmer(slot, value)
                .map_err(|_| "création de dimmer refusée")
        }
        ["NAMESLOT", bank, raw, name] if revision != u64::MAX => {
            let slot = target(raw)?;
            editor
                .review_copy("AICONTROL", &tag.to_string())
                .map_err(|_| "copie de travail indisponible")?
                .ai_name_slot(bank, slot, name)
                .map_err(|_| "premier libellé refusé")
        }
        ["NEWGROUP", number, ids] if revision != u64::MAX => {
            let id = target(number)?;
            let list = parse_members(ids)?
                .iter()
                .map(u16::to_string)
                .collect::<Vec<_>>()
                .join(" ");
            // CREATEGROUPS rejects occupied slots, stores in the supplied
            // order and leaves both the selection and its grid untouched.
            Ok(format!("CREATEGROUPS {id} ALL {list}"))
        }
        ["GINTENSITY", number, percent, ids] if revision != u64::MAX => {
            return Ok(Gesture::Look(
                group(number, ids)?,
                Levels::Dim(level(percent)?),
            ));
        }
        [verb, number, red, green, blue, white, intensity, rest @ ..] if revision != u64::MAX => {
            let selection = match (*verb, rest) {
                ("COLOR", []) => Selection::Fixture(target(number)?),
                ("GCOLOR", [ids]) => group(number, ids)?,
                _ => return Err(invalid),
            };
            return Ok(Gesture::Look(
                selection,
                Levels::Color([
                    level(red)?,
                    level(green)?,
                    level(blue)?,
                    level(white)?,
                    level(intensity)?,
                ]),
            ));
        }
        ["INTENSITY", fid, percent] if revision != u64::MAX => {
            let fid = target(fid)?;
            let level = level(percent)?;
            Ok(format!(
                "SURFEDIT {revision} BATCH SELECT {fid} ; SET DIM {level}"
            ))
        }
        ["PRESET", bank @ ("P" | "C" | "G"), slot, fid] if revision != u64::MAX => preset(
            editor,
            tag,
            bank,
            target(slot)?,
            Selection::Fixture(target(fid)?),
        ),
        ["GPRESET", bank @ ("P" | "C" | "G"), slot, number, ids] if revision != u64::MAX => {
            preset(editor, tag, bank, target(slot)?, group(number, ids)?)
        }
        ["STORE", seq, cue, fade, delay] if revision != u64::MAX => {
            let seq = target(seq)?;
            let cue = lanterne::cue_number::CueNumber::canonical(cue).map_err(|_| invalid)?;
            let time = |raw: &str| {
                raw.parse::<u32>()
                    .ok()
                    .filter(|n| n.to_string() == raw)
                    .ok_or(invalid)
            };
            let (fade, delay) = (time(fade)?, time(delay)?);
            // Native STORE rejects occupied slots and an empty programmer.
            Ok(format!("STORE {seq}:{cue} {fade} {delay}"))
        }
        ["CLEAR"] if revision != u64::MAX => Ok(format!("PROGEDIT {revision} CLEAR")),
        ["PLAYBACK", seq, operation @ ("GO" | "PAUSE" | "OFF"), seen] if revision != u64::MAX => {
            let seq = target(seq)?;
            let seen = stamp(seen)?;
            return Ok(Gesture::Playback(format!(
                "AICONTROL {tag} {revision} PLAYBACK {seq} {operation} {seen}"
            )));
        }
        _ => Err(invalid),
    }?;
    Ok(Gesture::Command(command))
}

impl Live {
    // Called after TEMP expiry, in the same render turn as the native gesture.
    // No second command or background read can silently retarget a GO.
    pub(super) fn ai_playback(&mut self, line: &str, now: u64) -> Reply {
        let invalid = "geste de lecture invalide";
        if line.len() > 96 || !line.is_ascii() {
            return Err(invalid.into());
        }
        let words: Vec<_> = line.split(' ').collect();
        let ["AICONTROL", tag, revision, "PLAYBACK", seq, action, seen] = words.as_slice() else {
            return Err(invalid.into());
        };
        if !sheet_tag(tag) || self.revision == u64::MAX || *revision != self.revision.to_string() {
            return Err("révision périmée, actualiser le pupitre".into());
        }
        let seq = target(seq)?;
        let expected = stamp(seen)?;
        let command = match *action {
            "GO" => format!("NEXT {seq}"),
            "PAUSE" => format!("HOLDSEQ {seq} ON"),
            "OFF" => format!("STOP {seq}"),
            _ => return Err(invalid.into()),
        };
        if self.engine.transport_stamp(seq) != Some(expected) {
            return Err("lecture modifiée, relire lanterne_status".into());
        }
        self.engine.apply(&command, now)
    }
}

impl Editor {
    fn ai_look(&mut self, selection: Selection, levels: Levels) -> Reply {
        // Selection, membership and all profiles refer to one unpublished copy.
        let revision = self.revision;
        let next = Session::decode(&self.journal.encode())?;
        let (step, ids): (String, &[u16]) = match &selection {
            Selection::Fixture(fid) => (format!("SELECT {fid}"), std::slice::from_ref(fid)),
            Selection::Group(id, members) => {
                if !next.engine.ai_group_matches(*id, members) {
                    return Err("groupe absent ou modifié".into());
                }
                (format!("GROUP {id}"), members)
            }
        };

        let mut white = None;
        for &fid in ids {
            let profile = next
                .engine
                .fixture_profile(fid)
                .ok_or("projecteur absent")?;
            if matches!(levels, Levels::Color(_)) {
                if ["R", "G", "B"].iter().any(|a| profile.width(a).is_none())
                    || profile
                        .channels()
                        .iter()
                        .any(|c| additive(c.name) && !matches!(c.name, "R" | "G" | "B" | "W"))
                {
                    return Err("émetteurs RGB ou RGBW uniquement".into());
                }
                let has_white = profile.width("W").is_some();
                if white.replace(has_white).is_some_and(|v| v != has_white) {
                    return Err("mélange RGB et RGBW dans le groupe".into());
                }
            }
            if profile.width("DIM").is_none() {
                return Err("intensité indisponible".into());
            }
        }
        let command = match levels {
            Levels::Dim(dim) => format!("BATCH {step} ; SET DIM {dim}"),
            Levels::Color([r, g, b, w, dim]) => {
                let white = match white {
                    Some(true) => format!(" ; SET W {w}"),
                    Some(false) if w == 0 => String::new(),
                    _ => return Err("blanc non nul sans émetteur W".into()),
                };
                format!("BATCH {step} ; SET R {r} ; SET G {g} ; SET B {b}{white} ; SET DIM {dim}")
            }
        };
        // Same single publication and autosave path as an ordinary BATCH.
        self.live_save.guard(&command)?;
        let (next, description) = next.stage_action(&command)?;
        let result = self.replace(next, true)?;
        self.after_edit(&command, revision, format!("{description} {result}"))
    }

    pub(super) fn ai_control(&mut self, cmd: &str) -> Reply {
        let tag = cmd
            .strip_prefix("AICONTROL ")
            .and_then(|s| s.split(' ').next())
            .filter(|raw| sheet_tag(raw))
            .and_then(|raw| raw.parse::<u64>().ok())
            .ok_or("AICONTROL #0 numéro de requête invalide")?;
        // The editor is the sole journal owner. No edit can interleave with
        // dispatch. Batch replacement checks the revision again at publication.
        let refusal = |reason: &str| format!("AICONTROL #{tag} {reason}");
        let result = match native(self, cmd, tag).map_err(refusal)? {
            Gesture::Command(command) => self.process(&command),
            Gesture::Playback(command) => self.run(&command),
            Gesture::Look(selection, levels) => self.ai_look(selection, levels),
        };
        match result {
            Ok(_) => Ok(format!("AICONTROL #{tag} revision={}", self.revision)),
            Err(e) if e.starts_with("commande appliquée ") => Err(edit_alarm(e, "AICONTROL", tag)),
            Err(e) => Err(refusal(&e)),
        }
    }
}
