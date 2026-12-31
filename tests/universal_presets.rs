//! Synthetic journals and in-memory renderings. No physical devices.
use lanterne::session::{persistent, Session};
use std::{fmt::Write, time::Instant};

fn run(s: &mut Session, cmd: &str) -> String {
    s.execute(cmd, 0).unwrap_or_else(|e| panic!("{cmd}: {e}"))
}

fn show(script: &str) -> Session {
    let mut s = Session::default();
    for line in script.split(';') {
        run(&mut s, line);
    }
    s
}

fn view(s: &Session, line: &str) -> String {
    assert!(!persistent(line));
    s.engine.universal_view(line, 17).unwrap()
}

#[test]
fn every_increment_ends_at_full_with_ordinary_live_dim_links() {
    for step in 5..=50 {
        let mut s = Session::default();
        let mut data = String::new();
        for percent in (0..100).step_by(step).chain([100]) {
            let value = (f64::from(percent) * 65535.0 / 100.0).round() as u16;
            write!(data, "{value:04X}").unwrap();
        }
        let n = data.len() / 4;
        let first = 65536 - n;
        let plan = format!("PRESETPLAN 16 DIM {first} {step}");
        let expected = format!(
            "PRESETPLAN #16 DIM {first} count={n} data={data} conflicts={} revision=17",
            "0".repeat(n)
        );
        assert_eq!(view(&s, &plan), expected);
        let record = format!("CREATEPRESETS DIM {first} {step}");
        assert_eq!(run(&mut s, &record), record);
        assert_eq!(s.journal.counts(), (1, 0));
        assert_eq!(
            view(&s, &format!("PRESETPAGE 4 DIM {first}")),
            format!("PRESETPAGE #4 DIM {first} count={n} data={data} revision=17")
        );
        assert!(view(&s, &plan).contains(&format!("conflicts={} ", "1".repeat(n))));
    }
    let mut s =
        show("PATCH 1 1 1 DIM16;CREATEPRESETS DIM 7 50;SELECT 1;USE 8;STORE 1 0;CLEAR;GO 1");
    assert_eq!(s.engine.frames(0)[&1][..2], [128, 0]);
    run(&mut s, "PRESET 8 DIM 4660");
    assert_eq!(s.engine.frames(0)[&1][..2], [0x12, 0x34]);
    assert!(s.execute("UNPRESET 8", 0).is_err());
}

#[test]
fn separate_pools_occupancy_at_the_last_slot_and_exact_one_step_recovery() {
    let mut s = show("PRESET 65533 PAN 1;PRESET 65534 REL DIM -5;PRESET 65535 DIM 43981");
    for id in 1..=128 {
        run(&mut s, &format!("PALETTE {id} P65535"));
    }
    assert_eq!(
        view(&s, "PRESETPAGE 1 DIM 65532"),
        "PRESETPAGE #1 DIM 65532 count=4 data=----XXXXXXXXABCD revision=17"
    );
    assert_eq!(
        view(&s, "PRESETPLAN 1 DIM 65531 50"),
        "PRESETPLAN #1 DIM 65531 count=3 data=00008000FFFF conflicts=001 revision=17"
    );
    let old = s.encode();
    assert!(s.execute("CREATEPRESETS DIM 65531 50", 0).is_err());
    assert_eq!(old, s.encode());
    let edit = "CREATEPRESETS COLOR 64816 36 20 HUE";
    let query = format!("PRESETPLAN {} COLOR 64816 36 20 HUE", u64::MAX);
    let start = Instant::now();
    let plan = s.engine.universal_view(&query, u64::MAX).unwrap();
    let preview = start.elapsed();
    assert!(plan.len() + 3 < 8192);
    assert!(plan.ends_with(&format!(
        " conflicts={} revision={}",
        "0".repeat(720),
        u64::MAX
    )));
    let start = Instant::now();
    assert_eq!(run(&mut s, edit), edit);
    let creation = start.elapsed();
    let start = Instant::now();
    let page = view(&s, "PRESETPAGE 2 COLOR 64816");
    eprintln!(
        "720 RGB: preview {preview:?} ({} bytes), create {creation:?}, read {:?} ({} bytes)",
        plan.len() + 3,
        start.elapsed(),
        page.len() + 3
    );
    let expected = plan
        .split_once(" data=")
        .unwrap()
        .1
        .split(' ')
        .next()
        .unwrap();
    assert_eq!(expected.len(), 720 * 8);
    assert_eq!(
        page,
        format!("PRESETPAGE #2 COLOR 64816 count=720 data={expected} revision=17")
    );
    assert_eq!(
        s.journal.steps(false, 0).unwrap()[0],
        ("CREATEPRESETS", "64816")
    );
    let saved = s.encode();
    run(&mut s, "UNDO");
    assert_eq!(old, s.encode());
    assert!(!view(&s, "PRESETPAGE 2 COLOR 64816").contains('/'));
    run(&mut s, "REDO");
    assert_eq!(saved, s.encode());
    let mut reopened = Session::decode(&saved).unwrap();
    assert_eq!(view(&reopened, "PRESETPAGE 2 COLOR 64816"), page);
    assert!(reopened.execute("PALETTE 129 P65535", 0).is_err());
    run(&mut reopened, "COLORPRESET 65535 REMOVE");
    assert_eq!(
        view(&reopened, "PRESETPAGE 3 DIM 65535"),
        "PRESETPAGE #3 DIM 65535 count=1 data=ABCD revision=17"
    );
    let mut occupied = show("COLORPRESET 65535 STORE 1 2 3");
    assert!(occupied.execute(edit, 0).is_err());
    assert_eq!(
        view(&occupied, "PRESETPAGE 8 COLOR 64816"),
        format!(
            "PRESETPAGE #8 COLOR 64816 count=720 data={}AAEAAgAD revision=17",
            "--------".repeat(719)
        )
    );
}

