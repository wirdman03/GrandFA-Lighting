//! Bounded fixture personalities. No arbitrary string interning or global state.
use std::collections::BTreeSet;

pub const ATTRIBUTES: &[&str] = &[
    "DIM",
    "R",
    "G",
    "B",
    "W",
    "A",
    "LIME",
    "UV",
    "C",
    "M",
    "Y",
    "CTO",
    "CTB",
    "PAN",
    "TILT",
    "ZOOM",
    "FOCUS",
    "IRIS",
    "FROST",
    "GOBO",
    "GOBOROT",
    "GOBO2",
    "GOBOROT2",
    "COLOR",
    "COLOR2",
    "PRISM",
    "PRISMROT",
    "STROBE",
    "SHUTTER",
    "SPEED",
    "PANSPEED",
    "TILTSPEED",
    "ROTATE",
    "FAN",
    "CONTROL",
    "CCT",
    "AUX1",
    "AUX2",
    "AUX3",
    "AUX4",
    "AUX5",
    "AUX6",
    "AUX7",
    "AUX8",
    "AUX9",
    "AUX10",
    "AUX11",
    "AUX12",
    "AUX13",
    "AUX14",
    "AUX15",
    "AUX16",
];

pub const BUILTINS: &[(&str, &str)] = &[
    ("DIM", "DIM=1"),
    ("DIM16", "DIM=1+2"),
    ("RGB", "DIM=1,R=2,G=3,B=4"),
    ("PAN16", "DIM=1,PAN=2+3"),
    ("RGBW", "DIM=1,R=2,G=3,B=4,W=5"),
    ("RGBAW", "DIM=1,R=2,G=3,B=4,A=5,W=6"),
    ("PIXEL", "R=1,G=2,B=3"),
    ("PIXELW", "R=1,G=2,B=3,W=4"),
    ("WASH", "DIM=1,PAN=2+3,TILT=4+5,R=6,G=7,B=8,W=9,ZOOM=10,STROBE=11"),
    ("SPOT", "DIM=1+2,PAN=3+4,TILT=5+6,C=7,M=8,Y=9,CTO=10,ZOOM=11,FOCUS=12,IRIS=13,GOBO=14,GOBOROT=15,PRISM=16,SHUTTER=17"),
];

pub fn attribute(s: &str) -> Result<&'static str, String> {
    ATTRIBUTES
        .iter()
        .copied()
        .find(|a| *a == s)
        .ok_or_else(|| format!("attribut inconnu {s}"))
}

