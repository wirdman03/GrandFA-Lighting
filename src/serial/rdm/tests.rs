//! In-memory responders. No widget, operating-system calls or sleeps.
use super::*;
use std::collections::BTreeSet;

const PRO: Uid = [0x45, 0x4e, 0x12, 0x34, 0x56, 0x78];
const A: Uid = [0x12, 0x34, 1, 2, 3, 4];
const B: Uid = [0x12, 0x34, 1, 2, 3, 5];
const C: Uid = [0x71, 0x22, 0x44, 0x77, 1, 2];
const DETAILS: [u8; 19] = [
    1, 0, 0xab, 0xcd, 1, 2, 9, 8, 7, 6, 0, 12, 2, 4, 1, 42, 0, 0, 12,
];

fn checksum(data: &[u8]) -> [u8; 2] {
    data.iter()
        .map(|&byte| byte as u16)
        .sum::<u16>()
        .to_be_bytes()
}

fn reply(req: &[u8], kind: u8, data: &[u8]) -> Vec<u8> {
    let mut bytes = vec![0xcc, 1, (24 + data.len()) as u8];
    bytes.extend(PRO);
    bytes.extend_from_slice(&req[3..9]);
    // A nonzero message count is valid. It must not initiate a queued read.
    bytes.extend([
        req[15],
        kind,
        7,
        0,
        0,
        req[20] + 1,
        req[21],
        req[22],
        data.len() as u8,
    ]);
    bytes.extend_from_slice(data);
    bytes.extend(checksum(&bytes));
    bytes
}

fn dub(id: Uid) -> Vec<u8> {
    // Each masked pair sums to 255 + its original byte.
    let sum = id.iter().fold(6 * 255u16, |s, &b| s + b as u16);
    let mut bytes = vec![0xfe; 7];
    bytes.push(0xaa);
    for b in id.into_iter().chain(sum.to_be_bytes()) {
        bytes.extend([0xaa | b, 0x55 | b]);
    }
    bytes
}

fn pid(req: &[u8]) -> u16 {
    u16::from_be_bytes([req[21], req[22]])
}

fn check_request(label: u8, req: &[u8], n: usize) {
    assert!(n < 4096);
    assert_eq!(&req[..3], &[0xcc, 1, (req.len() - 2) as u8]);
    assert_eq!(&req[9..15], &PRO);
    assert_eq!(&req[15..20], &[n as u8, 1, 0, 0, 0]);
    assert_eq!(&req[req.len() - 2..], &checksum(&req[..req.len() - 2]));
    let (class, len, widget) = match pid(req) {
        1 => (0x10, 12, 11),
        2 | 3 => (0x10, 0, 7),
        0x60 | 0x81 | 0x80 | 0x82 => (0x20, 0, 7),
        0xe1 => (0x20, 1, 7),
        other => panic!("unexpected PID {other:04x}"),
    };
    assert_eq!((req[20], req[23], label), (class, len, widget));
    assert_eq!(req.len(), 26 + len as usize);
    assert_eq!(req[3..9] == [0xff; 6], matches!(pid(req), 1 | 3));
    if pid(req) == 1 {
        assert!(req[24..30] <= req[30..36]);
    }
}

struct Bus {
    ids: Vec<Uid>,
    muted: BTreeSet<Uid>,
    calls: Vec<Vec<u8>>,
}

impl Bus {
    fn new(ids: &[Uid]) -> Self {
        Self {
            ids: ids.to_vec(),
            muted: BTreeSet::new(),
            calls: vec![],
        }
    }

    fn ask(&mut self, label: u8, req: &[u8]) -> Option<Vec<u8>> {
        check_request(label, req, self.calls.len());
        self.calls.push(req.to_vec());
        let id: Uid = req[3..9].try_into().unwrap();
        match pid(req) {
            3 => {
                self.muted.clear();
                None
            }
            1 => {
                let mut active = self.ids.iter().filter(|uid| {
                    req[24..30] <= uid[..] && uid[..] <= req[30..36] && !self.muted.contains(*uid)
                });
                let first = active.next()?;
                Some(if active.next().is_some() {
                    vec![]
                } else {
                    dub(*first)
                })
            }
            2 => {
                assert!(self.ids.contains(&id));
                self.muted.insert(id);
                Some(reply(req, 0, &[0, 0]))
            }
            p => {
                assert!(self.muted.contains(&id));
                let data: &[u8] = match p {
                    0x60 => &DETAILS,
                    0x81 if id == C => b"Nord",
                    0x81 => b"Est",
                    0x80 => b"Lueur",
                    0x82 => b"Face\0padding",
                    0xe1 => {
                        assert_eq!(req[24], 2);
                        b"\x02\0\x0cEtendu"
                    }
                    _ => unreachable!(),
                };
                Some(reply(req, 0, data))
            }
        }
    }

