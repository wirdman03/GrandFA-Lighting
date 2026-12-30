//! Local video peer. No address, interface or port is accepted from a show.
use lanterne::video::osc;
use std::{
    collections::{BTreeMap, BTreeSet},
    io::{self, Read, Write},
    net::{Ipv4Addr, Shutdown, TcpListener, TcpStream, UdpSocket},
    time::{Duration, Instant},
};

const LIMIT: Duration = Duration::from_millis(200);
const LOCAL: (Ipv4Addr, u16) = (Ipv4Addr::LOCALHOST, 0);
// Independent byte fixture for the original profile.
#[cfg(test)]
const TREE: &str = concat!(
    r#"{"FULL_PATH":"/","CONTENTS":{"cues":{"FULL_PATH":"/cues","CONTENTS":{"selected":{"FULL_PATH":"/cues/selected","CONTENTS":{"cues":{"FULL_PATH":"/cues/selected/cues","CONTENTS":{"start_by_number":{"FULL_PATH":"/cues/selected/cues/start_by_number","TYPE":"i","ACCESS":2,"RANGE":[{"MIN":1,"MAX":65536}]}}}}}}},"#,
    r#""surfaces":{"FULL_PATH":"/surfaces","CONTENTS":{"selected":{"FULL_PATH":"/surfaces/selected","CONTENTS":{"opacity":{"FULL_PATH":"/surfaces/selected/opacity","TYPE":"f","ACCESS":2,"RANGE":[{"MIN":0,"MAX":1}]}}}}}}}"#
);

// Only trusted, build-time literals can enter this local HTTP fixture.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
enum Profile {
    #[default]
    Default,
    Missing,
    Renamed,
    Type,
    Range,
    ReadOnly,
    Empty,
}

#[derive(Clone, Copy)]
struct Leaf {
    name: &'static str,
    kind: char,
    access: u8,
    min: f64,
    max: f64,
}
const CUE: Leaf = Leaf {
    name: "start_by_number",
    kind: 'i',
    access: 2,
    min: 1.,
    max: 65536.,
};
const OPACITY: Leaf = Leaf {
    name: "opacity",
    kind: 'f',
    access: 2,
    min: 0.,
    max: 1.,
};

