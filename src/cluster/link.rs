//! One strictly ordered request per worker. Even a stopped process must not
//! block the editor on a pipe write, and the render thread never sees this IPC.
use lanterne::{engine::Engine, journal_node::orders::Outcome, quorum::Snapshot};
use std::collections::BTreeMap;
use std::io::{BufRead, BufReader, Read, Write};
use std::process::{Child, Command, Stdio};
use std::sync::{mpsc, Arc};
use std::thread;
use std::time::{Duration, Instant};

#[derive(Clone)]
enum Body {
    Publish(Arc<str>),
    Readback {
        journal: Arc<str>,
        frames: Arc<BTreeMap<u16, [u8; 512]>>,
    },
}

#[derive(Clone)]
pub(super) struct Exchange {
    line: String,
    expected: String,
    body: Option<Body>,
    observed: Option<(Snapshot, u64, Outcome)>,
}
impl Exchange {
    pub fn exact(line: String, expected: String) -> Self {
        Self {
            line,
            expected,
            body: None,
            observed: None,
        }
    }
    pub fn receipt(line: String) -> Self {
        Self::exact(line.clone(), format!("OK {line}"))
    }
    pub fn snapshot(line: String, body: Arc<str>) -> Self {
        let mut x = Self::receipt(format!("{line} {}", body.len()));
        x.body = Some(Body::Publish(body));
        x
    }
    pub(super) fn showcheck(
        history: &[Self],
        snapshot: Snapshot,
        at: u64,
        reference: &Engine,
    ) -> super::Result<Self> {
        let key = super::key(snapshot);
        let (line, journal) = history
            .iter()
            .rev()
            .find_map(|step| match &step.body {
                Some(Body::Publish(text)) => Some((&step.line, text)),
                _ => None,
            })
            .ok_or("publication de référence absente")?;
        if *line != format!("PREPARE {key} {}", journal.len()) {
            return Err("publication de référence différente".into());
        }
        // The journal already belongs to the committed history. Compute one
        // sorted render for all peers. Never store read-backs in that history.
        let frames = Arc::new(reference.frames(at));
        let mut x = Self::receipt(format!(
            "SHOWCHECK 1 {key} {at} {} {}",
            journal.len(),
            frames.len()
        ));
        x.body = Some(Body::Readback {
            journal: journal.clone(),
            frames,
        });
        Ok(x)
    }
    #[cfg(test)]
    pub(super) fn test_wire(&self) -> (&str, &str) {
        (&self.line, &self.expected)
    }

    pub(super) fn accepted(
        snapshot: Snapshot,
        at: u64,
        command: Option<&str>,
        outcome: Outcome,
    ) -> Self {
        let verb = if command.is_some() { "EXEC" } else { "TICK" };
        let header = format!("{verb} {} {at}", super::key(snapshot));
        let line = command.map_or_else(|| header.clone(), |cmd| format!("{header} {cmd}"));
        let mut request = Self::exact(line, format!("OK {header}"));
        request.observed = Some((snapshot, at, outcome));
        request
    }
    pub(super) fn playback(&self) -> Option<(&str, Snapshot, u64, Outcome)> {
        let (snapshot, at, outcome) = self.observed?;
        Some((&self.line, snapshot, at, outcome))
    }
    fn transfer(&self, input: &mut impl Write, output: &mut impl BufRead) -> std::io::Result<()> {
        writeln!(input, "{}", self.line)?;
        if let Some(Body::Publish(body)) = &self.body {
            input.write_all(body.as_bytes())?;
        }
        input.flush()?;
        let mut header = String::new();
        output.by_ref().take(4097).read_line(&mut header)?;
        if header.len() < 4097 && !header.ends_with('\n') {
            return Err(std::io::ErrorKind::UnexpectedEof.into());
        }
        if header.strip_suffix('\n') != Some(self.expected.as_str()) {
            return Err(std::io::Error::new(
                std::io::ErrorKind::InvalidData,
                "réponse différente ou incomplète",
            ));
        }
        if let Some(body) = &self.body {
            // Read exactly our own expected sizes, never a length supplied
            // by the remote. A mismatch retires this link immediately.
            let mut buf = [0; 8192];
            let mut check = |data: &[u8]| -> std::io::Result<()> {
                for part in data.chunks(buf.len()) {
                    let chunk = &mut buf[..part.len()];
                    output.read_exact(chunk)?;
                    if part != chunk {
                        return Err(std::io::Error::new(
                            std::io::ErrorKind::InvalidData,
                            "copie différente",
                        ));
                    }
                }
                Ok(())
            };
            match body {
                Body::Publish(journal) => check(journal.as_bytes())?,
                Body::Readback { journal, frames } => {
                    check(journal.as_bytes())?;
                    for (id, frame) in frames.iter() {
                        check(&id.to_be_bytes())?;
                        check(frame)?;
                    }
                }
            }
        }
        Ok(())
    }
}

