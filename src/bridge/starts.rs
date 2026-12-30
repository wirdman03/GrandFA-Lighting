// The synthetic grant goes through the production contract check. Inspect the
// exact messages offered to the sender, without opening a socket.
use super::*;
use std::fmt::Write;

fn fixture() -> (Engine, State, Shared, Edition) {
    let mut engine = Engine::default();
    for cmd in [
        "PATCH 1 1 1 DIM",
        "SELECT 1",
        "SET DIM 123",
        "STORE 3:1.001 0",
        "CLEAR",
        "LINK 3:1.001 MM 65536",
    ] {
        engine.apply(cmd, 0).unwrap();
    }
    let target = "127.0.0.1:9400".parse().unwrap();
    let contract = format!("Q1:{target}:{}", "A".repeat(64));
    let cue = osc_scalar::CUE;
    let longer = format!("{cue}_another");
    let mut requested = Vec::new();
    for (slot, (path, value)) in [
        (cue, "I 65536"),
        ("/a", "IMP -"),
        ("/a", "IMP -"),
        (&longer, "I 65536"),
        (&longer, "I 65536"),
        (cue, "I 65536"),
        (cue, "I 7"),
        (cue, "I 65536"),
    ]
    .into_iter()
    .enumerate()
    {
        let mut hex = String::new();
        for b in path.bytes() {
            write!(hex, "{b:02X}").unwrap();
        }
        let index = slot + 1;
        let cmd = format!("MAPSET 3:1.001 {index} {hex} {value} {contract}");
        engine.apply(&cmd, 0).unwrap();
        requested.push(format!("{index}@{contract}"));
    }
    let edition = engine
        .map_edition_exact(location("3:1.001").unwrap())
        .unwrap();
    let selected: Vec<_> = requested.iter().map(String::as_str).collect();
    let packets = edition.admit(edition.identity, target, &selected).unwrap();
    let mut state = State {
        target: Some(target),
        linked: true,
        ..State::default()
    };
    state.insert_grant(Arc::new(Grant {
        edition: edition.clone(),
        packets,
        indices: "1,2,3,4,5,6,7,8".into(),
    }));
    let shared = Shared::default();
    state.changed(&shared);
    (engine, state, shared, edition)
}

fn launch(state: &State, edition: &Edition, live: &Arc<()>) -> Call {
    Call {
        epoch: state.generation,
        cue: Some(65536),
        edition: Some(edition.clone()),
        issued: Instant::now(),
        live: Arc::downgrade(live),
    }
}

#[test]
fn only_equal_numbers_within_one_launch_are_coalesced() {
    let (_engine, mut state, shared, edition) = fixture();
    let admitted = state.grant(edition.address).unwrap().clone();
    let expected = [0, 1, 2, 3, 4, 6, 7].map(|i| admitted.packets[i].to_vec());
    for linked in [true, false] {
        state.linked = linked;
        state.changed(&shared);
        for _ in 0..2 {
            let live = Arc::new(());
            let mut sent = Vec::new();
            let call = launch(&state, &edition, &live);
            shared.deliver_locked(&mut state, call, |_, msg, _| {
                sent.push(msg.to_vec());
                Ok(())
            });
            assert_eq!(sent, expected);
            assert_eq!(shared.dropped.load(Relaxed), 0);
        }
    }
}

#[test]
fn fences_still_apply_before_suppressing_a_repeat() {
    let (_engine, mut state, shared, edition) = fixture();
    let live = Arc::new(());
    let call = launch(&state, &edition, &live);
    let mut sent = 0;
    shared.deliver_locked(&mut state, call, |state, _, shared| {
        sent += 1;
        shared.withdraw(state.generation);
        Ok(())
    });
    assert_eq!(sent, 1);
    assert_eq!(shared.dropped.load(Relaxed), 1);
}

#[test]
fn a_failed_link_must_not_fall_back_to_map() {
    let (_engine, mut state, shared, edition) = fixture();
    let live = Arc::new(());
    let call = launch(&state, &edition, &live);
    let mut attempts = 0;
    shared.deliver_locked(&mut state, call, |_, _, _| {
        attempts += 1;
        Err("échec de l’envoi".into())
    });
    assert_eq!(attempts, 1);
}
