//! Synthetic packets, operator commands against memory sockets and an
//! independently stepped monotone timeline. No native device is opened.
use super::*;
use crate::net_dmx::tests::{apply, config, parts, read, reject, sacn, Fake};

const OWN: Cid = [0xAA; 16];
const CID: Cid = [0xBB; 16];
const ADDR: u16 = 7962;
const LOCAL: &str = "192.0.2.1/24:41000";
const PEER: &str = "192.0.2.2:41001";
const ID: &str = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB";

fn marker(sequence: u8, address: u16) -> [u8; 49] {
    let mut p = [0; 49];
    p[..16].copy_from_slice(b"\0\x10\0\0ASC-E1.17\0\0\0");
    p[16..22].copy_from_slice(&[0x70, 33, 0, 0, 0, 8]);
    p[22..38].copy_from_slice(&CID);
    p[38..44].copy_from_slice(&[0x70, 11, 0, 0, 0, 1]);
    p[44] = sequence;
    p[45..47].copy_from_slice(&address.to_be_bytes());
    p
}

fn data(universe: u16, seq: u8, level: u8, address: u16, flags: u8) -> Vec<u8> {
    let mut p = sacn(universe, seq, 2);
    p[109..111].copy_from_slice(&address.to_be_bytes());
    p[112] = flags;
    p[126] = level;
    p
}

type Received = (u16, u8, Option<u8>, u64);

struct Rig {
    t: Instant,
    control: Control,
    view: Link,
    driver: Driver,
    monitor: Fake,
    lanes: Vec<Arc<Lane>>,
}

impl Rig {
    fn new(groups: &[(u16, u16, u16)]) -> Self {
        let (mut control, view) = pair(Box::new(|_| Ok(Box::new(Fake::default()))));
        let monitor = Fake::default();
        let driver = Driver::new(Box::new(monitor.clone()), Protocol::Sacn);
        control.revision = 91;
        control.cid = Some(OWN);
        let mut f = Self {
            t: Instant::now(),
            control,
            view,
            driver,
            monitor,
            lanes: Vec::new(),
        };
        for &(first, last, address) in groups {
            f.add(first, last, address, 0);
        }
        f
    }

    fn add(&mut self, first: u16, last: u16, address: u16, ms: u64) {
        let mut cfg = config(Protocol::Sacn, true);
        cfg.slot = self.lanes.len();
        cfg.first = first;
        cfg.last = last;
        let group = self.control.sync_group(cfg, address).unwrap();
        let lane = Arc::new(Lane::configured(
            cfg,
            Some(OWN),
            self.at(ms),
            false,
            Some(group.clone()),
        ));
        self.driver.attach(lane.clone()).unwrap();
        self.control.slots[cfg.slot] = Some(Selection {
            cfg,
            generation: 10 + cfg.slot as u64,
            origin: self.at(ms),
            stats: lane.stats.clone(),
            armed: true,
        });
        group.join(&lane, self.at(ms));
        lane.enabled.store(true, Ordering::Release);
        self.view.shared.lock().unwrap()[cfg.slot] = Some(lane.clone());
        self.lanes.push(lane);
    }

    fn one() -> Self {
        Self::new(&[(1, 2, ADDR)])
    }

    fn at(&self, ms: u64) -> Instant {
        self.t + Duration::from_millis(ms)
    }

    fn packet(&mut self, ms: u64, p: &[u8]) {
        self.driver
            .receive(self.lanes[0].cfg.peer.into(), p, self.at(ms));
    }

    fn sync(&mut self, ms: u64, sequence: u8) {
        self.packet(ms, &marker(sequence, ADDR));
    }
    fn send(&mut self, ms: u64, u: u16, seq: u8, level: u8) {
        self.packet(ms, &data(u, seq, level, ADDR, 0));
    }

    fn capture(&mut self, ms: u64) -> Vec<Received> {
        let cap = self.view.incoming.capacity();
        let mut got = Vec::new();
        let start = self.t;
        self.view.capture(self.at(ms), |frame| {
            assert_eq!(frame.source, Source::Sacn(CID));
            assert!(frame.ordered());
            assert_eq!(frame.ended, frame.values().is_empty());
            got.push((
                frame.universe,
                frame.sequence,
                frame.values().first().copied(),
                frame.at.duration_since(start).as_millis() as u64,
            ));
            1
        });
        assert_eq!(cap, self.view.incoming.capacity());
        assert!(self.monitor.sent().is_empty());
        got
    }

