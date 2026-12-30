//! CoreAudio inventory and AudioQueue capture, macOS. All configuration
//! and buffer access happen on the worker, never on the callback thread.
use super::{
    hex, invalid,
    notices::{Registration, COUNT, NOTICES},
    worker::{Chunk, Driver},
    Device, State, FRAMES, MAX_DEVICES, SAMPLE_RATE,
};
use std::{
    ffi::{c_char, c_void},
    io,
    mem::{offset_of, size_of, size_of_val},
    ptr,
    sync::Arc,
    time::Instant,
};

type Cf = *const c_void;
type Queue = *mut c_void;
type Listener = extern "C" fn(*mut c_void, Queue, u32);
type Callback =
    unsafe extern "C" fn(*mut c_void, Queue, *mut Header, *const Timestamp, u32, *const c_void);
const GLOBAL: u32 = u32::from_be_bytes(*b"glob");
const INPUT: u32 = u32::from_be_bytes(*b"inpt");
const DEVICE: u32 = u32::from_be_bytes(*b"aqcd");

#[repr(C)]
struct Range {
    start: isize,
    count: isize,
}
#[repr(C)]
struct Address {
    selector: u32,
    scope: u32,
    element: u32,
}
impl Address {
    fn new(code: &[u8; 4], scope: u32) -> Self {
        Self {
            selector: u32::from_be_bytes(*code),
            scope,
            element: 0,
        }
    }
}

#[derive(Default, Clone, Copy, PartialEq)]
#[repr(C)]
struct Description {
    rate: f64,
    format: u32,
    flags: u32,
    packet_bytes: u32,
    packet_frames: u32,
    frame_bytes: u32,
    channels: u32,
    bits: u32,
    reserved: u32,
}
impl Description {
    fn new(channels: u8) -> Self {
        let count = u32::from(channels);
        Self {
            rate: f64::from(SAMPLE_RATE),
            format: u32::from_be_bytes(*b"lpcm"),
            flags: 4 | 8, // signed integer, packed, interleaved, little endian
            packet_bytes: count * 2,
            packet_frames: 1,
            frame_bytes: count * 2,
            channels: count,
            bits: 16,
            reserved: 0,
        }
    }
}

// Prefixes only. Both structures are allocated by the system. The in-place
// offsets follow AudioQueue.h and CoreAudioBaseTypes.h on both 64-bit ABIs.
#[repr(C)]
struct Header {
    capacity: u32,
    data: *mut u8,
    used: u32,
}
#[repr(C)]
struct Timestamp {
    sample: f64,
    other: [u8; 48],
    flags: u32,
    reserved: u32,
}
const _: () = {
    assert!(size_of::<Description>() == 40);
    assert!(size_of::<Timestamp>() == 64);
    assert!(offset_of!(Timestamp, flags) == 56);
    assert!(offset_of!(Header, data) == 8);
    assert!(offset_of!(Header, used) == 16);
};

#[link(name = "CoreFoundation", kind = "framework")]
unsafe extern "C" {
    fn CFRelease(value: Cf);
    fn CFEqual(a: Cf, b: Cf) -> u8;
    fn CFGetTypeID(value: Cf) -> usize;
    fn CFStringGetTypeID() -> usize;
    fn CFStringGetLength(value: Cf) -> isize;
    fn CFStringGetCharacters(value: Cf, range: Range, output: *mut u16);
    fn CFStringCreateWithCString(allocator: Cf, text: *const c_char, encoding: u32) -> Cf;
    fn CFBundleGetMainBundle() -> Cf;
    fn CFBundleGetValueForInfoDictionaryKey(bundle: Cf, key: Cf) -> Cf;
}

#[link(name = "CoreAudio", kind = "framework")]
unsafe extern "C" {
    fn AudioObjectGetPropertyDataSize(
        object: u32,
        address: *const Address,
        bytes: u32,
        qualifier: Cf,
        size: *mut u32,
    ) -> i32;
    fn AudioObjectGetPropertyData(
        object: u32,
        address: *const Address,
        bytes: u32,
        qualifier: Cf,
        size: *mut u32,
        data: *mut c_void,
    ) -> i32;
}

