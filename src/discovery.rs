//! One-shot discovery of a simulated patch. The editor owns the entire exchange.
//! No sockets survive a request. Packet fields are never transport addresses.
use lanterne::wire::LAB_CID;
use std::{
    fmt::Write,
    io,
    net::{Ipv4Addr, UdpSocket},
    ops::RangeInclusive,
    time::{Duration, Instant},
};

const MAX_UNIVERSES: usize = 4096;
const PER_PAGE: usize = 512;
const MAX_PACKET: usize = 120 + 2 * PER_PAGE;
// At most 1,912 bytes of ArtPollReply payload awaiting reception.
const REPLY_WINDOW: usize = 8;

struct Lab {
    controller: UdpSocket,
    peer: UdpSocket,
    deadline: Instant,
}

impl Lab {
    fn open() -> io::Result<Self> {
        let controller = UdpSocket::bind((Ipv4Addr::LOCALHOST, 0))?;
        let peer = UdpSocket::bind((Ipv4Addr::LOCALHOST, 0))?;
        controller.connect(peer.local_addr()?)?;
        peer.connect(controller.local_addr()?)?;
        for socket in [&controller, &peer] {
            socket.set_read_timeout(Some(Duration::from_millis(20)))?;
            socket.set_write_timeout(Some(Duration::from_millis(20)))?;
        }
        Ok(Self {
            controller,
            peer,
            deadline: Instant::now() + Duration::from_millis(250),
        })
    }

    fn exchange<T>(
        &self,
        from_peer: bool,
        packet: &[u8],
        read: fn(&[u8]) -> Result<T, String>,
    ) -> Result<T, String> {
        let (tx, rx) = if from_peer {
            (&self.peer, &self.controller)
        } else {
            (&self.controller, &self.peer)
        };
        self.send(tx, packet)?;
        self.receive(rx, packet, &mut [0; MAX_PACKET + 1], read)
    }

    fn send(&self, tx: &UdpSocket, packet: &[u8]) -> Result<(), String> {
        if Instant::now() >= self.deadline {
            return Err("délai de découverte dépassé".into());
        }
        if packet.len() > MAX_PACKET || tx.send(packet).ok() != Some(packet.len()) {
            return Err("envoi de découverte impossible".into());
        }
        Ok(())
    }

    fn receive<T>(
        &self,
        rx: &UdpSocket,
        packet: &[u8],
        buf: &mut [u8; MAX_PACKET + 1],
        read: fn(&[u8]) -> Result<T, String>,
    ) -> Result<T, String> {
        // One extra byte catches a datagram truncated at MAX_PACKET.
        let n = rx
            .recv(buf)
            .map_err(|_| "réception de découverte impossible")?;
        if n != packet.len() || Instant::now() >= self.deadline {
            return Err("datagramme de découverte incomplet ou tardif".into());
        }
        let result = read(&buf[..n])?;
        if &buf[..n] != packet {
            return Err("datagramme de découverte altéré".into());
        }
        Ok(result)
    }
}

// ANSI E1.31-2018, table 4-3. These PDUs have page indices, no data sequence.
fn sacn_page(index: u8, last: u8, values: &[u16]) -> Vec<u8> {
    let mut p = vec![0; 120 + 2 * values.len()];
    encode_sacn_page(&mut p, LAB_CID, index, last, values);
    p
}

/// Shared byte layout only. The lab deliberately encodes malformed lists in
/// negative tests. Live output validates its own source, bounds and ordering.
pub(crate) fn encode_sacn_page(p: &mut [u8], cid: [u8; 16], index: u8, last: u8, values: &[u16]) {
    debug_assert_eq!(p.len(), 120 + 2 * values.len());
    p.fill(0);
    p[..2].copy_from_slice(&16_u16.to_be_bytes());
    p[4..16].copy_from_slice(b"ASC-E1.17\0\0\0");
    for (offset, vector) in [(16, 8_u32), (38, 2), (112, 1)] {
        let len = 0x7000 | (p.len() - offset) as u16;
        p[offset..offset + 2].copy_from_slice(&len.to_be_bytes());
        p[offset + 2..offset + 6].copy_from_slice(&vector.to_be_bytes());
    }
    p[22..38].copy_from_slice(&cid);
    p[44..52].copy_from_slice(b"Lanterne");
    p[118] = index;
    p[119] = last;
    for (out, universe) in p[120..].chunks_exact_mut(2).zip(values) {
        out.copy_from_slice(&universe.to_be_bytes());
    }
}

