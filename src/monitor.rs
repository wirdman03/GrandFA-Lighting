use crate::changes::Measurements;
use crate::loopback::{Failure, Loopback};
// Local ArtDmx witness. A slow receiver cannot stall the rendering clock.
use crate::changes::{Detector, Tags};
use lanterne::wire::art_dmx;
use std::{
    collections::BTreeMap,
    io,
    sync::{
        atomic::{AtomicU64, Ordering::Relaxed},
        mpsc::{self, SyncSender},
        Arc,
    },
    thread,
    time::{Duration, Instant},
};
type Frames = BTreeMap<u16, [u8; 512]>;
// Only this passive witness can retain received batches for verification.
// The actual DMX links have their own delivery and freshness policies.
const QUEUE: usize = 8;
const LATE: Duration = Duration::from_millis(25);
fn frame_line(ms: u64, universe: u16, slots: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut text = format!("FRAME {ms} {universe} ");
    text.reserve_exact(2 * slots.len());
    for &v in slots {
        text.push(HEX[usize::from(v >> 4)] as char);
        text.push(HEX[usize::from(v & 15)] as char);
    }
    text
}
#[derive(Default)]
struct Counters {
    packets: AtomicU64,
    queue_lost: AtomicU64,
    send_error: AtomicU64,
    receive_error: AtomicU64,
    timeout: AtomicU64,
    unexpected: AtomicU64,
    unavailable: AtomicU64,
    depth: AtomicU64,
    peak: AtomicU64,
    wait: AtomicU64,
    ui_drops: AtomicU64,
    latency: AtomicU64,
    late: AtomicU64,
    batch: AtomicU64,
    build: AtomicU64,
}
impl Counters {
    fn record(&self, failure: Failure) {
        let count = match failure {
            Failure::Send => &self.send_error,
            Failure::Receive => &self.receive_error,
            Failure::Timeout => &self.timeout,
            Failure::Unexpected => &self.unexpected,
            Failure::Unavailable => &self.unavailable,
        };
        count.fetch_add(1, Relaxed);
    }
}
pub struct Witness {
    queue: SyncSender<(u64, u8, Frames, Tags, Instant)>,
    meter: Measurements,
    counters: Arc<Counters>,
}
impl Witness {
    pub fn start(out: SyncSender<String>, meter: Measurements) -> io::Result<Self> {
        let mut probe = Loopback::new()?;
        let (queue, frames) = mpsc::sync_channel::<(u64, u8, Frames, Tags, Instant)>(QUEUE);
        let counters = Arc::new(Counters::default());
        let c = Arc::clone(&counters);
        let recorder = meter.clone();
        thread::spawn(move || {
            let mut buf = [0u8; 531];
            let mut detector = Detector::default();
            for (ms, seq, universes, tags, enqueued) in frames {
                c.depth.fetch_sub(1, Relaxed);
                let began = Instant::now();
                let waiting = began.saturating_duration_since(enqueued);
                c.wait.fetch_max(waiting.as_micros() as u64, Relaxed);
                if waiting >= LATE {
                    c.late.fetch_add(1, Relaxed);
                }
                detector.begin(ms, tags, &recorder);
                for (u, frame) in universes {
                    let packet = art_dmx(u, seq, &frame);
                    let t = Instant::now();
                    if let Err(error) = probe.exchange(&packet, &mut buf) {
                        detector.failed(u, ms, &recorder);
                        c.record(error);
                        continue;
                    }
                    let at = Instant::now();
                    detector.captured(u, seq, ms, frame, at, &recorder);
                    c.latency.fetch_max((at - t).as_micros() as u64, Relaxed);
                    c.packets.fetch_add(1, Relaxed);
                    if seq % 4 == 1 {
                        let msg = frame_line(ms, u, &buf[18..530]);
                        c.build.fetch_max(at.elapsed().as_micros() as u64, Relaxed);
                        if out.try_send(msg).is_err() {
                            c.ui_drops.fetch_add(1, Relaxed);
                        }
                    }
                }
                c.batch
                    .fetch_max(began.elapsed().as_micros() as u64, Relaxed);
            }
        });
        Ok(Self {
            queue,
            counters,
            meter,
        })
    }
    pub fn submit(&self, ms: u64, seq: u8, frames: Frames, tags: Tags) {
        let count = frames.len() as u64;
        let depth = self.counters.depth.fetch_add(1, Relaxed) + 1;
        if let Err(
            mpsc::TrySendError::Full((_, _, _, failed, _))
            | mpsc::TrySendError::Disconnected((_, _, _, failed, _)),
        ) = self.queue.try_send((ms, seq, frames, tags, Instant::now()))
        {
            for probe in failed.new {
                self.meter.miss(probe.id)
            }
            self.counters.depth.fetch_sub(1, Relaxed);
            self.counters.queue_lost.fetch_add(count, Relaxed);
        } else {
            self.counters.peak.fetch_max(depth, Relaxed);
        }
    }
    /// Cumulative counts from the passive loopback witness, not the DMX ports.
    pub fn local_counts(&self) -> [u64; 4] {
        let c = &self.counters;
        let udp = [
            &c.send_error,
            &c.receive_error,
            &c.timeout,
            &c.unexpected,
            &c.unavailable,
        ]
        .into_iter()
        .fold(0_u64, |sum, n| sum.saturating_add(n.load(Relaxed)));
        [
            c.packets.load(Relaxed),
            c.queue_lost.load(Relaxed),
            udp,
            c.ui_drops.load(Relaxed),
        ]
    }
    pub fn stats(&self) -> String {
        let c = &self.counters;
        let queue_lost = c.queue_lost.load(Relaxed);
        let send = c.send_error.load(Relaxed);
        let receive = c.receive_error.load(Relaxed);
        let timeout = c.timeout.load(Relaxed);
        let unexpected = c.unexpected.load(Relaxed);
        let unavailable = c.unavailable.load(Relaxed);
        let udp_lost = send + receive + timeout + unexpected + unavailable;
        format!(
            "packets={} lost={} ui_drops={} max_loop_us={} queue_lost={queue_lost} udp_lost={udp_lost} peak_pending={} max_queue_us={} witness_capacity={QUEUE} late_batches={} max_batch_us={} max_ui_build_us={} probe_send={send} probe_receive={receive} probe_timeout={timeout} probe_unexpected={unexpected} probe_unavailable={unavailable}",
            c.packets.load(Relaxed),
            queue_lost + udp_lost,
            c.ui_drops.load(Relaxed),
            c.latency.load(Relaxed),
            c.peak.load(Relaxed),
            c.wait.load(Relaxed), c.late.load(Relaxed), c.batch.load(Relaxed),c.build.load(Relaxed)
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn each_output_byte_is_exactly_two_lowercase_digits() {
        let slots: Vec<_> = (0..=255).chain(0..=255).collect();
        let line = frame_line(u64::MAX, 32768, &slots);
        use std::fmt::Write;
        let mut expected = String::new();
        for v in slots {
            write!(expected, "{v:02x}").unwrap();
        }
        assert_eq!(line, format!("FRAME {} 32768 {expected}", u64::MAX));
    }
    #[test]
    fn full_and_disconnected_queues_account_for_every_universe() {
        let (queue, rx) = mpsc::sync_channel(1);
        let w = Witness {
            queue,
            counters: Arc::default(),
            meter: Measurements::default(),
        };
        let frames = Frames::from([(1, [1; 512]), (2, [2; 512])]);
        w.submit(0, 1, frames.clone(), Tags::default());
        w.submit(25, 2, frames.clone(), Tags::default());
        assert_eq!(w.counters.queue_lost.load(Relaxed), 2);
        assert_eq!(w.counters.depth.load(Relaxed), 1);
        assert_eq!(w.counters.peak.load(Relaxed), 1);
        assert_eq!(rx.recv().unwrap().1, 1);
        drop(rx);
        w.submit(50, 3, frames, Tags::default());
        assert_eq!(w.counters.queue_lost.load(Relaxed), 4);
        w.counters.record(Failure::Timeout);
        w.counters.record(Failure::Unexpected);
        let report = w.stats();
        assert!(report.contains(" lost=6 "));
        assert!(report.contains(
            " probe_send=0 probe_receive=0 probe_timeout=1 probe_unexpected=1 probe_unavailable=0"
        ));
        assert!(report.contains(" queue_lost=4 udp_lost=2 "));
    }
}
