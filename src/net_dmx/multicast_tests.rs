//! No OS sockets or interface queries. The simulated transport exposes
//! membership order, complete destinations, stale packets and injected errors.
use super::*;
use crate::net_dmx::{
    multicast::{destination, Destination, LOSS},
    tests::{apply, config, enabled, parts, read, reject, sacn, until, Fake},
};
use std::collections::BTreeSet;
#[path = "announcement_tests.rs"]
mod announcements;

const CID: &str = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
const SOURCE: &str = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB";
const SECOND: &str = "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC";
const INPUT: &str =
    "1 IN SACNMC 192.0.2.1/24:5568 192.0.2.2:41001 255 256 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB -";
const OUTPUT: &str = "2 OUT SACNMC 192.0.2.1/24:5569 GROUP 511 512 - 90";
const LOCAL: Ipv4Addr = Ipv4Addr::new(192, 0, 2, 1);
const INDEX: u32 = 22;

fn group(u: u16) -> Ipv4Addr {
    *destination(u).ip()
}

fn endpoint(u: u16) -> Destination {
    Destination {
        address: group(u),
        index: INDEX,
    }
}

fn cfg(input: bool, slot: usize, first: u16, last: u16) -> Config {
    let mut cfg = config(Protocol::Sacn, input);
    cfg.slot = slot;
    cfg.multicast = true;
    cfg.local.set_port(if input { 5568 } else { 5569 });
    cfg.first = first;
    cfg.last = last;
    if input {
        cfg.source = Some(Source::Sacn([0xbb + slot as u8; 16]));
    } else {
        cfg.peer = destination(first);
    }
    cfg
}

#[derive(Default)]
struct Trace {
    packets: VecDeque<(SocketAddrV4, Option<Destination>, Vec<u8>)>,
    writes: Vec<(SocketAddrV4, Vec<u8>)>,
    pages: Vec<(SocketAddrV4, Vec<u8>)>,
    page_result: VecDeque<io::Result<usize>>,
    blocked_universe: Option<u16>,
    joined: BTreeSet<Ipv4Addr>,
    joins: Vec<Ipv4Addr>,
    leaves: Vec<Ipv4Addr>,
    reject_join: Option<Ipv4Addr>,
    reject_leave: Option<Ipv4Addr>,
    reject_read: bool,
    reject_write: Option<usize>,
    opened: usize,
    closed: usize,
}

#[derive(Default, Clone)]
struct Memory(Arc<Mutex<Trace>>);

struct Device {
    memory: Memory,
    index: u32,
    address: Ipv4Addr,
}

impl Memory {
    fn with<T>(&self, action: impl FnOnce(&mut Trace) -> T) -> T {
        action(&mut self.0.lock().unwrap_or_else(|p| p.into_inner()))
    }

    fn open(&self) -> Device {
        self.with(|t| t.opened += 1);
        Device {
            memory: self.clone(),
            index: INDEX,
            address: LOCAL,
        }
    }

    fn inject(&self, peer: SocketAddrV4, universe: u16, seq: u8) {
        self.with(|t| {
            t.packets
                .push_back((peer, Some(endpoint(universe)), sacn(universe, seq, 4)))
        });
    }

    fn pair(&self) -> (Control, Link) {
        let (mut c, link) = pair(Box::new(|_| panic!("unexpected unicast open")));
        let mock = self.clone();
        c.multi_open = Box::new(move |cfg| {
            assert!(cfg.multicast);
            assert_eq!(*cfg.local.ip(), LOCAL);
            Ok(Box::new(mock.open()))
        });
        (c, link)
    }
}

impl Drop for Device {
    fn drop(&mut self) {
        self.memory.with(|t| t.closed += 1);
    }
}

impl Datagram for Device {
    fn multicast_interface(&self) -> Option<(Ipv4Addr, u32)> {
        Some((self.address, self.index))
    }

    fn join(&self, group: Ipv4Addr) -> io::Result<()> {
        self.memory.with(|t| {
            t.joins.push(group);
            if t.reject_join == Some(group) {
                return Err(io::ErrorKind::AddrNotAvailable.into());
            }
            assert!(t.joined.insert(group), "duplicate join {group}");
            Ok(())
        })
    }

    fn leave(&self, group: Ipv4Addr) -> io::Result<()> {
        self.memory.with(|t| {
            t.leaves.push(group);
            if t.reject_leave == Some(group) {
                return Err(io::ErrorKind::ConnectionReset.into());
            }
            assert!(t.joined.remove(&group), "unexpected leave {group}");
            Ok(())
        })
    }