#[link(name = "AudioToolbox", kind = "framework")]
unsafe extern "C" {
    fn AudioQueueNewInput(
        desc: *const Description,
        callback: Callback,
        user: *mut c_void,
        run_loop: Cf,
        mode: Cf,
        flags: u32,
        out: *mut Queue,
    ) -> i32;
    fn AudioQueueSetProperty(queue: Queue, key: u32, data: Cf, bytes: u32) -> i32;
    fn AudioQueueAddPropertyListener(
        queue: Queue,
        key: u32,
        callback: Listener,
        user: *mut c_void,
    ) -> i32;
    fn AudioQueueRemovePropertyListener(
        queue: Queue,
        key: u32,
        callback: Listener,
        user: *mut c_void,
    ) -> i32;
    fn AudioQueueGetProperty(queue: Queue, key: u32, data: *mut c_void, bytes: *mut u32) -> i32;
    fn AudioQueueAllocateBuffer(queue: Queue, size: u32, header: *mut *mut Header) -> i32;
    fn AudioQueueEnqueueBuffer(
        queue: Queue,
        header: *mut Header,
        packets: u32,
        descriptions: Cf,
    ) -> i32;
    fn AudioQueueStart(queue: Queue, time: *const Timestamp) -> i32;
    fn AudioQueueStop(queue: Queue, immediate: u8) -> i32;
    fn AudioQueueDispose(queue: Queue, immediate: u8) -> i32;
}

fn check(status: i32) -> io::Result<()> {
    if status != 0 {
        return Err(io::Error::other(format!("Core Audio {status}")));
    }
    Ok(())
}

struct Owned(Cf);
impl Owned {
    fn take(value: Cf) -> io::Result<Self> {
        if value.is_null() {
            return Err(invalid("identifiant Core Audio absent"));
        }
        Ok(Self(value))
    }
    fn text(&self) -> io::Result<String> {
        // SAFETY: owned properties used here are CFStrings. Use all UTF-16
        // units to preserve the exact identity, with no C-string truncation.
        let count = unsafe { CFStringGetLength(self.0) };
        if !(1..=1024).contains(&count) {
            return Err(invalid("libellé Core Audio incorrect"));
        }
        let mut buf = [0u16; 1024];
        unsafe { CFStringGetCharacters(self.0, Range { start: 0, count }, buf.as_mut_ptr()) };
        String::from_utf16(&buf[..count as usize]).map_err(|_| invalid("texte Core Audio invalide"))
    }
}
impl Drop for Owned {
    fn drop(&mut self) {
        // SAFETY: a single Create-rule reference. Both HAL name/UID and
        // AudioQueueGetProperty CF objects must be released by their caller.
        unsafe { CFRelease(self.0) }
    }
}

fn usage_description() -> io::Result<()> {
    // SAFETY: the main bundle and its dictionary values are borrowed. The
    // key is created from a static UTF-8 string and released separately.
    let available = unsafe {
        let bundle = CFBundleGetMainBundle();
        let key = Owned::take(CFStringCreateWithCString(
            ptr::null(),
            c"NSMicrophoneUsageDescription".as_ptr(),
            0x0800_0100,
        ))?;
        let value = if bundle.is_null() {
            ptr::null()
        } else {
            CFBundleGetValueForInfoDictionaryKey(bundle, key.0)
        };
        !value.is_null()
            && CFGetTypeID(value) == CFStringGetTypeID()
            && CFStringGetLength(value) > 0
    };
    if !available {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "NSMicrophoneUsageDescription absent du moteur",
        ));
    }
    Ok(())
}

fn property_size(object: u32, address: &Address) -> io::Result<usize> {
    let mut size = 0;
    // SAFETY: initialized address, no qualifiers, writable size.
    check(unsafe { AudioObjectGetPropertyDataSize(object, address, 0, ptr::null(), &mut size) })?;
    Ok(size as usize)
}

// SAFETY: callers match the HAL property to plain data with no invalid
// bit patterns and provide an object-sized or bounded slice destination.
unsafe fn property<T: ?Sized>(object: u32, address: &Address, out: &mut T) -> io::Result<()> {
    let len = size_of_val(out);
    let mut size = len as u32;
    check(unsafe {
        AudioObjectGetPropertyData(
            object,
            address,
            0,
            ptr::null(),
            &mut size,
            ptr::from_mut(out).cast(),
        )
    })?;
    if size as usize != len {
        return Err(invalid("inventaire Core Audio modifié"));
    }
    Ok(())
}

fn label(object: u32, selector: &[u8; 4]) -> io::Result<Owned> {
    let mut value: Cf = ptr::null();
    // SAFETY: selectors at both call sites return a retained CFString.
    unsafe { property(object, &Address::new(selector, GLOBAL), &mut value)? };
    Owned::take(value)
}

fn alive(object: u32) -> io::Result<()> {
    let mut value = 0u32;
    // SAFETY: device-is-alive returns UInt32.
    unsafe { property(object, &Address::new(b"livn", GLOBAL), &mut value)? };
    if value == 0 {
        return Err(invalid("entrée Core Audio hors ligne"));
    }
    Ok(())
}

