//! Patch conflicts are checked against the final layout before publication.
use super::*;
use crate::profiles::Profile;
use std::sync::Arc;

mod deletion;
mod library;
use library::Library;

pub(super) struct Fixture {
    pub universe: u16,
    pub start: usize,
    pub profile: Arc<Profile>,
    library: Option<Arc<Library>>,
}
impl Fixture {
    fn end(&self) -> usize {
        self.start + self.profile.span()
    }
    fn address(&self) -> (u16, usize) {
        (self.universe, self.start)
    }
}

/// An older journal may still have the same fixture ID without an attribute
/// that a later mode added. Use the logical mapping (including virtual DIM),
/// irrespective of address, byte order or width.
pub(super) fn has_attribute(patch: &Map<u16, Fixture>, (id, attr): Key) -> bool {
    patch
        .get(&id)
        .is_some_and(|f| f.profile.width(attr).is_some())
}

/// Validate a voice at a journal swap. Both maps are ordered by fixture ID,
/// so a dense voice can share one patch cursor across all its tracks. Bound
/// the scan to eight patch entries per track on average. Sparse voices use
/// the original point lookups. Neither path stores anything past the swap.
pub(super) fn accepts<T>(
    patch: &Map<u16, Fixture>,
    tracks: &Map<Key, T>,
    mut valid: impl FnMut(Key, &T) -> bool,
) -> bool {
    if tracks.len() < patch.len().div_ceil(8) {
        return tracks
            .iter()
            .all(|(&k, t)| has_attribute(patch, k) && valid(k, t));
    }
    let mut fixtures = patch.iter().peekable();
    tracks.iter().all(|(&key, t)| {
        while fixtures.next_if(|&(&id, _)| id < key.0).is_some() {}
        matches!(fixtures.peek(), Some((&id, f)) if id == key.0 && f.profile.width(key.1).is_some())
            && valid(key, t)
    })
}

#[derive(Clone, Copy, Eq, PartialEq)]
enum Change {
    Add,
    AddSet,
    Move,
    Exchange,
}

impl Engine {
    // References are keyed by (fixture ID, logical attribute). Changing a
    // physical mode may therefore reorder bytes, but must never orphan a
    // reference or reinterpret the width of an already mapped input.
    fn compatible_mode(&self, i: u16, new: &Profile) -> Result<()> {
        let old = &self
            .patch
            .get(&i)
            .ok_or_else(|| format!("projecteur {i} absent"))?
            .profile;
        if self.scenery.items.contains_key(&i) {
            return Err(format!(
                "projecteur {i} lié à une description de scène importée"
            ));
        }
        if old.virtual_dim() != new.virtual_dim() {
            return Err(format!(
                "projecteur {i}, changement de gradateur virtuel interdit"
            ));
        }
        for channel in old.channels() {
            let name = channel.name;
            let Some(new_width) = new.width(name) else {
                return Err(format!(
                    "projecteur {i}, attribut {name} manquant dans le nouveau mode"
                ));
            };
            if new_width != 1 + usize::from(channel.fine.is_some())
                && (self.video.contains_key(&(i, name)) || self.bus.contains(&(i, name)))
            {
                return Err(format!(
                    "projecteur {i}, largeur de l’entrée vidéo {name} modifiée"
                ));
            }
        }
        Ok(())
    }

    /// Validated logical channels of this exact patch, including virtual DIM.
    pub fn fixture_profile(&self, fid: u16) -> Option<&Profile> {
        self.patch.get(&fid).map(|f| f.profile.as_ref())
    }

    /// Prepare an intensity cut for this USB universe only. Start from the last
    /// complete packet accepted by the driver, never from the programmer or
    /// an in-progress fade. Keep movement, controls, shutter and unknown slots.
    pub fn usb_dark_frame(&self, universe: u16, frame: &mut [u8; 512]) -> bool {
        let mut touched = false;
        for (_, id) in self.addresses.range((universe, 0)..=(universe, usize::MAX)) {
            let f = &self.patch[id];
            for ch in f.profile.channels() {
                if !matches!(ch.name, "DIM" | "R" | "G" | "B" | "W" | "A" | "LIME" | "UV") {
                    continue;
                }
                frame[f.start + ch.coarse] = 0;
                if let Some(fine) = ch.fine {
                    frame[f.start + fine] = 0;
                }
                touched = true;
            }
        }
        touched
    }

