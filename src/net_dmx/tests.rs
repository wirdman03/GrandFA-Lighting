use super::*;

#[test]
fn artdmx_resume_keeps_first_black_across_range_changes_and_full_off() {
    let socket = Fake::default();
    let (mut c, mut view) = fake_pair(socket.clone());
    let peer = "192.0.2.1/24:41000 192.0.2.2:41001";
    let send = |view: &mut Link, n: usize, level: u8| {
        view.submit(
            Instant::now(),
            &Frames::from([(1, [level; 512]), (2, [level; 512])]),
        );
        until(|| socket.sent().len() >= n);
    };
    apply(&mut c, &format!("NET CONFIG 0 1 OUT ARTNET {peer} 1 1 - -"));
    apply(&mut c, &format!("NET CONFIG 1 2 OUT ARTNET {peer} 2 2 - -"));
    apply(&mut c, "NET ARM 2 1");
    apply(&mut c, "NET ARM 3 2");
    for i in 1..=8 {
        send(&mut view, i * 2, 255);
    }
    apply(&mut c, "NET OFF 4 1");
    send(&mut view, 17, 255);
    apply(&mut c, "NET ARM 5 1");
    assert_eq!(socket.sent().len(), 17);
    send(&mut view, 19, 0);
    apply(&mut c, "NET OFF");
    let revision = c.revision;
    assert_eq!(
        apply(&mut c, "NET STATUS 1"),
        format!("NET STATUS #1 revision={revision} cid=- slots=-")
    );
    view.submit(Instant::now(), &Frames::from([(1, [255; 512])]));
    apply(
        &mut c,
        &format!("NET CONFIG {revision} 6 OUT ARTNET {peer} 1 2 - -"),
    );
    apply(&mut c, &format!("NET ARM {} 6", revision + 1));
    assert_eq!(socket.sent().len(), 19);
    send(&mut view, 21, 0);
    apply(&mut c, "NET OFF");
    let sent = socket.sent();
    assert_eq!(sent.len(), 21);
    for u in 1..=2 {
        let packets = sent
            .iter()
            .map(|(_, p)| p)
            .filter(|p| p[14] == u - 1)
            .collect::<Vec<_>>();
        assert_eq!(packets.len(), 9 + usize::from(u));
        for (i, p) in packets.iter().enumerate() {
            let value = if i + 2 < packets.len() { 255 } else { 0 };
            let expected = wire::art_dmx(u16::from(u), i as u8 + 1, &[value; 512]);
            assert_eq!(
                (u, p[12]),
                (u, expected[12]),
                "first fresh black must be ordered"
            );
            assert_eq!(p.as_slice(), expected);
            if i > 0 {
                assert_eq!(wire::artnet_gap(packets[i - 1][12], p[12]), Some(0));
            }
        }
    }
}

#[test]
fn disabled_by_default_and_configuration_alone_does_not_open_a_socket() {
    let (mut c, mut link) = start();
    assert_eq!(
        c.command("NET STATUS 9").unwrap(),
        "NET STATUS #9 revision=0 cid=- slots=-"
    );
    let config = "NET CONFIG 0 1 IN ARTNET 192.0.2.1/24:40001 192.0.2.2:40002 1 1 5 -";
    assert_eq!(c.command(config).unwrap(), "NET CONFIG 1 revision=1");
    assert!(c.workers.is_empty());
    link.submit(Instant::now(), &Frames::new());
    link.capture(Instant::now(), |_| panic!("unexpected input"));
    assert!(c.command("NET ARM 1 1").is_err());
    assert!(c.workers.is_empty());
    assert_eq!(c.command("NET OFF").unwrap(), "NET OFF revision=2");
    assert_eq!(
        c.command("NET STATUS 10").unwrap(),
        "NET STATUS #10 revision=2 cid=- slots=-"
    );
}

