//! Lifetime counters. No receiver, State mutex or retry on the render path.
use super::{Acquire, AtomicU64, Duration, Relaxed, Reply, Shared};
use std::sync::atomic::Ordering;

#[derive(Clone, Copy)]
pub(super) enum Cause {
    Full,
    Closed,
    Stale,
    Replaced,
    Expired,
    Invalid,
}

#[derive(Default)]
pub(super) struct Metrics {
    counts: [AtomicU64; 6],
    max_age_us: AtomicU64,
}

// Same u64 arithmetic as the original single fetch_add counter.
fn total(counts: [u64; 6]) -> u64 {
    counts.into_iter().fold(0, u64::wrapping_add)
}

impl Metrics {
    pub(super) fn record(&self, cause: Cause) {
        self.counts[cause as usize].fetch_add(1, Relaxed);
    }

    pub(super) fn present(&self, age: Duration) {
        let us = u64::try_from(age.as_micros()).unwrap_or(u64::MAX);
        self.max_age_us.fetch_max(us, Relaxed);
    }

    fn snapshot(&self, order: Ordering) -> [u64; 6] {
        self.counts.each_ref().map(|n| n.load(order))
    }

    pub(super) fn load(&self, order: Ordering) -> u64 {
        total(self.snapshot(order))
    }
}

impl Shared {
    pub(super) fn metrics(&self, cmd: &str) -> Reply {
        let tag = cmd
            .strip_prefix("BRIDGE METRICS ")
            .filter(|s| {
                s.len() <= 20 && !s.starts_with('0') && s.bytes().all(|b| b.is_ascii_digit())
            })
            .and_then(|s| s.parse::<u64>().ok())
            .ok_or("BRIDGE METRICS numéro de requête invalide")?;
        let generation = self.generation.load(Acquire);
        // Each bucket is sampled once, including when admissions race delivery.
        let counts = self.dropped.snapshot(Relaxed);
        let [full, closed, stale, replaced, expired, invalid] = counts;
        let dropped = total(counts);
        let max_age_us = self.dropped.max_age_us.load(Relaxed);
        Ok(format!("BRIDGE METRICS #{tag} generation={generation} dropped={dropped} full={full} closed={closed} stale={stale} replaced={replaced} expired={expired} invalid={invalid} max_age_us={max_age_us}"))
    }
}

#[cfg(test)]
mod tests {
    use super::super::*;
    use std::{cell::Cell, sync::mpsc::Receiver};

    #[test]
    fn passive_canonical_tag_and_no_fallback() {
        let control = Control(Arc::default());
        let status = control.command("BRIDGE STATUS 1").unwrap();
        for tag in [1, u64::MAX] {
            let got = control.command(&format!("BRIDGE METRICS {tag}")).unwrap();
            assert_eq!(got, format!("BRIDGE METRICS #{tag} generation=0 dropped=0 full=0 closed=0 stale=0 replaced=0 expired=0 invalid=0 max_age_us=0"));
        }
        for invalid in [
            "BRIDGE METRICS",
            "BRIDGE METRICS 0",
            "BRIDGE METRICS +1",
            "BRIDGE METRICS 01",
            "BRIDGE METRICS 18446744073709551616",
            "BRIDGE METRICS ２",
            "BRIDGE METRICS 2 OFF",
            "BRIDGE METRICS 2\n",
            "BRIDGE METRICS 2; OFF",
            "BRIDGE METRICS\t2",
        ] {
            assert!(control.command(invalid).is_err(), "{invalid}");
        }
        assert!(control
            .command(&format!("BRIDGE METRICS {}", "1".repeat(4200)))
            .is_err());
        assert_eq!(control.command("BRIDGE STATUS 1").unwrap(), status);
    }

    fn fixture() -> (Control, Outlet, Receiver<Call>) {
        let shared = Arc::<Shared>::default();
        {
            let mut state = shared.state.lock().unwrap();
            state.linked = true;
            state.changed(&shared);
        }
        let (queue, calls) = sync_channel(1);
        let outlet = Outlet {
            shared: shared.clone(),
            queue,
            active: BTreeMap::new(),
        };
        (Control(shared), outlet, calls)
    }

