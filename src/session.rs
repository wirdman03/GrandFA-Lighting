use crate::engine::Engine;
pub use crate::storage::save;
use std::path::Path;
type Result<T> = std::result::Result<T, String>;

/// Owned by the command worker, never traversed on the rendering thread.
#[derive(Default)]
pub struct Journal {
    history: Vec<String>,
    macros: std::collections::BTreeMap<u16, String>,
    redo: Vec<String>,
}
/// Commands of an adjacent revision and its redo stack, detached from the
/// editor. The replay never inherits a live device, clock or network reader.
pub struct HistoryReplay {
    past: Vec<String>,
    future: Vec<String>,
}

impl HistoryReplay {
    /// Stop between two commands if the owning editor abandons this preview.
    pub fn build(self, keep: impl FnMut() -> bool) -> Result<Session> {
        let mut next = Session::replay(self.past, keep)?;
        next.journal.redo = self.future;
        Ok(next)
    }
}

#[derive(Default)]
pub struct Session {
    pub engine: Engine,
    pub journal: Journal,
}
pub fn persistent(line: &str) -> bool {
    let mut tokens = line.split_whitespace();
    match tokens.next() {
        Some("TC") => return matches!(tokens.next(), Some("ADD" | "DELETE" | "LEVEL")),
        Some("REMOTE") => return matches!(tokens.next(), Some("BIND" | "UNBIND" | "EDIT")),
        _ => (),
    }
    !matches!(
        line.split_whitespace().next(),
        Some(
            "OUTPUT"
                | "OVERRIDE"
                | "BRIDGE"
                | "NET"
                | "SOCKET"
                | "MIDI"
                | "MCLOCK"
                | "MTCOUT"
                | "LTC"
                | "COLLAB"
                | "TCVIEW"
                | "TCEDIT"
                | "HISTORY"
                | "RENUMPLAN"
                | "RENUMEDIT"
                | "LIVESAVE"
                | "ACTIONVIEW"
                | "ACTIONSTATE"
                | "ACTIONCHECK"
                | "ACTIONDIFF"
                | "MCPLAN"
                | "MCCHANGE"
                | "MCVIEW"
                | "MCLIVE"
                | "MAPVIEW"
                | "USB"
                | "ROUTES"
                | "ROUTEREARM"
                | "STEPS"
                | "PATTERNVIEW"
                | "PALETTEVIEW"
                | "PIXELEDIT"
                | "PIXELPLAN"
                | "PIXELSIGNAL"
                | "PIXELRESET"
                | "PALCHANGE"
                | "POOLVIEW"
                | "POOLPLAN"
                | "POOLTOUCH"
                | "POOLSTORE"
                | "POOLCHANGE"
                | "RECOVERY"
                | "FILECHECK"
                | "FILEAPPLY"
                | "HOLDSEQ"
                | "HOLDVIEW"
                | "RATESEQ"
                | "RATEVIEW"
                | "DESKVIEW"
                | "SURFACE"
                | "SURFLAYER"
                | "PTIMEVIEW"
                | "PPHASEVIEW"
                | "PSPEEDVIEW"
                | "PMEASUREVIEW"
                | "PSTEPVIEW"
                | "PCSTEPVIEW"
                | "ATVIEW"
                | "PROGCLOCK"
                | "TIMEVIEW"
                | "TIMEEDIT"
                | "SHEET"
                | "LOADCUE"
                | "TRACKVIEW"
                | "GRIDVIEW"
                | "PRESETS"
                | "PRESETPAGE"
                | "PRESETPLAN"
                | "REFS"
                | "REFPLAN"
                | "PROGRAMMER"
                | "DETAILS"
                | "PARTS"
                | "PLAYTRACK"
                | "ROUTEMIX"
                | "MIXVIEW"
                | "RECIPES"
                | "COOKCHECK"
                | "COOKPAGE"
                | "COOKPROOF"
                | "COOKPLAN"
                | "COOKMERGE"
                | "GROUPS"
                | "GROUPPAGE"
                | "FAST"
                | "FASTVIEW"
                | "FASTEXEC"
                | "NEXT"
                | "BACK"
                | "WING"
                | "PLAYBACKS"
                | "ASSIGNLIST"
                | "AIGROUPS"
                | "AIFIXTURE"
                | "AICONTROL"
                | "AISEQ"
                | "AICUES"
                | "RIG"
                | "UNIVERSES"
                | "PERSONALITY"
                | "INSPECT"
                | "CALIBRATION"
                | "CALIBPLAN"
                | "CALIBCOPY"
                | "POSES"
                | "SCENEGET"
                | "SCENEPART"
                | "PATCHVIEW"
                | "DISCOVER"
                | "STATS"
                | "MM"
                | "FEED"
                | "EXEC"
                | "PAGE"
                | "RELEASE"
                | "TRACE"
                | "INPUT"
                | "OSC"
                | "REARM"
                | "GO"
                | "STOP"
                | "STATUS"
                | "UNDO"
                | "REDO"
        )
    )
}
impl Journal {
    pub fn macros(&self) -> &std::collections::BTreeMap<u16, String> {
        &self.macros
    }
    pub fn list_macros(&self) -> String {
        format!("MACROS {:?}", self.macros.keys())
    }
    pub fn record(&mut self, answer: String) {
        self.history.push(answer);
        self.redo.clear();
    }
    pub fn counts(&self) -> (usize, usize) {
        (self.history.len(), self.redo.len())
    }