#[test]
fn output_timing_is_per_generation_and_preserves_the_status_contract() {
    let socket = Fake::default();
    let (mut c, mut view) = fake_pair(socket.clone());
    assert_eq!(
        apply(&mut c, "NET TIMING 6"),
        "NET TIMING #6 revision=0 skipped=0 outputs=-"
    );
    apply(
        &mut c,
        "NET CONFIG 0 2 IN ARTNET 192.0.2.1/24:42004 192.0.2.2:42007 2 2 9 -",
    );
    apply(
        &mut c,
        "NET CONFIG 1 5 OUT ARTNET 192.0.2.1/24:42000 192.0.2.2:42001 1 1 - -",
    );
    assert_eq!(
        apply(&mut c, "NET TIMING 8"),
        "NET TIMING #8 revision=2 skipped=0 outputs=5@0@0@0@0@0@0@0@0"
    );
    assert!(c.workers.is_empty());
    apply(&mut c, "NET ARM 2 5");
    let lock = c.shared.lock().unwrap();
    let lane = lock[4].as_ref().unwrap().clone();
    view.submit(Instant::now(), &Frames::new());
    drop(lock);
    for (counter, n) in [
        (&lane.stats.submitted, 12),
        (&lane.stats.taken, 10),
        (&lane.stats.contention, 1),
        (&lane.stats.replaced, 2),
        (&lane.stats.blocked, 3),
        (&lane.stats.stale, 4),
        (&lane.stats.max_age_us, 4567),
    ] {
        add(counter, n);
    }
    assert_eq!(
        apply(&mut c, "NET TIMING 9"),
        "NET TIMING #9 revision=3 skipped=1 outputs=5@3@12@10@1@2@3@4@4567"
    );
    assert_eq!(parts(&mut c, 2).len(), 24);
    for cmd in [
        "NET TIMING",
        "NET TIMING -1",
        "NET TIMING 12x",
        "NET TIMING 12 4",
    ] {
        reject(&mut c, cmd);
    }
    assert!(c
        .command("NET TIMING 12 bad")
        .unwrap_err()
        .starts_with("NET TIMING #12 "));
    apply(&mut c, "NET OFF 3 5");
    assert_eq!(
        apply(&mut c, "NET TIMING 11"),
        "NET TIMING #11 revision=4 skipped=1 outputs=5@3@12@10@1@2@3@4@4567"
    );
    apply(&mut c, "NET ARM 4 5");
    assert_eq!(
        apply(&mut c, "NET TIMING 12"),
        "NET TIMING #12 revision=5 skipped=1 outputs=5@5@0@0@0@0@0@0@0"
    );
    assert!(socket.sent().is_empty());
    apply(&mut c, "NET OFF");
    assert_eq!(
        apply(&mut c, "NET TIMING 13"),
        "NET TIMING #13 revision=6 skipped=1 outputs=-"
    );
}

use super::protocol::{Output, Packet, Sequence};
use std::thread;

const OWN: Cid = [0xAA; 16];
const REMOTE: Cid = [0xBB; 16];
const CID: &str = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
const IN_CID: &str = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB";

pub(super) fn apply(c: &mut Control, line: &str) -> String {
    c.command(line)
        .unwrap_or_else(|error| panic!("{line}: {error}"))
}

pub(super) fn reject(c: &mut Control, line: &str) {
    let revision = c.revision;
    let error = c.command(line).expect_err(line);
    assert!(error.starts_with("NET "), "{line}: {error}");
    assert_eq!(revision, c.revision, "{line}");
}

pub(super) fn parts(c: &mut Control, n: usize) -> Vec<String> {
    let response = apply(c, "NET STATUS 17");
    assert!(response.starts_with("NET STATUS #17 revision="));
    let (_, rows) = response.split_once(" slots=").unwrap();
    let row = rows.split(',').nth(n - 1).unwrap();
    let fields = row.split('@').map(str::to_owned).collect::<Vec<_>>();
    assert_eq!(fields.len(), 24, "{response}");
    fields
}

pub(super) fn read(v: &AtomicU64) -> u64 {
    v.load(Ordering::Relaxed)
}

#[test]
fn invalid_commands_addresses_masks_and_ranges_never_open_udp() {
    let (mut c, _) = pair(Box::new(|_| panic!("unexpected bind")));
    for line in [
        "NET",
        "NET BAD 0",
        "NET OFF 0",
        "NET STATUS -1",
        "NET STATUS +1",
        "NET STATUS 18446744073709551616",
        "NET STATUS 1 2",
        "NET DROP 0 1",
        "NET STATUS 1\nNET OFF",
        "NET OFF\r",
        "NET OFF\t",
        "NET é",
        "NET CONFIG 0",
        "NET CONFIG 1",
        "NET ARM 0 0",
        "NET ARM 0 17",
        "NET ARM 0 1",
        "NET CID 0 a",
        "NET CID 0 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAZ",
        "NET CID 0 00000000000000000000000000000000",
        "NET CID 0 4C414E5445524E4581337814A4771209",
        "NET CONFIG 0 1 OUT SACN 192.0.2.1/24:40001 192.0.2.2:40002 1 1 - 100",
    ] {
        reject(&mut c, line);
    }
    reject(&mut c, &"NET OFF ".repeat(130));
    assert!(c
        .command("NET STATUS 42 3")
        .unwrap_err()
        .starts_with("NET STATUS #42 "));
    for addresses in [
        "host/24:1000 192.0.2.2:1001",
        "192.0.2.1/24:1000 pub:1001",
        "0.0.0.0/24:1000 0.0.0.1:1001",
        "0.1.0.1/24:1000 0.1.0.2:1001",
        "192.0.2.1/24:1000 0.0.0.0:1001",
        "192.0.2.1/24:1000 255.255.255.255:1001",
        "192.0.2.1/24:1000 224.0.0.1:1001",
        "239.255.0.1/24:1000 239.255.0.2:1001",
        "192.0.2.1/24:1000 240.0.0.1:1001",
        "192.0.2.1/0:1000 192.0.2.2:1001",
        "192.0.2.1/31:1000 192.0.2.2:1001",
        "192.0.2.1/32:1000 192.0.2.2:1001",
        "192.0.2.1:1000 192.0.2.2:1001",
        "192.0.2.1/24 192.0.2.2:1001",
        "192.0.2.1/24:0 192.0.2.2:1001",
        "192.0.2.1/24:1000 192.0.2.2:0",
        "192.0.2.1/24:65536 192.0.2.2:1001",
        "192.0.2.1/24:1000 192.0.2.2:65536",
        "192.0.2.1/24:1000 192.0.2.2",
        "192.0.2.1/24:1000 192.0.2.2:1001:3",
        "192.0.2.1/24:1000 192.0.3.1:1001",
        "192.0.2.1/24:1000 192.0.2.1:1001",
        "192.0.2.1/24:1000 192.0.2.0:1001",
        "192.0.2.1/30:1000 192.0.2.3:1001",
        "192.0.2.0/24:1000 192.0.2.1:1001",
        "192.0.2.255/24:1000 192.0.2.2:1001",
        "127.0.0.1/8:1000 127.0.0.1:1000",
        "127.0.0.1/1:1000 10.0.0.2:1001",
        "[::1]/24:1000 [::1]:1001",
    ] {
        reject(
            &mut c,
            &format!("NET CONFIG 0 1 OUT ARTNET {addresses} 1 1 - -"),
        );
    }
    let config = "NET CONFIG 0 1 IN ARTNET 192.0.2.1/24:65535 192.0.2.2:1 1 1 1 -";
    for tail in [
        "0 1 1 -",
        "1 0 1 -",
        "7 6 1 -",
        "1 17 1 -",
        "1 1 0 -",
        "1 1 65536 -",
        "1 1 - -",
        "1 1 1:256 -",
        "1 1 1:2:3 -",
        "1 1 1 +0",
        "1 1 1 - extra",
        "32769 32769 1 -",
        "1 1 1 100",
    ] {
        reject(&mut c, &config.replace(" 1 1 1 -", &format!(" {tail}")));
    }
    for (a, b) in [
        (" IN ", " OUT "),
        (" IN ", " IO "),
        (" ARTNET ", " ART "),
        (" 1 IN ", " 17 IN "),
    ] {
        reject(&mut c, &config.replace(a, b));
    }
    assert_eq!(apply(&mut c, config), "NET CONFIG 1 revision=1");
    assert_eq!(parts(&mut c, 1)[7], "1:0");
}

