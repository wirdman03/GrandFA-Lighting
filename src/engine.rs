mod ai_fixture;
mod ai_sequence;
mod align;
mod assign_catalog;
mod at_filter;
mod desk_view;
mod encoders;
mod executor;
pub use executor::{FastTarget, PlaybackTicket, PlaybackWindow};
mod fixtures;
mod frame_walk;
mod grid;
mod group_pool;
mod hold;
pub use hold::SequenceClock;
mod individual;
mod inputs;
pub use inputs::PixelSignal;
pub mod maps;
pub mod midi_cues;
mod mixer;
mod motion;
mod overrides;
mod palettes;
mod parts;
mod patch;
mod preset_key;
mod preset_pools;
pub use preset_pools::Moment;
mod preset_refs;
mod priority;
mod program_cells;
mod program_clock;
mod program_cycle_steps;
mod program_fades;
mod program_phase;
mod program_speed;
mod program_steps;
mod program_timing;
mod programmer;
mod recipes;
pub use recipes::RecipeMerge;
mod relative;
mod releases;
mod remote;
pub use remote::valid_remote_osc;
mod renumber;
pub use renumber::{RenumberPlan, RenumberStage};
mod scenery;
mod sheet;
mod surface;
mod surface_layers;
mod time_masters;
mod tracking;
mod universal;
pub use crate::cue_number::{CueAddress, CueField, CueNumber};
use crate::phaser::Phaser;
use crate::profiles::attribute as attr;
use crate::timecode::Input as TimeInput;
use mixer::{address, Mixer};
use patch::Fixture;
use std::collections::{BTreeMap as Map, BTreeSet};
pub use universal::{ColorLayer, UniversalEdit};
type Result<T> = std::result::Result<T, String>;
type Key = (u16, &'static str);
type Look = Map<Key, Value>;
#[derive(Clone, Copy, Debug, PartialEq)]
enum Value {
    Level(u16),
    Preset(u16, i32),
    Effect(Phaser),
    Pattern(u16, motion::Phase, crate::pattern::Clock),
}
#[derive(Clone, Default)]
struct Cue {
    identity: u64,
    name: String,
    parts: Map<u16, parts::Part>,
    parts_by_key: Map<Key, u16>,
    mapper_cue: Option<u32>,
    bindings: maps::Bindings,
    midi: midi_cues::Bindings,
    values: Look,
    adjustments: relative::Changes,
    recipes: Map<u16, recipes::Row>,
    cooked: Option<recipes::Cooked>,
    follow: Option<u64>,
    times: program_timing::Times,
    fade: u64,
    delay: u64,
}
#[derive(Default)]
pub struct Engine {
    triggered: Option<u32>,
    pub timeline: crate::timecode::Timeline,
    time_inputs: crate::time_inputs::TimeInputs,
    midi_time: Option<u16>,
    art_time: Option<(u16, u8)>,
    launched: Option<(u16, u16)>,
    fixtures: fixtures::Rig,
    scenery: scenery::Scenery,
    patch: Map<u16, Fixture>,
    addresses: Map<(u16, usize), u16>,
    virtual_dims: BTreeSet<u16>,
    // Depth of explicit Library replacements and removals in this replay.
    fixture_edits: usize,
    selection: Vec<u16>,
    grid: grid::Grid,
    other_grid: grid::Grid,
    individual: [Option<individual::Cursor>; 2],
    grids: Map<u16, grid::Grid>,
    programmer: programmer::Layer<Value>,
    program_times: [program_timing::Times; 2],
    program_moves: program_fades::Moves,
    patterns: Map<u16, crate::pattern::Pattern>,
    speeds: crate::pattern::Speeds,
    blind: bool,
    // Unlike BLIND, this masks the direct programmer without swapping banks.
    program_muted: bool,
    moment: Option<Box<Moment>>,
    // Only a newly staged pool edit may transfer an in-flight one-shot.
    keep_moment: bool,
    other_selection: Vec<u16>,
    other_programmer: programmer::Layer<Value>,
    offsets: Map<Key, i32>,
    layers: relative::Layers,
    presets: Map<u16, (&'static str, u16)>,
    dim_phasers: Map<u16, preset_pools::DimPhaser>,
    pool_effects: Map<u16, preset_pools::Effect>,
    pool_patterns: Map<std::sync::Arc<str>, u16>,
    palettes: Map<u16, Vec<palettes::Member>>,
    colors: Map<u16, [u16; 3]>,
    pool_names: Map<(preset_pools::Bank, u16), String>,
    pool_edits: usize,
    // Separate from case moves/deletions and their playback identity guard.
    preset_batches: usize,
    // One-shot live guard for a staged POOLSTORE, never journalled.
    capture_implicit: bool,
    mixer: Mixer,
    time_masters: time_masters::Masters,
    overrides: overrides::State,
    bus: inputs::Bus,
    desk: executor::Desk,
    remote: remote::Remote,
    groups: tracking::Table<u16, Vec<u16>>,
    audition: program_clock::Audition,
    effect_start: program_clock::Origins,
    // A coordinated free-running pair belongs to one ID and one layer.
    paired_free: BTreeSet<(u16, bool)>,
    video: Map<Key, crate::video::Route>,
    master: Option<u16>,
}
fn offset(s: &str) -> Result<i32> {
    s.parse::<i32>()
        .ok()
        .filter(|v| (-65535..=65535).contains(v))
        .ok_or("décalage hors plage".into())
}
fn number(s: &str) -> Result<u16> {
    s.parse()
        .map_err(|_| format!("entier 0..65535 attendu : {s}"))
}
fn dmx_byte(level: u16) -> u8 {
    ((u32::from(level) + 128) / 257) as u8
}
fn id(s: &str) -> Result<u16> {
    let n = number(s)?;
    if n == 0 {
        Err("identifiant nul".into())
    } else {
        Ok(n)
    }
}
fn duration(s: &str) -> Result<u64> {
    s.parse::<u32>()
        .map(u64::from)
        .map_err(|_| "durée invalide".into())
}
impl Engine {
    /// A cold load starts the effect clocks at the render boundary.
    pub fn start_clocks(&mut self, now: u64) {
        self.speeds.inherit(&crate::pattern::Speeds::default(), now);
        self.effect_start.restart(now);
        self.layers.effect_start.restart(now);
    }
    /// Count patched fixtures and stored cues across all sequences for recovery.
    pub fn journal_counts(&self) -> (usize, usize) {
        (
            self.patch.len(),
            self.mixer.sequences.values().map(|s| s.cues.len()).sum(),
        )
    }
    pub fn cue_addresses(&self, limit: usize) -> Vec<CueAddress> {
        self.mixer
            .sequences
            .iter()
            .flat_map(|(&s, seq)| seq.cues.keys().map(move |&n| (s, n)))
            .take(limit)
            .collect()
    }
    // Memory used by origins, envelopes and undo, even while output is muted.
    fn live_programmer(&self) -> &Look {
        if self.blind {
            &self.other_programmer
        } else {
            &self.programmer
        }
    }
    fn pattern_level(
        &self,
        id: u16,
        phase: u16,
        clock: crate::pattern::Clock,
        local_ticks: u128,
        now: u64,
        offset: Option<crate::pattern::Offset>,
    ) -> i32 {
        use crate::pattern::Master;
        let ticks = match clock.master {
            Master::Free => local_ticks,
            Master::Timecode => u128::from(self.timeline.position(now)) * 100,
            Master::Shared(n) => self.speeds.ticks(usize::from(n), now),
        };
        self.patterns[&id].sample(ticks, phase, clock, offset)
    }
    fn resolve(&self, v: Value, elapsed: u64, now: u64) -> u16 {
        self.resolve_ticks(v, hold::ticks(elapsed), now)
    }
    fn resolve_ticks(&self, v: Value, local_ticks: u128, now: u64) -> u16 {
        match v {
            Value::Level(n) => n,
            Value::Effect(e) => e.sample_ticks(local_ticks),
            Value::Pattern(id, phase, clock) => {
                self.pattern_level(id, phase.angle, clock, local_ticks, now, None) as u16
            }
            Value::Preset(p, delta) => (self.presets[&p].1 as i32 + delta).clamp(0, 65535) as u16,
        }
    }
    fn check_selection(&self, a: &str) -> Result<()> {
        self.compatible(&self.selection, a)
    }
    fn compatible(&self, group: &[u16], a: &str) -> Result<()> {
        if group.is_empty() {
            return Err("sélection vide".into());
        }
        if group
            .iter()
            .any(|i| self.patch[i].profile.width(a).is_none())
        {
            return Err("attribut absent de la sélection".into());
        }
        Ok(())
    }
    pub fn take_launch(&mut self) -> Option<(u16, u16)> {
        self.launched.take()
    }
    pub fn drive(&mut self, now: u64) -> Vec<(u16, u16, Option<u32>)> {
        let mut launches = Vec::new();
        self.drive_with(now, |_, s, u, video| launches.push((s, u, video)));
        launches
    }
    pub fn drive_with(&mut self, now: u64, mut launch: impl FnMut(&Self, u16, u16, Option<u32>)) {
        self.overrides.tick(now);
        self.expire_temporary(now);
        let events = self.timeline.tick_with(now, |sid, n| {
            self.mixer
                .sequences
                .get(&sid)
                .and_then(|seq| seq.cues.get(&n))
                .map_or(0, |cue| cue.identity)
        });
        for sid in self.timeline.take_releases() {
            let _ = self.stop(sid, 0, now);
        }
        let automatic = self.automations(now, &events);
        for (sid, n, carry) in automatic
            .into_iter()
            .map(|(s, n, carry)| (s, n, Some(carry)))
            .chain(events.into_iter().map(|(s, n)| (s, n, None)))
        {
            let start = match carry {
                Some(carry) => self.follow_cue(sid, n, now, carry),
                None => self.go(sid, n, now),
            };
            if start.is_ok() {
                if let Some((seq, u)) = self.take_launch() {
                    let video = self.take_mapper_cue();
                    launch(self, seq, u, video);
                }
            }
        }
    }
    pub fn playing(&self, sid: u16) -> bool {
        self.mixer
            .sequences
            .get(&sid)
            .is_some_and(|s| s.live.is_some())
    }
    /// A physical LTC input has its own decoder in the monitor. No microphone
    /// samples, device settings or authority are part of a show or an undo.
    pub fn audio_reference(
        &mut self,
        pos: u64,
        motion: crate::time_inputs::Motion,
        at: u64,
    ) -> bool {
        if pos >= crate::time_inputs::LONGEST_LTC_DAY_MS
            || self.midi_time.is_some()
            || self.art_time.is_some()
        {
            return false;
        }
        self.time_inputs.reset();
        self.timeline.reference(TimeInput::Ltc, pos, motion, at);
        true
    }
    pub fn audio_time_off(&mut self, now: u64) {
        if self.midi_time.is_none() && self.art_time.is_none() {
            self.timeline.release_external(now);
            self.time_inputs.reset();
        }
    }
    pub fn art_reference(&mut self, source: u16, stream: u8, pos: u64, at: u64) -> bool {
        if source == 0
            || pos >= 86_400_000
            || self.midi_time.is_some()
            || self.art_time.is_some_and(|owner| owner != (source, stream))
        {
            return false;
        }
        self.time_inputs.reset();
        self.art_time = Some((source, stream));
        self.timeline
            .reference(TimeInput::Art, pos, crate::time_inputs::Motion::Forward, at);
        true
    }
    pub fn art_time_off(&mut self, source: u16, now: u64) {
        if self.art_time.is_some_and(|x| x.0 == source) {
            self.art_time = None;
            self.timeline.release_external(now);
        }
    }
    pub fn midi_mtc(&mut self, source: u16, data: &[u8], now: u64) -> Result<()> {
        if source == 0 {
            return Err("source MIDI nulle".into());
        }
        self.art_time = None;
        if self.midi_time != Some(source) {
            self.time_inputs.reset();
        }
        self.midi_time = Some(source);
        if let Some(pos) = self.time_inputs.mtc(data, now)? {
            self.timeline
                .reference(TimeInput::Mtc, pos, self.time_inputs.motion(), now);
        }
        Ok(())
    }
    pub fn midi_clock(
        &mut self,
        source: u16,
        state: crate::midi_stream::ClockState,
        change: crate::midi_stream::ClockChange,
        now: u64,
    ) {
        self.art_time = None;
        self.midi_time = Some(source);
        self.timeline.midi_clock(state, change, now);
    }
    pub fn midi_time_off(&mut self, now: u64) {
        if self.midi_time.take().is_some() {
            self.timeline.release_external(now);
            self.time_inputs.reset();
        }
    }
    pub fn take_mapper_cue(&mut self) -> Option<u32> {
        self.triggered.take()
    }
    pub fn apply(&mut self, line: &str, now: u64) -> Result<String> {
        let verb = line.split_whitespace().next().unwrap_or_default();
        if verb.eq_ignore_ascii_case("FAST") {
            return self.fast_command(line, now);
        }
        if verb.eq_ignore_ascii_case("POOLCASE") || verb.eq_ignore_ascii_case("POOLCHANGE") {
            return Err("édition de case réservée à POOLCHANGE sur le pupitre".into());
        }
        if verb.eq_ignore_ascii_case("POOLPHASER") || verb.eq_ignore_ascii_case("POOLCYCLE") {
            return Err("Phaser de case réservé à POOLSTORE et POOLTOUCH".into());
        }
        if verb.eq_ignore_ascii_case("POOLEFFECT") || verb.eq_ignore_ascii_case("POOLEFFRUN") {
            return Err("effet de case réservé à POOLSTORE et POOLTOUCH".into());
        }
        if verb.eq_ignore_ascii_case("LIBMODE") || verb.eq_ignore_ascii_case("FIXDELETE") {
            return Err("changement de fiche réservé à PATCHEDIT".into());
        }
        if verb.eq_ignore_ascii_case("DIRECT") {
            return Err("roue réservée à PROGEDIT".into());
        }
        if verb.eq_ignore_ascii_case("PROGMUTE") {
            return Err("PROGMUTE utiliser PROGEDIT avec la révision du programmeur".into());
        }
        if verb.eq_ignore_ascii_case("AISEQ")
            || verb.eq_ignore_ascii_case("AICUES")
            || verb.eq_ignore_ascii_case("AIGROUPS")
            || verb.eq_ignore_ascii_case("AIFIXTURE")
        {
            return Err("lecture IA réservée à l’éditeur local".into());
        }
        if verb.eq_ignore_ascii_case("TIMEEDIT") || verb.eq_ignore_ascii_case("TIMEVIEW") {
            return Err("temps du pupitre réservés à l’éditeur local".into());
        }
        // Pool, phase and timing edits must not advance overrides or consume a pending launch.
        if verb.eq_ignore_ascii_case("PCSTEP") {
            return self.edit_cycle_steps(line);
        }
        if verb.eq_ignore_ascii_case("PSTEP") {
            return self.edit_steps(line);
        }
        if verb.eq_ignore_ascii_case("PSPEED")
            || verb.eq_ignore_ascii_case("PSMASTER")
            || verb.eq_ignore_ascii_case("PMEASURE")
        {
            return self.edit_speed(line, now);
        }
        if verb.eq_ignore_ascii_case("PPHASE") {
            return self.edit_phase(line);
        }
        if verb.eq_ignore_ascii_case("PTIME") {
            return self.edit_timing(line);
        }
        if verb.eq_ignore_ascii_case("CREATEGROUPS") {
            return self.create_groups(line);
        }
        if verb.eq_ignore_ascii_case("CREATEPRESETS") || verb.eq_ignore_ascii_case("COLORPRESET") {
            if line.len() > 128 {
                return Err("édition de preset trop longue".into());
            }
            let record = line.to_ascii_uppercase();
            self.install_universal_at(UniversalEdit::parse(&record)?, None, now)?;
            return Ok(record);
        }
        if verb.eq_ignore_ascii_case("GRIDVIEW") {
            return self.grid_view(line);
        }
        self.overrides.tick(now);
        let reply = self.apply_inner(line, now)?;
        if !self.overrides.inactive() {
            self.overrides.after(&reply, &self.selection, self.blind);
        }
        Ok(reply)
    }
    fn apply_inner(&mut self, line: &str, now: u64) -> Result<String> {
        let upper = line.to_ascii_uppercase();
        let words: Vec<_> = upper.split_whitespace().collect();
        if let ["SETCELLS", fields @ ..] = words.as_slice() {
            self.set_cells(&upper, fields, now)?;
            self.triggered = None;
            self.launched = None;
            return Ok(upper);
        }
        // An editor inspection must not consume a pending launch, even on error.
        if words.first() == Some(&"PATTERNVIEW") {
            return self.pattern_view(&words);
        }
        if words.first() == Some(&"TRACKVIEW") {
            return self.tracking_view(&words);
        }
        // A newly issued GO belongs to its caller. Sheet reads and clock
        // controls, even rejected ones, neither launch nor consume a cue.
        match words.as_slice() {
            ["BLIND", "ON"] if self.program_muted => {
                return Err("rétablir le programmeur avant de passer en mémoire séparée".into())
            }
            ["RATESEQ" | "RATEVIEW" | "HOLDSEQ" | "HOLDVIEW", ..] => {
                return self.clock_command(&words, now)
            }
            ["PROGRAMMER", "INDIVIDUAL"] => return Ok(self.individual_status()),
            ["PROGRAMMER", "INDIVIDUAL", ..] => {
                return Err("PROGRAMMER INDIVIDUAL sans argument attendu".into())
            }
            ["SELECT", "INDIVIDUAL", ..] => return self.grid_command(&words),
            ["SHEET", sid] => return Ok(self.sheet(id(sid)?)),
            ["SHEET", ..] => return Err("commande inconnue ou arguments invalides".into()),
            ["PARTS", ..] => return self.parts_command(&words),
            _ => {}
        }
        if let ["PIXELS", args @ ..] = words.as_slice() {
            let answer = self.apply_pixels(args)?;
            self.triggered = None;
            self.launched = None;
            return Ok(answer);
        }
        if words.first() == Some(&"MAPRENAME") {
            let (record, mut batch) = self.prepare_rename(&words, None)?;
            self.install_rename(&mut batch)?;
            self.triggered = None;
            self.launched = None;
            return Ok(record);
        }
        if words.first() == Some(&"PALETTEVIEW") {
            return self.palette_view(&words);
        }
        if matches!(
            words.first(),
            Some(&("PALETTE" | "UNPALETTE" | "APPLYPALETTE"))
        ) {
            let answer = self.palette_command(&words, now)?;
            self.triggered = None;
            self.launched = None;
            return Ok(answer);
        }
        self.triggered = None;
        self.launched = None;
        match words.as_slice() {
            ["MCVIEW" | "MCSET" | "MCDROP", ..] => return self.midi_cue_command(&words),
            ["MAPVIEW" | "MAPSET" | "MAPDROP", ..] => return self.map_command(&words),
            ["INSPECT" | "CELL" | "CALIBRATE" | "CALIBRATION" | "CURVE" | "HOME" | "INHIBIT"
            | "EXEMPT", ..] => return self.rig_command(&words),
            ["PROFILESET", ..] if line.len() > 60_000 => {
                return Err("lot de modes trop long".into())
            }
            ["PATCH" | "REPATCH" | "MOVESET" | "PROFILESET" | "PATCHSET" | "PERSONALITY" | "RIG"
            | "PATCHVIEW" | "UNIVERSES", ..] => return self.patch_command(&words),
            ["TCSET", ..] => {
                let body = upper.strip_prefix("TCSET ").ok_or("lot temporel attendu")?;
                let seqs = &self.mixer.sequences;
                return self.timeline.edit_points(body, |s, n| {
                    seqs.get(&s)
                        .is_some_and(|seq| n.is_none_or(|cue| seq.cues.contains_key(&cue)))
                });
            }
            ["TC", source @ ("MTC" | "LTC"), ..] => {
                self.midi_time_off(now);
                self.art_time = None;
                let Some(ms) = self.time_inputs.command(&words, now)? else {
                    return Ok(format!("TC {source} WAIT"));
                };
                let input = if *source == "MTC" {
                    TimeInput::Mtc
                } else {
                    TimeInput::Ltc
                };
                self.timeline
                    .reference(input, ms, self.time_inputs.motion(), now);
                return Ok(format!("TC {source} position_ms={ms}"));
            }
            ["TC", "ART", stream, data] => {
                let ms = crate::art_time::decode(data, stream.parse().map_err(|_| "flux 0..255")?)?;
                self.timeline.reference(
                    TimeInput::Art,
                    ms,
                    crate::time_inputs::Motion::Forward,
                    now,
                );
                self.time_inputs.reset();
                self.midi_time = None;
                self.art_time = None;
                return Ok(format!("TC ART {stream} position_ms={ms}"));
            }
            ["TC", "LATENCY", _, "SET", ..] => {
                if self.midi_time.is_some() || self.art_time.is_some() {
                    return Err("retirer le maître de temps avant de régler la compensation".into());
                }
                let reply = self.timeline.command(&words, now)?;
                self.time_inputs.reset();
                return Ok(reply);
            }
            ["TC", ..] => {
                if let ["TC", "LEVEL", _, sid, _] = words.as_slice() {
                    if !self.mixer.sequences.contains_key(&id(sid)?) {
                        return Err("séquence absente".into());
                    }
                }
                if let ["TC", "ADD", _, addr] = words.as_slice() {
                    let (sid, n) = address(addr)?;
                    if !self
                        .mixer
                        .sequences
                        .get(&sid)
                        .is_some_and(|s| s.cues.contains_key(&n))
                    {
                        return Err("cue de timecode absente".into());
                    }
                }
                let reply = self.timeline.command(&words, now)?;
                if matches!(
                    words.get(1),
                    Some(&("PLAY" | "PAUSE" | "SEEK" | "STOP" | "SYNC"))
                ) {
                    self.time_inputs.reset();
                    self.midi_time = None;
                    self.art_time = None;
                }
                return Ok(reply);
            }
            ["MM", "GO", addr, v] => {
                let (sid, n) = address(addr)?;
                let video = v
                    .parse::<u32>()
                    .ok()
                    .filter(|n| (1..=65536).contains(n))
                    .ok_or("numéro vidéo invalide")?;
                self.go(sid, n, now)?;
                self.triggered = Some(video);
            }
            ["ACTIONSTATE"] => {
                let ids = self
                    .selection
                    .iter()
                    .take(16)
                    .map(u16::to_string)
                    .collect::<Vec<_>>()
                    .join(",");
                return Ok(format!(
                    "blind={} selection={} ids={}",
                    u8::from(self.blind),
                    self.selection.len(),
                    if ids.is_empty() { "-" } else { ids.as_str() }
                ));
            }
            ["POSITION" | "POSES" | "SCENEGET", ..] => return self.scenery_command(&words),
            ["REMOTE", ..] => return self.remote_command(&words, now),
            ["WING"] => return Ok(self.wing()),
            ["EXEC", _, "MOVE", _, _, _, _] => return self.touch_move(&words),
            ["EXEC", slot, "MOVE", value] => {
                let captured = self.move_fader(self.active_slot(slot)?, number(value)?)?;
                return Ok(format!("{} captured={captured}", words.join(" ")));
            }
            ["ASSIGN" | "UNASSIGN" | "PAGE" | "EXEC" | "RELEASE", ..] => {
                self.executor(&words, now)?
            }
            ["OSC", target, value] => {
                let packet = crate::video::osc(target, value)?;
                return Ok(format!(
                    "OSC {}",
                    packet.iter().fold(String::new(), |mut out, b| {
                        use std::fmt::Write;
                        write!(out, "{b:02x}").unwrap();
                        out
                    })
                ));
            }
            ["ROUTE" | "UNROUTE" | "FEED" | "ROUTES" | "FORWARD" | "UNFORWARD", ..]
            | ["REARM", _, _, _, _] => return self.input_command(&words, now),
            ["VIDEO", i, a, u, slot] => {
                let (i, a, u, slot) = (id(i)?, attr(a)?, id(u)?, id(slot)? as usize - 1);
                let width = self
                    .patch
                    .get(&i)
                    .and_then(|f| f.profile.width(a))
                    .ok_or("attribut absent")?;
                if self.bus.contains(&(i, a))
                    || u > 32768
                    || slot + width > 512
                    || self.patch.values().any(|f| f.universe == u)
                {
                    return Err("boucle ou adresse vidéo invalide".into());
                }
                self.validate_video_route((i, a), u)?;
                self.video.insert(
                    (i, a),
                    crate::video::Route {
                        universe: u,
                        slot,
                        width,
                        sample: None,
                    },
                );
            }
            ["REARM", i, a] => {
                self.video
                    .get_mut(&(id(i)?, attr(a)?))
                    .ok_or("route absente")?
                    .sample = None;
            }
            ["INPUT", hex] => {
                let (u, p) = crate::video::decode(hex)?;
                let mut count = 0;
                for r in self.video.values_mut() {
                    if r.universe == u && r.ingest(&p, now) {
                        count += 1
                    }
                }
                if count == 0 {
                    return Err("aucune route disponible, perte ou compteur invalide".into());
                }
                return Ok(format!("INPUT {count}"));
            }

            ["SELECT" | "GRID" | "DISTRIBUTE" | "GROUPS", ..] => return self.grid_command(&words),
            ["ALIGN", a, mode, from, to] => self.align(a, mode, from, to, "LINEAR", now)?,
            ["ALIGN", a, mode, from, to, "TRANSITION", curve] => {
                self.align(a, mode, from, to, curve, now)?
            }
            ["BLIND", state @ ("ON" | "OFF")] => {
                if self.blind != (*state == "ON") {
                    std::mem::swap(&mut self.selection, &mut self.other_selection);
                    std::mem::swap(&mut self.grid, &mut self.other_grid);
                    std::mem::swap(&mut self.programmer, &mut self.other_programmer);
                    std::mem::swap(&mut self.layers.programmer, &mut self.layers.other);
                    self.blind = !self.blind;
                }
            }
            ["ADJUST" | "RESET" | "PRESETS" | "PROGRAMMER" | "DETAILS" | "USE", ..]
            | ["PRESET", _, "REL", ..] => return self.adjust_command(&words, now),
            ["REL", a, n] => {
                if self.blind {
                    return Err("REL réservé au programmeur direct".into());
                }
                let a = attr(a)?;
                self.check_selection(a)?;
                let delta = offset(n)?;
                for &i in &self.selection {
                    if delta == 0 {
                        self.offsets.remove(&(i, a));
                    } else {
                        self.offsets.insert((i, a), delta);
                    }
                }
            }
            ["LINKVALUE", layer, a, value] => self.link_value(layer, a, value, now)?,
            ["SETLINKED", fields @ ..] => self.set_linked(fields, now)?,
            ["SETPAIR", a, n, b, m] => {
                // GDTF masters and their dependent channels share a single
                // render turn, a revision and an undo entry. The journal only
                // records absolute values, without trusting external metadata.
                let (a, n, b, m) = (attr(a)?, number(n)?, attr(b)?, number(m)?);
                if a == b {
                    return Err("deux attributs distincts attendus".into());
                }
                self.check_selection(a)?;
                self.check_selection(b)?;
                for index in 0..self.selection.len() {
                    let i = self.selection[index];
                    self.write_absolute((i, a), Value::Level(n), now);
                    self.write_absolute((i, b), Value::Level(m), now);
                }
            }
            ["SET", "MIX", r, g, b] => {
                self.set_mixed_color([number(r)?, number(g)?, number(b)?], now)?;
            }
            ["SET", "DIM", "BY", delta] => self.add_dimmer(delta, now)?,
            ["SET", a, n] | ["SET", a, n, "THRU", _] => {
                let (a, n) = (attr(a)?, number(n)?);
                self.check_selection(a)?;
                let last = if words.len() == 5 {
                    number(words[4])?
                } else {
                    n
                };
                let (ranks, d) = self.grid.ranks(&self.selection);
                for (i, j) in ranks {
                    self.write_absolute(
                        (i, a),
                        Value::Level(((n as u64 * (d - j) + last as u64 * j + d / 2) / d) as u16),
                        now,
                    );
                }
            }
            ["REFS" | "UNPRESET", ..] => return self.preset_refs(&words),
            ["REFPLAN", ..] => return self.preset_batch(&words),
            ["PRESETLOT", ..] => {
                let record = self.preset_batch(&words)?;
                // A color overwrite is also a PRESETLOT. Protect live
                // contacts on replacement, including Undo and Redo.
                self.preset_batches += 1;
                return Ok(record);
            }
            ["PRESET", p, a, n] => {
                let (p, a, n) = (id(p)?, attr(a)?, number(n)?);
                self.require_static_slot(p)?;
                if self.layers.presets.contains_key(&p)
                    || self.presets.get(&p).is_some_and(|v| v.0 != a)
                {
                    return Err("attribut du preset immuable".into());
                }
                self.presets.insert(p, (a, n));
            }
            ["CLEAR"] | ["CLEAR", "STEP" | "ACTIVE"] => {
                self.clear_program(words.get(1).copied())?;
                self.audition.clear(self.blind);
            }
            ["MASTER", n] => self.master = Some(number(n)?),

            ["RECIPE" | "ROW" | "UNROW" | "COOK" | "RECIPES" | "COOKCHECK", ..] => {
                return self.recipe_command(&words)
            }
            ["GROUP", g, op @ ("ADD" | "REMOVE")] => {
                // Keep the literal group ID in the same operand position as
                // GROUP n, including inside stored macros and reference checks.
                let members = self.groups.get(&id(g)?).ok_or("groupe absent")?;
                let before = self.selection.len();
                if *op == "ADD" {
                    let mut seen: BTreeSet<_> = self.selection.iter().copied().collect();
                    self.selection
                        .extend(members.iter().copied().filter(|&fid| seen.insert(fid)));
                } else {
                    let drop_ids: BTreeSet<_> = members.iter().copied().collect();
                    self.selection.retain(|i| !drop_ids.contains(i));
                }
                if self.selection.len() != before {
                    self.grid = grid::Grid::default();
                    self.forget_individual();
                }
            }
            ["GROUP", g] => {
                let g = id(g)?;
                self.selection = self.groups.get(&g).ok_or("groupe absent")?.clone();
                self.grid = self.grids[&g].clone();
                self.forget_individual();
            }
            ["STOREGROUP", g] => {
                if self.selection.is_empty() {
                    return Err("sélection vide".into());
                }
                let g = id(g)?;
                for c in self.mixer.sequences.values().flat_map(|s| s.cues.values()) {
                    for row in c.recipes.values() {
                        if g == row.group {
                            self.check_selection(row.attr)?;
                        }
                    }
                }
                self.groups.insert(g, self.selection.clone());
                self.grids.insert(g, self.grid.clone());
                self.refresh_inhibitors();
            }
            ["SPEED", group, rate] => {
                self.speeds
                    .set(crate::pattern::group(group)?, number(rate)?, now)?;
            }
            ["STEPS", n] => {
                let id = id(n)?;
                return Ok(self.patterns.get(&id).ok_or("motif absent")?.describe(id));
            }
            ["PATTERN", n, steps @ ..] => {
                let pattern = crate::pattern::Pattern::parse(steps)?;
                let n = id(n)?;
                if self
                    .patterns
                    .get(&n)
                    .is_some_and(|p| p.relative() != pattern.relative())
                {
                    return Err("type absolu ou relatif du motif immuable".into());
                }
                self.patterns.insert(n, pattern);
            }
            ["CYCLE", attr_name, n, phase, spread, clock]
            | ["CYCLE", attr_name, n, phase, spread, clock, "REL"] => {
                let relative = words.len() == 7;
                let clock = crate::pattern::Clock::parse(clock)?;
                let (a, n, phase, spread) =
                    (attr(attr_name)?, id(n)?, number(phase)?, number(spread)?);
                self.check_selection(a)?;
                if phase >= 360 || !self.patterns.contains_key(&n) {
                    return Err("phase invalide ou motif absent".into());
                }
                if self.patterns[&n].relative() != relative {
                    return Err("type de cycle incompatible avec le motif".into());
                }
                self.speeds.start(clock.master, now);
                let origin = if clock.master == crate::pattern::Master::Free {
                    self.audition.sync.unwrap_or(now)
                } else {
                    now
                };
                for (i, j) in self.grid.ranks(&self.selection).0 {
                    if !self.blind && matches!(a, "PAN" | "TILT") {
                        self.paired_free.remove(&(i, relative));
                    }
                    let angle = motion::Phase::new(phase, spread, j);
                    if relative {
                        self.write_relative(
                            (i, a),
                            relative::Adjustment::Pattern(n, angle, clock),
                            now,
                            origin,
                        );
                    } else {
                        self.write_absolute((i, a), Value::Pattern(n, angle, clock), now);
                        if !self.blind {
                            self.effect_start.insert((i, a), origin);
                        }
                    }
                }
            }
            ["PHASER", a, lo, hi, period, width, phase, step, mode] => {
                let a = attr(a)?;
                self.check_selection(a)?;
                let (lo, hi, width, phase, step) = (
                    number(lo)?,
                    number(hi)?,
                    number(width)?,
                    number(phase)?,
                    number(step)?,
                );
                let period = duration(period)? as u32;
                let smooth = match *mode {
                    "SMOOTH" => true,
                    "CHASE" => false,
                    _ => return Err("mode attendu SMOOTH ou CHASE".into()),
                };
                if phase >= 360 {
                    return Err("phase invalide".into());
                }
                for (i, j) in self.grid.ranks(&self.selection).0 {
                    let angle = ((u64::from(phase) + u64::from(step) * j) % 360) as u16;
                    let e = Phaser::new(lo, hi, period, angle, width, smooth)?;
                    self.write_absolute((i, a), Value::Effect(e), now);
                    if !self.blind {
                        self.effect_start
                            .insert((i, a), self.audition.sync.unwrap_or(now));
                    }
                }
            }
            ["STORE", addr, f] | ["STORE", addr, f, _] => {
                let (sid, n) = address(addr)?;
                let fade = duration(f)?;
                let delay = if words.len() == 4 {
                    duration(words[3])?
                } else {
                    0
                };
                let (values, adjustments) =
                    programmer::capture(&self.programmer, &self.layers.programmer)?;
                let mut times = Map::new();
                program_timing::capture(
                    &self.program_times[usize::from(self.blind)],
                    &mut times,
                    &values,
                    &adjustments,
                );
                let seq = self.mixer.sequences.entry(sid).or_default();
                seq.insert_cue(
                    n,
                    Cue {
                        values,
                        adjustments,
                        times,
                        fade,
                        delay,
                        ..Default::default()
                    },
                )?;
            }
            ["UPDATE", addr] | ["ONLY", addr] | ["BLOCK", addr] => {
                let (sid, n) = address(addr)?;
                let seq = self
                    .mixer
                    .sequences
                    .get_mut(&sid)
                    .ok_or("séquence absente")?;
                if !seq.cues.contains_key(&n) {
                    return Err("cue absente".into());
                }
                if words[0] == "BLOCK" {
                    let look = seq.tracked(n, &self.groups);
                    let changes = seq.tracked_changes(n, &self.groups);
                    let cue = seq.cues.get_mut(&n).unwrap();
                    cue.block(look, changes);
                } else {
                    let (values, adjustments) =
                        programmer::capture(&self.programmer, &self.layers.programmer)?;
                    if words[0] == "ONLY" && seq.isolated {
                        return Err("ONLY exige le tracking".into());
                    }
                    if words[0] == "ONLY" {
                        let next = *seq
                            .cues
                            .range((std::ops::Bound::Excluded(n), std::ops::Bound::Unbounded))
                            .next()
                            .ok_or("pas de cue suivante")?
                            .0;
                        let old = seq.tracked(next, &self.groups);
                        let old_changes = seq.tracked_changes(next, &self.groups);
                        let cue = seq.cues.get_mut(&next).unwrap();
                        for &k in adjustments.keys() {
                            cue.adjustments.entry(k).or_insert(
                                old_changes
                                    .get(&k)
                                    .copied()
                                    .unwrap_or(relative::Adjustment::Fixed(0)),
                            );
                        }
                        for &k in values.keys() {
                            cue.values
                                .entry(k)
                                .or_insert(old.get(&k).copied().unwrap_or(Value::Level(0)));
                        }
                    }
                    let cue = seq.cues.get_mut(&n).unwrap();
                    program_timing::capture(
                        &self.program_times[usize::from(self.blind)],
                        &mut cue.times,
                        &values,
                        &adjustments,
                    );
                    cue.values.extend(values);
                    cue.adjustments.extend(adjustments);
                }
            }
            ["PARTTIME" | "PARTSET" | "PARTDROP" | "TIME" | "UNTIME" | "LABEL" | "MOVECUE"
            | "COPYCUE" | "DELETECUE", ..] => return self.parts_command(&words),
            ["MIXVIEW", ..] => return self.mix_view(&words, now),
            ["PLAYMASTER", group, v] => {
                let g = id(group)?;
                if g > 16 {
                    return Err("master de lecture 1..16 attendu".into());
                }
                self.mixer.groups[usize::from(g)] = Some(number(v)?);
            }
            ["PRIORITY" | "FADER" | "MODE" | "SOFT" | "PLAYGROUP", sid, v] => {
                let seq = self
                    .mixer
                    .sequences
                    .get_mut(&id(sid)?)
                    .ok_or("séquence absente")?;
                match words[0] {
                    "PRIORITY" => {
                        seq.priority = Some(v.parse::<u8>().map_err(|_| "priorité 0..255")?)
                    }
                    "MODE" => {
                        seq.mode = priority::Mode::parse(v)?;
                        if seq.mode != priority::Mode::Ltp {
                            seq.soft = false;
                        }
                    }
                    "SOFT" => {
                        seq.soft = match *v {
                            "ON" if seq.mode == priority::Mode::Ltp => true,
                            "OFF" => false,
                            _ => return Err("SOFT attend ON en mode LTP, ou OFF".into()),
                        };
                    }
                    "PLAYGROUP" => {
                        let g = number(v)?;
                        if g > 16 {
                            return Err("master de lecture 0..16 attendu".into());
                        }
                        seq.group = g;
                    }
                    _ => {
                        seq.fader = Some(number(v)?);
                        seq.override_level = None;
                        seq.fader_claimed();
                        self.desk.reset_sequence(id(sid)?);
                        self.remote.reset_sequence(id(sid)?);
                    }
                }
            }
            ["LINK", addr, "MM", _] | ["UNLINK", addr, "MM"] => {
                let (sid, n) = address(addr)?;
                let cue = self
                    .mixer
                    .sequences
                    .get_mut(&sid)
                    .and_then(|s| s.cues.get_mut(&n))
                    .ok_or("cue absente")?;
                cue.mapper_cue = if words[0] == "LINK" {
                    Some(
                        words[3]
                            .parse::<u32>()
                            .ok()
                            .filter(|n| (1..=65536).contains(n))
                            .ok_or("cue vidéo 1..65536")?,
                    )
                } else {
                    None
                };
            }
            ["TRACKING", sid, value @ ("ON" | "OFF")] => {
                self.mixer
                    .sequences
                    .get_mut(&id(sid)?)
                    .ok_or("séquence absente")?
                    .isolated = *value == "OFF";
            }
            ["FOLLOW", addr, val] | ["CUE_TIME", addr, val, _] => {
                let (sid, n) = address(addr)?;
                let c = self
                    .mixer
                    .sequences
                    .get_mut(&sid)
                    .and_then(|s| s.cues.get_mut(&n))
                    .ok_or("cue absente")?;
                if words[0] == "FOLLOW" {
                    c.follow = if *val == "OFF" {
                        None
                    } else {
                        Some(duration(val)?)
                    };
                } else {
                    (c.fade, c.delay) = (duration(val)?, duration(words[3])?);
                }
            }
            ["NEXT" | "BACK", sid] => {
                let sid = id(sid)?;
                let n = self.adjacent(sid, words[0] == "NEXT")?;
                self.go(sid, n, now)?;
            }
            ["GO", addr] => {
                let (sid, n) = address(addr)?;
                self.go(sid, n, now)?;
            }
            ["STOP", "ALL"] => {
                self.timeline.command(&["TC", "STOP"], now)?;
                self.time_inputs.reset();
                self.art_time = None;
                self.midi_time = None;
                self.stop_all()
            }
            ["STOP"] => self.stop(1, 0, now)?,
            ["STOP", sid] => self.stop(id(sid)?, 0, now)?,
            ["STOP", sid, fade] => self.stop(id(sid)?, duration(fade)?, now)?,
            ["TRACE", i, a] => {
                let k = (id(i)?, attr(a)?);
                if self
                    .patch
                    .get(&k.0)
                    .is_none_or(|f| f.profile.width(k.1).is_none())
                {
                    return Err("attribut absent".into());
                }
                return Ok(self.output(k, now, true).1);
            }
            ["STATUS"] => return self.status_view(true),
            _ => return Err("commande inconnue ou arguments invalides".into()),
        }
        if let Some((sid, _)) = self.launched {
            self.timeline.manual(sid)
        }
        Ok(words.join(" "))
    }

    /// Full legacy console summary. Inspect typed cue keys only. Decimals
    /// elsewhere in a diagnostic can never change the reader's capability.
    pub fn status_view(&self, extended: bool) -> Result<String> {
        use std::fmt::Write;
        let programmed = self.programmer.len()
            + self
                .layers
                .programmer
                .keys()
                .filter(|k| !self.programmer.contains_key(k))
                .count();
        let mut out = format!(
            "page={} patch={} sélection={:?} programmer={programmed} master={} blind={} relative={} ",
            self.desk.page(),
            self.patch.len(),
            self.selection,
            self.master.unwrap_or(65535),
            self.blind,
            self.offsets.len()
        );
        for (index, (i, s)) in self.mixer.sequences.iter().enumerate() {
            let live = s.live.as_ref().map(|p| p.cue);
            if !extended
                && (live.is_some_and(|n| n.integer().is_none())
                    || s.cues.keys().any(|n| n.integer().is_none()))
            {
                return Err("STATUS cue décimale, relire avec CUES3".into());
            }
            if index > 0 {
                out.push(' ');
            }
            write!(
                out,
                "S{i} cues={:?} live={live:?} priority={} fader={} mode={}",
                s.cues.keys(),
                s.priority.unwrap_or(100),
                s.level(),
                s.mode.label()
            )
            .unwrap();
        }
        Ok(out)
    }

    pub fn frames(&self, now: u64) -> Map<u16, [u8; 512]> {
        frame_walk::with_walk(self, now, |walk| self.render(now, walk))
    }
    // The physical byte(s) of a single channel. Both full frames and the
    // bounded readout use the same mixer, virtual dimmer and quantization.
    fn channel_bytes(
        &self,
        id: u16,
        channel: crate::profiles::Channel,
        now: u64,
        virtual_dim: Option<u16>,
        vote: Option<frame_walk::Sample>,
    ) -> (u8, Option<(usize, u8)>) {
        let key = (id, channel.name);
        let mut v = match vote {
            None => self.output(key, now, false).0,
            Some(frame_walk::Sample::Mixed(base)) => {
                self.output_voted(key, now, false, Some(base)).0
            }
            Some(frame_walk::Sample::Direct(level)) => self.finish_output(key, now, level),
        };
        if let Some(gain) = virtual_dim.filter(|_| crate::profiles::additive(channel.name)) {
            v = mixer::scale(v, gain);
        }
        if let Some(fine) = channel.fine {
            let [hi, lo] = v.to_be_bytes();
            (hi, Some((fine, lo)))
        } else {
            (dmx_byte(v), None)
        }
    }
    fn render<'a>(
        &'a self,
        now: u64,
        mut walk: Option<frame_walk::Walk<'a, '_>>,
    ) -> Map<u16, [u8; 512]> {
        let mut out = Map::new();
        // Playback cursors require ascending fixture IDs. Reuse the same
        // output only for adjacent IDs on one universe. A later visit to
        // that universe keeps the slots written during previous runs.
        let mut fixtures = self.patch.iter();
        let mut next = fixtures.next();
        while let Some((_, first)) = next {
            let universe = first.universe;
            let buf = out.entry(universe).or_insert_with(|| [0; 512]);
            while let Some((&i, f)) = next {
                self.render_fixture(i, f, now, &mut walk, buf);
                next = fixtures.next();
                if next.is_some_and(|(_, f)| f.universe != universe) {
                    break;
                }
            }
        }
        out
    }

    fn render_fixture<'a>(
        &'a self,
        i: u16,
        f: &'a Fixture,
        now: u64,
        walk: &mut Option<frame_walk::Walk<'a, '_>>,
        buf: &mut [u8; 512],
    ) {
        let virtual_dim = f
            .profile
            .virtual_dim()
            .then(|| self.output((i, "DIM"), now, false).0);
        if let Some(active) = walk {
            active.order(i, &f.profile);
        }
        for (idx, &declared) in f.profile.channels().iter().enumerate() {
            let (channel, vote) = match walk {
                Some(active) => {
                    let (channel, candidate) = active.sample(self, i, idx, now);
                    (channel, Some(candidate))
                }
                None => (declared, None),
            };
            let (hi, fine) = self.channel_bytes(i, channel, now, virtual_dim, vote);
            buf[f.start + channel.coarse] = hi;
            if let Some((offset, lo)) = fine {
                buf[f.start + offset] = lo;
            }
        }
    }
}