    fn report(&self, ms: u64, expected: &str) {
        assert_eq!(
            self.control.sacn_sync(42, self.at(ms)),
            format!("NET SACNSYNC #42 revision=91 inputs={expected}")
        );
    }
}

#[test]
fn exact_extended_vector_lengths_and_reserved_fields() {
    for address in [1, ADDR, 63999] {
        let p = marker(255, address);
        for n in 0..49 {
            assert!(sacn_sync::Marker::parse(&p[..n]).is_none());
        }
        assert!(sacn_sync::Marker::parse(&[&p[..], &[0]].concat()).is_none());
        assert!(Packet::parse(Protocol::Sacn, &p).is_none());
        for i in 0..49 {
            for bit in 0..8 {
                let mut altered = p;
                altered[i] ^= 1 << bit;
                let valid = match i {
                    22..=37 | 44 | 47 | 48 => true,
                    45 | 46 => {
                        (1..=63999).contains(&u16::from_be_bytes([altered[45], altered[46]]))
                    }
                    _ => false,
                };
                assert_eq!(
                    sacn_sync::Marker::parse(&altered).is_some(),
                    valid,
                    "{i} bit {bit}"
                );
            }
        }
    }
    for address in [0, 64000, 65535] {
        assert!(sacn_sync::Marker::parse(&marker(0, address)).is_none());
    }
    let mut p = marker(0, ADDR);
    p[22..38].fill(0);
    assert!(sacn_sync::Marker::parse(&p).is_none());
    let mut p = marker(222, ADDR);
    p[47..].fill(255);
    let mut f = Rig::one();
    f.packet(0, &p);
    f.report(1, "1@10@7962@SYNC@1@0@1@0@0@0@222@0@0");
}

#[test]
fn data_options_are_gated_and_preview_never_reaches_output() {
    for address in [0, 1, 63999, 64000, 65535] {
        for flags in 0..=255 {
            let p = data(63999, 0, 10, address, flags);
            assert_eq!(
                Packet::parse(Protocol::Sacn, &p).is_some(),
                address == 0 && matches!(flags, 0 | 64)
            );
            assert_eq!(
                Packet::sacn(&p, true).is_some(),
                address <= 63999 && flags & 0x80 == 0
            );
        }
    }
    let mut f = Rig::one();
    f.send(1, 1, 250, 11);
    for flags in [128, 160, 192, 255] {
        f.packet(2, &data(1, 251, 22, ADDR, flags));
    }
    f.packet(3, &data(1, 251, 33, 64000, 0));
    f.packet(4, &data(2, 253, 44, ADDR, 0x1f));
    f.sync(5, 123);
    assert_eq!(f.capture(5), [(1, 250, Some(11), 1), (2, 253, Some(44), 4)]);
    assert_eq!(read(&f.lanes[0].stats.invalid), 5);
    assert_eq!(read(&f.lanes[0].stats.terminated), 0);
}

#[test]
fn both_packet_types_require_the_exact_peer_cid_and_unicast_destination() {
    let mut f = Rig::one();
    f.send(0, 1, 1, 10);
    let peer = f.lanes[0].cfg.peer;
    let destination = Some(multicast::Destination {
        address: Ipv4Addr::new(239, 255, 0, 1),
        index: 2,
    });
    for record in [&marker(1, ADDR)[..], &data(1, 2, 20, ADDR, 0)] {
        for other in ["192.0.2.2:42000", "192.0.2.5:41001", "[::1]:41001"] {
            f.driver.receive(other.parse().unwrap(), record, f.at(1));
        }
        for cid in [OWN, wire::LAB_CID, [0xCD; 16]] {
            let mut p = record.to_vec();
            p[22..38].copy_from_slice(&cid);
            f.packet(1, &p);
        }
        f.driver
            .receive_packet(peer.into(), record, destination, f.at(1));
    }
    f.packet(1, &data(1, 2, 30, ADDR + 1, 0));
    f.packet(1, &data(3, 2, 40, ADDR, 0));
    f.packet(1, &marker(1, ADDR + 1));
    assert_eq!(read(&f.lanes[0].stats.foreign), 17);
    f.report(1, "1@10@7962@WAIT@-@1@0@0@0@0@-@0@0");
    assert!(f.capture(1).is_empty());
    f.sync(2, 1);
    assert_eq!(f.capture(2), [(1, 1, Some(10), 0)]);
}

