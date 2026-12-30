//! Volatile editor-side configuration. Raw network data cannot enter the
//! command parser. SEND is dispatched by the editor from REMOTE FEEDBACK.
use super::*;
use std::fmt::Write;

fn number(text: &str) -> Result<u64> {
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_digit()) {
        return Err("entier décimal attendu".into());
    }
    text.parse().map_err(|_| "nombre hors limites".into())
}

fn index(text: &str) -> Result<usize> {
    let n = number(text)?;
    if !(1..=SLOTS as u64).contains(&n) {
        return Err("ligne de 1 à 8 attendue".into());
    }
    Ok(n as usize - 1)
}

fn words(line: &str) -> Result<Vec<&str>> {
    if line.len() > 512 || !line.bytes().all(|b| b == b' ' || b.is_ascii_graphic()) {
        return Err("SOCKET ligne incorrecte ou trop longue".into());
    }
    Ok(line.split_ascii_whitespace().take(10).collect())
}

impl Config {
    fn parse(args: &[&str]) -> Result<Self> {
        let (slot, source, local, peer, stream) = match args {
            [n, "OSC", s, l, p] => (*n, *s, *l, *p, None),
            [n, "ART", s, l, p, stream] => (
                *n,
                *s,
                *l,
                *p,
                Some(
                    u8::try_from(number(stream)?)
                        .map_err(|_| "flux ArtTimeCode de 0 à 255 attendu")?,
                ),
            ),
            _ => {
                return Err(
                    "ligne, OSC ou ART, source, adresses et flux ART éventuel attendus".into(),
                )
            }
        };
        let slot = index(slot)?;
        let source = u16::try_from(number(source)?)
            .ok()
            .filter(|n| *n > 0)
            .ok_or("source de 1 à 65535 attendue")?;
        let (local, prefix, peer) = pair_addresses(local, peer)?;
        Ok(Self {
            slot,
            source,
            local,
            prefix,
            peer,
            stream,
        })
    }

    fn compatible(&self, other: &Self) -> Result<()> {
        if self.source == other.source {
            return Err("source déjà sélectionnée".into());
        }
        if self.local == other.local {
            return Err("point local déjà sélectionné".into());
        }
        if self.local.ip() == other.local.ip() && self.prefix != other.prefix {
            return Err("préfixes locaux contradictoires".into());
        }
        if self.local == other.peer
            || self.peer == other.local
            || (!self.local.ip().is_loopback() && self.local.ip() == other.peer.ip())
            || (!self.peer.ip().is_loopback() && self.peer.ip() == other.local.ip())
        {
            return Err("retour vers un autre point local".into());
        }
        Ok(())
    }
}

impl Selection {
    fn row(&self, now: Instant) -> String {
        let cfg = self.cfg;
        let n = cfg.slot + 1;
        let proto = if cfg.stream.is_some() { "ART" } else { "OSC" };
        let stream = cfg.stream.map_or_else(|| "-".into(), |n| n.to_string());
        let stats = &self.stats;
        let (state, fault) = if self.worker.is_none() {
            ("READY", "-")
        } else {
            match stats.fault.load(Ordering::Acquire) {
                GOOD => ("ARMED", "-"),
                STALE => ("FAULT", "STALE"),
                OVERFLOW => ("FAULT", "OVERFLOW"),
                _ => ("FAULT", "IO"),
            }
        };
        let age = read(&stats.last).checked_sub(1).map_or_else(
            || "-".into(),
            |ms| {
                now.saturating_duration_since(self.origin)
                    .as_millis()
                    .saturating_sub(u128::from(ms))
                    .to_string()
            },
        );
        let position = read(&stats.position)
            .checked_sub(1)
            .map_or_else(|| "-".into(), |ms| ms.to_string());
        let mut row = format!(
            "{n}@{proto}@{}@{}/{}:{}@{}@{stream}@{}@{state}@{age}@{position}",
            cfg.source,
            cfg.local.ip(),
            cfg.prefix,
            cfg.local.port(),
            cfg.peer,
            self.generation
        );
        for counter in [
            &stats.received,
            &stats.sent,
            &stats.applied,
            &stats.refused,
            &stats.invalid,
            &stats.foreign,
            &stats.duplicate,
            &stats.echo,
            &stats.stale,
            &stats.dropped,
            &stats.errors,
        ] {
            let _ = write!(row, "@{}", read(counter));
        }
        let _ = write!(row, "@{fault}");
        row
    }
}