    fn run(&mut self) -> Report {
        let report = discover(PRO, |l, q| Ok(self.ask(l, q))).unwrap();
        self.clean();
        report
    }

    fn clean(&self) {
        assert!(self.muted.is_empty());
        assert_eq!(pid(&self.calls[0]), 3);
        assert_eq!(pid(self.calls.last().unwrap()), 3);
        assert_eq!(self.calls.iter().filter(|q| pid(q) == 3).count(), 2);
    }
}

#[test]
fn wire_vectors_and_single_responder() {
    let mut bus = Bus::new(&[A]);
    let result = bus.run();
    assert_eq!(
        result,
        Report {
            firmware: None,
            incomplete: false,
            devices: vec![Device {
                uid: A,
                manufacturer: "Est".into(),
                model: "Lueur".into(),
                label: "Face".into(),
                address: 298,
                footprint: 12,
                personality: 2,
                personalities: 4,
                mode: "Etendu".into(),
                model_id: 0xabcd,
                category: 0x0102,
            }]
        }
    );
    assert_eq!(bus.calls.len(), 12);
    let expected = [
        (0, "cc 01 18 ff ff ff ff ff ff 45 4e 12 34 56 78 00 01 00 00 00 10 00 03 00 08 9a"),
        (1, "cc 01 24 ff ff ff ff ff ff 45 4e 12 34 56 78 01 01 00 00 00 10 00 01 0c 00 00 00 00 00 00 ff ff ff ff ff fe 0e aa"),
        (2, "cc 01 18 12 34 01 02 03 04 45 4e 12 34 56 78 02 01 00 00 00 10 00 02 00 02 f1"),
        (6, "cc 01 18 12 34 01 02 03 04 45 4e 12 34 56 78 06 01 00 00 00 20 00 60 00 03 63"),
    ];
    for (n, hex) in expected {
        let wire = hex
            .split_whitespace()
            .map(|b| u8::from_str_radix(b, 16).unwrap())
            .collect::<Vec<_>>();
        assert_eq!(bus.calls[n], wire);
    }
    assert_eq!(&bus.calls[1][24..36], &bus.calls[3][24..36]);
}

#[test]
fn masks_delimiter_and_checksum_are_independently_required() {
    let suffix = [
        0xaa, 0xba, 0x57, 0xbe, 0x75, 0xab, 0x55, 0xaa, 0x57, 0xab, 0x57, 0xae, 0x55, 0xae, 0x57,
        0xea, 0x5f,
    ];
    let frame = dub(A);
    assert_eq!(&frame[7..], &suffix);
    for drop in 0..=7 {
        assert_eq!(branch_uid(&frame[drop..]), Some(A));
    }
    for len in 0..frame.len() {
        assert!(branch_uid(&frame[..len]).is_none());
    }
    for i in 0..frame.len() {
        for bit in 0..8 {
            let mut bad = frame.clone();
            bad[i] ^= 1 << bit;
            assert!(branch_uid(&bad).is_none());
        }
    }
    assert!(branch_uid(&[&[0xfe][..], &frame].concat()).is_none());
    // The bytewise AND and checksum still agree if this mandatory padding bit
    // in the encoded checksum is lost. Reject such a collision anyway.
    let mut bad = frame;
    bad[20] &= !0x80;
    assert!(branch_uid(&bad).is_none());
}

#[test]
fn silence_and_rejected_controllers_cannot_create_devices() {
    let mut bus = Bus::new(&[]);
    assert_eq!(bus.run(), Report::default());
    assert_eq!(bus.calls.len(), 5);
    for invalid in [
        [0; 6],
        [0xff; 6],
        [0x80, 0, 1, 2, 3, 4],
        [0x45, 0x4e, 255, 255, 255, 255],
    ] {
        assert!(discover(invalid, |_, _| panic!("invalid controller")).is_err());
    }
}

