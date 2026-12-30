//! Decode isolated MTC messages and mono unsigned 8-bit LTC sample blocks.
//! All time values come from the caller. No ports, files or wall-clock reads.

const ASSEMBLY_MS: u64 = 250;
const MAX_SAMPLES: usize = 2000;
const QUARTER_GAP_MS: u64 = 50;

/// The transport may chase positions in either direction. SysEx is a locate.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Motion {
    #[default]
    Forward,
    Reverse,
    Locate,
}

type Reading = (u64, Motion);
type AudioReading = (u64, Motion, u64);

/// 24 hours of labels at 24 or 30 nominal frames/s without dropped
/// numbers, at the slower 1000/1001 playback speed.
pub const LONGEST_LTC_DAY_MS: u64 = 86_400 * 1001;

#[derive(Clone, Copy, PartialEq)]
enum Rate {
    Film, // 24000/1001
    F24,
    F25,
    Ntsc, // 30000/1001, with the numbering mode selected separately
    F30,
}

impl Rate {
    fn nominal(self) -> u64 {
        match self {
            Self::Film | Self::F24 => 24,
            Self::F25 => 25,
            Self::Ntsc | Self::F30 => 30,
        }
    }

    // Milliseconds per frame = scale / nominal, including fractional rates.
    fn scale(self) -> u64 {
        match self {
            Self::Film | Self::Ntsc => 1001,
            _ => 1000,
        }
    }

    fn day_frames(self, drop: bool) -> u64 {
        86_400 * self.nominal() - if drop { 2 * (1440 - 144) } else { 0 }
    }

    fn label(self, [h, m, s, f]: [u8; 4], drop: bool, lead: u64) -> Result<u64, String> {
        let rate = self.nominal();
        if h >= 24 || m >= 60 || s >= 60 || u64::from(f) >= rate {
            return Err("étiquette horaire hors plage".into());
        }
        let minutes = u64::from(h) * 60 + u64::from(m);
        let mut frame = (minutes * 60 + u64::from(s)) * rate + u64::from(f);
        let day = self.day_frames(drop);
        if drop {
            if m % 10 != 0 && s == 0 && f < 2 {
                return Err("numéro d'image omis en drop-frame".into());
            }
            frame -= 2 * (minutes - minutes / 10);
        }
        // Adjust in the frame domain before the single integer conversion.
        Ok(((frame + lead) % day) * self.scale() / rate)
    }
}

fn midi_rate(code: u8) -> Result<Rate, String> {
    match code {
        0 => Ok(Rate::F24),
        1 => Ok(Rate::F25),
        2 => Ok(Rate::Ntsc),
        3 => Ok(Rate::F30),
        _ => Err("cadence de timecode inconnue".into()),
    }
}

/// Shared numbering convention of ArtTimeCode and MIDI Full Frame.
pub(crate) fn position(code: u8, h: u8, m: u8, s: u8, f: u8) -> Result<u64, String> {
    midi_rate(code)?.label([h, m, s, f], code == 2, 0)
}

#[derive(Clone, Copy, Default)]
struct Quarters {
    // Last part that advanced the assembly. A repeated byte can confirm
    // the transport is alive without extending this group's lifetime.
    progress: u64,
    parts: [u8; 8],
    count: usize,
    reverse: bool,
}

impl Quarters {
    fn push(&mut self, data: u8, now: u64) -> Result<Option<Reading>, String> {
        let index = usize::from(data >> 4);
        let nibble = data & 15;
        if self.count > 0 {
            let expected = if self.reverse {
                7 - self.count
            } else {
                self.count
            };
            if index != expected {
                // Retransmission of the previous part, without extending the deadline.
                let previous = if self.reverse {
                    expected + 1
                } else {
                    expected - 1
                };
                if index == previous && self.parts[index] == nibble {
                    return Ok(None);
                }
                self.count = 0;
            }
        }
        if self.count == 0 {
            match index {
                0 => self.reverse = false,
                7 => self.reverse = true,
                _ => return Ok(None),
            }
        }
        self.progress = now;
        self.parts[index] = nibble;
        self.count += 1;
        if self.count != 8 {
            return Ok(None);
        }
        self.count = 0;
        // Ignore reserved bits. F1 0x starts the labelled frame even in reverse.
        let [fl, fh, sl, sh, ml, mh, hl, hh] = self.parts;
        let code = (hh >> 1) & 3;
        let fields = [
            hl | ((hh & 1) << 4),
            ml | ((mh & 3) << 4),
            sl | ((sh & 3) << 4),
            fl | ((fh & 1) << 4),
        ];
        let (motion, lead) = if self.reverse {
            (Motion::Reverse, 0)
        } else {
            (Motion::Forward, 2)
        };
        let ms = midi_rate(code)?.label(fields, code == 2, lead)?;
        Ok(Some((ms, motion)))
    }
}

#[derive(Clone, Copy, PartialEq)]
struct Format {
    rate: Rate,
    hz: u64,
}

