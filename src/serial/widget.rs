//! ENTTEC DMX USB Pro (70304). The caller provides exclusive, bounded,
//! unbuffered reads and writes on a worker, never on the rendering thread.
use super::rdm;
use std::{
    io::{self, Read, Write},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};

type Result<T> = std::result::Result<T, String>;
const TOTAL: Duration = Duration::from_secs(120);
const STARTUP: Duration = Duration::from_millis(250);
const CONTROL: Duration = Duration::from_millis(500);
const TRANSACTION: Duration = Duration::from_millis(80);
const CLEANUP: Duration = Duration::from_millis(150);
const QUIET: Duration = Duration::from_millis(20);
const MIN_TURN: Duration = Duration::from_millis(10);
const AFTER_TIMEOUT: Duration = Duration::from_millis(4);
const MAX_DATA: usize = 600;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Query {
    Rdm,
    Widget,
}

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Reading {
    Rdm(rdm::Report),
    Widget {
        major: u8,
        minor: u8,
        break_time: u8,
        mab: u8,
        rate: u8,
    },
}

trait Clock {
    fn now(&self) -> Duration;
    fn idle(&self);
}

impl Clock for Instant {
    fn now(&self) -> Duration {
        self.elapsed()
    }

    fn idle(&self) {
        std::thread::sleep(Duration::from_millis(1));
    }
}

// No read_exact/write_all. In particular a VMIN=0 tty can report zero bytes
// many times between fragments. Both directions still have a hard deadline.
fn progress(result: io::Result<usize>, capacity: usize) -> Result<usize> {
    match result {
        Ok(n) if n <= capacity => Ok(n),
        Err(e)
            if matches!(
                e.kind(),
                io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted | io::ErrorKind::TimedOut
            ) =>
        {
            Ok(0)
        }
        _ => Err("Communication interrompue avec le DMX USB Pro.".into()),
    }
}

#[derive(Default)]
struct Incoming {
    partial: Vec<u8>,
    answer: Option<Vec<u8>>,
    timeout: bool,
    packets: usize,
}

impl Incoming {
    // Data can itself contain both delimiters. Never look for another header
    // inside an incomplete or rejected message.
    fn feed(&mut self, sent: u8, bytes: &[u8]) -> Result<()> {
        for &b in bytes {
            if self.partial.is_empty() && b != 0x7e {
                return Err("Début de message USB Pro invalide.".into());
            }
            self.partial.push(b);
            if self.partial.len() < 4 {
                continue;
            }
            let len = u16::from_le_bytes([self.partial[2], self.partial[3]]) as usize;
            if len > MAX_DATA {
                return Err("Message USB Pro trop long.".into());
            }
            if self.partial.len() == len + 5 {
                if b != 0xe7 {
                    return Err("Fin de message USB Pro invalide.".into());
                }
                self.accept(sent)?;
                self.partial.clear();
            }
        }
        Ok(())
    }

    fn accept(&mut self, sent: u8) -> Result<()> {
        self.packets += 1;
        let label = self.partial[1];
        let data = &self.partial[4..self.partial.len() - 1];
        if self.timeout || self.packets > 8 {
            return Err("Réponses USB Pro désordonnées ou trop nombreuses.".into());
        }
        match (sent, label) {
            (3, 3) | (10, 10) if self.packets == 1 => self.answer = Some(data.to_vec()),
            (7 | 11, 5) => {
                // A status error, truncated data or more than one reply cannot
                // identify a responder. Preserve activity as a collision.
                self.answer = Some(
                    if self.packets == 1 && (2..=514).contains(&data.len()) && data[0] == 0 {
                        data[1..].to_vec()
                    } else {
                        Vec::new()
                    },
                );
            }
            // Firmware 2.4 can terminate even a complete DUB reply with 12.
            (7 | 11, 12) if data.is_empty() => self.timeout = true,
            _ => return Err("Réponse USB Pro inattendue ou ambiguë.".into()),
        }
        Ok(())
    }
}

#[derive(Default)]
struct Branches {
    explicit_timeout: bool,
    answered: bool,
    missing: Option<[u8; 12]>,
    incomplete: bool,
}

impl Branches {
    fn record(&mut self, label: u8, packet: &[u8], reply: &Incoming) {
        self.explicit_timeout |= reply.timeout;
        if label == 11 {
            // Once the widget has signalled explicit receive timeouts, a
            // silent USB port cannot attest an empty subtree. Only a retry
            // on the same bounds can resolve the missing reply.
            let mut bounds = [0; 12];
            bounds.copy_from_slice(&packet[24..36]);
            self.incomplete |= self.missing.is_some_and(|prev| prev != bounds);
            self.answered |= reply.packets != 0;
            self.missing = (self.explicit_timeout && reply.packets == 0).then_some(bounds);
        }
    }
}