#[test]
fn conflict_matrix_enforces_provenance_and_disjoint_directions() {
    let (mut c, _) = start();
    apply(&mut c, &format!("NET CID 0 {CID}"));
    apply(
        &mut c,
        "NET CONFIG 1 1 IN ARTNET 192.0.2.1/24:40000 192.0.2.2:40001 3 7 1:9 -",
    );
    for config in [
        "IN ARTNET 192.0.2.1/24:40000 192.0.2.2:40001 7 8 2:9 -",
        "IN ARTNET 192.0.2.1/24:40005 192.0.2.3:40001 6 8 1:3 -",
        "IN ARTNET 192.0.2.1/25:40001 192.0.2.3:40001 9 9 2 -",
        "IN ARTNET 192.0.2.2/24:40001 192.0.2.4:40001 9 9 3 -",
        "IN ARTNET 192.0.2.2/24:40005 192.0.2.4:40001 9 9 3 -",
        "OUT ARTNET 192.0.2.4/24:40000 192.0.2.1:40000 9 9 - -",
        "OUT ARTNET 192.0.2.4/24:40000 192.0.2.1:40002 9 9 - -",
        "OUT ARTNET 192.0.2.1/24:40000 192.0.2.4:40001 1 3 - -",
        "OUT SACN 192.0.2.1/24:40003 192.0.2.4:40001 6 10 - 100",
        "OUT SACN 192.0.2.1/24:40000 192.0.2.4:40001 8 10 - 100",
        "OUT SACN 192.0.2.1/24:40003 192.0.2.2:40001 8 10 - 100",
    ] {
        reject(&mut c, &format!("NET CONFIG 2 2 {config}"));
    }
    apply(
        &mut c,
        "NET CONFIG 2 2 IN ARTNET 192.0.2.1/24:40000 192.0.2.2:40001 3 7 65535:255 -",
    );
    apply(
        &mut c,
        "NET CONFIG 3 3 IN ARTNET 192.0.2.1/24:40000 192.0.2.7:40001 3 7 4:9 -",
    );
    apply(
        &mut c,
        "NET CONFIG 4 4 OUT ARTNET 192.0.2.1/24:40000 192.0.2.2:40001 8 20 - -",
    );
    reject(
        &mut c,
        "NET CONFIG 5 5 OUT ARTNET 192.0.2.1/24:40003 192.0.2.2:40001 18 21 - -",
    );
    apply(
        &mut c,
        "NET CONFIG 5 5 OUT ARTNET 192.0.2.1/24:40000 192.0.2.3:40001 18 21 - -",
    );
    apply(
        &mut c,
        "NET CONFIG 6 6 OUT SACN 192.0.2.1/24:40003 192.0.2.3:40004 18 21 - 200",
    );
    assert_eq!(parts(&mut c, 6)[8], "200");
    apply(
        &mut c,
        "NET CONFIG 7 6 OUT SACN 169.254.8.1/30:40003 169.254.8.2:40004 32768 32768 - 0",
    );
    apply(&mut c, "NET DROP 8 5");
    assert_eq!(parts(&mut c, 5)[0], "6");
}

