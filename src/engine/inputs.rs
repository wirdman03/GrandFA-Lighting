//! Delegated input bus. External forwards are declarations for validation
//! only, never a request to retransmit or re-inject a packet.
use super::*;
use crate::wire;
mod pixels;
mod route_mix;
pub use pixels::PixelSignal;

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord)]
enum Source {
    Art(u16),
    Usb(u16),
    Sacn([u8; 16]),
}
fn bytes<const N: usize>(s: &str) -> Result<[u8; N]> {
    if s.len() != N * 2 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(format!("{N} octets hex attendus"));
    }
    let mut data = [0; N];
    for (i, b) in data.iter_mut().enumerate() {
        *b = u8::from_str_radix(&s[i * 2..i * 2 + 2], 16).map_err(|_| "octet incorrect")?
    }
    Ok(data)
}
impl Source {
    fn parse(protocol: &str, source: &str) -> Result<Self> {
        match protocol {
            "ARTNET" => Ok(Self::Art(id(source)?)),
            "USB" => Ok(Self::Usb(id(source)?)),
            "SACN" => {
                let cid = bytes(source)?;
                if cid == wire::LAB_CID {
                    return Err("boucle sACN interne".into());
                }
                if cid == [0; 16] {
                    Err("CID nul".into())
                } else {
                    Ok(Self::Sacn(cid))
                }
            }
            _ => Err("protocole ARTNET, SACN ou USB attendu".into()),
        }
    }
    fn label(&self) -> String {
        match self {
            Self::Art(id) => format!("ARTNET:{id}"),
            Self::Usb(id) => format!("USB:{id}"),
            Self::Sacn(cid) => {
                use std::fmt::Write;
                cid.iter().fold("SACN:".into(), |mut s, b| {
                    write!(s, "{b:02X}").unwrap();
                    s
                })
            }
        }
    }
    fn frame(&self, data: &str) -> Result<(u16, u8, u8, [u8; 512], bool)> {
        match self {
            Self::Usb(_) => Err("les trames USB proviennent du port armé".into()),
            Self::Art(_) => {
                let p = bytes::<530>(data)?;
                let u = u16::from_le_bytes([p[14], p[15]]);
                if u >= 32768 || p[12] == 0 {
                    return Err("univers ou compteur ArtDmx invalide".into());
                }
                let slots = p[18..].try_into().unwrap();
                if wire::art_dmx(u + 1, p[12], &slots) != p {
                    return Err("profil ArtDmx invalide".into());
                }
                Ok((u + 1, p[12], 100, slots, false))
            }
            Self::Sacn(cid) => {
                let p = bytes::<638>(data)?;
                let u = u16::from_be_bytes([p[113], p[114]]);
                let slots = p[126..].try_into().unwrap();
                let mut expected = wire::sacn_data(u, p[111], p[108], *cid, &slots)?;
                // The peer's source name is descriptive. The CID is the routing identity.
                expected[44..108].copy_from_slice(&p[44..108]);
                let ended = p[112] == 0x40;
                if ended {
                    expected[112] = 0x40;
                }
                if expected != p {
                    return Err("CID, structure ou options sACN incorrects".into());
                }
                Ok((u, p[111], p[108], slots, ended))
            }
        }
    }
}
#[derive(Clone, Copy, PartialEq, Eq)]
struct Sample {
    at: u64,
    // Stream termination advances the packet reference, never the last level.
    packet_at: u64,
    sequence: u8,
    value: u16,
    network_priority: u8,
    ended: Option<u64>,
}
// A short packet can advance the counter without refreshing the last
// complete level, its network priority or its receipt in ROUTES.
#[derive(Clone, Copy, Default)]
struct PacketOrder {
    at: u64,
    previous: Option<u8>,
}

