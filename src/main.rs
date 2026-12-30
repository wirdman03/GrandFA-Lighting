mod bridge;
mod cadence;
mod changes;
mod cluster;
mod discovery;
#[cfg(unix)]
mod local;
#[cfg(windows)]
#[path = "local_windows.rs"]
mod local;
mod loopback;
mod replica;
mod sacn;
mod serial;
mod standby;
mod sync_meter;
mod telemetry;
mod transfer;
use changes::Measurements;
use std::{
    collections::BTreeMap,
    sync::{Arc, Mutex},
};
mod control;
mod mapper;
mod midi_driver;
mod midi_hub;
mod monitor;
#[cfg(all(test, target_os = "macos"))]
mod mtc_wait;
mod net_dmx;
use control::{input, Live, Request};
#[cfg(test)]
use std::time::Duration;
use std::{
    io::{self, Write},
    sync::mpsc,
    thread,
    time::Instant,
};
#[derive(Default)]
struct Events {
    serial: u64,
    queue_rejected: u64,
    active: BTreeMap<u16, Arc<u64>>,
    waiting: BTreeMap<u16, (u16, u64)>,
    meter: Measurements,
}
impl Events {
    fn enqueue(
        &mut self,
        tx: &mpsc::SyncSender<control::Trigger>,
        sid: u16,
        u: u16,
        cue: Option<u32>,
    ) {
        if let Some(target) = self.launch(sid, u, cue) {
            let id = target.id;
            if tx.try_send(target).is_err() {
                self.active.remove(&sid);
                self.waiting.remove(&sid);
                self.queue_rejected += 1;
                self.meter.miss(id)
            }
        }
    }
    fn launch(&mut self, sid: u16, u: u16, cue: Option<u32>) -> Option<control::Trigger> {
        if let Some((_, old)) = self.waiting.remove(&sid) {
            self.meter.miss(old)
        }
        self.active.remove(&sid);
        let n = cue?;
        self.serial += 1;
        self.active.insert(sid, Arc::new(self.serial));
        self.waiting.insert(sid, (u, self.serial));
        Some(control::Trigger {
            id: self.serial,
            cue: n,
            issued: Instant::now(),
            live: Arc::downgrade(&self.active[&sid]),
        })
    }
}
fn standard(
    editor: control::Editor,
    writer: mpsc::SyncSender<String>,
    lines: mpsc::Receiver<String>,
) -> mpsc::Receiver<()> {
    let (drained, finished) = mpsc::sync_channel(1);
    thread::spawn(move || {
        let mut stdout = io::stdout().lock();
        for line in lines {
            if writeln!(stdout, "{line}")
                .and_then(|_| stdout.flush())
                .is_err()
            {
                break;
            }
        }
        drop(stdout);
        let _ = drained.try_send(());
    });
    thread::spawn(move || input(editor, writer));
    finished
}
// Only the disposable rehearsal has a second lifetime signal. A real show
// must keep running without a desk. Here the parent keeps an empty pipe open
// across detach/reattach. EOF, an error or unexpected data all mean stop.
fn rehearsal_guard(sender: control::Channel, wake: cadence::Wake) -> io::Result<()> {
    thread::Builder::new()
        .name("rehearsal-owner".into())
        .spawn(move || {
            use io::Read;
            let _ = io::stdin().lock().read_exact(&mut [0]);
            let (reply, _answer) = mpsc::sync_channel(1);
            if sender.send((Request::Quit, reply)).is_ok() {
                wake.notify();
            }
        })?;
    Ok(())
}

