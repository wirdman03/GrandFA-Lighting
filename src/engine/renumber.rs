//! Order-preserving cue renumbering. The journal owner prepares an exact
//! before/after table and the two potentially large reference indexes.
//! No raw operator command dispatches this edit directly.
use super::*;
use std::fmt::Write;

const MAX_ROWS: usize = 128;
const STALE: &str = "liste de cues modifiée, refaire l’aperçu";

#[derive(Clone, Copy)]
struct Spec {
    sid: u16,
    first: CueNumber,
    last: CueNumber,
    start: CueNumber,
    step: CueNumber,
}

impl Spec {
    fn parse(args: &[&str]) -> Result<Self> {
        let [sid, first, last, start, step] = args else {
            return Err("séquence, première, dernière, départ et pas attendus".into());
        };
        let sequence = id(sid)?;
        if *sid != sequence.to_string() {
            return Err("numéro de séquence non canonique".into());
        }
        Ok(Self {
            sid: sequence,
            first: CueNumber::canonical(first)?,
            last: CueNumber::canonical(last)?,
            start: CueNumber::canonical(start)?,
            step: CueNumber::canonical(step)?,
        })
    }

    // O(log n + k), including revalidation on the renderer. A range always
    // means existing entries in their actual order, not an integer loop.
    fn scan(self, engine: &Engine, mut visit: impl FnMut(Row) -> Result<()>) -> Result<usize> {
        let cues = &engine
            .mixer
            .sequences
            .get(&self.sid)
            .ok_or("séquence absente")?
            .cues;
        if self.first > self.last {
            return Err("ordre des bornes inversé".into());
        }
        if !cues.contains_key(&self.first) || !cues.contains_key(&self.last) {
            return Err("première ou dernière cue absente".into());
        }
        if cues
            .range(..self.first)
            .next_back()
            .is_some_and(|(&n, _)| self.start <= n)
        {
            return Err("départ sur ou avant la cue précédente, ordre impossible".into());
        }
        let mut previous: Option<CueNumber> = None;
        let mut shifted = 0;
        let mut changed = false;
        for (index, (&before, cue)) in cues.range(self.first..).enumerate() {
            if before > self.last {
                if previous.is_some_and(|n| n < before) {
                    break;
                }
                shifted += 1;
            }
            if index >= MAX_ROWS {
                return Err(
                    "plus de 128 cues, décalages compris, réduire la plage ou le pas".into(),
                );
            }
            let after = match previous {
                None => self.start,
                Some(n) => CueNumber::from_thousandths(
                    n.thousandths()
                        .checked_add(self.step.thousandths())
                        .ok_or("dépassement de numéro de cue")?,
                )
                .map_err(|_| "le pas ou le décalage produit un numéro de cue hors limites")?,
            };
            visit(Row {
                before,
                after,
                identity: cue.identity,
            })?;
            changed |= before != after;
            previous = Some(after);
        }
        if !changed {
            return Err("aucun numéro ne changerait".into());
        }
        Ok(shifted)
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct Row {
    before: CueNumber,
    after: CueNumber,
    identity: u64,
}

pub struct RenumberPlan {
    spec: Spec,
    rows: Vec<Row>,
    shifted: usize,
}

impl RenumberPlan {
    pub fn sequence(&self) -> u16 {
        self.spec.sid
    }
    pub fn count(&self) -> usize {
        self.rows.len()
    }
    pub fn shifted(&self) -> usize {
        self.shifted
    }

    /// A macro stores a literal cue number, not the cue identity. Report both
    /// a vacated/reused address and an address occupied for the first time.
    /// Use the engine's own legacy grammar (including implicit sequence one).
    pub fn affected_literal(&self, raw: &str) -> Option<CueNumber> {
        let (sequence, number) = address(raw).ok()?;
        if sequence != self.spec.sid {
            return None;
        }
        let changed = match self.rows.binary_search_by_key(&number, |row| row.before) {
            Ok(i) => self.rows[i].after != number,
            Err(_) => self
                .rows
                .binary_search_by_key(&number, |row| row.after)
                .is_ok(),
        };
        changed.then_some(number)
    }

    pub fn arguments(&self) -> String {
        let Spec {
            sid,
            first,
            last,
            start,
            step,
        } = self.spec;
        format!("{sid} {first} {last} {start} {step}")
    }

    fn append_rows(&self, out: &mut String) {
        for &Row {
            before,
            after,
            identity,
        } in &self.rows
        {
            write!(out, " {before}@{after}@{identity}").unwrap();
        }
    }

    /// Only public numbers and sequence-local identities. Never include
    /// labels, attributes, remote endpoints or authorization tokens.
    pub fn report(&self) -> String {
        let Spec {
            sid,
            first,
            last,
            start,
            step,
        } = self.spec;
        let mut out = format!(
            "seq={sid} first={first} last={last} start={start} step={step} count={} shifted={}",
            self.count(),
            self.shifted
        );
        self.append_rows(&mut out);
        out
    }

    /// Retain the reviewed destinations and identities, not just the rule.
    /// A future change to the algorithm must not silently move other cues.
    pub fn record(&self) -> String {
        let mut out = format!("RENUMBER {}", self.arguments());
        self.append_rows(&mut out);
        out
    }

    fn target(&self, old: CueNumber) -> CueNumber {
        self.rows
            .binary_search_by_key(&old, |r| r.before)
            .map_or(old, |i| self.rows[i].after)
    }

    fn verify(&self, engine: &Engine) -> Result<()> {
        let mut expected = self.rows.iter();
        let shifted = self.spec.scan(engine, |row| {
            if expected.next() != Some(&row) {
                return Err(STALE.into());
            }
            Ok(())
        })?;
        if shifted != self.shifted || expected.next().is_some() {
            return Err(STALE.into());
        }
        Ok(())
    }
}

/// Produced from the journal owner's reconstruction of the same revision.
/// Swapped-out data returns to that owner instead of dropping on the renderer.
pub struct RenumberStage {
    plan: RenumberPlan,
    desk: executor::Desk,
    timeline: crate::timecode::Timeline,
    bindings: Vec<maps::Bindings>,
    scratch: Vec<(CueNumber, Cue)>,
    used: bool,
}

impl Engine {
    pub fn renumber_plan(&self, args: &[&str]) -> Result<RenumberPlan> {
        let spec = Spec::parse(args)?;
        let mut rows = Vec::new();
        let shifted = spec.scan(self, |row| {
            rows.push(row);
            Ok(())
        })?;
        Ok(RenumberPlan {
            spec,
            rows,
            shifted,
        })
    }

    fn renumber_indexes(&mut self, plan: &RenumberPlan) {
        let sid = plan.sequence();
        self.desk.remap_cues(sid, |n| plan.target(n));
        self.timeline.remap_cues(sid, |n| plan.target(n));
    }

    /// Move original records together, never through a temporary cue number.
    /// All destinations are known to be distinct and free after removal.
    fn move_records(
        &mut self,
        plan: &RenumberPlan,
        scratch: &mut Vec<(CueNumber, Cue)>,
        mut renew: impl FnMut(usize, &mut Cue),
    ) {
        let sid = plan.sequence();
        let seq = self.mixer.sequences.get_mut(&sid).unwrap();
        for (i, row) in plan.rows.iter().enumerate() {
            if row.before != row.after {
                let mut cue = seq.cues.remove(&row.before).unwrap();
                renew(i, &mut cue);
                scratch.push((row.after, cue));
            }
        }
        for (after, cue) in scratch.drain(..) {
            let previous = seq.cues.insert(after, cue);
            debug_assert!(previous.is_none());
        }
        // No GO, seek, mixer reevaluation, launch receipt or stamp advance.
        if let Some(play) = &mut seq.live {
            play.cue = plan.target(play.cue);
        }
        self.remote.remap_cues(sid, |n| plan.target(n));
    }

    /// Consume a *cold* candidate of the reviewed revision on the editor.
    pub fn prepare_renumber(mut self, plan: RenumberPlan) -> Result<RenumberStage> {
        plan.verify(&self)?;
        self.renumber_indexes(&plan);
        let seq = &self.mixer.sequences[&plan.sequence()];
        let bindings = plan
            .rows
            .iter()
            .map(|row| {
                let mut fresh = seq.cues[&row.before].bindings.clone();
                fresh.renew();
                fresh
            })
            .collect();
        Ok(RenumberStage {
            scratch: Vec::with_capacity(plan.count()),
            plan,
            desk: self.desk,
            timeline: self.timeline,
            bindings,
            used: false,
        })
    }

    /// Only the single journal owner may publish a candidate. In addition
    /// to its revision fence, recheck each source, its identity, the ordered
    /// interval and collision propagation before changing the first key.
    pub fn install_renumber(
        &mut self,
        stage: &mut RenumberStage,
        valid: impl FnOnce() -> bool,
    ) -> Result<()> {
        if stage.used {
            return Err("renumérotation déjà consommée".into());
        }
        stage.used = true;
        let plan = &stage.plan;
        plan.verify(self)?;
        let sid = plan.sequence();
        if self.desk.assignment_count() != stage.desk.assignment_count()
            || self.timeline.marker_count(sid) != stage.timeline.marker_count(sid)
        {
            return Err("affectations ou frise modifiées".into());
        }
        if !valid() {
            return Err("aperçu de renumérotation expiré".into());
        }
        self.desk.swap_assignments(&mut stage.desk);
        self.timeline
            .swap_markers(sid, &mut stage.timeline, |n| plan.target(n));
        self.move_records(plan, &mut stage.scratch, |i, cue| {
            std::mem::swap(&mut cue.bindings, &mut stage.bindings[i]);
        });
        Ok(())
    }

    /// Only canonical journal replay reaches this private operation.
    pub(crate) fn replay_renumber(&mut self, line: &str) -> Result<String> {
        if line.len() > 8192 || !line.is_ascii() {
            return Err("renumérotation trop longue ou invalide".into());
        }
        let args = line.split(' ').skip(1).take(5).collect::<Vec<_>>();
        let plan = self.renumber_plan(&args)?;
        let expected = plan.record();
        if line != expected {
            return Err("plan de renumérotation non canonique ou différent".into());
        }
        self.renumber_indexes(&plan);
        // A cold replay has no runtime OSC admissions.
        self.move_records(&plan, &mut Vec::with_capacity(plan.count()), |_, _| {});
        Ok(expected)
    }
}

#[test]
fn maximum_width_proof_fits_and_has_no_identity_alias() {
    let mut e = Engine::default();
    let seq = e.mixer.sequences.entry(65535).or_default();
    seq.next_identity = u64::MAX - MAX_ROWS as u64;
    // Use eight-character, non-round addresses and 20-digit identities.
    for index in 0..MAX_ROWS as u32 {
        let old = CueNumber::from_thousandths(9_999_001 + index * 5).unwrap();
        seq.insert_cue(old, Cue::default()).unwrap();
    }
    let plan = e
        .renumber_plan(&["65535", "9999.001", "9999.636", "9999.002", "0.005"])
        .unwrap();
    let max = u64::MAX;
    let line = format!(
        "OK RENUMPLAN #{max} revision={} ticket={max} {}\r\n",
        max - 1,
        plan.report()
    );
    assert_eq!(plan.count(), 128);
    assert_eq!(line.matches('@').count(), 256);
    assert!(line.ends_with(&format!("9999.636@9999.637@{max}\r\n")));
    assert!(line.len() < 8192 && plan.record().len() < 8192);
    eprintln!(
        "128 addresses and max identities, response {} bytes with CRLF, record {} bytes",
        line.len(),
        plan.record().len()
    );
}