fn devices() -> io::Result<Vec<(Device, u32, Owned)>> {
    let address = Address::new(b"dev#", GLOBAL);
    let len = property_size(1, &address)?;
    if len == 0 {
        return Ok(Vec::new());
    }
    if len % 4 != 0 || len / 4 > MAX_DEVICES * 4 {
        return Err(invalid("inventaire Core Audio excessif"));
    }
    let mut ids = vec![0u32; len / 4];
    // SAFETY: the AudioSystemObject list contains AudioObjectIDs (UInt32).
    unsafe { property(1, &address, &mut ids[..])? };
    let mut found = Vec::new();
    for object in ids {
        if object == 0
            || alive(object).is_err()
            || property_size(object, &Address::new(b"stm#", INPUT)).unwrap_or(0) < 4
        {
            continue;
        }
        let uid = label(object, b"uid ")?;
        let value = uid.text()?;
        if value.len() > 125 {
            continue;
        }
        let id = format!("core-{}", hex(value.as_bytes()));
        let name = label(object, b"lnam")
            .and_then(|s| s.text())
            .unwrap_or_default();
        found.push((Device { id, name }, object, uid));
        if found.len() > MAX_DEVICES {
            return Err(invalid("trop d’entrées Core Audio"));
        }
    }
    Ok(found)
}

pub(super) fn list() -> io::Result<Vec<Device>> {
    Ok(devices()?
        .into_iter()
        .map(|(device, _, _)| device)
        .collect())
}

extern "C" fn changed(user: *mut c_void, queue: Queue, _: u32) {
    // Do not follow a new default device, even between two health checks.
    NOTICES.publish(user as usize, queue as usize, 0, 0.);
}

unsafe extern "C" fn receive(
    user: *mut c_void,
    queue: Queue,
    header: *mut Header,
    start: *const Timestamp,
    _: u32,
    _: Cf,
) {
    // SAFETY: AudioQueueInputCallback supplies the first-sample timestamp
    // valid until return. Read only the documented fields (no padding).
    let sample = if start.is_null() || unsafe { (*start).flags } & 1 == 0 {
        f64::NAN
    } else {
        unsafe { (*start).sample }
    };
    NOTICES.publish(user as usize, queue as usize, header as usize, sample);
}

#[derive(Clone, Copy)]
struct Buffer {
    header: *mut Header,
    data: *mut u8,
}

impl Buffer {
    fn copy(&self, channels: usize, out: &mut [i16]) -> io::Result<usize> {
        // SAFETY: the caller has matched the callback to the exact FIFO
        // entry returned by the queue, which owns both pointers for its life.
        let (capacity, data, used) = unsafe {
            (
                (*self.header).capacity as usize,
                (*self.header).data,
                (*self.header).used as usize,
            )
        };
        if data != self.data
            || used == 0
            || used % (channels * 2) != 0
            || used > capacity
            || used > size_of_val(out)
            || used > FRAMES * channels * 2
        {
            return Err(invalid("taille de bloc Core Audio incorrecte"));
        }
        // SAFETY: used bytes were initialized by the driver. Copy as bytes
        // to avoid any assumption on alignment of the foreign PCM data.
        unsafe { ptr::copy_nonoverlapping(self.data, out.as_mut_ptr().cast(), used) };
        Ok(used / (channels * 2))
    }
}

fn advance(sample: f64, frames: usize, expected: &mut Option<f64>) -> io::Result<()> {
    if !sample.is_finite()
        || sample.abs() >= (1u64 << 52) as f64
        || expected.is_some_and(|n| (sample - n).abs() > 0.01)
    {
        return Err(invalid("position Core Audio discontinue"));
    }
    *expected = Some(sample + frames as f64);
    Ok(())
}

pub(super) struct Input {
    queue: Queue,
    object: u32,
    uid: Owned,
    desc: Description,
    registration: Option<Registration<'static>>,
    buffers: Vec<Buffer>,
    index: usize,
    expected: Option<f64>,
    started: bool,
    listener: Option<usize>,
}