fn main() -> io::Result<()> {
    // An information request must exit before starting any rendering, MIDI or
    // session thread. The ordinary stdin mode intentionally survives EOF.
    let mut args = std::env::args_os().skip(1);
    let first = args.next();
    if let Some(flag) = first.as_deref().and_then(|arg| arg.to_str()) {
        if matches!(flag, "--version" | "-V" | "--help" | "-h") {
            if args.next().is_some() {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "option d’information à utiliser seule",
                ));
            }
            let mut output = io::stdout().lock();
            writeln!(output, "lanterne {}", env!("CARGO_PKG_VERSION"))?;
            if matches!(flag, "--help" | "-h") {
                writeln!(
                    output,
                    "lanterne [--exit-on-eof]\n\
                     Le moteur lit ses commandes sur l’entrée standard.\n\
                     QUIT ferme la session. Sans --exit-on-eof, la lecture continue après EOF.\n\
                     --version  Afficher la version du moteur\n\
                     --help     Afficher cette aide"
                )?;
            }
            return Ok(());
        }
    }
    if first.as_deref() == Some(std::ffi::OsStr::new("--show-copy")) {
        return lanterne::storage::show_copy::cli();
    }
    if std::env::args().nth(1).as_deref() == Some("--journal-node") {
        return lanterne::journal_node::cli();
    }
    if std::env::args().nth(1).as_deref() == Some("--passive-snapshot") {
        return standby::helper();
    }
    let rehearsal = first.as_deref() == Some(std::ffi::OsStr::new("--local-rehearsal"));
    if rehearsal && (args.next().is_none_or(|key| key.is_empty()) || args.next().is_some()) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "identité seule attendue pour la répétition locale",
        ));
    }
    let remote = cluster::Remote::load(&std::env::args_os().skip(1).collect::<Vec<_>>())?;
    let mut port = serial::link::Slot::startup()?;
    let (out, lines) = mpsc::sync_channel::<String>(128);
    let (send, requests) = mpsc::sync_channel(8);
    // The CLI keeps a show playing after EOF. Only an explicitly owned
    // child should exit if its sole controlling process disappears.
    let _hold = (std::env::args_os().nth(1).as_deref()
        != Some(std::ffi::OsStr::new("--exit-on-eof")))
    .then(|| send.clone());
    let writer = out.clone();
    let mut events = Events::default();
    let mapper = Arc::new(Mutex::new(mapper::Mapper::default()));
    let mut clock = cadence::Pacer::new();
    let (bridge, mut outlet) = bridge::start();
    let (midi, mut listener) = midi_hub::start();
    let (network, mut ports) = net_dmx::start();
    let (sockets, mut channels) = telemetry::start();
    let mut instruments = midi_driver::Router::default();
    if rehearsal {
        rehearsal_guard(send.clone(), clock.wake())?;
    }
    let mut editor = control::Editor::new(
        send,
        clock.wake(),
        mapper.clone(),
        events.meter.clone(),
        control::Ports {
            bridge,
            midi,
            network,
            sockets,
        },
    );
    editor.configure_cluster(remote);
    editor.configure_usb(&port);
    #[cfg(any(unix, windows))]
    let (_endpoint, drained) =
        if rehearsal || std::env::args().nth(1).as_deref() == Some("--local-session") {
            let key = std::env::args()
                .nth(2)
                .ok_or_else(|| io::Error::other("identité de session absente"))?;
            (Some(local::start(&key, editor, lines)?), None)
        } else {
            (None, Some(standard(editor, writer, lines)))
        };
    #[cfg(not(any(unix, windows)))]
    let drained = Some(standard(editor, writer, lines));
    let (video_tx, video_rx) = mpsc::sync_channel::<control::Trigger>(64);
    let recorder = events.meter.clone();
    thread::spawn(move || {
        for target in video_rx {
            let _ = control::video(&mapper, &recorder, target);
        }
    });
    let mut timing = cadence::Meter::new();
    let mut s = Live::default();
    let mut pending = None;
    let mut seq = 1u8;
    let mut mirror = sacn::Mirror::new()?;
    let witness = monitor::Witness::start(out, events.meter.clone())?;
    let start = clock.activate_render();
    listener.mtc_epoch(start);
    let mut next = start;
    loop {
        let now = Instant::now();
        if now < next {
            timing.last = cadence::Phase::Wait;
            match clock.wait(&requests, next) {
                Ok((req, reply)) => {
                    let mut command = timing.work.start_command(&req);
                    timing.last = cadence::Phase::Command;
                    // Desk reads and local audition do not issue or consume any
                    // launch, video or MIDI receipt.
                    let line = match &req {
                        Request::Line(line) => Some(line.as_str()),
                        _ => None,
                    };
                    let verb = line.and_then(|s| s.split_whitespace().next());
                    command.mark(0);
                    if let (Some(line), Some("CADENCE")) = (line, verb) {
                        let report = timing.read_cadence(line, witness.local_counts());
                        command.handled();
                        let _ = reply.send((report, None));
                        timing.work.finish(
                            start,
                            command,
                            cadence::Phase::Command,
                            &mut timing.command,
                        );
                        continue;
                    }
                    if matches!(&req, Request::Universal { .. } | Request::Renumber { .. })
                        || matches!(
                            verb,
                            Some(
                                "SURFACE"
                                    | "SURFLAYER"
                                    | "ENCVIEW"
                                    | "PLAYBACKS"
                                    | "ASSIGNLIST"
                                    | "AISEQ"
                                    | "AICUES"
                                    | "AIGROUPS"
                                    | "AIFIXTURE"
                                    | "FASTVIEW"
                                    | "GROUPPAGE"
                                    | "GRIDVIEW"
                                    | "PRESETPLAN"
                                    | "PRESETPAGE"
                                    | "GROUPEDIT"
                                    | "CREATEGROUPS"
                                    | "PROGCLOCK"
                                    | "TIMEVIEW"
                                    | "TIMEEDIT"
                                    | "PTIMEVIEW"
                                    | "PPHASEVIEW"
                                    | "PSPEEDVIEW"
                                    | "PMEASUREVIEW"
                                    | "PSTEPVIEW"
                                    | "PCSTEPVIEW"
                                    | "ATVIEW"
                            )
                        )
                    {
                        let result = s.apply(req, start.elapsed().as_millis() as u64);
                        command.handled();
                        let _ = reply.send((result, None));
                        timing.work.finish(
                            start,
                            command,
                            cadence::Phase::Command,
                            &mut timing.command,
                        );
                        continue;
                    }
                    // Explicit MM commands target the internal simulator only.
                    let simulation = verb == Some("MM");
                    let result = match req {
                        Request::UsbLink(action) => {
                            port.change(&s.engine, action, move |result| {
                                let _ = reply.send((result, None));
                            });
                            command.handled();
                            timing.work.finish(
                                start,
                                command,
                                cadence::Phase::Command,
                                &mut timing.command,
                            );
                            continue;
                        }
                        Request::Line(line) if line.split_whitespace().next() == Some("USB") => {
                            port.dispatch(&s.engine, &line, move |result| {
                                let _ = reply.send((result, None));
                            });
                            command.handled();
                            timing.work.finish(
                                start,
                                command,
                                cadence::Phase::Command,
                                &mut timing.command,
                            );
                            continue;
                        }
                        Request::Line(line) if line.split_whitespace().next() == Some("OUTPUT") => {
                            mirror.command(&line)
                        }
                        Request::Line(line) if line.trim().eq_ignore_ascii_case("STATS") => {
                            Ok(format!(
                                "STATS {} {} {} video_queue_rejected={}",
                                witness.stats(),
                                timing.stats(&clock),
                                instruments.stats(),
                                events.queue_rejected
                            ))
                        }
                        request @ (Request::Replace { .. } | Request::Moment { .. }) => {
                            pending = Some((request, reply));
                            command.handled();
                            timing.work.finish(
                                start,
                                command,
                                cadence::Phase::Command,
                                &mut timing.command,
                            );
                            continue;
                        }
                        request @ (Request::Line(_)
                        | Request::Universal { .. }
                        | Request::Renumber { .. }
                        | Request::RecipeMerge { .. }
                        | Request::Calibration { .. }
                        | Request::MapRename { .. }
                        | Request::MapLookup { .. }
                        | Request::Audio(_)
                        | Request::MtcPosition(_)
                        | Request::MidiRemap(_)
                        | Request::MidiPlans(_)
                        | Request::MidiCue(_)) => {
                            s.apply(request, start.elapsed().as_millis() as u64)
                        }
                        Request::Quit => {
                            let _ = reply.send((Ok("QUIT".into()), None));
                            break;
                        }
                    };
                    command.mark(1);
                    let trigger = s.engine.take_launch().and_then(|(sid, u)| {
                        let cue = s.engine.take_mapper_cue();
                        if simulation {
                            outlet.launch(sid, None, None);
                        } else {
                            s.midi_cues.launch(&s.engine, sid, Instant::now());
                            outlet.launch(sid, cue, s.engine.active_edition(sid));
                        }
                        events.launch(sid, u, cue)
                    });
                    command.mark(2);
                    outlet.retire(&s.engine);
                    events.active.retain(|&sid, _| s.engine.playing(sid));
                    command.mark(3);
                    let _ = reply.send((result, trigger));
                    timing.work.finish(
                        start,
                        command,
                        cadence::Phase::Command,
                        &mut timing.command,
                    );
                }
                // Only reached by the dedicated --exit-on-eof transport.
                Err(mpsc::RecvTimeoutError::Disconnected) => break,
                Err(_) => {}
            }
            continue;
        }
        let mut frame_work = timing.work.start_frame(now);
        #[cfg(target_os = "macos")]
        clock.frame(now - start);
        next = start + timing.next_frame(now - start, &clock);
        let ms = (now - start).as_millis() as u64;
        if let Some((request, reply)) = pending.take() {
            let cold = matches!(request, Request::Replace { keep: false, .. });
            frame_work.replacement(cold);
            let result = s.apply(request, ms);
            if cold && result.is_ok() {
                port.off();
            }
            let _ = reply.send((result, None));
            timing.replace = timing.replace.max(now.elapsed().as_micros());
        }
        frame_work.mark(0);
        s.poll_line(start, now);
        port.capture(&mut s.engine, ms);
        ports.capture(now, |frame| {
            let at = frame.at.saturating_duration_since(start).as_millis() as u64;
            match frame.source {
                net_dmx::Source::ArtNet(source) => s.engine.receive_artnet(
                    source,
                    frame.universe,
                    frame.sequence,
                    frame.values(),
                    at,
                ),
                net_dmx::Source::Sacn(cid) => s.engine.receive_sacn(
                    cid,
                    frame.universe,
                    frame.sequence,
                    frame.priority,
                    (!frame.ended).then(|| frame.values()),
                    at,
                ),
            }
        });
        channels.capture(now, |signal| match signal {
            telemetry::Signal::Osc(source, packet) => {
                if s.engine.osc_input(source, packet, ms).is_err() {
                    return false;
                }
                if let Some((sid, u)) = s.engine.take_launch() {
                    let cue = s.engine.take_mapper_cue();
                    s.midi_cues.launch(&s.engine, sid, now);
                    outlet.launch(sid, cue, s.engine.active_edition(sid));
                    events.enqueue(&video_tx, sid, u, cue);
                }
                true
            }
            telemetry::Signal::Art {
                source,
                stream,
                position_ms,
                at,
            } => {
                let when = at.saturating_duration_since(start).as_millis() as u64;
                s.engine.art_reference(source, stream, position_ms, when)
            }
            telemetry::Signal::Release(source) => {
                s.engine.osc_release(source);
                true
            }
            telemetry::Signal::ResetTime(source) => {
                s.engine.art_time_off(source, ms);
                true
            }
        });
        instruments.poll(
            &mut listener,
            &mut s.engine,
            now,
            ms,
            |engine, sid, u, cue| {
                s.midi_cues.launch(engine, sid, now);
                outlet.launch(sid, cue, engine.active_edition(sid));
                events.enqueue(&video_tx, sid, u, cue);
            },
        );
        frame_work.mark(1);
        s.engine.drive_with(ms, |engine, sid, u, cue| {
            s.midi_cues.launch(engine, sid, now);
            outlet.launch(sid, cue, engine.active_edition(sid));
            events.enqueue(&video_tx, sid, u, cue);
        });
        listener.observe_mtc(&s.engine, ms);
        events.active.retain(|&sid, _| s.engine.playing(sid));
        outlet.retire(&s.engine);
        let mut tags = changes::Tags {
            active: events.active.values().map(|id| **id).collect(),
            ..Default::default()
        };
        for (sid, (u, id)) in std::mem::take(&mut events.waiting) {
            if s.engine.playing(sid) {
                tags.new.push(changes::Probe {
                    id,
                    universe: u,
                    slots: s.engine.playback_slots(sid, u),
                    start: ms,
                })
            } else {
                events.meter.miss(id)
            }
        }
        frame_work.mark(2);
        let frames = s.engine.frames(ms);
        frame_work.mark(3);
        port.submit(&frames, ms);
        mirror.submit(ms, &frames);
        ports.submit(now, &frames);
        witness.submit(ms, seq, frames, tags);
        seq = if seq == 255 { 1 } else { seq + 1 };
        timing
            .work
            .finish(start, frame_work, cadence::Phase::Frame, &mut timing.frame);
    }
    // Only wait after rendering stops. The editor and the witness own the last
    // senders. A pipe with an absent reader must not retain a closing engine.
    drop(witness);
    mirror.finish();
    if let Some(finished) = drained {
        let _ = finished.recv_timeout(std::time::Duration::from_millis(750));
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn discarded_and_late_video_never_trigger() {
        let mut e = Events::default();
        let peer = Mutex::new(mapper::Mapper::default());
        let old = e.launch(1, 1, Some(1)).unwrap();
        let mut expired = e.launch(1, 1, Some(2)).unwrap();
        assert!(control::video(&peer, &e.meter, old).is_err());
        expired.issued -= Duration::from_millis(101);
        assert!(control::video(&peer, &e.meter, expired).is_err());
        assert!(peer
            .lock()
            .unwrap()
            .command("MM STATUS")
            .unwrap()
            .contains("triggers=0 "));
    }

    #[test]
    fn full_queue_and_profile_replacement_retire_each_event_once() {
        let mut events = Events::default();
        let (tx, rx) = mpsc::sync_channel(64);
        let peer = Mutex::new(mapper::Mapper::default());
        for sid in 1..=128 {
            events.enqueue(&tx, sid, 1, Some(u32::from(sid)));
        }
        assert_eq!(events.queue_rejected, 64);
        assert_eq!(events.waiting.len(), 64);
        for cmd in ["MM PROFILE EMPTY", "MM PROFILE DEFAULT"] {
            peer.lock().unwrap().command(cmd).unwrap();
        }
        for target in rx.try_iter() {
            assert!(control::video(&peer, &events.meter, target).is_err());
        }
        assert!(peer
            .lock()
            .unwrap()
            .command("MM STATUS")
            .unwrap()
            .contains("triggers=0 "));
        for meter in [&events.meter.receipt, &events.meter.change] {
            assert!(meter
                .stats()
                .contains("matched=0 pending=0 missed=128 duplicates=0"));
        }
        let target = events.launch(129, 1, Some(1)).unwrap();
        assert!(control::video(&peer, &events.meter, target)
            .unwrap()
            .contains("triggers=1 "));
    }
}