impl Profile {
    fn parse(name: &str) -> Result<Self, String> {
        Ok(match name {
            "DEFAULT" => Self::Default,
            "MISSING" => Self::Missing,
            "RENAMED" => Self::Renamed,
            "TYPE" => Self::Type,
            "RANGE" => Self::Range,
            "READONLY" => Self::ReadOnly,
            "EMPTY" => Self::Empty,
            _ => return Err("profil OSCQuery inconnu".into()),
        })
    }
    fn name(self) -> &'static str {
        match self {
            Self::Default => "DEFAULT",
            Self::Missing => "MISSING",
            Self::Renamed => "RENAMED",
            Self::Type => "TYPE",
            Self::Range => "RANGE",
            Self::ReadOnly => "READONLY",
            Self::Empty => "EMPTY",
        }
    }
    fn cue(self) -> Option<Leaf> {
        match self {
            Self::Missing | Self::Empty => None,
            Self::Type => Some(Leaf { kind: 'f', ..CUE }),
            Self::ReadOnly => Some(Leaf { access: 1, ..CUE }),
            _ => Some(CUE),
        }
    }
    fn opacity(self) -> Option<Leaf> {
        match self {
            Self::Empty => None,
            Self::Renamed => Some(Leaf {
                name: "alpha",
                ..OPACITY
            }),
            Self::Range => Some(Leaf {
                max: 0.5,
                ..OPACITY
            }),
            _ => Some(OPACITY),
        }
    }
    fn check(self, kind: &str) -> Result<(), String> {
        let (leaf, expected) = match kind {
            "CUE" => (self.cue(), CUE),
            "OPACITY" => (self.opacity(), OPACITY),
            _ => return Err("action OSC inconnue".into()),
        };
        let reason = match leaf {
            None => "chemin absent",
            Some(l) if l.name != expected.name => "chemin renommé",
            Some(l) if l.kind != expected.kind => "type incompatible",
            Some(l) if l.access & 2 == 0 => "écriture interdite",
            Some(l) if l.min > expected.min || l.max < expected.max => "plage incompatible",
            _ => return Ok(()),
        };
        Err(format!("OSC {kind} bloqué ({reason})"))
    }
    fn tree(self) -> String {
        fn branch(path: &str, leaf: Leaf) -> String {
            let Leaf {
                name,
                kind,
                access,
                min,
                max,
            } = leaf;
            let mut json = format!(
                r#""{name}":{{"FULL_PATH":"{path}/{name}","TYPE":"{kind}","ACCESS":{access},"RANGE":[{{"MIN":{min},"MAX":{max}}}]}}"#
            );
            let mut parent = path;
            while let Some((prefix, name)) = parent.rsplit_once('/') {
                json = format!(r#""{name}":{{"FULL_PATH":"{parent}","CONTENTS":{{{json}}}}}"#);
                parent = prefix;
            }
            json
        }
        let rows = [
            self.cue().map(|leaf| branch("/cues/selected/cues", leaf)),
            self.opacity()
                .map(|leaf| branch("/surfaces/selected", leaf)),
        ]
        .into_iter()
        .flatten()
        .collect::<Vec<_>>()
        .join(",");
        format!(r#"{{"FULL_PATH":"/","CONTENTS":{{{rows}}}}}"#)
    }
}

fn query(available: bool, profile: Profile) -> io::Result<String> {
    let listener = TcpListener::bind(LOCAL)?;
    let addr = listener.local_addr()?;
    let mut client = TcpStream::connect_timeout(&addr, LIMIT)?;
    listener.set_nonblocking(true)?;
    let deadline = Instant::now() + LIMIT;
    let (mut peer, remote) = loop {
        match listener.accept() {
            Err(e) if e.kind() == io::ErrorKind::WouldBlock && Instant::now() < deadline => {
                std::thread::sleep(Duration::from_millis(1))
            }
            result => break result?,
        }
    };
    peer.set_nonblocking(false)?;
    if remote != client.local_addr()? {
        return Err(io::Error::other("pair HTTP inattendu"));
    }
    drop(listener);
    for socket in [&peer, &client] {
        socket.set_read_timeout(Some(LIMIT))?;
        socket.set_write_timeout(Some(LIMIT))?;
    }
    let request = format!("GET / HTTP/1.1\r\nHost: {addr}\r\nConnection: close\r\n\r\n");
    client.write_all(request.as_bytes())?;
    client.shutdown(Shutdown::Write)?;
    let mut received = String::new();
    (&peer).take(512).read_to_string(&mut received)?;
    if received != request {
        return Err(io::Error::other("requête HTTP invalide"));
    }
    let expected = profile.tree();
    let (status, body) = if available {
        ("200 OK", expected.as_str())
    } else {
        ("503 Service Unavailable", "{}")
    };
    write!(peer, "HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len())?;
    peer.shutdown(Shutdown::Write)?;
    let mut reply = String::new();
    client.take(4096).read_to_string(&mut reply)?;
    check_reply(&reply, &expected)
}

fn check_reply(reply: &str, expected: &str) -> io::Result<String> {
    let (headers, body) = reply
        .split_once("\r\n\r\n")
        .ok_or_else(|| io::Error::other("réponse HTTP incomplète"))?;
    let mut lines = headers.lines();
    if lines.next() != Some("HTTP/1.1 200 OK") {
        return Err(io::Error::other("OSCQuery indisponible"));
    }
    let length = format!("Content-Length: {}", body.len());
    if !headers.lines().any(|v| v == length)
        || !headers
            .lines()
            .any(|v| v == "Content-Type: application/json")
        || body != expected
    {
        return Err(io::Error::other("arbre OSCQuery hors profil"));
    }
    Ok(body.to_owned())
}

#[derive(Debug, PartialEq, Clone, Copy)]
enum Action {
    Cue(i32),
    Opacity(f32),
}

impl Action {
    fn parse(kind: &str, value: &str) -> Result<Self, String> {
        match kind {
            "CUE" => value
                .parse::<i32>()
                .ok()
                .filter(|n| (1..=65536).contains(n))
                .map(Self::Cue)
                .ok_or("cue 1..65536".into()),
            "OPACITY" => value
                .parse::<f32>()
                .ok()
                .filter(|n| (0.0..=1.0).contains(n))
                .map(Self::Opacity)
                .ok_or("opacité 0..1".into()),
            _ => Err("action inconnue".into()),
        }
    }
}

// Validate the receiver's address, OSC padding, type, byte order and range
// independently of the outbound encoder.
fn decode(packet: &[u8]) -> Result<Action, String> {
    let (header, argument) = packet.split_last_chunk::<4>().ok_or("OSC tronqué")?;
    match header {
        b"/cues/selected/cues/start_by_number\0,i\0\0" => {
            let n = i32::from_be_bytes(*argument);
            if (1..=65536).contains(&n) {
                return Ok(Action::Cue(n));
            }
        }
        b"/surfaces/selected/opacity\0\0,f\0\0" => {
            let x = f32::from_be_bytes(*argument);
            if (0.0..=1.0).contains(&x) {
                return Ok(Action::Opacity(x));
            }
        }
        _ => {}
    }
    Err("adresse, type ou valeur OSC invalide".into())
}

fn exchange(packet: &[u8]) -> io::Result<(Vec<u8>, Duration, Instant)> {
    let sender = UdpSocket::bind(LOCAL)?;
    let peer = UdpSocket::bind(LOCAL)?;
    sender.connect(peer.local_addr()?)?;
    peer.connect(sender.local_addr()?)?;
    sender.set_write_timeout(Some(LIMIT))?;
    peer.set_read_timeout(Some(LIMIT))?;
    let mut buffer = [0; 639];
    let begin = Instant::now();
    sender.send(packet)?;
    let size = peer.recv(&mut buffer)?;
    let received = Instant::now();
    Ok((buffer[..size].to_owned(), received - begin, received))
}

type Key = (u8, u8);
fn midi_key(channel: &str, key: &str) -> Result<Key, String> {
    let ch = channel
        .parse::<u8>()
        .ok()
        .filter(|n| (1..=16).contains(n))
        .ok_or("canal MIDI 1..16")?;
    Ok((ch - 1, seven_bits(key)?))
}
fn seven_bits(s: &str) -> Result<u8, String> {
    s.parse::<u8>()
        .ok()
        .filter(|v| *v < 128)
        .ok_or("donnée MIDI 0..127".into())
}

#[derive(Default)]
pub struct Mapper {
    query_disabled: bool,
    profile: Profile,
    generation: u64,
    profile_changed: Option<Instant>,
    cue: Option<i32>,
    opacity: Option<f32>,
    notes: BTreeMap<Key, Action>,
    controllers: BTreeSet<Key>,
    held: BTreeSet<Key>,
    triggers: u64,
    osc_count: u64,
    peak_us: u128,
    pub received: Option<Instant>,
}

impl Mapper {
    fn apply(&mut self, action: Action) {
        match action {
            Action::Cue(n) => {
                self.cue = Some(n);
                self.triggers += 1
            }
            Action::Opacity(x) => self.opacity = Some(x),
        }
    }
    fn profile_status(&self) -> String {
        format!(
            "profile={} generation={} cue_ready={} opacity_ready={}",
            self.profile.name(),
            self.generation,
            self.profile.check("CUE").is_ok(),
            self.profile.check("OPACITY").is_ok()
        )
    }
    /// Reject events queued under an earlier topology, even after A -> B -> A.
    pub fn cue_at(&mut self, n: u32, issued: Instant) -> Result<String, String> {
        if self
            .profile_changed
            .is_some_and(|changed| issued <= changed)
        {
            return Err("déclenchement périmé après changement de profil".into());
        }
        self.command(&format!("MM CUE {n}"))
    }
    fn status(&self) -> String {
        format!(
            "cue={} opacity={} triggers={} held={} osc_count={} peak_us={} query={} {}",
            self.cue.map_or_else(|| "-".to_string(), |n| n.to_string()),
            self.opacity
                .map_or_else(|| "-".to_string(), |v| v.to_string()),
            self.triggers,
            self.held.len(),
            self.osc_count,
            self.peak_us,
            !self.query_disabled,
            self.profile_status()
        )
    }
    pub fn command(&mut self, line: &str) -> Result<String, String> {
        let upper = line.to_ascii_uppercase();
        let tokens: Vec<_> = upper.split_whitespace().collect();
        match tokens.as_slice() {
            ["MM", "PROFILE"] => Ok(format!("MM PROFILE {}", self.profile_status())),
            ["MM", "PROFILE", name] => {
                let next = Profile::parse(name)?;
                if next != self.profile {
                    self.profile = next;
                    self.generation += 1;
                    self.profile_changed = Some(Instant::now());
                    self.received = None;
                }
                Ok(format!("MM PROFILE {}", self.profile_status()))
            }
            ["MM", "QUERY"] => {
                let tree = query(!self.query_disabled, self.profile).map_err(|e| e.to_string())?;
                Ok(format!("MM QUERY {tree}"))
            }
            ["MM", "QUERY", mode @ ("OFF" | "ON")] => {
                self.query_disabled = *mode == "OFF";
                Ok(format!("MM QUERY {mode}"))
            }
            ["MM", "STATUS"] => Ok(format!("MM STATUS {}", self.status())),
            ["MM", kind @ ("CUE" | "OPACITY"), value] => {
                let expected = Action::parse(kind, value)?;
                self.profile.check(kind)?;
                let packet = osc(kind, value)?;
                let (received, latency, at) = exchange(&packet).map_err(|e| e.to_string())?;
                let action = decode(&received)?;
                if action != expected {
                    return Err("écart de réception OSC".into());
                }
                self.apply(action);
                self.received = Some(at);
                self.osc_count += 1;
                self.peak_us = self.peak_us.max(latency.as_micros());
                Ok(format!(
                    "MM {kind} {value} udp_us={} {}",
                    latency.as_micros(),
                    self.status()
                ))
            }
            ["MM", "BIND", "NOTE", ch, n, cue] => {
                self.notes
                    .insert(midi_key(ch, n)?, Action::parse("CUE", cue)?);
                Ok(tokens.join(" "))
            }
            ["MM", "BIND", "CC", ch, n, "OPACITY"] => {
                let key = midi_key(ch, n)?;
                if key.1 >= 120 {
                    return Err("CC réservé au mode de canal".into());
                }
                self.controllers.insert(key);
                Ok(tokens.join(" "))
            }
            ["MM", kind @ ("NOTE" | "CC"), ch, n, value] => {
                let key = midi_key(ch, n)?;
                let data = seven_bits(value)?;
                let code = if *kind == "NOTE" {
                    if data == 0 {
                        self.held.remove(&key);
                    } else if self.held.insert(key) {
                        if let Some(&action) = self.notes.get(&key) {
                            self.apply(action)
                        }
                    }
                    0x90
                } else {
                    if key.1 >= 120 {
                        return Err("CC réservé au mode de canal".into());
                    }
                    if self.controllers.contains(&key) {
                        self.apply(Action::Opacity(f32::from(data) / 127.0))
                    }
                    0xb0
                };
                Ok(format!(
                    "MM {kind} bytes={:02x}{:02x}{data:02x} {}",
                    code | key.0,
                    key.1,
                    self.status()
                ))
            }
            _ => Err("commande MM invalide".into()),
        }
    }
}

/// Simulator return path: encode one universe, pass through a connected
/// loopback socket and forward only the received bytes to the rendering bus.
pub fn simulate_frame(words: &[&str]) -> Result<String, String> {
    use lanterne::wire::{art_dmx, sacn_data};
    use std::fmt::Write;
    fn decode<const N: usize>(s: &str) -> Result<[u8; N], String> {
        if s.len() != N * 2 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err(format!("{N} octets hex attendus"));
        }
        Ok(std::array::from_fn(|i| {
            u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()
        }))
    }
    let ["MM", "FRAME", protocol, source, u, n, priority, hex] = words else {
        return Err("MM FRAME protocole source univers compteur priorité octets".into());
    };
    let u = u.parse::<u16>().map_err(|_| "univers invalide")?;
    let n = n.parse::<u8>().map_err(|_| "compteur invalide")?;
    let priority = priority.parse::<u8>().map_err(|_| "priorité invalide")?;
    let slots = decode(hex)?;
    let packet = match *protocol {
        "ARTNET" if (1..=32768).contains(&u) && n != 0 && priority == 100 => {
            art_dmx(u, n, &slots).to_vec()
        }
        "SACN" => sacn_data(u, n, priority, decode(source)?, &slots)?.to_vec(),
        _ => return Err("profil ArtDmx ou sACN invalide".into()),
    };
    let (received, _, _) = exchange(&packet).map_err(|e| e.to_string())?;
    if received != packet {
        return Err("capture vidéo incomplète".into());
    }
    let mut msg = format!("FEED {protocol} {source} ");
    for b in received {
        write!(msg, "{b:02X}").unwrap();
    }
    Ok(msg)
}
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn query_roundtrip_fallback() {
        let mut peer = Mapper::default();
        assert_eq!(
            peer.command("mm query").unwrap(),
            format!("MM QUERY {TREE}")
        );
        peer.command("MM QUERY OFF").unwrap();
        assert!(peer.command("MM QUERY").is_err());
        peer.command("MM CUE 7").unwrap();
        peer.command("MM QUERY ON").unwrap();
        assert!(peer.command("MM QUERY").is_ok());
        assert!(peer.command("MM STATUS").unwrap().contains("cue=7 "));
    }

    #[test]
    fn reject_partial_or_invalid_tree() {
        let payload = format!(
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{TREE}",
            TREE.len()
        );
        assert!(check_reply(&payload, TREE).is_ok());
        assert!(check_reply(&payload[..payload.len() - 1], TREE).is_err());
        assert!(check_reply(&payload.replace("\"f\"", "\"i\""), TREE).is_err());
        assert!(check_reply(&payload.replace("application/json", "text/plain"), TREE).is_err());
    }

    #[test]
    fn profiles_block_incompatible_routes_only() {
        let mut m = Mapper::default();
        for (name, token, cue, opacity) in [
            ("MISSING", r#""surfaces""#, false, true),
            ("RENAMED", r#""alpha""#, true, false),
            ("TYPE", r#"/start_by_number","TYPE":"f""#, false, true),
            ("RANGE", r#""MAX":0.5"#, true, false),
            ("READONLY", r#""ACCESS":1"#, false, true),
            ("EMPTY", r#""CONTENTS":{}"#, false, false),
            ("DEFAULT", r#"/start_by_number","TYPE":"i""#, true, true),
        ] {
            let state = m.command(&format!("MM PROFILE {name}")).unwrap();
            assert!(state.contains(&format!("cue_ready={cue} opacity_ready={opacity}")));
            let tree = m.command("MM QUERY").unwrap();
            assert!(tree.contains(token), "{tree}");
            if name == "MISSING" {
                assert!(!tree.contains("start_by_number"));
            }
            if name == "RENAMED" {
                assert!(!tree.contains("opacity"));
            }
            let count = m.osc_count;
            let triggers = m.triggers;
            assert_eq!(m.command("MM CUE 5").is_ok(), cue);
            assert_eq!(m.command("MM OPACITY 0.1").is_ok(), opacity);
            assert_eq!(m.osc_count, count + u64::from(cue) + u64::from(opacity));
            assert_eq!(m.triggers, triggers + u64::from(cue));
        }
        let status = m.status();
        assert!(m.command("MM PROFILE TYPO").is_err());
        assert_eq!(m.status(), status);
    }

    #[test]
    fn queued_cue_expires_across_reconnect() {
        let mut m = Mapper::default();
        let issued = Instant::now();
        m.cue_at(1, issued).unwrap();
        m.command("MM PROFILE EMPTY").unwrap();
        assert!(m.received.is_none());
        m.command("MM QUERY OFF").unwrap();
        assert!(m.command("MM CUE 2").is_err());
        m.command("MM PROFILE DEFAULT").unwrap();
        m.command("MM PROFILE DEFAULT").unwrap();
        assert_eq!(m.generation, 2);
        m.command("MM QUERY ON").unwrap();
        m.command("MM QUERY").unwrap();
        assert!(m.cue_at(2, issued).is_err());
        assert_eq!(m.cue, Some(1));
        assert_eq!(m.triggers, 1);
        m.cue_at(3, m.profile_changed.unwrap() + Duration::from_nanos(1))
            .unwrap();
        assert_eq!(m.cue, Some(3));
        assert_eq!(m.triggers, 2);
    }

    #[test]
    fn osc_udp_roundtrip_and_invalid_packets() {
        let mut peer = Mapper::default();
        for line in [
            "MM CUE 1",
            "MM CUE 65536",
            "MM OPACITY 0",
            "MM OPACITY 1",
            "MM OPACITY 0.25",
        ] {
            assert!(peer.command(line).unwrap().contains("udp_us="));
        }
        assert_eq!(peer.cue, Some(65536));
        assert_eq!(peer.opacity, Some(0.25));
        assert_eq!(peer.osc_count, 5);
        let mut p = osc("CUE", "1").unwrap();
        let tag = p.len() - 7;
        p[tag] = b'f';
        assert!(decode(&p).is_err());
        assert!(decode(&p[..2]).is_err());
        let mut p = osc("OPACITY", "1").unwrap();
        let pos = p.len() - 4;
        p[pos..].copy_from_slice(&f32::NAN.to_be_bytes());
        assert!(decode(&p).is_err());
    }

    #[test]
    fn midi_assignments_holds_release_and_feedback() {
        let mut peer = Mapper::default();
        peer.command("MM BIND NOTE 16 60 41").unwrap();
        peer.command("MM NOTE 1 60 32").unwrap();
        assert!(peer.cue.is_none());
        peer.command("MM NOTE 1 60 0").unwrap();
        let reply = peer.command("MM NOTE 16 60 127").unwrap();
        assert!(reply.contains("bytes=9f3c7f"));
        assert!(reply.contains("cue=41 "));
        peer.command("MM NOTE 16 60 100").unwrap();
        peer.command("MM STATUS").unwrap();
        assert_eq!(peer.triggers, 1);
        peer.command("MM NOTE 16 60 0").unwrap();
        assert!(peer.held.is_empty());
        peer.command("MM NOTE 16 60 1").unwrap();
        assert_eq!(peer.triggers, 2);
        peer.command("MM BIND CC 1 11 OPACITY").unwrap();
        assert!(peer
            .command("MM CC 1 11 127")
            .unwrap()
            .contains("bytes=b00b7f"));
        assert_eq!(peer.opacity, Some(1.0));
        peer.command("MM CC 1 11 0").unwrap();
        assert_eq!(peer.opacity, Some(0.0));
    }

    #[test]
    fn invalid_commands_do_not_change_state() {
        let mut peer = Mapper::default();
        let state = peer.status();
        for cmd in [
            "MM CUE 0",
            "MM CUE 65537",
            "MM OPACITY NaN",
            "MM OPACITY 1.1",
            "MM NOTE 0 60 1",
            "MM NOTE 17 1 4",
            "MM CC 1 120 12",
            "MM CC 1 20 128",
            "MM BIND NOTE 2 34 99999",
            "MM QUERY http://remote",
            "MM CUE 1 host",
        ] {
            assert!(peer.command(cmd).is_err(), "{cmd}");
            assert_eq!(peer.status(), state);
        }
    }
}