impl Format {
    fn parse(fps: &str, samples: &str) -> Result<Self, String> {
        let rate = match fps {
            "23.976" => Rate::Film,
            "24" => Rate::F24,
            "25" => Rate::F25,
            "29.97" => Rate::Ntsc,
            "30" => Rate::F30,
            _ => return Err("cadence LTC attendue 23.976, 24, 25, 29.97 ou 30".into()),
        };
        let hz = match samples {
            "44100" => 44100,
            "48000" => 48000,
            _ => return Err("fréquence PCM attendue 44100 ou 48000 Hz".into()),
        };
        Ok(Self { rate, hz })
    }

    // 160 half-bit periods per frame. Allow two samples for edge detection
    // and integer sampling, checking both individual pulses and the whole word.
    fn fits(self, samples: u16, halves: u64) -> bool {
        let ticks = 160 * self.rate.nominal() * 1000;
        (u64::from(samples) * ticks).abs_diff(halves * self.hz * self.rate.scale()) <= 2 * ticks
    }

    fn label(self, data: u64) -> Result<(u64, u64), String> {
        // The high nibbles are user data. Flag positions vary by rate.
        let [fu, ft, su, st, mu, mt, hu, ht] = data.to_le_bytes();
        let bcd = |units: u8, tens: u8| {
            let digit = units & 15;
            if digit > 9 {
                return Err("chiffre BCD invalide en LTC");
            }
            Ok(digit + 10 * tens)
        };
        let fields = [
            bcd(hu, ht & 3)?,
            bcd(mu, mt & 7)?,
            bcd(su, st & 7)?,
            bcd(fu, ft & 3)?,
        ];
        let drop = self.rate.nominal() == 30 && ft & 4 != 0;
        if drop && self.rate != Rate::Ntsc {
            return Err("drapeau drop-frame incompatible avec la cadence LTC".into());
        }
        let day_ms = (self.rate.day_frames(drop) * self.rate.scale()).div_ceil(self.rate.nominal());
        Ok((self.rate.label(fields, drop, 0)?, day_ms))
    }
}

// A sliding window lets the receiver start anywhere in a stream, in either
// direction. Keep the duration of exactly the 80 bits under consideration.
#[derive(Clone, Copy)]
struct Word {
    bits: u128,
    widths: [u8; 80],
    cursor: usize,
    count: usize,
    total: u16,
}

impl Default for Word {
    fn default() -> Self {
        Self {
            bits: 0,
            widths: [0; 80],
            cursor: 0,
            count: 0,
            total: 0,
        }
    }
}

impl Word {
    fn push(&mut self, fmt: Format, bit: bool, width: u8) -> Option<Result<AudioReading, String>> {
        self.bits = (self.bits >> 1) | (u128::from(bit) << 79);
        if self.count == 80 {
            self.total -= u16::from(self.widths[self.cursor]);
        } else {
            self.count += 1;
        }
        self.widths[self.cursor] = width;
        self.cursor = (self.cursor + 1) % 80;
        self.total += u16::from(width);
        if self.count < 80 {
            return None;
        }
        const SYNC: u16 = 0xbffc; // bits 64..79, least significant first
        let (data, motion) = if (self.bits >> 64) as u16 == SYNC {
            (self.bits as u64, Motion::Forward)
        } else if self.bits as u16 == SYNC.reverse_bits() {
            ((self.bits.reverse_bits() >> 48) as u64, Motion::Reverse)
        } else {
            return None;
        };
        let valid_length = fmt.fits(self.total, 160);
        *self = Self::default();
        Some(if valid_length {
            fmt.label(data).map(|(ms, period)| (ms, motion, period))
        } else {
            Err("durée de trame LTC incompatible avec la cadence".into())
        })
    }
}

#[derive(Clone, Copy, Default)]
struct Audio {
    level: Option<bool>,
    span: u8,
    half: u8,
    initial: Option<usize>,
    widths: [u8; 8],
    word: Word,
}

impl Audio {
    fn sample(&mut self, fmt: Format, value: u8) -> Option<Result<AudioReading, String>> {
        // Hysteresis around unsigned silence. Only transitions carry data.
        let next = match value {
            0..=96 => Some(false),
            160..=255 => Some(true),
            _ => self.level,
        };
        if self.level == next {
            if self.span > 0 {
                self.span = self.span.saturating_add(1);
            }
            return None;
        }
        self.level.replace(next?)?;
        let span = std::mem::replace(&mut self.span, 1);
        if span == 0 {
            self.initial = Some(0);
            return None; // first measured edge
        }
        let half = std::mem::take(&mut self.half);
        if fmt.fits(span.into(), 1) {
            if let Some(count) = &mut self.initial {
                // Until a zero establishes the bit boundaries, the first edge
                // might have been a midpoint. A word can start with at most
                // three ones (BCD units) or one in reverse (sync word).
                if *count == self.widths.len() {
                    self.widths.copy_within(2.., 0);
                    *count -= 2;
                }
                self.widths[*count] = span;
                *count += 1;
                return None;
            }
            if half == 0 {
                self.half = span;
                return None;
            }
            if fmt.fits(u16::from(span) + u16::from(half), 2) {
                return self.word.push(fmt, true, half + span);
            }
        } else if fmt.fits(span.into(), 2) {
            if let Some(count) = self.initial.take() {
                // Pair backwards from this known boundary, dropping only a
                // possible half-cell at the start of acquisition.
                for pair in self.widths[count % 2..count].chunks_exact(2) {
                    let width = pair[0] + pair[1];
                    if fmt.fits(width.into(), 2) {
                        let _ = self.word.push(fmt, true, width);
                    } else {
                        self.word = Word::default();
                    }
                }
            } else if half != 0 {
                self.word = Word::default(); // missed edge in an aligned stream
            }
            return self.word.push(fmt, false, span);
        }
        self.initial = Some(0);
        self.word = Word::default();
        None
    }
}

