//! Restricted OSC profile shared by the console and cue bindings.
//! Paths and string arguments arrive as hex so the command language can
//! preserve case, spaces and the empty string without evaluating any text.
use std::net::{Ipv4Addr, SocketAddrV4};
type Result<T> = std::result::Result<T, String>;
pub const CUE: &str = "/cues/selected/cues/start_by_number";
pub const OPACITY: &str = "/surfaces/selected/opacity";

pub fn address(ip: &str, port: &str) -> Result<SocketAddrV4> {
    let addr = ip
        .parse::<Ipv4Addr>()
        .map_err(|_| "adresse IPv4 littérale attendue")?;
    if !(1..=223).contains(&addr.octets()[0]) {
        return Err("adresse d’hôte IPv4 attendue".into());
    }
    let n = port
        .parse::<u16>()
        .ok()
        .filter(|&p| p != 0 && p.to_string() == port)
        .ok_or("port UDP de 1 à 65535 attendu")?;
    Ok(SocketAddrV4::new(addr, n))
}

fn text(raw: &str) -> Result<String> {
    if raw.is_empty()
        || raw.len() > 2048
        || raw.len() % 2 != 0
        || !raw.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err("texte hexadécimal de 1 à 1024 octets attendu".into());
    }
    let mut answer = String::with_capacity(raw.len() / 2);
    for at in (0..raw.len()).step_by(2) {
        let b = u8::from_str_radix(&raw[at..at + 2], 16).map_err(|_| "hexadécimal invalide")?;
        if !(32..=126).contains(&b) {
            return Err("caractère hors du profil ASCII imprimable".into());
        }
        answer.push(char::from(b));
    }
    Ok(answer)
}
fn append(packet: &mut Vec<u8>, text: &str) {
    packet.extend_from_slice(text.as_bytes());
    packet.resize((packet.len() + 4) & !3, 0);
}

/// Refuse non-finite floats and nonzero mantissas rounded to zero.
fn real(raw: &str) -> Result<f32> {
    let value = raw.parse::<f32>().map_err(|_| "réel 32 bits attendu")?;
    let nonzero = raw
        .split(['E', 'e'])
        .next()
        .is_some_and(|m| m.bytes().any(|b| matches!(b, b'1'..=b'9')));
    if !value.is_finite() || (value == 0. && nonzero) {
        return Err("réel 32 bits non représentable".into());
    }
    Ok(value)
}

pub(crate) fn value_limit(kind: &str) -> usize {
    match kind {
        "S" => 2048,
        "F2" => 2 * 32 + 1,
        "F3" => 3 * 32 + 2,
        "F4" => 4 * 32 + 3,
        _ => 32,
    }
}

/// Encode a sequence of separate arguments in a single OSC message.
fn arguments(packet: &mut Vec<u8>, tags: &str, payload: &str) -> Result<()> {
    // Complete validation happens before admission to the bridge.
    let mut fields = payload.split(',');
    append(packet, tags);
    for _ in tags.bytes().skip(1) {
        let field = fields.next().ok_or("argument OSC manquant")?;
        if field.len() > 32 {
            return Err("argument OSC trop long".into());
        }
        packet.extend(real(field)?.to_be_bytes());
    }
    if fields.next().is_some() {
        return Err("trop d’arguments OSC".into());
    }
    Ok(())
}

