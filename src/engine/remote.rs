//! Isolated, typed MIDI and OSC control messages. Only the binding table
//! belongs in the show. No transport, arbitrary command text or script engine.
use super::*;
use crate::midi_native::remote_fence;
use std::fmt::Write;

const MAX_BINDINGS: u16 = 64;
const MAX_HELD: usize = 128;
const MAX_PATH: usize = 96;
const MAX_PACKET: usize = MAX_PATH + 12;
const PULSE_MS: u64 = 5000;

fn decimal(text: &str, lo: u16, hi: u16) -> Result<u16> {
    if text.len() <= 5 && text.bytes().all(|b| b.is_ascii_digit()) {
        if let Ok(n) = text.parse::<u16>() {
            if (lo..=hi).contains(&n) {
                return Ok(n);
            }
        }
    }
    Err(format!("entier attendu de {lo} à {hi}"))
}

fn positive(text: &str) -> Result<u16> {
    decimal(text, 1, u16::MAX)
}

fn binding_id(text: &str) -> Result<u16> {
    decimal(text, 1, MAX_BINDINGS)
}

fn unhex(data: &str, limit: usize) -> Result<Vec<u8>> {
    if data.is_empty()
        || data.len() > 2 * limit
        || data.len() % 2 != 0
        || !data.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err("message hexadécimal invalide ou trop long".into());
    }
    (0..data.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&data[i..i + 2], 16).map_err(|_| "octet invalide".into()))
        .collect()
}