    pub fn has_universe(&self, universe: u16) -> bool {
        self.addresses
            .range((universe, 0)..=(universe, usize::MAX))
            .next()
            .is_some()
    }
    /// Return the patch at the same revision as other tagged console sheets.
    pub fn patch_snapshot(&self, u: &str, tag: &str, revision: u64) -> Result<String> {
        if !tag.bytes().all(|c| c.is_ascii_digit()) || tag.parse::<u64>().unwrap_or(0) == 0 {
            return Err("numéro de requête invalide".into());
        }
        let view = self.patch_view("PATCHVIEW", u, Some(tag))?;
        Ok(format!("{} revision={revision}", view.trim_end()))
    }

    fn patch_view(&self, query: &str, u: &str, tag: Option<&str>) -> Result<String> {
        let u = id(u)?;
        if u > 32768 {
            return Err("univers hors plage".into());
        }
        let marker = if let Some(raw) = tag {
            format!(
                " #{}",
                raw.parse::<u64>()
                    .map_err(|_| "numéro de requête invalide")?
            )
        } else {
            String::new()
        };
        let fixtures = self
            .addresses
            .range((u, 0)..=(u, 511))
            .map(|(_, i)| (*i, &self.patch[i]))
            .collect::<Map<_, _>>()
            .into_iter()
            .map(|(i, f)| {
                let mut row = format!("{i}@{}@{}", f.start + 1, f.profile.token());
                if tag.is_some() {
                    f.append_library_label(&mut row);
                }
                row
            })
            .collect::<Vec<_>>();
        Ok(format!("{query} {u}{marker} {}", fixtures.join(" ")))
    }
    pub(super) fn patch_command(&mut self, words: &[&str]) -> Result<String> {
        match words {
            ["UNIVERSES"] => {
                let values: BTreeSet<_> = self.patch.values().map(|f| f.universe).collect();
                let items: Vec<_> = values.iter().map(u16::to_string).collect();
                return Ok(format!("UNIVERSES {}", items.join(" ")));
            }
            ["RIG" | "PATCHVIEW", u] | ["PATCHVIEW", u, _] => {
                return self.patch_view(words[0], u, words.get(2).copied());
            }
            ["PERSONALITY", i] => {
                let i = id(i)?;
                let f = self.patch.get(&i).ok_or("projecteur absent")?;
                return Ok(format!(
                    "PERSONALITY {i} universe={} start={} span={} virtual_dim={} profile={} map={}",
                    f.universe,
                    f.start + 1,
                    f.profile.span(),
                    f.profile.virtual_dim(),
                    f.profile.token(),
                    f.profile.mapping()
                ));
            }
            ["PATCH", i, u, s, p] => {
                self.place(Change::Add, &[format!("{i}:{u}:{s}:{p}").as_str()])?
            }
            ["REPATCH", i, u, s] => self.place(Change::Move, &[format!("{i}:{u}:{s}").as_str()])?,
            [op @ ("MOVESET" | "PATCHSET" | "PROFILESET"), items @ ..]
                if (1..=1024).contains(&items.len()) =>
            {
                let change = match *op {
                    "MOVESET" => Change::Move,
                    "PROFILESET" => Change::Exchange,
                    _ => Change::AddSet,
                };
                self.place(change, items)
                    .map_err(|e| format!("lot refusé ({e})"))?
            }
            _ => return Err("arguments de patch incorrects".into()),
        }
        Ok(words.join(" "))
    }