#[test]
fn preview_generation_and_errors_do_not_change_grid_values_launch_or_time() {
    let mut s=show("PATCHSET 1:1:1:RGB 2:1:8:PIXEL;SELECT 1 2;SET DIM 65535;SET R 65535;STORE 7:2 1000;LINK 7:2 MM 23;CLEAR;GRID MAP 2:9:8 1:3:0;GO 7:2;HOLDSEQ 7 ON");
    let first = s.engine.frames(300);
    let clock = s.engine.sequence_clock(7, 300);
    let grid = run(&mut s, "GRIDVIEW");
    let journal = s.encode();
    for line in [
        "PRESETPLAN 3 DIM 0 5",
        "PRESETPLAN 3 DIM 65534 50",
        "PRESETPLAN 3 DIM 1 4",
        "PRESETPLAN 3 COLOR 64817 36 20 HUE",
        "PRESETPLAN 3 COLOR 1 2 1 HUE",
        "PRESETPLAN 3 COLOR 1 3 0 HUE",
        "PRESETPLAN 3 COLOR 1 37 1 HUE",
        "PRESETPLAN 3 COLOR 1 3 21 HUE",
        "PRESETPLAN 3 COLOR 1 3 1 OTHER",
        "PRESETPAGE 0 DIM 1",
        "PRESETPAGE +1 DIM 1",
        "PRESETPAGE 01 DIM 1",
        "PRESETPAGE 18446744073709551616 COLOR 1",
        "PRESETPAGE 1 DIM 65536",
        "PRESETPAGE 1 COLOR 1 extra",
        "PRESETPAGE 2 OTHER 4",
        "PRESETPAGE 1 COLOR 1\nGO 7:2",
    ] {
        assert!(!persistent(line));
        assert!(s.engine.universal_view(line, 0).is_err(), "{line}");
    }
    assert!(view(&s, "PRESETPLAN 1 COLOR 1 3 2 HUE").contains("//8AAAAA//+AAIAA"));
    assert_eq!(journal, s.encode());
    run(&mut s, "CREATEPRESETS COLOR 1 3 2 SATURATION");
    run(&mut s, "CREATEPRESETS DIM 1 7");
    assert!(view(&s, "PRESETPAGE 1 COLOR 1").contains("//8AAAAAAAD//wAAAAAAAP//"));
    assert_eq!(s.engine.frames(300), first);
    assert_eq!(s.engine.sequence_clock(7, 300), clock);
    assert_eq!(s.engine.take_launch(), Some((7, 1)));
    assert_eq!(s.engine.take_mapper_cue(), Some(23));
    assert_eq!(run(&mut s, "GRIDVIEW"), grid);
}

