//! ENTTEC DMX USB PRO 70304 API v1.44, standard start code only.
//! Pure framing. The caller owns the transport, deadlines and port direction.
use std::io::{self, ErrorKind, Write};
use std::time::Instant;

const START: u8 = 0x7e;
const END: u8 = 0xe7;
const INPUT: u8 = 5;
const OUTPUT: u8 = 6;
const MAX_PAYLOAD: usize = 600;
const OVERHEAD: usize = 5;
pub const PACKET_BYTES: usize = OVERHEAD + 1 + 512;

/// Label 6 carries one start code and the 512 bytes of one output port.
/// The logical universe number belongs to the routing table, not this packet.
pub fn encode(frame: &[u8; 512]) -> [u8; PACKET_BYTES] {
    let mut packet = [0; PACKET_BYTES];
    packet[..5].copy_from_slice(&[START, OUTPUT, 0x01, 0x02, 0x00]);
    packet[5..PACKET_BYTES - 1].copy_from_slice(frame);
    packet[PACKET_BYTES - 1] = END;
    packet
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct WriterStats {
    pub queued: u64,
    pub sent: u64,
    pub dropped: u64,
    pub bytes: u64,
    pub blocked: u64,
    pub interrupted: u64,
    pub errors: u64,
}

/// At most one partially written message plus the most recent waiting frame.
/// Keep the same transport from the first write through the final flush.
#[derive(Default)]
pub struct Writer {
    current: Option<[u8; PACKET_BYTES]>,
    next: Option<[u8; PACKET_BYTES]>,
    completed: Option<(Instant, [u8; PACKET_BYTES])>,
    offset: usize,
    failed: Option<ErrorKind>,
    stats: WriterStats,
}

impl Writer {
    pub fn stats(&self) -> WriterStats {
        self.stats
    }

    pub fn pending(&self) -> usize {
        usize::from(self.current.is_some()) + usize::from(self.next.is_some())
    }

    pub fn failed(&self) -> Option<ErrorKind> {
        self.failed
    }

    /// Last complete label-6 message accepted by this transport since reset.
    /// This is not an acknowledgement from the interface or any fixture.
    pub fn completed(&self) -> Option<&[u8; PACKET_BYTES]> {
        self.completed.as_ref().map(|(_, packet)| packet)
    }

    /// Timestamp the flush, not a subsequent read or a retry of publication.
    pub fn completed_with_time(&self) -> Option<(Instant, &[u8; PACKET_BYTES])> {
        self.completed.as_ref().map(|(at, packet)| (*at, packet))
    }

    /// Call only when discarding the old stream. A new connection never
    /// resumes an incomplete packet or sends a stale queued value.
    pub fn reset(&mut self) {
        self.stats.dropped = self.stats.dropped.saturating_add(self.pending() as u64);
        self.current = None;
        self.next = None;
        self.completed = None;
        self.failed = None;
        self.offset = 0;
    }

    /// Latest value wins until the first byte of a message has been written.
    /// A failed connection drops all submissions until reset.
    pub fn queue(&mut self, frame: &[u8; 512]) {
        self.stats.queued = self.stats.queued.saturating_add(1);
        let slot = if self.offset == 0 {
            &mut self.current
        } else {
            &mut self.next
        };
        if self.failed.is_some() || slot.replace(encode(frame)).is_some() {
            self.stats.dropped = self.stats.dropped.saturating_add(1);
        }
    }

    fn step(&mut self, output: &mut impl Write) -> io::Result<bool> {
        let Some(packet) = &self.current else {
            return Ok(true);
        };
        if self.offset == packet.len() {
            output.flush()?;
            self.stats.sent = self.stats.sent.saturating_add(1);
            self.completed = Some((Instant::now(), *packet));
            self.current = self.next.take();
            self.offset = 0;
            return Ok(self.current.is_none());
        }
        let remaining = &packet[self.offset..];
        let count = output.write(remaining)?;
        if count == 0 {
            return Err(ErrorKind::WriteZero.into());
        }
        if count > remaining.len() {
            return Err(ErrorKind::InvalidData.into());
        }
        self.offset += count;
        self.stats.bytes = self.stats.bytes.saturating_add(count as u64);
        Ok(false)
    }

    /// At most one write or flush. True means the queue has drained. On
    /// WouldBlock/Interrupted keep the offset and wait for the next opportunity.
    /// Other failures disarm this writer until reset on a fresh connection.
    pub fn pump(&mut self, output: &mut impl Write) -> io::Result<bool> {
        if let Some(kind) = self.failed {
            return Err(kind.into());
        }
        match self.step(output) {
            Err(e) if e.kind() == ErrorKind::WouldBlock => {
                self.stats.blocked = self.stats.blocked.saturating_add(1);
                Ok(false)
            }
            Err(e) if e.kind() == ErrorKind::Interrupted => {
                self.stats.interrupted = self.stats.interrupted.saturating_add(1);
                Ok(false)
            }
            Err(e) => {
                self.stats.errors = self.stats.errors.saturating_add(1);
                self.reset();
                self.failed = Some(e.kind());
                Err(e)
            }
            ok => ok,
        }
    }
}

/// Send one packet on a blocking writer with its own timeout. Bound the
/// number of operations, including interruptions. On any error discard the
/// stream because a prefix might already be visible. For resumable writes
/// use Writer::pump instead.
pub fn write_frame(output: &mut impl Write, frame: &[u8; 512]) -> io::Result<()> {
    const INTERRUPT_BUDGET: u64 = 8;
    let mut writer = Writer::default();
    writer.queue(frame);
    while !writer.pump(output)? {
        if writer.stats.blocked != 0 {
            return Err(ErrorKind::WouldBlock.into());
        }
        if writer.stats.interrupted > INTERRUPT_BUDGET {
            return Err(ErrorKind::Interrupted.into());
        }
    }
    Ok(())
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct DecoderStats {
    pub frames: u64,
    pub noise_bytes: u64,
    pub bad_length: u64,
    pub bad_end: u64,
    pub truncated: u64,
    pub other_labels: u64,
    pub bad_status: u64,
    pub other_start_codes: u64,
}

/// Bounded incremental decoder. A complete foreign packet, echo, RDM message
/// or corrupted-status packet is skipped as a unit, including any delimiters
/// or apparently valid messages inside its payload.
pub struct Decoder {
    buffer: [u8; MAX_PAYLOAD + OVERHEAD],
    used: usize,
    stats: DecoderStats,
}

impl Default for Decoder {
    fn default() -> Self {
        Self {
            buffer: [0; MAX_PAYLOAD + OVERHEAD],
            used: 0,
            stats: DecoderStats::default(),
        }
    }
}

impl Decoder {
    pub fn stats(&self) -> DecoderStats {
        self.stats
    }

    pub fn buffered(&self) -> usize {
        self.used
    }

    /// Discard a fragment on disconnect, without reporting a possible nested
    /// frame as a live update. Counters are cumulative across resets.
    pub fn reset(&mut self) {
        if self.used != 0 {
            self.stats.truncated = self.stats.truncated.saturating_add(1);
            self.used = 0;
        }
    }

    /// Deliver only status-zero label 5 packets with start code zero. The
    /// callback borrows the actual 0..=512 channel bytes, without padding.
    /// Returns the number of deliveries during this call.
    pub fn feed(&mut self, bytes: &[u8], mut receive: impl FnMut(&[u8])) -> usize {
        let mut delivered = 0;
        for &byte in bytes {
            // drain retains only a prefix shorter than its declared message.
            self.buffer[self.used] = byte;
            self.used += 1;
            delivered += self.drain(false, &mut receive);
        }
        delivered
    }

    /// An explicit end of stream allows resynchronization after a truncated
    /// header. Do not use this at a normal read boundary or for a disconnect
    /// where all pending data should be dropped.
    pub fn finish(&mut self, mut receive: impl FnMut(&[u8])) -> usize {
        self.drain(true, &mut receive)
    }

    fn drain(&mut self, end: bool, receive: &mut impl FnMut(&[u8])) -> usize {
        let mut delivered = 0;
        let mut consumed = 0;
        let stats = &mut self.stats;
        while consumed < self.used {
            let data = &self.buffer[consumed..self.used];
            // START is not a label of the supported 70304 protocol. In a
            // run of start markers only the last can begin this envelope.
            if data[0] != START || data.get(1) == Some(&START) {
                stats.noise_bytes = stats.noise_bytes.saturating_add(1);
                consumed += 1;
                continue;
            }
            // A short prefix may be incomplete even if it already contains
            // another start marker. Only the declared length fixes the end.
            let length =
                (data.len() >= 4).then(|| usize::from(u16::from_le_bytes([data[2], data[3]])));
            if length.is_some_and(|n| n > MAX_PAYLOAD) {
                stats.bad_length = stats.bad_length.saturating_add(1);
                consumed += 1;
                continue;
            }
            let Some(length) = length.filter(|&n| data.len() >= n + OVERHEAD) else {
                if !end {
                    break;
                }
                stats.truncated = stats.truncated.saturating_add(1);
                consumed += 1;
                continue;
            };
            let total = length + OVERHEAD;
            if data[total - 1] != END {
                stats.bad_end = stats.bad_end.saturating_add(1);
                // The next start may already be in the failed message,
                // including the very byte where the end marker was expected.
                consumed += 1;
                continue;
            }
            if data[1] != INPUT {
                stats.other_labels = stats.other_labels.saturating_add(1);
            } else if !(2..=514).contains(&length) {
                stats.bad_length = stats.bad_length.saturating_add(1);
            } else if data[4] != 0 {
                stats.bad_status = stats.bad_status.saturating_add(1);
            } else if data[5] != 0 {
                stats.other_start_codes = stats.other_start_codes.saturating_add(1);
            } else {
                receive(&data[6..total - 1]);
                stats.frames = stats.frames.saturating_add(1);
                delivered += 1;
            }
            consumed += total;
        }
        if consumed != 0 {
            self.buffer.copy_within(consumed..self.used, 0);
            self.used -= consumed;
        }
        delivered
    }
}