    /// A reverse chronological page, nearest operation first. Never return
    /// command bodies, user labels, addresses, port keys or parameter values.
    pub fn steps(&self, redo: bool, start: usize) -> Result<Vec<(&str, &str)>> {
        let stack = if redo { &self.redo } else { &self.history };
        if start > stack.len() {
            return Err("début de page hors historique".into());
        }
        let mut page = Vec::with_capacity(64);
        for op in stack[..stack.len() - start].iter().rev().take(64) {
            let mut fields = op.split_ascii_whitespace();
            let verb = fields.next().unwrap_or("-");
            let target = match verb {
                "PATCH" | "REPATCH" | "GROUP" | "STOREGROUP" | "USE" | "PRESET" | "UNPRESET"
                | "PATTERN" | "PALETTE" | "APPLYPALETTE" | "UNPALETTE" | "SPEED" | "STORE"
                | "BLOCK" | "UPDATE" | "ONLY" | "TIME" | "UNTIME" | "PARTTIME" | "PARTSET"
                | "PARTDROP" | "LABEL" | "COPYCUE" | "MOVECUE" | "ROW" | "UNROW" | "FOLLOW"
                | "CUE_TIME" | "TRACKING" | "RECIPE" | "COOK" | "FADER" | "MODE" | "SOFT"
                | "PLAYGROUP" | "PLAYMASTER" | "PRIORITY" | "CALIBRATE" | "CURVE" | "HOME"
                | "CELL" | "ASSIGN" | "LINK" | "UNLINK" | "MACRO" | "UNMACRO" | "MAPSET"
                | "MAPDROP" | "MCSET" | "MCDROP" | "RENUMBER" | "CREATEGROUPS" | "COLORPRESET" => {
                    fields
                        .next()
                        .filter(|s| {
                            let valid = |n: &str| {
                                n.parse::<u16>().is_ok_and(|x| x != 0 && x.to_string() == n)
                            };
                            let cue = matches!(
                                verb,
                                "STORE"
                                    | "BLOCK"
                                    | "UPDATE"
                                    | "ONLY"
                                    | "TIME"
                                    | "UNTIME"
                                    | "PARTTIME"
                                    | "PARTSET"
                                    | "PARTDROP"
                                    | "COPYCUE"
                                    | "MOVECUE"
                                    | "ROW"
                                    | "UNROW"
                                    | "FOLLOW"
                                    | "CUE_TIME"
                                    | "RECIPE"
                                    | "COOK"
                                    | "LINK"
                                    | "UNLINK"
                                    | "MAPSET"
                                    | "MAPDROP"
                                    | "MCSET"
                                    | "MCDROP"
                            );
                            let number = |n: &str| {
                                if cue {
                                    crate::cue_number::CueNumber::canonical(n).is_ok()
                                } else {
                                    valid(n)
                                }
                            };
                            s.split_once(':')
                                .map_or_else(|| number(s), |(a, b)| valid(a) && number(b))
                        })
                        .unwrap_or("-")
                }
                "LIBMODE" | "FIXDELETE" | "POOLPHASER" | "POOLCYCLE" | "POOLEFFECT"
                | "POOLEFFRUN" => fields
                    .next()
                    .and_then(|row| row.split(':').next())
                    .filter(|s| {
                        s.parse::<u16>()
                            .is_ok_and(|v| v != 0 && v.to_string() == *s)
                    })
                    .unwrap_or("-"),
                "CREATEPRESETS" | "POOLCASE" => fields
                    .nth(1)
                    .filter(|s| {
                        s.parse::<u16>()
                            .is_ok_and(|x| x != 0 && x.to_string() == *s)
                    })
                    .unwrap_or("-"),
                _ => "-",
            };
            page.push((verb, target));
        }
        Ok(page)
    }
    /// Capture from this exact journal, once. Replay of an overwrite uses
    /// the existing checked PRESETLOT, never a sample from a later selection.
    pub fn stage_pool_color(&self, slot: u16, overwrite: bool) -> Result<Session> {
        let mut next = Session::replay(self.history.iter().cloned(), || true)?;
        let (record, implicit) = if overwrite {
            next.engine.pool_overwrite_record(slot)?
        } else {
            next.engine.capture_plan(slot)?
        };
        self.envelope(self.append_limit(&record, crate::storage::MAX_PLAIN_BYTES)?)?;
        next.execute(&record, 0)?;
        // Check implied zeros against volatile sources at publication.
        // This guard must never be replayed when opening a show.
        next.engine.stage_implicit_color(implicit);
        Ok(next)
    }

