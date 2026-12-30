//! Spatial selection is an editor property. Only resolved values reach playback.
use super::*;
use std::fmt::Write;

mod tools;

#[derive(Clone, Default)]
pub(super) struct Grid {
    // Interpolation uses 16-bit local positions. Exposed positions are
    // origin + point. Positive grids therefore retain the historical layout.
    origin: [i32; 3],
    points: Map<u16, [u16; 3]>,
    spread: Spread,
}
#[derive(Clone, Copy)]
struct Spread {
    axis: Option<usize>,
    block: u16,
    wings: u16,
    // Zero means the full width, which can be 65,536 positions.
    cycle: u16,
    offset: i32,
    reverse: bool,
}
impl Default for Spread {
    fn default() -> Self {
        Self {
            axis: None,
            block: 1,
            wings: 1,
            cycle: 0,
            offset: 0,
            reverse: false,
        }
    }
}
const AXES: [&str; 3] = ["X", "Y", "Z"];
const SIGNED_READ: &str = "coordonnées négatives, relire avec SIGNED";

fn coordinate(text: &str) -> Result<i32> {
    let n = offset(text)?;
    if n.to_string() != text {
        return Err("coordonnée non canonique".into());
    }
    Ok(n)
}
fn axis(name: &str) -> Result<usize> {
    AXES.iter()
        .position(|&a| a == name)
        .ok_or_else(|| "axe X, Y ou Z attendu".into())
}
impl Spread {
    fn parse(name: &str, mut options: &[&str]) -> Result<Self> {
        let mut s = Self::default();
        if name != "ORDER" {
            s.axis = Some(axis(name)?);
        }
        let mut seen = BTreeSet::new();
        while let Some(&key) = options.first() {
            if !seen.insert(key) {
                return Err("option de répartition répétée".into());
            }
            match options {
                ["BLOCK", n, rest @ ..] => {
                    s.block = id(n)?;
                    options = rest;
                }
                ["GROUPS", n, rest @ ..] => {
                    s.cycle = id(n)?;
                    options = rest;
                }
                ["OFFSET", n, rest @ ..] => {
                    s.offset = offset(n)?;
                    options = rest;
                }
                ["WINGS", n, rest @ ..] => {
                    s.wings = id(n)?;
                    if s.wings > 32 {
                        return Err("32 ailes au maximum".into());
                    }
                    options = rest;
                }
                ["REVERSE", rest @ ..] => {
                    s.reverse = true;
                    options = rest;
                }
                _ => {
                    return Err(
                        "répartition avec BLOCK, GROUPS, OFFSET, WINGS ou REVERSE attendue".into(),
                    )
                }
            }
        }
        Ok(s)
    }

    fn extent(self, full: u16) -> u16 {
        self.cycle.checked_sub(1).unwrap_or(full)
    }

    fn validate(self, full: u16) -> Result<()> {
        let extent = self.extent(full);
        if extent > full {
            return Err("plus de groupes que de blocs disponibles".into());
        }
        if self.wings > 1 && self.wings > extent {
            return Err("trop d’ailes pour cette étendue".into());
        }
        Ok(())
    }
}

struct Distribution {
    spread: Spread,
    lo: u16,
    extent: u16,
    height: u16,
}

impl Distribution {
    fn span(&self) -> u64 {
        u64::from(self.height).max(1)
    }

    fn rank(&self, j: usize, point: impl FnOnce() -> [u16; 3]) -> u64 {
        let s = self.spread;
        let x = s.axis.map_or(j as u16, |a| point()[a]);
        let block = (x - self.lo) / s.block;
        // Both the full width and a shifted block can exceed u16.
        let block = (i32::from(block) + s.offset).rem_euclid(i32::from(self.extent) + 1) as u16;
        let mut rank = if s.wings == 1 || self.extent == 0 {
            block
        } else {
            let period = u32::from(self.extent) * 2;
            let pos = (u32::from(block) * u32::from(s.wings)) % period;
            (pos.min(period - pos) / u32::from(s.wings)) as u16
        };
        if s.reverse {
            rank = self.height - rank;
        }
        u64::from(rank)
    }
}