    #[test]
    fn render_and_metrics_do_not_wait_for_the_delivery_lock() {
        let (control, mut out, calls) = fixture();
        let held = control.0.state.lock().unwrap();
        let (tx, rx) = sync_channel(1);
        thread::scope(|s| {
            let c = &control;
            s.spawn(move || {
                out.launch(1, Some(1), None);
                out.launch(2, Some(2), None); // full
                let report = c.command("BRIDGE METRICS 4").unwrap();
                assert!(report.contains("dropped=1 full=1 closed=0 "));
                out.launch(3, None, None); // uninterested
                drop(calls);
                out.launch(4, Some(4), None); // disconnected
                tx.send((out.active.len(), c.command("BRIDGE METRICS 5")))
                    .unwrap();
            });
            let result = rx.recv_timeout(Duration::from_secs(2));
            drop(held);
            let (active, got) = result.unwrap();
            assert_eq!(active, 1);
            assert_eq!(got.unwrap(), "BRIDGE METRICS #5 generation=1 dropped=2 full=1 closed=1 stale=0 replaced=0 expired=0 invalid=0 max_age_us=0");
        });
        control.command("BRIDGE OFF").unwrap();
        assert_eq!(control.command("BRIDGE STATUS 6").unwrap(), "BRIDGE STATUS #6 generation=2 state=OFF ip=- port=- sent=0 errors=0 dropped=2 linked=0 mapped=0");
    }

    #[test]
    fn exact_deadline_replacement_and_generation_precedence() {
        let (control, mut out, calls) = fixture();
        let shared = &control.0;
        let mut sent = Vec::new();
        let limit = Duration::from_millis(100);
        for (cue, age) in [
            (1, limit),
            (2, limit + Duration::from_nanos(1)),
            (65537, Duration::ZERO),
        ] {
            out.launch(1, Some(cue), None);
            let call = calls.try_recv().unwrap();
            let now = call.issued + age;
            shared.deliver_with_clock(
                &mut shared.state.lock().unwrap(),
                call,
                |_, packet, _| {
                    sent.push(packet.to_vec());
                    Ok(())
                },
                || now,
            );
        }
        assert_eq!(sent, [video::osc("CUE", "1").unwrap()]);
        assert_eq!(control.command("BRIDGE METRICS 3").unwrap(), "BRIDGE METRICS #3 generation=1 dropped=2 full=0 closed=0 stale=0 replaced=0 expired=1 invalid=1 max_age_us=100000");

        for (i, us) in [175_001, 185_002, 195_003, 205_004].into_iter().enumerate() {
            out.launch(3, Some(5), None);
            let call = calls.try_recv().unwrap();
            let now = call.issued + Duration::from_micros(us);
            match i {
                0 => (),                             // too late
                1 => out.launch(3, None, None),      // replaced takes precedence over age
                2 => out.retire(&Engine::default()), // stopped sequence
                _ => {
                    control.command("BRIDGE OFF IF 1").unwrap();
                    out.launch(3, None, None); // changed generation takes precedence
                }
            }
            shared.deliver_with_clock(
                &mut shared.state.lock().unwrap(),
                call,
                |_, _, _| panic!("revoked"),
                || now,
            );
            assert!(control
                .command("BRIDGE METRICS 4")
                .unwrap()
                .ends_with(&format!("max_age_us={us}")));
        }
        assert_eq!(control.command("BRIDGE METRICS 5").unwrap(), "BRIDGE METRICS #5 generation=2 dropped=6 full=0 closed=0 stale=1 replaced=2 expired=2 invalid=1 max_age_us=205004");
        assert_eq!(control.command("BRIDGE STATUS 6").unwrap(), "BRIDGE STATUS #6 generation=2 state=OFF ip=- port=- sent=0 errors=0 dropped=6 linked=0 mapped=0");
    }

