//! Resolved, blind-only guest levels. Never deserialize a template or run a
//! macro on the writer. Only the local master can publish a checked BATCH.
use super::{
    decimal, number,
    plan::{detached, MAX_BODY, MAX_STEPS},
    Result,
};
use crate::{
    actions,
    profiles::attribute,
    session::{Journal, Session},
};
use std::{collections::BTreeMap, fmt::Write};

const MAX_FIXTURES: usize = 16;
const MAX_ROWS: usize = 512;
const PAGE: usize = 128;
const INVALID: &str = "état du programmeur aveugle non vérifiable";
const CHANGED: &str = "périmètre modifié, nouvelle attribution Modèle requise";
const BOUNDS: &str = "niveau de 0 à 65 535 ou décalage de −65 535 à 65 535 attendu";

fn ids(raw: &str) -> Result<Vec<u16>> {
    let mut result = Vec::new();
    for word in raw.split(',') {
        let id = number(word)?;
        if result.len() == MAX_FIXTURES || result.contains(&id) || id.to_string() != word {
            return Err("sélection attendue de 1 à 16 appareils distincts en ordre".into());
        }
        result.push(id);
    }
    Ok(result)
}

fn list(items: &[u16]) -> String {
    items
        .iter()
        .map(u16::to_string)
        .collect::<Vec<_>>()
        .join(",")
}

#[derive(Eq, PartialEq)]
pub(super) struct Scope {
    revision: u64,
    ids: Vec<u16>,
    pub grid: String,
}

impl Scope {
    fn read(copy: &mut Session, revision: u64) -> Result<Self> {
        let raw = copy.engine.apply("ACTIONSTATE", 0).map_err(|_| INVALID)?;
        let Some((count, selected)) = raw
            .strip_prefix("blind=1 selection=")
            .and_then(|s| s.split_once(" ids="))
        else {
            return Err("programmeur aveugle obligatoire".into());
        };
        let ids = ids(selected).map_err(|_| "sélectionner de 1 à 16 appareils en aveugle")?;
        if count != ids.len().to_string() {
            return Err("sélection aveugle limitée à 16 appareils, aucun extrait accepté".into());
        }
        let grid = copy
            .engine
            .apply("GRIDVIEW SIGNED", 0)
            .map_err(|_| INVALID)?;
        Ok(Self {
            revision,
            ids,
            grid,
        })
    }
    pub(super) fn capture(journal: &Journal, revision: u64) -> Result<Self> {
        Self::read(&mut detached(journal)?, revision)
    }
    pub(super) fn statement(&self, session: u64) -> String {
        format!(
            "COLLAB SCOPE session={session} blind=1 ids={} revision={}",
            list(&self.ids),
            self.revision
        )
    }
    pub(super) fn state(&self) -> String {
        format!(
            "blind=1 selection={} ids={}",
            self.ids.len(),
            list(&self.ids)
        )
    }
    pub(super) fn verify(&self, journal: &Journal, revision: u64) -> Result<()> {
        self.current(revision)?;
        if *self != Self::capture(journal, revision)? {
            return Err(CHANGED.into());
        }
        Ok(())
    }
    pub(super) fn current(&self, revision: u64) -> Result<()> {
        if revision != self.revision {
            return Err(CHANGED.into());
        }
        Ok(())
    }
    pub(super) fn check_ids(&self, raw: &str) -> Result<()> {
        if self.ids != ids(raw)? {
            return Err(CHANGED.into());
        }
        Ok(())
    }
}

fn level(raw: &str, relative: bool) -> Result<String> {
    let unsigned = if relative {
        raw.strip_prefix(['+', '-']).unwrap_or(raw)
    } else {
        raw
    };
    let n = i32::from(decimal::<u16>(unsigned).map_err(|_| BOUNDS)?);
    Ok(if raw.starts_with('-') { -n } else { n }.to_string())
}