    fn send(&self, bytes: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        self.memory.with(|t| {
            t.writes.push((peer, bytes.to_vec()));
            if t.blocked_universe.is_some_and(|u| destination(u) == peer) {
                return Err(io::ErrorKind::WouldBlock.into());
            }
            if t.reject_write == Some(t.writes.len()) {
                return Err(io::ErrorKind::BrokenPipe.into());
            }
            Ok(bytes.len())
        })
    }

    fn announce(&self, page: &announce::Page) -> io::Result<usize> {
        self.memory.with(|t| {
            t.pages.push((page.destination(), page.bytes().to_vec()));
            t.page_result.pop_front().unwrap_or(Ok(page.bytes().len()))
        })
    }

    fn receive(&self, _: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        panic!("must request packet metadata")
    }

    fn packet(&self, bytes: &mut [u8]) -> io::Result<(usize, SocketAddr, Option<Destination>)> {
        self.memory.with(|t| {
            if t.reject_read {
                return Err(io::ErrorKind::InvalidData.into());
            }
            let (sender, dest, packet) = t.packets.pop_front().ok_or(io::ErrorKind::WouldBlock)?;
            let n = bytes.len().min(packet.len());
            bytes[..n].copy_from_slice(&packet[..n]);
            Ok((n, sender.into(), dest))
        })
    }
}

fn fixture(lanes: &[&Arc<Lane>]) -> (Control, Link) {
    let (mut c, view) = start();
    for lane in lanes {
        c.slots[lane.cfg.slot] = Some(Selection {
            cfg: lane.cfg,
            generation: 7,
            origin: lane.origin,
            stats: lane.stats.clone(),
            armed: true,
        });
        c.shared.lock().unwrap()[lane.cfg.slot] = Some((*lane).clone());
    }
    (c, view)
}

#[test]
fn every_universe_maps_to_the_only_allowed_destination() {
    for universe in 1..=63999 {
        let dst = destination(universe);
        assert_eq!(dst.port(), 5568);
        assert_eq!(u32::from(*dst.ip()), 0xefff_0000 + u32::from(universe));
    }
    assert_eq!(destination(1).to_string(), "239.255.0.1:5568");
    assert_eq!(destination(255).to_string(), "239.255.0.255:5568");
    assert_eq!(destination(256).to_string(), "239.255.1.0:5568");
    assert_eq!(destination(63999).to_string(), "239.255.249.255:5568");
}

#[test]
fn manual_configuration_is_side_effect_free_and_group_target_is_not_user_supplied() {
    let (mut c, _) = start();
    assert_eq!(
        apply(&mut c, "NET GROUPS 0"),
        "NET GROUPS #0 revision=0 groups=-"
    );
    reject(&mut c, &format!("NET CONFIG 0 {INPUT}"));
    reject(&mut c, &format!("NET CONFIG 0 {OUTPUT}"));
    for line in [
        "NET GROUPS",
        "NET GROUPS -1",
        "NET GROUPS 1 EXTRA",
        "NET GROUPS 18446744073709551616",
    ] {
        reject(&mut c, line);
    }
    assert!(c
        .command("NET GROUPS 12 EXTRA")
        .unwrap_err()
        .starts_with("NET GROUPS #12 "));
    apply(&mut c, &format!("NET CID 0 {CID}"));
    for suffix in [
        INPUT.replace(":5568 ", ":5569 "),
        INPUT.replace(
            "192.0.2.1/24:5568 192.0.2.2:41001",
            "127.0.0.1/8:5568 127.0.0.2:5568",
        ),
        INPUT.replace("192.0.2.2:41001", "GROUP"),
        INPUT.replace("192.0.2.2:41001", "239.255.0.255:5568"),
        INPUT.replace("192.0.2.2", "192.0.2.1"),
        INPUT.replace(SOURCE, CID),
        INPUT.replace(SOURCE, "4C414E5445524E4581337814A4771209"),
        INPUT.replace("255 256", "63999 64000"),
        INPUT.replace("255 256", "1 17"),
        OUTPUT.replace("GROUP", "192.0.2.2:5568"),
        OUTPUT.replace("GROUP", "239.255.1.255:5568"),
        OUTPUT.replace("SACNMC", "SACN"),
        OUTPUT.replace("192.0.2.1", "0.0.0.0"),
        OUTPUT.replace("192.0.2.1", "192.0.2.255"),
        OUTPUT.replace("192.0.2.1", "224.0.0.5"),
        OUTPUT.replace("511 512", "32768 32769"),
        OUTPUT.replace("511 512", "0 1"),
        OUTPUT.replace(" - 90", " - 201"),
    ] {
        reject(&mut c, &format!("NET CONFIG 1 {suffix}"));
    }
    apply(&mut c, &format!("NET CONFIG 1 {OUTPUT}"));
    apply(&mut c, &format!("NET CONFIG 2 {INPUT}"));
    assert_eq!(
        &parts(&mut c, 1)[..5],
        &["1", "IN", "SACNMC", "192.0.2.1/24:5568", "192.0.2.2:41001"]
    );
    assert_eq!(
        &parts(&mut c, 2)[..5],
        &["2", "OUT", "SACNMC", "192.0.2.1/24:5569", "GROUP"]
    );
    assert_eq!(
        apply(&mut c, "NET GROUPS 6"),
        concat!(
            "NET GROUPS #6 revision=3 groups=",
            "1@255@239.255.0.255:5568@0@READY@-@-@-@0@0@0,",
            "1@256@239.255.1.0:5568@0@READY@-@-@-@0@0@0,",
            "2@511@239.255.1.255:5568@0@READY@-@-@-@0@0@0,",
            "2@512@239.255.2.0:5568@0@READY@-@-@-@0@0@0"
        )
    );
    assert!(c.workers.is_empty());
    // Production multicast entry points are excluded from test builds.
    reject(&mut c, "NET ARM 3 1");
    reject(&mut c, "NET ARM 3 2");
    assert!(c.workers.is_empty());
    apply(&mut c, "NET OFF");
    assert_eq!(
        apply(&mut c, "NET GROUPS 7"),
        "NET GROUPS #7 revision=4 groups=-"
    );
}