#[test]
fn first_marker_latest_values_independent_sequences_and_unchanged_universes() {
    let mut f = Rig::one();
    f.send(0, 1, 254, 11);
    f.send(1, 2, 100, 21);
    f.send(2, 1, 255, 12);
    f.send(3, 1, 255, 99); // same data sequence
    f.send(4, 1, 254, 98);
    f.report(4, "1@10@7962@WAIT@-@2@0@0@1@0@-@0@0");
    assert!(f.capture(4).is_empty());
    f.sync(5, 255);
    assert!(f.capture(4).is_empty());
    assert_eq!(f.capture(5), [(1, 255, Some(12), 2), (2, 100, Some(21), 1)]);
    f.send(6, 1, 0, 13);
    f.sync(7, 255); // duplicate marker
    f.sync(8, 236); // signed delta -19
    f.report(8, "1@10@7962@SYNC@3@1@1@1@1@0@255@2@0");
    assert!(f.capture(8).is_empty());
    f.sync(9, 0);
    assert_eq!(f.capture(9), [(1, 0, Some(13), 6)]);
    f.send(10, 2, 103, 23);
    f.sync(11, 3);
    assert_eq!(f.capture(11), [(2, 103, Some(23), 10)]);
    f.report(11, "1@10@7962@SYNC@0@0@3@3@1@0@3@2@2");
    assert_eq!(read(&f.lanes[0].stats.stale), 2);
    assert_eq!(read(&f.lanes[0].stats.lost), 2);
    assert_eq!(read(&f.lanes[0].stats.received), 5);
    assert_eq!(read(&f.lanes[0].stats.applied), 4);
}

#[test]
fn duplicate_or_empty_markers_cannot_delay_or_replay_a_released_image() {
    let mut f = Rig::one();
    f.send(1, 1, 10, 77);
    f.sync(2, 10);
    f.sync(3, 10);
    f.sync(4, 11);
    // A render timestamp already eligible for the first image must not
    // be pushed back by an empty marker processed meanwhile.
    assert_eq!(f.capture(2), [(1, 10, Some(77), 1)]);
    assert!(f.capture(4).is_empty());
    f.report(4, "1@10@7962@SYNC@0@0@2@1@0@0@11@1@0");
}

#[test]
fn loss_boundary_force_flag_fresh_reacquisition_and_address_zero() {
    let mut f = Rig::one();
    // The very first synchronized packet never goes live ahead of its marker,
    // including with the fallback bit set. Address zero is always immediate.
    f.packet(0, &data(1, 1, 11, ADDR, 0x20));
    f.packet(0, &data(2, 1, 21, 0, 0));
    assert_eq!(f.capture(0), [(2, 1, Some(21), 0)]);
    f.sync(1, 80);
    assert_eq!(f.capture(1), [(1, 1, Some(11), 0)]);
    f.packet(2500, &data(2, 2, 22, ADDR, 0x20));
    f.sync(2500, 80); // ignored at +2499 ms
    assert!(f.capture(2500).is_empty());
    f.report(2500, "1@10@7962@SYNC@2499@1@1@1@0@0@80@1@0");
    f.report(2501, "1@10@7962@LOST@2500@0@1@1@1@1@80@1@0");
    // This was already stamped before the timeout. Never release it now.
    f.packet(2500, &data(2, 3, 29, ADDR, 0x20));
    f.packet(2501, &data(1, 2, 12, ADDR, 0));
    f.packet(2501, &data(2, 3, 23, ADDR, 0x20));
    assert_eq!(f.capture(2501), [(2, 3, Some(23), 2501)]);
    f.report(2502, "1@10@7962@LOST@2501@1@1@1@1@1@80@1@0");
    f.sync(2503, 80); // new baseline, accepts the old number
    assert_eq!(f.capture(2503), [(1, 2, Some(12), 2501)]);
    f.report(2504, "1@10@7962@SYNC@1@0@2@2@1@1@80@1@0");
    f.send(2505, 1, 3, 13);
    f.send(2505, 2, 4, 24);
    f.packet(2506, &data(1, 4, 14, 0, 0));
    assert_eq!(f.capture(2506), [(1, 4, Some(14), 2506)]);
    f.sync(2507, 81);
    assert_eq!(f.capture(2507), [(2, 4, Some(24), 2505)]);
    f.sync(5007, 81); // exact boundary without any editor read
    f.report(5007, "1@10@7962@SYNC@0@0@4@3@2@2@81@1@0");
}

