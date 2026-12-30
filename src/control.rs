mod actions;
mod ai;
mod calibration;
mod collaboration;
mod cue_outputs;
mod desk_view;
mod direct_load;
mod fast;
mod group_pool;
mod history;
mod history_stage;
mod line_time;
mod live_save;
mod load_cue;
mod midi_remap;
mod motion;
#[cfg(test)]
mod mtc_stop;
#[cfg(test)]
mod mtc_tests;
mod pixels;
mod playtrack;
mod pool_view;
mod preset_batch;
#[cfg(test)]
mod program_cycle_steps;
#[cfg(test)]
mod program_measure;
#[cfg(test)]
mod program_mute;
#[cfg(test)]
mod program_phase;
#[cfg(test)]
mod program_speed;
#[cfg(test)]
mod program_steps;
mod recipe_batch;
mod recovery;
mod remote_test;
mod renumber;
#[cfg(test)]
mod route_rearm;
#[cfg(test)]
mod test_editor;
#[cfg(test)]
mod time_masters;
mod timeline;
mod universal;
mod usb_link;
mod wing;
use crate::{changes::Measurements, mapper::Mapper};
use lanterne::{
    engine::Engine,
    session::{persistent, save, Journal, Session},
    storage,
};
use std::sync::{Arc, Mutex};
use std::{
    io::{self, BufRead},
    path::Path,
    sync::mpsc::{self, SyncSender},
};

pub struct Trigger {
    pub id: u64,
    pub cue: u32,
    pub issued: std::time::Instant,
    pub live: std::sync::Weak<u64>,
}
type Reply = Result<String, String>;

// Autosave can fail *after* the change is committed. Keep the common alarm
// prefix for every desk, and correlate it only on the editor that accepted
// this operation. A revision alone could belong to a different command.
// The suffix contains neither OSC paths nor operator-supplied values.
fn edit_alarm(error: String, operation: &'static str, tag: u64) -> String {
    if error.starts_with("commande appliquée ") {
        format!("{error} [{operation} #{tag}]")
    } else {
        error
    }
}
pub type Channel = SyncSender<(Request, SyncSender<(Reply, Option<Trigger>)>)>;
pub enum Request {
    UsbLink(crate::serial::link::Action),
    Moment {
        revision: u64,
        next: Box<lanterne::engine::Moment>,
        retire: SyncSender<Box<lanterne::engine::Moment>>,
    },
    Line(String),
    MidiCue(cue_outputs::Instruction),
    MidiPlans(cue_outputs::Instruction),
    MtcPosition(SyncSender<crate::midi_hub::Sample>),
    Audio(line_time::Instruction),
    Universal {
        revision: u64,
        edit: lanterne::engine::UniversalEdit,
        stage: Option<universal::Staged>,
    },
    Renumber {
        revision: u64,
        expires: std::time::Instant,
        stage: Box<lanterne::engine::RenumberStage>,
        retire: SyncSender<Box<lanterne::engine::RenumberStage>>,
    },
    RecipeMerge {
        revision: u64,
        batch: lanterne::engine::RecipeMerge,
        retire: SyncSender<lanterne::engine::RecipeMerge>,
    },
    Calibration {
        revision: u64,
        candidate: Box<Engine>,
        retire: SyncSender<Box<Engine>>,
    },
    MapRename {
        revision: u64,
        batch: lanterne::engine::maps::Rename,
        retire: SyncSender<lanterne::engine::maps::Rename>,
    },
    MapLookup {
        revision: u64,
        location: lanterne::engine::CueAddress,
        answer: SyncSender<lanterne::engine::maps::Edition>,
    },
    Replace {
        revision: u64,
        next: Box<Engine>,
        keep: bool,
        retire: SyncSender<Box<Engine>>,
    },
    MidiRemap(midi_remap::Operation),
    Quit,
}

// Tagged requests from the sequence sheet never become journal entries.
// Keep the plain SHEET and the existing PARTEDIT dialect intact.
fn sheet_tag(raw: &str) -> bool {
    raw.len() <= 20
        && !raw.starts_with('0')
        && raw.bytes().all(|b| b.is_ascii_digit())
        && raw.parse::<u64>().is_ok()
}

fn sheet_edit(command: &str) -> bool {
    if command.len() > 96 || !command.is_ascii() {
        return false;
    }
    let id = |s: &str| sheet_tag(s) && s.parse::<u16>().is_ok();
    let address = |s: &str| lanterne::engine::maps::location(s).is_ok();
    let ms = |s: &str| s == "0" || (sheet_tag(s) && s.parse::<u32>().is_ok());
    match command.split(' ').collect::<Vec<_>>().as_slice() {
        ["CUE_TIME", cue, fade, delay] => address(cue) && ms(fade) && ms(delay),
        ["FOLLOW", cue, delay] => address(cue) && (*delay == "OFF" || ms(delay)),
        ["TRACKING", seq, "ON" | "OFF"] => id(seq),
        _ => false,
    }
}

#[derive(Default)]
pub struct Live {
    pub midi_cues: cue_outputs::Mixer,
    wing: wing::Readings,
    fast: fast::Readings,
    audio: Option<Box<line_time::Monitor>>,
    load_cue: load_cue::Preparation,
    preset_review: Option<Box<preset_batch::Review>>,
    pixel_signals: pixels::Signals,
    pub engine: Box<Engine>,
    pub revision: u64,
}
impl Live {
    fn changed(&mut self) {
        self.wing.invalidate();
        self.fast.invalidate();
        self.load_cue.invalidate();
        self.pixel_signals.invalidate();
        self.preset_review = None;
        self.midi_cues.clear();
        self.revision += 1;
    }
    // Guard the requested edit and apply it in the same render-loop turn.
    // Only the canonical inner command reaches the journal.
    fn guarded(&mut self, view: &str, payload: &str, now: u64) -> Reply {
        let (revision, command) = payload
            .trim_start()
            .split_once(' ')
            .ok_or("révision et commande attendues")?;
        if revision.parse::<u64>().ok() != Some(self.revision) {
            return Err("révision périmée, actualiser la vue".into());
        }
        let command = command.trim_start();
        let command = if view == "REFEDIT" {
            let (marker, action) = command.split_once(' ').ok_or("état des lectures attendu")?;
            let (serial, count) = self.engine.playback_marker();
            if marker != format!("{serial}:{count}") {
                return Err("lectures modifiées, actualiser les usages du preset".into());
            }
            action.trim_start()
        } else {
            command
        };
        let verb = command.split_whitespace().next().ok_or("commande vide")?;
        match (view, verb) {
            ("CALIBEDIT", "CALIBRATE" | "HOME" | "CURVE" | "CELL" | "INHIBIT" | "EXEMPT")
                if command.len() <= 4096 =>
            {
                self.engine.apply(command, now)
            }
            ("GRIDEDIT", "CREATEGROUPS") if revision == self.revision.to_string() => {
                self.create_groups(command, now)
            }
            ("GRIDEDIT", "GRID")
                if self.revision == u64::MAX
                    || (command
                        .split_whitespace()
                        .nth(2)
                        .is_some_and(|arg| arg.eq_ignore_ascii_case("SIGNED"))
                        && revision != self.revision.to_string()) =>
            {
                Err("révision de grille invalide".into())
            }
            ("GRIDEDIT", "SELECT" | "GRID" | "DISTRIBUTE" | "GROUP" | "STOREGROUP" | "SET")
                if command.len() <= 60000 =>
            {
                self.engine.apply(command, now)
            }
            ("ROUTEREARM", "REARM") if command.len() <= 4096 => {
                self.engine.route_rearm(command, now)
            }
            ("ROUTEEDIT", "ROUTE" | "UNROUTE" | "FORWARD" | "UNFORWARD")
                if command.len() <= 4096 =>
            {
                self.engine.apply(command, now)
            }
            ("MIXEDIT", "FADER") if command.len() <= 96 && command.contains("IFLEVEL") => {
                if self.revision == u64::MAX || revision != self.revision.to_string() {
                    return Err("révision du fader invalide".into());
                }
                let words: Vec<_> = command.split(' ').collect();
                let ["FADER", sid, value, "IFLEVEL", seen] = words.as_slice() else {
                    return Err("fader et niveau de référence attendus".into());
                };
                let decimal = |s: &str| {
                    s.parse::<u16>()
                        .ok()
                        .filter(|n| n.to_string() == s)
                        .ok_or("niveau ou séquence invalide")
                };
                self.engine
                    .set_observed_fader(decimal(sid)?, decimal(seen)?, decimal(value)?, now)
            }
            (
                "MIXEDIT",
                "MODE" | "SOFT" | "PRIORITY" | "FADER" | "PLAYGROUP" | "PLAYMASTER" | "MASTER",
            ) if command.len() <= 4096 => self.engine.apply(command, now),
            ("MCEDIT", "MCSET" | "MCDROP") if command.len() <= 512 => {
                self.engine.apply(command, now)
            }
            ("SCENEEDIT", "POSITION") if command.len() <= 4096 => self.engine.apply(command, now),
            ("MAPEDIT", "MAPSET" | "MAPDROP") if command.len() <= 4256 => {
                self.engine.apply(command, now)
            }
            ("RECEDIT", "ROW" | "UNROW" | "COOK") if command.len() <= 4096 => {
                self.engine.apply(command, now)
            }
            (
                "PARTEDIT",
                "PARTTIME" | "PARTSET" | "PARTDROP" | "TIME" | "UNTIME" | "LABEL" | "MOVECUE"
                | "COPYCUE" | "DELETECUE",
            ) if command.len() <= 4096 => self.engine.apply(command, now),
            ("PARTEDIT", tag) if sheet_tag(tag) => {
                let edit = command[tag.len()..]
                    .strip_prefix(' ')
                    .ok_or("édition de feuille attendue")?;
                if self.revision == u64::MAX
                    || revision != self.revision.to_string()
                    || !sheet_edit(edit)
                {
                    return Err("temps, enchaînement ou tracking de feuille invalide".into());
                }
                self.engine.apply(edit, now)
            }
            ("PARTEDIT", "SELECT")
                if command.len() <= 4096
                    && command.split_whitespace().count() <= 129
                    && command
                        .split_whitespace()
                        .skip(1)
                        .all(|word| word.parse::<u16>().is_ok()) =>
            {
                self.engine.apply(command, now)
            }
            ("REFEDIT", "UNPRESET") if command.len() <= 64 => self.engine.apply(command, now),
            ("REFEDIT", "PRESETLOT") if command.len() <= 4096 => self.commit_presets(command, now),
            (
                "PROGEDIT",
                "DIRECT" | "PTIME" | "PPHASE" | "PSPEED" | "PSMASTER" | "PMEASURE" | "PSTEP"
                | "PCSTEP" | "SETLINKED" | "SETCELLS" | "PROGMUTE",
            ) if self.revision == u64::MAX || revision != self.revision.to_string() => {
                Err("révision du programmeur invalide".into())
            }
            ("PROGEDIT", _) if command.len() <= 4096 => self.engine.program_edit(command, now),
            _ => Err("édition interdite dans cette vue ou commande trop longue".into()),
        }
    }

