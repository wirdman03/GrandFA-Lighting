//! Offline editing with one trusted writer. A transport must bind each peer
//! to its assigned session, station and generation. Numbers are not secrets.
//! Only the master can obtain a one-shot ticket for a canonical BATCH.
mod model;
mod plan;
use crate::session::Journal;
use std::{
    collections::{BTreeMap, VecDeque},
    fmt::{self, Write},
    sync::Arc,
};

type Result<T> = std::result::Result<T, String>;

const MAX_MEMBERS: usize = 16;
const PER_MEMBER: usize = 4;
const RECEIPTS: usize = 64;
const PAGE: u64 = 16;
const REVIEW_MS: u64 = 60_000;
const MAX_LINE: usize = 2304;

fn decimal<T: std::str::FromStr>(word: &str) -> Result<T> {
    if word.is_empty() || !word.bytes().all(|b| b.is_ascii_digit()) {
        return Err("entier décimal attendu".into());
    }
    word.parse().map_err(|_| "entier hors limites".into())
}
fn number(word: &str) -> Result<u16> {
    match decimal(word)? {
        0 => Err("numéro de 1 à 65 535 attendu".into()),
        n => Ok(n),
    }
}

fn line(raw: &str) -> Result<String> {
    if raw.len() > MAX_LINE || !raw.bytes().all(|b| b.is_ascii_graphic() || b == b' ') {
        return Err("commande ASCII sur une ligne de 2 304 octets au maximum".into());
    }
    Ok(raw.trim_matches(' ').to_ascii_uppercase())
}
struct Words<'a>(&'a str);
impl<'a> Words<'a> {
    fn word(&mut self) -> Result<&'a str> {
        if self.0.is_empty() {
            return Err("commande incomplète".into());
        }
        let (word, rest) = self.0.split_once(' ').unwrap_or((self.0, ""));
        self.0 = rest.trim_start_matches(' ');
        Ok(word)
    }
    fn end(&self) -> Result<()> {
        if self.0.is_empty() {
            Ok(())
        } else {
            Err("arguments en trop".into())
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Role {
    Read,
    Edit,
    Model,
}
impl Role {
    fn name(self) -> &'static str {
        match self {
            Self::Read => "READ",
            Self::Edit => "EDIT",
            Self::Model => "MODEL",
        }
    }
}

#[derive(Clone, Copy)]
struct Member {
    station: u16,
    generation: u64,
    role: Role,
    lease: u64,
    expires: u64,
    last_nonce: u64,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum State {
    Pending,
    Viewed(u64),
    Applied(u64),
    Failed,
    Uncertain,
    Stale,
    Expired,
    Revoked,
    Withdrawn,
    Rejected,
}
impl State {
    fn name(self) -> &'static str {
        match self {
            Self::Pending => "PENDING",
            Self::Viewed(_) => "VIEWED",
            Self::Applied(_) => "APPLIED",
            Self::Failed => "FAILED",
            Self::Uncertain => "UNCERTAIN",
            Self::Stale => "STALE",
            Self::Expired => "EXPIRED",
            Self::Revoked => "REVOKED",
            Self::Withdrawn => "WITHDRAWN",
            Self::Rejected => "REJECTED",
        }
    }
    fn pending(self) -> bool {
        matches!(self, Self::Pending | Self::Viewed(_))
    }
    fn committed(self) -> String {
        if let Self::Applied(n) = self {
            n.to_string()
        } else {
            "-".to_owned()
        }
    }
}

enum Draft {
    Sheet(plan::Plan),
    Model(model::Plan),
}

impl Draft {
    fn parse(role: Role, raw: &str) -> Result<Self> {
        match role {
            Role::Read => Err("lecture seule".into()),
            Role::Edit => plan::Plan::parse(raw).map(Self::Sheet),
            Role::Model => model::Plan::parse(raw).map(Self::Model),
        }
    }
    fn body(&self) -> &str {
        match self {
            Self::Sheet(s) => &s.body,
            Self::Model(m) => &m.body,
        }
    }
    fn same(&self, other: &Self) -> bool {
        match (self, other) {
            (Self::Sheet(a), Self::Sheet(b)) => a.body == b.body,
            (Self::Model(a), Self::Model(b)) => a == b,
            _ => false,
        }
    }
    fn preview(&self, registry: &Registry, m: Member, journal: &Journal) -> Result<Effects> {
        match (self, m.role) {
            (Self::Sheet(s), Role::Edit) => s.preview(journal).map(Effects::Sheet),
            (Self::Model(plan), Role::Model) => plan
                .preview(registry.scope(m)?, journal, registry.revision)
                .map(Effects::Model),
            _ => Err("rôle incompatible avec cette proposition".into()),
        }
    }
}

#[derive(PartialEq, Eq)]
enum Effects {
    Sheet(String),
    Model(model::Proof),
}

struct Proposal {
    id: u64,
    station: u16,
    generation: u64,
    nonce: u64,
    base: u64,
    state: State,
    draft: Draft,
    effects: Effects,
}
impl Proposal {
    fn owner(&self, member: Member) -> bool {
        self.station == member.station && self.generation == member.generation
    }
    fn steps(&self) -> usize {
        self.draft.body().split(';').count()
    }
    fn summary(&self, verb: &str, session: u64) -> String {
        format!("COLLAB {verb} session={session} id={} station={} generation={} nonce={} base={} state={} steps={}",
            self.id,self.station,self.generation,self.nonce,self.base,self.state.name(),self.steps())
    }
    fn receipt(&self, verb: &str, session: u64, revision: u64, replay: bool) -> String {
        format!(
            "{} committed={} replay={} revision={revision}",
            self.summary(verb, session),
            self.state.committed(),
            u8::from(replay)
        )
    }
    fn description(&self, verb: &str, session: u64, revision: u64) -> String {
        let until = if let State::Viewed(t) = self.state {
            t.to_string()
        } else {
            "-".to_owned()
        };
        format!(
            "{} until={until}{} revision={revision}",
            self.summary(verb, session),
            match &self.effects {
                Effects::Sheet(s) => s,
                Effects::Model(p) if verb == "PREVIEW" => &p.master,
                Effects::Model(p) => &p.guest,
            }
        )
    }
}

/// An opaque handoff from the registry to the single command worker.
/// An acknowledgement that was lost after finish cannot create another ticket.
struct Operation {
    id: u64,
    base: u64,
    command: String,
    blind: Option<Guard>,
    start: u64,
    until: u64,
}
struct Guard {
    state: String,
    grid: String,
}
#[must_use = "the master must call Registry::finish even when execution fails"]
pub struct Ticket(Arc<Operation>);
impl Ticket {
    pub fn command(&self) -> &str {
        &self.0.command
    }
    /// A blind-only admission must still match ACTIONSTATE on the live
    /// command worker after preparing the candidate and before replacing it.
    pub fn blind_only(&self) -> bool {
        self.0.blind.is_some()
    }
    /// Last admission check, after rebuilding even a large show.
    pub fn verify_publication(&self, revision: u64, now: u64) -> Result<()> {
        if revision != self.0.base || now < self.0.start || now >= self.0.until {
            return Err("autorisation expirée ou révision périmée".into());
        }
        Ok(())
    }
    pub fn verify_blind(&self, state: &str, grid: &str, revision: u64, now: u64) -> Result<()> {
        let Some(guard) = &self.0.blind else {
            return Err("autorisation Modèle absente".into());
        };
        if state != guard.state
            || grid != guard.grid
            || self.verify_publication(revision, now).is_err()
        {
            return Err("autorisation ou périmètre aveugle périmé".into());
        }
        Ok(())
    }
}
impl fmt::Debug for Ticket {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Ticket")
            .field("id", &self.0.id)
            .field("base", &self.0.base)
            .finish_non_exhaustive()
    }
}
#[derive(Debug)]
pub enum Reply {
    Text(String),
    Apply(Ticket),
}