#[cfg(test)]
mod render_runs {
    use super::*;
    use std::{hint::black_box, time::Instant};

    // Reference before grouping, with the same mixer, same walk and same
    // output conversion. Unlike render(now, None), only buffer access differs.
    fn per_fixture(e: &Engine, now: u64) -> Map<u16, [u8; 512]> {
        frame_walk::with_walk(e, now, |mut walk| {
            let mut out = Map::new();
            for (&i, f) in &e.patch {
                let buf = out.entry(f.universe).or_insert([0; 512]);
                e.render_fixture(i, f, now, &mut walk, buf);
            }
            out
        })
    }

    fn apply(e: &mut Engine, text: &str) {
        for cmd in text.split(';') {
            e.apply(cmd, 0).unwrap_or_else(|err| panic!("{cmd}: {err}"));
        }
    }

    fn check(e: &Engine, t: u64) {
        let actual = e.frames(t);
        assert_eq!(actual, per_fixture(e, t), "buffer order at {t}");
        assert_eq!(actual, e.render(t, None), "playback order at {t}");
    }

    #[test]
    fn mixed_profiles_revisit_a_universe_without_losing_slots() {
        let mut e = Engine::default();
        check(&e, 0);
        apply(
            &mut e,
            "PATCHSET 65535:1:510:DIM16 44:3:100:DIM 39:1:200:B=4+3,R=2+6,G=1+5 \
            23:32768:510:PIXEL 16:32768:1:DIM=2+1 9:1:1:RGB 1:1:512:DIM;\
            SELECT 1 9 23 39 44;SET DIM 65535;SELECT 9 23 39;SET R 4660;\
            SELECT 16;SET DIM 4660;SELECT 65535;SET DIM 43981",
        );
        check(&e, 0);
        let frames = e.frames(0);
        assert_eq!(frames.len(), 3);
        assert_eq!(&frames[&1][509..], &[0xab, 0xcd, 0xff]);
        assert_eq!(&frames[&32768][..2], &[0x34, 0x12]);
        assert_eq!(frames[&3][99], 255);
        apply(
            &mut e,
            "STORE 1 0;CLEAR;GO 1;SELECT 9 23 39;SET R 60000;SET DIM 27000;\
            STORE 2:1 400 50;CLEAR;GO 2:1;MODE 2 LTP;SOFT 2 ON;FADER 2 36000",
        );
        for t in [0, 49, 50, 51, 220, 450, 451, 1001] {
            check(&e, t);
        }
        e.apply("REPATCH 44 1 30", 1100).unwrap();
        assert!(!e.frames(1100).contains_key(&3));
        check(&e, 1100);
    }

