//! Universal DIM entries live in the ordinary preset pool. RGB swatches
//! are copied into the programmer. Rendering never consults their catalog.
use super::*;
use std::fmt::Write;

const PAGE: u16 = 720;
const RGB: [&str; 3] = ["R", "G", "B"];
const CMY: [&str; 3] = ["C", "M", "Y"];
type Color = [u16; 3];

#[derive(Clone, Copy)]
struct MixTarget {
    id: u16,
    additive: bool,
}

impl MixTarget {
    fn keys(self, rgb: Color) -> impl Iterator<Item = (Key, Value)> {
        let (attrs, values) = if self.additive {
            (RGB, rgb)
        } else {
            (CMY, rgb.map(|v| u16::MAX - v))
        };
        attrs
            .into_iter()
            .zip(values)
            .map(move |(attr, v)| ((self.id, attr), Value::Level(v)))
    }
}

fn decimal<T: std::str::FromStr>(word: &str) -> Option<T> {
    if word.len() > 20
        || word.is_empty()
        || (word.starts_with('0') && word != "0")
        || !word.bytes().all(|c| c.is_ascii_digit())
    {
        return None;
    }
    word.parse().ok()
}

fn slot(word: &str) -> Result<u16> {
    decimal(word)
        .filter(|&v| v != 0)
        .ok_or("numéro de preset de 1 à 65535 attendu".into())
}

#[derive(Clone, Copy)]
enum Generation {
    Dim(u16),
    Color {
        hues: u16,
        saturations: u16,
        by_hue: bool,
    },
}

enum Cell {
    Dim(u16),
    Color(Color),
    Occupied, // relative or another attribute in the ordinary preset pool
}

impl Cell {
    fn append(&self, out: &mut String) {
        match self {
            Self::Occupied => out.push_str("XXXX"),
            Self::Dim(value) => write!(out, "{value:04X}").unwrap(),
            Self::Color([r, g, b]) => {
                // Six big-endian bytes fit exactly eight Base64 digits.
                const BASE64: &[u8; 64] =
                    b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
                let word = (u64::from(*r) << 32) | (u64::from(*g) << 16) | u64::from(*b);
                for index in (0..8).rev() {
                    out.push(char::from(BASE64[((word >> (6 * index)) & 63) as usize]));
                }
            }
        }
    }
}

// HSV with V=1, hue i/H of a turn and saturation (S-j)/S. No white
// duplicates or repeated endpoint. Round once, half up, in each channel.
fn color(h: u16, s: u16, i: u16, j: u16) -> Color {
    let f = (6 * i) % h;
    let pure = match 6 * i / h {
        0 => [h, f, 0],
        1 => [h - f, h, 0],
        2 => [0, h, f],
        3 => [0, h - f, h],
        4 => [f, 0, h],
        _ => [h, 0, h - f],
    };
    let d = u32::from(h * s);
    pure.map(|c| ((u32::from(h * j + c * (s - j)) * 65535 + d / 2) / d) as u16)
}

impl Generation {
    fn parse(first: u16, family: &str, params: &[&str]) -> Result<Self> {
        let range = |word: &str, min, max| decimal::<u16>(word).filter(|v| (min..=max).contains(v));
        let generation = match (family, params) {
            ("DIM", [raw]) => Self::Dim(range(raw, 5, 50).ok_or("incrément de 5 à 50 attendu")?),
            ("COLOR", [h, s, order @ ("HUE" | "SATURATION")]) => Self::Color {
                hues: range(h, 3, 36).ok_or("de 3 à 36 teintes attendues")?,
                saturations: range(s, 1, 20).ok_or("de 1 à 20 saturations attendues")?,
                by_hue: *order == "HUE",
            },
            _ => {
                return Err(
                    "DIM avec incrément ou COLOR avec teintes, saturations et tri attendu".into(),
                )
            }
        };
        first
            .checked_add(generation.count() - 1)
            .ok_or("numéro de preset supérieur à 65535")?;
        Ok(generation)
    }