fn hex(data: &[u8]) -> String {
    let mut result = String::with_capacity(2 * data.len());
    for b in data {
        write!(result, "{b:02X}").unwrap();
    }
    result
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Tag {
    Integer,
    Float,
    Bool,
}

#[derive(Clone, PartialEq, Eq, PartialOrd, Ord)]
enum Port {
    Note(u8, u8),
    Cc(u8, u8),
    Osc(Vec<u8>, Tag),
}

#[derive(Clone, PartialEq, Eq, PartialOrd, Ord)]
struct Input {
    source: u16,
    port: Port,
}

impl Input {
    fn midi_bit(&self) -> Option<(usize, u128)> {
        match self.port {
            Port::Note(channel, key) => Some((usize::from(channel - 1), 1 << key)),
            Port::Cc(channel, key) => Some((usize::from(channel - 1) + 16, 1 << key)),
            Port::Osc(..) => None,
        }
    }

    fn same_address(&self, other: &Self) -> bool {
        self.source == other.source && self.port.same_address(&other.port)
    }
}

fn check_path(path: &[u8]) -> Result<()> {
    if path.len() > MAX_PATH
        || !path.starts_with(b"/")
        || path[1..].split(|&b| b == b'/').any(|name| {
            name.is_empty()
                || name
                    .iter()
                    .any(|b| !b.is_ascii_graphic() || b"#*,?[]{}".contains(b))
        })
    {
        return Err("chemin OSC littéral de 2 à 96 octets attendu".into());
    }
    Ok(())
}

fn midi(data: &[u8]) -> Result<(Port, u16)> {
    let &[status, key, value] = data else {
        return Err("message MIDI de trois octets attendu".into());
    };
    if key > 127 || value > 127 {
        return Err("données MIDI sur sept bits attendues".into());
    }
    let channel = (status & 15) + 1;
    match status >> 4 {
        8 => Ok((Port::Note(channel, key), 0)),
        9 => Ok((Port::Note(channel, key), u16::from(value))),
        11 if key <= 119 => {
            let level = (u32::from(value) * 65535 + 63) / 127;
            Ok((Port::Cc(channel, key), level as u16))
        }
        _ => Err("Note On, Note Off ou CC 0..119 attendu".into()),
    }
}

/// Syntax check for transports. Does not consult bindings or execute actions.
pub fn valid_remote_osc(bytes: &[u8]) -> bool {
    bytes.len() <= MAX_PACKET && osc(bytes).is_ok()
}

fn osc(data: &[u8]) -> Result<(Port, u16)> {
    let end = data
        .iter()
        .position(|&b| b == 0)
        .ok_or("chemin OSC sans fin")?;
    let path = &data[..end];
    check_path(path)?;
    let padded = (end + 4) & !3;
    if data.len() < padded || data[end..padded].iter().any(|&b| b != 0) {
        return Err("alignement du chemin OSC incorrect".into());
    }
    let (tag, level) = match &data[padded..] {
        [b',', b'i', 0, 0, a, b, c, d] => {
            let n = i32::from_be_bytes([*a, *b, *c, *d]);
            (
                Tag::Integer,
                u16::try_from(n).map_err(|_| "entier OSC hors plage")?,
            )
        }
        [b',', b'f', 0, 0, a, b, c, d] => {
            let n = f32::from_be_bytes([*a, *b, *c, *d]);
            if !(0.0..=1.0).contains(&n) {
                return Err("flottant OSC attendu entre 0 et 1".into());
            }
            (Tag::Float, (f64::from(n) * 65535.0).round() as u16)
        }
        [b',', b'T', 0, 0] => (Tag::Bool, 65535),
        [b',', b'F', 0, 0] => (Tag::Bool, 0),
        _ => return Err("un argument OSC i, f, T ou F attendu".into()),
    };
    Ok((Port::Osc(path.to_vec(), tag), level))
}

impl Port {
    fn parse(kind: &str, a: &str, b: &str) -> Result<Self> {
        match kind {
            "NOTE" | "CC" => {
                let channel = decimal(a, 1, 16)? as u8;
                if kind == "NOTE" {
                    Ok(Self::Note(channel, decimal(b, 0, 127)? as u8))
                } else {
                    Ok(Self::Cc(channel, decimal(b, 0, 119)? as u8))
                }
            }
            "OSC" => {
                let path = unhex(a, MAX_PATH)?;
                check_path(&path)?;
                let tag = match b {
                    "I" => Tag::Integer,
                    "F" => Tag::Float,
                    "B" => Tag::Bool,
                    _ => return Err("type OSC attendu I, F ou B".into()),
                };
                Ok(Self::Osc(path, tag))
            }
            _ => Err("entrée NOTE, CC ou OSC attendue".into()),
        }
    }

    fn same_address(&self, other: &Self) -> bool {
        match (self, other) {
            (Self::Osc(a, _), Self::Osc(b, _)) => a == b,
            _ => self == other,
        }
    }

    fn continuous(&self) -> bool {
        matches!(self, Self::Cc(..) | Self::Osc(_, Tag::Float | Tag::Integer))
    }

    fn high(&self, level: u16) -> bool {
        match self {
            Self::Osc(_, Tag::Float) | Self::Cc(..) => level >= 32768,
            _ => level != 0,
        }
    }

    fn feedback(&self, level: u16, fader: bool) -> String {
        let high = level > 0;
        match self {
            Self::Note(channel, key) => {
                let status = if high { 0x90 } else { 0x80 };
                let bytes = [status | (channel - 1), *key, if high { 127 } else { 0 }];
                format!("MIDI {}", hex(&bytes))
            }
            Self::Cc(channel, key) => {
                let value = ((u32::from(level) * 127 + 32767) / 65535) as u8;
                format!("MIDI {}", hex(&[0xb0 | (channel - 1), *key, value]))
            }
            Self::Osc(path, tag) => {
                let mut data = path.clone();
                data.resize((path.len() + 4) & !3, 0);
                match tag {
                    Tag::Integer => {
                        let n = if fader {
                            i32::from(level)
                        } else {
                            i32::from(high)
                        };
                        data.extend([b',', b'i', 0, 0]);
                        data.extend(n.to_be_bytes());
                    }
                    Tag::Float => {
                        data.extend([b',', b'f', 0, 0]);
                        data.extend((f32::from(level) / 65535.0).to_be_bytes());
                    }
                    Tag::Bool => data.extend([b',', if high { b'T' } else { b'F' }, 0, 0]),
                }
                format!("OSC {}", hex(&data))
            }
        }
    }
}

#[derive(Clone, Copy, PartialEq)]
enum Button {
    Go,
    Stop,
    Move,
    Pulse(bool),
}

#[derive(Clone, Copy, PartialEq)]
enum Action {
    Go(u16, CueNumber),
    Stop(u16),
    Step(u16, bool),
    Exec(u16, Button),
}

impl Action {
    fn parse(words: &[&str]) -> Result<Self> {
        match words {
            ["GO", target] => {
                let (s, c) = target.split_once(':').unwrap_or(("1", target));
                Ok(Self::Go(positive(s)?, CueNumber::parse_with(c, positive)?))
            }
            ["STOP", sid] => Ok(Self::Stop(positive(sid)?)),
            ["NEXT" | "BACK", sid] => Ok(Self::Step(positive(sid)?, words[0] == "NEXT")),
            ["EXEC", slot, op @ ..] => {
                let button = match op {
                    ["GO"] => Button::Go,
                    ["STOP"] => Button::Stop,
                    ["MOVE"] => Button::Move,
                    ["DOWN", "FLASH"] => Button::Pulse(false),
                    ["DOWN", "SOLO"] => Button::Pulse(true),
                    _ => return Err("action d'exécuteur distante invalide".into()),
                };
                Ok(Self::Exec(decimal(slot, 1, 8)?, button))
            }
            _ => Err("action distante attendue GO, STOP, NEXT, BACK ou EXEC".into()),
        }
    }

    fn fader(self) -> bool {
        matches!(self, Self::Exec(_, Button::Move))
    }
}

struct Binding {
    after: u64,
    input: Input,
    action: Action,
    descriptor: String,
}

struct HeldPulse {
    page: u16,
    pulse: executor::Pulse,
}

struct Pickup {
    position: (u16, u16),
    sid: u16,
    sample: u16,
    target: u16,
}

#[derive(Default)]
pub(super) struct Remote {
    bindings: Map<u16, Binding>,
    // Latch physical keys independently of the current bindings. Undo can
    // temporarily remove an assignment while its key is still down.
    held: BTreeSet<Input>,
    // A native press may be drained after UNBIND, followed by its duplicate
    // after UNDO. Don't consume the 128 active slots with unmapped traffic.
    unbound: Map<u16, Box<[u128; 32]>>,
    pulses: Map<u16, HeldPulse>,
    samples: Map<u16, Pickup>,
}

fn live(pulse: &executor::Pulse, now: u64) -> bool {
    now.checked_sub(pulse.start)
        .is_some_and(|elapsed| elapsed < pulse.length)
}

impl Remote {
    pub(super) fn uses_cue(&self, sid: u16, n: CueNumber) -> bool {
        self.bindings
            .values()
            .any(|b| b.action == Action::Go(sid, n))
    }
    pub(super) fn rename_cue(&mut self, sid: u16, n: CueNumber, target: CueNumber) {
        self.remap_cues(sid, |old| if old == n { target } else { old });
    }
    pub(super) fn remap_cues(&mut self, sid: u16, target: impl Fn(CueNumber) -> CueNumber) {
        for b in self.bindings.values_mut() {
            let Action::Go(seq, n) = b.action else {
                continue;
            };
            if seq != sid {
                continue;
            }
            let next = target(n);
            if next != n {
                b.action = Action::Go(sid, next);
                b.after = remote_fence();
                let (src, _) = b.descriptor.rsplit_once('@').unwrap();
                b.descriptor = format!("{src}@GO:{sid}:{next}");
            }
        }
    }
    pub(super) fn carry(&mut self, old: &Self) {
        self.release();
        // A reconstructed cue can differ even under the same numbers.
        // release() fenced the new table at publication, not at preparation.
        self.held.clone_from(&old.held);
        self.unbound.clone_from(&old.unbound);
    }

    pub(super) fn pulses(&self) -> impl Iterator<Item = &executor::Pulse> {
        self.pulses.values().map(|p| &p.pulse)
    }

    pub(super) fn page_pulses(&self, page: u16) -> impl Iterator<Item = &executor::Pulse> {
        self.pulses
            .values()
            .filter(move |p| p.page == page)
            .map(|p| &p.pulse)
    }

    pub(super) fn pulse_count(&self, now: u64) -> usize {
        self.pulses().filter(|p| live(p, now)).count()
    }

    pub(super) fn release(&mut self) {
        self.fence(|_| true);
        self.held.clear();
        self.unbound.clear();
        self.pulses.clear();
        self.samples.clear();
    }

    fn fence(&mut self, affected: impl Fn(&Binding) -> bool) {
        let mut after = None;
        for b in self.bindings.values_mut() {
            if !matches!(b.input.port, Port::Osc(..)) && affected(b) {
                b.after = *after.get_or_insert_with(remote_fence);
            }
        }
    }

    pub(super) fn reset_pickup(&mut self) {
        self.fence(|b| matches!(b.action, Action::Exec(..)));
        self.samples.clear();
    }

    pub(super) fn reset_sequence(&mut self, sid: u16) {
        self.samples.retain(|_, pickup| pickup.sid != sid);
    }

    pub(super) fn release_position(&mut self, pos: (u16, u16)) {
        self.fence(|b| matches!(b.action, Action::Exec(slot, _) if slot == pos.1));
        self.pulses.retain(|_, p| (p.page, p.pulse.slot) != pos);
        self.samples.retain(|_, pickup| pickup.position != pos);
    }

    fn release_matching(&mut self, matches: impl Fn(&Input) -> bool) {
        self.held.retain(|key| !matches(key));
        for (&num, binding) in &self.bindings {
            if matches(&binding.input) {
                self.pulses.remove(&num);
                self.samples.remove(&num);
            }
        }
    }

    // A change of OSC argument type on the same physical control must
    // not generate a new press. Validate the declared type before updating it.
    fn pressed(&self, input: &Input) -> bool {
        self.held.iter().any(|key| key.same_address(input))
            || input.midi_bit().is_some_and(|(i, mask)| {
                self.unbound
                    .get(&input.source)
                    .is_some_and(|bits| bits[i] & mask != 0)
            })
    }

    fn key_up(&mut self, input: &Input) {
        self.held.retain(|key| !key.same_address(input));
        if let (Some((i, mask)), Some(bits)) =
            (input.midi_bit(), self.unbound.get_mut(&input.source))
        {
            bits[i] &= !mask;
        }
    }

    fn bind(&mut self, num: u16, binding: Binding) -> Result<()> {
        if self
            .bindings
            .iter()
            .any(|(&k, b)| k != num && b.input.same_address(&binding.input))
        {
            return Err("entrée distante déjà affectée".into());
        }
        if !self
            .bindings
            .get(&num)
            .is_some_and(|old| old.input == binding.input && old.action == binding.action)
        {
            self.pulses.remove(&num);
            self.samples.remove(&num);
        }
        self.bindings.insert(num, binding);
        Ok(())
    }

    fn get(&self, num: u16) -> Result<&Binding> {
        self.bindings
            .get(&num)
            .ok_or_else(|| "liaison distante absente".into())
    }
}

struct State {
    available: bool,
    active: bool,
    level: u16,
}

impl State {
    fn button(available: bool, active: bool) -> Self {
        Self {
            available,
            active,
            level: if active { 65535 } else { 0 },
        }
    }
}

fn packet(protocol: &str, packet: &str) -> Result<(Port, u16)> {
    match protocol {
        "MIDI" => midi(&unhex(packet, 3)?),
        "OSC" => osc(&unhex(packet, MAX_PACKET)?),
        _ => Err("message MIDI ou OSC attendu".into()),
    }
}

impl Engine {
    fn remote_state(&self, num: u16, action: Action, now: u64) -> State {
        let playing = |sid, n| {
            self.mixer
                .sequences
                .get(&sid)
                .and_then(|s| s.live.as_ref())
                .is_some_and(|p| p.cue == n)
        };
        match action {
            Action::Go(sid, n) => State::button(true, playing(sid, n)),
            Action::Stop(sid) => State::button(true, !self.playing(sid)),
            Action::Step(sid, forward) => {
                let ready = self.adjacent(sid, forward).is_ok();
                State::button(ready, ready)
            }
            Action::Exec(slot, button) => match (button, self.desk.binding(slot)) {
                (Button::Pulse(_), assigned) => {
                    let on = self
                        .remote
                        .pulses
                        .get(&num)
                        .is_some_and(|p| live(&p.pulse, now));
                    State::button(assigned.is_some(), on)
                }
                (_, None) => State::button(false, false),
                (Button::Go, Some((sid, n))) => State::button(true, playing(sid, n)),
                (Button::Stop, Some((sid, _))) => State::button(true, !self.playing(sid)),
                (Button::Move, Some((sid, _))) => {
                    let level = self.mixer.sequences[&sid].level();
                    let active = self.remote.samples.get(&num).is_some_and(|p| {
                        p.position == (self.desk.page(), slot) && p.sid == sid && p.sample == level
                    });
                    State {
                        available: true,
                        active,
                        level,
                    }
                }
            },
        }
    }

    // Crossing samples must come from the same physical controller and page.
    // Once another surface changes this sequence it has to be captured anew.
    fn remote_move(&mut self, num: u16, slot: u16, sample: u16) -> Result<bool> {
        let position = (self.desk.page(), slot);
        let (sid, _) = self.desk.binding(slot).ok_or("exécuteur libre")?;
        let seq = self
            .mixer
            .sequences
            .get_mut(&sid)
            .ok_or("séquence absente")?;
        let target = seq.level();
        let previous =
            self.remote.samples.get(&num).filter(|prev| {
                prev.position == position && prev.sid == sid && prev.target == target
            });
        let captured = sample == target
            || previous.is_some_and(|prev| {
                (prev.sample.min(sample)..=prev.sample.max(sample)).contains(&target)
            });
        // The first exact pickup also transfers control, without changing
        // the level. Repeated reports from the holder are not new claims.
        if captured && !previous.is_some_and(|prev| prev.sample == sample && sample == target) {
            if target != sample {
                seq.override_level = Some(sample);
            }
            seq.fader_claimed();
            self.desk.reset_sequence(sid);
            self.remote.reset_sequence(sid);
        }
        self.remote.samples.insert(
            num,
            Pickup {
                position,
                sid,
                sample,
                target: seq.level(),
            },
        );
        Ok(captured)
    }

    fn remote_press(&mut self, num: u16, action: Action, now: u64) -> Result<()> {
        let (sid, cue) = match action {
            Action::Go(sid, n) => (sid, Some(n)),
            Action::Stop(sid) => (sid, None),
            Action::Step(sid, forward) => (sid, Some(self.adjacent(sid, forward)?)),
            Action::Exec(slot, button) => {
                let (sid, n) = self.desk.binding(slot).ok_or("exécuteur libre")?;
                match button {
                    Button::Go => (sid, Some(n)),
                    Button::Stop => (sid, None),
                    Button::Move => return Err("valeur de fader attendue".into()),
                    Button::Pulse(solo) => {
                        self.remote.pulses.retain(|_, p| live(&p.pulse, now));
                        if self.desk.pulse_count(now) + self.remote.pulses.len() >= 32 {
                            return Err("32 impulsions simultanées maximum".into());
                        }
                        let pulse = self.capture_pulse((sid, n), slot, solo, now, PULSE_MS)?;
                        self.remote.pulses.insert(
                            num,
                            HeldPulse {
                                page: self.desk.page(),
                                pulse,
                            },
                        );
                        return Ok(());
                    }
                }
            }
        };
        if let Some(n) = cue {
            self.go(sid, n, now)?;
        } else {
            self.stop(sid, 0, now)?;
        }
        self.timeline.manual(sid);
        Ok(())
    }

    fn remote_in(
        &mut self,
        input: Input,
        value: u16,
        now: u64,
        stamp: Option<u64>,
    ) -> Result<String> {
        let high = input.port.high(value);
        let Some((&num, mapping)) = self
            .remote
            .bindings
            .iter()
            .find(|(_, b)| b.input.same_address(&input))
        else {
            // An unbound key can still be physically held across an undo.
            if high && stamp.is_some_and(|n| n != u64::MAX) {
                // At most eight concurrently opened native input generations.
                if self.remote.unbound.len() < 8 || self.remote.unbound.contains_key(&input.source)
                {
                    if let Some((i, mask)) = input.midi_bit() {
                        self.remote.unbound.entry(input.source).or_default()[i] |= mask;
                    }
                }
            }
            if !high
                && (self.remote.held.contains(&input)
                    || (input.midi_bit().is_some() && self.remote.pressed(&input)))
            {
                self.remote.key_up(&input);
                return Ok("REMOTE IN id=0 edge=UP".into());
            }
            return Err("source, adresse ou type distant non affecté".into());
        };
        if mapping.input != input {
            return Err("type OSC différent de la liaison".into());
        }
        let obsolete =
            stamp.is_some_and(|capture| capture < mapping.after || mapping.after == u64::MAX);
        let action = mapping.action;
        let held = self.remote.pressed(&input);
        if high && !held {
            if self.remote.held.len() >= MAX_HELD {
                return Err("trop de contrôles maintenus, relâcher une source".into());
            }
            // Latch a valid press even on an unavailable slot. A retry must
            // never launch an unrelated cue after a page change.
            self.remote.held.insert(input);
        } else if !high {
            self.remote.key_up(&input);
        }
        // Track the physical edge even for an old key, without applying
        // its action or taking over a fader on the replacement binding.
        if obsolete {
            if !high {
                self.remote.pulses.remove(&num);
            }
            return Err("message MIDI antérieur à la liaison active".into());
        }
        let edge = if let Action::Exec(slot, Button::Move) = action {
            if self.remote_move(num, slot, value)? {
                "MOVE"
            } else {
                "PICKUP"
            }
        } else if !high {
            self.remote.pulses.remove(&num);
            "UP"
        } else if held {
            "HOLD"
        } else {
            self.remote_press(num, action, now)?;
            "DOWN"
        };
        Ok(format!("REMOTE IN id={num} edge={edge}"))
    }

    pub fn osc_input(&mut self, source: u16, bytes: &[u8], now: u64) -> Result<()> {
        if source == 0 || bytes.len() > MAX_PACKET {
            return Err("source ou taille OSC incorrecte".into());
        }
        self.triggered = None;
        self.launched = None;
        let (port, value) = osc(bytes)?;
        self.remote_in(Input { source, port }, value, now, None)
            .map(drop)
    }
    pub fn osc_release(&mut self, source: u16) {
        self.remote
            .release_matching(|key| key.source == source && matches!(key.port, Port::Osc(..)));
    }

    pub fn midi_input(&mut self, source: u16, bytes: &[u8], now: u64) -> Result<()> {
        self.midi_captured(source, bytes, now, u64::MAX)
    }
    /// A native packet may have waited across REMOTE changes. Textual
    /// REMOTE IN is synchronous and has no transport queue to cross.
    pub fn midi_captured(&mut self, source: u16, bytes: &[u8], now: u64, stamp: u64) -> Result<()> {
        if source == 0 {
            return Err("source MIDI nulle".into());
        }
        self.triggered = None;
        self.launched = None;
        let (port, value) = midi(bytes)?;
        self.remote_in(Input { source, port }, value, now, Some(stamp))
            .map(drop)
    }
    pub fn midi_release(&mut self, source: u16) {
        self.remote.unbound.remove(&source);
        self.remote.release_matching(|key| {
            key.source == source && matches!(key.port, Port::Note(..) | Port::Cc(..))
        });
    }

    fn remote_position(&self, action: Action) -> (String, String) {
        if let Action::Exec(slot, _) = action {
            let target = self
                .desk
                .binding(slot)
                .map_or_else(|| "-".to_string(), |(sid, cue)| format!("{sid}:{cue}"));
            (self.desk.page().to_string(), target)
        } else {
            ("-".into(), "-".into())
        }
    }

    fn remote_fields(&self, num: u16, binding: &Binding, state: &State) -> String {
        let source = binding.input.source;
        let held = u8::from(self.remote.pressed(&binding.input));
        format!(
            "id={num} source={source} held={held} available={} active={} level={}",
            u8::from(state.available),
            u8::from(state.active),
            state.level
        )
    }

    /// Read the route and its effective executor in the same turn as STATE.
    /// The live controller adds its own edit revision to this response.
    pub fn remote_review(&self, id: &str, now: u64) -> Result<String> {
        self.remote_snapshot(id, now).map(|(fields, _)| fields)
    }

    /// Both representations must describe the same sample. No new command
    /// is applied here, so a pending video cue is left for its recipient.
    pub fn remote_snapshot(&self, id: &str, now: u64) -> Result<(String, String)> {
        let num = binding_id(id)?;
        let binding = self.remote.get(num)?;
        let state = self.remote_state(num, binding.action, now);
        let (page, target) = self.remote_position(binding.action);
        let data = self.remote_fields(num, binding, &state);
        let fields = format!(
            "{data} route={} page={page} target={target}",
            binding.descriptor
        );
        let feedback = binding
            .input
            .port
            .feedback(state.level, binding.action.fader());
        Ok((fields, feedback))
    }

    /// Check the complete packet and the executor seen by the desk before
    /// taking a key or a fader sample. No input is consumed on a mismatch.
    pub fn remote_test(&mut self, fields: &[&str], now: u64) -> Result<String> {
        let [id, page, target, source, protocol, data] = fields else {
            return Err("liaison, page, cible, source, protocole et message attendus".into());
        };
        let number = binding_id(id)?;
        let binding = self.remote.get(number)?;
        let (current, destination) = self.remote_position(binding.action);
        if current != *page || destination != *target {
            return Err("page ou cible modifiée, relire la liaison".into());
        }
        let (port, _) = packet(protocol, data)?;
        let input = Input {
            source: positive(source)?,
            port,
        };
        if binding.input != input {
            return Err("message étranger à la liaison".into());
        }
        if !self.remote_state(number, binding.action, now).available {
            return Err("cible distante indisponible".into());
        }
        // Reuse the ordinary engine entry point for the actual dispatch,
        // including override handling and the one-shot launch notification.
        let reply = self.apply(&format!("REMOTE IN {source} {protocol} {data}"), now)?;
        reply
            .strip_prefix("REMOTE IN ")
            .map(str::to_owned)
            .ok_or_else(|| "réponse distante inconnue".into())
    }

    pub(super) fn remote_command(&mut self, words: &[&str], now: u64) -> Result<String> {
        match words {
            ["REMOTE", "BIND", num, source, kind, a, b, args @ ..] => {
                let num = binding_id(num)?;
                let source = positive(source)?;
                let port = Port::parse(kind, a, b)?;
                let action = Action::parse(args)?;
                if action.fader() && !port.continuous() {
                    return Err("MOVE attend un CC ou une valeur OSC I ou F".into());
                }
                let target = match action {
                    Action::Go(sid, n) => {
                        if !self
                            .mixer
                            .sequences
                            .get(&sid)
                            .is_some_and(|s| s.cues.contains_key(&n))
                        {
                            return Err("cue distante absente".into());
                        }
                        format!("GO:{sid}:{n}")
                    }
                    Action::Stop(sid) | Action::Step(sid, _)
                        if !self.mixer.sequences.contains_key(&sid) =>
                    {
                        return Err("séquence distante absente".into());
                    }
                    _ => args.join(":"),
                };
                let descriptor = format!("{num}@{source}@{kind}:{a}:{b}@{target}");
                self.remote.bind(
                    num,
                    Binding {
                        after: remote_fence(),
                        input: Input { source, port },
                        action,
                        descriptor,
                    },
                )?;
            }
            ["REMOTE", "UNBIND", num] => {
                let num = binding_id(num)?;
                self.remote
                    .bindings
                    .remove(&num)
                    .ok_or("liaison distante absente")?;
                self.remote.pulses.remove(&num);
                self.remote.samples.remove(&num);
            }
            ["REMOTE", "LIST"] => {
                let mut text = String::from("REMOTE LIST");
                for b in self.remote.bindings.values() {
                    text.push(' ');
                    text.push_str(&b.descriptor);
                }
                return Ok(text);
            }
            ["REMOTE", what @ ("STATE" | "FEEDBACK"), num] => {
                let num = binding_id(num)?;
                let binding = self.remote.get(num)?;
                let state = self.remote_state(num, binding.action, now);
                let source = binding.input.source;
                if *what == "FEEDBACK" {
                    let feedback = binding
                        .input
                        .port
                        .feedback(state.level, binding.action.fader());
                    return Ok(format!("REMOTE RETURN {source} {feedback}"));
                }
                let fields = self.remote_fields(num, binding, &state);
                return Ok(format!("REMOTE STATE {fields}"));
            }
            ["REMOTE", direction @ ("IN" | "RETURN"), source, protocol, packet] => {
                let source = positive(source)?;
                let (port, level) = self::packet(protocol, packet)?;
                if *direction == "RETURN" {
                    return Ok("REMOTE IGNORED RETURN".into());
                }
                return self.remote_in(Input { source, port }, level, now, None);
            }
            ["REMOTE", "UP", num] => {
                let input = self.remote.get(binding_id(num)?)?.input.clone();
                self.remote.fence(|b| b.input.same_address(&input));
                self.remote.key_up(&input);
                self.remote.release_matching(|key| key.same_address(&input));
            }
            ["REMOTE", "UP", source, kind, a, b] => {
                // The UI remembers the original physical control, never a
                // possibly reassigned slot. In particular UP is not MOVE 0.
                let input = Input {
                    source: positive(source)?,
                    port: Port::parse(kind, a, b)?,
                };
                self.remote.fence(|b| b.input.same_address(&input));
                self.remote.key_up(&input);
                self.remote.release_matching(|key| key.same_address(&input));
            }
            ["REMOTE", "RELEASE", source] => {
                let source = positive(source)?;
                self.remote.fence(|b| b.input.source == source);
                self.remote.unbound.remove(&source);
                self.remote.release_matching(|key| key.source == source);
            }
            _ => return Err("commande REMOTE invalide".into()),
        }
        Ok(words.join(" "))
    }
}
