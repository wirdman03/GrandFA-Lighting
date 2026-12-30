use super::*;
use std::{cell::Cell, collections::VecDeque, rc::Rc, sync::Arc};

const PID: [u8; 6] = [0x12, 0x34, 1, 2, 3, 4];

fn survey_with<T: Read + Write>(
    port: &mut T,
    cancel: &AtomicBool,
    time: Time,
) -> Result<rdm::Report> {
    session(port, cancel, time).run()
}

#[derive(Clone, Default)]
struct Time(Rc<Cell<Duration>>);
impl Clock for Time {
    fn now(&self) -> Duration {
        self.0.get()
    }
    fn idle(&self) {
        self.step(1)
    }
}
impl Time {
    fn step(&self, ms: u64) {
        self.0.set(self.now() + Duration::from_millis(ms));
    }
}

fn frame(label: u8, payload: &[u8]) -> Vec<u8> {
    let n = payload.len();
    let mut message = vec![0x7e, label, n as u8, (n >> 8) as u8];
    message.extend(payload);
    message.push(0xe7);
    message
}

fn ack(request: &[u8], data: &[u8]) -> Vec<u8> {
    let mut r = vec![0xcc, 1, (24 + data.len()) as u8];
    r.extend_from_slice(&request[9..15]);
    r.extend(PID);
    r.extend([
        request[15],
        0,
        0,
        0,
        0,
        request[20] + 1,
        0,
        request[22],
        data.len() as u8,
    ]);
    r.extend(data);
    let sum: u16 = r.iter().map(|&b| b as u16).sum();
    r.extend(sum.to_be_bytes());
    frame(5, &[&[0][..], &r].concat())
}

// The fake consumes only complete widget packets and responds after a write.
// The optional hook changes the incoming bytes or clock for a single scenario.
struct Pro {
    time: Time,
    cancel: Arc<AtomicBool>,
    incoming: VecDeque<u8>,
    partial: Vec<u8>,
    commands: Vec<(u8, u8)>,
    muted: bool,
    split: bool,
    reads: usize,
    writes: usize,
    delayed: Option<(Duration, Vec<u8>)>,
    edit: fn(&mut Pro, u8, u8, &mut Vec<u8>),
}

impl Pro {
    fn new() -> Self {
        Self {
            time: Time::default(),
            cancel: Arc::default(),
            incoming: VecDeque::new(),
            partial: vec![],
            commands: vec![],
            muted: false,
            split: false,
            reads: 0,
            writes: 0,
            delayed: None,
            edit: |_, _, _, _| {},
        }
    }

    fn run(&mut self) -> Result<rdm::Report> {
        let cancel = self.cancel.clone();
        survey_with(self, &cancel, self.time.clone())
    }

    fn receive(&mut self, message: &[u8]) {
        assert_eq!(message[0], 0x7e);
        assert_eq!(message.last(), Some(&0xe7));
        assert_eq!(
            u16::from_le_bytes([message[2], message[3]]) as usize + 5,
            message.len()
        );
        let label = message[1];
        let req = &message[4..message.len() - 1];
        let mut pid = 0;
        let mut bytes = match label {
            3 => {
                assert_eq!(req, [0, 0]);
                frame(3, &[4, 2, 9, 1, 40])
            }
            10 => {
                assert!(req.is_empty());
                frame(10, &[0x78, 0x56, 0x34, 0x12])
            }
            7 | 11 => {
                assert_eq!(&req[9..15], &[0x45, 0x4e, 0x12, 0x34, 0x56, 0x78]);
                assert_eq!(&req[..2], &[0xcc, 1]);
                assert_eq!(req[21], 0);
                pid = req[22];
                assert_eq!(label == 11, pid == 1);
                if !matches!(pid, 1 | 3) {
                    assert_eq!(req[3..9], PID)
                }
                match pid {
                    3 => {
                        self.muted = false;
                        frame(12, &[])
                    }
                    1 => {
                        assert_eq!(req.len(), 38);
                        let mut answer = vec![];
                        if !self.muted && req[24..30] <= PID[..] && PID[..] <= req[30..36] {
                            answer = frame(
                                5,
                                &[
                                    0, 0xfe, 0xaa, 0xba, 0x57, 0xbe, 0x75, 0xab, 0x55, 0xaa, 0x57,
                                    0xab, 0x57, 0xae, 0x55, 0xae, 0x57, 0xea, 0x5f,
                                ],
                            );
                        }
                        answer.extend(frame(12, &[]));
                        answer
                    }
                    2 => {
                        self.muted = true;
                        ack(req, &[0, 0])
                    }
                    0x60 => ack(
                        req,
                        &[
                            1, 0, 0x7e, 0xe7, 1, 2, 3, 4, 5, 6, 0, 4, 1, 2, 0, 100, 0, 0, 0,
                        ],
                    ),
                    0x81 => ack(req, b"Atelier"),
                    0x80 => ack(req, b"Aube"),
                    0x82 => ack(req, b"Face~jardin"),
                    0xe1 => ack(req, b"\x01\x00\x04Court"),
                    _ => panic!("unsupported PID"),
                }
            }
            _ => panic!("unexpected widget command"),
        };
        self.commands.push((label, pid));
        (self.edit)(self, label, pid, &mut bytes);
        self.incoming.extend(bytes);
    }