    fn family(self) -> &'static str {
        match self {
            Self::Dim(_) => "DIM",
            Self::Color { .. } => "COLOR",
        }
    }

    fn count(self) -> u16 {
        match self {
            Self::Dim(step) => 100u16.div_ceil(step) + 1,
            Self::Color {
                hues, saturations, ..
            } => hues * saturations,
        }
    }

    fn cell(self, index: u16) -> Cell {
        match self {
            Self::Dim(step) => {
                Cell::Dim(((u32::from((index * step).min(100)) * 65535 + 50) / 100) as u16)
            }
            Self::Color {
                hues,
                saturations,
                by_hue,
            } => {
                let (i, j) = if by_hue {
                    (index / saturations, index % saturations)
                } else {
                    (index % hues, index / hues)
                };
                Cell::Color(color(hues, saturations, i, j))
            }
        }
    }
}

#[derive(Clone, Copy)]
enum Action {
    Generate(Generation),
    Store(Color),
    Replace(Color),
    Remove,
    Apply,
}

#[derive(Clone, Copy)]
pub struct UniversalEdit {
    first: u16,
    action: Action,
}

impl UniversalEdit {
    /// Only canonical statements can be journalled. Never admit a query,
    /// wrapper, additional action or reference to an external device here.
    pub fn parse(record: &str) -> Result<Self> {
        if record.len() > 128 {
            return Err("édition de preset trop longue".into());
        }
        let fields = record.split(' ').collect::<Vec<_>>();
        match fields.as_slice() {
            ["CREATEPRESETS", family, first, params @ ..] => {
                let first = slot(first)?;
                Ok(Self {
                    first,
                    action: Action::Generate(Generation::parse(first, family, params)?),
                })
            }
            ["COLORPRESET", first, params @ ..] => {
                let action = match params {
                    ["APPLY"] => Action::Apply,
                    ["REMOVE"] => Action::Remove,
                    [op @ ("STORE" | "REPLACE"), r, g, b] => {
                        let level = |word| {
                            decimal::<u16>(word).ok_or("composante RGB de 0 à 65535 attendue")
                        };
                        let rgb = [level(r)?, level(g)?, level(b)?];
                        if *op == "STORE" {
                            Action::Store(rgb)
                        } else {
                            Action::Replace(rgb)
                        }
                    }
                    _ => return Err("STORE ou REPLACE avec RGB, REMOVE ou APPLY attendu".into()),
                };
                Ok(Self {
                    first: slot(first)?,
                    action,
                })
            }
            _ => Err("CREATEPRESETS ou COLORPRESET attendu".into()),
        }
    }

    pub fn receipt(self, tag: &str, revision: u64) -> String {
        let first = self.first;
        let name = match self.action {
            Action::Generate(g) => {
                return format!(
                    "CREATEPRESETS #{tag} {} {first} count={} revision={revision}",
                    g.family(),
                    g.count()
                )
            }
            Action::Store(_) => "STORE",
            Action::Replace(_) => "REPLACE",
            Action::Remove => "REMOVE",
            Action::Apply => "APPLY",
        };
        format!("COLORPRESET #{tag} {first} {name} revision={revision}")
    }
}

/// A large recall stages only the working absolute layer. No playback,
/// effect clocks, overrides or relative adjustments are ever exchanged.
pub struct ColorLayer {
    first: u16,
    color: Color,
    blind: bool,
    muted: bool,
    targets: Vec<MixTarget>,
    programmer: programmer::Layer<Value>,
    fades: Option<program_fades::Lane>,
}

impl Engine {
    fn universal_cell(&self, family: &str, id: u16) -> Option<Cell> {
        if family == "COLOR" {
            return self.colors.get(&id).copied().map(Cell::Color);
        }
        match self.presets.get(&id) {
            Some(("DIM", value)) => Some(Cell::Dim(*value)),
            Some(_) => Some(Cell::Occupied),
            None => self.preset_occupied(id).then_some(Cell::Occupied),
        }
    }

