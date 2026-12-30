//! Final read of an OSC review. The editor must never keep a bridge lock
//! while waiting for the renderer. A generation, once left, cannot recur.
use super::{location, Acquire, Control, Reply};

fn positive(text: &str) -> Option<u64> {
    text.parse()
        .ok()
        .filter(|n: &u64| *n != 0 && n.to_string() == text)
}

impl Control {
    fn review_current(&self, generation: u64) -> bool {
        let state = self.0.state.lock().unwrap_or_else(|e| e.into_inner());
        state.generation == generation
            && !state.fault
            && state.target.is_some()
            && ((!state.linked && state.total() == 0) || self.0.epoch.load(Acquire) == generation)
    }

    pub(crate) fn checked_map_page(&self, cmd: &str, read: impl FnOnce(String) -> Reply) -> Reply {
        const MALFORMED: &str = "MAPVIEW #0 contrôle IFBRIDGE invalide";
        if cmd.len() > 96 {
            return Err(MALFORMED.into());
        }
        let parts: Vec<_> = cmd.split(' ').collect();
        let ["MAPVIEW", cue, "0", tag, "IFBRIDGE", raw] = parts.as_slice() else {
            return Err(MALFORMED.into());
        };
        let tag = positive(tag).ok_or(MALFORMED)?;
        let invalid = || format!("MAPVIEW #{tag} contrôle IFBRIDGE invalide");
        let generation = positive(raw)
            .filter(|g| *g != u64::MAX)
            .ok_or_else(invalid)?;
        location(cue).map_err(|_| invalid())?;
        let stale = || format!("MAPVIEW #{tag} admissions de la passerelle modifiées");
        if !self.review_current(generation) {
            return Err(stale());
        }
        let reply = read(format!("MAPVIEW {cue} 0 {tag}"));
        if !self.review_current(generation) {
            return Err(stale());
        }
        reply
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ready() -> Control {
        let bridge = Control(Default::default());
        bridge.command("BRIDGE TARGET 0 127.0.0.1 9400").unwrap();
        bridge
    }

    #[test]
    fn accepts_only_a_canonical_passive_first_page() {
        let bridge = ready();
        let query = "MAPVIEW 65535:9999.999 0 18446744073709551615";
        let command = format!("{query} IFBRIDGE 1");
        let result = bridge.checked_map_page(&command, |line| {
            assert_eq!(line, query);
            Ok("MAPVIEW #18446744073709551615 ok".into())
        });
        assert_eq!(result.unwrap(), "MAPVIEW #18446744073709551615 ok");
        for bad in [
            "MAPVIEW 1:1 8 3 IFBRIDGE 1",
            "MAPVIEW 1:1.000 0 3 IFBRIDGE 1",
            "MAPVIEW 1:10000.001 0 3 IFBRIDGE 1",
            "MAPVIEW 1:1 0 0 IFBRIDGE 1",
            "MAPVIEW 1:1 0 +1 IFBRIDGE 1",
            "MAPVIEW 1:1 0 18446744073709551616 IFBRIDGE 1",
            "MAPVIEW 1:1 0 3 IFBRIDGE 0",
            "MAPVIEW 1:1 0 3 IFBRIDGE 01",
            "MAPVIEW 1:1 0 3 IFBRIDGE 18446744073709551615",
            "MAPVIEW 1:1 0 3 IFBRIDGE 18446744073709551616",
            "MAPVIEW 1:1 0 3 IFBRIDGE 2",
            "MAPVIEW 1:1 0 3 IFBRIDGE 1 GO",
            "MAPVIEW 1:1 0 3 IFBRIDGE 1\nSTOP ALL",
            "MAPVIEW 1:1 0 3 IFBRIDGE 1 ",
            "MAPDROP 1:1 0 3 IFBRIDGE 1",
            &"X".repeat(97),
        ] {
            assert!(
                bridge.checked_map_page(bad, |_| unreachable!()).is_err(),
                "{bad}"
            );
        }
        assert_eq!(
            bridge
                .command("BRIDGE STATUS 1")
                .unwrap()
                .split_whitespace()
                .nth(3),
            Some("generation=1")
        );
    }

    #[test]
    fn returning_to_the_same_endpoint_invalidates_an_inflight_review() {
        let bridge = ready();
        let query = "MAPVIEW 1:1.001 0 91 IFBRIDGE 1";
        let reply = bridge.checked_map_page(query, |_| {
            bridge.command("BRIDGE OFF IF 1")?;
            bridge.command("BRIDGE TARGET 2 127.0.0.1 9400")?;
            Ok("obsolete".into())
        });
        assert!(reply.unwrap_err().starts_with("MAPVIEW #91 "));
        assert!(bridge.checked_map_page(query, |_| unreachable!()).is_err());
        bridge.command("BRIDGE OFF IF 3").unwrap();
        let off = "MAPVIEW 1:1.001 0 92 IFBRIDGE 4";
        assert!(bridge.checked_map_page(off, |_| unreachable!()).is_err());
    }

    #[test]
    fn withdrawing_an_active_epoch_already_blocks_publication() {
        let bridge = ready();
        {
            let mut state = bridge.0.state.lock().unwrap();
            state.linked = true;
            state.changed(&bridge.0);
        }
        let query = "MAPVIEW 1:1.001 0 93 IFBRIDGE 2";
        let reply = bridge.checked_map_page(query, |_| {
            bridge.0.withdraw(2);
            Ok("obsolete".into())
        });
        assert!(reply.unwrap_err().starts_with("MAPVIEW #93 "));
        assert!(bridge.checked_map_page(query, |_| unreachable!()).is_err());
    }
}
