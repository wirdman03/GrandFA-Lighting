//! Bounded E1.20 discovery on one isolated line. The caller owns the widget,
//! packet boundaries, timing, exclusive access and cancellation. No port here.
use std::collections::BTreeMap;

type Uid = [u8; 6];
type Result<T> = std::result::Result<T, String>;

const ALL: Uid = [0xff; 6];
const MAX_DEVICES: usize = 128;
const MAX_EXCHANGES: usize = 4096;
const BRANCH_ATTEMPTS: usize = 3;
const MUTE_ATTEMPTS: usize = 3;
const GET_ATTEMPTS: usize = 2;
const FIELDS: usize = 5;

const BRANCH: u16 = 0x0001;
const MUTE: u16 = 0x0002;
const UN_MUTE: u16 = 0x0003;
const INFO: u16 = 0x0060;
const MODEL: u16 = 0x0080;
const MANUFACTURER: u16 = 0x0081;
const LABEL: u16 = 0x0082;
const PERSONALITY: u16 = 0x00e1;

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub(crate) struct Report {
    pub(crate) firmware: Option<(u8, u8)>,
    pub(crate) devices: Vec<Device>,
    pub(crate) incomplete: bool,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub(crate) struct Device {
    pub(crate) uid: [u8; 6],
    pub(crate) manufacturer: String,
    pub(crate) model: String,
    pub(crate) label: String,
    /// 0 = unset or unknown. 0xffff = no DMX slots on the root device.
    pub(crate) address: u16,
    pub(crate) footprint: u16,
    pub(crate) personality: u8,
    pub(crate) personalities: u8,
    pub(crate) mode: String,
    pub(crate) model_id: u16,
    pub(crate) category: u16,
}

fn individual(uid: Uid) -> bool {
    // E1.20-2006 §5.1. Never address a manufacturer broadcast as a responder.
    (1..=0x7fff).contains(&word(&uid)) && uid[2..] != [0xff; 4]
}

fn word(bytes: &[u8]) -> u16 {
    u16::from_be_bytes([bytes[0], bytes[1]])
}

fn uid(value: u64) -> Uid {
    let [_, _, a, b, c, d, e, f] = value.to_be_bytes();
    [a, b, c, d, e, f]
}

fn sum(data: &[u8]) -> u16 {
    data.iter().fold(0u16, |n, &b| n.wrapping_add(u16::from(b)))
}

fn request(source: Uid, dest: Uid, transaction: u8, pid: u16, data: &[u8]) -> Vec<u8> {
    let class = match pid {
        BRANCH | MUTE | UN_MUTE => 0x10,
        INFO | MODEL | MANUFACTURER | LABEL | PERSONALITY => 0x20,
        _ => unreachable!("unsupported discovery parameter"),
    };
    let len = 24 + data.len();
    let mut frame = Vec::with_capacity(len + 2);
    frame.extend([0xcc, 1, len as u8]);
    frame.extend(dest);
    frame.extend(source);
    frame.extend([transaction, 1, 0, 0, 0, class]); // port 1, empty queue, root
    frame.extend(pid.to_be_bytes());
    frame.push(data.len() as u8);
    frame.extend_from_slice(data);
    frame.extend(sum(&frame).to_be_bytes());
    frame
}

enum Response<'a> {
    Ack(&'a [u8]),
    Unsupported,
    Refused,
}

// A reply belongs only to its exact unicast request. The responder may have
// queued messages (byte 17). This operation must not consume them.
fn response<'a>(sent: &[u8], raw: &'a [u8]) -> Option<Response<'a>> {
    if !(26..=257).contains(&raw.len())
        || raw[..2] != [0xcc, 1]
        || usize::from(raw[2]) + 2 != raw.len()
        || usize::from(raw[23]) + 26 != raw.len()
        || raw[3..9] != sent[9..15]
        || raw[9..15] != sent[3..9]
        || raw[15] != sent[15]
        || raw[18..20] != [0, 0]
        || raw[20] != sent[20] + 1
        || raw[21..23] != sent[21..23]
        || sum(&raw[..raw.len() - 2]) != word(&raw[raw.len() - 2..])
    {
        return None;
    }
    let data = &raw[24..raw.len() - 2];
    match (raw[16], data) {
        (0, _) => Some(Response::Ack(data)),
        (2, [0, 0]) => Some(Response::Unsupported), // NR_UNKNOWN_PID
        (1 | 2, [_, _]) | (3, _) => Some(Response::Refused),
        _ => None,
    }
}