impl PacketOrder {
    fn accept(&mut self, now: u64, seq: u8, source: &Source) -> bool {
        // USB counters are synthesized from the last complete sample.
        if matches!(source, Source::Usb(_)) {
            return true;
        }
        if let Some(previous) = self.previous {
            let Some(age) = now.checked_sub(self.at) else {
                return false;
            };
            let stale = if matches!(source, Source::Art(_)) {
                age < wire::ARTNET_IDLE_MS && wire::artnet_gap(previous, seq).is_none()
            } else {
                age < wire::SACN_LOSS_MS && wire::sacn_gap(previous, seq).is_none()
            };
            if stale {
                return false;
            }
        }
        self.at = now;
        self.previous = Some(seq);
        true
    }
}

// One-shot state, never part of ROUTE, a patch fingerprint, or the journal.
// No wall-clock timer: the first accepted, complete level starts the rise.
#[derive(Clone, Copy, Default)]
struct Recovery {
    retired: Option<u64>,
    start: u64,
    duration: u64,
}

struct Binding {
    universe: u16,
    slot: usize,
    width: usize,
    rank: u8,
    hold: u64,
    fade: u64,
    last: Option<Sample>,
    order: PacketOrder,
    recovery: Recovery,
}

const DEFAULT_HOLD: u64 = 250;
const DEFAULT_FADE: u64 = 500;
const FRAME_MS: u64 = 25;