/// All clocks and revisions are supplied by the master. The registry holds
/// no engine, file, credential or connection. It is never polled per frame.
#[derive(Default)]
pub struct Registry {
    open: bool,
    session: u64,
    generation: u64,
    last_id: u64,
    now: u64,
    revision: u64,
    members: BTreeMap<u16, Member>,
    scopes: BTreeMap<u16, model::Scope>,
    proposals: BTreeMap<u64, Proposal>,
    finished: VecDeque<u64>,
    applying: Option<Arc<Operation>>,
}

impl Registry {
    /// Drop grants, pending work and receipts on show replacement or disconnect.
    /// Keep all high-water marks for the lifetime of this command worker.
    pub fn reset(&mut self) {
        self.open = false;
        self.members.clear();
        self.scopes.clear();
        self.proposals.clear();
        self.finished.clear();
        self.applying = None;
        self.revision = 0;
    }

    fn complete(&mut self, id: u64, state: State) {
        debug_assert!(self.proposals[&id].state.pending() && !state.pending());
        self.proposals.get_mut(&id).unwrap().state = state;
        self.finished.push_back(id);
        if self.finished.len() > RECEIPTS {
            let expired = self.finished.pop_front().unwrap();
            self.proposals.remove(&expired);
        }
    }

    fn remove(&mut self, member: Member, state: State) {
        self.members.remove(&member.station);
        self.scopes.remove(&member.station);
        let pending: Vec<_> = self
            .proposals
            .values()
            .filter(|p| p.owner(member) && p.state.pending())
            .map(|p| p.id)
            .collect();
        for id in pending {
            self.complete(id, state);
        }
    }

