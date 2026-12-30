//! A palette is a bounded tree of existing preset references, used only when
//! programming. Its expansion never becomes part of playback or a rendered frame.
mod capture;
mod color;
use super::*;
use color::{ColorMode, Levels};
use preset_refs::Preset;
use std::fmt::Write;

const MAX_PALETTES: usize = 128;
const MAX_MEMBERS: usize = 32;
const MAX_DEPTH: usize = 8;
const MAX_WRITES: usize = 65535;
type Catalog = Map<u16, Vec<Member>>;
type Path = [u16; MAX_DEPTH];

#[derive(Clone, Copy, PartialEq)]
pub(super) enum Member {
    Preset(u16, i32),
    Nested(u16),
}

fn ident(word: &str) -> Result<u16> {
    if word.len() > 5 || !word.bytes().all(|b| b.is_ascii_digit()) {
        return Err("identifiant 1..65535 attendu".into());
    }
    word.parse()
        .ok()
        .filter(|n| *n != 0)
        .ok_or("identifiant 1..65535 attendu".into())
}

impl Member {
    fn parse(token: &str) -> Result<Self> {
        if let Some(raw) = token.strip_prefix('G') {
            return Ok(Self::Nested(ident(raw)?));
        }
        let raw = token
            .strip_prefix('P')
            .ok_or("membre Pnuméro ou Gnuméro attendu")?;
        let (id, delta) = match raw.split_once(':') {
            Some((id, d)) => {
                let digits = d.strip_prefix(['+', '-']).unwrap_or(d);
                if digits.is_empty()
                    || digits.len() > 5
                    || !digits.bytes().all(|b| b.is_ascii_digit())
                {
                    return Err("décalage de preset invalide".into());
                }
                (id, offset(d)?)
            }
            None => (raw, 0),
        };
        Ok(Self::Preset(ident(id)?, delta))
    }
}

impl std::fmt::Display for Member {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Preset(id, 0) => write!(out, "P{id}"),
            Self::Preset(id, delta) => write!(out, "P{id}:{delta}"),
            Self::Nested(id) => write!(out, "G{id}"),
        }
    }
}

struct Leaf {
    id: u16,
    delta: i32,
    definition: Preset,
    path: Path,
}

#[derive(Default)]
struct Expansion {
    leaves: Vec<Leaf>,
    keys: BTreeSet<(&'static str, bool)>,
    depth: usize,
}

enum Readiness {
    Ready,
    Empty,
    Limit,
    Missing(u16, &'static str),
}

impl Readiness {
    fn token(&self) -> String {
        match self {
            Self::Ready => "OK".into(),
            Self::Empty => "EMPTY".into(),
            Self::Limit => "LIMIT".into(),
            Self::Missing(id, attr) => format!("{id}:{attr}"),
        }
    }
    fn check(&self) -> Result<()> {
        match self {
            Self::Ready => Ok(()),
            Self::Empty => Err("sélection vide".into()),
            Self::Limit => Err("plus de 65 535 valeurs à écrire, réduire la sélection".into()),
            Self::Missing(id, attr) => Err(format!("attribut {attr} absent du projecteur {id}")),
        }
    }
}

impl Expansion {
    fn build(engine: &Engine, library: &Catalog, root: u16) -> Result<Self> {
        let mut result = Self::default();
        result.collect(engine, library, root, [0; MAX_DEPTH], 0)?;
        Ok(result)
    }

    fn collect(
        &mut self,
        engine: &Engine,
        library: &Catalog,
        id: u16,
        mut path: Path,
        depth: usize,
    ) -> Result<()> {
        if path[..depth].contains(&id) {
            return Err(format!("cycle de palettes à G{id}"));
        }
        if depth == MAX_DEPTH {
            return Err("plus de 8 niveaux de palettes".into());
        }
        let members = library
            .get(&id)
            .ok_or_else(|| format!("palette {id} absente"))?;
        path[depth] = id;
        self.depth = self.depth.max(depth + 1);
        for &member in members {
            match member {
                Member::Nested(child) => self.collect(engine, library, child, path, depth + 1)?,
                Member::Preset(id, delta) => {
                    if self.leaves.len() == MAX_MEMBERS {
                        return Err("plus de 32 presets après expansion".into());
                    }
                    let definition = engine
                        .preset_info(id)
                        .map_err(|_| format!("preset {id} absent"))?;
                    // Two independent definitions for one key are ambiguous
                    // even if the two presets currently have the same value.
                    if !self.keys.insert((definition.attr, definition.relative)) {
                        let layer = if definition.relative { "REL" } else { "ABS" };
                        return Err(format!("attribut {} {layer} répété", definition.attr));
                    }
                    self.leaves.push(Leaf {
                        id,
                        delta,
                        definition,
                        path,
                    });
                }
            }
        }
        Ok(())
    }

