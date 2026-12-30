//! No native calls while holding the lock shared with the render loop.
use super::*;
use std::fmt::Write;

const PAGE: usize = 8;

fn hex(bytes: &[u8]) -> String {
    let mut encoded = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        let _ = write!(encoded, "{b:02X}");
    }
    encoded
}

fn bytes(text: &str, limit: usize) -> Result<Vec<u8>> {
    if text.is_empty()
        || text.len() > 2 * limit
        || text.len() % 2 != 0
        || !text.bytes().all(|byte| byte.is_ascii_hexdigit())
    {
        return Err("hexadécimal MIDI incorrect".into());
    }
    (0..text.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&text[i..i + 2], 16).map_err(|_| "octet MIDI incorrect".into()))
        .collect()
}

fn id(text: &str) -> Result<String> {
    let decoded = bytes(text, 256)?;
    if !decoded
        .iter()
        .all(|byte| byte.is_ascii_alphanumeric() || *byte == b'-')
    {
        return Err("identifiant MIDI incorrect".into());
    }
    String::from_utf8(decoded).map_err(|_| "identifiant MIDI incorrect".into())
}

fn number(text: &str) -> Result<u64> {
    if !text.bytes().all(|b| b.is_ascii_digit()) {
        return Err("nombre MIDI incorrect".into());
    }
    text.parse().map_err(|_| "nombre MIDI incorrect".into())
}

fn port(text: &str) -> Result<u16> {
    u16::try_from(number(text)?)
        .ok()
        .filter(|n| *n != 0)
        .ok_or_else(|| "source MIDI de 1 à 65535 attendue".into())
}

fn reason(e: &io::Error) -> String {
    let text: String = e
        .to_string()
        .chars()
        .filter(|c| !c.is_control())
        .take(128)
        .collect();
    if text.trim().is_empty() {
        "panne du port MIDI".into()
    } else {
        text
    }
}

fn join(rows: Vec<String>) -> String {
    if rows.is_empty() {
        "-".into()
    } else {
        rows.join(",")
    }
}

fn optional(value: Option<impl ToString>) -> String {
    value.map_or_else(|| "-".into(), |v| v.to_string())
}

impl Target {
    fn failed(&mut self, e: io::Error) {
        if let Some(output) = self.device.take() {
            self.closed = output.stats();
        }
        self.closed.errors = self.closed.errors.max(1);
        self.fault = Some(reason(&e));
    }

    fn row(&mut self, n: u16) -> String {
        if let Some(output) = &self.device {
            if let Err(e) = output.check() {
                self.failed(e);
            }
        }
        let state = if self.device.is_some() { "ON" } else { "FAULT" };
        let stats = self.device.as_ref().map_or(self.closed, Output::stats);
        let fault = optional(self.fault.as_deref().map(|s| hex(s.as_bytes())));
        format!(
            "{n}@{}@{}@{state}@{}@{}@{}@{}@{fault}",
            hex(self.id.as_bytes()),
            self.generation,
            stats.packets,
            stats.bytes,
            stats.dropped,
            stats.errors
        )
    }
}

struct Snapshot {
    identity: Identity,
    id: Arc<str>,
    stats: Stats,
    parser: lanterne::midi_stream::Stats,
    last: Option<Instant>,
    sense: bool,
    resets: u64,
    clock: ClockState,
    fault: Option<&'static str>,
    detail: Arc<OnceLock<io::Error>>,
}

impl Snapshot {
    fn capture(s: &Source) -> Self {
        let mut parser = s.stream.stats();
        parser.invalid = parser.invalid.saturating_add(s.invalid);
        Self {
            identity: s.identity,
            id: s.id.clone(),
            stats: s.device.as_ref().map_or(s.closed, Input::stats),
            parser,
            last: s.last,
            sense: s.sense,
            resets: s.resets,
            clock: s.clock_state,
            fault: s.fault,
            detail: s.detail.clone(),
        }
    }