    // Same eight universes and three active sequences as the endurance
    // scenario. A run of one fixture forces a new lookup for every ID.
    fn rig(run: usize, reverse: bool) -> Engine {
        let mut e = Engine::default();
        for id in 0..1024 {
            let i = if reverse { 1023 - id } else { id };
            let u = (i / run) % 8 + 1;
            let slot = (i / (8 * run) * run + i % run) * 4 + 1;
            apply(&mut e, &format!("PATCH {} {u} {slot} RGB", id + 1));
        }
        apply(
            &mut e,
            "SELECT 1 THRU 1024;SET DIM 0 THRU 65535;SET R 0 THRU 65535;\
            SET G 0 THRU 65535;SET B 0 THRU 65535;STORE 1 1000;\
            PHASER DIM 0 65535 1600 45 0 15 SMOOTH;SET R 65535 THRU 0;STORE 2:1 250;\
            PHASER B 0 65535 800 25 0 30 CHASE;STORE 3:1 500;CLEAR;ASSIGN 1:1 2:1;\
            GO 1;GO 2:1;GO 3:1;EXEC 1 MOVE 65535",
        );
        e
    }

    #[test]
    fn dense_reverse_hybrid_and_alternating_preserve_all_bytes() {
        for (run, reverse) in [(128, false), (128, true), (8, true), (1, false)] {
            let e = rig(run, reverse);
            assert_eq!(e.frames(0).len(), 8);
            for t in [0, 25, 249, 250, 499, 500, 799, 1001, 15435] {
                check(&e, t);
            }
        }
    }