    /// A dry store persists the exact steps and optional name, not a draft
    /// pattern number, current selection or the value at the playhead.
    pub fn stage_pool_phaser(&self, slot: u16, body: &str) -> Result<Session> {
        if body.len() > 4096 {
            return Err("ordre Phaser trop long".into());
        }
        self.project_record(format!("POOLPHASER {slot} {body}"))
    }

    /// Keep the precise destination M in history. Replay must reproduce it,
    /// with the same selected fixtures, or refuse the entire candidate.
    pub fn stage_pool_cycle(&self, slot: u16) -> Result<Session> {
        let mut next = Session::replay(self.history.iter().cloned(), || true)?;
        // Same program-time write mask as an explicit PATTERN / CYCLE batch.
        next.engine.stage_program_writes();
        let pattern =
            next.engine
                .recall_pool_phaser(slot, next.journal.macros(), &mut Default::default())?;
        let record = format!("POOLCYCLE {slot} {pattern}");
        self.envelope(self.append_limit(&record, crate::storage::MAX_PLAIN_BYTES)?)?;
        next.journal.record(record);
        Ok(next)
    }

    /// Store only the self-contained recipe. This never auditions a card
    /// and does not reserve motifs for a hypothetical future selection.
    pub fn stage_pool_effect(&self, slot: u16, body: &str) -> Result<Session> {
        if body.len() > 4096 {
            return Err("description de l’effet trop longue".into());
        }
        self.project_record(format!("POOLEFFECT {slot} {body}"))
    }

    /// Resolve every target and M in one private candidate. One recall is
    /// a single journal operation, including the zeroed extra emitters.
    pub fn stage_effect_run(&self, slot: u16) -> Result<Session> {
        let mut next = Session::replay(self.history.iter().cloned(), || true)?;
        next.engine.stage_program_writes();
        let record =
            next.engine
                .recall_pool_effect(slot, next.journal.macros(), &mut Default::default())?;
        self.envelope(self.append_limit(&record, crate::storage::MAX_PLAIN_BYTES)?)?;
        next.journal.record(record);
        Ok(next)
    }

