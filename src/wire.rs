//! Fixed-size, allocation-free encoders. No transport or clock in this module.

/// Reserved synthetic source identity, never accepted on input.
pub const LAB_CID: [u8; 16] = [
    0x4c, 0x41, 0x4e, 0x54, 0x45, 0x52, 0x4e, 0x45, 0x81, 0x33, 0x78, 0x14, 0xa4, 0x77, 0x12, 0x09,
];

/// E1.31-2018 §6.7.1 and Appendix A. This resets packet ordering only.
/// Route ownership and the local level hold have their own deadlines.
pub const SACN_LOSS_MS: u64 = 2_500;

/// E1.31-2018 §6.7.2 for one source, universe and packet type.
/// None rejects a duplicate or a packet one to nineteen places behind.
/// Some(n) accepts the packet. Only a positive signed delta supplies a
/// loss estimate: a larger discontinuity could also be a sender reset.
pub fn sacn_gap(previous: u8, current: u8) -> Option<u64> {
    match current.wrapping_sub(previous) as i8 {
        -19..=0 => None,
        n @ 1..=127 => Some((n - 1) as u64),
        _ => Some(0),
    }
}

/// Lanterne's ArtDmx cursor resets after four seconds of inactivity.
/// Zero disables sequencing. Neither event refreshes a route's hold.
pub const ARTNET_IDLE_MS: u64 = 4000;

/// Return the estimated number of missing packets, or reject the pair.
/// The numbered ring is 1..=255. Zero on either side removes the baseline.
pub fn artnet_gap(previous: u8, current: u8) -> Option<u64> {
    if previous == 0 || current == 0 {
        return Some(0);
    }
    let d = (u16::from(current) + 255 - u16::from(previous)) % 255;
    (1..=127).contains(&d).then(|| u64::from(d - 1))
}

/// Encode a full universe. Callers must validate the patch and advance the
/// sequence 1..=255, skipping zero (which disables packet ordering).
///
/// # Panics
/// If the logical universe is outside 1..=32768 or the sequence is zero.
pub fn art_dmx(universe: u16, seq: u8, data: &[u8; 512]) -> [u8; 530] {
    assert!((1..=32768).contains(&universe), "invalid Art-Net universe");
    assert_ne!(seq, 0, "disabled sequence");
    let mut packet = [0; 530];
    packet[..8].copy_from_slice(b"Art-Net\0");
    packet[8..10].copy_from_slice(&0x5000_u16.to_le_bytes());
    packet[10..12].copy_from_slice(&14_u16.to_be_bytes());
    packet[12] = seq;
    // Physical input at 13 stays zero. Port-Address is zero-based.
    packet[14..16].copy_from_slice(&(universe - 1).to_le_bytes());
    packet[16..18].copy_from_slice(&512_u16.to_be_bytes());
    packet[18..].copy_from_slice(data);
    packet
}

/// ANSI E1.31-2018 data PDU, no synchronization, NULL start code.
/// The caller supplies a stable UUID for the source and a sequence wrapping
/// from 255 to 0 independently per universe. No source discovery here.
pub fn sacn_data(
    universe: u16,
    seq: u8,
    priority: u8,
    cid: [u8; 16],
    data: &[u8; 512],
) -> Result<[u8; 638], &'static str> {
    if !(1..=63999).contains(&universe) {
        return Err("invalid sACN universe");
    }
    if priority > 200 {
        return Err("invalid sACN priority");
    }
    if cid == [0; 16] {
        return Err("nil sACN CID");
    }
    let mut packet = [0; 638];
    packet[..2].copy_from_slice(&16_u16.to_be_bytes());
    packet[4..16].copy_from_slice(b"ASC-E1.17\0\0\0");
    // Each PDU length includes its own flags/length field and all nested PDUs.
    for offset in [16, 38, 115] {
        let field = 0x7000 | (packet.len() - offset) as u16;
        packet[offset..offset + 2].copy_from_slice(&field.to_be_bytes());
    }
    packet[18..22].copy_from_slice(&4_u32.to_be_bytes());
    packet[22..38].copy_from_slice(&cid);
    packet[40..44].copy_from_slice(&2_u32.to_be_bytes());
    packet[44..52].copy_from_slice(b"Lanterne");
    packet[108] = priority;
    packet[111] = seq;
    packet[113..115].copy_from_slice(&universe.to_be_bytes());
    // DMP Set Property, address 0, increment 1, 513 values including start code.
    packet[117..125].copy_from_slice(&[2, 0xa1, 0, 0, 0, 1, 2, 1]);
    packet[126..].copy_from_slice(data);
    Ok(packet)
}