#[test]
fn fanout_uses_one_capture_and_separate_authorizations() {
    let mut f = Rig::new(&[(1, 1, ADDR), (4, 5, ADDR), (6, 6, 1)]);
    f.send(1, 1, 5, 51);
    f.send(1, 4, 5, 54);
    f.packet(1, &data(6, 5, 56, 1, 0));
    f.sync(2, 222);
    let lane = f.lanes[0].clone();
    let Mail::SacnSync(g) = &lane.mail else {
        panic!()
    };
    g.while_locked(|| assert!(f.capture(2).is_empty()));
    f.packet(3, &marker(222, 1));
    assert_eq!(f.capture(2), [(1, 5, Some(51), 1), (4, 5, Some(54), 1)]);
    assert_eq!(f.capture(3), [(6, 5, Some(56), 1)]);
    f.report(4,"1@10@7962@SYNC@2@0@1@1@0@0@222@0@0,2@11@7962@SYNC@2@0@1@1@0@0@222@0@0,3@12@1@SYNC@1@0@1@1@0@0@222@0@0");
    f.send(4, 1, 6, 61);
    f.send(4, 4, 6, 64);
    f.sync(5, 223);
    // A later update for just one universe has replaced a member of
    // the first image. Defer coordinated delivery until it is due too.
    f.send(6, 1, 7, 71);
    f.sync(7, 224);
    assert!(f.capture(6).is_empty());
    let mut got = Vec::new();
    f.view.capture(f.at(7), |frame| {
        g.while_locked(|| {});
        assert!(f.control.shared.try_lock().is_err());
        got.push((frame.universe, frame.values()[0]));
        if got.len() == 1 {
            f.driver.fail();
        }
        usize::from(frame.universe == 1)
    });
    assert_eq!(got, [(1, 71), (4, 64)]);
    assert_eq!(read(&f.lanes[0].stats.applied), 2);
    assert_eq!(read(&f.lanes[1].stats.refused), 1);
    assert!(f.capture(8).is_empty());
    f.report(8,"1@10@7962@FAULT@1@0@3@2@1@0@224@0@0,2@11@7962@FAULT@1@0@3@2@0@0@224@0@0,3@12@1@FAULT@5@0@1@1@0@0@222@0@0");
}

#[test]
fn end_beats_pending_ready_repeats_and_new_data_until_withdrawal_is_taken() {
    let mut f = Rig::one();
    f.send(0, 1, 11, 11);
    f.send(0, 2, 20, 20);
    f.sync(1, 0);
    f.packet(2, &data(1, 11, 99, ADDR, 0x40)); // stale termination
    assert_eq!(f.capture(2), [(1, 11, Some(11), 0), (2, 20, Some(20), 0)]);
    f.send(3, 1, 12, 12);
    f.sync(4, 1);
    f.send(5, 1, 13, 13);
    f.packet(6, &data(1, 14, 99, ADDR, 0x60));
    f.packet(7, &data(1, 15, 98, ADDR, 0x40));
    f.packet(8, &data(1, 16, 97, 0, 0x40));
    for seq in 17..=255 {
        f.packet(9, &data(1, seq, 96, 0, 0));
    }
    f.sync(10, 2);
    assert_eq!(f.capture(150), [(1, 14, None, 6)]);
    assert_eq!(read(&f.lanes[0].stats.terminated), 3);
    assert_eq!(read(&f.lanes[0].stats.stale), 1);
    assert_eq!(read(&f.lanes[0].stats.dropped), 243);
    assert!(f.capture(151).is_empty());
    f.send(152, 2, 21, 21);
    f.packet(153, &data(2, 22, 255, 0, 0x40));
    assert_eq!(f.capture(153), [(2, 22, None, 153)]);
}

