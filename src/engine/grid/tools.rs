//! Whole-selection grid tools. Operate on a private candidate and commit
//! coordinates and ordering together. Geometry uses signed world coordinates.
use super::*;

type Positions = Vec<(u16, [i32; 3])>;

fn token(s: &str) -> &str {
    s.strip_prefix('"')
        .and_then(|s| s.strip_suffix('"'))
        .unwrap_or(s)
}

pub(super) fn recognized(args: &[&str]) -> bool {
    match args {
        [op] => matches!(
            token(op),
            "REMOVEGAPS"
                | "REMOVEOFFSET"
                | "TRANSPOSE"
                | "MAKESYMMETRICAL"
                | "USEMATRICKSPOSITIONS"
        ),
        [op, arg] => match token(op) {
            "ROTATE" => matches!(token(arg), "LEFT" | "RIGHT"),
            "FLIP" => *op != "FLIP" || *arg != token(arg),
            "LINEARIZE" | "ALIGN" | "MULTIPLY" | "DIVIDE" => true,
            _ => false,
        },
        _ => false,
    }
}

fn align(points: &mut Positions, how: &str) -> Result<()> {
    let mut rows = Map::new();
    let (mut left, mut right) = (i32::MAX, i32::MIN);
    for &(_, [x, y, z]) in points.iter() {
        let (lo, hi) = rows.entry((y, z)).or_insert((x, x));
        *lo = (*lo).min(x);
        *hi = (*hi).max(x);
        left = left.min(x);
        right = right.max(x);
    }
    // A row with an odd difference in width needs half a cell for a
    // perfect center. Doubling only when necessary keeps this idempotent.
    let span = right - left;
    let scale = if how == "SYMMETRY" && rows.values().any(|(a, b)| (span - (b - a)) % 2 != 0) {
        2
    } else {
        1
    };
    for (_, [x, y, z]) in points {
        let (lo, hi) = rows[&(*y, *z)];
        let spare = scale * (span - (hi - lo));
        let offset = match how {
            "LEFT" => 0,
            "CENTER" | "SYMMETRY" => spare / 2,
            "RIGHT" => spare,
            _ => return Err("alignement LEFT, CENTER ou RIGHT attendu".into()),
        };
        *x = left + offset + scale * (*x - lo);
    }
    Ok(())
}

fn compress(points: &mut Positions) {
    for a in 0..3 {
        let occupied: BTreeSet<_> = points.iter().map(|(_, p)| p[a]).collect();
        let start = *occupied.first().unwrap();
        let index: Map<_, _> = occupied
            .into_iter()
            .enumerate()
            .map(|(i, n)| (n, start + i as i32))
            .collect();
        for (_, p) in points.iter_mut() {
            p[a] = index[&p[a]];
        }
    }
}

fn stretch(points: &mut Positions, factor: &str, divide: bool) -> Result<()> {
    let k = i64::from(id(factor)?);
    let start = i64::from(points.iter().map(|(_, p)| p[0]).min().unwrap());
    for (_, p) in points {
        let delta = i64::from(p[0]) - start;
        let x = start + if divide { delta / k } else { delta * k };
        p[0] = i32::try_from(x).map_err(|_| "multiplication hors grille")?;
    }
    Ok(())
}

impl Grid {
    pub(super) fn toolbar(&mut self, ids: &mut [u16], args: &[&str]) -> Result<()> {
        if ids.is_empty() {
            return Err("sélectionne d’abord des projecteurs".into());
        }
        let mut next = if self.points.is_empty() {
            let mut grid = Self::fit(ids, ids.len(), 1);
            grid.spread = self.spread;
            grid
        } else {
            self.clone()
        };
        let op = token(args[0]);
        let option = args.get(1).map_or("", |v| token(v));
        // Linearization is the only operation changing the fixture order.
        // Validate the sort key before changing anything in the selection.
        if op == "LINEARIZE" {
            match option {
                "NUMERICAL" => ids.sort_unstable(),
                "LEFTTORIGHT" => next.order(ids, "X")?,
                "TOPTOBOTTOM" => next.order(ids, "Y")?,
                _ => return Err("ordre NUMERICAL, LEFTTORIGHT ou TOPTOBOTTOM attendu".into()),
            }
            *self = Self::fit(ids, ids.len(), 1);
            return Ok(());
        }
        if op == "ROTATE" {
            next.rotate(ids, 2, if option == "LEFT" { "-90" } else { "90" })?;
        } else {
            let mut points: Positions = ids
                .iter()
                .map(|&i| (i, next.position(next.points[&i])))
                .collect();
            match op {
                "REMOVEGAPS" => compress(&mut points),
                "REMOVEOFFSET" => {
                    for a in 0..3 {
                        let lo = points.iter().map(|(_, p)| p[a]).min().unwrap();
                        for (_, p) in &mut points {
                            p[a] -= lo;
                        }
                    }
                }
                "ALIGN" if matches!(option, "LEFT" | "CENTER" | "RIGHT") => {
                    align(&mut points, option)?
                }
                "MAKESYMMETRICAL" => align(&mut points, "SYMMETRY")?,
                "TRANSPOSE" => {
                    for (_, p) in &mut points {
                        p.swap(0, 1);
                    }
                    next.spread = Spread::default();
                }
                "FLIP" => {
                    let a = axis(option)?;
                    let (lo, hi) = next.bounds(ids, a);
                    let sum = 2 * next.origin[a] + i32::from(lo) + i32::from(hi);
                    for (_, p) in &mut points {
                        p[a] = sum - p[a];
                    }
                }
                "MULTIPLY" | "DIVIDE" => stretch(&mut points, option, op == "DIVIDE")?,
                "USEMATRICKSPOSITIONS" => {
                    let mut stack = Map::new();
                    for ((_, p), (_, rank)) in points.iter_mut().zip(next.iter_ranks(ids).0) {
                        let y = stack.entry(rank).or_insert(0);
                        *p = [rank as i32, *y, 0];
                        *y += 1;
                    }
                    next.spread = Spread::default();
                }
                _ => return Err("outil de grille incorrect".into()),
            }
            next.pack(points)?;
            let (_, extent) = next.extent(ids, next.spread);
            next.spread.validate(extent)?;
        }
        *self = next;
        Ok(())
    }
}
