// No I/O or real timers. All samples are synthetic.
use super::*;

fn parse(fields: &[(&str, &str)]) -> Result<Show> {
    let args = [
        "--ignored",
        "--exact",
        "--nocapture",
        "--test-threads=1",
        TEST,
    ];
    let mut vars = BTreeMap::from([
        ("LANTERNE_AV_LAB".into(), "loopback".into()),
        ("LANTERNE_AV_LAB_PROTOCOL".into(), "ARTNET".into()),
        ("LANTERNE_AV_LAB_COUNT".into(), "2".into()),
        ("LANTERNE_AV_LAB_PERIOD".into(), "100".into()),
        ("LANTERNE_AV_LAB_WAIT".into(), "native".into()),
        ("LANTERNE_AV_LAB_MACH".into(), "plain".into()),
    ]);
    assert!(Show::parse(&args[..4], &vars).is_err());
    for &(k, v) in fields {
        vars.insert(k.into(), v.into());
    }
    Show::parse(&args, &vars)
}

#[test]
fn no_destination_or_additional_policy_and_short_bounded_fixture() {
    let show = parse(&[]).unwrap();
    assert_eq!(show.duration(), Duration::from_millis(900));
    assert_eq!(show.count, 36);
    assert!(!show.plan.render && !show.plan.driver && !show.plan.semaphore);
    let full = parse(&[
        ("LANTERNE_AV_LAB_COUNT", "3601"),
        ("LANTERNE_AV_LAB_PERIOD", "500"),
        ("LANTERNE_AV_LAB_PROTOCOL", "SACN"),
        ("LANTERNE_AV_LAB_WAIT", "render-native"),
        ("LANTERNE_AV_LAB_MACH", "paired"),
    ])
    .unwrap();
    assert_eq!(full.count, 72_032);
    assert!(full.plan.driver && full.plan.render && full.plan.split);
    for kv in [
        ("LANTERNE_AV_LAB", "udp"),
        ("LANTERNE_AV_LAB_COUNT", "+2"),
        ("LANTERNE_AV_LAB_COUNT", "0"),
        ("LANTERNE_AV_LAB_COUNT", "3602"),
        ("LANTERNE_AV_LAB_PERIOD", "101"),
        ("LANTERNE_AV_LAB_PROTOCOL", "SACN "),
        ("LANTERNE_AV_LAB_WAIT", "render"),
        ("LANTERNE_AV_LAB_MACH", "driver"),
        ("LANTERNE_AV_LAB_IP", "127.0.0.1"),
        ("LANTERNE_LAB_DMX_RR37", "1"),
        ("LANTERNE_MTC_MACH", "paired"),
        ("LANTERNE_AV_LAB_PORT", "53000"),
    ] {
        assert!(parse(&[kv]).is_err());
    }
    assert!(parse(&[
        ("LANTERNE_AV_LAB_COUNT", "1802"),
        ("LANTERNE_AV_LAB_PERIOD", "1000")
    ])
    .is_err());
}

#[test]
fn exact_real_show_is_black_then_emits_one_link_per_edge() {
    let show = parse(&[("LANTERNE_AV_LAB_COUNT", "9")]).unwrap();
    let mut e = show.prepare().unwrap();
    let mut launched = Vec::new();
    for i in 0..show.count {
        let ms = i as u64 * 25;
        let (actual, v) = frame(&mut e, ms, |e, sid, n| {
            assert!(e.active_edition(sid).is_none());
            launched.push((ms, sid, n.unwrap()));
        })
        .unwrap();
        let mut expected = [0u8; 512];
        let cue = if ms < 300 {
            0
        } else {
            ((ms - 300) / 100 + 1).min(9) as u16
        };
        let level = if cue == 0 { 0 } else { MARK + cue };
        expected[..2].copy_from_slice(&level.to_be_bytes());
        assert_eq!((v.cue, v.level), (cue, level));
        assert_eq!(actual, Frames::from([(1, expected)]));
        assert_eq!(
            v.video,
            if ms % 100 == 0 && (300..=1100).contains(&ms) {
                u32::from(cue)
            } else {
                0
            }
        );
    }
    assert_eq!(
        launched,
        (1..=9)
            .map(|i| (200 + 100 * u64::from(i), 1, i))
            .collect::<Vec<_>>()
    );
}

#[test]
fn both_cpu_observers_reject_reversal_and_excess_without_policy() {
    let now = Instant::now();
    let mut cost = Cost::default();
    let mut s = Scope {
        cost: &mut cost,
        guard: None,
        begin: now,
        start: 7,
        slice: 7,
    };
    assert!(s.sample(now, 2_000_007));
    assert!(!s.sample(now, 2_000_006));
    assert!(!s.sample(now, 2_000_008));
    let mut cost = Cost::default();
    let mut s = Scope {
        cost: &mut cost,
        guard: None,
        begin: now,
        start: 7,
        slice: 7,
    };
    assert!(s.sample(now + Duration::from_millis(100), 2_000_007));
    assert!(s.sample(now + Duration::from_millis(200), 4_000_007));
    assert_eq!(s.cost.peak, 2_000_000);
    assert_eq!(s.cost.total, 4_000_000);
}