pub(super) fn open(key: &str, channels: u8, state: Arc<State>) -> io::Result<Input> {
    usage_description()?;
    let mut matching = devices()?.into_iter().filter(|(d, _, _)| d.id == key);
    let (_, object, uid) = matching
        .next()
        .ok_or_else(|| invalid("entrée Core Audio disparue"))?;
    if matching.next().is_some() {
        return Err(invalid("identifiant Core Audio ambigu"));
    }
    let desc = Description::new(channels);
    state.check()?;
    let lease = NOTICES.register()?;
    let token = lease.token;
    let mut queue = ptr::null_mut();
    // SAFETY: user data is an opaque, non-reused token. Null run-loop
    // arguments select the system callback thread. No audio has started.
    check(unsafe {
        AudioQueueNewInput(
            &desc,
            receive,
            lease.token as *mut c_void,
            ptr::null(),
            ptr::null(),
            0,
            &mut queue,
        )
    })?;
    if queue.is_null() {
        return Err(invalid("file Core Audio absente"));
    }
    let mut input = Input {
        queue,
        object,
        uid,
        desc,
        registration: Some(lease),
        buffers: Vec::with_capacity(COUNT),
        index: 0,
        expected: None,
        started: false,
        listener: None,
    };
    state.check()?;
    // SAFETY: aqcd takes the address of one CFStringRef. Keep the UID
    // alive through disposal and verify the selected device before start.
    check(unsafe {
        AudioQueueSetProperty(
            queue,
            DEVICE,
            ptr::addr_of!(input.uid.0).cast(),
            size_of::<Cf>() as u32,
        )
    })?;
    input.verify()?;
    let bytes = FRAMES as u32 * desc.frame_bytes;
    for _ in 0..COUNT {
        state.check()?;
        let mut header = ptr::null_mut();
        // SAFETY: system-owned header and data, disposed with this queue.
        check(unsafe { AudioQueueAllocateBuffer(queue, bytes, &mut header) })?;
        if header.is_null() || unsafe { (*header).capacity } < bytes {
            return Err(invalid("mémoire Core Audio insuffisante"));
        }
        let data = unsafe { (*header).data };
        if data.is_null()
            || input
                .buffers
                .iter()
                .any(|b| b.data == data || b.header == header)
        {
            return Err(invalid("mémoire Core Audio ambiguë"));
        }
        input.buffers.push(Buffer { header, data });
        input.enqueue(header)?;
    }
    state.check()?;
    // SAFETY: all buffers are ready. A null time starts immediately.
    check(unsafe { AudioQueueStart(queue, ptr::null()) })?;
    input.started = true;
    // SAFETY: the listener receives the same integer token as the input
    // callback. Recheck the UID after registration before accepting any PCM.
    check(unsafe { AudioQueueAddPropertyListener(queue, DEVICE, changed, token as *mut c_void) })?;
    input.listener = Some(token);
    input.verify()?;
    Ok(input)
}