struct Page {
    index: u8,
    last: u8,
    values: Vec<u16>,
}

fn read_page(p: &[u8]) -> Result<Page, String> {
    if !(120..=MAX_PACKET).contains(&p.len()) || p.len() % 2 != 0 {
        return Err("taille de page sACN incorrecte".into());
    }
    if &p[..16] != b"\0\x10\0\0ASC-E1.17\0\0\0"
        || p[18..22] != [0, 0, 0, 8]
        || p[22..38] != LAB_CID
        || p[40..44] != [0, 0, 0, 2]
        || &p[44..53] != b"Lanterne\0"
        || p[114..118] != [0, 0, 0, 1]
        || [16, 38, 112].into_iter().any(|i| {
            let field = u16::from_be_bytes([p[i], p[i + 1]]);
            field >> 12 != 7 || usize::from(field & 0x0fff) + i != p.len()
        })
    {
        return Err("source ou en-tête de découverte sACN incorrect".into());
    }
    let (index, last) = (p[118], p[119]);
    if index > last
        || usize::from(last) >= MAX_UNIVERSES.div_ceil(PER_PAGE)
        || (index < last && p.len() != MAX_PACKET)
        || (last > 0 && p.len() == 120)
    {
        return Err("pagination sACN incorrecte".into());
    }
    let values: Vec<_> = p[120..]
        .chunks_exact(2)
        .map(|v| u16::from_be_bytes([v[0], v[1]]))
        .collect();
    if values.iter().any(|v| !(1..=63999).contains(v)) || !strictly_sorted(&values) {
        return Err("liste d’univers sACN incorrecte".into());
    }
    Ok(Page {
        index,
        last,
        values,
    })
}

fn strictly_sorted(values: &[u16]) -> bool {
    values.windows(2).all(|pair| pair[0] < pair[1])
}

fn assemble(mut pages: Vec<Page>) -> Result<Vec<u16>, String> {
    pages.sort_unstable_by_key(|p| p.index);
    if pages.is_empty()
        || pages
            .iter()
            .enumerate()
            .any(|(i, p)| usize::from(p.index) != i || usize::from(p.last) + 1 != pages.len())
    {
        return Err("pages sACN manquantes ou en double".into());
    }
    let values: Vec<_> = pages.into_iter().flat_map(|p| p.values).collect();
    if !strictly_sorted(&values) {
        return Err("chevauchement entre pages sACN".into());
    }
    Ok(values)
}

fn sacn(lab: &Lab, patch: &[u16]) -> Result<(Vec<u16>, String), String> {
    // An idle source may explicitly announce an empty page zero.
    let total = patch.len().div_ceil(PER_PAGE).max(1);
    let mut pages = Vec::with_capacity(total);
    for i in 0..total {
        let slice = &patch[i * PER_PAGE..patch.len().min((i + 1) * PER_PAGE)];
        let packet = sacn_page(i as u8, (total - 1) as u8, slice);
        pages.push(lab.exchange(true, &packet, read_page)?);
    }
    let cid = u128::from_be_bytes(LAB_CID);
    Ok((assemble(pages)?, format!("pages={total} cid={cid:032X}")))
}

// Art-Net 4, revision 1.4dp. Unicast requires a targeted poll.
// OEM and manufacturer fields are placeholders confined to this test pair.
fn poll(bottom: u16, top: u16) -> [u8; 22] {
    let mut p = [0; 22];
    p[..8].copy_from_slice(b"Art-Net\0");
    p[8..10].copy_from_slice(&0x2000_u16.to_le_bytes());
    p[10..12].copy_from_slice(&14_u16.to_be_bytes());
    p[12] = 0x20;
    p[13] = 0x10;
    p[14..16].copy_from_slice(&top.to_be_bytes());
    p[16..18].copy_from_slice(&bottom.to_be_bytes());
    p
}