    fn observe_revision(&mut self, revision: u64) {
        self.revision = revision;
        let stale: Vec<_> = self
            .proposals
            .values()
            .filter(|p| p.state.pending() && p.base != revision)
            .map(|p| p.id)
            .collect();
        for id in stale {
            self.complete(id, State::Stale);
        }
    }

    fn advance(&mut self, revision: u64, now: u64) -> Result<()> {
        if self.applying.is_some() {
            return Err("validation du maître en cours".into());
        }
        if now < self.now || (self.open && revision < self.revision) {
            self.reset();
            return Err("horloge ou révision régressive, session fermée".into());
        }
        self.now = now;
        let expired: Vec<_> = self
            .members
            .values()
            .copied()
            .filter(|m| now >= m.expires)
            .collect();
        for member in expired {
            self.remove(member, State::Expired);
        }
        self.observe_revision(revision);
        for p in self.proposals.values_mut() {
            if matches!(p.state, State::Viewed(until) if now >= until) {
                p.state = State::Pending;
            }
        }
        Ok(())
    }
    fn check_session(&self, id: u64) -> Result<()> {
        if self.open && self.session == id {
            Ok(())
        } else {
            Err("session absente ou périmée".into())
        }
    }
    fn member(&self, station: u16, generation: u64) -> Result<Member> {
        self.members
            .get(&station)
            .copied()
            .filter(|m| m.generation == generation)
            .ok_or("bail absent, expiré ou révoqué".into())
    }
    fn proposal(&self, id: u64) -> Result<&Proposal> {
        self.proposals
            .get(&id)
            .ok_or("proposition inconnue ou reçu expiré".into())
    }
    fn scope(&self, m: Member) -> Result<&model::Scope> {
        let scope = self
            .scopes
            .get(&m.station)
            .filter(|_| m.role == Role::Model)
            .ok_or("autorisation Modèle absente")?;
        scope.current(self.revision)?;
        Ok(scope)
    }
    fn pending(&self, m: Member) -> usize {
        self.proposals
            .values()
            .filter(|p| p.owner(m) && p.state.pending())
            .count()
    }

    fn status(&self, verb: &str) -> String {
        let state = if self.open { "OPEN" } else { "CLOSED" };
        let mut text = format!(
            "COLLAB {verb} state={state} session={} now={} members={} pending={}",
            self.session,
            self.now,
            self.members.len(),
            self.proposals.len() - self.finished.len()
        );
        self.write_members(&mut text);
        write!(text, " revision={}", self.revision).unwrap();
        text
    }

