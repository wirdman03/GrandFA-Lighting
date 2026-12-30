//! Sequence history for explicit ArtDmx outputs. No levels, permissions,
//! sockets or mailboxes are shared across generations. Only the editor
//! indexes the history, before attachment and after worker retirement.
use super::*;

const LIMIT: usize = ENDPOINTS * SPAN * 2;
const HOLD: Duration = Duration::from_millis(wire::ARTNET_IDLE_MS);

// Physical is always 0 on output. A change of slot, patch span, prefix or
// local UDP port does not create a new Art-Net source on that interface.
type Key = (Ipv4Addr, SocketAddrV4, u16);

fn keys(cfg: Config) -> impl Iterator<Item = Key> {
    (cfg.first..=cfg.last).map(move |u| (*cfg.local.ip(), cfg.peer, u))
}

struct Entry {
    last: Arc<AtomicU8>,
    retired: Option<Instant>,
}

impl Entry {
    fn protected(&self, now: Instant) -> bool {
        self.retired
            .is_none_or(|at| now.saturating_duration_since(at) < HOLD)
    }
}

#[derive(Default)]
pub(super) struct Ledger(BTreeMap<Key, Entry>);

pub(super) struct Series {
    first: u16,
    counters: Box<[Arc<AtomicU8>]>,
}

impl Series {
    pub(super) fn reserve(&self, universe: u16) -> u8 {
        // Exactly one producer for this peer and universe. Attachment of
        // its successor is serialized with retirement of the old worker.
        let counter = &self.counters[usize::from(universe - self.first)];
        let next = counter.load(Ordering::Relaxed) % 255 + 1;
        counter.store(next, Ordering::Relaxed);
        next
    }
}

impl Ledger {
    /// An unsuccessful open or worker attach cannot consume capacity or
    /// replace the counters of a still-protected stream.
    pub(super) fn prepare(&self, cfg: Config, now: Instant) -> Result<Series> {
        debug_assert!(!cfg.input() && cfg.protocol == Protocol::Art);
        if self.0.len() + cfg.span() > LIMIT {
            let protected = self.0.values().filter(|entry| entry.protected(now)).count();
            let reused = keys(cfg)
                .filter(|key| self.0.get(key).is_some_and(|entry| entry.protected(now)))
                .count();
            if protected + cfg.span() - reused > LIMIT {
                return Err("historique ArtDmx plein, réessayer après 4 s".into());
            }
        }
        Ok(Series {
            first: cfg.first,
            counters: keys(cfg)
                .map(|key| {
                    self.0
                        .get(&key)
                        .map(|entry| entry.last.clone())
                        .unwrap_or_default()
                })
                .collect(),
        })
    }

    pub(super) fn activate(&mut self, cfg: Config, series: &Series, now: Instant) {
        self.0.retain(|_, entry| entry.protected(now));
        for (key, last) in keys(cfg).zip(&series.counters) {
            let previous = self.0.insert(
                key,
                Entry {
                    last: last.clone(),
                    retired: None,
                },
            );
            debug_assert!(previous.is_none_or(|entry| entry.retired.is_some()));
        }
        debug_assert!(self.0.len() <= LIMIT);
    }

    pub(super) fn retire(&mut self, cfg: Config, now: Instant) {
        if cfg.protocol == Protocol::Art && !cfg.input() {
            for key in keys(cfg) {
                if let Some(state) = self.0.get_mut(&key) {
                    state.retired = Some(now);
                }
            }
        }
    }
}

#[cfg(test)]
mod checks {
    use super::*;
    use crate::net_dmx::tests::config;

    #[test]
    fn ring_is_continuous_per_peer_and_interface_after_a_change_of_local_port() {
        let now = Instant::now();
        let mut cfg = config(Protocol::Art, false);
        cfg.first = 32767;
        cfg.last = 32768;
        let mut ledger = Ledger::default();
        let a = ledger.prepare(cfg, now).unwrap();
        ledger.activate(cfg, &a, now);
        for seq in 1..=255 {
            assert_eq!(a.reserve(32768), seq);
        }
        assert_eq!(a.reserve(32767), 1);
        ledger.retire(cfg, now);
        cfg.first = 32768;
        cfg.slot = 9;
        cfg.local.set_port(51500);
        let b = ledger.prepare(cfg, now).unwrap();
        ledger.activate(cfg, &b, now);
        assert_eq!(b.reserve(32768), 1);
        assert_eq!(b.reserve(32768), 2);
        ledger.retire(cfg, now);
        let mut destination = cfg;
        destination.peer.set_port(41002);
        let mut origin = cfg;
        origin.local.set_ip("192.0.2.3".parse().unwrap());
        for other in [destination, origin] {
            let separate = ledger.prepare(other, now).unwrap();
            ledger.activate(other, &separate, now);
            assert_eq!(separate.reserve(32768), 1);
            ledger.retire(other, now);
        }
        let c = ledger.prepare(cfg, now).unwrap();
        ledger.activate(cfg, &c, now);
        assert_eq!(c.reserve(32768), 3);
    }

    #[test]
    fn full_history_protects_recent_and_live_outputs_without_postponing_arms() {
        let start = Instant::now();
        let mut cfg = config(Protocol::Art, false);
        cfg.last = SPAN as u16;
        let mut ledger = Ledger::default();
        let active = ledger.prepare(cfg, start).unwrap();
        ledger.activate(cfg, &active, start);
        assert_eq!(active.reserve(1), 1);
        let mut other = cfg;
        for i in 1..LIMIT / SPAN {
            other.peer.set_port(48000 + i as u16);
            let s = ledger.prepare(other, start).unwrap();
            ledger.activate(other, &s, start);
            assert_eq!(s.reserve(other.last), 1);
            ledger.retire(other, start);
        }
        assert_eq!(ledger.0.len(), LIMIT);
        let mut shifted = other;
        shifted.first = 2;
        shifted.last += 1;
        for at in [start, start + HOLD - Duration::from_nanos(1)] {
            assert!(ledger.prepare(shifted, at).is_err());
            let same = ledger.prepare(other, at).unwrap();
            drop(same); // failed open
            assert_eq!(ledger.0.len(), LIMIT);
        }
        let fresh = ledger.prepare(shifted, start + HOLD).unwrap();
        assert_eq!(ledger.0.len(), LIMIT); // preparation alone doesn't retire anything
        ledger.activate(shifted, &fresh, start + HOLD);
        assert_eq!(ledger.0.len(), SPAN * 2);
        assert_eq!(active.reserve(1), 2);
        assert_eq!(fresh.reserve(other.last), 2);
        assert_eq!(fresh.reserve(shifted.last), 1);
    }
}