// The editor reads the replies in slot order. It can spend the entire
// timeout on a silent peer, then receive a queued acknowledgment even
// with recv_timeout(Duration::ZERO). Timestamp successful verification
// on the worker, using the common monotonic clock, not the remote clock.
// The receipt never includes an external error, a command or unverified bytes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum Refusal {
    NotQueued,
    LateStart,
    LateReceipt,
    Mismatch,
    Transport,
    NoReceipt,
    Closed,
}
impl Refusal {
    pub(super) fn label(self) -> &'static str {
        match self {
            Self::NotQueued => "hors file",
            Self::LateStart => "départ tardif",
            Self::LateReceipt => "réponse tardive",
            Self::Mismatch => "écart",
            Self::Transport => "liaison",
            Self::NoReceipt => "sans réponse",
            Self::Closed => "fermé",
        }
    }
}
type Receipt = Result<Instant, Refusal>;
type Job = (Arc<[Exchange]>, Instant, mpsc::SyncSender<Receipt>);

fn verify_until(
    batch: &[Exchange],
    deadline: Instant,
    mut clock: impl FnMut() -> Instant,
    input: &mut impl Write,
    output: &mut impl BufRead,
) -> Receipt {
    for exchange in batch {
        if clock() >= deadline {
            return Err(Refusal::LateStart);
        }
        exchange
            .transfer(input, output)
            .map_err(|error| match error.kind() {
                std::io::ErrorKind::InvalidData => Refusal::Mismatch,
                _ => Refusal::Transport,
            })?;
    }
    let complete = clock();
    (complete < deadline)
        .then_some(complete)
        .ok_or(Refusal::LateReceipt)
}

pub(super) struct Pending {
    deadline: Instant,
    response: mpsc::Receiver<Receipt>,
}
impl Pending {
    /// A cold connection must never block a renewal or a running pair.
    pub(super) fn poll(&self) -> Option<bool> {
        match self.response.try_recv() {
            Ok(Ok(at)) => Some(at < self.deadline && Instant::now() < self.deadline),
            Err(mpsc::TryRecvError::Empty) if Instant::now() < self.deadline => None,
            _ => Some(false),
        }
    }

    pub(super) fn outcome(self) -> Receipt {
        let left = self.deadline.saturating_duration_since(Instant::now());
        match self.response.recv_timeout(left) {
            Ok(Ok(at)) if at >= self.deadline => Err(Refusal::LateReceipt),
            Ok(result) => result,
            Err(mpsc::RecvTimeoutError::Timeout) => Err(Refusal::NoReceipt),
            Err(mpsc::RecvTimeoutError::Disconnected) => Err(Refusal::Closed),
        }
    }

    pub(super) fn confirmed(self) -> bool {
        self.outcome().is_ok()
    }
}

