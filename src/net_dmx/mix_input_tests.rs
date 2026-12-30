//! Two independent memory drivers, one render gate and one deterministic clock.
use super::*;
use lanterne::session::Session;
use std::fmt::Write;

const ART_SYNC: &[u8; 14] = b"Art-Net\0\0\x52\0\x0e\0\0";

struct Dual {
    f: Rig,
    art: Driver,
    monitor: Fake,
    lane: Arc<Lane>,
    show: Session,
}

impl Dual {
    fn new(span: u16, sync: bool) -> Self {
        let mut f = if sync {
            Rig::new(&[(1, span, ADDR)])
        } else {
            let mut f = Rig::new(&[]);
            let mut cfg = config(Protocol::Sacn, true);
            cfg.last = span;
            let lane = Arc::new(Lane::new(cfg, Some(OWN), f.t));
            f.driver.attach(lane.clone()).unwrap();
            lane.enabled.store(true, Ordering::Release);
            f.view.shared.lock().unwrap()[0] = Some(lane.clone());
            f.lanes.push(lane);
            f
        };
        let monitor = Fake::default();
        let mut art = Driver::new(Box::new(monitor.clone()), Protocol::Art);
        let mut cfg = config(Protocol::Art, true);
        cfg.local.set_port(41002);
        cfg.peer.set_port(41003);
        cfg.last = span;
        cfg.slot = 1;
        let lane = Arc::new(Lane::prepare(cfg, None, f.t, sync));
        art.attach(lane.clone()).unwrap();
        lane.enabled.store(true, Ordering::Release);
        f.view.shared.lock().unwrap()[1] = Some(lane.clone());
        f.control.slots[1] = Some(Selection {
            cfg,
            generation: 11,
            origin: f.t,
            stats: lane.stats.clone(),
            armed: true,
        });
        Self {
            f,
            art,
            monitor,
            lane,
            show: Session::default(),
        }
    }

    fn art(&mut self, t: u64, u: u16, n: u8, v: u16, len: usize) {
        let slots = std::array::from_fn(|i| v.to_be_bytes()[i % 2]);
        let mut p = wire::art_dmx(u, n.max(1), &slots);
        p[12] = n;
        p[16..18].copy_from_slice(&(len as u16).to_be_bytes());
        self.art
            .receive(self.lane.cfg.peer.into(), &p[..18 + len], self.f.at(t));
    }

    fn mark(&mut self, t: u64) {
        self.art
            .receive(self.lane.cfg.peer.into(), ART_SYNC, self.f.at(t));
    }

    fn level(&mut self, t: u64, u: u16, n: u8, priority: u8, value: u16, len: usize) {
        let mut p = sacn(u, n, len);
        p[108] = priority;
        if matches!(self.f.lanes[0].mail, Mail::SacnSync(_)) {
            p[109..111].copy_from_slice(&ADDR.to_be_bytes());
        }
        for (i, byte) in p[126..].iter_mut().enumerate() {
            *byte = value.to_be_bytes()[i % 2];
        }
        self.f.packet(t, &p);
    }

    fn capture(&mut self, t: u64) -> [usize; 2] {
        let mut updated = [0; 2];
        let origin = self.f.t;
        let at = self.f.at(t);
        let engine = &mut self.show.engine;
        self.f.view.capture(at, |p| {
            let ms = p.at.duration_since(origin).as_millis() as u64;
            let (i, n) = match p.source {
                Source::ArtNet(id) => (
                    0,
                    engine.receive_artnet(id, p.universe, p.sequence, p.values(), ms),
                ),
                Source::Sacn(cid) => (
                    1,
                    engine.receive_sacn(
                        cid,
                        p.universe,
                        p.sequence,
                        p.priority,
                        (!p.ended).then(|| p.values()),
                        ms,
                    ),
                ),
            };
            updated[i] += n;
            n
        });
        assert!(self.f.monitor.sent().is_empty() && self.monitor.sent().is_empty());
        updated
    }

    fn matrix(&self, t: u64, regular: u16, tail: u16) {
        let actual = self.show.engine.frames(t);
        assert_eq!(actual.len(), 16);
        let mut expected = [0; 512];
        for pixel in expected.chunks_exact_mut(8) {
            let [coarse, fine] = regular.to_be_bytes();
            pixel[..4].fill(coarse);
            pixel[4..].fill(fine);
        }
        [expected[507], expected[508]] = tail.to_be_bytes();
        for u in 101..=116 {
            assert_eq!(actual[&u], expected, "U{u} t={t}");
        }
    }
}