impl Control {
    /// Keep even disarmed assignments separate from DMX sockets. A later
    /// activation must not make a previously valid configuration ambiguous.
    pub(crate) fn endpoints(&self) -> Vec<(SocketAddrV4, SocketAddrV4)> {
        self.slots
            .iter()
            .flatten()
            .map(|s| (s.cfg.local, s.cfg.peer))
            .collect()
    }

    pub(crate) fn proposed(&self, line: &str) -> Result<(SocketAddrV4, SocketAddrV4)> {
        let incoming = words(line)?;
        let ["SOCKET", "CONFIG", rev, fields @ ..] = incoming.as_slice() else {
            return Err("SOCKET CONFIG configuration attendue".into());
        };
        if number(rev).ok() != Some(self.revision) {
            return Err("SOCKET CONFIG révision périmée".into());
        }
        let cfg = Config::parse(fields).map_err(|e| format!("SOCKET CONFIG {e}"))?;
        Ok((cfg.local, cfg.peer))
    }

    /// Reserved until explicitly disarmed, even after a socket fault.
    pub fn master(&self) -> Option<(usize, u16)> {
        self.slots
            .iter()
            .flatten()
            .find(|s| s.worker.is_some() && s.cfg.stream.is_some())
            .map(|s| (s.cfg.slot + 1, s.cfg.source))
    }

    /// The editor uses this check to guard the clock before executing
    /// the same line. Both paths parse the same revision and slot syntax.
    pub fn arming_master(&self, line: &str) -> bool {
        let Ok(words) = words(line) else { return false };
        let ["SOCKET", "ARM", rev, n] = words.as_slice() else {
            return false;
        };
        let Ok(slot) = index(n) else { return false };
        number(rev) == Ok(self.revision)
            && self.revision != u64::MAX
            && self.master().is_none()
            && self.slots[slot]
                .as_ref()
                .is_some_and(|s| s.worker.is_none() && s.cfg.stream.is_some())
    }

    pub fn stop_master(&mut self) -> Result<()> {
        if let Some((n, _)) = self.master() {
            self.detach(n - 1)?;
            self.revision = self.revision.saturating_add(1);
        }
        Ok(())
    }

    fn status(&self, tag: u64) -> String {
        let now = Instant::now();
        let rows = self
            .slots
            .iter()
            .flatten()
            .map(|s| s.row(now))
            .collect::<Vec<_>>();
        let slots = if rows.is_empty() {
            "-".to_owned()
        } else {
            rows.join(",")
        };
        format!(
            "SOCKET STATUS #{tag} revision={} slots={slots}",
            self.revision
        )
    }

    fn configure(&mut self, cfg: Config) -> Result<()> {
        for entry in self.slots.iter().flatten() {
            if entry.cfg.slot == cfg.slot {
                if entry.worker.is_some() {
                    return Err("couper cette ligne avant modification".into());
                }
            } else {
                cfg.compatible(&entry.cfg)?;
            }
        }
        self.slots[cfg.slot] = Some(Selection {
            cfg,
            generation: 0,
            origin: Instant::now(),
            stats: Arc::default(),
            worker: None,
        });
        Ok(())
    }

    fn arm(&mut self, slot: usize, generation: u64) -> Result<()> {
        let reserved = self.master().is_some();
        let selection = self.slots[slot].as_mut().ok_or("ligne absente")?;
        if selection.worker.is_some() {
            return Err("ligne déjà armée".into());
        }
        let cfg = selection.cfg;
        if cfg.stream.is_some() && reserved {
            return Err("maître ArtTimeCode déjà sélectionné".into());
        }
        let socket = (self.open)(cfg.local)
            .map_err(|e| format!("ouverture UDP impossible ({})", e.kind()))?;
        let lane = Arc::new(Lane::new(cfg, generation, Instant::now()));
        let worker = worker::Worker::start(socket, lane.clone())?;
        selection.origin = lane.origin;
        selection.generation = generation;
        selection.stats = lane.stats.clone();
        selection.worker = Some(worker);
        let mut active = self.shared.lock().unwrap_or_else(|e| e.into_inner());
        lane.enabled.store(true, Ordering::Release);
        active[slot] = Some(lane);
        Ok(())
    }