#[derive(Clone, Copy)]
enum Phase {
    Armed,
    Clock,
    Live,
    Hold,
    Return(u64, &'static str),
    Lost(&'static str),
}

impl Phase {
    fn labels(self) -> (&'static str, &'static str) {
        match self {
            Self::Armed => ("ARMED", "-"),
            Self::Clock => ("CLOCK", "CLOCK"),
            Self::Live => ("LIVE", "-"),
            Self::Hold => ("HOLD", "-"),
            Self::Return(_, reason) => ("RETURN", reason),
            Self::Lost(reason) => ("LOST", reason),
        }
    }

    fn active(self) -> bool {
        matches!(self, Self::Live | Self::Hold | Self::Return(..))
    }
}

impl Binding {
    fn legacy(route: &crate::video::Route) -> Self {
        Self {
            universe: route.universe,
            slot: route.slot,
            width: route.width,
            rank: 0,
            hold: DEFAULT_HOLD,
            fade: DEFAULT_FADE,
            order: PacketOrder::default(),
            recovery: Recovery::default(),
            last: route.sample.map(|(at, sequence, value)| Sample {
                at,
                packet_at: at,
                sequence,
                value,
                network_priority: 100,
                ended: None,
            }),
        }
    }

    fn phase(&self, now: u64) -> Phase {
        let Some(s) = self.last else {
            return Phase::Armed;
        };
        if now < s.packet_at {
            return Phase::Clock;
        }
        // Durations remain correct even when a deadline exceeds u64::MAX.
        let age = now - s.at;
        let (elapsed, reason) = if let Some(end) = s.ended.filter(|t| t - s.at <= self.hold) {
            (now - end, "END")
        } else if age >= self.hold {
            (age - self.hold, "TIMEOUT")
        } else if age < FRAME_MS {
            return Phase::Live;
        } else {
            return Phase::Hold;
        };
        if elapsed < self.fade {
            Phase::Return(elapsed, reason)
        } else {
            Phase::Lost(reason)
        }
    }

    fn rearm(&mut self) {
        self.recovery = Recovery {
            retired: self
                .recovery
                .retired
                .max(self.last.take().map(|s| s.packet_at)),
            ..Recovery::default()
        };
        self.order = PacketOrder::default();
    }
    fn rise(&self, now: u64, returning: Option<u64>) -> Option<(u64, u64)> {
        let Recovery {
            start, duration, ..
        } = self.recovery;
        if duration == 0 {
            return None;
        }
        // Freeze the incoming weight at the first loss, including when the
        // first render falls well inside a return or near u64::MAX.
        let elapsed = now - returning.unwrap_or(0) - start;
        (elapsed < duration).then_some((elapsed, duration))
    }

    fn end(&mut self, now: u64, seq: u8, source: &Source) -> bool {
        let Some(s) = self.last.as_mut() else {
            return false;
        };
        if !self.order.accept(now, seq, source) {
            return false;
        }
        s.sequence = seq;
        s.packet_at = now;
        s.ended.get_or_insert(now);
        true
    }
    fn accept(&mut self, now: u64, seq: u8, net: u8, slots: &[u8], source: &Source) -> bool {
        if self.recovery.duration != 0 && now < self.recovery.start {
            return false;
        }
        if let Some(s) = self.last {
            // Resetting a counter cannot grant or renew an expired route.
            if now < s.at || s.ended.is_some() || now - s.at >= self.hold {
                return false;
            }
        }
        // Preserve the ArtDmx first-level contract: an armed route without
        // a complete sample has no local cursor yet. The socket always
        // checks the whole stream, including short packets.
        let complete = self.slot + self.width <= slots.len();
        if !complete && self.last.is_none() && matches!(source, Source::Art(_)) {
            return false;
        }
        if !self.order.accept(now, seq, source) || !complete {
            return false;
        }
        let value = if self.width == 1 {
            slots[self.slot] as u16 * 257
        } else {
            u16::from_be_bytes([slots[self.slot], slots[self.slot + 1]])
        };
        if self.last.is_none() {
            self.recovery.start = now;
        }
        self.last = Some(Sample {
            at: now,
            packet_at: now,
            sequence: seq,
            value,
            network_priority: net,
            ended: None,
        });
        true
    }
}
struct Layer<'a> {
    priority: (u8, u8, &'a Source),
    sample: Sample,
    elapsed: Option<u64>,
    fade: u64,
    rise: Option<(u64, u64)>,
}

impl Layer<'_> {
    fn weight(&self) -> (u64, u64) {
        let (mut weight, mut total) = self.rise.unwrap_or((1, 1));
        if let Some(t) = self.elapsed {
            // Only a nonempty return interval reaches this branch (t < fade).
            weight *= self.fade - t;
            total *= self.fade;
        }
        (weight, total)
    }

    fn blend(&self, fallback: u16) -> u16 {
        let (weight, total) = self.weight();
        if weight == total {
            return self.sample.value;
        }
        // Both durations are bounded by 10 000. Round the product once.
        ((u64::from(self.sample.value) * weight
            + u64::from(fallback) * (total - weight)
            + total / 2)
            / total) as u16
    }
}

fn layers(sources: &Map<Source, Binding>, now: u64) -> impl Iterator<Item = Layer<'_>> {
    sources.iter().filter_map(move |(src, route)| {
        let sample = route.last?;
        let elapsed = match route.phase(now) {
            Phase::Live | Phase::Hold => None,
            Phase::Return(t, _) => Some(t),
            _ => return None,
        };
        Some(Layer {
            priority: (route.rank, sample.network_priority, src),
            sample,
            elapsed,
            fade: route.fade,
            rise: route.rise(now, elapsed),
        })
    })
}

#[derive(Default)]
pub(super) struct Bus {
    routes: Map<Key, Map<Source, Binding>>,
    by_input: Map<(Source, u16), BTreeSet<Key>>,
    forwards: BTreeSet<(u16, u16)>,
}
impl Bus {
    pub(super) fn has_routes(&self) -> bool {
        !self.routes.is_empty()
    }

    // Count before sampling. A fixture-page read must be able to decline
    // a large fan-in without sorting the routes or inspecting packets.
    pub(super) fn source_count(&self, key: Key) -> usize {
        self.routes.get(&key).map_or(0, Map::len)
    }

    fn forget_index(&mut self, source: Source, universe: u16, k: Key) {
        let input = (source, universe);
        if let Some(keys) = self.by_input.get_mut(&input) {
            keys.remove(&k);
            if keys.is_empty() {
                self.by_input.remove(&input);
            }
        }
    }

