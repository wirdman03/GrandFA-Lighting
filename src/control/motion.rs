//! An original PAN/TILT path is two ordinary coordinated patterns. No
//! special playback path, file object or transport is needed after publishing.
use super::{Editor, Reply, Session};

struct Axis<'a> {
    id: u16,
    relative: bool,
    period: u32,
    phase: u16,
    spread: u16,
    clock: &'a str,
    definition: String,
}
fn decimal<T: std::str::FromStr>(raw: &str) -> Result<T, String> {
    if raw.is_empty() || raw.len() > 20 || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err("entier non signé attendu".into());
    }
    raw.parse().map_err(|_| "entier hors limites".into())
}

fn sine_period(motion: &str, steps: &[&str]) -> Result<u32, String> {
    if steps.len() != 2 && !(motion == "TILT" && steps.len() == 4) {
        return Err(format!("nombre de pas {motion} incorrect"));
    }
    let mut duration = None;
    for step in steps {
        let mut pieces = step.split(':');
        let (Some(_), Some("0"), Some(fade), Some("SINE"), None) = (
            pieces.next(),
            pieces.next(),
            pieces.next(),
            pieces.next(),
            pieces.next(),
        ) else {
            return Err(format!(
                "pas {motion} sans maintien et courbe SINE attendus"
            ));
        };
        let t = decimal::<u32>(fade)?;
        if t == 0 || duration.replace(t).is_some_and(|old| old != t) {
            return Err("les fondus de chaque axe doivent être égaux et positifs".into());
        }
    }
    duration
        .and_then(|t| t.checked_mul(steps.len() as u32))
        .ok_or_else(|| "période hors limites".into())
}

fn axis<'a>(
    motion: &str,
    words: &[&str],
    cycle: &'a str,
    points: Option<u32>,
) -> Result<Axis<'a>, String> {
    let ["PATTERN", n, fields @ ..] = words else {
        return Err("définition de motif attendue".into());
    };
    let id = decimal::<u16>(n)?;
    if id == 0 {
        return Err(format!("numéro du motif {motion} incorrect"));
    }
    let relative = fields.first() == Some(&"REL");
    let steps = if relative { &fields[1..] } else { fields };
    let period = match points {
        Some(period) => period,
        None => sine_period(motion, steps)?,
    };
    let parts = cycle.split_ascii_whitespace().collect::<Vec<_>>();
    let ["CYCLE", attr, target, phase, spread, clock, tail @ ..] = parts.as_slice() else {
        return Err("affectation de cycle absente".into());
    };
    if *attr != motion
        || decimal::<u16>(target)? != id
        || !matches!((relative, tail), (false, []) | (true, ["REL"]))
    {
        return Err(format!("affectation {motion} incohérente"));
    }
    let spread = decimal::<u16>(spread)?;
    let phase = decimal::<u16>(phase)?;
    if phase >= 360 || spread >= 360 {
        return Err("phase et écart entre 0 et 359 degrés".into());
    }
    Ok(Axis {
        id,
        relative,
        period,
        phase,
        spread,
        clock,
        definition: format!("STEPS {id} {}", fields.join(" ")),
    })
}

fn parse(body: &str) -> Result<[Axis<'_>; 2], String> {
    let path = body.strip_prefix("POINTS ");
    let body = path.unwrap_or(body);
    if body.len() > 4096 || !body.is_ascii() || body.bytes().any(|b| b.is_ascii_control()) {
        return Err("trajectoire illisible ou trop longue".into());
    }
    let mut statements = body.split(';');
    let (Some(p), Some(t), Some(a), Some(b), None) = (
        statements.next(),
        statements.next(),
        statements.next(),
        statements.next(),
        statements.next(),
    ) else {
        return Err("deux motifs puis deux affectations attendus".into());
    };
    let pan_words = p.split_ascii_whitespace().collect::<Vec<_>>();
    let tilt_words = t.split_ascii_whitespace().collect::<Vec<_>>();
    let points = if path.is_some() {
        let fields = |words: &[&str]| words.len() >= 2 && words[0] == "PATTERN";
        if !fields(&pan_words) || !fields(&tilt_words) {
            return Err("deux définitions de motif attendues".into());
        }
        Some(lanterne::actions::motion_point_period(
            &pan_words[2..],
            &tilt_words[2..],
        )?)
    } else {
        None
    };
    let pan = axis("PAN", &pan_words, a, points)?;
    let tilt = axis("TILT", &tilt_words, b, points)?;
    if points.is_some() && pan.phase != tilt.phase {
        return Err("phase commune requise pour les points PAN et TILT".into());
    }
    if pan.id == tilt.id
        || pan.relative != tilt.relative
        || pan.period != tilt.period
        || pan.spread != tilt.spread
        || pan.clock != tilt.clock
    {
        return Err(
            "motifs distincts, même période, même écart, même couche et même horloge requis".into(),
        );
    }
    Ok([pan, tilt])
}