    /// Resolve the case menu only on a private replay of this journal.
    /// The caller must compare its revision again at the live boundary.
    pub fn stage_pool_change(&self, body: &str) -> Result<(Session, &'static str)> {
        if body.len() > 18 {
            return Err("opération de case trop longue".into());
        }
        let record = format!("POOLCASE {body}");
        // Check syntax before any replay. Project once with the new record
        // appended, without serializing a second full image of the journal.
        let verb = Engine::pool_operation(&record)?;
        Ok((self.project_record(record)?, verb))
    }

    /// Only the editor may publish this private candidate, after checking
    /// the revision, port authorizations and actual live playback state.
    pub fn stage_fixture_change(&self, record: &str) -> Result<Session> {
        // 1024 bytes of mode and at most 1318 bytes of L1 metadata.
        if record.len() > 2400
            || !record.is_ascii()
            || !matches!(record.split_once(' '), Some(("LIBMODE" | "FIXDELETE", row))
                    if !row.is_empty() && !row.bytes().any(|b| b.is_ascii_whitespace() || b == b';'))
        {
            return Err("une seule fiche ou un seul FID attendu".into());
        }
        self.project_record(record.to_owned())
    }

    fn project_record(&self, record: String) -> Result<Session> {
        self.envelope(self.append_limit(&record, crate::storage::MAX_PLAIN_BYTES)?)?;
        let pool_edit = matches!(
            record.split_once(' '),
            Some(("POOLCASE" | "POOLEFFECT" | "POOLPHASER", _))
        );
        let lines = self.history.iter().cloned().chain(std::iter::once(record));
        let mut next = Session::replay(lines, || true)?;
        if pool_edit {
            next.engine.stage_moment_transfer();
        }
        Ok(next)
    }

    pub fn prepare(&self, redo: bool) -> Result<Session> {
        self.prepare_steps(redo, 1)
    }
    pub fn prepare_steps(&self, redo: bool, count: usize) -> Result<Session> {
        self.replay_plan(redo, count)?.build(|| true)
    }
    pub fn replay_plan(&self, redo: bool, count: usize) -> Result<HistoryReplay> {
        if count == 0 {
            return Err("au moins une opération attendue".into());
        }
        let (past, future) = if redo {
            let split = self
                .redo
                .len()
                .checked_sub(count)
                .ok_or("rien à rétablir")?;
            let mut past = self.history.clone();
            past.extend(self.redo[split..].iter().rev().cloned());
            (past, self.redo[..split].to_vec())
        } else {
            let split = self
                .history
                .len()
                .checked_sub(count)
                .ok_or("historique vide")?;
            let mut future = self.redo.clone();
            future.extend(self.history[split..].iter().rev().cloned());
            (self.history[..split].to_vec(), future)
        };
        Ok(HistoryReplay { past, future })
    }
    fn envelope(&self, limit: usize) -> Result<(usize, String)> {
        // Count bytes, not characters. Account for every newline, including
        // that of the final count. The v2 header is reserved by the caller.
        let footer = format!("END {}\n", self.history.len());
        let base = "LANTERNE 1\n".len() + footer.len();
        let mut size = base;
        for line in &self.history {
            size = size
                .checked_add(line.len())
                .and_then(|n| n.checked_add(1))
                .filter(|&n| n <= limit)
                .ok_or(crate::storage::TOO_LARGE)?;
        }
        if size > limit {
            return Err(crate::storage::TOO_LARGE.into());
        }
        Ok((size, footer))
    }
    fn write_into(&self, mut out: String, footer: &str) -> String {
        out.push_str("LANTERNE 1\n");
        for line in &self.history {
            out.push_str(line);
            out.push('\n');
        }
        out.push_str(footer);
        out
    }
    fn encode_bounded(&self, limit: usize) -> Result<String> {
        let (bytes, footer) = self.envelope(limit)?;
        let mut out = String::new();
        out.try_reserve_exact(bytes)
            .map_err(|_| "mémoire insuffisante pour le journal")?;
        Ok(self.write_into(out, &footer))
    }
    /// For local saves, autosaves and any operation requiring a return point.
    pub fn encode_for_disk(&self) -> Result<String> {
        self.encode_bounded(crate::storage::MAX_PLAIN_BYTES)
    }
    /// Return the current image only if the subsequent one-record edit
    /// also fits. Reserve its newline and any new digit in the END counter.
    pub fn before_append_for_disk(&self, record: &str) -> Result<String> {
        self.before_append(record, crate::storage::MAX_PLAIN_BYTES)
    }
    /// Reconstruct only the committed history. Reserve room for the proposed
    /// journal record without applying it, serializing it or touching redo.
    pub fn project_before_append(
        &self,
        record: &str,
        keep: impl FnMut() -> bool,
    ) -> Result<Engine> {
        self.envelope(self.append_limit(record, crate::storage::MAX_PLAIN_BYTES)?)?;
        Ok(Session::replay(self.history.iter().cloned(), keep)?.engine)
    }
    fn before_append(&self, record: &str, limit: usize) -> Result<String> {
        self.encode_bounded(self.append_limit(record, limit)?)
    }
    fn append_limit(&self, record: &str, limit: usize) -> Result<usize> {
        let count = self.history.len();
        let next = count.checked_add(1).ok_or(crate::storage::TOO_LARGE)?;
        let extra = next.to_string().len() - count.to_string().len();
        limit
            .checked_sub(record.len())
            .and_then(|n| n.checked_sub(1 + extra))
            .ok_or_else(|| crate::storage::TOO_LARGE.to_owned())
    }
    pub fn encode(&self) -> String {
        let (bytes, footer) = self
            .envelope(usize::MAX)
            .expect("taille du journal en mémoire");
        self.write_into(String::with_capacity(bytes), &footer)
    }
}