impl Grid {
    // Removing one selected fixture is not a temporary focus. Preserve
    // the spread of the remaining selection or reject before publication.
    pub(super) fn selection_subset(&self, ids: &[u16]) -> Result<Self> {
        if ids.is_empty() {
            return Ok(Self::default());
        }
        let mut grid = self.subset(ids);
        self.spread.validate(grid.extent(ids, self.spread).1)?;
        grid.spread = self.spread;
        Ok(grid)
    }

    pub(super) fn subset(&self, ids: &[u16]) -> Self {
        // A small selection may not support the parent spread. Keep its
        // explicit coordinates and start with a local order distribution.
        let mut result = Self::default();
        if !self.points.is_empty() {
            // The focused rank may no longer include the negative minimum.
            // Rebase it independently, without moving any physical coordinate.
            let mut shift = self.origin.map(|o| (-o) as u16);
            if self.origin != [0; 3] {
                for id in ids {
                    let point = self.points[id];
                    shift = std::array::from_fn(|a| shift[a].min(point[a]));
                }
            }
            result.origin = self.position(shift);
            result.points.extend(ids.iter().map(|&id| {
                let p = self.points[&id];
                (id, std::array::from_fn(|a| p[a] - shift[a]))
            }));
        }
        result
    }

    fn position(&self, local: [u16; 3]) -> [i32; 3] {
        std::array::from_fn(|a| self.origin[a] + i32::from(local[a]))
    }

    // Compute one canonical origin per axis. Keep 0 whenever possible.
    // Every local difference is checked before publishing the candidate grid.
    fn pack(&mut self, points: Vec<(u16, [i32; 3])>) -> Result<()> {
        let mut origin = [0i32; 3];
        for (id, p) in &points {
            for a in 0..3 {
                if !(-65535..=65535).contains(&p[a]) {
                    return Err(format!("projecteur {id} hors de la grille"));
                }
                origin[a] = origin[a].min(p[a]);
            }
        }
        let mut taken = BTreeSet::new();
        let mut local = Map::new();
        for (id, p) in points {
            let mut point = [0u16; 3];
            for a in 0..3 {
                point[a] = u16::try_from(p[a] - origin[a]).map_err(|_| {
                    format!("amplitude de grille supérieure à 65535 sur {}", AXES[a])
                })?;
            }
            if !taken.insert(point) {
                return Err(format!("collision de grille au projecteur {id}"));
            }
            if local.insert(id, point).is_some() {
                return Err(format!("projecteur répété à {id}"));
            }
        }
        self.origin = origin;
        self.points = local;
        Ok(())
    }

    fn translate_signed(&mut self, targets: &[u16], delta: [i32; 3]) -> Result<()> {
        if targets.len() == self.points.len() {
            // The common whole-grid translation cannot collide or change its
            // span. Keep it linear, without building another map of all IDs.
            let mut origin = [0i32; 3];
            for (&id, &local) in &self.points {
                let p = self.position(local);
                for a in 0..3 {
                    let v = p[a] + delta[a];
                    if !(-65535..=65535).contains(&v) {
                        return Err(format!("projecteur {id} hors de la grille"));
                    }
                    origin[a] = origin[a].min(v);
                }
            }
            for p in self.points.values_mut() {
                for a in 0..3 {
                    p[a] = u16::try_from(self.origin[a] + i32::from(p[a]) + delta[a] - origin[a])
                        .map_err(|_| "amplitude de grille invalide")?;
                }
            }
            self.origin = origin;
            return Ok(());
        }
        let members: BTreeSet<_> = targets.iter().copied().collect();
        let moved = self
            .points
            .iter()
            .map(|(&id, &point)| {
                let mut p = self.position(point);
                if members.contains(&id) {
                    p = std::array::from_fn(|a| p[a] + delta[a]);
                }
                (id, p)
            })
            .collect();
        self.pack(moved)
    }

