//! WinMM. The callback only queues a copied short message or an opaque
//! address. Only the worker may prepare, read, recycle or retire a MIDIHDR.
use super::{
    callback, invalid, io, mpsc, short_len, valid_short, worker, Endpoint, Feeder, Instant,
    MAX_ENDPOINTS, MAX_PACKET,
};
use std::{fmt::Write, ptr};

const MOM_DONE: u32 = 0x3c9;
const MIM_CLOSE: u32 = 0x3c2;
const MIM_DATA: u32 = 0x3c3;
const MIM_LONGDATA: u32 = 0x3c4;
const MIM_ERROR: u32 = 0x3c5;
const MIM_LONGERROR: u32 = 0x3c6;
const MIM_MOREDATA: u32 = 0x3cc;
const CALLBACK_FUNCTION: u32 = 0x30000;
const BUFFERS: usize = 8;

// The Windows SDK multimedia ABI is packed to one byte, including on x64.
// Only access packed fields by value, never by reference.
#[repr(C, packed)]
#[derive(Clone, Copy)]
struct Header {
    data: *mut u8,
    size: u32,
    recorded: u32,
    user: usize,
    flags: u32,
    next: *mut Header,
    reserved: usize,
    offset: u32,
    extra: [usize; 8],
}
const HEADER: u32 = size_of::<Header>() as u32;
const _: () = assert!(HEADER as usize == 16 + 12 * size_of::<usize>());

#[cfg(not(test))]
#[link(name = "winmm")]
unsafe extern "system" {
    fn midiInGetNumDevs() -> u32;
    fn midiOutGetNumDevs() -> u32;
    fn midiInGetDevCapsW(index: usize, caps: *mut u8, len: u32) -> u32;
    fn midiOutGetDevCapsW(index: usize, caps: *mut u8, len: u32) -> u32;
    fn midiInOpen(handle: *mut usize, index: u32, proc: usize, token: usize, flags: u32) -> u32;
    fn midiInStart(handle: usize) -> u32;
    fn midiInReset(handle: usize) -> u32;
    fn midiInClose(handle: usize) -> u32;
    fn midiInPrepareHeader(handle: usize, header: *mut Header, size: u32) -> u32;
    fn midiInAddBuffer(handle: usize, header: *mut Header, size: u32) -> u32;
    fn midiInUnprepareHeader(handle: usize, header: *mut Header, size: u32) -> u32;
    fn midiOutOpen(handle: *mut usize, index: u32, proc: usize, token: usize, flags: u32) -> u32;
    fn midiOutShortMsg(handle: usize, message: u32) -> u32;
    fn midiOutPrepareHeader(handle: usize, header: *mut Header, size: u32) -> u32;
    fn midiOutLongMsg(handle: usize, header: *mut Header, size: u32) -> u32;
    fn midiOutUnprepareHeader(handle: usize, header: *mut Header, size: u32) -> u32;
    fn midiOutClose(handle: usize) -> u32;
}
#[cfg(test)]
use fake::*;

fn check(code: u32) -> io::Result<()> {
    if code == 0 {
        Ok(())
    } else {
        Err(io::Error::other(format!("WinMM {code}")))
    }
}

unsafe extern "system" fn receive(_: usize, kind: u32, token: usize, param: usize, _: usize) {
    callback::dispatch(token, |slot| match kind {
        MIM_DATA | MIM_MOREDATA => {
            let raw = (param as u32).to_le_bytes();
            if let Some(n) = short_len(raw[0]).filter(|n| valid_short(&raw[..*n])) {
                slot.data(Instant::now(), &raw[..n]);
            } else {
                slot.reject();
            }
        }
        MIM_LONGDATA => slot.returned(Instant::now(), param),
        MIM_CLOSE | MIM_ERROR | MIM_LONGERROR => slot.reject(),
        _ => (),
    });
}

fn prefix(input: bool) -> &'static str {
    if input {
        "win-in-"
    } else {
        "win-out-"
    }
}

#[repr(align(8))]
struct Caps([u8; 84]);