#[test]
fn collisions_neighbouring_ids_and_separate_manufacturers() {
    let mut bus = Bus::new(&[C, B, A]);
    let result = bus.run();
    assert!(!result.incomplete);
    assert_eq!(
        result.devices.iter().map(|d| d.uid).collect::<Vec<_>>(),
        [A, B, C]
    );
    assert_eq!(result.devices[0].manufacturer, "Est");
    assert_eq!(result.devices[2].manufacturer, "Nord");
    assert!(bus
        .calls
        .iter()
        .any(|q| pid(q) == 1 && q[24..30] == A && q[30..36] == A));
    assert!(bus
        .calls
        .iter()
        .any(|q| pid(q) == 1 && q[24..30] == B && q[30..36] == B));
}

#[test]
fn apparently_clean_winner_does_not_hide_second_uid() {
    let mut bus = Bus::new(&[A, C]);
    let result = discover(PRO, |l, q| {
        let normal = bus.ask(l, q);
        Ok(if bus.calls.len() == 2 {
            Some(dub(C))
        } else {
            normal
        })
    })
    .unwrap();
    assert!(!result.incomplete);
    assert_eq!(
        result.devices.iter().map(|d| d.uid).collect::<Vec<_>>(),
        [A, C]
    );
    assert_eq!(bus.calls[1][24..36], bus.calls[3][24..36]);
    bus.clean();
}

#[test]
fn reject_other_transactions_and_corrupted_unicast_even_with_updated_sum() {
    let req = request(PRO, A, 41, 0x60, &[]);
    let valid = reply(&req, 0, &DETAILS);
    assert!(matches!(response(&req,&valid),Some(Response::Ack(b)) if b==DETAILS));
    for i in (0..24).filter(|&i| i != 17) {
        let mut bad = valid.clone();
        bad[i] ^= 1;
        bad.truncate(bad.len() - 2);
        bad.extend(checksum(&bad));
        assert!(response(&req, &bad).is_none(), "offset {i}");
    }
    for size in 0..valid.len() {
        assert!(response(&req, &valid[..size]).is_none());
    }
    for i in 24..valid.len() {
        let mut bad = valid.clone();
        bad[i] ^= 1;
        assert!(response(&req, &bad).is_none());
    }
    assert!(response(&req, &[0; 258]).is_none());
    assert!(response(&req, &req).is_none());
}

#[test]
fn transient_silence_bad_mute_and_old_details_recover_without_mixing() {
    let mut bus = Bus::new(&[A]);
    let mut info_calls = 0;
    let report = discover(PRO, |l, q| {
        let good = bus.ask(l, q);
        Ok(match (bus.calls.len(), pid(q)) {
            (2, 1) | (3, 1) => None,
            (5, 2) => Some(reply(q, 0, &[0, 16])),
            (6, 2) => None,
            (7, 2) => Some(reply(q, 0, &[0, 15, 0x12, 0x34, 1, 2, 3, 4])),
            (_, 0x60) => {
                info_calls += 1;
                if info_calls == 1 {
                    let mut old_req = q.to_vec();
                    old_req[15] = old_req[15].wrapping_sub(1);
                    let mut other = DETAILS;
                    other[15] = 89;
                    Some(reply(&old_req, 0, &other))
                } else {
                    good
                }
            }
            _ => good,
        })
    })
    .unwrap();
    assert_eq!(info_calls, 2);
    assert!(!report.incomplete);
    assert_eq!(report.devices[0].address, 298);
    assert_eq!(bus.calls.iter().filter(|q| pid(q) == 2).count(), 3);
    bus.clean();
}

#[test]
fn valid_branch_without_correlated_mute_cannot_create_a_phantom() {
    for data in [vec![], vec![0, 0, 0], vec![1, 0], vec![0; 8]] {
        let mut bus = Bus::new(&[A]);
        let report = discover(PRO, |l, q| {
            let good = bus.ask(l, q);
            Ok(if pid(q) == 2 {
                Some(reply(q, 0, &data))
            } else {
                good
            })
        })
        .unwrap();
        assert!(report.incomplete && report.devices.is_empty());
        assert!(bus.calls.iter().all(|q| q[20] == 0x10));
        bus.clean();
    }
}