    fn row(&self, now: Instant) -> String {
        let state = if self.fault.is_none() { "ON" } else { "FAULT" };
        let age = optional(
            self.last
                .map(|at| now.saturating_duration_since(at).as_millis()),
        );
        let clock = if self.identity.mode.master == Some(Master::Clock) {
            match self.clock.mode {
                ClockMode::Stopped => "STOPPED",
                ClockMode::Wait => "WAIT",
                ClockMode::Locked => "LOCKED",
                ClockMode::Lost => "LOST",
            }
        } else {
            "-"
        };
        let fault = optional(self.fault.map(|s| {
            let message = self
                .detail
                .get()
                .map(reason)
                .filter(|v| !v.is_empty())
                .unwrap_or_else(|| s.into());
            hex(message.as_bytes())
        }));
        format!(
            "{}@{}@{}@{}@{state}@{age}@{}@{}@{}@{}@{}@{}@{}@{}@{clock}@{}@{}@{}@{}@{fault}",
            self.identity.source,
            hex(self.id.as_bytes()),
            self.identity.mode.name(),
            self.identity.generation,
            u8::from(self.sense),
            self.stats.packets,
            self.stats.bytes,
            self.stats.dropped,
            self.stats.errors,
            self.parser.invalid,
            self.parser.ignored,
            self.parser.overflow,
            self.clock.ticks,
            self.clock.position_ms,
            optional(self.clock.bpm_milli),
            self.resets
        )
    }
}