fn identify(index: usize, query: usize, input: bool) -> io::Result<Endpoint> {
    let mut caps = Caps([0; 84]);
    // SAFETY: exact MIDIINCAPSW (76) or MIDIOUTCAPSW (84), DWORD_PTR
    // accepts a checked device index or a handle returned by this API.
    check(unsafe {
        if input {
            midiInGetDevCapsW(query, caps.0.as_mut_ptr(), 76)
        } else {
            midiOutGetDevCapsW(query, caps.0.as_mut_ptr(), 84)
        }
    })?;
    let units: Vec<u16> = caps.0[8..72]
        .chunks_exact(2)
        .map(|word| u16::from_le_bytes([word[0], word[1]]))
        .take_while(|word| *word != 0)
        .collect();
    let mut id = format!("{}{index}-", prefix(input));
    // Include manufacturer, product, driver version, and the original UTF-16
    // name up to the first NUL, independently of display sanitization.
    for byte in &caps.0[..8 + 2 * units.len()] {
        let _ = write!(id, "{byte:02x}");
    }
    Ok(Endpoint {
        id,
        name: String::from_utf16_lossy(&units),
        input,
        output: !input,
    })
}

pub(super) fn list() -> io::Result<Vec<Endpoint>> {
    let mut ports = Vec::new();
    for input in [true, false] {
        // SAFETY: requesting the number of endpoints has no output pointers.
        let count = unsafe {
            if input {
                midiInGetNumDevs()
            } else {
                midiOutGetNumDevs()
            }
        } as usize;
        if count > MAX_ENDPOINTS - ports.len() {
            return Err(io::Error::other("trop de ports WinMM"));
        }
        for index in 0..count {
            ports.push(identify(index, index, input)?);
        }
    }
    Ok(ports)
}

fn selected(id: &str, input: bool) -> io::Result<usize> {
    let index = id
        .strip_prefix(prefix(input))
        .and_then(|s| s.split_once('-'))
        .and_then(|(v, _)| v.parse::<usize>().ok())
        .filter(|i| *i < MAX_ENDPOINTS)
        .ok_or_else(invalid)?;
    if identify(index, index, input)?.id != id {
        return Err(invalid());
    }
    Ok(index)
}

fn verify(index: usize, handle: usize, id: &str, input: bool) -> io::Result<()> {
    if handle == 0
        || identify(index, handle, input)?.id != id
        || identify(index, index, input)?.id != id
    {
        return Err(io::Error::other("port WinMM absent ou remplacé"));
    }
    Ok(())
}

#[repr(C, align(8))]
struct Storage {
    header: Header,
    bytes: [u8; MAX_PACKET],
}

struct Buffer {
    storage: *mut Storage,
    prepared: bool,
}

impl Buffer {
    fn new() -> Self {
        // SAFETY: zero is a valid representation for every integer, raw
        // pointer and byte of this C buffer. The block never moves.
        let storage = Box::into_raw(Box::new(unsafe { std::mem::zeroed::<Storage>() }));
        Self {
            storage,
            prepared: false,
        }
    }

    fn header(&self) -> *mut Header {
        // Storage is repr(C) and header is its first field.
        self.storage.cast()
    }

    fn queue(&mut self, handle: usize) -> io::Result<()> {
        if self.prepared {
            return Err(invalid());
        }
        let header = self.header();
        // SAFETY: storage is owned exclusively by us until successful
        // preparation. Both pointers are stable until unprepare succeeds.
        unsafe {
            header.write(std::mem::zeroed());
            (*header).data = ptr::addr_of_mut!((*self.storage).bytes).cast();
            (*header).size = MAX_PACKET as u32;
            check(midiInPrepareHeader(handle, header, HEADER))?;
            self.prepared = true;
            check(midiInAddBuffer(handle, header, HEADER))
        }
    }

    fn release(&mut self, handle: usize) -> io::Result<()> {
        if self.prepared {
            // SAFETY: called only after the driver's return notification,
            // or after reset during shutdown, for our own prepared header.
            check(unsafe { midiInUnprepareHeader(handle, self.header(), HEADER) })?;
            self.prepared = false;
        }
        Ok(())
    }