#[test]
fn cid_changing_requires_disarming_preserves_inbound_sources_and_off_is_unconditional() {
    let (mut c, _) = fake_pair(Fake::default());
    assert_eq!(
        apply(&mut c, &format!("NET CID 0 {}", CID.to_lowercase())),
        format!("NET CID revision=1 cid={CID}")
    );
    let prefix = "NET CONFIG 1 1 IN SACN 192.0.2.1/24:42000 192.0.2.2:42001";
    for bad in [
        CID,
        "4C414E5445524E4581337814A4771209",
        "00000000000000000000000000000000",
        "ZZ",
    ] {
        reject(&mut c, &format!("{prefix} 63999 63999 {bad} -"));
    }
    reject(&mut c, &format!("{prefix} 64000 64000 {IN_CID} -"));
    reject(
        &mut c,
        &format!("{} 32769 32769 - 100", prefix.replace(" IN ", " OUT ")),
    );
    reject(
        &mut c,
        &format!("{} 1 1 - 201", prefix.replace(" IN ", " OUT ")),
    );
    apply(&mut c, &format!("{prefix} 63999 63999 {IN_CID} -"));
    reject(&mut c, &format!("NET CID 2 {IN_CID}"));
    apply(&mut c, "NET ARM 2 1");
    for line in [
        "NET CID 3 CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC",
        "NET DROP 3 1",
        "NET OFF 2 1",
        "NET ARM 3 1",
        "NET CONFIG 3 1 OUT ARTNET 192.0.2.1/24:43000 192.0.2.2:43001 1 1 - -",
    ] {
        reject(&mut c, line);
    }
    let row = parts(&mut c, 1);
    assert_eq!(&row[7..12], &[IN_CID, "-", "3", "ARMED", "-"]);
    apply(&mut c, "NET OFF 3 1");
    let row = parts(&mut c, 1);
    assert_eq!(&row[9..12], &["3", "READY", "-"]);
    assert_eq!(row[23], "-");
    reject(&mut c, "NET OFF 4 1");
    apply(&mut c, "NET CID 4 CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC");
    apply(&mut c, "NET ARM 5 1");
    assert_eq!(parts(&mut c, 1)[9], "6");
    c.revision = u64::MAX;
    reject(&mut c, &format!("NET OFF {} 1", u64::MAX));
    assert_eq!(
        apply(&mut c, "NET OFF"),
        format!("NET OFF revision={}", u64::MAX)
    );
    assert!(c.workers.is_empty() && c.cid.is_none());
    assert_eq!(
        apply(&mut c, "NET STATUS 55"),
        format!("NET STATUS #55 revision={} cid=- slots=-", u64::MAX)
    );
}

#[test]
fn aggregate_limit_includes_unarmed_slots_and_replacement_has_no_hidden_cost() {
    let (mut c, _) = start();
    for i in 0..8 {
        apply(
            &mut c,
            &format!(
                "NET CONFIG {i} {} IN ARTNET 192.0.2.1/24:45000 192.0.2.2:45001 1 16 {0}:{0} -",
                i + 1
            ),
        );
    }
    reject(
        &mut c,
        "NET CONFIG 8 9 IN ARTNET 192.0.2.1/24:45000 192.0.2.2:45001 1 1 9:9 -",
    );
    for i in 0..16 {
        apply(
            &mut c,
            &format!(
                "NET CONFIG {} {} IN ARTNET 192.0.2.1/24:45000 192.0.2.2:45001 1 8 {1}:{1} -",
                8 + i,
                i + 1
            ),
        );
    }
    assert_eq!(parts(&mut c, 16)[0], "16");
    reject(
        &mut c,
        "NET CONFIG 24 16 IN ARTNET 192.0.2.1/24:45000 192.0.2.2:45001 1 9 16:16 -",
    );
    assert_eq!(parts(&mut c, 16)[6], "8");
    assert!(apply(&mut c, "NET STATUS 5").len() < 4096);
}

#[derive(Default)]
pub(super) struct Rig {
    pub(super) pending: VecDeque<(SocketAddr, Vec<u8>)>,
    sent: Vec<(SocketAddrV4, Vec<u8>)>,
    pub(super) failures: VecDeque<io::ErrorKind>,
    pub(super) reads: VecDeque<io::Error>,
    pub(super) short_write: bool,
    binds: usize,
}

#[derive(Clone, Default)]
pub(super) struct Fake(pub(super) Arc<Mutex<Rig>>);

impl Fake {
    pub(super) fn inject(&self, peer: SocketAddrV4, bytes: &[u8]) {
        self.0
            .lock()
            .unwrap()
            .pending
            .push_back((peer.into(), bytes.to_vec()));
    }

    pub(super) fn sent(&self) -> Vec<(SocketAddrV4, Vec<u8>)> {
        self.0.lock().unwrap().sent.clone()
    }
}

impl Datagram for Fake {
    fn send(&self, bytes: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        let mut rig = self.0.lock().unwrap();
        if let Some(error) = rig.failures.pop_front() {
            return Err(error.into());
        }
        if std::mem::take(&mut rig.short_write) {
            return Ok(bytes.len().saturating_sub(1));
        }
        rig.sent.push((peer, bytes.to_vec()));
        Ok(bytes.len())
    }

