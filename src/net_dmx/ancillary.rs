//! Safe parsing of system-provided IPv4 sender and destination metadata.
//! Windows and Linux use 64-bit CMSG lengths on the supported targets.
//! Darwin uses 32-bit lengths and alignment even on a 64-bit host.
use super::{multicast::Destination, *};

#[derive(Clone, Copy)]
pub(super) struct Layout {
    pub kind: i32,
    pub truncated: u32,
    pub incomplete: u32,
    darwin: bool,
    windows: bool,
}

#[cfg(any(test, target_os = "macos"))]
pub(super) const MAC: Layout = Layout {
    kind: 26,
    truncated: 0x10,
    incomplete: 0x20,
    darwin: true,
    windows: false,
};
#[cfg(any(test, target_os = "linux"))]
pub(super) const LINUX: Layout = Layout {
    kind: 8,
    truncated: 0x20,
    incomplete: 8,
    darwin: false,
    windows: false,
};
#[cfg(any(test, windows))]
pub(super) const WIN: Layout = Layout {
    kind: 19,
    truncated: 0x100,
    incomplete: 0x200,
    darwin: false,
    windows: true,
};

pub(super) fn interface_error() -> io::Error {
    io::Error::other("adresse IPv4 de l’interface absente ou ambiguë")
}

/// Multiple records for the same address must all designate the same
/// nonzero interface. The native enumerators have separate bounded storage.
pub(super) fn check_identity(found: &mut Option<u32>, index: u32) -> io::Result<()> {
    if index == 0 || found.is_some_and(|other| other != index) {
        return Err(interface_error());
    }
    *found = Some(index);
    Ok(())
}

impl Layout {
    /// Winsock reads back the host-order interface index. Unix returns
    /// an IPv4 address expressed as four bytes in network order.
    pub(super) fn output_matches(self, local: Ipv4Addr, index: u32, reported: u32) -> bool {
        index != 0
            && reported != 0
            && if self.windows {
                reported == index
            } else {
                reported.to_ne_bytes() == local.octets()
            }
    }

    pub(super) fn ipv4(self, first: [u8; 2]) -> bool {
        if self.darwin {
            first == [16, 2]
        } else {
            u16::from_ne_bytes(first) == 2
        }
    }

    fn parse(self, mut data: &[u8]) -> Option<Destination> {
        let align = if self.darwin { 4 } else { 8 };
        let header = align + 8;
        let mut result = None;
        while !data.is_empty() {
            let length = if self.darwin {
                u32::from_ne_bytes(data.get(..4)?.try_into().ok()?) as usize
            } else {
                usize::try_from(u64::from_ne_bytes(data.get(..8)?.try_into().ok()?)).ok()?
            };
            let level = i32::from_ne_bytes(data.get(align..align + 4)?.try_into().ok()?);
            let kind = i32::from_ne_bytes(data.get(align + 4..header)?.try_into().ok()?);
            let contents = data.get(header..length)?;
            if level == 0 && kind == self.kind {
                if result.is_some() {
                    return None;
                }
                // Do not use ipi_spec_dst on Unix. That field can be a
                // local unicast address, even for a multicast destination.
                let (address, index) = match (self.windows, contents.len()) {
                    (true, 8) => (&contents[..4], &contents[4..8]),
                    (false, 12) => (&contents[8..12], &contents[..4]),
                    _ => return None,
                };
                let index = u32::from_ne_bytes(index.try_into().ok()?);
                if index == 0 {
                    return None;
                }
                result = Some(Destination {
                    address: Ipv4Addr::from(<[u8; 4]>::try_from(address).ok()?),
                    index,
                });
            }
            if data.len() == length {
                break;
            }
            let next = length.checked_add(align - 1)? & !(align - 1);
            data = data.get(next..)?;
        }
        result
    }

