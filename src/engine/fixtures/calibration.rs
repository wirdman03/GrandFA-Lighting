//! Build a bounded, ordered preview without consulting clocks or transports.
use super::{attr, id, BTreeSet, Curve, Engine, Result};
use std::fmt::Write;

fn identifier(raw: &str) -> Result<u16> {
    let n = id(raw)?;
    if n.to_string() != raw {
        return Err("identifiant non canonique".into());
    }
    Ok(n)
}

impl Engine {
    /// Report, optional canonical BATCH body, and changed fixture count.
    pub fn calibration_plan(&self, args: &[&str]) -> Result<(String, Option<String>, usize)> {
        let [source, attribute, mode @ ("CURVE" | "BOUNDS" | "BOTH"), targets @ ..] = args else {
            return Err("source attribut CURVE|BOUNDS|BOTH et cibles attendus".into());
        };
        if !(1..=32).contains(&targets.len()) {
            return Err("1 à 32 cibles attendues".into());
        }
        let source = identifier(source)?;
        let a = attr(attribute)?;
        let profile = &self.patch.get(&source).ok_or("source absente")?.profile;
        let bytes = profile.width(a).ok_or("attribut absent de la source")?;
        let width = if a == "DIM" && profile.virtual_dim() {
            "V"
        } else if bytes == 2 {
            "16"
        } else {
            "8"
        };
        let rig = &self.fixtures;
        let settings = |i| {
            let (lo, hi) = rig.bounds.get(&(i, a)).copied().unwrap_or((0, u16::MAX));
            let curve = rig
                .curves
                .get(&(i, a))
                .map_or_else(|| "LINEAR".to_owned(), Curve::text);
            (lo, hi, curve)
        };
        let (lo, hi, curve) = settings(source);
        let points = if curve == "LINEAR" {
            "RESET".to_owned()
        } else {
            curve.replace(',', " ")
        };
        let mut seen = BTreeSet::from([source]);
        let mut rows = String::new();
        let mut steps = vec![];
        let mut invalid = false;
        let mut changed = 0;
        for raw in targets {
            let i = identifier(raw)?;
            if !seen.insert(i) {
                return Err("source incluse ou cible en double".into());
            }
            let reason = match self.patch.get(&i).map(|f| &f.profile) {
                None => Some("MISSING"),
                Some(p) if p.width(a).is_none() => Some("ATTRIBUTE"),
                Some(p) if p.virtual_dim() != profile.virtual_dim() => Some("VIRTUAL"),
                Some(p) if p.width(a) != Some(bytes) => Some("WIDTH"),
                Some(p)
                    if p.token() != profile.token()
                        || self.scenery.calibration_mode(i)
                            != self.scenery.calibration_mode(source) =>
                {
                    Some("MODE")
                }
                _ => None,
            };
            if let Some(reason) = reason {
                invalid = true;
                write!(rows, " {i}@{reason}@-@-@-").unwrap();
                continue;
            }
            let (min, max, current) = settings(i);
            let before = steps.len();
            if *mode != "BOUNDS" && current != curve {
                steps.push(format!("CURVE {i} {a} {points}"));
            }
            if *mode != "CURVE" && (min, max) != (lo, hi) {
                steps.push(format!("CALIBRATE {i} {a} {lo} {hi}"));
            }
            let status = if before == steps.len() {
                "SAME"
            } else {
                changed += 1;
                "CHANGE"
            };
            write!(rows, " {i}@{status}@{min}@{max}@{current}").unwrap();
        }
        let (state, body) = if invalid {
            ("INVALID", None)
        } else if steps.is_empty() {
            ("SAME", None)
        } else {
            match crate::actions::normalize(&steps.join(" ; ")) {
                Ok(body) => ("READY", Some(body)),
                Err(_) => ("LIMIT", None),
            }
        };
        let report = format!("source={source} attr={a} mode={mode} width={width} min={lo} max={hi} curve={curve} state={state} changed={changed}{rows}");
        Ok((report, body, changed))
    }

    /// Publish only the two correction tables from a same-revision journal
    /// replay plus validated CURVE/CALIBRATE steps. Preserve live playback.
    pub fn swap_calibration(&mut self, candidate: &mut Self) {
        std::mem::swap(&mut self.fixtures.bounds, &mut candidate.fixtures.bounds);
        std::mem::swap(&mut self.fixtures.curves, &mut candidate.fixtures.curves);
    }
}