#[test]
fn multicast_conflicts_are_symmetric_across_protocols_and_sources() {
    let alternate =
        "3 IN SACNMC 192.0.2.1/24:5568 192.0.2.9:52000 255 256 CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC -";
    for (a, b) in [
        (INPUT, alternate.replace(SECOND, SOURCE)),
        (INPUT, alternate.replace("192.0.2.1/", "192.0.2.5/")),
        (INPUT, alternate.replace("/24:", "/25:")),
        (INPUT, alternate.replace("SACNMC", "SACN")),
        (
            INPUT,
            alternate
                .replace("SACNMC", "SACN")
                .replace(":5568 ", ":5555 ")
                .replace(SECOND, SOURCE),
        ),
        (
            INPUT,
            "2 OUT ARTNET 192.0.2.8/24:5568 192.0.2.4:6454 1 1 - -".into(),
        ),
        (INPUT, OUTPUT.replace(":5569 ", ":5568 ")),
        (
            INPUT,
            "2 OUT SACN 127.0.0.1/8:5570 127.0.0.3:5568 1 1 - 100".into(),
        ),
        (INPUT, OUTPUT.replace("511 512", "256 257")),
        (
            OUTPUT,
            "3 OUT SACN 192.0.2.1/24:5569 192.0.2.8:5568 5 6 - 190".into(),
        ),
        (
            OUTPUT,
            "3 OUT SACN 192.0.2.1/24:5570 192.0.2.8:5568 512 516 - 190".into(),
        ),
        (
            OUTPUT,
            "3 OUT SACNMC 192.0.2.7/24:62000 GROUP 508 511 - 80".into(),
        ),
        (
            OUTPUT,
            "3 IN ARTNET 192.0.2.8/24:6454 192.0.2.4:6454 512 515 2 -".into(),
        ),
    ] {
        for (first, second) in [(a, b.as_str()), (b.as_str(), a)] {
            let (mut c, _) = start();
            apply(&mut c, &format!("NET CID 0 {CID}"));
            apply(&mut c, &format!("NET CONFIG 1 {first}"));
            reject(&mut c, &format!("NET CONFIG 2 {second}"));
        }
    }
    let (mut c, _) = start();
    apply(&mut c, &format!("NET CID 0 {CID}"));
    apply(&mut c, &format!("NET CONFIG 1 {INPUT}"));
    apply(&mut c, &format!("NET CONFIG 2 {alternate}"));
    apply(&mut c, &format!("NET CONFIG 3 {OUTPUT}"));
    apply(
        &mut c,
        "NET CONFIG 4 4 OUT SACNMC 192.0.2.1/24:5569 GROUP 513 515 - 0",
    );
    apply(
        &mut c,
        "NET CONFIG 5 5 OUT SACN 192.0.2.1/24:5570 192.0.2.7:5568 516 516 - 200",
    );
    reject(&mut c, &format!("NET CID 6 {SECOND}"));
}

