//! Resolve SELECTION at commit time. The journal records only explicit IDs.
//! A generated group never inherits a spatial grid, spread or blind state.
use super::*;
use std::fmt::Write;

const WIDTH: u16 = 512;

// No signs, zero, leading zeroes, ranges, selectors or trailing commands.
fn decimal<T: std::str::FromStr>(s: &str) -> Option<T> {
    if s.starts_with('0') || !s.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok()
}

impl Engine {
    /// One ID interval, including empty slots. The server does not scan
    /// beyond its end to fill the page, even in a very sparse pool.
    pub fn group_page(&self, line: &str, revision: u64) -> Result<String> {
        if line.len() > 64 {
            return Err("GROUPPAGE 0 #0 requête trop longue".into());
        }
        let mut fields = line.split(' ');
        let verb = fields.next();
        let first = fields.next().and_then(decimal::<u16>).unwrap_or(0);
        let tag = fields.next().and_then(decimal::<u64>).unwrap_or(0);
        if verb != Some("GROUPPAGE") || first == 0 || tag == 0 || fields.next().is_some() {
            return Err(format!(
                "GROUPPAGE {first} #{tag} début et ticket positifs attendus"
            ));
        }
        let mut result = format!("GROUPPAGE {first} #{tag}");
        for (&number, members) in self.groups.range(first..=first.saturating_add(WIDTH - 1)) {
            if !members.is_empty() {
                write!(result, " {number}@{}", members.len()).unwrap();
            }
        }
        // Even 512 full-size groups need only 512 * 12 bytes plus header.
        write!(result, " revision={revision}").unwrap();
        Ok(result)
    }

    pub(super) fn create_groups(&mut self, line: &str) -> Result<String> {
        if line.len() > 4096 {
            return Err("commande de création trop longue".into());
        }
        let record = line.to_ascii_uppercase();
        let mut fields = record.split(' ');
        if fields.next() != Some("CREATEGROUPS") {
            return Err("CREATEGROUPS attendu".into());
        }
        let first = fields
            .next()
            .and_then(decimal::<u16>)
            .ok_or("premier groupe de 1 à 65535 attendu")?;
        let mode = fields.next().ok_or("mode ALL, ODDEVEN ou SINGLE attendu")?;
        // Resolve the entire active programmer here, under the revision
        // checked by GROUPEDIT. A surface page can show only part of it.
        if fields.clone().eq(["SELECTION"]) {
            if !(1..=usize::from(WIDTH)).contains(&self.selection.len()) {
                return Err("sélection de 1 à 512 projecteurs attendue".into());
            }
            let mut explicit = format!("CREATEGROUPS {first} {mode}");
            for id in &self.selection {
                write!(explicit, " {id}").unwrap();
            }
            return self.create_groups(&explicit);
        }
        let size = fields.clone().count();
        if !(1..=usize::from(WIDTH)).contains(&size) {
            return Err("de 1 à 512 identifiants de projecteurs attendus".into());
        }
        let count = match mode {
            "ALL" => 1,
            "ODDEVEN" if size >= 2 => 2,
            "ODDEVEN" => return Err("ODDEVEN exige au moins deux projecteurs".into()),
            "SINGLE" => size,
            _ => return Err("mode ALL, ODDEVEN ou SINGLE attendu".into()),
        };
        let last = first
            .checked_add((count - 1) as u16)
            .ok_or("numéro de groupe supérieur à 65535")?;
        if let Some((&number, _)) = self.groups.range(first..=last).next() {
            return Err(format!("groupe {number} déjà occupé"));
        }
        let mut members = vec![Vec::new(); count];
        let mut seen = BTreeSet::new();
        for (index, field) in fields.enumerate() {
            let fixture =
                decimal::<u16>(field).ok_or("identifiant de projecteur de 1 à 65535 attendu")?;
            if !self.patch.contains_key(&fixture) {
                return Err(format!("projecteur {fixture} absent"));
            }
            if !seen.insert(fixture) {
                return Err(format!("projecteur {fixture} répété"));
            }
            // One bucket, alternating ranks, or one bucket per fixture.
            members[index % count].push(fixture);
        }
        // Commit only after all checks. Entries cannot have pre-existing
        // recipes or inhibitors: both require an existing group.
        for (number, ids) in (first..=last).zip(members) {
            self.groups.insert(number, ids);
            self.grids.insert(number, grid::Grid::default());
        }
        Ok(record)
    }
}
