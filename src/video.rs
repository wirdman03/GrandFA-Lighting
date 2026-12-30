//! Simulation d'une entrée vidéo continue. Aucune connexion à MadMapper.
pub(crate) struct Route {
    pub universe: u16,
    pub slot: usize,
    pub width: usize,
    pub sample: Option<(u64, u8, u16)>,
}
impl Route {
    pub fn same_input(&self, other: &Self) -> bool {
        self.universe == other.universe && self.slot == other.slot && self.width == other.width
    }
    pub fn mix(&self, now: u64, base: u16) -> Option<u16> {
        let (t, _, value) = self.sample?;
        // CLOCK and LOST must leave both the value and its owner untouched.
        let age = now.checked_sub(t).filter(|&age| age < 750)?;
        let x = age.saturating_sub(250);
        Some(((value as u64 * (500 - x) + base as u64 * x + 250) / 500) as u16)
    }
    pub fn ingest(&mut self, frame: &[u8], now: u64) -> bool {
        if let Some((t, last, _)) = self.sample {
            let delta = (frame[12] as u16 + 255 - last as u16) % 255;
            if now < t || now - t >= 250 || delta == 0 || delta > 127 {
                return false;
            }
        }
        let pos = 18 + self.slot;
        let level = if self.width == 1 {
            frame[pos] as u16 * 257
        } else {
            u16::from_be_bytes([frame[pos], frame[pos + 1]])
        };
        self.sample = Some((now, frame[12], level));
        true
    }
}
pub(crate) fn decode(hex: &str) -> Result<(u16, [u8; 530]), String> {
    if hex.len() != 1060 || !hex.is_ascii() {
        return Err("530 octets hex attendus".into());
    }
    let mut p = [0; 530];
    for (i, b) in p.iter_mut().enumerate() {
        *b = u8::from_str_radix(&hex[i * 2..i * 2 + 2], 16).map_err(|_| "hex invalide")?
    }
    if &p[..12] != b"Art-Net\0\0\x50\0\x0e" || p[12] == 0 || p[15] > 127 || p[16..18] != [2, 0] {
        return Err("ArtDmx hors profil".into());
    }
    Ok((u16::from_le_bytes([p[14], p[15]]) + 1, p))
}
/// Construit un message OSC à un argument selon les guides 5.6.6.
pub fn osc(target: &str, value: &str) -> Result<Vec<u8>, String> {
    let (path, tag, data) = match target {
        "CUE" => {
            let n = value.parse::<i32>().map_err(|_| "cue invalide")?;
            if !(1..=65536).contains(&n) {
                return Err("cue hors plage".into());
            }
            ("/cues/selected/cues/start_by_number", b'i', n.to_be_bytes())
        }
        "OPACITY" => {
            let n = value.parse::<f32>().map_err(|_| "opacité invalide")?;
            if !(0.0..=1.0).contains(&n) {
                return Err("opacité hors plage".into());
            }
            ("/surfaces/selected/opacity", b'f', n.to_be_bytes())
        }
        _ => return Err("cible OSC inconnue".into()),
    };
    let mut packet = path.as_bytes().to_vec();
    packet.resize((packet.len() + 4) & !3, 0);
    packet.extend([b',', tag, 0, 0]);
    packet.extend(data);
    Ok(packet)
}
