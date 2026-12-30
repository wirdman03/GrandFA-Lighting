//! Explicitly selected MIDI Clock output. The editor owns assignments, a
//! separate timing thread admits F8 and rendering only samples a small state.
//! No clock is started when opening an output, importing or reading a show.
use super::timer::Worker;
use super::{Control, Result, Signal};
use lanterne::{
    midi_native::ClockLease,
    midi_stream::{ClockChange, ClockMode, ClockState},
    sync_clock::{timeout_us, Clock, Mode},
};
use std::{
    sync::{Arc, Mutex, MutexGuard},
    time::{Duration, Instant},
};

type Cell = Arc<Mutex<Transport>>;

struct Transport {
    epoch: Instant,
    clock: Clock,
    route: Option<Route>,
    start_generation: u64,
}

// A new segment and OFF are control decisions, independent of whether
// the clock worker is in the middle of admitting its next pulse.
#[derive(Clone, Copy)]
pub(super) struct Origin {
    port: u16,
    start: u64,
    segment: u64,
    anchor: ClockState,
}

struct Route {
    port: u16,
    generation: u64,
    lease: ClockLease,
}

impl Transport {
    fn origin(&self) -> Option<Origin> {
        self.route.as_ref().map(|route| Origin {
            port: route.port,
            start: self.start_generation,
            segment: self.clock.generation(),
            anchor: self.clock.state(),
        })
    }
    fn now(&self) -> u64 {
        self.epoch.elapsed().as_micros().min(u64::MAX as u128) as u64
    }

    fn deadline(&self) -> Option<Instant> {
        self.epoch
            .checked_add(Duration::from_micros(self.clock.deadline_us()?))
    }

    fn stop(&mut self) {
        if let Some(route) = self.route.take() {
            route.lease.revoke();
        }
        self.clock.stop();
    }

    fn poll(&mut self, now: u64) {
        if self.clock.mode() != Mode::Running {
            return;
        }
        let Some(route) = &self.route else {
            self.clock.fail();
            return;
        };
        if !route.lease.valid() {
            self.clock.fail();
            return;
        }
        let (Some(due), Ok(limit)) = (self.deadline(), timeout_us(self.clock.bpm_milli())) else {
            self.clock.fail();
            return;
        };
        // poll itself records a late wake or a refused admission as LOST.
        let _ = self.clock.poll(now, |_| {
            route.lease.pulse(due, Duration::from_micros(limit)).is_ok()
        });
    }

    fn report(&self) -> String {
        let port = match &self.route {
            None => "port=- lease=-".to_owned(),
            Some(r) => format!("port={} lease={}", r.port, r.generation),
        };
        format!("{port} {}", self.clock.status().report())
    }
}

pub(super) struct ControlClock {
    shared: Cell,
    worker: Option<Worker>,
}

pub(super) struct Reader {
    shared: Cell,
    start: u64,
    segment: u64,
    tick: u64,
    lost: bool,
}

pub(super) fn pair() -> (ControlClock, Reader) {
    let shared = Arc::new(Mutex::new(Transport {
        epoch: Instant::now(),
        clock: Clock::default(),
        route: None,
        start_generation: 0,
    }));
    (
        ControlClock {
            shared: shared.clone(),
            worker: None,
        },
        Reader {
            shared,
            start: 0,
            segment: 0,
            tick: 0,
            lost: false,
        },
    )
}

impl Drop for ControlClock {
    fn drop(&mut self) {
        self.lock().stop();
        if let Some(worker) = self.worker.take() {
            worker.finish();
        }
    }
}

impl ControlClock {
    fn lock(&self) -> MutexGuard<'_, Transport> {
        self.shared.lock().unwrap_or_else(|poison| {
            let mut transport = poison.into_inner();
            transport.clock.fail();
            transport
        })
    }

    fn notify(&self) {
        if let Some(worker) = &self.worker {
            worker.kick();
        }
    }

    pub(super) fn port(&self) -> Option<u16> {
        self.lock().route.as_ref().map(|r| r.port)
    }
}

impl Reader {
    // Called only under the input batch guard, which orders OFF, a new
    // transport and any physical master replacement against this snapshot.
    pub(super) fn read(&mut self, origin: Option<Origin>, signals: &mut Vec<Signal>) {
        let Some(origin) = origin else {
            if self.start != 0 {
                signals.push(Signal::ResetTime);
                self.start = 0;
            }
            return;
        };
        let n = origin.port;
        let fresh = self.start != origin.start;
        if self.segment != origin.segment || fresh {
            self.start = origin.start;
            self.segment = origin.segment;
            self.lost = false;
            if fresh {
                self.tick = 0;
            }
            let change = if fresh {
                ClockChange::Start
            } else {
                ClockChange::Continue
            };
            let anchor = if fresh {
                ClockState {
                    mode: ClockMode::Wait,
                    ..Default::default()
                }
            } else {
                origin.anchor
            };
            signals.push(Signal::Clock(n, anchor, change));
        }
        // Ticks can be sampled at the next render while the worker is
        // busy. Never defer the ordered Start, Continue or ResetTime above.
        let Ok(t) = self.shared.try_lock() else {
            return;
        };
        let mut state = t.clock.state();
        if state.ticks > self.tick {
            // A break can arrive between two render passes. Deliver the last
            // admitted tick before reporting the hold, never invent a pulse.
            if state.mode == ClockMode::Lost {
                state.mode = ClockMode::Locked;
                state.bpm_milli = Some(t.clock.bpm_milli());
            }
            self.tick = state.ticks;
            signals.push(Signal::Clock(n, state, ClockChange::Tick));
        } else if !self.lost && t.clock.mode() == Mode::Lost {
            self.lost = true;
            signals.push(Signal::Clock(n, state, ClockChange::Lost));
        }
    }
}