    fn readiness(&self, engine: &Engine) -> Readiness {
        if engine.selection.is_empty() {
            return Readiness::Empty;
        }
        if engine.selection.len() * self.leaves.len() > MAX_WRITES {
            return Readiness::Limit;
        }
        for &id in &engine.selection {
            let profile = &engine.patch[&id].profile;
            for leaf in &self.leaves {
                if profile.width(leaf.definition.attr).is_none() {
                    return Readiness::Missing(id, leaf.definition.attr);
                }
            }
        }
        Readiness::Ready
    }
}

// Immediate parents, then all transitive parents. A node only enters the work
// list once, even while validating a proposed cyclic definition.
fn parents(library: &Catalog, id: u16) -> (BTreeSet<u16>, BTreeSet<u16>) {
    let mut reverse = Map::<u16, Vec<u16>>::new();
    for (&parent, members) in library {
        for member in members {
            if let Member::Nested(child) = member {
                reverse.entry(*child).or_default().push(parent);
            }
        }
    }
    let direct = reverse.get(&id).into_iter().flatten().copied().collect();
    let mut ancestors = BTreeSet::new();
    let mut pending = vec![id];
    while let Some(child) = pending.pop() {
        if let Some(items) = reverse.remove(&child) {
            for parent in items {
                if parent != id && ancestors.insert(parent) {
                    pending.push(parent);
                }
            }
        }
    }
    (direct, ancestors)
}

fn csv(items: impl IntoIterator<Item = impl ToString>) -> String {
    let result = items
        .into_iter()
        .map(|item| item.to_string())
        .collect::<Vec<_>>();
    if result.is_empty() {
        "-".into()
    } else {
        result.join(",")
    }
}

impl Engine {
    /// Only complete absolute RGB-based expansions are color swatches.
    /// A zero is still an explicit channel on recall.
    fn pool_expansion(&self, id: u16) -> Option<(Expansion, ColorMode)> {
        self.palettes.get(&id)?;
        let expansion = Expansion::build(self, &self.palettes, id).ok()?;
        if expansion.leaves.iter().any(|leaf| leaf.definition.relative) {
            return None;
        }
        let mode = ColorMode::from_attrs(expansion.leaves.iter().map(|leaf| leaf.definition.attr))?;
        Some((expansion, mode))
    }

    pub(super) fn pool_palette(&self, id: u16) -> Option<(&'static [&'static str], Levels)> {
        let (expansion, mode) = self.pool_expansion(id)?;
        let attrs = mode.attrs();
        let mut levels = Levels::default();
        for leaf in expansion.leaves {
            let index = attrs.iter().position(|&a| a == leaf.definition.attr)?;
            levels[index] = self.resolve(Value::Preset(leaf.id, leaf.delta), 0, 0);
        }
        Some((attrs, levels))
    }

    /// A named fixture or group can differ from the current programmer.
    /// Validate extended G on the exact target before expanding to USE, where
    /// the palette identity and the complete emitter set would be lost.
    pub fn pool_color_steps_for(&self, bank: &str, id: u16, ids: &[u16]) -> Option<String> {
        if ids.is_empty() {
            return None;
        }
        if bank == "G" {
            let attrs = self.pool_palette_attributes(id)?;
            if ids.iter().any(|&fid| {
                self.fixture_profile(fid)
                    .is_none_or(|profile| !Self::pool_fits(profile, attrs))
            }) {
                return None;
            }
        }
        self.pool_color_steps(bank, id)
    }

