//! Passive MVR placement data. The renderer neither traverses the hierarchy
//! nor interprets a name as a command, resource URL or local file.
use super::*;
use std::fmt::Write;
use std::ops::Bound::{Excluded, Unbounded};

const IDENTITY: [f64; 12] = [1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0.];
const LIMITS: [(f64, f64); 5] = [(-8., 8.), (-5., 5.), (0.5, 7.), (-360., 360.), (0., 45.)];
type Pose = [f64; 5];

// None of these physical layouts creates a logical dimmer relationship.
#[derive(Clone, Copy, PartialEq)]
enum Layout {
    Matrix, // M2: one origin for the entire device
    Direct, // M3: one independent origin per row
    // M4 has only pixels. M5 has a direct head at index 1 on break 1.
    Pixel {
        number: u16,
        total: u16,
        headed: bool,
    },
}
struct Cell {
    layout: Layout,
    anchor: u16,
    index: u16,
    count: u16,
    offset: usize,
    name: Box<str>,
}

impl Cell {
    fn is_head(&self) -> bool {
        self.index == 1 && matches!(self.layout, Layout::Pixel { headed: true, .. })
    }
}

fn positive(s: &str) -> Result<u16> {
    if s.starts_with('0') || !s.bytes().all(|b| b.is_ascii_digit()) {
        return Err("entier de break invalide".into());
    }
    id(s)
}

fn cell_header(raw: &str) -> Result<Option<Cell>> {
    if raw == "M1" {
        return Ok(None);
    }
    let fields: Vec<_> = raw.split(',').collect();
    if let [version @ ("M4" | "M5"), anchor, index, count, number, total, offset, label, local] =
        fields.as_slice()
    {
        let (anchor, index, count) = (positive(anchor)?, positive(index)?, positive(count)?);
        let (number, total) = (positive(number)?, positive(total)?);
        let offset = usize::from(positive(offset)?);
        let headed = *version == "M5";
        if headed && ((index <= 2 && number != 1) || (index == 1 && offset != 1)) {
            return Err("M5 exige une tête à l’offset 1 et un pixel sur le premier break".into());
        }
        if !(2..=32).contains(&total) || number > total || count <= total || count > 512 {
            return Err(format!(
                "{version} exige 2 à 32 breaks et davantage de blocs que de breaks (512 maximum)"
            ));
        }
        if index > count || anchor.checked_add(count - 1).is_none() || offset > 512 || *label == "-"
        {
            return Err(format!(
                "ancre, rang, offset ou nom de bloc {version} invalide"
            ));
        }
        validate_text(label, true)?;
        let geometry = matrix(local)?;
        if headed && index == 1 {
            // M5 exports its references in the head's coordinate system.
            let [a, b, c, d, e, f, g, h, i, ..] = geometry;
            let det = a * (e * i - f * h) + b * (f * g - d * i) + c * (d * h - e * g);
            if det == 0. || !det.is_finite() {
                return Err("repère de tête non inversible".into());
            }
        }
        return Ok(Some(Cell {
            layout: Layout::Pixel {
                number,
                total,
                headed,
            },
            anchor,
            index,
            count,
            offset,
            name: label.to_ascii_uppercase().into(),
        }));
    }
    if let ["M3", anchor, index, count, label, local] = fields.as_slice() {
        let (anchor, index, count) = (positive(anchor)?, positive(index)?, positive(count)?);
        if !(2..=32).contains(&count)
            || index > count
            || anchor.checked_add(count - 1).is_none()
            || *label == "-"
        {
            return Err("ancre, rang, taille ou nom de break invalide".into());
        }
        validate_text(label, true)?;
        matrix(local)?;
        return Ok(Some(Cell {
            layout: Layout::Direct,
            anchor,
            index,
            count,
            offset: 1,
            name: label.to_ascii_uppercase().into(),
        }));
    }
    let ["M2", anchor, index, count, offset, label, local] = fields.as_slice() else {
        return Err("version ou en-tête de cellule incorrect".into());
    };
    let index = number(index)?;
    let count = id(count)?;
    let offset = usize::from(id(offset)?);
    if index > count || count > 512 || offset > 512 {
        return Err("rang, taille ou offset de cellule invalide".into());
    }
    text(label)?;
    let relative = matrix(local)?;
    if (index == 0 && (*label != "-" || relative != IDENTITY)) || (index > 0 && *label == "-") {
        return Err("bloc commun ou nom de cellule incohérent".into());
    }
    Ok(Some(Cell {
        layout: Layout::Matrix,
        anchor: id(anchor)?,
        index,
        count,
        offset,
        name: label.to_ascii_uppercase().into(),
    }))
}

