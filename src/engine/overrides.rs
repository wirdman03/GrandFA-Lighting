//! Transient, operator-owned overrides. They never enter the playback tracks,
//! programmer, journal, replicated commands or the set of stored cue values.
use super::*;
use std::fmt::Write;

const MAX_TARGETS: usize = 256;
const MAX_PARKED: usize = 512;

struct Light {
    // Preserve the user's selection order as well as membership. Reordering
    // a group during identification must not silently target the next ID.
    selection: Vec<u16>,
    targets: BTreeSet<u16>,
    target: Option<u16>,
    high: u16,
    low: Option<u16>,
    rgb: bool,
    start: u64,
    duration: u64,
}

impl Light {
    fn left(&self, now: u64) -> u64 {
        self.duration.saturating_sub(now.saturating_sub(self.start))
    }

    fn value(&self, (i, a): Key, now: u64) -> Option<(u16, &'static str)> {
        let dim = a == "DIM";
        if !(dim || self.rgb && matches!(a, "R" | "G" | "B")) {
            return None;
        }
        if self.left(now) == 0 || !self.targets.contains(&i) {
            return None;
        }
        if self.target.is_some_and(|id| id != i) {
            return if dim {
                self.low.map(|v| (v, "LOWLIGHT"))
            } else {
                None
            };
        }
        Some((if dim { self.high } else { 65535 }, "HIGHLIGHT"))
    }
}

#[derive(Default)]
pub(super) struct State {
    generation: u64,
    parked: Map<Key, u16>,
    light: Option<Light>,
}
impl State {
    pub(super) fn active_at(&self, now: u64) -> bool {
        !self.parked.is_empty() || self.light.as_ref().is_some_and(|light| light.left(now) > 0)
    }
    pub fn inactive(&self) -> bool {
        self.parked.is_empty() && self.light.is_none()
    }
    pub fn value(&self, k: Key, now: u64) -> Option<(u16, &'static str)> {
        if let Some(&level) = self.parked.get(&k) {
            return Some((level, "PARK"));
        }
        self.light.as_ref()?.value(k, now)
    }
    fn changed(&mut self) {
        // Never wrap or make release dependent on an unused version number.
        self.generation = self.generation.saturating_add(1);
    }
    fn clear(&mut self) {
        if !self.inactive() {
            self.parked.clear();
            self.light = None;
            self.changed();
        }
    }
    fn off(&mut self) {
        if self.light.take().is_some() {
            self.changed();
        }
    }
    pub fn tick(&mut self, now: u64) {
        if self.light.as_ref().is_some_and(|h| h.left(now) == 0) {
            self.off();
        }
    }
    pub fn after(&mut self, answer: &str, selection: &[u16], blind: bool) {
        // The command has succeeded. Failed edits leave both layers alone.
        if matches!(answer, "RELEASE" | "STOP ALL")
            || matches!(
                answer.split_whitespace().next(),
                Some("PATCH" | "PATCHSET" | "MOVESET" | "REPATCH" | "PROFILESET" | "CELL")
            )
        {
            self.clear();
        } else if self
            .light
            .as_ref()
            .is_some_and(|h| blind || h.selection != selection)
        {
            self.off();
        }
    }
}

fn unsigned(word: &str) -> Result<u64> {
    let n = word.parse::<u64>().map_err(|_| "entier décimal attendu")?;
    if word != n.to_string() {
        return Err("entier décimal attendu".into());
    }
    Ok(n)
}
fn level(word: &str) -> Result<u16> {
    unsigned(word)?
        .try_into()
        .map_err(|_| "niveau hors de 0 à 65535".into())
}
fn fixture(word: &str) -> Result<u16> {
    level(word).and_then(|i| if i == 0 { Err("ID nul".into()) } else { Ok(i) })
}

impl Engine {
    fn override_status(&self, tag: u64, revision: u64, now: u64) -> String {
        let state = &self.overrides;
        let mut out = format!(
            "OVERRIDE #{tag} revision={revision} generation={} blind={} selected={} ids=",
            state.generation,
            u8::from(self.blind),
            self.selection.len()
        );
        if (1..=MAX_TARGETS).contains(&self.selection.len()) {
            for (index, id) in self.selection.iter().enumerate() {
                if index != 0 {
                    out.push(',');
                }
                write!(out, "{id}").unwrap();
            }
        } else {
            out.push('-');
        }
        if let Some(h) = &state.light {
            let target = h
                .target
                .map_or_else(|| "ALL".to_string(), |id| id.to_string());
            let low = h.low.map_or_else(|| "KEEP".to_string(), |n| n.to_string());
            let color = if h.rgb { "RGB" } else { "DIM" };
            write!(
                out,
                " target={target} high={} low={low} color={color} left_ms={}",
                h.high,
                h.left(now)
            )
            .unwrap();
        } else {
            out.push_str(" target=- high=- low=- color=- left_ms=0");
        }
        write!(out, " parked={}", state.parked.len()).unwrap();
        for ((i, a), v) in &state.parked {
            write!(out, " {i}@{a}@{v}").unwrap();
        }
        out
    }

    fn override_targets(&self) -> Result<()> {
        if self.blind {
            return Err("utiliser la sélection directe".into());
        }
        if !(1..=MAX_TARGETS).contains(&self.selection.len()) {
            return Err("sélection directe de 1 à 256 ID attendue".into());
        }
        Ok(())
    }