    /// A plan and a page use the same slot encoding. A plan also reports
    /// every conflicting position, without filtering or changing the pool.
    pub fn universal_view(&self, line: &str, revision: u64) -> Result<String> {
        let mut header = line.split_whitespace();
        let verb = header
            .next()
            .filter(|v| matches!(*v, "PRESETPAGE" | "PRESETPLAN"))
            .ok_or("lecture de presets attendue")?;
        let tag = header
            .next()
            .filter(|word| decimal::<u64>(word).is_some_and(|n| n != 0))
            .ok_or_else(|| format!("{verb} #0 numéro de requête invalide"))?;
        let fail = |reason: &str| format!("{verb} #{tag} {reason}");
        if line.len() > 128 {
            return Err(fail("lecture de presets trop longue"));
        }
        let mut fields = line.split(' ');
        if fields.next() != Some(verb) || fields.next() != Some(tag) {
            return Err(fail("espacement incorrect"));
        }
        let family = fields
            .next()
            .filter(|v| matches!(*v, "DIM" | "COLOR"))
            .ok_or_else(|| fail("DIM ou COLOR attendu"))?;
        let first = slot(fields.next().unwrap_or("")).map_err(|e| fail(&e))?;
        let generation = if verb == "PRESETPLAN" {
            Some(
                Generation::parse(first, family, &fields.collect::<Vec<_>>())
                    .map_err(|e| fail(&e))?,
            )
        } else if fields.next().is_none() {
            None
        } else {
            return Err(fail("fin de requête attendue"));
        };
        let count = generation.map_or(PAGE.min(u16::MAX - first + 1), Generation::count);
        let mut out = format!("{verb} #{tag} {family} {first} count={count} data=");
        let empty = if family == "COLOR" {
            "--------"
        } else {
            "----"
        };
        out.reserve(usize::from(count) * (empty.len() + 1) + 48);
        let mut conflicts = String::with_capacity(if generation.is_some() {
            usize::from(count)
        } else {
            0
        });
        for index in 0..count {
            let current = self.universal_cell(family, first + index);
            if let Some(g) = generation {
                g.cell(index).append(&mut out);
                conflicts.push(if current.is_some() { '1' } else { '0' });
            } else if let Some(cell) = current {
                cell.append(&mut out);
            } else {
                out.push_str(empty);
            }
        }
        if generation.is_some() {
            write!(out, " conflicts={conflicts}").unwrap();
        }
        write!(out, " revision={revision}").unwrap();
        // At most 720 * (8 + 1) bytes plus the bounded header and revision.
        Ok(out)
    }

    fn generate(&mut self, first: u16, g: Generation) -> Result<()> {
        for index in 0..g.count() {
            let id = first + index;
            if self.universal_cell(g.family(), id).is_some() {
                return Err(format!("preset {} {id} déjà occupé", g.family()));
            }
        }
        for index in 0..g.count() {
            let id = first + index;
            match g.cell(index) {
                Cell::Dim(level) => {
                    self.presets.insert(id, ("DIM", level));
                }
                Cell::Color(rgb) => {
                    self.colors.insert(id, rgb);
                }
                Cell::Occupied => unreachable!(),
            }
        }
        Ok(())
    }

    pub(super) fn can_mix(profile: &crate::profiles::Profile) -> bool {
        Self::pool_fits(profile, &RGB) || Self::pool_fits(profile, &CMY)
    }

    /// Resolve every channel before writing. Prefer a common RGB or CMY
    /// system on hybrids. A custom fixture must supply a complete triplet.
    fn mix_targets(&self) -> Result<Vec<MixTarget>> {
        if self.selection.is_empty() {
            return Err("sélection vide".into());
        }
        let mut targets = Vec::with_capacity(self.selection.len());
        let mut all_rgb = true;
        let mut all_cmy = true;
        for &id in &self.selection {
            let profile = &self.patch[&id].profile;
            let missing = RGB.iter().find(|attr| profile.width(attr).is_none());
            let subtractive = CMY.iter().all(|attr| profile.width(attr).is_some());
            if let Some(attr) = missing {
                if !subtractive {
                    return Err(format!(
                        "projecteur {id}, attribut {attr} absent et CMY incomplet"
                    ));
                }
                all_rgb = false;
            }
            all_cmy &= subtractive;
            targets.push(MixTarget {
                id,
                additive: missing.is_none(),
            });
        }
        if !all_rgb && all_cmy {
            for target in &mut targets {
                target.additive = false;
            }
        }
        Ok(targets)
    }