impl Editor {
    pub(super) fn edit_motion(&mut self, revision: &str, request: &str) -> Reply {
        let (tag, body) = request
            .trim_start()
            .split_once(' ')
            .ok_or("MOTION requête incomplète")?;
        let tag = decimal::<u32>(tag).map_err(|_| "MOTION numéro de requête incorrect")?;
        let previous = self.revision;
        let result = (|| -> Reply {
            if previous == u64::MAX || decimal::<u64>(revision)? != previous {
                return Err("révision périmée, relire les deux motifs".into());
            }
            let axes = parse(body)?;
            let body = body.strip_prefix("POINTS ").unwrap_or(body);
            let mut next = Session::decode(&self.journal.encode())?;
            if next.engine.apply("ACTIONSTATE", 0)?.starts_with("blind=1 ") {
                for a in &axes {
                    let existing = next.engine.apply(&format!("STEPS {}", a.id), 0);
                    if existing.is_ok_and(|line| line != a.definition) {
                        return Err(format!(
                            "motif {} partagé, choisir un numéro libre en aveugle",
                            a.id
                        ));
                    }
                }
            }
            // Session verifies the pattern levels, clock, selected fixtures
            // and both commands on the unpublished engine before the swap.
            let (next, _) = next.stage_action(&format!("BATCH {body}"))?;
            self.replace(next, true)?;
            Ok(format!(
                "MOTION #{tag} pan={} tilt={} revision={}",
                axes[0].id, axes[1].id, self.revision
            ))
        })()
        .map_err(|why| format!("MOTION #{tag} {why}"))?;
        self.after_edit("BATCH", previous, result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const PAIR:&str="PATTERN 1 40000:0:250:SINE 10000:0:250:SINE ; PATTERN 2 24000:0:125:SINE 12000:0:125:SINE 24000:0:125:SINE 12000:0:125:SINE ; CYCLE PAN 1 0 90 SYNC3 ; CYCLE TILT 2 45 90 SYNC3";
    const FREEHAND: &str = "POINTS PATTERN 9 0:1:20 500:1:20:IN 600:7:0 ; PATTERN 10 2:1:20:LIN 9:1:20:IN 8:7:0 ; CYCLE PAN 9 4 0 FREE ; CYCLE TILT 10 4 0 FREE";

    #[test]
    fn explicit_freehand_pairs_share_every_ramp_phase_and_boundary() {
        let pair = parse(FREEHAND).unwrap();
        assert_eq!([pair[0].period, pair[1].period], [49, 49]);
        assert!(parse(FREEHAND.strip_prefix("POINTS ").unwrap()).is_err());
        for (from, to) in [
            ("POINTS ", "POINTS POINTS "),
            ("PATTERN 10", "PATTERN 9"),
            ("2:1:20:LIN", "2:0:21:LIN"),
            ("2:1:20:LIN", "2:1:20:SINE"),
            ("9:1:20:IN", "9:1:20:OUT"),
            ("9:1:20:IN", "9:1:20"),
            ("8:7:0", "8:7:0 2:1:2"),
            ("8:7:0", "8:0:0"),
            ("8:7:0", "8:4294967290:10"),
            ("8:7:0", "65536:7:0"),
            ("PATTERN 10", "PATTERN 10 REL"),
            ("TILT 10 4", "TILT 10 5"),
            ("TILT 10 4", "TILT 9 4"),
            ("TILT 10 4 0 FREE", "TILT 10 4 0 TC"),
            ("TILT 10 4 0 FREE", "TILT 10 4 0 FREE ; GO 1"),
        ] {
            assert!(parse(&FREEHAND.replace(from, to)).is_err(), "{to}");
        }
    }

    #[test]
    fn freehand_bounds_count_both_axes_but_not_the_protocol_envelope() {
        let body = |n| {
            let steps = vec!["-65535:1:2:EASE"; n].join(" ");
            format!("POINTS PATTERN 1 REL {steps} ; PATTERN 2 REL {steps} ; CYCLE PAN 1 0 23 SYNC16 REL ; CYCLE TILT 2 0 23 SYNC16 REL")
        };
        assert_eq!(parse(&body(64)).unwrap()[0].period, 192);
        for n in [0, 1, 65] {
            assert!(parse(&body(n)).is_err());
        }
        let value = body(64);
        let exact = format!("{value:width$}", width = 4096 + "POINTS ".len());
        assert!(parse(&exact).is_ok());
        assert!(parse(&format!("{exact} ")).is_err());
        assert!(parse(&body(2).replace("-65535", "-65536")).is_err());
    }

    #[test]
    fn four_targeted_steps_only() {
        assert_eq!(parse(PAIR).unwrap()[1].period, 500);
        for (from, to) in [
            ("125", "126"),
            ("SINE", "LIN"),
            ("40000:0:250", "40000:1:249"),
            ("PAN 1", "PAN 2"),
            ("TILT", "DIM"),
            ("45 90", "45 91"),
            ("45 90 SYNC3", "45 90 TC"),
            ("45 90", "360 90"),
            ("90 SYNC3", "360 SYNC3"),
            ("PATTERN 2", "PATTERN 1"),
            ("PATTERN 1", "PATTERN 1 REL"),
            ("PATTERN 1", "PATTERN 1 ; SAVE"),
            ("PAN 1", "PAN 1\n"),
            ("125", "4294967295"),
        ] {
            assert!(parse(&PAIR.replace(from, to)).is_err(), "{to}");
        }
        assert!(parse(&format!("{PAIR} ; GO 1")).is_err());
        assert!(parse(&" ".repeat(4097)).is_err());
    }
}
