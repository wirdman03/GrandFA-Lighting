//! Observe exactly one launched key without recomputing the edited tracking
//! chain. Both layers can be absent if the editor added a key after GO.
use super::*;
use relative::Adjustment;

fn level<T: ToString>(value: Option<T>) -> String {
    value.map_or_else(|| "-".into(), |n| n.to_string())
}

impl Engine {
    /// A single sample at the same instant as the local clock. Raw targets
    /// expose a linked preset update even on a paused envelope. During delay,
    /// evaluate local effects at zero and external clocks at their current time.
    /// The sample uses the mixer's actual pre-arbitration calculation.
    pub fn playing_track(
        &self,
        addr: &str,
        fixture: &str,
        attribute: &str,
        now: u64,
    ) -> Result<String> {
        let (sid, cue) = address(addr)?;
        let key = (id(fixture)?, attr(attribute)?);
        if addr != format!("{sid}:{cue}") || fixture != key.0.to_string() || attribute != key.1 {
            return Err("adresse, appareil ou attribut non canonique".into());
        }
        if !patch::has_attribute(&self.patch, key) {
            return Err("attribut absent du patch".into());
        }
        let s = self.mixer.sequences.get(&sid).ok_or("séquence absente")?;
        let p = s
            .live
            .as_ref()
            .filter(|p| p.cue == cue)
            .ok_or("cue hors lecture")?;
        let ticks = p.clock.position(now);
        let gain = self.sample_gain(sid, s, key, now);
        let a = if let Some(t) = p.tracks.get(&key) {
            let (kind, reference, offset) = match t.target {
                Value::Level(_) => ("LEVEL", 0, 0),
                Value::Effect(_) => ("EFFECT", 0, 0),
                Value::Pattern(n, ..) => ("PATTERN", n, 0),
                Value::Preset(n, d) => ("PRESET", n, d),
            };
            let elapsed = ticks.saturating_sub(hold::ticks(t.delay));
            let target = self.resolve_ticks(t.target, elapsed, now);
            let sample = level(self.sample_track(t, ticks, now, gain));
            format!(
                "{}:{}:{kind}:{reference}:{offset}:{target}:{sample}",
                t.fade, t.delay
            )
        } else {
            "-".into()
        };
        let r = if let Some(t) = p.changes.get(&key) {
            let (kind, reference, offset) = match t.target {
                Adjustment::Fixed(_) => ("LEVEL", 0, 0),
                Adjustment::Pattern(n, ..) => ("PATTERN", n, 0),
                Adjustment::Preset(n, d) => ("PRESET", n, d),
            };
            let elapsed = ticks.saturating_sub(hold::ticks(t.delay));
            let target = self.signed_ticks(t.target, elapsed, now);
            let sample = level(self.change_sample(t, ticks, now, gain));
            format!(
                "{}:{}:{kind}:{reference}:{offset}:{target}:{sample}",
                t.fade, t.delay
            )
        } else {
            "-".into()
        };
        let limit = p
            .limits
            .get(&key)
            .map(|(before, bound)| format!(" limit={before}:{bound}"))
            .unwrap_or_default();
        Ok(format!("cue={addr} key={fixture}@{attribute} order={} ticks={ticks} rate={} held={} gain={gain} a={a} r={r}{limit}",
            p.order, p.clock.rate(), u8::from(p.clock.held())))
    }
}
