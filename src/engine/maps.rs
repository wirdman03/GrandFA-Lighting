//! Immutable OSC rows of a cue. No socket or runtime permission in the show.
//! Only a weak reference to the current edition can cross the render boundary.
use super::{address, CueAddress, CueNumber, Engine, Map, Result};
use crate::osc_scalar;
use std::{
    fmt::Write,
    net::SocketAddrV4,
    sync::{Arc, Weak},
};

/// Ceiling for the guarded command, including the revision, generation and tag.
pub const RENAME_BYTES: usize = 20_000;

pub struct Entry {
    description: String,
    destination: Option<SocketAddrV4>,
    token: String,
    data: Arc<[u8]>,
}
type Rows = Map<u8, Arc<Entry>>;

struct Update {
    identity: u64,
    previous: Arc<Rows>,
    next: Arc<Rows>,
}

/// A bounded, one-shot transaction built on a private editor snapshot.
/// No process permission or network state belongs to this value.
pub struct Rename {
    updates: Map<CueAddress, Update>,
    used: bool,
}

#[derive(Clone, Default)]
pub(super) struct Bindings(Arc<Rows>);
impl Bindings {
    // Copying or moving a cue retains the content, never the admission.
    pub(super) fn renew(&mut self) {
        self.0 = Arc::new((*self.0).clone());
    }
}
#[derive(Clone)]
pub struct Edition {
    pub address: CueAddress,
    pub identity: u64,
    rows: Weak<Rows>,
}
impl Edition {
    pub fn expired(&self) -> bool {
        self.rows.strong_count() == 0
    }
    pub fn same(&self, other: &Self) -> bool {
        self.address == other.address
            && self.identity == other.identity
            && self.rows.ptr_eq(&other.rows)
            && !self.expired()
    }
    pub fn admit(
        &self,
        id: u64,
        target: SocketAddrV4,
        requested: &[&str],
    ) -> Result<Vec<Arc<[u8]>>> {
        if id != self.identity || !(1..=32).contains(&requested.len()) {
            return Err("identité périmée ou nombre de paramètres incorrect".into());
        }
        let rows = self.rows.upgrade().ok_or("édition de cue périmée")?;
        let mut previous = 0;
        let mut packets = Vec::with_capacity(requested.len());
        for item in requested {
            let (slot, token) = item.split_once('@').ok_or("index et contrat attendus")?;
            let n = index(slot)?;
            if n <= previous {
                return Err("index en double ou désordonné".into());
            }
            let row = rows.get(&n).ok_or("paramètre absent")?;
            if row.destination != Some(target) || row.token != token {
                return Err("contrat absent, modifié ou destiné à un autre hôte".into());
            }
            previous = n;
            packets.push(row.data.clone());
        }
        Ok(packets)
    }
}

pub fn location(s: &str) -> Result<CueAddress> {
    let (sequence, cue) = address(s)?;
    if format!("{sequence}:{cue}") != s {
        return Err("adresse séquence:cue requise".into());
    }
    Ok((sequence, cue))
}
fn index(s: &str) -> Result<u8> {
    s.parse::<u8>()
        .ok()
        .filter(|n| (1..=32).contains(n) && n.to_string() == s)
        .ok_or("index de 1 à 32 attendu".into())
}

