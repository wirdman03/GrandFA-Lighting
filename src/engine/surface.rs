//! Bounded, stateless desk read. No transport tick, journal or mutable cursor.
use super::*;
use std::fmt::Write;

pub(super) const ATTRS: [&str; 7] = ["DIM", "PAN", "TILT", "R", "G", "B", "ZOOM"];
pub(super) const FIXTURES: usize = 16;
const POOLS: u16 = 12;
const WIDE_POOLS: u16 = 48;
const MAX_QUERY: usize =
    "SURFACE 18446744073709551615 32768 65535 65535 65535 65535 POOLS 48 EMITTERS".len();
const CUES: usize = 8;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Sampling {
    Original,
    White,
    Emitters,
}

impl Sampling {
    fn extra(self) -> &'static [&'static str] {
        match self {
            Self::Original => &[],
            Self::White => &["W"],
            Self::Emitters => &["W", "A", "LIME", "UV"],
        }
    }
}

struct Page {
    universe: u16,
    start: usize,
    base: u16,
    sequence: u16,
    cue_start: usize,
    pool_count: u16,
    sampling: Sampling,
}

fn canonical(word: &str) -> bool {
    !word.is_empty()
        && (word == "0" || !word.starts_with('0'))
        && word.bytes().all(|b| b.is_ascii_digit())
}

fn page(line: &str, tag: &str) -> Option<Page> {
    if line.len() > MAX_QUERY {
        return None;
    }
    let (line, sampling) = if let Some(body) = line.strip_suffix(" EMITTERS") {
        (body, Sampling::Emitters)
    } else if let Some(body) = line.strip_suffix(" RGBW") {
        (body, Sampling::White)
    } else {
        (line, Sampling::Original)
    };
    let (line, pool_count) = match line.strip_suffix(" POOLS 48") {
        Some(body) => (body, WIDE_POOLS),
        None => (line, POOLS),
    };
    let mut words = line.split(' ');
    if words.next()? != "SURFACE" || words.next()? != tag {
        return None;
    }
    let mut number = |low, high| {
        let word = words.next()?;
        let n = word.parse::<u16>().ok()?;
        (canonical(word) && (low..=high).contains(&n)).then_some(n)
    };
    let request = Page {
        universe: number(1, 32768)?,
        start: usize::from(number(0, u16::MAX)?),
        base: number(1, u16::MAX)?,
        sequence: number(1, u16::MAX)?,
        cue_start: usize::from(number(0, u16::MAX)?),
        pool_count,
        sampling,
    };
    words.next().is_none().then_some(request)
}

fn levels(out: &mut String, sampling: Sampling, values: impl IntoIterator<Item = Option<u16>>) {
    for (i, v) in values.into_iter().enumerate() {
        // Keep every value at full precision. Eleven fixed 3-byte fields
        // leave room for 16 names and 48 pool entries within the 8 KiB limit.
        // The first digit is always A..P, so --- is unambiguously absent.
        if sampling == Sampling::Emitters {
            const RADIX: &[u8; 64] =
                b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
            if let Some(n) = v {
                for shift in [12, 6, 0] {
                    out.push(char::from(RADIX[usize::from((n >> shift) & 63)]));
                }
            } else {
                out.push_str("---");
            }
            continue;
        }
        if sampling == Sampling::White {
            match v {
                Some(n) => write!(out, "{n:04X}").unwrap(),
                None => out.push_str("----"),
            }
            continue;
        }
        if i != 0 {
            out.push(',');
        }
        if let Some(n) = v {
            write!(out, "{n}").unwrap();
        } else {
            out.push('-');
        }
    }
}