fn unpack<'a>(hex: &str, buffer: &'a mut [u8]) -> Result<&'a [u8], String> {
    if hex.is_empty()
        || hex.len() > 2 * buffer.len()
        || hex.len() % 2 != 0
        || !hex.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err("bloc hexadécimal invalide ou trop long".into());
    }
    let data = &mut buffer[..hex.len() / 2];
    for (i, byte) in data.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).map_err(|_| "octet invalide")?;
    }
    Ok(data)
}

/// Transient state, transferred with the transport during undo/redo.
#[derive(Clone, Copy, Default)]
pub struct TimeInputs {
    quarters: Quarters,
    audio: Audio,
    format: Option<Format>,
    ltc_period_ms: u64,
    since: Option<u64>,
    last: u64,
    motion: Motion,
}

impl TimeInputs {
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    pub fn inherit(&mut self, old: &Self) {
        *self = *old;
    }

    pub fn motion(&self) -> Motion {
        self.motion
    }

    fn begin(&mut self, format: Option<Format>, now: u64) {
        // Do not combine parts from adjacent groups if an entire MTC cycle
        // vanished. The fastest supported cycle takes over 66 ms.
        let fresh_quarters = format.is_none()
            && (self.quarters.count == 0
                || now.saturating_sub(self.quarters.progress) >= QUARTER_GAP_MS);
        if self.format != format
            || fresh_quarters
            || now < self.last
            || self
                .since
                .is_none_or(|t| now.saturating_sub(t) >= ASSEMBLY_MS)
        {
            self.quarters = Quarters::default();
            self.audio = Audio::default();
            self.format = format;
            self.since = Some(now);
        }
        self.last = now;
    }

    pub fn mtc(&mut self, bytes: &[u8], now: u64) -> Result<Option<u64>, String> {
        let result = match bytes {
            [0xf1, data] if *data < 128 => {
                self.begin(None, now);
                self.quarters.push(*data, now)?
            }
            [0xf0, 0x7f, device, 1, 1, h, m, s, f, 0xf7] if *device < 128 => {
                let ms = position(h >> 5, h & 31, *m, *s, *f)?;
                self.reset();
                Some((ms, Motion::Locate))
            }
            _ => return Err("message MTC invalide".into()),
        };
        Ok(result.map(|(ms, motion)| {
            self.since = Some(now);
            self.motion = motion;
            ms
        }))
    }

    /// Accept the same unsigned mono PCM bytes from the command line or an
    /// explicitly selected input. Split at the caller, never buffer a show.
    pub fn ltc(
        &mut self,
        fps: &str,
        hz: &str,
        samples: &[u8],
        now: u64,
    ) -> Result<Option<u64>, String> {
        if samples.is_empty() || samples.len() > MAX_SAMPLES {
            return Err("bloc LTC attendu de 1 à 2 000 échantillons".into());
        }
        let fmt = Format::parse(fps, hz)?;
        self.begin(Some(fmt), now);
        let mut position = None;
        let mut error = None;
        for &sample in samples {
            match self.audio.sample(fmt, sample) {
                Some(Ok(reading)) => position = Some(reading),
                Some(Err(e)) => error = Some(e),
                None => {}
            }
        }
        if let (None, Some(e)) = (position, error) {
            return Err(e);
        }
        Ok(position.map(|(ms, motion, period)| {
            self.ltc_period_ms = period;
            self.since = Some(now);
            self.motion = motion;
            ms
        }))
    }

    /// Duration of a complete cycle of labels at the last decoded LTC rate,
    /// rounded up to a millisecond. Zero until the first valid audio word.
    pub fn ltc_period_ms(&self) -> u64 {
        self.ltc_period_ms
    }

    /// Pass complete readings and their motion to the timeline. Partial input
    /// never refreshes its holdover deadline or changes the reported motion.
    pub fn command(&mut self, words: &[&str], now: u64) -> Result<Option<u64>, String> {
        match words {
            ["TC", "MTC", hex] => self.mtc(unpack(hex, &mut [0; 10])?, now),
            ["TC", "LTC", fps, hz, hex] => {
                let mut block = [0; MAX_SAMPLES];
                self.ltc(fps, hz, unpack(hex, &mut block)?, now)
            }
            _ => Err("TC MTC hex ou TC LTC cadence fréquence hex".into()),
        }
    }
}
