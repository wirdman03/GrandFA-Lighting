//! Optional render-thread timings. No payloads, identifiers, user strings,
//! locks, environmental reads or heap growth on the measured path.
use super::Phase;
use crate::control::Request;
use std::time::Instant;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[repr(u8)]
enum Kind {
    #[default]
    None = 0,
    Frame = 1,
    Restore = 2,
    Load = 3,
    Other = 10,
    Exec = 11,
    Status = 12,
    Stats = 13,
    Priority = 14,
    Playback = 15,
    Patch = 16,
    Program = 17,
    Guarded = 18,
    Queued = 19,
    Usb = 20,
    Dmx = 21,
    Midi = 22,
    Audio = 23,
    Map = 24,
    Calibration = 25,
    Recipes = 26,
    View = 27,
}

fn classify(req: &Request) -> Kind {
    match req {
        Request::Line(line) => match line.split_ascii_whitespace().next().unwrap_or_default() {
            "PLAYBACKS" | "ASSIGNLIST" | "GROUPPAGE" | "PRESETPLAN" | "PRESETPAGE" => Kind::View,
            "AISEQ" | "AICUES" | "FASTVIEW" => Kind::View,
            "REMOTE" if line.starts_with("REMOTE EDIT ") => Kind::Guarded,
            "REMOTE" if line.starts_with("REMOTE LIST ") => Kind::View,
            "EXEC" | "FASTEXEC" => Kind::Exec,
            "STATUS" => Kind::Status,
            "STATS" => Kind::Stats,
            "PRIORITY" => Kind::Priority,
            "AICONTROL" if line.split_ascii_whitespace().nth(3) == Some("PLAYBACK") => {
                Kind::Playback
            }
            "GO" | "NEXT" | "BACK" | "FAST" | "STOP" | "RELEASE" | "FADER" | "MASTER"
            | "HOLDSEQ" | "RATESEQ" => Kind::Playback,
            "PATCH" | "UNPATCH" | "PATCHSET" | "MOVESET" => Kind::Patch,
            "PTIMEVIEW" | "PPHASEVIEW" | "PSPEEDVIEW" | "PMEASUREVIEW" | "PSTEPVIEW"
            | "PCSTEPVIEW" => Kind::View,
            "TIMEVIEW" => Kind::View,
            "TIMEEDIT" => Kind::Guarded,
            "SELECT" | "SET" | "STORE" | "CLEAR" | "CREATEGROUPS" => Kind::Program,
            "MCEDIT" | "SCENEEDIT" | "MAPEDIT" | "CALIBEDIT" | "GRIDEDIT" | "PROGEDIT"
            | "REFEDIT" | "RECEDIT" | "PARTEDIT" | "ROUTEEDIT" | "ROUTEREARM" | "MIXEDIT"
            | "WINGEDIT" | "GROUPEDIT" => Kind::Guarded,
            "USB" => Kind::Usb,
            "OUTPUT" => Kind::Dmx,
            "DESKVIEW" | "SURFACE" | "ENCVIEW" | "SHEET" | "WING" | "POSES" | "RIG"
            | "UNIVERSES" => Kind::View,
            _ => Kind::Other,
        },
        Request::UsbLink(_) => Kind::Usb,
        Request::Replace { .. } | Request::Moment { .. } => Kind::Queued,
        Request::RecipeMerge { .. } => Kind::Recipes,
        Request::Universal { .. } | Request::Renumber { .. } => Kind::Guarded,
        Request::Calibration { .. } => Kind::Calibration,
        Request::MapLookup { .. } | Request::MapRename { .. } => Kind::Map,
        Request::Audio(_) => Kind::Audio,
        Request::MidiCue(_)
        | Request::MidiPlans(_)
        | Request::MidiRemap(_)
        | Request::MtcPosition(_) => Kind::Midi,
        Request::Quit => Kind::Other,
    }
}

#[cfg(target_os = "macos")]
fn cpu() -> u64 {
    super::round_robin::cpu()
}

#[cfg(not(target_os = "macos"))]
fn cpu() -> u64 {
    0
}