#[test]
fn exact_age_cutoffs_and_one_tick_regressions_preserve_the_baselines() {
    let mut f = Rig::one();
    f.send(0, 1, 0, 11);
    f.sync(100, 0);
    assert!(f.capture(100).is_empty());
    f.send(101, 1, 1, 12);
    f.sync(200, 1);
    assert_eq!(f.capture(200), [(1, 1, Some(12), 101)]);
    f.send(201, 1, 2, 13);
    f.sync(202, 2);
    assert!(f.capture(301).is_empty());
    let peer = f.lanes[0].cfg.peer.into();
    f.send(302, 1, 3, 14);
    let earlier = f.at(302) - Duration::from_nanos(1);
    f.driver.receive(peer, &marker(3, ADDR), earlier);
    f.driver.receive(peer, &data(1, 4, 15, ADDR, 0), earlier);
    assert!(f.capture(302).is_empty());
    f.sync(302, 3);
    assert_eq!(f.capture(302), [(1, 3, Some(14), 302)]);
    f.report(303, "1@10@7962@SYNC@1@0@4@2@2@0@3@1@0");
    assert_eq!(read(&f.lanes[0].stats.stale), 3);
}

#[test]
fn exhaustive_marker_pairs_independent_from_equal_numbered_data() {
    // Markers and data deliberately address the same universe. A gap >2.5 s
    // starts a fresh epoch for each pair. A second marker is the only way
    // to release the staged frame, so acceptance is observed end-to-end.
    let mut f = Rig::new(&[(1, 1, 1)]);
    let mut ms = 0;
    let mut accepted = 0;
    let mut missed = 0;
    for previous in 0..=255u8 {
        for next in 0..=255u8 {
            f.packet(ms, &marker(previous, 1));
            f.packet(ms + 1, &data(1, next, 77, 1, 0));
            f.packet(ms + 2, &marker(next, 1));
            let delta = (i16::from(next) - i16::from(previous) + 128).rem_euclid(256) - 128;
            let should_pass = delta > 0 || delta <= -20;
            assert_eq!(
                f.capture(ms + 2).len(),
                usize::from(should_pass),
                "marker {previous} → {next}"
            );
            accepted += usize::from(should_pass);
            if (1..=127).contains(&delta) {
                missed += i64::from(delta - 1);
            }
            ms += 2503;
        }
    }
    assert_eq!(accepted, 60416);
    let row = f.control.sacn_sync(0, f.at(ms - 1));
    let fields = row.split('@').collect::<Vec<_>>();
    assert_eq!(fields[6], (65536 + accepted).to_string());
    assert_eq!(fields[7], accepted.to_string());
    assert_eq!(fields[11], "5120");
    assert_eq!(fields[12], missed.to_string());
}

#[test]
fn saturated_ranges_keep_the_latest_128_samples_in_one_capture() {
    let ranges = (0..16u16)
        .map(|i| (i * 8 + 1, i * 8 + 8, ADDR))
        .collect::<Vec<_>>();
    let mut f = Rig::new(&ranges);
    for seq in 1..=24 {
        for universe in (1..=128).rev() {
            f.send(u64::from(seq), universe, seq, seq);
        }
        f.sync(u64::from(seq), seq);
    }
    assert_eq!(
        f.capture(24),
        (1..=128).map(|u| (u, 24, Some(24), 24)).collect::<Vec<_>>()
    );
    assert!(f.capture(24).is_empty());
    for lane in &f.lanes {
        assert_eq!(read(&lane.stats.applied), 8);
        assert_eq!(read(&lane.stats.dropped), 8 * 23);
        assert_eq!(read(&lane.stats.received), 8 * 24);
    }
}

#[test]
fn late_join_and_selective_removal_do_not_reset_or_replay_a_shared_sequence() {
    let mut f = Rig::new(&[(1, 1, ADDR)]);
    f.sync(0, 77);
    f.add(2, 2, ADDR, 1);
    f.send(2, 1, 31, 11);
    f.send(2, 2, 71, 21);
    f.sync(3, 77);
    assert!(f.capture(3).is_empty());
    f.report(
        3,
        "1@10@7962@SYNC@3@1@1@0@0@0@77@1@0,2@11@7962@WAIT@-@1@0@0@0@0@-@1@0",
    );
    f.sync(4, 78);
    f.send(5, 1, 32, 12);
    apply(&mut f.control, "NET OFF 91 1");
    assert!(!f.lanes[0].active());
    assert_eq!(f.capture(5), [(2, 71, Some(21), 2)]);
    f.send(6, 2, 72, 22);
    f.sync(7, 78);
    assert!(f.capture(7).is_empty());
    f.sync(8, 79);
    assert_eq!(f.capture(8), [(2, 72, Some(22), 6)]);
    f.send(9, 2, 73, 23);
    f.sync(9, 80);
    apply(&mut f.control, "NET OFF");
    assert!(f.capture(9).is_empty());
    assert_eq!(
        apply(&mut f.control, "NET SACNSYNC 42"),
        "NET SACNSYNC #42 revision=93 inputs=-"
    );
}