struct Session<'a, T, C> {
    port: &'a mut T,
    cancel: &'a AtomicBool,
    clock: C,
    until: Duration,
    torn: bool,
    last_rdm: Option<Duration>,
    branches: Branches,
}

impl<T: Read + Write, C: Clock> Session<'_, T, C> {
    fn active(&self) -> Result<Duration> {
        if self.cancel.load(Ordering::Acquire) {
            return Err("Recherche RDM annulée.".into());
        }
        let now = self.clock.now();
        if now >= self.until {
            return Err("Délai global de recherche RDM dépassé.".into());
        }
        Ok(now)
    }

    fn read(&mut self, out: &mut [u8]) -> Result<usize> {
        progress(self.port.read(out), out.len())
    }

    // Residue is discarded only before our first request. Once the dialogue
    // has started a stray packet is never allowed to answer the next request.
    fn settle(&mut self) -> Result<()> {
        let mut quiet = self.active()?;
        let limit = quiet + STARTUP;
        let mut count = 0;
        let mut buf = [0; 512];
        loop {
            let n = self.read(&mut buf)?;
            let now = self.active()?;
            count += n;
            if now >= limit || count > 8192 {
                return Err("Activité persistante sur le DMX USB Pro.".into());
            }
            if n != 0 {
                quiet = now;
            } else if now >= quiet + QUIET {
                return Ok(());
            } else {
                self.clock.idle();
            }
        }
    }

    fn send(&mut self, label: u8, packet: &[u8], limit: Duration, cleanup: bool) -> Result<()> {
        if self.torn {
            return Err("Écriture USB Pro incomplète, démutage impossible.".into());
        }
        let [lo, hi] = (packet.len() as u16).to_le_bytes();
        let mut message = vec![0x7e, label, lo, hi];
        message.extend_from_slice(packet);
        message.push(0xe7);
        let mut rest = &message[..];
        let mut clean = Ok(());
        while !rest.is_empty() {
            // Once started, finish this frame even when cancelled. Do not
            // splice a cleanup command into a short write after a hard error.
            if !self.torn && !cleanup {
                self.active()?;
            }
            if self.clock.now() >= limit {
                return Err("Délai d’écriture USB Pro dépassé.".into());
            }
            // A reply already present before the last byte leaves is stale.
            // Complete a partial write but never trust this transaction.
            if !cleanup && clean.is_ok() {
                match self.port.read(&mut [0]) {
                    Err(e) if e.kind() == io::ErrorKind::Interrupted => {
                        self.clock.idle();
                        continue;
                    }
                    value => {
                        clean = progress(value, 1).and_then(|n| {
                            if n == 0 {
                                Ok(())
                            } else {
                                Err("Réponse USB Pro tardive avant la fin de la demande.".into())
                            }
                        })
                    }
                }
                if !self.torn {
                    clean.as_ref().map_err(Clone::clone)?;
                    self.active()?;
                }
                if self.clock.now() >= limit {
                    return Err("Délai d’écriture USB Pro dépassé.".into());
                }
            }
            let n = progress(self.port.write(rest), rest.len())?;
            if n == 0 {
                self.clock.idle();
            } else {
                rest = &rest[n..];
                self.torn = !rest.is_empty();
            }
        }
        if matches!(label, 7 | 11) {
            self.last_rdm = Some(self.clock.now());
        }
        if self.clock.now() >= limit {
            return Err("Écriture USB Pro hors délai.".into());
        }
        clean
    }

    fn exchange(&mut self, label: u8, packet: &[u8]) -> Result<Option<Vec<u8>>> {
        let rdm = matches!(label, 7 | 11);
        let write_limit = self.active()? + TRANSACTION;
        let mut buf = [0; MAX_DATA + 5];
        self.send(label, packet, write_limit, false)?;
        let sent = self.active()?;
        let limit = sent + if rdm { TRANSACTION } else { CONTROL };
        let mut input = Incoming::default();
        let mut last = sent;
        loop {
            self.active()?;
            let n = self.read(&mut buf)?;
            let now = self.active()?;
            if now >= limit {
                if n != 0 || !input.partial.is_empty() || last != sent && now < last + QUIET {
                    return Err("Réponse USB Pro tardive ou incomplète.".into());
                }
                if !rdm {
                    return Err("Le DMX USB Pro n’a pas répondu à la lecture.".into());
                }
                break;
            }
            if n != 0 {
                input.feed(label, &buf[..n])?;
                last = now;
                continue;
            }
            let settle = if input.timeout { AFTER_TIMEOUT } else { QUIET };
            if input.packets != 0
                && input.partial.is_empty()
                && now >= last + settle
                && now >= sent + MIN_TURN
            {
                break;
            }
            self.clock.idle();
        }
        self.branches.record(label, packet, &input);
        if label == 7 && packet.get(20) == Some(&0x20) && input.timeout && input.answer.is_some() {
            // Unlike a discovery response, GET followed by 12 was reported
            // incomplete or unrecognizable by the widget. Force a fresh read.
            return Ok(Some(Vec::new()));
        }
        Ok(input.answer)
    }

    fn finish(&mut self, packet: &[u8]) -> Result<Option<Vec<u8>>> {
        let Some(prev) = self.last_rdm else {
            return Ok(None);
        };
        let limit = self.clock.now() + CLEANUP;
        // Allow the last responder to release the bus, even after cancellation.
        // This broadcast has no ACK. Give the widget time to send before close.
        while self.clock.now() < prev + QUIET {
            self.clock.idle();
        }
        self.send(7, packet, limit, true)?;
        let hold = (self.clock.now() + MIN_TURN).min(limit);
        while self.clock.now() < hold {
            self.clock.idle();
        }
        Ok(None)
    }

    fn parameters(&mut self) -> Result<[u8; 5]> {
        self.settle()?;
        self.exchange(3, &[0, 0])?
            .unwrap_or_default()
            .try_into()
            .map_err(|_| "Paramètres USB Pro incomplets ou ambigus.".into())
    }

    // ENTTEC 70304, Get Widget Parameters (label 3, no user bytes).
    // One request only. No serial-number query, DMX, RDM or EEPROM writes.
    fn inspect(&mut self) -> Result<Reading> {
        let [minor, major, break_time, mab, rate] = self.parameters()?;
        self.active()?;
        // BREAK and MAB are in 10.67 µs units. A configured rate of 0
        // requests the fastest available output, not a measured frame rate.
        if !(9..=127).contains(&break_time) || !(1..=127).contains(&mab) || rate > 40 {
            return Err("Temporisations ou cadence USB Pro hors limites.".into());
        }
        Ok(Reading::Widget {
            major,
            minor,
            break_time,
            mab,
            rate,
        })
    }

    fn run(&mut self) -> Result<rdm::Report> {
        let params = self.parameters()?;
        if params[1] != 2 {
            return Err(format!(
                "Firmware USB Pro {}.{} non contrôleur RDM (2.x requis).",
                params[1], params[0]
            ));
        }
        let serial = self.exchange(10, &[])?.unwrap_or_default();
        if serial.len() != 4 || serial.iter().any(|b| b >> 4 > 9 || b & 15 > 9) {
            return Err("Numéro de série BCD du DMX USB Pro absent ou invalide.".into());
        }
        let source = [0x45, 0x4e, serial[3], serial[2], serial[1], serial[0]];
        let mut first = true;
        let mut report = rdm::discover(source, |label, request| {
            if !first && label == 7 && request[21..23] == [0, 3] {
                return self.finish(request);
            }
            first = false;
            self.exchange(label, request)
        })?;
        self.active()?;
        report.firmware = Some((params[1], params[0]));
        // Some legacy firmware has no explicit receive timeout notification.
        // A totally silent port after identification cannot attest an empty bus.
        report.incomplete |=
            !self.branches.answered || self.branches.missing.is_some() || self.branches.incomplete;
        Ok(report)
    }
}

fn session<'a, T, C: Clock>(
    port: &'a mut T,
    cancel: &'a AtomicBool,
    clock: C,
) -> Session<'a, T, C> {
    let until = clock.now() + TOTAL;
    Session {
        port,
        cancel,
        clock,
        until,
        torn: false,
        last_rdm: None,
        branches: Branches::default(),
    }
}

impl Query {
    /// Run on an isolated worker. The caller must not buffer writes or block in
    /// Read/Write. No serial settings, DMX frames or firmware commands are sent.
    pub(super) fn execute<T: Read + Write>(
        self,
        port: &mut T,
        cancel: &AtomicBool,
    ) -> Result<Reading> {
        let mut connection = session(port, cancel, Instant::now());
        match self {
            Self::Widget => connection.inspect(),
            Self::Rdm => connection.run().map(Reading::Rdm),
        }
    }
}

#[cfg(test)]
#[path = "widget/tests.rs"]
pub(crate) mod tests;
