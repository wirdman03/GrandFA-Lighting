//! Operator-controlled line input. Driver discovery and opening belong to
//! the editor. The only work in rendering is a bounded drain and LTC decode.
use super::{Editor, Live, Reply, Request};
use lanterne::{
    engine::Engine,
    ltc_audio::{self, Device, Stream, CAPACITY},
    time_inputs::{Motion, TimeInputs},
};
use std::{
    fmt::Write,
    sync::mpsc,
    time::{Duration, Instant},
};

const READY_MS: u64 = 100;
const LOSS_MS: u64 = 250;
type Result<T> = std::result::Result<T, String>;

#[derive(Default)]
pub(super) struct Catalogue {
    devices: Vec<Device>,
    inventory: u64,
    serial: u64,
    current: Option<u64>,
    master: bool,
}
impl Catalogue {
    pub(super) fn master(&self) -> bool {
        self.master
    }
    fn next(&mut self) -> Result<u64> {
        self.serial = self
            .serial
            .checked_add(1)
            .ok_or("générations LTC épuisées")?;
        Ok(self.serial)
    }
    fn invalidate(&mut self) {
        self.devices.clear();
        self.inventory = 0;
    }
}

pub enum Instruction {
    Start(Box<Monitor>),
    Status,
    Arm(u64, u64),
    Off(Option<u64>, mpsc::SyncSender<Box<Monitor>>),
}

#[derive(Clone, Copy)]
struct Reading {
    position: u64,
    period: u64,
    direction: Motion,
    at: u64,
}

struct Selection {
    device: Device,
    channels: u8,
    channel: u8,
    fps: &'static str,
}

pub struct Monitor {
    generation: u64,
    selected: Selection,
    stream: Stream,
    decoder: TimeInputs,
    last: Option<Reading>,
    good: u64,
    invalid: u64,
    consecutive: u8,
    armed: bool,
    fault: bool,
    last_drive: Option<u64>,
}

fn hex(raw: &str) -> String {
    let mut out = String::with_capacity(2 * raw.len());
    for byte in raw.bytes() {
        write!(out, "{byte:02X}").unwrap();
    }
    out
}

fn decimal<T: std::str::FromStr>(raw: &str) -> Result<T> {
    if raw.is_empty() || raw.len() > 20 || !raw.bytes().all(|c| c.is_ascii_digit()) {
        return Err("nombre décimal attendu".into());
    }
    raw.parse().map_err(|_| "nombre hors limites".into())
}

fn cadence(raw: &str) -> Result<&'static str> {
    ["23.976", "24", "25", "29.97", "30"]
        .into_iter()
        .find(|f| *f == raw)
        .ok_or_else(|| "cadence LTC invalide".into())
}

