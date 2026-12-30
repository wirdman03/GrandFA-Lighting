//! Public, ordered cue numbers. Independent of the sequence-local identity
//! that survives renumbering. Integer grammar remains command-specific.
use std::{fmt, num::NonZeroU32};

/// Exact thousandths from 0.001 through 9999.999 plus all historical whole
/// numbers through 65535. A missing cue is an Option, never the number zero.
#[repr(transparent)]
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct CueNumber(NonZeroU32);

pub type CueAddress = (u16, CueNumber);

impl CueNumber {
    pub const MIN: Self = Self(NonZeroU32::MIN);
    const SCALE: u32 = 1000;
    const FRACTION_MAX: u32 = 9_999_999;

    pub fn from_thousandths(value: u32) -> Result<Self, String> {
        if value > 65_535_000 || (value > Self::FRACTION_MAX && value % Self::SCALE != 0) {
            return Err("cue de 0.001 à 9999.999 ou entier de 1 à 65535 attendu".into());
        }
        NonZeroU32::new(value)
            .map(Self)
            .ok_or_else(|| "identifiant nul".into())
    }

    pub const fn thousandths(self) -> u32 {
        self.0.get()
    }

    pub fn integer(self) -> Option<u16> {
        let n = self.thousandths();
        if n % Self::SCALE != 0 {
            return None;
        }
        u16::try_from(n / Self::SCALE).ok()
    }

    /// Leave the old integer branch intact. For example some historical
    /// journals include +0001 or leading zeroes, others require strict digits.
    pub fn parse_with(
        text: &str,
        whole: impl FnOnce(&str) -> Result<u16, String>,
    ) -> Result<Self, String> {
        let Some((major, tail)) = text.split_once('.') else {
            return Self::try_from(whole(text)?);
        };
        if major.is_empty()
            || major.len() > 5
            || (major.starts_with('0') && major != "0")
            || tail.is_empty()
            || tail.len() > 3
            || !major
                .bytes()
                .chain(tail.bytes())
                .all(|b| b.is_ascii_digit())
        {
            return Err("cue décimale invalide, un à trois chiffres après le point".into());
        }
        let weight = match tail.len() {
            1 => 100,
            2 => 10,
            _ => 1,
        };
        // Both fields have strict ASCII length bounds, so these products fit.
        let digits = |s: &str| s.bytes().fold(0u32, |n, b| n * 10 + u32::from(b - b'0'));
        Self::from_thousandths(digits(major) * Self::SCALE + digits(tail) * weight)
    }

    /// Strict spelling for request echoes, bindings and transport guards.
    pub fn canonical(text: &str) -> Result<Self, String> {
        if text.len() > 8 {
            return Err("numéro de cue trop long".into());
        }
        let n = Self::parse_with(text, |s| {
            s.parse().map_err(|_| "numéro de cue invalide".into())
        })?;
        if text != n.to_string() {
            return Err("numéro de cue non canonique".into());
        }
        Ok(n)
    }
}

impl TryFrom<u16> for CueNumber {
    type Error = String;
    fn try_from(value: u16) -> Result<Self, String> {
        Self::from_thousandths(u32::from(value) * Self::SCALE)
    }
}

impl fmt::Display for CueNumber {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let n = self.thousandths();
        let whole = n / Self::SCALE;
        match n % Self::SCALE {
            0 => write!(f, "{whole}"),
            v if v % 100 == 0 => write!(f, "{whole}.{}", v / 100),
            v if v % 10 == 0 => write!(f, "{whole}.{:02}", v / 10),
            v => write!(f, "{whole}.{v:03}"),
        }
    }
}

impl fmt::Debug for CueNumber {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        fmt::Display::fmt(self, f)
    }
}

/// Wire-only absence marker for fields historically rendered as zero.
pub struct CueField(pub Option<CueNumber>);
impl fmt::Display for CueField {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self.0 {
            Some(n) => fmt::Display::fmt(&n, f),
            None => f.write_str("0"),
        }
    }
}

/// Capability applies to just one read. It cannot leak to another desk, or
/// turn a malformed edit into a successful one.
pub fn read_version(line: &str) -> (&str, bool) {
    match line.strip_suffix(" CUES3") {
        Some(body) if !body.ends_with(char::is_whitespace) => (body, true),
        _ => (line, false),
    }
}

/// For numeric views with only integer fields, fixed tokens and encoded
/// labels. In those grammars a decimal point can only belong to a cue.
/// Check the actual page, including provenance and active/releasing layers.
pub fn numeric_view(
    extended: bool,
    body: String,
    verb: &str,
    tag: impl fmt::Display,
) -> Result<String, String> {
    if !extended && body.contains('.') {
        return Err(format!("{verb} #{tag} cue décimale, relire avec CUES3"));
    }
    Ok(body)
}
