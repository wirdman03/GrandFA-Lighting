use super::*;

const SENSE: Duration = Duration::from_millis(300);
const AGE: Duration = Duration::from_millis(250);
const LOSS: Duration = Duration::from_micros(CLOCK_TIMEOUT_US);

impl Listener {
    pub fn poll(&mut self, now: Instant) -> Batch<'_> {
        let mut poisoned = false;
        let mut guard = match self.shared.try_lock() {
            Ok(slots) => Some(slots),
            Err(TryLockError::WouldBlock) => None,
            Err(TryLockError::Poisoned(err)) => {
                poisoned = true;
                Some(err.into_inner())
            }
        };
        if let Some(slots) = guard.as_deref_mut() {
            let regression = self.last_poll.is_some_and(|at| now < at);
            self.last_poll = Some(now);
            // Releases from the former master precede all activity from the
            // new one, regardless of which slot either master occupied.
            for (previous, slot) in self.previous.iter_mut().zip(slots.iter()) {
                let Some(old) = *previous else { continue };
                if !slot
                    .as_ref()
                    .is_some_and(|s| s.device.is_some() && old.generation == s.identity.generation)
                {
                    old.release(&mut self.signals);
                    *previous = None;
                }
            }
            self.music.read(slots.tempo, &mut self.signals);
            for (previous, slot) in self.previous.iter_mut().zip(slots.iter_mut()) {
                let Some(source) = slot.as_mut() else {
                    continue;
                };
                if source.device.is_none() {
                    continue;
                }
                let before = self.signals.len();
                let result = if poisoned {
                    Err("contrôle MIDI interrompu")
                } else if regression {
                    Err("date du rendu MIDI régressive")
                } else {
                    source.drain(now, &mut self.signals, &mut self.stamps)
                };
                if let Err(why) = result {
                    // Never deliver a GO just read from a stream whose end
                    // was already known to be broken during the same poll.
                    self.signals.truncate(before);
                    source.identity.release(&mut self.signals);
                    source.retire(why, &mut self.retired);
                    *previous = None;
                } else {
                    *previous = Some(source.identity);
                }
            }
        }
        debug_assert!(self.signals.len() <= BATCH);
        Batch {
            _guard: guard,
            stamps: self.stamps.iter(),
            signals: self.signals.drain(..),
            _retired: self.retired.drain(..),
        }
    }
}

impl Source {
    fn retire(&mut self, why: &'static str, retired: &mut Vec<Input>) {
        self.fault = Some(why);
        if let Some(device) = self.device.take() {
            self.closed = device.stats();
            if self.closed.errors == 0 {
                self.closed.errors = 1;
            }
            retired.push(device);
        }
        self.reset();
        self.pending = None;
    }

    fn reset(&mut self) {
        self.stream.reset();
        self.recent = [(false, 0); 2];
        self.sense = false;
        self.clock.reset();
        self.clock_state = ClockState::default();
        self.clock_deadline = None;
        self.clock_floor = 0;
        self.epoch = None;
        self.resets = self.resets.saturating_add(1);
    }