// The DUB reply has no RDM header. Reconstruct and validate both masks,
// including those on the checksum. Its sum covers the twelve ENCODED bytes.
fn branch_uid(raw: &[u8]) -> Option<Uid> {
    if !(17..=24).contains(&raw.len()) {
        return None;
    }
    let (lead, body) = raw.split_at(raw.len() - 16);
    if lead.last() != Some(&0xaa) || !lead[..lead.len() - 1].iter().all(|&b| b == 0xfe) {
        return None;
    }
    let mut bytes = [0; 8];
    for (b, pair) in bytes.iter_mut().zip(body.chunks_exact(2)) {
        *b = pair[0] & pair[1];
        if pair != [*b | 0xaa, *b | 0x55] {
            return None;
        }
    }
    if sum(&body[..12]) != word(&bytes[6..]) {
        return None;
    }
    bytes[..6].try_into().ok()
}

fn mute_ack(data: &[u8]) -> bool {
    match data {
        [0, flags] => *flags < 16,
        [0, flags, a, b, c, d, e, f] => *flags < 16 && individual([*a, *b, *c, *d, *e, *f]),
        _ => false,
    }
}

fn text(data: &[u8]) -> Option<String> {
    if data.len() > 32 {
        return None;
    }
    let field = data.split(|b| *b == 0).next()?;
    if !field.iter().all(|b| (0x20..=0x7e).contains(b)) {
        return None;
    }
    Some(String::from_utf8(field.to_vec()).ok()?.trim().to_owned())
}

fn info(id: Uid, data: &[u8]) -> Option<Device> {
    if data.len() != 19 || data[0] != 1 || word(&data[16..]) > 512 {
        return None;
    }
    let footprint = word(&data[10..]);
    let (personality, personalities) = (data[12], data[13]);
    let address = word(&data[14..]);
    if footprint > 512
        || (footprint == 0 && address != 0xffff)
        || (footprint != 0 && address > 512)
        || personality > personalities
        || (personality == 0 && personalities != 0)
    {
        return None;
    }
    Some(Device {
        uid: id,
        model_id: word(&data[2..]),
        category: word(&data[4..]),
        footprint,
        address,
        personality,
        personalities,
        ..Device::default()
    })
}

struct Scan<F> {
    controller: Uid,
    exchange: F,
    calls: usize,
    incomplete: bool,
    stopped: bool,
}

impl<F: FnMut(u8, &[u8]) -> Result<Option<Vec<u8>>>> Scan<F> {
    fn send(&mut self, to: Uid, pid: u16, data: &[u8]) -> Result<(Vec<u8>, Option<Vec<u8>>)> {
        let packet = request(self.controller, to, self.calls as u8, pid, data);
        self.calls += 1;
        let reply = (self.exchange)(if pid == BRANCH { 11 } else { 7 }, &packet)?;
        Ok((packet, reply))
    }

    fn unmute(&mut self) -> Result<()> {
        // The broadcast is not acknowledged. Activity is not proof of success.
        if self.send(ALL, UN_MUTE, &[])?.1.is_some() {
            self.incomplete = true;
        }
        Ok(())
    }

    fn probe(&mut self, low: Uid, high: Uid) -> Result<Option<Vec<u8>>> {
        let mut bounds = [0; 12];
        bounds[..6].copy_from_slice(&low);
        bounds[6..].copy_from_slice(&high);
        for _ in 0..BRANCH_ATTEMPTS {
            if let Some(data) = self.send(ALL, BRANCH, &bounds)?.1 {
                return Ok(Some(data));
            }
        }
        Ok(None)
    }

    fn mute(&mut self, id: Uid) -> Result<bool> {
        for _ in 0..MUTE_ATTEMPTS {
            let (sent, raw) = self.send(id, MUTE, &[])?;
            if let Some(Response::Ack(body)) = raw.as_deref().and_then(|r| response(&sent, r)) {
                if mute_ack(body) {
                    return Ok(true);
                }
            }
        }
        Ok(false)
    }

