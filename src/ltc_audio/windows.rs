//! WinMM. No WAVE_MAPPER and no default device. The callback only passes
//! integer identities through the bounded completion ring.
use super::{
    hex, invalid,
    notices::{Registration, COUNT, NOTICES},
    worker::{Chunk, Driver},
    Device, State, FRAMES, MAX_DEVICES, SAMPLE_RATE,
};
use std::{
    io,
    mem::{size_of, size_of_val},
    ptr,
    time::Instant,
};

#[repr(C)]
#[derive(Default)]
struct Caps {
    manufacturer: u16,
    product: u16,
    version: u32,
    name: [u16; 32],
    formats: u32,
    channels: u16,
    reserved: u16,
}
#[repr(C, packed)]
struct Format {
    format: u16,
    channels: u16,
    rate: u32,
    bytes_per_second: u32,
    align: u16,
    bits: u16,
    extra: u16,
}
impl Format {
    fn pcm(channels: u8) -> Self {
        let align = u16::from(channels) * 2;
        Self {
            format: 1,
            channels: channels.into(),
            rate: SAMPLE_RATE,
            bytes_per_second: SAMPLE_RATE * u32::from(align),
            align,
            bits: 16,
            extra: 0,
        }
    }
}

#[repr(C)]
struct Header {
    data: *mut i16,
    length: u32,
    recorded: u32,
    user: usize,
    flags: u32,
    loops: u32,
    next: *mut Header,
    reserved: usize,
}
const _: () = {
    assert!(size_of::<Caps>() == 80);
    assert!(size_of::<Format>() == 18);
    assert!(size_of::<Header>() == 4 * size_of::<usize>() + 16);
};

const WIM_DATA: u32 = 0x3c0;
const WIM_CLOSE: u32 = 0x3bf;

extern "system" fn receive(handle: usize, message: u32, token: usize, first: usize, _: usize) {
    match message {
        WIM_DATA => NOTICES.publish(token, handle, first, 0.),
        WIM_CLOSE => NOTICES.publish(token, handle, 0, 0.),
        _ => {}
    }
}

// Stable allocations with no active Rust reference while owned by WinMM.
// On unprepare failure we deliberately leave the allocation alive. The
// physical input is quarantined until restart rather than risk reuse.
struct Buffer {
    header: *mut Header,
    samples: *mut [i16; FRAMES * 2],
    prepared: bool,
    submitted: bool,
}
impl Buffer {
    fn new(channels: u8) -> Self {
        let samples = Box::into_raw(Box::new([0i16; FRAMES * 2]));
        let header = Box::into_raw(Box::new(Header {
            data: samples.cast(),
            length: FRAMES as u32 * u32::from(channels) * 2,
            recorded: 0,
            user: 0,
            flags: 0,
            loops: 0,
            next: ptr::null_mut(),
            reserved: 0,
        }));
        Self {
            header,
            samples,
            prepared: false,
            submitted: false,
        }
    }
    fn copy(&self, channels: usize, out: &mut [i16]) -> io::Result<usize> {
        // SAFETY: only called after WIM_DATA on this exact prepared header,
        // before requeue. The driver has returned exclusive access.
        let header = unsafe { &mut *self.header };
        let used = header.recorded as usize;
        if header.data != self.samples.cast()
            || header.length as usize != FRAMES * channels * 2
            || (header.flags & (1 | 16)) != 1
            || used == 0
            || used % (channels * 2) != 0
            || used > header.length as usize
            || used > size_of_val(out)
        {
            return Err(invalid("bloc WinMM incorrect"));
        }
        // SAFETY: the copy stays within the initialized sample allocation.
        unsafe { ptr::copy_nonoverlapping(self.samples.cast(), out.as_mut_ptr(), used / 2) };
        header.recorded = 0;
        Ok(used / (channels * 2))
    }
}
impl Drop for Buffer {
    fn drop(&mut self) {
        if !self.prepared {
            // SAFETY: never prepared, or preparation was undone successfully.
            unsafe {
                drop(Box::from_raw(self.header));
                drop(Box::from_raw(self.samples));
            }
        }
    }
}

