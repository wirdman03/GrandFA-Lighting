//! A swatch describes the physical emitters to write, including explicit zeroes.
//! Only the programmer and the pool editor inspect these bounded expansions.
use super::*;
use crate::profiles::{additive, Profile};

pub(super) const EMITTERS: [&str; 7] = ["R", "G", "B", "W", "A", "LIME", "UV"];
pub(super) type Levels = [u16; EMITTERS.len()];
type Attributes = &'static [&'static str];

// One spelling per emitter set. Keep the two historical names and distinguish
// amber from white even when the number of levels is the same.
const MODES: [(&str, Attributes); 16] = [
    ("RGB", &["R", "G", "B"]),
    ("RGBW", &["R", "G", "B", "W"]),
    ("RGB+A", &["R", "G", "B", "A"]),
    ("RGBW+A", &["R", "G", "B", "W", "A"]),
    ("RGB+LIME", &["R", "G", "B", "LIME"]),
    ("RGBW+LIME", &["R", "G", "B", "W", "LIME"]),
    ("RGB+A+LIME", &["R", "G", "B", "A", "LIME"]),
    ("RGBW+A+LIME", &["R", "G", "B", "W", "A", "LIME"]),
    ("RGB+UV", &["R", "G", "B", "UV"]),
    ("RGBW+UV", &["R", "G", "B", "W", "UV"]),
    ("RGB+A+UV", &["R", "G", "B", "A", "UV"]),
    ("RGBW+A+UV", &["R", "G", "B", "W", "A", "UV"]),
    ("RGB+LIME+UV", &["R", "G", "B", "LIME", "UV"]),
    ("RGBW+LIME+UV", &["R", "G", "B", "W", "LIME", "UV"]),
    ("RGB+A+LIME+UV", &["R", "G", "B", "A", "LIME", "UV"]),
    ("RGBW+A+LIME+UV", &EMITTERS),
];

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) struct ColorMode(u8);

impl ColorMode {
    pub(super) fn from_attrs<'a>(attrs: impl Iterator<Item = &'a str>) -> Option<Self> {
        let mut mask = 0u8;
        for attr in attrs {
            let bit = 1 << EMITTERS.iter().position(|&a| a == attr)?;
            if mask & bit != 0 {
                return None;
            }
            mask |= bit;
        }
        // The low three bits are RGB. W, A, LIME and UV index MODES.
        (mask & 7 == 7).then_some(Self(mask >> 3))
    }

    pub(super) fn parse(name: &str) -> Option<Self> {
        MODES
            .iter()
            .position(|&(n, _)| n == name)
            .map(|i| Self(i as u8))
    }

    pub(super) fn name(self) -> &'static str {
        MODES[usize::from(self.0)].0
    }

    pub(super) fn attrs(self) -> Attributes {
        MODES[usize::from(self.0)].1
    }
}

impl Engine {
    /// Preserve the partial RGB[W] contract. New extended G modes require
    /// exactly their emitter set so another lamp cannot keep a stale color.
    pub(in crate::engine) fn pool_fits(profile: &Profile, attrs: &[&str]) -> bool {
        attrs.iter().all(|a| profile.width(a).is_some())
            && (attrs.len() < 4
                || attrs == ["R", "G", "B", "W"]
                || profile
                    .channels()
                    .iter()
                    .all(|c| !additive(c.name) || attrs.contains(&c.name)))
    }

    pub(in crate::engine) fn pool_swatch(
        &self,
        id: u16,
        modes: bool,
    ) -> Option<(Attributes, String)> {
        let (attrs, levels) = self.pool_palette(id)?;
        let mut text = String::with_capacity(43);
        if modes {
            let name = ColorMode::from_attrs(attrs.iter().copied())?.name();
            write!(text, "{name}@").unwrap();
        } else if !matches!(attrs, ["R", "G", "B"] | ["R", "G", "B", "W"]) {
            // A legacy page cannot represent the extra channels. Never
            // advertise a partial RGBW replacement for an extended palette.
            return None;
        }
        let width = if modes { attrs.len() } else { 4 };
        for value in &levels[..width] {
            write!(text, "{value:04X}").unwrap();
        }
        Some((attrs, text))
    }
}
