//! MIDI 1.0 byte streams and musical clock. Keep one decoder and follower per
//! input port. The caller supplies monotonic microseconds and handles routing.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Event {
    /// Complete Note Off, Note On or CC 0..119 for the remote engine.
    Remote([u8; 3]),
    /// Complete F1 quarter frame, with timecode assembly left to TimeInputs.
    Quarter([u8; 2]),
    /// Validated MTC full frame including F0 and F7.
    Full([u8; 10]),
    /// Song Position Pointer, in groups of six clock pulses.
    Spp(u16),
    Clock,
    Start,
    Stop,
    Continue,
    ActiveSense,
    Reset,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Stats {
    pub bytes: u64,
    pub events: u64,
    pub ignored: u64,
    pub invalid: u64,
    pub overflow: u64,
}

#[derive(Default, Clone, Copy)]
enum Parser {
    #[default]
    Idle,
    // Ready for a new message using the previous channel status.
    Running(u8),
    // An explicit status, or the first data byte of a two-byte message.
    Data(u8, Option<u8>),
    Exclusive(usize),
    Discard,
}

#[derive(Default)]
pub struct Stream {
    parser: Parser,
    sysex: [u8; 10],
    stats: Stats,
}

impl Stream {
    pub fn stats(&self) -> Stats {
        self.stats
    }

    /// Disconnect or system reset. Keep cumulative diagnostic counters.
    pub fn reset(&mut self) {
        self.parser = Parser::Idle;
        self.sysex.fill(0);
    }

    /// A read boundary never ends a message. Interleaved real-time events
    /// are delivered immediately, including inside a bounded exclusive block.
    pub fn push(&mut self, byte: u8) -> Option<Event> {
        self.stats.bytes = self.stats.bytes.saturating_add(1);
        let event = match byte {
            0xf8 => Some(Event::Clock),
            0xfa => Some(Event::Start),
            0xfb => Some(Event::Continue),
            0xfc => Some(Event::Stop),
            0xfe => Some(Event::ActiveSense),
            0xff => {
                self.reset();
                Some(Event::Reset)
            }
            0xf9 | 0xfd => self.ignore(),
            0xf7 => self.end_exclusive(),
            0x80..=0xf6 => self.status(byte),
            _ => self.data(byte),
        };
        if event.is_some() {
            self.stats.events = self.stats.events.saturating_add(1);
        }
        event
    }

    fn ignore(&mut self) -> Option<Event> {
        self.stats.ignored = self.stats.ignored.saturating_add(1);
        None
    }

    fn invalid(&mut self) -> Option<Event> {
        self.stats.invalid = self.stats.invalid.saturating_add(1);
        None
    }

    fn status(&mut self, byte: u8) -> Option<Event> {
        if matches!(self.parser, Parser::Data(..) | Parser::Exclusive(_)) {
            self.invalid();
        }
        // Every non-real-time status cancels the former running status.
        self.parser = match byte {
            0xf0 => {
                self.sysex[0] = byte;
                Parser::Exclusive(1)
            }
            0xf4..=0xf6 => {
                self.ignore();
                Parser::Idle
            }
            _ => Parser::Data(byte, None),
        };
        None
    }

    fn data(&mut self, byte: u8) -> Option<Event> {
        let (status, first) = match self.parser {
            Parser::Idle => return self.invalid(),
            Parser::Discard => return None,
            Parser::Exclusive(n) => {
                // Reserve one byte for EOX. Discard excess data without ever
                // interpreting the tail as channel messages.
                if n == self.sysex.len() - 1 {
                    self.stats.overflow = self.stats.overflow.saturating_add(1);
                    self.parser = Parser::Discard;
                } else {
                    self.sysex[n] = byte;
                    self.parser = Parser::Exclusive(n + 1);
                }
                return None;
            }
            Parser::Running(status) => (status, None),
            Parser::Data(status, first) => (status, first),
        };
        let single = matches!(status, 0xc0..=0xdf | 0xf1 | 0xf3);
        if !single && first.is_none() {
            self.parser = Parser::Data(status, Some(byte));
            return None;
        }
        self.parser = if status < 0xf0 {
            Parser::Running(status)
        } else {
            Parser::Idle
        };
        match (status, first) {
            (0x80..=0x9f, Some(key)) | (0xb0..=0xbf, Some(key @ 0..=119)) => {
                Some(Event::Remote([status, key, byte]))
            }
            (0xf1, None) => Some(Event::Quarter([status, byte])),
            (0xf2, Some(low)) => Some(Event::Spp(u16::from(low) | (u16::from(byte) << 7))),
            _ => self.ignore(),
        }
    }