fn read_poll(p: &[u8]) -> Result<Option<RangeInclusive<u16>>, String> {
    if p.len() < 14
        || &p[..10] != b"Art-Net\0\0\x20"
        || u16::from_be_bytes([p[10], p[11]]) < 14
        || p[12] & 0x06 != 0
    {
        return Err("ArtPoll incorrect ou mode non pris en charge".into());
    }
    if p[12] & 0x20 == 0 {
        return Ok(None); // legacy non-targeted poll
    }
    if p.len() < 18 {
        return Err("plage ArtPoll manquante".into());
    }
    let top = u16::from_be_bytes([p[14], p[15]]);
    let bottom = u16::from_be_bytes([p[16], p[17]]);
    if bottom > top || top > 32767 {
        return Err("plage ArtPoll invalide".into());
    }
    Ok(Some(bottom..=top))
}

fn poll_reply(universes: &[u16], bind: u8) -> [u8; 239] {
    let mut p = [0; 239];
    p[..8].copy_from_slice(b"Art-Net\0");
    p[8..10].copy_from_slice(&0x2100_u16.to_le_bytes());
    let address = universes.first().copied().unwrap_or(1) - 1;
    let net = (address >> 8) as u8;
    // One virtual root per Net. These bytes stay inside the packet.
    let ip = [127, 0, 0, net + 1];
    p[10..14].copy_from_slice(&ip);
    p[14..16].copy_from_slice(&0x1936_u16.to_le_bytes());
    p[17] = 1;
    p[18] = net;
    p[19] = (address >> 4) as u8 & 15;
    p[26..34].copy_from_slice(b"Lanterne");
    p[44..56].copy_from_slice(b"Lanterne Lab");
    // Each Net has at most 64 binds, so only two decimal places vary.
    p[108..124].copy_from_slice(b"#0000 [0000] Lab");
    p[117] = b'0' + bind / 10;
    p[118] = b'0' + bind % 10;
    p[173] = universes.len() as u8;
    for (i, &u) in universes.iter().enumerate() {
        p[174 + i] = 0x80; // DMX512 output port
        p[190 + i] = (u - 1) as u8 & 15;
        p[213 + i] = 0xb0; // no RDM or background discovery
    }
    p[207..211].copy_from_slice(&ip);
    p[211] = bind;
    p[212] = 8; // 15-bit addressing
    p
}

struct Reply {
    net: u8,
    bind: u8,
    ports: [u16; 4],
    count: usize,
}

impl Reply {
    fn values(&self) -> &[u16] {
        &self.ports[..self.count]
    }
}

fn read_reply(p: &[u8]) -> Result<Reply, String> {
    if p.len() < 207
        || &p[..10] != b"Art-Net\0\0\x21"
        || p[14..16] != [0x36, 0x19]
        || p[18] > 127
        || p[19] > 15
        || p[10..14] != [127, 0, 0, p[18] + 1]
        || &p[26..35] != b"Lanterne\0"
        || &p[44..57] != b"Lanterne Lab\0"
        || p[172] != 0
        || p[173] > 4
        || p[200] != 0
    {
        return Err("en-tête ArtPollReply incorrect".into());
    }
    // Legacy replies may end at byte 206. BindIndex 0 and 1 denote the root.
    let bind = p.get(211).copied().unwrap_or(0).max(1);
    if bind > 64
        || (p.len() >= 211 && p[207..211] != p[10..14] && p[207..211] != [0; 4])
        || (bind > 1 && p[207..211] != p[10..14])
        || (p.len() > 212 && p[212] & 8 == 0 && p[18] != 0)
    {
        return Err("racine ArtPollReply incohérente".into());
    }
    // Each simulated root starts fresh and sends one reply per bind.
    if &p[108..117] != b"#0000 [00"
        || p[117] != b'0' + bind / 10
        || p[118] != b'0' + bind % 10
        || &p[119..125] != b"] Lab\0"
    {
        return Err("compteur ArtPollReply incohérent".into());
    }
    let base = (u16::from(p[18]) << 8) | (u16::from(p[19]) << 4);
    let mut ports = [0; 4];
    let count = usize::from(p[173]);
    for (i, port) in ports.iter_mut().enumerate() {
        if i < count {
            if p[174 + i] != 0x80 || p[182 + i] & 1 != 0 || p[190 + i] > 15 {
                return Err("sortie ArtPollReply incorrecte".into());
            }
            *port = base + u16::from(p[190 + i]) + 1;
        } else if p[174 + i] != 0 {
            return Err("nombre de ports ArtPollReply incohérent".into());
        }
    }
    if !strictly_sorted(&ports[..count]) {
        return Err("ordre des ports ArtPollReply incorrect".into());
    }
    Ok(Reply {
        net: p[18],
        bind,
        ports,
        count,
    })
}