    fn write_members(&self, text: &mut String) {
        for m in self.members.values() {
            write!(
                text,
                " {}@{}@{}@{}@{}@{}",
                m.station,
                m.generation,
                m.role.name(),
                m.expires,
                self.pending(*m),
                m.last_nonce
            )
            .unwrap();
        }
    }

    // Compare precisely the fields shown in the master's review, after
    // expiry and revision processing and in the same command as reset().
    // Exclude the observation clock. A lease renewal, even with the same
    // grant, or a new nonce replacing a pending offer needs a new review.
    fn check_close(&self, guard: &str) -> Result<()> {
        if guard.is_empty() {
            // Explicit, unconditional console command retained for operators.
            return Ok(());
        }
        let mut expected = format!(
            "IF {} {} {}",
            self.revision,
            self.proposals.len() - self.finished.len(),
            self.members.len()
        );
        self.write_members(&mut expected);
        if guard != expected {
            return Err("fermeture annulée, relire les accès et les lots".into());
        }
        Ok(())
    }

    fn member_status(&self, verb: &str, m: Member) -> String {
        let now = if matches!(verb, "MEMBER" | "RENEW") {
            format!(" now={}", self.now)
        } else {
            String::new()
        };
        format!("COLLAB {verb} session={} station={} generation={} role={} expires={} pending={} last_nonce={}{now} revision={}",
            self.session,m.station,m.generation,m.role.name(),m.expires,self.pending(m),m.last_nonce,self.revision)
    }
    fn remove_status(&self, verb: &str, m: Member) -> String {
        format!(
            "COLLAB {verb} session={} station={} generation={} revision={}",
            self.session, m.station, m.generation, self.revision
        )
    }
    fn list(&self, start: u64) -> String {
        let total = self.proposals.len() as u64;
        let end = start.saturating_add(PAGE);
        let next = if end < total {
            end.to_string()
        } else {
            "-".into()
        };
        let mut text = format!(
            "COLLAB LIST session={} start={start} total={total} next={next}",
            self.session
        );
        for p in self
            .proposals
            .values()
            .skip(start.min(total) as usize)
            .take(PAGE as usize)
        {
            write!(
                text,
                " {}@{}@{}@{}@{}@{}@{}@{}",
                p.id,
                p.station,
                p.generation,
                p.nonce,
                p.base,
                p.state.name(),
                p.steps(),
                p.state.committed()
            )
            .unwrap();
        }
        write!(text, " revision={}", self.revision).unwrap();
        text
    }

    fn grant(
        &mut self,
        station: u16,
        role: Role,
        lease: u64,
        scope: Option<model::Scope>,
    ) -> Result<String> {
        if !(1000..=300_000).contains(&lease) {
            return Err("bail attendu de 1 000 à 300 000 ms".into());
        }
        if self.members.contains_key(&station) {
            return Err("poste déjà attribué, révoquer le bail précédent".into());
        }
        if self.members.len() >= MAX_MEMBERS {
            return Err("16 membres au maximum".into());
        }
        let expires = self.now.checked_add(lease).ok_or("échéance hors limites")?;
        self.generation = self
            .generation
            .checked_add(1)
            .ok_or("générations épuisées")?;
        let m = Member {
            station,
            generation: self.generation,
            role,
            lease,
            expires,
            last_nonce: 0,
        };
        self.members.insert(station, m);
        if let Some(scope) = scope {
            self.scopes.insert(station, scope);
        }
        Ok(self.member_status("GRANT", m))
    }