    pub fn apply(&mut self, req: Request, now: u64) -> Reply {
        // A desk query must not expire an executor lease or consume a
        // pending launch, even on rejection. The next render still ticks it.
        if let Request::Line(line) = &req {
            if line.starts_with("AI") {
                match line.split_whitespace().next() {
                    Some("AISEQ" | "AICUES" | "AIGROUPS") => {
                        return self.engine.ai_sequence_page(line, self.revision)
                    }
                    Some("AIFIXTURE") => {
                        return self.engine.ai_fixture_output(line, self.revision, now)
                    }
                    _ => {}
                }
            }
        }
        self.engine.expire_temporary(now);
        match req {
            Request::UsbLink(_) => Err("liaison USB indisponible hors transport".into()),
            Request::Audio(command) => self.audio_command(command, now),
            Request::MtcPosition(reply) => {
                reply
                    .try_send(crate::midi_hub::Sample::read(&self.engine, now))
                    .map_err(|_| "lecture de position interrompue")?;
                Ok(String::new())
            }
            Request::MidiRemap(op) => self.midi_remap(op),
            Request::MidiCue(command) => {
                self.midi_cues
                    .apply(command, &self.engine, self.revision, false)
            }
            Request::MidiPlans(command) => {
                self.midi_cues
                    .apply(command, &self.engine, self.revision, true)
            }
            Request::Line(line) => {
                let mut fields = line.split_whitespace();
                let verb = fields.next().unwrap_or_default();
                if verb == "STATUS" {
                    let (body, extended) = lanterne::cue_number::read_version(&line);
                    if !body.split_whitespace().eq(["STATUS"]) {
                        return Err("STATUS argument inattendu".into());
                    }
                    let report = self.engine.status_view(extended)?;
                    return Ok(format!("{report} revision={}", self.revision));
                }
                if verb == "TC" && fields.clone().next() == Some("LIST") {
                    let (body, extended) = lanterne::cue_number::read_version(&line);
                    if !body.split_whitespace().eq(["TC", "LIST"]) {
                        return Err("TC LIST argument inattendu".into());
                    }
                    return self.engine.timeline.cue_list(extended);
                }
                if verb == "PATCHVIEW" {
                    if let (Some(u), Some(tag), Some("REV"), None) =
                        (fields.next(), fields.next(), fields.next(), fields.next())
                    {
                        return self.engine.patch_snapshot(u, tag, self.revision);
                    }
                }
                if matches!(verb, "PRESETPLAN" | "PRESETPAGE") {
                    return self.engine.universal_view(&line, self.revision);
                }
                if verb.eq_ignore_ascii_case("CREATEPRESETS")
                    || verb.eq_ignore_ascii_case("COLORPRESET")
                {
                    return Err("utiliser PRESETEDIT avec sa révision et son ticket".into());
                }
                if verb == "GROUPPAGE" {
                    return self.engine.group_page(&line, self.revision);
                }
                if matches!(verb, "CREATEGROUPS" | "GROUPEDIT") {
                    let statement = self.create_groups(&line, now)?;
                    self.changed();
                    return Ok(statement);
                }
                if matches!(verb, "FASTVIEW" | "FASTEXEC") {
                    return self
                        .fast
                        .command(&mut self.engine, &line, self.revision, now);
                }
                if verb == "ASSIGNLIST" {
                    return self.engine.assign_catalog(&line, self.revision);
                }
                if verb == "PLAYBACKS" {
                    return wing::playbacks(&self.engine, &line, self.revision, now);
                }
                if verb == "REMOTE" {
                    let (body, extended) = lanterne::cue_number::read_version(&line);
                    if body.split_whitespace().eq(["REMOTE", "LIST"]) {
                        let answer = self.engine.apply(body, now)?;
                        if !extended && answer.contains('.') {
                            return Err("REMOTE LIST cue décimale, relire avec CUES3".into());
                        }
                        return Ok(answer);
                    }
                    if body.split_whitespace().nth(1) == Some("LIST") {
                        return self.remote_list(&line, now);
                    }
                    if body.split_whitespace().nth(1) == Some("EDIT") {
                        let record = self.remote_edit(&line, now)?;
                        self.changed();
                        return Ok(record);
                    }
                    if let Some(answer) = self.remote_simulation(&line, now) {
                        return answer;
                    }
                }
                if matches!(verb, "PLAYTRACK" | "ROUTEMIX") {
                    return self.attribute_snapshot(verb, &line, now);
                }
                if verb == "PCSTEPVIEW" {
                    return self.engine.program_cycle_step_view(&line, self.revision);
                }
                if verb == "PSTEPVIEW" {
                    return self.engine.program_step_view(&line, self.revision);
                }
                if verb == "PMEASUREVIEW" {
                    return self.engine.program_measure_view(&line, self.revision);
                }
                if verb == "PSPEEDVIEW" {
                    return self.engine.program_speed_view(&line, self.revision);
                }
                if verb == "PPHASEVIEW" {
                    return self.engine.program_phase_view(&line, self.revision);
                }
                if verb == "PTIMEVIEW" {
                    return self.engine.program_time_view(&line, self.revision);
                }
                if [
                    "PTIME", "PPHASE", "PSPEED", "PSMASTER", "PMEASURE", "PSTEP", "PCSTEP",
                ]
                .iter()
                .any(|v| verb.eq_ignore_ascii_case(v))
                {
                    return Err(format!(
                        "{verb} utiliser PROGEDIT avec la révision du programmeur"
                    ));
                }
                if verb == "ATVIEW" {
                    return self.engine.at_view(&line, self.revision);
                }
                if verb == "ENCVIEW" {
                    return self.engine.encoder_view(&line, self.revision, now);
                }
                if matches!(verb, "TIMEVIEW" | "TIMEEDIT") {
                    let answer = self.engine.time_master(&line, self.revision)?;
                    if verb == "TIMEEDIT" && line.split(' ').nth(5) != Some("PROG") {
                        self.load_cue.invalidate();
                    }
                    return Ok(answer);
                }
                if verb == "PROGCLOCK" {
                    return self.engine.program_clock(&line, self.revision, now);
                }
                if verb == "SURFLAYER" {
                    return self.engine.surface_layer(&line, self.revision, now);
                }
                if verb == "SURFACE" {
                    return self.engine.surface_view(&line, self.revision, now);
                }
                if verb == "DESKVIEW" {
                    return self.desk_snapshot(&line, now);
                }
                if verb == "AICONTROL" {
                    return self.ai_playback(&line, now);
                }
                if verb == "LOADCUE" {
                    return self
                        .load_cue
                        .command(&mut self.engine, self.revision, &line, now);
                }
                if verb == "WING" {
                    let (body, extended) = lanterne::cue_number::read_version(&line);
                    if body.split_whitespace().eq(["WING"]) {
                        let view = self
                            .engine
                            .wing_window(lanterne::engine::PlaybackWindow::STANDARD);
                        if !extended && view.contains('.') {
                            return Err("WING cue décimale, relire avec CUES3".into());
                        }
                        return Ok(view);
                    }
                    return self.wing.view(&mut self.engine, &line, self.revision, now);
                }
                if verb == "EXEC" && self.wing.guards(&line) {
                    return self
                        .wing
                        .execute(&mut self.engine, &line, self.revision, now);
                }
                if verb == "WINGEDIT" {
                    let statement =
                        self.wing
                            .assignment(&mut self.engine, &line, self.revision, now)?;
                    self.changed();
                    return Ok(statement);
                }
                if matches!(
                    verb,
                    "PARTS" | "RECIPES" | "RATEVIEW" | "HOLDVIEW" | "MIXVIEW" | "REFS"
                ) {
                    // These grammars carry cue numbers but no other decimals.
                    // The bare, untagged CLI still receives the native text.
                    let (body, extended) = lanterne::cue_number::read_version(&line);
                    let mut answer = self.engine.apply(body, now)?;
                    if let Some(tag) = answer
                        .split_ascii_whitespace()
                        .nth(1)
                        .and_then(|s| s.strip_prefix('#'))
                    {
                        if !extended && answer.contains('.') {
                            return Err(format!("{verb} #{tag} cue décimale, relire avec CUES3"));
                        }
                        if verb == "REFS" {
                            let (serial, count) = self.engine.playback_marker();
                            answer.push_str(&format!(" playback={serial}:{count}"));
                        }
                        if matches!(verb, "PARTS" | "RECIPES" | "MIXVIEW" | "REFS") {
                            answer.push_str(&format!(" revision={}", self.revision));
                        }
                    }
                    return Ok(answer);
                }
                if verb == "SHEET" {
                    if let (Some(seq), Some(tag)) = (fields.next(), fields.next()) {
                        if !sheet_tag(tag) {
                            return Err("SHEET numéro de requête invalide".into());
                        }
                        let extended = match fields.next() {
                            Some("CUES3") if fields.next().is_none() => true,
                            None => false,
                            _ => return Err(format!("SHEET #{tag} syntaxe invalide")),
                        };
                        if !sheet_tag(seq) || seq.parse::<u16>().is_err() {
                            return Err(format!("SHEET #{tag} séquence attendue de 1 à 65535"));
                        }
                        let mut reply = self.engine.apply(&format!("SHEET {seq}"), now)?;
                        reply.insert_str("SHEET ".len(), &format!("#{tag} "));
                        reply.push_str(&format!(" revision={}", self.revision));
                        return lanterne::cue_number::numeric_view(extended, reply, "SHEET", tag);
                    }
                }
                match verb {
                    "OVERRIDE" => return self.engine.override_command(&line, self.revision, now),
                    "PIXELSIGNAL" | "PIXELRESET" => {
                        return self.pixel_signals.command(
                            &mut self.engine,
                            self.revision,
                            verb,
                            &line,
                            now,
                        )
                    }
                    "REARM" | "ROUTEREARM" | "RELEASE" => self.pixel_signals.invalidate(),
                    _ => {}
                }
                let mut answer = match line.split_once(' ') {
                    Some((
                        view @ ("MCEDIT" | "SCENEEDIT" | "MAPEDIT" | "CALIBEDIT" | "GRIDEDIT"
                        | "PROGEDIT" | "REFEDIT" | "RECEDIT" | "PARTEDIT" | "ROUTEEDIT"
                        | "ROUTEREARM" | "MIXEDIT"),
                        payload,
                    )) => self
                        .guarded(view, payload, now)
                        .map_err(|e| format!("{view} {e}"))?,
                    _ => match line.split_whitespace().next() {
                        Some(op) if op.eq_ignore_ascii_case("REFPLAN") => {
                            self.review_presets(&line, now)?
                        }
                        Some(op) if op.eq_ignore_ascii_case("MAPRENAME") => {
                            return Err("MAPRENAME utiliser MAPCHANGE".into())
                        }
                        Some(op) if op.eq_ignore_ascii_case("PRESETLOT") => {
                            return Err("PRESETLOT utiliser REFPLAN puis REFEDIT".into())
                        }
                        _ => self.engine.apply(&line, now)?,
                    },
                };
                if persistent(&line) {
                    self.changed();
                } else if answer.starts_with("PAGE ") {
                    self.wing.invalidate();
                    self.fast.invalidate();
                } else if matches!(answer.as_str(), "RELEASE" | "STOP ALL") {
                    self.wing.invalidate();
                    self.fast.invalidate();
                    self.load_cue.invalidate();
                    self.pixel_signals.invalidate();
                    self.preset_review = None;
                    self.midi_cues.clear();
                }
                if answer.starts_with("REFS #") || answer.starts_with("REFPLAN #") {
                    let (serial, count) = self.engine.playback_marker();
                    answer.push_str(&format!(
                        " playback={serial}:{count} revision={}",
                        self.revision
                    ));
                } else if answer.starts_with("GRIDVIEW #")
                    || answer.starts_with("PROGRAMMER #")
                    || answer.starts_with("DETAILS #")
                    || answer.starts_with("MCVIEW #")
                    || answer.starts_with("MAPVIEW #")
                    || answer.starts_with("PATTERNVIEW #")
                    || answer.starts_with("PRESETS #")
                    || answer.starts_with("INSPECT #")
                    || (answer.starts_with("ROUTES ")
                        && answer
                            .split_whitespace()
                            .nth(2)
                            .is_some_and(|s| s.starts_with('#')))
                    || answer.starts_with("COOKCHECK #")
                    || answer.starts_with("SCENEGET #")
                {
                    answer.push_str(&format!(" revision={}", self.revision));
                }
                Ok(answer)
            }
            Request::Moment {
                revision,
                next,
                retire,
            } => {
                if revision != self.revision || revision == u64::MAX {
                    let _ = retire.try_send(next);
                    return Err("révision périmée".into());
                }
                if let Some(prior) = self.engine.start_moment(next, now) {
                    let _ = retire.try_send(prior);
                }
                self.changed();
                Ok(format!("revision={}", self.revision))
            }
            Request::Replace {
                revision,
                mut next,
                keep,
                retire,
            } => {
                if revision != self.revision {
                    let _ = retire.try_send(next);
                    return Err("révision périmée".into());
                }
                if keep {
                    if let Err(reason) = next
                        .check_fixture_transition(&self.engine, now)
                        .and_then(|_| next.check_pool_transition(&self.engine, now))
                    {
                        let _ = retire.try_send(next);
                        return Err(reason);
                    }
                    next.inherit_live(&mut self.engine, now);
                } else {
                    next.start_clocks(now);
                }
                let old = std::mem::replace(&mut self.engine, next);
                self.changed();
                let _ = retire.try_send(old);
                Ok(format!("revision={}", self.revision))
            }
            Request::Universal {
                revision,
                edit,
                stage,
            } => self.publish_universal_at(revision, edit, stage, now),
            Request::Renumber {
                revision,
                expires,
                stage,
                retire,
            } => self.publish_renumber(revision, expires, stage, retire),
            Request::RecipeMerge {
                revision,
                mut batch,
                retire,
            } => {
                let result = if self.revision == revision {
                    self.engine.install_recipe_merge(&mut batch)
                } else {
                    Err("révision périmée".into())
                };
                let _ = retire.try_send(batch);
                result?;
                self.changed();
                Ok(String::new())
            }
            Request::Calibration {
                revision,
                mut candidate,
                retire,
            } => {
                if revision != self.revision {
                    let _ = retire.try_send(candidate);
                    return Err("révision périmée".into());
                }
                self.engine.swap_calibration(&mut candidate);
                self.changed();
                let _ = retire.try_send(candidate);
                Ok(String::new())
            }
            Request::MapRename {
                revision,
                mut batch,
                retire,
            } => {
                let result = if self.revision == revision {
                    self.engine.install_rename(&mut batch)
                } else {
                    Err("révision périmée".into())
                };
                let _ = retire.try_send(batch);
                result?;
                self.changed();
                Ok(String::new())
            }
            Request::MapLookup {
                revision,
                location,
                answer,
            } => {
                if self.revision != revision {
                    return Err("révision périmée".into());
                }
                let rows = self
                    .engine
                    .map_edition_exact(location)
                    .ok_or("aucun paramètre associé")?;
                answer.try_send(rows).map_err(|_| "lecture interrompue")?;
                Ok(String::new())
            }
            Request::Quit => Err("arrêt".into()),
        }
    }
}

