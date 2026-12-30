//! Temporary focus on one existing rank of a selection. The original order,
//! grid and distribution are swapped back as a unit, even after a level edit.
use super::*;
use std::ops::Bound::{Excluded, Unbounded};

pub(super) struct Cursor {
    // While enabled these are the full selection. While suspended they
    // represent the last focused rank. Only Set exchanges the two views.
    alternate: Vec<u16>,
    alternate_grid: grid::Grid,
    enabled: bool,
    order: Vec<u16>,
    starts: Vec<usize>,
    position: usize,
}

impl Cursor {
    pub(super) fn contains(&self, fid: u16) -> bool {
        self.order.contains(&fid)
    }

    fn begin(selection: &mut Vec<u16>, grid: &mut grid::Grid, forward: bool) -> Result<Self> {
        let (mut rows, _) = grid.ranks(selection);
        // Sort stably, retaining the operator's order inside each block.
        // Gather occupied ranks only, including grids with large holes.
        rows.sort_by_key(|&(_, rank)| rank);
        let mut order = Vec::with_capacity(rows.len());
        let mut starts = Vec::new();
        let mut last = None;
        for (id, rank) in rows {
            if last != Some(rank) {
                starts.push(order.len());
                last = Some(rank);
            }
            order.push(id);
        }
        if starts.len() < 2 {
            return Err("la répartition ne comporte qu’un seul rang".into());
        }
        let position = if forward { 0 } else { starts.len() - 1 };
        starts.push(order.len());
        let cursor = Self {
            alternate: std::mem::take(selection),
            alternate_grid: std::mem::take(grid),
            enabled: true,
            order,
            starts,
            position,
        };
        cursor.focus(selection, grid);
        Ok(cursor)
    }

    fn count(&self) -> usize {
        self.starts.len() - 1
    }

    fn focus(&self, selection: &mut Vec<u16>, grid: &mut grid::Grid) {
        let range = self.starts[self.position]..self.starts[self.position + 1];
        selection.clear();
        selection.extend_from_slice(&self.order[range]);
        *grid = self.alternate_grid.subset(selection);
    }

    fn toggle(&mut self, selection: &mut Vec<u16>, grid: &mut grid::Grid) {
        std::mem::swap(selection, &mut self.alternate);
        std::mem::swap(grid, &mut self.alternate_grid);
        self.enabled = !self.enabled;
    }

    fn advance(&mut self, selection: &mut Vec<u16>, grid: &mut grid::Grid, forward: bool) {
        if !self.enabled {
            self.toggle(selection, grid);
        }
        let n = self.count();
        self.position = (self.position + if forward { 1 } else { n - 1 }) % n;
        self.focus(selection, grid);
    }
}

impl Engine {
    pub(super) fn forget_individual(&mut self) {
        self.individual[usize::from(self.blind)] = None;
    }

    pub(super) fn individual_status(&self) -> String {
        let blind = usize::from(self.blind);
        let selected = self.selection.len();
        let (active, index, count, total) = match &self.individual[blind] {
            Some(c) => (
                u8::from(c.enabled),
                c.position + 1,
                c.count(),
                c.order.len(),
            ),
            None => (0, 0, 0, selected),
        };
        format!("PROGRAMMER INDIVIDUAL blind={blind} active={active} index={index} count={count} selected={selected} total={total}")
    }

    pub(super) fn individual_step(&mut self, action: &str) -> Result<()> {
        let memory = &mut self.individual[usize::from(self.blind)];
        let forward = match action {
            "NEXT" => true,
            "PREVIOUS" => false,
            "TOGGLE" => {
                memory
                    .as_mut()
                    .ok_or("aucun rang individuel mémorisé")?
                    .toggle(&mut self.selection, &mut self.grid);
                return Ok(());
            }
            _ => return Err("SELECT INDIVIDUAL attend NEXT, PREVIOUS ou TOGGLE".into()),
        };
        if let Some(cursor) = memory {
            cursor.advance(&mut self.selection, &mut self.grid, forward);
        } else if self.selection.len() > 1 {
            *memory = Some(Cursor::begin(&mut self.selection, &mut self.grid, forward)?);
        } else {
            let current = self.selection.first().copied();
            let adjacent = if forward {
                current
                    .and_then(|i| self.patch.range((Excluded(i), Unbounded)).next())
                    .or_else(|| self.patch.first_key_value())
            } else {
                current
                    .and_then(|i| self.patch.range(..i).next_back())
                    .or_else(|| self.patch.last_key_value())
            };
            let (&id, _) = adjacent.ok_or("aucun projecteur patché")?;
            if current == Some(id) {
                return Err("aucun autre projecteur patché".into());
            }
            self.selection.clear();
            self.selection.push(id);
            self.grid = grid::Grid::default();
        }
        Ok(())
    }
}