    fn submit(
        &mut self,
        m: Member,
        nonce: u64,
        base: u64,
        body: &str,
        journal: &Journal,
    ) -> Result<String> {
        if nonce == 0 {
            return Err("numéro de proposition du poste non nul attendu".into());
        }
        let draft = Draft::parse(m.role, body)?;
        if nonce <= m.last_nonce {
            let previous = self
                .proposals
                .values()
                .find(|p| p.owner(m) && p.nonce == nonce)
                .ok_or("numéro déjà dépassé, reprise refusée")?;
            if previous.base != base || !previous.draft.same(&draft) {
                return Err("numéro déjà associé à un autre contenu ou une autre révision".into());
            }
            return Ok(previous.receipt("SUBMIT", self.session, self.revision, true));
        }
        if base != self.revision {
            return Err("révision de proposition périmée".into());
        }
        if self.pending(m) >= PER_MEMBER {
            return Err("quatre propositions en attente au maximum par poste".into());
        }
        let id = self
            .last_id
            .checked_add(1)
            .ok_or("identifiants de proposition épuisés")?;
        let effects = draft.preview(self, m, journal)?;
        let proposal = Proposal {
            id,
            station: m.station,
            generation: m.generation,
            nonce,
            base,
            state: State::Pending,
            draft,
            effects,
        };
        self.last_id = id;
        self.members.get_mut(&m.station).unwrap().last_nonce = nonce;
        let response = proposal.receipt("SUBMIT", self.session, self.revision, false);
        self.proposals.insert(id, proposal);
        Ok(response)
    }

    fn reject(&mut self, id: u64, owner: Option<Member>) -> Result<String> {
        let p = self.proposal(id)?;
        let (verb, state) = if let Some(member) = owner {
            if !p.owner(member) {
                return Err("proposition d’un autre poste".into());
            }
            ("WITHDRAW", State::Withdrawn)
        } else {
            ("REJECT", State::Rejected)
        };
        let replay = p.state == state;
        if !replay {
            if !p.state.pending() {
                return Err("proposition déjà terminée".into());
            }
            self.complete(id, state);
        }
        Ok(self.proposals[&id].receipt(verb, self.session, self.revision, replay))
    }

    fn review(&mut self, id: u64, base: u64, journal: &Journal) -> Result<String> {
        let p = self.proposal(id)?;
        if base != self.revision || p.base != base || !p.state.pending() {
            return Err("proposition absente de la révision courante".into());
        }
        let m = self.member(p.station, p.generation)?;
        let until = self.now.saturating_add(REVIEW_MS).min(m.expires);
        // The actual source and every earlier field are recomputed on a
        // detached candidate. A peer's SHOW never opens this review window.
        let preview = p.draft.preview(self, m, journal);
        if preview.as_ref().ok() != Some(&p.effects) {
            self.complete(id, State::Stale);
            return Err("contexte de la proposition modifié, nouvel envoi requis".into());
        }
        let p = self.proposals.get_mut(&id).unwrap();
        p.state = State::Viewed(until);
        Ok(p.description("PREVIEW", self.session, self.revision))
    }

    fn reviewed(&mut self, id: u64, base: u64, journal: &Journal) -> Result<(Member, u64)> {
        let p = self.proposal(id)?;
        let until = match p.state {
            State::Viewed(t) if t > self.now && self.revision == base && p.base == base => t,
            _ => return Err("aperçu du maître absent, expiré ou périmé".into()),
        };
        let m = self.member(p.station, p.generation)?;
        if p.draft.preview(self, m, journal).as_ref().ok() != Some(&p.effects) {
            self.complete(id, State::Stale);
            return Err("simulation modifiée, nouvelle proposition nécessaire".into());
        }
        Ok((m, until.min(m.expires)))
    }

    /// Master only. Does not grant, consume or extend a review.
    pub fn projection(
        &mut self,
        session: u64,
        id: u64,
        base: u64,
        journal: &Journal,
        revision: u64,
        now: u64,
    ) -> Result<(u64, String)> {
        self.advance(revision, now)?;
        self.check_session(session)?;
        let (_, until) = self.reviewed(id, base, journal)?;
        Ok((until, format!("BATCH {}", self.proposal(id)?.draft.body())))
    }

