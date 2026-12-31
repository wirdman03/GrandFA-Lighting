//! Test synthetic colours and group gestures in memory. No ports or files.
use lanterne::session::Session;

fn cmd(s: &mut Session, text: &str) -> String {
    s.execute(text, 0).unwrap_or_else(|e| panic!("{text}: {e}"))
}

fn rig() -> Session {
    let mut s = Session::default();
    let mut patch = String::from("PATCHSET");
    for n in 1..=8 {
        patch.push_str(&format!(" {n}:1:{}:RGBW", 1 + (n - 1) * 5));
    }
    for n in 101..=104 {
        patch.push_str(&format!(" {n}:1:{}:SPOT", 51 + (n - 101) * 17));
    }
    cmd(&mut s, &patch);
    for step in [
        "SELECT 8 THRU 1",
        "SET W 2570",
        "STOREGROUP 91",
        "SELECT 101 THRU 104",
        "SET CTO 5140",
        "STOREGROUP 92",
        "SELECT 1 8 101",
        "STOREGROUP 93",
        "SELECT ALL",
        "SET DIM 32768",
    ] {
        cmd(&mut s, step);
    }
    s
}

fn ids(s: &mut Session) -> Vec<u16> {
    cmd(s, "GRIDVIEW 0 31 SIGNED")
        .split_whitespace()
        .filter_map(|f| f.split_once('@').map(|(id, _)| id.parse().unwrap()))
        .collect()
}

#[test]
fn group_order_deduplication_subtraction_and_one_undo() {
    let mut s = rig();
    let before = ids(&mut s);
    cmd(&mut s, "BATCH GROUP 91 ; GROUP 92 ADD ; GROUP 93 ADD");
    let all = vec![8, 7, 6, 5, 4, 3, 2, 1, 101, 102, 103, 104];
    assert_eq!(ids(&mut s), all);
    cmd(&mut s, "UNDO");
    assert_eq!(ids(&mut s), before);
    cmd(&mut s, "REDO");
    assert_eq!(ids(&mut s), all);
    cmd(&mut s, "BATCH GROUP 93 REMOVE ; GROUP 93 ADD");
    assert_eq!(ids(&mut s), vec![7, 6, 5, 4, 3, 2, 102, 103, 104, 1, 8, 101]);
    let journal = s.encode();
    let selected = ids(&mut s);
    for bad in [
        "BATCH GROUP 92 ; GROUP 60000 ADD ; SET DIM 0",
        "BATCH GROUP 92 ; GROUP 0 REMOVE",
        "GROUP 91 THRU",
        "GROUP 91 ADD 92",
    ] {
        s.execute(bad, 0).expect_err(bad);
        assert_eq!(s.encode(), journal);
        assert_eq!(ids(&mut s), selected);
    }
}

#[test]
fn twelve_fixtures_keep_dimmer_white_cto_grid_and_order_both_directions() {
    for (first, last) in [(91, 92), (92, 91)] {
        let mut s = rig();
        cmd(&mut s, &format!("BATCH GROUP {first} ; GROUP {last} ADD"));
        cmd(&mut s, "GRID FIT 4 3");
        let grid = cmd(&mut s, "GRIDVIEW 0 1 SIGNED");
        let before = s.engine.frames(0);
        cmd(&mut s, "BATCH SET MIX 65535 25957 0");
        let after = s.engine.frames(0);
        let mut expected = before.clone();
        let page = expected.get_mut(&1).unwrap();
        for n in 0..8 {
            let start = n * 5;
            assert_eq!((page[start], page[start + 4]), (128, 10));
            page[start + 1..start + 4].copy_from_slice(&[255, 101, 0]);
        }
        for n in 0..4 {
            let start = 50 + n * 17;
            assert_eq!(&page[start..start + 2], &[128, 0]);
            assert_eq!(page[start + 9], 20);
            page[start + 6..start + 9].copy_from_slice(&[0, 154, 255]);
        }
        assert_eq!(after, expected);
        assert_eq!(cmd(&mut s, "GRIDVIEW 0 1 SIGNED"), grid);
        cmd(&mut s, "UNDO");
        assert_eq!(s.engine.frames(0), before);
        cmd(&mut s, "REDO");
        assert_eq!(s.engine.frames(0), after);
        let mut saved = Session::decode(&s.encode()).unwrap();
        assert_eq!(saved.engine.frames(0), expected);
        assert_eq!(cmd(&mut saved, "GRIDVIEW 0 1 SIGNED"), grid);
        cmd(&mut saved, "STORE 1:1 0");
        cmd(&mut saved, "CLEAR");
        let mut recalled = Session::decode(&saved.encode()).unwrap();
        cmd(&mut recalled, "GO 1:1");
        assert_eq!(recalled.engine.frames(0), after);
    }
}

#[test]
fn incompatible_selection_and_invalid_values_cannot_apply_a_prefix() {
    let mut s = rig();
    cmd(&mut s, "PATCH 222 1 148 DIM");
    cmd(&mut s, "SELECT 8 101 222");
    let snapshot = s.encode();
    let signal = s.engine.frames(0);
    let before = cmd(&mut s, "PROGRAMMER");
    for bad in [
        "SET MIX 0 12 65535",
        "BATCH SET DIM 0 ; SET MIX 65535 0 0",
        "SET MIX 0 0 65536",
        "SET MIX 0 0 -1",
        "SET MIX 0 12",
        "SET R 257",
    ] {
        s.execute(bad, 0).expect_err(bad);
        assert_eq!(snapshot, s.encode());
        assert_eq!(before, cmd(&mut s, "PROGRAMMER"));
        assert_eq!(signal, s.engine.frames(0));
    }
    cmd(&mut s, "SELECT REMOVE ALL");
    s.execute("SET MIX 0 0 0", 0).unwrap_err();
}