impl Session {
    fn edit(&mut self, cmd: &str, now: u64) -> Result<String> {
        if let Some(raw) = cmd.strip_prefix("UNMACRO ") {
            let id: u16 = raw.trim().parse().map_err(|_| "numéro de macro invalide")?;
            self.journal.macros.remove(&id).ok_or("macro absente")?;
            return Ok(format!("UNMACRO {id}"));
        }
        if cmd.starts_with("MACRO ") {
            let (id, body) = crate::actions::definition(cmd)?;
            let line = format!("MACRO {id} {body}");
            self.journal.macros.insert(id, body);
            return Ok(line);
        }
        if let Some(body) = cmd.strip_prefix("BATCH ") {
            return crate::actions::batch(&mut self.engine, body);
        }
        self.engine.apply(cmd, now)
    }
    /// On a detached journal copy only. Preserve explicit programmer
    /// entries until the single guarded publication. A failed group consumes
    /// the candidate and cannot leak partial changes or touch markers.
    pub fn stage_action(mut self, line: &str) -> Result<(Self, String)> {
        let cmd = line.trim().to_ascii_uppercase();
        let reply = if cmd.starts_with("RUN ") || cmd.starts_with("BATCH ") {
            let expanded = if let Some(n) = cmd.strip_prefix("RUN ") {
                let n = n
                    .trim()
                    .parse::<u16>()
                    .map_err(|_| "numéro de macro invalide")?;
                format!(
                    "BATCH {}",
                    self.journal.macros.get(&n).ok_or("macro absente")?
                )
            } else {
                cmd.clone()
            };
            self.engine.stage_program_writes();
            let record = self.edit(&expanded, 0)?;
            self.journal.record(record);
            cmd
        } else {
            match cmd.split_whitespace().next() {
                Some("APPLYPALETTE") => self.engine.stage_program_writes(),
                Some("MACRO" | "UNMACRO" | "PALETTE" | "UNPALETTE") => {}
                _ => return Err("lot, macro ou palette attendu".into()),
            }
            self.execute(&cmd, 0)?
        };
        Ok((self, reply))
    }