#[test]
fn no_credit_for_an_unobserved_or_unrestored_role() {
    let mut c = Cost {
        total: 451_000,
        peak: 96_000,
        samples: 29,
        proof: (0, 0, 0, false),
    };
    assert!(report::cost_ok(&c, false));
    assert!(!report::cost_ok(&c, true));
    c.proof = (4, 80_000, 0, true);
    assert!(report::cost_ok(&c, true));
    assert!(!report::cost_ok(&c, false));
    for bad in [
        (1, 80_000, 0, true),
        (4, 0, 0, true),
        (4, 2_000_001, 0, true),
        (4, 80_000, 1, true),
        (4, 80_000, 0, false),
    ] {
        c.proof = bad;
        assert!(!report::cost_ok(&c, true));
    }
}

#[test]
fn a_real_timecode_show_reaches_the_fake_driver_and_retires_every_stream() {
    use crate::net_dmx::tests::Fake;
    for (protocol, expected) in [("ARTNET", 36), ("SACN", 12)] {
        let show = parse(&[("LANTERNE_AV_LAB_PROTOCOL", protocol)]).unwrap();
        let mut engine = show.prepare().unwrap();
        let epoch = Instant::now();
        let mut cfg = config(show.plan.protocol, false);
        cfg.priority = 100;
        let fake = Fake::default();
        let lane = Arc::new(Lane::new(
            cfg,
            (cfg.protocol == Protocol::Sacn).then_some(CID_AV),
            epoch,
        ));
        let mut driver = Driver::new(Box::new(fake.clone()), cfg.protocol);
        driver.attach(lane.clone()).unwrap();
        let mut link = Link {
            shared: Arc::default(),
            trace: None,
            skipped: Arc::default(),
            incoming: Vec::new(),
        };
        link.shared.lock().unwrap()[0] = Some(lane.clone());
        lane.enabled.store(true, Ordering::Release);
        let mut starts = Vec::new();
        for index in 0..show.count {
            let elapsed = GRID * index as u32;
            let (frames, _) = frame(&mut engine, elapsed.as_millis() as u64, |_, _, cue| {
                starts.push(cue)
            })
            .unwrap();
            let at = epoch + elapsed;
            link.submit(at, &frames);
            driver.step_at(at + Duration::from_micros(100));
        }
        drop(Retire(&lane));
        drop(driver);
        assert_eq!(starts, [Some(1), Some(2)]);
        assert_eq!(
            [
                read(&lane.stats.submitted),
                read(&lane.stats.taken),
                read(&lane.stats.sent),
                read(&lane.stats.dropped)
            ],
            [36, 36, expected, 0]
        );
        let ended = if cfg.protocol == Protocol::Art { 0 } else { 3 };
        assert_eq!(read(&lane.stats.terminated), ended);
        let wire = fake.sent();
        assert_eq!(wire.len(), (expected + ended) as usize);
        // Black lasts 300 ms, cue 1 lasts 100 ms, cue 2 lasts 500 ms.
        // Stable sACN sends only the initial packet and three copies.
        let first = if cfg.protocol == Protocol::Art { 12 } else { 4 };
        for (i, (_, bytes)) in wire.iter().enumerate() {
            let packet = Packet::parse(cfg.protocol, bytes)
                .unwrap()
                .frame(Source::ArtNet(1), epoch);
            let end = i >= expected as usize;
            assert_eq!(packet.ended, end);
            assert_eq!(packet.sequence, i as u8 + 1);
            let mut all = [0; 512];
            if !end && i >= first {
                let number = if i < first + 4 { 1 } else { 2 };
                all[..2].copy_from_slice(&(MARK + number).to_be_bytes());
            }
            assert_eq!(packet.values(), all);
        }
    }
}

#[test]
fn relay_only_uses_explicit_native_lab_wait_and_cannot_select_more_ports() {
    let key = ("LANTERNE_AV_LAB_WAIT", "native-relay");
    for mode in ["plain", "paired"] {
        let show = parse(&[key, ("LANTERNE_AV_LAB_MACH", mode)]).unwrap();
        assert!(show.relay && !show.plan.split && !show.plan.semaphore);
        assert_eq!(show.plan.render, mode == "paired");
        assert_eq!(show.plan.driver, mode == "paired");
    }
    for wait in ["native", "render-native"] {
        assert!(!parse(&[("LANTERNE_AV_LAB_WAIT", wait)]).unwrap().relay);
    }
    for field in [
        ("LANTERNE_MACH_WAIT", "address"),
        ("LANTERNE_AV_LAB_IP", "127.0.0.1"),
        ("LANTERNE_AV_LAB_PORT", "65535"),
        ("LANTERNE_AV_LAB_MACH", "driver"),
        ("LANTERNE_AV_LAB_WAIT", "native-relay "),
        ("LANTERNE_DMX_LAB_SEM", "render"),
    ] {
        assert!(parse(&[key, field]).is_err());
    }
}