#[derive(PartialEq, Eq)]
struct Step {
    verb: &'static str,
    attr: &'static str,
    value: String,
}
impl Step {
    fn parse(raw: &str) -> Result<Self> {
        let tokens: Vec<_> = raw.split_ascii_whitespace().collect();
        let [op, a, rest @ ..] = tokens.as_slice() else {
            return Err("action incomplète".into());
        };
        let attr = attribute(a).map_err(|_| "attribut non autorisé")?;
        if !matches!(
            attr,
            "DIM"
                | "R"
                | "G"
                | "B"
                | "W"
                | "A"
                | "LIME"
                | "UV"
                | "C"
                | "M"
                | "Y"
                | "CTO"
                | "CTB"
                | "CCT"
        ) {
            return Err("attribut hors intensité ou couleur".into());
        }
        let (verb, value) = match (*op, rest) {
            ("RESET", []) => ("RESET", "-".into()),
            ("ADJUST", ["OFF"]) => ("ADJUST", "OFF".into()),
            ("ADJUST" | "SET", [v] | [v, "THRU", _]) => {
                let rel = *op == "ADJUST";
                let mut value = level(v, rel)?;
                if rest.len() == 3 {
                    write!(value, ":{}", level(rest[2], rel)?).unwrap();
                }
                (if rel { "ADJUST" } else { "SET" }, value)
            }
            _ => return Err("SET, ADJUST ou RESET d’un attribut requis".into()),
        };
        Ok(Self { verb, attr, value })
    }
    fn command(&self) -> String {
        if self.verb == "RESET" {
            format!("RESET {}", self.attr)
        } else {
            format!(
                "{} {} {}",
                self.verb,
                self.attr,
                self.value.replace(':', " THRU ")
            )
        }
    }
}

#[derive(PartialEq, Eq)]
pub(super) struct Plan {
    ids: Vec<u16>,
    steps: Vec<Step>,
    pub body: String,
}

impl Plan {
    pub(super) fn parse(raw: &str) -> Result<Self> {
        if raw.len() > MAX_BODY {
            return Err("lot Modèle limité à 2 048 octets, périmètre compris".into());
        }
        let mut words = super::Words(raw);
        if words.word()? != "MODEL" || words.word()? != "BLIND" {
            return Err("rôle Modèle limité aux propositions MODEL BLIND".into());
        }
        let ids = ids(words.word()?)?;
        let normalized = actions::normalize(words.0).map_err(|_| "liste d’actions non admise")?;
        let mut steps = Vec::new();
        for (index, line) in normalized.split(" ; ").enumerate() {
            if index >= MAX_STEPS {
                return Err("16 actions de modèle au maximum".into());
            }
            steps.push(
                Step::parse(line).map_err(|e| format!("action {} refusée ({e})", index + 1))?,
            );
        }
        let body = steps
            .iter()
            .map(Step::command)
            .collect::<Vec<_>>()
            .join(" ; ");
        if format!("MODEL BLIND {} {body}", list(&ids)).len() > MAX_BODY
            || actions::normalize(&body)? != body
        {
            return Err("lot Modèle normalisé trop long ou invalide".into());
        }
        Ok(Self { ids, steps, body })
    }

    pub(super) fn preview(&self, scope: &Scope, journal: &Journal, revision: u64) -> Result<Proof> {
        scope.current(revision)?;
        if self.ids != scope.ids {
            return Err(CHANGED.into());
        }
        let mut copy = detached(journal)?;
        if Scope::read(&mut copy, revision)? != *scope {
            return Err(CHANGED.into());
        }
        let mut previous = read_values(&mut copy, scope)?;
        let header = format!(" scope=BLIND ids={}", list(&self.ids));
        let mut proof = Proof {
            master: header.clone(),
            guest: header,
            layers: Vec::new(),
        };
        for (i, step) in self.steps.iter().enumerate() {
            copy.engine
                .program_edit(&step.command(), 0)
                .map_err(|_| format!("action {} refusée sur la sélection aveugle", i + 1))?;
            let observed = read_values(&mut copy, scope)?;
            proof
                .record(step, &self.ids, &mut previous, &observed)
                .map_err(|_| {
                    format!(
                        "action {} refusée, valeurs simples et périmètre vérifiable requis",
                        i + 1
                    )
                })?;
            if observed != previous {
                return Err(CHANGED.into());
            }
        }
        if Scope::read(&mut copy, revision)? != *scope {
            return Err(CHANGED.into());
        }
        Ok(proof)
    }
}