    #[test]
    fn recalculate_expiry_even_before_the_first_packet() {
        let (control, mut out, calls) = fixture();
        out.launch(1, Some(7), None);
        let call = calls.try_recv().unwrap();
        let issued = call.issued;
        let tick = Cell::new(0);
        control.0.deliver_with_clock(
            &mut control.0.state.lock().unwrap(),
            call,
            |_, _, _| panic!("expired during encoding"),
            || {
                let us = [12, 20, 100_001][tick.get()];
                tick.set(tick.get() + 1);
                issued + Duration::from_micros(us)
            },
        );
        assert_eq!(control.command("BRIDGE METRICS 5").unwrap(),
            "BRIDGE METRICS #5 generation=1 dropped=1 full=0 closed=0 stale=0 replaced=0 expired=1 invalid=0 max_age_us=12");
    }

    #[test]
    fn each_route_rechecks_before_coalescing_without_inflating_age() {
        let mut engine = Engine::default();
        for cmd in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 123",
            "STORE 3:1.001 0",
            "CLEAR",
            "MAPSET 3:1.001 1 2F61 T -",
        ] {
            engine.apply(cmd, 0).unwrap();
        }
        let edition = engine
            .map_edition_exact(location("3:1.001").unwrap())
            .unwrap();
        let first = video::osc("CUE", "7").unwrap();
        let second = video::osc("CUE", "8").unwrap();
        for scenario in ["ok", "invalid", "expired", "withdraw", "edition", "error"] {
            let (control, mut out, calls) = fixture();
            let shared = &control.0;
            let mut state = shared.state.lock().unwrap();
            state.insert_grant(Arc::new(Grant {
                edition: edition.clone(),
                packets: vec![Arc::from(first.clone()), Arc::from(second.clone())],
                indices: "1,2".into(),
            }));
            state.changed(shared);
            let mut active = edition.clone();
            if scenario == "edition" {
                active.identity ^= 1;
            }
            out.launch(
                3,
                Some(if scenario == "invalid" { 0 } else { 7 }),
                Some(active),
            );
            let call = calls.try_recv().unwrap();
            let issued = call.issued;
            let time = Cell::new(issued + Duration::from_micros(42));
            let mut sent = Vec::new();
            shared.deliver_with_clock(
                &mut state,
                call,
                |state, bytes, shared| {
                    sent.push(bytes.to_vec());
                    match scenario {
                        "expired" => time.set(issued + Duration::from_millis(101)),
                        "withdraw" => shared.withdraw(state.generation),
                        "error" => return Err(state.fail(shared)),
                        _ => (),
                    }
                    Ok(())
                },
                || time.get(),
            );
            assert_eq!(sent[0], first);
            if matches!(scenario, "ok" | "invalid") {
                assert_eq!(sent, [first.clone(), second.clone()]);
            } else {
                assert_eq!(sent.len(), 1, "{scenario}");
            }
            assert_eq!(state.errors, u64::from(scenario == "error"));
            let stale = u64::from(matches!(scenario, "withdraw" | "edition"));
            let expired = u64::from(scenario == "expired");
            let invalid = u64::from(scenario == "invalid");
            let dropped = stale + expired + invalid;
            let generation = state.generation;
            drop(state);
            let report = control.command("BRIDGE METRICS 6").unwrap();
            let expected = format!("BRIDGE METRICS #6 generation={generation} dropped={dropped} full=0 closed=0 stale={stale} replaced=0 expired={expired} invalid={invalid} max_age_us=42");
            assert_eq!(report, expected, "{scenario}");
        }
    }

    #[test]
    fn simultaneous_updates_still_give_an_exact_sum_for_the_report() {
        let control = Control(Arc::default());
        let update = |causes: [Cause; 2]| {
            for cause in causes {
                for _ in 0..2048 {
                    control.0.dropped.record(cause);
                }
            }
        };
        thread::scope(|s| {
            s.spawn(|| update([Cause::Full, Cause::Closed]));
            s.spawn(|| update([Cause::Expired, Cause::Stale]));
            for _ in 0..128 {
                let line = control.command("BRIDGE METRICS 9").unwrap();
                let fields: Vec<u64> = line
                    .split_whitespace()
                    .skip(4)
                    .map(|kv| kv.split_once('=').unwrap().1.parse().unwrap())
                    .collect();
                assert_eq!(fields.len(), 8);
                assert_eq!(fields[0], fields[1..7].iter().sum::<u64>());
            }
        });
        assert_eq!(control.0.dropped.load(Relaxed), 8192);
    }
}