    fn write_color(&mut self, targets: &[MixTarget], rgb: Color, now: u64) {
        for target in targets {
            for (key, value) in target.keys(rgb) {
                self.write_absolute(key, value, now);
            }
        }
    }

    /// Shared by a Book gesture, At Gel and a stored colour recall.
    pub(super) fn set_mixed_color(&mut self, rgb: Color, now: u64) -> Result<()> {
        let targets = self.mix_targets()?;
        self.write_color(&targets, rgb, now);
        Ok(())
    }

    pub fn large_color_recall(&self, edit: UniversalEdit) -> bool {
        matches!(edit.action, Action::Apply) && self.selection.len() > 512
    }

    pub fn needs_color_fades(&self) -> bool {
        !self.blind && self.time_masters.program_ms().is_some()
    }

    pub fn prepare_color(self, edit: UniversalEdit) -> Result<ColorLayer> {
        let timed = self.needs_color_fades();
        self.prepare_color_for(edit, timed)
    }

    pub fn prepare_color_for(mut self, edit: UniversalEdit, timed: bool) -> Result<ColorLayer> {
        if !self.large_color_recall(edit) {
            return Err("grand rappel de couleur attendu".into());
        }
        let color = *self.colors.get(&edit.first).ok_or("couleur absente")?;
        let targets = self.mix_targets()?;
        self.write_color(&targets, color, 0);
        Ok(ColorLayer {
            first: edit.first,
            color,
            blind: self.blind,
            muted: self.program_muted,
            targets,
            fades: timed.then(|| program_fades::Lane::prepare(&self.programmer)),
            programmer: self.programmer,
        })
    }

    pub fn install_universal(
        &mut self,
        edit: UniversalEdit,
        ready: Option<&mut ColorLayer>,
    ) -> Result<()> {
        self.install_universal_at(edit, ready, 0)
    }

    pub fn install_universal_at(
        &mut self,
        edit: UniversalEdit,
        ready: Option<&mut ColorLayer>,
        now: u64,
    ) -> Result<()> {
        let id = edit.first;
        let current = self.colors.get(&id).copied();
        if let Some(stage) = ready {
            if !self.large_color_recall(edit)
                || stage.first != id
                || current != Some(stage.color)
                || self.blind != stage.blind
                || self.program_muted != stage.muted
                || stage
                    .targets
                    .iter()
                    .map(|t| t.id)
                    .ne(self.selection.iter().copied())
            {
                return Err("sélection ou couleur modifiée, reprendre le rappel".into());
            }
            if self.needs_color_fades() {
                let fades = stage
                    .fades
                    .as_mut()
                    .ok_or("Prog Time activé, reprendre le rappel")?;
                let color = stage.color;
                let keys = stage.targets.iter().flat_map(|t| t.keys(color));
                self.install_color_fades(fades, keys, now)?;
            } else if !self.blind && !self.program_moves.absolute_empty() {
                for t in &stage.targets {
                    for (key, _) in t.keys(stage.color) {
                        self.program_moves.clear_key(key, false);
                    }
                }
            }
            std::mem::swap(&mut self.programmer, &mut stage.programmer);
            return Ok(());
        }
        match edit.action {
            Action::Generate(g) => return self.generate(id, g),
            Action::Apply => {
                return self.set_mixed_color(current.ok_or("couleur absente")?, now)
            }
            Action::Store(rgb) => {
                if current.is_some() {
                    return Err(format!("couleur {id} déjà occupée"));
                }
                self.colors.insert(id, rgb);
            }
            Action::Replace(_) | Action::Remove if self.blind => {
                return Err("modification d’une couleur globale réservée au direct".into());
            }
            Action::Replace(rgb) => {
                let old = current.ok_or("couleur absente, utiliser STORE")?;
                if rgb == old {
                    return Err("couleur inchangée".into());
                }
                self.colors.insert(id, rgb);
            }
            Action::Remove => {
                self.colors.remove(&id).ok_or("couleur absente")?;
                self.pool_names.remove(&(preset_pools::Bank::Color, id));
            }
        }
        Ok(())
    }
}