#[derive(Default, Clone, Copy)]
struct Entry {
    kind: Kind,
    begin: u128,
    end: u128,
    wall: u128,
    cpu: u64,
    parts: [u128; 5],
}

pub(crate) struct Span {
    start: Instant,
    kind: Kind,
    cpu: u64,
    marks: [u128; 4],
}

impl Span {
    fn open(start: Instant, kind: Kind) -> Self {
        Self {
            start,
            kind,
            cpu: if kind != Kind::None { cpu() } else { 0 },
            marks: [0; 4],
        }
    }
    pub(crate) fn replacement(&mut self, cold: bool) {
        if self.kind != Kind::None {
            self.kind = if cold { Kind::Load } else { Kind::Restore };
        }
    }
    /// Short request path. No cue launch or retirement. Equal stamps
    /// exclude both intervals, keeping any local reply in the last one.
    pub(crate) fn handled(&mut self) {
        if self.kind != Kind::None {
            self.marks[1..].fill(self.start.elapsed().as_micros());
        }
    }
    pub(crate) fn mark(&mut self, part: usize) {
        if self.kind != Kind::None {
            self.marks[part] = self.start.elapsed().as_micros();
        }
    }
    fn end(&self, epoch: Instant, now: Instant, cpu: u64) -> Entry {
        let [a, b, c, d] = self.marks;
        let wall = now.saturating_duration_since(self.start).as_micros();
        Entry {
            kind: self.kind,
            begin: self.start.saturating_duration_since(epoch).as_micros(),
            end: now.saturating_duration_since(epoch).as_micros(),
            wall,
            cpu: cpu.saturating_sub(self.cpu) / 1000,
            parts: [
                a,
                b.saturating_sub(a),
                c.saturating_sub(b),
                d.saturating_sub(c),
                wall.saturating_sub(d),
            ],
        }
    }
}

/// Only enabled for the private work trace. Allocate once before playback.
/// Retain whole incidents in chronological order without touching I/O.
#[derive(Clone, Copy, Default)]
struct Overrun {
    phase: Phase,
    at: u128,
    late: u128,
    skipped: u64,
    gate: super::GateDelay,
    wait: super::LastWait,
    task: Entry,
}

#[derive(Default)]
struct History {
    rows: super::archive::Archive<Overrun>,
}

impl History {
    fn push(&mut self, row: Overrun) {
        self.rows.push(row);
    }

    fn append(&self, output: &mut String) {
        use std::fmt::Write;
        let _ = write!(output, " trace_depth={}", super::archive::DEPTH);
        Self::write_page(output, self.rows.count, self.rows.latest());
    }

    fn write_page<'a>(
        output: &mut String,
        end: u64,
        rows: impl ExactSizeIterator<Item = &'a Overrun>,
    ) {
        use std::fmt::Write;
        let _ = write!(output, " stall_total={end} stall_count={}", rows.len());
        for (i, row) in rows.enumerate() {
            let task = row.task;
            let wait = row.wait;
            let _ = write!(
                output,
                concat!(
                    " stall{0}_at={1} stall{0}_late={2} stall{0}_skip={3} stall{0}_phase={4}",
                    " stall{0}_wake={5} stall{0}_wait={6} stall{0}_over={7} stall{0}_kind={8}",
                    " stall{0}_start={9} stall{0}_wall={10} stall{0}_cpu={11} stall{0}_end={12}",
                    " stall{0}_setup={13} stall{0}_input={14} stall{0}_play={15} stall{0}_render={16} stall{0}_send={17}",
                    " gate{0}_spacing={18} gate{0}_late={19}"
                ),
                i, row.at, row.late, row.skipped, row.phase as u8,
                wait.reason, wait.requested, wait.late, task.kind as u8,
                task.begin, task.wall, task.cpu, task.end,
                task.parts[0],task.parts[1],task.parts[2],task.parts[3],task.parts[4],
                row.gate.spacing.as_micros(),row.gate.late.as_micros()
            );
        }
    }
}

#[derive(Default)]
pub(crate) struct Work {
    history: Option<Box<History>>,
    enabled: bool,
    last: Entry,
    command: Entry,
    frame: Entry,
    preceding: Entry,
    gap: u128,
}