    fn final_unmute(&self) {
        assert!(!self.muted);
        assert_eq!(self.commands.last(), Some(&(7, 3)));
        assert_eq!(self.commands.iter().filter(|&&c| c == (7, 3)).count(), 2);
        assert!(self.partial.is_empty());
    }
}

impl Read for Pro {
    fn read(&mut self, data: &mut [u8]) -> io::Result<usize> {
        self.reads += 1;
        if let Some((at, _)) = &self.delayed {
            if self.time.now() >= *at {
                self.incoming.extend(self.delayed.take().unwrap().1);
            }
        }
        let mut n = self.incoming.len().min(data.len());
        if self.split {
            match self.reads % 9 {
                0 => return Ok(0),
                2 => return Err(io::ErrorKind::WouldBlock.into()),
                4 => return Err(io::ErrorKind::Interrupted.into()),
                6 => return Err(io::ErrorKind::TimedOut.into()),
                _ => n = n.min(2),
            }
        }
        for b in &mut data[..n] {
            *b = self.incoming.pop_front().unwrap();
        }
        Ok(n)
    }
}

impl Write for Pro {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        self.writes += 1;
        let mut n = data.len();
        if self.split {
            match self.writes % 7 {
                0 => return Ok(0),
                2 => return Err(io::ErrorKind::WouldBlock.into()),
                4 => return Err(io::ErrorKind::Interrupted.into()),
                _ => n = n.min(3),
            }
        }
        if self.partial.is_empty() {
            assert_eq!(data[0], 0x7e);
        }
        assert_eq!(data.last(), Some(&0xe7));
        self.partial.extend_from_slice(&data[..n]);
        if n == data.len() {
            let full = std::mem::take(&mut self.partial);
            self.receive(&full);
        }
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        panic!("no blocking flush")
    }
}

#[cfg(any(
    target_os = "macos",
    all(
        target_os = "linux",
        any(target_arch = "x86_64", target_arch = "aarch64")
    )
))]
pub(crate) fn respond_pty(mut port: std::fs::File) {
    fn read_bytes(port: &mut std::fs::File, mut out: &mut [u8]) {
        let deadline = Instant::now() + Duration::from_secs(2);
        while !out.is_empty() {
            match port.read(out) {
                Ok(n) if n > 0 => out = &mut out[n..],
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => std::thread::yield_now(),
                other => panic!("PTY {other:?}"),
            }
            assert!(Instant::now() < deadline, "timeout USB Pro PTY");
        }
    }
    let mut pro = Pro::new();
    for i in 0..14 {
        let mut buf = vec![0; 4];
        read_bytes(&mut port, &mut buf);
        assert_eq!(buf[0], 0x7e);
        let size = u16::from_le_bytes([buf[2], buf[3]]) as usize;
        assert!(size <= 600);
        buf.resize(5 + size, 0);
        read_bytes(&mut port, &mut buf[4..]);
        pro.receive(&buf);
        let response = pro.incoming.drain(..).collect::<Vec<_>>();
        if i < 13 {
            port.write_all(&response).unwrap();
        }
    }
    pro.final_unmute();
}