pub(super) struct Metadata {
    cell: Option<Cell>,
    body: Box<str>,
    uid: Option<u128>,
    parents: Vec<(u128, usize)>,
    mounted: Pose,
    limited: bool,
}
#[derive(Default)]
pub(super) struct Scenery {
    pub(super) items: Map<u16, Metadata>,
    overrides: Map<u16, Pose>,
}

fn guid(field: &str) -> Result<Option<u128>> {
    if field == "-" {
        return Ok(None);
    }
    if field.len() != 32 || !field.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("UUID de scène invalide".into());
    }
    u128::from_str_radix(field, 16)
        .ok()
        .filter(|&n| n != 0)
        .map(Some)
        .ok_or_else(|| "UUID de scène nul".into())
}
fn text(field: &str) -> Result<()> {
    validate_text(field, false)
}
fn validate_text(field: &str, gdtf_name: bool) -> Result<()> {
    if field == "-" {
        return Ok(());
    }
    if field.len() > 2048 || field.len() % 2 != 0 || !field.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("nom de scène non valide".into());
    }
    let bytes = (0..field.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&field[i..i + 2], 16).unwrap())
        .collect::<Vec<_>>();
    let decoded = std::str::from_utf8(&bytes).map_err(|_| "nom de scène UTF-8 attendu")?;
    if decoded.trim().is_empty()
        || decoded.chars().any(char::is_control)
        || decoded.chars().count() > 256
    {
        return Err("nom de scène hors limites".into());
    }
    // The bridge writes these names back into the generic GDTF. Keep the
    // ASCII subset in sync with gdtf_cells.gdtf_name (GDTF Annex C).
    if gdtf_name
        && decoded.chars().any(|c| {
            c.is_ascii() && !c.is_ascii_alphanumeric() && !" \"#%'()*+-/:;<=>@_`".contains(c)
        })
    {
        return Err("nom de break ou de mode GDTF incompatible".into());
    }
    Ok(())
}
fn matrix(field: &str) -> Result<[f64; 12]> {
    if field == "-" {
        return Ok(IDENTITY);
    }
    if field.len() != 192 || !field.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("matrice de scène invalide".into());
    }
    let values = std::array::from_fn(|i| {
        f64::from_bits(u64::from_str_radix(&field[i * 16..(i + 1) * 16], 16).unwrap())
    });
    if values.iter().any(|v| !v.is_finite()) {
        return Err("matrice non finie".into());
    }
    Ok(values)
}
impl Metadata {
    pub(super) fn parse(body: &str) -> Result<Self> {
        if body.len() > 32768 {
            return Err("description de placement trop longue".into());
        }
        let fields: Vec<_> = body.split('~').collect();
        let [version, uuid, name, mode, source, orig, numeric, unit, world, local, parents @ ..] =
            fields.as_slice()
        else {
            return Err("version ou description de scène incorrecte".into());
        };
        if parents.len() > 29 {
            return Err("trop de parents de scène".into());
        }
        let cell = cell_header(version)?;
        let first_break = cell
            .as_ref()
            .is_some_and(|c| c.layout != Layout::Matrix && c.index == 1);
        if first_break && *mode == "-" {
            return Err("mode des breaks absent sur l’ancre".into());
        }
        validate_text(mode, first_break)?;
        let uid = guid(uuid)?;
        for f in [name, source, orig, numeric, unit] {
            text(f)?;
        }
        matrix(local)?;
        let w = matrix(world)?;
        let mut path = Vec::new();
        let mut end = 0;
        for (j, raw) in parents.iter().enumerate() {
            let parts: Vec<_> = raw.split(',').collect();
            let [kind, uuid, label, mat] = parts.as_slice() else {
                return Err("parent de scène incomplet".into());
            };
            if (j == 0 && *kind != "LAYER")
                || (j > 0
                    && !matches!(
                        *kind,
                        "GROUPOBJECT"
                            | "SCENEOBJECT"
                            | "TRUSS"
                            | "SUPPORT"
                            | "VIDEOSCREEN"
                            | "PROJECTOR"
                    ))
            {
                return Err("hiérarchie de placement invalide".into());
            }
            text(label)?;
            matrix(mat)?;
            end += raw.len() + 1;
            if let Some(uid) = guid(uuid)? {
                path.push((uid, end));
            }
        }
        // For the illustrative stage only, treat local -Z as the beam axis.
        let yaw = if w[6] == 0. && w[7] == 0. {
            0.
        } else {
            (-w[6]).atan2(w[7]).to_degrees()
        };
        // Preserve the drawing fallback but never certify it as a measured
        // orientation. The original matrix stays untouched in the journal.
        let inclination = w[6].hypot(w[7]).atan2(w[8]).to_degrees();
        let limited = inclination > 45. + 1e-10 || w[6..9].iter().all(|v| *v == 0.);
        let tilt = inclination.clamp(0., 45.);
        let mounted = [w[9], w[10], w[11], yaw, tilt];
        // Store offsets into the parent prefix, not a copy of every ancestor.
        for (_, n) in &mut path {
            *n += body.len() - end;
        }
        Ok(Self {
            cell,
            body: body.into(),
            uid,
            parents: path,
            mounted,
            limited,
        })
    }
    fn child_only(&self, cell: &Cell) -> bool {
        let fields: Vec<_> = self.body.split('~').collect();
        matches!(fields.as_slice(), [_, "-", label, "-", "-", "-", "-", "-", _, "-"]
             if *label == "-" || label.eq_ignore_ascii_case(&cell.name))
    }
    fn parents(&self) -> impl Iterator<Item = (u128, &str)> {
        let start = self
            .body
            .match_indices('~')
            .nth(9)
            .map_or(self.body.len(), |(i, _)| i);
        self.parents
            .iter()
            .map(move |&(u, n)| (u, &self.body[start..n]))
    }
}

