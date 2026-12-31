//! Signed coordinates are editor state only. All output is sampled in memory.
use lanterne::session::Session;

fn run(s: &mut Session, script: &str) -> String {
    let mut last = String::new();
    for line in script.split(';') {
        last = s.execute(line, 0).unwrap_or_else(|e| panic!("{line}: {e}"));
    }
    last
}
fn setup() -> Session {
    let mut s = Session::default();
    run(
        &mut s,
        "PATCHSET 1:1:1:DIM16 2:1:3:DIM16 3:1:5:DIM16 4:1:7:DIM16",
    );
    s
}
fn grid(s: &mut Session) -> String {
    run(s, "GRIDVIEW SIGNED")
}

#[test]
fn signed_origin_survives_groups_and_reload_without_changing_the_ranks() {
    let mut s = setup();
    run(&mut s,"GRID MAP SIGNED 3:-2:0:-3 1:0:0:-3 4:1:1:2 2:2:-1:2;DISTRIBUTE X;STOREGROUP 11;SET DIM 0 THRU 40000");
    let expected = "GRIDVIEW group=0 axis=X block=1 wings=1 reverse=0 span=4 3@-2@0@-3@0 1@0@0@-3@2 4@1@1@2@3 2@2@-1@2@4";
    assert_eq!(grid(&mut s), expected);
    let raw = s.engine.frames(0)[&1];
    assert_eq!(
        [0, 2, 4, 6].map(|i| u16::from_be_bytes([raw[i], raw[i + 1]])),
        [20000, 40000, 0, 30000]
    );
    assert!(s
        .execute("GRIDVIEW 11 2", 0)
        .unwrap_err()
        .starts_with("GRIDVIEW #2 "));
    assert!(run(&mut s, "GRIDVIEW 11 2 SIGNED").contains("count=4 groups=11:4 3@-2@0@-3@0"));
    run(&mut s, "GRID TRANSLATE SIGNED 2 1 3");
    assert!(run(&mut s, "GRIDVIEW").ends_with("3@0@1@0@0 1@2@1@0@2 4@3@2@5@3 2@4@0@5@4"));
    run(&mut s, "CLEAR;GROUP 11");
    assert_eq!(grid(&mut s), expected);
    let mut next = Session::decode(&s.encode()).unwrap();
    assert_eq!(grid(&mut next), expected);
    assert_eq!(s.encode(), next.encode());
}

fn refuse(s: &mut Session, command: &str) {
    let before = (s.encode(), s.journal.counts(), grid(s), s.engine.frames(0));
    s.execute(command, 0).expect_err(command);
    assert_eq!(
        before,
        (s.encode(), s.journal.counts(), grid(s), s.engine.frames(0)),
        "{command}"
    );
}

#[test]
fn origins_bound_the_span_without_losing_either_historical_endpoint() {
    let mut s = setup();
    run(
        &mut s,
        "GRID MAP 1:0:0:65535 2:65535:0:0;DISTRIBUTE X;SET DIM 0 THRU 65535",
    );
    let old = run(&mut s, "GRIDVIEW");
    assert_eq!(old, grid(&mut s));
    refuse(&mut s, "GRID TRANSLATE -1 0 0");
    refuse(&mut s, "GRID MAP 1:-1:0");
    run(&mut s, "GRID TRANSLATE SIGNED -65535 -65535 -65535");
    assert!(grid(&mut s).ends_with("span=65535 1@-65535@-65535@0@0 2@0@-65535@-65535@65535"));
    let levels = s.engine.frames(0);
    run(&mut s, "SET DIM 0 THRU 65535");
    assert_eq!(s.engine.frames(0), levels);
    refuse(&mut s, "GRID TRANSLATE SIGNED -1 0 0");
    refuse(&mut s, "GRID TRANSLATE SIGNED 1 0 0 ONLY 2");
    run(&mut s, "GRID TRANSLATE SIGNED 65535 65535 65535");
    assert_eq!(grid(&mut s), old);
    assert_eq!(run(&mut s, "GRIDVIEW"), old);
    run(
        &mut s,
        "GRID MAP SIGNED 1:-32768:0 2:32767:0 3:0:0;DISTRIBUTE X;SET DIM 0 THRU 65535",
    );
    assert!(grid(&mut s).ends_with("span=65535 1@-32768@0@0@0 2@32767@0@0@65535 3@0@0@0@32768"));
    assert_eq!(&s.engine.frames(0)[&1][..6], &[0, 0, 255, 255, 128, 0]);
}