#[test]
fn conflict_after_mute_retains_only_uid_and_preserves_other_devices() {
    let mut bus = Bus::new(&[A, C]);
    let mut repeat = false;
    let report = discover(PRO, |l, q| {
        let normal = bus.ask(l, q);
        if pid(q) == 1 && bus.muted.contains(&A) && !repeat {
            repeat = true;
            return Ok(Some(dub(A)));
        }
        Ok(normal)
    })
    .unwrap();
    assert!(repeat && report.incomplete);
    assert_eq!(
        report.devices[0],
        Device {
            uid: A,
            ..Device::default()
        }
    );
    assert_eq!(report.devices[1].uid, C);
    assert_eq!(report.devices[1].manufacturer, "Nord");
    assert!(bus.calls.iter().all(|q| q[20] != 0x20 || q[3..9] != A));
    bus.clean();
}

#[test]
fn reserved_controller_and_out_of_range_replies_are_never_muted() {
    for invalid in [
        [0; 6],
        [0x12, 0x34, 255, 255, 255, 255],
        PRO,
        [0x80, 1, 2, 3, 4, 5],
        C,
    ] {
        let mut bus = Bus::new(&[]);
        let report = discover(PRO, |l, q| {
            let normal = bus.ask(l, q);
            Ok(match bus.calls.len() {
                2 | 3 => Some(vec![]),
                4 => Some(dub(invalid)), // third branch covers 0000:00000000..3fff:ffffffff
                _ => normal,
            })
        })
        .unwrap();
        assert!(report.incomplete && report.devices.is_empty());
        assert!(bus.calls.iter().all(|q| matches!(pid(q), 1 | 3)));
        bus.clean();
    }
}

#[test]
fn partial_information_and_optional_parameters() {
    let mut bus = Bus::new(&[A]);
    let report = discover(PRO, |l, q| {
        let normal = bus.ask(l, q);
        Ok(match pid(q) {
            0x60 => None,
            0x81 => Some(reply(q, 2, &[0, 0])),
            0x82 => Some(reply(q, 0, b"Not\none label")),
            _ => normal,
        })
    })
    .unwrap();
    assert!(report.incomplete);
    assert_eq!(
        report.devices,
        [Device {
            uid: A,
            model: "Lueur".into(),
            ..Device::default()
        }]
    );
    assert!(!bus.calls.iter().any(|q| pid(q) == 0xe1));
    bus.clean();
    let mut bus = Bus::new(&[A]);
    let report = discover(PRO, |l, q| {
        let normal = bus.ask(l, q);
        Ok(if matches!(pid(q), 0x80..=0x82 | 0xe1) {
            Some(reply(q, 2, &[0, 0]))
        } else {
            normal
        })
    })
    .unwrap();
    assert!(!report.incomplete);
    assert_eq!(report.devices[0].address, 298);
    assert!(report.devices[0].model.is_empty() && report.devices[0].mode.is_empty());
    bus.clean();
}

#[test]
fn timer_overflow_and_wrong_personality_never_become_descriptions() {
    for (kind, data) in [
        (1, &b"\x00\x0c"[..]),
        (2, b"\x00\x01"),
        (3, b"\x02\0\x0cIncomplete"),
        (0, b"\x01\0\x0cOther mode"),
        (0, b"\x02\0\x08Other footprint"),
        (0, &[b' '; 36]),
    ] {
        let mut bus = Bus::new(&[A]);
        let report = discover(PRO, |l, q| {
            let normal = bus.ask(l, q);
            Ok(if pid(q) == 0xe1 {
                Some(reply(q, kind, data))
            } else {
                normal
            })
        })
        .unwrap();
        assert!(report.incomplete && report.devices[0].mode.is_empty());
        assert_eq!(report.devices[0].personality, 2);
        bus.clean();
    }
    assert_eq!(text(&[b'!'; 32]).unwrap().len(), 32);
    for bad in [&[b'!'; 33][..], b"bad\xff", b"bad\t"] {
        assert!(text(bad).is_none());
    }
}