impl Input {
    // SAFETY: callers select the exact plain C result type for each key.
    unsafe fn get<T>(&self, key: u32, mut value: T) -> io::Result<T> {
        let mut bytes = size_of::<T>() as u32;
        check(unsafe {
            AudioQueueGetProperty(self.queue, key, ptr::addr_of_mut!(value).cast(), &mut bytes)
        })?;
        if bytes as usize != size_of::<T>() {
            return Err(invalid("propriété Core Audio incomplète"));
        }
        Ok(value)
    }
    fn verify(&self) -> io::Result<()> {
        alive(self.object)?;
        // SAFETY: aqcd returns a retained CFString, aqft returns an ASBD.
        let current = Owned::take(unsafe { self.get(DEVICE, ptr::null())? })?;
        let desc = unsafe { self.get(u32::from_be_bytes(*b"aqft"), Description::default())? };
        if unsafe { CFEqual(current.0, self.uid.0) } == 0 || desc != self.desc {
            return Err(invalid("source ou format Core Audio modifié"));
        }
        Ok(())
    }
    fn enqueue(&self, header: *mut Header) -> io::Result<()> {
        // SAFETY: fresh allocation or callback-confirmed returned buffer.
        // Linear PCM is constant size, no packet-description array.
        check(unsafe { AudioQueueEnqueueBuffer(self.queue, header, 0, ptr::null()) })
    }
    fn shutdown(&mut self) -> io::Result<()> {
        self.registration.take();
        if self.queue.is_null() {
            return Ok(());
        }
        let queue = std::mem::replace(&mut self.queue, ptr::null_mut());
        // SAFETY: remove only a successfully registered callback with the
        // same queue, property and token. Still stop/dispose on error.
        let removed = if let Some(token) = self.listener.take() {
            check(unsafe {
                AudioQueueRemovePropertyListener(queue, DEVICE, changed, token as *mut c_void)
            })
        } else {
            Ok(())
        };
        // SAFETY: callback token retired. Synchronous Dispose releases all
        // system-owned buffers, also on partially constructed queues.
        let stopped = if self.started {
            check(unsafe { AudioQueueStop(queue, 1) })
        } else {
            Ok(())
        };
        let disposed = check(unsafe { AudioQueueDispose(queue, 1) });
        if disposed.is_err() {
            super::worker::quarantine();
        }
        disposed.and(stopped).and(removed)
    }
}
impl Drop for Input {
    fn drop(&mut self) {
        let _ = self.shutdown();
    }
}
impl Driver for Input {
    fn read(&mut self, out: &mut [i16]) -> io::Result<Option<Chunk>> {
        let reg = self
            .registration
            .as_ref()
            .ok_or_else(|| invalid("file Core Audio fermée"))?;
        let buf = self.buffers[self.index];
        let Some(sample) = reg.next(self.queue as usize, buf.header as usize)? else {
            return Ok(None);
        };
        let at = Instant::now();
        let frames = buf.copy(self.desc.channels as usize, out)?;
        advance(sample, frames, &mut self.expected)?;
        self.enqueue(buf.header)?;
        reg.returned()?;
        self.index = (self.index + 1) % COUNT;
        Ok(Some(Chunk { at, frames }))
    }
    fn health(&mut self) -> io::Result<()> {
        self.verify()?;
        // SAFETY: kAudioQueueProperty_IsRunning has a UInt32 value.
        if unsafe { self.get(u32::from_be_bytes(*b"aqrn"), 0u32)? } == 0 {
            return Err(invalid("capture Core Audio arrêtée"));
        }
        Ok(())
    }
    fn close(mut self) -> io::Result<()> {
        self.shutdown()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn timestamps_and_device_changes_in_synthetic_callbacks() {
        let _guard = super::super::notices::TEST_CALLBACKS.lock().unwrap();
        let registration = NOTICES.register().unwrap();
        let token = registration.token as *mut c_void;
        let queue = ptr::NonNull::<u8>::dangling().as_ptr().cast();
        let mut header = Header {
            capacity: 0,
            data: ptr::null_mut(),
            used: 0,
        };
        let identity = ptr::addr_of_mut!(header) as usize;
        let mut timestamp = Timestamp {
            sample: 123.,
            other: [0; 48],
            flags: 1,
            reserved: 0,
        };
        // SAFETY: valid local timestamp and opaque header, no audio API.
        unsafe { receive(token, queue, &mut header, &timestamp, 0, ptr::null()) };
        assert_eq!(
            registration.next(queue as usize, identity).unwrap(),
            Some(123.)
        );
        registration.returned().unwrap();
        timestamp.flags = 0;
        unsafe { receive(token, queue, &mut header, &timestamp, 0, ptr::null()) };
        assert!(registration
            .next(queue as usize, identity)
            .unwrap()
            .unwrap()
            .is_nan());
        registration.returned().unwrap();
        changed(token, queue, DEVICE);
        assert!(registration.next(queue as usize, identity).is_err());
        drop(registration);
        let new = NOTICES.register().unwrap();
        changed(token, queue, DEVICE);
        assert!(new.next(queue as usize, identity).unwrap().is_none());
    }

    #[test]
    fn sample_clock_gaps_and_invalid_data() {
        let mut expected = None;
        advance(18., 480, &mut expected).unwrap();
        advance(498., 128, &mut expected).unwrap();
        for n in [625., 627., f64::NAN, f64::INFINITY] {
            assert!(advance(n, 1, &mut expected).is_err());
        }
        advance(626., 1, &mut expected).unwrap();
        assert_eq!(expected, Some(627.));
    }

    #[test]
    fn synthetic_queue_headers_and_stereo() {
        let mut data = [0u8, 128, 255, 127, 0, 0, 1, 0];
        let mut header = Header {
            capacity: 8,
            data: data.as_mut_ptr(),
            used: 8,
        };
        let buf = Buffer {
            header: &mut header,
            data: data.as_mut_ptr(),
        };
        let mut samples = [0i16; 4];
        assert_eq!(buf.copy(2, &mut samples).unwrap(), 2);
        assert_eq!(samples, [i16::MIN, i16::MAX, 0, 1]);
        for size in [0, 2, 7, 12] {
            header.used = size;
            assert!(buf.copy(2, &mut samples).is_err());
        }
        header.used = 8;
        header.data = ptr::null_mut();
        assert!(buf.copy(2, &mut samples).is_err());
        let fmt = Description::new(2);
        assert_eq!((fmt.rate, fmt.channels, fmt.frame_bytes), (48_000., 2, 4));
    }
}