struct Input<H: Host> {
    host: H,
    handle: usize,
    index: u32,
    key: String,
    reg: Option<Registration<'static>>,
    channels: usize,
    pool: Vec<Buffer>,
    cursor: usize,
}

trait Host {
    fn count(&self) -> io::Result<u32>;
    fn identify(&self, index: u32) -> io::Result<Device>;
    fn create(&self, index: u32, channels: u8, token: usize) -> io::Result<usize>;
    fn index(&self, handle: usize) -> io::Result<u32>;
    fn prepare(&self, handle: usize, header: *mut Header) -> io::Result<()>;
    fn submit(&self, handle: usize, header: *mut Header) -> io::Result<()>;
    fn start(&self, handle: usize) -> io::Result<()>;
    fn reset(&self, handle: usize) -> io::Result<()>;
    fn unprepare(&self, handle: usize, header: *mut Header) -> io::Result<()>;
    fn release(&self, handle: usize) -> io::Result<()>;
    fn quarantine(&self);
}

fn device(index: u32, caps: &Caps, endpoint: &[u16]) -> io::Result<Device> {
    let Some((&0, value)) = endpoint.split_last() else {
        return Err(invalid("identifiant WinMM incomplet"));
    };
    if value.is_empty() || value.contains(&0) || index as usize >= MAX_DEVICES {
        return Err(invalid("identifiant WinMM ambigu"));
    }
    let value = String::from_utf16(value).map_err(|_| invalid("identifiant WinMM incorrect"))?;
    if value.len() > 124 {
        return Err(invalid("identifiant WinMM trop long"));
    }
    let end = caps
        .name
        .iter()
        .position(|c| *c == 0)
        .unwrap_or(caps.name.len());
    Ok(Device {
        id: format!("win-{index}-{}", hex(value.as_bytes())),
        name: String::from_utf16_lossy(&caps.name[..end]),
    })
}

fn devices(host: &impl Host) -> io::Result<Vec<Device>> {
    let count = host.count()?;
    if count as usize > MAX_DEVICES {
        return Err(invalid("trop d’entrées WinMM"));
    }
    // Drivers without an endpoint identity cannot be selected reliably.
    Ok((0..count)
        .filter_map(|index| host.identify(index).ok())
        .collect())
}

fn create<H: Host>(host: H, key: &str, channels: u8, state: &State) -> io::Result<Input<H>> {
    let index = key
        .strip_prefix("win-")
        .and_then(|s| s.split_once('-'))
        .and_then(|(n, _)| n.parse::<u32>().ok())
        .filter(|n| (*n as usize) < MAX_DEVICES)
        .ok_or_else(|| invalid("index WinMM incorrect"))?;
    if host.identify(index)?.id != key {
        return Err(invalid("identifiant WinMM modifié"));
    }
    let reg = NOTICES.register()?;
    state.check()?;
    let handle = host.create(index, channels, reg.token)?;
    if handle == 0 {
        return Err(invalid("entrée WinMM absente"));
    }
    let mut input = Input {
        host,
        handle,
        index,
        key: key.to_owned(),
        reg: Some(reg),
        channels: channels.into(),
        pool: Vec::with_capacity(COUNT),
        cursor: 0,
    };
    state.check()?;
    input.health()?;
    for _ in 0..COUNT {
        state.check()?;
        let mut buffer = Buffer::new(channels);
        input.host.prepare(handle, buffer.header)?;
        buffer.prepared = true;
        input.pool.push(buffer);
        let buffer = input.pool.last_mut().expect("just inserted");
        input.host.submit(handle, buffer.header)?;
        buffer.submitted = true;
    }
    state.check()?;
    input.host.start(handle)?;
    input.health()?;
    Ok(input)
}