#[test]
fn socket_reservations_include_stopped_slots_and_both_configuration_orders() {
    let parse = |a: &str, b: &str| (a.parse().unwrap(), b.parse().unwrap());
    let (mut c, _) = start();
    apply(&mut c, &format!("NET CID 0 {CID}"));
    let line = format!("NET CONFIG 1 {INPUT}");
    let free = parse("192.0.2.1:8020", "192.0.2.2:8021");
    let busy = [
        parse("192.0.2.1:5568", "192.0.2.6:8000"),
        parse("192.0.2.7:5568", "192.0.2.6:8000"),
        parse("192.0.2.7:9910", "192.0.2.1:5568"),
        parse("192.0.2.7:9910", "192.0.2.1:8010"),
        parse("192.0.2.2:9999", "192.0.2.7:9900"),
        parse("192.0.2.7:9910", "192.0.2.2:41001"),
        parse("127.0.0.1:5568", "127.0.0.1:9999"),
        parse("127.0.0.1:9100", "127.0.0.3:5568"),
    ];
    for pair in busy {
        let err = c.check_external(Some(&line), &[free, pair]).unwrap_err();
        assert!(err.starts_with("NET CONFIG "));
    }
    for bad in [
        "NET CONFIG 0",
        "NET OFF",
        "SOCKET CONFIG 1",
        "NET CONFIG 1\n",
        "NET CONFIG 1 \u{2000}",
    ] {
        assert!(c
            .check_external(Some(bad), &[])
            .unwrap_err()
            .starts_with("NET CONFIG "));
    }
    assert!(c.check_external(Some(&line), &[free]).is_ok());
    apply(&mut c, &line);
    for pair in busy {
        assert!(c
            .check_external(None, &[pair])
            .unwrap_err()
            .starts_with("SOCKET CONFIG "));
    }
    assert!(c.check_external(None, &[free]).is_ok());
    apply(&mut c, "NET DROP 2 1");
    for pair in busy {
        assert!(c.check_external(None, &[pair]).is_ok());
    }
    let line = "NET CONFIG 3 1 OUT SACNMC 127.0.0.1/8:7000 GROUP 10 12 - 100";
    apply(&mut c, line);
    for pair in [
        parse("127.0.0.1:7000", "127.0.0.1:7001"),
        parse("127.0.0.1:7001", "127.0.0.1:7000"),
    ] {
        assert!(c.check_external(None, &[pair]).is_err());
    }
    assert!(c
        .check_external(None, &[parse("127.0.0.1:7001", "127.0.0.1:7002")])
        .is_ok());
    assert!(c.workers.is_empty());
}

#[test]
fn invalid_interface_or_unicast_factory_cannot_authorize_a_group() {
    let mem = Memory::default();
    let mut wrong = mem.open();
    wrong.address = Ipv4Addr::new(192, 0, 2, 3);
    let mut zero = mem.open();
    zero.index = 0;
    let sockets: [Box<dyn Datagram>; 3] =
        [Box::new(zero), Box::new(wrong), Box::new(Fake::default())];
    for socket in sockets {
        let mut d = Driver::new(socket, Protocol::Sacn);
        for input in [true, false] {
            assert!(d
                .attach(enabled(cfg(input, 0, 1, 2), Instant::now()))
                .is_err());
        }
        assert!(d.ports.is_empty());
    }
    let mut d = Driver::new(Box::new(mem.open()), Protocol::Sacn);
    assert!(d
        .attach(enabled(config(Protocol::Sacn, true), Instant::now()))
        .is_err());
    mem.with(|t| assert!(t.joins.is_empty() && t.writes.is_empty()));
}

#[test]
fn memberships_are_transactional_even_when_one_group_preexists() {
    let mem = Memory::default();
    let mut d = Driver::new(Box::new(mem.open()), Protocol::Sacn);
    let a = enabled(cfg(true, 0, 255, 256), Instant::now());
    let b = enabled(cfg(true, 1, 256, 258), Instant::now());
    d.attach(a.clone()).unwrap();
    mem.with(|t| t.reject_join = Some(group(258)));
    assert!(d.attach(b.clone()).is_err());
    assert!(!d.failed && a.active() && d.ports.len() == 1);
    mem.with(|t| {
        assert_eq!(t.joins, [group(255), group(256), group(257), group(258)]);
        assert_eq!(t.leaves, [group(257)]);
        assert_eq!(t.joined, BTreeSet::from([group(255), group(256)]));
        t.reject_join = None;
    });
    d.attach(b.clone()).unwrap();
    d.detach(a.cfg.slot).unwrap();
    mem.with(|t| {
        assert_eq!(
            t.joined,
            BTreeSet::from([group(256), group(257), group(258)])
        )
    });
    assert!(b.active());
    b.enabled.store(false, Ordering::Release);
    drop(d);
    mem.with(|t| {
        assert_eq!(
            t.leaves,
            [group(257), group(255), group(256), group(257), group(258)]
        );
        assert!(t.joined.is_empty());
        assert_eq!(t.closed, 1);
    });
}

