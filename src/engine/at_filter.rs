//! Read only the editing programmer. Neither fade time nor playback contributes
//! to the result. The reviewed batch uses the existing SURFEDIT revision guard.
use super::*;
use std::fmt::Write;

fn number<T: std::str::FromStr>(s: &str) -> Option<T> {
    if s.is_empty()
        || s.len() > 20
        || (s.len() > 1 && s.starts_with('0'))
        || !s.bytes().all(|c| c.is_ascii_digit())
    {
        return None;
    }
    s.parse().ok()
}

fn fixture(s: &str) -> Option<u16> {
    number(s).filter(|n| *n > 0)
}

impl Engine {
    pub fn at_view(&self, line: &str, revision: u64) -> Result<String> {
        let tag = line
            .split_whitespace()
            .nth(1)
            .and_then(number::<u64>)
            .filter(|t| *t > 0)
            .ok_or("ATVIEW #0 numéro de requête invalide")?;
        let error = |reason| format!("ATVIEW #{tag} {reason}");
        let invalid = || error("attendu : repère révision source [destination]");
        if line.len() > 64 {
            return Err(invalid());
        }
        let mut fields = line.split(' ');
        if fields.next() != Some("ATVIEW") || fields.next().and_then(number) != Some(tag) {
            return Err(invalid());
        }
        let expected = fields.next().and_then(number::<u64>).ok_or_else(invalid)?;
        let source = fields.next().and_then(fixture).ok_or_else(invalid)?;
        let target = match fields.next() {
            Some(word) => fixture(word).ok_or_else(invalid)?,
            None => 0,
        };
        if fields.next().is_some() {
            return Err(invalid());
        }
        if expected != revision || revision == u64::MAX {
            return Err(error("révision périmée, relire le pupitre"));
        }
        if !self.patch.contains_key(&source) {
            return Err(error("projecteur source absent du patch"));
        }
        let selected = if target == 0 {
            self.selection.as_slice()
        } else {
            if !self.patch.contains_key(&target) {
                return Err(error("projecteur cible absent du patch"));
            }
            std::slice::from_ref(&target)
        };
        let first = selected.first().ok_or_else(|| error("sélection vide"))?;
        if selected.len() > 4096 {
            return Err(error("limite de 4096 destinations par transfert"));
        }
        if selected.contains(&source) {
            return Err(error("retirer la source de la sélection cible"));
        }

        // At most one entry per physical attribute plus the virtual dimmer.
        // The first incompatible target is exposed, never silently dropped.
        let mut entries = self
            .programmer
            .range((source, "")..)
            .take_while(|(k, _)| k.0 == source)
            .map(|(&k, &v)| (k, v, 0))
            .collect::<Vec<_>>();
        let mut previous = None;
        for id in selected {
            let profile = &self.patch[id].profile;
            if previous == Some(profile.token()) {
                continue;
            }
            previous = Some(profile.token());
            for ((_, attr), _, missing) in &mut entries {
                if *missing == 0 && profile.width(attr).is_none() {
                    *missing = *id;
                }
            }
        }
        let relative = self
            .layers
            .programmer
            .range((source, "")..)
            .take_while(|(k, _)| k.0 == source)
            .count();
        let mut reply = format!(
            "ATVIEW #{tag} revision={revision} source={source} target={target} selected={} first={first} blind={} relative={relative} count={}",
            selected.len(),
            u8::from(self.blind),
            entries.len()
        );
        for (key, value, missing) in entries {
            let marker = self.programmer.marker(&key);
            write!(reply, " {}@{missing}@{marker}@", key.1).unwrap();
            match value {
                Value::Level(n) => write!(reply, "V@{n}").unwrap(),
                Value::Preset(p, _) => write!(reply, "P{p}@{}", self.resolve(value, 0, 0)).unwrap(),
                Value::Effect(_) => reply.push_str("PHASER@-"),
                Value::Pattern(..) => reply.push_str("CYCLE@-"),
            }
        }
        Ok(reply)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn at_view_limits_target_work_and_never_advances_the_selection() {
        let mut engine = Engine::default();
        for ids in (1..=4098).collect::<Vec<_>>().chunks(100) {
            let mut cmd = String::from("PATCHSET");
            for &id in ids {
                write!(
                    cmd,
                    " {id}:{}:{}:DIM",
                    1 + (id - 1) / 512,
                    1 + (id - 1) % 512
                )
                .unwrap();
            }
            engine.apply(&cmd, 0).unwrap();
        }
        for cmd in ["SELECT 1", "SET DIM 0", "SELECT 2 THRU 4097"] {
            engine.apply(cmd, 0).unwrap();
        }
        let valid = "ATVIEW 1 0 1";
        let reply = engine.at_view(valid, 0).unwrap();
        assert!(reply.contains("selected=4096 first=2"));
        assert!(reply.ends_with("count=1 DIM@0@1@V@0"));
        engine.apply("SELECT ADD 4098", 0).unwrap();
        assert!(engine.at_view(valid, 0).unwrap_err().contains("4096"));
        assert!(engine
            .at_view("ATVIEW 2 0 1 4098", 0)
            .unwrap()
            .contains("selected=1 first=4098"));
        assert_eq!(engine.selection, (2..=4098).collect::<Vec<_>>());
    }

    #[test]
    fn at_view_has_no_time_dependent_source_and_rejects_malformed_or_exhausted_reads() {
        let mut engine = Engine::default();
        for cmd in [
            "PATCHSET 1:1:1:RGB 2:1:5:RGB",
            "SELECT 1",
            "SET DIM 10000",
            "PHASER R 0 65535 1000 50 0 0 SMOOTH",
            "SELECT 2",
        ] {
            engine.apply(cmd, 0).unwrap();
        }
        let valid = "ATVIEW 18446744073709551615 1 1";
        let before = engine.at_view(valid, 1).unwrap();
        assert!(before.ends_with("DIM@0@1@V@10000 R@0@1@PHASER@-"));
        engine.apply("MASTER 0", 1234).unwrap();
        assert_eq!(engine.at_view(valid, 1).unwrap(), before);
        for cmd in [
            "ATVIEW 1 1 1 ",
            "ATVIEW\t1 1 1",
            "ATVIEW 1 1 +1",
            "ATVIEW 1 1 01",
            "ATVIEW 1 1 1 02",
            "ATVIEW 1 1 1\n",
            "ATVIEW 1 1 1 2 3",
        ] {
            assert!(engine.at_view(cmd, 1).is_err(), "{cmd}");
        }
        assert!(engine
            .at_view("ATVIEW 1 18446744073709551615 1", u64::MAX)
            .is_err());
    }
}