#[cfg(test)]
mod tests {
    use super::*;

    const CID: [u8; 16] = [
        0x31, 1, 2, 3, 4, 5, 0x46, 7, 0x88, 9, 10, 11, 12, 13, 14, 15,
    ];

    #[test]
    fn art_dmx_mixed_endianness_and_slots() {
        let slots = std::array::from_fn(|i| (i % 251) as u8);
        let packet = art_dmx(0x1235, 255, &slots);
        assert_eq!(
            &packet[..18],
            b"Art-Net\0\x00\x50\x00\x0e\xff\x00\x34\x12\x02\x00"
        );
        assert_eq!(&packet[18..], &slots);
    }

    #[test]
    fn art_dmx_address_boundaries() {
        for (universe, port) in [
            (1, [0, 0]),
            (256, [255, 0]),
            (257, [0, 1]),
            (32768, [255, 127]),
        ] {
            let packet = art_dmx(universe, 1, &[0; 512]);
            assert_eq!(packet[12], 1);
            assert_eq!(packet[14..16], port);
        }
    }

    #[test]
    #[should_panic(expected = "invalid Art-Net universe")]
    fn art_dmx_rejects_zero() {
        art_dmx(0, 1, &[0; 512]);
    }

    #[test]
    #[should_panic(expected = "invalid Art-Net universe")]
    fn art_dmx_rejects_out_of_range() {
        art_dmx(32769, 1, &[0; 512]);
    }

    #[test]
    #[should_panic(expected = "disabled sequence")]
    fn art_dmx_requires_ordering() {
        art_dmx(1, 0, &[0; 512]);
    }

    #[test]
    fn sacn_full_data_packet() {
        let slots = std::array::from_fn(|i| (i % 239 + 1) as u8);
        let p = sacn_data(0x1234, 255, 200, CID, &slots).unwrap();
        assert_eq!(&p[..16], b"\0\x10\0\0ASC-E1.17\0\0\0");
        assert_eq!(p[16..22], [0x72, 0x6e, 0, 0, 0, 4]);
        assert_eq!(p[22..38], CID);
        assert_eq!(p[38..44], [0x72, 0x58, 0, 0, 0, 2]);
        assert_eq!(&p[44..52], b"Lanterne");
        assert_eq!(p[52..108], [0; 56]);
        assert_eq!(p[108..115], [200, 0, 0, 255, 0, 0x12, 0x34]);
        assert_eq!(p[115..126], [0x72, 0x0b, 2, 0xa1, 0, 0, 0, 1, 2, 1, 0]);
        assert_eq!(&p[126..], &slots);
    }

    #[test]
    fn sacn_domain_and_zero_sequence() {
        for universe in [1, 63999] {
            let packet = sacn_data(universe, 0, 0, CID, &[0; 512]).unwrap();
            assert_eq!(packet[111], 0);
            assert_eq!(packet[113..115], universe.to_be_bytes());
        }
        for (u, priority, cid) in [
            (0, 100, CID),
            (64000, 100, CID),
            (1, 201, CID),
            (1, 100, [0; 16]),
        ] {
            assert!(sacn_data(u, 0, priority, cid, &[0; 512]).is_err());
        }
    }
}