// Up to four outputs per reply, four replies per Sub-Net, 64 per Net.
fn artnet_groups(patch: &[u16]) -> impl Iterator<Item = (&[u16], u8, u8)> {
    patch
        .chunk_by(|a, b| (a - 1) >> 8 == (b - 1) >> 8)
        .flat_map(|root| {
            let net = ((root[0] - 1) >> 8) as u8;
            root.chunk_by(|a, b| (a - 1) >> 4 == (b - 1) >> 4)
                .flat_map(|subnet| subnet.chunks(4))
                .enumerate()
                .map(move |(i, group)| (group, net, (i + 1) as u8))
        })
}

type PendingReply<'a> = ([u8; 239], &'a [u16], u8, u8);

fn send_replies<'a>(
    lab: &Lab,
    patch: &'a [u16],
    target: RangeInclusive<u16>,
    width: usize,
    mut deliver: impl FnMut(&mut Vec<PendingReply<'a>>) -> Result<(), String>,
) -> Result<(), String> {
    let mut pending = Vec::with_capacity(width);
    let mut groups = artnet_groups(patch);
    loop {
        for (group, net, bind) in groups.by_ref().take(width) {
            if !group.iter().all(|u| target.contains(&(u - 1))) {
                return Err("groupe ArtPollReply hors cible".into());
            }
            let packet = poll_reply(group, bind);
            lab.send(&lab.peer, &packet)?;
            pending.push((packet, group, net, bind));
        }
        if pending.is_empty() {
            return Ok(());
        }
        deliver(&mut pending)?;
        pending.clear();
    }
}

fn artnet(lab: &Lab, patch: &[u16]) -> Result<(Vec<u16>, String), String> {
    // Small inventories and native Unix sockets cost less without a worker.
    artnet_exchange(lab, patch, cfg!(windows) && patch.len() > 256)
}

fn artnet_exchange(lab: &Lab, patch: &[u16], overlap: bool) -> Result<(Vec<u16>, String), String> {
    let bottom = patch.first().copied().unwrap_or(1) - 1;
    let top = patch.last().copied().unwrap_or(32768) - 1;
    let target = lab
        .exchange(false, &poll(bottom, top), read_poll)?
        .ok_or("ArtPoll non ciblé en unicast")?;
    if target != (bottom..=top) {
        return Err("cible ArtPoll incohérente".into());
    }
    let mut replies = 0;
    let mut found = Vec::with_capacity(patch.len());
    let mut buf = [0; MAX_PACKET + 1];
    let mut receive = |pending: &[PendingReply<'_>]| -> Result<(), String> {
        for (packet, group, net, bind) in pending {
            let reply = lab.receive(&lab.controller, packet, &mut buf, read_reply)?;
            if (reply.net, reply.bind) != (*net, *bind) || reply.values() != *group {
                return Err("réponse ArtPollReply manquante ou en double".into());
            }
            replies += 1;
            found.extend_from_slice(reply.values());
        }
        Ok(())
    };
    if overlap {
        // A rendezvous has no queue. While the consumer drains four replies,
        // the producer can send at most four more before it has to wait.
        const HALF: usize = REPLY_WINDOW / 2;
        let (tx, rx) = std::sync::mpsc::sync_channel(0);
        std::thread::scope(|scope| {
            let sender = std::thread::Builder::new()
                .name("artpoll-lab".into())
                .spawn_scoped(scope, move || {
                    send_replies(lab, patch, target, HALF, |batch| {
                        tx.send(std::mem::replace(batch, Vec::with_capacity(HALF)))
                            .map_err(|_| "lecture de découverte interrompue".to_owned())
                    })
                })
                .map_err(|_| "démarrage du témoin ArtPoll impossible")?;
            // Drop the receiving end before joining, including on a bad packet.
            let read = rx.into_iter().try_for_each(|batch| receive(&batch));
            let sent = sender.join().map_err(|_| "témoin ArtPoll interrompu")?;
            read.and(sent)
        })?;
    } else {
        send_replies(lab, patch, target, REPLY_WINDOW, |batch| receive(batch))?;
    }
    if Instant::now() >= lab.deadline {
        return Err("délai de découverte dépassé".into());
    }
    Ok((found, format!("polls=1 replies={replies}")))
}