    fn register(&mut self, k: Key, source: Source, binding: Binding) {
        let u = binding.universe;
        if let Some(old) = self
            .routes
            .entry(k)
            .or_default()
            .insert(source.clone(), binding)
        {
            self.forget_index(source.clone(), old.universe, k);
        }
        self.by_input.entry((source, u)).or_default().insert(k);
    }

    fn receive(
        &mut self,
        source: Source,
        u: u16,
        seq: u8,
        priority: u8,
        slots: Option<&[u8]>,
        now: u64,
    ) -> usize {
        let input = (source, u);
        let Some(keys) = self.by_input.get(&input) else {
            return 0;
        };
        let mut count = 0;
        for k in keys {
            let Some(r) = self.routes.get_mut(k).and_then(|m| m.get_mut(&input.0)) else {
                continue;
            };
            debug_assert_eq!(r.universe, u);
            // A short USB frame never advances an absent slot's reference.
            let seq = if matches!(input.0, Source::Usb(_)) {
                r.last.map_or(1, |s| s.sequence.wrapping_add(1))
            } else {
                seq
            };
            let accepted = match slots {
                Some(data) => r.accept(now, seq, priority, data, &input.0),
                None => r.end(now, seq, &input.0),
            };
            count += usize::from(accepted);
        }
        count
    }
    pub fn uses(&self, u: u16) -> bool {
        self.routes
            .values()
            .any(|m| m.values().any(|r| r.universe == u))
    }
    fn forwards_from(&self, universe: u16) -> bool {
        self.forwards
            .range((universe, 0)..=(universe, u16::MAX))
            .next()
            .is_some()
    }
    pub fn contains(&self, k: &Key) -> bool {
        self.routes.contains_key(k)
    }
    pub fn carry(&mut self, old: &Self) {
        for (k, sources) in &mut self.routes {
            for (src, r) in sources {
                if let Some(prev) = old.routes.get(k).and_then(|m| m.get(src)) {
                    if (r.universe, r.slot, r.width, r.rank, r.hold, r.fade)
                        == (
                            prev.universe,
                            prev.slot,
                            prev.width,
                            prev.rank,
                            prev.hold,
                            prev.fade,
                        )
                    {
                        r.last = prev.last;
                        r.order = prev.order;
                        r.recovery = prev.recovery;
                    }
                }
            }
        }
    }
    pub fn mix(&self, k: Key, now: u64, base: u16, trace: bool) -> Option<(u16, String)> {
        let sources = self.routes.get(&k)?;
        let top = layers(sources, now).max_by_key(|l| l.priority)?;
        let returning = top.elapsed.is_some();
        let level = if (returning || top.rise.is_some()) && sources.len() > 1 {
            // Each lower layer may itself be returning, at its own rate.
            let mut active: Vec<_> = layers(sources, now).collect();
            active.sort_unstable_by_key(|l| l.priority);
            active.iter().fold(base, |value, layer| layer.blend(value))
        } else {
            top.blend(base)
        };
        Some((
            level,
            if trace {
                let mut owner = format!(
                    "VIDEO:{} age_ms={} returning={returning}",
                    top.priority.2.label(),
                    now - top.sample.at
                );
                if let Some((elapsed, duration)) = top.rise {
                    use std::fmt::Write;
                    write!(owner, " rise_ms={elapsed}/{duration}").unwrap();
                }
                owner
            } else {
                String::new()
            },
        ))
    }
}

const MAX_FORWARDS: usize = 1024;

#[derive(Clone, Copy)]
enum Edit<'a> {
    Forward(u16, u16),
    Route(Key, Option<&'a Source>, u16),
    Pixels(&'a Source, &'a Map<Key, u16>),
    Patch(&'a Map<u16, Fixture>),
    Cell(u16, u16),
}

// Keep DIM propagation as its own node. A parent drives every descendant,
// possibly in another universe. It does not carry PAN or other attributes.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Node {
    Universe(u16),
    Dim(u16),
}