type Pair = [String; 2];
type Values = BTreeMap<(u16, &'static str), Pair>;

/// A complete snapshot is required to compare adjacent steps. Do not accept a
/// truncated selection, a missing page or a direct trim in a blind context.
fn read_values(copy: &mut Session, scope: &Scope) -> Result<Values> {
    let mut values = Values::new();
    let mut start = 0;
    let mut count = None;
    // PROGRAMMER shows only the first 12 IDs. The exact ordered list (up
    // to 16) was checked separately with ACTIONSTATE and the whole grid.
    let extra = format!(
        " blind=1 selection={} ids={}",
        scope.ids.len(),
        list(&scope.ids[..scope.ids.len().min(12)])
    );
    loop {
        let raw = copy
            .engine
            .apply(&format!("PROGRAMMER {start} 1"), 0)
            .map_err(|_| INVALID)?;
        let prefix = format!("PROGRAMMER #1 start={start} total=");
        let (total, rows) = raw
            .strip_prefix(&prefix)
            .and_then(|s| s.split_once(&extra))
            .ok_or(INVALID)?;
        let total = decimal::<usize>(total)?;
        if total > MAX_ROWS {
            return Err("modèle limité à 512 lignes du programmeur aveugle".into());
        }
        if total < start
            || count.replace(total).is_some_and(|n| n != total)
            || (!rows.is_empty() && !rows.starts_with(' '))
        {
            return Err(INVALID.into());
        }
        for row in rows.split_ascii_whitespace() {
            let parts: Vec<_> = row.split('@').collect();
            let [id, a, abs, rel, "-"] = parts.as_slice() else {
                return Err(INVALID.into());
            };
            let key = (number(id)?, attribute(a).map_err(|_| INVALID)?);
            if values
                .insert(key, [(*abs).to_owned(), (*rel).to_owned()])
                .is_some()
            {
                return Err(INVALID.into());
            }
        }
        start = (start + PAGE).min(total);
        if values.len() != start {
            return Err(INVALID.into());
        }
        if start == total {
            return Ok(values);
        }
    }
}

#[derive(PartialEq, Eq)]
pub(super) struct Proof {
    pub master: String,
    pub guest: String,
    // Include the other layer on each key in the equality check. It never
    // crosses the wire. Neither does the previous value in a guest SHOW.
    layers: Vec<Pair>,
}

impl Proof {
    fn record(
        &mut self,
        step: &Step,
        ids: &[u16],
        expected: &mut Values,
        observed: &Values,
    ) -> Result<()> {
        let mut before = Vec::new();
        let mut after = Vec::new();
        let layer = usize::from(step.verb == "ADJUST");
        let clear = matches!(step.value.as_str(), "-" | "OFF");
        let empty = ["-".to_owned(), "-".to_owned()];
        for &id in ids {
            let key = (id, step.attr);
            let mut pair = expected.get(&key).unwrap_or(&empty).clone();
            for (index, value) in pair.iter().enumerate() {
                if value != "-" && level(value, index == 1)? != *value {
                    return Err(INVALID.into());
                }
            }
            self.layers.push(pair.clone());
            let value = &observed.get(&key).unwrap_or(&empty)[layer];
            if clear != (value == "-") || (!clear && level(value, layer == 1)? != *value) {
                return Err(INVALID.into());
            }
            before.push(pair[layer].clone());
            after.push(value.clone());
            pair[layer].clone_from(value);
            if pair == empty {
                expected.remove(&key);
            } else {
                expected.insert(key, pair);
            }
        }
        let suffix = format!("{}@{}", after.join(","), step.value);
        write!(
            self.master,
            " {}@{}@{}@{suffix}",
            step.verb,
            step.attr,
            before.join(",")
        )
        .unwrap();
        write!(self.guest, " {}@{}@HIDDEN@{suffix}", step.verb, step.attr).unwrap();
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signed_grid_guest_scope_compares_world_positions_and_revision() {
        let mut s = Session::default();
        for cmd in [
            "PATCHSET 1:1:1:DIM 2:1:2:DIM",
            "BLIND ON",
            "GRID MAP SIGNED 2:-5:-6:-1 1:-3:-6:-1",
        ] {
            s.execute(cmd, 0).unwrap();
        }
        let scope = Scope::capture(&s.journal, 77).unwrap();
        assert!(scope.grid.ends_with("2@-5@-6@-1@0 1@-3@-6@-1@1"));
        scope.verify(&s.journal, 77).unwrap();
        assert!(scope.verify(&s.journal, 78).is_err());
        // Same IDs, order, ranks and local u16 values. Only the origin changes.
        s.execute("GRID TRANSLATE SIGNED -1 0 0", 0).unwrap();
        assert!(scope.verify(&s.journal, 77).is_err());
        s.execute("UNDO", 0).unwrap();
        scope.verify(&s.journal, 77).unwrap();
    }
}
