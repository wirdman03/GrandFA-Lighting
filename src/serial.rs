//! One explicitly selected port. No automatic discovery or arming.
//! USB Pro and host-timed DMX use distinct profiles and framing.
mod direct;
pub(crate) mod link;
pub(crate) mod rdm;
#[cfg(any(
    target_os = "macos",
    all(
        target_os = "linux",
        any(target_arch = "x86_64", target_arch = "aarch64")
    )
))]
mod tty;
pub(crate) mod widget;
#[cfg(any(windows, test))]
mod windows;
#[cfg(not(windows))]
use lanterne::{
    engine::Engine,
    usb_dmx::{Decoder, Writer},
};
#[cfg(not(windows))]
use std::{
    collections::BTreeMap,
    fs::File,
    io::{self, Read},
};
#[cfg(windows)]
pub use windows::Port;

const NO_OUTPUT: &str = "sortie USB Pro OUT armée requise";
const NO_FRAME: &str = "aucune trame USB Pro disponible";
const FAULT: &str = "port USB absent ou hors service";

/// Preserve the original packet-only reply unless the reader requests AGE.
/// No wall-clock timestamps or host details cross the pipe.
pub(crate) fn sample_line(
    kind: &str,
    universe: u16,
    sent: u64,
    data: &[u8],
    completed_at: std::time::Instant,
    timed: bool,
) -> String {
    use std::fmt::Write;
    let mut answer = String::with_capacity(98 + data.len() * 2);
    let _ = write!(answer, "USB {kind} universe={universe} sent={sent}");
    if timed {
        let age = u64::try_from(completed_at.elapsed().as_millis()).unwrap_or(u64::MAX);
        let _ = write!(answer, " age_ms={age}");
    }
    answer.push_str(" packet=");
    for b in data {
        let _ = write!(answer, "{b:02X}");
    }
    answer
}

pub(crate) struct Transmission {
    pub universe: u16,
    pub sent: u64,
    pub completed_at: std::time::Instant,
    pub packet: [u8; lanterne::usb_dmx::PACKET_BYTES],
}

#[cfg(not(windows))]
#[derive(Default)]
pub struct Port {
    file: Option<std::sync::Arc<File>>,
    direction: Option<bool>,     // true for input
    mapping: Option<(u16, u16)>, // source, universe
    fault: Option<&'static str>,
    decoder: Decoder,
    writer: Writer,
    applied: u64,
    refused: u64,
    stalled: Option<u64>,
}
#[cfg(any(
    target_os = "macos",
    all(
        target_os = "linux",
        any(target_arch = "x86_64", target_arch = "aarch64")
    )
))]
fn terminal(path: &std::path::Path, input: bool) -> io::Result<File> {
    use std::{
        fs::OpenOptions,
        io::IsTerminal,
        os::unix::fs::{FileTypeExt, MetadataExt, OpenOptionsExt},
    };
    // O_NONBLOCK | O_NOCTTY | O_NOFOLLOW, fixed by the target ABI.
    #[cfg(target_os = "macos")]
    const FLAGS: i32 = 0x4 | 0x20000 | 0x100;
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    const FLAGS: i32 = 0x800 | 0x100 | 0x20000;
    // asm-generic and arm64 swap O_LARGEFILE and O_NOFOLLOW.
    #[cfg(all(target_os = "linux", target_arch = "aarch64"))]
    const FLAGS: i32 = 0x800 | 0x100 | 0x8000;
    if !path.starts_with("/dev") || path.canonicalize()? != path {
        return Err(io::Error::other("chemin direct du port série requis"));
    }
    let meta = path.symlink_metadata()?;
    if !meta.file_type().is_char_device() {
        return Err(io::Error::other(
            "ce port doit être un périphérique caractère",
        ));
    }
    let file = OpenOptions::new()
        .read(true)
        .write(!input)
        .custom_flags(FLAGS)
        .open(path)?;
    let opened = file.metadata()?;
    if !file.is_terminal() || opened.dev() != meta.dev() || opened.ino() != meta.ino() {
        return Err(io::Error::other("terminal série absent ou remplacé"));
    }
    Ok(file)
}
#[cfg(not(any(
    windows,
    target_os = "macos",
    all(
        target_os = "linux",
        any(target_arch = "x86_64", target_arch = "aarch64")
    )
)))]
fn terminal(_path: &std::path::Path, _input: bool) -> io::Result<File> {
    Err(io::Error::other(
        "transport série indisponible sur cette plateforme",
    ))
}
#[cfg(not(windows))]
fn check_mode(file: &File, opening: bool) -> io::Result<()> {
    #[cfg(any(
        target_os = "macos",
        all(
            target_os = "linux",
            any(target_arch = "x86_64", target_arch = "aarch64")
        )
    ))]
    {
        if opening {
            tty::claim(file)?;
        }
        tty::require_binary(file)
    }
    #[cfg(not(any(
        target_os = "macos",
        all(
            target_os = "linux",
            any(target_arch = "x86_64", target_arch = "aarch64")
        )
    )))]
    {
        let _ = (file, opening);
        Err(io::Error::other(
            "transport série indisponible sur cette plateforme",
        ))
    }
}