#[derive(Default)]
struct Graph(Map<Node, BTreeSet<Node>>);
impl Graph {
    fn edge(&mut self, from: Node, to: Node) {
        self.0.entry(from).or_default().insert(to);
    }

    // Iterative DFS so a long, valid external chain never consumes the stack.
    fn check(&self) -> Result<()> {
        let mut done = BTreeSet::new();
        let mut visiting = BTreeSet::new();
        let mut path = Vec::new();
        let mut stack = Vec::new();
        for &root in self.0.keys() {
            stack.push((root, false));
            while let Some((node, leaving)) = stack.pop() {
                if leaving {
                    path.pop();
                    visiting.remove(&node);
                    done.insert(node);
                    continue;
                }
                if done.contains(&node) {
                    continue;
                }
                if !visiting.insert(node) {
                    let mut names: Vec<_> = path
                        .iter()
                        .skip_while(|&&v| v != node)
                        .chain(std::iter::once(&node))
                        .take(13)
                        .map(|n| match n {
                            Node::Universe(u) => format!("U{u}"),
                            Node::Dim(i) => format!("DIM{i}"),
                        })
                        .collect();
                    if names.len() == 13 {
                        names[12] = "...".into();
                    }
                    return Err(format!("boucle de renvoi {}", names.join(" -> ")));
                }
                path.push(node);
                stack.push((node, true));
                if let Some(next) = self.0.get(&node) {
                    stack.extend(next.iter().rev().map(|&n| (n, false)));
                }
            }
        }
        Ok(())
    }
}

impl Engine {
    pub(super) fn validate_input_patch(&self, added: &Map<u16, Fixture>) -> Result<()> {
        self.validate_graph(Edit::Patch(added))
    }

    pub(super) fn validate_input_cell(&self, parent: u16, child: u16) -> Result<()> {
        self.validate_graph(Edit::Cell(parent, child))
    }

    pub(super) fn validate_video_route(&self, key: Key, universe: u16) -> Result<()> {
        self.validate_graph(Edit::Route(key, None, universe))
    }

    fn validate_graph(&self, edit: Edit<'_>) -> Result<()> {
        use Node::{Dim, Universe};
        // Input and output universes are already disjoint. Without external
        // forwards the original direct checks suffice, including old journals.
        if self.bus.forwards.is_empty() && !matches!(edit, Edit::Forward(..)) {
            return Ok(());
        }
        // The existing graph is acyclic. A new edge needs an incoming path
        // to its source and an outgoing path from its destination to close a
        // cycle. Avoid rebuilding the graph when either endpoint rules it out.
        match edit {
            Edit::Forward(from, to)
                if from != to
                    && !self.bus.forwards_from(to)
                    && !self.bus.uses(to)
                    && !self.video.values().any(|r| r.universe == to) =>
            {
                return Ok(())
            }
            Edit::Route(_, _, input) if !self.bus.forwards.iter().any(|&(_, to)| to == input) => {
                return Ok(())
            }
            Edit::Patch(added)
                if added.iter().all(|(id, f)| {
                    self.patch
                        .get(id)
                        .is_none_or(|old| old.universe == f.universe)
                        || !self.bus.forwards_from(f.universe)
                }) =>
            {
                return Ok(())
            }
            _ => {}
        }
        let output = |i: u16| {
            let changed = match edit {
                Edit::Patch(added) => added.get(&i),
                _ => None,
            };
            Universe(changed.unwrap_or_else(|| &self.patch[&i]).universe)
        };
        let mut graph = Graph::default();
        for &(from, to) in &self.bus.forwards {
            graph.edge(Universe(from), Universe(to));
        }
        if let Edit::Forward(from, to) = edit {
            graph.edge(Universe(from), Universe(to));
        }
        // Include every declared route, even while lost, hidden by a stronger
        // source, masked by the programmer or inhibited by a group master.
        let mut dim = false;
        let mut add = |key: Key, universe: u16| {
            if key.1 == "DIM" {
                dim = true;
                graph.edge(Universe(universe), Dim(key.0));
                graph.edge(Dim(key.0), output(key.0));
            } else {
                graph.edge(Universe(universe), output(key.0));
            }
        };
        for (&key, routes) in &self.bus.routes {
            for (src, route) in routes {
                if !matches!(edit, Edit::Route(k, Some(s), _) if k == key && s == src)
                    && !matches!(edit, Edit::Pixels(s, keys) if s == src && keys.contains_key(&key))
                {
                    add(key, route.universe);
                }
            }
        }
        for (&key, route) in &self.video {
            if !matches!(edit, Edit::Route(k, None, _) if k == key) {
                add(key, route.universe);
            }
        }
        if let Edit::Route(key, _, universe) = edit {
            add(key, universe);
        }
        if let Edit::Pixels(_, keys) = edit {
            for (&key, &input) in keys {
                add(key, input);
            }
        }
        if dim {
            for &child in self.patch.keys() {
                let parent = match edit {
                    Edit::Cell(p, c) if child == c => Some(p),
                    _ => self.parent(child),
                };
                if let Some(parent) = parent {
                    graph.edge(Dim(parent), Dim(child));
                    graph.edge(Dim(child), output(child));
                }
            }
        }
        graph.check()
    }

