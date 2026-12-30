//! Generate a rectangular video patch from one ordered selection. A plan
//! describes static bindings only and cannot open ports or consume a sample.
use super::*;
use std::fmt::Write;
mod signal;
pub use signal::PixelSignal;

const PAGE: usize = 32;
const DEVICES: usize = 1024;
const ATTRS: usize = 8;
const CHANNELS: &[&str] = &[
    "DIM", "R", "G", "B", "W", "A", "LIME", "UV", "C", "M", "Y", "CTO", "CTB", "CCT",
];

#[derive(Clone, Copy, PartialEq, Eq)]
struct Address {
    universe: u16,
    slot: usize, // internal, zero-based
    rank: u8,
    hold: u64,
    fade: u64,
}

impl Address {
    fn of(binding: &Binding) -> Self {
        Self {
            universe: binding.universe,
            slot: binding.slot,
            rank: binding.rank,
            hold: binding.hold,
            fade: binding.fade,
        }
    }
    fn binding(self, width: usize) -> Binding {
        Binding {
            universe: self.universe,
            slot: self.slot,
            width,
            rank: self.rank,
            hold: self.hold,
            fade: self.fade,
            last: None,
            order: PacketOrder::default(),
            recovery: Recovery::default(),
        }
    }
    fn show(a: Option<Self>) -> String {
        match a {
            Some(x) => format!(
                "{}:{}:{}:{}:{}",
                x.universe,
                x.slot + 1,
                x.rank,
                x.hold,
                x.fade
            ),
            None => "-".into(),
        }
    }
}
struct Spec<'a> {
    source: Source,
    next: Option<Address>,
    step: usize,
    order: &'a str,
    attrs: Vec<&'static str>,
    max: u16,
}
fn decimal(raw: &str, min: u16, max: u16, field: &str) -> Result<u16> {
    raw.parse::<u16>()
        .ok()
        .filter(|&n| n >= min && n <= max && n.to_string() == raw)
        .ok_or_else(|| format!("{field} entre {min} et {max} attendu"))
}

impl<'a> Spec<'a> {
    fn parse(args: &[&'a str]) -> Result<Self> {
        let [_, proto @ ("ARTNET" | "SACN"), identity, ..] = args else {
            return Err("source ARTNET ou SACN attendue".into());
        };
        let source = Source::parse(proto, identity)?;
        if source.label() != format!("{proto}:{identity}") {
            return Err("identité de source non canonique".into());
        }
        let max = if *proto == "ARTNET" { 32768 } else { 63999 };
        let (next, step, order, attrs) = match args {
            ["WRITE", _, _, u, slot, rank, hold, fade, stride, order, attrs] => (
                Some(Address {
                    universe: decimal(u, 1, max, "univers")?,
                    slot: usize::from(decimal(slot, 1, 512, "canal")?) - 1,
                    rank: decimal(rank, 0, 255, "rang")? as u8,
                    hold: u64::from(decimal(hold, 25, 10000, "maintien")?),
                    fade: u64::from(decimal(fade, 0, 10000, "fondu")?),
                }),
                usize::from(decimal(stride, 0, 512, "pas")?),
                *order,
                *attrs,
            ),
            ["DROP", _, _, order, attrs] => (None, 0, *order, *attrs),
            _ => return Err("WRITE ou DROP et paramètres de matrice attendus".into()),
        };
        let mut keys = Vec::new();
        for name in attrs.split('+') {
            if !CHANNELS.contains(&name) || keys.len() == ATTRS {
                return Err("choisir de 1 à 8 attributs de couleur ou d’intensité".into());
            }
            let key = attr(name)?;
            if keys.contains(&key) {
                return Err("attribut répété".into());
            }
            keys.push(key);
        }
        Ok(Self {
            source,
            next,
            step,
            order,
            attrs: keys,
            max,
        })
    }

    fn reserve(&mut self, width: usize) -> Result<Option<Address>> {
        let Some(ref mut cursor) = self.next else {
            return Ok(None);
        };
        let step = if self.step == 0 { width } else { self.step };
        if step < width {
            return Err(format!(
                "pas de {step} inférieur aux {width} canaux du pixel"
            ));
        }
        // The trailing padding belongs to this pixel. Never split even
        // a 16-bit value or a padded cell across a universe boundary.
        if cursor.slot + step > 512 {
            if cursor.universe == self.max {
                return Err("dernier univers d’entrée dépassé".into());
            }
            cursor.universe += 1;
            cursor.slot = 0;
        }
        let address = *cursor;
        cursor.slot += step;
        Ok(Some(address))
    }
}

struct Row {
    key: Key,
    output: u16,
    width: usize,
    before: Option<Address>,
    after: Option<Address>,
    others: usize,
}
struct Plan {
    source: Source,
    devices: usize,
    rows: Vec<Row>,
    added: usize,
    changed: usize,
    removed: usize,
}
impl Plan {
    fn same(&self) -> usize {
        self.rows.len() - self.added - self.changed - self.removed
    }