#[test]
fn atomic_recall_checks_all_profiles_and_respects_virtual_dimmer_links_and_blind() {
    let mut s=show("PATCHSET 9:1:1:PIXEL 4:2:1:RGB 17:1:21:R=1+4,G=3+6,B=2+5 7:1:9:R=1,G=2;COLORPRESET 7 STORE 4660 43981 65535");
    assert!(s.execute("COLORPRESET 7 APPLY", 0).is_err());
    run(&mut s, "SELECT 9 17 7");
    let neutral = s.engine.frames(0);
    assert!(s
        .execute("COLORPRESET 7 APPLY", 0)
        .unwrap_err()
        .contains("7, attribut B"));
    assert_eq!(s.engine.frames(0), neutral);
    assert!(run(&mut s, "PROGRAMMER ACTIVE").contains("absolute=0 "));
    run(&mut s, "SELECT 9 17 4");
    run(&mut s, "SET DIM 65535");
    let before = s.encode();
    run(&mut s, "COLORPRESET 7 APPLY");
    let mut a = [0; 512];
    a[0..3].copy_from_slice(&[18, 171, 255]);
    a[20..26].copy_from_slice(&[0x12, 0xff, 0xab, 0x34, 0xff, 0xcd]);
    let mut b = [0; 512];
    b[..4].copy_from_slice(&[255, 18, 171, 255]);
    let expected = [(1, a), (2, b)].into_iter().collect();
    assert_eq!(s.engine.frames(0), expected);
    run(&mut s, "UNDO");
    assert_eq!(s.encode(), before);
    run(&mut s, "REDO");
    assert_eq!(s.engine.frames(0), expected);
    run(&mut s, "STORE 2:1 0");
    run(&mut s, "COLORPRESET 7 REPLACE 65535 0 0");
    run(&mut s, "BLIND ON");
    run(&mut s, "SELECT 9");
    run(&mut s, "ADJUST R -257");
    run(&mut s, "COLORPRESET 7 APPLY");
    assert!(run(&mut s, "PROGRAMMER ACTIVE").contains("blind=1 selection=1 absolute=3 relative=1"));
    for cmd in ["COLORPRESET 7 REPLACE 0 0 0", "COLORPRESET 7 REMOVE"] {
        assert!(s.execute(cmd, 0).is_err());
    }
    run(&mut s, "STORE 2:2 0");
    assert_eq!(s.engine.frames(0), expected);
    run(&mut s, "BLIND OFF");
    run(&mut s, "COLORPRESET 7 REMOVE");
    assert_eq!(s.engine.frames(0), expected);
    let mut restored = Session::decode(&s.encode()).unwrap();
    run(&mut restored, "CLEAR");
    run(&mut restored, "GO 2:1");
    assert_eq!(restored.engine.frames(0), expected);
    run(&mut restored, "GO 2:2");
    assert_eq!(restored.engine.frames(0)[&1][..3], [254, 0, 0]);
    run(&mut restored, "SELECT 9");
    run(&mut restored, "SET DIM 32768");
    assert_eq!(restored.engine.frames(0)[&1][..3], [127, 0, 0]);
}

#[test]
fn bad_inputs_preserve_redo_and_do_not_create_a_macro_back_door() {
    let mut s = show("COLORPRESET 11 STORE 0 0 0;CREATEPRESETS DIM 1 5;UNDO");
    let original = s.encode();
    let page = view(&s, "PRESETPAGE 1 COLOR 1");
    let counts = s.journal.counts();
    for cmd in [
        "CREATEPRESETS",
        "CREATEPRESETS OTHER 2 20",
        "CREATEPRESETS DIM 1 51",
        "CREATEPRESETS DIM 1 05",
        "CREATEPRESETS DIM 1 +5",
        "CREATEPRESETS DIM 1 50;STOP ALL",
        "CREATEPRESETS COLOR 1 3 1 HUE extra",
        "CREATEPRESETS COLOR 65534 3 1 HUE",
        "CREATEPRESETS COLOR 1 3 1 HUE\nCLEAR",
        "COLORPRESET 0 STORE 1 2 3",
        "COLORPRESET 12 STORE 0 0 65536",
        "COLORPRESET 12 STORE +0 0 1",
        "COLORPRESET 11 STORE 1 2 3",
        "COLORPRESET 11 REPLACE 0 0 0",
        "COLORPRESET 12 REPLACE 1 2 3",
        "COLORPRESET 12 REMOVE",
        "COLORPRESET 11 REMOVE 1",
        "COLORPRESET 11 APPLY ; GO 1",
        "BATCH CREATEPRESETS DIM 1 5",
        "MACRO 1 COLORPRESET 11 APPLY",
        "PRESETEDIT 0 10 COLORPRESET 11 REMOVE",
    ] {
        assert!(s.execute(cmd, 0).is_err(), "{cmd}");
        assert_eq!(s.encode(), original);
        assert_eq!(view(&s, "PRESETPAGE 1 COLOR 1"), page);
        assert_eq!(s.journal.counts(), counts);
    }
    run(&mut s, "REDO");
    assert!(view(&s, "PRESETPAGE 1 DIM 1").contains("data=00000CCD"));
}