    fn returned(
        &mut self,
        handle: usize,
        mut packet: super::Packet,
        feeder: &Feeder,
    ) -> io::Result<()> {
        if !self.prepared {
            return Err(invalid());
        }
        self.release(handle)?;
        // SAFETY: WinMM successfully relinquished the storage. Never
        // dereference an address or size taken from an untrusted message.
        let storage = unsafe { &*self.storage };
        let header = storage.header;
        let count = header.recorded as usize;
        if !ptr::eq(header.data, storage.bytes.as_ptr())
            || header.size as usize != MAX_PACKET
            || !(1..=MAX_PACKET).contains(&count)
        {
            return Err(invalid());
        }
        // Keep the capture fence from the original callback, including
        // when a long buffer waited for the driver worker to run.
        packet.data[..count].copy_from_slice(&storage.bytes[..count]);
        packet.len = count;
        feeder.forward(packet)?;
        self.queue(handle)
    }
}

impl Drop for Buffer {
    fn drop(&mut self) {
        if !self.prepared {
            // SAFETY: exactly one Box::into_raw and no driver references.
            unsafe { drop(Box::from_raw(self.storage)) };
        }
        // A broken driver may retain an input buffer after reset or fail
        // to return the one pending SysEx. Keep its allocation until exit
        // if unprepare is unsafe or unsuccessful. close() reports the error.
    }
}

pub(super) struct Capture {
    handle: usize,
    index: usize,
    id: String,
    lease: callback::Lease,
    buffers: [Buffer; BUFFERS],
    feeder: Feeder,
}

impl Capture {
    pub(super) fn open(id: &str, feeder: Feeder) -> io::Result<Self> {
        let index = selected(id, true)?;
        let lease = callback::Lease::reserve(feeder.state.clone())?;
        let mut port = Self {
            handle: 0,
            index,
            id: id.into(),
            lease,
            buffers: std::array::from_fn(|_| Buffer::new()),
            feeder,
        };
        let mut handle = 0;
        // SAFETY: DWORD_PTR-sized context, static system-ABI callback, no
        // references into the port. The driver writes the handle on success.
        check(unsafe {
            midiInOpen(
                &mut handle,
                index as u32,
                receive as usize,
                port.lease.token,
                CALLBACK_FUNCTION,
            )
        })?;
        port.handle = handle;
        verify(index, handle, id, true)?;
        for buffer in &mut port.buffers {
            buffer.queue(handle)?;
        }
        // SAFETY: verified input handle, all buffers ready.
        check(unsafe { midiInStart(handle) })?;
        Ok(port)
    }

    fn shutdown(&mut self) -> io::Result<()> {
        let handle = std::mem::take(&mut self.handle);
        if handle == 0 {
            return Ok(());
        }
        // SAFETY: reset first, unprepare every buffer, then close. Never
        // skip later cleanup if one driver call fails.
        let mut result = check(unsafe { midiInReset(handle) });
        for buffer in &mut self.buffers {
            result = result.and(buffer.release(handle));
        }
        result.and(check(unsafe { midiInClose(handle) }))
    }
}

impl worker::Driver for Capture {
    fn step(&mut self) -> io::Result<bool> {
        match self.lease.rx.try_recv() {
            Ok(notice) if notice.header == 0 => self.feeder.forward(notice.packet)?,
            Ok(notice) => {
                let buffer = self
                    .buffers
                    .iter_mut()
                    .find(|b| b.header() as usize == notice.header)
                    .ok_or_else(invalid)?;
                buffer.returned(self.handle, notice.packet, &self.feeder)?;
            }
            Err(mpsc::TryRecvError::Empty) => return Ok(false),
            Err(_) => return Err(io::Error::other("entrée WinMM interrompue")),
        }
        Ok(true)
    }
    fn health(&mut self) -> io::Result<()> {
        verify(self.index, self.handle, &self.id, true)
    }
    fn close(mut self) -> io::Result<()> {
        self.shutdown()
    }
}

impl Drop for Capture {
    fn drop(&mut self) {
        let _ = self.shutdown();
    }
}

// WinMM can complete a long message either inside midiOutLongMsg or later.
// The callback deliberately makes no multimedia calls and never dereferences
// the returned address. A retired token cannot refer to a replacement port.
unsafe extern "system" fn sent(_: usize, kind: u32, token: usize, address: usize, _: usize) {
    if kind == MOM_DONE {
        callback::dispatch(token, |slot| slot.returned(Instant::now(), address));
    }
}

