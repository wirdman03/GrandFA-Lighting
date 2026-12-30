//! CoreMIDI's byte-oriented API. No registration on module load. Apple
//! recommends retaining the last client until process exit. Ports, including
//! failed partial opens, are disconnected and disposed independently.
use super::{
    callback, invalid, io, mpsc, worker, Endpoint, Feeder, Instant, MAX_ENDPOINTS, MAX_PACKET,
};
use std::{
    ffi::{c_char, c_void, CStr},
    ptr,
    sync::Mutex,
};

type Cf = *const c_void;
type Notify = unsafe extern "C" fn(*const c_void, *mut c_void);
type Read = unsafe extern "C" fn(*const u8, *mut c_void, *mut c_void);
const UTF8: u32 = 0x0800_0100;
const MAX_LIST: usize = 65_536;

#[link(name = "CoreFoundation", kind = "framework")]
unsafe extern "C" {
    fn CFStringCreateWithCString(allocator: Cf, string: *const c_char, encoding: u32) -> Cf;
    fn CFStringGetCString(string: Cf, buffer: *mut c_char, size: isize, encoding: u32) -> u8;
    fn CFRelease(object: Cf);
}

#[link(name = "CoreMIDI", kind = "framework")]
unsafe extern "C" {
    static kMIDIPropertyUniqueID: Cf;
    static kMIDIPropertyDisplayName: Cf;
    static kMIDIPropertyOffline: Cf;
    fn MIDIClientCreate(
        name: Cf,
        notify: Option<Notify>,
        context: *mut c_void,
        client: *mut u32,
    ) -> i32;
    fn MIDIGetNumberOfSources() -> usize;
    fn MIDIGetNumberOfDestinations() -> usize;
    fn MIDIGetSource(index: usize) -> u32;
    fn MIDIGetDestination(index: usize) -> u32;
    fn MIDIObjectFindByUniqueID(id: i32, object: *mut u32, kind: *mut i32) -> i32;
    fn MIDIObjectGetIntegerProperty(object: u32, key: Cf, value: *mut i32) -> i32;
    fn MIDIObjectGetStringProperty(object: u32, key: Cf, value: *mut Cf) -> i32;
    fn MIDIInputPortCreate(
        client: u32,
        name: Cf,
        read: Read,
        context: *mut c_void,
        port: *mut u32,
    ) -> i32;
    fn MIDIOutputPortCreate(client: u32, name: Cf, port: *mut u32) -> i32;
    fn MIDIPortConnectSource(port: u32, source: u32, context: *mut c_void) -> i32;
    fn MIDIPortDisconnectSource(port: u32, source: u32) -> i32;
    fn MIDIPortDispose(port: u32) -> i32;
    fn MIDISend(port: u32, destination: u32, list: *const u8) -> i32;
}

fn check(code: i32) -> io::Result<()> {
    if code != 0 {
        return Err(io::Error::other(format!("CoreMIDI {code}")));
    }
    Ok(())
}

struct OwnedString(Cf);
impl OwnedString {
    fn lanterne() -> io::Result<Self> {
        // SAFETY: static NUL-terminated UTF-8 and the default allocator.
        let cf = unsafe { CFStringCreateWithCString(ptr::null(), c"Lanterne".as_ptr(), UTF8) };
        if cf.is_null() {
            Err(io::Error::other("nom CoreMIDI indisponible"))
        } else {
            Ok(Self(cf))
        }
    }
}

impl Drop for OwnedString {
    fn drop(&mut self) {
        // SAFETY: exactly one owned non-null reference. MIDIObjectGetStringProperty
        // is explicitly a retained result in MIDIServices.h.
        unsafe { CFRelease(self.0) }
    }
}

fn client() -> io::Result<u32> {
    static CLIENT: Mutex<Option<u32>> = Mutex::new(None);
    let mut slot = CLIENT
        .lock()
        .map_err(|_| io::Error::other("client CoreMIDI interrompu"))?;
    if let Some(id) = *slot {
        return Ok(id);
    }
    let name = OwnedString::lanterne()?;
    let mut id = 0;
    // SAFETY: name lives through the call, no notification callback, valid out pointer.
    check(unsafe { MIDIClientCreate(name.0, None, ptr::null_mut(), &mut id) })?;
    if id == 0 {
        return Err(invalid());
    }
    *slot = Some(id);
    Ok(id)
}