#[test]
fn markers_partial_levels_wrap_gaps_and_loss_on_8192_routes() {
    let mut rig = Dual::new(16, true);
    let mut patch = String::from("PATCHSET");
    for i in 0..1024 {
        write!(
            patch,
            " {}:{}:{}:R=1+8,G=2+7,B=3+6,W=4+5",
            i + 1,
            101 + i / 64,
            1 + 8 * (i % 64)
        )
        .unwrap();
    }
    for cmd in [
        &patch,
        "SELECT ALL",
        "PIXELS WRITE ARTNET 7 1 1 80 80 20 8 ORDER R+G+B+W",
        &format!("PIXELS WRITE SACN {ID} 1 1 80 80 20 8 ORDER R+G+B+W"),
    ] {
        rig.show.execute(cmd, 0).unwrap();
    }
    let original = rig.show.encode();
    for u in 1..=16 {
        rig.art(0, u, 254, 0x1234, 512);
        rig.level(0, u, 255, 110, 0x4567, 512);
    }
    assert_eq!(rig.capture(0), [4096, 0]);
    rig.matrix(0, 0x1234, 0x1234);
    rig.mark(1);
    rig.f.sync(1, 255);
    assert_eq!(rig.capture(1), [0, 4096]);
    rig.matrix(1, 0x4567, 0x4567);
    for u in 1..=16 {
        rig.art(10, u, 255, 0x7788, 510);
        rig.level(10, u, 0, 90, 0xABCD, 511);
    }
    assert_eq!(rig.capture(11), [0, 0]);
    rig.f.sync(12, 255); // duplicate marker
    assert_eq!(rig.capture(12), [0, 0]);
    rig.f.sync(13, 0);
    assert_eq!(rig.capture(13), [0, 4080]);
    rig.matrix(13, 0x1234, 0x4567);
    rig.mark(14);
    assert_eq!(rig.capture(14), [4080, 0]);
    rig.matrix(14, 0x7788, 0x4567);
    let page = rig.show.execute("ROUTES 8176 8", 14).unwrap();
    assert!(
        page.contains(&format!(
            "R@1024@W@SACN@{ID}@16@511@2@116@80@110@80@20@LIVE@1@14@255@0@17767@-"
        )),
        "{page}"
    );
    assert!(rig
        .show
        .execute("TRACE 1024 W", 14)
        .unwrap()
        .contains(&format!(
            "owner=VIDEO:SACN:{ID}+VDIM age_ms=14 returning=false value=17767"
        )));
    // Only fifteen ArtDmx universes. The closing marker discards the image.
    for u in 1..=15 {
        rig.art(15, u, 1, 0x8888, 512);
    }
    rig.mark(16);
    assert_eq!(rig.capture(16), [0, 0]);
    rig.matrix(16, 0x7788, 0x4567);
    for u in 1..=16 {
        rig.art(20, u, if u == 16 { 1 } else { 2 }, 0x0222, 512);
        rig.level(20, u, 1, 120, 0x6543, 512);
    }
    rig.mark(21);
    assert_eq!(rig.capture(21), [4096, 0]);
    rig.matrix(21, 0x0222, 0x4567);
    // No sACN marker. At exactly 100 ms the buffered updates have expired.
    rig.matrix(100, 0x0222, 0x0222);
    rig.matrix(110, 0x0111, 0x0111);
    rig.f.sync(120, 1);
    assert_eq!(rig.capture(120), [0, 0]);
    rig.matrix(120, 0, 0);
    assert_eq!(read(&rig.f.lanes[0].stats.stale), 16);
    assert_eq!(read(&rig.lane.stats.dropped), 15);
    assert!(rig
        .f
        .control
        .artsync(16, rig.f.at(120))
        .contains("inputs=2@11@SYNC"));
    rig.f.report(120, "1@10@7962@SYNC@0@0@3@2@16@0@1@1@0");
    assert_eq!(original, rig.show.encode());
}