#[test]
fn hybrid_prefers_common_system_and_blind_cannot_change_direct_values() {
    let mut s = Session::default();
    cmd(&mut s, "PATCHSET 1:1:1:DIM=1,R=2,G=3,B=4,C=5,M=6,Y=7 2:1:10:SPOT");
    cmd(&mut s, "SELECT 1 2");
    cmd(&mut s, "SET MIX 65535 0 65535");
    let before = s.engine.frames(0);
    assert_eq!(&before[&1][1..7], &[0, 0, 0, 0, 255, 0]);
    cmd(&mut s, "BLIND ON");
    cmd(&mut s, "SELECT 2 1");
    cmd(&mut s, "BATCH SET MIX 0 65535 0");
    assert_eq!(s.engine.frames(0), before);
    cmd(&mut s, "BLIND OFF");
    assert_eq!(s.engine.frames(0), before);
    cmd(&mut s, "SELECT 1");
    cmd(&mut s, "SET MIX 65535 0 65535");
    assert_eq!(&s.engine.frames(0)[&1][1..7], &[255, 0, 255, 0, 255, 0]);
}

#[test]
fn color_pool_recall_after_reopen_does_not_touch_an_incompatible_group() {
    let mut s = rig();
    cmd(&mut s, "BATCH GROUP 92 ; GROUP 91 ADD");
    cmd(&mut s, "COLORPRESET 91 STORE 65535 25957 0");
    let before = s.engine.frames(0);
    let mut restored = Session::decode(&s.encode()).unwrap();
    cmd(&mut s, "SET MIX 65535 25957 0");
    let expected = s.engine.frames(0);
    let recall = restored.engine.pool_gesture("C", 91).unwrap();
    assert_eq!(recall, "COLORPRESET 91 APPLY");
    let pool = restored.engine.preset_pools("POOLVIEW 1 91 1", 42).unwrap();
    assert!(pool.contains("C@91@FFFF65650000@12 "));
    cmd(&mut restored, &recall);
    assert_eq!(restored.engine.frames(0), expected);
    cmd(&mut restored, "UNDO");
    assert_eq!(restored.engine.frames(0), before);
    cmd(&mut restored, "REDO");
    assert_eq!(restored.engine.frames(0), expected);
    cmd(&mut restored, "PATCH 222 1 183 R=1,G=2");
    cmd(&mut restored, "SELECT 1 101 222");
    cmd(&mut restored, "COLORPRESET 92 STORE 0 0 65535");
    let saved = restored.encode();
    let protected = restored.engine.frames(0);
    // As with other pool cells, a partial match only offers the compatible
    // selection. Direct Apply must fail with no edit to either the group or mix.
    assert_eq!(restored.engine.pool_gesture("C", 92).unwrap(), "SELECT 1 101");
    let err = restored.execute("COLORPRESET 92 APPLY", 0).unwrap_err();
    assert!(err.contains("222, attribut B"));
    assert_eq!(restored.encode(), saved);
    assert_eq!(restored.engine.frames(0), protected);
}

#[test]
fn staged_recall_fades_the_right_channels_and_refuses_reordered_targets() {
    use lanterne::engine::UniversalEdit;
    let mut s = Session::default();
    let mut patch = String::from("PATCHSET");
    for n in 0..512 {
        patch.push_str(&format!(" {}:{}:{}:RGB", n + 1, 1 + n / 128, 1 + (n % 128) * 4));
    }
    patch.push_str(" 513:5:1:SPOT");
    cmd(&mut s, &patch);
    for step in [
        "SELECT 1 THRU 513",
        "SET DIM 65535",
        "SET MIX 0 0 0",
        "COLORPRESET 91 STORE 65535 0 0",
    ] {
        cmd(&mut s, step);
    }
    let edit = UniversalEdit::parse("COLORPRESET 91 APPLY").unwrap();
    let original = s.engine.frames(0);
    let mut staged = Session::decode(&s.encode())
        .unwrap()
        .engine
        .prepare_color_for(edit, true)
        .unwrap();
    cmd(&mut s, "SELECT 513 THRU 1");
    assert!(s.engine.install_universal(edit, Some(&mut staged)).is_err());
    assert_eq!(s.engine.frames(0), original);
    cmd(&mut s, "SELECT 1 THRU 513");
    s.engine.time_master("TIMEEDIT 1 42 0 1 PROG ON 400", 42).unwrap();
    s.engine.install_universal_at(edit, Some(&mut staged), 100).unwrap();
    assert_eq!(s.engine.frames(100), original);
    let middle = s.engine.frames(300);
    assert!((127..=128).contains(&middle[&1][1]));
    assert!((127..=128).contains(&middle[&5][6]));
    let final_values = s.engine.frames(500);
    for u in 1..=4 {
        for rgb in final_values[&u].chunks_exact(4) {
            assert_eq!(rgb, &[255, 255, 0, 0]);
        }
    }
    assert_eq!(&final_values[&5][6..9], &[0, 255, 255]);
}
