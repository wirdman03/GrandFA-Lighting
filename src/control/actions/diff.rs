//! Two isolated projections, never a request to the render thread.
//! Neither the resolved steps nor cue labels are part of the reply.
use super::{number, Journal, Plan, Reply, Session};
use lanterne::{actions, engine::maps::location};
use std::fmt::Write;

struct Sample<'a> {
    universe: u16,
    ms: u32,
    target: &'a str,
    cue: Option<lanterne::engine::CueAddress>,
}

impl Sample<'_> {
    fn frame(&self, copy: &mut Session) -> Reply {
        if !copy.engine.has_universe(self.universe) {
            return Err("univers absent du patch".into());
        }
        if let Some((seq, n)) = self.cue {
            if !copy.engine.has_cue_exact(seq, n) {
                return Ok("-".to_owned());
            }
            // PREVIEW performs BLIND OFF, CLEAR, GO at t=0 and a single
            // frame sample. It does not advance FOLLOW or the timeline.
            let response = actions::preview(copy, self.target, u64::from(self.ms), self.universe)
                .map_err(|_| "aperçu de cue indisponible")?;
            return response
                .rsplit_once(' ')
                .map(|(_, data)| data)
                .filter(|data| data.len() == 1024 && data.bytes().all(|c| c.is_ascii_hexdigit()))
                .map(str::to_owned)
                .ok_or_else(|| "trame de cue incorrecte".into());
        }
        // The blind workspace is intentionally not swapped into the direct
        // programmer. Keep master, inhibitors, home values and corrections.
        let frames = copy.engine.frames(u64::from(self.ms));
        let data = frames
            .get(&self.universe)
            .ok_or("univers absent du patch")?;
        let mut result = String::with_capacity(1024);
        for byte in data {
            write!(result, "{byte:02X}").unwrap();
        }
        Ok(result)
    }
}

pub(super) fn compare(journal: &Journal, revision: u64, tag: u64, request: &str) -> Reply {
    let mut args = request.splitn(4, ' ');
    let u = args.next().unwrap_or_default();
    let t = args.next().unwrap_or_default();
    let target = args.next().unwrap_or_default();
    let operation = args
        .next()
        .ok_or("univers, temps, cible et action attendus")?;
    let universe = number::<u16>(u)?;
    let ms = number::<u32>(t)?;
    if universe == 0 || universe.to_string() != u || ms.to_string() != t {
        return Err("univers ou temps incorrect".into());
    }
    let cue = if target == "PROGRAMMER" {
        None
    } else {
        Some(location(target).map_err(|_| "cible PROGRAMMER ou séquence:cue attendue")?)
    };
    let sample = Sample {
        universe,
        ms,
        target,
        cue,
    };
    if !operation.starts_with("RUN ") && !operation.starts_with("BATCH ") {
        return Err("comparaison réservée à RUN et BATCH".into());
    }
    let plan = Plan::parse(journal, operation)?;
    if plan.op == "RUN" && operation != format!("RUN {}", plan.id) {
        return Err("numéro de macro non canonique".into());
    }
    let data = journal.encode();
    let copy = || Session::decode(&data).map_err(|_| "copie de travail indisponible");
    let (blind, before) = {
        let mut before = copy()?;
        let state = before
            .engine
            .apply("ACTIONSTATE", 0)
            .map_err(|_| "programmeur indisponible")?;
        let blind = match state.split_whitespace().next() {
            Some("blind=1") => 1,
            Some("blind=0") => 0,
            _ => return Err("état du programmeur inconnu".into()),
        };
        (blind, sample.frame(&mut before)?)
    };
    let mut after = copy()?;
    actions::batch(&mut after.engine, &plan.body)
        .map_err(|_| "action refusée, vérifier avec ACTIONCHECK")?;
    let after = sample.frame(&mut after)?;
    let changed = match (before.as_str(), after.as_str()) {
        ("-", "-") => return Err("cue absente avant et après".into()),
        ("-", _) | (_, "-") => "-".to_owned(),
        _ => before
            .as_bytes()
            .chunks_exact(2)
            .zip(after.as_bytes().chunks_exact(2))
            .filter(|(a, b)| a != b)
            .count()
            .to_string(),
    };
    Ok(format!("ACTIONDIFF #{tag} op={} id={} steps={} universe={universe} ms={ms} target={target} blind={blind} changed={changed} before={before} after={after} revision={revision}",
        plan.op,plan.id,plan.body.split(';').count()))
}

#[cfg(test)]
mod tests;