    // Every recursive call halves the interval (at most 48 levels). Successful
    // mutes repeat the very same interval to catch apparently clean collisions.
    fn walk(&mut self, low: u64, high: u64, found: &mut BTreeMap<Uid, bool>) -> Result<()> {
        while !self.stopped {
            // Reserve the entire worst-case interrogation and the final broadcast
            // even on a permanently noisy line. Never open an unbounded branch.
            let reserve = (found.len() + 1) * FIELDS * GET_ATTEMPTS + 1;
            if self.calls + BRANCH_ATTEMPTS + MUTE_ATTEMPTS + reserve > MAX_EXCHANGES {
                self.incomplete = true;
                self.stopped = true;
                break;
            }
            let (start, end) = (uid(low), uid(high));
            let Some(raw) = self.probe(start, end)? else {
                break;
            };
            let decoded = branch_uid(&raw);
            let candidate = decoded.or_else(|| (low == high).then_some(start));
            if let Some(id) = candidate {
                if id < start || id > end || !individual(id) || id == self.controller {
                    self.incomplete = true;
                } else if let Some(conflict) = found.get_mut(&id) {
                    // Reappearing despite a valid mute. Keep one UID only, and
                    // never assemble a description from possibly different units.
                    *conflict = true;
                    self.incomplete = true;
                } else if found.len() == MAX_DEVICES {
                    self.incomplete = true;
                    self.stopped = true;
                    break;
                } else if self.mute(id)? {
                    found.insert(id, false);
                    continue;
                } else {
                    self.incomplete = true;
                }
            }
            if low == high {
                self.incomplete = true;
                break;
            }
            let before = found.len();
            let mid = low + (high - low) / 2;
            self.walk(low, mid, found)?;
            self.walk(mid + 1, high, found)?;
            if found.len() == before {
                self.incomplete = true;
            }
            break;
        }
        Ok(())
    }

    fn get<T>(
        &mut self,
        id: Uid,
        pid: u16,
        data: &[u8],
        parse: impl Fn(&[u8]) -> Option<T>,
    ) -> Result<Option<T>> {
        for _ in 0..GET_ATTEMPTS {
            let (sent, raw) = self.send(id, pid, data)?;
            match raw.as_deref().and_then(|r| response(&sent, r)) {
                Some(Response::Ack(body)) => {
                    if let Some(value) = parse(body) {
                        return Ok(Some(value));
                    }
                }
                Some(Response::Unsupported) if pid != INFO => return Ok(None),
                Some(Response::Unsupported | Response::Refused) => break,
                None => (),
            }
        }
        self.incomplete = true;
        Ok(None)
    }

    fn describe(&mut self, id: Uid) -> Result<Device> {
        let mut d = self
            .get(id, INFO, &[], |data| info(id, data))?
            .unwrap_or_else(|| Device {
                uid: id,
                ..Device::default()
            });
        if d.address != 0xffff && d.address != 0 && d.address + d.footprint > 513 {
            // Preserve the reported values. This span cannot fit in a universe.
            self.incomplete = true;
        }
        d.manufacturer = self.get(id, MANUFACTURER, &[], text)?.unwrap_or_default();
        d.model = self.get(id, MODEL, &[], text)?.unwrap_or_default();
        d.label = self.get(id, LABEL, &[], text)?.unwrap_or_default();
        if d.personality != 0 {
            d.mode = self
                .get(id, PERSONALITY, &[d.personality], |body| {
                    if body.len() < 3 || body[0] != d.personality || word(&body[1..]) != d.footprint
                    {
                        return None;
                    }
                    text(&body[3..])
                })?
                .unwrap_or_default();
        }
        Ok(d)
    }

    fn inventory(&mut self) -> Result<Vec<Device>> {
        self.unmute()?;
        let mut found = BTreeMap::new();
        self.walk(0, (1_u64 << 48) - 2, &mut found)?;
        let mut devices = Vec::with_capacity(found.len());
        for (id, conflict) in found {
            devices.push(if conflict {
                Device {
                    uid: id,
                    ..Device::default()
                }
            } else {
                self.describe(id)?
            });
        }
        Ok(devices)
    }
}

/// The callback receives just the RDM packet inside widget label 7 or 11.
/// Return None for silence, Some(empty) for an unresolved collision, or the
/// bytes of label 5 without the status. An error stops the scan immediately
/// except for one final attempt to clear the temporary discovery mute flags.
pub(crate) fn discover(
    controller: [u8; 6],
    exchange: impl FnMut(u8, &[u8]) -> Result<Option<Vec<u8>>>,
) -> Result<Report> {
    if !individual(controller) {
        return Err("UID du contrôleur RDM invalide.".into());
    }
    let mut scan = Scan {
        controller,
        exchange,
        calls: 0,
        incomplete: false,
        stopped: false,
    };
    let devices = scan.inventory();
    let cleanup = scan.unmute();
    let devices = devices?;
    cleanup?;
    Ok(Report {
        firmware: None,
        devices,
        incomplete: scan.incomplete,
    })
}

#[cfg(test)]
#[path = "rdm/tests.rs"]
mod tests;
