//! Darwin and Linux little-endian LP64 ABIs. No struct casts from
//! datagrams. Ancillary lengths and source addresses are checked in Rust.
use super::*;
use std::{ffi::c_char, os::fd::AsRawFd, ptr};

#[cfg(target_os = "linux")]
pub(super) const MULTICAST_IF: i32 = 32;
#[cfg(target_os = "macos")]
pub(super) const MULTICAST_IF: i32 = 9;

// Common prefix of struct ifaddrs. The platform allocates and frees
// the whole list; no pointer into it survives interface().
#[repr(C)]
struct Address {
    next: *mut Address,
    name: *const c_char,
    flags: u32,
    address: *const u8,
}

#[repr(C)]
struct Vector {
    base: *mut u8,
    len: usize,
}

#[repr(C)]
struct Message {
    name: *mut u8,
    name_length: u32,
    vectors: *mut Vector,
    #[cfg(target_os = "macos")]
    count: i32,
    #[cfg(target_os = "linux")]
    count: usize,
    control: *mut u8,
    #[cfg(target_os = "macos")]
    control_length: u32,
    #[cfg(target_os = "linux")]
    control_length: usize,
    flags: i32,
}

const _: () = {
    assert!(size_of::<Vector>() == 16);
    assert!(std::mem::offset_of!(Address, address) == 24);
    assert!(std::mem::offset_of!(Message, control) == 32);
    #[cfg(target_os = "macos")]
    assert!(size_of::<Message>() == 48 && std::mem::offset_of!(Message, flags) == 44);
    #[cfg(target_os = "linux")]
    assert!(size_of::<Message>() == 56 && std::mem::offset_of!(Message, flags) == 48);
};

unsafe extern "C" {
    fn getifaddrs(list: *mut *mut Address) -> i32;
    fn freeifaddrs(list: *mut Address);
    fn if_nametoindex(name: *const c_char) -> u32;
    fn setsockopt(fd: i32, level: i32, name: i32, value: *const u32, length: u32) -> i32;
    fn getsockopt(fd: i32, level: i32, name: i32, value: *mut u32, length: *mut u32) -> i32;
    fn recvmsg(fd: i32, message: *mut Message, flags: i32) -> isize;
}

struct List(*mut Address);
impl Drop for List {
    fn drop(&mut self) {
        // SAFETY: created only from a successful, non-null getifaddrs
        // result, never mutated or shared and released exactly once.
        unsafe { freeifaddrs(self.0) };
    }
}

pub(super) fn interface(local: Ipv4Addr) -> io::Result<u32> {
    let mut list = ptr::null_mut();
    // SAFETY: writable pointer to a list head; no address is retained.
    if unsafe { getifaddrs(&mut list) } != 0 {
        return Err(io::Error::last_os_error());
    }
    if list.is_null() {
        return Err(interface_error());
    }
    let guard = List(list);
    let mut current = guard.0;
    let mut found = None;
    for _ in 0..4096 {
        if current.is_null() {
            return found.ok_or_else(interface_error);
        }
        // SAFETY: the OS owns a chain of ifaddrs entries valid until
        // freeifaddrs. Non-null sockaddr pointers have the two leading
        // family bytes. For AF_INET the next fields are port and IPv4.
        let item = unsafe { &*current };
        let addr = item.address;
        if !addr.is_null() && ABI.ipv4(unsafe { addr.cast::<[u8; 2]>().read() }) {
            // SAFETY: AF_INET verified above, byte arrays align to one.
            let ip = unsafe { addr.add(4).cast::<[u8; 4]>().read() };
            if ip == local.octets() {
                if item.name.is_null() {
                    return Err(interface_error());
                }
                // SAFETY: the list owns this NUL-terminated interface name.
                let index = unsafe { if_nametoindex(item.name) };
                check_identity(&mut found, index)?;
            }
        }
        current = item.next;
    }
    Err(interface_error())
}

pub(super) fn set(udp: &UdpSocket, name: i32, value: u32) -> io::Result<()> {
    // SAFETY: valid descriptor and 4 readable bytes for this IP option.
    if unsafe { setsockopt(udp.as_raw_fd(), 0, name, &value, 4) } != 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

pub(super) fn get(udp: &UdpSocket, name: i32) -> io::Result<u32> {
    let mut value = 0;
    let mut len = 4;
    // SAFETY: four writable bytes and the matching socklen_t length.
    if unsafe { getsockopt(udp.as_raw_fd(), 0, name, &mut value, &mut len) } != 0 {
        return Err(io::Error::last_os_error());
    }
    ensure(len == 4, "taille d’option IP incorrecte")?;
    Ok(value)
}

#[cfg(target_os = "linux")]
pub(super) fn pin(udp: &UdpSocket, _: u32) -> io::Result<()> {
    // Do not admit groups that other sockets joined on this host.
    const MULTICAST_ALL: i32 = 49;
    set(udp, MULTICAST_ALL, 0)?;
    ensure(
        get(udp, MULTICAST_ALL)? == 0,
        "isolation des groupes indisponible",
    )
}

#[cfg(target_os = "macos")]
pub(super) fn pin(udp: &UdpSocket, index: u32) -> io::Result<()> {
    const BOUND_IF: i32 = 25;
    set(udp, BOUND_IF, index)?;
    ensure(get(udp, BOUND_IF)? == index, "interface UDP non vérifiée")
}

pub(super) struct Receiver;

impl Receiver {
    pub(super) fn new(_: &UdpSocket) -> io::Result<Self> {
        Ok(Self)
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
            base: bytes.as_mut_ptr(),
            len: bytes.len(),
        };
        let mut message = Message {
            name: name.0.as_mut_ptr(),
            name_length: 16,
            vectors: &mut vector,
            count: 1,
            control: control.0.as_mut_ptr(),
            control_length: 128,
            flags: 0,
        };
        // SAFETY: synchronous, nonblocking recvmsg. The aligned sender,
        // control and single payload vector remain live and disjoint until
        // return. No pointers are retained or taken from returned contents.
        let got = unsafe { recvmsg(udp.as_raw_fd(), &mut message, 0) };
        if got < 0 {
            return Err(io::Error::last_os_error());
        }
        #[cfg(target_os = "linux")]
        let length = message.control_length;
        #[cfg(target_os = "macos")]
        let length = message.control_length as usize;
        abi.decode(
            got as usize,
            message.flags as u32,
            name.0
                .get(..message.name_length as usize)
                .ok_or(io::ErrorKind::InvalidData)?,
            control.0.get(..length).ok_or(io::ErrorKind::InvalidData)?,
        )
    }
}