    fn route_row(
        &self,
        key: Key,
        src: Option<&Source>,
        route: &Binding,
        winning: bool,
        now: u64,
    ) -> String {
        let source = src.map_or_else(|| "VIDEO@-".to_owned(), |s| s.label().replace(':', "@"));
        let phase = route.phase(now);
        let (state, reason) = phase.labels();
        let owner = u8::from(
            winning
                && phase.active()
                && self.overrides.value(key, now).is_none()
                && self.output_programmer(key).is_none()
                && self.moment_level(key, now).is_none()
                && !self.upper_owns(key, now),
        );
        let priority = route
            .last
            .map_or_else(|| "-".into(), |s| s.network_priority.to_string());
        let data = route.last.map_or_else(
            || "-@-@-@-".into(),
            |s| {
                let age = if matches!(phase, Phase::Clock) {
                    "-".into()
                } else {
                    (now - s.at).to_string()
                };
                format!("{age}@{}@{}@{}", s.sequence, s.packet_at, s.value)
            },
        );
        format!(
            " R@{}@{}@{source}@{}@{}@{}@{}@{}@{priority}@{}@{}@{state}@{owner}@{data}@{reason}",
            key.0,
            key.1,
            route.universe,
            route.slot + 1,
            route.width,
            self.patch[&key.0].universe,
            route.rank,
            route.hold,
            route.fade
        )
    }

    fn route_page(&self, start: usize, tag: u64, now: u64) -> String {
        use std::fmt::Write;
        const PAGE: usize = 16;
        let total = self.bus.routes.values().map(Map::len).sum::<usize>()
            + self.video.len()
            + self.bus.forwards.len();
        let end = start.saturating_add(PAGE);
        let next = if end < total {
            end.to_string()
        } else {
            "-".into()
        };
        let mut text = format!("ROUTES {start} #{tag} total={total} next={next}");
        let mut skip = start;
        let mut left = PAGE;
        for (&key, routes) in &self.bus.routes {
            if skip >= routes.len() {
                skip -= routes.len();
                continue;
            }
            let winner = layers(routes, now)
                .max_by_key(|l| l.priority)
                .map(|l| l.priority.2);
            for (src, route) in routes.iter().skip(skip).take(left) {
                text.push_str(&self.route_row(key, Some(src), route, winner == Some(src), now));
                left -= 1;
            }
            if left == 0 {
                return text;
            }
            skip = 0;
        }
        for (&key, route) in self.video.iter().skip(skip).take(left) {
            text.push_str(&self.route_row(key, None, &Binding::legacy(route), true, now));
            left -= 1;
        }
        skip = skip.saturating_sub(self.video.len());
        for (from, to) in self.bus.forwards.iter().skip(skip).take(left) {
            write!(text, " F@{from}@{to}").unwrap();
        }
        text
    }

