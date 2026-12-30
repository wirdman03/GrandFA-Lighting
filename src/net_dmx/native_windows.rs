//! Winsock uses a provider-specific WSARecvMsg entry point and returns
//! an IN_PKTINFO layout different from the Unix in_pktinfo structure.
use super::*;
use std::{ffi::c_void, os::windows::io::AsRawSocket, ptr};

pub(super) const MULTICAST_IF: i32 = 9;
const EXTENSION: u32 = 0xc8000006;
const MAX_ROWS: usize = 1024;

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Row {
    address: u32,
    index: u32,
    mask: u32,
    broadcast: u32,
    reassembly: u32,
    reserved: u16,
    flags: u16,
}

#[repr(C)]
struct Table {
    count: u32,
    rows: [Row; MAX_ROWS],
}

#[repr(C)]
struct Guid(u32, u16, u16, [u8; 8]);

#[repr(C)]
struct Vector {
    len: u32,
    data: *mut u8,
}

#[repr(C)]
struct Message {
    name: *mut u8,
    name_length: i32,
    vectors: *mut Vector,
    count: u32,
    control: Vector,
    flags: u32,
}

type ReadMsg =
    unsafe extern "system" fn(usize, *mut Message, *mut u32, *mut c_void, *mut c_void) -> i32;

const _: () = {
    assert!(size_of::<Guid>() == 16);
    assert!(size_of::<Row>() == 24 && std::mem::offset_of!(Table, rows) == 4);
    assert!(size_of::<Option<ReadMsg>>() == 8);
    assert!(size_of::<Vector>() == 16);
    assert!(std::mem::offset_of!(Message, control) == 32);
    assert!(size_of::<Message>() == 56 && std::mem::offset_of!(Message, flags) == 48);
};

#[link(name = "iphlpapi")]
unsafe extern "system" {
    fn GetIpAddrTable(out: *mut Table, size: *mut u32, sorted: i32) -> u32;
}

#[link(name = "ws2_32")]
unsafe extern "system" {
    fn setsockopt(fd: usize, level: i32, name: i32, value: *const u32, length: i32) -> i32;
    fn getsockopt(fd: usize, level: i32, name: i32, value: *mut u32, length: *mut i32) -> i32;
    fn WSAGetLastError() -> i32;
    fn WSAIoctl(
        fd: usize,
        request: u32,
        input: *const Guid,
        input_size: u32,
        output: *mut Option<ReadMsg>,
        output_size: u32,
        actual: *mut u32,
        overlapped: *mut c_void,
        callback: *mut c_void,
    ) -> i32;
}

fn error() -> io::Error {
    // SAFETY: no preconditions, read immediately after the failed call.
    io::Error::from_raw_os_error(unsafe { WSAGetLastError() })
}

pub(super) fn interface(local: Ipv4Addr) -> io::Result<u32> {
    let mut table = Table {
        count: 0,
        rows: [Row::default(); MAX_ROWS],
    };
    let mut size = size_of::<Table>() as u32;
    // SAFETY: aligned, initialized MIB_IPADDRTABLE storage with a bounded
    // row array. The API receives its actual byte capacity. Fail closed
    // on ERROR_INSUFFICIENT_BUFFER or an inconsistent returned row count.
    let code = unsafe { GetIpAddrTable(&mut table, &mut size, 0) };
    if code != 0 {
        return Err(io::Error::from_raw_os_error(code as i32));
    }
    let mut found = None;
    for row in table
        .rows
        .get(..table.count as usize)
        .ok_or_else(interface_error)?
    {
        if row.address.to_ne_bytes() == local.octets() {
            check_identity(&mut found, row.index)?;
        }
    }
    found.ok_or_else(interface_error)
}

pub(super) fn set(udp: &UdpSocket, name: i32, value: u32) -> io::Result<()> {
    // SAFETY: the borrowed SOCKET and DWORD remain live across the call.
    if unsafe { setsockopt(udp.as_raw_socket() as usize, 0, name, &value, 4) } != 0 {
        return Err(error());
    }
    Ok(())
}

pub(super) fn get(udp: &UdpSocket, name: i32) -> io::Result<u32> {
    let mut value = 0;
    let mut len = 4;
    // SAFETY: the output capacity is the size of a writable DWORD.
    if unsafe { getsockopt(udp.as_raw_socket() as usize, 0, name, &mut value, &mut len) } != 0 {
        return Err(error());
    }
    ensure(len == 4, "taille d’option IP incorrecte")?;
    Ok(value)
}

pub(super) fn pin(udp: &UdpSocket, _: u32) -> io::Result<()> {
    // Membership and IN_PKTINFO both select the requested adapter. Also
    // disable inbound broadcast on the wildcard socket where supported.
    const RECEIVE_BROADCAST: i32 = 22;
    set(udp, RECEIVE_BROADCAST, 0)?;
    ensure(
        get(udp, RECEIVE_BROADCAST)? == 0,
        "filtrage de diffusion indisponible",
    )
}

pub(super) struct Receiver(ReadMsg);

impl Receiver {
    pub(super) fn new(udp: &UdpSocket) -> io::Result<Self> {
        let id = Guid(
            0xf689d7c8,
            0x6f1f,
            0x436b,
            [0x8a, 0x53, 0xe5, 0x4f, 0xe3, 0x51, 0xc3, 0x22],
        );
        let mut read = None;
        let mut size = 0;
        // SAFETY: WSAID_WSARECVMSG requests exactly one LPFN_WSARECVMSG
        // pointer for this provider. Both buffers have verified ABI sizes.
        // Null overlap and callback select synchronous completion.
        let code = unsafe {
            WSAIoctl(
                udp.as_raw_socket() as usize,
                EXTENSION,
                &id,
                16,
                &mut read,
                8,
                &mut size,
                ptr::null_mut(),
                ptr::null_mut(),
            )
        };
        if code != 0 {
            return Err(error());
        }
        ensure(size == 8, "extension WSARecvMsg non vérifiée")?;
        Ok(Self(read.ok_or(io::ErrorKind::Unsupported)?))
    }

    pub(super) fn receive(
        &self,
        udp: &UdpSocket,
        bytes: &mut [u8],
        abi: Layout,
    ) -> io::Result<Received> {
        let mut name = Buffer([0; 16]);
        let mut control = Buffer([0; 128]);
        let mut vector = Vector {
            len: u32::try_from(bytes.len()).map_err(|_| io::ErrorKind::InvalidInput)?,
            data: bytes.as_mut_ptr(),
        };
        let mut message = Message {
            name: name.0.as_mut_ptr(),
            name_length: 16,
            vectors: &mut vector,
            count: 1,
            control: Vector {
                len: 128,
                data: control.0.as_mut_ptr(),
            },
            flags: 0,
        };
        let mut received = 0;
        // SAFETY: same live SOCKET as at lookup. Synchronous WSARecvMsg on
        // the nonblocking socket with disjoint aligned writable buffers.
        // No pointers are retained; all returned lengths are checked.
        let code = unsafe {
            (self.0)(
                udp.as_raw_socket() as usize,
                &mut message,
                &mut received,
                ptr::null_mut(),
                ptr::null_mut(),
            )
        };
        if code != 0 {
            return Err(error());
        }
        abi.decode(
            received as usize,
            message.flags,
            name.0
                .get(..message.name_length as usize)
                .ok_or(io::ErrorKind::InvalidData)?,
            control
                .0
                .get(..message.control.len as usize)
                .ok_or(io::ErrorKind::InvalidData)?,
        )
    }
}