pub(super) struct OutputPort {
    handle: usize,
    index: usize,
    id: String,
    notifications: callback::Lease,
    pending: Option<Buffer>,
    waiting: bool,
}

impl OutputPort {
    pub(super) fn open(id: &str) -> io::Result<Self> {
        let index = selected(id, false)?;
        let mut handle = 0;
        let notifications = callback::Lease::reserve(super::Arc::default())?;
        // SAFETY: the system callback has the declared WinMM ABI. Its token
        // remains reserved until shutdown, including any partial open.
        check(unsafe {
            midiOutOpen(
                &mut handle,
                index as u32,
                sent as usize,
                notifications.token,
                CALLBACK_FUNCTION,
            )
        })?;
        let port = Self {
            handle,
            index,
            id: id.into(),
            notifications,
            pending: None,
            waiting: false,
        };
        verify(index, handle, id, false)?;
        Ok(port)
    }

    fn retire(&mut self, cutoff: Instant) -> io::Result<()> {
        let Some(buffer) = &mut self.pending else {
            return Ok(());
        };
        if self.waiting {
            let left = cutoff.saturating_duration_since(Instant::now());
            let notice = self
                .notifications
                .rx
                .recv_timeout(left)
                .map_err(|err| match err {
                    mpsc::RecvTimeoutError::Timeout => io::Error::from(io::ErrorKind::TimedOut),
                    mpsc::RecvTimeoutError::Disconnected => {
                        io::Error::from(io::ErrorKind::BrokenPipe)
                    }
                })?;
            if notice.header != buffer.header() as usize {
                return Err(io::ErrorKind::InvalidData.into());
            }
            self.waiting = false;
        }
        // SAFETY: either no submission was accepted or MOM_DONE returned our
        // own sole outstanding header. Never free it on an unprepare error.
        check(unsafe { midiOutUnprepareHeader(self.handle, buffer.header(), HEADER) })?;
        buffer.prepared = false;
        self.pending = None;
        Ok(())
    }

    fn shutdown(&mut self) -> io::Result<()> {
        if self.handle == 0 {
            return Ok(());
        }
        // Leave time for an in-flight buffer after a timed-out editor call.
        // A broken driver can keep its one allocation, never a dangling pointer.
        let cleanup = self.retire(Instant::now() + std::time::Duration::from_millis(200));
        let handle = std::mem::take(&mut self.handle);
        // SAFETY: our own open handle. midiOutClose reports STILLPLAYING
        // if needed. midiOutReset would itself send controller messages.
        cleanup.and(check(unsafe { midiOutClose(handle) }))
    }
}
impl worker::Sender for OutputPort {
    fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
        if self.pending.is_some() || !valid_short(bytes) {
            return Err(invalid());
        }
        let mut packed = [0; 4];
        packed[..bytes.len()].copy_from_slice(bytes);
        // SAFETY: validated complete short message, status in the low byte.
        check(unsafe { midiOutShortMsg(self.handle, u32::from_le_bytes(packed)) })
    }
    fn write_locate(&mut self, bytes: &[u8; 10], cutoff: Instant) -> io::Result<()> {
        if self.pending.is_some() || self.notifications.rx.try_recv().is_ok() {
            return Err(io::ErrorKind::InvalidData.into());
        }
        if Instant::now() >= cutoff {
            return Err(io::ErrorKind::TimedOut.into());
        }
        let mut buffer = Buffer::new();
        let header = buffer.header();
        // SAFETY: zeroed aligned storage is exclusively owned here. The raw
        // header and data addresses stay fixed until successful unprepare.
        unsafe {
            let data = ptr::addr_of_mut!((*buffer.storage).bytes).cast::<u8>();
            data.copy_from_nonoverlapping(bytes.as_ptr(), bytes.len());
            (*header).data = data;
            (*header).size = bytes.len() as u32;
            (*header).recorded = bytes.len() as u32;
            check(midiOutPrepareHeader(self.handle, header, HEADER))?;
        }
        buffer.prepared = true;
        self.pending = Some(buffer);
        // Preparation can itself block. Recheck before handing anything to
        // the driver, and release the prepared buffer on every error path.
        let submit = if Instant::now() >= cutoff {
            Err(io::ErrorKind::TimedOut.into())
        } else {
            // SAFETY: WinMM has prepared this exact ten-byte SysEx. We will
            // not access its contents while it belongs to the output driver.
            check(unsafe { midiOutLongMsg(self.handle, header, HEADER) })
        };
        self.waiting = submit.is_ok();
        let retired = self.retire(cutoff);
        submit.and(retired)
    }
    fn health(&mut self) -> io::Result<()> {
        verify(self.index, self.handle, &self.id, false)
    }
    fn close(mut self) -> io::Result<()> {
        self.shutdown()
    }
}
impl Drop for OutputPort {
    fn drop(&mut self) {
        let _ = self.shutdown();
    }
}