    fn point(&self, index: usize, i: u16) -> [u16; 3] {
        self.points.get(&i).copied().unwrap_or([index as u16, 0, 0])
    }
    fn bounds(&self, ids: &[u16], axis: usize) -> (u16, u16) {
        let include =
            |(lo, hi): (u16, u16), point: &[u16; 3]| (lo.min(point[axis]), hi.max(point[axis]));
        // IDs are the selection or a validated, duplicate-free subset.
        // Full views can scan stored points once, independent of order.
        let initial = (u16::MAX, 0);
        if self.points.is_empty() {
            (
                0,
                if axis == 0 {
                    ids.len().saturating_sub(1) as u16
                } else {
                    0
                },
            )
        } else if ids.len() == self.points.len() {
            self.points.values().fold(initial, include)
        } else {
            ids.iter().map(|id| &self.points[id]).fold(initial, include)
        }
    }
    fn extent(&self, ids: &[u16], spread: Spread) -> (u16, u16) {
        let (lo, hi) = spread
            .axis
            .map_or((0, ids.len().saturating_sub(1) as u16), |a| {
                self.bounds(ids, a)
            });
        (lo, (hi - lo) / spread.block)
    }
    fn distribution(&self, ids: &[u16]) -> Distribution {
        let spread = self.spread;
        let (lo, full) = self.extent(ids, spread);
        let extent = spread.extent(full);
        Distribution {
            spread,
            lo,
            extent,
            height: extent / spread.wings,
        }
    }