#[test]
fn drain_overflow_or_failed_rollback_never_exposes_partial_memberships() {
    let mem = Memory::default();
    let mut d = Driver::new(Box::new(mem.open()), Protocol::Sacn);
    let a = enabled(cfg(true, 0, 7, 8), Instant::now());
    let b = enabled(cfg(true, 1, 8, 10), Instant::now());
    d.attach(a.clone()).unwrap();
    for seq in 0..DRAIN {
        mem.inject(a.cfg.peer, 7, seq as u8);
    }
    assert!(d.attach(b.clone()).is_err());
    assert_eq!(read(&a.stats.received), DRAIN as u64);
    assert_eq!(read(&b.stats.received), 0);
    mem.with(|t| {
        assert_eq!(t.joined, BTreeSet::from([group(7), group(8)]));
        t.reject_join = Some(group(10));
        t.reject_leave = Some(group(9));
    });
    assert!(d.attach(b).is_err());
    assert!(d.failed);
    assert!(!a.active());
    assert_eq!(read(&a.stats.errors), 1);
    drop(d);
    mem.with(|t| assert_eq!(t.closed, 1));
}

#[test]
fn kernel_destination_interface_pair_and_cid_must_match_simultaneously() {
    let at = Instant::now();
    let mem = Memory::default();
    let mut d = Driver::new(Box::new(mem.open()), Protocol::Sacn);
    let a = enabled(cfg(true, 0, 63998, 63999), at);
    let mut other = cfg(true, 1, 63999, 63999);
    other.source = Some(Source::Sacn([0xcc; 16]));
    let b = enabled(other, at);
    let (status, mut view) = fixture(&[&a, &b]);
    d.attach(a.clone()).unwrap();
    d.attach(b.clone()).unwrap();
    let peer = SocketAddr::V4(a.cfg.peer);
    let payload = sacn(63999, 255, 2);
    for dest in [
        None,
        Some(endpoint(63998)),
        Some(Destination {
            address: LOCAL,
            index: INDEX,
        }),
        Some(Destination {
            address: group(63999),
            index: INDEX + 1,
        }),
        Some(Destination {
            address: group(63999),
            index: 0,
        }),
    ] {
        d.receive_packet(peer, &payload, dest, at);
    }
    let dest = Some(endpoint(63999));
    for wrong in ["192.0.2.2:41000", "192.0.2.3:41001"] {
        d.receive_packet(wrong.parse().unwrap(), &payload, dest, at);
    }
    for cid in [a.cid.unwrap(), wire::LAB_CID, [0x71; 16]] {
        let bytes = wire::sacn_data(63999, 1, 100, cid, &[0; 512]).unwrap();
        d.receive_packet(peer, &bytes, dest, at);
    }
    d.receive_packet(peer, &payload[..127], dest, at);
    for lane in [&a, &b] {
        assert_eq!(read(&lane.stats.received), 0);
        assert_eq!(read(&lane.stats.foreign), 10);
        assert_eq!(read(&lane.stats.invalid), 1);
    }
    assert_eq!(
        status.groups(77, at).matches("@WAIT@-@-@-@0@0@0").count(),
        3
    );
    d.receive_packet(peer, &payload, dest, at);
    d.receive_packet(peer, &payload, dest, at);
    d.receive_packet(peer, &sacn(63999, 2, 3), dest, at);
    let mut other = wire::sacn_data(63999, 0, 0, [0xcc; 16], &[17; 512]).unwrap();
    d.receive_packet(peer, &other, dest, at);
    assert_eq!(read(&a.stats.stale), 1);
    assert_eq!(read(&a.stats.lost), 2);
    assert_eq!(read(&a.stats.received), 2);
    assert_eq!(read(&b.stats.received), 1);
    let mut seen = Vec::new();
    view.capture(at, |f| {
        seen.push((f.source, f.sequence, f.values().len()));
        1
    });
    assert_eq!(
        seen,
        [
            (Source::Sacn([0xbb; 16]), 255, 2),
            (Source::Sacn([0xbb; 16]), 2, 3),
            (Source::Sacn([0xcc; 16]), 0, 512)
        ]
    );
    assert!(status.groups(78, at).contains("@LIVE@0@200@2@2@2@0"));
    assert!(status.groups(78, at).contains("@LIVE@0@0@0@1@0@0"));
    assert_eq!(
        status
            .groups(79, at + LOSS - Duration::from_millis(1))
            .matches("@LIVE@2499")
            .count(),
        2
    );
    assert_eq!(
        status.groups(79, at + LOSS).matches("@LOST@2500").count(),
        2
    );
    // An adjacent old number needs a timeout. END is persistent
    // until a new valid packet, even after another full timeout.
    other[111] = 255;
    d.receive_packet(peer, &other, dest, at + LOSS - Duration::from_nanos(1));
    assert_eq!(read(&b.stats.stale), 1);
    other[112] = 0x40;
    d.receive_packet(peer, &other, dest, at + LOSS);
    assert!(status
        .groups(80, at + 2 * LOSS)
        .contains("@END@2500@0@255@2@0@1"));
    other[112] = 0;
    d.receive_packet(peer, &other, dest, at + 2 * LOSS);
    assert!(status
        .groups(81, at + 2 * LOSS)
        .contains("@LIVE@0@0@255@3@0@1"));
    // Across a large discontinuity the group counter advances without
    // inventing losses. A late end (-19) cannot mutate the group report.
    let resumed = at + 2 * LOSS;
    other[111] = 127;
    d.receive_packet(peer, &other, dest, resumed);
    other[112] = 0x40;
    other[111] = 108;
    d.receive_packet(peer, &other, dest, resumed);
    assert!(status.groups(82, resumed).contains("@LIVE@0@0@127@4@0@1"));
    other[111] = 107;
    d.receive_packet(peer, &other, dest, resumed);
    assert!(status.groups(83, resumed).contains("@END@0@0@107@5@0@2"));
    assert_eq!(read(&b.stats.stale), 2);
    assert_eq!(read(&b.stats.lost), 0);
    mem.with(|t| t.reject_read = true);
    d.step();
    assert!(d.failed);
    assert_eq!(status.groups(84, at).matches("@FAULT@").count(), 3);
    view.capture(at + 2 * LOSS, |_| panic!("faulted generation"));
}

