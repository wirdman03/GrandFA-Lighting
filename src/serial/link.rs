//! DMX USB endpoints. The editor owns discovery and opens/closes devices.
//! The render thread exchanges one ready, unarmed endpoint at a time.
use super::{direct, Port};
use lanterne::{engine::Engine, usb_dmx};
use std::{collections::BTreeMap, io, sync::mpsc::SyncSender};

pub(crate) mod devices;
type Reply = Result<String, String>;

pub(crate) enum Action {
    Change(Box<Slot>, SyncSender<Box<Slot>>),
    Control(String),
    Last(SyncSender<super::Transmission>),
    Dark(SyncSender<()>),
}

struct Dark {
    frames: BTreeMap<u16, [u8; 512]>,
    sent: u64,
    good: u8,
    notify: Option<SyncSender<()>>,
}

#[derive(Default)]
pub(crate) struct Slot {
    dark: Option<Dark>,
    port: Port,
    direct: Option<direct::Output>,
    managed: bool,
    simulation: Option<Box<Memory>>,
    #[cfg(any(
        target_os = "macos",
        all(
            target_os = "linux",
            any(target_arch = "x86_64", target_arch = "aarch64")
        )
    ))]
    _settings: Option<super::tty::Guard>,
}

// Keep terminal inspection off the rendering thread. A weak reference
// targets the descriptor in use, never a path that could be replaced.
// It cannot keep a failed port open or delay a guard's restoration.
#[derive(Clone, Default)]
pub(crate) struct Preflight {
    #[cfg(windows)]
    survey: Option<super::windows::SurveyHandle>,
    #[cfg(not(windows))]
    torn: std::sync::Arc<std::sync::atomic::AtomicBool>,
    #[cfg(not(windows))]
    terminal: Option<std::sync::Weak<std::fs::File>>,
}
impl Preflight {
    /// Called only by a background worker holding the editor's exclusive survey.
    pub(crate) fn survey(
        &self,
        query: super::widget::Query,
        cancel: std::sync::Arc<std::sync::atomic::AtomicBool>,
    ) -> Result<super::widget::Reading, String> {
        #[cfg(windows)]
        {
            self.survey
                .as_ref()
                .ok_or("Sortie USB Pro indisponible.")?
                .query(query, cancel)
        }
        #[cfg(not(windows))]
        {
            use std::io::{Read, Write};
            use std::sync::atomic::{AtomicBool, Ordering};
            struct Wire<'a>(&'a std::fs::File, &'a AtomicBool);
            impl Read for Wire<'_> {
                fn read(&mut self, data: &mut [u8]) -> io::Result<usize> {
                    self.0.read(data)
                }
            }
            impl Write for Wire<'_> {
                fn write(&mut self, data: &[u8]) -> io::Result<usize> {
                    let n = self.0.write(data)?;
                    if n > 0 {
                        self.1.store(n < data.len(), Ordering::Release);
                    }
                    Ok(n)
                }
                fn flush(&mut self) -> io::Result<()> {
                    Ok(())
                }
            }
            let file = self
                .terminal
                .as_ref()
                .and_then(std::sync::Weak::upgrade)
                .ok_or("Sortie USB Pro indisponible.")?;
            self.check()?;
            let mut raw = Wire(&file, &self.torn);
            let report = query.execute(&mut raw, &cancel);
            self.check()?;
            report
        }
    }
    pub(crate) fn check(&self) -> Result<(), String> {
        #[cfg(not(windows))]
        if self.torn.load(std::sync::atomic::Ordering::Acquire) {
            return Err("Trame USB Pro incomplète, fermer et rouvrir le port.".into());
        }
        #[cfg(not(windows))]
        if let Some(port) = &self.terminal {
            let file = port.upgrade().ok_or("port USB absent ou hors service")?;
            super::check_mode(&file, false).map_err(|e| e.to_string())?;
        }
        Ok(())
    }
}