#[test]
fn invalid_scope_coordinate_extent_or_collision_never_partially_writes() {
    let mut s = setup();
    run(&mut s,"SELECT 1 3;STOREGROUP 12;GRID MAP SIGNED 1:-2:0 2:-1:0 3:0:0 4:1:0;DISTRIBUTE X WINGS 2;SET DIM 399;UNDO");
    for bad in [
        "GRID MAP SIGNED",
        "GRID MAP SIGNED 1:-0:0",
        "GRID MAP SIGNED 1:0:+1",
        "GRID MAP SIGNED 1:01:0",
        "GRID MAP SIGNED 1:0:0:0:0",
        "GRID MAP SIGNED 1:-:0",
        "GRID MAP SIGNED 1:-65536:0",
        "GRID MAP SIGNED 1:0:65536",
        "GRID MAP SIGNED 1:0:0:-65536",
        "GRID MAP SIGNED 1:-1:0 2:65535:0",
        "GRID MAP SIGNED 1:0:0:-65535 2:1:0:1",
        "GRID MAP SIGNED 1:-1:0 1:0:4",
        "GRID MAP SIGNED 1:-1:0 2:-1:0:0",
        "GRID MAP SIGNED 1:0:0 5:-1:-1",
        "GRID MAP SIGNED 0:1:2",
        "GRID MAP SIGNED 01:1:2",
        "GRID TRANSLATE 1 2 3",
        "GRID TRANSLATE SIGNED 1 -2",
        "GRID TRANSLATE SIGNED 65536 0 0",
        "GRID TRANSLATE SIGNED +1 0 0",
        "GRID TRANSLATE SIGNED 0 0 -0",
        "GRID TRANSLATE SIGNED 1 0 0 ONLY 1 2",
        "GRID TRANSLATE SIGNED 1 0 0 ONLY GROUP 12",
        "GRID TRANSLATE SIGNED 3 -1 0 ONLY 2 2",
        "GRID TRANSLATE SIGNED 0 0 -1 ONLY 4 5",
        "GRID TRANSLATE SIGNED -65535 0 0 ONLY 1",
        "GRID TRANSLATE SIGNED 1 1 1 ONLY GROUP 8",
        "BATCH GRID TRANSLATE SIGNED -5 0 0 ; GRID MAP SIGNED 2:0:0 3:0:0",
    ] {
        refuse(&mut s, bad);
    }
    run(&mut s, "REDO;GRID TRANSLATE SIGNED 0 -4 -5 ONLY GROUP 12");
    assert!(grid(&mut s).contains("1@-2@-4@-5@0 2@-1@0@0@1 3@0@-4@-5@1 4@1@0@0@0"));
    run(&mut s, "GRID TRANSLATE SIGNED -3 1 0 ONLY 1 THRU 2");
    assert!(grid(&mut s).contains("1@-5@-3@-5@0 2@-4@1@0@1"));
}

#[test]
fn individual_focus_rebases_without_moving_points_or_losing_the_parent() {
    let mut s = setup();
    run(
        &mut s,
        "GRID MAP SIGNED 3:-8:-2:-1 1:-8:1:-1 2:4:5:2 4:5:7:3;DISTRIBUTE X;STOREGROUP 9",
    );
    let initial = grid(&mut s);
    run(&mut s, "SELECT INDIVIDUAL NEXT;STOREGROUP 10");
    assert!(grid(&mut s).ends_with("span=1 3@-8@-2@-1@0 1@-8@1@-1@1"));
    assert!(s.execute("GRIDVIEW", 0).is_err());
    run(&mut s, "SELECT INDIVIDUAL NEXT");
    assert!(run(&mut s, "GRIDVIEW").ends_with("span=1 2@4@5@2@0"));
    run(&mut s,"BLIND ON;GRID MAP SIGNED 1:11:-3:4 4:13:-3:4;STOREGROUP 11;BLIND OFF;SELECT INDIVIDUAL TOGGLE");
    assert_eq!(grid(&mut s), initial);
    s.execute("BATCH GRID TRANSLATE SIGNED -2 4 -1 ; STOREGROUP 12", 0)
        .unwrap();
    let moved = grid(&mut s);
    run(&mut s, "UNDO");
    assert_eq!(grid(&mut s), initial);
    assert!(s.execute("GRIDVIEW 12 SIGNED", 0).is_err());
    run(&mut s, "REDO");
    let mut s = Session::decode(&s.encode()).unwrap();
    assert_eq!(grid(&mut s), moved);
    assert!(
        run(&mut s, "GRIDVIEW 10 55 SIGNED").contains("blind=0 count=2 groups=9:4,10:2,11:2,12:4")
    );
    run(&mut s, "BLIND ON");
    assert!(grid(&mut s).ends_with("1@11@-3@4@0 4@13@-3@4@1"));
    run(&mut s, "BLIND OFF;GROUP 9");
    assert_eq!(grid(&mut s), initial);
}