pub struct Ports {
    pub bridge: crate::bridge::Control,
    pub midi: crate::midi_hub::Control,
    pub network: crate::net_dmx::Control,
    pub sockets: crate::telemetry::Control,
}

pub struct Editor {
    usb: usb_link::Link,
    sockets: crate::telemetry::Control,
    midi: crate::midi_hub::Control,
    network: crate::net_dmx::Control,
    bridge: crate::bridge::Control,
    transfer: crate::transfer::Transfer,
    checkpoint: Option<history::Review>,
    recipe_review: Option<recipe_batch::Review>,
    recipe_serial: u64,
    renumber: renumber::Reviews,
    calibration_review: Option<calibration::Review>,
    pixel_review: Option<pixels::Review>,
    points: Option<(u64, lanterne::timecode::Index)>,
    tracking: Option<(u64, Box<Engine>)>,
    audio: line_time::Catalogue,
    editing: lanterne::collaboration::Registry,
    editing_origin: std::time::Instant,
    transport: u64,
    replica: crate::replica::Replica,
    cluster: crate::cluster::Cluster,
    sender: Channel,
    wake: crate::cadence::Wake,
    journal: Journal,
    fixture_edits: usize,
    midi_review: Option<midi_remap::Review>,
    receipts: desk_view::Receipts,
    live_save: live_save::Job,
    history_stage: history_stage::Stage,
    revision: u64,
    autosave: bool,
    mapper: Arc<Mutex<Mapper>>,
    meter: Measurements,
}
impl Editor {
    fn request(&self, r: Request) -> Result<(Reply, Option<Trigger>), String> {
        let (tx, rx) = mpsc::sync_channel(1);
        self.sender.send((r, tx)).map_err(|_| "moteur arrêté")?;
        self.wake.notify();
        rx.recv().map_err(|_| "réponse absente".to_owned())
    }
    fn ask(&self, r: Request) -> Reply {
        self.request(r)?.0
    }
    // A second, read-only query must not renew the deadline of the first
    // one. Abandoning either channel can never commit a transport change.
    fn refresh_mtc_position(
        &self,
        expires: std::time::Instant,
    ) -> Result<crate::midi_hub::Sample, String> {
        let timeout = "préparation MTC expirée";
        if std::time::Instant::now() >= expires {
            return Err(timeout.into());
        }
        let (answer, fresh) = mpsc::sync_channel(1);
        let (done, ack) = mpsc::sync_channel(1);
        self.sender
            .try_send((Request::MtcPosition(answer), done))
            .map_err(|_| "relecture de frise indisponible")?;
        self.wake.notify();
        let left = expires.saturating_duration_since(std::time::Instant::now());
        let (result, _) = ack.recv_timeout(left).map_err(|error| match error {
            mpsc::RecvTimeoutError::Timeout => timeout,
            mpsc::RecvTimeoutError::Disconnected => "réponse de frise absente",
        })?;
        result?;
        fresh
            .try_recv()
            .map_err(|_| "position de frise absente".into())
    }
    fn run(&mut self, cmd: &str) -> Reply {
        let (answer, trigger) = self.request(Request::Line(cmd.to_owned()))?;
        let mut response = answer?;
        if let Some(target) = trigger {
            let id = target.id;
            let result = video(&self.mapper, &self.meter, target).map_err(|e| {
                if let Some(rest) = cmd.strip_prefix("REMOTE TEST ") {
                    let tag = rest.split_whitespace().next().unwrap_or("0");
                    format!(
                        "REMOTE TEST #{tag} départ effectué, confirmation vidéo impossible · {e}"
                    )
                } else if cmd.starts_with("AICONTROL ") {
                    // Only a guarded playback GO can produce a trigger here.
                    // The editor adds the matching tag. Never suggest a retry.
                    "départ effectué, confirmation vidéo impossible".to_owned()
                } else if (cmd.starts_with("FASTEXEC ") || cmd.starts_with("FAST "))
                    && !e.starts_with("lecture appliquée, ")
                {
                    format!("lecture appliquée, {e}")
                } else if cmd.starts_with("EXEC ") && wing::guarded_exec(cmd) {
                    format!(
                        "EXEC #{} {e}",
                        cmd.split_whitespace().next_back().unwrap_or("0")
                    )
                } else {
                    e
                }
            })?;
            response.push_str(&format!(" event={id} {result}"));
        }
        Ok(response)
    }
    fn replace(&mut self, next: Session, keep: bool) -> Reply {
        let fixture_edits = next.engine.fixture_edits();
        let changing_patch = keep && fixture_edits != self.fixture_edits;
        if !keep {
            self.close_ports();
        } else if changing_patch {
            // This editor is the sole owner of port authorizations. It
            // cannot arm anything between these reads and the reply. Check
            // actual playback separately at the render boundary.
            if self.network.outputs_armed() {
                return Err("désarmer les sorties réseau DMX avant de modifier le patch".into());
            }
            if self.audio.master() || self.sockets.master().is_some() || self.midi.has_master() {
                return Err("retirer le maître externe avant de modifier le patch".into());
            }
            self.idle_usb()?;
        }
        let (retire, old) = mpsc::sync_channel(1);
        let result = self.ask(Request::Replace {
            revision: self.revision,
            next: Box::new(next.engine),
            keep,
            retire,
        })?;
        drop(old);
        if changing_patch {
            self.usb.invalidate();
            self.network.invalidate_output_review();
        }
        self.fixture_edits = fixture_edits;
        self.journal = next.journal;
        self.revision += 1;
        Ok(result)
    }
    fn edit_fixture(&mut self, cmd: &str) -> Reply {
        let tag = cmd
            .split_ascii_whitespace()
            .nth(2)
            .filter(|s| sheet_tag(s))
            .ok_or("PATCHEDIT #0 numéro de requête invalide")?;
        let fail = |reason: &str| format!("PATCHEDIT #{tag} {reason}");
        let prefix = format!("PATCHEDIT {} {tag} ", self.revision);
        let record = cmd
            .strip_prefix(&prefix)
            .filter(|_| self.revision != u64::MAX)
            .ok_or_else(|| fail("requête incorrecte ou révision périmée, relire le patch"))?;
        self.live_save.guard(cmd).map_err(|e| fail(&e))?;
        let next = self
            .journal
            .stage_fixture_change(record)
            .map_err(|e| fail(&e))?;
        let previous = self.revision;
        let result = self.replace(next, true).map_err(|e| fail(&e))?;
        let verb = record.split_once(' ').unwrap().0;
        self.after_edit(cmd, previous, format!("{verb} count=1 {result} #{tag}"))
            .map_err(|e| edit_alarm(e, "PATCHEDIT", tag.parse().unwrap()))
    }

    // Single owner of the journal. Check the revision before expanding
    // a compound edit and compare again on the actual replacement boundary.
    fn edit_patch(&mut self, payload: &str) -> Reply {
        let (rev, rest) = payload
            .trim_start()
            .split_once(' ')
            .ok_or("PATCHEDIT révision numéro MOVESET ou PROFILESET")?;
        let (tag, command) = rest
            .trim_start()
            .split_once(' ')
            .unwrap_or((rest.trim_start(), ""));
        let number = |s: &str| {
            if s.len() > 20 || !s.bytes().all(|c| c.is_ascii_digit()) {
                return None;
            }
            s.parse::<u64>().ok()
        };
        let tag = number(tag).ok_or("PATCHEDIT numéro de requête invalide")?;
        if number(rev) != Some(self.revision) {
            return Err(format!(
                "PATCHEDIT #{tag} révision périmée, relire le patch"
            ));
        }
        // Library insertions and the USB starter cannot open, arm or retarget a port.
        let insertion = if let Some(body) = command.strip_prefix("RDMINSERT ") {
            Some(
                self.rdm_insertion(body)
                    .map_err(|e| format!("PATCHEDIT #{tag} {e}"))?,
            )
        } else {
            command.strip_prefix("INSERT ")
        };
        let starter = if let Some(items) = insertion {
            // Only revision-checked, explicitly labelled fixture rows.
            // Refuse arbitrary nested commands, other metadata and ambiguous casing.
            if items.is_empty()
                || items.len() > 59_991
                || !items.bytes().all(|b| {
                    b.is_ascii_uppercase() || b.is_ascii_digit() || b" :+,=!~".contains(&b)
                })
                || !items.split(' ').all(|row| row.contains("!L1~"))
            {
                return Err(format!("PATCHEDIT #{tag} liste de projecteurs invalide"));
            }
            self.idle_usb()
                .map_err(|e| format!("PATCHEDIT #{tag} {e}"))?;
            Some(format!("PATCHSET {items}"))
        } else {
            command
                .strip_prefix("USBDIM ")
                .map(|args| self.usb_dimmer(args))
                .transpose()
                .map_err(|err| format!("PATCHEDIT #{tag} {err}"))?
        };
        // Only the canonical operation belongs in the journal. Both
        // paths build a complete candidate away from the renderer
        // and make the conditional swap through Request::Replace.
        let body = starter.as_deref().unwrap_or_else(|| command.trim_start());
        if payload.len() > 60_100 - "PATCHEDIT".len()
            || body.len() > 60_000
            || !(body.starts_with("MOVESET ")
                || body.starts_with("PROFILESET ")
                || starter.is_some())
            || body.contains([';', '\r', '\n'])
        {
            return Err(format!(
                "PATCHEDIT #{tag} lot de déplacements ou de modes attendu"
            ));
        }
        match self.process(body) {
            Ok(reply) => Ok(format!("{reply} #{tag}")),
            Err(e) if e.starts_with("commande appliquée ") => Err(edit_alarm(e, "PATCHEDIT", tag)),
            Err(e) => Err(format!("PATCHEDIT #{tag} {e}")),
        }
    }
    fn edit_maps(&mut self, cmd: &str) -> Reply {
        let number = |s: &str| s.parse::<u64>().ok().filter(|n| n.to_string() == s);
        let mut words = cmd.split_ascii_whitespace().skip(1);
        let revision = words.next().and_then(number);
        let generation = words.next().and_then(number);
        let tag = words
            .next()
            .and_then(number)
            .filter(|&n| n != 0)
            .ok_or("MAPCHANGE #0 requête invalide")?;
        let prepare = || -> Result<_, String> {
            if cmd.len() > lanterne::engine::maps::RENAME_BYTES
                || !cmd.is_ascii()
                || cmd.bytes().any(|b| b.is_ascii_control())
                || cmd.contains(';')
            {
                return Err("lot de paramètres incorrect ou trop long".into());
            }
            if revision != Some(self.revision) {
                return Err("révision périmée, relire les cues".into());
            }
            let generation = generation.ok_or("génération incorrecte")?;
            let target = self.bridge.idle_target(generation)?;
            let fields = words.collect::<Vec<_>>();
            let mut next = Session::decode(&self.journal.encode())?;
            let (record, batch) = next.engine.prepare_rename(&fields, Some(target))?;
            next.journal.record(record);
            // Reject an oversized journal before publishing the edition.
            next.journal.encode_for_disk()?;
            if self.bridge.idle_target(generation)? != target {
                return Err("cible modifiée, reprendre la revue".into());
            }
            Ok((next.journal, batch, fields.len() - 4))
        };
        let refusal = |e: String| format!("MAPCHANGE #{tag} {e}");
        let (journal, batch, count) = prepare().map_err(refusal)?;
        let previous = self.revision;
        let (retire, old) = mpsc::sync_channel(1);
        self.ask(Request::MapRename {
            revision: previous,
            batch,
            retire,
        })
        .map_err(refusal)?;
        drop(old);
        self.journal = journal;
        self.revision += 1;
        let reply = format!("MAPCHANGE #{tag} count={count} revision={}", self.revision);
        self.after_edit("MAPCHANGE", previous, reply)
            .map_err(|e| edit_alarm(e, "MAPCHANGE", tag))
    }
    /// Surface translations can combine a selection and a level. Check the
    /// revision before entering the ordinary single-edit or atomic batch path.
    /// process() runs on the sole journal owner and never accepts another
    /// operator request in the middle of an edit. Only the inner line persists.
    fn edit_surface(&mut self, payload: &str) -> Reply {
        let (revision, body) = payload
            .split_once(' ')
            .ok_or("révision et geste du pupitre attendus")?;
        if self.revision == u64::MAX || revision != self.revision.to_string() {
            return Err("révision périmée, actualiser le pupitre".into());
        }
        if body.is_empty() || body.len() > 4096 || !body.is_ascii() || body.contains(['\n', '\r']) {
            return Err("geste du pupitre invalide ou trop long".into());
        }
        let safe = if let Some(steps) = body.strip_prefix("BATCH ") {
            steps.split(';').all(|s| {
                matches!(
                    s.split_whitespace().next(),
                    Some("SELECT" | "GROUP" | "SET")
                )
            })
        } else {
            !body.contains(';')
                && matches!(
                    body.split(' ').next(),
                    Some("SELECT" | "GROUP" | "SET" | "CLEAR" | "STORE" | "STOREGROUP")
                )
        };
        if !safe {
            return Err("édition de sélection, niveau, groupe ou cue attendue".into());
        }
        self.process(body)
    }