impl Work {
    pub(super) fn trace_page(&self, end: u64) -> Result<String, String> {
        let h = self.history.as_ref().ok_or("Mesure détaillée inactive")?;
        let mut out = format!("CADENCE TRACE version=1 end={end} total={}", h.rows.count);
        match h.rows.page(end)? {
            Some(rows) => History::write_page(&mut out, end, rows),
            None => out.push_str(" overwritten=1"),
        }
        Ok(out)
    }

    pub(crate) fn configured() -> Self {
        let enabled =
            std::env::var_os("LANTERNE_LAB_WORK").as_deref() == Some(std::ffi::OsStr::new("1"));
        Self {
            enabled,
            history: enabled.then(Box::default),
            ..Self::default()
        }
    }
    pub(crate) fn start_command(&self, req: &Request) -> Span {
        Span::open(
            Instant::now(),
            if self.enabled {
                classify(req)
            } else {
                Kind::None
            },
        )
    }
    pub(crate) fn start_frame(&self, now: Instant) -> Span {
        Span::open(
            now,
            if self.enabled {
                Kind::Frame
            } else {
                Kind::None
            },
        )
    }
    pub(crate) fn finish(&mut self, epoch: Instant, span: Span, phase: Phase, max: &mut u128) {
        let now = Instant::now();
        if !self.enabled {
            *max = (*max).max(now.saturating_duration_since(span.start).as_micros());
            return;
        }
        let entry = span.end(epoch, now, cpu());
        self.record(entry, phase, max);
    }
    fn record(&mut self, entry: Entry, phase: Phase, max: &mut u128) {
        self.last = entry;
        if entry.wall > *max {
            *max = entry.wall;
            if phase == Phase::Frame {
                self.frame = entry;
            } else {
                self.command = entry;
            }
        }
    }
    pub(super) fn peak(&mut self, phase: Phase, elapsed: u128) {
        if !self.enabled {
            return;
        }
        self.preceding = if phase == Phase::Wait {
            Entry::default()
        } else {
            self.last
        };
        self.gap = if self.preceding.kind == Kind::None {
            0
        } else {
            elapsed.saturating_sub(self.preceding.end)
        };
    }
    pub(super) fn overrun(
        &mut self,
        phase: Phase,
        elapsed: std::time::Duration,
        delay: std::time::Duration,
        wait: super::LastWait,
        gate: super::GateDelay,
    ) {
        if let Some(history) = &mut self.history {
            history.push(Overrun {
                phase,
                at: elapsed.as_micros(),
                late: delay.as_micros(),
                skipped: super::periods(delay),
                gate,
                wait: if phase == Phase::Wait {
                    wait
                } else {
                    super::LastWait::default()
                },
                task: if phase == Phase::Wait {
                    Entry::default()
                } else {
                    self.last
                },
            });
        }
    }
    pub(super) fn suffix(&self) -> String {
        if !self.enabled {
            return String::new();
        }
        let [setup, inputs, playback, render, send] = self.frame.parts;
        let mut output = format!(concat!(
            " work_trace=1 work_cpu={} max_command_kind={} max_command_start_us={} max_command_cpu_us={}",
            " max_frame_kind={} max_frame_start_us={} max_frame_cpu_us={} max_frame_setup_us={}",
            " max_frame_inputs_us={} max_frame_playback_us={} max_frame_render_us={} max_frame_send_us={}",
            " worst_work_kind={} worst_work_wall_us={} worst_work_cpu_us={} worst_work_gap_us={}"
        ), u8::from(cfg!(target_os="macos")), self.command.kind as u8, self.command.begin, self.command.cpu,
           self.frame.kind as u8, self.frame.begin, self.frame.cpu, setup, inputs, playback, render, send,
           self.preceding.kind as u8,self.preceding.wall,self.preceding.cpu,self.gap);
        use std::fmt::Write;
        let [route, apply, launch, retire, ack] = self.command.parts;
        let _ = write!(
            output,
            concat!(
                " command_parts=1 max_command_route_us={} max_command_apply_us={}",
                " max_command_launch_us={} max_command_retire_us={} max_command_ack_us={}"
            ),
            route, apply, launch, retire, ack
        );
        if let Some(history) = &self.history {
            history.append(&mut output);
        }
        output
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    #[test]
    fn no_raw_arguments_or_unknown_verbs_in_reports() {
        for (line, expected) in [
            ("EXEC 1 MOVE 48289", Kind::Exec),
            ("STATS", Kind::Stats),
            ("ASSIGNLIST 5 7 96", Kind::View),
            ("  PRIORITY 3 99", Kind::Priority),
            ("AICONTROL 47 90 PLAYBACK 65535 GO 68", Kind::Playback),
            ("AICONTROL 47 90 CLEAR", Kind::Other),
            ("donnée-confidentielle autre", Kind::Other),
            ("", Kind::Other),
        ] {
            let request = Request::Line(line.into());
            assert_eq!(classify(&request), expected);
            let mut work = Work {
                enabled: true,
                ..Work::default()
            };
            let epoch = Instant::now();
            let mut span = work.start_command(&request);
            span.start = epoch - Duration::from_millis(2);
            let mut maximum = 0;
            work.finish(epoch, span, Phase::Command, &mut maximum);
            assert!(maximum >= 2000);
            assert_eq!(work.command.kind, expected);
            let report = work.suffix();
            assert!(report.split_ascii_whitespace().all(|v| v
                .split_once('=')
                .is_some_and(|(_, n)| n.parse::<u128>().is_ok())));
            assert!(!report.contains("confidentielle"));
        }
    }

    #[test]
    fn command_counters_select_one_peak_and_fold_the_short_path() {
        let epoch = Instant::now();
        let start = epoch + Duration::from_micros(8);
        let span = Span {
            start,
            kind: Kind::Priority,
            cpu: 1000,
            marks: [12, 845, 849, 892],
        };
        let finish = start + Duration::from_micros(900);
        let measured = span.end(epoch, finish, 215000);
        assert_eq!(measured.parts, [12, 833, 4, 43, 8]);
        let mut trace = Work {
            enabled: true,
            ..Work::default()
        };
        let mut maximum = 0;
        trace.record(measured, Phase::Command, &mut maximum);
        let other = Span {
            start,
            kind: Kind::Stats,
            cpu: 0,
            marks: [19, 32, 44, 46],
        };
        trace.record(
            other.end(epoch, start + Duration::from_micros(91), 0),
            Phase::Command,
            &mut maximum,
        );
        let report = trace.suffix();
        assert!(report.contains("command_parts=1 max_command_route_us=12 max_command_apply_us=833 max_command_launch_us=4 max_command_retire_us=43 max_command_ack_us=8"),"{report}");
        assert_eq!(maximum, 900);
        assert_eq!(trace.command.kind, Kind::Priority);
        let mut short = trace.start_command(&Request::Line("FASTVIEW".into()));
        short.mark(0);
        short.handled();
        let part = short.end(epoch, Instant::now(), 0);
        assert_eq!((part.parts[2], part.parts[3]), (0, 0));
        assert_eq!(part.parts.iter().sum::<u128>(), part.wall);
        let mut idle = Work::default().start_command(&Request::Line("USB".into()));
        idle.mark(0);
        idle.handled();
        assert_eq!(idle.marks, [0; 4]);
    }

    #[test]
    fn each_mark_is_a_part_of_one_frame_and_cpu_is_independent() {
        let epoch = Instant::now();
        let at = epoch + Duration::from_micros(1700);
        let span = Span {
            start: at,
            kind: Kind::Restore,
            cpu: 230_000,
            marks: [91, 203, 1200, 27000],
        };
        let entry = span.end(epoch, at + Duration::from_micros(30_000), 3_380_000);
        assert_eq!(entry.parts, [91, 112, 997, 25800, 3000]);
        assert_eq!(entry.parts.iter().sum::<u128>(), entry.wall);
        assert_eq!((entry.cpu, entry.begin, entry.end), (3150, 1700, 31700));
        let mut work = Work {
            enabled: true,
            last: entry,
            ..Work::default()
        };
        work.peak(Phase::Frame, 52_000);
        assert_eq!((work.preceding.kind, work.gap), (Kind::Restore, 20_300));
        work.peak(Phase::Wait, 90_000);
        assert_eq!((work.preceding.kind, work.gap), (Kind::None, 0));
    }

    #[test]
    fn fallback_wait_has_its_own_wake_code_in_an_overrun() {
        use super::super::{Meter, Pacer, PERIOD};
        let mut clock = Pacer::new();
        clock.precise = false;
        let (tx, rx) = std::sync::mpsc::channel();
        tx.send(()).unwrap();
        clock
            .wait(&rx, Instant::now() + Duration::from_secs(10))
            .unwrap();
        let mut meter = Meter::default();
        meter.work.enabled = true;
        meter.work.history = Some(Box::default());
        meter.start_frame(PERIOD * 2, PERIOD, &clock);
        assert_eq!(meter.missed, [1, 0, 0]);
        let summary = meter.work.suffix();
        assert!(summary.contains(" stall0_phase=0 stall0_wake=6 "));
        assert!(summary.contains(" stall0_kind=0 "));
    }

    #[test]
    fn persisted_overruns_keep_the_spacing_of_their_own_deadline() {
        use super::super::{Meter, Pacer};
        let mut m = Meter::default();
        m.work.enabled = true;
        m.work.history = Some(Box::default());
        let clock = Pacer::new();
        for at in [0, 49_999_999, 75_000_000, 151_000_002] {
            m.next_frame(Duration::from_nanos(at), &clock);
        }
        let line = m.work.suffix();
        assert!(line.contains("stall0_at=75000 stall0_late=25000 stall0_skip=1 "));
        assert!(line.contains(" gate0_spacing=22999 gate0_late=2000 "));
        assert!(line.contains("stall1_at=151000 stall1_late=51000 stall1_skip=2 "));
        assert!(line.ends_with(" gate1_spacing=0 gate1_late=51000"));
        assert_eq!(m.gate_skipped, 2);
    }

    #[test]
    fn trace_and_standard_pages_recover_the_same_ordinals_without_rerecording() {
        use super::super::{Meter, Pacer, PERIOD};
        let mut m = Meter::default();
        m.work.enabled = true;
        m.work.history = Some(Box::default());
        let clock = Pacer::new();
        for i in 0..12 {
            m.next_frame(PERIOD * (2 * i + 1), &clock);
        }
        let a = m.read_cadence("CADENCE PAGE 4", [0; 4]).unwrap();
        let b = m.read_cadence("CADENCE TRACE 4", [0; 4]).unwrap();
        assert_eq!(a, "CADENCE PAGE version=1 end=4 total=12 recent=175000@25000@0@25000@2,125000@25000@0@25000@2,75000@25000@0@25000@2,25000@25000@0@25000@0");
        assert!(b.starts_with(
            "CADENCE TRACE version=1 end=4 total=12 stall_total=4 stall_count=4 stall0_at=25000 "
        ));
        assert!(b.contains(" stall3_at=175000 "));
        assert!(!b.contains(" stall4_"));
        assert!(m
            .work
            .suffix()
            .contains(" trace_depth=256 stall_total=12 stall_count=8 stall0_at=225000 "));
        for i in 12..257 {
            m.next_frame(PERIOD * (2 * i + 1), &clock);
        }
        let before = m.snapshot([0; 4]);
        for verb in ["PAGE", "TRACE"] {
            for cursor in ["0", "+1", "03", "999", "-1", "1 GO", "18446744073709551616"] {
                assert!(m
                    .read_cadence(&format!("CADENCE {verb} {cursor}"), [0; 4])
                    .is_err());
            }
        }
        assert!(m.read_cadence("CADENCE PAGE 8", [0; 4]).is_err());
        assert_eq!(
            m.read_cadence("CADENCE TRACE 8", [0; 4]).unwrap(),
            "CADENCE TRACE version=1 end=8 total=257 overwritten=1"
        );
        assert!(m
            .read_cadence("CADENCE PAGE 9", [0; 4])
            .unwrap()
            .ends_with("75000@25000@0@25000@2"));
        assert!(m
            .read_cadence("CADENCE TRACE 9", [0; 4])
            .unwrap()
            .contains(" stall0_at=75000 "));
        assert_eq!(before, m.read_cadence("CADENCE", [0; 4]).unwrap());
        m.work = Work::default();
        assert!(m.read_cadence("CADENCE TRACE 9", [0; 4]).is_err());
        assert!(m.read_cadence("CADENCE PAGE 9", [0; 4]).is_ok());
    }

    #[test]
    fn exact_deadlines_keep_complete_overruns_in_order_with_wraparound() {
        use super::super::{LastWait, Meter, Pacer, PERIOD};
        let mut meter = Meter::default();
        let mut clock = Pacer::new();
        meter.work.enabled = true;
        meter.work.history = Some(Box::default());
        let almost = PERIOD - Duration::from_nanos(1);
        meter.start_frame(almost, almost, &clock);
        assert!(meter
            .work
            .suffix()
            .ends_with(" stall_total=0 stall_count=0"));
        for i in 0..11 {
            clock.last_wait = LastWait {
                reason: 1,
                requested: 922,
                late: 25310,
            };
            let elapsed = Duration::from_secs(2 * i + 1);
            let late = PERIOD * (1 + i % 3) as u32 + Duration::from_nanos(999);
            let phase = [Phase::Wait, Phase::Frame, Phase::Command][i as usize % 3];
            meter.work.last = Entry {
                kind: if phase == Phase::Frame {
                    Kind::Frame
                } else {
                    Kind::Exec
                },
                begin: elapsed.as_micros() - 49,
                end: elapsed.as_micros() - 2,
                wall: 47,
                cpu: i,
                parts: [0, 0, 0, 0, 47],
            };
            meter.last = phase;
            meter.start_frame(elapsed, late, &clock);
        }
        assert_eq!(meter.missed, [4, 9, 8]);
        let summary = meter.work.suffix();
        assert!(summary.contains(" stall_total=11 stall_count=8 "));
        assert!(summary.contains("stall0_at=7000000 stall0_late=25000 stall0_skip=1 stall0_phase=0 stall0_wake=1 stall0_wait=922 stall0_over=25310 stall0_kind=0 stall0_start=0 stall0_wall=0 stall0_cpu=0 stall0_end=0"));
        assert!(summary.contains("stall1_at=9000000 stall1_late=50000 stall1_skip=2 stall1_phase=2 stall1_wake=0 stall1_wait=0 stall1_over=0 stall1_kind=1 stall1_start=8999951 stall1_wall=47 stall1_cpu=4 stall1_end=8999998"));
        assert!(
            summary.contains("stall2_at=11000000 stall2_late=75000 stall2_skip=3 stall2_phase=1")
        );
        assert!(summary.contains("stall7_at=21000000 stall7_late=50000 stall7_skip=2"));
        assert!(!summary.contains("stall8_"));
        let mut ordinary = Meter::default();
        ordinary.start_frame(PERIOD, PERIOD, &clock);
        assert_eq!(ordinary.missed, [1, 0, 0]);
        assert!(ordinary.work.history.is_none() && ordinary.work.suffix().is_empty());
    }

    #[test]
    fn counters_follow_the_wall_maximum_without_mixing_frames() {
        let epoch = Instant::now();
        let mut work = Work {
            enabled: true,
            ..Work::default()
        };
        let mut first = work.start_frame(epoch - Duration::from_millis(50));
        first.replacement(true);
        first.marks = [15, 100, 1100, 47000];
        let mut maximum = 0;
        work.record(
            first.end(epoch, epoch, first.cpu),
            Phase::Frame,
            &mut maximum,
        );
        assert_eq!(work.frame.kind, Kind::Load);
        let older = maximum;
        let mut second = work.start_frame(Instant::now());
        second.replacement(false);
        work.record(
            second.end(epoch, second.start + Duration::from_micros(300), second.cpu),
            Phase::Frame,
            &mut maximum,
        );
        assert_eq!(maximum, older);
        assert_eq!(work.frame.kind, Kind::Load);
        assert_eq!(work.last.kind, Kind::Restore);
        assert!(Work::default().suffix().is_empty());
    }
}