#[test]
fn no_slots_unpatched_and_overrun_are_distinct() {
    for (slots, address, incomplete) in [
        (0u16, 0xffffu16, false),
        (1, 0, false),
        (512, 1, false),
        (1, 512, false),
        (2, 512, true),
    ] {
        let mut details = DETAILS;
        details[10..12].copy_from_slice(&slots.to_be_bytes());
        details[12..14].fill(0);
        details[14..16].copy_from_slice(&address.to_be_bytes());
        let mut bus = Bus::new(&[A]);
        let report = discover(PRO, |l, q| {
            let normal = bus.ask(l, q);
            Ok(if pid(q) == 0x60 {
                Some(reply(q, 0, &details))
            } else {
                normal
            })
        })
        .unwrap();
        assert_eq!(report.incomplete, incomplete);
        let device = &report.devices[0];
        assert_eq!((device.footprint, device.address), (slots, address));
        assert_eq!((device.personality, device.personalities), (0, 0));
        assert!(!bus.calls.iter().any(|q| pid(q) == 0xe1));
        bus.clean();
    }
    for (position, value) in [
        (0, 2),
        (10, 2),
        (11, 0),
        (12, 5),
        (12, 0),
        (13, 0),
        (14, 2),
        (16, 3),
    ] {
        let mut bad = DETAILS;
        bad[position] = value;
        assert!(info(A, &bad).is_none());
    }
    assert!(info(A, &DETAILS[..18]).is_none());
    assert!(info(A, &[0; 20]).is_none());
}

#[test]
fn cancellation_at_every_turn_including_cleanup() {
    let mut witness = Bus::new(&[A]);
    witness.run();
    let end = witness.calls.len();
    for fail in 1..=end {
        let mut bus = Bus::new(&[A]);
        let error = discover(PRO, |l, q| {
            let answer = bus.ask(l, q);
            if bus.calls.len() == fail {
                Err("interruption".into())
            } else {
                Ok(answer)
            }
        })
        .unwrap_err();
        assert_eq!(error, "interruption");
        assert_eq!(bus.calls.len(), (fail + 1).min(end));
        bus.clean();
    }
    let mut n = 0;
    let error = discover(PRO, |l, q| {
        check_request(l, q, n);
        n += 1;
        assert_eq!(pid(q), 3);
        Err(format!("failure {n}"))
    })
    .unwrap_err();
    assert_eq!((n, error), (2, "failure 1".into()));
}

#[test]
fn cap_devices_and_wrap_transaction_counter() {
    for count in [128usize, 129] {
        let ids = (0..count)
            .map(|i| [0x12, 0x34, 0, 0, 0, i as u8])
            .collect::<Vec<_>>();
        let mut bus = Bus::new(&ids);
        let report = bus.run();
        assert_eq!(report.devices.len(), 128);
        assert_eq!(report.incomplete, count == 129);
        assert_eq!(bus.calls[256][15], 0);
        assert!(bus.calls.len() <= 4096);
        assert_eq!(bus.calls.iter().filter(|q| pid(q) == 2).count(), 128);
        for (d, expected) in report.devices.iter().zip(ids.iter()) {
            assert_eq!(&d.uid, expected);
            assert_eq!(d.model, "Lueur");
        }
    }
}

#[test]
fn permanent_noise_reserves_all_gets_and_cleanup() {
    let mut n = 0;
    let mut gets = 0;
    let mut broadcasts = 0;
    let report = discover(PRO, |l, q| {
        check_request(l, q, n);
        n += 1;
        Ok(match pid(q) {
            3 => {
                broadcasts += 1;
                None
            }
            1 if n == 2 => Some(dub(A)),
            2 if n == 3 => Some(reply(q, 0, &[0, 0])),
            1 | 2 => Some(vec![]),
            _ => {
                assert_eq!(q[3..9], A);
                gets += 1;
                if gets % 2 == 1 {
                    None
                } else if pid(q) == 0x60 {
                    Some(reply(q, 0, &DETAILS))
                } else if pid(q) == 0xe1 {
                    Some(reply(q, 0, b"\x02\0\x0cM"))
                } else {
                    Some(reply(q, 0, b"ok"))
                }
            }
        })
    })
    .unwrap();
    assert!((4000..=4096).contains(&n));
    assert_eq!((gets, broadcasts), (10, 2));
    assert!(report.incomplete);
    assert_eq!(report.devices[0].mode, "M");
}