impl Control {
    pub(super) fn locked(&self) -> MutexGuard<'_, Slots> {
        self.shared.lock().unwrap_or_else(|p| p.into_inner())
    }

    /// The editor can arbitrate other transport sources without asking the
    /// render loop. A silent or lost CLOCK stays reserved until OFF. A port
    /// that the listener has deactivated no longer owns the transport.
    pub fn master(&self) -> Option<(u16, &'static str)> {
        let slots = self.locked();
        slots
            .iter()
            .flatten()
            .filter(|s| s.device.is_some())
            .find_map(|s| {
                s.identity
                    .mode
                    .master
                    .map(|master| (s.identity.source, master.name()))
            })
    }

    pub(super) fn target(&self, port: u16, generation: u64) -> Result<(&str, &Output)> {
        let target = self.targets.get(&port).ok_or("sortie MIDI absente")?;
        if target.generation != generation {
            return Err("génération MIDI périmée".into());
        }
        let output = target.device.as_ref().ok_or("sortie MIDI en défaut")?;
        output.check().map_err(|e| reason(&e))?;
        Ok((&target.id, output))
    }

    pub(super) fn reservable(&self, port: u16, generation: u64) -> Result<(&str, &Output)> {
        let route = self.target(port, generation)?;
        if self.targets[&port].notes.values().any(|&press| press != 0) {
            return Err("relâcher les notes MIDI protégées avant de réserver la sortie".into());
        }
        Ok(route)
    }

    /// Same physical key as an earlier STATUS, including across restarts.
    /// No enumeration. Compare decoded bytes to preserve the key's case.
    pub fn output_matches(&self, port: u16, generation: u64, id_hex: &str) -> bool {
        self.target(port, generation)
            .is_ok_and(|(key, _)| id(id_hex).is_ok_and(|id| id == key))
    }

    /// A cue route may not feed a selected input with the same opaque key.
    /// The editor alone can create a lease or add an input.
    pub fn lease(&self, port: u16, generation: u64) -> Result<Lease> {
        if self.mtc.port() == Some(port) {
            return Err("sortie réservée au MIDI Time Code".into());
        }
        if self.music.port() == Some(port) {
            return Err("sortie réservée au tempo partagé".into());
        }
        let (key, output) = self.reservable(port, generation)?;
        let conflict = self
            .locked()
            .iter()
            .flatten()
            .any(|source| source.device.is_some() && source.id.as_ref() == key);
        if conflict {
            return Err("sortie de cue identique à une entrée MIDI active".into());
        }
        output.lease().map_err(String::from)
    }

    pub(crate) fn revoke_cues(&mut self, selected: Option<(u16, u64)>) {
        for (&port, target) in &mut self.targets {
            if selected.is_some_and(|key| key != (port, target.generation)) {
                continue;
            }
            if let Some(output) = &mut target.device {
                output.revoke_cues();
            }
        }
    }

    pub(crate) fn revoke_cue_plan(&mut self, port: u16, generation: u64, serial: u64) {
        if let Some(output) = self
            .targets
            .get_mut(&port)
            .filter(|target| target.generation == generation)
            .and_then(|target| target.device.as_mut())
        {
            output.revoke_cue_plan(serial);
        }
    }

    // Dropping an output cancels its queue without waiting for the driver.
    // Do this before waiting for another transport or an input batch.
    pub(crate) fn revoke_outputs(&mut self) {
        self.targets.clear();
    }

    pub fn off(&mut self) {
        self.revoke_outputs();
        self.stop_mtc();
        self.stop_clock();
        let previous = std::mem::take(&mut *self.locked());
        self.inventory = None;
        drop(previous);
    }

    fn close(&mut self, direction: &str, n: u16, expected: Option<u64>) -> Result<String> {
        if direction == "IN" {
            let previous = {
                let mut slots = self.locked();
                match slots
                    .iter_mut()
                    .find(|slot| slot.as_ref().is_some_and(|s| s.identity.source == n))
                {
                    Some(slot)
                        if slot.as_ref().is_some_and(|s| {
                            expected.is_some_and(|v| v != s.identity.generation)
                        }) =>
                    {
                        Err("génération MIDI périmée")
                    }
                    Some(slot) => Ok(slot.take()),
                    None => Err("entrée MIDI absente"),
                }
            };
            drop(previous?);
        } else {
            let target = self.targets.get(&n).ok_or("sortie MIDI absente")?;
            if expected.is_some_and(|v| v != target.generation) {
                return Err("génération MIDI périmée".into());
            }
            // As with global OFF, cancel queued gestures on the selected
            // generation before waiting for a transport or an input batch.
            self.targets.remove(&n);
            if self.mtc.port() == Some(n) {
                self.stop_mtc();
            }
            if self.music.port() == Some(n) {
                self.stop_clock();
            }
        }
        Ok(format!("MIDI OFF {direction} {n}"))
    }

    fn next(&self) -> Result<u64> {
        self.generation
            .checked_add(1)
            .ok_or_else(|| "générations MIDI épuisées".into())
    }

    fn slot(&self, n: u16, id: &str, mode: Mode) -> std::result::Result<usize, &'static str> {
        let slots = self.locked();
        for s in slots.iter().flatten() {
            if s.identity.source == n || s.id.as_ref() == id {
                return Err("entrée MIDI déjà attribuée, la fermer avant changement");
            }
            if s.device.is_some() && s.identity.mode.master.is_some() && mode.master.is_some() {
                return Err("maître temporel MIDI déjà attribué");
            }
        }
        slots
            .iter()
            .position(Option::is_none)
            .ok_or("huit entrées MIDI maximum")
    }

    fn input(&mut self, n: u16, id: String, mode: Mode) -> Result<String> {
        let generation = self.next()?;
        if self
            .mtc
            .retiring(mode.master.is_none().then_some(id.as_str()))
        {
            return Err("retrait MTC en cours".into());
        }
        let clock = self.music.port().or_else(|| self.mtc.port());
        if clock.is_some() && mode.master.is_some() {
            return Err("tempo partagé actif".into());
        }
        for (&port, target) in self.targets.iter().filter(|(_, target)| target.id == id) {
            if let Some(output) = &target.device {
                output.check_cue_retirement()?;
            }
            if clock == Some(port) || target.device.as_ref().is_some_and(Output::leased) {
                return Err("entrée MIDI identique à une sortie de cue réservée".into());
            }
        }
        let index = self.slot(n, &id, mode)?;
        // The editor is the sole writer of slot membership. The listener can
        // deactivate a failed input but never creates or deletes slots.
        let device = self.provider.input(&id).map_err(|e| reason(&e))?;
        let input = Source::new(
            Identity {
                source: n,
                generation,
                mode,
            },
            id.into(),
            device,
        );
        self.locked()[index] = Some(input);
        self.generation = generation;
        Ok(format!(
            "MIDI INPUT {n} mode={} generation={generation}",
            mode.name()
        ))
    }

    fn output_generation(&self, n: u16, id: &str) -> Result<u64> {
        if n == 0 {
            return Err("numéro de sortie MIDI incorrect".into());
        }
        if self.mtc.retiring(Some(id)) {
            return Err("retrait MTC en cours".into());
        }
        if self.targets.contains_key(&n) || self.targets.values().any(|t| t.id == id) {
            return Err("sortie MIDI déjà attribuée, la fermer avant changement".into());
        }
        if self.targets.len() >= LIMIT {
            return Err("huit sorties MIDI maximum".into());
        }
        self.next()
    }

    fn output(&mut self, n: u16, id: String) -> Result<String> {
        let generation = self.output_generation(n, &id)?;
        let output = self.provider.output(&id).map_err(|e| reason(&e))?;
        self.install_output(n, id, generation, output);
        Ok(format!("MIDI OUTPUT {n} generation={generation}"))
    }

    #[cfg(test)]
    pub fn memory_output(
        &mut self,
        port: u16,
    ) -> Result<(u64, std::sync::mpsc::Receiver<Vec<u8>>)> {
        let id = format!("mock-out-{port}");
        let generation = self.output_generation(port, &id)?;
        let (output, receiver) = Output::memory();
        self.install_output(port, id, generation, output);
        Ok((generation, receiver))
    }

    fn install_output(&mut self, n: u16, id: String, generation: u64, output: Output) {
        self.targets.insert(
            n,
            Target {
                id,
                generation,
                device: Some(output),
                notes: BTreeMap::new(),
                last_press: 0,
                closed: Stats::default(),
                fault: None,
            },
        );
        self.generation = generation;
    }

    fn send(&mut self, n: u16, data: &[u8], guard: Option<(u64, u64)>) -> Result<String> {
        if !matches!(
            data,
            [0xf8] | [0x80..=0x9f, 0..=127, 0..=127] | [0xb0..=0xbf, 0..=119, 0..=127]
        ) {
            return Err("note, CC 0..119 ou F8 attendu".into());
        }
        if self.music.port() == Some(n) {
            return Err("sortie réservée au tempo partagé".into());
        }
        if self.mtc.port() == Some(n) {
            return Err("sortie réservée au MIDI Time Code".into());
        }
        let target = self.targets.get_mut(&n).ok_or("sortie MIDI absente")?;
        let output = target.device.as_mut().ok_or("sortie MIDI en défaut")?;
        let note = match data {
            [status @ 0x80..=0x9f, key, velocity] => {
                let address = (status & 15, *key);
                let down = *status >= 0x90 && *velocity != 0;
                let held = target.notes.get(&address).copied();
                let press = if let Some((generation, press)) = guard {
                    if target.generation != generation || press == 0 {
                        return Err("génération ou appui MIDI incorrect".into());
                    }
                    if output.leased() {
                        return Err("sortie MIDI réservée ou en cours de retrait".into());
                    }
                    if (down && (held.is_some() || press <= target.last_press))
                        || (!down && held != Some(press))
                    {
                        return Err("appui MIDI périmé ou touche occupée".into());
                    }
                    press
                } else {
                    if held.is_some_and(|id| id != 0) {
                        return Err("touche réservée par un appui MIDI protégé".into());
                    }
                    0
                };
                Some((address, down, press))
            }
            _ if guard.is_some() => return Err("note MIDI attendue".into()),
            _ => None,
        };
        // OFF may already have removed its route while a final driver
        // call is still in flight. A reservation conflict is not a fault.
        if output.mtc_leased() {
            return Err("sortie réservée au MIDI Time Code".into());
        }
        if let Err(e) = output.send(data) {
            if e.kind() == io::ErrorKind::WouldBlock {
                if output.clock_leased() {
                    return Err("sortie réservée au tempo partagé".into());
                }
                return Err(reason(&e));
            }
            let error = reason(&e);
            target.failed(e);
            return Err(error);
        }
        // Commit ownership only after successful admission. A refused OFF
        // must leave the matching key available for explicit release.
        if let Some((address, down, press)) = note {
            if down {
                target.last_press = target.last_press.max(press);
                target.notes.insert(address, press);
            } else {
                target.notes.remove(&address);
            }
        }
        if let Some((generation, press)) = guard {
            return Ok(format!(
                "MIDI NOTE {n} generation={generation} press={press} data={}",
                hex(data)
            ));
        }
        Ok(format!("MIDI SEND {n} bytes={}", data.len()))
    }

    fn list(&mut self, tag: u64, start: u64) -> Result<String> {
        if start == 0 {
            self.inventory = None;
            let items = self.provider.list().map_err(|e| reason(&e))?;
            if items.len() > midi_native::MAX_ENDPOINTS {
                return Err("trop de ports MIDI".into());
            }
            self.inventory = Some((tag, items));
        }
        let (_, items) = self
            .inventory
            .as_ref()
            .filter(|(stamp, _)| *stamp == tag)
            .ok_or("inventaire MIDI périmé, redemander la première page")?;
        let total = items.len();
        let start = usize::try_from(start)
            .ok()
            .filter(|s| *s <= total)
            .ok_or("page MIDI absente")?;
        let end = total.min(start + PAGE);
        let next = optional((end < total).then_some(end));
        let rows = items[start..end]
            .iter()
            .map(|item| {
                let dir = if item.input && item.output {
                    "IO"
                } else if item.input {
                    "IN"
                } else {
                    "OUT"
                };
                format!(
                    "{dir}@{}@{}",
                    hex(item.id.as_bytes()),
                    hex(item.name.as_bytes())
                )
            })
            .collect();
        Ok(format!(
            "MIDI LIST #{tag} start={start} next={next} total={total} ports={}",
            join(rows)
        ))
    }

    fn status(&mut self, tag: u64, now: Instant) -> String {
        let mut snapshot = Vec::with_capacity(LIMIT);
        {
            let slots = self.locked();
            for source in slots.iter().flatten() {
                snapshot.push(Snapshot::capture(source));
            }
        }
        snapshot.sort_unstable_by_key(|s| s.identity.source);
        let master = optional(snapshot.iter().filter(|s| s.fault.is_none()).find_map(|s| {
            s.identity.mode.master.map(|master| {
                let label = master.name();
                format!("{label}@{}", s.identity.source)
            })
        }));
        let inputs = join(snapshot.iter().map(|s| s.row(now)).collect());
        let outputs = join(
            self.targets
                .iter_mut()
                .map(|(&n, target)| target.row(n))
                .collect(),
        );
        format!("MIDI STATUS #{tag} master={master} inputs={inputs} outputs={outputs}")
    }

    pub fn command(&mut self, line: &str) -> Result<String> {
        if line.len() > 1024 || !line.bytes().all(|b| b == b' ' || b.is_ascii_graphic()) {
            return Err("MIDI ligne incorrecte ou trop longue".into());
        }
        let words = line.split_ascii_whitespace().take(7).collect::<Vec<_>>();
        self.execute(&words).map_err(|error| {
            let verb = match words.get(1).copied() {
                Some(v @ ("INPUT" | "OUTPUT" | "OFF" | "SEND" | "NOTE" | "STATUS" | "LIST")) => v,
                _ => return format!("MIDI {error}"),
            };
            if matches!(verb, "STATUS" | "LIST") {
                if let Some(tag) = words.get(2).and_then(|s| number(s).ok()) {
                    return format!("MIDI {verb} #{tag} {error}");
                }
            }
            format!("MIDI {verb} {error}")
        })
    }

    fn execute(&mut self, words: &[&str]) -> Result<String> {
        match words {
            ["MIDI", "LIST", tag] => self.list(number(tag)?, 0),
            ["MIDI", "LIST", tag, start] => self.list(number(tag)?, number(start)?),
            ["MIDI", "STATUS", tag] => Ok(self.status(number(tag)?, Instant::now())),
            ["MIDI", "INPUT", source, key, mode] => {
                self.input(port(source)?, id(key)?, Mode::parse(mode)?)
            }
            ["MIDI", "OUTPUT", source, key] => self.output(port(source)?, id(key)?),
            ["MIDI", "SEND", source, data] => self.send(port(source)?, &bytes(data, 3)?, None),
            ["MIDI", "NOTE", source, generation, press, data] => {
                if [source, generation, press]
                    .iter()
                    .any(|s| s.starts_with('0'))
                {
                    return Err("numéro MIDI positif sans zéro initial attendu".into());
                }
                self.send(
                    port(source)?,
                    &bytes(data, 3)?,
                    Some((number(generation)?, number(press)?)),
                )
            }
            ["MIDI", "OFF", direction @ ("IN" | "OUT"), source] => {
                self.close(direction, port(source)?, None)
            }
            ["MIDI", "OFF", direction @ ("IN" | "OUT"), source, generation] => {
                self.close(direction, port(source)?, Some(number(generation)?))
            }
            ["MIDI", "OFF"] => {
                self.off();
                Ok("MIDI OFF".into())
            }
            _ => Err("commande MIDI incorrecte".into()),
        }
    }
}