    pub(super) fn decode(
        self,
        count: usize,
        flags: u32,
        sender: &[u8],
        control: &[u8],
    ) -> io::Result<(usize, SocketAddr, Option<Destination>)> {
        if flags & self.truncated != 0 {
            // recvmsg and WSARecvMsg can return a truncated payload. Make
            // that datagram follow the same discard path as WSAEMSGSIZE.
            return Err(io::Error::from_raw_os_error(10040));
        }
        if flags & self.incomplete != 0 || sender.len() != 16 || !self.ipv4([sender[0], sender[1]])
        {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let dest = self.parse(control).ok_or(io::ErrorKind::InvalidData)?;
        let address = Ipv4Addr::new(sender[4], sender[5], sender[6], sender[7]);
        let peer = SocketAddrV4::new(address, u16::from_be_bytes([sender[2], sender[3]]));
        Ok((count, SocketAddr::V4(peer), Some(dest)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // Independent examples of the three little-endian system layouts.
    // ipi_spec_dst is deliberately different from the group.
    const EXAMPLES: [(Layout, &[u8]); 3] = [
        (
            LINUX,
            &[
                28, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 8, 0, 0, 0, 19, 0, 0, 0, 192, 0, 2, 1, 239,
                255, 1, 0,
            ],
        ),
        (
            MAC,
            &[
                24, 0, 0, 0, 0, 0, 0, 0, 26, 0, 0, 0, 19, 0, 0, 0, 192, 0, 2, 1, 239, 255, 1, 0,
            ],
        ),
        (
            WIN,
            &[
                24, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 19, 0, 0, 0, 239, 255, 1, 0, 19, 0, 0, 0,
            ],
        ),
    ];

    fn source(abi: Layout) -> [u8; 16] {
        let mut addr = [2, 0, 0x15, 0xc0, 192, 0, 2, 6, 0, 0, 0, 0, 0, 0, 0, 0];
        if abi.darwin {
            addr[..2].copy_from_slice(&[16, 2]);
        }
        addr
    }

    #[test]
    fn output_selection_requires_unambiguous_interface_and_correct_os_readback() {
        let local = Ipv4Addr::new(192, 0, 2, 1);
        let address = u32::from_ne_bytes(local.octets());
        let mut index = None;
        assert!(check_identity(&mut index, 0).is_err());
        check_identity(&mut index, 19).unwrap();
        check_identity(&mut index, 19).unwrap();
        assert!(check_identity(&mut index, 23).is_err());
        assert_eq!(index, Some(19));
        for abi in [LINUX, MAC, WIN] {
            assert!(!abi.output_matches(local, 0, address));
            assert!(!abi.output_matches(local, 19, 0));
            assert!(!abi.output_matches(local, 19, 23));
            assert_eq!(abi.output_matches(local, 19, address), !abi.windows);
            assert_eq!(abi.output_matches(local, 19, 19), abi.windows);
        }
    }

    #[test]
    fn abi_layouts_distinguish_group_interface_source_address_and_port() {
        for (abi, data) in EXAMPLES {
            let sender = source(abi);
            let expected = (
                638,
                "192.0.2.6:5568".parse().unwrap(),
                Some(Destination {
                    address: Ipv4Addr::new(239, 255, 1, 0),
                    index: 19,
                }),
            );
            let flags = if abi.windows { 0x800 } else { 0 };
            assert_eq!(abi.decode(638, flags, &sender, data).unwrap(), expected);
            let mut padded = data.to_vec();
            if abi.kind == 8 {
                padded.extend_from_slice(&[0; 4]);
            }
            let mut unknown = padded.clone();
            unknown[if abi.darwin { 8 } else { 12 }] = 50;
            assert!(abi.parse(&unknown).is_none());
            for control in [
                &padded[..],
                &[&unknown[..], data].concat(),
                &[&padded[..], &unknown[..]].concat(),
            ] {
                assert_eq!(abi.decode(638, flags, &sender, control).unwrap(), expected);
            }
            assert!(abi.parse(&[&padded[..], data].concat()).is_none());
        }
    }

    #[test]
    fn invalid_or_truncated_control_cannot_fall_back_to_packet_universe() {
        for (abi, data) in EXAMPLES {
            let sender = source(abi);
            for n in 0..data.len() {
                assert!(abi.decode(1, 0, &sender, &data[..n]).is_err());
            }
            for n in 0..sender.len() {
                assert!(abi.decode(1, 0, &sender[..n], data).is_err());
            }
            let mut wrong = sender;
            wrong[..2].copy_from_slice(&[23, 23]);
            assert!(abi.decode(1, 0, &wrong, data).is_err());
            assert_eq!(
                abi.decode(1, abi.incomplete, &sender, data)
                    .unwrap_err()
                    .kind(),
                io::ErrorKind::InvalidData
            );
            assert_eq!(
                abi.decode(1, abi.truncated, &sender, data)
                    .unwrap_err()
                    .raw_os_error(),
                Some(10040)
            );
            for n in 0..=255 {
                let mut control = data.to_vec();
                control[0] = n;
                assert_eq!(abi.parse(&control).is_some(), usize::from(n) == data.len());
            }
            for offset in [
                0,
                if abi.darwin { 4 } else { 8 },
                if abi.windows {
                    20
                } else if abi.darwin {
                    12
                } else {
                    16
                },
            ] {
                let mut control = data.to_vec();
                control[offset..offset + 4].fill(if offset < 12 { 0xff } else { 0 });
                assert!(abi.parse(&control).is_none());
            }
            for len in 0..=128 {
                assert!(abi.parse(&vec![255; len]).is_none());
                assert!(abi.parse(&vec![0; len]).is_none());
            }
        }
    }
}