fn in_room(pose: &Pose) -> bool {
    pose.iter()
        .zip(LIMITS)
        .all(|(v, (lo, hi))| (lo..=hi).contains(v))
}

// The break origin is derived from the actual patch. Recording a second
// absolute address in the journal would make it stale after MOVESET.
struct Departure {
    universe: u16,
    base: usize,
    end: usize,
}

#[derive(Default)]
struct PixelPlan(Vec<Departure>);

impl PixelPlan {
    fn add(&mut self, number: u16, cell: &Cell, f: &Fixture) -> Result<()> {
        if !cell.is_head() && f.profile.width("DIM").is_none() {
            return Err("pixel sans gradateur ni couleur additive".into());
        }
        let base = f
            .start
            .checked_sub(cell.offset - 1)
            .ok_or_else(|| format!("origine du break {number} hors univers"))?;
        let end = f.start + f.profile.span();
        // Rows arrive in global ID order, which fixes the local rank even
        // when the DMX offsets descend or the transfer pages were reordered.
        let n = usize::from(number);
        if n == self.0.len() + 1 {
            self.0.push(Departure {
                universe: f.universe,
                base,
                end,
            });
        } else if n == self.0.len() {
            let current = &mut self.0[n - 1];
            if current.universe != f.universe || current.base != base {
                return Err(format!(
                    "univers ou origine incohérents pour le break {number}"
                ));
            }
            current.end = current.end.max(end);
        } else {
            return Err("breaks de pixels manquants ou désordonnés".into());
        }
        Ok(())
    }