pub fn command(cmd: &str, universes: &[u16]) -> Result<String, String> {
    let mut words = cmd.split_ascii_whitespace();
    let protocol = match (words.next(), words.next(), words.next()) {
        (Some("DISCOVER"), Some(name @ ("SACN" | "ARTNET")), None) => name,
        _ => return Err("DISCOVER SACN ou DISCOVER ARTNET".into()),
    };
    if universes.len() > usize::from(u16::MAX) || universes.iter().any(|u| !(1..=32768).contains(u))
    {
        return Err("patch de découverte invalide".into());
    }
    let mut patch = universes.to_vec();
    patch.sort_unstable();
    patch.dedup();
    if patch.len() > MAX_UNIVERSES {
        return Err(format!("découverte limitée à {MAX_UNIVERSES} univers"));
    }
    let lab = Lab::open().map_err(|e| format!("témoin de découverte indisponible ({e})"))?;
    let (found, detail) = if protocol == "SACN" {
        sacn(&lab, &patch)?
    } else {
        artnet(&lab, &patch)?
    };
    if found != patch {
        return Err("découverte incohérente avec le patch".into());
    }
    let mut out = format!(
        "DISCOVER {protocol} scope=patch count={} {detail} universes=",
        found.len()
    );
    if found.is_empty() {
        out.push('-');
    }
    for (i, u) in found.iter().enumerate() {
        if i > 0 {
            out.push(',');
        }
        write!(out, "{u}").unwrap();
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sacn_reference_octets_and_boundaries() {
        let p = sacn_page(0, 0, &[1, 0x1234, 63999]);
        assert_eq!(p.len(), 126);
        assert_eq!(&p[..16], b"\0\x10\0\0ASC-E1.17\0\0\0");
        assert_eq!(&p[16..22], &[0x70, 0x6e, 0, 0, 0, 8]);
        assert_eq!(&p[22..38], b"LANTERNE\x81\x33\x78\x14\xa4\x77\x12\x09");
        assert_eq!(&p[38..44], &[0x70, 0x58, 0, 0, 0, 2]);
        assert_eq!(&p[44..52], b"Lanterne");
        assert_eq!(&p[52..112], &[0; 60]);
        assert_eq!(
            &p[112..],
            &[0x70, 14, 0, 0, 0, 1, 0, 0, 0, 1, 0x12, 0x34, 0xf9, 0xff]
        );
        assert_eq!(read_page(&p).unwrap().values, [1, 0x1234, 63999]);
        let full = sacn_page(0, 1, &(1..=512).collect::<Vec<_>>());
        assert_eq!(full.len(), 1144);
        assert_eq!(full[16..18], [0x74, 0x68]);
        assert_eq!(full[38..40], [0x74, 0x52]);
        assert_eq!(full[112..114], [0x74, 0x08]);
        assert_eq!(full[118..120], [0, 1]);
        assert_eq!(full[1142..], [2, 0]);
    }

    #[test]
    fn malformed_sacn_never_publishes_partial_pages() {
        let p = sacn_page(0, 0, &[1, 2]);
        for n in 0..p.len() {
            assert!(read_page(&p[..n]).is_err(), "length {n}");
        }
        for i in (0..53).chain(112..120) {
            let mut bad = p.clone();
            bad[i] ^= 0x80;
            assert!(read_page(&bad).is_err(), "byte {i}");
        }
        for bad in [
            sacn_page(0, 0, &[1, 1]),
            sacn_page(0, 0, &[2, 1]),
            sacn_page(0, 0, &[0]),
            sacn_page(0, 0, &[64000]),
            sacn_page(0, 1, &[1, 2]),
            sacn_page(1, 1, &[]),
            sacn_page(2, 1, &[1]),
            sacn_page(0, 0, &(1..=513).collect::<Vec<_>>()),
        ] {
            assert!(read_page(&bad).is_err());
        }
    }

    #[test]
    fn complete_page_set_can_arrive_out_of_order() {
        let first = || read_page(&sacn_page(0, 1, &(1..=512).collect::<Vec<_>>())).unwrap();
        let tail = |v| read_page(&sacn_page(1, 1, &[v])).unwrap();
        assert_eq!(
            assemble(vec![tail(513), first()]).unwrap(),
            (1..=513).collect::<Vec<_>>()
        );
        assert!(assemble(vec![first(), tail(512)]).is_err());
        assert!(assemble(vec![first()]).is_err());
        assert!(assemble(vec![tail(513)]).is_err());
        assert!(assemble(vec![first(), first()]).is_err());
        assert!(assemble(vec![first(), tail(513), tail(514)]).is_err());
        let mut inconsistent = first();
        inconsistent.last = 2;
        assert!(assemble(vec![inconsistent, tail(513)]).is_err());
    }

    #[test]
    fn artnet_reference_octets_and_legacy_lengths() {
        let mut p = poll(0x1234, 0x7fff);
        assert_eq!(&p[..14], b"Art-Net\0\0\x20\0\x0e\x20\x10");
        assert_eq!(&p[14..], &[0x7f, 0xff, 0x12, 0x34, 0, 0, 0, 0]);
        assert_eq!(read_poll(&p).unwrap(), Some(0x1234..=0x7fff));
        for n in 0..=22 {
            assert_eq!(read_poll(&p[..n]).is_ok(), n >= 18);
        }
        p[12] = 0;
        assert!(read_poll(&p[..13]).is_err());
        assert_eq!(read_poll(&p[..14]).unwrap(), None);
        let p = poll_reply(&[0x1235, 0x123a, 0x1240], 1);
        assert_eq!(&p[..10], b"Art-Net\0\0\x21");
        assert_eq!(p[10..20], [127, 0, 0, 19, 0x36, 0x19, 0, 1, 0x12, 3]);
        assert_eq!(&p[108..125], b"#0000 [0001] Lab\0");
        assert_eq!(p[172..178], [0, 3, 128, 128, 128, 0]);
        assert_eq!(p[178..190], [0; 12]);
        assert_eq!(p[190..194], [4, 9, 15, 0]);
        assert_eq!(p[207..217], [127, 0, 0, 19, 1, 8, 0xb0, 0xb0, 0xb0, 0]);
        assert_eq!(p[217..], [0; 22]);
        for n in 0..=239 {
            assert_eq!(read_reply(&p[..n]).is_ok(), n >= 207, "length {n}");
        }
        let reply = read_reply(&p).unwrap();
        assert_eq!((reply.net, reply.bind), (18, 1));
        assert_eq!(reply.values(), [0x1235, 0x123a, 0x1240]);
        let p = poll_reply(&[32768], 64);
        assert_eq!((p[18], p[19], p[190], p[211]), (127, 15, 15, 64));
        assert_eq!(read_reply(&p).unwrap().values(), [32768]);
    }

    #[test]
    fn unsupported_polls_malformed_replies_and_repeated_ports() {
        for (i, value) in [(7, 32), (9, 0x21), (11, 13), (12, 2), (12, 4), (14, 128)] {
            let mut p = poll(0, 1);
            p[i] = value;
            assert!(read_poll(&p).is_err(), "byte {i}");
        }
        for (i, value) in [
            (0, 0),
            (8, 0x21),
            (10, 2),
            (14, 0x19),
            (18, 255),
            (19, 16),
            (26, 0),
            (44, 0),
            (115, b'+'),
            (118, b'2'),
            (172, 1),
            (173, 5),
            (173, 1),
            (174, 0x40),
            (175, 0x81),
            (182, 1),
            (190, 16),
            (191, 0),
            (200, 1),
            (207, 2),
            (211, 2),
            (212, 0),
        ] {
            let mut p = poll_reply(&[257, 258], 1);
            p[i] = value;
            assert!(read_reply(&p).is_err(), "byte {i}");
        }
    }

    #[test]
    fn reserved_octets_are_zero_on_transmit_and_ignored_on_receive() {
        let mut page = sacn_page(0, 0, &[1]);
        assert_eq!(page[108..112], [0; 4]);
        page[108..112].fill(0xff);
        assert_eq!(read_page(&page).unwrap().values, [1]);

        let mut request = poll(0, 32767);
        assert_eq!(request[12] & 0xc0, 0);
        request[12] |= 0xc0;
        assert_eq!(read_poll(&request).unwrap(), Some(0..=32767));
        assert!(read_poll(&poll(17, 16)).is_err());

        let mut response = poll_reply(&[1, 2, 3, 4], 1);
        assert_eq!(response[173], 4);
        assert_eq!(response[197..200], [0; 3]);
        assert_eq!(response[229..], [0; 10]);
        for flags in &response[213..217] {
            assert_eq!(flags & 15, 0);
        }
        response[229..].fill(0xff);
        assert_eq!(read_reply(&response).unwrap().values(), [1, 2, 3, 4]);
    }

    #[test]
    fn private_pair_is_bounded_and_does_not_carry_stale_replies() {
        let mut lab = Lab::open().unwrap();
        for socket in [&lab.controller, &lab.peer] {
            assert!(!socket.broadcast().unwrap());
            assert_eq!(socket.local_addr().unwrap().ip(), Ipv4Addr::LOCALHOST);
            assert_eq!(socket.peer_addr().unwrap().ip(), Ipv4Addr::LOCALHOST);
        }
        assert_eq!(
            lab.controller.peer_addr().unwrap(),
            lab.peer.local_addr().unwrap()
        );
        assert_eq!(
            lab.peer.peer_addr().unwrap(),
            lab.controller.local_addr().unwrap()
        );
        assert!(lab
            .exchange(false, &[0; MAX_PACKET + 1], read_poll)
            .is_err());
        lab.peer.send(&poll_reply(&[1], 1)).unwrap();
        assert!(lab
            .exchange(true, &poll_reply(&[2], 1), read_reply)
            .is_err());
        lab.deadline = Instant::now();
        assert!(lab.exchange(false, &poll(0, 1), read_poll).is_err());
        drop(lab);
        assert!(command("DISCOVER ARTNET", &[3])
            .unwrap()
            .ends_with("universes=3"));
    }

    #[test]
    fn artnet_windows_include_the_last_group_and_reset_each_root() {
        // The first Net ends after seven replies, in the middle of a burst.
        for count in [7, 8, 9, 15, 16, 17] {
            let patch: Vec<_> = (0..count).map(|i| 145 + i * 16).collect();
            let (found, detail) = artnet(&Lab::open().unwrap(), &patch).unwrap();
            assert_eq!(detail, format!("polls=1 replies={count}"));
            assert_eq!(found, patch);
        }
        let full: Vec<_> = (1..=257).collect();
        for (i, (values, net, bind)) in artnet_groups(&full).enumerate() {
            assert_eq!(usize::from(net), i / 64);
            assert_eq!(usize::from(bind), i % 64 + 1);
            let packet = poll_reply(values, bind);
            assert_eq!(&packet[115..119], format!("{bind:04}").as_bytes());
            assert_eq!(read_reply(&packet).unwrap().values(), values);
            for at in 115..119 {
                let mut invalid = packet;
                invalid[at] ^= 1;
                assert!(read_reply(&invalid).is_err());
            }
        }
    }

    #[test]
    fn artnet_sparse_patch_hits_the_maximum_reply_count() {
        // Every Sub-Net contributes a reply. The 2,048 remaining universes
        // buy one more reply each time four of them share a Sub-Net.
        let patch: Vec<_> = (0..2048)
            .flat_map(|i| {
                let count = if i % 4 == 0 { 5 } else { 1 };
                (1..=count).map(move |j| i * 16 + j)
            })
            .collect();
        assert_eq!(patch.len(), MAX_UNIVERSES);
        let mut found = Vec::new();
        for (group, net, bind) in artnet_groups(&patch) {
            let reply = read_reply(&poll_reply(group, bind)).unwrap();
            assert_eq!((reply.net, reply.bind), (net, bind));
            found.extend_from_slice(reply.values());
        }
        assert_eq!(artnet_groups(&patch).count(), 2560);
        assert_eq!(found, patch);
    }

    #[test]
    fn artnet_overlaps_bounded_batches_and_preserves_the_last_partial_group() {
        for count in [0, 1, 3, 4, 5, 8, 9, 17, 255, 256, 257, 4096] {
            let patch: Vec<_> = (1..=count).collect();
            for overlap in [false, true] {
                let (found, detail) =
                    artnet_exchange(&Lab::open().unwrap(), &patch, overlap).unwrap();
                assert_eq!(found, patch);
                assert_eq!(
                    detail,
                    format!("polls=1 replies={}", patch.len().div_ceil(4))
                );
            }
        }
    }

    #[test]
    fn artnet_consumer_error_cancels_the_producer_before_join() {
        let patch: Vec<_> = (1..=4096).collect();
        let mut wrong = poll_reply(&patch[..4], 1);
        wrong[229] = 1;
        let lab = Lab::open().unwrap();
        lab.send(&lab.peer, &wrong).unwrap();
        assert_eq!(
            artnet_exchange(&lab, &patch, true).unwrap_err(),
            "datagramme de découverte altéré"
        );
        let small = &patch[..33];
        let (found, _) = artnet_exchange(&Lab::open().unwrap(), small, true).unwrap();
        assert_eq!(found, small);
    }

    #[test]
    fn artnet_rejects_duplicates_alterations_and_late_packets_within_a_burst() {
        let patch: Vec<_> = (1..=36).collect();
        let first = poll_reply(&patch[..4], 1);
        let mut altered = first;
        altered[229] = 1; // Reserved. Parser accepts it, byte comparison must fail.
        assert!(read_reply(&altered).is_ok());
        let mut oversized = first.to_vec();
        oversized.push(0);
        for queued in [
            &first[..], // Received again when expecting the second group.
            &first[..207],
            &altered,
            &oversized,
            &poll_reply(&patch[4..8], 2),
        ] {
            let lab = Lab::open().unwrap();
            lab.send(&lab.peer, queued).unwrap();
            assert!(artnet_exchange(&lab, &patch, false).is_err());
            let other = Lab::open().unwrap();
            other.send(&other.peer, queued).unwrap();
            assert!(artnet_exchange(&other, &patch, true).is_err());
        }
        let mut lab = Lab::open().unwrap();
        lab.send(&lab.peer, &first).unwrap();
        lab.deadline = Instant::now();
        assert!(lab
            .receive(
                &lab.controller,
                &first,
                &mut [0; MAX_PACKET + 1],
                read_reply
            )
            .is_err());
    }

    #[test]
    fn command_validates_and_deduplicates_before_opening_sockets() {
        for cmd in [
            "",
            "DISCOVER",
            "DISCOVER OSC",
            "DISCOVER ARTNET 127.0.0.1",
            "DISCOVER SACN 5568",
        ] {
            assert!(command(cmd, &[]).is_err());
        }
        for cmd in ["DISCOVER SACN", "DISCOVER ARTNET"] {
            for invalid in [0, 32769, 65535] {
                assert!(command(cmd, &[invalid]).is_err());
            }
            assert!(command(cmd, &vec![1; 65536]).is_err());
            assert!(command(cmd, &(1..=4097).collect::<Vec<_>>()).is_err());
            assert!(command(cmd, &[]).unwrap().ends_with("universes=-"));
            let text = command(cmd, &[32768, 1, 2, 256, 257, 16, 17, 1, 2]).unwrap();
            assert!(text.contains("scope=patch count=7 "));
            assert!(text.ends_with("universes=1,2,16,17,256,257,32768"));
            if cmd.ends_with("ARTNET") {
                assert!(text.contains("polls=1 replies=5 "));
            }
        }
    }

    #[test]
    fn lab_at_capacity_and_pagination_boundaries() {
        let patch: Vec<_> = (1..=4096).collect();
        for (size, pages) in [(0, 1), (512, 1), (513, 2), (1024, 2), (4096, 8)] {
            let txt = command("DISCOVER SACN", &patch[..size]).unwrap();
            assert!(txt.contains(&format!("count={size} pages={pages} ")));
        }
        let txt = command("DISCOVER ARTNET", &patch).unwrap();
        assert!(txt.contains("count=4096 polls=1 replies=1024 "));
        assert!(txt.ends_with(",4095,4096"));
    }
}