#[test]
fn arm_is_explicit_reserved_to_unicast_and_protected_by_generation() {
    let opens = Arc::new(AtomicU64::new(0));
    let calls = opens.clone();
    let (mut c, _link) = pair(Box::new(move |_| {
        add(&calls, 1);
        Ok(Box::new(Fake::default()))
    }));
    c.multi_open = Box::new(|_| panic!("unexpected multicast registration"));
    assert_eq!(
        apply(&mut c, "NET SACNSYNC 42"),
        "NET SACNSYNC #42 revision=0 inputs=-"
    );
    for bad in [
        "NET SACNSYNC",
        "NET SACNSYNC 18446744073709551616",
        "NET SACNSYNC -1",
    ] {
        reject(&mut c, bad);
    }
    assert!(c
        .command("NET SACNSYNC 71 EXTRA")
        .unwrap_err()
        .starts_with("NET SACNSYNC #71 "));
    apply(&mut c, "NET CID 0 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA");
    for (i, row) in [
        format!("1 IN SACN {LOCAL} {PEER} 1 1 {ID} -"),
        format!("2 IN SACN {LOCAL} {PEER} 2 3 {ID} -"),
        format!("3 IN SACN {LOCAL} 192.0.2.2:41002 4 4 {ID} -"),
        format!("4 IN SACN {LOCAL} {PEER} 5 5 CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC -"),
        format!("5 OUT SACN {LOCAL} 192.0.2.3:41001 6 6 - 90"),
        format!("6 IN SACNMC 192.0.2.1/24:5568 192.0.2.4:5568 7 7 {ID} -"),
        "7 IN ARTNET 192.0.2.1/24:41002 192.0.2.5:41001 8 8 4:4 -".into(),
    ]
    .into_iter()
    .enumerate()
    {
        apply(&mut c, &format!("NET CONFIG {} {row}", i + 1));
    }
    for line in [
        "NET ARM 7 1 SACNSYNC 1",
        "NET ARM 8 1 SACNSYNC",
        "NET ARM 8 1 SACNSYNC 0",
        "NET ARM 8 1 SACNSYNC 64000",
        "NET ARM 8 1 SACNSYNC +10",
        "NET ARM 8 1 SACNSYNC 24 BAD",
        "NET ARM 8 1 ARTSYNC",
        "NET ARM 8 1 DISCOVERY",
        "NET ARM 8 5 SACNSYNC 1",
        "NET ARM 8 6 SACNSYNC 1",
        "NET ARM 8 7 SACNSYNC 1",
        "NET OFF 8 1 SACNSYNC 1",
        "NET DROP 8 1 SACNSYNC 1",
    ] {
        reject(&mut c, line);
    }
    assert_eq!(read(&opens), 0);
    assert_eq!(
        apply(&mut c, "NET ARM 8 1 SACNSYNC 63999"),
        "NET ARM 1 revision=9"
    );
    reject(&mut c, "NET ARM 9 3 SACNSYNC 63999");
    reject(&mut c, "NET ARM 9 4 SACNSYNC 63999");
    apply(&mut c, "NET ARM 9 2 SACNSYNC 63999");
    apply(&mut c, "NET ARM 10 4 SACNSYNC 1");
    apply(&mut c, "NET ARM 11 3");
    assert_eq!(read(&opens), 1);
    assert_eq!(parts(&mut c, 1)[9], "9");
    assert_eq!(apply(&mut c,"NET SACNSYNC 8"),"NET SACNSYNC #8 revision=12 inputs=1@9@63999@WAIT@-@0@0@0@0@0@-@0@0,2@10@63999@WAIT@-@0@0@0@0@0@-@0@0,4@11@1@WAIT@-@0@0@0@0@0@-@0@0");
    apply(&mut c, "NET OFF 12 1");
    apply(&mut c, "NET ARM 13 1");
    reject(&mut c, "NET OFF 12 1");
    let report = apply(&mut c, "NET SACNSYNC 42");
    assert!(report.starts_with("NET SACNSYNC #42 revision=14 inputs=2@10@"));
    assert_eq!(parts(&mut c, 1)[9], "14");
    apply(&mut c, "NET OFF");
    assert_eq!(
        apply(&mut c, "NET SACNSYNC 42"),
        "NET SACNSYNC #42 revision=15 inputs=-"
    );
}