#[test]
fn signed_swaps_rotation_flip_snake_and_static_video_plan_use_real_coordinates() {
    let mut s = setup();
    run(
        &mut s,
        "GRID MAP SIGNED 1:-3:-1:2 2:-1:-1:2 3:-3:0:2 4:-1:0:2",
    );
    let original = grid(&mut s);
    run(&mut s, "GRID SWAP X Z");
    assert!(grid(&mut s).ends_with("1@2@-1@-3@0 2@2@-1@-1@1 3@2@0@-3@2 4@2@0@-1@3"));
    run(&mut s, "GRID SWAP X Z;GRID FLIP X");
    assert!(grid(&mut s).ends_with("1@-1@-1@2@0 2@-3@-1@2@1 3@-1@0@2@2 4@-3@0@2@3"));
    run(&mut s, "GRID FLIP X;GRID ROTATE Z 90");
    assert!(grid(&mut s).ends_with("1@-2@-1@2@0 2@-2@1@2@1 3@-3@-1@2@2 4@-3@1@2@3"));
    run(&mut s, "GRID ROTATE Z -90");
    assert_eq!(grid(&mut s), original);
    let args = "WRITE ARTNET 7 101 1 80 250 500 0 SNAKE DIM"
        .split_whitespace()
        .collect::<Vec<_>>();
    let plan = s.engine.pixel_plan(0, 1, &args).unwrap();
    let ids = plan
        .split_whitespace()
        .filter_map(|t| t.split_once('@').map(|p| p.0))
        .collect::<Vec<_>>();
    assert_eq!(ids, ["2", "1", "3", "4"]);
    assert_eq!(grid(&mut s), original);
    run(&mut s, "GRID ORDER SNAKE");
    assert!(grid(&mut s).ends_with("2@-1@-1@2@0 1@-3@-1@2@1 3@-3@0@2@2 4@-1@0@2@3"));
}

#[test]
fn gridpos_is_page_local_tagged_and_keeps_pending_launches_untouched() {
    let mut s = Session::default();
    for id in 1..=34 {
        run(&mut s, &format!("PATCH {id} 1 {id} DIM"));
    }
    run(
        &mut s,
        "GRID MAP SIGNED 1:0:1 17:-2:2:-1 34:-2:3:-1;SET DIM 1000;STORE 1 10;LINK 1 MM 32;GO 1",
    );
    let snapshot = s.encode();
    let first = "SURFLAYER 7 41 1 0 1 0 GRIDPOS 0";
    let middle = "SURFLAYER 8 41 1 16 1 0 GRIDPOS 0";
    let last = "SURFLAYER 9 41 1 32 1 0 GRIDPOS 0";
    let read = |s: &Session, q: &str| s.engine.surface_layer(q, 41, 0);
    assert_eq!(read(&s, first), read(&s, &format!("{first} SIGNED CUES3")));
    assert!(read(&s, first).unwrap().contains("F@1@1@0:1:0@-"));
    assert!(read(&s, middle).unwrap_err().starts_with("SURFLAYER #8 "));
    assert!(read(&s, &format!("{middle} SIGNED"))
        .unwrap()
        .contains("F@17@17@-2:2:-1@-"));
    assert!(read(&s, &format!("{last} SIGNED CUES3"))
        .unwrap()
        .ends_with("F@34@34@-2:3:-1@-"));
    for bad in [
        "SURFLAYER 8 42 1 16 1 0 GRIDPOS 0 SIGNED",
        "SURFLAYER 8 41 1 16 1 0 DMX 0 SIGNED",
        "SURFLAYER 8 41 1 16 1 0 GRIDPOS 0 SIGNED SIGNED",
        "SURFLAYER 8 41 1 16 1 0 GRIDPOS 0 CUES3 SIGNED",
    ] {
        assert!(read(&s, bad).is_err(), "{bad}");
    }
    for bad in [
        "GRIDVIEW",
        "GRIDVIEW 0 9",
        "GRIDVIEW 0 0 SIGNED",
        "GRIDVIEW 00 1 SIGNED",
        "GRIDVIEW 0 01 SIGNED",
        "GRIDVIEW 0 4294967296 SIGNED",
        "GRIDVIEW 0 4 SIGNED SIGNED",
        "GRIDVIEW 0 4 SIGNED GO",
    ] {
        s.execute(bad, 1).expect_err(bad);
    }
    assert!(run(&mut s, "GRIDVIEW 0 4294967295 SIGNED").contains("17@-2@2@-1@1"));
    assert_eq!(s.encode(), snapshot);
    assert_eq!(s.engine.take_mapper_cue(), Some(32));
    assert_eq!(s.engine.take_launch(), Some((1, 1)));
}