    fn finish(mut self, total: u16) -> Result<()> {
        if self.0.len() != usize::from(total) {
            return Err("break de pixels absent".into());
        }
        // Within one device, break envelopes must not interleave. As for
        // M2, the cross-device patch index reserves only actual profiles.
        self.0.sort_unstable_by_key(|b| (b.universe, b.base));
        if self
            .0
            .windows(2)
            .any(|w| w[0].universe == w[1].universe && w[0].end > w[1].base)
        {
            return Err("chevauchement des breaks du même appareil".into());
        }
        Ok(())
    }
}

impl Scenery {
    // A dotted selection addresses the verified physical cell order. The
    // anchor may itself be the first pixel. A common M2 block (index 0) or
    // M5 head (index 1) has no dotted alias. Never infer ranks from the
    // patch addresses, manual CELL dimmer links or unrelated M3 breaks.
    pub(super) fn subfixture(&self, anchor: u16, rank: u16) -> Result<u16> {
        let cell = |id| self.items.get(&id).and_then(|meta| meta.cell.as_ref());
        let head = cell(anchor)
            .filter(|c| c.anchor == anchor)
            .ok_or_else(|| format!("projecteur {anchor} sans matrice de cellules"))?;
        if head.layout == Layout::Direct {
            return Err(format!(
                "départs M3 indépendants sur le projecteur {anchor}"
            ));
        }
        let missing = || format!("cellule {anchor}.{rank} absente");
        // check_cells proves consecutive IDs and indices, even across breaks.
        let index = rank
            .checked_add(u16::from(head.is_head()))
            .filter(|&i| rank != 0 && i <= head.count)
            .ok_or_else(missing)?;
        let id = index
            .checked_sub(head.index)
            .and_then(|offset| anchor.checked_add(offset))
            .ok_or_else(missing)?;
        if !cell(id).is_some_and(|c| c.anchor == anchor && c.index == index) {
            return Err(missing());
        }
        Ok(id)
    }

    // Validate the finished batch (including readdressing) so that no
    // operation can orphan a child or silently change a cell's DMX offset.
    pub(super) fn check_cells(
        &self,
        new: &Map<u16, Metadata>,
        added: &Map<u16, Fixture>,
    ) -> Result<()> {
        let mut groups = Map::<u16, Vec<_>>::new();
        for (&i, fixture) in added {
            if let Some(info) = new.get(&i).or_else(|| self.items.get(&i)) {
                if let Some(cell) = &info.cell {
                    groups
                        .entry(cell.anchor)
                        .or_default()
                        .push((i, cell, info, fixture));
                }
            }
        }
        for (anchor, rows) in groups {
            let (first, head, _, origin) = rows[0];
            let incomplete = || {
                if head.layout != Layout::Matrix {
                    format!("déplacer ou ajouter tous les breaks de l’appareil {anchor}")
                } else {
                    format!("déplacer ou ajouter la matrice {anchor} complète")
                }
            };
            if first != anchor
                || head.index > 1
                || rows.len() != usize::from(head.count + 1 - head.index)
            {
                return Err(incomplete());
            }
            if head.layout != Layout::Matrix
                && rows
                    .iter()
                    .map(|(_, _, _, f)| f.profile.channels().len())
                    .sum::<usize>()
                    > 512
            {
                return Err("plus de 512 canaux DMX dans l’ensemble des breaks".into());
            }
            let base = origin
                .start
                .checked_sub(head.offset - 1)
                .ok_or("origine de matrice hors univers")?;
            let mut names = BTreeSet::new();
            let mut plan = PixelPlan::default();
            for (n, (i, c, info, f)) in rows.iter().copied().enumerate() {
                if usize::from(i) != usize::from(anchor) + n
                    || c.count != head.count
                    || usize::from(c.index) != usize::from(head.index) + n
                {
                    return Err(incomplete());
                }
                match (head.layout, c.layout) {
                    (Layout::Matrix, Layout::Matrix) => {
                        if f.universe != origin.universe || f.start != base + c.offset - 1 {
                            return Err(format!("adresse incohérente dans la matrice {anchor}"));
                        }
                    }
                    (Layout::Direct, Layout::Direct) => (),
                    (
                        Layout::Pixel { total, headed, .. },
                        Layout::Pixel {
                            number,
                            total: size,
                            headed: other,
                        },
                    ) if total == size && headed == other => {
                        plan.add(number, c, f)?;
                    }
                    _ => {
                        return Err(format!(
                            "versions ou nombres de breaks incompatibles pour {anchor}"
                        ))
                    }
                }
                if n > 0 && !info.child_only(c) {
                    return Err("identité MVR réservée à l’ancre".into());
                }
                if (c.index == 0 || c.is_head())
                    && !f
                        .profile
                        .channels()
                        .iter()
                        .any(|ch| ch.coarse == 0 || ch.fine == Some(0))
                {
                    return Err("le profil commun doit commencer au premier octet".into());
                }
                if !names.insert(&c.name) {
                    return Err("nom de cellule répété".into());
                }
            }
            if let Layout::Pixel { total, .. } = head.layout {
                plan.finish(total)?;
            }
        }
        Ok(())
    }