    /// Native steps for a single atomic SELECT + recall. Universal colors
    /// copy RGB levels. Palettes keep their live preset links and offsets.
    pub fn pool_color_steps(&self, bank: &str, id: u16) -> Option<String> {
        match bank {
            "C" => {
                let [r, g, b] = self.colors.get(&id)?;
                Some(format!("SET R {r} ; SET G {g} ; SET B {b}"))
            }
            "G" => {
                let (expansion, _) = self.pool_expansion(id)?;
                let mut steps = String::new();
                for leaf in expansion.leaves {
                    if !steps.is_empty() {
                        steps.push_str(" ; ");
                    }
                    write!(steps, "USE {}", leaf.id).unwrap();
                    if leaf.delta != 0 {
                        write!(steps, " OFFSET {}", leaf.delta).unwrap();
                    }
                }
                Some(steps)
            }
            _ => None,
        }
    }

    fn install_palette(&mut self, candidate: Catalog, changed: u16) -> Result<()> {
        // Only this palette and its ancestors can have a different expansion.
        // Recheck each at its real depth, including parents several hops away.
        let (_, ancestors) = parents(&candidate, changed);
        for id in std::iter::once(changed).chain(ancestors) {
            Expansion::build(self, &candidate, id).map_err(|e| format!("palette {id} · {e}"))?;
        }
        self.palettes = candidate;
        Ok(())
    }

    fn define_palette(&mut self, id: u16, tokens: &[&str]) -> Result<String> {
        if self.blind {
            return Err("définition de palette réservée au direct".into());
        }
        if !(1..=MAX_MEMBERS).contains(&tokens.len()) {
            return Err("palette de 1 à 32 membres attendue".into());
        }
        if self.palettes.len() == MAX_PALETTES && !self.palettes.contains_key(&id) {
            return Err("128 palettes au maximum".into());
        }
        let members = tokens
            .iter()
            .map(|token| Member::parse(token))
            .collect::<Result<Vec<_>>>()?;
        if self.palettes.get(&id) == Some(&members) {
            return Err("définition de palette inchangée".into());
        }
        let mut answer = format!("PALETTE {id}");
        for member in &members {
            write!(answer, " {member}").unwrap();
        }
        let mut candidate = self.palettes.clone();
        candidate.insert(id, members);
        self.install_palette(candidate, id)?;
        Ok(answer)
    }

    // A move at capacity replaces one key. The short-lived copy exists
    // on the editor only. Native RELINK rechecks every nested expansion.
    pub(super) fn change_pool_palette(
        &mut self,
        id: u16,
        destination: Option<u16>,
        remove: bool,
    ) -> Result<()> {
        if let Some(dest) = destination {
            if !remove && self.palettes.len() >= MAX_PALETTES {
                return Err("128 palettes au maximum".into());
            }
            self.palettes.insert(dest, self.palettes[&id].clone());
        }
        if remove {
            self.remove_palette(id, destination)?;
        }
        Ok(())
    }

    fn remove_palette(&mut self, id: u16, replacement: Option<u16>) -> Result<String> {
        if self.blind {
            return Err("suppression de palette réservée au direct".into());
        }
        let original = Expansion::build(self, &self.palettes, id)?;
        let Some(target) = replacement else {
            let (direct, _) = parents(&self.palettes, id);
            if !direct.is_empty() {
                return Err(format!(
                    "palette utilisée par {} {}, choisir RELINK",
                    direct.len(),
                    if direct.len() == 1 {
                        "parent direct"
                    } else {
                        "parents directs"
                    }
                ));
            }
            self.palettes.remove(&id);
            self.pool_names.remove(&(preset_pools::Bank::Palette, id));
            return Ok(format!("UNPALETTE {id}"));
        };
        if id == target {
            return Err("la palette de remplacement doit être distincte".into());
        }
        if original.keys != Expansion::build(self, &self.palettes, target)?.keys {
            return Err(
                "la palette de remplacement doit avoir les mêmes attributs et couches".into(),
            );
        }
        let mut candidate = self.palettes.clone();
        candidate.remove(&id);
        for member in candidate.values_mut().flatten() {
            if *member == Member::Nested(id) {
                *member = Member::Nested(target);
            }
        }
        self.install_palette(candidate, target)?;
        self.pool_names.remove(&(preset_pools::Bank::Palette, id));
        Ok(format!("UNPALETTE {id} RELINK {target}"))
    }