#[test]
fn offsets_do_not_change_holes_blocks_wings_align_or_phaser() {
    for axis in ["X", "Y", "Z", "ORDER"] {
        let mut positive = setup();
        let mut negative = setup();
        run(
            &mut positive,
            "GRID MAP 1:1:4:9 4:12:13:17 3:6:7:12 2:2:0:2",
        );
        run(
            &mut negative,
            "GRID MAP SIGNED 1:-4:-5:-2 4:7:4:6 3:1:-2:1 2:-3:-9:-9",
        );
        let spread = if axis == "ORDER" {
            "GROUPS 3 OFFSET -1 WINGS 2 REVERSE"
        } else {
            "BLOCK 2 GROUPS 5 OFFSET -1 WINGS 2 REVERSE"
        };
        let distribution = format!("DISTRIBUTE {axis} {spread}");
        for cmd in [
            distribution.as_str(),
            "STOREGROUP 1",
            "SET DIM 1234 THRU 63123",
            "SET DIM 30000",
            "ALIGN DIM 2 30000 42000",
            "CLEAR",
            "GROUP 1",
            "PHASER DIM 0 65535 1000 50 0 90 SMOOTH",
        ] {
            run(&mut positive, cmd);
            run(&mut negative, cmd);
            for at in [0, 25, 200, 750] {
                assert_eq!(
                    &positive.engine.frames(at)[&1][..8],
                    &negative.engine.frames(at)[&1][..8],
                    "{axis} {cmd} {at}"
                );
            }
        }
    }
}

#[test]
fn bounded_maps_and_full_parks_keep_all_ids_and_fit_the_reader() {
    use std::fmt::Write;
    let n = if cfg!(debug_assertions) {
        4096u32
    } else {
        65535
    };
    let mut s = Session::default();
    for first in (1..=n).step_by(1024) {
        let mut patch = String::from("PATCHSET");
        for i in first..=(first + 1023).min(n) {
            write!(
                patch,
                " {i}:{}:{}:DIM",
                1 + (i - 1) / 512,
                1 + (i - 1) % 512
            )
            .unwrap();
        }
        run(&mut s, &patch);
    }
    let mut map = String::from("GRID MAP SIGNED");
    for i in 1..=1024 {
        write!(map, " {i}:-{i}:-65535:-65535").unwrap();
    }
    run(&mut s, &map);
    assert!(grid(&mut s).ends_with("1024@-1024@-65535@-65535@1023"));
    refuse(&mut s, &format!("{map} 1025:-1025:-65535:-65535"));
    run(
        &mut s,
        "SELECT ALL;GRID FIT 256 16;GRID TRANSLATE SIGNED -65535 -65535 -65535",
    );
    let response = run(&mut s, "GRIDVIEW 0 4294967295 SIGNED");
    assert!(response.contains(&format!("count={n} groups=- 1@-65535@-65535@-65535@0")));
    assert_eq!(response.matches('@').count(), n as usize * 4);
    let final_z = (n - 1) / 4096;
    let final_y = ((n - 1) / 256) % 16;
    let final_x = (n - 1) % 256;
    assert!(response.ends_with(&format!(
        "{n}@-{}@-{}@-{}@{}",
        65535 - final_x,
        65535 - final_y,
        65535 - final_z,
        n - 1
    )));
    // Worst-case inventory of 65,535 distinct group IDs, plus header margin.
    assert!(response.len() + 65535 * 12 + 512 < 3_000_000);
    eprintln!("signed GRIDVIEW: {n} fixtures, {} bytes", response.len());
}