    fn build(engine: &Engine, args: &[&str]) -> Result<Self> {
        if engine.blind {
            return Err("entrées de pixels réservées au direct".into());
        }
        if !(1..=DEVICES).contains(&engine.selection.len()) {
            return Err("sélectionner de 1 à 1024 appareils".into());
        }
        if args.len() > 11 || args.iter().any(|s| s.len() > 64) {
            return Err("paramètres de matrice trop longs".into());
        }
        let mut spec = Spec::parse(args)?;
        let mut ids = engine.selection.clone();
        engine.grid.input_order(&mut ids, spec.order)?;
        let mut plan = Self {
            source: spec.source.clone(),
            devices: ids.len(),
            rows: Vec::with_capacity(ids.len() * spec.attrs.len()),
            added: 0,
            changed: 0,
            removed: 0,
        };
        let mut links = Map::new();
        for id in ids {
            let f = engine
                .patch
                .get(&id)
                .ok_or_else(|| format!("projecteur {id} absent"))?;
            let mut widths = [0; ATTRS];
            for (index, &name) in spec.attrs.iter().enumerate() {
                widths[index] = f
                    .profile
                    .width(name)
                    .ok_or_else(|| format!("ID {id} sans {name}"))?;
            }
            let mut cursor = spec
                .reserve(widths.iter().sum())
                .map_err(|e| format!("ID {id} · {e}"))?;
            if let Some(input) = cursor {
                if engine.has_universe(input.universe) {
                    return Err(format!("boucle, univers {} déjà en sortie", input.universe));
                }
            }
            for (&name, width) in spec.attrs.iter().zip(widths) {
                let key = (id, name);
                let sources = engine.bus.routes.get(&key);
                let old = sources.and_then(|rows| rows.get(&plan.source));
                let before = old.map(Address::of);
                let legacy = engine.video.contains_key(&key);
                let others =
                    sources.map_or(0, Map::len) - usize::from(old.is_some()) + usize::from(legacy);
                let after = cursor;
                if let Some(input) = &mut cursor {
                    if legacy {
                        return Err(format!("ID {id} {name} déjà attribué à VIDEO"));
                    }
                    if links.insert(key, input.universe).is_some() {
                        return Err("projecteur répété dans la sélection".into());
                    }
                    input.slot += width;
                }
                if before != after {
                    match (before, after) {
                        (None, Some(_)) => plan.added += 1,
                        (Some(_), None) => plan.removed += 1,
                        _ => plan.changed += 1,
                    }
                }
                plan.rows.push(Row {
                    key,
                    width,
                    output: f.universe,
                    before,
                    after,
                    others,
                });
            }
        }
        if !links.is_empty() {
            engine.validate_graph(Edit::Pixels(&plan.source, &links))?
        }
        Ok(plan)
    }

    fn apply(self, engine: &mut Engine) -> Result<()> {
        if self.same() == self.rows.len() {
            return Err("lot de pixels inchangé".into());
        }
        // All outputs, routes, dimensions and loops have already been
        // checked together. Never overwrite an unchanged live sample.
        let bus = &mut engine.bus;
        for row in self.rows {
            if row.before == row.after {
                continue;
            }
            if let Some(address) = row.after {
                bus.register(row.key, self.source.clone(), address.binding(row.width));
            } else if let Some(old) = row.before {
                let keys = bus.routes.get_mut(&row.key).expect("route vérifiée");
                keys.remove(&self.source);
                if keys.is_empty() {
                    bus.routes.remove(&row.key);
                }
                bus.forget_index(self.source.clone(), old.universe, row.key);
            }
        }
        Ok(())
    }

    fn page(&self, start: usize, tag: u64, args: &[&str]) -> Result<String> {
        if start % PAGE != 0 || start >= self.rows.len() {
            return Err("début de page invalide".into());
        }
        let mut text=format!("PIXELPLAN #{tag} start={start} total={} fixtures={} new={} changed={} same={} removed={} spec={}",self.rows.len(),self.devices,self.added,self.changed,self.same(),self.removed,args.join(","));
        for row in self.rows.iter().skip(start).take(PAGE) {
            let (id, name) = row.key;
            write!(
                text,
                " {id}@{name}@{}@{}@{}@{}@{}",
                row.output,
                row.width,
                Address::show(row.before),
                Address::show(row.after),
                row.others
            )
            .unwrap();
        }
        Ok(text)
    }
}

impl Engine {
    /// Dry-run only. Invoked on a revision-matched editor copy.
    pub fn pixel_plan(&self, start: usize, tag: u64, args: &[&str]) -> Result<String> {
        Plan::build(self, args)?.page(start, tag, args)
    }
    pub(in crate::engine) fn apply_pixels(&mut self, args: &[&str]) -> Result<String> {
        Plan::build(self, args)?.apply(self)?;
        Ok(format!("PIXELS {}", args.join(" ")))
    }
}