#[cfg(test)]
#[allow(non_snake_case)]
mod fake {
    use super::*;
    use std::cell::RefCell;

    #[derive(Default)]
    pub(super) struct Trace {
        pub(super) queued: Vec<usize>,
        pub(super) prepared: usize,
        pub(super) reset: usize,
        pub(super) closed: usize,
        pub(super) sent: Vec<u32>,
        pub(super) token: usize,
        pub(super) pending: Option<usize>,
        pub(super) full: Vec<Vec<u8>>,
        pub(super) prepare_error: bool,
        pub(super) submission_error: bool,
        pub(super) release_error: bool,
        pub(super) defer: bool,
        pub(super) wrong_done: bool,
        pub(super) fail_after: Option<usize>,
        pub(super) swapped: bool,
    }
    thread_local! { pub(super) static TRACE: RefCell<Trace> = RefCell::default(); }

    fn caps(query: usize, out: *mut u8, len: u32) -> u32 {
        if !matches!(query, 0 | 331) {
            return 2;
        }
        let swapped = TRACE.with_borrow(|t| t.swapped && query == 331);
        // SAFETY: identical buffer requirements to the replaced SDK calls.
        let bytes = unsafe { std::slice::from_raw_parts_mut(out, len as usize) };
        bytes[0] = if swapped { 99 } else { 1 };
        for (word, pair) in "Mixeur 🟡"
            .encode_utf16()
            .zip(bytes[8..72].chunks_exact_mut(2))
        {
            pair.copy_from_slice(&word.to_le_bytes());
        }
        0
    }
    pub(super) unsafe fn midiInGetNumDevs() -> u32 {
        1
    }
    pub(super) unsafe fn midiOutGetNumDevs() -> u32 {
        1
    }
    pub(super) unsafe fn midiInGetDevCapsW(index: usize, data: *mut u8, len: u32) -> u32 {
        assert_eq!(len, 76);
        caps(index, data, len)
    }
    pub(super) unsafe fn midiOutGetDevCapsW(index: usize, data: *mut u8, len: u32) -> u32 {
        assert_eq!(len, 84);
        caps(index, data, len)
    }
    pub(super) unsafe fn midiInOpen(
        handle: *mut usize,
        index: u32,
        proc: usize,
        token: usize,
        flags: u32,
    ) -> u32 {
        assert_eq!(index, 0);
        assert_eq!(proc, receive as usize);
        assert_ne!(token, 0);
        assert_eq!(flags, CALLBACK_FUNCTION);
        unsafe {
            *handle = 331;
        }
        0
    }
    pub(super) unsafe fn midiInStart(_: usize) -> u32 {
        0
    }
    pub(super) unsafe fn midiInReset(_: usize) -> u32 {
        TRACE.with_borrow_mut(|t| {
            t.reset += 1;
            t.queued.clear();
        });
        0
    }
    pub(super) unsafe fn midiInClose(_: usize) -> u32 {
        TRACE.with_borrow_mut(|t| {
            t.closed += 1;
            assert_eq!(t.prepared, 0);
        });
        0
    }
    pub(super) unsafe fn midiInPrepareHeader(_: usize, _: *mut Header, size: u32) -> u32 {
        assert_eq!(size, HEADER);
        TRACE.with_borrow_mut(|t| t.prepared += 1);
        0
    }
    pub(super) unsafe fn midiInAddBuffer(_: usize, header: *mut Header, _: u32) -> u32 {
        TRACE.with_borrow_mut(|t| {
            if t.fail_after == Some(t.queued.len()) {
                return 7;
            }
            t.queued.push(header as usize);
            0
        })
    }
    pub(super) unsafe fn midiInUnprepareHeader(_: usize, header: *mut Header, _: u32) -> u32 {
        TRACE.with_borrow_mut(|t| {
            if t.queued.contains(&(header as usize)) {
                return 65;
            }
            t.prepared -= 1;
            0
        })
    }
    pub(super) unsafe fn midiOutOpen(
        handle: *mut usize,
        _: u32,
        proc: usize,
        token: usize,
        flags: u32,
    ) -> u32 {
        assert_eq!(proc, sent as usize);
        assert_ne!(token, 0);
        assert_eq!(flags, CALLBACK_FUNCTION);
        TRACE.with_borrow_mut(|t| t.token = token);
        unsafe {
            *handle = 331;
        }
        0
    }
    pub(super) unsafe fn midiOutShortMsg(_: usize, message: u32) -> u32 {
        TRACE.with_borrow_mut(|t| t.sent.push(message));
        0
    }
    pub(super) unsafe fn midiOutPrepareHeader(
        handle: usize,
        header: *mut Header,
        size: u32,
    ) -> u32 {
        assert_eq!((handle, size), (331, HEADER));
        // SAFETY: this fake driver receives the caller's live header.
        let copy = unsafe { header.read() };
        let (n, used, flags) = (copy.size, copy.recorded, copy.flags);
        assert_eq!((n, used, flags), (10, 10, 0));
        assert!(!copy.data.is_null());
        TRACE.with_borrow_mut(|t| {
            assert!(t.pending.is_none());
            if t.prepare_error {
                return 7;
            }
            t.prepared += 1;
            0
        })
    }
    pub(super) unsafe fn midiOutLongMsg(handle: usize, header: *mut Header, size: u32) -> u32 {
        assert_eq!((handle, size), (331, HEADER));
        TRACE.with_borrow_mut(|t| {
            assert_eq!(t.prepared, 1);
            if t.submission_error {
                return 4;
            }
            let address = header as usize;
            // SAFETY: the fake driver just checked the ten-byte buffer.
            let data = unsafe { std::slice::from_raw_parts((*header).data, 10) };
            t.full.push(data.to_vec());
            t.pending = Some(address);
            if t.wrong_done {
                unsafe { sent(handle, MOM_DONE, t.token, 1, 0) };
            }
            if !t.defer {
                t.pending = None;
                unsafe { sent(handle, MOM_DONE, t.token, address, 0) };
            }
            0
        })
    }
    pub(super) unsafe fn midiOutUnprepareHeader(
        handle: usize,
        header: *mut Header,
        size: u32,
    ) -> u32 {
        assert_eq!((handle, size), (331, HEADER));
        TRACE.with_borrow_mut(|t| {
            assert_ne!(t.pending, Some(header as usize));
            if t.release_error {
                return 65;
            }
            assert_eq!(t.prepared, 1);
            t.prepared -= 1;
            0
        })
    }
    pub(super) unsafe fn midiOutClose(_: usize) -> u32 {
        TRACE.with_borrow_mut(|t| {
            assert!(t.pending.is_none());
            assert_eq!(t.prepared, 0);
            t.closed += 1
        });
        0
    }
}