impl Monitor {
    fn new(generation: u64, selected: Selection, stream: Stream) -> Self {
        Self {
            generation,
            selected,
            stream,
            decoder: TimeInputs::default(),
            last: None,
            good: 0,
            invalid: 0,
            consecutive: 0,
            armed: false,
            fault: false,
            last_drive: None,
        }
    }
    fn ready(&self, now: u64) -> bool {
        !self.fault
            && self.consecutive >= 2
            && self
                .last
                .is_some_and(|r| now.saturating_sub(r.at) < READY_MS)
    }
    fn status(&self, now: u64, revision: u64) -> String {
        let state = if self.fault {
            "FAULT"
        } else if self.armed {
            "ARMED"
        } else {
            "MONITOR"
        };
        let s = &self.selected;
        let stats = self.stream.stats();
        let (pos, dir, age) = self
            .last
            .map(|r| {
                (
                    r.position.to_string(),
                    if r.direction == Motion::Reverse {
                        "REV"
                    } else {
                        "FWD"
                    },
                    now.saturating_sub(r.at).to_string(),
                )
            })
            .unwrap_or_else(|| ("-".into(), "-", "-".into()));
        format!("state={state} generation={} revision={revision} fps={} channels={} channel={} key={} name={} peak={} blocks={} samples={} dropped={} errors={} readings={} invalid={} position={pos} direction={dir} age={age} ready={}",
            self.generation,s.fps,s.channels,s.channel,hex(&s.device.id),hex(&s.device.name),
            stats.peak,stats.blocks,stats.samples,stats.dropped,stats.errors,self.good,self.invalid,u8::from(self.ready(now)))
    }
    fn retire(&mut self, engine: &mut Engine, now: u64) {
        if self.armed {
            engine.audio_time_off(now);
        }
        self.stream.cancel();
        self.fault = true;
        self.armed = false;
        self.consecutive = 0;
        self.decoder.reset();
    }
    fn position(&mut self, r: Reading) {
        // Require fresh neighbouring labels before handing over to a source,
        // including after a seek. Repeated frozen labels never renew motion.
        if r.position >= r.period || r.period > lanterne::time_inputs::LONGEST_LTC_DAY_MS {
            self.invalid = self.invalid.saturating_add(1);
            self.consecutive = 0;
            self.last = None;
            return;
        }
        let neighbour = self.last.is_some_and(|prev| {
            if prev.period != r.period {
                return false;
            }
            let day = r.period;
            let delta = if r.direction == Motion::Reverse {
                (prev.position + day - r.position) % day
            } else {
                (r.position + day - prev.position) % day
            };
            r.direction == prev.direction
                && (32..=43).contains(&delta)
                && r.at.saturating_sub(prev.at) < READY_MS
        });
        self.consecutive = if neighbour {
            self.consecutive.saturating_add(1)
        } else {
            1
        };
        self.last = Some(r);
        self.good = self.good.saturating_add(1);
    }
    fn drain(&mut self, engine: &mut Engine, start: Instant, now: Instant) {
        if self.fault {
            return;
        }
        let ms = now.saturating_duration_since(start).as_millis() as u64;
        if self.armed
            && self
                .last_drive
                .is_some_and(|at| ms.saturating_sub(at) >= LOSS_MS)
        {
            self.retire(engine, ms);
            return;
        }
        let before = self.good;
        for _ in 0..CAPACITY {
            let block = match self.stream.try_recv() {
                Ok(Some(block)) => block,
                Ok(None) => break,
                Err(_) => {
                    self.retire(engine, ms);
                    return;
                }
            };
            if now.saturating_duration_since(block.at) >= Duration::from_millis(READY_MS) {
                self.retire(engine, ms);
                return;
            }
            let at = block
                .at
                .min(now)
                .saturating_duration_since(start)
                .as_millis() as u64;
            match self
                .decoder
                .ltc(self.selected.fps, "48000", block.as_bytes(), at)
            {
                Ok(Some(position)) => self.position(Reading {
                    position,
                    period: self.decoder.ltc_period_ms(),
                    direction: self.decoder.motion(),
                    at,
                }),
                Ok(None) => (),
                Err(_) => {
                    self.invalid = self.invalid.saturating_add(1);
                    self.consecutive = 0;
                }
            }
        }
        // Coalesce multiple decoded labels from the same rendering period.
        // Opening or arming never sends a stored position to the show.
        if self.armed && self.good != before && self.ready(ms) {
            let r = self.last.unwrap();
            if self.stream.check().is_err()
                || !engine.audio_reference(r.position, r.direction, r.at)
            {
                self.retire(engine, ms);
            } else {
                self.last_drive = Some(r.at);
            }
        }
    }
}

impl Live {
    pub fn poll_line(&mut self, start: Instant, now: Instant) {
        if let Some(m) = self.audio.as_mut() {
            m.drain(&mut self.engine, start, now);
        }
    }
    pub(super) fn audio_command(&mut self, action: Instruction, now: u64) -> Reply {
        match action {
            Instruction::Start(m) => {
                if self.audio.is_some() {
                    return Err("fermer l’entrée LTC active".into());
                }
                self.audio = Some(m);
            }
            Instruction::Status => (),
            Instruction::Arm(g, revision) => {
                if revision != self.revision {
                    return Err("révision périmée".into());
                }
                let m = self.audio.as_mut().ok_or("aucune entrée LTC")?;
                if m.generation != g || m.armed || !m.ready(now) || m.stream.check().is_err() {
                    return Err("entrée LTC périmée, déjà armée ou non synchronisée".into());
                }
                if !self
                    .engine
                    .apply("TC STATUS", now)?
                    .starts_with("TC STATUS mode=STOPPED ")
                {
                    return Err("arrêter le timecode avant de choisir un maître LTC".into());
                }
                m.armed = true;
                m.last_drive = Some(now);
            }
            Instruction::Off(g, retire) => {
                if g.is_some() && g != self.audio.as_ref().map(|m| m.generation) {
                    return Err("entrée LTC périmée".into());
                }
                if let Some(mut m) = self.audio.take() {
                    m.retire(&mut self.engine, now);
                    let _ = retire.try_send(m);
                }
            }
        }
        Ok(match &self.audio {
            Some(m)=>m.status(now,self.revision),
            None=>format!("state=CLOSED generation=0 revision={} fps=- channels=0 channel=0 key=- name=- peak=0 blocks=0 samples=0 dropped=0 errors=0 readings=0 invalid=0 position=- direction=- age=- ready=0",self.revision)
        })
    }
}