pub fn additive(s: &str) -> bool {
    matches!(s, "R" | "G" | "B" | "W" | "A" | "LIME" | "UV")
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Channel {
    pub name: &'static str,
    /// Both offsets are zero-based within the validated footprint.
    pub coarse: usize,
    pub fine: Option<usize>,
}

#[derive(Debug, Clone)]
pub struct Profile {
    name: Box<str>,
    channels: Box<[Channel]>,
    span: usize,
    virtual_dim: bool,
}

impl Profile {
    pub fn parse(token: &str) -> Result<Self, String> {
        if token.is_empty() || token.len() > 1024 {
            return Err("personnalité vide ou trop longue".into());
        }
        let mode = BUILTINS
            .iter()
            .find(|pair| pair.0 == token)
            .map_or(token, |pair| pair.1);
        // The tail of a DMX mode can be reserved by the manufacturer.
        // Those slots must stay occupied without becoming writable channels.
        let (mode, reserved) = if let Some((head, end)) = mode.rsplit_once(",RESERVED=") {
            let n = end
                .parse::<usize>()
                .ok()
                .filter(|n| (2..=512).contains(n) && n.to_string() == end)
                .ok_or("fin de réservation DMX invalide")?;
            (head, Some(n))
        } else {
            (mode, None)
        };
        let mut names = BTreeSet::new();
        let mut used = [false; 512];
        let mut channels = Vec::new();
        let mut span = 0;
        let mut slot = |word: &str| -> Result<usize, String> {
            if !word.bytes().all(|b| b.is_ascii_digit()) || word.starts_with('0') {
                return Err("offset DMX décimal de 1 à 512".into());
            }
            let n = word
                .parse::<usize>()
                .ok()
                .filter(|n| (1..=512).contains(n))
                .ok_or("offset DMX hors plage")?;
            if std::mem::replace(&mut used[n - 1], true) {
                return Err(format!("offset DMX {n} répété"));
            }
            span = span.max(n);
            Ok(n - 1)
        };
        for spec in mode.split(',') {
            let (name, data) = spec
                .split_once('=')
                .ok_or("profil inconnu ou canal sans offset")?;
            let name = attribute(name)?;
            if !names.insert(name) {
                return Err(format!("attribut {name} répété"));
            }
            let (coarse, fine) = match data.split_once('+') {
                Some((hi, lo)) => (slot(hi)?, Some(slot(lo)?)),
                None => (slot(data)?, None),
            };
            channels.push(Channel { name, coarse, fine });
        }
        if let Some(end) = reserved {
            if end <= span {
                return Err("la réservation doit prolonger le mode DMX".into());
            }
            span = end;
        }
        let virtual_dim = !names.contains("DIM") && names.iter().any(|a| additive(a));
        Ok(Self {
            name: token.into(),
            channels: channels.into(),
            span,
            virtual_dim,
        })
    }

    pub fn token(&self) -> &str {
        &self.name
    }
    pub fn channels(&self) -> &[Channel] {
        &self.channels
    }
    pub fn span(&self) -> usize {
        self.span
    }
    pub fn virtual_dim(&self) -> bool {
        self.virtual_dim
    }
    /// The video source of a virtual dimmer is eight-bit like a DIM mode.
    pub fn width(&self, attribute: &str) -> Option<usize> {
        if self.virtual_dim && attribute == "DIM" {
            Some(1)
        } else {
            self.channels.iter().find(|c| c.name == attribute).map(|c| {
                if c.fine.is_some() {
                    2
                } else {
                    1
                }
            })
        }
    }

    pub fn mapping(&self) -> String {
        let body = self
            .channels
            .iter()
            .map(|c| {
                let mut v = format!("{}={}", c.name, c.coarse + 1);
                if let Some(index) = c.fine {
                    v.push_str(&format!("+{}", index + 1));
                }
                v
            })
            .collect::<Vec<_>>()
            .join(",");
        if self.name.contains(",RESERVED=") {
            format!("{body},RESERVED={}", self.span)
        } else {
            body
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reserved_slots_extend_the_patch_without_additional_controls() {
        let token = "SHUTTER=1,DIM=2+3,RESERVED=34";
        let p = Profile::parse(token).unwrap();
        assert_eq!(p.span(), 34);
        assert_eq!(p.mapping(), token);
        assert_eq!(p.channels().len(), 2);
        assert_eq!(p.width("RESERVED"), None);
        for s in [
            "DIM=1,RESERVED=1",
            "R=4,RESERVED=3",
            "DIM=1,RESERVED=02",
            "DIM=1,RESERVED=513",
            "R=1,RESERVED=2,RESERVED=3",
            "RESERVED=2",
        ] {
            assert!(Profile::parse(s).is_err(), "{s}");
        }
    }

    #[test]
    fn profiles_are_lossless_and_bounded() {
        for &(token, spec) in BUILTINS {
            let profile = Profile::parse(token).unwrap();
            assert_eq!(profile.mapping(), spec);
            assert_eq!(profile.channels(), Profile::parse(spec).unwrap().channels());
            assert_eq!(profile.virtual_dim(), token.starts_with("PIXEL"));
        }
        assert_eq!(Profile::parse("W=512+1").unwrap().span(), 512);
        for s in [
            "", "PAN", "R=1,G=1", "R=1,R=2", "X=1", "W=0", "M=513", "R=1,", "C=1+1", "W=2+",
            "W=1+2+3", "W=π", "R=01", "TILT=-1", "AUX17=4",
        ] {
            assert!(Profile::parse(s).is_err(), "{s}");
        }
    }
}