    fn end_exclusive(&mut self) -> Option<Event> {
        let n = match std::mem::take(&mut self.parser) {
            Parser::Exclusive(n) => n,
            Parser::Discard => return None,
            _ => return self.invalid(),
        };
        self.sysex[n] = 0xf7;
        match &self.sysex[..=n] {
            [0xf0, 0x7f, _, 1, 1, h, m, s, f, 0xf7] => {
                if crate::time_inputs::position(h >> 5, h & 31, *m, *s, *f).is_ok() {
                    Some(Event::Full(self.sysex))
                } else {
                    self.invalid()
                }
            }
            [0xf0, 0x7f, _, 1, 1, ..] | [0xf0, 0xf7] => self.invalid(),
            _ => self.ignore(),
        }
    }
}

pub const CLOCK_TIMEOUT_US: u64 = 250_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ClockChange {
    Start,
    Continue,
    Tick,
    Seek,
    Stop,
    Lost,
}
const MIN_INTERVAL_US: u64 = 2_000;
const PULSES: usize = 24;
const LOCK_INTERVALS: usize = 3;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum ClockMode {
    #[default]
    Stopped,
    Wait,
    Locked,
    Lost,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ClockState {
    pub mode: ClockMode,
    /// Cursor following the last accepted F8, on a 24-pulse quarter note.
    pub ticks: u64,
    /// Musical position on Lanterne's nominal 120 BPM grid.
    pub position_ms: u64,
    pub bpm_milli: Option<u32>,
    pub period_us: Option<u64>,
    pub last_us: Option<u64>,
}

#[derive(Default)]
pub struct Clock {
    mode: ClockMode,
    observed_us: u64,
    armed_us: u64,
    last_us: Option<u64>,
    ticks: u64,
    periods: [u64; PULSES],
    sum: u64,
    count: usize,
    index: usize,
}

impl Clock {
    /// Reset the complete follower when changing port or time origin.
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    fn active(&self) -> bool {
        matches!(self.mode, ClockMode::Wait | ClockMode::Locked)
    }

    fn advance(&mut self, now_us: u64) -> Result<(), String> {
        if now_us < self.observed_us {
            if self.active() {
                self.mode = ClockMode::Lost;
            }
            return Err("horloge MIDI régressive".into());
        }
        self.observed_us = now_us;
        if self.active() && now_us - self.last_us.unwrap_or(self.armed_us) >= CLOCK_TIMEOUT_US {
            self.mode = ClockMode::Lost;
        }
        Ok(())
    }

    fn pulse(&mut self, now_us: u64) -> Result<(), String> {
        if let Some(last) = self.last_us {
            let delta = now_us - last;
            if delta < MIN_INTERVAL_US {
                return Err("impulsions MIDI trop rapprochées".into());
            }
            // Sum the most recent quarter note. Every accepted interval is
            // shorter than CLOCK_TIMEOUT_US, so even the full sum fits in u64.
            self.sum = self.sum - self.periods[self.index] + delta;
            self.periods[self.index] = delta;
            self.index = (self.index + 1) % PULSES;
            self.count = (self.count + 1).min(PULSES);
            if self.count >= LOCK_INTERVALS {
                self.mode = ClockMode::Locked;
            }
        }
        self.last_us = Some(now_us);
        self.ticks = self.ticks.saturating_add(1);
        Ok(())
    }

    /// Only F8 advances playback. Start and Continue arm the next pulse, and
    /// duplicate transport commands cannot restart a running sequence.
    pub fn push(&mut self, event: Event, now_us: u64) -> Result<(), String> {
        self.advance(now_us)?;
        match event {
            Event::Start | Event::Continue if !self.active() => {
                let ticks = if event == Event::Start { 0 } else { self.ticks };
                *self = Self {
                    mode: ClockMode::Wait,
                    observed_us: now_us,
                    armed_us: now_us,
                    ticks,
                    ..Self::default()
                };
            }
            Event::Clock if self.active() => self.pulse(now_us)?,
            Event::Stop => self.mode = ClockMode::Stopped,
            Event::Spp(n) => {
                if n > 0x3fff {
                    return Err("position MIDI hors de 0..16383".into());
                }
                self.ticks = u64::from(n) * 6;
            }
            Event::Reset => {
                self.reset();
                self.observed_us = now_us;
            }
            _ => {}
        }
        Ok(())
    }

    /// Poll even in the absence of incoming messages. No implicit pulse
    /// interpolation, advance on stale data or automatic restart after loss.
    pub fn status(&mut self, now_us: u64) -> Result<ClockState, String> {
        self.advance(now_us)?;
        let count = self.count as u64;
        let (bpm_milli, period_us) = if self.mode == ClockMode::Locked {
            // Round once after computing the mean, including fractional-us
            // periods represented by alternating integer intervals.
            let bpm = (2_500_000_000 * count + self.sum / 2) / self.sum;
            let period = (self.sum + count / 2) / count;
            (Some(bpm as u32), Some(period))
        } else {
            (None, None)
        };
        Ok(ClockState {
            mode: self.mode,
            ticks: self.ticks,
            position_ms: (u128::from(self.ticks) * 500 / PULSES as u128).min(u128::from(u64::MAX))
                as u64,
            bpm_milli,
            period_us,
            last_us: self.last_us,
        })
    }
}