    fn highlight(&mut self, args: &[&str], now: u64) -> Result<()> {
        let [target, high, low, color @ ("DIM" | "RGB"), ms] = args else {
            return Err("HIGHLIGHT cible haut bas DIM|RGB durée_ms".into());
        };
        self.override_targets()?;
        let target = match *target {
            "ALL" => None,
            word => {
                let i = fixture(word)?;
                if !self.selection.contains(&i) {
                    return Err("cible hors sélection".into());
                }
                Some(i)
            }
        };
        let high = level(high)?;
        let low = match *low {
            "KEEP" => None,
            word => Some(level(word)?),
        };
        if low.is_some_and(|v| v > high) {
            return Err("niveau bas supérieur au niveau haut".into());
        }
        let duration = unsigned(ms)?;
        if !(1_000..=60_000).contains(&duration) {
            return Err("durée de 1000 à 60000 ms attendue".into());
        }
        let rgb = *color == "RGB";
        for &i in &self.selection {
            let raised = target.is_none_or(|id| id == i);
            if !raised && low.is_none() {
                continue;
            }
            let profile = &self.patch[&i].profile;
            if profile.width("DIM").is_none() {
                return Err(format!("DIM absent de l’ID {i}"));
            }
            if raised && rgb && ["R", "G", "B"].iter().any(|a| profile.width(a).is_none()) {
                return Err(format!("RVB incomplet sur l’ID {i}"));
            }
        }
        self.overrides.light = Some(Light {
            selection: self.selection.clone(),
            targets: self.selection.iter().copied().collect(),
            target,
            high,
            low,
            rgb,
            start: now,
            duration,
        });
        self.overrides.changed();
        Ok(())
    }

    fn park(&mut self, attribute: &str, setting: &str, now: u64) -> Result<()> {
        self.override_targets()?;
        let a = attr(attribute)?;
        self.check_selection(a)?;
        let fixed = match setting {
            "HOLD" if self.overrides.light.is_some() => {
                return Err("arrêter le repérage avant de capturer des niveaux".into())
            }
            "HOLD" => None,
            word => Some(level(word)?),
        };
        if self.overrides.parked.len() + self.selection.len() > MAX_PARKED {
            return Err("capacité de 512 maintiens dépassée".into());
        }
        // Two phases. A conflict on the last ID never changes the first ID.
        // Captures refer to the same time, before parent and master factors.
        let mut proposed = Vec::with_capacity(self.selection.len());
        for &i in &self.selection {
            let key = (i, a);
            if self.overrides.parked.contains_key(&key) {
                return Err(format!("maintien déjà présent sur {i} {a}"));
            }
            let v = fixed.unwrap_or_else(|| self.capture_override(key, now));
            proposed.push((key, v));
        }
        self.overrides.parked.extend(proposed);
        self.overrides.changed();
        Ok(())
    }

    fn edit_override(&mut self, args: &[&str], now: u64) -> Result<()> {
        match args {
            ["CLEAR"] => self.overrides.clear(),
            ["REMOVE", ident, attribute] => {
                let key = (fixture(ident)?, attr(attribute)?);
                if self.overrides.parked.remove(&key).is_none() {
                    return Err("maintien absent".into());
                }
                self.overrides.changed();
            }
            ["UNPARK", attribute] => {
                self.override_targets()?;
                let a = attr(attribute)?;
                let before = self.overrides.parked.len();
                for &i in &self.selection {
                    self.overrides.parked.remove(&(i, a));
                }
                if self.overrides.parked.len() == before {
                    return Err("aucun maintien correspondant dans la sélection".into());
                }
                self.overrides.changed();
            }
            _ if self.overrides.generation == u64::MAX => {
                return Err("génération des maintiens épuisée".into())
            }
            ["PARK", attribute, setting] => return self.park(attribute, setting, now),
            ["HIGHLIGHT", tail @ ..] => return self.highlight(tail, now),
            _ => return Err("opération de repérage ou de maintien incorrecte".into()),
        }
        Ok(())
    }

    /// Called exclusively by the local live editor with its authoritative
    /// journal revision. No redirected control, macro or cold replay enters here.
    pub fn override_command(&mut self, line: &str, revision: u64, now: u64) -> Result<String> {
        if line.len() > 192 || !line.is_ascii() || line.bytes().any(|b| b.is_ascii_control()) {
            return Err("OVERRIDE #0 message illisible ou trop long".into());
        }
        let mut words = line.split_ascii_whitespace();
        if words.next() != Some("OVERRIDE") {
            return Err("OVERRIDE #0 commande attendue".into());
        }
        let tag = words
            .next()
            .and_then(|v| unsigned(v).ok())
            .filter(|&t| t != 0)
            .ok_or("OVERRIDE #0 requête invalide")?;
        let args = words.collect::<Vec<_>>();
        self.overrides.tick(now);
        (|| -> Result<String> {
            match args.as_slice() {
                ["VIEW"] => (),
                ["OFF"] => self.overrides.off(),
                [rev, gen, _, ..] => {
                    if unsigned(rev)? != revision || unsigned(gen)? != self.overrides.generation {
                        return Err("état périmé, relire la sélection et les maintiens".into());
                    }
                    self.edit_override(&args[2..], now)?;
                }
                _ => return Err("lecture ou révision et génération attendues".into()),
            }
            Ok(self.override_status(tag, revision, now))
        })()
        .map_err(|e| format!("OVERRIDE #{tag} {e}"))
    }
}