    fn receive(&self, bytes: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        let mut rig = self.0.lock().unwrap();
        if let Some(error) = rig.reads.pop_front() {
            return Err(error);
        }
        let Some((peer, payload)) = rig.pending.pop_front() else {
            return Err(io::ErrorKind::WouldBlock.into());
        };
        let size = bytes.len().min(payload.len());
        bytes[..size].copy_from_slice(&payload[..size]);
        Ok((size, peer))
    }
}

fn fake_pair(socket: Fake) -> (Control, Link) {
    pair(Box::new(move |_| {
        socket.0.lock().unwrap().binds += 1;
        Ok(Box::new(socket.clone()))
    }))
}

pub(super) fn config(protocol: Protocol, input: bool) -> Config {
    Config {
        slot: 0,
        protocol,
        multicast: false,
        local: "192.0.2.1:41000".parse().unwrap(),
        prefix: 24,
        peer: "192.0.2.2:41001".parse().unwrap(),
        first: 1,
        last: 1,
        source: if input {
            Some(match protocol {
                Protocol::Sacn => Source::Sacn(REMOTE),
                Protocol::Art => Source::ArtNet(7),
            })
        } else {
            None
        },
        physical: 0,
        priority: 190,
    }
}

pub(super) fn enabled(cfg: Config, at: Instant) -> Arc<Lane> {
    let port = Arc::new(Lane::new(cfg, Some(OWN), at));
    port.enabled.store(true, Ordering::Release);
    port
}

fn frame(protocol: Protocol, at: Instant, sequence: u8) -> Frame {
    Frame {
        source: config(protocol, true).source.unwrap(),
        at,
        universe: 1,
        sequence,
        priority: 100,
        ended: false,
        data: [150; 512],
        len: 512,
    }
}

pub(super) fn sacn(u: u16, seq: u8, len: usize) -> Vec<u8> {
    let mut b = wire::sacn_data(u, seq, 200, REMOTE, &[0xCD; 512])
        .unwrap()
        .to_vec();
    b.truncate(126 + len);
    for offset in [16, 38, 115] {
        let word = 0x7000u16 | ((b.len() - offset) as u16);
        b[offset..offset + 2].copy_from_slice(&word.to_be_bytes());
    }
    b[123..125].copy_from_slice(&((len + 1) as u16).to_be_bytes());
    b
}

#[test]
fn art_all_even_payloads_and_optional_ordering() {
    let at = Instant::now();
    let data = std::array::from_fn(|i| (i % 251) as u8);
    let source = Source::ArtNet(7);
    for n in 0..=512 {
        let mut packet = wire::art_dmx(32768, 255, &data);
        packet[12] = 0;
        packet[13] = 255;
        packet[16..18].copy_from_slice(&(n as u16).to_be_bytes());
        let parsed = Packet::parse(Protocol::Art, &packet[..18 + n]);
        if n == 0 || n % 2 != 0 {
            assert!(parsed.is_none());
            continue;
        }
        let frame = parsed.unwrap().frame(source, at);
        assert_eq!(frame.values(), &data[..n]);
        assert!(!frame.ordered() && !frame.ended);
        assert_eq!(
            (frame.universe, frame.source, frame.priority, frame.sequence),
            (32768, source, 100, 0)
        );
    }
}

#[test]
fn sacn_all_slot_counts_and_termination_with_wrapped_sequence() {
    let at = Instant::now();
    for n in 0..=512 {
        let mut data = sacn(63999, 0, n);
        data[112] = 0x40;
        let frame = Packet::parse(Protocol::Sacn, &data)
            .unwrap()
            .frame(Source::Sacn(REMOTE), at);
        assert_eq!(frame.values().len(), n);
        assert!(frame.values().iter().all(|v| *v == 0xCD));
        assert_eq!(
            (frame.universe, frame.priority, frame.sequence),
            (63999, 200, 0)
        );
        assert!(frame.ordered() && frame.ended);
    }
    let mut data = sacn(1, 0, 0);
    data[44..48].copy_from_slice("灯\0".as_bytes());
    assert!(Packet::parse(Protocol::Sacn, &data).is_some());
}

#[test]
fn malformed_headers_options_lengths_names_and_protocols_fail_closed() {
    for (proto, other, packet) in [
        (
            Protocol::Art,
            Protocol::Sacn,
            wire::art_dmx(1, 1, &[20; 512]).to_vec(),
        ),
        (Protocol::Sacn, Protocol::Art, sacn(1, 1, 512)),
    ] {
        assert!(Packet::parse(other, &packet).is_none());
        for n in 0..packet.len() {
            assert!(
                Packet::parse(proto, &packet[..n]).is_none(),
                "{proto:?} {n}"
            );
        }
        let mut oversized = packet.clone();
        oversized.push(0);
        assert!(Packet::parse(proto, &oversized).is_none());
    }
    let art = wire::art_dmx(1, 1, &[0; 512]);
    for i in (0..12).chain(15..18) {
        let mut data = art;
        data[i] ^= 0x80;
        assert!(Packet::parse(Protocol::Art, &data).is_none(), "{i}");
    }
    let sacn = sacn(1, 1, 512);
    for i in (0..22).chain(38..44).chain(109..111).chain(115..126) {
        let mut data = sacn.clone();
        data[i] ^= 1;
        assert!(Packet::parse(Protocol::Sacn, &data).is_none(), "{i}");
    }
    for (i, value) in [
        (108, 201),
        (108, 255),
        (112, 0x80),
        (112, 0x20),
        (112, 0xC0),
        (112, 1),
        (113, 255),
        (114, 0),
        (44, 0xFF),
    ] {
        let mut data = sacn.clone();
        data[i] = value;
        assert!(
            Packet::parse(Protocol::Sacn, &data).is_none(),
            "{i} {value}"
        );
    }
    let mut nil = sacn.clone();
    nil[22..38].fill(0);
    assert!(Packet::parse(Protocol::Sacn, &nil).is_none());
    let mut no_nul = sacn;
    no_nul[44..108].fill(b'x');
    assert!(Packet::parse(Protocol::Sacn, &no_nul).is_none());
}

