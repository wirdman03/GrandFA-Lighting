//! Decode an isolated ArtTimeCode datagram. No listener and no discovery.
pub fn decode(hex: &str, stream: u8) -> Result<u64, String> {
    if hex.len() != 38 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("ArtTimeCode attend 19 octets hexadécimaux".into());
    }
    let p: [u8; 19] =
        std::array::from_fn(|i| u8::from_str_radix(&hex[i * 2..i * 2 + 2], 16).unwrap());
    decode_bytes(&p, stream)
}

/// Decode the datagram without allocating or converting it to command text.
pub fn decode_bytes(p: &[u8], stream: u8) -> Result<u64, String> {
    if p.len() != 19 || &p[..12] != b"Art-Net\0\0\x97\0\x0e" || p[13] != stream {
        return Err("en-tête ou flux ArtTimeCode incorrect".into());
    }
    crate::time_inputs::position(p[18], p[17], p[16], p[15], p[14])
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn time_labels() {
        let ms = |tail: &str| decode(&format!("4172742D4E6574000097000E0000{tail}"), 0);
        assert_eq!(ms("0C00000000"), Ok(500));
        assert_eq!(ms("0100000001"), Ok(40));
        assert_eq!(ms("0F00000003"), Ok(500));
        assert_eq!(ms("0200010002"), Ok(60060));
        assert_eq!(ms("00000A0002"), Ok(599999));
        assert_eq!(ms("0000000102"), Ok(3599996));
        for bad in [
            "0000010002",
            "0100010002",
            "1800000000",
            "003C000001",
            "0000001800",
            "0000000004",
        ] {
            assert!(ms(bad).is_err())
        }
        assert!(decode("4172742D4E6574000097000E00000000000001", 2).is_err());
    }
}
