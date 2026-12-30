//! A revision-guarded read of one attribute. Rendering and the diagnostic
//! share both the sample weights and the exact boundary of the video bus.
use super::*;
use std::fmt::Write;

const LIMIT: usize = 64;

impl Engine {
    pub fn route_mix(&self, fixture: &str, attribute: &str, now: u64) -> Result<String> {
        let key = (id(fixture)?, attr(attribute)?);
        if key.0.to_string() != fixture || key.1 != attribute {
            return Err("identifiant ou attribut non canonique".into());
        }
        let sources = self
            .bus
            .routes
            .get(&key)
            .filter(|s| !s.is_empty())
            .ok_or("aucune route nommée pour cet attribut")?;
        if sources.len() > LIMIT {
            return Err("plus de 64 sources pour cet attribut, consulter les pages ROUTES".into());
        }
        let active = layers(sources, now);
        let mut rows: Vec<_> = active.collect();
        rows.sort_unstable_by_key(|l| l.priority);
        let winner = rows.last().map(|l| l.priority.2);
        // An absolute SUPER bypasses the bus. Do not invent a fallback for
        // it. PARK, a programmer or a releasing SUPER may instead mask a
        // perfectly valid bus calculation at a later stage.
        let observed = self.bus_levels(key, now);
        let mut current = observed.map(|s| s.0);
        let (value, trace) = self.output(key, now, true);
        let patch = &self.patch[&key.0];
        let mut address = patch.universe.to_string();
        if let Some(ch) = patch.profile.channels().iter().find(|ch| ch.name == key.1) {
            let coarse = patch.start + ch.coarse + 1;
            if let Some(fine) = ch.fine {
                let [hi, lo] = value.to_be_bytes();
                write!(address, ":{coarse}:{hi}:{}:{lo}", patch.start + fine + 1).unwrap();
            } else {
                write!(address, ":{coarse}:{}:-:-", super::super::dmx_byte(value)).unwrap();
            }
        } else {
            // A virtual dimmer acts through additive children only.
            address.push_str(":-:-:-:-");
        }
        let limits = observed.map_or_else(|| "-".into(), |(a, b)| format!("{a}:{b}"));
        let mut result = format!(
            "now={now} bus={limits} dmx={address} count={}",
            sources.len()
        );
        // Inactive declarations are retained, then applied layers are
        // listed from the bottom up, matching the actual order of blending.
        for (src, b) in sources {
            if !b.phase(now).active() {
                result.push_str(&self.route_row(key, Some(src), b, false, now));
                append_cursor(&mut result, b);
                result.push_str("!-!-");
            }
        }
        for row in rows {
            let src = row.priority.2;
            let binding = &sources[src];
            result.push_str(&self.route_row(key, Some(src), binding, Some(src) == winner, now));
            append_cursor(&mut result, binding);
            let (n, d) = row.weight();
            write!(result, "!{n}:{d}!").unwrap();
            if let Some(input) = current {
                let output = row.blend(input);
                write!(result, "{input}:{output}").unwrap();
                current = Some(output);
            } else {
                result.push('-');
            }
        }
        if current != observed.map(|s| s.1) {
            return Err("relevé incohérent avec le mélange vidéo".into());
        }
        write!(result, " {trace}").unwrap();
        Ok(result)
    }
}

fn append_cursor(text: &mut String, binding: &Binding) {
    if let Some(seq) = binding.order.previous {
        write!(text, "!{seq}:{}", binding.order.at).unwrap();
    } else {
        text.push_str("!-");
    }
}
