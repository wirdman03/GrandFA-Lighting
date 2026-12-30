//! One edit for a set of distinct physical programmer keys.
//! A different attribute or level may be written on each selected ID.
use super::program_timing::uint;
use super::*;

impl Engine {
    pub(super) fn set_cells(&mut self, line: &str, fields: &[&str], now: u64) -> Result<()> {
        if line.len() > 4096
            || line.starts_with(' ')
            || line.ends_with(' ')
            || line.contains("  ")
            || !line.bytes().all(|b| b.is_ascii_graphic() || b == b' ')
            || fields.len() % 3 != 0
            || !(2..=128).contains(&(fields.len() / 3))
        {
            return Err("SETCELLS attend de 2 à 128 triplets ID, attribut et niveau".into());
        }
        if !(2..=fields.len() / 3).contains(&self.selection.len()) {
            return Err("sélectionner exactement les ID des blocs à régler".into());
        }
        // The selection, not the order of the triplets, bounds authority.
        // Never create a temporary SELECT entry or touch the grid.
        let mut ids = BTreeSet::new();
        let mut edits = Map::new();
        for triple in fields.chunks_exact(3) {
            let id = uint::<u16>(triple[0])
                .filter(|&n| n != 0)
                .ok_or("ID de bloc invalide")?;
            let name = attr(triple[1])?;
            let value = uint::<u16>(triple[2]).ok_or("niveau de bloc hors plage")?;
            if self
                .patch
                .get(&id)
                .and_then(|f| f.profile.width(name))
                .is_none()
            {
                return Err(format!("attribut {name} absent du bloc {id}"));
            }
            if edits.insert((id, name), value).is_some() {
                return Err(format!("attribut {name} répété sur le bloc {id}"));
            }
            ids.insert(id);
        }
        if self.selection.len() != ids.len() || !self.selection.iter().all(|i| ids.remove(i)) {
            return Err("la sélection ne correspond pas aux blocs à régler".into());
        }
        // Same time origin for every fade. No fallible operation after this point.
        for (key, value) in edits {
            self.write_absolute(key, Value::Level(value), now);
        }
        Ok(())
    }
}