#[test]
fn a_stale_member_cannot_split_the_other_half_of_an_already_released_group() {
    let mut f = Rig::new(&[(1, 1, ADDR), (2, 2, ADDR)]);
    f.send(0, 1, 10, 12);
    f.send(29, 2, 5, 13);
    f.sync(30, 11);
    assert!(f.capture(100).is_empty());
    f.report(
        100,
        "1@10@7962@SYNC@70@0@1@0@1@0@11@0@0,2@11@7962@SYNC@70@0@1@0@1@0@11@0@0",
    );
    // Once expired, a member cannot be resurrected at the next marker.
    f.send(101, 2, 6, 14);
    f.sync(102, 12);
    assert_eq!(f.capture(102), [(2, 6, Some(14), 101)]);
}

#[test]
fn unconfigured_multicast_and_ordinary_lanes_never_admit_extended_packets() {
    // A memory double with an already known, fictional multicast interface.
    struct MulticastMock(Ipv4Addr);
    impl Datagram for MulticastMock {
        fn receive(&self, _: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
            Err(io::ErrorKind::WouldBlock.into())
        }
        fn send(&self, _: &[u8], _: SocketAddrV4) -> io::Result<usize> {
            panic!("unexpected output")
        }
        fn multicast_interface(&self) -> Option<(Ipv4Addr, u32)> {
            Some((self.0, 7))
        }
        fn join(&self, group: Ipv4Addr) -> io::Result<()> {
            assert_eq!(group, *multicast::destination(1).ip());
            Ok(())
        }
        fn leave(&self, group: Ipv4Addr) -> io::Result<()> {
            assert_eq!(group, *multicast::destination(1).ip());
            Ok(())
        }
    }
    for multi in [false, true] {
        let t = Instant::now();
        let mut cfg = config(Protocol::Sacn, true);
        cfg.multicast = multi;
        let socket: Box<dyn Datagram> = if multi {
            Box::new(MulticastMock(*cfg.local.ip()))
        } else {
            Box::new(Fake::default())
        };
        let mut driver = Driver::new(socket, Protocol::Sacn);
        let lane = Arc::new(Lane::new(cfg, Some(OWN), t));
        driver.attach(lane.clone()).unwrap();
        lane.enabled.store(true, Ordering::Release);
        let (_control, mut view) = pair(Box::new(|_| panic!("unexpected bind")));
        view.shared.lock().unwrap()[0] = Some(lane.clone());
        let dest = multi.then_some(multicast::Destination {
            address: *multicast::destination(1).ip(),
            index: 7,
        });
        for p in [
            &data(1, 1, 11, ADDR, 0)[..],
            &marker(1, 1),
            &data(1, 2, 22, 0, 0x20),
        ] {
            driver.receive_packet(cfg.peer.into(), p, dest, t);
        }
        assert_eq!(read(&lane.stats.invalid), 3);
        assert!(lane.active());
        view.capture(t, |_| panic!("profile not authorized"));
        driver.receive_packet(cfg.peer.into(), &data(1, 1, 33, 0, 0), dest, t);
        let mut direct = Vec::new();
        view.capture(t, |frame| {
            direct.push(frame.values()[0]);
            1
        });
        assert_eq!(direct, [33]);
        driver.detach(0).unwrap();
    }
}