#[test]
fn split_transfer_drains_stale_prefix_and_preserves_embedded_delimiters() {
    let mut pro = Pro::new();
    pro.split = true;
    pro.incoming.extend(frame(3, &[4, 1, 1, 1, 1]));
    pro.incoming.extend([0xab, 0xcd, 0x7e, 10]);
    let report = pro.run().unwrap();
    pro.final_unmute();
    assert_eq!(
        pro.commands,
        [
            (3, 0),
            (10, 0),
            (7, 3),
            (11, 1),
            (7, 2),
            (11, 1),
            (11, 1),
            (11, 1),
            (7, 0x60),
            (7, 0x81),
            (7, 0x80),
            (7, 0x82),
            (7, 0xe1),
            (7, 3)
        ]
    );
    assert_eq!(report.devices.len(), 1);
    assert!(!report.incomplete);
    let d = &report.devices[0];
    assert_eq!(d.uid, PID);
    assert_eq!(d.model_id, 0x7ee7);
    assert_eq!(d.address, 100);
    assert_eq!(d.label, "Face~jardin");
    assert_eq!(d.mode, "Court");
}

#[test]
fn cancelled_before_start_does_not_touch_port() {
    let mut pro = Pro::new();
    let cancel = AtomicBool::new(true);
    assert!(Query::Rdm
        .execute(&mut pro, &cancel)
        .unwrap_err()
        .contains("annulée"));
    assert_eq!((pro.reads, pro.writes), (0, 0));
}

#[test]
fn widget_inspection_preserves_raw_parameters_and_never_scans() {
    let mut pro = Pro::new();
    pro.split = true;
    // A stale firmware response cannot be used in place of the new one.
    pro.incoming.extend(frame(3, &[44, 1, 10, 2, 20]));
    let time = pro.time.clone();
    assert_eq!(
        session(&mut pro, &AtomicBool::new(false), time)
            .inspect()
            .unwrap(),
        Reading::Widget {
            major: 2,
            minor: 4,
            break_time: 9,
            mab: 1,
            rate: 40
        }
    );
    assert_eq!(pro.commands, [(3, 0)]);
    assert!(pro.partial.is_empty());
    for [minor, major, break_time, mab, rate] in [
        [44, 1, 9, 1, 40],
        [0, 2, 127, 127, 0],
        [0x7e, 3, 0x7e, 2, 1],
        [0xe7, 255, 22, 10, 30],
    ] {
        let mut pro = Pro::new();
        let time = pro.time.clone();
        let mut port = Override {
            pro: &mut pro,
            which: 3,
            bytes: frame(3, &[minor, major, break_time, mab, rate]),
        };
        assert_eq!(
            session(&mut port, &AtomicBool::new(false), time)
                .inspect()
                .unwrap(),
            Reading::Widget {
                major,
                minor,
                break_time,
                mab,
                rate
            }
        );
        assert_eq!(pro.commands, [(3, 0)]);
    }
}

#[test]
fn widget_bad_or_missing_parameters_do_not_trigger_a_retry_or_a_bus_command() {
    for bytes in [
        frame(3, &[4, 2, 8, 1, 40]),
        frame(3, &[4, 2, 128, 1, 40]),
        frame(3, &[4, 2, 9, 0, 40]),
        frame(3, &[4, 2, 9, 128, 40]),
        frame(3, &[4, 2, 9, 1, 41]),
        frame(3, &[4, 2, 9, 1]),
        frame(3, &[4, 2, 9, 1, 40, 0]),
        frame(10, &[4, 2, 9, 1, 40]),
        frame(3, &[4, 2, 9, 1, 40]).repeat(2),
        vec![0x7e, 3, 5, 0, 4, 2, 9, 1, 40, 0],
        vec![0x7e, 3, 5, 0, 4],
        vec![],
    ] {
        let mut pro = Pro::new();
        let time = pro.time.clone();
        let mut port = Override {
            pro: &mut pro,
            which: 3,
            bytes,
        };
        assert!(session(&mut port, &AtomicBool::new(false), time)
            .inspect()
            .is_err());
        assert!(pro.time.now() <= QUIET + CONTROL);
        assert_eq!(pro.commands, [(3, 0)]);
    }
}

#[test]
fn widget_cancellation_before_and_after_request_never_unmutes() {
    let mut pro = Pro::new();
    assert!(Query::Widget
        .execute(&mut pro, &AtomicBool::new(true))
        .is_err());
    assert_eq!((pro.reads, pro.writes), (0, 0));
    pro.edit = |p, _, _, _| p.cancel.store(true, Ordering::Release);
    let cancel = pro.cancel.clone();
    let time = pro.time.clone();
    assert!(session(&mut pro, &cancel, time).inspect().is_err());
    assert_eq!(pro.commands, [(3, 0)]);
}