fn recovering(sync: bool) -> Dual {
    let mut rig = Dual::new(1, sync);
    for cmd in [
        "PATCH 1 101 509 PAN=4+1",
        "ROUTE 1 PAN ARTNET 7 1 511 80 HOLD 80 FADE 20",
        &format!("ROUTE 1 PAN SACN {ID} 1 511 80 HOLD 80 FADE 20"),
    ] {
        rig.show.execute(cmd, 0).unwrap();
    }
    rig.art(0, 1, 253, 20000, 512);
    rig.level(0, 1, 253, 110, 30000, 512);
    if sync {
        rig.f.sync(0, 254);
    }
    assert_eq!(rig.capture(0), [1, 1]);
    if sync {
        rig.mark(1);
    }
    // Already in the mailboxes before the operator's admission.
    rig.art(99, 1, 254, 1, 512);
    rig.level(99, 1, 254, 200, 2, 512);
    for (src, value, duration) in [
        ("ARTNET 7".to_owned(), 20000, 100),
        (format!("SACN {ID}"), 30000, 200),
    ] {
        let cmd = format!("REARM 1 PAN {src} RISE {duration} IF 0 253 {value}");
        assert!(rig.show.engine.route_rearm(&cmd, 99).is_err());
        rig.show.engine.route_rearm(&cmd, 100).unwrap();
        assert!(rig.show.engine.route_rearm(&cmd, 100).is_err());
    }
    if sync {
        rig.mark(100);
        rig.f.sync(100, 255);
    }
    assert_eq!(rig.capture(100), [0, 0]);
    rig.art(110, 1, 255, 777, 510);
    rig.level(110, 1, 255, 120, 999, 511);
    if sync {
        rig.mark(110);
        rig.f.sync(110, 0);
    }
    assert_eq!(rig.capture(110), [0, 0]);
    assert_eq!(
        rig.show
            .execute("ROUTES", 110)
            .unwrap()
            .matches("ARMED@0")
            .count(),
        2
    );
    rig.art(120, 1, 1, 40000, 512);
    rig.level(120, 1, 0, 110, 60000, 512);
    if sync {
        rig.mark(120);
        rig.f.sync(120, 1);
    }
    assert_eq!(rig.capture(120), [1, 1]);
    rig
}

// Weights are exact multiples of 1/1000 for this choice of durations.
fn blend(base: u64, source: u64, gain: u64) -> u64 {
    (base * (1000 - gain) + source * gain + 500) / 1000
}

fn pan(rig: &mut Dual, t: u64, value: u64, source: Option<&str>) {
    let mut want = [0; 512];
    [want[511], want[508]] = (value as u16).to_be_bytes();
    let got = rig.show.engine.frames(t)[&101];
    assert_eq!(got[508..], want[508..], "t={t}");
    assert_eq!(got, want);
    let trace = rig.show.execute("TRACE 1 PAN", t).unwrap();
    assert!(
        trace.contains(&format!(" value={value} ")),
        "{trace} at {t}"
    );
    let page = rig.show.execute("ROUTES", t).unwrap();
    let owners: Vec<_> = page
        .split_whitespace()
        .filter(|s| s.split('@').nth(14) == Some("1"))
        .collect();
    if let Some(proto) = source {
        assert!(trace.contains(&format!("owner=VIDEO:{proto}:")), "{trace}");
        assert_eq!(owners.len(), 1, "{page}");
        assert_eq!(owners[0].split('@').nth(3), Some(proto), "{page}");
    } else {
        assert!(
            owners.is_empty() && !trace.contains("owner=VIDEO:"),
            "{page} / {trace}"
        );
    }
}

#[test]
fn equivalent_direct_and_marked_recovery_with_priority_switch_end_and_last_loss() {
    for sync in [false, true] {
        let mut rig = recovering(sync);
        let original = rig.show.encode();
        for t in 120..=221 {
            if t == 145 || t == 155 {
                let (seq, p) = if t == 145 { (1, 90) } else { (2, 100) };
                rig.level(t, 1, seq, p, 60000, 512);
                if sync {
                    rig.f.sync(t, seq + 1);
                }
                assert_eq!(rig.capture(t), [0, 1]);
            }
            if t == 160 || t == 166 {
                let seq = if t == 160 { 3 } else { 4 };
                rig.f
                    .packet(t, &data(1, seq, 0, if sync { ADDR } else { 0 }, 0x40));
                assert_eq!(rig.capture(t), [0, 1]);
            }
            let a = if t <= 200 {
                (t - 120) * 10
            } else {
                220u64.saturating_sub(t) * 40
            };
            let b = if t <= 160 {
                (t - 120) * 5
            } else {
                180u64.saturating_sub(t) * 10
            };
            let (expected, owner) = if (145..155).contains(&t) {
                (blend(blend(0, 60000, b), 40000, a), Some("ARTNET"))
            } else {
                let owner = match t {
                    120..=179 => Some("SACN"),
                    180..=219 => Some("ARTNET"),
                    _ => None,
                };
                (blend(blend(0, 40000, a), 60000, b), owner)
            };
            pan(&mut rig, t, expected, owner);
        }
        let report = rig.show.execute("ROUTES", 221).unwrap();
        assert!(
            report.contains("100@80@20@LOST@0@66@4@166@60000@END"),
            "{report}"
        );
        assert!(
            report.contains("100@80@20@LOST@0@101@1@120@40000@TIMEOUT"),
            "{report}"
        );
        assert_eq!(original, rig.show.encode());
    }
}

