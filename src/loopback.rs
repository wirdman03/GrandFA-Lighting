//! Private loopback witnesses. Exactly one attempt per sample. A receive
//! timeout can leave the original datagram in flight. Retire both endpoints
//! after an error so an old reply cannot be mistaken for the next sample.
use std::{
    io::{self, ErrorKind},
    net::UdpSocket,
    time::{Duration, Instant},
};

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Failure {
    Send,
    Timeout,
    Receive,
    Unexpected,
    Unavailable,
}

struct Pair {
    tx: UdpSocket,
    rx: UdpSocket,
}

impl Pair {
    fn bind() -> io::Result<Self> {
        let tx = UdpSocket::bind("127.0.0.1:0")?;
        let rx = UdpSocket::bind("127.0.0.1:0")?;
        tx.connect(rx.local_addr()?)?;
        rx.connect(tx.local_addr()?)?;
        tx.set_nonblocking(true)?;
        rx.set_read_timeout(Some(Duration::from_millis(3)))?;
        Ok(Self { tx, rx })
    }

    fn exchange(&self, data: &[u8], buf: &mut [u8]) -> Result<(), Failure> {
        debug_assert!(data.len() < buf.len());
        if self.tx.send(data).ok() != Some(data.len()) {
            return Err(Failure::Send);
        }
        match self.rx.recv(buf) {
            Ok(n) if &buf[..n] == data => Ok(()),
            Ok(_) => Err(Failure::Unexpected),
            Err(e) if matches!(e.kind(), ErrorKind::TimedOut | ErrorKind::WouldBlock) => {
                Err(Failure::Timeout)
            }
            Err(_) => Err(Failure::Receive),
        }
    }
}

pub(crate) struct Loopback {
    pair: Pair,
    dirty: bool,
    last_repair: Option<Instant>,
}

impl Loopback {
    pub(crate) fn new() -> io::Result<Self> {
        Ok(Self {
            pair: Pair::bind()?,
            dirty: false,
            last_repair: None,
        })
    }

    fn replace(&mut self) -> Result<(), Failure> {
        // Permit immediate recovery once. Never allocate a new pair per
        // universe when the host cannot provide working sockets.
        if self
            .last_repair
            .is_some_and(|at| at.elapsed() < Duration::from_millis(25))
        {
            return Err(Failure::Unavailable);
        }
        self.last_repair = Some(Instant::now());
        // Bind first, with both previous endpoints still reserved.
        self.pair = Pair::bind().map_err(|_| Failure::Unavailable)?;
        self.dirty = false;
        Ok(())
    }

    pub(crate) fn exchange(&mut self, data: &[u8], buf: &mut [u8]) -> Result<(), Failure> {
        if self.dirty {
            self.replace()?;
        }
        let result = self.pair.exchange(data, buf);
        self.dirty = result.is_err();
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use lanterne::wire::{art_dmx, sacn_data, LAB_CID};

    #[test]
    fn stale_reply_would_break_each_following_read_without_a_repair() {
        let pair = Pair::bind().unwrap();
        let late = art_dmx(8, 254, &[93; 512]);
        pair.tx.send(&late).unwrap();
        let mut buf = [0; 531];
        let mut previous = late;
        // Reproduce the old behaviour on the same unrepaired socket.
        for u in 1..=8 {
            let current = art_dmx(u, 255, &[u as u8; 512]);
            assert_eq!(pair.exchange(&current, &mut buf), Err(Failure::Unexpected));
            assert_eq!(buf[..530], previous);
            previous = current;
        }
    }

    #[test]
    fn a_stale_reply_costs_one_sample_and_never_shifts_the_following_universes() {
        let mut probe = Loopback::new().unwrap();
        let old = probe.pair.rx.local_addr().unwrap();
        let mut buf = [0; 531];
        probe.pair.tx.send(&art_dmx(8, 254, &[1; 512])).unwrap();
        let first = art_dmx(1, 255, &[2; 512]);
        assert_eq!(probe.exchange(&first, &mut buf), Err(Failure::Unexpected));
        assert!(probe.dirty);
        assert_eq!(probe.pair.rx.local_addr().unwrap(), old);
        for seq in [255, 1, 2] {
            for u in 1..=8 {
                let current = art_dmx(u, seq, &[seq; 512]);
                probe.exchange(&current, &mut buf).unwrap();
                assert_eq!(buf[..530], current);
            }
        }
        assert_ne!(probe.pair.rx.local_addr().unwrap(), old);
    }

    #[test]
    fn sacn_late_end_and_invalid_lengths_stay_out_of_the_new_capture() {
        for n in [1, 637, 638, 639] {
            let mut probe = Loopback::new().unwrap();
            let mut buf = [0; 639];
            let data = sacn_data(42, 0, 120, LAB_CID, &[7; 512]).unwrap();
            let mut invalid = buf;
            invalid[..638].copy_from_slice(&data);
            if n == 638 {
                invalid[112] = 0x40;
            }
            probe.pair.tx.send(&invalid[..n]).unwrap();
            assert_eq!(probe.exchange(&data, &mut buf), Err(Failure::Unexpected));
            let next = sacn_data(42, 1, 120, LAB_CID, &[8; 512]).unwrap();
            probe.exchange(&next, &mut buf).unwrap();
            assert_eq!(buf[..638], next);
        }
    }

    #[test]
    fn repeated_repair_attempts_are_bounded_and_never_reuse_failed_endpoints() {
        let mut probe = Loopback::new().unwrap();
        let old = probe.pair.rx.local_addr().unwrap();
        let packet = art_dmx(1, 1, &[1; 512]);
        let mut buf = [0; 531];
        probe.dirty = true;
        probe.last_repair = Some(Instant::now() + Duration::from_secs(1));
        assert_eq!(probe.exchange(&packet, &mut buf), Err(Failure::Unavailable));
        assert!(probe.dirty);
        assert_eq!(probe.pair.rx.local_addr().unwrap(), old);
        probe.last_repair = Instant::now().checked_sub(Duration::from_millis(25));
        probe.exchange(&packet, &mut buf).unwrap();
        assert_ne!(probe.pair.rx.local_addr().unwrap(), old);
    }
}