impl Engine {
    pub fn surface_view(&self, line: &str, revision: u64, now: u64) -> Result<String> {
        let (line, extended) = crate::cue_number::read_version(line);
        let tag = line
            .split_whitespace()
            .nth(1)
            .filter(|v| v.len() <= 20 && canonical(v) && *v != "0" && v.parse::<u64>().is_ok())
            .ok_or("SURFACE #0 numéro de requête invalide")?;
        let p = page(line, tag).ok_or_else(|| format!("SURFACE #{tag} page invalide"))?;
        // Keep the seven original indices, including ZOOM at 6, also used
        // by SURFLAYER. Extra emitters share the RGB sample instant.
        let extra = p.sampling.extra();
        let attrs = ATTRS.into_iter().chain(extra.iter().copied());
        // The 5,497-byte integer envelope (OK and CRLF included) grows
        // by up to three bytes for each of 48+8+1 visible cue numbers.
        // Each optional L1 label adds at most 161 bytes. Check the actual
        // response below, never truncate a label or return a partial sheet.
        let mut out = String::with_capacity(if p.pool_count == WIDE_POOLS {
            5700
        } else {
            4096
        });
        let addresses = self.addresses.range((p.universe, 0)..=(p.universe, 511));
        let total = addresses.clone().count();
        let seq = self.mixer.sequences.get(&p.sequence);
        let active = CueField(seq.and_then(|s| s.live.as_ref()).map(|play| play.cue));
        let first = self.selection.first().copied().unwrap_or(0);
        write!(out, "SURFACE #{tag} revision={revision} universe={} start={} total={total} base={} sequence={} cue_start={}",
            p.universe, p.start, p.base, p.sequence, p.cue_start).unwrap();
        // Echo the requested width even at 65535 where both pages have
        // just one row. Preserve the old header byte for byte otherwise.
        if p.pool_count == WIDE_POOLS {
            write!(out, " pools={}", p.pool_count).unwrap();
        }
        match p.sampling {
            Sampling::Original => {}
            Sampling::White => out.push_str(" rgbw=1"),
            Sampling::Emitters => {
                write!(out, " emitters=1 muted={}", u8::from(self.program_muted)).unwrap()
            }
        }
        let absolute = self.programmer.active_count();
        let relative = self.layers.programmer.active_count();
        let inactive = self.programmer.len() + self.layers.programmer.len() - absolute - relative;
        write!(
            out,
            " activity={absolute},{relative},{inactive},{} cells=",
            self.clear_label()
        )
        .unwrap();
        let page = addresses.skip(p.start).take(FIXTURES);
        if total <= p.start {
            out.push('-');
        }
        for (_, &id) in page.clone() {
            out.push(if self.patch[&id].profile.virtual_dim() {
                '1'
            } else {
                '0'
            });
            for attr in attrs.clone() {
                let key = (id, attr);
                let status =
                    self.programmer.marker(&key) | (self.layers.programmer.marker(&key) << 2);
                out.push(b"0123456789AB"[usize::from(status)] as char);
            }
        }
        write!(
            out,
            " cue_total={} active={active} mode={} priority={} fader={}",
            seq.map_or(0, |s| s.cues.len()),
            seq.map_or("-", |s| s.mode.label()),
            seq.map_or(0, |s| s.priority.unwrap_or(100)),
            seq.map_or(0, |s| s.level())
        )
        .unwrap();
        write!(
            out,
            " master={} blind={} selected={} first={first} programmer=",
            self.master.unwrap_or(u16::MAX),
            u8::from(self.blind),
            self.selection.len()
        )
        .unwrap();
        // The editing programmer, including in blind. A free effect has
        // no live origin in the blind workspace and starts at phase zero.
        levels(
            &mut out,
            p.sampling,
            attrs.clone().map(|a| {
                let k = (first, a);
                let v = *self.programmer.get(&k)?;
                Some(self.program_level(k, v, now, self.blind))
            }),
        );

        let mut ranks: Map<_, _> = page.clone().map(|(_, &id)| (id, 0)).collect();
        let mut missing = ranks.len();
        for (rank, id) in self.selection.iter().enumerate() {
            if missing == 0 {
                break;
            }
            if let Some(r) = ranks.get_mut(id) {
                *r = rank + 1;
                missing -= 1;
            }
        }
        for (&(_, address), &id) in page {
            let f = &self.patch[&id];
            let token = f.profile.token();
            let mode = if token.contains('=') { "CUSTOM" } else { token };
            write!(out, " F@{id}@{}@{mode}@{}@", address + 1, ranks[&id]).unwrap();
            let mut values = [None; ATTRS.len() + 4];
            for (slot, a) in values.iter_mut().zip(attrs.clone()) {
                *slot = f
                    .profile
                    .width(a)
                    .map(|_| self.output((id, a), now, false).0);
            }
            // As in render(), the virtual master belongs after calibration
            // on additive outputs. Keep the 16-bit value before byte packing.
            if f.profile.virtual_dim() {
                let gain = values[0].unwrap();
                for (attr, value) in attrs.clone().zip(&mut values) {
                    if crate::profiles::additive(attr) {
                        *value = value.map(|v| mixer::scale(v, gain));
                    }
                }
            }
            levels(
                &mut out,
                p.sampling,
                values.into_iter().take(ATTRS.len() + extra.len()),
            );
            f.append_library_label(&mut out);
        }
        for id in p.base..=p.base.saturating_add(p.pool_count - 1) {
            let count = self.groups.get(&id).map_or(0, Vec::len);
            write!(out, " P@{id}@{count}@").unwrap();
            if let Some((attr, v)) = self.presets.get(&id) {
                write!(out, "{attr}@{v}").unwrap();
            } else if let Some((attr, v)) = self.layers.presets.get(&id) {
                write!(out, "REL:{attr}@{v}").unwrap();
            } else {
                out.push_str("-@-");
            }
            let pool = self.mixer.sequences.get(&id);
            write!(
                out,
                "@{}@{}",
                pool.map_or(0, |s| s.cues.len()),
                CueField(pool.and_then(|s| s.live.as_ref()).map(|play| play.cue))
            )
            .unwrap();
        }
        if let Some(seq) = seq.filter(|s| p.cue_start < s.cues.len()) {
            // Positions are ordinals, not cue IDs. Find the window from
            // the nearer end without copying the sheet or keeping a cursor.
            let mut keys = seq.cues.keys();
            let back = seq.cues.len() - p.cue_start - 1;
            let first = if back < p.cue_start {
                keys.nth_back(back)
            } else {
                keys.nth(p.cue_start)
            };
            let &first = first.expect("cue offset within the sheet");
            for (id, cue) in seq.cues.range(first..).take(CUES) {
                let name = if cue.name.is_empty() { "-" } else { &cue.name };
                let follow = cue.follow.map_or_else(|| "-".into(), |ms| ms.to_string());
                let video = cue.mapper_cue.map_or_else(|| "-".into(), |n| n.to_string());
                write!(
                    out,
                    " C@{id}@{name}@{}@{}@{follow}@{video}",
                    cue.delay, cue.fade
                )
                .unwrap();
            }
        }
        if out.len() + "OK \r\n".len() >= 8192 {
            return Err(format!("SURFACE #{tag} réponse trop longue"));
        }
        crate::cue_number::numeric_view(extended, out, "SURFACE", tag)
    }
}
