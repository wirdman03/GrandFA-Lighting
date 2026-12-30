//! Runtime-only status for the current direct selection. This is never
//! registered as a show edit, a device assignment or a network permission.
use super::*;

#[derive(Default)]
struct Counts {
    absent: usize,
    armed: usize,
    live: usize,
    hold: usize,
    returning: usize,
    timeout: usize,
    end: usize,
    clock: usize,
}

#[derive(PartialEq, Eq)]
struct Loss {
    key: Key,
    route: Address,
    sample: Sample,
}

/// A bounded proof of exactly which samples have finished their return.
/// The controller also pins a one-shot ticket and the journal revision.
pub struct PixelSignal {
    spec: String,
    source: Source,
    at: u64,
    fixtures: usize,
    total: usize,
    counts: Counts,
    lost: Vec<Loss>,
}

impl PixelSignal {
    pub fn eligible(&self) -> bool {
        !self.lost.is_empty() && self.counts.clock == 0
    }

    pub fn report(&self, tag: u64, ticket: u64, revision: u64) -> String {
        let c = &self.counts;
        format!(
            "PIXELSIGNAL #{tag} spec={} fixtures={} total={} absent={} armed={} live={} hold={} returning={} timeout={} end={} clock={} ticket={ticket} revision={revision}",
            self.spec, self.fixtures, self.total, c.absent, c.armed, c.live, c.hold,
            c.returning, c.timeout, c.end, c.clock
        )
    }
}

impl Engine {
    pub fn pixel_signal(&self, args: &[&str], now: u64) -> Result<PixelSignal> {
        let [protocol, source, attrs] = args else {
            return Err("protocole, source et attributs attendus".into());
        };
        if args.iter().any(|s| s.len() > 64)
            || self.blind
            || !(1..=DEVICES).contains(&self.selection.len())
        {
            return Err("sélection directe de 1 à 1024 appareils requise".into());
        }
        let spec = Spec::parse(&["DROP", protocol, source, "ORDER", attrs])?;
        let mut counts = Counts::default();
        let mut lost = Vec::new();
        for &id in &self.selection {
            for &name in &spec.attrs {
                let key = (id, name);
                let Some(route) = self
                    .bus
                    .routes
                    .get(&key)
                    .and_then(|sources| sources.get(&spec.source))
                else {
                    counts.absent += 1;
                    continue;
                };
                match route.phase(now) {
                    Phase::Armed => counts.armed += 1,
                    Phase::Live => counts.live += 1,
                    Phase::Hold => counts.hold += 1,
                    Phase::Return(..) => counts.returning += 1,
                    Phase::Clock => counts.clock += 1,
                    Phase::Lost(reason) => {
                        if reason == "END" {
                            counts.end += 1;
                        } else {
                            counts.timeout += 1;
                        }
                        lost.push(Loss {
                            key,
                            route: Address::of(route),
                            sample: route.last.ok_or("échantillon de perte absent")?,
                        });
                    }
                }
            }
        }
        Ok(PixelSignal {
            spec: args.join(","),
            source: spec.source,
            at: now,
            fixtures: self.selection.len(),
            total: self.selection.len() * spec.attrs.len(),
            counts,
            lost,
        })
    }

    pub fn reset_pixels(&mut self, review: &PixelSignal, args: &[&str], now: u64) -> Result<usize> {
        if !review.eligible() || now < review.at || now - review.at >= 15_000 {
            return Err("lecture du signal expirée ou sans perte à réarmer".into());
        }
        let current = self.pixel_signal(args, now)?;
        if !current.eligible()
            || review.spec != current.spec
            || review.fixtures != current.fixtures
            || review.lost != current.lost
        {
            return Err("ensemble des pertes modifié, relire le signal".into());
        }
        // No intervening receive, clock tick or operator command. Each key
        // came from this exact table in the preceding immutable pass.
        for loss in &current.lost {
            if let Some(route) = self
                .bus
                .routes
                .get_mut(&loss.key)
                .and_then(|sources| sources.get_mut(&current.source))
            {
                route.rearm();
            }
        }
        Ok(current.lost.len())
    }
}