#[test]
fn source_filter_requires_universe_and_physical_or_unique_nonlocal_cid() {
    let at = Instant::now();
    let cfg = config(Protocol::Art, true);
    let lane = enabled(cfg, at);
    for i in 0..=255 {
        let mut data = wire::art_dmx(1, 1, &[30; 512]);
        data[13] = i;
        assert_eq!(
            Packet::parse(Protocol::Art, &data).unwrap().matches(&lane),
            i == cfg.physical
        );
    }
    assert!(
        !Packet::parse(Protocol::Art, &wire::art_dmx(2, 1, &[0; 512]))
            .unwrap()
            .matches(&lane)
    );
    for id in [REMOTE, OWN, wire::LAB_CID, [1; 16]] {
        let mut cfg = config(Protocol::Sacn, true);
        cfg.source = Some(Source::Sacn(id));
        let lane = enabled(cfg, at);
        let data = wire::sacn_data(1, 1, 10, id, &[0; 512]).unwrap();
        assert_eq!(
            Packet::parse(Protocol::Sacn, &data).unwrap().matches(&lane),
            id != OWN && id != wire::LAB_CID
        );
    }
}

#[test]
fn all_sequence_pairs_wrap_gap_detection_and_idle_reacquisition() {
    let initial = Instant::now();
    let at = initial + Duration::from_millis(1);
    for (proto, modulo, idle) in [(Protocol::Art, 255, 4000), (Protocol::Sacn, 256, 2500)] {
        for a in 0..=255u8 {
            let mut start = Sequence::default();
            assert_eq!(start.accept(&frame(proto, at, a)), Some(0));
            let accepted = start;
            assert_eq!(start.accept(&frame(proto, initial, 0)), None);
            assert_eq!(
                start.accept(&frame(proto, at - Duration::from_nanos(1), 0)),
                None
            );
            // Rejection must preserve both the timestamp and the sequence.
            // In particular, ArtDmx sequence zero must not disable ordering.
            assert_eq!(start, accepted);
            for b in 0..=255u8 {
                let mut sequence = start;
                let delta = (u16::from(b) + modulo - u16::from(a)) % modulo;
                let expected = if proto == Protocol::Sacn {
                    // Oracle in the opposite direction, with wide arithmetic.
                    // Candidate B is 0..19 packets behind A, or acceptable.
                    let behind = (u16::from(a) + 256 - u16::from(b)) % 256;
                    match behind {
                        0..=19 => None,
                        20..=128 => Some(0),
                        _ => Some(u64::from(255 - behind)),
                    }
                } else if a == 0 || b == 0 {
                    Some(0)
                } else if (1..128).contains(&delta) {
                    Some(u64::from(delta - 1))
                } else {
                    None
                };
                assert_eq!(
                    sequence.accept(&frame(proto, at, b)),
                    expected,
                    "{proto:?} {a}->{b}"
                );
                if proto == Protocol::Sacn {
                    let mut end = frame(proto, at, b);
                    end.ended = true;
                    let mut ordering = start;
                    assert_eq!(ordering.accept(&end), expected, "termination {a}->{b}");
                }
            }
            if a != 0 || proto == Protocol::Sacn {
                assert_eq!(
                    start.accept(&frame(proto, at + Duration::from_millis(idle - 1), a)),
                    None
                );
                assert_eq!(
                    start.accept(&frame(proto, at + Duration::from_millis(idle), a)),
                    Some(0)
                );
            }
        }
    }
}

#[test]
fn static_output_repetitions_heartbeat_changes_and_idempotent_end() {
    let at = Instant::now();
    let lane = enabled(config(Protocol::Sacn, false), at);
    let socket = Fake::default();
    let mut out = Output::default();
    out.stop(&socket, &lane, 1, at);
    assert!(socket.sent().is_empty());
    for n in 0..10 {
        out.update(&socket, &lane, 1, Some(&[240; 512]), at + n * PERIOD);
    }
    assert_eq!(socket.sent().len(), 4);
    let keepalive = at + 3 * PERIOD + Duration::from_millis(900);
    out.update(
        &socket,
        &lane,
        1,
        Some(&[240; 512]),
        keepalive - Duration::from_millis(1),
    );
    assert_eq!(socket.sent().len(), 4);
    out.update(&socket, &lane, 1, Some(&[240; 512]), keepalive);
    assert_eq!(socket.sent().len(), 5);
    out.update(&socket, &lane, 1, Some(&[255; 512]), keepalive + PERIOD);
    out.update(&socket, &lane, 1, None, keepalive + 2 * PERIOD);
    out.stop(&socket, &lane, 1, keepalive + 3 * PERIOD);
    let sent = socket.sent();
    assert_eq!(sent.len(), 9);
    for (n, (peer, data)) in sent.iter().enumerate() {
        assert_eq!(*peer, lane.cfg.peer);
        assert_eq!(&data[22..38], &OWN);
        assert_eq!(data[108], 190);
        assert_eq!(data[111], n as u8 + 1);
        assert_eq!(data[112], if n >= 6 { 0x40 } else { 0 });
        let value = match n {
            0..=4 => 240,
            5 => 255,
            _ => 0,
        };
        assert!(data[126..].iter().all(|v| *v == value));
    }
    assert_eq!(read(&lane.stats.sent), 6);
    assert_eq!(read(&lane.stats.terminated), 3);
    out.update(&socket, &lane, 1, Some(&[0; 512]), keepalive + 4 * PERIOD);
    assert_eq!(socket.sent()[9].1[111], 10);
}