type Callback = Box<dyn FnOnce(Result<String, String>) + Send + 'static>;

// A queued or in-flight command must release the editor even if its worker
// exits, panics, or drops the channel without explicitly handling the order.
struct Ack(Option<Callback>);
impl Ack {
    fn finish(mut self, result: Result<String, String>) {
        if let Some(done) = self.0.take() {
            done(result)
        }
    }
}
impl Drop for Ack {
    fn drop(&mut self) {
        if let Some(done) = self.0.take() {
            let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                done(Err("traitement USB interrompu".into()))
            }));
        }
    }
}

fn number(token: &str, max: u16) -> Result<u16, String> {
    token
        .parse::<u16>()
        .ok()
        .filter(|n| *n != 0 && *n <= max)
        .ok_or("identifiant ou univers incorrect".into())
}
#[cfg(not(windows))]
impl Port {
    pub fn dispatch(
        &mut self,
        engine: &Engine,
        line: &str,
        done: impl FnOnce(Result<String, String>) + Send + 'static,
    ) {
        done(self.command(engine, line));
    }

    pub fn from_args() -> io::Result<Self> {
        let mut args = std::env::args_os().skip(1);
        let input = match args.next().as_deref().and_then(|s| s.to_str()) {
            Some("--dmx-pro-rx") => true,
            Some("--dmx-pro-tx") => false,
            _ => return Ok(Self::default()),
        };
        let name = args
            .next()
            .filter(|_| args.next().is_none())
            .ok_or_else(|| io::Error::other("un seul chemin de port attendu"))?;
        let file = terminal(std::path::Path::new(&name), input)?;
        check_mode(&file, true)?;
        Ok(Self {
            file: Some(file.into()),
            direction: Some(input),
            ..Default::default()
        })
    }
    fn status(&self) -> String {
        let mode = match self.direction {
            Some(true) => "IN",
            Some(false) => "OUT",
            None => "NONE",
        };
        let (src, u) = self.mapping.unwrap_or_default();
        let r = self.decoder.stats();
        let w = self.writer.stats();
        format!("USB STATUS mode={mode} armed={} source={src} universe={u} fault={} sent={} dropped={} blocked={} received={} applied={} ignored={} invalid={}",
            self.mapping.is_some(),self.fault.unwrap_or("-"),w.sent,w.dropped,w.blocked,r.frames,self.applied,self.refused,
            r.bad_length.saturating_add(r.bad_end).saturating_add(r.bad_status).saturating_add(r.other_start_codes).saturating_add(r.truncated))
    }
    fn fail(&mut self, why: &'static str) {
        self.mapping = None;
        self.writer.reset();
        self.decoder.reset();
        self.fault = Some(why);
        self.file = None;
    }
    fn last(&self) -> Result<Transmission, &'static str> {
        if self.fault.is_some() {
            return Err(FAULT);
        }
        let Some((0, universe)) = self.mapping else {
            return Err(NO_OUTPUT);
        };
        let (completed_at, packet) = self.writer.completed_with_time().ok_or(NO_FRAME)?;
        Ok(Transmission {
            universe,
            sent: self.writer.stats().sent,
            completed_at,
            packet: *packet,
        })
    }
    pub fn off(&mut self) {
        self.mapping = None;
        self.stalled = None;
        self.decoder.reset();
        if self.writer.pending() > 0 {
            // Never resume a partial old frame on a new show.
            self.fail("INTERRUPTED");
        } else {
            self.writer.reset();
        }
    }
    pub fn command(&mut self, engine: &Engine, line: &str) -> Result<String, String> {
        let words: Vec<_> = line.split_whitespace().collect();
        match words.as_slice() {
            ["USB"] | ["USB", "STATUS"] => (),
            ["USB", "OFF"] => self.off(),
            _ if self.file.is_none() => return Err("port USB absent ou hors service".into()),
            _ if self.mapping.is_some() => return Err("désarmer le port avec USB OFF".into()),
            ["USB", "ARM", "OUT", universe] if self.direction == Some(false) => {
                let u = number(universe, 32768)?;
                if !engine.has_universe(u) {
                    return Err("univers sans appareil".into());
                }
                self.mapping = Some((0, u));
            }
            ["USB", "ARM", "IN", source, universe] if self.direction == Some(true) => {
                let (src, u) = (number(source, 65535)?, number(universe, 32768)?);
                if !engine.usb_bound(src, u) {
                    return Err("route USB absente".into());
                }
                // Refuse to arm against an unbounded old backlog.
                let mut discard = [0; 4096];
                for _ in 0..8 {
                    match self.file.as_mut().unwrap().read(&mut discard) {
                        Err(e) if e.kind() == io::ErrorKind::WouldBlock => {
                            self.decoder.reset();
                            self.mapping = Some((src, u));
                            return Ok(self.status());
                        }
                        Ok(0) | Err(_) => {
                            self.fail("READ");
                            return Err("entrée USB interrompue".into());
                        }
                        Ok(_) => (),
                    }
                }
                return Err("port saturé, réessayer après vidage".into());
            }
            _ => return Err("direction ou arguments USB incompatibles".into()),
        }
        Ok(self.status())
    }
    pub fn capture(&mut self, engine: &mut Engine, ms: u64) {
        let Some((src, u)) = self.mapping else { return };
        if src == 0 {
            return;
        }
        if !engine.usb_bound(src, u) {
            self.off();
            return;
        }
        let mut buf = [0; 4096];
        for _ in 0..4 {
            match self.file.as_mut().unwrap().read(&mut buf) {
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Ok(0) | Err(_) => {
                    self.fail("READ");
                    break;
                }
                Ok(n) => {
                    self.decoder.feed(&buf[..n], |slots| {
                        if engine.receive_usb(src, u, slots, ms) > 0 {
                            self.applied = self.applied.saturating_add(1)
                        } else {
                            self.refused = self.refused.saturating_add(1)
                        }
                    });
                }
            }
        }
    }
    pub fn submit(&mut self, frames: &BTreeMap<u16, [u8; 512]>, ms: u64) {
        let Some((0, u)) = self.mapping else { return };
        let Some(frame) = frames.get(&u) else {
            self.off();
            return;
        };
        self.writer.queue(frame);
        for _ in 0..4 {
            let prev = self.writer.stats();
            match self.writer.pump(self.file.as_mut().unwrap()) {
                Err(_) => {
                    self.fail("WRITE");
                    return;
                }
                Ok(true) => {
                    self.stalled = None;
                    return;
                }
                Ok(false) if self.writer.stats().blocked > prev.blocked => break,
                _ => (),
            }
        }
        if ms.saturating_sub(*self.stalled.get_or_insert(ms)) >= 100 {
            self.fail("STALL")
        }
    }
}