#[test]
fn output_group_matches_payload_even_at_octet_boundary_and_on_all_three_ends() {
    let mem = Memory::default();
    let at = Instant::now();
    let lane = enabled(cfg(false, 0, 255, 256), at);
    let (status, mut view) = fixture(&[&lane]);
    let mut d = Driver::new(Box::new(mem.open()), Protocol::Sacn);
    d.attach(lane.clone()).unwrap();
    let port = d.ports.get_mut(&0).unwrap();
    view.submit(at, &Frames::from([(255, [31; 512]), (256, [32; 512])]));
    port.output(d.socket.as_ref(), at);
    assert_eq!(
        status.groups(1, at).matches("@LIVE@0@190@1@1@0@0").count(),
        2
    );
    let next = at + PERIOD;
    view.submit(next, &Frames::from([(256, [32; 512])]));
    port.output(d.socket.as_ref(), next);
    assert!(status
        .groups(2, next)
        .contains("1@255@239.255.0.255:5568@7@END@0@190@4@4@0@3"));
    assert!(status
        .groups(2, next)
        .contains("1@256@239.255.1.0:5568@7@LIVE@0@190@2@2@0@0"));
    let then = next + PERIOD;
    lane.enabled.store(false, Ordering::Release);
    port.output(d.socket.as_ref(), then);
    let rows = status.groups(3, then);
    assert!(rows.contains("@END@0@190@5@5@0@3"));
    drop(d);
    mem.with(|t| {
        assert!(t.joins.is_empty() && t.leaves.is_empty());
        assert_eq!(t.writes.len(), 9);
        for u in [255, 256] {
            let stream = t
                .writes
                .iter()
                .filter(|(target, _)| *target == destination(u))
                .collect::<Vec<_>>();
            let normal = if u == 255 { 1 } else { 2 };
            assert_eq!(stream.len(), normal + 3);
            for (i, (_, bytes)) in stream.iter().enumerate() {
                assert_eq!(&bytes[113..115], &u.to_be_bytes());
                assert_eq!(&bytes[22..38], &[0xaa; 16]);
                assert_eq!(bytes[108], 190);
                assert_eq!(bytes[111], i as u8 + 1);
                assert_eq!(bytes[112], if i < normal { 0 } else { 0x40 });
                let level = if i >= normal {
                    0
                } else if u == 255 {
                    31
                } else {
                    32
                };
                assert_eq!(&bytes[126..], &[level; 512]);
            }
        }
    });
    assert_eq!(read(&lane.stats.terminated), 6);
    assert_eq!(read(&lane.stats.sent), 3);
}