#[test]
fn sequence_is_independent_per_stream_and_art_never_sends_disable_or_end() {
    let at = Instant::now();
    for protocol in [Protocol::Sacn, Protocol::Art] {
        let lane = enabled(config(protocol, false), at);
        let socket = Fake::default();
        let mut out = Output::default();
        let mut other = Output::default();
        for n in 0..260 {
            out.update(&socket, &lane, 1, Some(&[n as u8; 512]), at + n * PERIOD);
        }
        other.update(&socket, &lane, 2, Some(&[25; 512]), at + 261 * PERIOD);
        out.stop(&socket, &lane, 1, at + 262 * PERIOD);
        let sent = socket.sent();
        let index = if protocol == Protocol::Art { 12 } else { 111 };
        assert_eq!(sent[260].1[index], 1);
        assert_eq!(sent[254].1[index], 255);
        assert_eq!(sent[255].1[index], u8::from(protocol == Protocol::Art));
        assert_eq!(
            sent.len(),
            if protocol == Protocol::Art { 261 } else { 264 }
        );
        if protocol == Protocol::Art {
            assert!(sent.iter().all(|(_, packet)| packet[12] != 0));
        }
    }
}

pub(super) fn until(mut test: impl FnMut() -> bool) {
    let deadline = Instant::now() + Duration::from_secs(2);
    while !test() {
        assert!(Instant::now() < deadline, "worker deadline exceeded");
        thread::yield_now();
    }
}

#[test]
fn arm_is_explicit_and_consumes_only_newly_delivered_datagrams() {
    let socket = Fake::default();
    let peer = config(Protocol::Art, true).peer;
    let (mut c, mut link) = fake_pair(socket.clone());
    let old = wire::art_dmx(1, 1, &[111; 512]);
    socket.inject(peer, &old);
    apply(
        &mut c,
        "NET CONFIG 0 1 IN ARTNET 192.0.2.1/24:41000 192.0.2.2:41001 1 1 9 -",
    );
    assert_eq!(socket.0.lock().unwrap().binds, 0);
    apply(&mut c, "NET ARM 1 1");
    let slot = c.slots[0].as_ref().unwrap();
    let stats = slot.stats.clone();
    assert_eq!(read(&stats.received), 0);
    socket.inject(peer, &old);
    until(|| read(&stats.received) == 1);
    apply(&mut c, "NET OFF 2 1");
    link.capture(Instant::now(), |_| panic!("retired generation"));
    let row = parts(&mut c, 1);
    assert_eq!(&row[9..11], &["2", "READY"]);
    assert_eq!(row[12], "1");
    assert!(row[11].parse::<u64>().is_ok());
    apply(&mut c, "NET ARM 3 1");
    assert_eq!(parts(&mut c, 1)[12], "0");
    socket.inject(peer, &wire::art_dmx(1, 1, &[222; 512]));
    let mut applied = 0;
    until(|| {
        link.capture(Instant::now(), |f| {
            assert_eq!(f.source, Source::ArtNet(9));
            assert_eq!(f.values(), &[222; 512]);
            applied += 1;
            4
        });
        applied == 1
    });
    assert_eq!(parts(&mut c, 1)[14], "1");
    assert_eq!(socket.0.lock().unwrap().binds, 2);
    assert!(socket.sent().is_empty());
    c.off();
}

#[path = "loopback_tests.rs"]
mod loopback;

#[test]
fn counters_saturate_and_maximal_status_stays_inside_editor_reply_limit() {
    let (mut c, _) = start();
    apply(&mut c, &format!("NET CID 0 {CID}"));
    for n in 1..=ENDPOINTS {
        let remote = format!("{n:032X}");
        apply(&mut c,&format!("NET CONFIG {n} {n} IN SACN 192.0.2.1/24:49000 192.0.2.2:49001 63992 63999 {remote} -"));
        let record = c.slots[n - 1].as_mut().unwrap();
        record.generation = u64::MAX;
        record.armed = true;
        let s = &record.stats;
        for counter in [
            &s.received,
            &s.sent,
            &s.applied,
            &s.refused,
            &s.invalid,
            &s.foreign,
            &s.stale,
            &s.lost,
            &s.dropped,
            &s.errors,
            &s.terminated,
        ] {
            add(counter, u64::MAX - 1);
            add(counter, 42);
            assert_eq!(read(counter), u64::MAX);
        }
        s.mark(record.origin, record.origin);
        s.fail(STALLED);
        s.fail(IO);
    }
    c.revision = u64::MAX;
    let status = apply(&mut c, &format!("NET STATUS {}", u64::MAX));
    assert!(status.len() + 4 <= 32768);
    let row = parts(&mut c, 16);
    assert_eq!(row[10], "FAULT");
    assert_eq!(row[23], "STALL");
    assert!(row[12..23].iter().all(|n| n.parse::<u64>() == Ok(u64::MAX)));
    c.off();
}