    pub(super) fn check(&self, new: &Map<u16, Metadata>) -> Result<()> {
        if new.is_empty() {
            return Ok(());
        }
        let mut seen = Map::new();
        for entry in self.items.values().chain(new.values()) {
            if let Some(uid) = entry.uid {
                if seen.insert(uid, "").is_some() {
                    return Err("UUID de projecteur réutilisé".into());
                }
            }
            for (uid, path) in entry.parents() {
                if seen
                    .insert(uid, path)
                    .is_some_and(|previous| previous != path)
                {
                    return Err("UUID de parent de scène ambigu".into());
                }
            }
        }
        Ok(())
    }
}
impl Engine {
    pub(super) fn scenery_command(&mut self, words: &[&str]) -> Result<String> {
        match words {
            ["POSITION", i, values @ ..] => {
                let i = id(i)?;
                if !self.patch.contains_key(&i) {
                    return Err("projecteur absent".into());
                }
                if values == ["RESET"] {
                    self.scenery.overrides.remove(&i);
                } else {
                    if values.len() != 5 {
                        return Err("position attendue X Y Z azimut inclinaison".into());
                    }
                    let mut pose = [0.; 5];
                    for (v, text) in pose.iter_mut().zip(values) {
                        *v = text.parse::<f64>().map_err(|_| "position invalide")?;
                    }
                    if !in_room(&pose) {
                        return Err("position hors plateau ou non finie".into());
                    }
                    self.scenery.overrides.insert(i, pose);
                }
                Ok(words.join(" "))
            }
            ["POSES", u] => {
                let u = id(u)?;
                let mut out = format!("POSES {u}");
                let mut roles = String::new();
                let mut count = 0;
                for (_, i) in self.addresses.range((u, 0)..=(u, 511)) {
                    let (source, pose) = if let Some(p) = self.scenery.overrides.get(i) {
                        ("USER", p)
                    } else if let Some(item) = self.scenery.items.get(i) {
                        (if item.limited { "MVRLIMIT" } else { "MVR" }, &item.mounted)
                    } else {
                        continue;
                    };
                    // Mark every M5 pose as well as its role. A partial read
                    // must not turn a control block into a legacy emitter.
                    let mut tag = "";
                    if let Some(Cell {
                        anchor,
                        count: size,
                        layout:
                            Layout::Pixel {
                                number,
                                total,
                                headed: true,
                            },
                        ..
                    }) = self
                        .scenery
                        .items
                        .get(i)
                        .and_then(|item| item.cell.as_ref())
                    {
                        let head = self.patch.get(anchor).ok_or("ancre M5 absente")?;
                        tag = "5";
                        count += 1;
                        write!(
                            roles,
                            " {i}:{anchor}:{size}:{number}:{total}:{}",
                            head.universe
                        )
                        .unwrap();
                    }
                    if in_room(pose) {
                        let [x, y, z, az, tilt] = pose;
                        write!(out, " {i}@{source}{tag}@{x}@{y}@{z}@{az}@{tilt}").unwrap();
                    } else {
                        write!(out, " {i}@OUTSIDE{tag}").unwrap();
                    }
                }
                if count > 0 {
                    write!(out, " M5 {count}{roles}").unwrap();
                }
                Ok(out)
            }
            ["SCENEGET", tag, after] => {
                let tag = tag
                    .parse::<u64>()
                    .map_err(|_| "numéro de requête invalide")?;
                let after = number(after)?;
                let mut text = String::new();
                let mut last = 0;
                let mut more = false;
                let mut has_library = false;
                const LIMIT: usize = 48_000;
                const ENVELOPE: usize =
                    "OK SCENEGET #18446744073709551615 next=65535 revision=18446744073709551615\r\n".len();
                for (n, (i, f)) in self.patch.range((Excluded(after), Unbounded)).enumerate() {
                    let library = f.library_body();
                    let meta = library.unwrap_or_else(|| {
                        self.scenery.items.get(i).map_or("-", |m| m.body.as_ref())
                    });
                    let start = text.len();
                    if n == 64 || start + meta.len() + f.profile.token().len() > LIMIT {
                        more = true;
                        break;
                    }
                    write!(
                        text,
                        " {i}:{}:{}:{}!{meta}!",
                        f.universe,
                        f.start + 1,
                        f.profile.token()
                    )
                    .unwrap();
                    if let Some([x, y, z, a, t]) = self.scenery.overrides.get(i) {
                        write!(text, "{x},{y},{z},{a},{t}").unwrap();
                    } else {
                        text.push('-');
                    }
                    // Preserve the legacy cursor on pages without L1. A manual
                    // override can be longer than its short input (e.g. 1E-300).
                    // Keep the whole wire record or defer it to the next page.
                    has_library |= library.is_some();
                    if has_library && text.len() + ENVELOPE > LIMIT {
                        text.truncate(start);
                        more = true;
                        break;
                    }
                    last = *i;
                }
                Ok(format!(
                    "SCENEGET #{tag} next={}{text}",
                    if more { last } else { 0 }
                ))
            }
            _ => Err("commande de placement incorrecte".into()),
        }
    }
}

#[derive(PartialEq)]
pub(super) enum Block {
    Fixture,
    Common,
    Cell,
    Break,
    Head,
    Pixel { headed: bool },
}

impl Scenery {
    // Children carry no mode of their own. Compare the anchor's metadata.
    pub(super) fn calibration_mode(&self, id: u16) -> Option<(Block, &str, &str)> {
        let item = self.items.get(&id)?;
        let (anchor, block) = match &item.cell {
            None => (id, Block::Fixture),
            Some(c) if c.is_head() => (c.anchor, Block::Head),
            Some(Cell {
                anchor,
                layout: Layout::Pixel { headed, .. },
                ..
            }) => (*anchor, Block::Pixel { headed: *headed }),
            Some(c) if c.layout == Layout::Direct => (c.anchor, Block::Break),
            Some(c) if c.index == 0 => (c.anchor, Block::Common),
            Some(c) => (c.anchor, Block::Cell),
        };
        let mut fields = self.items.get(&anchor)?.body.split('~').skip(3);
        Some((block, fields.next()?, fields.next()?))
    }
}
