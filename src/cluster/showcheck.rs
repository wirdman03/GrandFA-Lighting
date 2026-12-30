//! JOIN and election read the same committed state at one replay cursor.
//! Reads cannot advance FOLLOW or generate a playback or output serial.
use super::*;

impl Cluster {
    pub(super) fn remember(&mut self, request: &Exchange) {
        let (line, _, _, outcome) = request.playback().expect("accepted playback");
        self.recent.record(line, outcome);
        self.history.push(request.clone());
    }

    fn last_page(&self, snapshot: Snapshot) -> Exchange {
        let order = format!("ORDERPAGE 1 {} {}", key(snapshot), self.clock);
        let expected = self.recent.reply(&order);
        Exchange::exact(order, expected)
    }

    // Every eighth order closes a page. Compare it in the same 40 ms batch
    // before any subsequent instruction could overwrite it. A hidden fader
    // could otherwise agree on every byte until a later STOP unmasks it.
    pub(super) fn delivery(
        &self,
        snapshot: Snapshot,
        request: Exchange,
        frame: Option<Exchange>,
    ) -> Vec<Exchange> {
        let full = self.recent.full();
        let mut batch = Vec::with_capacity(1 + usize::from(full) + usize::from(frame.is_some()));
        batch.push(request);
        if full {
            batch.push(self.last_page(snapshot));
        }
        batch.extend(frame);
        batch
    }

    pub(super) fn checks(
        &self,
        snapshot: Snapshot,
        batch: &mut Vec<Exchange>,
        final_page: Exchange,
    ) -> Result<usize> {
        let reference = self
            .reference
            .as_ref()
            .ok_or("référence de répétition absente")?;
        let (launches, playing) = reference.playback_marker();
        batch.extend(rate::rejoin_probes(
            reference, snapshot, self.clock, playing,
        ));
        // The count covers unexpected active voices, the serial covers
        // completed launches. Mandatory even without any active sequence.
        let marker = format!("PLAYMARK 1 {} {}", key(snapshot), self.clock);
        let expected = format!("OK {marker} {launches} {playing}");
        batch.push(Exchange::exact(marker, expected));
        batch.push(final_page);
        batch.push(Exchange::showcheck(
            &self.history,
            snapshot,
            self.clock,
            reference,
        )?);
        batch.push(Exchange::exact(
            "STATUS".into(),
            format!(
                "OK STATUS committed={}:{} pending=- clock_ms={}",
                snapshot.revision, snapshot.id, self.clock
            ),
        ));
        Ok(playing)
    }

    pub(super) fn elect(&mut self, id: u8, status: Status) -> Result<()> {
        if let Some(config) = &self.remote {
            config.epoch.allow_election(status.generation)?;
        }
        // Do not interrogate, disconnect or replace peers on an invalid
        // request. In particular a pre-existing lease must be left alone.
        if status.lease.is_some() {
            return Err("un bail est déjà actif".into());
        }
        if !status.eligible(id) {
            return Err("candidat en retrait ou majorité absente".into());
        }
        let snapshot = status.committed.ok_or("copie absente")?;
        // The desk measures authority conservatively from the request. A
        // slow verification must not create a fresh lease after that limit.
        let deadline = Instant::now() + Duration::from_millis(lanterne::quorum::LEASE_MS);
        let mut batch = Vec::new();
        self.checks(snapshot, &mut batch, self.last_page(snapshot))?;
        let remaining = deadline.saturating_duration_since(Instant::now());
        if remaining.is_zero() {
            return Err("élection refusée, délai SHOWCHECK 1 dépassé".into());
        }
        // One common deadline for all voices. The authority starts only
        // after this barrier. A mismatch removes that specific connection.
        self.broadcast(batch, remaining)?;
        let current = self.status()?;
        let now = self.now();
        if now.saturating_sub(status.clock_ms) >= lanterne::quorum::LEASE_MS
            || Instant::now() >= deadline
            || current.committed != Some(snapshot)
            || !current.eligible(id)
        {
            return Err(
                "élection refusée, vérifier SHOWCHECK 1, contenu, majorité et délai des copies"
                    .into(),
            );
        }
        self.quorum.elect(id, now)?;
        self.review.clear();
        Ok(())
    }
}
