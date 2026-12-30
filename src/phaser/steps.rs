//! The two-step waveform owns these settings. No changes to a shared PATTERN,
//! to the source levels, or to the time axis are needed to edit the steps.
use super::{hermite, Phaser, Slope};
use crate::pattern::Offset;

// Distinct from all explicit percentages, including an instantaneous
// transition at 0. Also the representation in the canonical proof.
const OFF: u8 = u8::MAX;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Steps {
    // With no width edit, both are zero. Otherwise the fraction of a
    // turn is first / (100 * beats), regardless of subsequent Measure edits.
    first: u16,
    beats: u8,
    transition: [u8; 2],
    slopes: [[Slope; 2]; 2],
    // Cached on edit. Selecting the historical sampler only needs one read.
    edited: bool,
}

impl Default for Steps {
    fn default() -> Self {
        Self {
            first: 0,
            beats: 0,
            transition: [OFF; 2],
            slopes: [[Slope::OFF; 2]; 2],
            edited: false,
        }
    }
}

impl Phaser {
    pub(crate) fn beats(&self) -> u8 {
        self.rhythm().beats(self.bpm)
    }

    pub(crate) fn split(&self) -> Option<(u16, u8)> {
        (self.steps.beats != 0).then_some((self.steps.first, self.steps.beats))
    }

    pub(crate) fn transitions(&self) -> [Option<u8>; 2] {
        self.steps.transition.map(|v| (v != OFF).then_some(v))
    }

    /// None preserves the original outgoing ramp (or chase). The first
    /// explicit transition changes both steps to incoming target semantics.
    pub(crate) fn incoming(&self) -> Option<[u8; 2]> {
        let pair = self.transitions();
        (pair != [None; 2]).then(|| pair.map(|t| t.unwrap_or(if self.smooth { 100 } else { 0 })))
    }

    // The editor validates the full set of targets before installing a
    // change, since two fixtures need not have the same measure.
    pub(crate) fn set_step_width(&mut self, second: bool, width: Option<u16>) {
        let (n, beats) = if let Some(n) = width {
            let beats = self.beats();
            let total = 100 * u16::from(beats);
            debug_assert!(n <= total);
            (if second { total - n } else { n }, beats)
        } else {
            (0, 0)
        };
        self.steps.first = n;
        self.steps.beats = beats;
        self.refresh_edits();
    }

    pub(crate) fn set_step_transition(&mut self, mask: [bool; 2], value: Option<u8>) {
        debug_assert!(value.is_none_or(|v| v <= 100));
        for (enabled, field) in mask.into_iter().zip(&mut self.steps.transition) {
            if enabled {
                *field = value.unwrap_or(OFF);
            }
        }
        self.refresh_edits();
    }

    pub(crate) fn set_slope(&mut self, mask: [bool; 2], decel: bool, slope: Slope) {
        for (enabled, field) in mask
            .into_iter()
            .zip(&mut self.steps.slopes[usize::from(decel)])
        {
            if enabled {
                *field = slope;
            }
        }
        self.refresh_edits();
    }

    pub(crate) fn slopes(&self, decel: bool) -> [Slope; 2] {
        self.steps.slopes[usize::from(decel)]
    }

    pub(crate) fn has_slopes(&self) -> bool {
        self.steps.slopes != [[Slope::OFF; 2]; 2]
    }

    fn refresh_edits(&mut self) {
        self.steps.edited =
            self.steps.beats != 0 || self.steps.transition != [OFF; 2] || self.has_slopes();
    }

    pub(super) fn edited(&self) -> bool {
        self.steps.edited
    }

    // Q plus eight base64url digits replaces "99:SMOOTH" in a proof.
    // Keeping the same maximum length matters for 64-item COOKPROOF pages.
    pub(super) fn append_steps(&self, out: &mut String) {
        const B64: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        let source = self.width as u8 | if self.smooth { 0x80 } else { 0 };
        let [hi, lo] = self.steps.first.to_be_bytes();
        let [a, b] = self.steps.transition;
        let head = u64::from_be_bytes([0, 0, source, self.steps.beats, hi, lo, a, b]);
        let mut word = u128::from(head);
        let digits = if self.has_slopes() {
            // A = same six bytes as Q, four ten-bit tangent codes and
            // compact speed/measure. Including tempo here keeps a 64-row
            // proof smaller than the previous worst-case Q + B + M form.
            out.push('A');
            for slope in self.steps.slopes.into_iter().flatten() {
                word = (word << 10) | u128::from(slope.code());
            }
            word = (word << 32)
                | (u128::from(self.bpm.hundredths()) << 7)
                | u128::from(self.bpm.measure().unwrap_or(0));
            20
        } else {
            out.push('Q');
            8
        };
        for i in (0..digits).rev() {
            out.push(char::from(B64[((word >> (6 * i)) & 63) as usize]));
        }
    }

    pub(super) fn sample_steps(&self, ticks: u128, offset: Option<Offset>) -> u16 {
        let (elapsed, turn) = self.rhythm().fraction(ticks, self.bpm, offset);
        let cycle = turn * 360;
        let phase = (elapsed * 360 + turn * u128::from(self.phase)) % cycle;
        let (first, beats) = self.split().unwrap_or((self.width, 1));
        let scale = 100 * u128::from(beats);
        let position = phase * scale;
        let edge = cycle * u128::from(first);
        // A zero-width step is instantaneous. At either end the other
        // branch owns the whole turn, so the selected span is positive.
        let (i, t, span) = if position < edge {
            (0, position, edge)
        } else {
            (1, position - edge, cycle * scale - edge)
        };
        let levels = [self.low, self.high];
        let (origin, elapsed, duration) = if let Some(incoming) = self.incoming() {
            let ramp = span * u128::from(incoming[i]);
            if t * 100 >= ramp {
                return levels[i];
            }
            (1 - i, t * 100, ramp)
        } else if self.smooth {
            (i, t, span)
        } else {
            return levels[i];
        };
        // Accel belongs to the departing level, Decel to the arrival.
        // This includes 2 -> 1, even when the transition is incoming.
        let (from, to) = (levels[origin], levels[1 - origin]);
        let accel = self.steps.slopes[0][origin];
        let decel = self.steps.slopes[1][1 - origin];
        if accel != Slope::OFF || decel != Slope::OFF {
            return hermite::sample(from, to, accel, decel, elapsed, duration);
        }
        // turn < 2^74. Even with phase, width, transition and full level,
        // 2^74 * 360 * 6400 * 100 * 65536 stays below 2^119.
        ((u128::from(from) * (duration - elapsed) + u128::from(to) * elapsed + duration / 2)
            / duration) as u16
    }
}
