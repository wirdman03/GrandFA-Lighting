//! Passive, one-instant counterpart of the guarded WING.
use super::*;
use std::fmt::Write;
use std::ops::Bound::{Excluded, Unbounded};

// Stored labels are already canonical hex for at most 80 UTF-8 bytes.
// Base64 keeps 45 full names in a single printable reply below 8 KiB.
// Consume the hexadecimal nibbles directly, without a per-label allocation.
fn compact_label(out: &mut String, hex: &str) {
    const ALPHABET: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    if hex.is_empty() {
        out.push('-');
        return;
    }
    let start = out.len();
    let (mut bits, mut pending) = (0, 0_u32);
    for digit in hex.chars() {
        pending = (pending << 4) | digit.to_digit(16).unwrap();
        bits += 4;
        if bits >= 6 {
            bits -= 6;
            out.push(ALPHABET[((pending >> bits) & 63) as usize] as char);
        }
    }
    if bits != 0 {
        out.push(ALPHABET[((pending << (6 - bits)) & 63) as usize] as char);
        while (out.len() - start) % 4 != 0 {
            out.push('=');
        }
    }
}

impl Engine {
    /// Read the current page only. Keep the displayed cue and the playing
    /// cue distinct when the operator launched a different cue elsewhere.
    pub fn playback_bank(&self, now: u64) -> String {
        self.playback_window(PlaybackWindow::STANDARD, now)
    }

    pub fn playback_window(&self, window: PlaybackWindow, now: u64) -> String {
        let page = self.desk.page();
        let (first, last) = window.bounds();
        let assigned = self.desk.bindings.range((page, first)..=(page, last));
        let extended = window != PlaybackWindow::STANDARD;
        let mut out = String::with_capacity(if extended { 8192 } else { 2304 });
        if extended {
            write!(out, "wing={} ", window.0).unwrap();
        }
        write!(
            out,
            "page={page} master={} blind={} selected={} first={} assigned={}",
            self.master.unwrap_or(u16::MAX),
            u8::from(self.blind),
            self.selection.len(),
            self.selection.first().copied().unwrap_or(0),
            assigned.clone().count()
        )
        .unwrap();
        for (&position @ (_, slot), &(sid, cue)) in assigned {
            let seq = &self.mixer.sequences[&sid];
            let label = &seq.cues[&cue].name;
            let name = if label.is_empty() { "-" } else { label };
            let (active, state, total, left) =
                seq.live.as_ref().map_or((None, "IDLE", 0, 0), |p| {
                    (
                        Some(p.cue),
                        p.clock.state(),
                        p.transition,
                        p.transition.saturating_sub(p.clock.elapsed(now)),
                    )
                });
            // Pulse ownership stays private. SOLO takes visual precedence,
            // then the longest contact on this exact page and position.
            let (pulse, left_ms) = self
                .desk
                .pulses
                .get(&position)
                .into_iter()
                .chain(self.remote.page_pulses(page).filter(|p| p.slot == slot))
                .filter_map(|p| {
                    let elapsed = now.checked_sub(p.start)?;
                    let remain = p.length.checked_sub(elapsed)?;
                    (remain > 0).then_some((p.solo, remain))
                })
                .max()
                .map_or(("-", 0), |(solo, left)| {
                    (if solo { "SOLO" } else { "FLASH" }, left)
                });
            let remaining = self.desk.temp_left(position, sid, now);
            let (pulse, left_ms) = if left_ms == 0 && remaining != 0 {
                ("TEMP", remaining)
            } else {
                (pulse, left_ms)
            };
            write!(
                out,
                " S@{slot}@{sid}@{cue}@{name}@{}@{}@{}@{}@{}",
                CueField(active),
                seq.mode.label(),
                seq.priority.unwrap_or(100),
                seq.level(),
                u8::from(seq.soft)
            )
            .unwrap();
            write!(out, "@{state}@{total}@{left}@{pulse}@{left_ms}@").unwrap();
            if let Some((value, _)) = self.desk.samples.get(&slot) {
                write!(out, "{value}").unwrap();
            } else {
                out.push('-');
            }
            if extended {
                let current = active
                    .and_then(|n| seq.cues.get(&n))
                    .map_or("", |c| c.name.as_str());
                let (next, next_name) = if let Some(active) = active {
                    seq.cues
                        .range((Excluded(active), Unbounded))
                        .next()
                        .map_or((None, ""), |(&id, c)| (Some(id), c.name.as_str()))
                } else {
                    (Some(cue), label.as_str())
                };
                out.push('@');
                compact_label(&mut out, current);
                write!(out, "@{}@", CueField(next)).unwrap();
                compact_label(&mut out, next_name);
                let previous = active
                    .and_then(|n| seq.cues.range(..n).next_back())
                    .map(|(&id, _)| id);
                write!(out, "@{}@{}", CueField(previous), seq.transport_stamp).unwrap();
            }
        }
        out
    }
}