    fn edit_pattern(&mut self, payload: &str) -> Reply {
        let (revision, body) = payload
            .trim_start()
            .split_once(' ')
            .ok_or("révision et motif attendus")?;
        if revision.parse::<u64>().ok() != Some(self.revision) {
            return Err("révision périmée, relire le motif".into());
        }
        let body = body.trim_start();
        if body.len() > 4096 {
            return Err("édition de motif trop longue".into());
        }
        match body.split_whitespace().next() {
            Some("SPEED" | "PATTERN") if !body.contains(';') => (),
            Some("BATCH") => {
                let steps = body["BATCH".len()..]
                    .split(';')
                    .map(|s| s.split_whitespace().collect::<Vec<_>>())
                    .collect::<Vec<_>>();
                if !matches!(steps.as_slice(),[a,b] if matches!((a.as_slice(),b.as_slice()),(["PATTERN",n,..],["CYCLE",_,m,..]) if n==m))
                {
                    return Err("définir et appliquer le même motif".into());
                }
            }
            _ => return Err("opération de motif interdite".into()),
        }
        self.process(body)
    }
    fn admit(&self, cmd: &str) -> Reply {
        if cmd.len() > 4200 {
            return Err("demande trop longue".into());
        }
        let fields = cmd.split_whitespace().collect::<Vec<_>>();
        let ["BRIDGE", "MAP", generation, revision, raw, identity, params @ ..] = fields.as_slice()
        else {
            return Err("demande incomplète".into());
        };
        let generation = generation
            .parse::<u64>()
            .map_err(|_| "génération incorrecte")?;
        let revision = revision.parse::<u64>().map_err(|_| "révision incorrecte")?;
        let identity = identity.parse::<u64>().map_err(|_| "identité incorrecte")?;
        let location = lanterne::engine::maps::location(raw)?;
        let (answer, reply) = mpsc::sync_channel(1);
        self.ask(Request::MapLookup {
            revision,
            location,
            answer,
        })?;
        self.bridge.admit(
            generation,
            identity,
            reply.try_recv().map_err(|_| "contrat absent")?,
            params,
        )
    }
    pub fn configure_cluster(&mut self, remote: Option<crate::cluster::Remote>) {
        self.cluster.configure(remote);
    }
    fn close_ports(&mut self) {
        self.midi.revoke_outputs();
        self.bridge.off();
        self.transport = self.transport.saturating_add(1);
        self.midi.stop_mtc();
        self.cluster.disconnect_remote();
        self.editing.reset();
        self.audio_off();
        self.sockets.off();
        self.network.off();
        self.midi.off();
        self.retire_usb();
    }

    fn socket(&mut self, cmd: &str) -> Reply {
        let number = |word: &str| -> Option<u64> {
            if word.len() > 20 || !word.bytes().all(|b| b.is_ascii_digit()) {
                return None;
            }
            word.parse().ok()
        };
        let args: Vec<_> = cmd.split_ascii_whitespace().take(7).collect();
        match args.as_slice() {
            ["SOCKET", "BINDINGS", tag] => {
                let tag = number(tag).ok_or("SOCKET BINDINGS numéro de requête incorrect")?;
                let rows = self
                    .ask(Request::Line("REMOTE LIST".into()))
                    .map_err(|e| format!("SOCKET BINDINGS #{tag} {e}"))?;
                let mut answer = format!("SOCKET BINDINGS #{tag} show={}", self.revision);
                for row in rows
                    .split_whitespace()
                    .skip(2)
                    .filter(|v| v.contains("@OSC:"))
                {
                    answer.push(' ');
                    answer.push_str(row);
                }
                Ok(answer)
            }
            ["SOCKET", "SEND", rev, show, id, source] => {
                let revision = number(rev).ok_or("SOCKET SEND révision incorrecte")?;
                if number(show) != Some(self.revision) {
                    return Err("SOCKET SEND spectacle modifié, relire les liaisons".into());
                }
                let id = number(id)
                    .filter(|n| (1..=64).contains(n))
                    .ok_or("SOCKET SEND liaison incorrecte")?;
                let source = number(source)
                    .filter(|n| (1..=65535).contains(n))
                    .ok_or("SOCKET SEND source incorrecte")? as u16;
                let result = self
                    .ask(Request::Line(format!("REMOTE FEEDBACK {id}")))
                    .map_err(|e| format!("SOCKET SEND {e}"))?;
                let reply: Vec<_> = result.split_whitespace().collect();
                let ["REMOTE", "RETURN", actual, "OSC", hex] = reply.as_slice() else {
                    return Err("SOCKET SEND liaison OSC requise".into());
                };
                if number(actual) != Some(source.into()) {
                    return Err("SOCKET SEND source modifiée, relire les liaisons".into());
                }
                self.sockets.feedback(revision, source, hex)
            }
            ["SOCKET", "BINDINGS", ..] => Err("SOCKET BINDINGS numéro de requête attendu".into()),
            ["SOCKET", "SEND", ..] => {
                Err("SOCKET SEND révisions, liaison et source attendues".into())
            }
            _ => {
                if args.get(1) == Some(&"CONFIG") {
                    self.network
                        .check_external(None, &[self.sockets.proposed(cmd)?])?;
                }
                if self.sockets.arming_master(cmd)
                    && (self.audio.master()
                        || self.midi.has_master()
                        || !self
                            .ask(Request::Line("TC STATUS".into()))?
                            .starts_with("TC STATUS mode=STOPPED "))
                {
                    return Err("SOCKET ARM arrêter le timecode et retirer le maître MIDI".into());
                }
                self.sockets.command(cmd)
            }
        }
    }
    pub fn disconnect(&mut self) {
        self.checkpoint = None;
        self.close_ports();
        let _ = self.line("RELEASE");
    }
    fn tracking_page(&mut self, cmd: &str) -> Reply {
        // Keep reconstruction and the two passes over cue history entirely
        // on the editor thread. A page never clears a running GO or a trigger.
        let (cmd, extended) = lanterne::cue_number::read_version(cmd);
        let words = cmd.split_ascii_whitespace().take(7).collect::<Vec<_>>();
        if words.len() != 6 || cmd.len() > 160 {
            return Err("TRACKVIEW séquence:cue premier dernier début requête".into());
        }
        let engine = self.review_copy("TRACKVIEW", words[5])?;
        let report = engine.tracking_view(&words)?;
        lanterne::cue_number::numeric_view(
            extended,
            format!("{report} revision={}", self.revision),
            "TRACKVIEW",
            words[5],
        )
    }

    fn review_copy(&mut self, op: &str, tag: &str) -> Result<&Engine, String> {
        if self.tracking.as_ref().map(|s| s.0) != Some(self.revision) {
            self.tracking = None;
            let copy = Session::decode(&self.journal.encode())
                .map_err(|_| format!("{op} #{tag} copie de travail indisponible"))?;
            self.tracking = Some((self.revision, Box::new(copy.engine)));
        }
        Ok(&self.tracking.as_ref().unwrap().1)
    }

    fn palette_page(&mut self, cmd: &str) -> Reply {
        // Selection, layers and the catalog all belong to the same journal
        // revision. Scan even a full patch on the editor, never the renderer.
        let words = cmd.split_ascii_whitespace().take(4).collect::<Vec<_>>();
        if words.len() != 3 || cmd.len() > 96 {
            return Err("PALETTEVIEW #0 numéro et requête attendus".into());
        }
        let engine = self.review_copy("PALETTEVIEW", words[2])?;
        let report = engine.palette_view(&words)?;
        Ok(format!("{report} revision={}", self.revision))
    }

    fn edit_palette(&mut self, cmd: &str) -> Reply {
        let mut parts = cmd.split_ascii_whitespace();
        parts.next();
        let rev = parts.next();
        let number = |s: &str| {
            if s.len() > 20 || !s.bytes().all(|b| b.is_ascii_digit()) {
                return None;
            }
            s.parse::<u64>().ok()
        };
        let tag = parts
            .next()
            .and_then(number)
            .ok_or("PALCHANGE #0 requête invalide")?;
        if rev.and_then(number) != Some(self.revision) {
            return Err(format!(
                "PALCHANGE #{tag} révision périmée, relire la palette"
            ));
        }
        if cmd.len() > 2048
            || !cmd.is_ascii()
            || cmd.contains(';')
            || cmd.bytes().any(|b| b.is_ascii_control())
            || !matches!(
                parts.clone().next(),
                Some("PALETTE" | "UNPALETTE" | "APPLYPALETTE")
            )
        {
            return Err(format!("PALCHANGE #{tag} une édition de palette attendue"));
        }
        let line = parts.collect::<Vec<_>>().join(" ");
        match self.process(&line) {
            Ok(_) => Ok(format!("PALCHANGE #{tag} revision={}", self.revision)),
            Err(e) if e.starts_with("commande appliquée ") => Err(edit_alarm(e, "PALCHANGE", tag)),
            Err(e) => Err(format!("PALCHANGE #{tag} {e}")),
        }
    }

    // Only the historical, argument-free read reaches the render thread.
    // Never forward user-supplied suffixes to the USB or mirror controls.
    fn port_read(&self, family: &str, args: &str) -> Reply {
        let mut words = args.split_whitespace().skip(2);
        let Some(tag) = words.next().filter(|word| sheet_tag(word)) else {
            return Err(format!("{family} STATUS #0 identifiant incorrect"));
        };
        let header = format!("{family} STATUS #{tag}");
        if words.next().is_some() {
            return Err(format!("{header} argument inattendu"));
        }
        let query = match family {
            "USB" => "USB STATUS",
            "OUTPUT" => "OUTPUT",
            "CADENCE" => "CADENCE",
            _ => return Err(format!("{header} relevé inconnu")),
        };
        let response = self
            .ask(Request::Line(query.into()))
            .map_err(|error| format!("{header} {error}"))?;
        let report = response
            .strip_prefix(query)
            .filter(|fields| fields.starts_with(' '))
            .ok_or_else(|| format!("{header} relevé incorrect"))?;
        Ok(format!("{header}{report}"))
    }

    fn mtc_request(&mut self, cmd: &str) -> Reply {
        // Withdrawal must not depend on the render queue. The position is
        // needed only for the report. Never apply OFF a second time.
        let stopped = self.midi.take_mtc_stop(cmd)?;
        // The optional clock probe encloses the render sample and its
        // response. OFF already revoked the lease before this point.
        let probe = cmd
            .trim_end()
            .ends_with("GRID")
            .then(std::time::Instant::now);
        let (answer, sample) = mpsc::sync_channel(1);
        self.ask(Request::MtcPosition(answer))?;
        let mut reference = sample.recv().map_err(|_| "position de frise absente")?;
        if self.midi.cold_mtc_start(cmd) {
            // First validate intent. Thread creation is outside the segment:
            // only the second render reading may anchor the first quarter.
            if self.sockets.master().is_some() || self.audio.master() {
                reference.block();
            }
            let ready = self
                .midi
                .prepare_mtc_start(cmd, self.transport, reference)?;
            reference = ready.refresh(|until| self.refresh_mtc_position(until))?;
        }
        if self.sockets.master().is_some()
            || self.audio.master()
            || self.midi.master().is_some()
            || self.midi.conducting()
        {
            reference.block();
        }
        if let Some(stopped) = stopped {
            return stopped.report(&self.midi, self.transport, reference);
        }
        self.midi
            .mtc_command_at(cmd, self.transport, reference, probe)
    }

    fn discard_reviews(&mut self) {
        self.tracking = None;
        self.checkpoint = None;
        self.recipe_review = None;
        self.renumber.clear();
        self.calibration_review = None;
        self.pixel_review = None;
        self.midi_review = None;
        self.cluster.disarm();
    }

