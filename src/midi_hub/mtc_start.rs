//! Cold start only. Never give a worker write authority while it is starting.
use super::*;

/// One preflight reading, consumed before the usual START validation.
/// This owns neither a MIDI ticket nor any part of the transport.
pub(crate) struct Ready {
    tag: u64,
    first: Sample,
    expires: Instant,
}

impl Ready {
    pub(crate) fn refresh(self, read: impl FnOnce(Instant) -> Result<Sample>) -> Result<Sample> {
        let sample = read(self.expires).map_err(|e| format!("MTCOUT START #{} {e}", self.tag))?;
        self.at(sample, Instant::now())
    }

    fn at(self, sample: Sample, now: Instant) -> Result<Sample> {
        let elapsed = sample.ms.checked_sub(self.first.ms);
        let advance = sample.position.checked_sub(self.first.position);
        // Same integer-ms progression guard as Clock::observe. A stale
        // confirmation must not be renewed just by asking for newer data.
        if now >= self.expires
            || sample.source != Reference::Play
            || !matches!((elapsed, advance), (Some(dt), Some(dp))
                if dt.saturating_mul(1000) < WATCHDOG_US
                    && dt.abs_diff(dp) <= 1 && (dt != 0 || dp == 0))
        {
            return Err(format!(
                "MTCOUT START #{} frise modifiée ou préparation expirée",
                self.tag
            ));
        }
        Ok(sample)
    }
}

impl Controller {
    pub(super) fn spawn_timer(&mut self) -> Result<()> {
        self.worker = Some(Timer::Worker(Worker::spawn(
            "lanterne-mtc",
            self.shared.clone(),
            Transport::poll,
        )?));
        Ok(())
    }

    fn prepare(
        &mut self,
        expires: Instant,
        launch: impl FnOnce(&mut Controller) -> Result<()>,
    ) -> Result<()> {
        if self.worker.is_some() || self.lock().starting.is_some() {
            return Err("horloge MTC en préparation".into());
        }
        let (notice, ready) = mpsc::sync_channel(1);
        self.lock().starting = Some(notice);
        if let Err(e) = launch(self) {
            self.lock().starting = None;
            return Err(e);
        }
        // No transport mutex, MIDI grant or render request is held here.
        // After a timeout a late worker merely parks. Its next activation
        // still requires a new explicit command and a fresh render sample.
        let left = expires.saturating_duration_since(Instant::now());
        if left.is_zero() || ready.recv_timeout(left).is_err() || Instant::now() >= expires {
            return Err("préparation de l’horloge MTC expirée".into());
        }
        Ok(())
    }
}

impl Control {
    // A valid RESUME always has the worker of the lost segment.
    pub(crate) fn cold_mtc_start(&self, cmd: &str) -> bool {
        cmd.split_ascii_whitespace().take(2).eq(["MTCOUT", "START"])
            && (self.mtc.worker.is_none() || self.mtc.lock().starting.is_some())
    }

    pub(super) fn mtc_opening(
        &self,
        args: &[&str],
        transport: u64,
    ) -> Result<(u16, u64, u64, Rate)> {
        let [port, lease, hex, rate, generation, stamp] = args else {
            return Err("arguments MTC incorrects".into());
        };
        expect_transport(stamp, transport)?;
        let port = u16::try_from(number(port)?).map_err(|_| "port MTC invalide")?;
        let lease = number(lease)?;
        let generation = number(generation)?;
        let rate = rate.parse::<Rate>().map_err(|_| "cadence MTC invalide")?;
        if !self.output_matches(port, lease, hex) {
            return Err("identité ou génération de sortie MIDI modifiée".into());
        }
        Ok((port, lease, generation, rate))
    }

    pub(crate) fn prepare_mtc_start(
        &mut self,
        cmd: &str,
        transport: u64,
        first: Sample,
    ) -> Result<Ready> {
        self.preflight(cmd, transport, first, Controller::spawn_timer)
    }

    fn preflight(
        &mut self,
        cmd: &str,
        transport: u64,
        first: Sample,
        launch: impl FnOnce(&mut Controller) -> Result<()>,
    ) -> Result<Ready> {
        if !cmd.is_ascii() || cmd.len() > 4096 || cmd.bytes().any(|b| b.is_ascii_control()) {
            return Err("MTCOUT ligne invalide".into());
        }
        let words = cmd.split_ascii_whitespace().collect::<Vec<_>>();
        let ["MTCOUT", "START", raw, args @ ..] = words.as_slice() else {
            return Err("MTCOUT commande ou identifiant invalide".into());
        };
        let tag = number(raw)
            .ok()
            .filter(|&n| n > 0)
            .ok_or("MTCOUT identifiant attendu")?;
        let prepare = || -> Result<Ready> {
            let (port, output, generation, rate) = self.mtc_opening(args, transport)?;
            self.check_mtc_start(first, port, output, generation, Some(rate))?;
            let (_, device) = self.target(port, output)?;
            device.check_cue_retirement()?;
            if device.leased() {
                return Err("sortie MIDI déjà réservée".into());
            }
            let measured = self
                .mtc
                .lock()
                .epoch
                .and_then(|t| t.checked_add(Duration::from_millis(first.ms)))
                .ok_or("origine temporelle absente")?;
            let expires = measured
                .checked_add(Duration::from_micros(WATCHDOG_US))
                .ok_or("origine temporelle absente")?;
            let now = Instant::now();
            if measured > now || now >= expires {
                return Err("relevé de frise périmé ou futur".into());
            }
            self.mtc.prepare(expires, launch)?;
            Ok(Ready {
                tag,
                first,
                expires,
            })
        };
        prepare().map_err(|e| format!("MTCOUT START #{tag} {e}"))
    }
}

#[cfg(test)]
#[path = "mtc_start_tests.rs"]
mod tests;