impl Entry {
    fn parse(path: &str, kind: &str, payload: &str, token: &str) -> Result<Self> {
        if payload.len() > osc_scalar::value_limit(kind) {
            return Err("valeur trop longue".into());
        }
        let data = osc_scalar::packet(path, kind, payload)?;
        let destination = if token == "-" {
            None
        } else {
            let pieces = token.split(':').collect::<Vec<_>>();
            let ["Q1", ip, port, digest] = pieces.as_slice() else {
                return Err("contrat Q1 attendu".into());
            };
            if token.len() > 89
                || digest.len() != 64
                || !digest.bytes().all(|b| b.is_ascii_hexdigit())
            {
                return Err("empreinte de contrat incorrecte".into());
            }
            Some(osc_scalar::address(ip, port)?)
        };
        Ok(Self {
            description: format!("{path}@{kind}@{payload}@{token}"),
            destination,
            token: token.into(),
            data: data.into(),
        })
    }
}
impl Engine {
    pub fn map_edition(&self, loc: (u16, u16)) -> Option<Edition> {
        self.map_edition_exact((loc.0, CueNumber::try_from(loc.1).ok()?))
    }
    pub fn map_edition_exact(&self, loc: CueAddress) -> Option<Edition> {
        let cue = self.mixer.sequences.get(&loc.0)?.cues.get(&loc.1)?;
        if cue.bindings.0.is_empty() {
            return None;
        }
        Some(Edition {
            address: loc,
            identity: cue.identity,
            rows: Arc::downgrade(&cue.bindings.0),
        })
    }
    pub fn active_edition(&self, seq: u16) -> Option<Edition> {
        let cue = self.mixer.sequences.get(&seq)?.live.as_ref()?.cue;
        self.map_edition_exact((seq, cue))
    }
    fn map_page(&self, raw: &str, page: &str, tag: u64) -> Result<String> {
        let (seq, n) = location(raw)?;
        let start = page
            .parse::<usize>()
            .ok()
            .filter(|n| matches!(n, 0 | 8 | 16 | 24))
            .ok_or("début de page incorrect")?;
        let cue = self.mixer.sequences.get(&seq).and_then(|s| s.cues.get(&n));
        let total = cue.map_or(0, |c| c.bindings.0.len());
        if start != 0 && start >= total {
            return Err("page hors limites".into());
        }
        let mut result = format!(
            "MAPVIEW #{tag} cue={raw} exists={} identity={} start={start} total={total}",
            u8::from(cue.is_some()),
            cue.map_or(0, |c| c.identity)
        );
        if let Some(c) = cue {
            for (i, row) in c.bindings.0.iter().skip(start).take(8) {
                write!(result, " {i}@{}", row.description).unwrap();
            }
        }
        Ok(result)
    }
    /// Replay is independent of any bridge. For a new edit the editor also
    /// supplies the confirmed, inactive destination. No OSCQuery metadata is
    /// invented here. The GUI checks Q1, this layer checks exact substitution.
    pub fn prepare_rename(
        &self,
        words: &[&str],
        target: Option<SocketAddrV4>,
    ) -> Result<(String, Rename)> {
        let ["MAPRENAME", old, new, count, changes @ ..] = words else {
            return Err("renommage incomplet".into());
        };
        if !(1..=64).contains(&changes.len()) || *count != changes.len().to_string() {
            return Err("nombre de cues incorrect, 1 à 64 attendues".into());
        }
        if words.iter().any(|w| {
            w.is_empty()
                || !w
                    .bytes()
                    .all(|b| b.is_ascii_graphic() && !b.is_ascii_lowercase())
        }) {
            return Err("lot non canonique".into());
        }
        if old == new || old.len() > 2048 || new.len() > 2048 {
            return Err("deux chemins OSC distincts attendus".into());
        }
        // A literal path cannot be repurposed as a built-in shortcut.
        for fixed in [osc_scalar::CUE, osc_scalar::OPACITY] {
            let mut hex = String::new();
            for b in fixed.bytes() {
                write!(hex, "{b:02X}").unwrap();
            }
            if *old == hex || *new == hex {
                return Err("raccourci réservé, modifier les lignes séparément".into());
            }
        }
        let mut prepared = Map::new();
        let mut destination = target;
        for change in changes {
            // splitn also caps work on a malformed field with many separators.
            let parts = change.splitn(6, '@').collect::<Vec<_>>();
            let [raw, identity, slot, before, after] = parts.as_slice() else {
                return Err("adresse, identité, index et deux contrats attendus".into());
            };
            let loc = location(raw).map_err(|_| "adresse de cue incorrecte")?;
            if prepared.contains_key(&loc) {
                return Err("cue en double dans le lot".into());
            }
            let i = index(slot)?;
            let cue = self
                .mixer
                .sequences
                .get(&loc.0)
                .and_then(|s| s.cues.get(&loc.1))
                .ok_or("cue absente")?;
            if cue.identity.to_string() != *identity {
                return Err("identité de cue périmée".into());
            }
            let rows = &cue.bindings.0;
            let previous = rows.get(&i).ok_or("paramètre absent")?;
            let fields = previous.description.split('@').collect::<Vec<_>>();
            let [path, kind, payload, token] = fields.as_slice() else {
                return Err("paramètre illisible".into());
            };
            if path != old || token != before || before == after {
                return Err("chemin ou contrat incompatible".into());
            }
            if rows.iter().any(|(&other, row)| {
                let path = row.description.split('@').next();
                other != i && (path == Some(*old) || path == Some(*new))
            }) {
                return Err("chemin répété ou déjà présent dans la cue".into());
            }
            let addr = previous.destination.ok_or("paramètre sans contrat")?;
            let next = Entry::parse(new, kind, payload, after)?;
            if addr != *destination.get_or_insert(addr) || next.destination != Some(addr) {
                return Err("cible incompatible avec le lot".into());
            }
            let mut replacement = (**rows).clone();
            replacement.insert(i, Arc::new(next));
            prepared.insert(
                loc,
                Update {
                    identity: cue.identity,
                    previous: rows.clone(),
                    next: Arc::new(replacement),
                },
            );
        }
        let record = words.join(" ");
        if record.len() > RENAME_BYTES {
            return Err("lot de paramètres trop long".into());
        }
        Ok((
            record,
            Rename {
                updates: prepared,
                used: false,
            },
        ))
    }