#[test]
fn failed_termination_does_not_skip_other_groups_or_report_false_delivery() {
    let at = Instant::now();
    let lane = enabled(cfg(false, 0, 32767, 32768), at);
    let (status, mut view) = fixture(&[&lane]);
    let mem = Memory::default();
    let socket = mem.open();
    let mut port = Port::new(lane.clone());
    view.submit(at, &Frames::from([(32767, [55; 512]), (32768, [73; 512])]));
    port.output(&socket, at);
    mem.with(|t| t.reject_write = Some(4));
    port.output(&socket, at + STALL);
    assert_eq!(lane.stats.fault.load(Ordering::Acquire), STALLED);
    assert_eq!(read(&lane.stats.errors), 2);
    assert_eq!(read(&lane.stats.terminated), 5);
    mem.with(|t| assert_eq!(t.writes.len(), 8));
    let rows = status.groups(99, at + STALL);
    assert!(rows.contains("1@32767@239.255.127.255:5568@7@FAULT@0@190@4@3@0@2"));
    assert!(rows.contains("1@32768@239.255.128.0:5568@7@FAULT@0@190@4@4@0@3"));
}

#[test]
fn worker_fault_just_before_publication_is_visible_after_arm() {
    let mem = Memory::default();
    let mut d = Driver::new(Box::new(mem.open()), Protocol::Sacn);
    let lane = Arc::new(Lane::new(
        cfg(true, 0, 250, 251),
        Some([0xaa; 16]),
        Instant::now(),
    ));
    assert!(!lane.active());
    d.attach(lane.clone()).unwrap();
    mem.with(|t| t.reject_read = true);
    d.step();
    assert!(d.failed);
    drop(d);
    lane.enabled.store(true, Ordering::Release);
    assert!(!lane.active());
    assert_eq!(read(&lane.stats.errors), 1);
    mem.with(|t| assert!(t.joined.is_empty()));
}

#[test]
fn editor_worker_handoff_discards_stale_data_and_demands_a_fresh_revision() {
    let mem = Memory::default();
    let (mut c, mut link) = mem.pair();
    let peer = cfg(true, 0, 255, 256).peer;
    apply(&mut c, &format!("NET CID 0 {CID}"));
    apply(&mut c, &format!("NET CONFIG 1 {INPUT}"));
    reject(&mut c, "NET ARM 1 1");
    mem.with(|t| {
        assert_eq!(t.opened, 0);
        t.reject_join = Some(group(256));
    });
    reject(&mut c, "NET ARM 2 1");
    assert!(c.workers.is_empty());
    mem.with(|t| {
        assert_eq!((t.opened, t.closed), (1, 1));
        assert!(t.joined.is_empty());
        t.reject_join = None;
    });
    mem.inject(peer, 255, 1);
    apply(&mut c, "NET ARM 2 1");
    reject(&mut c, "NET ARM 3 1");
    reject(&mut c, "NET DROP 3 1");
    reject(&mut c, &format!("NET CID 3 {SECOND}"));
    assert_eq!(apply(&mut c, "NET GROUPS 1").matches("@3@WAIT@").count(), 2);
    mem.inject(peer, 255, 2);
    until(|| apply(&mut c, "NET GROUPS 2").contains("@200@2@1@0@0"));
    reject(&mut c, "NET OFF 2 1");
    apply(&mut c, "NET OFF 3 1");
    link.capture(Instant::now(), |_| panic!("stale generation after OFF"));
    let rows = apply(&mut c, "NET GROUPS 3");
    assert_eq!(rows.matches("@3@READY@").count(), 2);
    assert!(rows.contains("@200@2@1@0@0"));
    mem.inject(peer, 255, 3);
    apply(&mut c, "NET ARM 4 1");
    assert_eq!(apply(&mut c, "NET GROUPS 4").matches("@5@WAIT@").count(), 2);
    mem.inject(peer, 255, 4);
    until(|| {
        let mut called = false;
        link.capture(Instant::now(), |frame| {
            assert!(!called);
            assert_eq!(frame.sequence, 4);
            called = true;
            1
        });
        called
    });
    assert_eq!(&parts(&mut c, 1)[12..16], &["1", "0", "1", "0"]);
    apply(&mut c, "NET OFF");
    assert!(c.workers.is_empty() && c.slots.iter().all(Option::is_none));
    mem.with(|t| {
        assert_eq!((t.opened, t.closed), (3, 3));
        assert!(t.joined.is_empty());
        assert!(t.writes.is_empty());
    });
}