fn display(endpoint: u32) -> Option<String> {
    let mut label = ptr::null();
    // SAFETY: the OS property is a CFString key. Only use a successful non-null result.
    if unsafe { MIDIObjectGetStringProperty(endpoint, kMIDIPropertyDisplayName, &mut label) } != 0
        || label.is_null()
    {
        return None;
    }
    let name = OwnedString(label);
    let mut bytes = [0u8; 1024];
    // SAFETY: output size equals the actual byte buffer, including its terminator.
    if unsafe {
        CFStringGetCString(
            name.0,
            bytes.as_mut_ptr().cast(),
            bytes.len() as isize,
            UTF8,
        )
    } == 0
    {
        return None;
    }
    Some(
        CStr::from_bytes_until_nul(&bytes)
            .ok()?
            .to_string_lossy()
            .into_owned(),
    )
}

fn unique(endpoint: u32) -> io::Result<i32> {
    let mut value = 0;
    // SAFETY: CoreMIDI owns both property constants. Only i32 output values.
    check(unsafe { MIDIObjectGetIntegerProperty(endpoint, kMIDIPropertyUniqueID, &mut value) })?;
    let mut offline = 0;
    let status =
        unsafe { MIDIObjectGetIntegerProperty(endpoint, kMIDIPropertyOffline, &mut offline) };
    if value == 0 || (status == 0 && offline != 0) {
        return Err(io::Error::other("port CoreMIDI hors ligne"));
    }
    Ok(value)
}

fn prefix(input: bool) -> &'static str {
    if input {
        "core-in-"
    } else {
        "core-out-"
    }
}

pub(super) fn list() -> io::Result<Vec<Endpoint>> {
    let _ = client()?;
    let mut ports = Vec::new();
    for input in [true, false] {
        // SAFETY: explicit discovery, count and objects obtained by direction.
        let count = unsafe {
            if input {
                MIDIGetNumberOfSources()
            } else {
                MIDIGetNumberOfDestinations()
            }
        };
        if count > MAX_ENDPOINTS {
            return Err(io::Error::other("trop de ports CoreMIDI"));
        }
        for index in 0..count {
            let endpoint = unsafe {
                if input {
                    MIDIGetSource(index)
                } else {
                    MIDIGetDestination(index)
                }
            };
            if endpoint == 0 {
                continue;
            }
            let Ok(id) = unique(endpoint) else { continue };
            ports.push(Endpoint {
                id: format!("{}{id}", prefix(input)),
                name: display(endpoint).unwrap_or_default(),
                input,
                output: !input,
            });
        }
    }
    Ok(ports)
}

fn parse_id(id: &str, input: bool) -> io::Result<i32> {
    let prefix = prefix(input);
    id.strip_prefix(prefix)
        .and_then(|v| v.parse::<i32>().ok())
        .filter(|v| *v != 0 && format!("{prefix}{v}") == id)
        .ok_or_else(invalid)
}

struct Port {
    id: i32,
    endpoint: u32,
    port: u32,
    connected: bool,
}

impl Port {
    fn open(id: &str, lease: Option<&callback::Lease>) -> io::Result<Self> {
        let id = parse_id(id, lease.is_some())?;
        let client = client()?;
        let mut endpoint = 0;
        let mut kind = -1;
        // SAFETY: exact signed MIDIUniqueID and two stack out parameters.
        check(unsafe { MIDIObjectFindByUniqueID(id, &mut endpoint, &mut kind) })?;
        if endpoint == 0 || kind != if lease.is_some() { 2 } else { 3 } || unique(endpoint)? != id {
            return Err(invalid());
        }
        let label = OwnedString::lanterne()?;
        let mut port = 0;
        // SAFETY: the callback is static. Its context is a checked integer
        // token, never a pointer to a Rust object. The output port has none.
        let code = unsafe {
            if let Some(lease) = lease {
                MIDIInputPortCreate(
                    client,
                    label.0,
                    receive,
                    lease.token as *mut c_void,
                    &mut port,
                )
            } else {
                MIDIOutputPortCreate(client, label.0, &mut port)
            }
        };
        check(code)?;
        if port == 0 {
            return Err(invalid());
        }
        let mut opened = Self {
            id,
            endpoint,
            port,
            connected: false,
        };
        if lease.is_some() {
            // SAFETY: handles were just obtained and verified, no source context.
            check(unsafe { MIDIPortConnectSource(port, endpoint, ptr::null_mut()) })?;
            opened.connected = true;
        }
        opened.health()?;
        Ok(opened)
    }