    fn accept(&mut self, id: u64, base: u64, journal: &Journal) -> Result<Reply> {
        let p = self.proposal(id)?;
        if p.base != base {
            return Err("révision de proposition incorrecte".into());
        }
        if matches!(
            p.state,
            State::Applied(_) | State::Failed | State::Uncertain
        ) {
            return Ok(Reply::Text(p.receipt(
                "ACCEPT",
                self.session,
                self.revision,
                true,
            )));
        }
        let (m, until) = self.reviewed(id, base, journal)?;
        let p = self.proposal(id)?;
        let blind = if matches!(p.draft, Draft::Model(_)) {
            let scope = self.scope(m)?;
            Some(Guard {
                state: scope.state(),
                grid: scope.grid.clone(),
            })
        } else {
            None
        };
        base.checked_add(1).ok_or("révisions épuisées")?;
        let job = Arc::new(Operation {
            id,
            base,
            command: format!("BATCH {}", p.draft.body()),
            start: self.now,
            until,
            blind,
        });
        self.applying = Some(Arc::clone(&job));
        Ok(Reply::Apply(Ticket(job)))
    }

    /// Call immediately after the one ordinary editor transaction. The actual
    /// revision, not the success of autosave or reply delivery, determines
    /// whether the proposal has been consumed.
    pub fn finish(&mut self, ticket: Ticket, revision_after: u64) -> Result<String> {
        if !self
            .applying
            .as_ref()
            .is_some_and(|job| Arc::ptr_eq(job, &ticket.0))
        {
            return Err("validation inconnue ou retirée".into());
        }
        self.applying = None;
        let id = ticket.0.id;
        let state = if ticket.0.base + 1 == revision_after {
            State::Applied(revision_after)
        } else if ticket.0.base == revision_after {
            State::Failed
        } else {
            State::Uncertain
        };
        self.complete(id, state);
        self.observe_revision(revision_after);
        Ok(self.proposals[&id].receipt("ACCEPT", self.session, self.revision, false))
    }

    /// Privileged surface only. Do not route peer commands through the normal
    /// editor parser and do not use a station number to infer master rights.
    pub fn master(
        &mut self,
        raw: &str,
        journal: &Journal,
        revision: u64,
        now_ms: u64,
    ) -> Result<Reply> {
        self.advance(revision, now_ms)?;
        let input = line(raw)?;
        let mut args = Words(&input);
        if args.word()? != "COLLAB" {
            return Err("commande COLLAB attendue".into());
        }
        let verb = args.word()?;
        if verb == "CHECK" {
            let tag: u64 = decimal(args.word()?)?;
            args.end()?;
            if tag == 0 {
                return Err("numéro de contrôle nul".into());
            }
            return Ok(Reply::Text(self.status(&format!("CHECK #{tag}"))));
        }
        if verb == "STATUS" || verb == "OPEN" {
            args.end()?;
            if verb == "OPEN" {
                if self.open {
                    return Err("session déjà ouverte".into());
                }
                self.session = self
                    .session
                    .checked_add(1)
                    .ok_or("identifiants de session épuisés")?;
                self.open = true;
            }
            return Ok(Reply::Text(self.status(verb)));
        }
        self.check_session(decimal(args.word()?)?)?;
        let text = match verb {
            "SCOPE" => {
                args.end()?;
                model::Scope::capture(journal, revision)?.statement(self.session)
            }
            "CLOSE" => {
                self.check_close(args.0)?;
                self.reset();
                format!("COLLAB CLOSE session={} revision={revision}", self.session)
            }
            "GRANT" => {
                let station = number(args.word()?)?;
                let role = match args.word()? {
                    "READ" => Role::Read,
                    "EDIT" => Role::Edit,
                    "MODEL" => Role::Model,
                    _ => return Err("rôle READ, EDIT ou MODEL attendu".into()),
                };
                let lease = decimal(args.word()?)?;
                let scope = if role == Role::Model {
                    let base: u64 = decimal(args.word()?)?;
                    let ids = args.word()?;
                    args.end()?;
                    if base != revision {
                        return Err("révision du périmètre dépassée".into());
                    }
                    let scope = model::Scope::capture(journal, revision)?;
                    scope.check_ids(ids)?;
                    Some(scope)
                } else {
                    None
                };
                args.end()?;
                self.grant(station, role, lease, scope)?
            }
            "REVOKE" => {
                let station = number(args.word()?)?;
                let generation = decimal(args.word()?)?;
                args.end()?;
                let m = self.member(station, generation)?;
                self.remove(m, State::Revoked);
                self.remove_status("REVOKE", m)
            }
            "LIST" => {
                let start = decimal(args.word()?)?;
                args.end()?;
                self.list(start)
            }
            "PREVIEW" => {
                let id = decimal(args.word()?)?;
                let base = decimal(args.word()?)?;
                args.end()?;
                self.review(id, base, journal)?
            }
            "ACCEPT" => {
                let id = decimal(args.word()?)?;
                let base = decimal(args.word()?)?;
                if args.word()? != "CONFIRM" {
                    return Err("confirmation explicite requise".into());
                }
                args.end()?;
                return self.accept(id, base, journal);
            }
            "REJECT" => {
                let id = decimal(args.word()?)?;
                args.end()?;
                self.reject(id, None)?
            }
            _ => return Err("opération du maître inconnue".into()),
        };
        Ok(Reply::Text(text))
    }