    #[test]
    #[ignore = "isolated cost comparison in an optimized build"]
    fn measure_buffer_access() {
        const FRAMES: usize = 512;
        for (run, reverse) in [(128, false), (128, true), (8, true), (1, false)] {
            let e = rig(run, reverse);
            // Both paths see the same playback time, alternating AB / BA.
            // Compare every map outside the timing interval.
            let mut samples = [[0_u128; FRAMES]; 2];
            for n in 0..FRAMES + 16 {
                let t = black_box(25 * n as u64);
                let mut maps = [Map::new(), Map::new()];
                for j in [n % 2, 1 - n % 2] {
                    let before = Instant::now();
                    let result = if j == 0 {
                        per_fixture(black_box(&e), t)
                    } else {
                        black_box(&e).frames(t)
                    };
                    let ns = before.elapsed().as_nanos();
                    maps[j] = black_box(result);
                    if n >= 16 {
                        samples[j][n - 16] = ns;
                    }
                }
                assert_eq!(maps[0], maps[1], "slot mismatch at {t}");
            }
            let wins = samples[0]
                .iter()
                .zip(&samples[1])
                .filter(|(a, b)| b < a)
                .count();
            for (label, times) in ["fixture", "run"].into_iter().zip(&mut samples) {
                times.sort_unstable();
                let median = times[FRAMES / 2 - 1].midpoint(times[FRAMES / 2]);
                let p99 = times[(FRAMES * 99).div_ceil(100) - 1];
                println!("run={run} reverse={reverse} path={label} n={FRAMES} median_ns={median} p99_ns={p99} grouped_wins={wins}");
            }
        }
    }
}