    fn health(&self) -> io::Result<()> {
        if unique(self.endpoint)? != self.id {
            return Err(io::Error::other("port CoreMIDI remplacé"));
        }
        Ok(())
    }

    fn release(&mut self) -> io::Result<()> {
        let port = std::mem::take(&mut self.port);
        if port == 0 {
            return Ok(());
        }
        // SAFETY: no other code disposes this port. Always try to release it
        // even if the source has gone away during disconnection.
        let disconnect = if self.connected {
            check(unsafe { MIDIPortDisconnectSource(port, self.endpoint) })
        } else {
            Ok(())
        };
        disconnect.and(check(unsafe { MIDIPortDispose(port) }))
    }
}

impl Drop for Port {
    fn drop(&mut self) {
        let _ = self.release();
    }
}

pub(super) struct Capture {
    port: Port,
    lease: callback::Lease,
    feeder: Feeder,
}

impl Capture {
    pub(super) fn open(id: &str, feeder: Feeder) -> io::Result<Self> {
        let lease = callback::Lease::reserve(feeder.state.clone())?;
        let port = Port::open(id, Some(&lease))?;
        Ok(Self {
            port,
            lease,
            feeder,
        })
    }
}

impl worker::Driver for Capture {
    fn step(&mut self) -> io::Result<bool> {
        match self.lease.rx.try_recv() {
            Ok(item) => self.feeder.forward(item.packet).map(|()| true),
            Err(mpsc::TryRecvError::Empty) => Ok(false),
            Err(_) => Err(io::Error::other("entrée CoreMIDI interrompue")),
        }
    }
    fn health(&mut self) -> io::Result<()> {
        self.port.health()
    }
    fn close(mut self) -> io::Result<()> {
        self.port.release()
    }
}

pub(super) struct OutputPort(Port);
impl OutputPort {
    pub(super) fn open(id: &str) -> io::Result<Self> {
        Port::open(id, None).map(Self)
    }
}

// MIDIServices.h packs the list at four bytes. One packet starts at byte 4,
// its UInt16 length starts at 12 and its payload at 14. The zero timestamp
// requests immediate output. Allocate at least sizeof(MIDIPacketList).
#[repr(C, align(8))]
struct Single([u8; 288]);

impl Single {
    fn new(bytes: &[u8]) -> Self {
        let mut list = Self([0; 288]);
        list.0[..4].copy_from_slice(&1u32.to_ne_bytes());
        list.0[12..14].copy_from_slice(&(bytes.len() as u16).to_ne_bytes());
        list.0[14..14 + bytes.len()].copy_from_slice(bytes);
        list
    }
}

impl worker::Sender for OutputPort {
    fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
        let list = Single::new(bytes);
        // SAFETY: one complete message. Per MIDIServices.h an entire
        // SysEx occupies a packet by itself. The aligned packet list lives
        // until MIDISend returns, with zero timestamp for immediate output.
        check(unsafe { MIDISend(self.0.port, self.0.endpoint, list.0.as_ptr()) })
    }
    fn write_locate(&mut self, bytes: &[u8; 10], cutoff: Instant) -> io::Result<()> {
        if Instant::now() >= cutoff {
            return Err(io::ErrorKind::TimedOut.into());
        }
        self.write(bytes)
    }
    fn health(&mut self) -> io::Result<()> {
        self.0.health()
    }
    fn close(mut self) -> io::Result<()> {
        self.0.release()
    }
}