    fn recall_palette(&mut self, id: u16, copy: bool, now: u64) -> Result<String> {
        let expansion = Expansion::build(self, &self.palettes, id)?;
        expansion.readiness(self).check()?;
        // From here on the operation cannot fail. Only preset links or
        // numeric copies enter the active programmer, never palette IDs.
        for leaf in expansion.leaves {
            self.program_preset(leaf.id, leaf.definition, leaf.delta, copy, now);
        }
        Ok(format!(
            "APPLYPALETTE {id}{}",
            if copy { " COPY" } else { "" }
        ))
    }

    pub(super) fn palette_command(&mut self, words: &[&str], now: u64) -> Result<String> {
        match words {
            ["PALETTE", n, mode, first, levels @ ..] if mode.starts_with("RGB") => {
                self.install_color(n, mode, first, levels)?;
                Ok(words.join(" "))
            }
            ["PALETTE", n, members @ ..] => self.define_palette(ident(n)?, members),
            ["UNPALETTE", n] => self.remove_palette(ident(n)?, None),
            ["UNPALETTE", n, "RELINK", to] => self.remove_palette(ident(n)?, Some(ident(to)?)),
            ["APPLYPALETTE", n] | ["APPLYPALETTE", n, "COPY"] => {
                self.recall_palette(ident(n)?, words.len() == 3, now)
            }
            _ => Err("commande de palette invalide".into()),
        }
    }

    /// Pure inspection for the editor's detached copy. Includes the verb.
    pub fn palette_view(&self, words: &[&str]) -> Result<String> {
        let ["PALETTEVIEW", raw, tag] = words else {
            return Err("PALETTEVIEW #0 numéro et requête attendus".into());
        };
        let tag = tag
            .parse::<u64>()
            .ok()
            .filter(|_| tag.len() <= 20 && tag.bytes().all(|b| b.is_ascii_digit()))
            .ok_or("PALETTEVIEW #0 requête invalide")?;
        let id = if *raw == "0" {
            0
        } else {
            ident(raw).map_err(|e| format!("PALETTEVIEW #{tag} {e}"))?
        };
        self.describe_palette(id, tag)
            .map_err(|e| format!("PALETTEVIEW #{tag} {e}"))
    }

    fn describe_palette(&self, id: u16, tag: u64) -> Result<String> {
        let members = self.palettes.get(&id);
        let mut answer = format!(
            "PALETTEVIEW #{tag} id={id} exists={} blind={} selection={} ids={}",
            u8::from(members.is_some()),
            u8::from(self.blind),
            self.selection.len(),
            csv(self.selection.iter().take(12))
        );
        let catalog = csv(self.palettes.keys());
        let Some(members) = members else {
            write!(
                answer,
                " ready=NONE catalog={catalog} direct=- parents=- ancestors=- depth=0 total=0"
            )
            .unwrap();
            return Ok(answer);
        };
        let resolved = Expansion::build(self, &self.palettes, id)?;
        let (direct, ancestors) = parents(&self.palettes, id);
        write!(
            answer,
            " ready={} catalog={catalog} direct={} parents={} ancestors={} depth={} total={}",
            resolved.readiness(self).token(),
            csv(members),
            csv(direct),
            csv(ancestors),
            resolved.depth,
            resolved.leaves.len()
        )
        .unwrap();
        for leaf in resolved.leaves {
            let preset = leaf.definition;
            let (kind, level) = if preset.relative {
                (
                    "REL",
                    self.signed_value(relative::Adjustment::Preset(leaf.id, leaf.delta), 0, 0),
                )
            } else {
                (
                    "ABS",
                    i32::from(self.resolve(Value::Preset(leaf.id, leaf.delta), 0, 0)),
                )
            };
            write!(
                answer,
                " {}@{kind}@{}@{}@{}@{level}@",
                leaf.id, preset.attr, leaf.delta, preset.value
            )
            .unwrap();
            for (index, n) in leaf.path.iter().take_while(|&&n| n != 0).enumerate() {
                if index != 0 {
                    answer.push(':');
                }
                write!(answer, "{n}").unwrap();
            }
        }
        if answer.len() > 8100 {
            return Err("aperçu de palette trop long".into());
        }
        Ok(answer)
    }
}
