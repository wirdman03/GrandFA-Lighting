//! Reassemble a large, bounded scene edit outside the render thread.
//! Only PATCHSET can be constructed. An incomplete upload is never journalled.
use std::time::{Duration, Instant};

const MAX_BYTES: usize = 16 * 1024 * 1024;
const MAX_ITEMS: usize = 1024;
const TIMEOUT: Duration = Duration::from_secs(120);

struct Upload {
    tag: u64,
    revision: u64,
    guarded: bool,
    next: usize,
    parts: usize,
    fixtures: usize,
    body: String,
    since: Instant,
}

#[derive(Default)]
pub struct Transfer(Option<Upload>);

impl Transfer {
    pub fn cancel(&mut self) {
        self.0 = None;
    }
    pub fn cancel_if(&mut self, tag: u64) -> bool {
        if self.0.as_ref().is_none_or(|active| active.tag != tag) {
            return false;
        }
        self.cancel();
        true
    }
    pub fn accept(
        &mut self,
        line: &str,
        revision: u64,
    ) -> Result<(String, Option<String>), String> {
        let now = Instant::now();
        // Take the existing upload so any error invalidates the remainder.
        let old = self.0.take();
        let mut args = line.split_whitespace();
        let (Some("SCENEPART"), Some(tag), Some(n), Some(count)) =
            (args.next(), args.next(), args.next(), args.next())
        else {
            return Err("SCENEPART numéro partie nombre projecteurs...".into());
        };
        let tag = tag.parse::<u64>().map_err(|_| "numéro incorrect")?;
        let part = n.parse::<usize>().map_err(|_| "partie incorrecte")?;
        let parts = count
            .parse::<usize>()
            .map_err(|_| "nombre de parties incorrect")?;
        if !(1..=MAX_ITEMS).contains(&parts) || !(1..=parts).contains(&part) || line.len() > 60100 {
            return Err("taille de transfert hors limites".into());
        }
        // A preparatory screen can be stale before even its first page.
        // Legacy transfers retain their original between-page protection.
        let guarded = args.clone().next().is_some_and(|s| s.starts_with("IFREV="));
        if guarded && (revision == u64::MAX || args.next().unwrap() != format!("IFREV={revision}"))
        {
            return Err("révision de scène périmée, relire le patch".into());
        }
        let mut active = if part == 1 {
            Upload {
                tag,
                revision,
                guarded,
                next: 1,
                parts,
                fixtures: 0,
                body: "PATCHSET".to_owned(),
                since: now,
            }
        } else {
            old.ok_or("première partie absente")?
        };
        if (active.tag, active.next, active.parts, active.revision) != (tag, part, parts, revision)
            || active.guarded != guarded
            || now.duration_since(active.since) > TIMEOUT
        {
            return Err("partie absente, document modifié ou transfert périmé".into());
        }
        let start = active.fixtures;
        for item in args {
            active.fixtures += 1;
            if active.fixtures > MAX_ITEMS || active.body.len() + 1 + item.len() > MAX_BYTES {
                return Err("scène limitée à 1024 appareils et 16 Mio".into());
            }
            if !item.is_ascii() || item.bytes().filter(|&b| b == b':').count() != 3 {
                return Err("entrée de scène incorrecte".into());
            }
            active.body.push(' ');
            active.body.push_str(item);
        }
        if start == active.fixtures {
            return Err("partie vide".into());
        }
        let answer = format!("SCENEPART #{tag} part={part} total={parts}");
        if part == parts {
            return Ok((answer, Some(active.body)));
        }
        active.next += 1;
        self.0 = Some(active);
        Ok((answer, None))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn pinned_revision_applies_to_every_page_and_never_enters_the_journal() {
        let mut t = Transfer::default();
        let first = "SCENEPART 77 1 2 IFREV=23 1:1:1:DIM";
        let last = "SCENEPART 77 2 2 IFREV=23 2:2:1:DIM";
        assert!(t.accept(first, 24).is_err());
        for bad in [
            "IFREV=023",
            "IFREV=+23",
            "IFREV=24",
            "",
            "IFREV=23 IFREV=23",
        ] {
            assert!(t.accept(first, 23).unwrap().1.is_none());
            assert!(t.accept(&last.replace("IFREV=23", bad), 23).is_err());
            assert!(t.accept(last, 23).is_err());
        }
        assert!(t.accept(first, 23).unwrap().1.is_none());
        assert!(t.accept(&last.replace("=23", "=24"), 24).is_err());
        assert!(t
            .accept(&first.replace("IFREV=23", ""), 23)
            .unwrap()
            .1
            .is_none());
        assert!(t.accept(last, 23).is_err());
        t.accept(first, 23).unwrap();
        assert!(t.cancel_if(77));
        assert!(!t.cancel_if(77));
        assert!(t.accept(last, 23).is_err());
        t.accept(first, 23).unwrap();
        assert!(!t.cancel_if(78));
        assert_eq!(
            t.accept(last, 23).unwrap().1.unwrap(),
            "PATCHSET 1:1:1:DIM 2:2:1:DIM"
        );
        let single = "SCENEPART 8 1 1 IFREV=23 3:2:512:DIM";
        assert!(t.accept(single, 22).is_err());
        assert!(t
            .accept(&single.replace("=23", &format!("={}", u64::MAX)), u64::MAX)
            .is_err());
        assert_eq!(
            t.accept(single, 23).unwrap().1.unwrap(),
            "PATCHSET 3:2:512:DIM"
        );
    }

    #[test]
    fn only_a_complete_current_transfer_publishes_once() {
        let mut t = Transfer::default();
        let start = "SCENEPART 7 1 2 1:2:3:RGB";
        let end = "SCENEPART 7 2 2 2:2:7:DIM";
        assert!(t.accept(end, 1).is_err());
        for error in [
            "SCENEPART 6 2 2 2:3:4:DIM",
            "SCENEPART 7 2 3 1:2:3:DIM",
            "SCENEPART 7 2 2 SAVE",
            "SCENEPART 7 2 2",
        ] {
            assert!(t.accept(start, 1).unwrap().1.is_none());
            assert!(t.accept(error, 1).is_err());
            assert!(t.accept(end, 1).is_err());
        }
        t.accept(start, 1).unwrap();
        assert!(t.accept(end, 2).is_err());
        t.accept(start, 1).unwrap();
        t.cancel();
        assert!(t.accept(end, 1).is_err());
        t.accept(start, 1).unwrap();
        assert_eq!(
            t.accept(end, 1).unwrap().1.unwrap(),
            "PATCHSET 1:2:3:RGB 2:2:7:DIM"
        );
        assert!(t.accept(end, 1).is_err());
    }
}