#[test]
fn shared_multicast_worker_releases_only_unused_groups_and_retires_on_ambiguous_leave() {
    let mem = Memory::default();
    let (mut c, _) = mem.pair();
    apply(&mut c, &format!("NET CID 0 {CID}"));
    apply(&mut c, &format!("NET CONFIG 1 {INPUT}"));
    apply(
        &mut c,
        &format!("NET CONFIG 2 2 IN SACNMC 192.0.2.1/24:5568 192.0.2.4:5568 256 257 {SECOND} -"),
    );
    apply(&mut c, "NET ARM 3 1");
    apply(&mut c, "NET ARM 4 2");
    assert_eq!(c.workers.len(), 1);
    apply(&mut c, "NET OFF 5 1");
    mem.with(|t| {
        assert_eq!(t.opened, 1);
        assert_eq!(t.leaves, [group(255)]);
        assert_eq!(t.joined, BTreeSet::from([group(256), group(257)]));
    });
    apply(&mut c, "NET ARM 6 1");
    mem.with(|t| t.reject_leave = Some(group(257)));
    // OFF must still finish and retire the whole socket. The fault is
    // visible on the other lane and the error counter of the retired lane.
    apply(&mut c, "NET OFF 7 2");
    assert!(c.workers.is_empty());
    assert_eq!(parts(&mut c, 1)[10], "FAULT");
    assert_eq!(parts(&mut c, 2)[10], "READY");
    assert_eq!(parts(&mut c, 2)[21], "1");
    reject(&mut c, "NET ARM 8 2");
    mem.with(|t| assert_eq!(t.closed, 1));
    apply(&mut c, "NET OFF");
}

#[test]
fn ordinary_groups_keep_independent_sequences_across_general_off() {
    let mem = Memory::default();
    let (mut c, mut link) = mem.pair();
    for pass in 0..2 {
        let rev = pass * 4;
        apply(&mut c, &format!("NET CID {rev} {CID}"));
        apply(&mut c, &format!("NET CONFIG {} {OUTPUT}", rev + 1));
        apply(&mut c, &format!("NET ARM {} 2", rev + 2));
        let frames = if pass == 0 {
            Frames::from([(511, [40; 512])])
        } else {
            Frames::from([(511, [0; 512]), (512, [11; 512])])
        };
        link.submit(Instant::now(), &frames);
        until(|| mem.with(|t| t.writes.len() == if pass == 0 { 1 } else { 6 }));
        apply(&mut c, "NET OFF");
    }
    mem.with(|t| {
        assert_eq!(t.closed, 2);
        assert_eq!(t.writes.len(), 12);
        for (universe, limit) in [(511, 8), (512, 4)] {
            let packets: Vec<_> = t
                .writes
                .iter()
                .filter_map(|(peer, p)| (*peer == destination(universe)).then_some(p))
                .collect();
            assert_eq!(packets.len(), limit);
            for (idx, p) in packets.iter().enumerate() {
                assert_eq!(u16::from_be_bytes([p[113], p[114]]), universe);
                assert_eq!(
                    (p[111], p[112]),
                    (idx as u8 + 1, if idx % 4 == 0 { 0 } else { 0x40 })
                );
            }
        }
    });
}

#[test]
fn emergency_off_finishes_all_active_output_groups_before_reply_and_no_late_replay() {
    let mem = Memory::default();
    let (mut c, mut link) = mem.pair();
    apply(&mut c, &format!("NET CID 0 {CID}"));
    apply(&mut c, &format!("NET CONFIG 1 {OUTPUT}"));
    apply(&mut c, "NET ARM 2 2");
    mem.with(|t| assert!(t.writes.is_empty()));
    let frames = Frames::from([(511, [40; 512]), (512, [41; 512])]);
    link.submit(Instant::now(), &frames);
    until(|| mem.with(|t| t.writes.len() == 2));
    apply(&mut c, "NET OFF");
    link.submit(Instant::now(), &frames);
    mem.with(|t| {
        assert_eq!(t.closed, 1);
        assert_eq!(t.writes.len(), 8);
        for universe in [511, 512] {
            assert_eq!(
                t.writes
                    .iter()
                    .filter(|(peer, bytes)| *peer == destination(universe) && bytes[112] == 0x40)
                    .count(),
                3
            );
        }
    });
    assert_eq!(
        apply(&mut c, "NET GROUPS 11"),
        "NET GROUPS #11 revision=4 groups=-"
    );
}

#[test]
fn guide_runs_as_a_dry_configuration_without_any_open() {
    let guide = include_str!("../../docs/sacn-multicast.md");
    let example = guide
        .split_once("```text\n")
        .unwrap()
        .1
        .split_once("\n```")
        .unwrap()
        .0;
    let mem = Memory::default();
    let (mut c, _) = mem.pair();
    let mut count = 0;
    for line in example.lines() {
        assert!(!line.contains(" ARM "));
        let response = apply(&mut c, line);
        match line {
            "NET GROUPS 42" => {
                assert!(response.starts_with("NET GROUPS #42 revision=3 groups="));
                assert_eq!(response.matches("@READY@").count(), 4);
                count += 1;
            }
            "NET GROUPS 43" => {
                assert_eq!(response, "NET GROUPS #43 revision=4 groups=-");
                count += 1;
            }
            _ => (),
        }
    }
    assert_eq!(count, 2);
    mem.with(|t| assert_eq!(t.opened, 0));
}