    fn process(&mut self, cmd: &str) -> Reply {
        // The engine accepts any whitespace between STOP and ALL. Fence
        // outstanding edits even when a device fails during its own shutdown.
        let cmd = if cmd.starts_with("STOP") && cmd.split_whitespace().eq(["STOP", "ALL"]) {
            "STOP ALL"
        } else {
            cmd
        };
        if matches!(cmd, "RELEASE" | "STOP ALL") {
            self.usb.invalidate();
            self.discard_reviews();
            self.transfer.cancel();
        }
        let mut fields = cmd.split_whitespace();
        match fields.next() {
            Some(verb @ ("RENUMPLAN" | "RENUMEDIT")) => return self.renumber_request(verb, cmd),
            Some("RENUMBER") => return Err("RENUMBER utiliser RENUMPLAN puis RENUMEDIT".into()),
            Some("COOKPROOF") => return self.cook_proof(cmd),
            Some("COOKPAGE" | "COOKPLAN" | "COOKMERGE") => return self.recipe_batch(cmd),
            Some(
                "PTIMEVIEW" | "PPHASEVIEW" | "PSPEEDVIEW" | "PMEASUREVIEW" | "PSTEPVIEW"
                | "PCSTEPVIEW",
            ) => return self.ask(Request::Line(cmd.to_owned())),
            Some("CALIBPLAN" | "CALIBCOPY") => return self.calibration(cmd),
            Some("ACTIONVIEW" | "ACTIONCHECK" | "ACTIONDIFF" | "ACTIONEDIT") => {
                return self.actions(cmd)
            }
            Some("DESKVIEW") => return self.desk_report(cmd),
            Some("TIMEVIEW" | "TIMEEDIT") => return self.ask(Request::Line(cmd.to_owned())),
            Some("SURFACE" | "SURFLAYER" | "PROGCLOCK" | "ATVIEW" | "ENCVIEW") => {
                return self.ask(Request::Line(cmd.to_owned()))
            }
            Some("LIVESAVE") => return self.live_save_request(cmd),
            Some("HISTORY") => return self.history_request(cmd),
            Some("LOADCUE") => return self.cue_call(cmd),
            Some(verb @ ("FASTVIEW" | "FASTEXEC")) => return self.fast_call(verb, cmd),
            Some("PIXELPLAN" | "PIXELEDIT") => return self.pixel_command(cmd),
            Some("PIXELS") => return Err("PIXELS utiliser PIXELPLAN puis PIXELEDIT".into()),
            Some("RECOVERY") => return self.recovery_request(cmd),
            Some(op @ ("FILECHECK" | "FILEAPPLY")) => return self.file_request(op, cmd),
            Some("POOLVIEW") => return self.pool_view(cmd),
            Some("POOLTOUCH") => return self.pool_touch(cmd),
            Some("POOLSTORE") => return self.pool_store("POOLSTORE", cmd),
            Some("POOLPLAN") => return self.pool_store("POOLPLAN", cmd),
            Some("POOLCHANGE") => return self.pool_change(cmd),
            Some("POOLCASE") => return Err("POOLCASE utiliser POOLCHANGE".into()),
            Some("POOLPHASER" | "POOLCYCLE" | "POOLEFFECT" | "POOLEFFRUN") => {
                return Err("utiliser POOLSTORE ou POOLTOUCH".into())
            }
            Some("PALETTEVIEW") => return self.palette_page(cmd),
            Some("MAPVIEW") if fields.clone().nth(3) == Some("IFBRIDGE") => {
                return self
                    .bridge
                    .checked_map_page(cmd, |line| self.ask(Request::Line(line)))
            }
            Some("MAPCHANGE") => return self.edit_maps(cmd),
            Some("MAPRENAME") => return Err("MAPRENAME utiliser MAPCHANGE".into()),
            Some("PALCHANGE") => return self.edit_palette(cmd),
            Some("AICONTROL") => return self.ai_control(cmd),
            Some(verb @ ("AISEQ" | "AICUES" | "AIGROUPS" | "AIFIXTURE")) => {
                let tag = fields
                    .next()
                    .filter(|s| sheet_tag(s))
                    .ok_or_else(|| format!("{verb} #0 numéro de requête invalide"))?;
                // Also covers AIFIXTURE <20 digits> 65535 LIBRARY.
                if cmd.len() > 45 {
                    return Err(format!("{verb} #{tag} requête trop longue"));
                }
                return self
                    .request(Request::Line(cmd.to_owned()))
                    .map_err(|e| format!("{verb} #{tag} {e}"))?
                    .0;
            }
            Some("USBRDM") => return self.usb_rdm(cmd),
            Some("PATCHEDIT") if matches!(fields.nth(2), Some("LIBMODE" | "FIXDELETE")) => {
                return self.edit_fixture(cmd)
            }
            Some("LIBMODE" | "FIXDELETE") => {
                return Err("utiliser PATCHEDIT pour modifier cette fiche".into())
            }
            Some("PATCHEDIT") => return self.edit_patch(&cmd["PATCHEDIT".len()..]),
            Some("LTC") => return self.line_time(cmd),
            Some("COLLAB") => return self.collaborate(cmd),
            Some("TCVIEW" | "TCEDIT") => return self.timeline_request(cmd),
            Some("TC") if fields.clone().next() == Some("LATENCY") => {
                return self.latency_request(cmd)
            }
            Some("RELEASE") if fields.clone().next().is_none() => {
                self.midi.revoke_cues(None);
                self.midi.stop_mtc();
                self.midi.stop_clock();
                self.editing.reset();
                self.audio_off();
            }
            Some("PRESETEDIT") => return self.universal_edit(cmd),
            Some("PLAYBACKS" | "ASSIGNLIST" | "GROUPPAGE" | "PRESETPLAN" | "PRESETPAGE") => {
                return self.ask(Request::Line(cmd.to_owned()))
            }
            Some("USBLINK") => return self.usb_link(cmd),
            Some("USB") if fields.clone().next() == Some("ARM") => self.check_usb()?,
            Some("USB") if cmd.split_whitespace().eq(["USB", "OFF"]) => {
                self.usb.invalidate();
                return self.ask(Request::Line("USB OFF".into()));
            }
            Some("TRACKVIEW") => return self.tracking_page(cmd),
            Some("CADENCE") => match fields.next() {
                Some("STATUS") => return self.port_read("CADENCE", cmd),
                Some(verb @ ("PAGE" | "TRACE")) => {
                    let tag = fields
                        .next()
                        .filter(|s| sheet_tag(s))
                        .ok_or_else(|| format!("CADENCE {verb} #0 identifiant incorrect"))?;
                    let header = format!("CADENCE {verb} #{tag}");
                    let end = fields
                        .next()
                        .filter(|s| sheet_tag(s))
                        .ok_or_else(|| format!("{header} rang incorrect"))?;
                    if fields.next().is_some() {
                        return Err(format!("{header} argument inattendu"));
                    }
                    // Only numeric page cursors reach the renderer, never arbitrary suffixes.
                    let prefix = format!("CADENCE {verb}");
                    let response = self
                        .ask(Request::Line(format!("{prefix} {end}")))
                        .map_err(|err| format!("{header} {err}"))?;
                    let data = response
                        .strip_prefix(&prefix)
                        .filter(|s| s.starts_with(' '))
                        .ok_or_else(|| format!("{header} relevé incorrect"))?;
                    return Ok(format!("{header}{data}"));
                }
                _ => return Err("CADENCE STATUS #0 demande de lecture attendue".into()),
            },
            Some(family @ ("OUTPUT" | "USB"))
                if fields.next() == Some("STATUS")
                    && (family == "OUTPUT" || fields.next().is_some()) =>
            {
                return self.port_read(family, cmd);
            }
            Some("MTCOUT") => return self.mtc_request(cmd),
            Some("MCLOCK") => {
                if fields.next() == Some("START")
                    && (self.audio.master()
                        || self.sockets.master().is_some()
                        || self.midi.has_master()
                        || !self
                            .ask(Request::Line("TC STATUS".into()))?
                            .starts_with("TC STATUS mode=STOPPED "))
                {
                    return Err(
                        "MCLOCK START arrêter le timecode et retirer le maître actif".into(),
                    );
                }
                return self.midi.clock_command(cmd);
            }
            Some("MCPLAN" | "MCCHANGE") => return self.remap_cues(cmd),
            Some("MCLIVE") => {
                if matches!(fields.next(), Some("ARM" | "OFF")) {
                    self.midi_review = None;
                }
                return self.midi_cues(cmd);
            }
            Some("SOCKET") => return self.socket(cmd),
            Some("NET") => {
                if fields.next() == Some("CONFIG") {
                    self.network
                        .check_external(Some(cmd), &self.sockets.endpoints())?;
                }
                return self.network.command(cmd);
            }
            Some("STOP") if fields.clone().eq(["ALL"]) => {
                self.midi.revoke_cues(None);
                self.midi.stop_mtc();
                self.midi.stop_clock();
                self.audio_off();
                self.sockets.stop_master()?;
                if let Some((src, _)) = self.midi.master() {
                    self.midi.command(&format!("MIDI OFF IN {src}"))?;
                }
            }
            Some("MIDI") => {
                if matches!(fields.clone().next(), Some("OUTPUT" | "OFF")) {
                    self.midi_review = None;
                }
                if fields.next() == Some("INPUT")
                    && matches!(
                        fields.nth(2),
                        Some("MTC" | "CLOCK" | "REMOTE+MTC" | "REMOTE+CLOCK")
                    )
                    && (self.audio.master()
                        || self.midi.conducting()
                        || self.sockets.master().is_some()
                        || !self
                            .ask(Request::Line("TC STATUS".into()))?
                            .starts_with("TC STATUS mode=STOPPED "))
                {
                    return Err(
                        "MIDI INPUT arrêter le timecode avant de choisir un maître MIDI".into(),
                    );
                }
                return self.midi.command(cmd);
            }
            Some("TC") => {
                if self.midi.sending_mtc() {
                    let mut args = fields.clone();
                    match (args.next(), args.next(), args.next()) {
                        (Some("STOP" | "PAUSE" | "PLAY"), None, _) => self.midi.stop_mtc(),
                        (Some("SEEK"), Some(ms), None) if ms.parse::<u64>().is_ok() => {
                            self.midi.stop_mtc()
                        }
                        (
                            Some(
                                "ADD" | "DELETE" | "LEVEL" | "LEVELS" | "LIST" | "STATUS" | "TEMPO",
                            ),
                            _,
                            _,
                        ) => (),
                        _ => return Err(
                            "TC arrêter la sortie MTC avant de changer de référence ou de vitesse"
                                .into(),
                        ),
                    }
                }
                if fields.clone().eq(["STOP"]) {
                    self.midi.stop_clock();
                    self.audio_off();
                } else if self.midi.conducting()
                    && !matches!(
                        fields.clone().next(),
                        Some("ADD" | "DELETE" | "LEVEL" | "LEVELS" | "LIST" | "STATUS" | "TEMPO")
                    )
                {
                    return Err(
                        "TC tempo partagé actif, retirer la source ou utiliser TC STOP".into(),
                    );
                } else if self.audio.master()
                    && !matches!(
                        fields.clone().next(),
                        Some("ADD" | "DELETE" | "LEVEL" | "LEVELS" | "LIST" | "STATUS" | "TEMPO")
                    )
                {
                    return Err("TC maître LTC actif, retirer la source ou utiliser TC STOP".into());
                }
                if self.sockets.master().is_some() {
                    match fields.clone().collect::<Vec<_>>().as_slice() {
                        ["ADD" | "DELETE" | "LEVEL" | "LEVELS" | "LIST" | "STATUS" | "TEMPO", ..] =>
                            {}
                        ["STOP"] => self.sockets.stop_master()?,
                        _ => return Err(
                            "TC maître ArtTimeCode actif, retirer la source ou utiliser TC STOP"
                                .into(),
                        ),
                    }
                }
                if let Some((src, _)) = self.midi.master() {
                    match fields.next() {
                        Some(
                            "ADD" | "DELETE" | "LEVEL" | "LEVELS" | "LIST" | "STATUS" | "TEMPO",
                        ) => (),
                        Some("STOP") if fields.next().is_none() => {
                            self.midi.command(&format!("MIDI OFF IN {src}"))?;
                        }
                        _ => {
                            return Err(
                                "TC maître MIDI actif, retirer la source ou utiliser TC STOP"
                                    .into(),
                            )
                        }
                    }
                }
            }
            _ => (),
        }
        if cmd.split_whitespace().next() == Some("BRIDGE") {
            if cmd.split_whitespace().nth(1) == Some("MAP") {
                return self.admit(cmd).map_err(|e| format!("BRIDGE MAP {e}"));
            }
            return self.bridge.command(cmd);
        }
        if let Some(payload) = cmd.strip_prefix("SURFEDIT ") {
            return self.edit_surface(payload).map_err(|e| {
                if e.starts_with("commande appliquée ") {
                    e
                } else {
                    format!("SURFEDIT {e}")
                }
            });
        }
        if let Some(payload) = cmd.strip_prefix("PATTERNEDIT ") {
            if let Some((rev, request)) = payload.trim_start().split_once(' ') {
                if let Some(body) = request.trim_start().strip_prefix("MOTION ") {
                    return self.edit_motion(rev, body);
                }
            }
            return self.edit_pattern(payload).map_err(|e| {
                if e.starts_with("commande appliquée ") {
                    e
                } else {
                    format!("PATTERNEDIT {e}")
                }
            });
        }
        if cmd == "SCENECANCEL" {
            self.transfer.cancel();
            return Ok(cmd.to_owned());
        }
        if let Some(raw) = cmd.strip_prefix("SCENECANCEL ") {
            let tag = raw
                .parse::<u64>()
                .ok()
                .filter(|n| n.to_string() == raw)
                .ok_or("SCENECANCEL numéro de transfert invalide")?;
            return if self.transfer.cancel_if(tag) {
                Ok(format!("SCENECANCEL #{tag}"))
            } else {
                Err(format!("SCENECANCEL #{tag} transfert absent"))
            };
        }
        if cmd.starts_with("SCENEPART ") {
            let mut args = cmd.split_whitespace();
            let tag = args.nth(1).and_then(|s| s.parse::<u64>().ok());
            let guarded = tag.filter(|_| args.nth(2).is_some_and(|s| s.starts_with("IFREV=")));
            let (progress, edit) =
                self.transfer
                    .accept(cmd, self.revision)
                    .map_err(|e| match guarded {
                        Some(n) => format!("SCENEPART #{n} {e}"),
                        None => format!("SCENEPART {e}"),
                    })?;
            return match edit {
                Some(line) => self
                    .process(&line)
                    .map(|result| format!("{result} {progress}"))
                    .map_err(|e| match guarded {
                        Some(n) if e.starts_with("commande appliquée ") => {
                            edit_alarm(e, "SCENEPART", n)
                        }
                        Some(n) => format!("SCENEPART #{n} {e}"),
                        None => e,
                    }),
                None => Ok(progress),
            };
        }
        self.live_save.guard(cmd)?;
        let path = Path::new("show.journal");
        let previous = self.revision;
        let answer = match cmd {
            _ if cmd.starts_with("CLUSTER ") => self
                .cluster
                .command(cmd, &self.journal, self.revision)
                .map_err(|e| format!("CLUSTER {e}"))?,
            "REPLICA PUSH" => {
                self.replica
                    .command("REPLICA SYNC", &self.journal, self.revision)?;
                crate::standby::push(self.revision, &self.journal.encode())?
            }
            _ if cmd.starts_with("REPLICA ") => {
                self.replica.command(cmd, &self.journal, self.revision)?
            }
            _ if cmd.starts_with("DISCOVER ") => {
                let patch = self.ask(Request::Line("UNIVERSES".into()))?;
                let sources = patch
                    .split_whitespace()
                    .skip(1)
                    .map(str::parse)
                    .collect::<Result<Vec<u16>, _>>()
                    .map_err(|_| "liste d’univers invalide")?;
                crate::discovery::command(cmd, &sources)?
            }
            _ if cmd.starts_with("SCENE ") => {
                let u = cmd[6..].parse::<u16>().map_err(|_| "univers invalide")?;
                let rig = self.ask(Request::Line(format!("RIG {u}")))?;
                let poses = self.ask(Request::Line(format!("POSES {u}")))?;
                format!("SCENE {rig} {poses} revision={}", self.revision)
            }
            _ if cmd.starts_with("VIEW ") => {
                let u = cmd[5..].parse::<u16>().map_err(|_| "univers invalide")?;
                let rig = self.ask(Request::Line(format!("RIG {u}")))?;
                let clock = self.ask(Request::Line("TC STATUS".into()))?;
                let tempo = self.ask(Request::Line("TC TEMPO".into()))?;
                let mm = self
                    .mapper
                    .lock()
                    .map_err(|_| "pair indisponible")?
                    .command("MM STATUS")?;
                format!("VIEW {clock} {tempo} {mm} {rig}")
            }
            "MACROS" => self.journal.list_macros(),
            _ if cmd.starts_with("MACRO ")
                || cmd.starts_with("UNMACRO ")
                || cmd.starts_with("RUN ")
                || cmd.starts_with("BATCH ") =>
            {
                let (next, description) =
                    Session::decode(&self.journal.encode())?.stage_action(cmd)?;
                let result = self.replace(next, true)?;
                format!("{description} {result}")
            }
            _ if cmd.starts_with("PREVIEW ") => {
                let args: Vec<_> = cmd.split_whitespace().collect();
                let ["PREVIEW", addr, ms, u] = args.as_slice() else {
                    return Err("PREVIEW séquence:cue temps_ms univers".into());
                };
                let mut next = Session::decode(&self.journal.encode())?;
                lanterne::actions::preview(
                    &mut next,
                    addr,
                    ms.parse().map_err(|_| "temps invalide")?,
                    u.parse().map_err(|_| "univers invalide")?,
                )?
            }
            _ if cmd.starts_with("PATCHCHECK ") => {
                let (tag, action) = cmd[11..]
                    .trim_start()
                    .split_once(' ')
                    .ok_or("PATCHCHECK numéro opération")?;
                let tag = tag
                    .parse::<u64>()
                    .map_err(|_| "numéro de requête invalide")?;
                let action = action.trim_start();
                if action.len() > 60000
                    || !matches!(
                        action.split_whitespace().next(),
                        Some("PATCH" | "REPATCH" | "PATCHSET" | "MOVESET" | "PROFILESET")
                    )
                {
                    return Err("opération de patch incorrecte ou trop longue".into());
                }
                // Never invoke the live engine while previewing a proposal.
                let mut next = Session::decode(&self.journal.encode())?;
                let state = match next.engine.apply(action, 0) {
                    Ok(_) => "READY".to_owned(),
                    Err(e) => format!("INVALID {e}"),
                };
                format!("PATCHCHECK #{tag} {state}")
            }
            _ if matches!(
                cmd.split_whitespace().next(),
                Some("PALETTE" | "UNPALETTE" | "APPLYPALETTE")
            ) =>
            {
                // A recall may affect thousands of values. Only publish a
                // validated complete copy, with its canonical journal entry.
                let (next, description) =
                    Session::decode(&self.journal.encode())?.stage_action(cmd)?;
                self.replace(next, true)?;
                description
            }
            _ if matches!(
                cmd.split_whitespace().next(),
                Some("PATCHSET" | "MOVESET" | "PROFILESET")
            ) =>
            {
                let mut next = Session::decode(&self.journal.encode())?;
                next.execute(cmd, 0)?;
                let result = self.replace(next, true)?;
                format!(
                    "{} count={} {result}",
                    cmd.split_whitespace().next().unwrap(),
                    cmd.split_whitespace().count() - 1
                )
            }
            "SAVE" => {
                let result = self
                    .journal
                    .encode_for_disk()
                    .and_then(|data| save(path, &data));
                self.receipts.saved(self.revision, result.is_ok());
                result?;
                format!("SAVE revision={}", self.revision)
            }
            "AUTOSAVE ON" => {
                self.cancel_file_review();
                self.receipts.auto_failed = false;
                self.autosave = true;
                cmd.to_string()
            }
            "AUTOSAVE OFF" => {
                self.cancel_file_review();
                self.receipts.auto_failed = false;
                self.autosave = false;
                cmd.to_string()
            }
            "LOAD" | "RECOVER" | "RESTORE" | "RESUME" | "STANDBY" => self.immediate_load(cmd)?,
            "UNDO" | "REDO" => {
                let next = self.journal.prepare(cmd == "REDO")?;
                let result = self.replace(next, true)?;
                format!("{cmd} {result}")
            }
            _ if cmd.starts_with("MM ") => {
                let words: Vec<_> = cmd.split_whitespace().collect();
                match words.as_slice() {
                    ["MM", "FRAME", ..] => {
                        self.ask(Request::Line(crate::mapper::simulate_frame(&words)?))?
                    }
                    ["MM", "GO", _, _] => {
                        let start = std::time::Instant::now();
                        let (ack, trigger) = self.request(Request::Line(cmd.to_owned()))?;
                        let ack = ack?;
                        let elapsed = start.elapsed().as_micros();
                        let target = trigger.ok_or("GO sans cible")?;
                        let id = target.id;
                        let result = video(&self.mapper, &self.meter, target)?;
                        format!(
                            "{ack} event={id} light_ack_us={elapsed} total_us={} {result}",
                            start.elapsed().as_micros()
                        )
                    }
                    ["MM", "SYNC"] => format!("MM SYNC {}", self.meter.receipt.stats()),
                    ["MM", "CHANGE"] => format!("MM CHANGE {}", self.meter.change.stats()),
                    ["MM", "SYNC", "RESET"] => {
                        self.meter.reset();
                        cmd.to_string()
                    }
                    _ => self
                        .mapper
                        .lock()
                        .map_err(|_| "pair indisponible")?
                        .command(cmd)?,
                }
            }
            _ => {
                let response = self.run(cmd)?;
                if persistent(cmd) {
                    self.journal.record(response.clone());
                    self.revision += 1;
                }
                response
            }
        };
        self.after_edit(cmd, previous, answer)
    }
    fn after_edit(&mut self, cmd: &str, previous: u64, mut answer: String) -> Reply {
        self.history_stage.invalidate(self.revision);
        let mut words = cmd.split_whitespace();
        if matches!(
            (words.next(), words.next()),
            (
                Some("TC"),
                Some(
                    "PLAY"
                        | "PAUSE"
                        | "STOP"
                        | "SEEK"
                        | "RATE"
                        | "BPM"
                        | "TAP"
                        | "BEAT"
                        | "MTC"
                        | "LTC"
                        | "ART"
                        | "SYNC"
                )
            ) | (Some("STOP"), Some("ALL"))
                | (Some("RELEASE"), None)
        ) {
            self.transport = self.transport.saturating_add(1);
        }
        if previous != self.revision {
            self.discard_reviews();
            self.points = None;
            self.bridge.retire();
            // Journal the canonical statement but do not echo OSC paths or values.
            if answer.starts_with("MAPSET ") || answer.starts_with("MAPDROP ") {
                answer = format!(
                    "{} revision={}",
                    answer
                        .split_whitespace()
                        .take(3)
                        .collect::<Vec<_>>()
                        .join(" "),
                    self.revision
                );
            }
        }
        if self.autosave && previous != self.revision && cmd != "RESUME" {
            let saved = self
                .journal
                .encode_for_disk()
                .and_then(|data| save(Path::new("autosave.journal"), &data));
            if let Err(e) = saved {
                self.receipts.auto_failed = true;
                self.autosave = false;
                return Err(format!(
                    "commande appliquée revision={} mais AUTOSAVE suspendu : {e}",
                    self.revision
                ));
            }
        }
        if matches!(cmd, "STATUS" | "STATUS CUES3") {
            answer.push_str(if self.autosave {
                " autosave=on"
            } else {
                " autosave=off"
            });
        }
        Ok(answer)
    }
}
pub fn video(mapper: &Mutex<Mapper>, meter: &Measurements, target: Trigger) -> Reply {
    let mut peer = mapper.lock().map_err(|_| "pair indisponible")?;
    let Trigger {
        id,
        cue,
        issued,
        live,
    } = target;
    if live.upgrade().is_none() || issued.elapsed() > std::time::Duration::from_millis(100) {
        meter.miss(id);
        return Err("lecture appliquée, ordre vidéo périmé".into());
    }
    match peer.cue_at(cue, issued) {
        Ok(result) => {
            if let Some(at) = peer.received {
                meter.video(id, at)
            };
            Ok(result)
        }
        Err(e) => {
            meter.miss(id);
            Err(format!("lecture appliquée, vidéo en échec ({e})"))
        }
    }
}
impl Editor {
    pub fn new(
        sender: Channel,
        wake: crate::cadence::Wake,
        mapper: Arc<Mutex<Mapper>>,
        meter: Measurements,
        ports: Ports,
    ) -> Self {
        let Ports {
            bridge,
            midi,
            network,
            sockets,
        } = ports;
        Self {
            usb: Default::default(),
            transfer: Default::default(),
            checkpoint: None,
            recipe_review: None,
            recipe_serial: 0,
            renumber: renumber::Reviews::default(),
            calibration_review: None,
            pixel_review: None,
            points: None,
            tracking: None,
            audio: Default::default(),
            editing: Default::default(),
            editing_origin: std::time::Instant::now(),
            transport: 0,
            replica: Default::default(),
            cluster: Default::default(),
            sender,
            sockets,
            network,
            midi,
            bridge,
            wake,
            journal: Journal::default(),
            fixture_edits: 0,
            midi_review: None,
            receipts: desk_view::Receipts::default(),
            live_save: live_save::Job::default(),
            history_stage: history_stage::Stage::default(),
            revision: 0,
            autosave: false,
            mapper,
            meter,
        }
    }
    pub fn line(&mut self, raw: &str) -> Option<String> {
        self.live_save.poll(&mut self.receipts);
        self.expire_file_review(std::time::Instant::now());
        self.history_stage.invalidate(self.revision);
        let cmd = raw.trim().to_ascii_uppercase();
        // A local desk must recognise a restarted process even when the OS
        // recycles its PID. This is a lifetime marker, not an access token.
        // Keep this read outside the show journal and the render queue.
        if cmd == "LOCALID" {
            static BIRTH: std::sync::OnceLock<u128> = std::sync::OnceLock::new();
            let birth = BIRTH.get_or_init(|| {
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap_or_default()
                    .as_nanos()
            });
            return Some(format!("OK LOCALID {} {birth}", std::process::id()));
        }
        if cmd == "QUIT" {
            self.close_ports();
            let _ = self.ask(Request::Quit);
            return None;
        }
        // Unlike older CLI commands the case menu is an exact protocol:
        // do not repair casing, leading whitespace or trailing control bytes.
        if raw != cmd
            && (matches!(
                cmd.split_whitespace().next(),
                Some("POOLCHANGE" | "POOLPLAN")
            ) || (cmd.split_whitespace().next() == Some("POOLSTORE")
                && (matches!(cmd.split_whitespace().nth(3), Some("P" | "E"))
                    || cmd.split_whitespace().nth(5).is_some()))
                || (cmd.split_whitespace().next() == Some("POOLTOUCH")
                    && cmd.split_whitespace().nth(3) == Some("E"))
                || (cmd.split_whitespace().next() == Some("POOLVIEW")
                    && cmd.split_whitespace().nth(4) == Some("EFFECTS")))
        {
            let op = cmd.split_whitespace().next().unwrap();
            let tag = cmd
                .split_whitespace()
                .nth(1)
                .filter(|s| sheet_tag(s))
                .unwrap_or("0");
            return Some(format!("ERR {op} #{tag} requête non canonique"));
        }
        if raw != cmd
            && cmd.split_whitespace().next() == Some("PATCHEDIT")
            && matches!(cmd.split_whitespace().nth(3), Some("LIBMODE" | "FIXDELETE"))
        {
            let tag = cmd
                .split_whitespace()
                .nth(2)
                .filter(|s| sheet_tag(s))
                .unwrap_or("0");
            return Some(format!("ERR PATCHEDIT #{tag} requête non canonique"));
        }
        // Keep library metadata canonical even though verbs are case insensitive.
        if cmd.starts_with("PATCHEDIT ")
            && matches!(
                cmd.split_ascii_whitespace().nth(3),
                Some("INSERT" | "RDMINSERT")
            )
        {
            let words = raw.split_ascii_whitespace();
            if words
                .clone()
                .skip(4)
                .any(|s| s.bytes().any(|b| b.is_ascii_lowercase()))
            {
                if let Some(tag) = words.clone().nth(2).filter(|s| sheet_tag(s)) {
                    return Some(format!(
                        "ERR PATCHEDIT #{tag} données de bibliothèque invalides"
                    ));
                }
            }
        }
        let reply = self.process(&cmd);
        // Add the receipt only after the canonical edit was journalled and
        // autosave attempted. No other editor request can interleave here.
        if cmd.split_whitespace().next() == Some("GROUPEDIT") {
            return Some(group_pool::receipt(&cmd, reply, self.revision));
        }
        if cmd.split_whitespace().take(2).eq(["REMOTE", "EDIT"]) {
            return Some(remote_test::receipt(&cmd, reply, self.revision));
        }
        let (envelope, prefix) = if cmd.starts_with("WINGEDIT ") {
            ("WINGEDIT", "WINGEDIT ")
        } else {
            ("PARTEDIT", "PARTEDIT ")
        };
        if let Some(tag) = cmd
            .strip_prefix(prefix)
            .and_then(|args| args.split_whitespace().nth(1))
            .filter(|s| sheet_tag(s))
        {
            return Some(match reply {
                Ok(r) => format!("OK {r} revision={} #{tag}", self.revision),
                Err(e) if e.starts_with("commande appliquée ") => format!("ERR {e} #{tag}"),
                Err(e) => format!(
                    "ERR {envelope} #{tag} {}",
                    e.strip_prefix(prefix).unwrap_or(&e)
                ),
            });
        }
        Some(match reply {
            Ok(r) => format!("OK {r}"),
            Err(e) => format!("ERR {e}"),
        })
    }
}
pub fn input(mut editor: Editor, out: SyncSender<String>) {
    for raw in io::stdin().lock().lines().map_while(Result::ok) {
        let Some(reply) = editor.line(&raw) else {
            return;
        };
        let _ = out.send(reply);
    }
    editor.disconnect();
}
#[cfg(test)]
mod mtc_prepare;

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ai_sequence_keeps_the_pending_launch_follow_and_video_receipt() {
        let mut live = Live::default();
        let send = |s: &mut Live, cmd: &str, now| s.apply(Request::Line(cmd.into()), now);
        for line in [
            "PATCH 1 9 511 DIM16",
            "SELECT 1",
            "SET DIM 5000",
            "ADJUST DIM -100",
            "STORE 7:0.001 300 10",
            "STORE 7:65535 0",
            "LABEL CUE 7:0.001 C389",
            "LINK 7:0.001 MM 65536",
            "FOLLOW 7:0.001 150",
            "CLEAR",
            "GO 7:0.001",
            "HOLDSEQ 7 ON",
        ] {
            send(&mut live, line, 0).unwrap();
        }
        let revision = live.revision;
        let (stamp, _, _) = live.engine.sheet_state_exact(7);
        let before = live.engine.frames(2000);
        for _ in 0..3 {
            assert_eq!(
                send(&mut live, "AISEQ 8 1 24", 2000).unwrap(),
                format!("AISEQ #8 first=1 next=- 7@2@-@0.001@{stamp}@HELD@ON revision={revision}")
            );
            assert_eq!(send(&mut live, "AICUES 9 7 0 1", 2000).unwrap(),
                format!("AICUES #9 seq=7 first=0 next=65535 live=0.001 stamp={stamp} state=HELD tracking=ON name=- 0.001@300@10@150@1@1@65536@C389 revision={revision}"));
            assert!(send(&mut live, "AIFIXTURE 2 1", 2000)
                .unwrap()
                .starts_with("AIFIXTURE #2 fid=1 universe=9 address=511 profile=DIM16 "));
            for bad in [
                "AIFIXTURE 3 0",
                "AIFIXTURE 3 01",
                "AIFIXTURE 3 65536",
                "AIFIXTURE 3 65535",
                "AIFIXTURE 3 1 ; GO 7:65535",
                "AISEQ 2 1 25",
                "AICUES 3 7 0.001 0",
                "AICUES 3 7 0 1 ; GO 7:65535",
            ] {
                assert!(send(&mut live, bad, 2000).is_err());
            }
        }
        // Not available as an ordinary Engine::apply action, even in a batch.
        for cmd in [
            "AISEQ 4 1 2",
            "AICUES 5 7 0 1",
            "AIGROUPS 6 1 1",
            "AIFIXTURE 8 1",
        ] {
            assert!(!persistent(cmd));
            assert!(live.engine.apply(cmd, 2000).is_err());
        }
        assert_eq!(live.revision, revision);
        assert_eq!(live.engine.frames(2000), before);
        assert_eq!(live.engine.take_launch(), Some((7, 9)));
        assert_eq!(live.engine.take_mapper_cue(), Some(65536));
        send(&mut live, "HOLDSEQ 7 OFF", 2000).unwrap();
        assert!(live.engine.drive(2459).is_empty());
        assert_eq!(live.engine.drive(2460), [(7, 9, None)]);
        assert!(send(&mut live, "AISEQ 10 7 1", 2460)
            .unwrap()
            .contains("@65535@"));
    }

    #[test]
    fn ai_sequence_does_not_advance_the_temporary_executor_timer() {
        let mut live = Live::default();
        let send = |s: &mut Live, cmd: &str, now| s.apply(Request::Line(cmd.into()), now);
        for cmd in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 65535",
            "STORE 2:1 0",
            "CLEAR",
            "ASSIGN 1:1 2:1",
        ] {
            send(&mut live, cmd, 0).unwrap();
        }
        let wing = send(&mut live, "WING 11 WINGID 1", 0).unwrap();
        let base = wing
            .split_once(" base=")
            .unwrap()
            .1
            .split_whitespace()
            .next()
            .unwrap()
            .parse::<u64>()
            .unwrap();
        let stamp = live.engine.sheet_state_exact(2).0;
        let down = format!(
            "EXEC 1:1 TEMP 500 0 2:1 {stamp} {} {}",
            live.revision,
            base + 1
        );
        send(&mut live, &down, 0).unwrap();
        assert!(send(&mut live, "AISEQ 1 1 1", 501)
            .unwrap()
            .contains("@RUNNING@"));
        assert!(send(&mut live, "AICUES 2 3 0 1", 501).is_err());
        assert!(live.engine.playing(2));
        live.engine.drive(501);
        assert!(!live.engine.playing(2));
    }

    #[test]
    fn legacy_summary_and_marker_list_cannot_hide_a_cue_or_consume_a_launch() {
        let mut live = Live::default();
        let send = |live: &mut Live, text: &str| live.apply(Request::Line(text.into()), 0);
        for line in [
            "PATCH 1 9 511 DIM16",
            "SELECT 1",
            "SET DIM 43981",
            "STORE 1:1 0",
            "STORE 1:1.11 0",
            "CLEAR",
            "LINK 1:1.11 MM 65536",
            "TC ADD 44 1:1.11",
            "GO 1:1.11",
        ] {
            send(&mut live, line).unwrap();
        }
        let revision = live.revision;
        for read in ["TC LIST", "STATUS"] {
            assert_eq!(
                send(&mut live, read).unwrap_err(),
                format!("{read} cue décimale, relire avec CUES3")
            );
            for bad in ["  CUES3", " CUES3 CUES3", " CUES3 STOP ALL"] {
                assert!(send(&mut live, &format!("{read}{bad}")).is_err());
            }
        }
        assert!(send(&mut live, "STATUS CUES3")
            .unwrap()
            .contains("cues=[1, 1.11] live=Some(1.11)"));
        assert_eq!(
            send(&mut live, "TC LIST CUES3").unwrap(),
            "TC LIST 44@1:1.11"
        );
        assert_eq!(live.revision, revision);
        assert_eq!(live.engine.take_launch(), Some((1, 9)));
        assert_eq!(live.engine.take_mapper_cue(), Some(65536));
    }

    #[test]
    fn sheet_receipts_do_not_weaken_guarded_edits() {
        let mut live = Live::default();
        let mut run = |line: &str| live.apply(Request::Line(line.into()), 0);
        for command in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 8",
            "STORE 1:2 900",
            "CLEAR",
        ] {
            run(command).unwrap();
        }
        let snapshot = "seq=1 tracking=ON live=- 2@900@0@OFF@1@-";
        assert_eq!(run("SHEET 1").unwrap(), format!("SHEET {snapshot}"));
        let before = run("SHEET 1 88").unwrap();
        assert_eq!(before, format!("SHEET #88 {snapshot} revision=5"));
        for line in [
            "SHEET 1 0",
            "SHEET 0 9",
            "SHEET 1 3 4",
            "SHEET 1 18446744073709551616",
            "PARTEDIT 4 9 FOLLOW 1:2 100",
            "PARTEDIT 5 0 CUE_TIME 1:2 1 2",
            "PARTEDIT 5 9 SELECT 1",
            "PARTEDIT 5 9 GO 1:2",
            "PARTEDIT 5 9 SHEET 1",
            "PARTEDIT 5 9 FOLLOW 1:2 ON",
            "PARTEDIT 5 9 FOLLOW 2 10",
            "PARTEDIT 5 9 CUE_TIME 1:2 3 4 ; STOP 1",
            "PARTEDIT 5 9 CUE_TIME 1:2 1 4294967296",
            "PARTEDIT 5 9 TRACKING 1 OFF ; FOLLOW 1:2 OFF",
            "PARTEDIT 5 9 TRACKING 1 0",
        ] {
            assert!(run(line).is_err(), "{line}");
            assert_eq!(run("SHEET 1 88").unwrap(), before);
        }
        assert_eq!(
            run("PARTEDIT 5 18446744073709551615 CUE_TIME 1:2 0 4294967295").unwrap(),
            "CUE_TIME 1:2 0 4294967295"
        );
        assert_eq!(run("PARTEDIT 6 10 FOLLOW 1:2 0").unwrap(), "FOLLOW 1:2 0");
        assert!(run("PARTEDIT 6 11 FOLLOW 1:2 OFF").is_err());
        assert_eq!(
            run("PARTEDIT 7 12 TRACKING 1 OFF").unwrap(),
            "TRACKING 1 OFF"
        );
        assert_eq!(
            run("SHEET 1 99").unwrap(),
            "SHEET #99 seq=1 tracking=OFF live=- 2@0@4294967295@0@1@- revision=8"
        );
    }
    #[test]
    fn program_timing_is_guarded_and_its_tagged_reads_are_passive() {
        let mut live = Live::default();
        let send = |live: &mut Live, text: &str| live.apply(Request::Line(text.into()), 0);
        for line in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "PROGEDIT 2 SET DIM 4321",
            "STORE 1 0",
            "LINK 1 MM 443",
            "GO 1",
        ] {
            send(&mut live, line).unwrap();
        }
        for line in [
            "PTIME FADE DIM 11",
            "PROGEDIT 4 PTIME FADE DIM 11",
            "PROGEDIT 05 PTIME DELAY DIM 11",
            "PROGEDIT 5 PTIME DELAY DIM 100 THRU 500 ; CLEAR",
            "PROGEDIT 5 PTIME FADE DIM 11 FEATURE",
            "PROGEDIT 5 PTIMEVIEW 17 5 1 1 DIM",
            "PTIMEVIEW 17 4 1 1 DIM",
            "PTIMEVIEW 17 5 1 2 DIM",
        ] {
            send(&mut live, line).expect_err(line);
        }
        assert_eq!(
            send(&mut live, "PTIMEVIEW 18 5 1 1 DIM").unwrap(),
            "PTIMEVIEW #18 5 1 1 0 DIM@-@-@1"
        );
        assert_eq!(live.revision, 5);
        assert_eq!(live.engine.take_mapper_cue(), Some(443));
        assert_eq!(live.engine.take_launch(), Some((1, 1)));
        assert_eq!(
            send(&mut live, "PROGEDIT 5 PTIME FADE DIM 11").unwrap(),
            "PTIME FADE DIM 11"
        );
        send(&mut live, "PROGEDIT 5 PTIME DELAY DIM 88").unwrap_err();
        assert_eq!(
            send(&mut live, "PTIMEVIEW 19 6 1 1 DIM").unwrap(),
            "PTIMEVIEW #19 6 1 1 0 DIM@11@-@1"
        );
        assert_eq!(live.revision, 6);
        live.revision = u64::MAX;
        send(&mut live, "PROGEDIT 18446744073709551615 PTIME FADE DIM 0").unwrap_err();
    }
    #[test]
    fn pair_checks_both_attributes_before_mutation_and_uses_one_revision() {
        let mut live = Live::default();
        let mut send = |text: &str| live.apply(Request::Line(text.into()), 0);
        send("PATCH 1 1 1 GOBO=1,COLOR=3+2").unwrap();
        send("SELECT 1").unwrap();
        for cmd in [
            "PROGEDIT 1 SETPAIR GOBO 257 COLOR 32768",
            "PROGEDIT 2 SETPAIR GOBO 257 PAN 50",
            "PROGEDIT 2 SETPAIR GOBO 257 COLOR 65536",
            "PROGEDIT 2 SETPAIR GOBO 257 GOBO 0",
            "PROGEDIT 2 SETPAIR GOBO 257 COLOR 1 ; CLEAR",
        ] {
            assert!(send(cmd).is_err(), "{cmd}");
        }
        assert_eq!(
            send("PROGEDIT 2 SETPAIR GOBO 257 COLOR 32768").unwrap(),
            "SETPAIR GOBO 257 COLOR 32768"
        );
        assert!(send("PROGEDIT 2 SETPAIR GOBO 0 COLOR 0").is_err());
        assert_eq!(live.revision, 3);
        assert_eq!(&live.engine.frames(0)[&1][..3], &[1, 0, 128]);
    }
    #[test]
    fn linked_controls_never_split_a_revision_or_apply_a_stale_direct_edit() {
        let mut live = Live::default();
        let mut send = |text: &str| live.apply(Request::Line(text.into()), 0);
        send("PATCH 1 1 1 GOBO=1,COLOR=3+2,GOBO2=4").unwrap();
        send("SELECT 1").unwrap();
        for command in [
            "PROGEDIT 1 SETLINKED GOBO 257 COLOR 32768 GOBO2 65535",
            "PROGEDIT 02 SETLINKED GOBO 257 COLOR 32768 GOBO2 65535",
            "PROGEDIT 2 SETLINKED GOBO 257 COLOR 32768 PAN 65535",
            "PROGEDIT 2 SETLINKED GOBO 257 COLOR 32768 GOBO2 65536",
            "PROGEDIT 2 DIRECT SETLINKED GOBO 257 COLOR 32768 GOBO2 7 ; CLEAR",
        ] {
            assert!(send(command).is_err(), "{command}");
        }
        let linked = "SETLINKED GOBO 257 COLOR 32768 GOBO2 65535";
        assert_eq!(send(&format!("PROGEDIT 2 {linked}")).unwrap(), linked);
        assert!(send(&format!("PROGEDIT 2 DIRECT {linked}")).is_err());
        assert_eq!(
            send(&format!("PROGEDIT 3 DIRECT {linked}")).unwrap(),
            linked
        );
        assert_eq!(live.revision, 4);
        assert_eq!(&live.engine.frames(0)[&1][..4], &[1, 0, 128, 255]);
    }

    #[test]
    fn signed_grid_edits_validate_revision_before_mutating() {
        let mut live = Live::default();
        let send = |l: &mut Live, cmd: &str| l.apply(Request::Line(cmd.into()), 0);
        send(&mut live, "PATCH 1 1 1 DIM").unwrap();
        assert_eq!(
            send(&mut live, "GRIDEDIT 1 GRID MAP SIGNED 1:-1:0").unwrap(),
            "GRID MAP SIGNED 1:-1:0"
        );
        assert!(send(&mut live, "GRIDVIEW 0 11")
            .unwrap_err()
            .starts_with("GRIDVIEW #11 "));
        let current = send(&mut live, "GRIDVIEW 0 11 SIGNED").unwrap();
        assert!(current.ends_with("1@-1@0@0@0 revision=2"));
        for rev in ["1", "02", "+2", "18446744073709551615"] {
            let cmd = format!("GRIDEDIT {rev} GRID TRANSLATE SIGNED 1 0 0");
            assert!(send(&mut live, &cmd).is_err());
            assert_eq!(current, send(&mut live, "GRIDVIEW 0 11 SIGNED").unwrap());
        }
        assert!(send(&mut live, "GRIDEDIT 02 GRID map signed 1:1:0").is_err());
        send(&mut live, "GRIDEDIT 2 GRID TRANSLATE SIGNED 1 0 0").unwrap();
        assert!(send(&mut live, "GRIDVIEW 0 12")
            .unwrap()
            .ends_with("1@0@0@0@0 revision=3"));
        live.revision = u64::MAX;
        assert!(send(
            &mut live,
            "GRIDEDIT 18446744073709551615 GRID TRANSLATE SIGNED -1 0 0"
        )
        .is_err());
        assert_eq!(live.revision, u64::MAX);
    }

    #[test]
    fn a_live_pickup_between_read_and_commit_preserves_the_fader_and_revision() {
        let mut live = Live::default();
        let send = |live: &mut Live, cmd: &str| live.apply(Request::Line(cmd.into()), 100);
        for line in [
            "PATCH 1 1 1 DIM16",
            "SELECT 1",
            "SET DIM 65535",
            "STORE 1 0",
            "CLEAR",
            "ASSIGN 1:1 1:1",
            "GO 1",
            "EXEC 1 MOVE 65535",
            "EXEC 1 MOVE 32768",
        ] {
            send(&mut live, line).unwrap();
        }
        assert_eq!(live.revision, 6);
        for invalid in [
            "6 FADER 1 10000 IFLEVEL 65535",
            "5 FADER 1 10000 IFLEVEL 32768",
            "06 FADER 1 10000 IFLEVEL 32768",
            "6 FADER 1 10000 IFLEVEL 32768 ; CLEAR",
            "6 FADER 1 10000 IFLEVEL 32768 EXTRA",
            "6 FADER 1 10000 IFLEVEL +32768",
            "6 FADER 1 65536 IFLEVEL 32768",
            "6 FADER 1 10000 IFLEVEL",
            "6 FADER 2 10000 IFLEVEL 32768",
            "6 MASTER 0 IFLEVEL 65535",
        ] {
            let error = send(&mut live, &format!("MIXEDIT {invalid}")).unwrap_err();
            assert!(error.starts_with("MIXEDIT "), "{error}");
            assert_eq!(live.revision, 6);
            assert_eq!(&live.engine.frames(100)[&1][..2], &[0x80, 0]);
        }
        let command = "MIXEDIT 6 FADER 1 10000 IFLEVEL 32768";
        assert_eq!(send(&mut live, command).unwrap(), "FADER 1 10000");
        assert_eq!(live.revision, 7);
        assert!(send(&mut live, command).is_err());
        assert_eq!(&live.engine.frames(100)[&1][..2], &[0x27, 0x10]);
        assert_eq!(send(&mut live, "MIXEDIT 7 FADER 1 0").unwrap(), "FADER 1 0");
        live.revision = u64::MAX;
        assert!(send(
            &mut live,
            "MIXEDIT 18446744073709551615 FADER 1 200 IFLEVEL 0"
        )
        .is_err());
        assert_eq!(live.revision, u64::MAX);
    }

    #[test]
    fn guarded_edits_are_revision_checked_and_cannot_launch_or_append_queries() {
        let mut live = Live::default();
        let send = |l: &mut Live, text: &str| l.apply(Request::Line(text.into()), 0);
        send(&mut live, "PATCH 1 1 1 DIM").unwrap();
        assert_eq!(send(&mut live, "GRIDEDIT 1 SELECT 1").unwrap(), "SELECT 1");
        assert_eq!(
            send(&mut live, "PROGEDIT 2 SET DIM 65535").unwrap(),
            "SET DIM 65535"
        );
        assert_eq!(
            send(&mut live, "CALIBEDIT 3 CALIBRATE 1 DIM 0 32768").unwrap(),
            "CALIBRATE 1 DIM 0 32768"
        );
        for cmd in [
            "CALIBEDIT 3 CALIBRATE 1 DIM 0 100",
            "PROGEDIT 4 GO 1",
            "GRIDEDIT 4 SET PAN 8",
            "CALIBEDIT 4 INSPECT 1 DIM 1",
            "PROGEDIT 4 PROGRAMMER",
            "PROGEDIT 1 CLEAR",
        ] {
            assert!(send(&mut live, cmd).is_err(), "{cmd}");
        }
        assert_eq!(live.revision, 4);
        assert!(send(&mut live, "INSPECT 1 DIM 42")
            .unwrap()
            .ends_with("revision=4"));
        assert_eq!(live.engine.frames(2)[&1][0], 128);
    }

    #[test]
    fn mounting_cannot_be_applied_to_an_unseen_fixture_or_start_playback() {
        let mut live = Live::default();
        let mut send = |text: &str| live.apply(Request::Line(text.into()), 0);
        send("PATCH 1 1 1 DIM").unwrap();
        assert_eq!(
            send("SCENEEDIT 1 POSITION 1 0 0 4 0 15").unwrap(),
            "POSITION 1 0 0 4 0 15"
        );
        for wrong in [
            "SCENEEDIT 1 POSITION 1 RESET",
            "SCENEEDIT 2 GO 1",
            "SCENEEDIT 2 PATCH 2 1 2 DIM",
        ] {
            assert!(send(wrong).unwrap_err().starts_with("SCENEEDIT "));
        }
        assert!(send("POSES 1").unwrap().contains("1@USER@0@0@4@0@15"));
        assert_eq!(
            send("SCENEEDIT 2 POSITION 1 RESET").unwrap(),
            "POSITION 1 RESET"
        );
        assert_eq!(live.revision, 3);
    }

    #[test]
    fn stale_swap_never_changes_live() {
        let mut live = Live::default();
        live.apply(Request::Line("PATCH 1 1 1 DIM".into()), 0)
            .unwrap();
        let (retire, old) = mpsc::sync_channel(1);
        assert!(live
            .apply(
                Request::Replace {
                    revision: 0,
                    next: Box::default(),
                    keep: true,
                    retire
                },
                1
            )
            .is_err());
        assert_eq!(live.revision, 1);
        assert!(live.engine.frames(2).contains_key(&1));
        assert!(old.recv().unwrap().frames(2).is_empty());
    }
}