impl Control {
    pub fn conducting(&self) -> bool {
        self.music.port().is_some()
    }
    pub fn has_master(&self) -> bool {
        self.conducting() || self.master().is_some() || self.mtc.port().is_some()
    }
    pub fn stop_clock(&self) {
        if !self.conducting() {
            return;
        }
        let mut slots = self.locked();
        self.music.lock().stop();
        slots.tempo = None;
        self.music.notify();
    }

    fn issue_clock(&self, port: u16, generation: u64) -> Result<Route> {
        let (key, output) = self.reservable(port, generation)?;
        if self
            .locked()
            .iter()
            .flatten()
            .any(|s| s.device.is_some() && s.id.as_ref() == key)
        {
            return Err("sortie de tempo identique à une entrée MIDI active".into());
        }
        Ok(Route {
            port,
            generation,
            lease: output.clock_lease()?,
        })
    }

    fn clock_start(&mut self, port: u16, generation: u64, bpm: u32) -> Result<()> {
        if self.has_master() {
            return Err("maître MIDI déjà actif".into());
        }
        timeout_us(bpm).map_err(|e| e.to_string())?;
        let route = self.issue_clock(port, generation)?;
        if self.music.worker.is_none() {
            self.music.worker = Some(Worker::spawn(
                "lanterne-midi-clock",
                self.music.shared.clone(),
                |t| {
                    t.poll(t.now());
                    t.deadline()
                },
            )?);
        }
        let mut slots = self.locked();
        let mut t = self.music.lock();
        let now = t.now();
        t.clock.start(bpm, now).map_err(|e| e.to_string())?;
        t.start_generation = t.clock.generation();
        t.route = Some(route);
        slots.tempo = t.origin();
        Ok(())
    }

    fn clock_resume(&mut self) -> Result<()> {
        let replacement = {
            let t = self.music.lock();
            let route = t.route.as_ref().ok_or("horloge arrêtée")?;
            if t.clock.mode() != Mode::Lost {
                return Err("reprise réservée à une perte d’horloge".into());
            }
            (!route.lease.valid()).then_some((route.port, route.generation))
        };
        let new_route = replacement
            .map(|(n, g)| self.issue_clock(n, g))
            .transpose()?;
        let mut slots = self.locked();
        let mut t = self.music.lock();
        let now = t.now();
        t.clock.resume(now).map_err(|e| e.to_string())?;
        if let Some(route) = new_route {
            t.route = Some(route);
        }
        slots.tempo = t.origin();
        Ok(())
    }

    fn expect_segment(&self, raw: &str) -> Result<()> {
        let expected = positive(raw)?;
        if self.music.lock().clock.generation() != expected {
            return Err("génération d’horloge périmée".into());
        }
        Ok(())
    }

    fn clock_execute(&mut self, fields: &[&str]) -> Result<()> {
        if matches!(fields.get(1).copied(), Some("START" | "RESUME")) && self.mtc.retiring(None) {
            return Err("retrait MTC en cours".into());
        }
        match fields {
            ["MCLOCK", "STATUS", tag] => {
                positive(tag)?;
                return Ok(());
            }
            ["MCLOCK", "START", port, lease, bpm] => {
                let n = positive(port)?
                    .try_into()
                    .map_err(|_| "port MIDI invalide")?;
                self.clock_start(n, positive(lease)?, tempo(bpm)?)?;
            }
            ["MCLOCK", "TEMPO", generation, raw] => {
                self.expect_segment(generation)?;
                let bpm = tempo(raw)?;
                let mut t = self.music.lock();
                let now = t.now();
                t.poll(now);
                t.clock.tempo(bpm, now).map_err(|e| e.to_string())?;
            }
            ["MCLOCK", "RESUME", generation] => {
                self.expect_segment(generation)?;
                self.clock_resume()?;
            }
            ["MCLOCK", "OFF", generation] => {
                self.expect_segment(generation)?;
                self.stop_clock();
            }
            ["MCLOCK", "OFF"] => self.stop_clock(),
            _ => return Err("syntaxe incorrecte".into()),
        }
        self.music.notify();
        Ok(())
    }

    pub fn clock_command(&mut self, line: &str) -> Result<String> {
        if line.len() > 128 || !line.bytes().all(|b| b == b' ' || b.is_ascii_graphic()) {
            return Err("MCLOCK ligne incorrecte".into());
        }
        let fields: Vec<_> = line.split_ascii_whitespace().collect();
        let prefix = match fields.get(1).copied() {
            Some("STATUS") => {
                let tag = fields
                    .get(2)
                    .and_then(|s| positive(s).ok())
                    .unwrap_or_default();
                format!("MCLOCK STATUS #{tag}")
            }
            Some(v @ ("START" | "TEMPO" | "RESUME" | "OFF")) => format!("MCLOCK {v}"),
            _ => return Err("MCLOCK commande inconnue".into()),
        };
        self.clock_execute(&fields)
            .map_err(|e| format!("{prefix} {e}"))?;
        Ok(format!("{prefix} {}", self.music.lock().report()))
    }
}

fn positive(raw: &str) -> Result<u64> {
    if raw.len() <= 20 && raw.bytes().all(|b| b.is_ascii_digit()) {
        if let Ok(n @ 1..) = raw.parse() {
            return Ok(n);
        }
    }
    Err("entier positif attendu".into())
}

fn tempo(raw: &str) -> Result<u32> {
    let bpm = positive(raw)?.try_into().map_err(|_| "tempo incorrect")?;
    timeout_us(bpm).map_err(|e| e.to_string())?;
    Ok(bpm)
}

#[cfg(test)]
#[path = "tempo_tests.rs"]
mod checks;
