//! Recipe source rows and independently frozen fixture/preset links.
//! The preview and the actual edit share the same resolver and the same rules.
mod batch;
mod proof;
use super::*;
pub use batch::RecipeMerge;
use std::borrow::Cow;
use std::fmt::Write;
type Proposal = Map<(Key, bool), (u16, i32)>;
#[derive(Clone, Copy)]
pub(super) struct Row {
    pub group: u16,
    pub attr: &'static str,
    pub(super) preset: u16,
    pub(super) delta: i32,
    pub(super) relative: bool,
}
#[derive(Clone, Default)]
pub(super) struct Cooked(pub(super) Proposal);
fn kind(relative: bool) -> &'static str {
    if relative {
        "REL"
    } else {
        "ABS"
    }
}
impl Cue {
    fn generate(&self, groups: &Map<u16, Vec<u16>>) -> Proposal {
        let mut result = Proposal::new();
        for row in self.recipes.values() {
            for &fixture in &groups[&row.group] {
                result.insert(((fixture, row.attr), row.relative), (row.preset, row.delta));
            }
        }
        result
    }
    // Keep the frequent GO path allocation-free for dynamic rows. Manual
    // entries in a cue are applied after this pass, before the following cue.
    pub(super) fn generated_layer(
        &self,
        groups: &Map<u16, Vec<u16>>,
        relative: bool,
        mut write: impl FnMut(Key, u16, i32, tracking::Source),
    ) {
        if let Some(Cooked(stored)) = &self.cooked {
            for (&(k, layer), &(p, d)) in stored {
                if relative == layer {
                    write(k, p, d, tracking::Source::Cooked);
                }
            }
        } else {
            for (&index, row) in self.recipes.iter().filter(|(_, r)| r.relative == relative) {
                for &i in &groups[&row.group] {
                    write(
                        (i, row.attr),
                        row.preset,
                        row.delta,
                        tracking::Source::Row(index, row.group),
                    );
                }
            }
        }
    }
    fn plan(&self, groups: &Map<u16, Vec<u16>>, mode: &str) -> Result<Proposal> {
        if self.recipes.is_empty() && !(mode == "AUTO" && self.cooked.is_some()) {
            return Err("aucune recette à calculer".into());
        }
        if !matches!(mode, "MERGE" | "REPLACE" | "AUTO") {
            return Err("mode de calcul inconnu".into());
        }
        Ok(self.generate(groups))
    }
    fn summary(
        &self,
        groups: &Map<u16, Vec<u16>>,
        mode: &str,
        start: usize,
        header: &str,
    ) -> Result<String> {
        let desired = self.plan(groups, mode)?;
        let old = self.cooked.as_ref().map_or(&desired, |c| &c.0);
        let mut keys: BTreeSet<_> = old.keys().chain(desired.keys()).copied().collect();
        keys.extend(self.values.keys().map(|&k| (k, false)));
        keys.extend(self.adjustments.keys().map(|&k| (k, true)));
        let mut erased = 0;
        let mut dropped = 0;
        let mut collisions = 0;
        let mut list = String::new();
        let total = keys.len();
        for (index, (k, rel)) in keys.into_iter().enumerate() {
            let before = old.get(&(k, rel));
            let proposal = desired.get(&(k, rel));
            let explicit = if rel {
                self.adjustments.contains_key(&k)
            } else {
                self.values.contains_key(&k)
            };
            let action = if explicit {
                collisions += usize::from(proposal.is_some());
                if mode == "REPLACE" {
                    erased += 1;
                    "ERASE"
                } else {
                    "KEEP"
                }
            } else if proposal.is_none() {
                dropped += 1;
                "DROP"
            } else if before.is_none() {
                "ADD"
            } else if before == proposal {
                "SAME"
            } else {
                "UPDATE"
            };
            if index >= start && index - start < 128 {
                let value = proposal.map_or(Cow::Borrowed("-"), |&(p, d)| {
                    Cow::Owned(format!("P{p}:{d}"))
                });
                write!(list, " {}@{}@{}@{action}@{value}", k.0, k.1, kind(rel)).unwrap();
            }
        }
        Ok(format!("{header} mode={mode} start={start} total={total} erased={erased} dropped={dropped} collisions={collisions}{list}"))
    }
}
impl Engine {
    fn row(&self, g: &str, p: &str, d: i32) -> Result<Row> {
        let group = id(g)?;
        let preset = id(p)?;
        let (attr, relative) = if let Some(&(a, _)) = self.presets.get(&preset) {
            (a, false)
        } else {
            (
                self.layers.presets.get(&preset).ok_or("preset absent")?.0,
                true,
            )
        };
        self.compatible(self.groups.get(&group).ok_or("groupe absent")?, attr)?;
        Ok(Row {
            group,
            attr,
            preset,
            delta: d,
            relative,
        })
    }
    fn recipe_list(&self, addr: &str, start: usize, prefix: &str) -> Result<String> {
        let (sid, n) = address(addr)?;
        let cue = self.mixer.sequences.get(&sid).and_then(|s| s.cues.get(&n));
        let mut msg = format!("{prefix} cue={sid}:{n} exists={}", u8::from(cue.is_some()));
        if let Some(cue) = cue {
            let mode = if cue.cooked.is_some() {
                "COOKED"
            } else {
                "AUTO"
            };
            let stale = cue
                .cooked
                .as_ref()
                .is_some_and(|stored| stored.0 != cue.generate(&self.groups));
            write!(
                msg,
                " mode={mode} stale={} start={start} total={}",
                u8::from(stale),
                cue.recipes.len()
            )
            .unwrap();
            for (i, r) in cue.recipes.iter().skip(start).take(128) {
                write!(
                    msg,
                    " {i}@{}@{}@{}@{}@{}",
                    r.group,
                    r.preset,
                    r.delta,
                    kind(r.relative),
                    r.attr
                )
                .unwrap();
            }
        } else {
            write!(msg, " mode=AUTO stale=0 start={start} total=0").unwrap();
        }
        Ok(msg)
    }
    pub(super) fn recipe_command(&mut self, words: &[&str]) -> Result<String> {
        match words {
            ["RECIPE", addr, g, p]
            | ["RECIPE", addr, g, p, "OFFSET", _]
            | ["ROW", addr, _, g, p]
            | ["ROW", addr, _, g, p, "OFFSET", _] => {
                let (sid, n) = address(addr)?;
                let index = if words[0] == "ROW" { id(words[2])? } else { 1 };
                let delta = if words.len() >= 6 {
                    offset(words.last().unwrap())?
                } else {
                    0
                };
                let row = self.row(g, p, delta)?;
                self.layers.enabled |= row.relative;
                let seq = self.mixer.sequences.entry(sid).or_default();
                if !seq.cues.contains_key(&n) {
                    seq.insert_cue(n, Cue::default())?;
                }
                seq.cues.get_mut(&n).unwrap().recipes.insert(index, row);
            }
            ["UNROW", addr, row] => {
                let (sid, n) = address(addr)?;
                let row = id(row)?;
                let c = self
                    .mixer
                    .sequences
                    .get_mut(&sid)
                    .and_then(|s| s.cues.get_mut(&n))
                    .ok_or("cue absente")?;
                if c.recipes.len() == 1 && c.values.is_empty() && c.adjustments.is_empty() {
                    return Err("dernière ligne d’une cue vide".into());
                }
                c.recipes.remove(&row).ok_or("ligne absente")?;
            }
            ["COOK", addr, mode @ ("AUTO" | "MERGE")]
            | ["COOK", addr, mode @ "REPLACE", "CONFIRM"] => {
                let (sid, n) = address(addr)?;
                let c = self
                    .mixer
                    .sequences
                    .get_mut(&sid)
                    .and_then(|s| s.cues.get_mut(&n))
                    .ok_or("cue absente")?;
                let proposal = c.plan(&self.groups, mode)?;
                if *mode == "REPLACE" {
                    c.values.clear();
                    c.adjustments.clear();
                }
                c.cooked = (*mode != "AUTO").then_some(Cooked(proposal));
            }
            ["COOK", _, "REPLACE"] => {
                return Err("voir COOKCHECK puis confirmer avec REPLACE CONFIRM".into())
            }
            ["RECIPES", addr]
            | ["RECIPES", addr, _, _]
            | ["COOKCHECK", addr, _]
            | ["COOKCHECK", addr, _, _, _] => {
                let check = words[0] == "COOKCHECK";
                let (start, prefix) = match &words[2 + usize::from(check)..] {
                    [] => (0, words[0].to_string()),
                    [start, tag] => (
                        start
                            .parse::<usize>()
                            .map_err(|_| "début de page invalide")?,
                        format!(
                            "{} #{}",
                            words[0],
                            tag.parse::<u32>().map_err(|_| "requête invalide")?
                        ),
                    ),
                    _ => unreachable!(),
                };
                if !check {
                    return self
                        .recipe_list(addr, start, &prefix)
                        .map_err(|e| format!("{prefix} {e}"));
                }
                let (sid, n) = address(addr).map_err(|e| format!("{prefix} {e}"))?;
                let cue = self
                    .mixer
                    .sequences
                    .get(&sid)
                    .and_then(|s| s.cues.get(&n))
                    .ok_or_else(|| format!("{prefix} cue absente"))?;
                return cue
                    .summary(
                        &self.groups,
                        words[2],
                        start,
                        &format!("{prefix} cue={sid}:{n}"),
                    )
                    .map_err(|e| format!("{prefix} {e}"));
            }
            _ => return Err("commande de recette invalide".into()),
        }
        Ok(words.join(" "))
    }
}