    /// Read-only inspections can stop at the first mismatch without
    /// materializing a second copy of the selection.
    pub(super) fn iter_ranks<'a>(
        &'a self,
        ids: &'a [u16],
    ) -> (impl Iterator<Item = (u16, u64)> + 'a, u64) {
        let (rows, height) = self.ranked_offsets(ids);
        (rows, height.max(1))
    }

    /// Unlike the interpolation divisor, the last rank can be zero.
    pub(super) fn ranked_offsets<'a>(
        &'a self,
        ids: &'a [u16],
    ) -> (impl Iterator<Item = (u16, u64)> + 'a, u64) {
        let d = self.distribution(ids);
        let height = u64::from(d.height);
        let rows = ids
            .iter()
            .enumerate()
            .map(move |(j, &i)| (i, d.rank(j, || self.point(j, i))));
        (rows, height)
    }
    pub(super) fn ranks(&self, ids: &[u16]) -> (Vec<(u16, u64)>, u64) {
        let (rows, span) = self.iter_ranks(ids);
        (rows.collect(), span)
    }
    pub(super) fn layer_position(&self, selection: &[u16], id: u16) -> Option<[i32; 3]> {
        if self.points.is_empty() {
            selection
                .iter()
                .position(|&i| i == id)
                .map(|j| self.position(self.point(j, id)))
        } else {
            self.points.get(&id).map(|&p| self.position(p))
        }
    }

    fn describe(&self, ids: &[u16], group: u16, extra: Option<(u32, bool, String)>) -> String {
        let s = self.spread;
        let mut msg = format!(
            "GRIDVIEW group={group} axis={} block={} wings={} reverse={}",
            s.axis.map_or("ORDER", |a| AXES[a]),
            s.block,
            s.wings,
            u8::from(s.reverse)
        );
        if s.cycle != 0 || s.offset != 0 {
            write!(msg, " cycle={} offset={}", s.cycle, s.offset).unwrap();
        }
        let d = self.distribution(ids);
        msg.reserve(33 * ids.len());
        write!(msg, " span={}", d.span()).unwrap();
        if let Some((n, blind, groups)) = extra {
            msg.insert_str(8, &format!(" #{n}"));
            write!(
                msg,
                " blind={} count={} groups={}",
                u8::from(blind),
                ids.len(),
                groups
            )
            .unwrap();
        }
        for (j, &i) in ids.iter().enumerate() {
            let point = self.point(j, i);
            let rank = d.rank(j, || point);
            let [x, y, z] = self.position(point);
            write!(msg, " {i}@{x}@{y}@{z}@{rank}").unwrap();
        }
        msg
    }
    fn fit(ids: &[u16], width: usize, height: usize) -> Self {
        let points = ids
            .iter()
            .enumerate()
            .map(|(j, &i)| {
                (
                    i,
                    [
                        (j % width) as u16,
                        (j / width % height) as u16,
                        (j / width / height) as u16,
                    ],
                )
            })
            .collect();
        Self {
            points,
            ..Self::default()
        }
    }
    /// Change only the traversal. The short last block, when present, is
    /// a block in its own right. A tie always favours the earlier block.
    fn order_blocks(ids: &mut [u16], center: bool, block: usize) {
        let mut ordered = Vec::with_capacity(ids.len());
        let count = ids.len().div_ceil(block);
        if center {
            let split = count / 2 * block;
            let left = ids[..split].chunks(block).rev();
            let mut right = ids[split..].chunks(block);
            if count % 2 == 1 {
                ordered.extend_from_slice(right.next().unwrap());
            }
            for (a, b) in left.zip(right) {
                ordered.extend_from_slice(a);
                ordered.extend_from_slice(b);
            }
        } else {
            let mut blocks = ids.chunks(block);
            while let Some(a) = blocks.next() {
                ordered.extend_from_slice(a);
                if let Some(b) = blocks.next_back() {
                    ordered.extend_from_slice(b);
                }
            }
        }
        ids.copy_from_slice(&ordered);
    }

    /// The caller owns an unpublished copy. Validate the final set of
    /// points, never intermediate positions in a simultaneous permutation.
    fn transform(&mut self, targets: &[u16], change: impl Fn([i32; 3]) -> [i32; 3]) -> Result<()> {
        for id in targets {
            let point = self
                .points
                .get_mut(id)
                .ok_or("point absent de la sélection")?;
            let changed = change(point.map(i32::from));
            for (coordinate, value) in point.iter_mut().zip(changed) {
                *coordinate = u16::try_from(value)
                    .map_err(|_| format!("projecteur {id} hors de la grille"))?;
            }
        }
        // A whole-selection rigid transform is injective by construction.
        if targets.len() != self.points.len() {
            let mut seen = BTreeSet::new();
            for (&id, &point) in &self.points {
                if !seen.insert(point) {
                    return Err(format!("collision de grille au projecteur {id}"));
                }
            }
        }
        Ok(())
    }

    fn rotate(&mut self, targets: &[u16], axis: usize, angle: &str) -> Result<()> {
        let turns = match angle {
            "90" | "-270" => 1,
            "180" | "-180" => 2,
            "270" | "-90" => 3,
            _ => return Err("rotation de 90, 180 ou 270 degrés, positive ou négative".into()),
        };
        // Right-handed in (Y,Z), (Z,X), (X,Y). The rotated bounding box
        // keeps its minima, even for odd widths and sparse selections.
        let (u, v) = ((axis + 1) % 3, (axis + 2) % 3);
        let limits = |a| {
            let (lo, hi) = self.bounds(targets, a);
            (i32::from(lo), i32::from(hi))
        };
        let ((u0, u1), (v0, v1)) = (limits(u), limits(v));
        self.transform(targets, |mut point| {
            let (a, b) = match turns {
                1 => (v1 - point[v], point[u] - u0),
                2 => (u1 - point[u], v1 - point[v]),
                _ => (point[v] - v0, u1 - point[u]),
            };
            point[u] = u0 + a;
            point[v] = v0 + b;
            point
        })?;
        self.spread = Spread::default();
        Ok(())
    }

    pub(super) fn input_order(&self, ids: &mut [u16], order: &str) -> Result<()> {
        match order {
            "ORDER" => Ok(()),
            "X" | "Y" | "SNAKE" if self.points.is_empty() => Ok(()),
            "X" | "Y" | "SNAKE" | "REVERSE" => self.order(ids, order),
            _ => Err("ordre ORDER, REVERSE, X, Y ou SNAKE attendu".into()),
        }
    }

    fn order(&self, ids: &mut [u16], order: &str) -> Result<()> {
        match order {
            "X" | "Y" | "Z" | "SNAKE" => ids.sort_by_key(|i| {
                let [x, y, z] = self.points[i];
                match order {
                    "Y" => (z, x, y),
                    "Z" => (y, x, z),
                    "SNAKE" if (self.origin[1] + i32::from(y)).rem_euclid(2) == 1 => {
                        (z, y, u16::MAX - x)
                    }
                    _ => (z, y, x),
                }
            }),
            "REVERSE" => ids.reverse(),
            _ => return Err("ordre X, Y, Z, SNAKE, CENTER, EDGES ou REVERSE".into()),
        }
        Ok(())
    }
}