#[cfg(test)]
mod tests {
    use super::worker::{Driver, Sender};
    use super::*;
    use crate::midi_native::Input;

    fn reset() {
        TRACE.with_borrow_mut(|t| *t = Trace::default());
    }

    const LOCATION: [u8; 10] = [0xf0, 0x7f, 0x7f, 1, 1, 0x20, 0, 0, 10, 0xf7];

    fn deadline() -> Instant {
        Instant::now() + std::time::Duration::from_secs(2)
    }

    #[test]
    fn winmm_quarters_and_full_locations_use_separate_driver_calls() {
        reset();
        let id = &list().unwrap()[1].id;
        let mut port = OutputPort::open(id).unwrap();
        assert!(port.write(&LOCATION).is_err());
        assert!(port.write_locate(&LOCATION, Instant::now()).is_err());
        port.write_quarter(&[0xf1, 0x72]).unwrap();
        for _ in 0..2 {
            port.write_locate(&LOCATION, deadline()).unwrap();
            assert!(port.pending.is_none());
        }
        let old = port.notifications.token;
        port.close().unwrap();
        let mut port = OutputPort::open(id).unwrap();
        // A callback from the previous opening cannot acknowledge a new one.
        unsafe { sent(331, MOM_DONE, old, 1, 0) };
        port.write_locate(&LOCATION, deadline()).unwrap();
        port.close().unwrap();
        TRACE.with_borrow(|t| {
            assert_eq!(t.sent, [0x72f1]);
            assert_eq!(t.full, [LOCATION; 3]);
            assert_eq!((t.prepared, t.closed, t.reset), (0, 2, 0));
        });
    }