    // An earlier quota may have left part of a packet in the hub. A
    // native queue failure in the meantime invalidates those bytes too.
    fn healthy(&mut self) -> std::result::Result<(), &'static str> {
        let Some(input) = &mut self.device else {
            return Err("entrée MIDI absente");
        };
        if input.stats().errors != 0 {
            if let Err(error) = input.try_recv() {
                let _ = self.detail.set(error);
            }
            return Err("entrée MIDI interrompue");
        }
        Ok(())
    }

    fn drain(
        &mut self,
        now: Instant,
        signals: &mut Vec<Signal>,
        stamps: &mut [u64; BATCH],
    ) -> std::result::Result<(), &'static str> {
        self.healthy()?;
        let end = signals.len() + MAX_SIGNALS;
        let mut packets = 0;
        for _ in 0..MAX_BYTES {
            if signals.len() >= end {
                break;
            }
            if self.pending.is_none() {
                if packets == MAX_PACKETS {
                    break;
                }
                let Some(input) = &mut self.device else {
                    return Err("entrée MIDI absente");
                };
                match input.try_recv() {
                    Ok(Some(packet)) => {
                        self.pending = Some((packet, 0));
                        packets += 1;
                    }
                    Ok(None) => {
                        self.expire(now, signals);
                        break;
                    }
                    Err(error) => {
                        let _ = self.detail.set(error);
                        return Err("entrée MIDI interrompue");
                    }
                }
            }
            let Some((packet, index)) = self.pending.as_mut() else {
                break;
            };
            let at = packet.at;
            if at > now {
                // The worker captured this after the render loop sampled now.
                self.expire(now, signals);
                break;
            }
            if now.saturating_duration_since(at) >= AGE {
                return Err("données MIDI périmées");
            }
            let first = *index == 0;
            let stamp = packet.remote_stamp();
            let byte = packet.as_bytes()[*index];
            *index += 1;
            if *index == packet.as_bytes().len() {
                self.pending = None;
            }
            if first {
                self.expire(at, signals);
                self.last = Some(at);
            }
            if let Some(event) = self.stream.push(byte) {
                if self.identity.mode.remote && matches!(event, Event::Remote(_)) {
                    // Note and CC always end with two data bytes. Their first
                    // byte is either an explicit status or, under running
                    // status, the key. Interleaved real-time bytes don't count.
                    let [(explicit, status), (_, key)] = self.recent;
                    stamps[signals.len()] =
                        stamp.min(key).min(if explicit { status } else { stamp });
                }
                self.event(event, at, signals);
            }
            if byte < 0xf8 {
                self.recent = [self.recent[1], (byte >= 0x80, stamp)];
            }
        }
        // When a quota stopped the drain, check further deadlines against
        // the timestamp of the next unread packet, not a newer wall time.
        self.healthy()
    }

    fn event(&mut self, event: Event, at: Instant, signals: &mut Vec<Signal>) {
        let Identity { source, mode, .. } = self.identity;
        match event {
            Event::Reset => {
                self.identity.release(signals);
                self.reset();
            }
            Event::ActiveSense => self.sense = true,
            Event::Remote(bytes) if mode.remote => signals.push(Signal::Remote(source, bytes)),
            Event::Quarter(bytes) if mode.master == Some(Master::Mtc) => {
                signals.push(Signal::Mtc(source, MtcBytes::Quarter(bytes)))
            }
            Event::Full(bytes) if mode.master == Some(Master::Mtc) => {
                signals.push(Signal::Mtc(source, MtcBytes::Full(bytes)))
            }
            Event::Start | Event::Continue | Event::Clock | Event::Spp(_) | Event::Stop
                if mode.master == Some(Master::Clock) =>
            {
                self.transport(event, at, signals)
            }
            _ => (),
        }
    }

    fn micros(&mut self, at: Instant) -> u64 {
        at.saturating_duration_since(*self.epoch.get_or_insert(at))
            .as_micros()
            .min(u64::MAX as u128) as u64
    }

    fn expire(&mut self, now: Instant, signals: &mut Vec<Signal>) {
        if let Some(deadline) = self.clock_deadline.filter(|at| *at <= now) {
            // Expire at the exact boundary. A later START captured before
            // this poll must still be able to re-arm the transport.
            let us = self.micros(deadline);
            if let Ok(state) = self.clock.status(us) {
                self.clock_state = state;
                self.clock_floor = us;
                self.clock_deadline = None;
                signals.push(Signal::Clock(
                    self.identity.source,
                    state,
                    ClockChange::Lost,
                ));
            }
        }
        if self.sense
            && self
                .last
                .is_some_and(|last| now.saturating_duration_since(last) >= SENSE)
        {
            self.identity.release(signals);
            self.reset();
        }
    }

    fn transport(&mut self, event: Event, at: Instant, signals: &mut Vec<Signal>) {
        let us = self.micros(at);
        let prior = self.clock_state;
        let active = matches!(prior.mode, ClockMode::Wait | ClockMode::Locked);
        if us < self.clock_floor
            || (event == Event::Clock && active && prior.last_us == Some(us))
            || self.clock.push(event, us).is_err()
        {
            self.invalid = self.invalid.saturating_add(1);
            return;
        }
        self.clock_floor = us;
        let Ok(state) = self.clock.status(us) else {
            return;
        };
        self.clock_state = state;
        let change = match event {
            Event::Start if !active => ClockChange::Start,
            Event::Continue if !active => ClockChange::Continue,
            Event::Stop if prior.mode != ClockMode::Stopped => ClockChange::Stop,
            Event::Spp(_) => ClockChange::Seek,
            Event::Clock if active => ClockChange::Tick,
            _ => return,
        };
        match change {
            ClockChange::Start | ClockChange::Continue | ClockChange::Tick => {
                // Use the follower’s microsecond grid for both timeout checks.
                self.clock_deadline = self
                    .epoch
                    .and_then(|epoch| epoch.checked_add(Duration::from_micros(us)))
                    .and_then(|aligned| aligned.checked_add(LOSS));
            }
            ClockChange::Stop => self.clock_deadline = None,
            _ => (),
        }
        signals.push(Signal::Clock(self.identity.source, state, change));
    }
}