fn ranges(
    mut raw: &[&str],
    cells: Option<&scenery::Scenery>,
    mut push: impl FnMut(u16) -> Result<()>,
) -> Result<()> {
    // Only SELECT opts in. Keep the original integer grammar everywhere.
    let resolve = |word: &str| -> Result<(Option<u16>, u16)> {
        let (Some(scene), Some((root, suffix))) = (cells, word.split_once('.')) else {
            return Ok((None, id(word)?));
        };
        let part = |s: &str| {
            if s.is_empty()
                || s.len() > 5
                || s.starts_with('0')
                || !s.bytes().all(|b| b.is_ascii_digit())
            {
                return Err(
                    "cellule attendue sous la forme projecteur.rang, sans zéro initial".into(),
                );
            }
            id(s)
        };
        let anchor = part(root)?;
        Ok((Some(anchor), scene.subfixture(anchor, part(suffix)?)?))
    };
    let mut reads = 0u32;
    while let Some(&first) = raw.first() {
        let (anchor, a) = resolve(first)?;
        raw = &raw[1..];
        let b = if let ["THRU", last, rest @ ..] = raw {
            raw = rest;
            let (end, b) = resolve(last)?;
            if anchor != end {
                return Err("plage THRU entre entiers ou entre cellules de la même matrice".into());
            }
            b
        } else {
            a
        };
        reads += u32::from(a.abs_diff(b)) + 1;
        if reads > 131070 {
            return Err("trop de plages de sélection".into());
        }
        if a <= b {
            for i in a..=b {
                push(i)?;
            }
        } else {
            for i in (b..=a).rev() {
                push(i)?;
            }
        }
    }
    Ok(())
}

impl Engine {
    fn select_ids(&mut self, args: &[&str]) -> Result<()> {
        let (op, raw) = match args {
            [op @ ("ADD" | "REMOVE"), rest @ ..] => (*op, rest),
            _ => ("SELECT", args),
        };
        if raw.is_empty() {
            return Err("identifiants attendus".into());
        }
        let mut ids = Vec::new();
        let mut seen = BTreeSet::new();
        if raw == ["ALL"] {
            ids.extend(self.patch.keys().copied());
            seen.extend(ids.iter().copied());
        } else {
            let mut push = |i: u16| -> Result<()> {
                if !self.patch.contains_key(&i) {
                    return Err(format!("projecteur {i} absent"));
                }
                if seen.insert(i) {
                    ids.push(i);
                }
                Ok(())
            };
            ranges(raw, Some(&self.scenery), &mut push)?;
        }
        match op {
            "ADD" => {
                let existing: BTreeSet<_> = self.selection.iter().copied().collect();
                self.selection
                    .extend(ids.into_iter().filter(|i| !existing.contains(i)));
            }
            "REMOVE" => self.selection.retain(|i| !seen.contains(i)),
            _ => self.selection = ids,
        }
        self.grid = Grid::default();
        Ok(())
    }

    fn transform_targets(&self, grid: &Grid, scope: &[&str]) -> Result<Vec<u16>> {
        match scope {
            [] => Ok(self.selection.clone()),
            ["ONLY", "GROUP", group] => {
                let ids = self.groups.get(&id(group)?).ok_or("groupe absent")?;
                for i in ids {
                    if !grid.points.contains_key(i) {
                        return Err(format!("projecteur {i} hors sélection"));
                    }
                }
                Ok(ids.clone())
            }
            ["ONLY", raw @ ..] if !raw.is_empty() => {
                let mut ids = BTreeSet::new();
                ranges(raw, None, |i| {
                    if !grid.points.contains_key(&i) || !ids.insert(i) {
                        return Err(format!("projecteur {i} hors sélection ou répété"));
                    }
                    Ok(())
                })?;
                Ok(ids.into_iter().collect())
            }
            _ => Err("cible facultative ONLY suivie des ID ou de GROUP et d’un numéro".into()),
        }
    }