#[test]
fn incompatible_firmware_serial_and_replayed_controls_stop_before_rdm() {
    for bytes in [
        frame(3, &[2, 1, 9, 1, 40]),
        frame(3, &[4, 3, 9, 1, 40]),
        frame(3, &[4, 4, 9, 1, 40]),
        frame(3, &[4, 2, 9, 1]),
        frame(3, &[4, 2, 9, 1, 40, 0]),
        frame(10, &[4, 2, 9, 1, 40]),
        frame(3, &[4, 2, 9, 1, 40]).repeat(2),
        vec![0x7e, 3, 0x59, 2],
        vec![0x7e, 3, 1, 0, 4, 0],
        vec![0x00],
        vec![],
    ] {
        let mut pro = Pro::new();
        assert!(Override {
            pro: &mut pro,
            which: 3,
            bytes
        }
        .run()
        .is_err());
        assert_eq!(pro.commands, [(3, 0)]);
    }
    for bytes in [
        frame(10, &[0xff; 4]),
        frame(10, &[0, 0, 0x5a, 0]),
        frame(10, &[0, 0, 0, 0xb0]),
        frame(10, &[4; 3]),
        frame(10, &[4; 5]),
        frame(10, &[4; 4]).repeat(2),
    ] {
        let mut pro = Pro::new();
        assert!(Override {
            pro: &mut pro,
            which: 10,
            bytes
        }
        .run()
        .is_err());
        assert_eq!(pro.commands, [(3, 0), (10, 0)]);
    }
}

struct Override<'a> {
    pro: &'a mut Pro,
    which: u8,
    bytes: Vec<u8>,
}
impl Override<'_> {
    fn run(&mut self) -> Result<rdm::Report> {
        let cancel = self.pro.cancel.clone();
        survey_with(self, &cancel, self.pro.time.clone())
    }
}
impl Write for Override<'_> {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        let n = self.pro.write(data)?;
        if data[1] == self.which {
            self.pro.incoming = std::mem::take(&mut self.bytes).into();
        }
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        panic!("no flush")
    }
}
impl Read for Override<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        self.pro.read(out)
    }
}

#[test]
fn timeout_only_and_silent_loss_must_be_distinguishable() {
    let mut empty = Pro::new();
    empty.edit = |_, l, _, bytes| {
        if l == 11 {
            *bytes = frame(12, &[])
        }
    };
    assert_eq!(
        empty.run().unwrap(),
        rdm::Report {
            firmware: Some((2, 4)),
            ..Default::default()
        }
    );
    empty.final_unmute();

    let mut silent = Pro::new();
    silent.edit = |_, l, _, bytes| {
        if l == 11 {
            bytes.clear()
        }
    };
    let result = silent.run().unwrap();
    assert!(result.devices.is_empty() && result.incomplete);
    silent.final_unmute();
}

#[test]
fn firmware_before_24_can_reply_without_a_timeout_marker() {
    let mut pro = Pro::new();
    pro.edit = |_, l, p, bytes| {
        if l == 3 {
            bytes[4] = 3;
        }
        if matches!(p, 1 | 3) {
            bytes.truncate(bytes.len() - 5);
        }
    };
    let result = pro.run().unwrap();
    assert_eq!(result.devices[0].uid, PID);
    assert!(!result.incomplete);
    pro.final_unmute();
}

#[test]
fn corrupt_or_double_branch_frames_force_subdivision_even_when_checksum_matches() {
    for edit in [
        (|p: &mut Pro, l: u8, _: u8, bytes: &mut Vec<u8>| {
            if l == 11 && p.commands.len() == 4 {
                bytes[4] = 1;
            }
        }) as fn(&mut Pro, u8, u8, &mut Vec<u8>),
        |p, l, _, bytes| {
            if l == 11 && p.commands.len() == 4 {
                let mut dup = bytes[..bytes.len() - 5].to_vec();
                dup.extend_from_slice(bytes);
                *bytes = dup;
            }
        },
    ] {
        let mut pro = Pro::new();
        pro.edit = edit;
        let report = pro.run().unwrap();
        assert_eq!(report.devices[0].uid, PID);
        assert_eq!(pro.commands[4], (11, 1));
        assert_eq!(pro.commands[5], (7, 2));
        pro.final_unmute();
    }
}