#[test]
fn mixed_socket_cannot_promote_a_plain_lane_or_share_a_different_cid() {
    let mut f = Rig::one();
    let mut cfg = f.lanes[0].cfg;
    cfg.slot = 1;
    cfg.first = 3;
    cfg.last = 3;
    let ordinary = Arc::new(Lane::new(cfg, Some(OWN), f.t));
    f.driver.attach(ordinary.clone()).unwrap();
    ordinary.enabled.store(true, Ordering::Release);
    f.view.shared.lock().unwrap()[1] = Some(ordinary.clone());
    f.packet(1, &data(3, 1, 31, ADDR, 0));
    f.sync(2, 1);
    assert!(f.capture(2).is_empty());
    f.packet(3, &data(3, 1, 32, 0, 0));
    assert_eq!(f.capture(3), [(3, 1, Some(32), 3)]);
    assert_eq!(read(&ordinary.stats.received), 1);
    f.report(4, "1@10@7962@SYNC@2@0@1@0@0@0@1@0@0");
}

#[test]
fn marker_loss_does_not_renew_a_route_or_change_the_original_hold() {
    use lanterne::session::Session;
    fn render(f: &mut Rig, show: &mut Session, ms: u64) -> [u8; 2] {
        let start = f.t;
        f.view.capture(f.at(ms), |frame| {
            let Source::Sacn(cid) = frame.source else {
                panic!()
            };
            show.engine.receive_sacn(
                cid,
                frame.universe,
                frame.sequence,
                frame.priority,
                (!frame.ended).then(|| frame.values()),
                frame.at.duration_since(start).as_millis() as u64,
            )
        });
        show.engine.frames(ms)[&3][..2].try_into().unwrap()
    }
    let mut show = Session::default();
    for i in [1, 2] {
        show.execute(&format!("PATCH {i} 3 {i} DIM"), 0).unwrap();
        show.execute(
            &format!("ROUTE {i} DIM SACN {ID} {i} 1 90 HOLD 25 FADE 0"),
            0,
        )
        .unwrap();
    }
    let before = show.encode();
    let mut f = Rig::one();
    f.send(1, 1, 1, 11);
    f.send(9, 2, 2, 22);
    assert_eq!(render(&mut f, &mut show, 11), [0, 0]);
    f.sync(20, 3);
    assert_eq!(render(&mut f, &mut show, 20), [11, 22]);
    assert_eq!(render(&mut f, &mut show, 26), [0, 22]);
    assert_eq!(render(&mut f, &mut show, 34), [0, 0]);
    f.packet(2520, &data(1, 1, 12, ADDR, 0x20));
    assert_eq!(render(&mut f, &mut show, 2520), [0, 0]);
    f.send(2521, 2, 2, 23);
    f.sync(2522, 3);
    assert_eq!(render(&mut f, &mut show, 2522), [0, 0]);
    assert_eq!(read(&f.lanes[0].stats.refused), 2);
    show.execute(&format!("REARM 1 DIM SACN {ID}"), 2523)
        .unwrap();
    assert_eq!(render(&mut f, &mut show, 2523), [0, 0]);
    f.send(2524, 1, 2, 13);
    f.sync(2525, 4);
    assert_eq!(render(&mut f, &mut show, 2525), [13, 0]);
    assert_eq!(show.encode(), before);
}

#[test]
fn pending_expiry_supersession_and_partial_removal_do_not_replay_an_earlier_release() {
    let mut f = Rig::new(&[(1, 1, ADDR), (2, 2, ADDR)]);
    f.send(0, 1, 1, 11);
    f.send(25, 2, 2, 22);
    f.sync(26, 0);
    f.send(60, 2, 3, 23);
    f.sync(62, 1);
    // A different, newer marker authorized the update of universe 2.
    f.report(
        100,
        "1@10@7962@SYNC@38@0@2@0@1@0@1@0@0,2@11@7962@SYNC@38@0@2@0@1@0@1@0@0",
    );
    assert_eq!(f.capture(100), [(2, 3, Some(23), 60)]);
    f.send(110, 1, 2, 12);
    f.send(190, 2, 4, 24);
    f.sync(210, 2); // only fresh pending data can join a new release
    assert_eq!(f.capture(210), [(2, 4, Some(24), 190)]);
    f.send(211, 2, 5, 25);
    f.sync(212, 3);
    f.send(213, 1, 3, 13);
    f.sync(214, 4);
    apply(&mut f.control, "NET OFF 91 1");
    // The released universe of the retired line must neither be delivered
    // nor hold back the other line's still-authorized earlier marker.
    assert_eq!(f.capture(212), [(2, 5, Some(25), 211)]);
    assert!(f.capture(214).is_empty());
}

#[path = "mix_input_tests.rs"]
mod mixed;