    pub fn usb_bound(&self, source: u16, universe: u16) -> bool {
        self.bus
            .by_input
            .contains_key(&(Source::Usb(source), universe))
    }
    pub fn receive_usb(&mut self, source: u16, universe: u16, slots: &[u8], now: u64) -> usize {
        if slots.len() > 512 {
            return 0;
        }
        self.bus
            .receive(Source::Usb(source), universe, 0, 100, Some(slots), now)
    }

    /// Ingest one validated ArtDmx payload. Universe numbers start at 1 here.
    pub fn receive_artnet(
        &mut self,
        source: u16,
        universe: u16,
        seq: u8,
        slots: &[u8],
        now: u64,
    ) -> usize {
        if !(2..=512).contains(&slots.len()) || slots.len() % 2 != 0 {
            return 0;
        }
        self.bus
            .receive(Source::Art(source), universe, seq, 100, Some(slots), now)
    }

    /// A stream termination carries a sequence, never a replacement value.
    pub fn receive_sacn(
        &mut self,
        cid: [u8; 16],
        universe: u16,
        seq: u8,
        priority: u8,
        slots: Option<&[u8]>,
        now: u64,
    ) -> usize {
        if priority > 200 || slots.is_some_and(|data| data.len() > 512) {
            return 0;
        }
        self.bus
            .receive(Source::Sacn(cid), universe, seq, priority, slots, now)
    }

    /// Called by ROUTEREARM only after the live journal revision has matched.
    /// Raw REARM keeps its old syntax. No macro or replay can opt into RISE.
    pub fn route_rearm(&mut self, command: &str, now: u64) -> Result<String> {
        let upper = command.to_ascii_uppercase();
        let words: Vec<_> = upper.split_whitespace().collect();
        let ["REARM", i, a, proto, src, "RISE", ms, "IF", at, seq, value] = words.as_slice() else {
            return match words.as_slice() {
                ["REARM", _, _] | ["REARM", _, _, _, _] => self.apply(command, now),
                _ => {
                    Err("REARM ID attribut protocole source RISE ms IF date compteur valeur".into())
                }
            };
        };
        let duration = duration(ms)?;
        if !(1..=10000).contains(&duration) || duration.to_string() != *ms {
            return Err("montée entre 1 et 10000 ms".into());
        }
        let key = (id(i)?, attr(a)?);
        let source = Source::parse(proto, src)?;
        let route = self
            .bus
            .routes
            .get_mut(&key)
            .and_then(|sources| sources.get_mut(&source))
            .ok_or("route ou source absente")?;
        if !matches!(route.phase(now), Phase::Lost(_)) {
            return Err("montée réservée à une route perdue après le retour".into());
        }
        let sample = route.last.ok_or("échantillon de perte absent")?;
        if sample.packet_at.to_string() != *at
            || sample.sequence.to_string() != *seq
            || sample.value.to_string() != *value
            || route
                .recovery
                .retired
                .is_some_and(|old| sample.packet_at <= old)
        {
            return Err("perte différente ou ambiguë, relire la route".into());
        }
        route.rearm();
        route.recovery.start = now; // reject buffered levels older than the request
        route.recovery.duration = duration;
        Ok(words.join(" "))
    }