#[test]
fn reassigning_rank_replaces_only_that_route_and_never_resurrects_a_rise() {
    let mut rig = recovering(false);
    let cmd = "ROUTE 1 PAN ARTNET 7 1 511 81 HOLD 80 FADE 20";
    rig.show.execute(cmd, 140).unwrap();
    pan(&mut rig, 140, 6000, Some("SACN"));
    rig.art(141, 1, 2, 0xABCD, 512);
    assert_eq!(rig.capture(141), [1, 0]);
    pan(&mut rig, 141, 0xABCD, Some("ARTNET"));
    rig.show.execute("UNDO", 145).unwrap();
    pan(&mut rig, 145, 7500, Some("SACN"));
    rig.show.execute("REDO", 146).unwrap();
    pan(&mut rig, 146, 7800, Some("SACN"));
    rig.art(147, 1, 2, 0xFFFF, 512);
    assert_eq!(rig.capture(147), [0, 0]);
    assert_eq!(read(&rig.lane.stats.stale), 1);
    pan(&mut rig, 147, 8100, Some("SACN"));
}

#[test]
fn partial_artdmx_zero_then_number_and_long_hold_match_at_both_admissions() {
    let mut rig = Dual::new(1, false);
    for cmd in [
        "PATCH 1 101 1 DIM=1+4,PAN=3+2",
        "ROUTE 1 DIM ARTNET 7 1 1 80 HOLD 5000 FADE 0",
        "ROUTE 1 PAN ARTNET 7 1 511 80 HOLD 5000 FADE 0",
    ] {
        rig.show.execute(cmd, 0).unwrap();
    }
    for (t, seq, v, len, updates, dim, pan) in [
        (0, 1, 0x1011, 512, 2, 0x1011u16, 0x1011u16),
        (50, 0, 0x2021, 2, 1, 0x2021, 0x1011),
        (60, 200, 0x3031, 512, 2, 0x3031, 0x3031),
        (61, 200, 0xFFFF, 512, 0, 0x3031, 0x3031),
        (4059, 199, 0xFFFF, 512, 0, 0x3031, 0x3031),
        (4060, 200, 0x5051, 512, 2, 0x5051, 0x5051),
        (9060, 200, 0xFFFF, 512, 0, 0, 0),
    ] {
        rig.art(t, 1, seq, v, len);
        assert_eq!(rig.capture(t), [updates, 0]);
        let mut want = [0; 512];
        [want[0], want[3]] = dim.to_be_bytes();
        [want[2], want[1]] = pan.to_be_bytes();
        assert_eq!(rig.show.engine.frames(t)[&101], want);
    }
    assert_eq!(read(&rig.lane.stats.received), 5);
    assert_eq!(read(&rig.lane.stats.applied), 4);
    assert_eq!(read(&rig.lane.stats.refused), 1);
    assert_eq!(read(&rig.lane.stats.stale), 2);
    assert_eq!(read(&rig.lane.stats.lost), 0);
}

#[test]
fn stopping_a_line_discards_its_pending_level_without_hiding_the_other_source() {
    for slot in 1..=2 {
        let mut rig = recovering(true);
        rig.art(130, 1, 2, 44444, 512);
        rig.level(130, 1, 1, 90, 12345, 512);
        rig.mark(131);
        rig.f.sync(131, 2);
        reject(&mut rig.f.control, &format!("NET OFF 90 {slot}"));
        apply(&mut rig.f.control, &format!("NET OFF 91 {slot}"));
        reject(&mut rig.f.control, &format!("NET OFF 91 {}", 3 - slot));
        if slot == 1 {
            assert_eq!(rig.capture(132), [1, 0]);
            assert_eq!(
                rig.f.control.sacn_sync(7, rig.f.at(132)),
                "NET SACNSYNC #7 revision=92 inputs=-"
            );
            assert!(rig
                .f
                .control
                .artsync(7, rig.f.at(132))
                .contains("revision=92 inputs=2@11@SYNC"));
            pan(
                &mut rig,
                132,
                blend(blend(0, 44444, 120), 60000, 60),
                Some("SACN"),
            );
        } else {
            assert_eq!(rig.capture(132), [0, 1]);
            assert_eq!(
                rig.f.control.artsync(7, rig.f.at(132)),
                "NET ARTSYNC #7 revision=92 inputs=-"
            );
            assert!(rig
                .f
                .control
                .sacn_sync(7, rig.f.at(132))
                .contains("revision=92 inputs=1@10@7962@SYNC"));
            pan(
                &mut rig,
                132,
                blend(blend(0, 12345, 60), 40000, 120),
                Some("ARTNET"),
            );
        }
        assert_eq!(rig.capture(133), [0, 0]);
        pan(&mut rig, 230, 0, None);
    }
}