impl Catalogue {
    fn page(&mut self, start: usize, g: u64) -> Reply {
        if g == 0 {
            if start != 0 || self.current.is_some() {
                return Err("nouvel inventaire à la première page, entrée fermée".into());
            }
            self.invalidate();
            self.devices = ltc_audio::list().map_err(|e| format!("inventaire impossible ({e})"))?;
            self.inventory = self.next()?;
        }
        if g != 0 && g != self.inventory {
            return Err("inventaire LTC périmé".into());
        }
        if start > self.devices.len() {
            return Err("page LTC absente".into());
        }
        let mut result = format!(
            "generation={} start={start} total={}",
            self.inventory,
            self.devices.len()
        );
        for (index, device) in self.devices.iter().enumerate().skip(start).take(16) {
            write!(
                result,
                " {}@{}@{}",
                index + 1,
                hex(&device.id),
                hex(&device.name)
            )
            .unwrap();
        }
        Ok(result)
    }
    fn selection(&self, fields: &[&str]) -> Result<Selection> {
        let [g, index, key, channels, channel, fps] = fields else {
            return Err("inventaire, entrée, clé, canaux, canal et cadence attendus".into());
        };
        if self.inventory == 0 || decimal::<u64>(g)? != self.inventory || self.current.is_some() {
            return Err("entrée déjà ouverte ou inventaire périmé".into());
        }
        let index = decimal::<usize>(index)?
            .checked_sub(1)
            .ok_or("entrée absente")?;
        let device = self.devices.get(index).ok_or("entrée absente")?;
        if hex(&device.id) != *key {
            return Err("identité de l’entrée modifiée".into());
        }
        let channels = decimal::<u8>(channels)?;
        let channel = decimal::<u8>(channel)?;
        if !(1..=2).contains(&channels) || !(1..=channels).contains(&channel) {
            return Err("canal mono ou stéréo invalide".into());
        }
        Ok(Selection {
            device: device.clone(),
            channels,
            channel,
            fps: cadence(fps)?,
        })
    }
}

impl Editor {
    fn close_line(&mut self, g: Option<u64>, wait: bool) -> Reply {
        if g.is_some() && self.audio.current != g {
            return Err("entrée LTC périmée".into());
        }
        let (give, take) = mpsc::sync_channel(1);
        let answer = self.ask(Request::Audio(Instruction::Off(g, give)))?;
        self.audio.current = None;
        self.audio.master = false;
        self.audio.invalidate();
        if let Ok(m) = take.try_recv() {
            // Only the editor may wait for native device teardown. A fault
            // on a retired stream must never delay a general stop command.
            if wait {
                m.stream
                    .close()
                    .map_err(|_| "entrée désarmée, fermeture du pilote à vérifier")?;
            }
        }
        Ok(answer)
    }
    pub(super) fn audio_off(&mut self) {
        if self.audio.current.is_some() {
            let _ = self.close_line(None, false);
        }
        self.audio.invalidate();
    }
    fn audio_operation(&mut self, op: &str, fields: &[&str]) -> Reply {
        match (op, fields) {
            ("STATUS", []) => self.ask(Request::Audio(Instruction::Status)),
            ("LIST", [start, g]) => self.audio.page(decimal(start)?, decimal(g)?),
            ("MONITOR", _) => {
                let selection = self.audio.selection(fields)?;
                let g = self.audio.next()?;
                let stream =
                    Stream::open(&selection.device.id, selection.channels, selection.channel)
                        .map_err(|e| format!("ouverture impossible ({e})"))?;
                let monitor = Box::new(Monitor::new(g, selection, stream));
                let answer = self.ask(Request::Audio(Instruction::Start(monitor)))?;
                self.audio.current = Some(g);
                self.audio.master = false;
                self.audio.invalidate();
                Ok(answer)
            }
            ("ARM", [raw, revision]) => {
                let g = decimal(raw)?;
                if self.audio.current != Some(g)
                    || self.audio.master
                    || self.midi.has_master()
                    || self.sockets.master().is_some()
                {
                    return Err("choisir une entrée écoutée et libérer les autres maîtres".into());
                }
                let status = self.ask(Request::Audio(Instruction::Arm(g, decimal(revision)?)))?;
                self.audio.master = true;
                Ok(status)
            }
            ("OFF", ["ALL"]) => self.close_line(None, true),
            ("OFF", [g]) => self.close_line(Some(decimal(g)?), true),
            _ => Err("opération LTC inconnue ou incomplète".into()),
        }
    }
    pub(super) fn line_time(&mut self, line: &str) -> Reply {
        let err = "LTC #0 requête LTC incorrecte";
        if line.len() > 1024 || line.contains(['\r', '\n']) {
            return Err(err.into());
        }
        let parts = line.split_ascii_whitespace().collect::<Vec<_>>();
        let ["LTC", op, tag, fields @ ..] = parts.as_slice() else {
            return Err(err.into());
        };
        let tag = decimal::<u64>(tag).map_err(|_| err)?;
        self.audio_operation(op, fields)
            .map(|result| format!("LTC {op} #{tag} {result}"))
            .map_err(|e| format!("LTC #{tag} {e}"))
    }
}

#[cfg(test)]
mod tests;