    #[test]
    fn winmm_pending_long_data_is_held_until_its_own_done() {
        reset();
        let mut port = OutputPort::open(&list().unwrap()[1].id).unwrap();
        TRACE.with_borrow_mut(|t| {
            t.wrong_done = true;
            t.defer = true;
        });
        assert_eq!(
            port.write_locate(&LOCATION, deadline()).unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );
        assert!(port.waiting && port.pending.as_ref().unwrap().prepared);
        assert_eq!(
            port.retire(Instant::now()).unwrap_err().kind(),
            io::ErrorKind::TimedOut
        );
        assert!(port.write_quarter(&[0xf1, 0]).is_err());
        assert!(port.write_locate(&LOCATION, deadline()).is_err());
        TRACE.with_borrow_mut(|t| {
            assert_eq!(t.prepared, 1);
            let address = t.pending.take().unwrap();
            assert_eq!(address, port.pending.as_ref().unwrap().header() as usize);
            // SAFETY: return exactly the sole outstanding header to its owner.
            unsafe {
                sent(331, MOM_DONE, t.token, address, 0);
            }
        });
        port.close().unwrap();
        TRACE.with_borrow(|t| {
            assert!(t.sent.is_empty());
            assert_eq!(t.full, [LOCATION]);
            assert_eq!((t.prepared, t.closed, t.reset), (0, 1, 0));
        });
    }

    #[test]
    fn winmm_full_failures_never_free_owned_memory_or_resubmit() {
        for op in 0..3 {
            reset();
            let mut port = OutputPort::open(&list().unwrap()[1].id).unwrap();
            TRACE.with_borrow_mut(|t| {
                t.prepare_error = op == 0;
                t.submission_error = op == 1;
                t.release_error = op == 2;
            });
            assert!(port.write_locate(&LOCATION, deadline()).is_err());
            TRACE.with_borrow_mut(|t| {
                assert_eq!(t.prepared, usize::from(op == 2));
                assert_eq!(t.full.len(), usize::from(op == 2));
                t.release_error = false;
            });
            port.close().unwrap();
            TRACE.with_borrow(|t| assert_eq!((t.prepared, t.closed, t.reset), (0, 1, 0)));
        }
    }

    #[test]
    fn winmm_checks_ids_wide_names_and_never_writes_on_open() {
        reset();
        let ports = list().unwrap();
        let input = &ports[0];
        let output = &ports[1];
        assert_eq!(input.name, "Mixeur 🟡");
        assert_ne!(input.id, output.id);
        assert!(OutputPort::open(&input.id).is_err());
        assert!(OutputPort::open("win-out-4294967295-0").is_err());
        TRACE.with_borrow_mut(|t| t.swapped = true);
        assert!(OutputPort::open(&output.id).is_err());
        TRACE.with_borrow_mut(|t| t.swapped = false);
        let mut port = OutputPort::open(&output.id).unwrap();
        port.health().unwrap();
        TRACE.with_borrow(|t| assert!(t.sent.is_empty()));
        for message in [&[0x80, 60, 0][..], &[0xb1, 0, 127], &[0xc4, 1], &[0xfa]] {
            port.write(message).unwrap();
        }
        port.close().unwrap();
        TRACE.with_borrow(|t| {
            assert_eq!(t.sent, [0x3c80, 0x7f00b1, 0x01c4, 0xfa]);
            assert_eq!(t.closed, 2);
        });
    }