impl Slot {
    pub(crate) fn preflight(&self) -> Preflight {
        Preflight {
            #[cfg(windows)]
            survey: self.port.survey_handle(),
            #[cfg(not(windows))]
            torn: Default::default(),
            #[cfg(not(windows))]
            terminal: self.port.file.as_ref().map(std::sync::Arc::downgrade),
        }
    }

    pub(crate) fn startup() -> io::Result<Box<Self>> {
        Ok(Box::new(Self {
            port: Port::from_args()?,
            ..Self::default()
        }))
    }

    fn timed(line: Box<dyn direct::Line>, simulated: bool) -> io::Result<Box<Self>> {
        Ok(Box::new(Self {
            direct: Some(direct::Output::start(line, simulated)?),
            managed: true,
            ..Self::default()
        }))
    }

    pub(crate) fn simulated_direct() -> io::Result<Box<Self>> {
        Self::timed(Box::<direct::Loop>::default(), true)
    }

    // Called only after the retired slot has left the rendering thread.
    pub(crate) fn shutdown(&mut self) -> io::Result<()> {
        if let Some(port) = &mut self.direct {
            port.close()?;
        }
        Ok(())
    }

    pub(crate) fn simulated() -> Box<Self> {
        Box::new(Self {
            managed: true,
            simulation: Some(Box::default()),
            ..Self::default()
        })
    }

    // Capture a full packet on the render thread. This never recalls a show,
    // starts an output, or addresses a second USB endpoint. Until OFF, even
    // late render ticks may only send the frozen, darkened packet.
    fn snapshot(&self) -> Option<(u16, u64, [u8; 512])> {
        if let Some(sim) = &self.simulation {
            return Some((
                sim.universe?,
                sim.sent,
                sim.last.as_ref()?.1[5..517].try_into().ok()?,
            ));
        }
        let frame = self.port.last().ok()?;
        Some((
            frame.universe,
            frame.sent,
            frame.packet[5..517].try_into().ok()?,
        ))
    }

    fn dark(&mut self, engine: &Engine, notify: SyncSender<()>) -> Reply {
        if !self.managed || self.direct.is_some() || self.dark.is_some() {
            return Err("sortie USB Pro du pupitre requise".into());
        }
        let (universe, sent, mut data) = self.snapshot().ok_or(super::NO_FRAME)?;
        if !engine.usb_dark_frame(universe, &mut data) {
            return Err("aucun gradateur ni émetteur dans cet univers".into());
        }
        self.dark = Some(Dark {
            frames: BTreeMap::from([(universe, data)]),
            sent,
            good: 0,
            notify: Some(notify),
        });
        Ok("DARK".into())
    }

    pub(crate) fn change(
        self: &mut Box<Self>,
        engine: &Engine,
        action: Action,
        done: impl FnOnce(Reply) + Send + 'static,
    ) {
        match action {
            Action::Change(next, retire) => {
                self.off();
                let previous = std::mem::replace(self, next);
                // Sender and retire channel belong to the same synchronous
                // editor transaction. Retire handles and drivers off render.
                let _ = retire.try_send(previous);
                done(Ok("CHANGED".into()));
            }
            Action::Control(command) => self.forward(engine, &command, done),
            Action::Dark(ack) => done(self.dark(engine, ack)),
            Action::Last(send) => {
                // The editor owns the single empty mailbox and hex formatting.
                // Simulations and direct DMX do not have a USB Pro output port.
                let result = self.port.last().and_then(|frame| {
                    send.try_send(frame).map_err(|_| super::NO_FRAME)?;
                    Ok(String::new())
                });
                done(result.map_err(str::to_owned));
            }
        }
    }

    pub(crate) fn dispatch(
        &mut self,
        engine: &Engine,
        line: &str,
        done: impl FnOnce(Reply) + Send + 'static,
    ) {
        if self.managed
            && !matches!(
                line.split_whitespace().collect::<Vec<_>>().as_slice(),
                ["USB"] | ["USB", "STATUS"] | ["USB", "OFF"]
            )
        {
            done(Err(
                "utiliser USBLINK pour armer l’interface du pupitre".into()
            ));
            return;
        }
        self.forward(engine, line, done)
    }