#[test]
fn delayed_or_invalid_end_markers_never_become_the_next_branch() {
    let mut pro = Pro::new();
    pro.edit = |p, _, _, bytes| {
        if p.commands.len() == 4 {
            let marker = bytes.split_off(bytes.len() - 5);
            p.delayed = Some((p.time.now() + Duration::from_millis(17), marker));
        }
    };
    assert_eq!(pro.run().unwrap().devices[0].uid, PID);
    pro.final_unmute();

    for bytes in [
        frame(12, &[0]),
        frame(12, &[]).repeat(2),
        [frame(12, &[]), frame(5, &[0, 0xaa])].concat(),
        [frame(5, &[0, 0xaa]), vec![0x7e, 12, 0]].concat(),
        [frame(5, &[0, 0xaa]), frame(3, &[4, 2, 9, 1, 40])].concat(),
        frame(5, &[0, 0xaa]).repeat(9),
    ] {
        let mut pro = Pro::new();
        assert!(Override {
            pro: &mut pro,
            which: 11,
            bytes
        }
        .run()
        .is_err());
        assert_eq!(pro.commands.len(), 5);
        pro.final_unmute();
    }
}

#[test]
fn get_followed_by_timeout_is_retried_not_trusted() {
    let mut pro = Pro::new();
    pro.edit = |p, _, pid, bytes| {
        if pid == 0x60 && p.commands.len() == 9 {
            bytes.extend(frame(12, &[]));
        }
    };
    assert_eq!(pro.run().unwrap().devices[0].address, 100);
    assert_eq!(pro.commands[8..10], [(7, 0x60), (7, 0x60)]);
    pro.final_unmute();
}

#[test]
fn cancellation_while_muted_and_exhausted_time_attempt_final_unmute() {
    let mut pro = Pro::new();
    pro.edit = |p, _, pid, _| {
        if pid == 2 {
            p.cancel.store(true, Ordering::Release)
        }
    };
    assert!(pro.run().unwrap_err().contains("annulée"));
    assert_eq!(
        pro.commands,
        [(3, 0), (10, 0), (7, 3), (11, 1), (7, 2), (7, 3)]
    );
    pro.final_unmute();

    let mut pro = Pro::new();
    pro.edit = |p, l, _, bytes| {
        if l == 11 {
            // Always collide, with 45 ms of simulated latency per branch.
            *bytes = frame(5, &[2, 0xfe]);
            p.time.step(45);
        }
    };
    assert!(pro.run().unwrap_err().contains("global"));
    assert!(pro.time.now() >= TOTAL && pro.time.now() <= TOTAL + CLEANUP);
    assert!(pro.commands.len() < 4096);
    pro.final_unmute();
}

#[test]
fn incomplete_reply_after_mute_aborts_but_unmutes() {
    let mut pro = Pro::new();
    pro.edit = |_, _, pid, bytes| {
        if pid == 0x60 {
            bytes.pop();
        }
    };
    assert!(pro.run().unwrap_err().contains("incomplète"));
    pro.final_unmute();
    assert!(!pro.commands.contains(&(7, 0x81)));
}

#[test]
fn excessive_bytes_before_first_request_prevent_any_write() {
    let mut pro = Pro::new();
    pro.incoming.extend(vec![0xaa; 8193]);
    assert!(pro.run().unwrap_err().contains("persistante"));
    assert!(pro.commands.is_empty());
}

#[derive(PartialEq, Eq, Debug, Clone, Copy)]
enum Failure {
    CancelAfterPrefix,
    BrokenSuffix,
    BlockedWriter,
    LostReader,
    StaleBeforeWrite,
    StaleBeforeSuffix,
    StalledCleanup,
}

struct Broken {
    pro: Pro,
    failure: Failure,
    split: Vec<u8>,
    writes: usize,
    triggered: bool,
}

