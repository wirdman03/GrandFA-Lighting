//! Cue parts, timings and structural edits. An address is user-facing, while
//! an identity follows the cue across renumbering and adjacent journal edits.
use super::*;
use std::fmt::Write;

#[derive(Clone, Default)]
pub(super) struct Part {
    fade: u64,
    delay: u64,
    name: String,
}

fn part(s: &str) -> Result<u16> {
    id(s)
        .ok()
        .filter(|n| *n <= 32)
        .ok_or("partie 1..32 attendue".into())
}
pub(super) fn label(token: &str) -> Result<String> {
    if token == "-" {
        return Ok(String::new());
    }
    if token.is_empty()
        || token.len() > 160
        || token.len() % 2 != 0
        || !token.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err("libellé UTF-8 hexadécimal de 1 à 80 octets attendu".into());
    }
    let bytes = (0..token.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&token[i..i + 2], 16).unwrap())
        .collect::<Vec<_>>();
    let text = std::str::from_utf8(&bytes).map_err(|_| "libellé UTF-8 invalide")?;
    if text.trim() != text
        || text
            .chars()
            .any(|c| c.is_control() || matches!(c,'\u{2028}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
    {
        return Err("retirer les marges et caractères de contrôle du libellé".into());
    }
    // Uppercase ASCII hexadecimal survives canonicalization of commands and
    // safely round-trips case, spaces, accents and punctuation in labels.
    Ok(token.to_owned())
}
fn name(raw: &str) -> &str {
    if raw.is_empty() {
        "-"
    } else {
        raw
    }
}

impl Cue {
    pub(super) fn timing(&self, k: Key) -> (u64, u64, &'static str) {
        let base = self
            .parts_by_key
            .get(&k)
            .and_then(|n| self.parts.get(n))
            .map_or((self.fade, self.delay, "CUE"), |p| {
                (p.fade, p.delay, "PART")
            });
        self.times
            .get(&k)
            .map_or(base, |item| item.resolve(base.0, base.1))
    }
    pub(super) fn block(&mut self, values: Look, adjustments: relative::Changes) {
        self.values = values;
        self.adjustments = adjustments;
        self.recipes.clear();
        self.cooked = None;
    }
}
impl mixer::Sequence {
    pub(super) fn insert_cue(&mut self, n: CueNumber, mut cue: Cue) -> Result<()> {
        if self.cues.contains_key(&n) {
            return Err("cue existante".into());
        }
        // The surface navigates by bounded ordinal and its counts are u16.
        // A wider range of labels does not increase the on-air scan budget.
        if self.cues.len() >= usize::from(u16::MAX) {
            return Err("limite de 65535 cues dans la séquence".into());
        }
        self.next_identity = self
            .next_identity
            .checked_add(1)
            .ok_or("identités de cue épuisées")?;
        cue.identity = self.next_identity;
        self.cues.insert(n, cue);
        Ok(())
    }
    pub(super) fn locate(&self, previous: &Cue, old_number: CueNumber) -> Option<CueNumber> {
        if self
            .cues
            .get(&old_number)
            .is_some_and(|c| c.identity == previous.identity)
        {
            return Some(old_number);
        }
        self.cues
            .iter()
            .find_map(|(&n, c)| (c.identity == previous.identity).then_some(n))
    }
}
impl Engine {
    fn lookup(&self, addr: &str) -> Result<CueAddress> {
        let (sid, n) = address(addr)?;
        if !self
            .mixer
            .sequences
            .get(&sid)
            .is_some_and(|s| s.cues.contains_key(&n))
        {
            return Err("cue absente".into());
        }
        Ok((sid, n))
    }
    fn cue_mut(&mut self, sid: u16, n: CueNumber) -> &mut Cue {
        self.mixer
            .sequences
            .get_mut(&sid)
            .unwrap()
            .cues
            .get_mut(&n)
            .unwrap()
    }
    fn part_keys(&self, sid: u16, n: CueNumber, field: &str) -> Result<Vec<Key>> {
        let seq = &self.mixer.sequences[&sid];
        let values = seq.tracked(n, &self.groups);
        let changes = seq.tracked_changes(n, &self.groups);
        if field == "ALL" {
            if self.selection.is_empty() {
                return Err("sélection vide".into());
            }
            let mut keys = BTreeSet::new();
            for &i in &self.selection {
                let old = keys.len();
                keys.extend(values.range((i, "")..=(i, "\u{10ffff}")).map(|(&k, _)| k));
                keys.extend(changes.range((i, "")..=(i, "\u{10ffff}")).map(|(&k, _)| k));
                if keys.len() == old {
                    return Err(format!("aucun attribut dans la cue pour {i}"));
                }
            }
            Ok(keys.into_iter().collect())
        } else {
            let a = attr(field)?;
            self.check_selection(a)?;
            self.selection
                .iter()
                .map(|&i| {
                    let k = (i, a);
                    if values.contains_key(&k) || changes.contains_key(&k) {
                        Ok(k)
                    } else {
                        Err("attribut hors cue".into())
                    }
                })
                .collect()
        }
    }

    fn describe_parts(&self, addr: &str, start: usize, prefix: &str) -> Result<String> {
        let (sid, n) = self.lookup(addr)?;
        let seq = &self.mixer.sequences[&sid];
        let c = &seq.cues[&n];
        let live = u8::from(seq.live.as_ref().is_some_and(|p| p.cue == n));
        let selection = self
            .selection
            .iter()
            .take(12)
            .map(u16::to_string)
            .collect::<Vec<_>>()
            .join(",");
        let parts = c
            .parts
            .iter()
            .map(|(i, p)| format!("{i}:{}:{}:{}", p.fade, p.delay, name(&p.name)))
            .collect::<Vec<_>>()
            .join(",");
        let absolute = seq.tracked(n, &self.groups);
        let relative = seq.tracked_changes(n, &self.groups);
        let keys: BTreeSet<Key> = absolute.keys().chain(relative.keys()).copied().collect();
        let mut answer=format!("{prefix} cue={sid}:{n} seqname={} cuename={} fade={} delay={} live={live} selection={} ids={} parts={} start={start} total={}",
            name(&seq.name),name(&c.name),c.fade,c.delay,self.selection.len(),name(&selection),name(&parts),keys.len());
        for k in keys.into_iter().skip(start).take(128) {
            let layer = match (absolute.contains_key(&k), relative.contains_key(&k)) {
                (true, true) => "B",
                (true, false) => "A",
                _ => "R",
            };
            let p = c.parts_by_key.get(&k).copied().unwrap_or(0);
            let (fade, delay, source) = c.timing(k);
            write!(
                answer,
                " {}@{}@{layer}@{p}@{fade}@{delay}@{source}",
                k.0, k.1
            )
            .unwrap();
        }
        Ok(answer)
    }
    fn renumber(&mut self, addr: &str, dest: &str) -> Result<()> {
        let (sid, n) = self.lookup(addr)?;
        let (target, i) = address(dest)?;
        if target != sid {
            return Err("déplacement limité à la même séquence".into());
        }
        let seq = self.mixer.sequences.get_mut(&sid).unwrap();
        if seq.cues.contains_key(&i) {
            return Err("cue de destination occupée".into());
        }
        let mut cue = seq.cues.remove(&n).unwrap();
        cue.bindings.renew();
        seq.cues.insert(i, cue);
        if let Some(p) = seq.live.as_mut().filter(|p| p.cue == n) {
            p.cue = i;
        }
        self.timeline.rename_cue(sid, n, i);
        self.desk.rename_cue(sid, n, i);
        self.remote.rename_cue(sid, n, i);
        Ok(())
    }
    fn remove_cue(&mut self, addr: &str) -> Result<()> {
        let (sid, n) = self.lookup(addr)?;
        let seq = self.mixer.sequences.get_mut(&sid).unwrap();
        if seq.live.as_ref().is_some_and(|p| p.cue == n) {
            return Err("cue en lecture".into());
        }
        if self.timeline.uses_cue(sid, n) {
            return Err("cue visée par le timecode".into());
        }
        if self.desk.uses_cue(sid, n) {
            return Err("cue affectée à un exécuteur".into());
        }
        if self.remote.uses_cue(sid, n) {
            return Err("cue affectée à une télécommande".into());
        }
        seq.cues.remove(&n);
        Ok(())
    }

    pub(super) fn parts_command(&mut self, args: &[&str]) -> Result<String> {
        match args {
            ["PARTS", addr] | ["PARTS", addr, _, _] => {
                let (start, prefix) = if args.len() == 4 {
                    (
                        args[2]
                            .parse::<usize>()
                            .map_err(|_| "début de page invalide")?,
                        format!(
                            "PARTS #{}",
                            args[3].parse::<u32>().map_err(|_| "requête invalide")?
                        ),
                    )
                } else {
                    (0, "PARTS".into())
                };
                return self
                    .describe_parts(addr, start, &prefix)
                    .map_err(|e| format!("{prefix} {e}"));
            }
            ["PARTTIME", addr, p, f, d] => {
                let (sid, n) = self.lookup(addr)?;
                let (p, fade, delay) = (part(p)?, duration(f)?, duration(d)?);
                let part = self.cue_mut(sid, n).parts.entry(p).or_default();
                part.fade = fade;
                part.delay = delay;
            }
            ["PARTSET", addr, p, a] => {
                let (sid, n) = self.lookup(addr)?;
                let p = number(p)?;
                if p != 0 && !self.mixer.sequences[&sid].cues[&n].parts.contains_key(&p) {
                    return Err("partie absente, créer ses temps avant l’affectation".into());
                }
                let keys = self.part_keys(sid, n, a)?;
                let c = self.cue_mut(sid, n);
                for k in keys {
                    if p == 0 {
                        c.parts_by_key.remove(&k);
                    } else {
                        c.parts_by_key.insert(k, p);
                    }
                }
            }
            ["PARTDROP", addr, p] => {
                let (sid, n) = self.lookup(addr)?;
                let p = part(p)?;
                let c = self.cue_mut(sid, n);
                c.parts.remove(&p).ok_or("partie absente")?;
                c.parts_by_key.retain(|_, v| *v != p);
            }
            ["TIME", addr, a, _, _] | ["UNTIME", addr, a] => {
                let (sid, n) = self.lookup(addr)?;
                let keys = self.part_keys(sid, n, a)?;
                let c = self.cue_mut(sid, n);
                if args.len() == 5 {
                    let t = program_timing::Individual {
                        fade: Some(duration(args[3])? as u32),
                        delay: Some(duration(args[4])? as u32),
                    };
                    for k in keys {
                        c.times.insert(k, t);
                    }
                } else {
                    for k in keys {
                        c.times.remove(&k);
                    }
                }
            }
            ["LABEL", kind @ ("GROUP" | "PRESET" | "COLORPRESET" | "PALETTE" | "EFFECT"), raw, token] =>
            {
                self.name_pool_entry(kind, raw, label(token)?.to_ascii_uppercase())?;
            }
            ["LABEL", "CUE", addr, text] => {
                let (sid, n) = self.lookup(addr)?;
                self.cue_mut(sid, n).name = label(text)?;
            }
            ["LABEL", "SEQ", sid, text] => {
                self.mixer
                    .sequences
                    .get_mut(&id(sid)?)
                    .ok_or("séquence absente")?
                    .name = label(text)?;
            }
            ["LABEL", "PART", addr, p, text] => {
                let (sid, n) = self.lookup(addr)?;
                self.cue_mut(sid, n)
                    .parts
                    .get_mut(&part(p)?)
                    .ok_or("partie absente")?
                    .name = label(text)?;
            }
            ["COPYCUE", src, dst] | ["COPYCUE", src, dst, "BLOCK"] => {
                let (sid, n) = self.lookup(src)?;
                let (target, i) = address(dst)?;
                if self
                    .mixer
                    .sequences
                    .get(&target)
                    .is_some_and(|seq| seq.cues.contains_key(&i))
                {
                    return Err("cue de destination occupée".into());
                }
                let seq = &self.mixer.sequences[&sid];
                let mut copy = seq.cues[&n].clone();
                copy.bindings.renew();
                if args.len() == 4 {
                    copy.block(
                        seq.tracked(n, &self.groups),
                        seq.tracked_changes(n, &self.groups),
                    );
                }
                self.mixer
                    .sequences
                    .entry(target)
                    .or_default()
                    .insert_cue(i, copy)?;
            }
            ["MOVECUE", src, dst] => self.renumber(src, dst)?,
            ["DELETECUE", addr, "CONFIRM"] => self.remove_cue(addr)?,
            ["DELETECUE", _] => return Err("suppression à confirmer avec CONFIRM".into()),
            _ => return Err("commande de partie ou de cue invalide".into()),
        }
        Ok(args.join(" "))
    }
}