    fn forward(&mut self, engine: &Engine, line: &str, done: impl FnOnce(Reply) + Send + 'static) {
        if line.split_ascii_whitespace().eq(["USB", "OFF"]) {
            self.dark = None;
        }
        if let Some(sim) = &mut self.simulation {
            done(sim.command(engine, line));
        } else if let Some(port) = &mut self.direct {
            port.dispatch(engine, line, done);
        } else {
            self.port.dispatch(engine, line, done);
        }
    }

    pub(crate) fn off(&mut self) {
        self.dark = None;
        if let Some(sim) = &mut self.simulation {
            sim.off();
        } else if let Some(port) = &mut self.direct {
            port.off();
        } else {
            self.port.off();
        }
    }

    pub(crate) fn capture(&mut self, engine: &mut Engine, ms: u64) {
        if self.simulation.is_none() && self.direct.is_none() {
            self.port.capture(engine, ms);
        }
    }

    pub(crate) fn submit(&mut self, frames: &BTreeMap<u16, [u8; 512]>, ms: u64) {
        let frames = self.dark.as_ref().map_or(frames, |dark| &dark.frames);
        if let Some(sim) = &mut self.simulation {
            sim.submit(frames);
        } else if let Some(port) = &mut self.direct {
            port.submit(frames);
        } else {
            self.port.submit(frames, ms);
        }
        if self.dark.as_ref().is_some_and(|d| d.notify.is_some()) {
            if let Some((u, sent, bytes)) = self.snapshot() {
                let dark = self.dark.as_mut().unwrap();
                if sent > dark.sent {
                    dark.sent = sent;
                    if dark.frames.get(&u) == Some(&bytes) {
                        dark.good += 1;
                    } else {
                        dark.good = 0;
                    }
                    if dark.good == 2 {
                        let _ = dark.notify.take().unwrap().try_send(());
                    }
                }
            }
        }
    }
}

#[derive(Default)]
struct Memory {
    universe: Option<u16>,
    sent: u64,
    last: Option<(std::time::Instant, [u8; usb_dmx::PACKET_BYTES])>,
}
impl Memory {
    fn off(&mut self) {
        self.universe = None;
        self.last = None;
    }
    fn submit(&mut self, frames: &BTreeMap<u16, [u8; 512]>) {
        let Some(universe) = self.universe else {
            return;
        };
        if let Some(frame) = frames.get(&universe) {
            let packet = usb_dmx::encode(frame);
            self.last = Some((std::time::Instant::now(), packet));
            self.sent = self.sent.saturating_add(1);
        } else {
            self.off();
        }
    }
    fn command(&mut self, engine: &Engine, line: &str) -> Reply {
        match line.split_whitespace().collect::<Vec<_>>().as_slice() {
            ["USB"] | ["USB", "STATUS"] => {}
            ["USB", "OFF"] => self.off(),
            ["USB", "ARM", "OUT", universe] if self.universe.is_none() => {
                let universe = super::number(universe, 32768)?;
                if !engine.has_universe(universe) {
                    return Err("univers sans appareil".into());
                }
                self.universe = Some(universe);
            }
            req @ (["USB", "SAMPLE"] | ["USB", "SAMPLE", "AGE"]) => {
                let (at, packet) = self
                    .last
                    .as_ref()
                    .ok_or("aucune trame simulée disponible")?;
                return Ok(super::sample_line(
                    "SAMPLE",
                    self.universe.unwrap_or_default(),
                    self.sent,
                    packet,
                    *at,
                    req.len() == 3,
                ));
            }
            _ => return Err("sortie simulée désarmée attendue".into()),
        }
        Ok(format!("USB STATUS mode=LAB armed={} source=0 universe={} fault=- sent={} dropped=0 blocked=0 received=0 applied=0 ignored=0 invalid=0",self.universe.is_some(),self.universe.unwrap_or_default(),self.sent))
    }
}
