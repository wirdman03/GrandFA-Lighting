//! Internal E1.31 witness. No multicast, network interface or remote address.
use crate::loopback::Loopback;
use lanterne::wire::{sacn_data, LAB_CID};
use std::{
    collections::BTreeMap,
    io,
    sync::{
        atomic::{AtomicU64, Ordering::Relaxed},
        mpsc::{sync_channel, SyncSender},
        Arc,
    },
    thread,
};
type Frames = BTreeMap<u16, [u8; 512]>;
#[derive(Default)]
struct Counts {
    sent: AtomicU64,
    terminated: AtomicU64,
    lost: AtomicU64,
    dropped: AtomicU64,
    active: AtomicU64,
}
struct Stream {
    priority: u8,
    sequence: u8,
    last: u64,
    repeats: u8,
    values: [u8; 512],
}
impl Stream {
    fn update(&mut self, ms: u64, priority: u8, data: [u8; 512]) -> bool {
        if priority != self.priority || data != self.values {
            self.repeats = 0;
            self.priority = priority;
            self.values = data;
        } else if self.repeats < 3 {
            self.repeats += 1;
        } else if ms.saturating_sub(self.last) < 900 {
            return false;
        }
        self.last = ms;
        true
    }
    fn packet(&mut self, u: u16, end: bool) -> [u8; 638] {
        let mut p = sacn_data(u, self.sequence, self.priority, LAB_CID, &self.values)
            .expect("validated patch");
        self.sequence = self.sequence.wrapping_add(1);
        if end {
            p[112] = 0x40
        }
        p
    }
}

// Check fixed fields and source identity independently from the encoder.
fn valid(p: &[u8], u: u16, seq: u8, priority: u8, end: bool, values: &[u8; 512]) -> bool {
    p.len() == 638
        && &p[..16] == b"\x00\x10\0\0ASC-E1.17\0\0\0"
        && p[16..22] == [0x72, 0x6e, 0, 0, 0, 4]
        && p[22..38] == LAB_CID
        && p[38..44] == [0x72, 0x58, 0, 0, 0, 2]
        && &p[44..52] == b"Lanterne"
        && p[52..108].iter().all(|&b| b == 0)
        && p[108..113] == [priority, 0, 0, seq, if end { 64 } else { 0 }]
        && p[113..115] == u.to_be_bytes()
        && p[115..126] == [0x72, 11, 2, 161, 0, 0, 0, 1, 2, 1, 0]
        && (end || p[126..] == *values)
}
struct Pair {
    probe: Loopback,
    stats: Arc<Counts>,
}
impl Pair {
    fn send(&mut self, u: u16, s: &mut Stream, end: bool) {
        let seq = s.sequence;
        let p = s.packet(u, end);
        let mut buf = [0; 639];
        let count = if self.probe.exchange(&p, &mut buf).is_err()
            || !valid(&buf[..638], u, seq, s.priority, end, &s.values)
        {
            &self.stats.lost
        } else if end {
            &self.stats.terminated
        } else {
            &self.stats.sent
        };
        count.fetch_add(1, Relaxed);
    }
    fn stop(&mut self, u: u16, s: &mut Stream) {
        for _ in 0..3 {
            self.send(u, s, true)
        }
    }
}

pub struct Mirror {
    priority: Option<u8>,
    queue: SyncSender<(u64, Option<u8>, Frames)>,
    worker: thread::JoinHandle<()>,
    counts: Arc<Counts>,
}
impl Mirror {
    pub fn new() -> io::Result<Self> {
        let counts = Arc::new(Counts::default());
        let mut pair = Pair {
            probe: Loopback::new()?,
            stats: counts.clone(),
        };
        let (queue, items) = sync_channel::<(u64, Option<u8>, Frames)>(2);
        let worker = thread::spawn(move || {
            let mut streams = BTreeMap::new();
            for (ms, priority, frames) in items {
                streams.retain(|&u, s| {
                    if !frames.contains_key(&u) || priority.is_none() {
                        pair.stop(u, s);
                        false
                    } else {
                        true
                    }
                });
                if let Some(priority) = priority {
                    for (u, data) in frames {
                        let s = streams.entry(u).or_insert_with(|| Stream {
                            priority,
                            values: data,
                            sequence: 0,
                            last: 0,
                            repeats: 0,
                        });
                        if s.update(ms, priority, data) {
                            pair.send(u, s, false);
                        }
                    }
                }
                pair.stats.active.store(streams.len() as u64, Relaxed);
            }
            for (u, mut s) in streams {
                pair.stop(u, &mut s)
            }
        });
        Ok(Self {
            priority: None,
            queue,
            worker,
            counts,
        })
    }
    pub fn submit(&self, ms: u64, frames: &Frames) {
        if self.priority.is_some()
            && self
                .queue
                .try_send((ms, self.priority, frames.clone()))
                .is_err()
        {
            self.counts.dropped.fetch_add(1, Relaxed);
        }
    }
    pub fn command(&mut self, line: &str) -> Result<String, String> {
        match line.split_whitespace().collect::<Vec<_>>().as_slice() {
            ["OUTPUT"] => {}
            ["OUTPUT", "SACN", "OFF"] => {
                if self.priority.is_some() {
                    self.queue
                        .try_send((0, None, Frames::new()))
                        .map_err(|_| "arrêt sACN non transmis, file occupée")?;
                    self.priority = None;
                }
            }
            ["OUTPUT", "SACN", p] => {
                let n = p
                    .parse::<u8>()
                    .ok()
                    .filter(|&n| n <= 200)
                    .ok_or("priorité sACN 0..200")?;
                self.priority = Some(n)
            }

            _ => return Err("OUTPUT SACN 0..200 ou OFF".into()),
        }
        let c = &self.counts;
        Ok(format!(
            "OUTPUT artnet=local sacn={} active={} sent={} terminated={} lost={} dropped={}",
            self.priority.map_or("OFF".into(), |v| v.to_string()),
            c.active.load(Relaxed),
            c.sent.load(Relaxed),
            c.terminated.load(Relaxed),
            c.lost.load(Relaxed),
            c.dropped.load(Relaxed)
        ))
    }
    pub fn finish(self) {
        drop(self.queue);
        let _ = self.worker.join();
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn suppress_keep_alive_priority_wrap_and_termination() {
        let mut s = Stream {
            priority: 100,
            values: [1; 512],
            sequence: 255,
            last: 0,
            repeats: 0,
        };
        for t in [0, 25, 50] {
            assert!(s.update(t, 100, [1; 512]));
        }
        assert!(!s.update(949, 100, [1; 512]));
        assert!(s.update(950, 100, [1; 512]));
        assert!(s.update(951, 101, [1; 512]));
        let mut first = s.packet(8, false);
        assert!(valid(&first, 8, 255, 101, false, &s.values));
        for i in 0..638 {
            first[i] ^= 1;
            assert!(!valid(&first, 8, 255, 101, false, &s.values));
            first[i] ^= 1;
        }
        let end = s.packet(8, true);
        assert!(valid(&end, 8, 0, 101, true, &[0; 512]));
        assert!(!valid(&end, 8, 0, 101, false, &s.values));
    }
}