    pub(super) fn input_command(&mut self, args: &[&str], now: u64) -> Result<String> {
        match args {
            [verb @ ("FORWARD" | "UNFORWARD"), from, to] => {
                let (from, to) = (id(from)?, id(to)?);
                if from > 63999 || to > 63999 {
                    return Err("univers de renvoi hors 1..63999".into());
                }
                let edge = (from, to);
                if *verb == "UNFORWARD" {
                    if !self.bus.forwards.remove(&edge) {
                        return Err("renvoi absent".into());
                    }
                } else {
                    if self.bus.forwards.contains(&edge) {
                        return Err("renvoi déjà déclaré".into());
                    }
                    if self.bus.forwards.len() >= MAX_FORWARDS {
                        return Err("1024 renvois maximum".into());
                    }
                    self.validate_graph(Edit::Forward(from, to))?;
                    self.bus.forwards.insert(edge);
                }
            }
            ["ROUTES"] => return Ok(self.route_page(0, 0, now)),
            ["ROUTES", start, tag] => {
                let tag = tag
                    .parse::<u64>()
                    .map_err(|_| "numéro de requête invalide")?;
                let start = start
                    .parse::<usize>()
                    .map_err(|_| format!("ROUTES #{tag} début de page invalide"))?;
                return Ok(self.route_page(start, tag, now));
            }
            ["ROUTE", i, a, proto, src, u, slot, rank, options @ ..] => {
                let (hold, fade) = match options {
                    [] => (DEFAULT_HOLD, DEFAULT_FADE),
                    ["HOLD", h] => (duration(h)?, DEFAULT_FADE),
                    ["FADE", f] => (DEFAULT_HOLD, duration(f)?),
                    ["HOLD", h, "FADE", f] => (duration(h)?, duration(f)?),
                    _ => return Err("options attendues [HOLD ms] [FADE ms]".into()),
                };
                if !(25..=10000).contains(&hold) {
                    return Err("maintien entre 25 et 10000 ms".into());
                }
                if fade > 10000 {
                    return Err("fondu entre 0 et 10000 ms".into());
                }
                let k = (id(i)?, attr(a)?);
                let source = Source::parse(proto, src)?;
                let universe = id(u)?;
                let slot = id(slot)? as usize - 1;
                let rank = rank.parse::<u8>().map_err(|_| "rang vidéo 0..255")?;
                let width = self
                    .patch
                    .get(&k.0)
                    .and_then(|f| f.profile.width(k.1))
                    .ok_or("attribut absent")?;
                if slot + width > 512
                    || universe > if *proto == "SACN" { 63999 } else { 32768 }
                    || self.has_universe(universe)
                    || self.video.contains_key(&k)
                {
                    return Err("boucle, adresse ou route historique incompatible".into());
                }
                self.validate_graph(Edit::Route(k, Some(&source), universe))?;
                self.bus.register(
                    k,
                    source,
                    Binding {
                        universe,
                        slot,
                        width,
                        rank,
                        hold,
                        fade,
                        last: None,
                        order: PacketOrder::default(),
                        recovery: Recovery::default(),
                    },
                );
            }
            ["UNROUTE", i, a, proto, src] | ["REARM", i, a, proto, src] => {
                let k = (id(i)?, attr(a)?);
                let source = Source::parse(proto, src)?;
                let routes = self.bus.routes.get_mut(&k).ok_or("route absente")?;
                let r = routes.get_mut(&source).ok_or("source absente")?;
                if args[0] == "REARM" {
                    r.rearm();
                } else {
                    let u = r.universe;
                    routes.remove(&source);
                    if routes.is_empty() {
                        self.bus.routes.remove(&k);
                    }
                    self.bus.forget_index(source, u, k);
                }
            }
            ["FEED", proto, src, hex] => {
                let source = Source::parse(proto, src)?;
                let (u, seq, net, slots, ended) = source.frame(hex)?;
                let count = self.bus.receive(
                    source.clone(),
                    u,
                    seq,
                    net,
                    (!ended).then_some(slots.as_slice()),
                    now,
                );
                if count == 0 {
                    return Err("aucune route armée, univers ou séquence incorrect".into());
                }
                return Ok(format!(
                    "FEED {} universe={u} count={count}",
                    source.label()
                ));
            }
            _ => return Err("arguments de routage invalides".into()),
        }
        Ok(args.join(" "))
    }
}