    pub(super) fn grid_view(&self, line: &str) -> Result<String> {
        let upper = line.to_ascii_uppercase();
        let fields: Vec<_> = upper.split_whitespace().skip(1).collect();
        let signed = fields.last() == Some(&"SIGNED");
        let args = fields.strip_suffix(&["SIGNED"]).unwrap_or(&fields);
        let (group, tag) = match args {
            [] => (0, None),
            [g] => (id(g)?, None),
            [g, t] => {
                let tag = t.parse::<u32>().map_err(|_| "numéro de requête invalide")?;
                let group = number(g).map_err(|_| format!("GRIDVIEW #{tag} groupe incorrect"))?;
                if signed && (tag == 0 || tag.to_string() != *t || group.to_string() != *g) {
                    return Err(format!("GRIDVIEW #{tag} requête non canonique"));
                }
                (group, Some(tag))
            }
            _ => return Err("GRIDVIEW [groupe [ticket]] [SIGNED] attendu".into()),
        };
        let error = |reason: &str| match tag {
            Some(n) => format!("GRIDVIEW #{n} {reason}"),
            None => reason.to_owned(),
        };
        let (grid, ids) = if group == 0 {
            (&self.grid, &self.selection)
        } else {
            (
                self.grids
                    .get(&group)
                    .ok_or_else(|| error("groupe absent"))?,
                &self.groups[&group],
            )
        };
        if !signed && grid.origin != [0; 3] {
            return Err(error(SIGNED_READ));
        }
        let extra = tag.map(|ticket| {
            let groups = if self.groups.is_empty() {
                "-".to_owned()
            } else {
                self.groups
                    .iter()
                    .map(|(k, v)| format!("{k}:{}", v.len()))
                    .collect::<Vec<_>>()
                    .join(",")
            };
            (ticket, self.blind, groups)
        });
        Ok(grid.describe(ids, group, extra))
    }