    #[test]
    fn winmm_preserves_message_order_and_recycles_only_returned_headers() {
        reset();
        let (mut input, feeder) = Input::memory();
        let mut capture = Capture::open(&list().unwrap()[0].id, feeder).unwrap();
        let token = capture.lease.token;
        let ptr = capture.buffers[0].header();
        TRACE.with_borrow_mut(|t| assert_eq!(t.queued.remove(0), ptr as usize));
        let sysex = [0xf0, 0x7f, 1, 1, 1, 0, 0, 0, 0, 0xf7];
        // SAFETY: this test driver just took the first queued header.
        unsafe {
            receive(331, MIM_DATA, token, 0x7f4090, 0);
            (*ptr).recorded = sysex.len() as u32;
            (*ptr)
                .data
                .copy_from_nonoverlapping(sysex.as_ptr(), sysex.len());
            receive(331, MIM_LONGDATA, token, ptr as usize, 0);
            receive(331, MIM_DATA, token, 0xf8, 0);
        }
        let barrier = crate::midi_native::remote_fence();
        for expected in [&[0x90, 64, 127][..], &sysex, &[0xf8]] {
            assert!(capture.step().unwrap());
            let packet = input.try_recv().unwrap().unwrap();
            assert!(packet.remote_stamp() < barrier);
            assert_eq!(packet.as_bytes(), expected);
        }
        assert!(!capture.step().unwrap());
        TRACE.with_borrow(|t| assert_eq!(t.queued.len(), BUFFERS));
        capture.close().unwrap();
        TRACE.with_borrow(|t| assert_eq!((t.reset, t.prepared, t.closed), (1, 0, 1)));
        // A stale token no longer reaches a recipient.
        unsafe {
            receive(331, MIM_LONGDATA, token, 1, 0);
        }
    }

    #[test]
    fn winmm_invalid_addresses_queued_buffers_and_oversize_returns_are_rejected() {
        for problem in 0..3 {
            reset();
            let (_input, feeder) = Input::memory();
            let mut capture = Capture::open(&list().unwrap()[0].id, feeder).unwrap();
            let ptr = capture.buffers[0].header();
            if problem == 2 {
                TRACE.with_borrow_mut(|t| {
                    t.queued.remove(0);
                });
                unsafe {
                    (*ptr).recorded = u32::MAX;
                }
            }
            let address = if problem == 0 { 1 } else { ptr as usize };
            unsafe {
                receive(331, MIM_LONGDATA, capture.lease.token, address, 0);
            }
            assert!(capture.step().is_err());
            capture.close().unwrap();
            TRACE.with_borrow(|t| assert_eq!((t.reset, t.prepared, t.closed), (1, 0, 1)));
        }
    }

    #[test]
    fn winmm_partial_opens_release_every_prepared_buffer() {
        for i in 0..BUFFERS {
            reset();
            TRACE.with_borrow_mut(|t| t.fail_after = Some(i));
            let (_input, producer) = Input::memory();
            assert!(Capture::open(&list().unwrap()[0].id, producer).is_err());
            TRACE.with_borrow(|t| assert_eq!((t.reset, t.prepared, t.closed), (1, 0, 1)));
        }
    }

    #[test]
    fn winmm_errors_cannot_be_followed_by_stale_short_messages() {
        for (kind, value) in [
            (MIM_ERROR, 0),
            (MIM_LONGERROR, 1),
            (MIM_DATA, 0x808090),
            (MIM_DATA, 0x20),
            (MIM_CLOSE, 0),
            (MIM_LONGDATA, 0),
        ] {
            reset();
            let (mut port, producer) = Input::memory();
            let mut capture = Capture::open(&list().unwrap()[0].id, producer).unwrap();
            unsafe {
                receive(331, kind, capture.lease.token, value, 0);
                receive(331, MIM_DATA, capture.lease.token, 0x7f4090, 0);
            }
            assert!(port.try_recv().is_err());
            assert!(!capture.step().unwrap());
            assert_eq!(port.stats().errors, 1);
            capture.close().unwrap();
        }
    }
}