impl<H: Host> Input<H> {
    fn shutdown(&mut self) -> io::Result<()> {
        self.reg.take();
        let handle = std::mem::take(&mut self.handle);
        if handle == 0 {
            return Ok(());
        }
        let reset = self.host.reset(handle);
        let mut unprepared = true;
        for buffer in &mut self.pool {
            // A successful reset returns all pending buffers. On failure
            // unprepare only buffers already owned by the worker.
            if (reset.is_ok() || !buffer.submitted)
                && self.host.unprepare(handle, buffer.header).is_ok()
            {
                buffer.prepared = false;
            } else {
                unprepared = false;
            }
        }
        let released = self.host.release(handle);
        if !unprepared || released.is_err() {
            self.host.quarantine();
            return Err(io::Error::other(
                "libération WinMM incomplète, redémarrage requis",
            ));
        }
        reset
    }
}
impl<H: Host> Drop for Input<H> {
    fn drop(&mut self) {
        let _ = self.shutdown();
    }
}
impl<H: Host> Driver for Input<H> {
    fn read(&mut self, out: &mut [i16]) -> io::Result<Option<Chunk>> {
        let reg = self
            .reg
            .as_ref()
            .ok_or_else(|| invalid("capture WinMM fermée"))?;
        let buffer = &mut self.pool[self.cursor];
        if reg.next(self.handle, buffer.header as usize)?.is_none() {
            return Ok(None);
        }
        buffer.submitted = false;
        let at = Instant::now();
        let frames = buffer.copy(self.channels, out)?;
        self.host.submit(self.handle, buffer.header)?;
        buffer.submitted = true;
        reg.returned()?;
        self.cursor = (self.cursor + 1) % COUNT;
        Ok(Some(Chunk { at, frames }))
    }
    fn health(&mut self) -> io::Result<()> {
        if self.host.index(self.handle)? != self.index
            || self.host.identify(self.index)?.id != self.key
        {
            return Err(invalid("entrée WinMM modifiée"));
        }
        Ok(())
    }
    fn close(mut self) -> io::Result<()> {
        self.shutdown()
    }
}

#[cfg(windows)]
pub(super) fn list() -> io::Result<Vec<Device>> {
    devices(&native::Win)
}

#[cfg(windows)]
pub(super) fn open(
    key: &str,
    channels: u8,
    state: std::sync::Arc<State>,
) -> io::Result<impl Driver> {
    create(native::Win, key, channels, &state)
}

#[cfg(windows)]
mod native {
    use super::*;

    #[link(name = "winmm")]
    unsafe extern "system" {
        fn waveInGetNumDevs() -> u32;
        fn waveInGetDevCapsW(index: usize, caps: *mut Caps, bytes: u32) -> u32;
        fn waveInMessage(index: usize, message: u32, first: usize, second: usize) -> u32;
        fn waveInOpen(
            handle: *mut usize,
            index: u32,
            format: *const Format,
            callback: usize,
            token: usize,
            flags: u32,
        ) -> u32;
        fn waveInGetID(handle: usize, index: *mut u32) -> u32;
        fn waveInPrepareHeader(handle: usize, header: *mut Header, bytes: u32) -> u32;
        fn waveInAddBuffer(handle: usize, header: *mut Header, bytes: u32) -> u32;
        fn waveInStart(handle: usize) -> u32;
        fn waveInReset(handle: usize) -> u32;
        fn waveInUnprepareHeader(handle: usize, header: *mut Header, bytes: u32) -> u32;
        fn waveInClose(handle: usize) -> u32;
    }
    const HEADER: u32 = size_of::<Header>() as u32;
    const SIZE: u32 = 0x800 + 18; // DRV_QUERYFUNCTIONINSTANCEIDSIZE
    const ENDPOINT: u32 = 0x800 + 17; // DRV_QUERYFUNCTIONINSTANCEID

    fn check(status: u32) -> io::Result<()> {
        if status != 0 {
            return Err(io::Error::other(format!("WinMM audio {status}")));
        }
        Ok(())
    }