#[test]
fn emergency_off_joins_all_sockets_and_does_not_duplicate_end_on_drop() {
    let socket = Fake::default();
    let (mut c, mut view) = fake_pair(socket.clone());
    apply(&mut c, &format!("NET CID 0 {CID}"));
    for n in 1..=ENDPOINTS {
        let begin = 8 * (n - 1) + 1;
        apply(
            &mut c,
            &format!(
                "NET CONFIG {n} {n} OUT SACN 192.0.2.1/24:{} 192.0.2.2:49001 {begin} {} - 100",
                49000 + n,
                begin + 7
            ),
        );
    }
    for n in 1..=ENDPOINTS {
        apply(&mut c, &format!("NET ARM {} {n}", n + ENDPOINTS));
    }
    let frames: Frames = (1..=UNIVERSES as u16)
        .map(|u| (u, [u as u8; 512]))
        .collect();
    assert_eq!(socket.0.lock().unwrap().binds, ENDPOINTS);
    assert!(socket.sent().is_empty());
    view.submit(Instant::now(), &frames);
    until(|| socket.0.lock().unwrap().sent.len() == UNIVERSES);
    c.off();
    assert!(c.workers.is_empty() && c.slots.iter().all(Option::is_none));
    view.submit(Instant::now(), &frames);
    drop(c);
    let sent = socket.sent();
    assert_eq!(sent.len(), 4 * UNIVERSES);
    let mut count = [0; UNIVERSES];
    for (_, bytes) in sent {
        let u = usize::from(u16::from_be_bytes([bytes[113], bytes[114]]));
        count[u - 1] += 1;
        assert_eq!(count[u - 1], bytes[111]);
        if bytes[111] == 1 {
            assert_eq!(bytes[112], 0);
            assert!(bytes[126..].iter().all(|b| *b == u as u8));
        } else {
            assert_eq!(bytes[112], 0x40);
            assert!(bytes[126..].iter().all(|b| *b == 0));
        }
    }
    assert_eq!(count, [4; UNIVERSES]);
}

#[test]
fn synchronous_control_reports_socket_failure_until_explicit_off_and_arm() {
    let socket = Fake::default();
    let (mut c, mut view) = fake_pair(socket.clone());
    apply(
        &mut c,
        "NET CONFIG 0 1 OUT ARTNET 192.0.2.1/24:42000 192.0.2.2:42001 1 1 - -",
    );
    apply(&mut c, "NET ARM 1 1");
    socket.0.lock().unwrap().short_write = true;
    view.submit(Instant::now(), &Frames::from([(1, [55; 512])]));
    let stats = c.slots[0].as_ref().unwrap().stats.clone();
    until(|| read(&stats.errors) == 1);
    let row = parts(&mut c, 1);
    assert_eq!(&row[9..12], &["2", "FAULT", "-"]);
    assert_eq!(&row[21..24], &["1", "0", "IO"]);
    reject(&mut c, "NET ARM 2 1");
    reject(&mut c, "NET DROP 2 1");
    apply(&mut c, "NET OFF 2 1");
    assert_eq!(parts(&mut c, 1)[21], "1");
    apply(&mut c, "NET ARM 3 1");
    let row = parts(&mut c, 1);
    assert_eq!(row[9], "4");
    assert_eq!(row[21], "0");
    view.submit(Instant::now(), &Frames::from([(1, [75; 512])]));
    until(|| !socket.0.lock().unwrap().sent.is_empty());
    c.off();
    assert_eq!(socket.sent().len(), 1);
    assert_eq!(socket.sent()[0].1[18], 75);
}

#[test]
fn documented_setup_is_replayable_without_opening_any_socket() {
    let (mut c, _) = pair(Box::new(|_| panic!("example must stay offline")));
    let doc = include_str!("../../docs/net-dmx.md");
    let dialogue = doc
        .split("```text\n")
        .nth(1)
        .unwrap()
        .split("```")
        .next()
        .unwrap();
    let mut replies = Vec::new();
    for line in dialogue.lines() {
        replies.push(apply(&mut c, line));
    }
    assert_eq!(replies.len(), 11);
    assert_eq!(replies[0], "NET STATUS #10 revision=0 cid=- slots=-");
    assert!(replies[5]
        .starts_with("NET STATUS #11 revision=4 cid=E1C149ACE86641AA90463A8595D87210 slots="));
    assert_eq!(replies[5].matches("@0@READY@-@").count(), 3);
    assert_eq!(replies[10], "NET STATUS #12 revision=8 cid=- slots=-");
}
