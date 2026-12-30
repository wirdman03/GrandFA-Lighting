//! Created by the editor only on an explicit NET ARM. This module is
//! excluded entirely from unit tests, which inject a simulated transport.
#[cfg(target_os = "linux")]
use super::ancillary::LINUX as ABI;
#[cfg(target_os = "macos")]
use super::ancillary::MAC as ABI;
#[cfg(windows)]
use super::ancillary::WIN as ABI;
use super::{
    ancillary::{check_identity, interface_error, Layout},
    multicast::Destination,
    *,
};
#[cfg(unix)]
#[path = "native_unix.rs"]
mod system;
#[cfg(windows)]
#[path = "native_windows.rs"]
mod system;

#[repr(align(8))]
struct Buffer<const N: usize>([u8; N]);

type Received = (usize, SocketAddr, Option<Destination>);

struct Socket {
    udp: UdpSocket,
    local: Ipv4Addr,
    index: u32,
    input: Option<system::Receiver>,
}

fn ensure(condition: bool, reason: &'static str) -> io::Result<()> {
    if condition {
        Ok(())
    } else {
        Err(io::Error::other(reason))
    }
}

pub(super) fn open(cfg: Config) -> io::Result<Box<dyn Datagram>> {
    ensure(
        cfg.multicast && cfg.protocol == Protocol::Sacn,
        "mode SACNMC obligatoire",
    )?;
    let local = *cfg.local.ip();
    let index = system::interface(local)?;
    let bind = if cfg.input() {
        ensure(
            cfg.local.port() == multicast::PORT,
            "port de réception sACN incorrect",
        )?;
        SocketAddrV4::new(Ipv4Addr::UNSPECIFIED, multicast::PORT)
    } else {
        cfg.local
    };
    let udp = UdpSocket::bind(bind)?;
    udp.set_broadcast(false)?;
    udp.set_nonblocking(true)?;
    // On Windows IP_MULTICAST_LOOP applies to the receiver. Configure it
    // on both directions and also reject our own CID in the packet filter.
    udp.set_multicast_loop_v4(false)?;
    ensure(
        udp.local_addr()? == SocketAddr::V4(bind)
            && !udp.broadcast()?
            && !udp.multicast_loop_v4()?,
        "adresse ou bouclage UDP non vérifié",
    )?;
    system::pin(&udp, index)?;
    let input = if cfg.input() {
        system::set(&udp, ABI.kind, 1)?;
        ensure(
            system::get(&udp, ABI.kind)? != 0,
            "destination UDP non vérifiable",
        )?;
        Some(system::Receiver::new(&udp)?)
    } else {
        udp.set_multicast_ttl_v4(1)?;
        ensure(udp.multicast_ttl_v4()? == 1, "TTL multicast incorrect")?;
        system::set(
            &udp,
            system::MULTICAST_IF,
            u32::from_ne_bytes(local.octets()),
        )?;
        None
    };
    let socket = Socket {
        udp,
        local,
        index,
        input,
    };
    if !cfg.input() {
        socket.check_output()?;
    }
    Ok(Box::new(socket))
}

impl Socket {
    fn check_output(&self) -> io::Result<()> {
        ensure(
            self.input.is_none()
                && ABI.output_matches(
                    self.local,
                    self.index,
                    system::get(&self.udp, system::MULTICAST_IF)?,
                ),
            "interface multicast de sortie non vérifiée",
        )
    }
}

impl Datagram for Socket {
    fn multicast_interface(&self) -> Option<(Ipv4Addr, u32)> {
        Some((self.local, self.index))
    }

    fn join(&self, group: Ipv4Addr) -> io::Result<()> {
        ensure(self.input.is_some(), "adhésion réservée aux entrées")?;
        self.udp.join_multicast_v4(&group, &self.local)
    }

    fn leave(&self, group: Ipv4Addr) -> io::Result<()> {
        self.udp.leave_multicast_v4(&group, &self.local)
    }

    fn send(&self, bytes: &[u8], peer: SocketAddrV4) -> io::Result<usize> {
        ensure(bytes.len() == 638, "longueur de sortie sACN incorrecte")?;
        let universe = u16::from_be_bytes([bytes[113], bytes[114]]);
        ensure(
            (1..=32768).contains(&universe) && peer == multicast::destination(universe),
            "groupe de sortie sACN incorrect",
        )?;
        self.check_output()?;
        self.udp.send_to(bytes, peer)
    }

    fn announce(&self, page: &announce::Page) -> io::Result<usize> {
        // Same bound IP, source port, verified multicast interface and TTL
        // as the data. Neither a peer nor the packet chooses a destination.
        self.check_output()?;
        self.udp.send_to(page.bytes(), page.destination())
    }

    fn receive(&self, _: &mut [u8]) -> io::Result<(usize, SocketAddr)> {
        // Never fall back to recv_from on a wildcard socket.
        Err(io::ErrorKind::Unsupported.into())
    }

    fn packet(&self, bytes: &mut [u8]) -> io::Result<Received> {
        let input = self.input.as_ref().ok_or(io::ErrorKind::WouldBlock)?;
        input.receive(&self.udp, bytes, ABI)
    }
}