#[test]
fn toolbar_order_follows_xyz_or_fid_and_survives_undo_and_reload() {
    let mut s = setup();
    run(
        &mut s,
        "GRID MAP SIGNED 3:-2:1:-3 1:0:0:-3 4:1:1:2 2:2:-1:2;DISTRIBUTE X REVERSE;SET DIM 4123",
    );
    let start = grid(&mut s);
    let frame = s.engine.frames(0);
    for (order, expected) in [
        ("Numerical", [1, 2, 3, 4]),
        ("LeftToRight", [1, 3, 2, 4]),
        ("TopToBottom", [3, 1, 4, 2]),
    ] {
        run(&mut s, &format!("Grid \"Linearize\" \"{order}\""));
        let mut after = "GRIDVIEW group=0 axis=ORDER block=1 wings=1 reverse=0 span=3".to_owned();
        for (i, id) in expected.into_iter().enumerate() {
            after.push_str(&format!(" {id}@{i}@0@0@{i}"));
        }
        assert_eq!(grid(&mut s), after);
        assert_eq!(grid(&mut Session::decode(&s.encode()).unwrap()), after);
        assert_eq!(s.engine.frames(0), frame);
        run(&mut s, "UNDO");
        assert_eq!(grid(&mut s), start);
        run(&mut s, "REDO");
        assert_eq!(grid(&mut s), after);
        run(&mut s, "UNDO");
    }
}

#[test]
fn toolbar_spacing_and_centering_keep_all_rows_and_planes_together() {
    let mut s = setup();
    run(
        &mut s,
        "GRID MAP SIGNED 3:-3:-4:-1 1:2:-4:-1 4:1:1:2 2:3:1:2",
    );
    let start = grid(&mut s);
    for (cmd, expected) in [
        (
            "GRID TRANSPOSE",
            "3@-4@-3@-1@0 1@-4@2@-1@1 4@1@1@2@2 2@1@3@2@3",
        ),
        (
            "GRID REMOVEGAPS",
            "3@-3@-4@-1@0 1@-1@-4@-1@1 4@-2@-3@0@2 2@0@-3@0@3",
        ),
        (
            "GRID REMOVEOFFSET",
            "3@0@0@0@0 1@5@0@0@1 4@4@5@3@2 2@6@5@3@3",
        ),
        (
            "GRID ALIGN LEFT",
            "3@-3@-4@-1@0 1@2@-4@-1@1 4@-3@1@2@2 2@-1@1@2@3",
        ),
        (
            "GRID ALIGN CENTER",
            "3@-3@-4@-1@0 1@2@-4@-1@1 4@-1@1@2@2 2@1@1@2@3",
        ),
        (
            "GRID ALIGN RIGHT",
            "3@-2@-4@-1@0 1@3@-4@-1@1 4@1@1@2@2 2@3@1@2@3",
        ),
        (
            "GRID MAKESYMMETRICAL",
            "3@-2@-4@-1@0 1@8@-4@-1@1 4@1@1@2@2 2@5@1@2@3",
        ),
    ] {
        run(&mut s, cmd);
        let after = grid(&mut s);
        assert!(after.ends_with(expected), "{cmd}: {after}");
        run(&mut s, "UNDO");
        assert_eq!(grid(&mut s), start);
    }
    run(&mut s, "Grid \"Multiply\" 6;Grid \"Divide\" 6");
    assert_eq!(grid(&mut s), start);
    run(&mut s, "Grid \"Rotate\" \"Right\";Grid \"Rotate\" \"Left\";Grid \"Flip\" \"Y\";Grid \"Flip\" \"Y\"");
    assert_eq!(grid(&mut s), start);
}

#[test]
fn toolbar_invalid_input_or_ambiguous_mapping_is_atomic() {
    let mut s = setup();
    run(&mut s, "SELECT 4 THRU 1;SET DIM 4500");
    for line in [
        "GRID DIVIDE 2",
        "GRID MULTIPLY 65535",
        "GRID ALIGN TOP",
        "GRID DIVIDE 0",
        "GRID MULTIPLY -1",
        "GRID LINEARIZE RIGHT",
        "GRID TRANSPOSE EXTRA",
        "GRID \"TRANSPOSE",
        "GRID \"ROTATE\" \"UP\"",
        "GRID \"FLIP\" \"Q\"",
    ] {
        refuse(&mut s, line);
    }
    run(
        &mut s,
        "GRID MAP 1:1:1 2:4:1 3:7:1 4:9:1;DISTRIBUTE X WINGS 4",
    );
    refuse(&mut s, "GRID REMOVEGAPS");
    refuse(&mut s, "GRID DIVIDE 3");
    run(
        &mut s,
        "DISTRIBUTE ORDER BLOCK 2 REVERSE;GRID USEMATRICKSPOSITIONS",
    );
    assert!(grid(&mut s).ends_with(
        "axis=ORDER block=1 wings=1 reverse=0 span=3 1@1@0@0@0 2@1@1@0@1 3@0@0@0@2 4@0@1@0@3"
    ));
}