    fn detach(&mut self, slot: usize) -> Result<()> {
        let selection = self.slots[slot].as_mut().ok_or("ligne absente")?;
        let worker = selection.worker.take().ok_or("ligne déjà coupée")?;
        let old = {
            let mut active = self.shared.lock().unwrap_or_else(|e| e.into_inner());
            let old = active[slot].take();
            if let Some(lane) = &old {
                lane.enabled.store(false, Ordering::Release)
            }
            old
        };
        drop(worker);
        drop(old);
        Ok(())
    }

    pub fn off(&mut self) {
        let retired = {
            let mut active = self.shared.lock().unwrap_or_else(|e| e.into_inner());
            for lane in active.iter().flatten() {
                lane.enabled.store(false, Ordering::Release)
            }
            std::mem::take(&mut *active)
        };
        self.slots = Default::default();
        drop(retired);
        self.revision = self.revision.saturating_add(1);
    }

    /// Only the editor may call this, after resolving a binding to the
    /// engine's own REMOTE RETURN <source> OSC <hex> message.
    pub fn feedback(&mut self, revision: u64, source: u16, hex: &str) -> Result<String> {
        self.send(revision, source, hex)
            .map_err(|error| format!("SOCKET SEND {error}"))?;
        Ok(format!("SOCKET SEND {source} revision={revision}"))
    }

    fn send(&mut self, revision: u64, source: u16, hex: &str) -> Result<()> {
        if self.revision != revision {
            return Err("révision périmée".into());
        }
        let selected = self
            .slots
            .iter()
            .flatten()
            .find(|s| s.cfg.source == source && s.cfg.stream.is_none())
            .ok_or("source OSC absente")?;
        let worker = selected.worker.as_ref().ok_or("source OSC désarmée")?;
        if hex.len() > MAX_OSC * 2
            || hex.len() % 2 != 0
            || !hex.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Err("retour hexadécimal incorrect".into());
        }
        let mut data = [0; MAX_OSC];
        for (i, byte) in data[..hex.len() / 2].iter_mut().enumerate() {
            *byte = u8::from_str_radix(&hex[2 * i..2 * i + 2], 16)
                .map_err(|_| "retour hexadécimal incorrect")?;
        }
        let packet = Packet::osc(&data[..hex.len() / 2]).ok_or("retour OSC incorrect")?;
        worker.feedback(packet)
    }

    pub fn command(&mut self, line: &str) -> Result<String> {
        let words = words(line)?;
        self.execute(&words).map_err(|error| {
            let verb = match words.get(1).copied() {
                Some(v @ ("STATUS" | "CONFIG" | "ARM" | "OFF" | "DROP" | "SEND")) => v,
                _ => return format!("SOCKET {error}"),
            };
            if verb == "STATUS" {
                if let Some(tag) = words.get(2).and_then(|s| number(s).ok()) {
                    return format!("SOCKET STATUS #{tag} {error}");
                }
            }
            format!("SOCKET {verb} {error}")
        })
    }

    fn execute(&mut self, words: &[&str]) -> Result<String> {
        let (verb, revision, args) = match words {
            ["SOCKET", "STATUS", tag] => return Ok(self.status(number(tag)?)),
            ["SOCKET", "OFF"] => {
                self.off();
                return Ok(format!("SOCKET OFF revision={}", self.revision));
            }
            ["SOCKET", verb, revision, args @ ..] => (*verb, number(revision)?, args),
            _ => return Err("commande incorrecte".into()),
        };
        if self.revision != revision {
            return Err("révision périmée".into());
        }
        let next = revision.checked_add(1).ok_or("révision épuisée")?;
        let slot = match (verb, args) {
            ("CONFIG", _) => {
                let cfg = Config::parse(args)?;
                self.configure(cfg)?;
                cfg.slot
            }
            ("ARM" | "OFF" | "DROP", [n]) => {
                let slot = index(n)?;
                match verb {
                    "ARM" => self.arm(slot, next)?,
                    "OFF" => self.detach(slot)?,
                    _ => {
                        let current = self.slots[slot].as_ref().ok_or("ligne absente")?;
                        if current.worker.is_some() {
                            return Err("couper cette ligne avant suppression".into());
                        }
                        self.slots[slot] = None;
                    }
                }
                slot
            }
            _ => return Err("commande incorrecte".into()),
        };
        self.revision = next;
        Ok(format!("SOCKET {verb} {} revision={next}", slot + 1))
    }
}