    pub(super) struct Win;
    impl Host for Win {
        fn count(&self) -> io::Result<u32> {
            // SAFETY: an explicit inventory request, no output pointers.
            Ok(unsafe { waveInGetNumDevs() })
        }
        fn identify(&self, index: u32) -> io::Result<Device> {
            let mut caps = Caps::default();
            let mut bytes = 0usize;
            let mut endpoint = [0u16; 256];
            let n = index as usize;
            // SAFETY: these messages use the numeric device ID. The size
            // includes a UTF-16 terminator and is checked before the write.
            unsafe {
                check(waveInGetDevCapsW(n, &mut caps, size_of::<Caps>() as u32))?;
                check(waveInMessage(n, SIZE, ptr::addr_of_mut!(bytes) as usize, 0))?;
                if bytes < 4 || bytes % 2 != 0 || bytes > size_of_val(&endpoint) {
                    return Err(invalid("taille d’identifiant WinMM incorrecte"));
                }
                check(waveInMessage(
                    n,
                    ENDPOINT,
                    endpoint.as_mut_ptr() as usize,
                    bytes,
                ))?;
            }
            device(index, &caps, &endpoint[..bytes / 2])
        }
        fn create(&self, index: u32, channels: u8, token: usize) -> io::Result<usize> {
            let fmt = Format::pcm(channels);
            let mut handle = 0;
            // SAFETY: explicit device ID, initialized PCM WAVEFORMATEX,
            // CALLBACK_FUNCTION and integer token, no borrowed client data.
            check(unsafe {
                waveInOpen(
                    &mut handle,
                    index,
                    &fmt,
                    receive as *const () as usize,
                    token,
                    0x30000,
                )
            })?;
            Ok(handle)
        }
        fn index(&self, handle: usize) -> io::Result<u32> {
            let mut index = 0;
            // SAFETY: live handle, writable UINT.
            check(unsafe { waveInGetID(handle, &mut index) })?;
            Ok(index)
        }
        fn prepare(&self, handle: usize, header: *mut Header) -> io::Result<()> {
            // SAFETY: called once on each fresh, stable header and sample area.
            check(unsafe { waveInPrepareHeader(handle, header, HEADER) })
        }
        fn submit(&self, handle: usize, header: *mut Header) -> io::Result<()> {
            // SAFETY: prepared once, either fresh or just returned by WIM_DATA.
            check(unsafe { waveInAddBuffer(handle, header, HEADER) })
        }
        fn start(&self, handle: usize) -> io::Result<()> {
            // SAFETY: all headers queued, handle owned by this thread.
            check(unsafe { waveInStart(handle) })
        }
        fn reset(&self, handle: usize) -> io::Result<()> {
            // SAFETY: token retired before returning any pending buffers.
            check(unsafe { waveInReset(handle) })
        }
        fn unprepare(&self, handle: usize, header: *mut Header) -> io::Result<()> {
            // SAFETY: all prepared headers kept alive through reset and this
            // call. Any error prevents freeing the referenced allocation.
            check(unsafe { waveInUnprepareHeader(handle, header, HEADER) })
        }
        fn release(&self, handle: usize) -> io::Result<()> {
            // SAFETY: shutdown consumes the unique handle once.
            check(unsafe { waveInClose(handle) })
        }
        fn quarantine(&self) {
            super::super::worker::quarantine();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;

    #[derive(Default)]
    struct Fake {
        id: Cell<u32>,
        prepared: Cell<usize>,
        submitted: Cell<usize>,
        closed: Cell<usize>,
        fail_at: Cell<usize>,
        fail_reset: Cell<bool>,
        fail_close: Cell<bool>,
        quarantined: Cell<bool>,
        token: Cell<usize>,
    }
    impl Host for &Fake {
        fn count(&self) -> io::Result<u32> {
            Ok(1)
        }
        fn identify(&self, index: u32) -> io::Result<Device> {
            let mut caps = Caps::default();
            caps.name[0] = 0x00e9;
            device(index, &caps, &[65, 0])
        }
        fn create(&self, _: u32, channels: u8, token: usize) -> io::Result<usize> {
            let fmt = Format::pcm(channels);
            let bytes = fmt.bytes_per_second;
            assert_eq!(bytes, 192_000);
            self.token.set(token);
            Ok(1)
        }
        fn index(&self, _: usize) -> io::Result<u32> {
            Ok(self.id.get())
        }
        fn prepare(&self, _: usize, _: *mut Header) -> io::Result<()> {
            self.prepared.set(self.prepared.get() + 1);
            Ok(())
        }
        fn submit(&self, _: usize, _: *mut Header) -> io::Result<()> {
            self.submitted.set(self.submitted.get() + 1);
            if self.submitted.get() == self.fail_at.get() {
                return Err(invalid("submit"));
            }
            Ok(())
        }
        fn start(&self, _: usize) -> io::Result<()> {
            Ok(())
        }
        fn reset(&self, handle: usize) -> io::Result<()> {
            receive(handle, WIM_DATA, self.token.get(), 0, 0);
            if self.fail_reset.get() {
                return Err(invalid("reset"));
            }
            Ok(())
        }
        fn unprepare(&self, _: usize, _: *mut Header) -> io::Result<()> {
            self.prepared.set(self.prepared.get() - 1);
            Ok(())
        }
        fn release(&self, handle: usize) -> io::Result<()> {
            receive(handle, WIM_CLOSE, self.token.get(), 0, 0);
            self.closed.set(self.closed.get() + 1);
            if self.fail_close.get() {
                return Err(invalid("close"));
            }
            Ok(())
        }
        fn quarantine(&self) {
            self.quarantined.set(true);
        }
    }

    #[test]
    fn winmm_double_selection_fragmentation_and_cancel() {
        let _guard = super::super::notices::TEST_CALLBACKS.lock().unwrap();
        let fake = Fake::default();
        let state = State::new();
        let list = devices(&&fake).unwrap();
        assert_eq!(list[0].id, "win-0-41");
        assert_eq!(list[0].name, "é");
        let key = &list[0].id;
        assert!(create(&fake, "win-0-42", 2, &state).is_err());
        assert!(create(&fake, "win-9999-41", 2, &state).is_err());
        assert!(device(0, &Caps::default(), &[65]).is_err());
        assert!(device(0, &Caps::default(), &[65, 0, 66, 0]).is_err());
        fake.fail_at.set(3);
        assert!(create(&fake, key, 2, &state).is_err());
        assert_eq!(fake.prepared.get(), 0);
        assert_eq!(fake.closed.get(), 1);
        let old = fake.token.get();
        let mut driver = create(&fake, key, 2, &state).unwrap();
        let mut out = [0i16; 2 * FRAMES];
        receive(1, WIM_CLOSE, old, 0, 0);
        assert!(driver.read(&mut out).unwrap().is_none());
        for n in 0..COUNT * 3 {
            let header = driver.pool[n % COUNT].header;
            // SAFETY: synthetic stable allocation owned by this driver.
            unsafe {
                *(*header).data = i16::MAX;
                *(*header).data.add(1) = i16::MIN;
                (*header).recorded = 4;
                (*header).flags = 3;
            }
            receive(1, WIM_DATA, fake.token.get(), header as usize, 0);
            assert_eq!(driver.read(&mut out).unwrap().unwrap().frames, 1);
            assert_eq!(out[..2], [i16::MAX, i16::MIN]);
        }
        let header = driver.pool[0].header;
        unsafe {
            (*header).recorded = 3;
        }
        receive(1, WIM_DATA, fake.token.get(), header as usize, 0);
        assert!(driver.read(&mut out).is_err());
        fake.id.set(1);
        assert!(driver.health().is_err());
        fake.fail_reset.set(true);
        assert!(driver.shutdown().is_err());
        // Only the malformed block had returned. Preserve every other
        // allocation while the fake reports failed reset.
        assert_eq!((fake.prepared.get(), fake.closed.get()), (COUNT - 1, 2));
        assert!(fake.quarantined.get());
        fake.fail_reset.set(false);
        fake.quarantined.set(false);
        // The synthetic driver can now hand back the remaining buffers.
        // In production they remain quarantined until process exit.
        for buffer in &mut driver.pool {
            if buffer.prepared {
                (&fake).unprepare(1, buffer.header).unwrap();
                buffer.prepared = false;
            }
        }
        drop(driver);
        fake.id.set(0);
        fake.fail_close.set(true);
        let mut driver = create(&fake, key, 2, &state).unwrap();
        receive(1, WIM_CLOSE, fake.token.get(), 0, 0);
        assert!(driver.read(&mut out).is_err());
        assert!(driver.close().is_err());
        assert!(fake.quarantined.get());
        assert_eq!((fake.prepared.get(), fake.closed.get()), (0, 3));
    }
}