    pub fn execute(&mut self, line: &str, now: u64) -> Result<String> {
        let cmd = line.trim().to_ascii_uppercase();
        match cmd.as_str() {
            "MACROS" => Ok(self.journal.list_macros()),
            _ if cmd.starts_with("RUN ") || cmd.starts_with("BATCH ") => {
                let (mut candidate, answer) = Self::decode(&self.encode())?.stage_action(&cmd)?;
                candidate.engine.inherit_live(&mut self.engine, now);
                *self = candidate;
                Ok(answer)
            }
            "UNDO" | "REDO" => {
                let mut next = self.journal.prepare(cmd == "REDO")?;
                next.engine.check_fixture_transition(&self.engine, now)?;
                next.engine.check_pool_transition(&self.engine, now)?;
                next.engine.inherit_live(&mut self.engine, now);
                *self = next;
                Ok(cmd)
            }
            _ => {
                let answer = self.edit(&cmd, now)?;
                if persistent(&cmd) {
                    self.journal.record(answer.clone());
                }
                Ok(answer)
            }
        }
    }
    fn replay(
        lines: impl IntoIterator<Item = String>,
        mut keep: impl FnMut() -> bool,
    ) -> Result<Self> {
        let mut s = Self::default();
        let mut pool_targets = Default::default();
        for l in lines {
            if !keep() {
                return Err("relecture abandonnée".into());
            }
            if !persistent(&l) {
                return Err("commande non persistante".into());
            }
            // The only two script table mutations in edit(). Invalidate
            // before either one, including replacement of the same number.
            // Any failure drops the entire replay, index included.
            if l.starts_with("MACRO ") || l.starts_with("UNMACRO ") {
                pool_targets = Default::default();
            }
            let record = match l.strip_prefix("BATCH ") {
                Some(body) => crate::actions::replay_batch(&mut s.engine, body)?,
                // Only a guarded programmer edit can create this record.
                // Do not grant the raw line to scripts or Session::execute.
                None if l.starts_with("PROGMUTE ") => s.engine.program_edit(&l, 0)?,
                None if l.starts_with("RENUMBER ") => s.engine.replay_renumber(&l)?,
                None if l.starts_with("LIBMODE ") || l.starts_with("FIXDELETE ") => {
                    s.engine.apply_fixture_record(&l, s.journal.macros())?;
                    s.journal.history.push(l);
                    continue;
                }
                None if l.starts_with("POOLPHASER ") => {
                    s.engine
                        .store_pool_phaser(&l, s.journal.macros(), &mut pool_targets)?;
                    s.journal.history.push(l);
                    continue;
                }
                None if l.starts_with("POOLEFFECT ") => {
                    s.engine.store_pool_effect(&l)?;
                    s.journal.history.push(l);
                    continue;
                }
                None if l.starts_with("POOLEFFRUN ") => {
                    let slot = l
                        .split(' ')
                        .nth(1)
                        .and_then(|v| v.parse::<u16>().ok())
                        .ok_or("case d’effet invalide")?;
                    // Recomputed canonical record including the ordered M
                    // list must match the original exactly (checked below).
                    s.engine
                        .recall_pool_effect(slot, s.journal.macros(), &mut pool_targets)?
                }
                None if l.starts_with("POOLCYCLE ") => {
                    let slot = l
                        .split(' ')
                        .nth(1)
                        .and_then(|v| v.parse::<u16>().ok())
                        .ok_or("case de Phaser invalide")?;
                    let pattern =
                        s.engine
                            .recall_pool_phaser(slot, s.journal.macros(), &mut pool_targets)?;
                    format!("POOLCYCLE {slot} {pattern}")
                }
                None if l.starts_with("POOLCASE ") => {
                    s.engine
                        .apply_pool_record(&l, s.journal.macros(), &mut pool_targets)?;
                    s.journal.history.push(l);
                    continue;
                }
                None => s.edit(&l, 0)?,
            };
            if record != l {
                return Err("ligne non canonique".into());
            }
            s.journal.history.push(l);
        }
        Ok(s)
    }
    pub fn encode(&self) -> String {
        self.journal.encode()
    }
    pub fn decode(data: &str) -> Result<Self> {
        let data = crate::storage::unpack_text(data)?;
        let mut lines = data.lines();
        if lines.next() != Some("LANTERNE 1") || !data.ends_with('\n') {
            return Err("version inconnue ou fichier incomplet".into());
        }
        let end = lines.next_back().ok_or("fin manquante")?;
        // Validate the envelope before allocating per-operation state. Stop
        // replay at the first bad line, even in a large newline-only file.
        if end != format!("END {}", lines.clone().count()) {
            return Err("journal tronqué".into());
        }
        Self::replay(lines.map(str::to_owned), || true)
    }
    pub fn read(path: &Path) -> Result<Self> {
        let file = crate::storage::read(path)?;
        Self::decode(&file)
    }
}

