//! Patch relationships and final DMX correction. No clocks or output transport.
use super::{attr, id, number, BTreeSet, Engine, Key, Map, Result};

mod calibration;

const MAX_LINKS: usize = 8;

#[derive(Default)]
pub(super) struct Rig {
    parents: Map<u16, u16>,
    children: Map<u16, BTreeSet<u16>>,
    bounds: Map<Key, (u16, u16)>,
    curves: Map<Key, Curve>,
    homes: Map<Key, u16>,
    inhibitors: Map<u16, u16>,
    // Cache the lowest group level on edit, keeping membership scans off the clock.
    limits: Map<u16, u16>,
    exempt: BTreeSet<u16>,
}

struct Curve(Box<[(u16, u16)]>);
impl Curve {
    fn parse(points: &[&str], dim: bool) -> Result<Self> {
        if !(2..=32).contains(&points.len()) {
            return Err("courbe de 2 à 32 points attendue".into());
        }
        let mut knots = Vec::with_capacity(points.len());
        for raw in points {
            let (a, b) = raw.split_once(':').ok_or("point entrée:sortie attendu")?;
            let (x, y) = (number(a)?, number(b)?);
            if knots.last().is_some_and(|&(u, v)| x <= u || (dim && y < v)) {
                return Err(
                    "abscisses strictement croissantes et DIM non décroissant attendus".into(),
                );
            }
            knots.push((x, y));
        }
        if knots[0].0 != 0 || knots.last().unwrap().0 != u16::MAX || (dim && knots[0].1 != 0) {
            return Err("bornes 0 et 65535 requises, DIM à zéro au premier point".into());
        }
        Ok(Self(knots.into()))
    }
    fn map(&self, n: u16) -> u16 {
        let index = self.0.partition_point(|&(x, _)| x < n);
        let (x1, y1) = self.0[index];
        if x1 == n {
            return y1;
        }
        let (x0, y0) = self.0[index - 1];
        let d = u32::from(x1 - x0);
        ((u32::from(y0) * u32::from(x1 - n) + u32::from(y1) * u32::from(n - x0) + d / 2) / d) as u16
    }
    fn text(&self) -> String {
        self.0
            .iter()
            .map(|(x, y)| format!("{x}:{y}"))
            .collect::<Vec<_>>()
            .join(",")
    }
}

impl Rig {
    pub(super) fn exempt(&self, fid: u16) -> bool {
        self.exempt.contains(&fid)
    }

    pub(super) fn cell_member(&self, id: u16) -> bool {
        self.parents.contains_key(&id) || self.children.contains_key(&id)
    }

    pub(super) fn calibrated(&self, key: &Key) -> bool {
        self.bounds.contains_key(key)
            || self.curves.contains_key(key)
            || self.homes.contains_key(key)
    }

    fn depth_below(&self, node: u16) -> usize {
        self.children
            .get(&node)
            .and_then(|children| {
                children
                    .iter()
                    .map(|&child| 1 + self.depth_below(child))
                    .max()
            })
            .unwrap_or(0)
    }
    fn detach(&mut self, child: u16) -> Result<()> {
        let parent = self.parents.remove(&child).ok_or("cellule sans parent")?;
        if let Some(children) = self.children.get_mut(&parent) {
            children.remove(&child);
            if children.is_empty() {
                self.children.remove(&parent);
            }
        }
        Ok(())
    }
    fn attach(&mut self, parent: u16, child: u16) -> Result<()> {
        let mut node = parent;
        let mut depth = 1;
        loop {
            if node == child {
                return Err("cycle de cellules".into());
            }
            let Some(&ancestor) = self.parents.get(&node) else {
                break;
            };
            node = ancestor;
            depth += 1;
        }
        // Validate the whole moved subtree before changing either index.
        if depth + self.depth_below(child) > MAX_LINKS {
            return Err("huit liens maximum par branche".into());
        }
        if self.parents.contains_key(&child) {
            self.detach(child)?;
        }
        self.parents.insert(child, parent);
        self.children.entry(parent).or_default().insert(child);
        Ok(())
    }
}