unsafe extern "C" fn receive(list: *const u8, token: *mut c_void, _: *mut c_void) {
    callback::dispatch(token as usize, |slot| {
        // SAFETY: only CoreMIDI invokes this callback, with a list valid for
        // its duration. It supplies no actual allocation size. Never make a
        // slice over the theoretical 64 KiB or over uninitialized padding.
        let valid = unsafe {
            walk(list, MAX_LIST, cfg!(target_arch = "aarch64"), |bytes| {
                slot.data(Instant::now(), bytes)
            })
        };
        if !valid {
            slot.reject();
        }
    });
}

/// SAFETY: list must point to a valid SDK packet list, or to an initialized
/// byte fixture of at least limit bytes. limit caps work, not OS trust.
unsafe fn walk(
    list: *const u8,
    limit: usize,
    arm: bool,
    mut visit: impl FnMut(&[u8]) -> bool,
) -> bool {
    if list.is_null() || !(4..=MAX_LIST).contains(&limit) {
        return false;
    }
    // SAFETY: four-byte list header guaranteed above and by the caller.
    let count = unsafe { list.cast::<u32>().read_unaligned() } as usize;
    if count > super::CAPACITY {
        return false;
    }
    let mut offset = 4;
    for _ in 0..count {
        if offset + 10 > limit {
            return false;
        }
        // SAFETY: only the initialized length field, including on unaligned Intel packets.
        let len = unsafe { list.add(offset + 8).cast::<u16>().read_unaligned() } as usize;
        offset += 10;
        if offset + len > limit {
            return false;
        }
        if len != 0 {
            // SAFETY: exactly length bytes owned by CoreMIDI during this callback.
            let bytes = unsafe { std::slice::from_raw_parts(list.add(offset), len) };
            for chunk in bytes.chunks(MAX_PACKET) {
                if !visit(chunk) {
                    return true;
                }
            }
        }
        offset += len;
        if arm {
            offset = (offset + 3) & !3;
        }
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;

    fn decode(bytes: &[u8], arm: bool) -> (bool, Vec<Vec<u8>>) {
        let mut packets = Vec::new();
        // SAFETY: this is an initialized Rust slice of the exact given size.
        let valid = unsafe {
            walk(bytes.as_ptr(), bytes.len(), arm, |packet| {
                packets.push(packet.to_vec());
                true
            })
        };
        (valid, packets)
    }

    #[test]
    fn variable_packets_use_the_right_alignment_and_check_every_bound() {
        for arm in [true, false] {
            let mut list = 3u32.to_ne_bytes().to_vec();
            let messages = [vec![0x90, 60, 1], vec![0xf8], vec![0x7f; 513]];
            for bytes in &messages {
                if arm {
                    list.resize(list.len().next_multiple_of(4), 0);
                }
                list.extend_from_slice(&[0; 8]);
                list.extend_from_slice(&(bytes.len() as u16).to_ne_bytes());
                list.extend_from_slice(bytes);
            }
            let (valid, packets) = decode(&list, arm);
            assert!(valid);
            assert_eq!(packets.concat(), messages.concat());
            assert_eq!(
                packets.iter().map(Vec::len).collect::<Vec<_>>(),
                [3, 1, 256, 256, 1]
            );
            for n in 0..list.len() {
                assert!(!decode(&list[..n], arm).0);
            }
            list[12..14].copy_from_slice(&u16::MAX.to_ne_bytes());
            assert!(!decode(&list, arm).0);
        }
        assert!(!decode(&u32::MAX.to_ne_bytes(), false).0);
    }

    #[test]
    fn single_packet_and_ids_round_trip_without_calling_coremidi() {
        for bytes in [
            vec![0xf8],
            vec![0xc0, 42],
            vec![0x90, 64, 127],
            vec![0xf1, 0x77],
            vec![0xf0, 0x7f, 0x7f, 1, 1, 0x20, 0, 0, 10, 0xf7],
        ] {
            let list = Single::new(&bytes);
            assert_eq!(decode(&list.0, true), (true, vec![bytes]));
        }
        for id in [i32::MIN, -1, 1, i32::MAX] {
            let input = format!("core-in-{id}");
            assert_eq!(parse_id(&input, true).unwrap(), id);
            assert!(parse_id(&input, false).is_err());
        }
        for id in [
            "core-in-0",
            "core-in-01",
            "core-in-",
            "core-in-1X",
            "core-in--0",
        ] {
            assert!(parse_id(id, true).is_err());
        }
    }
}