#[cfg(test)]
mod encoding_checks {
    use super::*;
    #[test]
    fn count_envelope_and_utf8_before_allocating() {
        let mut j = Journal::default();
        for i in 0..=101 {
            let e = j.encode();
            assert!(j.encode_bounded(e.len() - 1).is_err());
            assert_eq!(j.encode_bounded(e.len()).unwrap(), e);
            assert_eq!(j.encode_for_disk().unwrap(), e);
            assert!(e.ends_with(&format!("END {i}\n")));
            j.record("édition de test".into());
        }
    }
    #[test]
    fn projection_checks_cancellation_between_records_and_keeps_redo() {
        let mut session = Session::default();
        for line in ["PATCH 1 1 1 DIM", "SELECT 1", "SET DIM 1234", "UNDO"] {
            session.execute(line, 0).unwrap();
        }
        let j = &session.journal;
        let data = j.encode();
        let mut visits = 0;
        let result = j.project_before_append("MASTER 0", || {
            visits += 1;
            visits == 1
        });
        assert_eq!(visits, 2);
        assert!(matches!(result, Err(e) if e == "relecture abandonnée"));
        let mut copy = j.project_before_append("MASTER 0", || true).unwrap();
        copy.apply("SET DIM 65535", 0).unwrap();
        assert_eq!(copy.frames(0)[&1][0], 255);
        assert_eq!(session.engine.frames(0)[&1][0], 0);
        assert_eq!(j.encode(), data);
        assert_eq!(j.counts(), (2, 1));
        session.execute("REDO", 0).unwrap();
        assert_eq!(session.engine.frames(0)[&1][0], 5);
    }

    #[test]
    fn redo_stack_does_not_change_the_disk_size() {
        let mut s = Session::default();
        s.execute("PATCH 1 1 1 DIM", 0).unwrap();
        let original = s.journal.encode_for_disk().unwrap();
        s.execute("SELECT 1", 0).unwrap();
        s.execute("UNDO", 0).unwrap();
        assert_eq!(s.journal.counts(), (1, 1));
        assert_eq!(s.journal.encode_bounded(original.len()).unwrap(), original);
        assert!(matches!(
            crate::storage::unpack_text(&original).unwrap(),
            std::borrow::Cow::Borrowed(_)
        ));
        assert_eq!(
            Session::decode(&crate::storage::pack(&original).unwrap())
                .unwrap()
                .encode(),
            original
        );
    }
}

#[test]
fn return_point_reserves_one_full_line_and_a_decimal_carry_without_clearing_redo() {
    let mut journal = Journal::default();
    let record = "RENUMBER 1 1 1 2 1 1@2@1";
    for count in 0..=100 {
        let original = journal.encode();
        let new = original.replace(
            &format!("END {count}\n"),
            &format!("{record}\nEND {}\n", count + 1),
        );
        assert_eq!(
            journal.before_append(record, new.len()),
            Ok(original.clone())
        );
        assert!(journal.before_append(record, new.len() - 1).is_err());
        assert!(journal.before_append(record, 0).is_err());
        assert_eq!(journal.encode(), original);
        assert_eq!(journal.counts(), (count, usize::from(count > 0)));
        journal.record("CLEAR".to_string());
        journal.redo.push("MASTER 0".to_string());
    }
}