impl Engine {
    pub(super) fn rig_command(&mut self, args: &[&str]) -> Result<String> {
        let patched = |s: &str| -> Result<u16> {
            let i = id(s)?;
            self.patch
                .contains_key(&i)
                .then_some(i)
                .ok_or_else(|| format!("projecteur {i} absent"))
        };
        match args {
            ["INSPECT", fixture, attribute, tag] => {
                let tag = tag.parse::<u32>().map_err(|_| "requête invalide")?;
                let err = |why: String| format!("INSPECT #{tag} {why}");
                let k = (
                    patched(fixture).map_err(err)?,
                    attr(attribute).map_err(err)?,
                );
                if self.patch[&k.0].profile.width(k.1).is_none() {
                    return Err(err("attribut absent du projecteur".into()));
                }
                let f = &self.fixtures;
                let (lo, hi) = f.bounds.get(&k).copied().unwrap_or((0, 65535));
                let curve = f
                    .curves
                    .get(&k)
                    .map_or_else(|| "LINEAR".to_owned(), Curve::text);
                let parent = f
                    .parents
                    .get(&k.0)
                    .map_or_else(|| "-".to_string(), u16::to_string);
                let list = |values: Vec<String>| {
                    if values.is_empty() {
                        "-".to_string()
                    } else {
                        values.join(",")
                    }
                };
                let children = list(
                    f.children
                        .get(&k.0)
                        .into_iter()
                        .flatten()
                        .map(u16::to_string)
                        .collect(),
                );
                let groups = list(
                    self.groups
                        .iter()
                        .filter(|(_, members)| members.contains(&k.0))
                        .map(|(g, _)| {
                            format!("{g}:{}", f.inhibitors.get(g).copied().unwrap_or(65535))
                        })
                        .collect(),
                );
                let editable = u8::from(k.1 != "DIM" && !crate::profiles::additive(k.1));
                let exempt = u8::from(f.exempt.contains(&k.0));
                return Ok(format!("INSPECT #{tag} id={} attr={} home={} editable={editable} min={lo} max={hi} curve={curve} parent={parent} children={children} exempt={exempt} master={} groups={groups}",
                    k.0,k.1,self.home(k),self.master.unwrap_or(65535)));
            }
            ["CELL", "OFF", child] => self.fixtures.detach(patched(child)?)?,
            ["CELL", parent, child] => {
                let (p, c) = (patched(parent)?, patched(child)?);
                if [p, c]
                    .iter()
                    .any(|i| self.patch[i].profile.width("DIM").is_none())
                {
                    return Err("cellule sans gradateur".into());
                }
                self.validate_input_cell(p, c)?;
                self.fixtures.attach(p, c)?;
            }
            [verb @ ("CALIBRATION" | "HOME" | "CURVE"), fixture, attribute, rest @ ..] => {
                let k = (patched(fixture)?, attr(attribute)?);
                if self.patch[&k.0].profile.width(k.1).is_none() {
                    return Err("attribut absent du projecteur".into());
                }
                match (*verb, rest) {
                    ("CALIBRATION", []) => {
                        let (lo, hi) = self
                            .fixtures
                            .bounds
                            .get(&k)
                            .copied()
                            .unwrap_or((0, u16::MAX));
                        let curve = self
                            .fixtures
                            .curves
                            .get(&k)
                            .map_or_else(|| "LINEAR".to_owned(), Curve::text);
                        return Ok(format!(
                            "CALIBRATION {} {} home={} min={lo} max={hi} curve={curve}",
                            k.0,
                            k.1,
                            self.home(k)
                        ));
                    }
                    ("HOME", ["RESET"]) => {
                        self.fixtures.homes.remove(&k);
                    }
                    ("HOME", [raw]) if k.1 != "DIM" && !crate::profiles::additive(k.1) => {
                        self.fixtures.homes.insert(k, number(raw)?);
                    }
                    ("CURVE", ["RESET"]) => {
                        self.fixtures.curves.remove(&k);
                    }
                    ("CURVE", points) => {
                        let curve = Curve::parse(points, k.1 == "DIM")?;
                        self.fixtures.curves.insert(k, curve);
                    }
                    _ => {
                        return Err(
                            "réglage incorrect ou repos d’intensité et de couleur additive réservé"
                                .into(),
                        )
                    }
                }
            }
            ["CALIBRATE", fixture, attribute, lo, hi] => {
                let (i, a, lo, hi) = (
                    patched(fixture)?,
                    attr(attribute)?,
                    number(lo)?,
                    number(hi)?,
                );
                if self.patch[&i].profile.width(a).is_none() {
                    return Err("attribut absent du projecteur".into());
                }
                if a == "DIM" && lo != 0 {
                    return Err("le minimum DIM doit rester à zéro".into());
                }
                if (lo, hi) == (0, u16::MAX) {
                    self.fixtures.bounds.remove(&(i, a));
                } else {
                    self.fixtures.bounds.insert((i, a), (lo, hi));
                }
            }
            ["INHIBIT", group, value] => {
                let (g, v) = (id(group)?, number(value)?);
                if !self.groups.contains_key(&g) {
                    return Err("groupe absent".into());
                }
                if v == u16::MAX {
                    self.fixtures.inhibitors.remove(&g);
                } else {
                    self.fixtures.inhibitors.insert(g, v);
                }
                self.refresh_inhibitors();
            }
            ["EXEMPT", fixture, enabled] => {
                let i = patched(fixture)?;
                match *enabled {
                    "ON" => {
                        self.fixtures.exempt.insert(i);
                    }
                    "OFF" => {
                        self.fixtures.exempt.remove(&i);
                    }
                    _ => return Err("EXEMPT attend ON ou OFF".into()),
                }
            }
            _ => return Err("arguments de configuration invalides".into()),
        }
        Ok(args.join(" "))
    }
    pub(super) fn parent(&self, id: u16) -> Option<u16> {
        self.fixtures.parents.get(&id).copied()
    }
    // A group move keeps exactly the same members. The per-fixture minima
    // are unchanged. A copy does not acquire the original group's inhibitor.
    pub(super) fn transfer_inhibitor(
        &mut self,
        source: u16,
        destination: Option<u16>,
    ) -> Result<()> {
        if let Some(&level) = self.fixtures.inhibitors.get(&source) {
            let dest = destination.ok_or("groupe utilisé par un inhibiteur actif")?;
            self.fixtures.inhibitors.insert(dest, level);
            self.fixtures.inhibitors.remove(&source);
        }
        Ok(())
    }