pub(super) struct Link {
    pub child: Child,
    pub incarnation: u64,
    work: mpsc::SyncSender<Job>,
    thread: Option<thread::JoinHandle<()>>,
}
impl Drop for Link {
    fn drop(&mut self) {
        // Closing a remote relay also closes its authenticated connection.
        // Reap only the child we created.
        let (closed, _) = mpsc::sync_channel(0);
        self.work = closed;
        let _ = self.child.kill();
        let _ = self.child.wait();
        if let Some(worker) = self.thread.take() {
            let _ = worker.join();
        }
    }
}
impl Link {
    pub fn spawn(incarnation: u64, client: Option<Command>) -> std::io::Result<Self> {
        let mut command = match client {
            Some(cmd) => cmd,
            None => {
                let mut cmd = Command::new(std::env::current_exe()?);
                cmd.arg("--journal-node");
                cmd
            }
        };
        let mut child = command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()?;
        let mut input = child.stdin.take().unwrap();
        let mut output = BufReader::new(child.stdout.take().unwrap());
        let (work, rx) = mpsc::sync_channel::<Job>(1);
        let mut link = Self {
            child,
            incarnation,
            work,
            thread: None,
        };
        link.thread = Some(thread::Builder::new().name("copie-journal".into()).spawn(
            move || {
                while let Ok((batch, deadline, reply)) = rx.recv() {
                    let verified =
                        verify_until(&batch, deadline, Instant::now, &mut input, &mut output);
                    if reply.send(verified).is_err() || verified.is_err() {
                        break;
                    }
                }
            },
        )?);
        Ok(link)
    }
    pub fn begin(&self, batch: Arc<[Exchange]>, deadline: Instant) -> Option<Pending> {
        let (tx, response) = mpsc::sync_channel(1);
        self.work.try_send((batch, deadline, tx)).ok()?;
        Some(Pending { deadline, response })
    }
    pub fn send(&self, batch: Arc<[Exchange]>, timeout: Duration) -> bool {
        let deadline = Instant::now() + timeout;
        self.begin(batch, deadline).is_some_and(Pending::confirmed)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use lanterne::session::Session;

    #[test]
    fn async_recovery_neither_waits_nor_accepts_a_late_poll() {
        let now = Instant::now();
        let (reply, response) = mpsc::sync_channel(1);
        let mut awaiting = Pending {
            deadline: now + Duration::from_secs(10),
            response,
        };
        assert_eq!(awaiting.poll(), None);
        reply.send(Ok(now)).unwrap();
        assert_eq!(awaiting.poll(), Some(true));
        reply.send(Ok(now)).unwrap();
        // Even a timestamp preceding the deadline is not enough if
        // admission itself is already too late.
        awaiting.deadline = Instant::now();
        assert_eq!(awaiting.poll(), Some(false));
        awaiting.deadline = Instant::now() + Duration::from_secs(10);
        reply.send(Ok(awaiting.deadline)).unwrap();
        assert_eq!(awaiting.poll(), Some(false));
        drop(reply);
        assert_eq!(awaiting.poll(), Some(false));
    }

    #[test]
    fn a_late_vote_queued_while_another_peer_is_retired_must_not_count() {
        let deadline = Instant::now();
        let verdict = |stamp| {
            let (reply, response) = mpsc::sync_channel(1);
            reply.send(stamp).unwrap();
            Pending { deadline, response }.confirmed()
        };
        // Waiting for another replica can delay our read of every answer.
        // A healthy peer that finished before the shared deadline counts.
        assert!(verdict(Ok(deadline - Duration::from_nanos(1))));
        assert!(!verdict(Ok(deadline)));
        assert!(!verdict(Ok(deadline + Duration::from_nanos(1))));
        assert!(!verdict(Err(Refusal::LateStart)));
    }

    #[test]
    fn read_failure_distinguishes_incomplete_peer_data_from_a_divergent_vote() {
        let now = Instant::now();
        let deadline = now + Duration::from_secs(1);
        let request = [Exchange::exact("READ".into(), "OK VOTE".into())];
        for (mut bytes, why) in [
            (&b""[..], Refusal::Transport),
            (&b"OK VOTE"[..], Refusal::Transport),
            (&b"PRIVATE EXAMPLE\n"[..], Refusal::Mismatch),
            (&b"ERR DISAGREE\n"[..], Refusal::Mismatch),
        ] {
            assert_eq!(
                verify_until(&request, deadline, || now, &mut vec![], &mut bytes),
                Err(why)
            );
        }
        let (send, response) = mpsc::sync_channel(1);
        let pending = Pending {
            deadline: now,
            response,
        };
        assert_eq!(pending.outcome(), Err(Refusal::NoReceipt));
        drop(send);
        let (send, response) = mpsc::sync_channel(1);
        drop(send);
        assert_eq!(
            Pending { deadline, response }.outcome(),
            Err(Refusal::Closed)
        );
    }

    #[test]
    fn a_stalled_channel_cannot_consume_another_peers_timely_receipt() {
        let deadline = Instant::now() + Duration::from_millis(2);
        let (_slow, stale) = mpsc::sync_channel(1);
        let (healthy, response) = mpsc::sync_channel(1);
        let (late, delayed) = mpsc::sync_channel(1);
        healthy
            .send(Ok(deadline - Duration::from_micros(1)))
            .unwrap();
        assert!(!Pending {
            deadline,
            response: stale
        }
        .confirmed());
        late.send(Ok(deadline)).unwrap();
        assert!(Pending { deadline, response }.confirmed());
        assert!(!Pending {
            deadline,
            response: delayed
        }
        .confirmed());
        let (closed, gone) = mpsc::sync_channel(1);
        drop(closed);
        assert!(!Pending {
            deadline,
            response: gone
        }
        .confirmed());
    }

    #[test]
    fn expired_batches_never_start_another_exchange_or_validate_a_late_last_answer() {
        let before = Instant::now();
        let deadline = before + Duration::from_millis(40);
        let after = deadline + Duration::from_micros(1);
        let requests = [
            Exchange::exact("ONE".into(), "OK ONE".into()),
            Exchange::exact("TWO".into(), "OK TWO".into()),
        ];
        let check = |times: &[Instant], mut replies: &[u8], sent: &[u8], verified| {
            let mut times = times.iter().copied();
            let mut output = vec![];
            let stamp = verify_until(
                &requests,
                deadline,
                || times.next().unwrap(),
                &mut output,
                &mut replies,
            );
            assert_eq!(stamp, verified);
            assert_eq!(output, sent);
            assert_eq!(times.next(), None);
        };
        let ok = b"OK ONE\nOK TWO\n";
        check(&[deadline], ok, b"", Err(Refusal::LateStart));
        check(&[before, deadline], ok, b"ONE\n", Err(Refusal::LateStart));
        for at in [deadline, after] {
            check(
                &[before, before, at],
                ok,
                b"ONE\nTWO\n",
                Err(Refusal::LateReceipt),
            );
        }
        check(
            &[before, before],
            b"OK ONE\nWRONG\n",
            b"ONE\nTWO\n",
            Err(Refusal::Mismatch),
        );
        check(&[before, before, before], ok, b"ONE\nTWO\n", Ok(before));
    }

    #[test]
    fn verify_every_octet_including_ids_without_sending_reference_bytes() {
        assert!(std::mem::size_of::<Exchange>() <= super::super::ENTRY_COST);
        let mut show = Session::default();
        for command in [
            "PATCH 1 32768 1 DIM16",
            "PATCH 2 1 511 DIM16",
            "SELECT 2",
            "SET DIM 31744",
            "STORE 2 0",
            "CLEAR",
            "GO 2",
        ] {
            show.execute(command, 13).unwrap();
        }
        let journal = show.encode();
        let snapshot = Snapshot {
            revision: 7,
            id: 12,
        };
        let mut history = vec![Exchange::snapshot("PREPARE 6 10".into(), "".into())];
        assert!(Exchange::showcheck(&history, snapshot, 13, &show.engine).is_err());
        history.push(Exchange::snapshot(
            "PREPARE 7 12".into(),
            journal.clone().into(),
        ));
        history.push(Exchange::receipt("COMMIT 7 12".into()));
        let check = Exchange::showcheck(&history, snapshot, 13, &show.engine).unwrap();
        let query = format!("SHOWCHECK 1 7 12 13 {} 2\n", journal.len());
        let mut actual = format!("OK {query}{journal}").into_bytes();
        actual.extend(1u16.to_be_bytes());
        actual.extend([0; 510]);
        actual.extend(31744u16.to_be_bytes());
        actual.extend(32768u16.to_be_bytes());
        actual.extend([0; 512]);
        let accepts = |mut bytes: &[u8]| {
            let mut request = Vec::new();
            let ok = check.transfer(&mut request, &mut bytes).is_ok();
            assert_eq!(request, query.as_bytes());
            ok
        };
        assert!(accepts(&actual));
        for i in 0..actual.len() {
            let mut changed = actual.clone();
            changed[i] ^= 1;
            assert!(!accepts(&changed), "altered byte {i}");
            assert!(!accepts(&actual[..i]), "truncated after byte {i}");
        }
    }
}