pub fn packet(path_hex: &str, kind: &str, payload: &str) -> Result<Vec<u8>> {
    let path = text(path_hex)?;
    if !path.starts_with('/')
        || path
            .split('/')
            .skip(1)
            .any(|name| matches!(name, "" | "." | ".."))
        || path.bytes().any(|b| b" #*,?[]{}".contains(&b))
    {
        return Err("adresse OSC littérale attendue".into());
    }
    match path.as_str() {
        CUE if kind != "I" => return Err("cue entière attendue".into()),
        OPACITY if kind != "F" => return Err("opacité flottante attendue".into()),
        _ => (),
    }
    let mut result = Vec::with_capacity(path.len() + 12);
    append(&mut result, &path);
    let arg = |v: &mut Vec<u8>, tag| v.extend_from_slice(&[b',', tag, 0, 0]);
    match kind {
        "I" => {
            let n = payload
                .parse::<i32>()
                .map_err(|_| "entier signé 32 bits attendu")?;
            if path == CUE && !(1..=65536).contains(&n) {
                return Err("cue hors plage".into());
            }
            arg(&mut result, b'i');
            result.extend(n.to_be_bytes());
        }
        "F" => {
            let n = real(payload)?;
            if path == OPACITY && !(0.0..=1.0).contains(&n) {
                return Err("opacité hors plage".into());
            }
            arg(&mut result, b'f');
            result.extend(n.to_be_bytes());
        }
        "F2" => arguments(&mut result, ",ff", payload)?,
        "F3" => arguments(&mut result, ",fff", payload)?,
        "F4" => arguments(&mut result, ",ffff", payload)?,
        "S" => {
            let s = if payload == "-" {
                String::new()
            } else {
                text(payload)?
            };
            arg(&mut result, b's');
            append(&mut result, &s);
        }
        "T" | "B" | "IMP" if payload == "-" => arg(
            &mut result,
            match kind {
                "T" => b'T',
                "B" => b'F',
                _ => b'I',
            },
        ),
        _ => return Err("valeur ou type OSC hors profil".into()),
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn hex(s: &str) -> String {
        use std::fmt::Write;
        let mut encoded = String::new();
        for b in s.bytes() {
            write!(encoded, "{b:02X}").unwrap();
        }
        encoded
    }
    #[test]
    fn types_case_endianness_and_padding() {
        for (k, v, expected) in [
            ("I", "-2147483648", &b",i\0\0\x80\0\0\0"[..]),
            ("F", "5.E-1", b",f\0\0?\0\0\0"),
            ("T", "-", b",T\0\0"),
            ("B", "-", b",F\0\0"),
            ("IMP", "-", b",I\0\0"),
            ("S", "-", b",s\0\0\0\0\0\0"),
            ("S", "20234162", b",s\0\0 #Ab\0\0\0\0"),
        ] {
            assert_eq!(
                packet("2F614258", k, v).unwrap(),
                [&b"/aBX\0\0\0\0"[..], expected].concat()
            );
        }
        let path = hex(&format!("/{}", "x".repeat(1023)));
        assert_eq!(packet(&path, "S", &"20".repeat(1024)).unwrap().len(), 2060);
        assert_eq!(
            packet(&hex(CUE), "I", "65536").unwrap(),
            crate::video::osc("CUE", "65536").unwrap()
        );
        assert_eq!(
            packet(&hex(OPACITY), "F", "0.6").unwrap(),
            crate::video::osc("OPACITY", "0.6").unwrap()
        );
    }
    #[test]
    fn independent_float_arguments_fill_a_single_padded_type_string() {
        for (kind, input, tags, data) in [
            (
                "F2",
                "-0.0,1",
                &b",ff\0"[..],
                &b"\x80\0\0\0\x3f\x80\0\0"[..],
            ),
            (
                "F3",
                "0,1,-2.5",
                b",fff\0\0\0\0",
                b"\0\0\0\0\x3f\x80\0\0\xc0\x20\0\0",
            ),
            (
                "F4",
                ".5,-1,2E0,4.",
                b",ffff\0\0\0",
                b"\x3f\0\0\0\xbf\x80\0\0\x40\0\0\0\x40\x80\0\0",
            ),
        ] {
            assert_eq!(
                packet(&hex("/xy"), kind, input).unwrap(),
                [&b"/xy\0"[..], tags, data].concat()
            );
            for path in [CUE, OPACITY] {
                assert!(packet(&hex(path), kind, input).is_err());
            }
        }
        for (kind, value) in [
            ("F2", "0"),
            ("F2", "1,"),
            ("F2", "1, 2"),
            ("F2", "1,,2"),
            ("F3", "1,2,3,4"),
            ("F3", "1,2,3,"),
            ("F3", "0,NaN,0"),
            ("F4", "0,0,-Inf,1"),
            ("F4", "0,1E-60,0,1"),
            ("F4", "1,0,1,1E60"),
            ("F2", "1,x"),
            ("F5", "1,2,3,4,5"),
            ("F", "0,1"),
        ] {
            assert!(packet(&hex("/xy"), kind, value).is_err(), "{kind} {value}");
        }
        let bound = "1".repeat(32);
        assert!(packet(&hex("/xy"), "F2", &format!("{bound},0")).is_ok());
        assert!(packet(&hex("/xy"), "F2", &format!("{bound}0,0")).is_err());
    }

    #[test]
    fn invalid_paths_and_values_do_not_form_messages() {
        for raw in [
            "", "/", "/ok/", "x", "/x//a", "/a/.", "/x/../A", "/a/*", "/x?", "/x y", "/x\0",
            "/\u{7f}", "/€", "/x#", "/x,y", "/x[4]", "/x{1}",
        ] {
            assert!(packet(&hex(raw), "I", "0").is_err(), "{raw}");
        }
        for (k, v) in [
            ("S", "00"),
            ("S", "F"),
            ("S", "+4"),
            ("S", "zz"),
            ("S", "FF"),
            ("F", "1E-2000"),
            ("F", "inf"),
            ("F", "NaN"),
            ("I", "2147483648"),
            ("T", "1"),
            ("B", "0"),
            ("IMP", "0"),
            ("NO", "-"),
        ] {
            assert!(packet("2F61", k, v).is_err());
        }
        assert!(packet(&hex(CUE), "I", "0").is_err());
        assert!(packet(&hex(CUE), "F", "2").is_err());
        assert!(packet(&hex(OPACITY), "F", "1.5").is_err());
        assert!(packet(&hex(OPACITY), "I", "1").is_err());
    }
    #[test]
    fn literal_addresses_only() {
        for ip in [
            "0.0.0.0",
            "0.1.0.1",
            "224.0.0.1",
            "255.255.255.255",
            "localhost",
            "host.invalid",
            "::1",
        ] {
            assert!(address(ip, "80").is_err());
        }
        for port in ["0", "-1", "080", "65536", ""] {
            assert!(address("127.0.0.1", port).is_err());
        }
    }
}
