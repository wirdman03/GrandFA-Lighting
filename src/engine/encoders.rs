//! The four or five encoder slots refer to the first selected fixture. The
//! view is observational, independent of which fixture page is on screen.
use super::*;
use relative::Adjustment;
use std::fmt::Write;

const MAX: usize = 5;

fn uint(text: &str) -> Option<u64> {
    let n = text.parse::<u64>().ok()?;
    (n.to_string() == text).then_some(n)
}

fn code<T: ToString>(n: Option<T>) -> String {
    n.map_or_else(|| "-".into(), |v| v.to_string())
}

pub(super) fn linked_attributes(source: &str) -> Option<&'static [&'static str]> {
    Some(match source {
        "PAN" | "TILT" => &["PAN", "TILT"],
        "PANSPEED" | "TILTSPEED" => &["PANSPEED", "TILTSPEED"],
        "C" | "M" | "Y" => &["C", "M", "Y"],
        "R" | "G" | "B" | "W" | "LIME" | "A" | "UV" => &["R", "G", "B", "W", "LIME", "A", "UV"],
        _ => return None,
    })
}

impl Engine {
    pub fn encoder_view(&self, line: &str, revision: u64, now: u64) -> Result<String> {
        if line.len() > 128 {
            return Err("ENCVIEW #0 requête trop longue".into());
        }
        let mut fields = line.split(' ');
        let Some("ENCVIEW") = fields.next() else {
            return Err("ENCVIEW #0 requête invalide".into());
        };
        let tag = fields
            .next()
            .and_then(uint)
            .filter(|n| *n > 0)
            .ok_or("ENCVIEW #0 repère invalide")?;
        let bad = || format!("ENCVIEW #{tag} sélection ou révision invalide");
        let Some(&first) = self.selection.first() else {
            return Err(bad());
        };
        if revision == u64::MAX
            || fields.next().and_then(uint) != Some(revision)
            || fields.next().and_then(uint) != Some(first as u64)
            || fields.next().and_then(uint) != Some(self.selection.len() as u64)
        {
            return Err(bad());
        }
        let mut attrs = [""; MAX];
        let mut count = 0;
        for a in fields {
            if count == MAX || attrs[..count].contains(&a) {
                return Err(bad());
            }
            attrs[count] = attr(a).map_err(|_| bad())?;
            count += 1;
        }
        if count == 0 || self.mixer.sequences.len() > 256 {
            return Err(bad());
        }
        let mut out = format!(
            "ENCVIEW #{tag} {revision} {first} {} {}",
            self.selection.len(),
            u8::from(self.blind)
        );
        for &a in &attrs[..count] {
            if self.patch[&first].profile.width(a).is_none() {
                write!(out, " {a}@-").unwrap();
                continue;
            }
            let k = (first, a);
            let abs = self
                .programmer
                .get(&k)
                .map(|&v| self.program_level(k, v, now, self.blind));
            let rel = self
                .layers
                .programmer
                .get(&k)
                .map(|&v| self.program_delta(k, v, now, self.blind));
            let physical = self.output(k, now, false).0;
            write!(
                out,
                " {a}@{physical}@{}@{}@{}@{}",
                code(abs),
                self.programmer.marker(&k),
                code(rel),
                self.layers.programmer.marker(&k)
            )
            .unwrap();
        }
        Ok(out)
    }

    // Resolve all destinations from the patch, independently for each head.
    // Never expand a colour wheel into emitters, or unrelated control channels.
    pub(super) fn link_value(
        &mut self,
        layer: &str,
        origin: &str,
        text: &str,
        now: u64,
    ) -> Result<()> {
        let source = attr(origin)?;
        let attributes = linked_attributes(source).ok_or("attribut sans liaison de valeurs")?;
        self.check_selection(source)?;
        let relative = match layer {
            "ABS" => false,
            "REL" => true,
            _ => return Err("couche ABS ou REL attendue".into()),
        };
        let amount = if text == "OFF" {
            None
        } else {
            let value = if relative {
                offset(text)?
            } else {
                i32::from(number(text)?)
            };
            if text != value.to_string() {
                return Err("valeur non canonique".into());
            }
            Some(value)
        };
        // No mutation until the complete request has been validated. A mixed
        // RGB / RGBW group includes W on the profiles which really have it.
        for index in 0..self.selection.len() {
            let id = self.selection[index];
            for &a in attributes {
                if self.patch[&id].profile.width(a).is_none() {
                    continue;
                }
                let k = (id, a);
                match (relative, amount) {
                    (true, Some(n)) => self.write_relative(k, Adjustment::Fixed(n), now, now),
                    (false, Some(n)) => self.write_absolute(k, Value::Level(n as u16), now),
                    (true, None) => {
                        self.layers.programmer.remove(&k);
                        if !self.blind {
                            self.layers.effect_start.remove(&k);
                        }
                    }
                    (false, None) => {
                        self.programmer.remove(&k);
                        if !self.blind {
                            self.effect_start.remove(&k);
                        }
                    }
                }
                if amount.is_none() {
                    if !self.blind {
                        self.program_moves.clear_key(k, relative);
                    }
                    self.clear_unused_timing(k);
                }
            }
        }
        Ok(())
    }
}