    fn place(&mut self, change: Change, items: &[&str]) -> Result<()> {
        let moving = matches!(change, Change::Move | Change::Exchange);
        let mut added = Map::new();
        let mut metadata = Map::new();
        let mut profiles = Map::<&str, Arc<Profile>>::new();
        for &item in items {
            let (location, meta, library) = match item.split_once('!') {
                Some((address, info)) if change == Change::AddSet && info.starts_with("L1~") => {
                    (address, None, Some(Library::parse(info)?))
                }
                Some((address, info)) if !moving => {
                    (address, Some(scenery::Metadata::parse(info)?), None)
                }
                Some(_) => return Err("placement interdit pendant le réadressage".into()),
                None => (item, None, None),
            };
            let parts: Vec<_> = location.split(':').collect();
            let (i, u, s, profile) = match parts.as_slice() {
                [i, u, s] if change == Change::Move => {
                    let i = id(i)?;
                    (
                        i,
                        id(u)?,
                        id(s)?,
                        self.patch
                            .get(&i)
                            .ok_or("projecteur absent")?
                            .profile
                            .clone(),
                    )
                }
                [i, u, s, mode] if change != Change::Move => {
                    let i = id(i)?;
                    if !moving && self.patch.contains_key(&i) {
                        return Err(format!("identifiant {i} déjà pris"));
                    }
                    if !profiles.contains_key(mode) {
                        profiles.insert(mode, Arc::new(Profile::parse(mode)?));
                    }
                    let profile = &profiles[mode];
                    if change == Change::Exchange {
                        self.compatible_mode(i, profile)?;
                    }
                    (i, id(u)?, id(s)?, profile.clone())
                }
                _ => return Err(format!("adresse incorrecte à {item}")),
            };
            if let Some(info) = meta {
                metadata.insert(i, info);
            }
            let library = if moving {
                let old = &self.patch[&i];
                old.library.as_ref().map(|info| {
                    if old.profile.token() == profile.token() {
                        Arc::clone(info)
                    } else {
                        info.label_only()
                    }
                })
            } else {
                library
            };
            let f = Fixture {
                universe: u,
                start: usize::from(s) - 1,
                profile,
                library,
            };
            if u > 32768
                || f.end() > 512
                || self.bus.uses(u)
                || self.video.values().any(|r| r.universe == u)
            {
                return Err(format!(
                    "projecteur {i}, adresse interdite ou fin hors univers à {u}.{s}"
                ));
            }
            if added.insert(i, f).is_some() {
                return Err(format!("identifiant {i} répété"));
            }
        }
        if change == Change::Exchange
            && added.iter().all(|(i, f)| {
                let old = &self.patch[i];
                old.address() == f.address() && old.profile.token() == f.profile.token()
            })
        {
            return Err("aucun changement de mode ou d’adresse".into());
        }
        self.publish_patch(moving, added, metadata)
    }

    // Every layout, including a single explicit replacement, takes the
    // same collision, input graph and scene validation path.
    fn publish_patch(
        &mut self,
        moving: bool,
        added: Map<u16, Fixture>,
        metadata: Map<u16, scenery::Metadata>,
    ) -> Result<()> {
        // The previous layout and the proposed one are two sets of disjoint
        // half-open intervals. Find the last start strictly below each end.
        let mut incoming = Map::<(u16, usize), u16>::new();
        for (&i, f) in &added {
            let range = (f.universe, 0)..(f.universe, f.end());
            let old = self
                .addresses
                .range(range.clone())
                .rev()
                .find(|(_, other)| !moving || !added.contains_key(*other));
            let new = incoming.range(range).next_back();
            let conflict = old
                .filter(|(_, other)| self.patch[other].end() > f.start)
                .or_else(|| new.filter(|(_, other)| added[other].end() > f.start));
            if let Some((_, other)) = conflict {
                return Err(format!("collision entre projecteurs {i} et {other}"));
            }
            incoming.insert(f.address(), i);
        }
        self.validate_input_patch(&added)?;
        self.scenery.check_cells(&metadata, &added)?;
        self.scenery.check(&metadata)?;
        self.scenery.items.extend(metadata);
        if moving {
            for i in added.keys() {
                self.addresses.remove(&self.patch[i].address());
            }
        }
        for (i, f) in added {
            if f.profile.virtual_dim() {
                self.virtual_dims.insert(i);
            } else if moving {
                self.virtual_dims.remove(&i);
            }
            self.addresses.insert(f.address(), i);
            self.patch.insert(i, f);
        }
        Ok(())
    }
}