impl Broken {
    fn new(failure: Failure) -> Self {
        Self {
            pro: Pro::new(),
            failure,
            split: vec![],
            writes: 0,
            triggered: false,
        }
    }
    fn run(&mut self) -> Result<rdm::Report> {
        let cancel = self.pro.cancel.clone();
        survey_with(self, &cancel, self.pro.time.clone())
    }
}
impl Read for Broken {
    fn read(&mut self, data: &mut [u8]) -> io::Result<usize> {
        if self.failure == Failure::LostReader && self.pro.muted {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        if self.failure == Failure::StaleBeforeWrite && self.triggered && self.split.is_empty() {
            self.split.push(1);
            return Err(io::ErrorKind::Interrupted.into());
        }
        self.pro.read(data)
    }
}
impl Write for Broken {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        self.writes += 1;
        match self.failure {
            Failure::BlockedWriter => return Err(io::ErrorKind::WouldBlock.into()),
            Failure::StaleBeforeSuffix if self.pro.commands.len() == 1 => {
                if self.split.is_empty() {
                    self.split.extend_from_slice(data);
                    self.pro
                        .incoming
                        .extend(frame(10, &[0x78, 0x56, 0x34, 0x12]));
                    return Ok(3);
                }
                assert_eq!(&self.split[3..], data);
                self.pro.receive(&self.split);
                return Ok(data.len());
            }
            Failure::StalledCleanup if self.pro.commands.len() == 13 => return Ok(0),
            Failure::StaleBeforeWrite if self.pro.commands.len() == 1 && !self.triggered => {
                self.triggered = true;
                self.pro
                    .incoming
                    .extend(frame(10, &[0x78, 0x56, 0x34, 0x12]));
                return Err(io::ErrorKind::WouldBlock.into());
            }
            Failure::CancelAfterPrefix | Failure::BrokenSuffix if self.pro.commands.len() == 4 => {
                if self.split.is_empty() {
                    self.split.extend_from_slice(data);
                    self.pro.cancel.store(true, Ordering::Release);
                    return Ok(8);
                }
                assert_eq!(&self.split[8..], data);
                if self.failure == Failure::BrokenSuffix {
                    assert!(!self.triggered, "no command appended to a torn frame");
                    self.triggered = true;
                    return Err(io::ErrorKind::BrokenPipe.into());
                }
                self.pro.receive(&self.split);
                return Ok(data.len());
            }
            _ => (),
        }
        self.pro.write(data)
    }
    fn flush(&mut self) -> io::Result<()> {
        panic!("no flush")
    }
}

#[test]
fn short_writes_cancellation_and_hard_errors_do_not_splice_commands() {
    let mut tx = Broken::new(Failure::CancelAfterPrefix);
    assert!(tx.run().unwrap_err().contains("annulée"));
    assert_eq!(tx.pro.commands[4..], [(7, 2), (7, 3)]);
    tx.pro.final_unmute();

    let mut tx = Broken::new(Failure::BrokenSuffix);
    assert!(tx.run().is_err());
    assert_eq!(tx.writes, 6);
    assert!(tx.triggered);
    assert_eq!(tx.pro.commands.len(), 4);

    let mut rx = Broken::new(Failure::LostReader);
    assert!(rx.run().is_err());
    rx.pro.final_unmute();
}

#[test]
fn blocked_writes_including_cleanup_stop_in_their_own_budget() {
    let mut tx = Broken::new(Failure::BlockedWriter);
    assert!(tx.run().unwrap_err().contains("écriture"));
    assert_eq!(tx.pro.time.now(), QUIET + TRANSACTION);
    assert!(tx.pro.commands.is_empty());

    let mut tx = Broken::new(Failure::StalledCleanup);
    assert!(tx.run().unwrap_err().contains("écriture"));
    assert!(tx.pro.muted);
    assert_eq!(tx.writes, 13 + CLEANUP.as_millis() as usize);
}

#[test]
fn pending_response_during_stalled_request_is_not_an_answer() {
    for failure in [Failure::StaleBeforeWrite, Failure::StaleBeforeSuffix] {
        let mut tx = Broken::new(failure);
        tx.pro.edit = |_, l, _, data| {
            if l == 10 {
                data.clear()
            }
        };
        assert!(tx.run().is_err(), "{failure:?}");
        if failure == Failure::StaleBeforeSuffix {
            assert_eq!(tx.pro.commands, [(3, 0), (10, 0)]);
        } else {
            assert_eq!(tx.pro.commands, [(3, 0)]);
        }
    }
}

#[test]
fn missing_subtree_cannot_be_certified_by_another_branch() {
    let mut pro = Pro::new();
    pro.edit = |p, l, _, bytes| {
        if l == 11 {
            match p.commands.len() {
                // Split until the first half ends at 0fff:ffffffff.
                4..=7 => *bytes = frame(5, &[2, 0xaa]),
                8..=10 => bytes.clear(),
                _ => (),
            }
        }
    };
    let report = pro.run().unwrap();
    assert_eq!(report.devices[0].uid, PID);
    assert!(report.incomplete);
    pro.final_unmute();

    // A later successful attempt on the *same* branch is usable.
    let mut pro = Pro::new();
    pro.edit = |p, l, _, bytes| {
        if l == 11 && p.commands.len() == 4 {
            bytes.clear()
        }
    };
    let report = pro.run().unwrap();
    assert_eq!(report.devices[0].uid, PID);
    assert!(!report.incomplete);
    pro.final_unmute();
}