    /// The transport must first verify that the session / station / generation
    /// triple is the one granted to this particular connection.
    pub fn peer(
        &mut self,
        raw: &str,
        journal: &Journal,
        revision: u64,
        now_ms: u64,
    ) -> Result<String> {
        self.advance(revision, now_ms)?;
        let input = line(raw)?;
        let mut args = Words(&input);
        if args.word()? != "COLLAB" || args.word()? != "PEER" {
            return Err("commande de poste COLLAB PEER attendue".into());
        }
        self.check_session(decimal(args.word()?)?)?;
        let station = number(args.word()?)?;
        let generation = decimal(args.word()?)?;
        let mut m = self.member(station, generation)?;
        match args.word()? {
            "STATUS" if m.role == Role::Model && args.0 == "MODEL" => {
                let scope = self.scope(m)?;
                scope.verify(journal, revision)?;
                Ok(scope.statement(self.session))
            }
            "STATUS" => {
                args.end()?;
                Ok(self.member_status("MEMBER", m))
            }
            "RENEW" => {
                args.end()?;
                if m.role == Role::Model {
                    self.scope(m)?.verify(journal, revision)?;
                }
                m.expires = self
                    .now
                    .checked_add(m.lease)
                    .ok_or("échéance hors limites")?;
                self.members.insert(m.station, m);
                Ok(self.member_status("RENEW", m))
            }
            "LEAVE" => {
                args.end()?;
                self.remove(m, State::Withdrawn);
                Ok(self.remove_status("LEAVE", m))
            }
            "LIST" => {
                let start = decimal(args.word()?)?;
                args.end()?;
                Ok(self.list(start))
            }
            "SHOW" => {
                let id = decimal(args.word()?)?;
                args.end()?;
                let p = self.proposal(id)?;
                if (matches!(p.draft, Draft::Model(_)) || m.role == Role::Model) && !p.owner(m) {
                    return Err("aperçu réservé à l’auteur du modèle et au maître".into());
                }
                Ok(p.description("SHOW", self.session, revision))
            }
            "SHEET" if m.role != Role::Model => {
                let seq = number(args.word()?)?;
                let start = decimal(args.word()?)?;
                let tag = decimal(args.word()?)?;
                args.end()?;
                plan::sheet(journal, self.session, seq, start, tag, revision)
            }
            "SUBMIT" if matches!(m.role, Role::Edit | Role::Model) => {
                let nonce = decimal(args.word()?)?;
                let base = decimal(args.word()?)?;
                self.submit(m, nonce, base, args.0, journal)
            }
            "WITHDRAW" if matches!(m.role, Role::Edit | Role::Model) => {
                let id = decimal(args.word()?)?;
                args.end()?;
                self.reject(id, Some(m))
            }
            _ => Err("opération non autorisée pour ce poste".into()),
        }
    }
}