    /// Validate every original row before swapping a single one. The live
    /// engine keeps its clocks, playback, input samples, PARK and HIGHLIGHT.
    /// Both the prepared and retired maps are freed on the editor thread.
    pub fn install_rename(&mut self, batch: &mut Rename) -> Result<()> {
        if std::mem::replace(&mut batch.used, true) {
            return Err("lot déjà présenté".into());
        }
        for (&(seq, n), update) in &batch.updates {
            let cue = self
                .mixer
                .sequences
                .get(&seq)
                .and_then(|s| s.cues.get(&n))
                .ok_or("cue absente")?;
            let current = &cue.bindings.0;
            if cue.identity != update.identity
                || current.len() != update.previous.len()
                || current
                    .iter()
                    .zip(update.previous.iter())
                    .any(|((i, a), (j, b))| i != j || a.description != b.description)
            {
                return Err("édition de cue périmée".into());
            }
        }
        for (&(seq, n), update) in &mut batch.updates {
            let cue = self
                .mixer
                .sequences
                .get_mut(&seq)
                .unwrap()
                .cues
                .get_mut(&n)
                .unwrap();
            std::mem::swap(&mut cue.bindings.0, &mut update.next);
        }
        Ok(())
    }
    pub(super) fn map_command(&mut self, words: &[&str]) -> Result<String> {
        if let ["MAPVIEW", raw, page, tag] = words {
            let tag = tag
                .parse::<u64>()
                .map_err(|_| "MAPVIEW numéro de requête attendu")?;
            return self
                .map_page(raw, page, tag)
                .map_err(|e| format!("MAPVIEW #{tag} {e}"));
        }
        let [action, raw, slot, rest @ ..] = words else {
            return Err("paramètre incomplet".into());
        };
        let (seq, n) = location(raw)?;
        let i = index(slot)?;
        let rows = &mut self
            .mixer
            .sequences
            .get_mut(&seq)
            .and_then(|s| s.cues.get_mut(&n))
            .ok_or("cue absente")?
            .bindings
            .0;
        match (*action, rest) {
            ("MAPSET", [path, kind, payload]) | ("MAPSET", [path, kind, payload, _]) => {
                let token = rest.get(3).copied().unwrap_or("-");
                let row = Entry::parse(path, kind, payload, token)?;
                Arc::make_mut(rows).insert(i, Arc::new(row));
            }
            ("MAPDROP", []) => {
                if !rows.contains_key(&i) {
                    return Err("paramètre absent".into());
                }
                Arc::make_mut(rows).remove(&i);
            }
            _ => return Err("commande de paramètre incorrecte".into()),
        }
        Ok(words.join(" "))
    }
}