    pub(super) fn grid_command(&mut self, words: &[&str]) -> Result<String> {
        match words {
            ["SELECT", "INDIVIDUAL", action] => {
                self.individual_step(action)?;
                return Ok(words.join(" "));
            }
            ["SELECT", raw @ ..] => self.select_ids(raw)?,
            ["GROUPS"] => {
                let mut msg = "GROUPS".to_owned();
                for (g, ids) in &self.groups {
                    write!(msg, " {g}@{}", ids.len()).unwrap();
                }
                return Ok(msg);
            }
            ["GRID", args @ ..] if tools::recognized(args) => {
                self.grid.toolbar(&mut self.selection, args)?;
            }
            ["GRID", "MAP", "SIGNED", items @ ..] if (1..=1024).contains(&items.len()) => {
                let mut grid = Grid::default();
                let mut ids = Vec::with_capacity(items.len());
                let mut points = Vec::with_capacity(items.len());
                for item in items {
                    let mut fields = item.split(':');
                    let raw = fields.next().unwrap_or_default();
                    let i = id(raw)?;
                    if !self.patch.contains_key(&i) || i.to_string() != raw {
                        return Err(format!("projecteur absent ou ID incorrect à {item}"));
                    }
                    let x = coordinate(fields.next().unwrap_or_default())?;
                    let y = coordinate(fields.next().unwrap_or_default())?;
                    let z = fields.next().map(coordinate).transpose()?.unwrap_or(0);
                    if fields.next().is_some() {
                        return Err("point ID:X:Y ou ID:X:Y:Z attendu".into());
                    }
                    ids.push(i);
                    points.push((i, [x, y, z]));
                }
                grid.pack(points)?;
                self.selection = ids;
                self.grid = grid;
            }
            ["GRID", "MAP", items @ ..] if (1..=1024).contains(&items.len()) => {
                let mut grid = Grid::default();
                let mut ids = Vec::new();
                let mut used = BTreeSet::new();
                for item in items {
                    let fields: Vec<_> = item.split(':').collect();
                    let (i, xyz) = match fields.as_slice() {
                        [i, x, y] => (id(i)?, [number(x)?, number(y)?, 0]),
                        [i, x, y, z] => (id(i)?, [number(x)?, number(y)?, number(z)?]),
                        _ => return Err("point ID:X:Y ou ID:X:Y:Z attendu".into()),
                    };
                    if !self.patch.contains_key(&i)
                        || !used.insert(xyz)
                        || grid.points.insert(i, xyz).is_some()
                    {
                        return Err(format!("point répété ou projecteur absent à {item}"));
                    }
                    ids.push(i);
                }
                self.selection = ids;
                self.grid = grid;
            }
            _ if self.selection.is_empty() => return Err("sélection vide".into()),
            ["GRID", "FIT", w] | ["GRID", "FIT", w, _] => {
                let h = if words.len() == 4 {
                    id(words[3])?
                } else {
                    u16::MAX
                };
                self.grid = Grid::fit(&self.selection, usize::from(id(w)?), usize::from(h));
            }
            ["GRID", w, order @ ("SNAKE" | "COLUMN")] if *w != "ORDER" => {
                let grid = Grid::fit(&self.selection, usize::from(id(w)?), usize::from(u16::MAX));
                grid.order(
                    &mut self.selection,
                    if *order == "COLUMN" { "Y" } else { "SNAKE" },
                )?;
                self.grid = grid;
            }
            ["DISTRIBUTE", name, options @ ..] => {
                let spread = Spread::parse(name, options)?;
                let (_, extent) = self.grid.extent(&self.selection, spread);
                spread.validate(extent)?;
                self.grid.spread = spread;
            }
            ["GRID", action @ ("SHUFFLE" | "ORDER" | "FLIP" | "SWAP" | "ROTATE" | "TRANSLATE"), rest @ ..] =>
            {
                let mut grid = if self.grid.points.is_empty() {
                    let mut grid = Grid::fit(&self.selection, self.selection.len(), 1);
                    grid.spread = self.grid.spread;
                    grid
                } else {
                    self.grid.clone()
                };
                match (*action, rest) {
                    ("ORDER", [order @ ("CENTER" | "EDGES"), options @ ..]) => {
                        let block = match options {
                            [] => 1,
                            ["BLOCK", n] => usize::from(id(n)?),
                            _ => {
                                return Err(
                                    "option BLOCK suivie d’un entier positif attendue".into()
                                )
                            }
                        };
                        Grid::order_blocks(&mut self.selection, *order == "CENTER", block);
                    }
                    ("ORDER", [order]) => grid.order(&mut self.selection, order)?,
                    ("ROTATE", [name, angle, scope @ ..]) => {
                        let targets = self.transform_targets(&grid, scope)?;
                        grid.rotate(&targets, axis(name)?, angle)?;
                    }
                    ("TRANSLATE", args) => {
                        let signed = args.first() == Some(&"SIGNED");
                        let [dx, dy, dz, scope @ ..] =
                            args.strip_prefix(&["SIGNED"]).unwrap_or(args)
                        else {
                            return Err("translation X Y Z attendue".into());
                        };
                        let targets = self.transform_targets(&grid, scope)?;
                        if signed {
                            grid.translate_signed(
                                &targets,
                                [coordinate(dx)?, coordinate(dy)?, coordinate(dz)?],
                            )?;
                        } else {
                            if grid.origin != [0; 3] {
                                return Err(
                                    "grille négative, employer GRID TRANSLATE SIGNED".into()
                                );
                            }
                            let delta = [offset(dx)?, offset(dy)?, offset(dz)?];
                            grid.transform(&targets, |point| {
                                std::array::from_fn(|a| point[a] + delta[a])
                            })?;
                        }
                        let (_, extent) = grid.extent(&self.selection, grid.spread);
                        grid.spread.validate(extent)?;
                    }
                    ("FLIP", [axis_name]) => {
                        let a = axis(axis_name)?;
                        let (lo, hi) = grid.bounds(&self.selection, a);
                        for xyz in grid.points.values_mut() {
                            xyz[a] = lo + (hi - xyz[a]);
                        }
                    }
                    ("SWAP", [a, b]) => {
                        let (a, b) = (axis(a)?, axis(b)?);
                        if a == b {
                            return Err("deux axes distincts attendus".into());
                        }
                        grid.origin.swap(a, b);
                        for xyz in grid.points.values_mut() {
                            xyz.swap(a, b);
                        }
                        grid.spread = Spread::default();
                    }
                    ("SHUFFLE", [seed]) => {
                        let mut state = seed
                            .parse::<u32>()
                            .map_err(|_| "graine attendue sur 32 bits")?;
                        for i in (1..self.selection.len()).rev() {
                            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                            let j = ((u64::from(state) * (i + 1) as u64) >> 32) as usize;
                            self.selection.swap(i, j);
                        }
                    }
                    _ => return Err("opération de grille incorrecte".into()),
                }
                self.grid = grid;
            }
            _ => return Err("commande de sélection incorrecte".into()),
        }
        // Reads and individual steps returned above. Only a successful
        // replacement or edit of the selection/grid invalidates the cursor.
        self.forget_individual();
        Ok(words.join(" "))
    }
}