    pub(super) fn refresh_inhibitors(&mut self) {
        let rig = &mut self.fixtures;
        rig.limits.clear();
        for (&g, &v) in &rig.inhibitors {
            for &i in &self.groups[&g] {
                let limit = rig.limits.entry(i).or_insert(v);
                *limit = (*limit).min(v);
            }
        }
    }
    pub(super) fn master_for(&self, k: Key) -> u16 {
        if k.1 != "DIM" {
            return u16::MAX;
        }
        let grand = if self.fixtures.exempt.contains(&k.0) {
            u16::MAX
        } else {
            self.master.unwrap_or(u16::MAX)
        };
        self.fixtures
            .limits
            .get(&k.0)
            .map_or(grand, |&limit| super::mixer::scale(grand, limit))
    }
    pub(super) fn home(&self, k: Key) -> u16 {
        if k.1 == "DIM" && self.virtual_dims.contains(&k.0) {
            return u16::MAX;
        }
        self.fixtures.homes.get(&k).copied().unwrap_or_default()
    }
    pub(super) fn correct(&self, k: Key, v: u16) -> u16 {
        let v = self.fixtures.curves.get(&k).map_or(v, |curve| curve.map(v));
        let Some(&(lo, hi)) = self.fixtures.bounds.get(&k) else {
            return v;
        };
        let n = u32::from(v);
        ((u32::from(lo) * (65535 - n) + u32::from(hi) * n + 32767) / 65535) as u16
    }
}
